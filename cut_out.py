"""
cut_out.py - cut-outs in cabinet boards (user 2026-11-13): rectangle, round
or rectangle with radius, as a prism square to the board it was made on.
It cuts the board itself and every part on its way that the entry ticks
(user 2026-12-25: one tick per part, e.g. from the side through the outer
side, partitions and the other side). Drawers, fronts and doors stay
whole (D199). Per cabinet (D200).

Pure (no FreeCAD), so `python3 -m unittest` checks the maths;
CabinetFeature builds the body from it.

Entry (cabinet property CutOuts, JSON list):
  {"part": "side_left",              board it was made on
   "shape": "rect"|"round"|"rect_rounded",
   "width", "height",                rectangle (round: "diameter")
   "radius",                         only rect_rounded
   "a", "a_ref": "min"|"max",        distance to the edge along the 1st axis
   "b", "b_ref": "min"|"max",        distance to the edge along the 2nd axis
                                     (rectangles: board edge to cut-out edge,
                                     round: board edge to the centre, user
                                     2026-12-25)
   "through_parts": [token, ...]}   the other parts it goes through
                                     (user 2026-12-25, D: tick list), see
                                     resolve(); "*" = every part it hits

Older files carry "through": "all"|"part"|"side"|"lid"|"inner" instead;
resolve() maps it to the same list.

A token is the part_id of a part of the cabinet that builds the board
("side_left"), for a part of another cabinet under the same worktop
"<object name>:<part_id>".

Board axes (world): the thin direction is the normal, the two others span
the face, in a fixed order:
  normal x (side, partition):        1st axis y (front = min), 2nd axis z
  normal y (back panel):             1st axis x (left = min), 2nd axis z
  normal z (bottom, top, shelves):   1st axis x (left = min), 2nd axis y
"""
import i18n

_tr = i18n.translator("cut_out")

SHAPES = ("rect", "round", "rect_rounded")
_AXES = ("x", "y", "z")
_FACE = {"x": ("y", "z"), "y": ("x", "z"), "z": ("x", "y")}

# edge names per axis for display (min, max)
EDGES_NAMES = {"x": ("left", "right"), "y": ("front", "back"), "z": ("bottom", "top")}


# inner boards (user 2026-11-14): "through all" on a fixed shelf cuts only
# the inner panels, not top/bottom - for that you draw on the top or bottom
_INNER = (("bottom", ("fixed_shelf_", "shelf_", "loose_shelf_")),
          ("side", ("partition_",)))


def inner_group(part_id):
    """"bottom" (fixed shelves/shelves), "side" (partitions) or None."""
    t = str(part_id or "")
    for group, starts in _INNER:
        if t.startswith(starts):
            return group
    return None


def normal(box):
    """Thin direction of a board from its world box (x0, x1, y0, y1, z0, z1)."""
    ext = {a: box[2 * i + 1] - box[2 * i] for i, a in enumerate(_AXES)}
    return min(_AXES, key=lambda a: ext[a])


def faces_axes(box):
    return _FACE[normal(box)]


def _range(box, axis):
    i = _AXES.index(axis)
    return box[2 * i], box[2 * i + 1]


def dims(e):
    """(width, height) of the form in the board face."""
    if e.get("shape") == "round":
        d = float(e.get("diameter") or 0)
        return d, d
    return float(e.get("width") or 0), float(e.get("height") or 0)


def to_edge(e, key):
    """Distance a or b from the board edge to the near edge of the cut-out.
    Round cut-outs store the distance to the centre (user 2026-12-25)."""
    value = float(e.get(key) or 0)
    if e.get("shape") == "round":
        value -= float(e.get("diameter") or 0) / 2.0
    return value


def to_centre(e, key):
    """Distance a or b from the board edge to the centre of the cut-out."""
    w, h = dims(e)
    value = float(e.get(key) or 0)
    if e.get("shape") != "round":
        value += (w if key == "a" else h) / 2.0
    return value


