"""
worktop.py - worktop on a cabinet (step 1, D303-D305,
user 2026-11-20): one panel on top, for every cabinet (worktop,
table top, cover under the roof slope).

D304 a: it lies on the cabinet and adds to the height (720 + 38).
With "up to the ceiling" there is none (there is nothing to cover on top).
Overhang front/back/left/right counts from the cabinet.

Step 3 (D308-D310, user 2026-11-21): one panel over several
cabinets. The left cabinet of the group builds it (it "carries" it,
WorktopWith = the others); the others are "covered": no panel of their
own, no filler on top, the panel counts towards their height. The values
of the panel are the same on all of them (editable on every cabinet).
Only over cabinets of the same height (D310 b). Longer than the panel:
split at a cabinet edge (D309), without band at the seam.

Step 4 (L worktop, D451-D459, user 2026-11-27): two rows around a corner,
one panel each, the carriers point at each other with WorktopCorner. At
the corner: butt joint (one runs through to the wall, the other butts
against its front edge) or mitre from the corner at the wall to the inner
corner of the front edges (45 degrees only with equal depth). Default: the
longer row runs through.

End panel (waterfall, user 2026-11-28, D490-D492): at one end of the
panel (left/right, not at a corner) it runs down the side, to the
floor or to its own height, as thick as the panel, as deep as the panel
with overhang; the overhang at this end is dropped. Seam: mitre 45
degrees, butt joint with the panel on top, or butt joint with the end
panel up to the top (the panel butts against it). Lamello or glue only.
Also for sideboards and other furniture.

The calculation is pure; what FreeCAD needs (Placement) lives in the
functions with "pl" and is only imported there.
"""
import choices
import i18n

_tr = i18n.translator("worktop")

# Seam around a corner, seen from one panel
SEAMS = ("through", "butt", "mitre")

# Values that are the same on all cabinets of a group
VALUES = ("WorktopThickness", "WorktopOverhangFront", "WorktopOverhangBack", "WorktopOverhangLeft",
         "WorktopOverhangRight", "WorktopMaxLength", "WorktopRoundFront",
         "WorktopRoundCorners", "WorktopRadius", "EndPanelLeft", "EndPanelRight",
         "EndPanelHeight", "EndPanelLamello")

# End panel (waterfall): seam at the panel
END_PANELS = ("mitre", "butt_board", "butt_end_panel")


def _f(obj, name, std=0.0):
    try:
        return max(0.0, float(getattr(obj, name, std) or 0))
    except (TypeError, ValueError):
        return std


def possible(obj):
    """Not if the cabinet follows the ceiling (D304). The tick box alone
    does not count: without a slope in the room it does not follow."""
    if not bool(getattr(obj, "FollowsRoofSlope", False)):
        return True
    try:
        import roof_slope
        return not roof_slope.follows(obj)
    except Exception:
        return False


def active(obj):
    """This cabinet builds a worktop (alone or for the group)."""
    return bool(getattr(obj, "Worktop", False)) and possible(obj) and thickness(obj, raw=True) > 0


def members(obj):
    """The other cabinets under the panel of this carrier."""
    return [m for m in (getattr(obj, "WorktopWith", None) or []) if m is not None and m is not obj]


def carrier(obj):
    """The cabinet that builds the panel over obj (not obj itself)."""
    doc = getattr(obj, "Document", None)
    for o in (getattr(doc, "Objects", None) or []):
        if o is not obj and obj in (getattr(o, "WorktopWith", None) or []):
            return o
    return None


def group(obj):
    """[carrier, others ...] of the panel over obj; alone: [obj]."""
    t = carrier(obj) or obj
    return [t] + members(t)


def covered(obj):
    """Does a worktop lie on obj (its own or the group's)?"""
    if active(obj):
        return True
    t = carrier(obj)
    return t is not None and active(t)


def thickness(obj, raw=False):
    """Thickness of the panel on obj; 0 if none lies on it."""
    import settings as ES
    d = _f(obj, "WorktopThickness", ES.get("worktop.thickness"))
    if raw:
        return d
    if active(obj):
        return d
    t = carrier(obj)
    return thickness(t) if t is not None else 0.0


def overhang(obj):
    """(front, back, left, right) in mm."""
    return tuple(_f(obj, p) for p in ("WorktopOverhangFront", "WorktopOverhangBack",
                                      "WorktopOverhangLeft", "WorktopOverhangRight"))


def split(x0, x1, seams, maxl):
    """Length x0..x1 in pieces <= maxl, the seams at cabinet edges (seams);
    if none fits, exactly at maxl. -> [(a, b)]"""
    if maxl <= 0 or x1 - x0 <= maxl + 0.05:
        return [(x0, x1)]
    pieces, a = [], x0
    edges = sorted(f for f in seams if x0 + 1.0 < f < x1 - 1.0)
    while x1 - a > maxl + 0.05:
        possible_ = [f for f in edges if a + 1.0 < f <= a + maxl + 0.05]
        b = max(possible_) if possible_ else a + maxl
        pieces.append((a, b))
        a = b
    pieces.append((a, x1))
    return pieces


def top_edge(obj):
    """Top edge of the cabinet (without panel) above the floor of the file."""
    import roof_slope
    return float(obj.Placement.Base.z) + roof_slope.bottom_z(obj) + float(obj.Height)


def location_pl(carrier_, m):
    """(dx, dy, same) of m in the carrier's system: same = same
    rotation and same top edge (D310 b)."""
    rel = carrier_.Placement.inverse().multiply(m.Placement)
    angle = rel.Rotation.Angle
    rotated = min(abs(angle), abs(angle - 6.283185307179586)) > 1e-3
    equal = not rotated and abs(top_edge(m) - top_edge(carrier_)) < 0.5
    return float(rel.Base.x), float(rel.Base.y), equal


