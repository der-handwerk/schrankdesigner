"""
part_features.py - the ONE place that resolves each part's machining
features (groove/rebate, holes for connectors/hinges/shelf supports) in
PART-LOCAL mm. Pure (no FreeCAD/Qt imports), so cabinet_svg (single part
sheet), a later CAM output and `python3 -m unittest` use the same logic:
"compute once, two consumers" (productisation guideline).

Replaces the scattered part calculations:
  - Groove/rebate used to sit only raw in obj.BuildList (part["features"]),
    but were never drawn.
  - Hinge/mounting plate holes: only on the separate hinge sheet.
  - Connector drill axes: only in VerbinderDetailSVG.py (now gone; its
    data logic _panel_joint_daten/_v_position moved here).

── Part-local coordinate system ────────────────────────────────────────────
The way cabinet_svg draws the L×B rectangle of a part:
  u  along `l` (horizontal in the part drawing),  u ∈ [-l/2, +l/2]
  v  along `b` (vertical in the part drawing),    v ∈ [-b/2, +b/2]
  v = -b/2  is the **front** edge (furniture front edge), v = +b/2 = back,
  u = +l/2  is **top**, u = -l/2 = **bottom**  (convention from
  cabinet_svg's edge marking, kept identical here).

── Returns: list of dicts, `kind` one of ───────────────────────────────────
  "groove" / "rebate": {edge, rect:(u0,v0,w,h), depth, width, distance, text}
                   rect = outline of the groove/rebate on the big face
                   (part-local mm); `depth` = milling depth into the board
                   thickness, `width` = milling width on the face,
                   `distance` = distance of the far milling wall from the
                   named edge (0 for a rebate, which runs up to the edge;
                   > 0 for an inset groove).
  "hole":          {u, v, d, role, text}
                   role: "connectors" | "cup" (Ø35, door) | "cup_dowel" (Ø10, door) | "cross_plate" (side)
  "hole_row":      {u_positions:[...], v_values:[vf,vb], d, text}
                   Shelf support 32 grid on a side (heights u, two
                   depth rows v).
  "cut_out":       {shape: rect|round|rect_rounded, rect:(u0,v0,w,h), radius,
                   through, nr}: cut-out (cut_out.py), noted on the part
                   by the build
  "finger_joint":  {end, depth, ranges:[(v0,v1),...]}
                   Drawer: cut-outs through the whole thickness at the end
                   u = end*l/2, `depth` far into the part, each from v0 to v1;
                   top_free = the topmost range is cut out.

All positions are schematic for the workshop sheet (drill axes), NOT
machine-ready CAM coordinates. The real type-specific drill geometry
(blind/through hole, groove width per tool) comes with the CAM output.
"""

import json
import choices

import hinge_calc
import shelf_supports
import connectors
import connector_catalog
import i18n

_tr = i18n.translator("part_features")

# Panels with resolvable connector geometry (front view rectangle from
# connectors.panel_geometry + depth = obj.Depth). Bottom/top/inner parts
# follow the same pattern once their depth extent is available there;
# until then the resolver gives no connector holes for them (like the
# old VerbinderDetailSVG, PANELS = sides only).
_CONNECTOR_PANELS = ("side_left", "side_right")

# Shelf support holes: the one truth lives in shelf_supports.py (P1)


# ─────────────────────────────────────────────────────────────────────────────

def _build_list(obj):
    try:
        raw = json.loads(obj.BuildList or "[]")
        return raw if isinstance(raw, list) else []
    except (ValueError, TypeError):
        return []


def _parts_with_id(build_list, part_id):
    """All build list entries whose part_id / front_id / label == part_id."""
    return [p for p in build_list
            if part_id in (p.get("part_id"), p.get("front_id"), p.get("label"))]


# ── Groove / rebate ─────────────────────────────────────────────────────────

# Edge -> rectangle outline (u0,v0,w,h) of the groove/rebate on the face.
# `width` runs across the edge, `distance` moves the rectangle inwards
# from the edge (0 = flush, rebate).
def _edges_rect(edge, l, b, distance, width):
    hw, hh = l / 2.0, b / 2.0
    if edge == "front":
        return (-hw, -hh + distance, l, width)
    if edge == "back":
        return (-hw, hh - distance - width, l, width)
    if edge == "top":
        return (hw - distance - width, -hh, width, b)
    if edge == "bottom":
        return (-hw + distance, -hh, width, b)
    return None


