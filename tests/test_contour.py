"""contour.py (pure) and passing the outline on to the parts list,
cut list, cutting plan and sidecar (D247 step 1)."""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import planner_sidecar as SC
import contour as K
import cutting_plan as SP
import parts_list as TL
import cut_list as ZL

TRAPEZOID = [[0, 0], [550, 0], [550, 600], [0, 720]]       # side under a slope


def _side(**more):
    p = {"label": "Seite Links", "type": "cabinet", "part_id": "side_left",
         "l": 720, "b": 550, "d": 19, "shape": "board",
         "contour": [[0, 0], [720, 0], [600, 550], [0, 550]]}
    p.update(more)
    return p


class TestIn(unittest.TestCase):
    def test_normalize(self):
        # shifted, clockwise, with a double and a straight point
        raw = [(10, 10), (10, 730), (610, 610), (560, 10), (560, 10), (300, 10)]
        k = K.normalize(raw)
        self.assertEqual(k, [[0.0, 0.0], [550.0, 0.0], [600.0, 600.0], [0.0, 720.0]])
        self.assertEqual(k[0], [0.0, 0.0])
        self.assertEqual(len(k), 4)
        self.assertGreater(sum(x0 * y1 - x1 * y0 for (x0, y0), (x1, y1) in zip(k, k[1:] + k[:1])), 0)

    def test_face_and_rect(self):
        self.assertAlmostEqual(K.face(TRAPEZOID), 550 * 600 + 550 * 120 / 2)
        self.assertTrue(K.is_rect([[0, 0], [5, 0], [5, 3], [0, 3]], 5, 3))
        self.assertFalse(K.is_rect(TRAPEZOID))
        self.assertEqual(K.frame_dims(TRAPEZOID), (550, 720))

    def test_swap_and_text(self):
        k, s = K.swap(TRAPEZOID, [{"from": [550, 600], "to": [0, 720], "angle": 45.0}])
        self.assertEqual(K.frame_dims(k), (720, 550))
        self.assertEqual(s[0]["from"], [600, 550])
        self.assertEqual(K.text(TRAPEZOID), "Trapezoid")
        self.assertEqual(K.text(TRAPEZOID, [{"from": [0, 0], "to": [1, 1], "angle": 30.0}]),
                         "Trapezoid, slanted cut 30°")
        self.assertIsNone(K.key(None))


class TestPassOn(unittest.TestCase):
    def test_parts_list_rotates_and_separates(self):
        t = TL.part(_side())
        self.assertEqual((t["length"], t["width"]), (720.0, 550.0))
        self.assertEqual(K.frame_dims(t["contour"]), (720, 550))
        # same dimensions, but rectangular: not the same row
        rect = dict(_side(), contour=None)
        z = TL.merge([TL.part(_side(), "K"), TL.part(rect, "K"), TL.part(_side(), "K")])
        self.assertEqual(sorted(r["count"] for r in z), [1, 2])

    def test_length_across_swaps_the_outline(self):
        # grain across the l axis -> length = b, outline swapped
        t = TL.part(_side(), "K", {"cabinet": "across"})
        self.assertEqual((t["length"], t["width"]), (550.0, 720.0))
        self.assertEqual(K.frame_dims(t["contour"]), (550, 720))

    def test_cut_list_cutting_plan_sidecar(self):
        t = TL.part(_side(), "K")
        a = ZL.sections(TL.merge([t]))
        self.assertEqual(ZL.edge_image(a[0]["rows"][0])["contour"], t["contour"])
        p = SP.plan(a[0], 0, (2800, 2070), 4, 10)
        self.assertEqual(p["boards"][0]["parts"][0]["contour"], t["contour"])
        e = SC.part_entry(t)
        self.assertEqual(e["contour"], t["contour"])
        json.dumps(e)


if __name__ == "__main__":
    unittest.main()


