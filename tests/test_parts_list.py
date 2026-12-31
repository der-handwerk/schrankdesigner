"""parts_list.py on real build lists (tests/data/parts_list_sample.json,
made with _checks/parts_list_probe.py: cabinet 600 x 720 x 560 with
doors + divider board + adjustable shelf, with 3 drawers, empty)."""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import parts_list as TL

_DATA = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                     "data", "parts_list_sample.json"), encoding="utf-8"))
_STANDARD = {"cabinet": "none", "back_panel": "vertical", "fronts": "vertical"}


def _to_id(list_):
    return {t["part_id"]: t for t in list_}


class TestDims(unittest.TestCase):
    def setUp(self):
        self.t = _to_id(TL.parts(_DATA["Tueren"], "Tueren", _STANDARD))

    def test_only_boards(self):
        self.assertEqual(sorted(self.t), sorted([
            "front_1", "front_2", "side_left", "side_right",
            "bottom", "top", "back_panel", "fixed_shelf_1",
            "loose_shelf_1_1"]))

    def test_side_done_with_band(self):
        s = self.t["side_left"]
        self.assertEqual((s["l"], s["b"], s["d"]), (720.0, 552.0, 19.0))
        self.assertEqual((s["cut_l"], s["cut_w"]), (720.0, 550.0))
        self.assertEqual(list(s["edges"]), ["front"])
        self.assertEqual(s["edges"]["front"]["axis"], "l")
        self.assertEqual(s["category"], "cabinet")

    def test_door_band_all_round(self):
        t = self.t["front_1"]
        self.assertEqual((t["l"], t["b"]), (325.5, 596.0))
        self.assertEqual((t["cut_l"], t["cut_w"]), (321.5, 592.0))
        self.assertEqual(sorted(t["edges"]), ["back", "bottom", "front", "top"])
        self.assertEqual(t["category"], "fronts")

    def test_inner_and_back_panel(self):
        self.assertEqual((self.t["fixed_shelf_1"]["l"], self.t["fixed_shelf_1"]["b"]),
                         (562.0, 552.0))
        self.assertEqual(self.t["fixed_shelf_1"]["edges"], {})
        eb = self.t["loose_shelf_1_1"]
        self.assertEqual((eb["l"], eb["b"], eb["category"]), (562.0, 532.0, "cabinet"))
        self.assertEqual(self.t["back_panel"]["category"], "back_panels")

    def test_pre_cut_all_edges(self):
        self.assertEqual(TL.pre_cut(self.t["side_left"], 5), (730.0, 560.0))
        self.assertEqual(TL.pre_cut(self.t["side_left"], 0), (720.0, 550.0))


class TestGrain(unittest.TestCase):
    def _m(self, settings):
        return {k: v["grain"] for k, v in _to_id(TL.parts(_DATA["Tueren"], "", settings)).items()}

    def test_standard(self):
        m = self._m(_STANDARD)
        self.assertEqual(m["front_1"], "along")
        self.assertEqual(m["back_panel"], "along")
        self.assertEqual(m["side_left"], "")

    def test_cabinet_along_across(self):
        m = self._m(dict(_STANDARD, cabinet="along"))
        self.assertEqual({m["side_left"], m["bottom"], m["fixed_shelf_1"]}, {"along"})
        m = self._m(dict(_STANDARD, cabinet="across"))
        self.assertEqual(m["top"], "across")

    def test_fronts_horizontal_back_panel_no(self):
        m = self._m({"cabinet": "none", "back_panel": "none", "fronts": "horizontal"})
        self.assertEqual(m["front_2"], "across")
        self.assertEqual(m["back_panel"], "")

    def test_fillers(self):
        self.assertEqual(TL.grain("filler_top", "fillers", _STANDARD), "along")
        self.assertEqual(TL.grain("front_filler", "fillers", _STANDARD), "along")
        # front fillers like the fillers: along their length (user 2026-12-23)
        self.assertEqual(TL.grain("front_filler_top", "fillers", _STANDARD), "along")

    def test_material_rows(self):
        """Rows of the Material page (M5): vertical/horizontal on the
        installed part, fillers along/across their length."""
        st = dict(_STANDARD, front_fillers="horizontal", plinth="vertical", cover_panels="none",
                  fillers="across", drawers="along")
        self.assertEqual(TL.grain("front_filler", "fillers", st), "across")
        self.assertEqual(TL.grain("front_filler_top", "fillers", st), "along")
        self.assertEqual(TL.grain("plinth_panel", "plinth", st), "across")
        self.assertEqual(TL.grain("cover_panel", "cover_panels", st), "")
        self.assertEqual(TL.grain("filler", "fillers", st), "across")
        self.assertEqual(TL.grain("drawer_side", "drawers", st), "along")
        self.assertEqual(TL.grain("drawer_bottom", "drawers", st), "")

    def test_drawer_any(self):
        t = TL.parts(_DATA["Schubkaesten"], "", dict(_STANDARD, cabinet="along"))
        self.assertTrue(all(x["grain"] == "" for x in t if x["category"] == "drawers"))


