"""
connectors.py - connectors (Clamex/Lamello/dowel/Minifix/...) per
cabinet joint (corner, divider side/board, shelf/loose shelf support).

Concept (like hinge_calc.py):
  - Every "joint" is the meeting point of two panels, identified by a
    stable joint_id string. The corners can be enumerated in a fixed
    way (enumerate_cabinet_joints); shelf/loose shelf supports are
    created additionally, directly in the existing part loops (see
    geometry_builder.py / interior_builder.py). Only the helper
    functions for that live here.
  - Type + parameters (count/distances/height) are purely global catalog
    values in settings.json ("connectors.types.<type>"), resolved per
    category ("connectors.default_type_<category>").
  - Per cabinet, every joint_id can override SINGLE fields (type, height,
    ...), stored as a JSON dict {joint_id: {field: value}} in the
    property "ConnectorOverrides". A field that is not in the dict for a
    joint_id follows the global catalog value live (no sync needed,
    since nothing is baked onto the object here: pure metadata, no
    geometry).
"""
import json
import re

import settings as ES
import connector_catalog
import side_length
import rails
import part_names
import i18n

_tr = i18n.translator("connectors")

# Types and their hardware data (sizes, depths) live in
# connector_catalog.py (round N, N1)
CONNECTOR_TYPES = connector_catalog.TYPES_LIST

_PARAMETER_FIELDS = (
    "size", "count", "guide_mm", "distance_front_mm", "distance_back_mm",
    "height_mode", "height_value_mm", "drill_side",
    "dowel", "dowel_distance_mm", "dowel_size", "screw", "screw_size",
)

# "Show connectors in 3D" (round N2, D64): per file like the dovetails (D16),
# off = no solids, no cost
IN_3D_PATH = "display.connectors_3d"


def in_3d(doc):
    import project
    return bool(project.get(doc, IN_3D_PATH, False))


HEIGHT_MODES = ["centred", "distance_from_bottom", "distance_from_top"]
HEIGHT_MODES_LABEL = {
    "centred": _tr("Centred in the board"),
    # measured from the inner face of the adjoining board (user 2026-11-10:
    # "from bottom/top" does not fit standing boards and the bottom);
    # the keys stay, only the texts are new
    "distance_from_bottom": _tr("Distance from the inner face"),
    "distance_from_top": _tr("Distance from the outer face"),
}


# Joint in the mitre between the straight and the sloped top (D434)
KINK_ID = "Knick_Ob"


def enumerate_cabinet_joints(obj=None):
    """
    Corners (top/bottom x left/right). Without obj, all four corners with
    panels, unlike shelf/loose shelf joints (which come additionally from
    the build loops, see the module docstring).
    With obj only for parts that exist (round T, user 2026-11-11): a
    side/panel "none" has no corners, rails get their own corners each
    ("corner_top_left#front"), which inherit the connector of the replaced
    panel (D116).
    """
    joints = _all_cabinet_joints()
    if obj is None:
        return joints
    sides = {"side_left": str(getattr(obj, "LeftSideKind", "board")) != "none",
              "side_right": str(getattr(obj, "RightSideKind", "board")) != "none"}
    zones = {"top": rails.zone(obj, True), "bottom": rails.zone(obj, False)}
    out = []
    for j in joints:
        board = next((n for n in j["panels"] if n in zones), None)
        side = next((n for n in j["panels"] if n in sides), None)
        if side is not None and not sides[side]:
            continue
        z = zones.get(board)
        if z is None or z["type"] == "board":
            out.append(j)
            continue
        for t in z["parts"]:
            out.append({
                "joint_id": f"{j['joint_id']}#{t['position']}", "category": "cabinet",
                "label": f"{part_names.name(t['part_id'])} – {part_names.name(side)}", "panels": (t["part_id"], side),
                "inherits": j["joint_id"], "across_mm": t["height"],
                "upright": bool(t["upright"])})
    return out


def _all_cabinet_joints():
    return [
        {"joint_id": "corner_top_left", "category": "cabinet",
         "label": _tr("Top – left side"), "panels": ("top", "side_left")},
        {"joint_id": "corner_top_right", "category": "cabinet",
         "label": _tr("Top – right side"), "panels": ("top", "side_right")},
        {"joint_id": "corner_bottom_left", "category": "cabinet",
         "label": _tr("Bottom – left side"), "panels": ("bottom", "side_left")},
        {"joint_id": "corner_bottom_right", "category": "cabinet",
         "label": _tr("Bottom – right side"), "panels": ("bottom", "side_right")},
    ]


