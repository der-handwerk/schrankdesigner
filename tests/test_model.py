"""model.py: cascade rules and CabinetModel, without FreeCAD."""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import fields  # noqa: E402
import model  # noqa: E402

SETTINGS = {"back_panel.cut_back": 1.0}


def ctx(slope=False, strip=False, carrier=None, wall_distance=None):
    return model.Context(setting=SETTINGS.get, slope_in_room=lambda: slope,
                         strip_on_slope=lambda: strip, carrier=lambda: carrier,
                         wall_distance=wall_distance or (lambda wall: None))


class FakeCabinet:
    """Every table property with a plain value; setattr records writes."""

    def __init__(self, **values):
        zero = {"Length": 0.0, "Distance": 0.0, "Float": 0.0, "Integer": 0, "Bool": False,
                "String": "", "Enumeration": None}
        for f in fields.CABINET:
            v = f.default if f.default is not None else zero.get(f.type)
            if f.type == "Enumeration" and v is None:
                v = f.choice_list()[0] if not isinstance(f.choices, str) else ""
            object.__setattr__(self, f.prop, v)
        base = {"CabinetThickness": 19.0, "BackPanelThickness": 8.0, "PartThicknessCustom": "[]",
                "BackPanelConstruction": "applied", "DoorPosition": "overlay", "DoorSetback": 2.0,
                "FillerKindTop": "none", "RoofSlopeLid": "sloped", "Label": "Korpus"}
        base.update({p: 19.0 for p in model.PART_THICKNESS})
        base.update(values)
        for k, v in base.items():
            object.__setattr__(self, k, v)
        self.written = {}

    def __setattr__(self, name, value):
        if name != "written":
            self.written[name] = value
        object.__setattr__(self, name, value)


class TestThickness(unittest.TestCase):
    def test_general_change_moves_following_parts(self):
        m = model.CabinetModel(FakeCabinet(), ctx())
        changed = m.set("CabinetThickness", 22.0)
        self.assertEqual({m.get(p) for p in model.PART_THICKNESS}, {22.0})
        self.assertTrue(set(model.PART_THICKNESS) <= changed)

    def test_part_set_by_hand_stays(self):
        m = model.CabinetModel(FakeCabinet(), ctx())
        m.set("TopThickness", 37.0)
        self.assertEqual(json.loads(m.get(model.HAND_SET)), ["TopThickness"])
        m.set("CabinetThickness", 25.0)
        self.assertEqual(m.get("TopThickness"), 37.0)
        self.assertEqual(m.get("LeftSideThickness"), 25.0)
        self.assertEqual(m.thickness_question(), ["TopThickness"])

    def test_part_equal_to_general_follows_again(self):
        m = model.CabinetModel(FakeCabinet(PartThicknessCustom='["TopThickness"]',
                                           TopThickness=37.0), ctx())
        m.set("TopThickness", 19.0)
        self.assertEqual(m.get(model.HAND_SET), "[]")

    def test_follow_again_button(self):
        m = model.CabinetModel(FakeCabinet(PartThicknessCustom='["BottomThickness"]',
                                           BottomThickness=33.0, CabinetThickness=22.0,
                                           LeftSideThickness=22.0, RightSideThickness=22.0,
                                           TopThickness=22.0), ctx())
        m.parts_follow_again()
        self.assertEqual(m.get("BottomThickness"), 22.0)
        self.assertEqual(m.get(model.HAND_SET), "[]")


