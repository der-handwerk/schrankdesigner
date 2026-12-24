"""
roof_slope.py - cabinets under the ceiling of the room (D245-D261, room
step 1 D265/D268-D272, user 2026-11-16).

The room (walls, flat ceiling, one slope per wall) is held by room.py.
Per cabinet the switch FollowsRoofSlope: a following cabinet gets its
height from the ceiling above it, and its boards are cut at the
ceiling plane (room.ceiling_for, step 1: one plane per cabinet):
  back      the slope falls towards the wall behind the cabinet: sides and
            back panel sloped at the top, the top sloped with sloped edges
            at the front and back, parts below at its underside;
  sideways  the slope falls to the left or right: top sloped
            (sides of different height, doors trapezoid) or straight with
            a front filler above it (D246/D251/D261);
  flat      the flat ceiling is lower above the cabinet: only the height.
Outline and slope cuts are entered by contour.apply.

The calculation part is room.py (pure), the FreeCAD side is here.
"""

import math
import choices
import part_names

import room
import i18n

_tr = i18n.translator("roof_slope")

# Top per cabinet for left/right (D246/D251): sloped, or straight with
# a front filler cut at a slope above it
LID_KINDS = list(choices.ROOF_SLOPE_LID)

# Minimum height of the strip above a straight top at its low
# end (D261)
STRIP_MIN = 30.0


# ── Room ──────────────────────────────────────────────────────────────────

def read(doc):
    return room.read(doc)


def _room_from(obj, r=None):
    if r is not None:
        return r
    doc = getattr(obj, "Document", None)
    return room.read(doc) if doc is not None else room.new()


def _is_cabinet(o):
    return type(getattr(o, "Proxy", None)).__name__ == "CabinetFeature"


def _placement(obj):
    try:
        return obj.getGlobalPlacement()
    except Exception:
        return obj.Placement


def location(obj):
    """(basis, ex, ey): placement base and world direction (x, y) of the
    local x and y axis."""
    import FreeCAD
    pl = _placement(obj)
    ex = pl.Rotation.multVec(FreeCAD.Vector(1, 0, 0))
    ey = pl.Rotation.multVec(FreeCAD.Vector(0, 1, 0))
    return (float(pl.Base.x), float(pl.Base.y), float(pl.Base.z)), (ex.x, ex.y), (ey.x, ey.y)


def world_rect(obj):
    """(xmin, xmax, ymin, ymax) of the floor plan in world."""
    import FreeCAD
    pl = _placement(obj)
    B, T = float(obj.Width), float(obj.Depth)
    pts = [pl.multVec(FreeCAD.Vector(x, y, 0)) for x in (0.0, B) for y in (0.0, T)]
    return (min(p.x for p in pts), max(p.x for p in pts), min(p.y for p in pts), max(p.y for p in pts))


def world_floor_plan(obj):
    """The four floor plan corners in world [(x, y)] (for the drawing)."""
    import FreeCAD
    pl = _placement(obj)
    B, T = float(obj.Width), float(obj.Depth)
    return [(p.x, p.y) for p in (pl.multVec(FreeCAD.Vector(x, y, 0))
                                 for x, y in ((0, 0), (B, 0), (B, T), (0, T)))]


def ceiling(obj, r=None):
    """room.ceiling_for for this cabinet, None without a room."""
    r = _room_from(obj, r)
    if not room.present(r):
        return None
    basis, ex, ey = location(obj)
    return room.ceiling_for(r, basis, ex, ey, float(obj.Width), float(obj.Depth))


def follows(obj, r=None):
    """The cabinet follows the ceiling: switch on, the room has a slope
    and the ceiling above it works (not falling towards the front)."""
    if not bool(getattr(obj, "FollowsRoofSlope", False)):
        return False
    r = _room_from(obj, r)
    if not room.has_slope(r):
        return False
    d = ceiling(obj, r)
    return d is not None and d["kind"] in ("back", "sideways", "flat")


def wrong_around(obj, r=None):
    """Switch on, but the slope falls towards the front."""
    if not bool(getattr(obj, "FollowsRoofSlope", False)):
        return False
    d = ceiling(obj, _room_from(obj, r))
    return d is not None and d["kind"] == "front"


def _kind(obj, r=None):
    d = ceiling(obj, r) if follows(obj, r) else None
    return d["kind"] if d else None


def free(obj, r=None, with_strip=True):
    """The cabinet does NOT follow the ceiling, but stands in the room and
    reaches into a slope (user 2026-11-17): it keeps its height, only the
    piece in the slope is cut off. -> "back" / "sideways"
    or None. with_strip=False: computed without the strip on top
    (fillers.typ asks this way whether a strip on top of the sloped piece
    is possible)."""
    if bool(getattr(obj, "FollowsRoofSlope", False)):
        return None
    r = _room_from(obj, r)
    if not room.has_slope(r):
        return None
    try:
        d = ceiling(obj, r)
    except Exception:
        return None
    if d is None or d["kind"] not in ("back", "sideways"):
        return None
    import FreeCAD
    pl = _placement(obj)
    m = pl.multVec(FreeCAD.Vector(float(obj.Width) / 2.0, float(obj.Depth) / 2.0, 0))
    if not room.inner(r, m.x, m.y):
        return None
    # Top edge including the strip on top, as the cabinet is built
    import worktop
    top = float(obj.Height) + bottom_z(obj) + worktop.thickness(obj) + (strip_top(obj) if with_strip else 0.0)
    if min(ceiling_corners(obj, r).values()) >= top - 0.05:
        return None
    return d["kind"]


