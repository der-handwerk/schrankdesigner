"""Pure tests for part_features.part_features (groove/rebate + connector
drill axes, part-local mm). No FreeCAD/Qt."""

import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import part_features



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


class _FakeObj:
    """Minimal stand-in: part_features reads everything via getattr / obj.BuildList."""

    def __init__(self, build_list, **attrs):
        self.BuildList = json.dumps(build_list)
        self.Width = 800.0
        self.Height = 720.0
        self.Depth = 560.0
        self.CabinetThickness = 19.0
        self.TopThickness = 19.0
        self.BottomThickness = 19.0
        self.PlinthKind = "none"
        for k in ("CornerJointTopLeft", "CornerJointTopRight",
                  "CornerJointBottomLeft", "CornerJointBottomRight"):
            setattr(self, k, "side_through")
        self.ConnectorOverrides = "{}"
        for k, v in attrs.items():
            setattr(self, k, v)


class TestGrooveRebate(unittest.TestCase):

    def _obj(self, features):
        return _FakeObj([{
            "label": "Seite Links", "type": "cabinet", "part_id": "side_left",
            "l": 700.0, "b": 560.0, "d": 19.0, "features": features,
        }])

    def test_rebate_back_rect_lies_flush_at_the_edge(self):
        obj = self._obj([{"kind": "rebate", "edge": "back",
                          "depth": 8.0, "width": 8.0, "distance": 0.0}])
        feats = part_features.part_features(obj, "side_left", l=700.0, b=560.0)
        self.assertEqual(len(feats), 1)
        f = feats[0]
        self.assertEqual(f["kind"], "rebate")
        self.assertEqual(f["edge"], "back")
        # back == +b/2 (280); distance 0, width 8 -> rect v ∈ [272, 280]
        u0, v0, w, h = f["rect"]
        self.assertAlmostEqual(u0, -350.0)
        self.assertAlmostEqual(w, 700.0)
        self.assertAlmostEqual(v0, 272.0)
        self.assertAlmostEqual(h, 8.0)
        self.assertIn("8", f["text"])

    def test_groove_back_is_around_distance_indented(self):
        obj = self._obj([{"kind": "groove", "edge": "back",
                          "depth": 12.0, "width": 4.0, "distance": 6.0}])
        f = part_features.part_features(obj, "side_left", l=700.0, b=560.0)[0]
        # far milling wall 6 mm before the edge, width 4 -> rect v ∈ [270, 274]
        _, v0, _, h = f["rect"]
        self.assertAlmostEqual(v0, 270.0)
        self.assertAlmostEqual(h, 4.0)
        self.assertEqual(f["distance"], 6.0)
        self.assertIn("from the edge", f["text"])

    def test_without_width_fallback_rect_degenerate_not(self):
        obj = self._obj([{"kind": "groove", "edge": "back", "depth": 5.0}])
        f = part_features.part_features(obj, "side_left", l=700.0, b=560.0)[0]
        # width missing -> substitute max(depth, 6) = 6
        self.assertAlmostEqual(f["rect"][3], 6.0)

    def test_edge_top_rect_runs_vertical(self):
        obj = self._obj([{"kind": "rebate", "edge": "top",
                          "depth": 8.0, "width": 8.0, "distance": 0.0}])
        f = part_features.part_features(obj, "side_left", l=700.0, b=560.0)[0]
        # top == +l/2 (350); rect u ∈ [342, 350], v runs -280..280
        u0, v0, w, h = f["rect"]
        self.assertAlmostEqual(u0, 342.0)
        self.assertAlmostEqual(w, 8.0)
        self.assertAlmostEqual(v0, -280.0)
        self.assertAlmostEqual(h, 560.0)

    def test_front_id_becomes_also_matched(self):
        obj = _FakeObj([{"label": "Tuer 1", "type": "door", "front_id": "IAFront_1",
                         "l": 700.0, "b": 400.0, "d": 19.0,
                         "features": [{"kind": "groove", "edge": "front", "depth": 4.0,
                                       "width": 4.0, "distance": 0.0}]}])
        feats = part_features.part_features(obj, "IAFront_1", l=700.0, b=400.0)
        self.assertEqual(len(feats), 1)
        # front == -b/2 (-200); distance 0 -> rect v ∈ [-200, -196]
        self.assertAlmostEqual(feats[0]["rect"][1], -200.0)
        self.assertAlmostEqual(feats[0]["rect"][3], 4.0)

    def test_no_feature_empty_list(self):
        obj = self._obj([])
        self.assertEqual(
            part_features.part_features(obj, "side_left", l=700.0, b=560.0), [])


