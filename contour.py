"""
contour.py - non-rectangular boards (base for roof slopes, depth different
left/right, 45 degree corners; user 2026-11-15, D236/D247 step 1).

A part of the build list may also carry:
  "contour":   [[u, v], ...] the outline of the board in its own plane,
               u along l, v along b, from 0 (core/cutting size, like l and b
               of the build list); l and b are then the enclosing
               rectangle. Without it the board is a rectangle l x b.
  "slopes":    [{"from": [u, v], "to": [u, v], "angle": degrees}] edges not
               cut square to the board face (mitre/slope cut), angle between
               cut face and board face.

from_shape() reads both from the finished 3D body of a part (after any
cuts, e.g. with the plane of a roof slope), however it was cut. The rest
is pure (no FreeCAD) and unit tested: turning to length/width, area,
compare key.
"""

import math
import i18n

_tr = i18n.translator("contour")

EPS = 0.05          # mm


# ── pure ──────────────────────────────────────────────────────────────────

def _r(x):
    return round(float(x) + 0.0, 1)


def face(contour):
    """Area (mm²) by the shoelace formula."""
    if not contour:
        return 0.0
    s = 0.0
    for (x0, y0), (x1, y1) in zip(contour, contour[1:] + contour[:1]):
        s += x0 * y1 - x1 * y0
    return abs(s) / 2.0


def centroid(contour):
    """Area centroid (u, v) of the outline (like FreeCAD's CenterOfMass of a
    flat face; the Furnier-Planer matches fronts by it)."""
    n = len(contour)
    a = cu = cv = 0.0
    for i in range(n):
        u0, v0 = contour[i]
        u1, v1 = contour[(i + 1) % n]
        k = u0 * v1 - u1 * v0
        a += k
        cu += (u0 + u1) * k
        cv += (v0 + v1) * k
    if abs(a) < 1e-9:
        us, vs = [p[0] for p in contour], [p[1] for p in contour]
        return (min(us) + max(us)) / 2.0, (min(vs) + max(vs)) / 2.0
    return cu / (3.0 * a), cv / (3.0 * a)


def frame_dims(contour):
    us = [p[0] for p in contour]
    vs = [p[1] for p in contour]
    return max(us) - min(us), max(vs) - min(vs)


def is_rect(contour, l=None, b=None):
    """Four corners, axis-parallel, (optionally) exactly l x b."""
    if not contour or len(contour) != 4:
        return not contour
    us = sorted({_r(p[0]) for p in contour})
    vs = sorted({_r(p[1]) for p in contour})
    if len(us) != 2 or len(vs) != 2:
        return False
    if l is not None and abs((us[1] - us[0]) - l) > 0.2:
        return False
    if b is not None and abs((vs[1] - vs[0]) - b) > 0.2:
        return False
    return True


def normalize(points):
    """From 0, rounded, counter-clockwise, without doubles and without points on
    a straight line; start at the bottom left."""
    pts = [(float(u), float(v)) for u, v in points]
    if len(pts) < 3:
        return []
    u0, v0 = min(p[0] for p in pts), min(p[1] for p in pts)
    pts = [(u - u0, v - v0) for u, v in pts]
    # doubles gone
    in_ = []
    for p in pts:
        if not in_ or math.hypot(p[0] - in_[-1][0], p[1] - in_[-1][1]) > EPS:
            in_.append(p)
    if len(in_) > 1 and math.hypot(in_[0][0] - in_[-1][0], in_[0][1] - in_[-1][1]) <= EPS:
        in_.pop()
    # points on a straight line gone
    i = 0
    while len(in_) > 3 and i < len(in_):
        a, b, c = in_[i - 1], in_[i], in_[(i + 1) % len(in_)]
        cross = (b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0])
        if abs(cross) < EPS * max(1.0, math.hypot(c[0] - a[0], c[1] - a[1])):
            in_.pop(i)
            i = max(i - 1, 0)
        else:
            i += 1
    # counter-clockwise
    s = sum(x0 * y1 - x1 * y0 for (x0, y0), (x1, y1) in zip(in_, in_[1:] + in_[:1]))
    if s < 0:
        in_.reverse()
    # start: smallest v, then smallest u
    k = min(range(len(in_)), key=lambda j: (round(in_[j][1], 1), round(in_[j][0], 1)))
    in_ = in_[k:] + in_[:k]
    return [[_r(u), _r(v)] for u, v in in_]


