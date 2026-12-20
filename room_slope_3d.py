"""
room_slope_3d.py - slopes and the room height in the 3D panel (user
2026-12-20, 5 c). Pure maths, the panel is in room_details_3d.py.

A slope at wall i (room.py): knee wall height ("wall_height"), and the
height "height_distance" at "distance" into the room. In the panel:

    knee   knee wall: height where the slope starts at the wall
    angle  pitch in degrees
    depth  how far into the room it goes before it meets the flat ceiling

Typing one keeps the knee wall (angle and depth follow each other); the
knee keeps the angle. "opposite": the slope goes up to the opposite wall
(a sloped ceiling with two heights): then the flat ceiling is the high
height, typed as "high".
"""

import math

import room as R

KEYS = ("knee", "angle", "depth", "high")


def get(r, i):
    s = (r.get("slopes") or {}).get(str(i))
    return dict(s) if s else None


def _put(r, i, s):
    sl = dict(r.get("slopes") or {})
    if s is None:
        sl.pop(str(i), None)
    else:
        sl[str(i)] = s
    return dict(r, slopes=sl)


def add(r, i):
    """A slope on wall i (the standard one), unless there is one."""
    if get(r, i) is not None:
        return r
    return _put(r, i, dict(R.SLOPE_STANDARD))


def remove(r, i):
    return _put(r, i, None)


def across(r, i):
    """How deep the room is from wall i (at its middle)."""
    import room_details_3d as D
    return D.reach(r, i, R.wall_length(r, i) / 2.0) or 0.0


def values(r, i):
    """{knee, angle, depth, high, opposite} of the slope at wall i."""
    s = get(r, i)
    if s is None:
        return None
    k = R.pitch(s)
    knee = float(s["wall_height"])
    dh = float(r["ceiling_height"])
    return {"knee": knee, "angle": R.incline_grad(s),
            "depth": (dh - knee) / k if k > 0 else 0.0, "high": dh,
            "opposite": bool(s.get("opposite"))}


def _with_pitch(s, knee, k):
    d = float(s.get("distance") or 1000.0) or 1000.0
    return dict(s, wall_height=round(knee, 1), distance=d, height_distance=round(knee + k * d, 1))


def set_(r, i, key, v):
    """One value typed; -> room. Values that make no slope are ignored."""
    s = get(r, i)
    if s is None:
        return r
    v = float(v)
    dh = float(r["ceiling_height"])
    knee = float(s["wall_height"])
    if s.get("opposite"):
        far = across(r, i)
        if key == "knee" and 0 < v < dh:
            s = dict(s, wall_height=round(v, 1), distance=far, height_distance=dh)
        elif key == "high" and v > knee:
            r = dict(r, ceiling_height=round(v, 1))
            s = dict(s, distance=far, height_distance=round(v, 1))
        return _put(r, i, s)
    if key == "knee" and 0 < v < dh:
        s = _with_pitch(s, v, R.pitch(s))
    elif key == "angle" and 1.0 <= v <= 80.0:
        s = _with_pitch(s, knee, math.tan(math.radians(v)))
    elif key == "depth" and v > 1.0 and knee < dh:
        s = _with_pitch(s, knee, (dh - knee) / v)
    else:
        return r
    return _put(r, i, s)


def opposite_set(r, i, on):
    """The slope goes up to the opposite wall, or back to a slope that
    meets the flat ceiling (then 1 m before the opposite wall)."""
    s = get(r, i)
    if s is None:
        return r
    dh = float(r["ceiling_height"])
    far = across(r, i)
    if on:
        s = dict(s, opposite=True, distance=far, height_distance=dh)
    else:
        s = dict(s)
        s.pop("opposite", None)
        s = _with_pitch(s, float(s["wall_height"]),
                        (dh - float(s["wall_height"])) / max(far - 1000.0, far / 2.0, 100.0))
    return _put(r, i, s)


def height_set(r, v):
    """Room height; slopes up to the opposite wall end at it."""
    v = float(v)
    if v <= 0:
        return r
    r = dict(r, ceiling_height=round(v, 1))
    for k, s in list((r.get("slopes") or {}).items()):
        if s.get("opposite") and v > float(s["wall_height"]):
            r = _put(r, int(k), dict(s, height_distance=round(v, 1)))
    return r


def hit(r, origin, direction):
    """The slope surface the ray hits first from inside: wall index or
    None (it must be the ceiling seen there, below the flat ceiling)."""
    best = None
    for i, s in R.slopes(r):
        h0, kx, ky = R.plane_world(r, i, s)
        # z = h0 + kx x + ky y along o + t d
        den = direction[2] - kx * direction[0] - ky * direction[1]
        if abs(den) < 1e-9:
            continue
        t = (h0 + kx * origin[0] + ky * origin[1] - origin[2]) / den
        if t <= 0:
            continue
        x, y = origin[0] + t * direction[0], origin[1] + t * direction[1]
        z = origin[2] + t * direction[2]
        if not R.inner(r, x, y):
            continue
        if z > float(r["ceiling_height"]) - 1.0 or z > R.ceiling_at(r, x, y) + 1.0:
            continue
        if best is None or t < best[0]:
            best = (t, i)
    return None if best is None else best[1]


def outline(r, i):
    """The slope surface as a closed line in 3D: along the wall at the knee,
    back at the line where it meets the flat ceiling (or the far wall)."""
    v = values(r, i)
    if v is None:
        return []
    import wall_items as WI
    l = R.wall_length(r, i)
    d = v["depth"]
    if v["opposite"]:
        d = across(r, i)
    pts = [(0.0, v["knee"], 0.0), (l, v["knee"], 0.0), (l, v["high"], d), (0.0, v["high"], d), (0.0, v["knee"], 0.0)]
    return [[WI.world(r, i, s_, z_, d_) for s_, z_, d_ in pts]]


def dims(r, i):
    """Numbers of the slope like dims() of the items: [(axis, key, value, A,
    B, measured, plane)] with A, B as (s, z, d). Knee wall up the wall, the
    depth on the floor, the angle as a number on the wall."""
    v = values(r, i)
    if v is None:
        return []
    l = R.wall_length(r, i)
    sm = l / 2.0
    out = [("slope", "knee", v["knee"], (sm, 0.0, 10.0), (sm, v["knee"], 10.0), True, "wall")]
    if v["opposite"]:
        far = across(r, i)
        out.append(("slope", "depth", far, (sm + 200.0, 3.0, 0.0), (sm + 200.0, 3.0, far), False, "floor"))
    else:
        out.append(("slope", "depth", v["depth"], (sm + 200.0, 3.0, 0.0), (sm + 200.0, 3.0, v["depth"]), True,
                    "floor"))
        # the angle: a short line along the wall above the knee, its number on it
        out.append(("slope", "angle", v["angle"], (sm - 300.0, v["knee"] + 250.0, 10.0),
                    (sm + 300.0, v["knee"] + 250.0, 10.0), True, "wall"))
    return out
