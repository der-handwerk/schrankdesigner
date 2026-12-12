"""
shelf_supports.py - the one truth for the shelf support holes of the
adjustable shelves (P1, user 2026-11-25: "one truth for everything").

Drawing, cup hinge placement, 3D and export read ONLY here: which board,
which face, which row, which height, the shelf's own hole or an extra
hole. Everything in the cabinet system like hinge_calc: x to the right, y
from the cabinet front edge backwards, z up (with plinth).

The source is the finished build: the connector entries with category
"shelf" in the build list (cabinet loose shelves AND interior shelves,
both adjustable). pos[1] is the board middle from the cabinet bottom,
minus half the board thickness = hole height. NOT rounded to the 32 grid:
the cabinet loose shelf is already snapped in the geometry, the interior
shelf sits EXACTLY at the set height on purpose (user decision
2026-09-08).

Pure (no FreeCAD): settings and project are only read.
"""

import json

import connector_catalog

RASTER = 32.0           # mm, Systemloch-Raster
# the hole size is only in the connector catalog (the pin in 3D and the
# hole are hardware, D418)
HOLE_D = float(connector_catalog.SHELF_SUPPORT["d"])
HOLE_DEPTH = float(connector_catalog.SHELF_SUPPORT["depth"])
# the shelf lies on the pin: underside = hole middle + half the diameter
# (D420). The hole middles lie on the grid (first hole = half the bottom
# panel thickness, then 32).
SUPPORT = HOLE_D / 2.0

# settings "shelf_supports.*" (default_settings.json, per file through
# the project):
#   extra_positions : per shelf the actual height + N grid steps (32 mm)
#                     up AND down. 0 = only the actual height;
#                     "full" = the whole valid hole row.
#   margin_front / margin_back : distance of the two depth rows from the
#                     cabinet front edge or the board's back edge.
# an extra hole closer than this to an own hole is dropped (D402)
MIN_DISTANCE = 10.0      # mm

# boards with shelf support rows: the sides and every partition
SIDES = ("side_left", "side_right")


def setting(obj, name):
    """shelf_supports.<name>: project (per file) before global (settings)."""
    path = f"shelf_supports.{name}"
    import settings as ES
    doc = getattr(obj, "Document", None)
    if doc is not None:
        try:
            import project
            return project.get(doc, path)
        except ImportError:
            pass
    return ES.get(path)


def snap_bottom(z_ideal, z_min, z_max, z_hole0):
    """Underside of an adjustable shelf on the grid: so that its hole
    (underside - REST) lies on a grid point (D420). All values in the same Z
    frame as hinge_calc.snap_hole_row."""
    from hinge_calc import snap_hole_row
    return snap_hole_row(z_ideal - SUPPORT, z_min - SUPPORT, z_max - SUPPORT, z_hole0) + SUPPORT


def hole_pattern(joint, obj):
    """Hole pattern of a shelf: 0 = only the actual height, N = +-N grid,
    "full" = whole row. Missing on the entry -> shelf_supports.extra_positions."""
    v = joint.get("hole_pattern")
    if v is None:
        v = setting(obj, "extra_positions")
    if isinstance(v, str) and v.strip().lower() in ("full", "full", "row"):
        return "full"
    try:
        return max(0, int(v))
    except (ValueError, TypeError):
        return 0


def _build_list(obj, build_list):
    if build_list is not None:
        return build_list
    try:
        raw = json.loads(obj.BuildList or "[]")
        return raw if isinstance(raw, list) else []
    except (ValueError, TypeError):
        return []


def _board(build_list, part_id):
    """The drawable entry of the board (shape board/bounds, l > 0)."""
    for p in build_list:
        if part_id in (p.get("part_id"), p.get("front_id"), p.get("label")) \
                and p.get("shape") in ("board", "bounds") and float(p.get("l", 0) or 0) > 0:
            o = ((p.get("bounds") or {}).get("o"))
            if isinstance(o, (list, tuple)) and len(o) == 3:
                return p, [float(o[0]), float(o[1]), float(o[2])]
    return None, None


def _bands(part):
    """(front, back) edge band thickness of a board (0 = none)."""
    edges = (part or {}).get("edges") or {}

    def thickness(name):
        e = edges.get(name) or {}
        try:
            return float(e.get("thickness", 0) or 0) if e.get("active") else 0.0
        except (ValueError, TypeError):
            return 0.0
    return thickness("front"), thickness("back")


def _raster_z0(obj):
    """World Z of the first grid hole (hinge_calc.first_hole_z)."""
    try:
        import hinge_calc
        return hinge_calc.first_hole_z(obj)
    except Exception:
        return 0.0


