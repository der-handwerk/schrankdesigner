"""
row_edges.py - edge band of the parts that have their own row on the
Material page (user 2026-12-22, plan zuschnitt-r3.md M7/M9): outer sides,
plinth panel, fillers and front fillers.

Which edges are banded, the edge kind and its thickness come in layers:

  part (CabinetEdgeBands[part_id][edge], like the cabinet's own parts)
  -> cabinet (CabinetMaterials[row]["edges"][side], per value)
  -> settings materials.<row>.edges.<side> {active, thickness, kind, decor}

The row names its edges as you see the part installed (material_page.SIDES:
outer / next to the cabinet / top ...); every part stores them on the four
usual slots front/back/top/bottom (front/back along its length l, top/bottom
along its width b), so the cut list, the editor and edge_band.split_cuboid
work as for the cabinet parts. The edge decor is the board's
(part_material.edges_like_board).

Subtractive like every edge band: core + band = the part's size.

Pure: no FreeCAD/Qt imports.
"""

import edge_band

GEOM = {"front": "l", "back": "l", "top": "b", "bottom": "b"}

# row side -> slot on the part
SLOTS = {
    "cover_panels": {"front": "front", "back": "back", "top": "top", "bottom": "bottom"},
    "plinth": {"bottom": "front", "top": "back", "left": "bottom", "right": "top"},
    "fillers": {"outer": "front", "inner": "back", "top": "top", "bottom": "bottom"},
    "front_fillers": {"outer": "front", "inner": "back", "top": "top", "bottom": "bottom"},
}

# world layout per part: axes (l, b -> world axis) and where each slot sits
# (world axis, at the small end); see edge_band.split_cuboid
_STANDING_X_MIN_OUT = ({"l": "z", "b": "x"}, {"front": ("x", True), "back": ("x", False),
                                              "bottom": ("z", True), "top": ("z", False)})
_STANDING_X_MAX_OUT = ({"l": "z", "b": "x"}, {"front": ("x", False), "back": ("x", True),
                                              "bottom": ("z", True), "top": ("z", False)})
_LYING_TOP = ({"l": "x", "b": "z"}, {"front": ("z", False), "back": ("z", True),
                                     "bottom": ("x", True), "top": ("x", False)})
_COVER = ({"l": "z", "b": "y"}, {"front": ("y", True), "back": ("y", False),
                                 "bottom": ("z", True), "top": ("z", False)})
_PLINTH = ({"l": "x", "b": "z"}, {"front": ("z", True), "back": ("z", False),
                                  "bottom": ("x", True), "top": ("x", False)})

# part_id -> (row, layout)
PARTS = {
    "cover_panel_left": ("cover_panels", _COVER),
    "cover_panel_right": ("cover_panels", _COVER),
    "plinth_front": ("plinth", _PLINTH),
    "filler_left": ("fillers", _STANDING_X_MIN_OUT),
    "filler_right": ("fillers", _STANDING_X_MAX_OUT),
    "filler_top": ("fillers", _LYING_TOP),
    # a front filler: inner = next to the door, the side towards the cabinet
    "front_filler_left": ("front_fillers", _STANDING_X_MIN_OUT),
    "front_filler_right": ("front_fillers", _STANDING_X_MAX_OUT),
    "front_filler_top": ("front_fillers", _LYING_TOP),
}


def row_of(part_id):
    p = PARTS.get(part_id)
    return p[0] if p else None


def slot_names(row):
    """{slot: row side name} for the editor's labels."""
    return {slot: side for side, slot in SLOTS.get(row, {}).items()}


def setting(row, get, cabinet_rows=None):
    """{side: {active, thickness, kind, decor}} of a row (user 2026-12-24:
    each edge its own values): per value the cabinet's own
    (CabinetMaterials[row]["edges"][side]), else the settings
    (materials.<row>.edges.<side>)."""
    own = (cabinet_rows or {}).get(row) if isinstance(cabinet_rows, dict) else None
    own = own.get("edges") if isinstance(own, dict) and isinstance(own.get("edges"), dict) else {}
    out = {}
    for side in SLOTS.get(row, {}):
        o = own.get(side) if isinstance(own.get(side), dict) else {}
        e = {}
        for key in ("active", "thickness", "kind", "decor"):
            v = o[key] if key in o else None
            if v is None:
                try:
                    v = get(f"materials.{row}.edges.{side}.{key}")
                except Exception:
                    v = None
            e[key] = v
        try:
            th = float(e["thickness"] or 0.0)
        except (TypeError, ValueError):
            th = 0.0
        out[side] = {"active": bool(e["active"]) and th > 0, "thickness": th,
                     "kind": str(e["kind"] or ""), "decor": str(e["decor"] or "")}
    return out


