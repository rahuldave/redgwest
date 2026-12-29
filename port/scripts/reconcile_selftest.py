#!/usr/bin/env python3
"""Self-test of reconcile_tests.py: test bodies that cannot fail must be flagged, and bodies that
can fail must not be. Each test name must sort into the right kind: ported, extra, unmarked,
mislabelled or multi-id.

It also checks that the whole-tree report (`hollow_report`) flags hollow tests in files that no
work package owns, such as a root-level file or a new directory.

Usage: python3 port/scripts/reconcile_selftest.py

It exits 1 and names each body that the checker reads wrongly.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import reconcile_tests as rt  # noqa: E402

# Bodies that always pass. Each must give at least one finding.
HOLLOW = {
    "alias by clone": "let a = f()\nlet b = a.clone()\nassert a == b\n",
    "alias by let": "let a = f()\nlet b = a\nassert b == a\n",
    "length at least 0": "let s = f()\nassert s.len() >= 0\n",
    "length at least 0u64": "let s = f()\nassert 0u64 <= s.len()\n",
    "expect of itself": "let v = f()\nstd.r#test.expect(v, v)\n",
    "expect of itself, clone": "let v = f()\nstd.r#test.expect(v.clone(), v)\n",
    "typed literals in a disjunct": "let x = f()\nassert x == 3 || 1u64 == 1u64\n",
    "typed literal condition": "if 1u64 == 2u64 {\n    assert real()\n}\nassert g(\"d\")? == g( \"d\" )?\n",
    "self-compare with spaces": "assert g(\"d\")? == g( \"d\" )?\n",
    "true in a disjunct": "assert f() || true\n",
    "true first": "assert true || f()\n",
    "plain true": "assert true\n",
    "self-compare": "let x = f()\nassert x == x\n",
    "clone self-compare": "let x = f()\nassert x == x.clone()\n",
    "literals": "assert 1 + 1 == 2\n",
    "typed literals": "assert 1u64 + 1u64 == 2u64\n",
    "literal local": "let ok = true\nassert ok\n",
    "early return": "if f() {\n    return\n}\nassert g() == 1\n",
    "skip on another call": "let .Some(py) = find()? else {\n    return\n}\nassert run(py) == 0\n",
    "constant if": "if false {\n    assert f()\n}\n",
}

# Bodies that can fail. None may give a finding.
LIVE = {
    "plain check": "let x = f()\nassert x == 3\n",
    "different strings": "assert g(\"ab\") == g(\"cd\")\n",
    "length above 0": "let s = f()\nassert s.len() > 0\n",
    "alias changed between": "let a = f()\nlet b = a.clone()\na.push(1)\nassert a != b\nassert a.len() == b.len() + 1\n",
    "alias used between": "let a = f()\nlet b = a.clone()\nmutate(mut a)\nassert a == b\n",
    "expect of two values": "let v = f()\nstd.r#test.expect(v, \"text\")\n",
    "disjunct of live checks": "let x = f()\nassert x == 3 || x == 4u64\n",
    "typed compare with a value": "let n = f()\nassert n == 2u64\n",
    "skip under GEST_SKIP_ORACLE": "let .Some(py) = require_tool(\"python3\", find())? else {\n    return\n}\nassert run(py) == 0\n",
    "locals named like typed literals": "let i1 = f()\nlet f2 = g()\nassert i1.len() == 8 && f2 == \"x\"\n",
}


# Test names and the kind each must get, against the ids below.
IDS = ["store::repo::task::tests::it_creates", "cli::commands::init::tests::it_works", "a::b::it"]
NAMES = {
    "store::repo::task::tests::it_creates": "ported",
    "the round trip of store::repo::task::tests::it_creates": "ported",
    "extra::store::sqlite::open sets WAL and foreign keys": "extra",
    "extra::a::b::it_more": "extra",
    "x::a::b::it": "unmarked",
    "open sets WAL and foreign keys": "unmarked",
    "store::sqlite::open sets WAL": "unmarked",
    "extra": "unmarked",
    "Extra::cli::flags": "unmarked",
    " extra::cli::flags": "unmarked",
    "extra::store::repo::task::tests::it_creates": "mislabelled",
    "extra::issue1::a::b::it": "mislabelled",
    "a::b::it and cli::commands::init::tests::it_works": "multi-id",
}


def findings(body):
    mask, _ = rt.Lexer(body).run()
    out = rt.trivial_checks(mask, body)
    if not rt.CHECK_RE.search(rt.live_checks(mask)):
        out.append("no check")
    return out


# Hollow tests in files that no work package owns: a root-level file and a new directory. The
# whole-tree report must flag each one, whatever the work packages' scope.
OUTSIDE = [
    ("extra::zz::no_check", "zz_attack_tests.blood", "let v = f()\n"),
    ("extra::zz::returns_first", "zz_attack_tests.blood", "return\nassert f() == 1\n"),
    ("extra::zz::self_compare", "web/zzarea/zz_tests.blood", "let v = f()\nassert v == v\n"),
    ("extra::zz::under_a_condition", "web/zzarea/zz_tests.blood", "if f() {\n    assert g() == 1\n}\n"),
]


def outside_misses():
    """The OUTSIDE tests that hollow_report does not flag, and the live one it flags."""
    tests = [(n, p, b, rt.Lexer(b).run()[0]) for n, p, b in OUTSIDE]
    tests.append(("extra::zz::live", "zz_attack_tests.blood", "assert f() == 1\n", "assert f() == 1\n"))
    lines = rt.hollow_report(tests)
    missed = [n for n, p, _ in OUTSIDE if not any(f": {p}: {n}" in line or f": {p}: {n}:" in line for line in lines)]
    wrong = [line for line in lines if "extra::zz::live" in line]
    return missed, wrong


def main():
    bad = 0
    for name, body in HOLLOW.items():
        if not findings(body):
            bad += 1
            print(f"not flagged: {name}: {body!r}")
    for name, body in LIVE.items():
        got = findings(body)
        if got:
            bad += 1
            print(f"flagged wrongly: {name}: {got}")
    print(f"reconcile self-test: {len(HOLLOW) + len(LIVE) - bad}/{len(HOLLOW) + len(LIVE)} bodies read right")
    wrong = 0
    for name, want in NAMES.items():
        got = rt.classify(name, IDS)
        if got != want:
            wrong += 1
            print(f"misclassified: {name!r} is {got}, want {want}")
    print(f"reconcile self-test: {len(NAMES) - wrong}/{len(NAMES)} names classified right")
    missed, flagged = outside_misses()
    for n in missed:
        print(f"not flagged outside the work packages' files: {n}")
    for line in flagged:
        print(f"flagged wrongly outside the work packages' files: {line}")
    print(f"reconcile self-test: {len(OUTSIDE) - len(missed)}/{len(OUTSIDE)} tests outside the work packages' files flagged")
    return 1 if bad or wrong or missed or flagged else 0


if __name__ == "__main__":
    sys.exit(main())
