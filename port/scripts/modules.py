#!/usr/bin/env python3
"""Scan gest/src and write port/modules.json: per file line counts, crate deps, external crates.

Usage: python3 port/scripts/modules.py   (writes port/modules.json)
"""

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from rustscan import GEST, mask, cfg_test_ranges, inline_mods, module_path, line_of  # noqa: E402

PORT = Path(__file__).resolve().parent.parent

CARGO = (GEST / "Cargo.toml").read_text()
EXT = set()
section = None
for line in CARGO.splitlines():
    s = line.strip()
    if s.startswith("["):
        section = s
        m = re.match(r"\[(dev-)?dependencies\.([A-Za-z0-9_-]+)\]", s)
        if m:
            EXT.add(m.group(2).replace("-", "_"))
        continue
    if section in ("[dependencies]", "[dev-dependencies]"):
        m = re.match(r"([A-Za-z0-9_-]+)\s*=", s)
        if m:
            EXT.add(m.group(1).replace("-", "_"))
EXT |= {"std"}

IDENT = r"[A-Za-z_][A-Za-z0-9_]*"


def parse_use_tree(s):
    """Expand a use tree string (no 'use', no ';') into list of (path_segments, alias)."""
    s = re.sub(r"\s+", "", s)
    res = []

    def parse(prefix, t):
        # split t at top-level commas
        depth = 0
        cur = ""
        items = []
        for ch in t:
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
            if ch == "," and depth == 0:
                items.append(cur)
                cur = ""
            else:
                cur += ch
        if cur:
            items.append(cur)
        for it in items:
            if not it:
                continue
            b = it.find("{")
            if b >= 0:
                head = it[:b].rstrip(":")
                inner = it[b + 1:it.rfind("}")]
                segs = [x for x in head.split("::") if x]
                parse(prefix + segs, inner)
            else:
                alias = None
                if "as" in it and re.search(r"(?<=[A-Za-z0-9_*])as(?=[A-Za-z_])", it):
                    it, alias = re.split(r"(?<=[A-Za-z0-9_*])as(?=[A-Za-z_])", it, maxsplit=1)
                segs = [x for x in it.split("::") if x]
                res.append((prefix + segs, alias))

    parse([], s)
    return res


masks, tranges_by = {}, {}


def collect(files):
    data = {}
    for f in files:
        rel = str(f.relative_to(GEST))
        text = f.read_text()
        masked = mask(text)
        mp = module_path(rel)
        nlines = text.count("\n") + (0 if text.endswith("\n") else 1)
        tranges = cfg_test_ranges(masked)
        test_lines = set()
        for a, b in tranges:
            for ln in range(line_of(text, a), line_of(text, b) + 1):
                test_lines.add(ln)
        mods = inline_mods(masked)

        def in_test(idx):
            return any(a <= idx <= b for a, b in tranges)

        def enclosing_inline(idx):
            return [name for name, o, c in mods if o < idx < c]

        uses = []  # (idx, segments, alias, is_pub)
        for m in re.finditer(r"\b(pub(\([^)]*\))?\s+)?use\s+([^;]*);", masked):
            for segs, alias in parse_use_tree(m.group(3)):
                uses.append((m.start(), segs, alias, bool(m.group(1))))
        inline = []
        for m in re.finditer(r"(?<![A-Za-z0-9_:])((?:crate|super|self)(?:::" + IDENT + r")+)", masked):
            inline.append((m.start(), m.group(1).split("::")))
        ext_code, ext_test = set(), set()
        for m in re.finditer(r"(?<![A-Za-z0-9_:.])(" + IDENT + r")::", masked):
            name = m.group(1)
            if name in EXT and name != "std":
                (ext_test if in_test(m.start()) else ext_code).add(name)
        for idx, segs, alias, _ in uses:
            if segs and segs[0] in EXT and segs[0] != "std":
                (ext_test if in_test(idx) else ext_code).add(segs[0])
        # derive/attribute macros used without path are covered by `use`.
        ncode_lines = nlines - len(test_lines)
        refs = []
        for idx, segs, alias, is_pub in uses:
            refs.append((idx, segs, alias, is_pub, "use"))
        for idx, segs in inline:
            refs.append((idx, segs, None, False, "inline"))
        masks[rel] = masked
        tranges_by[rel] = tranges
        data[rel] = dict(
            module=mp, lines=nlines, test_lines=len(test_lines), code_lines=ncode_lines,
            ext_code=sorted(ext_code), ext_test=sorted(ext_test - ext_code),
            _refs=[(r[0], r[1], r[2], r[3], in_test(r[0]), enclosing_inline(r[0])) for r in refs],
        )
    return data


