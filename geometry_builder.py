"""
geometry_builder.py - creates all cabinet panels as Part shapes.

Coordinate system (FreeCAD standard):
  X = width   (left → right)
  Y = depth   (front → back)
  Z = height  (bottom → top)

Construction principle (depth, see cabinet_depth.py):
  - Side/bottom/top REBATED/GROOVED at this edge (or an applied
    or no back panel): cut depth = cabinet_depth.panel_depth(); with an
    applied back panel t - lip - rw, otherwise the full t - lip; the
    groove/rebate is only milled in, the panel is not shortened.
  - Side/bottom/top NOT rebated/grooved at this edge
    (screwed in behind, rebate tick box off): butts against the front
    face of the back panel, depth = cabinet_depth.clear_depth() - lip -
    setback, no milling.
  - Back panel: sits at the back end; width = b, thickness rw towards the
    back. Position + groove/rebate milling from korpus_t (= t - rw) and
    _rw_y_front, untouched by the depth reform of 2026-08-30.
  - Loose shelves: between the sides, with a gap at the front
"""

import json
import choices

import FreeCAD
from messages import report as _report   # notes also in the side (S4)
import Part
import cabinet_depth
import edge_band
import side_length
import project
import part_names
from interior_builder import build_interior, compute_ia_bounds
import i18n

_tr = i18n.translator("geometry_builder")

END_PANEL_LABEL = {"left": _tr("End panel left"), "right": _tr("End panel right")}
END_PANEL_LIP_LABEL = {"left": _tr("Lipping end panel left"), "right": _tr("Lipping end panel right")}


def _parse_compartment_widths(compartment_str, n_compartments, inner_b):
    """
    Parses the compartment widths string (CSV, 0 = remainder compartment).
    Returns a list of n_compartments inner widths.
    Fallback: even distribution.
    """
    even = [inner_b / n_compartments] * n_compartments
    if not compartment_str.strip():
        return even
    try:
        vals = [float(v.strip()) for v in compartment_str.split(",")]
    except ValueError:
        return even
    if len(vals) != n_compartments:
        return even
    rest_indices = [i for i, v in enumerate(vals) if v <= 0]
    if len(rest_indices) != 1:
        return even if any(v <= 0 for v in vals) else vals
    rest_idx  = rest_indices[0]
    rest_val  = inner_b - sum(v for i, v in enumerate(vals) if i != rest_idx)
    if rest_val <= 0:
        return even
    vals[rest_idx] = rest_val
    return vals


def _box(x, y, z, w, d, h):
    """Creates a Part.Shape cuboid at position (x,y,z) with size w×d×h."""
    shape = Part.makeBox(w, d, h)
    shape.Placement = FreeCAD.Placement(
        FreeCAD.Vector(x, y, z),
        FreeCAD.Rotation()
    )
    return shape


def _ap_max_length(obj):
    """Longest worktop: own value, otherwise the longest stock length of the
    catalogs (bought worktops) or the length of the raw board of its material
    (cutting plan board sizes, D309)."""
    own = float(obj.WorktopMaxLength or 0)
    if own > 0:
        return own
    try:
        import settings as _ES
        import project
        import cutting_plan
        import part_material
        doc = getattr(obj, "Document", None)
        m = part_material.resolve("worktop", "worktop", lambda p: project.get(doc, p, ""),
                                   obj.CabinetMaterials, obj.PartMaterials)
        # bought in stock lengths (catalog worktop, glued panel): the longest
        # stock length of the catalogs (W2, S1)
        make = str(getattr(obj, "WorktopMake", "") or "board")
        import worktop_make
        if make in worktop_make.LENGTHS:
            import catalog
            longest = worktop_make.max_length(catalog.shown(), m.get("decor", ""), make,
                                              float(obj.WorktopThickness))
            if longest:
                return float(longest)
        boards = _ES.get("cutting.boards")
        return float(cutting_plan.board_format(boards, m.get("kind", ""))[0])
    except Exception:
        return 0.0


def _ap_band_spare(strip, range_):
    """Leave out the strip at the front in the x range range_: [(box, info)]."""
    if not range_:
        return strip
    lo, hi = range_
    out = []
    for box, info in strip:
        if info.get("edge") != "front":
            out.append((box, info))
            continue
        x, y, z, wx, wy, wz = box
        for a, b in ((x, min(x + wx, lo)), (max(x, hi), x + wx)):
            if b - a > 0.5:
                out.append(((a, y, z, b - a, wy, wz), dict(info, length=round(b - a, 1))))
    return out


