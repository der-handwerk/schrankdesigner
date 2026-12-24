"""Edge band of the parts with their own Material page row (user
2026-12-22, M7/M9): row sides -> slots, layers, subtractive split."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import row_edges as RE  # noqa: E402

_SET = {"materials.plinth.edges.bottom.active": True, "materials.plinth.edges.bottom.kind": "abs",
        "materials.fillers.edges.outer.active": True}
for _row, _sides in (("plinth", ("top", "bottom", "left", "right")), ("fillers", ("outer", "inner", "top", "bottom"))):
    for _s in _sides:
        _SET.setdefault(f"materials.{_row}.edges.{_s}.thickness", 1.0)
get = _SET.get


class TestRowEdges(unittest.TestCase):
    def test_plinth_bottom_edge(self):
        e = RE.edges("plinth_front", get)
        on = {k for k, v in e.items() if v["active"]}
        self.assertEqual(on, {"front"})          # the bottom side sits on slot front
        self.assertEqual(e["front"]["kind"], "abs")
        core, strips = RE.split("plinth_front", (0, 0, 0, 600, 19, 100), e)
        # the band at the floor: the core starts 1 mm higher, is 1 mm lower
        self.assertEqual((core[2], core[5]), (1.0, 99.0))
        self.assertEqual(len(strips), 1)
        self.assertEqual(RE.sizes("plinth_front", core), (600, 99.0, 19))

    def test_filler_outer_edge_left_and_right(self):
        e = RE.edges("filler_left", get)
        core, _s = RE.split("filler_left", (-30, 0, 0, 30, 19, 720), e)
        self.assertEqual((core[0], core[3]), (-29.0, 29.0))     # outer = x min
        core, _s = RE.split("filler_right", (600, 0, 0, 30, 19, 720), RE.edges("filler_right", get))
        self.assertEqual((core[0], core[3]), (600, 29.0))       # outer = x max

    def test_cabinet_then_part(self):
        # each side its own values (user 2026-12-24), per value the cabinet's
        cab = {"plinth": {"kind": "", "decor": "", "edges": {"bottom": {"thickness": 2.0},
                                                             "left": {"active": True, "kind": "paper"}}}}
        e = RE.edges("plinth_front", get, cabinet_rows=cab)
        self.assertEqual({k for k, v in e.items() if v["active"]}, {"front", "bottom"})
        self.assertEqual((e["front"]["thickness"], e["front"]["kind"]), (2.0, "abs"))
        self.assertEqual((e["bottom"]["thickness"], e["bottom"]["kind"]), (1.0, "paper"))
        own = {"plinth_front": {"front": {"active": False}, "top": {"active": True, "thickness": 0.5,
                                                                   "kind": "pvc", "decor": ""}}}
        e = RE.edges("plinth_front", get, own, cab)
        self.assertEqual({k for k, v in e.items() if v["active"]}, {"bottom", "top"})
        self.assertEqual((e["top"]["thickness"], e["top"]["kind"]), (0.5, "pvc"))

    def test_build_core_then_strips(self):
        out = RE.build("filler_top", (0, 0, 720, 600, 19, 30), "Passleiste oben", "filler", (get, None, None))
        self.assertEqual(out[0][1]["part_id"], "filler_top")
        self.assertEqual((out[0][1]["l"], out[0][1]["b"]), (600, 29.0))
        self.assertEqual([p["type"] for _b, p in out], ["filler", "lipping"])
        self.assertEqual(out[1][1]["edge"], "front")

    def test_solid_wood_board_no_edges(self):
        # E1 (user 2026-12-24): a solid wood board gets no edge band
        g = dict(_SET, **{"materials.plinth.kind": "solid_wood", "materials.plinth.decor": "Eiche"}).get
        self.assertFalse(any(v["active"] for v in RE.edges("plinth_front", g).values()))

    def test_unknown_part(self):
        self.assertFalse(any(v["active"] for v in RE.edges("side_left", get).values()))


if __name__ == "__main__":
    unittest.main()
