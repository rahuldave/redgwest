#!/usr/bin/env python3
"""Transpile one askama template into a Blood render function skeleton.

Literal text is copied byte for byte (CRLF and lone CR included) into r#"..."# raw strings,
so the HTML a port emits matches askama's. Tags become Blood control flow. Rust expressions
are copied through with light rewriting; the porter fixes any that do not compile.

usage: askama_to_blood.py TEMPLATE NAMESPACE FN_NAME CTX_TYPE [HTML_TYPE]
                          [--root DIR] [--parent FN] > out.blood

  HTML_TYPE  the output buffer type (default gest.web.templates.Html); it needs `raw(str)`, `text(str)`
             and a public `out: str` field with a default, so `HTML_TYPE {}` builds an empty one.
  --root     the askama templates directory, for `include` and `extends` paths (default: the
             nearest ancestor of TEMPLATE named `templates`, else the directory of TEMPLATE).
  --parent   the Blood function a child template calls for its `extends` parent
             (default: render_<parent file stem>, e.g. render_base).

Handled, with askama 0.16 semantics:
  {{ e }}, {{ e|safe }}, {{ e|pluralize }}; {% if %}, {% else if %}, {% elif %}, {% else %},
  {% endif %}, {% if let Some(x) = e %}, {% else if let Some(x) = e %} (and elif let), {% for x in e %} (tuple patterns too), {% endfor %},
  {% let x = e %}; {# comments #}.
  Names bound by `for`, `if let` and `let` are locals only inside their block: after `endfor`
  or `endif` (and in the `else` branch of an `if let`) they are `ctx.` fields again.
  Whitespace control: a `-`, `+` or `~` right after `{{`, `{%`, `{#` or right before `}}`, `%}`,
  `#}` acts on the whitespace of the adjacent literal on that side: `-` removes all of it
  (newlines included), `~` collapses it to one newline if it has one, else one space, `+` and no
  marker keep it (askama's default `whitespace = "preserve"`). Whitespace is the ASCII set
  space, tab, LF, FF, CR.
  {% include "path" %}: the included template is inlined (it sees the same ctx and locals).
  {% block name %}...{% endblock %} in a template without `extends` (a base template): the
    function takes one `name: Option<str>` parameter per block, in order; `.Some(html)` is
    written as is, `.None` renders the block's default content.
  {% extends "base.html" %} (a child template): each child block becomes a private function
    FN_NAME_block_<name>(mut h, ctx); FN_NAME renders each into a fresh buffer and calls the
    parent function with `.Some(buffer.out)` for the blocks the child defines and `.None` for the
    others. Text outside blocks in a child is ignored, as askama does. The parent takes `ctx`
    only if its own text uses context fields; then the porter gives it a context type the child
    can pass (askama renders the parent with the child's struct).
  askama drops the template file's final newline (one LF); so does this tool, for included and
  parent templates too.
Not handled (emitted as `// TODO askama:` comments, to port by hand): super(), nested blocks,
  more than one level of `extends`, macros, `match`, `filter` blocks, loop.index and friends,
  and filters other than safe and pluralize.
"""
import argparse
import os
import re
import sys

TOKEN = re.compile(r"(\{\{.*?\}\}|\{%.*?%\}|\{#.*?#\})", re.S)
WS = " \t\n\x0c\r"  # Rust's char::is_ascii_whitespace
MARK = {"-": "suppress", "+": "preserve", "~": "minimize", None: "preserve"}
KEYWORDS = {"true", "false", "is", "if", "else", "in"}


def raw(text):
    hashes = 1
    while ('"' + "#" * hashes) in text:
        hashes += 1
    h = "#" * hashes
    return f'r{h}"{text}"{h}'


def load(path):
    """Template text as askama reads it: bytes kept (newline=""), one final LF dropped."""
    src = open(path, encoding="utf-8", newline="").read()
    return src[:-1] if src.endswith("\n") else src


def parse_tag(part):
    """(kind, left marker, body, right marker) of one `{{ }}`, `{% %}` or `{# #}` tag."""
    kind, inner = part[:2], part[2:-2]
    left = inner[0] if inner[:1] in ("-", "+", "~") else None
    if left:
        inner = inner[1:]
    right = inner[-1] if inner[-1:] in ("-", "+", "~") else None
    if right:
        inner = inner[:-1]
    return kind, left, inner.strip(), right


