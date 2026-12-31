"""
hinge_calc.py - computes cup hinge hole positions for cabinet doors.

Concept:
  - all positions lie on the cabinet hole row grid (32 mm, first hole half
    the bottom panel thickness above the cabinet bottom, see first_hole_z)
  - a cross plate takes 2 holes in a row
  - lowest cross plate: first hole pair at least CROSS_PLATE_IDX holes away
    from the door bottom
  - highest cross plate: last hole pair
  - middle ones: spread evenly over the free pairs
  - cup hole in the door: middle of the hole pair (door relative)
  - z_bot: position of the door bottom from the cabinet bottom -> keeps
    the grid alignment
"""
import math
import choices
import i18n

_tr = i18n.translator("hinge_calc")

# ── Default sizes Hettich cup hinges ─────────────────────────────────────────
CUP_DIAMETER  = 35.0   # mm Topfbohrung Ø
CUP_DEPTH        = 13.5   # mm depth of the cup hole
CUP_D            = 4.5    # mm distance door edge -> hole rim (= d, common practice)
# Hettich Sensys 8645i, hole pattern TH 52 x 5,5, quick mounting Flash
# (expanding dowels) Ø10 x 11, art. 9073611 (overlay; half overlay 9073612).
# The only hinge (user 2026-12-25): two dowel holes per cup.
DOWEL_DIAMETER   = 10.0   # mm dowel hole Ø
DOWEL_DEPTH      = 11.0   # mm depth of the dowel hole
DOWEL_SPACING    = 52.0   # mm between the two dowels, along the hinge edge
DOWEL_OFFSET     = 5.5    # mm cup centre -> dowel line, towards the door middle
HINGE_DOOR_MIN   = 15.0   # mm door thickness range of the hinge
HINGE_DOOR_MAX   = 24.0
CROSS_PLATE_Y_OVERLAY   = 37.0   # mm cross plate Y for an overlay door
CROSS_PLATE_Y_INSET = 57.0   # mm cross plate Y for an inset door (19 mm door)
DOOR_THICKNESS_STANDARD        = 19.0   # mm reference thickness for an inset door


def cross_plate_y(door_location="overlay", door_thickness=19.0, setback=0.0):
    """Y position of the cross plate from the cabinet front edge. Inset also
    further back by the setback behind the front (user 2026-11-22)."""
    if door_location == "inset":
        return (CROSS_PLATE_Y_INSET + max(0.0, door_thickness - DOOR_THICKNESS_STANDARD)
                + max(0.0, float(setback or 0.0)))
    return CROSS_PLATE_Y_OVERLAY


def setback(obj):
    """Setback of the inset door behind the front (cabinet)."""
    try:
        return float(obj.DoorSetbackInset or 0.0)
    except (TypeError, ValueError):
        return 0.0

HOLE_ROW_START   = 37.0   # mm minimum distance hole - door edge (and old default without a cabinet)
HOLE_ROW_RASTER  = 32.0   # mm Lochabstand
CROSS_PLATE_IDX   = 2      # index of the first hole for the lowest cross plate (hole[2] = 101 mm)

WIDTH_LIMIT     = 600.0  # mm; door width > 600 mm +1 hinge
MIN_DISTANCE       = 280.0  # mm minimum distance between two hinges (Hettich)

# linear mounting plate: 2 screws at fixed Y positions (for overlay + inset)
LINEAR_Y1 = 20.0   # mm first hole from the cabinet front edge
LINEAR_Y2 = 52.0   # mm second hole (= LINEAR_Y1 + 32 mm)

MOUNTING_PLATES = list(choices.MOUNTING_PLATE)

# screw hole of the mounting plate in the board (cross plate and linear the
# same, user 2026-11-25, D386: 5 x 12 is right)
BOARD_HOLE_D     = 5.0    # mm
BOARD_HOLE_DEPTH = 12.0   # mm


def linear_y(door_location="overlay", door_thickness=19.0, setback=0.0):
    """(y1, y2) of the linear mounting plate from the cabinet front edge. For an
    inset door further back by the same amount as the cross plate (user
    2026-11-22: at least the door thickness)."""
    offset = cross_plate_y(door_location, door_thickness, setback) - CROSS_PLATE_Y_OVERLAY
    return LINEAR_Y1 + offset, LINEAR_Y2 + offset


