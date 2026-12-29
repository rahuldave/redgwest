#!/usr/bin/env python3
"""Check that every Rust test of a work package has exactly one Blood test.

Usage: python3 port/scripts/reconcile_tests.py WP01 [WP02 ...]

The Blood tests are the ones `blood --json test --list` lists, in the root package and in each
nested package. The script finds each one in the source with a lexer that skips comments and
string literals, so text that only looks like a test, inside a raw string or a comment, is not a
test. Such text that names a Rust id of the work packages is reported as `not compiled`.

A Blood test stands for the Rust test with id ID (a row of port/tests.tsv) when its name (the
string after `test`) equals ID, or holds ID as a delimited token: the characters on either side
of ID are not letters, digits, `_` or `:`, so `a::b::it_x` does not stand for `a::b::it` and
`x::a::b::it` does not stand for `a::b::it`.

For each id of the given work packages the script reports:

- missing: no Blood test stands for the id, the id sits in a `// BLOCKED(WPxx): ID` comment
  block, or every test that stands for it cannot fail (see below);
- duplicate: more than one Blood test stands for the id.

For each Blood test in the work packages' test files (those that hold one of their tests, and
the test files beside them, outside the package root, that hold no test of another work
package) it reports:

- multi-id: the name holds more than one tests.tsv id.

For every compiled Blood test, in every file of every package (root files and new directories
too, whichever work packages are given), it reports:

- trivial check: an `assert` that always holds (`assert true`, `assert x == x`,
  `assert x == x.clone()`, an expression of literals only such as `assert 1 + 1 == 2`, an
  `|| true`, or an assert on locals bound to literals and never changed, such as
  `let ok = true` then `assert ok`), a constant condition (`if false {`, `while true {`), a
  `return` before the first check that always runs, or checks that all sit inside an `if`, `else`,
  `match` arm, loop or closure, so that the test may pass without running one;
- no check: the body, without asserts that always hold and blocks under `if false`, has no
  `assert`, no `expect(` call and no `fail`, so it cannot fail on a wrong result (a `?` alone
  only fails on an error).

It then prints the summary line `WPxx: N Rust tests, P ported, M missing`, and the count of the
other tests in those files, which port no Rust test, with how many of them are named `extra::`.

Last, it sorts every compiled Blood test, in every package and not only the work packages' files,
into exactly one kind:

- ported: the name stands for exactly one tests.tsv id and does not start with `extra::`;
- extra: the name starts with `extra::` and holds no tests.tsv id;
- unmarked: the name holds no tests.tsv id and does not start with `extra::`, so nothing shows
  that the test is new;
- mislabelled: the name starts with `extra::` but holds a tests.tsv id, so it is both. Here an id
  counts after `::` too, so `extra::area::ID` is mislabelled;
- multi-id: the name holds more than one tests.tsv id.

A test that `blood test --list` lists but that the lexer does not find in the source is reported
as `unmatched`, since it cannot be sorted.

It reports each test of the last three kinds and prints the line
`all tests: T compiled, P ported, E extra, U unmarked, L mislabelled, M multi-id, N unmatched`.
It exits 1 when anything above is reported.
"""

import csv
import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SKIP_DIRS = {".blood", ".git", ".gest", "spike", "oracle", "port", "node_modules"}
TOKEN_CHARS = re.compile(r"[A-Za-z0-9_:]")
CHECK_RE = re.compile(r"\bassert\b|\bexpect\(|\bfail\b")
IDENT = re.compile(r"[A-Za-z0-9_]")
BLOCKED_RE = re.compile(r"^[ \t]*//[ \t]*BLOCKED\((WP\d+)\):[ \t]*(\S+)", re.M)
RAW_TEST_RE = re.compile(r'\btest[ \t]+"((?:[^"\\]|\\.)*)"')
# A constant that cannot change between runs: a literal, or the negation of one.
CONST = r"(?:!\s*)*\(?\s*(?:true|false|-?\d[\d_.]*(?:[iuf]\d+)?|\"\"|'.')\s*\)?"


