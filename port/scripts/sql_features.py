"""Extract every SQL string literal from gest src/** and flag SQL features beyond basic CRUD.

Usage: python3 sql_features.py [--all-literals OUT.tsv] > features.md

Each Rust string literal (plain, raw, byte) is found with rustscan.mask, unescaped for
backslash-newline continuations, and kept when it looks like SQL. Literals inside
#[cfg(test)] items are marked test=1. Output is a Markdown table per feature.
"""

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from rustscan import GEST, cfg_test_ranges, line_of, mask, rust_files  # noqa: E402

LIT_RE = re.compile(r'(br|r|b)?(#*)"[^"]*"\2')

SQL_HINT = re.compile(
    r"\b(SELECT|INSERT|UPDATE|DELETE\s+FROM|CREATE\s+(TABLE|INDEX|UNIQUE|TRIGGER|VIRTUAL)|ALTER\s+TABLE|"
    r"PRAGMA|BEGIN|COMMIT|ROLLBACK|SAVEPOINT|RELEASE|DROP\s+TABLE|WITH\s+RECURSIVE)\b"
)

FEATURES = [
    ("FTS (fts3/4/5, MATCH)", r"\bfts[345]\b|\bMATCH\b|VIRTUAL\s+TABLE"),
    ("JSON functions", r"\bjson(_\w+)?\s*\(|->>|\bjson_each\b|\bjson_tree\b"),
    ("Triggers", r"\bCREATE\s+TRIGGER\b|\bRAISE\s*\("),
    ("CTE (WITH)", r"\bWITH\s+(RECURSIVE\s+)?\w+\s*(\([^)]*\))?\s+AS\s*\("),
    ("RETURNING", r"\bRETURNING\b"),
    ("UPSERT ON CONFLICT", r"\bON\s+CONFLICT\b"),
    ("INSERT OR IGNORE/REPLACE", r"\bINSERT\s+OR\s+(IGNORE|REPLACE|ABORT|FAIL|ROLLBACK)\b|\bREPLACE\s+INTO\b"),
    ("Date/time functions", r"\b(strftime|datetime|julianday|unixepoch|date|time)\s*\(|CURRENT_TIMESTAMP"),
    ("COLLATE", r"\bCOLLATE\b"),
    ("LIKE / GLOB / ESCAPE", r"\bLIKE\b|\bGLOB\b|\bESCAPE\b"),
    ("Window functions", r"\bOVER\s*\(|\bPARTITION\s+BY\b|\bROW_NUMBER\b|\bRANK\s*\("),
    ("PRAGMA", r"\bPRAGMA\b"),
    ("Transactions / savepoints", r"\bBEGIN\b|\bCOMMIT\b|\bROLLBACK\b|\bSAVEPOINT\b|\bRELEASE\b"),
    ("FK cascade actions", r"\bON\s+(DELETE|UPDATE)\s+(CASCADE|SET\s+NULL|SET\s+DEFAULT|RESTRICT)\b"),
    ("Aggregates / GROUP BY / HAVING", r"\bGROUP\s+BY\b|\bHAVING\b|\bgroup_concat\s*\("),
    ("String functions (lower/upper/substr/instr/replace/trim)", r"\b(lower|upper|substr|instr|replace|trim|length|ltrim|rtrim|printf|format)\s*\("),
    ("COALESCE / IFNULL / NULLIF / CASE", r"\b(COALESCE|IFNULL|NULLIF)\s*\(|\bCASE\s+WHEN\b|\bCASE\b"),
    ("UNION / INTERSECT / EXCEPT", r"\bUNION\b|\bINTERSECT\b|\bEXCEPT\b"),
    ("Subquery IN (SELECT ...) / EXISTS", r"\bIN\s*\(\s*SELECT\b|\bEXISTS\s*\("),
    ("DISTINCT", r"\bDISTINCT\b"),
    ("LIMIT / OFFSET", r"\bLIMIT\b|\bOFFSET\b"),
    ("ALTER TABLE", r"\bALTER\s+TABLE\b"),
    ("DDL (CREATE TABLE/INDEX)", r"\bCREATE\s+(TABLE|INDEX|UNIQUE\s+INDEX)\b"),
    ("sqlite_master / schema introspection", r"sqlite_master|sqlite_schema|pragma_\w+\("),
    ("ESCAPE-less LIKE with || concatenation", r"\|\|"),
    ("Dynamic SQL (format! placeholders)", r"\{[a-z_]*\}"),
]


