"""
cabinet_svg.py - SVG workshop drawing for CabinetFeature objects.

Overview (3 views + outer dimensions) + one single part page per board type.

The geometry source is the PARAMETRIC parts list (obj.BuildList), NO
longer an edge projection of obj.Shape: since the multi-part cabinet
migration the real geometry sits in its own Part_N/IAFront_N/Front_N
objects, obj.Shape is practically empty for a plain cabinet. Every
part entry carries its local frame (edge_band.axis_parallel_frame:
origin `o` + axes + `size` = edge lengths). From that a clean rectangle
is drawn per view, no HLR edge clutter like on the projectEx path
(user request: "cleaner line work").

SVG only: the earlier TechDraw path (TechDrawBuilder.erstelle_korpus_techdraw)
is gone (2026-09-07). Drawers still go through drawer_svg.py
(its own shape there, so a real projection makes sense).

View convention (own projection from world coordinates, no projectEx):
  front view : (u, v) = (X, Z)   width to the right, height up
  side view  : (u, v) = (Y, Z)   cabinet front edge (min Y) on the left
  top view   : (u, v) = (X, Y)   cabinet front edge (min Y) at the bottom
"""

import json
import choices
import math
import re
import os

import FreeCAD

import part_features
import hinge_calc
import part_names
import contour as _contour
import connector_catalog
from svg_builder import (SvgPage, View, auto_scale_fit, auto_scale_fit3, scale_str,
                        project_dir, svg_dir, file_name, workshop_title_block, part_title_block)
import i18n

_tr = i18n.translator("cabinet_svg")

_MARGIN_L, _MARGIN_R, _MARGIN_T, _MARGIN_B = 25.0, 15.0, 12.0, 50.0
_DIM_L = 22.0
_GAP = 24.0
# between front and side view: nothing stands there sideways (user
# 2026-12-30: 769 wide did not fit 1:10 on A4 portrait with 24)
_GAP_X = 14.0
_PART_DIM_L = 40.0

# Part types that are NOT a cut list part of their own: edge band
# strips and pure metadata rows (hardware/connector/hinge).
# They show up neither as a single part page nor as their own rectangle
# in the overview.
_NOT_PART = {"lipping", "door_lipping", "connector_joint", "connectors",
               "cup_hinge", "hardware_item"}

_VIEWS = ("front", "side", "top")


# ─────────────────────────────────────────────────────────────────────────────

def _slug(text):
    s = "".join(c if c.isalnum() else "_" for c in str(text)).strip("_")
    return s or "part"


def _choose_page3(W, H, D):
    """A4 landscape or portrait for the 3-view overview: the orientation with
    the larger (less zoomed out) scale."""
    best = None
    for pw, ph in ((297.0, 210.0), (210.0, 297.0)):
        s = auto_scale_fit3(W, H, D, _MARGIN_L + _DIM_L, _MARGIN_R, _MARGIN_T,
                            _MARGIN_B, _GAP, page_w=pw, page_h=ph, gap_x=_GAP_X)
        if best is None or s > best[0]:
            best = (s, pw, ph)
    return best[1], best[2], best[0]


def _choose_page1(w_model, h_model):
    """A4 landscape or portrait for a single part drawing (1 view)."""
    best = None
    for pw, ph in ((297.0, 210.0), (210.0, 297.0)):
        avail_w = pw - _MARGIN_L - _MARGIN_R - 90
        avail_h = ph - _MARGIN_T - _MARGIN_B - 40
        s = auto_scale_fit(w_model, h_model, avail_w, avail_h)
        if best is None or s > best[0]:
            best = (s, pw, ph)
    return best[1], best[2], best[0]


def _rect_in_view(box, view):
    """World AABB (x0,x1,y0,y1,z0,z1) → (u0,u1,v0,v1) in the view."""
    x0, x1, y0, y1, z0, z1 = box
    if view == "front":
        return x0, x1, z0, z1
    if view == "side":
        # View from the left, to the right of the front view (projection
        # method 1): the cabinet front points to the right, away from the
        # front view (user 2026-11-11: position and visibility did not
        # match)
        return -y1, -y0, z0, z1
    return x0, x1, y0, y1        # top


def _part_axes(e):
    """(o, au, av, an) of a part: origin and axes along l, b and
    the thickness (like contour.from_shape). None without a frame."""
    r = e.get("bounds") or {}
    m, o = r.get("size"), r.get("o")
    if not (isinstance(m, (list, tuple)) and isinstance(o, (list, tuple)) and len(m) == 3 and len(o) == 3):
        return None
    try:
        d, l, b = float(e.get("d") or 0), float(e["l"]), float(e["b"])
    except (KeyError, TypeError, ValueError):
        return None
    ax = [list(r.get(k) or dflt) for k, dflt in (("x", (1, 0, 0)), ("y", (0, 1, 0)), ("z", (0, 0, 1)))]
    i_d = min(range(3), key=lambda i: abs(m[i] - d))
    rest = [i for i in range(3) if i != i_d]
    if abs(m[rest[0]] - l) + abs(m[rest[1]] - b) > abs(m[rest[1]] - l) + abs(m[rest[0]] - b):
        rest.reverse()
    return list(o), ax[rest[0]], ax[rest[1]], ax[i_d]


def _cross_section(e, view):
    """Section outline of a board cut at a slant, from its real corners
    (roof_slope._corners): view "end" -> [(v, n)], "top" -> [(u, n)],
    convex hull; None if it is a rectangle."""
    if not e.get("corners") or not e.get("slopes"):
        return None
    a = _part_axes(e)
    if a is None:
        return None
    o, au, av, at = a
    dot = lambda p, ax: sum((p[k] - o[k]) * ax[k] for k in range(3))
    second = av if view == "end" else au
    h = _contour.hull([(dot(p, second), dot(p, at)) for p in e["corners"]])
    if len(h) < 3:
        return None
    # Rectangle (all corners axis-parallel)? then the rectangle stays
    if len({round(p[0], 1) for p in h}) <= 2 and len({round(p[1], 1) for p in h}) <= 2:
        return None
    return h


def _points_3d(e):
    """Corner points of a part (local) for the overview if it is not an
    axis-parallel cuboid: not rectangular (contour, both faces) or lying
    at a slant (top under the roof slope). Otherwise None.
    Cut boards carry their real corners (roof_slope._corners)."""
    if e.get("corners"):
        return [list(p) for p in e["corners"]]
    r = e.get("bounds") or {}
    m, o = r.get("size"), r.get("o")
    if not (isinstance(m, (list, tuple)) and isinstance(o, (list, tuple)) and len(m) == 3 and len(o) == 3):
        return None
    ax = [list(r.get(k) or d) for k, d in (("x", (1, 0, 0)), ("y", (0, 1, 0)), ("z", (0, 0, 1)))]
    skewed = any(1e-6 < abs(c) < 1 - 1e-6 for a in ax for c in a)
    core = e.get("contour")
    if not core and not skewed:
        return None
    corner = lambda f: [o[k] + sum(f[i] * ax[i][k] for i in range(3)) for k in range(3)]
    if not core:
        return [corner((m[0] * i, m[1] * j, m[2] * k)) for i in (0, 1) for j in (0, 1) for k in (0, 1)]
    try:
        d, l, b = float(e.get("d") or 0), float(e["l"]), float(e["b"])
    except (KeyError, TypeError, ValueError):
        return None
    # u/v axes like contour.from_shape
    i_d = min(range(3), key=lambda i: abs(m[i] - d))
    rest = [i for i in range(3) if i != i_d]
    if abs(m[rest[0]] - l) + abs(m[rest[1]] - b) > abs(m[rest[1]] - l) + abs(m[rest[0]] - b):
        rest.reverse()
    pts = []
    for u, w in core:
        for t in (0.0, m[i_d]):
            f = [0.0, 0.0, 0.0]
            f[rest[0]], f[rest[1]], f[i_d] = u, w, t
            pts.append(corner(f))
    return pts


def _clip_pts(pts, point, normal):
    """Corner points of a convex body cut by a plane; the normal points at
    what is removed (like roof_slope._half_space_away). Points kept plus
    where the line between any two points crosses the plane: their hull is
    the cut body."""
    side = lambda p: sum((float(p[k]) - float(point[k])) * float(normal[k]) for k in range(3))
    d = [side(p) for p in pts]
    out = [list(p) for p, s in zip(pts, d) if s <= 1e-6]
    for i in range(len(pts)):
        for j in range(i + 1, len(pts)):
            a, b = d[i], d[j]
            if (a > 1e-6) != (b > 1e-6) and abs(a - b) > 1e-9:
                t = a / (a - b)
                out.append([float(pts[i][k]) + t * (float(pts[j][k]) - float(pts[i][k])) for k in range(3)])
    return out


def _frame_pts(e):
    """The 8 corners of a part's frame (bounds), local; None without one."""
    r = e.get("bounds") or {}
    m, o = r.get("size"), r.get("o")
    if not (isinstance(m, (list, tuple)) and isinstance(o, (list, tuple)) and len(m) == 3 and len(o) == 3):
        return None
    ax = [list(r.get(k) or d) for k, d in (("x", (1, 0, 0)), ("y", (0, 1, 0)), ("z", (0, 0, 1)))]
    return [[o[k] + i * m[0] * ax[0][k] + j * m[1] * ax[1][k] + n * m[2] * ax[2][k] for k in range(3)]
            for i in (0, 1) for j in (0, 1) for n in (0, 1)]


def _mitre_pts(e):
    """End panel and worktop end with a 45 degree mitre (worktop_cut, the 3D
    body is cut there, CabinetFeature._ap_cut_apply): the corners of the cut
    part for the drawings, local. None without a mitre."""
    cuts = e.get("worktop_cut")
    if not cuts:
        return None
    pts = _points_3d(e) or _frame_pts(e)
    if not pts:
        return None
    for g in cuts:
        try:
            pts = _clip_pts(pts, g["point"], g["normal"])
        except (KeyError, TypeError, ValueError, IndexError):
            return None
    return [[round(c, 3) for c in p] for p in pts] or None


def _mitre_section(obj, e):
    """Section of a mitred part (worktop end, end panel) along its length:
    {"hull": [(u, n)] (core u from the frame origin, n = 0 at the inner face,
    the one towards the cabinet), "ends": [(u_long, u_short)]}, or None."""
    pts = e.get("corners") if e.get("worktop_cut") else None
    pts = pts or _mitre_pts(e)
    a = _part_axes(e)
    if not pts or a is None:
        return None
    o, au, _av, at = a
    try:
        d = float(e.get("d") or 0)
    except (TypeError, ValueError):
        return None
    dot = lambda p, ax: sum((float(p[k]) - o[k]) * ax[k] for k in range(3))
    middle = (float(getattr(obj, "Width", 0) or 0) / 2.0, float(getattr(obj, "Depth", 0) or 0) / 2.0,
              float(getattr(obj, "Height", 0) or 0) / 2.0)
    flip = dot(middle, at) > d / 2.0
    hull = _contour.hull([(round(dot(p, au), 3), round((d - dot(p, at)) if flip else dot(p, at), 3))
                          for p in pts])
    inner = [u for u, n in hull if n < 0.5]
    outer = [u for u, n in hull if n > d - 0.5]
    if len(hull) < 3 or not inner or not outer:
        return None
    ends = []
    if min(inner) - min(outer) > 0.5:
        ends.append((min(outer), min(inner)))
    elif min(outer) - min(inner) > 0.5:
        ends.append((min(inner), min(outer)))
    if max(outer) - max(inner) > 0.5:
        ends.append((max(outer), max(inner)))
    elif max(inner) - max(outer) > 0.5:
        ends.append((max(inner), max(outer)))
    return {"hull": hull, "ends": ends} if ends else None


def _union(polys, gap=3.0):
    """Outer outlines of the union of flat polygons (list, largest first;
    separate pieces one outline each); gaps up to `gap` mm (joint in front
    of the front) are closed: inflate every polygon by gap/2, unite as thin
    solids (FreeCAD Part, more robust than faces), outer edge of the base
    face, shrink back by gap/2. None on error."""
    try:
        import Part
        V = FreeCAD.Vector
        r = gap / 2.0
        body = []
        for q in polys:
            h = _contour.hull(q) if len(q) > 4 else list(q)
            if len(h) < 3:
                continue
            # counter-clockwise (to_outer offsets to the left = outwards)
            if sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(h, h[1:] + h[:1])) < 0:
                h = h[::-1]
            thick = _contour.to_outer(h, {i: r for i in range(len(h))})
            pts = [V(float(x), float(y), 0) for x, y in thick]
            try:
                body.append(Part.Face(Part.makePolygon(pts + [pts[0]])).extrude(V(0, 0, 1)))
            except Exception:
                continue
        if not body:
            return None
        whole = body[0].fuse(body[1:]) if len(body) > 1 else body[0]
        whole = whole.removeSplitter()
        bottom = [f for f in whole.Faces if abs(f.CenterOfMass.z) < 1e-6]
        out = []
        for f in sorted(bottom, key=lambda x: -x.Area):
            try:
                to = Part.Face(f.OuterWire).makeOffset2D(-r, join=2)
                wires = [g.OuterWire for g in to.Faces if g.Area > 1.0]
            except Exception:
                wires = [f.OuterWire]
            for d_ in wires:
                pts = [(round(v_.Point.x, 3), round(v_.Point.y, 3)) for v_ in d_.OrderedVertexes]
                if len(pts) >= 3:
                    out.append(pts)
        return sorted(out, key=lambda q: -abs(sum(a[0] * b[1] - b[0] * a[1]
                                                  for a, b in zip(q, q[1:] + q[:1])))) or None
    except Exception as e:      # noqa: BLE001 - then the hull
        FreeCAD.Console.PrintWarning(_tr("[CabinetSVG] Silhouette: {0}").format(e) + "\n")
        return None


def _outline_in_view(pts, view):
    """3D points -> convex hull in the view, None if flat (the part stands
    edge-on to the view)."""
    proj = []
    for x, y, z in pts:
        u0, _u1, w0, _w1 = _rect_in_view((x, x, y, y, z, z), view)
        proj.append((u0, w0))
    h = _contour.hull(proj)
    if len(h) < 3:
        return None
    face = abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(h, h[1:] + h[:1]))) / 2
    return h if face > 1.0 else None


# Depth tolerance (mm): a part whose frontmost face lies at most this
# far behind the frontmost face in the picture counts as the "front
# layer" (solid); everything behind it is drawn dashed. ~ one board
# thickness + reserve.
_DEPTH_TOL = 30.0


def _depth_key(box, view):
    """Coordinate of the face of the box pointing to the viewer (frontmost)
    in this view; smaller value = closer to the viewer."""
    x0, x1, y0, y1, z0, z1 = box
    if view == "front":         # looking along +Y
        return y0
    if view == "side":         # looking along +X (view from the left)
        return x0
    return -z1                  # top: looking along −Z, larger Z = closer


def _panels_read(obj, with_lipping=False):
    """Pulls the drawable boards out of obj.BuildList. Returns a list of
    dicts {label, typ, part_id, form, l, b, d, edges, box}, box =
    world AABB (x0,x1,y0,y1,z0,z1) from bounds.o + bounds.size, or None
    if the frame carries no dimensions (old documents / parts without a
    size stamp; they then only show up as a single part page, not in the
    overview).
    with_lipping: also the lipping strips (only for the overview, D443:
    without them the 2 mm at the front were missing there and the filler
    seemed to stand in front of the cabinet; the single parts already
    carry them as an edge)."""
    try:
        raw = json.loads(getattr(obj, "BuildList", "") or "[]")
    except (ValueError, TypeError) as e:
        FreeCAD.Console.PrintWarning(_tr("[CabinetSVG] Build list unreadable: {0}").format(e) + "\n")
        return []

    panels = []
    for p in raw:
        typ = p.get("type", "cabinet")
        if typ in _NOT_PART and not (with_lipping and typ in ("lipping", "door_lipping")):
            continue
        form = p.get("shape", "board")
        if form not in ("board", "bounds"):
            continue                       # feet (cylinder) or similar, not dimensioned
        try:
            l = float(p.get("l", 0) or 0)
            b = float(p.get("b", 0) or 0)
            d = float(p.get("d", 0) or 0)
        except (ValueError, TypeError):
            continue
        if l <= 0 or b <= 0:
            continue
        if p.get("worktop_cut"):
            # mitre at the end panel: the cut corners, so the overview draws
            # the 45 degree joint (the build list keeps the rectangle)
            pts = _mitre_pts(p)
            if pts:
                p = dict(p, corners=pts)

        box = None
        r = p.get("bounds") or {}
        o, m = r.get("o"), r.get("size")
        if (isinstance(o, (list, tuple)) and len(o) == 3
                and isinstance(m, (list, tuple)) and len(m) == 3):
            box = (o[0], o[0] + m[0], o[1], o[1] + m[1], o[2], o[2] + m[2])
            # lying at a slant (roof slope): box around the real corners
            pts = _points_3d(p)
            if pts:
                xs, ys, zs = zip(*pts)
                box = (min(xs), max(xs), min(ys), max(ys), min(zs), max(zs))

        panels.append({
            "label":   p.get("label", _tr("Part")),
            "type":     typ,
            "part_id": p.get("part_id") or p.get("front_id") or p.get("label", _tr("Part")),
            "shape":    form,
            "l": l, "b": b, "d": d,
            "edges":  p.get("edges") or {},
            "box":     box,
            "entry": p,
        })
    # Doors: hinge side (DIN L/R) added; doors of the same size with a
    # different hinge side are different parts (cup holes on the other side,
    # user 2026-11-10: "2 doors, one din l and one din r, but only one file")
    # a door without hinges (H3, user 2026-12-29) says so in its name and is
    # its own part (no holes)
    dins = {t.get("front_id"): (_tr("without hinges") if hinge_calc.without_hinges(t.get("hinges"))
                                else t.get("din")) for t in hinge_calc.doors(obj)}
    for p in panels:
        if p["type"] == "door":
            p["din"] = dins.get(p["part_id"])
    return panels


# ─────────────────────────────────────────────────────────────────────────────

OVERVIEW = "overview"
CONNECTOR = "connectors"


def _sheet_plan(obj):
    """All sheets of the cabinet in order: [(key, title, kind,
    group, slug)], kind "overview"/"part"/"connectors". Empty without parts.
    Equal slugs are numbered (a left door narrower than the right one
    otherwise gave the same file name twice)."""
    panels = _panels_read(obj)
    if not panels:
        return [], panels, {}, []
    try:
        import worktop_svg
        in_set = worktop_svg.set_of(obj) is not None
    except Exception:       # noqa: BLE001
        in_set = False
    # an L worktop has its own drawing set (worktop_svg): its pieces go there
    groups = _part_groups([p for p in panels if not (in_set and p["part_id"] in worktop_svg.PART_IDS)])
    codes = _letters_project(obj)
    variants = _connector_variants_cabinet(obj, codes)
    plan = [(OVERVIEW, _tr("Overview"), "overview", None, None)]
    _slug_total = {}
    for g in groups:
        _slug_total[_slug(_name(g))] = _slug_total.get(_slug(_name(g)), 0) + 1
    _slug_run = {}
    for g in groups:
        _basis = _slug(_name(g))
        if _slug_total[_basis] > 1:
            _slug_run[_basis] = _slug_run.get(_basis, 0) + 1
            slug = f"{_basis}_{_slug_run[_basis]}"
        else:
            slug = _basis
        plan.append((slug, _tr("{0} ({1}×)").format(_name(g), g["count"]), "part", g, slug))
    if variants:
        plan.append((CONNECTOR, _tr("Connectors"), "connectors", None, None))
    return plan, panels, codes, variants


def sheets(obj):
    """[(key, title, group)] of all sheets, for the choice before creating
    (W5, D427). group = category id of the parts list
    ("cabinet", "fronts", "drawers", ...), None for the overview and
    connectors (user 2026-11-26: headings instead of 8 clicks)."""
    import part_groups
    out = []
    for k, t, kind, g, _s in _sheet_plan(obj)[0]:
        group = None
        if kind == "part":
            key = part_groups.normalized(g.get("entry") or g)
            group = part_groups.category(key)
            if key == "inner_drawer_front":
                group = "drawers"           # whole boxes (SK Englisch)
        out.append((k, t, group))
    return out


def create_cabinet_svg(obj, selection=None, open_=False, folder=None, keep_svg=True):
    """Creates the overview + single part drawings for obj (CabinetFeature)
    and the HTML page with all of them (plan zeichnung-ausgabe.md F3).
    selection: keys from sheets() (None = all); the sheet numbers stay
    those of the whole set. open_: show the HTML in the browser afterwards.
    folder: drawing folder (None: svg_builder.project_dir); the HTML goes to
    <folder>/<Label>.html, the SVGs to <folder>/SVG/<Label>/. keep_svg
    False: the SVGs only live in a temporary folder until the HTML is written.
    Returns: the SVG paths (keep_svg False: [HTML]); empty if the build list
    is missing."""
    if not hasattr(obj, "BuildList"):
        FreeCAD.Console.PrintWarning(_tr("[CabinetSVG] {0}: no build list.").format(obj.Label) + "\n")
        return []

    lbl = obj.Label.replace(" ", "_")

    plan, panels, codes, variants = _sheet_plan(obj)
    if not plan:
        FreeCAD.Console.PrintWarning(
            _tr("[CabinetSVG] {0}: no drawable parts in the build list.").format(obj.Label) + "\n")
        return []
    folder = folder or project_dir(obj.Document)
    os.makedirs(folder, exist_ok=True)
    import tempfile
    out_dir = svg_dir(folder, obj.Label) if keep_svg else tempfile.mkdtemp(prefix="sd_svg_")
    os.makedirs(out_dir, exist_ok=True)
    sheet_total = len(plan)
    n_types = sum(1 for e in plan if e[2] == "part")
    selected = (lambda k: True) if selection is None else (lambda k: k in selection)

    paths, sheet_kinds = [], []
    for nr, (key, _title, kind, g, slug) in enumerate(plan, start=1):
        if not selected(key):
            continue
        n0 = len(paths)
        if kind == "overview":
            # the sheets of the pieces over the whole row, for the note
            p0 = _overview_svg(obj, _panels_read(obj, with_lipping=True), out_dir, lbl,
                                 nr, sheet_total, n_types, row_sheets=_row_sheets(plan))
            if p0:
                paths.append(p0)
        elif kind == "part":
            paths += _part_svg(obj, out_dir, lbl, g, nr, sheet_total, slug=slug,
                               codes=codes) or []
        else:
            paths.append(_connector_sheet(obj, out_dir, lbl, codes, variants,
                                          nr, sheet_total))
        sheet_kinds += [kind] * (len(paths) - n0)

    html = None
    if paths:
        try:
            html = html_write(obj, list(zip(paths, sheet_kinds)), html_path(obj, folder))
        except Exception as e:
            FreeCAD.Console.PrintWarning(_tr("[CabinetSVG] HTML: {0}").format(e) + "\n")
    if not keep_svg:
        import shutil
        shutil.rmtree(out_dir, ignore_errors=True)
        paths = [html] if html else []

    if paths and open_:
        try:
            import open_with_system
            open_with_system.open_(html or paths[0])
        except Exception as e:
            FreeCAD.Console.PrintWarning(_tr("[CabinetSVG] Open browser: {0}").format(e) + "\n")

    return paths


