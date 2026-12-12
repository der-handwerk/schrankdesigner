import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import room as R  # noqa: E402
import wall_items as W  # noqa: E402


def _room():
    r = R.new()
    r["origin"] = [0.0, 0.0]          # wall 1 along +x, 4200 long
    return r


class TestWallItems(unittest.TestCase):
    def test_range(self):
        f = W.new("window", distance=1000, width=1200, height=1000, sill=950)
        self.assertEqual(W.range_(f), (1000, 2200, 950, 1950))
        d = W.new("socket", distance=600, height=1150, width=160)
        self.assertEqual(W.range_(d), (520, 680, 1110, 1190))

    def test_wall_split_takes_with(self):
        r = _room()
        r = W.set_(r, 0, [W.new("window", distance=500), W.new("door", distance=3000)])
        new = R.wall_split(r, 0)
        self.assertEqual([t["kind"] for t in W.at_wall(new, 0)], ["window"])
        door = W.at_wall(new, 1)
        self.assertEqual(door[0]["kind"], "door")
        self.assertAlmostEqual(door[0]["distance"], 3000 - 2100)
        # the wall after it moves on by one
        r2 = W.set_(r, 1, [W.new("water")])
        self.assertTrue(W.at_wall(R.wall_split(r2, 0), 2))

    def test_corner_away_moves(self):
        r = R.wall_split(_room(), 0)          # wall 0 and 1 each 2100 long
        r = W.set_(r, 1, [W.new("socket", distance=300)])
        new = R.corner_remove(r, 0)
        d = W.at_wall(new, 0)
        self.assertEqual(len(d), 1)
        self.assertAlmostEqual(d[0]["distance"], 2400)

    def test_cabinet_before_window_and_socket_behind(self):
        r = W.set_(_room(), 0, [W.new("window", distance=1000, width=1000, sill=900, height=1200),
                                 W.new("socket", distance=300, height=500)])
        # Wall 1 runs along +x, the room lies on the right (y negative): cabinet
        # 600 wide at the wall at x 1200..1800, back against the wall
        high = ("Hoch", [(1200, 0), (1800, 0), (1800, -560), (1200, -560)], 0, 2100)
        under = ("Unter", [(0, 0), (600, 0), (600, -560), (0, -560)], 0, 870)
        warn = W.before_openings(r, [high, under])
        self.assertEqual([w[0] for w in warn], ["Hoch"])
        behind = W.behind_cabinets(r, [high, under])
        self.assertEqual([(d[0], d[2]["kind"]) for d in behind], [("Unter", "socket")])


if __name__ == "__main__":
    unittest.main()


class TestWallItemsMore(unittest.TestCase):
    """User 2026-11-28: several sockets, also below each other (since D527 via
    the size: 5 below each other = 80 x 400); items outside the wall (e.g.
    in the slope) are found."""

    def test_among(self):
        d = W.new("socket", distance=600, height=1150, item_height=400)
        self.assertEqual(W.range_(d), (560, 640, 950, 1350))
        self.assertEqual(W.text(d), "Socket 5-fold")

    def test_outside(self):
        r = _room()
        r["slopes"] = {"1": {"wall_height": 1000.0, "distance": 1000.0, "height_distance": 1600.0}}
        inside = W.new("window", distance=500)
        slope = W.new("window", distance=3000)       # on the right in the slope
        r = W.set_(r, 0, [inside, slope])
        self.assertEqual([t["id"] for _i, t in W.outside(r)], [slope["id"]])


class TestRoomParts(unittest.TestCase):
    """D488: box, pipes, pillar ... and a cabinet that touches them."""

    def test_range_depth(self):
        k = W.new("box", distance=1000, width=400, height=500, bottom=1500, depth=120)
        self.assertEqual(W.range_(k), (1000, 1400, 1500, 2000))
        self.assertEqual(W.depth(k), (0.0, 120))
        rs = W.new("pipe_vertical", distance=200, from_wall=80, diameter=100)
        r = _room()
        self.assertEqual(W.range_(rs, r), (150, 250, 0.0, 2500.0))
        self.assertEqual(W.depth(rs), (30, 130))

    def test_in_away(self):
        r = _room()
        pipe = W.new("pipe_vertical", distance=200, from_wall=80, diameter=100)
        r = W.set_(r, 0, [pipe])
        # cabinet at the back wall (y 0..-560), x 0..600: the pipe stands inside it
        gr = [(0, 0), (600, 0), (600, -560), (0, -560)]
        self.assertEqual([n for n, _i, _t in W.in_away(r, [("K", gr, 0.0, 720.0)])], ["K"])
        gr2 = [(1000, 0), (1600, 0), (1600, -560), (1000, -560)]
        self.assertEqual(W.in_away(r, [("K2", gr2, 0.0, 720.0)]), [])


