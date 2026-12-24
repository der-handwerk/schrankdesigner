"""
Tests for part_groups.material_path and part_material (kind + decor per
part: part -> cabinet -> default, stamping into the build list).
Pure standard library, no FreeCAD. Run from the root folder:
    python3 -m unittest discover -s tests
"""

import json
import unittest

import part_groups
import part_material



def _standard(path):
    """Value from default_settings.json (not ES.get: without FreeCAD the
    local settings.json in the addon folder would be the user's own file)."""
    import settings as ES
    k = ES.standard()
    for t in path.split("."):
        k = k.get(t) if isinstance(k, dict) else None
    return k

class TestMaterialPath(unittest.TestCase):
    """Group key (part_groups.normalized) -> default material path."""

    def _path(self, **p):
        return part_groups.material_path(part_groups.normalized(p))

    def test_cabinet_parts(self):
        self.assertEqual(self._path(type="cabinet", part_id="side_left"), "materials.cabinet")
        self.assertEqual(self._path(type="cabinet", part_id="bottom"), "materials.cabinet")
        self.assertEqual(self._path(type="cabinet", part_id="top_slope"), "materials.cabinet")
        self.assertEqual(self._path(type="loose_shelf", part_id="loose_shelf_1_2"), "materials.cabinet")
        self.assertEqual(self._path(type="cabinet", part_id="end_panel_left"), "materials.cabinet")

    def test_back_panel_front_filler(self):
        self.assertEqual(self._path(type="back_panel", part_id="back_panel"), "materials.back_panels")
        self.assertEqual(self._path(type="door", piece="door"), "materials.fronts")
        self.assertEqual(self._path(type="door", piece="drawer_front"), "materials.fronts")
        self.assertEqual(self._path(type="filler", part_id="filler_left"), "materials.fillers")
        self.assertEqual(self._path(type="filler", part_id="filler_top_slope"), "materials.fillers")

    def test_drawers_split_frame_vs_bottom(self):
        self.assertEqual(self._path(type="drawer", piece="drawer_side"), "materials.drawers")
        self.assertEqual(self._path(type="drawer", piece="drawer_bottom"), "materials.drawer_bottom")
        self.assertEqual(self._path(type="spacer", part_id="front_1_spacer_1_left"), "materials.drawers")

    def test_categories_without_default(self):
        self.assertIsNone(self._path(type="lipping", part_id="side_left"))
        self.assertIsNone(self._path(type="door", piece="hardware"))
        self.assertIsNone(self._path(type="plinth", part_id="plinth_feet"))
        self.assertIsNone(self._path(type="cabinet", part_id="unknown"))


class TestResolve(unittest.TestCase):
    """Part -> cabinet -> default (D149/D151), kind + decor belong together."""
    DEFAULT = {"materials.cabinet.kind": "chipboard", "materials.cabinet.decor": "U999 ST2",
               "materials.back_panels.kind": "mdf"}

    def _a(self, key, part_id=None, cabinet="", parts=""):
        return part_material.resolve(key, part_id, lambda p: self.DEFAULT.get(p, ""),
                                      cabinet, parts)

    def test_default(self):
        m = self._a("side")
        self.assertEqual((m["kind"], m["decor"], m["level"]), ("chipboard", "U999 ST2", "default"))
        self.assertEqual(part_material.text(m), "Chipboard U999 ST2")

    def test_cabinet_before_default(self):
        m = self._a("bottom_top", cabinet=json.dumps({"cabinet": {"kind": "MDF", "decor": ""}}))
        self.assertEqual((m["kind"], m["decor"], m["level"]), ("MDF", "", "cabinet"))

    def test_part_before_cabinet(self):
        m = self._a("side", "side_left",
                    cabinet=json.dumps({"cabinet": {"kind": "mdf"}}),
                    parts=json.dumps({"side_left": {"kind": "plywood", "decor": "Eiche"}}))
        self.assertEqual((m["kind"], m["decor"], m["level"]), ("plywood", "Eiche", "part"))

    def test_empty_level_falls_through(self):
        m = self._a("side", "side_left", parts=json.dumps({"side_left": {"kind": ""}}))
        self.assertEqual(m["level"], "default")

    def test_without_category_empty(self):
        self.assertEqual(self._a("hardware")["level"], "")

    def test_old_text_values_act_not(self):
        # D181: old free texts ("FPY") under the cabinet materials have no effect
        m = part_material.resolve("side", None,
                                   lambda p: {"materials.cabinet": "FPY"}.get(p, ""))
        self.assertEqual(m["level"], "")

    def test_kinds_editable(self):
        self.assertEqual(part_material.kinds(lambda p: ["MDF", "Multiplex", " "]), ["MDF", "Multiplex"])
        self.assertEqual(part_material.kinds(lambda p: ""), [])
        self.assertEqual(part_material.kinds(_standard), ["chipboard", "mdf", "hdf", "plywood", "blockboard", "osb"])


