"""
actro_calc.py - Hettich Actro 5D: nominal lengths, box sizes, hole patterns.

Pure maths, no FreeCAD object coupling (mirrors hinge_calc.py). Formulas
from the Hettich data sheet "Actro 5D Bodenmontage"
(MTA_929529702_AVT_Actro_5D_BM.pdf), checked with the user:
  SKL = NL - 10                     (box depth built-in)
  SKL = NL - 10 + wall thickness    (box depth inner)
  SKW = LB - 42                     (CLEAR width between the inner faces of
                                      the box sides, NOT the outer box
                                      width! The 42 mm are fixed - the 21 mm
                                      per side reach to the inner face of
                                      the box side, whatever its wall
                                      thickness. For the outer width (e.g.
                                      as the W parameter for drawer_builder)
                                      use SKW(lb) + 2×wall thickness - see
                                      interior_builder._build_drawer_inner().)
  LT  = NL + 3                      (total length pulled out, informative)
"""
import i18n

_tr = i18n.translator("actro_calc")

# ─────────────────────────────────────────────────────────────────────────────
#  Hettich Actro 5D - nominal lengths per series
# ─────────────────────────────────────────────────────────────────────────────

ACTRO_NO = "none"

ACTRO_LENGTHS = {
    # XS = light only (10 kg), lengths 270 and 300 (user 2026-11-13)
    "XS":  [270, 300],
    "L":   [250, 270, 300, 320, 350, 380, 400, 420, 450, 480, 500, 520, 550, 600],
    "XL":  [450, 500, 520, 550, 580, 600, 650, 700, 750],
}


# series in ascending load, for series_for_nl() below. The order is fixed
# here on purpose (not taken from dict iteration, so a future reordering of
# ACTRO_LENGTHS can't lose the load order).
_SERIES_ASCENDING = ["XS", "L", "XL"]


def series_for_nl(nl_mm):
    """Automatic series suggestion for a wanted nominal length (depth, NOT
    width): picks the lightest/cheapest series whose largest nominal length in
    ACTRO_LENGTHS still covers nl_mm. Taken purely from the values that exist
    (no separately kept threshold) - if ACTRO_LENGTHS changes later, the
    suggestion follows. Only a start value, the user can change it any time
    through the series dropdown."""
    for series in _SERIES_ASCENDING:
        lengths = ACTRO_LENGTHS.get(series, [])
        if lengths and nl_mm <= max(lengths):
            return series
    return _SERIES_ASCENDING[-1]  # nl_mm exceeds all series -> take the largest


def compute_box_depth(nl_mm, drawer_typ, wall_thickness_mm):
    """
    Box depth of the drawer (outer depth) from the nominal length.
      built-in : depth = NL − 10 mm
      inner    : depth = NL − 10 mm + wall thickness
    """
    if drawer_typ == "drawer":
        return nl_mm - 10
    else:
        return nl_mm - 10 + wall_thickness_mm


def max_nominal_length(cabinet_depth_mm, drawer_typ, wall_thickness_mm):
    """Largest fitting nominal length for the drawer tool (no door in front):
    built-in KT - 5, inner KT - 5 - wall thickness. The same maths as in the
    cabinet, through drawer_location()."""
    return nl_max_location(cabinet_depth_mm, drawer_location(
        "drawer" if drawer_typ == "drawer" else "inner_drawer",
        wall_thickness=wall_thickness_mm))


# ─────────────────────────────────────────────────────────────────────────────
#  Position of a drawer in depth (user 2026-11-12, D167-D173)
# ─────────────────────────────────────────────────────────────────────────────
# Runner, holes, box, front and clearance are ONE thing: everything comes
# from drawer_location(). Builder, nominal length list in the dialog and
# later drawing/CAM compute with it, never with their own copies.
# Y = 0 is the cabinet front edge WITH lipping/edge band (Y grows towards
# the back). Door values (protrusion, setback) only decide the box for an
# inset door.

HOLE_ROW_Y = 37.0        # first hole row (system 32) from the front edge
RUNNER_HOLE_1 = 19.0     # 1st hole of the runner from the runner front edge
RUNNER_HOLE_3 = 37.0     # 3rd hole of the runner from the runner front edge
HOLE_OVER_BOTTOM = 9.5    # runner hole row above the underside of the box bottom
CLEARANCE_BACK = 5.0         # clearance behind the runner (old formula, unchanged)


