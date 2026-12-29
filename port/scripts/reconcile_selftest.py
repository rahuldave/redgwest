#!/usr/bin/env python3
"""Self-test of reconcile_tests.py: test bodies that cannot fail must be flagged, and bodies that
can fail must not be.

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


def findings(body):
    mask, _ = rt.Lexer(body).run()
    out = rt.trivial_checks(mask, body)
    if not rt.CHECK_RE.search(rt.live_checks(mask)):
        out.append("no check")
    return out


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
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
