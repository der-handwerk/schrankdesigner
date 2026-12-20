"""
room.py - the room of the file (room step 1, user 2026-11-16,
D265/D268-D272): walls as a floor plan polygon, a flat ceiling and one
roof slope per wall. Replaces the single slope per file (D245) and the
guessed wall (D260).

Stored in the file (doc.Meta "SchrankDesigner_Room"):
  origin          [x, y] world mm of corner 1, None = no room yet (D266)
  rotation        direction of wall 1 in degrees (0 = world +x)
  lengths         lengths of walls 1 .. n-1; the last wall closes the
                  floor plan and follows from the others
  angle           inner angles at corners 2 .. n-1 (between wall i-1 and i);
                  the two angles at the last wall follow from the others
  ceiling_height, clearance
  slopes          {"<wall>": {"wall_height", "distance", "height_distance"}},
                  wall from 0. The plane rises from the wall into the room.

The walls are walked so that the room lies on the right: wall 1 runs
along the back wall from left to right (seen from inside), wall 2 on the
right towards the front, ... The ceiling at a point is the lowest of the
flat ceiling and all slopes (D269).

Pure: no FreeCAD imports, testable with unittest.
"""

import json
import math
import i18n

_tr = i18n.translator("room")

KEY = "SchrankDesigner_Room"

STANDARD = {"origin": None, "rotation": 0.0,
            "lengths": [4200.0, 3000.0, 4200.0], "angle": [90.0, 90.0],
            "ceiling_height": 2500.0, "clearance": 0.0, "slopes": {},
            # Windows, doors, sockets, water per wall (wall_items.py, D472)
            "wall_items": {},
            # Origin, when the room was loaded from a survey
            # (survey.py): sources, tolerances, measurements, unknowns
            "survey": None,
            # open walls (user 2026-11-30, D538): there is no wall there,
            # e.g. only one corner measured or an open kitchen. The floor plan
            # stays closed for the calculation; open = dashed, no wall in
            # 3D, no windows/sockets, no slope.
            "open": []}

SLOPE_STANDARD = {"wall_height": 1000.0, "distance": 1000.0, "height_distance": 1600.0}

MIN_WALL = 100.0


# ── File ──────────────────────────────────────────────────────────────────

def new():
    return json.loads(json.dumps(STANDARD))


def read(doc):
    r = new()
    try:
        raw = json.loads((getattr(doc, "Meta", {}) or {}).get(KEY, "") or "{}")
        if isinstance(raw, dict):
            if raw:
                # stored by an older addon: convert (file_format.py)
                import file_format
                raw = file_format.upgrade_dict(raw, file_format.ROOM_STEPS, doc)
            r.update({k: raw[k] for k in STANDARD if k in raw})
    except (ValueError, TypeError, AttributeError):
        pass
    return r


def write(doc, r):
    import wall_items
    r = wall_items.match(r)     # measured sides -> helper values (D521)
    meta = dict(doc.Meta)
    import file_format
    data = {k: r.get(k, STANDARD[k]) for k in STANDARD}
    data["format"] = file_format.FORMAT
    meta[KEY] = json.dumps(data)
    doc.Meta = meta


def delete(doc):
    meta = dict(doc.Meta)
    meta.pop(KEY, None)
    doc.Meta = meta


def present(r):
    """There is a room (something was entered, D266)."""
    return r is not None and r.get("origin") is not None


# ── Floor plan ────────────────────────────────────────────────────────────

def is_open(r, i):
    return int(i) in {int(j) for j in (r.get("open") or [])}


def set_open(r, i, opened):
    """Wall i open (True) or a wall again (False). Its windows, sockets
    and a slope go away (there is no wall there); parts in the room
    (pillar, beam ...) stay."""
    amount = {int(j) for j in (r.get("open") or [])}
    if opened:
        amount.add(int(i))
    else:
        amount.discard(int(i))
    r = dict(r, open=sorted(amount))
    if opened:
        import wall_items
        r["slopes"] = {k: v for k, v in (r.get("slopes") or {}).items() if int(k) != int(i)}
        wt = {}
        for k, v in (r.get("wall_items") or {}).items():
            if int(k) == int(i):
                v = [t for t in v if t.get("kind") in wall_items.ALSO_IS_OPEN]
            if v:
                wt[k] = v
        r["wall_items"] = wt
    return r


def _is_open_renumber(r, f):
    """Open list after a new wall numbering (f: old -> new or
    a list of new numbers)."""
    out = set()
    for j in (r.get("open") or []):
        z = f(int(j))
        for k in (z if isinstance(z, (list, tuple)) else [z]):
            if k is not None:
                out.add(int(k))
    return sorted(out)


def count(r):
    return len(r["lengths"]) + 1


