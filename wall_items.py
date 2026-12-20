"""
wall_items.py - windows, doors, sockets, switches and water on the
walls of the room (user 2026-11-28, D472-D474).

Stored in the room of the file (room.py, key "wall_items"):
  {"<wall>": [item, ...]}, wall from 0 like the slopes.
An item (all dimensions in mm, "distance" from the corner at the start
of the wall, left as seen from inside):
  window    distance (to the left edge), width, height, sill,
            reveal (depth of the niche), window_sill (how far it sticks
            into the room, 0 = none)
  door      distance, width, height, hinge_side (left/right: where the
            hinges are, seen from inside), opens (in/out)
  socket    distance (to the middle), height (middle above the floor),
  switch    width and item_height (size, 80 x 80 per box; three side by
            side: 240 x 80; D527, user 2026-11-29, instead of count/layout)
  water     distance (middle), height (middle), width, item_height
            (60 x 60), water (supply/outflow)
  Plus (user 2026-11-28, D488), at the wall:
  box,         distance (left edge), width, height, bottom (bottom edge),
  radiator     depth (how far it stands out of the wall)
  exhaust      distance, height (middle), diameter (hole in the wall)
  skirting     distance, width, height, depth
  pipe_horizontal distance (start), width (length), height (middle),
               diameter (lies against the wall)
  and in the room (with from_wall: how far from the wall):
  drain        distance, from_wall (middle), diameter, height (stands up)
  pipe_vertical distance, from_wall (middle), diameter, floor to ceiling
  pillar       distance (left edge), width, from_wall, depth, floor to ceiling
  beam_down    distance, width, from_wall, depth, height (hangs this far
               from the ceiling), direction "across" (from wall to wall
               away from this wall, default) or "along" (along the wall)
  step         distance, width, from_wall, depth, height (+ higher, - lower
               than the floor)
Measured sides (D521-D529, user 2026-11-29): three values per direction,
across left | width | right (together the wall length), up floor |
height | ceiling (together the ceiling above the item, under a slope
the slope). Two of them were measured, the third follows. They are
stored in "size" ({"x": [[key, value], ...], "z": [...]}, the ones
typed last at the end; a third entry 0 means: not typed, only the
default value kept). The fields above (distance from the left, middle,
bottom edge) are the helper values the rest of SchrankDesigner reads;
match() recomputes them from "size" when the room changes.

Every item has an "id", so a cut-out in a back panel created from it
(D472 b) finds it again.

What they do (D472): shown in the room window, in 3D and in the overall
drawing; if a cabinet stands in front of a window or a door, a
warning; if a socket or a water connection lies behind a cabinet, a
suggested cut-out in its back panel. Running the worktop into the
window sill comes later (rules with the user).

Pure: no FreeCAD imports, testable with unittest.
"""

import math
import uuid
import i18n

_tr = i18n.translator("wall_items")

WALL_KINDS = ("window", "door", "socket", "switch", "water", "box", "radiator",
              "exhaust", "skirting", "pipe_horizontal")
ROOM_KINDS = ("drain", "pipe_vertical", "pillar", "beam_down", "step")
KINDS = WALL_KINDS + ROOM_KINDS
NAMES = {"window": _tr("Window"), "door": _tr("Door"), "socket": _tr("Socket"),
         "switch": _tr("Switch"), "water": _tr("Water"), "box": _tr("Wall box"), "radiator": _tr("Radiator"),
         "exhaust": _tr("Exhaust vent"), "skirting": _tr("Skirting board"), "pipe_horizontal": _tr("Pipe horizontal"),
         "drain": _tr("Drain"), "pipe_vertical": _tr("Pipe vertical"), "pillar": _tr("Pillar"),
         "beam_down": _tr("Beam"), "pipe": _tr("Pipe"), "step": _tr("Step")}
OPENINGS = ("window", "door")
POINTS = ("socket", "switch", "water")
# distance to the middle (otherwise to the left edge)
MIDDLE = POINTS + ("exhaust", "drain", "pipe_vertical")
# round (a cylinder in 3D, a circle in the drawing)
ROUND = ("water", "exhaust", "drain", "pipe_vertical", "pipe_horizontal")
# from the floor to the ceiling / at the ceiling
FULL = ("pipe_vertical", "pillar")
# in the way: a cabinet against them gives a warning (no rules, D488)
# the images for placing (D489: one button "pipe"; dropped in the floor
# plan it stands vertical, on a wall it lies horizontal, switchable)
WALL_IMAGES = ("window", "door", "socket", "switch", "water", "box", "radiator",
               "exhaust", "skirting")
ROOM_IMAGES = ("drain", "pipe", "pillar", "beam_down", "step")
# Items in the room: stay even at an open wall (they only measure from it, D538)
ALSO_IS_OPEN = ("drain", "pipe_vertical", "pillar", "beam_down", "step")
IMAGES = WALL_IMAGES + ROOM_IMAGES
PIPES = {"vertical": "pipe_vertical", "horizontal": "pipe_horizontal"}
# (a step is part of the floor: cabinets stand on it, user 2026-12-20)
IN_AWAY = ("box", "radiator", "pipe_horizontal", "drain", "pipe_vertical", "pillar", "beam_down")

