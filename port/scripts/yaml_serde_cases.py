#!/usr/bin/env python3
"""Generate yaml_serde_cases_tests.blood: golden cases for gest.yaml_serde from the real crate.

Usage: python3 port/scripts/yaml_serde_cases.py > yaml_serde_cases_tests.blood

Builds port/scripts/yaml_serde_ref (yaml_serde 0.10.7 and serde_json 1.0.154, the versions in
gest's Cargo.lock) with `cargo build --offline` into $TMPDIR, then asks it for:

- emit: `yaml_serde::to_string(&{"k": v})` for each JSON value v (strings, numbers, nesting);
- emitstr: `yaml_serde::to_string(&s)` for a bare string document;
- value: `yaml_serde::from_str::<yaml_serde::Value>(yaml)` written back with `to_string`;
- json: `yaml_serde::from_str::<serde_json::Value>(yaml)` written with `serde_json::to_string`;
- dt: chrono's `DateTime<FixedOffset>: FromStr`, the relaxed RFC 3339 parser that chrono's serde
  `Deserialize` uses, written back with `to_rfc3339` in UTC, or the error text.

Each case becomes one Blood test named `extra::yaml_serde::<mode>::case_NNN`. Inputs and outputs
are embedded as JSON string literals (ASCII only), so the Blood source needs no special escapes.
For an input the crate rejects, the test only requires that the port also fails.
"""

import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
REF = os.path.join(HERE, "yaml_serde_ref")

STRINGS = [
    "", " ", "  ", "a", "null", "Null", "NULL", "~", "true", "True", "TRUE", "false", "False",
    "yes", "no", "on", "off", "y", "n", "0", "1", "-1", "+1", "-0", "007", "-007", "+007", "00",
    "0x1F", "0x", "0X1F", "0x-1", "-0x1F", "0o17", "-0o17", "0b101", "-0b101", "0b2",
    "1.5", "-1.5", "+1.5", "1e3", "1E3", "1e+3", "1e-3", "1e", "e3", ".5", "5.", ".", "-.", "1.2.3",
    "1_000", "1,000", ".inf", ".Inf", ".INF", "-.inf", "+.inf", ".nan", ".NaN", "+.nan", "inf",
    "-inf", "nan", "NaN", "infinity", "Infinity",
    "123456789012345678901234567890", "18446744073709551615", "18446744073709551616",
    "-9223372036854775808", "-9223372036854775809", "340282366920938463463374607431768211456",
    "1e400", "1e-400", "-", "--", "---", "--- a", "----", "...", "...x", "..", "-x", "- x", "-\tx",
    "?", "? x", "?x", "a?", ":", ": x", ":x", "a:", "a: b", "a:b", "a :b", "http://x.y/z",
    "a #b", "a#b", "#a", "# a", "@a", "a@b", "`a", "%a", "!a", "&a", "*a", "|a", ">a", "'a", "\"a",
    "a'b", "it's", "a\"b", "[a", "a[b", "]a", "{a", "a}b", "{}", "[]", ",a", "a,b", "a, b",
    "a b", " a", "a ", "a  b", " a ", "\ta", "a\t", "a\tb", "\t",
    "a\n", "\na", "a\nb", "a\n\n", "a\n\nb", "\n", "\n\n", "\n\n\n", " a\nb", "a \nb", "a\n b",
    "a\n\n\n", "a\nb\n", "a\nb\n\n", "  lead\nx", "\nlead", "trail \nx", "x\n ", "x\n\t",
    "a\r\nb", "a\rb", "\r", "a\r",
    "\u00e9", "caf\u00e9", "\u65e5\u672c\u8a9e", "\U0001f600", "a \U0001f600 b",
    "a\u0085b", "a\u2028b", "a\u2029b", "a\u00a0b", "\u00a0", "\u00a0a", "\ufeffa", "a\ufeff",
    "a\u0007b", "a\u001bb", "a\u0000b", "a\u007fb", "a\u0080b", "a\u009fb", "\ufffe", "\ufffd",
    "\ud7ff", "\ue000", "\\", "a\\b", "\\n",
    "x" * 129, "word " * 30, "key: value\nnext", "# heading\n\nbody\n", "a  \nb",
    "2026-04-08T12:00:00Z", "2026-04-08T12:00:00+00:00", "2026-04-08", "12:30", "1:2:3",
    "kkkkkkkkkkkkkkkkkkkkkkkkkkkkkkkk", "$HOME", "${x}", "<b>&amp;</b>", "Tag <b>&\"q\"</b>: x",
    "line1\nline2\n  indented\n\ttab", "ends with colon:", "- [ ] todo", "* bullet", "> quote",
    "=", "<<", "!!str", "!", "&", "*", "|", ">", "%", "@", "`", ",", "[", "]", "{", "}", "#", "'", "\"",
]

