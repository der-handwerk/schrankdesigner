"""
Tests for connectors.py: pure connector logic (enumeration, position
calculation, override resolution), no FreeCAD dependency.
Run from the SchrankDesigner root folder:
    python3 -m unittest discover -s tests
"""

import json
import unittest

import connectors



def setUpModule():
    # Independent of the user's local connector values
    # (connectors.types in settings.json, Einstellungen > Verbinder):
    # only the catalog's code defaults count
    import copy
    import settings as ES
    data = copy.deepcopy(ES.new_load())
    data.get("connectors", {}).pop("types", None)
    ES._cache = data


def tearDownModule():
    import settings as ES
    ES.new_load()


class _Obj:
    """Minimal stand-in for a FreeCAD object with ConnectorOverrides."""
    def __init__(self, overrides=None, width=1200.0, height=720.0, cabinet_thickness=19.0,
                 ob_thickness=19.0, ub_thickness=19.0,
                 corner_ob_l="side_through", corner_ob_r="side_through",
                 corner_ub_l="side_through", corner_ub_r="side_through"):
        self.ConnectorOverrides = json.dumps(overrides or {}, ensure_ascii=False)
        self.Width = width
        self.Height = height
        self.CabinetThickness = cabinet_thickness
        self.TopThickness = ob_thickness
        self.BottomThickness = ub_thickness
        self.CornerJointTopLeft = corner_ob_l
        self.CornerJointTopRight = corner_ob_r
        self.CornerJointBottomLeft = corner_ub_l
        self.CornerJointBottomRight = corner_ub_r


class TestEnumerateCabinetJoints(unittest.TestCase):
    def test_four_corners(self):
        joints = connectors.enumerate_cabinet_joints()
        self.assertEqual(len(joints), 4)
        ids = {j["joint_id"] for j in joints}
        self.assertEqual(ids, {"corner_top_left", "corner_top_right", "corner_bottom_left", "corner_bottom_right"})
        self.assertTrue(all(j["category"] == "cabinet" for j in joints))

    def test_panels_tuple_present(self):
        for j in connectors.enumerate_cabinet_joints():
            self.assertEqual(len(j["panels"]), 2)


class TestComputePositions(unittest.TestCase):
    def test_two_connector_at_front_back(self):
        pos = connectors.compute_positions(600, 2, 50, 50)
        self.assertEqual(pos, [50.0, 550.0])

    def test_three_connector_middle_even(self):
        pos = connectors.compute_positions(600, 3, 50, 50)
        self.assertEqual(pos, [50.0, 300.0, 550.0])

    def test_five_connector_even_spread(self):
        pos = connectors.compute_positions(1000, 5, 100, 100)
        self.assertEqual(pos, [100.0, 300.0, 500.0, 700.0, 900.0])

    def test_on_connector_lies_centred(self):
        pos = connectors.compute_positions(600, 1, 50, 50)
        self.assertEqual(pos, [300.0])

    def test_null_connector_empty_list(self):
        self.assertEqual(connectors.compute_positions(600, 0, 50, 50), [])