def compute_positions(length_mm, count, distance_front_mm, distance_back_mm):
    """
    Positions along a joint (from the front edge = 0): first
    connector at distance_front_mm, last at (length_mm - distance_back_mm),
    evenly spread in between. count<=1 gives the middle.
    """
    count = int(count)
    start = float(distance_front_mm)
    end = float(length_mm) - float(distance_back_mm)
    if count <= 0:
        return []
    if count == 1:
        return [round((start + end) / 2, 1)]
    step = (end - start) / (count - 1)
    return [round(start + i * step, 1) for i in range(count)]


def _overrides_read(obj):
    try:
        raw = getattr(obj, "ConnectorOverrides", "") or "{}"
        data = json.loads(raw)
        return data if isinstance(data, dict) else {}
    except (ValueError, TypeError):
        return {}


def _overrides_write(obj, overrides):
    if hasattr(obj, "ConnectorOverrides"):
        obj.ConnectorOverrides = json.dumps(overrides, ensure_ascii=False)


def _catalog_typ(typ, size=""):
    """Catalog row for a connector type in one size: code defaults
    from connector_catalog, with the values from settings.json on
    top. Types with sizes have their values per size
    (connectors.types.<type>.sizes.<size>, user 2026-11-11: "change
    to 8x40 and the abstand stays at 55, that is weird"), types without
    sizes directly under connectors.types.<type>."""
    row = dict(connector_catalog.data(typ).get("values", {}))
    if connector_catalog.data(typ).get("internal"):
        return row        # part of "Dowel / screw": its values come from there
    if connector_catalog.sizes(typ):
        own = ES.get(f"connectors.types.{typ}.sizes.{size}", {}) if size else {}
    else:
        own = ES.get(f"connectors.types.{typ}", {})
    row.update({k: v for k, v in (own or {}).items() if k in _PARAMETER_FIELDS})
    row.pop("size", None)
    return row


def selected_size(typ, thickness):
    """Default size of a type: the one chosen in the settings
    (connectors.types.<type>.size), otherwise by board thickness or the
    catalog default ("" in the settings = by thickness)."""
    g = ES.get(f"connectors.types.{typ}.size")
    if g in connector_catalog.sizes(typ):
        return g
    return connector_catalog.standard_size(typ, thickness)


# Default of this cabinet per category (W6/D353, user 2026-11-24): lives
# in ConnectorOverrides under this key, next to the joint_ids
STANDARD = "_cabinet"


def standard_typ(category):
    """Type of a category without its own choice: adjustable shelves always
    shelf supports (D421), otherwise connectors.default_type_<category>."""
    if category == "shelf":
        return connector_catalog.SHELF_TYP
    typ = ES.get(f"connectors.default_type_{category}", CONNECTOR_TYPES[0])
    return typ if typ in CONNECTOR_TYPES else CONNECTOR_TYPES[0]


def with_standard(all_, joint_id, category):
    """A joint's own values on top of the cabinet default. If the joint has
    a different type than the default, the default does not apply to it
    (size, count, distances belong to the type)."""
    own = dict(all_.get(joint_id) or {})
    if joint_id == KINK_ID:
        # Mitre at the kink (D434 R2): without its own choice a Lamello, not
        # the cabinet default
        own.setdefault("type", connector_catalog.MITRE_SUBSTITUTE)
        return own
    std = dict(((all_.get(STANDARD) or {}).get(category)) or {})
    if not std:
        return own
    std_typ = std.get("type", standard_typ(category))
    if "type" in own and own["type"] != std_typ:
        return own
    std.update(own)
    return std


def at_slope(obj, joint):
    """Does the joint sit on a top that slopes to the left or right at its
    position (roof slope at the side, top "sloped", or corner cut off)?
    Then it meets the side at an angle (D425 R2)."""
    jid = str(joint.get("joint_id", ""))
    # some readers only pass joint_id and category (part_features): the
    # upper corners are corner_top_*, inner joints at the top carry it in their id
    if "top" not in (joint.get("panels") or ()) and not jid.startswith("corner_top_") \
            and "top" not in re.split(r"::|#", jid):
        return False
    # Position of the joint along the width: upper corners at the sides,
    # inner parts at their location
    if jid.startswith("corner_top_right"):
        x = float(getattr(obj, "Width", 0) or 0)
    elif jid.startswith("corner_top_"):
        x = 0.0
    else:
        pos = joint.get("pos")
        x = float(pos[0]) if isinstance(pos, (list, tuple)) and pos else None
    try:
        import roof_slope
        if x is None:
            return bool(roof_slope.sideways(obj)) and not roof_slope.lid_straight(obj)
        return bool(roof_slope.lid_sloped_at(obj, x))
    except Exception:
        return False


