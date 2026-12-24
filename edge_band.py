"""
edge_band.py - the ONE place for edge band arithmetic per named edge. Pure
(no FreeCAD/Qt imports), so geometry_builder, interior_builder,
drawer_builder and `python3 -m unittest` use the same logic - like
cabinet_depth.py.

Model: every panel has FOUR narrow edges (the ones with thickness `d`);
the two big faces are never banded. Edge dict:

    {
      "front":  {"active": bool, "thickness": float, "kind": str, "decor": str,
                 "material": str, "axis": "l"|"b", "exposed": bool},
      "back": {...}, "top": {...}, "bottom": {...},
    }

- `axis` = along which semantic panel dimension this edge runs ("l" =
  length, "b" = width). COMPUTED by the builder (replaces the length
  guessing of the old cutting dialog).
- `exposed` = builder's guess "this edge is normally visible in the
  furniture". ADVISORY ONLY: sets the default ticks in the UI / from the
  settings. No geometry gate - every edge can be banded in every
  construction (paper edge all round, also on a screwed-on back panel edge,
  is a normal case).
- `active` follows `thickness > 0`, independent of `exposed`.
- `kind` (from the list edge_band.kinds, e.g. ABS) + `decor` (free text)
  are the input (round Y step 3, D186-D188); `material` is only the text
  made from them ("ABS U999 ST2") that build list and cut list read. An
  edge without its own decor gets the board's decor when the build stamps
  the materials (part_material.edges_like_board, user 2026-12-22, replaces
  D188 "no inheriting").

Subtractive: panel + band = nominal size on the edge's axis. A band on an
"l" edge shortens `b`, a band on a "b" edge shortens `l`. With bands on
BOTH axes, the bands of the "first" axis (see `edge_first`) run the full
nominal length, those of the other axis are inset by the opposite band
thickness (picture frame corner).

`geometry_map` (from the caller, who knows its own `_box` axis mapping):
    {"front": "l", "back": "l", "top": "b", "bottom": "b"}   # example side
"""
import i18n

_tr = i18n.translator("edge_band")

EDGES_NAMES = ("front", "back", "top", "bottom")

# edges sharing the same axis (opposite on the panel).
# the cabinet's own parts with an edge band per edge (CabinetEdgeBands):
# part -> its edges, in the order the editor writes them
CABINET_PARTS = (
    ("side_left", ("front", "back", "top", "bottom")),
    ("side_right", ("front", "back", "top", "bottom")),
    ("bottom", ("front", "back", "bottom", "top")),
    ("top", ("front", "back", "bottom", "top")),
    ("worktop", ("front", "back", "bottom", "top")),
    ("end_panel_left", ("front", "back", "top")),
    ("end_panel_right", ("front", "back", "top")),
    # parts with their own row on the Material page (row_edges.py, M9):
    # every edge, the editor writes them like the cabinet's
    ("cover_panel_left", ("front", "back", "top", "bottom")),
    ("cover_panel_right", ("front", "back", "top", "bottom")),
    ("plinth_front", ("front", "back", "top", "bottom")),
    ("filler_left", ("front", "back", "top", "bottom")),
    ("filler_right", ("front", "back", "top", "bottom")),
    ("filler_top", ("front", "back", "top", "bottom")),
    ("front_filler_left", ("front", "back", "top", "bottom")),
    ("front_filler_right", ("front", "back", "top", "bottom")),
    ("front_filler_top", ("front", "back", "top", "bottom")),
)


def cabinet_from_text(text):
    """KantenbandKorpus text -> {part: {edge: entry}} (broken text: {})."""
    import json
    try:
        raw = json.loads(text or "{}")
    except (ValueError, TypeError):
        return {}
    return raw if isinstance(raw, dict) else {}


