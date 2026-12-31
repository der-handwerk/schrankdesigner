"""
interior_builder.py - builds interior shapes from a tree structure.

Node format (JSON dict):
  {
    "divider":    null | { "type", "lw_a", "lw_b", "thickness", "edges", "rv", "rh" },
    "sub_a":      null | { ... },   # left (ZS) / bottom (ZB)
    "sub_b":      null | { ... },   # right (ZS) / top (ZB)
    "shelves":    { "mode", ... }   # optional, only on leaf nodes (see _shelves_z_list)
  }

Divider fields (only ZS/ZB; they divide the front area, create sub_a/sub_b):
  type      - "ZS" (divider side) | "ZB" (divider board)
  lw_a      - clear width left/bottom in mm  (null = remainder)
  lw_b      - clear width right/top in mm   (null = remainder)
  thickness - board thickness in mm
  edges     - edge band per named edge (front/back/top/bottom), see
              edge_band.py. The old field "lip" (front lipping in mm) is
              still read by edge_band.from_node (-> front active @ lip).
  rv        - setback at the front in mm
  rh        - setback at the back in mm

Shelf fields (on leaf nodes, several per compartment; they do NOT divide
the front area, hence no sub_a/sub_b, only a flat list, see session
2026-08-09):
  pos       - position of the bottom edge from the compartment bottom (bounds.z0) in mm
  thickness - board thickness in mm
  edges     - as for the divider (the old field "lip" stays readable)

Setback front/back for shelves is deliberately NOT a field per entry,
but global for the whole cabinet (CabinetFeature.ShelfSetbackFront/
-Back, see build_interior), e.g. to give all shelves room for an inset
door at once without setting every entry by hand.
"""

import json
import choices
import math
import FreeCAD
import fillers
import divider
import rails
import Part

import cabinet_depth
import edge_band
import project
from drawer_builder import build_drawer_built_in, build_drawer_inner, build_kept, finger_joints_show
import drawer_builder as DB
import part_names
import side_length
import actro_calc
import shelf_supports
import hettich_systems as HS
import grips
import i18n

_tr = i18n.translator("interior_builder")

# Fixed mm distance from the real end of a divider side/divider board for
# its connector marker position (see _build_node); deliberately not a
# percentage of the total length (on a tall divider side that looked much
# too far from the actual joint, user report 2026-08-26).
_JOINT_MARKER_DISTANCE_MM = 20.0


def _compute_sk_heights(n, heights_raw, total_h, gap=0.0):
    """Computes the actual heights of the drawer units (0 = remainder;
    if it no longer fits, pushed to the edge, see divider.heights_resolve;
    gap: between the fronts, for fractions)."""
    return divider.heights_resolve(n, heights_raw, total_h, gap)


def _box(x, y, z, w, d, h):
    if w <= 0 or d <= 0 or h <= 0:
        return None
    shape = Part.makeBox(w, d, h)
    shape.Placement = FreeCAD.Placement(
        FreeCAD.Vector(x, y, z), FreeCAD.Rotation()
    )
    return shape


# Edge band geometry map for interior panels: front/back run along the
# semantic l dimension, top/bottom along b. Applies to ZS (l=height),
# ZB and shelf (l=width) alike; the four edge keys are canonical,
# top/bottom stand for the left/right end grain edge on ZB/shelf.
_IA_GEOM_MAP = {"front": "l", "back": "l", "top": "b", "bottom": "b"}

# The subtractive split nominal cuboid -> core + strips now lives in
# edge_band.split_cuboid() (shared with geometry_builder).
_edges_split = edge_band.split_cuboid


def compute_ia_bounds(obj):
    """
    Inner edge bounds for the interior, identical to the logic in
    geometry_builder.build_cabinet_shapes() (reused there by a call, so
    both sides are guaranteed to use the same coordinate frame).
    """
    from hinge_calc import first_hole_z
    b, h, t = float(obj.Width), float(obj.Height), float(obj.Depth)
    s   = float(obj.CabinetThickness)
    rw  = float(obj.BackPanelThickness)
    lip = float(obj.LippingThickness)

    bottom_z = 0.0
    if obj.PlinthKind == "plinth_front":
        bottom_z = float(obj.PlinthHeight)
    elif obj.PlinthKind == "feet":
        bottom_z = float(obj.FootHeight)

    panel_y  = lip

    rw_constr  = str(obj.BackPanelConstruction)
    rw_indent    = float(obj.BackPanelInset)

    ob_typ = str(obj.TopKind)
    ub_typ = str(obj.BottomKind)
    ob_d   = float(obj.TopThickness)
    ub_d   = float(obj.BottomThickness)
    # Rails limit the interior like a panel (round T, user
    # 2026-11-11), standing ones by their width; "none" = up to the edge
    ob_zone, ub_zone = rails.zone(obj, True), rails.zone(obj, False)
    ub_d_cur = ub_zone["height"]
    ob_d_cur = ob_zone["height"]

    sl_typ = str(obj.LeftSideKind)
    sr_typ = str(obj.RightSideKind)
    sl_s   = float(obj.LeftSideThickness)
    sr_s   = float(obj.RightSideThickness)
    sl_s_cur = sl_s if sl_typ == "board" else 0
    sr_s_cur = sr_s if sr_typ == "board" else 0

    # Back limit of the interior = clear depth up to the front face of the
    # back panel (cabinet_depth.py, the same formula as the "Lichte Tiefe"
    # display and the Actro pull-out filter).
    ia_y1 = cabinet_depth.clear_depth(t, rw, rw_constr, rw_indent)

    return {
        "x0": sl_s_cur, "x1": b - sr_s_cur,
        "z0": bottom_z + ub_d_cur, "z1": bottom_z + h - ob_d_cur,
        # World Z of the first grid hole (half the lower bottom thickness above
        # the cabinet bottom, plinth = only an offset); one line for all sides
        "raster_z0": first_hole_z(obj),
        "y0": panel_y, "y1": ia_y1,
        # Panel identity of the outer X/Z limits (for shelf/divider side/divider
        # board connector stubs); updated on every ZS/ZB divider crossing in
        # _build_node.
        "x0_part_id": "side_left", "x1_part_id": "side_right",
        # Only the boards that reach up to the interior limit: next to a
        # standing rail a lying one sits higher, a divider side does not touch
        # it (D132 A, user 2026-11-11: otherwise connectors in the air)
        "z0_part_id": _limit_parts(ub_zone),
        "z1_part_id": _limit_parts(ob_zone),
        # Door in front of rails like in front of a panel (D114): overlay covers
        # up to the edge, so the overlay grows by the extra distance
        "on_extra_z0": max(0.0, ub_zone["height"] - ub_d) if ub_zone["parts"] else 0.0,
        "on_extra_z1": max(0.0, ob_zone["height"] - ob_d) if ob_zone["parts"] else 0.0,
    }


def inner_box_space(obj, node, z0, z1):
    """Space for drawers behind a door in a compartment, z relative to the
    bottom edge of the interior (like the front view): (bottom, top).
    bottom = compartment bottom, "Abstand darunter" counts from here (like
    SK Englisch, D159); top = bottom edge of the lowest shelf above it,
    otherwise the compartment top. The same calculation as the build
    (_build_fronts_node / _build_sk_inner), so page, drawing and 3D
    match (user 2026-11-12)."""
    import copy
    root = compute_ia_bounds(obj)
    off = root["z0"]
    b = {"x0": root["x0"], "x1": root["x1"], "z0": z0 + off, "z1": z1 + off,
         "raster_z0": root["raster_z0"]}
    bottom = b["z0"]          # no runner clearance behind the door (D159)
    over = [z for (z, _d, _b) in _shelves_z_list(copy.deepcopy(node or {}), b) if z > bottom]
    top = min(over) if over else b["z1"]
    return bottom - off, top - off


def inner_drawer_boxes_location(obj, node, z0, z1):
    """Boxes behind a door as built, for the front view:
    [(nr, z0, z1)] relative to the bottom edge of the interior. The same
    calculation as _build_sk_inner (actro_calc.inner_drawer_boxes_raster)."""
    root = compute_ia_bounds(obj)
    off = root["z0"]
    bottom, top = inner_box_space(obj, node, z0, z1)
    skp = _read_sk_params(obj)
    drawer_boxes, _m = actro_calc.inner_drawer_boxes_raster(
        sorted((s for s in (node.get("drawer_slots") or []) if float(s.get("height") or 0) > 0),
               key=lambda s: float(s.get("start") or 0)),
        bottom + off, top + off, root["raster_z0"], skp["bottom_height_inner"],
        skp["finger_pitch"], skp["first_finger"], skp["from_bottom"])
    return [(k["nr"], k["z"] - off, k["z"] + k["h"] - off) for k in drawer_boxes]


def _per_slot_from_bottom(list_, n):
    """Tick box list in UI order (index 0 = top drawer) as a list from the
    bottom up, length n, missing = False."""
    list_ = list(list_ or [])
    return [bool(list_[n - 1 - i]) if 0 <= n - 1 - i < len(list_) else False
            for i in range(n)]


def _values_per_slot_from_bottom(list_, n):
    """Like _per_slot_from_bottom, but numbers (nominal length per drawer,
    D196), missing = 0."""
    list_ = list(list_ or [])
    return [int(list_[n - 1 - i] or 0) if 0 <= n - 1 - i < len(list_) else 0
            for i in range(n)]


def _report_once(text):
    """Warning only once per content (the editor rebuilds on every change,
    user 2026-11-12: the same message came on every rebuild)."""
    # Page (S4): on every rebuild; report: messages prints only once
    import messages
    messages.report(text)


def _hinge_part(bounds, din):
    """Board the door is hinged on (mounting plates): left for DIN L, right
    for DIN R, a side or a divider side (W3, user 2026-11-11:
    "zwischenseite seems to get no hinge holes")."""
    if din == "DIN L":
        return bounds.get("x0_part_id", "side_left")
    return bounds.get("x1_part_id", "side_right")


def _limit_parts(zone):
    """part_ids of an upper/lower bottom zone (rails.zone) that reach up to
    the interior limit."""
    return [t["part_id"] for t in zone["parts"]
            if abs(float(t["height"]) - float(zone["height"])) < 1e-6]


def _compute_fpl_overlay(obj, p):
    """Front filler: no overlay on the front filler side (the front filler is
    the end). Returns (ov_x0, ov_x1, ov_z1); None = normal full overlay."""
    pl_left  = fillers.at(obj, "left",  "front_filler")
    pl_top   = fillers.at(obj, "top",   "front_filler")
    pl_right = fillers.at(obj, "right", "front_filler")
    if not (pl_left or pl_top or pl_right):
        return None, None, None
    overlap = float(obj.FillerOverlap)
    gap    = p["gap"]
    s        = float(obj.CabinetThickness)
    sl_s     = float(obj.LeftSideThickness)
    sr_s     = float(obj.RightSideThickness)
    ob_d_typ = str(obj.TopKind)
    ob_d     = float(obj.TopThickness) if ob_d_typ == "board" else 0.0
    # ov = board thickness - overlap - gap → door flush with the front filler inner edge + gap
    on_x0 = max(0.0, sl_s - overlap - gap) if pl_left  else None
    on_x1 = max(0.0, sr_s - overlap - gap) if pl_right else None
    on_z1 = max(0.0, ob_d - overlap - gap) if pl_top   else None
    return on_x0, on_x1, on_z1


_KB_DEFAULT = None   # set per build by build_interior (edge mode default)


def _without_empty_sk(node):
    """Count 0 (user 2026-11-27, D466): the node keeps its kind
    (SK Eingebaut/Englisch, inner drawers behind the door), it is built
    without drawers."""
    if isinstance(node, dict):
        if node.get("drawer_none"):
            if node.get("front") in choices.DRAWERS:
                node["front"] = None
            node.pop("drawer_behind", None)
        for k in ("sub_a", "sub_b"):
            _without_empty_sk(node.get(k))
    return node


def build_interior(obj, bounds, shapes, parts):
    """
    Reads InteriorData from obj and builds all shapes.

    bounds - dict with keys:
      x0, x1  - left/right inner edge
      z0, z1  - lower/upper inner edge
      y0, y1  - front/back inner edge (after lipping / before back panel)
    """
    json_str = str(obj.InteriorData or "")
    if not json_str.strip():
        return
    # Edges in mode default (D12) follow this cabinet: front edge = its
    # lipping, the rest = edge band setting; resolve once per build
    global _KB_DEFAULT
    _KB_DEFAULT = edge_band.default_global(
        lip=float(obj.LippingThickness), doc=getattr(obj, "Document", None))
    try:
        root = _without_empty_sk(json.loads(json_str))
    except (ValueError, TypeError):
        return
    divider.resolve_equal(root, bounds)     # same parts -> lw_a (E6)
    fb_rv = float(obj.ShelfSetbackFront or 0)
    fb_rh = float(obj.ShelfSetbackBack or 0)
    p   = _read_door_params(obj)
    # p is passed on to _build_node, so adjustable shelves set back behind
    # an INSET front (otherwise the shelf front edge sticks into the door
    # leaf, user report 2026-09-08).
    # the doors first: shelves keep clear of their hinges (H3/H4, D561);
    # only with shelves and a door (the extra front pass costs time)
    def _has(k, f):
        return isinstance(k, dict) and (f(k) or _has(k.get("sub_a"), f) or _has(k.get("sub_b"), f))
    # the only hinge (Sensys 8645i) fits doors from 15 to 24 mm (user 2026-12-25)
    import hinge_calc
    if hinge_calc.door_too_thin(p["thickness"]) and _has(root, lambda k: k.get("front") in choices.DOORS):
        _report_once(_tr("[Interior] The door is {0:g} mm thick. The hinge fits doors from {1:g} to {2:g} mm.").format(
            p["thickness"], hinge_calc.HINGE_DOOR_MIN, hinge_calc.HINGE_DOOR_MAX) + "\n")
    if _has(root, lambda k: (k.get("shelves") or {}).get("mode") in ("even", "single")) \
            and _has(root, lambda k: k.get("front") in choices.DOORS):
        try:
            bounds = dict(bounds, doors=get_interior_door_positions(obj))
        except Exception:
            pass
    _build_node(root, bounds, shapes, parts, fb_rv, fb_rh,
                 ctx=_shelves_context(obj), p=p)
    skp = _read_sk_params(obj)
    on_x0, on_x1, on_z1 = _compute_fpl_overlay(obj, p)
    _build_fronts_node(root, bounds, p, shapes, parts,
                          on_x0=on_x0, on_x1=on_x1,
                          **_rails_overlay(bounds, p, on_z1),
                          skp=skp)


