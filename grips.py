"""
grips.py - grip features on doors and drawer fronts (plan
rahmentuer-griffe.md, rules G1-G12, user 2026-12-20).

Pure (no FreeCAD), so `python3 -m unittest` checks the maths; grip3d.py
builds the bodies from it.

One grip per front (G1), stored on the compartment node next to
front_edges: node["front_grip"] (the right door of a pair may have its own
node["front_grip_r"], otherwise it gets the left one mirrored, Q4 a).
Missing values come from the settings section "grips" (G12) or are
worked out here (G11):

  {"kind": "edge", "bit": "KLE_C177_290",
   "edge": "top"|"bottom"|"left"|"right",  default per cabinet kind (Q5 a)
   "length": 200,                           straight part at full depth
   "offset": 0,                             middle of the grip from the middle of the edge
   "at": "start"|"end",                     from the corner instead: left/bottom or right/top
   "reach": 25,                             deepest point from the edge, at least the bit radius
   "start": "45"|"90"|"s", "end": ...,      lead-in / lead-out (G4)
   "through": false}                        true = cut-out through the front, no profile:
                                            same outline, straight sides, corners with
                                            the bit's radius (user 2026-12-21)
  {"kind": "round", "bit": "...", "diameter": 50,   opening at the face (G6)
   "place": "auto" | {"corner": "top_left"|"top_right"|"bottom_left"|"bottom_right",
                      "a": 60, "b": 60},    grip middle from the side / top or bottom edge
   "through": false,                        true = plain hole, no profile (Q3)
   "rest": 2}                               blind: wood left at the back; null = as set for the bit

Front frame (all results): x along the width from the left edge, z along
the height from the bottom edge, y through the thickness from the face
(y = 0, room side) to the back (y = t). The bit stands at right angles to
the front, tip towards the back, tip_from_back above the back (G2).

Workshop order (Q1): route the cut-out, glue the insert, edge band,
calibrate, press, sand, surface; the grip profile is routed last, so it
runs through the edge band. 3D shows the finished grip (G9).
"""
import math

import i18n

_tr = i18n.translator("grips")

KINDS = ("edge", "round")
EDGES = ("top", "bottom", "left", "right")
LEADS = ("45", "90", "s")
CORNERS = ("top_left", "top_right", "bottom_left", "bottom_right")
BIT_KEYS = ("D", "NL", "S", "R", "r", "neck_d", "collar_d", "collar_height", "tip_from_back")
SECTION = "grips"

# front kinds a grip can sit on; inner drawers get none
FRONTS = ("door_left", "door_right", "drawer", "pair_left", "pair_right")


class BitChoices(dict):
    """The bits of the settings as a choice {id: name}, read when shown
    (a bit added to the settings file shows up without a restart)."""

    def _live(self):
        import settings as ES
        bits = ES.get("grips.bits")
        return {k: str((v or {}).get("name") or k) for k, v in (bits or {}).items()}

    def items(self):
        return self._live().items()

    def get(self, k, default=None):
        return self._live().get(k, default)


def settings(get):
    """The grips section as a dict; get = settings.get / project.get."""
    s = get(SECTION)
    return dict(s) if isinstance(s, dict) else {}


# ---------------------------------------------------------------- bit profile

def _arc(c, rad, a0, a1):
    """Arc piece of the half profile: centre, radius, start and end angle
    (radians, counter-clockwise from +r towards +z), points included."""
    p = lambda a: (c[0] + rad * math.cos(a), c[1] + rad * math.sin(a))
    return {"kind": "arc", "c": c, "rad": rad, "a0": a0, "a1": a1,
            "p0": p(a0), "pm": p((a0 + a1) / 2), "p1": p(a1)}


def _line(p0, p1):
    return {"kind": "line", "p0": p0, "p1": p1}


def check_bit(bit):
    """Missing or wrong values of a bit, [] if it is usable."""
    if not isinstance(bit, dict):
        return list(BIT_KEYS)
    bad = []
    for k in BIT_KEYS:
        try:
            if float(bit[k]) < 0 or (k != "tip_from_back" and float(bit[k]) <= 0):
                bad.append(k)
        except (KeyError, TypeError, ValueError):
            bad.append(k)
    return bad