def mounting_plate(obj):
    """"cross" or "linear" (D313 a, user 2026-11-22)."""
    value = str(obj.MountingPlate or "")
    if value in MOUNTING_PLATES:
        return value
    try:
        import settings as ES
        value = ES.get("doors.mounting_plate")
    except Exception:
        value = "cross"
    return value if value in MOUNTING_PLATES else "cross"


# Hettich table: H < limit -> count (door width <= 600 mm)
_HETTICH_TABLE = [
    (1000, 2),
    (1700, 3),
    (2200, 4),
    (2400, 5),
    (2600, 6),
    (2800, 7),
]


def cabinet_uk_z(obj):
    """Z of the cabinet bottom (plinth/feet = pure offset towards -z).
    The 32 grid ALWAYS counts from here (user 2026-11-11: "the one truth")."""
    plinth = obj.PlinthKind
    if plinth == "plinth_front":
        return float(obj.PlinthHeight or 0)
    if plinth == "feet":
        return float(obj.FootHeight or 0)
    return 0.0


def first_hole_z(obj):
    """World Z of the first grid hole: half the bottom panel thickness above the
    cabinet bottom (industry practice: 9.5 for 19 mm, 8 for 16 mm - hole on
    the panel centre line). ONE line for sides, middle walls/partitions and
    every corner joint (side through / bottom through): every part drills
    where the line hits it (user 2026-11-11, D102)."""
    ub_d = float(obj.BottomThickness or 0) \
        or float(obj.CabinetThickness or 19.0)
    return cabinet_uk_z(obj) + ub_d / 2.0


def snap_hole_row(z_ideal, z_min, z_max, z_hole0=HOLE_ROW_START):
    """Nearest hole row point (z_hole0 + n*32, z_hole0 = first_hole_z) in the
    range [z_min, z_max]. All Z values in the same (world) frame."""
    n     = round((z_ideal - z_hole0) / HOLE_ROW_RASTER)
    n_min = math.ceil( (z_min - z_hole0) / HOLE_ROW_RASTER)
    n_max = math.floor((z_max - z_hole0) / HOLE_ROW_RASTER)
    return z_hole0 + max(n_min, min(n, n_max)) * HOLE_ROW_RASTER


def hole_row_in_range(z_from, z_until, z_hole0=HOLE_ROW_START):
    """All hole row points (z_hole0 + n*32) in [z_from, z_until]."""
    n_min = math.ceil( (z_from - z_hole0) / HOLE_ROW_RASTER)
    n_max = math.floor((z_until - z_hole0) / HOLE_ROW_RASTER)
    return [round(z_hole0 + n * HOLE_ROW_RASTER, 1)
            for n in range(n_min, n_max + 1)]


def cup_middle(d=CUP_D):
    """Distance door edge -> hole centre: d + r."""
    return d + CUP_DIAMETER / 2


def dowels(cup_x, cup_z, z_door, left):
    """The two dowel holes of one cup (Sensys 8645i, TH 52 x 5,5): 26 below
    and above the cup centre along the hinge edge, 5.5 from it towards the
    door middle. left: hinge edge on the left (DIN L), the door middle lies
    at +x."""
    x = cup_x + (DOWEL_OFFSET if left else -DOWEL_OFFSET)
    edge = cup_middle() + DOWEL_OFFSET
    return [{"x": x, "z": cup_z + dz, "z_door": z_door + dz, "edge_distance": edge,
             "d": DOWEL_DIAMETER, "depth": DOWEL_DEPTH}
            for dz in (-DOWEL_SPACING / 2, DOWEL_SPACING / 2)]


def door_too_thin(thickness):
    """True if the hinge does not fit the door (thinner than 15 mm)."""
    return float(thickness) < HINGE_DOOR_MIN - 1e-6


def compute_cup_hinge_count(door_h, door_b=0):
    """Count after the Hettich table. With B > 600 mm: +1."""
    for limit, count in _HETTICH_TABLE:
        if door_h < limit:
            n = count
            break
    else:
        n = 7
    if door_b > WIDTH_LIMIT:
        n += 1
    return n