class TestBackPanel(unittest.TestCase):
    def test_each_construction(self):
        want = {"applied": {"BackPanelInset": 0.0, "BackPanelRebateTop": True},
                "rebated": {"BackPanelInset": 9.0, "BackPanelRebateDepth": 12.0},
                "grooved": {"BackPanelInset": 18.0, "BackPanelRebateDepth": 6.0},
                "inset": {"BackPanelInset": 8.0}}
        for constr, exp in want.items():
            m = model.CabinetModel(FakeCabinet(BackPanelConstruction="none"), ctx())
            m.set("BackPanelConstruction", constr)
            for p, v in exp.items():
                self.assertEqual(m.get(p), v, (constr, p))
            self.assertEqual(m.get("BackPanelCutBack"), 1.0)

    def test_start_rules_make_new_cabinet_consistent(self):
        k = FakeCabinet(BackPanelConstruction="grooved", BackPanelInset=0.0, BackPanelRebateDepth=12.0)
        model.start_rules(k, ctx())
        self.assertEqual((k.BackPanelInset, k.BackPanelRebateDepth), (18.0, 6.0))


    def test_inset_follows_thickness_while_default(self):
        m = model.CabinetModel(FakeCabinet(BackPanelConstruction="grooved", BackPanelInset=18.0), ctx())
        self.assertIn("BackPanelInset", m.set("BackPanelThickness", 10.0))
        self.assertEqual(m.get("BackPanelInset"), 20.0)

    def test_changed_inset_stays(self):
        m = model.CabinetModel(FakeCabinet(BackPanelConstruction="rebated", BackPanelInset=15.0), ctx())
        m.set("BackPanelThickness", 10.0)
        self.assertEqual(m.get("BackPanelInset"), 15.0)

    def test_laid_on_inset_stays_zero(self):
        m = model.CabinetModel(FakeCabinet(BackPanelConstruction="applied", BackPanelInset=0.0), ctx())
        m.set("BackPanelThickness", 10.0)
        self.assertEqual(m.get("BackPanelInset"), 0.0)

    def test_settings_run_the_rules(self):
        k = FakeCabinet(BackPanelConstruction="applied", BackPanelInset=0.0)
        m = model.CabinetModel(k, ctx())
        changed = m.apply_settings({"BackPanelConstruction": "grooved", "BackPanelThickness": 10.0})
        self.assertEqual(m.get("BackPanelInset"), 20.0)
        self.assertLessEqual({"BackPanelConstruction", "BackPanelThickness", "BackPanelInset"}, changed)
        m.write()
        self.assertEqual((k.BackPanelConstruction, k.BackPanelInset, k.BackPanelRebateDepth), ("grooved", 20.0, 6.0))

    def test_settings_thickness_moves_following_parts(self):
        m = model.CabinetModel(FakeCabinet(), ctx())
        m.apply_settings({"CabinetThickness": 22.0})
        self.assertEqual({m.get(p) for p in model.PART_THICKNESS}, {22.0})
        self.assertEqual(m.get(model.HAND_SET), "[]")


class TestOtherRules(unittest.TestCase):
    def test_worktop_removes_top_strip(self):
        m = model.CabinetModel(FakeCabinet(FillerKindTop="filler"), ctx())
        m.set("Worktop", True)
        self.assertEqual(m.get("FillerKindTop"), "none")

    def test_worktop_keeps_strip_on_slope_piece(self):
        m = model.CabinetModel(FakeCabinet(FillerKindTop="filler"), ctx(strip=True))
        m.set("Worktop", True)
        self.assertEqual(m.get("FillerKindTop"), "filler")

    def test_slope_off_brings_own_height_back(self):
        m = model.CabinetModel(FakeCabinet(FollowsRoofSlope=True, CustomHeight=900.0,
                                           Height=1400.0), ctx(slope=True))
        m.set("FollowsRoofSlope", False)
        self.assertEqual(m.get("Height"), 900.0)

    def test_straight_top_needs_front_strip(self):
        m = model.CabinetModel(FakeCabinet(FollowsRoofSlope=True), ctx(slope=True))
        m.set("RoofSlopeLid", "straight_filler")
        self.assertEqual(m.get("FillerKindTop"), "front_filler")

    def test_inset_door_has_no_setback(self):
        m = model.CabinetModel(FakeCabinet(), ctx())
        m.set("DoorPosition", "inset")
        self.assertEqual(m.get("DoorSetback"), 0.0)


class TestHangHeight(unittest.TestCase):
    """Hang height row (R2 point 1, user 2026-12-14)."""

    def test_relative_ends_kitchen(self):
        m = model.CabinetModel(FakeCabinet(AttachMounting="wall", KitchenFollows=True,
                                           AttachZMode="absolute"), ctx())
        m.set("AttachZMode", "relative")
        self.assertFalse(m.get("KitchenFollows"))

    def test_absolute_keeps_kitchen(self):
        m = model.CabinetModel(FakeCabinet(AttachMounting="wall", KitchenFollows=True,
                                           AttachZMode="relative"), ctx())
        m.set("AttachZMode", "absolute")
        self.assertTrue(m.get("KitchenFollows"))