def cabinet_as_text(values):
    """{part: {edge: entry}} -> CabinetEdgeBands text, as the editor always
    wrote it: parts and edges in CABINET_PARTS order; an own band
    {kind, decor, active: true, thickness}, none {active: false}; no entry =
    the default."""
    import json
    out = {}
    for part, edges in CABINET_PARTS:
        for k in edges:
            e = (values.get(part) or {}).get(k)
            if not isinstance(e, dict):
                continue
            if e.get("active"):
                out.setdefault(part, {})[k] = {
                    "kind": str(e.get("kind") or "").strip(), "decor": str(e.get("decor") or "").strip(),
                    "active": True, "thickness": float(e.get("thickness") or 0.0)}
            else:
                out.setdefault(part, {})[k] = {"active": False}
    return json.dumps(out, ensure_ascii=False)


_OPPOSITE = {"front": "back", "back": "front", "top": "bottom", "bottom": "top"}

# default geometry map: front/back run along l, top/bottom along b. Fits
# side/partition; callers with another _box axis mapping (bottom/top, fixed
# shelf) pass their own map.
_STANDARD_GEOMETRY_MAP = {"front": "l", "back": "l", "top": "b", "bottom": "b"}

# start list of edge kinds (D186), kept in the settings with + / -.
# Built-in kinds: id (stored) -> display name (translated); own kinds are
# stored as typed and shown as is (D2 a, user 2026-12-03).
# no Melamin (user 2026-12-25: Papier is that edge)
KIND_NAMES = {"abs": _tr("ABS"), "paper": _tr("Paper"),
              "veneer": _tr("Veneer edge"), "solid_wood": _tr("Solid wood")}
# edge model (user 2026-12-24): material + decor or wood. Wood edges take a
# wood (free text), every other kind (own ones too) a decor from the list
WOOD_KINDS = ("veneer", "solid_wood")


def is_wood(kind):
    """True for a wood edge (Furnier, Massivholz): its third field is "Holz"."""
    return str(kind or "") in WOOD_KINDS


def from_board(board):
    """Start value of an edge without its own material (stored ""), from the
    Plattenart of the board it sits on (part_material.BOARDS, E6): veneer
    -> veneer edge, else ABS. A solid wood board has no edges (E1)."""
    return "veneer" if str(board or "") == "veneer" else "abs"


def kind_of(kind, board):
    """The edge's material: its own, else from the board's Plattenart."""
    return str(kind or "").strip() or from_board(board)


def kind_name(kind):
    """Display name of an edge kind id; an own kind comes back as is."""
    return KIND_NAMES.get(kind, kind or "")


def kinds(resolver):
    """List of edge kinds from edge_band.kinds."""
    try:
        list_ = resolver("edge_band.kinds")
    except Exception:
        list_ = None
    if not isinstance(list_, list):
        return []
    return [str(a).strip() for a in list_ if str(a).strip()]


def material_text(kind, decor):
    """"ABS U999 ST2" - display/export text from kind and decor."""
    return " ".join(x for x in (kind_name(str(kind or "").strip()), str(decor or "").strip()) if x)


def stamp(info):
    """Fields for an edge band strip in the build list: material (text),
    material_kind, decor - like the boards (part_material.stamp)."""
    return {"material": info.get("material", ""),
            "material_kind": info.get("kind", ""),
            "decor": info.get("decor", "")}


def axis_parallel_frame(x, y, z, dx=None, dy=None, dz=None):
    """Local coordinate frame of an axis-parallel cuboid: origin = the _box
    position, axes = world X/Y/Z. As long as every part is an axis-parallel
    cuboid this is trivial - it matters once parts are rotated or not
    rectangular (roof slope, mitre).

    dx/dy/dz (optional): edge lengths of the cuboid along the local x/y/z
    axis. If all three are set, `"dims": [dx, dy, dz]` is stored too - so a
    drawing or export consumer can rebuild the part box (origin + axes +
    dims) without reading obj.Shape.BoundBox (see cabinet_svg.py). Purely
    additive; frames stored without `dims` stay valid."""
    frame = {
        "o": [float(x), float(y), float(z)],
        "x": [1.0, 0.0, 0.0],
        "y": [0.0, 1.0, 0.0],
        "z": [0.0, 0.0, 1.0],
    }
    if dx is not None and dy is not None and dz is not None:
        frame["size"] = [float(dx), float(dy), float(dz)]
    return frame


def _norm_map(geometry_map):
    m = dict(_STANDARD_GEOMETRY_MAP)
    if geometry_map:
        for k, v in geometry_map.items():
            if k in EDGES_NAMES and v in ("l", "b"):
                m[k] = v
    return m