def _hole_row_for_door(door_h, z_bot, z_hole0=HOLE_ROW_START):
    """
    Door-relative hole row positions on the cabinet grid (z_hole0 + n*32,
    world Z like z_bot). Only positions at least HOLE_ROW_START away from the
    door bottom and top.
    """
    z_min_k = z_bot + HOLE_ROW_START
    z_max_k = z_bot + door_h - HOLE_ROW_START
    return [round(z - z_bot, 1) for z in hole_row_in_range(z_min_k, z_max_k + 0.01, z_hole0)]


def top_down(obj, door=None):
    """Under the roof slope the top hinge sits lower (user 2026-11-15, D258:
    64 mm, then we'll see; at the low edge of a sloped door also the height
    difference): mm, else 0."""
    try:
        import roof_slope
        return roof_slope.band_deeper(obj, door)
    except Exception:
        return 0.0


def compute_cup_hinge_positions(door_h, door_b=0, z_bot=0, used_holes=None,
                                 z_hole0=HOLE_ROW_START, top_down=0.0):
    """
    Returns a dict per hinge:
      hole1  - lower cross plate hole (from the door bottom, on the cabinet grid)
      hole2  - upper cross plate hole (from the door bottom, on the cabinet grid)
      cup_z  - cup hole centre = (hole1+hole2)/2 (from the door bottom)
    z_bot:      door bottom (world Z, like the door positions).
    z_hole0:    world Z of the first grid hole (first_hole_z), not from the floor.
    used_holes: set of Z positions in the same frame as z_bot (loose shelf
                pins) -> avoided.
    """
    n    = compute_cup_hinge_count(door_h, door_b)
    hole = _hole_row_for_door(door_h, z_bot, z_hole0)
    if len(hole) < 2:
        # door lower than one hole pair (e.g. while the height is typed):
        # no hinge fits
        return []
    used = set(round(z, 1) for z in used_holes) if used_holes else set()

    def is_free(idx):
        if not used:
            return True
        l1_k = round(z_bot + hole[idx],     1)
        l2_k = round(z_bot + hole[idx + 1], 1)
        return l1_k not in used and l2_k not in used

    # occupied heights inside the door (relative): grid holes of shelves and
    # their real support hole (fixed shelves are off the grid, D561)
    occupied_z = sorted(z - z_bot for z in used if 0 <= z - z_bot <= door_h)

    def at_margin(start, bottom):
        """Lowest / top hinge (D561, user 2026-12-02): the lowest hinge sits
        below the lowest shelf (H2), looking down for a free pair (H1); the
        top one above the highest shelf (H4). None: keep the normal pair (the
        builder moved the shelf, H3)."""
        if not occupied_z:
            return start
        if bottom:
            if hole[start + 1] < occupied_z[0]:
                return start
            for idx in range(start, -1, -1):
                if hole[idx + 1] < occupied_z[0]:
                    return idx
        else:
            if hole[start] > occupied_z[-1]:
                return start
            for idx in range(start, max_idx + 1):
                if hole[idx] > occupied_z[-1]:
                    return idx
        return start

    def next_free(start, direction, max_idx):
        idx = start
        while 0 <= idx <= max_idx:
            if is_free(idx):
                return idx
            idx += direction
        return start  # fallback: keep the original + warning

    def pair(idx):
        l1, l2 = hole[idx], hole[idx + 1]
        p = {"hole1": l1, "hole2": l2, "cup_z": round((l1 + l2) / 2, 1)}
        if not is_free(idx):
            p["warning"] = _tr("Collision with a loose shelf at Z={0:.0f}mm!").format(round(z_bot + l1, 0))
        return p

    # lowest cross plate: hole[CROSS_PLATE_IDX] + hole[CROSS_PLATE_IDX+1]
    bot_idx = min(CROSS_PLATE_IDX, len(hole) - 2)
    # highest cross plate: hole[-2] + hole[-1]
    top_idx = len(hole) - 2

    max_idx = len(hole) - 2

    if top_idx <= bot_idx:
        bot_idx = 0
        top_idx = max_idx
        if top_idx <= 0:
            r = [pair(0)] * n
            r[0]["warning"] = _tr("Only 1 hole pair available – check the hinge position!")
            return r

    # top hinge lower (roof slope, D258), on the grid
    steps = int(round(float(top_down or 0) / HOLE_ROW_RASTER)) if top_down else 0
    if steps:
        top_idx = max(bot_idx + 1, top_idx - steps)

    # collision avoidance (D561): search towards the edge, never past a shelf
    bot_idx = at_margin(bot_idx, True)
    top_idx = at_margin(top_idx, False)

    if n == 1:
        mid = (bot_idx + top_idx) // 2
        return [pair(next_free(mid, +1, max_idx))]

    bot_center = (hole[bot_idx] + hole[bot_idx + 1]) / 2
    top_center = (hole[top_idx] + hole[top_idx + 1]) / 2
    distance    = top_center - bot_center

    if distance < MIN_DISTANCE:
        bot_idx = at_margin(0, True)
        top_idx = at_margin(max_idx, False)
        bot_center = (hole[bot_idx] + hole[bot_idx + 1]) / 2
        top_center = (hole[top_idx] + hole[top_idx + 1]) / 2
        distance    = top_center - bot_center

    if n == 2:
        result = [pair(bot_idx), pair(top_idx)]
        if distance < MIN_DISTANCE:
            result[0]["warning"] = _tr("Distance {0:.0f}mm < {1:.0f}mm minimum!").format(distance, MIN_DISTANCE)
        return result

    # n >= 3: first + last fixed, the middle ones evenly between: target height
    # per hinge, then the next free hole pair (user 2026-11-13: before they sat
    # right next to the lowest/highest)
    middle_candidates = [i for i in range(bot_idx + 2, top_idx - 1) if is_free(i)]
    n_extra = n - 2
    middle = lambda i: (hole[i] + hole[i + 1]) / 2
    selected_middle = []
    for k in range(1, n_extra + 1):
        target = bot_center + distance * k / (n_extra + 1)
        free = [i for i in middle_candidates
                if all(abs(i - j) >= 2 for j in selected_middle)]
        if not free:
            break
        selected_middle.append(min(free, key=lambda i: abs(middle(i) - target)))
    selected_middle.sort()

    return [pair(bot_idx)] + [pair(i) for i in selected_middle] + [pair(top_idx)]


