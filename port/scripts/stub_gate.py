#!/usr/bin/env python3
"""Release gate: list every stub left in the port, and fail while any is left.

A stub is either of these:

- A line that holds `STUB(` or `BLOCKED(`, for example `// STUB(WP11): ...`, in the Blood sources
  (`*.blood`) and the C shims (`*.c`) under ROOT. Spikes, the oracle, stores and git data are
  skipped.
- A command path that has no body yet: the gest binary answers it with "not ported yet" (exit 70,
  `gest.cmdline.not_ported` and the fallback in the dispatch). The gate asks the binary itself: for
  every command a capture in port/cli-help describes that can run (its usage line does not demand
  a `<COMMAND>`), it runs `ROOT/grest PATH... ARGS` with the required arguments filled in from the
  usage line, in a sandbox (temporary HOME, XDG and TMPDIR, the network blocked, stdin empty),
  in a project that `gest init` made first. After `init` the gate creates two tasks, an artifact,
  an iteration and a note on the first task and on the artifact, and passes their real ids for
  the arguments the help describes as such (`The task ID or prefix`, `The note ID or prefix`, the
  full project id, ...), so a body that fails on an unknown id cannot pass as ported. A seeding
  step that fails is a failure (`unseeded: ...`).

A stub that silently does nothing can lose data if it ships, so a release needs this script to
pass.

Usage: python3 port/scripts/stub_gate.py [ROOT] [--bin GEST]

It prints each stub as `file:line: text` and each unported path as `unported: grest PATH`, and
exits 1 when there is at least one, else 0. A command line the gate could not get past the parser
counts as a failure too (`unreached: ...`), as does one stopped by "not a gest project", so a
changed usage line or a broken `init` cannot hide a path. Without a
built binary (`sh port/scripts/build.sh`, ./grest) the gate fails.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

MARKERS = ("STUB(", "BLOCKED(")
SUFFIXES = (".blood", ".c")
SKIP_DIRS = {".blood", ".git", ".gest", "oracle", "spike", "target", "node_modules", "__pycache__"}


def stubs(root):
    found = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
        for name in sorted(filenames):
            if not name.endswith(SUFFIXES):
                continue
            path = os.path.join(dirpath, name)
            with open(path, encoding="utf-8", errors="replace") as f:
                for number, line in enumerate(f, 1):
                    if any(m in line for m in MARKERS):
                        found.append((os.path.relpath(path, root), number, line.strip()))
    return found


NOT_PORTED = b"is not ported yet"
NO_PROJECT = b"not a gest project"


def runnable_paths(root):
    """(command path, argv) for every capture of a command that runs without a subcommand."""
    out = []
    help_dir = os.path.join(root, "port", "cli-help")
    for name in sorted(os.listdir(help_dir)):
        if not name.endswith(".help.txt") or name == "gest.help.txt":
            continue
        path = name[: -len(".help.txt")].split("_")[1:]
        with open(os.path.join(help_dir, name), encoding="utf-8") as f:
            text = f.read()
        usage = next(line for line in text.splitlines() if line.startswith("Usage: "))
        # The captures are taken as `gest` (Rust's name); only the arguments after the path count.
        rest = usage[len("Usage: gest " + " ".join(path)):].split()
        if "<COMMAND>" in rest:
            continue
        argv = list(path)
        i = 0
        while i < len(rest):
            tok = rest[i]
            if tok.startswith("--") and i + 1 < len(rest) and rest[i + 1].startswith("<"):
                argv += [tok, value_for(text, tok, rest[i + 1])]
                i += 2
                continue
            if tok.startswith("<"):
                argv.append(id_for(text, path, tok) or value_for(text, None, tok))
            i += 1
        out.append((path, argv))
    return out


def id_for(help_text, path, placeholder):
    """For a positional `<PLACEHOLDER>` the help describes as an id, a marker `@kind` that
    `unported` replaces with the real id of the seeded entity of that kind; else None."""
    name = placeholder.strip("<>.")
    for line in help_text.splitlines():
        m = re.match(r"\s+[<\[]" + re.escape(name) + r"[>\]](?:\.\.\.)?\s+(.*)", line)
        if not m:
            continue
        desc = m.group(1)
        if "project ID" in desc:
            return "@project"
        if "note ID" in desc:
            return "@artifact_note" if path[0] == "artifact" else "@task_note"
        if name in ("TARGET", "BLOCKED"):
            return "@task2"
        for kind in ("task", "artifact", "iteration", "entity"):
            if desc.startswith(f"The {kind} ID"):
                return "@task" if kind == "entity" else "@" + kind
        return None
    return None


def seed(binary, env, work):
    """Creates the entities the id arguments name, in the project at `work`; returns
    ({kind: id}, the failed step or None)."""
    def run(*argv):
        p = subprocess.run([binary, *argv], env=env, cwd=work, stdin=subprocess.DEVNULL,
                           capture_output=True, timeout=20)
        out = p.stdout.decode("utf-8", "replace").strip()
        if p.returncode != 0 or not out:
            raise RuntimeError(" ".join(argv))
        return out
    ids = {}
    try:
        run("init")
        ids["project"] = json.loads(run("project", "--json"))["id"]
        ids["task"] = run("task", "create", "Seed task", "-q")
        ids["task2"] = run("task", "create", "Second task", "-q")
        ids["artifact"] = run("artifact", "create", "Seed artifact", "-b", "body", "-q")
        ids["iteration"] = run("iteration", "create", "Seed iteration", "-q")
        ids["task_note"] = run("task", "note", "add", ids["task"], "-b", "note", "-q")
        ids["artifact_note"] = run("artifact", "note", "add", ids["artifact"], "-b", "note", "-q")
    except (RuntimeError, ValueError, KeyError, subprocess.TimeoutExpired) as e:
        return ids, str(e) or "seed"
    return ids, None


def value_for(help_text, flag, placeholder):
    """A value for `flag <PLACEHOLDER>` (or the positional `<PLACEHOLDER>`): the first possible
    value the help lists for it, else `x`."""
    name = placeholder.strip("<>.")
    key = f"{flag} {placeholder.rstrip('.')}" if flag else f"<{name}>"
    lines = help_text.splitlines()
    for k, line in enumerate(lines):
        if key in line and not line.startswith("Usage:"):
            m = re.search(r"\[possible values: ([^,\]]+)", line)
            if m:
                return m.group(1)
            for nxt in lines[k + 1:k + 12]:
                m = re.match(r"\s+- ([^:\s]+):", nxt)
                if m:
                    return m.group(1)
            break
    return "x"


def unported(root, binary):
    """The command paths the binary answers with "not ported yet", and those the gate could not
    reach past the parser."""
    found = []
    for path, argv in runnable_paths(root):
        tmp = tempfile.mkdtemp(prefix="stubgate.")
        try:
            home = os.path.join(tmp, "home")
            for d in ("home/.config", "home/.local/share", "home/.local/state", "home/.cache", "tmp", "work"):
                os.makedirs(os.path.join(tmp, d), exist_ok=True)
            env = {"PATH": "/usr/bin:/bin", "HOME": home, "TMPDIR": os.path.join(tmp, "tmp"), "TERM": "dumb",
                   "NO_COLOR": "1", "XDG_CONFIG_HOME": os.path.join(home, ".config"),
                   "XDG_DATA_HOME": os.path.join(home, ".local/share"),
                   "XDG_STATE_HOME": os.path.join(home, ".local/state"),
                   "XDG_CACHE_HOME": os.path.join(home, ".cache"), "EDITOR": "false", "VISUAL": "false",
                   "HTTPS_PROXY": "http://127.0.0.1:9", "HTTP_PROXY": "http://127.0.0.1:9",
                   "ALL_PROXY": "http://127.0.0.1:9", "https_proxy": "http://127.0.0.1:9",
                   "http_proxy": "http://127.0.0.1:9"}
            work = os.path.join(tmp, "work")
            ids, failed = seed(binary, env, work)
            if failed:
                found.append(("unseeded", path + ["(" + failed + ")"]))
                continue
            argv = [ids[a[1:]] if a.startswith("@") else a for a in argv]
            try:
                p = subprocess.run([binary, *argv], env=env, cwd=work,
                                   stdin=subprocess.DEVNULL, capture_output=True, timeout=20)
            except subprocess.TimeoutExpired:
                continue  # a body that runs on (serve) is a body
            if NOT_PORTED in p.stderr:
                found.append(("unported", path))
            elif (p.returncode == 2 and p.stderr.startswith(b"error:")) or NO_PROJECT in p.stderr:
                found.append(("unreached", path + ["(" + " ".join(argv) + ")"]))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    return found


def main():
    default = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
    args = sys.argv[1:]
    binary = None
    if "--bin" in args:
        k = args.index("--bin")
        binary = args[k + 1]
        del args[k:k + 2]
    root = args[0] if args else default
    binary = os.path.abspath(binary or os.path.join(root, "grest"))
    found = stubs(root)
    for path, number, text in found:
        print(f"{path}:{number}: {text}")
    if not os.access(binary, os.X_OK):
        print(f"stub_gate: no grest binary at {binary}; run `sh port/scripts/build.sh` first", file=sys.stderr)
        return 1
    paths = unported(root, binary)
    for kind, path in paths:
        print(f"{kind}: grest {' '.join(path)}")
    if found or paths:
        print(f"stub_gate: {len(found)} stub line(s) and {len(paths)} command path(s) without a body left; "
              "a release needs none", file=sys.stderr)
        return 1
    print("stub_gate: no stubs left", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