JSON_VALUES = [
    0, 1, -1, 255, 256, 18446744073709551615, -9223372036854775808, 1.5, -1.5, 0.1, 1e16, 1e15,
    1e-7, 1e-5, 1e-6, 0.0001, 100.0, 123456.789, -0.0, 5e-324, 1.7976931348623157e308, 3.0,
    1e21, 2.5e-8, 0.30000000000000004,
    True, False, None, [], {}, [1, [2, [3]]], {"a": {"b": []}}, [{"a": 1, "b": [1, 2]}],
    {"x" * 130: 1}, {"a\nb": 1}, {"": 1}, {"null": 1}, {"1": "one"}, {"a: b": 1}, {" k": 1},
    [[]], [{}], [[1, 2], [3]], [[{"a": [{"b": "c"}]}]], {"a": "x\ny"}, ["x\ny", "z"],
    [" lead", "trail "], {"owner": "alice", "review": {"done": True}, "size": 3},
    {"k": "line\n", "z": 1}, {"k": "line\n\n"}, ["a\n\n", 1], [[["deep"]]], {"a": [[]]},
]

VALUE_DOCS = [
    "id: kkkkkkkkkkkkkkkkkkkkkkkkkkkkkkkk\ntitle: Sprint\nstatus: active\ncreated_at: 2026-04-01T00:00:00Z\n",
    "a: 1\nb: -2\nc: 1.5\nd: 1e3\ne: 0x1F\nf: 0o17\ng: 0b11\nh: ~\ni:\nj: null\nk: true\nl: yes\n",
    "s: 'quoted 1'\nt: \"dq\\tx\"\nu: |\n  a\n  b\nv: >\n  folded\n  text\nw: |-\n  x\n",
    "list: [1, two, 'three']\nmap: {a: 1, b: [x]}\nempty_list: []\nempty_map: {}\n",
    "nested:\n  - a: 1\n    b:\n      - c\n  - - x\n    - y\n",
    "anchor: &a\n  k: v\nalias: *a\n",
    "'quoted key': 1\n\"dq key\": 2\n? complex\n: 3\n",
    "big: 123456789012345678901234567890\n",
    "neg_big: -123456789012345678901234567890\n",
    "inf: .inf\nninf: -.inf\nnan: .nan\n",
    "",
    "# only a comment\n",
    "- a\n- b\n",
    "just a scalar\n",
    "dup: 1\ndup: 2\n",
    "a: 1\n---\nb: 2\n",
    "key: [\n",
    "tags:\n- design\nbody: \"x\"\n",
    "x: 007\ny: '007'\nz: 1_000\n",
    "t: !!str 123\nu: !!int 5\nv: !!float 1\n",
    "metadata: {a: .inf, b: 99999999999999999999999}\n",
    "unicode: \u00e9\u65e5\U0001f600\n",
    "long: " + "word " * 30 + "end\n",
]

JSON_DOCS = [
    "{}",
    "owner: alice\nreview:\n  done: true\nsize: 3\n",
    "a: 1\nb: -2\nc: 1.5\nd: ~\ne: '5'\nf: [1, 'x', null]\ng: {z: 1, a: 2}\n",
    "big: 123456789012345678901234567890\n",
    "inf: .inf\n",
    "1: one\n",
    "",
    "x\n",
    "[1, 2]\n",
    "k: 0x10\nl: +5\nm: 1e3\n",
]


