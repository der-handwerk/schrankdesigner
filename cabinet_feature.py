"""
cabinet_feature.py - FeaturePython object for a parametric cabinet.
"""

import FreeCAD
import Part
import json
import fillers

import settings as ES
import fields
import child_objects as KO
import connectors
import connector_catalog
import connector_section
import side_length
import part_names
from messages import report as _report   # notes also in the side (S4)
from geometry_builder        import build_cabinet_shapes
from plinth_builder          import build_plinth_shapes
from filler_builder      import build_filler_shapes
from front_filler_builder import build_front_filler_shapes
from cover_panel_builder    import build_cover_panels_shapes
import i18n

_tr = i18n.translator("cabinet_feature")


# ── Colour palette (standard FC grey + minimal deviations) ───────────────────
# Base: (175, 175, 175), darker than the FreeCAD grey 204, so white
# decors (W1000, W960) look lighter in 3D (D430)
# Deviations of 1-3 values by 1/255 each: invisible to people,
# clearly different materials for the GLTF exporter.

# depth of a new cabinet (no setting; the room draft uses it too)
STANDARD_DEPTH = fields.BY_PROP["Depth"].default

def _c(r, g, b):
    return (r / 255.0, g / 255.0, b / 255.0, 1.0)

_COLORS = {
    "cabinet":       _c(175, 175, 175),   # default, darker than white decors (D430)
    "lipping":     _c(174, 175, 175),
    "door":         _c(173, 175, 175),
    "door_lipping":_c(172, 175, 175),
    "grip_insert": _c(173, 175, 175),
    "back_panel":    _c(175, 174, 175),
    "loose_shelf": _c(175, 173, 175),
    "plinth":       _c(175, 175, 174),
    "filler":   _c(174, 174, 175),
    "profile":       _c(174, 175, 174),
    "cover_panel":  _c(173, 174, 174),
    "drawer":    _c(175, 174, 174),
    "spacer":_c(174, 173, 173),
}


# grip_insert: the solid insert of a grip (grips.py), part of the door leaf
_FRONTS_TYPES = {"door", "door_lipping", "profile", "grip_insert"}

# Transparency value (0-100) for Front_N/IAFront_N objects when
# FrontsTransparent is on; only the front panels, never the
# Actro box/spacer (IABox_N) behind them, see
# _update_fronts/_update_interior_fronts.
_FRONT_TRANSPARENCY = 60

# Connectors in 3D (N2, D65): all parts of the cabinet evenly
# see-through; its own value, so switching off only takes back its own
# see-through (the fronts then follow FrontsTransparent again)
_CONNECTOR_SEE_THROUGH = 65

# One colour per connector type, so they can be told apart in 3D (D66);
# dowel with and without screw: the same dowel, the same colour
_CONNECTOR_COLORS = {
    "dowel": (0.80, 0.62, 0.38),                    # Buche
    "biscuit": (0.93, 0.82, 0.58),        # light wood
    "clamex_p": (0.12, 0.12, 0.12),                 # black, shape like Lamello
    "domino": (0.90, 0.45, 0.10),                   # orange
    "minifix": (0.50, 0.58, 0.72),                  # Zink, blaugrau
    "cabineo": (0.25, 0.45, 0.30),                  # dunkelgruen
    "cabinet_connector_screw": (0.75, 0.60, 0.20),  # Messing
    "shelf_support_row": (0.90, 0.90, 0.92),  # blank
    "screw": (0.25, 0.25, 0.28),
}


_RUNNERS_COLOR = (0.85, 0.15, 0.15)                 # red, easy to see


def _world_box(p):
    r = (p or {}).get("bounds") or {}
    o, m = r.get("o"), r.get("size")
    if isinstance(o, (list, tuple)) and isinstance(m, (list, tuple)) and len(o) == 3 and len(m) == 3:
        return (o[0], o[0] + m[0], o[1], o[1] + m[1], o[2], o[2] + m[2])
    return None


def _cut_out_body(pr):
    """Part solid of a cut_out.prism."""
    import cut_out
    b = pr["ranges"]
    lo = FreeCAD.Vector(b["x"][0], b["y"][0], b["z"][0])
    size = [b[a][1] - b[a][0] for a in ("x", "y", "z")]
    n = pr["normal"]
    if pr["shape"] == "round":
        a1, a2 = pr["axes"]
        # centre and Ø as entered: at a board edge the ranges reach past it
        c = pr.get("centre") or {a1: sum(b[a1]) / 2.0, a2: sum(b[a2]) / 2.0}
        middle = {a1: c[a1], a2: c[a2], n: b[n][0]}
        direction = FreeCAD.Vector(*[1.0 if a == n else 0.0 for a in ("x", "y", "z")])
        d = (pr.get("size") or (b[a1][1] - b[a1][0],))[0]
        return Part.makeCylinder(d / 2.0, b[n][1] - b[n][0],
                                 FreeCAD.Vector(middle["x"], middle["y"], middle["z"]), direction)
    box = Part.makeBox(size[0], size[1], size[2], lo)
    if pr["shape"] == "rect_rounded" and pr["radius"] > 0:
        # only the round corners (at a board edge it stays square)
        i = ("x", "y", "z").index(n)
        a1, a2 = pr["axes"]
        j1, j2 = ("x", "y", "z").index(a1), ("x", "y", "z").index(a2)
        round_ = pr.get("corners") or (True,) * 4
        targets = [(b[a1][0], b[a2][0]), (b[a1][1], b[a2][0]),
                 (b[a1][1], b[a2][1]), (b[a1][0], b[a2][1])]
        edges = []
        for k in box.Edges:
            q0, q1 = k.Vertexes[0].Point, k.Vertexes[1].Point
            if abs((q1 - q0)[i]) <= 1e-6:
                continue
            for (c1, c2), r_ in zip(targets, round_):
                if r_ and abs(q0[j1] - c1) < 1e-6 and abs(q0[j2] - c2) < 1e-6:
                    edges.append(k)
        if edges:
            box = box.makeFillet(pr["radius"], edges)
    return box


def _ap_mitre_apply(obj, parts):
    """Worktop around a corner with a mitre (D458): cut the piece at the
    corner including band strip at the vertical plane; outline for the
    part sheet and cut list (contour). parts = [(shape, part)]."""
    if not any(p.get("ap_mitre") for _sh, p in parts):
        return parts
    import roof_slope
    import contour
    strip = {}
    new = []
    for sh, p in parts:
        g = p.get("ap_mitre")
        if g and sh is not None:
            try:
                sh = roof_slope._half_space_away(sh, g["point"], g["normal"])
            except Exception as e:
                _report(_tr("[{0}] Worktop mitre: {1}").format(obj.Label, e) + "\n")
            p = dict(p)
            bb = sh.BoundBox
            r = p.get("bounds") or {}
            if bb.isValid():
                p["bounds"] = dict(r, o=[bb.XMin, bb.YMin, bb.ZMin],
                                   size=[round(bb.XLength, 3), round(bb.YLength, 3), round(bb.ZLength, 3)])
            if p.get("type") == "lipping" and p.get("edge"):
                strip.setdefault(g.get("piece"), []).append((p["edge"], sh))
        new.append((sh, p))
    out = []
    for sh, p in new:
        g = p.get("ap_mitre")
        if g and p.get("type") not in ("lipping", "door_lipping") and "l" in p and sh is not None:
            contour.apply(p, sh, strip.get(g.get("piece")))
        out.append((sh, p))
    return out


def _ap_cut_apply(obj, parts):
    """End panel (waterfall) with a mitre: cut the end panel and the end of
    the worktop including band at the 45 degree plane. The cut list stays
    the rectangle, the note "Gehrung 45°" goes with it."""
    import roof_slope
    out = []
    for sh, p in parts:
        # one cut per end panel; a worktop in one piece has two
        for g in (p.get("worktop_cut") or []) if sh is not None else []:
            try:
                sh = roof_slope._half_space_away(sh, g["point"], g["normal"])
            except Exception as e:
                _report(_tr("[{0}] End panel mitre: {1}").format(obj.Label, e) + "\n")
        if p.get("note") and p.get("type") == "cabinet":
            p = dict(p, round=", ".join(x for x in (p.get("round"), p["note"]) if x))
        out.append((sh, p))
    return out


def _ap_round_apply(obj, parts):
    """Rounded worktop (L12): front edge on top and/or the free corners at
    the front, as a cut on panel and band. Around a corner (D457 a): on the
    panel that runs through, the front edge stays straight where the other
    butts against it; no corner rounding at the corner itself."""
    import worktop
    if not worktop.active(obj):
        return parts
    front, corners, r = worktop.round_(obj)
    if not (front or corners):
        return parts
    ap = [sh for sh, p in parts if sh is not None and p.get("part_id") == "worktop"
          and p.get("type") in ("cabinet", "lipping")]
    if not ap:
        return parts
    import Part
    V = FreeCAD.Vector
    x0, x1 = min(s.BoundBox.XMin for s in ap), max(s.BoundBox.XMax for s in ap)
    y0 = min(s.BoundBox.YMin for s in ap)
    z0, z1 = min(s.BoundBox.ZMin for s in ap), max(s.BoundBox.ZMax for s in ap)
    e = worktop.corner_pl(obj)
    away = []
    if front:
        ranges = [(x0, x1)]
        if e is not None and e["kind"] == "through":
            (ax, _ay), (ex, _ey), _i = worktop.corner_seam(obj)
            lo, hi = min(ax, ex), max(ax, ex)
            ranges = [(a, b) for a, b in ((x0, lo), (hi, x1)) if b - a > 0.5]
        for a, b in ranges:
            box = Part.makeBox(b - a, r + 1.0, r + 1.0, V(a, y0 - 1.0, z1 - r))
            role = Part.makeCylinder(r, b - a, V(a, y0 + r, z1 - r), V(1, 0, 0))
            away.append(box.cut(role))
    if corners:
        for xe, sgn, side in ((x0, 1.0, "left"), (x1, -1.0, "right")):
            if e is not None and e["side"] == side:
                continue
            if worktop.end_panel(obj, side):
                continue        # the end panel goes down there: no corner rounding
            xa = xe - 1.0 if sgn > 0 else xe - r
            box = Part.makeBox(r + 1.0, r + 1.0, z1 - z0 + 2.0, V(xa, y0 - 1.0, z0 - 1.0))
            role = Part.makeCylinder(r, z1 - z0 + 2.0, V(xe + sgn * r, y0 + r, z0 - 1.0), V(0, 0, 1))
            away.append(box.cut(role))
    if not away:
        return parts
    text = worktop.round_text(obj)
    out = []
    for sh, p in parts:
        if sh is not None and p.get("part_id") == "worktop" and p.get("type") in ("cabinet", "lipping"):
            for w in away:
                if w.BoundBox.intersect(sh.BoundBox):
                    try:
                        sh = sh.cut(w)
                    except Exception as ex:
                        _report(_tr("[{0}] Worktop rounding: {1}").format(obj.Label, ex) + "\n")
            if p.get("type") == "cabinet" and text:
                p = dict(p, round=text)
        out.append((sh, p))
    return out


