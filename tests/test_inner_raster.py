"""
Boxes behind a door on the 32 grid (D162-D164): from the bottom up,
the runner hole row (bottom underside + 9.5) on a hole, the distance to
the box below stays, at the top one finger joint lower if it does not
fit otherwise. Frame like a 720 cabinet: compartment bottom 19, holes
9.5 + n*32, Englisch bottom 29 above the box bottom.
"""
import unittest

from actro_calc import inner_drawer_boxes_raster, finger_joints_height

HOLE0, BH, ZT, Z1 = 9.5, 29.0, 12.0, 17.0


def run(slots, top=701.0):
    return inner_drawer_boxes_raster(slots, 19.0, top, HOLE0, BH, ZT, Z1)


def on_raster(z):
    return abs(((z + BH + 9.5 - HOLE0) / 32.0) % 1) < 1e-6


class TestInnerRaster(unittest.TestCase):
    def test_lowest_never_in_raster(self):
        k, m = run([{"start": 3, "height": 125}])
        self.assertEqual(k[0]["z"], 22.0)          # as entered
        self.assertEqual(m, [])

    def test_second_onto_next_hole(self):
        k, _m = run([{"start": 3, "height": 125}, {"start": 200, "height": 125}])
        self.assertEqual(k[1]["z"], 227.0)         # hole row 257.5 -> 265.5
        self.assertTrue(on_raster(k[1]["z"]))

    def test_next_hole_also_to_bottom(self):
        # D175 b: distance 22 (start 150): hole row 207.5 -> hole 201.5,
        # so 6 mm lower; the distance to the lower one gets smaller, stays >= 3
        k, _m = run([{"start": 3, "height": 125}, {"start": 150, "height": 125}])
        self.assertTrue(on_raster(k[1]["z"]))
        self.assertEqual(k[1]["moved"], -6.0)
        self.assertGreaterEqual(k[1]["z"] - (k[0]["z"] + k[0]["h"]), 3.0 - 1e-6)

    def test_seam_at_least_3(self):
        # distance 3: the lower hole would be in the lower box -> upwards
        k, _m = run([{"start": 3, "height": 125}, {"start": 131, "height": 125}])
        self.assertGreaterEqual(k[1]["z"] - (k[0]["z"] + k[0]["h"]), 3.0 - 1e-6)
        self.assertTrue(on_raster(k[1]["z"]))

    def test_free_exact_like_entered(self):
        k, _m = run([{"start": 3, "height": 125, "free": True}])
        self.assertEqual(k[0]["z"], 22.0)

    def test_free_not_in_the_lower(self):
        k, _m = run([{"start": 3, "height": 125}, {"start": 131, "height": 125, "free": True}])
        self.assertGreaterEqual(k[1]["z"], k[0]["z"] + k[0]["h"] + 3 - 1e-6)

    def test_top_one_finger_joints_lower(self):
        k, m = run([{"start": 3, "height": 137}, {"start": 143, "height": 137}], top=295.0)
        self.assertEqual(k[1]["h"], 125.0)
        self.assertLessEqual(k[1]["z"] + k[1]["h"], 295.0)
        self.assertTrue(any("finger joint lower" in t for t in m))

    def test_fits_at_all_not_shortened_with_message(self):
        k, m = run([{"start": 3, "height": 137}, {"start": 143, "height": 137}], top=280.0)
        self.assertLessEqual(k[-1]["z"] + k[-1]["h"], 280.0 + 1e-6)
        self.assertTrue(m)

    def test_finger_joints_height(self):
        self.assertEqual(finger_joints_height(120, ZT, Z1), 113.0)
        self.assertEqual(finger_joints_height(120, ZT, Z1, exact=True), 120.0)


if __name__ == "__main__":
    unittest.main()