def profile(bit):
    """Half profile of the bit in (r, z), z from the tip along the axis,
    closed along the axis (user 2026-12-20): tip round R, side at D/2,
    convex R flowing into concave r without an edge (S-curve), r ending
    flat into the underside of the collar, collar up to NL. The head height
    follows from where R and r touch. Raises ValueError if the sizes do not
    allow that shape."""
    R, r = float(bit["R"]), float(bit["r"])
    nl, ch = float(bit["NL"]), float(bit["collar_height"])
    a = float(bit["D"]) / 2 - R             # centre of R (r coordinate)
    rc = float(bit["neck_d"]) / 2 + r       # centre of r
    zc = nl - ch - r                        # r ends at the collar underside
    dr = rc - a
    if a < 0 or abs(dr) >= R + r:
        raise ValueError(_tr("Grip bit: neck and collar do not let R flow into r"))
    b = zc - math.sqrt((R + r) ** 2 - dr ** 2)  # z of the R centre: the circles touch
    if b < R:
        raise ValueError(_tr("Grip bit: head too short for the two radii"))
    th = math.atan2(zc - b, dr)             # direction R centre -> r centre
    cd = float(bit["collar_d"]) / 2
    segs = [_line((0.0, 0.0), (a, 0.0)), _arc((a, R), R, -math.pi / 2, 0.0)]
    if b > R + 1e-6:
        segs.append(_line((a + R, R), (a + R, b)))
    segs.append(_arc((a, b), R, 0.0, th))
    segs.append(_arc((rc, zc), r, th - math.pi, -1.5 * math.pi))   # concave, clockwise
    top = (rc, zc + r)
    segs += [_line(top, (cd, nl - ch)), _line((cd, nl - ch), (cd, nl)),
             _line((cd, nl), (0.0, nl)), _line((0.0, nl), (0.0, 0.0))]
    return segs


def _polyline(segs, n=48):
    pts = []
    for s in segs:
        if s["kind"] == "line":
            pts += [s["p0"], s["p1"]]
        else:
            for i in range(n + 1):
                a = s["a0"] + (s["a1"] - s["a0"]) * i / n
                pts.append((s["c"][0] + s["rad"] * math.cos(a), s["c"][1] + s["rad"] * math.sin(a)))
    return pts


def radius_at(bit, z):
    """Largest bit radius at height z above the tip (the shank above NL)."""
    if z >= float(bit["NL"]):
        return float(bit["S"]) / 2
    if z < 0:
        return 0.0
    pts = _polyline(profile(bit))
    best = 0.0
    for (r0, z0), (r1, z1) in zip(pts, pts[1:]):
        if min(z0, z1) - 1e-9 <= z <= max(z0, z1) + 1e-9:
            rr = max(r0, r1) if abs(z1 - z0) < 1e-9 else r0 + (r1 - r0) * (z - z0) / (z1 - z0)
            best = max(best, rr)
    return best


# ---------------------------------------------------------------- context

def hinge_edge(front):
    """Edge with the hinges, None for drawers."""
    return {"door_left": "left", "pair_left": "left",
            "door_right": "right", "pair_right": "right"}.get(front)


def free_side(front):
    """Side away from the hinges (left/right), None for drawers."""
    return {"left": "right", "right": "left"}.get(hinge_edge(front))


def default_edge(cab_kind, front):
    """Q5 a: base door and drawer: top; wall door: bottom; tall door: the
    side edge away from the hinges."""
    if front == "drawer":
        return "top"
    if cab_kind == "wall":
        return "bottom"
    if cab_kind == "tall":
        return free_side(front) or "top"
    return "top"


def mirrored(grip, cab_kind="base"):
    """The left door's grip for the right door of a pair (Q4 a). Along the
    top/bottom edge left and right swap, on a side edge only the edge."""
    g = dict(grip or {})
    if g.get("kind") == "edge" and (g.get("edge") or default_edge(cab_kind, "pair_left")) in ("left", "right"):
        if g.get("edge"):
            g["edge"] = "right" if g["edge"] == "left" else "left"
        return g
    if g.get("at") in ("start", "end"):
        g["at"] = "end" if g["at"] == "start" else "start"
    if g.get("offset"):
        g["offset"] = -float(g["offset"])
    if g.get("start") or g.get("end"):
        g["start"], g["end"] = g.get("end"), g.get("start")
        g = {k: v for k, v in g.items() if k not in ("start", "end") or v}
    place = g.get("place")
    if isinstance(place, dict) and place.get("corner") in CORNERS:
        v, h = place["corner"].split("_")
        g["place"] = dict(place, corner=v + "_" + ("right" if h == "left" else "left"))
    return g