def lid_sloped_at(obj, x, r=None):
    """Is the top sloped at position x (cabinet-local) (D425)?
    If the cabinet follows a slope left/right with a sloped top: yes.
    If it only reaches into one (free, corner cut off): where the ceiling
    lies below its top edge. Towards the back the joint falls along the
    depth, the angle across stays 90 degrees: no."""
    r = _room_from(obj, r)
    if sideways(obj, r):
        return not lid_straight(obj, r)
    if free(obj, r) != "sideways":
        return False
    c0, gx, gy = ceiling_local(obj, r)
    top = float(obj.Height) + bottom_z(obj)
    # counts up to the top edge: that is where the sloped piece ends
    return min(c0 + gx * float(x) + gy * y for y in (0.0, float(obj.Depth))) < top + 0.5


def cut(obj, r=None):
    """Cut under a slope: follows it or reaches into it."""
    return sloped(obj, r) or free(obj, r) is not None


def sideways(obj, r=None):
    return _kind(obj, r) == "sideways"


def sloped(obj, r=None):
    """Under a slope (not only under the flat ceiling)."""
    return _kind(obj, r) in ("back", "sideways")


def lid_straight(obj, r=None):
    """Straight top + front filler (left/right only)."""
    return sideways(obj, r) and str(getattr(obj, "RoofSlopeLid", LID_KINDS[0])) == "straight_filler"


def ceiling_local(obj, r=None):
    """Ceiling plane in cabinet coordinates (clearance subtracted): (c0, gx, gy)
    with ceiling(x, y) = c0 + gx*x + gy*y, z from the cabinet origin."""
    d = ceiling(obj, r)
    if d is None:
        return 0.0, 0.0, 0.0
    return d["c0"], d["gx"], d["gy"]


def ceiling_corners(obj, r=None):
    """Ceiling height (local) at the four floor plan corners: {(x, y): z}."""
    c0, gx, gy = ceiling_local(obj, r)
    B, T = float(obj.Width), float(obj.Depth)
    return {(x, y): c0 + gx * x + gy * y for x in (0.0, B) for y in (0.0, T)}


def bottom_z(obj):
    """Bottom edge of the cabinet above the floor (plinth/feet; the height
    only counts from here, like geometry_builder)."""
    typ = str(getattr(obj, "PlinthKind", "none") or "none")
    if typ == "plinth_front":
        return float(getattr(obj, "PlinthHeight", 0) or 0)
    if typ == "feet":
        return float(getattr(obj, "FootHeight", 0) or 0)
    return 0.0


def strip_top(obj):
    """This much a filler/front filler sticks out above the cabinet at the top
    (user 2026-11-15: possible under the slope, closes the gap to the
    ceiling at the front)."""
    import fillers
    t = fillers.typ(obj, "top")
    if t == "filler":
        return float(getattr(obj, "FillerWidth", 30) or 0)
    if t == "front_filler":
        return float(getattr(obj, "FillerWidth", 38) or 0) - float(getattr(obj, "FillerOverlap", 8) or 0)
    return 0.0


def expected_height(obj, r=None):
    """Height a following cabinet must have. None = does not follow.
    back: front up to the ceiling; sideways with sloped top: at the high
    side front up to the ceiling; straight top: at the low side
    STRIP_MIN below the ceiling (D261); flat: up to the flat ceiling."""
    r = _room_from(obj, r)
    if not follows(obj, r):
        return None
    d = ceiling(obj, r)
    corners = ceiling_corners(obj, r)
    # half under the slope (D269): at most up to the flat ceiling
    flat = d.get("kink")
    if d["kind"] == "sideways":
        if lid_straight(obj, r):
            z = min(corners.values())
            if flat is not None:
                z = min(z, flat)
            return round(z - bottom_z(obj) - STRIP_MIN, 1)
        z = max(z for (x, y), z in corners.items() if y == 0.0)
    else:
        z = d["c0"]
    if flat is not None:
        z = min(z, flat)
    return round(z - bottom_z(obj) - strip_top(obj), 1)


def crosses(obj, r=None):
    """Two slopes meet above the cabinet (D267): the walls."""
    if not follows(obj, r):
        return []
    return (ceiling(obj, _room_from(obj, r)) or {}).get("crosses") or []


# ── Cut boards (FreeCAD) ──────────────────────────────────────────────────

def _half_space_away(shape, point, normal):
    """Cut off everything on the side of the normal."""
    import FreeCAD
    import Part
    n = FreeCAD.Vector(*normal)
    n.normalize()
    large = Part.makeBox(100000, 100000, 100000)
    large.translate(FreeCAD.Vector(-50000, -50000, 0))
    large.Placement = FreeCAD.Placement(FreeCAD.Vector(*point),
                                        FreeCAD.Rotation(FreeCAD.Vector(0, 0, 1), n)).multiply(large.Placement)
    return shape.cut(large)


def _lid_sideways(sh, c0, gx, thickness, y_max=None):
    """Like _lid_sloped, but the slope runs along x (left/
    right): top face z = c0 + gx*x, ends left and right vertical."""
    import FreeCAD
    import Part
    bb = sh.BoundBox
    x0, x1, y0, y1 = bb.XMin, bb.XMax, bb.YMin, bb.YMax
    if y_max is not None and y0 < y_max < y1:
        y1 = y_max
    k = abs(gx)
    s = 1.0 if gx >= 0 else -1.0
    a = math.atan(k)
    t_v = thickness / math.cos(a)
    zt = lambda x: c0 + gx * x
    pts = [FreeCAD.Vector(x0, y0, zt(x0)), FreeCAD.Vector(x1, y0, zt(x1)),
           FreeCAD.Vector(x1, y0, zt(x1) - t_v), FreeCAD.Vector(x0, y0, zt(x0) - t_v)]
    face = Part.Face(Part.makePolygon(pts + [pts[0]]))
    new = face.extrude(FreeCAD.Vector(0, y1 - y0, 0))
    u = (math.cos(a), 0.0, s * math.sin(a))
    n = (-s * math.sin(a), 0.0, math.cos(a))
    frame = {"o": [x0, y0, pts[3].z], "x": list(u), "y": [0.0, 1.0, 0.0], "z": list(n),
              "size": [round((x1 - x0) / math.cos(a), 3), round(y1 - y0, 3), round(thickness, 3)]}
    return new, frame


