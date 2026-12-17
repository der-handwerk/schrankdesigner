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
  grain       "along" (along l), "across" (along b) or "" (any)

The edge band strips (type lipping / door_lipping) are no parts of their
own, they are edges of their board. Hardware and connectors (without
board size) go into hardware().

Grain per part (rules like the old cutting dialog's automatic defaults,
user 2026-08-27, explained in detail there):
  fronts               setting fronts: vertical -> along, else across
  filler (+ top)       always along
  front filler         like fronts; top the other way (other l/b)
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


def grain_settings(obj):
    """The three grain settings of a cabinet (FreeCAD properties, only read
    here)."""
    return {"cabinet": str(getattr(obj, "CabinetGrain", "none") or "none"),
            "back_panel": str(getattr(obj, "BackPanelGrain", "vertical") or "vertical"),
            "fronts": str(getattr(obj, "FrontGrain", "vertical") or "vertical")}


def grain(normalized, category, settings):
    """"along" / "across" / "" for a part (see the head); normiert =
    group key, kategorie = category id (part_groups)."""
    settings = settings or {}
    front = "along" if settings.get("fronts", "vertical") == "vertical" else "across"
    if category == "fronts":
        return front
    if normalized in ("filler", "filler_top"):
        return "along"
    if normalized == "front_filler":
        return front
    if normalized == "front_filler_top":
        return "across" if front == "along" else "along"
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
        out[name] = {"thickness": _number(e.get("thickness")),
                     "kind": str(e.get("kind") or ""), "decor": str(e.get("decor") or ""),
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
    mas = grain(normalized, category, settings)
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
        "l": fl, "b": fb, "d": round(d, 1),
        "cut_l": round(l, 1), "cut_w": round(b, 1),
        "edges": edges,
        "material_kind": str(p.get("material_kind") or ""),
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
    }


def parts(build_list, cabinet_label="", settings=None):
    """All board parts of a build list (list or JSON text)."""
    if isinstance(build_list, str):
        try:
            build_list = json.loads(build_list or "[]")
        except ValueError:
            build_list = []
    return [part(p, cabinet_label, settings) for p in (build_list or []) if is_board(p)]


def from_cabinet(obj):
    """Parts list of a cabinet object (needs only build list, label and the
    grain properties)."""
    settings = grain_settings(obj)
    return parts(getattr(obj, "BuildList", "") or "[]", str(getattr(obj, "Label", "")), settings)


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
            tuple(sorted((t.get("scribe_edges") or {}).items())),
            bool(t["grain"]), tuple(lb["L"]), tuple(lb["B"]),
            # not rectangular: only equal with the same outline (D247)
            _contour.key(t.get("contour"), t.get("slopes")),
            tuple(sorted((tuple(k["from"]), tuple(k["to"]), tuple(k["band"]))
                         for k in t.get("contour_edges") or [])))


def merge(list_):
    """Equal parts (see _key) into one row with a count; "positions" says where
    they come from ([(cabinet, part_id)]). Order of first appearance."""
    rows, index = [], {}
    for t in list_:
        k = _key(t)
        if k not in index:
            index[k] = len(rows)
            new = dict(t, count=0, positions=[])
            new.pop("part_id", None)
            rows.append(new)
        z = rows[index[k]]
        z["count"] += t["count"]
        z["positions"].append((t["cabinet"], t["part_id"]))
    return rows


def pre_cut(t, allowance):
    """Pre-cut for the panel saw (D217): cut size + allowance on all four edges
    -> (length, width) in the notation of the list."""
    z = 2 * max(0.0, _number(allowance))
    return round(t["cut_length"] + z, 1), round(t["cut_width"] + z, 1)