# ---------------------------------------------------------------- resolve

def _num(v, fallback):
    try:
        return float(v)
    except (TypeError, ValueError):
        return float(fallback)


def face_radius(bit, z):
    """Bit radius at the line seen on the face, z = height of the face above
    the tip. The underside of the collar can lie exactly in the face: it
    only touches there, the line is where r ends."""
    under = float(bit["NL"]) - float(bit["collar_height"])
    if abs(z - under) < 0.05:
        return float(bit["neck_d"]) / 2 + float(bit["r"])
    return radius_at(bit, z)


def resolve(grip, ctx, cfg):
    """Fills every value of a stored grip (G11/G12/Q5).

    ctx: {"cab_kind": base|tall|wall, "front": FRONTS, "w", "h", "t",
          "z_floor": height of the front's bottom edge above the floor,
          "grain": vertical|horizontal (front grain), "edges": {top|bottom|left|right:
          solid lipping width}}
    cfg: settings section "grips".
    Returns (grip or None, [warnings])."""
    warn = []
    if not isinstance(grip, dict) or grip.get("kind") not in KINDS:
        return None, warn
    front = ctx.get("front")
    if front not in FRONTS:
        return None, warn
    bits = cfg.get("bits") or {}
    name = grip.get("bit") or cfg.get("bit")
    bit = bits.get(name)
    bad = check_bit(bit)
    if bad:
        warn.append(_tr("Grip: bit '{0}' is missing or incomplete ({1})").format(name, ", ".join(bad)))
        return None, warn
    try:
        profile(bit)
    except ValueError as e:
        warn.append(str(e))
        return None, warn
    g = {"kind": grip["kind"], "bit": name, "bit_name": str(bit.get("name") or name),
         "bit_values": {k: float(bit[k]) for k in BIT_KEYS}}
    w, h, t = float(ctx["w"]), float(ctx["h"]), float(ctx["t"])
    extra = _num(cfg.get("insert_extra"), 0)
    if g["kind"] == "edge":
        edge = grip.get("edge") or default_edge(ctx.get("cab_kind"), front)
        if edge not in EDGES:
            edge = default_edge(ctx.get("cab_kind"), front)
        if edge == hinge_edge(front):
            warn.append(_tr("Grip: not on the hinge edge"))
            return None, warn
        along = w if edge in ("top", "bottom") else h
        length = _num(grip.get("length"), cfg.get("length"))
        if grip.get("offset") is not None:
            offset = _num(grip["offset"], 0)
        elif edge in ("left", "right") and ctx.get("cab_kind") == "tall":
            # tall door: middle of the grip at the set height above the floor (Q 2a)
            offset = _num(cfg.get("tall_height"), 0) - _num(ctx.get("z_floor"), 0) - along / 2
        else:
            offset = 0.0
        start = str(grip.get("start") or cfg.get("lead"))
        end = str(grip.get("end") or cfg.get("lead"))
        g.update(edge=edge, length=length, offset=offset,
                 start=start if start in LEADS else "45", end=end if end in LEADS else "45",
                 s_radius=_num(cfg.get("s_radius"), 25), along=along,
                 through=bool(grip.get("through")),
                 # through: a straight side, 1 mm past the back
                 tip=-1.0 if grip.get("through") else float(bit["tip_from_back"]))
        if t - g["tip"] <= 0:
            warn.append(_tr("Grip: the front is too thin for this bit"))
            return None, warn
        # deepest point from the edge (user 2026-12-21: fingers need room);
        # the bit alone reaches its radius, more: it runs inside the front
        r = float(bit["D"]) / 2
        g["inset"] = max(0.0, _num(grip.get("reach"), cfg.get("reach")) - r)
        g["face_r"] = r if g["through"] else face_radius(g["bit_values"], t - g["tip"])
        g["at"] = grip.get("at") if grip.get("at") in ("start", "end") else ""
        if r + g["inset"] + extra >= (h if edge in ("top", "bottom") else w):
            warn.append(_tr("Grip: too deep for this front"))
            return None, warn
        # it may run out over a corner (user 2026-12-21), but not miss the front
        mid = along / 2 + offset
        if length <= 0 or (not g["at"] and (mid + length / 2 <= 0 or mid - length / 2 >= along)):
            warn.append(_tr("Grip: does not fit on this edge ({0:.0f} mm)").format(along))
            return None, warn
    else:
        dia = _num(grip.get("diameter"), cfg.get("round_diameter"))
        through = bool(grip.get("through"))
        tip = _num(grip.get("rest"), bit["tip_from_back"])
        x, z = _round_place(grip.get("place"), ctx, cfg)
        g.update(diameter=dia, through=through, x=x, z=z, tip=tip)
        if not through and not 0 < tip < t:
            warn.append(_tr("Grip: the wood left at the back must be less than the front thickness"))
            return None, warn
    g["insert"] = insert(g, ctx, extra, warn)
    g["path"] = path(g, w, h)
    if g["kind"] == "round":
        ins = g["insert"] or {"r": g["ground"]}
        rr = ins["r"]
        if g["x"] - rr < 0 or g["x"] + rr > w or g["z"] - rr < 0 or g["z"] + rr > h:
            warn.append(_tr("Grip: the round grip is too close to the edge"))
            return None, warn
    return g, warn