def _groove_rebate_features(parts, l, b):
    out = []
    for p in parts:
        for f in (p.get("features") or []):
            kind = f.get("kind")
            if kind not in ("groove", "rebate"):
                continue
            edge = f.get("edge", "back")
            try:
                depth = float(f.get("depth", 0) or 0)
                width = float(f.get("width", 0) or 0)
                distance = float(f.get("distance", 0) or 0)
            except (ValueError, TypeError):
                depth = width = distance = 0.0
            # `width` = milling width on the face (geometry_builder stamp =
            # back panel stop width). If it is missing (old data), use a visible
            # substitute value so the rectangle does not degenerate.
            if width <= 0:
                width = max(depth, 6.0)
            rect = _edges_rect(edge, l, b, max(0.0, distance), width)
            if rect is None:
                continue
            # Stopped groove (drawer front piece): ends `margin` before
            # both ends
            try:
                margin = max(0.0, float(f.get("margin", 0) or 0))
            except (ValueError, TypeError):
                margin = 0.0
            if margin > 0 and edge in ("front", "back"):
                rect = (rect[0] + margin, rect[1], rect[2] - 2 * margin, rect[3])
            txt = (_tr("Groove {0}") if kind == "groove" else _tr("Rebate {0}")).format(
                choices.SIDE_NAMES.get(edge, edge))
            if depth > 0:
                txt += f" t{depth:g}"
            txt += " " + _tr("×{0:g} wide").format(width)
            if distance > 0.5:
                txt += _tr(", {0:g} from the edge").format(distance)
            out.append({"kind": kind, "edge": edge, "rect": rect,
                        "depth": depth, "width": width,
                        "distance": max(0.0, distance), "margin": margin, "text": txt})
    return out


def _finger_joints_features(parts, l, b):
    """Drawer finger joints (stamp from drawer_builder, v from the part bottom)
    in part-local mm with the origin at the middle of the face."""
    hh = b / 2.0
    out = []
    for p in parts:
        for f in (p.get("features") or []):
            if f.get("kind") != "finger_joint":
                continue
            ranges = []
            for v0, v1 in f.get("ranges") or []:
                v0, v1 = max(0.0, float(v0)), min(b, float(v1))
                if v1 > v0 + 1e-6:
                    ranges.append((round(v0 - hh, 2), round(v1 - hh, 2)))
            if ranges:
                out.append({"kind": "finger_joint", "end": 1 if f.get("end", 1) > 0 else -1,
                            "depth": float(f.get("depth", 0) or 0),
                            "ranges": sorted(ranges),
                            "top_free": any(v1 >= hh - 1e-6 for _, v1 in ranges)})
    return out


# ── Connector drill axes (ported from VerbinderDetailSVG) ───────────────────

def _v_position(p, z0_panel, W, ob_thickness, ub_thickness):
    """Panel-local height (0 = panel bottom, W = panel top) of a joint.
    Corners sit inset from the panel edge by half the thickness of the
    OPPOSITE panel (bottom/top) (a corner connector really sits centred in
    the cross section of bottom/top). Shelf/loose shelf supports keep their
    real support height (from "pos")."""
    jid = p.get("joint_id", "")
    if jid.startswith("corner_"):
        # Rail: middle of its cross section (standing: of its width)
        across = p.get("across_mm")
        if across:
            return (W - float(across) / 2.0) if jid.startswith("corner_top_") else (float(across) / 2.0)
        return (W - ob_thickness / 2.0) if jid.startswith("corner_top_") else (ub_thickness / 2.0)
    pos = p.get("pos")
    if pos is None:
        return W / 2.0
    return max(0.0, min(W, pos[1] - z0_panel))


