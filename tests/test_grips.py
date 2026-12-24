"""Grips (rules G1-G12, user 2026-12-20): profile, defaults, path, insert."""
import json
import math
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import grips as G

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CFG = json.load(open(os.path.join(ROOT, "default_settings.json"), encoding="utf-8"))["grips"]
KLE = CFG["bits"]["KLE_C177_290"]


def ctx(**kw):
    c = {"cab_kind": "base", "front": "door_left", "w": 400.0, "h": 700.0, "t": 19.0,
         "z_floor": 100.0, "grain": "vertical", "edges": {}}
    c.update(kw)
    return c


class TestProfile(unittest.TestCase):
    def test_closed_and_s_curve_without_edge(self):
        segs = G.profile(KLE)
        for a, b in zip(segs, segs[1:] + segs[:1]):
            self.assertAlmostEqual(a["p1"][0], b["p0"][0], places=6)
            self.assertAlmostEqual(a["p1"][1], b["p0"][1], places=6)
        self.assertAlmostEqual(G.radius_at(KLE, 5.0), 14.5, places=3)   # head side at D/2
        self.assertLess(G.radius_at(KLE, 15.0), 7.0)                    # in the neck

    def test_bad_bit(self):
        g, warn = G.resolve({"kind": "edge", "bit": "nope"}, ctx(), CFG)
        self.assertIsNone(g)
        self.assertTrue(warn)


