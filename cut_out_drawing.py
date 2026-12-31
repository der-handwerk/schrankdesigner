"""
cut_out_drawing.py - drawing of a board with its cut-outs in the cabinet
editor (cut-outs step 2, D201 A, user 2026-11-13).

The board face to scale, the cut-outs inside. The selected cut-out has
dimension lines: distance to the two reference edges, width x height (or
Ø) and radius. Click on a number: a small field in place, type the
number, Enter (Esc: cancel). Click on a cut-out selects it. Dragging with
the mouse came later.

The maths (position, dimension lines) is in cut_out.py, here only drawing
and clicks. The data is held by the CutOutBlock (cabinet_editor).
"""

try:
    from PySide2 import QtWidgets, QtCore, QtGui
except ImportError:
    from PySide6 import QtWidgets, QtCore, QtGui

import cut_out
import i18n

_tr = i18n.translator("cut_out_drawing")


_BOARD = QtGui.QColor(214, 190, 150)        # like front_view
_MARGIN = 34                                  # room for dimension lines outside
_OFFSET = 14                               # dimension line beside the cut-out


def _path_with_corners(pts, round_, r):
    """Closed path through the four corners pts; round corners with radius r
    (arc via quadTo, good enough for display)."""
    path = QtGui.QPainterPath()
    n = len(pts)

    def to(a, b, d):
        v = b - a
        l = max((v.x() ** 2 + v.y() ** 2) ** 0.5, 1e-9)
        return a + v * (d / l)
    for k in range(n):
        q, before, dest = pts[k], pts[k - 1], pts[(k + 1) % n]
        if round_[k]:
            p0, p1 = to(q, before, r), to(q, dest, r)
        else:
            p0 = p1 = q
        if k == 0:
            path.moveTo(p0)
        else:
            path.lineTo(p0)
        if round_[k]:
            path.quadTo(q, p1)
    path.closeSubpath()
    return path


class _Field(QtWidgets.QLineEdit):
    """Input on a dimension number: Enter takes it, Esc cancels."""

    done = QtCore.Signal(bool)            # True = take it

    def __init__(self, parent):
        super().__init__(parent)
        self.setObjectName("cut_out_dim_field")
        # number with at most one decimal (point or comma); Enter also works if the
        # validator only half likes the number
        self.setValidator(QtGui.QRegularExpressionValidator(
            QtCore.QRegularExpression(r"\d{0,5}([.,]\d?)?"), self))
        self.setAlignment(QtCore.Qt.AlignCenter)
        self._to = False

    _KEYS = (QtCore.Qt.Key_Return, QtCore.Qt.Key_Enter, QtCore.Qt.Key_Escape)

    def event(self, ev):
        # Enter/Esc belong to the field, not to the FreeCAD shortcuts (user
        # 2026-11-17: Enter did nothing in the room window)
        if ev.type() == QtCore.QEvent.ShortcutOverride and ev.key() in self._KEYS:
            ev.accept()
            return True
        return super().event(ev)

    def keyPressEvent(self, ev):
        if ev.key() == QtCore.Qt.Key_Escape:
            self._end(False)
            return
        if ev.key() in (QtCore.Qt.Key_Return, QtCore.Qt.Key_Enter):
            self._end(True)
            return
        super().keyPressEvent(ev)

    def focusOutEvent(self, ev):
        super().focusOutEvent(ev)
        self._end(True)

    def _end(self, ok):
        if not self._to:
            self._to = True
            self.done.emit(ok)