def _strip_under_ceiling(sh, c0, gx, gy, bottom=None):
    """Strip on top for left/right (user 2026-11-15): lengthened over the
    whole width up to the ceiling and cut there; bottom (c0, gx,
    gy) = lower plane (sloped cabinet), None = stays straight."""
    import FreeCAD
    import Part
    bb = sh.BoundBox
    corners = [(x, y) for x in (bb.XMin, bb.XMax) for y in (bb.YMin, bb.YMax)]
    top_max = max(c0 + gx * x + gy * y for x, y in corners)
    z_bottom = bb.ZMin
    if bottom is not None:
        z_bottom = min(bottom[0] + bottom[1] * x + bottom[2] * y for x, y in corners) - 1.0
    new = Part.makeBox(bb.XLength, bb.YLength, max(top_max + 1.0 - z_bottom, 1.0),
                       FreeCAD.Vector(bb.XMin, bb.YMin, z_bottom))
    new = _half_space_away(new, (0.0, 0.0, c0), (-gx, -gy, 1.0))
    if bottom is not None:
        new = _half_space_away(new, (0.0, 0.0, bottom[0]), (bottom[1], bottom[2], -1.0))
    return new


def _lid_sloped(sh, k, z_front, thickness, y_max=None):
    """The top as a sloped panel: top face = ceiling plane
    z = z_front - k*y, thickness perpendicular to the panel, front and back
    cut vertically (i.e. at a slant to the panel). -> (shape, bounds)."""
    import FreeCAD
    import Part
    bb = sh.BoundBox
    x0, x1, y0, y1 = bb.XMin, bb.XMax, bb.YMin, bb.YMax
    if y_max is not None and y0 < y_max < y1:
        # ends in front of the back panel, which goes up to the ceiling behind it
        y1 = y_max
    a = math.atan(k)
    t_v = thickness / math.cos(a)
    zt = lambda y: z_front - k * y
    pts = [FreeCAD.Vector(x0, y0, zt(y0)), FreeCAD.Vector(x0, y1, zt(y1)),
           FreeCAD.Vector(x0, y1, zt(y1) - t_v), FreeCAD.Vector(x0, y0, zt(y0) - t_v)]
    face = Part.Face(Part.makePolygon(pts + [pts[0]]))
    new = face.extrude(FreeCAD.Vector(x1 - x0, 0, 0))
    v = (0.0, math.cos(a), -math.sin(a))
    n = (0.0, math.sin(a), math.cos(a))
    frame = {"o": [x0, pts[3].y, pts[3].z], "x": [1.0, 0.0, 0.0], "y": list(v), "z": list(n),
              "size": [round(x1 - x0, 3), round((y1 - y0) / math.cos(a), 3), round(thickness, 3)]}
    return new, frame


LID_SLOPED = "top_slope"


def _strip_dims(obj):
    """(H, d_bottom) of the strip on top: whole height and how far it reaches
    below the top edge of the cabinet (a front filler overlaps the door).
    None without a strip on top."""
    import fillers
    t = fillers.typ(obj, "top")
    if t not in ("filler", "front_filler"):
        return None
    H = float(getattr(obj, "FillerWidth", 30 if t == "filler" else 38) or 0)
    if H <= 0:
        return None
    return H, H - strip_top(obj)


def top_edge_sloped(obj, c0, gx, gy, with_mitre):
    """Top edge of the cabinet under the slope (plane c0k). With a mitre on the
    strip on top (sideways, corner cut, user 2026-11-17): the
    sloped strip piece is as wide as the straight one (measured
    perpendicular to the edge), so vertically H / cos; otherwise lower by
    the strip."""
    m = _strip_dims(obj) if with_mitre else None
    if m is None:
        return c0 - strip_top(obj)
    H, d_bottom = m
    return c0 - H / math.cos(math.atan(math.hypot(gx, gy))) + d_bottom


def _strip_mitre(sh, p, c0, gx, gy):
    """Strip on top over a kink (sideways): straight piece up to the
    mitre, behind it a sloped piece under the ceiling, the same width.
    -> [(shape, part)]"""
    import FreeCAD
    import Part
    bb = sh.BoundBox
    H = bb.ZMax - bb.ZMin
    hv = H / math.cos(math.atan(math.hypot(gx, gy)))
    point, n_sloped = _mitre(c0, gx, gy, bb.ZMax, H)
    out = []
    straight_ = _half_space_away(sh, point, n_sloped)
    if not straight_.isNull() and straight_.Volume >= 1.0:
        out.append((straight_, p))
    corners = [(x, y) for x in (bb.XMin, bb.XMax) for y in (bb.YMin, bb.YMax)]
    z0 = min(c0 - hv + gx * x + gy * y for x, y in corners) - 1.0
    z1 = max(c0 + gx * x + gy * y for x, y in corners) + 1.0
    st = Part.makeBox(bb.XLength, bb.YLength, z1 - z0, FreeCAD.Vector(bb.XMin, bb.YMin, z0))
    st = _half_space_away(st, (0.0, 0.0, c0), (-gx, -gy, 1.0))
    st = _half_space_away(st, (0.0, 0.0, c0 - hv), (gx, gy, -1.0))
    st = _half_space_away(st, point, tuple(-c for c in n_sloped))
    if not st.isNull() and st.Volume >= 1.0:
        out.append((st, dict(p, part_id=str(p.get("part_id") or "") + part_names.SLOPE,
                             label=str(p.get("label") or "") + _tr(" sloped"))))
    return out


