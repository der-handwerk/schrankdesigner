"""
side_length.py - ONE formula for longer cabinet sides (UI/UX point 1,
user 2026-11-08).

Bottom: "down to the floor" (follows the plinth) plus a scribe in mm.
Top:    only a scribe in mm (how much longer the side gets).

If the bottom/top panel runs through at this corner (corner joint
"bottom through"), it lies under or over the side - there is no extension
there (the side would stick through the panel).

Also: overhang for top/bottom panel (panel_overhang) and the note when a
part runs into a door (door_collisions).

Deliberately without FreeCAD/Part import: geometry_builder, plinth_builder,
filler_builder, connectors and the editor read the same formula.
"""

import part_names
import i18n

_tr = i18n.translator("side_length")

SIDES = {"left": "LeftSide", "right": "RightSide"}
# corner joint id -> its cabinet property
CORNER_JOINT = {"corner_top_left": "CornerJointTopLeft", "corner_top_right": "CornerJointTopRight",
                "corner_bottom_left": "CornerJointBottomLeft", "corner_bottom_right": "CornerJointBottomRight"}


def plinth_height(obj):
    typ = str(obj.PlinthKind)
    if typ == "plinth_front":
        return float(obj.PlinthHeight or 0)
    if typ == "feet":
        return float(obj.FootHeight or 0)
    return 0.0


def bottom_runs_through(obj, side, top):
    """True if the top/bottom panel runs through at this corner."""
    part = "Top" if top else "Bottom"
    if str(getattr(obj, f"{part}Kind", "board")) == "none":
        return False
    corner = CORNER_JOINT[f"corner_{'top' if top else 'bottom'}_{side}"]
    return str(getattr(obj, corner, "side_through")) != "side_through"


def side_built(obj, side):
    return str(getattr(obj, f"{SIDES[side]}Kind", "board")) == "board"


def extension(obj, side):
    """(bottom_mm, top_mm) by which the side gets longer than the cabinet."""
    if not side_built(obj, side):
        return 0.0, 0.0
    p = SIDES[side]
    bottom = top = 0.0
    if not bottom_runs_through(obj, side, top=False):
        if bool(getattr(obj, f"{p}ToFloor", False)):
            bottom += plinth_height(obj)
        bottom += max(0.0, float(getattr(obj, f"{p}ScribeBottom", 0) or 0))
    if not bottom_runs_through(obj, side, top=True):
        top = max(0.0, float(getattr(obj, f"{p}ScribeTop", 0) or 0))
    return bottom, top


def x_between_sides(obj, x_start, x_end, reaches):
    """Shortens a strip (plinth front, top filler) to the range between the
    sides that reach into it. `reaches(side)` tells whether the extended side
    hits the strip."""
    b = float(obj.Width or 0)
    s = float(obj.CabinetThickness or 19)
    if reaches("left"):
        x_start = max(x_start, float(obj.LeftSideThickness or s))
    if reaches("right"):
        x_end = min(x_end, b - float(obj.RightSideThickness or s))
    return x_start, x_end


def bottom_overhang(obj, top):
    """(left, right, front) in mm for the top/bottom panel (kind board).
    Left/right only if the panel runs through at this corner - otherwise it
    sits between the sides. Front always."""
    part = "Top" if top else "Bottom"
    corner = "corner_top_" if top else "corner_bottom_"

    def value(name, corner_name=None):
        if corner_name is not None and str(getattr(obj, corner_name, "side_through")) == "side_through":
            return 0.0
        return max(0.0, float(getattr(obj, name, 0) or 0))

    return (value(f"{part}OverhangLeft", CORNER_JOINT[corner + "left"]),
            value(f"{part}OverhangRight", CORNER_JOINT[corner + "right"]),
            value(f"{part}OverhangFront"))


# parts whose extension/overhang can run into a door
_CHECK_PARTS = ("side_left", "side_right", "bottom", "top")


def _aabb(p):
    r = p.get("bounds") or {}
    o, m = r.get("o"), r.get("size")
    if not o or not m:
        return None
    return [(o[i], o[i] + m[i]) for i in range(3)]


def door_collisions(parts, tolerance=0.05):
    """Cabinet parts (sides, bottom, top incl. edge band) that cut into a door
    or drawer front. Returns short note texts, once per part and front.
    Only a note, blocks nothing."""
    fronts = [(p, _aabb(p)) for p in parts if p.get("type") == "door"]
    fronts = [(p, a) for p, a in fronts if a is not None]
    seen, notes = set(), []
    for p in parts:
        tid = p.get("part_id")
        if tid not in _CHECK_PARTS:
            continue
        a = _aabb(p)
        if a is None:
            continue
        for f, fa in fronts:
            if all(min(a[i][1], fa[i][1]) - max(a[i][0], fa[i][0]) > tolerance for i in range(3)):
                key = (tid, f.get("front_id"), f.get("label"))
                if key not in seen:
                    seen.add(key)
                    notes.append(_tr("{0} touches {1}.").format(part_names.name(tid), f.get('label', 'Front')))
    return notes
