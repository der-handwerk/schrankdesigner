"""
Tests for edge_band.py: pure standard library, no FreeCAD dependency.
Run from the SchrankDesigner root folder:
    python3 -m unittest discover -s tests
"""

import unittest

import edge_band as kb


SIDE_MAP = {"front": "l", "back": "l", "top": "b", "bottom": "b"}



def _standard(path):
    """Value from default_settings.json (not ES.get: without FreeCAD the
    local settings.json in the addon folder would be the user's own file)."""
    import settings as ES
    k = ES.standard()
    for t in path.split("."):
        k = k.get(t) if isinstance(k, dict) else None
    return k

class TestFrame(unittest.TestCase):
    def test_axis_parallel_identity(self):
        r = kb.axis_parallel_frame(10, 20, 30)
        self.assertEqual(r["o"], [10.0, 20.0, 30.0])
        self.assertEqual(r["x"], [1.0, 0.0, 0.0])
        self.assertEqual(r["y"], [0.0, 1.0, 0.0])
        self.assertEqual(r["z"], [0.0, 0.0, 1.0])

    def test_without_dims_no_key(self):
        self.assertNotIn("size", kb.axis_parallel_frame(1, 2, 3))

    def test_dims_if_all_three_is_set(self):
        r = kb.axis_parallel_frame(0, 0, 0, 600, 18, 720)
        self.assertEqual(r["size"], [600.0, 18.0, 720.0])

    def test_dims_only_partial_ignored(self):
        self.assertNotIn("size", kb.axis_parallel_frame(0, 0, 0, 600, 18))


class TestBuildEdges(unittest.TestCase):
    def test_default_all_inactive(self):
        k = kb.empty(SIDE_MAP)
        self.assertEqual(set(k), set(kb.EDGES_NAMES))
        for name in kb.EDGES_NAMES:
            self.assertFalse(k[name]["active"])
            self.assertEqual(k[name]["thickness"], 0.0)

    def test_active_follows_thickness_not_exposed(self):
        k = kb.build_edges(geometry_map=SIDE_MAP, front=2.0, back=0.4,
                           exposed_map={"front": True, "back": False})
        self.assertTrue(k["front"]["active"])
        self.assertTrue(k["back"]["active"])          # active despite exposed=False
        self.assertFalse(k["back"]["exposed"])
        self.assertFalse(k["top"]["active"])

    def test_axis_from_map(self):
        k = kb.build_edges(geometry_map=SIDE_MAP, front=2.0, top=2.0)
        self.assertEqual(k["front"]["axis"], "l")
        self.assertEqual(k["top"]["axis"], "b")

    def test_material_taken_over(self):
        k = kb.build_edges(geometry_map=SIDE_MAP, front=2.0, material="ABS Eiche")
        self.assertEqual(k["front"]["material"], "ABS Eiche")


class TestFromDictFromNode(unittest.TestCase):
    def test_from_node_legacy_lip(self):
        k = kb.from_node({"lipping": 2}, geometry_map=SIDE_MAP)
        self.assertTrue(k["front"]["active"])
        self.assertEqual(k["front"]["thickness"], 2.0)
        self.assertFalse(k["back"]["active"])
        self.assertFalse(k["top"]["active"])

    def test_from_node_legacy_lip_null(self):
        k = kb.from_node({"lipping": 0}, geometry_map=SIDE_MAP)
        self.assertFalse(any(k[n]["active"] for n in kb.EDGES_NAMES))

    def test_from_node_new_edges_dict(self):
        raw = {"edges": {"front": {"thickness": 2.0, "material": "X"},
                          "top": {"thickness": 1.0}}}
        k = kb.from_node(raw, geometry_map=SIDE_MAP)
        self.assertEqual(k["front"]["thickness"], 2.0)
        self.assertEqual(k["front"]["material"], "X")
        self.assertTrue(k["top"]["active"])
        self.assertFalse(k["back"]["active"])

    def test_from_node_empty(self):
        k = kb.from_node({}, geometry_map=SIDE_MAP)
        self.assertFalse(any(k[n]["active"] for n in kb.EDGES_NAMES))

    def test_from_dict_idempotent(self):
        k1 = kb.build_edges(geometry_map=SIDE_MAP, front=2.0, top=1.0,
                            material="M")
        k2 = kb.from_dict(k1, SIDE_MAP)
        k3 = kb.from_dict(k2, SIDE_MAP)
        self.assertEqual(k1, k2)
        self.assertEqual(k2, k3)

    def test_from_dict_discards_foreign_keys(self):
        k = kb.from_dict({"front": {"thickness": 2.0, "nonsense": 9}, "bad": 1},
                        SIDE_MAP)
        self.assertEqual(set(k), set(kb.EDGES_NAMES))
        self.assertNotIn("nonsense", k["front"])