class TestDrawer(unittest.TestCase):
    """Finger joints + bottom groove from the drawer_builder stamps (user
    2026-11-10: single part sheet without finger joints "does not make sence")."""

    def _side(self, label="Schubkasten Seite", l=500.0, b=150.0):
        return {"label": label, "type": "drawer", "part_id": "drawer",
                "l": l, "b": b, "d": 15.0, "features": [
                    {"kind": "finger_joint", "end": -1, "depth": 15.0,
                     "ranges": [[23.0, 63.0], [103.0, 143.0]]},
                    {"kind": "finger_joint", "end": 1, "depth": 15.0,
                     "ranges": [[110.0, 150.0]]},
                    {"kind": "groove", "edge": "front", "depth": 6.0,
                     "width": 8.0, "distance": 15.0, "margin": 0.0}]}

    def test_finger_joints_in_part_local_mm(self):
        part = self._side()
        feats = part_features.part_features(_FakeObj([part]), "drawer",
                                           l=500.0, b=150.0, part=part)
        z = {f["end"]: f for f in feats if f["kind"] == "finger_joint"}
        self.assertEqual(z[-1]["ranges"], [(-52.0, -12.0), (28.0, 68.0)])
        self.assertFalse(z[-1]["top_free"])
        self.assertEqual(z[1]["ranges"], [(35.0, 75.0)])
        self.assertTrue(z[1]["top_free"])
        groove = [f for f in feats if f["kind"] == "groove"][0]
        self.assertEqual(groove["rect"], (-250.0, -60.0, 500.0, 8.0))

    def test_part_separates_same_part_id(self):
        # two boxes in the same cabinet: each side only with its own finger joints
        a, b = self._side(), self._side(l=400.0, b=120.0)
        b["features"] = []
        feats = part_features.part_features(_FakeObj([a, b]), "drawer",
                                           l=400.0, b=120.0, part=b)
        self.assertEqual(feats, [])

    def test_front_gets_no_box_finger_joints(self):
        # box parts carry the front_id of their front
        front = {"label": "Schubkasten Front", "type": "door", "front_id": "F1",
                 "l": 596.0, "b": 200.0, "d": 19.0, "shape": "board"}
        side = dict(self._side(), front_id="F1")
        feats = part_features.part_features(_FakeObj([front, side]), "F1",
                                           l=596.0, b=200.0)
        self.assertEqual([f for f in feats if f["kind"] in ("finger_joint", "groove")], [])

    def test_offset_groove_ends_before_the_ends(self):
        part = {"label": "Schubkasten Vorderstueck", "type": "drawer",
                "part_id": "drawer", "l": 600.0, "b": 150.0, "d": 15.0,
                "features": [{"kind": "groove", "edge": "front", "depth": 6.0,
                              "width": 8.0, "distance": 15.0, "margin": 15.0}]}
        groove = part_features.part_features(_FakeObj([part]), "drawer",
                                         l=600.0, b=150.0, part=part)[0]
        self.assertEqual(groove["rect"], (-285.0, -60.0, 570.0, 8.0))
        self.assertEqual(groove["margin"], 15.0)


