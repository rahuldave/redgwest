#!/usr/bin/env python3
"""Regenerate the table at the end of rust_debug.blood (namespace gest.rust_debug).

Compiles port/scripts/unicode_tables.rs with the `rustc` on PATH, which must be 1.95.0 (59807616e),
the oracle's compiler, runs it, and rewrites everything after the TABLES marker in
rust_debug.blood, and the test vectors in fixtures/unicode/vectors.tsv that rust_debug_tests.blood
checks (its lowercase column checks gest.rust_str.to_lowercase).
Usage: python3 port/scripts/unicode_tables.py [--check]
--check exits 1 when the file would change.
"""
import os, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TARGET = os.path.join(ROOT, "rust_debug.blood")
MARKER = "// ---- TABLES: generated below this line, do not edit ----\n"
VECTORS = "fixtures/unicode/vectors.tsv"
RUSTC_COMMIT = "59807616e1fa2540724bfbac14d7976d7e4a3860"


def ranges(points):
    out = []
    for c in sorted(points):
        if out and out[-1][1] == c - 1:
            out[-1][1] = c
        else:
            out.append([c, c])
    return out


def const(name, nums, doc):
    s = "/// %s\npriv const %s: [u32; %d] = [\n" % (doc, name, len(nums))
    line = "   "
    for n in nums:
        t = " 0x%X," % n
        if len(line) + len(t) > 100:
            s += line + "\n"
            line = "   "
        line += t
    return s + line + "\n]\n"


def main():
    vv = subprocess.run(["rustc", "-vV"], capture_output=True, text=True, check=True).stdout
    if RUSTC_COMMIT not in vv:
        sys.exit("rustc is not 1.95.0 (%s):\n%s" % (RUSTC_COMMIT[:9], vv))
    with tempfile.TemporaryDirectory() as d:
        exe = os.path.join(d, "gen")
        subprocess.run(["rustc", "-O", os.path.join(ROOT, "port/scripts/unicode_tables.rs"), "-o", exe], check=True)
        text = subprocess.run([exe], capture_output=True, text=True, check=True).stdout
        vectors = subprocess.run([exe, "vectors"], capture_output=True, text=True, check=True).stdout
    esc = set()
    for line in text.splitlines():
        p = line.split(" ")
        if p[0] == "E" and p[2].startswith("\\u"):
            esc.add(int(p[1], 16))
    flat = lambda rs: [x for r in rs for x in r]
    tables = const("ESCAPED", flat(ranges(esc)), "Inclusive ranges of the chars that `{:?}` writes as `\\u{..}`.")
    old = open(TARGET, encoding="utf-8").read()
    head = old.split(MARKER)[0]
    new = head + MARKER + "\n" + tables
    vpath = os.path.join(ROOT, VECTORS)
    vold = open(vpath).read() if os.path.exists(vpath) else ""
    if "--check" in sys.argv:
        sys.exit(0 if new == old and vectors == vold else 1)
    if new != old:
        open(TARGET, "w", encoding="utf-8").write(new)
    if vectors != vold:
        os.makedirs(os.path.dirname(vpath), exist_ok=True)
        open(vpath, "w").write(vectors)
    print("ESCAPED %d ranges, %d vectors" % (len(ranges(esc)), len(vectors.splitlines())))


if __name__ == "__main__":
    main()
