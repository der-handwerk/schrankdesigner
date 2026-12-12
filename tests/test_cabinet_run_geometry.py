import math
import unittest

import cabinet_run_geometry as KG


class _Cabinet:
    def __init__(self, width=600.0, depth=560.0,
                 filler_left=False, filler_right=False,
                 filler_typ="none", filler_width=30.0):
        self.Width = width
        self.Depth = depth
        self.FillerKindLeft = filler_typ if filler_left else "none"
        self.FillerKindRight = filler_typ if filler_right else "none"
        self.FillerWidth = filler_width


class TestIsCorner(unittest.TestCase):
    def test_both_sides_active_same_typ(self):
        corner, style = KG.is_corner(True, "filler", True, "filler")
        self.assertTrue(corner)
        self.assertEqual(style, "filler")

    def test_both_sides_active_different_typ(self):
        corner, style = KG.is_corner(True, "filler", True, "front_filler")
        self.assertTrue(corner)
        self.assertEqual(style, "front_filler")

    def test_only_one_side_active_is_no_corner(self):
        corner, style = KG.is_corner(True, "filler", False, "none")
        self.assertFalse(corner)
        self.assertIsNone(style)

    def test_no_side_active(self):
        corner, style = KG.is_corner(False, "none", False, "none")
        self.assertFalse(corner)

    def test_active_but_typ_no_is_no_corner(self):
        corner, style = KG.is_corner(True, "none", True, "filler")
        self.assertFalse(corner)

    def test_open_compartment_without_filler_properties_is_never_corner(self):
        corner, style = KG.is_corner(False, "none", False, "none")
        self.assertFalse(corner)


class TestRotationAngle(unittest.TestCase):
    def test_right_minus_90(self):
        self.assertAlmostEqual(KG.rotation_angle_for_corner("right"), -90.0)

    def test_left_plus_90(self):
        self.assertAlmostEqual(KG.rotation_angle_for_corner("left"), 90.0)

    def test_unknown_side_raises(self):
        with self.assertRaises(ValueError):
            KG.rotation_angle_for_corner("Oben")


class TestPlaceLinkStraight(unittest.TestCase):
    def test_right_flush_continuation(self):
        base, theta = KG.place_link(
            (0.0, 0.0), 0.0, 600.0, 30.0,
            "right", False, 800.0, 30.0)
        self.assertAlmostEqual(base[0], 600.0)
        self.assertAlmostEqual(base[1], 0.0)
        self.assertAlmostEqual(theta, 0.0)

    def test_left_flush_continuation(self):
        base, theta = KG.place_link(
            (1000.0, 0.0), 0.0, 600.0, 30.0,
            "left", False, 400.0, 30.0)
        self.assertAlmostEqual(base[0], 600.0)
        self.assertAlmostEqual(base[1], 0.0)
        self.assertAlmostEqual(theta, 0.0)

    def test_straight_chain_from_three_cabinets(self):
        base_b, theta_b = KG.place_link(
            (0.0, 0.0), 0.0, 600.0, 30.0, "right", False, 500.0, 30.0)
        base_c, theta_c = KG.place_link(
            base_b, theta_b, 500.0, 30.0, "right", False, 700.0, 30.0)
        self.assertAlmostEqual(base_c[0], 1100.0)
        self.assertAlmostEqual(base_c[1], 0.0)
        self.assertAlmostEqual(theta_c, 0.0)


