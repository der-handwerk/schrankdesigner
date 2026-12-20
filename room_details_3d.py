"""
room_details_3d.py - windows, doors, sockets on the walls, placed in the
3D view (test, user 2026-12-19: the wall view was too abstract, a split
wall is only a thin strip and doesn't feel like part of the room).

The room itself (shape, walls, lengths) stays in the room window. Here:
  pick a kind, click on a wall in 3D: it sits there, the click is its
  middle (rounded to 10 mm, typed values are exact). Then the kind
  ends, the new one is chosen; for another one pick the kind again
  (user 2026-12-19).
  click on an item: it is chosen, its values stand in the panel and as
  dimensions on the wall in 3D; a click on a number there puts the
  cursor into its field.
  A click never moves an item (user 2026-12-19: a missed number would
  throw away typed values); a click beside it deselects. Around every
  number a zone: a click there counts as the nearest number.
  With a kind picked, a dashed outline follows the mouse on the wall:
  there it lands, the cross is its middle (= the click).
  Typed values never put an item off the wall: it stops at the end of
  the wall, the floor or the ceiling.
  Esc or "Done": nothing picked, nothing chosen.
No dragging. A click through a wall seen from outside lands on the wall
behind it (only walls seen from inside the room count).

The geometry (ray -> wall, place, numbers) is pure and testable; the panel
and the 3D callbacks need FreeCAD.
"""

import room as R
import wall_items as WI
import room_slope_3d as SL
import i18n

_tr = i18n.translator("room_details_3d")

# kinds offered in the panel: on the wall (click on a wall), standing in the
# room (click on the floor, user 2026-12-19)
WALL = ("window", "door", "socket", "switch", "water", "exhaust", "radiator", "box",
        "pipe_horizontal", "skirting")
ROOM = ("drain", "pipe_vertical", "pillar", "beam_down", "step")
KINDS = WALL + ROOM
# the buttons in the room group: one pipe button on the wall, turned in the
# panel (user 2026-12-20, 1 a)
ROOM_BUTTONS = ("drain", "pillar", "beam_down", "step")
# "whole wall" button and a new one as long as the wall (skirting)
WHOLE = ("skirting", "pipe_horizontal", "step")
STEP = 10.0                   # click rounded to this (mm)
CLICK_MOVE = 4                # px: more is a rotation of the view, no click
GRAB = 20.0                   # mm: a click this close to an item still takes it


def _round(v):
    return round(v / STEP) * STEP


def _inside(poly, s, z):
    """Point (s, z) inside the polygon [(s, z)] (even-odd)."""
    n, c = len(poly), False
    for k in range(n):
        (s1, z1), (s2, z2) = poly[k], poly[(k + 1) % n]
        if (z1 > z) != (z2 > z):
            if s < s1 + (z - z1) * (s2 - s1) / (z2 - z1):
                c = not c
    return c


def plane_hit(r, i, origin, direction):
    """(s, z) where the ray meets the plane of wall i seen from inside,
    or None (seen from outside, edge-on, behind the camera)."""
    a, u, n = R.wall_normal(r, i)
    denom = direction[0] * n[0] + direction[1] * n[1]
    if denom > -1e-9:
        return None
    t = ((a[0] - origin[0]) * n[0] + (a[1] - origin[1]) * n[1]) / denom
    if t <= 0:
        return None
    x, y, z = (origin[k] + direction[k] * t for k in range(3))
    return (x - a[0]) * u[0] + (y - a[1]) * u[1], z, t


def hit_wall(r, origin, direction):
    """The first wall seen from inside along the ray: (i, s, z) or None.
    Walls seen from outside are skipped, so a click goes through the near
    wall to the one behind it. Open walls have no face."""
    best = None
    for i, face in enumerate(R.wall_faces(r)):
        if face is None:
            continue
        h = plane_hit(r, i, origin, direction)
        if h is None:                # seen from outside or edge-on
            continue
        s, z, t = h
        if not _inside(R.wall_outline(r, i), s, z):
            continue
        if best is None or t < best[0]:
            best = (t, i, s, z)
    return None if best is None else best[1:]


def floor_point(origin, direction):
    """(x, y, t) where the ray meets the floor from above, or None."""
    if direction[2] > -1e-9:
        return None
    t = -origin[2] / direction[2]
    if t <= 0:
        return None
    return origin[0] + direction[0] * t, origin[1] + direction[1] * t, t


def floor_hit(r, origin, direction):
    """(x, y) on the floor inside the room, or None."""
    p = floor_point(origin, direction)
    if p is None or not _inside(R.corners(r), p[0], p[1]):
        return None
    return p[0], p[1]


def nearest_wall(r, x, y):
    """(i, s, d) of the wall nearest to the floor point: along it and into
    the room (open walls count too, things in the room measure from them)."""
    best = None
    for i in range(R.count(r)):
        s, d = WI.on_wall(r, i, x, y)
        if -1.0 <= s <= R.wall_length(r, i) + 1.0 and d >= -1.0:
            if best is None or d < best[0]:
                best = (d, i, s)
    if best is None:
        return None
    return best[1], best[2], max(0.0, best[0])


def pick(r, origin, direction):
    """Id of the item the ray hits first, or None. Items with depth (pillar,
    radiator, drain ...) as a box, flat ones (window, door) on the wall."""
    best = None
    for i in range(R.count(r)):
        a, u, n = R.wall_normal(r, i)
        o = (origin[0] - a[0], origin[1] - a[1])
        os_, od = o[0] * u[0] + o[1] * u[1], o[0] * n[0] + o[1] * n[1]
        ds = direction[0] * u[0] + direction[1] * u[1]
        dd = direction[0] * n[0] + direction[1] * n[1]
        for t in WI.at_wall(r, i):
            s0, s1, z0, z1 = WI.range_(t, r)
            d0, d1 = WI.depth(t)
            v = WI.offset(t)
            s0, s1 = min(s0, s0 + v), max(s1, s1 + v)
            if d1 - d0 > 1.0:
                tn, tf = -1e18, 1e18
                ok = True
                for o_, d_, lo, hi in ((os_, ds, s0, s1), (od, dd, d0, d1), (origin[2], direction[2], z0, z1)):
                    lo, hi = lo - GRAB, hi + GRAB
                    if abs(d_) < 1e-12:
                        if not lo <= o_ <= hi:
                            ok = False
                            break
                        continue
                    t1, t2 = (lo - o_) / d_, (hi - o_) / d_
                    tn, tf = max(tn, min(t1, t2)), min(tf, max(t1, t2))
                if not ok or tn > tf or tf <= 0:
                    continue
                hit_t = max(tn, 0.0)
            else:
                h = plane_hit(r, i, origin, direction)
                if h is None:
                    continue
                s, z, hit_t = h
                if not (s0 - GRAB <= s <= s1 + GRAB and z0 - GRAB <= z <= z1 + GRAB):
                    continue
            if best is None or hit_t < best[0]:
                best = (hit_t, t["id"])
    return None if best is None else best[1]


def _at(r, i, t, s, z, rnd=True):
    """t with its middle at (s, z), kept along the wall (rnd: to 10 mm)."""
    _round_ = _round if rnd else (lambda v: v)
    t = dict(t)
    l = R.wall_length(r, i)
    s0, s1, z0, z1 = WI.range_(t, r)
    w, h = s1 - s0, z1 - z0
    kind = t["kind"]
    if kind in WI.MIDDLE:
        t["distance"] = _round_(min(max(w / 2.0, s), l - w / 2.0))
    else:
        t["distance"] = _round_(min(max(0.0, s - w / 2.0), max(0.0, l - w)))
    # z is world height: above a step the heights count from the step floor
    z = z - WI.lift(r, i, t)
    if kind in WI.POINTS or kind in ("exhaust", "pipe_horizontal"):
        t["height"] = _round_(max(h / 2.0, z))
    elif kind == "window":
        t["sill"] = _round_(max(0.0, z - h / 2.0))
    elif kind in ("box", "radiator"):
        t["bottom"] = _round_(max(0.0, z - h / 2.0))
    # door, skirting, things in the room: only along the wall
    return WI.follow(r, i, t)