def _strip_on_kink(sh, c0, c0k, gx, gy, h):
    """Strip on top (filler/front filler) on a cabinet that is straight on
    top and sloped at one corner: bottom face = the lower of its bottom
    edge and the sloped top edge (lower by as much as the strip reaches
    below h), top face = the lower of its top edge and the ceiling.
    -> shape or None."""
    import FreeCAD
    import Part
    bb = sh.BoundBox
    d_bottom = h - bb.ZMin
    # at the bottom only sloped along the strip (gx), straight across its
    # thickness (user 2026-11-20: with a slope at the back the bottom edge
    # of the front filler was sloped, should be 90 degrees); height at the
    # cabinet front edge (y = 0) like the door
    corners = [(x, y) for x in (bb.XMin, bb.XMax) for y in (bb.YMin, bb.YMax)]
    z_lo = min(c0k - d_bottom + gx * x for x, y in corners) - 1.0
    if z_lo >= bb.ZMax:
        return None
    new = Part.makeBox(bb.XLength, bb.YLength, bb.ZMax - z_lo, FreeCAD.Vector(bb.XMin, bb.YMin, z_lo))
    normal = (-gx, -gy, 1.0)
    new = _half_space_away(new, (0.0, 0.0, c0), normal)
    if bb.ZMin > z_lo + 0.01:
        inner = Part.makeBox(bb.XLength + 2.0, bb.YLength + 2.0, bb.ZMin - z_lo + 1.0,
                             FreeCAD.Vector(bb.XMin - 1.0, bb.YMin - 1.0, z_lo - 1.0))
        inner = _half_space_away(inner, (0.0, 0.0, c0k - d_bottom), (-gx, 0.0, 1.0))
        if not inner.isNull() and inner.Volume > 0:
            new = new.cut(inner)
    if new.isNull() or new.Volume < 1.0:
        return None
    return new


def _kink_line(c0k, gx, gy, h, thickness):
    """(axis, a_outer, a_inner) of the mitre at the kink: axis 0 = the
    slope falls along x (the kink runs in the depth), 1 = along y.
    a_outer = position of the kink line at the top, a_inner = intersection
    of the bottom faces."""
    ach = 0 if abs(gx) >= abs(gy) else 1
    g = gx if ach == 0 else gy
    t_v = thickness / math.cos(math.atan(abs(g)))
    return ach, (h - c0k) / g, (h - thickness - c0k + t_v) / g


def _mitre(c0k, gx, gy, h, thickness):
    """Mitre between the straight top (top edge h) and the sloped top
    (top edge plane c0k + gx*x + gy*y), both the same thickness (D273 a).
    -> (point, normal): the normal points to the sloped part. The plane
    goes through the kink line at the top and the intersection of the
    bottom faces."""
    ach, a_k, a_i = _kink_line(c0k, gx, gy, h, thickness)
    g = gx if ach == 0 else gy
    # Normal in (axis, z) perpendicular to the line from outside (a_k, h) to
    # inside (a_i, h - thickness)
    n_a, n_z = thickness, a_i - a_k
    # it does not point to the straight side (the plane lies above h there)
    a_f = a_k + (50.0 if g > 0 else -50.0)
    if n_a * (a_f - a_k) + n_z * (-thickness / 2.0) > 0:
        n_a, n_z = -n_a, -n_z
    point = [0.0, 0.0, h]
    point[ach] = a_k
    normal = [0.0, 0.0, n_z]
    normal[ach] = n_a
    return tuple(point), tuple(normal)


def _corners(shape):
    """Corner points of the cut board (local) for the drawings: this is how
    cabinet_svg sees the real solid (e.g. vertical cuts on the
    sloped top), not only the bounds."""
    return [[round(v.X, 2), round(v.Y, 2), round(v.Z, 2)] for v in shape.Vertexes]


def _is_lid(p):
    return p.get("type") == "cabinet" and p.get("part_id") == "top"


