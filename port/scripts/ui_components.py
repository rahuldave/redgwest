"""List every gest ui component and the commands that use it.

Usage: uv run --no-project python ui_components.py  > ui_components.md

For each file under src/ui/components/{atoms,molecules,views}/ it prints the exported name (from the
`pub use x::Component as Name` lines in atoms.rs, molecules.rs and views.rs), every `pub struct` with
file:line, the line of its `impl Display`, and the files under src/cli/commands/** and src/actions/**
(test modules removed) that name the component.
"""

import re
import os
from pathlib import Path

# The gest source checkout: $GEST_SRC, else ../gest next to this repository.
GEST = Path(os.environ.get("GEST_SRC", Path(__file__).resolve().parents[2].parent / "gest"))
COMP = GEST / "src/ui/components"


def strip_tests(text):
    m = re.search(r"^#\[cfg\(test\)\]\s*\nmod tests", text, re.M)
    return text[: m.start()] if m else text


def exports():
    names = {}
    for tier in ("atoms", "molecules", "views"):
        src = (COMP / f"{tier}.rs").read_text()
        for mod, body in re.findall(r"pub use (\w+)::(\{[^}]*\}|[^;]+);", src):
            for alias in re.findall(r"Component as (\w+)", body):
                names[(tier, mod)] = alias
    return names


def users(name):
    hits = []
    for root in ("src/cli/commands", "src/actions", "src/cli.rs", "src/main.rs"):
        p = GEST / root
        files = [p] if p.is_file() else sorted(p.rglob("*.rs"))
        for f in files:
            if re.search(rf"\b{name}\b", strip_tests(f.read_text())):
                hits.append(str(f.relative_to(GEST / "src")))
    return hits


def main():
    names = exports()
    print("| tier | name | struct (file:line) | Display impl line | used by (src/...) |")
    print("|---|---|---|---|---|")
    for tier in ("atoms", "molecules", "views"):
        for f in sorted((COMP / tier).glob("*.rs")):
            text = strip_tests(f.read_text())
            lines = text.split("\n")
            rel = f.relative_to(GEST)
            structs = [(i + 1, m.group(1)) for i, l in enumerate(lines) if (m := re.match(r"pub struct (\w+)", l))]
            disp = [i + 1 for i, l in enumerate(lines) if re.match(r"impl(<[^>]*>)? (fmt::)?Display for", l)]
            name = names.get((tier, f.stem), f.stem)
            used = users(name) if name != f.stem else []
            for ln, s in structs:
                label = name if s == "Component" else s
                print(
                    f"| {tier} | {label} | {rel}:{ln} | {disp[0] if disp and s == 'Component' else ''} |"
                    f" {', '.join(used) if s == 'Component' else ''} |"
                )


if __name__ == "__main__":
    main()