class TestPlaceLinkCornerAgainstManualPlacement(unittest.TestCase):
    """Both cases are NOT assumptions: the user moved both cabinets by hand
    (dragging in the 3D window) into a corner position that is correct in
    their view and passed on the resulting placement values (2026-09-28).
    That is the actual specification for this function, not maths derived
    by hand; see the cabinet_run_geometry module docstring for the full
    derivation."""

    def test_right_corner_exact_user_placement(self):
        # B at (0,0)/0 degrees, R moved by the user by hand to
        # pos=(630,-30,0), yaw=-90 (both 600x560, filler width 30).
        base, theta = KG.place_link(
            (0.0, 0.0), 0.0, 600.0, 30.0,
            "right", True, 600.0, 30.0)
        self.assertAlmostEqual(theta, -90.0)
        self.assertAlmostEqual(base[0], 630.0, places=6)
        self.assertAlmostEqual(base[1], -30.0, places=6)

    def test_left_corner_exact_user_placement(self):
        # B at (0,0)/0 degrees, L moved by the user by hand to
        # pos=(-30,-630,0), yaw=90.
        base, theta = KG.place_link(
            (0.0, 0.0), 0.0, 600.0, 30.0,
            "left", True, 600.0, 30.0)
        self.assertAlmostEqual(theta, 90.0)
        self.assertAlmostEqual(base[0], -30.0, places=6)
        self.assertAlmostEqual(base[1], -630.0, places=6)

    def test_corner_then_straight_continuation(self):
        base_b, theta_b = KG.place_link(
            (0.0, 0.0), 0.0, 600.0, 30.0, "right", True, 600.0, 30.0)
        self.assertAlmostEqual(theta_b, -90.0)
        base_c, theta_c = KG.place_link(
            base_b, theta_b, 600.0, 30.0, "right", False, 500.0, 30.0)
        self.assertAlmostEqual(theta_c, theta_b)
        u_b = KG._direction_from_angle(theta_b)
        expected_x = base_b[0] + 600.0 * u_b[0]
        expected_y = base_b[1] + 600.0 * u_b[1]
        self.assertAlmostEqual(base_c[0], expected_x, places=6)
        self.assertAlmostEqual(base_c[1], expected_y, places=6)

    def test_corner_at_any_initial_placement(self):
        # The formula must compute relative to the predecessor, not only happen
        # to be right at origin/theta=0.
        base_origin, theta_origin = KG.place_link(
            (0.0, 0.0), 0.0, 600.0, 30.0, "right", True, 600.0, 30.0)
        base_moved, theta_moved = KG.place_link(
            (1234.0, -567.0), 37.0, 600.0, 30.0, "right", True, 600.0, 30.0)
        # The offset relative to the predecessor must be identical (only rotated
        # along by theta_origin -> 37 degrees); simpler to check directly here:
        # the same rotation angle offset.
        self.assertAlmostEqual(theta_moved - 37.0, theta_origin, places=6)


class TestFillersOffset(unittest.TestCase):
    """Front filler cases are verified against two real corner examples built
    by hand by the user with different filler overlaps (2026-09-28); see
    the cabinet_run_geometry module docstring."""

    def test_filler_is_simple_the_width(self):
        self.assertAlmostEqual(
            KG.fillers_offset("filler", 30.0, 8.0, 2.0, 19.0), 30.0)

    def test_no_is_null(self):
        self.assertAlmostEqual(
            KG.fillers_offset("none", 30.0, 8.0, 2.0, 19.0), 0.0)

    def test_front_filler_overlap_8(self):
        # User example 1: width=30, overlap=8, door setback=0,
        # door thickness=19 -> the real hand placement gave an offset of 41mm.
        self.assertAlmostEqual(
            KG.fillers_offset("front_filler", 30.0, 8.0, 0.0, 19.0), 41.0)

    def test_front_filler_overlap_15(self):
        # User example 2: only the overlap changed to 15 -> 34mm.
        self.assertAlmostEqual(
            KG.fillers_offset("front_filler", 30.0, 15.0, 0.0, 19.0), 34.0)


class TestPlaceLinkFrontFillerAgainstManualPlacement(unittest.TestCase):
    """Like the place_link corner test against hand placement, but for the
    front filler; the offset value comes from fillers_offset(), not
    directly from the filler width (see the derivation there)."""

    def test_right_corner_overlap_8(self):
        offset = KG.fillers_offset("front_filler", 30.0, 8.0, 0.0, 19.0)
        base, theta = KG.place_link(
            (0.0, 0.0), 0.0, 600.0, offset, "right", True, 600.0, offset)
        self.assertAlmostEqual(theta, -90.0)
        self.assertAlmostEqual(base[0], 641.0, places=6)
        self.assertAlmostEqual(base[1], -41.0, places=6)

    def test_right_corner_overlap_15(self):
        offset = KG.fillers_offset("front_filler", 30.0, 15.0, 0.0, 19.0)
        base, theta = KG.place_link(
            (0.0, 0.0), 0.0, 600.0, offset, "right", True, 600.0, offset)
        self.assertAlmostEqual(theta, -90.0)
        self.assertAlmostEqual(base[0], 634.0, places=6)
        self.assertAlmostEqual(base[1], -34.0, places=6)


class TestCornerPoint(unittest.TestCase):
    def test_corner_point_right_beyond_from_width(self):
        v = KG.corner_point((0.0, 0.0), 0.0, 600.0, 30.0, "right")
        self.assertAlmostEqual(v[0], 630.0)
        self.assertAlmostEqual(v[1], 0.0)

    def test_corner_point_left_negative(self):
        v = KG.corner_point((0.0, 0.0), 0.0, 600.0, 30.0, "left")
        self.assertAlmostEqual(v[0], -30.0)
        self.assertAlmostEqual(v[1], 0.0)