def keep_place(old, new):
    """new (shape switched, sizes set) with a and b so the centre stays where
    it was in old: round counts to the centre, rectangles to the edge."""
    out = dict(new)
    for key in ("a", "b"):
        w, h = dims(out)
        c = to_centre(old, key)
        if out.get("shape") != "round":
            c -= (w if key == "a" else h) / 2.0
        out[key] = int(round(c))
    return out


def limits(e, key, size_face):
    """(min, max) of a or b that keeps the cut-out on the board face."""
    w, h = dims(e)
    s = w if key == "a" else h
    if e.get("shape") == "round":
        return s / 2.0, max(s / 2.0, size_face - s / 2.0)
    return 0.0, max(0.0, size_face - s)


def prism(e, board_box, cabinet_box, outer_box=None):
    """World prism of an entry: {"normal", "axes": (a1, a2),
    "ranges": {axis: (min, max)}, "form", "radius"}. None if the sizes don't
    work. outer_box: board including edge band. The distances count from this
    finished edge; at an edge the cut goes through the band."""
    form = e.get("shape") if e.get("shape") in SHAPES else "rect"
    n = normal(board_box)
    a1, a2 = _FACE[n]
    w, h = dims(e)
    if w <= 0 or h <= 0:
        return None
    # distances from the finished edge, with edge band (D202, user 2026-11-13)
    done = outer_box or board_box
    ranges = {}
    for axis, size, distance, ref in ((a1, w, e.get("a"), e.get("a_ref")),
                                         (a2, h, e.get("b"), e.get("b_ref"))):
        lo, hi = _range(done, axis)
        start = to_edge(e, "a" if axis == a1 else "b")
        if ref == "max":
            ranges[axis] = (hi - start - size, hi - start)
        else:
            ranges[axis] = (lo + start, lo + start + size)
    # at a board edge (notch, user 2026-11-13): cut past the edge, otherwise a
    # paper-thin rest stays
    centre = {axis: (ranges[axis][0] + ranges[axis][1]) / 2.0 for axis in (a1, a2)}
    U, V = face(done)
    round_corners = corners(*_in_face_from(ranges, done, a1, a2), U, V)
    for axis in (a1, a2):
        lo, hi = _range(done, axis)
        b0, b1 = ranges[axis]
        ranges[axis] = (lo - 1.0 if b0 <= lo + _EDGE else b0,
                           hi + 1.0 if b1 >= hi - _EDGE else b1)
    if e.get("through") == "part":
        ranges[n] = _range(board_box, n)
    else:
        lo, hi = _range(cabinet_box, n)
        ranges[n] = (lo, hi)
    # a little past the faces so the cut goes cleanly through
    lo, hi = ranges[n]
    ranges[n] = (lo - 1.0, hi + 1.0)
    r = 0.0
    if form == "rect_rounded":
        r = max(0.0, min(float(e.get("radius") or 0), w / 2.0 - 0.01, h / 2.0 - 0.01))
        if r <= 0 or not any(round_corners):
            form, r = "rect", 0.0
    return {"normal": n, "axes": (a1, a2), "ranges": ranges,
            "shape": form, "radius": r, "size": (w, h), "centre": centre,
            "corners": round_corners if form == "rect_rounded" else (False,) * 4}


_EDGE = 0.01       # mm: this close to the board edge counts as "at the edge"


def _in_face_from(ranges, box, a1, a2):
    (u0, _u1), (v0, _v1) = _range(box, a1), _range(box, a2)
    (b0, b1), (c0, c1) = ranges[a1], ranges[a2]
    return b0 - u0, c0 - v0, b1 - b0, c1 - c0


def corners(u0, v0, w, h, U, V):
    """Which corners of a rectangle with radius are round, in the order
    (u min, v min), (u max, v min), (u max, v max), (u min, v max). If a side
    lies at the board edge (notch), the corners on that side stay square: the
    cut runs straight out of the edge (user 2026-11-13: otherwise a loose
    piece of radius stayed in the corner)."""
    left = u0 <= _EDGE
    right = u0 + w >= U - _EDGE
    bottom = v0 <= _EDGE
    top = v0 + h >= V - _EDGE
    return (not (left or bottom), not (right or bottom),
            not (right or top), not (left or top))


