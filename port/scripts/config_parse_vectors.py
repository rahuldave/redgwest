#!/usr/bin/env python3
"""Writes fixtures/config/parse_vectors.tsv for config/parse_vectors_tests.blood.

It generates strings that probe Rust's number, trim and bool parses (signs, digits, exponents,
inf and nan words, ASCII and Unicode white space, words in odd cases), runs them through
port/scripts/config_parse_vectors.rs built with the `rustc` on PATH (1.95.0), and writes one line
per string: the hex string, then rustc's i64, f64 bits, trim, bool and log level answers.

Usage: python3 port/scripts/config_parse_vectors.py [COUNT] [SEED] [OUT]
"""
import os, random, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
N = int(sys.argv[1]) if len(sys.argv) > 1 else 5000
SEED = int(sys.argv[2]) if len(sys.argv) > 2 else 1
OUT = sys.argv[3] if len(sys.argv) > 3 else os.path.join(ROOT, "fixtures/config/parse_vectors.tsv")
r = random.Random(SEED)
WS = [" ", "\t", "\n", "\r", "\x0b", "\x0c", "\x85", "\xa0", " ", " ", " ", " ", " ", " ", " ", "　", "​", "﻿", "\x1c", "᠎"]
ATOMS = ["+", "-", "0", "1", "2", "5", "9", "00", "007", ".", "e", "E", "_", "inf", "Inf", "INF", "infinity", "Infinity", "INFINITY", "infinit", "nan", "NaN", "NAN", "nAn", "x", "0x10", "0b1", "0o7",
         "true", "TRUE", "yes", "YES", "y", "on", "On", "off", "enabled", "Disabled", "n", "N", "no", "false", "debug", "Debug", "TRACE", "warn", "info", "error", "3", "4",
         "9223372036854775807", "9223372036854775808", "-9223372036854775808", "-9223372036854775809", "18446744073709551616", "65535", "65536",
         "1e308", "1.7976931348623157e308", "1.7976931348623159e308", "2e308", "1e-400", "4.9e-324", "2.4703282292062327e-324", "2.4703282292062328e-324", "0.1", ".5", "5.", "1e", "1e+", "1e-5", "1E+05",
         "İ", "K", "ſ", "é", "１", "٣"]
def one():
    k = r.random()
    if k < 0.15:
        # random float text with many digits
        d = "".join(r.choice("0123456789") for _ in range(r.randint(1, 30)))
        p = r.randint(0, len(d))
        s = d[:p] + ("." if r.random() < 0.7 else "") + d[p:]
        if r.random() < 0.5: s += r.choice("eE") + r.choice(["", "+", "-"]) + str(r.randint(0, 400))
        if r.random() < 0.3: s = r.choice("+-") + s
        return s
    if k < 0.25:
        return r.choice(["", "+", "-"]) + str(r.randint(-2**70, 2**70))
    parts = []
    for _ in range(r.randint(1, 4)):
        parts.append(r.choice(WS) if r.random() < 0.3 else r.choice(ATOMS))
    return "".join(parts)

FIXED = ["", "+", "-", "+-0", "-+0", "++1", "--1", "+0", "-0", " 1", "1 ", "1_000", "0x10", "+inf", "-nan", "inF", "infinityy",
         "1e", "1e+", ".", ".e1", "5.", ".5", "+.5e-3", "9223372036854775807", "-9223372036854775808", "9223372036854775808",
         "\u00a0yes\u3000", "\u0085on", "\u200bon", "\ufefftrue", " TRACE ", "\u212a", "\u0130"]

def main():
    seen = set()
    out = []
    for s in FIXED:
        seen.add(s)
        out.append(s.encode().hex())
    while len(out) < N:
        s = one()
        if s in seen:
            continue
        seen.add(s)
        out.append(s.encode().hex())
    with tempfile.TemporaryDirectory() as d:
        exe = os.path.join(d, "config_parse_vectors")
        subprocess.run(["rustc", "-O", os.path.join(ROOT, "port/scripts/config_parse_vectors.rs"), "-o", exe], check=True)
        res = subprocess.run([exe], input="\n".join(out) + "\n", capture_output=True, text=True, check=True)
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w") as f:
        f.write(res.stdout)
    print(f"wrote {len(out)} vectors to {OUT}")

if __name__ == "__main__":
    main()