class TestDecors(unittest.TestCase):
    def test_suggestions_from_used(self):
        listen = [json.dumps([{"label": "Seite Links", "decor": "U999 ST2"},
                              {"label": "Boden", "decor": "u999 st2"},
                              {"label": "Tür", "decor": "W1000"}]), "broken"]
        self.assertEqual(part_material.decors(listen, ["Eiche", "", None]),
                         ["Eiche", "U999 ST2", "W1000"])


class TestStamp(unittest.TestCase):
    def test_stamps_kind_decor_text(self):
        parts = [{"label": "Seite Links", "type": "cabinet", "part_id": "side_left"},
                 {"label": "Topfband 110°", "type": "door", "piece": "hardware"}]
        part_material.stamp(parts, lambda p: {"materials.cabinet.kind": "mdf"}.get(p, ""),
                              parts_json=json.dumps({"side_left": {"decor": "W1000"}}))
        self.assertEqual((parts[0]["material_kind"], parts[0]["decor"], parts[0]["material"]),
                         ("", "W1000", "W1000"))
        self.assertNotIn("material", parts[1])


class TestOwn(unittest.TestCase):
    def test_own_before_all(self):
        # front in the compartment / shelf / divider: material on the part itself
        parts = [{"label": "Tür", "type": "door", "piece": "door",
                  "material_own": {"kind": "MDF", "decor": "lackiert"}},
                 {"label": "Zwischenboden", "type": "cabinet", "part_id": "fixed_shelf_1",
                  "material_own": None}]
        part_material.stamp(parts, lambda p: {"materials.cabinet.kind": "chipboard",
                                                "materials.fronts.kind": "plywood"}.get(p, ""),
                              cabinet_json=json.dumps({"fronts": {"kind": "blockboard"}}))
        self.assertEqual(parts[0]["material"], "MDF lackiert")
        self.assertEqual(parts[1]["material"], "Chipboard")
        self.assertNotIn("material_own", parts[0])


class TestEndPanel(unittest.TestCase):
    """A worktop side panel (end panel) has the worktop's material (2026-12-02)."""

    def test_end_panel_has_category(self):
        self.assertEqual(part_groups.material_path(
            part_groups.normalized({"type": "cabinet", "part_id": "end_panel_left"})), "materials.cabinet")

    def test_end_panel_like_board(self):
        parts = json.dumps({"worktop": {"kind": "solid_wood", "decor": "Eiche"}})
        m = part_material.resolve("end_panel", "end_panel_left", lambda p: "", "", parts)
        self.assertEqual((m["kind"], m["decor"], m["level"]), ("solid_wood", "Eiche", "part"))

    def test_own_end_panel_works_before(self):
        parts = json.dumps({"worktop": {"kind": "solid_wood"}, "end_panel_left": {"kind": "mdf"}})
        m = part_material.resolve("end_panel", "end_panel_left", lambda p: "", "", parts)
        self.assertEqual(m["kind"], "mdf")


if __name__ == "__main__":
    unittest.main()


class TestGrain(unittest.TestCase):
    """Board grain and own grain per part (user 2026-12-21, G1-G4)."""

    def test_unknown_decor_has_grain(self):
        # no maker letter rule (user 2026-12-24): an unknown decor has
        # Maserung, an own decor its own
        import part_material as PM
        for d in ("H1145 ST10", "U999 ST2", "W1000", "Eiche natur"):
            self.assertEqual(PM.sheet_grain("chipboard", d), "along")
        self.assertEqual(PM.sheet_grain("chipboard", "U999 ST2", {"decors": {"u999 st2": "none"}}), "none")

    def test_kind_without_decor(self):
        import part_material as PM
        self.assertEqual(PM.sheet_grain("mdf", ""), "none")
        self.assertEqual(PM.sheet_grain("plywood", ""), "along")
        self.assertEqual(PM.sheet_grain("", ""), "along")
        self.assertEqual(PM.sheet_grain("own kind", ""), "along")

    def test_sheet_list_and_own_decor(self):
        import part_material as PM
        data = {"cutting.boards": {"": [2800, 2070], "plywood": [2500, 1250, "across"],
                                   "chipboard": [2800, 2070, "along"]},
                "materials.own_decors": [{"name": "Eiche natur", "grain": "across"},
                                         {"name": "eiche NATUR", "grain": "none"},
                                         {"name": "Beton", "grain": "nonsense"}]}
        sh = PM.sheets(lambda p: data.get(p))
        self.assertEqual(PM.sheet_grain("plywood", "", sh), "across")
        # the kind never switches Maserung off by itself: the sheet list says
        self.assertEqual(PM.sheet_grain("chipboard", "", sh), "along")
        self.assertEqual(PM.sheet_grain("chipboard", "Eiche Natur", sh), "across")
        self.assertEqual(PM.sheet_grain("chipboard", "Beton", sh), "none")
        self.assertIs(PM.board_grain("mdf", "", sh), False)
        self.assertEqual([d["name"] for d in PM.own_decors(lambda p: data.get(p))], ["Eiche natur", "Beton"])

    def test_own_grain_kept_in_text(self):
        import part_material as PM
        t = PM.parts_as_text({"side_left": {"kind": "", "decor": "", "grain": "across"},
                              "top": {"kind": "mdf", "decor": "", "grain": "nonsense"}})
        d = PM.from_text(t)
        self.assertEqual(d["side_left"], {"kind": "", "decor": "", "grain": "across"})
        self.assertEqual(d["top"], {"kind": "mdf", "decor": ""})

    def test_own_grain_stamped(self):
        import part_material as PM
        parts = [{"part_id": "side_left", "type": "cabinet", "label": "Seite"},
                 {"part_id": "top_slope", "type": "cabinet", "label": "Deckel"},
                 {"part_id": "loose_shelf_1_1", "type": "loose_shelf", "label": "Boden",
                  "material_own": {"kind": "", "decor": "", "grain": "any"}}]
        pj = '{"side_left": {"kind": "", "decor": "", "grain": "across"}, "top": {"kind": "", "decor": "", "grain": "along"}}'
        PM.stamp(parts, lambda p: "", "", pj)
        self.assertEqual([p.get("grain_own") for p in parts], ["across", "along", "any"])
        # an own grain alone is no own material
        self.assertEqual(parts[0]["material"], "")