class TestStepBeamPlinth(unittest.TestCase):
    def test_beam_across_and_along(self):
        r = _room()
        u = W.new("beam_down", distance=1000, width=300)
        q = W.beam_rotate(r, 0, u, "across")
        self.assertEqual((q["from_wall"], q["depth"]), (0.0, 3000))
        l = W.beam_rotate(r, 0, q, "along")
        self.assertEqual((l["distance"], l["width"], l["depth"]), (0.0, 4200, 300))

    def test_skirting_at_door(self):
        r = _room()
        sl = W.new("skirting", distance=0, width=4200)
        r = W.set_(r, 0, [sl, W.new("door", distance=1000, width=900)])
        self.assertEqual(W.pieces(r, 0, sl), [(0, 1000), (1900, 4200)])

    def test_step(self):
        st = W.new("step", height=-100)
        self.assertEqual(W.range_(st)[2:], (-100, 0.0))


class TestRepeatBeforeWall(unittest.TestCase):
    """D494 repeat; beam in the views of the other walls."""

    def test_repeat(self):
        u = W.new("beam_down", distance=500)
        k = W.repeat(u, 3, 800)
        self.assertEqual([t["distance"] for t in k], [1300.0, 2100.0])
        self.assertEqual(len({u["id"]} | {t["id"] for t in k}), 3)

    def test_before_wall(self):
        r = _room()
        u = W.beam_rotate(r, 0, W.new("beam_down", distance=1000, width=300), "across")
        # opposite wall: stands against it; side wall: in front of it
        against = W.before_wall(r, 0, u, 2)
        side = W.before_wall(r, 0, u, 1)
        self.assertIsNotNone(against)
        self.assertLess(against[4], 1.0)
        self.assertGreater(side[4], 100.0)
        self.assertAlmostEqual(side[1] - side[0], 3000, delta=1)


class TestSkewedBeam(unittest.TestCase):
    """D496: distance at the other end, measured from the same side."""

    def test_offset_and_floor_plan(self):
        r = _room()
        u = W.beam_rotate(r, 0, W.new("beam_down", distance=1000, width=300), "across")
        self.assertEqual(W.offset(u), 0.0)
        s_ = dict(u, distance2=u["distance"] + 600)
        self.assertEqual(W.offset(s_), 600.0)
        poly = W.floor_plan(r, 0, s_)[0]
        # corners at the other end offset by 600 along the wall
        a0 = W.on_wall(r, 0, *poly[0])
        a3 = W.on_wall(r, 0, *poly[3])
        self.assertAlmostEqual(a3[0] - a0[0], 600.0, delta=0.5)
        # turned along: straight again
        self.assertNotIn("distance2", W.beam_rotate(r, 0, s_, "along"))
        # row: both ends move along
        k = W.repeat(s_, 2, 800)[0]
        self.assertEqual(k["distance2"] - k["distance"], 600.0)

    def test_in_away_skewed(self):
        r = _room()
        u = W.beam_rotate(r, 0, W.new("beam_down", distance=200, width=300), "across")
        u = dict(u, distance2=3000.0, height=2400.0)        # hangs down to 100
        r = W.set_(r, 0, [u])
        # cabinet close to the other end, the beam is there (s around 3000)
        gr = [W.world(r, 0, s_, 0.0, d_)[:2] for s_, d_ in ((2900, 2500), (3300, 2500), (3300, 2900), (2900, 2900))]
        self.assertTrue(W.in_away(r, [("K", gr, 0.0, 720.0)]))
        # at the start of the wall (s around 300) the beam is no longer there
        gr2 = [W.world(r, 0, s_, 0.0, d_)[:2] for s_, d_ in ((150, 2500), (450, 2500), (450, 2900), (150, 2900))]
        self.assertFalse(W.in_away(r, [("K", gr2, 0.0, 720.0)]))