def _room_at(r, i, t, s, d, rnd=True):
    """A thing standing in the room with its middle at (s, d) of wall i."""
    _round_ = _round if rnd else (lambda v: v)
    t = dict(t)
    l = R.wall_length(r, i)
    s0, s1, _z0, _z1 = WI.range_(t, r)
    d0, d1 = WI.depth(t)
    w, dep = s1 - s0, d1 - d0
    kind = t["kind"]
    if kind in WI.MIDDLE:
        t["distance"] = _round_(min(max(w / 2.0, s), l - w / 2.0))
        t["from_wall"] = _round_(max(dep / 2.0, d))
    else:
        t["distance"] = _round_(min(max(0.0, s - w / 2.0), max(0.0, l - w)))
        if kind == "beam_down" and t.get("direction", "across") == "across":
            t.pop("distance2", None)
            t = WI.beam_rotate(r, i, t, "across")
        else:
            t["from_wall"] = _round_(max(0.0, d - dep / 2.0))
    return keep_in_room(r, i, WI.follow(r, i, t))


def reach(r, i, s):
    """How far the room goes from wall i at s (along the wall) into the
    room, up to the next wall; None if no wall is hit."""
    a, u, n = R.wall_normal(r, i)
    px, py = a[0] + u[0] * s, a[1] + u[1] * s
    best = None
    for j, (p, q) in enumerate(R.walls(r)):
        if j == i:
            continue
        ex, ey = q[0] - p[0], q[1] - p[1]
        den = n[0] * ey - n[1] * ex
        if abs(den) < 1e-9:
            continue
        wx, wy = p[0] - px, p[1] - py
        t_ = (wx * ey - wy * ex) / den          # along the normal
        k = (wx * n[1] - wy * n[0]) / den       # along the other wall
        if t_ > 1.0 and -1e-6 <= k <= 1.0 + 1e-6 and (best is None or t_ < best):
            best = t_
    return best


def keep_in_room(r, i, t):
    """A thing standing in the room stops at the opposite walls (user
    2026-12-20: a step could be pushed out of the room). A beam across
    spans the room anyway."""
    if t.get("kind") not in WI.ROOM_KINDS or "from_wall" not in t:
        return t
    if t["kind"] == "beam_down" and t.get("direction", "across") == "across":
        return t
    s0, s1, _z0, _z1 = WI.range_(t, r)
    l = R.wall_length(r, i)
    ends = [reach(r, i, min(max(s_, 1.0), l - 1.0)) for s_ in (s0 + 1.0, (s0 + s1) / 2.0, s1 - 1.0)]
    ends = [e for e in ends if e is not None]
    if not ends:
        return t
    d0, d1 = WI.depth(t)
    over = d1 - min(ends)
    if over <= 0.5:
        return t
    fw = float(t.get("from_wall") or 0.0)
    low = (d1 - d0) / 2.0 if t["kind"] in WI.MIDDLE else 0.0
    return WI.follow(r, i, dict(t, from_wall=max(low, fw - over)))


def keep_on_wall(r, i, t):
    """t moved back onto the wall if a typed value put it off: it stops at
    the end of the wall, the floor or the ceiling, its size stays. Things
    in the room also stay in the room."""
    t = keep_in_room(r, i, t)
    s0, s1, z0, z1 = WI.range_(t, r)
    l = R.wall_length(r, i)
    w, h = s1 - s0, z1 - z0
    sm, zm = (s0 + s1) / 2.0, (z0 + z1) / 2.0
    sm2 = min(max(sm, w / 2.0), l - w / 2.0) if w <= l else w / 2.0
    zm2 = zm
    if "z" in WI.axes(t) and WI.fixed(t, "z") is None:
        h3 = WI.three(r, i, t, "z")
        top = z1 + h3["ceiling"]
        low = z0 - h3["floor"]               # the floor under it (a step)
        zm2 = min(max(zm, low + h / 2.0), top - h / 2.0) if h <= top - low else low + h / 2.0
    if abs(sm2 - sm) < 0.01 and abs(zm2 - zm) < 0.01:
        return t
    return _at(r, i, t, sm2, zm2, rnd=False)


def _add(r, i, t):
    return WI.set_(r, i, WI.at_wall(r, i) + [t])


def _replace(r, i, t):
    return WI.set_(r, i, [t if x.get("id") == t["id"] else x for x in WI.at_wall(r, i)])


def new_at(r, kind, i, s, z):
    """A new item with its middle at (s, z) of wall i; a skirting board
    is as long as the wall (user 2026-12-20)."""
    t = _at(r, i, WI.new(kind), s, z)
    if kind == "skirting":
        t = _whole(r, i, t)
    return t


def place(r, kind, i, s, z):
    """-> (room, new item) with the item's middle at the click on wall i."""
    t = new_at(r, kind, i, s, z)
    return _add(r, i, t), t


def _whole(r, i, t):
    """t from the start to the end of the wall: left and right 0 count as
    measured, so it stays so when the wall changes."""
    t, _w = WI.dim_set(r, i, t, "x", "left", 0.0)
    t, _w = WI.dim_set(r, i, t, "x", "right", 0.0)
    return keep_in_room(r, i, t)


def whole(r, tid):
    """The item over the whole wall (skirting, pipe, step)."""
    j, t = find(r, tid)
    if t is None or t.get("kind") not in WHOLE:
        return r
    return _replace(r, j, _whole(r, j, t))


def name(t):
    """Name of the item in the panel (a drain in the wall is a water
    connection with kind outflow)."""
    return WI.NAMES["drain"] if WI.is_drain(t) else WI.NAMES.get(t.get("kind"), t.get("kind"))


def choices(t):
    """Choice fields in the panel: as in the room window, but a pipe turns,
    a drain is in the floor or in the wall, water is only the supply."""
    if WI.is_drain(t):
        return [("where", _tr("Where"), (("floor", _tr("in the floor")), ("wall", _tr("in the wall"))))]
    if t.get("kind") == "water":
        return []
    import room_view
    return room_view._choice(t)


def choice_value(t, key):
    if key == "where":
        return "wall" if t.get("kind") == "water" else "floor"
    if key == "direction" and t.get("kind") in WI.PIPES.values():
        return "vertical" if t["kind"] == "pipe_vertical" else "horizontal"
    return t.get(key, WI.STANDARD.get(t["kind"], {}).get(key))


def room_spot(r, kind, x, y):
    """(wall, item) for a thing in the room with its middle at floor point
    (x, y), measured from the nearest wall; None outside."""
    nw = nearest_wall(r, x, y)
    if nw is None:
        return None
    i, s, d = nw
    return i, _room_at(r, i, WI.new(kind), s, d)


def place_room(r, kind, x, y):
    """-> (room, new item, wall) or (r, None, None) outside the room."""
    spot = room_spot(r, kind, x, y)
    if spot is None:
        return r, None, None
    i, t = spot
    return _add(r, i, t), t, i


def find(r, tid):
    """(wall, item) of the id, or (None, None)."""
    for i in range(R.count(r)):
        for t in WI.at_wall(r, i):
            if t.get("id") == tid:
                return i, t
    return None, None


def remove(r, tid):
    j, t = find(r, tid)
    if t is None:
        return r
    return WI.set_(r, j, [x for x in WI.at_wall(r, j) if x.get("id") != tid])


def dim(r, tid, axis, key, value):
    """A typed value (left/width/right, floor/height/ceiling) -> (room, warning)."""
    j, t = find(r, tid)
    if t is None:
        return r, None
    new_t, warning = WI.dim_set(r, j, t, axis, key, value)
    new_t = keep_on_wall(r, j, new_t)
    return _replace(r, j, new_t), warning


def values(r, tid, changes):
    """Other values of the item (reveal, depth, from the wall, hinges, ...)."""
    j, t = find(r, tid)
    if t is None:
        return r
    t2 = dict(t)
    for key, v in changes.items():
        if key == "direction" and t2.get("kind") in WI.PIPES.values():
            t2 = WI.direction_switch(t2, v)
            continue
        if key == "where":
            t2 = WI.drain_switch(t2, v)
            continue
        if key == "direction" and t2.get("kind") == "beam_down":
            if v != t2.get("direction", "across"):
                t2 = WI.beam_rotate(r, j, t2, v)
            continue
        if key == "distance2" and t2.get("distance2") is None \
                and abs(float(v) - float(t2.get("distance", 0) or 0)) < 0.5:
            continue                  # a straight beam stays straight
        if key == "from_wall":
            v = max(0.0, float(v))
        t2[key] = v
    t2 = keep_on_wall(r, j, WI.follow(r, j, t2))
    return _replace(r, j, t2)


def wall_change(r, tid, i):
    """A thing in the room measured from wall i instead (same spot)."""
    j, t = find(r, tid)
    if t is None or j == i:
        return r
    s0, s1, _z0, _z1 = WI.range_(t, r)
    d0, d1 = WI.depth(t)
    x, y, _z = WI.world(r, j, (s0 + s1) / 2.0, 0.0, (d0 + d1) / 2.0)
    s, d = WI.on_wall(r, i, x, y)
    t2 = {k: v for k, v in t.items() if k not in ("size", "distance2")}
    t2 = _room_at(r, i, t2, s, d, rnd=False)
    r = WI.set_(r, j, [x_ for x_ in WI.at_wall(r, j) if x_.get("id") != tid])
    return _add(r, i, t2)


