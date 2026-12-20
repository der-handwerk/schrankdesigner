"""
room_placement.py - place a cabinet at a wall of the room (room step 4,
user 2026-11-17, D277/D276).

Per cabinet RoomWall (0 = free, 1.. = W1..) and RoomDistance (mm from the
corner at the wall start, from inside left to the cabinet's left side).
D446 (user 2026-11-27): measured to the outer edge of what is built at the
side (filler, front filler, cover panel, worktop overhang), without scribe.
If a filler is added, the cabinet moves away from the wall; the number
stays. The cabinet stands with its back at the wall, square to it (D276:
also at a sloped wall; the gap at the side becomes a filler). The height
(z) stays, a wall cabinet keeps hanging at its height.

The placement is set explicitly like cabinet_run.move does (never from
execute()), together with the chain hanging on it. If the cabinet itself
is attached to a neighbour (AttachedTo), the chain decides its position.
If a filler (or cover panel, worktop overhang) at the end of the row would go
through the side wall, the whole row moves away from it by that much (user
2026-12-15); RoomDistance stays, without the filler the row is back.
"""

import room
import i18n

_tr = i18n.translator("room_placement")


_planned = set()
# room window open (4c): it places itself, with its room not applied yet;
# later() then doesn't wait in between
quiet = {"value": False}


def wall(obj, r=None):
    """Wall (from 0) or None (free, no room, the wall doesn't exist)."""
    w = int(getattr(obj, "RoomWall", 0) or 0)
    if w <= 0:
        return None
    r = r if r is not None else room.read(obj.Document)
    if not room.present(r) or w > room.count(r):
        return None
    return w - 1


# build list types without an own shape beside the cabinet
_WITHOUT = ("connectors", "connector_joint", "hardware_item", "cup_hinge")


def sides_over(obj):
    """(left, right): how far built parts stick out beside the cabinet, in mm
    (D446). From the build list (axis-parallel parts); the worktop only at
    its ends: left at the carrier (it is the left one), right at the right
    cabinet of the group."""
    import json
    width = float(obj.Width)
    try:
        list_ = json.loads(getattr(obj, "BuildList", "") or "[]")
    except (ValueError, TypeError):
        list_ = []
    x0, x1 = 0.0, width
    for p in list_ if isinstance(list_, list) else []:
        if not isinstance(p, dict) or p.get("type") in _WITHOUT or p.get("part_id") == "worktop":
            continue
        if p.get("shape", "board") not in ("board", "bounds"):
            continue
        r = p.get("bounds") or {}
        o, m = r.get("o"), r.get("size")
        if not (isinstance(o, (list, tuple)) and isinstance(m, (list, tuple)) and len(o) == 3 and len(m) == 3):
            continue
        if any(r.get(k) not in (None, list(v), tuple(v)) for k, v in
               (("x", (1, 0, 0)), ("y", (0, 1, 0)), ("z", (0, 0, 1)))):
            continue                        # tilted (roof slope): lies inside the cabinet
        x0, x1 = min(x0, float(o[0])), max(x1, float(o[0]) + float(m[0]))
    left, right = max(0.0, -x0), max(0.0, x1 - width)
    try:
        import worktop as AP
        if AP.covered(obj):
            _v, _h, ue_l, ue_r = AP.overhang(AP.carrier(obj) or obj)
            group = AP.group(obj)
            t = group[0]
            # overhang counts from filler/cover panel (D464)
            if obj is t:
                left = max(left, AP.side_outer(obj, "left") + ue_l)
            if obj is max(group, key=lambda k: AP.location_pl(t, k)[0] + float(k.Width)):
                right = max(right, AP.side_outer(obj, "right") + ue_r)
    except Exception:
        pass
    return left, right


def _to_corner(obj, from_right=None):
    """Overhang of the side towards the corner RoomDistance counts from: left,
    from the right the right one; turned (front to the wall) the other way."""
    if from_right is None:
        from_right = bool(getattr(obj, "RoomFromRight", False))
    left, right = sides_over(obj)
    return left if bool(getattr(obj, "RoomTurned", False)) == from_right else right