def fronts_apply(obj, parts, warn=None):
    """Fronts under a slope left/right with a sloped top (step 3c, user
    2026-11-15): doors cut at the top parallel to the sloped top edge
    (trapezoid, gap at the top as before). Drawer fronts the same way
    (D433, user 2026-11-26); if the box behind reaches into the slope, a
    warning comes. Towards the back the front stays straight (user)."""
    if not parts:
        return parts
    d = _room_from(obj)
    # Slope front/back, the cabinet does not follow and gets cut
    # (user 2026-11-20: the door stuck through the ceiling): shorten the
    # fronts straight across, to the new top edge at the front (y = 0)
    across = free(obj, d) in ("back", "front")
    if not (sideways(obj, d) and not lid_straight(obj, d)) and free(obj, d) != "sideways" and not across:
        return parts
    import contour
    c0, gx, gy = ceiling_local(obj, d)
    kink_f = (ceiling(obj, d) or {}).get("kink") if not free(obj, d) else None
    with_g = (free(obj, d) == "sideways" or kink_f is not None) and not lid_straight(obj, d)
    c0k = top_edge_sloped(obj, c0, gx, gy, with_g)
    h = float(obj.Height) + bottom_z(obj)
    too_high = _drawer_boxes_in_slope(obj, parts, c0k, gx, gy, h)
    if across:
        # horizontal at the height of the top edge at the front
        gx, gy = 0.0, 0.0
    fronts = ("door", "door_lipping")
    top = {}
    for sh, p in parts:
        if sh is not None and p.get("type") in fronts:
            fid = p.get("front_id")
            top[fid] = max(top.get(fid, -1e9), sh.BoundBox.ZMax)
    normal = (-gx, -gy, 1.0)
    # one cutting plane for all fronts, with the gap of the topmost
    # front to the top edge (user 2026-11-21: otherwise the lower doors
    # were cut the same way with their own gap)
    top_max = max(top.values()) if top else h

    def over(sh, z0):
        return any(v.Point.z > z0 + gx * v.Point.x + gy * v.Point.y + 0.05 for v in sh.Vertexes)

    # which doors are cut; their top band (user 2026-11-17: it was
    # missing on the sloped edge) goes onto the sloped edge anew
    cut_ = {}
    for sh, p in parts:
        if sh is None or p.get("type") not in fronts:
            continue
        fid = p.get("front_id")
        z0 = c0k - (h - top_max)
        if not over(sh, z0):
            continue
        cut_[fid] = z0
    band_top = {}
    for sh, p in parts:
        fid = p.get("front_id")
        if sh is not None and fid in cut_ and p.get("type") == "door_lipping" \
                and p.get("edge") == "top":
            band_top[fid] = (sh, p)
    a_ = math.atan(abs(gx))
    new_strip = {}
    substitute = {}
    for fid, (sh_b, p_b) in band_top.items():
        t = float(p_b.get("d") or 0.0)
        t_v = t / math.cos(a_)
        z0 = cut_[fid]
        boxes = [s_.BoundBox for s_, q in parts if s_ is not None and q.get("front_id") == fid
                 and q.get("type") in fronts]
        x0 = min(bb.XMin for bb in boxes)
        x1 = max(bb.XMax for bb in boxes)
        bb_b = sh_b.BoundBox
        T = bb_b.ZMax                     # top edge of the door (straight)
        bottom = min(z0 + gx * x for x in (x0, x1)) - t_v - 1.0
        import FreeCAD
        import Part
        # the band follows the new top edge: straight where the door stays,
        # sloped where it is cut (user 2026-11-17: only one corner
        # removed -> the band stood sloped in the air over the whole width)
        st = Part.makeBox(x1 - x0, bb_b.YLength, T - bottom, FreeCAD.Vector(x0, bb_b.YMin, bottom))
        st = _half_space_away(st, (0.0, 0.0, z0), normal)
        inner = Part.makeBox(x1 - x0 + 2.0, bb_b.YLength + 2.0, max(T - t - bottom + 1.0, 0.1),
                             FreeCAD.Vector(x0 - 1.0, bb_b.YMin - 1.0, bottom - 1.0))
        inner = _half_space_away(inner, (0.0, 0.0, z0 - t_v), normal)
        if not inner.isNull() and inner.Volume > 0:
            st = st.cut(inner)
        if st.isNull() or st.Volume < 1.0:
            continue
        # length at the edge: straight piece + sloped piece
        if abs(gx) > 1e-9:
            xk = min(max((T - z0) / gx, x0), x1)
            sloped_l = (xk - x0) if gx > 0 else (x1 - xk)
        else:
            sloped_l = 0.0
        length = (x1 - x0 - sloped_l) + sloped_l / math.cos(a_)
        q = dict(p_b, corners=_corners(st), l=round(length, 1))
        substitute[fid] = (st, q, t_v)
    for sh, p in parts:
        if sh is not None and p.get("type") == "door_lipping" and p.get("edge") \
                and p.get("front_id") in cut_ and p.get("edge") != "top":
            fid = p.get("front_id")
            z0 = cut_[fid] - (substitute[fid][2] if fid in substitute else 0.0)
            new_strip.setdefault(fid, []).append((p["edge"], _half_space_away(sh, (0.0, 0.0, z0), normal)))
    for fid, (st, q, _t) in substitute.items():
        new_strip.setdefault(fid, []).append(("top", st))

    out = []
    for sh, p in parts:
        fid = p.get("front_id")
        if sh is None or p.get("type") not in fronts or fid not in cut_:
            out.append((sh, p))
            continue
        if p.get("type") == "door_lipping" and p.get("edge") == "top":
            if fid in substitute:
                out.append(substitute[fid][:2])
            continue
        # core and side bands end below the top band
        z0 = cut_[fid] - (substitute[fid][2] if fid in substitute else 0.0)
        if not over(sh, z0):
            out.append((sh, p))
            continue
        new = _half_space_away(sh, (0.0, 0.0, z0), normal)
        if new.isNull() or new.Volume < 1.0:
            continue
        p = dict(p, corners=_corners(new))
        bb = new.BoundBox
        r = p.get("bounds") or {}
        if r:
            p["bounds"] = dict(r, o=[bb.XMin, bb.YMin, bb.ZMin],
                               size=[round(bb.XLength, 3), round(bb.YLength, 3), round(bb.ZLength, 3)])
        if p.get("type") == "door" and "l" in p and r:
            contour.apply(p, new, new_strip.get(fid))
        out.append((new, p))
    if too_high and warn:
        warn(_tr("[{0}] The drawer reaches into the roof slope: {1}. Please make the box lower or set it deeper.").format(obj.Label, ", ".join(too_high))
               )
    return out


def _drawer_boxes_in_slope(obj, parts, c0k, gx, gy, h):
    """Drawers that reach above the underside of the top (D433): under the
    slope the sloped plane minus the top thickness, otherwise the
    straight underside of the top. Names of the boxes, each once."""
    thickness = float(getattr(obj, "TopThickness", 19.0) or 19.0)
    t_v = thickness * math.sqrt(1.0 + gx * gx + gy * gy)
    names = []
    for sh, p in parts:
        if sh is None or p.get("type") != "drawer":
            continue
        for v in sh.Vertexes:
            x, y, z = v.Point.x, v.Point.y, v.Point.z
            if z > min(h - thickness, c0k + gx * x + gy * y - t_v) + 0.5:
                name = _box_name(p)
                if name not in names:
                    names.append(name)
                break
    return names


def _box_name(p):
    """Name of a drawer for the warning: the front id, otherwise the part
    name without the board suffix."""
    return str(p.get("front_id") or p.get("label") or _tr("Drawer"))


