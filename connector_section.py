"""
connector_section.py - machinings per joint and the section across the
joint (round N, N3; D52).

One source for everything that draws or makes the connectors (user
2026-11-10: "can we use it later for the technical drawing svg? and or the
cam export"): machinings() gives the holes/grooves per board (side,
diameter or groove width, depth, position in the board). From that
cut_a() makes the section in the editor; N4 (part drawings), N2 (3D
solids) and later the CAM export read the same machinings.

No Qt, no FreeCAD: everything in mm, testable without a GUI.

Reference system ("canonical"):
  - "through" = the board that runs through, the connector goes into its
    FACE. It lies on the left, x in [-Dd, 0].
  - "butt_joint" = the butting board, the connector goes into its EDGE.
    It lies on the right, x >= 0, y in [0, Ds]; y = 0 is its inner face.
  - t = position of the connector in the thickness of the butting board,
    from the inner face.
alignment() then rotates/mirrors the picture so it looks the way the
corner really looks in the cabinet (top at the top left stays top left).
"""
import math

import rails
import connectors
import connector_catalog as K
import i18n

_tr = i18n.translator("connector_section")

# the sloped top piece (roof_slope.LID_SLOPED; no import here,
# that module needs FreeCAD)
LID_SLOPED = "top_slope"

# Minimum length of the board pieces in the section (mm)
_PIECE_MM = 60.0
# Distance of the dimension lines from the board (mm)
_DIM_DISTANCE = 6.0


def boards(joint, corner_joint="side_through"):
    """(butt_joint, through) of a joint. In the basic construction panels[0]
    butts against panels[1] (top against side, divider side against top,
    shelf against side); "bottom through" at a corner reverses that."""
    butt_joint, through = joint["panels"][0], joint["panels"][1]
    if joint.get("joint_id", "").startswith("corner_") and corner_joint != "side_through":
        butt_joint, through = through, butt_joint
    return butt_joint, through


def _t_in_board(values, d_butt_joint):
    """Position in the butting board from the inner face. Minifix: dimension A
    of the system."""
    if values.get("type") == "cabineo":
        a = K.TYPES["cabineo"]["pocket"]["axis_from_face"]
        return d_butt_joint - a if values.get("drill_side") == "outer" else a
    if values.get("type") == "minifix":
        m = K.minifix_dims(d_butt_joint)
        a = m[0] if m else d_butt_joint / 2.0
        # Housing drilled from outside: dimension A from the outer face
        return d_butt_joint - a if values.get("drill_side") == "outer" else a
    # "distance_from_bottom" = from the inner face, "distance_from_top" = from the outer face
    return connectors.height_position_mm(values.get("height_mode", "centred"),
                                       values.get("height_value_mm", 0.0), d_butt_joint)


def _op(board, side, kind, width, depth, t=None, x=None, role="connectors", frm="inner",
        beside=False):
    """One machining. side "face"/"edge"; t = position across the butting
    board (face of the through board or edge of the butting board), x =
    distance from the butt edge (housing in the face of the butting board),
    frm = side from which the housing is drilled ("inner"/"outer"),
    beside = the dowel beside every screw/Minifix (positions()[1])."""
    return {"board": board, "side": side, "kind": kind, "width": float(width),
            "depth": float(depth), "t": t, "x": x, "role": role, "from": frm,
            "beside": bool(beside)}


def _body(x0, y0, x1, y1, role="connectors", form="cylinder", axis="x",
             length=None, round_=None, beside=False):
    """Connector body in the canonical section plus its 3D form (N2):
    form "cylinder" (axis "x"/"y" in the section, diameter = the other
    extent), "cuboid" or "stadium" (flat with round ends along the
    joint; round_ = section axis in whose plane the ends are round).
    length = extent along the joint (cabinet depth), None = diameter."""
    return {"rect": (min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)), "role": role,
            "shape": form, "axis": axis, "length": length, "round": round_,
            "beside": bool(beside)}


def machinings(values, d_through, d_butt_joint):
    """Holes/grooves and connector bodies of one joint.
    values = connectors.resolve(...); returns {"ops", "body", "t",
    "warning"} in the canonical reference system (see module docstring)."""
    typ = values.get("type", "")
    g = K.size_dims(typ, values.get("size", ""))
    dd, ds = float(d_through), float(d_butt_joint)
    t = _t_in_board(values, ds)
    ops, body = [], []
    # Warning for the board that the connector really weakens: the
    # face of the through board, for the Minifix the butting board (housing)
    warning = K.warning(typ, values.get("size", ""), ds if typ == "minifix" else dd)
    if values.get("mitre") and values.get("warning") and not warning:
        warning = values["warning"]          # substitute at the sloped corner (D425)

    if typ == "dowel" and g:
        _dowel(g, t, ops, body)
    elif typ == "screw" and g:
        # Plain hole through the through board, pilot hole in the edge; in 3D
        # only these holes, no screw (user 2026-12-27, V3)
        d, p = g["d"], g["pilot_hole_d"]
        ops.append(_op("through", "face", "hole", d, dd, t=t, role="screw"))
        ops.append(_op("butt_joint", "edge", "hole", p, g["l"] - dd, t=t, role="screw"))
        body.append(_body(-dd, t - d / 2, 0.0, t + d / 2, role="screw"))
        body.append(_body(0.0, t - p / 2, g["l"] - dd, t + p / 2, role="screw"))
    elif typ == "biscuit" and g:
        depth = g["depth"]
        ops.append(_op("through", "face", "groove", g["d"], depth, t=t))
        ops.append(_op("butt_joint", "edge", "groove", g["d"], depth, t=t))
        body.append(_body(-g["b"] / 2, t - g["d"] / 2, g["b"] / 2, t + g["d"] / 2,
                                form="stadium", length=g["l"], round_="x"))
    elif typ == "clamex_p" and g:
        # Medius: 10 in the face, 14 in the edge
        t_fl = 10.0 if "Medius" in values.get("size", "") else g["depth"]
        ops.append(_op("through", "face", "groove", g["groove_b"], t_fl, t=t))
        ops.append(_op("butt_joint", "edge", "groove", g["groove_b"], g["depth"], t=t))
        body.append(_body(-t_fl + 0.5, t - g["groove_b"] / 2 + 0.5,
                                g["depth"] - 0.5, t + g["groove_b"] / 2 - 0.5,
                                form="stadium", length=g.get("l3d", 56.0), round_="x"))
    elif typ == "domino" and g:
        d, l = g["d"], g["l"]
        face, edge = K.domino_depths(l, dd)
        ops.append(_op("through", "face", "groove", d, face, t=t))
        ops.append(_op("butt_joint", "edge", "groove", d, edge, t=t))
        # Domino sits down to the gap at the bottom of the face milling
        x0 = -face + K.DOMINO_CLEARANCE_MM
        body.append(_body(x0, t - d / 2, x0 + l, t + d / 2,
                                form="stadium", length=g.get("w", 2 * d), round_="y"))
    elif typ == "minifix":
        m = K.minifix_dims(ds)
        b = float(g.get("b", 34)) if g else 34.0
        depth_go = m[1] if m else ds * 0.7
        bz = K.MINIFIX_BOLT
        outer = values.get("drill_side") == "outer"
        ops.append(_op("butt_joint", "face", "housing", 15.0, depth_go, x=b,
                       frm=("outer" if outer else "inner")))
        ops.append(_op("butt_joint", "edge", "hole", bz["edge_d"], b, t=t))
        ops.append(_op("through", "face", "hole", bz["d"], bz["depth"], t=t))
        y0 = ds - depth_go if outer else 0.0
        body.append(_body(b - 7.5, y0, b + 7.5, y0 + depth_go, axis="y"))
        body.append(_body(-bz["depth"], t - 3.0, b, t + 3.0))
    if K.with_dowel(values):
        # Dowel beside every screw/Minifix (user 2026-12-27, V4-V8): in the
        # middle of the board thickness (Minifix) or at the screw's height
        gd = K.size_dims("dowel", values.get("dowel_size", ""))
        if gd:
            _dowel(gd, ds / 2.0 if typ == "minifix" else t, ops, body, beside=True)
    elif typ == "cabineo" and g:
        # Pocket in the face of the butting board, open towards the butt edge;
        # screw from the housing through the edge X deep into the through board
        ta = K.TYPES["cabineo"]["pocket"]
        outer = values.get("drill_side") == "outer"
        # in the section across the joint the pocket is l long (from the edge),
        # along the joint b wide (length along the joint, for the part drawing)
        pocket = _op("butt_joint", "face", "pocket", ta["l"], ta["depth"], x=ta["l"] / 2.0,
                     frm=("outer" if outer else "inner"))
        pocket["length_seam"] = ta["b"]
        ops.append(pocket)
        ops.append(_op("through", "face", "hole", ta["drill_d"], g["x"], t=t))
        gl, gb, gd = ta["housing"]
        y0 = ds - gd if outer else 0.0
        body.append(_body(0.0, y0, gl, y0 + gd, form="cuboid", length=gb))
        body.append(_body(-g["x"], t - ta["drill_d"] / 2, 2.0, t + ta["drill_d"] / 2))
        if ds < ta["depth"] + K.REST_MIN_MM:
            warning = warning or _tr("Cabineo needs a board from {0:g} mm.").format(
                ta["depth"] + K.REST_MIN_MM)
    elif typ == "cabinet_connector_screw" and g:
        sleeve = float(g["sleeve"])
        d = K.CABINET_CONNECTOR_D
        ops.append(_op("through", "face", "hole", d, dd, t=t))
        ops.append(_op("butt_joint", "edge", "hole", d, max(0.0, sleeve - dd), t=t))
        body.append(_body(-dd, t - d / 2, sleeve - dd, t + d / 2))
    elif typ == "shelf_support_row":
        # The shelf lies on the pin: pin below the inner face (y < 0)
        bt = K.SHELF_SUPPORT
        ty = -bt["d"] / 2
        ops.append(_op("through", "face", "hole", bt["d"], bt["depth"], t=ty))
        body.append(_body(-bt["depth"], -bt["d"], bt["overhang"], 0.0))
        t = ty
    return {"ops": ops, "body": body, "t": t, "warning": warning}