def root(obj):
    """The first cabinet of the chain obj hangs on (obj itself if free)."""
    seen = set()
    while getattr(obj, "AttachedTo", None) is not None and obj.Name not in seen:
        seen.add(obj.Name)
        obj = obj.AttachedTo
    return obj


def _chain(doc, obj):
    """obj and everything that hangs on it."""
    out = [obj]
    for o in out:                       # grows while it runs
        out += [k for k in doc.Objects if getattr(k, "AttachedTo", None) is o and k not in out]
    return out


def _side_wall(r, i, end):
    """Is there a wall to run into at the end (1) or start (-1) of wall i?
    Not at an open wall and not at a corner that goes outwards."""
    j = (i + end) % room.count(r)
    if room.is_open(r, j):
        return False
    _a, _u, n = room.wall_normal(r, i)
    _b, v, _m = room.wall_normal(r, j)
    return (v[0] * n[0] + v[1] * n[1]) * end > 1e-6


def _row_shift(doc, obj, r, i, pl):
    """(mm, cabinet): how far the row of obj has to move along wall i so that
    what is built beside its last cabinet does not go through the side wall;
    obj itself stands at pl. (0, None) if it fits, if a cabinet itself is
    beyond the wall or if there is no room on the other side."""
    import FreeCAD
    a, u, _n = room.wall_normal(r, i)
    length = room.wall_length(r, i)
    to_new = pl.multiply(obj.Placement.inverse())
    low = high = None                   # (outer edge, cabinet edge, cabinet)
    for k in _chain(doc, obj):
        if not hasattr(k, "Width"):
            continue
        at = to_new.multiply(k.Placement)
        ex = at.Rotation.multVec(FreeCAD.Vector(1, 0, 0))
        along = ex.x * u[0] + ex.y * u[1]
        if abs(abs(along) - 1.0) > 1e-4:
            continue                    # around a corner: another wall
        s = (at.Base.x - a[0]) * u[0] + (at.Base.y - a[1]) * u[1]
        left, right = sides_over(k)
        w = float(k.Width)
        body = sorted((s, s + along * w))
        outer = sorted((s - along * left, s + along * (w + right)))
        if low is None or outer[0] < low[0]:
            low = (outer[0], body[0], k)
        if high is None or outer[1] > high[0]:
            high = (outer[1], body[1], k)
    if low is None:
        return 0.0, None
    over_l = -low[0] if low[1] > -0.5 and _side_wall(r, i, -1) else 0.0
    over_r = high[0] - length if high[1] < length + 0.5 and _side_wall(r, i, 1) else 0.0
    if over_l > 0.05 and length - high[0] >= over_l - 0.05:
        return round(over_l, 2), low[2]
    if over_r > 0.05 and low[0] >= over_r - 0.05:
        return -round(over_r, 2), high[2]
    return 0.0, None


def _placement(obj, r, i):
    """Where obj stands at wall i by its own fields."""
    import FreeCAD
    x, y, grad = room.location_at_wall(r, i, float(obj.RoomDistance) + _to_corner(obj), float(obj.Depth),
                                   float(obj.Width),
                                   bool(getattr(obj, "RoomFromRight", False)),
                                   float(getattr(obj, "RoomFromWall", 0) or 0),
                                   bool(getattr(obj, "RoomTurned", False)))
    return FreeCAD.Placement(FreeCAD.Vector(x, y, float(obj.Placement.Base.z)),
                             FreeCAD.Rotation(FreeCAD.Vector(0, 0, 1), grad))


def row_shift(obj, r=None):
    """(mm >= 0, cabinet) the row of obj stands further from the side wall than
    RoomDistance says (for the note in the editor)."""
    r = r if r is not None else room.read(obj.Document)
    i = wall(obj, r)
    if i is None or getattr(obj, "AttachedTo", None) is not None:
        return 0.0, None
    mm, k = _row_shift(obj.Document, obj, r, i, _placement(obj, r, i))
    return abs(mm), k


