"""
Tests for svg_builder.py: pure standard library (no FreeCAD/Qt).
Run from the SchrankDesigner root folder:
    python3 -m unittest discover -s tests
"""

import re
import unittest

import svg_builder as sb


def _texts(page):
    return re.findall(r"<text\b[^>]*>(.*?)</text>", page.to_svg_string())


class TestTextBlock(unittest.TestCase):
    def test_short_text_one_row(self):
        p = sb.SvgPage(297, 210)
        y_last = p.text_block(25, 40, "B×H 600×720 mm", 200, size=3.0)
        self.assertEqual(_texts(p), ["B×H 600×720 mm"])
        self.assertEqual(y_last, 40)                      # 1 row -> start y

    def test_wrap_at_space(self):
        p = sb.SvgPage(297, 210)
        p.text_block(25, 40, "wort " * 40, 80, size=2.8)
        rows = _texts(p)
        self.assertGreater(len(rows), 1)
        for z in rows:
            self.assertLessEqual(sb._text_width_mm(z, 2.8), 80 + 1e-9)
        # no word lost / none twice
        self.assertEqual(" ".join(rows).split(), ["wort"] * 40)

    def test_rows_run_to_bottom(self):
        p = sb.SvgPage(297, 210)
        y_last = p.text_block(25, 50, "a " * 200, 30, size=3.0)
        self.assertLess(y_last, 50)
        step = 3.0 * 1.35
        n = len(_texts(p))
        self.assertAlmostEqual(y_last, 50 - (n - 1) * step, places=6)

    def test_overlong_word_not_separate(self):
        p = sb.SvgPage(210, 297)
        p.text_block(10, 10, "einunfassbarlangeswortohneleerzeichen", 20, size=5)
        self.assertEqual(_texts(p), ["einunfassbarlangeswortohneleerzeichen"])

    def test_empty_text(self):
        p = sb.SvgPage(297, 210)
        self.assertEqual(p.text_block(25, 40, "   ", 100), 40)
        self.assertEqual(_texts(p), [])

    def test_ids_pro_row(self):
        p = sb.SvgPage(297, 210)
        p.text_block(25, 40, "eins zwei drei vier", 12, size=3.0, id="K::info")
        svg = p.to_svg_string()
        self.assertIn('id="K::info::0"', svg)
        self.assertIn('id="K::info::1"', svg)


class TestWhiteBackground(unittest.TestCase):
    def test_opaque_white_sheet_first(self):
        svg = sb.SvgPage(297, 210).to_svg_string()
        self.assertIn('<rect x="0" y="0" width="297.000" height="210.000" '
                      'fill="#fff"/>', svg)
        # before the body content (lowest layer)
        self.assertLess(svg.index('fill="#fff"'), svg.index("</svg>"))


if __name__ == "__main__":
    unittest.main()