class TestStripSpecs(unittest.TestCase):
    def test_one_edge_panel_plus_band_equal_nominal(self):
        k = kb.build_edges(geometry_map=SIDE_MAP, front=2.0)
        core, strip = kb.strip_specs(
            {"l": 700.0, "b": 560.0, "d": 19.0}, k)
        self.assertEqual(core["l"], 700.0)
        self.assertEqual(core["b"], 558.0)          # 560 - 2 (front shortens b)
        self.assertEqual(core["d"], 19.0)
        self.assertEqual(len(strip), 1)
        s = strip[0]
        self.assertEqual(s["edge"], "front")
        self.assertEqual(s["axis"], "l")
        self.assertEqual(s["length"], 700.0)        # first axis -> full nominal length
        self.assertEqual(core["b"] + s["thickness"], 560.0)

    def test_front_and_back_both_l_axis(self):
        k = kb.build_edges(geometry_map=SIDE_MAP, front=2.0, back=1.0)
        core, strip = kb.strip_specs(
            {"l": 700.0, "b": 560.0, "d": 19.0}, k)
        self.assertEqual(core["b"], 557.0)          # 560 - 2 - 1
        self.assertEqual(core["l"], 700.0)
        self.assertEqual(len(strip), 2)
        self.assertEqual(core["b"] + 2.0 + 1.0, 560.0)   # Invariante
        for s in strip:
            self.assertEqual(s["length"], 700.0)

    def test_front_l_and_top_b_various_axes_picture_frame(self):
        k = kb.build_edges(geometry_map=SIDE_MAP, front=2.0, top=3.0)
        core, strip = kb.strip_specs(
            {"l": 700.0, "b": 560.0, "d": 19.0}, k)
        self.assertEqual(core["b"], 558.0)          # front (l axis) shortens b
        self.assertEqual(core["l"], 697.0)          # top   (b axis) shortens l
        s_front = next(s for s in strip if s["edge"] == "front")
        s_top = next(s for s in strip if s["edge"] == "top")
        # first = L -> front runs full, top is inset
        self.assertEqual(s_front["length"], 700.0)
        self.assertEqual(s_top["length"], core["b"])   # 558.0

    def test_all_inactive_core_equal_nominal(self):
        k = kb.empty(SIDE_MAP)
        core, strip = kb.strip_specs(
            {"l": 700.0, "b": 560.0, "d": 19.0}, k)
        self.assertEqual(core, {"l": 700.0, "b": 560.0, "d": 19.0})
        self.assertEqual(strip, [])

    def test_band_larger_as_dimension_raises(self):
        k = kb.build_edges(geometry_map=SIDE_MAP, top=400.0, bottom=400.0)
        with self.assertRaises(ValueError):
            kb.strip_specs({"l": 700.0, "b": 560.0, "d": 19.0}, k)