# ── All sheets in one HTML file (D480) ──────────────────────────────────────
# One file per cabinet next to the SVGs: all sheets below each other, at
# the top a tick box per layer (PLANES). What is visible gets printed;
# the bar does not print. The single SVG files stay as they are.

def html_path(obj, folder=None):
    """<folder>/<Label>.html (F3); folder None: svg_builder.project_dir."""
    folder = folder or project_dir(obj.Document)
    return os.path.join(folder, file_name(obj.Label) + ".html")


_HTML_CSS = """
:root{--bg:#e9e9e9;--bar:#fff;--text:#222;--border:#bbb;--zoom:1;--bar-h:60px;
 color-scheme:light dark}
@media (prefers-color-scheme: dark){:root{--bg:#2b2b2b;--bar:#1d1d1d;--text:#eee;--border:#555}}
html,body{margin:0;background:var(--bg);color:var(--text);font-family:sans-serif}
.bar{position:fixed;top:0;left:0;right:0;z-index:2;display:flex;flex-wrap:wrap;gap:6px 18px;
 align-items:center;padding:10px 16px;background:var(--bar);border-bottom:1px solid var(--border)}
.bar b{margin-right:4px}
label{display:inline-flex;gap:6px;align-items:center;cursor:pointer;white-space:nowrap}
input[type=checkbox]{width:17px;height:17px;margin:0;accent-color:#2f6fd0;cursor:pointer}
button,select{padding:5px 12px;border:1px solid var(--border);border-radius:4px;
 background:transparent;color:inherit;cursor:pointer;font:inherit}
select{max-width:260px;background:var(--bar)}
.bar .zoom{margin-left:auto;display:inline-flex;gap:4px;align-items:center}
.bar #zoom-value{min-width:64px}
.bar button.on{background:var(--border)}
.frames{margin:16px auto;width:calc((100vw - 48px) * var(--zoom));
 scroll-margin-top:calc(var(--bar-h) + 8px)}
body.height .frames{width:calc((100vh - var(--bar-h) - 64px) * var(--ratio) * var(--zoom))}
.head{display:flex;flex-wrap:wrap;gap:6px 16px;align-items:center;padding:0 2px 6px;font-size:14px}
.head .name{font-weight:bold}
.head button{padding:2px 10px;font-size:13px}
.frames.no-print .sheet{opacity:.45}
.sheet{background:#fff;box-shadow:0 1px 4px rgba(0,0,0,.25)}
.sheet svg{display:block;width:100%;height:auto}
@media print{
 html,body{background:#fff}
 body{padding-top:0!important}
 .bar,.head{display:none}
 .frames{margin:0;width:auto!important}
 .frames.no-print,body.single .frames:not(.only){display:none}
 .frames.no-print .sheet{opacity:1}
 .sheet{box-shadow:none;break-after:page;overflow:hidden}
 .frames.last .sheet{break-after:auto}
 body.one-size .sheet{page:auto!important}
}
"""

_HTML_JS = """
(function(){
  var KEY = "sd_layers";
  var off = {};
  try { off = JSON.parse(localStorage.getItem(KEY) || "{}") || {}; } catch (e) { off = {}; }
  var frames = Array.prototype.slice.call(document.querySelectorAll(".frames"));
  function visible(r){ return r.offsetParent !== null; }
  function show(){
    document.querySelectorAll(".bar input[data-tick]").forEach(function(cb){
      var e = cb.getAttribute("data-tick");
      cb.checked = !off[e];
      document.body.classList.toggle("off-" + e, !!off[e]);
    });
    count();
  }
  document.querySelectorAll(".bar input[data-tick]").forEach(function(cb){
    cb.addEventListener("change", function(){
      off[cb.getAttribute("data-tick")] = !cb.checked;
      try { localStorage.setItem(KEY, JSON.stringify(off)); } catch (e) {}
      show();
    });
  });

  // Print: only sheets with the "Print" tick (and visible ones);
  // "Print only this sheet" prints a single one
  function count(){
    var n = frames.filter(function(r){ return visible(r) && !r.classList.contains("no-print"); }).length;
    var b = document.getElementById("print");
    b.textContent = b.getAttribute("data-label") + " (" + n + ")";
  }
  function last(){
    frames.forEach(function(r){ r.classList.remove("last"); });
    var single = document.body.classList.contains("single");
    var printable = frames.filter(function(r){
      return visible(r) && (single ? r.classList.contains("only") : !r.classList.contains("no-print"));
    });
    if (printable.length) { printable[printable.length - 1].classList.add("last"); }
    // the page outside the named sheet pages (first page of some browsers):
    // the size of the first printed sheet, no margin, so no browser header,
    // footer or blank page (user 2026-12-22)
    var first = printable.length ? printable[0].querySelector(".sheet") : null;
    var st = document.getElementById("page-default");
    if (first && st) {
      st.textContent = "@page{size:" + first.getAttribute("data-w") + "mm " + first.getAttribute("data-h") + "mm;margin:0}";
    }
    // all printed sheets one size: no named pages (Firefox added a blank page
    // after a named one, e.g. "Print only this sheet")
    var sizes = {};
    printable.forEach(function(r){
      var sh = r.querySelector(".sheet");
      sizes[sh.getAttribute("data-w") + "x" + sh.getAttribute("data-h")] = 1;
    });
    document.body.classList.toggle("one-size", Object.keys(sizes).length <= 1);
  }
  frames.forEach(function(r){
    var cb = r.querySelector("input.printable");
    cb.addEventListener("change", function(){
      r.classList.toggle("no-print", !cb.checked);
      count();
    });
    r.querySelector("button.just").addEventListener("click", function(){
      document.body.classList.add("single");
      r.classList.add("only");
      last();
      window.print();
      document.body.classList.remove("single");
      r.classList.remove("only");
    });
  });
  function all(on){
    frames.forEach(function(r){
      r.querySelector("input.printable").checked = on;
      r.classList.toggle("no-print", !on);
    });
    count();
  }
  document.getElementById("all").addEventListener("click", function(){ all(true); });
  document.getElementById("none").addEventListener("click", function(){ all(false); });
  document.getElementById("print").addEventListener("click", function(){ last(); window.print(); });
  window.addEventListener("beforeprint", last);

  // Zoom: all sheets equally wide, 100 % = window width
  var ZKEY = "sd_zoom", STEPS = [0.5, 0.67, 0.8, 1, 1.25, 1.5, 2, 2.5, 3];
  var zoom = 1;
  try { zoom = parseFloat(localStorage.getItem(ZKEY)) || 1; } catch (e) {}
  function setZoom(z, keep){
    // keep: the sheet looked at before the layout changed (Full width/height:
    // afterwards current() finds another sheet, user 2026-12-14)
    var cur = keep || current();
    zoom = z;
    document.documentElement.style.setProperty("--zoom", z);
    document.getElementById("zoom-value").textContent = Math.round(z * 100) + " %";
    try { localStorage.setItem(ZKEY, String(z)); } catch (e) {}
    if (cur && loaded) { cur.scrollIntoView({block: "start"}); }
  }
  function step(r){
    var i = STEPS.indexOf(zoom);
    if (i < 0) { i = STEPS.indexOf(1); }
    setZoom(STEPS[Math.max(0, Math.min(STEPS.length - 1, i + r))]);
  }
  document.getElementById("smaller").addEventListener("click", function(){ step(-1); });
  document.getElementById("larger").addEventListener("click", function(){ step(1); });
  document.getElementById("zoom-value").addEventListener("click", function(){ setZoom(1); });
  // Full width / full height: every sheet fits the window, the zoom
  // goes on from there
  var MKEY = "sd_mode", mode = "width", loaded = false;
  try { mode = localStorage.getItem(MKEY) === "height" ? "height" : "width"; } catch (e) {}
  function fit(m, fresh){
    var cur = loaded ? current() : null;
    mode = m;
    document.body.classList.toggle("height", m === "height");
    document.getElementById("width").classList.toggle("on", m === "width");
    document.getElementById("height").classList.toggle("on", m === "height");
    try { localStorage.setItem(MKEY, m); } catch (e) {}
    if (fresh) { setZoom(1, cur); }
  }
  document.getElementById("width").addEventListener("click", function(){ fit("width", true); });
  document.getElementById("height").addEventListener("click", function(){ fit("height", true); });

  // Sheet list: jumps to the sheet, shows the current one while scrolling
  var list = document.getElementById("sheet-list");
  function current(){
    var topPx = (parseFloat(getComputedStyle(document.documentElement).getPropertyValue("--bar-h")) || 0) + 20;
    var best = null;
    frames.forEach(function(r){
      if (!visible(r)) { return; }
      if (r.getBoundingClientRect().top <= topPx || best === null) { best = r; }
    });
    return best;
  }
  function jump(r){ if (r) { r.scrollIntoView({block: "start"}); } }
  list.addEventListener("change", function(){
    jump(document.getElementById(list.value));
    list.blur();
  });
  window.addEventListener("scroll", function(){
    var r = current();
    if (r && list.value !== r.id) { list.value = r.id; }
  });
  function flip(r){
    var shown = frames.filter(visible);
    var i = shown.indexOf(current());
    jump(shown[Math.max(0, Math.min(shown.length - 1, i + r))]);
  }

  // Keys: + - 0 zoom, Page down/up next/previous sheet
  document.addEventListener("keydown", function(ev){
    if (ev.ctrlKey || ev.metaKey || ev.altKey) { return; }
    var t = ev.target.tagName;
    if (t === "SELECT" || t === "INPUT") { return; }
    if (ev.key === "+" || ev.key === "=") { step(1); }
    else if (ev.key === "-") { step(-1); }
    else if (ev.key === "0") { setZoom(1); }
    else if (ev.key === "PageDown") { flip(1); }
    else if (ev.key === "PageUp") { flip(-1); }
    else { return; }
    ev.preventDefault();
  });

  // the bar is fixed to the window (also when scrolling right),
  // the content starts below it
  var bar = document.querySelector(".bar");
  function makeRoom(){
    document.body.style.paddingTop = bar.offsetHeight + "px";
    document.documentElement.style.setProperty("--bar-h", bar.offsetHeight + "px");
  }
  window.addEventListener("resize", makeRoom);
  makeRoom();
  fit(mode, false);
  setZoom(STEPS.indexOf(zoom) >= 0 ? zoom : 1);
  show();
  loaded = true;
})();
"""


def _svg_inner(text):
    """SVG file without the XML header, for embedding."""
    i = text.find("<svg")
    return text[i:] if i >= 0 else text


def _sheet_size(svg):
    m = re.search(r'width="([\d.]+)mm" height="([\d.]+)mm"', svg)
    return (float(m.group(1)), float(m.group(2))) if m else (297.0, 210.0)


def _sheet_name(svg, label):
    """Short name of a sheet from its SVG title ("Korpus Seite Links
    1440×560 mm – Korpus" -> "Seite Links 1440×560 mm")."""
    m = re.search(r"<title>([^<]*)</title>", svg)
    t = m.group(1) if m else ""
    t = t.replace("&amp;", "&")
    suffix = f" – {label}"
    if t.endswith(suffix):
        t = t[:-len(suffix)]
    if t.startswith(_tr("Cabinet") + " "):
        t = t[len(_tr("Cabinet") + " "):]
    return t.strip() or _tr("Sheet")


def html_write(obj, sheets_kinds, path, label=None, title=None, after=""):
    """Writes the HTML file from [(svg_path, kind)]. obj may be None with
    label (start page, drawers); title: heading in the bar; after: own
    HTML below the sheets (start page: list of the cabinets). Returns: path."""
    label = label if label is not None else obj.Label
    from xml.sax.saxutils import escape as _esc
    parts, sizes, da, options = [], {}, set(), []
    for n, (p, kind) in enumerate(sheets_kinds, start=1):
        with open(p, encoding="utf-8") as f:
            svg = _svg_inner(f.read())
        w, h = _sheet_size(svg)
        side = f"s{int(round(w))}x{int(round(h))}"
        sizes[side] = (w, h)
        for e, _t in PLANES:
            if f'data-layer="{e}"' in svg:
                da.add(e)
        # the connector sheet is entirely layer connectors
        attr = ' data-sheet-layer="connectors"' if kind == "connectors" else ""
        if kind == "connectors":
            da.add("connectors")
        # sheet number as on paper (from the file name)
        m = re.search(r"_(\d+)_[^/\\]*\.svg$", p)
        nr = int(m.group(1)) if m else n
        name = _esc(f"{nr}. {_sheet_name(svg, label)}")
        options.append(f'<option value="b{n}">{name}</option>')
        # on screen all sheets equally wide, whether A4 or A3, landscape or
        # portrait (user); --page: width/height, for "Full height"
        head = (f'<div class="head"><span class="name">{name}</span>'
                f'<label><input type="checkbox" class="printable" checked> {_esc(_tr("Print"))}</label>'
                f'<button type="button" class="just">{_esc(_tr("Print only this sheet"))}</button></div>')
        parts.append(f'<section class="frames" id="b{n}" style="--ratio:{w / h:.4f}"{attr}>{head}'
                     f'<div class="sheet" style="page:{side}" data-w="{w:g}" data-h="{h:g}">{svg}</div></section>')
    css = _HTML_CSS
    for e, _t in PLANES:
        css += (f'body.off-{e} [data-layer="{e}"]{{display:none}}'
                f'body.off-{e} [data-sheet-layer="{e}"]{{display:none}}\n')
    for side, (w, h) in sizes.items():
        css += f"@page {side}{{size:{w:g}mm {h:g}mm;margin:0}}\n"
        # the sheet a hair smaller than the page: a fraction over it made a
        # blank page with the browser's header and file path (user 2026-12-22)
        css += (f"@media print{{.sheet[style*='page:{side}']{{width:{w:g}mm;height:calc({h:g}mm - 1px)}}"
                f".sheet[style*='page:{side}'] svg{{width:{w:g}mm;height:{h:g}mm}}}}\n")
    # default page (outside the named ones): no margin, so never a header or
    # footer; the script sets the size of the first printed sheet
    first_w, first_h = next(iter(sizes.values()), (297.0, 210.0))
    page_default = f'<style id="page-default">@page{{size:{first_w:g}mm {first_h:g}mm;margin:0}}</style>'
    # data-tick, not data-layer: otherwise the rule hides the tick box itself
    tick = "".join(f'<label><input type="checkbox" data-tick="{e}" checked> {_esc(t)}</label>'
                    for e, t in PLANES if e in da)
    title = _esc(title or _tr("Drawings {0}").format(label))
    strip = (f'<div class="bar"><b>{title}</b>'
              f'<select id="sheet-list" title="{_esc(_tr("Jump to a sheet (Page up / Page down)"))}">'
              + "".join(options) + '</select>'
              + (f'<span>{_esc(_tr("Show:"))}</span>{tick}' if tick else "")
              + f'<span class="zoom"><button id="width" type="button" title="{_esc(_tr("Every sheet as wide as the window"))}">'
              f'{_esc(_tr("Full width"))}</button>'
              f'<button id="height" type="button" title="{_esc(_tr("Every sheet as high as the window"))}">'
              f'{_esc(_tr("Full height"))}</button>'
              f'<button id="smaller" type="button" title="{_esc(_tr("Smaller (key -)"))}">−</button>'
              f'<button id="zoom-value" type="button" title="{_esc(_tr("Back to 100 % (key 0)"))}">100 %</button>'
              f'<button id="larger" type="button" title="{_esc(_tr("Larger (key +)"))}">+</button></span>'
              '<span class="zoom" style="margin-left:0">'
              f'<button id="all" type="button" title="{_esc(_tr("Select all sheets for printing"))}">{_esc(_tr("All"))}</button>'
              f'<button id="none" type="button" title="{_esc(_tr("Select no sheet for printing"))}">{_esc(_tr("None"))}</button>'
              f'<button id="print" type="button" data-label="{_esc(_tr("Print"))}" '
              f'title="{_esc(_tr("Prints the ticked sheets, as you see them"))}">{_esc(_tr("Print"))}</button></span></div>')
    html = (f"<!doctype html>\n<html lang=\"{i18n.language()}\"><head><meta charset=\"utf-8\">"
            "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">"
            f"<title>{title}</title><style>{css}</style>{page_default}</head><body>\n"
            f"{strip}\n" + "\n".join(parts) + after + f"\n<script>{_HTML_JS}</script></body></html>\n")
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(html)
    return path


# ── Overview ─────────────────────────────────────────────────────────────────

def _partly_free(rect, before, n=12):
    """Is part of the rectangle (u0, u1, w0, w1) not covered by any of the
    rectangles `before`? Checks a grid of points inside."""
    u0, u1, w0, w1 = rect
    for i in range(n):
        u = u0 + (u1 - u0) * (i + 0.5) / n
        for k in range(n):
            w = w0 + (w1 - w0) * (k + 0.5) / n
            if not any(r[0] <= u <= r[1] and r[2] <= w <= r[3] for r in before):
                return True
    return False


def _chain(v, positions, axis, at, offset, pre, quiet=()):
    """Dimension chain of single sizes between the positions (model mm along
    axis "x"/"z", at = the model line it stands on, offset = page mm).
    quiet: segments (a, b) without a figure (boards in inner chains, user
    2026-12-14: the 19s sat on the board lines)."""
    pos = []
    for p_ in sorted(positions):
        if not pos or p_ - pos[-1] > 0.05:
            pos.append(p_)
    # figures too long for their segment flip to the other side of the line;
    # two flipped neighbours (plinth 100 next to the bottom 19) must not lie
    # on each other: each moves along the line past the one before
    end = None
    for k, (a, b) in enumerate(zip(pos, pos[1:])):
        txt = "" if any(abs(a - qa) < 0.05 and abs(b - qb) < 0.05 for qa, qb in quiet) \
            else _mm_txt(b - a)
        length = (b - a) * v.scale
        needed = 1.8 * len(txt) + 2.0
        shift = 0.0
        if txt and length < needed:
            mid = (a + b) / 2 * v.scale
            if end is not None and mid - needed / 2 < end + 0.5:
                shift = end + 0.5 + needed / 2 - mid
            end = mid + shift + needed / 2
        if axis == "x":
            v.dim_x(a, b, at, b - a, offset, label=txt, id=f"{pre}::{k}", flip_small=True,
                    text_shift=shift)
        else:
            v.dim_y(a, b, at, b - a, offset, label=txt, id=f"{pre}::{k}", flip_small=True,
                    text_shift=shift)
    return len(pos) > 1


def _mm_txt(value):
    r = round(value, 1)
    return f"{r:.0f}" if abs(r - round(r)) < 0.05 else f"{r:.1f}"


# Parts that never stand in the outer chains of the overview: fronts and
# what lies inside the cabinet
_CHAIN_SKIP = {"door", "door_lipping", "drawer", "inner_drawer", "grip_insert"}


def _outer_part_edges(panels, ib):
    """Front view edges of each part outside the clear inside (user
    2026-12-25: every part on its own in the chains, outer side | side |
    inside | side | end panel; worktop | top | inside | bottom | plinth):
    (xs, zs). A part with its lipping counts as one (one box per part_id)."""
    boxes = {}
    for p in panels:
        if p["type"] in _CHAIN_SKIP or not p.get("box"):
            continue
        b = p["box"]
        o = boxes.get(p["part_id"])
        boxes[p["part_id"]] = b if o is None else (
            min(o[0], b[0]), max(o[1], b[1]), min(o[2], b[2]), max(o[3], b[3]),
            min(o[4], b[4]), max(o[5], b[5]))
    xs, zs = [], []
    for x0, x1, _y0, _y1, z0, z1 in boxes.values():
        if x1 <= ib["x0"] + 0.5 or x0 >= ib["x1"] - 0.5:
            xs += [x0, x1]
        if z1 <= ib["z0"] + 0.5 or z0 >= ib["z1"] - 0.5:
            zs += [z0, z1]
    return xs, zs


def _compartment_chains(obj, v, uc, vc, u0, u1, w0, w1, lbl, panels=()):
    """Front view: clear sizes of the compartments (user 2026-12-14). The
    outer chains run along the bottom (sides, partitions, clear widths) and
    the left (plinth, bottom, divider boards, clear heights, top) of the
    cabinet; a divided area inside gets its own short chain along its lower
    or left edge, inside the drawing. -> True if anything was drawn."""
    import copy
    import divider
    import interior_builder
    try:
        root = json.loads(str(getattr(obj, "InteriorData", "") or "") or "{}")
        ib = interior_builder.compute_ia_bounds(obj)
    except Exception:
        return False
    if not isinstance(root, dict):
        root = {}
    root = copy.deepcopy(root)
    bounds = {"x0": ib["x0"], "x1": ib["x1"], "z0": ib["z0"], "z1": ib["z1"]}
    try:
        divider.resolve_equal(root, bounds)
    except Exception:
        return False

    def group(node, b):
        """Boards of the group starting at node: (type, [(a, a+t)], parts)."""
        typ = node["divider"].get("type", "ZS")
        boards, parts = [], []
        while node and node.get("divider") and node["divider"].get("type", "ZS") == typ:
            d = node["divider"]
            t = float(d.get("thickness", 19))
            a0, a1 = (b["x0"], b["x1"]) if typ == "ZS" else (b["z0"], b["z1"])
            if d.get("lw_a") is not None:
                pos = a0 + float(d["lw_a"])
            elif d.get("lw_b") is not None:
                pos = a1 - float(d["lw_b"]) - t
            else:
                break
            boards.append((pos, pos + t))
            if typ == "ZS":
                parts.append((node.get("sub_a"), dict(b, x1=pos)))
                b = dict(b, x0=pos + t)
            else:
                parts.append((node.get("sub_a"), dict(b, z1=pos)))
                b = dict(b, z0=pos + t)
            node = node.get("sub_b")
        parts.append((node, b))
        return typ, boards, parts

    xs = [u0, ib["x0"], ib["x1"], u1]
    zs = [w0, ib["z0"], ib["z1"], w1]
    kind = str(getattr(obj, "PlinthKind", ""))
    plinth = (float(obj.PlinthHeight) if kind == "plinth_front"
              else float(obj.FootHeight) if kind == "feet" else 0.0)
    if w0 < plinth < ib["z0"]:
        zs.append(plinth)
    px, pz = _outer_part_edges(panels, ib)
    xs += [x for x in px if u0 - 0.05 <= x <= u1 + 0.05]
    zs += [z for z in pz if w0 - 0.05 <= z <= w1 + 0.05]
    inner = []
    if root.get("divider"):
        typ, boards, parts = group(root, bounds)
        for a, b_ in boards:
            (xs if typ == "ZS" else zs).extend([a, b_])
        inner = list(parts)
    pre = f"{lbl}::dim::compartments"
    drawn = _chain(v, [x - uc for x in xs], "x", w0 - vc, -8.0, pre + "::x")
    drawn = _chain(v, [z - vc for z in zs], "z", u0 - uc, -8.0, pre + "::z") or drawn
    n = 0
    while inner:
        node, b = inner.pop(0)
        if not (isinstance(node, dict) and node.get("divider")):
            continue
        typ, boards, parts = group(node, b)
        inner += parts
        if not boards:
            continue
        n += 1
        if typ == "ZS":
            pts = [b["x0"], b["x1"]] + [p_ for ab in boards for p_ in ab]
            _chain(v, [x - uc for x in pts], "x", b["z0"] - vc, 6.0, f"{pre}::in{n}",
                   quiet=[(a - uc, b_ - uc) for a, b_ in boards])
        else:
            pts = [b["z0"], b["z1"]] + [p_ for ab in boards for p_ in ab]
            _chain(v, [z - vc for z in pts], "z", b["x0"] - uc, 6.0, f"{pre}::in{n}",
                   quiet=[(a - vc, b_ - vc) for a, b_ in boards])
    return drawn


