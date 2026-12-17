"""room.py: floor plan, slopes per wall, ceiling above a cabinet."""
import math
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import room as R


class _Doc:
    def __init__(self):
        self.Meta = {}


def _near(test, a, b, tol=1e-6):
    test.assertEqual(len(a), len(b))
    for p, q in zip(a, b):
        test.assertAlmostEqual(p[0], q[0], delta=tol)
        test.assertAlmostEqual(p[1], q[1], delta=tol)


def _room(**kw):
    r = R.new()
    r["origin"] = [0.0, 0.0]
    r.update(kw)
    return r


class TestFloorPlan(unittest.TestCase):
    def test_rect_room_right(self):
        r = _room()
        _near(self, R.corners(r), [(0, 0), (4200, 0), (4200, -3000), (0, -3000)])
        self.assertAlmostEqual(R.wall_length(r, 3), 3000)
        for w in R.inner_angle(r):
            self.assertAlmostEqual(w, 90.0)
        self.assertEqual(R.error(r), "")
        # back wall: the normal points forwards (-y) into the room
        _a, u, n = R.wall_normal(r, 0)
        self.assertEqual((round(u[0]), round(u[1])), (1, 0))
        self.assertEqual((round(n[0]), round(n[1])), (0, -1))

    def test_rect_opposite_follows(self):
        r = R.set_length(_room(), 0, 5000)
        self.assertEqual(r["lengths"], [5000.0, 3000.0, 5000.0])
        r = R.set_angle(r, 1, 80)
        r = R.set_length(r, 0, 5200)
        self.assertEqual(r["lengths"][2], 5000.0)     # no longer a rectangle

    def test_slope_wall(self):
        r = R.set_angle(_room(), 2, 100)
        self.assertEqual(R.error(r), "")
        w = R.inner_angle(r)
        self.assertAlmostEqual(w[2], 100.0)
        self.assertAlmostEqual(sum(w), 360.0)

    def test_error(self):
        self.assertIn("short", R.error(_room(lengths=[4200.0, 3000.0, 4200.0, 2990.0], angle=[90.0, 90.0, 90.0])))
        r = _room(angle=[270.0, 90.0])
        self.assertNotEqual(R.error(r), "")

    def test_split_and_remove(self):
        r = _room(slopes={"1": dict(R.SLOPE_STANDARD)})
        t = R.wall_split(r, 1)
        self.assertEqual(R.count(t), 5)
        _near(self, R.corners(t), [(0, 0), (4200, 0), (4200, -1500), (4200, -3000), (0, -3000)], 1e-3)
        self.assertEqual(sorted(t["slopes"]), ["1", "2"])
        z = R.corner_remove(t, 1)
        _near(self, R.corners(z), R.corners(r), 1e-3)
        self.assertEqual(sorted(z["slopes"]), ["1"])
        # split the last wall
        t3 = R.wall_split(r, 3)
        _near(self, R.corners(t3), [(0, 0), (4200, 0), (4200, -3000), (0, -3000), (0, -1500)], 1e-3)
        # remove corner 1: wall 3 + wall 0 become one (the last)
        e1 = R.corner_remove(dict(t3, slopes={"0": dict(R.SLOPE_STANDARD)}), 4)
        self.assertEqual(R.count(e1), 4)
        _near(self, R.corners(e1), [(4200, 0), (4200, -3000), (0, -3000), (0, -1500)], 1e-3)
        self.assertEqual(sorted(e1["slopes"]), ["3"])
        # triangle: no more corners can be removed
        three = _room(lengths=[3000.0, 3000.0], angle=[60.0])
        self.assertEqual(R.count(R.corner_remove(three, 0)), 3)

    def test_save(self):
        doc = _Doc()
        self.assertFalse(R.present(R.read(doc)))
        R.write(doc, _room(ceiling_height=2400.0))
        self.assertTrue(R.present(R.read(doc)))
        self.assertEqual(R.read(doc)["ceiling_height"], 2400.0)
        R.delete(doc)
        self.assertFalse(R.present(R.read(doc)))


