"""
scribe.py - scribe per part and edge (user 2026-11-26, replaces the global
values cutting.scribe_* from Q4/D317).

Fillers and plinth fronts are fitted on site to wall, ceiling and floor.
For that they get extra material at these edges: one value in mm per part
and edge, set at the part in the editor, default 0.

  - the part itself stays as big as built in 3D and on the drawing
  - the cut list adds the scribes to length or width
  - in 3D "Anschnitt zeigen" shows them as red, half transparent pieces

Stored on the cabinet in the property "Scribes" (JSON):
{part_id: {edge: mm}}. Edges in the front view: left/right (x),
front/back (y), bottom/top (z). No FreeCAD needed except for body().
"""

import json
import i18n

_tr = i18n.translator("scribe")

# file setting "Anschnitt zeigen" (like showing connectors/hardware)
IN_3D_PATH = "display.anschnitt_3d"

# red, half transparent: "cut off on site"
COLOR = (0.85, 0.15, 0.15)
TRANSPARENCY = 50

# edges per part (part_id of the builders), in the order of the fields
PARTS = {
    "filler_left": ("left", "top", "bottom"),
    "filler_right": ("right", "top", "bottom"),
    "filler_top": ("top", "left", "right"),
    "front_filler_left": ("left", "top", "bottom"),
    "front_filler_right": ("right", "top", "bottom"),
    "front_filler_top": ("top", "left", "right"),
    "plinth_front": ("bottom", "left", "right"),
    "plinth_back": ("bottom", "left", "right"),
    "plinth_left": ("bottom", "back"),
    "plinth_right": ("bottom", "back"),
    # worktop to the wall(s) (D445); over several cabinets only at its outer
    # ends (see stamp)
    "worktop": ("back", "left", "right"),
    # end panel (waterfall): fitted to the floor at the bottom
    "end_panel_left": ("bottom", "back"),
    "end_panel_right": ("bottom", "back"),
}

# types of the parts in the build list
_TYPES = ("filler", "plinth", "cabinet")

# edge -> (axis, direction)
DIRECTION = {"left": (0, -1), "right": (0, 1), "front": (1, -1),
            "back": (1, 1), "bottom": (2, -1), "top": (2, 1)}

NAMES = {"left": _tr("left"), "right": _tr("right"), "front": _tr("front"),
         "back": _tr("back"), "bottom": _tr("bottom"), "top": _tr("top")}


def read(obj):
    """{part_id: {edge: mm}} from the cabinet, only values > 0."""
    return from_text(getattr(obj, "Scribes", "") or "")


def from_text(text):
    """{part_id: {edge: mm}} from the property text, only values > 0."""
    try:
        raw = json.loads(text or "{}")
    except (ValueError, TypeError):
        return {}
    out = {}
    for tid, edges in (raw.items() if isinstance(raw, dict) else []):
        if tid not in PARTS or not isinstance(edges, dict):
            continue
        values = {}
        for k, v in edges.items():
            try:
                v = float(v)
            except (TypeError, ValueError):
                continue
            if k in PARTS[tid] and v > 0:
                values[k] = v
        if values:
            out[tid] = values
    return out


def as_text(values):
    """The property text: parts and edges in PARTS order, only values > 0,
    empty without any (as the editor always wrote it)."""
    out = {}
    for tid, edges in PARTS.items():
        for k in edges:
            v = float((values.get(tid) or {}).get(k, 0) or 0)
            if v > 0:
                out.setdefault(tid, {})[k] = v
    return json.dumps(out, ensure_ascii=False) if out else ""


def _frame_axis_parallel(p):
    """(o, dims) of an axis-parallel frame, else None (tilted parts under the
    roof slope: no piece in 3D, the list still counts it)."""
    r = (p or {}).get("bounds") or {}
    o, m = r.get("o"), r.get("size")
    if not (isinstance(o, (list, tuple)) and isinstance(m, (list, tuple))
            and len(o) == 3 and len(m) == 3):
        return None
    for axis, expected in (("x", (1, 0, 0)), ("y", (0, 1, 0)), ("z", (0, 0, 1))):
        v = r.get(axis)
        if v is not None and any(abs(float(a) - b) > 1e-6 for a, b in zip(v, expected)):
            return None
    return [float(a) for a in o], [float(a) for a in m]


