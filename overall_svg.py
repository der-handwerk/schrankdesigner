"""
overall_svg.py - overall drawing of all cabinets of a file on one A3
sheet (D422, user 2026-11-25): floor plan with walls and cabinets, one
front view per wall direction, plus an iso view.

Floor plan: outline per cabinet from width x depth at its placement
(roof_slope.world_floor_plan), wall cabinets dashed; the walls from room.py
with their length. Views and iso: the real shapes of the boards and fronts
(child objects, without drawer boxes, hardware, connectors) with
shape_projection (HLR, visible edges only). The view of a wall direction
turns the cabinets of that direction back onto the world x axis and then
takes the known front view.
"""

import datetime
import math
import os

import FreeCAD

import svg_builder as SB
import i18n

_tr = i18n.translator("overall_svg")

SIDE_W, SIDE_H = 420.0, 297.0           # A3 landscape
# user 2026-11-26: the views were small -> more steps in between
_SCALES = [0.2, 0.1, 1 / 15, 0.05, 0.04, 1 / 30, 0.025, 0.02, 0.01, 0.005]
# child objects that belong into the views (boards and fronts)
_WITH = ("_Part_", "_Front_", "_IAFront_", "_GripInsert_")


def _is_cabinet(o):
    return type(getattr(o, "Proxy", None)).__name__ == "CabinetFeature"


def cabinets(doc):
    return [o for o in (doc.Objects if doc is not None else []) if _is_cabinet(o)]


def _hangs(k):
    return str(getattr(k, "AttachMounting", "floor")) == "wall"


def _shapes(doc, k):
    """The shapes of a cabinet's boards and fronts in world position."""
    g = doc.getObject(f"{k.Name}_Group")
    out = []
    for o in (g.Group if g is not None else []):
        if not any(o.Name.startswith(k.Name + m) for m in _WITH):
            continue
        sh = getattr(o, "Shape", None)
        if sh is None or sh.isNull() or not sh.Solids:
            continue
        out.append(sh.copy())
    return out


def _direction(k):
    """Angle (degrees, 0..359) of the cabinet's local x axis in world."""
    import roof_slope
    _b, ex, _ey = roof_slope.location(k)
    return int(round(math.degrees(math.atan2(ex[1], ex[0])))) % 360


def _scale(w, h, free_w, free_h):
    for s in _SCALES:
        if w * s <= free_w and h * s <= free_h:
            return s
    return _SCALES[-1]


def _projection(shapes, rotations):
    """Visible edges of the front view after the rotations [(axis, degrees)]
    around the origin: [(u1, v1, u2, v2)], (u0, u1, v0, v1)."""
    import Part
    import shape_projection
    if not shapes:
        return [], (0.0, 0.0, 0.0, 0.0)
    comp = Part.makeCompound([f.copy() for f in shapes])
    for axis, grad in rotations:
        comp.rotate(FreeCAD.Vector(0, 0, 0), axis, grad)
    try:
        vis, _hid, bb = shape_projection.project_view(comp, "front")
    except Exception as e:
        FreeCAD.Console.PrintWarning(_tr("[OverallSVG] Projection: {0}").format(e) + "\n")
        return [], (0.0, 0.0, 0.0, 0.0)
    return vis, bb


def _lines(page, segs, bb, x0, y0, s, cls="cut"):
    """Draw segments (model mm) into the field from (x0, y0) (bottom left)."""
    u0, _u1, v0, _v1 = bb
    for a, b, c, d in segs:
        page.line(x0 + (a - u0) * s, y0 + (b - v0) * s, x0 + (c - u0) * s, y0 + (d - v0) * s, cls=cls)


def _title(page, x, y, text, s):
    page.text(x, y, f"{text}  {SB.scale_str(s)}", size=3.5, anchor="start", cls="title")


# ── Floor plan ────────────────────────────────────────────────────────────

