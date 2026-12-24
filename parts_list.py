"""
parts_list.py - the one parts list for cut list, optimizer and export
(step 1, user 2026-11-14, D213/D214).

Per board part of a cabinet:
  done        l x b x d incl. edge band (D202: always measured from the
              finished edge)
  cutting     l x b of the core, the band goes on afterwards
  edges       active edges per name (front/back/top/bottom): thickness,
              kind, decor, axis ("l": the edge runs along l, its band makes
              b bigger; "b": along b, makes l bigger)
  material    kind + decor, as the build stamps them (part_material.py)
  grain       "along" (along l), "across" (along b) or "" (any); see
              part_grain() for the order of board, own value and rule

The edge band strips (type lipping / door_lipping) are no parts of their
own, they are edges of their board. Hardware and connectors (without
board size) go into hardware().

Grain per part (rules like the old cutting dialog's automatic defaults,
user 2026-08-27, explained in detail there):
  fronts               setting fronts: vertical -> along, else across
  fillers, front fillers, outer sides, plinth, drawers
                       their row on the Material page (M5): vertical /
                       horizontal on the installed part (drawers along /
                       across), none -> any
  cabinet              along/across relative to its own l axis (the
                       visible edge), none -> any
  back panel           vertical -> along, horizontal -> across, none -> any
  everything else      any

Pure data layer - no FreeCAD/Qt, so `python3 -m unittest` checks it.
"""

import json

import contour as _contour
import part_groups
import connector_catalog
import i18n

_tr = i18n.translator("parts_list")

# strips that are edges of their board
_STRIP = ("lipping", "door_lipping")
# without board size, own list
_HARDWARE = ("hardware_item", "connectors")
EDGES = ("front", "back", "top", "bottom")


def _number(w):
    try:
        return float(w or 0)
    except (TypeError, ValueError):
        return 0.0


# rows of the Material page with their own Maserung (M5): settings
# materials.<row>.grain, a cabinet's own in CabinetMaterials[<row>].grain;
# "vertical"/"horizontal" on the installed part, fillers and drawers
# "along"/"across" their length, "none" = may turn
ROW_GRAINS = ("fillers", "front_fillers", "plinth", "cover_panels", "drawers", "drawer_bottom")
# start values as before the Material page: fillers along the strip, front
# fillers like vertical fronts, plinth horizontal, outer sides vertical
_ROW_DEFAULT = {"fillers": "along", "front_fillers": "along", "plinth": "horizontal",
                "cover_panels": "vertical", "drawers": "along", "drawer_bottom": "none"}
# group key -> (row, the part's l runs vertical when installed)
_ROW_OF = {"filler": ("fillers", True), "filler_top": ("fillers", False),
           "front_filler": ("front_fillers", True), "front_filler_top": ("front_fillers", False),
           "cover_panel": ("cover_panels", True), "plinth_panel": ("plinth", False)}


def grain_settings(obj):
    """The grain settings of a cabinet: the three FreeCAD properties, the
    rows of the Material page (cabinet's own, else the settings) and what
    decides a sheet's Maserung (part_material.sheets)."""
    out = {"cabinet": str(getattr(obj, "CabinetGrain", "none") or "none"),
           "back_panel": str(getattr(obj, "BackPanelGrain", "vertical") or "vertical"),
           "fronts": str(getattr(obj, "FrontGrain", "vertical") or "vertical")}
    try:
        import settings as ES
        import project
        import part_material
        doc = getattr(obj, "Document", None)
        get = lambda p: project.get(doc, p, "")
        own = part_material.from_text(getattr(obj, "CabinetMaterials", "") or "")
        for row in ROW_GRAINS:
            g = (own.get(row) or {}).get("grain") if isinstance(own.get(row), dict) else None
            out[row] = g or str(get(f"materials.{row}.grain") or "")
        out["sheets"] = part_material.sheets(get)
        # a part without its own kind is the carrier (materials.carrier), as
        # the Material page shows it (user 2026-12-25: a raw back panel had
        # grain in the cut list)
        out["carrier"] = str(get("materials.carrier") or "")
        out["layers"] = {"oversize": get("layers.oversize"), "thicknesses": get("layers.board_thicknesses")}
    except Exception:
        out["sheets"] = {}
    return out


def part_grain(p, normalized, category, settings):
    """"along" / "across" / "" (may turn) for a raw build list part, in this
    order (user 2026-12-21/22, G1-G5, M4-M6):
      1. a sheet without Maserung (part_material.sheet_grain): every part
         may turn
      2. a fixed grain from the build (grip insert follows its front)
      3. the part's own choice (grain_own: along / across / any)
      4. the cabinet's rule (grain())"""
    import part_material
    if not part_material.board_has_grain(p.get("board"), p.get("material_kind"), p.get("decor"),
                                         (settings or {}).get("sheets")):
        return ""
    if p.get("grain") in ("along", "across"):
        return p["grain"]
    own = p.get("grain_own")
    if own in ("along", "across"):
        return own
    if own == "any":
        return ""
    return grain(normalized, category, settings)


