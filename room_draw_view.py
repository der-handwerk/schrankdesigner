"""
room_draw_view.py - the drawing layer for "Eigene Form" (user 2026-12-19):
lies over the floor plan of the room window while drawing, with its own
scale and grid. The maths is in room_draw.py.

Click: corner. Mouse: direction (90 degrees to the previous wall) and a
rough length (10 mm). Digits + Enter: exact length. Click on the first
corner or "Fertig": closed. "Wand offen": the wall being drawn is open.
Backspace: last wall away. Esc: cancel, the room stays as before.
"""

import math

try:
    from PySide2 import QtCore, QtGui, QtWidgets
except ImportError:
    from PySide6 import QtCore, QtGui, QtWidgets

import room as R
import room_draw as D
import i18n

_tr = i18n.translator("room_draw_view")

_ACCENT = QtGui.QColor(40, 120, 220)
_RUBBER = QtGui.QColor(230, 110, 20)
_CABINET = QtGui.QColor(128, 128, 128, 90)
_CLOSE_PX = 14.0              # this near to the first corner: a click closes
_KEYS = (QtCore.Qt.Key_Return, QtCore.Qt.Key_Enter, QtCore.Qt.Key_Escape, QtCore.Qt.Key_Backspace)


class FreeDraw(QtWidgets.QWidget):

    def __init__(self, dlg):
        super().__init__(dlg.drawing)
        self.setObjectName("room_free_draw")
        self.dlg = dlg
        self.points = []
        self.open = set()           # indices of open walls (k: point k -> k + 1)
        self.typed = ""
        self.mouse = None           # world mm
        self.error = ""
        self.setMouseTracking(True)
        self.setFocusPolicy(QtCore.Qt.StrongFocus)
        self.setAutoFillBackground(False)
        # the view: what is there now (draft, cabinets) with room around it
        pts = list(R.corners(dlg.r))
        for k in dlg.cabinets:
            pts += list(dlg.floor_plan(k))
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        cx, cy = (min(xs) + max(xs)) / 2.0, (min(ys) + max(ys)) / 2.0
        self.extent = (cx, cy, max(8000.0, max(xs) - min(xs) + 3000.0), max(6000.0, max(ys) - min(ys) + 3000.0))

        bar = QtWidgets.QFrame(self)
        bar.setObjectName("room_free_bar")
        bar.setFrameShape(QtWidgets.QFrame.StyledPanel)
        bar.setAutoFillBackground(True)
        hb = QtWidgets.QHBoxLayout(bar)
        hb.setContentsMargins(6, 4, 6, 4)
        hb.addWidget(QtWidgets.QLabel(_tr("Angle")))
        self.sb_angle = QtWidgets.QSpinBox()
        self.sb_angle.setObjectName("room_free_angle")
        self.sb_angle.setRange(10, 350)
        self.sb_angle.setValue(90)
        self.sb_angle.setSuffix(" °")
        self.sb_angle.setToolTip(_tr("Angle between the last wall and the next one, inside the room. "
                                     "90 = square. Back to 90 after each wall."))
        self.sb_angle.valueChanged.connect(lambda _v: self.update())
        self.sb_angle.installEventFilter(self)
        hb.addWidget(self.sb_angle)
        self.btn_open = QtWidgets.QPushButton(_tr("Wall open"))
        self.btn_open.setObjectName("room_free_open")
        self.btn_open.setCheckable(True)
        self.btn_open.setToolTip(_tr("The wall you draw now is open: no wall there, e.g. an open kitchen."))
        self.btn_open.toggled.connect(lambda _v: self.update())
        hb.addWidget(self.btn_open)
        self.btn_back = QtWidgets.QPushButton(_tr("Back"))
        self.btn_back.setObjectName("room_free_back")
        self.btn_back.setToolTip(_tr("Takes the last wall away (Backspace)."))
        self.btn_back.clicked.connect(self.back)
        hb.addWidget(self.btn_back)
        self.btn_done = QtWidgets.QPushButton(_tr("Done"))
        self.btn_done.setObjectName("room_free_done")
        self.btn_done.setToolTip(_tr("Closes the room with a straight wall back to the first corner."))
        self.btn_done.clicked.connect(self.close_room)
        hb.addWidget(self.btn_done)
        self.btn_cancel = QtWidgets.QPushButton(_tr("Cancel"))
        self.btn_cancel.setObjectName("room_free_cancel")
        self.btn_cancel.clicked.connect(self.cancel)
        hb.addWidget(self.btn_cancel)
        for b in (self.btn_open, self.btn_back, self.btn_done, self.btn_cancel):
            b.setAutoDefault(False)
            b.setFocusPolicy(QtCore.Qt.NoFocus)
        self.bar = bar
        dlg.drawing.installEventFilter(self)
        self._fit()
        self._buttons()
        self.show()
        self.raise_()
        self.setFocus()

    # ── layout ──
    def eventFilter(self, obj, ev):
        if obj is self.dlg.drawing and ev.type() == QtCore.QEvent.Resize:
            self._fit()
        # Enter in the angle field: back to the drawing, not the dialog's
        # default button
        if obj is self.sb_angle and ev.type() == QtCore.QEvent.KeyPress and ev.key() in _KEYS[:2]:
            self.sb_angle.interpretText()
            self.setFocus()
            return True
        return False

    def _fit(self):
        self.setGeometry(self.dlg.drawing.rect())
        self.bar.adjustSize()
        self.bar.move(8, 8)

    def _scale(self):
        cx, cy, w, h = self.extent
        top = self.bar.height() + 16
        sp = min((self.width() - 40) / w, (self.height() - top - 50) / h)
        ox = self.width() / 2.0
        oy = top + (self.height() - top - 40) / 2.0
        return sp, ox, oy, cx, cy

    def ob(self, x, y):
        sp, ox, oy, cx, cy = self._scale()
        return QtCore.QPointF(ox + (x - cx) * sp, oy - (y - cy) * sp)

    def ob_inv(self, q):
        sp, ox, oy, cx, cy = self._scale()
        return (cx + (q.x() - ox) / sp, cy - (q.y() - oy) / sp)

    # ── what the next wall would be ──
    def _angle(self):
        return float(self.sb_angle.value())

    def preview(self):
        """(direction, length) of the wall to the mouse or the typed length."""
        if not self.points or self.mouse is None:
            return None
        d = D.direction(self.points, self.mouse, self._angle())
        if self.typed:
            try:
                return d, max(D.STEP, float(self.typed))
            except ValueError:
                pass
        return d, D.length_to(self.points, self.mouse, self._angle())

    def _near_start(self, pos):
        if not D.can_close(self.points):
            return False
        q = self.ob(*self.points[0])
        return math.hypot(q.x() - pos.x(), q.y() - pos.y()) <= _CLOSE_PX

    def _buttons(self):
        self.btn_done.setEnabled(D.can_close(self.points))
        self.btn_back.setEnabled(bool(self.points))
        self.update()

    # ── actions ──
    def add(self, point):
        if self.points and self.btn_open.isChecked():
            self.open.add(len(self.points) - 1)
        self.points.append(point)
        self.typed = ""
        self.error = ""
        self.btn_open.setChecked(False)
        self.sb_angle.setValue(90)
        self._buttons()

    def place(self):
        """The wall to the mouse (or the typed length) is set."""
        pv = self.preview()
        if pv is None:
            return
        self.add(D.next_point(self.points, *pv))

    def back(self):
        if not self.points:
            return
        self.points.pop()
        self.open.discard(len(self.points) - 1)
        self.typed = ""
        self.error = ""
        self._buttons()

    def close_room(self):
        if not D.can_close(self.points):
            return
        open_ = set(self.open)
        if self.btn_open.isChecked():
            open_.add(len(self.points) - 1)
        r, err = D.closed(self.dlg.r, self.points, open_)
        if err:
            self.error = err
            self.update()
            return
        self._end()
        self.dlg.draw_done(r)

    def cancel(self):
        self._end()
        self.dlg.draw_done(None)

    def _end(self):
        self.dlg.drawing.removeEventFilter(self)
        self.hide()
        self.deleteLater()

    # ── events ──
    def mouseMoveEvent(self, ev):
        self.mouse = self.ob_inv(QtCore.QPointF(ev.pos()))
        self.update()

    def mousePressEvent(self, ev):
        if ev.button() != QtCore.Qt.LeftButton:
            return
        pos = QtCore.QPointF(ev.pos())
        self.mouse = self.ob_inv(pos)
        self.setFocus()
        if not self.points:
            self.add(D.start_point(self.mouse))
        elif self._near_start(pos):
            self.close_room()
        else:
            self.place()

    def event(self, ev):
        # digits, Enter, Esc and Backspace belong to the drawing, not to the
        # FreeCAD shortcuts
        if ev.type() == QtCore.QEvent.ShortcutOverride and (ev.text().isdigit() or ev.key() in _KEYS):
            ev.accept()
            return True
        return super().event(ev)

    def keyPressEvent(self, ev):
        k = ev.key()
        if k == QtCore.Qt.Key_Escape:
            self.cancel()
        elif k in (QtCore.Qt.Key_Return, QtCore.Qt.Key_Enter):
            if self.typed and self.points:
                self.place()
        elif k == QtCore.Qt.Key_Backspace:
            if self.typed:
                self.typed = self.typed[:-1]
                self.update()
            else:
                self.back()
        elif ev.text().isdigit() and self.points:
            self.typed += ev.text()
            self.update()
        else:
            super().keyPressEvent(ev)

    # ── paint ──
    def paintEvent(self, _ev):
        p = QtGui.QPainter(self)
        try:
            self._paint(p)
        finally:
            p.end()

    def _paint(self, p):
        pal = self.palette()
        p.fillRect(self.rect(), pal.base())
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        sp, _ox, _oy, cx, cy = self._scale()
        _cx, _cy, w, h = self.extent
        # grid every metre
        p.setPen(QtGui.QPen(pal.mid().color().lighter(130), 0.5))
        x = math.floor((cx - w) / 1000.0) * 1000.0
        while x <= cx + w:
            p.drawLine(self.ob(x, cy - h), self.ob(x, cy + h))
            x += 1000.0
        y = math.floor((cy - h) / 1000.0) * 1000.0
        while y <= cy + h:
            p.drawLine(self.ob(cx - w, y), self.ob(cx + w, y))
            y += 1000.0
        # the cabinets that are there
        p.setPen(QtGui.QPen(QtGui.QColor(110, 110, 110), 1))
        p.setBrush(_CABINET)
        for k in self.dlg.cabinets:
            p.drawPolygon(QtGui.QPolygonF([self.ob(*q) for q in self.dlg.floor_plan(k)]))
        text = pal.text().color()
        # walls drawn so far
        for k in range(len(self.points) - 1):
            pen = QtGui.QPen(pal.mid().color() if k in self.open else text, 1.5 if k in self.open else 3)
            if k in self.open:
                pen.setStyle(QtCore.Qt.DashLine)
            p.setPen(pen)
            a, b = self.ob(*self.points[k]), self.ob(*self.points[k + 1])
            p.drawLine(a, b)
            self._length_label(p, a, b, R._length(self.points[k], self.points[k + 1]), text)
        pv = self.preview()
        if pv is not None:
            q = D.next_point(self.points, *pv)
            a, b = self.ob(*self.points[-1]), self.ob(*q)
            pen = QtGui.QPen(_RUBBER, 2.5)
            if self.btn_open.isChecked():
                pen.setStyle(QtCore.Qt.DashLine)
            p.setPen(pen)
            p.drawLine(a, b)
            if D.can_close(self.points + [q]):
                # where "Fertig" would close
                pen = QtGui.QPen(pal.mid().color(), 1, QtCore.Qt.DotLine)
                p.setPen(pen)
                p.drawLine(b, self.ob(*self.points[0]))
            self._length_label(p, a, b, pv[1], _RUBBER, typed=bool(self.typed))
        # the corners, the first one bigger: a click there closes
        for k, pt in enumerate(self.points):
            q = self.ob(*pt)
            near = k == 0 and self.mouse is not None and self._near_start(self.ob(*self.mouse))
            p.setPen(QtGui.QPen(QtGui.QColor(255, 255, 255), 1.5))
            p.setBrush(_ACCENT)
            p.drawEllipse(q, 9 if near else (6 if k == 0 else 4), 9 if near else (6 if k == 0 else 4))
        # help at the bottom
        if self.error:
            p.setPen(QtGui.QColor(210, 40, 40))
            msg = self.error
        else:
            p.setPen(text)
            if not self.points:
                msg = _tr("Click where the first corner goes.")
            elif len(self.points) < 3:
                msg = _tr("Move the mouse: the wall follows at 90°. Click: corner. Type a length, Enter: "
                          "exact. Esc: cancel.")
            else:
                msg = _tr("Click on the first corner or \"Done\": the room closes. Backspace: last wall "
                          "away. Esc: cancel.")
        p.drawText(QtCore.QRectF(10, self.height() - 34, self.width() - 20, 28),
                   QtCore.Qt.AlignVCenter | QtCore.Qt.AlignLeft | QtCore.Qt.TextWordWrap, msg)

    def _length_label(self, p, a, b, value, color, typed=False):
        mid = (a + b) / 2.0
        txt = f"{self.typed}|" if typed else f"{value:.0f}"
        fm = self.fontMetrics()
        rect = QtCore.QRectF(mid.x() - fm.horizontalAdvance(txt) / 2.0 - 5, mid.y() - fm.height() - 8,
                             fm.horizontalAdvance(txt) + 10, fm.height() + 4)
        p.setPen(QtGui.QPen(color, 1))
        p.setBrush(self.palette().base())
        p.drawRoundedRect(rect, 3, 3)
        p.setPen(color)
        p.drawText(rect, QtCore.Qt.AlignCenter, txt)