def _floor_plan(page, doc, ks, field):
    import roof_slope
    import room
    x0, y0, fw, fh = field
    r = room.read(doc)
    points = []
    for k in ks:
        _b, ex, ey = roof_slope.location(k)
        points += roof_slope.world_floor_plan(k) + _corners(ex, ey, *_footprint(k)[0])
    corners = room.corners(r) if room.present(r) else []
    points += corners
    if not points:
        return
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    margin = 450.0                                    # room for the wall dimensions, run and overall totals
    bx0, bx1, by0, by1 = min(xs) - margin, max(xs) + margin, min(ys) - margin, max(ys) + margin
    s = _scale(bx1 - bx0, by1 - by0, fw, fh - 8)
    ox = x0 + (fw - (bx1 - bx0) * s) / 2.0
    oy = y0 + (fh - 8 - (by1 - by0) * s) / 2.0

    def p(x, y):
        return ox + (x - bx0) * s, oy + (y - by0) * s

    _title(page, x0, y0 + fh - 3, _tr("Floor plan"), s)
    if corners:
        n = len(corners)
        # one line per wall: open ones dashed (D538)
        for i in range(n):
            a, b = corners[i], corners[(i + 1) % n]
            page.line(*p(*a), *p(*b), cls="hidden" if room.is_open(r, i) else "cut")
        cx = sum(e[0] for e in corners) / n
        cy = sum(e[1] for e in corners) / n
        for i in range(n):
            a, b = corners[i], corners[(i + 1) % n]
            mx, my = (a[0] + b[0]) / 2.0, (a[1] + b[1]) / 2.0
            # dimension outside at the wall (away from the room centre)
            dx, dy = mx - cx, my - cy
            long = math.hypot(dx, dy) or 1.0
            tx, ty = p(mx + dx / long * 250.0, my + dy / long * 250.0)
            name = room.wall_name(r, i)
            if room.is_open(r, i):
                page.text(tx, ty, "open", size=2.6, cls="dim-text")
                continue
            page.text(tx, ty, f"{name} {math.hypot(b[0] - a[0], b[1] - a[1]):.0f}",
                      size=2.6, cls="dim-text")
    if corners:
        _wall_items(page, r, p, s)
    _run_totals(page, ks, p, s)
    _overall_totals(page, ks, p, s)
    for k in ks:
        q = roof_slope.world_floor_plan(k)
        page.polyline([p(*e) for e in q + [q[0]]], cls="hidden" if _hangs(k) else "detail")
        # side fillers as their own strips (user 2026-12-29)
        _b, ex, ey = roof_slope.location(k)
        for f in _footprint(k)[1]:
            c = _corners(ex, ey, *f)
            page.polyline([p(*e) for e in c + [c[0]]], cls="hidden" if _hangs(k) else "detail")
        mx = sum(e[0] for e in q) / 4.0
        my = sum(e[1] for e in q) / 4.0
        tx, ty = p(mx, my)
        page.text(tx, ty + 1.0, k.Label, size=2.4, cls="label")
        page.text(tx, ty - 2.2, f"{float(k.Width):.0f} × {float(k.Depth):.0f}", size=2.0, cls="dim-text")


# distance of the row totals from the row, on paper (mm); the overall totals
# twice as far (user 2026-12-29: the lines were a bit far away)
_ROW_GAP = 7.0

_SIDE_FILLERS = ("filler_left", "filler_right", "front_filler_left", "front_filler_right")


def _footprint(k):
    """(u0, u1, d0, d1) of everything the cabinet builds, fillers and outer
    sides included (user 2026-12-29: the totals with the fillers), and the
    side fillers on their own [(u0, u1, d0, d1)]."""
    import roof_slope
    doc = k.Document
    _b, ex, ey = roof_slope.location(k)
    z = FreeCAD.Vector(0, 0, 1)
    angle = math.degrees(math.atan2(ex[1], ex[0]))
    boxes, fillers = [], []
    for name, sh in _named_shapes(doc, k):
        c = sh.copy()
        c.rotate(FreeCAD.Vector(0, 0, 0), z, -angle)
        bb = c.BoundBox
        r = (bb.XMin, bb.XMax, bb.YMin, bb.YMax)
        boxes.append(r)
        o = doc.getObject(name)
        if str(getattr(o, "LabelSuffix", "")) in _SIDE_FILLERS:
            fillers.append(r)
    if not boxes:
        b, _ex, _ey = roof_slope.location(k)
        u = b[0] * ex[0] + b[1] * ex[1]
        f = b[0] * ey[0] + b[1] * ey[1]
        return (u, u + float(k.Width), f, f + float(k.Depth)), []
    return (min(r[0] for r in boxes), max(r[1] for r in boxes),
            min(r[2] for r in boxes), max(r[3] for r in boxes)), fillers


def _runs(ks):
    """Cabinets in a row: same direction and the same back line (within
    30 mm), standing ones only (wall cabinets only if a row has no standing
    one). [(angle, ex, ey, front, u0, u1, back)] with u along the row,
    front = the frontmost front line, back = the back line (along ey); the
    carcasses only, without fillers and fronts (user 2026-12-29; the
    overall totals have the fillers)."""
    import roof_slope
    rows = {}
    for k in ks:
        b, ex, ey = roof_slope.location(k)
        u0 = b[0] * ex[0] + b[1] * ex[1]
        u1 = u0 + float(k.Width)
        f = b[0] * ey[0] + b[1] * ey[1]
        back = f + float(k.Depth)
        key = (_direction(k), round(back / 30.0))
        rows.setdefault(key, []).append((_hangs(k), u0, u1, f, ex, ey, back))
    out = []
    for (angle, _b), items in sorted(rows.items()):
        use = [i for i in items if not i[0]] or items
        ex, ey = use[0][4], use[0][5]
        out.append((angle, ex, ey, min(i[3] for i in use), min(i[1] for i in use),
                    max(i[2] for i in use), max(i[6] for i in use)))
    return out


def _corners(ex, ey, u0, u1, d0, d1):
    return [(u * ex[0] + d * ey[0], u * ex[1] + d * ey[1])
            for u, d in ((u0, d0), (u1, d0), (u1, d1), (u0, d1))]