def _connector_features(obj, part_id, build_list, l, b):
    """Connector holes, grooves and pockets of this part with real
    Ø, depth and side (round N4a): from connector_section, the same source
    as the editor drawing and 3D. Every board of a joint gets its
    machinings (sides, top, bottom, inner parts).
    ADJUSTABLE shelves (category "shelf") still go through the
    shelf support hole row (_sides_hardware_features)."""
    import connector_section
    try:
        panels = connectors.panel_geometry(obj)
    except Exception:
        return []
    s = float(obj.CabinetThickness or 19)
    h = float(obj.Height or 0)
    depth = float(obj.Depth or 0)
    if depth <= 0:
        return []
    # the sloped piece of the top (corner cut off) carries the
    # joints of the top (D425)
    import roof_slope
    board = "top" if part_id == roof_slope.LID_SLOPED else part_id
    joints = [p for p in build_list
              if p.get("type") == "connectors" and board in (p.get("panels") or ())
              and p.get("category") != "shelf"]
    all_ = [p for p in build_list if p.get("type") == "connectors"]
    two_lid = {p.get("part_id") for p in build_list if p.get("type") == "cabinet"} \
        >= {"top", roof_slope.LID_SLOPED}
    depths = connectors.depths_ranges(obj)
    entries, board_rect = [], None
    for p in joints:
        lg = connector_section.location(p, panels, s, h, all_,
                                   connector_section.corner_joint(obj, p["joint_id"]), depths)
        if lg is None:
            continue
        if board == "top" and lg.get("plane") and two_lid:
            # Top made of a straight and a sloped piece: each carries the
            # joints on its side (D425)
            f0, f1 = lg.get("joint_gap") or (0.0, depth)
            sloped = connector_section.height_offset(lg, (f0 + f1) / 2.0) < -0.05
            if sloped != (part_id == roof_slope.LID_SLOPED):
                continue
        board_rect = board_rect or (lg["butt_joint_rect"] if lg["butt_joint"] == board else lg["through_rect"])
        values = connectors.resolve(obj, {"joint_id": p["joint_id"], "inherits": p.get("inherits"),
                                        "category": p.get("category", "cabinet")})
        text = f"{p.get('joint_label', p['joint_id'])}: {connectors.designation(values)}"
        entries.append((values, lg, text))
    out = []
    # Mitre at the kink (D434 step 3): both top pieces at their edge
    # towards the kink
    if part_id in ("top", roof_slope.LID_SLOPED):
        out += _kink_features(obj, part_id, build_list, b, depth)
    if entries and board_rect is not None:
        out += connector_section.part_machinings(board, board_rect, b, entries, depth)
    if part_id == roof_slope.LID_SLOPED:
        # own joints of the sloped piece to the sides (D436 B)
        own, rect_s = [], None
        for p in build_list:
            if p.get("type") != "connectors" or p.get("kink") \
                    or part_id not in (p.get("panels") or ()):
                continue
            lg = connector_section.location(p, panels, s, h, all_,
                                       connector_section.corner_joint(obj, p["joint_id"]), depths)
            if lg is None:
                continue
            rect_s = rect_s or (lg["butt_joint_rect"] if lg["butt_joint"] == part_id else lg["through_rect"])
            values = connectors.resolve(obj, p)
            own.append((values, lg, f"{p.get('joint_label', p['joint_id'])}: "
                                      f"{connectors.designation(values)}"))
        if own and rect_s is not None:
            out += connector_section.part_machinings(part_id, rect_s, b, own, depth)
    if not out:
        return []
    hw, hh = l / 2.0, b / 2.0
    for f in out:
        # clamp to the drawn outline (l/b and front view can
        # differ by the edge band)
        if "u" in f:
            f["u"] = max(-hw, min(hw, f["u"]))
        if "v" in f:
            f["v"] = max(-hh, min(hh, f["v"]))
        f.setdefault("role", "connectors")
        if f["role"] == "screw":
            f["role"] = "connectors"
            f["screw"] = True
    return out


