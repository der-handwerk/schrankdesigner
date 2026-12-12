"""
SK Eingebaut on the 32 grid (D156, D176, D177): from the second box
from the bottom the runner hole row (bottom underside + 9.5, bottom
underside = box bottom + 14) onto the next hole; not lower than 14 mm
above the front below, not above its own front; otherwise one finger
joint lower.
"""
import unittest

from actro_calc import built_in_box_raster

HOLE0, BH, ZT, Z1 = 9.5, 14.0, 12.0, 23.0


def on_raster(z):
    return abs(((z + BH + 9.5 - HOLE0) / 32.0) % 1) < 1e-6


class TestBuiltInRaster(unittest.TestCase):
    def test_next_hole(self):
        # front from 241.3, box as before at 255.3 -> hole row 278.8;
        # the next hole (265.5 -> z 242) would lie less than 14 mm above the
        # front below (253.3), so the next one up (z 274)
        z, h, m = built_in_box_raster(255.3, 241.3 - 2 + 14, 478.7, 213.3, HOLE0, BH, ZT, Z1)
        self.assertTrue(on_raster(z))
        self.assertEqual(z, 274.0)
        self.assertLessEqual(z + h, 478.7)
        self.assertEqual(m, "")

    def test_not_deeper_as_clearance(self):
        z, _h, _m = built_in_box_raster(260.0, 255.0, 478.7, 100, HOLE0, BH, ZT, Z1)
        self.assertGreaterEqual(z, 255.0)
        self.assertTrue(on_raster(z))

    def test_top_one_finger_joints_lower(self):
        z, h, m = built_in_box_raster(255.3, 253.3, 420.0, 155.0, HOLE0, BH, ZT, Z1)
        self.assertEqual(h, 143.0)
        self.assertLessEqual(z + h, 420.0)
        self.assertIn("finger joint lower", m)


if __name__ == "__main__":
    unittest.main()