class TestRoom(unittest.TestCase):
    def test_wall_chosen_keeps_cabinet_close(self):
        m = model.CabinetModel(FakeCabinet(RoomFromRight=True, RoomDistance=9999.0, RoomFromWall=300.0,
                                           RoomTurned=True), ctx(wall_distance=lambda w: 1230.0 + w))
        m.set("RoomWall", 2)
        self.assertEqual((m.get("RoomFromRight"), m.get("RoomDistance"), m.get("RoomFromWall"),
                          m.get("RoomTurned")), (False, 1231.0, 0.0, False))

    def test_free_keeps_values(self):
        m = model.CabinetModel(FakeCabinet(RoomWall=1, RoomDistance=500.0), ctx(wall_distance=lambda w: 0.0))
        m.set("RoomWall", 0)
        self.assertEqual(m.get("RoomDistance"), 500.0)


class TestName(unittest.TestCase):
    def test_name_is_stripped_and_never_empty(self):
        k = FakeCabinet()
        m = model.CabinetModel(k, ctx())
        self.assertEqual(m.set("Label", "   "), set())
        m.set("Label", "  US links ")
        self.assertEqual(m.write(), {"Label": "US links"})
        self.assertEqual(k.Label, "US links")


class TestEntries(unittest.TestCase):
    def test_cut_entries_keep_the_cabinet_form(self):
        m = model.CabinetModel(FakeCabinet(Scribes=""), ctx())
        self.assertEqual(m.entry("Scribes", ("worktop", "back"), 0.0), 0.0)
        text = m.with_entry("Scribes", ("plinth_front", "bottom"), 15.0)
        m.set("Scribes", text)
        text = m.with_entry("Scribes", ("filler_left", "left"), 10.0)
        m.set("Scribes", text)
        # parts in scribe.PARTS order, whatever order they were set in
        self.assertEqual(m.get("Scribes"),
                         '{"filler_left": {"left": 10.0}, "plinth_front": {"bottom": 15.0}}')
        m.set("Scribes", m.with_entry("Scribes", ("filler_left", "left"), 0.0))
        m.set("Scribes", m.with_entry("Scribes", ("plinth_front", "bottom"), 0.0))
        self.assertEqual(m.get("Scribes"), "")


class TestEdgeBand(unittest.TestCase):
    def test_edge_entries_in_the_old_form(self):
        m = model.CabinetModel(FakeCabinet(CabinetEdgeBands=""), ctx())
        m.set("CabinetEdgeBands", m.with_entry("CabinetEdgeBands", ("top", "back"), {"active": False}))
        m.set("CabinetEdgeBands", m.with_entry("CabinetEdgeBands", ("side_left", "front"),
                                               {"thickness": 1, "active": True, "kind": " ABS ", "decor": ""}))
        self.assertEqual(m.get("CabinetEdgeBands"),
                         '{"side_left": {"front": {"kind": "ABS", "decor": "", "active": true, "thickness": 1.0}}, '
                         '"top": {"back": {"active": false}}}')
        m.set("CabinetEdgeBands", m.with_entry("CabinetEdgeBands", ("top", "back"), None))
        self.assertIsNone(m.entry("CabinetEdgeBands", ("top", "back")))


class TestMaterial(unittest.TestCase):
    def test_material_entries_in_the_old_form(self):
        m = model.CabinetModel(FakeCabinet(CabinetMaterials="", PartMaterials=""), ctx())
        m.set("CabinetMaterials", m.with_entry("CabinetMaterials", ("fronts",), {"kind": "MDF", "decor": " "}))
        m.set("CabinetMaterials", m.with_entry("CabinetMaterials", ("cabinet",), {"kind": "", "decor": "W1000 "}))
        self.assertEqual(m.get("CabinetMaterials"),
                         '{"cabinet": {"kind": "", "decor": "W1000"}, "fronts": {"kind": "MDF", "decor": ""}}')
        m.set("PartMaterials", m.with_entry("PartMaterials", ("bottom",), {"kind": "", "decor": ""}))
        self.assertEqual(m.get("PartMaterials"), "")