def corners(r):
    """Corners [(x, y)] in world mm, corner 1 first (also without origin: then
    from (0, 0))."""
    x, y = (r.get("origin") or (0.0, 0.0))
    a = math.radians(float(r.get("rotation") or 0.0))
    pts = [(float(x), float(y))]
    for i, l in enumerate(r["lengths"]):
        if i > 0:
            # turn right by 180 - inner angle
            a -= math.radians(180.0 - float(r["angle"][i - 1]))
        x, y = x + float(l) * math.cos(a), y + float(l) * math.sin(a)
        pts.append((x, y))
    return pts


def walls(r):
    """[(a, b)] per wall, the last one closes back to corner 1."""
    p = corners(r)
    return [(p[i], p[(i + 1) % len(p)]) for i in range(len(p))]


def _length(a, b):
    return math.hypot(b[0] - a[0], b[1] - a[1])


def wall_length(r, i):
    a, b = walls(r)[i]
    return _length(a, b)


def inner_angle(r):
    """Inner angle at every corner (corner 1 first), from the floor plan."""
    p = corners(r)
    n = len(p)
    out = []
    for i in range(n):
        before, q, dest = p[i - 1], p[i], p[(i + 1) % n]
        u = (q[0] - before[0], q[1] - before[1])
        v = (dest[0] - q[0], dest[1] - q[1])
        # Turning right = negative (room on the right)
        rot = math.degrees(math.atan2(u[0] * v[1] - u[1] * v[0], u[0] * v[0] + u[1] * v[1]))
        out.append(180.0 + rot)
    return out


def from_corners(r, pts):
    """Lengths/angles/origin/rotation from corners (e.g. after splitting or
    removing), the other values stay."""
    new_r = dict(r)
    new_r["origin"] = [round(pts[0][0], 3), round(pts[0][1], 3)]
    new_r["rotation"] = round(math.degrees(math.atan2(pts[1][1] - pts[0][1], pts[1][0] - pts[0][0])), 6)
    new_r["lengths"] = [round(_length(pts[i], pts[i + 1]), 3) for i in range(len(pts) - 1)]
    w = []
    for i in range(1, len(pts) - 1):
        before, q, dest = pts[i - 1], pts[i], pts[i + 1]
        u = (q[0] - before[0], q[1] - before[1])
        v = (dest[0] - q[0], dest[1] - q[1])
        rot = math.degrees(math.atan2(u[0] * v[1] - u[1] * v[0], u[0] * v[0] + u[1] * v[1]))
        w.append(round(180.0 + rot, 6))
    new_r["angle"] = w
    return new_r


def _face(pts):
    return 0.5 * sum(pts[i][0] * pts[(i + 1) % len(pts)][1] - pts[(i + 1) % len(pts)][0] * pts[i][1]
                     for i in range(len(pts)))


def _cut(a, b, c, d):
    """Segments a-b and c-d really cross."""
    def s(p, q, t):
        return (q[0] - p[0]) * (t[1] - p[1]) - (q[1] - p[1]) * (t[0] - p[0])
    d1, d2, d3, d4 = s(c, d, a), s(c, d, b), s(a, b, c), s(a, b, d)
    return ((d1 > 1e-6 and d2 < -1e-6) or (d1 < -1e-6 and d2 > 1e-6)) and \
           ((d3 > 1e-6 and d4 < -1e-6) or (d3 < -1e-6 and d4 > 1e-6))


def error(r):
    """Text if the floor plan does not work, otherwise ""."""
    w = walls(r)
    if any(_length(a, b) < MIN_WALL for a, b in w):
        return _tr("A wall is too short. The floor plan does not close like this.")
    n = len(w)
    for i in range(n):
        for j in range(i + 2, n):
            if i == 0 and j == n - 1:
                continue
            if _cut(w[i][0], w[i][1], w[j][0], w[j][1]):
                return _tr("Two walls cross.")
    # Room on the right: clockwise, area negative
    if _face(corners(r)) >= 0:
        return _tr("The angles do not fit. The room lies outside the walls.")
    return ""


# ── Start shapes (user 2026-12-19) ────────────────────────────────────────
# Only while there is no room yet. Walls: 0 back, 1 right, 2 front, 3 left.
SHAPES = ("rectangle", "l_room", "corner", "single_wall")
SHAPE_OPEN = {"rectangle": [], "l_room": [], "corner": [1, 2], "single_wall": [1, 2, 3]}
L_CUT = (1500.0, 1200.0)          # front right corner cut out: along wall 1, deep


def shape_of(r):
    """Which start shape r is (None if none of them)."""
    n, op = count(r), sorted(int(j) for j in (r.get("open") or []))
    if n == 6:
        return "l_room" if not op else None
    if n == 4 and rectangular(r):
        return next((k for k in ("rectangle", "corner", "single_wall") if SHAPE_OPEN[k] == op), None)
    return None