def _kink_features(obj, part_id, build_list, b, depth):
    """Groove/hole or glue mark of the mitre at the kink on this top
    piece (connector_section.kink_part). The edge towards the kink: the side
    of the piece on which the kink line lies."""
    import connector_section
    kink = next((p for p in build_list if p.get("type") == "connectors"
                  and p.get("joint_id") == connectors.KINK_ID and p.get("kink")), None)
    part = next((p for p in build_list if p.get("type") == "cabinet"
                 and p.get("part_id") == part_id and p.get("corners")), None)
    if kink is None or part is None:
        return []
    ach = 1 if kink["kink"].get("axis") == 1 else 0
    middle = sum(float(e[ach]) for e in part["corners"]) / len(part["corners"])
    middle_x = sum(float(e[0]) for e in part["corners"]) / len(part["corners"])
    # Side towards the kink: end (axis 0) or front/back edge (axis 1, R6)
    end = 1 if float(kink["kink"]["outer"][0]) > middle else -1
    values = connectors.resolve(obj, kink)
    yb = connectors.depths_ranges(obj).get(part_id)
    y0 = (yb[2] if len(yb) > 2 else yb[0]) if yb else 0.0
    thickness = float(obj.TopThickness or 19.0)
    text = f"{kink.get('joint_label', kink['joint_id'])}: {connectors.designation(values)}"
    k = dict(kink["kink"], joint_id=kink["joint_id"])
    return connector_section.kink_part(values, k, end, thickness, y0, b, depth, text, x_middle=middle_x)


def connector_variants(obj):
    """All connector variants of a cabinet as {(type, size, t_location)}
    (t_location as in connector_section.part_machinings), for the letters
    per project (D89). Without geometry: empty set."""
    import connector_section
    try:
        panels = connectors.panel_geometry(obj)
    except Exception:
        return set()
    s = float(obj.CabinetThickness or 19)
    h = float(obj.Height or 0)
    build_list = _build_list(obj)
    all_ = [p for p in build_list if p.get("type") == "connectors"]
    # with depths like part_machinings (standing rail: different thickness)
    depths = connectors.depths_ranges(obj)
    out = set()
    for p in all_:
        if p.get("category") == "shelf":
            continue
        if p.get("kink"):
            # Mitre at the kink (D434): centred in the top
            values = connectors.resolve(obj, p)
            if not connector_catalog.without(values.get("type")):
                d = float(obj.TopThickness or 19.0)
                out.add((values.get("type"), values.get("size", ""), round(d / 2.0, 1)))
            continue
        lg = connector_section.location(p, panels, s, h, all_,
                                   connector_section.corner_joint(obj, p["joint_id"]), depths)
        if lg is None:
            continue
        values = connectors.resolve(obj, {"joint_id": p["joint_id"], "inherits": p.get("inherits"),
                                        "category": p.get("category", "cabinet")})
        bb = connector_section.machinings(values, lg["d_through"], lg["d_butt_joint"])
        if bb["ops"]:
            dowel = values.get("dowel_size", "") if connector_catalog.with_dowel(values) else ""
            out.add((values.get("type"), connector_catalog.variant_size(values.get("size", ""), dowel),
                     round(bb["t"], 1)))
    return out


def groove_hits(feats, l):
    """Connector machinings that cut a groove/rebate of the same board
    (user 2026-11-11: Lamello at the back in the back panel groove,
    "a warning would be good"). The groove lies in the inner face, `depth`
    deep. l = part length (u direction). Returns [(connector, groove)]."""
    hw = l / 2.0
    grooves = [f for f in feats if f.get("kind") in ("groove", "rebate") and f.get("rect")]
    out = []
    for f in feats:
        if f.get("role") != "connectors" or f.get("kind") not in ("hole", "slot", "edge"):
            continue
        if f["kind"] == "edge":
            margin = f["end"] * hw
            u0, u1 = sorted((margin, margin - f["end"] * f["depth"]))
            lv = f["length_v"]
        else:
            ext = f["d"] if f["kind"] == "hole" else f["length_u"]
            u0, u1 = f["u"] - ext / 2, f["u"] + ext / 2
            lv = f["d"] if f["kind"] == "hole" else f["length_v"]
        v0, v1 = f["v"] - lv / 2, f["v"] + lv / 2
        for n in grooves:
            nu0, nv0, nw, nh = n["rect"]
            if not (u0 < nu0 + nw - 0.01 and nu0 < u1 - 0.01
                    and v0 < nv0 + nh - 0.01 and nv0 < v1 - 0.01):
                continue
            # in the thickness: groove from the inner face, `depth` deep
            if f["kind"] == "edge":
                if f["w"] - f["width_w"] / 2 >= n.get("depth", 0.0) - 0.01:
                    continue
            elif f.get("from") == "outer":
                continue
            out.append((f, n))
    return out


# ── Hinge / mounting plate / shelf supports ────────────────────────────────