def side_outer(obj, pos):
    """How far filler, front filler or outer side go beyond the cabinet
    at side pos ("left"/"right") (D464: the panel overhang counts from
    there). From the properties, not from the build list: the panel is
    computed in the same build."""
    w = 0.0
    try:
        import fillers
        t = fillers.typ(obj, pos)
        pb = float(getattr(obj, "FillerWidth", 30) or 0)
        if t == "filler":
            w = pb
        elif t == "front_filler":
            w = pb - float(getattr(obj, "FillerOverlap", 8) or 0)
    except Exception:
        pass
    if bool(getattr(obj, {"left": "CoverPanelLeft", "right": "CoverPanelRight"}.get(pos, ""), False)):
        w = max(w, float(getattr(obj, "CoverPanelThickness", getattr(obj, "CabinetThickness", 19)) or 0))
    return max(0.0, w)


def _fronts(obj):
    """The front kinds in the cabinet's tree (empty drawer nodes don't count)."""
    import json
    try:
        root = json.loads(str(getattr(obj, "InteriorData", "") or "") or "{}")
    except (ValueError, TypeError):
        return set()
    out = set()

    def run(k):
        if not isinstance(k, dict):
            return
        f = k.get("front")
        if f and not k.get("drawer_none"):
            out.add(f)
        run(k.get("sub_a"))
        run(k.get("sub_b"))
    run(root)
    return out


def front_depth(obj):
    """How far the visible front stands in front of the carcass (user
    2026-12-02, A1/D571 a: the worktop's front overhang counts from the front
    you see). Vorliegend doors: door + Vorstand; Eingebaut drawer fronts:
    the door thickness (no Vorstand, D171). Innenliegend, Englisch drawers
    (inside, flush with the carcass) or no front: 0."""
    if str(getattr(obj, "DoorPosition", "")) != "overlay":
        return 0.0
    f = _fronts(obj)
    thickness_ = _f(obj, "DoorThickness")
    if f & {"door_left", "door_right", "door_pair"}:
        return thickness_ + _f(obj, "DoorSetback")
    if "drawer" in f:
        return thickness_
    return 0.0


# ── Front edge of an outer side (user 2026-12-16: the same rule as the worktop) ──

def _side_by_side(obj):
    """obj and the cabinets that stand next to it in one line: same rotation,
    flush at the front, at the same height somewhere (a tall one next to a base
    one counts, a wall cabinet above does not)."""
    def up(o):
        return float(o.Placement.Base.z), top_edge(o)
    doc = getattr(obj, "Document", None)
    rest = []
    for o in (getattr(doc, "Objects", None) or []):
        if o is obj or type(getattr(o, "Proxy", None)).__name__ != "CabinetFeature":
            continue
        rel = obj.Placement.inverse().multiply(o.Placement)
        angle = rel.Rotation.Angle
        if min(abs(angle), abs(angle - 6.283185307179586)) < 1e-3 and abs(float(rel.Base.y)) <= 1.0:
            rest.append((float(rel.Base.x), float(rel.Base.x) + float(o.Width), up(o), o))
    row = [(0.0, float(obj.Width), up(obj) if rest else None, obj)]
    for a0, a1, az, _a in row:          # grows while it runs
        for e in list(rest):
            if (abs(e[0] - a1) <= 1.0 or abs(e[1] - a0) <= 1.0) \
                    and min(az[1], e[2][1]) - max(az[0], e[2][0]) > 1.0:
                rest.remove(e)
                row.append(e)
    return [e[3] for e in row]


def outer_side_front(obj):
    """Front edge (y) of an outer side of obj: flush with the frontmost visible
    front of the cabinets under the same worktop, so both line up; without a
    worktop of the row. No fronts: flush with the carcass."""
    if covered(obj):
        y = [-front_depth(obj)]
        for m in group(obj):
            if m is not obj:
                _dx, dy, equal = location_pl(obj, m)
                if equal:
                    y.append(dy - front_depth(m))
        return 0.0 + min(y)
    return 0.0 - max(front_depth(m) for m in _side_by_side(obj))


def follows_fronts(obj):
    """The parts of obj that end at the fronts of its row (part_id starts):
    outer side, plinth panel flush with the fronts."""
    out = []
    if bool(getattr(obj, "CoverPanelLeft", False)) or bool(getattr(obj, "CoverPanelRight", False)):
        out.append("cover_panel_")
    if bool(getattr(obj, "PlinthFlushFronts", False)) and str(getattr(obj, "PlinthKind", "")) == "plinth_front":
        out.append("plinth_front")
    return out


def _front_built(obj, part):
    """Front edge of the part as built last, None if unknown."""
    import json
    try:
        parts = json.loads(str(obj.BuildList or "[]"))
        return min(float(p["bounds"]["o"][1]) for p in parts
                   if str(p.get("part_id") or "").startswith(part) and p.get("bounds"))
    except Exception:
        return None


def outer_sides_follow(obj):
    """obj changed (fronts, position, size): the cabinets with an outer side or a
    flush plinth that no longer ends at the right place build it again."""
    for o in (getattr(getattr(obj, "Document", None), "Objects", None) or []):
        if o is obj or type(getattr(o, "Proxy", None)).__name__ != "CabinetFeature":
            continue
        parts = follows_fronts(o)
        if not parts:
            continue
        y = outer_side_front(o)
        if any(b is None or abs(b - y) > 0.05 for b in (_front_built(o, p) for p in parts)):
            o.touch()


def span_pl(t):
    """Which range (in the carrier's system) the group covers:
    (x0, x1, y0, y1, seams, away): seams = cabinet edges for splitting,
    away = cabinets that do not fit (different height/rotation). y0 is the
    frontmost visible front of the group (A2/A3): the overhang counts from
    there and the edge stays straight."""
    x0, x1 = -side_outer(t, "left"), float(t.Width) + side_outer(t, "right")
    y0, y1 = 0.0 - front_depth(t), float(t.Depth)      # 0.0 - 0.0: no "-0.0" in the parts list
    seams, away = [0.0, float(t.Width)], []
    for m in members(t):
        dx, dy, equal = location_pl(t, m)
        if not equal:
            away.append(m)
            continue
        # outside at the row: from the filler/outer side (D464)
        x0 = min(x0, dx - side_outer(m, "left"))
        x1 = max(x1, dx + float(m.Width) + side_outer(m, "right"))
        y0, y1 = min(y0, dy - front_depth(m)), max(y1, dy + float(m.Depth))
        seams += [dx, dx + float(m.Width)]
    return x0, x1, y0, y1, seams, away