def start_shape(r, kind):
    """r as start shape kind, with its outer size (bounding box) and the
    back left corner where they are."""
    pts = corners(r)
    x0, x1 = min(p[0] for p in pts), max(p[0] for p in pts)
    y0, y1 = min(p[1] for p in pts), max(p[1] for p in pts)
    w, d = x1 - x0, y1 - y0
    new_r = dict(r, origin=[round(x0, 3), round(y1, 3)], rotation=0.0, open=list(SHAPE_OPEN[kind]),
                 slopes={}, wall_items={})
    if kind == "l_room":
        cw = min(L_CUT[0], w - MIN_WALL)
        cd = min(L_CUT[1], d - MIN_WALL)
        return from_corners(new_r, [(x0, y1), (x1, y1), (x1, y1 - (d - cd)), (x1 - cw, y1 - (d - cd)),
                                    (x1 - cw, y0), (x0, y0)])
    return dict(new_r, lengths=[round(w, 3), round(d, 3), round(w, 3)], angle=[90.0, 90.0])


def rectangular(r):
    return count(r) == 4 and all(abs(float(a) - 90.0) < 1e-6 for a in r["angle"])


def set_length(r, i, value):
    """Wall i (not the last one) new; in a rectangle the opposite wall
    keeps its length."""
    r = dict(r, lengths=list(r["lengths"]))
    r["lengths"][i] = float(value)
    if rectangular(r) and i in (0, 2):
        r["lengths"][2 - i] = float(value)
    return r


def set_angle(r, corner, value):
    """Inner angle at a corner (from 0; only 1 .. n-2 can be set)."""
    r = dict(r, angle=list(r["angle"]))
    r["angle"][corner - 1] = float(value)
    return r


def _slopes_renumber(slopes, f):
    out = {}
    for k, v in (slopes or {}).items():
        j = f(int(k))
        if j is not None and str(j) not in out:
            out[str(j)] = v
    return out


def wall_split(r, i, at=None):
    """Split wall i at mm from its left corner (None: in the middle; new corner,
    180 degrees). A slope applies to both pieces."""
    p = corners(r)
    a, b = p[i], p[(i + 1) % len(p)]
    l = _length(a, b)
    at = l / 2.0 if at is None else float(at)
    f = at / l
    p = p[:i + 1] + [(a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f)] + p[i + 1:]
    new_r = from_corners(r, p)
    s = _slopes_renumber(r.get("slopes"), lambda k: k if k <= i else k + 1)
    if str(i) in (r.get("slopes") or {}):
        s[str(i + 1)] = dict(r["slopes"][str(i)])
    new_r["slopes"] = s
    new_r["open"] = _is_open_renumber(
        r, lambda k: [k, k + 1] if k == i else (k if k < i else k + 1))
    import wall_items
    new_r["wall_items"] = wall_items.to_split(r, i, at)
    return new_r


def wall_numbers_split(n, i):
    """Old wall j -> new number after wall_split(r, i)."""
    return {j: (j if j <= i else j + 1) for j in range(n)}


def wall_numbers_corner_away(n, i):
    """Old wall j -> new number after corner_remove(r, i)."""
    k = (i + 1) % n
    out = {}
    for j in range(n):
        if k == 0:
            out[j] = n - 2 if j in (0, n - 1) else j - 1
        elif j == i + 1:
            out[j] = i
        else:
            out[j] = j if j <= i else j - 1
    return out


def _straight_further(before, q, dest):
    u = (q[0] - before[0], q[1] - before[1])
    v = (dest[0] - q[0], dest[1] - q[1])
    lu, lv = math.hypot(*u), math.hypot(*v)
    if lu < 1e-9 or lv < 1e-9:
        return False
    return abs(u[0] * v[1] - u[1] * v[0]) / (lu * lv) < 1e-6 and u[0] * v[0] + u[1] * v[1] > 0