class TestConnectorHoles(unittest.TestCase):

    def _obj(self):
        # Fully specified override -> resolve() does not need the settings catalog.
        override = {"corner_bottom_left": {"type": "dowel", "count": 2,
                                 "distance_front_mm": 50.0, "distance_back_mm": 50.0,
                                 "height_mode": "centred", "height_value_mm": 0.0}}
        build_list = [
            {"label": "Seite Links", "type": "cabinet", "part_id": "side_left",
             "l": 720.0, "b": 560.0, "d": 19.0},
            {"label": "Verbinder: Dübel (2x)", "type": "connectors",
             "joint_id": "corner_bottom_left", "joint_label": "Boden – Seite Links",
             "category": "cabinet", "panels": ["bottom", "side_left"],
             "pos": None, "l": 0, "b": 0, "d": 0},
        ]
        return _FakeObj(build_list,
                        ConnectorOverrides=json.dumps(override))

    def test_corner_connector_becomes_component_local_resolved(self):
        obj = self._obj()
        feats = part_features.part_features(obj, "side_left", l=720.0, b=560.0)
        drill = [f for f in feats if f["kind"] == "hole"]
        self.assertEqual(len(drill), 2)          # 2 positions along the depth
        for f in drill:
            self.assertEqual(f["role"], "connectors")
            self.assertGreater(f["d"], 0)
            self.assertIn("Dowel", f["text"])
            self.assertTrue(-360.0 <= f["u"] <= 360.0)
            self.assertTrue(-280.0 <= f["v"] <= 280.0)
        # corner_bottom_left: height bottom thickness/2 = 9.5 from the panel bottom -> u = 9.5 - 720/2
        self.assertAlmostEqual(drill[0]["u"], 9.5 - 360.0, places=1)
        # depths 50 / 510 from the front edge -> v = pos - 560/2
        self.assertAlmostEqual(sorted(f["v"] for f in drill)[0], 50.0 - 280.0, places=1)
        self.assertAlmostEqual(sorted(f["v"] for f in drill)[1], 510.0 - 280.0, places=1)

    def test_both_boards_get_their_machining(self):
        # Round N4a: side (face) AND bottom (edge) of the corner, with real
        # Ø and depth; the top does not belong to this joint
        obj = self._obj()
        side = part_features.part_features(obj, "side_left", l=720.0, b=560.0)
        self.assertTrue(all(f["d"] == 8 and f["depth"] == 12 and f["from"] == "inner"
                            for f in side if f["kind"] == "hole"))
        bottom = part_features.part_features(obj, "bottom", l=762.0, b=560.0)
        edge = [f for f in bottom if f["kind"] == "edge"]
        self.assertEqual(len(edge), 2)
        self.assertTrue(all(f["end"] == -1 and f["depth"] == 30 and f["w"] == 9.5
                            for f in edge))
        lid = part_features.part_features(obj, "top", l=762.0, b=560.0)
        self.assertEqual([f for f in lid if f["kind"] in ("hole", "edge")], [])

    def test_loose_shelf_bearing_becomes_not_as_connector_drawn(self):
        # Coincides with the shelf support hole row -> out of _connector_features.
        override = {"corner_bottom_left": {"type": "dowel", "count": 1,
                                 "distance_front_mm": 50.0, "distance_back_mm": 50.0,
                                 "height_mode": "centred", "height_value_mm": 0.0}}
        sl = [
            {"label": "Seite Links", "type": "cabinet", "part_id": "side_left",
             "l": 720.0, "b": 560.0, "d": 19.0},
            {"type": "connectors", "joint_id": "corner_bottom_left", "category": "cabinet",
             "panels": ["bottom", "side_left"], "pos": None},
            {"type": "connectors", "joint_id": "Einlegeboden 1 (Fach 1)::Seite Links",
             "category": "shelf", "panels": ["Einlegeboden 1 (Fach 1)", "side_left"],
             "pos": [400.0, 300.0]},
        ]
        obj = _FakeObj(sl, ConnectorOverrides=json.dumps(override))
        feats = part_features.part_features(obj, "side_left", l=720.0, b=560.0)
        texts = {f["text"] for f in feats if f["kind"] == "hole"}
        self.assertTrue(any("corner_bottom_left" in t for t in texts))
        self.assertFalse(any("Einlegeboden" in t for t in texts))


