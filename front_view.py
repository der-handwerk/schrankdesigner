"""
front_view.py - the front view of the cabinet editor (UI/UX rework, step
E5/F3, user 2026-11-08).

An own tab in the main window next to the 3D view (switch 3D | Front):
ONLY the front to scale with sides, top/bottom panel and plinth (D23).
What goes into the chosen compartment (divide, front, shelves) is in the
task panel: compartment_page.py (round H) - one place per thing.

Empty compartments can't be clicked in 3D - hence the front view.

Drawing, clicking and the data stay with the editor's InteriorWidget
(editor_panels.Panels.interior); this is only a second drawing surface
on it.
"""

import FreeCADGui

try:
    from PySide2 import QtWidgets, QtCore, QtGui
except ImportError:
    from PySide6 import QtWidgets, QtCore, QtGui

from interior_dialog import _Canvas
import i18n

_tr = i18n.translator("front_view")

_CABINET = QtGui.QColor(214, 190, 150)


class _FrontFace(_Canvas):
    """Drawing surface of the front tab: sides, top/bottom panel and plinth
    around the inner space (user 2026-11-08: "draw the sides and top/bottom
    as well"). Inner space, clicks and selection stay with the
    InteriorWidget; here only the frame and the conversion."""

    def __init__(self, ia, dims):
        super().__init__(ia)
        self._dims = dims         # () -> dict sl, sr, ob, ub, plinth (mm)
        self.setFocusPolicy(QtCore.Qt.ClickFocus)   # for Delete

    def _location(self):
        """(inner_x, inner_y, width, height) of the inner area the InteriorWidget
        gets (with its margin m), scale s, dims."""
        ia = self._owner
        m = ia._M
        g = self._dims()
        iw, ih = max(1, ia._inner_w), max(1, ia._inner_h)
        aw = g["sl"] + iw + g["sr"]
        ah = g["plinth"] + g["ub"] + ih + g["ob"]
        s = min((self.width() - 2 * m) / aw, (self.height() - 2 * m) / ah)
        x_inner = m + g["sl"] * s
        y_bottom = self.height() - m - (g["plinth"] + g["ub"]) * s
        # the widget draws the inner space with margin m: area larger by that
        return (x_inner - m, y_bottom - ih * s - m, iw * s + 2 * m, ih * s + 2 * m), s, g

    def paintEvent(self, event):
        p = QtGui.QPainter(self)
        try:
            ia = self._owner
            if ia is None:
                return
            p.fillRect(self.rect(), self.palette().window())
            (ox, oy, bw, bh), s, g = self._location()
            p.save()
            p.translate(ox, oy)
            ia._paint(p, int(round(bw)), int(round(bh)))
            p.restore()
            # cabinet around it, with the corner joint (user 2026-08-26: which part
            # runs through): side through = panels between, bottom/top through = it
            # runs over the side
            m = ia._M
            iw, ih = ia._inner_w * s, ia._inner_h * s
            xi, yo = ox + m, oy + m                 # inner space top left
            p.setPen(QtGui.QPen(ia._C_FRAME, 1))
            p.setBrush(_CABINET)
            sl, sr, ob, ub, sk = (g[k] * s for k in ("sl", "sr", "ob", "ub", "plinth"))
            d = g.get("through") or {}
            top, bottom = yo - ob, yo + ih + ub
            sl_o = yo if d.get("corner_top_left") and ob > 0 else top
            sl_u = yo + ih if d.get("corner_bottom_left") and ub > 0 else bottom
            sr_o = yo if d.get("corner_top_right") and ob > 0 else top
            sr_u = yo + ih if d.get("corner_bottom_right") and ub > 0 else bottom
            ob_x0 = xi - (sl if d.get("corner_top_left") else 0)
            ob_x1 = xi + iw + (sr if d.get("corner_top_right") else 0)
            ub_x0 = xi - (sl if d.get("corner_bottom_left") else 0)
            ub_x1 = xi + iw + (sr if d.get("corner_bottom_right") else 0)
            for r in ((xi - sl, sl_o, sl, sl_u - sl_o),             # left side
                      (xi + iw, sr_o, sr, sr_u - sr_o),             # right side
                      (ob_x0, top, ob_x1 - ob_x0, ob),             # top panel
                      (ub_x0, yo + ih, ub_x1 - ub_x0, ub)):         # bottom panel
                if r[2] > 0 and r[3] > 0:
                    p.drawRect(QtCore.QRectF(*r))
            if sk > 0:
                p.setBrush(_CABINET.darker(125))
                p.drawRect(QtCore.QRectF(xi - sl, bottom, sl + iw + sr, sk))
            self._draw_bands(p, g.get("hinge_list") or (), xi, yo + ih, s)
        except RuntimeError:
            self._owner = None
        finally:
            p.end()

    def _draw_bands(self, p, bands, x0, y0, s):
        """Hinge cups on the doors (point 3, user 2026-12-02: see where they
        are without going to 3D): circle in its real size, height from the
        door's bottom edge beside it, towards the door's middle. Red = warning.
        x0/y0: screen point of the interior's bottom left, s: scale."""
        if not bands:
            return
        f = p.font()
        f.setPointSizeF(max(7.0, f.pointSizeF() * 0.85))
        p.setFont(f)
        fm = QtGui.QFontMetricsF(f)
        for b in bands:
            cx, cy = x0 + b["x"] * s, y0 - b["z"] * s
            r = max(3.0, b.get("d", 35.0) / 2 * s)
            color = QtGui.QColor(198, 40, 40) if b["warn"] else QtGui.QColor(40, 90, 160)
            p.setPen(QtGui.QPen(color, 1.5))
            p.setBrush(QtGui.QColor(color.red(), color.green(), color.blue(), 50))
            p.drawEllipse(QtCore.QPointF(cx, cy), r, r)
            text = f"{b['h']:g}"
            w = fm.horizontalAdvance(text)
            tx = cx + r + 3 if b["left"] else cx - r - 3 - w
            p.drawText(QtCore.QPointF(tx, cy + fm.ascent() / 2 - 1), text)

    def keyPressEvent(self, event):
        """Delete: remove the selected fixed shelf / partition."""
        if self._owner is not None and event.key() in (QtCore.Qt.Key_Delete, QtCore.Qt.Key_Backspace):
            try:
                self._owner._remove()
            except RuntimeError:
                self._owner = None
            return
        super().keyPressEvent(event)

    def mousePressEvent(self, event):
        if self._owner is None:
            return
        self.setFocus()
        try:
            (ox, oy, bw, bh), _s, _g = self._location()
            # so the editor tells a click into the picture (board selected -> the
            # board's page) from a selection made by the program
            self._owner._click_in_image = True
            try:
                self._owner._mouse_press(event.x() - ox, event.y() - oy, bw, bh)
            finally:
                self._owner._click_in_image = False
        except RuntimeError:
            self._owner = None


