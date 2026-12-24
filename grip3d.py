"""
grip3d.py - bodies of a grip (grips.py) for FreeCAD: the bit, the cut it
makes along its path (plan rahmentuer-griffe.md, G9:
3D shows the finished grip, the workshop steps are notes).

Front frame like grips.py: x along the width from the left edge, z along
the height from the bottom edge, y through the thickness from the face
(y = 0) to the back (y = t). The bit axis runs along y, tip towards the
back. interior_builder moves the results to the front's place.

The cut along a path is built piece by piece (exact for a body of
revolution moving at right angles to its axis):
  line  the bit's axial section at right angles to the line, extruded
  arc   that section revolved about the arc's centre (trimmed at the
        centre when the bit is wider than the arc radius)
  joint a whole bit at every joint and end
Results are kept by grips.key, so the editor's rebuilds stay fast.
"""
import math

import FreeCAD as App
import Part

import grips

IN_3D_PATH = "display.grip_inserts_3d"
INSERT_COLOR = (0.80, 0.62, 0.40)       # solid wood, stands out from the front

V = App.Vector
_KEPT = {}
_KEEP_MAX = 64


def in_3d(doc):
    """Show the solid inserts? File setting, switch "Show grip inserts"."""
    import project
    return bool(project.get(doc, IN_3D_PATH, False))


def bit_solid(bv):
    """The bit (without shank) as a body of revolution, tip at the origin,
    axis +z (grips.profile)."""
    edges = []
    for s in grips.profile(bv):
        if s["kind"] == "line":
            if math.hypot(s["p1"][0] - s["p0"][0], s["p1"][1] - s["p0"][1]) < 1e-9:
                continue
            edges.append(Part.LineSegment(V(s["p0"][0], 0, s["p0"][1]), V(s["p1"][0], 0, s["p1"][1])).toShape())
        else:
            edges.append(Part.Arc(V(s["p0"][0], 0, s["p0"][1]), V(s["pm"][0], 0, s["pm"][1]),
                                  V(s["p1"][0], 0, s["p1"][1])).toShape())
    face = Part.Face(Part.Wire(edges))
    body = face.revolve(V(0, 0, 0), V(0, 0, 1), 360)
    if body.ShapeType != "Solid" and body.Shells:
        body = Part.Solid(body.Shells[0])
    return body


def _bit_in_front(bv, t, tip):
    """Bit standing at the origin of the front frame: axis along y, tip
    `tip` above the back (y = t - tip), shank out of the face."""
    b = bit_solid(bv)
    b.rotate(V(0, 0, 0), V(1, 0, 0), 90)       # +z -> -y
    b.translate(V(0, t - tip, 0))
    return b


_SECTIONS = {}


def _section(bit, at, normal):
    """Axial section of the bit standing at `at` (x, z), in the plane through
    its axis with the given normal (x, z). The bit is round, so the section
    is sliced once (normal +x) and turned about the axis (y)."""
    base = _SECTIONS.get(id(bit))
    if base is None or base[0] is not bit:
        wires = bit.slice(V(1, 0, 0), 0.0)
        face = Part.Face(wires[0]) if len(wires) == 1 else Part.makeFace(wires, "Part::FaceMakerBullseye")
        _SECTIONS.clear()
        _SECTIONS[id(bit)] = base = (bit, face)
    f = base[1].copy()
    # about +y by -phi turns +x into the normal (cos phi, 0, sin phi)
    f.rotate(V(0, 0, 0), V(0, 1, 0), -math.degrees(math.atan2(normal[1], normal[0])))
    f.translate(V(at[0], 0, at[1]))
    return f


def _line_piece(bit, s):
    """Section extruded along the line."""
    d = (s["p1"][0] - s["p0"][0], s["p1"][1] - s["p0"][1])
    if math.hypot(*d) < 1e-6:
        return None
    face = _section(bit, s["p0"], d)
    return face.extrude(V(d[0], 0, d[1]))


def _joint_bit(bit, at):
    b = bit.copy()
    b.translate(V(at[0], 0, at[1]))
    return b