def wall_offset(r, i, depth):
    """Push wall i `depth` mm outwards (minus: inwards), for
    a niche (user 2026-11-17). If a neighbour lies in one line with
    it (after splitting a wall), a new wall goes across there; otherwise
    the corner simply moves along. A cross wall that becomes 0 long (a niche
    pushed back) goes away. -> (new room, {old wall: new number})."""
    p = corners(r)
    n = len(p)
    _a, _u, nn = wall_normal(r, i)
    o = (-nn[0] * float(depth), -nn[1] * float(depth))

    def away(q):
        return (q[0] + o[0], q[1] + o[1])
    q_new = []
    last = {}
    for k in range(n):
        before, q, dest = p[k - 1], p[k], p[(k + 1) % n]
        if k == i:
            pts = [q, away(q)] if _straight_further(before, q, dest) else [away(q)]
        elif k == (i + 1) % n:
            pts = [away(q), q] if _straight_further(before, q, dest) else [away(q)]
        else:
            pts = [q]
        q_new += pts
        last[k] = len(q_new) - 1
    while len(q_new) > 4:
        m = len(q_new)
        w = next((j for j in range(m) if _length(q_new[j], q_new[(j + 1) % m]) < 1.0), None)
        if w is None:
            break
        del q_new[min(w + 1, m - 1)]
        last = {j: (k if k < w else k - 1) for j, k in last.items() if k != w}
    new_r = from_corners(r, q_new)
    old = r.get("slopes") or {}
    new_r["slopes"] = {str(last[int(j)]): dict(s) for j, s in old.items() if int(j) in last}
    new_r["open"] = _is_open_renumber(r, lambda k: last.get(k))
    import wall_items
    new_r["wall_items"] = wall_items.renumber(r, dict(last))
    return new_r, dict(last)


def offset_level(r, i):
    """[depth] at which wall i is level with the next wall but one again (a niche
    pushed back): a drag stops there."""
    p = corners(r)
    n = len(p)
    _a, u, nn = wall_normal(r, i)
    out = []
    for q, far in ((p[i], p[i - 1]), (p[(i + 1) % n], p[(i + 2) % n])):
        v = (far[0] - q[0], far[1] - q[1])
        if abs(v[0] * u[0] + v[1] * u[1]) < 1.0:
            out.append(-(v[0] * nn[0] + v[1] * nn[1]))
    return out


def corner_remove(r, i):
    """Remove the corner at the end of wall i: wall i and the next one become
    one straight wall. At least three walls stay."""
    n = count(r)
    if n <= 3:
        return r
    p = corners(r)
    length_i = _length(p[i], p[(i + 1) % n])
    k = (i + 1) % n
    # Corner 1 removed (k == 0): the new corner 1 is the old corner 2
    p = p[:k] + p[k + 1:]
    new_r = from_corners(r, p)
    old = r.get("slopes") or {}

    def f(j):
        if k == 0:
            # Wall n-1 (last) and wall 0 become one: the new wall
            # n-2 (last), the others move up by one
            return n - 2 if j in (0, n - 1) else j - 1
        if j == i + 1:
            return i
        return j if j <= i else j - 1
    s = {}
    # the slope of the kept wall wins
    for j in sorted(old, key=lambda x: (0 if int(x) == i else 1, int(x))):
        z = f(int(j))
        if str(z) not in s:
            s[str(z)] = old[j]
    new_r["slopes"] = s
    # the merged wall is open if the kept one (i) was open
    is_open_old = {int(j) for j in (r.get("open") or [])}
    new_r["open"] = sorted({f(j) for j in is_open_old if j != (i + 1) % n or i in is_open_old})
    import wall_items
    new_r["wall_items"] = wall_items.to_corner_away(r, i, n, length_i)
    return new_r


def inner(r, x, y):
    """Does the point lie inside the floor plan?"""
    p = corners(r)
    inside = False
    for i in range(len(p)):
        (x1, y1), (x2, y2) = p[i], p[(i + 1) % len(p)]
        if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
            inside = not inside
    return inside


# ── Ceiling ───────────────────────────────────────────────────────────────

def pitch(s):
    a = float(s.get("distance") or 0)
    return (float(s["height_distance"]) - float(s["wall_height"])) / a if a > 0 else 0.0


def incline_grad(s):
    return round(math.degrees(math.atan(pitch(s))), 1)


def with_incline(s, grad):
    """Slope with a new pitch: the height at the distance follows."""
    return dict(s, height_distance=round(float(s["wall_height"])
                                       + math.tan(math.radians(float(grad))) * float(s["distance"]), 1))


def slopes(r):
    """[(wall, slope)] with pitch > 0."""
    out = []
    if not present(r):
        return out
    n = count(r)
    for k, s in sorted((r.get("slopes") or {}).items(), key=lambda x: int(x[0])):
        if 0 <= int(k) < n and pitch(s) > 0:
            out.append((int(k), s))
    return out


def has_slope(r):
    return bool(slopes(r))


def wall_normal(r, i):
    """(a, u, n): start point, direction, normal into the room (right)."""
    a, b = walls(r)[i]
    l = max(_length(a, b), 1e-9)
    u = ((b[0] - a[0]) / l, (b[1] - a[1]) / l)
    return a, u, (u[1], -u[0])


SIDES = ("back", "right", "front", "left")


