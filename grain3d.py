"""
grain3d.py - show the grain in 3D (cut list step 2, user 2026-11-14,
D216): no real grain, three strokes short/long/short on both faces of
every part, along its grain (parts_list.grain).

File setting grain.in_3d (project.py) like "Verbinder zeigen": one switch
for all cabinets of the file (later also as a toolbar button, D216).
Display only: a Coin node on each cabinet's view (it follows its
placement), no document objects, no rebuild.

lines() is pure (no FreeCAD) and unit tested; show()/update_all() need the
GUI.
"""

import json

import parts_list
import i18n

_tr = i18n.translator("grain3d")

IN_3D_PATH = "grain.in_3d"
NODE_NAME = "SchrankDesignerMaserung"
_DISTANCE = 0.5          # mm in front of the face (no flicker with the face)
_COLOR = (0.18, 0.11, 0.04)


def in_3d(doc):
    import project
    return bool(project.get(doc, IN_3D_PATH, False))


def _next(dims, target, except_=()):
    cand = [i for i in range(3) if i not in except_]
    return min(cand, key=lambda i: abs(dims[i] - target))


def lines(p, grain):
    """Segments [((x, y, z), (x, y, z)), ...] in the cabinet system for a raw
    build list part with bounds {o, x, y, z, dims}: per face three strokes
    along the grain, the middle one long. [] without grain or without
    bounds.

    The dims tell which bounds axis is l and which b (d = the thinnest).
    For square parts (l == b) "along" prefers z, then x, then y -
    side/door/back panel have l = height, bottom/top l = width."""
    r = (p or {}).get("bounds") or {}
    m = r.get("size")
    if grain not in ("along", "across") or not isinstance(m, list) or len(m) != 3:
        return []
    try:
        m = [float(v) for v in m]
        o = [float(v) for v in r["o"]]
        axes = [[float(v) for v in r[k]] for k in ("x", "y", "z")]
        l, b, d = float(p["l"]), float(p["b"]), float(p["d"])
    except (KeyError, TypeError, ValueError):
        return []
    i_d = _next(m, d)
    rest = [i for i in range(3) if i != i_d]
    if abs(m[rest[0]] - m[rest[1]]) < 0.05:
        # square: "along" on z, else x (see above)
        rank = {2: 0, 0: 1, 1: 2}
        i_l = min(rest, key=lambda i: rank[i])
    else:
        i_l = _next(m, l, (i_d,))
    i_b = next(i for i in rest if i != i_l)
    i_g, i_q = (i_l, i_b) if grain == "along" else (i_b, i_l)
    long = min(0.5 * m[i_g], 400.0)
    short = 0.6 * long
    distance = min(0.12 * m[i_q], 25.0)

    def point(t):
        return tuple(o[k] + sum(axes[i][k] * t[i] for i in range(3)) for k in range(3))

    out = []
    for t_d in (-_DISTANCE, m[i_d] + _DISTANCE):
        for offset, length in ((-distance, short), (0.0, long), (distance, short)):
            a, e = [0.0] * 3, [0.0] * 3
            a[i_d] = e[i_d] = t_d
            a[i_q] = e[i_q] = 0.5 * m[i_q] + offset
            a[i_g], e[i_g] = 0.5 * (m[i_g] - length), 0.5 * (m[i_g] + length)
            out.append((point(a), point(e)))
    return out


def segments(obj, visible=None):
    """All segments of a cabinet (cabinet system). visible(key) -> bool: only
    parts whose child object is visible (key = part_id or front_id); all
    without it."""
    try:
        raw = json.loads(getattr(obj, "BuildList", "") or "[]")
    except ValueError:
        return []
    settings = parts_list.grain_settings(obj)
    out = []
    for p in raw:
        if not parts_list.is_board(p):
            continue
        if visible is not None and not visible(p.get("part_id") or p.get("front_id") or ""):
            continue
        out += lines(p, parts_list.part(p, "", settings)["grain"])
    return out


