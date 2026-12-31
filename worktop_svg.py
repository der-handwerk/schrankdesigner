"""
worktop_svg.py - the drawing set of an L worktop (worktop around a corner,
worktop.corner_pl, user 2026-12-30): its own HTML page like a cabinet's.
Sheet 1 shows the whole L from above with dimensions, then come the sheets
of its pieces (the worktop pieces of both legs and their end panels, with
the corner joint, Lamello slots, connector pockets and cut-outs). These
sheets are then no longer in the cabinets' sets; the cabinets' overviews
show their own share and name this set. A straight worktop stays in the
set of the cabinet that carries it.

A worktop has one corner (worktop.corner_row_pl), so a set is always the
two legs of an L.

Folder (like drawing_export):
    <folder>/<Label>.html          the set
    <folder>/SVG/<Label>/*.svg     only with "save single SVG files"
"""

import os

import FreeCAD

import i18n
import svg_builder as SB

_tr = i18n.translator("worktop_svg")

# the pieces of the worktop and its end panels in a carrier's build list
PART_IDS = ("worktop", "end_panel_left", "end_panel_right")


class WorktopSet:
    """One L worktop for the export, named like a cabinet (Name, Label,
    Document): carriers = the two cabinets that build its legs."""
    set_kind = "WorktopSet"

    def __init__(self, doc, carriers):
        import worktop
        self.Document = doc
        self.carriers = list(carriers)
        self.Name = "WorktopL_" + self.carriers[0].Name
        self.cabinets = [m for t in self.carriers for m in worktop.group(t)]
        self.Label = _tr("Worktop L ({0})").format(", ".join(m.Label for m in self.cabinets))


def _is_cabinet(o):
    return type(getattr(o, "Proxy", None)).__name__ == "CabinetFeature"


def sets(doc):
    """The L worktops of the file, in tree order of their first carrier."""
    import worktop
    out, seen = [], set()
    for o in (doc.Objects if doc is not None else []):
        if not _is_cabinet(o) or o.Name in seen or not worktop.active(o):
            continue
        try:
            e = worktop.corner_pl(o)
            p = e["partner"] if e else None
            if p is None or p.Name in seen or worktop.corner_pl(p) is None:
                continue
        except Exception:       # noqa: BLE001 - a broken corner: no set
            continue
        seen |= {o.Name, p.Name}
        out.append(WorktopSet(doc, [o, p]))
    return out


def set_of(obj):
    """The L worktop set over cabinet obj (carrier or covered), or None."""
    import worktop
    try:
        t = worktop.carrier(obj) or obj
        if not worktop.active(t):
            return None
        e = worktop.corner_pl(t)
        if e is None or worktop.corner_pl(e["partner"]) is None:
            return None
        p = e["partner"]
    except Exception:       # noqa: BLE001
        return None
    doc = obj.Document
    first = next((o for o in doc.Objects if o is t or o is p), t)
    return WorktopSet(doc, [first, p if first is t else t])


def html_path(ws, folder):
    return os.path.join(folder, SB.file_name(ws.Label) + ".html")


def _plan(ws):
    """[(slug, kind, group, carrier)]: the overview, then the part sheets
    of each leg (worktop pieces, end panels)."""
    import cabinet_svg as C
    out = [("overview", "overview", None, None)]
    taken = {}
    for t in ws.carriers:
        panels = [p for p in C._panels_read(t) if p["part_id"] in PART_IDS]
        for g in C._part_groups(panels):
            slug = C._slug(f"{C._name(g)}_{t.Label}")
            taken[slug] = taken.get(slug, 0) + 1
            if taken[slug] > 1:
                slug = f"{slug}_{taken[slug]}"
            out.append((slug, "part", g, t))
    return out


