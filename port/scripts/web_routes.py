#!/usr/bin/env python3
"""Print the route table of gest's web server as Markdown, extracted from the Rust source.

Usage: python3 port/scripts/web_routes.py [--json]

Reads `fn router` in src/web.rs, finds each handler fn under src/web/, and reports per route:
method, path, handler, file:line, extractors (Path/Query/Form/Bytes/State), the Deserialize struct
behind Query/Form with its fields, the askama template structs it builds (following calls to
helper fns in the same file), redirect targets, web::Error variants and StatusCodes it can return,
and the declared return type. Also prints the middleware layers in source order.
"""

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from rustscan import GEST, mask, match_brace, line_of, cfg_test_ranges  # noqa: E402

WEB = GEST / "src" / "web"
WEB_RS = GEST / "src" / "web.rs"


def load(path):
    text = path.read_text()
    masked = mask(text)
    tests = cfg_test_ranges(masked)
    return text, masked, tests


def in_tests(idx, tests):
    return any(a <= idx <= b for a, b in tests)


FN_RE = re.compile(r"\b(pub(?:\([^)]*\))?\s+)?(async\s+)?fn\s+([A-Za-z_][A-Za-z0-9_]*)\s*(<[^{(]*>)?\s*\(")


def functions(path):
    """name -> dict(file, line, sig, body, body_start) for non-test fns in path."""
    text, masked, tests = load(path)
    out = {}
    for m in FN_RE.finditer(masked):
        if in_tests(m.start(), tests):
            continue
        brace = masked.find("{", m.end())
        semi = masked.find(";", m.end())
        if brace < 0 or (0 <= semi < brace):
            continue
        end = match_brace(masked, brace)
        out[m.group(3)] = {
            "file": str(path.relative_to(GEST)),
            "line": line_of(text, m.start()),
            "sig": re.sub(r"\s+", " ", text[m.start():brace]).strip(),
            "body": text[brace:end + 1],
            "mbody": masked[brace:end + 1],
        }
    return out


STRUCT_RE = re.compile(r"\bstruct\s+([A-Za-z_][A-Za-z0-9_]*)\s*(\{|;)")


def structs(path):
    """name -> dict(file, line, attrs, fields[(name, type, doc)], template) for non-test structs."""
    text, masked, tests = load(path)
    out = {}
    for m in STRUCT_RE.finditer(masked):
        if in_tests(m.start(), tests):
            continue
        # attributes: scan back over lines starting with #[ or ///
        head = text[:m.start()]
        lines = head.split("\n")
        attrs = []
        k = len(lines) - 2
        while k >= 0 and lines[k].strip().startswith(("#[", "///", "//!")) is True and not lines[k].strip().startswith("//!"):
            attrs.append(lines[k].strip())
            k -= 1
        attrs.reverse()
        tpl = None
        for a in attrs:
            t = re.search(r'template\(\s*path\s*=\s*"([^"]+)"', a)
            if t:
                tpl = t.group(1)
        fields = []
        if m.group(2) == "{":
            o = m.end() - 1
            c = match_brace(masked, o)
            body = text[o + 1:c]
            mbody = masked[o + 1:c]
            doc = []
            pos = 0
            for raw, mraw in zip(body.split("\n"), mbody.split("\n")):
                s = raw.strip()
                if s.startswith("///"):
                    doc.append(s[3:].strip())
                    continue
                fm = re.match(r"\s*(?:pub(?:\([^)]*\))?\s+)?([a-z_][a-z0-9_]*)\s*:\s*(.+?),?\s*$", mraw)
                if fm and not s.startswith("#["):
                    ftype = re.match(r"\s*(?:pub(?:\([^)]*\))?\s+)?[a-z_][a-z0-9_]*\s*:\s*(.+?),?\s*$", raw).group(1)
                    fields.append((fm.group(1), ftype, " ".join(doc)))
                    doc = []
                elif s.startswith("#["):
                    if "rename" in s:
                        doc.append("serde " + s)
                pos += 1
        out[m.group(1)] = {
            "file": str(path.relative_to(GEST)),
            "line": line_of(text, m.start()),
            "attrs": attrs,
            "fields": fields,
            "template": tpl,
            "deserialize": any("Deserialize" in a for a in attrs),
            "serialize": any("Serialize" in a and "Deserialize" not in a.replace("Serialize,", "") or "Serialize)" in a for a in attrs),
        }
    return out


def web_files():
    return [WEB_RS] + sorted(WEB.rglob("*.rs"))


def collect():
    fns = {}
    fn_by_file = {}
    sts = {}
    for p in web_files():
        f = functions(p)
        fn_by_file[str(p.relative_to(GEST))] = f
        for k, v in f.items():
            fns.setdefault(k, v)
        sts.update(structs(p))
    return fns, fn_by_file, sts