def _cabinet_uk(obj):
    try:
        import hinge_calc
        return hinge_calc.cabinet_uk_z(obj)
    except Exception:
        return 0.0


def _heights(pairs, u_min, u_max, anchor, boards=()):
    """{u: kind} from (u_actual, hole_pattern, thickness) per shelf (part-local
    height u, u_actual = middle of its hole, underside - REST). kind "own" =
    the hole the shelf sits on (always drilled), else "extra".
      anchor  : a hole of the cabinet grid in u; the full row always lies on
                it (D402).
      plates  : screw holes of the mounting plates on this face (u).
    An extra hole is dropped if it lies closer than MIN_DISTANCE to an own
    hole (two holes would run into each other) or if a plate screw would lie
    within the thickness of the shelf above it: a shelf put in there would sit
    on the hinge (R5/R6, D406, D407: real thickness; the shelf lies REST above
    the hole middle, D420)."""
    if not pairs:
        return {}
    extra = {}                              # u -> largest thickness of the shelves on it
    for (u_is, bb, thickness) in pairs:
        if bb == "full":
            k0 = int(round((u_min - anchor) / RASTER))
            k1 = int(round((u_max - anchor) / RASTER))
            new = [round(anchor + k * RASTER, 1) for k in range(k0, k1 + 1)]
        elif bb:
            new = [round(u_is + k * RASTER, 1) for k in range(-bb, bb + 1)]
        else:
            new = []
        for u in new:
            extra[u] = max(extra.get(u, 0.0), thickness)
    own = {round(u_is, 1) for u_is, _bb, _d in pairs}
    out = {u: "own" for u in own}
    for u, thickness in extra.items():
        if u in out or any(abs(u - e) < MIN_DISTANCE for e in own):
            continue
        if any(u - 0.05 <= pu <= u + SUPPORT + thickness + 0.05 for pu in boards):
            continue
        out[u] = "extra"
    return {u: a for u, a in out.items() if u_min <= u <= u_max}


def _groups(obj, sl):
    """Per board and face the adjustable shelves, without holes:
    [(part_id, from_, face, part, o, [(z_bottom, thickness, hole_pattern, joint_id)])].
    z_bottom = underside of the shelf from the cabinet bottom (from "beam",
    the real position of the shelf; else board middle minus half the cabinet
    thickness)."""
    s = float(obj.CabinetThickness or 19)
    joints = [p for p in sl
              if isinstance(p, dict) and p.get("type") == "connectors"
              and p.get("category") == "shelf"
              and isinstance(p.get("pos"), (list, tuple)) and len(p["pos"]) == 2]
    boards = []
    for p in joints:
        for tid in (p.get("panels") or ()):
            if (tid in SIDES or str(tid).startswith("partition_")) and tid not in boards:
                boards.append(tid)

    def bottom_thickness(p):
        bk = p.get("beam")
        if isinstance(bk, (list, tuple)) and len(bk) == 4 and float(bk[3]) > float(bk[1]):
            return round(float(bk[1]), 1), float(bk[3]) - float(bk[1])
        return round(float(p["pos"][1]) - s / 2.0, 1), s

    out = []
    for tid in boards:
        part, o = _board(sl, tid)
        if part is None:
            continue
        # partition: shelves on both sides, one row per face (D135). Right =
        # "inner" (connector_section.sides_names).
        zs_middle = None
        if str(tid).startswith("partition_"):
            for p in sl:
                if (p.get("type") == "connectors" and str(p.get("joint_id", "")).startswith(tid + "::")
                        and p.get("beam")):
                    zs_middle = (float(p["beam"][0]) + float(p["beam"][2])) / 2.0
                    break

        def frm(p):
            if zs_middle is None:
                return None
            return "inner" if float(p["pos"][0]) > zs_middle else "outer"

        entries = sorted(
            ((*bottom_thickness(p), hole_pattern(p, obj), frm(p), p.get("joint_id"))
             for p in joints if tid in (p.get("panels") or ())),
            key=lambda t: (t[0], t[1], str(t[2]), str(t[3]), str(t[4])))
        for fl in sorted({t[3] for t in entries}, key=str):
            face = "-x" if (tid == "side_right" or fl == "outer") else "+x"
            out.append((tid, fl, face, part, o,
                        [(z, d, bb, j) for z, d, bb, f, j in entries if f == fl]))
    return out


