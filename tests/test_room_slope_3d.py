"""Slopes and room height in the 3D panel (room_slope_3d, user 2026-12-20)."""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import room as R                     # noqa: E402
import room_slope_3d as S            # noqa: E402


def _room():
    # 4200 x 3000, back wall 0 at y = 3000, ceiling 2500
    return R.start_shape(R.room_around([(0, 0, 4000, 3000)], 600), "rectangle")


class Slope3D(unittest.TestCase):

    def test_add_and_type(self):
        r = S.add(_room(), 0)
        v = S.values(r, 0)
        self.assertEqual(v["knee"], 1000.0)
        # depth typed: the knee stays, the angle follows
        r = S.set_(r, 0, "depth", 1500.0)
        v = S.values(r, 0)
        self.assertAlmostEqual(v["depth"], 1500.0, 0)
        self.assertAlmostEqual(v["angle"], 45.0, 0)
        # knee typed: the angle stays
        r = S.set_(r, 0, "knee", 1200.0)
        self.assertAlmostEqual(S.values(r, 0)["angle"], 45.0, 0)
        self.assertAlmostEqual(S.values(r, 0)["knee"], 1200.0, 3)
        # nonsense is ignored
        self.assertEqual(S.set_(r, 0, "knee", 9000.0), r)

    def test_two_heights(self):
        r = S.opposite_set(S.add(_room(), 0), 0, True)
        r = S.set_(r, 0, "high", 3000.0)
        r = S.set_(r, 0, "knee", 2000.0)
        self.assertEqual(r["ceiling_height"], 3000.0)
        # low at the back wall, high at the front wall (3000 deep)
        self.assertAlmostEqual(R.ceiling_at(r, 2000.0, 2999.0), 2000.0, 0)
        self.assertAlmostEqual(R.ceiling_at(r, 2000.0, 1.0), 3000.0, 0)
        # room height typed: the slope still ends at it
        r = S.height_set(r, 3200.0)
        self.assertAlmostEqual(R.ceiling_at(r, 2000.0, 1.0), 3200.0, 0)

    def test_hit_from_inside(self):
        r = S.add(_room(), 0)
        # looking up from the middle of the room towards the back wall
        self.assertEqual(S.hit(r, (2000.0, 1500.0, 1000.0), (0.0, 0.6, 0.8)), 0)
        # straight up in front: the flat ceiling, no slope
        self.assertIsNone(S.hit(r, (2000.0, 500.0, 1000.0), (0.0, 0.0, 1.0)))