class TestIsOpen(unittest.TestCase):
    """Open walls (D538, user 2026-11-30)."""

    def test_corner(self):
        r = _room()
        r = R.set_open(R.set_open(r, 2, True), 3, True)
        self.assertEqual(r["open"], [2, 3])
        self.assertTrue(R.is_open(r, 3) and not R.is_open(r, 0))
        w = R.wall_faces(r)
        self.assertEqual(len(w), 4)
        self.assertIsNone(w[2])
        self.assertIsNotNone(w[0])
        self.assertEqual(R.error(r), "")
        r = R.set_open(r, 2, False)
        self.assertEqual(r["open"], [3])

    def test_is_open_takes_wall_items(self):
        r = _room(slopes={"1": dict(R.SLOPE_STANDARD)},
                  wall_items={"1": [{"id": "a", "kind": "window"}, {"id": "b", "kind": "pillar"}],
                             "0": [{"id": "c", "kind": "socket"}]})
        r = R.set_open(r, 1, True)
        self.assertEqual(r["slopes"], {})
        self.assertEqual([t["id"] for t in r["wall_items"]["1"]], ["b"])
        self.assertEqual([t["id"] for t in r["wall_items"]["0"]], ["c"])

    def test_split_and_corner_away(self):
        r = R.set_open(_room(), 1, True)
        r2 = R.wall_split(r, 1)
        self.assertEqual(r2["open"], [1, 2])
        r3 = R.wall_split(r, 0)
        self.assertEqual(r3["open"], [2])
        # corner between the two halves removed: one open wall again
        r4 = R.corner_remove(r2, 1)
        self.assertEqual(r4["open"], [1])
        self.assertEqual(R.count(r4), 4)

    def test_offset(self):
        r = R.set_open(_room(), 3, True)
        r2, numbers = R.wall_offset(r, 0, 200.0)
        self.assertEqual(r2["open"], [numbers[3]])

    def test_standard_without(self):
        self.assertEqual(R.new()["open"], [])
        self.assertFalse(R.is_open(R.new(), 0))