def _features_part(parts, l, b):
    """Finished features ("marks") of the part with the dimensions l x b."""
    with_ = [p for p in parts if p.get("marks")]
    for p in with_:
        if {round(float(p.get("l") or 0)), round(float(p.get("b") or 0))} == {round(l), round(b)}:
            return p["marks"]
    return with_[0]["marks"] if len(with_) == 1 and len(parts) <= 2 else []


def _main_part(parts):
    """The drawable panel entry (shape board/bounds, l>0) from a
    part_id group. Lipping strips carry the same part_id, but are
    not meant."""
    for p in parts:
        if p.get("shape") in ("board", "bounds") and float(p.get("l", 0) or 0) > 0:
            return p
    return None


def _frame_o(part):
    r = (part or {}).get("bounds") or {}
    o = r.get("o")
    if isinstance(o, (list, tuple)) and len(o) == 3:
        return [float(o[0]), float(o[1]), float(o[2])]
    return None


def _cup_features(obj, part, l, b):
    """Cup Ø35 holes on a door part, from hinge_calc's hinge list
    (one truth, D383). Door part: l=height(z), b=width(x); hinge edge
    = left (DIN L) or right (DIN R) x edge."""
    fid = (part or {}).get("front_id") or (part or {}).get("part_id")
    doors = [t for t in hinge_calc.cup_hinges(obj) if t.get("front_id") == fid]
    if not doors:
        return []
    hw, hh = l / 2.0, b / 2.0
    # The truth measures on the FINISHED door (from the door bottom or from
    # the hinge edge); the drawn rectangle is the CORE after subtracting the
    # edge band. Correct by the active band width per edge, so the hole sits
    # in the core rectangle (otherwise ~2-4 mm off + clamped at the edge).
    edges = (part or {}).get("edges") or {}

    def _band(name):
        e = edges.get(name) or {}
        try:
            return float(e.get("thickness", 0) or 0) if e.get("active") else 0.0
        except (ValueError, TypeError):
            return 0.0

    band_u, band_l, band_r = _band("bottom"), _band("front"), _band("back")
    out = []
    for t in doors:
        din = t["din"]
        for band in t["hinge_list"]:
            cup = band["cup"]
            v_band = ((-hh + cup["edge_distance"] - band_l) if din == "DIN L"
                      else (hh - cup["edge_distance"] + band_r))
            u = max(-hw, min(hw, float(cup["z_door"]) - band_u - hw))
            out.append({"kind": "hole", "u": round(u, 1),
                        "v": round(max(-hh, min(hh, v_band)), 1),
                        "d": cup["d"], "depth": cup["depth"], "role": "cup",
                        "text": _tr("Cup Ø{0:g} ({1})").format(cup['d'], din)})
            # the two dowel holes of the cup (Sensys 8645i, TH 52 x 5,5)
            for dw in cup.get("dowels") or ():
                v_dw = ((-hh + dw["edge_distance"] - band_l) if din == "DIN L"
                        else (hh - dw["edge_distance"] + band_r))
                u_dw = max(-hw, min(hw, float(dw["z_door"]) - band_u - hw))
                out.append({"kind": "hole", "u": round(u_dw, 1),
                            "v": round(max(-hh, min(hh, v_dw)), 1),
                            "d": dw["d"], "depth": dw["depth"], "role": "cup_dowel",
                            "text": _tr("Hinge dowel ({0})").format(din)})
    return out