def _group(obj):
    doc = getattr(obj, "Document", None)
    return doc.getObject(f"{obj.Name}_Group") if doc is not None else None


def visibility(obj):
    """key -> bool from the child objects (LabelSuffix = part_id or front_id,
    see child_objects.update_child). Cabinet or group hidden: nothing (user
    2026-11-14: the strokes stayed otherwise)."""
    g = _group(obj)
    if not getattr(obj, "Visibility", True) or (g is not None and not g.Visibility):
        return lambda _s: False
    children = {}
    for c in (getattr(g, "Group", None) or []) if g is not None else []:
        s = getattr(c, "LabelSuffix", "")
        if s:
            children[s] = children.get(s, False) or bool(c.Visibility)
    return lambda s: children.get(s, True)


def _cabinet_to(o):
    """Cabinet of an object (the cabinet itself, its group, a child)."""
    if is_cabinet(o):
        return o
    doc = getattr(o, "Document", None)
    if doc is None:
        return None
    names = [getattr(o, "Name", "")]
    try:
        parent = o.getParentGeoFeatureGroup()
        if parent is not None:
            names.append(parent.Name)
    except Exception:
        pass
    for n in names:
        if n.endswith("_Group"):
            k = doc.getObject(n[:-len("_Group")])
            if k is not None and is_cabinet(k):
                return k
    return None


class _Observer:
    """Visibility of a cabinet, its group or a part changed: redo this
    cabinet's strokes."""

    def slotChangedObject(self, o, prop):
        if prop != "Visibility":
            return
        try:
            k = _cabinet_to(o)
            if k is not None and in_3d(k.Document):
                show(k, True)
        except Exception:
            pass


_OBSERVER = None


def _observe():
    global _OBSERVER
    if _OBSERVER is None:
        import FreeCAD
        _OBSERVER = _Observer()
        FreeCAD.addDocumentObserver(_OBSERVER)


def _root(obj):
    # RootNode only works once pivy is loaded ("No SWIG wrapped library
    # loaded")
    from pivy import coin  # noqa: F401
    vo = getattr(obj, "ViewObject", None)
    return vo.RootNode if vo is not None else None


def _away(root):
    for i in reversed(range(root.getNumChildren())):
        if root.getChild(i).getName() == NODE_NAME:
            root.removeChild(i)


def show(obj, at):
    """Show (at) or remove a cabinet's strokes."""
    root = _root(obj)
    if root is None:
        return
    from pivy import coin
    _away(root)
    _observe()
    s = segments(obj, visibility(obj)) if at else []
    if not s:
        return
    sep = coin.SoSeparator()
    sep.setName(NODE_NAME)
    light = coin.SoLightModel()
    light.model = coin.SoLightModel.BASE_COLOR
    color = coin.SoBaseColor()
    color.rgb = _COLOR
    style = coin.SoDrawStyle()
    style.lineWidth = 2
    pick = coin.SoPickStyle()
    pick.style = coin.SoPickStyle.UNPICKABLE      # clicks go to the part
    coord = coin.SoCoordinate3()
    coord.point.setValues(0, len(s) * 2, [pt for a, e in s for pt in (a, e)])
    ls = coin.SoLineSet()
    ls.numVertices.setValues(0, len(s), [2] * len(s))
    for k in (pick, light, color, style, coord, ls):
        sep.addChild(k)
    root.addChild(sep)


def is_cabinet(o):
    return type(getattr(o, "Proxy", None)).__name__ == "CabinetFeature"


def update_all(doc):
    at = in_3d(doc)
    for o in doc.Objects:
        if is_cabinet(o):
            show(o, at)


def to_build(obj):
    """After a cabinet rebuilds (CabinetFeature.execute): redo the strokes."""
    try:
        import FreeCAD
        if not FreeCAD.GuiUp:
            return
        show(obj, in_3d(obj.Document))
    except Exception as e:
        try:
            import FreeCAD
            FreeCAD.Console.PrintWarning(_tr("[Grain 3D] {0}").format(e) + "\n")
        except Exception:
            pass
