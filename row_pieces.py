"""
row_pieces.py - plinth panel and top filler / front filler in one piece over
a row (user 2026-12-29, plan reihe-kuehlschrank-tuer.md R1-R5).

One tick for the whole row, like the worktop: "über die ganze Reihe" for
the plinth (PlinthWholeRow) and for the filler on top (FillerTopWholeRow,
plinth and front filler alike). Set on one cabinet, every cabinet standing
in its row (cabinets()) gets the piece, the tick and the shared values
(SHARED); a value changed later goes to the whole row (sync, join).
Cabinets with the tick whose own piece lines up with the next one (same
rotation, same front line, same height and thickness, touching at the
ends) form the piece's row. The left one
carries the piece over the whole row, the others build none. Longer than
MAX_LENGTH: split at a cabinet edge (worktop.split). Around a corner each
row keeps its own piece, the corner stays as it is today (R5 a).

The builders hand each such piece to pieces() before they build it, with
the box they would build alone (x, y, z, w, d, h in the cabinet's system).
The other cabinets' boxes come from running their own builder in "raw"
mode, so the rules of the builders (fillers beside, corner allowance, sides
to the floor) stay in one place.
"""

import FreeCAD

# 2800 mm board minus the trim (user 2026-12-29)
MAX_LENGTH = 2780.0

TICK = {"plinth_front": "PlinthWholeRow",
        "filler_top": "FillerTopWholeRow",
        "front_filler_top": "FillerTopWholeRow"}

_raw = {"depth": 0, "seen": None}


def _is_cabinet(o):
    return type(getattr(o, "Proxy", None)).__name__ == "CabinetFeature"


def ticked(obj, part_id):
    return bool(getattr(obj, TICK.get(part_id, ""), False))


def own_box(obj, part_id):
    """The box obj builds for part_id on its own, or None."""
    import filler_builder
    import front_filler_builder
    import plinth_builder
    build = {"plinth_front": plinth_builder.build_plinth_shapes,
             "filler_top": filler_builder.build_filler_shapes,
             "front_filler_top": front_filler_builder.build_front_filler_shapes}[part_id]
    seen_before = _raw["seen"]
    _raw["depth"] += 1
    _raw["seen"] = {}
    try:
        build(obj)
        return _raw["seen"].get(part_id)
    except Exception:
        return None
    finally:
        _raw["depth"] -= 1
        _raw["seen"] = seen_before


def _in(ref, m, box):
    """m's box in ref's system, or None if m is turned against ref."""
    rel = ref.Placement.inverse().multiply(m.Placement)
    w = abs(rel.Rotation.Angle) % 6.283185307179586
    if min(w, 6.283185307179586 - w) > 1e-3:
        return None
    x, y, z, bw, d, h = box
    return (x + rel.Base.x, y + rel.Base.y, z + rel.Base.z, bw, d, h)


def _same_line(a, b):
    return all(abs(a[i] - b[i]) <= 0.5 for i in (1, 2, 4, 5))


def _touch(a, b):
    return abs(b[0] - (a[0] + a[3])) <= 1.0 or abs(a[0] - (b[0] + b[3])) <= 1.0


def line(obj, part_id, need_tick=False, box=None):
    """[(cabinet, box in obj's system)] of the cabinets whose piece lines up
    with obj's and touches it in a chain (obj included), left to right.
    need_tick: only cabinets with the tick."""
    box = box or own_box(obj, part_id)
    if box is None:
        return []
    others = []
    for m in getattr(obj.Document, "Objects", []):
        if m is obj or not _is_cabinet(m) or (need_tick and not ticked(m, part_id)):
            continue
        b = own_box(m, part_id)
        b = _in(obj, m, b) if b is not None else None
        if b is not None and _same_line(box, b):
            others.append((m, b))
    chain = [(obj, tuple(box))]
    grown = True
    while grown:
        grown = False
        for m, b in list(others):
            if any(_touch(c, b) for _o, c in chain):
                chain.append((m, b))
                others.remove((m, b))
                grown = True
    return sorted(chain, key=lambda e: e[1][0])


_syncing = {"on": False}

# the values a row shares, like the worktop (user 2026-12-29: "it should
# behave as abdeckplatte"): set on one cabinet, the same on the whole row
SHARED = {"PlinthWholeRow": ("PlinthKind", "PlinthHeight", "PlinthSetback", "PlinthFlushFronts"),
          "FillerTopWholeRow": ("FillerKindTop", "FillerWidth", "FillerThickness", "FillerOverlap")}


def _outer(o, pos):
    try:
        import worktop
        return worktop.side_outer(o, pos)
    except Exception:
        return 0.0