def places(doc, obj, r=None):
    """Set the placement at the wall. -> True if moved."""
    import FreeCAD
    r = r if r is not None else room.read(doc)
    i = wall(obj, r)
    if i is None or getattr(obj, "AttachedTo", None) is not None:
        return False
    pl = _placement(obj, r, i)
    mm, _k = _row_shift(doc, obj, r, i, pl)
    if mm:
        _a, u, _n = room.wall_normal(r, i)
        pl.Base = pl.Base + FreeCAD.Vector(u[0] * mm, u[1] * mm, 0)
    if obj.Placement.isSame(pl, 1e-3):
        return False
    import cabinet_run as KF
    import child_objects as KO
    KF._sync_active["value"] = True
    try:
        KO.place_cabinet_complete(doc, obj, pl)
        KF.apply_chain_from(doc, obj)
    finally:
        KF._sync_active["value"] = False
    return True


def space_beside(obj, side, r=None):
    """mm between the side ("left"/"right") of obj and the next wall of the room
    there, over its depth. None: no wall there, no room, or obj is not in it."""
    import FreeCAD
    r = r if r is not None else room.read(obj.Document)
    if not room.present(r):
        return None
    m = obj.Placement.multVec(FreeCAD.Vector(float(obj.Width) / 2.0, float(obj.Depth) / 2.0, 0))
    if not room.inner(r, m.x, m.y):
        return None
    space = _wall_ahead(obj, side, r, -1.0)
    return None if space is None else max(0.0, space)


def _wall_ahead(obj, side, r, start):
    """mm from the side of obj to the nearest wall in this direction over its
    depth (negative: the wall is inside the cabinet), looking from `start`
    (mm from the side, negative: inside the cabinet). None: no wall."""
    import FreeCAD
    w, t = float(obj.Width), float(obj.Depth)
    inverse = obj.Placement.inverse()
    pts = []
    for x, y in room.corners(r):
        p = inverse.multVec(FreeCAD.Vector(x, y, 0))
        pts.append((p.x - w if side == "right" else -p.x, p.y))
    y0, y1 = min(20.0, t / 4.0), t - min(20.0, t / 4.0)     # the wall behind doesn't count
    space = None
    for i, (xa, ya) in enumerate(pts):
        if room.is_open(r, i):
            continue
        xb, yb = pts[(i + 1) % len(pts)]
        if max(ya, yb) <= y0 or min(ya, yb) >= y1:
            continue
        at = [xa + (xb - xa) * (min(max(y, y0), y1) - ya) / (yb - ya) if abs(yb - ya) > 1e-6 else x
              for x, y in ((xa, ya), (xb, yb))]
        if max(at) < start:
            continue                        # on the other side of the cabinet
        space = min(min(at), space if space is not None else float("inf"))
    return space


def through_wall(obj, r=None):
    """(mm, cabinet): how far a cabinet of the row of obj goes through a wall of
    the room, the one that does most; (0, None) if none does (for the note in
    the editor, user 2026-12-16)."""
    import FreeCAD
    r = r if r is not None else room.read(obj.Document)
    if not room.present(r):
        return 0.0, None
    worst = (0.0, None)
    for k in _chain(obj.Document, root(obj)):
        if not hasattr(k, "Width"):
            continue
        w, t = float(k.Width), float(k.Depth)
        for side, over in zip(("left", "right"), sides_over(k)):
            # seen from the other end, which has to stand in the room
            m = k.Placement.multVec(FreeCAD.Vector(5.0 if side == "right" else w - 5.0, t / 2.0, 0))
            if not room.inner(r, m.x, m.y):
                continue
            space = _wall_ahead(k, side, r, -(w - 5.0))
            if space is not None and over - space > max(0.5, worst[0]):
                worst = (round(over - space, 1), k)
    return worst


# narrower than this is no place for a cabinet
MIN_SPACE = 150.0


