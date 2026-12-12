"""
planner_sidecar.py - the sidecar to the STEP for the Furnier-Planer (step
5, user 2026-11-15, D233/D234).

The planner reads the STEP itself and gets here what SchrankDesigner
already knows:
  - "fronts": every visible face it should preselect (doors, drawer
    fronts, fillers, front fillers, plinth front, cover panels), with
    centre, normal and width/height in mm, in world coordinates (cabinet
    placement applied) - that is how the planner matches them to the faces
    in the STEP (SidecarFrontMatcher). type_tag from the list the planner
    knows.
  - "cabinets": per cabinet the whole parts list (parts_list.py: finished
    and cutting sizes, material, edges, grain) with "contour": None (room
    for non-rectangular boards, roof slope/45 degrees, D236), the hardware
    and the cup hinges per door (the STEP has no cup holes):
    hinge_calc.door_hardware, the same truth as drawing, 3D and build list
    (D384). Board, face, mounting plate, per hinge the cup and plate holes
    in the cabinet system (before the cabinet placement). Plus the shelf
    support holes per board and face (shelf_supports.faces, P3), also in
    the cabinet system.

Pure (no FreeCAD/Qt): the placement comes as (translation, 3x3 matrix).
The FreeCAD side (planner_push.py) collects the cabinets and writes the
STEP.
"""

import parts_list

VERSION = 4   # 3: cup_hinges = hinge_calc.door_hardware per door (D384)
              # 4: shelf_supports = shelf_supports.faces (P3)

# what the planner accepts as type_tag (SidecarFrontMatcher)
TAGS = ("front", "filler_side", "filler_top", "front_filler", "plinth", "cover_panel")


# ── Geometry ───────────────────────────────────────────────────────────────

def _v(a):
    return [float(a[0]), float(a[1]), float(a[2])]


def _add(a, b):
    return [a[0] + b[0], a[1] + b[1], a[2] + b[2]]


def _times(a, f):
    return [a[0] * f, a[1] * f, a[2] * f]


def _rotate(m, v):
    return [m[0][0] * v[0] + m[0][1] * v[1] + m[0][2] * v[2],
            m[1][0] * v[0] + m[1][1] * v[1] + m[1][2] * v[2],
            m[2][0] * v[0] + m[2][1] * v[1] + m[2][2] * v[2]]


UNIT = ([0.0, 0.0, 0.0], [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]])


def world(placement, point=None, direction=None):
    """Local cabinet coordinates -> world. placement = (base, 3x3)."""
    basis, m = placement
    if point is not None:
        return _add(_rotate(m, point), basis)
    return _rotate(m, direction)


def _cuboid(frame):
    """frame (edge_band.axis_parallel_frame): o, x, y, z, dims ->
    (corner o, axes x/y/z, lengths dx/dy/dz)."""
    o = _v(frame.get("o", (0, 0, 0)))
    ax = [_v(frame.get(k, d)) for k, d in (("x", (1, 0, 0)), ("y", (0, 1, 0)), ("z", (0, 0, 1)))]
    dx, dy, dz = (float(m) for m in frame["size"])
    return o, ax, (dx, dy, dz)


def face(frame, side):
    """Centre, normal, width, height of a cuboid face (local).
    side: "front" (room, -y: fronts, strips), "left" (-x), "right" (+x)."""
    o, (x, y, z), (dx, dy, dz) = _cuboid(frame)
    middle = _add(o, _add(_times(x, dx / 2), _add(_times(y, dy / 2), _times(z, dz / 2))))
    if side == "front":
        # the room lies at -y (fronts in front of the cabinet, interior_builder)
        return _add(middle, _times(y, -dy / 2)), _times(y, -1.0), dx, dz
    if side == "left":
        return _add(middle, _times(x, -dx / 2)), _times(x, -1.0), dy, dz
    return _add(middle, _times(x, dx / 2)), x, dy, dz


def type_tag(p):
    """Planner tag of a visible face, None = none."""
    typ, pid = p.get("type"), str(p.get("part_id") or "")
    # doors with lipping have shape "bounds", boards "board"; only the cuboid
    # is needed (bounds.dims)
    if p.get("shape") not in ("board", "bounds") or not (p.get("bounds") or {}).get("size"):
        return None
    if typ == "door":
        return "front"
    if typ == "cover_panel":
        return "cover_panel"
    if typ == "plinth":
        return "plinth" if pid.startswith("plinth_") and pid != "plinth_feet" else None
    if typ == "filler":
        if pid.startswith("front_filler_"):
            return "front_filler"
        return "filler_top" if pid.startswith("filler_top") else "filler_side"
    return None