def _overall_totals(page, ks, p, s):
    """With more than one row: the width and the depth of the whole kitchen,
    fillers included, further out than the row totals (top and left)."""
    import roof_slope
    if len(_runs(ks)) < 2:
        return
    pts = []
    for k in ks:
        _b, ex, ey = roof_slope.location(k)
        pts += _corners(ex, ey, *_footprint(k)[0])
    x0, x1 = min(q[0] for q in pts), max(q[0] for q in pts)
    y0, y1 = min(q[1] for q in pts), max(q[1] for q in pts)
    y = y1 + 2 * _ROW_GAP / s
    pa, pb = p(x0, y), p(x1, y)
    page.line(*pa, *pb, cls="dim")
    for xx, pt in ((x0, pa), (x1, pb)):
        page.tick(*pt)
    page.text((pa[0] + pb[0]) / 2.0, pa[1] + 0.8, f"{x1 - x0:.0f}", size=2.8, cls="dim-text")
    x = x0 - 2 * _ROW_GAP / s
    pa, pb = p(x, y0), p(x, y1)
    page.line(*pa, *pb, cls="dim")
    for pt in (pa, pb):
        page.tick(*pt)
    page.text(pa[0] - 0.8, (pa[1] + pb[1]) / 2.0, f"{y1 - y0:.0f}", size=2.8, cls="dim-text", rotate=-90)


def _run_totals(page, ks, p, s):
    """Per row its total length behind it (along the wall) and its depth
    at its free end (F5, user 2026-12-29: only as many dimensions as needed; the single
    widths are in the views)."""
    def dim(pa, pb, ends, text_at, value):
        page.line(*pa, *pb, cls="dim")
        for e, pt in zip(ends, (pa, pb)):
            page.tick(*pt)
            page.line(*e, *pt, cls="dim")
        angle = math.degrees(math.atan2(pb[1] - pa[1], pb[0] - pa[0]))
        if angle > 90.0:
            angle -= 180.0
        elif angle <= -90.0:
            angle += 180.0
        page.text(*text_at, f"{value:.0f}", size=2.6, cls="dim-text", rotate=-angle)

    import roof_slope
    rects = [roof_slope.world_rect(k) for k in ks]
    for _angle, ex, ey, front, u0, u1, back in _runs(ks):
        def w(u, d):
            return p(u * ex[0] + d * ey[0], u * ex[1] + d * ey[1])

        if u1 - u0 >= 1.0:
            # behind the row, along the wall: in a corner the chains in
            # front of the rows crossed (user 2026-12-29)
            d = back + _ROW_GAP / s
            dim(w(u0, d), w(u1, d), (w(u0, back), w(u1, back)),
                w((u0 + u1) / 2.0, d + 0.8 / s), u1 - u0)
        if back - front >= 1.0:
            # at the free end of the row (user 2026-12-29: in a corner it ran
            # into the other row): the right end unless a cabinet is there
            mid = (front + back) / 2.0

            def taken(u):
                x, y = u * ex[0] + mid * ey[0], u * ex[1] + mid * ey[1]
                return any(a - 50 <= x <= b + 50 and c - 50 <= y <= d + 50
                           for a, b, c, d in rects)
            end, out = (u1, 1.0) if not taken(u1 + 300.0) or taken(u0 - 300.0) else (u0, -1.0)
            u = end + out * _ROW_GAP / s
            dim(w(u, front), w(u, back), (w(end, front), w(end, back)),
                w(u + out * 0.8 / s, mid), back - front)