STANDARD = {
    "window": {"distance": 500.0, "width": 1000.0, "height": 1200.0, "sill": 900.0,
                "reveal": 150.0, "window_sill": 0.0},
    "door": {"distance": 500.0, "width": 900.0, "height": 2000.0, "hinge_side": "left", "opens": "in"},
    "socket": {"distance": 500.0, "height": 1150.0, "width": 80.0, "item_height": 80.0},
    "switch": {"distance": 500.0, "height": 1050.0, "width": 80.0, "item_height": 80.0},
    "water": {"distance": 500.0, "height": 500.0, "width": 60.0, "item_height": 60.0, "water": "supply"},
    "box": {"distance": 500.0, "width": 400.0, "height": 500.0, "bottom": 1500.0, "depth": 100.0},
    "radiator": {"distance": 500.0, "width": 800.0, "height": 600.0, "bottom": 150.0, "depth": 100.0},
    "exhaust": {"distance": 500.0, "height": 2100.0, "diameter": 150.0},
    "skirting": {"distance": 0.0, "width": 1000.0, "height": 60.0, "depth": 15.0},
    "pipe_horizontal": {"distance": 500.0, "width": 1000.0, "height": 150.0, "diameter": 22.0, "from_wall": 0.0},
    "drain": {"distance": 500.0, "from_wall": 60.0, "diameter": 50.0, "height": 100.0},
    "pipe_vertical": {"distance": 500.0, "from_wall": 60.0, "diameter": 110.0},
    "pillar": {"distance": 500.0, "width": 400.0, "from_wall": 0.0, "depth": 400.0},
    # 150 x 150 (user 2026-11-29); at the top at the flat ceiling, a
    # slope cuts it off; "slope": it follows the slope
    "beam_down": {"distance": 0.0, "width": 150.0, "from_wall": 0.0, "depth": 1000.0, "height": 150.0,
                 "direction": "across", "top": "ceiling"},
    # options "heights" (step | floor) and "ceiling" (stays | follows): not here,
    # the survey catalog is made from this; missing = the first choice
    "step": {"distance": 0.0, "width": 1000.0, "from_wall": 0.0, "depth": 1000.0, "height": 150.0},
}

SOCKET = 80.0                 # frame of one socket (mm), per piece side by side
WATER_D = 60.0             # space around a water connection
SOCKET_DEPTH = 10.0           # this far a socket stands out of the wall
CUT_OUT_MARGIN = 10.0      # cut-out in the back panel: gap all round
AT_THE_WALL = 60.0          # back this close to the wall: stands against it


def new(kind, **values):
    if kind == "pipe":
        kind = PIPES.get(values.pop("direction", "vertical"), "pipe_vertical")
    t = dict(STANDARD[kind], kind=kind, id=uuid.uuid4().hex[:8])
    t.update(values)
    return t


# Items that can be repeated in a row (beam, pillar, ...)
REPEATABLE = ("beam_down", "pillar", "pipe_vertical", "box", "socket", "switch")


def repeat(t, count_, distance):
    """count_ - 1 copies of t, each distance (middle to middle) further along
    the wall; each one its own item (own id), to be changed one by one
    later (D494)."""
    out = []
    for k in range(1, max(1, int(count_))):
        new_t = dict(t, id=uuid.uuid4().hex[:8], distance=float(t.get("distance", 0) or 0) + k * float(distance))
        if t.get("distance2") is not None:
            new_t["distance2"] = float(t["distance2"]) + k * float(distance)
        out.append(new_t)
    return out


def all_(r):
    """{wall: [item]} (wall as int), only valid items."""
    raw = (r or {}).get("wall_items") or {}
    out = {}
    for k, list_ in (raw.items() if isinstance(raw, dict) else []):
        try:
            w = int(k)
        except (TypeError, ValueError):
            continue
        parts = [dict(STANDARD.get(t.get("kind"), {}), **t) for t in (list_ or [])
                 if isinstance(t, dict) and t.get("kind") in KINDS]
        if parts:
            out[w] = parts
    return out


def at_wall(r, i):
    return all_(r).get(int(i), [])


def set_(r, i, parts):
    """New room (copy) with these items on wall i."""
    raw = {str(k): v for k, v in all_(r).items()}
    if parts:
        raw[str(int(i))] = parts
    else:
        raw.pop(str(int(i)), None)
    return dict(r, wall_items=raw)


def _f(t, k):
    try:
        return float(t.get(k, STANDARD.get(t.get("kind"), {}).get(k, 0)) or 0)
    except (TypeError, ValueError):
        return 0.0


def range_(t, r=None):
    """(s0, s1, z0, z1) along the wall and in height (r: for the
    ceiling with pillar, vertical pipe, beam; without r 2500). With r the
    heights of a wall item above a step count from the step floor
    (user 2026-12-20): z here is world height."""
    out = _range(t, r)
    if r is None or t.get("kind") in ROOM_KINDS or not _has_steps(r):
        return out
    i = _wall_of(r, t)
    if i is None:
        return out
    up = lift(r, i, t)
    return (out[0], out[1], out[2] + up, out[3] + up) if up else out


def _has_steps(r):
    return any(t.get("kind") == "step" for parts in all_(r).values() for t in parts)


def _wall_of(r, t):
    tid = t.get("id")
    if tid is None:
        return None
    for i, parts in all_(r).items():
        if any(x.get("id") == tid for x in parts):
            return i
    return None


# ── Steps as floor levels (user 2026-12-20) ──────────────────────────────
# A step raises (+) or lowers (-) the floor in its area. Options on the step:
#   "ceiling": "stays" (measured from the main floor) | "follows" (moves with)
#   "heights": "step" (wall items above it count from the step floor) | "floor"

def _in_poly(poly, x, y):
    inside = False
    n = len(poly)
    for k in range(n):
        (x1, y1), (x2, y2) = poly[k], poly[(k + 1) % n]
        if (y1 > y) != (y2 > y):
            xc = x1 + (y - y1) * (x2 - x1) / (y2 - y1)
            if xc > x:
                inside = not inside
    return inside


def step_at(r, x, y):
    """The step whose area holds (x, y), or None."""
    for i, parts in all_(r).items():
        for t in parts:
            if t.get("kind") == "step" and any(_in_poly(p, x, y) for p in floor_plan(r, i, t)):
                return t
    return None