def _read_door_params(obj):
    def gf(name):
        return float(getattr(obj, name))
    return {
        "thickness":    gf("DoorThickness"),
        "gap":    gf("DoorGap"),
        "rear":    gf("DoorSetback"),
        "rear_inner": gf("DoorSetbackInset"),
        "lipping":      gf("DoorLipping"),
        "half_on": gf("DoorHalfOverlay"),
        "full_on": gf("DoorFullOverlay"),
        "position":     str(obj.DoorPosition or "overlay"),
        # Edge band of the fronts: kind + decor (D186), thickness = DoorLipping
        # the cabinet's own (CabinetMaterials.fronts.edges.all), else the settings
        "edge_kind": _fronts_edge(obj, "kind"),
        "edge_decor": _fronts_edge(obj, "decor"),
        "material_get": (lambda path, _d=getattr(obj, "Document", None): project.get(_d, path)),
        "cabinet_materials": str(getattr(obj, "CabinetMaterials", "") or ""),
        # grips (grips.py): only with the feature switch on
        "grips": _grips_settings(obj),
        "grip_inserts": _grip_inserts(obj),
        "cab_kind": _cab_kind(obj),
        "z_floor": float(getattr(getattr(obj, "Placement", None), "Base", FreeCAD.Vector()).z),
        "front_grain": str(getattr(obj, "FrontGrain", "vertical") or "vertical"),
    }


def _grips_settings(obj):
    import feature_switches
    if not feature_switches.at("grips"):
        return None
    doc = getattr(obj, "Document", None)
    return grips.settings(lambda path: project.get(doc, path))


def _grip_inserts(obj):
    """Switch "Show grip inserts" (file): the solid inserts as own bodies."""
    import feature_switches
    if not feature_switches.at("grips"):
        return False
    import grip3d
    return grip3d.in_3d(getattr(obj, "Document", None))


def _cab_kind(obj):
    import cabinet_kinds
    try:
        return cabinet_kinds.kind_of(obj)
    except Exception:
        return "base"


def _hettich_box(system, h, nl, x0, lb, y0, z0, kd):
    """Box of a Hettich system (D314 a) in the cabinet system: bottom and
    wooden back as cut list parts, the two side walls (with runner) as
    hardware bodies. Bottom edge 2 mm above the shelf."""
    l_b, b_b, d_b = HS.bottom(system, lb, nl, kd)
    b_r, h_r, d_r = HS.back_panel(system, lb, h, kd)
    z = z0 + HS.bottom_z(system)
    margin = (lb - b_b) / 2.0
    shapes, parts = [], []

    def part(piece, x, y, zz, dx, dy, dz, l, b, d, typ="drawer", form="board"):
        sh = _box(x, y, zz, dx, dy, dz)
        shapes.append(sh)
        parts.append({"label": DB._LABEL[piece], "type": typ, "piece": DB._PIECE[piece],
                      "l": round(l, 1), "b": round(b, 1), "d": round(d, 1),
                      "shape": form, "system": system,
                      "bounds": edge_band.axis_parallel_frame(x, y, zz, dx, dy, dz)})

    part("bottom", x0 + margin, y0, z, b_b, l_b, d_b, l_b, b_b, d_b)
    part("back_wall", x0 + (lb - b_r) / 2.0, y0 + l_b - d_r, z + d_b, b_r, d_r, h_r,
         b_r, h_r, d_r)
    # Side walls: placeholder for the profile, with the gap A to the cabinet
    # side (user 2026-11-22: it used to run up to the side)
    za, zi = HS.box_side_x(system, lb, nl, kd)
    # Side wall from the bottom up to the system height above the shelf
    hz = max(10.0, h - (z - z0)) if HS.bottom_z(system) > 5 else h
    box_sides = [_box(x0 + za, y0, z, zi - za, nl - 10.0, hz),
              _box(x0 + lb - zi, y0, z, zi - za, nl - 10.0, hz)]
    box_sides = [zz for zz in box_sides if zz is not None]
    if box_sides:
        shapes.append(Part.makeCompound(box_sides))
        parts.append({"label": HS.hardware_text(system, h, nl), "type": "hardware_item",
                      "unit_name": _tr("pair"), "nl": nl, "l": 0, "b": 0, "d": 0, "system": system})
    return shapes, parts


def _actro_profile(bottom_uk, clearance, wall):
    """Cross section of the Actro runner [(x0, x1, z0, z1)], x from the
    cabinet inner face: at the side in the gap up to the box, below that
    under the box bottom inside next to the wall (the pull-out sits there)."""
    hole = actro_calc.hole_z(bottom_uk)
    clearance = max(2.0, float(clearance))
    return [[0.0, round(clearance - 1.0, 2), round(bottom_uk - 12.0, 2), round(hole + 8.0, 2)],
            [round(clearance + wall, 2), round(clearance + wall + 20.0, 2), round(bottom_uk - 12.0, 2), round(bottom_uk, 2)]]


def _read_sk_params(obj):
    def gf(name):
        return float(getattr(obj, name))
    return {
        "wall_thickness":   gf("DrawerSideThickness"),
        "bottom_thickness":  gf("DrawerBottomThickness"),
        # The bottom groove bottom edge differs per construction (in the
        # standalone tool the drawer type dropdown switches automatically; here
        # both constructions may exist in the same cabinet at once, hence two
        # values of their own instead of one shared one).
        "bottom_height_built_in": gf("DrawerBottomHeightBuiltIn"),
        "bottom_height_inner":  gf("DrawerBottomHeightInner"),
        "groove_depth":      gf("DrawerGrooveDepth"),
        "finger_pitch": gf("DrawerFingerPitch"),
        "first_finger": gf("DrawerFirstFinger"),
        # Settings > drawers "Zinken im 3D zeigen" (D16): off = a plain box
        "simple":       bool(getattr(obj, "PlainDrawers", False))
                        or not finger_joints_show(getattr(obj, "Document", None)),
        "distance_thickness": gf("SpacerThickness"),
        "distance_height": gf("SpacerHeight"),
        "distance_depth": gf("SpacerDepth"),   # 0 = full drawer depth
        "distance_zoff":  gf("SpacerZOffset"),
        "from_bottom":      gf("DrawerGapBottom"),  # ONLY SK Englisch: gap to the compartment bottom (which already lies above the bottom panel)
        # D39 (user 2026-11-09): box = front minus this amount, then rounded
        # down to whole finger joints (except "Exact height" of the drawer, D160)
        "box_deduction":  gf("DrawerBoxDeduction"),
        "from_bottom_box": gf("DrawerBoxGapBottom"),  # ONLY SK Eingebaut (no longer behind doors, D159): runner mounting gap of the box (not the front), EVERY slot in the stack
        "joint_gap":          gf("DrawerGap"),  # between stacked drawers + to the compartment top
        # Gap between an inset door and the boxes behind it (D173)
        "clearance_inner":    gf("DrawerClearanceBehindDoor"),
        # Drawer system (D314 a): dovetailed on Actro or Hettich with metal side walls
        "system":        str(obj.DrawerSystem),
        "kd":            gf("CabinetThickness"),
    }


def _door_key(node, path, slot, side):
    """Where a door lives in the tree and its own hinge setting (point 3):
    key = door number from the bottom of its stack (1 = lowest) plus L/R for
    "2 doors"; node["hinges"][key] = {"kind": "grid"|"free", "z": [...]}
    or {"kind": "none"} (no hinges, door on an appliance door)."""
    key = f"{int(slot) + 1}{side}"
    own = ((node or {}).get("hinges") or {}).get(key)
    return {"path": list(path or ()), "key": key,
            "hinges": own if isinstance(own, dict) else None}


def _front_id_create(counter, front):
    """Stable, readable id for a front instance, computed additively from
    the traversal order (see memory 'Innenausbau Migration'; NOT
    persisted, every execute() builds it fresh, just like
    interior_dialog._traverse builds its own 'path' fresh instead of
    storing it in InteriorData). counter is a 1-element list (mutable,
    shared per tree), so the numbering stays continuous across the whole
    recursion, in the same order as the fronts appear in the tree
    (pre-order, sub_a before sub_b)."""
    counter[0] += 1
    return part_names.front_id(counter[0])


def _has_front_anywhere(node):
    """True if this subtree has a front type anywhere."""
    if not node:
        return False
    if node.get("front"):
        return True
    div = node.get("divider")
    if not div:
        return False
    return (_has_front_anywhere(node.get("sub_a")) or
            _has_front_anywhere(node.get("sub_b")))


