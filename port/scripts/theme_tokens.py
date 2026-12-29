"""Print every gest theme token with its default style and the exact SGR bytes yansi 1.0.1 writes.

Usage: uv run --no-project python theme_tokens.py  > theme_tokens.md

Reads src/ui/style.rs: Palette::default_color, the Theme Default impl, style_mut (token key -> field)
and palette_for_token (token key -> palette slot). The SGR prefix follows yansi's order: attributes
(bold=1, dim=2, italic=3, underline=4) in that order, then background, then foreground, joined by ';'.
Every painted span ends with ESC[0m. A style with no attribute and no color writes no bytes.
"""

import re
import os
from pathlib import Path

# The gest source checkout: $GEST_SRC, else ../gest next to this repository.
GEST = Path(os.environ.get("GEST_SRC", Path(__file__).resolve().parents[2].parent / "gest"))
STYLE = GEST / "src/ui/style.rs"
ATTR = {"bold": 1, "dim": 2, "italic": 3, "underline": 4}


def main():
    src = STYLE.read_text()
    src = src[: src.index("#[cfg(test)]\nmod tests")]
    palette = {
        m.group(1): tuple(map(int, m.group(2, 3, 4)))
        for m in re.finditer(r"Self::(\w+) => Color::Rgb\((\d+), (\d+), (\d+)\)", src)
    }
    slot_key = dict(re.findall(r'Self::(\w+) => "([a-z.]+)"', src))
    body = src[src.index("fn style_mut") : src.index("pub fn global")]
    field_of, aliases = {}, {}
    for keys, field in re.findall(r'((?:"[a-z_.]+"\s*\|?\s*)+)=>\s*\{?\s*Some\(&mut self\.(\w+)\)', body):
        names = re.findall(r'"([a-z_.]+)"', keys)
        field_of[names[0]] = field
        aliases[names[0]] = names[1:]
    ptok = src[src.index("fn palette_for_token") :]
    slot_of = {k: v for k, v in re.findall(r'"([a-z_.]+)" => (?:Some\((\w+)\)|None)', ptok)}
    default_body = src[src.index("impl Default for Theme") : src.index("impl Theme {")]
    defaults = dict(re.findall(r"^\s+(\w+): (Style::[^\n]+),$", default_body, re.M))

    print("| token | alias | default style | SGR prefix | palette slot |")
    print("|---|---|---|---|---|")
    for key, field in field_of.items():
        expr = defaults[field]
        m = re.search(r"\.fg\(c\((\w+)\)\)", expr)
        rgb = palette[m.group(1)] if m else None
        m2 = re.search(r"\.fg\(Color::Rgb\((\d+), (\d+), (\d+)\)\)", expr)
        if m2:
            rgb = tuple(map(int, m2.groups()))
        attrs = re.findall(r"\.(bold|dim|italic|underline)\(\)", expr)
        parts = [str(ATTR[a]) for a in sorted(attrs, key=ATTR.get)]
        if rgb:
            parts.append("38;2;%d;%d;%d" % rgb)
        sgr = "`\\e[" + ";".join(parts) + "m`" if parts else "(none)"
        human = (f"fg {m.group(1)} " if m else "") + (f"#{rgb[0]:02X}{rgb[1]:02X}{rgb[2]:02X}" if rgb else "no color")
        human += "".join(f" +{a}" for a in attrs)
        slot = slot_of.get(key) or ""
        alias = ", ".join(f"`{a}`" for a in aliases[key])
        print(f"| `{key}` | {alias} | {human} | {sgr} | {slot_key.get(slot, '—') if slot else '—'} |")


if __name__ == "__main__":
    main()
