"""Holes of the Actro runner in the side (round Y step 4)."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import actro_calc as A


class TestRunnersHoles(unittest.TestCase):
    def test_front_two_holes(self):
        # built-in overlay: 3rd runner hole on the 37 row
        location = A.drawer_location("drawer")
        self.assertEqual(A.runners_holes("L", 500, location["hole_y"]),
                         [37.0, 69.0, 261.0, 293.0])

    def test_inner_behind_overlay_door(self):
        location = A.drawer_location("behind_door", "overlay", 19.0, 0.0, 14.0)
        self.assertEqual(A.runners_holes("L", 400, location["hole_y"]),
                         [37.0, 69.0, 229.0, 261.0])

    def test_inner_wo_needed(self):
        location = A.drawer_location("inner_drawer", wall_thickness=14.0)
        self.assertEqual(A.runners_holes("L", 400, location["hole_y"]),
                         [33.0, 65.0, 225.0, 257.0])

    def test_rear_holes_from_table(self):
        old = A.ACTRO_HOLE_PATTERNS["L"]
        try:
            A.ACTRO_HOLE_PATTERNS["L"] = [(450, 600, [224, 256])]
            self.assertEqual(A.runners_holes("L", 500, 37.0),
                             [37.0, 69.0, 261.0, 293.0])
            self.assertEqual(A.runners_holes("L", 300, 37.0), [37.0, 69.0])
        finally:
            A.ACTRO_HOLE_PATTERNS["L"] = old

    def test_table_d190(self):
        # user 2026-11-13: all from the first hole (37), always +32
        expected = {("L", 250): [128, 160], ("L", 300): [128, 160],
                    ("L", 320): [192, 224], ("L", 420): [192, 224],
                    ("L", 450): [224, 256], ("L", 600): [224, 256],
                    ("XL", 450): [224, 256, 288], ("XL", 500): [224, 256, 320],
                    ("XL", 520): [224, 256, 320], ("XL", 600): [224, 256, 320],
                    ("XL", 650): [224, 256, 416], ("XL", 750): [224, 256, 416]}
        for (series, nl), back in expected.items():
            self.assertEqual(A.runners_holes(series, nl, 37.0),
                             sorted([37.0, 69.0] + [37.0 + h for h in back]), (series, nl))

    def test_xs_like_l(self):
        # user 2026-11-13: XS only 270 and 300, holes like L
        self.assertEqual(A.ACTRO_LENGTHS["XS"], [270, 300])
        for nl in (270, 300):
            self.assertEqual(A.runners_holes("XS", nl, 37.0),
                             A.runners_holes("L", nl, 37.0))

    def test_each_nl_has_on_hole_pattern(self):
        for series in ("XS", "L", "XL"):
            short = series.split("–")[0].strip()
            for nl in A.ACTRO_LENGTHS[series]:
                self.assertIsNotNone(A.hole_pattern_for(short, nl), (series, nl))

    def test_hole(self):
        self.assertEqual((A.RUNNER_DRILL_D, A.RUNNER_DRILL_DEPTH), (5.0, 13.0))



class TestRunnersWorld(unittest.TestCase):
    """Holes in 3D: face and drilling direction per board."""

    def test_left_right_spacer(self):
        import part_features as TF
        list_ = [
            {"part_id": "side_left", "shape": "board",
             "bounds": {"o": [0, 0, 0], "size": [19, 560, 720]}},
            {"part_id": "side_right", "shape": "board",
             "bounds": {"o": [581, 0, 0], "size": [19, 560, 720]}},
            {"part_id": "DS", "shape": "board", "type": "spacer", "d": 28,
             "bounds": {"o": [19, 4, 30]}},
            {"type": "hardware_item", "runner": {"z": 60.5, "ys": [37.0, 69.0],
                                            "left": "side_left", "right": "side_right"}},
            {"type": "hardware_item", "runner": {"z": 300.5, "ys": [37.0],
                                            "left": "DS", "right": "side_right"}},
        ]
        b = TF.runners_holes_world(list_)
        self.assertEqual(len(b), 6)
        left = [x for x in b if x["part_id"] == "side_left"]
        self.assertEqual({(x["x"], x["direction"]) for x in left}, {(19.0, -1)})
        right = [x for x in b if x["part_id"] == "side_right"]
        self.assertEqual({(x["x"], x["direction"]) for x in right}, {(581.0, 1)})
        ds = [x for x in b if x["part_id"] == "DS"]
        self.assertEqual([(x["x"], x["y"], x["z"]) for x in ds], [(47.0, 37.0, 300.5)])


if __name__ == "__main__":
    unittest.main()