def _edge(thickness, material, axis, exposed, kind="", decor=""):
    d = float(thickness or 0.0)
    kind, decor = str(kind or "").strip(), str(decor or "").strip()
    return {
        "active": d > 0.0,
        "thickness": d,
        "kind": kind,
        "decor": decor,
        "material": material_text(kind, decor) if (kind or decor) else str(material or ""),
        "axis": axis if axis in ("l", "b") else "l",
        "exposed": bool(exposed),
    }


def empty(geometry_map=None):
    """All four edges inactive."""
    m = _norm_map(geometry_map)
    return {name: _edge(0.0, "", m[name], False) for name in EDGES_NAMES}


def build_edges(*, geometry_map=None, front=0.0, back=0.0, top=0.0,
                bottom=0.0, material="", exposed_map=None, kind="", decor=""):
    """Build an edge dict from four thicknesses + one material (kind + decor)."""
    m = _norm_map(geometry_map)
    em = exposed_map or {}
    thicknesses = {"front": front, "back": back, "top": top, "bottom": bottom}
    return {
        name: _edge(thicknesses[name], material, m[name], em.get(name, True), kind, decor)
        for name in EDGES_NAMES
    }


def from_dict(raw, geometry_map=None):
    """Normalise any (stored) dict: fill missing edges/fields, cast types,
    derive `axis` from the map if not set, drop foreign keys. Idempotent."""
    m = _norm_map(geometry_map)
    raw = raw or {}
    out = {}
    for name in EDGES_NAMES:
        e = raw.get(name) or {}
        axis = e.get("axis")
        if axis not in ("l", "b"):
            axis = m[name]
        out[name] = _edge(e.get("thickness", 0.0), e.get("material", ""),
                           axis, e.get("exposed", True),
                           e.get("kind", ""), e.get("decor", ""))
    return out


# edge mode "default" (D12, user 2026-11-08): the edge stores no value of
# its own but follows the default when building - front the cabinet's
# lipping, back/top/bottom the edge band setting. Stored as
# {"mode": "default", ...}; thickness/material beside it are only the value
# shown last and don't count.
DEFAULT = "default"


def is_default(e):
    return isinstance(e, dict) and e.get("mode") == DEFAULT


def default_read(get):
    """Edge band setting per edge: {edge: {active, thickness, kind, decor}}.
    get(path) reads project/global. Front is the lipping: the thickness comes
    from the cabinet (LippingThickness), here only kind + decor (D187)."""
    def s(path):
        v = get(path)
        return v.strip() if isinstance(v, str) else ""
    out = {}
    for k in EDGES_NAMES:
        # "" = like the board (E2/E3); the front edge's decor is
        # materials.cabinet.edge_front (board / fronts / a decor)
        # (part_material.front_edge_decor)
        e = {"kind": s(f"edge_band.{k}.kind"), "decor": "" if k == "front" else s(f"edge_band.{k}.decor")}
        if k != "front":
            e["active"] = bool(get(f"edge_band.{k}.active"))
            e["thickness"] = float(get(f"edge_band.{k}.thickness") or 0.0)
        e["material"] = material_text(e["kind"], e["decor"])
        out[k] = e
    return out


# the cabinet's own edges (user 2026-12-23): Vorne is the lipping, the
# picture switches Hinten / Oben / Unten; Oben / Unten band the edges on the
# outside of the cabinet's top / bottom corners (cabinet_kinds.outer_bands)
CABINET_SIDES = ("back", "top", "bottom")


