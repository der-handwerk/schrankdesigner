"""
drawer_builder.py - builds drawer shapes (built-in or inner drawer).

Coordinates (like the cabinet):
  X = width  (left -> right)
  Y = depth  (front -> back)
  Z = height (bottom -> top)

Differences by kind:
  built-in: bottom grooved ONLY into the 2 sides, front/back wall from Z1
  inner:    bottom grooved into the front piece + 2 sides, front piece full
            height, sides start 13 mm lower (y_side=13)
"""

import copy

import FreeCAD
import Part

import edge_band
import i18n

_tr = i18n.translator("drawer_builder")

EPS = 0.1

# setting "Zinken im 3D zeigen" (user 2026-11-08, D16): off = plain box of
# 5 boards without finger joints/groove. The sizes in the build list stay
# the same, only the 3D picture saves the boolean operations (~2 s per box).
FINGER_JOINTS_PATH = "display.drawer_finger_joints"


def finger_joints_show(doc):
    import project
    return bool(project.get(doc, FINGER_JOINTS_PATH, False))


def _cut(solid, cutters, simple):
    """solid minus all cutters - unchanged in simple mode."""
    if simple or not cutters:
        return solid
    return solid.cut(cutters)           # all at once: ~3x as fast as fused first


# Boxes with finger joints built last: {(kind, sizes): (shapes, parts)}. The
# editor rebuilds the cabinet on every change; a box is only built again when its
# own size changes (user 2026-12-16: 4 s per box, four times per change).
_KEPT = {}
_KEPT_MAX = 60


def build_kept(builder, *args, simple=False):
    """builder(*args, simple) -> (shapes, parts), from the kept boxes if there."""
    if simple:
        return builder(*args, simple=True)          # plain boxes cost nothing
    key = (builder.__name__,) + tuple(round(a, 4) if isinstance(a, float) else a for a in args)
    got = _KEPT.pop(key, None) or builder(*args, simple=False)
    _KEPT[key] = got                    # the one used last is at the end
    while len(_KEPT) > _KEPT_MAX:
        del _KEPT[next(iter(_KEPT))]
    # copies: the caller moves the shapes and changes the parts
    return [s.copy() for s in got[0]], copy.deepcopy(got[1])


def _box(w, d, h, x=0.0, y=0.0, z=0.0):
    """
    Box width=w × depth=d × height=h at position (x, y, z).
    Coordinates: X=width, Y=depth, Z=height.
    """
    shape = Part.makeBox(w, d, h)
    shape.Placement = FreeCAD.Placement(
        FreeCAD.Vector(x, y, z),
        FreeCAD.Rotation()
    )
    return shape


# drawer box part -> piece (part_groups.PIECES) and label
_PIECE = {"side": "drawer_side", "front_wall": "drawer_front_wall",
          "back_wall": "drawer_back_wall", "front_piece": "drawer_front_piece",
          "back_piece": "drawer_back_piece", "bottom": "drawer_bottom"}
_LABEL = {"side": _tr("Drawer side"), "front_wall": _tr("Drawer front wall"),
          "back_wall": _tr("Drawer back wall"), "front_piece": _tr("Drawer front piece"),
          "back_piece": _tr("Drawer back piece"), "bottom": _tr("Drawer bottom")}


def _part(piece, l, b, d, x, y, z, features=None):
    """Drawer part with the parts contract (frame/shape/edges). `edges` is always
    empty here - the current drawer is not banded; the contract slot keeps a
    future standard drawer with edge band open as a drop-in (D8b). `features`
    = finger joints + bottom groove for the single part sheet (see
    _finger_joint_feat), independent of "Zinken im 3D zeigen"."""
    return {"label": _LABEL[piece], "type": "drawer", "part_id": "drawer", "piece": _PIECE[piece],
            "l": round(l, 1), "b": round(b, 1), "d": round(d, 1),
            "bounds": edge_band.axis_parallel_frame(x, y, z),
            "shape": "board", "edges": edge_band.empty(),
            "features": features or []}