def tokens(src):
    """Splits a template into ("lit", text) and ("tag", kind, left, body, right) items."""
    out = []
    for i, part in enumerate(TOKEN.split(src)):
        if i % 2 == 0:
            if part:
                out.append(("lit", part))
        else:
            out.append(("tag",) + parse_tag(part))
    return out


def blocks_of(items):
    """Block names in order, and each block's items with its open/close markers."""
    names, defs, stack = [], {}, []
    for it in items:
        if it[0] == "tag" and it[1] == "{%":
            word = (it[3].split() or [""])[0]
            if word == "block":
                name = it[3].split()[1]
                stack.append((name, it, []))
                continue
            if word == "endblock" and stack:
                name, open_tag, body = stack.pop()
                if name not in defs:
                    names.append(name)
                defs[name] = (open_tag, body, it)
                continue
        if stack:
            stack[-1][2].append(it)
    return names, defs


class Gen:
    def __init__(self, root, html, ctx_type, fn):
        self.root, self.html, self.ctx_type, self.fn = root, html, ctx_type, fn
        self.out = []
        self.depth = 1
        self.buf = []
        self.scopes = [set()]  # names bound by for / if let / let; one set per open block
        self.kinds = []  # "for", "if", "iflet" per open block
        self.uses_ctx = False
        self.fresh_ws()

    # ------------------------------------------------------------ whitespace (askama generator/node.rs)
    def fresh_ws(self):
        self.skip_ws, self.next_ws = "preserve", None

    def lit(self, text):
        mid = len(text) - len(text.lstrip(WS))
        lws, rest = text[:mid], text[mid:]
        val = rest.rstrip(WS)
        rws = rest[len(val):]
        if lws:
            if self.skip_ws == "suppress":
                pass
            elif not val:
                self.next_ws = lws
            elif self.skip_ws == "preserve":
                self.buf.append(lws)
            else:
                self.buf.append("\n" if "\n" in lws else " ")
        if val:
            self.skip_ws = "preserve"
            self.buf.append(val)
        if rws:
            self.next_ws = rws

    def flush_ws(self, mode):
        if self.next_ws is None:
            return
        if mode == "preserve":
            self.buf.append(self.next_ws)
        elif mode == "minimize":
            self.buf.append("\n" if "\n" in self.next_ws else " ")
        self.next_ws = None

    def prepare_ws(self, mode):
        self.skip_ws = mode

    # ------------------------------------------------------------ output
    def emit(self, line):
        text = "".join(self.buf)
        self.buf = []
        if text:
            self.out.append("    " * self.depth + f"h.raw({raw(text)})")
        if line is not None:
            self.out.append("    " * self.depth + line)

    def bound(self):
        return set().union(*self.scopes)

    def prefix_ctx(self, e):
        """Prefixes free identifiers with `ctx.`; leaves quoted text, members, calls and bound names."""
        names = self.bound()
        parts = e.split('"')

        def sub(m):
            if m.group(1) in names or m.group(1) in KEYWORDS:
                return m.group(1)
            self.uses_ctx = True
            return "ctx." + m.group(1)

        for i in range(0, len(parts), 2):
            parts[i] = re.sub(r"(?<![\w.$:])([a-z_][a-z0-9_]*)\b(?!\s*[(:])", sub, parts[i])
        return '"'.join(parts)

    def expr(self, e):
        e = self.prefix_ctx(e.strip())
        e = re.sub(r"\.to_string\(\)", "", e)
        e = e.replace("crate::", "gest.").replace("::", ".")
        return e

    def open_block(self, kind, names, line):
        self.emit(line)
        self.depth += 1
        self.kinds.append(kind)
        self.scopes.append(set(names))

    def close_block(self, line="}"):
        self.emit(None)  # pending text belongs inside the block
        self.depth -= 1
        self.kinds.pop() if self.kinds else None
        self.scopes.pop() if len(self.scopes) > 1 else None
        self.emit(line)

    # ------------------------------------------------------------ nodes
    def items(self, items, blocks=None):
        """Writes items; `blocks` maps a block name to its parameter (base template) or is None."""
        for it in items:
            if it[0] == "lit":
                self.lit(it[1])
                continue
            _, kind, left, body, right = it
            if kind == "{#":
                self.flush_ws(MARK[left])
                self.prepare_ws(MARK[right])
                continue
            if kind == "{{":
                self.flush_ws(MARK[left])
                if body.endswith("|safe"):
                    self.emit(f"h.raw({self.expr(body[:-5])})")
                elif body.endswith("|pluralize"):
                    self.emit(f'h.raw(if {self.expr(body[:-10])} == 1 {{ "" }} else {{ "s" }})')
                else:
                    self.emit(f'h.text("${{{self.expr(body)}}}")')
                self.prepare_ws(MARK[right])
                continue
            self.stmt(it, left, body, right)

    def stmt(self, it, left, body, right):
        word = (body.split() or [""])[0]
        rest = body[len(word):].strip()
        self.flush_ws(MARK[left])
        if word == "if" and rest.startswith("let "):
            m = re.match(r"let\s+Some\((\w+)\)\s*=\s*(.+)", rest, re.S)
            if not m:
                self.emit(f"// TODO askama: {{% {body} %}}")
            else:
                cond = self.expr(m.group(2))
                self.open_block("iflet", [m.group(1)], f"if {cond} is .Some({m.group(1)}) {{")
        elif word == "if":
            self.open_block("if", [], f"if {self.expr(rest)} {{")
        elif word == "elif" or (word == "else" and rest.startswith("if ")):
            cond = rest[3:] if word == "else" else rest
            self.scopes[-1] = set()  # an `if let` binding is not visible in later branches
            self.emit(None)
            self.depth -= 1
            m = re.match(r"let\s+Some\((\w+)\)\s*=\s*(.+)", cond.strip(), re.S)
            if m:
                # `else if let Some(x) = e`: the binding is a local in this branch only
                self.emit(f"}} else if {self.expr(m.group(2))} is .Some({m.group(1)}) {{")
                self.scopes[-1] = {m.group(1)}
            else:
                self.emit(f"}} else if {self.expr(cond)} {{")
            self.depth += 1
        elif word == "else":
            self.scopes[-1] = set()
            self.emit(None)
            self.depth -= 1
            self.emit("} else {")
            self.depth += 1
        elif word in ("endif", "endfor"):
            self.close_block()
        elif word == "for":
            m = re.match(r"(\(?[\w\s,]+\)?)\s+in\s+(.+)", rest, re.S)
            pat = m.group(1).strip()
            names = re.findall(r"\w+", pat)
            self.open_block("for", names, f"for {pat} in {self.expr(m.group(2))} {{")
        elif word in ("let", "set"):
            m = re.match(r"(\w+)\s*=\s*(.+)", rest, re.S)
            if m:
                self.emit(f"let {m.group(1)} = {self.expr(m.group(2))}")
                self.scopes[-1].add(m.group(1))
            else:
                self.emit(f"// TODO askama: {{% {body} %}}")
        elif word == "include":
            path = os.path.join(self.root, rest.strip().strip('"'))
            self.emit(f"// include {rest.strip()}")
            saved = (self.skip_ws, self.next_ws)
            self.fresh_ws()
            self.items(tokens(load(path)))
            self.flush_ws(self.skip_ws)  # end of a template: pending whitespace by its last marker
            self.skip_ws, self.next_ws = saved
        else:
            self.emit(f"// TODO askama: {{% {body} %}}")
        self.prepare_ws(MARK[right])

    def block_body(self, open_tag, body, close_tag):
        """A block's own content: fresh whitespace state, as askama renders it in a child generator."""
        saved = (self.skip_ws, self.next_ws)
        self.fresh_ws()
        self.prepare_ws(MARK[open_tag[4]])
        self.items(body)
        self.flush_ws(MARK[close_tag[2]])
        self.skip_ws, self.next_ws = saved