class Lexer:
    """Splits Blood source into code and literals. `mask` is the text with every comment and the
    inside of every string literal (interpolations included) replaced by spaces, so positions and
    newlines stay; `strings` maps the start of each top-level string literal to its end."""

    def __init__(self, text):
        self.t = text
        self.n = len(text)
        self.mask = list(text)
        self.strings = {}

    def blank(self, a, b):
        for k in range(a, b):
            if self.mask[k] != "\n":
                self.mask[k] = " "

    def run(self):
        i = self.code(0, top=True)
        return "".join(self.mask), i

    def code(self, i, top=False):
        """Lexes code from `i`. Inside an interpolation (`top` false) it stops after the `}` that
        closes it and returns the index past it."""
        t, n = self.t, self.n
        depth = 0
        while i < n:
            c = t[i]
            if t.startswith("//", i):
                j = t.find("\n", i)
                j = n if j < 0 else j
                self.blank(i, j)
                i = j
                continue
            raw = re.match(r'r(#*)"', t[i:i + 40]) if c == "r" and (i == 0 or not IDENT.match(t[i - 1])) else None
            if raw:
                close = '"' + raw.group(1)
                j = t.find(close, i + len(raw.group(0)))
                j = n if j < 0 else j + len(close)
                self.strings[i] = j
                self.blank(i + len(raw.group(0)), j - len(close))
                i = j
                continue
            if t.startswith('"""', i):
                j = self.string(i + 3, '"""')
                self.strings[i] = j
                self.blank(i + 3, j - 3)
                i = j
                continue
            if c == '"':
                j = self.string(i + 1, '"')
                self.strings[i] = j
                self.blank(i + 1, j - 1)
                i = j
                continue
            if c == "'" and re.match(r"'(?:\\.|[^\\'])'", t[i:i + 4]):
                j = i + (4 if t[i + 1] == "\\" else 3)
                self.blank(i + 1, j - 1)
                i = j
                continue
            if c == "{":
                depth += 1
            elif c == "}":
                if depth == 0 and not top:
                    return i + 1
                depth -= 1
            i += 1
        return n

    def string(self, i, close):
        """Index just past the closing quote of a string whose body starts at `i`."""
        t, n = self.t, self.n
        while i < n:
            if t.startswith(close, i):
                return i + len(close)
            if t[i] == "\\":
                i += 2
                continue
            if t.startswith("$$", i):
                i += 2
                continue
            if t.startswith("${", i):
                i = self.code(i + 2)
                continue
            i += 1
        return n


def unescape(lit):
    """The value of a plain Blood string literal's body."""
    out = []
    i = 0
    while i < len(lit):
        c = lit[i]
        if c == "\\" and i + 1 < len(lit):
            out.append({"n": "\n", "t": "\t", "r": "\r", "0": "\0"}.get(lit[i + 1], lit[i + 1]))
            i += 2
        elif lit.startswith("$$", i):
            out.append("$")
            i += 2
        else:
            out.append(c)
            i += 1
    return "".join(out)


def without_dead_branches(code):
    """`code` (already masked) without the blocks under a constant-false condition."""
    out = code
    while True:
        m = re.search(r"\b(?:if|while)\s+(?:false|!\s*true)\s*\{", out)
        if not m:
            return out
        depth = 1
        k = m.end()
        while k < len(out) and depth:
            depth += {"{": 1, "}": -1}.get(out[k], 0)
            k += 1
        out = out[:m.start()] + out[k:]


# The head of `let .Some(x) = require_tool(..)? else {`: the block runs only when a tool is
# missing and GEST_SKIP_ORACLE=1 is set, as the other case fails the test.
SKIP_HEAD = re.compile(r"\blet\s+\.Some\(\w+\)\s*=\s*(?:gest\.testing\.)?(?:require_tool|require_oracle|oracle)"
                       r"\([^;{}]*\)\?\s*else\s*$")
KEYWORDS = {"true", "false", "is", "as", "and", "or", "not"}
CONDITIONAL_HEAD = re.compile(r"(?:^|[\s;}])(?:if|else|for|while|loop|match|catch)\b|=>")


