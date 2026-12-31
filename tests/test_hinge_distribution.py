"""Hinges/mounting plates: the middle ones evenly between the lowest and
the topmost (user 2026-11-13: they sat right next to them)."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import hinge_calc as T


class TestSpread(unittest.TestCase):
    def _distances(self, h):
        z = [p["cup_z"] for p in T.compute_cup_hinge_positions(h, 500, 98, None, 9.5)]
        return z, [b - a for a, b in zip(z, z[1:])]

    def test_too_low_door_without_cup_hinge(self):
        self.assertEqual(T.compute_cup_hinge_positions(7, 500, 98, None, 9.5), [])

    def test_four_even(self):
        z, d = self._distances(1922)
        self.assertEqual(len(z), 4)
        # on the 32 grid: at most one hole distance difference
        self.assertLessEqual(max(d) - min(d), 32.0)

    def test_six_even(self):
        z, d = self._distances(2500)
        self.assertEqual(len(z), 6)
        self.assertLessEqual(max(d) - min(d), 32.0)

    def test_three_middle(self):
        z, d = self._distances(1500)
        self.assertEqual(len(z), 3)
        self.assertLessEqual(abs(d[0] - d[1]), 32.0)

    def test_used_holes_become_avoided(self):
        z_bot = 98
        all_ = T.compute_cup_hinge_positions(1922, 500, z_bot, None, 9.5)
        middle = all_[1]
        occupied = {round(z_bot + middle["hole1"], 1)}
        new = T.compute_cup_hinge_positions(1922, 500, z_bot, occupied, 9.5)
        self.assertEqual(len(new), 4)
        self.assertNotIn(round(z_bot + new[1]["hole1"], 1), occupied)
        self.assertNotIn(round(z_bot + new[1]["hole2"], 1), occupied)


class TestMarginHinge(unittest.TestCase):
    """D561 (user 2026-12-02): the lowest hinge looks down first and never
    jumps up over a shelf (H1/H2); the top one mirrored (H4)."""
    Z_BOT = 98

    def _hole(self):
        return T._hole_row_for_door(1922, self.Z_BOT, 9.5)

    def test_bottom_first_to_bottom(self):
        hole = self._hole()
        occupied = {round(self.Z_BOT + hole[3], 1)}           # upper hole of the normal pair
        bottom = T.compute_cup_hinge_positions(1922, 500, self.Z_BOT, occupied, 9.5)[0]
        self.assertEqual((bottom["hole1"], bottom["hole2"]), (hole[1], hole[2]))

    def test_bottom_never_over_the_bottom(self):
        hole = self._hole()
        occupied = {round(self.Z_BOT + x, 1) for x in hole[:4]}  # shelf low down: all low pairs taken
        bottom = T.compute_cup_hinge_positions(1922, 500, self.Z_BOT, occupied, 9.5)[0]
        self.assertEqual((bottom["hole1"], bottom["hole2"]), (hole[2], hole[3]))
        self.assertIn("warning", bottom)

    def test_top_never_under_the_bottom(self):
        hole = self._hole()
        occupied = {round(self.Z_BOT + hole[-1], 1)}
        top = T.compute_cup_hinge_positions(1922, 500, self.Z_BOT, occupied, 9.5)[-1]
        self.assertEqual((top["hole1"], top["hole2"]), (hole[-2], hole[-1]))
        self.assertIn("warning", top)


if __name__ == "__main__":
    unittest.main()


class TestDoorHardware(unittest.TestCase):
    """The one truth per door (D383): cup, plate, side."""

    def _obj(self, **k):
        from types import SimpleNamespace
        d = dict(DoorPosition="overlay", DoorThickness=19.0, DoorSetbackInset=0.0,
                 MountingPlate="cross", PlinthKind="none", BottomThickness=19.0,
                 CabinetThickness=19.0, InteriorData="")
        d.update(k)
        return SimpleNamespace(**d)

    EMPTY = {"fixed": set(), "faces": {}}
    DOOR = {"label": "Tür 1", "x_start": 100.0, "z_bot": 2.0, "w": 500.0, "h": 1922.0,
            "din": "DIN L", "front_id": "F1"}

    def test_cross_plate_holes_and_cup(self):
        b = T.door_hardware(self._obj(), self.DOOR, self.EMPTY)
        self.assertEqual(b["mounting_plate"], "cross")
        self.assertEqual(b["face"], "+x")
        self.assertEqual(b["hinge_part"], "side_left")
        raw = T.compute_cup_hinge_positions(1922, 500, 2.0, set(), 9.5)
        self.assertEqual(len(b["hinge_list"]), len(raw))
        for band, p in zip(b["hinge_list"], raw):
            self.assertAlmostEqual(band["cup"]["x"], 100.0 + T.cup_middle())
            self.assertAlmostEqual(band["cup"]["z"], 2.0 + p["cup_z"])
            ys = [l["y"] for l in band["board"]["holes"]]
            zs = [l["z"] for l in band["board"]["holes"]]
            self.assertEqual(ys, [T.CROSS_PLATE_Y_OVERLAY] * 2)
            self.assertEqual(zs, [2.0 + p["hole1"], 2.0 + p["hole2"]])
            self.assertTrue(all(l["d"] == 5.0 and l["depth"] == 12.0
                                for l in band["board"]["holes"]))

    def test_dowels_beside_the_cup(self):
        # Sensys 8645i TH 52 x 5,5: two Ø10 x 11, cup z ± 26, 5.5 towards the door middle
        for din, side in (("DIN L", 1.0), ("DIN R", -1.0)):
            b = T.door_hardware(self._obj(), dict(self.DOOR, din=din), self.EMPTY)
            for band in b["hinge_list"]:
                cup = band["cup"]
                self.assertEqual([(d["x"], d["z"], d["z_door"], d["d"], d["depth"]) for d in cup["dowels"]],
                                 [(cup["x"] + side * 5.5, cup["z"] + dz, cup["z_door"] + dz, 10.0, 11.0)
                                  for dz in (-26.0, 26.0)])
                self.assertEqual({d["edge_distance"] for d in cup["dowels"]}, {T.cup_middle() + 5.5})
        self.assertTrue(T.door_too_thin(14.9))
        self.assertFalse(T.door_too_thin(15.0))

    def test_linear_inset_right(self):
        o = self._obj(MountingPlate="linear", DoorPosition="inset", DoorThickness=22.0,
                      DoorSetbackInset=3.0)
        t = dict(self.DOOR, din="DIN R")
        b = T.door_hardware(o, t, self.EMPTY)
        self.assertEqual(b["face"], "-x")
        self.assertEqual(b["hinge_part"], "side_right")
        y1, y2 = T.linear_y("inset", 22.0, 3.0)
        self.assertGreater(y1, T.LINEAR_Y1)          # moves back along
        for band in b["hinge_list"]:
            self.assertAlmostEqual(band["cup"]["x"], 100.0 + 500.0 - T.cup_middle())
            self.assertEqual([(l["y"], l["z"]) for l in band["board"]["holes"]],
                             [(y1, band["cup"]["z"]), (y2, band["cup"]["z"])])

    def test_only_board_and_face_the_board(self):
        # R2: a shelf on the other side or face does not count, one on the
        # same does (D398: every grid hole within its thickness)
        free = T.door_hardware(self._obj(), self.DOOR, self.EMPTY)["hinge_list"]
        z = free[1]["board"]["holes"][0]["z"]
        different = {"fixed": set(), "faces": {("side_right", "-x"): {z}, ("side_left", "-x"): {z}}}
        equal = {"fixed": set(), "faces": {("side_left", "+x"): {z}}}
        self.assertEqual(T.door_hardware(self._obj(), self.DOOR, different)["hinge_list"], free)
        new = T.door_hardware(self._obj(), self.DOOR, equal)["hinge_list"]
        self.assertNotIn(z, [l["z"] for b in new for l in b["board"]["holes"]])

    def test_partition_stays(self):
        t = dict(self.DOOR, hinge_part="partition_1")
        self.assertEqual(T.door_hardware(self._obj(), t, self.EMPTY)["hinge_part"], "partition_1")


class TestOwnHinges(unittest.TestCase):
    """Point 3 (user 2026-12-02, S3-S8, D563-D565): hinges set by hand."""
    Z_BOT, H = 98, 1922

    def test_raster_snaps_on_hole_pair(self):
        middle = T.raster_middle(self.H, self.Z_BOT, 9.5)
        zs, reason = T.own_check(self.H, self.Z_BOT, 9.5, {"kind": "grid", "z": [middle[2] + 10, middle[-1]]})
        self.assertIsNone(reason)
        self.assertEqual(zs, [middle[2], middle[-1]])
        p = T.own_positions(self.H, self.Z_BOT, 9.5, {"kind": "grid", "z": zs})
        hole = T._hole_row_for_door(self.H, self.Z_BOT, 9.5)
        self.assertEqual((p[0]["hole1"], p[0]["hole2"]), (hole[2], hole[3]))

    def test_free_own_holes(self):
        p = T.own_positions(self.H, self.Z_BOT, 9.5, {"kind": "free", "z": [100.3, 1000]})
        self.assertEqual(p[0], {"hole1": 84.5, "hole2": 116.5, "cup_z": 100.5})

    def test_limits_and_distance(self):
        lo, hi = T.band_limits(self.H)
        self.assertIsNone(T.own_check(self.H, self.Z_BOT, 9.5, {"kind": "free", "z": [lo - 1, 900]})[0])
        self.assertIsNone(T.own_check(self.H, self.Z_BOT, 9.5, {"kind": "free", "z": [hi + 1, 900]})[0])
        self.assertIsNone(T.own_check(self.H, self.Z_BOT, 9.5, {"kind": "free", "z": [500, 560]})[0])
        self.assertIsNotNone(T.own_check(self.H, self.Z_BOT, 9.5, {"kind": "free", "z": [500, 564]})[0])

    def test_bottom_in_away_warns(self):
        p = T.own_positions(self.H, self.Z_BOT, 9.5, {"kind": "free", "z": [500, 1500]},
                                {self.Z_BOT + 520})
        self.assertIn("warning", p[0])
        self.assertNotIn("warning", p[1])

    def test_door_hardware_takes_own_else_auto(self):
        o = TestDoorHardware()._obj(BottomThickness=19.0)
        empty = {"fixed": set(), "faces": {}}
        t = dict(TestDoorHardware.DOOR, hinges={"kind": "free", "z": [150, 900, 1700]})
        b = T.door_hardware(o, t, empty)
        self.assertEqual(b["kind"], "free")
        self.assertEqual([x["cup"]["z_door"] for x in b["hinge_list"]], [150, 900, 1700])
        broken = dict(t, h=800.0)                # door got lower: back to auto (S8)
        b2 = T.door_hardware(o, broken, empty)
        self.assertEqual(b2["kind"], "auto")
        self.assertTrue(b2["custom_discarded"])