def _row_share(obj, panels):
    """A plinth / filler piece over the whole row (row_pieces.py): every
    cabinet of the row shows on its overview only its own share of it (user
    2026-12-30: the carrier's sheet got smaller with every cabinet of the
    run); the whole piece has its own sheet at the carrier. The others get
    their share from the carrier's piece. Returns (panels, {part_id:
    (label, carrier)})."""
    try:
        import row_pieces
    except Exception:
        return panels, {}
    own, extra = {}, []
    for pid in row_pieces.TICK:
        try:
            chain = row_pieces.row(obj, pid)
            b = row_pieces.own_box(obj, pid) if chain else None
        except Exception:
            continue
        if b is None:
            continue
        carrier = chain[0][0]
        own[pid] = (b[0], b[0] + b[3], carrier)
        if carrier is not obj:
            rel = obj.Placement.inverse().multiply(carrier.Placement).Base
            for q in _panels_read(carrier, with_lipping=True):
                if q["part_id"] == pid and q["box"]:
                    x0, x1, y0, y1, z0, z1 = q["box"]
                    extra.append(dict(q, box=(x0 + rel.x, x1 + rel.x, y0 + rel.y, y1 + rel.y,
                                              z0 + rel.z, z1 + rel.z), entry=None))
    if not own:
        return panels, {}
    out, names = [], {}
    for p in panels + extra:
        lim = own.get(p["part_id"])
        if lim is None or not p["box"]:
            out.append(p)
            continue
        if p["type"] not in ("lipping", "door_lipping"):
            names.setdefault(p["part_id"], (p["label"], lim[2]))
        x0, x1 = max(p["box"][0], lim[0]), min(p["box"][1], lim[1])
        if x1 - x0 > 0.01:
            out.append(dict(p, box=(x0, x1) + tuple(p["box"][2:]), entry=None))
    return out, names


def _clip_x(p, lo, hi):
    """Panel p cut to x lo..hi (its own system); None if nothing is left.
    Cut corners (mitre, L corner) are cut too, so their outline stays."""
    x0, x1 = max(p["box"][0], lo), min(p["box"][1], hi)
    if x1 - x0 <= 0.01:
        return None
    e = p.get("entry") or {}
    pts = _points_3d(e) if e else None
    if x0 <= p["box"][0] + 0.01 and x1 >= p["box"][1] - 0.01:
        return dict(p, entry={"corners": pts} if pts else None)
    if pts:
        pts = _clip_pts(_clip_pts(pts, (lo, 0, 0), (-1, 0, 0)), (hi, 0, 0), (1, 0, 0))
    return dict(p, box=(x0, x1) + tuple(p["box"][2:]), entry={"corners": pts} if pts else None)


def _worktop_share(obj, panels):
    """The worktop over a group of cabinets (or around a corner) and its
    end panels: every cabinet's overview shows only its own share (user
    2026-12-30: 1190 mm of worktop beside a 562 cabinet), like the plinth
    over the row (_row_share). Share = from the cabinet's outer side to the
    next cabinet's (gaps split in the middle); the first and the last one up
    to the end of the worktop, except at the corner of an L, where the
    worktop runs on over the corner (more than worktop.CORNER_GAP): that
    belongs to the L's own drawing set. Returns (panels, {part_id:
    (label, carrier, L set or None)})."""
    try:
        import worktop
        import worktop_svg
        t = worktop.carrier(obj) or obj
        if not worktop.active(t):
            return panels, {}
        corner = worktop.corner_pl(t)
        group = worktop.group(t)
        if len(group) < 2 and corner is None:
            return panels, {}
        spans = []
        for m in group:
            dx, _dy, same = (0.0, 0.0, True) if m is t else worktop.location_pl(t, m)
            if same:
                spans.append((dx - worktop.side_outer(m, "left"),
                               dx + float(m.Width) + worktop.side_outer(m, "right"), m))
        spans.sort(key=lambda e: e[0])
        if not any(m is obj for _a, _b, m in spans):
            return panels, {}
        pieces = [p for p in (panels if t is obj else _panels_read(t, with_lipping=True))
                  if p["part_id"] in worktop_svg.PART_IDS and p["box"]]
        if not pieces:
            return panels, {}
        a0, a1 = min(p["box"][0] for p in pieces), max(p["box"][1] for p in pieces)
        i = next(n for n, (_a, _b, m) in enumerate(spans) if m is obj)
        lo = (spans[i - 1][1] + spans[i][0]) / 2.0 if i > 0 else a0
        hi = (spans[i][1] + spans[i + 1][0]) / 2.0 if i < len(spans) - 1 else a1
        side = corner["side"] if corner else None
        if i == 0 and side == "left" and spans[0][0] - a0 > worktop.CORNER_GAP:
            lo = spans[0][0]
        if i == len(spans) - 1 and side == "right" and a1 - spans[-1][1] > worktop.CORNER_GAP:
            hi = spans[-1][1]
        rel = t.Placement.inverse().multiply(obj.Placement).Base      # obj's origin in t's system
        dx_obj, dy_obj, dz_obj = float(rel.x), float(rel.y), float(rel.z)
        ws = worktop_svg.set_of(obj)
    except Exception as e:      # noqa: BLE001 - the overview as before
        FreeCAD.Console.PrintWarning(_tr("[CabinetSVG] Worktop share: {0}").format(e) + "\n")
        return panels, {}
    out = [p for p in panels if p["part_id"] not in worktop_svg.PART_IDS]
    names = {}
    for p in pieces:
        if t is not obj:
            # the carrier's piece in obj's system (same rotation: a shift)
            mv = lambda x, y, z: (x - dx_obj, y - dy_obj, z - dz_obj)
            x0, x1, y0, y1, z0, z1 = p["box"]
            a, c, f = mv(x0, y0, z0)
            b, d, g_ = mv(x1, y1, z1)
            e = p.get("entry") or {}
            pts = _points_3d(e) if e else None
            pts = [list(mv(*q)) for q in pts] if pts else None
            p = dict(p, box=(a, b, c, d, f, g_), entry={"corners": pts} if pts else None)
        q = _clip_x(p, lo - dx_obj, hi - dx_obj)
        if q is None:
            continue
        out.append(q)
        if p["type"] in ("lipping", "door_lipping"):
            continue
        if p["part_id"] == "worktop":
            names.setdefault("worktop", (_tr("Worktop"), t, ws))
        elif t is not obj or ws is not None:
            names.setdefault(p["part_id"], (p["label"], t, ws))
    if "worktop" not in names and any(p["part_id"] == "worktop" for p in pieces):
        names["worktop"] = (_tr("Worktop"), t, ws)
    return out, names


def _row_sheets(plan):
    """{part_id: [(length, sheet number)]} of the part sheets of a plan."""
    out = {}
    for n_, (_k, _t, kind_, g_, _s) in enumerate(plan, start=1):
        if kind_ == "part" and isinstance(g_, dict):
            out.setdefault(g_.get("part_id"), []).append((float(g_.get("l", 0)), n_))
    return out


def _row_notes(obj, row_names, row_sheets):
    """'Plinth over the whole row: 1800 mm, see sheet 7' per piece; at the
    other cabinets of the row with the carrier's name."""
    notes = []
    for pid, info in row_names.items():
        name, carrier = info[0], info[1]
        ws = info[2] if len(info) > 2 else None
        if ws is not None:
            # L worktop: its pieces are in its own drawing set
            if pid == "worktop":
                notes.append(_tr("{0} over the whole row: see the drawing set {1}").format(name, ws.Label))
            continue
        if carrier is obj:
            sheets = (row_sheets or {}).get(pid, [])
        else:
            try:
                sheets = _row_sheets(_sheet_plan(carrier)[0]).get(pid, [])
            except Exception:
                sheets = []
        length = " + ".join(f"{l:.0f}" for l, _n in sheets) or "?"
        nrs = ", ".join(str(n) for _l, n in sheets) or "?"
        if pid.startswith("end_panel_"):
            # the end panel of the worktop, drawn at the carrier
            notes.append(_tr("{0}: see {2} sheet {1}").format(name, nrs, carrier.Label))
        elif carrier is obj:
            notes.append(_tr("{0} over the whole row: {1} mm, see sheet {2}").format(name, length, nrs))
        else:
            notes.append(_tr("{0} over the whole row: {1} mm, see {3} sheet {2}").format(
                name, length, nrs, carrier.Label))
    return notes


def _merge_bands(panels):
    """Edge band strips grown into their part: the overview draws a part with
    one outline at its finished size (user 2026-12-30: the 2 mm plinth band
    as its own rectangle read as a thick line); the band itself only shows on
    the part sheet. A strip stays on its own if its part is not a plain box
    (sloped outline) or nothing of the same part touches it."""
    tol = 0.05

    def touch(a, b):
        return all(a[2 * k] <= b[2 * k + 1] + tol and b[2 * k] <= a[2 * k + 1] + tol
                   for k in range(3))

    out, strips = [], []
    for p in panels:
        (strips if p["type"] in ("lipping", "door_lipping") and p["box"] else out).append(p)
    for q in strips:
        host = next((p for p in out if p["box"] and p["part_id"] == q["part_id"]
                     and p["type"] not in ("lipping", "door_lipping")
                     and not _points_3d(p.get("entry") or {})
                     and touch(p["box"], q["box"])), None)
        if host is None:
            out.append(q)
            continue
        a, b = host["box"], q["box"]
        host["box"] = tuple(min(a[k], b[k]) if k % 2 == 0 else max(a[k], b[k]) for k in range(6))
    return out


def _overview_svg(obj, panels, out_dir, lbl, sheet_nr, sheet_total, n_types, row_sheets=None):
    panels, row_names = _row_share(obj, panels)
    panels, worktop_names = _worktop_share(obj, panels)
    row_names.update(worktop_names)
    panels = _merge_bands([dict(p) for p in panels])
    with_box = [p for p in panels if p["box"]]
    if not with_box:
        FreeCAD.Console.PrintWarning(
            _tr("[CabinetSVG] {0}: no part carries frame dimensions (recompute the cabinet), overview skipped.").format(obj.Label) + "\n"
            )
        return None

    bounds = {}
    for view in _VIEWS:
        us, vs = [], []
        for p in with_box:
            u0, u1, v0, v1 = _rect_in_view(p["box"], view)
            us += [u0, u1]
            vs += [v0, v1]
        bounds[view] = (min(us), max(us), min(vs), max(vs))

    fu0, fu1, fv0, fv1 = bounds["front"]
    su0, su1, _, _ = bounds["side"]
    W = fu1 - fu0
    H = fv1 - fv0
    D = su1 - su0
    if W <= 0 or H <= 0 or D <= 0:
        FreeCAD.Console.PrintWarning(_tr("[CabinetSVG] {0}: degenerate outer dimensions.").format(obj.Label) + "\n")
        return None

    page_w, page_h, s = _choose_page3(W, H, D)
    fw, fh = W * s, H * s
    sw = D * s
    tw, th = W * s, D * s

    # the three views in the middle of the free field (user 2026-12-30: the
    # other sheets sit nicely in the middle, this one stuck bottom left)
    free_w = page_w - _MARGIN_L - _MARGIN_R
    free_h = page_h - _MARGIN_T - _MARGIN_B
    dx = max(0.0, (free_w - (_DIM_L + fw + _GAP_X + sw)) / 2.0)
    dy = max(0.0, (free_h - (th + _GAP + fh)) / 2.0)
    x_top = _MARGIN_L + dx + _DIM_L + tw / 2
    y_top = _MARGIN_B + dy + th / 2
    x_front = _MARGIN_L + dx + _DIM_L + fw / 2
    y_front = _MARGIN_B + dy + th + _GAP + fh / 2
    x_side = _MARGIN_L + dx + _DIM_L + fw + _GAP_X + sw / 2
    y_side = y_front

    page = SvgPage(page_w, page_h, title=_tr("Cabinet overview – {0}").format(obj.Label))
    page.sheet_frame()
    views = {
        "front": page.view(x_front, y_front, s),
        "side": page.view(x_side, y_side, s),
        "top":  page.view(x_top, y_top, s),
    }

    # Three line styles: silhouette thick (cls="cut"), parts in the front
    # layer thin solid (cls="detail"), set back/hidden parts thin dashed
    # (cls="hidden"). No real HLR: classified purely by the depth of the
    # frontmost part face (_depth_key); for a rectangular cabinet that reads
    # right (front edges + bottoms solid, back panel + parts lying deeper/lower
    # dashed).
    for view in _VIEWS:
        bu0, bu1, bv0, bv1 = bounds[view]
        uc, vc = (bu0 + bu1) / 2, (bv0 + bv1) / 2
        v = views[view]
        frontmost = min(_depth_key(p["box"], view) for p in with_box)
        rects = [(_rect_in_view(p["box"], view), _depth_key(p["box"], view))
                 for p in with_box]
        outlines = []
        for i, p in enumerate(with_box):
            u0, u1, w0, w1 = _rect_in_view(p["box"], view)
            depth = _depth_key(p["box"], view)
            # Visible also if not all of it is covered (user 2026-11-11: fronts
            # from above; the door in the view from the left is free at the top,
            # where the Englisch drawer lies inside)
            before = [r for r, t in rects if t < depth - 0.5]
            free = _partly_free((u0, u1, w0, w1), before)
            in_foreground = free or (depth - frontmost <= _DEPTH_TOL)
            if view == "top" and p["type"] == "plinth":
                # from above the plinth lies under the cabinet (user
                # 2026-11-27): dashed, also where some of it is free
                in_foreground = False
            pts = _points_3d(p["entry"]) if p.get("entry") else None
            outline = _outline_in_view(pts, view) if pts else None
            if outline:
                # not rectangular / sloped (roof slope): real outline
                outlines.append(outline)
                v.polyline([(x - uc, y - vc) for x, y in outline + outline[:1]],
                           cls="detail" if in_foreground else "hidden",
                           id=f"{lbl}::{view}::{_slug(p['part_id'])}::{i}")
            else:
                v.rect(u0 - uc, w0 - vc, u1 - u0, w1 - w0,
                       cls="detail" if in_foreground else "hidden",
                       id=f"{lbl}::{view}::{_slug(p['part_id'])}::{i}")
        # Silhouette (thick): the union of all parts, also for rectangular
        # ones (user 2026-12-30: a plinth reaching into the corner drew a full
        # height line where above it nothing stands)
        polys = list(outlines)
        for p in with_box:
            if _points_3d(p.get("entry") or {}):
                continue
            u0, u1, w0, w1 = _rect_in_view(p["box"], view)
            polys.append([(u0, w0), (u1, w0), (u1, w1), (u0, w1)])
        # Union of all parts (user 2026-11-15: the hull ran over the filler
        # instead of following the step to the slope)
        pieces = _union(polys) if polys else None
        if not pieces:
            v.rect(bu0 - uc, bv0 - vc, bu1 - bu0, bv1 - bv0, cls="cut",
                   id=f"{lbl}::{view}::silhouette")
        for n_, h in enumerate(pieces or []):
            v.polyline([(x - uc, y - vc) for x, y in h + h[:1]], cls="cut",
                       id=f"{lbl}::{view}::silhouette" + (f"::{n_}" if n_ else ""))

    d1 = 8.0
    # clear sizes of the compartments as chains (user 2026-12-14, a): the
    # outer chains next to the cabinet, the overall size one row further out
    uc, vc = (fu0 + fu1) / 2, (fv0 + fv1) / 2
    chains = _compartment_chains(obj, views["front"], uc, vc, fu0, fu1, fv0, fv1, lbl,
                                  with_box)
    d_out = 18.0 if chains else d1
    views["front"].dim_x(-W / 2, W / 2, -H / 2, W, -d_out, id=f"{lbl}::dim::width")
    views["front"].dim_y(-H / 2, H / 2, -W / 2, H, -d_out, id=f"{lbl}::dim::height")
    views["side"].dim_x(-D / 2, D / 2, -H / 2, D, -d1, id=f"{lbl}::dim::depth")
    views["top"].dim_x(-W / 2, W / 2, -D / 2, W, -d1, id=f"{lbl}::dim::width-top")
    views["top"].dim_y(-D / 2, D / 2, W / 2, D, d1, id=f"{lbl}::dim::depth-top")

    # Count fronts separately (user 2026-11-15: "4 door(s)" for one door and
    # three drawer fronts); doors = the ones with a hinge side (hinges)
    front_ids = {p["part_id"] for p in panels if p["type"] == "door"}
    n_door = len({p["part_id"] for p in panels if p["type"] == "door" and p.get("din")})
    n_sk = len(front_ids) - n_door
    parts_txt = ([_tr("1 door") if n_door == 1 else _tr("{0} doors").format(n_door)] if n_door else []) + \
        ([_tr("1 drawer front") if n_sk == 1 else _tr("{0} drawer fronts").format(n_sk)] if n_sk else [])
    door_info = ", ".join(parts_txt) if parts_txt else _tr("None")
    cabinet_thickness = float(getattr(obj, "CabinetThickness", 0.0))

    # Caption below ALL dimension chains: the lowest is the top view width at
    # ~ _MARGIN_B - d1, the dimension figure sits just above it. So start below.
    max_w = page_w - _MARGIN_L - _MARGIN_R
    page.text_block(
        _MARGIN_L, _MARGIN_B - d1 - 6.0,
        _tr("Outer contour W×H×D {0:.0f}×{1:.0f}×{2:.0f} mm (incl. plinth/feet & fronts)  |  cabinet net "
            "{3:.0f}×{4:.0f}×{5:.0f} mm  |  cabinet thickness {6:.0f} mm  |  plinth: {7}  |  fronts: {8}  |  {9} "
            "part types").format(W, H, D, float(obj.Width), float(obj.Height), float(obj.Depth), cabinet_thickness, choices.label(choices.PLINTH_KIND, getattr(obj, "PlinthKind", "–")), door_info, n_types)
        + "".join("  |  " + n_ for n_ in _row_notes(obj, row_names, row_sheets)),
        max_w, size=2.6, id=f"{lbl}::info")
    workshop_title_block(page, obj.Label, _tr("Cabinet overview"), s, sheet_nr,
                          sheet_total, page_w=page_w)

    # File name <cabinet>_<sheet>_<content>.svg, sorted in sheet order (D75)
    path = os.path.join(out_dir, _tr("{0}_{1:02d}_overview.svg").format(lbl, sheet_nr))
    page.save(path)
    FreeCAD.Console.PrintMessage(
        _tr("[CabinetSVG] '{0}' created  |  scale {1}").format(path, scale_str(s)) + "\n")
    return path


# ── Einzelteile ─────────────────────────────────────────────────────────────

def _name(g):
    """Name of a part, for doors with the hinge side ("Door DIN L")."""
    return f"{g['label']} {g['din']}" if g.get("din") else g["label"]


def _part_groups(panels):
    """Bundle equal boards (label + dimensions + form) into one single part
    page. Lipping strips are already out via _NOT_PART.
    Order: cabinet parts before doors, each by area descending."""
    groups = {}
    for p in panels:
        # different scribe = different cut list part (D444)
        at = tuple(sorted(((p.get("entry") or {}).get("scribe_edges") or {}).items()))
        key = (p["label"], round(p["l"], 1), round(p["b"], 1),
               round(p["d"], 1), p["shape"], p.get("din"), at)
        g = groups.get(key)
        if g is None:
            groups[key] = g = dict(p, count=0)
        g["count"] += 1
    return sorted(groups.values(),
                  key=lambda g: (g["type"] == "door", -(g["l"] * g["b"]),
                                 g["label"]))


# front/back run along l (horizontal in the part drawing), top/bottom
# along b (vertical). Which of the two edges on the same axis lies on top
# or on the left is a display convention until bounds carry a real
# rotation (phase 6).
def _band_thickness(edges, name):
    e = edges.get(name) or {}
    try:
        return float(e.get("thickness", 0) or 0) if e.get("active") else 0.0
    except (ValueError, TypeError):
        return 0.0


def _band_distance(v, thickness):
    """Position of the band line inside the outline: the real band thickness,
    but at least 0.6 mm on the sheet, otherwise it disappears in the outline."""
    return max(thickness, 0.6 / max(v.scale, 1e-6))


def _edges_short(entries, n_edges=4):
    """Edge band for the title block cell (user 2026-12-25: the long text ran
    out of the field): all edges the same band -> '4× 2 mm ABS', some edges
    with the same band -> 'vorne, oben 2 mm ABS', otherwise the full list."""
    if not entries:
        return ""
    bands = {b for _n, b in entries}
    if len(bands) > 1 or len(entries) == 1:
        return ", ".join(f"{n} {b}" for n, b in entries)
    band = bands.pop()
    if len(entries) == n_edges:
        return f"{len(entries)}× {band}"
    return ", ".join(n for n, _b in entries) + f" {band}"


def _edges_list(v, hw, hh, edges, lbl, slug, names=None, draw=True):
    """Active edge band edges as a thin line INSIDE the outline: the part is
    drawn at its finished size, the band lies inside it (user
    2026-11-11: "edgeband should always only be a thin line").
    names: display name per position (upright fronts: left/right/top/bottom).
    Returns: [(position name, band)], e.g. [('vorne', '2 mm ABS')]."""
    texts = []
    for name in ("front", "back", "top", "bottom"):
        e = edges.get(name) or {}
        if not e.get("active"):
            continue
        thickness = _band_thickness(edges, name)
        t = _band_distance(v, thickness)
        (x1, y1), (x2, y2) = {
            "front":  ((-hw, -hh + t), (hw, -hh + t)),
            "back": ((-hw, hh - t), (hw, hh - t)),
            "top":   ((hw - t, -hh), (hw - t, hh)),
            "bottom":  ((-hw + t, -hh), (-hw + t, hh)),
        }[name]
        if draw:
            v.line(x1, y1, x2, y2, cls="dim", id=f"{lbl}::{slug}::edge::{name}")
        mat = (e.get("material") or "").split("::")[-1]
        # upright fronts: the position key is mapped first, then translated
        # (2026-12-25: the mapped key was printed in English on German sheets)
        name = (names or {}).get(name) or name
        name = choices.SIDE_NAMES.get(name, name)
        texts.append((name, f"{thickness:g} mm{(' ' + mat) if mat else ''}".strip()))
    return texts