class TestWorktopShared(unittest.TestCase):
    def test_covered_cabinet_shows_the_carriers_worktop(self):
        carrier = FakeCabinet(Worktop=True, WorktopThickness=38.0)
        m = model.CabinetModel(FakeCabinet(WorktopThickness=20.0), ctx(carrier=carrier))
        self.assertEqual((m.get("Worktop"), m.get("WorktopThickness")), (True, 38.0))
        self.assertEqual(m.get("Width"), 600.0)


class TestWrite(unittest.TestCase):
    def test_no_change_writes_nothing(self):
        k = FakeCabinet()
        m = model.CabinetModel(k, ctx())
        k.written.clear()
        self.assertEqual(m.write(), {})
        self.assertEqual(k.written, {})

    def test_writes_only_changed(self):
        k = FakeCabinet()
        m = model.CabinetModel(k, ctx())
        k.written.clear()
        m.set("Width", 800.0)
        m.set("Width", 600.0)          # back to the start: nothing to write
        m.set("Height", 900.0)
        self.assertEqual(m.write(), {"Height": 900.0})
        self.assertEqual(k.written, {"Height": 900.0})
        self.assertEqual(m.changed(), {})


if __name__ == "__main__":
    unittest.main()


class TestKitchen(unittest.TestCase):
    """Point 4 (user 2026-12-02, K1-K9, D566 a, D567 c, D568 a)."""
    KITCHEN = dict(WorktopHeight=910.0, KitchenTopEdge=2150.0, KitchenWallGap=550.0,
                  KitchenWallMode="bottom_edge", WorktopThickness=38.0,
                  PlinthKind="plinth_front", PlinthHeight=100.0, Height=720.0)

    def _m(self, **k):
        return model.CabinetModel(FakeCabinet(**dict(self.KITCHEN, **k)), ctx())

    def test_base_cabinet_from_worktop_height(self):
        m = self._m()
        m.set("KitchenFollows", True)
        self.assertEqual(m.get("Height"), 772.0)          # 910 - 100 - 38
        self.assertTrue(m.get("Worktop"))           # switched on: it gets its worktop
        m.set("PlinthHeight", 150.0)                      # plinth up: carcass down, AH stays
        self.assertEqual(m.get("Height"), 722.0)
        m.set("PlinthKind", "feet")
        m.set("FootHeight", 120.0)
        self.assertEqual(m.get("Height"), 752.0)

    def test_tall_cabinet_to_top_line(self):
        m = self._m(KitchenFollows=True)
        m.set("KitchenKind", "tall")
        self.assertEqual(m.get("Height"), 2050.0)         # 2150 - 100

    def test_wall_cabinet_underside_and_both(self):
        m = self._m(KitchenFollows=True, AttachMounting="wall", PlinthKind="none", Height=650.0)
        m.set("WorktopHeight", 900.0)
        self.assertEqual((m.get("AttachZMode"), m.get("AttachZOffset"), m.get("Height")),
                         ("absolute", 1450.0, 650.0))
        m.set("KitchenWallMode", "both_edges")
        self.assertEqual(m.get("Height"), 700.0)          # 2150 - 1450

    def test_off_keeps_own_height(self):
        m = self._m()
        m.set("PlinthHeight", 150.0)
        self.assertEqual(m.get("Height"), 720.0)

    def test_slope_wins(self):
        m = model.CabinetModel(FakeCabinet(**dict(self.KITCHEN, FollowsRoofSlope=True)), ctx(slope=True))
        m.set("KitchenFollows", True)
        self.assertEqual(m.get("Height"), 720.0)

    def test_settings_sync_moves_all(self):
        m = self._m(KitchenFollows=True, Height=772.0)
        m.apply_settings({"WorktopHeight": 950.0})
        self.assertEqual(m.get("Height"), 812.0)

    def test_tall_switched_on_gets_no_worktop(self):
        m = self._m(KitchenKind="tall")
        m.set("KitchenFollows", True)
        self.assertFalse(m.get("Worktop"))