class TestToAxesModel(unittest.TestCase):
    def test_only_front(self):
        k = kb.build_edges(geometry_map=SIDE_MAP, front=2.0, material="M")
        a = kb.to_axes_model(k)
        self.assertEqual(a["edge_l"], 1)
        self.assertEqual(a["edge_k"], 0)
        self.assertEqual(a["edge_band_l"], 2.0)
        self.assertEqual(a["edge_band_k"], 0.0)
        self.assertEqual(a["edge_band_l_material"], "M")
        self.assertEqual(a["edge_first"], "L")

    def test_front_and_back(self):
        k = kb.build_edges(geometry_map=SIDE_MAP, front=2.0, back=2.0)
        a = kb.to_axes_model(k)
        self.assertEqual(a["edge_l"], 2)
        self.assertEqual(a["edge_k"], 0)

    def test_front_and_top_mixed(self):
        k = kb.build_edges(geometry_map=SIDE_MAP, front=2.0, top=1.0)
        a = kb.to_axes_model(k)
        self.assertEqual(a["edge_l"], 1)
        self.assertEqual(a["edge_k"], 1)
        self.assertEqual(a["edge_band_l"], 2.0)
        self.assertEqual(a["edge_band_k"], 1.0)

    def test_empty(self):
        a = kb.to_axes_model(kb.empty(SIDE_MAP))
        self.assertEqual(a["edge_l"], 0)
        self.assertEqual(a["edge_k"], 0)
        self.assertEqual(a["edge_first"], "-")


class TestIsBatchCapable(unittest.TestCase):
    def test_one_axis_uniform_true(self):
        k = kb.build_edges(geometry_map=SIDE_MAP, front=2.0, back=2.0,
                           material="M")
        self.assertTrue(kb.is_batch_capable(k))

    def test_one_axis_mixed_thickness_false(self):
        k = kb.build_edges(geometry_map=SIDE_MAP, front=2.0, back=1.0,
                           material="M")
        self.assertFalse(kb.is_batch_capable(k))

    def test_one_axis_mixed_material_false(self):
        k = kb.from_dict({"front": {"thickness": 2.0, "material": "A"},
                         "back": {"thickness": 2.0, "material": "B"}}, SIDE_MAP)
        self.assertFalse(kb.is_batch_capable(k))

    def test_two_axes_false(self):
        k = kb.build_edges(geometry_map=SIDE_MAP, front=2.0, top=2.0,
                           material="M")
        self.assertFalse(kb.is_batch_capable(k))

    def test_empty_false(self):
        self.assertFalse(kb.is_batch_capable(kb.empty(SIDE_MAP)))

    def test_one_edge_true(self):
        k = kb.build_edges(geometry_map=SIDE_MAP, front=2.0, material="M")
        self.assertTrue(kb.is_batch_capable(k))


class TestSplitCuboid(unittest.TestCase):
    """World AABB -> core + strips. Axis layout like a cabinet side:
    l = height (z), b = depth (y), d = thickness (x); front/back at the Y end,
    bottom/top at the Z end."""

    LOCATION = {"front": ("y", True), "back": ("y", False),
            "bottom": ("z", True), "top": ("z", False)}
    AXES = {"l": "z", "b": "y"}

    def _split(self, edges, box=(0.0, 5.0, 0.0, 19.0, 500.0, 700.0)):
        return kb.split_cuboid(box, self.AXES, self.LOCATION, edges)

    def test_empty_core_equal_nominal_size(self):
        core, strip = self._split(kb.empty(SIDE_MAP))
        self.assertEqual(core, (0.0, 5.0, 0.0, 19.0, 500.0, 700.0))
        self.assertEqual(strip, [])

    def test_front_band_shortened_b_and_moves_origin(self):
        k = kb.build_edges(geometry_map=SIDE_MAP, front=2.0)
        core, strip = self._split(k)
        # b (y) shorter by 2, origin y moved back by 2 (at_min).
        self.assertEqual(core, (0.0, 7.0, 0.0, 19.0, 498.0, 700.0))
        self.assertEqual(len(strip), 1)
        box, info = strip[0]
        self.assertEqual(info["edge"], "front")
        self.assertEqual(info["thickness"], 2.0)
        # Strip: y at 5, thickness 2 in y, runs over the full l nominal height.
        self.assertEqual(box, (0.0, 5.0, 0.0, 19.0, 2.0, 700.0))
        self.assertEqual(info["length"], 700.0)

    def test_back_band_at_max_end(self):
        k = kb.build_edges(geometry_map=SIDE_MAP, back=0.4)
        core, strip = self._split(k)
        # b shorter by 0.4, origin y unchanged (at_min=False).
        self.assertAlmostEqual(core[4], 499.6)
        self.assertEqual(core[1], 5.0)
        box, info = strip[0]
        # the strip sits at the back end: y = 5 + 500 - 0.4 = 504.6
        self.assertAlmostEqual(box[1], 504.6)
        self.assertAlmostEqual(box[4], 0.4)

    def test_front_and_top_picture_frame(self):
        # front (l axis) is "first" -> runs full; top (b axis) inset.
        k = kb.build_edges(geometry_map=SIDE_MAP, front=2.0, top=3.0)
        core, strip = self._split(k)
        self.assertEqual(core[4], 498.0)   # b - front
        self.assertEqual(core[5], 697.0)   # l - top
        s = {info["edge"]: (box, info) for box, info in strip}
        self.assertEqual(s["front"][1]["length"], 700.0)         # full nominal height
        self.assertEqual(s["top"][1]["length"], 498.0)          # core b
        # top strip at Z max, thickness 3 in z, inset to core b + origin
        obox = s["top"][0]
        self.assertEqual(obox[5], 3.0)
        self.assertEqual(obox[2], 697.0)
        self.assertEqual(obox[1], core[1])
        self.assertEqual(obox[4], 498.0)

    def test_band_too_large_raises(self):
        k = kb.build_edges(geometry_map=SIDE_MAP, front=600.0)
        with self.assertRaises(ValueError):
            self._split(k)