def absolutize(mp, segs, inl):
    """Turn crate/super/self path into absolute module segments list (without 'crate')."""
    base = (mp.split("::") if mp else []) + inl
    out = list(base)
    i = 0
    if not segs:
        return None
    if segs[0] == "crate":
        out = []
        i = 1
    elif segs[0] in ("super", "self"):
        while i < len(segs) and segs[i] in ("super", "self"):
            if segs[i] == "super":
                out = out[:-1]
            i += 1
    else:
        return None
    return out + segs[i:]


def main():
    files = sorted((GEST / "src").rglob("*.rs"))
    data = collect(files)
    modfile = {d["module"]: rel for rel, d in data.items()}
    # re-export map: module -> {name: absolute segs}
    reexp = {}
    for rel, d in data.items():
        mp = d["module"]
        mp_l = mp.split("::") if mp else []
        r = {}
        for idx, segs, alias, is_pub, in_t, inl in d["_refs"]:
            if not is_pub or in_t or inl:
                continue
            if segs[0] in ("crate", "super", "self"):
                a = absolutize(mp, segs, [])
            elif segs[0] in EXT:
                continue
            else:
                a = mp_l + segs  # child module path e.g. `pub use id::Id`
            if a is None or not a or a[-1] == "*":
                if a and a[-1] == "*":
                    r.setdefault("*", []).append(a[:-1])
                continue
            r[alias or a[-1]] = a
        reexp[mp] = r

    def resolve(a, depth=0):
        """Longest module prefix of a; follow re-exports of the remaining ident."""
        for k in range(len(a), -1, -1):
            m = "::".join(a[:k])
            if m in modfile:
                rest = a[k:]
                if rest and depth < 8:
                    name = rest[0]
                    tgt = reexp.get(m, {}).get(name)
                    if tgt and tgt != a[:k + 1]:
                        return resolve(tgt + rest[1:], depth + 1)
                    for glob in reexp.get(m, {}).get("*", []):
                        g = resolve(glob + [name], depth + 1)
                        if g != "::".join(glob) and g in modfile:
                            # only accept if glob target module contains name as a submodule
                            pass
                return m
        return ""

    out = {}
    for rel, d in data.items():
        mp = d["module"]
        code_deps, test_deps = set(), set()
        for idx, segs, alias, is_pub, in_t, inl in d["_refs"]:
            a = absolutize(mp, segs, inl)
            if a is None:
                # `use foo::bar` where foo is a child module (2018 relative path) inside this file
                if segs[0] not in EXT and not in_t and not inl:
                    cand = (mp.split("::") if mp else []) + segs
                    a = cand
                else:
                    continue
            if a and a[-1] in ("*", "self"):
                a = a[:-1]
            tgt = resolve(a)
            if tgt == mp:
                continue
            # a parent module that only declares this file is not a real dependency
            (test_deps if in_t else code_deps).add(tgt)
        test_deps -= code_deps
        # inline paths through an imported module alias, e.g. `use crate::store::repo;` then `repo::task::x`
        text_masked = masks[rel]
        aliases = {}
        for idx, segs, alias, is_pub, in_t, inl in d["_refs"]:
            a = absolutize(mp, segs, inl)
            if a is None:
                continue
            if a and a[-1] == "self":
                a = a[:-1]
            if "::".join(a) in modfile and a:
                aliases[alias or a[-1]] = a
        for m in re.finditer(r"\bmod\s+(" + IDENT + r")\s*;", text_masked):
            child = (mp.split("::") if mp else []) + [m.group(1)]
            if "::".join(child) in modfile:
                aliases.setdefault(m.group(1), child)
        for name, a in aliases.items():
            for m in re.finditer(r"(?<![A-Za-z0-9_:])" + re.escape(name) + r"((?:::" + IDENT + r")+)", text_masked):
                full = a + m.group(1).split("::")[1:]
                tgt = resolve(full)
                if tgt == mp:
                    continue
                in_t = any(x <= m.start() <= y for x, y in tranges_by[rel])
                (test_deps if in_t else code_deps).add(tgt)
        test_deps -= code_deps
        out[rel] = dict(module=mp, lines=d["lines"], code_lines=d["code_lines"], test_lines=d["test_lines"],
                        crate_deps=sorted(code_deps), crate_test_deps=sorted(test_deps),
                        ext=d["ext_code"], ext_test=d["ext_test"])
    (PORT / "modules.json").write_text(json.dumps(out, indent=1))
    print(f"{len(out)} files, {sum(v['lines'] for v in out.values())} lines")


if __name__ == "__main__":
    main()