def create(ws, folder=None, keep_svg=False, open_=False):
    """Writes the set's HTML page (and with keep_svg its SVG files).
    Returns the HTML path or None."""
    import tempfile
    import shutil
    import cabinet_svg as C
    folder = folder or SB.project_dir(ws.Document)
    os.makedirs(folder, exist_ok=True)
    out_dir = SB.svg_dir(folder, ws.Label) if keep_svg else tempfile.mkdtemp(prefix="sd_svg_")
    os.makedirs(out_dir, exist_ok=True)
    plan = _plan(ws)
    total = len(plan)
    lbl = C._slug(ws.Label)
    paths, kinds = [], []
    for nr, (slug, kind, g, t) in enumerate(plan, start=1):
        if kind == "overview":
            p = _overview_svg(ws, plan, out_dir, lbl, nr, total)
            new = [p] if p else []
        else:
            new = C._part_svg(t, out_dir, lbl, g, nr, total, slug=slug,
                              codes=C._letters_project(t)) or []
        paths += new
        kinds += [kind] * len(new)
    html = None
    if paths:
        html = C.html_write(None, list(zip(paths, kinds)), html_path(ws, folder), label=ws.Label,
                            title=_tr("Drawings {0}").format(ws.Label))
    if not keep_svg:
        shutil.rmtree(out_dir, ignore_errors=True)
    if html and open_:
        try:
            import open_with_system
            open_with_system.open_(html)
        except Exception as e:      # noqa: BLE001
            FreeCAD.Console.PrintWarning(_tr("[WorktopSVG] Open browser: {0}").format(e) + "\n")
    return html


def _world_parts(ws):
    """[(panel, carrier, world points)] of all pieces of the L with bands."""
    import cabinet_svg as C
    out = []
    for t in ws.carriers:
        pl = t.getGlobalPlacement() if hasattr(t, "getGlobalPlacement") else t.Placement
        for p in C._panels_read(t, with_lipping=True):
            if p["part_id"] not in PART_IDS or not p["box"]:
                continue
            e = p.get("entry") or {}
            pts = C._points_3d(e) or C._frame_pts(e)
            if not pts:
                x0, x1, y0, y1, z0, z1 = p["box"]
                pts = [[x, y, z] for x in (x0, x1) for y in (y0, y1) for z in (z0, z1)]
            w = [pl.multVec(FreeCAD.Vector(*[float(c) for c in q])) for q in pts]
            out.append((p, t, [(v.x, v.y, v.z) for v in w]))
    return out


def _cut_outs_world(ws):
    """[(outline from above [(x, y)], through)] of the cut-outs in the worktop
    pieces of the L, world coordinates. The part sheet feature (cut_out.local:
    origin face middle, u along l, v along b) back into the world."""
    import math
    import cabinet_svg as C
    import cut_out
    out = []
    for t in ws.carriers:
        pl = t.getGlobalPlacement() if hasattr(t, "getGlobalPlacement") else t.Placement
        for p in C._panels_read(t):
            e = p.get("entry") or {}
            if p["part_id"] not in PART_IDS or not p["box"] or not e.get("cut_outs"):
                continue
            box = p["box"]
            if cut_out.normal(box) != "z":
                continue                # only boards lying flat show from above
            l, b = float(p["l"]), float(p["b"])
            ex, ey = box[1] - box[0], box[3] - box[2]
            u_is_x = abs(ex - l) < 0.6 and abs(ey - b) < 0.6
            if not u_is_x and not (abs(ey - l) < 0.6 and abs(ex - b) < 0.6):
                continue
            uc = ((box[0] + box[1]) / 2.0) if u_is_x else ((box[2] + box[3]) / 2.0)
            vc = ((box[2] + box[3]) / 2.0) if u_is_x else ((box[0] + box[1]) / 2.0)
            z = box[5]
            for f in e["cut_outs"]:
                if not f.get("rect"):
                    continue
                u0, v0, w, h = (float(c) for c in f["rect"])
                if f.get("shape") == "round":
                    r = w / 2.0
                    loc = [(u0 + r + r * math.cos(2 * math.pi * k / 48),
                            v0 + r + r * math.sin(2 * math.pi * k / 48)) for k in range(48)]
                elif f.get("shape") == "rect_rounded" and f.get("radius"):
                    loc = C._rounded(u0, v0, w, h, float(f["radius"]), corners=f.get("corners"))
                else:
                    loc = [(u0, v0), (u0 + w, v0), (u0 + w, v0 + h), (u0, v0 + h)]
                if len(loc) > 1 and loc[0] == loc[-1]:
                    loc = loc[:-1]
                pts = []
                for u, vv in loc:
                    x, y = (uc + u, vc + vv) if u_is_x else (vc + vv, uc + u)
                    q = pl.multVec(FreeCAD.Vector(x, y, z))
                    pts.append((q.x, q.y))
                out.append((pts, bool(f.get("through"))))
    return out