def floor_at(r, x, y):
    """Floor height at (x, y): 0 or the height of the step there."""
    t = step_at(r, x, y)
    return _f(t, "height") if t is not None else 0.0


def ceiling_up(r, x, y):
    """How much the ceiling moves at (x, y): the step height where the
    ceiling follows the step, else 0."""
    t = step_at(r, x, y)
    return _f(t, "height") if t is not None and t.get("ceiling", "stays") == "follows" else 0.0


def lift(r, i, t):
    """How high the floor is under wall item t at wall i: the step height
    if a step lies there and counts the heights (default), else 0."""
    if r is None or t.get("kind") in ROOM_KINDS:
        return 0.0
    s0, s1, _z0, _z1 = _range(t, r)
    x, y, _z = world(r, i, (s0 + s1) / 2.0, 0.0, 5.0)
    st = step_at(r, x, y)
    if st is None or st.get("heights", "step") != "step":
        return 0.0
    return _f(st, "height")


def _range(t, r=None):
    a = float(t.get("distance", 0))
    kind = t.get("kind")
    ceiling = float(r["ceiling_height"]) if r else 2500.0
    if kind in ("box", "radiator"):
        z0 = _f(t, "bottom")
        return a, a + _f(t, "width"), z0, z0 + _f(t, "height")
    if kind == "skirting":
        return a, a + _f(t, "width"), 0.0, _f(t, "height")
    if kind == "pipe_horizontal":
        d, z = _f(t, "diameter"), _f(t, "height")
        return a, a + _f(t, "width"), z - d / 2.0, z + d / 2.0
    if kind == "exhaust":
        d, z = _f(t, "diameter"), _f(t, "height")
        return a - d / 2.0, a + d / 2.0, z - d / 2.0, z + d / 2.0
    if kind == "drain":
        d = _f(t, "diameter")
        return a - d / 2.0, a + d / 2.0, 0.0, _f(t, "height")
    if kind == "pipe_vertical":
        d = _f(t, "diameter")
        return a - d / 2.0, a + d / 2.0, 0.0, ceiling
    if kind == "pillar":
        return a, a + _f(t, "width"), 0.0, ceiling
    if kind == "beam_down":
        return a, a + _f(t, "width"), ceiling - _f(t, "height"), ceiling
    if kind == "step":
        h = _f(t, "height")
        return a, a + _f(t, "width"), min(0.0, h), max(0.0, h)
    if kind == "window":
        z0 = float(t.get("sill", 0))
        return a, a + float(t["width"]), z0, z0 + float(t["height"])
    if kind == "door":
        return a, a + float(t["width"]), 0.0, float(t["height"])
    # Socket, switch, water: size width x item_height around the middle (D527)
    w, h = _f(t, "width"), _f(t, "item_height")
    z = float(t.get("height", 0))
    return a - w / 2.0, a + w / 2.0, z - h / 2.0, z + h / 2.0


def depth(t):
    """(d0, d1): how far the item reaches from the wall into the room."""
    kind = t.get("kind")
    if kind in ("box", "radiator", "skirting"):
        return 0.0, _f(t, "depth")
    if kind == "pipe_horizontal":
        # also in front of the wall (user 2026-11-29)
        vw = _f(t, "from_wall")
        return vw, vw + _f(t, "diameter")
    if kind in ("drain", "pipe_vertical"):
        vw, d = _f(t, "from_wall"), _f(t, "diameter")
        return vw - d / 2.0, vw + d / 2.0
    if kind in ("pillar", "beam_down", "step"):
        vw = _f(t, "from_wall")
        return vw, vw + _f(t, "depth")
    if kind in ("socket", "switch"):
        return 0.0, SOCKET_DEPTH
    if kind == "water":
        return 0.0, min(_f(t, "width"), _f(t, "item_height"))
    return 0.0, 0.0


def offset(t):
    """Skewed beam (D496): how far the other end is offset against the start
    along the wall (distance2 - distance, measured from the same side);
    0 = straight."""
    if t.get("kind") != "beam_down" or t.get("direction", "across") != "across":
        return 0.0
    a2 = t.get("distance2")
    if a2 is None:
        return 0.0
    return float(a2) - float(t.get("distance", 0) or 0)


def follows_slope(t):
    """Beam follows the slope (otherwise: at the flat ceiling, cut off by
    the slope; user 2026-11-29). Also "slope_only"."""
    return t.get("kind") == "beam_down" and t.get("top") in ("slope", "slope_only")


def only_slope(t):
    """Beam only under the slope: it follows the slope and ends where the
    flat ceiling starts (user 2026-11-29)."""
    return t.get("kind") == "beam_down" and t.get("top") == "slope_only"


def _slope_z(r, x, y):
    """Height of the lowest slope at (x, y), without the flat ceiling; None
    without a slope."""
    import room
    zs = [h0 + kx * x + ky * y for h0, kx, ky in
          (room.plane_world(r, k, sw) for k, sw in room.slopes(r))]
    return min(zs) if zs else None


def _only_top_bottom(r, x, y, h):
    """"only under the slope": (top, bottom) at (x, y). The beam runs
    up the slope until it meets the flat ceiling; None where it
    is not."""
    dh = float(r["ceiling_height"])
    zs = _slope_z(r, x, y)
    if zs is None or zs - h >= dh - 0.5:
        return None
    return min(zs, dh), zs - h