def brace_kinds(code):
    """For each `{` in the masked body `code`, whether the block it opens runs only under a
    condition: the body of an `if`, `else`, loop, `match`, `catch` or closure (`x =>`) or a
    `let .. else` block. `provide`, `try`, `defer` and plain blocks always run."""
    kinds = {}
    # Locals bound to a non-empty array literal that nothing empties or rebinds.
    full = set()
    for m in re.finditer(r"\blet\s+([a-z_][A-Za-z0-9_]*)\s*(?::[^=\n]+)?=\s*\[\s*[^\]\s]", code):
        name = m.group(1)
        if not re.search(r"(?<![.\w])" + name + r"\s*=[^=]|\bmut\s+" + name + r"\b|\bmove\s+" + name + r"\b|(?<![.\w])"
                         + name + r"\.(?:clear|pop|take|remove|truncate|retain)\b", code[m.end():]):
            if len(re.findall(r"\blet\s+" + name + r"\b", code)) == 1:
                full.add(name)
    for i, c in enumerate(code):
        if c != "{":
            continue
        # The head of the block: the text back to the start of its statement.
        j = i - 1
        depth = 0
        while j >= 0:
            ch = code[j]
            if ch in ")]":
                depth += 1
            elif ch in "([":
                if depth == 0:
                    break
                depth -= 1
            elif depth == 0 and ch in "{};\n":
                break
            j -= 1
        head = code[j + 1:i]
        rng = re.search(r"\bfor\b.*\bin\s+(\d+)\s*\.\.(=?)\s*(\d+)\s*$", head)
        var = re.search(r"\bfor\b.*\bin\s+([a-z_][A-Za-z0-9_]*)\s*$", head)
        if var and var.group(1) in full and "=>" not in head:
            # A loop over a local that holds a non-empty array literal runs its body.
            kinds[i] = False
        elif re.search(r"\bfor\b.*\bin\s+\[\s*[^\]\s]", head) and "=>" not in head:
            # A loop over a non-empty array literal runs its body.
            kinds[i] = False
        elif rng and int(rng.group(1)) < int(rng.group(3)) + (1 if rng.group(2) else 0):
            # So does a loop over a non-empty range of literals.
            kinds[i] = False
        else:
            kinds[i] = bool(CONDITIONAL_HEAD.search(" " + head))
    return kinds


def unconditional_positions(code):
    """A list, for each index of `code`, of whether that index sits only inside blocks that
    always run."""
    kinds = brace_kinds(code)
    out = []
    stack = []
    for i, c in enumerate(code):
        if c == "{":
            stack.append(kinds[i])
        out.append(not any(stack))
        if c == "}" and stack:
            stack.pop()
    return out


def literal_locals(code):
    """Locals of the masked body `code` bound to a literal (`let ok = true`) and named nowhere else
    but in `assert` lines, so no code can change them."""
    found = set()
    for m in re.finditer(r"\blet\s+([a-z_][A-Za-z0-9_]*)\s*(?::[^=\n]+)?=\s*(" + CONST + r")[ \t]*$", code, re.M):
        name = m.group(1)
        rest = code[:m.start()] + code[m.end():]
        uses = [u for u in re.finditer(r"(?<![.\w])" + name + r"\b", rest)]
        if all(re.match(r"[ \t]*assert\b", rest[rest.rfind("\n", 0, u.start()) + 1:]) for u in uses):
            found.add(name)
    return found


def squeeze(x):
    """`x` without the whitespace outside its string literals, so `f( "d" )` reads as `f("d")`."""
    parts = re.split(r'("(?:[^"\\]|\\.)*")', x)
    return "".join(p if i % 2 else re.sub(r"\s+", "", p) for i, p in enumerate(parts))


def top_split(masked, raw, sep):
    """`raw` cut at each `sep` that sits outside brackets, with brackets read from `masked` (the
    same text with its literals blanked): a list of (masked part, raw part)."""
    out, depth, start, i = [], 0, 0, 0
    while i < len(masked):
        c = masked[i]
        if c in "([{":
            depth += 1
        elif c in ")]}":
            depth -= 1
        elif depth == 0 and masked.startswith(sep, i):
            out.append((masked[start:i], raw[start:i]))
            i += len(sep)
            start = i
            continue
        i += 1
    out.append((masked[start:], raw[start:]))
    return out