class TestEdge(unittest.TestCase):
    def test_default_edges(self):
        self.assertEqual(G.default_edge("base", "door_left"), "top")
        self.assertEqual(G.default_edge("wall", "door_left"), "bottom")
        self.assertEqual(G.default_edge("tall", "door_left"), "right")
        self.assertEqual(G.default_edge("tall", "drawer"), "top")

    def test_not_on_hinge_edge(self):
        g, warn = G.resolve({"kind": "edge", "edge": "left"}, ctx(), CFG)
        self.assertIsNone(g)
        self.assertTrue(warn)

    def test_tall_door_middle_at_set_height(self):
        g, _w = G.resolve({"kind": "edge"}, ctx(cab_kind="tall", h=1800.0), CFG)
        self.assertEqual(g["edge"], "right")
        self.assertAlmostEqual(g["along"] / 2 + g["offset"] + 100.0, 1000.0)

    def test_path_is_continuous_and_starts_outside(self):
        for lead in G.LEADS:
            g, _w = G.resolve({"kind": "edge", "start": lead, "end": lead}, ctx(), CFG)
            segs = g["path"]["segments"]
            for a, b in zip(segs, segs[1:]):
                self.assertAlmostEqual(a["p1"][0], b["p0"][0], places=6, msg=lead)
                self.assertAlmostEqual(a["p1"][1], b["p0"][1], places=6, msg=lead)
            e = KLE["D"] / 2 + 1
            # top edge: outside above, the S-curve just off the edge (no corner there)
            self.assertAlmostEqual(segs[0]["p0"][1], 700.0 + (14.55 if lead == "s" else e), msg=lead)
            if lead == "s":     # both bends the same radius in the wood (user 2026-12-21)
                _run_in, outer, inner = segs[:3]
                face = 11.0 / 2 + 2.3       # bit radius at the line on the face
                self.assertAlmostEqual(abs(outer["p0"][1] - outer["c"][1]) - face, 25.0)
                self.assertAlmostEqual(abs(inner["p1"][1] - inner["c"][1]) + face, 25.0)
                # that line leaves the edge exactly there: axis face outside, along the edge
                self.assertAlmostEqual(outer["p0"][1], 700.0 + face)
                self.assertAlmostEqual(outer["p0"][0], outer["c"][0])
            self.assertAlmostEqual(segs[-1]["p1"][1], segs[0]["p0"][1], msg=lead)

    def test_insert_ground_plus_extra_and_grain(self):
        g, _w = G.resolve({"kind": "edge", "start": "90", "end": "90"}, ctx(), CFG)
        ins = g["insert"]
        self.assertAlmostEqual(ins["depth"], 25.0 + 5)       # default depth 25 (user 2026-12-21)
        self.assertAlmostEqual(ins["l"], 200 + 29 + 10, places=0)    # round ends + 5 each side
        self.assertEqual(ins["grain"], "across")                     # vertical veneer, top strip
        self.assertAlmostEqual(ins["z1"], 700.0)

    def test_wide_lipping_is_the_insert(self):
        g, _w = G.resolve({"kind": "edge"}, ctx(edges={"top": 30.0}), CFG)
        self.assertIsNone(g["insert"])

    def test_pair_mirrored(self):
        # side edge: start/end run bottom to top on both doors
        m = G.mirrored({"kind": "edge", "edge": "left", "offset": 30, "start": "s", "end": "90"})
        self.assertEqual((m["edge"], m["offset"], m["start"], m["end"]), ("right", 30, "s", "90"))
        # top edge, also when it is only the default
        m = G.mirrored({"kind": "edge", "offset": 30, "start": "s", "at": "end"})
        self.assertEqual((m["offset"], m["end"], m["at"], "start" in m), (-30, "s", "start", False))
        m = G.mirrored({"kind": "round", "place": {"corner": "top_left"}})
        self.assertEqual(m["place"]["corner"], "top_right")

    def test_deeper_and_from_the_corner(self):
        g, _w = G.resolve({"kind": "edge", "reach": 30.0, "at": "start"}, ctx(), CFG)
        self.assertEqual((g["insert"]["depth"], g["insert"]["u0"]), (35.0, 0.0))
        self.assertLess(g["path"]["segments"][0]["p0"][0], 0)
        # half off the front is fine, beside it is not
        self.assertTrue(G.resolve({"kind": "edge", "offset": 200.0}, ctx(), CFG)[0])
        self.assertIsNone(G.resolve({"kind": "edge", "offset": 400.0}, ctx(), CFG)[0])


    def test_through_same_outline(self):
        a, _w = G.resolve({"kind": "edge", "start": "s", "end": "90"}, ctx(), CFG)
        b, warn = G.resolve({"kind": "edge", "start": "s", "end": "90", "through": True}, ctx(), CFG)
        self.assertFalse(warn)
        self.assertEqual((b["ground"], b["insert"]["depth"]), (a["ground"], a["insert"]["depth"]))
        _run_in, outer, inner = b["path"]["segments"][:3]     # R 25 on the straight side itself
        self.assertAlmostEqual(abs(outer["p0"][1] - outer["c"][1]) - 14.5, 25.0)
        self.assertAlmostEqual(abs(inner["p1"][1] - inner["c"][1]) + 14.5, 25.0)


class TestRound(unittest.TestCase):
    def test_auto_places(self):
        g, _w = G.resolve({"kind": "round"}, ctx(), CFG)
        self.assertEqual((g["x"], g["z"]), (340.0, 640.0))           # base, hinges left
        g, _w = G.resolve({"kind": "round"}, ctx(cab_kind="wall", front="door_right"), CFG)
        self.assertEqual((g["x"], g["z"]), (60.0, 60.0))
        g, _w = G.resolve({"kind": "round"}, ctx(front="drawer", h=110.0), CFG)
        self.assertEqual((g["x"], g["z"]), (200.0, 55.0))            # too low: centred

    def test_plug_from_ground(self):
        g, _w = G.resolve({"kind": "round"}, ctx(), CFG)
        face = 11.0 / 2 + 2.3          # where r ends in the face, not the collar
        self.assertAlmostEqual(g["path_r"], 25.0 - face)
        self.assertAlmostEqual(g["insert"]["r"], 25.0 - face + 14.5 + 5)
        g, _w = G.resolve({"kind": "round", "through": True}, ctx(), CFG)
        self.assertAlmostEqual(g["insert"]["r"], 30.0)
        self.assertIn("hole", g["path"])


if __name__ == "__main__":
    unittest.main()