class FrontView(QtWidgets.QWidget):
    """Content of the "Front" tab: only the drawing (D23). What goes into a
    compartment is in the task panel (compartment_page.py)."""

    def __init__(self, ia, to_3d, dims):
        super().__init__()
        self._ia = ia
        left = QtWidgets.QVBoxLayout(self)
        head = QtWidgets.QHBoxLayout()
        self.btn_3d = QtWidgets.QPushButton(_tr("To the 3D view"))
        self.btn_3d.clicked.connect(to_3d)
        head.addWidget(self.btn_3d)
        head.addStretch(1)
        head.addWidget(QtWidgets.QLabel(
            _tr("Click a compartment. What goes in is shown in the task panel.")))
        left.addLayout(head)
        self.face = _FrontFace(ia, dims)
        self.face.setMinimumSize(300, 300)
        left.addWidget(self.face, 1)
        bottom = QtWidgets.QLabel(_tr("Empty compartments can only be clicked here."))
        bottom.setEnabled(False)
        left.addWidget(bottom)
        ia.more_faces.append(self.face)

    def resolve(self):
        """Zeichenflaeche vom InnenausbauWidget trennen."""
        try:
            if self.face in self._ia.more_faces:
                self._ia.more_faces.remove(self.face)
        except RuntimeError:
            pass
        self.face._owner = None      # paints nothing more of the widget afterwards


class CompartmentShelves(QtWidgets.QWidget):
    """"Shelves: N, adjustable or fixed" (D24) - one row instead of the
    choice "Adjustable shelves". adjustable = evenly on the hole row, fixed
    position = single (one hole set each, heights evenly spread, then
    adjustable per shelf). The detail fields (hole pattern, heights) are
    still shown below by the InteriorWidget."""

    def __init__(self, ia):
        super().__init__()
        self._ia = ia
        self._still = False
        row = QtWidgets.QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(QtWidgets.QLabel(_tr("Shelves:")))
        self.sb_count = QtWidgets.QSpinBox()
        self.sb_count.setRange(0, 20)
        self.sb_count.setObjectName("shelves_count")
        row.addWidget(self.sb_count)
        self.rb_adjustable = QtWidgets.QRadioButton(_tr("adjustable"))
        # both removable on shelf supports; "fixed position" = one own height per
        # shelf (built in would be a fixed shelf, D34)
        self.rb_fixed = QtWidgets.QRadioButton(_tr("fixed position"))
        group = QtWidgets.QButtonGroup(self)
        for rb in (self.rb_adjustable, self.rb_fixed):
            group.addButton(rb)
            row.addWidget(rb)
        self.rb_adjustable.setChecked(True)
        row.addStretch(1)
        self.load()
        self.sb_count.valueChanged.connect(self._write)
        self.rb_fixed.toggled.connect(self._write)

    def load(self):
        ia = self._ia
        path = ia._bottom_path()
        b = ia._bottom_dict(ia._get_node(path)) if path is not None else {}
        mode = b.get("mode", "none")
        n = (int(b.get("count") or 0) if mode == "even" else
             len(b.get("entries") or []) if mode == "single" else 0)
        self._still = True
        self.sb_count.setValue(n)
        (self.rb_fixed if mode == "single" else self.rb_adjustable).setChecked(True)
        self._still = False

    def _write(self, *_):
        if self._still:
            return
        ia = self._ia
        if ia.compartment_if_empty() is None or ia._bottom_path() is None:
            return
        n = self.sb_count.value()
        if n == 0:
            ia._bottom_mode.setCurrentIndex(0)
        elif self.rb_adjustable.isChecked():
            ia._bottom_count.setValue(n)        # writes "even"
            if ia._bottom_mode.currentIndex() != 1:
                ia._bottom_mode.setCurrentIndex(1)
        else:
            path = ia._bottom_path()
            leaf = next((l for l in ia._leaves if l["path"] == path), None)
            height = (leaf["z1"] - leaf["z0"]) if leaf else ia._inner_h
            b = ia._bottom_dict(ia._get_node(path))
            thickness = int(b.get("thickness") or 19)
            clearance = max(0.0, (height - n * thickness) / (n + 1))
            from interior_dialog import _edges_new
            b["mode"] = "single"
            b["entries"] = [{"pos": int(round(clearance * (i + 1) + thickness * i)), "thickness": thickness,
                               "edges": _edges_new()} for i in range(n)]
            ia._bottom_mode.blockSignals(True)
            ia._bottom_mode.setCurrentIndex(2)
            ia._bottom_mode.blockSignals(False)
            ia._populate()