def wall_side(r, i):
    """Where the wall lies in the room (D292 a): back/right/front/left by
    the direction of its normal, relative to wall 1 (= back). Skewed
    walls count towards the nearest side."""
    _a, _u, n = wall_normal(r, i)
    d = math.radians(float(r.get("rotation") or 0.0))
    # Normal in room coordinates (wall 1 runs along +x)
    nx = n[0] * math.cos(d) + n[1] * math.sin(d)
    ny = -n[0] * math.sin(d) + n[1] * math.cos(d)
    values = {"back": -ny, "right": -nx, "front": ny, "left": nx}
    return max(SIDES, key=lambda k: values[k])


def wall_names(r):
    """[(side, number)] per wall; number 0 if the side has only one wall,
    otherwise 1, 2, ... in wall order ("back", 2)."""
    sides = [wall_side(r, i) for i in range(count(r))]
    out = []
    for i, sd in enumerate(sides):
        if sides.count(sd) == 1:
            out.append((sd, 0))
        else:
            out.append((sd, sides[:i + 1].count(sd)))
    return out


def side_label(side):
    """Display word of a wall side (SIDES)."""
    return {"back": _tr("Back"), "right": _tr("Right"), "front": _tr("Front"), "left": _tr("Left")}[side]


def wall_name(r, i, tr=None):
    """Display name of wall i ("Back", "Left 2"); tr is not needed any more."""
    sd, nr = wall_names(r)[i]
    return side_label(sd) + (f" {nr}" if nr else "")


def plane_world(r, i, s=None):
    """Slope at wall i: z = h0 + kx*x + ky*y (world, without clearance)."""
    s = s or r["slopes"][str(i)]
    a, _u, n = wall_normal(r, i)
    k = pitch(s)
    h0 = float(s["wall_height"]) - k * (n[0] * a[0] + n[1] * a[1])
    return h0, k * n[0], k * n[1]


def ceiling_at(r, x, y):
    """Ceiling height (without clearance) at a world point (D269)."""
    z = float(r["ceiling_height"])
    for i, s in slopes(r):
        h0, kx, ky = plane_world(r, i, s)
        z = min(z, h0 + kx * x + ky * y)
    # over a step whose ceiling follows it (user 2026-12-20)
    import wall_items
    return z + wall_items.ceiling_up(r, x, y)


def strip_depth(r, i):
    """How far the slope at wall i reaches into the room before it meets the
    flat ceiling (for the drawing)."""
    s = r["slopes"][str(i)]
    k = pitch(s)
    if k <= 0:
        return 0.0
    return max(0.0, (float(r["ceiling_height"]) - float(s["wall_height"])) / k)


def plane_local(plane_w, basis, ex, ey, clearance=0.0):
    """World plane (h0, kx, ky) in cabinet coordinates: basis = placement
    base (x, y, z), ex/ey = world direction of the local x/y axis (x, y only).
    -> (c0, gx, gy), z from the cabinet origin, clearance subtracted."""
    h0, kx, ky = plane_w
    c0 = h0 + kx * basis[0] + ky * basis[1] - basis[2] - float(clearance)
    return c0, kx * ex[0] + ky * ex[1], kx * ey[0] + ky * ey[1]


def ceiling_for(r, basis, ex, ey, width, depth):
    """Which ceiling above a cabinet counts (one slope and the flat
    ceiling).
    -> {"kind": "back" | "sideways" | "flat" | "front", "c0", "gx",
    "gy", "wall", "kink", "crosses"} or None without a room. kink = height
    of the flat ceiling (local) if the cabinet stands only half under the
    slope, otherwise None; crosses = the walls, if two slopes meet above
    it (D267, only the lower one counts).
    back = falls towards the wall behind the cabinet, sideways = to the left
    or right, flat = the flat ceiling is lower than every slope over the
    whole cabinet, front = falls towards the front (not possible)."""
    if not present(r):
        return None
    clearance = float(r.get("clearance") or 0)
    corners_l = [(x, y) for x in (0.0, float(width)) for y in (0.0, float(depth))]
    flat = plane_local((float(r["ceiling_height"]), 0.0, 0.0), basis, ex, ey, clearance)
    best = None
    for i, s in slopes(r):
        c0, gx, gy = plane_local(plane_world(r, i, s), basis, ex, ey, clearance)
        deep = min(c0 + gx * x + gy * y for x, y in corners_l)
        if best is None or deep < best[0]:
            best = (deep, i, c0, gx, gy)
    if best is None or flat[0] <= best[0] + 1e-6:
        return {"kind": "flat", "c0": flat[0], "gx": 0.0, "gy": 0.0, "wall": None,
                "kink": None, "crosses": []}
    _t, i, c0, gx, gy = best
    # two slopes above the cabinet (D267): at different corners a
    # different one is the lowest (below the flat ceiling)
    deepest = set()
    for x, y in corners_l:
        values = [(c0_ + gx_ * x + gy_ * y, j) for j, (c0_, gx_, gy_) in
                 ((j, plane_local(plane_world(r, j, s_), basis, ex, ey, clearance)) for j, s_ in slopes(r))]
        z, j = min(values)
        if z < flat[0] - 1e-6:
            deepest.add(j)
    crosses = sorted(deepest) if len(deepest) > 1 else []
    if abs(gy) >= abs(gx):
        if gy > 0:
            return {"kind": "front", "c0": c0, "gx": gx, "gy": gy, "wall": i, "kink": None, "crosses": crosses}
        # only the main direction (cabinet stands square to the wall)
        kind, gx = "back", 0.0
    else:
        kind, gy = "sideways", 0.0
    # half under the slope (D269/D273): the flat ceiling is lower somewhere
    # above the cabinet -> straight on top, only the corner sloped
    high = max(c0 + gx * x + gy * y for x, y in corners_l)
    kink = flat[0] if flat[0] < high - 1e-6 else None
    return {"kind": kind, "c0": c0, "gx": gx, "gy": gy, "wall": i, "kink": kink, "crosses": crosses}


