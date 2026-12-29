#!/usr/bin/env python3
"""Differential runner for the WP08 commands (task, tag, search, undo).

Usage: python3 port/scripts/wp08_diff.py PORT_BIN ORACLE_BIN SCRIPT [--keep]

SCRIPT holds one step per line: `[name=] [<<STDIN>>] args...` in shell quoting. A step with
`name=` saves its trimmed stdout under `name`; `{name}` in a later step is replaced by the value
saved on that side. `<<text>>` as the first word gives `text` (with `\\n` escapes) as stdin.
A line `#` starts a comment. A line `@sql QUERY` runs QUERY with sqlite3 on both databases and
compares the rows. A step that starts `@oracle ` runs the oracle on both sides, to set up
entities whose commands the port does not have yet; the results are still compared.

Both binaries run in a sandbox like port/scripts/golden.sh: no inherited variables, HOME and
XDG inside a temp dir, proxies at a closed port. The project is made with the oracle's `init`,
then copied, so both sides start from the same database and `.gest/`. Each step's exit code,
stdout and stderr are compared after ids (32 letters k-z, or their first 8) are replaced by
tokens in order of first appearance and timestamps by `<TS>`. After every step the `.gest/`
trees and the database tables are compared the same way. Prints each difference and exits 1
when there is any.
"""

import os
import re
import shlex
import shutil
import sqlite3
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rename  # noqa: E402