def _build_fronts_node(node, bounds, p, shapes, parts,
                          on_x0=None, on_x1=None, on_z0=None, on_z1=None,
                          skp=None, doors_info=None, counter=None, zs_counter=None, path=(),
                          behind=None):
    """
    Traverses the tree and renders front panels.
    behind: {"door", "x0", "x1"} below a door over a divided area (D102 R1,
      user 2026-12-07): no fronts here, only the inner drawers of the
      compartments behind that door.
    path: tree path of node (sub_a/sub_b keys), handed to each door so the
      editor finds its own doors (hinges per door, point 3).

    ov_x0/x1: overlay left/right.  None = full overlay, 0 = no overlay (front filler), float = exact value
    ov_z0/z1: overlay bottom/top.  None = full overlay at the cabinet, 0 = no overlay (ZB limit)
    skp: drawer parameters (see _read_sk_params), for real drawer geometry
      behind drawer OR door fronts (inner pull-out), passed on unchanged.
    doors_info: optional list; if given, door positions
      (label/x_start/z_bot/w/h/din) are also collected there (for the hinge calculation).
    counter: internal counter (1-element list) for _front_id_create;
      do not set from outside, created fresh when needed (see there).
    """
    if not node:
        return
    if counter is None:
        counter = [0]
    if zs_counter is None:
        zs_counter = {}

    if behind is not None:
        if not node.get("divider"):
            if node.get("drawer_behind"):
                door = behind["door"]
                sides = []
                if door in ("door_left", "door_pair") and abs(bounds["x0"] - behind["x0"]) < 0.5:
                    sides.append("left")
                if door in ("door_right", "door_pair") and abs(bounds["x1"] - behind["x1"]) < 0.5:
                    sides.append("right")
                _make_front(door, bounds, p, shapes, parts, 0, 0, 0, 0,
                            skp=skp, node=node, front_id=_front_id_create(counter, "inner_drawer"),
                            path=path, inner_only=tuple(sides))
            return
        front = ""
    else:
        front = node.get("front") or ""
    if front:
        front_id = _front_id_create(counter, front)
        location = p["position"]
        if location == "inset":
            ax0 = ax1 = az0 = az1 = 0
        else:
            ax0 = p["full_on"] if on_x0 is None else on_x0
            ax1 = p["full_on"] if on_x1 is None else on_x1
            az0 = p["full_on"] if on_z0 is None else on_z0
            az1 = p["full_on"] if on_z1 is None else on_z1
        sk_n          = max(1, int(node.get("drawer_n") or 1))
        sk_heights_raw = node.get("drawer_heights") or []
        # drawer_box_heights: one box height per stacked drawer slot (SK
        # Eingebaut OR Englisch, 0/missing = like the front height of this slot).
        # Same order as drawer_heights (row 1 in the UI = index 0); mirrored
        # identically below, so both lists match slot for slot.
        box_heights_raw = node.get("drawer_box_heights") or []
        if front == "inner_drawer" and node.get("drawer_slots"):
            # D38 (user 2026-11-09): per drawer bottom edge from the shelf +
            # box height (like the drawers behind a door), no remainder,
            # gaps allowed
            slots = sorted((s for s in node["drawer_slots"] if float(s.get("height") or 0) > 0),
                           key=lambda s: float(s.get("start") or 0))
            for i, slot in enumerate(slots):
                z0_i = bounds["z0"] + max(0.0, float(slot.get("start") or 0))
                # above the compartment top (cabinet smaller, D107): down to the
                # edge instead of dropping it
                z0_i = max(bounds["z0"], min(z0_i, bounds["z1"] - min(
                    float(slot["height"]), divider.MIN_PART)))
                h_i = min(float(slot["height"]), bounds["z1"] - z0_i)
                if h_i <= 0:
                    continue
                front_id_i = f"{front_id}_{i + 1}" if len(slots) > 1 else front_id
                _make_front(front, dict(bounds, z0=z0_i, z1=z0_i + h_i),
                             p, shapes, parts, ax0, ax1, 0, 0,
                             skp=skp, node=node, doors_info=doors_info,
                             sk_box_height=h_i, front_id=front_id_i,
                             sk_exact=bool(slot.get("exact")), sk_nl=int(slot.get("nl") or 0),
                             path=path, slot=i)
        elif front == "inner_drawer":
            # Distance at the bottom (e.g. bottom panel + gap to the compartment
            # bottom), gap between stacked drawers AND to the compartment top; a
            # single drawer (drawer_n=1) runs through the same logic as a stack with
            # 1 element, so there is always consistent room at top and bottom (agreed
            # with the user: a drawer must not start "in nothing" at the compartment
            # bottom edge). ONLY SK Englisch: the box front IS the visible front here
            # (no door leaf of its own, see _build_sk_inner), so the normal gap/
            # position system (_front_z) never applies; from_bottom/gap stay the only
            # positioning source. SK Eingebaut/door stack see below (one gap-based
            # model).
            from_bottom = skp["from_bottom"] if skp else 0.0
            seam     = skp["joint_gap"]     if skp else 0.0
            # Adjustable shelves do not divide the front area (they stay one leaf),
            # but a drawer must not physically stick through a shelf; the lowest
            # shelf ABOVE the stack start therefore acts as the effective upper limit
            # for the drawer stack, instead of filling up to bounds["z1"]. Shelf Z via
            # the shared _shelves_z_list helper (mode-aware); see the header comment.
            fb_start = bounds["z0"] + from_bottom
            fb_over = [z for (z, _d, _b) in _shelves_z_list(node, bounds)
                        if z > fb_start]
            clamped = bool(fb_over)
            z1_eff   = min(fb_over) if clamped else bounds["z1"]
            total_h  = (z1_eff - bounds["z0"]) - from_bottom - seam - max(0, sk_n - 1) * seam
            actual = (list(reversed(_compute_sk_heights(sk_n, sk_heights_raw, total_h, seam)))
                      if sk_n > 1 else [max(0.0, total_h)])
            box_actual = list(reversed(box_heights_raw))
            # "Exact height" per drawer (D160/D161), order as drawer_box_heights
            exact_actual = list(reversed(node.get("drawer_exact") or []))
            z = bounds["z0"] + from_bottom
            for i in range(sk_n):
                z0_i  = z
                z1_i  = z + actual[i]
                z     = z1_i + seam
                az0_i = az0 if i == 0                        else 0
                az1_i = (az1 if i == sk_n - 1 else 0) if not clamped else 0
                box_i = box_actual[i] if i < len(box_actual) else 0
                front_id_i = f"{front_id}_{i + 1}" if sk_n > 1 else front_id
                _make_front(front, dict(bounds, z0=z0_i, z1=z1_i),
                             p, shapes, parts, ax0, ax1, az0_i, az1_i,
                             skp=skp, node=node, doors_info=doors_info,
                             sk_box_height=box_i, front_id=front_id_i,
                             sk_exact=bool(exact_actual[i]) if i < len(exact_actual) else False,
                             path=path, slot=i)
        elif front in ("door_left", "door_right", "door_pair", "drawer"):
            # One stack model for all "real" fronts (door OR SK Eingebaut,
            # structurally the same: an applied door leaf): the OUTER envelope is
            # computed ONCE as for a single front (_front_z, respects the gap/
            # position overlay), then split into drawer_n slots, SEPARATED by exactly
            # ONE gap width each (not two, see user feedback "6mm statt 3mm zwischen
            # zwei Fronten"). Replaces the old SK Eingebaut specific from_bottom/gap
            # shrinking, which added up twice with the normal gap all round in
            # _make_front (user bug report 2026-09-28).
            # Shelf collision clamp (as in the SK Englisch branch above), ported
            # here 2026-09-29: a regression from the stack rework of the day before,
            # which had lost this clamp for door/SK Eingebaut (only SK Englisch still
            # had it). An adjustable shelf in the same leaf (node["shelves"], does
            # not divide the front, see _shelves_z_list) must not be pierced by the
            # stack physically; the lowest shelf ABOVE the box bottom gap acts as the
            # effective compartment top for the front envelope AND the box; no
            # overlay over an internal shelf limit (overlay only applies at real
            # compartment edges).
            from_bottom_box = skp["from_bottom_box"] if skp else 0.0
            # behind a door only Englisch boxes sit: no runner clearance,
            # "Abstand darunter" is the real distance to the compartment bottom like
            # SK Englisch (D159, user 2026-11-12)
            if front in choices.DOORS:
                from_bottom_box = 0.0
            fb_start = bounds["z0"] + from_bottom_box
            fb_over = [z for (z, _d, _b) in _shelves_z_list(node, bounds)
                        if z > fb_start]
            clamped = bool(fb_over)
            z1_compartment  = min(fb_over) if clamped else bounds["z1"]
            # The clamp only applies to the box and to an SK Eingebaut front (it
            # belongs to the box). A door leaf covers the whole compartment, the
            # adjustable shelves lie behind it; clamped, the door ended at the
            # underside of the lowest shelf (user bug report 2026-11-08). Boxes
            # behind the door still stay below the shelf via structure_z1 (below).
            if front == "drawer":
                outer_fz, outer_fh = _front_z(bounds["z0"], z1_compartment, p, az0,
                                              0 if clamped else az1)
            else:
                outer_fz, outer_fh = _front_z(bounds["z0"], bounds["z1"], p, az0, az1)
            gap   = p["gap"]
            inner_h = outer_fh - max(0, sk_n - 1) * gap
            actual = (list(reversed(_compute_sk_heights(sk_n, sk_heights_raw, inner_h, gap)))
                      if sk_n > 1 else [max(0.0, inner_h)])
            box_actual = list(reversed(box_heights_raw))
            # Tick box per drawer in UI order (row 1 = top): match via the index,
            # do not reverse (the list can be shorter)
            exact_actual = _per_slot_from_bottom(node.get("drawer_exact"), sk_n)
            free_actual = _per_slot_from_bottom(node.get("drawer_free"), sk_n)
            # Depth per drawer (D196), 0 = like the compartment
            nl_actual = _values_per_slot_from_bottom(node.get("drawer_nls"), sk_n)
            z = outer_fz
            for i in range(sk_n):
                fz_i, fh_i = z, actual[i]
                z = fz_i + fh_i + gap
                box_i = box_actual[i] if i < len(box_actual) else 0
                if front == "drawer" and not box_i:
                    # D39: without its own value front minus deduction (rounded in the builder)
                    box_i = actro_calc.box_auto(fh_i, skp["box_deduction"] if skp else 20.0)
                front_id_i = f"{front_id}_{i + 1}" if sk_n > 1 else front_id
                # structure_z0/z1: the REAL compartment Z limit for this slot, CAPPED
                # at bounds["z0"]/["z1"]; fz_i/fh_i are extended beyond the compartment
                # limit by the overlay for overlay doors (to cover neighbouring panels,
                # meant purely for the VISIBLE front). The real wooden box behind it must
                # NOT reach into the overlay range, otherwise it sits in the bottom/divider
                # board panel (user bug report 2026-09-28, "SK sitzt in Boden/
                # Zwischenboden" with 2 stacked overlay fronts); exactly the same
                # principle that _build_sk_inner has always followed for the unchanged
                # single front case (see the comment there).
                # struct_z0_i/struct_z1_i: the REAL box Z span of this slot, INDEPENDENT
                # of fz_i/fh_i (the front envelope, which differs from the real
                # compartment limit INWARDS by the gap for inset and OUTWARDS by the
                # overlay for overlay doors; both apply ONLY to the visible front, never
                # to the box behind it).
                # EVERY box in the stack gets the same runner clearance
                # (DrawerBoxGapBottom) from the BOTTOM EDGE of its own slot; real Actro
                # runners need this room for the hardware whether the bottom panel or
                # only air to the next box lies below (user correction 2026-09-29:
                # "only lifted the lowest drawer but the drawer box on top of it is
                # still flush"; the first version of this fix only lifted i==0, reasoning
                # "upper boxes rest on the lower one", which is physically wrong per the
                # user: every drawer has its own runners).
                # - Lowest box (i==0): reference ALWAYS bounds["z0"] (the real
                #   compartment bottom edge), NOT fz_i: otherwise for inset the front gap
                #   would add up with the runner clearance (5mm instead of 3mm measured,
                #   user bug report 2026-09-28); the double gap error like bug #1 for the
                #   front, now for the box.
                # - Boxes in between/on top: reference fz_i (bottom edge of their own
                #   slot; real, not a front cosmetic artefact like bounds["z0"] for i==0,
                #   see above).
                struct_z0_i = (bounds["z0"] if i == 0 else fz_i) + from_bottom_box
                struct_z1_i = z1_compartment if i == sk_n - 1 else (fz_i + fh_i)
                if front == "drawer" and i > 0 and skp and not free_actual[i]:
                    # 32 grid from the second box on (D156/D176/D177): box and runner move,
                    # front and gap stay
                    z_top = min(fz_i + fh_i, struct_z1_i)
                    z_new, h_new, message = actro_calc.built_in_box_raster(
                        struct_z0_i, fz_i - gap + from_bottom_box, z_top, box_i,
                        bounds["raster_z0"], skp["bottom_height_built_in"],
                        skp["finger_pitch"], skp["bottom_height_built_in"] + skp["bottom_thickness"],
                        exact_actual[i])
                    if message:
                        _report_once(_tr("[Interior] Drawer {0} from below: {1}").format(i + 1, message) + "\n")
                    struct_z0_i, box_i = z_new, h_new
                    struct_z1_i = max(z_top, z_new + h_new)
                _make_front(front, dict(bounds, z0=fz_i, z1=fz_i + fh_i),
                             p, shapes, parts, ax0, ax1, az0, az1,
                             skp=skp, node=node, doors_info=doors_info,
                             sk_box_height=box_i, front_id=front_id_i,
                             sk_exact=exact_actual[i], sk_nl=int(nl_actual[i] or 0),
                             z_final=True, path=path, slot=i,
                             structure_z0=struct_z0_i, structure_z1=struct_z1_i)
        else:
            _make_front(front, bounds, p, shapes, parts, ax0, ax1, az0, az1,
                         skp=skp, node=node, doors_info=doors_info,
                         sk_box_height=0, front_id=front_id)
        if front in choices.DOORS:
            if not node.get("divider") or node.get("drawer_behind"):
                return
            behind = {"door": front, "x0": bounds["x0"], "x1": bounds["x1"]}

    div = node.get("divider")
    if not div:
        return

    typ   = div.get("type", "ZS")
    thickness = float(div.get("thickness", 19))
    lw_a  = div.get("lw_a")
    lw_b  = div.get("lw_b")
    x0, x1 = bounds["x0"], bounds["x1"]
    z0, z1 = bounds["z0"], bounds["z1"]

    if typ == "ZS":
        pos   = (x0 + float(lw_a)) if lw_a is not None else (x1 - float(lw_b) - thickness)
        # Name of the divider side as in _build_node (same order, only valid
        # ones count): the doors next to it are hinged on it
        zs_b = {}
        if x0 < pos and pos + thickness < x1:
            zs_counter["n"] = zs_counter.get("n", 0) + 1
            zs_id = f"partition_{zs_counter['n']}"
            zs_b = ({"x1_part_id": zs_id}, {"x0_part_id": zs_id})
        sub_a = node.get("sub_a")
        sub_b = node.get("sub_b")
        a_has = _has_front_anywhere(sub_a)
        b_has = _has_front_anywhere(sub_b)
        on_a_x1 = p["half_on"] if (a_has and b_has) else (p["full_on"] if a_has else 0)
        on_b_x0 = p["half_on"] if (a_has and b_has) else (p["full_on"] if b_has else 0)
        _build_fronts_node(sub_a, dict(bounds, x1=pos, **(zs_b[0] if zs_b else {})),
                              p, shapes, parts,
                              on_x0=on_x0, on_x1=on_a_x1,
                              on_z0=on_z0, on_z1=on_z1,
                              skp=skp, doors_info=doors_info, counter=counter,
                              zs_counter=zs_counter, path=tuple(path) + ("sub_a",), behind=behind)
        _build_fronts_node(sub_b, dict(bounds, x0=pos + thickness, **(zs_b[1] if zs_b else {})),
                              p, shapes, parts,
                              on_x0=on_b_x0, on_x1=on_x1,
                              on_z0=on_z0, on_z1=on_z1,
                              skp=skp, doors_info=doors_info, counter=counter,
                              zs_counter=zs_counter, path=tuple(path) + ("sub_b",), behind=behind)
    else:
        # ZB: overlay logic symmetric to ZS, but in the Z direction
        pos   = (z0 + float(lw_a)) if lw_a is not None else (z1 - float(lw_b) - thickness)
        sub_a = node.get("sub_a")
        sub_b = node.get("sub_b")
        a_has = _has_front_anywhere(sub_a)
        b_has = _has_front_anywhere(sub_b)
        # sub_a = bottom (z1 = ZB bottom edge): overlay upwards at the ZB
        # sub_b = top    (z0 = ZB top edge):    overlay downwards at the ZB
        on_a_z1 = p["half_on"] if (a_has and b_has) else (p["full_on"] if a_has else 0)
        on_b_z0 = p["half_on"] if (a_has and b_has) else (p["full_on"] if b_has else 0)
        _build_fronts_node(sub_a, dict(bounds, z1=pos),
                              p, shapes, parts,
                              on_x0=on_x0, on_x1=on_x1,
                              on_z0=on_z0, on_z1=on_a_z1,
                              skp=skp, doors_info=doors_info, counter=counter,
                              zs_counter=zs_counter, path=tuple(path) + ("sub_a",), behind=behind)
        _build_fronts_node(sub_b, dict(bounds, z0=pos + thickness),
                              p, shapes, parts,
                              on_x0=on_x0, on_x1=on_x1,
                              on_z0=on_b_z0, on_z1=on_z1,
                              skp=skp, doors_info=doors_info, counter=counter,
                              zs_counter=zs_counter, path=tuple(path) + ("sub_b",), behind=behind)