def aliases(code):
    """Locals bound by `let b = a` or `let b = a.clone()` in the masked body `code`: a list of
    (alias, original, end of the `let`)."""
    out = []
    for m in re.finditer(r"\blet\s+([a-z_][A-Za-z0-9_]*)\s*(?::[^=\n]+)?=\s*([a-z_][A-Za-z0-9_]*)(?:\.clone\(\))?[ \t]*$",
                         code, re.M):
        if m.group(2) not in KEYWORDS:
            out.append((m.group(1), m.group(2), m.end()))
    return out


def same_value(a, b, code, at, alias_list):
    """Whether the raw operands `a` and `b` of a check at index `at` of the masked body `code` are
    one value: equal once whitespace and trailing `.clone()` are dropped, or one an alias of the
    other bound by a `let` that neither name is used after, up to the check."""
    strip = lambda x: re.sub(r"(?:\.clone\(\))+$", "", squeeze(x)).strip("()")
    a, b = strip(a), strip(b)
    if a == b:
        return True
    for alias, orig, end in alias_list:
        if end > at or {a, b} != {alias, orig}:
            continue
        between = code[end:at]
        if not re.search(r"(?<![.\w])(?:" + alias + "|" + orig + r")\b", between):
            return True
    return False


def always_true(em, er, code, at, alias_list):
    """Why the expression `er` (`em` masked), a check at index `at` of `code`, cannot fail, or None."""
    for dm, dr in top_split(em, er, "||"):
        d = dm.strip()
        if re.fullmatch(r"(?:!\s*)*\(?\s*(?:true|!\s*false)\s*\)?", d):
            return "holds through `|| true`" if "||" in em else "is always true"
        cmp = re.compile(r"(==|<=|>=|!=|<|>)").search(dm, 1)
        if not cmp or cmp.end() >= len(dm):
            continue
        op = cmp.group(1)
        a, b = dr[:cmp.start()], dr[cmp.end():]
        am, bm = dm[:cmp.start()].strip(), dm[cmp.end():].strip()
        if op in ("==", "<=", ">=") and same_value(a, b, code, at, alias_list):
            return "compares a value with itself"
        if re.fullmatch(CONST, am) and re.fullmatch(CONST, bm):
            return "compares two constants"
        zero = r"0(?:[iu]\d+)?"
        if (op == ">=" and re.search(r"\.len\(\)$", squeeze(am)) and re.fullmatch(zero, bm)) or \
                (op == "<=" and re.fullmatch(zero, am) and re.search(r"\.len\(\)$", squeeze(bm))):
            return "compares a length with 0, which it always reaches"
    return None