class TestShelfSupportHoleRow(unittest.TestCase):
    """Shelf pin row on a side, a pure path (hinge_calc, no FreeCAD).
    Hinge/mounting plate need interior_builder and are checked in the
    headless prototype. shelf_supports.setting is patched, so the tests do
    not depend on the real settings.json."""

    def setUp(self):
        import shelf_supports
        self._bt = shelf_supports
        self._orig = shelf_supports.setting
        self._n = 0
        _std = {"margin_front": 37.0, "margin_back": 37.0}
        shelf_supports.setting = lambda obj, name: (
            self._n if name == "extra_positions" else _std[name])

    def tearDown(self):
        self._bt.setting = self._orig

    def _obj(self, n_shelves, height=720.0):
        sl = [{"label": "Seite Links", "type": "cabinet", "part_id": "side_left",
               "l": height, "b": 558.0, "d": 19.0, "shape": "board",
               "bounds": {"o": [0.0, 0.0, 0.0], "size": [19.0, 558.0, height]}}]
        # n adjustable shelves as shelf connector joints (board middle in pos[1]).
        for i in range(n_shelves):
            z_mid = (i + 1) * height / (n_shelves + 1)
            for side in ("side_left", "side_right"):
                sl.append({"type": "connectors", "category": "shelf",
                           "joint_id": f"Fachboden {i + 1}::{side}",
                           "pos": [200.0, z_mid],
                           "panels": [f"Fachboden {i + 1}", side]})
        return _FakeObj(sl)

    def _row(self, obj, height=720.0):
        feats = part_features.part_features(obj, "side_left", l=height, b=558.0)
        r = [f for f in feats if f["kind"] == "hole_row"]
        return r[0] if r else None

    def test_n0_exact_the_is_heights_without_raster_snap(self):
        self._n = 0
        r = self._row(self._obj(2))
        self.assertIsNotNone(r)
        # 2 shelves at z_mid 240 / 480, bottom edge z_mid - 19/2, hole 2.5
        # below it (the shelf lies on the pin, D420), part-local
        # u = (z - 0) - 360.  NOT snapped to 37+n·32.
        self.assertEqual(sorted(r["u_positions"]), [-132.0, 108.0])
        self.assertEqual(r["v_values"], [-242.0, 242.0])      # 37 mm from b/2=279
        self.assertIn("1 hole set", r["text"])                # hole pattern 0 = 1 hole set

    def test_n2_clusters_around_each_is_height(self):
        self._n = 0
        bases = sorted(self._row(self._obj(2))["u_positions"])
        self._n = 2
        r = self._row(self._obj(2))
        us = sorted(r["u_positions"])
        self.assertTrue(set(bases) <= set(us))               # actual heights included
        self.assertGreater(len(us), len(bases))              # plus neighbours
        self.assertLessEqual(len(us), 2 * 5)                 # at most 2×(1+2·2)
        # every position = an actual height + k·32 (k in -2..2)
        for u in us:
            self.assertTrue(
                any(abs(u - (base + k * 32.0)) < 0.1
                    for base in bases for k in range(-2, 3)),
                f"{u} liegt nicht 32er-versetzt zu einer Ist-Höhe {bases}")
        self.assertIn("±2×32", r["text"])

    def test_full_fills_the_row(self):
        self._n = "full"
        r = self._row(self._obj(1))
        self.assertGreater(len(r["u_positions"]), 8)        # whole height
        # within the usable height (u_min/u_max = ±(hw - 1.5·s))
        for u in r["u_positions"]:
            self.assertTrue(-360.0 + 28.5 - 0.1 <= u <= 360.0 - 28.5 + 0.1)
        self.assertIn("full row", r["text"])

    def test_truth_face_kind_and_cabinet_height(self):
        import shelf_supports
        self._n = 1
        fl = [f for f in shelf_supports.faces(self._obj(1)) if f["part_id"] == "side_left"]
        self.assertEqual(len(fl), 1)
        f = fl[0]
        self.assertEqual((f["face"], f["from"]), ("+x", None))
        # 1 shelf at z_mid 360 -> bottom edge 350.5, hole 348 (D420); plus +-1 grid
        self.assertEqual([(h["z"], h["kind"]) for h in f["heights"]],
                         [(316.0, "extra"), (348.0, "own"), (380.0, "extra")])
        self.assertEqual(f["rows_y"], [37.0, 558.0 - 37.0])
        self.assertEqual(len(f["holes"]), 6)

    def test_full_row_on_the_cabinet_raster(self):
        # D402: the full row lies at first_hole_z + n*32, even if the lowest
        # shelf sits beside it; every shelf has its own hole
        import shelf_supports
        import hinge_calc
        obj = self._obj(0)
        sl = json.loads(obj.BuildList)
        for nr, z_mid, bb in ((1, 150.0, 0), (2, 400.0, "full")):
            sl.append({"type": "connectors", "category": "shelf", "hole_pattern": bb,
                       "joint_id": f"Fachboden {nr}::Seite Links",
                       "pos": [200.0, z_mid], "panels": [f"Fachboden {nr}", "side_left"]})
        obj.BuildList = json.dumps(sl)
        f = [x for x in shelf_supports.faces(obj) if x["part_id"] == "side_left"][0]
        z0 = hinge_calc.first_hole_z(obj)
        own = sorted(h["z"] for h in f["heights"] if h["kind"] == "own")
        self.assertEqual(own, [138.0, 388.0])      # bottom edge - 2.5 (D420)
        for h in f["heights"]:
            if h["kind"] == "extra":
                self.assertAlmostEqual((h["z"] - z0) / 32.0, round((h["z"] - z0) / 32.0))
                self.assertGreaterEqual(min(abs(h["z"] - e) for e in own), shelf_supports.MIN_DISTANCE)

    def test_extra_hole_differs_the_board_in_bottom_thickness(self):
        # R5/R6, D406/D407: a plate screw in the thickness of the shelf above
        # an extra hole -> the extra hole drops out; above it not
        import shelf_supports as B
        pairs = [(0.0, 2, 25.0)]                     # own hole u=0, +-2 grid, 25 mm thick
        without = B._heights(pairs, -500, 500, 0.0)
        self.assertEqual(sorted(without), [-64.0, -32.0, 0.0, 32.0, 64.0])
        # screw 20 mm above the extra hole 32 (within 25 mm thickness) -> 32 gone;
        # screw 20 mm BELOW the extra hole -64 (the shelf goes upwards) -> stays
        with_ = B._heights(pairs, -500, 500, 0.0, boards=[52.0, -84.0])
        self.assertEqual(sorted(with_), [-64.0, -32.0, 0.0, 64.0])
        self.assertEqual(with_[0.0], "own")          # the own hole always stays

    def test_without_adjustable_shelves_no_hole_row(self):
        self._n = 2
        self.assertIsNone(self._row(self._obj(0)))

    def test_hole_row_only_on_sides(self):
        self._n = 2
        feats = part_features.part_features(self._obj(2), "top", l=720.0, b=558.0)
        self.assertEqual([f for f in feats if f["kind"] == "hole_row"], [])

    def test_fixed_fixed_shelves_become_NOT_to_hole_row(self):
        # category "cabinet" -> stays a single connector hole, no hole row.
        self._n = 2
        obj = self._obj(0)
        sl = json.loads(obj.BuildList)
        sl.append({"type": "connectors", "category": "cabinet",
                   "joint_id": "fixed_shelf_1::Seite Links",
                   "pos": [200.0, 360.0], "panels": ["fixed_shelf_1", "side_left"]})
        obj.BuildList = json.dumps(sl)
        self.assertIsNone(self._row(obj))