class TestLengthWidth(unittest.TestCase):
    """Workshop notation (D222 A): length along the grain, otherwise the
    longer side; edges along length (L) / width (B)."""

    def _t(self, settings, part_id):
        return _to_id(TL.parts(_DATA["Tueren"], "", settings))[part_id]

    def test_door_with_grain_high(self):
        t = self._t(_STANDARD, "front_1")          # 325.5 high, 596 wide
        self.assertEqual((t["length"], t["width"]), (325.5, 596.0))
        self.assertEqual((t["cut_length"], t["cut_width"]), (321.5, 592.0))
        self.assertEqual((len(t["edges_lw"]["L"]), len(t["edges_lw"]["B"])), (2, 2))

    def test_door_without_grain_longer_side(self):
        t = self._t({"cabinet": "none", "back_panel": "none", "fronts": "horizontal"},
                    "front_1")
        self.assertEqual((t["length"], t["width"]), (596.0, 325.5))

    def test_side_edge_along_length(self):
        t = self._t(_STANDARD, "side_left")
        self.assertEqual((t["length"], t["width"]), (720.0, 552.0))
        self.assertEqual(t["edges_lw"], {"L": [("", 2.0, "")], "B": []})

    def test_equal_despite_other_edge_name(self):
        """Band at the back instead of the front: the same board, only turned (D224)."""
        raw = [p for p in _DATA["Leer"] if p.get("part_id") == "side_left"
               and p.get("type") == "cabinet"][0]
        rotated = json.loads(json.dumps(raw))
        rotated["edges"]["back"], rotated["edges"]["front"] = (
            dict(raw["edges"]["front"]), dict(raw["edges"]["back"]))
        z = TL.merge(TL.parts([raw, rotated], "K", _STANDARD))
        self.assertEqual([r["count"] for r in z], [2])

    def test_side_and_bottom_not_together(self):
        raw = [p for p in _DATA["Leer"] if p.get("part_id") == "side_left"
               and p.get("type") == "cabinet"][0]
        bottom = dict(json.loads(json.dumps(raw)), label="Boden", part_id="bottom")
        z = TL.merge(TL.parts([raw, bottom], "K", _STANDARD))
        self.assertEqual(len(z), 2)