def _rails_overlay(bounds, p, on_z1):
    """ov_z0/ov_z1 of the topmost front level: in front of rails an overlay
    door covers up to the edge like in front of a panel (D114); the
    interior ends there earlier by ov_extra (standing rail)."""
    out = {"on_z0": None, "on_z1": on_z1}
    for k, ek in (("on_z0", "on_extra_z0"), ("on_z1", "on_extra_z1")):
        extra = float(bounds.get(ek, 0.0) or 0.0)
        if extra > 0 and out[k] is None:
            out[k] = p["full_on"] + extra
    return out


def _zs_ends(bounds, z_bottom, z_top):
    """(part, marker Z) per board a divider side meets at the bottom/top:
    bottom/top, a divider board or one per rail (round T); with "none"
    none."""
    out = []
    for key, z in (("z0_part_id", z_bottom), ("z1_part_id", z_top)):
        parts = bounds.get(key, "bottom" if key == "z0_part_id" else "top")
        for t in (parts if isinstance(parts, list) else [parts]):
            out.append((t, z))
    return out


def _front_z(z0, z1, p, az0, az1):
    """Outer Z envelope of ONE front (no stack): gap all round for inset,
    overlay/gap for overlay. Pulled out of _make_front, so a front stack
    (see _build_fronts_node) can compute the OUTER edges once like a single
    front, before splitting the space into drawer_n slots with one shared
    gap each; otherwise every stacked front would get its own full gap at
    the top AND bottom (double gap between two fronts, user feedback
    2026-09-28)."""
    gap = p["gap"]
    if p["position"] == "inset":
        return z0 + gap, z1 - z0 - 2 * gap
    fz   = z0 - az0 if az0 > 0 else z0 + gap
    fz_e = z1 + az1 if az1 > 0 else z1 - gap
    return fz, fz_e - fz


def _grip_note(g):
    """Grip info on the front's build list row (cut list name, Planer later)."""
    if not g:
        return {}
    if g["kind"] == "edge":
        what = _tr("Grip {0}, edge {1}").format(g["bit_name"], choices.label(choices.GRIP_EDGE, g["edge"]))
    else:
        what = _tr("Grip {0}, round Ø {1:.0f}").format(g["bit_name"], g["diameter"])
    if g.get("through"):
        what += ", " + _tr("through")
    return {"note": what, "grip": {k: v for k, v in g.items() if k not in ("path", "bit_values")}}


def _front_solid(p, node):
    """Is this front's board solid wood (its own material, else the
    cabinet's / settings' fronts)?"""
    import part_material
    m = part_material.resolve("door", None, p.get("material_get") or (lambda _p: ""),
                              p.get("cabinet_materials", ""), "", (node or {}).get("front_material"))
    return m.get("board") == "solid"


