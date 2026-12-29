#!/usr/bin/env python3
"""Generate pulldown_cmark/vectors_tests.blood: markdown inputs with the event stream that
pulldown-cmark 0.13.6 (Options::all()) produces for each.

It builds a small Rust dumper against the crate in the cargo registry (offline), feeds it a
hand-written corpus plus seeded random inputs, and writes the pairs as a Blood constant that
pulldown_cmark/parse_tests.blood checks. Run from the repository root:

    python3 port/scripts/pulldown_cmark_vectors.py
"""
import os
import random
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
DUMPER = os.path.join(HERE, "pulldown_cmark_dump.rs")

CORPUS = [
    "", "a", "a\n", "a\nb", "a\n\nb", "  a  \n  b  ", "a  \nb", "a\\\nb", "a\\", "a \\\nb",
    "# h", "#h", "# h #", "# h ##   ", "###### h", "####### h", "#", "# ", "#\n", "## #",
    "# h {#id .cls key=val}", "# h {#id}\nx", "h\n=", "h\n---", "h\n===\n", "a\nb\n--", "h {#x}\n==",
    "  # h", "    # h", "\th", "    code\n    more", "    a\n\n    b\n", "  \tx",
    "```\ncode\n```", "```rust\nfn x() {}\n```", "~~~\na\n~~~", "````\n```\n````", "```\nunclosed",
    "``` a b \nx\n```", "```\\`x\n```", "   ```\n   a\n  b\n c\n```", "```\n```", "``\nfoo\n``",
    "> q", "> q\ncont", "> a\n>\n> b", ">> nested", "> # h\n> - l", "> [!NOTE]\n> text", "> [!tip]\n> t",
    "> [!WARNING]\n> w", "> [!caution] x\n> y", "> [!IMPORTANT]\n", "> [!unknown]\n> x", ">\n", ">",
    "- a\n- b", "- a\n\n- b", "* a\n+ b", "1. a\n2. b", "3. a\n4. b", "1) a", "- a\n  - b\n    - c",
    "- a\n\n  b", "- [ ] t", "- [x] done", "- [X] Done\n- [ ] not", "-  a", "- ", "-\n  a", "1.\n", "10. x",
    "1234567890. x", "- a\n- b\n\n\n- c", "- a\n b", "- # h", "- ```\n  c\n  ```", "-  \n  x",
    "* * *", "---", "___", "- - -", "***\n", "a\n***", "a\n---\nb",
    "*e*", "**s**", "***bs***", "_e_", "__s__", "*a **b** c*", "**a *b* c**", "*a", "a*", "* a *",
    "a*b*c", "a_b_c", "_a_b", "**a**b", "*(a)*", "***", "*a**", "**a*", "*a***b*", "~s~", "~~s~~",
    "~~~s~~~", "^sup^", "a^b^c", "~a ~b~ c~", "x~~y~~z", "*a _b* c_", "__a__b", "**foo bar **",
    "`c`", "``c``", "` c `", "`  `", "`a``b`", "``a`b``", "`unclosed", "\\`x`", "`a\nb`", "` `` `",
    "[l](http://x)", "[l](http://x \"t\")", "[l](<a b>)", "[l]( x )", "[l](x 't')", "[l](x (t))",
    "[l][r]\n\n[r]: /u", "[r]\n\n[r]: /u 't'", "[r][]\n\n[R]: /u", "[a]: /x\n[a]", "[l](/u)(x)",
    "[a [b] c](u)", "[a](b)[c](d)", "[[w]]", "[[w|t]]", "![[img]]", "[[a]b]", "[]()", "[a]()", "[a](<>)",
    "![i](src)", "![i *e*](s \"t\")", "![a][b]\n\n[b]: /i", "[![i](s)](u)", "[l](u\\))", "[l](a(b)c)",
    "<http://a.b>", "<mailto:x@y>", "<a@b.co>", "<a b>", "<http://a b>", "http://plain.url",
    "<b>x</b>", "<!-- c -->", "<?p?>", "<![CDATA[x]]>", "<!DOCTYPE x>", "a <i>b</i> c",
    "<div>\nx\n</div>", "<div>\n\nx", "<pre>\na\n</pre>", "<script>\nx\n</script>", "<a href=\"x\">\nt",
    "<table><tr><td>\nx\n</td></tr></table>", "<x\ny>", "<a\n  b=\"c\">", "< a>", "<a/>", "</a>",
    "&amp; &lt; &copy; &#35; &#x41; &#0; &#xD800; &bogus; &", "&nbsp;x", "&ThickSpace;", "\\*not\\*",
    "\\\\", "\\a", "a\\_b", "\\# h", "\\- l", "\\[x]",
    "'single' \"double\"", "it's", "don't \"x\"", "a -- b --- c ---- d", "a... b", "-----x", "--",
    "\"a 'b' c\"", "'a", "a'", "(\"x\")", "[\"x\"]", "--x--", "......", "a----------b",
    "| a | b |\n|---|---|\n| 1 | 2 |", "a | b\n-- | --\nc | d", "| a |\n|:-:|\n| x |", "|a|b|\n|:--|--:|\n|c",
    "| a | b |\n|---|---|\n| 1 | 2 | 3 |", "| a |\n| - |\n| `\\|` |", "| x |\n|---|\nnext\n\npara",
    "|a|\n|-|\n|b\\|c|", "a|b\n-|-", "| a | b |\n|---|\n| 1 |", "> | a |\n> |---|\n> | b |",
    "- | a |\n  |---|\n  | b |", "| *e* | **s** |\n|---|---|\n| [l](u) | `c` |",
    "$x$", "$$x$$", "$ x $", "a$b$c", "$a\nb$", "{$x$}", "$$\nx\n$$", "\\$x$", "$x", "$$a$ b$$",
    "Term\n: def", "Term\n: def\n: def2", "T\n\n: d", "a\n: b\n\nc\n: d", ": x",
    "x[^1]\n\n[^1]: note", "[^a]: def\n\nb[^a]", "[^x]", "x[^]", "[^1]: a\n    b\n\nc",
    "---\ntitle: x\n---\nbody", "+++\nk = 1\n+++\nb", "---\n\n---", "---\na: 1",
    "Hello, **world**! A [link](https://example.com) and `code`.",
    "日本語のテキスト", "emoji 🎉 test", "Ünïcödé *ëm*", "a b", "x　y",
    "a\r\nb\r\n\r\nc", "```\r\na\r\n```", "- a\r\n- b", "  \n  \n", "\n\n\nx\n\n\n",
    "*foo`*`", "[foo`]`](u)", "<a href=\"`\">`", "**a<b>**", "*[l*](u)", "[*l](u)*",
    "1. a\n\n   b\n2. c", "- a\n  > q\n- b", "> - a\n> - b", "- a\n```\nc\n```", "  - a\n - b\n- c",
    "a\n- b", "a\n1. b", "a\n2. b", "* a\n*\n* c", "- a\n    - b", "1. a\n   1. b\n      1. c",
]