def cabinets(obj, prop):
    """The cabinets of obj's row for the tick prop, obj included, left to
    right: same rotation, flush at the front, on the same floor (the top
    filler: also the same top edge), side by side; a filler or cover panel
    between two of them does not break the row."""
    def top(o):
        return float(o.Placement.Base.z) + float(o.Height)
    rest = []
    for o in getattr(obj.Document, "Objects", []):
        if o is obj or not _is_cabinet(o) or not hasattr(o, prop):
            continue
        rel = obj.Placement.inverse().multiply(o.Placement)
        w = abs(rel.Rotation.Angle) % 6.283185307179586
        if min(w, 6.283185307179586 - w) > 1e-3 or abs(float(rel.Base.y)) > 1.0 \
                or abs(float(rel.Base.z)) > 1.0:
            continue
        if prop == "FillerTopWholeRow" and abs(top(o) - top(obj)) > 1.0:
            continue
        rest.append((float(rel.Base.x), o))
    row = [(0.0, obj)]
    grown = True
    while grown:
        grown = False
        for x, o in list(rest):
            for rx, r in row:
                # o right of r / left of r, the gap = what stands between
                gap_r = x - (rx + float(r.Width))
                gap_l = rx - (x + float(o.Width))
                if abs(gap_r - _outer(r, "right") - _outer(o, "left")) <= 1.0 \
                        or abs(gap_l - _outer(o, "right") - _outer(r, "left")) <= 1.0 \
                        or abs(gap_r) <= 1.0 or abs(gap_l) <= 1.0:
                    row.append((x, o))
                    rest.remove((x, o))
                    grown = True
                    break
    return [o for _x, o in sorted(row, key=lambda e: e[0])]


def _copy(src, m, props):
    for p in props:
        if hasattr(m, p) and hasattr(src, p) and getattr(m, p) != getattr(src, p):
            setattr(m, p, getattr(src, p))


def sync(obj, prop):
    """The tick goes for the whole row, like the worktop (user 2026-12-29:
    not cabinet by cabinet): set on one cabinet, every cabinet of the row
    gets the piece with obj's values and the tick; cleared, it goes off the
    whole row (the pieces stay, each cabinet its own)."""
    if _syncing["on"]:
        return
    v = bool(getattr(obj, prop, False))
    _syncing["on"] = True
    try:
        for m in cabinets(obj, prop):
            if m is obj:
                continue
            if v:
                _copy(obj, m, SHARED[prop])
                if not bool(getattr(m, prop, False)):
                    setattr(m, prop, True)
            elif bool(getattr(m, prop, False)):
                setattr(m, prop, False)
    finally:
        _syncing["on"] = False


def join(obj, changed=None):
    """After a change of obj: a shared value changed on a ticked cabinet goes
    to its row; a cabinet that comes to a ticked row (put next to it) gets
    the tick and the row's values."""
    if _syncing["on"]:
        return
    _syncing["on"] = True
    try:
        for prop, shared in SHARED.items():
            if not hasattr(obj, prop):
                continue
            row = cabinets(obj, prop)
            if bool(getattr(obj, prop, False)):
                if changed in shared:
                    for m in row:
                        if m is not obj and bool(getattr(m, prop, False)):
                            _copy(obj, m, (changed,))
                continue
            src = next((m for m in row if m is not obj and bool(getattr(m, prop, False))), None)
            if src is not None:
                _copy(src, obj, shared)
                setattr(obj, prop, True)
    finally:
        _syncing["on"] = False


def row(obj, part_id, box=None):
    """[(cabinet, box in obj's system)] of the row of obj for part_id, left to
    right; [] if obj is not in a row (tick off, no piece, alone)."""
    if not ticked(obj, part_id):
        return []
    chain = line(obj, part_id, need_tick=True, box=box)
    return chain if len(chain) > 1 else []


def pieces(obj, part_id, box):
    """[(box, bare ends)] obj builds for part_id: its own box alone, nothing
    under a piece of another cabinet, the pieces over the whole row if obj
    carries it. bare: the ends at a seam, without edge band (user
    2026-12-29), "x_min" / "x_max" for row_edges.build."""
    if _raw["depth"]:
        if part_id not in _raw["seen"]:
            _raw["seen"][part_id] = tuple(box)
        return [(box, ())]
    chain = row(obj, part_id, box)
    if not chain:
        return [(box, ())]
    if chain[0][0] is not obj:
        return []
    import worktop
    x0 = chain[0][1][0]
    x1 = max(b[0] + b[3] for _m, b in chain)
    seams = [b[0] for _m, b in chain[1:]]
    _x, y, z, _w, d, h = box
    parts = worktop.split(x0, x1, seams, MAX_LENGTH)
    out = []
    for i, (a, e) in enumerate(parts):
        bare = (("x_min",) if i > 0 else ()) + (("x_max",) if i < len(parts) - 1 else ())
        out.append(((a, y, z, e - a, d, h), bare))
    return out


def neighbours(obj):
    """Cabinets whose row piece can change when obj changes: every other
    cabinet with a tick (cheap, and a cabinet just taken out of a row still
    reaches its old carrier)."""
    return [m for m in getattr(obj.Document, "Objects", [])
            if m is not obj and _is_cabinet(m)
            and (getattr(m, "PlinthWholeRow", False) or getattr(m, "FillerTopWholeRow", False))]