def _ap_part(tid):
    """Worktop or one of its end panels (built at the carrier of the group)."""
    import cut_out_parts
    return cut_out_parts.ap_part(tid)


def _cut_outs_load(obj):
    try:
        list_ = json.loads(getattr(obj, "CutOuts", "") or "[]")
    except (ValueError, TypeError):
        list_ = []
    return [e for e in list_ if isinstance(e, dict)] if isinstance(list_, list) else []


def _cut_outs_apply(obj, parts):
    """Cut the cut-outs (cabinet property CutOuts) out of the cabinet boards
    the prism hits and the entry ticks (through_parts, user 2026-12-25); per
    board hit the feature for the part sheet in p["cut_outs"]. parts =
    [(shape, part)] of the cabinet boards (without fronts/drawers, D199)."""
    import cut_out
    import cut_out_parts as CP
    import worktop
    list_ = _cut_outs_load(obj)
    # Cut-outs stored on the board itself (divider board/side, D209):
    # added with the current part_id, only through its inner group
    list_ += [dict(e, part=p["part_id"], _divider=True) for _sh, p in parts
              if p.get("type") != "lipping"
              for e in (p.get("cut_out_inputs") or [])
              if isinstance(e, dict)]
    # Worktop over several cabinets: its cut-outs can be stored on any
    # cabinet of the group, the worktop and end panels are cut at the carrier
    # (user 2026-11-22: sink, hob)
    t = obj
    if worktop.active(obj):
        for m in worktop.members(obj):
            list_ += [e for e in _cut_outs_load(m) if _ap_part(e.get("part"))]
    elif worktop.carrier(obj) is not None:
        list_ = [e for e in list_ if not _ap_part(e.get("part"))]
        # the parts of this cabinet the cut-outs of the group go through
        # (top under the sink, side behind the end panel), measured against
        # the carrier's board
        if worktop.active(worktop.carrier(obj)):
            t = worktop.carrier(obj)
            for m in worktop.group(obj):
                list_ += [dict(e, _foreign=True) for e in _cut_outs_load(m)
                          if _ap_part(e.get("part"))]
    if not list_:
        return parts
    out = list(parts)
    for nr, e in enumerate(list_, start=1):
        part = e.get("part")
        host = t if e.get("_foreign") else obj
        if e.get("_foreign"):
            # board of the carrier, in the system of this cabinet
            if part == "worktop":
                board_box = outer = worktop.box_in_pl(t, obj)
            else:
                d = CP.offset(obj, t)
                own = [b for b in (CP.box_of(p) for p in CP.build_list(t) if p.get("part_id") == part) if b]
                cores = [b for b in (CP.box_of(p) for p in CP.build_list(t) if p.get("part_id") == part
                                     and p.get("type") != "lipping") if b]
                if not cores:
                    continue
                board_box = CP._shift(tuple((min if k % 2 == 0 else max)(b[k] for b in cores)
                                            for k in range(6)), d)
                outer = CP._shift(tuple((min if k % 2 == 0 else max)(b[k] for b in own)
                                        for k in range(6)), d)
            if not board_box:
                continue
        else:
            board = next((p for _sh, p in out if p.get("part_id") == part
                          and p.get("type") != "lipping" and _world_box(p)), None)
            if board is None:
                if str(part or "").startswith("end_panel_"):
                    # the end panel no longer exists (here): the cut-out rests until it is
                    # back
                    _report(_tr("[{0}] Cut-out {1}: without {2}, it rests.").format(obj.Label, nr, part_names.name(part)) + "\n")
                else:
                    _report(
                        _tr("[{0}] Cut-out {1}: board {2!r} not found").format(obj.Label, nr, part) + "\n")
                continue
            # Board including edge band (strips with the same part_id)
            own = [_world_box(p) for _sh, p in out if p.get("part_id") == part]
            own = [bx for bx in own if bx]
            outer = tuple((min if k % 2 == 0 else max)(bx[k] for bx in own)
                          for k in range(6)) if own else None
            # the whole board: a split worktop counts as one
            cores = [_world_box(p) for _sh, p in out if p.get("part_id") == part
                     and p.get("type") != "lipping" and _world_box(p)]
            board_box = tuple((min if k % 2 == 0 else max)(bx[k] for bx in cores) for k in range(6))
        its = CP.items(host, part, obj, [p for _sh, p in out])
        pr, hit = CP.ordered(e, part, its, board_box, outer, divider=bool(e.get("_divider")))
        if pr is None:
            continue
        cut = set(cut_out.resolve(e, part, hit))
        mine = {CP.token(host, obj, p.get("part_id")) for _sh, p in out}
        if not (cut & mine):
            continue
        if len(cut) == 1:
            # only the board itself: the prism only through its thickness
            pr = cut_out.prism(dict(e, through="part"), board_box, board_box, outer)
            if pr is None:
                continue
        try:
            body = _cut_out_body(pr)
        except Exception as ex:
            _report(_tr("[{0}] Cut-out {1}: {2}").format(obj.Label, nr, ex) + "\n")
            continue
        kb = body.BoundBox
        for i, (sh, p) in enumerate(out):
            if sh is None or not sh.BoundBox.intersect(kb):
                continue
            if CP.token(host, obj, p.get("part_id")) not in cut:
                continue
            cut_ = sh.common(body)
            if cut_.Volume < 1e-3:
                continue
            new = sh.cut(body)
            # p is the same entry as in the build list: note it there
            # directly
            if p.get("type") != "lipping":
                wb = _world_box(p)
                sb = cut_.BoundBox
                n = cut_out.normal(wb) if wb else None
                through = True
                if wb and n:
                    i_n = ("x", "y", "z").index(n)
                    lo, hi = (sb.XMin, sb.XMax) if n == "x" else (
                        (sb.YMin, sb.YMax) if n == "y" else (sb.ZMin, sb.ZMax))
                    through = (hi - lo) >= (wb[2 * i_n + 1] - wb[2 * i_n]) - 0.05
                f = cut_out.local(p, (sb.XMin, sb.XMax, sb.YMin, sb.YMax, sb.ZMin, sb.ZMax),
                                  pr, through)
                if f:
                    f["nr"] = nr
                    p["cut_outs"] = list(p.get("cut_outs") or []) + [f]
            out[i] = (new, p)
    return out


def _runners_holes_3d(obj):
    """Cylinder Ø5 x 13 per runner hole (part_features.
    runners_holes_world), from the face into the board."""
    import actro_calc
    import part_features
    try:
        list_ = json.loads(getattr(obj, "BuildList", "") or "[]")
    except (ValueError, TypeError):
        return []
    r, t = actro_calc.RUNNER_DRILL_D / 2.0, actro_calc.RUNNER_DRILL_DEPTH
    out = []
    for b in part_features.runners_holes_world(list_):
        start = FreeCAD.Vector(b["x"] - (t if b["direction"] < 0 else 0.0), b["y"], b["z"])
        out.append(Part.makeCylinder(r, t, start, FreeCAD.Vector(1, 0, 0)))
    return out


def _outer_face(strip, core):
    """Index of the strip's face that looks away from its board (the face
    you see): the normal along the strip's thin axis, pointing away from
    the board's centre."""
    bs, bc = strip.BoundBox, core.BoundBox
    sizes = (bs.XLength, bs.YLength, bs.ZLength)
    axis = sizes.index(min(sizes))
    away = (bs.Center - bc.Center)[axis]
    best, best_v = None, 0.0
    for i, f in enumerate(strip.Faces):
        try:
            n = f.normalAt(*f.Surface.parameter(f.CenterOfMass))
        except Exception:
            continue
        v = n[axis] * (1.0 if away >= 0 else -1.0)
        if v > best_v + 1e-6:
            best, best_v = i, v
    return best if best_v > 0.9 else None


def _edge_faces_store(o, parts):
    """Remember on a board's 3D object which face of the compound is the
    outer face of which edge strip (hidden EdgeFaces: [[face, edge]]), for
    the edge colour indicator (user 2026-12-23)."""
    if o is None:
        return
    real = [(sh, p) for sh, p in parts if sh is not None]
    core = next((sh for sh, p in real if p.get("type") != "lipping"), None)
    out, offset = [], 0
    for sh, p in real:
        if core is not None and p.get("type") == "lipping" and p.get("edge"):
            i = _outer_face(sh, core)
            if i is not None:
                out.append([offset + i, p["edge"]])
        offset += len(sh.Faces)
    text = json.dumps(out)
    if not hasattr(o, "EdgeFaces"):
        if not out:
            return
        o.addProperty("App::PropertyString", "EdgeFaces", "Base", "Outer faces of the edge strips (internal)")
        o.setEditorMode("EdgeFaces", 2)
    if o.EdgeFaces != text:
        o.EdgeFaces = text


