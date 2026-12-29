"""Shared lexical scanner for the gest Rust sources.

mask(text) returns text of the same length with comments, string and char literal contents
replaced by spaces (newlines kept), so brace matching and regexes work on code only.
"""

import re
import os
from pathlib import Path

# The gest source checkout: $GEST_SRC, else ../gest next to this repository.
GEST = Path(os.environ.get("GEST_SRC", Path(__file__).resolve().parents[2].parent / "gest"))


def mask(text):
    out = list(text)
    n = len(text)
    i = 0

    def blank(a, b):
        for k in range(a, b):
            if out[k] != "\n":
                out[k] = " "

    while i < n:
        c = text[i]
        if c == "/" and i + 1 < n and text[i + 1] == "/":
            j = text.find("\n", i)
            j = n if j < 0 else j
            blank(i, j)
            i = j
        elif c == "/" and i + 1 < n and text[i + 1] == "*":
            depth = 1
            j = i + 2
            while j < n and depth:
                if text.startswith("/*", j):
                    depth += 1
                    j += 2
                elif text.startswith("*/", j):
                    depth -= 1
                    j += 2
                else:
                    j += 1
            blank(i, j)
            i = j
        elif c in "rb" and re.match(r"(br|r)#*\"", text[i:i + 300]) and (i == 0 or not (text[i - 1].isalnum() or text[i - 1] == "_")):
            m = re.match(r"(br|r)(#*)\"", text[i:])
            hashes = m.group(2)
            start = i + m.end()
            end = text.find('"' + hashes, start)
            end = n if end < 0 else end
            blank(start, end)
            i = end + 1 + len(hashes)
        elif c == '"' or (c == "b" and i + 1 < n and text[i + 1] == '"' and (i == 0 or not text[i - 1].isalnum())):
            j = i + (2 if c == "b" else 1)
            start = j
            while j < n and text[j] != '"':
                j += 2 if text[j] == "\\" else 1
            blank(start, j)
            i = j + 1
        elif c == "'":
            # char literal or lifetime
            if i + 1 < n and text[i + 1] == "\\":
                j = i + 2
                while j < n and text[j] != "'":
                    j += 1
                blank(i + 1, j)
                i = j + 1
            elif i + 2 < n and text[i + 2] == "'":
                blank(i + 1, i + 2)
                i += 3
            else:
                i += 1
        else:
            i += 1
    return "".join(out)


def match_brace(masked, open_idx):
    """Index of the brace matching masked[open_idx] == '{'."""
    depth = 0
    for k in range(open_idx, len(masked)):
        ch = masked[k]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return k
    return len(masked) - 1


def line_of(text, idx):
    return text.count("\n", 0, idx) + 1


def item_end(masked, start):
    """End index of the item starting at start: matching } of the first { or the first ; (whichever first)."""
    k = start
    while k < len(masked):
        if masked[k] == ";":
            return k
        if masked[k] == "{":
            return match_brace(masked, k)
        k += 1
    return len(masked) - 1


ATTR_RE = re.compile(r"#\[")


def skip_attrs(masked, idx):
    """Skip whitespace and further attributes after idx; return start of the item."""
    k = idx
    while True:
        while k < len(masked) and masked[k].isspace():
            k += 1
        if masked.startswith("#[", k):
            depth = 0
            while k < len(masked):
                if masked[k] == "[":
                    depth += 1
                elif masked[k] == "]":
                    depth -= 1
                    if depth == 0:
                        k += 1
                        break
                k += 1
        else:
            return k


def cfg_test_ranges(masked):
    """List of (start_idx, end_idx) covering items gated by #[cfg(test)]."""
    ranges = []
    for m in re.finditer(r"#\[cfg\(test\)\]", masked):
        s = skip_attrs(masked, m.end())
        e = item_end(masked, s)
        ranges.append((m.start(), e))
    return ranges


def inline_mods(masked):
    """List of (name, open_idx, close_idx) for every `mod name {` block."""
    res = []
    for m in re.finditer(r"\bmod\s+([A-Za-z_][A-Za-z0-9_]*)\s*\{", masked):
        o = m.end() - 1
        res.append((m.group(1), o, match_brace(masked, o)))
    return res


def rust_files():
    files = sorted(p for p in (GEST / "src").rglob("*.rs"))
    return files


def module_path(rel):
    """Module path for a src file relative to gest root, e.g. src/store/repo/task.rs -> store::repo::task."""
    parts = list(Path(rel).with_suffix("").parts)
    assert parts[0] == "src"
    parts = parts[1:]
    if parts == ["main"]:
        return ""
    return "::".join(parts)


def integration_module_path(rel):
    parts = list(Path(rel).with_suffix("").parts)
    # tests/integration/commands/artifact/when_x.rs
    if parts[:2] == ["tests", "integration"]:
        parts = parts[2:]
        if parts == ["main"]:
            return "integration", ""
        return "integration", "::".join(parts)
    # tests/install.rs, tests/release.rs
    return parts[1], ""