def _round_place(place, ctx, cfg):
    """Middle (x, z) of a round grip (G11): 'auto' or own corner + a/b."""
    w, h = float(ctx["w"]), float(ctx["h"])
    d = _num(cfg.get("edge_distance"), 0)
    if isinstance(place, dict) and place.get("corner") in CORNERS:
        v, s = place["corner"].split("_")
        a, b = _num(place.get("a"), d), _num(place.get("b"), d)
        return (a if s == "left" else w - a), (h - b if v == "top" else b)
    front, kind = ctx.get("front"), ctx.get("cab_kind")
    if front == "drawer":
        # centred, set distance from the top; too low a front: centred in height
        return w / 2, (h / 2 if h < 2 * d else h - d)
    x = d if free_side(front) == "left" else w - d
    if kind == "wall":
        return x, d
    if kind == "tall":
        z = _num(cfg.get("tall_height"), 0) - _num(ctx.get("z_floor"), 0)
        return x, min(max(z, d), h - d)
    return x, h - d


# ---------------------------------------------------------------- path

def _lead(kind, e, rs, r, rf):
    """Lead-in in (u, n) ending at (0, 0) heading +u, starting e further out,
    where the bit no longer touches the front. u <= 0 on the lead.
    S-curve: two bends of the same radius rs in the line you see on the
    face, leaving the edge without a corner (user 2026-12-21). rf is the bit
    radius at that line; worked out for r, hidden inside, most of the outer
    bend was lost at the edge. The axis runs rs + rf in the outer bend and
    rs - rf in the inner one (it cannot cut tighter than rf). Before the
    S-curve the wider part of the bit still has to come in under the face:
    a run-in arc, the face is not touched by it."""
    if kind == "90":
        return [{"kind": "line", "p0": (0.0, -e), "p1": (0.0, 0.0)}]
    if kind == "45":
        return [{"kind": "line", "p0": (-e, -e), "p1": (0.0, 0.0)}]
    e -= r + 1.0 - rf                               # from where the face line leaves the edge
    r1, r2 = rs + rf, max(rs - rf, 0.5)
    al = math.acos(max(0.0, 1 - e / (r1 + r2)))     # at most 90 degrees
    mid = e - (r1 + r2) * (1 - math.cos(al))        # deeper: straight piece between
    sa, ca = math.sin(al), math.cos(al)
    us = -(r1 + r2) * sa
    p1 = (us + r1 * sa, -e + r1 * (1 - ca))
    p2 = (-r2 * sa, -r2 * (1 - ca))
    be = math.acos(1 - (r - rf + 0.05) / r)          # starts 0.05 outside the front
    out = [{"kind": "arc", "c": (us, -e - r), "p0": (us - r * math.sin(be), -e - r + r * math.cos(be)),
            "p1": (us, -e), "sweep": -be},
           {"kind": "arc", "c": (us, -e + r1), "p0": (us, -e), "p1": p1, "sweep": al}]
    if mid > 1e-6:
        out.append({"kind": "line", "p0": p1, "p1": p2})
    out.append({"kind": "arc", "c": (0.0, -r2), "p0": p2, "p1": (0.0, 0.0), "sweep": -al})
    return out


