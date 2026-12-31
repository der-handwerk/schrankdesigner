"""Cut-outs: prism from board + edge distance, feature per part."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import cut_out as A

SIDE_L = (0.0, 19.0, 0.0, 560.0, 0.0, 720.0)          # normal x
BACK_PANEL = (19.0, 581.0, 552.0, 560.0, 19.0, 701.0)   # normal y
CABINET = (0.0, 600.0, 0.0, 560.0, 0.0, 720.0)


class TestPrism(unittest.TestCase):
    def test_normal(self):
        self.assertEqual(A.normal(SIDE_L), "x")
        self.assertEqual(A.normal(BACK_PANEL), "y")

    def test_rect_through_all_from_the_side(self):
        e = {"part": "side_left", "shape": "rect", "width": 200, "height": 80,
             "a": 50, "a_ref": "max", "b": 100, "b_ref": "min", "through": "all"}
        p = A.prism(e, SIDE_L, CABINET)
        self.assertEqual(p["normal"], "x")
        self.assertEqual(p["ranges"]["y"], (310.0, 510.0))      # 50 from the back
        self.assertEqual(p["ranges"]["z"], (100.0, 180.0))      # 100 from the bottom
        self.assertEqual(p["ranges"]["x"], (-1.0, 601.0))       # through the cabinet

    def test_only_this_board(self):
        e = {"shape": "round", "diameter": 60, "a": 100, "b": 100, "through": "part"}
        p = A.prism(e, SIDE_L, CABINET)
        self.assertEqual(p["ranges"]["x"], (-1.0, 20.0))
        self.assertEqual(p["shape"], "round")

    def test_radius_limited(self):
        e = {"shape": "rect_rounded", "width": 40, "height": 20, "radius": 50}
        self.assertAlmostEqual(A.prism(e, SIDE_L, CABINET)["radius"], 9.99)
        e["radius"] = 0
        self.assertEqual(A.prism(e, SIDE_L, CABINET)["shape"], "rect")

    def test_without_dims(self):
        self.assertIsNone(A.prism({"shape": "rect", "width": 0, "height": 10}, SIDE_L, CABINET))


class TestLocal(unittest.TestCase):
    def test_same_plane_exact_form(self):
        # side: l = height (z), b = depth (y)
        part = {"l": 720, "b": 560, "bounds": {"o": [0, 0, 0], "size": [19, 560, 720]}}
        e = {"shape": "rect_rounded", "width": 200, "height": 80, "radius": 10,
             "a": 50, "a_ref": "max", "b": 100, "b_ref": "min"}
        p = A.prism(e, SIDE_L, CABINET)
        f = A.local(part, None, p, True)
        # u = z: 100..180 -> -260; v = y: 310..510 -> 30
        self.assertEqual(f["rect"], (-260.0, 30.0, 80.0, 200.0))
        self.assertEqual((f["shape"], f["radius"], f["through"]), ("rect_rounded", 10.0, True))
        self.assertEqual(A.text(f), "Cut-out 200 × 80, R 10, through")

    def test_other_plane_rect_the_cut(self):
        # back panel (normal y), l = width (x), b = height (z); a prism from
        # the side (normal x) grazes it: rectangle of the cut
        part = {"l": 562, "b": 682, "bounds": {"o": [19, 552, 19], "size": [562, 8, 682]}}
        e = {"shape": "round", "diameter": 60, "a": 0, "a_ref": "max", "b": 300}
        p = A.prism(e, SIDE_L, CABINET)
        cut = (19.0, 581.0, 552.0, 560.0, 300.0, 360.0)
        f = A.local(part, cut, p, True)
        self.assertEqual(f["shape"], "rect")
        self.assertEqual(f["rect"], (-281.0, -60.0, 562.0, 60.0))


class TestDrawing(unittest.TestCase):
    def test_face_side_and_bottom(self):
        self.assertEqual(A.face(SIDE_L), (560.0, 720.0))
        self.assertEqual(A.face(BACK_PANEL), (562.0, 682.0))

    def test_location_from_back_and_top(self):
        e = {"shape": "rect", "width": 200, "height": 80,
             "a": 50, "a_ref": "max", "b": 100, "b_ref": "max"}
        self.assertEqual(A.in_face(e, 560, 720), (310, 540, 200, 80))

    def test_dim_lines_rect(self):
        e = {"shape": "rect", "width": 200, "height": 80,
             "a": 50, "a_ref": "min", "b": 100, "b_ref": "min"}
        l = {x["key"]: x for x in A.dim_lines(e, 560, 720)}
        self.assertEqual(sorted(l), ["a", "b", "height", "width"])
        self.assertEqual(l["a"]["from"], (0.0, 140.0))
        self.assertEqual(l["a"]["to"], (50, 140.0))
        self.assertEqual(l["b"]["from"], (150.0, 0.0))
        # width at the top (b comes from below), height on the right (a comes from the left)
        self.assertEqual(l["width"]["from"][1], 180)
        self.assertEqual(l["width"]["outer"], 1)
        self.assertEqual(l["height"]["from"][0], 250)

    def test_dim_lines_from_the_other_edge(self):
        e = {"shape": "rect_rounded", "width": 200, "height": 80, "radius": 10,
             "a": 50, "a_ref": "max", "b": 100, "b_ref": "max"}
        l = {x["key"]: x for x in A.dim_lines(e, 560, 720)}
        self.assertEqual(l["a"]["value"], 50)
        self.assertEqual(l["a"]["to"][0], 560)
        self.assertEqual(l["b"]["value"], 100)
        self.assertEqual(l["width"]["outer"], -1)
        self.assertEqual(l["height"]["from"][0], 310)
        self.assertIn("radius", l)

    def test_dim_lines_round(self):
        e = {"shape": "round", "diameter": 60, "a": 100, "b": 100}
        self.assertEqual(sorted(x["key"] for x in A.dim_lines(e, 560, 720)),
                         ["a", "b", "diameter"])

    def test_set_value(self):
        e = {"shape": "rect", "width": 200}
        self.assertEqual(A.set_value(e, "width", "0")["width"], 1)
        self.assertEqual(A.set_value(e, "a", -5)["a"], 0)
        self.assertEqual(A.set_value(e, "a", 12.4)["a"], 12)
        self.assertEqual(e["width"], 200)


class TestRoundCentre(unittest.TestCase):
    """Round cut-outs count a and b to the centre (user 2026-12-25)."""

    def test_prism_round_to_centre(self):
        e = {"shape": "round", "diameter": 60, "a": 100, "a_ref": "max", "b": 200, "b_ref": "min"}
        p = A.prism(e, SIDE_L, CABINET)
        self.assertEqual(p["ranges"]["y"], (430.0, 490.0))      # centre 100 from the back
        self.assertEqual(p["ranges"]["z"], (170.0, 230.0))      # centre 200 from the bottom
        self.assertEqual(p["centre"], {"y": 460.0, "z": 200.0})

    def test_rect_unchanged(self):
        e = {"shape": "rect", "width": 60, "height": 60, "a": 100, "b": 200}
        self.assertEqual(A.prism(e, SIDE_L, CABINET)["ranges"]["y"], (100.0, 160.0))
        self.assertEqual(A.in_face(e, 560, 720), (100.0, 200.0, 60.0, 60.0))

    def test_in_face_and_dim_lines(self):
        e = {"shape": "round", "diameter": 60, "a": 100, "a_ref": "min", "b": 100, "b_ref": "max"}
        self.assertEqual(A.in_face(e, 560, 720), (70.0, 590.0, 60.0, 60.0))
        l = {x["key"]: x for x in A.dim_lines(e, 560, 720)}
        self.assertEqual((l["a"]["value"], l["a"]["from"], l["a"]["to"]), (100.0, (0.0, 620.0), (100.0, 620.0)))
        self.assertEqual((l["b"]["value"], l["b"]["from"], l["b"]["to"]), (100.0, (100.0, 620.0), (100.0, 720)))

    def test_centre_at_the_edge_keeps_the_circle(self):
        part = {"l": 720, "b": 560, "bounds": {"o": [0, 0, 0], "size": [19, 560, 720]}}
        e = {"shape": "round", "diameter": 60, "a": 0, "a_ref": "min", "b": 360, "b_ref": "min"}
        f = A.local(part, None, A.prism(e, SIDE_L, CABINET), True)
        self.assertEqual(f["rect"], (-30.0, -310.0, 60.0, 60.0))      # whole circle, centre on the edge
        self.assertEqual(f["input"], (60.0, 60.0))

    def test_switch_keeps_place(self):
        rect = {"shape": "rect", "width": 60, "height": 60, "a": 50, "a_ref": "max", "b": 70}
        rnd = A.keep_place(rect, {"shape": "round", "diameter": 60, "a": 50, "a_ref": "max", "b": 70})
        self.assertEqual((rnd["a"], rnd["b"]), (80, 100))
        back = A.keep_place(rnd, {"shape": "rect_rounded", "width": 60, "height": 60, "radius": 10,
                                  "a": 80, "a_ref": "max", "b": 100})
        self.assertEqual((back["a"], back["b"]), (50, 70))
        self.assertEqual(A.in_face(rect, 560, 720), A.in_face(rnd, 560, 720))

    def test_limits(self):
        self.assertEqual(A.limits({"shape": "round", "diameter": 60}, "a", 560), (30.0, 530.0))
        self.assertEqual(A.limits({"shape": "rect", "width": 60, "height": 40}, "b", 720), (0.0, 680.0))


class TestNotch(unittest.TestCase):
    """Rectangle with radius at the board edge (user 2026-11-13)."""

    def test_corner_at_null_null(self):
        e = {"shape": "rect_rounded", "width": 100, "height": 60, "radius": 10,
             "a": 0, "a_ref": "min", "b": 0, "b_ref": "min"}
        p = A.prism(e, SIDE_L, CABINET)
        # only the corner inside the board is round
        self.assertEqual(p["corners"], (False, False, True, False))
        # beyond the edges, so no rest stays standing
        self.assertEqual(p["ranges"]["y"], (-1.0, 100.0))
        self.assertEqual(p["ranges"]["z"], (-1.0, 60.0))
        self.assertEqual(p["size"], (100.0, 60.0))

    def test_at_one_edge(self):
        e = {"shape": "rect_rounded", "width": 100, "height": 60, "radius": 10,
             "a": 0, "a_ref": "max", "b": 200, "b_ref": "min"}
        p = A.prism(e, SIDE_L, CABINET)
        self.assertEqual(p["corners"], (True, False, False, True))
        self.assertEqual(p["ranges"]["y"], (460.0, 561.0))

    def test_through_the_edge_band(self):
        # side with a 2 mm band at the front: board y 2..560, with band 0..560
        board = (0.0, 19.0, 2.0, 560.0, 0.0, 720.0)
        e = {"shape": "rect", "width": 100, "height": 60, "a": 0, "b": 300}
        p = A.prism(e, board, CABINET, (0.0, 19.0, 0.0, 560.0, 0.0, 720.0))
        self.assertEqual(p["ranges"]["y"], (-1.0, 100.0))

    def test_distance_from_finished_edge(self):
        # D202: 50 from the front = 50 from the band, not from the board
        board = (0.0, 19.0, 2.0, 560.0, 0.0, 720.0)
        e = {"shape": "rect", "width": 100, "height": 60, "a": 50, "b": 300}
        p = A.prism(e, board, CABINET, (0.0, 19.0, 0.0, 560.0, 0.0, 720.0))
        self.assertEqual(p["ranges"]["y"], (50.0, 150.0))

    def test_inner_all_round(self):
        e = {"shape": "rect_rounded", "width": 100, "height": 60, "radius": 10,
             "a": 50, "b": 50}
        self.assertEqual(A.prism(e, SIDE_L, CABINET)["corners"], (True,) * 4)

    def test_local_input_and_corners(self):
        e = {"shape": "rect_rounded", "width": 100, "height": 60, "radius": 10,
             "a": 0, "a_ref": "min", "b": 0, "b_ref": "min", "through": "part"}
        pr = A.prism(e, SIDE_L, CABINET)
        part = {"l": 720, "b": 560, "bounds": {"o": [0, 0, 0], "size": [19, 560, 720]}}
        f = A.local(part, (0, 19, 0, 100, 0, 60), pr, True)
        self.assertEqual(f["input"], (100.0, 60.0))
        # u = z (length), v = y: corners mirrored, the inner one stays round
        self.assertEqual(f["corners"], [False, False, True, False])
        self.assertEqual(f["rect"], (-360.0, -280.0, 60.0, 100.0))


class TestInnerGroup(unittest.TestCase):
    def test_groups(self):
        g = A.inner_group
        self.assertEqual(g("fixed_shelf_2"), "bottom")
        self.assertEqual(g("shelf_1"), "bottom")
        self.assertEqual(g("loose_shelf_2_1"), "bottom")
        self.assertEqual(g("partition_1"), "side")
        for t in ("bottom", "top", "side_left", "back_panel", None):
            self.assertIsNone(g(t))


# end panel left (x -57..-19), outer side, side left, partition, side right,
# outer side right, cut-out at the front through the whole cabinet
RUN = [("end_panel_left", (-57.0, -19.0, 0.0, 560.0, 0.0, 820.0)),
       ("cover_panel_left", (-19.0, 0.0, 0.0, 560.0, 0.0, 818.0)),
       ("side_left", (0.0, 19.0, 0.0, 560.0, 100.0, 820.0)),
       ("partition_1", (290.0, 309.0, 0.0, 540.0, 119.0, 801.0)),
       ("side_right", (581.0, 600.0, 0.0, 560.0, 100.0, 820.0)),
       ("filler_right", (600.0, 630.0, 0.0, 19.0, 100.0, 820.0)),
       ("bottom", (19.0, 581.0, 0.0, 560.0, 100.0, 119.0))]
E_END = {"part": "end_panel_left", "shape": "rect", "width": 100, "height": 60,
         "a": 100, "b": 300}


class TestThroughParts(unittest.TestCase):
    def ordered(self, e=E_END, items=RUN):
        box = dict(items)[e["part"]]
        span = (-57.0, 630.0, 0.0, 560.0, 0.0, 820.0)
        return A.hits(A.prism(dict(e, through="all"), box, span), e["part"], items)

    def test_order_from_the_board_inward(self):
        tokens = [t for t, _o in self.ordered()]
        # the bottom lies below the cut-out, the filler in front of it
        self.assertEqual(tokens, ["end_panel_left", "cover_panel_left", "side_left",
                                  "partition_1", "side_right"])

    def test_old_side_also_the_outer_side(self):
        # bug before 2026-12-25: "side" skipped the outer side in between
        cut = A.resolve(dict(E_END, through="side"), "end_panel_left", self.ordered())
        self.assertEqual(cut, ["end_panel_left", "cover_panel_left", "side_left"])

    def test_old_values(self):
        o = self.ordered()
        r = lambda th: A.resolve(dict(E_END, through=th), "end_panel_left", o)
        self.assertEqual(r("part"), ["end_panel_left"])
        self.assertEqual(r("all"), ["end_panel_left"])     # never everything here
        e_s = {"part": "side_left", "shape": "rect", "width": 100, "height": 60, "a": 100, "b": 300}
        self.assertEqual(len(A.resolve(e_s, "side_left", self.ordered(e_s))), 5)
        lid = [("worktop", (0, 600, 0, 560, 820, 858)), ("top", (19, 581, 0, 560, 801, 820)),
               ("rail_top_front", (19, 581, 0, 100, 801, 820)), ("fixed_shelf_1", (19, 581, 0, 540, 400, 419)),
               ("bottom", (19, 581, 0, 560, 100, 119))]
        e = {"part": "worktop", "shape": "rect", "width": 50, "height": 50, "a": 100, "b": 20}
        o2 = self.ordered(e, lid)
        self.assertEqual([t for t, _o in o2], ["worktop", "top", "rail_top_front", "fixed_shelf_1", "bottom"])
        self.assertEqual(A.resolve(dict(e, through="lid"), "worktop", o2), ["worktop", "top", "rail_top_front"])
        sh = [("fixed_shelf_1", (19, 581, 0, 540, 400, 419)), ("fixed_shelf_2", (19, 581, 0, 540, 600, 619)),
              ("top", (19, 581, 0, 560, 801, 820))]
        e3 = {"part": "fixed_shelf_1", "shape": "round", "diameter": 50, "a": 100, "b": 100}
        o3 = self.ordered(e3, sh)
        self.assertEqual(A.resolve(dict(e3, through="inner"), "fixed_shelf_1", o3), ["fixed_shelf_1", "fixed_shelf_2"])

    def test_list_and_all(self):
        o = self.ordered()
        self.assertEqual(A.resolve(dict(E_END, through_parts=["side_left"]), "end_panel_left", o),
                         ["end_panel_left", "side_left"])
        self.assertEqual(len(A.resolve(dict(E_END, through_parts=["*"]), "end_panel_left", o)), 5)
        self.assertEqual(A.resolve(dict(E_END, through_parts=[]), "end_panel_left", o), ["end_panel_left"])

    def test_tick_fills_between_and_gap(self):
        o = self.ordered()
        tp = A.tick(o, ["end_panel_left"], "side_left", True)
        self.assertEqual(tp, ["cover_panel_left", "side_left"])
        cut = A.resolve(dict(E_END, through_parts=tp), "end_panel_left", o)
        self.assertEqual(A.gaps(o, cut), [])
        tp = A.tick(o, cut, "cover_panel_left", False)
        self.assertEqual(tp, ["side_left"])
        self.assertEqual(A.gaps(o, ["end_panel_left", "side_left"]), ["cover_panel_left"])

    def test_defaults(self):
        self.assertEqual(A.default_parts("side_left"), ["*"])
        self.assertEqual(A.default_parts("worktop"), [])
        self.assertEqual(A.default_parts("end_panel_right"), [])
        self.assertEqual(A.default_parts("fixed_shelf_1", on_divider=True), [])
        self.assertEqual(A.part_of("Korpus001:side_right"), "side_right")


if __name__ == "__main__":
    unittest.main()