def swap(contour, slopes=None):
    """Swap u and v (length/width swapped), the order stays counter-clockwise.
    contour may be None (rectangle with a slope cut)."""
    k = normalize([(v, u) for u, v in contour]) if contour else None
    s = [{"from": [x["from"][1], x["from"][0]], "to": [x["to"][1], x["to"][0]], "angle": x["angle"]}
         for x in (slopes or [])]
    return k, s


def swap_edges(edges_contour):
    """contour_edges with u/v swapped (like swap)."""
    return [dict(k, **{"from": [k["from"][1], k["from"][0]]}, to=[k["to"][1], k["to"][0]])
            for k in (edges_contour or [])]


def _distance_segment(p, a, e):
    ax, ay = e[0] - a[0], e[1] - a[1]
    n = ax * ax + ay * ay
    t = 0.0 if n == 0 else max(0.0, min(1.0, ((p[0] - a[0]) * ax + (p[1] - a[1]) * ay) / n))
    return math.hypot(p[0] - a[0] - t * ax, p[1] - a[1] - t * ay)


def edges_assign(contour, points):
    """Which outline edge carries which band? points = [(edge, (u, v))] the
    middle of each band strip in outline coordinates (lies just outside).
    -> [{"from", "to", "edge"}], per band the nearest edge (user 2026-11-15:
    in the cut list the band was at the back)."""
    if not contour:
        return []
    segments = list(zip(contour, contour[1:] + contour[:1]))
    out = []
    for name, pt in points:
        a, e = min(segments, key=lambda s: _distance_segment(pt, s[0], s[1]))
        out.append({"from": list(a), "to": list(e), "edge": name})
    return out


def key(contour, slopes=None):
    """For comparing equal parts (parts_list.merge): rectangle = None."""
    if not contour and not slopes:
        return None
    return (tuple(tuple(p) for p in (contour or [])),
            tuple(sorted((tuple(x["from"]), tuple(x["to"]), x["angle"]) for x in (slopes or []))))


def text(contour, slopes=None):
    """Short for lists: "Trapez", "5 Ecken", "+ Slope 30°"."""
    if not contour and not slopes:
        return ""
    if not contour:
        w = sorted({x["angle"] for x in slopes})
        return _tr("Slanted cut ") + "/".join(f"{x:g}°" for x in w)
    n = len(contour)
    names = {3: _tr("Triangle"), 4: _tr("Quadrilateral")}
    t = names.get(n) or _tr("{0} corners").format(n)
    if n == 4 and not is_rect(contour):
        us = {p[0] for p in contour}
        vs = {p[1] for p in contour}
        if len(us) == 2 or len(vs) == 2:
            t = _tr("Trapezoid")
    w = sorted({x["angle"] for x in (slopes or [])})
    if w:
        t += _tr(", slanted cut ") + "/".join(f"{x:g}°" for x in w)
    return t


# ── Drawing (pure, for cabinet_svg; step 2b, user 2026-11-15) ───────────────

def in_outline(poly, x, y, tol=0.5):
    """Is (x, y) inside the outline (or at most tol from the edge)?"""
    n = len(poly)
    if n < 3:
        return True
    inner = False
    for i in range(n):
        (x0, y0), (x1, y1) = poly[i - 1], poly[i]
        if (y0 > y) != (y1 > y):
            if x < x0 + (y - y0) * (x1 - x0) / (y1 - y0):
                inner = not inner
    if inner:
        return True
    return any(_distance_segment((x, y), poly[i - 1], poly[i]) <= tol for i in range(n))


def hull(points):
    """Convex hull (counter-clockwise)."""
    pts = sorted(set((round(float(x), 6), round(float(y), 6)) for x, y in points))
    if len(pts) < 3:
        return pts

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
    bottom, top = [], []
    for p in pts:
        while len(bottom) >= 2 and cross(bottom[-2], bottom[-1], p) <= 0:
            bottom.pop()
        bottom.append(p)
    for p in reversed(pts):
        while len(top) >= 2 and cross(top[-2], top[-1], p) <= 0:
            top.pop()
        top.append(p)
    return bottom[:-1] + top[:-1]