# Fronts and doors stand upright on the sheet (user 2026-11-10, D81:
# "easier to read"): width across, height up, seen from outside (D82,
# unlike the cabinet parts, D68): left stays left, the cup holes on the
# inner face are hidden. The parts contract has l = height,
# b = width, edge front/back = left/right edge.
# Edge of the part -> position in the picture, position in the picture -> display name:
_UPRIGHT_LOCATION = {"front": "bottom", "back": "top", "top": "back", "bottom": "front"}
_UPRIGHT_NAMES = {"bottom": "left", "top": "right", "back": "top", "front": "bottom"}


def _upright(feats):
    """Features of a front part for the upright picture of the outer face:
    swap u and v; what comes from the inner face is hidden."""
    out = []
    for f in feats:
        f = dict(f)
        k = f.get("kind")
        if k in ("hole", "slot"):
            f["u"], f["v"] = f["v"], f["u"]
            if k == "slot":
                f["length_u"], f["length_v"] = f["length_v"], f["length_u"]
            f["from"] = {"outer": "inner", "through": "through"}.get(f.get("from"), "outer")
        elif k in ("groove", "rebate"):
            u0, v0, w, h = f["rect"]
            f["rect"] = (v0, u0, h, w)
            f["edge"] = _UPRIGHT_LOCATION.get(f.get("edge"), f.get("edge"))
        else:
            continue        # fronts have no edge/finger joint features
        out.append(f)
    return out


def _centre_lines(v, u, w, au, aw):
    """Centre lines through a hole/groove (DIN ISO 128): from 2.5 mm on the
    sheet dash-dot 1 mm beyond the edge, below that only a short thin cross
    (user 2026-11-10: centre lines too big for small holes)."""
    s = max(v.scale, 1e-6)
    large = min(au, aw) * s >= 2.5
    ue = (1.0 if large else 0.6) / s
    cls = "center" if large else "dim"
    v.line(u - au / 2 - ue, w, u + au / 2 + ue, w, cls=cls)
    v.line(u, w - aw / 2 - ue, u, w + aw / 2 + ue, cls=cls)


def _hidden(v, width, height):
    """Line style for hidden edges: short dashes if the detail is smaller
    than 4 mm on the sheet (otherwise it looks solid; user 2026-11-11:
    dowel "a bit shorter so it's possible to see it's a dash")."""
    return "hidden-fein" if min(width, height) * v.scale < 4.0 else "hidden"


def _codes_assign(variants):
    """{(type, size, t_location): "S1"}: fixed letter per type (catalog),
    number per size and position in the board (D89). Order: catalog type,
    catalog size, position."""
    def key(k):
        typ, size, t = k
        base = str(size).split("+")[0]           # "+8x40" = with dowel
        list_ = connector_catalog.TYPES_LIST
        gr = connector_catalog.sizes(typ)
        return (list_.index(typ) if typ in list_ else len(list_),
                gr.index(base) if base in gr else len(gr), str(size), t or 0.0)
    codes, counter = {}, {}
    for k in sorted(variants, key=key):
        b = connector_catalog.short_code(k[0])
        counter[b] = counter.get(b, 0) + 1
        codes[k] = f"{b}{counter[b]}"
    return codes


def _letters_project(obj):
    """Letters for all connector variants in the document (all cabinets),
    so the same connector has the same name on every sheet (D89)."""
    variants = set()
    for o in getattr(obj.Document, "Objects", []) or [obj]:
        if not (hasattr(o, "BuildList") and hasattr(o, "Proxy")
                and type(o.Proxy).__name__ == "CabinetFeature"):
            continue
        try:
            variants |= part_features.connector_variants(o)
        except Exception:
            pass
    return _codes_assign(variants)


# Layers of the drawing in the browser (D480): key, tick box text
PLANES = (("connectors", _tr("Connectors")), ("hinge_list", _tr("Hinges")), ("runners", _tr("Runners")),
          ("shelf_supports", _tr("Shelf supports")), ("cut_outs", _tr("Cut-outs")),
          ("own_dims", _tr("Own dimensions")))


def layer_from(f):
    """Layer of a feature (D480), None = always visible (groove, rebate,
    finger joints)."""
    kind, role = f.get("kind"), f.get("role")
    if kind == "hole_row" or role == "shelf_supports":
        return "shelf_supports"
    if kind == "cut_out":
        return "cut_outs"
    if kind == "own_dim":
        return "own_dims"
    if role in ("connectors", "ap_connector", "glue", "screw"):
        return "connectors"
    if role in ("cup", "cup_dowel", "cross_plate"):
        return "hinge_list"
    if role == "runner":
        return "runners"
    return None


def _layer(v, f=None, name=None):
    """Set the layer for the following elements of the view (f or name)."""
    v.page.set_layer(layer_from(f) if f is not None else name)


def _is_connector(f):
    return f.get("role") == "connectors" and f.get("kind") in ("hole", "slot", "edge")


def _code(f, codes):
    """Letter of the variant; if it is missing (feature without a project
    entry), it gets the next free number."""
    k = (f.get("type"), connector_catalog.variant_size(f.get("size", ""), f.get("dowel", "")),
         f.get("t_location"))
    if k not in codes:
        b = connector_catalog.short_code(k[0])
        n = sum(1 for c in codes.values() if re.fullmatch(rf"{b}\d+", c))
        codes[k] = f"{b}{n + 1}"
    return codes[k]


def _dim_text(f):
    if f["kind"] == "hole":
        dim = f"Ø{f['d']:g} × {f['depth']:g}"
    elif f["kind"] == "slot":
        dim = _tr("{0:g} × {1:g}, D {2:g}").format(f["length_u"], f["length_v"], f["depth"])
    elif f.get("round"):
        dim = _tr("Edge Ø{0:g} × {1:g}").format(f["width_w"], f["depth"])
    else:
        dim = _tr("Edge {0:g} × {1:g}, D {2:g}").format(f["width_w"], f["length_v"], f["depth"])
    if f.get("from") == "through":
        dim = dim.split(" × ")[0] + _tr(" through")
    elif f.get("from") == "outer":
        dim += _tr(", from outside")
    return (_tr("Screw ") if f.get("screw") else "") + dim


def connector_kinds(feats):
    """Connector features per letter (f["code"], see _part_svg):
    [(letter, text, [features])], text = connector and its machinings on
    this part with count."""
    per = {}
    for f in feats:
        if _is_connector(f) and f.get("code"):
            per.setdefault(f["code"], []).append(f)
    out = []
    for code in sorted(per, key=lambda c: (c[0], int(c[1:]) if c[1:].isdigit() else 0)):
        fs = per[code]
        dims = {}
        for f in fs:
            m = _dim_text(f)
            dims[m] = dims.get(m, 0) + 1
        name = f"{connector_catalog.label(fs[0].get('type', ''))} {fs[0].get('size', '')}".strip()
        if fs[0].get("dowel"):
            name += _tr(" + dowel {0}").format(fs[0]["dowel"])
        out.append((code, f"{name}: " + ", ".join(f"{n}× {m}" for m, n in dims.items()), fs))
    return out


def _finger_joints_margin(hw, hh, end, depth, ranges):
    """Points of the outline at one part end from bottom to top, with the
    finger joint cut-outs (ranges in v, sorted)."""
    outer = hw if end > 0 else -hw
    inner = outer - end * depth
    pts, v_ = [], -hh
    for v0, v1 in ranges:
        v0, v1 = max(v0, -hh), min(v1, hh)
        if v0 > v_ + 1e-6:
            pts += [(outer, v_), (outer, v0)]
        pts += [(inner, v0), (inner, v1)]
        v_ = v1
    if v_ < hh - 1e-6:
        pts += [(outer, v_), (outer, hh)]
    return pts


def _contour_with_finger_joints(v, hw, hh, finger_joints, lbl, page_lbl):
    """Outer outline with finger joint cut-outs at the ends, plus per end the
    position of all finger joints as an ordinate dimension chain and the
    cut-out depth (user 2026-11-10: all dimensions as dimension lines)."""
    per_end = {f["end"]: f for f in finger_joints}
    edges = {}
    for end in (-1, 1):
        f = per_end.get(end)
        edges[end] = (_finger_joints_margin(hw, hh, end, f["depth"], f["ranges"]) if f
                         else [(end * hw, -hh), (end * hw, hh)])
    pts = edges[1] + list(reversed(edges[-1]))
    pts.append(pts[0])
    k = 0
    for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
        if abs(x1 - x2) < 1e-6 and abs(y1 - y2) < 1e-6:
            continue
        v.line(x1, y1, x2, y2, cls="cut", id=f"{lbl}::{page_lbl}::contour::{k}")
        k += 1
    for end, f in sorted(per_end.items()):
        outer = end * hw
        inner = outer - end * f["depth"]
        limits = sorted({round(w, 2) for b_ in f["ranges"] for w in b_} | {-hh, hh})
        limits = [w for w in limits if -hh - 1e-6 <= w <= hh + 1e-6]
        v.dim_running(limits, outer, 18.0 * end, null_circle=True, rotated=True,
                      shift=True, id_prefix=f"{lbl}::{page_lbl}::finger_joints::{end}")
        v.dim_x(min(inner, outer), max(inner, outer), hh, f["depth"], 8.0,
                label=f"{f['depth']:g}", id=f"{lbl}::{page_lbl}::finger_joints::{end}::depth")


# ── Connector shapes (user 2026-11-11: "the shape ... so one can see right
# away which connector it is without looking at the table") ───────────────
_ARC_TYPES = ("biscuit", "clamex_p")   # groove with the disc cutter


def _segment(length, depth, n=24):
    """Circle segment of a disc cutter groove: [(s, d)], s along the chord
    (-length/2..length/2) at the surface, d depth into the board.
    Radius from chord and depth (Lamello 20: 65.7 / 12.3 -> R 50)."""
    if depth <= 0 or length <= 0:
        return [(-length / 2, 0.0), (length / 2, 0.0)]
    r = (length * length / 4 + depth * depth) / (2 * depth)
    out = []
    for i in range(n + 1):
        s_ = -length / 2 + length * i / n
        out.append((s_, max(0.0, math.sqrt(max(r * r - s_ * s_, 0.0)) - (r - depth))))
    return out


def _stadium(cu, cv, width, length, n=10):
    """Outline of a slot with round ends (Domino), long along v."""
    r = min(width, length) / 2
    straight = max(length / 2 - r, 0.0)
    pts = []
    for end in (1, -1):
        mv = cv + end * straight
        for i in range(n + 1):
            a = math.pi * i / n
            pts.append((cu + end * r * math.cos(a), mv + end * r * math.sin(a)))
    pts.append(pts[0])
    return pts


def _rounded(u0, v0, w, h, r, n=8, corners=None):
    """Outline of a rectangle with round corners (radius r). corners: round
    per corner (u min v min, u max v min, u max v max, u min v max),
    missing = all; a square corner is a point (notch at the board edge)."""
    round_ = list(corners) if corners else [True] * 4
    pts = []
    for (cu, cv, a0), is_round, (eu, ev) in zip(
            ((u0 + w - r, v0 + r, -90), (u0 + w - r, v0 + h - r, 0),
             (u0 + r, v0 + h - r, 90), (u0 + r, v0 + r, 180)),
            (round_[1], round_[2], round_[3], round_[0]),
            ((u0 + w, v0), (u0 + w, v0 + h), (u0, v0 + h), (u0, v0))):
        if not is_round:
            pts.append((eu, ev))
            continue
        for i in range(n + 1):
            a = math.radians(a0 + 90.0 * i / n)
            pts.append((cu + r * math.cos(a), cv + r * math.sin(a)))
    pts.append(pts[0])
    return pts


def _cut_out_draw(v, f, i, hw, hh, lbl, page_lbl):
    """Cut-out (user 2026-11-13) on the face: outline, distance to the
    nearest edge per direction, size (Ø or width x height, radius).
    Returns: text for the footer."""
    import cut_out
    u0, v0, w, h = f["rect"]
    pid = f"{lbl}::{page_lbl}::feat::cut_out::{i}"
    cls = "cut" if f.get("through") else "detail"
    if f["shape"] == "round":
        cu, cv, d = u0 + w / 2.0, v0 + h / 2.0, w
        v.circle(cu, cv, d / 2.0, cls=cls, id=pid)
        _centre_lines(v, cu, cv, d, d)
        _round_place(v, cu, cv, d, hw, hh, pid)
        # Ø on the side away from the location dimensions
        v.text(cu, cv - d / 2.0 - 6.0 / v.scale, f"Ø{d:g}", size=2.6, cls="dim-text",
               id=f"{pid}::size")
        return cut_out.text(f)
    elif f["shape"] == "rect_rounded" and f.get("radius"):
        v.polyline(_rounded(u0, v0, w, h, f["radius"], corners=f.get("corners")), cls=cls, id=pid)
    else:
        v.rect(u0, v0, w, h, cls=cls, id=pid)
    # Position from the nearest edge, one per axis
    if u0 + hw <= hw - (u0 + w):
        v.dim_x(-hw, u0, v0 + h, u0 + hw, 6.0, label=f"{round(u0 + hw, 1):g}", id=f"{pid}::location_u")
    else:
        v.dim_x(u0 + w, hw, v0 + h, hw - u0 - w, 6.0, label=f"{round(hw - u0 - w, 1):g}",
                id=f"{pid}::location_u")
    if v0 + hh <= hh - (v0 + h):
        v.dim_y(-hh, v0, u0 + w, v0 + hh, 6.0, label=f"{round(v0 + hh, 1):g}", id=f"{pid}::location_v")
    else:
        v.dim_y(v0 + h, hh, u0 + w, hh - v0 - h, 6.0, label=f"{round(hh - v0 - h, 1):g}",
                id=f"{pid}::location_v")
    # Size
    v.dim_x(u0, u0 + w, v0, w, -6.0, label=f"{w:g}", id=f"{pid}::width")
    v.dim_y(v0, v0 + h, u0, h, -6.0, label=f"{h:g}", id=f"{pid}::height")
    if f.get("radius"):
        v.text(u0 + w / 2.0, v0 + h / 2.0, f"R {f['radius']:g}", size=2.6, cls="dim-text",
               id=f"{pid}::radius")
    return cut_out.text(f)


def _round_place(v, cu, cv, d, hw, hh, pid):
    """Round cut-out: distance from the nearest edge to the centre, one per
    axis (user 2026-12-25)."""
    off = d / 2.0
    if cu + hw <= hw - cu:
        v.dim_x(-hw, cu, cv + off, cu + hw, 6.0, label=f"{round(cu + hw, 1):g}", id=f"{pid}::location_u")
    else:
        v.dim_x(cu, hw, cv + off, hw - cu, 6.0, label=f"{round(hw - cu, 1):g}", id=f"{pid}::location_u")
    if cv + hh <= hh - cv:
        v.dim_y(-hh, cv, cu + off, cv + hh, 6.0, label=f"{round(cv + hh, 1):g}", id=f"{pid}::location_v")
    else:
        v.dim_y(cv, hh, cu + off, hh - cv, 6.0, label=f"{round(hh - cv, 1):g}", id=f"{pid}::location_v")


def _hole_size_label(v, f, i, holes, lbl, page_lbl, labelled):
    """"Ø35 × 13.5" at the hole, as round cut-outs carry "Ø{w}" (user
    2026-12-25: the hinge drawing had no diameter). One label per group of
    equal holes (role, Ø, depth): the first one is enough. Connectors have
    their own legend."""
    role = f.get("role", "hole")
    if role == "connectors" or not f.get("depth") or not f.get("d"):
        return
    key = (role, round(float(f["d"]), 1), round(float(f["depth"]), 1), f.get("from"))
    if key in labelled:
        return
    labelled.add(key)
    # Page direction: side views are rotated (_RotateView), the text stays
    # horizontal. Beside the hole towards the middle of the view, else above
    # or below it: the first place where the text lies on no other hole
    # (runner holes 32 apart, mounting plate pairs).
    t = getattr(v, "_t", None) or (lambda a, b: (a, b))
    x, y = t(f["u"], f["v"])
    base = getattr(v, "_basis", v)
    s_ = f"Ø{f['d']:g} × {f['depth']:g}"
    k = 1.0 / v.scale
    tw, th = len(s_) * 2.6 * 0.55 * k, 2.6 * k     # text box in model mm
    r = float(f["d"]) / 2.0
    side = 1.0 if x <= 0 else -1.0
    gap = r + 2.5 * k
    places = [(x + side * gap, y - 0.9 * k, "start" if side > 0 else "end"),
              (x, y + gap, "middle"), (x, y - gap - th, "middle")]
    others = [(t(h["u"], h["v"]), float(h.get("d") or 5.0) / 2.0) for h in holes
              if h is not f]

    def free(px, py, anchor):
        x0 = px if anchor == "start" else px - tw if anchor == "end" else px - tw / 2.0
        return not any(x0 - rr - k <= hx <= x0 + tw + rr + k and py - rr - k <= hy <= py + th + rr + k
                       for (hx, hy), rr in others)

    px, py, anchor = next((p_ for p_ in places if free(*p_)), places[0])
    base.text(px, py, s_, size=2.6, anchor=anchor, cls="dim-text",
              id=f"{lbl}::{page_lbl}::feat::hole::{i}::size")


def _circle_in_part(v, cu, cv, r, hw, hh, cls, id, **data):
    """Circle; if it sticks out beyond the outline (Cabineo hole 3.6 from the
    edge), only the part inside the board."""
    if abs(cu) + r <= hw + 1e-6 and abs(cv) + r <= hh + 1e-6:
        v.circle(cu, cv, r, cls=cls, id=id, **data)
        return
    runs, cur = [], []
    for i in range(73):
        a = 2 * math.pi * i / 72
        p = (cu + r * math.cos(a), cv + r * math.sin(a))
        if abs(p[0]) <= hw + 1e-6 and abs(p[1]) <= hh + 1e-6:
            cur.append(p)
        elif cur:
            runs.append(cur)
            cur = []
    if cur:
        if runs and runs[0][0] == (cu + r, cv):
            runs[0] = cur + runs[0]
        else:
            runs.append(cur)
    for k, run in enumerate(runs):
        if len(run) >= 2:
            v.polyline(run, cls=cls, id=id if k == 0 else f"{id}::{k}", **data)