def _wall_items(page, r, p, s):
    """Windows, doors, sockets and water in the floor plan (D474): window as a
    field in the wall with a glass line, door with leaf and arc, sockets and
    water as small symbols; per item the dimension from the corner at the
    wall start."""
    import room
    import wall_items as W

    def q(i, sx, d=0.0):
        x, y, _z = W.world(r, i, sx, 0.0, d)
        return p(x, y)

    for i, parts in sorted(W.all_(r).items()):
        if i >= room.count(r):
            continue
        a0, b0 = q(i, 0.0), q(i, 1.0)
        angle = math.degrees(math.atan2(b0[1] - a0[1], b0[0] - a0[0]))
        if angle > 90.0:
            angle -= 180.0
        elif angle < -90.0:
            angle += 180.0
        row = 0
        for t in sorted(parts, key=lambda t: W.range_(t)[0]):
            s0, s1, _z0, _z1 = W.range_(t, r)
            kind = t.get("kind")
            pid = f"wall_item::{i}::{t.get('id', '')}"
            if kind == "window":
                lai = max(80.0, float(t.get("reveal", 0) or 0))
                page.polyline([q(i, s0), q(i, s1), q(i, s1, -lai), q(i, s0, -lai), q(i, s0)],
                              cls="cut", id=pid)
                page.line(*q(i, s0, -lai / 2.0), *q(i, s1, -lai / 2.0), cls="detail")
                fb = float(t.get("window_sill", 0) or 0)
                if fb > 0:
                    page.polyline([q(i, s0), q(i, s0, fb), q(i, s1, fb), q(i, s1)], cls="hidden")
            elif kind == "door":
                b_ = s1 - s0
                left = t.get("hinge_side", "left") != "right"
                sh, so = (s0, s1) if left else (s1, s0)
                d = b_ if t.get("opens", "in") != "out" else -b_
                page.line(*q(i, sh), *q(i, sh, d), cls="cut", id=pid)
                arc = []
                for k_ in range(13):
                    w = math.radians(90.0 * k_ / 12.0)
                    arc.append(q(i, sh + (so - sh) * math.sin(w), d * math.cos(w)))
                page.polyline(arc, cls="hidden")
            elif kind in ("pipe_vertical", "drain"):
                d0, d1 = W.depth(t)
                mx, my = q(i, (s0 + s1) / 2.0, (d0 + d1) / 2.0)
                page.circle(mx, my, max(0.8, (s1 - s0) / 2.0 * s), cls="cut", id=pid)
            elif kind in ("box", "radiator", "pillar", "beam_down", "skirting", "pipe_horizontal",
                         "step"):
                # floor plan of the item; the beam hangs at the top: dashed; the skirting
                # broken at the doors
                # skewed beam (D496): parallelogram
                d0, d1 = W.depth(t)
                v_ = W.offset(t)
                for a_, b_ in W.pieces(r, i, t):
                    page.polyline([q(i, a_, d0), q(i, b_, d0), q(i, b_ + v_, d1), q(i, a_ + v_, d1), q(i, a_, d0)],
                                  cls="hidden" if kind in ("beam_down", "step") else "cut", id=pid)
            elif kind == "exhaust":
                mx, my = q(i, (s0 + s1) / 2.0, 0.0)
                page.circle(mx, my, max(0.8, (s1 - s0) / 2.0 * s), cls="detail", id=pid)
            else:
                sm = (s0 + s1) / 2.0
                mx, my = q(i, sm, 120.0)
                rr = max(0.8, 60.0 * s)
                page.circle(mx, my, rr, cls="detail", id=pid)
                chars = {"socket": "S", "switch": "L"}.get(kind) \
                    or ("A" if t.get("water") == "outflow" else "W")
                page.text(mx, my - rr * 0.45, chars, size=max(1.6, rr * 1.2), cls="label")
            # dimension from the corner: to the left edge (window/door) or the middle
            if kind == "skirting":
                continue        # runs along the wall, no dimension
            until = (s0 + s1) / 2.0 if kind in W.MIDDLE else s0
            dm = 380.0 + 110.0 * row
            row += 1
            pa, pb = q(i, 0.0, dm), q(i, until, dm)
            page.line(*pa, *pb, cls="dim")
            for pt in (pa, pb):
                page.tick(pt[0], pt[1])
            page.line(*q(i, until, 0.0), *pb, cls="dim")
            mx_, my_ = (pa[0] + pb[0]) / 2.0, (pa[1] + pb[1]) / 2.0
            page.text(mx_, my_ - 0.8, f"{until:.0f}", size=2.2, cls="dim-text", rotate=-angle)


# ── Views per wall direction ──────────────────────────────────────────────

def _view_groups(ks):
    """{angle: [cabinets]} per direction of the cabinet x axis, in the order
    you see the walls standing in the room, left to right (user 2026-12-29:
    the views were swapped): the x axis angle falls from wall to wall
    (left wall 90, back wall 0, right wall -90), the start after the
    biggest gap."""
    groups = {}
    for k in ks:
        groups.setdefault(_direction(k), []).append(k)
    angles = sorted(groups, reverse=True)
    if len(angles) > 1:
        gaps = [((angles[i] - angles[i + 1]) % 360, i + 1) for i in range(len(angles) - 1)]
        gaps.append(((angles[-1] - angles[0]) % 360, 0))
        start = max(gaps)[1]
        angles = angles[start:] + angles[:start]
    return {a: groups[a] for a in angles}


def _view_name(doc, angle):
    """Name of the wall the cabinets of this direction stand at (its running
    direction matches), else "Ansicht"."""
    import room
    r = room.read(doc)
    if not room.present(r):
        return _tr("View")
    for i, (a, b) in enumerate(room.walls(r)):
        w = int(round(math.degrees(math.atan2(b[1] - a[1], b[0] - a[0])))) % 360
        if min((w - angle) % 360, (angle - w) % 360) <= 2:
            return _tr("View {0}").format(room.wall_name(r, i))
    return _tr("View")


def _named_shapes(doc, k):
    """[(object name, shape)] of a cabinet's boards and fronts in world position."""
    g = doc.getObject(f"{k.Name}_Group")
    out = []
    for o in (g.Group if g is not None else []):
        if not any(o.Name.startswith(k.Name + m) for m in _WITH):
            continue
        sh = getattr(o, "Shape", None)
        if sh is None or sh.isNull() or not sh.Solids:
            continue
        out.append((o.Name, sh))
    return out


def _seen_from_front(o):
    tid = str(getattr(o, "LabelSuffix", "") or "")
    return (tid == "plinth_front"
            or tid.startswith(("filler_", "front_filler_", "cover_panel_", "worktop", "end_panel_")))