def cabinet_setting(get, cabinet_rows=None, kind_visible=None):
    """{back|top|bottom: {active, thickness, kind, decor}} of a cabinet: per
    edge its own values (CabinetMaterials.cabinet.edges.<edge>, each value
    only when set), else the settings (edge_band.<edge>.*); Oben / Unten are
    also on when the cabinet kind shows them (cabinet_kinds.visible_edges)
    and the cabinet doesn't say otherwise."""
    base = default_read(get)
    row = (cabinet_rows or {}).get("cabinet") if isinstance(cabinet_rows, dict) else None
    edges = row.get("edges") if isinstance(row, dict) and isinstance(row.get("edges"), dict) else {}
    vis = kind_visible or {}
    out = {}
    for k in CABINET_SIDES:
        b = base.get(k) or {}
        own = edges.get(k) if isinstance(edges.get(k), dict) else {}
        active = bool(own["active"]) if "active" in own else (bool(b.get("active")) or bool(vis.get(k)))
        try:
            th = float(own["thickness"]) if "thickness" in own else float(b.get("thickness") or 0.0)
        except (TypeError, ValueError):
            th = 0.0
        out[k] = {"active": active and th > 0, "thickness": th if active else 0.0,
                  "kind": str(own["kind"]) if "kind" in own else str(b.get("kind") or ""),
                  "decor": str(own["decor"]) if "decor" in own else str(b.get("decor") or "")}
    return out


def default_values(lip, kb_default=None):
    """{edge: {"thickness", "kind", "decor", "material"}} - the current default.
    lip = the cabinet's lipping (thickness of the front edge), kb_default =
    default_read(...) (project/global)."""
    out = {}
    for k in EDGES_NAMES:
        d = (kb_default or {}).get(k) or {}
        if k == "front":
            thickness = float(lip or 0.0)
        elif k in ("top", "bottom"):
            # Oben / Unten band the cabinet's outer corners only
            # (cabinet_setting), never the ends of the parts inside
            thickness = 0.0
        else:
            thickness = float(d.get("thickness") or 0.0) if d.get("active") else 0.0
        kind, decor = str(d.get("kind") or ""), str(d.get("decor") or "")
        out[k] = {"thickness": thickness, "kind": kind, "decor": decor,
                  "material": material_text(kind, decor)}
    return out


def default_global(lip=None, doc=None):
    """default_values from the settings (project level, else global)."""
    import project
    import settings as ES
    if lip is None:
        lip = ES.get("material.lipping_thickness")
    return default_values(lip, default_read(lambda p: project.get(doc, p)))


def resolve_default(raw, default=None):
    """Replace edges in mode default by the default value (exposed stays).
    Unchanged without default edges."""
    raw = raw or {}
    if not any(is_default(e) for e in raw.values()):
        return raw
    if default is None:
        default = default_global()
    out = {}
    for name, e in raw.items():
        if is_default(e):
            v = default.get(name) or {}
            new = {"thickness": v.get("thickness", 0.0), "kind": v.get("kind", ""),
                   "decor": v.get("decor", ""), "material": v.get("material", "")}
            if "exposed" in e:
                new["exposed"] = e["exposed"]
            out[name] = new
        else:
            out[name] = e
    return out


def from_node(entry, *, geometry_map=None, default=None):
    """Read an edge dict from a divider/shelf node. Takes the new
    {"edges": {...}} just like the old field {"lip": N} (-> front active @ N,
    rest inactive, all exposed). Edges in mode default are resolved with
    `default` (default_values), without it from the settings."""
    entry = entry or {}
    if isinstance(entry.get("edges"), dict):
        return from_dict(resolve_default(entry["edges"], default), geometry_map)
    lip = entry.get("lipping")
    if lip:
        return build_edges(geometry_map=geometry_map, front=float(lip))
    return empty(geometry_map)


def _active(edges):
    """The edges that get a strip; a band of thickness 0 is none."""
    return [(name, edges[name]) for name in EDGES_NAMES
            if edges.get(name, {}).get("active") and float(edges[name].get("thickness") or 0) > 0]


def edge_first(edges):
    """"L" if any l axis edge is active, else "K" if a b axis edge is active,
    else "-". The "first" axis runs the full nominal length in the picture
    frame corner."""
    active = _active(edges)
    if any(e["axis"] == "l" for _, e in active):
        return "L"
    if any(e["axis"] == "b" for _, e in active):
        return "K"
    return "-"