# features for the single part sheet (user 2026-11-10: drawer parts without
# finger joints and groove "does not make sence"). Part-local: v = height
# from the part bottom (0..b), end -1 = front or left (u = -l/2), +1 = back
# or right. The bottom groove runs along the part bottom, in the parts
# contract that is the edge "front" (v = -b/2, see part_features).
def _finger_joints_feat(end, T, ranges, z0=0.0):
    """Cut-outs (depth T, over the whole thickness) at one end of a part.
    ranges = [(z_start, height), ...] global, z0 = part bottom global."""
    return {"kind": "finger_joint", "end": end, "depth": round(T, 2),
            "ranges": [[round(a - z0, 2), round(a + h - z0, 2)] for a, h in ranges]}


def _groove_feat(ND, BT, distance, margin=0.0):
    return {"kind": "groove", "edge": "front", "depth": round(ND, 2),
            "width": round(BT, 2), "distance": round(distance, 2), "margin": round(margin, 2)}


def _finger_joints(H, ZT, Z1, exact=False):
    """
    Computes finger positions.
    Returns (finger_list, H_effective).
    finger_list: [(z_start, height), ...]

    exact=False (default): H is rounded down to whole fingers.
    exact=True:            H exact; the last finger is cut if no whole ZT fits
                           any more.
    """
    finger_joints = [(0, Z1)]
    y = Z1
    while y + ZT <= H:
        finger_joints.append((y, ZT))
        y += ZT
    if exact and y < H:
        finger_joints.append((y, H - y))   # cut last finger
        y = H
    return finger_joints, y


# ─────────────────────────────────────────────────────────────────────────────
#  BUILT-IN
# ─────────────────────────────────────────────────────────────────────────────

def build_drawer_built_in(W, H, D, T, BT, BH, ND, ZT, Z1, exact=False, simple=False):
    """
    Built-in drawer: bottom grooved into the sides only.
    Front/back wall starts at the groove top (BH + BT), so the geometry is
    right for every bottom thickness. Z1 is passed as the start value for
    _finger_joints (must be BH + BT - the builder enforces that).

    exact=True: height kept exactly, the last finger cut if needed.

    Returns (shapes, parts)
    """
    # first finger = groove top: enforced by the bottom geometry
    Z1_eff = BH + BT
    finger_joints, H = _finger_joints(H, ZT, Z1_eff, exact)

    W_z  = Z1_eff   # Z start of front/back wall
    W_h  = H - W_z  # height of front/back wall

    shapes = []
    parts  = []

    # ── Sides ─────────────────────────────────────────────────────────
    def make_side(x_pos):
        solid   = _box(T, D, H, x_pos, 0, 0)
        cutters = []
        for i, (y_s, y_h) in enumerate(finger_joints):
            if i % 2 == 1:
                cutters.append(_box(T + 2, T, y_h, x_pos - 1, 0,     y_s))
                cutters.append(_box(T + 2, T, y_h, x_pos - 1, D - T, y_s))
        if x_pos == 0:
            cutters.append(_box(ND, D, BT, T - ND, 0, BH))
        else:
            cutters.append(_box(ND, D, BT, x_pos,  0, BH))
        return _cut(solid, cutters, simple)

    shapes += [make_side(0), make_side(W - T)]
    side_from = [z for i, z in enumerate(finger_joints) if i % 2 == 1]
    side_f = [_finger_joints_feat(-1, T, side_from), _finger_joints_feat(1, T, side_from),
               _groove_feat(ND, BT, BH)]
    parts.append(_part("side", D, H, T, 0,     0, 0, side_f))
    parts.append(_part("side", D, H, T, W - T, 0, 0, side_f))
    wall_from = [z for i, z in enumerate(finger_joints) if i % 2 == 0 and z[0] >= W_z]
    wall_f = [_finger_joints_feat(-1, T, wall_from, W_z), _finger_joints_feat(1, T, wall_from, W_z)]

    # ── Vorderwand ────────────────────────────────────────────────────
    front     = _box(W, T, W_h, 0, 0, W_z)
    f_cutters = []
    for i, (y_s, y_h) in enumerate(finger_joints):
        if y_s < W_z:
            continue
        if i % 2 == 0:
            f_cutters.append(_box(T + EPS, T + EPS, y_h, -EPS,    -EPS, y_s))
            f_cutters.append(_box(T + EPS, T + EPS, y_h,  W - T, -EPS, y_s))
    front = _cut(front, f_cutters, simple)
    shapes.append(front)
    parts.append(_part("front_wall", W, W_h, T, 0, 0, W_z, wall_f))

    # ── Back wall ─────────────────────────────────────────────────────
    back      = _box(W, T, W_h, 0, D - T, W_z)
    b_cutters = []
    for i, (y_s, y_h) in enumerate(finger_joints):
        if y_s < W_z:
            continue
        if i % 2 == 0:
            b_cutters.append(_box(T + EPS, T + EPS, y_h, -EPS,    D - T - EPS, y_s))
            b_cutters.append(_box(T + EPS, T + EPS, y_h,  W - T, D - T - EPS, y_s))
    back = _cut(back, b_cutters, simple)
    shapes.append(back)
    parts.append(_part("back_wall", W, W_h, T, 0, D - T, W_z, wall_f))

    # ── Bottom ────────────────────────────────────────────────────────
    bx = T - ND + 0.5
    bw = W - 2*T + 2*ND - 1
    bd = D - 1
    bottom = _box(bw, bd, BT, bx, 0.5, BH)
    shapes.append(bottom)
    parts.append(_part("bottom", bw, bd, BT, bx, 0.5, BH))

    if simple:
        # plain without overlap: sides through, front/back wall and bottom between
        # them (otherwise FreeCAD draws the edges of one part on the face of the
        # other, user 2026-11-08)
        shapes = [_box(T, D, H, 0, 0, 0), _box(T, D, H, W - T, 0, 0),
                  _box(W - 2*T, T, W_h, T, 0, W_z),
                  _box(W - 2*T, T, W_h, T, D - T, W_z),
                  _box(W - 2*T, bd, BT, T, 0.5, BH)]
    return shapes, parts