def beam_z(r, i, t, only_d=None):
    """(z_bottom, z_top) of the beam over its floor plan; only_d: only
    the corners this far from wall i (e.g. at the wall). At the flat
    ceiling, or (follows_slope) under the slope."""
    import room
    h = _f(t, "height")
    if not follows_slope(t):
        dh = float(r["ceiling_height"])
        return dh - h, dh
    zs, bottom_n = [], []
    d0, d1 = depth(t)
    v = offset(t)
    for a, b in pieces(r, i, t):
        for s_, d_ in ((a, d0), (b, d0), (b + v, d1), (a + v, d1)):
            if only_d is not None and abs(d_ - only_d) > 1.0:
                continue
            x, y, _z = world(r, i, s_, 0.0, d_)
            if only_slope(t):
                ou = _only_top_bottom(r, x, y, h)
                if ou is not None:
                    zs.append(ou[0])
                    bottom_n.append(ou[1])
                continue
            zs.append(room.ceiling_at(r, x, y))
    if only_slope(t) and bottom_n:
        return min(bottom_n), max(zs)
    if not zs:
        if only_d is not None:
            return beam_z(r, i, t)
        zs = [float(r["ceiling_height"])]
    return min(zs) - h, max(zs)


def floor_plan(r, i, t):
    """Floor plan of the item as polygons in world xy: [[(x, y), ...]], one
    per piece (skirting split at doors); a skewed beam is a
    parallelogram."""
    d0, d1 = depth(t)
    v = offset(t)
    out = []
    for a, b in pieces(r, i, t):
        corners = ((a, d0), (b, d0), (b + v, d1), (a + v, d1))
        out.append([world(r, i, s_, 0.0, d_)[:2] for s_, d_ in corners])
    return out


def in_away(r, cabinets):
    """A cabinet touches an item (box, radiator, pipe, drain, pillar, beam):
    [(name, wall, item)]. Only show and warn, no rules (user 2026-11-28,
    D488). cabinets as in before_openings."""
    import room
    out = []
    for i, parts in sorted(all_(r).items()):
        if i >= room.count(r):
            continue
        for t in parts:
            if t.get("kind") not in IN_AWAY:
                continue
            s0, s1, z0, z1 = range_(t, r)
            if t.get("kind") == "beam_down":
                z0, z1 = beam_z(r, i, t)
            d0, d1 = depth(t)
            v = offset(t)
            for name, gr, kz0, kz1 in cabinets:
                a, b, k0, k1 = _cabinet_at(r, i, gr)
                if k1 <= d0 + 1.0 or k0 >= d1 - 1.0:
                    continue
                # skewed: along the wall where the cabinet stands
                if abs(v) > 0.1 and d1 - d0 > 1.0:
                    f0 = (max(k0, d0) - d0) / (d1 - d0)
                    f1 = (min(k1, d1) - d0) / (d1 - d0)
                    t0, t1 = s0 + v * min(f0, f1), s1 + v * max(f0, f1)
                    if v < 0:
                        t0, t1 = s0 + v * max(f0, f1), s1 + v * min(f0, f1)
                else:
                    t0, t1 = s0, s1
                if b <= t0 + 1.0 or a >= t1 - 1.0:
                    continue
                if kz1 <= z0 + 1.0 or kz0 >= z1 - 1.0:
                    continue
                out.append((name, i, t))
    return out


def beam_rotate(r, i, t, direction):
    """Beam across (from wall i to the opposite wall) or along
    (along the whole wall), through its middle."""
    import room
    s0, s1, _z0, _z1 = range_(t, r)
    d0, d1 = depth(t)
    sm, dm = (s0 + s1) / 2.0, (d0 + d1) / 2.0
    w = min(s1 - s0, d1 - d0)            # width of the beam stays
    t = {k: v for k, v in t.items() if k != "distance2"}     # straight again
    if direction == "along":
        return dict(t, direction="along", distance=0.0, width=round(room.wall_length(r, i)),
                    from_wall=round(max(0.0, dm - w / 2.0)), depth=w)
    return dict(t, direction="across", distance=round(max(0.0, sm - w / 2.0)), width=w, from_wall=0.0,
                depth=round(room.depth_until_wall(r, i, sm)))


def pieces(r, i, t):
    """[(s0, s1)] of an item along the wall; the skirting is interrupted at
    the doors of the same wall (user 2026-11-28)."""
    s0, s1, _z0, _z1 = range_(t, r)
    if t.get("kind") != "skirting":
        return [(s0, s1)]
    parts = [(s0, s1)]
    for o in at_wall(r, i):
        if o.get("kind") != "door":
            continue
        a, b, _y0, _y1 = range_(o, r)
        new = []
        for x0, x1 in parts:
            if b <= x0 or a >= x1:
                new.append((x0, x1))
                continue
            if a > x0 + 1.0:
                new.append((x0, a))
            if b < x1 - 1.0:
                new.append((b, x1))
        parts = new
    return parts


def direction_switch(t, direction):
    """Pipe vertical <-> horizontal (same id, wall, middle along the wall and
    diameter; user 2026-12-20: one pipe button, turned in the panel). The
    vertical pipe stands where the horizontal one lay against the wall."""
    kind = PIPES.get(direction)
    if kind is None or t.get("kind") == kind or t.get("kind") not in PIPES.values():
        return t
    new_t = dict(STANDARD[kind], kind=kind, id=t.get("id"))
    d = _f(t, "diameter")
    new_t["diameter"] = d
    s0, s1, _z0, _z1 = _range(t)
    sm = (s0 + s1) / 2.0
    if kind == "pipe_vertical":
        new_t["distance"] = round(sm, 1)
        new_t["from_wall"] = round(_f(t, "from_wall") + d / 2.0, 1)
    else:
        w = _f(new_t, "width")
        new_t["distance"] = round(max(0.0, sm - w / 2.0), 1)
        new_t["from_wall"] = round(max(0.0, _f(t, "from_wall") - d / 2.0), 1)
    return new_t


