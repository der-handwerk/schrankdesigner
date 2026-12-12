"""
cabinet_depth.py - the ONE place where the cabinet depth sizes are computed
from the basic parameters. Pure (no FreeCAD/Qt imports), so
geometry_builder, interior_builder and the editor use the same formula
instead of one each - these three copies drifting apart caused wrong side
depths and runner sizes (2026-08-30).

Two physically different sizes:

  panel_depth  - cutting length of a side / panel (front to back), WITHOUT
                 the front lipping (glued on after sawing). With
                 grooved/rebated/inset the side runs the FULL depth - groove
                 or rebate is only milled in, the panel is not shortened.
                 An optional BACK lipping (lipping_back, e.g. a paper edge on
                 the back edge) is - unlike groove/rebate - ALWAYS deducted,
                 in every back panel construction: the panel is sawn shorter
                 by the band thickness and still meets the back panel (or
                 runs through one band thickness shorter). exposed plays no
                 part in it (see edge_band.py).

  clear_depth  - usable inner depth from the cabinet front edge (Y = 0) to
                 the front face of the back panel. For the runner size
                 (Actro) and the "Lichte Tiefe" display.

Rule per back panel construction (user rule 2026-08-30):

  applied         panel = depth - lipping[- back] - BP    clear = depth - BP
  rebated         panel = depth - lipping[- back]         clear = depth - inset - BP
  grooved         panel = depth - lipping[- back]         clear = depth - inset - BP
  inset           panel = depth - lipping[- back]         clear = depth - inset - BP
  no back panel   panel = depth - lipping[- back]         clear = depth

  [- back] = optional back lipping (lipping_back), always deducted.

The inset is measured to the BACK of the back panel or to the groove - the
usable front face lies one back panel thickness further forward (matches
_rw_y_front in geometry_builder).

cabinet_t and all back panel / groove / rebate placement in
geometry_builder stay untouched by this.
"""

APPLIED = "applied"
NO_BACK_PANEL = "none"

# constructions where the back panel sits inside the cabinet depth (moved
# forward by the inset) and the side runs the full depth.
_INSET = ("rebated", "grooved", "inset")

# constructions where the side panel is NOT shortened by the back panel
# thickness (full depth). Everything else - including an unexpected value
# - behaves like "applied" (the old default).
_FULL_PANEL_DEPTH = _INSET + (NO_BACK_PANEL,)


def panel_depth(depth, lipping, rw_thickness, rw_construction, lipping_back=0.0):
    """Cutting length of side / bottom / top / loose shelf (without front
    lipping). Only with an applied back panel its thickness is deducted.
    lipping_back (optional back edge band) is always deducted, whatever the
    back panel construction (see module docstring)."""
    deduction_rw = 0.0 if rw_construction in _FULL_PANEL_DEPTH else float(rw_thickness)
    return float(depth) - float(lipping) - float(lipping_back) - deduction_rw


def clear_depth(depth, rw_thickness, rw_construction, indent_size):
    """Usable inner depth from Y = 0 to the front face of the back panel."""
    if rw_construction == NO_BACK_PANEL:
        return float(depth)
    if rw_construction in _INSET:
        # inset to the back of the back panel / the groove -> the front face lies
        # one back panel thickness further forward.
        return float(depth) - float(indent_size) - float(rw_thickness)
    # applied - and any unknown value like the old default.
    return float(depth) - float(rw_thickness)