def _row_grain(value, l_vertical):
    """A row's vertical/horizontal (along/across for lying parts) -> along
    or across the part's l."""
    if value in ("along", "across"):
        return value
    if value not in ("vertical", "horizontal"):
        return ""
    return "along" if (value == "vertical") == l_vertical else "across"


def grain(normalized, category, settings):
    """"along" / "across" / "" for a part (see the head); normalized =
    group key, category = category id (part_groups)."""
    settings = settings or {}
    front = "along" if settings.get("fronts", "vertical") == "vertical" else "across"
    if category == "fronts":
        return front
    if normalized in _ROW_OF:
        row, l_vertical = _ROW_OF[normalized]
        return _row_grain(settings.get(row) or _ROW_DEFAULT[row], l_vertical)
    if category == "drawers":
        return _row_grain(settings.get("drawer_bottom" if normalized == "drawer_bottom" else "drawers"), False)
    if category == "cabinet":
        k = settings.get("cabinet", "none")
        return "" if k == "none" else ("along" if k == "along" else "across")
    if category == "back_panels":
        r = settings.get("back_panel", "vertical")
        return "" if r == "none" else ("along" if r == "vertical" else "across")
    return ""


def _edges(raw):
    """Active edges {name: {thickness, kind, decor, axis}}."""
    out = {}
    for name in EDGES:
        e = (raw or {}).get(name) if isinstance(raw, dict) else None
        if not isinstance(e, dict) or not e.get("active") or _number(e.get("thickness")) <= 0:
            continue
        # E7 (user 2026-12-24): an edge whose "like the board" does not fit
        # the board says so instead of showing a wrong decor
        decor = _tr("decor missing") if e.get("decor_missing") else str(e.get("decor") or "")
        out[name] = {"thickness": _number(e.get("thickness")),
                     "kind": str(e.get("kind") or ""), "decor": decor,
                     "axis": "b" if e.get("axis") == "b" else "l"}
    return out


def is_board(p):
    """A board part to cut (no strip, no hardware, with all three sizes)."""
    if not isinstance(p, dict) or p.get("type") in _STRIP + _HARDWARE:
        return False
    return min(_number(p.get("l")), _number(p.get("b")), _number(p.get("d"))) > 0


def _edges_lb(edges, l_is_length):
    """Edges along length ("L") and width ("B") as sorted lists
    [(kind, thickness, decor)] - as the cut list shows them (D222 A)."""
    out = {"L": [], "B": []}
    for k in edges.values():
        along_l = k["axis"] == "l"
        out["L" if along_l == l_is_length else "B"].append((k["kind"], k["thickness"], k["decor"]))
    return {s: sorted(v) for s, v in out.items()}


def _done_outline(outline, kk, edges, l, b):
    """Finished size of a non-rectangular part: core outline with the band moved
    outwards, of that the enclosing rectangle (like the part drawing,
    cabinet_svg outline data). User 2026-11-15: for a side under the slope it
    said core + band (1334.8), the band runs higher with the slope (1336).
    -> (l, b) or None."""
    if not outline or len(outline) < 3:
        return None
    equal = lambda k, a, e: {tuple(k["from"]), tuple(k["to"])} == {tuple(a), tuple(e)}
    offset = {}
    for i, (a, e) in enumerate(zip(outline, list(outline[1:]) + list(outline[:1]))):
        name = next((k.get("edge") for k in kk if equal(k, a, e)), None)
        if name is None and not kk:
            name = _contour.side_from(a, e, l, b)
        if name in edges and edges[name]["thickness"]:
            offset[i] = edges[name]["thickness"]
    if not offset:
        return None
    f = _contour.to_outer([tuple(map(float, q)) for q in outline], offset)
    xs, ys = [q[0] for q in f], [q[1] for q in f]
    return max(xs) - min(xs), max(ys) - min(ys)