class CutOutDrawing(QtWidgets.QWidget):
    """block: CutOutBlock with entries() -> [(i, e)], box() -> world box of the
    board or None, sel (index into d.cut_outs), select(i), take_over(i, new)."""

    def __init__(self, block):
        super().__init__()
        self._editor_own = True
        self.setObjectName("cut_out_drawing")
        self._block = block
        self._field = None
        self._pull = None          # dragging a cut-out: {"i", "start", "e", "new"}
        self.setMouseTracking(True)
        self.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Expanding)
        self.setMinimumSize(300, 300)

    # ── Size ─────────────────────────────────────────────────────────────
    def _face(self):
        box = self._block.box()
        return cut_out.face(box) if box else None

    # ── Umrechnung ───────────────────────────────────────────────────────
    def _location(self):
        """(x0, y0, s, U, V): board corner top left on screen, scale."""
        U, V = self._face()
        s = min((self.width() - 2 * _MARGIN) / U, (self.height() - 2 * _MARGIN) / V)
        s = max(s, 0.01)
        x0 = (self.width() - U * s) / 2.0
        y0 = (self.height() - V * s) / 2.0
        return x0, y0, s, U, V

    # ── Drawing ──────────────────────────────────────────────────────────
    def _plan_safe(self):
        try:
            return self._plan()
        except RuntimeError:        # page with the block already gone
            return {"board": None, "shapes": [], "lines": [], "numbers": []}

    def paintEvent(self, _ev):
        p = QtGui.QPainter(self)
        try:
            self._paint(p)
        except RuntimeError:
            pass
        finally:
            p.end()

    def _plan(self):
        """Everything that gets drawn, in screen coordinates:
        {"board": QRectF, "shapes": [(path, i, nr, selected)],
         "lines": [(QPointF, QPointF)], "numbers": [(QRectF, i, key, value,
         text)]}. Clicks use the same plan, even without drawing."""
        plan = {"board": None, "shapes": [], "lines": [], "numbers": []}
        if not self._face():
            return plan
        x0, y0, s, U, V = self._location()
        pt = lambda u, v: QtCore.QPointF(x0 + u * s, y0 + (V - v) * s)
        plan["board"] = QtCore.QRectF(x0, y0, U * s, V * s)
        entries = self._block.entries()
        sel = self._block.sel
        for nr, (i, e) in enumerate(entries, start=1):
            if self._pull is not None and self._pull["i"] == i and self._pull.get("new"):
                e = self._pull["new"]          # while dragging: the new position
            u0, v0, w, h = cut_out.in_face(e, U, V)
            rect = QtCore.QRectF(pt(u0, v0 + h), pt(u0 + w, v0))
            path = QtGui.QPainterPath()
            if e.get("shape") == "round":
                path.addEllipse(rect)
                # centre lines a little past the circle (user 2026-12-25)
                c, k = rect.center(), rect.width() / 2.0 + 4
                plan["lines"] += [(QtCore.QPointF(c.x() - k, c.y()), QtCore.QPointF(c.x() + k, c.y())),
                                  (QtCore.QPointF(c.x(), c.y() - k), QtCore.QPointF(c.x(), c.y() + k))]
            elif e.get("shape") == "rect_rounded" and float(e.get("radius") or 0) > 0:
                rr = min(float(e["radius"]), w / 2.0, h / 2.0) * s
                # square at the board edge (like in 3D)
                round_ = cut_out.corners(u0, v0, w, h, U, V)
                corner = (rect.bottomLeft(), rect.bottomRight(), rect.topRight(), rect.topLeft())
                pts = [corner[k] for k in (0, 1, 2, 3)]
                path = _path_with_corners(pts, round_, rr)
            else:
                path.addRect(rect)
            plan["shapes"].append((path, i, nr if len(entries) > 1 else 0, i == sel))
            if i == sel:
                self._dims(plan, i, e, pt, U, V)
        return plan

    def _dims(self, plan, i, e, pt, U, V):
        fm = self.fontMetrics()
        for m in cut_out.dim_lines(e, U, V):
            value = m["value"]
            k = m["key"]
            text = (f"Ø{value:g}" if k == "diameter" else
                    f"R{value:g}" if k == "radius" else f"{value:g}")
            a, b = pt(*m["from"]), pt(*m["to"])
            tw, th = fm.horizontalAdvance(text) + 6, fm.height() + 2
            if m["direction"] == "r":
                # radius number inside at the top left corner
                target = QtCore.QRectF(a.x() + 3, b.y() + 3, tw, th)
            elif m["direction"] == "h":
                dy = -m["outer"] * _OFFSET
                a2, b2 = QtCore.QPointF(a.x(), a.y() + dy), QtCore.QPointF(b.x(), b.y() + dy)
                if dy:
                    plan["lines"] += [(a, a2), (b, b2)]
                self._segment(plan, a2, b2)
                mx = (a2.x() + b2.x()) / 2.0
                # number above the line, below for "outside bottom"
                y = a2.y() - th if m["outer"] >= 0 else a2.y()
                target = QtCore.QRectF(mx - tw / 2.0, y, tw, th)
            else:
                dx = m["outer"] * _OFFSET
                a2, b2 = QtCore.QPointF(a.x() + dx, a.y()), QtCore.QPointF(b.x() + dx, b.y())
                if dx:
                    plan["lines"] += [(a, a2), (b, b2)]
                self._segment(plan, a2, b2)
                my = (a2.y() + b2.y()) / 2.0
                x = a2.x() - tw - 2 if m["outer"] < 0 else a2.x() + 2
                target = QtCore.QRectF(x, my - th / 2.0, tw, th)
            # keep inside the picture
            target.moveLeft(max(0.0, min(target.left(), self.width() - target.width())))
            target.moveTop(max(0.0, min(target.top(), self.height() - target.height())))
            plan["numbers"].append((target, i, k, value, text))

    @staticmethod
    def _segment(plan, a, b):
        plan["lines"].append((a, b))
        # short cross strokes at the ends
        if abs(a.x() - b.x()) >= abs(a.y() - b.y()):
            for q in (a, b):
                plan["lines"].append((QtCore.QPointF(q.x(), q.y() - 4),
                                       QtCore.QPointF(q.x(), q.y() + 4)))
        else:
            for q in (a, b):
                plan["lines"].append((QtCore.QPointF(q.x() - 4, q.y()),
                                       QtCore.QPointF(q.x() + 4, q.y())))

    def _paint(self, p):
        pal = self.palette()
        p.fillRect(self.rect(), pal.window())
        plan = self._plan_safe()
        board = plan["board"]
        if board is None:
            return
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        p.setPen(QtGui.QPen(pal.windowText().color(), 1))
        p.setBrush(_BOARD)
        p.drawRect(board)
        # edge names inside at the edges
        (k1min, k1max), (k2min, k2max) = self._block.edges()
        f0 = p.font()
        f = QtGui.QFont(f0)
        f.setPointSizeF(max(6.0, f.pointSizeF() * 0.85))
        p.setFont(f)
        p.setPen(QtGui.QColor(110, 90, 60))
        r = board.adjusted(3, 2, -3, -2)
        p.drawText(r, QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter, _tr(k1min))
        p.drawText(r, QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter, _tr(k1max))
        p.drawText(r, QtCore.Qt.AlignHCenter | QtCore.Qt.AlignBottom, _tr(k2min))
        p.drawText(r, QtCore.Qt.AlignHCenter | QtCore.Qt.AlignTop, _tr(k2max))
        p.setFont(f0)
        if not plan["shapes"]:
            p.setPen(pal.text().color())
            p.drawText(board, QtCore.Qt.AlignCenter | QtCore.Qt.TextWordWrap,
                       _tr("Choose a shape at the top: rectangle, round or with radius."))
        for path, _i, nr, selected in plan["shapes"]:
            color = pal.highlight().color() if selected else pal.windowText().color()
            p.setPen(QtGui.QPen(color, 2 if selected else 1))
            p.setBrush(pal.base())
            p.drawPath(path)
            if nr:
                p.setPen(pal.text().color())
                p.drawText(path.boundingRect(), QtCore.Qt.AlignCenter, str(nr))
        p.setPen(QtGui.QPen(pal.windowText().color(), 1))
        for a, b in plan["lines"]:
            p.drawLine(a, b)
        for target, _i, _k, _w, text in plan["numbers"]:
            p.setPen(QtCore.Qt.NoPen)
            p.setBrush(pal.base())
            p.drawRoundedRect(target, 3, 3)
            p.setPen(pal.link().color())
            p.drawText(target, QtCore.Qt.AlignCenter, text)

    # ── For checks ───────────────────────────────────────────────────────
    def numbers(self):
        """[(key, value, QRectF)] of the selected cut-out, as last drawn."""
        return [(k, w, r) for r, _i, k, w, _t in self._plan_safe()["numbers"]]

    # ── Mouse ────────────────────────────────────────────────────────────
    def _number_at(self, pos, plan=None):
        for r, i, k, w, _t in (plan or self._plan_safe())["numbers"]:
            if r.adjusted(-3, -3, 3, 3).contains(pos):
                return i, k, w, r
        return None

    def shapes(self):
        """[(QPainterPath, i)] as drawn."""
        return [(pf, i) for pf, i, _nr, _g in self._plan_safe()["shapes"]]

    def mouseMoveEvent(self, ev):
        pos = QtCore.QPointF(ev.pos())
        if self._pull is not None:
            self._drag(pos)
            return
        plan = self._plan_safe()
        self.setCursor(QtCore.Qt.PointingHandCursor if self._number_at(pos, plan)
                       or any(pf.contains(pos) for pf, _i, _n, _g in plan["shapes"])
                       else QtCore.Qt.ArrowCursor)

    def mousePressEvent(self, ev):
        pos = QtCore.QPointF(ev.pos())
        hits = self._number_at(pos)
        if hits:
            self._edit(*hits)
            return
        for path, i in reversed(self.shapes()):
            if path.contains(pos):
                try:
                    self._block.select(i)
                    e = dict(self._block.entry(i) or {})
                except RuntimeError:
                    return
                # move a cut-out with the mouse (user 2026-11-29)
                if e:
                    self._pull = {"i": i, "start": pos, "e": e, "new": None}
                    self.setCursor(QtCore.Qt.ClosedHandCursor)
                return

    def _drag(self, pos):
        """New position while dragging: distances to the chosen edges, to 1 mm,
        never out of the board."""
        z = self._pull
        d = pos - z["start"]
        _x0, _y0, s, U, V = self._location()
        if not z["new"] and abs(d.x()) + abs(d.y()) < 3:
            return
        du, dv = d.x() / s, -d.y() / s
        e = z["e"]
        new = dict(e)
        a, b = float(e.get("a") or 0), float(e.get("b") or 0)
        a = a - du if e.get("a_ref") == "max" else a + du
        b = b - dv if e.get("b_ref") == "max" else b + dv
        for key, value, size in (("a", a, U), ("b", b, V)):
            lo, hi = cut_out.limits(e, key, size)
            new[key] = int(round(min(max(lo, value), hi)))
        z["new"] = new
        self.update()

    def mouseReleaseEvent(self, ev):
        z, self._pull = self._pull, None
        if z is None:
            return
        self.setCursor(QtCore.Qt.ArrowCursor)
        if z.get("new"):
            try:
                self._block.take_over(z["i"], z["new"])
            except RuntimeError:
                pass
        self.update()

    def _edit(self, i, key, value, rect):
        if self._field is not None:
            return
        field = _Field(self)
        self._field = field
        b = max(56.0, rect.width() + 8)
        r = QtCore.QRectF(rect.center().x() - b / 2.0, rect.center().y() - 12, b, 24)
        r.moveLeft(max(0.0, min(r.left(), self.width() - r.width())))
        r.moveTop(max(0.0, min(r.top(), self.height() - r.height())))
        field.setGeometry(r.toRect())
        field.setText(f"{value:g}")
        field.selectAll()

        def end(ok):
            text = field.text().strip()
            self._field = None
            field.hide()
            field.deleteLater()
            if ok and text:
                e = dict(self._block.entry(i) or {})
                if e:
                    self._block.take_over(i, cut_out.set_value(e, key, text))
        field.done.connect(end)
        field.show()
        field.setFocus()

    def field(self):
        return self._field