DATETIMES = [
    "2026-04-08T00:00:00Z", "2026-04-08T00:00:00+00:00", "2026-04-08t00:00:00z", "2026-04-08 00:00:00Z",
    " 2026-4-8T1:0:0+0100 ", "2026-04-08 01:00:00 UTC", "2026-04-08T01:00:00utc", "2026-04-08T01:00:00 Z",
    "2026 - 04 - 08T01 : 00 : 00Z", "2026-04-08T01:00:00.5Z", "2026-04-08T01:00:00.123456789123Z",
    "2026-04-08T01:00:00.Z", "2026-04-08T01:00:00+01", "2026-04-08T01:00:00+01:", "2026-04-08T01:00:00+0130",
    "2026-04-08T01:00:00+01 30", "2026-04-08T01:00:00+01::30", "2026-04-08T01:00:00+01:60",
    "2026-04-08T01:00:00\u221201:00", "2026-04-08T01:00:00+99:00", "2026-04-08T01:00:00+23:59",
    "2026-02-29T00:00:00Z", "2024-02-29T00:00:00Z", "2026-02-30T00:00:00Z", "2026-13-01T00:00:00Z",
    "2026-00-01T00:00:00Z", "2026-04-00T00:00:00Z", "2026-04-32T00:00:00Z", "2026-04-08T24:00:00Z",
    "2026-04-08T23:60:00Z", "2026-04-08T23:59:60Z", "2026-04-08T23:59:61Z", "2026-04-08T23:59:60.5Z",
    "+2026-04-08T00:00:00Z", "-0001-04-08T00:00:00Z", "20260-04-08T00:00:00Z", "026-04-08T00:00:00Z",
    "2026-04-08", "2026-04-08T", "2026-04-08X00:00:00Z", "2026-04-08T00:00:00", "2026-04-08T00:00:00Zjunk",
    "2026-04-08T00:00:00Z  ", "", " ", "x", "2026-04-08T00:00Z", "2026-4-8T0:0:0-00:30",
    "1969-12-31T23:59:59.999999999Z", "9999-12-31T23:59:59Z", "+12345-01-01T00:00:00Z", "2026/04/08T00:00:00Z",
]


def build():
    target = os.path.join(tempfile.gettempdir(), "yaml_serde_ref_target")
    subprocess.run(["cargo", "build", "--offline", "--release", "--quiet", "--target-dir", target],
                   cwd=REF, check=True)
    return os.path.join(target, "release", "yaml_serde_ref")


def run(binary, mode, data):
    out = subprocess.run([binary, mode], input=data.encode(), capture_output=True, check=True)
    return out.stdout.decode()


def lit(s):
    """A Blood string literal holding `s` (ASCII JSON text): escape \\, " and $."""
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"').replace("$", "$$") + '"'


def main():
    binary = build()
    out = ["namespace gest.yaml_serde", "",
           "// Generated by port/scripts/yaml_serde_cases.py from yaml_serde 0.10.7; do not edit.", ""]
    emitted = run(binary, "emit", json.dumps(STRINGS + JSON_VALUES)).split("\0\n")[:-1]
    for i, (v, y) in enumerate(zip(STRINGS + JSON_VALUES, emitted)):
        out.append(f'test "extra::yaml_serde::emit::case_{i:03}" {{')
        out.append(f"    assert emit_case({lit(json.dumps(v, ensure_ascii=True))}, {lit(json.dumps(y, ensure_ascii=True))})")
        out.append("}")
        out.append("")
    emitted = run(binary, "emitstr", json.dumps(STRINGS)).split("\0\n")[:-1]
    for i, (v, y) in enumerate(zip(STRINGS, emitted)):
        out.append(f'test "extra::yaml_serde::emitstr::case_{i:03}" {{')
        out.append(f"    assert emitstr_case({lit(json.dumps(v, ensure_ascii=True))}, {lit(json.dumps(y, ensure_ascii=True))})")
        out.append("}")
        out.append("")
    results = run(binary, "dt", json.dumps(DATETIMES)).split("\0\n")[:-1]
    for i, (v, r) in enumerate(zip(DATETIMES, results)):
        out.append(f'test "extra::yaml_serde::datetime::case_{i:03}" {{')
        out.append(f"    assert datetime_case({lit(json.dumps(v, ensure_ascii=True))}, {lit(json.dumps(r, ensure_ascii=True))})")
        out.append("}")
        out.append("")
    for mode, docs in (("value", VALUE_DOCS), ("json", JSON_DOCS)):
        for i, d in enumerate(docs):
            y = run(binary, mode, d)
            out.append(f'test "extra::yaml_serde::{mode}::case_{i:03}" {{')
            out.append(f"    assert {mode}_case({lit(json.dumps(d, ensure_ascii=True))}, {lit(json.dumps(y, ensure_ascii=True))})")
            out.append("}")
            out.append("")
    sys.stdout.write("\n".join(out))


if __name__ == "__main__":
    main()