class TestCeiling(unittest.TestCase):
    def test_slope_at_back_panel(self):
        r = _room(slopes={"0": {"wall_height": 1000.0, "distance": 1000.0, "height_distance": 1600.0}})
        self.assertEqual(R.incline_grad(r["slopes"]["0"]), 31.0)
        self.assertAlmostEqual(R.ceiling_at(r, 100, -500), 1300.0)
        self.assertAlmostEqual(R.ceiling_at(r, 100, -2900), 2500.0)   # flat ceiling
        self.assertAlmostEqual(R.strip_depth(r, 0), 2500.0)
        # cabinet 600 wide, 560 deep, back against the wall (back as before)
        d = R.ceiling_for(r, (500.0, -560.0, 0.0), (1, 0), (0, 1), 600, 560)
        self.assertEqual(d["kind"], "back")
        self.assertAlmostEqual(d["c0"], 1000 + 0.6 * 560)
        self.assertAlmostEqual(d["gy"], -0.6)

    def test_slope_left_like_earlier(self):
        r = _room(slopes={"3": {"wall_height": 1000.0, "distance": 1000.0, "height_distance": 1600.0}})
        d = R.ceiling_for(r, (200.0, -560.0, 100.0), (1, 0), (0, 1), 600, 560)
        self.assertEqual(d["kind"], "sideways")
        self.assertAlmostEqual(d["c0"], 1000 + 0.6 * 200 - 100)
        self.assertAlmostEqual(d["gx"], 0.6)
        # rotated cabinet (90 degrees): local x runs along world -y
        # with the back to the left wall: local x = world +y, y = world -x
        d2 = R.ceiling_for(r, (560.0, -1500.0, 0.0), (0, 1), (-1, 0), 600, 560)
        self.assertEqual(d2["kind"], "back")
        self.assertAlmostEqual(d2["gy"], -0.6)
        self.assertAlmostEqual(d2["c0"], 1000 + 0.6 * 560)
        # facing the left wall: not possible
        d3 = R.ceiling_for(r, (600.0, -100.0, 0.0), (0, -1), (1, 0), 600, 560)
        self.assertEqual(d3["kind"], "front")

    def test_flat_and_clearance(self):
        r = _room(clearance=10.0, lengths=[4200.0, 4000.0, 4200.0],
                  slopes={"0": {"wall_height": 1000.0, "distance": 1000.0, "height_distance": 1600.0}})
        d = R.ceiling_for(r, (500.0, -3900.0, 0.0), (1, 0), (0, 1), 600, 560)
        self.assertEqual(d["kind"], "flat")
        self.assertAlmostEqual(d["c0"], 2490.0)
        # without a slope: flat
        d = R.ceiling_for(_room(), (0.0, -560.0, 0.0), (1, 0), (0, 1), 600, 560)
        self.assertEqual(d["kind"], "flat")
        self.assertIsNone(R.ceiling_for(R.new(), (0, 0, 0), (1, 0), (0, 1), 600, 560))

    def test_to_front_works_not(self):
        # slope at the front wall (wall 2), cabinet with its back to the back wall
        r = _room(slopes={"2": {"wall_height": 1000.0, "distance": 1000.0, "height_distance": 1600.0}})
        d = R.ceiling_for(r, (500.0, -2600.0, 0.0), (1, 0), (0, 1), 600, 560)
        self.assertEqual(d["kind"], "front")

    def test_incline_set(self):
        s = R.with_incline(dict(R.SLOPE_STANDARD), 45)
        self.assertAlmostEqual(s["height_distance"], 2000.0)

    def test_room_around_cabinets(self):
        r = R.room_around([(100.0, 700.0, 0.0, 560.0), (700.0, 1300.0, 0.0, 560.0)])
        self.assertEqual(r["origin"], [100.0, 560.0])
        self.assertEqual(r["lengths"][0], 4200.0)
        r = R.room_around([(0.0, 5000.0, 0.0, 560.0)])
        self.assertEqual(r["lengths"], [5600.0, 3000.0, 5600.0])
        self.assertEqual(R.room_around([])["origin"], [0.0, 560.0])


class TestViews(unittest.TestCase):
    def test_assignment_and_cut(self):
        r = _room(slopes={"0": dict(R.SLOPE_STANDARD), "3": dict(R.SLOPE_STANDARD)})
        self.assertEqual([R.view_from(r, i) for i in range(4)], ["side", "front", "side", "front"])
        for (v, b, m), expected in ((R.cut(r, "front"), (0.0, 4200.0, -1500.0)),
                                (R.cut(r, "side"), (-3000.0, 0.0, 2100.0))):
            for is_, s_ in zip((v, b, m), expected):
                self.assertAlmostEqual(is_, s_, places=6)
        self.assertAlmostEqual(R.wall_place(r, 3, "front"), 0.0)
        self.assertAlmostEqual(R.wall_place(r, 1, "front"), 4200.0)
        self.assertAlmostEqual(R.wall_place(r, 0, "side"), 0.0)

    def test_profile_only_own_slopes(self):
        r = _room(slopes={"0": dict(R.SLOPE_STANDARD), "3": dict(R.SLOPE_STANDARD)})
        pv = dict(R.profile(r, "front"))
        self.assertAlmostEqual(pv[0.0], 1000.0)                 # left wall
        self.assertAlmostEqual(pv[2500.0], 2500.0)              # exact kink
        self.assertAlmostEqual(R.ceiling_in_view(r, "front", 1000.0), 1600.0)
        # the back wall slope does not count in front, it does in side
        self.assertAlmostEqual(R.ceiling_in_view(r, "front", 4000.0), 2500.0)
        self.assertAlmostEqual(R.ceiling_in_view(r, "side", -500.0), 1300.0)
        self.assertAlmostEqual(R.distance_in_view(r, 3, "front", 1000), 1000.0)
        self.assertAlmostEqual(R.distance_in_view(r, 0, "side", 1000), -1000.0)