def pieces_pl(t, z, maxl):
    """[(x, y, z, width, depth, thickness, seam_left, seam_right)] of the panel
    over the group of carrier t, and the cabinets that do not fit."""
    v, h, l, r = overhang(t)
    x0, x1, y0, y1, seams, away = span_pl(t)
    a0, a1 = x0 - l, x1 + r
    e = corner_pl(t)
    if e is not None:
        # around a corner: the end at the corner comes from the other panel
        if e["side"] == "left":
            a0 = e["end"]
        else:
            a1 = e["end"]
    # End panel: the end reaches out to the outside of the end panel (mitre,
    # panel on top) or to its inner face (end panel up to the top). The
    # overhang at this end stays: a gap between cabinet and end panel (user
    # 2026-11-29)
    w_l, w_r = end_panel(t, "left"), end_panel(t, "right")
    dk = thickness(t)
    if w_l:
        a0 = x0 - l - (dk if w_l in ("mitre", "butt_board") else 0.0)
    if w_r:
        a1 = x1 + r + (dk if w_r in ("mitre", "butt_board") else 0.0)
    parts = split(a0, a1, seams, maxl)
    out = []
    for i, (a, b) in enumerate(parts):
        # at the end panel (mitre, end panel up to the top): seam, no band
        f_l = i > 0 or (i == 0 and w_l in ("mitre", "butt_end_panel"))
        f_r = i < len(parts) - 1 or (i == len(parts) - 1 and w_r in ("mitre", "butt_end_panel"))
        out.append((a, y0 - v, z, b - a, (y1 - y0) + v + h, dk, f_l, f_r))
    return out, away


def end_panel(t, side):
    """Kind of end panel at end side ("left"/"right") of the panel of t,
    "" without; never at the corner of an L worktop."""
    w = str(getattr(t, {"left": "EndPanelLeft", "right": "EndPanelRight"}.get(side, ""), "") or "")
    if w not in END_PANELS:
        return ""
    e = corner_pl(t)
    if e is not None and e["side"] == side:
        return ""
    return w


def end_panels_pl(t, z):
    """The end panels of the panel of t in the system of t (z = bottom edge of
    the panel): [{"side", "kind", "box": (x, y, z, bx, by, bz), "cut":
    None or {"panel": (point, normal), "end_panel": (point, normal)}}].
    The normal points at what is removed (roof_slope._half_space_away)."""
    v, h, l, r = overhang(t)
    x0, x1, y0, y1, _seams, _away = span_pl(t)
    # with overhang: the end panel stands that far beside the cabinet
    x0, x1 = x0 - l, x1 + r
    dk = thickness(t)
    top = z + dk
    height = _f(t, "EndPanelHeight")
    # floor of the file in the system of t
    bottom = (top - height) if height > 0 else -float(t.Placement.Base.z)
    out = []
    for side in ("left", "right"):
        kind = end_panel(t, side)
        if not kind or top - bottom < dk + 1.0:
            continue
        inner = x0 if side == "left" else x1
        outer = x0 - dk if side == "left" else x1 + dk
        z_top = z if kind == "butt_board" else top
        box = (min(inner, outer), y0 - v, bottom, dk, (y1 - y0) + v + h, z_top - bottom)
        cut = None
        if kind == "mitre":
            # 45 degrees: from the outer top corner to the inner bottom corner of the panel
            sx = -1.0 if side == "left" else 1.0          # outwards
            n_board = (sx, 0.0, -1.0)      # outer bottom is removed from the panel
            n_end_panel = (-sx, 0.0, 1.0)       # inner top is removed from the end panel
            p_ = (outer, 0.0, top)
            cut = {"board": (p_, n_board), "end_panel": (p_, n_end_panel)}
        out.append({"side": side, "kind": kind, "box": box, "cut": cut})
    return out


def end_panel_text(kind, side):
    """Note for the cut list and part sheet."""
    if kind == "mitre":
        return _tr("Mitre 45° {0}").format(choices.SIDE_NAMES.get(side, side))
    return ""


def end_panel_hardware(obj, list_):
    """Lamello in the seam of every end panel, about every 200 mm, at least 2
    (D492); without Lamello glue only. -> new rows for the build list."""
    if not bool(getattr(obj, "EndPanelLamello", True)):
        return []
    out = []
    for p in list_:
        if isinstance(p, dict) and p.get("worktop_end_panel") and p.get("type") == "cabinet":
            n = max(2, int(round(float(p.get("b") or 0) / CONNECTOR_DISTANCE)))
            out.append({"label": LAMELLO_TEXT, "type": "hardware_item", "count": n, "unit_name": _tr("pcs"),
                        "l": 0, "b": 0, "d": 0, "part_id": p.get("part_id")})
    return out


def end_panel_set(obj, field, value):
    """One end panel value on the whole group (like the other values)."""
    for m in group(obj):
        setattr(m, field, value)
        m.touch()


def rect(t):
    """(x0, x1, y0, y1) of the whole panel of carrier t without corner, in
    the system of t (with overhang)."""
    v, h, l, r = overhang(t)
    x0, x1, y0, y1, _f, _w = span_pl(t)
    return x0 - l, x1 + r, y0 - v, y1 + h


def length(t):
    x0, x1, _y0, _y1 = rect(t)
    return x1 - x0


def partner(t):
    """The carrier of the panel around the corner (or None)."""
    p = getattr(t, "WorktopCorner", None)
    if p is None or getattr(p, "Document", None) is None:
        return None
    p = carrier(p) or p
    if p is t or not active(p):
        return None
    return p


def seam(t, p=None):
    """through / butt / mitre for the panel of t at the corner.
    Not set: the longer row runs through (D455), with equal length the
    left one (seen standing in the corner)."""
    w = str(getattr(t, "WorktopCornerJoint", "") or "")
    if w in SEAMS:
        return w
    p = p or partner(t)
    if p is None:
        return "through"
    lt, lp = length(t), length(p)
    if abs(lt - lp) > 0.5:
        return "through" if lt > lp else "butt"
    return "through" if _side_raw(t, p) == "right" else "butt"