def to_outer(poly, offset):
    """Move edges outwards: offset = {i: mm} for the edge poly[i] -> poly[i+1]
    (counter-clockwise, e.g. edge band on the core outline). The corners are
    the intersections of the neighbouring edges."""
    n = len(poly)
    if n < 3 or not any(offset.values()):
        return [tuple(map(float, p)) for p in poly]
    lines = []
    for i in range(n):
        a, e = poly[i], poly[(i + 1) % n]
        dx, dy = e[0] - a[0], e[1] - a[1]
        lg = math.hypot(dx, dy) or 1.0
        nx, ny = dy / lg, -dx / lg            # outwards (counter-clockwise)
        t = float(offset.get(i, 0.0) or 0.0)
        lines.append(((a[0] + nx * t, a[1] + ny * t), (dx, dy)))
    out = []
    for i in range(n):
        (p1, d1), (p2, d2) = lines[i - 1], lines[i]
        det = d1[0] * d2[1] - d1[1] * d2[0]
        if abs(det) < 1e-9:
            out.append(p2)
            continue
        t = ((p2[0] - p1[0]) * d2[1] - (p2[1] - p1[1]) * d2[0]) / det
        out.append((p1[0] + t * d1[0], p1[1] + t * d1[1]))
    return out


def corners_angle(poly):
    """Inner angle of every corner that isn't square: [(i, degrees)]."""
    n = len(poly)
    out = []
    for i in range(n):
        a, b, c = poly[i - 1], poly[i], poly[(i + 1) % n]
        v1 = (a[0] - b[0], a[1] - b[1])
        v2 = (c[0] - b[0], c[1] - b[1])
        l1, l2 = math.hypot(*v1), math.hypot(*v2)
        if not l1 or not l2:
            continue
        w = math.degrees(math.acos(max(-1.0, min(1.0, (v1[0] * v2[0] + v1[1] * v2[1]) / (l1 * l2)))))
        if abs(w - 90.0) > 0.2:
            out.append((i, round(w, 1)))
    return out


def span(poly, axis, value):
    """Where does the line x = value (axis 0) or y = value (axis 1) cut the
    outline? -> (min, max) of the other coordinate or None."""
    o = 1 - axis
    hits = []
    n = len(poly)
    for i in range(n):
        a, e = poly[i - 1], poly[i]
        if (a[axis] - value) * (e[axis] - value) > 0 or a[axis] == e[axis]:
            if a[axis] == e[axis] == value:
                hits += [a[o], e[o]]
            continue
        t = (value - a[axis]) / (e[axis] - a[axis])
        hits.append(a[o] + t * (e[o] - a[o]))
    return (min(hits), max(hits)) if hits else None


def side_from(a, e, l, b, tol=0.6):
    """Edge (core coordinates) -> "front"/"back"/"bottom"/"top" (at the side of
    the enclosing rectangle) or None (sloped/inside)."""
    if abs(a[1] - e[1]) < tol:
        if abs(a[1]) < tol:
            return "front"
        if abs(a[1] - b) < tol:
            return "back"
    if abs(a[0] - e[0]) < tol:
        if abs(a[0]) < tol:
            return "bottom"
        if abs(a[0] - l) < tol:
            return "top"
    return None


# ── FreeCAD: from the 3D body ─────────────────────────────────────────────

def _vec(a):
    import FreeCAD
    return FreeCAD.Vector(float(a[0]), float(a[1]), float(a[2]))