class TestBeamSlopePipe(unittest.TestCase):
    """User 2026-11-29: beam follows the slope; pipe in front of the wall."""

    def test_beam_under_slope(self):
        r = _room()
        r["slopes"] = {"1": dict(R.SLOPE_STANDARD)}
        # across from wall 0: does it run under the slope of wall 1? Wall 0 has
        # wall 1 as a neighbour; a beam along wall 1 lies completely below it
        u = W.beam_rotate(r, 1, W.new("beam_down", width=300, height=300), "along")
        dh = float(r["ceiling_height"])
        # default: at the flat ceiling (the slope cuts it off)
        self.assertEqual(W.beam_z(r, 1, u), (dh - 300.0, dh))
        self.assertEqual(W.new("beam_down")["width"], 150.0)
        u = dict(u, top="slope")
        to, zo = W.beam_z(r, 1, u)
        self.assertLess(zo, dh)
        self.assertAlmostEqual(zo - to, 300.0, delta=dh)
        # without a slope: flat under the ceiling
        r2 = _room()
        u2 = W.beam_rotate(r2, 1, W.new("beam_down", width=300, height=300), "along")
        self.assertEqual(W.beam_z(r2, 1, u2), (dh - 300.0, dh))

    def test_hull(self):
        h = W._hull([(0, 0), (2, 0), (2, 1), (0, 1), (1, 0.5)])
        self.assertEqual(len(h), 4)

    def test_pipe_before_the_wall(self):
        t = W.new("pipe_horizontal", from_wall=80)
        self.assertEqual(W.depth(t), (80.0, 102.0))
        self.assertEqual(W.new("pipe_horizontal")["diameter"], 22.0)


class TestOnlySlope(unittest.TestCase):
    def test_only_under_the_slope(self):
        r = _room()
        r["slopes"] = {"1": dict(R.SLOPE_STANDARD)}
        u = W.beam_rotate(r, 1, W.new("beam_down", height=150), "across")
        u = dict(u, top="slope_only")
        self.assertTrue(W.follows_slope(u) and W.only_slope(u))
        to, zo = W.beam_z(r, 1, u)
        self.assertLess(zo, float(r["ceiling_height"]))
        # in the view of the neighbouring wall only sections under the slope
        all_ = W.outline_before(r, 1, dict(u, top="slope"), 0)
        only = W.outline_before(r, 1, u, 0)
        self.assertLess(len(only), len(all_))
        self.assertGreater(len(only), 0)


