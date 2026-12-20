"""Click in 3D -> wall, place, choose, numbers (room_details_3d, user 2026-12-19)."""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import room as R                     # noqa: E402
import wall_items as WI              # noqa: E402
import room_details_3d as D          # noqa: E402


def _room():
    # 4200 x 3000, back wall 0 at y = 3000, front wall 2 at y = 0
    return R.start_shape(R.room_around([(0, 0, 4000, 3000)], 600), "rectangle")


class Details3D(unittest.TestCase):

    def test_click_from_the_front_goes_through_to_the_back_wall(self):
        r = _room()
        # camera in front of the room (outside), looking at +y
        hit = D.hit_wall(r, (1000.0, -5000.0, 1200.0), (0.0, 1.0, 0.0))
        self.assertEqual(hit[0], 0)                       # back wall, not the front wall
        self.assertAlmostEqual(hit[1], 1000.0, 3)         # along wall 0 from its left end
        self.assertAlmostEqual(hit[2], 1200.0, 3)

    def test_above_the_ceiling_or_open_wall_no_hit(self):
        r = _room()
        self.assertIsNone(D.hit_wall(r, (1000.0, -5000.0, 2600.0), (0.0, 1.0, 0.0)))
        r2 = dict(r, open=[0])
        self.assertIsNone(D.hit_wall(r2, (1000.0, -5000.0, 1200.0), (0.0, 1.0, 0.0)))

    def test_place_choose_move_type(self):
        r = _room()
        r, t = D.place(r, "socket", 0, 1234.0, 1148.0)
        self.assertEqual((t["distance"], t["height"]), (1230.0, 1150.0))   # middle, 10 mm
        # the camera looks at the back wall from the front, through the room
        def ray_at(s_, z_):
            return (s_, -5000.0, z_), (0.0, 1.0, 0.0)
        self.assertEqual(D.pick(r, *ray_at(1240.0, 1160.0)), t["id"])
        # a switch at the same spot, higher: both stay apart
        r, s = D.place(r, "switch", 0, 1234.0, 1450.0)
        self.assertEqual(D.pick(r, *ray_at(1234.0, 1450.0)), s["id"])
        self.assertEqual(D.pick(r, *ray_at(1234.0, 1150.0)), t["id"])
        # window: the click is its middle
        r, w = D.place(r, "window", 0, 3000.0, 1500.0)
        self.assertEqual((w["distance"], w["sill"]), (2500.0, 900.0))
        # exact value typed: 1000 from the left edge of the window
        r, warning = D.dim(r, w["id"], "x", "left", 1000.0)
        self.assertIsNone(warning)
        self.assertEqual(WI.range_(D.find(r, w["id"])[1], r)[0], 1000.0)
        r = D.remove(r, w["id"])
        self.assertEqual(D.find(r, w["id"]), (None, None))

    def test_dims_like_the_wall_view(self):
        r = _room()
        r, t = D.place(r, "window", 0, 1500.0, 1500.0)
        d = {(e[0], e[1]): e for e in D.dims(r, 0, t)}
        self.assertEqual(sorted(d), [("x", "left"), ("x", "right"), ("x", "width"),
                                     ("z", "ceiling"), ("z", "floor"), ("z", "height")])
        self.assertEqual(d[("x", "left")][2], 1000.0)
        self.assertEqual(d[("x", "right")][2], 4200.0 - 2000.0)
        self.assertEqual(d[("z", "floor")][2], 900.0)
        r, door = D.place(r, "door", 0, 3500.0, 1000.0)
        self.assertNotIn(("z", "floor"), {(e[0], e[1]) for e in D.dims(r, 0, door)})

    def test_look_at_wall(self):
        r = _room()
        for i in range(4):
            x, y, z = D.look_at(r, i)
            _a, u, n = R.wall_normal(r, i)
            # right-handed, up stays up, looking at the wall from inside
            cross = (x[1] * y[2] - x[2] * y[1], x[2] * y[0] - x[0] * y[2], x[0] * y[1] - x[1] * y[0])
            for k in range(3):
                self.assertAlmostEqual(cross[k], z[k], 6)
            self.assertGreater(y[2], 0.9)
            self.assertGreater(-(z[0] * -n[0] + z[1] * -n[1]), 0.9)
            self.assertAlmostEqual(x[0] * u[0] + x[1] * u[1], 1.0, 6)   # left of the wall stays left

    def test_number_zone(self):
        labels = [("x", "left", 0, "wall", 500.0, 1000.0, "500"), ("x", "width", 0, "wall", 500.0, 1300.0, "1000"),
                  ("d", "from_wall", 0, "floor", 800.0, 300.0, "300")]
        mm = 5.0                                  # 5 mm per pixel

        def at(s, z):
            return {"wall": (s, z, mm)}
        self.assertEqual(D.label_hit(labels, at(520.0, 1010.0)), ("x", "left"))
        # 45 px beside the number: still that number
        self.assertEqual(D.label_hit(labels, at(500.0 + 45 * mm, 1000.0)), ("x", "left"))
        # between two numbers: the nearer one
        self.assertEqual(D.label_hit(labels, at(500.0, 1200.0)), ("x", "width"))
        # far away: a normal click
        self.assertIsNone(D.label_hit(labels, at(500.0 + 200 * mm, 1000.0)))
        # a number on the floor
        self.assertEqual(D.label_hit(labels, {"floor": (810.0, 290.0, mm)}), ("d", "from_wall"))

    def test_things_in_the_room(self):
        r = _room()                   # 4200 x 3000, back wall at y = 3000
        # click on the floor 400 in front of the back wall, 1000 from the left
        self.assertEqual(D.floor_hit(r, (1000.0, 2600.0, 5000.0), (0.0, 0.0, -1.0)), (1000.0, 2600.0))
        self.assertIsNone(D.floor_hit(r, (5000.0, 2600.0, 5000.0), (0.0, 0.0, -1.0)))
        r, p, i = D.place_room(r, "pillar", 1000.0, 2600.0)
        self.assertEqual(i, 0)
        self.assertEqual((p["distance"], p["from_wall"]), (800.0, 200.0))     # 400 x 400, middle at the click
        # near the right wall: measured from it
        r, dr, i2 = D.place_room(r, "drain", 4100.0, 1500.0)
        self.assertEqual((i2, dr["distance"], dr["from_wall"]), (1, 1500.0, 100.0))
        # chosen by a ray from above
        self.assertEqual(D.pick(r, (1000.0, 2600.0, 5000.0), (0.0, 0.0, -1.0)), p["id"])
        # measured from the left wall instead, same spot
        r = D.wall_change(r, p["id"], 3)
        j, p2 = D.find(r, p["id"])
        self.assertEqual(j, 3)
        x, y, _z = WI.world(r, 3, p2["distance"] + 200.0, 0.0, p2["from_wall"] + 200.0)
        self.assertAlmostEqual(x, 1000.0, 3)
        self.assertAlmostEqual(y, 2600.0, 3)
        # extra values; from the wall never below 0
        r = D.values(r, p["id"], {"depth": 600.0, "from_wall": -50.0})
        self.assertEqual((D.find(r, p["id"])[1]["depth"], D.find(r, p["id"])[1]["from_wall"]), (600.0, 0.0))
        # beam: across from wall to wall
        r, b, _i = D.place_room(r, "beam_down", 2000.0, 1500.0)
        self.assertEqual(b["direction"], "across")
        self.assertGreater(b["depth"], 1400.0)
        # dimensions on the floor
        keys = [(e[0], e[1], e[6]) for e in D.dims(r, 1, dr)]
        self.assertIn(("d", "from_wall", "floor"), keys)
        # a row of sockets: copies that would leave the wall are left out
        r, s1 = D.place(r, "socket", 0, 4000.0, 300.0)
        r = D.repeat(r, s1["id"], 5, 80.0)
        self.assertEqual(len([t for t in WI.at_wall(r, 0) if t["kind"] == "socket"]), 3)

    def test_things_stay_in_the_room(self):
        r = _room()                   # 4200 x 3000 deep
        self.assertAlmostEqual(D.reach(r, 0, 1000.0), 3000.0, 3)
        r, st, _i = D.place_room(r, "step", 1000.0, 2000.0)
        # pushed out from the back wall: it stops at the front wall
        r = D.values(r, st["id"], {"from_wall": 5000.0})
        t = D.find(r, st["id"])[1]
        self.assertAlmostEqual(t["from_wall"] + t["depth"], 3000.0, 3)
        # a step down is no warning (user 2026-12-20)
        r = D.values(r, st["id"], {"height": -150.0})
        self.assertEqual(WI.outside(r), [])

    def test_typed_value_keeps_it_on_the_wall(self):
        r = _room()
        r, w = D.place(r, "window", 0, 1500.0, 1500.0)
        r, _w = D.dim(r, w["id"], "x", "left", 4000.0)          # 1000 wide, wall 4200
        s0, s1, z0, z1 = WI.range_(D.find(r, w["id"])[1], r)
        self.assertEqual((s0, s1), (3200.0, 4200.0))
        r, _w = D.dim(r, w["id"], "z", "floor", 2000.0)         # 1200 high, ceiling 2500
        s0, s1, z0, z1 = WI.range_(D.find(r, w["id"])[1], r)
        self.assertEqual((z0, z1), (1300.0, 2500.0))
        # what the fields show afterwards
        self.assertEqual(WI.three(r, 0, D.find(r, w["id"])[1], "x")["right"], 0.0)

    def test_kept_on_the_wall(self):
        r = _room()
        r, w = D.place(r, "window", 0, 50.0, 100.0)
        self.assertEqual((w["distance"], w["sill"]), (0.0, 0.0))