class TestKink(unittest.TestCase):
    S = {"wall_height": 1000.0, "distance": 1000.0, "height_distance": 1600.0}

    def test_half_under_the_slope(self):
        # flat ceiling 1200: the back wall slope meets it 333 mm in front of the wall
        r = _room(ceiling_height=1200.0, slopes={"0": dict(self.S)})
        d = R.ceiling_for(r, (500.0, -560.0, 0.0), (1, 0), (0, 1), 600, 560)
        self.assertEqual(d["kind"], "back")
        self.assertAlmostEqual(d["kink"], 1200.0)
        # completely under the slope: no kink
        r2 = _room(slopes={"0": dict(self.S)})
        self.assertIsNone(R.ceiling_for(r2, (500.0, -560.0, 0.0), (1, 0), (0, 1), 600, 560)["kink"])

    def test_two_slopes_cross(self):
        r = _room(slopes={"0": dict(self.S), "3": dict(self.S)})
        # in the back left corner: both slopes above the cabinet
        d = R.ceiling_for(r, (0.0, -560.0, 0.0), (1, 0), (0, 1), 600, 560)
        self.assertEqual(d["crosses"], [0, 3])
        d = R.ceiling_for(r, (2000.0, -560.0, 0.0), (1, 0), (0, 1), 600, 560)
        self.assertEqual(d["crosses"], [])


class Test3D(unittest.TestCase):
    S = {"wall_height": 1000.0, "distance": 1000.0, "height_distance": 1600.0}

    def test_ceiling_pieces(self):
        r = _room(slopes={"3": dict(self.S)})
        st = R.ceilings_faces(r)
        self.assertEqual(len(st), 2)
        face = sum(abs(R._face([(x, y) for x, y, _z in p])) for p in st)
        self.assertAlmostEqual(face, 4200 * 3000, delta=1.0)
        for p in st:
            for x, y, z in p:
                self.assertAlmostEqual(z, R.ceiling_at(r, x, y), places=6)
        self.assertEqual(R.ceilings_faces(R.new()), [])

    def test_walls(self):
        r = _room(slopes={"3": dict(self.S)})
        w = R.wall_faces(r)
        self.assertEqual(len(w), 4)
        # left wall (W4): 1000 everywhere at the top
        self.assertTrue(all(abs(z - 1000.0) < 1e-6 for _x, _y, z in w[3][2:]))
        # back wall: kink at 2500 mm (the slope meets the flat ceiling)
        xs = sorted(round(x, 3) for x, _y, z in w[0][2:])
        self.assertIn(2500.0, xs)
        top = {round(x, 3): z for x, _y, z in w[0][2:]}
        self.assertAlmostEqual(top[0.0], 1000.0)
        self.assertAlmostEqual(top[4200.0], 2500.0)

    def test_two_slopes(self):
        r = _room(slopes={"0": dict(self.S), "3": dict(self.S)})
        st = R.ceilings_faces(r)
        self.assertEqual(len(st), 3)
        face = sum(abs(R._face([(x, y) for x, y, _z in p])) for p in st)
        self.assertAlmostEqual(face, 4200 * 3000, delta=1.0)