def local(part, cut_box, pr, thickness_through):
    """Feature for the part sheet of a cut board, in part_features part
    coordinates (origin = face middle, u along `l`, v along `b`, both rise
    with their world axis).

    part: build list entry (l, b, frame o + dims), cut_box: world box of the
    cut area (common), pr: prism(...), through_thickness: the cut goes
    through the whole thickness. If the board lies in the same plane as the
    cut-out, its exact form applies, otherwise the rectangle of the cut area.
    None if the axes can't be matched."""
    r = part.get("bounds") or {}
    o, m = r.get("o"), r.get("size")
    if not (isinstance(o, (list, tuple)) and isinstance(m, (list, tuple))
            and len(o) == 3 and len(m) == 3):
        return None
    l, b = float(part.get("l") or 0), float(part.get("b") or 0)
    box = (o[0], o[0] + m[0], o[1], o[1] + m[1], o[2], o[2] + m[2])
    n = normal(box)
    a1, a2 = _FACE[n]
    ext = {a: float(m[i]) for i, a in enumerate(_AXES)}
    # which face axis is l, which b (same length: fixed order)
    if abs(ext[a1] - l) < 0.6 and abs(ext[a2] - b) < 0.6:
        ul, vb = a1, a2
    elif abs(ext[a2] - l) < 0.6 and abs(ext[a1] - b) < 0.6:
        ul, vb = a2, a1
    else:
        return None
    same_plane = pr["normal"] == n
    if same_plane:
        ranges = pr["ranges"]
    else:
        ranges = {a: _range(cut_box, a) for a in _AXES}
    u0b, u1b = _range(box, ul)
    v0b, v1b = _range(box, vb)
    u0, u1 = max(ranges[ul][0], u0b), min(ranges[ul][1], u1b)
    v0, v1 = max(ranges[vb][0], v0b), min(ranges[vb][1], v1b)
    if u1 - u0 < 0.05 or v1 - v0 < 0.05:
        return None
    form = pr["shape"] if same_plane else "rect"
    # size as entered (1st x 2nd face axis), for the text
    a1, a2 = pr["axes"]
    if same_plane:
        g = pr.get("size") or (ranges[a1][1] - ranges[a1][0], ranges[a2][1] - ranges[a2][0])
        input_ = (round(g[0], 2), round(g[1], 2))
    else:
        input_ = (round(u1 - u0, 2), round(v1 - v0, 2))
    ek = tuple(pr.get("corners") or (True,) * 4) if form == "rect_rounded" else (False,) * 4
    if ul != a1:        # u is the 2nd axis: corners mirrored
        ek = (ek[0], ek[3], ek[2], ek[1])
    if form == "round" and pr.get("centre"):
        # the whole circle as entered: at a board edge the ranges reach past
        # it, the centre must stay (user 2026-12-25: measured to the centre)
        c, d = pr["centre"], input_[0]
        u0, u1 = c[ul] - d / 2.0, c[ul] + d / 2.0
        v0, v1 = c[vb] - d / 2.0, c[vb] + d / 2.0
    return {"kind": "cut_out", "shape": form, "input": input_, "corners": list(ek),
            "rect": (round(u0 - u0b - l / 2.0, 2), round(v0 - v0b - b / 2.0, 2),
                     round(u1 - u0, 2), round(v1 - v0, 2)),
            "radius": round(pr["radius"], 2) if form == "rect_rounded" else 0.0,
            "through": bool(thickness_through)}


def text(f):
    """"Ausschnitt 200 × 80, R 10, durch" for the sheet's footer."""
    _u, _v, w, h = f["rect"]
    if f.get("input"):
        w, h = f["input"]
    if f["shape"] == "round":
        dim = f"Ø{w:g}"
    else:
        dim = f"{w:g} × {h:g}"
        if f.get("radius"):
            dim += f", R {f['radius']:g}"
    return _tr("Cut-out {0}").format(dim) + (_tr(", through") if f.get("through") else _tr(", not through"))


