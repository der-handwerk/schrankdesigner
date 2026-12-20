"""
room3d.py - the room in 3D (room step 3, user 2026-11-16/17, D264, D266):
a transparent object "Raum" with the walls up to the ceiling and the
ceiling itself (flat ceiling + slopes, room.ceiling_faces). So you can see
where the cabinets stand under the ceiling.

Only there if there is a room (D266); Apply in the room window rebuilds
it, delete removes it. A simple Part::Feature without own maths: it
doesn't go into STEP, cut list or Furnier-Planer (they only take cabinet
parts) and isn't clickable, so clicks land on the cabinets.
"""

import room
import i18n

_tr = i18n.translator("room3d")

NAME = "SchrankDesigner_Room"

_COLOR = (0.82, 0.84, 0.88)
_LINE = (0.45, 0.47, 0.52)
_SEE_THROUGH = 82


def object_(doc):
    return doc.getObject(NAME) if doc is not None else None


def form(r):
    """Compound of wall and ceiling faces, None without a room."""
    import FreeCAD
    import Part
    import wall_items
    faces = []
    holes = wall_items.all_(r)
    for i, pts in enumerate(room.wall_faces(r)):
        if pts is None:              # open wall (D538): no face
            continue
        vs = [FreeCAD.Vector(*p) for p in pts]
        try:
            f = Part.Face(Part.makePolygon(vs + [vs[0]]))
        except Exception:
            continue
        # windows and doors: a hole in the wall (user 2026-11-28)
        for t in holes.get(i, []):
            if t.get("kind") not in wall_items.OPENINGS:
                continue
            try:
                e = [FreeCAD.Vector(*p) for p in wall_items.corners_world(r, i, t)]
                f = f.cut(Part.Face(Part.makePolygon(e + [e[0]])))
            except Exception:
                pass
        faces.append(f)
    # steps (user 2026-12-20): part of the floor, not a block: the floor of the
    # step at its height and its edges; where the ceiling follows, the
    # ceiling there too
    dh = float(r["ceiling_height"])
    follow = []
    for poly, h, up in steps_floor(r):
        def ring(z):
            return [FreeCAD.Vector(x, y, z) for x, y in poly]
        try:
            vs = ring(h)
            faces.append(Part.Face(Part.makePolygon(vs + [vs[0]])))
            lo, hi = ring(0.0), ring(h)
            for k in range(len(poly)):
                k2 = (k + 1) % len(poly)
                q = [lo[k], lo[k2], hi[k2], hi[k]]
                faces.append(Part.Face(Part.makePolygon(q + [q[0]])))
            if up:
                vs = ring(dh + h)
                faces.append(Part.Face(Part.makePolygon(vs + [vs[0]])))
                lo, hi = ring(dh), ring(dh + h)
                for k in range(len(poly)):
                    k2 = (k + 1) % len(poly)
                    q = [lo[k], lo[k2], hi[k2], hi[k]]
                    faces.append(Part.Face(Part.makePolygon(q + [q[0]])))
                vs = ring(dh)
                follow.append(Part.Face(Part.makePolygon(vs + [vs[0]])))
        except Exception:
            continue
    for pts in room.ceilings_faces(r):
        vs = [FreeCAD.Vector(*p) for p in pts]
        try:
            f = Part.Face(Part.makePolygon(vs + [vs[0]]))
            # the flat ceiling: open where a step takes it along
            if follow and all(abs(p[2] - dh) < 0.5 for p in pts):
                for c in follow:
                    f = f.cut(c)
            faces.append(f)
        except Exception:
            # a degenerate piece (too narrow) doesn't make the room fail
            continue
    return Part.makeCompound(faces) if faces else None


def steps_floor(r):
    """[(floor plan, height, ceiling follows)] of the steps (world xy)."""
    import wall_items
    out = []
    for i, parts in wall_items.all_(r).items():
        if i >= room.count(r):
            continue
        for t in parts:
            if t.get("kind") != "step":
                continue
            h = float(t.get("height") or 0.0)
            if abs(h) < 1.0:
                continue
            for poly in wall_items.floor_plan(r, i, t):
                out.append((poly, h, t.get("ceiling", "stays") == "follows"))
    return out


