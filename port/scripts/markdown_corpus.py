#!/usr/bin/env python3
"""Generate ui/markdown/corpus_tests.blood: markdown snippets with the description section that
the Rust oracle prints for them in `gest task show`, piped (width 80, so the body gets 78
columns), once plain and once with CLICOLOR_FORCE=1.

The oracle runs in a fresh temp directory with HOME, XDG_*, TMPDIR pointing into it and no
GEST_* variables, so it never touches a real tracker. Run from the repository root:

    python3 port/scripts/markdown_corpus.py
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import pulldown_cmark_vectors as pcv  # noqa: E402

ORACLE = os.path.join(os.path.dirname(os.path.dirname(HERE)), "oracle", "gest-rust")

LONG = ("Lorem ipsum dolor sit amet, consectetur adipiscing elit, sed do eiusmod tempor incididunt "
        "ut labore et dolore magna aliqua. Ut enim ad minim veniam, quis nostrud exercitation.")

SNIPPETS = [
    "plain text", "Hello **world** and *emphasis* and `code`.", "# H1", "## H2 *em*", "###### H6",
    "# Title\n\nbody text", "Setext\n======", "Setext two\n----------", "# h {#id .c}",
    LONG, "> " + LONG, "- " + LONG, "1. " + LONG, "> - " + LONG, "- > " + LONG,
    "word " * 40, "a" * 100, "short " + "x" * 90 + " tail", "日本語のテキストは幅が二倍です。" * 4,
    "emoji 🎉🎉🎉 " * 10, "é combining " * 12, "family 👨‍👩‍👧 zwj " * 8,
    "tab\tinside text", "nbsp joined words " * 9, "ideographic　space " * 8,
    "- one\n- two\n- three", "* a\n+ b\n- c", "1. first\n2. second\n3. third", "7. seven\n8. eight",
    "- a\n  - b\n    - c\n      - d", "1. a\n   1. b\n      - c", "- a\n\n  para two\n- b",
    "- a\n\n\n- b", "- [ ] todo\n- [x] done\n- [X] Done", "- [ ] *em* task\n  - [x] nested",
    "1. [x] ordered task", "- \n- empty items\n-", "- # heading in item\n- ```\n  code\n  ```",
    "- > quote in item", "> quote", "> a\n>\n> b\n>\n> c", ">> nested\n>> quote", "> # h\n> - l\n> 1. o",
    "> [!NOTE]\n> note", "> [!TIP]\n> tip", "> [!IMPORTANT]\n> imp", "> [!WARNING]\n> warn",
    "> [!CAUTION]\n> caution", "> [!note]\n> lower", "> [!NOTE] title\n> body", "> ```\n> code\n> ```",
    "```\ncode\n```", "```rust\nfn main() {}\n```", "```\n" + "z" * 120 + "\n```", "    indented\n    code",
    "```\nline1\n\nline3\n```", "```\n\n\n```", "~~~\ntilde\n~~~", "```\nunclosed fence", "```\n```",
    "```\r\ncrlf\r\n```", "```\r\nx\r\n\r\n```", "a\rb", "x\r", "```\nx\r", "- a\r\n- b\r",
    "> [!NOTE]\r\n> crlf", "| a |\r\n|---|\r\n| b |", "a\r\nb\r\n\r\nc", "`inline` and ``double ` tick``", "` `",
    "[link](https://example.com)", "[**bold link**](https://x.y \"title\")", "<https://auto.link>",
    "<mail@example.com>", "[ref][r]\n\n[r]: https://ref.example", "[r]\n\n[r]: /u", "![image](src.png)",
    "![alt *x*](i.png) after", "[a](u) [b](v) [c](w) " * 6, "[[wiki]] and [[wiki|piped]]",
    "[nested [brackets]](u)", "[](empty)", "<b>inline html</b> text", "<div>\nblock html\n</div>",
    "<!-- comment -->\nafter", "<br/>", "a <span>b</span> c", "<script>\nalert(1)\n</script>",
    "| a | b |\n|---|---|\n| 1 | 2 |", "| left | right |\n|:--|--:|\n| x | y |", "a | b\n-|-\nc | d",
    "| *em* | `c` |\n|---|---|\n| [l](u) | **s** |", "| only |\n|---|", "| a |\n|---|\n| b\\|c |",
    "---", "***", "___", "a\n\n---\n\nb", "text\n***\nmore", "~~strike~~ text", "~sub~ ^sup^",
    "$math$ and $$display$$", "footnote[^1]\n\n[^1]: the note", "[^x]: def only", "Term\n: definition",
    "---\ntitle: front matter\n---\nbody", "+++\nk = 1\n+++\nb", "'smart' \"quotes\" -- dash --- em...",
    "line one  \nhard break", "line one\\\nbackslash break", "soft\nbreak\nlines", "trailing\\",
    "&amp; &lt; &copy; &#35; &bogus;", "\\*escaped\\* \\# \\[x\\]", "***bold italic***", "**a *b* c**",
    "*a **b** c*", "__under__ _score_", "**unclosed", "a*b*c", "", " ", "\n\n\n", "   leading spaces",
    "x\n\n\n\ny", "# \n\nempty heading", "#", "- a\n1. b", "1. a\n- b", "10. ten\n11. eleven",
    "- a\n- b\n\n1. c\n2. d", "> - a\n>   - b\n> - c", "- a\n  > b\n  > c\n- d",
    "1. " + "wrap " * 30 + "\n   - " + "inner " * 30, "> > > " + "deep " * 30,
    "**" + "bold " * 25 + "**", "`" + "code " * 25 + "`", "[" + "link " * 25 + "](http://u)",
]


def run(args, env, check=True):
    return subprocess.run([ORACLE] + args, env=env, capture_output=True, check=check)


def section(out):
    assert out.endswith("\n"), out
    lines = out[:-1].split("\n")
    sep = next(i for i, l in enumerate(lines) if "description" in l and l.startswith("  ")
               and i + 1 < len(lines) and lines[i + 1] == "")
    body = lines[sep + 2:-2]
    assert lines[-2] == "", out
    for l in body:
        assert l.startswith("  "), (l, out)
    return "\n".join(l[2:] for l in body)


def main():
    snippets = SNIPPETS + pcv.fuzz_lines(int(sys.argv[1]) if len(sys.argv) > 1 else 150, 20261230)
    base = tempfile.mkdtemp()
    try:
        home = os.path.join(base, "home")
        proj = os.path.join(base, "proj")
        tmp = os.path.join(base, "tmp")
        for d in (home, proj, tmp):
            os.makedirs(d)
        env = {k: v for k, v in os.environ.items()
               if not k.startswith(("GEST_", "XDG_", "CLICOLOR", "NO_COLOR", "COLUMNS", "PAGER"))}
        env.update(HOME=home, TMPDIR=tmp, XDG_CONFIG_HOME=os.path.join(home, ".config"),
                   XDG_DATA_HOME=os.path.join(home, ".local/share"), XDG_STATE_HOME=os.path.join(home, ".state"),
                   XDG_CACHE_HOME=os.path.join(home, ".cache"), TERM="dumb")
        os.chdir(proj)
        run(["init"], env)
        rows = []
        for s in snippets:
            r = run(["task", "create", "t", "--description=" + s, "-q"], env, check=False)
            if r.returncode != 0:
                print("skip (create failed): %r: %s" % (s, r.stderr.decode()[:200]))
                continue
            tid = r.stdout.decode().strip()
            desc = json.loads(run(["task", "show", tid, "--json"], env).stdout)["description"]
            if desc is None:
                print("skip (no description): %r" % s)
                continue
            shown = run(["task", "show", tid], env).stdout.decode()
            if "description" not in shown:
                print("skip (no description section): %r -> %r" % (s, desc))
                continue
            plain = section(shown)
            cenv = dict(env, CLICOLOR_FORCE="1")
            ansi = section(run(["task", "show", tid], cenv).stdout.decode())
            rows.append((desc, plain, ansi))
    finally:
        os.chdir("/")
        shutil.rmtree(base)
    out = [
        "namespace gest.ui.markdown",
        "",
        "// Generated by port/scripts/markdown_corpus.py from the Rust oracle (gest 0.6.0). Do not",
        "// edit. Each row: a task description, then the lines `task show` prints for it (the",
        "// two-space indent removed, joined with newlines), piped plain and with CLICOLOR_FORCE=1.",
        "",
        "pub const CORPUS: [(str, str, str); %d] = [" % len(rows),
    ]
    for d, p, a in rows:
        out.append("    (%s, %s, %s)," % (pcv.blood_str(d), pcv.blood_str(p), pcv.blood_str(a)))
    out += ["]", ""]
    root = os.path.dirname(os.path.dirname(HERE))
    with open(os.path.join(root, "ui", "markdown", "corpus_tests.blood"), "w") as f:
        f.write("\n".join(out))
    print("wrote %d snippets" % len(rows))


if __name__ == "__main__":
    main()