def _outline_segs(o, sh, a=-1e9, b=1e9):
    """Worktop and end panel with a 45 degree mitre (user 2026-12-30): the
    real outline from the front (hull of the corners in x/z), so the joint
    shows; every other part (and an uncut one) its rectangle (None).
    a, b: the view's limits along the wall (corner cut, _view_data)."""
    tid = str(getattr(o, "LabelSuffix", "") or "")
    if not tid.startswith(("worktop", "end_panel_")):
        return None
    from contour import hull
    h = _clip_x(hull([(round(v.Point.x, 2), round(v.Point.z, 2)) for v in sh.Vertexes]), a, b)
    segs = [(p[0], p[1], q[0], q[1]) for p, q in zip(h, h[1:] + h[:1])]
    if len(h) < 3 or all(abs(p0 - p2) < 0.05 or abs(p1 - p3) < 0.05 for p0, p1, p2, p3 in segs):
        return None
    return segs


def _clip_x(poly, a, b):
    """Polygon [(x, z)] cut to a <= x <= b (Sutherland-Hodgman, two edges)."""
    for lim, keep in ((a, lambda x: x >= a - 1e-6), (b, lambda x: x <= b + 1e-6)):
        out = []
        for i, p in enumerate(poly):
            q = poly[i - 1]
            if keep(p[0]) != keep(q[0]):
                t = (lim - q[0]) / (p[0] - q[0])
                out.append((lim, q[1] + t * (p[1] - q[1])))
            if keep(p[0]):
                out.append(p)
        poly = out
        if not poly:
            break
    return poly


# parts that end at the corner in a wall view (user 2026-12-31: worktop and
# plinth ran on over the other wall's cabinet, with nothing under them)
_CORNER_CUT = ("worktop", "plinth_front")


def _rect_segs(x0, x1, z0, z1):
    return [(x0, z0, x1, z0), (x1, z0, x1, z1), (x1, z1, x0, z1), (x0, z1, x0, z0)]


def _corner_limits(doc, angle, ks, others, parts_of):
    """(a, b) along the turned wall: the outer ends of this wall's cabinets
    (with fillers and end panels, without worktop and plinth) on a side where
    a cabinet of another wall stands, else open (an overhang at a free end
    stays)."""
    body = [b for k in ks for n, b in parts_of(k)
            if not str(getattr(doc.getObject(n), "LabelSuffix", "") or "").startswith(_CORNER_CUT)]
    if not body or not others:
        return -1e9, 1e9
    lo, hi = min(b.XMin for b in body), max(b.XMax for b in body)
    a, b_ = -1e9, 1e9
    for k in others:
        # only a wall at a right angle forms a corner with this one
        if abs(((_direction(k) - angle) % 180) - 90) > 2:
            continue
        bs = [b for _n, b in parts_of(k)]
        if not bs:
            continue
        o0, o1 = min(b.XMin for b in bs), max(b.XMax for b in bs)
        if o1 > hi + 1.0:
            b_ = hi
        if o0 < lo - 1.0:
            a = lo
    return a, b_