# ── Hinges set by hand (point 3, user 2026-12-02, S1-S11, D563-D565) ────────
# Value = cup centre from the door's bottom edge (S3, D565). "grid": the
# centre of a hole pair on the 32 grid; "free": any value, the plate gets its
# own holes +-16 (D564, cross and linear). The hinge wins over shelves
# (D563): the builder moves the shelf (interior_builder._hinge_space).
BOARD_HALF = HOLE_ROW_RASTER / 2          # plate holes +-16 around the cup
MIN_BAND_DISTANCE = 2 * HOLE_ROW_RASTER     # 64: the plates must not touch (S6)
OWN_KINDS = ("grid", "free")
# no hinges at all (user 2026-12-29, H1-H3): a door mounted on the door of an
# appliance (fridge); no cup or dowel holes, no mounting plate, no hinge in
# the parts list
NONE_KIND = "none"


def without_hinges(own):
    return isinstance(own, dict) and own.get("kind") == NONE_KIND


def band_limits(door_h):
    """Lowest / highest cup centre from the door bottom (S6): the plate holes
    keep HOLE_ROW_START from both door edges."""
    return HOLE_ROW_START + BOARD_HALF, float(door_h) - HOLE_ROW_START - BOARD_HALF


def raster_middle(door_h, z_bot, z_hole0=HOLE_ROW_START):
    """Cup centres of every hole pair on the grid (from the door bottom)."""
    hole = _hole_row_for_door(door_h, z_bot, z_hole0)
    return [round((a + b) / 2, 1) for a, b in zip(hole, hole[1:])]


