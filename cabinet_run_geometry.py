"""
cabinet_run_geometry.py - pure geometry maths for the cabinet run
(roadmap #4/#5, "cabinets attach to each other"). No FreeCAD
dependency (like connectors.py), quick to test with plain unittest.

Replaces the dropped wall segment approach (branch `layout-phase-a`,
`LayoutGeometrie.py`) with a local, pairwise model: instead of a list
of wall segments declared up front, every cabinet hangs directly on an
already placed cabinet (left or right), and a corner is NOT declared
separately but detected: if both cabinets have an active filler on the
shared side (right on A, left on B or the other way round), that is
the corner. See the plan section "Phase 1".

Coordinate system: identical to geometry_builder.py: local +X = width
(left->right), local +Y = depth (front->back, the back lies at the
wall), origin = front bottom left. For a cabinet with placement
(Base, theta): u = Rotation(theta)*(1,0,0) (world direction of local
+X), n = Rotation(theta)*(0,1,0) = rotate(u, +90 degrees) (world
direction of local +Y, "towards the wall"). This formula (Base +
offset*u - depth*n for the front edge, back edge exactly on the "wall
line") is taken over unchanged from LayoutGeometrie.py, where it was
verified against real FreeCAD placement values (several times,
including a real boolean overlap test), not derived anew.

Rotation rule (user requirement, see plan): attaching to the right side
with a matching filler pair (predecessor filler right + new filler
left) -> new rotates -90 degrees (clockwise, top view) relative to the
predecessor. Attaching to the left with a matching pair (predecessor
filler left + new filler right) -> new rotates +90 degrees. No
matching pair -> no rotation, a simple flush continuation (like the
X mode of the old arrange command, only relative to the run instead of
the world axes).

Corner offset (2026-09-28, CORRECTED from a real hand placement by
the user, see plan): the original version used the predecessor's depth
as the offset ("full carcass depth must stay free"); that was wrong.
The user moved both cabinets by hand into a corner position that is
correct in their view (twice, right and left) and passed on the
resulting placement values; the rule worked back from them that really
applies is: **the filler is mounted at the front (irrelevant for the
depth), the corner point is where the OUTER edges of the two fillers
(not of the carcasses) touch**. The predecessor stays at its real
placement, NEW is offset by the filler width (not the depth!). Verified
exactly against two independent examples built by hand by the user
(right AND left corner, both reproduced to 1e-9mm): not only the
rotation (which was already right before), but the complete position.
The depth is no longer needed for cabinet POSITIONING at all (only for
BUILDING the corner filler itself, see cabinet_run.py, where it still
matters for the leg depth direction).

The corner point (`corner_point()`) is NOT symmetric between right and
left: depending on which side of predecessor/new carries the active
filler, its OUTER edge points in a different local direction (right
filler lies beyond the width, left filler beyond 0), hence two
different formulas, not a simple sign mirror. See the comments in the
functions.

Known open detail (user observation): the two fillers touch only at
one POINT (their outer corners), not along an edge; a small
wedge-shaped gap stays beside it. The user suggested lengthening one
of the two fillers by the thickness of the other to close it; not done
yet, see plan.

Front filler (2026-09-28, SECOND correction from a real hand
placement): the derivation above assumed the filler is a simple strip
flush with the carcass front edge (y=0), whose outer edge sticks out
sideways by exactly the filler width. That is true for kind "filler"
(see filler_builder.py), but NOT for "front_filler" (see
front_filler_builder.py): it sits flush with the DOOR FRONT EDGE, i.e.
(DoorSetback+DoorThickness) IN FRONT of the carcass, and its sideways
overhang is not the filler width itself, but
(FillerWidth - FillerOverlap) ("outer", the part that does NOT rest on
the carcass). `corner_point()`/`place_link()` themselves stay
UNCHANGED (they only know a generic "filler width" offset value); the
caller (cabinet_run.py) must pass a DIFFERENT value for the front
filler, see `fillers_offset()` below. This formula (outer +
DoorSetback + DoorThickness) is verified exactly against two front
filler corner examples built by hand by the user with DIFFERENT
FillerOverlap values (8mm -> 41mm offset, 15mm -> 34mm offset, both
with DoorThickness=19/DoorSetback=0, reproduced to 1mm; the user's
placements were whole numbers). The share of DoorSetback itself is NOT
verified separately (0mm in both examples), but taken over
structurally from front_filler_builder.build_front_filler_shapes, not
made up: there `rear+T` is exactly the depth by which the front filler
sticks out in front of the carcass (`fpl_s`/`y0`).
"""