def against(kind):
    """What the other panel at the same corner is."""
    return {"through": "butt", "butt": "through"}.get(kind, kind)


def _to(t, p):
    """Function (x, y) in the system of p -> (x, y) in the system of t."""
    rel = t.Placement.inverse().multiply(p.Placement)
    import FreeCAD

    def f(x, y):
        v = rel.multVec(FreeCAD.Vector(float(x), float(y), 0.0))
        return float(v.x), float(v.y)
    return f, rel


def vertical(t, p):
    """Is p rotated by 90 degrees to t (axis perpendicular)?"""
    rel = t.Placement.inverse().multiply(p.Placement)
    ax = rel.Rotation.Axis
    w = abs(rel.Rotation.Angle) % 6.283185307179586
    return abs(abs(ax.z) - 1.0) < 1e-6 and min(abs(w - 1.5707963267948966),
                                                abs(w - 4.71238898038469)) < 1e-3


def _side_raw(t, p):
    f, _rel = _to(t, p)
    px0, px1, py0, py1 = rect(p)
    tx0, tx1, _ty0, _ty1 = rect(t)
    middle = f((px0 + px1) / 2.0, (py0 + py1) / 2.0)[0]
    return "left" if middle < (tx0 + tx1) / 2.0 else "right"


def band_front(obj):
    """Thickness of the band at the front of obj's panel (like geometry_builder:
    its own entry in CabinetEdgeBands, otherwise LippingThickness)."""
    import json
    try:
        e = (json.loads(getattr(obj, "CabinetEdgeBands", "") or "{}").get("worktop") or {}).get("front")
    except (ValueError, TypeError, AttributeError):
        e = None
    if isinstance(e, dict) and "active" in e:
        return float(e.get("thickness", 0.0) or 0.0) if e.get("active") else 0.0
    return float(getattr(obj, "LippingThickness", 0.0) or 0.0)


def seam_range(t):
    """x range (lo, hi) at the front edge of t's panel where the other
    panel butts against it (only if t runs through), otherwise None."""
    e = corner_pl(t)
    if e is None or e["kind"] != "through":
        return None
    f, _rel = _to(t, e["partner"])
    px0, _px1, py0, py1 = rect(e["partner"])
    a, b = f(px0, py0)[0], f(px0, py1)[0]
    return min(a, b), max(a, b)


def corner_pl(t):
    """The corner of t's panel, in the system of t, or None:
    {"side": left/right (end at the corner), "end": x of this end,
     "kind": through/butt/mitre, "cut": None or (point, normal)
     of the mitre (normal points at what is removed), "partner": p}."""
    p = partner(t)
    if p is None or not vertical(t, p) or abs(top_edge(p) - top_edge(t)) > 0.5:
        return None
    f, _rel = _to(t, p)
    px0, px1, py0, py1 = rect(p)
    tx0, tx1, ty0, ty1 = rect(t)
    back = f(px0, py1)[0]          # wall side of the other panel
    front = f(px0, py0)[0]           # its front edge
    side = _side_raw(t, p)
    kind = seam(t, p)
    end = back
    if kind == "butt":
        # butts against the core of the other: its front band ends before the
        # seam (user 2026-11-27: otherwise you would see it from above)
        end = front + (1.0 if back > front else -1.0) * band_front(p)
    cut = None
    if kind == "mitre":
        # from the corner at the wall to the inner corner of the front edges
        outer, inner = (back, ty1), (front, ty0)
        dx, dy = inner[0] - outer[0], inner[1] - outer[1]
        n = (-dy, dx)
        mx, my = (tx0 + tx1) / 2.0, (ty0 + ty1) / 2.0
        if n[0] * (mx - outer[0]) + n[1] * (my - outer[1]) > 0:
            n = (dy, -dx)
        cut = ((outer[0], outer[1]), n)
    return {"side": side, "end": end, "kind": kind, "cut": cut, "partner": p}


# Connectors at the seam around a corner (D452): worktop connectors about
# every 200 mm, at least 2, pocket underneath (placeholder, exact milling
# with CAM); plus 2 Lamello
CONNECTOR_DISTANCE = 200.0
POCKET_D = 35.0
POCKET_DISTANCE = 65.0           # middle of the pocket from the seam
LAMELLO = "biscuit"
LAMELLO_TEXT = _tr("Lamello no. 20")
LAMELLO_LENGTH, LAMELLO_DEPTH = 56.0, 10.0
LAMELLO_WIDTH = 4.0      # slot width of the biscuit cutter (part sheet top / end view)


def corner_seam(obj):
    """The seam around the corner in the system of obj: (start, end, inner):
    start at the inner corner at the front, end at the wall, inner points
    into the part; or None."""
    e = corner_pl(obj)
    if e is None:
        return None
    _tx0, _tx1, ty0, ty1 = rect(obj)
    f, _rel = _to(obj, e["partner"])
    px0, _px1, py0, py1 = rect(e["partner"])
    back, front = f(px0, py1)[0], f(px0, py0)[0]
    if e["kind"] == "through":
        # seam at the core (front without band, see seam_range)
        y = ty0 + band_front(obj)
        return (front, y), (back, y), (0.0, 1.0)
    if e["kind"] == "butt":
        x = e["end"]
        return (x, ty0), (x, ty1), (1.0 if e["side"] == "left" else -1.0, 0.0)
    (gx, gy), (nx, ny) = e["cut"]
    n = (nx * nx + ny * ny) ** 0.5 or 1.0
    return (front, ty0), (gx, gy), (-nx / n, -ny / n)


def connector_locations(length):
    """(connectors, Lamello) as distances from the start of the seam."""
    n = max(2, int(round(length / CONNECTOR_DISTANCE)))
    return ([length * (i + 0.5) / n for i in range(n)], [length / 3.0, 2.0 * length / 3.0])