class TestResolve(unittest.TestCase):
    def test_dowel_screw_ticks(self):
        # "Dowel / screw" (user 2026-12-27): the ticks give the part the build uses
        r = lambda **e: connectors.resolve_from_override(dict(type="dowel_screw", **e), "cabinet", 19.0)
        both = r()
        self.assertEqual((both["type"], both["size"], both["dowel"], both["family"]),
                         ("screw", "4x50", True, "dowel_screw"))
        self.assertEqual(connectors.designation(both), "Screw 4x50 + dowel 8x40")
        self.assertEqual((r(screw=False)["type"], r(screw=False)["size"]), ("dowel", "8x40"))
        self.assertEqual((r(dowel=False, screw_size="5x60")["type"], r(dowel=False, screw_size="5x60")["size"]),
                         ("screw", "5x60"))
        self.assertEqual(r(dowel=False, screw=False)["type"], "none")
        # sloped corner: dowel only stays, with the screw a Lamello
        m = lambda **e: connectors.resolve_from_override(dict(type="dowel_screw", **e), "cabinet", 19.0,
                                                        mitre=True)["type"]
        self.assertEqual((m(), m(screw=False)), ("biscuit", "dowel"))

    def test_no_override_follows_category_standard(self):
        obj = _Obj()
        joint = {"joint_id": "corner_top_left", "category": "cabinet"}
        result = connectors.resolve(obj, joint)
        self.assertEqual(result["type"], "screw")
        self.assertIn("guide_mm", result)      # D439: distance instead of count
        self.assertIn("height_mode", result)

    def test_shelf_category_has_own_standard(self):
        obj = _Obj()
        joint = {"joint_id": "Einlegeboden_1_SeiteLinks", "category": "shelf"}
        result = connectors.resolve(obj, joint)
        self.assertEqual(result["type"], "shelf_support_row")

    def test_typ_override_brings_own_catalog_values_with(self):
        obj = _Obj({"corner_top_left": {"type": "biscuit"}})
        joint = {"joint_id": "corner_top_left", "category": "cabinet"}
        result = connectors.resolve(obj, joint)
        self.assertEqual(result["type"], "biscuit")
        self.assertEqual(result["guide_mm"], 150.0)

    def test_height_only_override_keeps_category_typ(self):
        obj = _Obj({"corner_top_left": {"height_mode": "distance_from_bottom", "height_value_mm": 3.0}})
        joint = {"joint_id": "corner_top_left", "category": "cabinet"}
        result = connectors.resolve(obj, joint)
        self.assertEqual(result["type"], "screw")
        self.assertEqual(result["height_mode"], "distance_from_bottom")
        self.assertEqual(result["height_value_mm"], 3.0)

    def test_typ_and_height_together_overridden(self):
        # height free (Lamello); for Minifix the system sets it (N1,
        # see the catalog N1 test for the fixed Minifix height)
        obj = _Obj({"corner_top_left": {"type": "biscuit", "height_mode": "distance_from_bottom",
                                 "height_value_mm": 12.0}})
        joint = {"joint_id": "corner_top_left", "category": "cabinet"}
        result = connectors.resolve(obj, joint)
        self.assertEqual(result["type"], "biscuit")
        self.assertEqual(result["height_mode"], "distance_from_bottom")
        self.assertEqual(result["height_value_mm"], 12.0)  # overridden

    def test_other_joint_id_untouched(self):
        obj = _Obj({"corner_top_left": {"type": "minifix"}})
        joint = {"joint_id": "corner_top_right", "category": "cabinet"}
        result = connectors.resolve(obj, joint)
        self.assertEqual(result["type"], "screw")


class TestSetOverride(unittest.TestCase):
    def test_set_and_read(self):
        obj = _Obj()
        connectors.set_override(obj, "corner_top_left", "type", "clamex_p")
        overrides = json.loads(obj.ConnectorOverrides)
        self.assertEqual(overrides["corner_top_left"]["type"], "clamex_p")

    def test_remove_single_field_keeps_other(self):
        obj = _Obj({"corner_top_left": {"type": "minifix", "height_value_mm": 5.0}})
        connectors.set_override(obj, "corner_top_left", "type", None)
        overrides = json.loads(obj.ConnectorOverrides)
        self.assertNotIn("type", overrides["corner_top_left"])
        self.assertEqual(overrides["corner_top_left"]["height_value_mm"], 5.0)

    def test_remove_last_field_removed_joint_id(self):
        obj = _Obj({"corner_top_left": {"type": "minifix"}})
        connectors.set_override(obj, "corner_top_left", "type", None)
        overrides = json.loads(obj.ConnectorOverrides)
        self.assertNotIn("corner_top_left", overrides)


class TestHeightPositionMm(unittest.TestCase):
    """height_position_mm(): resolving height_mode/height_value_mm into an
    absolute position (mm) from face A (t=0), for the detail drawing."""

    def test_centred(self):
        self.assertEqual(connectors.height_position_mm("centred", 0, 19.0), 9.5)

    def test_distance_from_bottom(self):
        self.assertEqual(connectors.height_position_mm("distance_from_bottom", 3.0, 19.0), 3.0)

    def test_distance_from_top(self):
        self.assertEqual(connectors.height_position_mm("distance_from_top", 3.0, 19.0), 16.0)

    def test_clamped_on_thickness(self):
        self.assertEqual(connectors.height_position_mm("distance_from_bottom", 50.0, 19.0), 19.0)
        self.assertEqual(connectors.height_position_mm("distance_from_top", 50.0, 19.0), 0.0)