def from_shape(shape, frame, l, b, d, with_plane=None):
    """Outline + slope cuts of a part from its body (local cabinet coordinates,
    like frame). -> (contour, slopes); (None, []) for a rectangle l x b with
    straight edges. with_plane (dict) gets "uv": point -> (u, v) in the
    outline."""
    o = _vec(frame.get("o", (0, 0, 0)))
    axes = [_vec(frame.get(k, dflt)) for k, dflt in (("x", (1, 0, 0)), ("y", (0, 1, 0)), ("z", (0, 0, 1)))]
    dims = [float(m) for m in frame["size"]]
    # thickness direction = the axis with the size d
    i_d = min(range(3), key=lambda i: abs(dims[i] - d))
    rest = [i for i in range(3) if i != i_d]
    # which of the two others is l? (the one closer to l)
    if abs(dims[rest[0]] - l) + abs(dims[rest[1]] - b) > abs(dims[rest[1]] - l) + abs(dims[rest[0]] - b):
        rest.reverse()
    au, av, at = axes[rest[0]], axes[rest[1]], axes[i_d]

    faces = [f for f in shape.Faces if f.Surface.TypeId == "Part::GeomPlane"
                and abs(abs(f.Surface.Axis.dot(at)) - 1.0) < 1e-6]
    if not faces:
        return None, []
    large = max(faces, key=lambda f: f.Area)
    pts = [((v.Point - o).dot(au), (v.Point - o).dot(av)) for v in large.OuterWire.OrderedVertexes]
    u0, v0 = min(p[0] for p in pts), min(p[1] for p in pts)
    if with_plane is not None:
        with_plane["uv"] = lambda point: ((point - o).dot(au) - u0, (point - o).dot(av) - v0)
        # (u, v) in the outline -> point (local) in the middle of the board thickness
        middle_d = dims[i_d] / 2.0
        with_plane["xyz"] = lambda u, v: [o[j] + au[j] * (u + u0) + av[j] * (v + v0) + at[j] * middle_d
                                         for j in range(3)]

    # slope cuts: neighbour faces of the big face that are not square to it
    slopes = []
    for edge in large.OuterWire.Edges:
        for f in shape.Faces:
            if f.isSame(large) or f.Surface.TypeId != "Part::GeomPlane":
                continue
            if not any(k.isSame(edge) for k in f.Edges):
                continue
            cos = abs(f.Surface.Axis.dot(at))
            angle = round(90.0 - math.degrees(math.asin(min(1.0, cos))), 1)
            if abs(angle - 90.0) > 0.5:
                a, e = edge.Vertexes[0].Point, edge.Vertexes[-1].Point
                slopes.append({"from": [_r((a - o).dot(au) - u0), _r((a - o).dot(av) - v0)],
                                  "to": [_r((e - o).dot(au) - u0), _r((e - o).dot(av) - v0)],
                                  "angle": angle})
    contour = normalize(pts)
    if is_rect(contour, l, b) and not slopes:
        return None, []
    return contour, slopes


def apply(part, shape, strip=None):
    """Puts contour/slopes into the build list part (l/b = enclosing rectangle
    of the outline). Rectangle: nothing. strips = [(edge, shape)] the band
    strips of the part: their position on the outline -> "contour_edges"."""
    plane = {}
    contour, slopes = from_shape(shape, part["bounds"], float(part["l"]), float(part["b"]),
                                  float(part["d"]), with_plane=plane)
    part.pop("contour", None)
    part.pop("slopes", None)
    part.pop("contour_edges", None)
    part.pop("outline", None)
    if contour is None:
        return part
    lu, lv = frame_dims(contour)
    part["l"], part["b"] = _r(lu), _r(lv)
    # where the cut outline lies (sidecar: the planner matches the front by
    # centroid and size of the real face, user 2026-11-21)
    if "xyz" in plane:
        su, sv = centroid(contour)
        part["outline"] = {"middle": [_r(c) for c in plane["xyz"](su, sv)], "wh": [_r(lu), _r(lv)]}
    # only smaller, but rectangular: new sizes, no outline
    if not is_rect(contour):
        part["contour"] = contour
        if strip and "uv" in plane:
            points = [(k, plane["uv"](sh.BoundBox.Center)) for k, sh in strip
                      if sh is not None and not sh.isNull()]
            part["contour_edges"] = [dict(x, **{"from": [_r(c) for c in x["from"]]}, to=[_r(c) for c in x["to"]])
                                     for x in edges_assign(contour, points)]
    if slopes:
        part["slopes"] = slopes
    return part