def band_deeper(obj, door=None):
    """How much lower the topmost hinge sits (user 2026-11-15): 64 mm
    under every slope (D258), plus at the low edge of a door cut at a
    slope (left/right) the height difference."""
    d = _room_from(obj)
    if not cut(obj, d):
        return 0.0
    extra = 0.0
    sideways_sloped = (sideways(obj, d) and not lid_straight(obj, d)) or free(obj, d) == "sideways"
    if door and sideways_sloped:
        gx = ceiling_local(obj, d)[1]
        low_left = gx > 0
        if (str(door.get("din", "DIN L")) == "DIN L") == low_left:
            extra = abs(gx) * float(door.get("w", 0) or 0)
    return 64.0 + extra


def _band_strips(parts):
    """Band strips per board (before the cut): where on the outline the band sits."""
    strip = {}
    for sh, p in parts:
        if sh is not None and p.get("type") == "lipping" and p.get("edge"):
            strip.setdefault(p.get("part_id"), []).append((p["edge"], sh))
    return strip


def _entered(new, p, strip):
    """The part entry p for the cut shape new (corners, bounds, outline)."""
    import contour
    p = dict(p, corners=_corners(new))
    bb = new.BoundBox
    r = p.get("bounds") or {}
    if r.get("x", [1, 0, 0]) == [1.0, 0.0, 0.0] and r.get("z", [0, 0, 1]) == [0.0, 0.0, 1.0]:
        p["bounds"] = dict(r, o=[bb.XMin, bb.YMin, bb.ZMin],
                           size=[round(bb.XLength, 3), round(bb.YLength, 3), round(bb.ZLength, 3)])
    if p.get("type") not in ("lipping", "door_lipping") and "l" in p:
        contour.apply(p, new, strip.get(p.get("part_id")))
    return p


def _worktop_others_apply(obj, parts, r):
    """The worktop of obj also lies on other cabinets: cut it (with its end
    panels) at the slope above each of them (user 2026-12-15: only the slope
    above the first cabinet counted). The ceiling is the lowest of all slopes,
    so each of their planes holds for the whole worktop."""
    import FreeCAD
    import worktop
    if not any(str(p.get("part_id") or "").startswith(_WORKTOP_PARTS) for _sh, p in parts):
        return parts
    planes = []
    for m in worktop.members(obj):
        if free(m, r) is None:
            continue
        c0, gx, gy = ceiling_local(m, r)
        to_obj = _placement(obj).inverse().multiply(_placement(m))
        pt = to_obj.multVec(FreeCAD.Vector(0, 0, c0))
        n = to_obj.Rotation.multVec(FreeCAD.Vector(-gx, -gy, 1.0))
        planes.append(((pt.x, pt.y, pt.z), (n.x, n.y, n.z)))
    if not planes:
        return parts
    strip = _band_strips(parts)
    out = []
    for sh, p in parts:
        if sh is None or not str(p.get("part_id") or "").startswith(_WORKTOP_PARTS):
            out.append((sh, p))
            continue
        new = sh
        for point, normal in planes:
            new = _half_space_away(new, point, normal)
            if new.isNull() or new.Volume < 1.0:
                break
        if new.isNull() or new.Volume < 1.0:
            continue                       # a piece completely above the ceiling
        out.append((sh, p) if abs(new.Volume - sh.Volume) < 0.5 else (new, _entered(new, p, strip)))
    return out


def _worktop_above(obj):
    """The worktop of another cabinet over obj, as boxes in the system of obj
    (the strips of obj end below it); [] if obj builds its own or has none."""
    import FreeCAD
    import Part
    import worktop
    t = worktop.carrier(obj)
    if t is None or worktop.active(obj) or not worktop.active(t):
        return []
    to_obj = _placement(obj).inverse().multiply(_placement(t))
    out = []
    for x, y, z, w, d, th, _l, _r in worktop.pieces_pl(t, bottom_z(t) + float(t.Height), 0)[0]:
        box = Part.makeBox(w, d, th, FreeCAD.Vector(x, y, z))
        box.Placement = to_obj.multiply(box.Placement)
        out.append(box)
    return out


# the worktop and its end panels
_WORKTOP_PARTS = ("worktop", "end_panel_")