def drawer_location(kind, door_location="overlay", door_thickness=19.0,
                     door_rear_inner=0.0, wall_thickness=14.0, clearance_inner=3.0):
    """Position of a drawer in depth, everything from Y = 0.

    kind: "drawer" (built-in, own front), "inner_drawer" (the box front is the
    front) or "behind_door" (inner box behind a door).

    Returns dict:
      runner_y  front edge of the runner
      box_y     front face of the box (inner: the box front)
      front_y   front face of the own front (built-in only, else None)
      hole_y    runner hole used at the front
      on_grid   True: hole_y lies on the 37 row, else "where needed"

    - built-in overlay: runner + box flush with Y = 0, the 3rd runner hole sits
      on the 37 row; the front lies right in front (protrusion 0, D171,
      independent of the door protrusion).
    - built-in inset: box right behind the front, holes where needed.
    - inner (own front): front flush with Y = 0, runner behind the front,
      holes where needed (D156).
    - behind a door, door overlay: 1st hole on the 37 row, runner at
      37 - 19 = 18, box front in front of it (18 - wall thickness, 4 at 14 mm).
    - behind a door, door inset: door back + air_inner, holes where needed
      (D172/D173)."""
    T = float(wall_thickness)
    if kind == "drawer":
        if door_location == "inset":
            box = float(door_rear_inner) + float(door_thickness)
        else:
            box = 0.0
        return {"runner_y": box, "box_y": box,
                "front_y": box - float(door_thickness),
                "hole_y": box + RUNNER_HOLE_3,
                "on_grid": abs(box + RUNNER_HOLE_3 - HOLE_ROW_Y) < 1e-6}
    if kind == "behind_door":
        if door_location == "inset":
            box = float(door_rear_inner) + float(door_thickness) + float(clearance_inner)
            runner = box + T
        else:
            runner = HOLE_ROW_Y - RUNNER_HOLE_1
            box = runner - T
            if box < 0:
                # front thicker than 18 mm: would stick out of the cabinet, so the front
                # flush at the front and holes where needed
                box, runner = 0.0, T
        hole = runner + RUNNER_HOLE_1
        return {"runner_y": runner, "box_y": box, "front_y": None,
                "hole_y": hole, "on_grid": abs(hole - HOLE_ROW_Y) < 1e-6}
    # inner drawer with its own front piece
    hole = T + RUNNER_HOLE_1
    return {"runner_y": T, "box_y": 0.0, "front_y": None,
            "hole_y": hole, "on_grid": abs(hole - HOLE_ROW_Y) < 1e-6}


def nl_max_location(cabinet_depth_mm, location):
    """Largest nominal length behind this position: runner + NL + clearance at
    the back must fit into the clear depth (from Y = 0)."""
    return cabinet_depth_mm - location["runner_y"] - CLEARANCE_BACK


def fitting_nl_location(series, cabinet_depth_mm, location):
    """Nominal lengths of the series that fit behind this position (all for an
    unknown depth)."""
    lengths = ACTRO_LENGTHS.get(series, [])
    if cabinet_depth_mm <= 0:
        return lengths
    nl_max = nl_max_location(cabinet_depth_mm, location)
    return [nl for nl in lengths if nl <= nl_max]


def hole_z(bottom_underside_z):
    """Height of the runner hole row from the underside of the box bottom."""
    return float(bottom_underside_z) + HOLE_OVER_BOTTOM


def fitting_nominal_lengths(series, cabinet_depth_mm, drawer_typ, wall_thickness_mm):
    """Nominal lengths of the series for the drawer tool, see max_nominal_length."""
    return fitting_nl_location(series, cabinet_depth_mm, drawer_location(
        "drawer" if drawer_typ == "drawer" else "inner_drawer",
        wall_thickness=wall_thickness_mm))


def SKW(lb_mm):
    """Clear width BETWEEN the inner faces of the box sides from the clear
    opening width LB (NOT the outer box width!). Fixed -42 mm, independent of
    the box side's wall thickness (checked with the user: the 21 mm/side reach
    to the inner face of the box wall). For the outer width use SKW(lb) +
    2×wall thickness."""
    return lb_mm - 42.0