def room_around(cabinet_rects, depth_standard=560.0):
    """First room (D274): back wall at the backs of the cabinets, left
    wall at the leftmost cabinet. cabinet_rects = [(xmin, xmax, ymin,
    ymax)] in world. Without a cabinet: corner 1 at (0, standard depth)."""
    r = new()
    if not cabinet_rects:
        r["origin"] = [0.0, float(depth_standard)]
        return r
    x0 = min(k[0] for k in cabinet_rects)
    x1 = max(k[1] for k in cabinet_rects)
    y1 = max(k[3] for k in cabinet_rects)
    y0 = min(k[2] for k in cabinet_rects)
    width = max(r["lengths"][0], math.ceil((x1 - x0 + 600.0) / 100.0) * 100.0)
    depth = max(r["lengths"][1], math.ceil((y1 - y0 + 1200.0) / 100.0) * 100.0)
    r["origin"] = [round(x0, 3), round(y1, 3)]
    r["lengths"] = [width, depth, width]
    return r


# ── Views front / side (room step 1b, D278) ───────────────────────────────
# Front: section across the middle, looking at the back wall, axis =
# world x. Side: section lengthwise through the middle, looking from the
# left, axis = world y. Every wall belongs to the view in which it is
# seen in section (normal points more towards x: front, otherwise side).

def view_from(r, i):
    _a, _u, n = wall_normal(r, i)
    return "front" if abs(n[0]) >= abs(n[1]) else "side"


def _axes(view):
    # (axis in the section, the other axis)
    return (0, 1) if view == "front" else (1, 0)


def cut(r, view):
    """(frm, to, middle): where the section line through the middle of the
    floor plan meets the walls; middle = position of the line on the other
    axis."""
    ach, across = _axes(view)
    p = corners(r)
    middle = (min(q[across] for q in p) + max(q[across] for q in p)) / 2.0
    hits = []
    for a, b in walls(r):
        if (a[across] - middle) * (b[across] - middle) <= 0 and abs(b[across] - a[across]) > 1e-9:
            t = (middle - a[across]) / (b[across] - a[across])
            hits.append(a[ach] + t * (b[ach] - a[ach]))
    if not hits:
        hits = [min(q[ach] for q in p), max(q[ach] for q in p)]
    return min(hits), max(hits), middle


def _point(view, t, middle):
    return (t, middle) if view == "front" else (middle, t)


def wall_place(r, i, view):
    """Where wall i stands in the section (value on the axis of the view)."""
    ach, across = _axes(view)
    _v, _b, middle = cut(r, view)
    a, b = walls(r)[i]
    if abs(b[across] - a[across]) > 1e-9:
        t = max(0.0, min(1.0, (middle - a[across]) / (b[across] - a[across])))
    else:
        t = 0.5
    return a[ach] + t * (b[ach] - a[ach])


def ceiling_in_view(r, view, t):
    """Ceiling in the section at t (without clearance): flat ceiling and the
    slopes of the walls of this view."""
    _v, _b, middle = cut(r, view)
    x, y = _point(view, t, middle)
    z = float(r["ceiling_height"])
    for i, s in slopes(r):
        if view_from(r, i) == view:
            h0, kx, ky = plane_world(r, i, s)
            z = min(z, h0 + kx * x + ky * y)
    return z