def connector_stamp(obj, list_):
    """On the piece at the corner the features for the part sheet (pockets,
    Lamello grooves, part middle as origin); on one of the two panels
    the hardware rows. -> new entries for the build list."""
    if not active(obj):
        return []
    seam_ = corner_seam(obj)
    piece = next((p for p in list_ if isinstance(p, dict) and p.get("ap_corner")
                   and p.get("type") == "cabinet"), None)
    if seam_ is None or piece is None:
        return []
    (ax, ay), (ex, ey), (ix, iy) = seam_
    long = ((ex - ax) ** 2 + (ey - ay) ** 2) ** 0.5
    if long < 1.0:
        return []
    rx, ry = (ex - ax) / long, (ey - ay) / long
    r = piece.get("bounds") or {}
    o, m = r.get("o") or [0, 0, 0], r.get("size") or [0, 0, 0]
    cx, cy = float(o[0]) + float(m[0]) / 2.0, float(o[1]) + float(m[1]) / 2.0
    kind = piece.get("ap_corner")
    side = (corner_pl(obj) or {}).get("side")
    verb, lam = connector_locations(long)
    feats = []
    for s_ in verb:
        x = ax + rx * s_ + ix * POCKET_DISTANCE
        y = ay + ry * s_ + iy * POCKET_DISTANCE
        feats.append({"kind": "hole", "u": round(x - cx, 1), "v": round(y - cy, 1), "d": POCKET_D,
                      "from": "outer", "role": "ap_connector",
                      "text": _tr("Worktop connector, pocket from below (placeholder)")})
    for s_ in lam:
        x, y = ax + rx * s_, ay + ry * s_
        if kind == "through":
            feats.append({"kind": "edge_v", "side_v": -1, "u": round(x - cx, 1),
                          "length_u": LAMELLO_LENGTH, "depth": LAMELLO_DEPTH,
                          "type": LAMELLO, "text": LAMELLO_TEXT})
        elif kind == "butt":
            # w (from the face) and width_w like every other edge slot: the
            # part sheet's top and end views need them (KeyError 'w', 2026-12-30)
            feats.append({"kind": "edge", "end": -1 if side == "left" else 1,
                          "v": round(y - cy, 1), "length_v": LAMELLO_LENGTH, "depth": LAMELLO_DEPTH,
                          "w": round(float(m[2]) / 2.0, 2), "width_w": LAMELLO_WIDTH,
                          "type": LAMELLO, "text": LAMELLO_TEXT})
    piece["marks"] = feats
    # Hardware only once: on the panel that runs through, with a mitre on
    # the left one (its corner lies on the right)
    if kind == "butt" or (kind == "mitre" and side != "right"):
        return []
    return [{"label": _tr("Worktop connector"), "type": "hardware_item", "count": len(verb),
             "unit_name": _tr("pcs"), "l": 0, "b": 0, "d": 0, "part_id": "worktop"},
            {"label": LAMELLO_TEXT, "type": "hardware_item", "count": len(lam),
             "unit_name": _tr("pcs"), "l": 0, "b": 0, "d": 0, "part_id": "worktop"}]


def round_(obj):
    """(front, corners, radius) of the rounding (L12, D454: mostly R5)."""
    r = _f(obj, "WorktopRadius", 0.0)
    if r <= 0:
        return False, False, 0.0
    return bool(getattr(obj, "WorktopRoundFront", False)), \
        bool(getattr(obj, "WorktopRoundCorners", False)), r


def round_text(obj):
    """"Vorderkante oben R5, Ecken vorne R5" for the part sheet and cut list."""
    front, corners, r = round_(obj)
    parts = ([_tr("Front edge top R{0:g}").format(r)] if front else []) + ([_tr("Front corners R{0:g}").format(r)] if corners else [])
    return ", ".join(parts)


def corner_resolve(m):
    """Release the corner connection of m (and its counterpart)."""
    p = getattr(m, "WorktopCorner", None)
    if p is None:
        return
    m.WorktopCorner = None
    if getattr(p, "WorktopCorner", None) is m:
        p.WorktopCorner = None
        p.touch()
    m.touch()


def rows_to_rotation(list_):
    """list_ in rows of the same rotation and height."""
    rows = []
    for m in list_:
        for z in rows:
            if location_pl(z[0], m)[2]:
                z.append(m)
                break
        else:
            rows.append([m])
    return rows


def corner_check_pl(rows):
    """Error text or None for a panel around a corner from two rows."""
    if len(rows) != 2:
        return None
    a, b = rows[0][0], rows[1][0]
    if not vertical(a, b):
        return (_tr("A worktop only goes over cabinets with the same rotation or over a corner at a right angle.")
                )
    if abs(top_edge(a) - top_edge(b)) > 0.5:
        return (_tr("A worktop only goes over cabinets with the same height. For other heights please use a "
                    "separate worktop.")
                )
    for z in rows:
        f = check_pl(z)
        if f:
            return f
    return None


def corner_set_pl(rows, source=None, joint=""):
    """Two rows around a corner: one panel each, same thickness and overhang
    front/back (L11), the carriers point at each other. joint: of the panel
    of rows[0] ("" = automatic). -> (t1, t2)"""
    t1 = group_set_pl(rows[0], source=source)
    t2 = group_set_pl(rows[1])
    for m in rows[1]:
        for n in ("WorktopThickness", "WorktopOverhangFront", "WorktopOverhangBack", "WorktopMaxLength"):
            setattr(m, n, getattr(t1, n))
    t1.WorktopCorner = t2
    t2.WorktopCorner = t1
    joint = joint if joint in SEAMS else ""
    t1.WorktopCornerJoint = joint
    t2.WorktopCornerJoint = against(joint) if joint else ""
    t1.touch()
    t2.touch()
    return t1, t2


# How far a row may end before the corner (filler, blind corner) and still
# count as a corner with the row standing across (user 2026-12-20, a)
CORNER_GAP = 150.0


