"""Hettich systems: values against the assembly instructions (hettich_systems.py)."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import hettich_systems as HS


class TestArciTech(unittest.TestCase):
    def test_bottom_back_panel_kd19(self):
        # LB 562 (600 - 2 x 19), NL 500, KD 19 -> EB 12
        self.assertEqual(HS.bottom("arcitech", 562, 500, 19), (475.5, 485.5, 16.0))
        self.assertEqual(HS.back_panel("arcitech", 562, 186, 19), (474.0, 176.0, 16.0))

    def test_eb_per_kd(self):
        self.assertEqual([HS.eb("arcitech", k) for k in (16, 18, 19)], [15.0, 13.0, 12.0])

    def test_holes(self):
        self.assertEqual(HS.holes_y("arcitech", 500), [37.0, 69.0, 261.0, 293.0])

    def test_height_and_nl(self):
        self.assertEqual(HS.height_for("arcitech", 200), 186)
        self.assertIsNone(HS.height_for("arcitech", 80))
        self.assertEqual(HS.nl_for("arcitech", 520), 500)
        self.assertEqual(HS.nl_for("arcitech", 520, 460), 450)


class TestInnoTech(unittest.TestCase):
    def test_wood_back_panel(self):
        # KD 19 -> EB 9,5
        self.assertEqual(HS.bottom("innotech_atira", 562, 470, 19), (480.0, 491.5, 16.0))
        self.assertEqual(HS.back_panel("innotech_atira", 562, 70, 19), (480.0, 65.5, 16.0))


class TestAvanTech(unittest.TestCase):
    def test_dims(self):
        self.assertEqual(HS.bottom("avantech_you", 562, 500, 19), (479.0, 538.0, 16.0))
        self.assertEqual(HS.back_panel("avantech_you", 562, 139, 19), (538.0, 92.0, 16.0))
        self.assertEqual(HS.holes_y("avantech_you", 350), [37.0, 69.0, 261.0, 293.0])
        self.assertEqual(HS.hole_height("avantech_you"), 38.0)


class TestBoxSide(unittest.TestCase):
    def test_clearance_to_side(self):
        # ArciTech KD 19: A 20, bottom edge 38.25 from the side
        self.assertEqual(HS.box_side_x("arcitech", 562, 500, 19), (20.0, 38.25))
        self.assertEqual(HS.box_side_x("innotech_atira", 562, 470, 16)[0], 23.0)
        self.assertEqual(HS.box_side_x("avantech_you", 562, 500, 19), (6.0, 20.0))


class TestRunner(unittest.TestCase):
    def test_profile(self):
        # ArciTech: in the gap A (20) from the shelf up above the hole row
        self.assertEqual(HS.runner_profile("arcitech", 562, 500, 19)[0], (0.0, 20.0, 0.0, 43.0))
        # AvanTech: bottom 15.75 above the compartment, runner below it
        self.assertEqual(HS.bottom_z("avantech_you"), 15.75)
        self.assertEqual(HS.runner_profile("avantech_you", 562, 500, 19)[1], (0.0, 30.0, 1.25, 15.75))


class TestGeneral(unittest.TestCase):
    def test_finger_jointed_is_no_hettich(self):
        self.assertFalse(HS.is_hettich(HS.FINGER_JOINTED))
        self.assertTrue(all(HS.is_hettich(s) for s in HS.SYSTEMS_NAMES[1:]))


if __name__ == "__main__":
    unittest.main()