def _arc_piece(bit, s, reach):
    c, p0, sweep = s["c"], s["p0"], s["sweep"]
    rv = (p0[0] - c[0], p0[1] - c[1])
    rad = math.hypot(*rv)
    if rad < 1e-6 or abs(sweep) < 1e-9:
        return None
    tangent = (-rv[1], rv[0]) if sweep > 0 else (rv[1], -rv[0])
    face = _section(bit, p0, tangent)
    if rad < reach:
        # the bit is wider than the arc radius: keep the half on p0's side of
        # the centre, the rest is covered by the bits at the ends
        big = 4 * (reach + rad) + 1000
        box = Part.makeBox(big, big, big, V(0, -big / 2, -big / 2))
        box.rotate(V(0, 0, 0), V(0, 1, 0), -math.degrees(math.atan2(rv[1], rv[0])))
        box.translate(V(c[0], 0, c[1]))
        face = face.common(box)
        if not face.Faces:
            return None
        face = face.Faces[0]
    # counter-clockwise in (x, z) = about -y (right-hand rule)
    axis = V(0, -1, 0) if sweep > 0 else V(0, 1, 0)
    return face.revolve(V(c[0], 0, c[1]), axis, math.degrees(abs(sweep)))


def _clear_edge(pth, t, tip):
    """What lies between the path and the edge, tip to face (several passes)."""
    edges = []
    for s in pth["segments"]:
        p0, p1 = V(s["p0"][0], 0, s["p0"][1]), V(s["p1"][0], 0, s["p1"][1])
        if s["kind"] == "line":
            edges.append(Part.LineSegment(p0, p1).toShape())
        else:
            c, a = s["c"], s["sweep"] / 2
            dx, dz = s["p0"][0] - c[0], s["p0"][1] - c[1]
            pm = V(c[0] + dx * math.cos(a) - dz * math.sin(a), 0, c[1] + dx * math.sin(a) + dz * math.cos(a))
            edges.append(Part.Arc(p0, pm, p1).toShape())
    first, last = pth["segments"][0]["p0"], pth["segments"][-1]["p1"]
    pts = [last] + pth["clear"]["close"] + [first]
    for p, q in zip(pts, pts[1:]):
        if math.hypot(q[0] - p[0], q[1] - p[1]) > 1e-6:
            edges.append(Part.LineSegment(V(p[0], 0, p[1]), V(q[0], 0, q[1])).toShape())
    face = Part.Face(Part.Wire(edges))
    face.translate(V(0, -1, 0))
    return face.extrude(V(0, t - tip + 1, 0))


def _tangent(s, end):
    """Unit direction of a segment at its start (end=False) or its end."""
    if s["kind"] == "line":
        d = (s["p1"][0] - s["p0"][0], s["p1"][1] - s["p0"][1])
    else:
        p = s["p1"] if end else s["p0"]
        rv = (p[0] - s["c"][0], p[1] - s["c"][1])
        d = (-rv[1], rv[0]) if s["sweep"] > 0 else (rv[1], -rv[0])
    n = math.hypot(*d) or 1.0
    return d[0] / n, d[1] / n


def tools(g, t):
    """The bodies the grip removes, in the front frame, as a list cut one
    after the other (apply). Fusing them first failed or hung where curved
    faces only touch (2026-12-20), so no bit goes where none is needed:
    the edge path starts and ends outside the front, smooth joints (S-curve)
    need none, only sharp corners (45/90 degrees) get one. S-curve arcs are
    the revolved section: short lines left fins standing (user 2026-12-21)."""
    bv = g["bit_values"]
    pth = g["path"]
    if pth.get("hole"):
        h = pth["hole"]
        return [Part.makeCylinder(h["rad"], t + 2, V(h["c"][0], -1, h["c"][1]), V(0, 1, 0))]
    if g["kind"] == "edge" and g["through"]:
        bit = Part.makeCylinder(bv["D"] / 2, t + 2, V(0, -1, 0), V(0, 1, 0))
    else:
        bit = _bit_in_front(bv, t, g["tip"])
    segs = pth["segments"]
    out = []
    if g["kind"] == "round":
        c = pth["clear"]
        if c["rad"] > 1e-6:
            # the loose middle inside the circle comes out (opening = Ø at the face)
            out.append(Part.makeCylinder(c["rad"], t - g["tip"] + 1, V(c["c"][0], -1, c["c"][1]), V(0, 1, 0)))
            out += [p for p in (_arc_piece(bit, s, bv["D"] / 2) for s in segs if s["kind"] == "arc") if p]
        if c["rad"] < bv["D"] / 2:
            out.append(_joint_bit(bit, c["c"]))      # the plunge in the middle
        return out
    for s in segs:
        p = _line_piece(bit, s) if s["kind"] == "line" else _arc_piece(bit, s, bv["D"] / 2)
        if p is not None:
            out.append(p)
    if pth.get("clear"):
        out.append(_clear_edge(pth, t, g["tip"]))
    for a, b in zip(segs, segs[1:]):
        ta, tb = _tangent(a, True), _tangent(b, False)
        if ta[0] * tb[0] + ta[1] * tb[1] < math.cos(math.radians(1)):
            out.append(_joint_bit(bit, a["p1"]))
    return out