class TestMerge(unittest.TestCase):
    def test_drawers(self):
        z = TL.merge(TL.parts(_DATA["Schubkaesten"], "SK", _STANDARD))
        n = {r["designation"]: r["count"] for r in z}
        self.assertEqual(n["Schubkasten Front"], 3)
        self.assertEqual(n["Schubkasten Seite"], 6)
        self.assertEqual(n["Schubkasten Boden"], 3)
        side = next(r for r in z if r["normalized"] == "side")
        self.assertEqual(side["count"], 2)
        self.assertEqual(sorted(side["positions"]), [("SK", "side_left"), ("SK", "side_right")])

    def test_over_cabinets(self):
        all_ = (TL.parts(_DATA["Leer"], "A", _STANDARD) + TL.parts(_DATA["Leer"], "B", _STANDARD))
        z = TL.merge(all_)
        self.assertEqual(sum(r["count"] for r in z), 10)
        self.assertEqual(next(r for r in z if r["normalized"] == "side")["count"], 4)

    def test_pieces_per_cabinet(self):
        a = TL.parts(_DATA["Leer"], "A", _STANDARD)
        b = TL.parts(_DATA["Leer"], "A", _STANDARD)       # same label, other object
        for t in a:
            t["cabinet_id"] = 7
        for t in b:
            t["cabinet_id"] = 9
        side = next(r for r in TL.merge(a + b) if r["normalized"] == "side")
        self.assertEqual(len(side["pieces"]), side["count"])
        self.assertEqual(len(set(side["pieces"])), 4)
        self.assertIn("7/side_left/0", side["pieces"])
        self.assertIn("9/side_left/0", side["pieces"])
        # without a cabinet ID (planner, tests) nothing can be recorded
        self.assertEqual(set(next(r for r in TL.merge(TL.parts(_DATA["Leer"], "A", _STANDARD))
                                  if r["normalized"] == "side")["pieces"]), {None})


class TestHardware(unittest.TestCase):
    def test_doors(self):
        b = {x["designation"]: x["count"] for x in TL.hardware(_DATA["Tueren"], "T")}
        self.assertEqual(b["Topfband Ø35"], 4)
        # 6 corners with 4 screws + dowel each (count on the connector entry)
        self.assertEqual(sum(n for l, n in b.items() if l.startswith("Verbinder: Schraube")), 24)

    def test_actro_pair(self):
        b = TL.hardware(_DATA["Schubkaesten"], "S")
        actro = [x for x in b if x["designation"].startswith("Hettich Actro")]
        self.assertEqual([(x["count"], x["unit_name"]) for x in actro], [(3, "Paar")])


if __name__ == "__main__":
    unittest.main()


class TestDoneOutline(unittest.TestCase):
    """Side under the slope with a band at the front: the band runs higher
    with the slope (user 2026-11-15, finished L)."""

    def test_band_front_at_sloped_top_edge(self):
        core = [(0.0, 0.0), (1300.0, 0.0), (1200.0, 560.0), (0.0, 560.0)]
        edges = {"front": {"thickness": 2.0, "axis": "l", "kind": "ABS", "decor": ""}}
        fl, fb = TL._done_outline(core, [], edges, 1300.0, 560.0)
        self.assertAlmostEqual(fl, 1300.0 + 100.0 * 2.0 / 560.0, places=3)
        self.assertAlmostEqual(fb, 562.0, places=3)

    def test_without_band_nothing(self):
        core = [(0.0, 0.0), (1300.0, 0.0), (1200.0, 560.0), (0.0, 560.0)]
        self.assertIsNone(TL._done_outline(core, [], {}, 1300.0, 560.0))