def build_cabinet_shapes(obj):
    """
    Builds all cabinet shapes and returns (shapes, parts_list).
      shapes:     list of Part.Shape objects
      parts_list: list of dicts with label/width/depth/height for the build list
    """
    b      = float(obj.Width)
    h      = float(obj.Height)
    t      = float(obj.Depth)
    s      = float(obj.CabinetThickness)
    rw     = float(obj.BackPanelThickness)
    lip    = float(obj.LippingThickness)

    # Edge band back/top/bottom per panel: the per-panel override on the
    # object (CabinetEdgeBands, JSON) beats the layered project/global
    # default (edge_band.<edge>.*). The front edge stays LippingThickness.
    _kb_doc = getattr(obj, "Document", None)
    try:
        _kb_override = json.loads(obj.CabinetEdgeBands or "{}")
        if not isinstance(_kb_override, dict):
            _kb_override = {}
    except (ValueError, TypeError):
        _kb_override = {}
    # Resolve the layered project/global default once (project.get
    # does not cache; do not read it from disk again per panel edge).
    # front = lipping: thickness LippingThickness, kind + decor from edge_band.front
    _kb_default = edge_band.default_read(
        lambda p: project.get(_kb_doc, p))
    # edges the cabinet kind bands because you see them (wall cabinet:
    # the bottom edges; cabinet_kinds.visible_bands)
    # the cabinet's Hinten / Oben / Unten (user 2026-12-23): its own, else the
    # settings, Oben / Unten also from the cabinet kind; Oben / Unten band the
    # edges on the outside of the top / bottom corners (cabinet_kinds.outer_bands)
    import cabinet_kinds
    import part_material
    _kb_get = lambda p: project.get(_kb_doc, p)
    _kb_cab = edge_band.cabinet_setting(
        _kb_get, part_material.from_text(getattr(obj, "CabinetMaterials", "") or ""),
        cabinet_kinds.visible_edges(cabinet_kinds.kind_of(
            {p: getattr(obj, p, None) for p in cabinet_kinds._VALUE_PROPS}), _kb_get))
    _kb_visible = cabinet_kinds.outer_bands(obj, _kb_cab["top"]["active"], _kb_cab["bottom"]["active"])
    # the front edge material: the cabinet's own, else the settings' (user 2026-12-24)
    _kb_fk = part_material.front_edge_kind(_kb_get, getattr(obj, "CabinetMaterials", "") or "")
    _kb_default["front"] = dict(_kb_default.get("front") or {}, kind=_kb_fk,
                                material=edge_band.material_text(_kb_fk, ""))

    # Bottom Z depends on the plinth type
    bottom_z = 0.0
    if obj.PlinthKind == "plinth_front":
        bottom_z = float(obj.PlinthHeight)
    elif obj.PlinthKind == "feet":
        bottom_z = float(obj.FootHeight)

    shapes = []
    parts  = []

    def add(x, y, z, w, d, ht, label, *, sl, sb, sd, typ="cabinet", part_id=None,
            frame=None, form="board", edges=None, features=None):
        """sl/sb/sd = build list L/B/D (semantic, independent of FC coordinates).
        typ = part category for the colour/visibility filter (see CabinetFeature._COLORS).
        part_id = stable, readable id for the multi-part cabinet
        migration (front counterpart: front_id in interior_builder), additive,
        not persisted, every execute() builds it fresh. None = the part
        stays in the compound (category not converted yet).
        frame/form/edges/features = parts contract (see edge_band.py): frame
        = local coordinate frame (today identity from (x,y,z)), form =
        "board"/"bounds"/"cylinder", edges = named edge band edges,
        features = machining features (groove/rebate/...). All additive/optional."""
        shapes.append(_box(x, y, z, w, d, ht))
        part = {"label": label, "type": typ,
                "l": round(sl, 1), "b": round(sb, 1), "d": round(sd, 1)}
        if part_id is not None:
            part["part_id"] = part_id
        part["bounds"] = frame if frame is not None else edge_band.axis_parallel_frame(x, y, z, w, d, ht)
        part["shape"] = form
        if edges is not None:
            part["edges"] = edges
        if features:
            part["features"] = features
        parts.append(part)

    cabinet_t = t - rw
    panel_y  = lip

    # ── Read back panel parameters early (sides/bottoms need them) ────────
    _rw_constr  = str(obj.BackPanelConstruction)
    _rw_ob_rebate = bool(obj.BackPanelRebateTop)
    _rw_ub_rebate = bool(obj.BackPanelRebateBottom)
    _rw_l_rebate  = bool(obj.BackPanelRebateLeft)
    _rw_r_rebate  = bool(obj.BackPanelRebateRight)
    _rw_indent    = float(obj.BackPanelInset)
    _rw_rebate_d   = float(obj.BackPanelRebateDepth)
    _rw_rebated = _rw_constr == "rebated"
    _rw_used = _rw_constr == "grooved"
    _rw_groove_rebate = _rw_rebated or _rw_used
    # Y position of the back panel front edge (for the groove/rebate calculation)
    _rw_y_front = cabinet_t - _rw_indent

    # Cut depth side/bottom/top/loose shelf: ONE formula per back panel
    # construction (cabinet_depth.py). With an applied back panel shortened
    # by its thickness; with rebated/grooved/inset/none the rebated/grooved
    # panel runs the full depth (the groove/rebate is only milled in).
    # Since phase 4 every side/bottom computes its nominal size itself
    # (panel_depth/clear_depth with lipping=0, then edge_band.
    # split_cuboid); panel_d stays only for the stop panel.
    panel_d  = cabinet_depth.panel_depth(t, lip, rw, _rw_constr)
    _has_rw = _rw_constr != "none"

    def _cut_groove_rebate(shape, cx, cy, cz, cw, cd, ch):
        """Subtracts a cuboid (groove/rebate) from shape and returns the result."""
        if cw <= 0 or cd <= 0 or ch <= 0:
            return shape
        c = Part.makeBox(cw, cd, ch)
        c.Placement = FreeCAD.Placement(FreeCAD.Vector(cx, cy, cz), FreeCAD.Rotation())
        return shape.cut(c)

    def _warning_intersection(part_label, y0, y1, ref_y0, ref_y1, ref_label):
        """Only a report view warning, blocks nothing. Since a negative
        setback is allowed (2026-08-22, see memory
        project_schrankdesigner_multiobject), a cabinet side can reach further
        than intended and overlap with the door (overlay) or the back panel,
        which are both computed completely independently of the side
        geometry. Not a sensible construction, but no reason to abort the
        recompute (user decision: soft warning instead of a hard block/greyout,
        since a warning can explain WHAT to change, a disabled field cannot)."""
        if max(y0, ref_y0) < min(y1, ref_y1):
            _report(
                _tr("[{0}] {1} overlaps {2} (check the setback value): the geometry is built anyway.").format(obj.Label, part_names.name(part_label), ref_label) + "\n"
                )

    # ── Read the corner joint (affects the side height) ───────────────
    _ob_typ_v  = str(obj.TopKind)
    _ub_typ_v  = str(obj.BottomKind)
    _ob_corner_l  = str(obj.CornerJointTopLeft)
    _ob_corner_r  = str(obj.CornerJointTopRight)
    _ub_corner_l  = str(obj.CornerJointBottomLeft)
    _ub_corner_r  = str(obj.CornerJointBottomRight)
    _ob_d      = float(obj.TopThickness)
    _ub_d      = float(obj.BottomThickness)

    def _side_z_h(corner_top, corner_bot):
        top_red = _ob_d if (_ob_typ_v != "none" and corner_top != "side_through") else 0
        bot_red = _ub_d if (_ub_typ_v != "none" and corner_bot != "side_through") else 0
        return bottom_z + bot_red, h - top_red - bot_red

    # ── Edge band contract (phase 1: only the front edge can be active,
    #    = today's single lipping; exposed only drives the UI default
    #    ticks, NEVER the geometry, see edge_band.py) ────────────────────────
    _CABINET_GEOM_MAP = {"front": "l", "back": "l", "top": "b", "bottom": "b"}

    def _kb_ov(part_id, edge):
        e = (_kb_override.get(part_id) or {}).get(edge)
        if not isinstance(e, dict) and edge == "front" and part_id.startswith("end_panel_"):
            # without its own: like the front of the worktop (user 2026-12-17, b)
            e = (_kb_override.get("worktop") or {}).get(edge)
        return e if isinstance(e, dict) else None

    _kb_solid_seen = {}

    def _kb_solid(part_id):
        """Is this part's board solid wood (E1, user 2026-12-24: then no edge
        band unless the part sets one)?"""
        if part_id not in _kb_solid_seen:
            key = dict(part_material.PARTS).get(part_id, "side")
            m = part_material.resolve(key, part_id, _kb_get, getattr(obj, "CabinetMaterials", "") or "",
                                      getattr(obj, "PartMaterials", "") or "")
            _kb_solid_seen[part_id] = m.get("board") == "solid"
        return _kb_solid_seen[part_id]

    def _kb_thickness(part_id, edge):
        """Band thickness for a back/top/bottom panel edge: per-panel
        override (the active flag counts), otherwise the project/global default
        (only if edge_band.<edge>.active). 0 = no band."""
        e = _kb_ov(part_id, edge)
        if e is not None and "active" in e:
            return float(e.get("thickness", 0.0) or 0.0) if e.get("active") else 0.0
        if _kb_solid(part_id):
            return 0.0
        if edge == "back":
            return _kb_cab["back"]["thickness"]
        seen = _kb_visible.get((part_id, edge))
        return float(_kb_cab[seen]["thickness"]) if seen else 0.0

    def _kb_material(part_id, edge):
        """{"kind", "decor"} of an edge: own value on the part, otherwise the
        edge band setting (no inheriting of the board's decor, D188)."""
        e = _kb_ov(part_id, edge)
        if e is not None and (e.get("kind") or e.get("decor")):
            return {"kind": str(e.get("kind") or ""), "decor": str(e.get("decor") or "")}
        if edge == "front":
            d = _kb_default.get("front", {})
        elif edge == "back":
            d = _kb_cab["back"]
        else:
            d = _kb_cab.get(_kb_visible.get((part_id, edge)) or edge, {})
        return {"kind": d.get("kind", ""), "decor": d.get("decor", "")}

    def _panel_edges(front_thickness, *, part_id=None,
                      exp_back=False, exp_top=False, exp_bottom=False):
        """Edge dict of a cabinet panel. Front edge = `front_thickness`
        (LippingThickness). With `part_id` set, all four edges come from
        the per-panel override or the project/global `edge_band.*` layer;
        without `part_id` it stays with the plain front edge band (old
        behaviour, for rails)."""
        if part_id is None:
            vm = _kb_default.get("front", {})
            return edge_band.build_edges(
                geometry_map=_CABINET_GEOM_MAP, front=front_thickness,
                exposed_map={"front": True, "back": exp_back,
                               "top": exp_top, "bottom": exp_bottom},
                kind=vm.get("kind", ""), decor=vm.get("decor", ""))
        # front: per-panel override (D29), otherwise the lipping
        e = _kb_ov(part_id, "front")
        if e is not None and "active" in e:
            v_d = float(e.get("thickness", 0.0) or 0.0) if e.get("active") else 0.0
        else:
            v_d = 0.0 if _kb_solid(part_id) else front_thickness
        raw = {
            "front":  dict(_kb_material(part_id, "front"), thickness=v_d, exposed=True),
            "back": dict(_kb_material(part_id, "back"),
                           thickness=_kb_thickness(part_id, "back"), exposed=exp_back),
            "top":   dict(_kb_material(part_id, "top"),
                           thickness=_kb_thickness(part_id, "top"), exposed=exp_top),
            "bottom":  dict(_kb_material(part_id, "bottom"),
                           thickness=_kb_thickness(part_id, "bottom"), exposed=exp_bottom),
        }
        return edge_band.from_dict(raw, _CABINET_GEOM_MAP)

    def _back_free(rw_edge_rebate):
        """Back edge normally visible: full depth branch (not screwed in
        behind) AND no applied back panel."""
        return (_rw_constr != "applied") and not (_has_rw and not rw_edge_rebate)

    def _side_z_free(bottom_typ, corner):
        """Top/bottom edge of a side visible if bottom/top does NOT run through
        there (the side's end grain lies outside)."""
        return not (bottom_typ != "none" and corner != "side_through")

    def _bottom_x_free(corner):
        """Left/right end grain of bottom/top visible if it runs through
        there (up to X=0 or X=width)."""
        return corner != "side_through"

    # ── Subtractive edge band for cabinet panels (phase 4) ────────────────
    #    Core cuboid + 0..4 lipping strips from edge_band.split_cuboid
    #    (core + band = nominal size on the edge axis). Replaces the additive
    #    lipping strip; only the front edge active gives exactly the old
    #    result (panel + front band = old panel depth + lip). Axis layout
    #    per panel type (l/b/d -> world axis):
    _SIDE_AXES      = {"l": "z", "b": "y"}   # side/stop panel: l=height, b=depth, d=x
    _SIDE_EDGES_LOCATION = {"front": ("y", True), "back": ("y", False),
                          "bottom": ("z", True), "top": ("z", False)}
    _BOTTOM_AXES      = {"l": "x", "b": "y"}   # bottom/top: l=width, b=depth, d=z
    _BOTTOM_EDGES_LOCATION = {"front": ("y", True), "back": ("y", False),
                          "bottom": ("x", True), "top": ("x", False)}

    def _split_panel(nominal_box, axes, edges_location, edges, part_label):
        """edge_band.split_cuboid with a fallback: on ValueError (band >=
        panel size) a warning + core == nominal box, no strips."""
        try:
            return edge_band.split_cuboid(tuple(nominal_box), axes,
                                             edges_location, edges)
        except ValueError:
            _report(_tr("[{0}] {1}: edge band >= panel size, built without band").format(
                obj.Label, part_names.name(part_label)) + "\n")
            return tuple(nominal_box), []

    def _emit_strip(strip_boxes, panel_thickness, label, part_id):
        """Append strips (from split_cuboid) as typ=lipping parts:
        L = run length, B = panel thickness, D = band thickness (like the old
        lipping()). Append the core first, then these strips. `edge` +
        `material` per strip as in the interior (interior_builder ZS)."""
        for s_box, s_info in strip_boxes:
            sx, sy, sz, swx, swy, swz = s_box
            long = s_info["length"]
            add(sx, sy, sz, swx, swy, swz, label,
                sl=max(long, panel_thickness), sb=min(long, panel_thickness),
                sd=s_info["thickness"], typ="lipping", part_id=part_id)
            parts[-1]["edge"] = s_info["edge"]
            parts[-1].update(edge_band.stamp(s_info))

    # ── Sides ─────────────────────────────────────────────────────────
    sl_typ  = str(obj.LeftSideKind)
    sr_typ  = str(obj.RightSideKind)
    sl_s    = float(obj.LeftSideThickness)   # own thickness
    sr_s    = float(obj.RightSideThickness)
    sl_rv   = float(obj.LeftSideSetbackFront)
    sl_rh   = float(obj.LeftSideSetbackBack)
    sr_rv   = float(obj.RightSideSetbackFront)
    sr_rh   = float(obj.RightSideSetbackBack)

    sl_s_cur = sl_s if sl_typ == "board" else 0
    sr_s_cur = sr_s if sr_typ == "board" else 0

    # For the overlap warning below: Y range of the overlay door
    # (global, like in the old AussenseitenBuilder.py: DoorPosition applies
    # cabinet-wide, regardless of whether this cabinet has a front itself,
    # see memory).
    _door_location_check = str(obj.DoorPosition)
    if _door_location_check == "overlay":
        _door_y0 = -(float(obj.DoorSetback) + float(obj.DoorThickness))
        _door_y1 = 0.0
    else:
        _door_y0 = _door_y1 = None
    # sl_y/sl_d_act, sr_y/sr_d_act: stay None if the side in question is
    # not built at all; referenced by the back panel overlap check
    # further down (after the back panel is built).
    sl_y = sl_d_act = None
    sr_y = sr_d_act = None

    if sl_typ == "board":
        sl_z, sl_h = _side_z_h(_ob_corner_l, _ub_corner_l)
        _vu, _vo = side_length.extension(obj, "left")   # down to the floor / scribe
        sl_z, sl_h = sl_z - _vu, sl_h + _vu + _vo
        sl_fd = min(_rw_rebate_d, max(0.0, sl_s - 6))  # Restplattendicke ≥ 6mm
        sl_edges = _panel_edges(
            lip, part_id="side_left",
            exp_back=_back_free(_rw_l_rebate),
            exp_top=_side_z_free(_ob_typ_v, _ob_corner_l),
            exp_bottom=_side_z_free(_ub_typ_v, _ub_corner_l))
        # Nominal depth (finished front face to back panel front face):
        # computed with lipping=0; split_cuboid then subtracts EVERY active
        # band edge (front/back/top/bottom), core + bands = nominal size.
        if _has_rw and not _rw_l_rebate:
            sl_nominal_d = cabinet_depth.clear_depth(t, rw, _rw_constr, _rw_indent) \
                        - sl_rv - sl_rh                  # screwed in behind, no groove/rebate
        else:
            sl_nominal_d = cabinet_depth.panel_depth(t, 0.0, rw, _rw_constr) \
                        - sl_rv - sl_rh
        if sl_nominal_d > 0 and sl_h > 0:
            core_box, strip = _split_panel(
                (0, sl_rv, sl_z, sl_s, sl_nominal_d, sl_h),
                _SIDE_AXES, _SIDE_EDGES_LOCATION, sl_edges, "side_left")
            kx, ky, kz, kwx, kwy, kwz = core_box
            sl_y, sl_d_act = ky, kwy
            shape = _box(kx, ky, kz, kwx, kwy, kwz)
            _sl_rebate = (not (_has_rw and not _rw_l_rebate)) and _rw_groove_rebate \
                       and _rw_l_rebate and sl_fd > 0
            if _sl_rebate:
                cy = _rw_y_front
                cd = (ky + kwy - cy) if _rw_rebated else min(rw, ky + kwy - cy)
                shape = _cut_groove_rebate(shape, sl_s - sl_fd, cy, kz, sl_fd, cd, kwz)
            shapes.append(shape)
            _part_sl = {"label": _tr("Left side"), "type": "cabinet", "part_id": "side_left",
                        "l": round(kwz, 1), "b": round(sl_d_act, 1), "d": round(sl_s, 1),
                        "bounds": edge_band.axis_parallel_frame(kx, ky, kz, kwx, kwy, kwz),
                        "shape": "board", "edges": sl_edges}
            if _sl_rebate:
                _part_sl["features"] = [{"kind": "groove" if _rw_used else "rebate",
                                         "edge": "back", "depth": round(sl_fd, 1),
                                         "width": round(cd, 1),
                                         "distance": round((ky + kwy) - (cy + cd), 1)}]
            parts.append(_part_sl)
            _emit_strip(strip, sl_s, _tr("Lipping side"), "side_left")
            if _door_y0 is not None:
                _warning_intersection("side_left", sl_rv, sl_y + sl_d_act,
                                          _door_y0, _door_y1, _tr("the overlay door"))
    if sr_typ == "board":
        sr_z, sr_h = _side_z_h(_ob_corner_r, _ub_corner_r)
        _vu, _vo = side_length.extension(obj, "right")
        sr_z, sr_h = sr_z - _vu, sr_h + _vu + _vo
        sr_fd = min(_rw_rebate_d, max(0.0, sr_s - 6))
        sr_edges = _panel_edges(
            lip, part_id="side_right",
            exp_back=_back_free(_rw_r_rebate),
            exp_top=_side_z_free(_ob_typ_v, _ob_corner_r),
            exp_bottom=_side_z_free(_ub_typ_v, _ub_corner_r))
        if _has_rw and not _rw_r_rebate:
            sr_nominal_d = cabinet_depth.clear_depth(t, rw, _rw_constr, _rw_indent) \
                        - sr_rv - sr_rh
        else:
            sr_nominal_d = cabinet_depth.panel_depth(t, 0.0, rw, _rw_constr) \
                        - sr_rv - sr_rh
        if sr_nominal_d > 0 and sr_h > 0:
            core_box, strip = _split_panel(
                (b - sr_s, sr_rv, sr_z, sr_s, sr_nominal_d, sr_h),
                _SIDE_AXES, _SIDE_EDGES_LOCATION, sr_edges, "side_right")
            kx, ky, kz, kwx, kwy, kwz = core_box
            sr_y, sr_d_act = ky, kwy
            shape = _box(kx, ky, kz, kwx, kwy, kwz)
            _sr_rebate = (not (_has_rw and not _rw_r_rebate)) and _rw_groove_rebate \
                       and _rw_r_rebate and sr_fd > 0
            if _sr_rebate:
                cy = _rw_y_front
                cd = (ky + kwy - cy) if _rw_rebated else min(rw, ky + kwy - cy)
                shape = _cut_groove_rebate(shape, b - sr_s, cy, kz, sr_fd, cd, kwz)
            shapes.append(shape)
            _part_sr = {"label": _tr("Right side"), "type": "cabinet", "part_id": "side_right",
                        "l": round(kwz, 1), "b": round(sr_d_act, 1), "d": round(sr_s, 1),
                        "bounds": edge_band.axis_parallel_frame(kx, ky, kz, kwx, kwy, kwz),
                        "shape": "board", "edges": sr_edges}
            if _sr_rebate:
                _part_sr["features"] = [{"kind": "groove" if _rw_used else "rebate",
                                         "edge": "back", "depth": round(sr_fd, 1),
                                         "width": round(cd, 1),
                                         "distance": round((ky + kwy) - (cy + cd), 1)}]
            parts.append(_part_sr)
            _emit_strip(strip, sr_s, _tr("Lipping side"), "side_right")
            if _door_y0 is not None:
                _warning_intersection("side_right", sr_rv, sr_y + sr_d_act,
                                          _door_y0, _door_y1, _tr("the overlay door"))

    # ── Bottom/top: L=width, B=depth, D=thickness ────────────────────
    ob_typ = str(obj.TopKind)
    ub_typ = str(obj.BottomKind)

    ob_corner_l = str(obj.CornerJointTopLeft)
    ob_corner_r = str(obj.CornerJointTopRight)
    ob_indent  = float(obj.TopInset)
    ub_corner_l = str(obj.CornerJointBottomLeft)
    ub_corner_r = str(obj.CornerJointBottomRight)
    ub_indent  = float(obj.BottomInset)

    ob_tv    = float(obj.TopRailFrontWidth)
    ob_th    = float(obj.TopRailBackWidth)
    ob_tv_o  = str(obj.TopRailFrontOrient)
    ob_th_o  = str(obj.TopRailBackOrient)
    ob_rv    = float(obj.TopSetbackFront)
    ob_rh    = float(obj.TopSetbackBack)

    ub_tv    = float(obj.BottomRailFrontWidth)
    ub_th    = float(obj.BottomRailBackWidth)
    ub_tv_o  = str(obj.BottomRailFrontOrient)
    ub_th_o  = str(obj.BottomRailBackOrient)
    ub_rv    = float(obj.BottomSetbackFront)
    ub_rh    = float(obj.BottomSetbackBack)

    def _bottom_x(corner_l, corner_r):
        """X start and width for bottom/top based on the corner joint."""
        x0 = sl_s_cur if corner_l == "side_through" else 0
        x1 = b - (sr_s_cur if corner_r == "side_through" else 0)
        return x0, x1 - x0

    def _th_covers(th, th_o, rh):
        """The back rail lies right at the back and covers the back panel (like a
        bottom), only with the back panel between the sides (not applied)."""
        return (th > 0 and th_o == "flat" and rh <= 0
                and _has_rw and _rw_constr != "applied")

    def _bottom_back(rebate):
        """Back edge of a bottom/top (see ub_nom_d/ob_nom_d below)."""
        if _has_rw and not rebate:
            return cabinet_depth.clear_depth(t, rw, _rw_constr, _rw_indent)
        return cabinet_depth.panel_depth(t, 0.0, rw, _rw_constr)

    def _before_rw():
        """Rearmost position for a part IN FRONT of the back panel."""
        return min(cabinet_t, _rw_y_front) if _has_rw else cabinet_t

    def _traverse_shapes(x0, bw, rv, tv, tv_o, rh, th, th_o, z_flat, lv, lh, thickness,
                         top):
        """Rail at the front and/or back, lying or standing."""
        if tv > 0:
            y = panel_y + rv
            if tv_o == "on_edge":
                # at the top from the top level downwards, at the bottom from the bottom upwards
                z_tv = z_flat - tv + thickness if top else z_flat
                add(x0, y, z_tv, bw, thickness, tv, part_names.name(lv), sl=bw, sb=tv, sd=thickness, part_id=lv)
                # standing front rail: the band covers the whole front
                # FACE (not a narrow edge), stays additive, inline.
                if lip > 0:
                    add(x0, rv, z_tv, bw, lip, tv, _tr("Lipping {0}").format(part_names.name(lv)),
                        sl=max(bw, tv), sb=min(bw, tv), sd=lip,
                        typ="lipping", part_id=lv)
                    _vm = _kb_default.get("front", {})
                    parts[-1].update(edge_band.stamp(_vm))
            else:
                d = min(tv, cabinet_t - y)
                if d > 0:
                    tv_edges = _panel_edges(lip)
                    core_box, strip = _split_panel(
                        (x0, rv, z_flat, bw, d + lip, thickness),
                        _BOTTOM_AXES, _BOTTOM_EDGES_LOCATION, tv_edges, lv)
                    kx, ky, kz, kwx, kwy, kwz = core_box
                    add(kx, ky, kz, kwx, kwy, kwz, part_names.name(lv),
                        sl=bw, sb=kwy, sd=thickness, part_id=lv)
                    _emit_strip(strip, thickness, _tr("Lipping {0}").format(part_names.name(lv)), lv)
        if th > 0:
            # Back rail and back panel (user 2026-11-08: the back panel ran
            # through the rail): lying right at the back it covers the back panel
            # like a bottom (same back edge, groove/rebate, back panel ends at it);
            # otherwise it stands IN FRONT of the back panel and the back panel
            # runs up to the edge.
            if _th_covers(th, th_o, rh):
                rebate = _rw_ob_rebate if top else _rw_ub_rebate
                back = _bottom_back(rebate)
                d = min(th, back - panel_y)
                y = back - d
                if d > 0:
                    shape = _box(x0, y, z_flat, bw, d, thickness)
                    fd = min(_rw_rebate_d, max(0.0, thickness - 6))
                    features = None
                    if _rw_groove_rebate and rebate and fd > 0:
                        cy = _rw_y_front
                        cd = (back - cy) if _rw_rebated else min(rw, back - cy)
                        cz = z_flat if top else z_flat + thickness - fd
                        shape = _cut_groove_rebate(shape, x0, cy, cz, bw, cd, fd)
                        features = [{"kind": "groove" if _rw_used else "rebate",
                                     "edge": "back", "depth": round(fd, 1),
                                     "width": round(cd, 1),
                                     "distance": round(back - (cy + cd), 1)}]
                    add(x0, y, z_flat, bw, d, thickness, part_names.name(lh), sl=bw, sb=d, sd=thickness,
                        part_id=lh, features=features)
                    shapes[-1] = shape
            elif th_o == "on_edge":
                y = _before_rw() - thickness - rh
                # at the top it hangs down from the top level, at the bottom it
                # stands upwards on the bottom level
                z = z_flat - th + thickness if top else z_flat
                add(x0, y, z, bw, thickness, th, part_names.name(lh),
                    sl=bw, sb=th, sd=thickness, part_id=lh)
            else:
                d = min(th, cabinet_t)
                y = _before_rw() - d - rh
                if d > 0 and y >= panel_y:
                    add(x0, y, z_flat, bw, d, thickness, part_names.name(lh), sl=bw, sb=d, sd=thickness, part_id=lh)

    inner_w = b - sl_s_cur - sr_s_cur

    # The type decides which rails are built
    ub_has_tv = ub_typ in ("two_rails", "rail_front")
    ub_has_th = ub_typ in ("two_rails", "rail_back")
    ob_has_tv = ob_typ in ("two_rails", "rail_front")
    ob_has_th = ob_typ in ("two_rails", "rail_back")

    # ── Lower bottom ──────────────────────────────────────────────────
    # inset = Y offset from the front (no X offset)
    ub_x0, ub_w = _bottom_x(ub_corner_l, ub_corner_r)
    if ub_typ == "board":
        ub_fd = min(_rw_rebate_d, max(0.0, _ub_d - 6))
        ub_edges = _panel_edges(
            lip, part_id="bottom",
            exp_back=_back_free(_rw_ub_rebate),
            exp_top=_bottom_x_free(ub_corner_r),
            exp_bottom=_bottom_x_free(ub_corner_l))
        if _has_rw and not _rw_ub_rebate:
            ub_nominal_d = cabinet_depth.clear_depth(t, rw, _rw_constr, _rw_indent) - ub_indent
        else:
            ub_nominal_d = cabinet_depth.panel_depth(t, 0.0, rw, _rw_constr) - ub_indent
        # Overhang left/right (only for a through corner) and front
        _ul, _ur, _uv = side_length.bottom_overhang(obj, top=False)
        if ub_nominal_d > 0:
            core_box, strip = _split_panel(
                (ub_x0 - _ul, ub_indent - _uv, bottom_z, ub_w + _ul + _ur, ub_nominal_d + _uv, _ub_d),
                _BOTTOM_AXES, _BOTTOM_EDGES_LOCATION, ub_edges, "bottom")
            kx, ky, kz, kwx, kwy, kwz = core_box
            ub_pd_act = kwy
            shape = _box(kx, ky, kz, kwx, kwy, kwz)
            _ub_rebate = (not (_has_rw and not _rw_ub_rebate)) and _rw_groove_rebate \
                       and _rw_ub_rebate and ub_fd > 0
            if _ub_rebate:
                cy = _rw_y_front
                cd = (ky + kwy - cy) if _rw_rebated else min(rw, ky + kwy - cy)
                shape = _cut_groove_rebate(shape, kx, cy, bottom_z + _ub_d - ub_fd, kwx, cd, ub_fd)
            shapes.append(shape)
            _part_ub = {"label": _tr("Bottom"), "type": "cabinet", "part_id": "bottom",
                        "l": round(kwx, 1), "b": round(ub_pd_act, 1), "d": round(_ub_d, 1),
                        "bounds": edge_band.axis_parallel_frame(kx, ky, kz, kwx, kwy, kwz),
                        "shape": "board", "edges": ub_edges}
            if _ub_rebate:
                _part_ub["features"] = [{"kind": "groove" if _rw_used else "rebate",
                                         "edge": "back", "depth": round(ub_fd, 1),
                                         "width": round(cd, 1),
                                         "distance": round((ky + kwy) - (cy + cd), 1)}]
            parts.append(_part_ub)
            _emit_strip(strip, _ub_d, _tr("Lipping bottom"), "bottom")
    _traverse_shapes(ub_x0, ub_w,
                     ub_rv, ub_tv if ub_has_tv else 0, ub_tv_o,
                     ub_rh, ub_th if ub_has_th else 0, ub_th_o,
                     bottom_z, "rail_bottom_front", "rail_bottom_back", _ub_d, False)

    # ── Upper top ─────────────────────────────────────────────────────
    lid_z = bottom_z + h - _ob_d
    ob_x0, ob_w = _bottom_x(ob_corner_l, ob_corner_r)
    if ob_typ == "board":
        ob_fd = min(_rw_rebate_d, max(0.0, _ob_d - 6))
        ob_edges = _panel_edges(
            lip, part_id="top",
            exp_back=_back_free(_rw_ob_rebate),
            exp_top=_bottom_x_free(ob_corner_r),
            exp_bottom=_bottom_x_free(ob_corner_l))
        if _has_rw and not _rw_ob_rebate:
            ob_nominal_d = cabinet_depth.clear_depth(t, rw, _rw_constr, _rw_indent) - ob_indent
        else:
            ob_nominal_d = cabinet_depth.panel_depth(t, 0.0, rw, _rw_constr) - ob_indent
        _ul, _ur, _uv = side_length.bottom_overhang(obj, top=True)
        if ob_nominal_d > 0:
            core_box, strip = _split_panel(
                (ob_x0 - _ul, ob_indent - _uv, lid_z, ob_w + _ul + _ur, ob_nominal_d + _uv, _ob_d),
                _BOTTOM_AXES, _BOTTOM_EDGES_LOCATION, ob_edges, "top")
            kx, ky, kz, kwx, kwy, kwz = core_box
            ob_pd_act = kwy
            shape = _box(kx, ky, kz, kwx, kwy, kwz)
            _ob_rebate = (not (_has_rw and not _rw_ob_rebate)) and _rw_groove_rebate \
                       and _rw_ob_rebate and ob_fd > 0
            if _ob_rebate:
                cy = _rw_y_front
                cd = (ky + kwy - cy) if _rw_rebated else min(rw, ky + kwy - cy)
                shape = _cut_groove_rebate(shape, kx, cy, lid_z, kwx, cd, ob_fd)
            shapes.append(shape)
            _part_ob = {"label": _tr("Top"), "type": "cabinet", "part_id": "top",
                        "l": round(kwx, 1), "b": round(ob_pd_act, 1), "d": round(_ob_d, 1),
                        "bounds": edge_band.axis_parallel_frame(kx, ky, kz, kwx, kwy, kwz),
                        "shape": "board", "edges": ob_edges}
            if _ob_rebate:
                _part_ob["features"] = [{"kind": "groove" if _rw_used else "rebate",
                                         "edge": "back", "depth": round(ob_fd, 1),
                                         "width": round(cd, 1),
                                         "distance": round((ky + kwy) - (cy + cd), 1)}]
            parts.append(_part_ob)
            _emit_strip(strip, _ob_d, _tr("Lipping top"), "top")
    _traverse_shapes(ob_x0, ob_w,
                     ob_rv, ob_tv if ob_has_tv else 0, ob_tv_o,
                     ob_rh, ob_th if ob_has_th else 0, ob_th_o,
                     lid_z, "rail_top_front", "rail_top_back", _ob_d, True)

    # ── Worktop on top (D303-D305), also over several cabinets
    # (step 3, D308-D310): this cabinet carries it, split at a
    # cabinet edge if it is longer than the raw board
    import worktop
    if worktop.active(obj):
        ap_pieces, ap_away = worktop.pieces_pl(obj, bottom_z + h, _ap_max_length(obj))
        if ap_away:
            _report(
                _tr("[{0}] Worktop: {1} has another height or rotation and does not lie underneath.").format(obj.Label, ", ".join(m.Label for m in ap_away)) + "\n"
                )
        ap_edges = _panel_edges(lip, part_id="worktop", exp_back=False,
                                  exp_top=True, exp_bottom=True)
        # around a corner (L worktop, D451-D459): the piece at the corner
        ap_corner = worktop.corner_pl(obj)
        ap_corner_i = None
        if ap_corner is not None:
            ap_corner_i = 0 if ap_corner["side"] == "left" else len(ap_pieces) - 1
        ap_parts = []          # (first, last+1) index in parts per piece
        for i, (ax, ay, az, aw, ad, adk, seam_l, seam_r) in enumerate(ap_pieces):
            n_start = len(parts)
            edges_i = dict(ap_edges)
            seam_edges = [k for k, f in (("left", seam_l), ("right", seam_r)) if f]
            if i == ap_corner_i and ap_corner["kind"] != "through":
                # Butt joint/mitre at the corner: a seam there, no band, no scribe
                if ap_corner["side"] == "left":
                    seam_l = True
                else:
                    seam_r = True
                seam_edges.append(ap_corner["side"])
            # no band at the seam ("bottom" = left, "top" = right)
            for edge, seam in (("bottom", seam_l), ("top", seam_r)):
                if seam and edge in edges_i:
                    edges_i[edge] = dict(edges_i[edge], thickness=0.0, exposed=False, active=False)
            name = _tr("Worktop") if len(ap_pieces) == 1 else _tr("Worktop {0}").format(i + 1)
            core_box, strip = _split_panel((ax, ay, az, aw, ad, adk), _BOTTOM_AXES,
                                                _BOTTOM_EDGES_LOCATION, edges_i, "worktop")
            if i == ap_corner_i and ap_corner["kind"] == "through":
                # around a corner: no front band where the other panel butts against it
                # (user 2026-11-27: from above you would see it in the seam)
                strip = _ap_band_spare(strip, worktop.seam_range(obj))
            kx, ky, kz, kwx, kwy, kwz = core_box
            shapes.append(_box(kx, ky, kz, kwx, kwy, kwz))
            parts.append({"label": name, "type": "cabinet", "part_id": "worktop",
                          "worktop_make": str(getattr(obj, "WorktopMake", "") or "board"),
                          "l": round(kwx, 1), "b": round(kwy, 1), "d": round(adk, 1),
                          "bounds": edge_band.axis_parallel_frame(kx, ky, kz, kwx, kwy, kwz),
                          "shape": "board", "edges": edges_i})
            if seam_edges:
                parts[-1]["gap_edges"] = sorted(set(seam_edges))
            if i == ap_corner_i:
                parts[-1]["ap_corner"] = ap_corner["kind"]
            n_before = len(parts)
            _emit_strip(strip, adk, _tr("Lipping {0}").format(name) + name, "worktop")
            if i == ap_corner_i and ap_corner["cut"] is not None:
                # Mitre: CabinetFeature cuts the panel and the band strip
                (gx, gy), (nx, ny) = ap_corner["cut"]
                for q in parts[n_before - 1:]:
                    q["ap_mitre"] = {"point": [round(gx, 3), round(gy, 3), round(az - 1.0, 3)],
                                       "normal": [nx, ny, 0.0], "piece": name}
            ap_parts.append((n_start, len(parts)))

        # End panel (waterfall, user 2026-11-28): down the side left/right
        for wg in worktop.end_panels_pl(obj, bottom_z + h):
            side = wg["side"]
            tid = "end_panel_" + side
            kind = wg["kind"]
            wk = _panel_edges(lip, part_id=tid, exp_back=False, exp_top=(kind == "butt_end_panel"),
                               exp_bottom=False)
            if kind != "butt_end_panel" and "top" in wk:
                # at the top in the seam (mitre, under the panel): no band
                wk["top"] = dict(wk["top"], thickness=0.0, exposed=False, active=False)
            if "bottom" in wk:
                wk["bottom"] = dict(wk["bottom"], thickness=0.0, exposed=False, active=False)
            n_start = len(parts)
            core_box, strip = _split_panel(wg["box"], _SIDE_AXES, _SIDE_EDGES_LOCATION, wk,
                                                END_PANEL_LABEL[side])
            kx, ky, kz, kwx, kwy, kwz = core_box
            shapes.append(_box(kx, ky, kz, kwx, kwy, kwz))
            parts.append({"label": END_PANEL_LABEL[side], "type": "cabinet", "part_id": tid,
                          "l": round(kwz, 1), "b": round(kwy, 1), "d": round(kwx, 1),
                          "bounds": edge_band.axis_parallel_frame(kx, ky, kz, kwx, kwy, kwz),
                          "shape": "board", "edges": wk, "worktop_end_panel": kind,
                          "worktop_make": str(getattr(obj, "WorktopMake", "") or "board")})
            if kind != "butt_end_panel":
                parts[-1]["gap_edges"] = ["top"]
            _emit_strip(strip, kwx, END_PANEL_LIP_LABEL[side], tid)
            # at this end the end panel fits against the wall, not the panel:
            # no scribe of the panel there (user 2026-11-29)
            if ap_parts:
                a_e = ap_parts[0 if side == "left" else len(ap_parts) - 1][0]
                parts[a_e]["no_scribe"] = parts[a_e].get("no_scribe", []) + [side]
            if wg["cut"] is not None:
                # Mitre 45 degrees: CabinetFeature cuts the end panel and the end of the
                # panel (including band) (_ap_cut_apply)
                pkt, n_w = wg["cut"]["end_panel"]
                for q in parts[n_start:]:
                    q["worktop_cut"] = [{"point": list(pkt), "normal": list(n_w)}]
                i_end = 0 if side == "left" else len(ap_parts) - 1
                a_, b_ = ap_parts[i_end]
                pkt, n_p = wg["cut"]["board"]
                for q in parts[a_:b_]:
                    q["worktop_cut"] = q.get("worktop_cut", []) + [{"point": list(pkt), "normal": list(n_p)}]
                parts[n_start]["note"] = _tr("Mitre 45° top")
                parts[a_]["note"] = ", ".join(x for x in (parts[a_].get("note"), worktop.end_panel_text(kind, side)) if x)


    # ── Back panel: L=height, B=width, D=back panel thickness ─────────
    rw_constr  = str(obj.BackPanelConstruction)
    rw_ob_rebate = bool(obj.BackPanelRebateTop)
    rw_ub_rebate = bool(obj.BackPanelRebateBottom)
    rw_l_rebate  = bool(obj.BackPanelRebateLeft)
    rw_r_rebate  = bool(obj.BackPanelRebateRight)
    rw_indent    = float(obj.BackPanelInset)
    rw_rebate_d   = float(obj.BackPanelRebateDepth)
    rw_rear   = float(obj.BackPanelCutBack)

    if rw_constr != "none":
        # Bottom/top or a covering back rail limits the back panel;
        # without both it runs to the outer edge, never beyond
        ub_covers = ub_typ == "board" or (
            ub_has_th and _th_covers(ub_th, ub_th_o, ub_rh))
        ob_covers = ob_typ == "board" or (
            ob_has_th and _th_covers(ob_th, ob_th_o, ob_rh))
        ub_d_cur = _ub_d if ub_covers else 0
        ob_d_cur = _ob_d if ob_covers else 0

        rw_y = cabinet_t - rw_indent

        # Unchecked → back panel to the outer edge (panel was shortened)
        # Checked   → type-specific
        if rw_l_rebate:
            if rw_constr == "applied":              x0_rw = 0
            elif rw_constr in ("rebated", "grooved"):  x0_rw = sl_s_cur - rw_rebate_d
            else:                                       x0_rw = sl_s_cur
        else:
            x0_rw = 0

        if rw_r_rebate:
            if rw_constr == "applied":              x1_rw = b
            elif rw_constr in ("rebated", "grooved"):  x1_rw = b - sr_s_cur + rw_rebate_d
            else:                                       x1_rw = b - sr_s_cur
        else:
            x1_rw = b

        if rw_ub_rebate and ub_covers:
            if rw_constr == "applied":              z0_rw = bottom_z
            elif rw_constr in ("rebated", "grooved"):  z0_rw = bottom_z + ub_d_cur - rw_rebate_d
            else:                                       z0_rw = bottom_z + ub_d_cur
        else:
            z0_rw = bottom_z

        if rw_ob_rebate and ob_covers:
            if rw_constr == "applied":              z1_rw = bottom_z + h
            elif rw_constr in ("rebated", "grooved"):  z1_rw = bottom_z + h - ob_d_cur + rw_rebate_d
            else:                                       z1_rw = bottom_z + h - ob_d_cur
        else:
            z1_rw = bottom_z + h

        x0_rw += rw_rear;  x1_rw -= rw_rear
        z0_rw += rw_rear;  z1_rw -= rw_rear
        rw_w = x1_rw - x0_rw
        rw_h = z1_rw - z0_rw
        if rw_w > 0 and rw_h > 0:
            add(x0_rw, rw_y, z0_rw, rw_w, rw, rw_h, _tr("Back panel"),
                sl=rw_h, sb=rw_w, sd=rw, typ="back_panel", part_id="back_panel",
                edges=edge_band.empty(_CABINET_GEOM_MAP))
            # ONLY check with BackPanelConstruction=="applied" and a negative back
            # setback (2026-08-22, refined three times after user feedback).
            # sl_rv does not affect the BACK edge of the side (it only
            # shortens/lengthens at the front, sl_d_act compensates exactly),
            # only sl_rh pushes it beyond its normal construction value.
            # With rebated/grooved, _cut_groove_rebate cuts a (possibly deeper)
            # groove there anyway: technically clean geometry. Inset was first
            # classed (by code analysis) as "no groove/rebate mechanism, so
            # potentially problematic like applied"; after a real test the user
            # explicitly confirmed it as unproblematic too, so it is silenced just
            # like rebated/grooved. The warning stays active only for applied.
            if sl_y is not None and sl_rh < 0 and _rw_constr == "applied":
                _warning_intersection("side_left", sl_rv, sl_y + sl_d_act,
                                          rw_y, rw_y + rw, _tr("the back panel"))
            if sr_y is not None and sr_rh < 0 and _rw_constr == "applied":
                _warning_intersection("side_right", sr_rv, sr_y + sr_d_act,
                                          rw_y, rw_y + rw, _tr("the back panel"))

    # ── Fachbreiten berechnen ──────────────────────────────────────────
    inner_b   = b - sl_s_cur - sr_s_cur
    n_compartments = 1
    middle_h   = h - 2 * s

    compartment_widths = _parse_compartment_widths(
        str(obj.CompartmentWidths), n_compartments, inner_b
    )

    # ── Stop panel for push-to-open compartments ──────────────────────
    compartment_stop_str = str(obj.CompartmentStops).strip()
    compartment_stop_raw = [p.strip().upper() for p in compartment_stop_str.split(",")] \
                        if compartment_stop_str else []
    door_location   = str(obj.DoorPosition)
    door_thickness  = float(obj.DoorThickness)
    door_gap  = float(obj.DoorGap)

    x = s
    for fi, fb in enumerate(compartment_widths):
        has_stop = (compartment_stop_raw[fi].strip() == "J") \
                       if fi < len(compartment_stop_raw) else False
        if has_stop and fb > s:
            mx = x + (fb - s) / 2          # MS-Linksfl. = Fachmitte − s/2
            if door_location == "inset":
                ms_y = panel_y + door_thickness + door_gap
                ms_d = panel_d - door_thickness - door_gap
            else:
                ms_y = panel_y
                ms_d = panel_d
            if ms_d > 0:
                # own part_id (not the BOM label "Anschlag-MS"): the label is
                # deliberately identical per compartment (build list), but as an
                # object id every compartment needs its own, otherwise several stop
                # panels in the same cabinet collide.
                ms_id = f"door_stop_{fi + 1}"
                as_edges = _panel_edges(lip, part_id=ms_id,
                                          exp_back=(_rw_constr != "applied"))
                core_box, strip = _split_panel(
                    (mx, ms_y - lip, bottom_z + s, s, ms_d + lip, middle_h),
                    _SIDE_AXES, _SIDE_EDGES_LOCATION, as_edges, ms_id)
                kx, ky, kz, kwx, kwy, kwz = core_box
                add(kx, ky, kz, kwx, kwy, kwz, _tr("Door stop centre side"),
                    sl=middle_h, sb=kwy, sd=s, part_id=ms_id, edges=as_edges)
                _emit_strip(strip, s, _tr("Lipping door stop centre side"), ms_id)
        x += fb + s

    # ── Interior ──────────────────────────────────────────────────────
    ia_bounds = compute_ia_bounds(obj)
    build_interior(obj, ia_bounds, shapes, parts)

    return shapes, parts