def repeat(r, tid, count_, distance):
    """count_ in a row (this one and count_ - 1 copies), distance middle to
    middle along the wall; copies that would leave the wall are not made."""
    j, t = find(r, tid)
    if t is None:
        return r
    l = R.wall_length(r, j)
    out = []
    for c in WI.repeat(t, count_, distance):
        s0, s1, _z0, _z1 = WI.range_(c, r)
        if s0 < -0.5 or s1 > l + 0.5:
            continue
        out.append(WI.follow(r, j, c))
    return WI.set_(r, j, WI.at_wall(r, j) + out)


# numbers in 3D (px): around each number this far a click counts as it
NUMBER_ZONE = 40.0


def label_hit(labels, at):
    """A click; at = {plane: (u, v, mm per pixel)} with plane "wall" (s, z
    on the wall of the numbers) and "floor" (s, d). -> (axis, key) of the
    nearest number whose zone it is in, or None."""
    best = None
    for axis, key, _i, plane, u_, v_, text in labels:
        if plane not in at:
            continue
        u, v, mm_px = at[plane]
        half_w = (len(text) * 9 / 2.0 + NUMBER_ZONE) * mm_px
        half_h = (9.0 + NUMBER_ZONE) * mm_px
        du, dv = abs(u - u_), abs(v - v_)
        if du <= half_w and dv <= half_h:
            dist = (du * du + dv * dv) ** 0.5
            if best is None or dist < best[0]:
                best = (dist, axis, key)
    return None if best is None else best[1:]


DIM_GAP = 60.0               # mm: width above the item, heights beside it
FLOOR_Z = 3.0                # mm: numbers on the floor lie this high


def dims(r, i, t):
    """Dimensions of the item like the old wall view (D521). On the wall:
    left | width | right across, floor | height | ceiling in a column to
    the right. Things in the room: on the floor, left | width | right and
    from the wall | depth. -> [(axis, key, value, (s, z, d) from, (s, z, d)
    to, measured, plane)]."""
    s0, s1, z0, z1 = WI.range_(t, r)
    l = R.wall_length(r, i)
    kind = t["kind"]
    out = []
    w = WI.three(r, i, t, "x")
    m = WI.measured(t, "x")
    if kind in ROOM:
        d0, d1 = WI.depth(t)
        dm = (d0 + d1) / 2.0
        sm = (s0 + s1) / 2.0
        f = FLOOR_Z
        out.append(("x", "left", w["left"], (0.0, f, dm), (s0, f, dm), "left" in m, "floor"))
        out.append(("x", "right", w["right"], (s1, f, dm), (l, f, dm), "right" in m, "floor"))
        out.append(("x", "width", w["width"], (s0, f, d1 + DIM_GAP), (s1, f, d1 + DIM_GAP), "width" in m,
                    "floor"))
        if kind in WI.MIDDLE:
            out.append(("d", "from_wall", dm, (sm, f, 0.0), (sm, f, dm), True, "floor"))
        else:
            out.append(("d", "from_wall", d0, (sm, f, 0.0), (sm, f, d0), True, "floor"))
            out.append(("d", "depth", d1 - d0, (s1 + DIM_GAP, f, d0), (s1 + DIM_GAP, f, d1), True, "floor"))
        return out
    edge = kind not in WI.MIDDLE
    z_l = (z0 + (z1 - z0) * 0.2) if edge and kind not in ("pipe_horizontal", "skirting") else (z0 + z1) / 2.0
    g = 10.0
    out.append(("x", "left", w["left"], (0.0, z_l, g), (s0, z_l, g), "left" in m, "wall"))
    out.append(("x", "right", w["right"], (s1, z_l, g), (l, z_l, g), "right" in m, "wall"))
    out.append(("x", "width", w["width"], (s0, z1 + DIM_GAP, g), (s1, z1 + DIM_GAP, g), "width" in m, "wall"))
    if "z" in WI.axes(t):
        h = WI.three(r, i, t, "z")
        m = WI.measured(t, "z")
        sv = s1 + DIM_GAP
        if WI.fixed(t, "z") is None:
            out.append(("z", "floor", h["floor"], (sv, z0 - h["floor"], g), (sv, z0, g), "floor" in m, "wall"))
        out.append(("z", "height", h["height"], (sv, z0, g), (sv, z1, g), "height" in m, "wall"))
        out.append(("z", "ceiling", h["ceiling"], (sv, z1, g), (sv, z1 + h["ceiling"], g), "ceiling" in m,
                    "wall"))
    return out


def outline(r, i, t):
    """Polylines [[(x, y, z), ...]] of the item in 3D for the outline and
    the frame: on the wall its rectangle, in the room its footprint on
    the floor (a beam also at the ceiling)."""
    s0, s1, z0, z1 = WI.range_(t, r)
    if t["kind"] in ROOM:
        lines = []
        for poly in WI.floor_plan(r, i, t):
            for z in ((FLOOR_Z + 2.0, z0) if t["kind"] == "beam_down" else (FLOOR_Z + 2.0,)):
                lines.append([(x, y, z) for x, y in poly] + [(poly[0][0], poly[0][1], z)])
            if t["kind"] in WI.FULL:
                # pillar, vertical pipe: a whole frame up to the ceiling (user
                # 2026-12-20: only the footprint looked as if not chosen)
                top = [(x, y, R.ceiling_at(r, x, y)) for x, y in poly]
                lines.append(top + [top[0]])
                lines += [[(x, y, FLOOR_Z + 2.0), (x, y, z_)] for x, y, z_ in top]
        return lines
    return [[WI.world(r, i, s_, z_, 8.0) for s_, z_ in
             ((s0, z0), (s1, z0), (s1, z1), (s0, z1), (s0, z0))]]


def middle(r, i, t):
    """Middle of the item in 3D (on the floor for things in the room)."""
    s0, s1, z0, z1 = WI.range_(t, r)
    if t["kind"] in ROOM:
        d0, d1 = WI.depth(t)
        return WI.world(r, i, (s0 + s1) / 2.0, FLOOR_Z + 2.0, (d0 + d1) / 2.0)
    return WI.world(r, i, (s0 + s1) / 2.0, (z0 + z1) / 2.0, 8.0)


# ── Panel (FreeCAD) ───────────────────────────────────────────────────────

def _qt():
    try:
        from PySide2 import QtCore, QtWidgets
    except ImportError:
        from PySide6 import QtCore, QtWidgets
    return QtCore, QtWidgets


def _qtgui():
    try:
        from PySide2 import QtGui
    except ImportError:
        from PySide6 import QtGui
    return QtGui


def _Sticky(form):
    """The task panel scrolls as a whole: the form is made exactly as high
    as what is visible of it, so the bar at its bottom always shows and
    only the content above scrolls (user 2026-12-20)."""
    QtCore, QtWidgets = _qt()

    class Sticky(QtCore.QObject):
        def __init__(self):
            super().__init__(form)
            self.area = None
            form.installEventFilter(self)

        def eventFilter(self, obj, ev):
            if obj is form and ev.type() == QtCore.QEvent.Show and self.area is None:
                w = form.parentWidget()
                while w is not None and not isinstance(w, QtWidgets.QScrollArea):
                    w = w.parentWidget()
                if w is not None:
                    self.area = w
                    w.viewport().installEventFilter(self)
                QtCore.QTimer.singleShot(0, self.fit)
            elif self.area is not None and obj is self.area.viewport() and ev.type() == QtCore.QEvent.Resize:
                QtCore.QTimer.singleShot(0, self.fit)
            return False

        def fit(self):
            if self.area is None:
                return
            try:
                vp = self.area.viewport()
                top = form.mapTo(self.area.widget(), QtCore.QPoint(0, 0)).y()
                h = vp.height() - top - 12
                form.setFixedHeight(max(260, h))
            except RuntimeError:
                pass              # the panel is gone
    return Sticky()


SLOPE = "slope"              # the "kind" for slopes (user 2026-12-20, 5 c)


def _slope_chosen(chosen):
    return isinstance(chosen, tuple) and len(chosen) == 2 and chosen[0] == SLOPE


