"""
hardware3d.py - hardware in 3D (D312 a, user 2026-11-22): cup hinges (cup
and its two dowel holes in the door, arm), mounting plates (cross or linear, D313 a) with their
screw holes and the drawer runners. Switch "Show hardware" per file,
off by default (3D stays fast).

Simple bodies as placeholders: they show position and size, not the exact
part. Positions like the part drawings (hinge_calc, part_features, runners
from the build list). Everything in the cabinet system.
"""

import json

IN_3D_PATH = "display.hardware_3d"

COLORS = {"cup": (0.55, 0.57, 0.6), "board": (0.45, 0.47, 0.5),
          "runner": (0.6, 0.62, 0.66), "hole": (0.15, 0.15, 0.15),
          "dowel": (0.15, 0.15, 0.15)}

_BOARD_THICKNESS = 10.0     # mm, mounting plate on the side
_ARM_WIDTH = 16.0
_RUNNER_THICKNESS = 12.5    # mm, runner between side and box
_RUNNER_HEIGHT = 35.0


def in_3d(doc):
    import project
    return bool(project.get(doc, IN_3D_PATH, False))


def _box(x0, x1, y0, y1, z0, z1):
    import FreeCAD
    import Part
    x0, x1 = sorted((x0, x1))
    y0, y1 = sorted((y0, y1))
    z0, z1 = sorted((z0, z1))
    if min(x1 - x0, y1 - y0, z1 - z0) <= 0.01:
        return None
    return Part.makeBox(x1 - x0, y1 - y0, z1 - z0, FreeCAD.Vector(x0, y0, z0))


def _cylinder(r, h, point, direction):
    import FreeCAD
    import Part
    return Part.makeCylinder(r, h, FreeCAD.Vector(*point), FreeCAD.Vector(*direction))


def _frame_box(p):
    r = (p or {}).get("bounds") or {}
    o, m = r.get("o"), r.get("size")
    if isinstance(o, (list, tuple)) and isinstance(m, (list, tuple)) and len(o) == 3 and len(m) == 3:
        return (o[0], o[0] + m[0], o[1], o[1] + m[1], o[2], o[2] + m[2])
    return None


def body(obj):
    """{key: [Part.Shape]} in the cabinet system."""
    import hinge_calc
    try:
        sl = json.loads(getattr(obj, "BuildList", "") or "[]")
    except (ValueError, TypeError):
        sl = []
    boxes = {}
    for p in sl:
        if isinstance(p, dict) and p.get("type") != "lipping":
            b = _frame_box(p)
            tid = p.get("part_id")
            if b and tid and tid not in boxes:
                boxes[tid] = b
    door_boxes = {}
    for p in sl:
        if isinstance(p, dict) and p.get("type") == "door" and p.get("shape") in ("bounds", "board"):
            b = _frame_box(p)
            if b and p.get("front_id"):
                door_boxes.setdefault(p["front_id"], b)
    out = {"cup": [], "board": [], "runner": [], "hole": [], "dowel": []}

    def extra(k, sh):
        if sh is not None:
            out[k].append(sh)

    # ── Cup hinges + mounting plates, from hinge_calc.cup_hinges (one truth,
    # D383); only the bodies here. Plate size and arm are display only, the
    # holes come from the truth.
    r_cup = hinge_calc.CUP_DIAMETER / 2.0
    for t in hinge_calc.cup_hinges(obj):
        tb = door_boxes.get(t["front_id"])
        board = boxes.get(t["hinge_part"])
        if tb is None or board is None:
            continue
        # face of the board the door hangs on; inwards = +x for "+x"
        inner = 1.0 if t["face"] == "+x" else -1.0
        face = board[1] if inner > 0 else board[0]
        y_door = tb[3]                      # inner face of the door
        x_pl = (face, face + inner * _BOARD_THICKNESS)
        for band in t["hinge_list"]:
            cup = band["cup"]
            cx, cz = float(cup["x"]), float(cup["z"])
            # cup in the door, arm from there to the plate
            extra("cup", _cylinder(r_cup, float(cup["depth"]),
                                   (cx, y_door - float(cup["depth"]), cz), (0, 1, 0)))
            # the two dowel holes of the cup (Sensys 8645i, TH 52 x 5,5)
            for dw in cup.get("dowels") or ():
                extra("dowel", _cylinder(float(dw["d"]) / 2.0, float(dw["depth"]),
                                         (float(dw["x"]), y_door - float(dw["depth"]), float(dw["z"])),
                                         (0, 1, 0)))
            holes = band["board"]["holes"]
            ys = [float(l["y"]) for l in holes]
            zs = [float(l["z"]) for l in holes]
            y_board = sum(ys) / len(ys)
            extra("cup", _box(cx, face + inner * _BOARD_THICKNESS, y_door, y_board + 12.0,
                              cz - _ARM_WIDTH / 2.0, cz + _ARM_WIDTH / 2.0))
            if band["board"]["type"] == "linear":
                extra("board", _box(*x_pl, min(ys) - 12.0, max(ys) + 12.0, cz - 9.0, cz + 9.0))
            else:
                extra("board", _box(*x_pl, y_board - 18.0, y_board + 18.0,
                                    min(zs) - 10.0, max(zs) + 10.0))
            # screw holes into the board (from the face outwards)
            for l in holes:
                extra("hole", _cylinder(float(l["d"]) / 2.0, float(l["depth"]),
                                       (face, float(l["y"]), float(l["z"])), (-inner, 0, 0)))

    # ── Laufschienen
    for p in sl:
        sch = p.get("runner") if isinstance(p, dict) else None
        if not isinstance(sch, dict) or not sch.get("ys"):
            continue
        ys = [float(y) for y in sch["ys"]]
        nl = float(p.get("nl") or 0) or (max(ys) - min(ys) + 80.0)
        y0 = max(0.0, min(ys) - 37.0)
        z = float(sch["z"])
        for side, inner in (("left", 1.0), ("right", -1.0)):
            b = boxes.get(sch.get(side) or "")
            if b is None:
                continue
            face = b[1] if side == "left" else b[0]
            profile = sch.get("profile")
            if profile:
                # cross section from the builder (per system, x from the face)
                for x_a, x_b, z_a, z_b in profile:
                    extra("runner", _box(face + inner * x_a, face + inner * x_b, y0, y0 + nl,
                                         z_a, z_b))
                continue
            extra("runner", _box(face, face + inner * _RUNNER_THICKNESS, y0, y0 + nl,
                                 z - 12.0, z - 12.0 + _RUNNER_HEIGHT))
    return {k: v for k, v in out.items() if v}
