"""roof_slope.py, parts without FreeCAD (the calculation lives in room.py,
tests/test_raum.py)."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import roof_slope as DS
import room as R


class TestWithoutFreeCAD(unittest.TestCase):
    def test_bottom_z(self):
        class K:
            PlinthKind = "plinth_front"
            PlinthHeight = 100
        self.assertEqual(DS.bottom_z(K()), 100.0)
        K.PlinthKind = "none"
        self.assertEqual(DS.bottom_z(K()), 0.0)

    def test_follows_only_with_switch_and_slope(self):
        class K:
            FollowsRoofSlope = False
        r = R.new()
        r["origin"] = [0.0, 0.0]
        r["slopes"] = {"0": dict(R.SLOPE_STANDARD)}
        self.assertFalse(DS.follows(K(), r))
        K.FollowsRoofSlope = True
        self.assertFalse(DS.follows(K(), R.new()))          # no room


if __name__ == "__main__":
    unittest.main()