class TestBandAtOutline(unittest.TestCase):
    """User 2026-11-15: the front band lay on the back edge in the picture."""
    CONTOUR = [[0, 0], [720, 0], [600, 550], [0, 550]]   # u = height, v = depth

    def test_next_edge(self):
        # strip at the front (v just below 0), none at the top
        z = K.edges_assign(self.CONTOUR, [("front", (360, -1))])
        self.assertEqual(z, [{"from": [0, 0], "to": [720, 0], "edge": "front"}])
        z = K.edges_assign(self.CONTOUR, [("back", (300, 551))])
        self.assertEqual(z[0]["from"], [600, 550])
        self.assertEqual(K.edges_assign([], [("front", (0, 0))]), [])

    def test_swap(self):
        kk = [{"from": [0, 0], "to": [720, 0], "edge": "front"}]
        self.assertEqual(K.swap_edges(kk), [{"from": [0, 0], "to": [0, 720], "edge": "front"}])

    def _band(self):
        return {"front": {"active": True, "thickness": 2, "kind": "ABS", "decor": "W", "axis": "l"}}

    def test_parts_list_and_image(self):
        p = _side(edges=self._band(),
                   contour_edges=[{"from": [0, 0], "to": [720, 0], "edge": "front"}])
        t = TL.part(p, "K")
        self.assertEqual(t["contour_edges"], [{"from": [0, 0], "to": [720, 0], "band": ("ABS", 2.0, "W")}])
        image = ZL.edge_image(dict(t, nr="A1"))
        self.assertEqual(image["contour_edges"][0]["band"], ("ABS", 2.0, "W"))
        e = SC.part_entry(t)
        self.assertEqual(e["contour_edges"][0]["band"], ["ABS", 2.0, "W"])
        json.dumps(e)

    def test_parts_list_across_swaps_also_the_band(self):
        # length = width of the board (b > l): outline and band are swapped
        p = _side(l=550, b=720, contour=[[0, 0], [550, 0], [550, 600], [0, 720]],
                   edges={"front": {"active": True, "thickness": 2, "kind": "ABS", "decor": "", "axis": "b"}},
                   contour_edges=[{"from": [0, 0], "to": [0, 720], "edge": "front"}])
        t = TL.part(p, "K")
        self.assertNotEqual(t["contour"], p["contour"])
        self.assertEqual(t["contour_edges"][0]["from"], [0, 0])
        self.assertEqual(t["contour_edges"][0]["to"], [720, 0])

    def test_band_differs_same_parts(self):
        a = TL.part(_side(edges=self._band(),
                           contour_edges=[{"from": [0, 0], "to": [720, 0], "edge": "front"}]), "K")
        b = TL.part(_side(edges=self._band(),
                           contour_edges=[{"from": [600, 550], "to": [0, 550], "edge": "front"}]), "K")
        self.assertEqual(len(TL.merge([a, b])), 2)

    def test_without_outline_no_band_at_outline(self):
        t = TL.part(_side(contour=None, edges=self._band(),
                           contour_edges=[{"from": [0, 0], "to": [720, 0], "edge": "front"}]), "K")
        self.assertEqual(t["contour_edges"], [])


class TestDraw(unittest.TestCase):
    TRAPEZOID = [(0, 0), (720, 0), (600, 550), (0, 550)]

    def test_in_outline(self):
        self.assertTrue(K.in_outline(self.TRAPEZOID, 100, 100))
        self.assertFalse(K.in_outline(self.TRAPEZOID, 700, 500))
        self.assertTrue(K.in_outline(self.TRAPEZOID, 720.3, 0))       # at the edge

    def test_hull(self):
        h = K.hull([(0, 0), (2, 0), (1, 1), (2, 2), (0, 2)])
        self.assertEqual(sorted(h), [(0, 0), (0, 2), (2, 0), (2, 2)])

    def test_to_outer_band_front(self):
        # edge 0 is (0,0)->(720,0) = front, 2 mm band
        new = K.to_outer(self.TRAPEZOID, {0: 2.0})
        self.assertEqual([round(c, 3) for c in new[0]], [0.0, -2.0])
        # the slope runs on: at v = -2, u lies a bit above 720
        self.assertAlmostEqual(new[1][1], -2.0)
        self.assertAlmostEqual(new[1][0], 720 + 2 * 120 / 550, places=3)
        self.assertEqual(K.to_outer(self.TRAPEZOID, {}), [tuple(map(float, p)) for p in self.TRAPEZOID])

    def test_corners_angle(self):
        w = dict(K.corners_angle(self.TRAPEZOID))
        self.assertEqual(set(w), {1, 2})
        self.assertAlmostEqual(w[1] + w[2], 180.0, places=1)

    def test_span(self):
        self.assertEqual(K.span(self.TRAPEZOID, 1, 0), (0, 720))
        lo, hi = K.span(self.TRAPEZOID, 1, 550)
        self.assertEqual((lo, hi), (0, 600))
        self.assertIsNone(K.span(self.TRAPEZOID, 1, 600))

    def test_side_from(self):
        self.assertEqual(K.side_from((0, 0), (720, 0), 720, 550), "front")
        self.assertEqual(K.side_from((600, 550), (0, 550), 720, 550), "back")
        self.assertIsNone(K.side_from((720, 0), (600, 550), 720, 550))


class TestCentroid(unittest.TestCase):
    def test_rect(self):
        import contour
        self.assertEqual(contour.centroid([[0, 0], [4, 0], [4, 2], [0, 2]]), (2.0, 1.0))

    def test_trapezoid_deeper_as_middle(self):
        import contour
        # below the middle of the rectangle (5): 26/7, to the right towards the high side
        u, v = contour.centroid([[0, 0], [10, 0], [10, 10], [0, 4]])
        self.assertAlmostEqual(v, 26 / 7)
        self.assertAlmostEqual(u, 40 / 7)