def strip_specs(nominal, edges):
    """(core, strips) from nominal size + edge dict.

    nominal: {"l", "b", "d"} - semantic nominal size (finished size).
    core:    {"l", "b", "d"} - after deducting every active band thickness from
             the dimension it shortens (l edge -> b, b edge -> l).
    strips:  list per active edge:
             {"edge", "thickness", "material", "kind", "decor", "axis", "length"}
             length = nominal length of the running axis for the "first" axis,
             else the (inset) core length.
    Invariant: core + the two opposite bands of an axis == nominal on that
    axis.

    ValueError if a band >= its nominal dimension.
    """
    nl = float(nominal["l"])
    nb = float(nominal["b"])
    nd = float(nominal["d"])
    active = _active(edges)

    deduction_l = sum(e["thickness"] for _, e in active if e["axis"] == "b")
    deduction_b = sum(e["thickness"] for _, e in active if e["axis"] == "l")
    if deduction_l >= nl or deduction_b >= nb:
        raise ValueError(
            f"Kantenband >= Panel-Dimension: l {nl}-{deduction_l}, b {nb}-{deduction_b}")

    core = {"l": nl - deduction_l, "b": nb - deduction_b, "d": nd}

    first = edge_first(edges)   # "L" | "K" | "-"
    first_axis = {"L": "l", "K": "b"}.get(first)

    strip = []
    for name, e in active:
        axis = e["axis"]
        if axis == first_axis:
            length = nl if axis == "l" else nb
        else:
            length = core["l"] if axis == "l" else core["b"]
        strip.append({
            "edge": name,
            "thickness": e["thickness"],
            "material": e["material"],
            "kind": e.get("kind", ""),
            "decor": e.get("decor", ""),
            "axis": axis,
            "length": length,
        })
    return core, strip


def split_cuboid(nominal_box, axes, edges_location, edges):
    """Splits a nominal cuboid (world AABB) subtractively into core + edge band
    strips (core + band = nominal size on the edge's axis). Shared by
    geometry_builder (cabinet panels) and interior_builder (divider/shelf) -
    the same arithmetic, one place.

    nominal_box   : (x, y, z, wx, wy, wz) - world AABB of the full panel
                    (including where the bands go).
    axes          : {"l": "x"|"y"|"z", "b": ...} - which world axis is the
                    semantic length / width (the third is the thickness d).
    edges_location: {"front": ("x"|"y"|"z", at_min: bool), ...} - along which
                    world axis the band thickness measures and whether the band
                    sits at the small end of that axis (at_min).
    edges         : normalised edge dict (from_node / from_dict).

    Returns (core_box, strip_list):
      core_box   = (x, y, z, wx, wy, wz) - origin moved past every active min
                   band, world axis shortened by the band thickness per active
                   edge.
      strip_list = list (box_args, info) per active edge, info =
                   {"edge", "thickness", "material", "kind", "decor", "length"}.

    ValueError (from strip_specs) if a band >= its dimension.
    """
    x, y, z, wx, wy, wz = nominal_box
    orig = {"x": float(x), "y": float(y), "z": float(z)}
    wid  = {"x": float(wx), "y": float(wy), "z": float(wz)}
    nominal = {"l": wid[axes["l"]], "b": wid[axes["b"]], "d": 0.0}
    core, strip = strip_specs(nominal, edges)

    core_orig, core_wid = dict(orig), dict(wid)
    for name in EDGES_NAMES:
        e = edges.get(name) or {}
        if not e.get("active"):
            continue
        w_axis, at_min = edges_location[name]
        if at_min:
            core_orig[w_axis] += e["thickness"]
        core_wid[w_axis] -= e["thickness"]
    core_box = (core_orig["x"], core_orig["y"], core_orig["z"],
                core_wid["x"], core_wid["y"], core_wid["z"])

    strip_boxes = []
    for s in strip:
        w_axis, at_min = edges_location[s["edge"]]
        run = axes[s["axis"]]
        s_orig, s_wid = dict(orig), dict(wid)
        s_wid[w_axis] = s["thickness"]
        if not at_min:
            s_orig[w_axis] = orig[w_axis] + wid[w_axis] - s["thickness"]
        if s["length"] >= wid[run] - 1e-9:
            s_orig[run], s_wid[run] = orig[run], wid[run]
        else:
            s_orig[run], s_wid[run] = core_orig[run], s["length"]
        strip_boxes.append((
            (s_orig["x"], s_orig["y"], s_orig["z"],
             s_wid["x"], s_wid["y"], s_wid["z"]),
            {"edge": s["edge"], "thickness": s["thickness"],
             "material": s["material"], "kind": s["kind"], "decor": s["decor"],
             "length": s["length"]},
        ))
    return core_box, strip_boxes