def unescape(s):
    # Rust: backslash-newline skips the newline and leading whitespace of the next line.
    s = re.sub(r"\\\n\s*", "", s)
    return s.replace('\\"', '"').replace("\\n", "\n").replace("\\t", "\t")


def literals(path):
    text = path.read_text()
    masked = mask(text)
    tests = cfg_test_ranges(masked)
    for m in LIT_RE.finditer(masked):
        start, end = m.start(), m.end()
        raw = text[start:end]
        prefix = m.group(1) or ""
        hashes = m.group(2)
        body = raw[len(prefix) + len(hashes) + 1 : len(raw) - 1 - len(hashes)]
        if "r" not in prefix:
            body = unescape(body)
        in_test = any(a <= start <= b for a, b in tests) or "/tests/" in str(path)
        yield line_of(text, start), body, in_test


START_KW = re.compile(
    r"^\s*(SELECT|INSERT|UPDATE|DELETE|CREATE|PRAGMA|BEGIN|COMMIT|ROLLBACK|SAVEPOINT|RELEASE|ALTER|WITH|DROP|REPLACE)\b"
)
FRAGMENT = re.compile(r"\b(FROM|INTO|SET|WHERE|VALUES|JOIN|ORDER BY|GROUP BY|AND|OR|LIMIT|LIKE|IN|EXISTS|NOT|LOWER|UPPER|IS)\b.*(\?\d*|\{\w*\})", re.S)


def is_sql(body):
    """A literal that starts with a SQL keyword, or a SQL fragment with a bind placeholder."""
    if START_KW.match(body):
        return True
    if SQL_HINT.search(body) and re.search(r"\b(FROM|INTO|SET|WHERE|VALUES|TABLE)\b", body):
        return True
    return bool(FRAGMENT.search(body)) and body.upper() != body.lower() and not re.search(r"[a-z]{4,} [a-z]{4,} [a-z]{4,}", body.split("?")[0])


def main():
    out_all = None
    if "--all-literals" in sys.argv:
        out_all = Path(sys.argv[sys.argv.index("--all-literals") + 1])
    rows = []
    for p in rust_files():
        rel = p.relative_to(GEST)
        for line, body, in_test in literals(p):
            if is_sql(body):
                rows.append((str(rel), line, in_test, body))
    if out_all:
        with out_all.open("w") as f:
            f.write("file\tline\ttest\tsql\n")
            for rel, line, t, body in rows:
                f.write(f"{rel}\t{line}\t{int(t)}\t{' '.join(body.split())}\n")
    print(f"# SQL literals in gest src: {len(rows)} total, {sum(1 for r in rows if not r[2])} outside tests\n")
    for name, pat in FEATURES:
        rx = re.compile(pat, re.IGNORECASE if name.startswith(("Date", "String", "JSON", "COALESCE")) else 0)
        hits = [r for r in rows if rx.search(r[3])]
        prod = [r for r in hits if not r[2]]
        print(f"## {name}: {len(prod)} prod, {len(hits) - len(prod)} test\n")
        if not hits:
            print("none\n")
            continue
        print("| where | test | match | sql (first 160 chars) |\n|---|---|---|---|")
        for rel, line, t, body in hits:
            mt = rx.search(body).group(0).replace("|", "\\|")
            sql = " ".join(body.split())[:160].replace("|", "\\|")
            print(f"| {rel}:{line} | {'y' if t else ''} | `{mt}` | `{sql}` |")
        print()


if __name__ == "__main__":
    main()
