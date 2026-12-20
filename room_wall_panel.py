"""
room_wall_panel.py - the selected wall in the "Raum" window (user 2026-12-16).

WallBar: the buttons of the wall, next to it in the floor plan (they were
far away at the bottom of the window). RoomDrawing.place_bar puts it there.

WallFields: on the right, the slope of the wall with a side view and its
four values. The side view was only visible on a neighbouring wall before;
now a slope is entered where the wall is clicked.
"""

try:
    from PySide2 import QtWidgets, QtCore, QtGui
except ImportError:
    from PySide6 import QtWidgets, QtCore, QtGui

import room as R
import i18n

_tr = i18n.translator("room_wall_panel")

_ACCENT = QtGui.QColor(40, 120, 220)
_SLOPE = QtGui.QColor(230, 150, 60, 110)
_ROOM = QtGui.QColor(128, 128, 128, 40)


def _button(text, name, tip="", checkable=False):
    b = QtWidgets.QPushButton(text)
    b.setObjectName(name)
    b.setToolTip(tip)
    b.setCheckable(checkable)
    b.setAutoDefault(False)
    b.setDefault(False)
    return b


class WallBar(QtWidgets.QFrame):
    """Buttons at the selected wall (or corner). The dialog does the work."""

    def __init__(self, parent):
        super().__init__(parent)
        self.setObjectName("room_wall_bar")
        self.setFrameShape(QtWidgets.QFrame.StyledPanel)
        self.setAutoFillBackground(True)
        self.setCursor(QtCore.Qt.ArrowCursor)
        outer = QtWidgets.QVBoxLayout(self)
        outer.setContentsMargins(4, 4, 4, 4)
        outer.setSpacing(4)
        self.row = QtWidgets.QBoxLayout(QtWidgets.QBoxLayout.LeftToRight)
        self.row.setSpacing(4)
        outer.addLayout(self.row)
        self.split = _button(_tr("Split"), "room_wall_split",
                             _tr("Then click in the floor plan where the new corner goes."), True)
        self.offset = _button(_tr("Offset"), "room_wall_offset",
                              _tr("Moves the wall by a typed distance, into the room or outwards. Or drag the wall "
                                  "with the mouse. For a niche split the wall first, then offset one piece."), True)
        self.slope = _button(_tr("Slope"), "room_wall_slope",
                             _tr("Sloped ceiling at this wall. Its values are on the right."))
        # open wall (user 2026-11-30, D538): only a corner, one wall or an open kitchen
        self.is_open = _button(_tr("Open"), "room_wall_is_open",
                               _tr("There is no wall here. The line only closes the floor plan. Without "
                                   "windows, sockets and slope."), True)
        self.view = _button(_tr("View"), "room_wall_view",
                            _tr("Shows this wall large, for windows, doors and sockets. Double click on the wall "
                                "does the same."))
        self.corner = _button(_tr("Remove corner"), "room_corner_away")
        # into 3D, looking at this wall (user 2026-12-19)
        self.in_3d = _button(_tr("In 3D"), "room_wall_3d",
                             _tr("Applies the room and shows this wall in 3D. There you place windows, "
                                 "doors and sockets with a click."))
        for b in (self.split, self.offset, self.slope, self.is_open, self.view, self.in_3d, self.corner):
            self.row.addWidget(b)
        # distance and direction, only after "Offset"
        from widgets import MmSpinBox
        self.move_row = QtWidgets.QWidget()
        hb = self.move_lay = QtWidgets.QBoxLayout(QtWidgets.QBoxLayout.LeftToRight, self.move_row)
        hb.setContentsMargins(0, 0, 0, 0)
        hb.setSpacing(4)
        self.distance = MmSpinBox()
        self.distance.setObjectName("room_offset_distance")
        self.distance.setRange(0, 20000)
        self.distance.setSuffix(" mm")
        self.inwards = _button(_tr("Inwards"), "room_offset_in", _tr("Into the room"))
        self.outwards = _button(_tr("Outwards"), "room_offset_out", _tr("Away from the room, this makes a niche"))
        for w in (self.distance, self.inwards, self.outwards):
            hb.addWidget(w)
        outer.addWidget(self.move_row)
        self.move_row.hide()
        self.hide()

    def mousePressEvent(self, ev):
        ev.accept()         # beside a button: not a click into the drawing behind it

    def mouseDoubleClickEvent(self, ev):
        ev.accept()

    def ask_distance(self, on):
        self.offset.setChecked(on)
        self.move_row.setVisible(on)
        if on:
            self.distance.setValue(0)
            self.distance.setFocus()
            self.distance.selectAll()

    def _fit(self):
        # the new direction counts at once, not only after the next event
        for lay in (self.move_lay, self.row, self.layout()):
            lay.invalidate()
        self.layout().activate()
        self.resize(self.layout().sizeHint())

    def for_wall(self, vertical, is_open):
        """Buttons of a wall; upright beside a wall that runs up and down."""
        for lay in (self.row, self.move_lay):
            lay.setDirection(QtWidgets.QBoxLayout.TopToBottom if vertical else QtWidgets.QBoxLayout.LeftToRight)
        for b in (self.split, self.offset, self.is_open, self.view):
            b.show()
        self.in_3d.setVisible(not is_open)
        self.slope.setVisible(not is_open)
        self.corner.hide()
        self.is_open.setChecked(is_open)
        self._fit()

    def for_corner(self, can_go):
        for b in (self.split, self.offset, self.slope, self.is_open, self.view, self.in_3d):
            b.hide()
        self.ask_distance(False)
        self.corner.show()
        self.corner.setEnabled(can_go)
        self._fit()