class TestMeasuredSides(unittest.TestCase):
    """D521-D529 (user 2026-11-29): three values per direction, two measured,
    the third follows; the helper values (distance from the left, ...) from them."""

    def _r(self, *parts):
        return W.set_(_room(), 0, list(parts))

    def test_without_dims_like_so_far(self):
        f = W.new("window", distance=900, width=1200)
        r = self._r(f)
        self.assertEqual(sorted(W.measured(f, "x")), ["left", "width"])
        self.assertEqual(sorted(W.measured(f, "z")), ["floor", "height"])
        # Socket: on the first typing the position drops out, the size stays
        self.assertEqual(W.measured(W.new("socket"), "x"), ["left", "width"])
        self.assertIs(W.match(r), r)
        d = W.three(r, 0, f, "x")
        self.assertAlmostEqual(d["right"], 4200 - 2100)

    def test_window_left_and_right(self):
        f = W.new("window", distance=900, width=1200)
        r = self._r(f)
        f2, warn = W.dim_set(r, 0, f, "x", "right", 1500)
        self.assertIsNone(warn)                  # left/width only defaults: no warning
        # left and width typed, then right: 900 + 1200 + 1500 = 3600, wall 4200
        g, _w = W.dim_set(r, 0, f, "x", "left", 900)
        g, _w = W.dim_set(r, 0, g, "x", "width", 1200)
        _g, warn = W.dim_set(r, 0, g, "x", "right", 1500)
        self.assertAlmostEqual(warn["difference"], -600)
        self.assertEqual(W.measured(f2, "x"), ["left", "right"])
        self.assertEqual(f2["size"]["x"][0], ["left", 900.0, 0])      # only kept, not typed
        self.assertAlmostEqual(f2["distance"], 900)
        self.assertAlmostEqual(f2["width"], 4200 - 900 - 1500)
        # the wall gets longer: left and right stay, the width grows
        r2 = W.set_(r, 0, [f2])
        r2 = dict(r2, lengths=[4300.0] + list(r2["lengths"][1:]))
        f3 = W.at_wall(W.match(r2), 0)[0]
        self.assertAlmostEqual(f3["distance"], 900)
        self.assertAlmostEqual(f3["width"], 4300 - 900 - 1500)

    def test_kept_standard_warns_not(self):
        # right typed (left only kept as default), then width: no warning,
        # left was never typed (user 2026-11-29)
        f = W.new("window", distance=900, width=1200)
        r = self._r(f)
        f2, _w = W.dim_set(r, 0, f, "x", "right", 1500)
        _f3, warn = W.dim_set(r, 0, f2, "x", "width", 1300)
        self.assertIsNone(warn)

    def test_third_value_fits_no_warning(self):
        f = W.new("window", distance=900, width=1200)
        r = self._r(f)
        _f2, warn = W.dim_set(r, 0, f, "x", "right", 2102)
        self.assertIsNone(warn)                  # 2 mm below 5 mm (D528)

    def test_door_from_the_ceiling(self):
        t = W.new("door", distance=300, height=2000)
        r = self._r(t)
        self.assertEqual(W.measured(t, "z"), ["floor", "height"])
        t2, _w = W.dim_set(r, 0, t, "z", "ceiling", 480)
        self.assertEqual(W.measured(t2, "z"), ["floor", "ceiling"])
        self.assertAlmostEqual(t2["height"], float(r["ceiling_height"]) - 480)
        # room higher: the distance to the ceiling stays
        r2 = dict(W.set_(r, 0, [t2]), ceiling_height=2600.0)
        self.assertAlmostEqual(W.at_wall(W.match(r2), 0)[0]["height"], 2600 - 480)
        # floor is fixed
        t3, _w = W.dim_set(r, 0, t2, "z", "floor", 50)
        self.assertEqual(t3, t2)

    def test_socket_edge_under_slope(self):
        r = _room()
        r["slopes"] = {"0": {"wall_height": 1000.0, "distance": 1000.0, "height_distance": 1600.0}}
        d = W.new("socket", distance=600, height=500, width=160)
        r = W.set_(r, 0, [d])
        # from the right corner to the right edge 3000 -> middle at 4200-3000-80
        d2, _w = W.dim_set(r, 0, d, "x", "right", 3000)
        self.assertAlmostEqual(d2["distance"], 4200 - 3000 - 80)
        # top edge 300 below the slope (at wall 0 the ceiling is 1000 there)
        d3, _w = W.dim_set(r, 0, d2, "z", "ceiling", 300)
        self.assertAlmostEqual(d3["height"] + 40, 1000 - 300)

    def test_drag_drags_dims_to(self):
        f = W.new("window", distance=900, width=1200)
        r = self._r(f)
        f2, _w = W.dim_set(r, 0, f, "x", "right", 1500)
        dragged = dict(f2, distance=1000.0)
        f3 = W.follow(r, 0, dragged)
        self.assertEqual([e[0] for e in f3["size"]["x"]], ["left", "right"])
        w = {e[0]: e[1] for e in f3["size"]["x"]}
        self.assertAlmostEqual(w["left"], 1000)
        self.assertAlmostEqual(w["right"], 4200 - 1000 - (4200 - 900 - 1500))
        self.assertEqual(f3["size"]["x"][0][2:], [0])                  # feature stays

    def test_frame(self):
        self.assertEqual(W.frame(W.new("socket", width=240)), (3, 1))
        self.assertEqual(W.frame(W.new("switch", width=160, item_height=240)), (2, 3))
        self.assertEqual(W.text(W.new("socket", width=240)), "Socket 3-fold")