def _dowel(g, t, ops, body, beside=False):
    """Dowel holes and body: 12 deep into the face of the through board,
    length - 12 + 2 glue room into the edge (user: "seems right")."""
    d, l = g["d"], g["l"]
    face = 12.0
    ops.append(_op("through", "face", "hole", d, face, t=t, beside=beside))
    ops.append(_op("butt_joint", "edge", "hole", d, l - face + 2.0, t=t, beside=beside))
    body.append(_body(-face, t - d / 2, l - face, t + d / 2, beside=beside))


def _op_rect(op, dd, ds):
    """Outline of a machining in the canonical section."""
    b, depth = op["width"], op["depth"]
    if op["side"] == "face" and op["board"] == "butt_joint":
        y0 = ds - depth if op["from"] == "outer" else 0.0
        return (op["x"] - b / 2, y0, op["x"] + b / 2, y0 + depth)
    y0, y1 = op["t"] - b / 2, op["t"] + b / 2
    if op["board"] == "through":
        return (-min(depth, dd), y0, 0.0, y1)
    return (0.0, y0, depth, y1)


def alignment(butt_joint_name, butt_joint_rect=None, pos=None, through_rect=None):
    """(rotate, sx, sy): how the canonical picture gets to the real position.
    butt_joint_rect = (x0, z0, x1, z1) of the butting board in the front view;
    the side of the through board comes from through_rect (middle), otherwise
    from pos = (x, z) of the joint. Without a position: unchanged."""
    if through_rect:
        pos = ((through_rect[0] + through_rect[2]) / 2.0, (through_rect[1] + through_rect[3]) / 2.0)
    if not butt_joint_rect or not pos:
        return False, 1, 1
    x0, z0, x1, z1 = butt_joint_rect
    mx, mz = (x0 + x1) / 2.0, (z0 + z1) / 2.0
    if (x1 - x0) >= (z1 - z0):
        # lying butting board: through board to the left or right of it;
        # for the bottom the inner face is on top
        return False, (-1 if pos[0] > mx else 1), (-1 if rails.is_bottom(butt_joint_name) else 1)
    # standing butting board: through board above or below it
    return True, (-1 if str(butt_joint_name).endswith("_right") else 1), (-1 if pos[1] < mz else 1)


def _map(rotate, sx, sy, origin=(0.0, 0.0)):
    def f(x, y):
        if rotate:
            x, y = -y, -x
        return x * sx + origin[0], y * sy + origin[1]
    return f


def origin(rotate, sx, sy, butt_joint_rect):
    """Point in the cabinet where the butt edge (through board face) and the
    inner face of the butting board meet = canonical origin."""
    x0, z0, x1, z1 = butt_joint_rect
    if not rotate:
        return (x0 if sx > 0 else x1), (z0 if sy > 0 else z1)
    return (x1 if sx > 0 else x0), (z1 if sy > 0 else z0)


def _rect_map(f, r):
    ax, ay = f(r[0], r[1])
    bx, by = f(r[2], r[3])
    return (min(ax, bx), min(ay, by), max(ax, bx), max(ay, by))


def cut_a(values, d_through, d_butt_joint, butt_joint_name="", butt_joint_rect=None, pos=None,
              continuous=False, through_rect=None, in_cabinet=False, piece_mm=_PIECE_MM,
              margin_mm=15.0, part="main"):
    """Section across the joint through a connector, to scale in mm.
    The front view of the cabinet is itself such a section: in_cabinet=True
    puts the picture at the real place (cabinet coordinates of the front
    view), otherwise the origin lies at the butt edge.
    continuous = the through board continues on both sides
    (T joint, divider side/shelf). piece_mm = how far the boards are shown
    at least, margin_mm how far beyond the connector (connector sheet: both
    shorter than in the editor).
    Returns {"shapes", "warning"};
    shapes: {"kind": "board"|"hole"|"part", "rect": (x0,y0,x1,y1)} and
    {"kind": "dim", "p0", "p1", "text"} in the real position (y up).
    part "main" = section through the connector on its spot, "beside" =
    through the dowel beside a screw/Minifix (own small section, user
    2026-12-27: not drawn over each other)."""
    dd, ds = float(d_through), float(d_butt_joint)
    b = machinings(values, dd, ds)
    if part == "beside":
        own = [op for op in b["ops"] if op["beside"]]
        b = dict(b, ops=own, body=[k for k in b["body"] if k["beside"]],
                 t=own[0]["t"] if own else b["t"])
    else:
        b = dict(b, ops=[op for op in b["ops"] if not op["beside"]],
                 body=[k for k in b["body"] if not k["beside"]])
    rects = [_op_rect(op, dd, ds) for op in b["ops"]]
    body = list(b["body"])
    farthest = max([r[2] for r in rects] + [k["rect"][2] for k in body] + [0.0])
    piece = max(piece_mm, farthest + margin_mm)
    bottom = -piece
    top = ds + piece if continuous else ds

    shapes = [{"kind": "board", "rect": (-dd, bottom, 0.0, top)},
              {"kind": "board", "rect": (0.0, 0.0, piece, ds)}]
    shapes += [{"kind": "hole", "rect": r} for r in rects]
    shapes += [{"kind": "part", "rect": k["rect"]} for k in body]

    a = _DIM_DISTANCE
    # vertical dimensions from inside to outside, each in its own column (user
    # 2026-11-24: cup depth and height in the board lay on top of each other):
    # depth of the housing hole/pocket, height in the board, board thickness
    # outside. The thickness of the through board directly below the butt
    # joint instead of at the end of the piece (so the detail in the editor
    # zooms closer)
    vertical = []
    dims = [((-dd, -2 * a), (0.0, -2 * a), "{0:g}".format(dd))]
    # Depths per board above the butting board
    top_dim = ds + a
    for op in b["ops"]:
        r = _op_rect(op, dd, ds)
        if op["side"] == "face" and op["board"] == "butt_joint":
            # Housing hole (Minifix): to the middle of the hole; pocket
            # (Cabineo): its length from the edge; nobody drills at the middle
            # of the pocket (user 2026-11-11: "16.75 to middle??")
            until = r[2] if op["kind"] == "pocket" else op["x"]
            dims.append(((0.0, top_dim + a), (until, top_dim + a),
                          "{0:g}".format(round(until, 2))))
            vertical.append((r[2] + a, r[1], r[3], "{0:g}".format(op["depth"])))
        elif op["board"] == "through":
            dims.append(((r[0], top_dim), (0.0, top_dim),
                          "{0:g}".format(round(r[2] - r[0], 1))))
        else:
            dims.append(((0.0, top_dim), (r[2], top_dim),
                          "{0:g}".format(round(r[2], 1))))

    if values.get("type") != "shelf_support_row" and rects:
        vertical.append((farthest + a, 0.0, b["t"], "{0:g}".format(round(b["t"], 1))))
    vertical.append((farthest + a, 0.0, ds, "{0:g}".format(ds)))
    x_before = None
    for x, y0, y1, text in vertical:
        if x_before is not None:
            x = max(x, x_before + 2 * a)
        dims.append(((x, y0), (x, y1), text))
        x_before = x

    # the same distance only once (Minifix: housing middle 34 from the edge
    # and bolt hole 34 deep, user 2026-11-11: "34 twice")
    once, seen = [], set()
    for p0, p1, text in dims:
        horiz = abs(p0[1] - p1[1]) < 1e-6
        key = (horiz, round(min(p0[0], p1[0]) if horiz else min(p0[1], p1[1]), 2),
                round(max(p0[0], p1[0]) if horiz else max(p0[1], p1[1]), 2), text)
        if key not in seen:
            seen.add(key)
            once.append((p0, p1, text))
    dims = once

    location = alignment(butt_joint_name, butt_joint_rect, pos, through_rect)
    null = origin(*location, butt_joint_rect) if (in_cabinet and butt_joint_rect) else (0.0, 0.0)
    f = _map(*location, origin=null)
    out = [{"kind": x["kind"], "rect": _rect_map(f, x["rect"])} for x in shapes]
    for p0, p1, text in dims:
        m = {"kind": "dim", "p0": f(*p0), "p1": f(*p1), "text": text}
        if p0 == (-dd, -2 * a) and p1 == (0.0, -2 * a):
            m["through"] = True      # thickness of the through board: does not tilt along (D429)
        out.append(m)
    return {"shapes": out, "warning": b["warning"]}