def _make_front(front_typ, bounds, p, shapes, parts, ax0, ax1, az0, az1,
                  skp=None, node=None, doors_info=None, sk_box_height=0,
                  front_id=None, z_final=False, structure_z0=None, structure_z1=None,
                  path=(), slot=0,
                  sk_exact=False, sk_nl=0, inner_only=None):
    """Creates 3D geometry and build list for a front panel.

    inner_only: tuple of spacer sides; only the inner drawers behind the door
      front_typ, no front (compartment behind a door over a divided area).

    front_id: id of this front instance from _front_id_create (or a
      per-door-leaf variant of it for "2 doors"), stamped onto every parts
      entry created here; purely additive, no existing geometry/build list
      logic affected. Lets a later phase group all parts belonging to ONE
      front (front + lipping + drawer box + spacer) into one persistent
      object (like phase 1 for TuerBuilder doors).

    z_final: True if the caller (front stack in _build_fronts_node) has
      already computed bounds["z0"]/["z1"] as the FINAL fz/fh (gap/overlay
      already included); then _front_z() is NOT called again (otherwise
      double gap). X is not affected, there are no X stacks.

    structure_z0/structure_z1: only set by the front stack (see above): the
      REAL Z span of this slot capped at the compartment limit, for
      _build_sk_inner (the wooden box must NEVER reach into the overlay
      range, which is meant only for the visible front, otherwise it sits in
      the bottom/divider board panel; user bug report 2026-09-28). None
      (normal case) = bounds["z0"]/["z1"] as before."""
    x0, x1 = bounds["x0"], bounds["x1"]
    z0, z1 = bounds["z0"], bounds["z1"]
    z_struct0 = bounds["z0"] if structure_z0 is None else structure_z0
    z_struct1 = bounds["z1"] if structure_z1 is None else structure_z1
    thickness  = p["thickness"]
    gap  = p["gap"]
    rear  = p["rear"]
    lip    = p["lipping"]
    location   = p["position"]

    if location == "inset":
        # gap (DoorGap) is ONLY the visible gap all round in X/Z; the depth (Y)
        # is deliberately independent of it (its own property DoorSetbackInset),
        # otherwise just changing the gap all round would also move the door depth
        # unintentionally (user feedback).
        fx = x0 + gap
        fw = x1 - x0 - 2 * gap
        fy = p["rear_inner"]
    else:
        # Overlay > 0: the door covers the panel → no gap on this side
        # Overlay = 0: no overlay (front filler/ZB limit) → gap on this side
        fx   = x0 - ax0 if ax0 > 0 else x0 + gap
        fx_e = x1 + ax1 if ax1 > 0 else x1 - gap
        fw   = fx_e - fx
        fy   = -(thickness + rear)
    if front_typ == "drawer":
        # Front directly in front of the box, without the door projection (D171),
        # from the same calculation as box and runner
        fy = actro_calc.drawer_location("drawer", location, thickness, p["rear_inner"])["front_y"]

    if z_final:
        fz, fh = z0, z1 - z0
    else:
        fz, fh = _front_z(z0, z1, p, az0, az1)

    if fw <= 0 or fh <= 0:
        return

    # Edge order like the old hand loop: first the two sides
    # (left/right = front/back), then across (bottom/top = dz 0 / h-lip).
    _DOOR_EDGES_ORD = {"front": 0, "back": 1, "bottom": 2, "top": 3}

    # Edge band of this front: default = DoorLipping all round (all fronts)
    # with kind/decor of the setting; per compartment own edges in
    # node["front_edges"] (door page, D362/D363, user 2026-11-24)
    # a solid wood front has no edge band unless it sets one (E1, user 2026-12-24)
    lip_band = 0.0 if _front_solid(p, node) else lip
    _front_default = {k: {"thickness": lip_band, "kind": p.get("edge_kind", ""),
                          "decor": p.get("edge_decor", ""), "material": ""}
                      for k in edge_band.EDGES_NAMES}
    def _front_edges_from(key):
        """(edges, thicknesses) of a front; key "front_edges" or, for 2 doors,
        "front_edges_r" for the right one (user 2026-11-24)."""
        raw = (node or {}).get(key)
        if isinstance(raw, dict) and raw:
            raw = edge_band.resolve_default(raw, _front_default)
            # own thickness without kind/decor (not settable before R3): like the default
            raw = {k: (dict(e, kind=p.get("edge_kind", ""), decor=p.get("edge_decor", ""))
                       if not (e.get("kind") or e.get("decor") or e.get("material")) else e)
                   for k, e in raw.items()}
            edges = edge_band.from_dict(raw, _IA_GEOM_MAP)
        else:
            edges = edge_band.build_edges(
                geometry_map=_IA_GEOM_MAP, front=lip_band, back=lip_band, top=lip_band, bottom=lip_band,
                kind=p.get("edge_kind", ""), decor=p.get("edge_decor", ""))
        return edges, {k: (float(e.get("thickness") or 0.0) if e.get("active", True) else 0.0)
                        for k, e in edges.items()}

    def _grip_of(z, w, h, front_d, edges_key, piece):
        """The resolved grip of this front (grips.py) or None: only with the
        feature switch on (p["grips"]); the right door of a pair takes its
        own entry or the left one mirrored (Q4 a)."""
        cfg = p.get("grips")
        if not cfg or not node:
            return None
        right = edges_key == "front_edges_r"
        raw = node.get("front_grip_r" if right else "front_grip")
        if right and not raw:
            raw = grips.mirrored(node.get("front_grip"), p.get("cab_kind")) if node.get("front_grip") else None
        if not isinstance(raw, dict) or raw.get("kind") not in grips.KINDS:
            return None
        if piece == "drawer_front":
            kind = "drawer"
        elif front_typ == "door_pair":
            kind = "pair_right" if right else "pair_left"
        else:
            kind = front_typ
        ctx = {"cab_kind": p.get("cab_kind"), "front": kind, "w": w, "h": h, "t": thickness,
               "z_floor": float(p.get("z_floor") or 0.0) + z,
               "grain": p.get("front_grain"),
               "edges": {"left": front_d["front"], "right": front_d["back"],
                         "top": front_d["top"], "bottom": front_d["bottom"]}}
        g, warn = grips.resolve(raw, ctx, cfg)
        for text in warn:
            _report_once(text + "\n")
        return g

    def _grip_cut(g, x, z, core, strips):
        """Cuts the grip into the board and its lippings (grip3d, front
        frame = world moved by the front's corner). (core, strips, built,
        insert body or None); the old bodies and False if a body failed."""
        import grip3d
        off = FreeCAD.Vector(x, fy, z)
        moved = []
        for sh in [core] + strips:
            c = sh.copy()
            c.translate(-off)
            moved.append(c)
        try:
            res = grip3d.apply(g, thickness, moved[0], moved[1:], bool(p.get("grip_inserts")))
        except Exception as e:
            res = None
            _report_once(_tr("Grip: could not be built ({0})").format(e) + "\n")
        if res is None:
            _report_once(_tr("Grip: could not be built, the front stays whole") + "\n")
            return core, strips, False, None
        out = []
        for sh in [res[0]] + list(res[1]):
            sh.translate(off)
            out.append(sh)
        if res[2] is not None:
            res[2].translate(off)
        return out[0], out[1:], True, res[2]

    def _grip_part(g, fid):
        """Cut list row of the solid insert (G8): solid wood of the front's
        wood (part_material.stamp, solid_like_front), own grain, the
        workshop order as note (G9, Q1)."""
        ins = g["insert"]
        return {"label": _tr("Grip insert"), "type": "grip_insert", "piece": "grip_insert",
                "front_id": fid, "material_own": (node or {}).get("front_material"),
                "solid_like_front": True,
                "l": ins["l"], "b": ins["b"], "d": round(thickness, 1),
                "grain": ins["grain"], "note": grips.note(), "shape": "board"}

    def _add_front_with_lipping(x, z, w, h, lbl, fid=front_id, edges_key="front_edges", piece="door"):
        _front_edges, _front_d = _front_edges_from(edges_key)
        grip = _grip_of(z, w, h, _front_d, edges_key, piece)
        if (any(v > 0 for v in _front_d.values())
                and w > _front_d["front"] + _front_d["back"]
                and h > _front_d["top"] + _front_d["bottom"]):
            # Edge band all round (picture frame), subtractive via
            # edge_band.split_cuboid. Door plane = X (width) x Z (height),
            # thickness Y; l=height(z), b=width(x); front/back = left/right
            # X edge, top/bottom = Z edge.
            edges = _front_edges
            core_box, strip_boxes = edge_band.split_cuboid(
                (x, fy, z, w, thickness, h),
                {"l": "z", "b": "x"},
                {"front": ("x", True), "back": ("x", False),
                 "bottom": ("z", True), "top": ("z", False)},
                edges)
            kx, ky, kz, kw, kd, kh = core_box
            strip_boxes = sorted(strip_boxes, key=lambda t: _DOOR_EDGES_ORD[t[1]["edge"]])
            shape = _box(kx, ky, kz, kw, kd, kh)
            strip_shapes = [_box(*sb) for sb, _i in strip_boxes]
            built, insert = False, None
            if grip and shape:
                keep = [i for i, sh in enumerate(strip_shapes) if sh]
                shape, cut_strips, built, insert = _grip_cut(grip, x, z, shape, [strip_shapes[i] for i in keep])
                for i, sh in zip(keep, cut_strips):
                    strip_shapes[i] = sh
            if shape:
                shapes.append(shape)
            parts.append(dict({"label": lbl, "type": "door", "piece": piece, "front_id": fid,
                          "material_own": (node or {}).get("front_material"),
                          "l": round(kh, 1), "b": round(kw, 1), "d": round(thickness, 1),
                          "bounds": edge_band.axis_parallel_frame(kx, ky, kz, kw, kd, kh),
                          "shape": "bounds", "edges": edges}, **_grip_note(grip)))
            for (s_box, s_info), s in zip(strip_boxes, strip_shapes):
                if s:
                    shapes.append(s)
                lbl_s = (_tr("Door lipping side") if s_info["edge"] in ("front", "back")
                         else _tr("Door lipping cross"))
                parts.append({"label": lbl_s, "type": "door_lipping", "front_id": fid,
                              "piece": ("door_lipping_side" if s_info["edge"] in ("front", "back")
                                        else "door_lipping_cross"),
                              "l": round(s_info["length"], 1), "b": round(thickness, 1),
                              "d": round(s_info["thickness"], 1),
                              "edge": s_info["edge"],
                              **edge_band.stamp(s_info)})
        else:
            shape = _box(x, fy, z, w, thickness, h)
            built, insert = False, None
            if grip and shape:
                shape, _s, built, insert = _grip_cut(grip, x, z, shape, [])
            if shape:
                shapes.append(shape)
            parts.append(dict({"label": lbl, "type": "door", "piece": piece, "front_id": fid,
                          "material_own": (node or {}).get("front_material"),
                          "l": round(h, 1), "b": round(w, 1), "d": round(thickness, 1),
                          "bounds": edge_band.axis_parallel_frame(x, fy, z, w, thickness, h),
                          "shape": "board"}, **_grip_note(grip)))
        if built and grip["insert"]:
            # None = cut list row only, the veneer covers it (user 2026-12-21);
            # a body only while "Show grip inserts" is on
            shapes.append(insert)
            parts.append(_grip_part(grip, fid))

    def _build_sk_inner(distance_sides=()):
        """Builds real drawer geometry behind this front (drawer front OR door
        with inner pull-out), plus optional spacer(s) for the hinge clearance.
        distance_sides: subset of {"left","right"}. Returns False if no Actro
        is configured (the caller then decides on the fallback)."""
        if not skp or not node:
            return False
        series = str(node.get("drawer_series") or "")
        # Depth per drawer (D196, user 2026-11-13): the drawer's own nominal
        # length, otherwise that of the compartment
        nl    = int(sk_nl or node.get("drawer_nl") or 0)
        system = skp.get("system", HS.FINGER_JOINTED)
        hettich = HS.is_hettich(system)
        if not hettich and (not nl or not series or series == actro_calc.ACTRO_NO):
            return False
        # behind a door only if inner drawers are chosen there
        # (user 2026-11-22: Hettich otherwise built one behind every door)
        # (dovetailed stays as before: the Actro series decides there)
        if hettich and front_typ in choices.DOORS and not (
                node.get("drawer_behind") or (series and series != actro_calc.ACTRO_NO)):
            return False
        if front_typ in choices.DOORS:
            # behind a door always Englisch (user 2026-11-12: "it should
            # not be possible to have a sk eingebaut behind a door")
            drawer_typ = "inner_drawer"
        else:
            drawer_typ = "drawer" if front_typ == "drawer" else "inner_drawer"
        if drawer_typ not in choices.DRAWERS:
            return False

        T  = skp["wall_thickness"]
        BH = skp["bottom_height_built_in"] if drawer_typ == "drawer" else skp["bottom_height_inner"]
        dd = skp["distance_thickness"]
        ds_left  = dd if "left"  in distance_sides else 0.0
        ds_right = dd if "right" in distance_sides else 0.0

        LB     = bounds["x1"] - bounds["x0"]
        LB_eff = LB - ds_left - ds_right
        # actro_calc.SKW() gives the clear width BETWEEN the inner faces of the
        # box sides (the 21mm/side reach up to the inner face of the box wall,
        # fixed, verified with the user). The box OUTER width (what
        # build_drawer_built_in/_inner expects as W) is therefore larger by
        # 2×wall thickness.
        W = actro_calc.SKW(LB_eff) + 2 * T
        if W <= 2 * T:
            _report_once(
                _tr("[Interior] Drawer: clear width too small for Actro ({0:.0f}mm)").format(LB_eff) + "\n")
            return False

        # Depth: runner, hole, box and front from ONE calculation
        # (actro_calc.drawer_location, D167-D173); Y = 0 is the cabinet front
        # edge with lipping
        kind = "behind_door" if front_typ in choices.DOORS else drawer_typ
        location_y = actro_calc.drawer_location(kind, location, thickness, p["rear_inner"], T,
                                            skp.get("clearance_inner", 3.0))
        y_pos = location_y["box_y"]
        nl_max = actro_calc.nl_max_location(bounds["y1"], location_y)

        def depth(nl_w):
            """(nl, box depth) for a wanted nominal length."""
            D_w = actro_calc.compute_box_depth(nl_w, drawer_typ, T)
            if nl_w > nl_max:
                # Cabinet got shallower (round S, D108): take the longest fitting NL,
                # the entered one stays in the tree (if the cabinet gets deeper again,
                # it applies again)
                fitting = actro_calc.fitting_nl_location(series, bounds["y1"], location_y)
                if fitting:
                    nl_w = max(fitting)
                    D_w = actro_calc.compute_box_depth(nl_w, drawer_typ, T)
                else:
                    depth_avail = bounds["y1"] - y_pos
                    _report_once(
                        _tr("[Interior] Drawer: NL {0}mm (depth {1:.0f}mm) does not fit into the compartment depth "
                            "({2:.0f}mm), shortened").format(nl_w, D_w, depth_avail) + "\n"
                        )
                    D_w = min(D_w, depth_avail)
            return nl_w, D_w

        if hettich:
            # Hettich (D314 a): nominal length from the system's list, as long
            # as wanted and as the compartment is deep
            depth_h = bounds["y1"] - y_pos - 3.0

            def depth(nl_w):
                n = HS.nl_for(system, nl_w or 10 ** 6, depth_h)
                return (n, float(n) - 10.0) if n else (0, 0.0)

        nl, D = depth(nl)
        if D <= 0:
            if hettich:
                _report_once(_tr("[Interior] {0}: no nominal length fits into the depth ({1:.0f} mm)").format(choices.DRAWER_SYSTEM.get(system, system), bounds['y1'] - y_pos) + "\n"
                              )
            return False

        builder = build_drawer_built_in if drawer_typ == "drawer" else build_drawer_inner
        x_off = bounds["x0"] + ds_left + (LB_eff - W) / 2.0

        # Z reference: z_struct0/z_struct1 (the compartment's own STRUCTURAL
        # height, capped at the real compartment limit for front stacks), NOT
        # fz/fh (those are computed for the VISIBLE front and extended beyond the
        # compartment limit by the overlay to cover neighbouring panels; the real
        # wooden box sits inside the compartment, not in the overlay range).
        # Otherwise the box sits visibly too low and is needlessly tall (bug
        # found after user feedback "zu niedrig"), or with stacked fronts even in
        # the bottom/divider board panel (user bug report 2026-09-28).
        z_total0 = z_struct0
        total_h  = z_struct1 - z_struct0

        # Position/height depends on the front type (agreed with the user, see
        # memory):
        # - "SK Englisch" (no door in front): ALWAYS fills the whole compartment
        #   slot; unchanged old behaviour, no position choice needed.
        # - "SK Eingebaut": the front slot still sets the POSITION (start =
        #   bottom of this compartment slot, like the front itself), but the box
        #   HEIGHT can be chosen separately via the box height (0/empty = as
        #   before, full slot height). The box then sits flush at the bottom of
        #   the slot, with room up to the front.
        # - Door + inner pull-out: no auto fill/remainder mechanism any more;
        #   every drawer gets an EXPLICIT start (from the compartment bottom) +
        #   its own height (node["drawer_slots"] = [{"start":mm,"height":mm}, ...]),
        #   gaps allowed, no need to fill the full compartment height.
        if front_typ in choices.DOORS:
            # Default (no drawer_slots configured): the same distance-from-bottom/
            # gap-at-top convention as for pure drawer fronts, so the drawer does
            # not "sit" directly on the compartment bottom edge. As soon as the user
            # configures drawer_slots, ONLY its values apply (full manual control,
            # no auto offset any more); see memory: drawer_slots is deliberately not
            # an auto fill system.
            if not node.get("drawer_slots"):
                _from_u = skp["from_bottom"] if skp else 0.0
                _seam = skp["joint_gap"]     if skp else 0.0
                slots_raw = [{"start": _from_u, "height": max(0.0, total_h - _from_u - _seam)}]
            else:
                slots_raw = node["drawer_slots"]
            # 32 grid from the bottom up, "free" per drawer (D162-D164);
            # the same calculation draws the front view (inner_drawer_boxes_location)
            drawer_boxes, messages = actro_calc.inner_drawer_boxes_raster(
                sorted(slots_raw, key=lambda s: float(s.get("start") or 0)),
                z_total0, z_struct1, bounds["raster_z0"], BH,
                skp["finger_pitch"], skp["first_finger"], skp["from_bottom"])
            for m in messages:
                _report_once(_tr("[Interior] Drawer: {0}").format(m) + "\n")
            raw_sorted = sorted(slots_raw, key=lambda s: float(s.get("start") or 0))
            slots = [(k["z"], k["h"], k["exact"],
                      int(raw_sorted[k["nr"] - 1].get("nl") or 0)) for k in drawer_boxes]
        elif front_typ in choices.DRAWERS and float(sk_box_height or 0) > 0:
            # The box height already comes slot-exact from _build_fronts_node
            # (one value per stacked drawer, from node["drawer_box_heights"]); now
            # applies to both drawer types (also with only 1 drawer, see memory).
            slots = [(z_total0, min(float(sk_box_height), total_h), sk_exact, 0)]
        else:
            slots = [(z_total0, total_h, sk_exact, 0)]

        if not slots:
            return False

        series_short = series
        # drawer number from the bottom, also when one was left out
        numbers = ([k["nr"] for k in drawer_boxes] if front_typ in choices.DOORS
                   else [int(slot) + 1])
        nl_compartment, D_compartment = nl, D
        dz_height = skp["distance_height"]
        for nr, (z, h_slot, exact, nl_slot) in enumerate(slots, start=1):
            nl, D = depth(nl_slot) if nl_slot else (nl_compartment, D_compartment)
            if D <= 0:
                continue
            dz_depth = skp["distance_depth"] or D
            if hettich:
                # Hole row as for the Actro box at this place (on the 32 grid from the
                # second drawer on, user 2026-11-22): the holes stay when the system
                # changes, the box follows its runner (hole height above the shelf)
                hole_row = actro_calc.hole_z(z + BH)
                z_sys = hole_row - HS.hole_height(system)
                n_raster = (hole_row - float(bounds["raster_z0"])) / actro_calc.RASTER
                if abs(n_raster - round(n_raster)) > 0.01:
                    # not on the grid (lowest drawer, "free", Englisch): right at the
                    # bottom, holes where needed (D157). Hettich does not need the Actro
                    # gap under the box (SK Eingebaut).
                    z_sys = z - (skp["from_bottom_box"] if drawer_typ == "drawer" else 0.0)
                    hole_row = z_sys + HS.hole_height(system)
                h_sys = HS.height_for(system, h_slot + (z - z_sys))
                if h_sys is None:
                    _report_once(_tr("[Interior] {0}: drawer {1} is too low ({2:.0f} mm, smallest {3} mm)").format(choices.DRAWER_SYSTEM.get(system, system), nr, h_slot, HS.heights(system)[0]) + "\n"
                                  )
                    continue
                box_shapes, box_parts = _hettich_box(
                    system, h_sys, nl, bounds["x0"] + ds_left, LB_eff, y_pos, z_sys, skp.get("kd", 19.0))
            else:
                try:
                    box_shapes, box_parts = build_kept(
                        builder, W, h_slot, D, T, skp["bottom_thickness"], BH,
                        skp["groove_depth"], skp["finger_pitch"], skp["first_finger"], exact,
                        simple=skp.get("simple", False))
                except Exception:
                    # too low for bottom, groove and finger joints: drop only this drawer,
                    # not the whole cabinet (user 2026-11-24: "height of box too small",
                    # cabinet broken)
                    _report_once(_tr("[Interior] Drawer: drawer {0} left out, {1:.0f} mm is too low for a box").format(nr, h_slot) + "\n"
                                  )
                    continue
                offset = FreeCAD.Vector(x_off, y_pos, z)
                for s in box_shapes:
                    s.translate(offset)
            # where this drawer really sits, for the editor (compartment_page.
            # PositionRows): compartment, number from the bottom, underside and
            # height straight from the built box
            z_box = min(s.BoundBox.ZMin for s in box_shapes if s)
            h_box = max(s.BoundBox.ZMax for s in box_shapes if s) - z_box
            place = {"path": list(path), "nr": numbers[nr - 1],
                     "box": [round(z_box, 1), round(h_box, 1)]}
            shapes.extend(box_shapes)
            for bp in box_parts:
                if bp.get("type") != "hardware_item":       # Hettich side walls stay hardware
                    bp["type"] = "drawer"
                bp["front_id"] = front_id
                if front_typ == "inner_drawer" and bp.get("piece") == "drawer_front_piece":
                    # The front piece is the front here: with world position and dimensions,
                    # so the cabinet overview draws it (the other box parts stay out there,
                    # user 2026-11-11)
                    bp["bounds"] = edge_band.axis_parallel_frame(
                        x_off, y_pos, z, bp["l"], bp["d"], bp["b"])
            parts.extend(box_parts)

            # distance_zoff is relative to the UNDERSIDE OF THE BOTTOM (bottom
            # underside = z + bottom height), not to the box bottom edge (z) itself;
            # that is how the value was originally derived ("9,5mm hoch = Bohrung
            # Laufschiene, davon 38mm runter", both measured from the bottom
            # underside). Bug found: it used to be computed relative to z, so it was
            # too low by exactly the bottom height (here 29mm) (57.5mm instead of
            # 28.5mm from the bottom underside to the spacer bottom, confirmed by the
            # user's measurement).
            dz_z = z + BH + skp["distance_zoff"]
            # own part_id per spacer: the runner sits on it, its holes go on its
            # own sheet (D193, user 2026-11-13)
            ds_ids = {}
            for side, ds in (("left", ds_left), ("right", ds_right)):
                if ds <= 0:
                    continue
                dx = bounds["x0"] if side == "left" else bounds["x1"] - ds
                s = _box(dx, y_pos, dz_z, ds, dz_depth, dz_height)
                if s:
                    shapes.append(s)
                ds_ids[side] = part_names.spacer_id(front_id, nr, side)
                parts.append({"label": _tr("Spacer left") if side == "left" else _tr("Spacer right"),
                              "type": "spacer", "front_id": front_id,
                              "part_id": ds_ids[side], "shape": "board",
                              # only the origin (for the holes), without dimensions: the overview
                              # does not draw it
                              "bounds": edge_band.axis_parallel_frame(dx, y_pos, dz_z),
                              "l": round(dz_height, 1), "b": round(dz_depth, 1), "d": round(ds, 1)})

            if hettich:
                # Side walls + runner of the system are one hardware entry; plus the
                # hole pattern from the instructions (D314 a), behind a door moved back
                # by the same amount as Actro
                offset_y = float(location_y["hole_y"]) - 37.0
                for bp in box_parts:
                    if bp.get("type") == "hardware_item":
                        bp["runner"] = {
                            **place,
                            "z": round(hole_row, 1),
                            "profile": [[a, b, round(z_sys + c, 2), round(z_sys + d, 2)] for a, b, c, d in
                                       HS.runner_profile(system, LB_eff, nl, skp.get("kd", 19.0))],
                            "ys": [round(y + offset_y, 1) for y in HS.holes_y(system, nl)],
                            "on_grid": True,
                            "left": ds_ids.get("left") or bounds.get("x0_part_id", "side_left"),
                            "right": ds_ids.get("right") or bounds.get("x1_part_id", "side_right")}
                continue
            shapes.append(None)
            # Runner holes (round Y step 4): height = underside of the box bottom
            # + 9.5, depth from drawer_location. The side with a spacer gets none:
            # the runner sits on the spacer there.
            parts.append({"label": f"Hettich Actro 5D {series_short} {nl}mm",
                          "series": series, "nl": nl, "l": nl, "b": 0, "d": 0,
                          "unit_name": _tr("pair"), "type": "hardware_item", "front_id": front_id,
                          "runner": {
                              **place,
                              "z": round(actro_calc.hole_z(z + BH), 1),
                              # Placeholder (user 2026-11-22: "on the bottom and side"): at the side
                              # in the gap next to the box, under the bottom inside next to the box wall
                              "profile": _actro_profile(z + BH, x_off - bounds["x0"] - ds_left, T),
                              "ys": actro_calc.runners_holes(series, nl, location_y["hole_y"]),
                              "on_grid": bool(location_y["on_grid"]),
                              "left": ds_ids.get("left") or bounds.get("x0_part_id", "side_left"),
                              "right": ds_ids.get("right") or bounds.get("x1_part_id", "side_right")}})
        return True

    if inner_only is not None:
        _build_sk_inner(distance_sides=inner_only)
        return

    if front_typ in ("door_left", "door_right", "drawer"):
        lbl = {"door_left": _tr("Door"), "door_right": _tr("Door"),
               "drawer": _tr("Drawer front")}.get(front_typ, front_typ)
        _add_front_with_lipping(fx, fz, fw, fh, lbl,
                                piece="drawer_front" if front_typ == "drawer" else "door")
        if front_typ in ("door_left", "door_right"):
            if doors_info is not None:
                din = "DIN L" if front_typ == "door_left" else "DIN R"
                doors_info.append(dict({"label": _tr("Door {0}").format(len(doors_info) + 1),
                                          "x_start": fx, "z_bot": fz,
                                          "w": fw, "h": fh, "din": din,
                                          "hinge_part": _hinge_part(bounds, din),
                                          "front_id": front_id},
                                         **_door_key(node, path, slot, "")))
            _build_sk_inner(distance_sides=("left",) if front_typ == "door_left" else ("right",))
        else:
            _build_sk_inner()

    elif front_typ == "door_pair":
        fw2 = (fw - gap) / 2
        if fw2 <= 0:
            return
        for i in range(2):
            x_i = fx + i * (fw2 + gap)
            fid_i = f"{front_id}_{'left' if i == 0 else 'right'}" if front_id else None
            _add_front_with_lipping(x_i, fz, fw2, fh, _tr("Door"), fid=fid_i,
                                    edges_key="front_edges" if i == 0 else "front_edges_r")
            if doors_info is not None:
                din = "DIN L" if i == 0 else "DIN R"
                doors_info.append(dict({"label": _tr("Door {0}").format(len(doors_info) + 1),
                                          "x_start": x_i, "z_bot": fz,
                                          "w": fw2, "h": fh, "din": din,
                                          "hinge_part": _hinge_part(bounds, din),
                                          "front_id": fid_i},
                                         **_door_key(node, path, slot, "L" if i == 0 else "R")))
        _build_sk_inner(distance_sides=("left", "right"))

    elif front_typ == "inner_drawer":
        if not _build_sk_inner():
            # Fallback (no Actro configured): a pure build list entry, unchanged old
            # behaviour; hinges come from hinge_calc.build_list_entries.
            shapes.append(None)
            parts.append({"label": _tr("Inner drawer front"), "type": "door", "piece": "inner_drawer_front",
                          "front_id": front_id,
                          "l": round(fh, 1), "b": round(fw, 1), "d": round(thickness, 1)})