def _view_data(doc, angle, ks, others=()):
    """Front view of a wall direction as rectangles (user 2026-12-29: the
    full projection looked bold, lines a few mm apart): per cabinet its
    outline and its fronts; a cabinet without fronts shows its boards.
    Returns segments, bounding box (u0, u1, v0, v1) and the cabinet spans
    along the wall (u0, u1, hangs, top of the cabinet with plinth)."""
    z = FreeCAD.Vector(0, 0, 1)
    origin = FreeCAD.Vector(0, 0, 0)
    turned = {}

    def parts_of(k):
        if k.Name not in turned:
            got = []
            for name, sh in _named_shapes(doc, k):
                c = sh.copy()
                c.rotate(origin, z, -angle)
                got.append((name, c))
            turned[k.Name] = got
        return [(n, c.BoundBox) for n, c in turned[k.Name]]

    # at a corner, worktop and plinth end with this wall's cabinets
    lim_a, lim_b = _corner_limits(doc, angle, ks, [k for k in others if k not in ks], parts_of)
    segs, boxes, tops = [], [], {}
    for k in ks:
        parts, shapes = [], {}
        for name, bb_ in parts_of(k):
            if str(getattr(doc.getObject(name), "LabelSuffix", "") or "").startswith(_CORNER_CUT):
                x0_, x1_ = max(bb_.XMin, lim_a), min(bb_.XMax, lim_b)
                if x1_ - x0_ < 0.05:
                    continue
                if (x0_, x1_) != (bb_.XMin, bb_.XMax):
                    bb_ = FreeCAD.BoundBox(x0_, bb_.YMin, bb_.ZMin, x1_, bb_.YMax, bb_.ZMax)
            parts.append((name, bb_))
            shapes[name] = dict(turned[k.Name])[name]
        if not parts:
            continue
        # top of the cabinet with its plinth, without what lies on it
        # (filler on top, worktop; user 2026-12-30)
        body = [b for n, b in parts if not str(getattr(doc.getObject(n), "LabelSuffix", "") or "")
                .startswith(("filler_top", "front_filler_top", "worktop"))]
        tops[k.Name] = max(b.ZMax for b in (body or [b for _n, b in parts]))
        x0 = min(b.XMin for _n, b in parts)
        x1 = max(b.XMax for _n, b in parts)
        z0 = min(b.ZMin for _n, b in parts)
        z1 = max(b.ZMax for _n, b in parts)
        boxes.append((x0, x1, z0, z1))
        # what you see from the front (user 2026-12-29: an outline around
        # plinth and fillers looked like a big frame): doors and drawer fronts
        # (Front_N and IAFront_N), plinth panel, fillers, outer sides, worktop;
        # a cabinet without fronts shows all its boards
        fronts = [b for n, b in parts if n.startswith((k.Name + "_Front_", k.Name + "_IAFront_"))]
        if fronts:
            seen = [(n, b) for n, b in parts if n.startswith((k.Name + "_Front_", k.Name + "_IAFront_"))
                    or _seen_from_front(doc.getObject(n))]
        else:
            seen = parts
        for n, b in seen:
            got = (_outline_segs(doc.getObject(n), shapes[n], lim_a, lim_b)
                   or _rect_segs(b.XMin, b.XMax, b.ZMin, b.ZMax))
            if str(getattr(doc.getObject(n), "LabelSuffix", "") or "").startswith(("worktop", "end_panel_")):
                got = [_Keep(g) for g in got]
            segs += got
    if not boxes:
        return [], (0.0, 0.0, 0.0, 0.0), []
    bb = (min(b[0] for b in boxes), max(b[1] for b in boxes),
          min(b[2] for b in boxes), max(b[3] for b in boxes))
    # cabinet spans along the turned x axis (for the dimension chain)
    rot = FreeCAD.Rotation(z, -angle)
    spans = []
    for k in ks:
        pl = k.getGlobalPlacement()
        xs = [rot.multVec(pl.multVec(FreeCAD.Vector(x, 0, 0))).x for x in (0.0, float(k.Width))]
        spans.append((min(xs), max(xs), _hangs(k), tops.get(k.Name)))
    return segs, bb, spans


class _Keep(tuple):
    """A segment _tidy leaves where it is: the worktop and its end panels
    (user 2026-12-31: 19 mm at 1:25 lie 0.8 mm apart on paper, the tidy
    joined top and bottom into one thin line, no plate to see)."""


def _tidy(segs, tol):
    """Lines closer than tol (model mm) become one (all lines are upright or
    flat): every x and every z joins its group of values less than tol
    apart and takes the group's middle; doubles and dots go. _Keep
    segments stay as they are."""
    keep = {tuple(round(v, 3) for v in g) for g in segs if isinstance(g, _Keep)}
    segs = [g for g in segs if not isinstance(g, _Keep)]
    def groups(values):
        out, run = {}, []
        for v in sorted(set(values)) + [None]:
            if run and (v is None or v - run[-1] > tol):
                m = sum(run) / len(run)
                out.update((r, m) for r in run)
                run = []
            if v is not None:
                run.append(v)
        return out
    gx = groups([v for a, _b, c, _d in segs for v in (a, c)])
    gz = groups([v for _a, b, _c, d in segs for v in (b, d)])
    out = set()
    for a, b, c, d in segs:
        a, b, c, d = (round(v, 3) for v in (gx[a], gz[b], gx[c], gz[d]))
        if (a, b) == (c, d):
            continue
        out.add(min((a, b, c, d), (c, d, a, b)))
    for a, b, c, d in keep:
        if (a, b) != (c, d):
            out.add(min((a, b, c, d), (c, d, a, b)))
    return sorted(out)