def window(shapes, margin=4.0):
    """Area (x0, y0, x1, y1) around all shapes and dimensions, for the zoom."""
    xs, ys = [], []
    for f in shapes:
        if f["kind"] == "dim":
            xs += [f["p0"][0], f["p1"][0]]
            ys += [f["p0"][1], f["p1"][1]]
        else:
            xs += [f["rect"][0], f["rect"][2]]
            ys += [f["rect"][1], f["rect"][3]]
    return (min(xs) - margin, min(ys) - margin, max(xs) + margin, max(ys) + margin)


# ── Position of a joint in the cabinet (editor and 3D, N2a) ───────────────

def corner_joint(obj, joint_id):
    """"side through"/"bottom through" of a corner from CornerJointTopLeft etc."""
    if not joint_id.startswith("corner_"):
        return "side_through"
    # rail corners ("corner_top_left#front") follow the corner of their board
    basis = rails.corner_basis(joint_id)
    import side_length
    prop = side_length.CORNER_JOINT.get(basis, "")
    return str(getattr(obj, prop, "side_through")) if prop else "side_through"


def box_rect(name, joint, panels, s, h, all_joints=()):
    """Front view rectangle of a board: panels (connectors.panel_geometry),
    beams of the interior parts."""
    if name in panels:
        return panels[name]
    if name == LID_SLOPED and "top" in panels:
        # the sloped piece lies in the front view like the top (D436)
        return panels["top"]
    if joint.get("panels") and name == joint["panels"][0] and joint.get("beam"):
        return joint["beam"]
    for j in all_joints:
        if j.get("panels") and j["panels"][0] == name and j.get("beam"):
            return j["beam"]
    return None


def location(joint, panels, s, h, all_joints=(), corner=None, depths=None):
    """Everything section and 3D need to know about the boards of a joint,
    or None without known boards. depths = {board: (y0, y1)}
    (connectors.depths_ranges): then the joint only applies where BOTH
    boards are, and the positions count from their front/back edge."""
    if not joint.get("panels") or joint.get("kink"):
        # Mitre at the kink (D434): its own calculation (kink_body)
        return None
    butt_joint, through = boards(joint, corner or joint.get("corner", "side_through"))
    butt_joint_rect = box_rect(butt_joint, joint, panels, s, h, all_joints)
    if butt_joint_rect is None:
        return None
    through_rect = box_rect(through, joint, panels, s, h, all_joints)

    def thickness(r):
        return (round(min(abs(r[2] - r[0]), abs(r[3] - r[1])), 2) or s) if r else s
    # {board: (y0, y1[, core_y0, core_y1])}, y0/y1 finished with edge band
    y_boards = {n: tuple(depths[n]) for n in (butt_joint, through) if depths and n in depths}
    seam = None
    if len(y_boards) == 2:
        a = max(y_boards[butt_joint][0], y_boards[through][0])
        b = min(y_boards[butt_joint][1], y_boards[through][1])
        seam = (a, b) if b > a else None
    d_butt_joint = thickness(butt_joint_rect)
    across = _across(joint, butt_joint, through, butt_joint_rect, through_rect, y_boards)
    if across:
        seam, d_butt_joint = across["joint_gap"], across["d_butt_joint"]
    return {"butt_joint": butt_joint, "through": through, "butt_joint_rect": butt_joint_rect,
            "through_rect": through_rect, "d_butt_joint": d_butt_joint,
            "d_through": thickness(through_rect), "pos": joint.get("pos"),
            "continuous": not joint.get("joint_id", "").startswith("corner_"),
            "joint_gap": seam, "y_boards": y_boards, "joint_id": joint.get("joint_id"),
            "across": across, "locations": joint.get("rows_y"),
            # sloped top (D425): plane of its top face
            "plane": joint.get("lid_plane")}


def _across(joint, butt_joint, through, butt_joint_rect, through_rect, y_boards):
    """Standing rail that butts against the side (round X, user
    2026-11-11, D137): the joint then runs in the HEIGHT (z), the depth (y)
    lies across it. The front view is not a section through the joint
    here; the calculation uses an imagined view in which y takes the role
    of z (z' = sign * y). sign so that the inner face of the rail
    (towards the interior: front rail at the back, back rail at the front)
    lies where it lies for a lying rail at top/bottom; then
    alignment/origin/machinings apply unchanged. Positions count along z
    from the bottom edge of the joint. None without a standing rail or
    without depths."""
    if not joint.get("upright") or not str(butt_joint).startswith("rail_") \
            or butt_joint not in y_boards or not through_rect:
        return None
    t = y_boards[butt_joint]
    ty0, ty1 = (t[2], t[3]) if len(t) > 3 else (t[0], t[1])
    d = y_boards.get(through)
    dy0, dy1 = (d[0], d[1]) if d else (ty0, ty1)
    front = str(butt_joint).endswith("_front")
    sign = (1 if front else -1) * (-1 if rails.is_top(butt_joint) else 1)

    def line(a, b):
        return tuple(sorted((round(sign * a, 3), round(sign * b, 3))))
    z0 = max(butt_joint_rect[1], through_rect[1])
    z1 = min(butt_joint_rect[3], through_rect[3])
    sa, sb = line(ty0, ty1)
    da, db = line(dy0, dy1)
    return {"sign": sign, "d_butt_joint": round(ty1 - ty0, 2),
            "butt_joint_rect": (butt_joint_rect[0], sa, butt_joint_rect[2], sb),
            "through_rect": (through_rect[0], da, through_rect[2], db),
            "z": (butt_joint_rect[1], butt_joint_rect[3]),
            "joint_gap": (z0, z1) if z1 > z0 else None}


