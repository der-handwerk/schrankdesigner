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
        points += roof_slope.world_floor_plan(k)
    corners = room.corners(r) if room.present(r) else []
    points += corners
    if not points:
        return
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    margin = 400.0                                    # room for the wall dimensions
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
    for k in ks:
        q = roof_slope.world_floor_plan(k)
        page.polyline([p(*e) for e in q + [q[0]]], cls="hidden" if _hangs(k) else "detail")
        mx = sum(e[0] for e in q) / 4.0
        my = sum(e[1] for e in q) / 4.0
        tx, ty = p(mx, my)
        page.text(tx, ty + 1.0, k.Label, size=2.4, cls="label")
        page.text(tx, ty - 2.2, f"{float(k.Width):.0f} × {float(k.Depth):.0f}", size=2.0, cls="dim-text")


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
    """{angle: [cabinets]} per direction of the cabinet x axis."""
    groups = {}
    for k in ks:
        groups.setdefault(_direction(k), []).append(k)
    return dict(sorted(groups.items()))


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


def _view_data(doc, angle, ks):
    """Projection of a wall direction + position of the cabinets along the wall."""
    z = FreeCAD.Vector(0, 0, 1)
    shapes = []
    for k in ks:
        shapes += _shapes(doc, k)
    segs, bb = _projection(shapes, [(z, -angle)])
    # cabinet spans along the turned x axis (for the dimension chain)
    rot = FreeCAD.Rotation(z, -angle)
    spans = []
    for k in ks:
        pl = k.getGlobalPlacement()
        xs = [rot.multVec(pl.multVec(FreeCAD.Vector(x, 0, 0))).x for x in (0.0, float(k.Width))]
        spans.append((min(xs), max(xs), _hangs(k)))
    return segs, bb, spans


def _views(page, doc, ks, field):
    x0, y0, fw, fh = field
    groups = _view_groups(ks)
    if not groups:
        return
    data = [(w, _view_name(doc, w), *_view_data(doc, w, g)) for w, g in groups.items()]
    data = [d for d in data if d[2]]
    if not data:
        return
    gap = 12.0
    widths = [d[3][1] - d[3][0] for d in data]
    heights = [d[3][3] - d[3][2] for d in data]
    # one scale for all views, room for titles and dimensions
    s = _scale(sum(widths) + 1.0, max(heights), fw - gap * (len(data) - 1) - 16, fh - 26)
    total = sum(widths) * s + gap * (len(data) - 1)
    x = x0 + max(5.0, (fw - total) / 2.0)
    for (w, name, segs, bb, spans), bw, bh in zip(data, widths, heights):
        bottom = y0 + 12
        _title(page, x, bottom + bh * s + 6, name, s)
        _lines(page, segs, bb, x, bottom, s)
        u0 = bb[0]
        # dimension chain of the standing cabinets at the bottom, total width below
        chain = sorted(sp for sp in spans if not sp[2])
        for a, b, _h in chain:
            pa, pb = x + (a - u0) * s, x + (b - u0) * s
            page.line(pa, bottom - 3, pb, bottom - 3, cls="dim")
            page.tick(pa, bottom - 3)
            page.tick(pb, bottom - 3)
            page.text((pa + pb) / 2.0, bottom - 2.2, f"{b - a:.0f}", size=2.4, cls="dim-text")
        if chain:
            a, b = chain[0][0], chain[-1][1]
            pa, pb = x + (a - u0) * s, x + (b - u0) * s
            page.line(pa, bottom - 9, pb, bottom - 9, cls="dim")
            page.tick(pa, bottom - 9)
            page.tick(pb, bottom - 9)
            page.text((pa + pb) / 2.0, bottom - 8.2, f"{b - a:.0f}", size=2.6, cls="dim-text")
        # total height on the right
        xr = x + bw * s + 4
        page.line(xr, bottom, xr, bottom + bh * s, cls="dim")
        page.tick(xr, bottom)
        page.tick(xr, bottom + bh * s)
        page.text(xr + 2.5, bottom + bh * s / 2.0, f"{bh:.0f}", size=2.6, cls="dim-text", rotate=-90)
        x += bw * s + gap


# ── Iso ───────────────────────────────────────────────────────────────────

def _iso(page, doc, ks, field):
    x0, y0, fw, fh = field
    shapes = []
    for k in ks:
        shapes += _shapes(doc, k)
    # from front left top: first turn around z, then tilt around x, then front view
    segs, bb = _projection(shapes, [(FreeCAD.Vector(0, 0, 1), 45.0),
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


def create(doc, open_=False):
    """Writes <file>_Gesamt.svg into the drawings folder; path or None (no
    cabinets)."""
    ks = cabinets(doc)
    if not ks:
        FreeCAD.Console.PrintWarning(_tr("[OverallSVG] No cabinets in the file.") + "\n")
        return None
    page = SB.SvgPage(SIDE_W, SIDE_H, title=_tr("{0} – overall drawing").format(doc.Label))
    page.sheet_frame()
    # fields (x, y bottom left, width, height) on A3 landscape, title block bottom right
    _floor_plan(page, doc, ks, (25.0, 170.0, 190.0, 120.0))
    _iso(page, doc, ks, (222.0, 170.0, 190.0, 120.0))
    _views(page, doc, ks, (25.0, 24.0, 385.0, 142.0))
    _title_block(page, doc.Label)
    folder = SB.output_dir(doc)
    name = "".join(c if c.isalnum() or c in "-_" else "_" for c in (doc.Label or "File"))
    path = page.save(os.path.join(folder, f"{name}_overall.svg"))
    if open_:
        try:
            import open_with_system
            open_with_system.open_(path)
        except Exception as e:
            FreeCAD.Console.PrintWarning(_tr("[OverallSVG] Open browser: {0}").format(e) + "\n")
    return path