class TestAtWall(unittest.TestCase):
    def test_back_panel_and_right_wall(self):
        r = _room()
        x, y, d = R.location_at_wall(r, 0, 300, 560)
        self.assertAlmostEqual(x, 300.0)
        self.assertAlmostEqual(y, -560.0)
        self.assertAlmostEqual(d, 0.0)
        # right wall: runs forwards (-y), the cabinet faces left
        x, y, d = R.location_at_wall(r, 1, 500, 560)
        self.assertAlmostEqual(x, 4200.0 - 560.0)
        self.assertAlmostEqual(y, -500.0)
        self.assertAlmostEqual(d, -90.0)

    def test_slope_wall(self):
        r = R.set_angle(_room(), 1, 100)
        x, y, d = R.location_at_wall(r, 1, 0, 560)
        a, u, n = R.wall_normal(r, 1)
        self.assertAlmostEqual(d, math.degrees(math.atan2(u[1], u[0])))
        # the back lies on the wall
        self.assertAlmostEqual((x - n[0] * 560 - a[0]) * n[0] + (y - n[1] * 560 - a[1]) * n[1], 0.0)


if __name__ == "__main__":
    unittest.main()


class TestWallNames(unittest.TestCase):
    """D292 a: names by the position in the room."""

    def _r(self):
        r = R.new()
        r["origin"] = [0.0, 560.0]
        return r

    def test_rect(self):
        r = self._r()
        self.assertEqual([R.wall_name(r, i) for i in range(4)], ["Back", "Right", "Front", "Left"])

    def test_rotated_and_sloped(self):
        r = self._r()
        r["rotation"] = 90.0
        self.assertEqual([R.wall_name(r, i) for i in range(4)], ["Back", "Right", "Front", "Left"])
        r = R.set_angle(self._r(), 1, 100)
        self.assertEqual(R.wall_name(r, 1), "Right")

    def test_split_numbered(self):
        r = R.wall_split(self._r(), 0)
        self.assertEqual([R.wall_name(r, i) for i in range(2)], ["Back 1", "Back 2"])

    def test_location_from_right(self):
        r = self._r()
        x, y, g = R.location_at_wall(r, 0, 300, 560, 600, True)
        self.assertAlmostEqual(x, 4200 - 300 - 600)
        self.assertAlmostEqual(y, 0.0)


class TestWallOffset(unittest.TestCase):
    """Niche: split a wall, offset one piece (user 2026-11-17)."""

    def _r(self):
        r = R.new()
        r["origin"] = [0.0, 560.0]
        return r

    def test_niche_to_split(self):
        r = R.wall_split(self._r(), 0)          # back 0..2100, 2100..4200
        r2, nr = R.wall_offset(r, 1, 300)     # right piece 300 towards the back
        self.assertEqual(R.count(r2), 6)     # back right corner moves along
        self.assertFalse(R.error(r2))
        e = R.corners(r2)
        self.assertIn((2100.0, 860.0), [(round(x, 3), round(y, 3)) for x, y in e])
        self.assertIn((4200.0, 860.0), [(round(x, 3), round(y, 3)) for x, y in e])
        # the old wall 1 is now the one between the new corners
        a, b = R.walls(r2)[nr[1]]
        self.assertAlmostEqual(a[1], 860.0)
        self.assertAlmostEqual(b[1], 860.0)

    def test_split_at(self):
        # 1000 from the left corner; the window behind it moves to the new wall
        import wall_items as W
        r = W.set_(self._r(), 0, [dict(W.new("window"), distance=1500.0)])
        t = R.wall_split(r, 0, 1000)
        self.assertAlmostEqual(R.wall_length(t, 0), 1000.0)
        self.assertAlmostEqual(R.wall_length(t, 1), 3200.0)
        self.assertEqual(W.at_wall(t, 0), [])
        self.assertAlmostEqual(W.at_wall(t, 1)[0]["distance"], 500.0)

    def test_niche_back(self):
        # pushed out and back: the cross walls are gone, only the corners stay
        r = R.wall_split(R.wall_split(self._r(), 0, 1000), 1, 900)
        t, nr = R.wall_offset(r, 1, 300)
        self.assertEqual((R.count(t), R.error(t)), (8, ""))
        self.assertEqual([round(v) for v in R.offset_level(t, nr[1])], [-300, -300])
        z, nz = R.wall_offset(t, nr[1], -300)
        self.assertEqual((R.count(z), R.error(z)), (6, ""))
        self.assertAlmostEqual(R.wall_length(z, nz[nr[1]]), 900.0)
        for a, b in zip(R.corners(z), R.corners(r)):
            self.assertAlmostEqual(a[0], b[0], 2)
            self.assertAlmostEqual(a[1], b[1], 2)

    def test_into_the_room(self):
        t, _nr = R.wall_offset(self._r(), 0, -400)
        self.assertEqual(R.error(t), "")
        self.assertAlmostEqual(R.wall_length(t, 1), 2600.0)
        # past the opposite wall: refused
        self.assertNotEqual(R.error(R.wall_offset(self._r(), 0, -3500)[0]), "")

    def test_whole_wall_push(self):
        r2, nr = R.wall_offset(self._r(), 1, 200)   # right 200 outwards
        self.assertEqual(R.count(r2), 4)
        self.assertAlmostEqual(R.wall_length(r2, 0), 4400.0)
        self.assertEqual(nr, {0: 0, 1: 1, 2: 2, 3: 3})

    def test_slope_moves_with(self):
        r = R.wall_split(self._r(), 0)
        r["slopes"] = {"1": dict(R.SLOPE_STANDARD)}
        r2, nr = R.wall_offset(r, 1, 300)
        self.assertEqual(list(r2["slopes"]), [str(nr[1])])