def _cut_rects(lg):
    """(butt_joint_rect, through_rect) of the view in which the front view is a
    section through the joint: otherwise the real one, with a standing rail
    the imagined one (see _across)."""
    q = lg.get("across")
    return (q["butt_joint_rect"], q["through_rect"]) if q else (lg["butt_joint_rect"], lg["through_rect"])


def _cut_mapping(lg):
    """(f, rotate, sx, sy): canonical section -> view (_cut_rects)."""
    sr, dr = _cut_rects(lg)
    rotate, sx, sy = alignment(lg["butt_joint"], sr, lg["pos"], dr)
    return _map(rotate, sx, sy, origin(rotate, sx, sy, sr)), rotate, sx, sy


def _lid_rect(lg):
    if lg.get("butt_joint") in ("top", LID_SLOPED):
        return lg["butt_joint_rect"]
    if lg.get("through") in ("top", LID_SLOPED):
        return lg["through_rect"]
    return None


def _x_seam(lg):
    """x of the joint in the front view: top between the sides -> the
    inner face of the side, otherwise the middle of the butting board."""
    sr, dr = lg["butt_joint_rect"], lg["through_rect"]
    if lg.get("butt_joint") in ("top", LID_SLOPED) and dr:
        return dr[2] if (sr[0] + sr[2]) / 2.0 > (dr[0] + dr[2]) / 2.0 else dr[0]
    return (sr[0] + sr[2]) / 2.0


def height_offset(lg, y):
    """Sloped top (D425): how much lower the joint sits at depth y than at
    the straight top of the front view (<= 0). The top is sloped where the
    slope cuts it, otherwise straight: the real position is the lower of
    the two. 0 without a plane."""
    e = (lg or {}).get("plane")
    r = _lid_rect(lg or {}) if e else None
    if not e or r is None:
        return 0.0
    c0, gx, gy, t_v = e
    real = c0 + gx * _x_seam(lg) + gy * float(y) - t_v / 2.0
    return min(0.0, real - (r[1] + r[3]) / 2.0)


def _incline(lg):
    """(axis, deg) of the top's incline: "x" = falls towards the back (rotation
    about x), "y" = to the left/right (about y); None without a plane."""
    e = (lg or {}).get("plane")
    if not e:
        return None
    _c0, gx, gy, _t = e
    if abs(gy) > 1e-9:
        return "x", math.degrees(math.atan(gy))
    if abs(gx) > 1e-9:
        return "y", -math.degrees(math.atan(gx))
    return None


def count_for(values, length):
    """Count on a joint of this length (D439, user 2026-11-26): from the
    guide value "distance in between": (length - front - back) /
    guide value, rounded, plus 1; if there is nothing in between, one. A
    count typed in at the joint stays (D438). Without a guide value (older
    calls, tests): the count."""
    rw = float(values.get("guide_mm") or 0)
    if values.get("count_own") or rw <= 0:
        return int(values.get("count", 2))
    span = float(length) - float(values.get("distance_front_mm", 50.0)) \
        - float(values.get("distance_back_mm", 50.0))
    if span <= 0:
        return 1
    return int(math.floor(span / rw + 0.5)) + 1


def positions(values, lg, depth):
    """(locations, screw locations) along the joint, y from the cabinet front
    edge. With lg["joint_gap"] from the front/back edge of the joint,
    otherwise over the whole cabinet depth. Dowels beside a screw/Minifix
    ("mit Dübel"): dowel_distance_mm next to every one, towards the middle
    of the joint."""
    if K.without(values.get("type")):
        return [], []                       # glue only (D432)
    if K.hole_row(values.get("type")):
        # Shelf supports: the pins sit in the rows of the hole row
        # (shelf_supports.rows, stamped onto the entry during the build, D417)
        return [round(float(y), 1) for y in ((lg or {}).get("locations") or [])], []
    a, b = (lg or {}).get("joint_gap") or (0.0, float(depth))
    av = float(values.get("distance_front_mm", 50.0))
    ah = float(values.get("distance_back_mm", 50.0))
    # Top falls towards the back (D425 R4): distances along the slope
    e = (lg or {}).get("plane")
    c = 1.0 / math.sqrt(1.0 + e[2] ** 2) if e and not (lg or {}).get("across") else 1.0
    # only if the whole joint lies under the slope (otherwise kink)
    # (the sloped top piece is fully sloped, even if at the kink it still
    # lies above the straight one because of the mitre, D436)
    whole = LID_SLOPED in ((lg or {}).get("butt_joint"), (lg or {}).get("through"))
    if c < 1.0 and not whole and not (height_offset(lg, a) < -0.05 and height_offset(lg, b) < -0.05):
        c = 1.0
    if c < 1.0 - 1e-9 and (b - a) / c > av + ah + 1e-6:
        locations = [round(a + y * c, 1) for y in connectors.compute_positions(
            (b - a) / c, count_for(values, (b - a) / c), av, ah)]
        offset, middle = _beside_mm(values) * c, (a + b) / 2.0
        next_to = [y + (offset if y <= middle else -offset) for y in locations]
        return locations, [y for y in next_to if a < y < b]
    if b - a <= av + ah + 1e-6:
        # short joint (rail, round T): one connector in the middle (also
        # when front + back exactly fill the joint, otherwise all connectors
        # lay at one spot)
        locations = [round((a + b) / 2.0, 1)]
    else:
        locations = [round(a + y, 1) for y in connectors.compute_positions(
            b - a, count_for(values, b - a), av, ah)]
    offset, middle = _beside_mm(values), (a + b) / 2.0
    next_to = [y + (offset if y <= middle else -offset) for y in locations]
    return locations, [y for y in next_to if a < y < b]


def _beside_mm(values):
    """Distance of the dowel beside a screw/Minifix (middle to middle)."""
    return float(values.get("dowel_distance_mm", 15.0) or 0.0)


def _rotate(pt, c, grad):
    """Rotate point (x, z) about c, like FreeCAD about +y (3D solids, D425)."""
    a = math.radians(grad)
    x, z = pt[0] - c[0], pt[1] - c[1]
    return (c[0] + x * math.cos(a) + z * math.sin(a), c[1] - x * math.sin(a) + z * math.cos(a))


def _rect_poly(r):
    return [(r[0], r[1]), (r[2], r[1]), (r[2], r[3]), (r[0], r[3])]


def _bbox(pts):
    xs, zs = [p[0] for p in pts], [p[1] for p in pts]
    return (min(xs), min(zs), max(xs), max(zs))


def _tilt(shapes, dz, grad, through_straight=True):
    """Shapes of a connector at the sloped top (D429): dz lower and
    rotated by deg (about the middle of holes and connector), as in 3D.
    Rectangles become polygons ("poly"), "rect" stays their outline."""
    def start(p):
        return (p[0], p[1] + dz)
    core = [f["rect"] for f in shapes if f["kind"] in ("hole", "part")]
    if not core:
        return shapes
    b = _bbox([q for r in core for q in ((r[0], r[1] + dz), (r[2], r[3] + dz))])
    c = ((b[0] + b[2]) / 2.0, (b[1] + b[3]) / 2.0)
    out = []
    for f in shapes:
        if f["kind"] == "dim":
            if f.get("through") and through_straight:
                # the through board (side) stands straight: only moves down
                out.append(dict(f, p0=start(f["p0"]), p1=start(f["p1"])))
            else:
                out.append(dict(f, p0=_rotate(start(f["p0"]), c, grad), p1=_rotate(start(f["p1"]), c, grad)))
            continue
        poly = [_rotate(start(p), c, grad) for p in (f.get("poly") or _rect_poly(f["rect"]))]
        out.append(dict(f, poly=poly, rect=_bbox(poly)))
    return out