def LT(nl_mm):
    """Total length pulled out (NL + 3 mm) - informative, for a later clearance
    check behind the runner, not used right now."""
    return nl_mm + 3.0


# ─────────────────────────────────────────────────────────────────────────────
#  Back hole patterns per series/nominal length group
# ─────────────────────────────────────────────────────────────────────────────
# Keyed by series ("XS"/"L"/"XL").
# Each group: (nl_min, nl_max, [rear holes in mm from the front hole of the
# runner]). Confirmed by the user (D190, 2026-11-13): all sizes from the
# first hole (37 from the front edge), plus always +32 (RUNNER_FRONT). XL 520
# lies between 500 and 550 and gets their pattern. XS is missing on the
# sheet; user 2026-11-13: only the load differs, holes like L.
ACTRO_HOLE_PATTERNS = {
    "XS": [(270, 300, [128, 160])],
    "L":  [(250, 300, [128, 160]),
           (320, 420, [192, 224]),
           (450, 600, [224, 256])],
    "XL": [(450, 450, [224, 256, 288]),
           (500, 600, [224, 256, 320]),
           (650, 750, [224, 256, 416])],
}

# runner holes in the side (round Y step 4, D191): Ø5 x 13, at the front the
# hole at hole_y (drawer_location) and one 32 behind it
RUNNER_DRILL_D = 5.0
RUNNER_DRILL_DEPTH = 13.0
RUNNER_FRONT = (0.0, 32.0)


def runners_holes(series, nl_mm, hole_y):
    """Y positions (from Y = 0, cabinet front edge with lipping) of a runner's
    holes in the side: front hole_y and hole_y + 32, plus the rear holes from
    ACTRO_HOLE_PATTERNS (from the front hole)."""
    series_short = str(series)
    back = hole_pattern_for(series_short, nl_mm) or []
    ys = [float(hole_y) + d for d in RUNNER_FRONT]
    ys += [float(hole_y) + float(d) for d in back]
    return sorted({round(y, 1) for y in ys})


def hole_pattern_for(series_short, nl_mm):
    """Hole distance list for the matching NL group, or None if no group is
    found (unknown series or NL outside all groups)."""
    for nl_min, nl_max, offsets in ACTRO_HOLE_PATTERNS.get(series_short, []):
        if nl_min <= nl_mm <= nl_max:
            return offsets
    return None


# ─────────────────────────────────────────────────────────────────────────────
#  Boxes behind a door on the 32 grid (D162-D164, user 2026-11-12)
# ─────────────────────────────────────────────────────────────────────────────

RASTER = 32.0


def box_auto(front_h, deduction):
    """Box height of a built-in drawer without its own value (D39): front minus
    deduction, at most drawer_boxes.box_height_max (D431, user 2026-11-26:
    else the box gets as high as the whole compartment)."""
    import settings as ES
    h = max(10.0, float(front_h) - float(deduction))
    m = float(ES.get("drawer_boxes.box_height_max") or 0)
    return min(h, m) if m > 0 else h


def box_capped(front_h, deduction):
    """True if box_auto takes the maximum."""
    return box_auto(front_h, deduction) < max(10.0, float(front_h) - float(deduction)) - 0.01


def finger_joints_height(h, zt, z1, exact=False):
    """Box height as drawer_builder._finger_joints builds it: rounded down to
    whole fingers, with "exact" exactly h."""
    y, h = float(z1), float(h)
    if zt <= 0:
        return h
    while y + zt <= h + 1e-6:
        y += zt
    if exact and y < h:
        y = h
    return y


