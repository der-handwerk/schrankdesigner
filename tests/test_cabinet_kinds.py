"""cabinet_kinds.py: start values and visible edges per kind (D73 a-D75 a)."""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import cabinet_kinds as K

_STD = json.load(open(os.path.join(ROOT, "default_settings.json"), encoding="utf-8"))


def _get(path, data=_STD):
    node = data
    for part in path.split("."):
        if not isinstance(node, dict) or part not in node:
            return None
        node = node[part]
    return node


class CabinetKindsTest(unittest.TestCase):

    def test_kind_follows_mounting_and_kitchen_kind(self):
        self.assertEqual(K.kind_of({"AttachMounting": "floor", "KitchenKind": "base"}), "base")
        self.assertEqual(K.kind_of({"AttachMounting": "floor", "KitchenKind": "tall"}), "tall")
        self.assertEqual(K.kind_of({"AttachMounting": "wall", "KitchenKind": "tall"}), "wall")

    def test_each_kind_starts_with_its_own_values(self):
        base, tall, wall = (K.start_values(k, _get) for k in K.KINDS)
        self.assertEqual((base["Depth"], base["TopKind"], base["KitchenKind"]), (560.0, "board", "base"))
        self.assertEqual((tall["Height"], tall["TopKind"], tall["KitchenKind"]), (2150.0, "board", "tall"))
        self.assertEqual((wall["Depth"], wall["AttachMounting"], wall["PlinthKind"]), (350.0, "wall", "none"))
        self.assertNotIn("PlinthKind", base)

    def test_a_wall_cabinet_bands_the_edges_seen_from_below(self):
        wall = {"AttachMounting": "wall", "TopKind": "board", "BottomKind": "board",
                "CornerJointBottomLeft": "side_through", "CornerJointBottomRight": "bottom_through",
                "CornerJointTopLeft": "side_through", "CornerJointTopRight": "side_through"}
        seen = K.visible_bands(wall, _get)
        # left: the side runs through, its bottom edge is seen; right: the
        # bottom panel runs through, its right end is seen, not the side
        self.assertEqual(seen, {("side_left", "bottom"): "bottom", ("bottom", "top"): "bottom"})
        self.assertEqual(K.visible_bands(dict(wall, AttachMounting="floor"), _get), {})

    def test_cabinet_edges_own_then_settings_then_kind(self):
        """Hinten / Oben / Unten of a cabinet (user 2026-12-23): its own
        picture wins, else the settings; the kind adds Oben / Unten."""
        import edge_band as EB
        st = lambda p: {"edge_band.back.active": False, "edge_band.back.thickness": 1.0,
                        "edge_band.top.thickness": 1.0, "edge_band.bottom.thickness": 1.0,
                        "edge_band.back.kind": "abs"}.get(p, _get(p))
        on = lambda v: [k for k in EB.CABINET_SIDES if v[k]["active"]]
        self.assertEqual(on(EB.cabinet_setting(st)), [])
        self.assertEqual(on(EB.cabinet_setting(st, None, {"bottom": True})), ["bottom"])
        # each edge its own values (user 2026-12-24)
        own = {"cabinet": {"kind": "", "decor": "", "edges": {
            "back": {"active": True, "thickness": 2.0}, "top": {"active": True, "thickness": 2.0},
            "bottom": {"active": False}}}}
        v = EB.cabinet_setting(st, own, {"bottom": True})
        self.assertEqual((on(v), v["top"]["thickness"], v["back"]["kind"]), (["back", "top"], 2.0, "abs"))
        # Oben on a cabinet whose top runs through: the top's two ends
        cab = {"TopKind": "board", "CornerJointTopLeft": "top_through", "CornerJointTopRight": "top_through"}
        self.assertEqual(K.outer_bands(cab, True, False), {("top", "top"): "top", ("top", "bottom"): "top"})

    def test_the_sketch_shows_what_a_new_cabinet_gets(self):
        own = {"kitchen.follows": True, "plinth.type": "plinth_front", "plinth.height": 100.0}
        v = lambda p: own[p] if p in own else _get(p)
        g = K.geometry(v)["kinds"]
        self.assertEqual(g["base"]["h"], 910.0 - 100.0 - 19.0)    # from the worktop height
        self.assertEqual(g["tall"]["h"], 2150.0 - 100.0)           # up to the top edge
        # wall: bottom edge and top edge follow (D88 a), top aligned with the tall cabinet
        self.assertEqual((g["wall"]["z"], g["wall"]["h"]), (910.0 + 550.0, 2150.0 - 1460.0))
        self.assertEqual(g["wall"]["z"] + g["wall"]["h"], g["tall"]["z"] + g["tall"]["h"])
        off = lambda p: False if p == "kitchen.follows" else _get(p)
        self.assertEqual(K.geometry(off)["kinds"]["base"]["h"], 720.0)   # not following
        self.assertEqual(K.target("cabinet_kinds.wall.depth"), "wall.depth")
        self.assertEqual(K.target("kitchen.hang_distance"), "hang_distance")
        self.assertIsNone(K.target("kitchen.follows"))


if __name__ == "__main__":
    unittest.main()