if __name__ == "__main__":
    unittest.main()


class TestGrooveHits(unittest.TestCase):
    """Connectors that cut a groove of the same board (2026-11-11)."""
    # Top 562 x 558, back panel groove 8 wide, 8 deep, 18 from the back
    GROOVE = {"kind": "groove", "edge": "back", "rect": (-281.0, 279.0 - 26.0, 562.0, 8.0),
           "depth": 8.0, "width": 8.0, "distance": 18.0}

    def _lamello_edge(self, v, w=9.5):
        return {"kind": "edge", "role": "connectors", "end": 1, "w": w, "v": v,
                "width_w": 4.0, "length_v": 65.7, "depth": 12.3, "round": False}

    def test_lamello_back_in_the_groove(self):
        f = self._lamello_edge(279.0 - 40.0)
        self.assertEqual(len(part_features.groove_hits([f, self.GROOVE], 562.0)), 1)

    def test_lamello_further_front_free(self):
        f = self._lamello_edge(279.0 - 80.0)
        self.assertEqual(part_features.groove_hits([f, self.GROOVE], 562.0), [])

    def test_edges_groove_under_the_groove_depth_free(self):
        # the slot lies 10..14 from the inner face, the groove only 0..8
        f = self._lamello_edge(279.0 - 40.0, w=12.0)
        self.assertEqual(part_features.groove_hits([f, self.GROOVE], 562.0), [])

    def test_faces_hole_inner_hits_outer_not(self):
        f = {"kind": "hole", "role": "connectors", "u": 0.0, "v": 279.0 - 22.0,
             "d": 8.0, "depth": 12.0, "from": "inner"}
        self.assertEqual(len(part_features.groove_hits([f, self.GROOVE], 562.0)), 1)
        self.assertEqual(part_features.groove_hits([dict(f, **{"from": "outer"}), self.GROOVE], 562.0), [])