def size(ws):
    """(width, depth, thickness) of the whole L from above, for the list on
    the start page."""
    parts = _world_parts(ws)
    if not parts:
        return 0.0, 0.0, 0.0
    xs = [q[0] for _p, _t, w in parts for q in w]
    ys = [q[1] for _p, _t, w in parts for q in w]
    d = max((float(p["d"]) for p, _t, _w in parts if p["part_id"] == "worktop"
             and p["type"] not in ("lipping", "door_lipping")), default=0.0)
    return max(xs) - min(xs), max(ys) - min(ys), d


def _overview_svg(ws, plan, out_dir, lbl, sheet_nr, sheet_total):
    """Sheet 1: the whole L from above, every piece with its sheet number,
    the lengths of the pieces along the wall, the depths and the total."""
    import cabinet_svg as C
    import worktop
    from contour import hull
    parts = _world_parts(ws)
    if not parts:
        return None
    top = max(q[2] for _p, _t, w in parts for q in w)
    polys = []
    for p, t, w in parts:
        h = hull([(q[0], q[1]) for q in w])
        if len(h) >= 3:
            # from above: an end panel under the worktop is hidden
            seen = p["part_id"] == "worktop" or max(q[2] for q in w) >= top - 0.5
            polys.append((p, t, h, seen))
    xs = [x for _p, _t, h, _s in polys for x, _y in h]
    ys = [y for _p, _t, h, _s in polys for _x, y in h]
    X0, X1, Y0, Y1 = min(xs), max(xs), min(ys), max(ys)
    W, D = X1 - X0, Y1 - Y0
    page_w, page_h, s = C._choose_page1(W, D)
    free_w = page_w - C._MARGIN_L - C._MARGIN_R
    free_h = page_h - C._MARGIN_T - C._MARGIN_B
    page = SB.SvgPage(page_w, page_h, title=_tr("Worktop overview – {0}").format(ws.Label))
    page.sheet_frame()
    v = page.view(C._MARGIN_L + free_w / 2.0, C._MARGIN_B + free_h / 2.0, s)
    xc, yc = (X0 + X1) / 2.0, (Y0 + Y1) / 2.0
    at = lambda q: [(x - xc, y - yc) for x, y in q]
    for i, (p, _t, h, seen) in enumerate(polys):
        v.polyline(at(h + h[:1]), cls="detail" if seen else "hidden",
                   id=f"{lbl}::top::{C._slug(p['part_id'])}::{i}")
    # cut-outs (sink, hob) as outlines without dimensions (user 2026-12-30):
    # where they sit in the whole L; measured on the piece sheets
    for n_, (pts, through) in enumerate(_cut_outs_world(ws)):
        v.polyline(at(pts + pts[:1]), cls="cut" if through else "detail",
                   id=f"{lbl}::top::cut_out::{n_}")
    pieces = C._union([h for _p, _t, h, seen in polys if seen])
    for n_, h in enumerate(pieces or []):
        v.polyline(at(h + h[:1]), cls="cut", id=f"{lbl}::top::silhouette" + (f"::{n_}" if n_ else ""))
    # sheet number of every piece (same grouping as the plan)
    sheet = {}
    for nr, (_slug, kind, g, t) in enumerate(plan, start=1):
        if kind == "part":
            sheet[(t.Name, g["label"], round(g["l"], 1), round(g["b"], 1), round(g["d"], 1))] = nr
    along_x, along_y = [], []          # (x0, x1, y0, y1) of the worktop pieces per leg
    for p, t, h, seen in polys:
        if p["type"] in ("lipping", "door_lipping"):
            continue
        nr = sheet.get((t.Name, p["label"], round(p["l"], 1), round(p["b"], 1), round(p["d"], 1)))
        bx = [x for x, _y in h]
        by = [y for _x, y in h]
        cx, cy = (min(bx) + max(bx)) / 2.0 - xc, (min(by) + max(by)) / 2.0 - yc
        if p["part_id"] != "worktop":
            continue
        v.text(cx, cy + 1.0 / s, p["label"], size=2.6, id=f"{lbl}::top::name::{t.Name}::{nr}")
        if nr:
            v.text(cx, cy - 3.5 / s, _tr("Sheet {0}").format(nr), size=2.4,
                   id=f"{lbl}::top::sheet::{t.Name}::{nr}")
        box = (min(bx), max(bx), min(by), max(by))
        (along_x if box[1] - box[0] >= box[3] - box[2] else along_y).append(box)
    # finished size: the band strips of the worktop belong to their piece
    for p, t, h, _seen in polys:
        if p["part_id"] != "worktop" or p["type"] not in ("lipping", "door_lipping"):
            continue
        bx, by = [x for x, _y in h], [y for _x, y in h]
        lb = (min(bx), max(bx), min(by), max(by))
        for group in (along_x, along_y):
            for n, b in enumerate(group):
                if lb[0] >= b[0] - 30 and lb[1] <= b[1] + 30 and lb[2] >= b[2] - 30 and lb[3] <= b[3] + 30:
                    group[n] = (min(b[0], lb[0]), max(b[1], lb[1]), min(b[2], lb[2]), max(b[3], lb[3]))
    # lengths of the pieces along the wall: the leg along x on top (its wall
    # at the back), the leg along y on the side it stands; the total one row
    # further out where it differs; the depths on the other two sides
    side = 1.0
    if along_y:
        side = 1.0 if sum(b[0] + b[1] for b in along_y) / (2 * len(along_y)) > xc else -1.0
    for n, b in enumerate(sorted(along_x)):
        v.dim_x(b[0] - xc, b[1] - xc, D / 2.0, b[1] - b[0], 8.0, id=f"{lbl}::dim::x::{n}")
    if len(along_x) != 1 or abs((along_x[0][1] - along_x[0][0]) - W) > 0.5:
        v.dim_x(-W / 2.0, W / 2.0, D / 2.0, W, 16.0 if along_x else 8.0, id=f"{lbl}::dim::width")
    for n, b in enumerate(sorted(along_y, key=lambda b: b[2])):
        v.dim_y(b[2] - yc, b[3] - yc, side * W / 2.0, b[3] - b[2], 8.0 * side, id=f"{lbl}::dim::y::{n}")
    if len(along_y) != 1 or abs((along_y[0][3] - along_y[0][2]) - D) > 0.5:
        v.dim_y(-D / 2.0, D / 2.0, side * W / 2.0, D, (16.0 if along_y else 8.0) * side,
                id=f"{lbl}::dim::depth")
    for n, b in enumerate(along_x[:1]):
        v.dim_y(b[2] - yc, b[3] - yc, -side * W / 2.0, b[3] - b[2], -8.0 * side,
                id=f"{lbl}::dim::depth_x::{n}")
    for n, b in enumerate(along_y[:1]):
        v.dim_x(b[0] - xc, b[1] - xc, -D / 2.0, b[1] - b[0], -8.0, id=f"{lbl}::dim::depth_y::{n}")
    joint = worktop.corner_pl(ws.carriers[0]) or {}
    joints = {"through": _tr("butt joint"), "butt": _tr("butt joint"), "mitre": _tr("mitre")}
    d = max((float(p["d"]) for p, _t, _h, _s in polys if p["part_id"] == "worktop"), default=0.0)
    page.text_block(C._MARGIN_L, C._MARGIN_B - 14.0,
                    _tr("Worktop around the corner over {0}  |  thickness {1:g} mm  |  corner: {2}").format(
                        ", ".join(m.Label for m in ws.cabinets), d, joints.get(joint.get("kind"), "–"))
                    + (_tr("  |  seen from above, dashed = end panel below")
                       if any(not seen for _p, _t, _h, seen in polys) else ""),
                    page_w - C._MARGIN_L - C._MARGIN_R, size=2.6, id=f"{lbl}::info")
    SB.workshop_title_block(page, ws.Label, _tr("Worktop overview"), s, sheet_nr, sheet_total,
                            page_w=page_w)
    path = os.path.join(out_dir, _tr("{0}_{1:02d}_overview.svg").format(lbl, sheet_nr))
    page.save(path)
    return path