def own_check(door_h, z_bot, z_hole0, own):
    """-> (sorted cup centres, None) or (None, reason). Raster values snap to
    the nearest hole pair."""
    if not isinstance(own, dict) or own.get("kind") not in OWN_KINDS:
        return None, _tr("No setting of its own.")
    try:
        zs = sorted(float(v) for v in own.get("z") or [])
    except (TypeError, ValueError):
        return None, _tr("A value is not a number.")
    if not zs:
        return None, _tr("There is no hinge.")
    if own["kind"] == "grid":
        middle = raster_middle(door_h, z_bot, z_hole0)
        if not middle:
            return None, _tr("The door is too low.")
        zs = [min(middle, key=lambda m: abs(m - v)) for v in zs]
    else:
        zs = [round(v * 2) / 2 for v in zs]
    lo, hi = band_limits(door_h)
    if zs[0] < lo - 0.01 or zs[-1] > hi + 0.01:
        return None, _tr("A hinge lies outside the door.")
    if any(b - a < MIN_BAND_DISTANCE - 0.01 for a, b in zip(zs, zs[1:])):
        return None, _tr("The hinges are too close. At least {0:.0f} mm.").format(MIN_BAND_DISTANCE)
    return zs, None


def own_positions(door_h, z_bot, z_hole0, own, used_holes=None):
    """Same dicts as compute_cup_hinge_positions for hinges set by hand, or
    None when the setting no longer fits the door (S8: back to auto)."""
    zs, _reason = own_check(door_h, z_bot, z_hole0, own)
    if zs is None:
        return None
    used = [round(z, 1) for z in (used_holes or ())]
    out = []
    for i, z in enumerate(zs):
        p = {"hole1": round(z - BOARD_HALF, 1), "hole2": round(z + BOARD_HALF, 1), "cup_z": z}
        in_away = [b for b in used if abs(b - (z_bot + z)) < HOLE_ROW_RASTER - 0.01]
        if in_away:
            p["warning"] = _tr("Shelf in the way at Z={0:.0f}mm!").format(min(in_away))
        elif i and z - zs[i - 1] < MIN_DISTANCE:
            p["warning"] = _tr("Distance {0:.0f}mm < {1:.0f}mm recommended").format(z - zs[i - 1], MIN_DISTANCE)
        out.append(p)
    return out


# ── The one truth per door (D383/D384, user 2026-11-25) ─────────────────────
# Drawing, 3D, build list and export read ONLY here: which door, on which
# board, which face, which plate, where every cup and every plate hole sits.
# They only convert into their own coordinates. Everything in the cabinet
# system: x to the right, y from the cabinet front edge backwards, z up
# (with plinth, like the door positions).

def doors(obj):
    """All doors of the cabinet (interior_builder, the only source). Empty if
    there are none or the tree can't be read."""
    try:
        from interior_builder import get_interior_door_positions
        return get_interior_door_positions(obj) or []
    except Exception:
        return []


def used_holes(obj, build_list=None):
    """Occupied grid holes (world Z) the mounting plates avoid:
      fixed : fixed shelves (fixed and fixed-position shelves), on every board
              as before (R7);
      faces : {(part_id, face): set} per adjustable shelf every grid hole in
              its real thickness (D398, D407), only on its board and face (R1
              new, R2). Source: shelf_supports.shelves from the finished build
              (build_list, else obj.BuildList).
    Extra holes of the shelves don't count, they avoid the plate (R5, B)."""
    fixed = set()
    try:
        from interior_builder import get_interior_used_hole_positions
        fixed |= get_interior_used_hole_positions(obj)
    except Exception:
        pass
    faces = {}
    try:
        import shelf_supports
        z0 = first_hole_z(obj)
        for bo in shelf_supports.shelves(obj, build_list):
            amount = faces.setdefault((bo["part_id"], bo["face"]), set())
            # from the own hole to the top of the shelf (D398, D420)
            amount.update(hole_row_in_range(float(bo["hole_z"]), float(bo["z"]) + float(bo["thickness"]), z0))
            amount.add(round(float(bo["hole_z"]), 1))     # off the grid for fixed shelves (D561)
    except Exception:
        pass
    return {"fixed": fixed, "faces": faces}


def _occupied_for(used, part_id, face):
    """The occupied holes that count for a plate on this board."""
    used = used or {}
    return set(used.get("fixed", ())) | set(used.get("faces", {}).get((part_id, face), ()))


def hinge_part(door):
    """Board the door hangs on: from the door, else the side on the hinge side."""
    din = door.get("din", "DIN L")
    return door.get("hinge_part") or ("side_left" if din == "DIN L" else "side_right")


def _door_location(obj):
    location = str(obj.DoorPosition)
    thickness = float(obj.DoorThickness)
    return location, thickness, setback(obj)


