import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import decor_color  # noqa: E402


class TestDecorColor(unittest.TestCase):
    def test_only_own_colours(self):
        # no maker data (user 2026-12-24): without an own colour no colour
        self.assertIsNone(decor_color.color("W1000", {}))
        self.assertIsNone(decor_color.color("", {}))
        self.assertFalse(os.path.exists(os.path.join(os.path.dirname(decor_color.__file__), "egger_dekore.json")))

    def test_colour_of_own_decor(self):
        own = [{"name": "U999 ST2", "grain": "none", "color": "#101010"},
               {"name": "Eiche Natur", "grain": "along", "color": "#c09060"},
               {"name": "Weiss", "grain": "none"},
               {"name": "Grau", "grain": "none", "color": "grau"}]
        c = decor_color.own_colors(own)
        self.assertEqual(c, {"u999 st2": "#101010", "eiche natur": "#c09060"})
        self.assertEqual(decor_color.own("  u999   st2 ", c), "#101010")
        self.assertIsNone(decor_color.own("U999 PM", c))           # another decor
        self.assertEqual(decor_color.color("eiche  natur", c), (0.7529, 0.5647, 0.3765))
        self.assertIsNone(decor_color.own("Weiss", c))


if __name__ == "__main__":
    unittest.main()