PARTS_NAME = "SchrankDesigner_WallItems"
# colours per kind (glass light blue, door wood brown, sockets white, water blue/red)
_COLORS = {"window": (0.62, 0.80, 0.95), "window_sill": (0.85, 0.85, 0.82), "reveal": (0.82, 0.84, 0.88), "box": (0.75, 0.75, 0.72), "radiator": (0.95, 0.95, 0.95),
           "exhaust": (0.55, 0.55, 0.55), "skirting": (0.62, 0.45, 0.28), "pipe_horizontal": (0.75, 0.6, 0.35),
           "drain": (0.4, 0.4, 0.4), "pipe_vertical": (0.7, 0.7, 0.7), "pillar": (0.8, 0.78, 0.74),
           "beam_down": (0.8, 0.78, 0.74), "step": (0.72, 0.65, 0.55), "door": (0.62, 0.45, 0.28),
           "socket": (0.97, 0.97, 0.97), "switch": (0.97, 0.97, 0.97),
           "supply": (0.25, 0.45, 0.85), "outflow": (0.45, 0.45, 0.45)}


def parts_shapes(r):
    """[(shape, colour)] of the windows, doors, sockets and connections."""
    import FreeCAD
    import Part
    import wall_items
    V = FreeCAD.Vector
    out = []
    for i, parts in wall_items.all_(r).items():
        if i >= room.count(r):
            continue
        a, u, n = room.wall_normal(r, i)
        grad = wall_items.angle_the_wall(r, i)

        def box(s0, length, z0, height, d0, depth):
            """Cuboid along the wall: s0..s0+length, d0..d0+depth into the room."""
            k = Part.makeBox(length, depth, height)
            # local x along the wall, y out of the room (-normal), z up: the normal
            # points right, (u, n, z) would be left-handed and the rotation would flip
            # y (user 2026-11-28: window sill outside)
            k.Placement = FreeCAD.Placement(V(*wall_items.world(r, i, s0, z0, d0 + depth)),
                                            FreeCAD.Rotation(V(u[0], u[1], 0), V(-n[0], -n[1], 0), V(0, 0, 1), "ZXY"))
            return k
        for t in parts:
            s0, s1, z0, z1 = wall_items.range_(t, r)
            kind = t.get("kind")
            start = len(out)
            if kind == "step":
                continue              # part of the room's floor (form)
            try:
                if kind == "window":
                    lai = max(0.0, float(t.get("reveal", 0) or 0))
                    # glass in the niche, outside in the reveal
                    out.append((box(s0, s1 - s0, z0, z1 - z0, -lai - 10.0, 10.0), _COLORS["window"]))
                    fb = float(t.get("window_sill", 0) or 0)
                    if fb > 0 or lai > 0:
                        out.append((box(s0, s1 - s0, z0 - 20.0, 20.0, -lai, lai + fb), _COLORS["window_sill"]))
                    if lai > 0:
                        # reveal: sides and lintel of the niche (the wall is only a face,
                        # otherwise you would see into the void)
                        for k_ in (box(s0 - 1.0, 1.0, z0, z1 - z0, -lai, lai),
                                   box(s1, 1.0, z0, z1 - z0, -lai, lai),
                                   box(s0, s1 - s0, z1, 1.0, -lai, lai)):
                            out.append((k_, _COLORS["reveal"]))
                elif kind == "door":
                    out.append((box(s0, s1 - s0, z0, z1 - z0, -40.0, 40.0), _COLORS["door"]))
                    # swing on the floor (user 2026-12-20): hinge side seen from
                    # inside (s0 = left), inwards into the room, outwards behind
                    import math
                    w_ = s1 - s0
                    left = t.get("hinge_side", "left") == "left"
                    piv = s0 if left else s1
                    sgn = 1.0 if left else -1.0
                    dd = 1.0 if t.get("opens") != "out" else -1.0
                    ps = [V(*wall_items.world(r, i, piv + sgn * w_ * math.cos(math.radians(g)), 1.0,
                                              dd * (w_ * math.sin(math.radians(g)) + (0.0 if dd > 0 else 40.0))))
                          for g in range(0, 91, 6)]
                    hinge = V(*wall_items.world(r, i, piv, 1.0, 0.0 if dd > 0 else -40.0))
                    out.append((Part.makePolygon(ps + [hinge]), _COLORS["door"]))
                elif kind in ("socket", "switch"):
                    out.append((box(s0, s1 - s0, z0, z1 - z0, 0.0, wall_items.SOCKET_DEPTH), _COLORS[kind]))
                elif kind == "water":
                    m = V(*wall_items.world(r, i, (s0 + s1) / 2.0, (z0 + z1) / 2.0, 0.0))
                    c = Part.makeCylinder(15.0, 60.0, m, V(n[0], n[1], 0))
                    out.append((c, _COLORS["outflow" if t.get("water") == "outflow" else "supply"]))
                else:
                    # D488: box, radiator, skirting, pillar, beam as cuboids; exhaust, pipes,
                    # drain as cylinders
                    s0, s1, z0, z1 = wall_items.range_(t, r)
                    d0, d1 = wall_items.depth(t)
                    color = _COLORS.get(kind, (0.6, 0.6, 0.6))
                    sm, zm = (s0 + s1) / 2.0, (z0 + z1) / 2.0
                    if kind == "exhaust":
                        m = V(*wall_items.world(r, i, sm, zm, 0.0))
                        out.append((Part.makeCylinder((s1 - s0) / 2.0, 20.0, m, V(n[0], n[1], 0)), color))
                    elif kind == "pipe_horizontal":
                        m = V(*wall_items.world(r, i, s0, zm, (d0 + d1) / 2.0))
                        out.append((Part.makeCylinder((z1 - z0) / 2.0, s1 - s0, m, V(u[0], u[1], 0)), color))
                    elif kind in ("pipe_vertical", "drain"):
                        m = V(*wall_items.world(r, i, sm, z0, (d0 + d1) / 2.0))
                        out.append((Part.makeCylinder((s1 - s0) / 2.0, z1 - z0, m, V(0, 0, 1)), color))
                    elif kind == "beam_down" and room.has_slope(r):
                        # under a slope (user 2026-11-29): at the flat ceiling, the slope cuts it
                        # off; or it follows it ("top": "slope"): body up to the ceiling minus the
                        # same h lower
                        import roof_slope
                        h_ = float(t.get("height") or 0.0)
                        to, _zo = wall_items.beam_z(r, i, t)
                        dh = float(r["ceiling_height"])
                        follows = wall_items.follows_slope(t)
                        for poly in wall_items.floor_plan(r, i, t):
                            z_a = (to - 10.0) if follows else (dh - h_)
                            pts = [V(x, y, z_a) for x, y in poly]
                            f_ = Part.Face(Part.makePolygon(pts + [pts[0]]))
                            full = f_.extrude(V(0, 0, dh - z_a))
                            for k_, sw in room.slopes(r):
                                h0, kx, ky = room.plane_world(r, k_, sw)
                                full = roof_slope._half_space_away(full, (0.0, 0.0, h0), (-kx, -ky, 1.0))
                            if follows:
                                deeper = full.copy()
                                deeper.translate(V(0, 0, -h_))
                                full = full.cut(deeper)
                            if wall_items.only_slope(t):
                                # only under the slope (user 2026-11-29): per slope the beam between it and
                                # h lower, up the slope to the flat ceiling; under the other slopes
                                pts0 = [V(x, y, 0.0) for x, y in poly]
                                column = Part.Face(Part.makePolygon(pts0 + [pts0[0]])).extrude(V(0, 0, dh))
                                all_s = [room.plane_world(r, k_, sw) for k_, sw in room.slopes(r)]
                                pieces_ = []
                                for h0, kx, ky in all_s:
                                    stk = column.copy()
                                    for h1, kx1, ky1 in all_s:
                                        stk = roof_slope._half_space_away(stk, (0.0, 0.0, h1), (-kx1, -ky1, 1.0))
                                    stk = roof_slope._half_space_away(stk, (0.0, 0.0, h0 - h_), (kx, ky, -1.0))
                                    if stk.Volume > 1.0:
                                        pieces_.append(stk)
                                if not pieces_:
                                    continue
                                full = pieces_[0]
                                for stk in pieces_[1:]:
                                    full = full.fuse(stk)
                                full = full.removeSplitter()
                            if full.Volume > 1.0:
                                out.append((full, color))
                    elif abs(wall_items.offset(t)) > 0.1 and z1 - z0 > 0.1:
                        # skewed beam (D496): the floor plan extruded up
                        for poly in wall_items.floor_plan(r, i, t):
                            pts = [V(x, y, z0) for x, y in poly]
                            f_ = Part.Face(Part.makePolygon(pts + [pts[0]]))
                            out.append((f_.extrude(V(0, 0, z1 - z0)), color))
                    elif d1 - d0 > 0.1:
                        # skirting: broken at the doors
                        for a_, b_ in wall_items.pieces(r, i, t):
                            if z1 - z0 > 0.1 and b_ - a_ > 0.1:
                                out.append((box(a_, b_ - a_, z0, z1 - z0, d0, d1 - d0), color))
                if kind in ("pillar", "pipe_vertical") and room.has_slope(r):
                    # a slope cuts what goes up to the ceiling (user 2026-12-20)
                    import roof_slope
                    for k_o in range(start, len(out)):
                        sh, c_ = out[k_o]
                        for k_, sw in room.slopes(r):
                            h0, kx, ky = room.plane_world(r, k_, sw)
                            sh = roof_slope._half_space_away(sh, (0.0, 0.0, h0), (-kx, -ky, 1.0))
                        out[k_o] = (sh, c_)
            except Exception:
                del out[start:]
                continue
    return out