def router_routes():
    text, masked, _ = load(WEB_RS)
    m = re.search(r"fn router\s*\(", masked)
    o = masked.find("{", m.end())
    c = match_brace(masked, o)
    body = text[o:c + 1]
    routes = []
    for rm in re.finditer(r"\.route\(\s*\"([^\"]+)\"\s*,\s*(.*?)\)\s*(?=\n\s*(?://|\.))", body, re.S):
        path = rm.group(1)
        chain = re.sub(r"\s+", "", rm.group(2))
        for mm in re.finditer(r"(?:axum::routing::|\.)(get|post|put|patch|delete)\(([A-Za-z_:]+)\)", chain):
            handler = mm.group(2).split("::")[-1]
            routes.append((mm.group(1).upper(), path, handler, mm.group(2), line_of(text, o + rm.start())))
    fb = re.search(r"\.fallback\(([A-Za-z_:]+)\)", body)
    layers = [(re.sub(r"\s+", " ", lm.group(1))[:90], line_of(text, o + lm.start()))
              for lm in re.finditer(r"\.layer\((.*?)\)\n", body, re.S)]
    layer_names = []
    for lm in re.finditer(r"\.layer\(", body):
        seg = body[lm.end():lm.end() + 300]
        n = re.search(r"(sync_export::export_after_write|request_log::log_request|security_headers::add_security_headers|nonce::attach_nonce|csrf::csrf_layer)", seg)
        layer_names.append((n.group(1) if n else "?", line_of(text, o + lm.start())))
    return routes, (fb.group(1) if fb else None), layer_names


EXTRACT_RE = re.compile(r"(State|Path|Query|Form|Json)\(\s*([a-z_]+)\s*\)\s*:\s*(?:State|Path|Query|Form|Json)<([^>]+)>|([a-z_]+)\s*:\s*(Bytes|HeaderMap|Request)")


def extractors(sig):
    out = []
    for m in EXTRACT_RE.finditer(sig):
        if m.group(1):
            out.append((m.group(1), m.group(3).strip()))
        else:
            out.append((m.group(5), ""))
    return out


def ret_type(sig):
    m = re.search(r"->\s*(.+)$", sig)
    return m.group(1).strip() if m else "()"


def walk(fname, fninfo, file_fns, templates, seen=None, depth=0):
    """Collect facts from fname's body and same-file helpers it calls."""
    seen = seen or set()
    facts = {"templates": [], "redirects": [], "errors": set(), "status": set(), "helpers": [], "form_keys": [], "content_type": set()}
    if fname in seen or depth > 3:
        return facts
    seen.add(fname)
    body = fninfo["body"]
    mbody = fninfo["mbody"]
    for t in templates:
        if re.search(r"\b" + t + r"\s*\{", mbody) or re.search(r"\b" + t + r"\s*\.render", mbody) or re.search(r"\b" + t + r"\b(?!\s*::)", mbody) and t == "NotFoundTemplate":
            facts["templates"].append(t)
    for m in re.finditer(r"Redirect::(to|permanent|temporary)\(", body):
        facts["redirects"].append((m.group(1), re.sub(r"\s+", " ", balanced_arg(body, m.end()))))
    for m in re.finditer(r"web::Error::(BadRequest|NotFound|Internal)\b|Error::(BadRequest|NotFound|Internal)\b", mbody):
        facts["errors"].add(m.group(1) or m.group(2))
    for m in re.finditer(r"StatusCode::([A-Z_]+)", mbody):
        facts["status"].add(m.group(1))
    for m in re.finditer(r"\"(title|description|priority|status|tags|body|link_rel\[\]|link_ref\[\]|_csrf)\"\s*=>", body):
        facts["form_keys"].append(m.group(1))
    for m in re.finditer(r"CONTENT_TYPE\s*,\s*(\"[^\"]+\"|[a-z_.()]+)", body):
        facts["content_type"].add(m.group(1))
    for m in re.finditer(r"(?<![:.\w])([a-z_][a-z0-9_]*)\s*\(", mbody):
        h = m.group(1)
        if h in file_fns and h != fname:
            sub = walk(h, file_fns[h], file_fns, templates, seen, depth + 1)
            facts["helpers"].append(h)
            for k in ("templates", "redirects", "form_keys"):
                facts[k] += sub[k]
            for k in ("errors", "status", "content_type"):
                facts[k] |= sub[k]
            facts["helpers"] += sub["helpers"]
    if "extract_link_fields(" in mbody:
        facts["form_keys"] += ["link_rel[]", "link_ref[]"]
    if "resolve_id(" in mbody:
        facts["errors"].add("store resolve_id: NotFound->404, Ambiguous/InvalidPrefix->500")
    return facts


