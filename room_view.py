"""
room_view.py - the drawing in the "Raum" window (D481; one large drawing
instead of four small ones: user 2026-12-16).

Either the floor plan or one wall, always large:
  - floor plan: it always stays the same way round (user 2026-12-15).
    Click a wall: its buttons appear next to it (room_wall_panel.WallBar),
    its slope on the right. Drag a wall: it moves into the room or
    outwards. Double click: the wall large. Below it the items that stand
    on the floor (drain, pipe, pillar, beam, step).
  - wall: with windows, doors, sockets and the cabinets in front of it;
    the slopes of the neighbouring walls in profile at the corners, with
    their numbers and "+ Slope" / "x Slope". The floor plan is a small map at
    the top left: click a wall there to change to it, click into the map to go
    back. Buttons to the neighbouring walls on both sides.

A selected item shows its dimensions as numbers; dragging moves it; Del
deletes it. Click a number, type, Enter (Esc cancels). The data is held
by the RoomDialog (dlg.r, dlg.selection, dlg.middle, dlg.zoom).
"""

import math

try:
    from PySide2 import QtWidgets, QtCore, QtGui
except ImportError:
    from PySide6 import QtWidgets, QtCore, QtGui

import room as R
from cut_out_drawing import _Field
import i18n

_tr = i18n.translator("room_view")

_MARGIN = 14
_DIM = 22          # dimension line this far beside the edge
_SLOPE = QtGui.QColor(230, 150, 60, 70)
_CABINET = QtGui.QColor(128, 128, 128, 90)
_ROOM = QtGui.QColor(128, 128, 128, 25)
_KINK = QtGui.QColor(220, 120, 30)
_FOLLOWS = QtGui.QColor(70, 130, 200, 120)
_ACCENT = QtGui.QColor(40, 120, 220)
_WRONG = QtGui.QColor(210, 40, 40)
_MAP = (150.0, 110.0)     # size of the small floor plan beside a wall

_COLORS = {"window": QtGui.QColor(90, 160, 230), "door": QtGui.QColor(150, 100, 55),
           "socket": QtGui.QColor(90, 90, 90), "switch": QtGui.QColor(90, 90, 90),
           "supply": QtGui.QColor(60, 110, 210), "outflow": QtGui.QColor(110, 110, 110),
           "box": QtGui.QColor(110, 110, 100), "radiator": QtGui.QColor(150, 60, 60),
           "exhaust": QtGui.QColor(90, 90, 90), "skirting": QtGui.QColor(150, 100, 55),
           "pipe_horizontal": QtGui.QColor(170, 120, 50), "drain": QtGui.QColor(70, 70, 70),
           "pipe_vertical": QtGui.QColor(120, 120, 120), "pillar": QtGui.QColor(100, 95, 90),
           "beam_down": QtGui.QColor(100, 95, 90)}


def _color(t):
    if t.get("kind") == "water":
        return _COLORS["outflow" if t.get("water") == "outflow" else "supply"]
    return _COLORS.get(t.get("kind"), QtGui.QColor(120, 120, 120))


