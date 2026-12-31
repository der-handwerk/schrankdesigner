"""
wall_items_cabinet.py - windows, doors, sockets and the cabinets (D472):
warning when a cabinet stands in front of a window or a door, and cut-outs
in the back panel for sockets and water behind it.

The maths is in wall_items.py; here only what needs FreeCAD (position of
the cabinets, back panel, entry in CutOuts).
"""

import json

import room as R
import wall_items as W
import i18n

_tr = i18n.translator("wall_items_cabinet")


def _is_cabinet(o):
    return type(getattr(o, "Proxy", None)).__name__ == "CabinetFeature"


def cabinets(doc):
    """[(name, floor plan, z0, z1, cabinet)] in world mm."""
    import roof_slope
    out = []
    for k in doc.Objects:
        if not _is_cabinet(k):
            continue
        try:
            import worktop
            gr = roof_slope.world_floor_plan(k)
            # the parts are own objects: height from position, plinth, height
            z0 = float(k.Placement.Base.z)
            z1 = worktop.top_edge(k) + worktop.thickness(k)
            out.append((k.Label, [(p[0], p[1]) for p in gr], z0, z1, k))
        except Exception:
            continue
    return out


def warnings(doc, r=None):
    """Texts: a cabinet stands in front of a window or a door."""
    r = r or R.read(doc)
    if not R.present(r):
        return []
    s = cabinets(doc)
    out = []
    for name, wall, t in W.before_openings(r, [x[:4] for x in s]):
        text = (_tr("{0} stands in front of the window on wall {1}.") if t['kind'] == 'window'
                else _tr("{0} stands in front of the door on wall {1}."))
        out.append(text.format(name, R.wall_name(r, wall)))
    # box, radiator, pipe, drain, pillar, beam: report only (D488)
    for name, wall, t in W.in_away(r, [x[:4] for x in s]):
        out.append(_tr("{0} touches: {1} on wall {2}.").format(name, W.text(t), R.wall_name(r, wall)))
    import room_floor
    for name in room_floor.partly(doc, r):
        out.append(_tr("{0} stands only partly on the step.").format(name))
    return out


def notes(doc, r=None):
    """Texts for planning only (no warning): skirting boards behind cabinets
    get a notch (user 2026-12-20, 3 a)."""
    r = r or R.read(doc)
    if not R.present(r):
        return []
    per = {}
    for name, _wall, t in W.skirting_behind(r, [x[:4] for x in cabinets(doc)]):
        size = (int(round(W._f(t, "height"))), int(round(W._f(t, "depth"))))
        if name not in per.setdefault(size, []):
            per[size].append(name)
    return [_tr("Skirting board behind {0}: notch the cabinets ({1} × {2} mm).").format(", ".join(n), h, d)
            for (h, d), n in sorted(per.items())]


def overlap_texts(r):
    """Texts: two things on the same wall overlap (each pair once)."""
    out, seen = [], set()
    for i, t, o in W.overlaps(r):
        pair = frozenset((t.get("id"), o.get("id")))
        if pair in seen:
            continue
        seen.add(pair)
        out.append(_tr("{0} and {1} on wall {2} overlap.").format(W.text(t), W.text(o), R.wall_name(r, i)))
    return out


def _back_panel(k):
    """Frame (o, dims) of the back panel in the cabinet system, or None."""
    try:
        list_ = json.loads(k.BuildList or "[]")
    except (ValueError, TypeError):
        return None
    for p in list_:
        if isinstance(p, dict) and p.get("part_id") == "back_panel" and p.get("type") != "lipping":
            r = p.get("bounds") or {}
            if r.get("o") and r.get("size"):
                return [float(v) for v in r["o"]], [float(v) for v in r["size"]]
    return None


def _cut_outs(k):
    try:
        list_ = json.loads(getattr(k, "CutOuts", "") or "[]")
    except (ValueError, TypeError):
        list_ = []
    return list_ if isinstance(list_, list) else []


def suggestions(doc, r=None):
    """[(cabinet, entry, text)]: new cut-outs in back panels for sockets and
    water behind them (not created yet)."""
    import FreeCAD
    r = r or R.read(doc)
    if not R.present(r):
        return []
    s = cabinets(doc)
    to_name = {x[0]: x[4] for x in s}
    out = []
    for name, wall, t, sm, zm in W.behind_cabinets(r, [x[:4] for x in s]):
        k = to_name.get(name)
        rw = _back_panel(k) if k is not None else None
        if rw is None:
            continue
        if any(isinstance(e, dict) and e.get("wall_item") == t.get("id") for e in _cut_outs(k)):
            continue
        o, m = rw
        p = k.Placement.inverse().multVec(FreeCAD.Vector(*W.world(r, wall, sm, zm, 0.0)))
        form, w, h = W.cut_out_dims(t)
        a = (p.x - o[0]) - w / 2.0
        b = (p.z - o[2]) - h / 2.0
        if a < 0 or b < 0 or a + w > m[0] or b + h > m[2]:
            continue            # not fully inside the back panel
        e = {"part": "back_panel", "shape": form, "a": round(a, 1), "a_ref": "min",
             "b": round(b, 1), "b_ref": "min", "through_parts": [], "wall_item": t.get("id")}
        if form == "round":
            # round counts to the centre (user 2026-12-25)
            e["diameter"] = round(w, 1)
            e["a"], e["b"] = round(a + w / 2.0, 1), round(b + h / 2.0, 1)
        else:
            e["width"], e["height"] = round(w, 1), round(h, 1)
        out.append((k, e, f"{name}: {W.text(t)}"))
    return out


def create(suggestions_):
    """Enter the cut-outs (per cabinet), then rebuild."""
    per = {}
    for k, e, _t in suggestions_:
        per.setdefault(k.Name, (k, []))[1].append(e)
    for _n, (k, new) in per.items():
        k.CutOuts = json.dumps(_cut_outs(k) + new, ensure_ascii=False)
        k.touch()
    return len(suggestions_)