def resolve(obj, joint):
    """
    Resolves type + parameters for a joint: category default type ←
    its catalog row ← individual overrides of this joint_id (any subset
    of the fields, "type" included; if "type" is overridden, its OWN
    catalog row is taken as the new base first, before the other fields
    of the joint are laid on top).
    Returns {"type", "count", "distance_front_mm", "distance_back_mm",
    "height_mode", "height_value_mm"}.
    """
    all_ = _overrides_read(obj)
    # Rail: the values of its corner, shared by front and back
    # (D116, user 2026-11-11); below that the cabinet default (W6)
    overrides = with_standard(all_, joint.get("inherits") or joint["joint_id"], joint["category"])
    if str(joint.get("joint_id", "")) == KINK_ID:
        mitre = True                          # mitre at the kink (D434)
    else:
        mitre = joint["mitre"] if "mitre" in joint else at_slope(obj, joint)
    selected = "type" in (all_.get(joint.get("inherits") or joint["joint_id"]) or {})
    # Count typed in at this joint (for rails and the sloped piece: at
    # their corner, their values live there): stays (D438)
    own_count = "count" in (all_.get(joint.get("inherits") or joint["joint_id"]) or {})
    return resolve_from_override(overrides, joint["category"],
                                float(getattr(obj, "CabinetThickness", 19) or 19), mitre=mitre,
                                typ_selected=selected, count_own=own_count)


def resolve_from_override(override_entry, category, thickness=19.0, mitre=False,
                         typ_selected=True, count_own=False):
    """Pure variant of resolve() without a FreeCAD object: takes a single
    override entry directly (subset of _PARAMETER_FIELDS, "type"
    included) instead of reading it from obj.ConnectorOverrides.
    For live editing in connector_widget.py, which must NOT have written
    to the FreeCAD object yet (Cancel must be able to discard).
    resolve(obj, joint) delegates here once the override is read."""
    typ = override_entry.get("type", standard_typ(category))
    if category == "shelf":
        typ = connector_catalog.SHELF_TYP      # no choice (D421)
    family = None
    if typ == connector_catalog.FAMILY:
        family, typ, override_entry = _family_part(override_entry, thickness)
    # sloped corner: only types that hold at an angle, otherwise Lamello (D425)
    replaced = None
    if mitre and not connector_catalog.mitre_allowed(typ):
        replaced, typ = typ, connector_catalog.MITRE_SUBSTITUTE

    # Size first: own choice, otherwise the default from the settings or
    # by board thickness (N1); unknown -> default. The size's values lie
    # below, the corner's own values on top.
    size = override_entry.get("size")
    if size not in connector_catalog.sizes(typ):
        size = selected_size(typ, thickness)
    result = {"type": typ}
    result.update(_catalog_typ(typ, size))
    for field in _PARAMETER_FIELDS:
        if field in override_entry:
            result[field] = override_entry[field]
    result["size"] = size
    if connector_catalog.without(typ):
        result["count"] = 0              # glue only (D432)
    # Height in the board: for Minifix & co. the system sets it (user
    # 2026-11-10: "that does not work for eg minifix")
    fixed = connector_catalog.fixed_height(typ, thickness)
    if fixed is not None:
        result["height_mode"], result["height_value_mm"] = fixed
        # Minifix/Cabineo drilled from outside: height from the outer face
        if typ in ("minifix", "cabineo") and result.get("drill_side") == "outer":
            result["height_mode"] = "distance_from_top"
    result["height_free"] = fixed is None
    result["warning"] = connector_catalog.warning(typ, result["size"], thickness)
    if connector_catalog.dowel_option(typ):
        # dowel beside the screw/Minifix (user 2026-12-27): a size of the dowel
        if result.get("dowel_size") not in connector_catalog.sizes("dowel"):
            result["dowel_size"] = connector_catalog.standard_size("dowel", thickness)
        if result.get("dowel") and not result["warning"]:
            result["warning"] = connector_catalog.warning("dowel", result["dowel_size"], thickness)
    if replaced and typ_selected:
        # only if the type is chosen at this corner itself; the default
        # silently becomes a Lamello at the sloped corner (user 2026-11-26)
        result["warning"] = (_tr("{0} does not work at the slanted corner. A Lamello sits here.")
                               ).format(connector_catalog.label(replaced))
    result["mitre"] = bool(mitre)
    # Count from the guide value and the length (D439, connector_section.
    # count_for); a count typed in at the joint stays (D438)
    result["count_own"] = bool(count_own) and "count" in override_entry
    if family:
        # what the editor shows: the chosen type and its tick boxes
        result["family"] = family
        for field in ("dowel", "screw", "dowel_size", "screw_size", "dowel_distance_mm"):
            result.setdefault(field, override_entry.get(field))
        result["dowel"], result["screw"] = override_entry["dowel"], override_entry["screw"]
    return result