def _sides_hardware_features(obj, part_id, part, build_list, l, b):
    """Mounting plate holes (hinge counterpart, hinge side only) +
    shelf support system holes (adjustable shelves) on the left/right side.
    Side part: l=height(z), b=depth(y); u = height from the part bottom,
    v = depth from the front edge (-b/2)."""
    between = str(part_id).startswith("partition_")
    if part_id not in _CONNECTOR_PANELS and not between:
        return []
    o = _frame_o(part)
    if o is None:
        return []
    z0, y0 = o[2], o[1]
    hw, hh = l / 2.0, b / 2.0
    out = []

    # Mounting plates: only the doors hinged on this board
    # (side or divider side, W3), from hinge_calc's hinge list (one
    # truth, D383). Divider side: right face (+x) = "inner" as in
    # connector_section.
    for t in hinge_calc.cup_hinges(obj):
        if t["hinge_part"] != part_id:
            continue
        face = {}
        if between:
            face = {"from": "inner" if t["face"] == "+x" else "outer"}
        name = _tr("Linear plate") if t["mounting_plate"] == "linear" else _tr("Cross plate")
        for band in t["hinge_list"]:
            for hole in band["board"]["holes"]:
                u = (float(hole["z"]) - z0) - hw
                if -hw <= u <= hw:
                    out.append(dict({"kind": "hole", "u": round(u, 1),
                                     "v": round(max(-hh, min(hh, (float(hole["y"]) - y0) - hh)), 1),
                                     "d": hole["d"], "depth": hole["depth"],
                                     "role": "cross_plate",
                                     "text": f"{name} ({t['din']})"}, **face))

    # Shelf support holes of the adjustable shelves: from shelf_supports.faces
    # (one truth, P1), only converted to part coordinates here.
    # Divider side: one row per face (D135), right = "inner".
    rows = []
    for fl in shelf_supports.faces(obj, build_list):
        if fl["part_id"] != part_id:
            continue
        us = sorted({round(float(h["z"]) - z0 - hw, 1) for h in fl["heights"]})
        vs = [round(float(y) - y0 - hh, 1) for y in fl["rows_y"]]
        modes = set()
        for bo in fl["shelves"]:
            bb = bo["hole_pattern"]
            modes.add(_tr("full row") if bb == "full" else _tr("1 hole set") if bb == 0 else f"±{bb}×32 mm")
        f = {"kind": "hole_row", "u_positions": us, "v_values": vs, "d": fl["d"],
             "text": _tr("Shelf support Ø{0:g}, {1} pos. ({2})").format(fl["d"], len(us), " / ".join(sorted(modes)))}
        if fl["from"] is not None:
            f["from"] = fl["from"]
        rows.append(f)
    # same heights on both faces: the hidden row without its own
    # dimension chain (the visible one dimensions both)
    inner = [r["u_positions"] for r in rows if r.get("from") == "inner"]
    for r in rows:
        if r.get("from") == "outer" and r["u_positions"] in inner:
            r["without_dims"] = True
    return out + rows + _runners_features(part_id, build_list, z0, y0, hw, hh, between)


def runners_holes_world(build_list):
    """Runner holes in world coordinates for 3D (round Y
    step 4, user 2026-11-13: "lets do 1", holes in 3D):
    [{"x", "y", "z", "direction", "part_id"}], x = face of the board on
    which the runner sits, direction +1/-1 = drilling direction into the
    board in x. The board left of the compartment (runner["left"]) carries
    the runner on its right face (drills towards -x), the right one on its
    left face. Same source as the part sheets: the Actro entry per drawer."""
    boards = {}
    for p in (build_list or []):
        if not isinstance(p, dict) or p.get("shape") not in ("board", "bounds"):
            continue
        tid = p.get("part_id")
        if not tid or tid in boards:
            continue
        r = p.get("bounds") or {}
        o, m = r.get("o"), r.get("size")
        if not (isinstance(o, (list, tuple)) and len(o) == 3):
            continue
        if isinstance(m, (list, tuple)) and len(m) == 3:
            dx = float(m[0])
        elif p.get("type") == "spacer":
            dx = float(p.get("d") or 0)        # bounds without size (overview)
        else:
            continue
        boards[tid] = (float(o[0]), dx)
    out = []
    for p in (build_list or []):
        sch = p.get("runner") if isinstance(p, dict) else None
        if not isinstance(sch, dict):
            continue
        for side, direction in (("left", -1), ("right", 1)):
            tid = sch.get(side)
            if tid not in boards:
                continue
            x0, dx = boards[tid]
            x = x0 + dx if side == "left" else x0
            for y in sch.get("ys") or []:
                out.append({"x": round(x, 2), "y": float(y), "z": float(sch["z"]),
                            "direction": direction, "part_id": tid})
    return out


def _distance_features(part_id, part, build_list, l, b):
    """Runner holes on a spacer (D193): with a door with an inner pull-out
    the runner sits on the spacer, not on the side. Spacer part:
    l = height (u), b = depth (v)."""
    if (part or {}).get("type") != "spacer":
        return []
    o = _frame_o(part)
    if o is None:
        return []
    return _runners_features(part_id, build_list, o[2], o[1], l / 2.0, b / 2.0, False)


