#!/usr/bin/env python3
"""Write port/tests.tsv: one row per test in gest (Rust unit + integration + release/install + JS).

Usage: python3 port/scripts/tests.py
Reads port/tests.cargo-list.txt and port/tests.rust-baseline.txt when present to fill notes.
"""

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from rustscan import GEST, mask, inline_mods, module_path, integration_module_path, line_of, match_brace  # noqa: E402
from packages import package_of  # noqa: E402

PORT = Path(__file__).resolve().parent.parent
ATTR = re.compile(r"#\[(test|tokio::test)\b[^\]]*\]")


def tests_in(rel):
    text = (GEST / rel).read_text()
    masked = mask(text)
    if rel.startswith("src/"):
        target, base = "gest", module_path(rel)
        kind = "unit"
    else:
        target, base = integration_module_path(rel)
        kind = "integration" if target == "integration" else "script"
    mods = inline_mods(masked)
    rows = []
    for m in ATTR.finditer(masked):
        fm = re.compile(r"((?:#\[[^\]]*\]\s*)*)(pub(\([^)]*\))?\s+)?(async\s+)?fn\s+([A-Za-z_][A-Za-z0-9_]*)").match(masked, m.end() + len(masked[m.end():]) - len(masked[m.end():].lstrip()))
        if not fm:
            raise SystemExit(f"no fn after test attr at {rel}:{line_of(text, m.start())}")
        name = fm.group(5)
        is_async = bool(fm.group(4)) or m.group(1) == "tokio::test"
        enclosing = [n for n, o, c in sorted(mods, key=lambda t: t[1]) if o < m.start() < c]
        path = "::".join(p for p in [base] + enclosing + [name] if p)
        attrs = masked[m.start():fm.start(5)]
        body_open = masked.find("{", fm.end())
        body = text[body_open:match_brace(masked, body_open) + 1]
        notes = []
        if "#[ignore" in attrs:
            notes.append("ignored")
        if "should_panic" in attrs:
            notes.append("should_panic")
        if "flavor" in text[m.start():m.end()]:
            notes.append("tokio multi_thread")
        snap = bool(re.search(r"assert_(debug_|json_|yaml_|display_)?snapshot!|insta::", body))
        for kw, note in [("Command::cargo_bin", "runs gest binary"), ("cargo_bin", "runs gest binary"),
                         ("temp_env", "sets env vars"), ("TcpListener", "binds a TCP port"),
                         ("tower::", "drives axum router in-process"), ("oneshot(", "drives axum router in-process"),
                         ("UnixListener", "unix socket"), ("UnixStream", "unix socket"),
                         ("\"git\"", "runs git"), ("\"just\"", "runs just"), ("\"uv\"", "runs uv"),
                         ("\"sh\"", "runs sh")]:
            if kw in body and note not in notes:
                notes.append(note)
        rows.append(dict(id=f"{target}::{path}", file=rel, line=line_of(text, m.start()), name=name, kind=kind,
                         work_package=package_of(rel), is_async="y" if is_async else "n",
                         snap="y" if snap else "n", notes=notes))
    return rows


def js_tests():
    rows = []
    for f in sorted((GEST / "tests/js").glob("*.js")):
        rel = str(f.relative_to(GEST))
        target_tpl = {"forms_preview": "templates/forms.js", "live_update_draft": "templates/live.js"}.get(f.stem, "?")
        rows.append(dict(id=f"js::{f.stem}", file=rel, line=1, name=f.stem, kind="js", work_package=package_of(rel),
                         is_async="n", snap="n", notes=[f"node {rel} {target_tpl} (CI lint job; not run by cargo)"]))
    return rows


def main():
    files = sorted(str(p.relative_to(GEST)) for p in list((GEST / "src").rglob("*.rs")) + list((GEST / "tests").rglob("*.rs")))
    rows = []
    for rel in files:
        rows.extend(tests_in(rel))
    rows.extend(js_tests())
    ids = [r["id"] for r in rows]
    dup = {i for i in ids if ids.count(i) > 1}
    assert not dup, dup
    # baseline status, if recorded
    base = {}
    bp = PORT / "tests.rust-baseline.txt"
    if bp.exists():
        for line in bp.read_text().splitlines():
            parts = line.split("\t")
            if len(parts) >= 2 and "::" in parts[0]:
                base[parts[0]] = parts[1]
    for r in rows:
        st = base.get(r["id"])
        if st and st != "ok":
            r["notes"].append(f"baseline:{st}")
    out = ["\t".join(["id", "file", "line", "name", "kind", "work_package", "async", "uses_snapshot", "notes"])]
    for r in rows:
        out.append("\t".join([r["id"], r["file"], str(r["line"]), r["name"], r["kind"], r["work_package"],
                              r["is_async"], r["snap"], "; ".join(r["notes"])]))
    (PORT / "tests.tsv").write_text("\n".join(out) + "\n")
    print(len(rows), "tests")


if __name__ == "__main__":
    main()