def to_axes_model(edges):
    """Named edges -> the axis model of the cutting optimizer
    (edge_l/edge_k/edge_band_*). k = the b axis."""
    active = _active(edges)
    l_edges = [e for _, e in active if e["axis"] == "l"]
    k_edges = [e for _, e in active if e["axis"] == "b"]

    def _band_width(ks):
        return max((e["thickness"] for e in ks), default=0.0)

    def _band_material(ks):
        for e in ks:
            if e["material"]:
                return e["material"]
        return ""

    return {
        "edge_l": len(l_edges),
        "edge_k": len(k_edges),
        "edge_first": edge_first(edges),
        "edge_band_l": _band_width(l_edges),
        "edge_band_k": _band_width(k_edges),
        "edge_band_l_material": _band_material(l_edges),
        "edge_band_k_material": _band_material(k_edges),
    }


def is_batch_capable(edges):
    """True if the active edges collapse to EXACTLY ONE axis AND share one
    thickness AND one material. (No active band -> False, like the old XOR
    rule.)"""
    active = _active(edges)
    if not active:
        return False
    axes = {e["axis"] for _, e in active}
    if len(axes) != 1:
        return False
    thicknesses = {round(e["thickness"], 4) for _, e in active}
    materials = {e["material"] for _, e in active}
    return len(thicknesses) == 1 and len(materials) == 1


def batch_axis_thickness_material(edges):
    """For batch capable edges: (axis, thickness, material) with axis in the
    optimizer's words ("l" = own length, "k" = own width / the b axis). None
    if not batch capable (then there is no single banded axis). Replaces the
    old edge_l/edge_band_l lookups."""
    if not edges or not is_batch_capable(edges):
        return None
    active = _active(edges)
    _, entry = active[0]
    axis = "l" if entry["axis"] == "l" else "k"
    return axis, float(entry["thickness"]), str(entry["material"])


def signature(edges):
    """Canonical, hashable signature of the ACTIVE edges - for merge keys: two
    otherwise identical parts merge exactly when their banding is the same.
    Sorted, so the plain dict order never blocks a valid merge. () if nothing
    is active (or no edge dict)."""
    if not edges:
        return ()
    entries = []
    for name in EDGES_NAMES:
        e = edges.get(name) or {}
        if e.get("active"):
            entries.append((name, round(float(e.get("thickness", 0.0)), 4),
                              str(e.get("material", ""))))
    return tuple(sorted(entries))


def edges_text(edges, grain="any"):
    """Compact display of the active edges for the cut parts list -
    DELIBERATELY WITHOUT "front/back": a cut list doesn't show the furniture
    front, but long/short or along/across the grain does.
    Words by axis + part grain:
      grain == "any": l axis -> "Long",  b axis -> "Short".
      else (grain runs along the l axis by convention):
                      l axis -> "Along" (parallel to the grain),
                      b axis -> "Quer"  (end grain).
    One thickness per axis group if its edges agree, else both (e.g.
    "Along 2/0.4 · Across 2"). "" if nothing is active."""
    if not edges:
        return ""
    l_label, b_label = ((_tr("Long"), _tr("Short")) if grain == "any" else (_tr("Along"), _tr("Across")))
    groups = []
    for axis, label in (("l", l_label), ("b", b_label)):
        thicknesses = [
            float((edges.get(n) or {}).get("thickness", 0.0))
            for n in EDGES_NAMES
            if (edges.get(n) or {}).get("active")
            and (edges.get(n) or {}).get("axis") == axis
        ]
        if not thicknesses:
            continue
        if len({round(d, 4) for d in thicknesses}) == 1:
            thick_text = f"{thicknesses[0]:g}"
        else:
            thick_text = "/".join(f"{d:g}" for d in thicknesses)
        groups.append(f"{label} {thick_text}")
    return " · ".join(groups)