def inner_drawer_boxes_raster(slots, bottom, top, hole0, bottom_height, zt, z1, from_min=3.0):
    """Position of the boxes behind a door, from bottom to top.

    slots: [{"start", "height", "exact", "free"}], start from `bottom`
    (compartment bottom), in order from the bottom. bottom/top/hole0 in the
    same Z frame, hole0 = a hole of the 32 row (hinge_calc.first_hole_z).
    bottom_height: underside of the box bottom above the box bottom edge
    (inner).

    - The lowest drawer always sits as entered (never on the grid).
    - grid (default, from the second): the runner hole row (bottom underside
      + 9.5) goes to the nearest hole, up or down (at most 16 mm). At least
      gap_min stays to the box below (3 mm joint, or the gap entered if
      smaller); if the nearest hole is too low for that, the next one up
      (D175 b, user 2026-11-12).
    - free: exactly where entered, only not into the box below.
    - If a box doesn't fit at the top it gets one finger lower (D163), if that
      isn't enough, shortened to the room (message).

    Returns (boxes, messages); boxes = [{"nr", "z", "h", "exact", "moved"}],
    "moved" = z minus the entered position. Boxes without room are missing
    (with a message)."""
    out, messages = [], []
    top_before = None
    end_input = 0.0
    offset = bottom_height + HOLE_OVER_BOTTOM
    for i, s in enumerate(slots):
        start = max(0.0, float(s.get("start") or 0))
        height = float(s.get("height") or 0)
        distance = start - end_input if i else start
        end_input = start + height
        if height <= 0:
            continue
        exact = bool(s.get("exact"))
        z_expected = bottom + start
        if top_before is None:
            z_min = bottom + min(start, from_min)
        elif s.get("free"):
            z_min = top_before + max(0.0, distance)
        else:
            z_min = top_before + min(max(0.0, distance), from_min)
        if s.get("free") or top_before is None:
            # the lowest drawer never on the grid: it sits as low as entered, holes
            # where needed (like D157, user 2026-11-12)
            z = max(z_expected, z_min)
        else:
            n = round((z_expected + offset - hole0) / RASTER)
            z = hole0 + n * RASTER - offset
            while z < z_min - 1e-6:
                z += RASTER
        if z >= top - 1:
            messages.append(_tr("Drawer {0} left out (no more room in the compartment)").format(i + 1))
            continue
        h = finger_joints_height(height, zt, z1, exact)
        if z + h > top + 1e-6:
            h_kl = h - zt if zt > 0 else h
            if h_kl > 0 and z + h_kl <= top + 1e-6:
                messages.append(_tr("Drawer {0} one finger joint lower ({1:.0f} instead of {2:.0f} mm), otherwise "
                                    "it does not fit").format(i + 1, h_kl, h))
                h = h_kl
            else:
                messages.append(_tr("Drawer {0} shortened to {1:.0f} mm (otherwise it does not fit into the compartment)").format(i + 1, top - z)
                                 )
                # shortened, then whole fingers again (like the build)
                h = min(top - z, finger_joints_height(top - z, zt, z1, exact))
        out.append({"nr": i + 1, "z": z, "h": h, "exact": exact, "moved": z - z_expected})
        top_before = z + h
    return out, messages


def built_in_box_raster(z_expected, z_min, z_top, height, hole0, bottom_height,
                            zt, z1, exact=False):
    """A built-in drawer box (from the second from the bottom) on the 32 grid
    (D156, D176, D177): the runner hole row (bottom underside + 9.5) to the
    nearest hole, not lower than z_min (runner clearance above the front
    below), at the top not above z_top (top of its own front); if it doesn't
    fit, one finger lower, else shortened.
    Returns (z, h, message)."""
    offset = bottom_height + HOLE_OVER_BOTTOM
    n = round((z_expected + offset - hole0) / RASTER)
    z = hole0 + n * RASTER - offset
    while z < z_min - 1e-6:
        z += RASTER
    h = finger_joints_height(height, zt, z1, exact)
    message = ""
    if z + h > z_top + 1e-6:
        h_kl = h - zt if zt > 0 else h
        if h_kl > 0 and z + h_kl <= z_top + 1e-6:
            message = (_tr("Box on the 32 grid one finger joint lower ({0:.0f} instead of {1:.0f} mm), otherwise "
                           "it sticks out over the front").format(h_kl, h)
                       )
            h = h_kl
        else:
            h_new = min(max(0.0, z_top - z), finger_joints_height(max(0.0, z_top - z), zt, z1, exact))
            message = _tr("Box on the 32 grid shortened to {0:.0f} mm (otherwise it does not fit behind the front)").format(h_new)
            h = h_new
    return z, h, message