def kink_cut(values, kink):
    """Section through the connector in the mitre at the kink (D434, step
    2): groove/hole and connector across the mitre, half in each of the
    two top pieces, as polygons in cabinet coordinates; dimensions: the
    depth in each piece. None without a connector ("none", "glue only")."""
    typ = values.get("type", "")
    m = _kink_dims(typ, K.size_dims(typ, values.get("size", "")))
    if K.without(typ) or m is None:
        return None
    ts, wd, across, thick = m["ts"], m["wd"], m["across"], m["thick"]
    if kink.get("axis") == 1:
        return _kink_front(values, kink, m)
    (xa, za), (xi, zi) = kink["outer"], kink["inner"]
    mx, mz = (xa + xi) / 2.0, (za + zi) / 2.0
    th = math.atan2(-(xi - xa), (zi - za))
    nx, nz = math.cos(th), math.sin(th)
    tx, tz = -nz, nx

    def pt(n, t):
        return (mx + n * nx + t * tx, mz + n * nz + t * tz)

    def quad(n0, n1, t0, t1):
        return [pt(n0, t0), pt(n1, t0), pt(n1, t1), pt(n0, t1)]
    shapes = []
    for kind, (n0, n1, t0, t1) in (("hole", (-ts, ts, -wd / 2.0, wd / 2.0)),
                                  ("part", (-across / 2.0, across / 2.0, -thick / 2.0, thick / 2.0))):
        poly = quad(n0, n1, t0, t1)
        shapes.append({"kind": kind, "poly": poly, "rect": _bbox(poly)})
    a = wd / 2.0 + _DIM_DISTANCE
    for n0, n1 in ((-ts, 0.0), (0.0, ts)):
        shapes.append({"kind": "dim", "p0": pt(n0, a), "p1": pt(n1, a),
                       "text": "{0:g}".format(round(ts, 1))})
    # Thickness and position in the thickness at the straight piece,
    # vertical as at the corners (user 2026-11-26: dimensions like the other
    # joints)
    d = za - zi
    side = 1.0 if xi >= xa else -1.0          # the straight piece
    x1 = xi + side * (max(ts, across / 2.0) + 2 * _DIM_DISTANCE)
    shapes.append({"kind": "dim", "p0": (x1, zi), "p1": (x1, za), "text": "{0:g}".format(round(d, 1))})
    x2 = x1 + side * 2 * _DIM_DISTANCE
    shapes.append({"kind": "dim", "p0": (x2, zi), "p1": (x2, zi + d / 2.0),
                   "text": "{0:g}".format(round(d / 2.0, 1))})
    return {"shapes": shapes, "warning": values.get("warning") if values.get("mitre") else None}


def _kink_front(values, kink, m):
    """Kink in the width (R6) in the front view: it looks along the mitre,
    the connectors lie side by side in x. Per position groove and
    connector, as high as they look tilted from the front; chain of the
    distances above the top."""
    (ya, za), (yi, zi) = kink["outer"], kink["inner"]
    mz = (za + zi) / 2.0
    th = math.atan2(-(yi - ya), (zi - za))
    s_, c_ = abs(math.sin(th)), abs(math.cos(th))
    h_hole = (2 * m["ts"] * s_ + m["wd"] * c_) / 2.0
    h_part = (m["across"] * s_ + m["thick"] * c_) / 2.0
    f0, f1 = kink["joint_gap"]
    locations, _ = positions(values, {"joint_gap": (f0, f1)}, 0.0)
    shapes = []
    # only one in the middle as a placeholder: at the ends they would lie
    # on the connectors of the corners (user 2026-11-26); the chain shows all
    for x in [(f0 + f1) / 2.0] if locations else []:
        shapes.append({"kind": "hole", "rect": (x - m["groove_v"] / 2.0, mz - h_hole,
                                               x + m["groove_v"] / 2.0, mz + h_hole)})
        shapes.append({"kind": "part", "rect": (x - m["long"] / 2.0, mz - h_part,
                                               x + m["long"] / 2.0, mz + h_part)})
    top = za + _DIM_DISTANCE
    chain = [f0] + list(locations) + [f1]
    for a_, b_ in zip(chain, chain[1:]):
        if b_ - a_ > 0.05:
            shapes.append({"kind": "dim", "p0": (a_, top), "p1": (b_, top),
                           "text": "{0:g}".format(round(b_ - a_, 1))})
    return {"shapes": shapes, "warning": values.get("warning") if values.get("mitre") else None}


def cut_in_cabinet(values, lg, part="main"):
    """cut_a at the real place of the front view. Standing rail: the front
    view looks along the joint, there the view from the front
    (_front_across)."""
    if lg.get("across"):
        return _front_across(values, lg)
    s = cut_a(values, lg["d_through"], lg["d_butt_joint"], lg["butt_joint"], lg["butt_joint_rect"],
                  lg["pos"], continuous=lg["continuous"],
                  through_rect=lg["through_rect"], in_cabinet=True, part=part)
    # sloped top (D429): connector as low and as tilted as in 3D,
    # in the middle of the joint
    if lg.get("plane") and lg.get("joint_gap"):
        a, b = lg["joint_gap"]
        dz = height_offset(lg, (a + b) / 2.0)
        if dz < -0.05:
            n = _incline(lg)
            s = dict(s, shapes=_tilt(s["shapes"], dz, n[1] if n and n[0] == "y" else 0.0,
                                       through_straight=lg.get("through") != "top"))
    return s


def _front_across(values, lg):
    """Front view of a standing rail at the side (round X): the connectors
    above each other, per position their extent in x and z, dimensions of
    the positions from the bottom/top edge and of the depths in both
    boards. Same format as cut_a ({"shapes", "warning"})."""
    q = lg["across"]
    b = machinings(values, lg["d_through"], lg["d_butt_joint"])
    f = _cut_mapping(lg)[0]
    locations, _ = positions(values, lg, 0.0)
    z0, z1 = q["z"]
    fz0, fz1 = q["joint_gap"] or (z0, z1)
    sx0, _, sx1, _ = lg["through_rect"]
    tx0, _, tx1, _ = lg["butt_joint_rect"]
    right = (tx0 + tx1) / 2.0 > (sx0 + sx1) / 2.0      # rail to the right of the side
    ops = [(op, _rect_map(f, _op_rect(op, lg["d_through"], lg["d_butt_joint"])))
           for op in b["ops"] if not op["beside"]]
    farthest = max([abs((r[2] if right else r[0]) - (sx1 if right else sx0)) for _, r in ops] + [0.0])
    piece = max(_PIECE_MM, farthest + 15.0)
    rail = (sx1, z0, sx1 + piece, z1) if right else (sx0 - piece, z0, sx0, z1)
    shapes = [{"kind": "board", "rect": (sx0, z0 - piece, sx1, z1)},
              {"kind": "board", "rect": rail}]
    for op, r in ops:
        length = _length_along_seam(op, values)
        for z in locations:
            shapes.append({"kind": "hole", "rect": (r[0], z - length / 2.0, r[2], z + length / 2.0)})
    for k in body_3d(values, lg, 0.0):
        if not k["beside"]:
            x0, _, za, x1, _, zb = k["box"]
            shapes.append({"kind": "part", "rect": (x0, za, x1, zb)})
    a = _DIM_DISTANCE
    outer = (rail[2] + a) if right else (rail[0] - a)
    chain = [fz0] + list(locations) + [fz1]
    for za, zb in zip(chain, chain[1:]):
        if zb - za > 0.05:
            shapes.append({"kind": "dim", "p0": (outer, za), "p1": (outer, zb),
                           "text": "{0:g}".format(round(zb - za, 1))})
    bottom = z0 - piece - a
    for op, r in ops:
        if op["side"] == "edge" or op["board"] == "through":
            shapes.append({"kind": "dim", "p0": (r[0], bottom), "p1": (r[2], bottom),
                           "text": "{0:g}".format(op["depth"])})
            bottom -= a
    return {"shapes": shapes, "warning": b["warning"]}