def is_drain(t):
    """A drain: in the floor (kind drain) or in the wall (water, outflow)."""
    return t.get("kind") == "drain" or (t.get("kind") == "water" and t.get("water") == "outflow")


def drain_switch(t, where):
    """Drain in the floor <-> in the wall (user 2026-12-20, 2 a). In the wall
    it is the water connection with kind outflow; id, wall and middle stay."""
    if not is_drain(t) or where not in ("floor", "wall"):
        return t
    if (where == "wall") == (t.get("kind") == "water"):
        return t
    if where == "wall":
        new_t = dict(STANDARD["water"], kind="water", water="outflow", id=t.get("id"))
    else:
        new_t = dict(STANDARD["drain"], kind="drain", id=t.get("id"))
    new_t["distance"] = t.get("distance", new_t["distance"])
    return new_t


# not checked for overlaps: the skirting is interrupted at doors and lies
# under everything; things in the room are measured differently
NO_OVERLAP = ("skirting",)


def overlaps(r):
    """[(wall, item, other)]: two things on the same wall overlap (e.g. a
    door and a window; user 2026-12-20). Each pair twice (both ways)."""
    import room
    out = []
    for i, parts in sorted(all_(r).items()):
        if i >= room.count(r):
            continue
        ps = [t for t in parts if t.get("kind") in WALL_KINDS and t.get("kind") not in NO_OVERLAP]
        rs = [range_(t, r) for t in ps]
        for a, t in enumerate(ps):
            for b, o in enumerate(ps):
                if a == b:
                    continue
                s0, s1, z0, z1 = rs[a]
                o0, o1, y0, y1 = rs[b]
                if min(s1, o1) - max(s0, o0) > 1.0 and min(z1, y1) - max(z0, y0) > 1.0:
                    out.append((i, t, o))
    return out


def skirting_behind(r, cabinets):
    """Skirting boards behind cabinets that stand at the wall: [(name, wall,
    skirting)]. Only for planning: the cabinet gets a notch, nothing moves
    and no warning (user 2026-12-20, 3 a). cabinets as in before_openings."""
    import room
    out = []
    for i, parts in sorted(all_(r).items()):
        if i >= room.count(r):
            continue
        for t in parts:
            if t.get("kind") != "skirting":
                continue
            _s0, _s1, z0, z1 = range_(t, r)
            d1 = _f(t, "depth")
            for name, gr, kz0, kz1 in cabinets:
                a, b, k0, _k1 = _cabinet_at(r, i, gr)
                if k0 >= d1 - 0.5 or k0 < -AT_THE_WALL:
                    continue
                if kz0 >= z1 - 0.5 or kz1 <= z0 + 0.5:
                    continue
                if any(min(b, p1) - max(a, p0) > 1.0 for p0, p1 in pieces(r, i, t)):
                    out.append((name, i, t))
    return out


def frame(t):
    """(columns, rows) of the sockets in the picture: the size divided into
    80 frames (D527: only the size is entered)."""
    return (max(1, int(round(_f(t, "width") / SOCKET))), max(1, int(round(_f(t, "item_height") / SOCKET))))


def count(t):
    """Sockets in the group (columns x rows)."""
    sp, re = frame(t)
    return sp * re


def outside(r):
    """[(wall, item)]: windows, doors, sockets that do not lie fully on the
    wall (beyond the ends, below the floor, above the ceiling at the
    wall, e.g. into a slope)."""
    import room
    out = []
    for i, parts in sorted(all_(r).items()):
        if i >= room.count(r):
            continue
        a, u, n = room.wall_normal(r, i)
        l = room.wall_length(r, i)
        for t in parts:
            s0, s1, z0, z1 = range_(t, r)
            # a step down lies below the floor on purpose (user 2026-12-20)
            if s0 < -0.5 or s1 > l + 0.5 or (z0 < -0.5 and t.get("kind") != "step"):
                out.append((i, t))
                continue
            if t.get("kind") in ROOM_KINDS:
                continue        # stands in the room, the ceiling cuts it (pillar)
            for k in range(11):
                s_ = min(max(s0 + (s1 - s0) * k / 10.0, 1.0), l - 1.0)
                if z1 > room.ceiling_at(r, a[0] + u[0] * s_ + n[0], a[1] + u[1] * s_ + n[1]) + 0.5:
                    out.append((i, t))
                    break
    return out


def text(t):
    """Short name for lists and warnings."""
    kind = t.get("kind")
    n = NAMES.get(kind, kind)
    if kind in POINTS and kind != "water" and count(t) > 1:
        n = _tr("{0} {1}-fold").format(n, count(t))
    if kind == "water":
        n = (_tr("{0} (outflow)") if t.get("water") == "outflow" else _tr("{0} (supply)")).format(n)
    return n


# ── Position in the room ──────────────────────────────────────────────────

def _wall(r, i):
    import room
    return room.wall_normal(r, i)


def world(r, i, s, z=0.0, d=0.0):
    """Point at wall i: s along the wall, z up, d into the room."""
    a, u, n = _wall(r, i)
    return (a[0] + u[0] * s + n[0] * d, a[1] + u[1] * s + n[1] * d, z)


def corners_world(r, i, t):
    """Four corners of the item on the wall face (bottom left, bottom right,
    top right, top left)."""
    s0, s1, z0, z1 = range_(t, r)
    return [world(r, i, s0, z0), world(r, i, s1, z0), world(r, i, s1, z1), world(r, i, s0, z1)]


# standing in the room, also visible in the views of the other walls
IN_ROOM_VISIBLE = ("beam_down", "pillar", "pipe_vertical")


