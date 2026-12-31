"""
filler_builder.py - fillers (filler strips) left, right and/or top.

Construction:
  - flush with the cabinet front (y = 0)
  - thickness = depth in Y (material thickness, e.g. 19 mm)
  - width = visible width from the front (e.g. 30 mm)
  - left/right: full cabinet height
  - top: width = cabinet width + width of the active side fillers

Corner allowance (2026-09-28, user suggestion): at a corner found through
the cabinet chain the two fillers (this cabinet and its attached
neighbour) touch in one point only - a small rectangular hole of size
(thickness_A × thickness_B) stays open right at the outer corner (derived
and checked against real boolean shapes, see cabinet_run.py). Fix:
cabinet_run sets FillerCornerAllowanceLeft/Right to the neighbour's
THICKNESS automatically - here simply added to the normal FillerWidth
before the box is built (grows OUTWARDS, the inner edge towards the
cabinet stays). 0 (default, no corner) changes nothing.
"""

import FreeCAD
import Part

import edge_band
import fillers
import side_length
import i18n

_tr = i18n.translator("filler_builder")


def _box(x, y, z, w, d, h):
    shape = Part.makeBox(w, d, h)
    shape.Placement = FreeCAD.Placement(
        FreeCAD.Vector(x, y, z),
        FreeCAD.Rotation()
    )
    return shape


def _compute_bottom_z(obj):
    plinth = obj.PlinthKind
    if plinth == "plinth_front":
        return float(obj.PlinthHeight)
    elif plinth == "feet":
        return float(obj.FootHeight)
    return 0.0


def build_filler_shapes(obj):
    """Returns (shapes, parts_list). Empty if no filler is active.
    Only the places with kind "filler" (see fillers.py, D21)."""
    left  = fillers.at(obj, "left",  "filler")
    right = fillers.at(obj, "right", "filler")
    top   = fillers.at(obj, "top",   "filler")

    if not left and not right and not top:
        return [], []

    b       = float(obj.Width)
    h       = float(obj.Height)
    pb      = float(obj.FillerWidth)
    ps      = float(obj.FillerThickness)
    pb_l    = pb + float(obj.FillerCornerAllowanceLeft)
    pb_r    = pb + float(obj.FillerCornerAllowanceRight)
    bottom_z = _compute_bottom_z(obj)

    shapes = []
    parts  = []

    # edge band per the Material page row "Fillers" (row_edges.py, M7/M9):
    # core + bands = the filler's size
    import row_edges
    ctx = row_edges.context(obj)

    def add(part_id, box, label):
        # the top piece over the whole row (row_pieces.py, user 2026-12-29)
        import row_pieces
        boxes = row_pieces.pieces(obj, part_id, box) if part_id in row_pieces.TICK else [(box, ())]
        for piece, bare in boxes:
            for bx, p in row_edges.build(part_id, piece, label, "filler", ctx, bare=bare):
                shapes.append(_box(*bx))
                parts.append(p)

    if left:
        # L=height, B=filler width, D=filler thickness
        add("filler_left", (-pb_l, 0, bottom_z, pb_l, ps, h), _tr("Filler left"))

    if right:
        add("filler_right", (b, 0, bottom_z, pb_r, ps, h), _tr("Filler right"))

    if top:
        x_start = -pb_l if left  else 0
        x_end   = b + pb_r if right else b
        # sides with a scribe at the top: the filler sits between them
        x_start, x_end = side_length.x_between_sides(
            obj, x_start, x_end, lambda side: side_length.extension(obj, side)[1] > 0)
        top_b  = x_end - x_start
        # L=width, B=filler width, D=filler thickness
        add("filler_top", (x_start, 0, bottom_z + h, top_b, ps, pb), _tr("Filler top"))

    return shapes, parts