# ── Drawing in the editor (step 2, user 2026-11-13) ────────────────────────
# Board face: u along the 1st axis (min left), v along the 2nd axis (min
# bottom). Sizes in mm, origin = corner (min, min).

def face(box):
    """(U, V): length of the board face along the 1st and 2nd axis."""
    a1, a2 = faces_axes(box)
    (u0, u1), (v0, v1) = _range(box, a1), _range(box, a2)
    return u1 - u0, v1 - v0


def in_face(e, U, V):
    """(u0, v0, w, h) of the cut-out in the board face."""
    w, h = dims(e)
    a, b = to_edge(e, "a"), to_edge(e, "b")
    u0 = U - a - w if e.get("a_ref") == "max" else a
    v0 = V - b - h if e.get("b_ref") == "max" else b
    return u0, v0, w, h


def dim_lines(e, U, V):
    """Dimension lines of the cut-out: per line {"key", "value",
    "direction": "h"|"v", "from", "to" (u, v), "outer": +1|-1 (offset of the
    line away from the cut-out, 0 = on the line itself)}. The number of each
    line is the value a click changes.

    Distance a horizontal at half height from the reference edge to the
    cut-out, distance b vertical at half width; width (or Ø) on the side
    opposite b, height on the side opposite a. Round: a and b run to the
    centre (user 2026-12-25)."""
    u0, v0, w, h = in_face(e, U, V)
    around, vm = u0 + w / 2.0, v0 + h / 2.0
    a_max, b_max = e.get("a_ref") == "max", e.get("b_ref") == "max"
    lines = []
    if e.get("shape") == "round":
        lines.append({"key": "a", "value": U - around if a_max else around, "direction": "h",
                      "from": (around, vm) if a_max else (0.0, vm),
                      "to": (U, vm) if a_max else (around, vm), "outer": 0})
        lines.append({"key": "b", "value": V - vm if b_max else vm, "direction": "v",
                      "from": (around, vm) if b_max else (around, 0.0),
                      "to": (around, V) if b_max else (around, vm), "outer": 0})
    else:
        if a_max:
            lines.append({"key": "a", "value": U - u0 - w, "direction": "h",
                          "from": (u0 + w, vm), "to": (U, vm), "outer": 0})
        else:
            lines.append({"key": "a", "value": u0, "direction": "h",
                          "from": (0.0, vm), "to": (u0, vm), "outer": 0})
        if b_max:
            lines.append({"key": "b", "value": V - v0 - h, "direction": "v",
                          "from": (around, v0 + h), "to": (around, V), "outer": 0})
        else:
            lines.append({"key": "b", "value": v0, "direction": "v",
                          "from": (around, 0.0), "to": (around, v0), "outer": 0})
    round_ = e.get("shape") == "round"
    vb = v0 if b_max else v0 + h            # opposite b
    lines.append({"key": "diameter" if round_ else "width", "value": w,
                   "direction": "h", "from": (u0, vb), "to": (u0 + w, vb),
                   "outer": -1 if b_max else 1})
    if not round_:
        ua = u0 if a_max else u0 + w        # opposite a
        lines.append({"key": "height", "value": h, "direction": "v",
                       "from": (ua, v0), "to": (ua, v0 + h),
                       "outer": -1 if a_max else 1})
    if e.get("shape") == "rect_rounded":
        lines.append({"key": "radius", "value": float(e.get("radius") or 0),
                       "direction": "r", "from": (u0, v0), "to": (u0 + w, v0 + h),
                       "outer": 0})
    return lines


def set_value(e, key, value):
    """New entry with one dimension changed (click on the number). Distances
    from 0, sizes from 1."""
    new = dict(e)
    value = max(0 if key in ("a", "b", "radius") else 1, int(round(float(value))))
    new[key] = value
    return new


# ── Parts the cut-out goes through (user 2026-12-25) ───────────────────────
# One tick per part the prism hits, in order from the board inward. The
# board itself is always cut.

ALL = "*"


def part_of(token):
    """part_id of a token ("Korpus001:side_left" -> "side_left")."""
    return str(token or "").rsplit(":", 1)[-1]