def before_wall(r, i, t, j):
    """Item t (at wall i) seen from wall j: (s0, s1, z0, z1, d_min)
    or None if it lies behind the wall. d_min: distance from wall j
    (0: stands against it)."""
    _s0, _s1, z0, z1 = range_(t, r)
    world_pts = [(x, y) for poly in floor_plan(r, i, t) for x, y in poly]
    pts = [on_wall(r, j, x, y) for x, y in world_pts]
    if follows_slope(t):
        z0, z1 = beam_z(r, i, t)
    if not pts:
        return None
    ds = [d for _s, d in pts]
    if max(ds) <= 1.0:
        return None
    if min(ds) <= 1.0:
        # stands at wall j: only where it meets it (skewed: only the end there)
        ss = [s_ for s_, d_ in pts if d_ <= min(ds) + 1.0]
    else:
        ss = [s_ for s_, _d in pts]
    if follows_slope(t) and min(ds) <= 1.0:
        # at wall j: height of the ceiling there
        import room
        zs = [room.ceiling_at(r, x, y) for (x, y), (_s, d_) in zip(world_pts, pts) if d_ <= min(ds) + 1.0]
        z0, z1 = min(zs) - _f(t, "height"), max(zs)
    return min(ss), max(ss), z0, z1, max(0.0, min(ds))


def outline_before(r, i, t, j, n=24):
    """Outline of the beam that follows the slope, seen from wall j:
    [[(s, z), ...]], one convex hull per short section along its long
    side (together a band under the ceiling)."""
    import room
    h = _f(t, "height")
    d0, d1 = depth(t)
    v = offset(t)
    out = []
    for a, b in pieces(r, i, t):
        along_d = (d1 - d0) >= (b - a)
        for k in range(n):
            f0, f1 = k / float(n), (k + 1) / float(n)
            if along_d:
                corners = []
                for f in (f0, f1):
                    d_ = d0 + (d1 - d0) * f
                    corners += [(a + v * f, d_), (b + v * f, d_)]
            else:
                corners = [(a + (b - a) * f, d_) for f in (f0, f1) for d_ in (d0, d1)]
            pts = []
            for s_, d_ in corners:
                x, y, _z = world(r, i, s_, 0.0, d_)
                sv, _dv = on_wall(r, j, x, y)
                if only_slope(t):
                    # up the slope to the flat ceiling
                    ou = _only_top_bottom(r, x, y, h)
                    if ou is not None:
                        pts += [(sv, ou[0]), (sv, ou[1])]
                    continue
                zc = room.ceiling_at(r, x, y)
                pts += [(sv, zc), (sv, zc - h)]
            if len(pts) >= 3:
                out.append(_hull(pts))
    return out


def _hull(pts):
    """Convex hull (monotone chain), counter-clockwise."""
    p = sorted(set((round(a, 3), round(b, 3)) for a, b in pts))
    if len(p) < 3:
        return p

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
    bottom, top = [], []
    for q in p:
        while len(bottom) >= 2 and cross(bottom[-2], bottom[-1], q) <= 0:
            bottom.pop()
        bottom.append(q)
    for q in reversed(p):
        while len(top) >= 2 and cross(top[-2], top[-1], q) <= 0:
            top.pop()
        top.append(q)
    return bottom[:-1] + top[:-1]


def on_wall(r, i, x, y):
    """(s, d) of a world point relative to wall i: along it and into the room."""
    a, u, n = _wall(r, i)
    dx, dy = x - a[0], y - a[1]
    return dx * u[0] + dy * u[1], dx * n[0] + dy * n[1]


# ── Split wall / remove corner: the items move along ──────────────────────

def to_split(r_old, i, at):
    """wall items after room.wall_split(r_old, i, at): what lies behind the new
    corner (at mm along the wall) goes to the new wall i+1."""
    out = {}
    for w, parts in all_(r_old).items():
        if w < i:
            out.setdefault(str(w), []).extend(parts)
        elif w > i:
            out.setdefault(str(w + 1), []).extend(parts)
        else:
            for t in parts:
                if range_(t)[0] >= at - 1e-6:
                    out.setdefault(str(i + 1), []).append(dict(t, distance=float(t["distance"]) - at))
                else:
                    out.setdefault(str(i), []).append(t)
    return out


def to_corner_away(r_old, i, n, length_i):
    """wall items after room.corner_remove(r_old, i): wall i and the next one
    become one; the items of the next one move by the length of wall i."""
    k = (i + 1) % n

    def f(j):
        if k == 0:
            return n - 2 if j in (0, n - 1) else j - 1
        if j == i + 1:
            return i
        return j if j <= i else j - 1
    out = {}
    for w, parts in all_(r_old).items():
        target = str(f(w))
        for t in parts:
            if w == k:
                t = dict(t, distance=float(t["distance"]) + length_i)
            out.setdefault(target, []).append(t)
    return out


def renumber(r_old, numbers):
    """Only new numbers (offset wall: the walls keep their length)."""
    out = {}
    for w, parts in all_(r_old).items():
        if w in numbers:
            out.setdefault(str(numbers[w]), []).extend(parts)
    return out


# ── Cabinets in front and behind ──────────────────────────────────────────

def _cabinet_at(r, i, floor_plan):
    """(s0, s1, d_min, d_max) of a cabinet floor plan relative to wall i."""
    pts = [on_wall(r, i, x, y) for x, y in floor_plan]
    ss, ds = [p[0] for p in pts], [p[1] for p in pts]
    return min(ss), max(ss), min(ds), max(ds)