def _family_part(entry, thickness):
    """"Dowel / screw" (user 2026-12-27, E1-E4): from the tick boxes the type
    the build works with: only Dübel -> "dowel" in dowel_size, Schraube ->
    "screw" in screw_size, both -> the dowel beside every screw. Neither
    ticked -> without connector. The values of connectors.types.dowel_screw
    lie below the joint's own. Returns (family, type, entry)."""
    fam = connector_catalog.FAMILY
    own = dict(_catalog_typ(fam))
    own.update(entry)
    own["dowel"], own["screw"] = bool(own.get("dowel")), bool(own.get("screw"))
    for field, part in (("dowel_size", "dowel"), ("screw_size", "screw")):
        if own.get(field) not in connector_catalog.sizes(part):
            own[field] = connector_catalog.standard_size(part, thickness)
    if not own["dowel"] and not own["screw"]:
        return fam, connector_catalog.WITHOUT, own
    part = "screw" if own["screw"] else "dowel"
    own["size"] = own[part + "_size"]
    return fam, part, own


def designation(values):
    """Type with size, e.g. "Lamello (Biskuit) 20" or "Dowel 8x40"."""
    g = values.get("size")
    name = connector_catalog.label(values["type"])
    name = f"{name} {g}" if g else name
    if connector_catalog.with_dowel(values):
        name += _tr(" + dowel {0}").format(values.get("dowel_size", ""))
    return name


def positions_cabinet_joints(obj):
    """
    Schematic X/Z positions (front view, width x height from the cabinet
    bottom) for the corners, for a marker overview
    (connector_widget.py), not for exact CAM drill positions (those come
    with the real boring/slot geometry of a later phase, see the module
    docstring). Shelf/loose shelf supports are NOT included (no position
    calculation for them so far, see connector_widget.py).
    """
    b = float(getattr(obj, "Width", 0) or 0)
    h = float(getattr(obj, "Height", 0) or 0)

    pos = {
        "corner_top_left": (0.0, h), "corner_top_right": (b, h),
        "corner_bottom_left": (0.0, 0.0), "corner_bottom_right": (b, 0.0),
    }
    for j in enumerate_cabinet_joints(obj):
        if j.get("inherits") in pos:
            pos[j["joint_id"]] = pos[j["inherits"]]
    return pos


def ins_cabinet_system(joint, uk):
    """Joint from a builder (world height, plinth/feet included) in cabinet
    coordinates: 0 = cabinet bottom, like panel_geometry and
    positions_cabinet_joints (user 2026-11-11, D101: the plinth is only
    an offset towards -z). uk = hinge_calc.cabinet_uk_z(obj). It is added
    back exactly once: for the 3D solids."""
    if not uk:
        return joint
    j = dict(joint)
    if j.get("pos") is not None:
        x, z = j["pos"]
        j["pos"] = (x, z - uk)
    if j.get("beam") is not None:
        x0, z0, x1, z1 = j["beam"]
        j["beam"] = (x0, z0 - uk, x1, z1 - uk)
    if j.get("kink"):
        k = dict(j["kink"])
        for n in ("outer", "inner"):
            k[n] = [k[n][0], k[n][1] - uk]
        j["kink"] = k
    return j


