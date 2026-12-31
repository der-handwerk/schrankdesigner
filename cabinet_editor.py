"""
cabinet_editor.py - the new cabinet editor in the FreeCAD task panel
(UI/UX rebuild, step E1, user 2026-11-08).

On the left stays the real 3D view, on the right the task panel: at the
top always the basic settings (name, width, height, depth, board), below
them the page of the clicked part (click in 3D, front view).

Editor rebuild (2026-11-30): every input is bound to the CabinetModel
(model.py, widgets.Binder); the model runs the rules and writes only what
changed. The interior tree, connector drawing and cut-out list are the
editor's own panels (editor_panels.py), handed to the model as JSON.

Every change shows up in the 3D picture after a short pause (D19).
Everything runs in ONE transaction: OK applies, Cancel takes it all back.
"""

import json
import FreeCAD
import FreeCADGui

try:
    from PySide2 import QtWidgets, QtCore, QtGui
except ImportError:
    from PySide6 import QtWidgets, QtCore, QtGui

import front_view
import project
import side_length
import part_names
import plinth_builder
import divider
import rails
import connectors
import connector_catalog
import feature_switches
import editor_style
import fields
import choices
import settings as ES

# Markers for part page rows (see CabinetEditor._sides)
AUTO = object()   # take the label from the tab
SPAN = object()   # field is a whole row
# Checks: all heads open, so they find fields visible as before
ALL_HEADS_IS_OPEN = False

import compartment_page
import widgets
import i18n

_tr = i18n.translator("cabinet_editor")
compartment_page.SPAN_ = SPAN

# Short pause after the last input before rebuilding (D19)
PAUSE_MS = 300
_TICK_MS = 100


def _at(key):
    """Feature on for this release? (feature_switches.py, D334 b: only the
    input disappears, it is always built)"""
    return feature_switches.at(key)


def _if(key, row_list):
    """row_list only if the feature is on, otherwise no rows."""
    return row_list() if _at(key) else []

def _style_toggle(w):
    """3D | Front: the active button filled (editor_style, user 2026-11-08)."""
    return editor_style.style_selected(w, "QPushButton")


# Inner parts that belong to the front view (label start); do not offer
# them as "behind" in 3D (user 2026-11-24)
_INNER_PARTS = (_tr("Divider board"), _tr("Partition"), _tr("Shelf"), _tr("Loose shelf"),
               _tr("Adjustable shelf"), _tr("Lipping"))


class _Info(QtWidgets.QLabel):
    """Note of a dialog label (e.g. "folgt der allgemeinen Plattendicke").
    Since user 2026-11-24 no (i) symbol any more: the text goes as a tooltip
    onto the field before it (target), the symbol stays invisible. Follows
    tooltip changes of the source."""

    def __init__(self, source):
        super().__init__()
        self._editor_own = True
        self._source = source
        self._target = None
        large = 14
        pm = QtGui.QPixmap(large, large)
        pm.fill(QtCore.Qt.transparent)
        p = QtGui.QPainter(pm)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        color = self.palette().color(QtGui.QPalette.WindowText)
        p.setPen(QtGui.QPen(color, 1.2))
        p.drawEllipse(QtCore.QRectF(1, 1, large - 2, large - 2))
        p.setBrush(color)
        p.drawEllipse(QtCore.QRectF(large / 2 - 1, 3.2, 2, 2))
        p.drawRect(QtCore.QRectF(large / 2 - 0.8, 6, 1.6, 5))
        p.end()
        self.setPixmap(pm)
        self.setToolTip(source.toolTip())
        source.installEventFilter(self)

    def eventFilter(self, obj, ev):
        if ev.type() == QtCore.QEvent.ToolTipChange:
            self.setToolTip(obj.toolTip())
            self._pass_on()
        return False

    def on(self, target):
        """Put the note as a tooltip on target (instead of a symbol)."""
        self._target = target
        self._pass_on()

    def _pass_on(self):
        z = self._target
        if z is not None and z is not self._source and self._source.toolTip():
            z.setToolTip(self._source.toolTip())


class _ConnectorDefault(QtWidgets.QWidget):
    """Start page of the connector view (W6, D353, user 2026-11-24): the
    default of this cabinet per category, type, size, count, distances.
    Grey = from the settings; ↺ = back to the settings. A single joint is
    changed in the drawing."""

    CATEGORIES = (("cabinet", _tr("Corners, partitions and divider boards")),
                  ("shelf", _tr("Shelves")))

    def __init__(self, vw):
        super().__init__()
        self._editor_own = True
        self.vw = vw
        self._fields = {}
        self._note = {}
        vb = QtWidgets.QVBoxLayout(self)
        vb.setContentsMargins(0, 0, 0, 0)
        t = QtWidgets.QLabel(_tr("Default for this cabinet. Grey: as in the settings. To change only one "
                                 "joint: click it in the drawing."
                                 ))
        t.setWordWrap(True)
        vb.addWidget(t)
        da = {j.get("category") for j in vw._joints}
        for cat, title in self.CATEGORIES:
            if cat != "cabinet" and cat not in da:
                continue
            head = QtWidgets.QLabel(_tr(title))
            f = head.font()
            f.setBold(True)
            head.setFont(f)
            head.setContentsMargins(0, 8, 0, 0)
            vb.addWidget(head)
            g = QtWidgets.QGridLayout()
            g.setHorizontalSpacing(6)
            vb.addLayout(g)
            typ = QtWidgets.QComboBox()
            for text, value in choices.items(choices.CONNECTOR_TYPE):
                typ.addItem(text, value)
            size = QtWidgets.QComboBox()
            # Guide value instead of count (D439): the count follows the length
            guide = QtWidgets.QDoubleSpinBox()
            guide.setRange(20, 2000)
            guide.setSuffix(" mm")
            front = QtWidgets.QDoubleSpinBox()
            back = QtWidgets.QDoubleSpinBox()
            for sb in (front, back):
                sb.setRange(0, 5000)
                sb.setSuffix(" mm")
            row_list = (("type", _tr("Type:"), typ), ("size", _tr("Size:"), size),
                      ("guide_mm", _tr("Distance between about:"), guide),
                      ("distance_front_mm", _tr("Distance front:"), front),
                      ("distance_back_mm", _tr("Distance back:"), back))
            for r, (field, text, w) in enumerate(row_list):
                lbl = QtWidgets.QLabel(text)
                button = QtWidgets.QPushButton("↺")
                button.setFixedWidth(28)
                button.setToolTip(_tr("As in the settings"))
                button.clicked.connect(lambda _c=False, k=cat, fe=field: self._set(k, fe, None))
                g.addWidget(lbl, r, 0)
                g.addWidget(w, r, 1)
                g.addWidget(button, r, 2)
                w.setObjectName(f"std_{cat}_{field}")
                self._fields[(cat, field)] = (lbl, w, button)
            # Shelf supports: count and position are set by the hole row (D417)
            self._note_text = _tr(
                "The pins sit in the hole row, one at the front and one at the back. You set the distances in "
                "the settings under Connectors."
                )
            note = QtWidgets.QLabel(self._note_text)
            note.setObjectName(f"std_{cat}_hole_row")
            note.setWordWrap(True)
            note.setStyleSheet("color: #666;")
            g.addWidget(note, len(row_list), 0, 1, 3)
            self._note[cat] = note
            g.setColumnStretch(3, 1)
            typ.currentIndexChanged.connect(
                lambda _i, k=cat, cb=typ: self._set(k, "type", cb.currentData()))
            size.currentTextChanged.connect(lambda v, k=cat: v and self._set(k, "size", v))
            guide.valueChanged.connect(lambda v, k=cat: self._set(k, "guide_mm", v))
            front.valueChanged.connect(lambda v, k=cat: self._set(k, "distance_front_mm", v))
            back.valueChanged.connect(lambda v, k=cat: self._set(k, "distance_back_mm", v))
            self._show(cat)

    def _std(self):
        return self.vw._overrides.setdefault(connectors.STANDARD, {})

    def _set(self, cat, field, value):
        all_ = self._std()
        entry = dict(all_.get(cat) or {})
        if value is None:
            entry.pop(field, None)
        else:
            entry[field] = value
        if field == "type":
            # the size belongs to the type
            if entry.get("size") not in connector_catalog.sizes(entry.get("type", "")):
                entry.pop("size", None)
        if entry:
            all_[cat] = entry
        else:
            all_.pop(cat, None)
        if not all_:
            self.vw._overrides.pop(connectors.STANDARD, None)
        self._show(cat)
        self.vw._canvas.update()

    def _show(self, cat):
        own = ((self.vw._overrides.get(connectors.STANDARD) or {}).get(cat)) or {}
        values = connectors.resolve_from_override(own, cat, self.vw._s)
        grey = self.palette().color(QtGui.QPalette.Disabled, QtGui.QPalette.Text).name()
        field_widgets = {fe: v for (k, fe), v in self._fields.items() if k == cat}
        for _l, w, _k in field_widgets.values():
            w.blockSignals(True)
        tcb = field_widgets["type"][1]
        tcb.setCurrentIndex(max(0, tcb.findData(values["type"])))
        names = connector_catalog.sizes(values["type"])
        cb = field_widgets["size"][1]
        cb.clear()
        cb.addItems(names)
        cb.setCurrentText(values.get("size") or "")
        field_widgets["guide_mm"][1].setValue(float(values.get("guide_mm") or 150.0))
        field_widgets["distance_front_mm"][1].setValue(float(values.get("distance_front_mm", 0.0)))
        field_widgets["distance_back_mm"][1].setValue(float(values.get("distance_back_mm", 0.0)))
        for fe, (lbl, w, button) in field_widgets.items():
            w.blockSignals(False)
            # grey as long as the value comes from the settings
            w.setStyleSheet("" if fe in own else "color: %s;" % grey)
            button.setEnabled(fe in own)
        for x in field_widgets["size"]:
            x.setVisible(bool(names))
        for x in field_widgets["type"]:
            x.setVisible(cat != "shelf")      # always shelf supports (D421)
        row = connector_catalog.hole_row(values["type"])
        without = connector_catalog.without(values["type"])      # glue only (D432)
        for fe in ("guide_mm", "distance_front_mm", "distance_back_mm"):
            for x in field_widgets[fe]:
                x.setVisible(not row and not without)
        for fe in ("height_mode", "height_value_mm"):
            for x in field_widgets.get(fe, ()):
                x.setVisible(not without)
        self._note[cat].setText(
            _tr("Glued only. No hole.") if connector_catalog.glue(values["type"])
            else _tr("Without connector. No hole.") if without else self._note_text)
        self._note[cat].setVisible(row or without)


class _ShowWhenCustom(QtCore.QObject):
    """Show the edge band row with thickness and material only for "Eigenes"
    (index 1). Child of the row; the connection goes with it."""

    def __init__(self, row, combo):
        super().__init__(row)
        self._row = row
        combo.currentIndexChanged.connect(self.show)
        self.show(combo.currentIndex())

    def show(self, i):
        self._row.setVisible(i == 1)


def _first_run(state):
    """A rule's first run, while its fields have no parent yet (the page
    places them after): setVisible(True) on a widget without a parent shows
    it as its own small window, top left, until the page takes it (user
    2026-12-29: "the little popup in the left corner"). Then it only clears
    the hide; the field shows with the page."""
    orig = QtWidgets.QWidget.setVisible

    def visible(w, on):
        if on and w.parentWidget() is None:
            w.setAttribute(QtCore.Qt.WA_WState_ExplicitShowHide, False)
            return
        orig(w, on)
    QtWidgets.QWidget.setVisible = visible
    try:
        state()
    finally:
        QtWidgets.QWidget.setVisible = orig


def _hidden(w):
    """Explicitly hidden? A new widget that was never shown also reports
    isHidden() True; that is how the page's own fields disappeared (parts,
    Equal/Size, dimensions; user 2026-11-09: "this has been gone for 2-3
    changes now"). Borrowed fields that the dialog logic hides got their
    hide() explicitly."""
    return w.isHidden() and w.testAttribute(QtCore.Qt.WA_WState_ExplicitShowHide)


class _Size(QtCore.QObject):
    """Calls if_() on every size change of the watched widget."""

    def __init__(self, if_, parent):
        super().__init__(parent)
        self._if = if_

    def eventFilter(self, obj, ev):
        if ev.type() == QtCore.QEvent.Resize:
            QtCore.QTimer.singleShot(0, self._if)
        return False


class _Follows(QtCore.QObject):
    """The editor's own label shows/hides with its field (the visibility of the
    fields is still controlled by the dialog). Child of the label; discarded
    with the part page."""

    def __init__(self, lbl, field):
        super().__init__(lbl)
        self._lbl = lbl
        field.installEventFilter(self)

    def eventFilter(self, obj, ev):
        # *ToParent: also comes while the task panel is not visible
        if ev.type() in (QtCore.QEvent.ShowToParent, QtCore.QEvent.HideToParent):
            self._lbl.setHidden(obj.isHidden())
        return False


def _compact(root):
    """Fields as wide as their content instead of the whole width (user
    2026-11-08: "these wide dropdowns are not necessary")."""
    for lay in root.findChildren(QtWidgets.QFormLayout):
        lay.setFieldGrowthPolicy(QtWidgets.QFormLayout.FieldsStayAtSizeHint)
    for c in root.findChildren(QtWidgets.QComboBox):
        c.setSizeAdjustPolicy(QtWidgets.QComboBox.AdjustToContents)


# Width of the edge band label on the part page (px)
_WIDTH_NAME = 100


def _two_widths(root):
    """Compartment and door page (D372): all number fields equally wide, all
    choice lists equally wide, each as wide as the widest needs (numbers at
    most 120, lists 140 to 200)."""
    numbers = [w for w in root.findChildren(QtWidgets.QAbstractSpinBox)
              if not isinstance(w.parentWidget(), QtWidgets.QComboBox)]
    # the compact edge band pairs keep their own width (two in a row, user 2026-12-14)
    listen = [w for w in root.findChildren(QtWidgets.QComboBox) if not getattr(w, "_own_width", False)]
    if numbers:
        px = min(120, max(max(w.sizeHint().width(), getattr(w, "_min_width", 0)) for w in numbers))
        for w in numbers:
            w.setFixedWidth(px)
    if listen:
        px = min(200, max(140, max(w.sizeHint().width() for w in listen)))
        for w in listen:
            w.setFixedWidth(px)


def _height_fixed(root):
    """Buttons, fields and lists keep their height (no squashing)."""
    if root is None:
        return
    for w in root.findChildren(QtWidgets.QWidget):
        if isinstance(w, (QtWidgets.QAbstractButton, QtWidgets.QAbstractSpinBox,
                          QtWidgets.QComboBox, QtWidgets.QLineEdit)):
            sp = w.sizePolicy()
            if sp.verticalPolicy() != QtWidgets.QSizePolicy.Fixed:
                sp.setVerticalPolicy(QtWidgets.QSizePolicy.Fixed)
                w.setSizePolicy(sp)
            # a smaller minimum (e.g. min-height in the style of the choice buttons)
            # would still let the layout squash
            h = w.sizeHint().height()
            if 0 < w.minimumHeight() < h:
                w.setMinimumHeight(h)


def _equal_wide(borrow, own=()):
    """All choice lists of a part page equally wide, all number fields equally
    wide, so the columns line up (user 2026-11-08: "Kantenband fields too
    wide and all the others are now scattered")."""
    field_widgets = borrow.borrowed()
    listen = [w for w in field_widgets if isinstance(w, QtWidgets.QComboBox)]
    numbers = [w for w in field_widgets if isinstance(w, QtWidgets.QAbstractSpinBox)]
    numbers += list(own)          # the page's own number fields (dimensions of the parts)
    names = [w for w in field_widgets if isinstance(w, QtWidgets.QLineEdit)]
    if listen:
        # at most 140: on the second opening Qt knows the real width
        # ("Unterboden durch" 151) and the page became 446 px wide (> 440,
        # found 2026-11-13); on the first opening it was 120
        px = min(140, max(110, max(w.sizeHint().width() for w in listen)))
        for w in listen:
            # do not cut off longer texts ("Vertikal (Vorga", W1f):
            # this list as wide as needed, at most 200
            borrow.width(w, max(px, min(200, w.sizeHint().width())))
    if numbers:
        px = max(70, max(w.sizeHint().width() for w in numbers))
        for w in numbers:
            borrow.width(w, px)
    for w in names:
        borrow.width(w, _WIDTH_NAME)


class _Borrowed:
    """Borrow widgets from their layout and later give them back to exactly
    that place (form row, box position or grid cell)."""

    def __init__(self, root):
        self._root = root
        self._places = []
        self._texts = []
        self._widths = []
        self._hidden = []

    def _place(self, w):
        parent = w.parentWidget()
        sa = parent.parentWidget() if parent is not None else None
        if isinstance(sa, QtWidgets.QScrollArea) and sa.widget() is w:
            return (sa, "scroll", None)
        for lay in self._root.findChildren(QtWidgets.QLayout):
            i = lay.indexOf(w)
            if i < 0:
                continue
            if isinstance(lay, QtWidgets.QFormLayout):
                return (lay, "shape", lay.getWidgetPosition(w))
            if isinstance(lay, QtWidgets.QGridLayout):
                return (lay, "grid", lay.getItemPosition(i))
            if isinstance(lay, QtWidgets.QBoxLayout):
                return (lay, "box", i)
        return None

    def borrow(self, w, text=None):
        """text: label of the widget (e.g. checkbox) while it is borrowed; the
        row has its own."""
        place = self._place(w)
        if place is not None:
            self._places.append((w, place))
            if place[1] == "scroll":
                place[0].takeWidget()
        if text is not None and hasattr(w, "setText"):
            self._texts.append((w, w.text()))
            w.setText(text)
        return w

    def width(self, w, px):
        """Fixed width while the widget is borrowed."""
        self._widths.append((w, w.minimumWidth(), w.maximumWidth()))
        w.setFixedWidth(px)

    def hide(self, w):
        """Hide the widget for that time (e.g. the old choice the page itself
        replaces); back() shows it again as before."""
        self._hidden.append((w, w.isHidden()))
        w.hide()

    def borrowed(self):
        return [w for w, _place in self._places]

    def back(self):
        for w, was in self._hidden:
            w.setHidden(was)
        self._hidden = []
        for w, text in self._texts:
            w.setText(text)
        self._texts = []
        for w, mini, maxi in self._widths:
            w.setMinimumWidth(mini)
            w.setMaximumWidth(maxi)
        self._widths = []
        for w, (lay, kind, pos) in reversed(self._places):
            # take along the visibility of now (the logic may have changed it on
            # the part page, e.g. "Keine")
            hidden = w.isHidden()
            if kind == "shape":
                lay.setWidget(pos[0], pos[1], w)
            elif kind == "grid":
                lay.addWidget(w, *pos)
            elif kind == "scroll":
                lay.setWidget(w)
            else:
                lay.insertWidget(pos, w)
            w.setHidden(hidden)
        self._places = []


def _icon_delete(w):
    """Red cross for "remove" (user 2026-12-25: the theme bin could not be
    recognised and looks different on every system; before 2026-11-13 a
    minus). Drawn at 32 px so it stays sharp on high-DPI screens."""
    pm = QtGui.QPixmap(32, 32)
    pm.fill(QtCore.Qt.transparent)
    p = QtGui.QPainter(pm)
    p.setRenderHint(QtGui.QPainter.Antialiasing)
    pen = QtGui.QPen(QtGui.QColor(200, 40, 40), 4)
    pen.setCapStyle(QtCore.Qt.RoundCap)
    p.setPen(pen)
    p.drawLine(8, 8, 24, 24)
    p.drawLine(24, 8, 8, 24)
    p.end()
    return QtGui.QIcon(pm)


class CutOutBlock(QtWidgets.QWidget):
    """Cut-outs of a board (user 2026-11-13). At the top the drawing of the
    board with dimension lines (step 2, D201 A: click a number, type,
    Enter). In the panel (user 2026-12-25) one row per cut-out, the selected
    one filled (also selected by a click in the drawing), "+ Ausschnitt"
    with the shapes in its menu, below the fields of the selected one:
    shape, size, distance to two edges and one tick per part it goes
    through. Writes into the list ed.panels.cutouts, the editor takes that
    over like any other input."""

    SHAPES = (("rect", _tr("Rectangle")), ("round", _tr("Round")), ("rect_rounded", _tr("Rectangle with radius")))

    def __init__(self, ed, part_id, path=None, targets=None):
        """path: way to the divider in the interior tree; then the cut-outs are
        stored on the board itself (D209, only this one board), otherwise in
        the cabinet list with "part". targets: [(part_id, text)], at the top
        "For:" to switch the board (worktop with end panels, user 2026-11-29)."""
        super().__init__()
        self._editor_own = True
        self.ed, self.path = ed, (list(path) if path is not None else None)
        self._part_id = part_id
        self.setObjectName("cut_outs")
        self.sel = None             # selected cut-out (index in ed.panels.cutouts)
        self._drawings = []      # open drawings (2D view)
        ed._from_block = self
        # Page rebuilt, the drawing of the same board is open: attach it to
        # this block
        tab = getattr(ed, "_from_tab", None)
        view = tab.view if tab is not None else None
        if view is not None:
            try:
                if view.block.path == self.path and view.block.part_id == self.part_id:
                    view.bind(self)
            except RuntimeError:
                view.bind(self)
        outer = QtWidgets.QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(4)
        # 3D | 2D: switch the main window between 3D and the drawing of the board
        # (user 2026-11-24, instead of "In der Zeichnung zeigen" and
        # "Zur 3D-Ansicht" in the drawing)
        style = editor_style.style_selected(self, "QPushButton")
        self._btn_3d = QtWidgets.QPushButton(_tr("3D"))
        self._btn_3d.setObjectName("cut_out_3d")
        self._btn_drawing = QtWidgets.QPushButton(_tr("2D"))
        self._btn_drawing.setObjectName("cut_out_draw")
        self._btn_drawing.setToolTip(_tr("The board large as a drawing. Click the dimensions on the dimension "
                                         "lines and change them."
                                           ))
        self._btn_3d.setToolTip(_tr("Back to the 3D view"))
        for b in (self._btn_3d, self._btn_drawing):
            b.setCheckable(True)
            b.setAutoDefault(False)
            b.setStyleSheet("QPushButton { min-width: 0px; padding: 3px 12px; }" + style)
        self._btn_drawing.clicked.connect(lambda _c=False: self.ed._show_cut_outs(self))
        self._btn_3d.clicked.connect(lambda _c=False: self.ed._from_tab.show_3d())
        self._list = QtWidgets.QWidget()
        self._vb = QtWidgets.QVBoxLayout(self._list)
        self._vb.setContentsMargins(0, 0, 0, 0)
        self._vb.setSpacing(4)
        outer.addWidget(self._list)
        zz = QtWidgets.QHBoxLayout()
        zz.setSpacing(0)
        lbl_to = QtWidgets.QLabel(_tr("View:"))
        zz.addWidget(lbl_to)
        zz.addSpacing(6)
        zz.addWidget(self._btn_3d)
        zz.addWidget(self._btn_drawing)
        zz.addStretch(1)
        outer.insertLayout(0, zz)
        lbls = [lbl_to]
        if targets and len(targets) > 1:
            fz = QtWidgets.QHBoxLayout()
            fz.setSpacing(0)
            lbl_for = QtWidgets.QLabel(_tr("For:"))
            fz.addWidget(lbl_for)
            fz.addSpacing(6)
            group = QtWidgets.QButtonGroup(self)
            for tid, text in targets:
                b = QtWidgets.QPushButton(text)
                b.setObjectName("ap_from_" + tid.replace(" ", "_"))
                b.setCheckable(True)
                b.setAutoDefault(False)
                b.setChecked(tid == part_id)
                b.setStyleSheet("QPushButton { min-width: 0px; padding: 3px 12px; }" + style)
                group.addButton(b)
                b.clicked.connect(lambda _c=False, x=tid: ed._ap_from_select(x))
                fz.addWidget(b)
            fz.addStretch(1)
            outer.insertLayout(0, fz)
            lbls.append(lbl_for)
        # Labels For/View and the field labels below equally wide: the
        # buttons line up (user 2026-11-29)
        probe = [QtWidgets.QLabel(_tr(t)) for t in ("Shape:", "Size:", "Radius:", "Distance:", "Through:")]
        self._wide = max(l_.sizeHint().width() for l_ in lbls + probe)
        for l_ in lbls:
            l_.setFixedWidth(self._wide)
        own = self._own()
        if own:
            self.sel = own[0][0]
        self.new()

    @property
    def part_id(self):
        """Current part_id; on the divider from the build list (interior_path), the
        number shifts when a divider is added elsewhere."""
        if self.path is None:
            return self._part_id
        try:
            for p in json.loads(getattr(self.ed.obj, "BuildList", "") or "[]"):
                if p.get("interior_path") == self.path and p.get("type") != "lipping":
                    return p.get("part_id")
        except Exception:
            pass
        return self._part_id

    def _data(self):
        """The list the cut-outs are stored in (cabinet or divider)."""
        if self.path is None:
            return self.ed.panels.cutouts
        div = self.ed.panels.interior._get_node(self.path).get("divider")
        return div.setdefault("cut_outs", []) if div is not None else []

    def _with_part(self, e):
        if self.path is None:
            e["part"] = self.part_id
        else:
            e.pop("part", None)
        return e

    def box(self):
        """World box (x0, x1, y0, y1, z0, z1) of the finished board including
        edge band from the build list (D202: dimensions from the finished edge)."""
        boxes = []
        source = self.ed.obj
        if self.part_id == "worktop" or str(self.part_id).startswith("end_panel_"):
            # under the worktop of another cabinet: show its worktop
            # (same rotation, D310: the distances to the edges fit)
            import worktop
            source = worktop.carrier(self.ed.obj) or source
        try:
            for p in json.loads(getattr(source, "BuildList", "") or "[]"):
                r = p.get("bounds") or {}
                if p.get("part_id") == self.part_id and isinstance(r.get("size"), list):
                    o, m = r["o"], r["size"]
                    boxes.append((o[0], o[0] + m[0], o[1], o[1] + m[1], o[2], o[2] + m[2]))
        except Exception:
            return None
        if not boxes:
            return None
        return tuple((min if k % 2 == 0 else max)(b[k] for b in boxes) for k in range(6))

    def edges(self):
        """((min, max) of the 1st axis, (min, max) of the 2nd axis) as names."""
        import cut_out
        box = self.box()
        a1, a2 = cut_out.faces_axes(box) if box else ("y", "z")
        return cut_out.EDGES_NAMES[a1], cut_out.EDGES_NAMES[a2]

    _edges = edges

    def _own(self):
        data = self._data()
        if self.path is not None:
            return list(enumerate(data))
        return [(i, e) for i, e in enumerate(data) if e.get("part") == self.part_id]

    entries = _own

    def entry(self, i):
        data = self._data()
        return data[i] if 0 <= i < len(data) else None

    def drawing_extra(self, z):
        self._drawings.append(z)

    def drawing_away(self, z):
        if z in self._drawings:
            self._drawings.remove(z)

    def _drawings_new(self):
        for z in list(self._drawings):
            try:
                z.update()
            except RuntimeError:
                self._drawings.remove(z)

    def select(self, i):
        """Selected in the drawing: the list follows (user 2026-12-25)."""
        changed = i != self.sel
        self.sel = i
        self._drawings_new()
        if changed:
            QtCore.QTimer.singleShot(0, self.new)

    def take_over(self, i, new):
        """New value from the drawing (click on a dimension figure)."""
        data = self._data()
        if 0 <= i < len(data):
            data[i] = self._with_part(dict(new))
            self.sel = i
            QtCore.QTimer.singleShot(0, self.new)     # fields show the value

    def lives(self):
        """False if Qt has already deleted the block (page rebuilt); it still
        reaches the data (Python only)."""
        try:
            import shiboken6
            return shiboken6.isValid(self) and shiboken6.isValid(self._vb)
        except ImportError:
            try:
                self._vb.count()
                return True
            except RuntimeError:
                return False

    def new(self):
        # Page rebuilt in the meantime (user 2026-11-14: "QVBoxLayout
        # already deleted" for a cut-out from the open view)
        if not self.lives():
            self._drawings_new()
            return
        while self._vb.count():
            w = self._vb.takeAt(0).widget()
            if w is not None:
                w.deleteLater()
        k1, k2 = self.edges()
        own = self._own()
        if self.sel not in [i for i, _e in own]:
            self.sel = own[-1][0] if own else None
        # one row per cut-out, the selected one filled (user 2026-12-25)
        self._rows = {}
        group = QtWidgets.QButtonGroup(self._list)
        group.setExclusive(True)
        style = editor_style.style_selected(self, "QPushButton")
        for nr, (i, e) in enumerate(own, start=1):
            row = QtWidgets.QWidget()
            h = QtWidgets.QHBoxLayout(row)
            h.setContentsMargins(0, 0, 0, 0)
            h.setSpacing(2)
            b = QtWidgets.QPushButton(self.row_text(nr, e))
            b.setObjectName(f"cut_out_row_{nr}")
            b.setCheckable(True)
            b.setAutoDefault(False)
            b.setChecked(i == self.sel)
            b.setStyleSheet("QPushButton { text-align: left; min-width: 0px; padding: 3px 8px; }" + style)
            b.clicked.connect(lambda _c=False, x=i: self._row_click(x))
            group.addButton(b)
            away = QtWidgets.QToolButton()
            away.setIcon(_icon_delete(away))
            away.setAutoRaise(True)
            away.setToolTip(_tr("Remove cut-out"))
            away.setObjectName(f"cut_out_away_{nr}")
            away.clicked.connect(lambda _c=False, x=i: self._away(x))
            h.addWidget(b, 1)
            h.addWidget(away)
            self._rows[i] = (nr, b)
            self._vb.addWidget(row)
        # one button for a new cut-out, the shapes in its menu
        plus = QtWidgets.QPushButton(_tr("+ Cut-out"))
        plus.setObjectName("cut_out_plus")
        plus.setAutoDefault(False)
        plus.setStyleSheet("QPushButton { min-width: 0px; padding: 3px 12px; }")
        menu = QtWidgets.QMenu(plus)
        for form, text in self.SHAPES:
            act = menu.addAction(_tr(text))
            act.setObjectName("cut_out_plus_" + form)
            act.triggered.connect(lambda _c=False, f=form: self._new_and_show(f))
        plus.setMenu(menu)
        pr = QtWidgets.QHBoxLayout()
        pr.setContentsMargins(0, 0, 0, 0)
        pr.addWidget(plus)
        pr.addStretch(1)
        pw = QtWidgets.QWidget()
        pw.setLayout(pr)
        self._vb.addWidget(pw)
        if self.sel is not None:
            self._vb.addWidget(self._entry(self.sel, self.entry(self.sel), k1, k2))
        self.view_state()
        self._drawings_new()

    def row_text(self, nr, e):
        """"Ausschnitt 1: Rechteck 100 × 60" (user 2026-12-25)."""
        names = dict(self.SHAPES)
        form = e.get("shape") if e.get("shape") in names else "rect"
        if form == "round":
            dim = "Ø{0:g}".format(float(e.get("diameter") or 0))
        else:
            dim = "{0:g} × {1:g}".format(float(e.get("width") or 0), float(e.get("height") or 0))
        return _tr("Cut-out {0}:").format(nr) + " " + _tr(names[form]) + " " + dim

    def _row_click(self, i):
        if i != self.sel:
            self.sel = i
            QtCore.QTimer.singleShot(0, self.new)
        self._drawings_new()

    def view_state(self):
        """3D | 2D shows what is in the main window."""
        if not self.lives():
            return
        r = getattr(self.ed, "_from_tab", None)
        two = bool(r is not None and r.is_open() and r.is_front()
                    and getattr(r.view, "block", None) is not None
                    and r.view.block.path == self.path
                    and r.view.block.part_id == self.part_id)
        self._btn_drawing.setChecked(two)
        self._btn_3d.setChecked(not two)

    def _label(self, text):
        lab = QtWidgets.QLabel(text)
        lab.setFixedWidth(getattr(self, "_wide", lab.sizeHint().width()))
        return lab

    def _spin(self, value, name, minimum=0):
        sb = QtWidgets.QSpinBox()
        sb.setRange(minimum, 5000)
        sb.setSuffix(" mm")
        sb.setValue(int(round(float(value or 0))))
        sb.setObjectName(name)
        sb.setFixedWidth(84)
        return sb

    def hit_list(self, e):
        """[(token, offset)] of the parts the cut-out e can go through, the
        board first (cut_out_parts, the same as the build)."""
        import cut_out_parts as CP
        box = self.box()
        if not box or not e:
            return []
        t = CP.host(self.ed.obj, self.part_id)
        its = CP.items(t, self.part_id, t)
        _pr, hit = CP.ordered(e, self.part_id, its, box, box, divider=self.path is not None)
        return hit

    def _entry(self, i, e, k1, k2):
        w = QtWidgets.QWidget()
        w.setObjectName("cut_out_fields")
        g = QtWidgets.QGridLayout(w)
        g.setContentsMargins(0, 4, 0, 0)
        g.setHorizontalSpacing(6)
        g.setVerticalSpacing(2)
        form = QtWidgets.QComboBox()
        form.setObjectName("cut_out_form")
        for mat_key, text in self.SHAPES:
            form.addItem(_tr(text), mat_key)
        form.setCurrentIndex(max(0, form.findData(e.get("shape") or "rect")))
        g.addWidget(self._label(_tr("Shape:")), 0, 0)
        g.addWidget(form, 0, 1, 1, 3)
        round_ = (e.get("shape") == "round")
        sb_b = self._spin(e.get("diameter") if round_ else e.get("width"), "cut_out_b", 1)
        sb_h = self._spin(e.get("height"), "cut_out_h", 1)
        sb_r = self._spin(e.get("radius"), "cut_out_r")
        g.addWidget(self._label(_tr("Ø:") if round_ else _tr("Size:")), 1, 0)
        g.addWidget(sb_b, 1, 1)
        if not round_:
            g.addWidget(QtWidgets.QLabel("×"), 1, 2)
            g.addWidget(sb_h, 1, 3)
        if e.get("shape") == "rect_rounded":
            g.addWidget(self._label(_tr("Radius:")), 2, 0)
            g.addWidget(sb_r, 2, 1)
        sb_a = self._spin(e.get("a"), "cut_out_a")
        sb_bb = self._spin(e.get("b"), "cut_out_bb")
        ref_a, ref_b = QtWidgets.QComboBox(), QtWidgets.QComboBox()
        for cb, edges, value in ((ref_a, k1, e.get("a_ref")), (ref_b, k2, e.get("b_ref"))):
            cb.addItem(_tr("from {0}").format(_tr(choices.SIDE_NAMES[edges[0]])), "min")
            cb.addItem(_tr("from {0}").format(_tr(choices.SIDE_NAMES[edges[1]])), "max")
            cb.setCurrentIndex(1 if value == "max" else 0)
        ref_a.setObjectName("cut_out_aref")
        ref_b.setObjectName("cut_out_bref")
        g.addWidget(self._label(_tr("Distance:")), 3, 0)
        g.addWidget(sb_a, 3, 1)
        g.addWidget(ref_a, 3, 2, 1, 2)
        g.addWidget(sb_bb, 4, 1)
        g.addWidget(ref_b, 4, 2, 1, 2)
        # the parts it goes through, one tick each (user 2026-12-25)
        lab_through = self._label(_tr("Through:"))
        lab_through.setAlignment(QtCore.Qt.AlignLeft | QtCore.Qt.AlignTop)
        lab_through.setToolTip(_tr("Every part behind the cut-out. Drawers and fronts stay whole."))
        g.addWidget(lab_through, 5, 0)
        parts_box = QtWidgets.QWidget()
        parts_box.setObjectName("cut_out_parts")
        pv = QtWidgets.QVBoxLayout(parts_box)
        pv.setContentsMargins(0, 2, 0, 0)
        pv.setSpacing(0)
        g.addWidget(parts_box, 5, 1, 1, 4)
        g.setColumnStretch(4, 1)

        def keep(new):
            """Fields of the entry that the size fields don't touch."""
            old = self._data()[i]
            for k in ("through_parts", "through", "wall_item"):
                if k in old:
                    new[k] = old[k]
            return new

        def write(*_):
            new = keep({"shape": form.currentData(),
                        "a": sb_a.value(), "a_ref": ref_a.currentData(),
                        "b": sb_bb.value(), "b_ref": ref_b.currentData()})
            if new["shape"] == "round":
                new["diameter"] = sb_b.value()
            else:
                new["width"], new["height"] = sb_b.value(), sb_h.value()
                if new["shape"] == "rect_rounded":
                    new["radius"] = sb_r.value() or 10
            self._data()[i] = self._with_part(new)
            self.sel = i
            nr_b = self._rows.get(i)
            if nr_b:
                nr_b[1].setText(self.row_text(nr_b[0], new))
            fill()
            self._drawings_new()
        for sb in (sb_b, sb_h, sb_r, sb_a, sb_bb):
            sb.valueChanged.connect(write)
        for cb in (ref_a, ref_b):
            cb.currentIndexChanged.connect(write)

        def fill():
            """The tick list for the current position (the parts hit change
            when the cut-out moves)."""
            import cut_out
            import cut_out_parts as CP
            while pv.count():
                x = pv.takeAt(0).widget()
                if x is not None:
                    x.deleteLater()
            e_now = self._data()[i]
            hit = self.hit_list(e_now)
            host = self.part_id
            if not hit:
                hit = [(host, 0.0)]
            cut = cut_out.resolve(e_now, host, hit)
            t = CP.host(self.ed.obj, host)
            for tk, _o in hit:
                cb = QtWidgets.QCheckBox(CP.name(t, tk))
                cb.setObjectName("cut_out_part_" + str(tk))
                cb.setChecked(tk in cut)
                if tk == host:
                    cb.setEnabled(False)        # the board itself, always
                else:
                    cb.toggled.connect(lambda on, x=tk: ticked(x, on))
                pv.addWidget(cb)
            if cut_out.gaps(hit, cut):
                note = QtWidgets.QLabel(_tr("Then a board stays standing behind the cut-out."))
                note.setObjectName("cut_out_gap_note")
                note.setWordWrap(True)
                pv.addWidget(note)

        def ticked(tk, on):
            import cut_out
            e_now = self._data()[i]
            hit = self.hit_list(e_now)
            cut = cut_out.resolve(e_now, self.part_id, hit)
            new = dict(e_now)
            new.pop("through", None)
            new["through_parts"] = cut_out.tick(hit, cut, tk, on)
            self._data()[i] = new
            QtCore.QTimer.singleShot(0, fill)
            self._drawings_new()

        fill()

        def form_new(*_):
            old = self._data()[i]
            write()
            new = self._data()[i]
            if new["shape"] == "round" and not old.get("diameter"):
                new["diameter"] = int(min(old.get("width") or 60, old.get("height") or 60))
            elif new["shape"] != "round" and old.get("shape") == "round":
                new["width"] = new["height"] = int(old.get("diameter") or 60)
            # round counts to the centre: the cut-out stays where it is
            if (new["shape"] == "round") != (old.get("shape") == "round"):
                import cut_out
                new.update(cut_out.keep_place(old, new))
            QtCore.QTimer.singleShot(0, self.new)     # other fields per shape
        form.currentIndexChanged.connect(form_new)
        return w

    def _new_and_show(self, form):
        # stay at the same place (user 2026-11-29: the page jumped up)
        self.ed._roles_hold()
        self._extra(form)
        self.ed._show_cut_outs(self)

    def _extra(self, form="rect"):
        import cut_out
        # on the divider (D209), worktop and end panel the cut-out first only
        # goes through this board, elsewhere through everything (as before)
        e = {"shape": form, "a": 50, "a_ref": "min", "b": 50, "b_ref": "min",
             "through_parts": cut_out.default_parts(self.part_id, self.path is not None)}
        self._with_part(e)
        if form == "round":
            e["diameter"] = 60
            e["a"] = e["b"] = 80        # to the centre: same place as a 60 square
        else:
            e["width"], e["height"] = 100, 60
            if form == "rect_rounded":
                e["radius"] = 10
        data = self._data()
        data.append(e)
        self.sel = len(data) - 1
        self.new()

    def _away(self, i):
        data = self._data()
        if 0 <= i < len(data):
            data.pop(i)
        if self.sel is not None and self.sel >= i:
            self.sel = max(0, self.sel - 1) if data else None
        QtCore.QTimer.singleShot(0, self.new)