def body_3d(values, lg, depth):
    """Connector bodies in cabinet coordinates (x width, y depth from the
    front edge, z height) at every position along the joint, the same
    positions as the part drawings (connectors.compute_positions over the
    cabinet depth). Returns: list {"role", "shape", "box": (x0, y0,
    z0, x1, y1, z1), "axis": "x"/"y"/"z", "round": axis or None}.
    Dowels beside a screw/Minifix: one per connector, dowel_distance_mm
    beside it towards the middle of the joint. Standing rail (lg["across"]):
    the positions run in z, the section lies in x/y (see _across)."""
    b = machinings(values, lg["d_through"], lg["d_butt_joint"])
    f, rotate, _, _ = _cut_mapping(lg)
    # Section axis -> world axis (front view x/z)
    world = {"x": "z", "y": "x"} if rotate else {"x": "x", "y": "z"}
    q = lg.get("across")
    # standing rail: view z is the depth, the joint runs in z
    swap = {"x": "x", "z": "y", "y": "z"} if q else {"x": "x", "y": "y", "z": "z"}
    locations, next_to = positions(values, lg, depth)
    incline = None if q else _incline(lg)
    out = []
    for k in b["body"]:
        x0, z0, x1, z1 = _rect_map(f, k["rect"])
        if k["shape"] == "cylinder":
            axis = world[k["axis"]]
            length = (z1 - z0) if axis == "x" else (x1 - x0)
        else:
            axis, length = "y", k["length"]
        for y in (next_to if k["beside"] else locations):
            if q:
                ya, yb = sorted((z0 / q["sign"], z1 / q["sign"]))
                box = (x0, ya, y - length / 2.0, x1, yb, y + length / 2.0)
            else:
                # sloped top (D425): to the real height at this depth
                dz = height_offset(lg, y)
                box = (x0, y - length / 2.0, z0 + dz, x1, y + length / 2.0, z1 + dz)
            round_ = world.get(k["round"]) if k["round"] else None
            entry = {"role": k["role"], "beside": k["beside"], "shape": k["shape"], "axis": swap[axis],
                       "round": swap[round_] if round_ else None, "box": box}
            # Lamello, Domino, Clamex lie in the plane of the board and
            # tilt with it; dowels stay perpendicular to the joint face
            if incline and k["shape"] != "cylinder" and not q and height_offset(lg, y) < -0.05:
                entry["incline"] = incline
            out.append(entry)
    return out


def _kink_dims(typ, g):
    """Dimensions of the connector in the mitre at the kink (D434), one source
    for 3D, section and part drawing: ts = depth per piece across the
    mitre, wd = width of the groove/hole, across/thick = connector across the
    mitre and in the thickness, long = connector along the joint, groove_v =
    groove along the joint, form = 3D form. None for other types."""
    if not g:
        return None
    if typ == "dowel":
        return {"ts": g["l"] / 2.0 + 1.0, "wd": g["d"], "across": g["l"], "thick": g["d"],
                "long": g["d"], "groove_v": g["d"], "shape": "cylinder"}
    if typ == "biscuit":
        return {"ts": g["depth"], "wd": g["d"], "across": g["b"], "thick": g["d"],
                "long": g["l"], "groove_v": g["groove_l"], "shape": "stadium"}
    if typ == "clamex_p":
        return {"ts": g["depth"], "wd": g["groove_b"], "across": 2 * g["depth"] - 1.0,
                "thick": g["groove_b"] - 1.0, "long": g.get("l3d", 56.0),
                "groove_v": g.get("l3d", 56.0), "shape": "stadium"}
    if typ == "domino":
        w = g.get("w", 2 * g["d"])
        return {"ts": g["l"] / 2.0 + K.DOMINO_CLEARANCE_MM, "wd": g["d"], "across": g["l"],
                "thick": g["d"], "long": w, "groove_v": w, "shape": "cuboid"}
    return None


def kink_part(values, kink, end, thickness, y0_board, b, depth, text, x_middle=0.0):
    """Machinings of ONE top piece at the mitre at the kink (D434,
    step 3) in part coordinates like part_machinings: per position
    a groove/hole in the end grain ("edge", end = side towards the kink),
    centred in the thickness, ts deep across the mitre. "glue only": the
    glue mark at this edge. Slope at the back (axis 1, R6): the kink
    runs in the width, the mitre is the front or back edge
    ("edge_v", side_v = end), positions along u from x_middle."""
    typ = values.get("type", "")
    a, e_ = kink["joint_gap"]
    if kink.get("axis") == 1:
        return _kink_part_along(values, kink, end, thickness, x_middle, depth, text)
    if K.glue(typ):
        return [{"kind": "glue", "role": "glue", "type": typ, "text": text, "side": "edge",
                 "end": end, "v": round((a + e_) / 2.0 - y0_board - b / 2.0, 1),
                 "length_v": round(e_ - a, 1), "joint_id": kink.get("joint_id")}]
    m = _kink_dims(typ, K.size_dims(typ, values.get("size", "")))
    if K.without(typ) or m is None:
        return []
    locations, _ = positions(values, {"joint_gap": (a, e_)}, depth)
    out = []
    for i, y in enumerate(locations):
        out.append({"kind": "edge", "end": end, "w": round(thickness / 2.0, 2),
                    "v": round(y - y0_board - b / 2.0, 1), "width_w": round(m["wd"], 2),
                    "length_v": round(m["groove_v"], 2), "round": typ == "dowel",
                    "depth": round(m["ts"], 1), "type": typ, "size": values.get("size", ""),
                    "text": text, "role": "connectors", "style": "hole" if typ == "dowel" else "groove",
                    "t_location": round(thickness / 2.0, 1), "kit": f"{kink.get('joint_id')}#{i}",
                    "joint_id": kink.get("joint_id")})
    return out


def _kink_part_along(values, kink, side_v, thickness, x_middle, depth, text):
    """kink_part for the kink in the width (R6): groove/hole in the
    long edge (front -1 / back +1)."""
    typ = values.get("type", "")
    a, e_ = kink["joint_gap"]
    if K.glue(typ):
        return [{"kind": "glue", "role": "glue", "type": typ, "text": text, "side": "edge_v",
                 "side_v": side_v, "u": round((a + e_) / 2.0 - x_middle, 1),
                 "length_u": round(e_ - a, 1), "joint_id": kink.get("joint_id")}]
    m = _kink_dims(typ, K.size_dims(typ, values.get("size", "")))
    if K.without(typ) or m is None:
        return []
    locations, _ = positions(values, {"joint_gap": (a, e_)}, depth)
    return [{"kind": "edge_v", "side_v": side_v, "u": round(x - x_middle, 1),
             "w": round(thickness / 2.0, 2), "width_w": round(m["wd"], 2),
             "length_u": round(m["groove_v"], 2), "round": typ == "dowel", "depth": round(m["ts"], 1),
             "type": typ, "size": values.get("size", ""), "text": text, "role": "connectors",
             "style": "hole" if typ == "dowel" else "groove", "t_location": round(thickness / 2.0, 1),
             "kit": f"{kink.get('joint_id')}#{i}", "joint_id": kink.get("joint_id")}
            for i, x in enumerate(locations)]


