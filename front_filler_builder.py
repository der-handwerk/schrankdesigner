"""
front_filler_builder.py - front fillers left, right and/or top.

Construction:
  Sits IN FRONT of the cabinet, flush with the door front.
  Same logic as the normal filler, but at the Y of the door front.

  Overlap = how much rests on the cabinet (e.g. 8 mm):
    left:  8 mm on the left side,  the rest (width-8) beside the cabinet to the left
    right: 8 mm on the right side, the rest (width-8) beside the cabinet to the right
    top:   width = cabinet width + the side front filler parts if any

  Y: front edge = door front  ->  y = -(DoorSetback + DoorThickness)
  Depth (thickness) in Y, from the door front backwards.

Corner allowance (2026-09-28, see filler_builder.py for the simpler filler
version of the same fix): at a chain corner two front fillers also touch
in one point only - derived and checked against real shapes (see
cabinet_run.py), a hole of size (predecessor depth x new depth) stays,
where "depth" here is DoorSetback+DoorThickness (NOT FillerThickness - the
front filler doesn't use it). cabinet_run sets
FillerCornerAllowanceLeft/Right ONLY if both cabinets have the same depth
(otherwise a single box allowance could no longer be derived without
overlap, see the comment there) - here simply added to the normal
FillerWidth, like for the filler.
"""

import FreeCAD
import Part

import edge_band
import fillers
import i18n

_tr = i18n.translator("front_filler_builder")


def _compute_bottom_z(obj):
    plinth = obj.PlinthKind
    if plinth == "plinth_front":
        return float(obj.PlinthHeight)
    elif plinth == "feet":
        return float(obj.FootHeight)
    return 0.0


def _box(x, y, z, w, d, h):
    shape = Part.makeBox(w, d, h)
    shape.Placement = FreeCAD.Placement(
        FreeCAD.Vector(x, y, z),
        FreeCAD.Rotation()
    )
    return shape


def build_front_filler_shapes(obj):
    """Returns (shapes, parts_list). Empty if no front filler is active.
    Only the places with kind "front_filler" (see fillers.py, D21)."""
    left  = fillers.at(obj, "left",  "front_filler")
    right = fillers.at(obj, "right", "front_filler")
    top   = fillers.at(obj, "top",   "front_filler")

    if not left and not right and not top:
        return [], []

    b        = float(obj.Width)
    h        = float(obj.Height)
    T        = float(obj.DoorThickness)
    rear    = float(obj.DoorSetback)
    fpl_b    = float(obj.FillerWidth)
    overlap = float(obj.FillerOverlap)
    allowance_l = float(obj.FillerCornerAllowanceLeft)
    allowance_r = float(obj.FillerCornerAllowanceRight)
    fpl_b_l  = fpl_b + allowance_l
    fpl_b_r  = fpl_b + allowance_r
    bottom_z  = _compute_bottom_z(obj)

    # the front filler lies on the cabinet front edge (y=0) up to the door front -> thickness = setback + T
    fpl_s = rear + T
    y0    = -(rear + T)

    # outer size beside the cabinet = width minus overlap
    outer_l = fpl_b_l - overlap
    outer_r = fpl_b_r - overlap

    shapes = []
    parts  = []

    # side front fillers end shorter by the overlap if top is active (top rests there)
    side_h = h - overlap if top else h

    if left:
        x0 = -outer_l
        shapes.append(_box(x0, y0, bottom_z,  fpl_b_l, fpl_s, side_h))
        # L=height, B=front filler width, D=front filler thickness
        parts.append({"label": _tr("Front filler left"), "type": "filler", "part_id": "front_filler_left",
                      "l": round(side_h, 1), "b": round(fpl_b_l, 1), "d": round(fpl_s, 1),
                      "bounds": edge_band.axis_parallel_frame(x0, y0, bottom_z, fpl_b_l, fpl_s, side_h),
                      "shape": "board"})

    if right:
        x0 = b - overlap
        shapes.append(_box(x0, y0, bottom_z,  fpl_b_r, fpl_s, side_h))
        parts.append({"label": _tr("Front filler right"), "type": "filler", "part_id": "front_filler_right",
                      "l": round(side_h, 1), "b": round(fpl_b_r, 1), "d": round(fpl_s, 1),
                      "bounds": edge_band.axis_parallel_frame(x0, y0, bottom_z, fpl_b_r, fpl_s, side_h),
                      "shape": "board"})

    if top:
        z_top      = bottom_z + h - overlap
        # over a normal filler at the side it reaches to that filler's outer edge
        # (user 2026-11-08: "should reach over the side Passleiste"); the filler
        # sits behind the front plane (y >= 0), the front filler in front of it -
        # no overlap
        pl_left    = fillers.at(obj, "left",  "filler")
        pl_right   = fillers.at(obj, "right", "filler")
        x_start     = -outer_l if left else (-fpl_b_l if pl_left else 0)
        x_end       = b + outer_r if right else (b + fpl_b_r if pl_right else b)
        top_width = x_end - x_start

        shapes.append(_box(x_start, y0, z_top,  top_width, fpl_s, fpl_b))
        # L=width, B=front filler width, D=front filler thickness
        parts.append({"label": _tr("Front filler top"), "type": "filler", "part_id": "front_filler_top",
                      "l": round(top_width, 1), "b": round(fpl_b, 1), "d": round(fpl_s, 1),
                      "bounds": edge_band.axis_parallel_frame(x_start, y0, z_top, top_width, fpl_s, fpl_b),
                      "shape": "board"})

    return shapes, parts