def runners_text(p, short=""):
    """Label of the runner holes: Hettich system with its runner
    (ArciTech: "Hettich ArciTech (Actro 5D) NL 450"), otherwise Actro
    with its series."""
    import hettich_systems as HS
    system = p.get("system")
    if HS.is_hettich(system):
        return f"Hettich {choices.DRAWER_SYSTEM[system]} ({HS.SYSTEMS[system]['runner']}) NL {p.get('nl')}"
    return f"Actro {short} NL {p.get('nl')}"


def _runners_features(part_id, build_list, z0, y0, hw, hh, between):
    """Holes of the Actro runners on a side/divider side
    (round Y step 4, D191: Ø5 x 13). Source: the Actro entry per
    drawer in the build list ("runner": z, ys, left, right; world
    height, Y from the cabinet front edge). The board left of the
    compartment carries the runner on its right face ("inner" on a
    divider side), the one to the right on its left face ("outer"). If
    holes of both faces meet in a divider side, the text has a note."""
    import actro_calc
    out = []
    for p in (build_list or []):
        sch = p.get("runner") if isinstance(p, dict) else None
        if not isinstance(sch, dict):
            continue
        for side, face in (("left", "inner"), ("right", "outer")):
            if sch.get(side) != part_id:
                continue
            u = round(float(sch["z"]) - z0 - hw, 1)
            if not -hw <= u <= hw:
                continue
            series = str(p.get("series") or "")
            short = series
            # Hettich systems: their name and their runner, not "Actro" (D392)
            text = runners_text(p, short)
            for y in sch.get("ys") or []:
                v = round(-hh + (float(y) - (y0 or 0.0)), 1)
                if not -hh <= v <= hh:
                    continue
                f = {"kind": "hole", "u": u, "v": v,
                     "d": actro_calc.RUNNER_DRILL_D, "depth": actro_calc.RUNNER_DRILL_DEPTH,
                     "role": "runner", "group": f"runner@{sch['ys'][0]}",
                     "text": text}
                if between:
                    f["from"] = face
                out.append(f)
    if between:
        inner = {(f["u"], f["v"]) for f in out if f.get("from") == "inner"}
        for f in out:
            if f.get("from") == "outer" and any(
                    abs(f["u"] - a) < 5.0 and abs(f["v"] - b) < 5.0 for a, b in inner):
                f["text"] += _tr(", hits a hole of the other side")
    return out


def part_features(obj, part_id, *, l, b, part=None):
    """Machining features for the part `part_id` in part-local mm
    (origin = middle of the face, u along `l`, v along `b`; see module
    docstring). `l`/`b` = the drawn face dimensions (cabinet_svg).
    `part` = the one build list entry, if the part_id is not unique
    (all drawer parts are called "drawer").
    Falls back to [] per source on its own, never raises."""
    build_list = _build_list(obj)
    # Box parts carry the front_id of their front: do not take them
    # without `part`, otherwise the drawer front gets their finger joints
    # (user 2026-11-10)
    parts = [part] if part is not None else [
        p for p in _parts_with_id(build_list, part_id)
        if p.get("type") != "drawer"]
    main = _main_part(parts)

    feats = []
    for source in (
        lambda: _groove_rebate_features(parts, l, b),
        lambda: _finger_joints_features(parts, l, b),
        lambda: _connector_features(obj, part_id, build_list, l, b),
        lambda: _sides_hardware_features(obj, part_id, main, build_list, l, b),
        lambda: _distance_features(part_id, main, build_list, l, b),
        # Cut-outs: the build notes them on the part (cabinet_feature.
        # _cut_outs_apply), shape + rectangle in part coordinates
        lambda: [dict(f) for f in ((main or {}).get("cut_outs") or [])],
        # Worktop across a corner (D452): pockets and Lamello on the piece
        # at the corner (for a split panel the piece with these dimensions)
        lambda: [dict(f) for f in _features_part(parts, l, b)],
        lambda: (_cup_features(obj, main, l, b)
                 if (main or {}).get("type") == "door" else []),
    ):
        try:
            feats += source()
        except Exception:
            pass
    # own dimensions (D428): attached to the features above
    try:
        import custom_sizes
        feats += custom_sizes.features(obj, part_id, feats, l, b)
    except Exception:
        pass
    return feats