# ─────────────────────────────────────────────────────────────────────────────
#  INNER DRAWER
# ─────────────────────────────────────────────────────────────────────────────

def build_drawer_inner(W, H, D, T, BT, BH, ND, ZT, Z1, exact=False, simple=False):
    """
    Inner drawer: front piece full height, bottom in front piece + sides.
    Sides start 15 mm under the bottom underside (front piece overhang).

    exact=True: height kept exactly, the last finger cut if needed.

    Returns (shapes, parts)
    """
    finger_joints, H = _finger_joints(H, ZT, Z1, exact)

    bottom_z  = BH            # bottom underside (Z=height) - like built-in
    bottom_zt = bottom_z + BT  # bottom top

    side_z  = 15             # side starts 15 mm above the bottom of the front piece (fixed overhang)
    h_side  = H - side_z

    shapes = []
    parts  = []

    # ── Front piece (full height) ────────────────────────────────────
    front     = _box(W, T, H, 0, 0, 0)
    f_cutters = []
    for i, (y_s, y_h) in enumerate(finger_joints):
        if i % 2 == 1:
            f_cutters.append(_box(T + EPS, T + EPS, y_h, -EPS,    -EPS, y_s))
            f_cutters.append(_box(T + EPS, T + EPS, y_h,  W - T, -EPS, y_s))
    f_cutters.append(_box(W - 2*T, ND, BT, T, T - ND, bottom_z))
    front = _cut(front, f_cutters, simple)
    shapes.append(front)
    front_from = [z for i, z in enumerate(finger_joints) if i % 2 == 1]
    parts.append(_part("front_piece", W, H, T, 0, 0, 0,
                       [_finger_joints_feat(-1, T, front_from), _finger_joints_feat(1, T, front_from),
                        _groove_feat(ND, BT, bottom_z, margin=T)]))

    # back edge: fingers start at the groove top = BH + BT
    # (BH is global from Z=0, already contains the side_z share)
    z_back = BH + BT
    finger_joints_back = []
    z = z_back
    while z + ZT <= H:
        finger_joints_back.append((z, ZT))
        z += ZT

    # ── Sides ─────────────────────────────────────────────────────────
    def make_side(x_pos):
        solid   = _box(T, D, h_side, x_pos, 0, side_z)
        cutters = []
        for i, (y_s, y_h) in enumerate(finger_joints):
            if i % 2 == 0:
                cz0 = max(side_z, y_s)
                cz1 = min(H, y_s + y_h)
                if cz1 > cz0:
                    cutters.append(_box(T + 2, T, cz1 - cz0, x_pos - 1, 0, cz0))
        for i, (y_s, y_h) in enumerate(finger_joints_back):
            if i % 2 == 0:
                cutters.append(_box(T + 2, T, y_h, x_pos - 1, D - T, y_s))
        if x_pos == 0:
            cutters.append(_box(ND, D, BT, T - ND, 0, bottom_z))
        else:
            cutters.append(_box(ND, D, BT, x_pos,  0, bottom_z))
        return _cut(solid, cutters, simple)

    shapes += [make_side(0), make_side(W - T)]
    side_front = []
    for i, (y_s, y_h) in enumerate(finger_joints):
        cz0, cz1 = max(side_z, y_s), min(H, y_s + y_h)
        if i % 2 == 0 and cz1 > cz0:
            side_front.append((cz0, cz1 - cz0))
    side_back = [z for i, z in enumerate(finger_joints_back) if i % 2 == 0]
    side_f = [_finger_joints_feat(-1, T, side_front, side_z),
               _finger_joints_feat(1, T, side_back, side_z),
               _groove_feat(ND, BT, bottom_z - side_z)]
    parts.append(_part("side", D, h_side, T, 0,     0, side_z, side_f))
    parts.append(_part("side", D, h_side, T, W - T, 0, side_z, side_f))

    # ── Back piece (matches the sides' back fingers) ──────────────────
    # top = end of the last finger (independent of BT)
    if finger_joints_back:
        back_ok = finger_joints_back[-1][0] + finger_joints_back[-1][1]
    else:
        back_ok = H
    back_h = back_ok - z_back

    back       = _box(W, T, back_h, 0, D - T, z_back)
    bk_cutters = []
    for i, (y_s, y_h) in enumerate(finger_joints_back):
        if i % 2 == 1:
            bk_cutters.append(_box(T + EPS, T + EPS, y_h, -EPS,    D - T - EPS, y_s))
            bk_cutters.append(_box(T + EPS, T + EPS, y_h,  W - T, D - T - EPS, y_s))
    back = _cut(back, bk_cutters, simple)
    shapes.append(back)
    back_from = [z for i, z in enumerate(finger_joints_back) if i % 2 == 1]
    parts.append(_part("back_piece", W, back_h, T, 0, D - T, z_back,
                       [_finger_joints_feat(-1, T, back_from, z_back),
                        _finger_joints_feat(1, T, back_from, z_back)]))

    # ── Bottom ────────────────────────────────────────────────────────
    bx  = T - ND + 0.5
    bw  = W - 2*T + 2*ND - 1
    by  = T - ND             # in the groove of the front piece (depth position)
    bd  = D - T + ND - 0.5
    bottom = _box(bw, bd, BT, bx, by, bottom_z)
    shapes.append(bottom)
    parts.append(_part("bottom", bw, bd, BT, bx, by, bottom_z))

    if simple:
        # plain without overlap: front piece over the full width, sides behind it,
        # back piece and bottom between the sides
        shapes = [_box(W, T, H, 0, 0, 0),
                  _box(T, D - T, h_side, 0, T, side_z),
                  _box(T, D - T, h_side, W - T, T, side_z),
                  _box(W - 2*T, T, back_h, T, D - T, z_back),
                  _box(W - 2*T, D - T - 0.5, BT, T, T, bottom_z)]
    return shapes, parts


# ─────────────────────────────────────────────────────────────────────────────
#  DISPATCHER
# ─────────────────────────────────────────────────────────────────────────────

def build_drawer_shapes(obj, depth_override=None):
    """
    Dispatcher for DrawerFeature.execute() - reads properties from obj.
    depth_override: if set, obj.Depth is ignored (e.g. with the Actro maths)."""
    W     = float(obj.Width)
    H     = float(obj.Height)
    D     = depth_override if depth_override is not None else float(obj.Depth)
    T     = float(obj.SideThickness)
    BT    = float(obj.BottomThickness)
    BH    = float(obj.BottomHeight)
    ND    = float(obj.GrooveDepth)
    ZT    = float(obj.FingerPitch)
    Z1    = float(obj.FirstFinger)
    exact = bool(getattr(obj, "ExactHeight", False))

    if obj.DrawerKind == "drawer":
        return build_drawer_built_in(W, H, D, T, BT, BH, ND, ZT, Z1, exact)
    else:
        return build_drawer_inner(W, H, D, T, BT, BH, ND, ZT, Z1, exact)