def _side(p, tag):
    if tag != "cover_panel":
        return "front"
    return "right" if str(p.get("part_id") or "").endswith("_right") else "left"


def _r(v, n=3):
    return [round(c, n) for c in v]


def fronts(cabinet_name, build_list, placement=UNIT):
    """Visible faces of a cabinet for the sidecar."""
    out = []
    for p in build_list or []:
        if not isinstance(p, dict):
            continue
        tag = type_tag(p)
        if tag is None:
            continue
        middle, normal, w, h = face(p["bounds"], _side(p, tag))
        outline = p.get("outline")
        if isinstance(outline, dict) and outline.get("middle") and tag == "front":
            # cut (roof slope): centroid and size of the real face, at the front on the
            # front face (user 2026-11-21)
            o, (x, y, z), (dx, dy, dz) = _cuboid(p["bounds"])
            middle = _add(_v(outline["middle"]), _times(y, -dy / 2))
            w, h = (float(c) for c in outline["wh"])
        c = _r(world(placement, point=middle))
        n = _r(world(placement, direction=normal), 5)
        part = p.get("front_id") or p.get("part_id") or p.get("label") or ""
        out.append({
            "part_id": f"{cabinet_name}:{part}",
            "cabinet": cabinet_name,
            "label": str(p.get("label") or ""),
            "type_tag": tag,
            "cx": c[0], "cy": c[1], "cz": c[2],
            "nx": n[0] + 0.0, "ny": n[1] + 0.0, "nz": n[2] + 0.0,
            "w_mm": round(w, 2), "h_mm": round(h, 2),
        })
    return out


# ── Parts list ─────────────────────────────────────────────────────────────

_PART_FIELDS = ("part_id", "designation", "normalized", "category", "type", "l", "b", "d",
                "cut_l", "cut_w", "length", "width", "cut_length",
                "cut_width", "material_kind", "decor", "material", "grain", "count")


def part_entry(t):
    """One part of the parts list for the sidecar (JSON-safe)."""
    out = {k: t.get(k) for k in _PART_FIELDS}
    out["edges"] = {s: [list(b) for b in t["edges_lw"][s]] for s in ("L", "B")}
    # non-rectangular boards (contour.py: u along length, v along width,
    # cutting size): None = rectangle length x width
    out["contour"] = t.get("contour") or None
    out["slopes"] = t.get("slopes") or []
    # which outline edge carries which band [{from, to, band: [kind, thickness, decor]}]
    out["contour_edges"] = [{"from": list(k["from"]), "to": list(k["to"]), "band": list(k["band"])}
                            for k in t.get("contour_edges") or []]
    return out


def cabinet_entry(name, label, parts, hardware, cup_hinges=None, dims=None, shelf_support=None):
    return {"name": name, "label": label,
            "size": dims or {},
            "parts": [part_entry(t) for t in parts],
            "hardware": [{"designation": b["designation"], "unit_name": b["unit_name"],
                            "count": b["count"]} for b in hardware],
            "hinges": cup_hinges or [],
            "shelf_supports": shelf_support or []}


def build(document, cabinets):
    """cabinets: [{name, label, build_list (list), placement, parts, hardware,
    cup_hinges, dims}] -> sidecar dict."""
    all_fronts, entries = [], []
    for k in cabinets:
        all_fronts += fronts(k["name"], k["build_list"], k.get("placement", UNIT))
        entries.append(cabinet_entry(k["name"], k["label"], k["parts"], k["hardware"],
                                        k.get("hinges"), k.get("size"), k.get("shelf_supports")))
    return {"source": "schrankdesigner", "version": VERSION, "document": document,
            "unit": "mm", "fronts": all_fronts, "cabinets": entries}


def from_build_list(name, label, build_list, settings=None):
    """Handy for tests: parts + hardware from a build list."""
    return {"name": name, "label": label, "build_list": build_list,
            "parts": parts_list.parts(build_list, label, settings),
            "hardware": parts_list.hardware(build_list, label)}
