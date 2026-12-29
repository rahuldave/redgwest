#!/usr/bin/env python3
"""Tests for tools/askama_to_blood.py.

usage: python3 tools/test_askama_to_blood.py      (needs `blood` on PATH for the compile test)
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
TOOL = os.path.join(HERE, "askama_to_blood.py")
HTML_BLOOD = os.path.join(os.path.dirname(HERE), "web", "templates", "html.blood")

TEMPLATE = (
    "<p>{% if let Some(a) = first %}A={{ a }}"
    "{% else if let Some(b) = second %}B={{ b }}"
    "{% elif let Some(c) = third %}C={{ c }}"
    "{% else %}none{% endif %}</p>\n"
)


def convert(path, *extra):
    r = subprocess.run([sys.executable, TOOL, path, "convt", "render", "convt.Ctx", *extra],
                       capture_output=True, text=True, check=True)
    return r.stdout


class Tool(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory(prefix="askama")
        self.tpl = os.path.join(self.dir.name, "t.html")
        with open(self.tpl, "w") as f:
            f.write(TEMPLATE)

    def tearDown(self):
        self.dir.cleanup()

    def test_default_html_type_exists_in_the_tree(self):
        out = convert(self.tpl)
        self.assertIn("pub fn render(mut h: gest.web.templates.Html, ctx: convt.Ctx)", out)
        src = open(HTML_BLOOD).read()
        self.assertTrue(src.startswith("namespace gest.web.templates\n"))
        self.assertRegex(src, r"(?m)^pub struct Html \{")

    def test_else_if_let_binds_a_local(self):
        out = convert(self.tpl)
        self.assertIn("} else if ctx.second is .Some(b) {", out)
        self.assertIn("} else if ctx.third is .Some(c) {", out)
        self.assertIn('h.text("${b}")', out)
        self.assertIn('h.text("${c}")', out)
        self.assertNotRegex(out, r"ctx\.let|Some\(ctx\.")

    @unittest.skipUnless(shutil.which("blood"), "blood is not on PATH")
    def test_generated_code_compiles_and_renders(self):
        pkg = os.path.join(self.dir.name, "pkg")
        os.makedirs(pkg)
        with open(os.path.join(pkg, "package.blood"), "w") as f:
            f.write('Package { name: "convt" }\n')
        shutil.copy(HTML_BLOOD, os.path.join(pkg, "html.blood"))
        with open(os.path.join(pkg, "t.blood"), "w") as f:
            f.write(convert(self.tpl) + "\n")
        with open(os.path.join(pkg, "ctx.blood"), "w") as f:
            f.write("namespace convt\n\npub struct Ctx {\n    pub first: Option<str>\n"
                    "    pub second: Option<str>\n    pub third: Option<str>\n}\n")
        with open(os.path.join(pkg, "t_tests.blood"), "w") as f:
            f.write("""namespace convt

priv fn go(move first: Option<str>, move second: Option<str>, move third: Option<str>) -> str {
    let h = gest.web.templates.Html {}
    render(mut h, Ctx { first, second, third })
    h.out
}

test "else if let renders each branch" {
    assert go(.Some("x"), .Some("y"), .None) == "<p>A=x</p>"
    assert go(.None, .Some("y<"), .Some("z")) == "<p>B=y&#60;</p>"
    assert go(.None, .None, .Some("z")) == "<p>C=z</p>"
    assert go(.None, .None, .None) == "<p>none</p>"
}
""")
        r = subprocess.run(["blood", "test"], cwd=pkg, capture_output=True, text=True,
                           env=dict(os.environ, BLOOD_NO_VERDICT_CACHE="1"))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("passed=1 failed=0", r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