class TestScribe(unittest.TestCase):
    """Scribe per part and edge (scribe.py, user 2026-11-26): only the cut
    size gets bigger, per edge to the length or width."""

    def _pl(self, **edges):
        import scribe as AT
        p = {"label": "Passleiste Rechts", "type": "filler", "part_id": "filler_right",
             "l": 720, "b": 50, "d": 19,
             "bounds": {"o": [600, 0, 0], "x": [1, 0, 0], "y": [0, 1, 0], "z": [0, 0, 1],
                        "size": [50, 19, 720]}}
        AT.stamp([p], {"filler_right": edges})
        return p

    def test_worktop_split_only_outer(self):
        """D445: split worktop, left only on the left piece, right only on the
        right one, back on both."""
        import scribe as AT
        def piece(x, width):
            return {"label": "Abdeckplatte", "type": "cabinet", "part_id": "worktop",
                    "l": width, "b": 600, "d": 38,
                    "bounds": {"o": [x, 0, 720], "x": [1, 0, 0], "y": [0, 1, 0], "z": [0, 0, 1],
                               "size": [width, 600, 38]}}
        a, b = piece(0, 1200), piece(1200, 800)
        AT.stamp([a, b], {"worktop": {"left": 10, "right": 20, "back": 30}})
        self.assertEqual(a["scribe_edges"], {"left": 10, "back": 30})
        self.assertEqual(b["scribe_edges"], {"right": 20, "back": 30})
        self.assertEqual((a["scribe_l"], a["scribe_w"]), (10.0, 30.0))

    def test_edges_to_length_and_width(self):
        p = self._pl(right=20, top=50, bottom=10)
        self.assertEqual((p["scribe_l"], p["scribe_w"]), (60.0, 20.0))
        pl = TL.part(p, "")
        self.assertEqual((pl["length"], pl["width"]), (720.0, 50.0))
        self.assertEqual((pl["cut_length"], pl["cut_width"]), (780.0, 70.0))
        sl = TL.part({"label": "Seite Links", "type": "cabinet", "l": 720, "b": 560, "d": 19}, "")
        self.assertEqual((sl["cut_length"], sl["cut_width"]), (720.0, 560.0))

    def test_boxes_outer_at_the_edge_with_corner(self):
        import scribe as AT
        p = self._pl(right=20, top=50)
        self.assertEqual(sorted(AT.boxes([p])), sorted([(650, 0, 0, 670, 19, 720), (600, 0, 720, 670, 19, 770)]))

    def test_visible_in_the_list(self):
        import cut_list as ZL
        pl = TL.part(self._pl(right=20, top=50), "")
        z = TL.merge([pl])[0]
        self.assertIn("scribe right 20, top 50 mm", ZL.designation(z))


class TestOtherCategory(unittest.TestCase):
    """R2 point 4 (user 2026-12-15): nothing left under "Other"."""

    def test_rails_are_cabinet(self):
        import part_groups as PG
        for pid in ("rail_top_front", "rail_top_back", "rail_bottom_front", "rail_bottom_back"):
            key = PG.normalized({"type": "cabinet", "part_id": pid})
            self.assertEqual((key, PG.category(key)), ("rail", "cabinet"))
            self.assertEqual(PG.material_path(key), "materials.cabinet")

    def test_inner_drawer_front_stand_in_is_drawers(self):
        import part_groups as PG
        key = PG.normalized({"type": "door", "piece": "inner_drawer_front"})
        self.assertEqual(PG.category(key), "drawers")
        self.assertEqual(PG.material_path(key), "materials.drawers")

    def test_board_by_its_kind_with_own_name(self):
        import part_groups as PG
        cats = {"cabinet": "cabinet", "front": "fronts", "filler": "fillers",
                "back_panel": "back_panels", "plinth": "plinth", "cover_panel": "cover_panels"}
        for kind, cat in cats.items():
            p = {"type": "board", "part_id": "board", "board_kind": kind, "l": 600, "b": 400, "d": 19}
            self.assertEqual(PG.category(PG.normalized(p)), cat)
        a = TL.part({"type": "board", "board_kind": "front", "label": "x", "l": 600, "b": 400, "d": 19}, "Cover hall")
        b = TL.part({"type": "board", "board_kind": "front", "label": "x", "l": 600, "b": 400, "d": 19}, "Shelf")
        self.assertEqual(a["designation"], "Cover hall")
        self.assertEqual(len(TL.merge([a, b])), 2)          # each name its own row
        self.assertEqual(len(TL.merge([a, dict(a)])), 1)


class TestBoardPositions(unittest.TestCase):
    def test_board_shows_its_name_alone(self):
        import cut_list
        self.assertEqual(cut_list.positions_text([("Cover hall", "board")]), "Cover hall")