def parts_update(doc, r):
    """Object with windows, doors, sockets: build, rebuild or remove."""
    obj = doc.getObject(PARTS_NAME)
    shapes = parts_shapes(r) if room.present(r) else []
    if not shapes:
        if obj is not None:
            doc.removeObject(obj.Name)
        return None
    import Part
    if obj is None:
        obj = doc.addObject("Part::Feature", PARTS_NAME)
        obj.Label = _tr("Windows, doors, sockets")
    obj.Shape = Part.makeCompound([f for f, _c in shapes])
    vo = getattr(obj, "ViewObject", None)
    if vo is not None:
        try:
            colors = []
            for f, c in shapes:
                colors += [c] * len(f.Faces)
            vo.DiffuseColor = colors
            if hasattr(vo, "Selectable"):
                vo.Selectable = False
        except Exception:
            pass
    return obj


def update(doc):
    """Room object matching the file's room: build, rebuild or remove."""
    if doc is None:
        return None
    r = room.read(doc)
    obj = object_(doc)
    sh = form(r) if room.present(r) else None
    try:
        parts_update(doc, r)
    except Exception:
        pass
    if sh is None:
        if obj is not None:
            doc.removeObject(obj.Name)
        return None
    observe()
    if obj is None:
        obj = doc.addObject("Part::Feature", NAME)
        obj.Label = _tr("Room")
    obj.Shape = sh
    vo = getattr(obj, "ViewObject", None)
    if vo is not None:
        try:
            vo.ShapeColor = _COLOR
            vo.LineColor = _LINE
            vo.Transparency = _SEE_THROUGH
            if hasattr(vo, "Selectable"):
                vo.Selectable = False
        except Exception:
            pass
        names_show(obj, r)
    return obj