def _edge_indicators(o, vo, list_, tid):
    """Only the outer face of an edge strip in its decor colour, when that
    colour differs from the board's (user 2026-12-23: an indicator, the
    strip stays part of the board's object). Without one: one colour."""
    import decor_color
    faces = json.loads(getattr(o, "EdgeFaces", "") or "[]")
    n = len(o.Shape.Faces) if faces else 0
    base = tuple(vo.ShapeColor[:3])
    marks = {}
    for face, edge in faces:
        strip = next((p for p in list_ if p.get("part_id") == tid and p.get("type") == "lipping"
                      and p.get("edge") == edge), None)
        c = decor_color.color(strip.get("decor")) if strip else None
        if c is not None and face < n and tuple(round(x, 3) for x in c) != tuple(round(x, 3) for x in base):
            marks[face] = c
    try:
        if marks:
            # 4th value = opacity in FreeCAD 1.x (1.0 = solid, like _c);
            # 0.0 made the board see-through (user 2026-12-24)
            colors = [tuple(base) + (1.0,)] * n
            for face, c in marks.items():
                colors[face] = tuple(c) + (1.0,)
            vo.DiffuseColor = colors
        elif len(getattr(vo, "DiffuseColor", []) or []) > 1:
            vo.ShapeColor = base           # one colour again
    except Exception:
        pass


def _decor_colors(obj, list_):
    """Child objects (boards, fronts) in the colour of their decor, if it
    has an own colour (decor_color.py, user 2026-12-24). Without one: a
    colour that came from a decor before goes back to the default colour;
    a colour chosen by hand stays. Remembers the set colour on the object
    (hidden property DecorColor)."""
    if not FreeCAD.GuiUp:
        return
    import decor_color
    group = obj.Document.getObject(f"{obj.Name}_Group")
    if group is None:
        return
    per_part = {}
    for p in list_:
        tid = p.get("part_id") or p.get("front_id")
        if tid and p.get("type") not in ("lipping", "door_lipping") and tid not in per_part:
            per_part[tid] = p
    for o in group.Group:
        suffix = getattr(o, "LabelSuffix", None)
        vo = getattr(o, "ViewObject", None)
        if not suffix or vo is None or not hasattr(vo, "ShapeColor"):
            continue
        p = per_part.get(suffix)
        if p is None:
            continue
        fc = decor_color.color(p.get("decor"))
        is_set = getattr(o, "DecorColor", "")
        if fc is not None:
            if not hasattr(o, "DecorColor"):
                o.addProperty("App::PropertyString", "DecorColor", "Base",
                              "Colour from the decor (internal)")
                o.setEditorMode("DecorColor", 2)
            if tuple(round(c, 3) for c in vo.ShapeColor[:3]) != tuple(round(c, 3) for c in fc):
                vo.ShapeColor = fc
            _lights(vo, fc)
            o.DecorColor = ",".join(f"{c:.4f}" for c in fc)
        elif is_set:
            now = ",".join(f"{c:.4f}" for c in vo.ShapeColor[:3])
            if now == is_set:
                vo.ShapeColor = _color(p.get("type", "cabinet"))[:3]
                _lights(vo, None)
            o.DecorColor = ""
        _edge_indicators(o, vo, list_, suffix)


def recolor_all():
    """Every cabinet of the open drawings in its decor colours again (an own
    decor's colour changed); no rebuild."""
    if not FreeCAD.GuiUp:
        return
    for doc in FreeCAD.listDocuments().values():
        for obj in doc.Objects:
            raw = getattr(obj, "BuildList", None)
            if not raw or doc.getObject(f"{obj.Name}_Group") is None:
                continue
            try:
                _decor_colors(obj, json.loads(raw))
            except Exception:
                pass


def light_color(fc):
    """Emission for a decor colour: light decors (white, light grey) glow
    slightly, so they look white in shaded 3D (user 2026-11-26: "pop").
    Rising from a brightness of 0.6, dark decors stay unchanged."""
    if not fc:
        return (0.0, 0.0, 0.0)
    bright = 0.299 * fc[0] + 0.587 * fc[1] + 0.114 * fc[2]
    k = 0.35 * max(0.0, (bright - 0.6) / 0.4)
    return tuple(round(c * k, 4) for c in fc[:3])


def _lights(vo, fc):
    """Emission (light_color) into all materials of the object."""
    em = light_color(fc)
    try:
        mats = list(vo.ShapeAppearance)
        if all(tuple(round(c, 4) for c in m.EmissiveColor[:3]) == em for m in mats):
            return
        for m in mats:
            m.EmissiveColor = em + (0.0,)
        vo.ShapeAppearance = mats
    except Exception:
        pass   # older FreeCAD without ShapeAppearance: only the colour


def _count_stamp(obj, list_):
    """How many connectors really sit per joint (share rule D437): from
    the same positions as 3D and part drawing, onto the entry (count,
    name), so the hardware list is right."""
    import connector_catalog as VK
    all_ = [p for p in list_ if p.get("type") == "connectors"]
    panels = connectors.panel_geometry(obj)
    s = float(getattr(obj, "CabinetThickness", 19) or 19)
    h = float(getattr(obj, "Height", 0) or 0)
    depth = float(getattr(obj, "Depth", 0) or 0)
    depths = connectors.depths_ranges(obj, list_)
    for p in all_:
        if p.get("category") == "shelf":
            continue
        values = connectors.resolve(obj, p)
        if VK.without(values.get("type")) or VK.hole_row(values.get("type")):
            continue
        if p.get("kink"):
            lg = {"joint_gap": tuple(p["kink"]["joint_gap"])}
        else:
            lg = connector_section.location(p, panels, s, h, all_,
                                       connector_section.corner_joint(obj, p["joint_id"]), depths)
        if lg is None:
            continue
        n = len(connector_section.positions(values, lg, depth)[0])
        if n != p.get("count"):
            p["count"] = n
            p["label"] = _connector_label(values, n)


def _kink_joint(parts):
    """Joint "Top – top sloped" in the mitre at the kink (D434
    R1): only if both pieces are there. Kink line from roof_slope
    (part "top sloped", "kink"), joint gap = the depth both share.
    World height like the other builder joints (connectors.ins_cabinet_system)."""
    import roof_slope
    sloped = next(((sh, p) for sh, p in parts if sh is not None and p.get("type") == "cabinet"
                    and p.get("part_id") == roof_slope.LID_SLOPED and p.get("kink")), None)
    straight = next((sh for sh, p in parts if sh is not None and p.get("type") == "cabinet"
                   and p.get("part_id") == "top"), None)
    if sloped is None or straight is None:
        return None
    k = dict(sloped[1]["kink"])
    a, b = sloped[0].BoundBox, straight.BoundBox
    # Joint along the kink: slope at the side (axis 0) in the depth,
    # slope at the back (axis 1, R6) in the width
    if k.get("axis") == 1:
        f0, f1 = max(a.XMin, b.XMin), min(a.XMax, b.XMax)
        pos = ((f0 + f1) / 2.0, k["outer"][1])
    else:
        f0, f1 = max(a.YMin, b.YMin), min(a.YMax, b.YMax)
        pos = tuple(k["outer"])
    if f1 - f0 < 1.0:
        return None
    k["joint_gap"] = [round(f0, 3), round(f1, 3)]
    return {"joint_id": connectors.KINK_ID, "category": "cabinet",
            "label": _tr("Top – top sloped"), "panels": (roof_slope.LID_SLOPED, "top"),
            "pos": pos, "kink": k, "mitre": True}


def _sloped_sides_joints(obj, parts, kink):
    """Slope at the back, corner cut off (D436 B): the sloped top piece
    gets its own joints to the sides ("corner_top_left#slope"): its own
    type and its own values (D440, user 2026-11-26: 1 on one piece must
    not change the other), cabinet default; positions from its own edges,
    along the slope. The construction of the corner (side through / top
    through) still applies (rails.corner_basis). World height like the
    other builder joints."""
    import roof_slope
    if not kink or kink["kink"].get("axis") != 1:
        return []
    da = {p.get("part_id") for sh, p in parts if sh is not None and p.get("type") == "cabinet"}
    z = float(kink["kink"]["outer"][1])
    out = []
    for short, side, x in (("left", "side_left", 0.0), ("right", "side_right", float(obj.Width))):
        if side not in da:
            continue
        out.append({"joint_id": f"corner_top_{short}#slope", "category": "cabinet",
                    "label": f"{part_names.name(roof_slope.LID_SLOPED)} – {part_names.name(side)}",
                    "panels": (roof_slope.LID_SLOPED, side), "pos": (x, z)})
    return out


def _connector_label(values, count):
    if connector_catalog.glue(values.get("type")):
        return _tr("Connectors: glued only")
    if connector_catalog.without(values.get("type")):
        return _tr("Connectors: none")
    return _tr("Connectors: {0} ({1}x)").format(connectors.designation(values), count)