def trivial_checks(code, raw=None):
    """Each check in the masked body `code` (`raw` is the body before masking) that cannot fail,
    or that a constant condition makes dead or always taken, and the shapes that let a test pass
    without running any check."""
    raw = code if raw is None else raw
    found = []
    consts = literal_locals(code)
    alias_list = aliases(code)
    for m in re.finditer(r"\b(if|while)\s+(" + CONST + r"(?:\s*(?:==|!=|<=|>=|<|>)\s*" + CONST + r")?)\s*\{", code):
        found.append(f"constant condition `{m.group(1)} {' '.join(m.group(2).split())}`")
    for m in re.finditer(r"\bexpect\(", code):
        depth, k = 1, m.end()
        while k < len(code) and depth:
            depth += {"(": 1, ")": -1}.get(code[k], 0)
            k += 1
        args = top_split(code[m.end():k - 1], raw[m.end():k - 1], ",")
        if len(args) >= 2 and same_value(args[0][1], args[1][1], code, m.start(), alias_list):
            found.append(f"`expect({squeeze(args[0][1])}, ..)` compares a value with itself")
    for m in re.finditer(r"\bassert\s+([^\n]*)", code):
        e = m.group(1).strip()
        while (e.endswith("}") and e.count("{") < e.count("}")) or e.endswith(","):
            e = e[:-1].rstrip()
        lead = len(m.group(1)) - len(m.group(1).lstrip())
        er = raw[m.start(1) + lead:m.start(1) + lead + len(e)]
        if re.fullmatch(r"(?:!\s*)*\(?\s*(?:false|!\s*true)\s*\)?", e):
            # `assert false` marks a place that must not be reached; it always fails.
            continue
        why = always_true(e, er, code, m.start(), alias_list)
        if why:
            found.append(f"`assert {e}` {why}")
            continue
        idents = {w for w in re.findall(r"(?<![.\w])[A-Za-z_][A-Za-z0-9_]*", e) if w not in KEYWORDS}
        if not idents and "$" not in raw[m.start(1):m.end(1)]:
            found.append(f"`assert {e}` uses literals only")
            continue
        if idents and idents <= consts:
            found.append(f"`assert {e}` reads only locals bound to literals")
            continue
        if re.fullmatch(r"-?\d[\d_.]*(?:[iuf]\d+)?|\"\"", e):
            found.append(f"`assert {e}` asserts a constant")
    live = without_dead_branches(code)
    checks = [m.start() for m in CHECK_RE.finditer(live)]
    if checks:
        always = unconditional_positions(live)
        first_always = next((c for c in checks if always[c]), None)
        if first_always is None:
            found.append("every check sits inside a condition, a loop or a closure, so none may run")
        else:
            for ret in re.finditer(r"\breturn\b", live[:first_always]):
                # A `return` after a check in its own block (`else { assert false; return }`) is
                # fine; one with no check before it lets the test pass without running any.
                depth, k = 0, ret.start()
                while k > 0:
                    k -= 1
                    if live[k] == "}":
                        depth += 1
                    elif live[k] == "{":
                        if depth == 0:
                            break
                        depth -= 1
                if SKIP_HEAD.search(live[max(0, k - 300):k]):
                    # The one allowed skip: a missing tool under GEST_SKIP_ORACLE=1, as
                    # `require_tool` and `require_oracle` give it (they fail without it).
                    continue
                if not any(k <= c < ret.start() for c in checks):
                    found.append("a `return` comes before the first check that always runs")
                    break
    return found


def live_checks(code):
    """The masked body `code` without dead branches and without asserts that always hold."""
    live = without_dead_branches(code)
    return re.sub(r"\bassert\s+(?:!\s*)*\(?\s*(?:true|!\s*false)\s*\)?\s*$", "", live, flags=re.M)


def is_checked(code, raw=None):
    """Whether the masked body `code` (`raw` unmasked) has a check that can fail and no trivial
    check."""
    return bool(CHECK_RE.search(live_checks(code))) and not trivial_checks(code, raw)


def hollow_report(tests):
    """The `trivial check` and `no check` lines for every test in `tests`, a list of (name,
    relative file, body, masked body), whatever file it sits in."""
    out = []
    for name, path, body, code in tests:
        for why in trivial_checks(code, body):
            out.append(f"trivial check: {path}: {name}: {why}")
        if not CHECK_RE.search(live_checks(code)):
            out.append(f"no check: {path}: {name}")
    return out


def compiled_names(pkg_dir):
    """The full names (`namespace.test name`) of the tests `blood test --list` compiles in the
    package at `pkg_dir`."""
    r = subprocess.run(["blood", "--json", "test", "--list"], cwd=pkg_dir, capture_output=True, text=True)
    try:
        data = json.loads(r.stdout)
    except ValueError:
        sys.exit(f"blood test --list failed in {pkg_dir}:\n{r.stderr or r.stdout}")
    return {c["name"] for c in data.get("choices", [])}


def package_dirs():
    """The root package and each nested package outside SKIP_DIRS."""
    dirs = []
    for dirpath, dirnames, filenames in os.walk(ROOT):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
        if "package.blood" in filenames:
            dirs.append(dirpath)
    return dirs