ID_RE = re.compile(r"(?<![a-z])([k-z]{8})((?:[k-z]{24})?)(?![a-z])")
TS_RE = re.compile(r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(:\d{2}(\.\d+)?)?(Z|[+-]\d{2}:\d{2})?( UTC)?")
SHARD_RE = re.compile(r"event/\d{4}-\d{2}")


def env_for(root):
    return {
        "PATH": "/usr/bin:/bin", "HOME": f"{root}/home", "USER": "golden", "LANG": "C.UTF-8",
        "TZ": "UTC", "TERM": "dumb", "COLUMNS": "100", "EDITOR": "false", "VISUAL": "false",
        "GIT_CONFIG_GLOBAL": f"{root}/home/.gitconfig", "GIT_CONFIG_NOSYSTEM": "1",
        "XDG_CONFIG_HOME": f"{root}/home/.config", "XDG_DATA_HOME": f"{root}/home/.local/share",
        "XDG_STATE_HOME": f"{root}/home/.local/state", "XDG_CACHE_HOME": f"{root}/home/.cache",
        "TMPDIR": f"{root}/tmp", "HTTPS_PROXY": "http://127.0.0.1:9", "HTTP_PROXY": "http://127.0.0.1:9",
        "ALL_PROXY": "http://127.0.0.1:9", "NO_COLOR": "1",
    }


class Side:
    def __init__(self, name, binary, root):
        self.name, self.bin, self.root = name, binary, root
        self.vars = {}
        self.tokens = {}

    def tok(self, text):
        def rep(m):
            short = m.group(1)
            if short not in self.tokens:
                self.tokens[short] = len(self.tokens)
            n = self.tokens[short]
            return f"<ID{n}>" if m.group(2) else f"<S{n}>"
        text = text.replace(self.root, "ROOT")
        text = SHARD_RE.sub("event/<SHARD>", text)
        text = TS_RE.sub("<TS>", text)
        return ID_RE.sub(rep, text)

    def run(self, args, stdin, binary=None):
        args = [re.sub(r"\{(\w+)\}", lambda m: self.vars.get(m.group(1), m.group(0)), a) for a in args]
        p = subprocess.run([binary or self.bin] + args, cwd=f"{self.root}/proj", env=env_for(self.root),
                           input=(stdin or "").encode(), capture_output=True, timeout=120)
        return p.returncode, p.stdout.decode("utf-8", "replace"), p.stderr.decode("utf-8", "replace")

    def db(self):
        return f"{self.root}/home/.local/share/gest/gest.db"

    def tables(self):
        con = sqlite3.connect(self.db())
        out = {}
        names = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
        for n in names:
            if n in ("sync_digests", "_migrations", "schema_migrations"):
                continue
            rows = con.execute(f"SELECT * FROM {n} ORDER BY rowid").fetchall()
            out[n] = [tuple(type(v).__name__ + ":" + str(v) for v in r) for r in rows]
        con.close()
        return out

    def gest_files(self):
        base = f"{self.root}/proj/.gest"
        out = {}
        for d, _, files in os.walk(base):
            for f in files:
                p = os.path.join(d, f)
                rel = os.path.relpath(p, base)
                out[rel] = open(p, "rb").read().decode("utf-8", "replace")
        return out


def main():
    port, oracle, script = sys.argv[1], sys.argv[2], sys.argv[3]
    keep = "--keep" in sys.argv
    tmp = tempfile.mkdtemp(prefix="w8d", dir="/tmp")
    seed = f"{tmp}/seed"
    for d in ("home", "proj", "tmp"):
        os.makedirs(f"{seed}/{d}")
    open(f"{seed}/home/.gitconfig", "w").write("[user]\n\tname = Golden Tester\n\temail = golden@example.com\n")
    s = Side("seed", oracle, seed)
    rc, o, e = s.run(["init"], "")
    assert rc == 0, e
    sides = []
    # Both binaries run as `grest`, the port's name, so clap's usage lines name the same program.
    for name, b in (("port", port), ("oracle", oracle)):
        os.makedirs(f"{tmp}/bin-{name}")
        os.symlink(os.path.abspath(b), f"{tmp}/bin-{name}/grest")
    for name, b in (("port", f"{tmp}/bin-port/grest"), ("oracle", f"{tmp}/bin-oracle/grest")):
        root = f"{tmp}/{name}"
        shutil.copytree(seed, root, symlinks=True)
        con = sqlite3.connect(f"{root}/home/.local/share/gest/gest.db")
        con.execute("UPDATE projects SET root = replace(root, ?, ?)", (seed, root))
        con.commit()
        con.close()
        sides.append(Side(name, b, root))
    bad = 0
    for lineno, line in enumerate(open(script), 1):
        line = line.rstrip("\n")
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if line.startswith("@sql "):
            q = line[5:]
            outs = []
            for sd in sides:
                p = subprocess.run(["sqlite3", sd.db(), q], capture_output=True, text=True)
                outs.append(sd.tok(p.stdout + p.stderr))
            if outs[0] != outs[1]:
                bad += 1
                print(f"--- line {lineno}: {line}\n port:   {outs[0]!r}\n oracle: {outs[1]!r}")
            continue
        use_oracle = line.startswith("@oracle ")
        if use_oracle:
            line = line[len("@oracle "):]
        words = shlex.split(line)
        var = None
        if words and re.fullmatch(r"\w+=", words[0]):
            var = words[0][:-1]
            words = words[1:]
        stdin = None
        if words and words[0].startswith("<<") and words[0].endswith(">>"):
            stdin = words[0][2:-2].encode().decode("unicode_escape")
            words = words[1:]
        res = []
        for sd in sides:
            rc, o, e = sd.run(words, stdin, f"{tmp}/bin-oracle/grest" if use_oracle else None)
            if sd.name == "oracle" or use_oracle:
                # The oracle's output as the port prints it (port/rename.tsv).
                o, e = rename.forward(o, words), rename.forward(e, words)
            if var:
                sd.vars[var] = o.strip()
            res.append((rc, sd.tok(o), sd.tok(e)))
        if res[0] != res[1]:
            bad += 1
            print(f"--- line {lineno}: {line}")
            for k, label in ((0, "code"), (1, "stdout"), (2, "stderr")):
                if res[0][k] != res[1][k]:
                    print(f" {label} port:   {res[0][k]!r}\n {label} oracle: {res[1][k]!r}")
        t0, t1 = sides[0].tables(), sides[1].tables()
        for tname in sorted(set(t0) | set(t1)):
            a = [sides[0].tok(repr(r)) for r in t0.get(tname, [])]
            b = [sides[1].tok(repr(r)) for r in t1.get(tname, [])]
            if a != b and sorted(re.sub(r"<(ID|S)\d+>", "<ID>", x) for x in a) == sorted(re.sub(r"<(ID|S)\d+>", "<ID>", x) for x in b):
                # Same rows in another order: the store reads them in primary-key order, and the
                # keys are random ids, so the order differs between two runs of the same binary.
                continue
            if a != b:
                bad += 1
                print(f"--- line {lineno}: table {tname} differs after {line}")
                print("  port:  ", a[-3:])
                print("  oracle:", b[-3:])
        g0, g1 = sides[0].gest_files(), sides[1].gest_files()
        n0 = {sides[0].tok(k): sides[0].tok(v) for k, v in g0.items()}
        n1 = {sides[1].tok(k): sides[1].tok(v) for k, v in g1.items()}
        if n0 != n1:
            bad += 1
            print(f"--- line {lineno}: .gest differs after {line}")
            for k in sorted(set(n0) | set(n1)):
                if n0.get(k) != n1.get(k):
                    print(f"  {k}:\n   port:   {n0.get(k)!r}\n   oracle: {n1.get(k)!r}")
    if not keep:
        shutil.rmtree(tmp, ignore_errors=True)
    else:
        print("kept", tmp)
    print(f"{bad} difference(s)")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
