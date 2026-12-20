"""
room_draw.py - draw your own room shape wall by wall ("Eigene Form",
user 2026-12-19). Pure maths; the drawing layer is room_draw_view.py.

Decided with the user (2026-12-19):
  - the first wall runs along x or y (whichever is nearer to the mouse);
    every further wall turns by 90 degrees to the previous one, left or
    right as the mouse lies; other angles only typed (the angle between
    the previous wall and the new one, inside the room = 90 by default).
  - the mouse gives a rough length (whole 10 mm, shown live); a typed
    number + Enter is the exact length and starts the next wall.
  - closing: a click on the first corner or "Fertig" draws the last wall
    straight back to the start.
  - "Wand offen" while drawing: the wall being drawn now is open.

Points are world mm (x, y), y upwards like the floor plan.
"""

import math

import room as R

STEP = 10.0


def _round(v):
    return round(v / STEP) * STEP


def direction(points, mouse, angle=90.0):
    """Unit direction of the next wall from the last point towards the
    mouse: along x or y for the first wall; afterwards the previous
    direction turned left or right so that (180 - angle) lies between
    them, the side where the mouse is."""
    last = points[-1]
    dx, dy = mouse[0] - last[0], mouse[1] - last[1]
    if len(points) < 2:
        if abs(dx) >= abs(dy):
            return (1.0 if dx >= 0 else -1.0, 0.0)
        return (0.0, 1.0 if dy >= 0 else -1.0)
    px, py = points[-1][0] - points[-2][0], points[-1][1] - points[-2][1]
    ln = math.hypot(px, py) or 1.0
    px, py = px / ln, py / ln
    turn = math.radians(180.0 - float(angle))
    best = None
    for sign in (1.0, -1.0):
        a = sign * turn
        ux, uy = px * math.cos(a) - py * math.sin(a), px * math.sin(a) + py * math.cos(a)
        proj = dx * ux + dy * uy
        if best is None or proj > best[0]:
            best = (proj, (ux, uy))
    return best[1]


def length_to(points, mouse, angle=90.0):
    """Rough length towards the mouse: whole 10 mm, at least one step."""
    ux, uy = direction(points, mouse, angle)
    last = points[-1]
    proj = (mouse[0] - last[0]) * ux + (mouse[1] - last[1]) * uy
    return max(STEP, _round(proj))


def next_point(points, direction_, length):
    last = points[-1]
    return (last[0] + direction_[0] * length, last[1] + direction_[1] * length)


def start_point(mouse):
    return (_round(mouse[0]), _round(mouse[1]))


def _area(pts):
    return 0.5 * sum(pts[i][0] * pts[(i + 1) % len(pts)][1] - pts[(i + 1) % len(pts)][0] * pts[i][1]
                     for i in range(len(pts)))


def can_close(points):
    """At least two walls drawn: the third closes."""
    return len(points) >= 3


def closed(base, points, open_walls):
    """The room from the drawn corners: base keeps the ceiling and the
    clearance; slopes and wall items start empty. open_walls: indices of
    the drawn walls (k: from point k to k + 1; the last index len(points)
    - 1 is the closing wall). Drawn the other way round (anticlockwise)
    the walls are turned, the room always lies to the right of its walls.
    -> (room, error text or "")."""
    pts = [tuple(p) for p in points]
    n = len(pts)
    op = sorted({int(k) for k in open_walls if 0 <= int(k) < n})
    if _area(pts) > 0:
        pts = [pts[0]] + pts[:0:-1]
        op = sorted(n - 1 - k for k in op)
    r = dict(base, slopes={}, wall_items={}, survey=None, open=op)
    r = R.from_corners(r, pts)
    return r, R.error(r)