def blood_tests():
    """Every compiled Blood test as (name, relative file, body), the source tests that are not
    compiled (a test in a string, a comment or a nested block), and the ids of BLOCKED blocks."""
    pkgs = package_dirs()
    compiled = {}
    for d in pkgs:
        compiled[d] = compiled_names(d)
    seen = {d: set() for d in pkgs}
    tests, ghosts, blocked = [], [], []
    for dirpath, dirnames, filenames in os.walk(ROOT):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
        pkg = max((d for d in pkgs if dirpath == d or dirpath.startswith(d + os.sep)), key=len)
        for f in sorted(filenames):
            if not f.endswith(".blood"):
                continue
            path = os.path.join(dirpath, f)
            rel = os.path.relpath(path, ROOT)
            with open(path, encoding="utf-8") as fh:
                text = fh.read()
            for m in BLOCKED_RE.finditer(text):
                blocked.append((m.group(2), m.group(1), rel))
            mask, _ = Lexer(text).run()
            ns = re.search(r"^namespace[ \t]+([\w.]+)", mask, re.M)
            ns = ns.group(1) if ns else ""
            real = set()
            depth = 0
            pos = 0
            for m in re.finditer(r"[{}]|^[ \t]*test[ \t]+\"", mask, re.M):
                if m.group(0) == "{":
                    depth += 1
                    continue
                if m.group(0) == "}":
                    depth -= 1
                    continue
                q = m.end() - 1
                end = Lexer(text).string(q + 1, '"')
                name = unescape(text[q + 1:end - 1])
                brace = re.match(r'[^\n{]*\{', mask[end:])
                full = f"{ns}.{name}"
                if depth != 0 or not brace or full not in compiled[pkg]:
                    continue
                start = end + brace.end()
                k, d2 = start, 1
                while k < len(mask) and d2:
                    d2 += {"{": 1, "}": -1}.get(mask[k], 0)
                    k += 1
                tests.append((name, rel, text[start:k - 1], mask[start:k - 1]))
                real.add(q)
                seen[pkg].add(full)
            for m in RAW_TEST_RE.finditer(text):
                q = m.start(0) + m.group(0).index('"')
                if q not in real:
                    ghosts.append((unescape(m.group(1)), rel))
    unmatched = sorted(n for d in pkgs for n in compiled[d] - seen[d])
    return tests, ghosts, blocked, unmatched


def holds_token(name, test_id):
    """Whether `name` equals `test_id` or holds it with no token character on either side."""
    if name == test_id:
        return True
    start = 0
    while True:
        i = name.find(test_id, start)
        if i < 0:
            return False
        before = name[i - 1] if i > 0 else ""
        j = i + len(test_id)
        after = name[j] if j < len(name) else ""
        if not (before and TOKEN_CHARS.match(before)) and not (after and TOKEN_CHARS.match(after)):
            return True
        start = i + 1


def follows_path(name, test_id):
    """Whether `name` holds `test_id` with no token character after it and no letter, digit or `_`
    before it, so a `::` before it is allowed."""
    start = 0
    while True:
        i = name.find(test_id, start)
        if i < 0:
            return False
        j = i + len(test_id)
        after = name[j] if j < len(name) else ""
        if (i == 0 or not IDENT.match(name[i - 1])) and not (after and TOKEN_CHARS.match(after)):
            return True
        start = i + 1


def classify(name, all_ids):
    """The kind of the Blood test `name`: "ported", "extra", "unmarked", "mislabelled" or
    "multi-id" (see the module doc)."""
    ids = [i for i in all_ids if holds_token(name, i)]
    if name.startswith("extra::"):
        # Here an id also counts after `::`, so `extra::<id>` and `extra::area::<id>` are caught.
        return "mislabelled" if ids or any(follows_path(name, i) for i in all_ids) else "extra"
    if len(ids) == 1:
        return "ported"
    return "multi-id" if ids else "unmarked"


