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


def places(doc, obj, r=None):
    """Set the placement at the wall. -> True if moved."""
    import FreeCAD
    r = r if r is not None else room.read(doc)
    i = wall(obj, r)
    if i is None or getattr(obj, "AttachedTo", None) is not None:
        return False
    x, y, grad = room.location_at_wall(r, i, float(obj.RoomDistance) + _to_corner(obj), float(obj.Depth),
                                   float(obj.Width),
                                   bool(getattr(obj, "RoomFromRight", False)),
                                   float(getattr(obj, "RoomFromWall", 0) or 0),
                                   bool(getattr(obj, "RoomTurned", False)))
    pl = FreeCAD.Placement(FreeCAD.Vector(x, y, float(obj.Placement.Base.z)),
                           FreeCAD.Rotation(FreeCAD.Vector(0, 0, 1), grad))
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


def distance_from_location(r, wall, obj):
    """Distance from the left at which the cabinet stands at wall `wall` (from
    0) closest to its current position (for the click on a wall, 4c)."""
    import roof_slope as DS
    a, u, _n = room.wall_normal(r, wall)
    pts = DS.world_floor_plan(obj)
    left, right = sides_over(obj)
    # from the corner at the wall start (not from the right) to the outer edge
    t = min((p[0] - a[0]) * u[0] + (p[1] - a[1]) * u[1] for p in pts) - _to_corner(obj, False)
    rest = room.wall_length(r, wall) - float(obj.Width) - left - right
    return max(0.0, min(round(t / 10.0) * 10.0, max(rest, 0.0)))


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
        # outside the room)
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
        except Exception as e:      # noqa: BLE001 - never disturb the GUI
            FreeCAD.Console.PrintWarning(_tr("[Room] {0} not placed at the wall: {1}").format(name, e) + "\n")
    QtCore.QTimer.singleShot(0, go)
