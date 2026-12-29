#!/usr/bin/env python3
"""Check that the file build_info.py writes is Blood that reads back the registry path it was given.

    build_info_check.py

For each path below (a `$`, `${`, quotes, backslashes, spaces, non-ASCII letters), it runs
build_info.py with GEST_CARGO_REGISTRY_SRC set to it into a new temporary Blood package, beside a
test that compares the bytes of CARGO_REGISTRY_SRC, as hex, with the path's UTF-8 bytes. Then it
runs `blood test` there with a new store. It also checks that a path with a control character
(tab, newline, DEL, U+0085) makes build_info.py exit 2 and write nothing.

Prints each problem and exits 1 when there is one. Exits 2 when `blood` is not on PATH.
"""
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "build_info.py")

GOOD = [
    "/a$b/.cargo/registry/src/index.crates.io-0a",
    "/a${b}/registry/src/index.crates.io-0a",
    "/a$$b$/registry/src/index.crates.io-0a",
    '/x "q"/registry/src/index.crates.io-0a',
    "/b\\s\\/registry/src/index.crates.io-0a",
    "/with space/x/registry/src/index.crates.io-0a",
    "/\u00fcn\u00ef/\u4e2d/registry/src/index.crates.io-0a",
]
BAD = ["/a\tb/registry", "/a\nb/registry", "/a\x7fb/registry", "/a\u0085b/registry"]

TEST = '''namespace gest.ui.components.molecules.build_info

test "extra::build_info_check::reads_back" {{
    let b = std.bytes.of_str(CARGO_REGISTRY_SRC)
    let h = std.bytes.Bytes.new()
    for i in 0..b.len() {{
        h.push_hex(b[i].to_u64(), 2, .Lower)
    }}
    assert (h.to_str() ?? "") == "{hex}"
}}
'''


def main():
    blood = shutil.which("blood")
    if not blood:
        print("build_info_check.py: cannot run: blood is not on PATH")
        return 2
    problems = 0
    top = tempfile.mkdtemp(prefix="bicheck.")
    try:
        env0 = {k: v for k, v in os.environ.items() if k not in ("GEST_CARGO_REGISTRY_SRC", "GEST_ORACLE")}
        for k, path in enumerate(GOOD):
            pkg = os.path.join(top, "p%d" % k)
            os.makedirs(pkg)
            with open(os.path.join(pkg, "package.blood"), "w") as f:
                f.write('Package {\n    name: "bicheck"\n}\n')
            env = dict(env0, GEST_CARGO_REGISTRY_SRC=path)
            r = subprocess.run([sys.executable, "-I", SCRIPT, "--out", os.path.join(pkg, "build_info.blood"), "--cwd", pkg],
                               env=env, capture_output=True, text=True)
            if r.returncode != 0:
                problems += 1
                print("build_info.py failed for %r: %s" % (path, r.stderr.strip()))
                continue
            with open(os.path.join(pkg, "build_info_tests.blood"), "w", encoding="utf-8") as f:
                f.write(TEST.format(hex=path.encode("utf-8").hex()))
            t = subprocess.run([blood, "--db", os.path.join(top, "db"), "test"], cwd=pkg, capture_output=True, text=True)
            if t.returncode != 0 or "passed=1 " not in t.stdout + t.stderr:
                problems += 1
                print("Blood does not read back %r:\n%s%s" % (path, t.stdout[-2000:], t.stderr[-2000:]))
            else:
                print("reads back %r" % path)
        for path in BAD:
            out = os.path.join(top, "bad.blood")
            env = dict(env0, GEST_CARGO_REGISTRY_SRC=path)
            r = subprocess.run([sys.executable, "-I", SCRIPT, "--out", out, "--cwd", top], env=env,
                               capture_output=True, text=True)
            if r.returncode != 2 or os.path.exists(out) or "control character" not in r.stderr:
                problems += 1
                print("not refused: %r (exit %d, %s)" % (path, r.returncode, r.stderr.strip()))
            else:
                print("refused %r" % path)
    finally:
        shutil.rmtree(top, ignore_errors=True)
    print("build_info_check.py: %d problems" % problems)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