class Round2026_12_20(unittest.TestCase):
    """One pipe button that turns, drain floor/wall, whole wall, overlaps."""

    def test_pipe_turns_and_drain_moves_into_the_wall(self):
        r = _room()
        r, p = D.place(r, "pipe_horizontal", 0, 2000.0, 150.0)
        mid = p["distance"] + p["width"] / 2.0
        r = D.values(r, p["id"], {"direction": "vertical"})
        j, v = D.find(r, p["id"])
        self.assertEqual((j, v["kind"], v["distance"]), (0, "pipe_vertical", mid))
        self.assertEqual(D.choice_value(v, "direction"), "vertical")
        r, dr, i = D.place_room(r, "drain", 1000.0, 2900.0)
        r = D.values(r, dr["id"], {"where": "wall"})
        j, w = D.find(r, dr["id"])
        self.assertEqual((j, w["kind"], w["water"], D.name(w)), (i, "water", "outflow", WI.NAMES["drain"]))
        self.assertEqual(D.choices(WI.new("water")), [])

    def test_whole_wall_and_overlap(self):
        r = _room()
        r, sk = D.place(r, "skirting", 0, 700.0, 30.0)
        l = R.wall_length(r, 0)
        self.assertEqual(WI.range_(sk, r)[:2], (0.0, l))          # new: whole wall
        r, st = D.place_room(r, "step", 1000.0, 2500.0)[:2]
        r = D.whole(r, st["id"])
        j, st = D.find(r, st["id"])
        self.assertEqual(WI.range_(st, r)[:2], (0.0, R.wall_length(r, j)))
        r, d = D.place(r, "door", 0, 1000.0, 1000.0)
        r, w = D.place(r, "window", 0, 1200.0, 1500.0)
        pairs = {(t["kind"], o["kind"]) for _i, t, o in WI.overlaps(r)}
        self.assertEqual(pairs, {("door", "window"), ("window", "door")})       # not the skirting
        r = D.dim(r, w["id"], "x", "left", 2500.0)[0]
        self.assertEqual(WI.overlaps(r), [])

    def test_pipe_and_socket_keep_their_size(self):
        r = _room()
        r, p = D.place_room(r, "drain", 1000.0, 2900.0)[:2]
        r = D.values(r, p["id"], {"where": "floor"})
        r, pv = D.place(r, "pipe_horizontal", 0, 2000.0, 150.0)
        r = D.values(r, pv["id"], {"direction": "vertical"})
        r, so = D.place(r, "socket", 0, 1000.0, 1150.0)
        for tid, axis, keys in ((pv["id"], "x", ("left", "right")), (so["id"], "x", ("left", "right")),
                                (so["id"], "z", ("floor", "ceiling"))):
            j, t = D.find(r, tid)
            size = WI.three(r, j, t, axis)["width" if axis == "x" else "height"]
            r = D.dim(r, tid, axis, keys[0], 1500.0)[0]
            r, warn = D.dim(r, tid, axis, keys[1], 800.0)
            j, t = D.find(r, tid)
            v = WI.three(r, j, t, axis)
            self.assertAlmostEqual(v["width" if axis == "x" else "height"], size, 3)
            self.assertAlmostEqual(v[keys[1]], 800.0, 3)
            self.assertIsNone(warn)
        # typing the size keeps the last typed position
        r = D.dim(r, so["id"], "x", "width", 160.0)[0]
        j, t = D.find(r, so["id"])
        self.assertEqual((round(WI.three(r, j, t, "x")["right"]), round(WI.three(r, j, t, "x")["width"])), (800, 160))


if __name__ == "__main__":
    unittest.main()