def _footprint(ref, m):
    """(x0, x1, y0, y1) of cabinet m in the system of ref (front y=0)."""
    import FreeCAD
    rel = ref.Placement.inverse().multiply(m.Placement)
    pts = [rel.multVec(FreeCAD.Vector(x, y, 0.0))
           for x in (0.0, float(m.Width)) for y in (0.0, float(m.Depth))]
    return (min(p.x for p in pts), max(p.x for p in pts),
            min(p.y for p in pts), max(p.y for p in pts))


def corner_row_pl(row):
    """The row standing across at an end of row (L kitchen), or None: turned
    by 90 degrees, same top edge, its back towards the outside of the corner,
    coming out of the front of row and both ends at most CORNER_GAP before
    the square where the two worktops meet. With corners at both ends (U)
    only the first one: a worktop has one corner."""
    import FreeCAD
    ref = row[0]
    boxes = [_footprint(ref, m) for m in row]
    X0, X1 = min(b[0] for b in boxes), max(b[1] for b in boxes)
    Y0, Y1 = min(b[2] for b in boxes), max(b[3] for b in boxes)
    for o in ref.Document.Objects:
        if o in row or type(getattr(o, "Proxy", None)).__name__ != "CabinetFeature":
            continue
        if not possible(o) or not vertical(ref, o) or abs(top_edge(o) - top_edge(ref)) > 0.5:
            continue
        ox0, ox1, oy0, oy1 = _footprint(ref, o)
        # its end towards the row lies in front of the row, at most CORNER_GAP away
        if not (Y0 - CORNER_GAP <= oy1 <= Y1 + 1.0) or oy0 > Y0:
            continue
        back = ref.Placement.inverse().multiply(o.Placement).Rotation.multVec(FreeCAD.Vector(0, 1, 0))
        right = back.x > 0.5 and ox0 - CORNER_GAP <= X1 <= ox1 + 1.0
        left = back.x < -0.5 and ox0 - 1.0 <= X0 <= ox1 + CORNER_GAP
        if not (right or left):
            continue
        return [m for m in row_pl(o) if possible(m)]
    return None


def row_set_pl(obj, source=None):
    """'Over the whole row' (user 2026-12-20, 1 + 3a): one worktop over obj's
    row; a row standing across at its end gets its own and both meet at the
    corner. An existing corner stays, with its joint."""
    row = [m for m in row_pl(obj) if possible(m)]
    # an existing corner of any worktop in this row
    p_old, joint = None, ""
    for m in row:
        t_old = carrier(m) or m
        p = partner(t_old) if active(t_old) else None
        if p is not None:
            p_old, joint = p, str(getattr(t_old, "WorktopCornerJoint", "") or "")
            break
    other = corner_row_pl(row)
    if other is None and p_old is not None and not any(m in row for m in group(p_old)):
        other = group(p_old)
    if other:
        return corner_set_pl([row, other], source=source, joint=joint)[0]
    return group_set_pl(row, source=source)


def seam_set(t, kind):
    """kind for the panel of t, the counterpart on the other one."""
    p = partner(t)
    t.WorktopCornerJoint = kind
    t.touch()
    if p is not None:
        p.WorktopCornerJoint = against(kind)
        p.touch()


def corner_neighbours(obj):
    """Carriers around the corner that must rebuild when obj changes."""
    t = carrier(obj) or obj
    out = []
    for o in (getattr(getattr(obj, "Document", None), "Objects", None) or []):
        if o is not t and getattr(o, "WorktopCorner", None) is not None:
            try:
                if partner(o) is t:
                    out.append(o)
            except Exception:
                pass
    return out


# Depth of a cut-out in the panel (user 2026-11-22): only the panel
# or also through the upper board of the cabinet below
UPPER_BOARDS = ("top", "rail_top_front", "rail_top_back")


def box_in_pl(t, m):
    """Outer box (x0, x1, y0, y1, z0, z1) of the whole panel of carrier t
    (including edge band) in the system of cabinet m; m = t: in its own."""
    pieces, _away = pieces_pl(t, _bottom_z(t) + float(t.Height), 0.0)
    if not pieces:
        return None
    x0 = min(s[0] for s in pieces)
    x1 = max(s[0] + s[3] for s in pieces)
    y0, yt = pieces[0][1], pieces[0][4]
    z0, d = pieces[0][2], pieces[0][5]
    dx = dy = dz = 0.0
    if m is not t:
        rel = t.Placement.inverse().multiply(m.Placement)
        dx, dy, dz = float(rel.Base.x), float(rel.Base.y), float(rel.Base.z)
    return (x0 - dx, x1 - dx, y0 - dy, y0 + yt - dy, z0 - dz, z0 + d - dz)


def _bottom_z(obj):
    import roof_slope
    return roof_slope.bottom_z(obj)


def row_pl(obj):
    """The cabinets that form a row with obj: same rotation, same
    top edge, flush at the front, side by side (at most 1 mm gap)."""
    doc = obj.Document
    all_ = [o for o in doc.Objects if type(getattr(o, "Proxy", None)).__name__ == "CabinetFeature"]
    row = [obj]
    new = True
    while new:
        new = False
        for o in all_:
            if o in row:
                continue
            dx, dy, equal = location_pl(obj, o)
            if not equal or abs(dy) > 1.0:
                continue
            for z_ in row:
                zx = location_pl(obj, z_)[0]
                if abs(dx + float(o.Width) - zx) <= 1.0 or abs(zx + float(z_.Width) - dx) <= 1.0:
                    row.append(o)
                    new = True
                    break
    return row


def check_pl(list_):
    """Error text or None: a panel only over cabinets of the same height and
    rotation (D310 b), at least one, none follows the ceiling."""
    if not list_:
        return _tr("Please select one or more cabinets.")
    for m in list_[1:]:
        if not location_pl(list_[0], m)[2]:
            return (_tr("A worktop only goes over cabinets with the same height. For other heights please use a "
                        "separate worktop.")
                    )
    for m in list_:
        if not possible(m):
            return _tr("{0} goes up to the ceiling. No worktop fits on it.").format(m.Label)
    return None