def solid(row, get, cabinet_rows=None):
    """Is the row's board solid wood (E1: then no edges)?"""
    import part_material
    key = {"cover_panels": "cover_panel", "plinth": "plinth_panel", "fillers": "filler",
           "front_fillers": "front_filler"}.get(row)
    if key is None:
        return False
    cab = part_material.cabinet_as_text(cabinet_rows) if isinstance(cabinet_rows, dict) else ""
    return part_material.resolve(key, None, get, cab).get("board") == "solid"


def edges(part_id, get, override=None, cabinet_rows=None):
    """Normalised edge dict of a part (edge_band.from_dict): each side of
    its row with that side's values; a part's own edge (mode own in the
    editor, {"active", "thickness", "kind", "decor"}) wins per slot. A solid
    wood board has none (E1) unless the part sets one."""
    row = row_of(part_id)
    if row is None:
        return edge_band.empty(GEOM)
    cfg = setting(row, get, cabinet_rows)
    none = solid(row, get, cabinet_rows)
    by_slot = {SLOTS[row][side]: v for side, v in cfg.items()}
    own = (override or {}).get(part_id) if isinstance(override, dict) else None
    raw = {}
    for slot in edge_band.EDGES_NAMES:
        c = by_slot.get(slot) or {}
        on = c.get("active") and not none
        e = {"thickness": c.get("thickness", 0.0) if on else 0.0, "kind": c.get("kind", ""),
             "decor": c.get("decor", "")}
        o = own.get(slot) if isinstance(own, dict) else None
        if isinstance(o, dict) and not edge_band.is_default(o):
            if "active" in o:
                e["thickness"] = float(o.get("thickness") or 0.0) if o.get("active") else 0.0
            if o.get("kind") or o.get("decor"):
                e["kind"], e["decor"] = str(o.get("kind") or ""), str(o.get("decor") or "")
        e["material"] = edge_band.material_text(e["kind"], e["decor"])
        raw[slot] = e
    return edge_band.from_dict(raw, GEOM)


def split(part_id, nominal_box, edges_):
    """(core_box, strips) of a part's box (x, y, z, wx, wy, wz): the core
    without the bands, the strips as split_cuboid gives them. A band as big
    as the part: no band (core = box)."""
    _row, (axes, location) = PARTS[part_id]
    try:
        return edge_band.split_cuboid(tuple(nominal_box), axes, location, edges_)
    except ValueError:
        return tuple(nominal_box), []


def strip_parts(strips, panel_thickness, label, part_id):
    """Build list entries of the strips (type lipping, like the cabinet's,
    geometry_builder._emit_strip): [(box, part dict)]."""
    out = []
    for s_box, info in strips:
        sx, sy, sz, swx, swy, swz = s_box
        long_ = info["length"]
        p = {"label": label, "type": "lipping", "part_id": part_id,
             "l": round(max(long_, panel_thickness), 1), "b": round(min(long_, panel_thickness), 1),
             "d": round(info["thickness"], 1),
             "bounds": edge_band.axis_parallel_frame(sx, sy, sz, swx, swy, swz),
             "shape": "board", "edge": info["edge"]}
        p.update(edge_band.stamp(info))
        out.append((s_box, p))
    return out


def sizes(part_id, box):
    """(l, b, d) of a box (x, y, z, wx, wy, wz) by the part's layout."""
    _row, (axes, _loc) = PARTS[part_id]
    w = {"x": box[3], "y": box[4], "z": box[5]}
    d_axis = ({"x", "y", "z"} - {axes["l"], axes["b"]}).pop()
    return w[axes["l"]], w[axes["b"]], w[d_axis]


def context(obj):
    """(get, override, cabinet_rows) of a cabinet for edges(): settings of
    its file, CabinetEdgeBands, CabinetMaterials."""
    import project
    import part_material
    doc = getattr(obj, "Document", None)
    return ((lambda p: project.get(doc, p)),
            edge_band.cabinet_from_text(getattr(obj, "CabinetEdgeBands", "") or ""),
            part_material.from_text(getattr(obj, "CabinetMaterials", "") or ""))


def build(part_id, box, label, typ, ctx, extra=None, bare=()):
    """[(box, part dict)] of a part with its row's edge band: the core first
    (l/b/d of the core, "edges"), then the strips. extra: more keys for the
    core's dict. bare: ends without band, "x_min" / "x_max" (a seam of a
    piece over a row, user 2026-12-29: no band at the cut)."""
    ed = edges(part_id, *ctx)
    if bare:
        _row, (_axes, location) = PARTS[part_id]
        for slot, (axis, at_min) in location.items():
            if axis == "x" and ("x_min" if at_min else "x_max") in bare and slot in ed:
                ed[slot] = dict(ed[slot], active=False, thickness=0.0)
    core, strips = split(part_id, box, ed)
    l, b, d = sizes(part_id, core)
    p = {"label": label, "type": typ, "part_id": part_id,
         "l": round(l, 1), "b": round(b, 1), "d": round(d, 1),
         "bounds": edge_band.axis_parallel_frame(*core), "shape": "board", "edges": ed}
    p.update(extra or {})
    return [(core, p)] + strip_parts(strips, d, label, part_id)