def apply(obj, parts, warn=None):
    """parts = [(shape, part)] of the cabinet boards (like
    CabinetFeature._cut_outs_apply). If the cabinet follows the slope,
    they are cut at the ceiling plane; boards completely above it are
    dropped (with a warning). left/right with a straight top: only the
    strips."""
    if not parts:
        return parts
    d = _room_from(obj)
    parts = _worktop_others_apply(obj, parts, d)
    kind = _kind(obj, d)
    free_kind = None if kind else free(obj, d)
    if free_kind:
        kind = free_kind
    if kind not in ("back", "sideways"):
        # flat: only the height (execute), nothing to cut
        return parts
    import contour
    import FreeCAD
    import Part
    scribe_top = float(getattr(obj, "CoverPanelScribeTop", 0) or 0)
    # Top edge of the cabinet (height counts from the plinth/feet), above it
    # the strip on top up to the ceiling
    h = float(obj.Height) + bottom_z(obj)
    extra = strip_top(obj)
    straight = lid_straight(obj, d)
    kink_z = None if free_kind else (ceiling(obj, d) or {}).get("kink")
    # sideways with a cut corner: the strip on top gets a mitre
    since_kink = kind == "sideways" and (kink_z is not None or bool(free_kind)) and not straight
    strip_g = _strip_dims(obj) if since_kink else None
    if kind == "sideways" or kink_z is not None or free_kind:
        # half under the slope (D273): the real plane, straight on top
        c0, gx, gy = ceiling_local(obj, d)      # ceiling
        c0k = top_edge_sloped(obj, c0, gx, gy, strip_g is not None)  # cabinet top edge
    else:
        k = -ceiling_local(obj, d)[2]
        c0k, gx, gy = h, 0.0, -k
        c0 = c0k + extra
    a = math.atan(math.hypot(gx, gy))
    ob_d = float(getattr(obj, "TopThickness", 19.0) or 19.0)
    has_lid = any(_is_lid(p) for _sh, p in parts)
    under = ob_d / math.cos(a) if has_lid else 0.0
    normal = (-gx, -gy, 1.0)
    # Back panel that reaches into the top (grooved/rebated, user
    # 2026-11-15: "aufliegend nur oben"): it stays in the sides, goes up
    # behind the top to the ceiling, the top ends in front of it
    rw_y = [sh.BoundBox.YMin for sh, p in parts
            if sh is not None and p.get("type") == "back_panel" and has_lid
            and sh.BoundBox.ZMax > h - under + 0.5]
    rw_front = min(rw_y) if rw_y else None
    strip = _band_strips(parts)
    overlap = float(getattr(obj, "FillerOverlap", 8) or 0)
    mitre = None
    if (kink_z is not None or free_kind) and has_lid and not straight:
        mitre = _mitre(c0k, gx, gy, h, ob_d)

    def enter(_sh, new, p):
        return _entered(new, p, strip)

    out, away = [], []
    boards = []        # worktop after the cut (strips end below it)
    # ... or the one of another cabinet, cut the same way
    for box in _worktop_above(obj):
        box = _half_space_away(box, (0.0, 0.0, c0), normal)
        if not box.isNull() and box.Volume >= 1.0:
            boards.append(box)
    with_board = bool(boards) or any(p.get("part_id") == "worktop" for _sh, p in parts)
    for sh, p in parts:
        if sh is None:
            out.append((sh, p))
            continue
        if p.get("part_id") == "worktop":
            # Worktop (step 2, user 2026-11-20): lies straight on the cabinet,
            # cut with a mitre towards the ceiling at the slope
            new = _half_space_away(sh, (0.0, 0.0, c0), normal)
            if new.isNull() or new.Volume < 1.0:
                if p.get("type") != "lipping":
                    away.append(p.get("label") or _tr("Worktop"))
                continue
            boards.append(new)     # with band: the strips end below both
            out.append((sh, p) if abs(new.Volume - sh.Volume) < 0.5 else (new, enter(sh, new, p)))
            continue
        pid_ = str(p.get("part_id") or "")
        if p.get("type") == "lipping" and pid_.endswith("filler_top"):
            # edge band of a filler on top (row_edges, M7): it follows the
            # strip's mitre and kink, noted as an edge of the strip, no strip
            # of its own (like the front band of a sloped top)
            continue
        # a side filler's band strip goes up to the ceiling like its filler
        is_strip = p.get("type") == "filler" or (
            p.get("type") == "lipping" and pid_.startswith(("filler_", "front_filler_")))
        strip_top_ = is_strip and pid_.endswith("filler_top")
        if strip_top_ and strip_g is not None:
            # straight + sloped piece with a mitre (user 2026-11-17)
            pieces = _strip_mitre(sh, p, c0, gx, gy)
            if with_board:
                # with a worktop only the sloped piece, the worktop replaces the
                # straight one (user 2026-11-21)
                pieces = [(new, q) for new, q in pieces if str(q.get("part_id") or "").endswith(part_names.SLOPE)]
            if not pieces:
                away.append(p.get("label") or p.get("part_id") or "?")
            for new, q in pieces:
                out.append((new, enter(sh, new, q)))
            continue
        if strip_top_ and (free_kind or (kink_z is not None and kind != "sideways")):
            # Strip on top of a cabinet with a cut corner (user
            # 2026-11-17: it was only on the straight piece): it lies on the new
            # top edge, straight or sloped, and ends at the ceiling
            new = _strip_on_kink(sh, c0, c0k, gx, gy, h)
            if new is None:
                away.append(p.get("label") or p.get("part_id") or "?")
                continue
            out.append((new, enter(sh, new, p)))
            continue
        if kind == "sideways" and strip_top_ and not free_kind:
            # over the whole width up to the ceiling: with a straight top
            # straight at the bottom, otherwise at the bottom on the sloped top edge
            if straight:
                bottom = None
            elif str(p.get("part_id") or "").startswith("front_filler_"):
                bottom = (c0k - overlap, gx, gy)
            else:
                bottom = (c0k, gx, gy)
            new = _strip_under_ceiling(sh, c0, gx, gy, bottom)
            if kink_z is not None:
                new = _half_space_away(new, (0.0, 0.0, kink_z), (0.0, 0.0, 1.0))
            if new.isNull() or new.Volume < 1.0:
                away.append(p.get("label") or p.get("part_id") or "?")
                continue
            out.append((new, enter(sh, new, p)))
            continue
        if straight and not is_strip:
            out.append((sh, p))           # straight top: the cabinet stays
            continue
        if _is_lid(p):
            thickness = float(p.get("d") or ob_d)
            if kind == "sideways" and abs(gx) >= abs(gy):
                new, frame = _lid_sideways(sh, c0k, gx, thickness, rw_front)
            else:
                new, frame = _lid_sloped(sh, -gy, c0k, thickness, rw_front)
            if mitre is not None:
                # half under the slope (D273 a): straight top up to the
                # mitre, a sloped top behind it
                # the normal points to the sloped part: _half_space_away removes
                # the side it points to
                point, n_sloped = mitre
                flat = _half_space_away(sh, point, n_sloped)
                if not flat.isNull() and flat.Volume >= 1.0:
                    out.append((flat, enter(sh, flat, p)))
                new = _half_space_away(new, point, tuple(-c for c in n_sloped))
                if new.isNull() or new.Volume < 1.0:
                    continue
                p = dict(p, part_id=LID_SLOPED, label=str(p.get("label") or _tr("Top")) + _tr(" sloped"))
                # Kink line for the connector in the mitre (D432/D434):
                # outer top and inner, in (axis, z) like the boards
                ach, a_k, a_i = _kink_line(c0k, gx, gy, h, ob_d)
                p["kink"] = {"axis": ach, "outer": [round(a_k, 3), round(h, 3)],
                              "inner": [round(a_i, 3), round(h - ob_d, 3)]}
            p = dict(p, bounds=frame, corners=_corners(new))
            contour.apply(p, new, strip.get(p.get("part_id")))
            out.append((new, p))
            continue
        if p.get("type") == "lipping" and p.get("part_id") == "top" and mitre is not None:
            # the band stays on the straight top
            new = _half_space_away(sh, mitre[0], mitre[1])
            if not new.isNull() and new.Volume >= 1.0:
                out.append((new, p) if abs(new.Volume - sh.Volume) < 0.5 else (new, enter(sh, new, p)))
            continue
        if p.get("type") == "lipping" and p.get("part_id") == "top":
            # the front band of the sloped top lies on the sloped edge;
            # noted as an edge in the top, no strip of its own
            continue
        # Strips: at the ceiling; boards right up to the top (side through,
        # back panel behind the top): at the top edge; everything below
        # (middle sides, inset back panel) at the underside of the
        # top
        if strip_top_ and strip_g is None:
            # Lengthen the strip on top up to the ceiling, then cut
            # (user 2026-11-15: slope at the back wall, at the front the ceiling
            # is higher, a wedge of ~11 mm stayed open)
            new = _strip_under_ceiling(sh, c0, gx, gy, None)
            if new.isNull() or new.Volume < 1.0:
                away.append(p.get("label") or p.get("part_id") or "?")
                continue
            out.append((new, enter(sh, new, p)))
            continue
        if is_strip and strip_g is not None:
            # Side strips end below the sloped piece of the strip on top
            # (they ran into each other otherwise, user 2026-11-17)
            z = c0 - strip_g[0] / math.cos(math.atan(math.hypot(gx, gy)))
        elif is_strip:
            z = c0
        elif sh.BoundBox.ZMax > h - 0.5 or not has_lid or \
                (p.get("type") == "back_panel" and rw_front is not None):
            z = c0k
        else:
            z = c0k - under
        point = (0.0, 0.0, z)
        if str(p.get("part_id") or "").startswith("cover_panel_") and scribe_top > 0:
            # outer side with a scribe on top (user 2026-12-07): it stands
            # this far above the slope (at right angles to it), otherwise the
            # cut takes the scribe away again
            bb = sh.BoundBox
            ext = Part.makeBox(bb.XLength, bb.YLength, scribe_top / math.cos(a) + 1.0,
                               FreeCAD.Vector(bb.XMin, bb.YMin, bb.ZMax - 0.01))
            sh = sh.fuse(ext).removeSplitter()
            n_len = math.sqrt(normal[0] ** 2 + normal[1] ** 2 + 1.0)
            point = tuple(c + scribe_top * nc / n_len for c, nc in zip(point, normal))
        new = _half_space_away(sh, point, normal)
        if new.isNull() or new.Volume < 1.0:
            away.append(p.get("label") or p.get("part_id") or "?")
            continue
        if abs(new.Volume - sh.Volume) < 0.5:
            out.append((sh, p))
            continue
        out.append((new, enter(sh, new, p)))
    if boards:
        # Strips at the side run up under the worktop and end at its
        # underside; beside it they go on up to the ceiling (user 2026-11-20)
        new_from = []
        for sh, p in out:
            if sh is not None and p.get("type") == "filler" and _hits(sh, boards):
                sh = _without_board(sh, boards)
                p = dict(p, corners=_corners(sh))
            new_from.append((sh, p))
        out = new_from
    # Side strips end under the strip on top, like on a flat top (user
    # 2026-12-07: under a sideways slope both ran up to the ceiling and
    # overlapped in the corner)
    tops = [sh for sh, p in out if sh is not None and p.get("type") == "filler"
            and "filler_top" in str(p.get("part_id") or "")]
    if tops:
        new_from = []
        for sh, p in out:
            if sh is not None and p.get("type") == "filler" and "filler_top" not in str(p.get("part_id") or ""):
                cut = sh
                for t in tops:
                    if cut.common(t).Volume > 0.5:
                        cut = cut.cut(t)
                if cut is not sh and not cut.isNull() and cut.Volume >= 1.0:
                    sh = cut.removeSplitter()
                    p = dict(p, corners=_corners(sh))
            new_from.append((sh, p))
        out = new_from
    if away and warn:
        warn(_tr("[{0}] Under the roof slope there is no room for: {1}.").format(obj.Label, ", ".join(away)))
    return out