def _views(page, doc, ks, field):
    """The views side by side at the bottom of the field; returns the height
    they take (0 without views)."""
    x0, y0, fw, fh = field
    groups = _view_groups(ks)
    if not groups:
        return 0.0
    data = [(w, _view_name(doc, w), *_view_data(doc, w, g, ks)) for w, g in groups.items()]
    data = [d for d in data if d[2]]
    if not data:
        return 0.0
    gap = 24.0          # room for the two height dimensions right of a view
    widths = [d[3][1] - d[3][0] for d in data]
    heights = [d[3][3] - d[3][2] for d in data]
    # one scale for all views, room for titles and dimensions
    s = _scale(sum(widths) + 1.0, max(heights), fw - gap * (len(data) - 1) - 16, fh - 26)
    total = sum(widths) * s + gap * (len(data) - 1)
    x = x0 + max(5.0, (fw - total) / 2.0)
    for (w, name, segs, bb, spans), bw, bh in zip(data, widths, heights):
        bottom = y0 + 12
        _title(page, x, bottom + bh * s + 6, name, s)
        _lines(page, _tidy(segs, 1.0 / s), bb, x, bottom, s, cls="detail")
        u0 = bb[0]
        # dimension chain of the standing cabinets at the bottom, total width below
        chain = sorted(sp for sp in spans if not sp[2])
        for a, b, _h, _t in chain:
            pa, pb = x + (a - u0) * s, x + (b - u0) * s
            page.line(pa, bottom - 3, pb, bottom - 3, cls="dim")
            page.tick(pa, bottom - 3)
            page.tick(pb, bottom - 3)
            page.text((pa + pb) / 2.0, bottom - 2.2, f"{b - a:.0f}", size=2.4, cls="dim-text")
        if len(chain) > 1:          # one cabinet: its width is the total
            a, b = chain[0][0], chain[-1][1]
            pa, pb = x + (a - u0) * s, x + (b - u0) * s
            page.line(pa, bottom - 9, pb, bottom - 9, cls="dim")
            page.tick(pa, bottom - 9)
            page.tick(pb, bottom - 9)
            page.text((pa + pb) / 2.0, bottom - 8.2, f"{b - a:.0f}", size=2.6, cls="dim-text")
        # heights on the right (user 2026-12-30): the cabinets with plinth,
        # then the total with filler on top or worktop, if that is more
        xr = x + bw * s + 4
        body = max((t for _a, _b, h, t in spans if not h and t is not None), default=None)
        inner = body - bb[2] if body is not None else bh
        for n_, hh in enumerate([inner] + ([bh] if bh - inner > 0.5 else [])):
            xh = xr + 6.0 * n_
            page.line(xh, bottom, xh, bottom + hh * s, cls="dim")
            page.tick(xh, bottom)
            page.tick(xh, bottom + hh * s)
            page.text(xh + 2.5, bottom + hh * s / 2.0, f"{hh:.0f}", size=2.6, cls="dim-text", rotate=-90)
        x += bw * s + gap
    return 12.0 + max(heights) * s + 10.0


# ── Iso ───────────────────────────────────────────────────────────────────

def _iso_turn(ks):
    """Turn around z (degrees) so the eye looks from the room side: the eye
    direction is the mean front direction (weighted by width). Fronts all
    one way (one row): from 45 degrees left of it, as before; a single row
    otherwise looks flat."""
    import roof_slope
    fx = fy = 0.0
    dirs = []
    for k in ks:
        _b, _ex, ey = roof_slope.location(k)
        w = float(k.Width)
        fx -= ey[0] * w
        fy -= ey[1] * w
        dirs.append(math.atan2(-ey[1], -ey[0]))
    if math.hypot(fx, fy) < 1e-6:
        fx, fy = 0.0, -1.0
    a = math.atan2(fy, fx)
    spread = max(abs(math.remainder(d - a, 2 * math.pi)) for d in dirs) if dirs else 0.0
    if spread < math.radians(30):
        a -= math.radians(45)
    # the eye a must end up at -90 degrees (the front view looks from -y)
    return math.degrees(-math.pi / 2 - a)


def _iso(page, doc, ks, field):
    x0, y0, fw, fh = field
    shapes = []
    for k in ks:
        shapes += _shapes(doc, k)
    # from the room onto the fronts, from above: first turn around z, then
    # tilt around x, then front view (user 2026-12-29: in a corner the iso
    # looked at the backs of one row)
    segs, bb = _projection(shapes, [(FreeCAD.Vector(0, 0, 1), _iso_turn(ks)),
                                    (FreeCAD.Vector(1, 0, 0), math.degrees(math.atan(1 / math.sqrt(2))))])
    if not segs:
        return
    w, h = bb[1] - bb[0], bb[3] - bb[2]
    # without scale: fill the field (user 2026-11-26: too small)
    s = min((fw - 10) / max(w, 1.0), (fh - 18) / max(h, 1.0))
    ox = x0 + (fw - w * s) / 2.0
    oy = y0 + (fh - 8 - h * s) / 2.0
    page.text(x0, y0 + fh - 3, _tr("Iso view (not to scale)"), size=3.5, anchor="start", cls="title")
    _lines(page, segs, bb, ox, oy, s, cls="detail")


# ── Sheet ─────────────────────────────────────────────────────────────────

def _title_block(page, order, w=150.0, h=16.0):
    """Like svg_builder.workshop_title_block, but the scale stands at each view
    (they have different ones)."""
    rows = [
        [(_tr("Workshop"), SB.WORKSHOP_NAME or "–", 2), (_tr("Order"), order, 2),
         (_tr("Drawn"), "", 1), (_tr("Sheet"), "1/1", 1)],
        [(_tr("Drawing content"), _tr("Overall drawing"), 3), (_tr("Scale"), _tr("per view"), 1.5),
         ("Datum", datetime.date.today().strftime("%d.%m.%Y"), 1.5)],
    ]
    page.title_block((SIDE_W - 5.0) - w, 5.0, w, h, rows)


def _sheet(doc, ks):
    page = SB.SvgPage(SIDE_W, SIDE_H, title=_tr("{0} – overall drawing").format(doc.Label))
    page.sheet_frame()
    # fields (x, y bottom left, width, height) on A3 landscape, title block bottom right
    # the views at the bottom only as high as they need, floor plan and iso
    # get the rest (user 2026-12-29: much white space in the middle)
    used = _views(page, doc, ks, (25.0, 24.0, 385.0, 120.0))
    top = 24.0 + used + 4.0
    _floor_plan(page, doc, ks, (25.0, top, 215.0, 290.0 - top))
    _iso(page, doc, ks, (245.0, top, 165.0, 290.0 - top))
    _title_block(page, doc.Label)
    return page