class DetailsPanel:
    """Task panel: kind buttons, values of the chosen item."""

    def __init__(self, doc):
        QtCore, QtWidgets = _qt()
        import room_view
        from widgets import MmSpinBox
        self.doc = doc
        self.r = R.read(doc)
        self.kind = None
        self.chosen = None
        self._down = None
        self._cbs = []
        self._mark = None
        self._ghost = None
        self._labels = []           # (axis, key, wall, plane, u, v, text) of the numbers in 3D
        self.active = None          # (axis, key) of the field being typed: orange in 3D
        self._extras_for = None     # (id, kind, direction) the extra fields were made for
        self.extra_fields = {}      # key -> (label, widget) of the extra values
        panel = self

        class _Focus(QtCore.QObject):
            """A field gets or loses the cursor: its number in 3D orange or back."""
            def eventFilter(self, obj, ev):
                if ev.type() == QtCore.QEvent.FocusIn:
                    panel.active_set(getattr(obj, "_ak", None))
                elif ev.type() == QtCore.QEvent.FocusOut:
                    panel.active_set(None)
                return False
        self._focus = _Focus()
        self.form = QtWidgets.QWidget()
        self.form.setObjectName("room_details_3d")
        self.form.setWindowTitle(_tr("Room details in 3D"))
        # content scrolls, the bar with Done / Remove / floor plan stays at the
        # bottom (user 2026-12-20)
        outer = QtWidgets.QVBoxLayout(self.form)
        outer.setContentsMargins(0, 0, 0, 0)
        self.scroll = QtWidgets.QScrollArea()
        self.scroll.setObjectName("details_scroll")
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QtWidgets.QFrame.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        content = QtWidgets.QWidget()
        self.scroll.setWidget(content)
        outer.addWidget(self.scroll, 1)
        vb = QtWidgets.QVBoxLayout(content)
        self.lbl_help = QtWidgets.QLabel("")
        self.lbl_help.setWordWrap(True)
        self.lbl_help.setObjectName("details_help")
        vb.addWidget(self.lbl_help)
        self.kind_buttons = {}
        for title, group in ((_tr("On the wall: click on the wall"), WALL),
                             (_tr("In the room: click on the floor"), ROOM_BUTTONS)):
            head = QtWidgets.QLabel(f"<b>{title}</b>")
            vb.addWidget(head)
            grid = QtWidgets.QGridLayout()
            for n, kind in enumerate(group):
                b = QtWidgets.QToolButton()
                b.setObjectName(f"details_kind_{kind}")
                # one pipe button: on the wall it lies, "vertical" in the panel
                b.setText(WI.NAMES["pipe" if kind == "pipe_horizontal" else kind])
                b.setIcon(room_view.image("pipe" if kind == "pipe_horizontal" else kind))
                b.setToolButtonStyle(QtCore.Qt.ToolButtonTextBesideIcon)
                b.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Fixed)
                b.setCheckable(True)
                b.clicked.connect(lambda _c=False, k=kind: self.kind_set(k))
                self.kind_buttons[kind] = b
                grid.addWidget(b, n // 2, n % 2)
            vb.addLayout(grid)
        # ceiling: room height and slopes (user 2026-12-20, 5 c)
        import os
        QtGui = _qtgui()
        vb.addWidget(QtWidgets.QLabel("<b>{0}</b>".format(_tr("Ceiling: room height, slope on a wall"))))
        row_c = QtWidgets.QHBoxLayout()
        row_c.addWidget(QtWidgets.QLabel(_tr("Room height")))
        self.sb_height = MmSpinBox()
        self.sb_height.setObjectName("details_room_height")
        self.sb_height.setRange(1000, 9999)
        self.sb_height.setSuffix(" mm")
        self.sb_height.setKeyboardTracking(False)
        self.sb_height.setToolTip(_tr("Height of the flat ceiling above the floor."))
        self.sb_height.editingFinished.connect(lambda: self._later(self.height_done))
        row_c.addWidget(self.sb_height, 1)
        b = QtWidgets.QToolButton()
        b.setObjectName("details_kind_slope")
        b.setText(_tr("Slope"))
        b.setToolTip(_tr("Then click on the wall where the slope starts. A click on a slope in 3D chooses it."))
        b.setIcon(QtGui.QIcon(os.path.join(os.path.dirname(__file__), "icons", "roof_slope.svg")))
        b.setToolButtonStyle(QtCore.Qt.ToolButtonTextBesideIcon)
        b.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Fixed)
        b.setCheckable(True)
        b.clicked.connect(lambda _c=False: self.kind_set(SLOPE))
        self.kind_buttons[SLOPE] = b
        row_c.addWidget(b, 1)
        vb.addLayout(row_c)

        self.box = QtWidgets.QGroupBox("")
        self.box.setObjectName("details_item")
        bl = QtWidgets.QVBoxLayout(self.box)
        g = QtWidgets.QGridLayout()
        names = {"left": _tr("From the left"), "width": _tr("Width"), "right": _tr("From the right"),
                 "floor": _tr("From the floor"), "height": _tr("Height"), "ceiling": _tr("To the ceiling")}
        self.fields = {}
        # size and position apart (user 2026-12-20): size, then where it is
        self.lbl_size = QtWidgets.QLabel("<b>{0}</b>".format(_tr("Size")))
        self.lbl_place = QtWidgets.QLabel("<b>{0}</b>".format(_tr("Position")))
        self.btn_whole = QtWidgets.QPushButton(_tr("Whole wall"))
        self.btn_whole.setObjectName("details_whole")
        self.btn_whole.setToolTip(_tr("From the start to the end of the wall. Stays so when the wall changes."))
        self.btn_whole.setAutoDefault(False)
        self.btn_whole.clicked.connect(lambda: self._later(self.whole_done))
        g.addWidget(self.lbl_size, 0, 0)
        g.addWidget(self.lbl_place, 3, 0)
        g.addWidget(self.btn_whole, 3, 1)
        spots = {"width": (1, 0), "height": (1, 1), "left": (4, 0), "right": (4, 1),
                 "floor": (6, 0), "ceiling": (6, 1)}
        for axis, keys in (("x", WI.X_KEY), ("z", WI.Z_KEY)):
            for key in keys:
                lbl = QtWidgets.QLabel(names[key])
                sb = MmSpinBox()
                sb.setObjectName(f"details_{key}")
                sb.setRange(0, 99999)
                sb.setSuffix(" mm")
                sb.setKeyboardTracking(False)
                sb._ak = (axis, key)
                sb.editingFinished.connect(lambda a=axis, k=key: self.field_done(a, k))
                sb.installEventFilter(self._focus)
                self.fields[key] = (lbl, sb)
                row, col = spots[key]
                g.addWidget(lbl, row, col)
                g.addWidget(sb, row + 1, col)
        bl.addLayout(g)
        # the other values of the kind (reveal, hinges, from the wall, ...)
        self.extras = QtWidgets.QWidget()
        self.extras_lay = QtWidgets.QFormLayout(self.extras)
        self.extras_lay.setContentsMargins(0, 4, 0, 0)
        bl.addWidget(self.extras)
        self.lbl_warning = QtWidgets.QLabel("")
        self.lbl_warning.setWordWrap(True)
        bl.addWidget(self.lbl_warning)
        # live (user 2026-12-20): the item does not fit on the wall, e.g. a door
        # into the slope; red outline in 3D
        self.lbl_outside = QtWidgets.QLabel("")
        self.lbl_outside.setObjectName("details_outside")
        self.lbl_outside.setWordWrap(True)
        self.lbl_outside.setStyleSheet("color: #d22;")
        bl.addWidget(self.lbl_outside)
        # only for planning, no warning: skirting behind cabinets (3 a)
        self.lbl_info = QtWidgets.QLabel("")
        self.lbl_info.setObjectName("details_info")
        self.lbl_info.setWordWrap(True)
        self.lbl_info.setStyleSheet("color: #666;")
        bl.addWidget(self.lbl_info)
        vb.addWidget(self.box)
        vb.addStretch(1)
        # the bar: FreeCAD's check mark and X like the cabinet editor
        QtGui = _qtgui()
        bar = QtWidgets.QFrame()
        bar.setObjectName("details_bar")
        bar.setFrameShape(QtWidgets.QFrame.StyledPanel)
        row_b = QtWidgets.QHBoxLayout(bar)
        row_b.setContentsMargins(6, 6, 6, 6)
        self.btn_deselect = QtWidgets.QPushButton(_tr("Done"))
        self.btn_deselect.setObjectName("details_deselect")
        self.btn_deselect.setToolTip(_tr("The chosen item is finished (Esc)."))
        self.btn_deselect.clicked.connect(self.deselect)
        self.btn_remove = QtWidgets.QPushButton(_tr("Remove"))
        self.btn_remove.setObjectName("details_remove")
        self.btn_remove.setToolTip(_tr("Removes the chosen item."))
        self.btn_remove.clicked.connect(self.remove_chosen)
        # back to the room window (user 2026-12-19)
        self.btn_plan = QtWidgets.QPushButton(_tr("Back to the floor plan"))
        self.btn_plan.setObjectName("details_floor_plan")
        self.btn_plan.clicked.connect(self.to_floor_plan)
        for b, icon in ((self.btn_deselect, ":/icons/edit_OK.svg"), (self.btn_remove, ":/icons/edit_Cancel.svg"),
                        (self.btn_plan, ":/icons/edit-undo.svg")):
            image = QtGui.QIcon(icon)
            if not image.isNull():
                b.setIcon(image)
                b.setIconSize(QtCore.QSize(16, 16))
            b.setAutoDefault(False)
            b.setMinimumHeight(30)
        row_b.addWidget(self.btn_deselect)
        row_b.addWidget(self.btn_remove)
        row_b.addStretch(1)
        row_b.addWidget(self.btn_plan)
        outer.addWidget(bar)
        self.bar = bar
        self._sticky = _Sticky(self.form)
        self._state()
        self._callbacks_on()

    # ── state ──
    def _state(self):
        for k, b in self.kind_buttons.items():
            b.setChecked(k == self.kind)
        if not self.sb_height.hasFocus():
            self.sb_height.blockSignals(True)
            self.sb_height.setValue(int(round(float(self.r["ceiling_height"]))))
            self.sb_height.blockSignals(False)
        if _slope_chosen(self.chosen):
            if SL.get(self.r, self.chosen[1]) is not None:
                self._slope_state(self.chosen[1])
                return
            self.chosen = None
        if self.kind == SLOPE:
            self.lbl_help.setText(_tr("Slope: click on the wall where it starts (the low side). Esc: done."))
            self.box.setVisible(False)
            self.btn_deselect.setEnabled(True)
            self.btn_remove.setEnabled(False)
            self._mark_show(None, None)
            return
        j, t = find(self.r, self.chosen) if self.chosen else (None, None)
        if t is None:
            self.chosen = None
        if self.kind in ROOM:
            text = _tr("{0}: the dashed outline on the floor shows where it goes, the cross is its "
                       "middle. Click: placed. Esc: done.").format(WI.NAMES[self.kind])
        elif self.kind:
            text = _tr("{0}: the dashed outline on the wall shows where it goes, the cross is "
                       "its middle. Click: placed. Esc: done."
                       ).format(WI.NAMES[self.kind])
        elif t is not None:
            text = _tr("Click a number in 3D or type in the fields. Esc: done.")
        else:
            text = _tr("Pick a kind, then click on a wall or the floor in 3D. A click on an item "
                       "chooses it.")
        self.lbl_help.setText(text)
        self.box.setVisible(t is not None)
        self.btn_deselect.setEnabled(t is not None or bool(self.kind))
        self.btn_remove.setEnabled(t is not None)
        if t is not None:
            self.box.setTitle(_tr("{0} on wall {1}").format(name(t), R.wall_name(self.r, j)))
            for axis, keys in (("x", WI.X_KEY), ("z", WI.Z_KEY)):
                has = axis in WI.axes(t)
                w = WI.three(self.r, j, t, axis) if has else {}
                f = WI.fixed(t, axis)
                for key in keys:
                    lbl, sb = self.fields[key]
                    lbl.setVisible(has)
                    sb.setVisible(has)
                    if has and not sb.hasFocus():
                        sb.blockSignals(True)
                        sb.setValue(int(round(w[key])))
                        sb.blockSignals(False)
                    sb.setEnabled(not (f and f[0] == key))
            self.lbl_size.setVisible(True)
            self.lbl_place.setVisible(True)
            self.btn_whole.setVisible(t["kind"] in WHOLE)
            self._extras_show(j, t)
            texts = []
            if t["id"] in self._outside_ids():
                texts.append(_tr("Does not fit: it reaches beyond the wall, the floor or the ceiling (e.g. into "
                                 "the slope). Change a value until the red outline is gone."))
            others = [o for _i, t_, o in self._overlaps() if t_.get("id") == t["id"]]
            if others:
                texts.append(_tr("Overlaps with: {0}.").format(", ".join(name(o) for o in others)))
            self.lbl_outside.setText(" ".join(texts))
            self.lbl_info.setText(self._skirting_info(j, t))
        self._mark_show(j, t)

    def _overlaps(self):
        try:
            return WI.overlaps(self.r)
        except Exception:
            return []

    def _skirting_info(self, j, t):
        """Skirting behind cabinets: which ones need a notch (info only)."""
        if t.get("kind") != "skirting":
            return ""
        try:
            import wall_items_cabinet as WK
            names_ = [n for n, _i, s_ in WI.skirting_behind(self.r, [x[:4] for x in WK.cabinets(self.doc)])
                      if s_.get("id") == t["id"]]
        except Exception:
            return ""
        if not names_:
            return ""
        return _tr("Behind {0}: notch the cabinet ({1} × {2} mm).").format(
            ", ".join(names_), int(round(WI._f(t, "height"))), int(round(WI._f(t, "depth"))))

    def _outside_ids(self):
        try:
            return {t_.get("id") for _i, t_ in WI.outside(self.r)}
        except Exception:
            return set()

    def _bad(self):
        """[(wall, item)] with a red outline: does not fit or overlaps."""
        try:
            out = list(WI.outside(self.r))
        except Exception:
            out = []
        ids = {t_.get("id") for _i, t_ in out}
        for i_, t_, _o in self._overlaps():
            if t_.get("id") not in ids:
                ids.add(t_.get("id"))
                out.append((i_, t_))
        return out

    def _slope_state(self, i):
        """The chosen slope: its values in the box, outline and numbers in 3D."""
        QtCore, QtWidgets = _qt()
        from widgets import MmSpinBox
        v = SL.values(self.r, i)
        self.lbl_help.setText(_tr("Click a number in 3D or type in the fields. Esc: done."))
        self.box.setVisible(True)
        self.box.setTitle(_tr("Slope at wall {0}").format(R.wall_name(self.r, i)))
        self.btn_deselect.setEnabled(True)
        self.btn_remove.setEnabled(True)
        for _key, (lbl, sb) in self.fields.items():
            lbl.setVisible(False)
            sb.setVisible(False)
        for w_ in (self.lbl_size, self.lbl_place, self.btn_whole):
            w_.setVisible(False)
        self.lbl_outside.setText("")
        self.lbl_info.setText("")
        key_for = (SLOPE, i, v["opposite"])
        if self._extras_for != key_for:
            self._extras_for = key_for
            while self.extras_lay.rowCount():
                self.extras_lay.removeRow(0)
            self.extra_fields = {}
            cb = QtWidgets.QCheckBox(_tr("Up to the opposite wall (two ceiling heights)"))
            cb.setObjectName("details_slope_opposite")
            cb.setChecked(v["opposite"])
            cb.setToolTip(_tr("The whole ceiling slopes: low at this wall, high at the opposite wall."))
            cb.toggled.connect(lambda on: self._later(lambda: self.slope_done("opposite", on)))
            self.extras_lay.addRow(cb)
            self.extra_fields["opposite"] = (None, cb)
            rows = [("knee", _tr("Knee wall"), _tr("Height of the wall up to where the slope starts.")),
                    ("high", _tr("High side"), _tr("Ceiling height at the opposite wall."))] if v["opposite"] else \
                   [("knee", _tr("Knee wall"), _tr("Height of the wall up to where the slope starts.")),
                    ("angle", _tr("Angle"), _tr("Pitch of the slope in degrees.")),
                    ("depth", _tr("Into the room"), _tr("How far the slope goes into the room before it meets the "
                                                       "flat ceiling."))]
            for key, text, tip in rows:
                if key == "angle":
                    sb = QtWidgets.QDoubleSpinBox()
                    sb.setDecimals(1)
                    sb.setRange(1.0, 80.0)
                    sb.setSuffix(" °")
                else:
                    sb = MmSpinBox()
                    sb.setRange(1, 99999)
                    sb.setSuffix(" mm")
                sb.setObjectName(f"details_slope_{key}")
                sb.setKeyboardTracking(False)
                sb.setToolTip(tip)
                sb._ak = ("slope", key)
                sb.installEventFilter(self._focus)
                sb.editingFinished.connect(lambda k=key, w=sb: self._later(
                    lambda: self.slope_done(k, float(w.value()))))
                lbl = QtWidgets.QLabel(text)
                self.extras_lay.addRow(lbl, sb)
                self.extra_fields[key] = (lbl, sb)
        for key, (_lbl, w_) in self.extra_fields.items():
            if key == "opposite" or w_.hasFocus():
                continue
            w_.blockSignals(True)
            w_.setValue(round(v[key], 1) if key == "angle" else int(round(v[key])))
            w_.blockSignals(False)
        self.extras.setVisible(True)
        self._mark_show(i, None, slope=True)

    def slope_done(self, key, value):
        if not _slope_chosen(self.chosen):
            return
        i = self.chosen[1]
        if key == "opposite":
            r2 = SL.opposite_set(self.r, i, bool(value))
        else:
            old = SL.values(self.r, i)
            if old is None or abs(float(old[key]) - float(value)) < (0.05 if key == "angle" else 0.5):
                return
            r2 = SL.set_(self.r, i, key, value)
        if r2 is self.r or r2 == self.r:
            self._state()
            return
        self.r = r2
        self._write()
        self._state()

    def height_done(self):
        v = float(self.sb_height.value())
        if abs(v - float(self.r["ceiling_height"])) < 0.5:
            return
        self.r = SL.height_set(self.r, v)
        self._write()
        self._state()

    def _extras_show(self, j, t):
        """The other values of the kind, made anew only for another item."""
        QtCore, QtWidgets = _qt()
        import room_view
        from widgets import MmSpinBox
        key_for = (t["id"], t["kind"], t.get("direction"), t.get("water"), j)
        if key_for != self._extras_for:
            self._extras_for = key_for
            while self.extras_lay.rowCount():
                self.extras_lay.removeRow(0)
            self.extra_fields = {}
            kind = t["kind"]
            covered = {"distance", WI._X_SIZE.get(kind, "width")}
            if "z" in WI.axes(t):
                bottom, size, _f = WI._Z[kind]
                covered |= {size, bottom or "height"}
            for key, text in room_view.FIELDS.get(kind, ()):
                if key in covered or (key == "distance2" and t.get("direction", "across") != "across"):
                    continue
                sb = MmSpinBox()
                sb.setObjectName(f"details_extra_{key}")
                sb.setRange(-2000 if (kind == "step" and key == "height") else 0, 99999)
                sb.setSuffix(" mm")
                sb.setKeyboardTracking(False)
                if key in room_view.TIPS:
                    sb.setToolTip(room_view.TIPS[key])
                if key in ("from_wall", "depth"):
                    sb._ak = ("d", key)
                    sb.installEventFilter(self._focus)
                sb.editingFinished.connect(lambda k=key, w=sb: self._later(
                    lambda: self.extra_done(k, float(w.value()))))
                lbl = QtWidgets.QLabel(text)
                self.extras_lay.addRow(lbl, sb)
                self.extra_fields[key] = (lbl, sb)
            for key, text, options in choices(t):
                cb = QtWidgets.QComboBox()
                cb.setObjectName(f"details_extra_{key}")
                for value, tx in options:
                    cb.addItem(tx, value)
                # after the signal: the change may make the rows anew (deleting
                # the box in its own signal crashes)
                cb.currentIndexChanged.connect(lambda _i, k=key, w=cb: self._later(
                    lambda: self.extra_done(k, w.currentData())))
                self.extras_lay.addRow(text, cb)
                self.extra_fields[key] = (None, cb)
            if kind in ROOM:
                # which wall it is measured from (user 2026-12-19, 1 a)
                cb = QtWidgets.QComboBox()
                cb.setObjectName("details_extra_wall")
                for i in range(R.count(self.r)):
                    cb.addItem(R.wall_name(self.r, i), i)
                cb.currentIndexChanged.connect(lambda _i, w=cb: self._later(
                    lambda: self.wall_done(w.currentData())))
                self.extras_lay.addRow(_tr("Measured from"), cb)
                self.extra_fields["wall"] = (None, cb)
            if kind in WI.REPEATABLE:
                row = QtWidgets.QWidget()
                hb = QtWidgets.QHBoxLayout(row)
                hb.setContentsMargins(0, 0, 0, 0)
                n_ = QtWidgets.QSpinBox()
                n_.setObjectName("details_repeat_count")
                n_.setRange(2, 30)
                n_.setValue(2)
                n_.setSuffix(_tr(" pieces"))
                dist = MmSpinBox()
                dist.setObjectName("details_repeat_distance")
                dist.setRange(1, 20000)
                dist.setSuffix(" mm")
                s0, s1, _z0, _z1 = WI.range_(t, self.r)
                dist.setValue(int(round((s1 - s0) if kind in ("socket", "switch") else (s1 - s0) * 2)))
                dist.setToolTip(_tr("Middle to middle, to the right."))
                go = QtWidgets.QPushButton(_tr("Repeat"))
                go.setObjectName("details_repeat")
                go.clicked.connect(lambda: self._later(lambda: self.repeat_done(n_.value(), dist.value())))
                for w_ in (n_, dist, go):
                    hb.addWidget(w_)
                self.extras_lay.addRow(_tr("In a row"), row)
                self.extra_fields["repeat"] = (None, (n_, dist, go))
        # values now
        for key, (_lbl, w_) in self.extra_fields.items():
            if key == "repeat":
                continue
            w_.blockSignals(True)
            if key == "wall":
                w_.setCurrentIndex(max(0, w_.findData(j)))
            elif isinstance(w_, QtWidgets.QComboBox):
                w_.setCurrentIndex(max(0, w_.findData(choice_value(t, key))))
            elif not w_.hasFocus():
                v = t.get(key)
                if v is None and key == "distance2":
                    v = t.get("distance", 0)
                w_.setValue(int(round(float(v or 0))))
            w_.blockSignals(False)
        self.extras.setVisible(bool(self.extra_fields))

    def _write(self):
        import room3d
        import room_floor
        R.write(self.doc, self.r)
        self.r = R.read(self.doc)
        room3d.update(self.doc)
        # cabinets onto a step (user 2026-12-20)
        if room_floor.follow(self.doc, self.r):
            self.doc.recompute()

    # ── actions ──
    def kind_set(self, kind):
        self.kind = None if self.kind == kind else kind
        if not self.kind:
            self._ghost_show(None)
        if self.kind:
            self.chosen = None
        self._state()

    def deselect(self):
        self.kind = None
        self._ghost_show(None)
        self.chosen = None
        self.lbl_warning.setText("")
        self._state()

    def remove_chosen(self):
        if _slope_chosen(self.chosen):
            self.r = SL.remove(self.r, self.chosen[1])
            self.chosen = None
            self._extras_for = None
            self._write()
        elif self.chosen:
            self.r = remove(self.r, self.chosen)
            self.chosen = None
            self._write()
        self._state()

    def field_done(self, axis, key):
        if not self.chosen:
            return
        _lbl, sb = self.fields[key]
        j, t = find(self.r, self.chosen)
        if t is None or axis not in WI.axes(t):
            return
        if abs(WI.three(self.r, j, t, axis)[key] - sb.value()) < 0.5:
            return
        self.r, warning = dim(self.r, self.chosen, axis, key, sb.value())
        self.lbl_warning.setText(
            _tr("The three values give {0} mm, it should be {1} mm.").format(
                int(round(warning["sum"])), int(round(warning["expected"]))) if warning else "")
        self._write()
        self._state()

    def extra_done(self, key, value):
        """An extra value typed or chosen."""
        if not self.chosen:
            return
        _j, t = find(self.r, self.chosen)
        if t is None:
            return
        old = choice_value(t, key) if key in ("where", "direction") else t.get(key)
        if old is not None and not isinstance(value, str) and abs(float(old) - float(value)) < 0.5:
            return
        if isinstance(value, str) and old == value:
            return
        self.r = values(self.r, self.chosen, {key: value})
        self._write()
        self._state()

    def wall_done(self, i):
        if not self.chosen or i is None:
            return
        self.r = wall_change(self.r, self.chosen, int(i))
        self._write()
        self._state()

    def whole_done(self):
        if not self.chosen or _slope_chosen(self.chosen):
            return
        self.r = whole(self.r, self.chosen)
        self.lbl_warning.setText("")
        self._write()
        self._state()

    def repeat_done(self, count_, distance):
        if not self.chosen:
            return
        self.r = repeat(self.r, self.chosen, count_, distance)
        self._write()
        self._state()

    def click(self, what):
        """What a click in 3D hit (from _mouse): ("item", id), ("wall", i, s, z),
        ("floor", x, y) or ("nothing",)."""
        if what[0] == "item":
            # on an item: it is chosen (also with a kind picked)
            self.kind = None
            self._ghost_show(None)
            self.chosen = what[1]
        elif what[0] == "slope":
            self.kind = None
            self._ghost_show(None)
            self.chosen = (SLOPE, what[1])
        elif self.kind == SLOPE and what[0] == "wall":
            # a slope on this wall (or the one there), chosen
            self.r = SL.add(self.r, what[1])
            self.kind = None
            self.chosen = (SLOPE, what[1])
            self._write()
        elif self.kind and ((what[0] == "wall" and self.kind in WALL)
                            or (what[0] == "floor" and self.kind in ROOM)):
            if what[0] == "wall":
                self.r, t = place(self.r, self.kind, *what[1:])
            else:
                self.r, t, _i = place_room(self.r, self.kind, *what[1:])
            if t is None:
                return
            # placed, then the kind ends (user 2026-12-19: the outline stayed)
            self.kind = None
            self._ghost_show(None)
            self.chosen = t["id"]
            self._write()
        elif self.kind:
            return                    # a wall thing on the floor or so: nothing
        else:
            # beside it: only deselect, never move (user 2026-12-19)
            self.chosen = None
            self.active = None
        self.lbl_warning.setText("")
        self._state()

    def target(self, ray):
        """What a click along the ray means (see click)."""
        if self.kind == SLOPE:
            hw = hit_wall(self.r, *ray)
            return ("wall",) + hw if hw is not None else ("nothing",)
        tid = pick(self.r, *ray)
        if tid is not None:
            return ("item", tid)
        if not self.kind:
            k_s = SL.hit(self.r, *ray)
            if k_s is not None:
                return ("slope", k_s)
        if self.kind in ROOM or not self.kind:
            fh = floor_hit(self.r, *ray)
            hw = hit_wall(self.r, *ray)
            if self.kind in ROOM and fh is not None:
                return ("floor",) + fh
            if hw is not None:
                return ("wall",) + hw
            if fh is not None:
                return ("floor",) + fh
            return ("nothing",)
        hw = hit_wall(self.r, *ray)
        return ("wall",) + hw if hw is not None else ("nothing",)

    def preview(self, ray):
        """(wall, item) where a click would put the picked kind, or None."""
        if self.kind == SLOPE:
            return None
        if self.kind in ROOM:
            fh = floor_hit(self.r, *ray)
            return room_spot(self.r, self.kind, *fh) if fh is not None else None
        hw = hit_wall(self.r, *ray)
        if hw is None:
            return None
        i, s, z = hw
        return i, new_at(self.r, self.kind, i, s, z)

    # ── 3D view ──
    def _view(self):
        import FreeCADGui
        try:
            return FreeCADGui.getDocument(self.doc.Name).activeView()
        except Exception:
            return None

    def _ray(self, view, pos):
        p = view.getPoint(pos[0], pos[1])
        if view.getCameraType() == "Perspective":
            c = view.getCameraNode().position.getValue()
            o = (c[0], c[1], c[2])
            d = (p.x - o[0], p.y - o[1], p.z - o[2])
        else:
            d0 = view.getViewDirection()
            d = (d0.x, d0.y, d0.z)
            o = (p.x - d[0] * 1e6, p.y - d[1] * 1e6, p.z - d[2] * 1e6)
        n = max((d[0] ** 2 + d[1] ** 2 + d[2] ** 2) ** 0.5, 1e-12)
        return o, (d[0] / n, d[1] / n, d[2] / n)

    def _callbacks_on(self):
        view = self._view()
        if view is None:
            return
        from pivy import coin
        self._cbs = [
            ("SoMouseButtonEvent", view.addEventCallbackPivy(
                coin.SoMouseButtonEvent.getClassTypeId(), self._mouse)),
            ("SoKeyboardEvent", view.addEventCallbackPivy(
                coin.SoKeyboardEvent.getClassTypeId(), self._key)),
            ("SoLocation2Event", view.addEventCallbackPivy(
                coin.SoLocation2Event.getClassTypeId(), self._hover)),
        ]
        self._cb_view = view

    def _callbacks_off(self):
        from pivy import coin
        view = getattr(self, "_cb_view", None)
        for name, cb in self._cbs:
            try:
                view.removeEventCallbackPivy(getattr(coin, name).getClassTypeId(), cb)
            except Exception:
                pass
        self._cbs = []
        self._mark_show(None, None)
        self._ghost_show(None)

    @staticmethod
    def _later(fn):
        """After the 3D event: changing the scene (outline, numbers, the room
        object) while FreeCAD still handles the mouse event crashes it (user
        2026-12-19: mouse out of the room)."""
        QtCore, _w = _qt()
        QtCore.QTimer.singleShot(0, fn)

    def _mouse(self, cb):
        from pivy import coin
        ev = cb.getEvent()
        if ev.getButton() != coin.SoMouseButtonEvent.BUTTON1:
            return
        pos = ev.getPosition().getValue()
        if ev.getState() == coin.SoMouseButtonEvent.DOWN:
            self._down = (pos[0], pos[1])
            return
        down, self._down = self._down, None
        if down is None or abs(pos[0] - down[0]) + abs(pos[1] - down[1]) > CLICK_MOVE:
            return                    # the view was turned or moved
        ray = self._ray(self._cb_view, pos)
        label = self._label_at(pos, ray)
        if label is not None:
            cb.setHandled()
            self._later(lambda: self.number_click(*label))
            return
        what = self.target(ray)
        if what[0] == "nothing":
            return
        cb.setHandled()
        self._later(lambda: self.click(what))

    def _label_at(self, pos, ray):
        """label_hit of the mouse position, or None."""
        if not self._labels:
            return None
        i = self._labels[0][2]
        ray2 = self._ray(self._cb_view, (pos[0] + 10, pos[1]))
        at = {}
        h, h2 = plane_hit(self.r, i, *ray), plane_hit(self.r, i, *ray2)
        if h is not None and h2 is not None:
            at["wall"] = (h[0], h[1], max(((h2[0] - h[0]) ** 2 + (h2[1] - h[1]) ** 2) ** 0.5 / 10.0, 1e-6))
        f, f2 = floor_point(*ray), floor_point(*ray2)
        if f is not None and f2 is not None:
            s, d = WI.on_wall(self.r, i, f[0], f[1])
            at["floor"] = (s, d, max(((f2[0] - f[0]) ** 2 + (f2[1] - f[1]) ** 2) ** 0.5 / 10.0, 1e-6))
        return label_hit(self._labels, at)

    def active_set(self, ak):
        if ak == self.active:
            return
        self.active = ak
        if _slope_chosen(self.chosen):
            self._mark_show(self.chosen[1], None, slope=True)
            return
        j, t = find(self.r, self.chosen) if self.chosen else (None, None)
        self._mark_show(j, t)

    def number_click(self, axis, key):
        """Click on a number in 3D: the cursor into its field."""
        _lbl, sb = self.fields[key] if axis in ("x", "z") else self.extra_fields.get(key, (None, None))
        if sb is not None and not hasattr(sb, "selectAll"):
            return
        if sb is None or not sb.isEnabled():
            return
        self.form.activateWindow()
        sb.setFocus()
        sb.selectAll()
        self.active_set((axis, key))

    def _hover(self, cb):
        """With a kind picked: the outline where a click would put it."""
        new = None
        if self.kind:
            pos = cb.getEvent().getPosition().getValue()
            new = self.preview(self._ray(self._cb_view, pos))
        # only the last position counts, drawn once after the events
        first = not getattr(self, "_ghost_wait", False)
        self._ghost_next = new
        self._ghost_wait = True
        if first:
            self._later(self._ghost_now)

    def _ghost_now(self):
        self._ghost_wait = False
        nxt, self._ghost_next = getattr(self, "_ghost_next", None), None
        if self._cbs:
            self._ghost_show(nxt if self.kind else None)

    def _ghost_show(self, spot):
        """Dashed outline + cross in the middle at spot (wall, item), or away."""
        view = getattr(self, "_cb_view", None)
        if view is None:
            return
        from pivy import coin
        root = view.getSceneGraph()
        if spot is None:
            if self._ghost is not None:
                root.removeChild(self._ghost)
                self._ghost = None
            return
        i, t = spot
        lines = outline(self.r, i, t)
        mx, my, mz = middle(self.r, i, t)
        s0, s1, z0, z1 = WI.range_(t, self.r)
        c = max(20.0, min(60.0, (s1 - s0) / 2.0))
        if t["kind"] in ROOM:
            _a, u, n = R.wall_normal(self.r, i)
            cross = [[(mx - u[0] * c, my - u[1] * c, mz), (mx + u[0] * c, my + u[1] * c, mz)],
                     [(mx - n[0] * c, my - n[1] * c, mz), (mx + n[0] * c, my + n[1] * c, mz)]]
        else:
            _a, u, _n = R.wall_normal(self.r, i)
            cross = [[(mx - u[0] * c, my - u[1] * c, mz), (mx + u[0] * c, my + u[1] * c, mz)],
                     [(mx, my, mz - c), (mx, my, mz + c)]]
        lines = lines + cross
        pts = [p for line in lines for p in line]
        if self._ghost is None:
            sep = coin.SoSeparator()
            col = coin.SoBaseColor()
            col.rgb = (1.0, 0.45, 0.0)
            st = coin.SoDrawStyle()
            st.lineWidth = 2
            st.linePattern = 0xF0F0
            co = coin.SoCoordinate3()
            ls = coin.SoLineSet()
            for n_ in (col, st, co, ls):
                sep.addChild(n_)
            root.addChild(sep)
            self._ghost = sep
        co, ls = self._ghost.getChild(2), self._ghost.getChild(3)
        co.point.setNum(len(pts))
        co.point.setValues(0, len(pts), pts)
        ls.numVertices.setNum(len(lines))
        ls.numVertices.setValues(0, len(lines), [len(line) for line in lines])

    def _key(self, cb):
        from pivy import coin
        ev = cb.getEvent()
        if ev.getState() == coin.SoButtonEvent.DOWN and ev.getKey() == coin.SoKeyboardEvent.ESCAPE:
            if self.kind or self.chosen:
                cb.setHandled()
                self._later(self.deselect)

    def _mark_show(self, i, t, slope=False):
        """Orange frame around the chosen item in 3D, its dimensions with
        the numbers (measured dark, the computed third grey)."""
        view = getattr(self, "_cb_view", None) or self._view()
        if view is None:
            return
        from pivy import coin
        root = view.getSceneGraph()
        if self._mark is not None:
            root.removeChild(self._mark)
            self._mark = None
        self._labels = []
        sep = coin.SoSeparator()
        # everything that does not fit: red outline, also when not chosen
        bad = self._bad()
        for i_, t_ in bad:
            g = coin.SoSeparator()
            c = coin.SoBaseColor()
            c.rgb = (0.85, 0.1, 0.1)
            st = coin.SoDrawStyle()
            st.lineWidth = 3
            lines_ = outline(self.r, i_, t_)
            pts_ = [p for line in lines_ for p in line]
            co_ = coin.SoCoordinate3()
            co_.point.setValues(0, len(pts_), pts_)
            ls_ = coin.SoLineSet()
            ls_.numVertices.setValues(0, len(lines_), [len(line) for line in lines_])
            for n_ in (c, st, co_, ls_):
                g.addChild(n_)
            sep.addChild(g)
        if t is None and not slope:
            if bad:
                root.addChild(sep)
                self._mark = sep
            return
        col = coin.SoBaseColor()
        col.rgb = (1.0, 0.5, 0.0) if slope or t.get("id") not in {t_.get("id") for _i, t_ in bad} \
            else (0.85, 0.1, 0.1)
        style = coin.SoDrawStyle()
        style.lineWidth = 4
        lines = SL.outline(self.r, i) if slope else outline(self.r, i, t)
        pts = [p for line in lines for p in line]
        co = coin.SoCoordinate3()
        co.point.setValues(0, len(pts), pts)
        ls = coin.SoLineSet()
        ls.numVertices.setValues(0, len(lines), [len(line) for line in lines])
        for n_ in (col, style, co, ls):
            sep.addChild(n_)
        font = coin.SoFont()
        font.size = 15
        sep.addChild(font)
        for axis, key, value, a, b, measured, plane in (SL.dims(self.r, i) if slope else dims(self.r, i, t)):
            if abs(b[0] - a[0]) + abs(b[1] - a[1]) + abs(b[2] - a[2]) < 1.0:
                continue
            g = coin.SoSeparator()
            on = self.active == (axis, key)
            c = coin.SoBaseColor()
            c.rgb = (1.0, 0.45, 0.0) if on else (0.1, 0.25, 0.6) if measured else (0.45, 0.45, 0.45)
            st = coin.SoDrawStyle()
            st.lineWidth = 4 if on else 2
            # line with end ticks across it, in the plane of the numbers
            tick = 40.0
            k_ = 1 if plane == "wall" else 2          # (s, z, d): the other coordinate
            du, dv = b[0] - a[0], b[k_] - a[k_]
            ln = max((du * du + dv * dv) ** 0.5, 1e-9)
            pu, pv = -dv / ln * tick, du / ln * tick

            def q(p_, fu=0.0, fv=0.0):
                p2 = list(p_)
                p2[0] += fu
                p2[k_] += fv
                return WI.world(self.r, i, p2[0], p2[1], p2[2])
            ps = [q(a, -pu, -pv), q(a, pu, pv), q(a), q(b), q(b, -pu, -pv), q(b, pu, pv)]
            co_ = coin.SoCoordinate3()
            co_.point.setValues(0, len(ps), ps)
            ls_ = coin.SoLineSet()
            ls_.numVertices.setValues(0, 3, [2, 2, 2])
            mid = tuple((a[k] + b[k]) / 2.0 for k in range(3))
            text = f"{round(value, 1):g}°" if key == "angle" else f"{value:.0f}"
            tr = coin.SoTranslation()
            lift = (0.0, 0.0, 5.0) if plane == "wall" else (0.0, 3.0, 0.0)
            tr.translation = WI.world(self.r, i, mid[0], mid[1] + lift[1], mid[2] + lift[2])
            tx = coin.SoText2()
            tx.string = text
            tx.justification = coin.SoText2.CENTER
            for n_ in (c, st, co_, ls_, tr):
                g.addChild(n_)
            if on:
                # the number being typed: orange and larger
                big = coin.SoFont()
                big.size = 22
                g.addChild(big)
            g.addChild(tx)
            sep.addChild(g)
            uv = (mid[0], mid[1]) if plane == "wall" else (mid[0], mid[2])
            self._labels.append((axis, key, i, plane, uv[0], uv[1], text))
        root.addChild(sep)
        self._mark = sep

    # ── task panel ──
    def getStandardButtons(self):
        _c, QtWidgets = _qt()
        b = QtWidgets.QDialogButtonBox.Close
        return int(getattr(b, "value", b))   # PySide6: Enum-Flag

    def reject(self):
        import FreeCADGui
        self._callbacks_off()
        FreeCADGui.Control.closeDialog()
        return True

    def accept(self):
        return self.reject()

    def to_floor_plan(self):
        """Close this panel, open the room window again."""
        import FreeCADGui
        QtCore, _w = _qt()
        self.reject()
        QtCore.QTimer.singleShot(0, lambda: FreeCADGui.runCommand("SchrankDesigner_RoofSlope", 0))