class _ConnectorView(QtWidgets.QWidget):
    """Tab "Verbinder" (round J, D40): the field store's ConnectorWidget,
    filled fresh when opening; resolve() gives it back."""

    def __init__(self, panels, to_3d):
        super().__init__()
        self._panels = panels
        lay = QtWidgets.QVBoxLayout(self)
        # Frame like the front drawing (front_view): one row at the top, one at
        # the bottom; the same room, no size jump when switching
        # (user 2026-11-11)
        head = QtWidgets.QLabel(_tr("Click a joint. The settings are in the task panel."))
        head.setMinimumHeight(QtWidgets.QPushButton("x").sizeHint().height())
        lay.addWidget(head)
        panels.connectors_reload()
        self._vw = panels.connectors
        self._vw._lbl_info.hide()        # now stands at top/bottom
        lay.addWidget(self._vw, 1)
        bottom = QtWidgets.QLabel(_tr("Click beside: no joint selected, on the right the default of the cabinet."))
        bottom.setEnabled(False)
        bottom.setWordWrap(True)
        lay.addWidget(bottom)
        self._vw.show()

    def resolve(self):
        try:
            self._vw.hide()
            self._vw._lbl_info.show()
            self._panels.holder.layout().addWidget(self._vw)
        except RuntimeError:
            pass


class _Selection:
    """Clicks in 3D: which part of this cabinet is selected?"""

    def __init__(self, editor):
        self._ed = editor

    def _part(self, obj_name, sub):
        k = self._ed.obj
        for name in [obj_name] + str(sub or "").split("."):
            if name.startswith((k.Name + "_IAFront_", k.Name + "_IABox_")):
                return ("front", name)
            if name.startswith(k.Name + "_Part_"):
                o = k.Document.getObject(name)
                if o is not None:
                    suffix = getattr(o, "LabelSuffix", "") or None
                    # Divider: part page in 3D; shelf: its compartment in the front view
                    if suffix and suffix.startswith(("fixed_shelf_", "partition_")):
                        return ("divider3d_click", name)
                    if suffix and suffix.startswith(("shelf_", "loose_shelf_")):
                        return ("shelf3d", name)
                    return suffix
        return None

    def _foreign_cabinet(self, obj_name, sub):
        """The other cabinet the clicked object belongs to, or None
        (own part, room, anything else)."""
        k = self._ed.obj
        names = [n for n in [str(obj_name)] + str(sub or "").split(".") if n]

        def belongs(o):
            return any(n == o.Name or n.startswith(o.Name + "_") for n in names)
        if belongs(k):
            return None
        best = None
        for o in k.Document.Objects:
            if o is k or type(getattr(o, "Proxy", None)).__name__ != "CabinetFeature":
                continue
            if belongs(o) and (best is None or len(o.Name) > len(best.Name)):
                best = o
        return best

    def _lives(self):
        """Cabinet and file still exist (user 2026-11-19: TypeError when the
        cabinet was already gone and another click came)."""
        try:
            return bool(self._ed.obj.Name) and bool(self._ed.doc.Name) and not getattr(self._ed, "_to", False)
        except Exception:
            return False

    def addSelection(self, doc, obj, sub, pnt):
        if not self._lives():
            return
        if doc == self._ed.doc.Name and not self._ed.builds:
            if self._ed._depth.swallows():
                return
            if str(obj).startswith(self._ed.obj.Name + "_Connector_"):
                # a visible connector body clicked: its joint
                jid = self._ed._depth.joint_at(pnt)
                if jid is not None:
                    QtCore.QTimer.singleShot(0, lambda: self._ed._depth.open_joint(jid))
                return
            foreign = self._foreign_cabinet(obj, sub)
            if foreign is not None:
                # Part of another cabinet (D463, user 2026-11-27): like OK, then that
                # cabinet's editor on this part
                QtCore.QTimer.singleShot(0, lambda: self._ed._switch(foreign, obj, sub))
                return
            self._ed._depth.selected(self._part(obj, sub))
            self._ed._from_3d = True
            try:
                self._ed.show_part(self._part(obj, sub))
            finally:
                self._ed._from_3d = False

    def setSelection(self, doc):
        if not self._lives():
            return
        if doc == self._ed.doc.Name and not self._ed.builds:
            sel = FreeCADGui.Selection.getSelectionEx(doc)
            part = None
            if sel:
                part = self._part(sel[0].ObjectName, (sel[0].SubElementNames or [""])[0])
            self._ed.show_part(part)

    def clearSelection(self, doc):
        # doc is empty when the selection of all documents is cleared
        # The rebuild itself clears the selection; then stay on the page
        if not self._lives():
            return
        if doc in ("", None, self._ed.doc.Name) and not self._ed.builds:
            if self._ed._depth.swallows():
                return
            self._ed.show_part(None)

    def removeSelection(self, doc, obj, sub):
        pass


def _ray_box(p, r, box):
    """Distance along r (unit vector) from p at which the ray enters the
    axis-parallel box (x0, y0, z0, x1, y1, z1), otherwise None."""
    t0, t1 = -1e18, 1e18
    for a, (lo, hi) in enumerate(((box[0], box[3]), (box[1], box[4]), (box[2], box[5]))):
        pa, ra = (p.x, p.y, p.z)[a], (r.x, r.y, r.z)[a]
        if abs(ra) < 1e-12:
            if pa < lo or pa > hi:
                return None
            continue
        ta, tb = (lo - pa) / ra, (hi - pa) / ra
        if ta > tb:
            ta, tb = tb, ta
        t0, t1 = max(t0, ta), min(t1, tb)
        if t0 > t1:
            return None
    return t0 if t1 >= 0 else None


class _Depth:
    """Click in 3D and what lies behind it (probe, user 2026-11-11: the back
    panel cannot be clicked behind the doors). On a click the editor
    remembers all parts under the mouse, front to back; the head shows the
    ones behind as links ("Dahinter: Einlegeboden 1 · Rueckwand"). A second
    click on the same spot (shortly after, mouse hardly moved) selects the
    next part behind."""

    NEAR_PX = 4
    TIME_S = 2.5

    def __init__(self, editor):
        self._ed = editor
        self._stack = []          # [(key, object, sub, name)]
        self._idx = 0
        self._latest = None         # (pos, time)
        self._swallow = False
        self._key = None           # last selected in 3D
        self._view = self._cb = None
        try:
            gd = FreeCADGui.getDocument(editor.doc.Name)
            views = gd.mdiViewsOfType("Gui::View3DInventor") if gd else []
            if views:
                self._view = views[0]
                self._cb = self._view.addEventCallback("SoMouseButtonEvent", self._mouse)
        except Exception:
            self._view = self._cb = None

    def resolve(self):
        if self._view is not None and self._cb is not None:
            try:
                self._view.removeEventCallback("SoMouseButtonEvent", self._cb)
            except Exception:
                pass
        self._view = self._cb = None

    def swallows(self):
        return self._swallow

    def stack_under(self, pos):
        """Parts of this cabinet under pos (screen), front to back, each once.
        Computed ourselves (ray from the camera through the point against
        every part): FreeCAD's getObjectsInfo did not always deliver all hits."""
        import Part
        try:
            p = self._view.getPoint(int(pos[0]), int(pos[1]))
            r = self._view.getViewDirection()
        except Exception:
            return []
        if r.Length < 1e-9:
            return []
        r = FreeCAD.Vector(r).normalize()
        start = p - r * 1.0e5
        ray = Part.LineSegment(start, p + r * 1.0e5).toShape()
        k = self._ed.obj
        hits = []
        for o in self._ed.doc.Objects:
            if not o.Name.startswith(k.Name + "_") or not hasattr(o, "Shape"):
                continue
            vo = getattr(o, "ViewObject", None)
            if vo is not None and not vo.Visibility:
                continue
            key = self._ed._selection._part(o.Name, "")
            if key is None:
                continue
            sh = o.Shape
            if sh.isNull() or not sh.BoundBox.intersect(start, r):
                continue
            try:
                # Piece of the ray inside the part: its start = where it enters
                inner = ray.common(sh)
                corners = [v.Point for v in inner.Vertexes]
            except Exception:
                continue
            if not corners:
                continue
            depth = min((q - start).dot(r) for q in corners)
            hits.append((depth, key, o.Name, o.Label.split(" – ", 1)[-1]))
        # Connectors (only when shown in 3D): per joint its bodies, in cabinet
        # coordinates (user 2026-11-11)
        if connectors.in_3d(self._ed.doc):
            import cabinet_feature
            inv = k.Placement.inverse()
            pl, rl = inv.multVec(start), inv.Rotation.multVec(r)
            for j, _values, kb in cabinet_feature.connector_body(k):
                t = _ray_box(pl, rl, kb["box"])
                if t is not None:
                    name = _tr("Connector {0}").format(j.get("joint_label") or j["joint_id"])
                    hits.append((t, ("connectors", j["joint_id"]), "", name))
        out, seen = [], set()
        for _t, key, name, label in sorted(hits, key=lambda t: t[0]):
            if key in seen:
                continue
            # Inner parts (shelves, divider boards) belong to the front view; do not
            # offer them behind a door in 3D (user 2026-11-24)
            if out and (isinstance(key, tuple) and key[0] in ("shelf3d", "divider3d_click")
                        or str(label).split(" – ")[-1].startswith(_INNER_PARTS)
                        or name.startswith(k.Name + "_IABox_")):
                continue
            seen.add(key)
            out.append((key, name, "", label))
        return out

    def _mouse(self, info):
        import time
        if info.get("Button") != "BUTTON1" or info.get("State") != "DOWN" \
                or info.get("CtrlDown") or info.get("ShiftDown") or self._ed.builds:
            return
        pos = tuple(info.get("Position") or (0, 0))
        now = time.time()
        again = (self._latest is not None and len(self._stack) > 1
                   and abs(pos[0] - self._latest[0][0]) <= self.NEAR_PX
                   and abs(pos[1] - self._latest[0][1]) <= self.NEAR_PX
                   and now - self._latest[1] <= self.TIME_S)
        self._latest = (pos, now)
        if not again:
            # FreeCAD's selection can come before or after this callback
            self._stack = self.stack_under(pos)
            self._idx = self._index(self._key)
            QtCore.QTimer.singleShot(300, self._refresh)
            return
        # swallow FreeCAD's own selection of this click (the frontmost part
        # again), then select the next one behind
        self._swallow = True
        target = (self._idx + 1) % len(self._stack)
        QtCore.QTimer.singleShot(250, lambda: self.select(target))

    def _index(self, key):
        return next((i for i, e in enumerate(self._stack) if e[0] == key), 0)

    def selected(self, key):
        """A selection in 3D: where in the stack is it?"""
        self._key = key
        self._idx = self._index(key)

    def _refresh(self):
        if not getattr(self._ed, "_to", False):
            self._idx = self._index(self._key)
            self._ed._behind_show()

    def select(self, i):
        self._swallow = False
        if getattr(self._ed, "_to", False) or not (0 <= i < len(self._stack)):
            return
        self._idx = i
        _key, obj, sub, _name = self._stack[i]
        if isinstance(_key, tuple) and _key[0] == "connectors":
            self.open_joint(_key[1])
            return
        # after a door the editor shows the front drawing: back to 3D
        if self._ed._mode != "3d":
            self._ed._show_3d()
        FreeCADGui.Selection.clearSelection()
        FreeCADGui.Selection.addSelection(self._ed.doc.Name, obj, sub)

    def open_joint(self, jid):
        """Connector view with this joint selected."""
        if getattr(self._ed, "_to", False):
            return
        self._ed._show_connector()
        vw = self._ed.panels.connectors
        if any(j["joint_id"] == jid for j in vw._joints):
            vw._select(jid)

    def joint_at(self, pnt):
        """joint_id of the connector body at a point (world), otherwise None."""
        import cabinet_feature
        try:
            q = self._ed.obj.Placement.inverse().multVec(FreeCAD.Vector(*pnt))
        except Exception:
            return None
        best = None
        for j, _w, kb in cabinet_feature.connector_body(self._ed.obj):
            x0, y0, z0, x1, y1, z1 = kb["box"]
            # distance to the box (0 = inside)
            d = sum(max(lo - v, 0.0, v - hi) ** 2 for v, lo, hi in
                    ((q.x, x0, x1), (q.y, y0, y1), (q.z, z0, z1)))
            if best is None or d < best[0]:
                best = (d, j["joint_id"])
        return best[1] if best and best[0] < 4.0 else None

    def behind(self):
        """[(index, name)] of the parts that lie behind the clicked one in 3D."""
        if self._key is None:
            return []
        return [(i, n) for i, (_k, _o, _s, n) in list(enumerate(self._stack))[self._idx + 1:]]