def _shelf_support_stamp(obj, list_):
    """Shelf support pins (type with a hole row): per shelf and side as many
    as depth rows, at their y. The rows come from shelf_supports.rows
    (one truth, D417) and are then stored on the connector entry
    ("rows_y"), so 3D, build list and connector page read the same."""
    import shelf_supports
    import connector_catalog
    rows = shelf_supports.rows(obj, list_)
    for p in list_:
        if p.get("type") != "connectors" or not connector_catalog.hole_row(p.get("connector_kind")):
            continue
        ys = rows.get(p.get("joint_id")) or []
        p["rows_y"] = [round(float(y), 1) for y in ys]
        p["count"] = len(ys)
        p["label"] = _connector_label({"type": p["connector_kind"],
                                       "size": p.get("connector_size", "")}, len(ys))


def _lid_plane_stamp(obj, list_):
    """Sloped top (roof slope, D425): the plane of its top face
    [c0, gx, gy, t_v] (z = c0 + gx*x + gy*y from the cabinet bottom, t_v =
    vertical thickness) onto every joint at the top. 3D and part drawings
    put the connectors on the real top with it (connector_section.location
    "plane"). Source is the finished top in the build list (bounds)."""
    import hinge_calc
    import roof_slope
    # the sloped top: whole ("Deckel") or the sloped piece next to the
    # straight one if the slope only cuts off the corner ("top sloped")
    plane = None
    for lid in list_:
        if lid.get("part_id") not in ("top", roof_slope.LID_SLOPED) \
                or lid.get("type") != "cabinet" \
                or not isinstance((lid.get("bounds") or {}).get("z"), (list, tuple)):
            continue
        r = lid["bounds"]
        n, o = [float(v) for v in r["z"]], [float(v) for v in r["o"]]
        d = float((r.get("size") or [0, 0, lid.get("d", 0)])[2])
        if 1e-6 < n[2] < 1.0 - 1e-6:
            uk = hinge_calc.cabinet_uk_z(obj)
            p_top = [o[i] + n[i] * d for i in range(3)]
            gx, gy = -n[0] / n[2], -n[1] / n[2]
            c0 = p_top[2] - gx * p_top[0] - gy * p_top[1] - uk
            plane = [round(c0, 3), round(gx, 6), round(gy, 6), round(d / n[2], 3)]
            break
    for p in list_:
        if p.get("type") != "connectors":
            continue
        if plane and ("top" in (p.get("panels") or ())
                      or roof_slope.LID_SLOPED in (p.get("panels") or ())):
            p["lid_plane"] = plane
        else:
            p.pop("lid_plane", None)


def connector_body(obj, connector_parts=None):
    """[(joint, values, body)] of all connector bodies in cabinet
    coordinates (box with plinth, as in 3D). Without connector_parts from
    the build list. Also for the click into 3D (editor: "Dahinter")."""
    import json as _json
    import hinge_calc
    if connector_parts is None:
        try:
            connector_parts = [p for p in _json.loads(getattr(obj, "BuildList", "") or "[]")
                               if p.get("type") == "connectors"]
        except (ValueError, TypeError):
            return []
    panels = connectors.panel_geometry(obj)
    s = float(getattr(obj, "CabinetThickness", 19) or 19)
    h = float(getattr(obj, "Height", 0) or 0)
    depth = float(getattr(obj, "Depth", 0) or 0)
    depths = connectors.depths_ranges(obj)
    # Connector data counts from the cabinet bottom, the 3D stands on the
    # plinth: here (and only here) it is added
    uk = hinge_calc.cabinet_uk_z(obj)
    out = []
    for j in connector_parts:
        if j.get("kink"):
            # Mitre at the kink (D434)
            values = connectors.resolve(obj, j)
            for k in connector_section.kink_body(values, j["kink"], depth):
                x0, y0, z0, x1, y1, z1 = k["box"]
                k["box"] = (x0, y0, z0 + uk, x1, y1, z1 + uk)
                out.append((j, values, k))
            continue
        lg = connector_section.location(j, panels, s, h, connector_parts,
                                   connector_section.corner_joint(obj, j["joint_id"]), depths)
        if lg is None:
            continue
        values = connectors.resolve(obj, j)
        for k in connector_section.body_3d(values, lg, depth):
            x0, y0, z0, x1, y1, z1 = k["box"]
            k["box"] = (x0, y0, z0 + uk, x1, y1, z1 + uk)
            out.append((j, values, k))
    return out