def stamp(list_, values):
    """Scribes onto the parts of the build list: "scribe_edges" {edge: mm} and
    "scribe_l"/"scribe_w": what of it goes to the part's length or width (the
    axis of the edge against the frame's dims). If several pieces share one
    part_id (worktop split at a cabinet edge), an edge goes only to the piece
    on the outside."""
    parts = [p for p in list_ if isinstance(p, dict) and p.get("part_id") in values
             and p.get("type") in _TYPES]
    for p in parts:
        tid = p.get("part_id")
        # never at a seam (split, butt joint/mitre around a corner) (L10)
        edges = {k: mm for k, mm in values[tid].items()
                  if k not in (p.get("gap_edges") or ())
                  and k not in (p.get("no_scribe") or ())
                  and _outer(p, k, [q for q in parts if q.get("part_id") == tid])}
        if not edges:
            continue
        p["scribe_edges"] = edges
        to_l = to_b = 0.0
        rm = _frame_axis_parallel(p)
        l, b = float(p.get("l") or 0), float(p.get("b") or 0)
        for k, mm in edges.items():
            axis = DIRECTION[k][0]
            if rm is not None:
                long = rm[1][axis]
            else:
                # tilted: bottom/top go into the width, else into the length
                long = b if axis == 2 else l
            if abs(long - l) <= abs(long - b):
                to_l += mm
            else:
                to_b += mm
        p["scribe_l"], p["scribe_w"] = round(to_l, 1), round(to_b, 1)


def _outer(p, edge, same):
    """Is p at the very outside of the edge among the same pieces?"""
    if len(same) < 2:
        return True
    axis, vz = DIRECTION[edge]

    def margin(q):
        rm = _frame_axis_parallel(q)
        if rm is None:
            return None
        o, m = rm
        return o[axis] + m[axis] if vz > 0 else o[axis]
    r = margin(p)
    all_ = [x for x in (margin(q) for q in same) if x is not None]
    if r is None or not all_:
        return True
    return abs(r - (max(all_) if vz > 0 else min(all_))) < 0.5


def text(edges):
    """"rechts 20, oben 50" for the cut list."""
    return ", ".join(f"{NAMES[k]} {mm:g}" for k, mm in edges.items() if mm > 0)


def boxes(list_):
    """[(x0, y0, z0, x1, y1, z1)] of the scribe pieces in the cabinet system:
    per edge a cuboid as wide as the part, as deep as the scribe, outside at
    the edge."""
    out = []
    for p in list_:
        edges = (p or {}).get("scribe_edges") or {}
        rm = _frame_axis_parallel(p) if edges else None
        if rm is None:
            continue
        o, m = rm
        for k, mm in edges.items():
            axis, vz = DIRECTION[k]
            lo, hi = list(o), [o[i] + m[i] for i in range(3)]
            if vz > 0:
                lo[axis], hi[axis] = hi[axis], hi[axis] + mm
            else:
                lo[axis], hi[axis] = lo[axis] - mm, lo[axis]
            # fill the corner (user 2026-11-27): if two edges have a scribe, one piece
            # reaches out to the other. The pieces at bottom/top go over the corner,
            # those at front/back over left/right - so nothing lies twice.
            for k2, mm2 in edges.items():
                a2, vz2 = DIRECTION[k2]
                if a2 == axis or a2 > axis:
                    continue
                if vz2 > 0:
                    hi[a2] += mm2
                else:
                    lo[a2] -= mm2
            out.append((lo[0], lo[1], lo[2], hi[0], hi[1], hi[2]))
    return out


# cabinets whose editor is open: the scribe is always visible there, even
# if "Anschnitt zeigen" is off; after closing, the switch rules again (user
# 2026-11-29: entered, but nothing visible)
EDITED = set()


def in_3d(doc, obj=None):
    """Scribe pieces in 3D? File switch, or obj is in the editor right now."""
    import project
    if obj is not None and getattr(obj, "Name", None) in EDITED:
        return True
    return bool(project.get(doc, IN_3D_PATH, False))


def edit_end(obj, name):
    """Editor of obj (name name) closed: if the switch is off, the pieces go.
    obj may already be gone (new cabinet, cancelled)."""
    EDITED.discard(name)
    try:
        doc = obj.Document
        if in_3d(doc):
            return
        o = doc.getObject(f"{obj.Name}_Scribe")
        if o is not None:
            doc.removeObject(o.Name)
    except Exception:
        pass


def body(list_):
    """Part shape of all scribe pieces (compound) or None."""
    import FreeCAD
    import Part
    parts = [Part.makeBox(x1 - x0, y1 - y0, z1 - z0, FreeCAD.Vector(x0, y0, z0))
             for x0, y0, z0, x1, y1, z1 in boxes(list_)
             if x1 - x0 > 0 and y1 - y0 > 0 and z1 - z0 > 0]
    return Part.makeCompound(parts) if parts else None