def shelves(obj, build_list=None):
    """The adjustable shelves per board and face, without holes (for the cup
    hinges, which avoid them): [{part_id, face, z, hole_z, thickness,
    joint_id}], z = underside of the shelf, hole_z = middle of its hole
    (world Z with plinth)."""
    sl = _build_list(obj, build_list)
    uk = _cabinet_uk(obj)
    return [{"part_id": tid, "face": face, "z": z + uk, "hole_z": z + uk - SUPPORT,
             "thickness": d, "joint_id": j}
            for tid, _fl, face, _t, _o, own in _groups(obj, sl) for z, d, _bb, j in own]


def _rows_y(obj, part, o):
    """The depth rows of a board (y from the cabinet front edge): front
    margin_front from the cabinet front edge, back margin_back from the front
    face of the back panel (D506, user 2026-11-29: before from the board's
    back edge, the row then lay 11 mm in front of a grooved back panel, behind
    the shelf); if the board ends before that, from its back edge (with edge
    band). One value if the board is too narrow for two."""
    rv = float(setting(obj, "margin_front"))
    rh = float(setting(obj, "margin_back"))
    hh, y0 = float(part["b"]) / 2.0, o[1]
    _bv, bh = _bands(part)
    back = 2.0 * hh + y0 + bh          # back edge of the board, from the cabinet front edge
    try:
        import interior_builder
        back = min(back, float(interior_builder.compute_ia_bounds(obj)["y1"]))
    except Exception:
        pass
    vf, vb = round(-hh + (rv - y0), 1), round(back - rh - hh - y0, 1)
    v_values = [vf, vb] if vb > vf else [0.0]
    return [v + hh + y0 for v in v_values]


def rows(obj, build_list=None):
    """{joint_id: [y, ...]} per adjustable shelf the depth rows of its face: its
    pins sit there (3D, build list). Same rows as faces()."""
    sl = _build_list(obj, build_list)
    return {j: _rows_y(obj, part, o)
            for _tid, _fl, _face, part, o, own in _groups(obj, sl)
            for _z, _d, _bb, j in own}


def faces(obj, build_list=None):
    """All shelf support rows of the cabinet, per board and face:
      part_id, face "+x"/"-x" (left side: +x, right side: -x, partition: shelf
      to its right +x = "inner"), from_ None/"inner"/"outer" (partition only),
      d, depth,
      shelves  [{joint_id, z, thickness, hole_pattern}] per shelf on this face,
      rows_y   [y front, y back] (one value if the board is too narrow),
      heights  [{z, kind}] ascending, kind "own" or "extra",
      holes    [{y, z, d, depth, kind}] = every row x every height.
    Extra holes avoid the mounting plates (R5/R6). Empty if there are no
    adjustable shelves."""
    sl = _build_list(obj, build_list)
    groups = _groups(obj, sl)
    if not groups:
        return []
    s = float(obj.CabinetThickness or 19)
    uk = _cabinet_uk(obj)
    # plate screws per board and face (hinge_calc avoids the shelves through
    # shelves(), not through faces() - no circle)
    boards = {}
    try:
        import hinge_calc
        for t in hinge_calc.cup_hinges(obj, sl):
            amount = boards.setdefault((t["hinge_part"], t["face"]), [])
            for band in t["hinge_list"]:
                amount += [float(l["z"]) for l in band["board"]["holes"]]
    except Exception:
        pass
    anchor_w = _raster_z0(obj)
    out = []
    for tid, fl, face, part, o, own in groups:
        hw = float(part["l"]) / 2.0
        z0w = o[2]
        rows_y = _rows_y(obj, part, o)
        z0 = z0w - uk                       # board bottom from cabinet bottom
        u_min, u_max = -hw + 1.5 * s, hw - 1.5 * s
        pairs = sorted({((z - SUPPORT - z0) - hw, bb, d) for z, d, bb, _j in own},
                       key=lambda t: (t[0], str(t[1]), t[2]))
        pl_u = [pz - z0w - hw for pz in boards.get((tid, face), [])]
        heights = _heights(pairs, u_min, u_max, anchor_w - z0w - hw, pl_u)
        if not heights:
            continue
        hl = [{"z": u + hw + z0w, "kind": heights[u]} for u in sorted(heights)]
        out.append({
            "part_id": tid, "face": face, "from": fl, "d": HOLE_D, "depth": HOLE_DEPTH,
            "shelves": [{"joint_id": j, "z": z + uk, "thickness": d, "hole_pattern": bb}
                       for z, d, bb, j in own],
            "rows_y": rows_y,
            "heights": hl,
            "holes": [{"y": y, "z": h["z"], "d": HOLE_D, "depth": HOLE_DEPTH, "kind": h["kind"]}
                        for h in hl for y in rows_y],
        })
    return out