def _connector_body(k):
    """Like _connector_body_raw, at a sloped top tilted with it about the
    middle of the body (k["incline"] = (axis, deg), D425)."""
    sh = _connector_body_raw(k)
    n = k.get("incline")
    if n and sh is not None:
        x0, y0, z0, x1, y1, z1 = k["box"]
        axis = FreeCAD.Vector(1, 0, 0) if n[0] == "x" else FreeCAD.Vector(0, 1, 0)
        sh.rotate(FreeCAD.Vector((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2), axis, n[1])
    return sh


def _connector_body_raw(k):
    """Part shape of a connector body from connector_section.kink_body/bodies:
    cylinder, cuboid or flat with round ends (compound without boolean, fast)."""
    x0, y0, z0, x1, y1, z1 = k["box"]
    ausd = {"x": x1 - x0, "y": y1 - y0, "z": z1 - z0}
    middle = {"x": (x0 + x1) / 2, "y": (y0 + y1) / 2, "z": (z0 + z1) / 2}
    direction = {"x": FreeCAD.Vector(1, 0, 0), "y": FreeCAD.Vector(0, 1, 0),
                "z": FreeCAD.Vector(0, 0, 1)}

    def cylinder(axis, r, length, basis):
        return Part.makeCylinder(r, length, FreeCAD.Vector(*basis), direction[axis])

    def point(**w):
        return tuple(w.get(a, middle[a]) for a in ("x", "y", "z"))

    if k["shape"] == "cylinder":
        a = k["axis"]
        across = [ausd[b] for b in "xyz" if b != a]
        first = {"x": x0, "y": y0, "z": z0}[a]
        return cylinder(a, min(across) / 2, ausd[a], point(**{a: first}))
    if k["shape"] == "stadium" and k.get("round"):
        # long = along the joint (lying y, on a standing rail z, round
        # X), round = into the boards, thin = the thickness of the biscuit
        long, round_ = k.get("axis") or "y", k["round"]
        thin = next(a for a in "xyz" if a not in (long, round_))
        r = min(ausd[round_], ausd[long]) / 2
        start = {"x": x0, "y": y0, "z": z0}
        end = {"x": x1, "y": y1, "z": z1}
        parts = []
        if ausd[long] > 2 * r + 0.01:
            dim = dict(ausd, **{long: ausd[long] - 2 * r})
            box = Part.makeBox(dim["x"], dim["y"], dim["z"])
            corner = dict(start, **{long: start[long] + r})
            box.translate(FreeCAD.Vector(corner["x"], corner["y"], corner["z"]))
            parts.append(box)
        for c in (start[long] + r, end[long] - r):
            parts.append(cylinder(thin, r, ausd[thin], point(**{thin: start[thin], long: c})))
        return Part.makeCompound(parts)
    box = Part.makeBox(ausd["x"], ausd["y"], ausd["z"])
    box.translate(FreeCAD.Vector(x0, y0, z0))
    return box


def _color(typ):
    """typ = part category, set explicitly per part by the builders
    (see parts.append(..., "type": ...) in geometry_builder etc.).
    Replaces the earlier label text detection (fragile for interior parts,
    e.g. "Schubkasten Front" did not match a "door" prefix)."""
    return _COLORS.get(typ, _COLORS["cabinet"])


# ── Visibility groups ─────────────────────────────────────────────────────
# Maps part types to the show/hide properties. Adding a new hideable
# category later = 1 new bool property + 1 entry here, no new matching
# logic needed.
_VISIBILITY_GROUPS = [
    ("ShowFronts",     _FRONTS_TYPES),
    ("ShowFillers", {"filler"}),
]


def _hidden(typ, obj):
    for prop, types in _VISIBILITY_GROUPS:
        if typ in types and not bool(getattr(obj, prop, True)):
            return True
    return False


class CabinetFeature:

    def __init__(self, obj, kind=None):
        # every property comes from one table, with values from the settings;
        # values that depend on others follow the editor's rules (model.py)
        fields.create(obj)
        if kind:
            # base / tall / wall: the kind's own start values (sizes, top,
            # hanging), cabinet_kinds.py
            import cabinet_kinds
            for p, v in cabinet_kinds.start_values(kind).items():
                setattr(obj, p, v)
        import model
        model.start_rules(obj)
        import file_format
        file_format.stamp(obj)
        file_format.cut_token(obj)
        obj.Proxy = self

    def execute(self, obj):
        # Collect the notes of this rebuild (S4, W1g): the editor shows them
        import messages
        messages.begin(obj.Name)
        try:
            self._execute(obj)
        finally:
            messages.end()

    def _execute(self, obj):
        try:
            # Roof slope (D245): a following cabinet reaches up to the ceiling at
            # the front, the height comes from the slope of the file
            import roof_slope
            expected = roof_slope.expected_height(obj)
            if expected is not None and expected > 0 and abs(float(obj.Height) - expected) > 0.05:
                obj.Height = expected
            if roof_slope.crosses(obj):
                _report(
                    _tr("[{0}] Two roof slopes meet above this cabinet. Only the lower one counts.").format(obj.Label) + "\n"
                    )
            if roof_slope.wrong_around(obj):
                _report(
                    _tr("[{0}] The roof slope falls to the front here. The cabinet does not follow it like this. "
                        "Please place it with its back to the wall with the slope.").format(obj.Label) + "\n"
                    )
            shapes, parts     = build_cabinet_shapes(obj)
            a_shapes, a_parts = build_cover_panels_shapes(obj)
            s_shapes, s_parts = build_plinth_shapes(obj)

            # each position its own type (D21): both builders only build theirs
            pl_shapes, pl_parts = build_filler_shapes(obj)
            fpl_shapes, fpl_parts = build_front_filler_shapes(obj)
            p_shapes, p_parts = pl_shapes + fpl_shapes, pl_parts + fpl_parts

            # Interior fronts (tagged additively by front_id, see
            # interior_builder._front_id_create) are, like the doors below, NOT
            # mixed into the compound, but kept as their own persistent objects
            # (continuation of phase 1, see memory project_schrankdesigner_multiobject).
            #
            # Structure parts (sides/bottoms/back panel/loose shelves/divider
            # side/divider board/shelf/outer side, tagged additively by part_id,
            # see geometry_builder.add()/interior_builder's node build/the old
            # AussenseitenBuilder) are likewise NO LONGER mixed into the compound,
            # but also kept as their own persistent objects (2026-08-22, user
            # request: "cabinet parts... sides, bottoms, divider boards, back panels",
            # outer side added the same day; it can need its own material/holes,
            # just like a front).
            # Plinth/filler (part_id since 2026-09-28, see plinth_builder.py/
            # filler_builder.py/front_filler_builder.py) now go through this split
            # THE SAME WAY; before, they were the only two categories still stuck in
            # the compound (user wanted consistency with sides/bottoms/back panel/
            # outer side, which are already their own objects).
            #
            # What is left (neither front_id nor part_id) is normally empty after
            # this migration; kept in the compound defensively anyway, in case an
            # untagged part slips through.
            raw_shapes   = shapes + a_shapes + s_shapes + p_shapes
            raw_parts    = parts  + a_parts  + s_parts  + p_parts
            ia_raw       = [(sh, p) for sh, p in zip(raw_shapes, raw_parts) if "front_id" in p]
            # connector_joint stubs (shelf/loose shelf supports, tagged additively
            # from geometry_builder.py/interior_builder.py, see connectors.py) are
            # pure metadata, not panels; their own category, pulled out before the
            # part_id split.
            connector_joint_raw = [p for sh, p in zip(raw_shapes, raw_parts)
                                    if p.get("type") == "connector_joint"]
            structure_raw = [(sh, p) for sh, p in zip(raw_shapes, raw_parts)
                             if "front_id" not in p and p.get("type") != "connector_joint"
                             and "part_id" in p]
            rest         = [(sh, p) for sh, p in zip(raw_shapes, raw_parts)
                             if "front_id" not in p and p.get("type") != "connector_joint"
                             and "part_id" not in p]
            shapes = [sh for sh, _ in rest]
            parts  = [p  for _, p  in rest]

            # TuerBuilder removed (2026-09-05): it was completely inert for the real
            # workflow (door count never set, door rows fixed at 1, compartment types
            # never filled). All fronts/doors go through the interior tab
            # (_update_interior_fronts).
            t_shapes, t_parts = [], []

            # Outer side and filler/front filler take the same space on the same
            # side (both directly next to the cabinet, X<0 left or X>width right,
            # see the old AussenseitenBuilder and filler_builder.py/
            # front_filler_builder.py): no sensible construction goal, but
            # technically possible to set. As with the door/back panel overlap
            # (2026-08-22, see memory project_schrankdesigner_multiobject) the user
            # decided: soft warning instead of hiding the option, it can explain
            # what to change.
            if any(t != "none" for t in fillers.all_(obj).values()):
                if getattr(obj, "CoverPanelLeft", False) and fillers.typ(obj, "left") != "none":
                    _report(
                        _tr("[{0}] Outer side left AND filler left active: both take the same place left of the "
                            "cabinet (switch one of them off).").format(obj.Label) + "\n"
                        )
                if getattr(obj, "CoverPanelRight", False) and fillers.typ(obj, "right") != "none":
                    _report(
                        _tr("[{0}] Outer side right AND filler right active: both take the same place right of the "
                            "cabinet (switch one of them off).").format(obj.Label) + "\n"
                        )

            # Doors (type in _FRONTS_TYPES) are NOT mixed into the compound,
            # but kept as their own persistent Front_N objects (migration to
            # multi-part cabinets, see memory project_schrankdesigner_multiobject,
            # phase 1). t_shapes/t_parts are always empty since TuerBuilder was
            # removed (2026-09-05); the Front_N path stays for _update_fronts
            # anyway. Outer side/plinth/filler are now all filtered out completely
            # by part_id (see above), deliberately no longer included here;
            # `shapes`/`parts` at this point is only `rest` (normally empty, see the
            # comment above at the split).
            all_shapes = shapes
            all_parts  = parts

            # Visibility filter (ShowFronts/ShowFillers): hidden categories are
            # removed completely here, both from the shape and from the build list
            # (= a real configuration variant, not only visual hiding).
            filtered = [(sh, p) for sh, p in zip(all_shapes, all_parts)
                         if not _hidden(p.get("type", "cabinet"), obj)]
            vis_shapes = [sh for sh, p in filtered]
            vis_parts  = [p for sh, p in filtered]

            door_filtered = [(sh, p) for sh, p in zip(t_shapes, t_parts)
                               if not _hidden(p.get("type", "cabinet"), obj)
                               and sh is not None]

            # Do NOT drop sh here when None (unlike door_filtered above): hardware
            # entries of an interior front are deliberately pure build list
            # placeholders without geometry and must still end up in the build list
            # (hinges come from hinge_calc.build_list_entries below).
            ia_filtered = [(sh, p) for sh, p in ia_raw
                             if not _hidden(p.get("type", "cabinet"), obj)]

            # Structure parts currently have no visibility group of their own
            # (_VISIBILITY_GROUPS), so the filter is practically a no-op here;
            # passed through consistently anyway like the other categories, in case
            # one is added later.
            structure_filtered = [(sh, p) for sh, p in structure_raw
                                   if not _hidden(p.get("type", "cabinet"), obj)]

            # Clean up old child objects (migration from a previous version)
            if hasattr(obj, "ChildNames"):
                for name in list(obj.ChildNames):
                    old = obj.Document.getObject(name)
                    if old is not None:
                        obj.Document.removeObject(name)
                obj.ChildNames = []

            self._update_fronts(obj, door_filtered)
            # Roof slope left/right: doors sloped at the top (step 3c)
            ia_filtered = roof_slope.fronts_apply(
                obj, ia_filtered, lambda t: _report(t + "\n"))
            self._update_interior_fronts(obj, ia_filtered)
            # Cut-outs (user 2026-11-13): only cabinet boards, fronts
            # and drawers do not go through here (D199)
            structure_filtered = _cut_outs_apply(obj, structure_filtered)
            # Worktop around a corner with a mitre (L worktop, D458)
            structure_filtered = _ap_mitre_apply(obj, structure_filtered)
            structure_filtered = _ap_round_apply(obj, structure_filtered)
            # End panel (waterfall) with a mitre (user 2026-11-28)
            structure_filtered = _ap_cut_apply(obj, structure_filtered)
            # Roof slope: cut the boards at the ceiling plane (D247 step 2)
            structure_filtered = roof_slope.apply(
                obj, structure_filtered, lambda t: _report(t + "\n"))
            self._update_structure_parts(obj, structure_filtered)

            # Mitre at the kink (corner cut off): its own joint between
            # the straight and the sloped top (D432/D434)
            kink = _kink_joint(structure_filtered)
            connector_parts = self._connector_parts(
                obj, connector_joint_raw + ([kink] if kink else [])
                + _sloped_sides_joints(obj, structure_filtered, kink))

            # Some parts are pure build list entries without geometry
            # (e.g. hinge, SK Englisch, see interior_builder.py); there a None
            # placeholder stands instead of a shape.
            real_shapes = [sh for sh in vis_shapes if sh is not None]

            if real_shapes:
                obj.Shape = Part.makeCompound(real_shapes)
            else:
                # Since the plinth/filler migration (2026-09-28, see above)
                # `real_shapes` is practically ALWAYS empty: all categories
                # (sides/bottoms/back panel/outer side/plinth/filler) now go through
                # their own child objects, `obj`'s own shape stays an empty compound.
                # Without this explicit emptying obj.Shape would keep the shape of an
                # EARLIER recompute (e.g. a document saved before one of these
                # migrations that still had real compound geometry): stale geometry,
                # not a real empty state.
                obj.Shape = Part.makeCompound([])

                # No DiffuseColor here: the empty compound has no faces, and
                # setting an empty colour list aborted FreeCAD 26.3 (Flatpak,
                # Fedora, crash report 2026-12-26: "Fatal Python error: Aborted").
                if FreeCAD.GuiUp:
                    # Transparency>0 on THIS compound (cabinet/lipping/back panel/...)
                    # was tried and dropped (2026-08-20): in Coin3D it makes the WHOLE
                    # compound shape messily transparent, because opaque and partly
                    # transparent faces in one shape/ViewObject are not rendered cleanly
                    # apart. This NO LONGER affects the fronts themselves: since the
                    # multi-part cabinet migration they are their own objects
                    # (Front_N/IAFront_N) with their own ViewObject, see FrontsTransparent
                    # below in _update_fronts/_update_interior_fronts.
                    obj.ViewObject.Transparency = 0

            # The build list stays COMPLETE (including doors) for the BOM/cut list
            # exports, regardless of whether the door geometry sits in the compound
            # or in its own Front_N objects.
            _list = (vis_parts + [p for _, p in door_filtered] + [p for _, p in ia_filtered]
                      + [p for _, p in structure_filtered] + connector_parts)
            _shelf_support_stamp(obj, _list)
            _lid_plane_stamp(obj, _list)
            _count_stamp(obj, _list)
            # Scribe per part and edge (user 2026-11-26)
            import scribe as _scribe
            _scribe.stamp(_list, _scribe.read(obj))
            # Worktop around a corner: connectors at the seam (D452)
            try:
                import worktop as _ap
                _list += _ap.connector_stamp(obj, _list)
                _list += _ap.end_panel_hardware(obj, _list)
            except Exception as e:
                FreeCAD.Console.PrintWarning(_tr("[Cabinet] Connectors over the corner skipped: {0}").format(e) + "\n")
            # Hinges and mounting plates (one truth, D383/D387): only here,
            # they avoid the shelves from the finished build (P2)
            if not _hidden("door", obj):
                import hinge_calc
                _list += hinge_calc.build_list_entries(obj, _list)
            # Board material per part: kind + decor, part -> cabinet -> file ->
            # global (part_material, round Y step 2); build list only
            try:
                import part_material
                import project as _Project
                _doc = obj.Document
                part_material.stamp(
                    _list, lambda p: _Project.get(_doc, p, ""),
                    getattr(obj, "CabinetMaterials", "") or "",
                    getattr(obj, "PartMaterials", "") or "")
            except Exception as e:
                FreeCAD.Console.PrintWarning(_tr("[Cabinet] Material per part skipped: {0}").format(e) + "\n")
            obj.BuildList = json.dumps(_list, ensure_ascii=False)
            # Colour per board from its decor (own colour, decor_color.py)
            _decor_colors(obj, _list)
            # 3D connectors AFTER the build list: they read the depths of the
            # boards from it (connectors.depths_ranges); before, they were those
            # of the last recompute (round X)
            self._update_connector_3d(obj, connector_parts)
            self._update_hardware_3d(obj)
            self._update_scribe_3d(obj, _list)
            # Grain in 3D (strokes, display only, user 2026-11-14)
            import grain3d
            grain3d.to_build(obj)

            # Note when a longer side / an overhang hits a door
            # (side_length.door_collisions); blocks nothing, the cabinet dialog and
            # the cut list show the text.
            _coll = json.dumps(side_length.door_collisions(raw_parts), ensure_ascii=False)
            if obj.Collisions != _coll:
                obj.Collisions = _coll

        except Exception as e:
            # with the place in the code: otherwise nobody can find it afterwards
            import os
            import traceback
            way = traceback.extract_tb(e.__traceback__)[-3:]
            FreeCAD.Console.PrintError(f"[CabinetFeature] {obj.Label}: {e} (" + " < ".join(
                f"{os.path.basename(w.filename)}:{w.lineno}" for w in reversed(way)) + ")\n")

    def _update_fronts(self, obj, door_filtered):
        """Keeps persistent Front_N objects (one object per door) instead of
        mixing the door geometry into the compound (phase 1 of the multi-part
        cabinet migration, see memory project_schrankdesigner_multiobject).

        Grouping the flat door_filtered list into single doors: every "door"
        entry starts a new door, following "door_lipping"/"profile" entries
        belong to the same door.

        Note: door_filtered is always empty since TuerBuilder was removed
        (2026-09-05); this method then only clears away any old Front_N
        objects. The real interior fronts go through _update_interior_fronts.
        """
        doc = obj.Document
        group = KO.get_or_create_group(doc, f"{obj.Name}_Group")
        group.Label = _tr("{0} group").format(obj.Label)

        doors = []
        for sh, p in door_filtered:
            if p.get("type") == "door":
                doors.append([sh])
            elif doors:
                doors[-1].append(sh)

        transparency = _FRONT_TRANSPARENCY if getattr(obj, "FrontsTransparent", False) else 0
        active_names = []
        for i, parts in enumerate(doors, start=1):
            name = f"{obj.Name}_Front_{i}"
            active_names.append(name)
            KO.update_child(doc, group, name, Part.makeCompound(parts), _COLORS["door"][:3],
                                  transparency=transparency)

        prefix = f"{obj.Name}_Front_"
        all_possible = [o.Name for o in group.Group if o.Name.startswith(prefix)]
        KO.remove_inactive_children(doc, active_names, all_possible)

    def _update_interior_fronts(self, obj, ia_filtered):
        """Keeps persistent objects for interior fronts (doors/drawer fronts
        from the interior tab, see interior_builder), like _update_fronts
        above, but grouped by front_id instead of "the first door entry starts
        a new door" (the interior system does not have this pattern, see
        memory project_schrankdesigner_multiobject).

        Every front_id group is split into TWO objects, not one (decision
        2026-08-22, see memory; the predecessor of this method had put
        everything into one object here):
          - IAFront_N: front panel + lipping + hinge BOM (type in
            _FRONTS_TYPES): the visible door leaf that opens.
          - IABox_N:   Actro box + spacer + hardware BOM (all other tagged
            types): the inner pull-out system behind it.
        Reason: front and box are structurally and functionally separate
        parts (different Y position, different material/trade); as ONE
        FreeCAD object they could never be selected/edited independently,
        which goes against the actual goal of this whole migration
        (persistent, manual editing of single parts, see
        project_schrankdesigner_multiobject). Side effect: IABox_N gets its
        own colour again (_COLORS["drawer"]) instead of the blanket door
        colour; an improvement of the look, not a goal of its own.
        """
        doc = obj.Document
        group = KO.get_or_create_group(doc, f"{obj.Name}_Group")
        group.Label = _tr("{0} group").format(obj.Label)

        front_groups  = {}
        box_groups = {}
        inserts = []        # solid inserts of grips, only while shown
        for sh, p in ia_filtered:
            fid = p.get("front_id")
            if fid is None:
                continue
            if p.get("type") == "grip_insert":
                if sh is not None:
                    inserts.append((fid, sh))
            elif p.get("type") in _FRONTS_TYPES:
                front_groups.setdefault(fid, []).append((sh, p))
            else:
                box_groups.setdefault(fid, []).append(sh)

        transparency = _FRONT_TRANSPARENCY if getattr(obj, "FrontsTransparent", False) else 0

        active_names = []
        for i, (fid, parts) in enumerate(front_groups.items(), start=1):
            real = [sh for sh, _ in parts if sh is not None]
            if not real:
                # Pure build list front without its own geometry (e.g. a hinge
                # without a front panel shape cannot happen here, but handled
                # defensively like the old behaviour); the BOM entry is still in
                # ia_filtered/build list.
                continue
            name = f"{obj.Name}_IAFront_{i}"
            active_names.append(name)
            front_frame = next((p.get("bounds") for _, p in parts if p.get("bounds")), None)
            # Prefix the label with obj.Label (not only fid); otherwise e.g. two
            # cabinets with a "Section 1 – Door" each collide as labels in the same
            # document, FreeCAD silently appends a "001" and makes the labels
            # unreadable again (found 2026-08-22 when testing with several cabinets
            # in one document).
            KO.update_child(doc, group, name, Part.makeCompound(real),
                                  _COLORS["door"][:3],
                                  label_suffix=fid, display=part_names.front_label(
                                      fid, next((p.get("piece") for _, p in parts if p.get("piece")), None)),
                                  prefix=obj.Label,
                                  transparency=transparency, frame=front_frame,
                                  fine=any(p.get("grip") for _, p in parts))

        # own colour, so it stands out in the front (user 2026-12-21)
        active_inserts = []
        for i, (fid, sh) in enumerate(inserts, start=1):
            import grip3d
            name = f"{obj.Name}_GripInsert_{i}"
            active_inserts.append(name)
            # as a compound: update_child sets the object's placement, which would
            # replace the body's own one (user 2026-12-21: it stood beside the door)
            KO.update_child(doc, group, name, Part.makeCompound([sh]), grip3d.INSERT_COLOR,
                                  label_suffix=f"grip_insert_{i}", display=_tr("Grip insert"),
                                  prefix=obj.Label, transparency=0, fine=True)
        KO.remove_inactive_children(doc, active_inserts, [
            o.Name for o in group.Group if o.Name.startswith(f"{obj.Name}_GripInsert_")])

        prefix = f"{obj.Name}_IAFront_"
        all_possible = [o.Name for o in group.Group if o.Name.startswith(prefix)]
        KO.remove_inactive_children(doc, active_names, all_possible)

        active_names_k = []
        for i, (fid, shapes_list) in enumerate(box_groups.items(), start=1):
            real = [sh for sh in shapes_list if sh is not None]
            if not real:
                # Pure build list front without its own geometry (e.g. "SK
                # Englisch" without a configured Actro system); the BOM entry is still
                # in ia_filtered/build list, but needs no object of its own.
                continue
            name = f"{obj.Name}_IABox_{i}"
            active_names_k.append(name)
            KO.update_child(doc, group, name, Part.makeCompound(real),
                                  _COLORS["drawer"][:3],
                                  label_suffix=f"{fid}_box", display=_tr("{0} (box)").format(part_names.name(fid)),
                                  prefix=obj.Label)

        prefix_k = f"{obj.Name}_IABox_"
        all_possible_k = [o.Name for o in group.Group if o.Name.startswith(prefix_k)]
        KO.remove_inactive_children(doc, active_names_k, all_possible_k)

    def _update_structure_parts(self, obj, structure_filtered):
        """Keeps persistent objects for the cabinet structure parts (sides,
        bottoms/tops including rails, back panel, stop panel, loose shelves,
        plus divider side/divider board/shelf from the interior tree), grouped
        by part_id; like _update_interior_fronts above, only for the
        load-bearing parts instead of the fronts (2026-08-22, user request:
        "cabinet parts... sides, bottoms, divider boards, back panels" more
        important than lipping as its own objects; the lipping still rides
        along on its panel, see below). Plinth/filler/front filler were added
        2026-09-28 (user request: consistency, "die sollten auch Kind-Teile
        sein"): the same grouping-by-part_id machinery, no method of its own
        needed. All plinth feet share ONE part_id ("plinth_feet", see
        plinth_builder.py) and so are automatically merged into ONE child
        object instead of 6 single ones (user request, so the tree does not
        bloat needlessly); the build list still lists every foot on its own.

        Every part_id group bundles a panel WITH its own lipping (user
        decision 2026-08-22: no lipping object of its own, the lipping rides
        along on its panel; unlike the front/box split, where front and box
        were deliberately SEPARATED because they matter on their own; a
        lipping on its own does not). Colour of the group = colour of the
        panel itself (not its lipping), so e.g. a back panel still shows the
        back panel colour and not the lipping colour if the lipping part
        happens to come first in the list.
        """
        doc = obj.Document
        group = KO.get_or_create_group(doc, f"{obj.Name}_Group")
        group.Label = _tr("{0} group").format(obj.Label)

        groups = {}
        for sh, p in structure_filtered:
            tid = p.get("part_id")
            if tid is None:
                continue
            groups.setdefault(tid, []).append((sh, p))

        active_names = []
        for i, (tid, parts) in enumerate(groups.items(), start=1):
            real = [sh for sh, _ in parts if sh is not None]
            if not real:
                continue
            main_typ = next((p.get("type", "cabinet") for _, p in parts
                               if p.get("type") != "lipping"), "cabinet")
            # Representative parts frame of the group = that of the panel itself
            # (not its lipping), like the colour choice above. Only mirrored as a
            # description (see child_objects.update_child).
            main_frame = next((p.get("bounds") for _, p in parts
                                  if p.get("type") != "lipping" and p.get("bounds")),
                                 next((p.get("bounds") for _, p in parts
                                       if p.get("bounds")), None))
            name = f"{obj.Name}_Part_{i}"
            active_names.append(name)
            # Prefix the label with obj.Label (not only tid); otherwise e.g. two
            # cabinets with a "Seite Links" each collide as labels in the same
            # document (see the same reasoning for IAFront/IABox above, found the
            # same day).
            KO.update_child(doc, group, name, Part.makeCompound(real),
                                  _color(main_typ)[:3], label_suffix=tid, display=part_names.name(tid),
                                  prefix=obj.Label,
                                  frame=main_frame)
            _edge_faces_store(doc.getObject(name), parts)

        prefix = f"{obj.Name}_Part_"
        all_possible = [o.Name for o in group.Group if o.Name.startswith(prefix)]
        KO.remove_inactive_children(doc, active_names, all_possible)

    def _update_scribe_3d(self, obj, list_):
        """Scribe pieces in 3D (user 2026-11-26): one child object
        "<cabinet> – Anschnitt", red and half see-through, only while
        "Anschnitt zeigen" is on (file)."""
        import scribe
        doc = obj.Document
        group = KO.get_or_create_group(doc, f"{obj.Name}_Group")
        name = f"{obj.Name}_Scribe"
        active = []
        if scribe.in_3d(doc, obj):
            sh = scribe.body(list_)
            if sh is not None:
                active.append(name)
                KO.update_child(doc, group, name, sh, scribe.COLOR,
                                      label_suffix=_tr("Scribe"), prefix=obj.Label,
                                      transparency=scribe.TRANSPARENCY)
        KO.remove_inactive_children(doc, active, [o.Name for o in group.Group if o.Name == name])

    def _update_hardware_3d(self, obj):
        """Hardware in 3D (D312 a): one child object per kind "<cabinet> –
        Beschlag ...", only while "Show hardware" is on (file)."""
        import hardware3d
        doc = obj.Document
        group = KO.get_or_create_group(doc, f"{obj.Name}_Group")
        prefix = f"{obj.Name}_Hardware_"
        active = []
        if hardware3d.in_3d(doc):
            texts = {"cup": _tr("Cup hinges"), "board": _tr("Mounting plates"), "runner": _tr("Runners"),
                     "hole": _tr("Holes hardware"), "dowel": _tr("Hinge dowels")}
            try:
                per = hardware3d.body(obj)
            except Exception as e:
                FreeCAD.Console.PrintWarning(_tr("[{0}] Hardware in 3D: {1}").format(obj.Label, e) + "\n")
                per = {}
            for key, list_ in per.items():
                name = prefix + key
                active.append(name)
                KO.update_child(doc, group, name, Part.makeCompound(list_),
                                      hardware3d.COLORS[key],
                                      label_suffix=_tr("Hardware {0}").format(texts[key]), prefix=obj.Label)
        all_ = [o.Name for o in group.Group if o.Name.startswith(prefix)]
        KO.remove_inactive_children(doc, active, all_)

    def _update_connector_3d(self, obj, connector_parts):
        """Connectors as simple bodies (N2): one child object per type
        "<cabinet> – Verbinder <type>", only while "Verbinder im 3D zeigen"
        is on; then the whole cabinet is see-through. Off: objects gone,
        own see-through taken back. Shapes from connector_section bodies,
        the same positions as the part drawings."""
        doc = obj.Document
        group = KO.get_or_create_group(doc, f"{obj.Name}_Group")
        prefix = f"{obj.Name}_Connector_"
        at = connectors.in_3d(doc)
        active_names = []
        if at:
            per_typ = {}
            for j, values, k in connector_body(obj, connector_parts):
                # the dowel beside a screw/Minifix in the colour of the dowels
                key = "screw" if k["role"] == "screw" else "dowel" if k.get("beside") else values["type"]
                per_typ.setdefault(key, []).append(_connector_body(k))
            order = list(_CONNECTOR_COLORS)
            for key in sorted(per_typ, key=order.index):
                name = prefix + str(order.index(key) + 1)
                active_names.append(name)
                text = _tr("Screws") if key == "screw" else connector_catalog.label(key)
                KO.update_child(doc, group, name, Part.makeCompound(per_typ[key]),
                                      _CONNECTOR_COLORS[key],
                                      label_suffix=f"connector_{key}", prefix=obj.Label,
                                      display=_tr("Connector {0}").format(text))
            # Runner holes (round Y step 4, user 2026-11-13): Ø5 x 13 as
            # cylinders in the board, own colour
            body = _runners_holes_3d(obj)
            if body:
                name = prefix + "Runners"
                active_names.append(name)
                KO.update_child(doc, group, name, Part.makeCompound(body),
                                      _RUNNERS_COLOR, label_suffix=_tr("Holes runner"),
                                      prefix=obj.Label)
        all_ = [o.Name for o in group.Group if o.Name.startswith(prefix)]
        KO.remove_inactive_children(doc, active_names, all_)

        if FreeCAD.GuiUp:
            for o in group.Group:
                if o.Name.startswith(prefix) or not hasattr(o, "ViewObject") \
                        or o.ViewObject is None or not hasattr(o.ViewObject, "Transparency"):
                    continue
                if at:
                    o.ViewObject.Transparency = _CONNECTOR_SEE_THROUGH
                elif o.ViewObject.Transparency == _CONNECTOR_SEE_THROUGH:
                    o.ViewObject.Transparency = 0

    def _connector_parts(self, obj, connector_joint_stubs):
        """Resolves type/count for all joints (fixed corners from
        connectors.enumerate_cabinet_joints + additively tagged joints from
        connector_joint_stubs: shelf/loose shelf supports AND, since
        2026-08-26, also divider side/divider board structure joints, see
        interior_builder.py) and builds pure build list entries from them; no
        geometry of their own/no Part_N object, see the connectors.py module
        docstring (resolve-on-read, no sync needed).

        Every joint gets a "pos" (X/Z centre, front view) for the marker
        display (connector_widget.py): additively tagged joints already bring
        their own "pos" from the builder (directly from the geometry known
        anyway, no duplicate position calculation); the corners get it from
        connectors.positions_cabinet_joints(obj)."""
        cabinet_joints = connectors.enumerate_cabinet_joints(obj)
        positions = connectors.positions_cabinet_joints(obj)
        for joint in cabinet_joints:
            joint["pos"] = positions.get(joint["joint_id"])

        # Builder joints come in world height: all connector data counts from
        # the cabinet bottom (connectors.ins_cabinet_system)
        import hinge_calc
        uk = hinge_calc.cabinet_uk_z(obj)
        connector_joint_stubs = [connectors.ins_cabinet_system(p, uk) for p in connector_joint_stubs]
        all_joints = cabinet_joints + connector_joint_stubs
        result = []
        for joint in all_joints:
            values = connectors.resolve(obj, joint)
            count = int(values.get("count", 1))
            entry = {
                "label": _connector_label(values, count),
                "type": "connectors", "joint_id": joint["joint_id"],
                "joint_label": joint.get("label", joint["joint_id"]),
                "category": joint.get("category", "cabinet"),
                "panels": joint.get("panels"),
                "pos": joint.get("pos"), "beam": joint.get("beam"),
                "connector_kind": values["type"], "connector_size": values.get("size", ""),
                "count": count,
                # the chosen type ("dowel_screw"), connector_kind = the part built
                "connector_choice": values.get("family") or values["type"],
                "l": 0, "b": 0, "d": 0,
            }
            if joint.get("across_mm"):                    # rail: cross section (round T)
                entry["across_mm"] = joint["across_mm"]
                entry["inherits"] = joint.get("inherits")
                entry["upright"] = bool(joint.get("upright"))   # round X
            if joint.get("hole_pattern") is not None:      # adjustable shelf: hole pattern
                entry["hole_pattern"] = joint["hole_pattern"]
            if joint.get("inherits"):                       # values of the corner (rail, sloped piece)
                entry["inherits"] = joint["inherits"]
            if joint.get("kink"):                      # mitre at the kink (D434)
                entry["kink"] = joint["kink"]
                entry["mitre"] = True
            result.append(entry)
        return result

    def onChanged(self, obj, prop):
        """Fires on EVERY property change, whether set via the editor dialog or
        directly in the property editor. Updates the override tracking
        (settings.py) here instead of only in the dialog, so direct edits in
        the property editor are also correctly recognised as individually
        overridden."""
        path = ES.CABINET_FIELD_TO_PATH.get(prop)
        if path is not None and hasattr(obj, "Overridden"):
            ES.update_override(obj, prop, path, getattr(obj, prop))

        if hasattr(obj, "AttachedTo"):
            import cabinet_run as _KF
            _KF.react_on_change(obj, prop)

        if prop == "FollowsRoofSlope" and "Restoring" not in obj.State and hasattr(obj, "CustomHeight"):
            # D289 (user 2026-11-17): on -> remember own height, off ->
            # back (deleting the room sets CustomHeight to 0 first: the height
            # stays, D262)
            if obj.FollowsRoofSlope:
                obj.CustomHeight = float(obj.Height)
            elif float(obj.CustomHeight) > 0:
                obj.Height = float(obj.CustomHeight)
                obj.CustomHeight = 0

        # Build list: a filler or similar was added, the outer edge
        # moves (D446)
        if prop in ("RoomWall", "RoomDistance", "RoomFromRight", "RoomFromWall", "RoomTurned",
                    "Depth", "Width", "BuildList", "AttachedTo", "AttachSide") \
                and "Restoring" not in obj.State:
            # at the wall (room step 4): place it again after the change; a
            # change at an attached cabinet can move the whole row off the
            # side wall (user 2026-12-15)
            import room_placement
            first = room_placement.root(obj)
            if int(getattr(first, "RoomWall", 0) or 0) > 0:
                room_placement.later(first)

        if prop in ("Width", "Height", "Depth", "Placement", "PlinthKind", "PlinthHeight", "FootHeight",
                    "WorktopOverhangFront", "WorktopOverhangBack", "WorktopOverhangLeft",
                    "WorktopOverhangRight", "WorktopThickness", "WorktopWith", "Worktop",
                    "WorktopRoundFront", "WorktopRoundCorners", "WorktopRadius",
                    # the worktop's front follows the visible fronts (A1)
                    "DoorPosition", "DoorThickness", "DoorSetback", "InteriorData",
                    # its ends follow filler and outer side (D464, worktop.side_outer;
                    # user 2026-12-15: added afterwards, the worktop stayed short)
                    "FillerKindLeft", "FillerKindRight", "FillerWidth", "FillerOverlap",
                    "CoverPanelLeft", "CoverPanelRight", "CoverPanelThickness") \
                and "Restoring" not in obj.State:
            # under the worktop of another cabinet: that one rebuilds it
            # (step 3, user 2026-11-21); around a corner also the other row
            try:
                import worktop
                t = worktop.carrier(obj)
                if t is not None and prop not in ("WorktopWith", "Worktop"):
                    t.touch()
                for n in worktop.corner_neighbours(obj):
                    n.touch()
                # an outer side ends where the fronts of its row are (user 2026-12-16)
                worktop.outer_sides_follow(obj)
            except Exception:
                pass

        if prop in ("Width", "Height", "Depth", "Placement", "PlinthKind", "PlinthHeight", "FootHeight",
                    "PlinthWholeRow", "FillerTopWholeRow", "FillerKindTop", "FillerKindLeft",
                    "FillerKindRight", "FillerWidth", "FillerThickness", "FillerOverlap",
                    "PlinthSetback", "PlinthFlushFronts",
                    "DoorThickness", "DoorSetback", "CabinetThickness") \
                and "Restoring" not in obj.State:
            # plinth / top filler over the whole row (user 2026-12-29): the
            # carrier builds the piece from the others' values; one tick for
            # the whole row, a cabinet put next to it or given the piece joins
            try:
                import row_pieces
                if prop in ("PlinthWholeRow", "FillerTopWholeRow"):
                    row_pieces.sync(obj, prop)
                else:
                    # a shared value goes to the ticked row; moved next to
                    # a ticked row: joins it (like the worktop)
                    row_pieces.join(obj, prop)
                for m in row_pieces.neighbours(obj):
                    m.touch()
            except Exception:
                pass

        if prop == "Placement" and "Restoring" not in obj.State:
            # Moving does NOT trigger a recompute by itself; in a room with a
            # roof slope the cut depends on the position, though (user
            # 2026-11-17: not always cut after copying/moving)
            try:
                import room
                if room.has_slope(room.read(obj.Document)):
                    obj.touch()
            except Exception:
                pass

        if prop == "Label":
            # Renaming in the tree (Label) does NOT trigger a recompute by itself;
            # _update_fronts would otherwise keep the group labels in sync only on
            # the next geometry change. Update directly here, so a plain rename is
            # visible right away. The same applies to all Front_N/IAFront_N/IABox_N/
            # Part_N children (whose label is "{cabinet label} – {suffix}");
            # otherwise their prefix stays at the state of the last real recompute
            # (found 2026-08-22 in the integration test: create_cabinet() computes
            # once with the default label "Korpus", but an obj.Label set directly
            # afterwards does not trigger a second recompute).
            group = obj.Document.getObject(f"{obj.Name}_Group")
            if group is not None:
                group.Label = _tr("{0} group").format(obj.Label)
                KO.update_labels_prefix(group, obj.Label)

    def __getstate__(self):
        return None

    def __setstate__(self, state):
        return None

    def onDocumentRestored(self, obj):
        # bring an object from an older addon to today's format (file_format.py)
        import file_format
        import fields
        fields.ensure(obj)
        file_format.restore(obj)
        file_format.cut_token(obj)


class CabinetViewProvider:

    def __init__(self, vobj):
        vobj.Proxy = self

    def attach(self, vobj):
        self.Object = vobj.Object

    def getIcon(self):
        import os
        path = os.path.join(os.path.dirname(__file__), "icons", "cabinet.svg")
        return path if os.path.exists(path) else ""

    def updateData(self, fp, prop):
        pass

    def _group(self):
        obj = getattr(self, "Object", None)
        doc = getattr(obj, "Document", None)
        return doc.getObject(f"{obj.Name}_Group") if doc is not None else None

    def claimChildren(self):
        """The cabinet's group shows under the cabinet in the tree (user
        2026-12-14: one line per cabinet at the top). Display only: the
        group stays its own object at the top of the document, nothing in
        the file changes; parts stay clickable."""
        try:
            group = self._group()
        except Exception:
            return []
        return [group] if group is not None else []

    def canDragObjects(self):
        # the group stays under its cabinet
        return False

    def canDropObjects(self):
        return False

    def onChanged(self, vp, prop):
        # the eye on the cabinet shows/hides its parts (the cabinet has no
        # shape of its own); the parts keep their own eyes too
        if prop == "Visibility":
            try:
                # not while a file loads: in older files the cabinet's eye
                # did nothing, it may be off while its parts are shown
                if getattr(getattr(self, "Object", None), "Document", None) is None or \
                        self.Object.Document.Restoring:
                    return
                group = self._group()
                if group is not None and bool(group.Visibility) != bool(vp.Visibility):
                    group.Visibility = bool(vp.Visibility)
            except Exception:
                pass

    def onDelete(self, vobj, subelements):
        """FreeCAD's Delete (R2 point 2, user 2026-12-14): the cabinet takes
        its parts with it, its neighbours are asked about once
        (cabinet_delete). False = cancelled."""
        try:
            import cabinet_delete
            return cabinet_delete.on_delete(vobj.Object)
        except Exception:
            import traceback
            FreeCAD.Console.PrintError("SchrankDesigner delete: " + traceback.format_exc() + "\n")
            return True

    def canDelete(self, obj):
        """A cabinet that this one hangs on may go: the delete above handles
        the link (no "objects might break" question)."""
        import cabinet_delete
        return cabinet_delete.is_cabinet(obj)

    def doubleClicked(self, vobj):
        # Double click (tree or own shape) opens the edit dialog; replaces the
        # edit button in the toolbar (user 2026-11-07).
        import FreeCADGui
        FreeCADGui.Selection.clearSelection()
        FreeCADGui.Selection.addSelection(vobj.Object)
        FreeCADGui.runCommand("SchrankDesigner_CabinetEdit")
        return True

    def __getstate__(self):
        return None

    def __setstate__(self, state):
        return None


def next_name(doc):
    """Name for a new cabinet: one more than the highest number that exists
    (user 2026-11-19: after 18 cabinets came "Korpus011", FreeCAD hands
    out freed numbers again). Like FreeCAD: Cabinet, Cabinet001, ...
    (the word in the UI language)."""
    import re
    base = _tr("Cabinet")
    highest = -1
    for o in getattr(doc, "Objects", []):
        if type(getattr(o, "Proxy", None)).__name__ != "CabinetFeature":
            continue
        m = re.fullmatch(re.escape(base) + r"(\d*)", str(o.Label).strip())
        if m:
            highest = max(highest, int(m.group(1) or 0))
    return base if highest < 0 else f"{base}{highest + 1:03d}"


def create_cabinet(doc=None, kind=None):
    """A new cabinet. kind (base / tall / wall) gives it that kind's start
    values from the settings (cabinet_kinds.py); without a kind it keeps the
    field table's values (scripts, checks)."""
    if doc is None:
        doc = FreeCAD.activeDocument()
    if doc is None:
        doc = FreeCAD.newDocument("Cabinet")

    name = next_name(doc)
    obj = doc.addObject("Part::FeaturePython", "Cabinet")
    CabinetFeature(obj, kind)
    obj.Label = name

    if FreeCAD.GuiUp:
        import FreeCADGui
        CabinetViewProvider(obj.ViewObject)

    doc.recompute()

    if FreeCAD.GuiUp:
        import FreeCADGui
        import view3d
        view3d.at_once("ViewFront", "ViewFit")      # without camera move (speed)

    return obj