def _cut(shape, tool):
    """shape - tool; must stay valid and may only lose material. A face of
    the bit can end exactly in a face of the front (coplanar): then retry
    with the tool moved 0.01 mm. None if that does not work either."""
    if not shape.BoundBox.intersect(tool.BoundBox):
        return shape
    for nudge in (0.0, 0.01, -0.01, 0.02):
        tl = tool
        if nudge:
            tl = tool.copy()
            tl.translate(V(0, nudge, 0))
        out = shape.cut(tl)
        # a tool that only touches leaves the volume (+ rounding, about 1 mm³)
        if out.isValid() and 1e-6 < out.Volume <= shape.Volume + 1.0:
            return out
    return None


def _cut_all(shape, tl):
    for tool in tl:
        shape = _cut(shape, tool)
        if shape is None:
            return None
    return shape


def _joined_faces(shape):
    """Without the lines between the pieces of the cut (flat ground).
    removeSplitter can damage the shape it is called on (2026-12-21: a
    piece came back in a corner grip): work on a copy, volume from before."""
    volume = shape.Volume
    try:
        out = shape.copy().removeSplitter()
    except Exception:
        return shape
    return out if out.isValid() and abs(out.Volume - volume) < 1.0 else shape


def _insert_region(ins, t):
    """Where the solid insert sits (full thickness)."""
    if "r" in ins:
        return Part.makeCylinder(ins["r"], t, V(ins["x"], 0, ins["z"]), V(0, 1, 0))
    return Part.makeBox(ins["x1"] - ins["x0"], t, ins["z1"] - ins["z0"], V(ins["x0"], 0, ins["z0"]))


def apply(g, t, core, strips, inserts=False):
    """Front with the grip, in the front frame.
    core: the front board (box, front frame); strips: [lipping boxes].
    The solid insert is no body of its own: the veneer covers it, 3D shows
    the finished front (user 2026-12-21). inserts=True (switch "Show grip
    inserts"): it is taken out of the board as its own body.
    Returns (core, strips, insert or None) or None if a body failed."""
    k = (grips.key(g, 0, 0, t), _box_key(core), tuple(_box_key(s) for s in strips), bool(inserts))
    if k in _KEPT:
        c, ss, ins = _KEPT[k]
        return c.copy(), [s.copy() for s in ss], (ins.copy() if ins else None)
    tl = tools(g, t)
    cut = [_cut_all(s, tl) for s in [core] + strips]
    if any(s is None for s in cut):
        return None
    new_core, *new_strips = [_joined_faces(s) for s in cut]
    ins = None
    if inserts and g.get("insert"):
        region = _insert_region(g["insert"], t)
        board = _cut(core, region)
        ins = _cut_all(core.common(region), tl)
        if board is None or ins is None or not ins.Solids:
            ins = None                  # display only: then the front as usual
        else:
            new_core, ins = board, _joined_faces(ins)
    if len(_KEPT) > _KEEP_MAX:
        _KEPT.clear()
    _KEPT[k] = (new_core, new_strips, ins)
    return new_core.copy(), [s.copy() for s in new_strips], (ins.copy() if ins else None)


def _box_key(s):
    b = s.BoundBox
    return tuple(round(v, 3) for v in (b.XMin, b.YMin, b.ZMin, b.XMax, b.YMax, b.ZMax))