def render_base(g, items):
    """A template without extends: blocks are parameters with their default content inline."""
    names, defs = blocks_of(items)
    depth = 0
    for it in items:
        if it[0] == "tag" and it[1] == "{%" and (it[3].split() or [""])[0] in ("block", "endblock"):
            word = it[3].split()[0]
            if word == "block":
                depth += 1
                if depth > 1:
                    g.emit(f"// TODO askama: nested block {{% {it[3]} %}}")
                    continue
                name = it[3].split()[1]
                open_tag, body, close_tag = defs[name]
                g.flush_ws(MARK[open_tag[2]])
                g.emit(f"if {name} is .Some(html) {{")
                g.depth += 1
                g.emit("h.raw(html)")
                g.depth -= 1
                g.emit("} else {")
                g.depth += 1
                g.block_body(open_tag, body, close_tag)
                g.emit(None)
                g.depth -= 1
                g.emit("}")
                g.prepare_ws(MARK[close_tag[4]])
            else:
                depth -= 1
            continue
        if depth == 0:
            g.items([it])
    g.flush_ws(g.skip_ws)
    g.emit(None)
    return names


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("template")
    ap.add_argument("namespace")
    ap.add_argument("fn")
    ap.add_argument("ctx")
    ap.add_argument("html", nargs="?", default="gest.web.templates.Html")
    ap.add_argument("--root")
    ap.add_argument("--parent")
    a = ap.parse_args()
    root = a.root
    if not root:
        d = os.path.dirname(os.path.abspath(a.template))
        while d != os.path.dirname(d) and os.path.basename(d) != "templates":
            d = os.path.dirname(d)
        root = d if os.path.basename(d) == "templates" else os.path.dirname(os.path.abspath(a.template))
    items = tokens(load(a.template))
    head = [f"namespace {a.namespace}", "",
            f"/// Generated from {a.template} by tools/askama_to_blood.py, then fixed by hand."]
    ext = next((it for it in items if it[0] == "tag" and it[1] == "{%" and it[3].startswith("extends ")), None)
    if ext is None:
        g = Gen(root, a.html, a.ctx, a.fn)
        g.out = []
        names = render_base(g, items)
        params = "".join(f", {n}: Option<str>" for n in names)
        ctx_param = f", ctx: {a.ctx}" if g.uses_ctx or not names else ""
        print("\n".join(head + [f"pub fn {a.fn}(mut h: {a.html}{ctx_param}{params}) {{"] + g.out + ["}"]))
        return
    parent_rel = ext[3].split(None, 1)[1].strip().strip('"')
    parent_path = os.path.join(root, parent_rel)
    pg = Gen(root, a.html, a.ctx, "parent")
    pnames = render_base(pg, tokens(load(parent_path)))
    parent_fn = a.parent or "render_" + re.sub(r"\W", "_", os.path.splitext(os.path.basename(parent_rel))[0])
    names, defs = blocks_of(items)
    out = head + [f"/// Extends {parent_rel}: renders each block, then calls {parent_fn}.",
                  f"pub fn {a.fn}(mut h: {a.html}, ctx: {a.ctx}) {{"]
    args = []
    for n in pnames:
        if n in defs:
            out.append(f"    let b_{n} = {a.html} {{}}")
            out.append(f"    {a.fn}_block_{n}(mut b_{n}, ctx)")
            args.append(f".Some(b_{n}.out)")
        else:
            args.append(".None")
    for n in names:
        if n not in pnames:
            out.append(f"    // TODO askama: block {n} is not in {parent_rel}; askama ignores it")
    ctx_arg = ", ctx" if pg.uses_ctx or not pnames else ""
    out.append(f"    {parent_fn}(mut h{ctx_arg}{''.join(', ' + x for x in args)})")
    out.append("}")
    for n in names:
        if n not in pnames:
            continue
        open_tag, body, close_tag = defs[n]
        g = Gen(root, a.html, a.ctx, a.fn)
        g.block_body(open_tag, body, close_tag)
        g.emit(None)
        out += ["", f"priv fn {a.fn}_block_{n}(mut h: {a.html}, ctx: {a.ctx}) {{"] + g.out + ["}"]
    print("\n".join(out))


if __name__ == "__main__":
    main()