class SlopePicture(QtWidgets.QWidget):
    """Side view of the slope, A to D as in the fields. The wall stands on the
    side where it is in the floor plan (user 2026-12-16)."""

    def __init__(self, panel):
        super().__init__()
        self.setObjectName("room_slope_picture")
        self.panel = panel
        self.setFixedHeight(170)

    def paintEvent(self, _ev):
        s = self.panel.values()
        if s is None:
            return
        p = QtGui.QPainter(self)
        try:
            self._paint(p, s)
        finally:
            p.end()

    def _paint(self, p, s):
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        hw, ha, d = float(s["wall_height"]), float(s["height_distance"]), float(s["distance"])
        dh = max(float(self.panel.dlg.r["ceiling_height"]), 1.0)
        k = R.pitch(s)
        kink = (dh - hw) / k if k > 0 else d
        top = max(dh, ha, hw)
        width = max(d, min(kink, 3 * d)) * 1.2 + 1.0
        x0, y0 = 26.0, self.height() - 26.0
        f = min((self.width() - x0 - 12.0) / width, (y0 - 10.0) / top)
        right = (self.width() - 12.0 - x0) / f

        mirrored = self.panel.wall_on_the_right()

        def q(x, z):
            x = x0 + x * f
            return QtCore.QPointF(self.width() - x if mirrored else x, y0 - z * f)
        line = [q(0, hw)]
        if k > 0:
            e = min(kink, right)
            line.append(q(e, hw + k * e))
        if kink < right or k <= 0:
            line.append(q(right, dh))
        room = QtGui.QPolygonF([q(0, 0)] + line + [q(right, 0)])
        p.setPen(QtCore.Qt.NoPen)
        p.setBrush(_ROOM)
        p.drawPolygon(room)
        if k > 0 and dh > hw:
            p.setBrush(_SLOPE)
            p.drawPolygon(QtGui.QPolygonF([q(0, dh), line[0], line[1], q(min(kink, right), dh)]))
        text = self.palette().text().color()
        p.setPen(QtGui.QPen(text, 3))
        p.drawLine(q(0, 0), q(0, hw))
        p.drawLine(q(0, 0), q(right, 0))
        p.drawPolyline(QtGui.QPolygonF(line))
        key = self.panel.key_with_focus()

        def mark(a, b, letter, name, at=None):
            on = key == name
            p.setPen(QtGui.QPen(_ACCENT if on else QtGui.QColor(110, 110, 110), 2.5 if on else 1.2))
            if a != b:
                p.drawLine(a, b)
            m = at or (a + b) / 2.0
            p.setBrush(_ACCENT if on else self.palette().base().color())
            p.drawEllipse(m, 9, 9)
            p.setPen(QtGui.QColor(255, 255, 255) if on else text)
            p.drawText(QtCore.QRectF(m.x() - 9, m.y() - 9, 18, 18), QtCore.Qt.AlignCenter, letter)
        left = QtCore.QPointF(13 if mirrored else -13, 0)
        mark(q(0, 0) + left, q(0, hw) + left, "A", "s_wall")
        mark(q(d, 0), q(d, ha), "B", "s_height")
        down = QtCore.QPointF(0, 13)
        mark(q(0, 0) + down, q(d, 0) + down, "C", "s_distance")
        if k > 0:
            m = q(d / 2.0, hw + k * d / 2.0)
            mark(m, m, "D", "s_incline", m + QtCore.QPointF(0, 14))