def profile(r, view, n=160):
    """Ceiling line in the section [(t, z)] from wall to wall, with the kinks."""
    frm, until, _m = cut(r, view)
    ts = {frm + (until - frm) * k / float(n) for k in range(n + 1)}
    # Exact kinks: where a slope meets the flat ceiling
    for i, s in slopes(r):
        if view_from(r, i) != view:
            continue
        w = wall_place(r, i, view)
        _a, _u, nn = wall_normal(r, i)
        ach = _axes(view)[0]
        if abs(nn[ach]) > 1e-9:
            t = w + strip_depth(r, i) / nn[ach]
            if frm < t < until:
                ts.add(t)
    return [(t, ceiling_in_view(r, view, t)) for t in sorted(ts)]


def distance_in_view(r, i, view, distance):
    """A distance from wall i (perpendicular to the wall) as a segment on the
    axis of the view, signed into the room."""
    _a, _u, nn = wall_normal(r, i)
    c = nn[_axes(view)[0]]
    return float(distance) / c if abs(c) > 1e-9 else 0.0


# ── 3D: walls and ceiling as faces (room step 3, D264) ────────────────────

def planes(r):
    """All ceiling planes (h0, kx, ky) in world: flat ceiling + slopes."""
    out = [(float(r["ceiling_height"]), 0.0, 0.0)]
    for i, s in slopes(r):
        out.append(plane_world(r, i, s))
    return out


def _cut_off(poly, a, b, c):
    """Part of the polygon with a*x + b*y + c <= 0 (Sutherland-Hodgman)."""
    out = []
    n = len(poly)
    for k in range(n):
        p, q = poly[k], poly[(k + 1) % n]
        fp = a * p[0] + b * p[1] + c
        fq = a * q[0] + b * q[1] + c
        if fp <= 0:
            out.append(p)
        if (fp < 0 < fq) or (fq < 0 < fp):
            t = fp / (fp - fq)
            out.append((p[0] + t * (q[0] - p[0]), p[1] + t * (q[1] - p[1])))
    return out


def ceilings_faces(r):
    """The ceiling as flat pieces [[(x, y, z)]]: per plane the part of the
    floor plan where it is the lowest (D269). Without clearance."""
    if not present(r):
        return []
    eb = planes(r)
    out = []
    for i, (h0, kx, ky) in enumerate(eb):
        if any(abs(h0 - e[0]) < 1e-9 and abs(kx - e[1]) < 1e-12 and abs(ky - e[2]) < 1e-12 for e in eb[:i]):
            continue
        poly = list(corners(r))
        for j, (h1, lx, ly) in enumerate(eb):
            if j == i or not poly:
                continue
            poly = _cut_off(poly, kx - lx, ky - ly, h0 - h1)
        if len(poly) >= 3 and abs(_face(poly)) > 1.0:
            out.append([(x, y, h0 + kx * x + ky * y) for x, y in poly])
    return out


def _wall_top(r, a, b):
    """Ceiling at wall a-b: [(t, z)] with t 0..1 (with the kinks)."""
    eb = planes(r)
    dx, dy = b[0] - a[0], b[1] - a[1]
    # every plane is linear in t along the wall: z = e0 + e1*t
    lin = [(h0 + kx * a[0] + ky * a[1], kx * dx + ky * dy) for h0, kx, ky in eb]
    ts = {0.0, 1.0}
    for m in range(len(lin)):
        for k in range(m + 1, len(lin)):
            d1 = lin[m][1] - lin[k][1]
            if abs(d1) > 1e-12:
                t = (lin[k][0] - lin[m][0]) / d1
                if 0.0 < t < 1.0:
                    ts.add(t)
    return [(t, min(e0 + e1 * t for e0, e1 in lin)) for t in sorted(ts)]


def wall_faces(r):
    """One vertical polygon [(x, y, z)] per wall: bottom at the floor, top
    the ceiling at the wall (with the kinks). Open walls: None."""
    if not present(r):
        return []
    out = []
    for i, (a, b) in enumerate(walls(r)):
        if is_open(r, i):
            out.append(None)
            continue
        dx, dy = b[0] - a[0], b[1] - a[1]
        top = [(a[0] + t * dx, a[1] + t * dy, z) for t, z in _wall_top(r, a, b)]
        out.append([(a[0], a[1], 0.0), (b[0], b[1], 0.0)] + list(reversed(top)))
    return out


# ── View of a wall from inside the room (user 2026-11-28, D481) ───────────
# s along the wall from its start (left, seen from inside), z up.

def wall_outline(r, i):
    """The wall face [(s, z)]: bottom at the floor, top the ceiling at the
    wall (also in the draft, without origin)."""
    a, b = walls(r)[i]
    l = _length(a, b)
    top = [(t * l, z) for t, z in _wall_top(r, a, b)]
    return [(0.0, 0.0), (l, 0.0)] + list(reversed(top))