class TestPanelGeometry(unittest.TestCase):
    """Covers the bug report of 2026-08-26: the schematic drawing always
    showed "bottom/top run through", regardless of the real
    CornerJointTopLeft/TopRight/BottomLeft/BottomRight construction. The
    default is "side through" (sides run through, bottom/top sit between
    them): exactly the other way round."""

    def test_default_inset_sides_go_full_through(self):
        obj = _Obj(width=1000, height=700, cabinet_thickness=19)
        panels = connectors.panel_geometry(obj)
        self.assertEqual(panels["side_left"], (0.0, 0.0, 19.0, 700.0))
        self.assertEqual(panels["side_right"], (1000.0 - 19.0, 0.0, 1000.0, 700.0))
        # bottom/top sit BETWEEN the sides, not over the full width
        self.assertEqual(panels["bottom"], (19.0, 0.0, 1000.0 - 19.0, 19.0))
        self.assertEqual(panels["top"], (19.0, 700.0 - 19.0, 1000.0 - 19.0, 700.0))

    def test_own_side_thickness(self):
        """Problem 2026-08-27: sides with their own thickness, not the cabinet thickness."""
        obj = _Obj(width=600, height=720, cabinet_thickness=19)
        obj.LeftSideThickness, obj.RightSideThickness = 25.0, 16.0
        panels = connectors.panel_geometry(obj)
        self.assertEqual(panels["side_left"][2], 25.0)
        self.assertEqual(panels["side_right"][0], 584.0)
        self.assertEqual(panels["bottom"][:3:2], (25.0, 584.0))

    def test_continuous_top_left_lid_works_through_side_shorter(self):
        obj = _Obj(width=1000, height=700, cabinet_thickness=19, ob_thickness=19,
                    corner_ob_l="top_through")
        panels = connectors.panel_geometry(obj)
        # the left side is shortened at the top by the top thickness (the top sits "over it")
        self.assertEqual(panels["side_left"], (0.0, 0.0, 19.0, 700.0 - 19.0))
        # the top now starts at X=0 (full width on the left) instead of at X=19
        self.assertEqual(panels["top"][0], 0.0)
        # the OTHER corner (top right) stays unchanged with the default
        self.assertEqual(panels["side_right"], (1000.0 - 19.0, 0.0, 1000.0, 700.0))
        self.assertEqual(panels["top"][2], 1000.0 - 19.0)

    def test_all_four_corners_continuous_sides_complete_between_bottom_lid(self):
        obj = _Obj(width=1000, height=700, cabinet_thickness=19, ob_thickness=19, ub_thickness=19,
                    corner_ob_l="top_through", corner_ob_r="top_through",
                    corner_ub_l="bottom_through", corner_ub_r="bottom_through")
        panels = connectors.panel_geometry(obj)
        self.assertEqual(panels["side_left"], (0.0, 19.0, 19.0, 700.0 - 19.0))
        self.assertEqual(panels["side_right"], (1000.0 - 19.0, 19.0, 1000.0, 700.0 - 19.0))
        self.assertEqual(panels["bottom"], (0.0, 0.0, 1000.0, 19.0))
        self.assertEqual(panels["top"], (0.0, 700.0 - 19.0, 1000.0, 700.0))

    @staticmethod
    def _overlap(r1, r2):
        x0a, z0a, x1a, z1a = r1
        x0b, z0b, x1b, z1b = r2
        return x0a < x1b and x0b < x1a and z0a < z1b and z0b < z1a

    def test_no_overlap_between_side_and_bottom_lid_in_each_combination(self):
        # For each of the 16 side through/bottom through combinations the
        # left/right side and bottom/top must NOT overlap anywhere; that was the
        # actual bug (before, both were ALWAYS drawn full and overlapped at every
        # corner, regardless of the real construction).
        values = ["side_through", "top_through"]
        values_u = ["side_through", "bottom_through"]
        pairs = [("side_left", "bottom"), ("side_left", "top"),
                 ("side_right", "bottom"), ("side_right", "top")]
        for ol in values:
            for orr in values:
                for ul in values_u:
                    for ur in values_u:
                        obj = _Obj(width=1000, height=700, cabinet_thickness=19,
                                    corner_ob_l=ol, corner_ob_r=orr, corner_ub_l=ul, corner_ub_r=ur)
                        p = connectors.panel_geometry(obj)
                        for a, b in pairs:
                            self.assertFalse(
                                self._overlap(p[a], p[b]),
                                f"{a} und {b} ueberlappen bei ol={ol} orr={orr} ul={ul} ur={ur}: "
                                f"{p[a]} vs {p[b]}")