def main(argv):
    if len(argv) < 2:
        print(__doc__.strip(), file=sys.stderr)
        return 2
    packages = set(argv[1:])
    with open(os.path.join(ROOT, "port", "tests.tsv"), encoding="utf-8") as fh:
        all_rows = list(csv.DictReader(fh, delimiter="\t"))
    rows = [r for r in all_rows if r["work_package"] in packages]
    all_ids = [r["id"] for r in all_rows]
    tests, ghosts, blocked, unmatched = blood_tests()

    problems = 0
    missing = []
    blocked_ids = {b[0]: b for b in blocked}
    hollow = {(path, body) for _, path, body, code in tests if not is_checked(code, body)}
    hollow_ids = set()
    owner_files = set()
    ported_names = set()
    for r in rows:
        hits = [t for t in tests if holds_token(t[0], r["id"])]
        if r["id"] in blocked_ids:
            # A test in a BLOCKED comment block is not ported, whatever else names the id.
            missing.append(r["id"])
            continue
        if not hits:
            missing.append(r["id"])
            continue
        if all(t[1:3] in hollow for t in hits):
            # A test that cannot fail does not port the Rust test; it is reported below too.
            missing.append(r["id"])
            hollow_ids.add(r["id"])
        if len(hits) > 1:
            problems += 1
            print(f"duplicate: {r['id']} has {len(hits)} Blood tests: " + "; ".join(f"{t[1]}: {t[0]}" for t in hits))
        for t in hits:
            owner_files.add(t[1])
            ported_names.add((t[1], t[0]))
    for m in missing:
        b = blocked_ids.get(m)
        why = f" (BLOCKED({b[1]}) in {b[2]})" if b else (" (its test cannot fail)" if m in hollow_ids else "")
        print(f"missing: {m}{why}")
    for name, path in ghosts:
        if any(holds_token(name, r["id"]) for r in rows) and name not in blocked_ids:
            problems += 1
            print(f"not compiled: {path}: {name} is test text that `blood test --list` does not list")
    for name in unmatched:
        # A listed test the lexer cannot find cannot be sorted into ported or extra below.
        problems += 1
        print(f"unmatched: compiled test with no source match, so it cannot be classified: {name}")

    # The work package's test files: those that port one of its tests, and the other test files
    # beside them that port no test of another work package.
    other_files = set()
    for r in all_rows:
        if r["work_package"] in packages:
            continue
        for t in tests:
            if holds_token(t[0], r["id"]):
                other_files.add(t[1])
    owner_dirs = {os.path.dirname(f) for f in owner_files}
    scope = set(owner_files)
    for _, path, _, _ in tests:
        d = os.path.dirname(path)
        if d and d in owner_dirs and path not in other_files:
            scope.add(path)

    extra = 0
    extra_named = 0
    # Every test of every package must be able to fail, in the work packages' files or not.
    for line in hollow_report(tests):
        problems += 1
        print(line)
    for name, path, body, code in tests:
        if path not in scope:
            continue
        ids = [i for i in all_ids if holds_token(name, i)]
        if len(ids) > 1:
            problems += 1
            print(f"multi-id: {path}: {name} holds {len(ids)} ids")
        if not ids:
            extra += 1
            if name.startswith("extra::"):
                extra_named += 1

    label = " ".join(sorted(packages))
    print(f"{label}: {len(rows)} Rust tests, {len(rows) - len(missing)} ported, {len(missing)} missing")
    print(f"{label}: {extra} extra tests that port no Rust test ({extra_named} named extra::, {extra - extra_named} other)")

    # Every compiled test, in every package: ported or extra, never neither and never both.
    kinds = {k: 0 for k in ("ported", "extra", "unmarked", "mislabelled", "multi-id")}
    for name, path, body, code in tests:
        kind = classify(name, all_ids)
        kinds[kind] += 1
        if kind == "unmarked":
            problems += 1
            print(f"unmarked: {path}: {name} holds no tests.tsv id and is not named extra::")
        elif kind == "mislabelled":
            problems += 1
            print(f"mislabelled: {path}: {name} is named extra:: but holds a tests.tsv id")
        elif kind == "multi-id" and path not in scope:
            problems += 1
            print(f"multi-id: {path}: {name} holds more than one tests.tsv id")
    print(f"all tests: {len(tests)} compiled, {kinds['ported']} ported, {kinds['extra']} extra, "
          f"{kinds['unmarked']} unmarked, {kinds['mislabelled']} mislabelled, {kinds['multi-id']} multi-id, "
          f"{len(unmatched)} unmatched")
    return 1 if missing or problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