def door_hardware(obj, door, used=None):
    """Everything about the cup hinges of one door. door: an entry from doors().
    used: used_holes(obj), fetch once for several doors.
    Call after the build: the shelves come from the build list (P2).

    Returns (plain values, goes into the export like this):
      front_id, label, din, hinge_part,
      face           "+x" (DIN L: right face of the board) or "-x",
      door           {x_start, z_bot, w, h} of the finished door,
      mounting_plate "cross" or "linear",
      hinges         per hinge {cup, plate, warning?}:
        cup    {x, z, z_door (from the door bottom), edge_distance, d, depth,
                dowels: 2x {x, z, z_door, edge_distance, d, depth}}
        plate  {type, holes: [{y, z, d, depth}]}
    """
    if used is None:
        used = used_holes(obj)
    din = door.get("din", "DIN L")
    left = din == "DIN L"
    occupied = _occupied_for(used, hinge_part(door), "+x" if left else "-x")
    x_start = float(door.get("x_start", 0) or 0)
    z_bot = float(door.get("z_bot", 0) or 0)
    w = float(door.get("w", 0) or 0)
    h = float(door.get("h", 0) or 0)
    location, thickness, rs = _door_location(obj)
    board = mounting_plate(obj)
    ky = cross_plate_y(location, thickness, rs)
    lin = linear_y(location, thickness, rs)
    edge = cup_middle()
    cup_x = x_start + edge if left else x_start + w - edge

    def hole(y, z):
        return {"y": y, "z": z, "d": BOARD_HOLE_D, "depth": BOARD_HOLE_DEPTH}

    own = door.get("hinges")
    if without_hinges(own):
        positions, kind = [], NONE_KIND
    else:
        positions = own_positions(h, z_bot, first_hole_z(obj), own, occupied) if own else None
        kind = own.get("kind") if positions is not None else "auto"
    if positions is None:
        positions = compute_cup_hinge_positions(h, w, z_bot=z_bot, used_holes=occupied,
                                                  z_hole0=first_hole_z(obj),
                                                  top_down=top_down(obj, door))
    bands = []
    for p in positions:
        z_door = float(p["cup_z"])
        z = z_bot + z_door
        if board == "linear":
            holes = [hole(y, z) for y in lin]
        else:
            holes = [hole(ky, z_bot + float(p["hole1"])), hole(ky, z_bot + float(p["hole2"]))]
        band = {"cup": {"x": cup_x, "z": z, "z_door": z_door, "edge_distance": edge,
                         "d": CUP_DIAMETER, "depth": CUP_DEPTH,
                         "dowels": dowels(cup_x, z, z_door, left)},
                "board": {"type": board, "holes": holes}}
        if p.get("warning"):
            band["warning"] = p["warning"]
        bands.append(band)
    return {"front_id": door.get("front_id"), "label": door.get("label", ""),
            "din": din, "hinge_part": hinge_part(door),
            "face": "+x" if left else "-x",
            "door": {"x_start": x_start, "z_bot": z_bot, "w": w, "h": h},
            "mounting_plate": board, "hinge_list": bands,
            # point 3: where the door lives in the tree and how its hinges are set
            "path": door.get("path"), "key": door.get("key"),
            "kind": kind, "custom_discarded": bool(own) and kind == "auto"}


def cup_hinges(obj, build_list=None):
    """door_hardware() for every door of the cabinet."""
    list_ = doors(obj)
    if not list_:
        return []
    used = used_holes(obj, build_list)
    return [door_hardware(obj, t, used) for t in list_]


def build_list_entries(obj, build_list):
    """Cup hinges and mounting plates as plain build list entries (no
    geometry), as many as really set and the chosen plate (D387).
    build_list: the finished build, without these entries."""
    out = []
    for tb in cup_hinges(obj, build_list):
        board = _tr("Mounting plate linear") if tb["mounting_plate"] == "linear" else _tr("Cross plate")
        for band in tb["hinge_list"]:
            for label in (_tr("Cup hinge Ø{0:g}").format(band["cup"]["d"]), board):
                out.append({"label": label, "type": "door", "piece": "hardware", "front_id": tb["front_id"],
                            "l": 0, "b": 0, "d": 0})
    return out