class CabinetEditor:
    """Task panel (FreeCADGui.Control.showDialog) for a cabinet."""

    def __init__(self, obj, new=False):
        """new: the cabinet was just created ("Neuer Korpus", E7); the transaction
        for it is already open, Cancel removes it again."""
        self.obj = obj
        self.doc = obj.Document
        self.new = new
        self._at_name = obj.Name        # for scribe.EDITED (obj may be gone)
        self._at_input = {}             # scribe fields of the page (_scribe_field)
        # the editor's view of the cabinet (editor rebuild): inputs are bound
        # to the model, the model writes only what changed (update)
        import editor_panels
        import model as _model
        import wheel
        import widgets as _widgets
        self.model = _model.CabinetModel(obj)
        self.binder = _widgets.Binder(self.model)
        self.binder.changed.connect(self._changed)
        # edge band "Eigenes" brings back the band from the opening (_kb_input)
        self._kb_start_text = self.model.get("CabinetEdgeBands")
        self._rules = []                    # visibility from the model (_rule)
        # a worktop clears the top filler strip right away (as before); a
        # change like any other, written with the user's next one or on OK
        self.model.on_open()
        self.builds = False                    # during the rebuild: ignore the selection
        self._ia_still = False               # own change to the InteriorWidget
        with wheel.quiet():
            self.panels = editor_panels.Panels(self)
        self.form = QtWidgets.QWidget()
        # The wheel changes fields only after a click (user 2026-11-19)
        wheel.mark(self.form)
        wheel.mark(self.panels.holder)
        self.form.setWindowTitle((_tr("New cabinet: {0}") if new else
                                  _tr("Edit cabinet: {0}")).format(obj.Label))
        # not visible yet: wheel filter off during the build (speed
        # 2026-11-30); on showing, it sets the focus rule of the fields
        with wheel.quiet():
            self._build_ui()
        self._size_filter = _Size(self._roles_adjust, self.form)

        # what is unsaved when the editor opens is no edit of the user (the
        # opening rules): written with the next edit or on OK
        self._written = self._state()
        self._last = self._written
        self._quiet_since = 0
        self._timer = QtCore.QTimer()
        self._timer.setInterval(_TICK_MS)
        self._timer.timeout.connect(self._tick)

        if not new:
            self.doc.openTransaction(_tr("Edit cabinet"))
        self._timer.start()
        self._select_own()
        self._selection = _Selection(self)
        FreeCADGui.Selection.addObserver(self._selection)
        self._depth = _Depth(self)

    def _select_own(self):
        """Tree and 3D show the cabinet being edited (user 2026-12-29: a new
        cabinet's editor was open while the one selected before stayed
        highlighted). A selection inside this cabinet stays."""
        name = self.obj.Name
        try:
            sel = FreeCADGui.Selection.getSelectionEx(self.doc.Name)
            if any(x.ObjectName == name or x.ObjectName.startswith(name + "_")
                   or any(str(n).startswith(name + "_") for n in x.SubElementNames) for x in sel):
                return
            FreeCADGui.Selection.clearSelection()
            FreeCADGui.Selection.addSelection(self.doc.Name, name)
        except Exception:
            pass

    # ── Aufbau ────────────────────────────────────────────────────────────

    def _build_ui(self):
        vbox = QtWidgets.QVBoxLayout(self.form)
        vbox.setContentsMargins(4, 4, 4, 4)
        self._head_is_open = {}    # (page, heading) -> open (S1)
        # OK / Cancel right at the top like everywhere in FreeCAD (structure
        # rebuild S1, user 2026-11-24; before at the bottom, D146), buttons see
        # below (D358 point 2: in the same row as the views, on the right)
        self._top_lay = QtWidgets.QHBoxLayout()
        self._top_lay.addStretch(1)

        # Basic settings (D365/D367, user 2026-11-24): one head, inside it the
        # dimensions open, boards and room each their own head; with an open
        # part page one row
        reason = QtWidgets.QWidget()
        reason._editor_own = True
        gv = QtWidgets.QVBoxLayout(reason)
        gv.setContentsMargins(0, 0, 0, 0)
        dims = QtWidgets.QWidget()
        g = QtWidgets.QGridLayout(dims)
        g.setContentsMargins(0, 0, 0, 0)
        bd = self.binder
        g.addWidget(QtWidgets.QLabel(_tr("Name")), 0, 0)
        self._le_name = bd.text("Label")
        self._le_name.setPlaceholderText(_tr("e.g. base left, wall cabinet middle …"))
        g.addWidget(self._le_name, 0, 1, 1, 3)
        # Width, height, depth in one row (user 2026-11-08)
        self._sb_width = bd.length("Width", 100, 4000)
        self._sb_height = bd.length("Height", 100, 4000)
        self._sb_depth = bd.length("Depth", 100, 1500)
        for column, (text, w) in enumerate((
                (_tr("Width"), self._sb_width), (_tr("Height"), self._sb_height),
                (_tr("Depth"), self._sb_depth))):
            g.addWidget(QtWidgets.QLabel(text), 1, column + 1)
            g.addWidget(w, 2, column + 1)
        self._height_state()
        # Clear dimensions as an info row below their outer dimension (round J)
        inner = QtWidgets.QLabel(_tr("Inside"))
        inner.setToolTip(_tr("Clear width, height and depth (calculated)"))
        g.addWidget(inner, 3, 0)
        self._lbl_inner = []
        for column in range(3):
            w = QtWidgets.QLabel("–")
            w.setTextFormat(QtCore.Qt.RichText)
            self._lbl_inner.append(w)
            g.addWidget(w, 3, column + 1)
        self._inner_state()
        # Kitchen (point 4): the height follows the worktop height / top line
        self._cb_kitchen = bd.check("KitchenFollows", _tr("Height from the kitchen"))
        self._cb_kitchen.setToolTip(_tr("The values are in the settings under Kitchen."))
        self._kitchen_kind = compartment_page.Choice((("base", _tr("Base cabinet")),
                                           ("tall", _tr("Tall cabinet"))),
                                          lambda a: bd.user("KitchenKind", a), name="kitchen_kind")
        bd.custom("KitchenKind", self._kitchen_kind, self._kitchen_kind.set_)
        self._lbl_kitchen = QtWidgets.QLabel("")
        # the lines themselves, for the whole file (D569 b)
        self._lbl_ah = QtWidgets.QLabel(_tr("Worktop height"))
        self._sb_ah = bd.length("WorktopHeight", 500, 1500)
        self._lbl_ok = QtWidgets.QLabel(_tr("Top edge"))
        self._sb_ok = bd.length("KitchenTopEdge", 1000, 4000)
        for w in (self._sb_ah, self._sb_ok):
            w.setToolTip(_tr("Applies to all cabinets in this file."))
        # one thing per line (user 2026-12-02: the row got too wide): the
        # switch, then the kind, then the line(s) under the sizes, then the
        # calculation; all but the switch only while it is on
        g.addWidget(QtWidgets.QLabel(_tr("Kitchen")), 4, 0)
        g.addWidget(self._cb_kitchen, 4, 1, 1, 3)
        g.addWidget(self._kitchen_kind, 5, 1, 1, 3)
        g.addWidget(self._lbl_ah, 6, 0)
        g.addWidget(self._sb_ah, 6, 1)
        g.addWidget(self._lbl_ok, 7, 0)
        g.addWidget(self._sb_ok, 7, 1)
        # the calculation, always in sight (user 2026-12-02: "a real must
        # know": what is taken off the 910 mm)
        self._lbl_kitchen.setTextFormat(QtCore.Qt.RichText)
        self._lbl_kitchen.setWordWrap(True)
        g.addWidget(self._lbl_kitchen, 8, 1, 1, 4)
        self._hang_rows(g, bd, 9)
        self._height_state()
        g.setColumnStretch(4, 1)

        # Boards: board thickness with ↺ (couple the part thicknesses again) and
        # the lipping of the cabinet (it was only in the Material tab, D367)
        boards = QtWidgets.QWidget()
        boards._editor_own = True
        pf = QtWidgets.QFormLayout(boards)
        pf.setContentsMargins(8, 6, 8, 8)
        pz = QtWidgets.QWidget()
        ph = QtWidgets.QHBoxLayout(pz)
        ph.setContentsMargins(0, 0, 0, 0)
        self._sb_thickness = bd.length("CabinetThickness", 6, 50)
        self._btn_follow = QtWidgets.QToolButton()
        self._btn_follow.setText("↺")
        self._btn_follow.setToolTip(_tr("Let all part thicknesses follow the general value again"))
        self._btn_follow.clicked.connect(self._parts_follow)
        self._sb_lip = bd.length("LippingThickness", 0, 25)
        ph.addWidget(self._sb_thickness)
        ph.addWidget(self._btn_follow)
        ph.addStretch(1)
        pf.addRow(QtWidgets.QLabel(_tr("Board:")), pz)
        pf.addRow(QtWidgets.QLabel(_tr("Lipping:")), self._sb_lip)
        self._follow_state()
        k_boards = editor_style.Header(
            _tr("Boards"), boards, False, self._head_is_open, ("reason", "boards"),
            short=lambda: _tr("{0} · lipping {1}").format(self._sb_thickness.text(), self._sb_lip.text()))

        # Room: only with a room in the file
        room_w = QtWidgets.QWidget()
        room_w._editor_own = True
        rv = QtWidgets.QVBoxLayout(room_w)
        rv.setContentsMargins(8, 6, 8, 8)
        self._room_rows(rv)
        k_room = editor_style.Header(_tr("Room"), room_w, False, self._head_is_open, ("reason", "room"))
        self._room_frame = editor_style.section_frame(k_room, room_w)

        content = QtWidgets.QWidget()
        content._editor_own = True
        iv = QtWidgets.QVBoxLayout(content)
        iv.setContentsMargins(8, 6, 8, 8)
        iv.setSpacing(6)
        iv.addWidget(dims)
        self._lbl_wall = QtWidgets.QLabel("", content)
        self._lbl_wall.setWordWrap(True)
        self._lbl_wall.setStyleSheet("color: #b26a00;")
        iv.addWidget(self._lbl_wall)
        self._rule(self._wall_note)
        iv.addWidget(editor_style.section_frame(k_boards, boards))
        iv.addWidget(self._room_frame)
        self._head_reason = editor_style.Header(
            _tr("Basic settings"), content, True, None, None,
            short=lambda: "{0} · {1} × {2} × {3} · {4}".format(
                self._le_name.text(), self._sb_width.text(), self._sb_height.text(),
                self._sb_depth.text(), self._sb_thickness.text()))
        gv.addWidget(editor_style.section_frame(self._head_reason, content))
        self._room_show()
        # only attached below the view row (see there)
        # only in the cabinet view (D146, user 2026-11-12): in front and
        # connectors the room stays for their fields
        self._reason = reason

        # Three views in one row (navigation round, user 2026-11-11): the view
        # leads, the page on the right follows.
        # 3D = the parts, Front = compartments, fronts and inside, Verbinder =
        # the joints one by one.
        view = QtWidgets.QHBoxLayout()
        self._mode = "3d"
        self._latest3d = None             # last part page shown in 3D
        self._whole_group = {"3d": "more"}
        # "Korpus" instead of "3D" (D147, user 2026-11-12): like the breadcrumb
        self._btn_3d = QtWidgets.QPushButton(_tr("Cabinet"))
        self._btn_3d.setToolTip(_tr("The whole cabinet in 3D: click parts and set them up"))
        self._btn_front = QtWidgets.QPushButton(_tr("Front & inside").replace("&", "&&"))
        self._btn_front.setToolTip(_tr("Divide compartments, fronts and interior"))
        self._btn_verb = QtWidgets.QPushButton(_tr("Connectors"))
        self._btn_verb.setObjectName("view_connector")
        self._btn_verb.setToolTip(_tr("Each joint on its own: click it in the drawing"))
        group = QtWidgets.QButtonGroup(self.form)
        for b in (self._btn_3d, self._btn_front, self._btn_verb):
            b.setCheckable(True)
            group.addButton(b)
            view.addWidget(b)
        self._btn_3d.setChecked(True)
        if not _at("connectors"):                         # Release R4
            self._btn_verb.hide()     # only hide: show() without a parent = its own window
        style = _style_toggle(self.form)
        # narrow: as wide as the text, otherwise the row with OK and Cancel
        # gets wider than the task panel (user 2026-11-24)
        self._narrow = "QPushButton { min-width: 0px; padding: 3px 9px; }"
        for b in (self._btn_3d, self._btn_front, self._btn_verb):
            b.setStyleSheet(self._narrow + style)
            # never narrower than the text (user 2026-12-14, Windows: the text was
            # cut on both sides)
            b.setSizePolicy(QtWidgets.QSizePolicy.Fixed, QtWidgets.QSizePolicy.Fixed)
        # Fronts see-through (D46): see what is behind the doors
        # "Fronten durchsichtig" instead of only "Durchsichtig" (user 2026-11-12:
        # not a good name, it only affects the fronts)
        self._cb_through = QtWidgets.QCheckBox(_tr("Fronts see-through"))
        self._cb_through.setObjectName("fronts_transparent")
        self._cb_through.setToolTip(_tr("Show the fronts of this cabinet see-through. Default for new "
                                        "cabinets: Settings > Display."
                                      ))
        self._cb_through.setChecked(bool(getattr(self.obj, "FrontsTransparent", False)))
        self._cb_through.toggled.connect(self._transparent)
        # Connectors as bodies in 3D (N2, D64): in the row of the 3D view,
        # that is where you see them (in the connector view the drawing covers
        # the 3D, user 2026-11-11)
        self._cb_verb3d = QtWidgets.QCheckBox(_tr("Show connectors"))
        self._cb_verb3d.setObjectName("connectors_3d")
        self._cb_verb3d.setToolTip(_tr("Shows all connectors of this file in 3D. The cabinet becomes see-through."
                                       ))
        self._cb_verb3d.setChecked(connectors.in_3d(self.doc))
        self._cb_verb3d.toggled.connect(self._connector_3d)
        # Hardware in 3D (D312 a, user 2026-11-22), off by default
        import hardware3d
        self._cb_hardware3d = QtWidgets.QCheckBox(_tr("Show hardware"))
        self._cb_hardware3d.setObjectName("hardware_3d")
        self._cb_hardware3d.setToolTip(_tr("Shows cup hinges, mounting plates and runners of this file in 3D."))
        self._cb_hardware3d.setChecked(hardware3d.in_3d(self.doc))
        self._cb_hardware3d.toggled.connect(self._hardware_3d)
        # Grain as strokes in 3D (user 2026-11-14, D216): for all cabinets of
        # the file, display only
        import grain3d
        self._cb_grain = QtWidgets.QCheckBox(_tr("Show grain"))
        self._cb_grain.setObjectName("grain_3d")
        self._cb_grain.setToolTip(_tr("Shows the grain of all parts of this file as three strokes, short, long, short."
                                         ))
        self._cb_grain.setChecked(grain3d.in_3d(self.doc))
        self._cb_grain.toggled.connect(self._grain_3d)
        # Scribe in 3D (user 2026-11-26): red pieces at the edges
        import scribe
        self._cb_scribe = QtWidgets.QCheckBox(_tr("Show scribe"))
        self._cb_scribe.setObjectName("scribe_3d")
        self._cb_scribe.setToolTip(_tr("Shows the scribe on fillers and plinth panels of this file red in 3D."
                                          ))
        self._cb_scribe.setChecked(scribe.in_3d(self.doc))
        self._cb_scribe.toggled.connect(self._scribe_3d)
        # Solid inserts of the grips (user 2026-12-21), off by default
        import grip3d
        self._cb_inserts = QtWidgets.QCheckBox(_tr("Show grip inserts"))
        self._cb_inserts.setObjectName("grip_inserts_3d")
        self._cb_inserts.setToolTip(_tr("Shows the solid wood glued in for the grips of this file in 3D. "
                                        "On the finished front the veneer covers it."))
        self._cb_inserts.setChecked(grip3d.in_3d(self.doc))
        self._cb_inserts.toggled.connect(self._inserts_3d)
        # the switches in a drop-down field "Anzeigen" next to the views
        # (D358 point 2, user 2026-11-24: before, four rows below each other,
        # not in line with the buttons)
        self._show_pop = QtWidgets.QFrame(self.form, QtCore.Qt.Popup)
        self._show_pop.setObjectName("show_field")
        self._show_pop.setFrameShape(QtWidgets.QFrame.StyledPanel)
        switch = QtWidgets.QVBoxLayout(self._show_pop)
        switch.setContentsMargins(8, 6, 8, 6)
        switch.setSpacing(4)
        self._display_switch = (self._cb_through, self._cb_verb3d,
                                  self._cb_hardware3d, self._cb_grain, self._cb_scribe,
                                  self._cb_inserts)
        for cb in self._display_switch:
            switch.addWidget(cb)
            cb.toggled.connect(self._show_text)
        self._btn_show = QtWidgets.QPushButton()
        self._btn_show.setObjectName("show")
        self._btn_show.setAutoDefault(False)
        self._btn_show.setToolTip(_tr("What can be seen in 3D: fronts see-through, connectors, hardware, grain"
                                          ))
        self._btn_show.clicked.connect(self._show_on)
        self._btn_show.setStyleSheet(self._narrow)
        self._btn_show.setSizePolicy(QtWidgets.QSizePolicy.Fixed, QtWidgets.QSizePolicy.Fixed)
        view.addSpacing(6)
        view.addWidget(self._btn_show)
        self._show_text()
        view.addLayout(self._top_lay)
        # Switches per release (feature_switches.py); hide() without a parent is
        # harmless, show() would make its own window
        if not _at("connectors"):
            self._cb_verb3d.hide()
        if not _at("material"):
            self._cb_grain.hide()
        if not _at("grips"):
            self._cb_inserts.hide()
        vbox.addLayout(view)
        # everything below the view row scrolls in its own area, the row with
        # OK/Cancel stays at the top (user 2026-11-29: it scrolled away with the
        # rest, wide pages pushed OK/Cancel out of the picture).
        # Height: as high as the task panel (_roles_adjust)
        self._roles = QtWidgets.QScrollArea()
        self._roles.setObjectName("editor_roles")
        self._roles.setWidgetResizable(True)
        self._roles.setFrameShape(QtWidgets.QFrame.NoFrame)
        self._roles.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAsNeeded)
        # Background like the window (an area of its own stayed light with white
        # text in the dark theme, user 2026-11-08)
        self._roles.viewport().setBackgroundRole(QtGui.QPalette.Window)
        self._roles.viewport().setAutoFillBackground(False)
        roles_inner = QtWidgets.QWidget()
        roles_inner.setAutoFillBackground(False)
        rbox = QtWidgets.QVBoxLayout(roles_inner)
        rbox.setContentsMargins(0, 0, 4, 0)
        self._roles.setWidget(roles_inner)
        self._roles.setMinimumHeight(300)
        vbox.addWidget(self._roles, 1)
        self._outer_roles = None
        # View row right at the top, basic settings below it (user
        # 2026-11-12): this way the row stands at the same place in every view
        rbox.addWidget(reason)
        self._tab = front_view.FrontTab(
            self.panels.interior, _tr("Front: {0}").format(self.obj.Label), self._view_switched,
            dims=self._cabinet_dims)
        # Connectors: drawing on the left, opened via the Verbinder button in the view row
        self._verb_tab = front_view.FrontTab(
            self.panels.interior, _tr("Connectors: {0}").format(self.obj.Label),
            self._verb_switch, build=lambda to_3d: _ConnectorView(self.panels, to_3d))
        # Cut-outs: drawing of a board, opened from its page
        # ("Ausschnitt zeichnen", user 2026-11-13)
        import cut_out_drawing
        self._from_block = None
        self._from_tab = front_view.FrontTab(
            self.panels.interior, _tr("Cut-outs: {0}").format(self.obj.Label), self._from_switch,
            build=lambda to_3d: cut_out_drawing.CutOutView(self._from_block, to_3d))
        self._btn_front.clicked.connect(self._show_front)
        self._btn_3d.clicked.connect(self._show_3d)
        self._btn_verb.clicked.connect(self._show_connector)
        self.panels.connectors.selection_changed.connect(self._verb_selection)
        self.panels.interior.selection_changed.connect(self._ia_selection)
        # Space of the boxes behind a door as in the build (shelves, D159)
        import interior_builder
        self._measure_hook()
        self.panels.interior.box_space = (
            lambda node, z0, z1: interior_builder.inner_box_space(self.obj, node, z0, z1))
        # Boxes behind the door as built, with the 32 grid (D162)
        self.panels.interior.box_location = (
            lambda node, z0, z1: interior_builder.inner_drawer_boxes_location(self.obj, node, z0, z1))

        # Head as a breadcrumb: "Korpus > Seite links", "Front > Fach A";
        # the first word leads to the overview (round L, instead of the button
        # "Ganzer Korpus")
        head = QtWidgets.QHBoxLayout()
        self._lbl_part = QtWidgets.QLabel()
        self._lbl_part.setStyleSheet("font-weight: 600;")
        self._btn_whole = QtWidgets.QPushButton()
        self._btn_whole.setFlat(True)
        self._btn_whole.setObjectName("breadcrumb")
        self._btn_whole.setCursor(QtCore.Qt.PointingHandCursor)
        self._btn_whole.setToolTip(_tr("Back to the overview"))
        self._btn_whole.clicked.connect(self._to_overview)
        # middle link: the range above a compartment or board (draft
        # v7: "Front › Fach B › Fach B2"), replaces the button "Zum Bereich"
        self._btn_top = QtWidgets.QPushButton()
        self._btn_top.setFlat(True)
        self._btn_top.setObjectName("breadcrumb_range")
        self._btn_top.setCursor(QtCore.Qt.PointingHandCursor)
        self._btn_top.setToolTip(_tr("To the divided range"))
        self._btn_top.clicked.connect(lambda: QtCore.QTimer.singleShot(0, self._to_range))
        self._btn_top.hide()
        head.addWidget(self._btn_whole)
        head.addWidget(self._btn_top)
        head.addWidget(self._lbl_part)
        # forward: the parts of a divided range as links after its title
        # (user 2026-12-14 3a: the breadcrumb only went back)
        self._below = QtWidgets.QWidget()
        self._below.setObjectName("breadcrumb_below")
        self._below_lay = QtWidgets.QHBoxLayout(self._below)
        self._below_lay.setContentsMargins(0, 0, 0, 0)
        self._below_lay.setSpacing(0)
        self._below.hide()
        head.addWidget(self._below)
        head.addStretch(1)
        # what lies behind the clicked part in 3D: buttons on the right in the
        # breadcrumb row (D358 point 8, before its own row "Dahinter:")
        self._lbl_behind = QtWidgets.QWidget()
        self._lbl_behind.setObjectName("behind")
        self._behind_lay = QtWidgets.QHBoxLayout(self._lbl_behind)
        self._behind_lay.setContentsMargins(0, 0, 0, 0)
        self._behind_lay.setSpacing(4)
        self._lbl_behind.hide()
        head.addWidget(self._lbl_behind)
        rbox.addLayout(head)
        # Notes of the last rebuild (S4, W1g: before only in the report); at the
        # bottom below the page, otherwise everything jumps when they come and go
        # (user 2026-11-27)
        self._memo = editor_style.Note()
        self._memo.setObjectName("build_notes")
        # one fixed row (user 2026-11-27: more or fewer notes made the page
        # flicker); all in the tooltip
        self._memo.setWordWrap(False)
        self._memo.setFixedHeight(self._memo.fontMetrics().height() + 8)
        # its text never holds the panel wide: opened with a long note, the
        # panel stayed 640 px wide and OK/Cancel lay outside (user 2026-12-16)
        self._memo.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Fixed)
        self._memo.setMinimumWidth(1)
        self._memo_style = self._memo.styleSheet()
        self._memo.hide()

        self._stack = QtWidgets.QStackedWidget()
        # Page 0: overview of the view (navigation round: tabs more parts,
        # fronts, drawers, material; before tiles).
        self._whole_holder = QtWidgets.QWidget()
        self._whole_lay = QtWidgets.QVBoxLayout(self._whole_holder)
        self._whole_lay.setContentsMargins(0, 0, 0, 0)
        self._whole_lay.addStretch(1)
        self._whole_inner = None
        self._stack.addWidget(self._whole_holder)
        # Page 1: the selected part
        # Page 1 without its own scroll area: the task panel scrolls itself; an
        # own one was too short and stayed light with white text in the dark
        # theme (user 2026-11-08)
        self._part_holder = QtWidgets.QWidget()
        self._part_holder_lay = QtWidgets.QVBoxLayout(self._part_holder)
        self._part_holder_lay.setContentsMargins(0, 0, 0, 0)
        self._part_inner = None
        self._new_part_side()
        self._stack.addWidget(self._part_holder)
        # the stack only as high as the page shown (user 2026-12-07: after a
        # long page the overview had empty space and opened scrolled down)
        self._stack.currentChanged.connect(self._stack_fit)
        self._stack_fit(self._stack.currentIndex())
        rbox.addWidget(self._stack, 1)
        vbox.addWidget(self._memo)

        # FreeCAD's own buttons are off (getStandardButtons); OK and Cancel
        # stand at the top (S1). Back at the front of the breadcrumb row
        # (user 2026-11-12: the breadcrumb alone was overlooked)
        self._btn_back = QtWidgets.QPushButton(_tr("‹ Back"))
        self._btn_back.setObjectName("editor_back")
        self._btn_back.setAutoDefault(False)
        self._btn_back.setToolTip(_tr("Back to the overview"))
        self._btn_back.clicked.connect(self._back_click)
        self._btn_back.hide()
        head.insertWidget(0, self._btn_back)
        # OK / Cancel as FreeCAD's own icons in the view row (user 2026-12-14,
        # 1a): one row that fits a narrow panel, no second row
        self._btn_ok = QtWidgets.QPushButton()
        self._btn_ok.setObjectName("editor_ok")
        self._btn_ok.setDefault(False)
        self._btn_ok.setAutoDefault(False)
        self._btn_cancel = QtWidgets.QPushButton()
        self._btn_cancel.setObjectName("editor_cancel")
        self._btn_cancel.setAutoDefault(False)
        self._btn_ok.clicked.connect(self.accept)
        for b, icon, text, mark in ((self._btn_ok, ":/icons/edit_OK.svg", _tr("OK"), "✓"),
                                    (self._btn_cancel, ":/icons/edit_Cancel.svg", _tr("Cancel"), "✕")):
            image = QtGui.QIcon(icon)
            if image.isNull():
                b.setText(mark)
            else:
                b.setIcon(image)
                b.setIconSize(QtCore.QSize(16, 16))
            b.setToolTip(text)
            b.setAccessibleName(text)
            b.setStyleSheet("QPushButton { min-width: 0px; padding: 3px 6px; }")
            b.setSizePolicy(QtWidgets.QSizePolicy.Fixed, QtWidgets.QSizePolicy.Fixed)
        self._btn_cancel.clicked.connect(self.reject)
        self._top_lay.addWidget(self._btn_ok)
        self._top_lay.addWidget(self._btn_cancel)
        # Esc still cancels (like FreeCAD's Cancel before)
        short = getattr(QtGui, "QShortcut", None) or QtWidgets.QShortcut   # PySide6 / PySide2
        esc = short(QtGui.QKeySequence(QtCore.Qt.Key_Escape), self.form)
        esc.setContext(QtCore.Qt.WidgetWithChildrenShortcut)
        esc.activated.connect(self.reject)

        self._borrow = _Borrowed(self.panels.holder)
        self._part = ""          # forces the first build
        self.show_part(None)
        self._notes_show()

    # ── Part pages (E2-E4) ────────────────────────────────────────────────
    # A page is a list of rows (label, field):
    #   field None       -> sub heading (label = text)
    #   label AUTO       -> the label the field has in the tab
    #   label SPAN       -> field is a whole row (e.g. a heading)
    #   field list       -> several fields in one row; in it a text =
    #                       own short label before the next field,
    #                       (widget, text) = widget with a different text

    def _kb_rows(self, part_id, edges, off=None):
        """The edges of a part page as one table (user 2026-12-24, the same
        lines as the Material rows): grey = inherited (the cabinet's row,
        the settings), black = this part's own (CabinetEdgeBands), unticked
        = none. off: {edge: tooltip}, greyed because it sits in a joint."""
        import edge_band
        import edge_band_field
        import material_page
        off = off or {}
        decors = self._board_decors()
        ek = edge_band.kinds(self._lies) or list(edge_band.KIND_NAMES)
        board = lambda: self._part_board_kind(part_id)
        names = [(k, t.rstrip(":")) for row in edges for k, t in row]
        cabinet_part = not part_id.startswith(("end_panel_", "worktop")) and not __import__(
            "row_edges").row_of(part_id)

        def build():
            lines = []
            for k, t in names:
                like_fronts = cabinet_part and k == "front"
                ln = material_page.EdgeRow(t, *self._kb_line(part_id, k), board, decors, ek,
                                           like_fronts=like_fronts,
                                           front_board=(lambda: self._row_block_board("fronts")) if like_fronts else None,
                                           name=f"{part_id}_{k}")
                if k in off:
                    for w in (ln.tick, ln.th, ln.kind, ln.decor):
                        w.setEnabled(False)
                        w.setToolTip(off[k])
                lines.append(ln)
            table = material_page.EdgeTable(lines, "", board, materials=_at("material"))
            table._editor_own = True
            # one refresh per model change (not one per edge); the board the
            # edges sit on may be the part's own (PartMaterials)
            for prop in ("CabinetEdgeBands", "CabinetMaterials", "PartMaterials"):
                self.binder.custom(prop, table, lambda _v, tb=table: tb.refresh())
            for (k, _t), ln in zip(names, lines):
                # the edge's input for checks and tools (mode: default / own / none)
                ln.tick._edge_row = ln
                self.binder.entry_input("CabinetEdgeBands", (part_id, k, "mode"), ln.tick)
            return table
        return [(_tr("Edges"), None), ("", build)]

    def _kb_line(self, part_id, edge):
        """(get, set) of one part edge for material_page.EdgeRow: own =
        CabinetEdgeBands[part_id][edge] ({"active": False} = none),
        inherited = what the build takes without it (_kb_inherited)."""
        prop, path = "CabinetEdgeBands", (part_id, edge)

        def get():
            e = self.model.entry(prop, path)
            own = dict(e) if isinstance(e, dict) and not __import__("edge_band").is_default(e) else None
            return own, self._kb_inherited(part_id, edge)

        def set_(v):
            if v is None:
                self.binder.user(prop, None, path=path)
            elif not v.get("active"):
                self.binder.user(prop, {"active": False}, path=path)
            else:
                self.binder.user(prop, {"active": True, "thickness": float(v.get("thickness") or 0),
                                        "kind": str(v.get("kind") or ""), "decor": str(v.get("decor") or "")},
                                 path=path)
        return get, set_

    def _kb_inherited(self, part_id, edge):
        """{active, thickness, kind, decor} of a part edge without its own:
        its Material row's (outer side, plinth, fillers), the worktop's for an
        end panel front, else the cabinet's (the rule the build uses)."""
        import edge_band
        import part_material
        import row_edges
        get = lambda p: project.get(self.doc, p)
        cab_rows = part_material.from_text(self.model.get("CabinetMaterials") or "")
        if row_edges.row_of(part_id):
            v = row_edges.edges(part_id, get, None, cab_rows)[edge]
            return {"active": bool(v.get("active")), "thickness": float(v.get("thickness") or 0),
                    "kind": v.get("kind", ""), "decor": v.get("decor", "")}
        if not hasattr(self, "_kb_default"):
            self._kb_default = edge_band.default_global(doc=self.doc)
        if edge == "front" and part_id.startswith("end_panel_"):
            w = self.model.entry("CabinetEdgeBands", ("worktop", "front"))
            if isinstance(w, dict) and w.get("active"):
                return {"active": True, "thickness": float(w.get("thickness") or 0),
                        "kind": w.get("kind", ""), "decor": w.get("decor", "")}
        if edge == "front":
            fl = part_material._cabinet_front(self.model.get("CabinetMaterials") or "")
            d = self._kb_default.get("front") or {}
            th = float(self.model.get("LippingThickness") or 0)
            fk = part_material.front_edge_kind(get, self.model.get("CabinetMaterials") or "")
            fd = fl.get("decor") or str(get("materials.cabinet.edge_front") or "")
            return {"active": th > 0, "thickness": th, "kind": fk or d.get("kind", ""),
                    "decor": "" if fd in ("", "board") else fd}
        import cabinet_kinds
        vals = {p: self.model.get(p) for p in cabinet_kinds._VALUE_PROPS}
        cab = edge_band.cabinet_setting(get, cab_rows, cabinet_kinds.visible_edges(cabinet_kinds.kind_of(vals), get))
        if edge == "back":
            v = cab["back"]
        else:
            seen = cabinet_kinds.outer_bands(vals, cab["top"]["active"], cab["bottom"]["active"]).get((part_id, edge))
            v = cab[seen] if seen else {"active": False, "thickness": cab[edge]["thickness"] or 2.0,
                                        "kind": cab[edge]["kind"], "decor": cab[edge]["decor"]}
        return {"active": bool(v.get("active")), "thickness": float(v.get("thickness") or 0),
                "kind": v.get("kind", ""), "decor": v.get("decor", "")}

    def _row_edge_rows(self, part_id):
        """Edge band of a part with its own Material row (outer side, plinth
        panel, filler, front filler; M9): every edge, named as the row names
        it (outside, next to the door ...), like the cabinet's own parts."""
        if not _at("material"):
            return []
        import material_page
        import row_edges
        row = row_edges.row_of(part_id)
        if row is None:
            return []
        names = row_edges.slot_names(row)
        label = lambda slot: material_page.SIDES[row][names[slot]][1] + ":"
        return self._kb_rows(part_id, (((("front", label("front")), ("back", label("back")))),
                                       (("top", label("top")), ("bottom", label("bottom")))))

    def _kb_end_panel_rows(self, side):
        """Edge band of an end panel (user 2026-12-17: only the worktop's could
        be set). Top only where the end panel goes up to the top; the bottom
        stands on the floor."""
        import worktop
        edges = [(("front", _tr("Front:")), ("back", _tr("Back:")))]
        if worktop.end_panel(worktop.carrier(self.obj) or self.obj, side) == "butt_end_panel":
            edges.append((("top", _tr("Top:")),))
        return self._kb_rows("end_panel_" + side, edges)

    def _kb_at_end_panel(self):
        """{edge of the worktop: tooltip} for the ends hidden in the joint with
        an end panel. With the worktop on top its end stays visible."""
        import worktop
        t = worktop.carrier(self.obj) or self.obj
        return {edge: _tr("This edge is in the joint with the end panel. The end panel's edge band is on its own page.")
                for edge, side in (("bottom", "left"), ("top", "right"))
                if worktop.end_panel(t, side) in ("mitre", "butt_end_panel")}

    def _part_board_kind(self, part_id):
        """Board kind of a part as last built (the start value of its edge
        material, edge_band.from_board)."""
        try:
            for p in json.loads(getattr(self.obj, "BuildList", "") or "[]"):
                if (isinstance(p, dict) and p.get("part_id") == part_id
                        and p.get("type") not in ("lipping", "door_lipping")):
                    return p.get("board") or "raw"
        except (TypeError, ValueError):
            pass
        return "raw"

    def _side_rows(self, p, side):
        """Fields of a cabinet side: p = "sl"/"sr", side = "left"/"right"
        (bound inputs, rebuild step 2)."""
        bd = self.binder
        S = "LeftSide" if p == "sl" else "RightSide"
        Side = "Left" if p == "sl" else "Right"
        E = "L" if p == "sl" else "R"
        part_id = "side_left" if p == "sl" else "side_right"
        typ = bd.choice(f"{S}Kind")
        thickness = bd.length(f"{S}Thickness", 6, 50)
        until = bd.check(f"{S}ToFloor")
        anu = bd.length(f"{S}ScribeBottom", 0, 500)
        anu.setToolTip(_tr("This much longer at the bottom, e.g. to fit to the floor."))
        ano = bd.length(f"{S}ScribeTop", 0, 3000)
        ano.setToolTip(_tr("This much longer at the top."))
        # stored as a setback: longer to the front/back is negative
        rv = bd.length(f"{S}SetbackFront", -200, 200, sign=-1)
        rh = bd.length(f"{S}SetbackBack", -200, 200, sign=-1)
        rv.setToolTip(_tr("This much longer at the front."))
        rh.setToolTip(_tr("This much longer at the back."))
        corner_o = bd.choice(f"CornerJointTop{Side}")
        corner_u = bd.choice(f"CornerJointBottom{Side}")
        outer = bd.check(f"CoverPanel{Side}")
        a_d = bd.length("CoverPanelThickness", 6, 50)
        a_at = bd.length("CoverPanelScribeBack", 0, 100)
        a_o = bd.length("CoverPanelScribeTop", 0, 100)
        a_u = bd.length("CoverPanelScribeBottom", 0, 100)
        lbl_a_d = QtWidgets.QLabel(_tr("Thickness:", "panel"))
        lbl_a_at = QtWidgets.QLabel(_tr("Scribe:"))
        for l in (lbl_a_d, lbl_a_at):
            l._editor_own = True
        info_at = QtWidgets.QLabel()
        info_at.setToolTip(_tr("Overhang at the back, top and bottom, cut to size on site."))
        info_d = self._thickness_info(f"{S}Thickness")

        def state():
            board = self.model.get(f"{S}Kind") == "board"
            for w in (thickness, rv, rh, until, anu, ano):
                w.setVisible(board)
            ub_through = (self.model.get("BottomKind") != "none"
                        and self.model.get(f"CornerJointBottom{Side}") != "side_through")
            ob_through = (self.model.get("TopKind") != "none"
                        and self.model.get(f"CornerJointTop{Side}") != "side_through")
            no_plinth = self.model.get("PlinthKind") == "none"
            until.setEnabled(not no_plinth and not ub_through)
            until.setToolTip(_tr("The bottom panel runs through at this corner.") if ub_through else
                           _tr("No plinth set (tab Extras).") if no_plinth else
                           _tr("The side goes down to the floor and follows the plinth height. The plinth "
                               "panel then sits between the sides."
                               ))
            anu.setEnabled(not ub_through)
            ano.setEnabled(not ob_through)
            at = bool(self.model.get("CoverPanelLeft")) or bool(self.model.get("CoverPanelRight"))
            for w in (a_d, a_at, a_o, a_u):
                w.setVisible(at)
        self._rule(state)
        return [
            (_tr("Type:"), [typ, _tr("Thickness:"), thickness, _Info(info_d)]),
            *_if("material", lambda: [(_tr("Material:"), self._material_part(part_id)),
                                      (_tr("Grain:"), self._grain_part(part_id))]),
            (_tr("Dimensions & allowances"), None),
            (_tr("To floor:"), [(until, "")]),
            (_tr("Bottom:"), [anu, _tr("Top:"), ano]),
            (_tr("Front:"), [rv, _tr("Back:"), rh]),
            (_tr("Corners"), None),
            (_tr("Top:"), [corner_o, _tr("Bottom:"), corner_u]),
        ] + self._kb_rows(part_id, ((("front", _tr("Front:")), ("back", _tr("Back:"))),
                                      (("top", _tr("Top:")), ("bottom", _tr("Bottom:"))))) + [
            (_tr("Outer side & fillers"), None),
            (_tr("Outer side:"), [(outer, "")]),
            (lbl_a_d, a_d),
            (lbl_a_at, [_tr("Back:"), a_at, _Info(info_at)]),
            ("", [_tr("Top:"), a_o, _tr("Bottom:"), a_u]),
        ] + _if("fillers", lambda: [(_tr("Filler:"), bd.choice(f"FillerKind{Side}"))]
                  + self._pl_dims() + self._filler_material()
                  + self._filler_edge_rows(Side.lower())) + self._cut_out_rows(part_id)

    def _outer_rows(self, Side):
        """Page of an outer side: on/off, thickness, scribe (the same values as
        in the section of the side page)."""
        bd = self.binder
        outer = bd.check(f"CoverPanel{Side}")
        a_d = bd.length("CoverPanelThickness", 6, 50)
        a_at = bd.length("CoverPanelScribeBack", 0, 100)
        a_o = bd.length("CoverPanelScribeTop", 0, 100)
        a_u = bd.length("CoverPanelScribeBottom", 0, 100)
        info_at = QtWidgets.QLabel()
        info_at.setToolTip(_tr("Overhang at the back, top and bottom, cut to size on site."))
        part_id = "cover_panel_" + Side.lower()
        return [
            (_tr("Outer side:"), [(outer, "")]),
            (_tr("Thickness:", "panel"), a_d),
            *_if("material", lambda: [(_tr("Material:"),
                                       self._material_input("CabinetMaterials", "cover_panels"))]),
            (_tr("Scribe:"), [_tr("Back:"), a_at, _Info(info_at)]),
            ("", [_tr("Top:"), a_o, _tr("Bottom:"), a_u]),
        ] + self._row_edge_rows(part_id) + self._cut_out_rows(part_id)

    def _bottom_rows(self, p):
        """Upper (p="ob") or lower bottom (p="ub"), bound inputs."""
        bd = self.binder
        B = "Top" if p == "ob" else "Bottom"
        Ec = "Ob" if p == "ob" else "Ub"
        part_id = "top" if p == "ob" else "bottom"
        typ = bd.choice(f"{B}Kind")
        thickness = bd.length(f"{B}Thickness", 6, 50)
        info_d = self._thickness_info(f"{B}Thickness")
        corner_l = bd.choice(f"CornerJoint{B}Left")
        corner_r = bd.choice(f"CornerJoint{B}Right")
        indent = bd.length(f"{B}Inset", 0, 200)
        ue_l = bd.length(f"{B}OverhangLeft", 0, 500)
        ue_r = bd.length(f"{B}OverhangRight", 0, 500)
        ue_v = bd.length(f"{B}OverhangFront", 0, 500)
        rv = bd.length(f"{B}SetbackFront", 0, 200)
        rh = bd.length(f"{B}SetbackBack", 0, 200)

        def traverse(width, orient):
            row = QtWidgets.QWidget()
            row._editor_own = True
            hb = QtWidgets.QHBoxLayout(row)
            hb.setContentsMargins(0, 0, 0, 0)
            hb.addWidget(bd.length(width, 10, 400), 2)
            hb.addWidget(bd.choice(orient), 1)
            return row
        tv = traverse(f"{B}RailFrontWidth", f"{B}RailFrontOrient")
        th = traverse(f"{B}RailBackWidth", f"{B}RailBackOrient")
        sep_v, sep_h = (QtWidgets.QLabel(_tr("Rail front")), QtWidgets.QLabel(_tr("Rail back")))
        lbl_indent, lbl_rv, lbl_rh = (QtWidgets.QLabel(_tr("Inset:")),
                                    QtWidgets.QLabel(_tr("Setback front:")),
                                    QtWidgets.QLabel(_tr("Setback back:")))
        lbl_tv, lbl_th = QtWidgets.QLabel(_tr("Rail width:")), QtWidgets.QLabel(_tr("Rail width:"))
        for l in (sep_v, sep_h):
            l.setStyleSheet("color: #555; font-style: italic; margin-top: 6px; "
                            "border-top: 1px solid #ccc; padding-top: 4px;")
        for l in (sep_v, sep_h, lbl_indent, lbl_rv, lbl_rh, lbl_tv, lbl_th):
            l._editor_own = True

        def state():
            kind = self.model.get(f"{B}Kind")
            no, board = kind == "none", kind == "board"
            has_tv = kind in ("two_rails", "rail_front")
            has_th = kind in ("two_rails", "rail_back")
            thickness.setVisible(not no)
            for w in (corner_l, corner_r):
                w.setVisible(not no)
            for w in (sep_v, rv, tv):
                w.setVisible(has_tv)
            for w in (sep_h, rh, th):
                w.setVisible(has_th)
            for w in (ue_l, ue_r, ue_v):
                w.setVisible(board)
            indent.setVisible(board and "side_through" in (self.model.get(f"CornerJoint{B}Left"),
                                                         self.model.get(f"CornerJoint{B}Right")))
            for k, sb in (("L", ue_l), ("R", ue_r)):
                through = self.model.get(f"CornerJoint{B}{'Left' if k == 'L' else 'Right'}") != "side_through"
                sb.setEnabled(through)
                sb.setToolTip("" if through else _tr("Only when the corner joint runs through."))
        self._rule(state)
        row_list = [
            (_tr("Type:"), [typ, _tr("Thickness:"), thickness, _Info(info_d)]),
            *_if("material", lambda: [(_tr("Material:"), self._material_part(part_id)),
                                      (_tr("Grain:"), self._grain_part(part_id))]),
            (_tr("Corners"), None),
            (_tr("Left:"), [corner_l, _tr("Right:"), corner_r]),
            (lbl_indent, indent),
            (_tr("Overhang"), None),
            (_tr("Left:"), [ue_l, _tr("Right:"), ue_r]),
            (_tr("Front:"), ue_v),
            (SPAN, sep_v),
            (lbl_rv, rv),
            (lbl_tv, tv),
            (SPAN, sep_h),
            (lbl_rh, rh),
            (lbl_th, th),
        ] + self._kb_rows(part_id, ((("front", _tr("Front:")), ("back", _tr("Back:"))),
                                      (("bottom", _tr("Left:")), ("top", _tr("Right:")))))
        if p == "ob" and _at("fillers"):
            row_list += [(_tr("Fillers"), None),
                       (_tr("Filler:"), self._pl_top()),
                       ("", self._row_tick("FillerTopWholeRow",
                                           lambda: self.model.get("FillerKindTop") != "none"))] \
                + self._pl_dims() + self._filler_material() \
                + self._filler_edge_rows("top")
        return row_list + self._cut_out_rows(part_id)

    def _board_form(self, state, write, follows=(), name="part"):
        """Board lines of a part page (material_page.BoardForm): state() ->
        (own dict or None, inherited dict), write(dict or None)."""
        import material_page
        import part_material
        import edge_band_field
        fields = material_page.BoardFields(self._board_decors(),
                                           part_material.kinds(self._lies), follows)
        for w, n in ((fields.board, "board"), (fields.decor, "decor"), (fields.carrier, "carrier"),
                     (fields.layer, "layer"), (fields.reset, "board_reset")):
            w.setObjectName(f"part_{n}_{name}")
        fields.own_wanted.connect(lambda text: self._own_decor_editor(fields.decor, text))
        form = material_page.BoardForm(fields)

        def show(*_a):
            try:
                own, inh = state()
                fields.kinds = part_material.kinds(self._lies)
                fields.set_state(own, inh)
                form.refresh()
            except RuntimeError:
                pass
        fields.changed.connect(write)
        fields.changed.connect(lambda _v: QtCore.QTimer.singleShot(0, show))
        form.show_now = show
        show()
        return form

    _BOARD_KEYS = ("kind", "decor", "board", "layer")

    def _board_of(self, entry):
        """The board fields of a material entry, or None without a board."""
        if not isinstance(entry, dict):
            return None
        b = {k: entry[k] for k in self._BOARD_KEYS if entry.get(k) not in (None, "", {})}
        return b if (b.get("kind") or b.get("decor") or b.get("board")) else None

    def _board_inherited(self, key):
        """The board a part inherits: the cabinet's row, else the settings."""
        import part_material
        m = part_material.resolve(key, None, self._lies, self.model.get("CabinetMaterials"))
        return {k: m[k] for k in self._BOARD_KEYS if m.get(k) not in (None, "", {})}

    @staticmethod
    def _board_entry(old, v):
        """A part's material entry with the new board (None: no own board);
        its own grain stays."""
        e = {k: x for k, x in (old if isinstance(old, dict) else {}).items() if k == "grain"}
        if v:
            e.update({k: v[k] for k in ("kind", "decor", "board", "layer") if v.get(k) not in (None, "", {})})
            e.setdefault("kind", "")
            e.setdefault("decor", "")
        return e or None

    def _material_field(self, value, key, save):
        """The board of a part in the interior tree (front in the
        compartment, shelves, divider): value {kind, decor, board, layer,
        grain} or None; key (group key) for the inherited board; save(dict
        or None)."""
        def build():
            return self._board_form(lambda: (self._board_of(value), self._board_inherited(key)),
                                    lambda v: save(self._board_entry(value, v)), name=key)
        return build

    def _board_decors(self):
        """Decor suggestions of the open files (edge_band_field), once until
        the next write (_model_new): it reads every cabinet's parts list, so
        a page with many fields in a big project took seconds (2026-12-25)."""
        if getattr(self, "_decors", None) is None:
            import part_material
            if getattr(self, "_other_decors", None) is None:
                # the other cabinets don't change while this one is edited
                self._other_decors = part_material.decors(
                    [getattr(o, "BuildList", "") for d in FreeCAD.listDocuments().values() for o in d.Objects
                     if o is not self.obj and getattr(o, "BuildList", "")])
            # a veneer / solid wood row's "decor" is its wood: no decor
            more = self._other_decors + [self._lies(f"materials.{k}.decor") or ""
                                         for k, _t in part_material.CATEGORIES
                                         if not part_material.has_wood(self._lies(f"materials.{k}.board") or "")]
            self._decors = part_material.decors([getattr(self.obj, "BuildList", "")], more, catalogs=True)
        return list(self._decors)

    def _lies(self, path):
        import project
        return project.get(self.doc, path, "")

    def _material_input(self, prop, mat_key, key=None):
        """The board of a part page: PartMaterials[part_id] (sides, top,
        bottom, worktop; inherited = the cabinet's row) or a Material row
        shown on its part's page (CabinetMaterials[row], inherited = the
        settings)."""
        import part_material
        import material_page
        bd = self.binder
        if prop == "PartMaterials":
            state = lambda: (self._board_of(self.model.entry(prop, (mat_key,))), self._board_inherited(key))

            def write(v):
                bd.user(prop, self._board_entry(self.model.entry(prop, (mat_key,)), v), path=(mat_key,))
            follows = ()
        else:
            def state():
                inh = {k: self._lies(f"materials.{mat_key}.{k}") for k in self._BOARD_KEYS}
                inh = {k: v for k, v in inh.items() if v not in (None, "", {})}
                if not inh.get("kind") and inh.get("board") != "solid":
                    inh["kind"] = self._lies(material_page.CARRIER) or ""
                return self._board_of(self._row_own(mat_key)), inh

            def write(v):
                if v is None:
                    self._row_write(mat_key, kind="", decor="", board="", layer=None)
                else:
                    self._row_write(mat_key, kind=v.get("kind", ""), decor=v.get("decor", ""),
                                    board=v.get("board", ""), layer=v.get("layer") or None)
            follows = ([part_material.LIKE_CABINET, part_material.LIKE_FRONTS]
                       if mat_key in part_material.FOLLOWS else ())
        form = self._board_form(state, write, follows, name=mat_key)
        bd.custom(prop, form, lambda _v: form.show_now(), path=(mat_key, "board_form"))
        if prop == "PartMaterials":
            bd.custom("CabinetMaterials", form, lambda _v: form.show_now())
        return form

    def _cut_out_rows(self, part_id, targets=None):
        """Cut-outs of this board (user 2026-11-13)."""
        if not _at("cut_outs"):
            return []
        return [(_tr("Cut-outs"), None),
                (lambda: CutOutBlock(self, part_id, targets=targets), None)]

    def _stack_fit(self, index):
        """Pages not shown don't count for the height of the stack."""
        P = QtWidgets.QSizePolicy
        for i in range(self._stack.count()):
            w = self._stack.widget(i)
            w.setSizePolicy(P.Preferred, P.Preferred) if i == index else w.setSizePolicy(P.Ignored, P.Ignored)
            w.adjustSize()
        self._stack.adjustSize()

    def _roles_top(self):
        """Another page: start at its top (user 2026-12-07: it kept the scroll
        place of the page before). Not while _roles_hold keeps a place."""
        import time
        if time.monotonic() - getattr(self, "_hold_t", 0.0) < 0.5:
            return

        def top():
            try:
                self._roles.verticalScrollBar().setValue(0)
            except (RuntimeError, AttributeError):
                pass
        top()
        QtCore.QTimer.singleShot(0, top)

    def _roles_hold(self):
        """The scroll area stays where it is, even if the page is rebuilt right
        away (user 2026-11-29: it jumped up)."""
        import time
        self._hold_t = time.monotonic()
        try:
            bar = self._roles.verticalScrollBar()
            v = bar.value()
        except (RuntimeError, AttributeError):
            return

        def back():
            try:
                bar.setValue(min(v, bar.maximum()))
            except RuntimeError:
                pass
        for ms in (0, 60, 200):
            QtCore.QTimer.singleShot(ms, back)

    def _filler_edge_rows(self, side):
        """Edge band of the filler or front filler at this side (left, right,
        top), the one the cabinet has now (M9)."""
        kind = str(self.model.get(f"FillerKind{side.capitalize()}") or "none")
        if kind not in ("filler", "front_filler"):
            return []
        return self._row_edge_rows(f"{kind}_{side}")

    def _filler_material(self):
        """The fillers' material next to the fillers too (D108 a, user
        2026-12-07): the same value as under Material."""
        if not _at("material"):
            return []
        return [(_tr("Material:"), self._material_input("CabinetMaterials", "fillers"))]

    def _material_part(self, part_id):
        """Kind + decor of this part, empty = cabinet or default (grey)."""
        import part_material
        return self._material_input("PartMaterials", part_id, dict(part_material.PARTS)[part_id])

    # ── Grain per part (user 2026-12-21, plan zuschnitt-r3.md G2-G5) ───────

    def _grain_combo(self):
        cb = widgets.ComboBox()
        cb.setObjectName("part_grain")
        for value, text in (("", _tr("Like the cabinet")), ("along", _tr("Along")),
                            ("across", _tr("Across")), ("any", _tr("Any (may turn)"))):
            cb.addItem(text, value)
        cb.setToolTip(_tr("Which way this part lies on a board with grain. Along = along its long visible "
                          "edge, like the cabinet setting. Like the cabinet = the cabinet's grain setting."))
        return cb

    def _grain_state(self, cb, key, part_id=None, own=None):
        """Grey when the board of this part has no grain (G5): every part may
        turn there."""
        import part_material
        m = part_material.resolve(key, part_id, self._lies, self.model.get("CabinetMaterials"),
                                  self.model.get("PartMaterials"), own)
        none = not part_material.board_has_grain(m.get("board"), m["kind"], m["decor"],
                                                 part_material.sheets(self._lies))
        cb.setEnabled(not none)
        cb.setToolTip(_tr("This board has no grain: every part may turn.") if none else
                      _tr("Which way this part lies on a board with grain. Along = along its long visible "
                          "edge, like the cabinet setting. Like the cabinet = the cabinet's grain setting."))

    def _grain_part(self, part_id):
        """Own grain of a side, top, bottom or worktop (PartMaterials, next to
        its kind and decor)."""
        import part_material
        bd = self.binder
        cb = self._grain_combo()
        key = dict(part_material.PARTS)[part_id]

        def show(_v):
            old = cb.blockSignals(True)
            i = cb.findData(part_material.own_grain(self.model.entry("PartMaterials", (part_id,))))
            cb.setCurrentIndex(max(0, i))
            cb.blockSignals(old)
            self._grain_state(cb, key, part_id)

        def changed(*_):
            # the whole own entry stays (board, layer: Plattenart block)
            e = dict(self.model.entry("PartMaterials", (part_id,)) or {})
            g = cb.currentData() or ""
            if g:
                e["grain"] = g
            else:
                e.pop("grain", None)
            keep = e.get("kind") or e.get("decor") or e.get("board") or g
            e.setdefault("kind", "")
            e.setdefault("decor", "")
            bd.user("PartMaterials", e if keep else None, path=(part_id,))
        bd.custom("PartMaterials", cb, show, path=(part_id, "grain"))
        bd.custom("CabinetMaterials", cb, lambda _v: self._grain_state(cb, key, part_id))
        cb.currentIndexChanged.connect(changed)
        return cb

    def _grain_field(self, value, key, save):
        """Own grain of a part in the interior tree (front in the compartment,
        shelves, divider): stored with its material (value), save(dict or
        None) like _material_field."""
        import part_material

        def build():
            cb = self._grain_combo()
            cb.setCurrentIndex(max(0, cb.findData(part_material.own_grain(value))))
            self._grain_state(cb, key, own=value)

            def changed(*_):
                # the whole own entry stays (board, layer: Plattenart block)
                e = dict(value or {})
                g = cb.currentData() or ""
                if g:
                    e["grain"] = g
                else:
                    e.pop("grain", None)
                e.setdefault("kind", "")
                e.setdefault("decor", "")
                save(e if (e["kind"] or e["decor"] or e.get("board") or g) else None)
            cb.currentIndexChanged.connect(changed)
            return cb
        return build

    def _pl_dims(self):
        """Dimensions of the fillers, always the same rows (K3). A front filler
        is as thick as the door (D45)."""
        bd = self.binder
        width = bd.length("FillerWidth", 5, 500)
        over = bd.length("FillerOverlap", 0, 30)
        gauge = bd.length("FillerThickness", 5, 100)
        row = QtWidgets.QWidget()
        row._editor_own = True
        hb = QtWidgets.QHBoxLayout(row)
        hb.setContentsMargins(0, 0, 0, 0)
        hb.addWidget(gauge)
        like = QtWidgets.QLabel()
        like._editor_own = True
        like.setObjectName("pl_like_door")
        hb.addWidget(like)
        hb.addStretch(1)

        def state():
            kinds = {self.model.get(p) for p in ("FillerKindLeft", "FillerKindRight", "FillerKindTop")}
            thickness = "%g mm" % float(self.model.get("DoorThickness"))
            like.setText(_tr("Front filler like door ({0})").format(thickness)
                        if {"front_filler", "filler"} <= kinds else
                        _tr("like door ({0})").format(thickness))
            like.setVisible("front_filler" in kinds)
            gauge.setVisible("filler" in kinds)
            row.setVisible(kinds != {"none"})
            width.setVisible(kinds != {"none"})
            over.setVisible("front_filler" in kinds)
        self._rule(state)
        return [(_tr("Width:"), width), (_tr("Thickness:", "panel"), row), (_tr("Overlap:"), over)]

    def _row_tick(self, prop, shown):
        """'Über die ganze Reihe' (row_pieces.py, user 2026-12-29): the piece in
        one part over all cabinets of the row that have the tick too."""
        cb = self.binder.check(prop, _tr("Over the whole row"))
        cb.setToolTip(_tr("One piece over all cabinets of the row. The tick goes for the whole row. "
                          "Longer than {0:.0f} mm: split at a cabinet edge.").format(2780))

        def state():
            cb.setVisible(bool(shown()))
        self._rule(state)
        return cb

    def _pl_top(self):
        """Filler on top: not with a worktop (user 2026-11-20), only on the
        sloped piece of a cut corner (2026-11-21)."""
        cb = self.binder.choice("FillerKindTop")

        def state():
            ceiling = bool(self.model.get("FollowsRoofSlope")) and self.model.ctx.slope_in_room()
            at = bool(self.model.get("Worktop")) and not ceiling
            locked = at and not self.model.ctx.strip_on_slope()
            cb.setEnabled(not locked)
            cb.setToolTip(_tr("Not with a worktop.") if locked else
                          (_tr("Only on the sloped piece.") if at else ""))
        self._rule(state)
        return cb

    def _grain(self, prop, path):
        """Grain choice, plain names (user 2026-12-07: no "(default)" suffix,
        like the material lists); the value is stored. path: kept for the
        callers, the setting is the field's start value."""
        return self.binder.choice(prop, list(fields.BY_PROP[prop].choice_items()))

    def _back_panel_rows(self):
        """Short labels, pairs in one row (J2)."""
        bd = self.binder
        constr = bd.choice("BackPanelConstruction")
        thickness = bd.length("BackPanelThickness", 2, 25)
        rebate = {k: bd.check(p) for k, p in (("Ob", "BackPanelRebateTop"), ("Ub", "BackPanelRebateBottom"),
                                             ("L", "BackPanelRebateLeft"), ("R", "BackPanelRebateRight"))}
        indent = bd.length("BackPanelInset", 0, 200)
        depth = bd.length("BackPanelRebateDepth", 0, 50)
        rs = bd.length("BackPanelCutBack", 0, 50)
        mas = self._grain("BackPanelGrain", "back_panel.grain")

        def state():
            kind = self.model.get("BackPanelConstruction")
            no = kind == "none"
            for w in rebate.values():
                w.setVisible(not no and kind != "applied")
            for w in (thickness, indent, rs, mas):
                w.setVisible(not no)
            depth.setVisible(not no and kind in ("rebated", "grooved"))
        self._rule(state)
        return [
            # always open: type and thickness; the rest under heads (D358)
            (_tr("Type:"), [constr, _tr("Thickness:"), thickness]),
            (_tr("Groove and rebate"), None),
            (_tr("Groove/rebate:"), [(rebate["Ob"], _tr("Top")), (rebate["Ub"], _tr("Bottom")),
                                (rebate["L"], _tr("Left")), (rebate["R"], _tr("Right"))]),
            (_tr("Inset:"), [indent, _tr("Rebate:"), depth]),
            (_tr("Cut back:"), rs),
            *_if("material", lambda: [(_tr("Material"), None),
                                        (_tr("Material:"), self._material_input("CabinetMaterials", "back_panels")),
                                        (_tr("Grain:"), mas)]),
        ] + self._cut_out_rows("back_panel")

    def _plinth_rows(self):
        bd = self.binder
        typ = bd.choice("PlinthKind")
        height = bd.length("PlinthHeight", 0, 300)
        # back as far as the depth allows (user 2026-12-16)
        rs = bd.length("PlinthSetback", -100, 1500)
        rs.setToolTip(_tr("From the cabinet front edge. Negative: further forward."))
        flush = bd.check("PlinthFlushFronts", _tr("Flush with the fronts"))
        flush.setToolTip(_tr("The plinth panel lines up with the face of the fronts, also when the door "
                             "thickness changes."))
        sides = []
        for s, tip in (("left", _tr("Plinth panel on the left too. For the cabinet at the end of a row.")),
                       ("right", _tr("Plinth panel on the right too. For the cabinet at the end of a row.")),
                       ("back", _tr("Plinth panel at the back too. For a free-standing cabinet."))):
            cb = bd.check(plinth_builder.SIDE_PROP[s])
            cb.setToolTip(tip)
            sb = bd.length(plinth_builder.SETBACK_PROP[s], 0, 100)
            sb.setToolTip(_tr("Setback from the cabinet edge"))
            sides.append((s, cb, sb))
        f_h = bd.length("FootHeight", 0, 300)
        f_d = bd.length("FootDiameter", 10, 100)

        def state():
            kind = self.model.get("PlinthKind")
            for w in (height, rs, flush):
                w.setVisible(kind == "plinth_front")
            rs.setEnabled(not self.model.get("PlinthFlushFronts"))
            # never below the value there: typing a new depth must not change it
            rs.setMaximum(int(max(plinth_builder.setback_max(self.model.get), rs.value(), 0)))
            for s, cb, sb in sides:
                cb.setVisible(kind == "plinth_front")
                sb.setVisible(kind == "plinth_front")
                sb.setEnabled(bool(self.model.get(plinth_builder.SIDE_PROP[s])))
            for w in (f_h, f_d):
                w.setVisible(kind == "feet")
        self._rule(state)
        texts = {"left": _tr("Left:"), "right": _tr("Right:"), "back": _tr("Back:")}
        return [
            (_tr("Type:"), typ),
            # only the row of the selected type is visible (K4)
            (_tr("Height:"), [height, _tr("Setback:"), rs]),
            ("", flush),
            ("", self._row_tick("PlinthWholeRow", lambda: self.model.get("PlinthKind") == "plinth_front")),
            # also left/right/back, each its own setback (D301 a, D306 b, D307)
        ] + [(texts[s], [(cb, ""), _tr("Setback:"), sb]) for s, cb, sb in sides] + [
            (_tr("Height:"), [f_h, _tr("Ø:"), f_d]),
            *_if("material", lambda: [(_tr("Material:"),
                                       self._material_input("CabinetMaterials", "plinth"))]),
        ] + (self._row_edge_rows("plinth_front") if self.model.get("PlinthKind") == "plinth_front" else [])

    def _cover_rows(self):
        """Worktop on top (D303-D305). Under the worktop of another cabinet the
        model shows its values (model.WORKTOP_SHARED)."""
        bd = self.binder
        at = bd.check("Worktop", _tr("Worktop"))
        at.setToolTip(_tr("A board on top of the cabinet, e.g. a worktop. It adds to the height.") + "\n"
                      + _tr("Off: only this cabinet without it, the worktop left and right stays."))
        ceiling = QtWidgets.QLabel(_tr("Not with „Up to the ceiling“."))
        ceiling.setStyleSheet("color: gray;")
        ceiling._editor_own = True
        thickness = bd.length("WorktopThickness", 1, 100)
        # how it is made (worktop_make.py, user 2026-12-22); solid wood gets
        # no edge band (S3): choosing it sets the worktop's edges to none
        make = bd.choice("WorktopMake")
        make.setObjectName("worktop_make")
        make.setToolTip(_tr("Board with edge band: cut from a board in the cutting plan. Worktop (catalog) and "
                            "glued panel: bought in stock lengths, cut to length (own section in the cut list). "
                            "Glued up: solid wood from boards, with raw size and strips in the cut list."))

        def make_chosen(_i):
            import worktop_make
            if make.currentData() in worktop_make.NO_BAND:
                for edge in ("front", "back", "bottom", "top"):
                    bd.user("CabinetEdgeBands", {"active": False}, path=("worktop", edge))
        make.currentIndexChanged.connect(make_chosen)
        ue = {s: bd.length(p, 0, 1000) for s, p in (("front", "WorktopOverhangFront"), ("back", "WorktopOverhangBack"),
                                                  ("left", "WorktopOverhangLeft"), ("right", "WorktopOverhangRight"))}
        round_v = bd.check("WorktopRoundFront", _tr("Front edge"))
        round_v.setToolTip(_tr("The front edge rounded at the top."))
        round_e = bd.check("WorktopRoundCorners", _tr("Front corners"))
        round_e.setToolTip(_tr("The free front corners rounded, seen from above. Not at the corner of a "
                               "worktop over a corner."
                              ))
        radius = bd.length("WorktopRadius", 1, 50)
        # A5 (user 2026-12-02): the front overhang counts from the front you see
        from_front = QtWidgets.QLabel("")
        from_front._editor_own = True
        from_front.setStyleSheet("color: gray;")

        def state():
            under_ceiling = bool(self.model.get("FollowsRoofSlope")) and self.model.ctx.slope_in_room()
            at.setEnabled(not under_ceiling)
            ceiling.setVisible(under_ceiling)
            free = bool(self.model.get("Worktop")) and not under_ceiling
            for w in (thickness, make, round_v, round_e, radius, *ue.values()):
                w.setEnabled(free)
            ft = self._front_depth_group()
            from_front.setText(_tr("from the front (+{0} mm)").format(f"{ft:g}") if ft else _tr("from the cabinet"))
            from_front.setToolTip(_tr("The front overhang counts from the front you see: with overlay doors "
                                      "from their front face. 0 = flush."
                                    ))
        self._rule(state)
        return [
            ("", at),
            ("", ceiling),
            # over several cabinets (step 3, D308 b)
            ("", self._ap_group_row),
            *_if("catalog", lambda: [(_tr("Made as:"), make)]),
            (_tr("Thickness:"), thickness),
            *_if("material", lambda: [(_tr("Material:"), self._material_part("worktop")),
                                      (_tr("Grain:"), self._grain_part("worktop"))]),
            (_tr("Overhang"), None),
            (_tr("Front:"), [ue["front"], from_front]),
            (_tr("Back:"), ue["back"]),
            (_tr("Left:"), [ue["left"], _tr("Right:"), ue["right"]]),
            (_tr("Rounded:"), [round_v, round_e, _tr("Radius:"), radius]),
            # Scribe to the wall (D445), with the dimensions of the worktop (not
            # under the end panel: user 2026-11-29 took it for its overhang)
            *self._scribe_rows("worktop"),
            # End panel (waterfall, user 2026-11-28): the worktop goes down the side
            (_tr("End panel"), None),
            *self._ap_end_panel_rows(),
        ] + self._kb_rows("worktop", ((("front", _tr("Front:")), ("back", _tr("Back:"))),
                                             (("bottom", _tr("Left:")), ("top", _tr("Right:")))),
                              off=self._kb_at_end_panel()) \
            + self._ap_cut_out_rows()

    # short texts: the list stays narrow, the tooltip explains (user
    # 2026-11-29: the page got too wide)
    _AP_END_PANEL = ((_tr("none"), ""), (_tr("Mitre 45°"), "mitre"), (_tr("Butt, worktop on top"), "butt_board"),
                 (_tr("Butt, end panel on top"), "butt_end_panel"))
    _AP_END_PANEL_WIDTH = 150

    def _ap_cut_out_rows(self):
        """Cut-outs on the worktop page. With an end panel: choose at the top
        which board (worktop, end panel left/right); default the worktop
        (user 2026-11-29: a new cut-out ended up in the worktop without asking)."""
        import worktop
        t = worktop.carrier(self.obj) or self.obj
        valid = [("worktop", _tr("Board"))] + [
            ("end_panel_" + x, _tr("End panel left") if x == "left" else _tr("End panel right"))
            for x in ("left", "right") if worktop.end_panel(t, x)]
        target = getattr(self, "_ap_from_part", "worktop")
        if target not in [g for g, _t in valid]:
            target = "worktop"
        return self._cut_out_rows(target, targets=valid)

    def _ap_from_select(self, tid):
        """Board for the cut-outs on the worktop page; the page anew (after the
        click, the button belongs to the old one)."""
        if getattr(self, "_ap_from_part", "worktop") == tid:
            return
        self._ap_from_part = tid
        part = self._part
        self._roles_hold()

        def again():
            if getattr(self, "_to", False):
                return
            self._part = ""
            self.show_part(part)
        QtCore.QTimer.singleShot(0, again)

    def _end_panel_side(self, side):
        """Page of an end panel: kind, height, joint, scribe (as on the worktop
        page) and its cut-outs."""
        return [(_tr("End panel"), None), *self._ap_end_panel_rows(),
                *_if("material", lambda: [(_tr("Material (like the worktop):"), self._material_part("worktop"))])] \
            + self._kb_end_panel_rows(side) + self._cut_out_rows("end_panel_" + side)

    def _ap_end_panel_rows(self):
        """End panel left/right: joint, down to the floor or its own height,
        Lamello or glue (D490-D492), scribe bottom/back. Applies to the whole
        worktop. Left and right as two columns, the heading above the choice,
        the scribe below it in the same column (user 2026-11-29: below each
        other the right one could not be found again, side by side with long
        texts too wide)."""
        import worktop
        from widgets import MmSpinBox as _SpinBox
        t = worktop.carrier(self.obj) or self.obj
        fm = self.form.fontMetrics()
        # as wide as the longest text (user 2026-11-29: "Butt joint, end panel
        # top" was cut off)
        sp = max(self._AP_END_PANEL_WIDTH,
                 max(fm.horizontalAdvance(_tr(tx)) for tx, _a in self._AP_END_PANEL) + 40)

        def set_(field, value):
            self._before_direct()
            self.doc.openTransaction(_tr("Worktop end panel"))
            worktop.end_panel_set(t, field, value)
            self.doc.commitTransaction()
            self._ap_to_group()

        def own(w):
            w._editor_own = True
            return lambda: w

        def raster():
            w = QtWidgets.QWidget()
            gl = QtWidgets.QGridLayout(w)
            gl.setContentsMargins(0, 0, 0, 0)
            # two columns Links | Rechts, in the column of the fields (without its
            # own label column, user 2026-11-29: there was unused room on the left)
            gl.setColumnMinimumWidth(1, sp)
            gl.setColumnMinimumWidth(2, sp)
            gl.setColumnStretch(3, 1)
            return w, gl
        tips = {"": _tr("No end panel at this end."),
                 "mitre": _tr("Worktop and end panel cut at 45 degrees."),
                 "butt_board": _tr("Butt joint, the worktop lies on top of the end panel."),
                 "butt_end_panel": _tr("Butt joint, the end panel goes up to the top, the worktop ends at it.")}
        row_list = []
        sides = [x for x in ("left", "right") if worktop.end_panel(t, x)]
        head, gl = raster()
        for column, (side, text) in enumerate((("left", _tr("Left")), ("right", _tr("Right"))), start=1):
            gl.addWidget(QtWidgets.QLabel(text), 0, column)
            cb = QtWidgets.QComboBox()
            cb.setObjectName(f"ap_end_panel_{side}")
            for i, (tx, kind) in enumerate(self._AP_END_PANEL):
                cb.addItem(_tr(tx), kind)
                cb.setItemData(i, tips[kind], QtCore.Qt.ToolTipRole)
            cb.setCurrentIndex(max(0, cb.findData(str(getattr(t, "EndPanel" + side.capitalize(), "") or ""))))
            cb.setFixedWidth(sp)
            cb.setToolTip(_tr("The worktop goes down the side at this end. The overhang at this end is the gap "
                              "between cabinet and end panel."
                              ))
            cb.currentIndexChanged.connect(lambda _i, c=cb, f="EndPanel" + side.capitalize(): set_(f, c.currentData()))
            gl.addWidget(cb, 1, column)
        row_list.append(("", own(head)))
        # Scribe of the worktop at an end with an end panel: grey, there the end
        # panel fits against the wall (user 2026-11-29)
        for x in ("left", "right"):
            # only on the worktop page; the page of an end panel has no such fields
            f_ = self._at_input.pop(("worktop", x), None)
            if f_ is None:
                continue
            f_.setEnabled(x not in sides)
            f_.setToolTip(_tr("There is an end panel at this end. Its scribe is under End panel.")
                          if x in sides else
                          _tr("More material to fit on site to wall, ceiling or floor. Only in the cut list, "
                              "the part stays this size."
                              ))
        if not sides:
            return row_list
        until_row = QtWidgets.QWidget()
        hb = QtWidgets.QHBoxLayout(until_row)
        hb.setContentsMargins(0, 0, 0, 0)
        until = QtWidgets.QComboBox()
        until.setObjectName("ap_end_panel_until")
        until.addItem(_tr("to the floor"), "bottom")
        until.addItem(_tr("own height"), "height")
        h_old = float(getattr(t, "EndPanelHeight", 0) or 0)
        until.setCurrentIndex(1 if h_old > 0 else 0)
        sb = _SpinBox()
        sb.setObjectName("ap_end_panel_height")
        sb.setRange(0, 3000)
        sb.setSuffix(" mm")
        sb.setToolTip(_tr("Height of the end panel from the top of the worktop."))
        sb.setValue(int(round(h_old)) if h_old > 0 else 400)
        # only visible with its own height
        sb.setVisible(h_old > 0)
        until.currentIndexChanged.connect(
            lambda _i: set_("EndPanelHeight", float(sb.value()) if until.currentData() == "height" else 0.0))
        sb.editingFinished.connect(
            lambda: set_("EndPanelHeight", float(sb.value())) if until.currentData() == "height" else None)
        hb.addWidget(until)
        hb.addWidget(sb)
        hb.addStretch(1)
        row_list.append((_tr("Until:"), own(until_row)))
        lam = QtWidgets.QCheckBox(_tr("Lamello"))
        lam.setObjectName("ap_end_panel_lamello")
        lam.setToolTip(_tr("Lamello in the joint. Off: glue only."))
        lam.setChecked(bool(getattr(t, "EndPanelLamello", True)))
        lam.toggled.connect(lambda at: set_("EndPanelLamello", bool(at)))
        row_list.append((_tr("Joint:"), own(lam)))

        # Scribe of the end panel: at the bottom to the floor, at the back to
        # the wall; each side in its column, grey without an end panel there
        def scribe_raster():
            # Heading above the fields left and right (user 2026-11-29), like
            # Links/Rechts at the top
            w, g_ = raster()
            for k_i, (edge, text) in enumerate((("bottom", _tr("Scribe bottom")),
                                                  ("back", _tr("Scribe back")))):
                g_.addWidget(QtWidgets.QLabel(text), 2 * k_i, 1, 1, 2)
                for column, x in enumerate(("left", "right"), start=1):
                    f_ = self._scribe_field("end_panel_" + x, edge)
                    f_.setEnabled(x in sides)
                    f_.show()
                    g_.addWidget(f_, 2 * k_i + 1, column, QtCore.Qt.AlignLeft)
            w._editor_own = True
            return w
        row_list.append(("", scribe_raster))
        return row_list

    def _ap_group_row(self):
        """Over how many cabinets the worktop goes, buttons "Over the whole
        row" and "Only this cabinet"."""
        import worktop
        row = QtWidgets.QWidget()
        row._editor_own = True
        vb = QtWidgets.QVBoxLayout(row)
        vb.setContentsMargins(0, 0, 0, 0)
        # no info text (user 2026-12-20: nobody reads it)
        g = worktop.group(self.obj) if worktop.covered(self.obj) else [self.obj]
        hb = QtWidgets.QHBoxLayout()
        # one button that switches (user 2026-12-15: of two, one never had
        # anything to do): over the row, once it is there take it off again
        if worktop.whole_row_pl(self.obj):
            b1 = QtWidgets.QPushButton(_tr("Remove the whole worktop"))
            b1.setObjectName("ap_remove")
            b1.setToolTip(_tr("Takes the worktop off all its cabinets, also around the corner. The tick above only "
                              "takes it off this cabinet."))
            b1.clicked.connect(self._ap_remove)
        else:
            b1 = QtWidgets.QPushButton(_tr("Over the whole row"))
            b1.setObjectName("ap_row")
            b1.setToolTip(_tr("One worktop over all cabinets that stand side by side here."))
            b1.clicked.connect(self._ap_row)
        b2 = QtWidgets.QPushButton(_tr("Only this cabinet"))
        b2.setObjectName("ap_alone")
        b2.setEnabled(len(g) > 1)
        b2.clicked.connect(self._ap_alone)
        hb.addWidget(b1)
        hb.addWidget(b2)
        hb.addStretch(1)
        vb.addLayout(hb)
        self._ap_corner_row(vb, g)
        return row

    # (text, joint of the left worktop) around a corner (D451, D455)
    _AP_CORNER = ((_tr("Butt, left runs through"), "through"), (_tr("Butt, right runs through"), "butt"),
                (_tr("Mitre"), "mitre"))

    def _ap_corner_row(self, vb, g):
        """Around a corner (L worktop): with which row, and what the joint is."""
        import worktop
        t = worktop.carrier(self.obj) or self.obj
        e = worktop.corner_pl(t) if worktop.active(t) else None
        if e is None:
            return
        hb = QtWidgets.QHBoxLayout()
        hb.addWidget(QtWidgets.QLabel(_tr("Joint:")))
        cb = QtWidgets.QComboBox()
        cb.setObjectName("ap_corner_seam")
        cb.setToolTip(_tr("Left and right: seen standing in the corner. The mitre goes from the corner at the "
                          "wall to the inner corner at the front."
                          ))
        # t is the left worktop if its corner lies on the right
        left = e["side"] == "right"
        kind_left = e["kind"] if left else worktop.against(e["kind"])
        for text, kind in self._AP_CORNER:
            cb.addItem(_tr(text), kind)
        cb.setCurrentIndex(max(0, cb.findData(kind_left)))

        def selected(_i):
            kind = cb.currentData()
            self._before_direct()
            self.doc.openTransaction(_tr("Worktop joint"))
            worktop.seam_set(t, kind if left else worktop.against(kind))
            self.doc.commitTransaction()
            self._ap_to_group()
        cb.currentIndexChanged.connect(selected)
        hb.addWidget(cb)
        hb.addStretch(1)
        vb.addLayout(hb)

    def _ap_to_group(self):
        """After a group change: rebuild, fields and page fresh.
        The worktop page stays open (user 2026-11-27: after changing the joint
        it was gone)."""
        self._roles_hold()
        self.doc.recompute()
        self._model_new()
        self._written = self._state()
        self._last = self._written
        part = self._part

        def again():
            if getattr(self, "_to", False):
                return
            self._part = ""
            self.show_part(part)
        QtCore.QTimer.singleShot(0, again)

    def _ap_row(self):
        import worktop
        self._before_direct()
        row = worktop.row_pl(self.obj)
        error = worktop.check_pl(row)
        if error:
            QtWidgets.QMessageBox.information(self.form, _tr("Worktop"), _tr(error))
            return
        if len(row) < 2 and not worktop.corner_row_pl(row):
            QtWidgets.QMessageBox.information(self.form, _tr("Worktop"),
                                              _tr("No cabinet with the same height stands next to this cabinet."))
            return
        # Cut-outs of the worktop stay at their place (D499)
        t_old = worktop.carrier(self.obj) or self.obj
        old = worktop.board_box(t_old)
        # Values (also the end panels) from the worktop of this cabinet
        worktop.row_set_pl(self.obj, source=t_old if worktop.active(t_old) else None)
        self.doc.recompute()
        t = worktop.carrier(self.obj) or self.obj
        worktop.cut_outs_take_along(old, worktop.board_box(t), worktop.group(t))
        self._ap_to_group()

    def _ap_remove(self):
        import worktop
        self._before_direct()
        self.doc.openTransaction(_tr("Remove the whole worktop"))
        worktop.remove_pl(self.obj)
        self.doc.commitTransaction()
        self._ap_to_group()

    def _ap_alone(self):
        import worktop
        self._before_direct()
        worktop.resolve_pl(self.obj)
        self._ap_to_group()

    def _sides(self):
        """part_id (LabelSuffix of the child object) -> (title, row function)."""
        side_l = (_tr("Left side"), lambda: self._side_rows("sl", "left"))
        side_r = (_tr("Right side"), lambda: self._side_rows("sr", "right"))
        upper = (_tr("Top panel"), lambda: self._bottom_rows("ob"))
        under = (_tr("Bottom panel"), lambda: self._bottom_rows("ub"))
        plinth = (_tr("Plinth"), self._plinth_rows)
        sides = self._sides_basis(side_l, side_r, upper, under, plinth)
        # Fillers and plinth panels: for the clicked part also its scribe per
        # edge (user 2026-11-26)
        import scribe
        for tid in scribe.PARTS:
            if tid in sides and not tid.startswith(("worktop", "end_panel_")):    # they have it themselves
                title, row_list = sides[tid]
                sides[tid] = (title, lambda z=row_list, t=tid: self._before_cut_outs(
                    z(), self._scribe_rows(t)))
        # own dimensions (D428): paused (user 2026-11-28, the lists were too
        # wide and unclear); _dim_rows stays for later
        return sides

    def _dim_rows(self, part_id):
        """Own dimensions of this part on its part sheet (D428)."""
        if not _at("drawings"):
            return []
        import custom_sizes
        return [(_tr("Own dimensions"), None),
                (lambda: custom_sizes.DimsBlock(self, self.obj, part_id), None)]

    def _scribe_rows(self, part_id):
        """Scribe of a part per edge: more material, fitted on site to the wall,
        ceiling or floor. Only in the cut list. Two fields per row, in the
        section of the part (D444), like the scribe of the outer side."""
        import scribe
        names = {"left": _tr("Left:"), "right": _tr("Right:"), "top": _tr("Top:"),
                 "bottom": _tr("Bottom:"), "front": _tr("Front:"), "back": _tr("Back:")}
        edges = scribe.PARTS[part_id]
        row_list = []
        for i in range(0, len(edges), 2):
            field = []
            for k in edges[i:i + 2]:
                field += [names[k], self._scribe_field(part_id, k)]
            row_list.append((_tr("Scribe:") if i == 0 else "", field))
        return row_list

    def _scribe_field(self, part_id, edge):
        """Scribe of one part edge (JSON entry of Scribes)."""
        sb = self.binder.entry_length("Scribes", (part_id, edge), 0, 500, step=5)
        sb.setToolTip(_tr("More material to fit on site to wall, ceiling or floor. Only in the cut list, the "
                          "part stays this size."
                          ))
        # the worktop greys its ends with a side panel (_ap_end_panel_rows)
        self._at_input[(part_id, edge)] = sb
        return sb

    @staticmethod
    def _before_cut_outs(row_list, extra):
        """Put the cut-outs section (the last of the page) in front of extra,
        otherwise at the end: that way they stand in the section of the part
        before it."""
        for i, (b, f) in enumerate(row_list):
            if f is None and b == _tr("Cut-outs"):
                return row_list[:i] + extra + row_list[i:]
        return row_list + extra

    def _sides_basis(self, side_l, side_r, upper, under, plinth):
        return {
            "side_left": side_l, "side_right": side_r,
            "filler_left": side_l, "filler_right": side_r,
            "front_filler_left": side_l, "front_filler_right": side_r,
            "front_filler_top": upper,
            "top": upper, "top_slope": upper, "rail_top_front": upper, "rail_top_back": upper,
            "filler_top": upper, "filler_top_slope": upper, "front_filler_top_slope": upper,
            "bottom": under, "rail_bottom_front": under, "rail_bottom_back": under,
            "back_panel": (_tr("Back panel"), self._back_panel_rows),
            "plinth_front": plinth, "plinth_feet": plinth,
            "plinth_left": plinth, "plinth_right": plinth, "plinth_back": plinth,
            "worktop": (_tr("Worktop"), self._cover_rows),
            # End panel clicked (user 2026-11-29: otherwise the cabinet came):
            # its settings and cut-outs
            "end_panel_left": (_tr("End panel left"), lambda: self._end_panel_side("left")),
            "end_panel_right": (_tr("End panel right"), lambda: self._end_panel_side("right")),
            # outer side clicked (user 2026-12-07: the side page came, its
            # settings were hard to find): its own page
            "cover_panel_left": (_tr("Outer side left"), lambda: self._outer_rows("Left")),
            "cover_panel_right": (_tr("Outer side right"), lambda: self._outer_rows("Right")),
        }

    # ── Frontansicht (E5) ─────────────────────────────────────────────────

    def _view_switched(self, front_active):
        (self._btn_front if front_active else self._btn_3d).setChecked(True)
        self._mode_set("front" if front_active else "3d")

    def _cabinet_dims(self):
        """Sides, upper/lower bottom and plinth in mm for the frame of the front
        view (0 = not there)."""
        k = self.obj
        s = float(getattr(k, "CabinetThickness", 19))

        def da(typ, thickness):
            return 0.0 if str(getattr(k, typ, "board")) == "none" else float(getattr(k, thickness, s))

        def through(corner):
            """Does the upper/lower bottom run over the side at this corner?"""
            return str(getattr(k, side_length.CORNER_JOINT[corner], "side_through")) != "side_through"
        # top/bottom like the interior (rails: their height, round T)
        return {"sl": da("LeftSideKind", "LeftSideThickness"),
                "sr": da("RightSideKind", "RightSideThickness"),
                "ob": rails.zone(k, True)["height"],
                "ub": rails.zone(k, False)["height"],
                "through": {e: through(e) for e in side_length.CORNER_JOINT},
                "plinth": float(side_length.plinth_height(k)),
                "hinge_list": self._bands_front()}

    def _is_compartment_part(self):
        return isinstance(self._part, tuple) and self._part[0] == "compartment"

    def _compartment_key(self, sel, with_front=False):
        return ("compartment", sel["type"], tuple(sel["path"]), with_front)

    def _ia_selection(self):
        """Selection in the InteriorWidget (front view) changed."""
        if self._ia_still or not self._tab.is_open() or self._mode != "front":
            return
        ia = self.panels.interior
        sel = ia.selection()
        if (sel is not None and sel["type"] == "divider" and isinstance(self._part, tuple)
                and self._part[0] == "divider3d" and not getattr(ia, "_click_in_image", False)
                and divider.group(ia._root, sel["path"])[0]
                == divider.group(ia._root, list(self._part[1]))[0]):
            return          # change on the board's page: stay there
        if (sel is not None and sel["type"] == "divider"
                and getattr(ia, "_click_in_image", False)):
            # Click on the board itself (draft v7, state 4)
            self.show_part(("divider3d", tuple(sel["path"])))
            return
        sel = self._top_select()
        with_front = self._is_compartment_part() and self._part[3]
        if sel is None:
            # nothing selected any more: the whole front (D297 a)
            self._front_whole()
            return
        if self._is_compartment_part() and self._part[2] != tuple(sel["path"]):
            with_front = False
        elif self._is_compartment_part():
            # the same compartment (e.g. count changed): page fresh without
            # flicker like after a button (user 2026-11-27: Eingebaut flickered on
            # every change, Englisch did not)
            if self._compartment_key(sel, with_front) != self._part:
                self._side_new()
            return
        self.show_part(self._compartment_key(sel, with_front))

    def _front_selected(self, name):
        """Front clicked in 3D: select its compartment or section (via the middle
        of the front in the interior) -> key of the compartment page."""
        k = self.obj
        o = self.doc.getObject(name)
        ia = self.panels.interior
        if o is None or not hasattr(o, "Shape") or o.Shape.isNull():
            return None
        middle = k.Placement.inverse().multVec(o.Shape.BoundBox.Center)
        s = float(getattr(k, "CabinetThickness", 19))
        x0 = float(getattr(k, "LeftSideThickness", s))
        ub = float(getattr(k, "BottomThickness", s))
        z0 = side_length.plinth_height(k) + ub
        self._ia_still = True
        try:
            if not ia.select_at(middle.x - x0, middle.z - z0):
                return None
        finally:
            self._ia_still = False
        return self._compartment_key(ia.selection(), with_front=True)

    def _front_part_side(self, part):
        """(title, rows) of the door or drawer front page (D362): only what
        concerns the front. Hinge side here too (D364), edge band per
        compartment (D363); dividing, front choice and inside stay in the
        front view ("Fach ›")."""
        ia = self.panels.interior
        sel = ia.selection()
        if sel is None:
            return None
        fs = compartment_page.CompartmentPage(self, sel)
        top = fs._inherited_front()
        node = fs.node if top is None else divider._node(ia._root, top)
        front = node.get("front") or ""
        if front in ("door_left", "door_right"):
            title = _tr("Door")
        elif front == "door_pair":
            title = _tr("Right door") if part[2] == "R" else _tr("Left door")
        elif front in choices.DRAWERS:
            title = _tr("Drawer front")
        else:
            return None
        leaf = sel.get("_leaf") or {}
        if leaf.get("label"):
            title += "  " + _tr("(compartment {0})").format(leaf["label"])
        row_list = []
        if top is None and front in compartment_page.DOOR:
            a = compartment_page.Choice((("door_left", _tr("left")), ("door_right", _tr("right")),
                                ("door_pair", _tr("2 doors"))), fs._variant, name="hinge_side",
                               symbols=True)
            a.set_(front)
            row_list.append((_tr("Hinge side:"), lambda: a))
        if top is None and _at("material") and front != "inner_drawer":
            row_list.append((_tr("Material:"), fs._material_front(front)))
            row_list.append((_tr("Grain:"), fs._grain_front(front)))
        key = "front_edges_r" if front == "door_pair" and part[2] == "R" else "front_edges"

        def rows():
            out = list(row_list)
            if front != "inner_drawer":      # the box front belongs to the box
                out += self._front_edges_rows(node, key)
            if front != "inner_drawer" and _at("grips"):
                out += self._grip_rows(node, front, front == "door_pair" and part[2] == "R")
            out.append((lambda: self._button_to_compartment(), None))
            return out
        return title, rows

    # ---- grips (grips.py, plan rahmentuer-griffe.md, user 2026-12-20) ----
    def _grip_rows(self, node, front, right):
        """'Griff' group of a door / drawer front page: none | at the edge |
        round, then what belongs to it. Stored in node["front_grip"]; the
        right door of a pair: node["front_grip_r"], without it the left
        one mirrored (Q4 a). Values not set come from the settings."""
        import grips
        key = "front_grip_r" if right else "front_grip"
        own = node.get(key)
        mirrored = right and not own and isinstance(node.get("front_grip"), dict)
        g = dict(own) if isinstance(own, dict) else (
            grips.mirrored(node["front_grip"], self._cab_kind()) if mirrored else {})
        kind = g.get("kind") if g.get("kind") in grips.KINDS else "none"
        cfg = lambda k: project.get(self.doc, "grips." + k)
        hinge = grips.hinge_edge("drawer" if front in choices.DRAWERS else
                                 ("pair_right" if right else "pair_left") if front == "door_pair" else front)

        def save(**change):
            new = dict(g, **change)
            for k, v in list(new.items()):
                if v is None:
                    new.pop(k)
            if new.get("kind") not in grips.KINDS:
                if right and isinstance(node.get("front_grip"), dict):
                    node[key] = {"kind": "none"}     # else the left one comes back mirrored
                else:
                    node.pop(key, None)
            else:
                node[key] = new
            self._grip_refresh()

        out = [(_tr("Grip"), None)]
        c = compartment_page.Choice(list(choices.GRIP_KIND.items()),
                                    lambda k: save(kind=None if k == "none" else k), name="grip_kind")
        c.set_(kind)
        out.append((_tr("Grip:"), lambda: c))
        if right and (own or mirrored):
            note = QtWidgets.QLabel(_tr("Like the left door, mirrored") if mirrored
                                    else _tr("Own grip for this door"))
            note.setStyleSheet("color: grey;")
            out.append(("", lambda: note))
            if own:
                back = QtWidgets.QPushButton(_tr("Like the left door"))
                back.clicked.connect(lambda: (node.pop("front_grip_r", None), self._grip_refresh()))
                out.append(("", lambda: back))
        if kind == "none":
            return out
        bits = grips.BitChoices()
        cb = QtWidgets.QComboBox()
        for bid, name in bits.items():
            cb.addItem(name, bid)
        i = cb.findData(g.get("bit") or cfg("bit"))
        cb.setCurrentIndex(max(i, 0))
        cb.currentIndexChanged.connect(lambda _i: save(bit=cb.currentData()))
        out.append((_tr("Bit:"), lambda: cb))

        def mm(field, value, lo=0, hi=3000):
            sb = widgets.mm(lo, hi, value)
            sb.editingFinished.connect(lambda: save(**{field: sb.value()}))
            return sb

        def choose(entries, at, at_click, name):
            """Drop-down: many buttons made the page too wide (user 2026-12-21)."""
            box = QtWidgets.QComboBox()
            box.setObjectName(name)
            for k, text in entries:
                box.addItem(text, k)
            box.setCurrentIndex(max(box.findData(at), 0))
            box.currentIndexChanged.connect(lambda _i: at_click(box.currentData()))
            return box

        ct = compartment_page.Choice(
            (("blind", _tr("With profile")),
             ("through", _tr("Through (hole)") if kind == "round" else _tr("Through"))),
            lambda k: save(through=(k == "through") or None), name="grip_through")
        ct.set_("through" if g.get("through") else "blind")

        if kind == "edge":
            edges = [(k, t) for k, t in choices.GRIP_EDGE.items() if k != hinge]
            ce = compartment_page.Choice(edges, lambda k: save(edge=k), name="grip_edge")
            edge = g.get("edge") or grips.default_edge(
                self._cab_kind(), "drawer" if front in choices.DRAWERS else
                ("pair_right" if right else "pair_left") if front == "door_pair" else front)
            ce.set_(edge)
            out.append((_tr("Edge:"), lambda: ce))
            out.append((_tr("Kind:"), lambda: ct))
            ln = mm("length", float(g.get("length") or cfg("length")), 20)
            out.append((_tr("Length:"), lambda: ln))
            # deepest point from the edge (room for the fingers, user 2026-12-21)
            bit = (cfg("bits") or {}).get(g.get("bit") or cfg("bit")) or {}
            least = float(bit.get("D") or 0.0) / 2
            usual = max(least, float(cfg("reach") or 0.0))
            rc = widgets.mm(least, 300, max(least, float(g.get("reach") or usual)), 1)
            rc.setToolTip(_tr("From the edge to the deepest point under the face. Smallest: the bit alone."))
            rc.editingFinished.connect(lambda: save(reach=rc.value() if rc.value() != usual else None))
            out.append((_tr("Depth:"), lambda: rc))
            # from the corner: the grip runs out there (user 2026-12-21)
            ends = ((_tr("Left corner"), _tr("Right corner")) if edge in ("top", "bottom")
                    else (_tr("Bottom corner"), _tr("Top corner")))
            at = g.get("at") or ("auto" if g.get("offset") is None else "own")
            cp = choose(
                (("auto", _tr("Middle")), ("start", ends[0]), ("end", ends[1]), ("own", _tr("Own"))), at,
                lambda k: save(offset=0.0 if k == "own" else None, at=k if k in ("start", "end") else None),
                name="grip_place")
            out.append((_tr("Place:"), lambda: cp))
            if at == "own":
                off = mm("offset", float(g.get("offset") or 0.0), -3000, 3000)
                off.setToolTip(_tr("From the middle of the edge"))
                out.append((_tr("Offset:"), lambda: off))
            for field, label in (("start", _tr("Start:")), ("end", _tr("End:"))):
                if field == at:
                    continue            # runs out over the corner
                cl = compartment_page.Choice(list(choices.GRIP_LEAD.items()),
                                             lambda k, f=field: save(**{f: k}), name="grip_" + field)
                cl.set_(g.get(field) or cfg("lead"))
                out.append((label, lambda cl=cl: cl))
            return out
        dia = mm("diameter", float(g.get("diameter") or cfg("round_diameter")), 10, 200)
        out.append((_tr("Opening:"), lambda: dia))
        place = g.get("place") if isinstance(g.get("place"), dict) else None
        corners = [("auto", _tr("Automatic"))] + list(choices.GRIP_CORNER.items())
        cc = choose(corners, place["corner"] if place else "auto",
                    lambda k: save(place=None if k == "auto" else
                                   {"corner": k, "a": cfg("edge_distance"), "b": cfg("edge_distance")}),
                    name="grip_corner")
        out.append((_tr("Place:"), lambda: cc))
        if place:
            for f, label in (("a", _tr("From the side:")), ("b", _tr("From top / bottom:"))):
                sb = widgets.mm(0, 3000, float(place.get(f) or cfg("edge_distance")))
                sb.setToolTip(_tr("To the middle of the grip"))
                sb.editingFinished.connect(lambda f=f, sb=sb: save(place=dict(place, **{f: sb.value()})))
                out.append((label, lambda sb=sb: sb))
        out.append((_tr("Kind:"), lambda: ct))
        if not g.get("through"):
            bit = (cfg("bits") or {}).get(g.get("bit") or cfg("bit")) or {}
            rest = g.get("rest")
            dp = widgets.mm(0.5, 100, float(bit.get("tip_from_back") or 0.0) if rest is None else float(rest), 1)
            dp.setObjectName("grip_rest")
            dp.setToolTip(_tr("Wood that stays behind the grip"))
            was = dp.value()
            dp.editingFinished.connect(lambda: save(rest=dp.value()) if dp.value() != was else None)
            out.append((_tr("Left at the back:"), lambda: dp))
        return out

    def _cab_kind(self):
        import cabinet_kinds
        try:
            return cabinet_kinds.kind_of(self.obj)
        except Exception:
            return "base"

    def _grip_refresh(self):
        """After a grip change: picture, same selection, page anew (rows
        depend on the kind), like _measure_set."""
        ia = self.panels.interior
        sel = list((ia.selection() or {}).get("path") or [])
        ia._populate()
        self._ia_still = True
        try:
            ia._select_path(sel)
        finally:
            self._ia_still = False
        QtCore.QTimer.singleShot(0, self._side_new)

    def _dict_edges_rows(self, labels, raw, write, inherited, board, name, front_board=None):
        """Edge table of a part whose edges are one dict {edge: {"mode":
        "default"} | {active, thickness, kind, decor}} (a front in a
        compartment, a shelf, a divider; user 2026-12-24: the same lines
        everywhere): grey = default, black = own, unticked = none."""
        import edge_band
        import edge_band_field
        import material_page
        decors = self._board_decors()
        ek = edge_band.kinds(self._lies) or list(edge_band.KIND_NAMES)

        def line(edge, label):
            def get():
                e = (raw() or {}).get(edge)
                own = dict(e) if isinstance(e, dict) and not edge_band.is_default(e) else None
                return own, inherited(edge)

            def set_(v):
                r = {k: dict(x) for k, x in (raw() or {}).items() if isinstance(x, dict)}
                # all edges stored, the untouched ones as default (as before
                # the edge table; the builders read a missing edge as none)
                for n, _l in labels:
                    r.setdefault(n, {"mode": edge_band.DEFAULT})
                if v is None:
                    r[edge] = {"mode": edge_band.DEFAULT}
                elif not v.get("active"):
                    r[edge] = {"active": False, "thickness": 0.0, "kind": v.get("kind", ""),
                               "decor": v.get("decor", "")}
                else:
                    r[edge] = {"active": True, "thickness": float(v.get("thickness") or 0),
                               "kind": str(v.get("kind") or ""), "decor": str(v.get("decor") or "")}
                own = {k: x for k, x in r.items() if not edge_band.is_default(x)}
                write(r if own else None)
            return material_page.EdgeRow(label, get, set_, board, decors, ek, name=f"{name}_{edge}")

        def build():
            table = material_page.EdgeTable([line(e, t) for e, t in labels], "", board,
                                            materials=_at("material"))
            table._editor_own = True
            return table
        return [(_tr("Edges"), None), ("", build)]

    def _front_edges_rows(self, node, key):
        """Edges of the front(s) of this compartment (node[key], key
        "front_edges" or "front_edges_r" for the right door of a pair):
        inherited = the Fronten row's "Rundum" (DoorLipping, the cabinet's or
        the settings' material), none on a solid wood front (E1)."""
        import interior_builder as IB
        import part_material

        def inherited(_edge):
            lip = float(getattr(self.obj, "DoorLipping", 2.0) or 0.0)
            p = {"material_get": self._lies, "cabinet_materials": self.model.get("CabinetMaterials") or ""}
            solid = IB._front_solid(p, node)
            return {"active": lip > 0 and not solid, "thickness": lip,
                    "kind": IB._fronts_edge(self.obj, "kind"), "decor": IB._fronts_edge(self.obj, "decor")}

        def board():
            m = part_material.resolve("door", None, self._lies, self.model.get("CabinetMaterials") or "",
                                      "", node.get("front_material"))
            return m.get("board", "raw")

        def write(r):
            if r is None:
                node.pop(key, None)
            else:
                node[key] = r
            self.panels.interior._populate()
        return self._dict_edges_rows(((("front", _tr("Left")), ("back", _tr("Right")), ("top", _tr("Top")),
                                       ("bottom", _tr("Bottom")))), lambda: node.get(key), write, inherited,
                                     board, key)

    def _button_to_compartment(self):
        """Jump into the front view, this compartment selected."""
        w = QtWidgets.QWidget()
        w._editor_own = True
        hb = QtWidgets.QHBoxLayout(w)
        hb.setContentsMargins(0, 8, 0, 0)
        b = QtWidgets.QPushButton(_tr("Compartment of this front  ›"))
        b.setAutoDefault(False)
        b.setToolTip(_tr("Divide, front and inside of this compartment in the Front view"))
        b.clicked.connect(lambda: QtCore.QTimer.singleShot(0, self._btn_front.click))
        hb.addWidget(b)
        hb.addStretch(1)
        return w

    def _compartment_side(self, key):
        """(title, rows) for a compartment or a divided range (round H: three
        steps dividing, front, inside, see compartment_page.py);
        with_front: plus the settings of all fronts (tab fronts)."""
        ia = self.panels.interior
        _, kind, path, with_front = key
        sel = ia.selection() or {}
        if kind == "leaf":
            leaf = sel.get("_leaf") or {}
            name = leaf.get("label") or ""
            title = (_tr("Compartment {0}").format(name) if name else _tr("Compartment"))
        else:
            # what the click selected stands in the title (user 2026-11-09:
            # "not so clear when I click a shelf or the whole front field")
            _top, _paths, parts = divider.group(ia._root, list(path))
            typ = (sel.get("_div") or {}).get("type") or "ZB"
            title = (_tr("Partitions ({0} parts)") if typ == "ZS"
                     else _tr("Divider boards ({0} parts)")).format(len(parts))
        row_list = compartment_page.CompartmentPage(self, sel).rows()
        return title, (lambda: row_list)

    def _to_overview(self):
        """First word of the breadcrumb: overview of the mode. In the front view
        also clear the selection of the drawing, otherwise one click on the
        same compartment would no longer get you back."""
        if self._mode == "connectors":
            self.panels.connectors._select(None)
            return
        if self._mode == "front":
            # the whole front instead of an empty page (D297 a)
            self._front_whole()
            return
        self._latest3d = None
        # clear the highlight in 3D too (user 2026-11-24: the back panel stayed
        # highlighted after Back); clearing already shows the overview
        FreeCADGui.Selection.clearSelection()
        self.show_part(None)

    def _mode_set(self, mode):
        """View switched: the page on the right follows (the last selected of the
        mode, otherwise its overview)."""
        if getattr(self, "_to", False) or mode == self._mode:
            return
        self._mode = mode
        self._mode_show()
        self._part = ""
        if mode == "front":
            # always something selected (D297 a, user 2026-11-20): the last
            # selected, otherwise the whole front (one compartment: this one)
            if self.panels.interior.selection() is None:
                self._front_preselect(last=True)
            sel = self._top_select()
            self.show_part(self._compartment_key(sel) if sel is not None else None)
        elif mode == "connectors":
            self.show_part(None)
        else:
            self.show_part(self._latest3d)

    def _room_show(self):
        """Room head only if the file has a room (D365)."""
        import room
        try:
            da = room.present(room.read(self.doc))
        except Exception:
            da = False
        self._room_frame.setVisible(da)
        self._states()

    @staticmethod
    def _wall_list(r):
        """Frei, then the walls by their place in the room (D292 a)."""
        import room
        n = room.count(r) if room.present(r) else 0
        return [(_tr("Free"), 0)] + [(room.wall_name(r, i, _tr), i + 1) for i in range(n)]

    def room_new(self):
        """The room changed (room dialog): wall list and slope rows anew."""
        import room
        try:
            r = room.read(self.doc)
        except Exception:
            r = room.new()
        cb = getattr(self, "_wall_combo", None)
        if cb is not None:
            old = cb.blockSignals(True)
            cb.clear()
            for text, i in self._wall_list(r):
                cb.addItem(text, i)
            i = cb.findData(int(self.model.get("RoomWall") or 0))
            cb.setCurrentIndex(i if i >= 0 else 0)
            cb.blockSignals(old)
        self._room_show()
        self._height_state()

    def _wall_note(self):
        """Note under the sizes: the cabinet (or one of its row) goes through a
        wall of the room. The size stays as typed (user 2026-12-16)."""
        import room_placement
        try:
            mm, k = room_placement.through_wall(self.obj)
            self._lbl_wall.setText(_tr("„{0}“ goes {1} mm through the wall of the room.").format(
                k.Label, f"{mm:.0f}") if mm > 0 else "")
            self._lbl_wall.setVisible(mm > 0)
        except (RuntimeError, ReferenceError):
            pass                            # editor or cabinet closed meanwhile

    def _room_rows(self, rv):
        """Room: wall + distance, island, slope (D245, D277, D292)."""
        import roof_slope
        import room
        bd = self.binder
        try:
            r = room.read(self.doc)
        except Exception:
            r = room.new()
        # wall: Frei / walls by their place in the room (D292 a)
        wz = QtWidgets.QHBoxLayout()
        wz.addWidget(QtWidgets.QLabel(_tr("Wall")))
        wall = bd.choice("RoomWall", self._wall_list(r))
        self._wall_combo = wall
        wz.addWidget(wall)
        wz.addSpacing(8)
        lbl_distance = QtWidgets.QLabel(_tr("Distance"))
        wz.addWidget(lbl_distance)
        frm = bd.choice("RoomFromRight", [(_tr("from the left"), False), (_tr("from the right"), True)])
        frm.setToolTip(_tr("From the left: from the left corner to the left side of the cabinet. From the "
                           "right: from the right corner to the right side."
                           ))
        wz.addWidget(frm)
        distance = bd.length("RoomDistance", 0, 20000)
        distance.setToolTip(_tr("From the corner to the side of the cabinet. The corners count as seen from "
                                "inside onto the wall."
                               ))
        wz.addWidget(distance)
        wz.addStretch(1)
        rv.addLayout(wz)
        lbl_shift = QtWidgets.QLabel("")
        lbl_shift.setWordWrap(True)
        rv.addWidget(lbl_shift)
        # island (user 2026-11-19): away from the wall, also turned round
        iz = QtWidgets.QHBoxLayout()
        lbl_from_wall = QtWidgets.QLabel(_tr("Distance from the wall"))
        iz.addWidget(lbl_from_wall)
        from_wall = bd.length("RoomFromWall", 0, 20000)
        from_wall.setToolTip(_tr("0: the cabinet stands at the wall. More: it stands this far in the room, "
                                 "e.g. for a kitchen island."
                                ))
        iz.addWidget(from_wall)
        iz.addSpacing(8)
        rotated = bd.check("RoomTurned", _tr("Front to the wall"))
        rotated.setToolTip(_tr("The cabinet is turned round, the front faces the wall. This way two rows of an "
                               "island stand back to back."
                               ))
        iz.addWidget(rotated)
        iz.addStretch(1)
        rv.addLayout(iz)
        # slope (D245, D287): only with a slope in the room
        follows = bd.check("FollowsRoofSlope", _tr("Up to the ceiling"))
        follows.setToolTip(_tr("The height comes from the ceiling. Without the tick the cabinet keeps its "
                               "height. What reaches into a slope is cut anyway. Room and slopes: toolbar "
                               "„Room“."
                             ))
        rv.addWidget(follows)
        dz = QtWidgets.QHBoxLayout()
        lbl_lid = QtWidgets.QLabel(_tr("Top under a slope:"))
        dz.addWidget(lbl_lid)
        lid = bd.choice("RoofSlopeLid")
        lid.setToolTip(_tr("Sloped: the top follows the ceiling. Straight: the cabinet stays rectangular, the "
                           "front filler on top closes to the ceiling (30 mm at the low side)."
                              ))
        dz.addWidget(lid)
        dz.addStretch(1)
        rv.addLayout(dz)
        obj = self.obj
        hangs = getattr(obj, "AttachedTo", None) is not None
        wall.setEnabled(not hangs)
        wall.setToolTip(_tr("Hangs on a neighbour: the run decides the position.") if hangs else _tr(
            "The cabinet stands with its back at this wall, straight to it. Free: you place it yourself."
            ))

        def state():
            at = int(self.model.get("RoomWall") or 0) > 0 and not hangs
            for w in (lbl_distance, frm, distance, lbl_from_wall, from_wall, rotated):
                w.setEnabled(at)
            import room_placement
            mm, end = room_placement.row_shift(obj) if at else (0.0, None)
            lbl_shift.setVisible(mm > 0)
            lbl_shift.setText(_tr("The row stands {0} mm further from the side wall, so that „{1}“ does not "
                                  "go through it.").format(f"{mm:.0f}", end.Label) if mm > 0 else "")
            slope = self.model.ctx.slope_in_room()
            follows.setVisible(slope)
            bottom = slope and bool(self.model.get("FollowsRoofSlope")) \
                and roof_slope.sideways(obj, room.read(self.doc))
            lbl_lid.setVisible(bottom)
            lid.setVisible(bottom)
        self._rule(state)

    def _reason_fold(self, is_open):
        """Basic settings: open on the overview, one row on a part page (D365);
        without scrolling and without remembering."""
        k = self._head_reason
        if k.is_open() != is_open:
            k._is_open = is_open
            k._show(is_open)

    def _show_on(self):
        """Drop-down field with the display switches below the button."""
        pop = self._show_pop
        pop.adjustSize()
        b = self._btn_show
        pop.move(b.mapToGlobal(QtCore.QPoint(0, b.height())))
        pop.show()

    def _show_text(self, *_):
        """Button text with the number of switches that are on."""
        n = sum(1 for cb in self._display_switch if cb.isChecked() and not cb.isHidden())
        self._btn_show.setText(_tr("Show ({0})  ▾").format(n) if n
                                   else _tr("Show  ▾"))

    def _mode_show(self):
        """What only belongs to the cabinet view: see-through, show connectors
        and the basic settings (D146)."""
        in_cabinet = self._mode == "3d"
        for w in (self._cb_through, self._cb_verb3d, self._cb_hardware3d, self._cb_grain,
                  self._cb_scribe, self._reason):
            w.setVisible(in_cabinet)
        # Switches per release (feature_switches.py)
        self._cb_verb3d.setVisible(in_cabinet and _at("connectors"))
        self._cb_scribe.setVisible(in_cabinet and _at("fillers"))
        self._cb_grain.setVisible(in_cabinet and _at("material"))
        self._cb_inserts.setVisible(in_cabinet and _at("grips"))
        self._btn_show.setVisible(in_cabinet)
        self._show_text()
        self._notes_show()

    def _point_in_inner_space(self, name):
        """Middle of a child object in front view coordinates."""
        k = self.obj
        o = self.doc.getObject(name)
        if o is None or not hasattr(o, "Shape") or o.Shape.isNull():
            return None
        middle = k.Placement.inverse().multVec(o.Shape.BoundBox.Center)
        s = float(getattr(k, "CabinetThickness", 19))
        x0 = float(getattr(k, "LeftSideThickness", s))
        ub = float(getattr(k, "BottomThickness", s))
        z0 = side_length.plinth_height(k) + ub
        return middle.x - x0, middle.z - z0

    def _divider_selected(self, name):
        """Divider board/side in 3D: select the divider at that place."""
        p = self._point_in_inner_space(name)
        ia = self.panels.interior
        if p is None:
            return None
        x, z = p
        div = next((dv for dv in ia._dividers
                    if dv["x0"] - 1 <= x <= dv["x1"] + 1 and dv["z0"] - 1 <= z <= dv["z1"] + 1), None)
        if div is None:
            return None
        self._ia_still = True
        try:
            ia._select_path(list(div["path"]))
        finally:
            self._ia_still = False
        return ("divider3d", tuple(div["path"]))

    def _shelf_selected(self, name):
        """Shelf in 3D: its compartment in the front view (they are set there)."""
        p = self._point_in_inner_space(name)
        ia = self.panels.interior
        if p is None:
            return None
        x, z = p
        leaf = next((l for l in ia._leaves
                     if l["x0"] <= x <= l["x1"] and l["z0"] <= z <= l["z1"]), None)
        if leaf is None:
            return None
        self._ia_still = True
        try:
            ia._select_path(list(leaf["path"]))
        finally:
            self._ia_still = False
        return self._compartment_key(ia.selection())

    def _divider3d_side(self, key):
        """Board page (divider board/side, clicked in 3D or in the front view):
        thickness, setback, edge band for all dividers of the group. The
        division stands on the range's page (breadcrumb)."""
        ia = self.panels.interior
        sel = ia.selection() or {}
        typ = ((sel.get("_div") or {}).get("div") or {}).get("type", "ZB")
        n = len(divider.group(ia._root, list(key[1]))[1])
        title = _tr("Partition") if typ == "ZS" else _tr("Divider board")
        row_list = self._board_rows(sel)
        if n > 1:
            row_list = [(lambda: compartment_page.CompartmentPage._note(None, _tr(
                "Applies to all {0} of this division. Cut-outs only for this board.").format(n)), None)] + row_list
        return title, (lambda: row_list)

    def _range_title(self, path):
        """Name of a divided range (topmost divider of its group)."""
        ia = self.panels.interior
        _top, _paths, parts = divider.group(ia._root, list(path))
        typ = (divider._node(ia._root, list(path)).get("divider") or {}).get("type", "ZB")
        return (_tr("Partitions ({0} parts)") if typ == "ZS"
                else _tr("Divider boards ({0} parts)")).format(len(parts))

    def _parent_range(self, part):
        """Path of the range above a page (for the breadcrumb
        "Front › Divider boards (3 parts) › Compartment A1"), otherwise None."""
        if not isinstance(part, tuple):
            return None
        ia = self.panels.interior
        try:
            if part[0] == "divider3d":
                return list(divider.group(ia._root, list(part[1]))[0])
            if part[0] == "compartment" and part[2]:
                return list(divider.group(ia._root, list(part[2])[:-1])[0])
        except (KeyError, TypeError, AttributeError):
            return None
        return None

    def _below_show(self, part):
        """Links to the parts of the divided range shown (user 2026-12-14 3a):
        "Trennböden (3 Teile) › A | B | C". A divided part is named by its
        compartments ("B1+B2")."""
        while self._below_lay.count():
            w = self._below_lay.takeAt(0).widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()
        ia = self.panels.interior
        if (ia is None or self._mode != "front" or not isinstance(part, tuple)
                or part[0] != "compartment" or part[1] != "divider"):
            self._below.hide()
            return
        _top, dpaths, _nodes = divider.group(ia._root, list(part[2]))
        parts = ([d + ["sub_a"] for d in dpaths] + [dpaths[-1] + ["sub_b"]]) if dpaths else []
        if len(parts) < 2:
            self._below.hide()
            return
        labels = {tuple(l["path"]): l.get("label") or "" for l in ia._leaves}
        arrow = QtWidgets.QLabel("  ›  ")
        self._below_lay.addWidget(arrow)
        for i, p in enumerate(parts):
            under = [lab for path, lab in sorted(labels.items())
                     if path[:len(p)] == tuple(p) and lab]
            if not under:
                continue
            text = under[0] if len(under) == 1 else (
                "+".join(under) if len(under) <= 3 else under[0] + "…" + under[-1])
            b = QtWidgets.QPushButton(text)
            b.setFlat(True)
            b.setObjectName("breadcrumb_part")
            b.setCursor(QtCore.Qt.PointingHandCursor)
            b.setToolTip(_tr("To this part"))
            b.setStyleSheet("min-width:0; padding: 0 4px;")
            b.clicked.connect(lambda _c=False, q=list(p): QtCore.QTimer.singleShot(
                0, lambda: self._to_path(q)))
            self._below_lay.addWidget(b)
        self._below.show()

    def _to_path(self, path):
        """Breadcrumb forward: to the page of a compartment or range."""
        ia = self.panels.interior
        self._ia_still = True
        try:
            ia._select_path(list(path))
        finally:
            self._ia_still = False
        sel = ia.selection()
        if sel is not None:
            self.show_part(self._compartment_key(sel))

    def _to_range(self):
        """Breadcrumb: to the page of the range above."""
        path = getattr(self, "_top_path", None)
        if path is None:
            return
        ia = self.panels.interior
        self._ia_still = True
        try:
            ia._select_path(list(path))
        finally:
            self._ia_still = False
        sel = ia.selection()
        if sel is not None:
            self.show_part(self._compartment_key(sel))

    def _ask_remove(self, n):
        """Remove the division although the parts contain something?"""
        answer = QtWidgets.QMessageBox.question(
            self.form, _tr("Remove division"),
            _tr("The {0} parts contain fronts, shelves or more divisions. They will be lost. Remove anyway?"
                ).format(n))
        return answer == QtWidgets.QMessageBox.Yes

    def _ask_overwrite(self, n):
        """"Für" on several compartments (user 2026-12-14, 3b): ask before
        compartments set differently are overwritten."""
        answer = QtWidgets.QMessageBox.question(
            self.form, _tr("Overwrite"),
            _tr("Compartments set differently: {0}. Overwrite?").format(n))
        return answer == QtWidgets.QMessageBox.Yes

    def _notice(self, text):
        """Short note after a change (what was left out and why)."""
        QtWidgets.QMessageBox.information(self.form, _tr("Note"), text)

    def boards_with_cut_outs(self, paths):
        """Names of the dividers under paths that have their own cut-outs (D212)."""
        ia = self.panels.interior
        try:
            piece = json.loads(getattr(self.obj, "BuildList", "") or "[]")
        except ValueError:
            piece = []
        names = []
        for p in paths:
            div = divider._node(ia._root, list(p)).get("divider") or {}
            if not div.get("cut_outs"):
                continue
            name = next((s.get("part_id") for s in piece if s.get("interior_path") == list(p)
                         and s.get("type") != "lipping"), None)
            names.append(part_names.name(name) if name else (_tr("Partition") if div.get("type") == "ZS"
                                  else _tr("Divider board")))
        return names

    def ask_cut_outs(self, names):
        """Boards with cut-outs are dropped: go ahead anyway? (D212, user
        2026-11-14)"""
        text = (_tr("{0} has cut-outs. They will be lost. Remove anyway?")
                if len(names) == 1 else
                _tr("{0} have cut-outs. They will be lost. Remove anyway?"))
        answer = QtWidgets.QMessageBox.question(
            self.form, _tr("Cut-outs will be lost"), text.format(", ".join(names)))
        return answer == QtWidgets.QMessageBox.Yes

    def _front_preselect(self, last=False):
        """Select something in the front view (D297 a): with last the last
        selected of this cabinet, otherwise the whole front: undivided the one
        compartment, divided the topmost division. -> selection or None."""
        ia = self.panels.interior
        self._ia_still = True
        try:
            path = getattr(self, "_front_latest", None) if last else None
            if not last:
                ia._sel = None
            if path is not None:
                ia._select_path(list(path))
            if ia.selection() is None:
                ia._sel = None
                ia.compartment_if_empty()
            if ia.selection() is None and ia._root.get("divider"):
                ia._select_path([])
        finally:
            self._ia_still = False
        return ia.selection()

    def _front_whole(self):
        """To the whole front (breadcrumb "Front", click beside the parts)."""
        self._front_preselect(last=False)
        sel = self._top_select()
        self.show_part(self._compartment_key(sel) if sel is not None else None)

    def _back_click(self):
        """Back at the bottom: in the front view one level up (D297 a), otherwise
        to the overview."""
        if self._mode == "front" and getattr(self, "_top_path", None) is not None:
            QtCore.QTimer.singleShot(0, self._to_range)
            return
        self._to_overview()

    def _top_select(self):
        """A divider is selected: select the topmost one of its group (the page
        applies to the whole divided range)."""
        ia = self.panels.interior
        sel = ia.selection()
        if sel is None or sel["type"] != "divider":
            return sel
        top = divider.group(ia._root, sel["path"])[0]
        if list(top) != list(sel["path"]):
            self._ia_still = True
            try:
                ia._select_path(list(top))
            finally:
                self._ia_still = False
        return ia.selection()

    def _compartment_shelves_new(self):
        ia = self.panels.interior
        self.compartment_shelves = front_view.CompartmentShelves(ia)
        old = [w for w in ia._fb_section_w.findChildren(QtWidgets.QLabel)
               if w.text() == _tr("Adjustable shelves:")]
        old += [ia._bottom_mode, ia._bottom_count]
        for lay in ia._fb_section_w.findChildren(QtWidgets.QFormLayout):
            lbl = lay.labelForField(ia._bottom_count)
            if lbl is not None:
                old.append(lbl)
        for w in old:
            self._borrow.hide(w)
        return self.compartment_shelves

    def _paint_stop(self):
        """Paint nothing until the build is done: the whole window, otherwise
        the task panel flickers on rebuild (user 2026-11-24)."""
        form = self.form
        window = form.window() if form is not None else None
        if window is None or not window.updatesEnabled():
            return
        window.setUpdatesEnabled(False)

        def again():
            try:
                window.setUpdatesEnabled(True)
            except RuntimeError:             # window already gone
                pass
        QtCore.QTimer.singleShot(0, again)

    def _side_new(self):
        """Rebuild the current compartment/range page fresh (after a click on a
        button: the selection may have changed, e.g. compartment -> new range)."""
        if getattr(self, "_to", False):    # editor already closed (the tick came after)
            return
        # without flicker and at the same place (user 2026-11-11: "a click
        # makes everything jump"): only paint again after the build, the scroll
        # bar stays where it is
        strip, state = None, None
        try:
            w = self._roles.viewport()
            while w is not None and strip is None:
                if isinstance(w, QtWidgets.QScrollArea):
                    strip = w.verticalScrollBar()
                w = w.parentWidget()
            state = strip.value() if strip is not None else None
        except RuntimeError:          # scroll area already gone (e.g. offscreen)
            strip = None
        self._paint_stop()
        try:
            if isinstance(self._part, tuple) and self._part[0] == "front_part":
                t, self._part = self._part, ""
                self.show_part(t)
                return
            sel = self._top_select()
            with_front = self._is_compartment_part() and self._part[3]
            self._part = ""
            self.show_part(self._compartment_key(sel, with_front) if sel is not None else None)
        finally:
            def again():
                try:
                    if strip is not None:
                        strip.setValue(state)
                except RuntimeError:
                    pass
            QtCore.QTimer.singleShot(0, again)

    def _measure_carcass(self):
        """Sizes from the cabinet edge instead of clear (user 2026-12-14, 1c):
        this cabinet's own choice, otherwise the setting."""
        ia = self.panels.interior
        ref = ia._root.get("measure_ref") or ES.get("interior.measure_reference")
        return ref == "carcass"

    def _measure_set(self, ref):
        ia = self.panels.interior
        ia._root["measure_ref"] = ref
        sel = list((ia.selection() or {}).get("path") or [])
        ia._populate()
        self._ia_still = True
        try:
            ia._select_path(sel)
        finally:
            self._ia_still = False
        QtCore.QTimer.singleShot(0, self._side_new)

    def _measure_hook(self):
        """The interior widget asks for the cabinet underside (fixed shelves)."""
        ia = self.panels.interior
        ia.measure_bottom = (lambda: self._inner_offsets()["bottom"]
                             if self._measure_carcass() else None)

    def _inner_offsets(self):
        import editor_panels
        return editor_panels.inner_offsets(self.panels.model.get)

    def _measure_choice(self):
        """ "Maße:" Lichtes Maß | ab Korpus, plus the grey line under the
        fields saying from where to where (user 2026-12-14, 4b)."""
        carcass = self._measure_carcass()
        k = compartment_page.Choice(tuple(choices.MEASURE_REF.items()),
                                    lambda key: self._measure_set(key), name="measure", wrap=True)
        k.set_("carcass" if carcass else "clear")
        side = getattr(self, "compartment_side", None)
        if side is not None:
            side.tiles["measure"] = k
        return k

    def _divider_rows(self, sel):
        """Parts and dimensions of a divided range for the whole group
        (G4, D31), directly below "Aufteilen" (navigation round, draft v7):
          Parts   N  equal | Size
                  one field per part in cabinet order; one of them is the
                  remainder (grey "Rest"). Every typed part stays; typing
                  into the remainder makes the oldest input the remainder
                  (user 2026-12-18, replaces the switch from below/above,
                  D143). Parts below the remainder measure from below,
                  above it from above.
        gleich: all grey and computed. "angepasst" (D109) is a dot at the
        field with a tooltip. Thickness, setback, edge band: the board's page.
        A field never overwrites what is being typed into it; it shows the
        corrected value when it is left (user 2026-12-18)."""
        import interior_dialog as ID
        ia = self.panels.interior
        div = ((sel.get("_div") or {}).get("div")) or {}
        typ = div.get("type", "ZS")
        g = ia.divider_group()
        top_path, _paths, dims, n = g
        equal = bool(n)
        n_fields = len(dims)
        rest = [n_fields - 1 if equal else ia.group_rest_at()]
        rest_built = rest[0]
        # input order per group, for "the oldest input becomes the rest"
        orders = self.__dict__.setdefault("_input_orders", {})
        order = orders.setdefault((tuple(top_path), typ, n_fields), [])

        sb_n = QtWidgets.QSpinBox()
        sb_n.setRange(2, 20)
        sb_n.setValue(n or len(dims))
        sb_n.setObjectName("divider_parts")
        sb_n._equal_wide = True
        kind = compartment_page.Choice(((("equal", _tr("equal")), ("dim", _tr("Dimension")))),
                             lambda s: kind_click(s), name="divider")
        kind.set_("equal" if equal else "dim")
        side = getattr(self, "compartment_side", None)
        if side is not None:                    # for the checks
            side.tiles["divider"] = kind

        # Fields in cabinet order (left to right, bottom to top; user
        # 2026-12-14 3a). From the cabinet edge (user 2026-12-14): a field per
        # board, its position, and the rest as a clear size
        carcass = self._measure_carcass()
        off = self._inner_offsets() if carcass else {}
        field_widgets, points, tags = [], [], []
        for i in range(n_fields):
            # "Rest" as a small label above the field, not in it (user 2026-12-18)
            tag = QtWidgets.QLabel("")
            tag.setObjectName(f"divider_rest_{i + 1}")
            tag.setStyleSheet("color: grey; font-size: 8pt;")
            tag._editor_own = True
            tags.append(tag)
            sb = ID._mm_spin(1, 9999, 1)
            sb.setObjectName(f"divider_part_{i + 1}")
            sb._equal_wide = True
            field_widgets.append(sb)
            p = QtWidgets.QLabel("●")
            p.setObjectName("adjusted_note")
            p.setStyleSheet("color: #d08020;")
            p._editor_own = True
            points.append(p)

        def kind_of(i):
            """Field i -> (kind, index, from above): ("rest", part) |
            ("part", part) | ("board", board)."""
            r = rest[0]
            if i == r:
                return "rest", i, False
            if carcass:
                return ("board", i, False) if i < r else ("board", i - 1, True)
            return "part", i, i > r

        def entries(gg):
            return [next(d for d in ia._dividers if d["path"] == p) for p in gg[1]]

        def outside(e, top):
            """Board e measured from the cabinet edge to its far face (top edge
            when from below, user 2026-12-14 3a)."""
            t = float(e["div"].get("thickness", 19))
            if typ == "ZB":
                return off["top"] + ia._inner_h - e["pos"] if top else off["bottom"] + e["pos"] + t
            return off["right"] + ia._inner_w - e["pos"] if top else off["left"] + e["pos"] + t

        def inside(value, t, top):
            """Inverse of outside: the board's position in the inner space."""
            if typ == "ZB":
                return ia._inner_h - (value - off["top"]) if top else value - off["bottom"] - t
            return ia._inner_w - (value - off["right"]) if top else value - off["left"] - t

        def show(sb, value):
            # never overwrite what is being typed (user 2026-12-18: typing 3
            # in "ab Korpuskante" turned into 38 and the next digits came after it)
            if sb.hasFocus():
                return
            sb.blockSignals(True)
            sb.setValue(int(round(value)))
            sb.blockSignals(False)

        def dot(i, text):
            points[i].setToolTip(text)
            field_widgets[i].setToolTip(text)
            # only show once the dot stands in the page: without a parent it becomes
            # a window of its own (user 2026-11-24: a window with only an orange dot)
            points[i]._at = bool(text)
            if points[i].parentWidget() is not None:
                points[i].setVisible(bool(text))

        def state():
            """Fields from the data (e.g. the remainder after a change)."""
            gg = ia.divider_group()
            if gg is None:
                return
            gl = bool(gg[3])
            rest[0] = n_fields - 1 if gl else ia.group_rest_at()
            es = entries(gg)
            for i, sb in enumerate(field_widgets):
                kind_, j, top = kind_of(i)
                is_rest = kind_ == "rest" and not gl
                tags[i].setText(_tr("Rest") if is_rest else "")
                sb.setStyleSheet("QSpinBox { background-color: palette(window); }" if is_rest else "")
                sb.setEnabled(not gl)
                if kind_ == "rest":
                    if j < len(gg[2]):
                        show(sb, gg[2][j])
                    if not gl:
                        dot(i, "")
                        sb.setToolTip(_tr("Rest: shows the clear size of this compartment. Type a position "
                                          "like in the other fields; then the part you entered first "
                                          "becomes the rest.") if carcass else
                                      _tr("Rest: clear size of this compartment. Type a size and it "
                                          "stays; then the part you entered first becomes the rest."))
                    continue
                if carcass:
                    if j < len(es):
                        show(sb, outside(es[j], top))
                    d = es[j]["div"] if j < len(es) else {}
                    on = d.get("lw_input") if divider.is_adjusted(d) else None
                    dot(i, _tr("adjusted: the input does not fit into the cabinet") if on else "")
                    continue
                if j < len(gg[2]):
                    show(sb, gg[2][j])
                # adjusted (D109): the divider above (below the rest) or below the part
                t = j if not top else j - 1
                d = ia._get_node(gg[1][t])["divider"] if 0 <= t < len(gg[1]) else {}
                on = d.get("lw_input") if divider.is_adjusted(d) else None
                text = ""
                if on and on.get("lw_a") is not None:
                    text = _tr("adjusted, entered {0} mm").format(int(round(float(on["lw_a"]))))
                elif on:
                    text = _tr("adjusted: the input does not fit into the cabinet")
                dot(i, text)
            # Count also with Size (D370, user 2026-11-24)
            sb_n.setToolTip("" if gl else _tr("More: the new part as large as the last one, from the rest. "
                                              "Less: the last one goes away, its dimension goes to the rest."
                                              ))

        def new_if_different():
            # different number of parts: page anew (afterwards, not in the middle of
            # the signal of the field that disappears in the process)
            if len(field_widgets) != len((ia.divider_group() or (0, 0, []))[2]):
                QtCore.QTimer.singleShot(0, self._side_new)

        def kind_click(s):
            if s == "equal":
                ia.set_equal(sb_n.value())
            else:
                ia.set_equal(0)
            QtCore.QTimer.singleShot(0, self._side_new)

        def remember(i):
            if i in order:
                order.remove(i)
            order.append(i)

        def next_rest(i):
            """The rest after typing into the rest field i: a part never
            entered (the nearest, above first), else the oldest input."""
            others = [k for k in range(n_fields) if k != i]
            never = [k for k in others if k not in order]
            if never:
                return min(never, key=lambda k: (abs(k - i), -k))
            return min(others, key=order.index)

        def field_click(i, value):
            gg = ia.divider_group()
            if gg is None or gg[3]:
                return
            kind_, j, top = kind_of(i)
            if kind_ == "rest":
                # the rest goes elsewhere; the field means what it shows
                # afterwards: a clear size, or in "ab Korpuskante" the position
                # of its board (user 2026-12-18: no jump after leaving it)
                rest[0] = next_rest(i)
                kind_, j, top = kind_of(i)
            remember(i)
            if carcass:
                # board j to its new place, the others stay where they are
                es = entries(gg)
                ts = [float(e["div"].get("thickness", 19)) for e in es]
                pos = [e["pos"] for e in es]
                pos[j] = inside(float(value), ts[j], top)
                start, m = es[0]["b0"], []
                for p_, t_ in zip(pos, ts):
                    m.append(round(p_ - start, 1))
                    start = p_ + t_
                end = es[0]["b0"] + sum(gg[2]) + sum(ts)
                m.append(round(end - start, 1))
            else:
                m = list(gg[2])
                m[j] = float(value)
            ia.set_groups_dims(m, rest=rest[0])
            state()

        def field_done():
            if rest[0] != rest_built:
                # the rest moved: the grey line and the fields anew
                QtCore.QTimer.singleShot(0, self._side_new)
            else:
                state()

        def parts_new(v):
            # fewer parts: the upper boards are dropped; if they have cut-outs,
            # ask first (D212)
            gg = ia.divider_group()
            if gg is not None and v - 1 < len(gg[1]):
                names = self.boards_with_cut_outs(gg[1][v - 1:])
                if names and not self.ask_cut_outs(names):
                    sb_n.blockSignals(True)
                    sb_n.setValue(len(gg[1]) + 1)
                    sb_n.blockSignals(False)
                    return
            self._parts_remember = v
            if gg is not None and not gg[3]:
                dim_count(gg, v)
            else:
                ia.set_equal(v)
            state()
            new_if_different()

        def dim_count(gg, v):
            """Count with Size (D370): entered dimensions stay. More: the new part
            next to the rest, as big as its neighbour there; if that is not
            enough, it halves. Fewer: the part next to the rest is dropped, its
            dimension (with its board) goes to the rest."""
            m = list(gg[2])
            r = ia.group_rest_at()
            thickness = float(ia._get_node(gg[1][0])["divider"].get("thickness", 19))
            rest_v, below, above = m[r], m[:r], m[r + 1:]

            def add(size):
                if below or not above:
                    below.append(size)
                else:
                    above.insert(0, size)
            while len(below) + len(above) + 1 < v:
                latest = below[-1] if below else (above[0] if above else rest_v / 2.0)
                if rest_v - latest - thickness >= 1:
                    add(latest)
                    rest_v -= latest + thickness
                else:
                    half = round((rest_v - thickness) / 2.0, 1)
                    if half < 1:                 # nothing fits any more
                        v = len(below) + len(above) + 1
                        break
                    add(half)
                    rest_v = round(rest_v - thickness - half, 1)
            while len(below) + len(above) + 1 > v and (below or above):
                rest_v += (below.pop() if below else above.pop(0)) + thickness
            ia.set_equal(v)                   # create or remove dividers
            ia.set_groups_dims(below + [rest_v] + above, rest=len(below))

        sb_n.valueChanged.connect(parts_new)
        for i, sb in enumerate(field_widgets):
            sb.valueChanged.connect(lambda w, i=i: field_click(i, w))
            sb.editingFinished.connect(field_done)
        state()

        def parts_row():
            w = QtWidgets.QWidget()
            w._editor_own = True
            hb = QtWidgets.QHBoxLayout(w)
            hb.setContentsMargins(0, 0, 0, 0)
            hb.addWidget(sb_n)
            hb.addWidget(kind)
            hb.addStretch(1)
            return w

        def dims_row():
            w = QtWidgets.QWidget()
            w._editor_own = True
            raster = QtWidgets.QGridLayout(w)
            raster.setContentsMargins(0, 0, 0, 0)
            raster.setHorizontalSpacing(2)
            raster.setVerticalSpacing(2)
            for i, sb in enumerate(field_widgets):
                cell = QtWidgets.QWidget()
                cell._editor_own = True
                hb = QtWidgets.QHBoxLayout(cell)
                hb.setContentsMargins(0, 0, 0, 0)
                hb.setSpacing(1)
                hb.addWidget(sb)
                hb.addWidget(points[i])
                points[i].setVisible(getattr(points[i], "_at", False))
                raster.addWidget(tags[i], (i // 3) * 2, i % 3)
                raster.addWidget(cell, (i // 3) * 2 + 1, i % 3)
            raster.setColumnStretch(3, 1)
            return w

        title = _tr("Widths:") if typ == "ZS" else _tr("Heights:")
        if carcass:
            title = _tr("Positions:")
        r = rest[0]
        if not carcass:
            note = (_tr("Clear between the boards, without plinth") if typ == "ZB"
                    else _tr("Clear between the boards"))
        else:
            lines = []
            if typ == "ZB":
                if r > 0:
                    lines.append(_tr("Below the rest: from the underside of the cabinet to the top of the board")
                                 if r < n_fields - 1 else
                                 _tr("From the underside of the cabinet to the top of the board"))
                if r < n_fields - 1:
                    lines.append(_tr("Above the rest: from the top of the cabinet to the underside of the board")
                                 if r > 0 else
                                 _tr("From the top of the cabinet to the underside of the board"))
            else:
                if r > 0:
                    lines.append(_tr("Left of the rest: from the left outer edge to the right face of the partition")
                                 if r < n_fields - 1 else
                                 _tr("From the left outer edge to the right face of the partition"))
                if r < n_fields - 1:
                    lines.append(_tr("Right of the rest: from the right outer edge to the left face of the partition")
                                 if r > 0 else
                                 _tr("From the right outer edge to the left face of the partition"))
            # the grey Rest field is the clear size (user 2026-12-14: unclear)
            note = "\n".join(lines + [_tr("Rest: shows the clear size of that compartment")])

        def note_row():
            lbl = QtWidgets.QLabel(note)
            lbl.setObjectName("measure_note")
            # no word wrap: a wrapped second line was cut off (user 2026-12-14)
            lbl.setWordWrap(False)
            lbl.setStyleSheet("color: grey; font-size: 9pt;")
            lbl._editor_own = True
            return lbl
        # "gleich": the sizes are computed, nothing to enter: no switch
        # (user 2026-12-14: confusing there)
        measure = [] if equal else [(_tr("Dimensions:"), self._measure_choice)]
        return [(_tr("Parts:"), parts_row), *measure, (title, dims_row), ("", note_row)]

    def _board_rows(self, sel):
        """Thickness, setback and edge band of a divider; applies to all dividers
        of its group (board page, draft v7 state 4)."""
        import interior_dialog as ID
        ia = self.panels.interior
        div = ((sel.get("_div") or {}).get("div")) or {}
        typ = div.get("type", "ZS")
        # Field holder: the divider dialog (never shown), its fields go onto
        # the page
        dlg = ID._DividerDialog(typ, None, data=div, lip=ia._lip)
        self._divider_dlg = dlg

        def values_take_over(*_):
            d = dlg.get_data()
            ia.set_groups_values({k: d[k] for k in ("thickness", "edges", "rv", "rh")})

        for w in (dlg._sb_thickness, dlg._sb_rv, dlg._sb_rh):
            w.valueChanged.connect(values_take_over)
        rows = dlg._edges._rows
        for co, sp, ed in rows.values():
            co.currentIndexChanged.connect(values_take_over)
            sp.valueChanged.connect(values_take_over)
            ed.editingFinished.connect(values_take_over)
        row_list = [(_tr("Thickness:"), dlg._sb_thickness),
                  *_if("material", lambda: [(_tr("Material:"), self._material_field(
                      div.get("material"), "fixed_shelf" if typ == "ZB" else "partition",
                      lambda m: ia.set_groups_values({"material": m}))),
                      (_tr("Grain:"), self._grain_field(
                          div.get("material"), "fixed_shelf" if typ == "ZB" else "partition",
                          lambda m: ia.set_groups_values({"material": m})))]),
                  (_tr("Setback front:"), [dlg._sb_rv, _tr("Back:"), dlg._sb_rh])]
        names = list(rows)                       # front, back, top, bottom
        texts = dict(zip(names, dlg._edges._labels))
        key = "fixed_shelf" if typ == "ZB" else "partition"

        def shelf_raw():
            return dlg._edges.get_edges()

        def shelf_write(r):
            dlg._edges.set_edges(r or {})          # the dialog's values follow
            ia.set_groups_values({"edges": dlg._edges.get_edges()})

        def shelf_board():
            import part_material
            return part_material.resolve(key, None, self._lies, self.model.get("CabinetMaterials") or "",
                                         "", div.get("material")).get("board", "raw")
        default = dlg._edges._default
        row_list += self._dict_edges_rows([(n, texts[n]) for n in names], shelf_raw, shelf_write,
                                          lambda e: dict(default.get(e) or {}, active=float(
                                              (default.get(e) or {}).get("thickness") or 0) > 0),
                                          shelf_board, "shelf")
        # Cut-outs only in this one board, not the whole group (D209)
        path = list(sel.get("path") or [])
        if not _at("cut_outs"):
            return row_list
        row_list += [(_tr("Cut-outs"), None),
                   (lambda: CutOutBlock(self, None, path=path), None)]
        return row_list

    # ── Whole cabinet (round J) ───────────────────────────────────────────

    def _new_whole_side(self):
        self._verb_panel_back()
        if self._whole_inner is not None:
            self._whole_lay.takeAt(0)
            self._whole_inner.deleteLater()
        inner = QtWidgets.QWidget()
        self._whole_form = QtWidgets.QFormLayout(inner)
        self._whole_form.setFieldGrowthPolicy(QtWidgets.QFormLayout.FieldsStayAtSizeHint)
        self._whole_lay.insertWidget(0, inner)
        self._whole_inner = inner

    # Tabs of the 3D overview (navigation round, user 2026-11-11): what
    # applies to the whole cabinet; "Weitere Teile" = what cannot be clicked
    WHOLE_TAB = (("more", _tr("More parts")), ("fronts", _tr("All fronts")),
                   ("drawers", _tr("All drawers")), ("shelves", _tr("All shelves")),
                   ("material", "Material"))

    def _whole_rows(self):
        """Overview of the mode. 3D: one tab row, below it the fields of the
        selected tab; Front: only the note (the tabs only exist in 3D);
        Verbinder: drawing + fields of the joint."""
        if self._mode == "connectors":
            return self._whole_connector()
        if self._mode == "front":
            return [(lambda: self._note_row(
                _tr("Click a compartment, divider board, partition or front in the drawing.")),
                None)]
        # instead of tabs fixed heads like on the part pages (D355, D367)
        row_list = []
        for k, text in self.WHOLE_TAB:
            if k == "material" and not _at("material"):
                continue
            row_list += [(_tr(text), None)] + getattr(self, "_whole_" + k)()
        return row_list

    def _note_row(self, text):
        lbl = QtWidgets.QLabel(text)
        lbl._editor_own = True
        lbl.setObjectName("whole_note")
        lbl.setWordWrap(True)
        lbl.setEnabled(False)
        return lbl

    def _whole_click(self, group):
        self._whole_group[self._mode] = group
        self._part = ""           # forces the rebuild
        # afterwards, not in the middle of the click of the button that
        # disappears in the process
        QtCore.QTimer.singleShot(0, lambda: None if getattr(self, "_to", False)
                                 else self.show_part(None))

    def _whole_connector(self):
        """Connector view: the drawing on the left, on the right the fields of the
        selected joint (its name stands in the breadcrumb)."""
        def side():
            w = QtWidgets.QWidget()
            w._editor_own = True
            vb = QtWidgets.QVBoxLayout(w)
            vb.setContentsMargins(0, 4, 0, 0)
            # without a selection: the default of this cabinet (W6, D353)
            t = _ConnectorDefault(self.panels.connectors)
            t.setObjectName("connector_note")
            vb.addWidget(t)
            # the settings of the selected joint on the right, not below the drawing
            # (user 2026-11-10); back in _verb_panel_back
            vw = self.panels.connectors
            vw._lbl_sel.hide()              # the name stands in the breadcrumb
            # no fixed height here (that was for the room below the drawing):
            # otherwise a long empty page (user 2026-11-26)
            vw._panel_min_height = vw._panel.minimumHeight()
            vw._panel.setMinimumHeight(0)
            vb.addWidget(vw._panel)
            vb.addStretch(1)
            self._verb_panel_borrowed = True
            self._verb_note = t
            return w
        return [(side, None)]

    def _show_connector(self):
        """Connector view: first put the front drawing aside (otherwise the
        connector drawing remembered it as "3D"), then open."""
        self._from_to()
        if self._tab.is_front():
            self._tab.show_3d()
        self._verb_tab.show_front()

    def _verb_switch(self, at):
        """Callback of the connector drawing: open/in front or closed."""
        if getattr(self, "_to", False):
            return
        if at:
            self._btn_verb.setChecked(True)
            self._mode_set("connectors")
        elif self._mode == "connectors":
            self._btn_3d.setChecked(True)
            self._mode_set("3d")

    def _verb_selection(self, name):
        """Name of the selected joint into the breadcrumb, one row, too long
        with "…" (user 2026-11-11: the name above the fields was very tall)."""
        if getattr(self, "_to", False) or self._mode != "connectors":
            return
        note = getattr(self, "_verb_note", None)
        try:
            if note is not None:
                note.setVisible(not name)
        except RuntimeError:
            self._verb_note = None
        if not name:
            self._lbl_part.setText(_tr("Connectors"))
            self._lbl_part.setToolTip("")
            self._btn_whole.hide()
            self._btn_back.hide()
            return
        self._btn_whole.setText(_tr("Connectors") + "  ›")
        self._btn_whole.show()
        self._btn_back.show()
        space = max(80, self.form.width() - self._btn_whole.sizeHint().width() - 30)
        self._lbl_part.setText(self._lbl_part.fontMetrics().elidedText(
            name, QtCore.Qt.ElideRight, space))
        self._lbl_part.setToolTip(name)

    def _verb_panel_back(self):
        """Field box "Selected joint" back into the ConnectorWidget
        before the page is discarded."""
        if not getattr(self, "_verb_panel_borrowed", False):
            return
        self._verb_panel_borrowed = False
        try:
            vw = self.panels.connectors
            vw._panel.hide()                 # never show below the drawing
            vw._lbl_sel.show()
            vw._sel = None
            vw._panel.setMinimumHeight(getattr(vw, "_panel_min_height", 0))
            vw.layout().addWidget(vw._panel)
        except RuntimeError:
            pass

    def _whole_fronts(self):
        """Applies to all doors and drawer fronts of the cabinet. At the top the
        fields for everyone, the rest under "Mehr" (K2, D47: closed)."""
        import widgets as _widgets
        bd = self.binder
        location = bd.choice("DoorPosition")
        mounting = bd.choice("MountingPlate")
        mounting.setToolTip(_widgets.picture_tooltip(
            _tr("Mounting plate of the cup hinges on the side. With an inset door further back: door thickness "
                "+ 1 + setback."
                ),
            "mounting_plate_photo.png", "mounting_plate.svg"))
        thickness = bd.length("DoorThickness", 10, 40)
        gap = bd.length("DoorGap", 1, 10)
        gap.setToolTip(_tr("Gap between two fronts. With inset doors also all round to the cabinet."))
        lip = bd.length("DoorLipping", 0, 10)
        rear = bd.length("DoorSetback", 0, 10, decimals=1, step=0.5)
        rear_i = bd.length("DoorSetbackInset", 0, 50, decimals=1, step=0.5)
        half = bd.length("DoorHalfOverlay", 0, 30, decimals=1, step=0.5)
        full = bd.length("DoorFullOverlay", 0, 30, decimals=1, step=0.5)

        def state():
            inner = self.model.get("DoorPosition") == "inset"
            for w in (rear, half, full):
                w.setVisible(not inner)
            rear_i.setVisible(inner)
        self._rule(state)
        return [
            (_tr("Position:"), location),
            (_tr("Mounting plate:"), mounting),
            (_tr("Hinges:"), self._hinge_note()),
            (_tr("Thickness:"), thickness),
            (_tr("Gap:"), [gap, _Info(gap)]),
            (_tr("Lipping:"), lip),
            *_if("material", lambda: [(_tr("Grain:"), self._grain("FrontGrain", "doors.grain_direction"))]),
            # before under "Mehr"; the head already folds (D367)
            (_tr("Projection:"), rear),
            (_tr("Setback:"), rear_i),
            (_tr("Overlay half:"), [half, _tr("Full:"), full]),
        ]

    def _front_depth_group(self):
        """Front depth the worktop counts from (A1/A3): this cabinet with
        the editor's values, the others of its worktop as built."""
        import types
        import worktop
        values = {p: self.model.get(p) for p in ("DoorPosition", "DoorThickness", "DoorSetback")}
        try:
            values["InteriorData"] = self.model.get("InteriorData")
        except KeyError:
            values["InteriorData"] = getattr(self.obj, "InteriorData", "")
        ft = worktop.front_depth(types.SimpleNamespace(**values))
        try:
            for m in worktop.group(self.obj):
                if m is not self.obj:
                    ft = max(ft, worktop.front_depth(m))
        except Exception:
            pass
        return ft

    @staticmethod
    def _hinge_note():
        """Pointer (point 3): hinge heights are set per door on the Fach page."""
        lbl = QtWidgets.QLabel(_tr("You set the heights per door in the compartment."))
        lbl.setStyleSheet("font-style: italic;")
        lbl.setWordWrap(True)
        return lbl

    def _bands_front(self):
        """Hinge cups for the 2D front view (point 3): [{x, z, h, warn, links}]
        in interior coordinates (from the interior's bottom left), from the
        last build. Cached; cleared after each rebuild."""
        if getattr(self, "_bands_cache", None) is None:
            out = []
            try:
                import hinge_calc
                from interior_builder import compute_ia_bounds
                b = compute_ia_bounds(self.obj)
                for t in hinge_calc.cup_hinges(self.obj):
                    for band in t["hinge_list"]:
                        out.append({"x": band["cup"]["x"] - b["x0"], "z": band["cup"]["z"] - b["z0"],
                                    "h": band["cup"]["z_door"], "warn": bool(band.get("warning")),
                                    "left": t["din"] == "DIN L", "d": band["cup"]["d"]})
            except Exception as e:
                FreeCAD.Console.PrintWarning(_tr("[CabinetEditor] Hinges 2D: {0}").format(e) + "\n")
            self._bands_cache = out
        return self._bands_cache

    def _whole_drawers(self):
        """First the system (D41): the dovetailed box on Actro; a whole Hettich
        system follows (point 9). Details under "Mehr"."""
        bd = self.binder
        # Text buttons like on the compartment page (D142, navigation round tidy-up)
        # Hettich systems with metal side walls (D314 a, user 2026-11-22)
        import hettich_systems as HS
        system = compartment_page.Choice([(n, choices.label(choices.DRAWER_SYSTEM, n)) for n in HS.SYSTEMS_NAMES],
                                lambda s: bd.user("DrawerSystem", s), name="drawer_system")
        bd.custom("DrawerSystem", system, system.set_)
        for n in HS.SYSTEMS_NAMES[1:]:
            system.buttons[n].setToolTip(_tr("Metal side walls from Hettich. Bottom and back panel are cut."))
        self.sk_system = system

        def field(prop, lo, hi, tip=None, **kw):
            w = bd.length(prop, lo, hi, **kw)
            if tip:
                w.setToolTip(tip)
            return w
        groove = lambda w: [w, _Info(w)]
        deduction = field("DrawerBoxDeduction", 0, 200,
                     _tr("Box height of a drawer with a front: front height minus this value."))
        seam = field("DrawerGap", 0, 30, _tr("Gap between stacked drawers and to the compartment top."))
        return [
            (lambda: system, None),
            (_tr("Box = front minus:"), [deduction, _Info(deduction)]),
            (_tr("Joint:"), [seam, _Info(seam)]),
            (_tr("Wall:"), [field("DrawerSideThickness", 6, 30), _tr("Bottom board:"),
                            field("DrawerBottomThickness", 4, 20)]),
            (_tr("Groove built-in:"), groove(field("DrawerBottomHeightBuiltIn", 0, 60, _tr(
                "Bottom edge of the bottom groove above the bottom edge of the box. Only for built-in drawers.")))),
            (_tr("Groove inner:"), groove(field("DrawerBottomHeightInner", 0, 60, _tr(
                "Bottom edge of the bottom groove above the bottom edge of the box. Only for inner drawers.")))),
            (_tr("Groove depth:"), groove(field("DrawerGrooveDepth", 2, 15, _tr("Depth of the bottom groove in the box walls.")))),
            (_tr("Finger joints:"), groove(field("DrawerFingerPitch", 6, 40, _tr(
                "Pitch of the finger joints. The box height is rounded to whole finger joints.")))),
            (_tr("First finger:"), groove(field("DrawerFirstFinger", 6, 60, _tr("Height of the first finger from below.")))),
            (_tr("Bottom inner:"), groove(field("DrawerGapBottom", 0, 100, _tr(
                "Distance of the lowest inner drawer from the shelf.")))),
            (_tr("Runner:"), groove(field("DrawerBoxGapBottom", 0, 100, _tr(
                "Gap under the box for the runner. Only built-in drawers (behind doors there are inner boxes).")))),
            (_tr("Gap behind an inset door:"), groove(field("DrawerClearanceBehindDoor", 0, 50, _tr(
                "Gap between an inset door and the drawers behind it.")))),
            (self._under(_tr("Spacer behind the door")), None),
            (_tr("Thickness:"), [field("SpacerThickness", 0, 100), _tr("Height:"),
                             field("SpacerHeight", 0, 200)]),
            (_tr("Depth:"), [field("SpacerDepth", 0, 800, _tr("0 = full drawer depth")),
                             _tr("Offset:"),
                             field("SpacerZOffset", -200, 200,
                                  _tr("Z start relative to the bottom edge of the box (negative = below)"),
                                  decimals=1, step=0.5)]),
        ]

    def _under(self, text):
        """Small bold sub row within a head (not a head of its own)."""
        def build():
            lbl = QtWidgets.QLabel(text)
            lbl._editor_own = True
            f = lbl.font()
            f.setBold(True)
            lbl.setFont(f)
            lbl.setContentsMargins(0, 6, 0, 0)
            return lbl
        return build

    def _whole_shelves(self):
        """Air and setbacks of the shelves in this cabinet (D549 a); default
        from the settings, like everything else."""
        bd = self.binder
        clearance = bd.length("LooseShelfFrontGap", 0, 100)
        clearance.setToolTip(_tr("Gap at the front of the adjustable shelf. With an inset door from the door."))
        front = bd.length("ShelfSetbackFront", 0, 500)
        front.setToolTip(_tr("This far a shelf stands back at the front."))
        back = bd.length("ShelfSetbackBack", 0, 500)
        back.setToolTip(_tr("This far a shelf stands back at the back."))
        return [(_tr("Loose shelf gap front:"), clearance),
                (_tr("Shelf setback front:"), [front, _tr("Back:"), back])]

    # cabinet values of the Material page rows (M8: the same table as the
    # settings): thickness property per row, grain property (else the row's
    # own grain in CabinetMaterials)
    _ROW_THICKNESS = {"cabinet": "CabinetThickness", "back_panels": "BackPanelThickness",
                      "fronts": "DoorThickness", "cover_panels": "CoverPanelThickness",
                      "fillers": "FillerThickness", "drawers": "DrawerSideThickness",
                      "drawer_bottom": "DrawerBottomThickness"}
    _ROW_GRAIN = {"cabinet": "CabinetGrain", "back_panels": "BackPanelGrain", "fronts": "FrontGrain"}

    def _whole_material(self):
        """The cabinet's Material (user 2026-12-23): one panel per part type
        like the settings' Material page, a summary line and "Change" for the
        form, fields in the agreed order. Every field shows the real value:
        grey = from the settings, black = this cabinet's own; "↺" takes the
        row back to the settings."""
        import material_page
        box = QtWidgets.QWidget()
        box.setObjectName("cabinet_material_table")
        vb = QtWidgets.QVBoxLayout(box)
        vb.setContentsMargins(0, 0, 0, 0)
        vb.setSpacing(0)
        refresh = []
        for row in material_page.ROWS:
            panel, update = self._material_row(row)
            vb.addWidget(panel)
            refresh.append(update)

        def all_(*_a):
            for f in refresh:
                try:
                    f()
                except RuntimeError:
                    pass
        self.binder.changed.connect(all_)
        box.destroyed.connect(lambda *_a: self._disconnect(self.binder.changed, all_))
        all_()
        return [(SPAN, box)]

    @staticmethod
    def _disconnect(signal, slot):
        try:
            signal.disconnect(slot)
        except (RuntimeError, TypeError):
            pass

    def _row_own(self, cat):
        e = self.model.entry("CabinetMaterials", (cat,))
        return dict(e) if isinstance(e, dict) else {}

    def _row_write(self, cat, **values):
        """Own values of a row (CabinetMaterials[cat]); "" / None removes."""
        e = self._row_own(cat)
        for k, v in values.items():
            if v in ("", None):
                e.pop(k, None)
            else:
                e[k] = v
        e.setdefault("kind", "")
        e.setdefault("decor", "")
        keep = e["kind"] or e["decor"] or len(e) > 2
        self.binder.user("CabinetMaterials", e if keep else None, path=(cat,))

    def _row_board(self, cat, depth=0):
        """(kind, decor) a row really has on this cabinet: own pair, else the
        settings'; "like the cabinet / fronts" follow that row."""
        import material_page
        own = self._row_own(cat)
        if own.get("kind") or own.get("decor"):
            k, d = own.get("kind", ""), own.get("decor", "")
        else:
            k = self._lies(f"materials.{cat}.kind") or ""
            d = self._lies(f"materials.{cat}.decor") or ""
        f = material_page.follow_row(k)
        if f and depth < 2:
            return self._row_board(f, depth + 1)
        return k, d

    def _own_decor_editor(self, box, text):
        """A decor that is in no list: add it as an own decor (name + the
        sheet's grain) to the settings, like on the Material page; cancel
        puts the old value back (no free text, user 2026-12-23)."""
        import copy
        import material_page
        import settings as ES
        dlg = material_page.OwnDecorDialog(text, self.form)
        if dlg.exec_() != QtWidgets.QDialog.Accepted or not dlg.entry()["name"]:
            box.set_(getattr(box, "_last", ""))
            return
        e = dlg.entry()
        data = copy.deepcopy(ES.load())
        mats = data.setdefault("materials", {})
        own = [d for d in (mats.get("own_decors") or []) if str(d.get("name", "")).lower() != e["name"].lower()]
        mats["own_decors"] = own + [e]
        ES.save(data)
        try:
            import cabinet_feature
            cabinet_feature.recolor_all()       # its colour in 3D
        except Exception:
            pass
        box.set_decors(box._decor_list + [e["name"]])
        box.set_(e["name"])

    # the edge lines whose thickness is a cabinet field (no "active": 0 = none)
    _EDGE_PROP = {("cabinet", "front"): "LippingThickness", ("fronts", "all"): "DoorLipping"}

    def _own_props(self):
        """The cabinet fields of the Material rows that differ from the
        settings (shown black)."""
        import settings as ES
        out = set()
        for prop in set(self._ROW_THICKNESS.values()) | set(self._ROW_GRAIN.values()) | set(self._EDGE_PROP.values()):
            path = ES.CABINET_FIELD_TO_PATH.get(prop)
            try:
                v, s_ = self.model.get(prop), self._lies(path) if path else None
            except KeyError:
                continue
            if path and s_ not in ("", None) and v != s_ and not (
                    isinstance(v, (int, float)) and isinstance(s_, (int, float)) and abs(v - s_) < 1e-6):
                out.add(prop)
        return out

    def _row_edge_write(self, cat, side, v):
        """A row's own edge (CabinetMaterials[cat].edges[side]); None removes."""
        own = self._row_own(cat)
        edges = dict(own.get("edges") or {}) if isinstance(own.get("edges"), dict) else {}
        if v is None:
            edges.pop(side, None)
        else:
            edges[side] = dict(v)
        self._row_write(cat, edges=edges or None)

    def _row_edge_getset(self, row, side, ps):
        """(get, set) of one edge of a Material row in the editor: inherited =
        the settings (the cabinet kind's visible edges too), own = this
        cabinet's."""
        import edge_band
        import row_edges
        cat = row["key"]
        prop = self._EDGE_PROP.get((cat, side))

        def inherited():
            if cat == "cabinet" and side in edge_band.CABINET_SIDES:
                import cabinet_kinds
                vis = cabinet_kinds.visible_edges(cabinet_kinds.kind_of(
                    {p: self.model.get(p) for p in cabinet_kinds._VALUE_PROPS}), self._lies)
                return dict(edge_band.cabinet_setting(self._lies, None, vis)[side])
            if prop:
                th = float(self._lies(ps["thickness"]) or 0)
                d = str(self._lies(ps["decor"]) or "")
                return {"active": th > 0, "thickness": th, "kind": str(self._lies(ps["kind"]) or ""),
                        "decor": "" if d in ("", "board") else d}
            return dict(row_edges.setting(cat, self._lies)[side])

        def get():
            own = ((self._row_own(cat).get("edges") or {}).get(side))
            own = dict(own) if isinstance(own, dict) else None
            if own is not None and (cat, side) == ("cabinet", "front") and own.get("decor") == "board":
                own["decor"] = ""            # stored "board": an own "wie Platte" (see set_)
            if prop:
                th = float(self.model.get(prop) or 0)
                if prop in self._own_props() or own is not None:
                    own = dict(own or {}, thickness=th, active=th > 0)
            return own, inherited()

        def set_(v):
            if v is None:
                self._row_edge_write(cat, side, None)
                if prop:
                    self.binder.user(prop, float(self._lies(ps["thickness"]) or 0))
                return
            if prop:
                self.binder.user(prop, float(v.get("thickness") or 0) if v.get("active") else 0.0)
                v = {k: v.get(k, "") for k in ("kind", "decor")}
            if (cat, side) == ("cabinet", "front") and not v.get("decor"):
                # "" would mean "not own" and the settings' "wie Fronten" would
                # come back (part_material.front_edge_like): like the settings
                # dialog, an own "wie Platte" is stored as "board"
                v = dict(v, decor="board")
            self._row_edge_write(cat, side, v)
        return get, set_

    def _row_edge_line(self, row, side, label, ps, board, decors, ek):
        """One edge line of a Material row in the editor (_row_edge_getset)."""
        import material_page
        cat = row["key"]
        get, set_ = self._row_edge_getset(row, side, ps)
        fb = None
        if side == row.get("like_fronts"):
            fb = lambda: self._row_block_board("fronts")
        return material_page.EdgeRow(label, get, set_, board, decors, ek, like_fronts=fb is not None,
                                     front_board=fb, name=f"{cat}_{side}")

    def _row_block_board(self, cat):
        import part_material
        k, d = self._row_board(cat)
        own = self._row_own(cat)
        e = own if (own.get("kind") or own.get("decor") or own.get("board")) else {
            "kind": k, "decor": d, "board": self._lies(f"materials.{cat}.board") or "",
            "layer": self._lies(f"materials.{cat}.layer")}
        return part_material.board_of(e)

    def _material_row(self, row):
        """Panel + update() of one Material row in the editor: the block of
        the settings (material_page.RowBlock, user 2026-12-24), grey = from
        the settings, black = this cabinet's own, ↺ = like the settings."""
        import edge_band
        import material_page
        import part_material
        import edge_band_field
        bd = self.binder
        cat = row["key"]
        panel = material_page.RowPanel(row["label"])
        panel.setObjectName(f"material_row_{cat}")
        follows = [part_material.LIKE_CABINET, part_material.LIKE_FRONTS] if cat in part_material.FOLLOWS else []
        _BOARD = ("kind", "decor", "board", "layer")
        # the block (board fields, edge lines) is built when the row is
        # opened (speed, user 2026-12-25: the overview built ~200 widgets of
        # closed rows on every return from a part page)
        st = {"block": None, "board": None, "lines": []}

        def board_state():
            own = self._row_own(cat)
            mine = {k: own[k] for k in _BOARD if own.get(k) not in (None, "", {})}
            if not (mine.get("kind") or mine.get("decor") or mine.get("board")):
                mine = None
            inh = {k: self._lies(f"materials.{cat}.{k}") for k in _BOARD}
            inh = {k: v for k, v in inh.items() if v not in (None, "", {})}
            if not inh.get("kind") and inh.get("board") != "solid":
                inh["kind"] = self._lies(material_page.CARRIER) or ""
            return mine, inh

        def board_shown():
            if st["board"] is not None:
                return st["board"].shown()
            mine, inh = board_state()
            return material_page.board_shown(mine or inh, follows)

        def board_write(v):
            if v is None:
                self._row_write(cat, kind="", decor="", board="", layer=None)
            else:
                self._row_write(cat, kind=v.get("kind", ""), decor=v.get("decor", ""),
                                board=v.get("board", ""), layer=v.get("layer") or None)
            if isinstance(th, material_page.LayerThickness):
                th.layer_changed()
        # thickness; with a Belag the field shows the carrier (layers.py, QH1)
        prop = self._ROW_THICKNESS.get(cat)

        def row_layer():
            v = board_shown()
            return v.get("layer") or {} if v.get("board") in ("hpl", "veneer") else {}
        if prop and part_material.layers_on():
            th = material_page.LayerThickness(row_layer)
            th.setObjectName(f"row_thickness_{cat}")

            def show_th(v, w=th):
                old_b = w.blockSignals(True)
                w.set_(v)
                w.blockSignals(old_b)
            bd.custom(prop, th, show_th)
            th.changed.connect(lambda: bd.user(prop, th.value()))
        elif prop:
            th = bd.length(prop, 2, 60)
        else:
            th = QtWidgets.QLabel(row["like"])
            th.setStyleSheet("color: #666;")
        # grain: the cabinet field, else the row's own (M5)
        gp = self._ROW_GRAIN.get(cat)
        if gp:
            grain = self._grain(gp, row["grain"])
        else:
            grain = widgets.ComboBox()
            grain.setObjectName(f"row_grain_{cat}")
            grain.addItem("", "")
            for label, value in choices.items(row["grains"]):
                grain.addItem(label, value)
            grain.activated.connect(lambda _i: self._row_write(cat, grain=grain.currentData() or ""))
        edges = [(side, label, ps) + self._row_edge_getset(row, side, ps) for side, label, ps in row["edges"] or []]

        def build():
            if st["block"] is not None:
                return st["block"]
            decors = self._board_decors()
            board = material_page.BoardFields(decors, part_material.kinds(self._lies), follows)
            for w, n in ((board.board, "row_board"), (board.decor, "row_decor"), (board.carrier, "row_kind"),
                         (board.layer, "row_layer"), (board.reset, "row_board_reset")):
                w.setObjectName(f"{n}_{cat}")
            board.own_wanted.connect(lambda text: self._own_decor_editor(board.decor, text))
            mine, inh = board_state()
            board.set_state(mine, inh)
            board.changed.connect(board_write)
            st["board"] = board
            ek = edge_band.kinds(self._lies) or list(edge_band.KIND_NAMES)
            lines = []
            for side, label, _ps, get, set_ in edges:
                fb = (lambda: self._row_block_board("fronts")) if side == row.get("like_fronts") else None
                ln = material_page.EdgeRow(label, get, set_, board.board_kind, decors, ek,
                                           like_fronts=fb is not None, front_board=fb, name=f"{cat}_{side}")
                ln.changed.connect(lambda: QtCore.QTimer.singleShot(0, update))
                lines.append(ln)
            st["lines"] = lines
            st["block"] = material_page.RowBlock(row, panel, board, th, grain, lines,
                                                 lambda: part_material.sheets(self._lies))
            update()
            return st["block"]
        panel.button.toggled.connect(lambda on: on and build())
        panel.build = build
        reset = QtWidgets.QToolButton()
        reset.setText("↺")
        reset.setObjectName(f"row_reset_{cat}")
        reset.setToolTip(_tr("Like the settings: this cabinet's own values of this row go."))

        def reset_all():
            for _s, _l, _p, get, set_ in edges:
                if get()[0] is not None:
                    set_(None)
            bd.user("CabinetMaterials", None, path=(cat,))
        reset.clicked.connect(reset_all)
        panel.tail.addWidget(reset)
        own_style = lambda w, own: material_page._style((w,), "" if own else "color: #888;")

        def update():
            own = self._row_own(cat)
            block, board = st["block"], st["board"]
            try:
                mine, inh = board_state()
                if board is not None:
                    board.kinds = part_material.kinds(self._lies)
                    board.set_state(mine, inh)
                if not gp:
                    s_g = self._lies(row["grain"]) or ""
                    old = grain.blockSignals(True)
                    grain.setItemText(0, _tr("like the settings ({0})").format(
                        choices.label(row["grains"], s_g) if s_g else "-"))
                    grain.setCurrentIndex(max(0, grain.findData(own.get("grain") or "")))
                    grain.blockSignals(old)
                    own_style(grain, bool(own.get("grain")))
                if block is not None:
                    block.refresh()
            except RuntimeError:
                return
            got = [(label, get()) for _s, label, _p, get, _set in edges]
            edges_own = any(g[0] is not None for _l, g in got)
            props = self._own_props()
            reset.setVisible(bool(own) or edges_own)
            flags = {"thickness": bool(prop and prop in props), "board": mine is not None,
                     "grain": bool(own.get("grain") or (gp and gp in props)), "edges": edges_own}
            if block is not None:
                items = block.summary(flags)
            else:
                v = board_shown()
                has = part_material.board_has_grain(v["board"], v.get("kind", ""), v.get("decor", ""),
                                                    part_material.sheets(self._lies))
                lines = None if not row["edges"] else [
                    (label, {"active": False, "thickness": 0.0, "kind": "", "decor": "",
                             **(g[1] or {}), **(g[0] or {})}) for label, g in got]
                items = material_page.row_summary(row, v, th.value() if row["thickness"] and prop else 0,
                                                  grain.currentText(), has, lines, flags)
            panel.set_summary(items)
        return panel, update

    def _more_parts(self):
        """[(part_id, name, value)]: what cannot be clicked in 3D: back panel,
        plinth and parts that are "Keine" (user 2026-11-11)."""
        o = self.obj
        g = lambda n, v=None: getattr(o, n, v)
        constr = str(g("BackPanelConstruction", "applied"))
        rw = (_tr("none") if constr == "none"
              else f"{float(g('BackPanelThickness', 0) or 0):g} · {choices.label(choices.BACK_PANEL, constr)}")
        typ = str(g("PlinthKind", "none"))
        plinth = {"plinth_front": _tr("Panel {0:g}").format(float(g("PlinthHeight", 0) or 0)),
                  "feet": _tr("Feet {0:g}").format(float(g("FootHeight", 0) or 0))
                  }.get(typ, _tr("none", "masc"))
        import worktop
        ap = (_tr("{0:g} mm").format(worktop.thickness(o)) if worktop.covered(o)
              else _tr("none"))
        if worktop.covered(o) and len(worktop.group(o)) > 1:
            ap += " · " + _tr("{0} cabinets").format(len(worktop.group(o)))
        out = [("back_panel", _tr("Back panel"), rw), ("plinth_front", _tr("Plinth"), plinth)]
        if _at("worktop"):                         # Release R2
            out.append(("worktop", _tr("Worktop"), ap))
        for part, name, prop in (("side_left", _tr("Left side"), "LeftSideKind"),
                                 ("side_right", _tr("Right side"), "RightSideKind"),
                                 ("top", _tr("Top panel"), "TopKind"),
                                 ("bottom", _tr("Bottom panel"), "BottomKind")):
            if str(g(prop, "board")) == "none":
                out.append((part, name, _tr("None")))
        return out

    def _whole_more(self):
        """One row per part: name on the left, value on the right, a click opens it."""
        def list_():
            w = QtWidgets.QWidget()
            w._editor_own = True
            vb = QtWidgets.QVBoxLayout(w)
            vb.setContentsMargins(0, 4, 0, 0)
            vb.setSpacing(3)
            for part, name, value in self._more_parts():
                b = QtWidgets.QPushButton()
                b.setObjectName("further_" + part)
                b.setCursor(QtCore.Qt.PointingHandCursor)
                hb = QtWidgets.QHBoxLayout(b)
                hb.setContentsMargins(8, 0, 8, 0)
                left, right = QtWidgets.QLabel(name), QtWidgets.QLabel(value)
                right.setEnabled(False)
                for x in (left, right):
                    x.setAttribute(QtCore.Qt.WA_TransparentForMouseEvents)
                hb.addWidget(left)
                hb.addStretch(1)
                hb.addWidget(right)
                b.setMinimumHeight(max(26, left.sizeHint().height() + 10))
                b.clicked.connect(lambda _c=False, t=part: QtCore.QTimer.singleShot(
                    0, lambda: self.show_part(t)))
                vb.addWidget(b)
            t = self._note_row(_tr("Click everything else in 3D."))
            vb.addWidget(t)
            return w
        return [(list_, None)]

    # ── Views 3D | Front | Verbinder ──────────────────────────────────────

    def _connector_3d(self, at):
        """Switch "Verbinder im 3D zeigen": file setting, rebuild all cabinets of
        the file (like the finger joints, outside the transaction: Cancel
        leaves the view as it is)."""
        if connectors.in_3d(self.doc) == at:
            return
        project.set_(self.doc, connectors.IN_3D_PATH, bool(at))
        for o in self.doc.Objects:
            if hasattr(o, "ConnectorOverrides"):
                o.touch()
        self.builds = True
        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
        try:
            self.doc.recompute()
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()
            self.builds = False

    def _scribe_3d(self, at):
        """Switch "Anschnitt zeigen": file setting, rebuild all cabinets
        (like "Show hardware")."""
        import scribe
        if scribe.in_3d(self.doc) == bool(at):
            return
        project.set_(self.doc, scribe.IN_3D_PATH, bool(at))
        for o in self.doc.Objects:
            if type(getattr(o, "Proxy", None)).__name__ == "CabinetFeature":
                o.touch()
        self.builds = True
        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
        try:
            self.doc.recompute()
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()
            self.builds = False

    def _inserts_3d(self, at):
        """Switch "Show grip inserts": file setting, rebuild the cabinets
        with a grip (like "Show hardware")."""
        import grip3d
        if grip3d.in_3d(self.doc) == bool(at):
            return
        project.set_(self.doc, grip3d.IN_3D_PATH, bool(at))
        for o in self.doc.Objects:
            if '"front_grip' in str(getattr(o, "InteriorData", "")):
                o.touch()
        self.builds = True
        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
        try:
            self.doc.recompute()
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()
            self.builds = False

    def _hardware_3d(self, at):
        """Switch "Show hardware": file setting, rebuild all cabinets
        (outside the transaction like "Verbinder zeigen")."""
        import hardware3d
        if hardware3d.in_3d(self.doc) == bool(at):
            return
        project.set_(self.doc, hardware3d.IN_3D_PATH, bool(at))
        for o in self.doc.Objects:
            if type(getattr(o, "Proxy", None)).__name__ == "CabinetFeature":
                o.touch()
        self.builds = True
        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
        try:
            self.doc.recompute()
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()
            self.builds = False

    def _grain_3d(self, at):
        """Switch "Maserung zeigen": file setting, display only (no rebuild,
        outside the transaction like "Verbinder zeigen")."""
        import grain3d
        if grain3d.in_3d(self.doc) != bool(at):
            project.set_(self.doc, grain3d.IN_3D_PATH, bool(at))
        grain3d.update_all(self.doc)

    def _transparent(self, at):
        """Display only; inside the transaction, Cancel takes it back."""
        if bool(getattr(self.obj, "FrontsTransparent", False)) == at:
            return
        self.obj.FrontsTransparent = at
        self.builds = True
        try:
            self.doc.recompute()
        finally:
            self.builds = False

    def _show_cut_outs(self, block):
        """2D view of the cut-outs for the board of this page."""
        if self._from_tab.is_open() and self._from_tab.view.block is not block:
            self._from_tab.close()
        part = self._part
        if self._tab.is_front():
            self._tab.show_3d()
        if self._verb_tab.is_open():
            self._verb_panel_back()
            self._verb_tab.close()
        # opened from the front view (user 2026-11-14): switching to 3D showed
        # the overview, the board page with its block was gone
        if self._part != part:
            self._latest3d = part
            self.show_part(part)
        new = getattr(self, "_from_block", None)
        if new is not None and new is not block and new.lives() and new.path == block.path:
            block = new
        self._from_block = block
        self._from_tab.show_front()
        block.view_state()

    def _from_switch(self, at):
        """Back to 3D (button or window closed): the drawing closes."""
        if not at and not getattr(self, "_to", False) and self._from_tab.is_open():
            QtCore.QTimer.singleShot(0, self._from_tab.close)
        b = getattr(self, "_from_block", None)
        if b is not None and not getattr(self, "_to", False):
            QtCore.QTimer.singleShot(0, lambda: b.view_state() if b.lives() else None)

    def _from_to(self):
        if self._from_tab.is_open():
            self._from_tab.close()

    def _show_front(self):
        self._from_to()
        # Close the connector drawing first (gives back the 3D view), then the
        # front; otherwise the front remembered the drawing as "3D"
        if self._verb_tab.is_open():
            self._verb_panel_back()
            self._verb_tab.close()
        self._tab.show_front()

    def _show_3d(self):
        self._from_to()
        if self._verb_tab.is_open():
            self._verb_panel_back()
            self._verb_tab.close()
        self._tab.show_3d()

    def _new_part_side(self):
        """Empty part page; the old one (with the editor's own headings) is
        discarded; the borrowed fields are already back by then."""
        if self._part_inner is not None:
            self._part_holder_lay.takeAt(0)
            self._part_inner.deleteLater()
        inner = QtWidgets.QWidget()
        self._part_form = QtWidgets.QFormLayout(inner)
        self._part_form.setFieldGrowthPolicy(QtWidgets.QFormLayout.FieldsStayAtSizeHint)
        self._part_holder_lay.insertWidget(0, inner)
        if self._part_holder_lay.count() == 1:
            self._part_holder_lay.addStretch(1)
        self._part_inner = inner

    def _form_label(self, field):
        for lay in self.panels.holder.findChildren(QtWidgets.QFormLayout):
            if lay.indexOf(field) >= 0:
                return lay.labelForField(field)
        return None

    def show_part(self, part):
        """part = LabelSuffix of the clicked part, None = whole cabinet;
        ("front", object name) = front in 3D, ("fach", ...) = selection in the
        front view (see _compartment_side)."""
        if getattr(self, "_to", False) and part is not None:
            return
        if self._mode == "connectors" and part is not None:
            # a part selected (e.g. in 3D): connector view closed, into 3D
            self._mode = "3d"
            self._btn_3d.setChecked(True)
            self._mode_show()
            self._verb_panel_back()
            self._verb_tab.close()
        # "Dahinter" only for a selection from 3D (probe clicking deeper)
        if not getattr(self, "_from_3d", False) and getattr(self, "_depth", None) is not None:
            self._depth.selected(None)
        sides = self._sides()
        # Front or shelf in 3D: the page of its compartment, the view stays 3D
        # (D140, user 2026-11-11; before D48: jump into the front view)
        if isinstance(part, tuple) and part[0] == "front":
            # own page of the door or drawer front (D362, user 2026-11-24; before
            # the compartment page)
            fk = self._front_selected(part[1])
            if self._mode == "front":
                part = fk                # in the front view: the compartment
            else:
                # with 2 doors: which one (label ends with "(L)" / "(R)")
                o = self.doc.getObject(part[1])
                right = str(getattr(o, "LabelSuffix", "") or "").endswith("_right")
                part = ("front_part", fk[2], "R" if right else "") if fk is not None else None
        elif isinstance(part, tuple) and part[0] == "front_part":
            ia = self.panels.interior
            self._ia_still = True
            try:
                ia._select_path(list(part[1]))
            finally:
                self._ia_still = False
            if ia.selection() is None:
                part = None
        elif isinstance(part, tuple) and part[0] == "shelf3d":
            part = self._shelf_selected(part[1])
        elif isinstance(part, tuple) and part[0] == "divider3d_click":
            part = self._divider_selected(part[1])
            if part is not None:
                self._mode = "3d"
        elif isinstance(part, tuple) and part[0] == "divider3d":
            # back to a remembered divider page: select the divider again
            ia = self.panels.interior
            if not any(tuple(dv["path"]) == part[1] for dv in ia._dividers):
                part = None
            else:
                self._ia_still = True
                try:
                    ia._select_path(list(part[1]))
                finally:
                    self._ia_still = False
        if isinstance(part, tuple) and part[0] == "divider3d":
            sides = {part: self._divider3d_side(part)}
        elif isinstance(part, tuple) and part[0] == "front_part":
            side = self._front_part_side(part)
            sides = {part: side} if side is not None else {}
        elif isinstance(part, tuple):
            sides = {part: self._compartment_side(part)}
        if part not in sides:
            part = None
        title = sides[part][0] if part else None
        key = part
        if key == self._part and self._stack.currentIndex() == (0 if part is None else 1):
            return
        # only paint again after the build (user 2026-11-24: a click on a
        # divider board made the page flicker); _side_new already does that itself
        self._paint_stop()
        # the cut-out drawing belongs to the one board page
        self._from_to()
        # the connector drawing only belongs to the connector view: going
        # elsewhere -> close, back to the 3D view (user 2026-11-10)
        if self._mode != "connectors" and self._verb_tab.is_open():
            self._verb_panel_back()
            self._verb_tab.close()
        # Fields back to their place in the tabs, then a fresh empty page
        self._borrow.back()
        self._new_part_side()
        self._part = key
        # Front drawing: the board orange only on its own page
        ia = self.panels.interior
        if ia is not None:
            ia.board_mark = isinstance(part, tuple) and part[0] == "divider3d"
            ia.draw()

        # Compartment pages depend on the selection of the front drawing: do not
        # remember them as "last in 3D"
        if self._mode == "3d" and part is not None and not (
                isinstance(part, tuple) and part[0] == "compartment"):
            self._latest3d = part
        root = {"3d": _tr("Cabinet"), "front": _tr("Front & inside"),
                  "connectors": _tr("Connectors")}[self._mode]
        self._top_path = self._parent_range(part)
        if self._top_path is not None:
            self._btn_top.setText(self._range_title(self._top_path) + "  ›")
        self._btn_top.setVisible(self._top_path is not None)
        # Basic settings: overview open, part page one row (D365)
        self._reason_fold(part is None)
        # Overview in the cabinet: no title "Korpus" above the heads (D367)
        self._lbl_part.setVisible(not (part is None and self._mode == "3d"))
        self._below_show(part)
        if part is None:
            self._lbl_behind.hide()
            self._lbl_part.setText(root)
            self._btn_whole.hide()
            if not getattr(self, "_to", False):
                self._new_whole_side()
                self.rows_insert(self._whole_form, self._whole_rows())
                _compact(self._whole_inner)
                _equal_wide(self._borrow)
            self._stack.setCurrentIndex(0)
            self._roles_top()
            self._btn_back.hide()
            if self._mode == "connectors":
                vw = self.panels.connectors
                j = vw._current_joint() if vw._sel else None
                self._verb_selection(j["label"] if j else None)
            return

        self._lbl_part.setToolTip("")
        self._lbl_part.setText(title)
        self._btn_whole.setText(root.replace("&", "&&") + "  ›")
        self._btn_whole.show()
        self.rows_insert(self._part_form, sides[part][1]())
        _compact(self._part_inner)
        _equal_wide(self._borrow, [w for w in self._part_inner.findChildren(
            QtWidgets.QAbstractSpinBox) if getattr(w, "_equal_wide", False)])
        if isinstance(part, tuple) and part[0] in ("compartment", "front_part"):
            _two_widths(self._part_inner)
        self._stack.setCurrentIndex(1)
        self._roles_top()
        # on every page with a breadcrumb (user 2026-11-20: first plinth and
        # back panel, "we might add that for the other breadcrumbs as well")
        self._btn_back.show()
        self._btn_back.setText(_tr("‹ Back"))
        self._btn_back.setToolTip(_tr("Back to the overview"))
        if self._mode == "front":
            # short breadcrumb (user 2026-12-14: the links were cut off): only
            # "‹" one level up + this page's name + its parts
            self._btn_whole.hide()
            self._btn_top.hide()
            self._btn_back.setText("‹")
            up = (self._range_title(self._top_path) if self._top_path is not None
                  else root)
            self._btn_back.setToolTip(_tr("Up to: {0}").format(up))
        if self._mode == "front" and isinstance(part, tuple) and part[0] == "compartment":
            self._front_latest = list(part[2])
            if not part[2]:
                # the whole front: there is nothing above it (D297 a)
                self._btn_back.hide()
                self._btn_whole.hide()
        self._behind_show()

    def _notes_show(self):
        """What the last rebuild of this cabinet had to say (messages.py)."""
        import messages
        memo = getattr(self, "_memo", None)
        if memo is None:
            return
        texts = messages.for_(self.obj.Name)
        try:
            self._memo_width = self.form.width() if self.form is not None else 0
            if texts:
                row = texts[0] if len(texts) == 1 else \
                    _tr("{0} (+{1} more)").format(texts[0], len(texts) - 1)
                space = max(120, (self.form.width() if self.form is not None else 400) - 24)
                memo.setText(memo.fontMetrics().elidedText(row, QtCore.Qt.ElideMiddle, space))
                memo.setToolTip("\n".join(texts))
                memo.setStyleSheet(self._memo_style)
            else:
                memo.setText("")
                memo.setToolTip("")
                # empty: without the orange line, only the room
                memo.setStyleSheet("QLabel { border-left: 3px solid transparent; padding: 2px 6px; }")
            # the row stays, even empty: that way nothing jumps; not in the
            # connector view (user 2026-11-24)
            memo.setVisible(self._mode != "connectors")
        except RuntimeError:              # editor already closed
            pass

    def _behind_show(self):
        depth = getattr(self, "_depth", None)
        parts = depth.behind() if depth is not None else []
        while self._behind_lay.count():
            w = self._behind_lay.takeAt(0).widget()
            if w is not None:
                w.deleteLater()
        # only one button: the next part behind; a click goes one level deeper,
        # like a second click in 3D (user 2026-11-24: several buttons burst the row)
        if parts:
            i, name = parts[0]
            b = QtWidgets.QPushButton(name + "  ›")
            b.setAutoDefault(False)
            b.setCursor(QtCore.Qt.PointingHandCursor)
            b.setToolTip(_tr("Further back: {0}").format(" › ".join(n for _i, n in parts)))
            b.clicked.connect(lambda _=False, i=i: self._depth.select(i))
            self._behind_lay.addWidget(b)
        self._lbl_behind.setVisible(bool(parts))

    def rows_insert(self, form, row_list):
        """Rows (see the comment above _kb_rows) into a form: the part page or a
        step box of the compartment page (compartment_page.py). A sub heading
        becomes a fixed head that folds its section open and closed (structure
        rebuild S1, D351/D354); the rows after it stand in this section."""
        outer = form
        heads, labels = [], []
        free = False                    # rows before the first head
        side = repr((self._mode, self._part))
        level = "cabinet" if form is getattr(self, "_whole_form", None) else "part"
        for caption, field in row_list:
            if callable(caption):  # own widget (e.g. divider fields)
                form.addRow(caption())
                continue
            if field is None:            # sub heading -> head
                section = QtWidgets.QWidget()
                section._editor_own = True
                section.setObjectName("section_" + caption)
                under = QtWidgets.QFormLayout(section)
                under.setContentsMargins(8, 6, 8, 8)
                under.setFieldGrowthPolicy(outer.fieldGrowthPolicy())
                mat_key = (side, caption)
                # first head of a page open if nothing stands before it; the others
                # closed until you open them yourself (D352, D358)
                default = (not heads and not free) or ALL_HEADS_IS_OPEN
                if isinstance(caption, editor_style.OpenHeading):
                    # Compartment page: open, remembered the same for all compartments (S3)
                    mat_key, default = ("compartment_page", str(caption)), True
                is_open = self._head_is_open.get(mat_key, default)
                k = editor_style.Header(caption, section, is_open, self._head_is_open, mat_key,
                                        level=level)
                outer.addRow(editor_style.section_frame(k, section))
                heads.append(k)
                form = under
                continue
            free = free or not heads
            if caption is SPAN:
                self._borrow.borrow(field)
                hidden = _hidden(field)
                form.addRow(field)
                field.setHidden(hidden)
                continue
            if caption is AUTO:
                caption = self._form_label(field) or ""
            if isinstance(caption, str):
                lbl = QtWidgets.QLabel(caption)
                lbl._editor_own = True
            else:
                lbl = self._borrow.borrow(caption)
            labels.append(lbl)
            if callable(field):          # own row with borrowed fields
                row = field()
                form.addRow(lbl, row)
                getattr(row, "_after", lambda: None)()
                lbl.setHidden(_hidden(row))
                _Follows(lbl, row)
                continue
            if isinstance(field, list):
                # several fields in one row (edge band: mode, thickness, material)
                row = QtWidgets.QWidget()
                row._editor_own = True
                hb = QtWidgets.QHBoxLayout(row)
                hb.setContentsMargins(0, 0, 0, 0)
                first, is_open, last = None, [], None
                for w in field:
                    if isinstance(w, str):          # short own label
                        t = QtWidgets.QLabel(w)
                        t._editor_own = True
                        if first is not None:      # second column: equally wide
                            t.setMinimumWidth(t.fontMetrics().horizontalAdvance(_tr("Right:")) + 8)
                        hb.addWidget(t)
                        is_open.append(t)
                        continue
                    if isinstance(w, _Info):        # note as a tooltip on the field before it
                        w.setParent(row)
                        w.hide()
                        if last is not None:
                            w.on(last)
                        continue
                    text = None
                    if isinstance(w, tuple):
                        w, text = w
                    self._borrow.borrow(w, text)
                    visible = not _hidden(w)
                    hb.addWidget(w)
                    w.setVisible(visible)
                    for t in is_open:
                        t.setVisible(visible)
                        _Follows(t, w)
                    is_open = []
                    first = first or w
                    last = w
                hb.addStretch(1)
                form.addRow(lbl, row)
                if getattr(lbl, "_editor_own", False) and first is not None:
                    lbl.setHidden(_hidden(first))
                    _Follows(lbl, first)
                continue
            self._borrow.borrow(field)
            # own labels are "hidden" before the first show(); only borrowed ones
            # keep their state from the tab
            own = getattr(lbl, "_editor_own", False)
            hidden_l, hidden_f = _hidden(lbl), _hidden(field)
            form.addRow(lbl, field)
            lbl.setHidden(hidden_f if own else hidden_l)
            field.setHidden(hidden_f)
            if own:
                _Follows(lbl, field)
        if heads:
            # Labels of all sections equally wide (one column)
            width = max((l.sizeHint().width() for l in labels
                          if isinstance(l, QtWidgets.QLabel)), default=0)
            # first column of own tables (drawers, depths) just as wide: their
            # fields stand below the others (D372)
            hs = outer.horizontalSpacing()
            if hs < 0:
                hs = outer.parentWidget().style().pixelMetric(
                    QtWidgets.QStyle.PM_LayoutHorizontalSpacing)
            names = [l for l in outer.parentWidget().findChildren(QtWidgets.QLabel)
                     if getattr(l, "_name_column", None) is not None]
            import compartment_page as _FS
            tables = outer.parentWidget().findChildren(_FS.DepthRows) \
                + outer.parentWidget().findChildren(_FS.DrawerRows)
            if names or tables:
                # as wide as the longest name there can be, even while the table is
                # still hidden: otherwise everything shifts when "SK 1:" becomes
                # "SK 1 (unten):" (user 2026-11-27)
                sp0 = max([6] + [max(l._name_column, 0) for l in names])
                font = next((l for l in labels if isinstance(l, QtWidgets.QLabel)), None)
                fm = (font or outer.parentWidget()).fontMetrics()
                longest = fm.horizontalAdvance(_tr("Drawer 6 (bottom):")) + 4
                width = max([width, longest - hs + sp0]
                             + [l.sizeHint().width() - hs + max(l._name_column, 0) for l in names])
            for l in labels:
                if isinstance(l, QtWidgets.QLabel):
                    l.setMinimumWidth(width)
            for l in names:
                l.setFixedWidth(max(1, width + hs - max(l._name_column, 0)))
            for k in heads:            # folded: what is set
                if not k.is_open():
                    k._show(False)
        # never squash in height: if the page is taller than the room, the task
        # panel scrolls (user 2026-11-28: from two drawers on the buttons got
        # flatter, back and forth on every change)
        _height_fixed(outer.parentWidget())

    # ── Model and inputs ──────────────────────────────────────────────

    def input_(self, prop):
        """The editor's input for a property, or (prop, path) for a JSON
        entry (for checks and tools); the newest, a closed page is only
        deleted later."""
        if isinstance(prop, tuple):
            return self.binder._entries[(prop[0], tuple(prop[1]))][-1]
        return self.binder._inputs[prop][-1][0]

    # values the interior tree and the inner sizes depend on
    _INNER_PROPS = {"Width", "Height", "Depth", "LippingThickness", "BackPanelThickness", "BackPanelConstruction",
                    "BackPanelInset", "LeftSideKind", "LeftSideThickness", "RightSideKind",
                    "RightSideThickness", "DoorPosition", "DoorThickness", "DoorSetbackInset",
                    "DrawerClearanceBehindDoor", "DrawerSideThickness", "DrawerGapBottom",
                    "DrawerGap"}

    def _changed(self, props):
        """A user edit changed props (with the rules' cascade): inner sizes,
        visibility and the follow button follow; the timer writes."""
        if props & self._INNER_PROPS or any(p.startswith(("Top", "Bottom")) for p in props):
            self._inner_state()
        self._follow_state()
        self._height_state()
        self._states()

    def _inner_state(self):
        """Inner width, height and depth under the sizes (computed), and
        the same values for the interior tree."""
        values = self.panels.context()
        for lbl, v in zip(getattr(self, "_lbl_inner", []), values):
            color = "#cc0000" if v <= 0 else "#006600"
            lbl.setText(f'<span style="color:{color}; font-weight:bold;">{v} mm</span>')

    def _rule(self, state):
        """state() sets visibility/enabled state of bound inputs from the model:
        now and after every change (until their page is closed)."""
        self._rules.append(state)
        _first_run(state)

    def _states(self):
        for state in list(self._rules):
            try:
                state()
            except RuntimeError:            # their page is closed
                self._rules.remove(state)

    def _thickness_info(self, prop):
        """Invisible source for _Info: does the part thickness follow the general
        board thickness?"""
        import model as _model
        source = QtWidgets.QLabel()

        def state():
            hand = json.loads(self.model.get(_model.HAND_SET) or "[]")
            source.setToolTip(_tr("Own thickness. With ↺ couple it to the general board thickness again.")
                              if prop in hand else _tr("Follows the general board thickness."))
        self._rule(state)
        return source

    def _model_new(self):
        """After writing: the model reads the cabinet anew (the build can set
        values, e.g. the height from the ceiling)."""
        self._decors = None                  # decors of the new parts list
        QtCore.QTimer.singleShot(150, self._wall_note)      # the row has moved by then
        self.model.load()
        self.binder.refresh()
        self._inner_state()
        self._follow_state()
        self._height_state()
        self._states()

    def _parts_follow(self):
        """↺: all part thicknesses follow the board thickness again."""
        props = self.model.parts_follow_again()
        self.binder.refresh(props)
        self._changed(props)

    def _follow_state(self):
        import model as _model
        btn = getattr(self, "_btn_follow", None)
        if btn is not None:
            btn.setEnabled(self.model.get(_model.HAND_SET) not in ("", "[]"))

    def _hang_rows(self, g, bd, row):
        """Hang height of a wall cabinet on a standing one (R2 point 1, user
        2026-12-14): the choice of the attach dialog stays editable. Above:
        underside above the floor or gap above the neighbour; beside:
        underside above the floor or top edges level, plus. "Moved to the
        front" next to it, grey at a corner (the corner decides, point 3 a)."""
        import cabinet_run as KF
        ref = getattr(self.obj, "AttachedTo", None)
        if ref is None:
            return
        above = getattr(self.obj, "AttachSide", "") == "same"
        # short texts side by side (user 2026-12-14), the full meaning as tooltip
        rel_text = (_tr("Above „{0}“") if above else _tr("Level with „{0}“")).format(ref.Label)
        lbl = QtWidgets.QLabel(_tr("Hang height"))
        mode = compartment_page.Choice((("absolute", _tr("From the floor")), ("relative", rel_text)),
                                       self._hang_mode, name="hang_mode")
        mode.buttons["absolute"].setToolTip(_tr("Underside above the floor"))
        mode.buttons["relative"].setToolTip(
            (_tr("Gap above „{0}“") if above else _tr("Top edge level with „{0}“, plus")).format(ref.Label))
        bd.custom("AttachZMode", mode, mode.set_)
        sb_z = bd.length("AttachZOffset", -3000, 5000, decimals=1)
        sb_z.setObjectName("hang_offset")
        lbl_front = QtWidgets.QLabel(_tr("Moved to the front"))
        sb_front = bd.length("AttachYOffset", -1000, 1000, decimals=1, sign=-1)
        sb_front.setObjectName("hang_front")
        g.addWidget(lbl, row, 0)
        g.addWidget(mode, row, 1, 1, 4)
        g.addWidget(sb_z, row + 1, 1)
        g.addWidget(lbl_front, row + 2, 0)
        g.addWidget(sb_front, row + 2, 1)

        def state():
            on = self.model.get("AttachMounting") == "wall" and \
                getattr(ref, "AttachMounting", "floor") == "floor"
            for w in (lbl, mode, sb_z, lbl_front, sb_front):
                w.setVisible(on)
            if not on:
                return
            kitchen = bool(self.model.get("KitchenFollows"))
            mode.setEnabled(not kitchen)
            sb_z.setEnabled(not kitchen)
            tip = _tr("Comes from the kitchen. Switch off „Height from the kitchen“ to set it here.") \
                if kitchen else ""
            mode.setToolTip(tip)
            sb_z.setToolTip(tip)
            corner = False
            if not above:
                try:
                    corner = bool(KF._corner_data(self.obj, ref, self.obj.AttachSide)[0])
                except Exception:
                    corner = False
            sb_front.setEnabled(not corner)
            sb_front.setToolTip(_tr("At a corner the corner decides the position.") if corner
                                else _tr("From the back panel of the neighbour."))
        self._rule(state)

    def _hang_mode(self, key):
        """Another way to give the hang height: the offset is converted so
        the cabinet stays where it hangs now."""
        import cabinet_run as KF
        ref = getattr(self.obj, "AttachedTo", None)
        if ref is None or key == self.model.get("AttachZMode"):
            return
        z = float(self.obj.Placement.Base.z)
        if key == "absolute":
            offset = z
        else:
            top = float(ref.Placement.Base.z) + KF._cabinet_total_height(ref)
            offset = z - top if getattr(self.obj, "AttachSide", "") == "same" \
                else z + KF._cabinet_total_height(self.obj) - top
        self.binder.user("AttachZMode", key)
        self.binder.user("AttachZOffset", round(offset, 1))
        self.binder.refresh({"AttachZMode", "AttachZOffset", "KitchenFollows"})

    def _height_state(self):
        """If the cabinet follows the ceiling, the height comes from the ceiling
        (field locked, as in the old form's roof slope state)."""
        sb = getattr(self, "_sb_height", None)
        if sb is None:
            return
        follows = bool(self.model.get("FollowsRoofSlope")) and self.model.ctx.slope_in_room()
        kitchen = {} if follows else self._kitchen_state()
        sb.setEnabled(not follows and "Height" not in kitchen)
        tip = ""
        if "Height" in kitchen:
            tip = _tr("Comes from the kitchen: {0} mm.").format(round(kitchen["Height"], 1))
        if follows:
            import roof_slope
            import room
            height = roof_slope.expected_height(self.obj, room.read(self.doc)) \
                if self.obj.FollowsRoofSlope else None
            tip = (_tr("Comes from the ceiling: {0} mm.").format(round(height)) if height is not None
                   else _tr("Comes from the ceiling of the room."))
        sb.setToolTip(tip)

    def _kitchen_state(self):
        """Kitchen row (point 4): Unterschrank/Hochschrank only for a standing
        cabinet, the line it follows as text. Returns model.kitchen_targets."""
        import model as _model
        lbl = getattr(self, "_lbl_kitchen", None)
        if lbl is None:
            return {}
        values = {p: self.model.get(p) for p in (
            "KitchenFollows", "KitchenKind", "WorktopHeight", "KitchenTopEdge", "KitchenWallGap",
            "KitchenWallMode", "PlinthKind", "PlinthHeight", "FootHeight", "Worktop",
            "WorktopThickness", "AttachMounting")}
        kind = _model.kitchen_kind(values)
        at = bool(values["KitchenFollows"])
        self._kitchen_kind.setVisible(at and kind != "wall")
        ah = float(values["WorktopHeight"])
        both = values["KitchenWallMode"] == _model.HANG_BOTH
        with_ah = kind in ("under", "wall")
        with_ok = kind == "high" or (kind == "wall" and both)
        for w in (self._lbl_ah, self._sb_ah):
            w.setVisible(at and with_ah)
        for w in (self._lbl_ok, self._sb_ok):
            w.setVisible(at and with_ok)
        ceiling = self.model.ctx.slope_in_room() and bool(self.model.get("FollowsRoofSlope"))
        text = "" if not at else (_tr("„Up to the ceiling“ wins: the height comes from the ceiling.")
                                  if ceiling else self._kitchen_calculation(values, kind))
        lbl.setText(text)
        lbl.setVisible(bool(text))
        if ceiling:
            return {}
        return _model.kitchen_targets(values)

    @staticmethod
    def _kitchen_calculation(values, kind):
        """The kitchen calculation as text: every mm that is taken off or
        added, and a warning when room is left for a worktop that isn't
        drawn (D570 a)."""
        import model as _model
        mm = lambda v: f"{float(v):g}"
        ah, ok = float(values["WorktopHeight"]), float(values["KitchenTopEdge"])
        plinth = _model.plinth_height(values)
        with_board = bool(values["Worktop"])
        thickness = float(values["WorktopThickness"] or 0)
        deduction = []
        if plinth:
            deduction.append(_tr("Plinth {0}").format(mm(plinth)))
        if kind == "under" or with_board:
            deduction.append(_tr("Worktop {0}").format(mm(thickness)) if with_board
                         else _tr("Room for the worktop {0}").format(mm(thickness)))
        target = _model.kitchen_targets(values)
        h = target.get("Height")
        row_list = []
        if kind == "wall":
            bottom = ah + float(values["KitchenWallGap"])
            row_list.append(_tr("Bottom edge {0} = worktop height {1} + distance {2}").format(
                mm(bottom), mm(ah), mm(values["KitchenWallGap"])))
            if h is not None:
                row_list.append(_tr("Cabinet {0} = top edge {1} − bottom edge {2}").format(
                    mm(h), mm(ok), mm(bottom)) + "".join(" − " + a for a in deduction))
        elif h is not None:
            basis = (_tr("Top edge {0}").format(mm(ok)) if kind == "high"
                     else _tr("Worktop height {0}").format(mm(ah)))
            row_list.append(_tr("Cabinet {0} = {1}").format(mm(h), basis)
                          + "".join(" − " + a for a in deduction))
        else:
            row_list.append(_tr("The height does not fit. Check the plinth and the worktop."))
        text = "<br>".join(row_list)
        if kind == "under" and not with_board:
            text += '<br><span style="color:#b26a00;">' + _tr(
                "The worktop is not drawn. {0} mm stay free for it.").format(
                mm(thickness)) + "</span>"
        return text

    # ── Live-Aktualisierung (D19) ─────────────────────────────────────────

    def _state(self):
        """What is unsaved (the panels hand theirs to the model first)."""
        self.panels.to_model()
        return tuple(sorted((p, repr(v)) for p, v in self.model.changed().items()))

    def _tick(self):
        if self.builds:       # FreeCAD processes events during the rebuild; never build nested
            return
        # Task panel closed from outside (e.g. file closed while the editor was
        # open): stop the tick instead of failing on every tick
        try:
            away = self.form is None or self.form.findChildren is None
        except RuntimeError:
            away = True
        if away or getattr(self, "_to", False):
            self._timer.stop()
            return
        if self.gone():
            # its cabinet went another way than Delete (e.g. undo)
            self.close_deleted()
            return
        now = self._state()
        if now != self._last:
            self._last = now
            self._quiet_since = 0
            return
        self._quiet_since += _TICK_MS
        if now != self._written and self._quiet_since >= PAUSE_MS:
            self.update()

    def update(self):
        """Write what changed and rebuild (without asking)."""
        self.panels.to_model()
        self.builds = True
        self._timer.stop()
        try:
            import model as _model
            _model.spread_kitchen(self.obj, self.model.write())
            self.doc.recompute()
            self._model_new()
            self._verb_new_load()
            self._notes_show()
            # rows and drawings that show built values (hinges per door, point 3)
            self._bands_cache = None
            for cb in list(getattr(self, "_to_build", [])):
                cb()
            try:
                if self._tab.is_open():
                    self._tab.view.face.update()
            except (AttributeError, RuntimeError):
                pass
        except Exception as e:
            FreeCAD.Console.PrintError(_tr("[CabinetEditor] {0}").format(e) + "\n")
        finally:
            # what the cabinet normalised itself is no new edit
            self._written = self._state()
            self._last = self._written
            self.builds = False
            self._timer.start()

    def _before_direct(self):
        """Before a change written straight to the cabinet group (worktop):
        write the user's pending edits first."""
        if self._state() != self._written:
            self.update()

    def _thickness_ask(self):
        """On OK: only when the general thickness changed in this session and
        parts set by hand still differ, ask whether they follow too."""
        import model as _model
        parts = self.model.thickness_question()
        if not parts:
            return
        names = {"LeftSideThickness": _tr("Left side"), "RightSideThickness": _tr("Right side"),
                 "TopThickness": _tr("Top panel"), "BottomThickness": _tr("Bottom panel")}
        value = self.model.get("CabinetThickness")
        r = QtWidgets.QMessageBox.question(
            self.form, _tr("Take over board thickness"),
            _tr("These parts have a different board thickness:\n{parts}\n\nShould they be set to {value} mm "
                "too?"
                ).format(
                    parts=", ".join(names[p] for p in parts if p in _model.PART_THICKNESS),
                    value=int(value) if float(value).is_integer() else value),
            QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No, QtWidgets.QMessageBox.No)
        if r == QtWidgets.QMessageBox.Yes:
            self.model.parts_follow_again()

    def _verb_new_load(self):
        """Refill the open connector drawing after the rebuild, the selected joint
        stays selected (user 2026-11-11: dimensions changed, the drawing stayed
        as before)."""
        if not self._verb_tab.is_open():
            return
        vw = self.panels.connectors
        sel = vw._sel
        self.panels.connectors_reload()
        if sel is not None and any(j["joint_id"] == sel for j in vw._joints):
            vw._select(sel)

    # ── Aufgabenbereich ───────────────────────────────────────────────────

    def getStandardButtons(self):
        # none: OK / Cancel sit at the bottom of the page (D146)
        buttons = QtWidgets.QDialogButtonBox.NoButton
        return int(getattr(buttons, "value", buttons))   # PySide6: Enum-Flag

    def _switch(self, other, obj_name, sub):
        """Click on another cabinet (D463): close this one like OK, then open the
        other one's editor on the clicked part."""
        if getattr(self, "_to", False) or getattr(self, "_closing", False):
            return
        try:
            other.Name
        except Exception:
            return
        self.accept()

        def on():
            ed = open_(other)
            if ed is None:
                return

            def part():
                if getattr(ed, "_to", False):
                    return
                # select again: the editor follows the selection (and the part lights up
                # in 3D), saving before clears it
                try:
                    FreeCADGui.Selection.clearSelection()
                    FreeCADGui.Selection.addSelection(other.Document.Name, obj_name, sub or "")
                except Exception:
                    pass
                ed.show_part(ed._selection._part(obj_name, sub))
            # after the new editor's own build
            ed._to_switch = part
            QtCore.QTimer.singleShot(0, part)
        QtCore.QTimer.singleShot(0, on)

    def _roles_adjust(self):
        """Make the own scroll area as high as the visible task panel (which then
        no longer scrolls itself); on every size change."""
        if getattr(self, "_to", False):
            return
        try:
            if self._outer_roles is None:
                w = self.form.parentWidget()
                while w is not None and not isinstance(w, QtWidgets.QScrollArea):
                    w = w.parentWidget()
                if w is None:
                    return
                self._outer_roles = w
                w.viewport().installEventFilter(self._size_filter)
            vp = self._outer_roles.viewport()
            top = self._roles.mapTo(vp, QtCore.QPoint(0, 0)).y() + self._outer_roles.verticalScrollBar().value()
            if self._memo_width != self.form.width():
                self._notes_show()              # shortened to the width of now
            bottom = (self._memo.height() + 12) if self._memo.isVisible() else 12
            self._roles.setFixedHeight(max(300, vp.height() - top - bottom))
        except RuntimeError:
            pass

    def accept(self):
        return self._once(self._accept)

    def reject(self):
        return self._once(self._reject)

    def _once(self, end):
        """OK / Cancel only once: the rebuild inside handles events, and a second
        click waiting there (cabinet and group are selected one after the other)
        closed the editor in the middle of the first OK (2026-12-15)."""
        if getattr(self, "_to", False) or getattr(self, "_closing", False):
            return True                     # already closed (e.g. button and Esc)
        self._closing = True
        try:
            return end()
        finally:
            self._closing = False           # after an error it can be tried again

    def _accept(self):
        self._timer.stop()
        self.panels.to_model()
        self._thickness_ask()
        import model as _model
        _model.spread_kitchen(self.obj, self.model.write())
        self.doc.recompute()
        import scribe
        scribe.edit_end(self.obj, self._at_name)
        self.doc.commitTransaction()
        self._close()
        if self.new:
            # new cabinet: view to the finished size (user 2026-11-17: taller than
            # the screen, nothing zoomed). Only after closing, then the 3D view is
            # in front again.
            import view3d
            QtCore.QTimer.singleShot(0, view3d.fit)
        return True

    def _reject(self):
        self._timer.stop()
        self.doc.abortTransaction()
        import scribe
        scribe.edit_end(self.obj, self._at_name)
        self.doc.recompute()
        self._close()
        return True

    def gone(self):
        """Is the cabinet no longer in the file?"""
        try:
            return not self.obj.Name or self.doc.getObject(self.obj.Name) is not self.obj
        except (ReferenceError, RuntimeError):
            return True

    def close_deleted(self):
        """The cabinet is being deleted or already gone: only close, write
        nothing and leave the running undo step alone (user 2026-12-15: the
        editor stayed open for it, every click ended in an error)."""
        if getattr(self, "_to", False):
            return
        self._timer.stop()
        import scribe
        try:
            scribe.edit_end(self.obj, self._at_name)
        except Exception:                 # already gone: nothing to show again
            pass
        self._close()

    def _close(self):
        self._to = True
        # the cabinet folds shut in the tree again (user 2026-12-14, c)
        import tree_fold
        try:
            if self.obj.Name:             # None: deleted or undone
                tree_fold.fold_later(self.doc, self.obj.Name)
        except Exception:                 # a new cabinet that was cancelled is gone
            pass
        FreeCADGui.Selection.removeObserver(self._selection)
        self._depth.resolve()
        self.show_part(None)
        self._verb_panel_back()
        self._verb_tab.close()
        self._from_tab.close()
        self._tab.close()
        try:
            self.panels.interior.selection_changed.disconnect(self._ia_selection)
        except (RuntimeError, TypeError):
            pass
        try:
            self.panels.connectors.selection_changed.disconnect(self._verb_selection)
        except (RuntimeError, TypeError):
            pass
        FreeCADGui.Control.closeDialog()
        self.panels.close()


_IS_OPEN = None     # last opened editor (FreeCAD does not hand it out)


def room_changed():
    """After a room change: wall and "Bis zur Decke" rows of the open
    editor anew."""
    ed = open_editor()
    if ed is not None:
        try:
            ed.room_new()
        except RuntimeError:          # its widgets are gone already
            pass


def open_editor():
    """The open editor in the task panel, or None."""
    ed = _IS_OPEN
    if ed is None or getattr(ed, "_to", False) or not FreeCADGui.Control.activeDialog():
        return None
    return ed


def close_for(obj):
    """obj is being deleted (cabinet_delete.on_delete): its editor goes first."""
    ed = open_editor()
    if ed is not None and ed.obj is obj:
        ed.close_deleted()


def open_(obj, new=False):
    """Open the editor for obj. If a task panel is already running, it is
    only brought to the front (FreeCAD allows only one). new: see CabinetEditor."""
    if FreeCADGui.Control.activeDialog():
        FreeCADGui.Control.showTaskView()
        return None
    global _IS_OPEN
    import scribe
    scribe.EDITED.add(obj.Name)
    ed = CabinetEditor(obj, new=new)
    FreeCADGui.Control.showDialog(ed)
    QtCore.QTimer.singleShot(0, ed._roles_adjust)
    _IS_OPEN = ed
    return ed