def _edge_path(g):
    """Path of the bit axis on an edge in (u, n): u along the edge, n into
    the front. The straight part runs g["inset"] inside the edge; an end
    at a corner of the front ("at") runs out there, without a lead."""
    r = g["bit_values"]["D"] / 2
    q = g["inset"]
    e = q + r + 1.0
    mid = g["along"] / 2 + g["offset"]
    u0, u1 = mid - g["length"] / 2, mid + g["length"] / 2
    lead0, lead1 = (_lead(g[k], e, g["s_radius"], r, g["face_r"]) for k in ("start", "end"))
    if g["at"] == "start":
        u0, u1, lead0 = -(r + 1.0), g["length"], []
    elif g["at"] == "end":
        u0, u1, lead1 = g["along"] - g["length"], g["along"] + r + 1.0, []
    uv = [_moved(s, lambda u, n: (u0 + u, q + n), False) for s in lead0]
    uv.append({"kind": "line", "p0": (u0, q), "p1": (u1, q)})
    for s in reversed(lead1):
        m = _moved(s, lambda u, n: (u1 - u, q + n), True)
        m["p0"], m["p1"] = m["p1"], m["p0"]
        if "sweep" in m:
            m["sweep"] = -m["sweep"]
        uv.append(m)
    return uv


def _map_edge(edge, w, h):
    """(u, n) on an edge -> (x, z) in the front, and whether it mirrors."""
    if edge == "top":
        return (lambda u, n: (u, h - n)), True
    if edge == "bottom":
        return (lambda u, n: (u, n)), False
    if edge == "left":
        return (lambda u, n: (n, u)), True
    return (lambda u, n: (w - n, u)), False


def _moved(seg, f, flip):
    s = dict(seg)
    for k in ("p0", "p1", "c"):
        if k in s:
            s[k] = f(*s[k])
    if "sweep" in s and flip:
        s["sweep"] = -s["sweep"]
    return s


def path(g, w, h):
    """Path of the bit axis in the front (x, z): {"segments": [...],
    "joints": [(x, z)...]}. Line: p0 -> p1. Arc: centre c, p0 -> p1, signed
    sweep (counter-clockwise in x-z positive). Round grips: plunge in the
    middle, radial line, full circle (G6); through = plain hole."""
    if g["kind"] == "round":
        c = (g["x"], g["z"])
        if g["through"]:
            return {"segments": [], "joints": [], "hole": {"c": c, "rad": g["diameter"] / 2}}
        pr = g["path_r"]
        segs = [{"kind": "line", "p0": c, "p1": (c[0] + pr, c[1])}] if pr > 1e-6 else []
        if pr > 1e-6:
            segs.append({"kind": "arc", "c": c, "p0": (c[0] + pr, c[1]), "p1": (c[0] + pr, c[1]),
                         "sweep": 2 * math.pi})
        return {"segments": segs, "joints": [c, (c[0] + pr, c[1])] if pr > 1e-6 else [c],
                "clear": {"c": c, "rad": pr}}
    uv = _edge_path(g)
    f, flip = _map_edge(g["edge"], w, h)
    segs = [_moved(s, f, flip) for s in uv]
    joints = [segs[0]["p0"]] + [s["p1"] for s in segs]
    # between the path and the edge everything goes (several passes): only
    # needed when the bit runs inside the front
    clear = None
    if g["inset"] > 1e-6:
        out = -(g["bit_values"]["D"] / 2 + 1.0)
        clear = {"close": [f(uv[-1]["p1"][0], out), f(uv[0]["p0"][0], out)]}
    return {"segments": segs, "joints": joints, "uv": uv, "clear": clear}