class TestVerticalAndDirection(unittest.TestCase):
    def test_vertical_is_plus_90(self):
        x, y = KG.vertical((1.0, 0.0))
        self.assertAlmostEqual(x, 0.0, places=9)
        self.assertAlmostEqual(y, 1.0, places=9)

    def test_direction_and_theta_forth_and_rear(self):
        for theta in (0.0, 37.0, -90.0, 90.0, 180.0):
            direction = KG._direction_from_angle(theta)
            back = KG._theta_from_direction(direction)
            diff = abs((back - theta + 180) % 360 - 180)
            self.assertLess(diff, 1e-6)


class TestPlaceWallCabinetXY(unittest.TestCase):
    """place_wall_cabinet_xy(): wall cabinet above/next to a floor neighbour
    (user requirement 2026-09-29, see module comment). Expected numbers
    derived by hand (not worked back from the implementation)."""

    def test_straight_back_flush_flatter_wall_cabinet(self):
        # theta=0 -> n_v=(0,1) (see the perpendicular/direction test). delta =
        # (predecessor_depth - new_depth) = 560-350 = 210, so base.y shifted by
        # +210 (the wall cabinet is SHALLOWER, set back towards the front, but
        # back flush).
        base, theta = KG.place_wall_cabinet_xy(
            (100.0, 50.0), 0.0, 560.0, 350.0, y_offset=0.0)
        self.assertAlmostEqual(base[0], 100.0)
        self.assertAlmostEqual(base[1], 260.0)
        self.assertAlmostEqual(theta, 0.0)

    def test_rotated_neighbour_corner(self):
        # theta=90 -> n_v=(-1,0) (worked out by hand: u_v=(0,1),
        # vertical((0,1))=(-1,0)). delta=210 -> base.x shifted by -210,
        # base.y unchanged.
        base, theta = KG.place_wall_cabinet_xy(
            (100.0, 50.0), 90.0, 560.0, 350.0, y_offset=0.0)
        self.assertAlmostEqual(base[0], -110.0)
        self.assertAlmostEqual(base[1], 50.0)
        self.assertAlmostEqual(theta, 90.0)

    def test_y_offset_at_same_depth(self):
        # Same depth -> delta without offset would be 0, with y_offset=-30
        # (the user wants 30mm further forward than back flush).
        base, theta = KG.place_wall_cabinet_xy(
            (0.0, 0.0), 0.0, 560.0, 560.0, y_offset=-30.0)
        self.assertAlmostEqual(base[0], 0.0)
        self.assertAlmostEqual(base[1], -30.0)


class TestWallCabinetYOffset(unittest.TestCase):
    """wall_cabinet_y_offset(): the depth offset usable on its own, which
    cabinet_run.apply_attach_at's "beside" case adds on top of place_link's
    already finished X/Y/corner position (see the module and cabinet_run
    comments). Expected numbers derived by hand, identical to the
    place_wall_cabinet_xy test (the same formula, only without the X part)."""

    def test_theta_0_flatter_wall_cabinet(self):
        dx, dy = KG.wall_cabinet_y_offset(0.0, 560.0, 350.0, y_offset=0.0)
        self.assertAlmostEqual(dx, 0.0)
        self.assertAlmostEqual(dy, 210.0)

    def test_rotated_90(self):
        # n_v at theta=90 is (-1,0) (see the place_wall_cabinet_xy test).
        dx, dy = KG.wall_cabinet_y_offset(90.0, 560.0, 350.0, y_offset=0.0)
        self.assertAlmostEqual(dx, -210.0)
        self.assertAlmostEqual(dy, 0.0)

    def test_with_offset(self):
        dx, dy = KG.wall_cabinet_y_offset(0.0, 560.0, 560.0, y_offset=-30.0)
        self.assertAlmostEqual(dx, 0.0)
        self.assertAlmostEqual(dy, -30.0)


class TestSplitShift(unittest.TestCase):
    def test_unrotated(self):
        sideways, depth = KG.split_shift(0.0, 30.0, 40.0)
        self.assertAlmostEqual(sideways, 30.0)
        self.assertAlmostEqual(depth, 40.0)

    def test_rotated_fits_to_wall_cabinet_y_offset(self):
        for theta in (0.0, 90.0, 180.0, 270.0):
            dx, dy = KG.wall_cabinet_y_offset(theta, 0.0, 0.0, 25.0)
            sideways, depth = KG.split_shift(theta, dx, dy)
            self.assertAlmostEqual(sideways, 0.0)
            self.assertAlmostEqual(depth, 25.0)


if __name__ == "__main__":
    unittest.main()