class TestIsland(unittest.TestCase):
    """Kitchen island: away from the wall, also turned around (user 2026-11-19)."""

    def _r(self):
        r = R.new()
        r["origin"] = [0.0, 560.0]
        return r

    def test_from_the_wall(self):
        x, y, g = R.location_at_wall(self._r(), 0, 1000, 560, 600, False, 1500)
        self.assertAlmostEqual(x, 1000)
        self.assertAlmostEqual(y, 560 - 1500 - 560)
        self.assertAlmostEqual(g, 0)

    def test_rotated(self):
        x, y, g = R.location_at_wall(self._r(), 0, 1000, 560, 600, False, 940, True)
        # origin = front left of the rotated cabinet: seen on the right at the wall
        self.assertAlmostEqual(x, 1600)
        self.assertAlmostEqual(y, 560 - 940)
        self.assertAlmostEqual(g, 180)



class TestWallView(unittest.TestCase):
    """View of a wall from inside the room (D481)."""

    def _r(self):
        r = R.new()
        r["origin"] = [0.0, 0.0]
        return r

    def test_outline_with_slope_the_neighbours(self):
        r = self._r()
        # Slope at wall 4 (left): in the view of the back the ceiling rises
        # from the left
        r["slopes"] = {"3": {"wall_height": 1000.0, "distance": 1000.0, "height_distance": 2000.0}}
        u = R.wall_outline(r, 0)
        self.assertEqual(u[:2], [(0.0, 0.0), (4200.0, 0.0)])
        top = dict((round(s), round(z)) for s, z in u[2:])
        self.assertEqual(top[0], 1000)
        self.assertEqual(top[4200], 2500)

    def test_view_top_own_slope(self):
        r = self._r()
        r["slopes"] = {"0": {"wall_height": 1000.0, "distance": 1000.0, "height_distance": 2000.0}}
        # at the wall only the knee wall, the flat ceiling behind it is visible
        self.assertEqual(round(R.wall_outline(r, 0)[2][1]), 1000)
        self.assertTrue(all(abs(z - 2500.0) < 1e-6 for _s, z in R.view_top(r, 0)))

    def test_neighbour_location(self):
        r = self._r()
        self.assertEqual(R.neighbour_location(r, 0, 3), (0.0, 1.0, 1.0))
        s, in_, c = R.neighbour_location(r, 0, 1)
        self.assertAlmostEqual(s, 4200.0)
        self.assertEqual(in_, -1.0)
        self.assertAlmostEqual(c, 1.0)
        self.assertIsNone(R.neighbour_location(r, 0, 2))