def sides_at_wall(target, mounting_kind, new=None):
    """Sides of `target` where a cabinet beside it would go through a wall of the
    room (user 2026-12-16). A new one gets narrower down to MIN_SPACE, an
    existing one (`new`) must fit. With a filler on the side the next cabinet
    goes around the corner: free."""
    import cabinet_run as KF
    r = room.read(target.Document)
    if not room.present(r):
        return set()
    out = set()
    new_run = mounting_kind != getattr(target, "AttachMounting", "floor")
    for side in ("left", "right"):
        if new is not None:
            corner = KF._corner_data(new, target, side)[0]
            need = float(new.Width) + sides_over(new)[side == "right"]
        else:
            corner = KF._filler_data(target, side)[1] in ("filler", "front_filler") and not new_run
            need = MIN_SPACE
        space = None if corner else space_beside(target, side, r)
        if space is not None and space < need - 0.5:
            out.add(side)
    return out


def narrow_to_wall(new, target, side):
    """A new cabinet beside `target` is at most as wide as the space up to the
    wall. -> True if changed."""
    import cabinet_run as KF
    if side not in ("left", "right") or KF._corner_data(new, target, side)[0]:
        return False
    space = space_beside(target, side)
    if space is None:
        return False
    width = space - sides_over(new)[side == "right"]
    if width >= float(new.Width) - 0.05 or width < 1.0:
        return False
    new.Width = round(width, 1)
    return True


def distance_from_location(r, wall, obj, step=10.0):
    """Distance from the left at which the cabinet stands at wall `wall` (from
    0) closest to its current position (for the click on a wall, 4c);
    rounded to `step` mm (0: exact)."""
    import roof_slope as DS
    a, u, _n = room.wall_normal(r, wall)
    pts = DS.world_floor_plan(obj)
    left, right = sides_over(obj)
    # from the corner at the wall start (not from the right) to the outer edge
    t = min((p[0] - a[0]) * u[0] + (p[1] - a[1]) * u[1] for p in pts) - _to_corner(obj, False)
    rest = room.wall_length(r, wall) - float(obj.Width) - left - right
    if step:
        t = round(t / step) * step
    return max(0.0, min(t, max(rest, 0.0)))


def outer_world_rect(obj):
    """(xmin, xmax, ymin, ymax) of the floor plan in world with what is built
    at the sides (filler, cover panel, worktop overhang, D446)."""
    import FreeCAD
    import roof_slope as DS
    pl = DS._placement(obj)
    left, right = sides_over(obj)
    pts = [pl.multVec(FreeCAD.Vector(x, y, 0)) for x in (-left, float(obj.Width) + right)
           for y in (0.0, float(obj.Depth))]
    return (min(p.x for p in pts), max(p.x for p in pts), min(p.y for p in pts), max(p.y for p in pts))


def at_wall_first(doc, r):
    """First room (user 2026-12-18): every free cabinet whose back stands
    against a wall is placed at that wall, so the room rules apply from now
    on (a filler added later moves the row off the side wall). Cabinets
    attached to a neighbour follow their chain. -> names placed."""
    import FreeCAD
    import roof_slope as DS
    done = []
    for o in list(getattr(doc, "Objects", [])):
        if not hasattr(o, "RoomWall") or int(o.RoomWall or 0) > 0 or getattr(o, "AttachedTo", None) is not None:
            continue
        pl = DS._placement(o)
        ex = pl.Rotation.multVec(FreeCAD.Vector(1, 0, 0))
        back = [pl.multVec(FreeCAD.Vector(x, float(o.Depth), 0)) for x in (0.0, float(o.Width))]
        for i in range(room.count(r)):
            if room.is_open(r, i):
                continue
            a, u, n = room.wall_normal(r, i)
            if ex.x * u[0] + ex.y * u[1] < 1.0 - 1e-4:
                continue                # not along this wall (or turned)
            if any(abs((p.x - a[0]) * n[0] + (p.y - a[1]) * n[1]) > 1.0 for p in back):
                continue                # back not against it
            left, right = sides_over(o)
            t = min((p.x - a[0]) * u[0] + (p.y - a[1]) * u[1] for p in back) - left
            if t < -0.5 or t + float(o.Width) + left + right > room.wall_length(r, i) + 0.5:
                continue                # beyond the wall's ends
            o.RoomWall = i + 1
            o.RoomFromRight = False
            o.RoomFromWall = 0.0
            o.RoomDistance = round(max(0.0, t), 2)
            done.append(o.Name)
            break
    return done


