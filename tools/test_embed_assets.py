#!/usr/bin/env python3
"""Tests for tools/embed_assets.py.

usage: python3 tools/test_embed_assets.py      (needs `blood` on PATH for the compile test)

The compile test writes files with awkward names into a temp dir, generates a Blood package from
them, and runs `blood test` on it: every file must come back from `asset(path)` byte for byte.
"""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import embed_assets  # noqa: E402

# Names whose readable forms collide, start with a digit, hold `${`, quotes, backslashes,
# control characters, non-ASCII text, or the escaped names' prefix.
AWKWARD = [
    "a-b.js", "a_b.js", "a.b.js", "a/b.js",
    "1x.css", "B.js", "b_js",
    "${x}.js", "$$y.js", 'q"uote.txt', "back\\slash.txt", "n\nl.txt", "t\tab.txt",
    "é.txt", "e.txt", "asset_z.txt", "plain.txt", "dir/live.js",
]
CONTENT = {
    "a-b.js": "dash", "a_b.js": "underscore", "a.b.js": "dot", "a/b.js": "slash",
    "1x.css": "body { color: red }\n", "B.js": "upper", "b_js": "lower",
    "${x}.js": "let s = `${x}`;\n", "$$y.js": "$$y", 'q"uote.txt': 'a "# raw "## end',
    "back\\slash.txt": "c:\\path\r\n", "n\nl.txt": "nl", "t\tab.txt": "tab",
    "é.txt": "é", "e.txt": "e", "asset_z.txt": "prefix", "plain.txt": "plain",
    "dir/live.js": "live",
}


def is_ident(name):
    return name[:1].isalpha() and all(c.isalnum() or c == "_" for c in name) and name.isascii()


class Names(unittest.TestCase):
    def test_names_are_distinct_identifiers(self):
        names = embed_assets.const_names(AWKWARD)
        self.assertEqual(len(set(names)), len(AWKWARD))
        for n in names:
            self.assertTrue(is_ident(n), n)

    def test_escaped_name_is_injective(self):
        seen = {}
        pool = AWKWARD + ["_", "__", "_5F_", "a_2D_b", "-", ".", "x", "X", "ab", "a", "b"]
        for rel in pool:
            n = embed_assets.escaped_name(rel)
            self.assertNotIn(n, seen, f"{rel!r} and {seen.get(n)!r}")
            seen[n] = rel

    def test_unambiguous_names_keep_the_readable_form(self):
        self.assertEqual(embed_assets.const_names(["live.js", "forms.js"]), ["LIVE_JS", "FORMS_JS"])

    def test_colliding_names_are_escaped(self):
        self.assertEqual(embed_assets.const_names(["a-b.js", "a_b.js"]),
                         ["ASSET_A_2D_B_2E_JS", "ASSET_A_5F_B_2E_JS"])

    def test_case_variants_are_escaped(self):
        # Only on a case-sensitive file system can both files exist; the names must differ anyway.
        self.assertEqual(embed_assets.const_names(["A.js", "a.js"]), ["ASSET__41__2E_JS", "ASSET_A_2E_JS"])

    def test_leading_digit_is_escaped(self):
        self.assertEqual(embed_assets.const_names(["1x.css"]), ["ASSET_1X_2E_CSS"])

    def test_duplicate_file_is_refused(self):
        with self.assertRaises(SystemExit):
            embed_assets.const_names(["a.js", "a.js"])

    def test_string_literal_escapes_interpolation(self):
        self.assertEqual(embed_assets.string_literal('${x}"\\\n'), '"$${x}\\"\\\\\\n"')


class Compiles(unittest.TestCase):
    @unittest.skipUnless(shutil.which("blood"), "blood is not on PATH")
    def test_generated_package_returns_every_file(self):
        with tempfile.TemporaryDirectory(prefix="embed") as d:
            root = os.path.join(d, "assets")
            for rel in AWKWARD:
                p = os.path.join(root, rel)
                os.makedirs(os.path.dirname(p), exist_ok=True)
                with open(p, "w", encoding="utf-8", newline="") as f:
                    f.write(CONTENT[rel])
            pkg = os.path.join(d, "pkg")
            os.makedirs(pkg)
            with open(os.path.join(pkg, "package.blood"), "w") as f:
                f.write('Package { name: "embedt" }\n')
            with open(os.path.join(pkg, "assets.blood"), "w", encoding="utf-8") as f:
                f.write(embed_assets.generate("embedt", root, AWKWARD) + "\n")
            lines = ["namespace embedt", "", 'test "every awkward name comes back" {']
            for rel in AWKWARD:
                lit = embed_assets.string_literal
                lines.append(f"    assert asset({lit(rel)}) == .Some({lit(CONTENT[rel])})")
            lines.append('    assert asset("a b.js") == .None')
            lines.append("}")
            with open(os.path.join(pkg, "assets_tests.blood"), "w", encoding="utf-8") as f:
                f.write("\n".join(lines) + "\n")
            r = subprocess.run(["blood", "test"], cwd=pkg, capture_output=True, text=True,
                               env=dict(os.environ, BLOOD_NO_VERDICT_CACHE="1"))
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn("passed=1 failed=0", r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
