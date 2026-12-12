"""Worktop: pure calculation (worktop.py)."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import worktop as AP


class K:
    Width, Depth = 600.0, 560.0
    FollowsRoofSlope = False
    Worktop = True
    WorktopThickness = 38.0
    WorktopOverhangFront, WorktopOverhangBack = 20.0, 0.0
    WorktopOverhangLeft, WorktopOverhangRight = 10.0, 5.0


class TestWorktop(unittest.TestCase):
    def test_cuboid(self):
        self.assertEqual(AP.cuboid(K(), 820.0), (-10.0, -20.0, 820.0, 615.0, 580.0, 38.0))

    def test_from_no_thickness(self):
        k = K()
        k.Worktop = False
        self.assertFalse(AP.active(k))
        self.assertEqual(AP.thickness(k), 0.0)

    def test_old_without_properties(self):
        class Old:
            Width, Depth = 600.0, 560.0
        self.assertFalse(AP.active(Old()))
        self.assertEqual(AP.overhang(Old()), (0.0, 0.0, 0.0, 0.0))

    def test_negative_becomes_null(self):
        k = K()
        k.WorktopOverhangFront = -5
        self.assertEqual(AP.overhang(k)[0], 0.0)


class TestFromFront(unittest.TestCase):
    """A1/D571 a (user 2026-12-02): the front overhang counts from the front
    you see."""
    def _k(self, location, *fronts):
        import json
        k = K()
        k.DoorPosition, k.DoorThickness, k.DoorSetback = location, 19.0, 2.0
        children = [{"divider": None, "front": f} for f in fronts] or [{"divider": None}]
        root = children[0] if len(children) == 1 else {
            "divider": {"type": "ZB", "lw_a": 300}, "sub_a": children[0], "sub_b": children[1]}
        k.InteriorData = json.dumps(root)
        return k

    def test_overlay_door(self):
        k = self._k("overlay", "door_left")
        self.assertEqual(AP.front_depth(k), 21.0)
        self.assertEqual(AP.cuboid(k, 820.0)[1], -41.0)      # 20 in front of the door

    def test_built_in_without_protrusion(self):
        self.assertEqual(AP.front_depth(self._k("overlay", "drawer")), 19.0)
        self.assertEqual(AP.front_depth(self._k("overlay", "drawer", "door_left")), 21.0)

    def test_from_cabinet(self):
        self.assertEqual(AP.front_depth(self._k("inset", "door_left")), 0.0)
        self.assertEqual(AP.front_depth(self._k("overlay", "inner_drawer")), 0.0)
        self.assertEqual(AP.front_depth(self._k("overlay")), 0.0)


if __name__ == "__main__":
    unittest.main()


class TestSplit(unittest.TestCase):
    def test_short_on_piece(self):
        self.assertEqual(AP.split(0, 1800, [600, 1200], 2800), [(0, 1800)])

    def test_seams_at_cabinet_edges(self):
        self.assertEqual(AP.split(-10, 2010, [0, 600, 1200, 2000], 1000),
                         [(-10, 600), (600, 1200), (1200, 2010)])

    def test_without_fitting_edge_at_max(self):
        self.assertEqual(AP.split(0, 2500, [], 1000), [(0, 1000), (1000, 2000), (2000, 2500)])

    def test_without_max_on_piece(self):
        self.assertEqual(AP.split(0, 5000, [2500], 0), [(0, 5000)])