# this far in front of the worktop a strip still counts as "below" (door +
# front filler in front of the cabinet)
_BEFORE_THE_BOARD = 100.0


def _hits(sh, boards):
    """Does the strip reach above the underside of the worktop, within its outline?"""
    bb = sh.BoundBox
    for pl in boards:
        pb = pl.BoundBox
        if bb.ZMax > pb.ZMin + 0.05 and bb.XMax > pb.XMin + 0.05 and bb.XMin < pb.XMax - 0.05 \
                and bb.YMax > pb.YMin - _BEFORE_THE_BOARD + 0.05 and bb.YMin < pb.YMax - 0.05:
            return True
    return False


def _without_board(sh, boards):
    """The strip ends at the underside of the worktop: above its footprint
    (outline from above, lengthened towards the front: also a front filler
    in front of the worktop) nothing stays above the worktop underside
    (user 2026-11-21: the strip stood beside the worktop up to the ceiling)."""
    import FreeCAD
    import Part
    new = sh
    for pl in boards:
        bb = pl.BoundBox
        high = max(sh.BoundBox.ZMax, bb.ZMax) + 10.0 - bb.ZMin
        front = _BEFORE_THE_BOARD
        new = new.cut(Part.makeBox(bb.XLength, bb.YLength + front, high,
                                   FreeCAD.Vector(bb.XMin, bb.YMin - front, bb.ZMin)))
    return new