import math


def _rotate(vector, angle_grad):
    rad = math.radians(angle_grad)
    cos_a, sin_a = math.cos(rad), math.sin(rad)
    x, y = vector
    return (x * cos_a - y * sin_a, x * sin_a + y * cos_a)


def vertical(direction):
    """+90 degree (CCW) perpendicular, the same convention as
    LayoutGeometrie.senkrechte(), NOT freely choosable for the same
    reasons (see the derivation verified by hand there: only with
    +90 degrees does Rotation(theta) cancel out correctly with Base=P-depth*n,
    so the cabinet back lies exactly on the wall line)."""
    return _rotate(direction, 90.0)


def _direction_from_angle(theta_grad):
    return _rotate((1.0, 0.0), theta_grad)


def _theta_from_direction(direction):
    return math.degrees(math.atan2(direction[1], direction[0]))


def is_corner(predecessor_side_active, predecessor_side_typ,
             new_side_active, new_side_typ):
    """Detects a corner purely from the filler configuration: both sides
    must have a filler (fillers.typ() != "none"). Returns (is_corner: bool,
    style: str|None): style is one of the two kinds if they match,
    otherwise "front_filler" (same tie-break as in the dropped layout
    code, see LayoutFeature._stil_und_staerke_fuer_ecke: the more visible,
    outer variant as the safe default when the two cabinets disagree)."""
    if not (predecessor_side_active and new_side_active):
        return False, None
    if predecessor_side_typ == "none" or new_side_typ == "none":
        return False, None
    if predecessor_side_typ == new_side_typ:
        return True, predecessor_side_typ
    return True, "front_filler"


def rotation_angle_for_corner(side):
    """side = "right" or "left": the side of the PREDECESSOR that is
    attached to. Right + matching filler -> -90 degrees (clockwise, top
    view). Left + matching filler -> +90 degrees.
    User requirement, see module docstring."""
    if side == "right":
        return -90.0
    elif side == "left":
        return 90.0
    raise ValueError(f"Unknown side: {side!r}")


def _opposite_side(side):
    return "left" if side == "right" else "right"


def fillers_offset(typ, filler_width, filler_overlap,
                         door_setback, door_thickness):
    """The offset value that `corner_point()`/`place_link()` expect as
    `..._filler_width`: for "filler" it is simply the width itself (strip
    flush with the carcass front edge, overhang = full width). For
    "front_filler" it is (width - overlap) + (DoorSetback + DoorThickness):
    the sideways overhang beyond the carcass PLUS the projection in front
    of the carcass front edge up to the door front, where the front filler
    really sits (see the "front filler" section of the module docstring).
    "none" gives 0.0 (no offset, never needed for a corner anyway, see
    is_corner)."""
    if typ == "front_filler":
        outer = filler_width - filler_overlap
        return outer + door_setback + door_thickness
    if typ == "filler":
        return filler_width
    return 0.0


def corner_point(predecessor_base, predecessor_theta, predecessor_width,
             predecessor_filler_width, side):
    """The OUTER point where the predecessor's own filler ends, NOT the
    carcass back edge (see module docstring: the filler is mounted at the
    front, the depth plays no part for this point). With `side="right"`
    the predecessor carries its active filler on ITS right side, which lies
    beyond the width (local x > width), so the outer point is
    width+filler width along u_v. With `side="left"` it lies beyond x=0
    in the other direction, so the outer point is -filler width along
    u_v. Not a simple mirror, because "right" counts forwards from its own
    origin and "left" backwards. Both cases verified against a real hand
    placement each (see module docstring)."""
    u_v = _direction_from_angle(predecessor_theta)
    offset = (predecessor_width + predecessor_filler_width) if side == "right" \
        else -predecessor_filler_width
    return (
        predecessor_base[0] + offset * u_v[0],
        predecessor_base[1] + offset * u_v[1],
    )