# ── Adjustable shelves ("Fachboden" + "Einlegeboden" merged) ──────────────
# A leaf node carries at most ONE node["shelves"]:
#   {"mode": "none"}
#   {"mode": "even", "count": N, "hole_pattern": 0|1|2|3|"full",
#    "thickness": mm, "edges": {..}}    - N evenly spread, ALWAYS on the 32 mm grid;
#                                         hole_pattern = how much of the hole row is drilled
#   {"mode": "single", "entries": [{"pos": mm, "thickness": mm, "edges": {..}}, ..]}
#                                       - each shelf its own FIXED height, 1 hole pair,
#                                         NO grid snap (adjustable -> even)
# hole_pattern (even only): 0 = 1 hole pair · 1/2/3 = ±N grid · "full" = full row.
# The category of the support stubs stays "shelf" (connectors.resolve /
# connectors.default_type_shelf / part_features depend on it).
def _hole_pattern_norm(v, default=0):
    """int >= 0 | 'voll'/'full'/'reihe'/'row' -> 'full' | None -> default
    (the caller passes shelf_supports.extra_positions)."""
    if v is None:
        return default
    if isinstance(v, str):
        if v.strip().lower() in ("full", "full", "row"):
            return "full"
    try:
        return max(0, int(v))
    except (TypeError, ValueError):
        return default


def _shelves_normalize(b):
    """Tidy the node['shelves'] dict in place (normalise hole_pattern; only
    even has one, single = always fixed, 1 hole pair)."""
    if b.get("mode") == "even":
        b["hole_pattern"] = _hole_pattern_norm(b.get("hole_pattern"))
    elif b.get("mode") == "single":
        for e in (b.get("entries") or []):
            if isinstance(e, dict):
                e.pop("hole_pattern", None)


def _tidy_shelves(node):
    """Shelves only in a leaf: a divider node loses its node['shelves'];
    a leaf's node['shelves'] is normalised. Mutates node."""
    if not isinstance(node, dict):
        return
    if node.get("divider"):
        node.pop("shelves", None)
        return
    b = node.get("shelves")
    if isinstance(b, dict):
        _shelves_normalize(b)


def _single_z(z0, z1, pos, thickness):
    """Bottom edge of a single placed shelf. If the height no longer fits
    (cabinet smaller, D107): to the edge, MIN_PART stays above; never drop it."""
    z = z0 + float(pos or 0)
    return min(z, z1 - thickness - min(divider.MIN_PART, (z1 - z0) / 2.0))


def _hinge_space(zs, bounds):
    """Shelves and hinges (D561, user 2026-12-02): the lowest hinge sits
    below the lowest shelf, the top hinge above the highest shelf.
    zs = [(z, thickness), ..] of one leaf -> same list, moved where needed.
    H1 (hinge_calc): the hinge looks down for a hole pair below the shelf.
    H3: there is none -> the shelf moves up one hole at a time until it is
        above the hinge's normal pair.
    H4: mirrored at the top: the shelf moves down below the top pair.
    Only doors in front of this leaf count."""
    import hinge_calc
    from hinge_calc import hole_row_in_range, HOLE_ROW_START, HOLE_ROW_RASTER, CROSS_PLATE_IDX
    doors = bounds.get("doors") or []
    if not zs or not doors:
        return zs
    r0 = bounds["raster_z0"]
    x_m = (bounds["x0"] + bounds["x1"]) / 2
    zs = sorted(zs)
    pin = shelf_supports.SUPPORT
    for t in doors:
        if not (t["x_start"] <= x_m <= t["x_start"] + t["w"]):
            continue
        if t["z_bot"] > bounds["z1"] or t["z_bot"] + t["h"] < bounds["z0"]:
            continue
        if hinge_calc.without_hinges(t.get("hinges")):
            continue        # no hinges: the shelves need not keep clear
        own = hinge_calc.own_check(t["h"], t["z_bot"], r0, t.get("hinges"))[0] \
            if t.get("hinges") else None
        if own:
            zs = _own_bands_space(zs, bounds, [t["z_bot"] + z for z in own])
            continue
        hole = [round(x, 1) for x in hole_row_in_range(
            t["z_bot"] + HOLE_ROW_START, t["z_bot"] + t["h"] - HOLE_ROW_START + 0.01, r0)]
        if len(hole) < 4:
            continue
        bottom = min(CROSS_PLATE_IDX, len(hole) - 2)
        # H3: lowest shelf; its support hole is its lowest occupied hole
        z, d = zs[0]
        if z - pin <= hole[bottom + 1] and not any(hole[i + 1] < z - pin - 1 for i in range(bottom)):
            high = (zs[1][0] - d - HOLE_ROW_RASTER / 2) if len(zs) > 1 else bounds["z1"] - d
            old = z
            while z - pin <= hole[bottom + 1] and z + HOLE_ROW_RASTER <= high:
                z += HOLE_ROW_RASTER
            if z != old:
                zs[0] = (z, d)
                _report_once(_tr("[Interior] Lowest shelf set {0:.0f} mm higher, so that it lies above the lower hinge").format(z - old) + "\n"
                              )
        # H4: highest shelf; its top must stay below the top pair
        z, d = zs[-1]
        top = len(hole) - 2
        if z + d >= hole[top]:
            deep = (zs[-2][0] + zs[-2][1] + HOLE_ROW_RASTER / 2) if len(zs) > 1 else bounds["z0"]
            old = z
            while z + d >= hole[top] and z - HOLE_ROW_RASTER >= deep:
                z -= HOLE_ROW_RASTER
            if z != old:
                zs[-1] = (z, d)
                _report_once(_tr("[Interior] Topmost shelf set {0:.0f} mm lower, so that it lies below the upper hinge").format(old - z) + "\n"
                              )
    return zs


def _own_bands_space(zs, bounds, bands):
    """Hinges set by hand win (D563, point 3): a shelf whose holes touch a
    plate (closer than one grid step to a cup centre), the lowest shelf below
    the lowest hinge or the highest above the top one moves in 32 steps, up
    first, then down, never past its neighbours. zs sorted [(z, thickness)];
    bands: absolute cup centres, sorted."""
    from hinge_calc import hole_row_in_range, HOLE_ROW_RASTER
    pin = shelf_supports.SUPPORT
    r0 = bounds["raster_z0"]
    zs = list(zs)

    def bad(i, z, d):
        holes = [z - pin] + hole_row_in_range(z - pin, z + d, r0)
        if any(abs(h - b) < HOLE_ROW_RASTER - 0.01 for h in holes for b in bands):
            return True
        if i == 0 and z - pin <= bands[0]:
            return True
        return i == len(zs) - 1 and z + d >= bands[-1]

    for i, (z, d) in enumerate(zs):
        if not bad(i, z, d):
            continue
        high = (zs[i + 1][0] - d - HOLE_ROW_RASTER / 2) if i + 1 < len(zs) else bounds["z1"] - d
        deep = (zs[i - 1][0] + zs[i - 1][1] + HOLE_ROW_RASTER / 2) if i else bounds["z0"]
        new = None
        k = 1
        while z + k * HOLE_ROW_RASTER <= high:
            if not bad(i, z + k * HOLE_ROW_RASTER, d):
                new = z + k * HOLE_ROW_RASTER
                break
            k += 1
        k = 1
        while new is None and z - k * HOLE_ROW_RASTER >= deep:
            if not bad(i, z - k * HOLE_ROW_RASTER, d):
                new = z - k * HOLE_ROW_RASTER
            k += 1
        if new is None:
            _report_once(_tr("[Interior] A shelf touches a hinge. There is no free place for it.") + "\n"
                          )
            continue
        zs[i] = (new, d)
        _report_once((_tr("[Interior] Shelf set {0:.0f} mm higher, because of the hinges") if new > z else _tr("[Interior] Shelf set {0:.0f} mm lower, because of the hinges")).format(abs(new - z)) + "\n"
                      )
    return zs


def _shelves_z_list(node, bounds, *, s=19.0, hole_pattern_default=0):
    """[(z_bottom_absolute, thickness, hole_pattern), ..] for all shelves of
    the leaf. Pure calculation (shelf_supports.snap_bottom). Calls
    _tidy_shelves(node)."""
    _tidy_shelves(node)
    b = (node or {}).get("shelves") or {}
    mode = b.get("mode", "none")
    z0, z1 = bounds["z0"], bounds["z1"]
    out = []
    if mode == "even":
        n = max(0, int(b.get("count", 0) or 0))
        thickness = float(b.get("thickness", s) or s)
        bb = _hole_pattern_norm(b.get("hole_pattern"), hole_pattern_default)
        usable_h = z1 - z0
        if n > 0 and usable_h > thickness * n:
            distance = usable_h / (n + 1)
            for i in range(n):
                z_ideal = z0 + distance * (i + 1) - thickness / 2
                z = shelf_supports.snap_bottom(z_ideal, z0 + thickness / 2, z1 - thickness / 2,
                                            bounds["raster_z0"])
                out.append((z, thickness, bb))
    elif mode == "single":
        for e in (b.get("entries") or []):
            if not isinstance(e, dict):
                continue
            thickness = float(e.get("thickness", s) or s)
            z = _single_z(z0, z1, e.get("pos"), thickness)   # fixed height, no snap
            if z0 < z and z + thickness < z1 and thickness > 0:
                out.append((z, thickness, 0))
    # hinges first (D561): the same move as the build
    bbs = {round(z, 3): bb for z, _d, bb in out}
    new = _hinge_space([(z, d) for z, d, _bb in out], bounds)
    old = sorted(out)
    return [(z, d, old[i][2] if i < len(old) else bbs.get(round(z, 3), 0)) for i, (z, d) in enumerate(new)]


