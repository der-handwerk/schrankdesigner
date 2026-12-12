"""
Depth position of a drawer (user 2026-11-12, D167-D173):
runner, hole, box, front and gap come from ONE calculation,
actro_calc.drawer_location(). Y = 0 is the cabinet front edge with
lipping. The builder and the nominal length list in the dialog both
compute with it.
"""
import unittest

import actro_calc
from actro_calc import drawer_location, nl_max_location, fitting_nl_location


class TestDrawerLocation(unittest.TestCase):
    def test_built_in_overlay_flush_third_hole_on_37(self):
        # runner + box flush at the front, front directly in front of it (projection 0, D171)
        l = drawer_location("drawer", "overlay", 19.0, 0.0, 14.0)
        self.assertEqual((l["runner_y"], l["box_y"], l["front_y"]), (0.0, 0.0, -19.0))
        self.assertEqual(l["hole_y"], 37.0)
        self.assertTrue(l["on_grid"])

    def test_built_in_independent_from_door_protrusion(self):
        # the door projection (door setback) is no longer a parameter
        a = drawer_location("drawer", "overlay", 19.0, 5.0, 14.0)
        self.assertEqual(a["front_y"], -19.0)

    def test_inner_overlay_first_hole_on_37_gives_4mm(self):
        # D170: runner at 37 - 19 = 18, box front 14 -> box front face 4
        l = drawer_location("behind_door", "overlay", 19.0, 0.0, 14.0)
        self.assertEqual((l["runner_y"], l["box_y"], l["hole_y"]), (18.0, 4.0, 37.0))
        self.assertTrue(l["on_grid"])

    def test_inner_inset_door_plus_clearance(self):
        # D172/D173: door back (0 + 19) + 3 mm gap, holes where needed
        l = drawer_location("behind_door", "inset", 19.0, 0.0, 14.0, clearance_inner=3.0)
        self.assertEqual((l["box_y"], l["runner_y"]), (22.0, 36.0))
        self.assertFalse(l["on_grid"])

    def test_inner_end_front_flush(self):
        l = drawer_location("inner_drawer", wall_thickness=14.0)
        self.assertEqual((l["box_y"], l["runner_y"]), (0.0, 14.0))
        self.assertFalse(l["on_grid"])

    def test_thickness_end_protrudes_not_before(self):
        l = drawer_location("behind_door", "overlay", 19.0, 0.0, 20.0)
        self.assertGreaterEqual(l["box_y"], 0.0)
        self.assertFalse(l["on_grid"])


class TestNominalLength(unittest.TestCase):
    def test_nl_max_from_runner(self):
        self.assertEqual(nl_max_location(600, drawer_location("drawer")), 595)
        self.assertEqual(nl_max_location(600, drawer_location("inner_drawer", wall_thickness=14.0)), 581)
        self.assertEqual(nl_max_location(600, drawer_location("behind_door", "overlay", 19.0, 0.0, 14.0)), 577)

    def test_tool_like_cabinet(self):
        # The drawer tool (without a door) computes via the same function
        self.assertEqual(actro_calc.max_nominal_length(600, "drawer", 14.0), 595)
        self.assertEqual(actro_calc.max_nominal_length(600, "inner_drawer", 14.0), 581)

    def test_inset_thickness_door_shortens_list(self):
        # built-in inset, front 45: nl_max = 600 - 45 - 5 = 550
        l = drawer_location("drawer", "inset", 45.0, 0.0, 14.0)
        list_ = fitting_nl_location("L", 600, l)
        self.assertIn(550, list_)
        self.assertNotIn(600, list_)

    def test_hole_z(self):
        self.assertEqual(actro_calc.hole_z(47.0), 56.5)


if __name__ == "__main__":
    unittest.main()
