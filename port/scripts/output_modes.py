"""Per-command output matrix for gest: output flags, print helpers, pager, prompts and ui components.

Usage: uv run --no-project python output_modes.py  > output_modes.md

Scans src/cli/commands/**/*.rs and src/actions/*.rs with test modules removed. Columns:
- flags: `json::Flags` flattened into the command (gives -j/--json, -q/--quiet, -r/--raw)
- helpers: the json::Flags print_* methods and direct `.json` / `.quiet` / `.raw` checks the file calls
- pager: calls io::pager::page
- confirm: calls prompt::confirm_destructive (has --yes)
- components: ui component names the file mentions
- stdout/stderr: count of println!/print! and eprintln!/eprint! calls
"""

import re
import os
from pathlib import Path

# The gest source checkout: $GEST_SRC, else ../gest next to this repository.
GEST = Path(os.environ.get("GEST_SRC", Path(__file__).resolve().parents[2].parent / "gest"))
COMPONENTS = (
    "ArtifactDetail ArtifactListView Banner ConfirmPrompt ErrorMessage FieldList IterationDetail "
    "IterationGraphView IterationListView MetaGet ProjectListView ProjectShow SearchResults SuccessMessage "
    "Summary TaskDetail TaskListView UpdateNotice Value Id Tag Title Label Separator"
).split()


def strip_tests(text):
    m = re.search(r"^#\[cfg\(test\)\]\s*\nmod tests", text, re.M)
    return text[: m.start()] if m else text


def main():
    files = sorted((GEST / "src/cli/commands").rglob("*.rs")) + sorted((GEST / "src/actions").glob("*.rs"))
    print("| file | flags | helpers | pager | confirm | components | stdout | stderr |")
    print("|---|---|---|---|---|---|---|---|")
    for f in files:
        t = strip_tests(f.read_text())
        flags = "yes" if re.search(r"json::Flags|\bFlags\b", t) else ""
        helpers = sorted(set(re.findall(r"\.(print_\w+)\(", t)))
        modes = sorted(set(re.findall(r"output\.(json|quiet|raw)\b", t)))
        pager = "yes" if "pager::page" in t else ""
        confirm = "yes" if "confirm_destructive" in t else ""
        comps = [c for c in COMPONENTS if re.search(rf"\b{c}\b", t)]
        out = len(re.findall(r"\bprint(ln)?!\(", t))
        err = len(re.findall(r"\beprint(ln)?!\(", t))
        if not (flags or helpers or pager or confirm or comps or out or err):
            continue
        rel = f.relative_to(GEST / "src")
        h = ", ".join(helpers + [f".{m}" for m in modes])
        print(f"| {rel} | {flags} | {h} | {pager} | {confirm} | {', '.join(comps)} | {out or ''} | {err or ''} |")


if __name__ == "__main__":
    main()