def depths_ranges(obj, list_=None):
    """{part_id: (y0, y1, core_y0, core_y1)}: depth position (from the cabinet
    front edge) of every board from obj.BuildList (bounds.o + bounds.size
    = core), y0/y1 finished with edge band front/back (D92: dimensions from
    the finished edge). A divider side ends e.g. in front of the back
    panel; the connector positions then count from its back edge (user
    2026-11-11: "the lamello sits only half in the side"). Without size the
    board is missing. list_ = build list under construction (otherwise
    the stored one)."""
    if list_ is not None:
        raw = list_
    else:
        try:
            raw = json.loads(getattr(obj, "BuildList", "") or "[]")
        except (ValueError, TypeError):
            return {}
    out = {}
    for p in raw if isinstance(raw, list) else []:
        if p.get("shape") not in ("board", "bounds") or p.get("type") in (
                "lipping", "door_lipping", "connectors", "connector_joint"):
            continue
        r = p.get("bounds") or {}
        o, m = r.get("o"), r.get("size")
        if not (isinstance(o, (list, tuple)) and isinstance(m, (list, tuple))
                and len(o) == 3 and len(m) == 3):
            continue
        tid = p.get("part_id") or p.get("label")
        k0, k1 = float(o[1]), float(o[1]) + float(m[1])
        yv = r.get("y")
        if isinstance(yv, (list, tuple)) and len(yv) == 3 and abs(float(yv[1])) < 1.0 - 1e-6:
            # sloped board (slope at the back): the bounds are the whole
            # sloped panel before the cut at the mitre; the real depth
            # comes from the corners of the cut board (D436)
            ys = [float(e[1]) for e in (p.get("corners") or [])]
            if ys:
                k0, k1 = min(ys), max(ys)
            else:
                k0, k1 = sorted((float(o[1]), float(o[1]) + float(m[1]) * float(yv[1])))
        edges = p.get("edges") or {}

        def band(name):
            e = edges.get(name) or {}
            try:
                return float(e.get("thickness", 0) or 0) if e.get("active") else 0.0
            except (ValueError, TypeError):
                return 0.0
        if tid and tid not in out:
            out[tid] = (k0 - band("front"), k1 + band("back"), k0, k1)
    return out


def panel_outlines(obj):
    """{part_id: [(x, z)]}: front outline of the cabinet boards that are not
    rectangles (sloped top, "top sloped", D429), from the corners
    in the build list (roof slope), from the cabinet bottom. Convex hull."""
    import hinge_calc
    try:
        raw = json.loads(getattr(obj, "BuildList", "") or "[]")
    except (ValueError, TypeError):
        return {}
    uk = hinge_calc.cabinet_uk_z(obj)
    out = {}
    for p in raw if isinstance(raw, list) else []:
        if p.get("type") != "cabinet" or not p.get("corners") or not p.get("part_id"):
            continue
        pts = sorted({(round(float(e[0]), 2), round(float(e[2]) - uk, 2)) for e in p["corners"]})
        hull = _hull(pts)
        sloped = any(abs(a[0] - b[0]) > 0.5 and abs(a[1] - b[1]) > 0.5
                      for a, b in zip(hull, hull[1:] + hull[:1]))
        if sloped:
            out[p["part_id"]] = hull
    return out


def _hull(pts):
    """Convex hull (monotone chain), counter-clockwise."""
    if len(pts) < 3:
        return list(pts)

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
    bottom, top = [], []
    for q in pts:
        while len(bottom) >= 2 and cross(bottom[-2], bottom[-1], q) <= 0:
            bottom.pop()
        bottom.append(q)
    for q in reversed(pts):
        while len(top) >= 2 and cross(top[-2], top[-1], q) <= 0:
            top.pop()
        top.append(q)
    return bottom[:-1] + top[:-1]


