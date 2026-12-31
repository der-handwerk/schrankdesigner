"""
plinth_builder.py - builds the plinth front or plastic feet.

Plinth front: one front panel, full width, thickness = cabinet thickness.
Plus a panel per side (D301 a, user 2026-11-20: at the end of a row) and at
the back (free-standing cabinet). The front runs through, the side panel
sits behind it (D302 a); the back spans the whole width, the side panels
end in front of it (D306 b). Each side has its own setback, new 0 (D307).
Plastic feet: cylinders at 4 corners, 2 more in the middle if b > 800 mm.
"""

import FreeCAD
import Part

import edge_band
import fillers
import side_length
import i18n

_tr = i18n.translator("plinth_builder")


_INDENT = 20   # feet - fixed inset


def _box(x, y, z, w, d, h):
    shape = Part.makeBox(w, d, h)
    shape.Placement = FreeCAD.Placement(
        FreeCAD.Vector(x, y, z),
        FreeCAD.Rotation()
    )
    return shape


SIDES = ("left", "right", "back")
SIDE_PROP = {"left": "PlinthLeft", "right": "PlinthRight", "back": "PlinthBack"}
def front_y(obj):
    """Front face of the plinth panel (y, cabinet front edge = 0, forward is
    negative): its setback, or flush with the face of the fronts (D112 c,
    user 2026-12-07). The same rule as the outer side (user 2026-12-16): the
    fronts you see in the row, without any flush with the carcass."""
    if getattr(obj, "PlinthFlushFronts", False):
        import worktop
        return worktop.outer_side_front(obj)
    return min(float(obj.PlinthSetback), setback_max(lambda p: getattr(obj, p, 0)))


SETBACK_PROP = {"left": "PlinthSetbackLeft", "right": "PlinthSetbackRight", "back": "PlinthSetbackBack"}


def setback_max(get):
    """How far back the plinth front can stand: up to the back of the cabinet, or
    in front of the plinth panel at the back. get(property) -> value."""
    s = float(get("CabinetThickness") or 0)
    room = float(get("Depth") or 0) - s
    if get(SIDE_PROP["back"]):
        room -= s + max(0.0, float(get(SETBACK_PROP["back"]) or 0))
    return max(0.0, room)


def setback(obj, side):
    try:
        return max(0.0, float(getattr(obj, SETBACK_PROP[side], 0) or 0))
    except (TypeError, ValueError):
        return 0.0


def sideways(obj, side):
    """Side panel left/right? Not if the side goes down to the floor (then
    nothing is open there)."""
    if str(obj.PlinthKind) != "plinth_front":
        return False
    if not bool(getattr(obj, SIDE_PROP[side], False)):
        return False
    if side == "back":
        return True
    return side_length.extension(obj, side)[0] <= 0


CORNER_ALLOWANCE_PROP = {"left": "PlinthCornerAllowanceLeft", "right": "PlinthCornerAllowanceRight"}


def width_outer(obj, pos):
    """How far the plinth front goes beyond the side at pos for the filler
    or front filler there (each side its own kind, D21)."""
    t = fillers.typ(obj, pos)
    if t == "filler":
        return float(obj.FillerWidth)
    if t == "front_filler":
        return float(obj.FillerWidth) - float(obj.FillerOverlap)
    return 0.0


def corner_allowance(obj, pos):
    try:
        return max(0.0, float(getattr(obj, CORNER_ALLOWANCE_PROP[pos], 0.0) or 0.0))
    except (TypeError, ValueError):
        return 0.0