def kink_body(values, kink, depth):
    """3D bodies of the connector in the mitre at the kink (D434 R3/R4): in
    the mitre face, centred in the board thickness, across the mitre, half
    in each of the two top pieces. Distances along the joint as at
    the corners (positions). kink = {"outer", "inner" (x, z), "y"} in the
    cabinet system. The bodies lie axis-parallel around their middle and
    tilt with "incline" into the position across the mitre."""
    typ = values.get("type", "")
    m = _kink_dims(typ, K.size_dims(typ, values.get("size", "")))
    if K.without(typ) or m is None:
        return []
    (xa, za), (xi, zi) = kink["outer"], kink["inner"]
    mx, mz = (xa + xi) / 2.0, (za + zi) / 2.0
    # across the mitre line (outer -> inner) in the plane across the kink
    theta = math.atan2(-(xi - xa), (zi - za))
    across, thick, long, form = m["across"], m["thick"], m["long"], m["shape"]
    locations, _ = positions(values, {"joint_gap": tuple(kink["joint_gap"])}, depth)
    out = []
    if kink.get("axis") == 1:
        # Kink in the width (R6): "a" is y, the joint runs in x; tilt about x
        for x in locations:
            box = (x - long / 2.0, mx - across / 2.0, mz - thick / 2.0,
                   x + long / 2.0, mx + across / 2.0, mz + thick / 2.0)
            out.append({"role": "connectors", "shape": form, "axis": "y" if form == "cylinder" else "x",
                        "round": "y" if form == "stadium" else None, "box": box,
                        "incline": ("x", math.degrees(theta))})
        return out
    for y in locations:
        box = (mx - across / 2.0, y - long / 2.0, mz - thick / 2.0,
               mx + across / 2.0, y + long / 2.0, mz + thick / 2.0)
        out.append({"role": "connectors", "shape": form, "axis": "x" if form == "cylinder" else "y",
                    "round": "x" if form == "stadium" else None, "box": box,
                    "incline": ("y", -math.degrees(theta))})
    return out


def sides_names(joint, lg):
    """Names of the two faces of the butting board (inner, outer):
    corner "Innenseite"/"outer side"; in the middle there is no inner/outer
    (user 2026-11-10, D70): standing board "rechts"/"links", lying
    "unten"/"oben". Canonical y = 0 ("inner") lies on the right for a
    standing board, at the bottom for a lying one (see alignment/origin)."""
    if joint.get("joint_id", "").startswith("corner_") or lg is None:
        return _tr("Inner face"), _tr("Outer face")
    x0, z0, x1, z1 = lg["butt_joint_rect"]
    if (x1 - x0) >= (z1 - z0):
        return _tr("bottom"), _tr("top")
    return _tr("right"), _tr("left")


def _length_along_seam(op, values):
    """Extent of a machining along the joint (cabinet depth)."""
    if op.get("length_seam"):
        return op["length_seam"]
    g = K.size_dims(values.get("type", ""), values.get("size", ""))
    if op["kind"] == "groove":
        return g.get("groove_l") or g.get("w") or g.get("l3d") or op["width"]
    return op["width"]


def faces_holes(values, lg, depth):
    """Machinings in the face of the through board in cabinet coordinates:
    list {"rect" (front view), "locations" (y per position), "along",
    "depth"}, for the check whether connectors from both sides meet."""
    b = machinings(values, lg["d_through"], lg["d_butt_joint"])
    f = _cut_mapping(lg)[0]
    locations, next_to = positions(values, lg, depth)
    out = []
    for op in b["ops"]:
        if op["board"] != "through" or op["side"] != "face":
            continue
        out.append({"rect": _rect_map(f, _op_rect(op, lg["d_through"], lg["d_butt_joint"])),
                    "locations": next_to if op["beside"] else locations,
                    "along": _length_along_seam(op, values), "depth": op["depth"]})
    return out


def collisions(entries, depth):
    """Connectors whose holes meet in the same through board
    (e.g. Minifix from both sides of a divider side, 11 + 11 > 19).
    entries = [(joint_id, label, values, lg)]. Returns {joint_id: text}."""
    def overlaps(a, b):
        return a[0] < b[2] - 0.01 and b[0] < a[2] - 0.01 and a[1] < b[3] - 0.01 and b[1] < a[3] - 0.01

    # standing rails compute in a different view (see _across): only
    # compare joints of the same view
    data = [(jid, label, (lg["through"], bool(lg.get("across"))),
              faces_holes(values, lg, depth))
             for jid, label, values, lg in entries if lg is not None]
    out = {}
    for i, (jid_a, label_a, board_a, ops_a) in enumerate(data):
        for jid_b, label_b, board_b, ops_b in data[i + 1:]:
            if board_a != board_b:
                continue
            for oa in ops_a:
                for ob in ops_b:
                    if not overlaps(oa["rect"], ob["rect"]):
                        continue
                    distance = (oa["along"] + ob["along"]) / 2.0
                    if any(abs(ya - yb) < distance for ya in oa["locations"] for yb in ob["locations"]):
                        text = _tr("Hits {0} in the board: {1:g} + {2:g} mm.").format
                        out.setdefault(jid_a, text(label_b, oa["depth"], ob["depth"]))
                        out.setdefault(jid_b, text(label_a, ob["depth"], oa["depth"]))
    return out


# ── Machinings per part (part drawing, later CAM; round N4a) ──────────────

def _inner_direction(name, rect):
    """Direction of the reference face (inner face) of a board in the front
    view: ("x"|"z", +1|-1). Sides point to the middle, top downwards,
    bottom upwards; boards in the middle: standing right, lying down
    (like the face names)."""
    x0, z0, x1, z1 = rect
    on_edge = (z1 - z0) > (x1 - x0)
    if name == "side_left":
        return "x", 1
    if name == "side_right":
        return "x", -1
    if rails.is_bottom(name):
        return "z", 1
    if rails.is_top(name) or not on_edge:
        return "z", -1
    return "x", 1


def _part_glue(board, role_board, b, lg, text, depth, limits, long, thick, middle_long,
               inner_face, sign):
    """Glue joint (D435) on a board: butting board at its end grain
    ({"kind": "glue", "side": "edge", end, v, length_v}), through board
    as a strip on the face where the other board rests ({"kind":
    "glue", "side": "face", u, v, width_u, length_v, from}). The
    part drawing puts the glue mark there (three strokes across the joint)."""
    a, e_ = lg.get("joint_gap") or (0.0, float(depth))
    yb = lg.get("y_boards", {}).get(board)
    y0_board = (yb[2] if len(yb) > 2 else yb[0]) if yb else 0.0
    v = round(((a + e_) / 2.0 - y0_board) - b / 2.0, 1)
    common = {"kind": "glue", "role": "glue", "type": K.GLUE, "text": text,
                 "joint_id": lg.get("joint_id"), "v": v, "length_v": round(e_ - a, 1)}
    sr, dr = lg["butt_joint_rect"], lg["through_rect"]
    axes = {"x": (0, 2), "z": (1, 3)}
    if role_board == "butt_joint":
        i0, i1 = axes[long]
        other = ((dr[i0] + dr[i1]) / 2.0) if dr else middle_long + 1.0
        return dict(common, side="edge", end=1 if other > middle_long else -1)
    i0, i1 = axes[long]
    j0, j1 = axes[thick]
    u = round((sr[i0] + sr[i1]) / 2.0 - middle_long, 2)
    at_max = abs((sr[j0] + sr[j1]) / 2.0 - limits[thick][1]) < abs((sr[j0] + sr[j1]) / 2.0 - limits[thick][0])
    frm = "inner" if (at_max == (sign > 0)) else "outer"
    return dict(common, side="face", u=u, width_u=round(abs(sr[i1] - sr[i0]), 2), **{"from": frm})


