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
        self.assertEqual(part_material.kinds(_standard), ["mdf", "chipboard", "plywood", "blockboard", "solid_wood"])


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