class WallFields(QtWidgets.QFrame):
    """On the right while a wall is selected: its slope."""

    ROWS = (("s_wall", "A", _tr("Knee wall"), _tr("Height of the wall up to the slope.")),
            ("s_height", "B", _tr("2nd height"), _tr("Height up to the slope, measured further into the room.")),
            ("s_distance", "C", _tr("Distance 2nd height"), _tr("From the wall to where you measured the 2nd height.")),
            ("s_incline", "D", _tr("Pitch"), _tr("Instead of the 2nd height: the pitch of the roof.")))

    def __init__(self, dlg):
        super().__init__()
        self.dlg = dlg
        self.wall = None
        self.setObjectName("room_wall_fields")
        self.setFrameShape(QtWidgets.QFrame.StyledPanel)
        vb = QtWidgets.QVBoxLayout(self)
        vb.setContentsMargins(10, 10, 10, 10)
        self.title = QtWidgets.QLabel("")
        self.title.setObjectName("room_wall_title")
        f_ = self.title.font()
        f_.setBold(True)
        self.title.setFont(f_)
        vb.addWidget(self.title)
        self.note = QtWidgets.QLabel("")
        self.note.setWordWrap(True)
        vb.addWidget(self.note)
        self.add = _button(_tr("Add a slope"), "room_slope_add")
        self.add.clicked.connect(lambda: self.dlg.slope_enter())
        vb.addWidget(self.add)
        self.box = QtWidgets.QWidget()
        bl = QtWidgets.QVBoxLayout(self.box)
        bl.setContentsMargins(0, 0, 0, 0)
        self.picture = SlopePicture(self)
        bl.addWidget(self.picture)
        form = QtWidgets.QFormLayout()
        from widgets import MmSpinBox, MmDoubleSpinBox
        self.fields = {}
        for key, letter, text, tip in self.ROWS:
            if key == "s_incline":
                sb = MmDoubleSpinBox()
                sb.setDecimals(1)
                sb.setRange(0.0, 79.9)
                sb.setSuffix(" °")
            else:
                sb = MmSpinBox()
                sb.setRange(1 if key == "s_distance" else 0, 20000)
                sb.setSuffix(" mm")
            sb.setObjectName("room_" + key)
            sb.setToolTip(_tr(tip))
            sb.valueChanged.connect(lambda _v, k=key: self._later(k))
            sb.editingFinished.connect(self._now)
            sb.installEventFilter(self)
            form.addRow(f"{letter}  {_tr(text)}", sb)
            self.fields[key] = sb
        bl.addLayout(form)
        self.warning = QtWidgets.QLabel(_tr("The 2nd height must be above the knee wall."))
        self.warning.setWordWrap(True)
        self.warning.setStyleSheet("color: #d04040;")
        bl.addWidget(self.warning)
        self.away = _button(_tr("Remove slope"), "room_slope_away")
        self.away.clicked.connect(lambda: self.dlg.button("slope_away", self.wall))
        bl.addWidget(self.away)
        vb.addWidget(self.box)
        vb.addStretch(1)
        # a typed number counts after a short pause, as for the wall items
        self._open_key = None
        self._tick = QtCore.QTimer(self)
        self._tick.setSingleShot(True)
        self._tick.setInterval(500)
        self._tick.timeout.connect(self._now)

    def values(self):
        if self.wall is None:
            return None
        return (self.dlg.r.get("slopes") or {}).get(str(self.wall))

    def wall_on_the_right(self):
        """Does the wall stand on the right in the floor plan? Walls at the top and
        bottom are shown with the wall on the left."""
        _a, _u, nn = R.wall_normal(self.dlg.r, self.wall)
        return self.dlg.drawing._location()["ob_vec"](-nn[0], -nn[1]).x() > 0.5

    def key_with_focus(self):
        return next((k for k, w in self.fields.items() if w.hasFocus()), None)

    def eventFilter(self, obj, ev):
        if ev.type() in (QtCore.QEvent.FocusIn, QtCore.QEvent.FocusOut):
            self.picture.update()
        return super().eventFilter(obj, ev)

    def show_wall(self, i):
        """Wall i with its slope; None: no wall selected."""
        if i != self.wall:
            self._tick.stop()
            self._open_key = None
        self.wall = i
        if i is None:
            return
        r = self.dlg.r
        self.title.setText(_tr("Wall {0}").format(R.wall_name(r, i, _tr)))
        s = self.values()
        is_open = R.is_open(r, i)
        self.note.setText(_tr("Open. There is no wall here.") if is_open else
                          "" if s else _tr("Straight up to the ceiling, no slope."))
        self.note.setVisible(bool(is_open or not s))
        self.add.setVisible(not is_open and not s)
        self.box.setVisible(bool(s))
        if not s:
            return
        now = {"s_wall": s["wall_height"], "s_height": s["height_distance"], "s_distance": s["distance"],
               "s_incline": R.incline_grad(s)}
        for key, w in self.fields.items():
            if key == self._open_key:
                continue        # being typed
            w.blockSignals(True)
            w.setValue(float(now[key]) if key == "s_incline" else int(round(float(now[key]))))
            w.blockSignals(False)
        self.warning.setVisible(R.pitch(s) <= 0)
        self.picture.update()

    def start(self):
        """The first value, ready to type."""
        w = self.fields["s_wall"]
        w.setFocus()
        w.selectAll()

    def _later(self, key):
        if self._open_key not in (None, key):
            self._now()
        self._open_key = key
        self._tick.start()

    def _now(self):
        self._tick.stop()
        key, self._open_key = self._open_key, None
        if key is not None and self.values() is not None:
            self.dlg.set_((key, self.wall), str(self.fields[key].value()))
