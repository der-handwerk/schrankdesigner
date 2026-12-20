"""
room_floor.py - cabinets on a step (user 2026-12-20, 1 a):

A step is part of the floor. A cabinet that stands on the floor and lies
fully on a step stands at the step's height (raised or sunken); fully
beside it, at 0. Only partly on it: it stays where it is and gets a
warning. Wall cabinets (not on the floor) are left alone.

"Stands on the floor" is remembered per cabinet in RoomFloor (the floor
height it was put on), so a changed step height takes it along.
"""

import room as R
import wall_items as W


def under(r, floor_plan):
    """(height, partly) of the floor under a cabinet's floor plan (world
    xy): (h, False) fully on one step, (0, False) beside all steps,
    (None, True) partly on a step."""
    hs = []
    for p in floor_plan:
        t = W.step_at(r, p[0], p[1])
        hs.append(W._f(t, "height") if t is not None else 0.0)
    if not hs:
        return 0.0, False
    # a step corner inside the cabinet: partly on it, even if all four
    # cabinet corners lie beside it
    for i, parts in W.all_(r).items():
        for t in parts:
            if t.get("kind") != "step":
                continue
            for poly in W.floor_plan(r, i, t):
                if any(W._in_poly(floor_plan, x, y) for x, y in poly):
                    if not all(abs(h - W._f(t, "height")) < 0.5 for h in hs):
                        return None, True
    if max(hs) - min(hs) > 0.5:
        return None, True
    return hs[0], False


def _floor_plan(k):
    """Floor plan 2 mm smaller: a cabinet against the wall has its corners
    exactly on the edge of a step that starts at the wall."""
    import roof_slope
    pts = [(p[0], p[1]) for p in roof_slope.world_floor_plan(k)]
    if not pts:
        return pts
    cx = sum(p[0] for p in pts) / len(pts)
    cy = sum(p[1] for p in pts) / len(pts)
    out = []
    for x, y in pts:
        dx, dy = cx - x, cy - y
        ln = max((dx * dx + dy * dy) ** 0.5, 1e-9)
        out.append((x + dx / ln * 2.0, y + dy / ln * 2.0))
    return out


def _cabinets(doc):
    return [o for o in doc.Objects if type(getattr(o, "Proxy", None)).__name__ == "CabinetFeature"]


def follow(doc, r=None):
    """Cabinets on the floor onto the step under them (or back to 0).
    -> [names moved]."""
    import FreeCAD
    r = r or R.read(doc)
    moved = []
    for k in _cabinets(doc):
        try:
            old = float(getattr(k, "RoomFloor", 0.0) or 0.0)
            z = float(k.Placement.Base.z)
            if abs(z - old) > 0.5:
                continue                  # hangs on the wall or was set by hand
            h, partly = under(r, _floor_plan(k)) if R.present(r) else (0.0, False)
            if partly or abs(h - old) < 0.5:
                continue
            if not hasattr(k, "RoomFloor"):
                k.addProperty("App::PropertyFloat", "RoomFloor", "Room",
                              "Floor height the cabinet stands on (step)")
                k.setEditorMode("RoomFloor", 2)
            k.RoomFloor = h
            p = k.Placement.copy()
            p.Base = FreeCAD.Vector(p.Base.x, p.Base.y, h)
            k.Placement = p
            moved.append(k.Name)
        except Exception:
            continue
    return moved


def partly(doc, r):
    """[label] of the cabinets on the floor that stand only partly on a step."""
    out = []
    for k in _cabinets(doc):
        try:
            old = float(getattr(k, "RoomFloor", 0.0) or 0.0)
            if abs(float(k.Placement.Base.z) - old) > 0.5:
                continue
            if under(r, _floor_plan(k))[1]:
                out.append(k.Label)
        except Exception:
            continue
    return out