def doc_of(fninfo):
    text = (GEST / fninfo["file"]).read_text().split("\n")
    i = fninfo["line"] - 2
    doc = []
    while i >= 0 and (text[i].strip().startswith("///") or text[i].strip().startswith("#[")):
        if text[i].strip().startswith("///"):
            doc.append(text[i].strip()[3:].strip())
        i -= 1
    doc.reverse()
    return doc


def resolve_handler(full, fn_by_file):
    """Pick the fn for a router path such as `handlers::dashboard`, `sse::events` or `assets::serve`."""
    parts = full.split("::")
    name, mod = parts[-1], parts[0]
    if mod == "handlers":
        cands = [f for f in fn_by_file if f.startswith("src/web/handlers/")]
    else:
        cands = [f"src/web/{mod}.rs"]
    for f in cands:
        if name in fn_by_file.get(f, {}):
            return fn_by_file[f][name]
    raise SystemExit(f"handler not found: {full}")


def balanced_arg(text, start):
    """Text from start up to the paren that closes the call whose args begin at start."""
    depth = 1
    k = start
    while k < len(text) and depth:
        if text[k] == "(":
            depth += 1
        elif text[k] == ")":
            depth -= 1
        k += 1
    return text[start:k - 1]


def returns_section(doc):
    out, on = [], False
    for d in doc:
        if d.startswith("# Returns"):
            on = True
            continue
        if on and d.startswith("# "):
            break
        if on and d:
            out.append(d)
    return " ".join(out)


def main():
    fns, fn_by_file, sts = collect()
    templates = sorted(k for k, v in sts.items() if v["template"])
    routes, fallback, layers = router_routes()
    rows = []
    for method, path, handler, full, rline in routes:
        info = resolve_handler(full, fn_by_file)
        file_fns = fn_by_file[info["file"]]
        facts = walk(handler, info, file_fns, templates)
        ex = extractors(info["sig"])
        body_structs = []
        for kind, ty in ex:
            if kind in ("Query", "Form"):
                s = sts.get(ty)
                if s:
                    body_structs.append((kind, ty, s["file"], s["line"], s["fields"]))
        rows.append({
            "method": method, "path": path, "handler": handler, "router_line": rline,
            "file": info["file"], "line": info["line"], "sig": info["sig"],
            "extractors": ex, "structs": body_structs, "ret": ret_type(info["sig"]),
            "templates": sorted(set(facts["templates"])),
            "template_paths": sorted(set(sts[t]["template"] for t in facts["templates"])),
            "redirects": facts["redirects"], "errors": sorted(facts["errors"]),
            "status": sorted(facts["status"]), "form_keys": list(dict.fromkeys(facts["form_keys"])),
            "content_type": sorted(facts["content_type"]),
            "returns_doc": returns_section(doc_of(info)),
        })
    if "--json" in sys.argv:
        print(json.dumps({"routes": rows, "fallback": fallback, "layers": layers}, indent=1))
        return
    print(f"<!-- generated by port/scripts/web_routes.py: {len(rows)} method+path routes -->\n")
    print("| # | Method | Path | Handler | Source | Extractors | Template | Redirect (303) | Errors and statuses | Return type |")
    print("|---|---|---|---|---|---|---|---|---|---|")
    for i, r in enumerate(rows, 1):
        ex = ", ".join(f"{k}<{t}>" if t else k for k, t in r["extractors"] if k != "State") or "none"
        if r["form_keys"]:
            ex += "; raw keys: " + ", ".join(f"`{k}`" for k in r["form_keys"])
        tp = "<br>".join(f"`{t}`" for t in r["template_paths"]) or "none"
        rd = "<br>".join(f"`{a}`" for _, a in r["redirects"]) or "none"
        er = ", ".join(r["errors"] + [s for s in r["status"]]) or "template/store errors only"
        ret = r["ret"].replace("|", "\\|")
        print(f"| {i} | {r['method']} | `{r['path']}` | `{r['handler']}` | {r['file']}:{r['line']} | {ex} | {tp} | {rd} | {er} | `{ret}` |")
    print(f"\nFallback: `{fallback}` (src/web/handlers.rs), renders `not_found.html` with 404.\n")
    print("Query and form structs:\n")
    seen = set()
    for r in rows:
        for kind, ty, f, line, fields in r["structs"]:
            if ty in seen:
                continue
            seen.add(ty)
            fl = "; ".join(f"`{n}: {t}`" for n, t, _ in fields)
            print(f"- `{ty}` ({kind}, {f}:{line}): {fl}")
    print("\nLayers in source order (the last `.layer` is outermost):\n")
    for n, line in layers:
        print(f"- src/web.rs:{line} `{n}`")
    print("\nThe `# Returns` doc comment of each handler, as written in the source:\n")
    print("| Route | `# Returns` |")
    print("|---|---|")
    for r in rows:
        doc = r["returns_doc"].replace("|", "\\|")
        print(f"| {r['method']} `{r['path']}` | {doc} |")


if __name__ == "__main__":
    main()