def _file_label(doc):
    return SB.file_name(os.path.splitext(os.path.basename(doc.FileName))[0]
                        if doc.FileName else doc.Label)


def start_page_path(doc, folder):
    """<folder>/<file>.html; a cabinet with the same name keeps its page,
    the start page then gets "_Übersicht" (F3)."""
    name = _file_label(doc)
    taken = {SB.file_name(o.Label) for o in doc.Objects if _drawable(o)}
    if name in taken:
        name = f"{name}_{SB.file_name(_tr('Overview'))}"
    return os.path.join(folder, name + ".html")


def _drawable(o):
    return type(getattr(o, "Proxy", None)).__name__ in ("CabinetFeature", "DrawerFeature")


def _list_html(doc, folder):
    """Below the sheet: every cabinet (and drawer) of the file with its size,
    a link where its page is in the folder (F5). Not printed."""
    from xml.sax.saxutils import escape as esc
    rows = []
    for o in sorted((o for o in doc.Objects if _drawable(o)), key=lambda o: o.Label.lower()):
        size = " × ".join(f"{float(getattr(o, a, 0) or 0):.0f}" for a in ("Width", "Height", "Depth")
                          if hasattr(o, a))
        page = SB.file_name(o.Label) + ".html"
        name = esc(o.Label)
        if os.path.exists(os.path.join(folder, page)):
            from urllib.parse import quote
            name = f'<a href="{quote(page)}">{name}</a>'
        else:
            name += f' <span class="none">({esc(_tr("no drawing yet"))})</span>'
        rows.append(f"<tr><td>{name}</td><td>{esc(size)}</td></tr>")
    # an L worktop has its own set (worktop_svg): width x thickness x depth from above
    try:
        import worktop_svg
        sets = worktop_svg.sets(doc)
    except Exception:       # noqa: BLE001
        sets = []
    for w in sets:
        page = SB.file_name(w.Label) + ".html"
        name = esc(w.Label)
        if os.path.exists(os.path.join(folder, page)):
            from urllib.parse import quote
            name = f'<a href="{quote(page)}">{name}</a>'
        else:
            name += f' <span class="none">({esc(_tr("no drawing yet"))})</span>'
        bw, bd, bt = worktop_svg.size(w)
        rows.append(f"<tr><td>{name}</td><td>{esc(f'{bw:.0f} × {bt:.0f} × {bd:.0f}')}</td></tr>")
    head = (f"<tr><th>{esc(_tr('Cabinet'))}</th>"
            f"<th>{esc(_tr('Width × height × depth (mm)'))}</th></tr>")
    return ('<style>.list{margin:24px auto 40px;width:calc(100vw - 48px);max-width:900px}'
            '.list table{border-collapse:collapse;width:100%}'
            '.list th,.list td{text-align:left;padding:6px 10px;border-bottom:1px solid var(--border)}'
            '.list a{color:inherit;font-weight:bold}.list .none{opacity:.6}'
            '@media print{.list{display:none}}</style>'
            f'<section class="list"><h2>{esc(_tr("Drawings of the cabinets"))}</h2>'
            f"<table>{head}{''.join(rows)}</table></section>")


def create(doc, folder=None, keep_svg=False, open_=False):
    """Start page (F5): the overall drawing as a sheet like on the cabinet
    pages, below it the cabinets with links. Writes <folder>/<file>.html
    (folder None: svg_builder.project_dir), with keep_svg also
    <folder>/SVG/<file>_overall.svg. Returns the HTML path or None (no
    cabinets)."""
    import cabinet_svg
    import shutil
    import tempfile
    ks = cabinets(doc)
    if not ks:
        FreeCAD.Console.PrintWarning(_tr("[OverallSVG] No cabinets in the file.") + "\n")
        return None
    folder = folder or SB.project_dir(doc)
    os.makedirs(folder, exist_ok=True)
    out_dir = os.path.join(folder, "SVG") if keep_svg else tempfile.mkdtemp(prefix="sd_svg_")
    os.makedirs(out_dir, exist_ok=True)
    svg = _sheet(doc, ks).save(os.path.join(out_dir, f"{_file_label(doc)}_overall.svg"))
    path = cabinet_svg.html_write(None, [(svg, "overall")], start_page_path(doc, folder),
                                  label=doc.Label, title=_tr("{0} – overall drawing").format(doc.Label),
                                  after=_list_html(doc, folder))
    if not keep_svg:
        shutil.rmtree(out_dir, ignore_errors=True)
    if open_:
        try:
            import open_with_system
            open_with_system.open_(path)
        except Exception as e:
            FreeCAD.Console.PrintWarning(_tr("[OverallSVG] Open browser: {0}").format(e) + "\n")
    return path