ALPHABET = ["a", "b", " ", " ", "\n", "\n", "*", "_", "~", "^", "`", "[", "]", "(", ")", "!", "<", ">",
            "#", "-", "+", "1.", "|", "\\", "&", "$", "{", "}", "'", "\"", ":", ".", "\t", "x@y.z",
            "http://u", "&amp;", "    ", "> ", "- ", "```", "~~", "**", "[^n]", "[[", "]]", "é", "日"]


LINE_STARTS = ["", "", "> ", "- ", "* ", "1. ", "2) ", "  ", "    ", "\t", "> > ", "- > ", "> - ",
               "# ", "## ", "```", "~~~", "|", ": ", "[^a]: ", "[r]: ", "---", "===", "+++", "- [ ] "]
LINE_BODIES = ["a", "b c", "*e*", "**s**", "`c`", "[l](u)", "[r]", "[r]: /x", "| a | b |", "|---|---|",
               "<div>", "</div>", "<!--", "-->", "$m$", "a  ", "a\\", "x[^a]", "[[w]]", "'q'", "\"q\"",
               "{#i}", "--", "...", "&amp;", "<a@b.c>", "~s~", "^p^", "_u_", "", ""]


def fuzz_lines(n, seed):
    rng = random.Random(seed)
    out = []
    for _ in range(n):
        lines = []
        for _ in range(rng.randint(1, 8)):
            lines.append(rng.choice(LINE_STARTS) + rng.choice(LINE_BODIES) + rng.choice(["", "", " ", rng.choice(LINE_BODIES)]))
        out.append(rng.choice(["\n", "\n", "\r\n"]).join(lines) + rng.choice(["", "\n"]))
    return out


def fuzz(n, seed):
    rng = random.Random(seed)
    out = []
    for _ in range(n):
        k = rng.randint(1, int(os.environ.get("PC_MAXLEN", "24")))
        out.append("".join(rng.choice(ALPHABET) for _ in range(k)))
    return out


def blood_str(s):
    o = []
    for ch in s:
        cp = ord(ch)
        if ch == '"':
            o.append('\\"')
        elif ch == "\\":
            o.append("\\\\")
        elif ch == "$":
            o.append("$$")
        elif 0x20 <= cp < 0x7F:
            o.append(ch)
        else:
            o.append("\\u{%X}" % cp)
    return '"' + "".join(o) + '"'


def build_dumper(work):
    os.makedirs(os.path.join(work, "src"))
    with open(os.path.join(work, "Cargo.toml"), "w") as f:
        f.write('[package]\nname = "pcdump"\nversion = "0.1.0"\nedition = "2021"\n\n'
                '[dependencies]\npulldown-cmark = { version = "=0.13.6", default-features = false }\n')
    with open(DUMPER) as src, open(os.path.join(work, "src", "main.rs"), "w") as dst:
        dst.write(src.read())
    subprocess.run(["cargo", "build", "--offline", "--release", "-q"], cwd=work, check=True)
    return os.path.join(work, "target", "release", "pcdump")


def main():
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 600
    inputs = CORPUS + fuzz(n, 20261228) + fuzz_lines(n, 20261229)
    with tempfile.TemporaryDirectory() as work:
        exe = build_dumper(os.path.join(work, "pcdump"))
        res = subprocess.run([exe], input="\0".join(inputs).encode(), capture_output=True, check=True)
    outputs = res.stdout.decode().split("\0")
    assert len(outputs) == len(inputs)
    lines = [
        "namespace gest.pulldown_cmark",
        "",
        "// Generated by port/scripts/pulldown_cmark_vectors.py from pulldown-cmark 0.13.6 with",
        "// Options::all(). Do not edit.",
        "",
        "/// Markdown inputs and the event stream the Rust crate gives for each (see",
        "/// `debug_events`).",
        "pub const VECTORS: [(str, str); %d] = [" % len(inputs),
    ]
    for i, o in zip(inputs, outputs):
        lines.append("    (%s, %s)," % (blood_str(i), blood_str(o)))
    lines += ["]", ""]
    with open(os.path.join("pulldown_cmark", "vectors_tests.blood"), "w") as f:
        f.write("\n".join(lines))
    print("wrote %d vectors" % len(inputs))


if __name__ == "__main__":
    main()