# ── Wall names in 3D (D292 a, user 2026-11-17: which wall is which?)
_NAMES_NODE = "SD_WallNames"


def names_points(r):
    """[(name, (x, y, z))]: middle of each wall, 250 mm into the room, at the floor."""
    out = []
    for i, (a, b) in enumerate(room.walls(r)):
        if room.is_open(r, i):
            continue
        _a, _u, n = room.wall_normal(r, i)
        mx, my = (a[0] + b[0]) / 2.0, (a[1] + b[1]) / 2.0
        out.append((room.wall_name(r, i, _tr), (mx + n[0] * 250.0, my + n[1] * 250.0, 5.0)))
    return out




def names_show(obj, r=None):
    """Names as text on the room object (Coin, not in the tree, not in the
    export). Nothing without a GUI."""
    vo = getattr(obj, "ViewObject", None)
    if vo is None:
        return
    try:
        from pivy import coin
        root = vo.RootNode
    except Exception:
        return
    # hang under every display mode of the switch: then the names go off and on
    # with the room (user 2026-11-26: room off in the tree, names stayed);
    # without a switch at the root as before
    targets = []
    switch = getattr(vo, "SwitchNode", None)
    if switch is not None:
        targets = [switch.getChild(i) for i in range(switch.getNumChildren())]
        targets = [z for z in targets if hasattr(z, "addChild")]
    for node in [root] + targets:
        for k in range(node.getNumChildren() - 1, -1, -1):
            if node.getChild(k).getName() == _NAMES_NODE:
                node.removeChild(k)
    r = r if r is not None else room.read(obj.Document)
    if not room.present(r):
        return
    sep = coin.SoSeparator()
    sep.setName(_NAMES_NODE)
    color = coin.SoBaseColor()
    color.rgb = (0.15, 0.25, 0.55)
    sep.addChild(color)
    font = coin.SoFont()
    font.size = 16
    sep.addChild(font)
    for name, (x, y, z) in names_points(r):
        t = coin.SoSeparator()
        tr_ = coin.SoTranslation()
        tr_.translation = (x, y, z)
        t.addChild(tr_)
        txt = coin.SoText2()
        txt.string = name
        txt.justification = coin.SoText2.CENTER
        t.addChild(txt)
        sep.addChild(t)
    for node in (targets or [root]):
        node.addChild(sep)