class CutOutView(QtWidgets.QWidget):
    """The 2D view in the main window (user 2026-11-13: the small drawing in the
    task panel was too small for big cabinets). Opened through "Ausschnitt
    zeichnen" on a board's page: at the top the shape for a new cut-out,
    below the board with the dimension lines. Belongs to that one board page;
    another page closes it."""

    def __init__(self, block, to_3d):
        super().__init__()
        self.block = block
        vb = QtWidgets.QVBoxLayout(self)
        head = QtWidgets.QHBoxLayout()
        # 3D | 2D is in the task panel (user 2026-11-24)
        part = QtWidgets.QLabel(block.part_id)
        part.setStyleSheet("font-weight: 600;")
        head.addWidget(part)
        # new cut-outs: buttons on the right in the task panel (D358 point 5)
        head.addStretch(1)
        vb.addLayout(head)
        self.drawing = CutOutDrawing(block)
        vb.addWidget(self.drawing, 1)
        bottom = QtWidgets.QLabel(_tr("Click a number, type the value, Enter. Esc cancels. "
                                      "Clicking a cut-out selects it. "
                                      "New cut-outs: on the right in the task panel."))
        bottom.setEnabled(False)
        # wrap: otherwise the long line makes the window wider (scroll bar at the
        # bottom, user 2026-11-24)
        bottom.setWordWrap(True)
        bottom.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Preferred)
        vb.addWidget(bottom)
        block.drawing_extra(self.drawing)

    def _current_block(self):
        """The block of the page that is showing: if our own is already deleted
        (page rebuilt), the newest block of the same board (ed._from_block);
        else our own, it keeps writing the data."""
        b = self.block
        if b.lives():
            return b
        new = getattr(b.ed, "_from_block", None)
        try:
            if (new is not None and new is not b and new.lives()
                    and new.path == b.path and new.part_id == b.part_id):
                self.bind(new)
                return new
        except RuntimeError:
            pass
        return b

    def bind(self, block):
        """Hang onto a rebuilt block of the same board page."""
        self.block = block
        self.drawing._block = block
        block.drawing_extra(self.drawing)
        self.drawing.update()

    def resolve(self):
        try:
            self.block.drawing_away(self.drawing)
        except RuntimeError:
            pass