def between_pl(list_):
    """Cabinets not in list_, of the same height and rotation, that stand
    where one panel over list_ runs."""
    ref = list_[0]
    spans = [(q[:2], m) for q, m in ((location_pl(ref, m), m) for m in list_) if q[2]]
    x0, x1 = min(q[0] for q, _m in spans), max(q[0] + float(m.Width) for q, m in spans)
    y0, y1 = min(q[1] for q, _m in spans), max(q[1] + float(m.Depth) for q, m in spans)
    out = []
    for o in ref.Document.Objects:
        if o in list_ or type(getattr(o, "Proxy", None)).__name__ != "CabinetFeature":
            continue
        dx, dy, equal = location_pl(ref, o)
        if equal and min(x1, dx + float(o.Width)) - max(x0, dx) > 1.0 \
                and min(y1, dy + float(o.Depth)) - max(y0, dy) > 1.0:
            out.append(o)
    return out


def group_set_pl(list_, source=None, without=None):
    """One panel over list_: the left one carries it, the others are
    covered. Values from source (otherwise from the previous carrier or the
    first one with a panel). Only ever one panel over a cabinet (user
    2026-12-15): cabinets of the same height in between go under it too, and
    an old panel that list_ is only a part of ends at list_. without: a
    cabinet that is just being deleted, it does not go under it again."""
    list_ = list(list_) + [m for m in between_pl(list_) if possible(m) and m is not without]
    left = min(list_, key=lambda m: location_pl(list_[0], m)[0])
    last = max(list_, key=lambda m: location_pl(list_[0], m)[0])
    source = source or next((m for m in [left] + list_ if active(m)), None) or \
        next((carrier(m) for m in list_ if carrier(m) is not None), None) or left
    values = {n: getattr(source, n) for n in VALUES if hasattr(source, n)}
    from_group = group(source)
    for m in list_:
        if any(x not in list_ for x in group(m)):
            take_out_pl(m)
            if m in from_group:
                # cut out of its panel: no end panel where that one goes on
                if m is left:
                    values["EndPanelLeft"] = m.EndPanelLeft
                if m is last:
                    values["EndPanelRight"] = m.EndPanelRight
    for m in list_:
        corner_resolve(m)
        for n, w in values.items():
            setattr(m, n, w)
        if m is not left:
            m.WorktopWith = []
            m.Worktop = False
    left.WorktopWith = [m for m in list_ if m is not left]
    left.Worktop = True
    for m in list_:
        m.touch()
    return left


def join_pl(obj):
    """obj stands under the panel of others without belonging to it (put into
    a gap): it goes under that one, its own panel goes. True if so."""
    if not possible(obj) or carrier(obj) is not None:
        return False
    for t in obj.Document.Objects:
        if t is obj or type(getattr(t, "Proxy", None)).__name__ != "CabinetFeature" \
                or not active(t) or len(group(t)) < 2 or obj not in between_pl(group(t)):
            continue
        old = _extent(obj) if active(obj) else None
        group_set_pl(group(t), source=t)
        t = carrier(obj) or obj
        if old is not None:
            # its own cut-outs stay at their place
            dx, dy, _equal = location_pl(t, obj)
            x0, x1, y0, y1 = _extent(t)
            _cut_outs_shift(obj, old, (x0 - dx, x1 - dx, y0 - dy, y1 - dy))
        return True
    return False


def resolve_pl(obj):
    """Only this cabinet: obj gets its own panel. The others to the left and
    right of it keep theirs (the panel does not span over obj)."""
    take_out_pl(obj, own=True)


def take_out_pl(obj, own=False):
    """obj no longer has a worktop (own: its own one instead): the panel ends left of it and goes on
    right of it, the same for every cabinet of the row, also the carrier
    (user 2026-12-15: in the middle of a row it stayed over obj, and ticking
    again made a second one). No end panel at the new ends, a corner stays
    with its piece, cut-outs stay at their place in the room."""
    t = carrier(obj) or obj
    all_ = sorted(group(t), key=lambda m: location_pl(t, m)[0])
    i = all_.index(obj)
    left, right = all_[:i], all_[i + 1:]
    if not left and not right:
        corner_resolve(obj)
        obj.Worktop = own
        obj.touch()
        return
    x_obj = location_pl(t, obj)[0]
    p = partner(t)
    if p is not None and not vertical(t, p):
        p = None
    corner = _side_raw(t, p) if p is not None else None
    joint = str(getattr(t, "WorktopCornerJoint", "") or "")
    old = _extent(t)
    t.WorktopWith = []
    obj.Worktop = own
    if left:
        obj.EndPanelLeft = ""
    if right:
        obj.EndPanelRight = ""
    for m in left:
        m.EndPanelRight = ""
    for m in right:
        m.EndPanelLeft = ""
    for part in (left, right):
        if part:
            part[0].WorktopWith = part[1:]
            part[0].Worktop = True
    if p is not None:
        part = left if corner == "left" else right
        corner_resolve(t)
        if part:
            part[0].WorktopCorner, p.WorktopCorner = p, part[0]
            part[0].WorktopCornerJoint = joint
        p.touch()
    _cut_outs_split(t, old, [left, [obj], right], x_obj, float(obj.Width))
    for m in all_:
        m.touch()


def whole_row_pl(obj):
    """Does the worktop over obj already cover its whole row (without
    cabinets up to the ceiling, none fits there)? A cabinet alone only counts
    around a corner: there the tick is enough."""
    if not covered(obj):
        return False
    g = group(obj)
    p = partner(g[0])
    if len(g) < 2 and p is None:
        return False
    row = [m for m in row_pl(obj) if possible(m)]
    if not all(m in g for m in row):
        return False
    # a row standing across: only whole once it is part of the corner too
    other = corner_row_pl(row)
    return not other or (p is not None and all(m in group(p) for m in other))


def remove_pl(obj):
    """The whole worktop over obj goes, also around the corner (button in
    the editor, user 2026-12-15: not nine cabinets one by one)."""
    t = carrier(obj) or obj
    p = partner(t)
    for m in group(t) + (group(p) if p is not None else []):
        corner_resolve(m)
        m.WorktopWith = []
        m.Worktop = False
        m.touch()