def _samples(uv, n=24):
    for s in uv:
        if s["kind"] == "line":
            for i in range(n + 1):
                k = i / n
                yield (s["p0"][0] + (s["p1"][0] - s["p0"][0]) * k,
                       s["p0"][1] + (s["p1"][1] - s["p0"][1]) * k)
        else:
            a0 = math.atan2(s["p0"][1] - s["c"][1], s["p0"][0] - s["c"][0])
            rad = math.hypot(s["p0"][0] - s["c"][0], s["p0"][1] - s["c"][1])
            for i in range(n + 1):
                a = a0 + s["sweep"] * i / n
                yield (s["c"][0] + rad * math.cos(a), s["c"][1] + rad * math.sin(a))


# ---------------------------------------------------------------- insert

def insert(g, ctx, extra, warn):
    """Solid insert (G5/G7/Q2): full thickness, "ground" + extra.
    Edge: rectangle {"edge", "u0", "u1", "depth", "x0", "z0", "x1", "z1", "l", "b",
    "grain"}; None if the solid lipping of that edge is wide enough (Q2 a).
    Round: plug {"x", "z", "r", "l", "b", "grain"} (also for a through hole, Q 1a)."""
    w, h, t = float(ctx["w"]), float(ctx["h"]), float(ctx["t"])
    vertical = str(ctx.get("grain") or "vertical") == "vertical"
    bv = g["bit_values"]
    if g["kind"] == "round":
        if g["through"]:
            g["ground"] = g["diameter"] / 2
        else:
            face_z = t - g["tip"]                   # bit height at the face
            pr = g["diameter"] / 2 - face_radius(bv, face_z)
            if pr < 0:
                warn.append(_tr("Grip: opening smaller than the bit, made as big as the bit"))
                pr = 0.0
            g["path_r"] = pr
            g["ground"] = pr + bv["D"] / 2
        r = g["ground"] + extra
        # a plug is square in the cut list; grain like the front (l = height)
        return {"x": g["x"], "z": g["z"], "r": r, "l": round(2 * r, 1), "b": round(2 * r, 1),
                "d": t, "grain": "along" if vertical else "across"}
    r = bv["D"] / 2
    g["ground"] = r + g["inset"]
    depth = g["ground"] + extra
    lip = _num((ctx.get("edges") or {}).get(g["edge"]), 0)
    if lip >= depth:
        return None
    # extent of the cut along the edge: every bit position that reaches into the front
    uv = _edge_path(g)
    lo, hi = None, None
    for u, n in _samples(uv):
        if n <= -r:
            continue
        half = math.sqrt(r * r - n * n) if n < 0 else r
        lo = u - half if lo is None else min(lo, u - half)
        hi = u + half if hi is None else max(hi, u + half)
    lo, hi = max(0.0, lo - extra), min(g["along"], hi + extra)
    other = h if g["edge"] in ("top", "bottom") else w
    depth = min(depth, other)
    f, _flip = _map_edge(g["edge"], w, h)
    xs, zs = zip(f(lo, 0.0), f(hi, depth))
    along_x = g["edge"] in ("top", "bottom")
    length = hi - lo
    # grain of the insert relative to its length: front grain vertical runs
    # across a strip on the top/bottom edge (Q 1a: follows the veneer)
    grain = ("across" if along_x else "along") if vertical else ("along" if along_x else "across")
    return {"edge": g["edge"], "u0": lo, "u1": hi, "depth": depth,
            "x0": min(xs), "z0": min(zs), "x1": max(xs), "z1": max(zs),
            "l": round(length, 1), "b": round(depth, 1), "d": t, "grain": grain}


def key(g, w, h, t):
    """Key for keeping built grips (same front size + grip = same body)."""
    if not g:
        return None
    skip = {"path", "insert"}
    items = tuple(sorted((k, repr(v)) for k, v in g.items() if k not in skip))
    return (round(w, 2), round(h, 2), round(t, 2), items)


def note():
    """Cut list note on a front with a grip (G9, Q1)."""
    return _tr("Grip: route the cut-out, glue the insert, edge band, calibrate, press, sand, "
               "surface, then route the grip")