def view_at(r, i, s, m=24):
    """What you see above wall i at position s: the highest ceiling over
    the depth of the room (like a section through the room; a slope at
    this wall rises from the knee wall towards the back and up)."""
    a, u, nn = wall_normal(r, i)
    l = wall_length(r, i)
    depth = max((on_wall_from(r, i, x, y)[1] for x, y in corners(r)), default=0.0)
    # move a bit inwards at the corners (exactly on the wall is not "inside")
    s_ = min(max(s, 1.0), l - 1.0)
    z_max = None
    for j in range(m + 1):
        d = 1.0 + (depth - 2.0) * j / m
        x, y = a[0] + u[0] * s_ + nn[0] * d, a[1] + u[1] * s_ + nn[1] * d
        if j and not inner(r, x, y):
            continue
        z = ceiling_at(r, x, y)
        z_max = z if z_max is None else max(z_max, z)
    return z_max if z_max is not None else float(r["ceiling_height"])


def view_top(r, i, n=48, m=24):
    """view_at along the whole wall [(s, z)]."""
    l = wall_length(r, i)
    return [(l * k / n, view_at(r, i, l * k / n, m)) for k in range(n + 1)]


def on_wall_from(r, i, x, y):
    """(s, d) of a world point relative to wall i: along it and into the room."""
    a, u, n = wall_normal(r, i)
    dx, dy = x - a[0], y - a[1]
    return dx * u[0] + dy * u[1], dx * n[0] + dy * n[1]


def depth_until_wall(r, i, s):
    """How far it goes perpendicular into the room from wall i at position s
    until another wall comes (beam from wall to wall)."""
    a, u, n = wall_normal(r, i)
    px, py = a[0] + u[0] * s + n[0], a[1] + u[1] * s + n[1]
    best = None
    for k, (c, d) in enumerate(walls(r)):
        if k == i:
            continue
        ex, ey = d[0] - c[0], d[1] - c[1]
        denominator = n[0] * ey - n[1] * ex
        if abs(denominator) < 1e-12:
            continue
        t = ((c[0] - px) * ey - (c[1] - py) * ex) / denominator
        q = ((c[0] - px) * n[1] - (c[1] - py) * n[0]) / denominator
        if t > 0 and -1e-9 <= q <= 1 + 1e-9 and (best is None or t < best):
            best = t
    return (best + 1.0) if best is not None else 0.0


def neighbour_location(r, j, k):
    """Wall k in the view of wall j (k borders j): (s_corner, inward, c).
    s_corner: where they meet (0 or length of j), inward: +1/-1 which way
    leads away from k into the room in the view, c: how much the distance
    to k grows per mm along j. None if k does not border j or runs
    parallel."""
    n = count(r)
    if k == (j - 1) % n and k != j:
        s_corner, in_ = 0.0, 1.0
    elif k == (j + 1) % n and k != j:
        s_corner, in_ = wall_length(r, j), -1.0
    else:
        return None
    a, u, _n = wall_normal(r, j)
    p0 = (a[0] + u[0] * s_corner, a[1] + u[1] * s_corner)
    p1 = (p0[0] + u[0] * in_, p0[1] + u[1] * in_)
    c = on_wall_from(r, k, *p1)[1] - on_wall_from(r, k, *p0)[1]
    if c < 0.05:
        return None
    return s_corner, in_, c


# ── Cabinet at a wall (room step 4, D277) ─────────────────────────────────

def location_at_wall(r, wall, distance, depth, width=0.0, from_right=False, from_wall=0.0, rotated=False):
    """Where a cabinet stands that has its back to wall `wall` (from 0),
    its left side `distance` mm from the corner at the start of the wall
    (left, seen from inside). from_right (D-4d, user 2026-11-17): `distance`
    from the right corner to the right side, which needs the `width`.
    -> (x, y, rotation_deg) of its origin (front left bottom). Local x
    runs along the wall, local y (towards the back) towards the wall; so it
    also stands square to a skewed wall (D276).
    Kitchen island (user 2026-11-19): from_wall = distance from the wall to
    the side of the cabinet facing the wall; rotated = front towards the
    wall (by 180 degrees), the position along the wall stays the same."""
    a, u, n = wall_normal(r, wall)
    if from_right:
        distance = wall_length(r, wall) - float(distance) - float(width)
    s, d = float(distance), float(from_wall)
    grad = math.degrees(math.atan2(u[1], u[0]))
    if rotated:
        # local x runs against u, local y (towards the back) into the room
        x = a[0] + u[0] * (s + float(width)) + n[0] * d
        y = a[1] + u[1] * (s + float(width)) + n[1] * d
        return x, y, grad + 180.0
    x = a[0] + u[0] * s + n[0] * (d + float(depth))
    y = a[1] + u[1] * s + n[1] * (d + float(depth))
    return x, y, grad