def build_plinth_shapes(obj):
    """
    Returns (shapes, parts_list).
    With PlinthKind == "none" or a plinth of height 0 -> ([], [])
    """
    if obj.PlinthKind == "none" or (obj.PlinthKind == "plinth_front" and float(obj.PlinthHeight) <= 0):
        return [], []

    b = float(obj.Width)
    t = float(obj.Depth)
    s = float(obj.CabinetThickness)
    e = _INDENT

    shapes = []
    parts  = []

    # ── Plinth front ──────────────────────────────────────────────────
    if obj.PlinthKind == "plinth_front":
        sh  = float(obj.PlinthHeight)
        rs  = front_y(obj)

        # widen by filler/front filler if needed - each side its own kind (D21)
        x_start = -width_outer(obj, "left")
        x_end   = b + width_outer(obj, "right")
        # around an attached corner: up to the other plinth (user 2026-12-20,
        # the attached cabinet runs through), see cabinet_run
        x_start -= corner_allowance(obj, "left")
        x_end += corner_allowance(obj, "right")

        # sides "down to the floor" / with a scribe at the bottom: the front sits
        # between them
        x_start, x_end = side_length.x_between_sides(
            obj, x_start, x_end, lambda side: side_length.extension(obj, side)[0] > 0)
        left, right, back = (sideways(obj, x) for x in SIDES)
        rl, rr, rh = (setback(obj, x) for x in SIDES)
        # side panel: the front ends at its outer edge (D302 a)
        if left:
            x_start = rl
        if right:
            x_end = b - rr
        panel_b = x_end - x_start
        # plinth front: L=width, B=height, D=thickness; edge band per the
        # Material page row "Plinth" (row_edges.py, M7/M9: the bottom edge
        # against water on the floor)
        import row_edges
        # over the whole row in one piece (row_pieces.py, user 2026-12-29)
        import row_pieces
        for piece, bare in row_pieces.pieces(obj, "plinth_front", (x_start, rs, 0, panel_b, s, sh)):
            for bx, p in row_edges.build("plinth_front", piece, _tr("Plinth panel"),
                                         "plinth", row_edges.context(obj), bare=bare):
                shapes.append(_box(*bx))
                parts.append(p)

        def _panel(label, tid, x, y, w, d):
            if w <= 0 or d <= 0:
                return
            shapes.append(_box(x, y, 0, w, d, sh))
            parts.append({"label": label, "type": "plinth", "part_id": tid,
                          "l": round(max(w, d), 1), "b": round(sh, 1), "d": round(min(w, d), 1),
                          "bounds": edge_band.axis_parallel_frame(x, y, 0, w, d, sh),
                          "shape": "board"})

        # back over the whole width (D306 b): outside the side panels, else at
        # the cabinet sides (between sides "down to the floor")
        y_h = t - rh - s
        if back:
            xh0, xh1 = side_length.x_between_sides(
                obj, rl if left else 0.0, b - rr if right else b,
                lambda side: side_length.extension(obj, side)[0] > 0)
            _panel(_tr("Plinth panel back"), "plinth_back", xh0, y_h, xh1 - xh0, s)
        # side: behind the front up to the back of the cabinet, or up to the
        # back panel
        y_end = y_h if back else t
        for at, side, label, x in ((left, "left", _tr("Plinth panel left"), rl),
                                   (right, "right", _tr("Plinth panel right"), b - rr - s)):
            if at:
                _panel(label, "plinth_" + side, x, rs + s, s, y_end - (rs + s))

    # ── Plastic feet ──────────────────────────────────────────────────
    elif obj.PlinthKind == "feet":
        fh = float(obj.FootHeight)
        fd = float(obj.FootDiameter)
        r  = fd / 2

        positions = [
            (e + r,       e + r,       _tr("Foot front left")),
            (b - e - r,   e + r,       _tr("Foot front right")),
            (e + r,       t - e - r,   _tr("Foot back left")),
            (b - e - r,   t - e - r,   _tr("Foot back right")),
        ]
        if b > 800:
            positions.append((b / 2, e + r,     _tr("Foot front middle")))
            positions.append((b / 2, t - e - r, _tr("Foot back middle")))

        for (fx, fy, label) in positions:
            cyl = Part.makeCylinder(r, fh)
            cyl.Placement = FreeCAD.Placement(
                FreeCAD.Vector(fx, fy, 0),
                FreeCAD.Rotation()
            )
            shapes.append(cyl)
            # All feet share ONE part_id (user wish 2026-09-28: not 6 single child
            # objects but one group "all feet") - _update_structure_parts merges equal
            # part_ids into one compound child object; the build list still lists
            # each foot on its own (own dict).
            parts.append({"label": label, "type": "plinth", "part_id": "plinth_feet",
                          "l": round(fh, 1), "b": round(fd, 1), "d": round(fd, 1),
                          "bounds": edge_band.axis_parallel_frame(fx, fy, 0),
                          "shape": "cylinder"})

    return shapes, parts
