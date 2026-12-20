"""Own room shape drawn wall by wall (room_draw, user 2026-12-19)."""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import room as R                     # noqa: E402
import room_draw as D                # noqa: E402


class Draw(unittest.TestCase):

    def test_first_wall_along_x_or_y(self):
        self.assertEqual(D.direction([(0.0, 0.0)], (1000.0, 200.0)), (1.0, 0.0))
        self.assertEqual(D.direction([(0.0, 0.0)], (100.0, -900.0)), (0.0, -1.0))
        self.assertEqual(D.length_to([(0.0, 0.0)], (1234.0, 300.0)), 1230.0)

    def test_next_wall_turns_90_to_the_mouse_side(self):
        pts = [(0.0, 0.0), (4000.0, 0.0)]
        d = D.direction(pts, (4100.0, -2000.0))
        self.assertAlmostEqual(d[0], 0.0, 6)
        self.assertAlmostEqual(d[1], -1.0, 6)
        d = D.direction(pts, (3900.0, 1500.0))
        self.assertAlmostEqual(d[1], 1.0, 6)
        # typed 135 degrees: 45 off the straight line
        d = D.direction(pts, (5000.0, -1000.0), angle=135.0)
        self.assertAlmostEqual(d[0], 2 ** -0.5, 6)
        self.assertAlmostEqual(d[1], -(2 ** -0.5), 6)

    def test_closed_clockwise_and_anticlockwise(self):
        cw = [(0.0, 3000.0), (4200.0, 3000.0), (4200.0, 0.0), (0.0, 0.0)]
        r, err = D.closed(R.new(), cw, [2])
        self.assertEqual(err, "")
        self.assertEqual([round(R.wall_length(r, i)) for i in range(4)], [4200, 3000, 4200, 3000])
        self.assertEqual(r["open"], [2])                     # the front wall
        # the same room drawn the other way round: the open wall stays the front one
        acw = [(0.0, 3000.0), (0.0, 0.0), (4200.0, 0.0), (4200.0, 3000.0)]
        r2, err2 = D.closed(R.new(), acw, [1])                # drawn wall 1 = front
        self.assertEqual(err2, "")
        a, b = R.walls(r2)[r2["open"][0]]
        self.assertEqual({round(a[1]), round(b[1])}, {0})    # lies on y = 0

    def test_l_shape_and_slanted_wall(self):
        pts = [(0.0, 3000.0), (4000.0, 3000.0), (4000.0, 1500.0), (2500.0, 1500.0), (2500.0, 0.0), (0.0, 0.0)]
        r, err = D.closed(R.new(), pts, [])
        self.assertEqual((err, R.count(r)), ("", 6))
        # a slanted closing wall
        r, err = D.closed(R.new(), [(0.0, 3000.0), (4000.0, 3000.0), (4000.0, 0.0), (1000.0, 0.0)], [])
        self.assertEqual(err, "")
        self.assertAlmostEqual(R.wall_length(r, 3), (1000.0 ** 2 + 3000.0 ** 2) ** 0.5, 3)

    def test_crossing_walls_give_an_error(self):
        pts = [(0.0, 0.0), (4000.0, 0.0), (4000.0, 3000.0), (2000.0, -1000.0)]
        _r, err = D.closed(R.new(), pts, [])
        self.assertNotEqual(err, "")


if __name__ == "__main__":
    unittest.main()