def part(p, cabinet_label="", settings=None):
    """One entry of the parts list from a raw build list part."""
    carrier = (settings or {}).get("carrier")
    if carrier and not p.get("material_kind") and p.get("board") != "solid":
        p = dict(p, material_kind=carrier)
        if not p.get("material"):
            import part_material
            p["material"] = part_material.text({"kind": carrier, "decor": p.get("decor", "")})
    label = str(p.get("label") or "")
    if p.get("type") == "board" and cabinet_label:
        label = cabinet_label            # the loose board's name as it is now
    normalized = part_groups.normalized(p)
    category = part_groups.category(normalized)
    l, b, d = _number(p.get("l")), _number(p.get("b")), _number(p.get("d"))
    edges = _edges(p.get("edges"))
    # a band along l makes the part wider (b), a band along b longer (l)
    to_l = sum(k["thickness"] for k in edges.values() if k["axis"] == "b")
    to_b = sum(k["thickness"] for k in edges.values() if k["axis"] == "l")
    mas = part_grain(p, normalized, category, settings)
    # workshop notation: length = along the grain, without grain the longer
    # side (l is not always the longer one, e.g. door 321 x 592)
    l_is_length = (mas == "along") if mas else (l + to_l >= b + to_b)
    fl, fb = round(l + to_l, 1), round(b + to_b, 1)
    fu = _done_outline(p.get("contour"), p.get("contour_edges") or [], edges, l, b)
    if fu is not None:
        fl, fb = round(fu[0], 1), round(fu[1], 1)
    zl, zb = round(l, 1), round(b, 1)
    # scribe per part and edge (scribe.py, user 2026-11-26): only the cut size
    # grows; finished size and drawing stay
    at_edges = dict(p.get("scribe_edges") or {})
    zl = round(zl + _number(p.get("scribe_l")), 1)
    zb = round(zb + _number(p.get("scribe_w")), 1)
    # not rectangular (contour.py, D247): outline in cut size, turned like
    # length/width of the list
    outline, sloped = p.get("contour") or None, p.get("slopes") or []
    kk = p.get("contour_edges") or []
    if (outline or sloped) and not l_is_length:
        outline, sloped = _contour.swap(outline, sloped)
        kk = _contour.swap_edges(kk)
    # bands on the outline: which outline edge carries which band
    edges_contour = [{"from": e["from"], "to": e["to"],
                      "band": (edges[e["edge"]]["kind"], edges[e["edge"]]["thickness"],
                               edges[e["edge"]]["decor"])}
                     for e in kk if outline and e.get("edge") in edges]
    return {
        "cabinet": cabinet_label,
        "part_id": p.get("part_id") or p.get("front_id") or "",
        "designation": label,
        "normalized": normalized,
        "category": category,
        "type": p.get("type", ""),
        # worktop and its end panels: how it is made (worktop_make.py)
        "make": "" if p.get("worktop_make") in (None, "", "board") else str(p["worktop_make"]),
        "l": fl, "b": fb, "d": round(d, 1),
        "cut_l": round(l, 1), "cut_w": round(b, 1),
        "edges": edges,
        "material_kind": str(p.get("material_kind") or ""),
        "board": str(p.get("board") or ""),
        "decor": str(p.get("decor") or ""),
        "material": str(p.get("material") or ""),
        "grain": mas,
        # for the cut list: length x width (see above), edges L / B
        "length": fl if l_is_length else fb, "width": fb if l_is_length else fl,
        "cut_length": zl if l_is_length else zb,
        "cut_width": zb if l_is_length else zl,
        "edges_lw": _edges_lb(edges, l_is_length),
        "contour": outline, "slopes": sloped, "contour_edges": edges_contour,
        "count": int(_number(p.get("count")) or 1),
        # visible in the cut list (user: otherwise it's a surprise)
        "scribe_edges": at_edges,
        "round": str(p.get("round") or ""),
        # grip on a front / workshop order of a grip insert (grips.py)
        "note": str(p.get("note") or ""),
        # HPL / veneer on it (layers.py): pressed, cut to format after pressing
        "layer": p.get("layer") or None,
        "pressed": bool(p.get("layer")),
    }


def parts(build_list, cabinet_label="", settings=None):
    """All board parts of a build list (list or JSON text)."""
    if isinstance(build_list, str):
        try:
            build_list = json.loads(build_list or "[]")
        except ValueError:
            build_list = []
    out = [part(p, cabinet_label, settings) for p in (build_list or []) if is_board(p)]
    # a pressed part (layers.py, H4): its carrier and layer sheets as rows too
    lay = (settings or {}).get("layers") or {}
    more = []
    for t in out:
        if t.get("pressed"):
            import layers
            carrier_kind = t["material_kind"]
            t["material"] = layers.pressed_text(t["layer"], t["decor"], carrier_kind)
            more += layers.pieces(t, t["layer"], carrier_kind, lay.get("oversize", 10.0) or 10.0,
                                  lay.get("thicknesses"))
    return out + more


def from_cabinet(obj):
    """Parts list of a cabinet object (needs only build list, label and the
    grain properties)."""
    settings = grain_settings(obj)
    out = parts(getattr(obj, "BuildList", "") or "[]", str(getattr(obj, "Label", "")), settings)
    # which cabinet, for the cut records of the cutting plan: FreeCAD's object
    # ID (a copy gets a new one) + the cabinet's own token (the ID of a
    # deleted cabinet comes back after save and open, file_format.cut_token)
    token = getattr(obj, "CutToken", "")
    cid = f'{getattr(obj, "ID", "")}.{token}' if token else None
    for t in out:
        t["cabinet_id"] = cid
    return out