def _into_the_room(doc, obj, r):
    """obj stands free in the middle of the room, if it is outside of it."""
    import FreeCAD
    import child_objects as KO
    half = FreeCAD.Vector(float(obj.Width) / 2.0, float(obj.Depth) / 2.0, 0)
    m = obj.Placement.multVec(half)
    if room.inner(r, m.x, m.y):
        return
    p = room.corners(r)
    spots = [((min(q[0] for q in p) + max(q[0] for q in p)) / 2.0,
              (min(q[1] for q in p) + max(q[1] for q in p)) / 2.0)]
    for i in range(room.count(r)):          # the middle of an L can be outside
        a, u, n = room.wall_normal(r, i)
        h = room.wall_length(r, i) / 2.0
        spots.append((a[0] + u[0] * h + n[0] * 800.0, a[1] + u[1] * h + n[1] * 800.0))
    spot = next((q for q in spots if room.inner(r, *q)), None)
    if spot is not None:
        KO.place_cabinet_complete(doc, obj, FreeCAD.Placement(
            FreeCAD.Vector(spot[0] - half.x, spot[1] - half.y, obj.Placement.Base.z), FreeCAD.Rotation()))


def at_the_back_panel(doc, obj):
    """New cabinet in a file with a room (4e, D293 a): at the back wall, right of
    the last cabinet there (else into the corner). -> True if placed."""
    r = room.read(doc)
    if not room.present(r) or getattr(obj, "AttachedTo", None) is not None:
        return False
    back = next((i for i in range(room.count(r)) if room.wall_side(r, i) == "back"), 0)
    L = room.wall_length(r, back)
    right = 0.0
    for o in getattr(doc, "Objects", []):
        if o is obj or wall(o, r) != back or float(getattr(o, "RoomFromWall", 0) or 0) > 0:
            continue
        # RoomDistance counts to the outer edge (D446)
        if bool(getattr(o, "RoomFromRight", False)):
            edge = L - float(o.RoomDistance)
        else:
            edge = float(o.RoomDistance) + float(o.Width) + sum(sides_over(o))
        right = max(right, edge)
    if right + float(obj.Width) + sum(sides_over(obj)) > L + 0.5:
        # wall full: don't place behind the corner (user 2026-11-19: cabinet stood
        # outside the room), but free in the room (user 2026-12-16)
        _into_the_room(doc, obj, r)
        return False
    obj.RoomWall = back + 1
    obj.RoomDistance = right
    obj.RoomFromRight = False
    places(doc, obj, r)
    return True


def all_places(doc):
    """After a room change: place every cabinet at its wall again."""
    r = room.read(doc)
    for o in list(getattr(doc, "Objects", [])):
        if hasattr(o, "RoomWall") and int(o.RoomWall or 0) > 0:
            places(doc, o, r)


def later(obj):
    """From onChanged: place only after the running change (like
    cabinet_run.react_on_change, otherwise the next recompute resets the
    position)."""
    import FreeCAD
    doc = obj.Document
    # per file + name: two open files often both have "Korpus"
    key = (getattr(doc, "Name", ""), obj.Name)
    if not FreeCAD.GuiUp or key in _planned:
        return
    try:
        from PySide2 import QtCore
    except ImportError:
        from PySide6 import QtCore
    _planned.add(key)

    def go():
        import cabinet_run as KF
        if KF._sync_active["value"]:
            # a row is being moved right now (the recompute in it handles
            # events): half of it still stands at the old place, so wait
            QtCore.QTimer.singleShot(50, go)
            return
        _planned.discard(key)
        if quiet["value"]:
            return
        try:
            name = obj.Label
            doc.Name
        except ReferenceError:
            return                  # file or cabinet closed in the meantime
        try:
            if places(doc, obj):
                doc.recompute()
            # onto a step or down from it (user 2026-12-20)
            import room_floor
            if room_floor.follow(doc):
                doc.recompute()
        except Exception as e:      # noqa: BLE001 - never disturb the GUI
            FreeCAD.Console.PrintWarning(_tr("[Room] {0} not placed at the wall: {1}").format(name, e) + "\n")
    QtCore.QTimer.singleShot(0, go)