class FrontTab:
    """The tab in the main window: open, switch between 3D and front, close."""

    def __init__(self, ia, title, at_switch=None, dims=None, build=None):
        """build(to_3d) -> widget with resolve(): a view other than the front
        (e.g. connectors, round J)."""
        self._ia = ia
        self._dims = dims
        self._build = build or (lambda to_3d: FrontView(self._ia, to_3d, self._dims))
        self._title = title
        self._at_switch = at_switch     # on_switch(front_active)
        self.view = None
        self._sub = None
        self._sub_3d = None
        self._max_3d = False
        self._front = False

    def _mdi(self):
        mw = FreeCADGui.getMainWindow()
        return mw.findChild(QtWidgets.QMdiArea) if mw else None

    def is_open(self):
        return self.view is not None

    def is_front(self):
        """Is this tab open and in front? If the window tab at the top is switched
        directly, the active window counts."""
        if self.view is None:
            return False
        mdi = self._mdi()
        active = mdi.activeSubWindow() if mdi is not None else None
        # only if there is a 3D window to switch to
        if active is not None and self._sub is not None and self._sub_3d is not None:
            self._front = active is self._sub
        return self._front

    def show_front(self):
        mdi = self._mdi()
        if self.view is None:
            self.view = self._build(self.show_3d)
            if mdi is not None:
                self._sub_3d = mdi.activeSubWindow()
                # window view (not tabs): if the maximised front tab closes, the 3D view
                # loses its maximised state and stays small at the top left (user
                # 2026-11-08) - remember it
                self._max_3d = self._sub_3d is not None and self._sub_3d.isMaximized()
                self._sub = mdi.addSubWindow(self.view)
                self._sub.setWindowTitle(self._title)
                self._sub.setAttribute(QtCore.Qt.WA_DeleteOnClose, False)
                self._sub.installEventFilter(_Close(self, self._sub))
                self._sub.showMaximized()
            else:
                self.view.setWindowTitle(self._title)
                self.view.show()
        if mdi is not None and self._sub is not None:
            mdi.setActiveSubWindow(self._sub)
        self._front = True
        if self._at_switch:
            self._at_switch(True)

    def show_3d(self):
        mdi = self._mdi()
        if mdi is not None and self._sub_3d is not None and self._sub_3d in mdi.subWindowList():
            mdi.setActiveSubWindow(self._sub_3d)
        self._front = False
        if self._at_switch:
            self._at_switch(False)

    def close(self):
        """Tab gone (editor closed). The 3D view becomes active again."""
        if self.view is None:
            return
        view, self.view = self.view, None
        self._front = False
        view.resolve()
        mdi = self._mdi()
        if mdi is not None and self._sub is not None:
            sub, self._sub = self._sub, None
            sub.removeEventFilter(sub.findChild(_Close))
            view.hide()
            # not mdi.removeSubWindow: it leaves the tab without a parent and
            # shown, it flashed as a window of its own (user 2026-12-16)
            sub.hide()
            holder = QtWidgets.QWidget()
            sub.setParent(holder)
            holder.deleteLater()
            if self._sub_3d is not None and self._sub_3d in mdi.subWindowList():
                mdi.setActiveSubWindow(self._sub_3d)
                if self._max_3d:
                    self._sub_3d.showMaximized()
        view.deleteLater()
        if self._at_switch:
            self._at_switch(False)


class _Close(QtCore.QObject):
    """If the user closes the front tab themselves, it counts like "3D"."""

    def __init__(self, tab, sub):
        super().__init__(sub)          # child of the window: lives as long as it
        self._tab = tab

    def eventFilter(self, obj, ev):
        if ev.type() == QtCore.QEvent.Close:
            ev.ignore()
            QtCore.QTimer.singleShot(0, self._tab.close)
            return True
        return False