def _build_shelves_single(b, bounds, shapes, parts, fb_rv, fb_rh, counter, ctx,
                         front_y=0.0):
    """mode 'single': per entry one shelf at a fixed chosen height,
    1 hole pair, NO grid snap. Geometry = the earlier single shelf builder.
    front_y > 0: back of an inset front; the shelf front edge sets back
    behind it (see _front_intrusion_y)."""
    x0, x1 = bounds["x0"], bounds["x1"]
    z0, z1 = bounds["z0"], bounds["z1"]
    # from the finished cabinet front edge (D208, user 2026-11-14: before,
    # additionally set back by LippingThickness)
    y0 = max(0.0, front_y) + fb_rv
    y1 = bounds["y1"] - fb_rh
    if y1 <= y0:
        if front_y > 0:
            _report_once(
                _tr("[Interior] Adjustable shelf: compartment behind the inset front too shallow, shelf left out") + "\n"
                )
        return
    w_p, d_p = x1 - x0, y1 - y0
    left_part  = bounds.get("x0_part_id", "side_left")
    right_part = bounds.get("x1_part_id", "side_right")
    # hinges first (D561): moved heights of the lowest / highest shelf
    valid = []
    for e in (b.get("entries") or []):
        if isinstance(e, dict):
            d = float(e.get("thickness", ctx["s"]) or ctx["s"])
            z = _single_z(z0, z1, e.get("pos"), d)
            if d > 0 and z0 < z and z + d < z1:
                valid.append((z, d, id(e)))
    valid.sort()
    new = _hinge_space([(z, d) for z, d, _i in valid], bounds)
    moved = {i: zn for (_z, _d, i), (zn, _dn) in zip(valid, new)}
    for e in (b.get("entries") or []):
        if not isinstance(e, dict):
            continue
        thickness = float(e.get("thickness", ctx["s"]) or ctx["s"])
        # single = fixed height, always 1 hole pair; no grid snap, otherwise a
        # "fixed" shelf lands at a different height than entered (user
        # 2026-09-08). Adjustable -> mode "even".
        pos = _single_z(z0, z1, e.get("pos"), thickness)
        if thickness <= 0 or pos <= z0 or pos + thickness >= z1:
            continue
        pos = moved.get(id(e), pos)
        counter["shelf"] = counter.get("shelf", 0) + 1
        fb_id = f"shelf_{counter['shelf']}"
        edges = edge_band.from_node(e, geometry_map=_IA_GEOM_MAP, default=_KB_DEFAULT)
        try:
            core_box, strip_boxes = _edges_split(
                (x0, y0, pos, w_p, d_p, thickness), _EB_AXES, _EB_EDGES_LOCATION, edges)
        except ValueError:
            _report_once(
                _tr("{0}: edge band >= panel size, built without band").format(fb_id) + "\n")
            edges = edge_band.empty(_IA_GEOM_MAP)
            core_box, strip_boxes = (x0, y0, pos, w_p, d_p, thickness), []
        kx, ky, kz, kw, kd, kh = core_box
        shape = _box(*core_box)
        if shape:
            shapes.append(shape)
            parts.append({"label": _tr("Adjustable shelf"), "type": "cabinet",
                          "part_id": fb_id, "material_own": e.get("material") or b.get("material"),
                          "l": round(kw, 1), "b": round(kd, 1), "d": round(kh, 1),
                          "bounds": edge_band.axis_parallel_frame(kx, ky, kz, kw, kd, kh),
                          "shape": "board", "edges": edges})
        for s_box, s_info in strip_boxes:
            s_shape = _box(*s_box)
            if s_shape:
                shapes.append(s_shape)
                parts.append({"label": _tr("Lipping adjustable shelf"), "type": "lipping",
                              "part_id": fb_id,
                              "l": round(s_info["length"], 1), "b": round(thickness, 1),
                              "d": round(s_info["thickness"], 1),
                              "edge": s_info["edge"], **edge_band.stamp(s_info)})
        fb_middle  = ((x0 + x1) / 2, pos + thickness / 2)
        fb_beam = (x0, pos, x1, pos + thickness)
        for side_part in (left_part, right_part):
            shapes.append(None)
            parts.append({
                "type": "connector_joint", "category": "shelf", "hole_pattern": 0,
                "joint_id": f"{fb_id}::{side_part}",
                "label": f"{part_names.name(fb_id)} – {part_names.name(side_part)}", "pos": fb_middle,
                "beam": fb_beam, "panels": (fb_id, side_part),
            })


_EB_EDGES_LOCATION = {"front": ("y", True), "back": ("y", False),
                   "bottom": ("x", True), "top": ("x", False)}
_EB_AXES      = {"l": "x", "b": "y"}


def _eb_edges(lip, kb_default):
    """Edge dict of a loose shelf: front edge = LippingThickness, back/top/
    bottom from the layered project/global `edge_band.*` default
    (kb_default, resolved once in the shelves context). Matches
    geometry_builder._panel_edges(lip, part_id=<eb_id>); the per-panel
    override never applies to loose shelves anyway (the UI only knows the
    4 cabinet panels)."""
    v = kb_default.get("front", {})
    raw = {"front": {"thickness": lip, "kind": v.get("kind", ""), "decor": v.get("decor", ""),
                     "exposed": True}}
    for k in ("back", "top", "bottom"):
        d = kb_default.get(k, {})
        raw[k] = {"thickness": d["thickness"] if d.get("active") else 0.0,
                  "kind": d.get("kind", ""), "decor": d.get("decor", ""),
                  "exposed": False}
    return edge_band.from_dict(raw, _IA_GEOM_MAP)


def _shelves_context(obj):
    """Context for _build_shelves."""
    doc = getattr(obj, "Document", None)
    kb_default = edge_band.default_read(lambda p: project.get(doc, p))
    bb_def = _hole_pattern_norm(project.get(doc, "shelf_supports.extra_positions"))
    return {
        "s":               float(obj.CabinetThickness),
        "lipping":             float(obj.LippingThickness),
        "offset_front":   float(obj.LooseShelfFrontGap or 0.0),
        "kb_default":      kb_default,
        "hole_pattern_default": bb_def,
        "divider_setback": divider_setback_default(doc),
    }


def _front_intrusion_y(node, p):
    """Y depth up to which an INSET front of this leaf reaches into the
    compartment depth (back of the door leaf); 0.0 = no obstruction.

    Applied/overlay fronts sit at Y<0 (fy = -(thickness+setback) in
    _make_front) and never reach into the compartment depth; only the inset
    front (fy = DoorSetbackInset) takes up compartment depth. An adjustable
    shelf must then start behind this plane, otherwise its front edge cuts
    through the door leaf (user 2026-09-08)."""
    if not p or not node or not node.get("front"):
        return 0.0
    if str(p.get("position") or "") != "inset":
        return 0.0
    return float(p.get("rear_inner", 0.0)) + float(p.get("thickness", 0.0))


def _build_shelves(node, bounds, shapes, parts, fb_rv, fb_rh, counter, ctx, p=None):
    """Adjustable shelves of a leaf node (see the header comment above).
    ctx = _shelves_context(obj).
    p  = door parameters (_read_door_params) for the front setback."""
    if not ctx:
        return
    _tidy_shelves(node)
    b = (node or {}).get("shelves") or {}
    mode = b.get("mode", "none")
    front_y = _front_intrusion_y(node, p)
    if mode == "even":
        _build_shelves_even(b, bounds, shapes, parts, counter, ctx, front_y)
    elif mode == "single":
        _build_shelves_single(b, bounds, shapes, parts, fb_rv, fb_rh, counter, ctx,
                             front_y)


def _build_shelves_even(b, bounds, shapes, parts, counter, ctx, front_y=0.0):
    """mode 'even': N shelves evenly spread over bounds.z0..z1, each snapped
    to the 32 mm hole row, with ctx offset_front as the gap at the front.
    Without its own thickness/edges byte-identical to the earlier loose
    shelf builder.
    front_y > 0: back of an inset front; LooseShelfFrontGap is then
    measured from there instead of from the cabinet front edge (see
    _front_intrusion_y)."""
    n = max(0, int(b.get("count", 0) or 0))
    if n <= 0:
        return
    s   = float(b.get("thickness", ctx["s"]) or ctx["s"])
    lip = ctx["lipping"]
    bb  = _hole_pattern_norm(b.get("hole_pattern"), ctx["hole_pattern_default"])
    x0, x1 = bounds["x0"], bounds["x1"]
    z0, z1 = bounds["z0"], bounds["z1"]
    fb_width = x1 - x0
    usable_h    = z1 - z0
    # Back limit = front face of the back panel (bounds.y1 = clear depth,
    # aware of the back panel construction; grooved/rebated lies further
    # forward). Before: ctx korpus_t = depth - back panel -> too deep when
    # grooved, collision with the back panel.
    y1        = bounds["y1"]
    # Gap at the front = LooseShelfFrontGap, measured from the effective
    # compartment front edge: without an inset front that is the cabinet
    # front edge (front_y=0 -> front_y == ctx offset_front, byte-identical to
    # before); with an inset front the back of the door leaf (additive, as in
    # _build_shelves_single).
    front_edge_y   = float(front_y) + float(ctx["offset_front"])
    eb_start  = front_edge_y          # from the finished front edge (D208)
    eb_depth  = y1 - eb_start
    if fb_width <= 0 or usable_h <= s * n or eb_depth <= 10:
        if front_y > 0:
            _report_once(
                _tr("[Interior] Adjustable shelf: compartment behind the inset front too shallow, shelves left out") + "\n"
                )
        return

    counter["eb_compartment"] = counter.get("eb_compartment", 0) + 1
    compartment_n  = counter["eb_compartment"]
    distance = usable_h / (n + 1)
    z_min   = z0 + s / 2
    z_max   = z1 - s / 2
    raw_edges = b.get("edges")
    if isinstance(raw_edges, dict) and raw_edges:
        edges = edge_band.from_dict(edge_band.resolve_default(raw_edges, _KB_DEFAULT), _IA_GEOM_MAP)
    else:
        edges = _eb_edges(lip, ctx["kb_default"])
    left_part  = bounds.get("x0_part_id", "side_left")
    right_part = bounds.get("x1_part_id", "side_right")

    # Hole on the grid, the shelf lies on the pin (D420); hinges first (D561)
    zs = _hinge_space([(shelf_supports.snap_bottom(z0 + distance * (i + 1) - s / 2, z_min, z_max,
                                                    bounds["raster_z0"]), s) for i in range(n)], bounds)
    for i in range(n):
        z = zs[i][0]
        b_id = f"loose_shelf_{compartment_n}_{i + 1}"
        nominal_box = (x0, front_edge_y, z, fb_width, y1 - front_edge_y, s)
        try:
            core_box, strip_boxes = _edges_split(
                nominal_box, _EB_AXES, _EB_EDGES_LOCATION, edges)
        except ValueError:
            _report_once(
                _tr("{0}: edge band >= panel size, built without band").format(b_id) + "\n")
            core_box, strip_boxes = nominal_box, []
        kx, ky, kz, kw, kd, kh = core_box
        shape = _box(*core_box)
        if shape:
            shapes.append(shape)
            parts.append({"label": _tr("Adjustable shelf"), "type": "loose_shelf",
                          "part_id": b_id, "material_own": b.get("material"),
                          "l": round(kw, 1), "b": round(kd, 1), "d": round(kh, 1),
                          "bounds": edge_band.axis_parallel_frame(kx, ky, kz, kw, kd, kh),
                          "shape": "board", "edges": edges})
        for s_box, s_info in strip_boxes:
            s_shape = _box(*s_box)
            if s_shape:
                shapes.append(s_shape)
                parts.append({"label": _tr("Lipping adjustable shelf"), "type": "lipping",
                              "part_id": b_id,
                              "l": round(s_info["length"], 1), "b": round(s, 1),
                              "d": round(s_info["thickness"], 1),
                              "edge": s_info["edge"], **edge_band.stamp(s_info)})
        b_middle  = (x0 + fb_width / 2, z + s / 2)
        b_beam = (x0, z, x1, z + s)
        for side_part in (left_part, right_part):
            shapes.append(None)
            parts.append({
                "type": "connector_joint", "category": "shelf", "hole_pattern": bb,
                "joint_id": f"{b_id}::{side_part}", "pos": b_middle,
                "label": f"{part_names.name(b_id)} – {part_names.name(side_part)}", "beam": b_beam,
                "panels": (b_id, side_part),
            })


def divider_setback_default(doc):
    """(front, back) from the setting (file, otherwise global)."""
    import project

    def lies(k):
        try:
            return float(project.get(doc, f"interior.divider_setback_{k}", 0) or 0)
        except (TypeError, ValueError):
            return 0.0
    return lies("front"), lies("back")


def _divider_setback(div, ctx):
    """Setback (front, back) of a divider: own value on the board,
    otherwise the setting (None = default)."""
    default = (ctx or {}).get("divider_setback") or (0.0, 0.0)
    rv, rh = div.get("rv"), div.get("rh")
    return (default[0] if rv is None else float(rv),
            default[1] if rh is None else float(rh))