def part_paint(p, t, rect, selected=False, ghost=False, text_color=None):
    """A wall item in the view (also for the button images). rect:
    screen rectangle of the item (range_)."""
    import wall_items
    kind = t.get("kind")
    color = QtGui.QColor(_color(t))
    if ghost:
        color.setAlpha(140)
    pin = QtGui.QPen(_ACCENT if selected else color, 2.5 if selected else 1.4)
    p.setPen(pin)
    if kind == "window":
        glass = QtGui.QColor(color)
        glass.setAlpha(45)
        p.setBrush(glass)
        p.drawRect(rect)
        # Casement: vertical division, glass at a slant
        p.setPen(QtGui.QPen(color, 1))
        p.drawLine(QtCore.QPointF(rect.center().x(), rect.top()), QtCore.QPointF(rect.center().x(), rect.bottom()))
        if float(t.get("window_sill", 0) or 0) > 0:
            p.setPen(QtGui.QPen(QtGui.QColor(120, 120, 110), 3))
            p.drawLine(QtCore.QPointF(rect.left() - 3, rect.bottom() + 2),
                       QtCore.QPointF(rect.right() + 3, rect.bottom() + 2))
    elif kind == "door":
        wood = QtGui.QColor(color)
        wood.setAlpha(40)
        p.setBrush(wood)
        p.drawRect(rect)
        # Opening triangle: tip on the side of the hinges
        left = t.get("hinge_side", "left") == "left"
        tip = QtCore.QPointF(rect.left() if left else rect.right(), rect.center().y())
        x_ = rect.right() if left else rect.left()
        st = QtGui.QPen(color, 1, QtCore.Qt.SolidLine if t.get("opens") != "out" else QtCore.Qt.DashLine)
        p.setPen(st)
        p.drawLine(QtCore.QPointF(x_, rect.top()), tip)
        p.drawLine(QtCore.QPointF(x_, rect.bottom()), tip)
    elif kind in ("socket", "switch"):
        # D527: the size divided into 80 frames
        sp, re = wall_items.frame(t)
        w = rect.width() / sp
        h = rect.height() / re
        p.setBrush(QtGui.QColor(250, 250, 250, 140 if ghost else 255))
        for k in range(sp * re):
            q = QtCore.QRectF(rect.left() + (k % sp) * w, rect.top() + (k // sp) * h, w, h).adjusted(1, 1, -1, -1)
            p.drawRect(q)
            m = q.center()
            r_ = min(q.width(), q.height()) * 0.3
            if kind == "socket":
                p.drawEllipse(m, r_, r_)
            else:
                p.drawRect(QtCore.QRectF(m.x() - r_ * 0.6, m.y() - r_, r_ * 1.2, r_ * 2))
    elif kind == "water":
        p.setBrush(color if not ghost else QtGui.QColor(color.red(), color.green(), color.blue(), 120))
        m = rect.center()
        r_ = min(rect.width(), rect.height()) / 2.0
        p.drawEllipse(m, r_, r_)
    elif kind in ("exhaust", "drain", "pipe_vertical", "pipe_horizontal", "skirting"):
        bright = QtGui.QColor(color)
        bright.setAlpha(70 if kind != "drain" else 150)
        p.setBrush(bright)
        if kind == "exhaust":
            m = rect.center()
            r_ = min(rect.width(), rect.height()) / 2.0
            p.drawEllipse(m, r_, r_)
            p.drawLine(m - QtCore.QPointF(r_ * 0.7, 0), m + QtCore.QPointF(r_ * 0.7, 0))
            p.drawLine(m - QtCore.QPointF(0, r_ * 0.7), m + QtCore.QPointF(0, r_ * 0.7))
        else:
            p.drawRect(rect)
    elif kind == "step":
        bright = QtGui.QColor(160, 140, 110, 70)
        p.setBrush(bright)
        p.setPen(QtGui.QPen(_ACCENT if selected else QtGui.QColor(120, 100, 70), 2.5 if selected else 1.4))
        p.drawRect(rect)
    elif kind in ("box", "radiator", "pillar", "beam_down"):
        bright = QtGui.QColor(color)
        bright.setAlpha(50)
        p.setBrush(bright)
        p.drawRect(rect)
        p.setPen(QtGui.QPen(color, 1))
        if kind == "radiator":
            # Rippen
            n_ = max(3, int(rect.width() / 6))
            for k in range(1, n_):
                x_ = rect.left() + rect.width() * k / n_
                p.drawLine(QtCore.QPointF(x_, rect.top() + 2), QtCore.QPointF(x_, rect.bottom() - 2))
        elif kind == "box":
            p.drawLine(rect.topLeft(), rect.bottomRight())
            p.drawLine(rect.topRight(), rect.bottomLeft())
        else:
            # Masonry/concrete: hatched at a slant
            p.save()
            p.setClipRect(rect)
            step = 8.0
            k = -rect.height()
            while k < rect.width():
                p.drawLine(QtCore.QPointF(rect.left() + k, rect.bottom()),
                           QtCore.QPointF(rect.left() + k + rect.height(), rect.top()))
                k += step
            p.restore()
    _ = wall_items


def image(kind):
    """Small image for the button of a kind."""
    import wall_items
    pm = QtGui.QPixmap(22, 22)
    pm.fill(QtCore.Qt.transparent)
    p = QtGui.QPainter(pm)
    p.setRenderHint(QtGui.QPainter.Antialiasing)
    t = wall_items.new(kind)
    if kind == "window":
        rect = QtCore.QRectF(4, 3, 14, 16)
    elif kind == "door":
        rect = QtCore.QRectF(6, 2, 10, 19)
    elif kind == "water":
        rect = QtCore.QRectF(5, 5, 12, 12)
    else:
        rect = QtCore.QRectF(4, 4, 14, 14)
    part_paint(p, t, rect)
    p.end()
    return QtGui.QIcon(pm)


def view_title(r, i):
    """Heading of a wall seen from the room: left and right are as one stands
    there, for the front wall the other way round than in the floor plan."""
    return _tr("Wall {0}, seen from inside").format(R.wall_name(r, i, _tr))


class RoomDrawing(QtWidgets.QWidget):
    """Draws dlg.r; clicks go to dlg.set_ / dlg.button / dlg.select."""

    def __init__(self, dlg):
        super().__init__()
        self.setObjectName("room_drawing")
        self.dlg = dlg
        self._field = None
        self._field_key = None
        self._pull = None
        self._part_pull = None
        self._image_pull = None
        self._over_slope = None
        self._hover = None
        self._plan = None
        # splitting a wall: {"wall": i, "at": mm from its left corner or None}
        self._cut = None
        # dragging a wall: {"wall", "start", "n", "s", "depth", "room", "moved"}
        self._wall_pull = None
        # field closed by a mouse press: (key, plan the user clicked on)
        self._before = None
        self._cut_done = False      # the last click split a wall
        self.setMouseTracking(True)
        self.setFocusPolicy(QtCore.Qt.StrongFocus)
        self.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Expanding)
        self.setMinimumSize(560, 420)

    def new_plan(self):
        self._plan = None
        self._cut = None
        self._wall_pull = None
        self.place_bar()
        self.place_3d_button()
        self.update()

    def resizeEvent(self, ev):
        self._plan = None
        super().resizeEvent(ev)
        self.place_bar()
        self.place_3d_button()

    def place_3d_button(self):
        """'In 3D' bottom right in the floor plan, on the line of the pictures
        (user 2026-12-19)."""
        b = getattr(self.dlg, "btn_3d", None)
        if b is None or b.parent() is not self:     # not in the small wall preview
            return
        if self.dlg.zoom:
            b.hide()
            return
        b.adjustSize()
        w, h = b.sizeHint().width() + 24, max(b.sizeHint().height(), 40)
        imgs = self._location()["images"]
        y = (imgs[0][0].center().y() - h / 2.0) if imgs else self.height() - h - 12
        b.setGeometry(int(self.width() - w - 16), int(y), int(w), int(h))
        b.show()
        b.raise_()

    # ── Layout: the floor plan or one wall ───────────────────────────────
    def row(self):
        """The walls shown as a view: none (floor plan) or one."""
        return [int(self.dlg.middle) % R.count(self.dlg.r)] if self.dlg.zoom else []

    def _location(self):
        import wall_items
        r = self.dlg.r
        zoom = bool(self.dlg.zoom)
        row = self.row()
        fm = self.fontMetrics()
        th = fm.height() + 4
        W, Hh = self.width(), self.height()
        # The floor plan keeps its direction: the first wall runs along the top
        c, sn = self.dlg.plan_direction()

        def rot(x, y):
            return x * c + y * sn, -x * sn + y * c
        pts = [rot(*p) for p in R.corners(r)]
        z_max = float(r["ceiling_height"])
        for k in self.dlg.cabinets:
            pts += [rot(*p) for p in self.dlg.floor_plan(k)]
            z_max = max(z_max, self.dlg.z_top(k))
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
        X, Y, H = max(x1 - x0, 1.0), max(y1 - y0, 1.0), max(z_max, 1.0)
        # images (window, door, ...) in one row at the bottom (D483): only what
        # belongs into this drawing
        block = th + 10
        y_b = Hh - _MARGIN - (th + 6)
        # the floor plan has none any more: things in the room are placed in 3D
        # (user 2026-12-19)
        group, title = (wall_items.WALL_IMAGES + ("pipe",), _tr("Wall:")) if zoom else ((), "")
        bw = [fm.horizontalAdvance(_tr(wall_items.NAMES[a])) + 36 for a in group]
        tw = fm.horizontalAdvance(title) + 8
        x_b = (W - sum(bw) - 4 * (len(bw) - 1) - tw) / 2.0 + tw
        images = []
        for a, b_ in zip(group, bw):
            images.append((QtCore.QRectF(x_b, y_b, b_, th + 6), a))
            x_b += b_ + 4
        views, floor, s = {}, 0.0, 1.0
        if zoom:
            # beside the wall: the map, the buttons to the neighbours, dimensions
            side = 30.0 + _MAP[0]
            over, bottom = 2 * th + 10, 2 * _DIM + 2 * th
            l = R.wall_length(r, row[0])
            free = Hh - 2 * _MARGIN - block - over - bottom
            s = max(min((W - 2 * _MARGIN - 2 * side) / l, free / H), 0.005)
            floor = _MARGIN + over + (free + H * s) / 2.0
            views[row[0]] = ((W - l * s) / 2.0, l)
            sp = max(min(_MAP[0] / X, _MAP[1] / Y), 0.0005)
            ox_p, oy_p = _MARGIN + 6.0, _MARGIN + 6.0
            plan_rect = QtCore.QRectF()
        else:
            # room around the plan for the dimensions and the buttons of a wall
            mx, my = _DIM + th + 6 + 110, _DIM + th + 6 + 50
            area = QtCore.QRectF(_MARGIN, _MARGIN, W - 2 * _MARGIN, Hh - 2 * _MARGIN - block)
            sp = max(min((area.width() - 2 * mx) / X, (area.height() - 2 * my) / Y), 0.005)
            ox_p = area.center().x() - X * sp / 2.0
            oy_p = area.center().y() - Y * sp / 2.0
            plan_rect = QtCore.QRectF(0, 0, W, area.bottom())

        def ob(x, y):
            xr, yr = rot(x, y)
            return QtCore.QPointF(ox_p + (xr - x0) * sp, oy_p + (y1 - yr) * sp)

        def ob_vec(dx, dy):
            xr, yr = rot(dx, dy)
            return QtCore.QPointF(xr, -yr)

        def ob_inv(q):
            xr = (q.x() - ox_p) / sp + x0
            yr = y1 - (q.y() - oy_p) / sp
            return xr * c - yr * sn, xr * sn + yr * c
        return {"s": s, "sp": sp, "th": th, "images": images, "ob": ob, "ob_vec": ob_vec, "ob_inv": ob_inv,
                "row": row, "views": views, "floor": floor, "H": H, "zoom": zoom, "plan_rect": plan_rect,
                "map": QtCore.QRectF(ox_p - 6, oy_p - 6, X * sp + 12, Y * sp + 12) if zoom else None,
                "title_top": QtCore.QPointF(_MARGIN, _MARGIN + fm.ascent())}

    def f_wall(self, L, j):
        ox, _l = L["views"][j]
        s, floor = L["s"], L["floor"]
        return lambda t, z: QtCore.QPointF(ox + t * s, floor - z * s)

    def on_floor_plan(self, pos, L=None):
        """(j, s, d) in the floor plan: the nearest wall, along it and away from it."""
        L = L or self._location()
        if L["zoom"] or not L["plan_rect"].contains(pos):
            return None
        r = self.dlg.r
        x, y = L["ob_inv"](pos)
        if not R.inner(r, x, y):
            return None
        best = None
        for j in range(R.count(r)):
            t, d = R.on_wall_from(r, j, x, y)
            if -1.0 <= t <= R.wall_length(r, j) + 1.0 and d >= -1.0 and (best is None or d < best[2]):
                best = (j, t, d)
        return best

    def on_view(self, pos, L=None):
        """(j, s, z) under pos in a wall view, otherwise None."""
        L = L or self._location()
        for j, (ox, l) in L["views"].items():
            t = (pos.x() - ox) / L["s"]
            z = (L["floor"] - pos.y()) / L["s"]
            if -1.0 <= t <= l + 1.0 and -1.0 <= z <= L["H"] + 1.0:
                return j, t, z
        return None

    # ── Plan: everything in screen coordinates ───────────────────────────
    def plan(self):
        if self._plan is None:
            self._plan = self._plan_new()
        return self._plan

    def _plan_new(self):
        r = self.dlg.r
        L = self._location()
        fm = self.fontMetrics()
        th = L["th"]
        plan = {"faces": [], "lines": [], "numbers": [], "texts": [], "buttons": [],
                "walls": [], "names": [], "corners": [], "cabinets": [], "title": [], "parts": [], "views": [],
                "map": None, "slopes": [], "images": L["images"], "strong": set(), "outer": set(),
                "parts_plan": [], "clip": {}, "parts_before": []}

        def box(middle, text):
            tw = fm.horizontalAdvance(text) + 10
            return QtCore.QRectF(middle.x() - tw / 2.0, middle.y() - th / 2.0, tw, th)

        def number(middle, text, key, value, free=True):
            rect = box(middle, text)
            plan["numbers"].append((rect, key, value, text, free))
            return rect

        def button(middle, text, action, i):
            plan["buttons"].append((box(middle, text), action, i, text))

        def dim(a, b, offset, text, key=None, value=0.0, free=False, share=0.5, title=None,
                 title_beside=False, side=None, strong=False):
            """Dimension line a-b, pushed outwards by offset (screen vector),
            with extension lines and the number outside next to it.
            strong: line and number in a strong colour, the number sits on the
            line (the dimensions of the selected slope, user 2026-11-28:
            otherwise you could not see which number belongs to which line)."""
            a2, b2 = a + offset, b + offset
            lv = max(math.hypot(offset.x(), offset.y()), 1e-9)
            e = offset / lv
            kind_m, kind_h = ("dim_s", "helper_s") if strong else ("dim", "helper")
            if lv > 1.0:
                plan["lines"] += [(a + e * 3, a2 + e * 4, kind_h), (b + e * 3, b2 + e * 4, kind_h)]
            plan["lines"].append((a2, b2, kind_m))
            dl = max(math.hypot((b2 - a2).x(), (b2 - a2).y()), 1e-9)
            u = (b2 - a2) / dl
            sloped = QtCore.QPointF(u.x() - u.y(), u.y() + u.x()) * 3.5
            for q in (a2, b2):
                plan["lines"].append((q - sloped, q + sloped, kind_m))
            m = a2 + (b2 - a2) * share
            tw = fm.horizontalAdvance(text) + 10
            if strong:
                rect = number(m, text, key, value, free)
                plan["strong"].add(key)
                if title:
                    tw2 = fm.horizontalAdvance(title) + 6
                    vertical = abs(b.x() - a.x()) < abs(b.y() - a.y())
                    if vertical:
                        x_ = rect.right() + 2 if float(side or 1.0) > 0 else rect.left() - tw2 - 2
                        tr = QtCore.QRectF(x_, rect.top(), tw2, th)
                    else:
                        tr = QtCore.QRectF(rect.center().x() - tw2 / 2.0, rect.bottom(), tw2, th)
                    plan["texts"].append((tr, title))
                return rect
            if lv <= 1.0:
                # Line at the measuring point: horizontal the number above it, otherwise beside it
                if abs((b2 - a2).y()) < 0.5:
                    e = QtCore.QPointF(0.0, -1.0)
                else:
                    e = QtCore.QPointF(float(side or 1.0), 0.0)
            m = m + QtCore.QPointF(e.x() * (tw / 2.0 + 4), e.y() * (th / 2.0 + 2))
            if key is None:
                rect = box(m, text)
                plan["texts"].append((rect, text))
            else:
                rect = number(m, text, key, value, free)
            if title:
                tw2 = fm.horizontalAdvance(title) + 6
                if title_beside:
                    x_ = rect.right() if e.x() >= 0 else rect.left() - tw2
                    tr = QtCore.QRectF(x_, rect.top(), tw2, th)
                elif abs(b.x() - a.x()) < abs(b.y() - a.y()):
                    tr = QtCore.QRectF(rect.center().x() - tw2 / 2.0, rect.top() - th, tw2, th)
                else:
                    tr = QtCore.QRectF(rect.left() - tw2, rect.top(), tw2, th)
                plan["texts"].append((tr, title))
            return rect

        if L["zoom"]:
            if L["map"] is not None:
                self._map_plan(plan, L, th, button)
            self._views_plan(plan, L, fm, th, box, number, button, dim)
            # only to look at (user 2026-12-20): changes are made in 3D; left are
            # the buttons to the other walls and back to the floor plan
            plan["numbers"] = []
            plan["buttons"] = [e for e in plan["buttons"] if e[1] in ("middle", "zoom")]
            plan["images"] = []
        else:
            self._floor_plan_plan(plan, L, fm, th, box, number, dim)
        self._free_push(plan, th)
        return plan

    @staticmethod
    def _free_push(plan, th):
        """Do not put the numbers of the selected wall item on other numbers or
        texts: move them down until they are free."""
        other = [e[0] for e in plan["numbers"] if e[1][0] != "wt"]
        other += [e[0] for e in plan["buttons"]] + [e[0] for e in plan["texts"]]
        new = []
        for rect, key, w, t, free in plan["numbers"]:
            if key[0] == "wt":
                for _ in range(4):
                    if not any(rect.intersects(o) for o in other):
                        break
                    rect = rect.translated(0, th)
                other.append(rect)
            new.append((rect, key, w, t, free))
        plan["numbers"] = new

    def _map_plan(self, plan, L, th, button):
        """The small floor plan beside a wall, and the ways to the other walls."""
        r = self.dlg.r
        n = R.count(r)
        m = L["row"][0]
        ob = L["ob"]
        plan["map"] = (L["map"], QtGui.QPolygonF([ob(*p) for p in R.corners(r)]),
                       [QtGui.QPolygonF([ob(*p) for p in self.dlg.floor_plan(k)]) for k in self.dlg.cabinets],
                       [(ob(*a), ob(*b), i) for i, (a, b) in enumerate(R.walls(r))], m)
        back = QtCore.QPointF(0.0, L["map"].bottom() + 6 + th / 2.0)
        fm = self.fontMetrics()
        y = L["floor"] - th
        for text, action, i, right in (
                (_tr("Floor plan"), "zoom", m, False),
                ("◀ " + R.wall_name(r, (m - 1) % n, _tr), "middle", (m - 1) % n, False),
                (R.wall_name(r, (m + 1) % n, _tr) + " ▶", "middle", (m + 1) % n, True)):
            w = (fm.horizontalAdvance(text) + 10) / 2.0
            button(QtCore.QPointF(self.width() - _MARGIN - w if right else _MARGIN + w,
                                  back.y() if action == "zoom" else y), text, action, i)

    def _floor_plan_plan(self, plan, L, fm, th, box, number, dim):
        r = self.dlg.r
        n = R.count(r)
        ob, ob_vec = L["ob"], L["ob_vec"]
        active = {i for i, _s in R.slopes(r)}
        corners = R.corners(r)
        poly = QtGui.QPolygonF([ob(*p) for p in corners])
        room_path = QtGui.QPainterPath()
        room_path.addPolygon(poly)
        room_path.closeSubpath()
        plan["faces"].append((room_path, "room"))
        plan["title"].append((L["title_top"], _tr("Floor plan (from above)")))
        for i in sorted(active):
            a, b = R.walls(r)[i]
            _a, _u, nn = R.wall_normal(r, i)
            t = min(R.strip_depth(r, i), 1e5)
            band = QtGui.QPainterPath()
            band.addPolygon(QtGui.QPolygonF([ob(*a), ob(*b), ob(b[0] + nn[0] * t, b[1] + nn[1] * t),
                                             ob(a[0] + nn[0] * t, a[1] + nn[1] * t)]))
            band.closeSubpath()
            band = band.intersected(room_path)
            plan["faces"].append((band, "slope"))
            plan["slopes"].append((band, i, None))
        def tw_name(t):
            return self.fontMetrics().horizontalAdvance(t) + 10
        for i, (a, b) in enumerate(R.walls(r)):
            pa, pb = ob(*a), ob(*b)
            plan["walls"].append((pa, pb, i))
            _a, _u, nn = R.wall_normal(r, i)
            outer = ob_vec(-nn[0], -nn[1])
            l = R.wall_length(r, i)
            dim(pa, pb, outer * _DIM, f"{l:.0f}", ("length", i), l, i < n - 1)
            middle = (pa + pb) / 2.0
            name = R.wall_name(r, i, _tr)
            if R.is_open(r, i):
                name = _tr("{0} (open)").format(name)
            # inside at the wall, short walls next to each other one below the other
            for step in range(4):
                rect = box(middle - outer * (th * 0.8), name).translated(-outer.x() * (tw_name(name) / 2.0 - th * 0.3),
                                                                         0.0)
                rect = rect.translated(-outer.x() * step * th, -outer.y() * step * th)
                if not any(rect.intersects(e[0]) for e in plan["names"]):
                    plan["texts"].append((rect, name))
                    plan["names"].append((rect, i))
                    break       # no room at all (tiny niche): the name is on the right when selected
        for k, w in enumerate(R.inner_angle(r)):
            pq = ob(*corners[k])
            plan["corners"].append((pq, k, w, 1 <= k <= n - 2))
            if abs(w - 90.0) > 0.05:
                before, dest = ob(*corners[k - 1]), ob(*corners[(k + 1) % n])
                h = (before - pq) / max(math.hypot((before - pq).x(), (before - pq).y()), 1e-9) + \
                    (dest - pq) / max(math.hypot((dest - pq).x(), (dest - pq).y()), 1e-9)
                lh = math.hypot(h.x(), h.y())
                if lh > 1e-6:
                    if not room_path.contains(pq + h / lh * 4):
                        h = -h
                    number(pq + h / lh * 30, f"{w:.1f}".rstrip("0").rstrip(".") + "°", ("angle", k), w,
                         1 <= k <= n - 2)
        for k in self.dlg.cabinets:
            pk = QtGui.QPolygonF([ob(*p) for p in self.dlg.floor_plan(k)])
            plan["cabinets"].append((pk, k.Name, k.Label, self.dlg.follow.get(k.Name, False)))
        # Items with depth in the floor plan (clickable, draggable in the floor plan)
        import wall_items
        for i, parts in wall_items.all_(r).items():
            if i >= n:
                continue
            for t in parts:
                kind = t.get("kind")
                if kind in wall_items.OPENINGS or kind in wall_items.POINTS or kind == "exhaust":
                    continue
                s0, s1, _z0, _z1 = wall_items.range_(t, r)
                d0, d1 = wall_items.depth(t)
                d1 = max(d1, d0 + 30.0)      # thin ones (skirting) visible
                path = QtGui.QPainterPath()
                if kind in ("drain", "pipe_vertical"):
                    m_ = ob(*wall_items.world(r, i, (s0 + s1) / 2.0, 0.0, (d0 + d1) / 2.0)[:2])
                    rr = max(4.0, (s1 - s0) / 2.0 * L["sp"])
                    path.addEllipse(m_, rr, rr)
                else:
                    # Floor plan per piece; a skewed beam (D496) as a parallelogram
                    # (thin items: at least 30 deep)
                    t_g = t if wall_items.depth(t)[1] - wall_items.depth(t)[0] >= 30.0 else dict(t, depth=30.0)
                    for poly in wall_items.floor_plan(r, i, t_g):
                        path.addPolygon(QtGui.QPolygonF([ob(x_, y_) for x_, y_ in poly]))
                        path.closeSubpath()
                plan["parts_plan"].append((path, i, t))
                sel = self.dlg.selection
                if sel and sel[0] == "wall_item" and sel[1] == i and sel[2] == t.get("id"):
                    # Dimensions in the floor plan: along the wall from the corner and
                    # away from the wall (user 2026-11-28)
                    tid = t.get("id")
                    edge = kind not in wall_items.MIDDLE
                    s_ref = s0 if edge else (s0 + s1) / 2.0
                    d_ref = wall_items.depth(t)[0] if kind in ("pillar", "beam_down", "step") else \
                        (sum(wall_items.depth(t)) / 2.0 if kind in wall_items.MIDDLE else 0.0)

                    def w_(a_, b_):
                        return ob(*wall_items.world(r, i, a_, 0.0, b_)[:2])
                    d_l = max(d_ref, 0.0)
                    dim(w_(0.0, d_l), w_(s_ref, d_l), QtCore.QPointF(0, 0), f"{s_ref:.0f}",
                         ("wt", i, tid, "distance"), s_ref, True)
                    if kind == "beam_down" and t.get("direction", "across") == "across":
                        # other end (D496): measured from the same side
                        _d0, d_e = wall_items.depth(t)
                        a2 = s_ref + wall_items.offset(t)
                        dim(w_(0.0, d_e), w_(a2, d_e), QtCore.QPointF(0, 0), f"{a2:.0f}",
                             ("wt", i, tid, "distance2"), a2, True, title=_tr("opposite"))
                    if "from_wall" in t and d_ref > 1.0:
                        s_m = s_ref if not edge else (s0 + s1) / 2.0
                        dim(w_(s_m, 0.0), w_(s_m, d_ref), QtCore.QPointF(0, 0), f"{d_ref:.0f}",
                             ("wt", i, tid, "from_wall"), d_ref, True, title=_tr("from the wall"))

    def _views_plan(self, plan, L, fm, th, box, number, button, dim):
        import wall_items
        r = self.dlg.r
        n = R.count(r)
        row = L["row"]
        m = row[0]
        all_s = r.get("slopes") or {}
        active = {i for i, _s in R.slopes(r)}
        dh = float(r["ceiling_height"])
        s_ = L["s"]
        # the slopes of the neighbours (and "+ Slope") in profile at the corner
        assignment = {}
        for j in sorted(row, key=lambda q: 0 if q == m else 1 + row.index(q)):
            for k in range(n):
                if k in assignment or k == j:
                    continue
                location = R.neighbour_location(r, j, k)
                if location is not None:
                    assignment[k] = (j, location)

        def ceiling_at(j, t):
            # what you see at this position (over the depth), not the ceiling
            # exactly at the wall: the wall's own slope cuts it down to the
            # knee wall there
            return R.view_at(r, j, t, 12)
        right_outer = row[-1]
        sel0 = self.dlg.selection
        part_selected = bool(sel0 and sel0[0] == "wall_item")
        for j in row:
            f = self.f_wall(L, j)
            ox, l = L["views"][j]
            # title above the view
            upper = f(0.0, L["H"]) + QtCore.QPointF(0, -th * 1.5)
            plan["title"].append((QtCore.QPointF(upper.x(), upper.y() + fm.ascent() / 2.0),
                                  view_title(r, j), "middle"))
            plan["views"].append((QtCore.QRectF(f(0.0, L["H"]), f(l, 0.0)), j))
            # Wall face and what you see of slopes above it
            outl = [f(t, z) for t, z in R.wall_outline(r, j)]
            wall = QtGui.QPainterPath()
            wall.addPolygon(QtGui.QPolygonF(outl))
            wall.closeSubpath()
            if R.is_open(r, j):
                # open (D538): no wall face, only the note
                hw_ = _tr("Open. There is no wall here.")
                plan["texts"].append((box(f(l / 2.0, dh / 2.0), hw_), hw_))
            else:
                plan["faces"].append((wall, "room"))
            plan["clip"][j] = wall
            # the cut-off corner of a neighbouring slope: light and clickable under
            # the mouse here too, not only in its own view (user 2026-11-29)
            full = QtGui.QPainterPath()
            full.addRect(QtCore.QRectF(f(0.0, dh), f(l, 0.0)))
            away_ = full.subtracted(wall)
            for k in sorted(active):
                if k == j or assignment.get(k, (None,))[0] == j:
                    continue
                location = R.neighbour_location(r, j, k)
                if location is None:
                    continue
                s_c, in_, _c = location
                a_, b_ = sorted((s_c, s_c + in_ * l / 2.0))
                half = QtGui.QPainterPath()
                half.addRect(QtCore.QRectF(f(a_, dh), f(b_, 0.0)))
                corner_ = away_.intersected(half)
                if not corner_.isEmpty() and corner_.boundingRect().width() > 2:
                    plan["slopes"].append((corner_, k, None))
            view = R.view_top(r, j)
            sp = QtGui.QPainterPath()
            sp.addPolygon(QtGui.QPolygonF([f(0.0, 0.0)] + [f(t, z) for t, z in view] + [f(l, 0.0)]))
            sp.closeSubpath()
            band = sp.subtracted(wall)
            if not band.isEmpty() and band.boundingRect().height() > 1.5:
                plan["faces"].append((band, "slope"))
                # the wall's own slope (seen from the front) clickable
                if str(j) in all_s:
                    plan["slopes"].append((band, j, None))
            plan["lines"] += [(outl[0], outl[1], "floor")] + ([] if R.is_open(r, j) else
                                                            [(outl[1], outl[2], "wall"), (outl[-1], outl[0], "wall")])
            for a_, b_ in zip(outl[2:-1], outl[3:]):
                plan["lines"].append((a_, b_, "ceiling"))
            # Cabinets in front of the wall (the nearest last, so on top)
            before = []
            for k in self.dlg.cabinets:
                around = self.dlg.outline_at_wall(k, j)
                if around is None:
                    continue
                d0, pts = around
                follows = self.dlg.follow.get(k.Name, False)
                if follows:
                    pts = self.dlg.preview_wall(k, j, pts) or pts
                elif self.dlg.shape_old(k):
                    pts = self.dlg.preview_wall(k, j, pts, self.dlg.own_top_edge(k, pts)) or pts
                if len(pts) < 3:
                    continue
                q = QtGui.QPainterPath()
                q.addPolygon(QtGui.QPolygonF([f(t, z) for t, z in pts]))
                q.closeSubpath()
                frame = QtGui.QPainterPath()
                frame.addRect(QtCore.QRectF(f(0.0, L["H"] * 2), f(l, -10.0)))
                poly = q.intersected(frame).simplified().toFillPolygon()
                if poly.count() >= 3:
                    before.append((d0, poly, k))
            for _d0, poly, k in sorted(before, key=lambda e: -e[0]):
                plan["cabinets"].append((poly, k.Name, k.Label, self.dlg.follow.get(k.Name, False)))
            # Room height on the far right of the last view
            if j == right_outer:
                occupied = any(v[0] == j and v[1][0] > 0.5 for v in assignment.values())
                dim(f(l, 0.0), f(l, dh), QtCore.QPointF(_DIM * (2.6 if occupied else 1.0), 0), f"{dh:.0f}",
                     ("ceiling",), dh, True, title=_tr("Ceiling"))
        # Slopes of the neighbours in profile
        for k, (j, (s_c, in_, c)) in sorted(assignment.items()):
            f = self.f_wall(L, j)
            _ox, l = L["views"][j]
            z_w = ceiling_at(j, s_c)
            if str(k) not in all_s:
                # an item selected: without "+ Slope" (user 2026-11-29: too
                # crowded at the ceiling)
                if not part_selected and not R.is_open(r, k):
                    button(f(s_c, z_w) + QtCore.QPointF(in_ * 46, th * 0.2), _tr("+ Slope"), "slope_extra", k)
                continue
            sw = all_s[str(k)]
            hw, ha, start = float(sw["wall_height"]), float(sw["height_distance"]), float(sw["distance"])
            t2 = s_c + in_ * start / c
            chosen = self.dlg.selection == ("slope", k)
            # Profile (where the slope meets the flat ceiling) and pitch
            # always; the other numbers only when it is clicked (D485)
            # the profile: along the wall, as far as the ceiling there is this
            # slope (if it meets another slope, it ends there; user
            # 2026-11-28: the blue line ran into the other one otherwise)
            tk = None
            profile = [f(s_c, hw)]
            if k in active:
                h0, kx, ky = R.plane_world(r, k, sw)
                a_j, u_j, n_j = R.wall_normal(r, j)
                steps = 120
                for q in range(1, steps + 1):
                    t = s_c + in_ * l * q / steps
                    x_, y_ = a_j[0] + u_j[0] * t + n_j[0], a_j[1] + u_j[1] * t + n_j[1]
                    z_e = h0 + kx * x_ + ky * y_
                    if abs(ceiling_at(j, t) - z_e) > 1.0 or not (0.0 <= t <= l):
                        break
                    profile.append(f(t, z_e))
                    tk = t
            if len(profile) < 2:
                profile.append(f(t2, ha))
            p1, p2 = profile[0], profile[-1]
            corner = QtGui.QPainterPath()
            corner.addPolygon(QtGui.QPolygonF(profile + [QtCore.QPointF(p2.x(), f(0.0, dh).y()), f(s_c, dh)]))
            corner.closeSubpath()
            plan["slopes"].append((corner, k, profile))
            g = R.incline_grad(sw)
            d_ = p2 - p1
            ld = max(math.hypot(d_.x(), d_.y()), 1e-9)
            nn_ = QtCore.QPointF(d_.y() / ld, -d_.x() / ld)
            if nn_.y() > 0:
                nn_ = -nn_
            if not part_selected:
                number((p1 + p2) / 2.0 + nn_ * (th * 0.9), f"{g:g}°", ("s_incline", k), g, True)
            if not chosen:
                continue
            # Knee wall: dimension line at the wall, number on the line, the word
            # beside it into the room
            dim(f(s_c, 0.0), f(s_c, hw), QtCore.QPointF(in_ * 14, 0), f"{hw:.0f}",
                 ("s_wall", k), hw, True, title=_tr("Knee wall"), side=in_, strong=True)
            # 2nd height: from the bottom up to the slope, number on the line
            dim(f(t2, 0.0), f(t2, ha), QtCore.QPointF(0, 0), f"{ha:.0f}",
                 ("s_height", k), ha, True, share=0.45, title=_tr("2nd height"), side=in_, strong=True)
            dim(f(s_c, 0.0), f(t2, 0.0), QtCore.QPointF(0, _DIM), f"{start:.0f}",
                 ("s_distance", k), start, True, title=_tr("Distance 2nd height"), strong=True)
            if tk is not None and 0.0 < tk < l and abs(ceiling_at(j, tk) - dh) < 1.0:
                plan["lines"].append((f(tk, 0.0), f(tk, ceiling_at(j, tk)), "kink"))
            t_x = _tr("× Slope")
            bw = fm.horizontalAdvance(t_x) + 10
            button(f(s_c, dh) + QtCore.QPointF(in_ * (bw / 2.0 + 6), th * 0.2), t_x, "slope_away", k)
        # the wall's own slope: here only the knee wall, all its values and its
        # side view are on the right
        sel_ = self.dlg.selection
        if sel_ and sel_[0] == "slope" and sel_[1] in row and str(sel_[1]) in all_s:
            j = sel_[1]
            f = self.f_wall(L, j)
            _ox, l = L["views"][j]
            hw = float(all_s[str(j)]["wall_height"])
            dim(f(l * 0.08, 0.0), f(l * 0.08, hw), QtCore.QPointF(0, 0), f"{hw:.0f}",
                 ("s_wall", j), hw, True, title=_tr("Knee wall"), strong=True)
        # Windows, doors, sockets, water; red: not fully on the wall
        plan["outer"] = {t.get("id") for _i, t in wall_items.outside(r)}
        sel = self.dlg.selection
        for j in row:
            f = self.f_wall(L, j)
            _ox, l = L["views"][j]
            # Beam, pillar, pipe in the room in every view: full at the wall,
            # dashed in front of it (user 2026-11-29: only in the floor plan)
            for i, tt in wall_items.all_(r).items():
                for t in tt:
                    if i >= n or t.get("kind") not in wall_items.IN_ROOM_VISIBLE:
                        continue
                    if i == j and wall_items.depth(t)[0] <= 1200.0:
                        continue        # at its own wall: at the bottom as before
                    proj = wall_items.before_wall(r, i, t, j)
                    if proj is None:
                        continue
                    a_, b_, z0, z1, d_min = proj
                    a_, b_ = max(a_, 0.0), min(b_, l)
                    if b_ - a_ < 1.0:
                        continue
                    outl_ = None
                    if wall_items.follows_slope(t) and d_min > 1.0:
                        # follows the slope: as a band under the ceiling (the edge of
                        # the view clips, not the numbers)
                        outl_ = QtGui.QPainterPath()
                        for poly in wall_items.outline_before(r, i, t, j):
                            if len(poly) >= 3:
                                q_ = QtGui.QPainterPath()
                                q_.addPolygon(QtGui.QPolygonF([f(s_, z_) for s_, z_ in poly]))
                                q_.closeSubpath()
                                outl_ = outl_.united(q_)
                    plan["parts_before"].append((QtCore.QRectF(f(a_, z1), f(b_, z0)), i, t, d_min <= 1.0, j, outl_))
            for t in wall_items.at_wall(r, j):
                if wall_items.depth(t)[0] > 1200.0:
                    continue        # stands far into the room: dashed (at the top)
                s0, s1, z0, z1 = wall_items.range_(t, self.dlg.r)
                if wall_items.follows_slope(t):
                    # follows the slope: at the wall as low as the slope there
                    z0, z1 = wall_items.beam_z(r, j, t, only_d=wall_items.depth(t)[0])
                for a_, b_ in wall_items.pieces(r, j, t):
                    plan["parts"].append((QtCore.QRectF(f(a_, z1), f(b_, z0)), j, t))
                if sel and sel[0] == "wall_item" and sel[1] == j and sel[2] == t.get("id"):
                    self._part_dims(plan, f, l, j, t, dim)
        return plan

    def _part_dims(self, plan, f, l, j, t, dim):
        """Dimensions of the selected wall item (D477, D488), since D521 three
        per direction: left | width | right and floor | height | ceiling.
        Two were measured, the third follows (grey). Every number is
        clickable; a typed one counts together with the one typed just before."""
        import wall_items
        r = self.dlg.r
        s0, s1, z0, z1 = wall_items.range_(t, r)
        tid = t.get("id")
        kind = t["kind"]
        sm, zm = (s0 + s1) / 2.0, (z0 + z1) / 2.0
        ber = plan.setdefault("computed", set())

        def key(axis, k):
            sk = ("wt", j, tid, "m", axis, k)
            if k not in wall_items.measured(t, axis):
                ber.add(sk)
            return sk

        # across: distance left and right in the lower part, the size at the top
        edge = kind not in wall_items.MIDDLE
        z_l = (z0 + (z1 - z0) * 0.2) if edge and kind not in ("pipe_horizontal", "skirting") else zm
        w = wall_items.three(r, j, t, "x")
        dim(f(0.0, z_l), f(s0, z_l), QtCore.QPointF(0, 0), f"{w['left']:.0f}",
             key("x", "left"), w["left"], True, side=-1)
        dim(f(s1, z_l), f(l, z_l), QtCore.QPointF(0, 0), f"{w['right']:.0f}",
             key("x", "right"), w["right"], True, side=1)
        if kind != "skirting" or s1 - s0 < l - 1.0:
            dim(f(s0, z1), f(s1, z1), QtCore.QPointF(0, -12), f"{w['width']:.0f}",
                 key("x", "width"), w["width"], True)
        if "z" in wall_items.axes(t):
            # the three heights in one column to the right of the item (user
            # 2026-11-29: with small items floor and ceiling lay on top of each other)
            h = wall_items.three(r, j, t, "z")
            ceiling = z1 + h["ceiling"]
            right_v = QtCore.QPointF(14, 0)
            if wall_items.fixed(t, "z") is None:
                dim(f(s1, 0.0), f(s1, z0), right_v, f"{h['floor']:.0f}",
                     key("z", "floor"), h["floor"], True, share=0.5)
            dim(f(s1, z0), f(s1, z1), right_v, f"{h['height']:.0f}",
                 key("z", "height"), h["height"], True, share=0.5)
            dim(f(s1, z1), f(s1, ceiling), right_v, f"{h['ceiling']:.0f}",
                 key("z", "ceiling"), h["ceiling"], True, share=0.5)
        elif kind == "beam_down":
            hh = z1 - z0
            dim(f(s1, z0), f(s1, z1), QtCore.QPointF(12, 0), f"{hh:.0f}", ("wt", j, tid, "height"), hh, True,
                 share=0.75)

    @staticmethod
    def _row(plan, fm, th, middle, parts, left=False):
        """Text and numbers side by side, centred around middle (left=True: from
        middle to the right)."""
        widths = [fm.horizontalAdvance(t) + (10 if k else 6) for t, k, _w in parts]
        x = middle.x() if left else middle.x() - sum(widths) / 2.0
        for (t, k, w), b in zip(parts, widths):
            rect = QtCore.QRectF(x, middle.y() - th / 2.0, b, th)
            if k is None:
                plan["texts"].append((rect, t))
            else:
                plan["numbers"].append((rect, k, w, t, True))
            x += b

    # ── Drawing ──────────────────────────────────────────────────────────
    def paintEvent(self, _ev):
        p = QtGui.QPainter(self)
        try:
            self._paint(p)
        except (RuntimeError, ReferenceError):
            # File or cabinet already gone (window still open): paint nothing
            pass
        finally:
            p.end()

    def _paint(self, p):
        pal = self.palette()
        p.fillRect(self.rect(), pal.base())
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        plan = self.plan()
        draft = self.dlg.draft
        text = pal.text().color()
        grey = QtGui.QColor(85, 85, 85)
        for path, kind in plan["faces"]:
            p.setPen(QtCore.Qt.NoPen)
            p.setBrush(_SLOPE if kind == "slope" else _ROOM)
            p.drawPath(path)
        sel = self.dlg.selection
        for poly, name, _label, follows in plan["cabinets"]:
            cut = not follows and name in self.dlg.cut
            p.setPen(QtGui.QPen(_KINK, 2) if cut else QtGui.QPen(text, 1))
            if sel == ("cabinet", name):
                p.setPen(QtGui.QPen(pal.highlight().color(), 3))
            p.setBrush(_FOLLOWS if follows else _CABINET)
            p.drawPolygon(poly)
        for a, b, kind in plan["lines"]:
            if kind == "kink":
                st = QtGui.QPen(_KINK, 1.5, QtCore.Qt.DashLine)
            elif kind in ("wall", "ceiling", "floor"):
                st = QtGui.QPen(text, 3 if kind != "floor" else 2)
                if draft:
                    st = QtGui.QPen(grey, 2, QtCore.Qt.DashLine)
            elif kind == "dim":
                st = QtGui.QPen(QtGui.QColor(80, 80, 80), 1)
            elif kind == "dim_s":
                st = QtGui.QPen(_ACCENT, 1.8)
            elif kind == "helper_s":
                st = QtGui.QPen(_ACCENT, 1, QtCore.Qt.DashLine)
            else:
                st = QtGui.QPen(QtGui.QColor(130, 130, 130), 1)
            p.setPen(st)
            p.drawLine(a, b)
        for pa, pb, i in plan["walls"]:
            selected = sel in (("wall", i), ("slope", i))
            if selected:
                color, width = _ACCENT, 6
            else:
                color, width = text, 4
            st = QtGui.QPen(color, width)
            if draft or R.is_open(self.dlg.r, i):
                # open wall (D538): thin dashed
                st = QtGui.QPen(color if selected else grey, 2, QtCore.Qt.DashLine)
            st.setCapStyle(QtCore.Qt.RoundCap)
            p.setPen(st)
            p.drawLine(pa, pb)
        if plan["map"]:
            self._map_paint(p, plan["map"], text)
        # the clicked slope: its profile blue; light under the mouse
        for pf_, k, profile in plan["slopes"]:
            if sel == ("slope", k) and profile:
                p.setPen(QtGui.QPen(_ACCENT, 3))
                p.drawPolyline(QtGui.QPolygonF(profile))
            elif self._over_slope == k:
                bright = QtGui.QColor(_ACCENT)
                bright.setAlpha(90)
                p.setPen(QtCore.Qt.NoPen)
                p.setBrush(bright)
                p.drawPath(pf_)
        self._floor_plan_parts(p)
        for pq, k, _w, _free in plan["corners"]:
            if sel == ("corner", k):
                p.setPen(QtCore.Qt.NoPen)
                p.setBrush(pal.highlight())
                p.drawEllipse(pq, 7, 7)
        f0 = p.font()
        bold = QtGui.QFont(f0)
        bold.setBold(True)
        p.setFont(bold)
        for e in plan["title"]:
            p.setPen(_ACCENT if len(e) > 2 else grey)
            p.drawText(e[0], e[1])
        p.setFont(f0)
        p.setPen(text)
        for rect, t in plan["texts"]:
            p.drawText(rect, QtCore.Qt.AlignCenter, t)
        def numbers_paint(wt):
            for rect, key, _w, t, free in plan["numbers"]:
                if (key[0] == "wt") != wt:
                    continue
                if key == self._field_key:
                    continue        # the field lies on it: the old number away (user 2026-12-07)
                # a number is a small field with a border (visible even in little
                # light); those of the selected slope strong blue
                if key in plan["strong"]:
                    p.setPen(QtGui.QPen(_ACCENT, 1.5))
                    p.setBrush(QtGui.QColor(225, 237, 252))
                else:
                    # dark number on a light field, border = clickable (user
                    # 2026-11-28: blue on grey was hard to read)
                    ber_ = key in plan.get("computed", ())
                    # computed (D521): grey, dashed border, also clickable
                    p.setPen(QtGui.QPen(grey, 1, QtCore.Qt.DashLine) if ber_ else
                             QtGui.QPen(QtGui.QColor(90, 90, 90), 1) if free else QtCore.Qt.NoPen)
                    p.setBrush(pal.base())
                p.drawRoundedRect(rect, 3, 3)
                if key in plan["strong"]:
                    p.setPen(QtGui.QColor(20, 60, 140))
                else:
                    p.setPen(grey if (not free or key in plan.get("computed", ())) else pal.text().color())
                p.drawText(rect, QtCore.Qt.AlignCenter, t)
        numbers_paint(False)
        for rect, _cur, _i, t in plan["buttons"]:
            # Button: dark text, clear frame (user 2026-11-28:
            # light blue on light was hard to read)
            p.setPen(QtGui.QPen(QtGui.QColor(70, 70, 70), 1))
            p.setBrush(pal.button())
            p.drawRoundedRect(rect, 3, 3)
            p.setPen(pal.buttonText().color())
            p.drawText(rect, QtCore.Qt.AlignCenter, t)
        # Windows, doors, sockets above the dimensions of the slopes (D485), the
        # numbers of the selected item on top
        for rect, i, t, at, j, outl_ in plan["parts_before"]:
            chosen = bool(sel and sel[0] == "wall_item" and sel[1] == i and sel[2] == t.get("id"))
            p.save()
            if j in plan["clip"]:
                p.setClipPath(plan["clip"][j])
            if at:
                part_paint(p, t, rect, selected=chosen)
            else:
                color = QtGui.QColor(_color(t))
                p.setPen(QtGui.QPen(_ACCENT if chosen else color.darker(130), 2.5 if chosen else 1.5,
                                    QtCore.Qt.DashLine))
                color.setAlpha(35)
                p.setBrush(color)
                if outl_ is not None and not outl_.isEmpty():
                    p.drawPath(outl_)
                else:
                    p.drawRect(rect)
            p.restore()
        for rect, j, t in plan["parts"]:
            chosen = bool(sel and sel[0] == "wall_item" and sel[1] == j and sel[2] == t.get("id"))
            if t["kind"] in ("pipe_vertical", "pillar", "beam_down") and j in plan["clip"]:
                p.save()
                p.setClipPath(plan["clip"][j])
                part_paint(p, t, rect, selected=chosen)
                p.restore()
            else:
                part_paint(p, t, rect, selected=chosen)
            if t.get("id") in plan["outer"]:
                p.setPen(QtGui.QPen(QtGui.QColor(210, 40, 40), 2.5))
                p.setBrush(QtCore.Qt.NoBrush)
                p.drawRect(rect.adjusted(-2, -2, 2, 2))
        numbers_paint(True)
        self._cut_paint(p)
        self._wall_pull_paint(p)
        if self._hover is not None and self._image_pull is not None:
            self._ghost_paint(p)
        # Image row for placing (D483)
        import wall_items
        for rect, kind in plan["images"]:
            p.setPen(QtGui.QPen(pal.mid().color(), 1))
            p.setBrush(pal.button())
            p.drawRoundedRect(rect, 4, 4)
            t_ = wall_items.new(kind)
            h = rect.height() - 8
            if kind == "door":
                br = QtCore.QRectF(rect.left() + 8, rect.top() + 4, h * 0.55, h)
            elif kind == "window":
                br = QtCore.QRectF(rect.left() + 6, rect.top() + 4, h * 0.85, h)
            else:
                br = QtCore.QRectF(rect.left() + 6, rect.top() + 5, h - 2, h - 2)
            part_paint(p, t_, br)
            p.setPen(pal.buttonText().color())
            p.drawText(rect.adjusted(30, 0, -4, 0), QtCore.Qt.AlignVCenter | QtCore.Qt.AlignLeft,
                       _tr(wall_items.NAMES[kind]))

    def _map_paint(self, p, map_, text):
        rect, room, cabinets, walls, m = map_
        p.setPen(QtGui.QPen(self.palette().mid().color(), 1))
        p.setBrush(self.palette().base())
        p.drawRoundedRect(rect, 4, 4)
        p.setPen(QtCore.Qt.NoPen)
        p.setBrush(_ROOM)
        p.drawPolygon(room)
        p.setBrush(_CABINET)
        for poly in cabinets:
            p.drawPolygon(poly)
        for a, b, i in walls:
            p.setPen(QtGui.QPen(_ACCENT, 5) if i == m else
                     QtGui.QPen(text, 1, QtCore.Qt.DashLine) if R.is_open(self.dlg.r, i) else QtGui.QPen(text, 2))
            p.drawLine(a, b)
        # from where one looks: out of the room at the wall (user 2026-12-16)
        a, b, _i = walls[m]
        e = (a + b) / 2.0 - room.boundingRect().center()
        ld = math.hypot(e.x(), e.y())
        if ld > 20:
            e = e / ld
            q = QtCore.QPointF(-e.y(), e.x())
            tip = (a + b) / 2.0 - e * 8
            start = tip - e * min(28.0, ld - 8)
            p.setPen(QtGui.QPen(_ACCENT, 2))
            p.drawLine(start, tip - e * 4)
            p.setBrush(_ACCENT)
            p.drawPolygon(QtGui.QPolygonF([tip, tip - e * 8 + q * 4.5, tip - e * 8 - q * 4.5]))

    def _floor_plan_parts(self, p):
        """Windows and doors as a piece on the wall, sockets and water as a
        point in the floor plan."""
        import wall_items
        if self.plan()["views"]:
            return          # a wall, not the floor plan
        r = self.dlg.r
        ob = self._location()["ob"]
        for i, parts in wall_items.all_(r).items():
            if i >= R.count(r):
                continue
            for t in parts:
                s0, s1, _z0, _z1 = wall_items.range_(t, self.dlg.r)
                color = _color(t)
                if t["kind"] not in wall_items.OPENINGS + wall_items.POINTS + ("exhaust",):
                    continue        # faces: from plan["parts_plan"]
                if t["kind"] in wall_items.OPENINGS:
                    a = ob(*wall_items.world(r, i, s0)[:2])
                    b = ob(*wall_items.world(r, i, s1)[:2])
                    st = QtGui.QPen(color, 8)
                    st.setCapStyle(QtCore.Qt.FlatCap)
                    p.setPen(st)
                    p.drawLine(a, b)
                else:
                    # on the wall line (user 2026-12-19: inside the room they looked
                    # like something on the floor)
                    m = ob(*wall_items.world(r, i, (s0 + s1) / 2.0, 0.0, 0.0)[:2])
                    p.setPen(QtGui.QPen(QtGui.QColor(60, 60, 60), 1))
                    p.setBrush(color if t["kind"] in ("water", "exhaust") else QtGui.QColor(250, 250, 250))
                    p.drawEllipse(m, 4, 4)
        sel = self.dlg.selection
        for path, i, t in self.plan()["parts_plan"]:
            color = QtGui.QColor(_color(t))
            chosen = bool(sel and sel[0] == "wall_item" and sel[1] == i and sel[2] == t.get("id"))
            p.setPen(QtGui.QPen(_ACCENT if chosen else color, 2.5 if chosen else 1.2,
                                QtCore.Qt.DashLine if t["kind"] == "beam_down" else QtCore.Qt.SolidLine))
            color.setAlpha(80)
            p.setBrush(color)
            p.drawPath(path)

    def _new_part(self, kind, j, t_, z=None, d=None):
        """A new item of the kind at position t_ of wall j, at height z
        (None: as preset), d away from the wall (placed in the floor plan)."""
        import wall_items
        if kind == "pipe":
            # dragged onto a wall (height known): lies horizontally against it,
            # otherwise (floor plan, click) it stands vertically (D489)
            # click on the image: horizontal at the wall (user 2026-11-29)
            kind = "pipe_vertical" if d is not None else "pipe_horizontal"
        t = wall_items.new(kind)
        l = R.wall_length(self.dlg.r, j)

        def round_(v):
            return round(v / 10.0) * 10.0
        if kind == "skirting":
            t["distance"], t["width"] = 0.0, round_(l)
        elif kind in wall_items.MIDDLE:
            t["distance"] = round_(min(max(0.0, t_), l))
        else:
            b = float(t["width"])
            t["distance"] = round_(min(max(0.0, t_ - b / 2.0), max(0.0, l - b)))
        if z is not None:
            if kind in wall_items.POINTS or kind in ("exhaust", "pipe_horizontal"):
                t["height"] = round_(max(0.0, z))
            elif kind in ("box", "radiator"):
                t["bottom"] = round_(max(0.0, z - float(t["height"]) / 2.0))
        if d is not None and "from_wall" in t:
            t["from_wall"] = round_(max(0.0, d))
        if kind == "beam_down":
            # Default: across the room, from wall to wall (user
            # 2026-11-28); along via double click
            t = wall_items.beam_rotate(self.dlg.r, j, t, "across")
        return t

    def _ghost_paint(self, p):
        import wall_items
        j, t_, z = self._hover
        L = self._location()
        if j not in L["views"]:
            return
        t = self._new_part(self._image_pull["kind"], j, t_, z)
        f = self.f_wall(L, j)
        s0, s1, z0, z1 = wall_items.range_(t, self.dlg.r)
        part_paint(p, t, QtCore.QRectF(f(s0, z1), f(s1, z0)), ghost=True)

    # ── Mouse ────────────────────────────────────────────────────────────
    @staticmethod
    def _distance(q, a, b):
        dx, dy = b.x() - a.x(), b.y() - a.y()
        l2 = dx * dx + dy * dy
        t = 0.0 if l2 <= 0 else max(0.0, min(1.0, ((q.x() - a.x()) * dx + (q.y() - a.y()) * dy) / l2))
        return math.hypot(q.x() - (a.x() + t * dx), q.y() - (a.y() + t * dy))

    def hits(self, pos, plan=None):
        """What lies under pos: ("number", key, value, rect) | ("button",
        action, i) | ("wall_item", wall, id) | ("corner", k, angle, free) |
        ("wall", i) | ("cabinet", name) | ("view", wall) | None."""
        plan = plan or self.plan()
        for rect, cur, i, _t in plan["buttons"]:
            if rect.adjusted(-2, -2, 2, 2).contains(pos):
                return ("button", cur, i)
        if plan["map"] and plan["map"][0].contains(pos):
            # the nearest wall on the map, in its middle: back to the floor plan
            a_, i = min((self._distance(pos, a, b), i) for a, b, i in plan["map"][3])
            return ("button", "middle", i) if a_ < 14 else ("button", "zoom", i)
        for rect, kind in plan["images"]:
            if rect.contains(pos):
                return ("image", kind)
        # the items themselves (for dragging), then the numbers of the selected
        # one, then the rest; a small item (pipe in the floor plan) would
        # otherwise lie under its own numbers
        for rect, j, t in reversed(plan["parts"]):
            if rect.contains(pos):
                return ("wall_item", j, t.get("id"))
        for path, j, t in reversed(plan["parts_plan"]):
            if path.contains(pos):
                return ("wall_item", j, t.get("id"), "floor_plan")
        for rect, i, t, _at, _j, _u in reversed(plan["parts_before"]):
            if rect.contains(pos):
                return ("wall_item", i, t.get("id"), "before")
        for rect, key, w, _t, free in plan["numbers"]:
            if free and key[0] == "wt" and rect.adjusted(-2, -2, 2, 2).contains(pos):
                return ("number", key, w, rect)
        for rect, j, t in reversed(plan["parts"]):
            if rect.adjusted(-4, -4, 4, 4).contains(pos):
                return ("wall_item", j, t.get("id"))
        for rect, key, w, _t, free in plan["numbers"]:
            if free and rect.adjusted(-2, -2, 2, 2).contains(pos):
                return ("number", key, w, rect)
        for pq, k, w, free in plan["corners"]:
            if math.hypot(pos.x() - pq.x(), pos.y() - pq.y()) < 10:
                return ("corner", k, w, free)
        for pa, pb, i in plan["walls"]:
            if self._distance(pos, pa, pb) < 9:
                return ("wall", i)
        for rect, i in plan["names"]:
            if rect.contains(pos):
                return ("wall", i)
        for poly, name, _l, _f in reversed(plan["cabinets"]):
            if poly.containsPoint(pos, QtCore.Qt.OddEvenFill):
                return ("cabinet", name)
        for path, k, profile in plan["slopes"]:
            if path.contains(pos):
                return ("slope", k)
            for a_, b_ in zip(profile or [], (profile or [])[1:]):
                if self._distance(pos, a_, b_) < 6:
                    return ("slope", k)
        for rect, j in plan["views"]:
            if rect.contains(pos):
                return ("view", j)
        return None

    def mouseMoveEvent(self, ev):
        pos = QtCore.QPointF(ev.pos())
        if self._pull is not None:
            self._pull_further(pos, done=False)
            return
        if self._wall_pull is not None:
            self._wall_further(pos)
            return
        if self._part_pull is not None:
            self._part_further(pos)
            return
        if self._image_pull is not None:
            d = pos - self._image_pull["start"]
            if math.hypot(d.x(), d.y()) >= 4:
                self._image_pull["moved"] = True
            self._hover = self.on_view(pos) if self._image_pull["moved"] else None
            self.setCursor(QtCore.Qt.ClosedHandCursor)
            self.update()
            return
        if self._cut is not None:
            if self._field is None:
                at = self._cut_on(pos)
                if at is not None:
                    self._cut = {"wall": at[0], "at": at[1]}
                    self.update()
                self.setCursor(QtCore.Qt.CrossCursor if at is not None else QtCore.Qt.ArrowCursor)
            return
        t = self.hits(pos)
        over = t[1] if t and t[0] == "slope" else None
        if over != self._over_slope:
            self._over_slope = over
            self.setToolTip(_tr("Slope: clicking shows its dimensions") if over is not None else "")
            self.update()
        if t and t[0] in ("wall_item", "image"):
            self.setCursor(QtCore.Qt.OpenHandCursor)
        elif t and t[0] == "wall":
            _a, _u, nn = R.wall_normal(self.dlg.r, t[1])
            v = self._location()["ob_vec"](nn[0], nn[1])
            self.setCursor(QtCore.Qt.SizeVerCursor if abs(v.y()) > abs(v.x()) else QtCore.Qt.SizeHorCursor)
        else:
            self.setCursor(QtCore.Qt.PointingHandCursor if t and t[0] != "view" else QtCore.Qt.ArrowCursor)

    def leaveEvent(self, ev):
        self._hover = None
        self.update()
        super().leaveEvent(ev)

    def mouseReleaseEvent(self, ev):
        pos = QtCore.QPointF(ev.pos())
        if self._pull is not None:
            self._pull_further(pos, done=True)
            self._pull = None
        if self._wall_pull is not None:
            self._wall_done()
        if self._image_pull is not None:
            import wall_items
            bz, self._image_pull = self._image_pull, None
            self._hover = None
            j = int(self.dlg.middle) % R.count(self.dlg.r)
            place = None
            if bz["moved"]:
                a = self.on_view(pos)
                g_ = None if a is not None else self.on_floor_plan(pos)
                if a is not None:
                    place = (a[0], self._new_part(bz["kind"], *a))
                elif g_ is not None:
                    # in the floor plan: at the nearest wall, as far away as dropped
                    place = (g_[0], self._new_part(bz["kind"], g_[0], g_[1], None, g_[2]))
            else:
                # only clicked: at the middle of the wall shown or chosen last
                # (D483, user 2026-11-29: not in the middle of the room)
                d = None if self.dlg.zoom or bz["kind"] != "pipe" else \
                    float(wall_items.new("pipe_vertical").get("from_wall", 0) or 0)
                place = (j, self._new_part(bz["kind"], j, R.wall_length(self.dlg.r, j) / 2.0, None, d))
            if place is not None:
                self.dlg.wall_item_extra(*place)
            else:
                self.update()
        # an item only clicked: selected, the values are on the right (D493)
        self._part_pull = None

    # ── Drag a cabinet along the wall in the floor plan (4c) ─────────────
    def _pull_start(self, name, pos):
        k = self.dlg.cabinet(name)
        L = self._location()
        if k is None or not L["plan_rect"].contains(pos):
            return      # only in the floor plan
        wall = self.dlg.wall_from(k)
        if wall is None:
            return
        _a, u, _n = R.wall_normal(self.dlg.r, wall)
        self._pull = {"name": name, "start": pos, "distance": float(k.RoomDistance),
                     "u": L["ob_vec"](u[0], u[1]), "s": L["sp"],
                     "right": bool(getattr(k, "RoomFromRight", False)), "moved": False}

    def _pull_further(self, pos, done):
        z = self._pull
        d = pos - z["start"]
        mm = (d.x() * z["u"].x() + d.y() * z["u"].y()) / max(z["s"], 1e-9)
        if abs(mm) * z["s"] < 3 and not z["moved"]:
            return
        z["moved"] = True
        new = z["distance"] + (-mm if z["right"] else mm)
        new = max(0.0, round(new / 10.0) * 10.0)
        self.dlg.space_change(z["name"], distance=new, new_build=done)

    # ── Drag a wall into the room or outwards (user 2026-12-16) ──────────
    def _wall_start(self, i, pos):
        _a, _u, nn = R.wall_normal(self.dlg.r, i)
        L = self._location()
        self._wall_pull = {"wall": i, "start": pos, "n": L["ob_vec"](-nn[0], -nn[1]), "s": L["sp"],
                           "depth": 0.0, "room": None, "moved": False, "pos": pos}

    def _wall_further(self, pos):
        z = self._wall_pull
        d = pos - z["start"]
        if not z["moved"]:
            if math.hypot(d.x(), d.y()) < 5:
                return
            z["moved"] = True
            self.dlg.wall_bar.hide()
        depth = round((d.x() * z["n"].x() + d.y() * z["n"].y()) / z["s"] / 10.0) * 10.0
        # level with the next wall but one: stop there, a niche goes back flat
        depth = next((v for v in R.offset_level(self.dlg.r, z["wall"]) if abs(v - depth) * z["s"] < 6), depth)
        z.update(depth=depth, pos=pos)
        z["room"] = R.wall_offset(self.dlg.r, z["wall"], depth)[0] if abs(depth) >= 0.5 else None
        self.update()

    def _wall_done(self):
        z, self._wall_pull = self._wall_pull, None
        if not z["moved"]:
            return
        if z["room"] is not None:
            self.dlg.offset(z["wall"], z["depth"])
        self.place_bar()
        self.update()

    def _wall_pull_paint(self, p):
        z = self._wall_pull
        if z is None or not z["moved"]:
            return
        wrong = z["room"] is not None and bool(R.error(z["room"]))
        color = _WRONG if wrong else _ACCENT
        if z["room"] is not None:
            ob = self._location()["ob"]
            p.setPen(QtGui.QPen(color, 3, QtCore.Qt.DashLine))
            p.setBrush(QtCore.Qt.NoBrush)
            p.drawPolygon(QtGui.QPolygonF([ob(*q) for q in R.corners(z["room"])]))
        t = (_tr("{0} mm outwards") if z["depth"] > 0 else _tr("{0} mm inwards")).format(f"{abs(z['depth']):.0f}")
        w, h = self.fontMetrics().horizontalAdvance(t) + 14, self._location()["th"] + 4
        x = max(0.0, min(z["pos"].x() + 16, self.width() - w))
        rect = QtCore.QRectF(x, max(0.0, z["pos"].y() - h - 6), w, h)
        p.setPen(QtGui.QPen(color, 1.5))
        p.setBrush(self.palette().base())
        p.drawRoundedRect(rect, 3, 3)
        p.setPen(color.darker(130))
        p.drawText(rect, QtCore.Qt.AlignCenter, t)

    def place_bar(self):
        """The buttons of the selected wall or corner next to it, where they cover
        neither a number nor a wall."""
        bar = getattr(self.dlg, "wall_bar", None)
        if bar is None:
            return
        sel = self.dlg.selection
        wall = self.dlg.wall_selected()
        if self.dlg.zoom or self.cutting() or (wall is None and not (sel and sel[0] == "corner")):
            bar.hide()
            return
        L = self._location()
        plan = self.plan()
        if wall is not None:
            pa, pb, _i = plan["walls"][wall]
            _a, _u, nn = R.wall_normal(self.dlg.r, wall)
            e = L["ob_vec"](-nn[0], -nn[1])
            m = (pa + pb) / 2.0
            bar.for_wall(abs(e.x()) > abs(e.y()), R.is_open(self.dlg.r, wall))
        else:
            m = plan["corners"][sel[1]][0]
            d = m - QtCore.QPointF(self.width() / 2.0, self.height() / 2.0)
            e = d / max(math.hypot(d.x(), d.y()), 1e-9)
            bar.for_corner(R.count(self.dlg.r) > 3)
        w, h = float(bar.width()), float(bar.height())
        taken = [q[0] for q in plan["numbers"]] + [q[0] for q in plan["texts"]] + [q[0] for q in plan["images"]]
        taken += [QtCore.QRectF(a, b).normalized().adjusted(-5, -5, 5, 5) for a, b, _i in plan["walls"]]
        first = None
        for sign in (1.0, -1.0):
            for extra in range(0, 200, 8):
                c = m + e * sign * (10.0 + extra + abs(e.x()) * w / 2.0 + abs(e.y()) * h / 2.0)
                rect = QtCore.QRectF(max(2.0, min(c.x() - w / 2.0, self.width() - w - 2.0)),
                                     max(2.0, min(c.y() - h / 2.0, self.height() - h - 2.0)), w, h)
                first = first or rect
                if not any(rect.intersects(t) for t in taken):
                    break
            else:
                continue
            break
        else:
            rect = first
        bar.move(rect.topLeft().toPoint())
        bar.show()
        bar.raise_()

    # ── Drag a wall item (D477) ──────────────────────────────────────────
    def _part_start(self, j, tid, pos, floor_plan=False):
        t = self.dlg.wall_item(j, tid)
        if t is None:
            return
        L = self._location()
        self._part_pull = {"j": j, "id": tid, "start": pos, "t": dict(t), "s": L["s"], "moved": False,
                          "floor_plan": floor_plan}
        if floor_plan:
            _a, u, n_ = R.wall_normal(self.dlg.r, j)
            self._part_pull.update(s=L["sp"], u=L["ob_vec"](u[0], u[1]), n=L["ob_vec"](n_[0], n_[1]))

    def _part_further(self, pos):
        import wall_items
        z = self._part_pull
        d = pos - z["start"]
        if not z["moved"] and math.hypot(d.x(), d.y()) < 4:
            return
        z["moved"] = True
        t0 = z["t"]

        def new(field, delta):
            return max(0.0, round((float(t0.get(field, 0) or 0) + delta) / 10.0) * 10.0)
        if z["floor_plan"]:
            # in the floor plan: along the wall and away from it; a skewed
            # beam moves as a whole (D496)
            ds = (d.x() * z["u"].x() + d.y() * z["u"].y()) / z["s"]
            dd = (d.x() * z["n"].x() + d.y() * z["n"].y()) / z["s"]
            values = {"distance": new("distance", ds)}
            if t0.get("distance2") is not None:
                values["distance2"] = round((float(t0["distance2"]) + ds) / 10.0) * 10.0
            if "from_wall" in t0:
                values["from_wall"] = new("from_wall", dd)
            self.dlg.wall_item_change(z["j"], z["id"], **values)
            return
        ds, dz = d.x() / z["s"], -d.y() / z["s"]
        values = {"distance": new("distance", ds)}
        if t0.get("distance2") is not None:
            values["distance2"] = round((float(t0["distance2"]) + ds) / 10.0) * 10.0
        if t0["kind"] == "window":
            values["sill"] = new("sill", dz)
        elif t0["kind"] in wall_items.POINTS or t0["kind"] in ("exhaust", "pipe_horizontal"):
            values["height"] = new("height", dz)
        elif t0["kind"] in ("box", "radiator"):
            values["bottom"] = new("bottom", dz)
        self.dlg.wall_item_change(z["j"], z["id"], **values)

    def mousePressEvent(self, ev):
        if ev.button() != QtCore.Qt.LeftButton:
            return
        self._cut_done = False
        pos = QtCore.QPointF(ev.pos())
        # an open number field: the number is taken and the click counts too (user
        # 2026-12-15: everything needed two clicks). What was clicked is what the
        # user saw before the new number moved the drawing
        if self._field is not None:
            self._before = (self._field_key, self.plan())
            self._field._end(True)
        before, self._before = self._before, None
        if before and before[0][0] == "cut":
            return          # the wall is split, this click only ended the field
        if self._cut is not None:
            at = self._cut_on(pos)
            if at is not None:
                self._cut_done = True       # a double click must not open the large plan
                self.dlg.split_at(*at)
                return
            if self._location()["plan_rect"].contains(pos):
                return      # too far from a wall: keep asking
            self.dlg.split_cancel()
        t = self.hits(pos, before[1] if before else None)
        if self.dlg.zoom and not isinstance(self, WallPreview):
            # the wall view is only to look at (user 2026-12-20)
            if not t:
                self.dlg.zoom_toggle()
            elif t[0] == "button" and t[1] == "middle":
                self.dlg.show_large(t[2])
            elif t[0] == "button" and t[1] == "zoom":
                self.dlg.zoom_toggle()
            return
        if t and t[0] == "number" and before:
            t = next((("number", e[1], e[2], e[0]) for e in self.plan()["numbers"] if e[1] == t[1] and e[4]), None)
            if t is None:
                return
        if not t:
            # clicked beside the wall: back to the floor plan (user 2026-11-29)
            if self.dlg.zoom:
                self.dlg.zoom_toggle()
                return
            self.dlg.select(None)
            return
        if t[0] == "number":
            if t[1][0] == "s_incline" and self.dlg.selection != ("slope", t[1][1]):
                self.dlg.select(("slope", t[1][1]))
            self._edit(t[1], t[2], t[3])
        elif t[0] == "button":
            if t[1] == "middle":
                self.dlg.show_large(t[2])
            elif t[1] == "zoom":
                self.dlg.zoom_toggle()
            else:
                self.dlg.button(t[1], t[2])
        elif t[0] == "image":
            self._image_pull = {"kind": t[1], "start": pos, "moved": False}
        elif t[0] == "wall_item":
            self.dlg.select(t)
            # dashed in front of another wall: only select, dragging happens
            # at its own wall or in the floor plan
            if len(t) < 4 or t[3] != "before":
                self._part_start(t[1], t[2], pos, floor_plan=len(t) > 3)
        elif t[0] == "cabinet":
            self.dlg.select(t)
            self._pull_start(t[1], pos)
        elif t[0] == "corner":
            self.dlg.select(t)
            if t[3]:
                pq = next(e[0] for e in self.plan()["corners"] if e[1] == t[1])
                self._edit(("angle", t[1]), t[2], QtCore.QRectF(pq.x() - 20, pq.y() - 10, 40, 20))
        elif t[0] == "wall":
            # in the floor plan: select it, or drag it
            self.dlg.select(t)
            if self.dlg.selection == ("wall", t[1]):
                self._wall_start(t[1], pos)
        elif t[0] == "slope":
            self.dlg.select(t)
        else:
            # beside the items on the wall: the wall itself
            self.dlg.selection = None       # a selected cabinet stays where it is
            self.dlg.select(("wall", t[1]))

    def mouseDoubleClickEvent(self, ev):
        if self._cut is not None or self._cut_done:
            return
        pos = QtCore.QPointF(ev.pos())
        t = self.hits(pos)
        self._part_pull = self._wall_pull = self._pull = None
        if self.dlg.zoom:
            if t and t[0] == "view":
                self.dlg.zoom_toggle()
        elif t and t[0] in ("wall", "slope"):
            self.dlg.show_large(t[1])
        elif t and t[0] == "cabinet":
            # its wall large
            wall = self.dlg.wall_from(self.dlg.cabinet(t[1]))
            if wall is not None:
                self.dlg.show_large(wall)

    # ── Split a wall (user 2026-12-15): point at the place or type the length ──
    def cut_start(self, wall=None):
        """Asks for the new corner. wall: shown there first, in its middle."""
        l = R.wall_length(self.dlg.r, wall) if wall is not None else 0.0
        self._cut = {"wall": wall, "at": l / 2.0} if l >= 2 * R.MIN_WALL else {"wall": None, "at": None}
        self.setFocus()
        self.update()

    def cutting(self):
        return self._cut is not None

    def _cut_on(self, pos):
        """(wall, mm from its left corner) for the mouse in the floor plan, None
        away from the walls. Whole cm from the nearer corner."""
        L = self._location()
        if not L["plan_rect"].contains(pos):
            return None
        best = None
        for pa, pb, i in self.plan()["walls"]:
            a = self._distance(pos, pa, pb)
            if a < 40 and R.wall_length(self.dlg.r, i) >= 2 * R.MIN_WALL and (best is None or a < best[0]):
                best = (a, i)
        if best is None:
            return None
        i = best[1]
        l = R.wall_length(self.dlg.r, i)
        t = R.on_wall_from(self.dlg.r, i, *L["ob_inv"](pos))[0]
        t = round(t / 10.0) * 10.0 if t <= l / 2.0 else l - round((l - t) / 10.0) * 10.0
        return i, max(R.MIN_WALL, min(l - R.MIN_WALL, t))

    def _cut_dims(self):
        """[(rect, length, nearer corner?, from the right?)] and the new corner."""
        i, at = self._cut["wall"], self._cut["at"]
        L = self._location()
        a, b = R.walls(self.dlg.r)[i]
        l = R.wall_length(self.dlg.r, i)
        _a, u, nn = R.wall_normal(self.dlg.r, i)
        inner = L["ob_vec"](nn[0], nn[1])
        fm, th = self.fontMetrics(), L["th"]
        q = L["ob"](a[0] + u[0] * at, a[1] + u[1] * at)
        out = []
        for end, v, right in ((L["ob"](*a), at, False), (L["ob"](*b), l - at, True)):
            w = fm.horizontalAdvance(f"{v:.0f}") + 12
            c = (q + end) / 2.0 + inner * (th / 2.0 + 10 + abs(inner.x()) * w / 2.0)
            out.append((QtCore.QRectF(c.x() - w / 2.0, c.y() - th / 2.0, w, th), v,
                        right == (at > l / 2.0), right))
        return out, q

    def _cut_paint(self, p):
        if self._cut is None or self._cut["wall"] is None or self.dlg.zoom:
            return
        dims, q = self._cut_dims()
        p.setPen(QtGui.QPen(QtGui.QColor(255, 255, 255), 2))
        p.setBrush(_ACCENT)
        p.drawEllipse(q, 8, 8)
        for rect, v, near, _right in dims:
            p.setPen(QtGui.QPen(_ACCENT if near else QtGui.QColor(90, 90, 90), 1.5))
            p.setBrush(QtGui.QColor(225, 237, 252) if near else self.palette().base())
            p.drawRoundedRect(rect, 3, 3)
            p.setPen(QtGui.QColor(20, 60, 140) if near else self.palette().text().color())
            p.drawText(rect, QtCore.Qt.AlignCenter, f"{v:.0f}")

    def _cut_key(self, ev):
        """Digit: type the length from the nearer corner; Enter: split here; Esc."""
        k = ev.key()
        if k == QtCore.Qt.Key_Escape:
            self.dlg.split_cancel()
        elif self._cut["wall"] is None:
            return False
        elif k in (QtCore.Qt.Key_Return, QtCore.Qt.Key_Enter):
            self.dlg.split_at(self._cut["wall"], self._cut["at"])
        elif ev.text().isdigit():
            rect, v, _near, right = next(e for e in self._cut_dims()[0] if e[2])
            self._edit(("cut", self._cut["wall"], right), v, rect)
            self._field.setText(ev.text())
        else:
            return False
        return True

    def event(self, ev):
        # while splitting, digits, Enter and Esc belong to the drawing, not to
        # the FreeCAD shortcuts
        if ev.type() == QtCore.QEvent.ShortcutOverride and self._cut is not None and (
                ev.text().isdigit() or ev.key() in _Field._KEYS):
            ev.accept()
            return True
        return super().event(ev)

    def keyPressEvent(self, ev):
        if self._cut is not None and self._cut_key(ev):
            return
        k = ev.key()
        sel = self.dlg.selection
        if k in (QtCore.Qt.Key_Delete, QtCore.Qt.Key_Backspace) and sel and sel[0] == "wall_item":
            self.dlg.wall_item_away(sel[1], sel[2])
            return
        if k == QtCore.Qt.Key_Escape and self.dlg.zoom:
            self.dlg.zoom_toggle()
            return
        super().keyPressEvent(ev)

    def _edit(self, key, value, rect):
        if self._field is not None:
            return
        field = _Field(self)
        field.setObjectName("room_field")
        field.setAutoFillBackground(True)
        self._field = field
        self._field_key = key
        self.update()
        b = max(64.0, rect.width() + 8)
        r = QtCore.QRectF(rect.center().x() - b / 2.0, rect.center().y() - 12, b, 24)
        r.moveLeft(max(0.0, min(r.left(), self.width() - r.width())))
        r.moveTop(max(0.0, min(r.top(), self.height() - r.height())))
        field.setGeometry(r.toRect())
        field.setText(f"{value:g}")
        field.selectAll()

        def end(ok):
            text = field.text().strip()
            # the mouse press that takes the focus away comes to us right after
            if self._before is None and QtWidgets.QApplication.mouseButtons() != QtCore.Qt.NoButton:
                self._before = (key, self.plan())
                QtCore.QTimer.singleShot(0, self._before_away)
            self._field = None
            self._field_key = None
            self.update()
            field.hide()
            field.deleteLater()
            if ok and text:
                self.dlg.set_(key, text)
        field.done.connect(end)
        field.show()
        field.setFocus()

    def _before_away(self):
        self._before = None

    def field(self):
        return self._field


class WallPreview(RoomDrawing):
    """The selected wall with its cabinets from the front, small beside the floor
    plan (user 2026-12-16: "that is what I would naturally see"). Only to look
    at; a click shows the wall large."""

    def __init__(self, dlg):
        super().__init__(dlg)
        self.setObjectName("room_wall_preview")
        self.setMinimumSize(200, 130)
        self.setMaximumHeight(260)
        self.setMouseTracking(False)
        self.setFocusPolicy(QtCore.Qt.NoFocus)
        self.setCursor(QtCore.Qt.PointingHandCursor)
        self.setToolTip(_tr("Click: this wall large"))

    def row(self):
        return [int(self.dlg.middle) % R.count(self.dlg.r)]

    def _location(self):
        r, row = self.dlg.r, self.row()
        l = R.wall_length(r, row[0])
        H = max([float(r["ceiling_height"])] + [self.dlg.z_top(k) for k in self.dlg.cabinets])
        W, Hh = self.width() - 12.0, self.height() - 12.0
        s = max(min(W / l, Hh / max(H, 1.0)), 0.001)
        return {"s": s, "sp": s, "th": self.fontMetrics().height() + 4, "images": [], "row": row,
                "views": {row[0]: (6.0 + (W - l * s) / 2.0, l)}, "floor": 6.0 + (Hh + H * s) / 2.0, "H": H,
                "zoom": True, "plan_rect": QtCore.QRectF(), "map": None}

    def _plan_new(self):
        plan = super()._plan_new()
        for name in ("numbers", "buttons", "texts", "title"):
            plan[name] = []
        plan["lines"] = [e for e in plan["lines"] if e[2] in ("floor", "wall", "ceiling")]
        return plan

    def place_bar(self):
        pass            # the buttons belong to the floor plan

    def mousePressEvent(self, ev):
        if ev.button() == QtCore.Qt.LeftButton:
            self.dlg.show_large(self.dlg.middle)

    def mouseMoveEvent(self, ev):
        pass

    def mouseReleaseEvent(self, ev):
        pass

    def mouseDoubleClickEvent(self, ev):
        pass


# Values per kind for the fields on the right (D477, D493)
FIELDS = {
        "window": (("distance", _tr("Distance")), ("width", _tr("Width")), ("height", _tr("Height")),
                    ("sill", _tr("Sill")), ("reveal", _tr("Reveal")), ("window_sill", _tr("Window sill"))),
        "door": (("distance", _tr("Distance")), ("width", _tr("Width")), ("height", _tr("Height"))),
        "socket": (("distance", _tr("Distance centre")), ("height", _tr("Height centre"))),
        "switch": (("distance", _tr("Distance centre")), ("height", _tr("Height centre"))),
        "water": (("distance", _tr("Distance centre")), ("height", _tr("Height centre"))),
        "box": (("distance", _tr("Distance")), ("width", _tr("Width")), ("height", _tr("Height")), ("bottom", _tr("Bottom edge")),
                   ("depth", _tr("Depth"))),
        "radiator": (("distance", _tr("Distance")), ("width", _tr("Width")), ("height", _tr("Height")),
                        ("bottom", _tr("Bottom edge")), ("depth", _tr("Depth"))),
        "exhaust": (("distance", _tr("Distance centre")), ("height", _tr("Height centre")), ("diameter", _tr("Diameter"))),
        "skirting": (("distance", _tr("Distance")), ("width", _tr("Length")), ("height", _tr("Height")), ("depth", _tr("Depth"))),
        "pipe_horizontal": (("distance", _tr("Distance")), ("width", _tr("Length")), ("height", _tr("Height centre")),
                            ("from_wall", _tr("From the wall")), ("diameter", _tr("Diameter"))),
        "drain": (("distance", _tr("Distance centre")), ("from_wall", _tr("From the wall (centre)")),
                    ("diameter", _tr("Diameter")), ("height", _tr("Sticks up"))),
        "pipe_vertical": (("distance", _tr("Distance centre")), ("from_wall", _tr("From the wall (centre)")),
                           ("diameter", _tr("Diameter"))),
        "pillar": (("distance", _tr("Distance")), ("width", _tr("Width")), ("from_wall", _tr("From the wall")),
                    ("depth", _tr("Depth"))),
        "beam_down": (("distance", _tr("Distance")), ("distance2", _tr("Distance opposite")),
                     ("width", _tr("Along the wall")), ("from_wall", _tr("From the wall")),
                     ("depth", _tr("Into the room")), ("height", _tr("Hangs down"))),
        "step": (("distance", _tr("Distance")), ("width", _tr("Along the wall")), ("from_wall", _tr("From the wall")),
                  ("depth", _tr("Into the room")), ("height", _tr("Height (minus: lower)"))),
    }
TIPS = {"distance": _tr("From the left corner of the wall, seen from the room."),
         "distance2": _tr("On the opposite wall, measured from the same side. Unlike the distance: the beam runs "
                          "at an angle."),
         "depth": _tr("This far it stands out from the wall into the room."),
         "from_wall": _tr("Distance from the wall into the room."),
         "reveal": _tr("Depth of the window niche in the wall."),
         "window_sill": _tr("How far the window sill reaches into the room. 0 = none."),
         "sill": _tr("Height of the bottom edge of the window above the floor.")}


def _choice(t):
    """Choice fields per kind: [(key, text, ((value, text), ...))]."""
    kind = t["kind"]
    if kind == "door":
        return [("hinge_side", _tr("Hinges"), (("left", _tr("left")), ("right", _tr("right")))),
                ("opens", _tr("Opens"), (("in", _tr("inwards")), ("out", _tr("outwards"))))]
    if kind == "water":
        return [("water", _tr("Kind"), (("supply", _tr("Supply")), ("outflow", _tr("Outflow"))))]
    if kind == "beam_down":
        return [("direction", _tr("Direction"), (("across", _tr("across the wall")), ("along", _tr("along the wall")))),
                ("top", _tr("Top"), (("ceiling", _tr("at the ceiling")), ("slope", _tr("follows the slope")),
                                  ("slope_only", _tr("only under the slope"))))]
    if kind in ("pipe_vertical", "pipe_horizontal"):
        return [("direction", _tr("Direction"), (("vertical", _tr("vertical")), ("horizontal", _tr("horizontal"))))]
    if kind == "step":
        # the step is part of the floor (user 2026-12-20)
        return [("heights", _tr("Heights on the wall"), (("step", _tr("from the step")),
                                                       ("floor", _tr("from the main floor")))),
                ("ceiling", _tr("Ceiling"), (("stays", _tr("stays")), ("follows", _tr("goes along"))))]
    return []


class PartFields(QtWidgets.QFrame):
    """To the right of the drawing, always there (D493): the values of the
    selected item, repeat, delete. Without a selection a note.
    Every change applies immediately (dlg.wall_item_values)."""

    def __init__(self, dlg):
        super().__init__()
        self.dlg = dlg
        self.setObjectName("room_part_fields")
        self.setFrameShape(QtWidgets.QFrame.StyledPanel)
        self._lay = QtWidgets.QVBoxLayout(self)
        self._lay.setContentsMargins(10, 10, 10, 10)
        self._content = None
        self._what = None          # (wall, id, kind) of the shown fields
        self._fields = {}
        # take over a typed number after a short pause (user
        # 2026-11-29: only a click into another field took it over)
        self._is_open = {}
        self._tick = QtCore.QTimer(self)
        self._tick.setSingleShot(True)
        self._tick.setInterval(500)
        self._tick.timeout.connect(self._now)
        self.show(None, None)

    def show(self, j, t):
        """Fields for item t on wall j (None: note). The same item:
        only update the numbers (not the field being typed in)."""
        what = None if t is None else (j, t.get("id"), t.get("kind"))
        if what is not None and what == self._what:
            self._follow(t)
            return
        if what is None and self._what is None and self._content is not None:
            return          # the note is already there
        # other item: what was typed for the old one is already taken over (focus gone)
        self._tick.stop()
        self._is_open = {}
        self._what = what
        if self._content is not None:
            # detach right away: findChild would still see the old fields otherwise
            self._content.hide()
            self._content.setParent(None)
            self._content.deleteLater()
        self._content = QtWidgets.QWidget()
        vb = QtWidgets.QVBoxLayout(self._content)
        vb.setContentsMargins(0, 0, 0, 0)
        self._fields = {}
        self._lay.addWidget(self._content)
        if t is None:
            forth = QtWidgets.QLabel(_tr("Click a wall or an item: its values are shown here.\n\nWindows, doors, "
                                         "sockets, pillars, drains ...: \"In 3D\" at the bottom right of the "
                                         "floor plan."))
            forth.setObjectName("room_part_note")
            forth.setWordWrap(True)
            vb.addWidget(forth)
            vb.addStretch(1)
            self._content.show()
            return
        import wall_items
        from widgets import MmSpinBox as _SpinBox
        title = QtWidgets.QLabel(_tr("{0} on wall {1}").format(_tr(wall_items.text(t)),
                                                               R.wall_name(self.dlg.r, j, _tr)))
        title.setObjectName("room_part_title")
        title.setWordWrap(True)
        f_ = title.font()
        f_.setBold(True)
        title.setFont(f_)
        vb.addWidget(title)
        form = QtWidgets.QFormLayout()
        form.setContentsMargins(0, 6, 0, 0)
        # measured sides (D521): three fields per direction, one follows (grey)
        replaced = self._sides_fields(form, j, t)
        for key, text in FIELDS[t["kind"]]:
            if key in replaced:
                continue
            if key == "distance2" and t.get("direction", "across") != "across":
                continue        # only across can be skewed
            sb = _SpinBox()
            sb.setObjectName(f"wall_item_{key}")
            sb.setRange(-2000 if (t["kind"] == "step" and key == "height") else 0, 20000)
            sb.setSuffix(" mm")
            sb.setValue(int(round(self._value(t, key))))
            if key in TIPS:
                sb.setToolTip(_tr(TIPS[key]))
            sb.editingFinished.connect(lambda k=key, w=sb: self._new({k: float(w.value())}))
            sb.valueChanged.connect(lambda v, k=key: self._later(k, float(v)))
            lbl = QtWidgets.QLabel(_tr(text))
            lbl.setWordWrap(True)
            form.addRow(lbl, sb)
            self._fields[key] = sb
        tw = dict(t)
        if t["kind"] in ("pipe_vertical", "pipe_horizontal"):
            tw["direction"] = "vertical" if t["kind"] == "pipe_vertical" else "horizontal"
        for key, text, options in _choice(t):
            cb = QtWidgets.QComboBox()
            cb.setObjectName(f"wall_item_{key}")
            for value, tx in options:
                cb.addItem(_tr(tx), value)
            cb.setCurrentIndex(max(0, cb.findData(tw.get(key))))
            cb.currentIndexChanged.connect(lambda _i, k=key, w=cb: self._new({k: w.currentData()}))
            form.addRow(_tr(text), cb)
            self._fields[key] = cb
        vb.addLayout(form)
        if t["kind"] in wall_items.REPEATABLE:
            vb.addSpacing(8)
            vb.addWidget(self._repeat_block(t))
        vb.addSpacing(8)
        away = QtWidgets.QPushButton(_tr("Delete"))
        away.setObjectName("wall_item_delete")
        away.setAutoDefault(False)
        away.clicked.connect(lambda: self.dlg.wall_item_away(j, t.get("id")))
        # back: nothing selected any more, the floor plan (user 2026-11-29: only
        # Delete was there, the way back was searched for at the bottom)
        done = QtWidgets.QPushButton(_tr("Done"))
        done.setObjectName("wall_item_done")
        done.setAutoDefault(False)
        done.setToolTip(_tr("Clear the selection, back to the floor plan."))
        done.clicked.connect(self._done)
        hb = QtWidgets.QHBoxLayout()
        hb.addWidget(away)
        hb.addStretch(1)
        hb.addWidget(done)
        vb.addLayout(hb)
        vb.addStretch(1)
        # only show now: what is added afterwards, Qt only shows later
        self._content.show()

    _SIDES_TEXT = {"x": (_tr("Across"), (("left", _tr("Left")), ("width", _tr("Width")), ("right", _tr("Right")))),
                    "z": (_tr("Up"), (("floor", _tr("Floor")), ("height", _tr("Height")), ("ceiling", _tr("Ceiling"))))}

    def _sides_fields(self, form, j, t):
        """One row with three numbers per direction (D521, D525). Two were
        measured; the third follows and is grey. Typed values are taken over
        when leaving the field (no warning in the middle of typing). -> the
        fields from FIELDS that this replaces."""
        import wall_items
        from widgets import MmSpinBox as _SpinBox
        kind = t["kind"]
        replaced = {"distance", wall_items._X_SIZE.get(kind, "width")}
        for axis in wall_items.axes(t):
            if axis == "z":
                bottom, size, _f = wall_items._Z[kind]
                replaced |= {size, bottom or "height"}
            title, key = self._SIDES_TEXT[axis]
            values = wall_items.three(self.dlg.r, j, t, axis)
            row = QtWidgets.QWidget()
            gl = QtWidgets.QGridLayout(row)
            gl.setContentsMargins(0, 0, 0, 0)
            gl.setHorizontalSpacing(4)
            gl.setVerticalSpacing(0)
            fixed = wall_items.fixed(t, axis)
            sp = 0
            for k, tx in key:
                if fixed and k == fixed[0]:
                    continue
                lbl = QtWidgets.QLabel(_tr(tx))
                lbl.setStyleSheet("font-size: small;")
                sb = _SpinBox()
                sb.setObjectName(f"wall_item_m_{axis}_{k}")
                sb.setRange(-2000, 20000)
                sb.setValue(int(round(values[k])))
                sb.setButtonSymbols(QtWidgets.QAbstractSpinBox.NoButtons)
                sb.setToolTip(_tr("Two of the three values count, the third follows (grey). What you type "
                                  "counts with the one typed last before it."
                                  ))
                sb.editingFinished.connect(lambda a=axis, k_=k, w=sb: self._side(a, k_, float(w.value())))
                gl.addWidget(lbl, 0, sp)
                gl.addWidget(sb, 1, sp)
                self._fields[("m", axis, k)] = sb
                sp += 1
            form.addRow(_tr(title), row)
        self._sides_colors(t)
        return replaced

    def _sides_colors(self, t):
        import wall_items
        for key, w in self._fields.items():
            if isinstance(key, tuple) and key[0] == "m":
                ber = key[2] not in wall_items.measured(t, key[1])
                w.setStyleSheet("color: gray; font-style: italic;" if ber else "")

    def _side(self, axis, k, v):
        if self._what is None:
            return
        j, tid, _kind = self._what
        t = self.dlg.wall_item(j, tid)
        if t is None:
            return
        import wall_items
        if abs(wall_items.three(self.dlg.r, j, t, axis)[k] - v) < 0.5:
            return          # only the focus changed, nothing typed
        self.dlg.set_(("wt", j, tid, "m", axis, k), str(v))

    def _repeat_block(self, t):
        """Row (D494): collapsed behind "Reihe ▸"; count and distance
        middle to middle; the button says how many there will be (user
        2026-11-29: "Anlegen" read as if for the one item). Every new
        item can be changed on its own afterwards."""
        from widgets import MmSpinBox as _SpinBox
        import wall_items
        outer = QtWidgets.QWidget()
        vb = QtWidgets.QVBoxLayout(outer)
        vb.setContentsMargins(0, 0, 0, 0)
        on = QtWidgets.QToolButton()
        on.setObjectName("room_row_on")
        on.setCheckable(True)
        on.setText(_tr("Row ▸"))
        on.setToolButtonStyle(QtCore.Qt.ToolButtonTextOnly)
        on.setToolTip(_tr("Create several of them in a row, e.g. beams."))
        vb.addWidget(on)
        box = QtWidgets.QFrame()
        box.setObjectName("room_repeat")
        box.setFrameShape(QtWidgets.QFrame.StyledPanel)
        form = QtWidgets.QFormLayout(box)
        n = _SpinBox()
        n.setObjectName("repeat_count")
        n.setRange(2, 50)
        n.setValue(3)
        n.setToolTip(_tr("How many there are in total, this one counted."))
        start = _SpinBox()
        start.setObjectName("repeat_distance")
        start.setRange(10, 20000)
        start.setSuffix(" mm")
        s0, s1, _z0, _z1 = wall_items.range_(t, self.dlg.r)
        start.setValue(int(round(max(s1 - s0, 50.0) + 500)))
        start.setToolTip(_tr("From centre to centre, to the right."))
        form.addRow(_tr("Count"), n)
        form.addRow(_tr("Distance"), start)
        go = QtWidgets.QPushButton()
        go.setObjectName("repeat_go")
        go.setAutoDefault(False)

        def text(*_):
            go.setText(_tr("Create a row of {0}").format(n.value()))
        text()
        n.valueChanged.connect(text)
        go.clicked.connect(lambda: self.dlg.wall_item_repeat(self._what[0], self._what[1],
                                                                   n.value(), float(start.value())))
        form.addRow(go)
        box.setVisible(False)
        vb.addWidget(box)

        def fold(at):
            box.setVisible(at)
            on.setText(_tr("Row ▾") if at else _tr("Row ▸"))
        on.toggled.connect(fold)
        return outer

    def _follow(self, t):
        import wall_items
        self._sides_colors(t)
        for key, w in self._fields.items():
            if w.hasFocus():
                continue
            if isinstance(key, tuple):
                w.blockSignals(True)
                w.setValue(int(round(wall_items.three(self.dlg.r, self._what[0], t, key[1])[key[2]])))
                w.blockSignals(False)
                continue
            w.blockSignals(True)
            if isinstance(w, QtWidgets.QComboBox):
                value = t.get(key)
                if key == "direction" and t["kind"] in ("pipe_vertical", "pipe_horizontal"):
                    value = "vertical" if t["kind"] == "pipe_vertical" else "horizontal"
                w.setCurrentIndex(max(0, w.findData(value)))
            else:
                w.setValue(int(round(self._value(t, key))))
            w.blockSignals(False)

    @staticmethod
    def _value(t, key):
        """Number of a field; without its own other end: like the distance."""
        if key == "distance2" and t.get("distance2") is None:
            key = "distance"
        return float(t.get(key, 0) or 0)

    def _later(self, k, v):
        self._is_open[k] = v
        self._tick.start()

    def _now(self):
        values, self._is_open = self._is_open, {}
        if values:
            self._new(values)

    def _done(self):
        self._now()
        if self.dlg.zoom:
            self.dlg.zoom_toggle()
        self.dlg.select(None)

    def _new(self, values):
        self._tick.stop()
        values = dict(self._is_open, **values)
        self._is_open = {}
        if self._what is None:
            return
        j, tid, _kind = self._what
        self.dlg.wall_item_values(j, tid, values)
