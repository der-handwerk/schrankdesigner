"""grain3d.lines: three strokes per face along the grain, on real parts
from tests/data/parts_list_sample.json."""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import grain3d as M

_DATA = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                     "data", "parts_list_sample.json"), encoding="utf-8"))


def _part(cabinet, part_id):
    return next(p for p in _DATA[cabinet] if (p.get("part_id") or p.get("front_id")) == part_id
                and p.get("type") not in ("lipping", "door_lipping") and p.get("bounds", {}).get("size"))


def _direction(s):
    (a, e) = s
    d = [abs(e[i] - a[i]) for i in range(3)]
    return "xyz"[d.index(max(d))], max(d)


class TestLines(unittest.TestCase):
    def test_side_along_along_height(self):
        s = M.lines(_part("Tueren", "side_left"), "along")
        self.assertEqual(len(s), 6)
        self.assertEqual({_direction(x)[0] for x in s}, {"z"})
        # short / long / short: the middle one half as long as the side
        self.assertEqual(sorted(round(_direction(x)[1], 1) for x in s[:3]), [216.0, 216.0, 360.0])
        # both faces, 0.5 mm in front (side 19 thick at x 0..19)
        self.assertEqual(sorted({round(x[0][0], 2) for x in s}), [-0.5, 19.5])
        # centred in the depth (core y 2..552)
        self.assertAlmostEqual(s[1][0][1], 277.0)

    def test_side_across(self):
        s = M.lines(_part("Tueren", "side_left"), "across")
        self.assertEqual({_direction(x)[0] for x in s}, {"y"})

    def test_door_along_high(self):
        s = M.lines(_part("Tueren", "front_1"), "along")
        self.assertEqual({_direction(x)[0] for x in s}, {"z"})
        self.assertEqual(sorted({round(x[0][1], 2) for x in s}), [-19.5, 0.5])

    def test_bottom_along_along_width(self):
        s = M.lines(_part("Tueren", "bottom"), "along")
        self.assertEqual({_direction(x)[0] for x in s}, {"x"})

    def test_square(self):
        p = {"l": 500, "b": 500, "d": 19,
             "bounds": {"o": [0, 0, 0], "x": [1, 0, 0], "y": [0, 1, 0], "z": [0, 0, 1],
                        "size": [500.0, 500.0, 19.0]}}
        self.assertEqual({_direction(x)[0] for x in M.lines(p, "along")}, {"x"})
        self.assertEqual({_direction(x)[0] for x in M.lines(p, "across")}, {"y"})

    def test_without_grain_or_frame(self):
        self.assertEqual(M.lines(_part("Tueren", "side_left"), ""), [])
        sk = next(p for p in _DATA["Schubkaesten"] if p.get("label") == "Schubkasten Seite")
        self.assertEqual(M.lines(sk, "along"), [])


if __name__ == "__main__":
    unittest.main()