def hardware(build_list, cabinet_label=""):
    """Hardware and connectors: [{cabinet, designation, unit, count}], equal ones
    counted together (in the order they first appear)."""
    if isinstance(build_list, str):
        try:
            build_list = json.loads(build_list or "[]")
        except ValueError:
            build_list = []
    counter = {}
    for p in build_list or []:
        if not isinstance(p, dict):
            continue
        if p.get("type") == "connectors" and connector_catalog.without(p.get("connector_kind")):
            # without connectors (D432); glued joints as their own row (D435)
            if connector_catalog.glue(p.get("connector_kind")):
                key = (_tr("Glue: glued joints"), _tr("Joints"))
                counter[key] = counter.get(key, 0) + 1
            continue
        label = str(p.get("label") or "")
        if p.get("type") in _HARDWARE or (part_groups.category(
                part_groups.normalized(p)) == "hardware" and not is_board(p)):
            key = (label, str(p.get("unit_name") or _tr("pcs")))
            counter[key] = counter.get(key, 0) + int(_number(p.get("count")) or 1)
    return [{"cabinet": cabinet_label, "designation": l, "unit_name": e, "count": n}
            for (l, e), n in counter.items()]


def _key(t):
    """Parts are equal (D224, user 2026-11-14) with the same name group (side,
    bottom/top, door, ...), the same finished length x width x thickness,
    material, grain and the same edges along length / width, for
    non-rectangular boards also the same outline.
    Don't matter: left/right, holes, cut-outs, which cabinet."""
    lb = t["edges_lw"]
    # loose boards: each name its own row (the name is what the user reads)
    own = t["designation"] if part_groups.is_board(t["normalized"]) else ""
    return (t["category"], t["normalized"], own, t["length"], t["width"], t["d"], t["material"],
            tuple(sorted((t.get("scribe_edges") or {}).items())), t.get("note", ""),
            bool(t["grain"]), tuple(lb["L"]), tuple(lb["B"]),
            # not rectangular: only equal with the same outline (D247)
            _contour.key(t.get("contour"), t.get("slopes")),
            tuple(sorted((tuple(k["from"]), tuple(k["to"]), tuple(k["band"]))
                         for k in t.get("contour_edges") or [])),
            t.get("make", ""), bool(t.get("pressed")), bool(t.get("listed")))


# Rectangular parts this close in length and width are one row (user
# 2026-12-22: 0.1 mm is no difference in the workshop); the row shows the
# larger size
SAME_SIZE = 0.1
_SIZES = ("length", "width", "cut_length", "cut_width", "l", "b", "cut_l", "cut_w")


def _near(z, t):
    if t.get("contour") or t.get("slopes") or z.get("contour") or z.get("slopes"):
        return z["length"] == t["length"] and z["width"] == t["width"]
    return (abs(z["length"] - t["length"]) <= SAME_SIZE + 1e-6
            and abs(z["width"] - t["width"]) <= SAME_SIZE + 1e-6)


def merge(list_):
    """Equal parts (see _key, sizes up to SAME_SIZE apart) into one row with a
    count; "positions" says where they come from ([(cabinet, part_id)]).
    "pieces": one id per piece "<cabinet ID>/<part_id>/<n>" (None without
    cabinet ID or part id), what the cutting plan records as cut. Order of
    first appearance."""
    rows, index = [], {}
    for t in list_:
        k = _key(t)
        rest = k[:3] + k[5:]          # the key without length and width
        z = next((rows[i] for i in index.get(rest, []) if _near(rows[i], t)), None)
        if z is None:
            index.setdefault(rest, []).append(len(rows))
            z = dict(t, count=0, positions=[], pieces=[])
            z.pop("part_id", None)
            rows.append(z)
        else:
            for n in _SIZES:
                if n in t and n in z:
                    z[n] = max(z[n], t[n])
        z["count"] += t["count"]
        z["positions"].append((t["cabinet"], t["part_id"]))
        known = t.get("cabinet_id") is not None and t.get("part_id")
        z["pieces"] += [f'{t["cabinet_id"]}/{t["part_id"]}/{n}' if known else None
                        for n in range(int(t["count"]))]
    return rows


def pre_cut(t, allowance):
    """Pre-cut for the panel saw (D217): cut size + allowance on all four edges
    -> (length, width) in the notation of the list."""
    z = 2 * max(0.0, _number(allowance))
    return round(t["cut_length"] + z, 1), round(t["cut_width"] + z, 1)