def before_openings(r, cabinets):
    """Warnings: a cabinet stands in front of a window or a door.
    cabinets = [(name, floor plan [(x, y)] *4, z0, z1)] in world mm."""
    import room
    out = []
    for i, parts in sorted(all_(r).items()):
        if i >= room.count(r):
            continue
        for t in parts:
            if t.get("kind") not in OPENINGS:
                continue
            s0, s1, z0, z1 = range_(t, r)
            for name, gr, kz0, kz1 in cabinets:
                a, b, d0, d1 = _cabinet_at(r, i, gr)
                if t["kind"] == "window":
                    deep = max(float(t.get("window_sill", 0) or 0), AT_THE_WALL)
                else:
                    # Door: if it opens inwards, it needs its width
                    deep = float(t["width"]) if t.get("opens") != "out" else AT_THE_WALL
                if d1 < -1.0 or d0 > deep:
                    continue
                if b <= s0 + 1.0 or a >= s1 - 1.0:
                    continue
                if kz1 <= z0 + 1.0 or kz0 >= z1 - 1.0:
                    continue
                out.append((name, i, t))
    return out


def behind_cabinets(r, cabinets):
    """Sockets and water behind a cabinet that stands with its back to the
    wall: [(name, wall, item, s, z)] (s, z: middle at the wall)."""
    import room
    out = []
    for i, parts in sorted(all_(r).items()):
        if i >= room.count(r):
            continue
        for t in parts:
            if t.get("kind") not in ("socket", "water"):
                continue
            s0, s1, z0, z1 = range_(t, r)
            sm, zm = (s0 + s1) / 2.0, (z0 + z1) / 2.0
            for name, gr, kz0, kz1 in cabinets:
                a, b, d0, _d1 = _cabinet_at(r, i, gr)
                if d0 > AT_THE_WALL or d0 < -1.0:
                    continue
                if not (a + 1.0 < sm < b - 1.0 and kz0 + 1.0 < zm < kz1 - 1.0):
                    continue
                out.append((name, i, t, sm, zm))
    return out


def cut_out_dims(t):
    """(shape, width, height) of the cut-out in the back panel for an item."""
    s0, s1, z0, z1 = range_(t)
    if t.get("kind") == "water":
        d = min(s1 - s0, z1 - z0)
        return "round", d + 2 * CUT_OUT_MARGIN, d + 2 * CUT_OUT_MARGIN
    return "rect", (s1 - s0) + 2 * CUT_OUT_MARGIN, (z1 - z0) + 2 * CUT_OUT_MARGIN


def angle_the_wall(r, i):
    _a, u, _n = _wall(r, i)
    return math.degrees(math.atan2(u[1], u[0]))


# ── Measured sides (D521-D529) ────────────────────────────────────────────
#
# Three values per direction, two measured, the third follows:
#   "x": left  | width  | right      sum = wall length
#   "z": floor | height | ceiling    sum = ceiling above the item
# "width"/"height" here always mean the size of the item (for the socket
# width/item_height, for the pipe the diameter). Some directions have a
# fixed value (door and skirting stand on the floor: floor = 0).

X_KEY = ("left", "width", "right")
Z_KEY = ("floor", "height", "ceiling")
WARNING_FROM = 5.0            # mm (D528)

# Size field per kind and direction; if a direction is missing, it does not exist
_X_SIZE = {"exhaust": "diameter", "drain": "diameter", "pipe_vertical": "diameter"}
_Z = {
    # kind: (field of the bottom edge or None (middle/fixed), size field, fixed)
    "window": ("sill", "height", None),
    "box": ("bottom", "height", None),
    "radiator": ("bottom", "height", None),
    "socket": (None, "item_height", None),
    "switch": (None, "item_height", None),
    "water": (None, "item_height", None),
    "exhaust": (None, "diameter", None),
    "pipe_horizontal": (None, "diameter", None),
    "door": (None, "height", ("floor", 0.0)),
    "skirting": (None, "height", ("floor", 0.0)),
}


def axes(t):
    """Directions the item has: ("x",) or ("x", "z")."""
    return ("x", "z") if t.get("kind") in _Z else ("x",)


def fixed(t, axis):
    """(key, value) of a fixed value of the direction, or None."""
    return _Z[t["kind"]][2] if axis == "z" and t.get("kind") in _Z else None


def _size_x(t):
    return _f(t, _X_SIZE.get(t.get("kind"), "width"))


def _ceiling_over(r, i, t):
    """Ceiling above the middle of the item (under a slope the
    slope, D522)."""
    import room
    s0, s1, _z0, _z1 = _range(t, r)
    x, y, _z = world(r, i, (s0 + s1) / 2.0, 0.0, 0.0)
    # the step (ceiling following it) a little into the room: at the wall
    # itself the edge of its area lies
    x5, y5, _z = world(r, i, (s0 + s1) / 2.0, 0.0, 5.0)
    return room.ceiling_at(r, x, y) - ceiling_up(r, x, y) + ceiling_up(r, x5, y5)


def sum_(r, i, t, axis):
    """Wall length (x) or ceiling above the item (z)."""
    import room
    return room.wall_length(r, i) if axis == "x" else _ceiling_over(r, i, t)


def three(r, i, t, axis):
    """The three values of the direction from the helper values: {key: value}."""
    g = sum_(r, i, t, axis)
    s0, s1, z0, z1 = range_(t, r)
    if axis == "x":
        return {"left": s0, "width": s1 - s0, "right": g - s1}
    # floor: from the step floor if the item stands above a step (world z0
    # minus the step); ceiling: what is left up to the real ceiling
    up = lift(r, i, t)
    return {"floor": z0 - up, "height": z1 - z0, "ceiling": g - z1}