def _build_node(node, bounds, shapes, parts, fb_rv=0.0, fb_rh=0.0,
                 counter=None, ctx=None, p=None, path=()):
    """path: way through the tree to this node (sub_a/sub_b), noted on the
    divider part as "interior_path"; this way the editor finds the board
    for a page even when the numbers (Zwischenboden 2 ...) shift."""
    if not node:
        return
    if counter is None:
        counter = {}
    div = node.get("divider")
    if not div:
        # Shelves ONLY in the leaf (before, the shelf builder always ran before
        # the divider check -> a shelf on a node split later was built right
        # across the new divider side).
        _build_shelves(node, bounds, shapes, parts, fb_rv, fb_rh, counter, ctx, p)
        return
    _tidy_shelves(node)   # clears away shelf keys left behind by mistake

    typ   = div.get("type",   "ZS")
    thickness = float(div.get("thickness", 19))
    lip   = float(div.get("lipping",    0))
    # Setback from the finished cabinet front edge (y = 0) or in front of the
    # back panel; if it is missing on the board, the setting applies (D205,
    # user 2026-11-14: before, every divider sat back by LippingThickness
    # unintentionally)
    rv, rh = _divider_setback(div, ctx)
    lw_a  = div.get("lw_a")
    lw_b  = div.get("lw_b")

    x0, x1 = bounds["x0"], bounds["x1"]
    z0, z1 = bounds["z0"], bounds["z1"]
    y0 = rv
    y1 = bounds["y1"] - rh

    if y1 <= y0 or thickness <= 0:
        return

    if typ == "ZS":
        if lw_a is not None:
            pos = x0 + float(lw_a)
        elif lw_b is not None:
            pos = x1 - float(lw_b) - thickness
        else:
            return
        if pos <= x0 or pos + thickness >= x1:
            return
        h_p = z1 - z0
        d_p = y1 - y0
        counter["partition"] = counter.get("partition", 0) + 1
        zs_id = f"partition_{counter['partition']}"
        # Subtractive edge band (see edge_band.py): core + band = nominal size;
        # the assembly front face stays at y0 (before additive: the strip jumped
        # forward by lip). ZS: l=height(Z), b=depth(Y), d=thickness(X);
        # front/back at the Y end, bottom/top at the Z end.
        edges = edge_band.from_node(div, geometry_map=_IA_GEOM_MAP, default=_KB_DEFAULT)
        try:
            core_box, strip_boxes = _edges_split(
                (pos, y0, z0, thickness, d_p, h_p),
                {"l": "z", "b": "y"},
                {"front": ("y", True), "back": ("y", False),
                 "bottom": ("z", True), "top": ("z", False)},
                edges)
        except ValueError:
            _report_once(
                _tr("{0}: edge band >= panel size, built without band").format(zs_id) + "\n")
            edges = edge_band.empty(_IA_GEOM_MAP)
            core_box, strip_boxes = (pos, y0, z0, thickness, d_p, h_p), []
        kx, ky, kz, kw, kd, kh = core_box
        shape = _box(*core_box)
        if shape:
            shapes.append(shape)
            parts.append({"label": _tr("Partition"), "type": "cabinet", "part_id": zs_id,
                          "material_own": div.get("material"),
                          "interior_path": list(path),
                          # own cut-outs of this board (D209), see
                          # CabinetFeature._cut_outs_apply
                          "cut_out_inputs": list(div.get("cut_outs") or []),
                          "l": round(kh, 1), "b": round(kd, 1), "d": round(kw, 1),
                          "bounds": edge_band.axis_parallel_frame(kx, ky, kz, kw, kd, kh),
                          "shape": "board", "edges": edges})
        for s_box, s_info in strip_boxes:
            s_shape = _box(*s_box)
            if s_shape:
                shapes.append(s_shape)
                parts.append({"label": _tr("Lipping partition"), "type": "lipping",
                              "part_id": zs_id,
                              "l": round(s_info["length"], 1), "b": round(thickness, 1),
                              "d": round(s_info["thickness"], 1),
                              "edge": s_info["edge"], **edge_band.stamp(s_info)})
        # Joint stubs: the divider side meets the Z limiting panel that applies
        # at the top/bottom (bottom/top or a divider board already crossed, see
        # bounds["z0_part_id"]/["z1_part_id"]); a structural joint, category
        # "cabinet" (not "shelf"/shelf support, that is only for supports).
        # pos field: centre of the divider side itself (front view), directly
        # from the geometry already known here, no separate position calculation
        # needed (see the connectors.py docstring on the additive tagging
        # principle).
        # "beam": its own front view extent (X0,Z0,X1,Z1) for the schematic
        # display as a real panel instead of just a dot marker
        # (connectors.panel_geometry only covers the 4 outer panels; here
        # directly from the divider geometry already known).
        zs_beam = (pos, z0, pos + thickness, z1)
        zs_x = pos + thickness / 2
        # Its OWN position per joint (not both at the same centre, otherwise the
        # two markers overlap exactly and the click/selection colour change of
        # one disappears behind the other, bug 2026-08-26), near the end where
        # the divider side really meets bottom/top. FIXED mm distance from the
        # real end (not a percentage of the total length; on a tall divider side
        # a 12% offset looked much too far from the actual joint, second user
        # report 2026-08-26).
        zs_marker_distance = min(_JOINT_MARKER_DISTANCE_MM, max(0.0, (z1 - z0) / 2 - 0.1))
        for part_upper_under, z_pos in _zs_ends(bounds, z0 + zs_marker_distance,
                                                z1 - zs_marker_distance):
            shapes.append(None)
            parts.append({
                "type": "connector_joint", "category": "cabinet",
                "joint_id": f"{zs_id}::{part_upper_under}",
                "label": f"{part_names.name(zs_id)} – {part_names.name(part_upper_under)}",
                "panels": (zs_id, part_upper_under),
                "pos": (zs_x, z_pos), "beam": zs_beam,
            })
        # x0_part_id/x1_part_id: which panel limits this branch on the
        # left/right (shelf connectors need it, see the shelf builder); when
        # crossing, the crossed divider side itself becomes the new limit on the
        # other side.
        _build_node(node.get("sub_a"), dict(bounds, x1=pos, x1_part_id=zs_id),
                     shapes, parts, fb_rv, fb_rh, counter=counter, ctx=ctx, p=p,
                     path=tuple(path) + ("sub_a",))
        _build_node(node.get("sub_b"), dict(bounds, x0=pos + thickness, x0_part_id=zs_id),
                     shapes, parts, fb_rv, fb_rh, counter=counter, ctx=ctx, p=p,
                     path=tuple(path) + ("sub_b",))

    else:  # ZB
        if lw_a is not None:
            pos = z0 + float(lw_a)
        elif lw_b is not None:
            pos = z1 - float(lw_b) - thickness
        else:
            return
        if pos <= z0 or pos + thickness >= z1:
            return
        w_p   = x1 - x0
        d_p   = y1 - y0
        counter["fixed_shelf"] = counter.get("fixed_shelf", 0) + 1
        zb_id = f"fixed_shelf_{counter['fixed_shelf']}"
        # Subtractive edge band (see edge_band.py / ZS above): core + band =
        # nominal size, the front face stays at y0. ZB: l=width(X), b=depth(Y),
        # d=thickness(Z); front/back at the Y end, bottom/top = left/right
        # end grain edge at the X end.
        edges = edge_band.from_node(div, geometry_map=_IA_GEOM_MAP, default=_KB_DEFAULT)
        try:
            core_box, strip_boxes = _edges_split(
                (x0, y0, pos, w_p, d_p, thickness),
                {"l": "x", "b": "y"},
                {"front": ("y", True), "back": ("y", False),
                 "bottom": ("x", True), "top": ("x", False)},
                edges)
        except ValueError:
            _report_once(
                _tr("{0}: edge band >= panel size, built without band").format(zb_id) + "\n")
            edges = edge_band.empty(_IA_GEOM_MAP)
            core_box, strip_boxes = (x0, y0, pos, w_p, d_p, thickness), []
        kx, ky, kz, kw, kd, kh = core_box
        shape = _box(*core_box)
        if shape:
            shapes.append(shape)
            parts.append({"label": _tr("Divider board"), "type": "cabinet", "part_id": zb_id,
                          "material_own": div.get("material"),
                          "interior_path": list(path),
                          # own cut-outs of this board (D209), see
                          # CabinetFeature._cut_outs_apply
                          "cut_out_inputs": list(div.get("cut_outs") or []),
                          "l": round(kw, 1), "b": round(kd, 1), "d": round(kh, 1),
                          "bounds": edge_band.axis_parallel_frame(kx, ky, kz, kw, kd, kh),
                          "shape": "board", "edges": edges})
        for s_box, s_info in strip_boxes:
            s_shape = _box(*s_box)
            if s_shape:
                shapes.append(s_shape)
                parts.append({"label": _tr("Lipping divider board"), "type": "lipping",
                              "part_id": zb_id,
                              "l": round(s_info["length"], 1), "b": round(thickness, 1),
                              "d": round(s_info["thickness"], 1),
                              "edge": s_info["edge"], **edge_band.stamp(s_info)})
        # Joint stubs: the divider board meets the X limiting panel that applies
        # at the left/right (side or a divider side already crossed, see
        # bounds["x0_part_id"]/["x1_part_id"]); like the divider side above,
        # category "cabinet" (structural, not a support).
        zb_beam = (x0, pos, x1, pos + thickness)
        zb_z = pos + thickness / 2
        # Its OWN position per joint, near the respective end (left/right),
        # like the divider side above, the same bug/the same fix.
        # FIXED mm distance from the real end, see the divider side above.
        zb_marker_distance = min(_JOINT_MARKER_DISTANCE_MM, max(0.0, (x1 - x0) / 2 - 0.1))
        for part_side, x_pos in ((bounds.get("x0_part_id", "side_left"), x0 + zb_marker_distance),
                                   (bounds.get("x1_part_id", "side_right"), x1 - zb_marker_distance)):
            shapes.append(None)
            parts.append({
                "type": "connector_joint", "category": "cabinet",
                "joint_id": f"{zb_id}::{part_side}",
                "label": f"{part_names.name(zb_id)} – {part_names.name(part_side)}",
                "panels": (zb_id, part_side),
                "pos": (x_pos, zb_z), "beam": zb_beam,
            })
        # z0_part_id/z1_part_id: which panel limits this branch at the top/
        # bottom, like x0_part_id/x1_part_id for the divider side.
        _build_node(node.get("sub_a"), dict(bounds, z1=pos, z1_part_id=zb_id),
                     shapes, parts, fb_rv, fb_rh, counter=counter, ctx=ctx, p=p,
                     path=tuple(path) + ("sub_a",))
        _build_node(node.get("sub_b"), dict(bounds, z0=pos + thickness, z0_part_id=zb_id),
                     shapes, parts, fb_rv, fb_rh, counter=counter, ctx=ctx, p=p,
                     path=tuple(path) + ("sub_b",))


def get_interior_door_positions(obj):
    """
    Door positions from the interior tree system (front type per
    compartment via the canvas tab). For hinge hole positions/TechDraw.
    The only source since TuerBuilder was removed (2026-09-05).
    """
    json_str = str(obj.InteriorData or "")
    if not json_str.strip():
        return []
    try:
        root = _without_empty_sk(json.loads(json_str))
    except (ValueError, TypeError):
        return []
    bounds = compute_ia_bounds(obj)
    divider.resolve_equal(root, bounds)
    p   = _read_door_params(obj)
    # only the door positions are wanted: never finger joints here (the front view
    # asks while it paints, user 2026-12-16)
    skp = dict(_read_sk_params(obj), simple=True)
    on_x0, on_x1, on_z1 = _compute_fpl_overlay(obj, p)
    doors_info = []
    _build_fronts_node(root, bounds, p, shapes=[], parts=[],
                         on_x0=on_x0, on_x1=on_x1, **_rails_overlay(bounds, p, on_z1),
                         skp=skp, doors_info=doors_info)
    return doors_info


def get_interior_used_hole_positions(obj):
    """
    Hole row positions taken by divider boards (ZB) (cabinet-absolute),
    for the hinge collision avoidance.
    """
    from hinge_calc import hole_row_in_range

    json_str = str(obj.InteriorData or "")
    if not json_str.strip():
        return set()
    try:
        root = _without_empty_sk(json.loads(json_str))
    except (ValueError, TypeError):
        return set()

    bounds  = compute_ia_bounds(obj)
    divider.resolve_equal(root, bounds)
    used = set()

    def _collect(node, z0, z1):
        if not node:
            return
        div = node.get("divider")
        if not div:
            return
        typ = div.get("type", "ZS")
        if typ == "ZS":
            # ZS only divides in X, the Z bounds stay the same for both children
            _collect(node.get("sub_a"), z0, z1)
            _collect(node.get("sub_b"), z0, z1)
            return
        # ZB: find the board range in Z (identical to _build_node)
        thickness = float(div.get("thickness", 19))
        lw_a, lw_b = div.get("lw_a"), div.get("lw_b")
        if lw_a is not None:
            pos = z0 + float(lw_a)
        elif lw_b is not None:
            pos = z1 - float(lw_b) - thickness
        else:
            return
        # all hole row points that lie in the board range are taken
        used.update(hole_row_in_range(pos, pos + thickness, bounds["raster_z0"]))
        _collect(node.get("sub_a"), z0, pos)
        _collect(node.get("sub_b"), pos + thickness, z1)

    _collect(root, bounds["z0"], bounds["z1"])
    return used


def _fronts_edge(obj, key):
    """Kind / decor of the fronts' edge band: the cabinet's own
    (CabinetMaterials.fronts.edges.all, user 2026-12-24), else the settings
    (edge_band.fronts.*)."""
    import part_material
    own = (part_material.from_text(getattr(obj, "CabinetMaterials", "") or "").get("fronts") or {})
    e = ((own.get("edges") or {}).get("all") or {}) if isinstance(own.get("edges"), dict) else {}
    if isinstance(e, dict) and key in e:
        return str(e.get(key) or "")
    return str(project.get(getattr(obj, "Document", None), f"edge_band.fronts.{key}") or "")
