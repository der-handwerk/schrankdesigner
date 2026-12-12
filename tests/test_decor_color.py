"""Colour from the Egger decor number (D426)."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import decor_color  # noqa: E402


class TestDecorColor(unittest.TestCase):
    def test_number_in_text(self):
        self.assertEqual(decor_color.number("H1145 ST10 Bardolino Eiche"), "H1145")
        self.assertEqual(decor_color.number("dekor w1000 st9"), "W1000")
        self.assertIsNone(decor_color.number("Eiche natur"))
        self.assertIsNone(decor_color.number("X9999"))

    def test_color(self):
        r, g, b = decor_color.color("W1000")
        self.assertTrue(min(r, g, b) > 0.9)           # Premium Weiss
        r, g, b = decor_color.color("U999 PM")
        self.assertTrue(max(r, g, b) < 0.1)           # Schwarz
        self.assertIsNone(decor_color.color(""))

    def test_suggestions_with_structure(self):
        v = decor_color.suggestions()
        self.assertIn("H1145 ST10", v)
        self.assertTrue(all(decor_color.number(x) for x in v))


if __name__ == "__main__":
    unittest.main()