def _overlap(a, b):
    return min(a[1], b[1]) - max(a[0], b[0])


def hits(pr, host, items):
    """Parts the prism pr hits: [(token, offset)], the host first, then by
    distance along the normal (offset: signed, from the middle of the host
    to the middle of the part). items: [(token, box)], several boxes per
    token (edge band) count as one part."""
    n = pr["normal"]
    i_n = _AXES.index(n)
    found = {}
    order = []
    for token, box in items:
        if not box:
            continue
        ok = all(_overlap(_range(box, a), pr["ranges"][a]) > (0.0 if a == n else 0.05) for a in _AXES)
        if not ok:
            continue
        if token not in found:
            found[token] = [box]
            order.append(token)
        else:
            found[token].append(box)

    def middle(boxes):
        return (min(b[2 * i_n] for b in boxes) + max(b[2 * i_n + 1] for b in boxes)) / 2.0
    if host in found:
        h = middle(found[host])
    else:
        h = (pr["ranges"][n][0] + pr["ranges"][n][1]) / 2.0
        host_boxes = [b for t, b in items if t == host and b]
        if host_boxes:
            h = middle(host_boxes)
    out = [(t, round(middle(found[t]) - h, 3)) for t in order if t != host]
    out.sort(key=lambda x: abs(x[1]))
    return [(host, 0.0)] + out


def _side(a, b):
    """a lies on the same side of the host as b and nearer."""
    return (a > 0) == (b > 0) and abs(a) < abs(b) - 0.01 and abs(a) > 0.01


def resolve(e, host, ordered):
    """Tokens to cut (host first) from the entry and the hits [(token,
    offset)] of hits(). Without "through_parts" the older "through"
    value."""
    others = [t for t, _o in ordered if t != host]
    tp = e.get("through_parts")
    if isinstance(tp, list):
        if ALL in tp:
            return [host] + others
        want = set(str(t) for t in tp)
        return [host] + [t for t in others if t in want]
    old = e.get("through") or "all"
    # worktop and end panel: never "through everything" (user 2026-11-22)
    if part_of(host).startswith(("worktop", "end_panel_")) and old not in ("lid", "side"):
        old = "part"
    if old == "all":
        return [host] + others
    if old == "lid":
        import worktop
        return [host] + [t for t in others if part_of(t) in worktop.UPPER_BOARDS]
    if old == "inner":
        g = inner_group(part_of(host))
        return [host] + ([t for t in others if inner_group(part_of(t)) == g] if g else [])
    if old == "side":
        side = "side_" + part_of(host).rsplit("_", 1)[-1]
        stop = next(((t, o) for t, o in ordered if part_of(t) == side), None)
        if stop is None:
            return [host]
        return [host] + [t for t, o in ordered if t != host
                         and (t == stop[0] or _side(o, stop[1]))]
    return [host]


def default_parts(part_id, on_divider=False):
    """through_parts of a new entry: divider, worktop and end panel only the
    board itself, every other board through everything (as before)."""
    t = str(part_id or "")
    if on_divider or t.startswith(("worktop", "end_panel_")):
        return []
    return [ALL]


def tick(ordered, ticked, token, on):
    """New through_parts after a tick (without the host): on also ticks the
    parts between the board and this one (user 2026-12-25), off only this
    one."""
    host = ordered[0][0] if ordered else None
    off = dict(ordered)
    now = [t for t, _o in ordered if t != host and t in set(ticked)]
    if on:
        o = off.get(token, 0.0)
        now += [t for t, oo in ordered if t != host and (t == token or _side(oo, o))]
    else:
        now = [t for t in now if t != token]
    keep = set(now)
    return [t for t, _o in ordered if t in keep and t != host]


def gaps(ordered, cut):
    """Tokens not cut that lie between the board and a part that is cut:
    there a board stays standing behind the cut-out."""
    cut = set(cut)
    out = []
    for t, o in ordered[1:]:
        if t in cut:
            continue
        if any(_side(o, oo) for tt, oo in ordered[1:] if tt in cut):
            out.append(t)
    return out