def panel_geometry(obj):
    """
    Real side/bottom/top rectangles (front view, X0/Z0/X1/Z1) for
    the schematic drawing in connector_widget.py,
    taking the corner joint into account (CornerJointTopLeft/TopRight/
    BottomLeft/BottomRight, "side through"/"bottom through"), NOT simply
    full height/width for both panel pairs (bug 2026-08-26: before, both
    were ALWAYS drawn full, bottom/top were painted last and made the
    sides look "continuous" at the corner, regardless of the real
    construction: exactly mirrored to the default "side through", where
    the SIDES run through and bottom/top sit between them).
    Mirrors geometry_builder.py's _side_z_h()/_bottom_x() exactly (same
    formula, here only for the front view instead of real shape geometry).
    """
    b = float(getattr(obj, "Width", 0) or 0)
    h = float(getattr(obj, "Height", 0) or 0)
    s = float(getattr(obj, "CabinetThickness", 19) or 19)
    ob_d = float(getattr(obj, "TopThickness", s) or s)
    ub_d = float(getattr(obj, "BottomThickness", s) or s)
    ob_corner_l = str(getattr(obj, "CornerJointTopLeft", "side_through"))
    ob_corner_r = str(getattr(obj, "CornerJointTopRight", "side_through"))
    ub_corner_l = str(getattr(obj, "CornerJointBottomLeft", "side_through"))
    ub_corner_r = str(getattr(obj, "CornerJointBottomRight", "side_through"))

    top_red_l = ob_d if ob_corner_l != "side_through" else 0.0
    bot_red_l = ub_d if ub_corner_l != "side_through" else 0.0
    top_red_r = ob_d if ob_corner_r != "side_through" else 0.0
    bot_red_r = ub_d if ub_corner_r != "side_through" else 0.0

    # Sides with their own thickness like geometry_builder (problem 2026-08-27)
    sl = float(getattr(obj, "LeftSideThickness", s) or s)
    sr = float(getattr(obj, "RightSideThickness", s) or s)
    ub_x0 = sl if ub_corner_l == "side_through" else 0.0
    ub_x1 = b - (sr if ub_corner_r == "side_through" else 0.0)
    ob_x0 = sl if ob_corner_l == "side_through" else 0.0
    ob_x1 = b - (sr if ob_corner_r == "side_through" else 0.0)

    vu_l, vo_l = side_length.extension(obj, "left")
    vu_r, vo_r = side_length.extension(obj, "right")

    out = {
        "side_left":  (0.0, bot_red_l - vu_l, sl, h - top_red_l + vo_l),
        "side_right": (b - sr, bot_red_r - vu_r, b, h - top_red_r + vo_r),
        "bottom":        (ub_x0, 0.0, ub_x1, ub_d),
        "top":       (ob_x0, h - ob_d, ob_x1, h),
    }
    # Rails (round T): same width as the panel they replace,
    # standing ones reach their width into the cabinet
    for top, (x0, x1) in ((True, (ob_x0, ob_x1)), (False, (ub_x0, ub_x1))):
        for t in rails.zone(obj, top)["parts"]:
            if t["position"] is not None:
                out[t["part_id"]] = (x0, h - t["height"], x1, h) if top else (x0, 0.0, x1, t["height"])
    # Roof slope (D425): a side under the slope is shorter; its
    # real top edge from the last build (bounds of the cut side)
    for name, top in _cut_sides(obj).items():
        x0, z0, x1, z1 = out[name]
        if top < z1 - 0.05:
            out[name] = (x0, z0, x1, top)
    return out


def _cut_sides(obj):
    """{side: top edge from the cabinet bottom} of the sides that the roof
    slope has cut (entry with contour, slopes or corners)."""
    import json
    try:
        sl = json.loads(getattr(obj, "BuildList", "") or "[]")
    except (ValueError, TypeError):
        return {}
    out = {}
    uk = None
    for p in sl if isinstance(sl, list) else []:
        if not isinstance(p, dict) or p.get("part_id") not in ("side_left", "side_right") \
                or p.get("type") != "cabinet" \
                or not (p.get("contour") or p.get("slopes") or p.get("corners")):
            continue
        r = p.get("bounds") or {}
        o, m = r.get("o"), r.get("size")
        if not (isinstance(o, (list, tuple)) and isinstance(m, (list, tuple)) and len(o) == 3 and len(m) == 3):
            continue
        if uk is None:
            import hinge_calc
            uk = hinge_calc.cabinet_uk_z(obj)
        out[p["part_id"]] = float(o[2]) + float(m[2]) - uk
    return out


def height_position_mm(height_mode, height_value_mm, thickness):
    """Resolves height mode + value into an absolute position (mm) within the
    panel thickness, from a reference face ("face A", t=0), for the
    technical detail drawing. Purely schematic: which of the two panel
    faces is really "A" (e.g. visible side or load-bearing side) is not
    modelled without real connector geometry (see module docstring,
    deferred). Consistent for "distance_from_bottom" (from face A) and
    "distance_from_top" (from face B, i.e. thickness - value)."""
    thickness = float(thickness)
    value = float(height_value_mm or 0)
    if height_mode == "distance_from_top":
        return max(0.0, min(thickness, thickness - value))
    if height_mode == "distance_from_bottom":
        return max(0.0, min(thickness, value))
    return thickness / 2.0


def set_override(obj, joint_id, field, value):
    """Sets a single overridden field for a joint_id (or removes the
    joint_id completely if no field is left afterwards)."""
    overrides = _overrides_read(obj)
    entry = dict(overrides.get(joint_id, {}))
    if value is None:
        entry.pop(field, None)
    else:
        entry[field] = value
    if entry:
        overrides[joint_id] = entry
    else:
        overrides.pop(joint_id, None)
    _overrides_write(obj, overrides)