# ── "Raum" deleted in the tree (user 2026-11-17: room and cabinet deleted
# in the tree, a new cabinet was still cut at the top). The object is only
# the view; the data is in doc.Meta. So deleting it in the tree deletes the
# room like the delete button in the room window.

def room_away(doc):
    """Room data gone, the cabinets keep their height (D262)."""
    if not room.present(room.read(doc)):
        return
    room.delete(doc)
    parts = doc.getObject(PARTS_NAME)
    if parts is not None:
        doc.removeObject(parts.Name)
    for k in list(doc.Objects):
        if bool(getattr(k, "FollowsRoofSlope", False)):
            if hasattr(k, "CustomHeight"):
                k.CustomHeight = 0
            k.FollowsRoofSlope = False
        if hasattr(k, "RoomWall"):
            k.touch()
    doc.recompute()
    try:
        import cabinet_editor
        cabinet_editor.room_changed()
    except Exception:
        pass


class _Observer:
    def slotFinishRestoreDocument(self, doc):
        import FreeCAD
        if not FreeCAD.GuiUp:
            return
        name = doc.Name

        def go():
            d = FreeCAD.listDocuments().get(name)
            o = object_(d) if d is not None else None
            if o is not None:
                names_show(o)
        try:
            from PySide2 import QtCore
        except ImportError:
            from PySide6 import QtCore
        QtCore.QTimer.singleShot(0, go)

    def slotDeletedObject(self, o):
        try:
            if o.Name != NAME:
                return
            doc = o.Document
        except Exception:
            return
        if getattr(doc, "Transacting", False):     # undo/redo: do nothing
            return
        import FreeCAD
        name = doc.Name

        def go():
            d = FreeCAD.listDocuments().get(name)
            if d is not None and object_(d) is None:
                room_away(d)
        if FreeCAD.GuiUp:
            try:
                from PySide2 import QtCore
            except ImportError:
                from PySide6 import QtCore
            QtCore.QTimer.singleShot(0, go)
        else:
            go()


_OBSERVER = None


def observe():
    global _OBSERVER
    if _OBSERVER is None:
        import FreeCAD
        _OBSERVER = _Observer()
        FreeCAD.addDocumentObserver(_OBSERVER)