class TestBoardAndOwnGrain(unittest.TestCase):
    """Grain per board (decor/material) and per part (user 2026-12-21, G1-G5)."""

    def _parts(self, change, settings=None):
        raw = json.loads(json.dumps(_DATA["Tueren"]))
        for p in raw:
            change(p)
        return _to_id(TL.parts(raw, "", dict(settings or _STANDARD)))

    def test_without_material_as_before(self):
        t = self._parts(lambda p: None)
        self.assertEqual(t["front_1"]["grain"], "along")
        self.assertEqual(t["side_left"]["grain"], "")

    def test_uni_decor_turns_everything(self):
        # an own decor without Maserung (no letter rule, user 2026-12-24)
        def white(p):
            p["material_kind"], p["decor"] = "chipboard", "W1000 ST9"
        t = self._parts(white, dict(_STANDARD, cabinet="along", sheets={"decors": {"w1000 st9": "none"}}))
        self.assertTrue(all(x["grain"] == "" for x in t.values()))

    def test_wood_decor_keeps_rules(self):
        def oak(p):
            p["material_kind"], p["decor"] = "chipboard", "H1145 ST10"
        t = self._parts(oak, dict(_STANDARD, cabinet="along"))
        self.assertEqual(t["front_1"]["grain"], "along")
        self.assertEqual(t["side_left"]["grain"], "along")

    def test_own_decor_before_rule(self):
        def white(p):
            p["material_kind"], p["decor"] = "chipboard", "W1000 ST9"
        t = self._parts(white, dict(_STANDARD, sheets={"decors": {"w1000 st9": "along"}}))
        self.assertEqual(t["front_1"]["grain"], "along")

    def test_own_grain_on_part(self):
        def own(p):
            if p.get("part_id") == "side_left":
                p["grain_own"] = "across"
            if p.get("front_id") == "front_1" or p.get("part_id") == "front_1":
                p["grain_own"] = "any"
        t = self._parts(own)
        self.assertEqual(t["side_left"]["grain"], "across")
        self.assertEqual(t["side_right"]["grain"], "")
        self.assertEqual(t["front_1"]["grain"], "")
        self.assertEqual(t["front_2"]["grain"], "along")

    def test_own_grain_ignored_without_board_grain(self):
        def own(p):
            p["material_kind"], p["decor"] = "mdf", ""
            p["grain_own"] = "along"
        t = self._parts(own)
        self.assertTrue(all(x["grain"] == "" for x in t.values()))

    def test_no_kind_is_the_carrier(self):
        # a raw part without its own kind is the carrier (user 2026-12-25)
        p = {"type": "board", "part_id": "back_panel", "board": "raw", "material_kind": "",
             "l": 700.0, "b": 560.0, "d": 8.0}
        t = TL.part(p, "", dict(_STANDARD, carrier="chipboard"))
        self.assertEqual((t["material_kind"], t["grain"]), ("chipboard", ""))
        self.assertEqual(TL.part(dict(p, material_kind="plywood"), "", dict(_STANDARD, carrier="chipboard"))["material_kind"], "plywood")
        self.assertEqual(TL.part(dict(p, board="solid"), "", dict(_STANDARD, carrier="chipboard"))["material_kind"], "")


class TestSameSize(unittest.TestCase):
    """Parts up to 0.1 mm apart are one row, with the larger size (user 2026-12-22)."""

    def _front(self, l):
        return {"type": "front", "label": "Tür", "part_id": "front_1", "l": l, "b": 476.0, "d": 19.0}

    def test_within_a_tenth(self):
        z = TL.merge(TL.parts([self._front(493.2), self._front(493.3)], "K", _STANDARD))
        self.assertEqual(len(z), 1)
        self.assertEqual(z[0]["count"], 2)
        self.assertEqual(max(z[0]["length"], z[0]["width"]), 493.3)

    def test_more_than_a_tenth(self):
        z = TL.merge(TL.parts([self._front(493.2), self._front(493.4)], "K", _STANDARD))
        self.assertEqual(len(z), 2)