class TestSignature(unittest.TestCase):
    def test_empty_and_none(self):
        self.assertEqual(kb.signature(None), ())
        self.assertEqual(kb.signature(kb.empty(SIDE_MAP)), ())

    def test_only_active_sorted(self):
        k = kb.build_edges(geometry_map=SIDE_MAP, front=2.0, top=1.0,
                           material="ABS")
        self.assertEqual(
            kb.signature(k),
            (("front", 2.0, "ABS"), ("top", 1.0, "ABS")))

    def test_dict_order_any(self):
        a = kb.from_dict({"front": {"thickness": 2, "material": "ABS", "axis": "l"},
                         "back": {"thickness": 2, "material": "ABS", "axis": "l"}})
        b = kb.from_dict({"back": {"thickness": 2, "material": "ABS", "axis": "l"},
                         "front": {"thickness": 2, "material": "ABS", "axis": "l"}})
        self.assertEqual(kb.signature(a), kb.signature(b))

    def test_different_material_separates(self):
        a = kb.build_edges(geometry_map=SIDE_MAP, front=2.0, material="ABS")
        b = kb.build_edges(geometry_map=SIDE_MAP, front=2.0, material="Furnier")
        self.assertNotEqual(kb.signature(a), kb.signature(b))


class TestEdgesText(unittest.TestCase):
    def test_empty(self):
        self.assertEqual(kb.edges_text(None), "")
        self.assertEqual(kb.edges_text(kb.empty(SIDE_MAP), "any"), "")

    def test_any_long_short(self):
        k = kb.build_edges(geometry_map=SIDE_MAP, front=2.0, back=2.0, top=2.0)
        self.assertEqual(kb.edges_text(k, "any"), "Long 2 · Short 2")

    def test_grain_along_across(self):
        k = kb.build_edges(geometry_map=SIDE_MAP, front=2.0, top=2.0)
        self.assertEqual(kb.edges_text(k, "along"), "Along 2 · Across 2")

    def test_unequal_thicknesses_on_one_axis(self):
        k = kb.build_edges(geometry_map=SIDE_MAP, front=2.0, back=0.4, top=2.0)
        self.assertEqual(kb.edges_text(k, "along"), "Along 2/0.4 · Across 2")

    def test_only_one_axis(self):
        k = kb.build_edges(geometry_map=SIDE_MAP, top=1.0, bottom=1.0)
        self.assertEqual(kb.edges_text(k, "any"), "Short 1")