class TestEdgesLikeBoard(unittest.TestCase):
    """An edge without its own decor has the board's (user 2026-12-22)."""

    def test_edges_and_strips(self):
        import part_material as PM
        parts = [
            {"type": "side", "part_id": "side_left", "decor": "H1145 ST10",
             "edges": {"front": {"active": True, "thickness": 2, "kind": "abs", "decor": ""},
                       "top": {"active": True, "thickness": 1, "kind": "abs", "decor": "U999 ST2"}}},
            {"type": "lipping", "part_id": "side_left", "edge": "front", "material_kind": "abs", "decor": ""},
            {"type": "door_lipping", "front_id": "f1", "edge": "front", "material_kind": "", "decor": "W1000"},
            {"type": "door", "front_id": "f1", "decor": "U702", "edges": {}},
        ]
        for p in parts[:1] + parts[3:]:
            PM.edges_like_board(p)
        PM.strips_like_board(parts)
        e = parts[0]["edges"]
        self.assertEqual(e["front"]["decor"], "H1145 ST10")
        # no own material: from the board (user 2026-12-24)
        self.assertEqual(e["front"]["kind"], "abs")
        self.assertIn("H1145 ST10", e["front"]["material"])
        self.assertEqual(e["top"]["decor"], "U999 ST2")                 # own decor wins
        self.assertEqual(parts[1]["decor"], "H1145 ST10")
        self.assertEqual(parts[2]["decor"], "W1000")                    # own decor wins

    def test_front_edge_like_the_fronts(self):
        # user 2026-12-23: only the cabinet front edge takes the fronts' decor
        import part_material as PM
        def parts():
            return [
                {"type": "cabinet", "part_id": "side_left",
                 "edges": {"front": {"active": True, "thickness": 2, "kind": "abs", "decor": ""},
                           "top": {"active": True, "thickness": 1, "kind": "abs", "decor": ""}}},
                {"type": "lipping", "part_id": "side_left", "edge": "front", "material_kind": "abs", "decor": ""},
                {"type": "lipping", "part_id": "side_left", "edge": "top", "material_kind": "abs", "decor": ""}]
        st = {"materials.cabinet.decor": "W1000", "materials.fronts.decor": "H1145 ST10",
              "materials.cabinet.edge_front": "fronts"}
        ps = PM.stamp(parts(), st.get)
        self.assertEqual([ps[0]["edges"]["front"]["decor"], ps[0]["edges"]["top"]["decor"]], ["H1145 ST10", "W1000"])
        self.assertEqual([ps[1]["decor"], ps[2]["decor"]], ["H1145 ST10", "W1000"])
        # the cabinet says "like the cabinet": the setting doesn't count
        ps = PM.stamp(parts(), st.get, cabinet_json=json.dumps({"cabinet": {"kind": "", "decor": "", "edges": {"front": {"decor": "board"}}}}))
        self.assertEqual(ps[0]["edges"]["front"]["decor"], "W1000")
        # a decor from the list: that decor
        ps = PM.stamp(parts(), st.get, cabinet_json=json.dumps({"cabinet": {"kind": "", "decor": "", "edges": {"front": {"decor": "H3303 ST10"}}}}))
        self.assertEqual([ps[0]["edges"]["front"]["decor"], ps[1]["decor"]], ["H3303 ST10", "H3303 ST10"])
        self.assertEqual(json.loads(PM.cabinet_as_text({"cabinet": {"edges": {"front": {"decor": "fronts"}}}})),
                         {"cabinet": {"kind": "", "decor": "", "edges": {"front": {"decor": "fronts"}}}})
        # E2/E5/E7: a veneer edge "like the fronts" on decor fronts: no decor, marked
        ps = PM.stamp(parts(), st.get, cabinet_json=json.dumps(
            {"cabinet": {"kind": "", "decor": "", "edges": {"front": {"kind": "veneer"}}}}))
        ps[0]["edges"]["front"].update(kind="veneer", decor="")
        PM.edges_like_board(ps[0], PM.front_edge_like(st.get))
        self.assertEqual(ps[0]["edges"]["front"]["decor"], "")
        self.assertTrue(ps[0]["edges"]["front"]["decor_missing"])

    def test_decors_without_woods(self):
        # a wood of a veneer / solid wood part or a wood edge is no decor (user 2026-12-25)
        listen = [json.dumps([{"decor": "Eiche", "board": "veneer"}, {"decor": "Nussbaum", "board": "solid"},
                              {"decor": "Ahorn", "material_kind": "veneer"}, {"decor": "U999", "board": "decor"}])]
        self.assertEqual(part_material.decors(listen), ["U999"])

    def test_plattenart(self):
        # user 2026-12-24: the Plattenart decides the fields, the level counts as a whole
        import part_material as PM
        self.assertEqual(PM.normalize_board({"board": "raw", "kind": "mdf", "decor": "U999 ST2"}),
                         {"board": "raw", "kind": "mdf", "decor": ""})
        self.assertEqual(PM.normalize_board({"board": "solid", "kind": "chipboard", "decor": "Eiche"})["kind"],
                         "solid_wood")
        self.assertEqual(PM.normalize_board({"board": "veneer", "kind": "mdf", "decor": "Eiche"})["layer"]["type"],
                         "veneer")
        self.assertNotIn("layer", PM.normalize_board({"board": "decor", "decor": "U999 ST2",
                                                      "layer": {"type": "hpl"}}))
        st = {"materials.cabinet.decor": "W1000", "materials.cabinet.kind": "chipboard",
              "materials.cabinet.layer": {"type": "hpl"}}.get
        # the cabinet's own raw MDF: no HPL of the settings mixed in
        m = PM.resolve("side", None, st, json.dumps({"cabinet": {"board": "raw", "kind": "mdf", "decor": ""}}))
        self.assertEqual((m["board"], m["kind"], m.get("layer")), ("raw", "mdf", None))
        # E2/E3: a decor edge is like a decor board, a wood edge like a veneer board
        self.assertTrue(PM.edge_like_ok("abs", "hpl") and PM.edge_like_ok("veneer", "veneer"))
        self.assertFalse(PM.edge_like_ok("paper", "veneer") or PM.edge_like_ok("abs", "raw")
                         or PM.edge_like_ok("veneer", "decor"))

    def test_block_rules(self):
        # the lines per Plattenart and the edge choices E2-E5 (user 2026-12-24)
        import material_page as MP
        self.assertEqual(MP.board_rows("raw", True), {"third": None, "carrier": "board", "layer": False})
        self.assertEqual(MP.board_rows("veneer", True), {"third": "wood", "carrier": "carrier", "layer": True})
        # layers switch off: a finished bought board, no Belag line
        self.assertEqual(MP.board_rows("hpl", False), {"third": "hpl_decor", "carrier": "carrier", "layer": False})
        self.assertEqual(MP.board_rows("solid")["carrier"], None)
        kinds = ["chipboard", "mdf", "hdf", "plywood", "blockboard", "osb", "Leimholz"]
        self.assertEqual(MP.carriers("raw", kinds), ["chipboard", "mdf", "hdf", "plywood", "blockboard", "osb",
                                                     "Leimholz"])
        self.assertNotIn("osb", MP.carriers("decor", kinds))
        self.assertEqual(MP.edge_choices("abs", "decor", "decor", True), [("", "like_board"), ("fronts", "like_fronts")])
        self.assertEqual(MP.edge_choices("paper", "veneer"), [])
        self.assertEqual(MP.edge_choices("veneer", "decor", "veneer", True), [("fronts", "like_fronts")])

    def test_board_without_decor_leaves_edge_empty(self):
        import part_material as PM
        p = {"type": "side", "decor": "", "edges": {"front": {"active": True, "thickness": 2, "decor": ""}}}
        PM.edges_like_board(p)
        self.assertEqual(p["edges"]["front"]["decor"], "")