def measured(t, axis):
    """Measured keys of the direction, oldest first. Without data:
    as before (left + width, floor + height)."""
    m = ((t.get("size") or {}).get(axis)) or []
    ks = [e[0] for e in m if e[0] in (X_KEY if axis == "x" else Z_KEY)]
    f = fixed(t, axis)
    if f:
        ks = [k for k in ks if k != f[0]][-1:] or ["height"]
        return [f[0]] + ks
    if len(ks) >= 2:
        return ks[-2:]
    # nothing typed yet: what drops out first on the next typing?
    # Socket, water, round items: the position (the size is standard);
    # otherwise the size (window left + right measured: the width follows)
    if t.get("kind") in MIDDLE:
        start = ["left", "width"] if axis == "x" else ["floor", "height"]
    else:
        start = ["width", "left"] if axis == "x" else ["height", "floor"]
    for k in ks:            # a single typed value counts as the newest
        start = [x for x in start if x != k] + [k]
    return start[-2:]


def _set_helper_values(t, axis, left_bottom, size):
    """Set helper values from bottom edge/left edge and size."""
    kind = t.get("kind")
    t = dict(t)
    if axis == "x":
        field = _X_SIZE.get(kind, "width")
        t[field] = round(size, 1)
        t["distance"] = round(left_bottom + (size / 2.0 if kind in MIDDLE else 0.0), 1)
        return t
    bottom, gfield, _f_ = _Z[kind]
    t[gfield] = round(size, 1)
    if bottom:
        t[bottom] = round(left_bottom, 1)
    elif _f_ is None:
        t["height"] = round(left_bottom + size / 2.0, 1)     # middle
    return t


def _resolve(values, g):
    """Two known of (a, b, c) with a + b + c = g -> (a, b, c)."""
    a, b, c = (values.get(k_) for k_ in ("a", "b", "c"))
    if a is None:
        a = g - b - c
    elif b is None:
        b = g - a - c
    elif c is None:
        c = g - a - b
    return a, max(b, 0.0), c


def match_part(r, i, t):
    """Helper values of an item from its measured sides (only if it has
    any; otherwise unchanged)."""
    m = t.get("size") or {}
    if not m:
        return t
    for axis in axes(t):
        if not m.get(axis):
            continue
        ks = measured(t, axis)
        value = {e[0]: e[1] for e in m.get(axis)}
        f = fixed(t, axis)
        if f:
            value[f[0]] = f[1]
        names = X_KEY if axis == "x" else Z_KEY
        known = {"abc"[names.index(k)]: float(value[k]) for k in ks if k in value}
        if len(known) < 2:
            continue
        a, b, _c = _resolve(known, sum_(r, i, t, axis))
        t = _set_helper_values(t, axis, a, b)
    return t


def match(r):
    """Room with recomputed helper values of all items with measured
    sides (after every change to the room: wall length, height, slope)."""
    import room
    raw = all_(r)
    if not any(t.get("size") for ts in raw.values() for t in ts):
        return r
    new_ = {}
    for i, ts in raw.items():
        if i >= room.count(r):
            new_[str(i)] = ts
            continue
        new_[str(i)] = [match_part(r, i, t) for t in ts]
    return dict(r, wall_items=new_)


def follow(r, i, t):
    """The helper values were changed directly (dragging, old fields): the
    measured sides keep their keys and get the new values."""
    m = t.get("size") or {}
    if not m:
        return t
    new_m = {}
    for axis, list_ in m.items():
        if axis not in axes(t):
            continue
        w = three(r, i, t, axis)
        new_m[axis] = [[e[0], round(w[e[0]], 1)] + list(e[2:]) for e in list_ if e[0] in w]
    return dict(t, size=new_m)


# the size is a product size (user 2026-12-20): a typed position moves the
# item, the size only changes when it is typed itself
FIXED_SIZE = {"socket": ("x", "z"), "switch": ("x", "z"), "water": ("x", "z"), "exhaust": ("x", "z"),
              "drain": ("x",), "pipe_vertical": ("x",), "pipe_horizontal": ("z",)}


def size_fixed(t, axis):
    return axis in FIXED_SIZE.get(t.get("kind"), ())


def dim_set(r, i, t, axis, key, value):
    """One value of the direction typed (D525): it and the one typed
    just before count. -> (new item, warning) with warning None or
    {"axis", "sum", "expected", "difference"}, if the third value was
    typed and the three do not add up (from 5 mm, D528)."""
    names = X_KEY if axis == "x" else Z_KEY
    if key not in names or axis not in axes(t):
        return t, None
    f = fixed(t, axis)
    if f and key == f[0]:
        return t, None
    value = float(value)
    now = three(r, i, t, axis)
    size_key = "width" if axis == "x" else "height"
    if size_fixed(t, axis) and key != size_key:
        typed = [e[0] for e in ((t.get("size") or {}).get(axis) or []) if len(e) < 3 or e[2]]
        m = dict(t.get("size") or {})
        m[axis] = [[size_key, round(now[size_key], 1)] + ([] if size_key in typed else [0]),
                   [key, round(value, 1)]]
        return match_part(r, i, dict(t, size=m)), None
    old = measured(t, axis)
    warning = None
    # only if the other two were really typed: default values are
    # placeholders (user 2026-11-29)
    typed = [e[0] for e in ((t.get("size") or {}).get(axis) or []) if len(e) < 3 or e[2]]
    if key not in old and all(k in typed for k in old if not (f and k == f[0])):
        expected = sum_(r, i, t, axis)
        is_ = value + sum(now[k] for k in old)
        if abs(is_ - expected) >= WARNING_FROM:
            warning = {"axis": axis, "sum": round(is_, 1), "expected": round(expected, 1),
                       "difference": round(is_ - expected, 1)}
    list_ = [[k, round(now[k], 1)] + ([] if k in typed else [0])
             for k in old if k != key and (not f or k != f[0])]
    list_.append([key, round(value, 1)])
    list_ = list_[-(1 if f else 2):]
    m = dict(t.get("size") or {})
    m[axis] = list_
    return match_part(r, i, dict(t, size=m)), warning