class TestKindDecor(unittest.TestCase):
    """Round Y step 3 (D186-D188): kind + decor per edge, material = text."""

    def test_material_text(self):
        self.assertEqual(kb.material_text("ABS", "U999 ST2"), "ABS U999 ST2")
        self.assertEqual(kb.material_text("", "Eiche"), "Eiche")
        self.assertEqual(kb.material_text("", ""), "")

    def test_from_dict_kind_decor(self):
        k = kb.from_dict({"back": {"thickness": 1.0, "kind": "ABS", "decor": "W1000"}}, SIDE_MAP)
        self.assertEqual((k["back"]["kind"], k["back"]["decor"]), ("ABS", "W1000"))
        self.assertEqual(k["back"]["material"], "ABS W1000")
        self.assertEqual(k["front"]["material"], "")

    def test_build_edges_kind(self):
        k = kb.build_edges(geometry_map=SIDE_MAP, front=2.0, kind="solid_wood", decor="Eiche")
        self.assertEqual(k["front"]["material"], "Solid wood Eiche")

    def test_strip_carry_kind_decor(self):
        k = kb.from_dict({"front": {"thickness": 2.0, "kind": "ABS", "decor": "U999"}}, SIDE_MAP)
        _core, st = kb.strip_specs({"l": 700, "b": 500, "d": 19}, k)
        self.assertEqual(kb.stamp(st[0]), {"material": "ABS U999",
                                             "material_kind": "ABS", "decor": "U999"})

    def test_default_read_and_values(self):
        # no decor setting per edge (edge model, user 2026-12-24): like the board
        values = {"edge_band.front.kind": "solid_wood", "edge_band.front.decor": "Eiche",
                 "edge_band.back.active": True, "edge_band.back.thickness": 1.0,
                 "edge_band.back.kind": "ABS", "edge_band.back.decor": ""}
        kb_def = kb.default_read(values.get)
        vg = kb.default_values(3.0, kb_def)
        self.assertEqual(vg["front"], {"thickness": 3.0, "kind": "solid_wood", "decor": "",
                                       "material": "Solid wood"})
        self.assertEqual(vg["back"]["thickness"], 1.0)
        self.assertEqual(vg["back"]["material"], "ABS")
        self.assertEqual(vg["top"]["thickness"], 0.0)

    def test_default_resolve_brings_kind_decor(self):
        vg = kb.default_values(2.0, {"back": {"active": True, "thickness": 1.0,
                                               "kind": "ABS", "decor": "W1000"}})
        k = kb.from_node({"edges": {"back": {"mode": kb.DEFAULT}}}, default=vg)
        self.assertEqual(k["back"]["material"], "ABS W1000")

    def test_no_inherit_from_board_decor(self):
        # D188: without its own value the edge stays empty
        k = kb.build_edges(geometry_map=SIDE_MAP, front=2.0)
        self.assertEqual((k["front"]["kind"], k["front"]["decor"], k["front"]["material"]),
                         ("", "", ""))

    def test_edge_model(self):
        # user 2026-12-24: start value from the Plattenart (E6), wood edges take a wood
        self.assertEqual(kb.from_board("veneer"), "veneer")
        self.assertEqual(kb.from_board("decor"), "abs")
        self.assertEqual(kb.from_board(""), "abs")
        self.assertEqual(kb.kind_of("paper", "veneer"), "paper")
        self.assertEqual(kb.kind_of("", "veneer"), "veneer")
        self.assertTrue(kb.is_wood("veneer") and kb.is_wood("solid_wood"))
        self.assertFalse(kb.is_wood("abs") or kb.is_wood("paper") or kb.is_wood("PVC"))

    def test_kinds(self):
        self.assertEqual(kb.kinds(lambda p: None), [])
        self.assertEqual(kb.kinds(_standard), ["abs", "paper", "veneer", "solid_wood"])
        self.assertEqual(kb.kinds(lambda p: ["PVC", " ", "ABS"]), ["PVC", "ABS"])


if __name__ == "__main__":
    unittest.main()
