"""
cover_panel_builder.py - decorative cover panels left and/or right.

Construction:
  - outside the cabinet sides (x < 0 left, x > width right)
  - height: always from z=0 (floor) to the cabinet top (the plinth is covered)
  - depth at the back: always to the back of the back panel (= obj.Depth)
  - depth at the front:
      overlay door -> flush with the door front (y = -(setback + DoorThickness))
      else         -> flush with the lipping front (y = 0)
  - scribe: optional extra at the back, top and bottom (cut to size on site)
  - lipping on the front edge (if LippingThickness > 0)
"""

import FreeCAD
import Part

import edge_band
import fillers
import side_length
import i18n

_tr = i18n.translator("cover_panel_builder")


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


def build_cover_panels_shapes(obj):
    left  = bool(obj.CoverPanelLeft)
    right = bool(obj.CoverPanelRight)

    if not left and not right:
        return [], []

    b         = float(obj.Width)
    h         = float(obj.Height)
    lip_k     = float(obj.LippingThickness)
    # kind + decor of the lipping (front edge, D187)
    import project
    _lip_front = edge_band.default_read(
        lambda p: project.get(getattr(obj, "Document", None), p))["front"]
    thickness   = float(obj.CoverPanelThickness)
    scribe = float(obj.CoverPanelScribeBack)
    at_top   = float(obj.CoverPanelScribeTop)
    at_bottom  = float(obj.CoverPanelScribeBottom)
    bottom_z   = _compute_bottom_z(obj)

    # ── Z ─────────────────────────────────────────────────────────────────────
    z_start = 0.0               # always down to the floor (plinth covered)
    z_end   = bottom_z + h       # cabinet top - extended by a top filler/front filler if any

    pl_typ = fillers.typ(obj, "top")
    if pl_typ in ("filler", "front_filler"):
        pb       = float(obj.FillerWidth)
        overlap = float(obj.FillerOverlap)
        if pl_typ == "filler":
            z_end = bottom_z + h + pb
        else:  # front filler
            z_end = bottom_z + h - overlap + pb

    total_h  = z_end - z_start

    # ── Y: front edge ────────────────────────────────────────────────────────
    # Check ONLY DoorPosition, no longer a door count != "none": the door count
    # was never set by the real dialog (doors practically always come through
    # the interior tab/InteriorData). With the old condition EVERY real cabinet
    # always ended in the else branch whatever its DoorPosition - bug found
    # 2026-08-22 while testing the new cover panel UI: the cover panel never
    # followed the door front because the unused old mechanism never was !=
    # "none". Like in interior_builder._read_door_params() DoorPosition is a
    # global, cabinet-wide setting (meant for one continuous edge along a whole
    # kitchen row) - so it applies on purpose whether or not THIS cabinet has a
    # front at all.
    door_location = str(obj.DoorPosition)

    if door_location == "overlay":
        rear   = float(obj.DoorSetback)
        T       = float(obj.DoorThickness)
        y_front = -(rear + T)          # flush with the door front
    else:
        y_front = 0.0                   # flush with the lipping front

    y_start = y_front

    # ── Y: back edge ─────────────────────────────────────────────────────────
    y_end   = float(obj.Depth) + scribe   # scribe = extra towards the back

    total_d = y_end - y_start

    shapes = []
    parts  = []

    labels = {"left": (_tr("Outer side left"), _tr("Lipping outer side left")),
              "right": (_tr("Outer side right"), _tr("Lipping outer side right"))}
    for side, x0, key in [
        (left,  -thickness, "left"),
        (right,  b,       "right"),
    ]:
        if not side:
            continue

        # Longer cabinet side (down to the floor + scribe / scribe at the top, see
        # side_length.py): the cover panel reaches at least as far.
        vu, vo = side_length.extension(obj, key)
        zs = min(z_start, bottom_z - vu) if vu > 0 else z_start
        ze = max(z_end, bottom_z + h + vo) if vo > 0 else z_end
        # scribe top/bottom: extra to fit to ceiling/floor
        zs -= at_bottom
        ze += at_top
        hs = ze - zs

        # part_id: additive key for the multi-part cabinet migration (like
        # front_id/part_id in geometry_builder.py) - the lipping groups with its
        # panel (same part_id), gets no object of its own.
        outer_id = "cover_panel_" + key
        label, lip_label = labels[key]
        if lip_k > 0:
            shapes.append(_box(x0, y_start, zs, thickness, lip_k, hs))
            # cover panel lipping: L=height, B=thickness, D=lipping thickness
            parts.append({"label": lip_label, "type": "lipping",
                          "part_id": outer_id,
                          "l": round(hs, 1), "b": round(thickness, 1), "d": round(lip_k, 1),
                          "bounds": edge_band.axis_parallel_frame(x0, y_start, zs, thickness, lip_k, hs),
                          "shape": "board", "edge": "front", **edge_band.stamp(_lip_front)})
            d_panel = total_d - lip_k
            shapes.append(_box(x0, y_start + lip_k, zs, thickness, d_panel, hs))
            # cover panel: L=height, B=depth, D=thickness
            parts.append({"label": label, "type": "cover_panel",
                          "part_id": outer_id,
                          "l": round(hs, 1), "b": round(d_panel, 1), "d": round(thickness, 1),
                          "bounds": edge_band.axis_parallel_frame(x0, y_start + lip_k, zs, thickness, d_panel, hs),
                          "shape": "board"})
        else:
            shapes.append(_box(x0, y_start, zs, thickness, total_d, hs))
            parts.append({"label": label, "type": "cover_panel",
                          "part_id": outer_id,
                          "l": round(hs, 1), "b": round(total_d, 1), "d": round(thickness, 1),
                          "bounds": edge_band.axis_parallel_frame(x0, y_start, zs, thickness, total_d, hs),
                          "shape": "board"})

    return shapes, parts