def part_machinings(board, board_rect, b, entries, depth):
    """All connector machinings of ONE board in part coordinates
    (like part_features: u along the long side, standing + = top, lying
    + = right; v from the middle, -b/2 = front edge). entries = [(values, lg,
    text)], joints the board takes part in.
    Returns per hole/groove/pocket and position:
      face:  {"kind": "hole", u, v, d, depth, from} or
             {"kind": "slot", u, v, length_u, length_v, depth, from}
      edge:  {"kind": "edge", end (+1/-1), w (from the inner face), v,
              width_w, length_v, round, depth}
    plus "type", "size", "text", "role", "t_location" (position of the
    connector in the butting board from the inner face, the same on both
    boards; with type/size the variant for the letter); from =
    "inner"/"outer"/"through"."""
    bx0, bz0, bx1, bz1 = board_rect
    on_edge = (bz1 - bz0) > (bx1 - bx0)
    long, thick = ("z", "x") if on_edge else ("x", "z")
    axis, sign = _inner_direction(board, board_rect)
    limits = {"x": (bx0, bx1), "z": (bz0, bz1)}
    middle_long = sum(limits[long]) / 2.0
    inner_face = limits[thick][1] if sign > 0 else limits[thick][0]
    out = []
    for values, lg, text in entries:
        role_board = "through" if lg["through"] == board else ("butt_joint" if lg["butt_joint"] == board else None)
        if role_board is None:
            continue
        if lg.get("across"):
            out += _part_across(board, role_board, board_rect, b, values, lg, text, depth)
            continue
        if K.glue(values.get("type")):
            out.append(_part_glue(board, role_board, b, lg, text, depth, limits, long, thick,
                                  middle_long, inner_face, sign))
            continue
        bb = machinings(values, lg["d_through"], lg["d_butt_joint"])
        f = _cut_mapping(lg)[0]
        locations, next_to = positions(values, lg, depth)
        # v from the middle of the board: the board can be shorter at the front/back
        yb = lg.get("y_boards", {}).get(board)
        y0_board = (yb[2] if len(yb) > 2 else yb[0]) if yb else 0.0
        # sloped top (D425): the top itself is drawn along the slope
        # (longer), the side carries the connectors at the real height
        e = lg.get("plane")
        sloped_v = 1.0 / math.sqrt(1.0 + e[2] ** 2) if (e and board in ("top", LID_SLOPED)) else 1.0
        sloped_u = 1.0 / math.sqrt(1.0 + e[1] ** 2) if (e and board in ("top", LID_SLOPED)) else 1.0
        for op in bb["ops"]:
            if op["board"] != role_board:
                continue
            x0, z0, x1, z1 = _rect_map(f, _op_rect(op, lg["d_through"], lg["d_butt_joint"]))
            r = {"x": (x0, x1), "z": (z0, z1)}
            along = _length_along_seam(op, values)
            common = {"type": values.get("type"), "size": values.get("size", ""),
                         "text": text, "role": op["role"], "depth": op["depth"],
                         "style": op["kind"], "t_location": round(bb["t"], 1),
                         "joint_id": lg.get("joint_id"),
                         "dowel": values.get("dowel_size", "") if K.with_dowel(values) else ""}
            for y in (next_to if op["beside"] else locations):
                v = round((y - y0_board) / sloped_v - b / 2.0, 1)
                dz = height_offset(lg, y) if long == "z" else 0.0
                # Kit: a dowel and its screw beside it are ONE connector
                # (user 2026-11-11: "its a set", one letter)
                k_kit = min(range(len(locations)), key=lambda i: abs(locations[i] - y)) if locations else 0
                common["kit"] = f"{lg.get('joint_id')}#{k_kit}"
                if op["side"] == "edge":
                    top = abs(r[long][1] - limits[long][1]) < abs(r[long][0] - limits[long][0])
                    w = abs((r[thick][0] + r[thick][1]) / 2.0 - inner_face)
                    out.append(dict(common, kind="edge", end=1 if top else -1,
                                    w=round(w, 2), v=v,
                                    width_w=round(r[thick][1] - r[thick][0], 2),
                                    length_v=round(along, 2), round=op["kind"] == "hole"))
                    continue
                # Face: drilled from which side (the side the machining lies against)
                at_max = abs(r[thick][1] - limits[thick][1]) < abs(r[thick][0] - limits[thick][0])
                frm = "inner" if (at_max == (sign > 0)) else "outer"
                thickness_board = limits[thick][1] - limits[thick][0]
                if op["depth"] >= thickness_board - 0.01:
                    frm = "through"
                u = round(((r[long][0] + r[long][1]) / 2.0 + dz - middle_long) / sloped_u, 2)
                length_u = round(r[long][1] - r[long][0], 2)
                if op["kind"] in ("hole", "housing"):
                    out.append(dict(common, kind="hole", u=u, v=v,
                                    d=round(length_u if op["kind"] == "hole" else op["width"], 2),
                                    **{"from": frm}))
                else:
                    out.append(dict(common, kind="slot", u=u, v=v,
                                    length_u=length_u, length_v=round(along, 2), **{"from": frm}))
    return out


def _part_across(board, role_board, board_rect, b, values, lg, text, depth):
    """part_machinings of a standing rail at the side (round X):
    the positions run in z. Side: u = height (z) as usual, v from the
    depth of the imagined view (see _across). Rail: b is its height,
    v from its middle (-b/2 = bottom edge), u along its length (x);
    edge: w across the thickness (y) from its inner face."""
    q = lg["across"]
    bb = machinings(values, lg["d_through"], lg["d_butt_joint"])
    f = _cut_mapping(lg)[0]
    locations, next_to = positions(values, lg, depth)
    if role_board == "butt_joint":
        # imagined view: x length, z' thickness
        bx0, bz0, bx1, bz1 = q["butt_joint_rect"]
        _, sign_inner = _inner_direction(board, q["butt_joint_rect"])
        inner = bz1 if sign_inner > 0 else bz0
        middle_u, middle_v = (bx0 + bx1) / 2.0, (q["z"][0] + q["z"][1]) / 2.0
    else:
        bx0, bz0, bx1, bz1 = board_rect
        _, sign_inner = _inner_direction(board, board_rect)
        middle_u = (bz0 + bz1) / 2.0
        yb = lg.get("y_boards", {}).get(board)
        y0_board = (yb[2] if len(yb) > 2 else yb[0]) if yb else 0.0
    out = []
    for op in bb["ops"]:
        if op["board"] != role_board:
            continue
        x0, z0, x1, z1 = _rect_map(f, _op_rect(op, lg["d_through"], lg["d_butt_joint"]))
        along = _length_along_seam(op, values)
        common = {"type": values.get("type"), "size": values.get("size", ""),
                     "text": text, "role": op["role"], "depth": op["depth"],
                     "style": op["kind"], "t_location": round(bb["t"], 1),
                     "joint_id": lg.get("joint_id"),
                     "dowel": values.get("dowel_size", "") if K.with_dowel(values) else ""}
        for z in (next_to if op["beside"] else locations):
            k_kit = min(range(len(locations)), key=lambda i: abs(locations[i] - z)) if locations else 0
            g = dict(common, kit=f"{lg.get('joint_id')}#{k_kit}")
            if role_board == "butt_joint":
                v = round(z - middle_v, 1)
                if op["side"] == "edge":
                    top = abs(x1 - bx1) < abs(x0 - bx0)
                    out.append(dict(g, kind="edge", end=1 if top else -1,
                                    w=round(abs((z0 + z1) / 2.0 - inner), 2), v=v,
                                    width_w=round(z1 - z0, 2), length_v=round(along, 2),
                                    round=op["kind"] == "hole"))
                    continue
                at_max = abs(z1 - bz1) < abs(z0 - bz0)
                frm = "inner" if (at_max == (sign_inner > 0)) else "outer"
                if op["depth"] >= (bz1 - bz0) - 0.01:
                    frm = "through"
                u = round((x0 + x1) / 2.0 - middle_u, 2)
                length_u = round(x1 - x0, 2)
            else:
                # Side: face in x, position in z, depth from z'
                y_middle = ((z0 + z1) / 2.0) / q["sign"]
                v = round(y_middle - y0_board - b / 2.0, 1)
                at_max = abs(x1 - bx1) < abs(x0 - bx0)
                frm = "inner" if (at_max == (sign_inner > 0)) else "outer"
                if op["depth"] >= (bx1 - bx0) - 0.01:
                    frm = "through"
                u = round(z - middle_u, 2)
                length_u = round(along, 2)
            if op["kind"] in ("hole", "housing"):
                out.append(dict(g, kind="hole", u=u, v=v,
                                d=round(z1 - z0 if role_board == "through" and op["kind"] == "hole"
                                        else (length_u if op["kind"] == "hole" else op["width"]), 2),
                                **{"from": frm}))
            elif role_board == "butt_joint":
                out.append(dict(g, kind="slot", u=u, v=v, length_u=length_u,
                                length_v=round(along, 2), **{"from": frm}))
            else:
                out.append(dict(g, kind="slot", u=u, v=v, length_u=length_u,
                                length_v=round(z1 - z0, 2), **{"from": frm}))
    return out