class TestCatalogN1(unittest.TestCase):
    """Round N, N1: sizes per type, default per board thickness, fixed height."""

    def _resolve(self, typ, thickness, **fields):
        joint = {"joint_id": "corner_top_left", "category": "cabinet"}
        obj = _Obj(overrides={"corner_top_left": dict(type=typ, **fields)}, cabinet_thickness=thickness)
        return connectors.resolve(obj, joint)

    def test_lamello_size_to_thickness(self):
        self.assertEqual(self._resolve("biscuit", 10)["size"], "0")
        self.assertEqual(self._resolve("biscuit", 12)["size"], "10")
        self.assertEqual(self._resolve("biscuit", 16)["size"], "20")
        self.assertIsNone(self._resolve("biscuit", 16)["warning"])

    def test_lamello_warning_under_3_mm_rest(self):
        w = self._resolve("biscuit", 15, size="20")["warning"]
        self.assertIn("2.7 mm left", w)

    def test_domino_standard_6x40_at_19(self):
        self.assertEqual(self._resolve("domino", 19)["size"], "6x40")

    def test_dowel_standard_8x40(self):
        r = self._resolve("dowel", 19)
        self.assertEqual(r["size"], "8x40")
        self.assertEqual(connectors.designation(r), "Dowel 8x40")

    def test_minifix_height_fixed_to_table(self):
        r = self._resolve("minifix", 19, height_mode="centred", height_value_mm=3)
        self.assertEqual((r["height_mode"], r["height_value_mm"]), ("distance_from_bottom", 9.5))
        self.assertFalse(r["height_free"])
        self.assertEqual(self._resolve("minifix", 22)["height_value_mm"], 11.0)

    def test_lamello_height_free(self):
        r = self._resolve("biscuit", 19, height_mode="distance_from_bottom", height_value_mm=6)
        self.assertTrue(r["height_free"])
        self.assertEqual((r["height_mode"], r["height_value_mm"]), ("distance_from_bottom", 6))

    def test_foreign_size_falls_on_standard(self):
        self.assertEqual(self._resolve("domino", 19, size="P-14")["size"], "6x40")

    def test_centrofix_away(self):
        self.assertNotIn("CentroFix", connectors.CONNECTOR_TYPES)


if __name__ == "__main__":
    unittest.main()


class TestValuesPerSize(unittest.TestCase):
    """User 2026-11-11: Domino 10x40 distance front 55, then 8x40 -> the
    values of 8x40, not the 55 of 10x40."""

    def setUp(self):
        import copy
        import settings as ES
        self.ES = ES
        self._old = ES._cache
        data = copy.deepcopy(ES.load())
        data.setdefault("connectors", {})["types"] = {
            "domino": {"size": "10x50",
                       "sizes": {"10x40_gibt_es_nicht": {"guide_mm": 9.0},
                                    "10x50": {"distance_front_mm": 55.0, "guide_mm": 300.0},
                                    "8x40": {"distance_front_mm": 70.0}}},
            "biscuit": {"size": "",
                                  "sizes": {"20": {"guide_mm": 120.0}}},
            "shelf_support_row": {"distance_front_mm": 40.0},
        }
        ES._cache = data

    def tearDown(self):
        self.ES._cache = self._old

    def _r(self, typ, thickness=19.0, **o):
        return connectors.resolve_from_override(dict(type=typ, **o), "cabinet", thickness)

    def test_standard_size_from_settings(self):
        r = self._r("domino")
        self.assertEqual((r["size"], r["distance_front_mm"], r["guide_mm"]), ("10x50", 55.0, 300.0))

    def test_other_size_has_own_values(self):
        r = self._r("domino", size="8x40")
        self.assertEqual((r["distance_front_mm"], r["guide_mm"]), (70.0, 225.0))

    def test_size_without_own_values_takes_catalog(self):
        r = self._r("domino", size="6x40")
        self.assertEqual((r["distance_front_mm"], r["guide_mm"]), (50.0, 225.0))

    def test_own_value_the_corner_stays_top(self):
        r = self._r("domino", size="8x40", distance_front_mm=33.0)
        self.assertEqual(r["distance_front_mm"], 33.0)

    def test_to_thickness_with_values_per_size(self):
        self.assertEqual(self._r("biscuit", 19.0)["guide_mm"], 120.0)
        r = self._r("biscuit", 13.0)
        self.assertEqual((r["size"], r["guide_mm"]), ("10", 150.0))

    def test_typ_without_sizes(self):
        self.assertEqual(self._r("shelf_support_row")["distance_front_mm"], 40.0)


class TestCabinetStandard(unittest.TestCase):
    """W6/D353: cabinet default between the settings and the joint."""

    def test_standard_under_own_values(self):
        all_ = {connectors.STANDARD: {"cabinet": {"count": 3, "distance_front_mm": 60.0}},
                "corner_top_left": {"distance_front_mm": 33.0}}
        self.assertEqual(connectors.with_standard(all_, "corner_top_left", "cabinet"),
                         {"count": 3, "distance_front_mm": 33.0})
        self.assertEqual(connectors.with_standard(all_, "corner_bottom_right", "cabinet")["count"], 3)
        self.assertEqual(connectors.with_standard(all_, "FB_1", "shelf"), {})

    def test_other_typ_without_standard(self):
        all_ = {connectors.STANDARD: {"cabinet": {"count": 3}},
                "corner_top_left": {"type": "domino"}}
        self.assertEqual(connectors.with_standard(all_, "corner_top_left", "cabinet"), {"type": "domino"})