def _extent(t):
    """(x0, x1, y0, y1) of t's panel as built (corner, end panels), in t's system."""
    pieces, _away = pieces_pl(t, 0.0, 0.0)
    return (min(q[0] for q in pieces), max(q[0] + q[3] for q in pieces),
            min(q[1] for q in pieces), max(q[1] + q[4] for q in pieces))


def _measure_from(e, old, new):
    """Cut-out e measured from the edges of new instead of old (extents in the
    same system): a = along x, b = along y (cut_out.faces_axes, lying board)."""
    for key, ref, k in (("a", "a_ref", 0), ("b", "b_ref", 2)):
        d = new[k + 1] - old[k + 1] if e.get(ref) == "max" else old[k] - new[k]
        if abs(d) > 0.05:
            e[key] = int(round(float(e.get(key) or 0) + d))


def _cut_outs_shift(obj, old, new):
    """obj's worktop cut-outs keep their place when its panel changes."""
    import json
    try:
        data = json.loads(getattr(obj, "CutOuts", "") or "[]")
    except (ValueError, TypeError):
        return
    if not isinstance(data, list):
        return
    for e in data:
        if isinstance(e, dict) and e.get("part") == "worktop":
            _measure_from(e, old, new)
    text = json.dumps(data, ensure_ascii=False)
    if data and text != obj.CutOuts:
        obj.CutOuts = text


def _cut_outs_split(t, old, parts, x_obj, width):
    """Cut-outs of t's old panel (extent old) after take_out_pl: each one goes
    to the piece it lies in and is measured from that one's edges; over obj
    it waits there until obj gets a worktop again."""
    import json
    import cut_out
    lists, before = {}, {}
    for m in [m for part in parts for m in part]:
        try:
            data = json.loads(getattr(m, "CutOuts", "") or "[]")
        except (ValueError, TypeError):
            data = []
        lists[m.Name] = data if isinstance(data, list) else []
        before[m.Name] = json.dumps(lists[m.Name], ensure_ascii=False)
    result = {name: [e for e in data if not (isinstance(e, dict) and e.get("part") == "worktop")]
              for name, data in lists.items()}
    new = []
    for part in parts:
        if not part:
            new.append(None)
            continue
        dx, dy, _equal = location_pl(t, part[0])
        x0, x1, y0, y1 = _extent(part[0])
        new.append((x0 + dx, x1 + dx, y0 + dy, y1 + dy))
    for part in parts:
        for m in part:
            for e in lists[m.Name]:
                if not (isinstance(e, dict) and e.get("part") == "worktop"):
                    continue
                a = cut_out.to_centre(e, "a")
                x = old[1] - a if e.get("a_ref") == "max" else old[0] + a
                i = 0 if x < x_obj else 2 if x > x_obj + width else 1
                if new[i] is None:
                    i = 1
                _measure_from(e, old, new[i])
                result[(m if m in parts[i] else parts[i][0]).Name].append(e)
    for m in [m for part in parts for m in part]:
        text = json.dumps(result[m.Name], ensure_ascii=False)
        if text != before[m.Name]:
            m.CutOuts = text


def board_box(t):
    """World box (x0, x1, y0, y1, z0, z1) of the whole panel of carrier t
    including edge band, from its build list; None without a panel."""
    import json
    boxes = []
    try:
        for p in json.loads(getattr(t, "BuildList", "") or "[]"):
            r = p.get("bounds") or {}
            if p.get("part_id") == "worktop" and isinstance(r.get("size"), list):
                o, m = r["o"], r["size"]
                boxes.append((o[0], o[0] + m[0], o[1], o[1] + m[1], o[2], o[2] + m[2]))
    except (ValueError, TypeError, KeyError):
        return None
    if not boxes:
        return None
    return tuple((min if k % 2 == 0 else max)(b[k] for b in boxes) for k in range(6))


def cut_outs_take_along(old, new, list_):
    """The panel has grown (old -> new, world boxes): every cut-out of the
    panel stays at its place in the room, the distance to the moved edge
    grows along (D499). list_: the cabinets of the group (the cut-outs
    are stored there). End panel cut-outs move with their end panel."""
    import json
    import cut_out
    if not old or not new:
        return
    a1, a2 = cut_out.faces_axes(new)
    for m in list_:
        try:
            data = json.loads(getattr(m, "CutOuts", "") or "[]")
        except (ValueError, TypeError):
            continue
        if not isinstance(data, list):
            continue
        changed = False
        for e in data:
            if not isinstance(e, dict) or e.get("part") != "worktop":
                continue
            for axis, key, ref in ((a1, "a", "a_ref"), (a2, "b", "b_ref")):
                lo0, hi0 = cut_out._range(old, axis)
                lo1, hi1 = cut_out._range(new, axis)
                d = (hi1 - hi0) if e.get(ref) == "max" else (lo0 - lo1)
                if abs(d) > 0.05:
                    e[key] = int(round(float(e.get(key) or 0) + d))
                    changed = True
        if changed:
            m.CutOuts = json.dumps(data, ensure_ascii=False)
            m.touch()


def connect(doc, new, reference):
    """New cabinet as a copy next to reference (D497): goes under its
    panel, the end panel moves to the new end; cut-outs of the panel stay
    at their place (D499). True if connected."""
    if not covered(reference) or new not in row_pl(reference):
        return False
    list_ = group(reference) + [new]
    if check_pl(list_):
        return False
    t_ref = carrier(reference) or reference
    old = board_box(t_ref)
    # Values (also the end panels) from the original's panel: the copy has
    # no end panels; if it lies on the left, they would otherwise be gone
    # (user 2026-11-29)
    group_set_pl(list_, source=t_ref)
    doc.recompute()
    t = carrier(new) or new
    cut_outs_take_along(old, board_box(t), group(t))
    doc.recompute()
    return True


def cuboid(obj, z):
    """(x, y, z, width, depth, thickness) of the panel in the cabinet system
    (y = 0 at the front of the cabinet, positive towards the back)."""
    v, h, l, r = overhang(obj)
    v += front_depth(obj)
    b, t = float(obj.Width), float(obj.Depth)
    return (-l, -v, z, b + l + r, t + v + h, thickness(obj))