def _cabineo_holes(feats, hw):
    """Cabineo pocket -> the 3 holes Ø15 it is drilled with (user
    2026-11-11: "its not a slot its 2-3 15mm holes"), centres from the
    edge the pocket is open to."""
    ta = connector_catalog.TYPES["cabineo"]["pocket"]
    out = []
    for f in feats:
        if not (f.get("kind") == "slot" and f.get("type") == "cabineo"):
            out.append(f)
            continue
        side = 1.0 if f["u"] >= 0 else -1.0
        middle = sorted(ta["holes"])[len(ta["holes"]) // 2]
        for start in ta["holes"]:
            # only the middle hole is dimensioned, the detail shows the others
            # (user 2026-11-11: "only do the middle one")
            out.append(dict(f, kind="hole", u=round(side * hw - side * start, 2),
                            d=ta["holes_d"], only_image=start != middle))
    return out


def _own_dim_draw(v, f, hw, hh, lbl, page_lbl):
    """Own dimension (D428): horizontal above the part, vertical to the right
    of it, each dimension one row further out (outside the chains)."""
    import custom_sizes
    r = f["direction"]
    a = custom_sizes.coordinate(f["a"], r, hw, hh)
    b = custom_sizes.coordinate(f["b"], r, hw, hh)
    lo, hi = min(a, b), max(a, b)
    value = round(hi - lo, 1)
    if value < 0.05:
        return
    distance = 26.0 + 7.0 * f.get("nr", 0)
    mid = f"{lbl}::{page_lbl}::feat::own_dim::{f.get('nr', 0)}"
    if r == "h":
        v.dim_x(lo, hi, hh, value, distance, label=f"{value:g}", id=mid)
    else:
        v.dim_y(lo, hi, hw, value, distance, label=f"{value:g}", id=mid)


def _chain_name(v, x, y, direction, text, id, occupied, size=2.5):
    """Name of a chain at its end. If it lies on a name already placed, it
    moves further out along the chain (D480: 'Auszug' and 'Kreuzplatte' or
    'S1 Ø2.5' and 'S1 Ø8' lay on top of each other).
    direction: model direction outwards; occupied: boxes (page mm)."""
    px, py = v._p(x, y)
    qx, qy = v._p(x + direction[0], y + direction[1])
    dx, dy = qx - px, qy - py
    n = math.hypot(dx, dy) or 1.0
    dx, dy = dx / n, dy / n
    width, height = 0.55 * size * len(text), size
    if abs(dx) > abs(dy):
        # beside a horizontal chain: a long name ("Topfband-Dübel") reached
        # back over the extension line, keep its near end 1.5 from the point
        shift = max(0.0, width / 2 - 4.5)
        px, py = px + dx * shift, py + dy * shift

    def box(cx, cy):
        return (cx - width / 2 - 0.4, cx + width / 2 + 0.4, cy - 0.3, cy + height)

    k = box(px, py)
    for _ in range(40):
        if not any(k[0] < b[1] and b[0] < k[1] and k[2] < b[3] and b[2] < k[3] for b in occupied):
            break
        step = height + 0.8 if abs(dy) >= abs(dx) else 1.5
        px, py = px + dx * step, py + dy * step
        k = box(px, py)
    occupied.append(k)
    v.page.text(px, py, text, size=size, anchor="middle", id=id)


def _dowel_pitch_dim(v, feats, lbl, page_lbl):
    """Hinge dowels (Sensys 8645i, TH 52 x 5,5): one dimension between the
    two dowels of the last cup, on the side of the door middle. Their
    distance from the hinge edge stays in the chain across the hinge edge;
    along the hinge edge they follow from the cup (26 each side), so that
    chain stays readable. Returns the axis along the hinge edge ("u"/"v"),
    None without dowels. Doors stand upright (_upright): the hinge edge
    runs along v."""
    dw = [f for f in feats if f.get("kind") == "hole" and f.get("role") == "cup_dowel"]
    if len(dw) < 2:
        return None
    # the pair: two dowels on one line across the hinge edge, nearest first
    ax = "v" if len({round(f["u"], 1) for f in dw}) == 1 else "u"
    other = "u" if ax == "v" else "v"
    dw.sort(key=lambda f: f[ax])
    # the last cup: at the first one stand the Ø × depth labels
    a, b = dw[-2], dw[-1]
    _layer(v, a)
    dist = round(b[ax] - a[ax], 1)
    # towards the door middle: away from the hinge edge
    off = 8.0 if a[other] < 0 else -8.0
    pid = f"{lbl}::{page_lbl}::feat::dowel-pitch"
    if ax == "u":
        v.dim_x(a["u"], b["u"], a["v"], dist, off, label=f"{dist:g}", id=pid, flip_small=True)
    else:
        # flip_small: on a tall door (small scale) the 52 does not fit between
        # the lines, then it stands beside the line, not on the door edge
        v.dim_y(a["v"], b["v"], a["u"], dist, off, label=f"{dist:g}", id=pid, flip_small=True)
    return ax


def _chain_key(f):
    """Group of a feature in the drill chains: one connector (letter) or
    hardware item at ONE neighbouring part, dowel and screw apart, one layer."""
    name = f.get("code") or _role_name(f.get("role", "hole"))
    # Runners: one group per hole pattern (drawers with a different front
    # hole, e.g. 31 and 35)
    neighbour = f.get("group") or str(f.get("kit") or "").split("#")[0]
    # Dowel and screw of a connector each in their own chain (user
    # 2026-11-16: the alternating figures 50/65 were unreadable)
    d_ = (round(float(f.get("d") or 0), 1) if f.get("kind") == "hole"
          else round(float(f.get("length_v") or 0), 1) if f.get("kind") == "edge"
          else 0.0)
    # only groups of the same layer share a chain (D480: hinges and
    # connectors on one line could not be hidden separately)
    return (name, neighbour, d_, layer_from(f))


def _chain_sides(parts, coord, default, axis):
    """{chain key: side} (user 2026-12-25: the chain at the edge nearest its
    holes, Lamello at the top end of a side no longer dimensioned from the
    bottom): +1/-1 if all features of the group lie in that half of the
    part (coord(f) = position across the chain), otherwise `default`.
    The same connector with the same figures at both ends (bottom: Cabineo
    left and right) keeps one chain on the default side."""
    per, along = {}, {}
    for f in parts:
        per.setdefault(_chain_key(f), []).append(coord(f))
        along.setdefault(_chain_key(f), set()).add(round(f[axis], 1))
    out = {k: (1 if all(c > 0.5 for c in cs) else -1 if all(c < -0.5 for c in cs) else default)
           for k, cs in per.items()}
    for k, sd in out.items():
        if sd != default and any(o != k and o[0] == k[0] and o[2:] == k[2:]
                                 and out[o] == -sd and along[o] == along[k] for o in out):
            out[k] = default
    return out


def _coord_u(hw):
    """Position along u of a chain feature (end grain holes: their end)."""
    return lambda f: f["u"] if "u" in f else f["end"] * hw


def _coord_v(hh):
    """Position along v of a chain feature (long edge: its edge)."""
    return lambda f: f["v"] if "v" in f else f["side_v"] * hh


def _top_used(feats):
    """Page mm above the part (v = +hh) taken by the hole row and groove
    dimensions; height chains at the back edge start beyond it."""
    used = 0.0
    for f in feats:
        if f.get("kind") in ("groove", "rebate") and f.get("edge") in ("top", "bottom"):
            used = max(used, 16.0 if f.get("distance", 0.0) > 0.5 else 8.0)
        elif f.get("kind") == "hole_row" and not f.get("without_dims") and f.get("u_positions"):
            used = max(used, 32.0 if f.get("from") == "outer" else 18.0)
    return used


def _hole_row_room(feats, hw):
    """Page mm above the part (v = +hh) the hole row chains reach: their
    distance plus the figures (user 2026-12-25: the chain at the back edge
    ran into the sheet frame)."""
    need = 0.0
    for f in feats:
        if f.get("kind") != "hole_row" or f.get("without_dims") or not f.get("u_positions"):
            continue
        dist = 32.0 if f.get("from") == "outer" else 18.0
        n = max(len(f"{u + hw:.0f}") for u in f["u_positions"])
        # figures across the chain (standing parts) or one text height
        need = max(need, dist + 2.0 + max(n * 2.6 * 0.55, 3.2) + 1.0)
    return need


def _features_draw(v, feats, hw, hh, lbl, page_lbl, right=False):
    """Groove/rebate as a real milling rectangle on the face + width/distance
    dimension; holes as a real Ø circle + datum dimension chain (depth from
    the front edge, height from the bottom edge). right: holes sit at the
    right edge (door DIN R), the dimensions then from there and to the
    right of the view. Returns: info text for the footer (the milling depth
    only appears here, it lies in the sheet depth in this view)."""
    texts = []
    names_occupied = []      # page boxes of the chain names
    labelled = set()         # hole groups that already carry their Ø × depth
    holes = [f for f in feats if f.get("kind") == "hole"]
    for i, f in enumerate(feats):
        kind = f.get("kind")
        _layer(v, f)
        if kind in ("groove", "rebate"):
            u0, w0, rw, rh = f["rect"]
            v.rect(u0, w0, rw, rh, cls="detail",
                   id=f"{lbl}::{page_lbl}::feat::{kind}::{i}")
            # Groove/rebate: only dimension lines, no text (user 2026-11-10); width,
            # depth and distance are in the end view, where the cross section can be
            # seen. If the groove runs across (top/bottom), the dimensions go here.
            edge = f.get("edge", "back")
            margin = f.get("margin", 0.0)
            if margin > 0.5:
                v.dim_x(-hw, u0, -hh, margin, -16.0, label=f"{margin:g}",
                        id=f"{lbl}::{page_lbl}::feat::{kind}::{i}::margin")
            if edge in ("top", "bottom"):
                width = f.get("width", 0.0)
                distance = f.get("distance", 0.0)
                v.dim_x(u0, u0 + rw, hh, width, 8.0, label=f"{width:g}",
                        id=f"{lbl}::{page_lbl}::feat::{kind}::{i}::width")
                if distance > 0.5:
                    a1, a2 = ((u0 + rw, hw) if edge == "top" else (-hw, u0))
                    v.dim_x(a1, a2, hh, distance, 16.0, label=f"{distance:g}",
                            id=f"{lbl}::{page_lbl}::feat::{kind}::{i}::distance")
        elif kind == "cut_out":
            texts.append(_cut_out_draw(v, f, i, hw, hh, lbl, page_lbl))
        elif kind == "own_dim":
            _own_dim_draw(v, f, hw, hh, lbl, page_lbl)
        elif kind == "hole":
            # drilled from the other face: hidden in this view
            d = f.get("d", 5.0)
            cls = _hidden(v, d, d) if f.get("from") == "outer" else "hole"
            _circle_in_part(v, f["u"], f["v"], d / 2.0, hw, hh, cls,
                           f"{lbl}::{page_lbl}::feat::hole::{i}",
                           role=f.get("role", ""), info=f.get("text", ""))
            _centre_lines(v, f["u"], f["v"], f.get("d", 5.0), f.get("d", 5.0))
            _hole_size_label(v, f, i, holes, lbl, page_lbl, labelled)
        elif kind == "slot":
            # groove for Lamello/Domino/Clamex, pocket for Cabineo (round N4)
            lu, lv = f["length_u"], f["length_v"]
            cls = _hidden(v, lu, lv) if f.get("from") == "outer" else "detail"
            if f.get("type") == "domino":
                v.polyline(_stadium(f["u"], f["v"], lu, lv), cls=cls,
                           id=f"{lbl}::{page_lbl}::feat::slot::{i}", info=f.get("text", ""))
            else:
                v.rect(f["u"] - lu / 2, f["v"] - lv / 2, lu, lv, cls=cls,
                       id=f"{lbl}::{page_lbl}::feat::slot::{i}", info=f.get("text", ""))
            _centre_lines(v, f["u"], f["v"], lu, lv)
        elif kind == "edge":
            # Hole/groove in the end grain: hidden in the front view,
            # `depth` into the part from the edge
            end_u = hw if f["end"] > 0 else -hw
            u0 = end_u - f["depth"] if f["end"] > 0 else end_u
            cls = _hidden(v, f["depth"], f["length_v"])
            if f.get("type") in _ARC_TYPES and not f.get("round"):
                # Disc cutter: circle segment from the edge into the board
                v.polyline([(end_u - f["end"] * d_, f["v"] + s_)
                            for s_, d_ in _segment(f["length_v"], f["depth"])], cls=cls,
                           id=f"{lbl}::{page_lbl}::feat::edge::{i}", info=f.get("text", ""))
            else:
                v.rect(u0, f["v"] - f["length_v"] / 2, f["depth"], f["length_v"], cls=cls,
                       id=f"{lbl}::{page_lbl}::feat::edge::{i}", info=f.get("text", ""))
        elif kind == "edge_v":
            # Groove/hole in the front/back edge (mitre at the kink in the
            # width, R6): hidden, depth into the part from the edge
            v_f = hh if f["side_v"] > 0 else -hh
            lu, t_ = f["length_u"], f["depth"]
            cls = _hidden(v, t_, lu)
            if f.get("type") in _ARC_TYPES and not f.get("round"):
                v.polyline([(f["u"] + s_, v_f - f["side_v"] * d_) for s_, d_ in _segment(lu, t_)],
                           cls=cls, id=f"{lbl}::{page_lbl}::feat::edge_v::{i}", info=f.get("text", ""))
            else:
                v0 = v_f - t_ if f["side_v"] > 0 else v_f
                v.rect(f["u"] - lu / 2, v0, lu, t_, cls=cls,
                       id=f"{lbl}::{page_lbl}::feat::edge_v::{i}", info=f.get("text", ""))
            text_kv = _tr("{0}, {1:g} deep").format(f.get("text", ""), t_)
            if text_kv not in texts:
                texts.append(text_kv)
        elif kind == "glue":
            # Glue mark (D435, user 2026-11-26): three strokes across the joint,
            # short - long - short, centred on the joint
            # Size on paper: short 5 mm, long 8 mm, spacing 1.5 mm
            p_ = 1.0 / max(v.scale, 1e-6)
            cls = "detail" if f.get("from", "inner") != "outer" else "hidden"
            for k_, (dv, half) in enumerate(((-1.5, 2.5), (0.0, 4.0), (1.5, 2.5))):
                dv, half = dv * p_, half * p_
                if f.get("side") == "edge_v":
                    # Joint at the front/back edge (R6): strokes vertical
                    v_f = hh if f["side_v"] > 0 else -hh
                    pts = [(f["u"] + dv, v_f - half), (f["u"] + dv, v_f + half)]
                else:
                    u_f = (hw if f["end"] > 0 else -hw) if f.get("side") == "edge" else f["u"]
                    pts = [(u_f - half, f["v"] + dv), (u_f + half, f["v"] + dv)]
                v.polyline(pts, cls=cls,
                           id=f"{lbl}::{page_lbl}::feat::glue::{i}::{k_}", info=f.get("text", ""))
            if _tr("Glued.") not in texts:
                texts.append(_tr("Glued."))
        elif kind == "hole_row":
            us = sorted(f.get("u_positions", []))
            vs = f.get("v_values", [])
            # Divider side (D135): the row of the other face hidden,
            # its own dimension chain further out
            back = f.get("from") == "outer"
            d_ = f.get("d", 5.0)
            cls = _hidden(v, d_, d_) if back else "hole"
            to = "-a" if back else ""
            # Chain at the back edge (D480: at the front stand the chains of the
            # hinges, pull-outs and connectors, a chain of its own for the hinges
            # lay on top of them; at the back there is room and the back row is
            # there). Different heights on the other face: further out; same
            # ones: no second chain
            dist = 32.0 if back else 18.0
            if f.get("without_dims"):
                us_dims = []
            else:
                us_dims = us
            for k, u_ in enumerate(us):
                for vv in vs:
                    v.circle(u_, vv, d_ / 2.0, cls=cls,
                             id=f"{lbl}::{page_lbl}::feat::hole_row{to}::{k}",
                             role="shelf_supports")
            edge = hh
            if len(us_dims) >= 2:
                v.dim_running_x([-hw] + us_dims, edge, dist, null_circle=True,
                                id_prefix=f"{lbl}::{page_lbl}::feat::hole_row{to}-h")
            elif us_dims:
                v.dim_x(-hw, us_dims[0], edge, us_dims[0] + hw, dist,
                        label=f"{round(us_dims[0] + hw, 1):g}",
                        id=f"{lbl}::{page_lbl}::feat::hole_row{to}-h")
            texts.append(f.get("text", _tr("Shelf supports")))

    dowel_axis = _dowel_pitch_dim(v, feats, lbl, page_lbl)
    _layer(v)
    drill = [f for f in feats if f.get("kind") in ("hole", "slot")]
    # Long edge (R6): only the position along u goes into the chain
    along = [f for f in feats if f.get("kind") == "edge_v"]
    if drill or along or any(f.get("kind") == "edge" for f in feats):
        # ALL position dimensions in the main picture (user 2026-11-10: "how
        # should anyone produce that?"), including the screw next to the dowel
        # and the distance to the edge; figures that are too close switch to the
        # other side of the dimension line
        def unique(values):
            out = []
            for w_ in sorted(values):
                # unrounded: only the chain rounds the figure (otherwise 3.55
                # instead of 3.6 from an edge at x.x5, user 2026-11-11)
                if not out or w_ - out[-1] > 0.05:
                    out.append(w_)
            return out

        edges = [f for f in feats if f.get("kind") == "edge"]
        # One group per connector (letter) or hardware item. If figures of
        # different groups are too close, each group gets its own chain,
        # further out (user 2026-11-11: "too many measurements too close and
        # for different parts -> two measurement lines")
        def groups(axis, parts):
            """[(names, values)] per chain: groups go into the first chain where none
            of their figures lies too close to ANOTHER figure of a different group
            (equal values may share).
            One group = one connector (letter) at ONE neighbouring part: the same
            connector to the side and to the divider side often lies only 2 mm
            apart, the figures then lay on top of each other (user 2026-11-12);
            this way the second neighbour gets a chain of its own."""
            per = {}
            for f in parts:
                per.setdefault(_chain_key(f), []).append(f[axis])
            # Name with diameter if a connector has several
            dia = {}
            for (g, _n, d_, _e) in per:
                dia.setdefault(g, set()).add(d_)
            per = {((f"{g} Ø{d_:g}" if len(dia[g]) > 1 and d_ else g), n_ + f"#{d_:g}", e_): ws
                  for (g, n_, d_, e_), ws in per.items()}
            def near(values):
                # Neighbours in the chain whose figures touch
                return {(a_, b_) for a_, b_ in zip(values, values[1:])
                        if (b_ - a_) * v.scale < 4.0}

            chains = []
            for (g, _n, e_), ws in sorted(per.items(), key=lambda t: t[0][:2]):
                ws = unique(ws)
                for k_ in chains:
                    if k_[2] != e_:
                        continue
                    # together only if no NEW pair that is too close comes up
                    # (equal values share one figure)
                    if near(unique(k_[1] + ws)) <= near(k_[1]) | near(ws):
                        if g not in k_[0]:
                            k_[0].append(g)
                        k_[1][:] = unique(k_[1] + ws)
                        break
                else:
                    chains.append(([g], list(ws), e_))
            # if dowel and screw do end up in one chain (same heights),
            # the letter is enough
            for names, _ws, _e in chains:
                basis = []
                for n_ in names:
                    b_ = n_.split(" Ø")[0]
                    if b_ not in basis:
                        basis.append(b_)
                if len(basis) < len(names):
                    names[:] = basis
            return chains

        # Depth from the front edge (v = -hh) as an ordinate dimension chain
        # at the end of the part nearest the holes (user 2026-12-25), mixed
        # groups on the left (door DIN R: on the right).
        # A single value is not a chain: a normal dimension without the origin circle
        # (user 2026-11-11: cup 22 "only 1 measurement, so it is not a chain")
        # hinge dowels: not in the chain along the hinge edge (three figures
        # 26 apart lay on each other), the 52 at the last cup shows them
        parts_v = [b for b in drill if not (dowel_axis == "v" and b.get("role") == "cup_dowel")] + edges
        side_v = _chain_sides(parts_v, _coord_u(hw), 1 if right else -1, "v")
        sets_v = [(sd, groups("v", [f for f in parts_v if side_v[_chain_key(f)] == sd]))
                  for sd in (-1, 1)]

        def chains_distances(chains, off0, direction, running):
            """Offset per chain: the next one so far out that its figures do not
            touch those of the previous one (at least 8 mm; user 2026-11-13:
            runner and S1 too close). running(values, off, measure=True) measures
            how far the figures of a chain reach."""
            offs, before = [], None
            for _names, values, _e in chains:
                if len(values) > 1:
                    ext = running(values, off0) or {"away": 0.0, "forth": 0.0}
                else:
                    # a figure stands horizontally on the line: it also needs room to the
                    # previous chain (D480: a chain of its own for the mounting plate lay
                    # on the figures of the pull-out)
                    ext = {"away": 6.0, "forth": 4.0}
                if before is None:
                    off = off0
                else:
                    off = before[0] + direction * max(8.0, before[1]["away"] + ext["forth"] + 1.5)
                offs.append(off)
                before = (off, ext)
            return offs

        n_v = sum(len(c) for _sd, c in sets_v)
        k = 0
        for sd, chains_v in sets_v:
            x_chain, off_chain = (hw, 14.0) if sd > 0 else (-hw, -22.0)
            offs_v = chains_distances(
                chains_v, off_chain, float(sd),
                lambda ws, o: v.dim_running([-hh] + ws, x_chain, o, null_circle=True, rotated=True,
                                            shift=True, measure=True))
            for j, (names, vs, e_) in enumerate(chains_v):
                _layer(v, name=e_)
                off = offs_v[j]
                pre = f"{lbl}::{page_lbl}::feat::drill-depth" + (f"::k{k}" if n_v > 1 else "")
                k += 1
                if len(vs) == 1:
                    v.dim_y(-hh, vs[0], x_chain, vs[0] + hh, off,
                            label=f"{round(vs[0] + hh, 1):g}", id=f"{pre}::0")
                else:
                    v.dim_running([-hh] + vs, x_chain, off,
                                  null_circle=True, rotated=True, shift=True, id_prefix=pre)
                if n_v > 1:
                    # which connectors this chain dimensions: letters at the end
                    _chain_name(v, x_chain + off / v.scale, hh + 6.0 / v.scale, (0.0, 1.0),
                                " ".join(names), f"{pre}::name", names_occupied)
        # Height from the bottom edge (u = -hw) as a horizontal dimension chain
        # below the part length dimension chain, one per group if needed.
        # Connectors near the reference corner are dimensioned by _near_dims
        # directly at the spot; only those at the other end go into the chain
        # (user 2026-11-11: "i like it better close to the connector")
        parts_u = [b for b in drill if not b.get("only_image")
                   and not (dowel_axis == "u" and b.get("role") == "cup_dowel")
                   and not (b.get("code") and not right and b["u"] <= 0
                            and b["u"] + hw <= _NEAR_MAX)] + along
        # at the back edge only if all holes of the group lie in the back half
        # (user 2026-12-25), beyond the hole row
        side_u = _chain_sides(parts_u, _coord_v(hh), -1, "u")
        sets_u = [(sd, groups("u", [f for f in parts_u if side_u[_chain_key(f)] == sd]))
                  for sd in (-1, 1)]
        n_u = sum(len(c) for _sd, c in sets_u)
        k = 0
        for sd, chains_u in sets_u:
            y_chain = hh if sd > 0 else -hh
            off0 = max(14.0, _top_used(feats) + 10.0) if sd > 0 else -18.0
            offs_u = chains_distances(
                chains_u, off0, float(sd),
                lambda ws, o: v.dim_running_x(([hw] + ws[::-1]) if right else ([-hw] + ws), y_chain, o,
                                              null_circle=True, shift=True, measure=True))
            for j, (names, us, e_) in enumerate(chains_u):
                _layer(v, name=e_)
                off = offs_u[j]
                pre = f"{lbl}::{page_lbl}::feat::drill-height" + (f"::k{k}" if n_u > 1 else "")
                k += 1
                if len(us) == 1:
                    a, b = (us[0], hw) if right else (-hw, us[0])
                    v.dim_x(a, b, y_chain, b - a, off, label=f"{round(b - a, 1):g}", id=f"{pre}::0")
                else:
                    chain = [hw] + us[::-1] if right else [-hw] + us
                    v.dim_running_x(chain, y_chain, off, null_circle=True, shift=True, id_prefix=pre)
                if n_u > 1:
                    _chain_name(v, (-hw - 6.0 / v.scale) if not right else (hw + 6.0 / v.scale),
                                y_chain + (off - 1.0) / v.scale, (1.0 if right else -1.0, 0.0),
                                " ".join(names), f"{pre}::name", names_occupied)
        _layer(v)
        # Cup/mounting plate per role and diameter; connectors per kind (see
        # below). The figure counts HOLES, not hardware items (user
        # 2026-12-25: "4× Kreuzplatte" stood there for 2 plates)
        roles = {}
        for b in drill:
            r = b.get("role", "hole")
            if r == "connectors":
                continue
            name, det = _hole_name_detail(r, b.get("text", ""))
            d_ = b.get("d") if b.get("kind") == "hole" else None
            key = (r, name, round(float(d_), 1) if d_ else None)
            roles.setdefault(key, {"n": 0, "details": set()})
            roles[key]["n"] += 1
            if det:
                roles[key]["details"].add(det)
        for (r, name, d_), d in roles.items():
            det = ", ".join(sorted(d["details"]))
            if r == "hole":
                # "Bohrung Bohrung" would stand twice
                t_ = (_tr("{0}× hole Ø{1:g}").format(d["n"], d_) if d_
                      else _tr("{0}× hole").format(d["n"]))
            else:
                t_ = (_tr("{0}× hole Ø{1:g} {2}").format(d["n"], d_, name) if d_
                      else _tr("{0}× hole {1}").format(d["n"], name))
            texts.append(t_ + (f" ({det})" if det else ""))
    return "  |  ".join(t for t in texts if t)


# Single part sheet with three views (round N4b, projection method 1):
# distances in page mm.
# Free area for the views: inside the frame (left 20, otherwise 5) with
# 3 mm space, at the bottom above the texts (they stand between 36 and 60
# above the title block). The views are placed CENTRED in it (user
# 2026-11-10: "drawings are too high, top left corner").
_T_FREE_L, _T_FREE_R, _T_FREE_O, _T_FREE_U = 23.0, 8.0, 8.0, 62.0
_T_DIMS_L = 42.0       # dimensions left of the front view (width + up to 2 chains)
_T_DIMS_R = 24.0       # right of the front view (groove/rebate dimensions)
_T_DIMS_O = 18.0       # above the views (position and groove depth dimension)
_T_DIMS_U = 40.0       # below the front view (length + chains)
_T_END_R = 12.0       # width dimension to the right of an end view
_T_UNDER_TOP = 14.0    # below the top view (title)
_T_GAP = 10.0        # between the view from the right and the front view dimensions
_T_END_L = 18.0       # groove dimensions on the outer face of an end view

# Scales for single parts (user 2026-11-10: "1:8 or 1:5 dont care"):
# the largest that fits, also on A3
_T_SCALES = (1.0, 0.5, 0.2, 0.125, 0.1, 1 / 15, 0.05, 0.02)
_T_FONT_W = 182.0


# ── Standing parts upright (W4, D133/D136, user 2026-11-11) ───────────────
# Sides, divider sides, outer sides, back panel stand on the sheet as in
# the cabinet: height vertical. They are drawn with the same functions as
# the lying sheet, only in a rotated view (_RotateView): holes, end views
# and dimensions stay the same, the position of the views to each other
# (projection method 1) rotates along. The lying sheet shows the inner
# face of the right side as a real view: for the right side a rotation
# (front on the right), for the left side a mirror on the diagonal
# (front on the left, user: "nice to draw right side mirrored").
_ROT_RIGHT = (0, -1, 1, 0)     # X = -v, Y = u
_ROT_LEFT = (0, 1, 1, 0)       # X = v,  Y = u


def _rotation(g):
    """Matrix for a standing part, otherwise None (lying, doors their own)."""
    tid = str(g.get("part_id") or "")
    if g.get("type") == "door":
        return None
    if tid in ("side_right", "cover_panel_right"):
        return _ROT_RIGHT
    if tid in ("side_left", "back_panel", "cover_panel_left") or tid.startswith("partition_"):
        return _ROT_LEFT
    return None


class _RotateView(View):
    """View whose model coordinates (x, y) are rotated or mirrored before
    drawing: (X, Y) = (a x + b y, c x + d y), only 0/±1. Texts stay
    horizontal; a horizontal dimension chain becomes a vertical one.
    Titles ("...::title") go below the rotated view and are named after
    their position (method 1)."""

    def __init__(self, page, cx, cy, scale, m, half, title=None):
        super().__init__(page, cx, cy, scale)
        self._m = m
        self._basis = View(page, cx, cy, scale)
        self._half = half            # (hx, hy) of the view in model mm
        self._title = title

    def _t(self, x, y):
        a, b, c, d = self._m
        return (a * x + b * y, c * x + d * y)

    def _p(self, x, y):
        return self._basis._p(*self._t(x, y))

    def rect(self, x, y, w, h, cls="cut", id=None, **data):
        (x0, y0), (x1, y1) = self._t(x, y), self._t(x + w, y + h)
        self._basis.rect(min(x0, x1), min(y0, y1), abs(x1 - x0), abs(y1 - y0),
                         cls=cls, id=id, **data)

    def text(self, x, y, s, size=3.5, anchor="middle", cls="label", id=None, **data):
        if id and str(id).endswith("::title") and self._title:
            a, b, c, d = self._m
            hx, hy = self._half
            bottom = abs(c) * hx + abs(d) * hy
            self._basis.text(0, -bottom - 9.0 / self.scale, self._title, size=size,
                             anchor="middle", cls=cls, id=id, **data)
            return
        super().text(x, y, s, size=size, anchor=anchor, cls=cls, id=id, **data)

    def _direction(self, dx, dy):
        X, Y = self._t(dx, dy)
        return ("x", X) if X else ("y", Y)

    def dim_x(self, x1, x2, y0, value, offset, label=None, id=None, **data):
        (X1, Y1), (X2, Y2) = self._t(x1, y0), self._t(x2, y0)
        axis, _ = self._direction(1, 0)
        _, vz = self._direction(0, 1)
        self._dim(axis == "x", X1, X2, Y1, Y2, value, offset * vz, label, id, data)

    def _dim(self, horizontal, X1, X2, Y1, Y2, value, off, label, id, data):
        """Rotated dimension; shows the figure towards the outline, at least
        _NUMBER_DISTANCE away (see there)."""
        if horizontal:
            if -_NUMBER_DISTANCE < off < 0:
                off = -_NUMBER_DISTANCE
            self._basis.dim_x(X1, X2, Y1, value, off, label=label, id=id, **data)
        else:
            if 0 < off < _NUMBER_DISTANCE:
                off = _NUMBER_DISTANCE
            self._basis.dim_y(Y1, Y2, X1, value, off, label=label, id=id, **data)

    def dim_y(self, y1, y2, x0, value, offset, label=None, id=None, **data):
        (X1, Y1), (X2, Y2) = self._t(x0, y1), self._t(x0, y2)
        axis, _ = self._direction(0, 1)
        _, vz = self._direction(1, 0)
        self._dim(axis != "y", X1, X2, Y1, Y2, value, offset * vz, label, id, data)

    def dim_running(self, positions, x0, offset, **kw):
        points = [self._t(x0, p) for p in positions]
        axis, _ = self._direction(0, 1)
        _, vz = self._direction(1, 0)
        if axis == "y":
            return self._basis.dim_running([P[1] for P in points], points[0][0], offset * vz, **kw)
        return self._basis.dim_running_x([P[0] for P in points], points[0][1], offset * vz, **kw)

    def dim_running_x(self, positions, y0, offset, **kw):
        points = [self._t(p, y0) for p in positions]
        axis, _ = self._direction(1, 0)
        _, vz = self._direction(0, 1)
        if axis == "x":
            return self._basis.dim_running_x([P[0] for P in points], points[0][1], offset * vz, **kw)
        return self._basis.dim_running([P[1] for P in points], points[0][0], offset * vz, **kw)


def _title_to_location(dx, dy):
    """Name of a side view by its position relative to the front view
    (method 1: the view from the left stands on the right, the one from
    above below it)."""
    if abs(dx) >= abs(dy):
        return _tr("View from the left") if dx > 0 else _tr("View from the right")
    return _tr("View from above") if dy < 0 else _tr("View from below")


# this much more room below the front view per extra height chain (D480:
# hinges, pull-outs and connectors each have their own chain)
_T_CHAIN_EXTRA = 13.0


def _extra_u(feats):
    """Extra room below the front view: one chain per layer of the holes
    (without the first, which fits in _T_DIMS_U)."""
    layers = {layer_from(f) for f in feats
              if f.get("kind") in ("hole", "slot", "edge_v") and not f.get("only_image")}
    return max(0, len(layers) - 1) * _T_CHAIN_EXTRA


def _chain_room(feats, hw, hh, right):
    """(extra right, extra above) in page mm: room for the drill chains at
    the right end (u = +hw) and the back edge (v = +hh) beyond _T_DIMS_R /
    _T_DIMS_O (user 2026-12-25: chains at the edge nearest their holes).
    One chain per layer, like _extra_u."""
    drill = [f for f in feats if f.get("kind") in ("hole", "slot")]
    parts_v = drill + [f for f in feats if f.get("kind") == "edge"]
    side_v = _chain_sides(parts_v, _coord_u(hw), 1 if right else -1, "v")
    n_r = len({k[3] for k, sd in side_v.items() if sd > 0})
    parts_u = [f for f in drill if not f.get("only_image")] + \
        [f for f in feats if f.get("kind") == "edge_v"]
    side_u = _chain_sides(parts_u, _coord_v(hh), -1, "u")
    n_o = len({k[3] for k, sd in side_u.items() if sd > 0})
    need_r = (14.0 + 6.0 + (n_r - 1) * _T_CHAIN_EXTRA) if n_r else 0.0
    need_o = (max(14.0, _top_used(feats) + 10.0) + 6.0 + (n_o - 1) * _T_CHAIN_EXTRA) if n_o else 0.0
    need_o = max(need_o, _hole_row_room(feats, hw))
    return max(0.0, need_r - _T_DIMS_R), max(0.0, need_o - _T_DIMS_O)


def _layout_fixed(right, extra_u=0.0, extra_r=0.0, extra_o=0.0):
    """(fixed width, fixed height) of the view block in page mm without the
    parts that scale."""
    width = (_T_DIMS_L + _T_DIMS_R + extra_r + _T_END_R + _T_END_L
              + ((_T_END_R + _T_END_L + _T_GAP) if right else 0.0))
    height = _T_DIMS_O + extra_o + _T_DIMS_U + extra_u + _T_UNDER_TOP
    return width, height


def _grain_text(obj, g):
    if g.get("type") == "back_panel":
        prop, group = "BackPanelGrain", choices.GRAIN_BACK
    elif g.get("type") == "door":
        prop, group = "FrontGrain", choices.GRAIN_FRONT
    else:
        prop, group = "CabinetGrain", choices.GRAIN_EDGE
    v = str(getattr(obj, prop, "") or "")
    return choices.label(group, v) if v else "–"


def _block_flat(hw, hh, D, s, right, extra_u=0.0, extra_r=0.0, extra_o=0.0):
    """(left, right, top, bottom) of the lying view block in page mm around
    the middle of the front view (as in _part_svg)."""
    left = -(hw * s + _T_DIMS_L) - ((_T_GAP + _T_END_R + D * s + _T_END_L) if right else 0.0)
    right_ = hw * s + _T_DIMS_R + extra_r + _T_END_L + D * s + _T_END_R
    top = hh * s + _T_DIMS_O + extra_o
    bottom = -(hh * s + _T_DIMS_U + extra_u + D * s + _T_UNDER_TOP)
    return left, right_, top, bottom


def _sheet_rotated(L, B, D, right, m, extra_u=0.0, extra_r=0.0, extra_o=0.0):
    """(page_w, page_h, s, cx, cy) for a standing part: the lying block
    rotated (W4), largest scale, centred in the free area."""
    a, b, c, d = m
    best = None
    # plus A3 portrait: a standing part is tall, on A4 portrait only 1:8
    # instead of 1:5 as when lying on A4 landscape (connector chains too dense)
    for pw, ph in ((297.0, 210.0), (210.0, 297.0), (420.0, 297.0), (297.0, 420.0)):
        free_w = pw - _T_FREE_L - _T_FREE_R
        free_h = ph - _T_FREE_O - _T_FREE_U
        for s in _T_SCALES:
            l_, r_, o_, u_ = _block_flat(L / 2, B / 2, D, s, right, extra_u, extra_r, extra_o)
            corners = [(a * x + b * y, c * x + d * y) for x in (l_, r_) for y in (o_, u_)]
            x0, x1 = min(e[0] for e in corners), max(e[0] for e in corners)
            y0, y1 = min(e[1] for e in corners), max(e[1] for e in corners)
            if (x1 - x0) <= free_w and (y1 - y0) <= free_h or s == _T_SCALES[-1]:
                cx = _T_FREE_L + (free_w - (x1 - x0)) / 2 - x0
                cy = _T_FREE_U + (free_h - (y1 - y0)) / 2 - y0
                if best is None or s > best[2] + 1e-9:
                    best = (pw, ph, s, cx, cy)
                break
    return best


def _sheet_select(L, B, D, right, extra_u=0.0, extra_r=0.0, extra_o=0.0):
    """(page_w, page_h, s): the largest scale from _T_SCALES that fits on
    A4 landscape, A4 portrait or A3 landscape; with the same scale A4."""
    best = None
    fixed_w, fixed_h = _layout_fixed(right, extra_u, extra_r, extra_o)
    for pw, ph in ((297.0, 210.0), (210.0, 297.0), (420.0, 297.0)):
        width = L + D + (D if right else 0.0)
        free_w = (pw - _T_FREE_L - _T_FREE_R) - fixed_w
        free_h = (ph - _T_FREE_O - _T_FREE_U) - fixed_h
        s = next((m for m in _T_SCALES if width * m <= free_w and (B + D) * m <= free_h),
                 _T_SCALES[-1])
        if best is None or s > best[2] + 1e-9:
            best = (pw, ph, s)
    return best


# Hinge cup and its dowels: also in the side views of the door (user
# 2026-12-25: only the front view showed them)
_CUP_ROLES = ("cup", "cup_dowel")


def _cup_dims(vo, feats, hw, hd, lbl, page_lbl):
    """View from above of a door: the cup depth (13.5) and the cup centre
    from the hinge edge (22), once, at the first cup (user 2026-12-25)."""
    cups = [f for f in feats if f.get("kind") == "hole" and f.get("role") == "cup"]
    if not cups:
        return
    f = min(cups, key=lambda c: (round(c["v"], 1), c["u"]))
    _layer(vo, f)
    depth = min(float(f["depth"]), 2 * hd)
    edge = -hw if f["u"] < 0 else hw
    # towards the door middle: away from the hinge edge
    side = 1.0 if f["u"] < 0 else -1.0
    y0 = hd - depth if f.get("from") == "outer" else -hd
    vo.dim_y(y0, y0 + depth, f["u"] + side * f["d"] / 2, depth,
             _NUMBER_DISTANCE if side > 0 else -2.5, label=f"{float(f['depth']):g}",
             id=f"{lbl}::{page_lbl}::top::cup::depth")
    # on the face without the cup: above it stand the height chains of the
    # front view, the depth figure sits at the cup
    a, b = sorted((edge, f["u"]))
    y_edge = -hd if f.get("from") == "outer" else hd
    vo.dim_x(a, b, y_edge, b - a, -6.0 if y_edge < 0 else 6.0, label=f"{round(b - a, 1):g}",
             id=f"{lbl}::{page_lbl}::top::cup::edge")
    _layer(vo)


def _top_view(v, feats, hw, hd, lbl, page_lbl, outline=None):
    """View from above (below the front view): L x D; at the bottom lies the
    inner face (towards the viewer of the front view), at the top the outer
    face. Holes/grooves are hidden here (dashed). outline: section of a
    board cut at a slant (sheet coordinates)."""
    if outline:
        v.polyline(outline + outline[:1], cls="cut", id=f"{lbl}::{page_lbl}::top::contour")
    else:
        v.rect(-hw, -hd, 2 * hw, 2 * hd, cls="cut", id=f"{lbl}::{page_lbl}::top::contour")
    for i, f in enumerate(feats):
        k = f.get("kind")
        _layer(v, f)
        if k == "finger_joint":
            # Step of the cut-outs: visible if the topmost range is cut out,
            # otherwise hidden
            inner = f["end"] * (hw - f["depth"])
            v.line(inner, -hd, inner, hd, cls="cut" if f.get("top_free") else "hidden",
                   id=f"{lbl}::{page_lbl}::top::finger_joints::{i}")
            continue
        if k in ("hole", "slot") and f.get("role") in ("connectors",) + _CUP_ROLES:
            width = f.get("d") if k == "hole" else f["length_u"]
            depth = min(f["depth"], 2 * hd)
            y0 = hd - depth if f.get("from") == "outer" else -hd
            if f.get("from") == "through":
                y0, depth = -hd, 2 * hd
            v.rect(f["u"] - width / 2, y0, width, depth, cls=_hidden(v, width, depth),
                   id=f"{lbl}::{page_lbl}::top::feat::{i}")
            ue = (1.0 if width * v.scale >= 2.5 else 0.6) / v.scale
            v.line(f["u"], -hd - ue, f["u"], hd + ue,
                   cls="center" if width * v.scale >= 2.5 else "dim")
        elif k == "edge":
            end_u = hw if f["end"] > 0 else -hw
            u0 = end_u - f["depth"] if f["end"] > 0 else end_u
            y = -hd + f["w"]
            v.rect(u0, y - f["width_w"] / 2, f["depth"], f["width_w"],
                   cls=_hidden(v, f["depth"], f["width_w"]),
                   id=f"{lbl}::{page_lbl}::top::feat::{i}")
            large = f["width_w"] * v.scale >= 2.5
            ue = (1.0 if large else 0.6) / v.scale
            v.line(u0 - ue, y, u0 + f["depth"] + ue, y, cls="center" if large else "dim")
    _layer(v)
    v.dim_y(-hd, hd, hw, 2 * hd, 8.0, label=f"{2 * hd:g}",
            id=f"{lbl}::{page_lbl}::top::dim::thickness")


def _end_view(v, feats, hh, hd, end, lbl, page_lbl, outline=None):
    """View onto an end grain edge (B x D). end -1 = view from the left (to
    the right of the front view, inner face on the right), +1 = from the
    right (to the left of it, inner face on the left). Holes in this edge
    visible, those in the face hidden."""
    name = "left" if end < 0 else "right"
    inner_x = hd if end < 0 else -hd
    direction = -1.0 if end < 0 else 1.0          # from the inner face into the board
    if outline:
        # cut at a slant (roof slope): real cross section
        # n = 0 is the inner face (inner_x), n = thickness the outer face
        pts = [(inner_x + direction * n, y) for y, n in outline]
        v.polyline(pts + pts[:1], cls="cut", id=f"{lbl}::{page_lbl}::{name}::contour")
    else:
        v.rect(-hd, -hh, 2 * hd, 2 * hh, cls="cut", id=f"{lbl}::{page_lbl}::{name}::contour")
    # Groove/rebate along front/back: visible here in the cross section, with
    # width, depth and distance to the edge (left of the view or above it)
    for i, f in enumerate(feats):
        if f.get("kind") not in ("groove", "rebate") or f.get("edge") not in ("front", "back"):
            continue
        width, depth, distance = f.get("width", 0.0), f.get("depth", 0.0), f.get("distance", 0.0)
        if f["edge"] == "back":
            v0, v1 = hh - distance - width, hh - distance
        else:
            v0, v1 = -hh + distance, -hh + distance + width
        x0 = inner_x + direction * depth
        # stopped groove ends before the edge: hidden here
        cls = _hidden(v, depth, width) if f.get("margin", 0.0) > 0.5 else "detail"
        v.rect(min(inner_x, x0), v0, abs(depth), width, cls=cls,
               id=f"{lbl}::{page_lbl}::{name}::{f['kind']}::{i}")
        # left of the view (the total width already stands on the right)
        outer_x, side = -hd, -1.0
        v.dim_y(v0, v1, outer_x, width, 7.0 * side, label=f"{width:g}",
                id=f"{lbl}::{page_lbl}::{name}::{f['kind']}::{i}::width")
        if distance > 0.5:
            a1, a2 = (v1, hh) if f["edge"] == "back" else (-hh, v0)
            v.dim_y(a1, a2, outer_x, distance, 14.0 * side, label=f"{distance:g}",
                    id=f"{lbl}::{page_lbl}::{name}::{f['kind']}::{i}::distance")
        y_dim = hh if f["edge"] == "back" else -hh
        v.dim_x(min(inner_x, x0), max(inner_x, x0), y_dim, depth,
                (12.0 if f["edge"] == "back" else -14.0), label=f"{depth:g}",
                id=f"{lbl}::{page_lbl}::{name}::{f['kind']}::{i}::depth")
    # Finger joints at this end: edges of the cut-outs across the thickness
    for i, f in enumerate(feats):
        if f.get("kind") == "finger_joint" and f["end"] == end:
            for k, w in enumerate(sorted({w for b_ in f["ranges"] for w in b_})):
                if -hh + 1e-6 < w < hh - 1e-6:
                    v.line(-hd, w, hd, w, cls="cut",
                           id=f"{lbl}::{page_lbl}::{name}::finger_joints::{i}::{k}")
    ws, is_set = [], []
    outer_x = -inner_x
    # one letter per kit (dowel + screw etc.), in the middle of the kit
    kit_v = {}
    for f in feats:
        if f.get("kind") == "edge" and f["end"] == end and f.get("kit"):
            kit_v.setdefault(_place_key(f), []).append(f["v"])
    layer_w = {}
    for i, f in enumerate(feats):
        k = f.get("kind")
        _layer(v, f)
        if k == "edge" and f["end"] == end:
            x = inner_x + direction * f["w"]
            ws.append(f["w"])
            layer_w.setdefault(round(f["w"], 1), layer_from(f))
            vs_ = kit_v.get(_place_key(f)) if f.get("kit") else None
            v_txt = (min(vs_) + max(vs_)) / 2 if vs_ else f["v"]
            already = (any(c == _place_key(f) for c, _vv in is_set) if f.get("kit") else
                     any(c == f["code"] and abs(f["v"] - vv) * v.scale < 3.0 for c, vv in is_set))
            if f.get("code") and not already:
                # Letter outside next to the hole (D88: without a circle)
                is_set.append((_place_key(f) if f.get("kit") else f["code"], v_txt))
                removed = 1.0 if outer_x > 0 else -1.0
                v.text(outer_x + removed * 1.2 / v.scale, v_txt - 0.9 / v.scale, f["code"],
                       size=2.5, anchor="start" if removed > 0 else "end",
                       id=f"{lbl}::{page_lbl}::{name}::kind::{i}", code=f["code"])
            if f.get("round"):
                v.circle(x, f["v"], f["width_w"] / 2, cls="hole",
                         id=f"{lbl}::{page_lbl}::{name}::feat::{i}", info=f.get("text", ""))
            elif f.get("type") == "domino":
                v.polyline(_stadium(x, f["v"], f["width_w"], f["length_v"]), cls="detail",
                           id=f"{lbl}::{page_lbl}::{name}::feat::{i}", info=f.get("text", ""))
            else:
                v.rect(x - f["width_w"] / 2, f["v"] - f["length_v"] / 2, f["width_w"],
                       f["length_v"], cls="detail", id=f"{lbl}::{page_lbl}::{name}::feat::{i}",
                       info=f.get("text", ""))
            _centre_lines(v, x, f["v"], f["width_w"], f["length_v"])
    # Hinge cup + dowels in the face (door): hidden, with a centre line
    for i, f in enumerate(feats):
        if f.get("kind") != "hole" or f.get("role") not in _CUP_ROLES:
            continue
        _layer(v, f)
        depth = min(float(f["depth"]), 2 * hd)
        x0, dest = (-inner_x, -direction) if f.get("from") == "outer" else (inner_x, direction)
        v.rect(min(x0, x0 + dest * depth), f["v"] - f["d"] / 2, depth, f["d"],
               cls=_hidden(v, depth, f["d"]), id=f"{lbl}::{page_lbl}::{name}::cup::{i}")
        ue = (1.0 if f["d"] * v.scale >= 2.5 else 0.6) / v.scale
        v.line(x0 - dest * ue, f["v"], x0 + dest * (depth + ue), f["v"],
               cls="center" if f["d"] * v.scale >= 2.5 else "dim")
    # Groove/slot in the face (Lamello, Clamex, Domino): seen from the side
    # here, hidden; Lamello/Clamex as the arc of the disc cutter
    for i, f in enumerate(feats):
        if f.get("kind") != "slot" or f.get("role") != "connectors":
            continue
        _layer(v, f)
        depth = min(f["depth"], 2 * hd)
        if f.get("from") == "outer":
            x0, dest = -inner_x, -direction
        else:
            x0, dest = inner_x, direction
        cls = _hidden(v, depth, f["length_v"])
        if f.get("type") in _ARC_TYPES:
            v.polyline([(x0 + dest * d_, f["v"] + s_)
                        for s_, d_ in _segment(f["length_v"], depth)], cls=cls,
                       id=f"{lbl}::{page_lbl}::{name}::schlitz::{i}")
        else:
            v.rect(min(x0, x0 + dest * depth), f["v"] - f["length_v"] / 2, depth,
                   f["length_v"], cls=cls, id=f"{lbl}::{page_lbl}::{name}::schlitz::{i}")
    _layer(v)
    v.dim_x(-hd, hd, -hh, 2 * hd, -8.0, label=f"{2 * hd:g}",
            id=f"{lbl}::{page_lbl}::{name}::dim::thickness")
    v.dim_y(-hh, hh, hd, 2 * hh, 8.0, label=f"{2 * hh:g}",
            id=f"{lbl}::{page_lbl}::{name}::dim::width")
    # Position from the inner face, one dimension per height (user
    # 2026-11-11: "each height gets its own dimension")
    for n, w in enumerate(sorted({round(w_, 1) for w_ in ws})):
        _layer(v, name=layer_w.get(w))
        v.dim_x(inner_x + direction * w, inner_x, hh, w, 6.0 + 6.0 * n, label=f"{w:g}",
                id=f"{lbl}::{page_lbl}::{name}::dim::location::{n}")
    _layer(v)
    v.text(0, -hh - 15.0 / v.scale, _tr("View from {0}").format(choices.SIDE_NAMES.get(name, name)), size=2.6,
           id=f"{lbl}::{page_lbl}::{name}::title")


def _move(feats, du, dv):
    """Features from the core to the finished size reference system (the
    middle shifts by du/dv if the bands are unequal)."""
    if abs(du) < 1e-9 and abs(dv) < 1e-9:
        return
    for f in feats:
        if "u" in f:
            f["u"] += du
        if "v" in f:
            f["v"] += dv
        if "rect" in f:
            u0, v0, w_, h_ = f["rect"]
            f["rect"] = (u0 + du, v0 + dv, w_, h_)
        if "u_positions" in f:
            f["u_positions"] = [u + du for u in f["u_positions"]]
        if "v_values" in f:
            f["v_values"] = [w + dv for w in f["v_values"]]
        if "ranges" in f:
            f["ranges"] = [[a + dv, b + dv] for a, b in f["ranges"]]
        if f.get("kind") == "own_dim":
            import custom_sizes
            custom_sizes.move(f, du, dv)


def _screen_axes(v):
    """Model directions that point right or up on the sheet."""
    m = getattr(v, "_m", None)
    if not m:
        return (1, 0), (0, 1)
    a, b, c, d = m
    return (a, b), (c, d)


def _place_key(f):
    """One connector at one spot: same letter and same kit (dowel + screw),
    without a kit the same position v."""
    return (f.get("code"), f.get("kit") or round(f.get("v", 0.0)))


_ROLES_NAMES = {"cross_plate": _tr("Cross plate"), "cup": _tr("Cup"), "cup_dowel": _tr("Hinge dowel"), "shelf_supports": _tr("Shelf supports"),
                 "hole": _tr("Hole"), "runner": _tr("Runner")}   # user 2026-11-26: "Auszug"


def _hole_name_detail(role, text):
    """(name, detail) of a hole for the machining line: "Kreuzplatte (DIN L)"
    -> ("Kreuzplatte", "DIN L"), "Topf Ø35 (DIN L)" -> ("Topf", "DIN L"),
    "Linearplatte (DIN L)" on a cross plate hole -> ("Linearplatte", "DIN L").
    Other texts (runners) stay the detail behind the role name."""
    name = _role_name(role)
    text = str(text or "")
    m = re.match(r"^(.*?)\s*(?:Ø[\d.]+\s*)?\((.*)\)$", text)
    if m and m.group(1) == name:
        return name, m.group(2)
    if m and m.group(1) and role in ("cup", "cup_dowel", "cross_plate"):
        return m.group(1), m.group(2)
    return name, text


def _role_name(role):
    """Readable name of a hole role for texts and chains (user
    2026-11-11: "kreuzplatte" stood raw on the sheet)."""
    return _ROLES_NAMES.get(role, str(role).capitalize())


def _letters_set(v, feats, hw, lbl, page_lbl, hh=None):
    """Letter of the variant next to EVERY connector spot of the front view
    (D88: without a circle). The same letter close by: once is enough;
    a different one moves aside."""
    s = max(v.scale, 1e-6)
    is_set, places = [], []
    # Face machinings first: a spot (same letter, same position v) gets the
    # letter only once (user 2026-11-11: Minifix "is one connector so only
    # 1x M1")
    row = sorted(enumerate(feats), key=lambda t: t[1].get("kind") == "edge")
    right_m, top_m = _screen_axes(v)
    rotated = right_m != (1, 0)
    for i, f in row:
        if not (_is_connector(f) and f.get("code")):
            continue
        if f.get("kit"):
            if any(st == _place_key(f) for st in places):
                continue
        elif any(c == f["code"] and abs(vv - f["v"]) < 1.0 for c, vv in places
                 if not isinstance(vv, str)):
            continue
        places.append(_place_key(f) if f.get("kit") else (f["code"], f["v"]))
        if rotated:
            # standing part (W4): to the right of it on the sheet, the middle of the
            # spot at text height
            kit = [g for g in feats if g.get("code") == f["code"]
                    and _place_key(g) == _place_key(f)] if f.get("kit") else [f]
            projs = []
            for g in kit:
                if g["kind"] == "edge":
                    pu = g["end"] * (hw - g["depth"] / 2)
                    eu, ev = g["depth"], g["length_v"]
                else:
                    pu = g["u"]
                    eu = g["d"] if g["kind"] == "hole" else g["length_u"]
                    ev = g["d"] if g["kind"] == "hole" else g["length_v"]
                p = pu * right_m[0] + g["v"] * right_m[1]
                e = (eu if right_m[0] else ev) / 2
                q = pu * top_m[0] + g["v"] * top_m[1]
                projs.append((p - e, p + e, q))
            lo, hi = min(t[0] for t in projs), max(t[1] for t in projs)
            q = sum(t[2] for t in projs) / len(projs)
            limit = hw if right_m[0] else (hh if hh is not None else hw)
            if hi + 4.0 / s <= limit:
                p_txt, anchor, step = hi + 1.2 / s, "start", 4.0 / s
            else:
                p_txt, anchor, step = lo - 1.2 / s, "end", -4.0 / s
            q_txt = q - 0.9 / s
            x = p_txt * right_m[0] + q_txt * top_m[0]
            y = p_txt * right_m[1] + q_txt * top_m[1]
            near = [gc for gx, gy, gc in is_set if abs(gx - x) < 3.0 / s and abs(gy - y) < 3.0 / s]
            if f["code"] in near:
                continue
            while any(abs(gx - x) < 3.0 / s and abs(gy - y) < 3.0 / s for gx, gy, _ in is_set):
                x += step * right_m[0]
                y += step * right_m[1]
            is_set.append((x, y, f["code"]))
            v.text(x, y, f["code"], size=2.5, anchor=anchor,
                   id=f"{lbl}::{page_lbl}::kind::{i}", code=f["code"])
            continue
        if f["kind"] == "edge":
            end = f["end"]
            x = end * hw - end * (f["depth"] + 1.2 / s)
            anchor, step = ("end", -4.0 / s) if end > 0 else ("start", 4.0 / s)
        else:
            # all holes of this spot (Cabineo: 3 side by side); the letter goes
            # next to the outermost
            place = [g for g in feats if g.get("code") == f["code"] and "u" in g
                      and (abs(g["v"] - f["v"]) < 1.0 or (f.get("kit") and g.get("kit") == f["kit"]))]
            ext = lambda g: g["d"] if g["kind"] == "hole" else g["length_u"]
            right_x = max(g["u"] + ext(g) / 2 for g in place)
            left_x = min(g["u"] - ext(g) / 2 for g in place)
            x, anchor, step = right_x + 1.2 / s, "start", 4.0 / s
            if x + 4.0 / s > hw:
                # no room on the right up to the edge: to the left of the spot
                x, anchor, step = left_x - 1.2 / s, "end", -4.0 / s
        y = f["v"] - 0.9 / s
        near = [(gx, gy, gc) for gx, gy, gc in is_set
               if abs(gx - x) < 3.0 / s and abs(gy - y) < 3.0 / s]
        if any(gc == f["code"] for *_, gc in near):
            continue
        while any(abs(gx - x) < 3.0 / s and abs(gy - y) < 3.0 / s for gx, gy, _ in is_set):
            x += step
        is_set.append((x, y, f["code"]))
        v.text(x, y, f["code"], size=2.5, anchor=anchor,
               id=f"{lbl}::{page_lbl}::kind::{i}", code=f["code"])


def _space(pos, own, obstacles, limits):
    """(side, space): on which side of `pos` (along one axis) there is the
    most room up to the next obstacle."""
    best = None
    for side in (1.0, -1.0):
        further = [side * (h - pos) for h in obstacles if h is not own]
        further = [d for d in further if d > 1e-6]
        clearance = min(further + [side * (limits[1 if side > 0 else 0] - pos)])
        if best is None or clearance > best[1]:
            best = (side, clearance)
    return best


# Up to this distance from the corner a connector counts as "at the
# corner" (dimension directly at the spot); further in (middle shelf) it
# stays in the chain
_NEAR_MAX = 100.0


def _near_dims(v, feats, hw, hh, lbl, page_lbl):
    """Every connector spot in the face dimensioned once from ITS corner,
    directly at the spot (D95, user 2026-11-11: M1 34 "close to the
    connector", Cabineo the same). If the depth of an edge hole of the same
    connector already shows the same figure (Minifix bolt 34), no second one."""
    s = max(v.scale, 1e-6)
    per = {}
    for f in feats:
        if (_is_connector(f) and f.get("code") and f["kind"] in ("hole", "slot")
                and not f.get("only_image")):
            end = 1 if f["u"] > 0 else -1
            if abs(end * hw - f["u"]) > _NEAR_MAX:
                continue
            per.setdefault((f["code"], end, round(abs(end * hw - f["u"]), 1)), []).append(f)
    occupied = [f["v"] for f in feats if _is_connector(f)]
    # several distances in ONE column (same v, same end; standing rail,
    # round X: dowels and screws above each other): one chain from the edge
    # instead of single dimensions above each other
    columns = {}
    for (code, end, distance), fs in per.items():
        for f in fs:
            columns.setdefault((end, round(f["v"], 1)), {})[distance] = f
    done = set()
    for k_, ((end, v_column), fs) in enumerate(sorted(columns.items())):
        if len(fs) < 2:
            continue
        f = max(fs.values(), key=lambda g: g["d"] if g["kind"] == "hole" else g["length_v"])
        side, _ = _space(v_column, None, [x for x in occupied if abs(x - v_column) > 0.05], (-hh, hh))
        ext = f["d"] if f["kind"] == "hole" else f["length_v"]
        us = sorted((g["u"] for g in fs.values()), reverse=end > 0)
        # further away than a single dimension: the letters stand next to the holes
        v.dim_running_x([end * hw] + us, v_column + side * ext / 2, 9.0 if side > 0 else -9.0,
                        null_circle=True, shift=True,
                        id_prefix=f"{lbl}::{page_lbl}::feat::drill-height::near::chain{k_}")
        occupied.append(v_column + side * (ext / 2 + 12.0 / s))
        done |= {(g.get("code"), end, a) for a, g in fs.items()}
    for n, ((code, end, distance), fs) in enumerate(sorted(per.items(), key=lambda t: t[0])):
        if (code, end, distance) in done:
            continue
        if any(g.get("code") == code and g.get("kind") == "edge" and g["end"] == end
               and abs(g["depth"] - distance) < 0.6 for g in feats):
            continue
        f, side, _ = max(((g, *_space(g["v"], None, [x for x in occupied if x != g["v"]],
                                        (-hh, hh))) for g in fs), key=lambda t: t[2])
        ext = f["d"] if f["kind"] == "hole" else f["length_v"]
        a, b = sorted((end * hw, f["u"]))
        v.dim_x(a, b, f["v"] + side * ext / 2, distance, 2.0 if side > 0 else -4.0,
                label=f"{distance:g}", id=f"{lbl}::{page_lbl}::feat::drill-height::near::{n}")
        occupied.append(f["v"] + side * (ext / 2 + 5.0 / s))


# The dimension figure always stands above (dim_x) or left of (dim_y) the
# dimension line. If the line lies so that the figure points to the hole,
# it needs more distance, otherwise the figure stands on the hole (user
# 2026-11-11: "the depth (12mm) for the dowel is very close to the hole").
_NUMBER_DISTANCE = 6.5


def _depths_dims(v, vo, feats, hw, hh, hd, lbl, page_lbl):
    """Drilling/milling depth dimensioned once per variant and machining (user
    2026-11-11: "drilling depth needs to show"), where the depth can be
    seen: edge in the front view, face in the view from above.
    The spot with the most room beside it."""
    s = max(v.scale, 1e-6)
    groups = {}
    for f in feats:
        if not (_is_connector(f) and f.get("code")) or f.get("from") == "through":
            continue
        if f["kind"] == "edge":
            k = ("edge", f["code"], f["width_w"], f["depth"])
        else:
            ext = f["d"] if f["kind"] == "hole" else f["length_u"]
            k = ("face", f["code"], ext, f["depth"], f.get("from"))
        groups.setdefault(k, []).append(f)
    # Edge: obstacles along v (at the same end grain edge); face: along u
    occupied_v = {e: [f["v"] for f in feats if f.get("kind") == "edge" and f["end"] == e]
                for e in (-1, 1)}
    numbers_v = {-1: [], 1: []}
    occupied_u = ([f["u"] for f in feats if _is_connector(f) and "u" in f]
                + [e * (hw - f["depth"] / 2) for f in feats if f.get("kind") == "edge"
                   for e in (f["end"],)])
    n = 0
    for k, fs in groups.items():
        if k[0] == "edge":
            def number_v(f, side):
                y = f["v"] + side * f["length_v"] / 2
                return y + (2.0 if side > 0 else -_NUMBER_DISTANCE) / s
            # every spot, both sides; not where a depth already stands
            # (round X: dowel 30 and screw 31 at one end)
            picks = []
            for f in fs:
                hind = [x for x in occupied_v[f["end"]] if x != f["v"]]
                for side in (1.0, -1.0):
                    further = [side * (h - f["v"]) for h in hind]
                    clearance = min([d for d in further if d > 1e-6]
                               + [side * ((hh if side > 0 else -hh) - f["v"])])
                    free = all(abs(number_v(f, side) - z) >= 4.5 / s
                               for z in numbers_v[f["end"]])
                    picks.append((free, clearance, f, side))
            _, _, f, side = max(picks, key=lambda t: (t[0], t[1]))
            end = f["end"]
            u_margin = end * hw
            u_reason = u_margin - end * f["depth"]
            y0 = f["v"] + side * f["length_v"] / 2
            v.dim_x(min(u_margin, u_reason), max(u_margin, u_reason), y0, f["depth"],
                    2.0 if side > 0 else -_NUMBER_DISTANCE, label=f"{f['depth']:g}",
                    id=f"{lbl}::{page_lbl}::depth::{f['code']}::{n}")
            occupied_v[end].append(y0 + side * 4.0 / s)
            numbers_v[end].append(number_v(f, side))
        else:
            ext, depth = k[2], min(k[3], 2 * hd)
            choice = max(((f, *_space(f["u"], None, [x for x in occupied_u if x != f["u"]],
                                    (-hw, hw))) for f in fs), key=lambda t: t[2])
            f, side, _ = choice
            y0 = hd - depth if f.get("from") == "outer" else -hd
            vo.dim_y(y0, y0 + depth, f["u"] + side * ext / 2, depth,
                     _NUMBER_DISTANCE if side > 0 else -2.5, label=f"{k[3]:g}",
                     id=f"{lbl}::{page_lbl}::depth::{f['code']}::{n}")
            occupied_u.append(f["u"] + side * (ext / 2 + 5.0 / s))
        n += 1


# ── Non-rectangular boards (contour.py, step 2b, user 2026-11-15) ──────────

def _outline_data(g, edges):
    """Finished outline (core outline, edges with band offset outwards, core
    coordinates) and the edges with band: (poly, {i: name}) or (None, {})."""
    e = g.get("entry") or {}
    core = e.get("contour")
    if not core:
        return None, {}
    lk, bk = float(g["l"]), float(g["b"])
    assignment = e.get("contour_edges") or []
    if g.get("type") == "door":
        # Doors stand upright in the picture (u and v swapped, edges like
        # _UPRIGHT_LOCATION), cut at a slant under the roof slope
        core = _contour.normalize([(w, u) for u, w in core])
        assignment = [dict(k, edge=_UPRIGHT_LOCATION.get(k["edge"], k["edge"]))
                     for k in _contour.swap_edges(assignment)]
        lk, bk = bk, lk
    equal = lambda k, a, b_: {tuple(k["from"]), tuple(k["to"])} == {tuple(a), tuple(b_)}
    offset, bands = {}, {}
    for i, (a, b_) in enumerate(zip(core, core[1:] + core[:1])):
        name = next((k["edge"] for k in assignment if equal(k, a, b_)), None)
        if name is None and not assignment:
            name = _contour.side_from(a, b_, lk, bk)
        if name and _band_thickness(edges, name):
            offset[i] = _band_thickness(edges, name)
            bands[i] = name
    return _contour.to_outer(core, offset), bands


def _in_outline(feats, poly, hw):
    """Features outside the outline drop out (holes, hole row, edge holes),
    grooves end at the outline."""
    import re
    inside = lambda x, y: _contour.in_outline(poly, x, y, 1.0)
    out = []
    for f in feats:
        k = f.get("kind")
        if k in ("hole", "slot"):
            if inside(f["u"], f["v"]):
                out.append(f)
        elif k == "edge":
            x = (hw - f.get("depth", 0.0) / 2) * (1 if f["end"] > 0 else -1)
            if inside(x, f["v"]):
                out.append(f)
        elif k == "hole_row":
            # a shelf needs both rows: only heights where both holes are
            vs = f.get("v_values", [])
            us = [u for u in f.get("u_positions", []) if all(inside(u, w) for w in vs)]
            if us:
                out.append(dict(f, u_positions=us,
                                text=re.sub(r"\d+ Pos\.", f"{len(us)} Pos.", f.get("text", ""))))
        elif k in ("groove", "rebate"):
            u0, w0, rw, rh = f["rect"]
            if rw >= rh:
                sp = _contour.span(poly, 1, w0 + rh / 2)
                if sp:
                    a, b_ = max(u0, sp[0]), min(u0 + rw, sp[1])
                    f = dict(f, rect=(a, w0, max(b_ - a, 0.0), rh))
            else:
                sp = _contour.span(poly, 0, u0 + rw / 2)
                if sp:
                    a, b_ = max(w0, sp[0]), min(w0 + rh, sp[1])
                    f = dict(f, rect=(u0, a, rw, max(b_ - a, 0.0)))
            out.append(f)
        else:
            out.append(f)
    return out


def _outline_draw(v, poly, bands, edges, L, B, lbl, page_lbl):
    """Outline thick, band as a thin line inside, dimensions of the shortened
    straight edges and angles of the sloped corners."""
    v.polyline(poly + [poly[0]], cls="cut", id=f"{lbl}::{page_lbl}::contour")
    n = len(poly)
    for i, name in bands.items():
        t = _band_distance(v, _band_thickness(edges, name))
        inner = _contour.to_outer(poly, {i: -t})
        (x1, y1), (x2, y2) = inner[i], inner[(i + 1) % n]
        v.line(x1, y1, x2, y2, cls="dim", id=f"{lbl}::{page_lbl}::edge::{name}")
    xs = [p[0] for p in poly]
    ys = [p[1] for p in poly]
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    for i in range(n):
        (ax, ay), (ex, ey) = poly[i], poly[(i + 1) % n]
        if abs(ay - ey) < 0.05 and abs(abs(ex - ax) - L) > 0.5:
            bottom = abs(ay - y0) < 0.5
            v.dim_x(min(ax, ex), max(ax, ex), ay, abs(ex - ax), -16.0 if bottom else 8.0,
                    label=f"{abs(ex - ax):.1f}".rstrip("0").rstrip("."),
                    id=f"{lbl}::{page_lbl}::dim::edge::{i}")
        elif abs(ax - ex) < 0.05 and abs(abs(ey - ay) - B) > 0.5:
            left = abs(ax - x0) < 0.5
            v.dim_y(min(ay, ey), max(ay, ey), ax, abs(ey - ay), -16.0 if left else 8.0,
                    label=f"{abs(ey - ay):.1f}".rstrip("0").rstrip("."),
                    id=f"{lbl}::{page_lbl}::dim::edge::{i}")
    cx, cy = sum(xs) / n, sum(ys) / n
    for i, w in _contour.corners_angle(poly):
        px, py = poly[i]
        dx, dy = cx - px, cy - py
        lg = (dx * dx + dy * dy) ** 0.5 or 1.0
        r = 9.0 / max(v.scale, 1e-6)
        v.text(px + dx / lg * r, py + dy / lg * r, f"{w:g}°", size=2.6, cls="dim-text",
               id=f"{lbl}::{page_lbl}::angle::{i}")


def _scribe_draw(v, g, hw, hh, lbl, page_lbl):
    """Scribe (scribe.py) on the single part sheet (D444): per edge a dashed
    piece outside the outline with its dimension. The part stays at its
    finished size. Returns: text for the info block or ''."""
    import scribe
    e = g.get("entry") or {}
    edges = e.get("scribe_edges") or {}
    axes = _part_axes(e) if edges else None
    if not axes:
        return ""
    _o, au, av, _at = axes
    # Edge (cabinet direction) -> side on the sheet: ("u"|"w", +1|-1)
    sides = {}
    for k, mm in edges.items():
        axis, vz = scribe.DIRECTION[k]
        du, dv = vz * float(au[axis]), vz * float(av[axis])
        if abs(du) > 0.9:
            sides[("u", 1 if du > 0 else -1)] = (k, float(mm))
        elif abs(dv) > 0.9:
            sides[("w", 1 if dv > 0 else -1)] = (k, float(mm))
    if not sides:
        return ""
    to = lambda s_, vz: sides.get((s_, vz), (None, 0.0))[1]
    u_m, u_p, w_m, w_p = to("u", -1), to("u", 1), to("w", -1), to("w", 1)
    d1 = 8.0
    for (s_, vz), (k, mm) in sides.items():
        if s_ == "u":
            # Pieces at the u ends run over the corners (as in 3D)
            u0, u1 = (hw, hw + mm) if vz > 0 else (-hw - mm, -hw)
            w0, w1 = -hh - w_m, hh + w_p
            v.rect(u0, w0, u1 - u0, w1 - w0, cls="hidden", id=f"{lbl}::{page_lbl}::scribe::{k}")
            v.dim_x(u0, u1, w1, mm, d1, id=f"{lbl}::{page_lbl}::scribe::{k}::dim")
        else:
            w0, w1 = (hh, hh + mm) if vz > 0 else (-hh - mm, -hh)
            v.rect(-hw, w0, 2 * hw, w1 - w0, cls="hidden", id=f"{lbl}::{page_lbl}::scribe::{k}")
            v.dim_y(w0, w1, hw + u_p, mm, d1, id=f"{lbl}::{page_lbl}::scribe::{k}::dim")
    zl = float(e.get("l") or 0) + float(e.get("scribe_l") or 0)
    zb = float(e.get("b") or 0) + float(e.get("scribe_w") or 0)
    return (_tr("Scribe (dashed) {0} mm, cut {1:.0f} × {2:.0f} mm.").format(scribe.text(edges), zl, zb)
            )


def _slopes_draw(v, g, D, abb, lbl, page_lbl):
    """Slanted cuts through the thickness: dashed where the cut meets the
    other face; returns a text line or ""."""
    e = g.get("entry") or {}
    if g.get("type") == "door" or not e.get("slopes"):
        return ""
    lk, bk = float(g["l"]), float(g["b"])
    texts = []
    for j, sc in enumerate(e["slopes"]):
        a, b_ = sc["from"], sc["to"]
        w = float(sc.get("angle") or 90.0)
        name = _contour.side_from(a, b_, lk, bk) or _tr("slanted edge")
        texts.append(f"{choices.SIDE_NAMES.get(name, name)} {w:g}°")
        t = D / math.tan(math.radians(w)) if 0.5 < w < 89.5 else 0.0
        (x1, y1), (x2, y2) = [abb(u, w_) for u, w_ in (a, b_)]
        dx, dy = x2 - x1, y2 - y1
        lg = (dx * dx + dy * dy) ** 0.5 or 1.0
        nx, ny = -dy / lg, dx / lg
        mx, my = (x1 + x2) / 2, (y1 + y2) / 2
        if nx * (0 - mx) + ny * (0 - my) < 0:
            nx, ny = -nx, -ny               # towards the middle
        v.line(x1 + nx * t, y1 + ny * t, x2 + nx * t, y2 + ny * t, cls="hidden",
               id=f"{lbl}::{page_lbl}::slope::{j}")
    return _tr("Slanted cut (angle to the face): ") + ", ".join(texts)


def _mitre_draw(v, vo, mitre, abb, hh, hd, e, lbl, page_lbl):
    """Mitre 45 degrees (_mitre_section): in the front view (inner face) the
    edge where the face meets the cut, in the view from above "45°" at the
    cut. The length dimension runs to the long point. Returns the text row."""
    names = []
    for j, (u_long, u_short) in enumerate(mitre["ends"]):
        x = abb(u_short, 0.0)[0]
        v.line(x, -hh, x, hh, cls="detail", id=f"{lbl}::{page_lbl}::mitre::{j}")
        x_mid = abb((u_long + u_short) / 2.0, 0.0)[0]
        vo.text(x_mid, -hd - 4.0 / vo.scale, "45°", size=2.5,
                id=f"{lbl}::{page_lbl}::top::mitre::{j}")
        side = "top" if e.get("worktop_end_panel") else ("left" if u_long < u_short else "right")
        names.append(choices.SIDE_NAMES.get(side, side))
    return _tr("Mitre 45° {0}, length to the long point.").format(", ".join(names))


def _part_svg(obj, out_dir, lbl, g, sheet_nr, sheet_total, slug=None, codes=None):
    """Single part as a technical drawing (round N4b, user 2026-11-10):
    front view (inner face), view from above below it, view from the left
    to the right of it (projection method 1, DIN ISO 5456-2), with holes in
    the right end grain additionally the view from the right to the left
    of it. Hidden edges dashed, centre lines dash-dot, connectors per kind
    with a letter, title block per DIN EN ISO 7200."""
    upright = g["type"] == "door"
    L, B, D = (g["b"], g["l"], g["d"]) if upright else (g["l"], g["b"], g["d"])
    hw, hh, hd = L / 2, B / 2, D / 2
    # Drawer parts share the part_id: features from their own entry
    # (finger joints + bottom groove)
    own = g.get("entry") if g["type"] == "drawer" else None
    feats = part_features.part_features(obj, g["part_id"], l=g["l"], b=g["b"], part=own)
    edges = g.get("edges") or {}
    if upright:
        # own dimensions (D428) only on lying part sheets
        feats = _upright([f for f in feats if f.get("kind") != "own_dim"])
        edges = {_UPRIGHT_LOCATION[k]: e for k, e in edges.items() if k in _UPRIGHT_LOCATION}
    # Finished size including edge band (user 2026-11-11, D92: "all measures are
    # from finished sheet incl edge band"): outline and all dimensions from the
    # finished edge; the features so far lie around the core middle
    bv, bh_, bo, bu = (_band_thickness(edges, n) for n in ("front", "back", "top", "bottom"))
    L, B = L + bo + bu, B + bv + bh_
    hw, hh = L / 2, B / 2
    _move(feats, (bu - bo) / 2, (bv - bh_) / 2)
    feats = _cabineo_holes(feats, hw)
    # not rectangular (roof slope, D247): real outline, features outside
    # drop out
    # core coordinates -> sheet (middle = finished size middle)
    abb = lambda u, w: (-hw + bu + u, -hh + bv + w)
    done, outline_bands = _outline_data(g, edges)
    outline = None
    if done:
        # Finished size = bounding rectangle of the finished outline (the band at
        # the front runs a bit higher than the core with the slope)
        umin, vmin = min(p[0] for p in done), min(p[1] for p in done)
        L2, B2 = max(p[0] for p in done) - umin, max(p[1] for p in done) - vmin
        _move(feats, (-L2 / 2 - umin) - (-hw + bu), (-B2 / 2 - vmin) - (-hh + bv))
        L, B = L2, B2
        hw, hh = L / 2, B / 2
        abb = lambda u, w: (-hw + u - umin, -hh + w - vmin)
        outline = [abb(u, w) for u, w in done]
        feats = _in_outline(feats, outline, hw)
    right = any(f.get("kind") == "edge" and f["end"] > 0 for f in feats)
    # Letter per connector variant, the same in the whole project (D89); the
    # details go onto a connector sheet of their own (D87, step 4)
    codes = {} if codes is None else codes
    for f in feats:
        if _is_connector(f):
            f["code"] = _code(f, codes)
    kinds = connector_kinds(feats)
    rot = _rotation(g)
    extra_u = _extra_u(feats)
    extra_r, extra_o = _chain_room(feats, hw, hh, right)
    if rot:
        page_w, page_h, s, cx, cy = _sheet_rotated(L, B, D, right, rot, extra_u, extra_r, extra_o)
    else:
        page_w, page_h, s = _sheet_select(L, B, D, right, extra_u, extra_r, extra_o)

        # View block centred in the free area (without the details)
        fixed_w, fixed_h = _layout_fixed(right, extra_u, extra_r, extra_o)
        block_w = fixed_w + (L + D + (D if right else 0.0)) * s
        block_h = fixed_h + (B + D) * s
        free_w = page_w - _T_FREE_L - _T_FREE_R
        free_h = page_h - _T_FREE_O - _T_FREE_U
        x = _T_FREE_L + max(0.0, (free_w - block_w) / 2)
        top = page_h - _T_FREE_O - max(0.0, (free_h - block_h) / 2)
        if right:
            x += _T_END_L + D * s + _T_END_R + _T_GAP
        cx = x + _T_DIMS_L + hw * s
        cy = top - _T_DIMS_O - extra_o - hh * s

    slug = slug or _slug(g["label"])
    page_lbl = f"{slug}_{lbl}"
    page = SvgPage(page_w, page_h,
                   title=_tr("Cabinet {0} {1:.0f}×{2:.0f} mm – {3}").format(g["label"], L, B, obj.Label))
    page.sheet_frame()

    def view(dx, dy, half, side_view=True):
        """View with offset (dx, dy) in page mm to the front view, as in the
        lying sheet; standing parts rotated (W4)."""
        if not rot:
            return page.view(cx + dx, cy + dy, s)
        a, b, c, d = rot
        X, Y = a * dx + b * dy, c * dx + d * dy
        return _RotateView(page, cx + X, cy + Y, s, rot, half,
                         title=_title_to_location(X, Y) if side_view else None)

    v = view(0.0, 0.0, (hw, hh), side_view=False)

    finger_joints = [f for f in feats if f.get("kind") == "finger_joint"]
    if finger_joints:
        _contour_with_finger_joints(v, hw, hh, finger_joints, lbl, page_lbl)
    elif outline:
        _outline_draw(v, outline, outline_bands, edges, L, B, lbl, page_lbl)
    else:
        v.rect(-hw, -hh, L, B, cls="cut", id=f"{lbl}::{page_lbl}::contour")
    d1 = 8.0
    v.dim_x(-hw, hw, -hh, L, -d1, id=f"{lbl}::{page_lbl}::dim::length")
    v.dim_y(-hh, hh, -hw, B, -d1, id=f"{lbl}::{page_lbl}::dim::width")
    edges_list = _edges_list(v, hw, hh, edges, lbl, page_lbl,
                             names=_UPRIGHT_NAMES if upright else None, draw=not outline)
    edges_txt = ", ".join(f"{n} {b}" for n, b in edges_list)
    sloped_txt = _slopes_draw(v, g, D, abb, lbl, page_lbl)
    scribe_txt = _scribe_draw(v, g, hw, hh, lbl, page_lbl)
    # Door DIN R: dimensions on the side of the cups (user 2026-11-10)
    drill_u = [f["u"] for f in feats if f.get("kind") == "hole"]
    right_bem = upright and bool(drill_u) and all(u > 0 for u in drill_u)
    feat_txt = _features_draw(v, feats, hw, hh, lbl, page_lbl, right=right_bem)

    _layer(v, name="connectors")
    _letters_set(v, feats, hw, lbl, page_lbl, hh=hh)
    _layer(v)

    # View from above below the front view
    vo = view(0.0, -(hh * s + _T_DIMS_U + extra_u + hd * s), (hw, hd))
    # cut at a slant (roof slope): real cross sections in the side views,
    # core coordinates like the front view (abb)
    entry = g.get("entry") or {}
    q_top = None if upright else _cross_section(entry, "top")
    q_end = None if upright else _cross_section(entry, "end")
    if q_top:
        q_top = [(abb(u, 0.0)[0], -hd + n) for u, n in q_top]
    if q_end:
        q_end = [(abb(0.0, w)[1], n) for w, n in q_end]
    # mitre 45 degrees at the end panel (worktop end, end panel top): the
    # cut in the view from above, the length to the long point
    mitre = None if upright or q_top else _mitre_section(obj, entry)
    if mitre:
        q_top = [(abb(u, 0.0)[0], -hd + n) for u, n in mitre["hull"]]
    _top_view(vo, feats, hw, hd, lbl, page_lbl, outline=q_top)
    mitre_txt = _mitre_draw(v, vo, mitre, abb, hh, hd, entry, lbl, page_lbl) if mitre else ""
    _cup_dims(vo, feats, hw, hd, lbl, page_lbl)
    vo.text(0, -hd - 9.0 / s, _tr("View from above"), size=2.6, id=f"{lbl}::{page_lbl}::top::title")
    # View from the left to the right of it, from the right to the left of it (method 1)
    vl = view(hw * s + _T_DIMS_R + extra_r + _T_END_L + hd * s, 0.0, (hd, hh))
    _end_view(vl, feats, hh, hd, -1, lbl, page_lbl, outline=q_end)
    if right:
        vr = view(-(hd * s + _T_END_R + _T_GAP + _T_DIMS_L + hw * s), 0.0, (hd, hh))
        _end_view(vr, feats, hh, hd, 1, lbl, page_lbl, outline=q_end)

    _layer(v, name="connectors")
    _depths_dims(v, vo, feats, hw, hh, hd, lbl, page_lbl)
    _near_dims(v, feats, hw, hh, lbl, page_lbl)
    _layer(v)
    # Edge band also in the side views as a thin line
    for name, end in (("top", 1), ("bottom", -1)):
        if bo if name == "top" else bu:
            u = end * (hw - _band_distance(vo, bo if name == "top" else bu))
            vo.line(u, -hd, u, hd, cls="dim", id=f"{lbl}::{page_lbl}::top::edge::{name}")
    for va, nm in ((vl, "left"), (vr if right else None, "right")):
        if va is None:
            continue
        for name, side, thickness in (("front", -1, bv), ("back", 1, bh_)):
            if thickness:
                y = side * (hh - _band_distance(va, thickness))
                va.line(-hd, y, hd, y, cls="dim", id=f"{lbl}::{page_lbl}::{nm}::edge::{name}")

    edges_short = _edges_short(edges_list) or "–"
    part_title_block(page, {
        "name": _name(g), "part_no": part_names.name(g["part_id"]), "count": g["count"],
        "material": "", "thickness": f"{D:g} mm", "edge_band": edges_short,
        "grain": _grain_text(obj, g), "cabinet": obj.Label,
        "scale": scale_str(s), "sheet": f"{sheet_nr}/{sheet_total}",
        "file": os.path.basename(getattr(obj.Document, "FileName", "") or "") or "–",
    }, page_w=page_w, w=_T_FONT_W)

    dims = _tr("Width × height × thickness") if upright else _tr("L×W×T")
    w_, h_ = (L, B)
    if rot:
        # standing: height vertical, across the depth (back panel: the width)
        dims = (_tr("Width") if g.get("type") == "back_panel" else _tr("Depth")) + _tr(" × height × thickness")
        w_, h_ = B, L
    info = (f"{dims} {w_:.0f}×{h_:.0f}×{D:g} mm  |  {g['count']}× {_name(g)}"
            + (_tr("  |  frame/door") if g["shape"] == "bounds" else ""))
    # Texts above the title block (y 36..60), full width
    text_w = page_w - _MARGIN_L - 12.0
    y = page.text_block(_MARGIN_L, 60.0, info, text_w, size=3.0,
                        id=f"{lbl}::{page_lbl}::info")
    rows = [f"{b}  {txt}" for b, txt, _ in kinds]
    n_kinds = len(rows)
    # Connectors that cut a groove (user 2026-11-11: warning)
    hits = sorted({f["code"] for f, _n in part_features.groove_hits(feats, L) if f.get("code")})
    if hits:
        rows.append(_tr("Caution: ") + ", ".join(hits)
                      + (_tr(" cuts") if len(hits) == 1 else _tr(" cut")) + _tr(" the groove."))
    if feat_txt:
        rows.append(_tr("Machining: {0}").format(feat_txt))
    if edges_txt:
        rows.append(_tr("Edge band: {0}").format(edges_txt))
    if sloped_txt:
        rows.append(sloped_txt)
    if mitre_txt:
        rows.append(mitre_txt)
    if scribe_txt:
        rows.append(scribe_txt)
    # the mitre note rides along in "round" (cut list); here it has its own row
    rounded = ", ".join(x for x in str((g.get("entry") or {}).get("round") or "").split(", ")
                        if x and not (mitre_txt and "45°" in x))
    if rounded:
        rows.append(_tr("Rounded: {0}.").format(rounded))
    rows.append((_tr("Front view = outer face.") if upright else _tr("Front view = inner face."))
                  + _tr(" Dashed = hidden."))
    for nr_z, row in enumerate(rows):
        # the connector legend belongs to the connector layer (D480)
        page.set_layer("connectors" if nr_z < n_kinds else None)
        y = page.text_block(_MARGIN_L, y - 3.5, row, text_w, size=2.6,
                            id=f"{lbl}::{page_lbl}::text")
    page.set_layer(None)

    path = os.path.join(out_dir, f"{lbl}_{sheet_nr:02d}_{slug}.svg")
    page.save(path)
    FreeCAD.Console.PrintMessage(
        _tr("[CabinetSVG] '{0}' created  |  scale {1}").format(path, scale_str(s)) + "\n")
    return [path]


# ── Connector sheet (D87, user 2026-11-11: "a separate last sheet where we
# print all used connectors as a legend") ─────────────────────────────────
# Per connector variant of the cabinet a section through the joint, both
# boards as in the cabinet (front view), the same section as in the editor
# (connector_section.cut_a). Dimensions only, no explanation text (D84).
_V_SCALES = (2.0, 1.0, 0.5)


def _connector_variants_cabinet(obj, codes):
    """[(letter, values, location)] per variant of this cabinet, by letter."""
    import connectors
    import connector_section
    try:
        panels = connectors.panel_geometry(obj)
        raw = json.loads(getattr(obj, "BuildList", "") or "[]")
    except Exception:
        return []
    s = float(getattr(obj, "CabinetThickness", 19) or 19)
    h = float(getattr(obj, "Height", 0) or 0)
    depths = connectors.depths_ranges(obj)
    all_ = [p for p in raw if p.get("type") == "connectors"]
    per = {}
    for p in all_:
        if p.get("category") == "shelf":
            continue
        lg = connector_section.location(p, panels, s, h, all_,
                                   connector_section.corner_joint(obj, p["joint_id"]), depths)
        if lg is None:
            continue
        values = connectors.resolve(obj, {"joint_id": p["joint_id"], "inherits": p.get("inherits"),
                                        "category": p.get("category", "cabinet")})
        bb = connector_section.machinings(values, lg["d_through"], lg["d_butt_joint"])
        if not bb["ops"]:
            continue
        code = _code({"type": values.get("type"), "size": values.get("size", ""),
                      "t_location": round(bb["t"], 1),
                      "dowel": values.get("dowel_size", "") if connector_catalog.with_dowel(values) else ""},
                     codes)
        per.setdefault(code, (values, lg))
    return [(c, *per[c]) for c in sorted(per, key=lambda c: (c[0], int(c[1:] or 0)))]


def _dim_line(v, p0, p1, text, id=None):
    """Dimension between two model points (horizontal or vertical), as
    connector_section delivers them: line with slashes, figure above it."""
    (x0, y0), (x1, y1) = v._p(*p0), v._p(*p1)
    v.page.line(x0, y0, x1, y1, cls="dim")
    v.page.tick(x0, y0)
    v.page.tick(x1, y1)
    if abs(y1 - y0) < 1e-6:
        lo, hi = sorted((x0, x1))
        wide = 1.8 * len(text) + 2.0
        cx = (lo + hi) / 2 if hi - lo >= wide else hi + wide / 2 + 1.0
        v.page.text(cx, y0 + 1.2, text, size=3.0, cls="dim-text", id=id)
    else:
        lo, hi = sorted((y0, y1))
        wide = 1.8 * len(text) + 2.0
        cy = (lo + hi) / 2 if hi - lo >= wide else hi + wide / 2 + 1.0
        v.page.text(x0 - 1.2, cy, text, size=3.0, cls="dim-text", rotate=-90, id=id)


def _connector_cell(page, x0, y0, w, h, code, values, lg, lbl, part="main"):
    """One variant in the cell (x0, y0, w, h) (page mm, bottom left).
    part "beside": the section through the dowel beside a screw/Minifix."""
    import connector_section
    pid = f"{lbl}::connector::{code}" + ("::dowel" if part == "beside" else "")
    sch = connector_section.cut_a(values, lg["d_through"], lg["d_butt_joint"], lg["butt_joint"],
                                     lg["butt_joint_rect"], lg["pos"], continuous=lg["continuous"],
                                     through_rect=lg["through_rect"], piece_mm=35.0, margin_mm=6.0,
                                     part=part)
    shapes = sch["shapes"]
    fx0, fy0, fx1, fy1 = connector_section.window(shapes, 6.0)
    cabineo = values.get("type") == "cabineo"
    title_h = 12.0
    ta = connector_catalog.TYPES["cabineo"]["pocket"]
    pocket_h = ta["holes_d"] + 12.0     # view of the pocket (Cabineo), below the section

    def bottom_h(m_):
        return (pocket_h * m_ + 14.0) if cabineo else 0.0
    m = next((m for m in _V_SCALES
              if (fx1 - fx0) * m <= w - 6 and (fy1 - fy0) * m + bottom_h(m) <= h - title_h - 4),
             _V_SCALES[-1])
    top_h = h - title_h - bottom_h(m)
    v = page.view(x0 + w / 2 - (fx0 + fx1) / 2 * m,
                  y0 + bottom_h(m) + top_h / 2 - (fy0 + fy1) / 2 * m, m)
    with page.group(cls="connectors" if part == "main" else "connectors-dowel", id=pid,
                    typ=values.get("type", "")):
        boards = [f_ for f_ in shapes if f_["kind"] == "board"]
        for k, f_ in enumerate(boards):
            a, b, c, d = f_["rect"]
            v.rect(a, b, c - a, d - b, cls="section" if k == 0 else "section2",
                   id=f"{pid}::board::{k}")
            v.rect(a, b, c - a, d - b, cls="cut")
        for f_ in shapes:
            a, b, c, d = f_.get("rect", (0, 0, 0, 0))
            if f_["kind"] == "hole":
                v.rect(a, b, c - a, d - b, cls="hole-fill")
                v.rect(a, b, c - a, d - b, cls="detail", id=f"{pid}::hole")
        for f_ in shapes:
            if f_["kind"] == "part":
                a, b, c, d = f_["rect"]
                v.rect(a, b, c - a, d - b, cls="piece", id=f"{pid}::part")
        for n, f_ in enumerate(f_ for f_ in shapes if f_["kind"] == "dim"):
            _dim_line(v, f_["p0"], f_["p1"], f_["text"], id=f"{pid}::dim::{n}")
        import connectors
        name = (connectors.designation(values) if part == "main" else
                _tr("Dowel {0} ({1:g} mm beside it)").format(
                    values.get("dowel_size", ""), float(values.get("dowel_distance_mm") or 0)))
        page.text(x0 + w / 2, y0 + h - 5.0, f"{code}  {name} ({scale_str(m)})", size=3.2,
                  id=f"{pid}::title")
        if cabineo:
            # Pocket from 3 holes Ø15: position from the edge (the part sheets only
            # show the middle one)
            r = ta["holes_d"] / 2
            mc = m
            # Board piece with the edge on the left (u = -hb), looking at the face
            hb = (ta["l"] + 8.0) / 2
            # directly below the section
            y_cut = v._p(0.0, fy0)[1]
            vc = page.view(x0 + w / 2, y_cut - 4.0 - (r + 6) * mc, mc)
            vc.line(-hb, -r - 6, -hb, r + 6, cls="cut")
            vc.line(-hb, -r - 6, hb, -r - 6, cls="cut")
            vc.line(-hb, r + 6, hb, r + 6, cls="cut")
            for k, start in enumerate(ta["holes"]):
                _circle_in_part(vc, -hb + start, 0.0, r, hb, r + 6, "hole", f"{pid}::pocket::{k}")
            vc.dim_running_x([-hb] + [-hb + start for start in ta["holes"]], -r - 6, -6.0,
                             null_circle=True, shift=True, id_prefix=f"{pid}::pocket::dim")


def _connector_sheet(obj, out_dir, lbl, codes, variants, sheet_nr, sheet_total):
    """Last sheet: all connectors of this cabinet with their letter."""
    pw, ph = 420.0, 297.0
    x_l, x_r = _T_FREE_L, pw - _T_FREE_R
    y_u, y_o = 5.0 + 28.0 + 6.0, ph - _T_FREE_O
    # a screw/Minifix with a dowel beside it: a second cell with the dowel
    # section, under the same letter (user 2026-12-27)
    cells = []
    for code, values, lg in variants:
        cells.append((code, values, lg, "main"))
        if connector_catalog.with_dowel(values):
            cells.append((code, values, lg, "beside"))
    n = len(cells)
    columns = min(3, n)
    rows = -(-n // columns)
    w = (x_r - x_l) / columns
    h = (y_o - y_u) / rows
    page = SvgPage(pw, ph, title=_tr("Connectors – {0}").format(obj.Label))
    page.sheet_frame()
    for i, (code, values, lg, part) in enumerate(cells):
        sp, ze = i % columns, i // columns
        _connector_cell(page, x_l + sp * w, y_o - (ze + 1) * h, w, h, code, values, lg, lbl, part)
    part_title_block(page, {
        "name": _tr("Connectors"), "part_no": "", "count": "", "material": "",
        "thickness": "", "edge_band": "–", "grain": "", "cabinet": obj.Label,
        "scale": _tr("see connectors"), "sheet": f"{sheet_nr}/{sheet_total}",
        "file": os.path.basename(getattr(obj.Document, "FileName", "") or "") or "–",
    }, page_w=pw, w=_T_FONT_W)
    path = os.path.join(out_dir, _tr("{0}_{1:02d}_connectors.svg").format(lbl, sheet_nr))
    page.save(path)
    FreeCAD.Console.PrintMessage(_tr("[CabinetSVG] '{0}' created").format(path) + "\n")
    return path