def look_at(r, i, tilt=20.0):
    """Camera rotation looking at wall i from inside the room, a bit from
    above (tilt in degrees), up stays up. -> (x, y, z) axes of the camera."""
    import math
    _a, _u, n = R.wall_normal(r, i)
    c, s = math.cos(math.radians(tilt)), math.sin(math.radians(tilt))
    d = (-n[0] * c, -n[1] * c, -s)                # view direction
    z = (-d[0], -d[1], -d[2])                     # camera looks along its -z
    x = (-n[1], n[0], 0.0)                        # along the wall, to the right
    y = (z[1] * x[2] - z[2] * x[1], z[2] * x[0] - z[0] * x[2], z[0] * x[1] - z[1] * x[0])
    return x, y, z


def open_(doc=None, wall=None):
    import FreeCAD
    import FreeCADGui
    doc = doc or FreeCAD.ActiveDocument
    if doc is None or not R.present(R.read(doc)):
        return None
    if FreeCADGui.Control.activeDialog():
        FreeCADGui.Control.closeDialog()
    panel = DetailsPanel(doc)
    FreeCADGui.Control.showDialog(panel)
    # after the room window's own "from the front" (singleShot there)
    import view3d
    try:
        from PySide2 import QtCore
    except ImportError:
        from PySide6 import QtCore
    if wall is None:
        QtCore.QTimer.singleShot(150, lambda: view3d.at_once("ViewIsometric", "ViewFit"))
    else:
        QtCore.QTimer.singleShot(150, lambda: _look(doc, int(wall)))
    return panel


def _look(doc, i):
    """3D view onto wall i from inside, the whole room in the picture."""
    import FreeCAD
    import FreeCADGui
    import view3d
    try:
        x, y, z = look_at(R.read(doc), i)
        V = FreeCAD.Vector
        view3d.look(FreeCAD.Rotation(V(*x), V(*y), V(*z), "ZXY"))
    except Exception:
        view3d.at_once("ViewIsometric", "ViewFit")
