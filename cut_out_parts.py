"""
cut_out_parts.py - which parts a cut-out can go through (user 2026-12-25).

The prism of a cut-out runs through the whole cabinet along the board
normal. Every part it hits gets its own tick in the editor, in order from
the board inward (cut_out.hits). The cabinet build (cabinet_feature.
_cut_outs_apply) and the editor list use the same parts.

Worktop and end panel are built by the carrier of the worktop group; the
parts of the other cabinets under it count too (token "<name>:<part_id>").
An end panel only lists the cabinet next to it.
"""
import json

import cut_out

# build list entries that are no cabinet boards
_NO_BOARD = ("connector_joint", "connectors", "hardware_item")


def ap_part(tid):
    """Worktop or one of its end panels (built at the carrier of the group)."""
    return str(tid or "").startswith(("worktop", "end_panel_"))


def box_of(p):
    r = (p or {}).get("bounds") or {}
    o, m = r.get("o"), r.get("size")
    if isinstance(o, (list, tuple)) and isinstance(m, (list, tuple)) and len(o) == 3 and len(m) == 3:
        return (o[0], o[0] + m[0], o[1], o[1] + m[1], o[2], o[2] + m[2])
    return None


def _board(p):
    return (isinstance(p, dict) and p.get("part_id") and "front_id" not in p
            and p.get("type") not in _NO_BOARD and box_of(p) is not None)


def build_list(obj):
    try:
        list_ = json.loads(getattr(obj, "BuildList", "") or "[]")
    except (ValueError, TypeError):
        return []
    return list_ if isinstance(list_, list) else []


def host(obj, part):
    """The cabinet that builds the board `part` seen from obj."""
    if ap_part(part):
        import worktop
        return worktop.carrier(obj) or obj
    return obj


def scope(t, part):
    """Cabinets whose parts the cut-out of board `part` of t can hit."""
    if ap_part(part):
        import worktop
        if worktop.active(t):
            return [t] + worktop.members(t)
    return [t]


def offset(view, owner):
    """(dx, dy, dz): a box of owner in the system of view (same rotation in a
    row of cabinets)."""
    if view is owner:
        return (0.0, 0.0, 0.0)
    try:
        rel = view.Placement.inverse().multiply(owner.Placement)
        return (float(rel.Base.x), float(rel.Base.y), float(rel.Base.z))
    except Exception:
        return (0.0, 0.0, 0.0)


def _shift(box, d):
    return (box[0] + d[0], box[1] + d[0], box[2] + d[1], box[3] + d[1], box[4] + d[2], box[5] + d[2])


def token(t, owner, part_id):
    return part_id if owner is t else owner.Name + ":" + part_id


def items(t, part, view, own=None):
    """[(token, box)] of the boards of the scope, boxes in the system of
    view. own: the current build list entries of view (during its build)."""
    cabs = scope(t, part)
    per = []
    for c in cabs:
        parts = own if (c is view and own is not None) else build_list(c)
        d = offset(view, c)
        per.append((c, [(token(t, c, p["part_id"]), _shift(box_of(p), d))
                        for p in parts if _board(p)]))
    if str(part).startswith("end_panel_") and len(per) > 1:
        # only the cabinet next to the end panel (and the end panel itself)
        hb = [b for tk, b in per[0][1] if tk == part]
        if hb:
            x0, x1 = min(b[0] for b in hb), max(b[1] for b in hb)

            def gap(its):
                bs = [b for tk, b in its if not ap_part(cut_out.part_of(tk))]
                if not bs:
                    return 1e9
                return max(0.0, min(b[0] for b in bs) - x1, x0 - max(b[1] for b in bs))
            near = min(per, key=lambda ci: gap(ci[1]))[0]
            per = [(c, [(tk, b) for tk, b in its if c is near or tk == part]) for c, its in per]
    return [x for _c, its in per for x in its]


def ordered(e, part, its, board_box, outer=None, divider=False):
    """(prism through everything, [(token, offset)]) for entry e on board
    `part`; ([], None) if the sizes don't work. divider: only the boards of
    its inner group (D209)."""
    if divider:
        g = cut_out.inner_group(part)
        its = [(tk, b) for tk, b in its if tk == part or (g and cut_out.inner_group(tk) == g)]
    boxes = [b for _tk, b in its] + [board_box]
    span = tuple((min if k % 2 == 0 else max)(b[k] for b in boxes) for k in range(6))
    pr = cut_out.prism(dict(e, through="all"), board_box, span, outer)
    if pr is None:
        return None, []
    return pr, cut_out.hits(pr, part, its)


def name(t, tk):
    """Display name of a token."""
    import part_names
    pid = cut_out.part_of(tk)
    text = part_names.name(pid)
    if ":" in str(tk) and t is not None:
        o = t.Document.getObject(str(tk).rsplit(":", 1)[0]) if getattr(t, "Document", None) else None
        if o is not None:
            text += " (" + o.Label + ")"
    return text