def wall_cabinet_y_offset(theta, predecessor_depth, new_depth, y_offset=0.0):
    """(dx, dy) offset along the local +Y axis at `theta` (back flush +
    offset). Usable on its own (not only via place_wall_cabinet_xy),
    because a wall cabinet attached "beside" a floor neighbour
    (cabinet_run.apply_attach_at, "beside" case) already gets its finished
    X/Y base from place_link (including corner detection) and only the
    depth correction has to be added here: the same formula as
    place_wall_cabinet_xy below, but without the X part. Back flush: the
    back edge of both cabinets lands on the same world Y line, even if
    new_depth < predecessor_depth (e.g. a shallower wall cabinet above a
    deeper tall cabinet). The same u_v/n_v vector maths as place_link's
    corner case, so it generalises correctly to a rotated `theta` too.
    y_offset additionally shifts along the same local +Y axis (+ = further
    back/towards the wall, - = further forwards, see vertical()'s
    convention)."""
    u_v = _direction_from_angle(theta)
    n_v = vertical(u_v)
    delta = (predecessor_depth - new_depth) + y_offset
    return delta * n_v[0], delta * n_v[1]


def split_shift(theta, dx, dy):
    """World shift (dx, dy) -> (sideways, depth) in the local axes of a
    cabinet with rotation `theta`: sideways along its width, depth along
    local +Y (+ = towards the back, like y_offset above)."""
    u_v = _direction_from_angle(theta)
    n_v = vertical(u_v)
    return dx * u_v[0] + dy * u_v[1], dx * n_v[0] + dy * n_v[1]


def place_wall_cabinet_xy(predecessor_base, predecessor_theta,
                              predecessor_depth, new_depth, y_offset=0.0):
    """Computes (base, theta_deg) for "directly above": a wall mounted
    cabinet (e.g. a wall cabinet) that hangs exactly ABOVE a floor
    neighbour, X/rotation identical to the neighbour ("in one line"). No
    left/right offset, no corner concept (see
    cabinet_run._apply_wall_attach_direct_at). For the "beside" case (with
    side/corner) see wall_cabinet_y_offset() above, used directly in
    cabinet_run.apply_attach_at. Y back flush (+ y_offset), see
    wall_cabinet_y_offset()'s docstring for the derivation."""
    dx, dy = wall_cabinet_y_offset(predecessor_theta, predecessor_depth,
                                    new_depth, y_offset)
    return (predecessor_base[0] + dx, predecessor_base[1] + dy), predecessor_theta


def place_link(predecessor_base, predecessor_theta, predecessor_width,
                     predecessor_filler_width, side, corner,
                     new_width, new_filler_width):
    """Computes (base, theta_deg) for the newly attached cabinet.

    predecessor_base: (x, y), the actual current Placement.Base of the
      predecessor (real, not abstract: unlike the dropped wall segment
      model there is no separate "wall" here, the predecessor simply is
      where it currently stands).
    side: "left" or "right", at which side of the predecessor.
    corner: bool, whether this attachment is a detected corner (see is_corner()).

    Straight case (no corner): flush continuation, no rotation, exactly
    like the X mode of the old arrange command, only relative to the run.

    Corner case: new is rotated by 90 degrees (sign see
    rotation_angle_for_corner) and placed so that ITS own filler (on the
    opposite side of `side`, see `_opposite_side`) ends with its outer edge
    exactly at the predecessor's corner point. Both cabinets stay at their
    real position, only the narrow filler (not the full depth) sets the
    offset. Verified exactly against two examples built by hand by the
    user (see module docstring), not only derived by hand."""
    u_v = _direction_from_angle(predecessor_theta)

    if not corner:
        sign = 1.0 if side == "right" else -1.0
        width_offset = predecessor_width if side == "right" else new_width
        base = (
            predecessor_base[0] + sign * width_offset * u_v[0],
            predecessor_base[1] + sign * width_offset * u_v[1],
        )
        return base, predecessor_theta

    theta_new = predecessor_theta + rotation_angle_for_corner(side)
    u_new = _direction_from_angle(theta_new)

    vertex = corner_point(predecessor_base, predecessor_theta, predecessor_width,
                       predecessor_filler_width, side)

    # New's own filler sits on the opposite side of `side` (that is exactly
    # the condition for a detected corner, see is_corner).
    new_side = _opposite_side(side)
    if new_side == "left":
        offset = new_filler_width
    else:
        offset = -(new_width + new_filler_width)
    base = (
        vertex[0] + offset * u_new[0],
        vertex[1] + offset * u_new[1],
    )
    return base, theta_new
