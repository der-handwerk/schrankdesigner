"""
interior_dialog.py - graphical interior widget (2D front view).
"""

import json
import choices

try:
    from PySide2 import QtWidgets, QtCore, QtGui
except ImportError:
    from PySide6 import QtWidgets, QtCore, QtGui

import edge_band
import edge_band_field
import divider
import settings as ES
from actro_calc import (ACTRO_NO, series_for_nl, drawer_location,
                       nl_max_location, fitting_nl_location)
import i18n

_tr = i18n.translator("interior_dialog")

_DOOR_TYPES = choices.DOORS

# Fronts that can be stacked vertically (count/height rows,
# see _sync_sk_widgets/_rebuild_sk_rows); door types NEW since 2026-09-28
# (user request: 2+ doors in one compartment stackable without a divider
# board, one gap model, see interior_builder._front_z/_build_fronts_node).
# Box height/Actro hardware stay drawer-specific, see there.
_STACKABLE = _DOOR_TYPES + choices.DRAWERS

_TYP_LABEL = {
    "ZS": _tr("Partition"),
    "ZB": _tr("Divider board"),
}

_FRONT_TYPES = [""] + list(choices.FRONT_KIND)      # "" = open

# Hole pattern of adjustable shelves: combo index <-> stored value.
# 0 = 1 hole set · 1/2/3 = ±N grid · "full" = full row.
_HOLE_PATTERN_VALUES = [0, 1, 2, 3, "full"]


def _hole_pattern_from_idx(i):
    return _HOLE_PATTERN_VALUES[i] if 0 <= i < len(_HOLE_PATTERN_VALUES) else 2


def _hole_pattern_to_idx(v):
    if isinstance(v, str) and v.strip().lower() in ("full", "full", "row"):
        return 4
    try:
        n = max(0, int(v))
    except (TypeError, ValueError):
        return 2
    return n if n <= 3 else 4

_FRONT_SHORT = {
    "door_left":    "TL",
    "door_right":   "TR",
    "door_pair":      "2T",
    "drawer": "SK",
    "inner_drawer":  "SKe",
}

_FRONT_COLOR = {
    "door_left":    QtGui.QColor(120, 160, 210, 130),
    "door_right":   QtGui.QColor(120, 160, 210, 130),
    "door_pair":      QtGui.QColor( 80, 120, 190, 130),
    "drawer": QtGui.QColor(130, 195, 130, 130),
    "inner_drawer":  QtGui.QColor(200, 185, 110, 130),
}

# Front colours of the drawing (H): door blue, drawer cool slate grey
_DOOR_FILL = QtGui.QColor(185, 207, 230, 150)
_DOOR_MARGIN = QtGui.QColor(47, 95, 149)
_SK_FILL = QtGui.QColor(196, 211, 218, 170)
_SK_MARGIN = QtGui.QColor(62, 92, 108)


def _butt_joints(node, front, sk_n, bounds):
    """z of the joints between stacked fronts (drawers, doors above each other)."""
    if not (node and sk_n > 1 and front in _STACKABLE):
        return []
    total_h = bounds["z1"] - bounds["z0"]
    actual = list(reversed(_compute_sk_heights(sk_n, node.get("drawer_heights") or [], total_h)))
    z, out = bounds["z0"], []
    for i in range(sk_n - 1):
        z += actual[i]
        out.append(z)
    return out


_FRONT_MARGIN = {
    "door_left":    QtGui.QColor( 60, 100, 170),
    "door_right":   QtGui.QColor( 60, 100, 170),
    "door_pair":      QtGui.QColor( 40,  80, 150),
    "drawer": QtGui.QColor( 60, 140,  60),
    "inner_drawer":  QtGui.QColor(150, 130,  40),
}


def _adjusted_note(input_):
    """Small italic note below a field whose input does not fit right now
    (cabinet smaller, D109): the field shows the value in use."""
    lbl = QtWidgets.QLabel(_tr("adjusted, entered {0} mm").format(int(round(float(input_)))))
    lbl.setObjectName("adjusted_note")
    lbl.setStyleSheet("font-style: italic; font-size: 8pt;")
    lbl.setEnabled(False)
    lbl._editor_own = True
    return lbl


def _compute_sk_heights(n, heights_raw, total_h, gap=0.0):
    """Computes the actual heights of the drawer units (0 = remainder;
    if it no longer fits, pushed to the edge, see divider.heights_resolve;
    gap: between the fronts, for fractions)."""
    return divider.heights_resolve(n, heights_raw, total_h, gap)


# ── Edge band per named edge ─────────────────────────────────────────────────

# Display labels per divider type. The canonical keys stay front/back/top/
# bottom (see edge_band.py); for ZB top/bottom stand for the end grain
# edges left/right.
_EDGES_LABELS = {
    "ZS": (_tr("Front"), _tr("Back"), _tr("Top"), _tr("Bottom")),
    "ZB": (_tr("Front"), _tr("Back"), _tr("Left"), _tr("Right")),
    "FB": (_tr("Front"), _tr("Back"), _tr("Left"), _tr("Right")),
}


def _edges_start_values(data, lip=None):
    """Edge dict for the dialog: from an existing node (new ``edges`` OR the
    old field ``lipping``) via edge_band.from_node, otherwise (for a brand
    new divider/shelf) like every cabinet part: front edge = lipping of the
    cabinet (`lip`, without a value the global lipping), back/top/bottom
    from the global settings (edge_band.<edge>.*).

    The front edge used to come from its own setting edge_band.front.*:
    two global values for the same edge; saving the settings once wrote it
    as "no band" and new shelves came without a front edge (user 2026-11-08)."""
    if data.get("edges") or data.get("lipping"):
        return edge_band.from_node(data)
    if lip is None:
        lip = ES.get("material.lipping_thickness")
    return edge_band.from_dict(edge_band.default_values(
        lip, edge_band.default_read(ES.get)))


_MODES = (_tr("Default"), _tr("Own"), _tr("None"))   # 0/1/2 (D12)


def _kind_decor(e):
    return {"kind": str(e.get("kind") or ""), "decor": str(e.get("decor") or "")}


def _edges_new():
    """Edges of a new divider/shelf: all follow the default (front the lipping
    of the cabinet, the rest the edge band setting), also later."""
    return {n: {"mode": edge_band.DEFAULT} for n in edge_band.EDGES_NAMES}


def _edges_raw(data, lip=None):
    """Edges of a node for the dialog, with mode: stored edges as they are,
    the old field lipping resolved (= own), otherwise new (default)."""
    if isinstance(data.get("edges"), dict):
        return data["edges"]
    if data.get("lipping"):
        return edge_band.from_node(data)
    return _edges_new()


class _EdgeBlock(QtWidgets.QWidget):
    """Four rows, one per named edge: mode (default / own / none)
    + thickness + material. With default the inherited values stand greyed
    out next to it (front = lipping of the cabinet, the rest = edge band
    setting), with none the value stays as a parked suggestion."""

    def __init__(self, typ="ZS", parent=None, lip=None):
        super().__init__(parent)
        self._labels = _EDGES_LABELS.get(typ, _EDGES_LABELS["ZS"])
        self._default = edge_band.default_global(lip=lip)
        self._rows = {}
        self._own = {}   # last own value per edge (when switching back)
        grid = QtWidgets.QGridLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(6)
        grid.setVerticalSpacing(2)
        grid.addWidget(QtWidgets.QLabel(_tr("Thickness")), 0, 2)
        grid.addWidget(QtWidgets.QLabel("Material"), 0, 3)
        for r, name in enumerate(edge_band.EDGES_NAMES, start=1):
            co = QtWidgets.QComboBox()
            co.addItems([_tr(m) for m in _MODES])
            co.setToolTip(_tr("Default: as in the cabinet and in the settings, follows changes"))
            sp = _edge_spin(2.0)
            sp.setSpecialValueText(_tr("none", "thickness"))
            ed = edge_band_field.EdgeMaterial()
            co.currentIndexChanged.connect(lambda i, n=name: self._mode_changed(n, i))
            grid.addWidget(QtWidgets.QLabel(self._labels[r - 1]), r, 0)
            grid.addWidget(co, r, 1)
            grid.addWidget(sp, r, 2)
            grid.addWidget(ed, r, 3)
            self._rows[name] = (co, sp, ed)
            self._own[name] = (2.0, {})
            self._mode_changed(name, 0)

    def _mode_changed(self, name, i):
        co, sp, ed = self._rows[name]
        if i == 0:      # default: show the inherited value greyed out
            v = self._default.get(name) or {}
            sp.setValue(v.get("thickness", 0.0))
            ed.set_from(v)
        elif i == 1:    # own: put the last own value back
            d, m = self._own[name]
            sp.setValue(d if d > 0 else 2.0)
            ed.set_from(m)
        sp.setEnabled(i == 1)
        ed.setEnabled(i == 1)

    def set_edges(self, edges):
        edges = edges or {}
        for name, (co, sp, ed) in self._rows.items():
            e = edges.get(name) or {}
            thickness = float(e.get("thickness") or 0.0)
            if edge_band.is_default(e):
                idx = 0
            elif e.get("active", thickness > 0) and thickness > 0:
                idx = 1
                self._own[name] = (thickness, _kind_decor(e))
            else:
                idx = 2
                if thickness > 0:
                    self._own[name] = (thickness, _kind_decor(e))
            co.blockSignals(True)
            co.setCurrentIndex(idx)
            co.blockSignals(False)
            self._mode_changed(name, idx)
            if idx == 2:
                d, m = self._own[name]
                sp.setValue(d)
                ed.set_from(m)

    def get_edges(self):
        """Per edge: default -> {"mode": "default"} plus the value that applies
        now (display only), own -> value, none -> active False."""
        out = {}
        for name, (co, sp, ed) in self._rows.items():
            i = co.currentIndex()
            if i == 0:
                v = self._default.get(name) or {}
                d = v.get("thickness", 0.0)
                out[name] = {"mode": edge_band.DEFAULT, "active": d > 0, "thickness": d,
                             "kind": v.get("kind", ""), "decor": v.get("decor", "")}
            elif i == 1:
                out[name] = dict(ed.value(), active=True, thickness=float(sp.value()))
            else:
                out[name] = dict(ed.value(), active=False, thickness=0.0)
        return out


class _EdgeDialog(QtWidgets.QDialog):
    """Small OK/Cancel dialog around an _EdgeBlock, for the shelf rows that
    have no form of their own."""

    def __init__(self, typ, edges, parent=None, lip=None):
        super().__init__(parent)
        self.setWindowTitle(_tr("Edge band shelf"))
        lay = QtWidgets.QVBoxLayout(self)
        self._block = _EdgeBlock(typ, self, lip=lip)
        self._block.set_edges(edges)
        lay.addWidget(self._block)
        bb = QtWidgets.QDialogButtonBox(
            QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def get_edges(self):
        return self._block.get_edges()


# ── Divider mini dialog ───────────────────────────────────────────────────────

class _DividerDialog(QtWidgets.QDialog):

    def __init__(self, typ, parent=None, data=None, max_space=9999, lip=None):
        super().__init__(parent)
        self._typ       = typ
        self._max_space = max_space
        self.setWindowTitle(_TYP_LABEL[typ])
        data = data or {}

        f = QtWidgets.QFormLayout(self)

        self._lbl_info = QtWidgets.QLabel()
        self._lbl_info.setStyleSheet("color:#555; font-style:italic;")
        f.addRow(self._lbl_info)

        if typ == "ZS":
            lbl_a, lbl_b = _tr("Clear width left (mm):"), _tr("Clear width right (mm):")
        else:
            lbl_a, lbl_b = _tr("Clear height bottom (mm):"), _tr("Clear height top (mm):")

        self._rb_a = QtWidgets.QRadioButton(lbl_a)
        self._rb_b = QtWidgets.QRadioButton(lbl_b)
        initial_thickness = int(data.get("thickness", 19))
        max_lw        = max(1, max_space - initial_thickness)
        default_val   = int(data.get("lw_a") or data.get("lw_b") or min(300, max_lw // 2))
        default_val   = min(default_val, max_lw)
        use_b = data.get("lw_a") is None and data.get("lw_b") is not None
        (self._rb_b if use_b else self._rb_a).setChecked(True)

        self._sb_lw = _mm_spin(1, max_lw, default_val)

        row_from = QtWidgets.QHBoxLayout()
        row_from.addWidget(self._rb_a)
        row_from.addWidget(self._rb_b)
        f.addRow(row_from)
        f.addRow(_tr("Dimension:"), self._sb_lw)

        self._sb_thickness = _mm_spin(3, 100, initial_thickness)
        self._edges   = _EdgeBlock(typ, self, lip=lip)
        self._edges.set_edges(_edges_raw(data, lip))
        # empty (None) = setting "Setback" for divider boards/sides
        # (D205, user 2026-11-14); smallest value = "Vorgabe (x mm)"
        self._sb_rv    = _setback_spin(data.get("rv"), 0)
        self._sb_rh    = _setback_spin(data.get("rh"), 1)

        f.addRow(_tr("Thickness (mm):"),             self._sb_thickness)
        f.addRow(_tr("Edge band:"),             self._edges)
        f.addRow(_tr("Setback front (mm):"),  self._sb_rv)
        f.addRow(_tr("Setback back (mm):"), self._sb_rh)

        bb = QtWidgets.QDialogButtonBox(
            QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel
        )
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        f.addRow(bb)

        self._sb_thickness.valueChanged.connect(self._update_lw_max)
        self._sb_thickness.valueChanged.connect(self._update_info)
        self._sb_lw.valueChanged.connect(self._update_info)
        self._update_info()

    def _update_lw_max(self):
        new_max = max(1, self._max_space - self._sb_thickness.value())
        self._sb_lw.setMaximum(new_max)
        if self._sb_lw.value() > new_max:
            self._sb_lw.setValue(new_max)

    def _update_info(self):
        thickness  = self._sb_thickness.value()
        lw     = self._sb_lw.value()
        other  = self._max_space - thickness - lw
        max_lw = self._max_space - thickness
        self._lbl_info.setText(
            _tr("Available room: {0} mm  |  Max clear width: {1} mm  |  Other side: {2} mm").format(self._max_space, max_lw, other)
        )

    def get_data(self):
        lw = self._sb_lw.value()
        lw_a, lw_b = (lw, None) if self._rb_a.isChecked() else (None, lw)
        return {
            "type":    self._typ,
            "lw_a":   lw_a,
            "lw_b":   lw_b,
            "thickness":  self._sb_thickness.value(),
            "edges": self._edges.get_edges(),
            "rv":     None if self._sb_rv.value() < 0 else self._sb_rv.value(),
            "rh":     None if self._sb_rh.value() < 0 else self._sb_rh.value(),
        }


class _OverridableLineEdit(QtWidgets.QLineEdit):
    """Internal line edit for _OverridableSpinBox below; ALWAYS selects
    its whole text on focus/click."""
    def focusInEvent(self, event):
        super().focusInEvent(event)
        self.selectAll()

    def mousePressEvent(self, event):
        super().mousePressEvent(event)
        self.selectAll()


def built_label():
    """Column "built" next to a box height (D160, user 2026-11-12:
    show like the drawer tool what was entered and what is built)."""
    lbl = QtWidgets.QLabel()
    lbl.setObjectName("drawer_built")
    lbl.setMinimumWidth(52)
    return lbl


def built_set(lbl, input_, built, exact):
    """Show the built box height (label or text at the "exakt" tick box);
    if it differs from the input, coloured and with the reason in the tooltip."""
    # at the tick box without "mm" (the column is called "exakt, gebaut"), otherwise side width
    lbl.setText(f"{built:.0f}" if isinstance(lbl, QtWidgets.QCheckBox) else f"{built:.0f} mm")
    tick = _tr("Tick: height exactly as entered, the last finger is shortened.")
    if abs(built - input_) > 0.5:
        lbl.setStyleSheet("color: #aa5500;")
        reason = _tr("Entered {0:.0f} mm, built {1:.0f} mm: rounded down to whole finger joints.").format(
            input_, built)
    else:
        lbl.setStyleSheet("color: #666666;")
        reason = _tr("Built as entered, last finger shortened.") if exact else _tr(
            "Built as entered, the finger joints fit exactly.")
    lbl.setToolTip(reason + "\n" + tick)


def exact_box(at):
    """Tick box "Exact height" per drawer (D160/D161)."""
    cb = QtWidgets.QCheckBox()
    cb.setObjectName("drawer_exact")
    cb.setChecked(bool(at))
    cb.setToolTip(_tr("Box height exactly as entered, the last finger is shortened."))
    return cb


class _OverridableSpinBox(QtWidgets.QSpinBox):
    """QSpinBox that ALWAYS selects its whole text on focus, so a measured
    value can be typed straight over instead of deleting it by hand first
    (user feedback 2026-08-22, noticed on the box height fields).

    Two earlier attempts were NOT enough (verified live in FreeCAD by the
    user, not fixed even after a restart):
    1. An event filter with QTimer.singleShot(0, ...) on focusInEvent of
       the internal line edit: probably a race against the mouse click's
       own cursor positioning.
    2. focusInEvent/mousePressEvent overridden directly on THIS QSpinBox
       subclass: never took effect. A click in the text area hits the
       composite's internal QLineEdit child widget directly inside Qt, not
       the outer QSpinBox widget, whose event handlers for clicks in the
       text area are therefore never called (reproduced with
       QTest.mouseClick on the standalone widget before this version was
       written).

    Fix: put in our own QLineEdit (_OverridableLineEdit) via setLineEdit()
    and override THERE: that is the widget that really receives the click.
    Verified with QTest.mouseClick + keyClicks: a click selects the whole
    text, typing replaces instead of appending, also on repeated clicks on
    an already focused field."""
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.setLineEdit(_OverridableLineEdit(self))


# ── Internal drawing area ─────────────────────────────────────────────────────

class _Canvas(QtWidgets.QWidget):
    """Delegates paintEvent / mousePressEvent to the InteriorWidget owner."""

    def __init__(self, owner):
        super().__init__(owner)
        self._owner = owner
        self.setMinimumHeight(160)
        self.setSizePolicy(
            QtWidgets.QSizePolicy.Expanding,
            QtWidgets.QSizePolicy.Expanding,
        )
        self.setCursor(QtCore.Qt.CrossCursor)

    def paintEvent(self, event):
        p = QtGui.QPainter(self)
        try:
            # the owner may already be gone (front view when closing the editor,
            # user 2026-11-08): then only empty, the painter always ends
            if self._owner is not None:
                self._owner._paint(p, self.width(), self.height())
        except RuntimeError:
            self._owner = None
        finally:
            p.end()

    def mousePressEvent(self, event):
        if self._owner is None:
            return
        try:
            self._owner._mouse_press(event.x(), event.y(), self.width(), self.height())
        except RuntimeError:
            self._owner = None


# ── Main widget ───────────────────────────────────────────────────────────────

class InteriorWidget(QtWidgets.QWidget):
    """
    Graphical interior widget: 2D front view to scale.

    Interface identical to the earlier InnenausbauTreeWidget:
      load_json(str) / get_json() / set_inner_dims(w, h)

    Click on a compartment → compartment selected, + buttons active
    Click on a divider     → divider selected, edit/remove active
    Label scheme: columns A B C … (left→right), rows 1 2 3 … (bottom→top)
    """

    _M   = 20                                    # margin of the drawing area (px)
    _C_BG    = QtGui.QColor(250, 245, 235)
    _C_FRAME = QtGui.QColor( 50,  50,  50)
    _C_DIV   = QtGui.QColor(175, 135,  80)
    _C_DIVS  = QtGui.QColor(220, 110,  20)       # divider selected
    _C_LEAFS = QtGui.QColor(100, 160, 220,  90)  # compartment selected

    # Selection/state has changed (cabinet editor, front view E5)
    selection_changed = QtCore.Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.more_faces = []  # more drawing areas (front view)
        self._root       = {"divider": None}
        self._inner_w    = 500
        self._inner_h    = 500
        self._lip        = None     # lipping of the cabinet, see set_lipping
        self._sel        = None     # None | {"type": "leaf"/"divider", "path": [...], ...}
        self._dividers   = []       # cached draw data
        self._leaves     = []
        self._sec_fronts = []       # non-leaf nodes with a front (section has a door/drawer)
        self._bottom_lines = []      # adjustable shelves preview (one line style)
        self._gm_edges   = {}      # edge band of the 'even' shelves (one set)

        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)

        self._canvas = _Canvas(self)
        layout.addWidget(self._canvas, stretch=1)

        self._lbl_info = QtWidgets.QLabel(_tr("Click a compartment or add a divider directly"))
        self._lbl_info.setStyleSheet("color:#444; padding:2px 4px;")
        layout.addWidget(self._lbl_info)

        row1 = QtWidgets.QHBoxLayout()
        self._btn_zs = QtWidgets.QPushButton(_tr("+ Partition"))
        self._btn_zb = QtWidgets.QPushButton(_tr("+ Divider board"))
        for b in (self._btn_zs, self._btn_zb):
            row1.addWidget(b)
        layout.addLayout(row1)

        row2 = QtWidgets.QHBoxLayout()
        self._btn_edit = QtWidgets.QPushButton(_tr("Edit"))
        self._btn_del  = QtWidgets.QPushButton(_tr("Remove"))
        row2.addWidget(self._btn_edit)
        row2.addWidget(self._btn_del)
        row2.addStretch()
        layout.addLayout(row2)

        # ── Front type choice ─────────────────────────────────────────────────
        self._fp = QtWidgets.QWidget()
        fp_vbox  = QtWidgets.QVBoxLayout(self._fp)
        fp_vbox.setContentsMargins(0, 0, 0, 0)
        fp_vbox.setSpacing(2)

        fp_row1 = QtWidgets.QHBoxLayout()
        self._lbl_front   = QtWidgets.QLabel(_tr("Front compartment:"))
        self._combo_front = QtWidgets.QComboBox()
        for value in _FRONT_TYPES:
            self._combo_front.addItem(choices.label(choices.FRONT_KIND, value) if value else _tr("Open"), value)
        self._combo_front.currentIndexChanged.connect(
            lambda _i: self._on_front_changed(self._combo_front.currentData() or ""))
        fp_row1.addWidget(self._lbl_front)
        fp_row1.addWidget(self._combo_front)
        fp_row1.addStretch()
        fp_vbox.addLayout(fp_row1)

        # ── Adjustable shelves (formerly "Fachboden" + "Einlegeboden") ──────
        # 3 modes: none | even (N on the 32 mm hole row) | single
        # (list, each shelf its own height + hole pattern). The divider board
        # stays the separate fixed divider. Data model: node["shelves"] (see the
        # interior_builder header comment). Hung on layout (not fp_vbox), see
        # below; so it can also be shown for the root (plain cabinet without
        # dividers) while _fp stays hidden.
        self._fb_section_w = QtWidgets.QWidget()
        fb_vbox = QtWidgets.QVBoxLayout(self._fb_section_w)
        fb_vbox.setContentsMargins(0, 4, 0, 4)
        fb_vbox.setSpacing(2)

        mo_row = QtWidgets.QHBoxLayout()
        mo_row.addWidget(QtWidgets.QLabel(_tr("Adjustable shelves:")))
        self._bottom_mode = QtWidgets.QComboBox()
        self._bottom_mode.addItems(
            [_tr("none"), _tr("even (hole row)"), _tr("single (fixed height)")])
        self._bottom_mode.currentIndexChanged.connect(self._on_bottom_mode_changed)
        mo_row.addWidget(self._bottom_mode)
        mo_row.addStretch()
        fb_vbox.addLayout(mo_row)

        # even block
        self._gm_w = QtWidgets.QWidget()
        gm = QtWidgets.QFormLayout(self._gm_w)
        gm.setContentsMargins(16, 2, 0, 2)
        gm.setSpacing(2)
        self._bottom_count = QtWidgets.QSpinBox()
        self._bottom_count.setRange(1, 20)
        self._bottom_count.setValue(3)
        self._bottom_count.valueChanged.connect(self._on_bottom_gm_changed)
        self._bottom_hole_pattern = QtWidgets.QComboBox()
        self._bottom_hole_pattern.addItems(
            [_tr("1 hole set"), _tr("±1 grid"), _tr("±2 grid"), _tr("±3 grid"), _tr("full row")])
        self._bottom_hole_pattern.setCurrentIndex(2)
        self._bottom_hole_pattern.currentIndexChanged.connect(self._on_bottom_gm_changed)
        self._bottom_thickness = QtWidgets.QSpinBox()
        self._bottom_thickness.setRange(3, 100)
        self._bottom_thickness.setValue(19)
        self._bottom_thickness.setSuffix(" mm")
        self._bottom_thickness.valueChanged.connect(self._on_bottom_gm_changed)
        self._btn_gm_edges = QtWidgets.QPushButton(_tr("Edges…"))
        self._btn_gm_edges.clicked.connect(self._on_bottom_gm_edges)
        gm.addRow(_tr("Count:"), self._bottom_count)
        gm.addRow(_tr("Hole pattern:"), self._bottom_hole_pattern)
        gm.addRow(_tr("Thickness:"), self._bottom_thickness)
        gm.addRow(_tr("Edges:"), self._btn_gm_edges)
        fb_vbox.addWidget(self._gm_w)

        # single block (row list)
        self._ez_w = QtWidgets.QWidget()
        ez = QtWidgets.QVBoxLayout(self._ez_w)
        ez.setContentsMargins(16, 2, 0, 2)
        ez.setSpacing(2)
        self._fb_rows_w = QtWidgets.QWidget()
        self._fb_rows_l = QtWidgets.QVBoxLayout(self._fb_rows_w)
        self._fb_rows_l.setContentsMargins(0, 0, 0, 0)
        self._fb_rows_l.setSpacing(1)
        ez.addWidget(self._fb_rows_w)
        self._btn_fb_add = QtWidgets.QPushButton(_tr("+ Add shelf"))
        self._btn_fb_add.clicked.connect(self._on_bottom_add)
        ez.addWidget(self._btn_fb_add)
        fb_vbox.addWidget(self._ez_w)

        self._fb_section_w.setVisible(False)
        self._fb_row_items = []

        self._sk_n_row = QtWidgets.QWidget()
        fp_row2 = QtWidgets.QHBoxLayout(self._sk_n_row)
        fp_row2.setContentsMargins(16, 0, 0, 0)
        fp_row2.setSpacing(4)
        fp_row2.addWidget(QtWidgets.QLabel(_tr("Count:")))
        self._sb_sk_n = QtWidgets.QSpinBox()
        # 0 = none (D449 point 1, D466): the kind stays, nothing is built
        self._sb_sk_n.setRange(0, 6)
        self._sb_sk_n.setToolTip(_tr("0 = no drawers. With 1 there is one again."))
        self._sb_sk_n.setValue(1)
        self._sb_sk_n.setFixedWidth(54)
        self._sb_sk_n.valueChanged.connect(self._on_sk_n_changed)
        fp_row2.addWidget(self._sb_sk_n)
        # Heights equal (no drawer_heights) or per drawer (E6)
        fp_row2.addWidget(QtWidgets.QLabel(_tr("Heights:")))
        self._rb_sk_equal = QtWidgets.QRadioButton(_tr("Equal"))
        self._rb_sk_dim = QtWidgets.QRadioButton(_tr("Dimension"))
        self._sk_heights_group = QtWidgets.QButtonGroup(self)
        for rb in (self._rb_sk_equal, self._rb_sk_dim):
            self._sk_heights_group.addButton(rb)
            fp_row2.addWidget(rb)
        self._rb_sk_equal.setChecked(True)
        self._rb_sk_equal.clicked.connect(lambda: self._sk_heights_kind(False))
        self._rb_sk_dim.clicked.connect(lambda: self._sk_heights_kind(True))
        fp_row2.addStretch()
        self._sk_n_row.setVisible(False)
        fp_vbox.addWidget(self._sk_n_row)

        self._sk_rows_w = QtWidgets.QWidget()
        sk_rl = QtWidgets.QVBoxLayout(self._sk_rows_w)
        sk_rl.setContentsMargins(0, 0, 0, 0)    # columns like the form (D372)
        sk_rl.setSpacing(1)
        self._sk_rows_w.setVisible(False)
        fp_vbox.addWidget(self._sk_rows_w)
        self._sk_row_items   = []
        self._sk_radio_group = QtWidgets.QButtonGroup(self)
        self._sk_radio_group.setExclusive(True)

        # Only with "SK Eingebaut": the front height still sets the position,
        # but the box height itself can be chosen independently (0 = as before,
        # full front height; the box then sits flush at the bottom of the slot).
        self._sk_box_height_row = QtWidgets.QWidget()
        kh_l = QtWidgets.QHBoxLayout(self._sk_box_height_row)
        kh_l.setContentsMargins(16, 0, 0, 0)
        kh_l.setSpacing(4)
        kh_l.addWidget(QtWidgets.QLabel(_tr("Box height (0 = auto):")))
        self._sb_sk_box_height = _OverridableSpinBox()
        self._sb_sk_box_height.setRange(0, 2000)
        self._sb_sk_box_height.setSuffix(" mm")
        self._sb_sk_box_height.setValue(0)
        self._sb_sk_box_height.valueChanged.connect(self._on_sk_box_height_changed)
        kh_l.addWidget(self._sb_sk_box_height)
        self._cb_sk_exact_solo = exact_box(False)
        self._cb_sk_exact_solo.setText(_tr("exact"))
        self._cb_sk_exact_solo.toggled.connect(self._on_sk_exact_solo)
        kh_l.addWidget(self._cb_sk_exact_solo)
        kh_l.addWidget(QtWidgets.QLabel(_tr("built")))
        self._lbl_sk_built_solo = built_label()
        kh_l.addWidget(self._lbl_sk_built_solo)
        kh_l.addStretch()
        self._sk_box_height_row.setVisible(False)
        fp_vbox.addWidget(self._sk_box_height_row)
        # Note when the box without its own height ends at the maximum (D431)
        self._lbl_sk_box_max = QtWidgets.QLabel()
        self._lbl_sk_box_max.setObjectName("sk_box_max_note")
        self._lbl_sk_box_max.setWordWrap(True)
        self._lbl_sk_box_max.setStyleSheet("color: #8a6d00;")
        self._lbl_sk_box_max.setVisible(False)
        fp_vbox.addWidget(self._lbl_sk_box_max)

        # Only for door fronts: optional inner pull-out (drawer behind the door
        # in the same compartment). For pure drawer fronts the box kind is
        # already set by front itself; here the explicit field is needed.
        self._cb_sk_behind = QtWidgets.QCheckBox(_tr("Drawer(s) behind"))
        self._cb_sk_behind.toggled.connect(self._on_sk_behind_toggled)
        self._cb_sk_behind.setVisible(False)
        fp_vbox.addWidget(self._cb_sk_behind)

        # Box kind behind a door: always Englisch (user 2026-11-12),
        # no choice any more

        # Door + inner pull-out: no remainder fill; every drawer gets an
        # explicit start (from the compartment bottom) + its own height, gaps allowed.
        self._sk_slots_w = QtWidgets.QWidget()
        slots_l = QtWidgets.QVBoxLayout(self._sk_slots_w)
        slots_l.setContentsMargins(16, 0, 0, 0)
        slots_l.setSpacing(1)
        self._sk_slots_rows_w = QtWidgets.QWidget()
        self._sk_slots_rows_l = QtWidgets.QVBoxLayout(self._sk_slots_rows_w)
        self._sk_slots_rows_l.setContentsMargins(0, 0, 0, 0)
        self._sk_slots_rows_l.setSpacing(1)
        slots_l.addWidget(self._sk_slots_rows_w)
        self._btn_sk_slot_add = QtWidgets.QPushButton(_tr("+ Add drawer"))
        self._btn_sk_slot_add.clicked.connect(self._on_sk_slot_add)
        slots_l.addWidget(self._btn_sk_slot_add)
        self._sk_slots_w.setVisible(False)
        fp_vbox.addWidget(self._sk_slots_w)
        self._sk_slot_row_items = []

        self._sk_actro_row = QtWidgets.QWidget()
        ar = QtWidgets.QHBoxLayout(self._sk_actro_row)
        ar.setContentsMargins(16, 0, 0, 0)
        ar.setSpacing(4)
        ar.addWidget(QtWidgets.QLabel("Actro:"))
        self._combo_sk_series = QtWidgets.QComboBox()
        for text, value in choices.items(choices.ACTRO_SERIES):
            self._combo_sk_series.addItem(text, value)
        self._combo_sk_series.currentIndexChanged.connect(self._on_sk_series_changed)
        ar.addWidget(self._combo_sk_series)
        self._combo_sk_nl = QtWidgets.QComboBox()
        self._combo_sk_nl.currentIndexChanged.connect(self._on_sk_nl_changed)
        ar.addWidget(self._combo_sk_nl)
        ar.addStretch()
        self._sk_actro_row.setVisible(False)
        fp_vbox.addWidget(self._sk_actro_row)

        self._cabinet_lt = 0.0
        self._cabinet_wall_thickness = 14.0
        self._cabinet_from_bottom = 3.0
        self._cabinet_seam = 3.0
        self._cabinet_door = {}

        self._fp.setVisible(False)
        layout.addWidget(self._fp)
        layout.addWidget(self._fb_section_w)
        self._lbl_bottom_legend = QtWidgets.QLabel(
            _tr("▭ Divider board (fixed)     – adjustable shelf"))
        self._lbl_bottom_legend.setStyleSheet("color:#888; font-size:10px;")
        layout.addWidget(self._lbl_bottom_legend)

        self._btn_zs.clicked.connect(lambda: self._add("ZS"))
        self._btn_zb.clicked.connect(lambda: self._add("ZB"))
        self._btn_edit.clicked.connect(self._edit)
        self._btn_del.clicked.connect(self._remove)

        self._populate()

    # ── Public API ────────────────────────────────────────────────────────────

    def set_inner_dims(self, w, h):
        self._inner_w = max(1, int(w))
        self._inner_h = max(1, int(h))
        self._populate()

    def set_lipping(self, lip):
        """Lipping of the cabinet: start value of the front edge of new dividers
        and shelves (see _edges_start_values). Existing ones keep their value."""
        self._lip = float(lip)

    def set_cabinet_context(self, depth_lt, wall_thickness, from_bottom=3.0, seam=3.0,
                            door=None, front_gap=3.0):
        """Compartment depth + drawer wall thickness for the Actro nominal length
        list, plus distance from bottom/gap as the start value of new
        drawer_slots rows.

        door: door values for actro_calc.drawer_location (door_location,
        door_thickness, door_rear_inner, clearance_inner), live from the editor
        (editor_panels). The list computes with them exactly like the builder
        (D167-D173)."""
        self._cabinet_lt = float(depth_lt)
        self._cabinet_wall_thickness = float(wall_thickness)
        self._cabinet_from_bottom = float(from_bottom)
        self._cabinet_seam = float(seam)
        self._cabinet_door = dict(door or {})
        self._cabinet_front_gap = float(front_gap)

    def _stack_gap(self, node):
        """Gap between stacked fronts, like the builder: inner drawers the
        drawer gap, drawers and doors the door gap (fraction heights)."""
        if (node or {}).get("front") == "inner_drawer":
            return getattr(self, "_cabinet_seam", 3.0)
        return getattr(self, "_cabinet_front_gap", 3.0)

    def _sk_location(self, kind):
        """Depth position of runner/box/front, see actro_calc.drawer_location."""
        return drawer_location(kind, wall_thickness=self._cabinet_wall_thickness, **self._cabinet_door)

    def load_json(self, json_str):
        try:
            self._root = json.loads(json_str) if json_str.strip() else {"divider": None}
        except (ValueError, TypeError):
            self._root = {"divider": None}
        divider.resolve_equal(self._root, self._inner_bounds())
        self._tidy_shelves(self._root)
        self._sel = None
        self._populate()

    def _tidy_shelves(self, node):
        """Whole tree: InnenausbauBuilder._tidy_shelves per node."""
        if not isinstance(node, dict):
            return
        import interior_builder as _IB
        _IB._tidy_shelves(node)
        if node.get("divider"):
            self._tidy_shelves(node.get("sub_a"))
            self._tidy_shelves(node.get("sub_b"))

    def get_json(self):
        return json.dumps(self._root, ensure_ascii=False)

    # ── Data traversal ────────────────────────────────────────────────────────

    def _get_node(self, path):
        node = self._root
        for key in path:
            node = node[key]
        return node

    def _door_above(self, path):
        """Door of a divided area above this compartment ("" without one):
        its inner drawers sit behind that door (D102 R1, user 2026-12-07)."""
        path = tuple(path or ())
        for i in range(len(path) - 1, -1, -1):
            k = self._get_node(path[:i])
            if k.get("divider") and (k.get("front") or "") in _DOOR_TYPES:
                return k.get("front")
        return ""

    def _populate(self):
        self._rebuild_canvas()
        self._refresh_buttons()

    def _inner_bounds(self):
        return {"x0": 0, "x1": self._inner_w, "z0": 0, "z1": self._inner_h}

    def _rebuild_canvas(self):
        divider.resolve_equal(self._root, self._inner_bounds())   # same parts (E6)
        self._dividers    = []
        self._leaves      = []
        self._sec_fronts  = []
        self._bottom_lines = []
        self._traverse(
            self._root,
            {"x0": 0, "x1": self._inner_w, "z0": 0, "z1": self._inner_h},
            [],
        )
        self._assign_labels()
        self.draw()

    def _traverse(self, node, bounds, path):
        div   = node.get("divider") if node else None
        front = (node.get("front") or "") if node else ""
        if node and node.get("drawer_none") and front in choices.DRAWERS:
            front = ""          # 0 drawers (D466): empty in the picture
        sk_n  = int((node.get("drawer_n") or 1)) if node else 1
        if not div:
            sk_z_breaks = _butt_joints(node, front, sk_n, bounds)
            self._leaves.append({**bounds, "path": path, "label": "", "front": front,
                                  "drawer_n": sk_n, "drawer_z_breaks": sk_z_breaks})
            # Adjustable shelves: ONE line style (even ⇒ N evenly spread, the
            # builder snaps to the 32 mm grid; single ⇒ per entry at pos).
            b = (node or {}).get("shelves") or {}
            # z = bottom edge, d = thickness (draw shelves with thickness, G7)
            zs = []
            if b.get("mode") == "even":
                n = max(0, int(b.get("count", 0) or 0))
                d = float(b.get("thickness", 19) or 19)
                for i in range(n):
                    zs.append((bounds["z0"] - d / 2
                               + (bounds["z1"] - bounds["z0"]) * (i + 1) / (n + 1), d))
            elif b.get("mode") == "single":
                for e in (b.get("entries") or []):
                    if isinstance(e, dict):
                        zs.append((bounds["z0"] + float(e.get("pos", 0) or 0),
                                   float(e.get("thickness", 19) or 19)))
            for zc, d in zs:
                self._bottom_lines.append(
                    {"x0": bounds["x0"], "x1": bounds["x1"], "z": zc, "d": d})
            return
        if front:
            self._sec_fronts.append({**bounds, "path": path, "front": front, "drawer_n": sk_n,
                                     "drawer_z_breaks": _butt_joints(node, front, sk_n, bounds)})
        typ   = div["type"]
        thickness = float(div.get("thickness", 19))
        lw_a  = div.get("lw_a")
        lw_b  = div.get("lw_b")
        x0, x1 = bounds["x0"], bounds["x1"]
        z0, z1 = bounds["z0"], bounds["z1"]
        if typ == "ZS":
            pos = (x0 + float(lw_a)) if lw_a is not None else (x1 - float(lw_b) - thickness)
            self._dividers.append({
                "type": typ,
                "x0": pos, "x1": pos + thickness, "z0": z0, "z1": z1,
                "bnd_w": x1 - x0, "bnd_h": z1 - z0,
                "b0": x0 if typ == "ZS" else z0, "pos": pos,   # for group dimensions (G4)
                "range": dict(bounds),                        # range it divides (H)
                "path": path, "div": div,
            })
            self._traverse(node.get("sub_a"), dict(bounds, x1=pos),         path + ["sub_a"])
            self._traverse(node.get("sub_b"), dict(bounds, x0=pos + thickness), path + ["sub_b"])
        else:  # ZB
            pos = (z0 + float(lw_a)) if lw_a is not None else (z1 - float(lw_b) - thickness)
            self._dividers.append({
                "type": typ,
                "x0": x0, "x1": x1, "z0": pos, "z1": pos + thickness,
                "bnd_w": x1 - x0, "bnd_h": z1 - z0,
                "b0": x0 if typ == "ZS" else z0, "pos": pos,   # for group dimensions (G4)
                "range": dict(bounds),                        # range it divides (H)
                "path": path, "div": div,
            })
            self._traverse(node.get("sub_a"), dict(bounds, z1=pos),         path + ["sub_a"])
            self._traverse(node.get("sub_b"), dict(bounds, z0=pos + thickness), path + ["sub_b"])

    def _assign_labels(self):
        if not self._leaves:
            return
        xs = sorted(set(round((l["x0"] + l["x1"]) / 2) for l in self._leaves))
        zs = sorted(set(round((l["z0"] + l["z1"]) / 2) for l in self._leaves))
        show_col = len(xs) > 1
        show_row = len(zs) > 1
        col_map  = {x: chr(ord("A") + i) for i, x in enumerate(xs)}
        row_map  = {z: str(i + 1)        for i, z in enumerate(zs)}
        for leaf in self._leaves:
            xc = round((leaf["x0"] + leaf["x1"]) / 2)
            zc = round((leaf["z0"] + leaf["z1"]) / 2)
            label = ""
            if show_col: label += col_map.get(xc, "?")
            if show_row: label += row_map.get(zc, "?")
            leaf["label"] = label

    # ── Koordinaten-Helfer ────────────────────────────────────────────────────

    def _scale(self, cw, ch):
        m  = self._M
        # ONE shared scale (min of the two); otherwise the drawing distorts as
        # soon as the canvas height changes (e.g. because the "Adjustable
        # shelves" section below grows with the mode/row count).
        s  = min((cw - 2 * m) / max(1, self._inner_w),
                 (ch - 2 * m) / max(1, self._inner_h))
        return s, s, m

    def _to_px(self, x_mm, z_mm, sx, sz, m, ch):
        return m + x_mm * sx, (ch - m) - z_mm * sz

    def _to_mm(self, px_x, px_y, sx, sz, m, ch):
        return (px_x - m) / sx, (ch - m - px_y) / sz

    def _qrect(self, x0, z0, x1, z1, sx, sz, m, ch):
        lx, ty = self._to_px(x0, z1, sx, sz, m, ch)
        rx, by = self._to_px(x1, z0, sx, sz, m, ch)
        return QtCore.QRectF(lx, ty, rx - lx, by - ty)

    # ── Drawing ───────────────────────────────────────────────────────────────

    def _paint(self, p, cw, ch):
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        sx, sz, m = self._scale(cw, ch)

        def R(x0, z0, x1, z1):
            return self._qrect(x0, z0, x1, z1, sx, sz, m, ch)

        # Canvas background
        p.fillRect(0, 0, cw, ch, self.palette().window())

        # Interior fill
        outer = R(0, 0, self._inner_w, self._inner_h)
        p.fillRect(outer, self._C_BG)

        # Pass 1: compartments (selection); the fronts come after the dividers
        font = QtGui.QFont("Sans", 9, QtGui.QFont.Bold)
        p.setFont(font)
        for leaf in self._leaves:
            is_sel = (self._sel and self._sel.get("type") == "leaf"
                      and self._sel.get("path") == leaf["path"])
            if is_sel:
                p.fillRect(R(leaf["x0"], leaf["z0"], leaf["x1"], leaf["z1"]), self._C_LEAFS)

        # Dividers (after compartment backgrounds, before text)
        for div in self._dividers:
            r      = R(div["x0"], div["z0"], div["x1"], div["z1"])
            is_sel = (self._sel and self._sel.get("type") == "divider"
                      and self._sel.get("path") == div["path"])
            # orange only if the board itself is selected (editor: board's
            # page); the page of the divided range also selects the topmost
            # divider, there only the blue frame (user 2026-11-14)
            orange = is_sel and getattr(self, "board_mark", True)
            p.fillRect(r, self._C_DIVS if orange else self._C_DIV)
            p.setPen(QtGui.QPen(QtGui.QColor(90, 60, 20), 1))
            p.drawRect(r)

        # Adjustable shelves (preview, ONE style: thin solid line, inset ~4 px
        # at the ends = "lies on shelf supports", clearly different from the full
        # brown divider board bar. Not clickable, managed via the "Adjustable
        # shelves" section. The builder snaps even ones to the 32 mm grid, single
        # ones only with hole pattern != 1 hole set).
        # G7 (user 2026-11-09): with thickness, light, dashed outline: a
        # removable shelf on shelf supports, clearly different from the fixed
        # divider board
        pin = QtGui.QPen(QtGui.QColor(110, 110, 110), 1)
        pin.setStyle(QtCore.Qt.DashLine)
        p.setPen(pin)
        p.setBrush(QtGui.QColor(232, 214, 180))
        for bl in self._bottom_lines:
            r = R(bl["x0"], bl["z"], bl["x1"], bl["z"] + bl.get("d", 19))
            if r.width() > 12:
                r.adjust(4, 0, -4, 0)
            p.drawRect(r)
        p.setBrush(QtCore.Qt.NoBrush)

        # Fronts (H, user 2026-11-09): doors with an opening mark (tip at the
        # handle, open towards the hinges), drawers with a handle bar and
        # dimensions; a front over several compartments lies above them
        for leaf in self._leaves:
            if leaf.get("front"):
                self._draw_front(p, R, leaf, self._get_node(leaf["path"]))
        for sf in self._sec_fronts:
            self._draw_front(p, R, sf, self._get_node(sf["path"]))
        # inner drawers of compartments behind a door over the area (D102 R1)
        for leaf in self._leaves:
            if not leaf.get("front"):
                node = self._get_node(leaf["path"])
                door = self._door_above(leaf["path"]) if node.get("drawer_behind") else ""
                if door:
                    self._draw_inner_drawer_boxes(p, R, dict(leaf, front=door), node)

        # Compartment names small at the top left
        p.setFont(QtGui.QFont("Sans", 8))
        p.setPen(QtGui.QPen(QtGui.QColor(70, 70, 70)))
        for leaf in self._leaves:
            if leaf.get("label"):
                r = R(leaf["x0"], leaf["z0"], leaf["x1"], leaf["z1"])
                p.drawText(r.adjusted(4, 2, -2, -2), QtCore.Qt.AlignLeft | QtCore.Qt.AlignTop,
                           leaf["label"])

        # selected divider: the range it divides, framed
        # - only on the range's page; on the board's page the board is
        # orange, the frame lay on the board below there (user
        # 2026-11-14)
        if (self._sel and self._sel.get("type") == "divider"
                and not getattr(self, "board_mark", False)):
            d = next((d for d in self._dividers if d["path"] == self._sel["path"]), None)
            if d and d.get("range"):
                b = d["range"]
                p.setPen(QtGui.QPen(QtGui.QColor(47, 109, 181), 3))
                p.setBrush(QtCore.Qt.NoBrush)
                p.drawRect(R(b["x0"], b["z0"], b["x1"], b["z1"]))

        # Outer frame (on top)
        p.setPen(QtGui.QPen(self._C_FRAME, 2))
        p.drawRect(outer)

    def inner_drawer_boxes(self, b, node):
        """Drawers behind a door (always Englisch): [(nr, z0, z1)] in mm of the
        drawing, from the bottom; what no longer fits in the compartment is missing."""
        if (b.get("front") or "") not in _DOOR_TYPES or not (node or {}).get("drawer_behind"):
            return []
        # as built (32 grid, D162), when the editor supplies the build's
        # calculation
        location = getattr(self, "box_location", None)
        if location:
            return location(node, b["z0"], b["z1"])
        slots = sorted((s for s in (node.get("drawer_slots") or []) if float(s.get("height") or 0) > 0),
                       key=lambda s: float(s.get("start") or 0))
        # limits as in the build (up to the lowest shelf), when the editor
        # supplies them; otherwise the whole compartment
        space = getattr(self, "box_space", None)
        bottom, top = space(node, b["z0"], b["z1"]) if space else (b["z0"], b["z1"])
        # height as built: first cut to the space, then to whole
        # finger joints (except "Exact height" of the drawer), like the build
        out = []
        for i, sl in enumerate(slots):
            z0 = bottom + float(sl.get("start") or 0)
            if z0 >= top - 1:
                continue
            h = self.box_built(min(float(sl["height"]), top - z0), sl.get("exact"))
            out.append((i + 1, z0, z0 + h))
        return out

    def _draw_inner_drawer_boxes(self, p, R, b, node):
        """Boxes behind the door dashed over the door (user 2026-11-12: they
        were missing in the front view), name at the top left."""
        for nr, z0, z1 in self.inner_drawer_boxes(b, node):
            r = R(b["x0"], z0, b["x1"], z1)
            clearance = max(6.0, min(14.0, r.width() * 0.06))
            r = r.adjusted(clearance, 0, -clearance, 0)
            pin = QtGui.QPen(_SK_MARGIN, 1.5)
            pin.setStyle(QtCore.Qt.DashLine)
            p.setPen(pin)
            p.setBrush(QtCore.Qt.NoBrush)
            p.drawRect(r)
            p.setFont(QtGui.QFont("Sans", 8))
            p.setPen(_SK_MARGIN.darker(140))
            p.drawText(r.adjusted(4, 2, -4, -2), QtCore.Qt.AlignLeft | QtCore.Qt.AlignTop,
                       _tr("Dr. {0} inner · {1:.0f}").format(nr, z1 - z0))

    def _draw_front(self, p, R, b, node):
        """Draw one front (compartment or range), stacked in pieces."""
        front = b.get("front") or ""
        if not front:
            return
        self._draw_front_parts(p, R, b, node)
        self._draw_inner_drawer_boxes(p, R, b, node)

    def _draw_front_parts(self, p, R, b, node):
        front = b.get("front") or ""
        butt_joints = sorted(b.get("drawer_z_breaks") or [])
        limits = [b["z0"]] + butt_joints + [b["z1"]]
        n = len(limits) - 1
        is_sk = front in choices.DRAWERS
        fill, margin = (_SK_FILL, _SK_MARGIN) if is_sk else (_DOOR_FILL, _DOOR_MARGIN)
        box = list((node or {}).get("drawer_box_heights") or [])
        inner = front == "inner_drawer"
        if inner and (node or {}).get("drawer_slots"):
            # D38: per drawer from the bottom edge with box height, inset
            slots = sorted((s for s in node["drawer_slots"] if float(s.get("height") or 0) > 0),
                           key=lambda s: float(s.get("start") or 0))
            for i, sl in enumerate(slots):
                z0 = b["z0"] + float(sl.get("start") or 0)
                if z0 >= b["z1"] - 1:        # no longer fits in the compartment: do not draw
                    continue
                # as built: whole finger joints or "Exact height" (D160)
                z1 = min(b["z1"], z0 + self.box_built(
                    min(float(sl["height"]), b["z1"] - z0), sl.get("exact")))
                r = R(b["x0"], z0, b["x1"], z1)
                clearance = max(3.0, min(8.0, r.width() * 0.03))
                r = r.adjusted(clearance, 0, -clearance, 0)
                pin = QtGui.QPen(margin, 1.5)
                pin.setStyle(QtCore.Qt.DashLine)
                p.setPen(pin)
                p.setBrush(fill)
                p.drawRect(r)
                text = (_tr("Dr. {0} inner\nbottom {1:.0f} · box {2:.0f}").format(i + 1, float(sl.get("start") or 0), z1 - z0)
                        if r.height() > 30 else _tr("Dr. {0} · {1:.0f}").format(i + 1, z1 - z0))
                p.setBrush(QtCore.Qt.NoBrush)
                p.setFont(QtGui.QFont("Sans", 9, QtGui.QFont.Bold))
                p.setPen(margin.darker(140))
                p.drawText(r, QtCore.Qt.AlignCenter, text)
            return
        for j in range(n):                       # j = from the bottom
            idx = n - 1 - j                      # SK 1 / Tuer 1 = top (like the rows)
            r = R(b["x0"], limits[j], b["x1"], limits[j + 1]).adjusted(1.5, 1.5, -1.5, -1.5)
            if inner:
                # SK Englisch: no front of its own, the box front sits in the
                # opening, with a gap all round and the compartment behind visible
                # (user 2026-11-09: otherwise like Eingebaut)
                clearance = max(3.0, min(8.0, r.width() * 0.03))
                r = r.adjusted(clearance, clearance * 0.6, -clearance, -clearance * 0.6)
            pin = QtGui.QPen(margin, 1.5)
            if inner:
                pin.setStyle(QtCore.Qt.DashLine)     # box front, no front
            p.setPen(pin)
            p.setBrush(fill)
            p.drawRect(r)
            height = limits[j + 1] - limits[j]
            p.setPen(margin)
            if is_sk:
                # handle bar centred at the top, name and dimensions
                gb = min(60.0, r.width() * 0.3)
                p.setBrush(margin)
                p.drawRoundedRect(QtCore.QRectF(r.center().x() - gb / 2, r.top() + 6, gb, 3.5), 1.5, 1.5)
                k = box[idx] if idx < len(box) and box[idx] else 0
                if k and front == "drawer":       # as built (D160)
                    ex = list((node or {}).get("drawer_exact") or [])
                    k = self.box_built(k, idx < len(ex) and ex[idx], "drawer")
                row2 = (_tr("Front {0:.0f} · box {1:.0f}").format(height, k) if (k and front == "drawer")
                          else _tr("Front {0:.0f}").format(height))
                name = _tr("Dr. {0} inner").format(idx + 1) if inner else _tr("Dr. {0}").format(idx + 1)
                text = f"{name}\n{row2}" if r.height() > 30 else f"{name} · {height:.0f}"
            else:
                parts = [r]
                if front == "door_pair":
                    m = r.center().x()
                    parts = [QtCore.QRectF(r.left(), r.top(), m - r.left(), r.height()),
                             QtCore.QRectF(m, r.top(), r.right() - m, r.height())]
                    p.drawLine(QtCore.QPointF(m, r.top()), QtCore.QPointF(m, r.bottom()))
                for t_i, t in enumerate(parts):
                    band_left = (front == "door_left") or (front == "door_pair" and t_i == 0)
                    handle_x = t.right() - 7 if band_left else t.left() + 4
                    tip = QtCore.QPointF(t.right() if band_left else t.left(), t.center().y())
                    band = t.left() if band_left else t.right()
                    pin = QtGui.QPen(margin, 1)
                    pin.setStyle(QtCore.Qt.DashLine)
                    p.setPen(pin)
                    p.drawLine(QtCore.QPointF(band, t.top()), tip)
                    p.drawLine(QtCore.QPointF(band, t.bottom()), tip)
                    p.setPen(margin)
                    p.setBrush(margin)
                    gh = min(28.0, t.height() * 0.25)
                    p.drawRoundedRect(QtCore.QRectF(handle_x, t.center().y() - gh / 2, 3.5, gh), 1.5, 1.5)
                name = {"door_left": _tr("Door left"), "door_right": _tr("Door right"),
                        "door_pair": _tr("2 doors")}.get(front, front)
                text = f"{name} {idx + 1}" if n > 1 else name
                if n > 1 and r.height() > 30:
                    text += f"\n{height:.0f}"
            p.setBrush(QtCore.Qt.NoBrush)
            p.setFont(QtGui.QFont("Sans", 9, QtGui.QFont.Bold))
            fm = p.fontMetrics()
            tr = fm.boundingRect(r.toRect(), QtCore.Qt.AlignCenter, text)
            p.setPen(QtCore.Qt.NoPen)
            p.setBrush(QtGui.QColor(255, 255, 255, 190))
            p.drawRoundedRect(QtCore.QRectF(tr.adjusted(-3, -1, 3, 1)), 3, 3)
            p.setBrush(QtCore.Qt.NoBrush)
            p.setPen(margin.darker(140))
            p.drawText(r, QtCore.Qt.AlignCenter, text)

    # ── Mouse ─────────────────────────────────────────────────────────────────

    def _mouse_press(self, px_x, px_y, cw, ch):
        sx, sz, m = self._scale(cw, ch)
        x_mm, z_mm = self._to_mm(px_x, px_y, sx, sz, m, ch)

        # Dividers first (smaller area → priority)
        for div in self._dividers:
            if div["x0"] <= x_mm <= div["x1"] and div["z0"] <= z_mm <= div["z1"]:
                self._sel = {"type": "divider", "path": div["path"], "_div": div}
                self._refresh_buttons()
                self.draw()
                return

        # Compartments
        for leaf in self._leaves:
            if leaf["x0"] <= x_mm <= leaf["x1"] and leaf["z0"] <= z_mm <= leaf["z1"]:
                self._sel = {"type": "leaf", "path": leaf["path"], "_leaf": leaf}
                self._refresh_buttons()
                self.draw()
                return

        # Nothing hit
        self._sel = None
        self._refresh_buttons()
        self.draw()

    # ── Buttons and info ──────────────────────────────────────────────────────

    def _sync_sk_widgets(self, node, front):
        """Syncs all drawer-related widgets with the node.

        Three independent cases (agreed with the user, see memory):
        - Pure drawer front ("SK Eingebaut"/"SK Englisch"): the old count/height
          scheme (_sk_n_row/_sk_rows_w) stays unchanged, always fills the
          whole compartment. Only with "SK Eingebaut" an independent box
          height can be chosen in addition (the front height still sets the
          position).
        - Door front + "Schublade(n) dahinter": new slots scheme
          (_sk_slots_w) instead of count/heights; every drawer has an explicit
          start+height, no auto fill.

        Returns whether the count/height scheme should be active, for the
        caller (_refresh_buttons), which also derives the visibility of
        _sk_n_row/_sk_rows_w from it. Since 2026-09-28 not only pure drawer
        fronts but every stackable front (_STACKABLE); box height/Actro choice
        below stay bound to `is_sk` (drawer only), only the count/height rows
        themselves become generic.
        """
        is_sk   = front in choices.DRAWERS
        is_stackable = front in _STACKABLE
        is_door = front in _DOOR_TYPES
        # Own flag instead of only "drawer_series set"; otherwise the Actro
        # choice disappears again right away, before a series could even be
        # chosen (checkbox on -> drawer_series still "no Actro" -> the section
        # would be hidden again straight away without this flag).
        has_sk_behind = is_door and bool(node.get("drawer_behind"))
        sk_n = int(node.get("drawer_n") or 1)

        # Separate box height field only for the unstacked case (drawer_n<=1);
        # with drawer_n>1 the per-row fields in _rebuild_sk_rows do the same job
        # (one box height per drawer). Applies to both drawer types (Eingebaut
        # AND Englisch): the height should be choosable even with only one
        # drawer, not only when stacking.
        # SK Eingebaut "gleich" from two (user 2026-11-27): the same field,
        # it applies to all boxes; with "Dimension" per row
        equal_all = front == "drawer" and sk_n > 1 and not node.get("drawer_heights")
        show_box_solo = is_sk and (sk_n <= 1 or equal_all) and not node.get("drawer_none")
        self._sk_box_height_row.setVisible(show_box_solo)
        self._lbl_sk_box_max.setVisible(False)
        if show_box_solo:
            box = node.get("drawer_box_heights") or []
            self._sb_sk_box_height.blockSignals(True)
            self._sb_sk_box_height.setValue(int(box[0]) if box else 0)
            self._sb_sk_box_height.blockSignals(False)
            self._cb_sk_exact_solo.blockSignals(True)
            self._cb_sk_exact_solo.setChecked(bool((node.get("drawer_exact") or [False])[0]))
            self._cb_sk_exact_solo.blockSignals(False)
            self._built_solo(node)

        self._cb_sk_behind.setVisible(is_door)
        self._cb_sk_behind.blockSignals(True)
        self._cb_sk_behind.setChecked(has_sk_behind)
        self._cb_sk_behind.blockSignals(False)


        # SK Englisch (D38): per drawer bottom edge + box height, like the
        # drawers behind a door; the first time from the stack
        inner = front == "inner_drawer"
        if inner and not node.get("drawer_slots"):
            node["drawer_slots"] = self._inner_slots_from_stack(node)
        self._sk_slots_w.setVisible(has_sk_behind or inner)
        if has_sk_behind or inner:
            self._rebuild_sk_slots_rows(node.get("drawer_slots") or [])
        if inner:
            self._sk_box_height_row.setVisible(False)

        is_sk_active = is_sk or has_sk_behind
        self._sk_actro_row.setVisible(is_sk_active)
        if is_sk_active:
            self._combo_sk_series.blockSignals(True)
            self._combo_sk_series.setCurrentIndex(
                max(0, self._combo_sk_series.findData(node.get("drawer_series") or ACTRO_NO)))
            self._combo_sk_series.blockSignals(False)
            self._update_sk_nl_combo(restore_nl=node.get("drawer_nl", 0))
        return is_stackable and front != "inner_drawer"

    def _raster(self):
        try:
            return dict(self.sk_raster())
        except Exception:        # without cabinet fields (single test): defaults
            return {"zt": 12.0, "z1": 17.0, "z1_built_in": 23.0, "deduction": 20.0}

    def _box_auto(self, front_h):
        """Box height without its own value (D39): front minus deduction, as
        entered; it is built like any input (box_built)."""
        import actro_calc
        return actro_calc.box_auto(front_h, self._raster()["deduction"])

    def box_built(self, h, exact=False, typ="inner_drawer"):
        """Box height as the build builds it (drawer_builder._finger_joints):
        whole finger joints rounded down, with "Exact height" exactly the input.
        First finger joint: Englisch the set one, Eingebaut groove bottom +
        bottom (like build_drawer_built_in)."""
        r = self._raster()
        zt = float(r["zt"])
        y = float(r["z1_built_in"] if typ == "drawer" else r["z1"])
        h = float(h)
        if zt <= 0:
            return h
        while y + zt <= h + 1e-6:
            y += zt
        if exact and y < h:
            y = h
        return y

    def _inner_slots_from_stack(self, node):
        """Previous stack (heights, box, distance from bottom, gap) as bottom
        edge + box height per drawer, from the bottom, so nothing jumps when
        switching."""
        leaf = next((l for l in self._leaves if self._sel and l["path"] == self._sel["path"]), None)
        total = (leaf["z1"] - leaf["z0"]) if leaf else self._inner_h
        sk_n = max(1, int(node.get("drawer_n") or 1))
        start, seam = float(self._cabinet_from_bottom), float(self._cabinet_seam)
        rest = max(10.0, total - start - seam * sk_n)
        heights = list(reversed(_compute_sk_heights(sk_n, node.get("drawer_heights") or [], rest, seam)))
        box = list(reversed(node.get("drawer_box_heights") or []))
        z, slots = start, []
        for i, h in enumerate(heights):
            k = box[i] if i < len(box) and box[i] else h
            # at most 250 high (user 2026-11-09: otherwise one box over the whole
            # compartment, and "+" did not fit any more)
            slots.append({"start": int(round(z)), "height": int(round(min(k, h, 250)))})
            z += h + seam
        return slots

    def _rebuild_sk_slots_rows(self, slots):
        """Rebuilds the start+height rows for door + inner pull-out (no remainder
        mechanism; every drawer is independent, gaps allowed)."""
        lay = self._sk_slots_rows_l
        while lay.count():
            item = lay.takeAt(0)
            w = item.widget()
            if w:
                w.setParent(None)
                w.deleteLater()
        self._sk_slot_row_items = []
        for i, slot in enumerate(slots):
            row_w = QtWidgets.QWidget()
            rlay = QtWidgets.QHBoxLayout(row_w)
            rlay.setContentsMargins(0, 0, 0, 0)
            rlay.setSpacing(4)
            rlay.addWidget(QtWidgets.QLabel(_tr("Dr. {0}: bottom edge").format(i + 1)))
            sb_start = QtWidgets.QSpinBox()
            sb_start.setRange(0, 3000)
            sb_start.setSuffix(" mm")
            sb_start.blockSignals(True)
            sb_start.setValue(int(slot.get("start", 0) or 0))
            sb_start.blockSignals(False)
            sb_start.valueChanged.connect(
                lambda v, idx=i: self._on_sk_slot_field_changed(idx, "start", v))
            rlay.addWidget(sb_start)
            rlay.addWidget(QtWidgets.QLabel(_tr("Box height")))
            sb_h = QtWidgets.QSpinBox()
            sb_h.setRange(10, 3000)
            sb_h.setSuffix(" mm")
            sb_h.blockSignals(True)
            sb_h.setValue(int(slot.get("height", 200) or 200))
            sb_h.blockSignals(False)
            sb_h.valueChanged.connect(
                lambda v, idx=i: self._on_sk_slot_field_changed(idx, "height", v))
            rlay.addWidget(sb_h)
            btn_del = QtWidgets.QPushButton("✕")
            btn_del.setFixedWidth(24)
            btn_del.clicked.connect(lambda _checked=False, idx=i: self._on_sk_slot_remove(idx))
            rlay.addWidget(btn_del)
            rlay.addStretch()
            lay.addWidget(row_w)
            self._sk_slot_row_items.append(row_w)

    # ── Adjustable shelves: section + handlers ───────────────────────────────

    def _bottom_path(self):
        """Path of the compartment whose 'Adjustable shelves' section applies
        right now: the selected leaf, or [] for the root (plain cabinet without
        dividers)."""
        if self._sel and self._sel.get("type") == "leaf":
            return self._sel["path"]
        if self._sel is None and not self._root.get("divider"):
            return []
        return None

    def _bottom_dict(self, node):
        """node["shelves"] as a dict, without discarding the fields of the other
        modes (switching modes should keep the inactive values)."""
        b = node.get("shelves")
        if not isinstance(b, dict):
            b = {"mode": "none"}
            node["shelves"] = b
        return b

    def _bottom_entries(self, node):
        b = self._bottom_dict(node)
        b.setdefault("entries", [])
        return b["entries"]

    def _refresh_shelves_section(self, node):
        """Fill and show the mode combo + sub block of the selected compartment."""
        b = node.get("shelves") if isinstance(node.get("shelves"), dict) else {}
        mode = b.get("mode", "none")
        idx = {"none": 0, "even": 1, "single": 2}.get(mode, 0)
        self._bottom_mode.blockSignals(True)
        self._bottom_mode.setCurrentIndex(idx)
        self._bottom_mode.blockSignals(False)
        self._gm_w.setVisible(mode == "even")
        self._ez_w.setVisible(mode == "single")
        if mode == "even":
            for w in (self._bottom_count, self._bottom_hole_pattern, self._bottom_thickness):
                w.blockSignals(True)
            self._bottom_count.setValue(int(b.get("count", 3) or 3))
            self._bottom_hole_pattern.setCurrentIndex(_hole_pattern_to_idx(b.get("hole_pattern")))
            self._bottom_thickness.setValue(int(float(b.get("thickness", 19) or 19)))
            for w in (self._bottom_count, self._bottom_hole_pattern, self._bottom_thickness):
                w.blockSignals(False)
            self._gm_edges = b.get("edges") or _edges_new()
            na = sum(1 for n in edge_band.EDGES_NAMES
                     if self._gm_edges.get(n, {}).get("active"))
            self._btn_gm_edges.setText(_tr("Edges ({0})").format(na) if na else _tr("Edges…"))
        elif mode == "single":
            self._rebuild_bottom_rows(b.get("entries") or [])
        self._fb_section_w.setVisible(True)

    # set by the editor: () -> distance from the cabinet underside to the inner
    # bottom, or None for clear dimensions (user 2026-12-14, 1c)
    measure_bottom = None

    def _shelf_base(self):
        """Fixed shelf heights from the cabinet underside to the top of the
        shelf: the value that goes before pos + thickness; None = clear (from
        the top of the board below to the underside of the shelf)."""
        f = self.measure_bottom
        off = f() if callable(f) else None
        if off is None:
            return None
        path = self._bottom_path()
        leaf = next((l for l in self._leaves if l["path"] == path), None)
        return off + (leaf["z0"] if leaf else 0.0)

    def _rebuild_bottom_rows(self, entries):
        lay = self._fb_rows_l
        while lay.count():
            item = lay.takeAt(0)
            w = item.widget()
            if w:
                w.setParent(None)
                w.deleteLater()
        self._fb_row_items = []
        for i, e in enumerate(entries):
            if not isinstance(e, dict):
                continue
            row_w = QtWidgets.QWidget()
            rlay = QtWidgets.QHBoxLayout(row_w)
            rlay.setContentsMargins(0, 0, 0, 0)
            rlay.setSpacing(4)
            rlay.addWidget(QtWidgets.QLabel(_tr("{0}: height").format(i + 1)))
            sb_pos = QtWidgets.QSpinBox()
            sb_pos.setRange(0, 3000)
            sb_pos.setSuffix(" mm")
            base = self._shelf_base()
            pos = int(e.get("pos", 0) or 0)
            thick = int(e.get("thickness", 19) or 19)
            sb_pos.blockSignals(True)
            sb_pos.setValue(pos if base is None else int(round(base + pos + thick)))
            sb_pos.blockSignals(False)
            sb_pos.setToolTip(_tr("From the top of the board below to the underside of the shelf")
                              if base is None else
                              _tr("From the underside of the cabinet to the top of the shelf"))
            if base is None:
                sb_pos.valueChanged.connect(
                    lambda v, idx=i: self._on_bottom_field_changed(idx, "pos", v))
            else:
                sb_pos.valueChanged.connect(
                    lambda v, idx=i, b=base: self._on_bottom_field_changed(
                        idx, "pos", int(round(v - b - self._shelf_thickness(idx)))))
            rlay.addWidget(sb_pos)
            rlay.addWidget(QtWidgets.QLabel(_tr("Thickness")))
            sb_d = QtWidgets.QSpinBox()
            sb_d.setRange(3, 100)
            sb_d.setSuffix(" mm")
            sb_d.blockSignals(True)
            sb_d.setValue(int(e.get("thickness", 19) or 19))
            sb_d.blockSignals(False)
            sb_d.valueChanged.connect(
                lambda v, idx=i: self._on_bottom_field_changed(idx, "thickness", v))
            rlay.addWidget(sb_d)
            kn = edge_band.from_node(e, default=edge_band.default_global(lip=self._lip))
            na = sum(1 for n in edge_band.EDGES_NAMES if kn[n]["active"])
            btn_kb = QtWidgets.QPushButton(_tr("Edges ({0})").format(na) if na else _tr("Edges…"))
            btn_kb.clicked.connect(lambda _c=False, idx=i: self._on_bottom_edges(idx))
            rlay.addWidget(btn_kb)
            btn_del = QtWidgets.QPushButton("✕")
            btn_del.setFixedWidth(24)
            btn_del.clicked.connect(lambda _c=False, idx=i: self._on_bottom_remove(idx))
            rlay.addWidget(btn_del)
            rlay.addStretch()
            lay.addWidget(row_w)
            self._fb_row_items.append(row_w)

    def _on_bottom_mode_changed(self, idx):
        path = self._bottom_path()
        if path is None:
            return
        b = self._bottom_dict(self._get_node(path))
        mode = ("none", "even", "single")[idx] if 0 <= idx < 3 else "none"
        b["mode"] = mode     # the inactive fields stay
        if mode == "even":
            b.setdefault("count", int(self._bottom_count.value()))
            b.setdefault("hole_pattern",
                         _hole_pattern_from_idx(self._bottom_hole_pattern.currentIndex()))
            b.setdefault("thickness", int(self._bottom_thickness.value()))
            b.setdefault("edges", self._gm_edges or _edges_new())
        elif mode == "single":
            b.setdefault("entries", [])
            if not b["entries"]:                  # "single" chosen = at least 1 shelf
                b["entries"].append(self._new_bottom_entry(path, b["entries"]))
        self._populate()

    def _new_bottom_entry(self, path, existing):
        """Fresh single entry with a sensible default height."""
        leaf = next((l for l in self._leaves if l["path"] == path), None)
        total_h = (leaf["z1"] - leaf["z0"]) if leaf else self._inner_h
        if existing:
            last = existing[-1]
            nxt = int((last.get("pos", 0) or 0) + (last.get("thickness", 19) or 19) + 20)
        else:
            nxt = int(total_h / 2)
        nxt = max(0, min(nxt, max(0, int(total_h) - 19)))
        return {"pos": nxt, "thickness": 19, "edges": _edges_new()}

    def _on_bottom_gm_changed(self, *_):
        path = self._bottom_path()
        if path is None:
            return
        b = self._bottom_dict(self._get_node(path))
        b["mode"] = "even"
        b["count"] = int(self._bottom_count.value())
        b["hole_pattern"] = _hole_pattern_from_idx(self._bottom_hole_pattern.currentIndex())
        b["thickness"] = int(self._bottom_thickness.value())
        b["edges"] = self._gm_edges or _edges_new()
        self._rebuild_canvas()

    def _on_bottom_gm_edges(self):
        dlg = _EdgeDialog("FB", self._gm_edges or _edges_new(), self, lip=self._lip)
        if dlg.exec_() != QtWidgets.QDialog.Accepted:
            return
        self._gm_edges = dlg.get_edges()
        na = sum(1 for n in edge_band.EDGES_NAMES
                 if self._gm_edges.get(n, {}).get("active"))
        self._btn_gm_edges.setText(_tr("Edges ({0})").format(na) if na else _tr("Edges…"))
        self._on_bottom_gm_changed()

    def _on_bottom_add(self):
        path = self._bottom_path()
        if path is None:
            return
        node = self._get_node(path)
        entries = list(self._bottom_entries(node))
        entries.append(self._new_bottom_entry(path, entries))
        node["shelves"]["entries"] = entries
        self._populate()

    def _on_bottom_remove(self, idx):
        path = self._bottom_path()
        if path is None:
            return
        node = self._get_node(path)
        entries = list(self._bottom_entries(node))
        if 0 <= idx < len(entries):
            entries.pop(idx)
        node["shelves"]["entries"] = entries
        self._populate()

    def _shelf_thickness(self, idx):
        path = self._bottom_path()
        entries = list(self._bottom_entries(self._get_node(path))) if path is not None else []
        return float((entries[idx].get("thickness", 19) if 0 <= idx < len(entries) else 19) or 19)

    def _on_bottom_field_changed(self, idx, field, value):
        path = self._bottom_path()
        if path is None:
            return
        node = self._get_node(path)
        entries = list(self._bottom_entries(node))
        if 0 <= idx < len(entries):
            entries[idx] = dict(entries[idx], **{field: value})
            node["shelves"]["entries"] = entries
        self._rebuild_canvas()

    def _on_bottom_edges(self, idx):
        path = self._bottom_path()
        if path is None:
            return
        node = self._get_node(path)
        entries = list(self._bottom_entries(node))
        if not (0 <= idx < len(entries)):
            return
        dlg = _EdgeDialog("FB", _edges_raw(entries[idx]), self, lip=self._lip)
        if dlg.exec_() != QtWidgets.QDialog.Accepted:
            return
        entries[idx] = dict(entries[idx], edges=dlg.get_edges())
        entries[idx].pop("lipping", None)
        node["shelves"]["entries"] = entries
        self._populate()

    def _refresh_buttons(self):
        sel = self._sel

        if sel is None:
            root_empty = not self._root.get("divider")
            can_add    = root_empty
            has_div    = False
            self._lbl_info.setText(
                _tr("Click a compartment or add a divider directly")
                if root_empty else
                _tr("Click a compartment or divider")
            )
            self._fp.setVisible(False)
            # Plain cabinet (one compartment, no divider): "Adjustable shelves"
            # then applies to the root; show it right away without having to click
            # first (front still click-to-configure).
            if root_empty:
                self._refresh_shelves_section(self._root)
            else:
                self._fb_section_w.setVisible(False)

        elif sel["type"] == "leaf":
            leaf = sel.get("_leaf") or next(
                (l for l in self._leaves if l["path"] == sel["path"]), None)
            can_add = True
            has_div = False
            if leaf:
                w   = leaf["x1"] - leaf["x0"]
                h   = leaf["z1"] - leaf["z0"]
                lbl = leaf.get("label", "")
                self._lbl_info.setText(
                    _tr("Compartment {0}:  {1:.0f} × {2:.0f} mm  –  add a divider").format(lbl, w, h))
            else:
                self._lbl_info.setText(_tr("Compartment selected"))
            node  = self._get_node(sel["path"])
            front = node.get("front") or ""
            sk_n  = int(node.get("drawer_n") or 1)
            is_sk = front in choices.DRAWERS
            # behind a door over the area: inner drawers like behind its own door
            front_sk = front or self._door_above(sel["path"])
            self._lbl_front.setText(_tr("Front compartment:"))
            self._combo_front.blockSignals(True)
            self._combo_front.setCurrentIndex(max(0, self._combo_front.findData(front)))
            self._combo_front.blockSignals(False)
            self._sb_sk_n.blockSignals(True)
            self._sb_sk_n.setValue(0 if node.get("drawer_none") else sk_n)
            self._sb_sk_n.blockSignals(False)
            is_sk_active = self._sync_sk_widgets(node, front_sk)
            self._sk_n_row.setVisible(is_sk_active)
            if is_sk_active and sk_n > 1 and not node.get("drawer_none"):
                leaf_d  = next((l for l in self._leaves if l.get("path") == sel["path"]), None)
                total_h = (leaf_d["z1"] - leaf_d["z0"]) if leaf_d else self._inner_h
                self._rebuild_sk_rows(sk_n, node.get("drawer_heights") or [], total_h,
                                      box_heights=node.get("drawer_box_heights"),
                                      show_box=is_sk)
            else:
                self._rebuild_sk_rows(1, [], self._inner_h)
            self._fp.setVisible(True)
            self._refresh_shelves_section(node)

        else:   # divider
            div_entry = sel.get("_div") or next(
                (d for d in self._dividers if d["path"] == sel["path"]), None)
            can_add = False
            has_div = True
            if div_entry:
                dv   = div_entry["div"]
                typ  = dv.get("type", "ZS")
                lw   = dv.get("lw_a") or dv.get("lw_b")
                dk   = dv.get("thickness", 19)
                side = "L/U" if dv.get("lw_a") is not None else "R/O"
                edges = edge_band.from_node(dv, default=edge_band.default_global(lip=self._lip))
                active = [n for n in edge_band.EDGES_NAMES if edges[n]["active"]]
                kb_str = f"  KB: {'/'.join(choices.SIDE_NAMES[n] for n in active)}" if active else ""
                self._lbl_info.setText(
                    f"{_TYP_LABEL.get(typ, typ)}:  "
                    f"{side}={lw} mm  D={dk} mm{kb_str}")
            else:
                self._lbl_info.setText(_tr("Divider selected"))
            node  = self._get_node(sel["path"])
            front = node.get("front") or ""
            sk_n  = int(node.get("drawer_n") or 1)
            is_sk = front in choices.DRAWERS
            self._lbl_front.setText(_tr("Front section:"))
            self._combo_front.blockSignals(True)
            self._combo_front.setCurrentIndex(max(0, self._combo_front.findData(front)))
            self._combo_front.blockSignals(False)
            self._sb_sk_n.blockSignals(True)
            self._sb_sk_n.setValue(0 if node.get("drawer_none") else sk_n)
            self._sb_sk_n.blockSignals(False)
            is_sk_active = self._sync_sk_widgets(node, front)
            self._sk_n_row.setVisible(is_sk_active)
            if is_sk_active and sk_n > 1 and not node.get("drawer_none"):
                div_e   = sel.get("_div") or next((d for d in self._dividers if d["path"] == sel["path"]), None)
                total_h = div_e["bnd_h"] if div_e else self._inner_h
                self._rebuild_sk_rows(sk_n, node.get("drawer_heights") or [], total_h,
                                      box_heights=node.get("drawer_box_heights"),
                                      show_box=is_sk)
            else:
                self._rebuild_sk_rows(1, [], self._inner_h)
            self._fp.setVisible(True)
            self._fb_section_w.setVisible(False)

        for b in (self._btn_zs, self._btn_zb):
            b.setEnabled(can_add)
        self._btn_edit.setEnabled(has_div)
        self._btn_del.setEnabled(has_div)
        self._sk_heights_visible()
        self.selection_changed.emit()

    # ── Interface for the front view (cabinet editor E5) ──────────────────────

    def draw(self):
        self._canvas.update()
        for f in self.more_faces:
            f.update()

    def selection(self):
        """None, {"type": "leaf", ...} or {"type": "divider", ...}."""
        return self._sel

    def _select_path(self, path):
        """After a change (split, remove) select something again: the divider
        at path, otherwise the compartment there; otherwise the editor jumped
        to "Ganzer Korpus" (user 2026-11-09)."""
        div = next((d for d in self._dividers if d["path"] == path), None)
        leaf = next((l for l in self._leaves if l["path"] == path), None)
        if div is not None:
            self._sel = {"type": "divider", "path": path, "_div": div}
        elif leaf is not None:
            self._sel = {"type": "leaf", "path": path, "_leaf": leaf}
        else:
            self._sel = None
        self._refresh_buttons()
        self.draw()

    def compartment_if_empty(self):
        """Without dividers the whole interior is ONE compartment: without a
        selection it gets selected (so door/drawer/shelves act right away)."""
        if self._sel is None and not self._root.get("divider") and self._leaves:
            self._sel = {"type": "leaf", "path": [], "_leaf": self._leaves[0]}
            self._refresh_buttons()
            self.draw()
        return self._sel

    def select_at(self, x_mm, z_mm):
        """Select the compartment or the section with a front at this place
        (click on a front in 3D). True if something was hit."""
        inside = lambda b: b["x0"] <= x_mm <= b["x1"] and b["z0"] <= z_mm <= b["z1"]
        leaf = next((l for l in self._leaves if inside(l)), None)
        if leaf is not None and leaf.get("front"):
            self._sel = {"type": "leaf", "path": leaf["path"], "_leaf": leaf}
        else:
            secs = sorted((s for s in self._sec_fronts if inside(s)),
                          key=lambda s: (s["x1"] - s["x0"]) * (s["z1"] - s["z0"]))
            div = next((d for d in self._dividers
                        if secs and d["path"] == secs[0]["path"]), None)
            if div is not None:
                self._sel = {"type": "divider", "path": div["path"], "_div": div}
            elif leaf is not None:
                self._sel = {"type": "leaf", "path": leaf["path"], "_leaf": leaf}
            else:
                return False
        self._refresh_buttons()
        self.draw()
        return True

    def parts(self, typ):
        """Split the selected compartment (or the empty interior) in the middle,
        without asking; the dimension is set on the divider afterwards."""
        sel = self.compartment_if_empty()
        if not (sel and sel["type"] == "leaf"):
            return False
        leaf = sel.get("_leaf") or next(
            (l for l in self._leaves if l["path"] == sel["path"]), None)
        if not leaf:
            return False
        space = (leaf["x1"] - leaf["x0"]) if typ == "ZS" else (leaf["z1"] - leaf["z0"])
        dlg = _DividerDialog(typ, self, max_space=int(space), lip=self._lip)
        dlg._sb_lw.setValue(max(1, int(round((space - dlg._sb_thickness.value()) / 2))))
        data = dlg.get_data()
        dlg.deleteLater()
        node = self._get_node(sel["path"])
        node["divider"] = data
        node["sub_a"] = {"divider": None}
        node["sub_b"] = {"divider": None}
        for k in ("front", "shelves"):   # s. _add
            node.pop(k, None)
        self._sel = None
        self._populate()
        self._select_path(sel["path"])     # the new divider stays selected (D33)
        return True

    def same_parts(self, typ, n):
        """Selected compartment (or empty interior) into n equal parts
        (chain, see divider.py)."""
        sel = self.compartment_if_empty()
        if not (sel and sel["type"] == "leaf") or n < 2:
            return False
        dlg = _DividerDialog(typ, self, lip=self._lip)
        template = dlg.get_data()
        dlg.deleteLater()
        node = self._get_node(sel["path"])
        new = divider.chain(typ, n, template)
        node.clear()
        node.update(new)
        self._sel = None
        self._populate()
        self._select_path(sel["path"])     # the new divider stays selected (D33)
        return True

    def set_equal(self, n):
        """Selected divider: n >= 2 -> its space into n equal parts (the
        existing contents stay in order); n < 2 -> fixed dimensions
        (the computed width stays)."""
        if not (self._sel and self._sel["type"] == "divider"):
            return
        # for the whole group (G4): all dividers of the same direction that
        # hang together via sub_b
        top, paths, parts = divider.group(self._root, self._sel["path"])
        node = self._get_node(top)
        div = node["divider"]
        if n < 2:
            for p in paths:      # dimension: the computed widths stay
                self._get_node(p)["divider"].pop("equal", None)
        else:
            template = {k: v for k, v in div.items() if k not in ("equal", "lw_a", "lw_b")}
            # cut-outs stay on their own board (D209)
            own = [self._get_node(p)["divider"].get("cut_outs") for p in paths]
            new = divider.chain(div.get("type", "ZS"), n, template, parts, own)
            node.clear()
            node.update(new)
        self._rebuild_canvas()
        self._select_path(top)

    def divider_group(self):
        """Group of the selected divider: (topmost path, divider paths,
        clear dimensions of the parts in order, equal count)."""
        if not (self._sel and self._sel["type"] == "divider"):
            return None
        top, paths, _parts = divider.group(self._root, self._sel["path"])
        entries = [next(d for d in self._dividers if d["path"] == p) for p in paths]
        dims, start = [], entries[0]["b0"]
        for e in entries:
            dims.append(round(e["pos"] - start, 1))
            start = e["pos"] + float(e["div"].get("thickness", 19))
        end = entries[-1]["b0"] + (entries[-1]["bnd_w"] if entries[-1]["type"] == "ZS"
                                      else entries[-1]["bnd_h"])
        dims.append(round(end - start, 1))
        return top, paths, dims, divider.count(self._get_node(top)["divider"])

    def set_groups_dim(self, i, value):
        """Dimension of part i of the group (not the last = remainder): fixed,
        the group is "Dimension" afterwards (no longer equal)."""
        g = self.divider_group()
        if g is None or i >= len(g[1]):
            return
        _top, paths, dims, _n = g
        for j, p in enumerate(paths):
            d = self._get_node(p)["divider"]
            d.pop("equal", None)
            divider.input_set(d, float(value) if j == i else dims[j])
        self._rebuild_canvas()
        self._select_path(self._sel["path"])

    def group_rest_at(self):
        """Which part of the group is the remainder (from the bottom or the
        left, 0..)? The dividers below it measure from below (lw_a), the ones
        above it from above (lw_b, D143; user 2026-12-18: any part)."""
        g = self.divider_group()
        if g is None:
            return 0
        if g[3]:
            return len(g[1])
        for j, p in enumerate(g[1]):
            d = self._get_node(p)["divider"]
            on = d.get("lw_input") if divider.is_adjusted(d) else d
            if on.get("lw_a") is None and on.get("lw_b") is not None:
                return j
        return len(g[1])

    def group_from_top(self):
        """Dimensions of the group entered from the top or from the right (D143)?
        (the first part is the remainder)"""
        g = self.divider_group()
        return g is not None and not g[3] and self.group_rest_at() == 0

    def set_groups_dims(self, dims, from_top=False, rest=None):
        """All dimensions of the group at once (order as divider_group: from
        the bottom or the left). rest: the part that is the remainder; the
        dividers below it measure from below (lw_a), the ones above it from
        above (lw_b). Without rest: from_top (D143) = the first part, else
        the last one. The group is "Dimension" afterwards."""
        g = self.divider_group()
        if g is None:
            return
        paths = g[1]
        if rest is None:
            rest = 0 if from_top else len(paths)
        thicknesses = [float(self._get_node(p)["divider"].get("thickness", 19)) for p in paths]
        for j, p in enumerate(paths):
            d = self._get_node(p)["divider"]
            d.pop("equal", None)
            if j >= rest:
                # Space above divider j: the parts above and their dividers
                divider.input_set(d, lw_b=round(sum(dims[j + 1:]) + sum(thicknesses[j + 1:]), 1))
            else:
                divider.input_set(d, lw_a=float(dims[j]))
        self._rebuild_canvas()
        self._select_path(self._sel["path"])

    def set_groups_values(self, values):
        """Thickness, edges, setback for all dividers of the group."""
        g = self.divider_group()
        if g is None:
            return
        for p in g[1]:
            self._get_node(p)["divider"].update(values)
        self._rebuild_canvas()
        self._select_path(self._sel["path"])

    # ── Aktionen ──────────────────────────────────────────────────────────────

    def _add(self, typ):
        if not self._root.get("divider"):
            path    = []
            avail_w = self._inner_w
            avail_h = self._inner_h
        elif self._sel and self._sel["type"] == "leaf":
            path  = self._sel["path"]
            leaf  = self._sel.get("_leaf") or next(
                (l for l in self._leaves if l["path"] == path), None)
            if not leaf:
                return
            avail_w = leaf["x1"] - leaf["x0"]
            avail_h = leaf["z1"] - leaf["z0"]
        else:
            return

        max_space = int(avail_w if typ == "ZS" else avail_h)
        dlg = _DividerDialog(typ, self, max_space=max_space, lip=self._lip)
        if dlg.exec_() != QtWidgets.QDialog.Accepted:
            return
        node = self._get_node(path)
        node["divider"] = dlg.get_data()
        node["sub_a"]   = {"divider": None}
        node["sub_b"]   = {"divider": None}
        node.pop("front", None)          # compartment becomes a section → front clears
        node.pop("shelves", None)         # shelves belong in the leaf, not on the divider
        self._sel = None
        self._populate()

    def _edit(self):
        if not (self._sel and self._sel["type"] == "divider"):
            return
        path      = self._sel["path"]
        div_entry = self._sel.get("_div") or next(
            (d for d in self._dividers if d["path"] == path), None)
        node = self._get_node(path)
        div  = node.get("divider")
        if not div or not div_entry:
            return
        max_space = int(
            div_entry["bnd_w"] if div["type"] == "ZS" else div_entry["bnd_h"]
        )
        dlg = _DividerDialog(div["type"], self, data=div, max_space=max_space, lip=self._lip)
        if dlg.exec_() != QtWidgets.QDialog.Accepted:
            return
        updated        = dlg.get_data()
        updated["type"] = div["type"]
        node["divider"] = updated
        self._sel = None
        self._populate()

    def _suggestion_series(self, kind):
        """Automatic series suggestion when Actro is switched on for the first
        time (user feedback 2026-08-22: "logical cutoff measurement from the
        available dimensions" instead of guessing the series by hand). Takes
        the deepest nominal length this cabinet allows at all
        (max_nominal_length) and suggests the lightest series that still
        covers it (series_for_nl, see actro_calc; derived purely from the
        listed nominal lengths). Only a start value, changeable at any time via
        the dropdown; returns None if no cabinet depth is known (e.g. dialog
        opened without cabinet context)."""
        if self._cabinet_lt <= 0:
            return None
        nl_max = nl_max_location(self._cabinet_lt, self._sk_location(kind))
        return series_for_nl(nl_max)

    def _area_door_drawers(self, node, path, door_now, door_before):
        """A door over a divided area (D102 R2/R4, D103 a, user 2026-12-07):
        on: drawers of the compartments behind it become inner drawers (count
        kept); off again: they become the drawers they were before."""
        if not node.get("divider") or bool(door_now) == bool(door_before):
            return
        heights = {tuple(l.get("path") or ()): l["z1"] - l["z0"] for l in self._leaves}

        def walk(k, pth):
            if not isinstance(k, dict):
                return
            if k.get("divider"):
                walk(k.get("sub_a"), pth + ("sub_a",))
                walk(k.get("sub_b"), pth + ("sub_b",))
                return
            if door_now and (k.get("front") or "") in choices.DRAWERS:
                keep = ("front", "drawer_n", "drawer_heights", "drawer_box_heights",
                        "drawer_series", "drawer_nl", "drawer_exact", "drawer_free")
                k["behind_from"] = {x: k[x] for x in keep if k.get(x) is not None}
                n = max(1, int(k.get("drawer_n") or 1))
                for x in keep:
                    k.pop(x, None)
                k["drawer_behind"] = True
                h = heights.get(pth, 0.0)
                if n > 1 and h > 0:
                    step = h / n
                    k["drawer_slots"] = [{"start": round(i * step), "height": round(step - 10)}
                                         for i in range(n)]
                was = k["behind_from"]
                if was.get("drawer_nl"):
                    k["drawer_nl"] = was["drawer_nl"]      # the depth stays
                suggestion = self._suggestion_series("behind_door") or was.get("drawer_series")
                if suggestion:
                    k["drawer_series"] = suggestion
            elif not door_now and k.get("drawer_behind") and not k.get("front"):
                back = k.pop("behind_from", None) or {
                    "front": "drawer", "drawer_n": max(1, len(k.get("drawer_slots") or []))}
                for x in ("drawer_behind", "drawer_slots", "drawer_series", "drawer_nl"):
                    k.pop(x, None)
                k.update(back)
                if not k.get("drawer_series"):
                    suggestion = self._suggestion_series(k.get("front") or "drawer")
                    if suggestion:
                        k["drawer_series"] = suggestion
        walk(node.get("sub_a"), tuple(path) + ("sub_a",))
        walk(node.get("sub_b"), tuple(path) + ("sub_b",))

    def _on_front_changed(self, text):
        if not self._sel:
            return
        path    = self._sel["path"]
        node    = self._get_node(path)
        is_sk   = text in choices.DRAWERS
        is_door = text in _DOOR_TYPES
        self._area_door_drawers(node, path, is_door, (node.get("front") or "") in _DOOR_TYPES)
        node["front"] = text or None
        node.pop("drawer_none", None)
        if not (is_sk or is_door):
            node.pop("drawer_n", None)
            node.pop("drawer_heights", None)
            node.pop("drawer_series", None)
            node.pop("drawer_nl", None)
            node.pop("drawer_behind", None)
            node.pop("drawer_box_heights", None)
            node.pop("drawer_slots", None)
        if text != "drawer":
            node.pop("drawer_box_heights", None)
            node.pop("drawer_exact", None)
            node.pop("drawer_free", None)
        if is_sk and not node.get("drawer_series"):
            suggestion = self._suggestion_series("drawer" if text == "drawer" else "inner_drawer")
            if suggestion:
                node["drawer_series"] = suggestion
        self._populate()

    def _on_sk_behind_toggled(self, checked):
        if not self._sel:
            return
        node = self._get_node(self._sel["path"])
        node.pop("drawer_none", None)
        if checked:
            node["drawer_behind"] = True
            if not node.get("drawer_series"):
                suggestion = self._suggestion_series("behind_door")
                if suggestion:
                    node["drawer_series"] = suggestion
        else:
            node.pop("drawer_behind", None)
            node.pop("drawer_series", None)
            node.pop("drawer_nl", None)
            node.pop("drawer_n", None)
            node.pop("drawer_heights", None)
            node.pop("drawer_slots", None)
        self._populate()

    def _on_sk_box_height_changed(self, value):
        if not self._sel:
            return
        node = self._get_node(self._sel["path"])
        n = self._box_all(node)
        node["drawer_box_heights"] = [value] * n if value > 0 else []
        self._built_solo(node)

    @staticmethod
    def _box_all(node):
        """How many boxes the one box height field sets: all with SK
        Eingebaut "gleich", otherwise one."""
        n = int(node.get("drawer_n") or 1)
        if node.get("front") == "drawer" and n > 1 and not node.get("drawer_heights"):
            return n
        return 1

    def _sel_height(self):
        """Height of the selected compartment or range (like the stack rows)."""
        sel = self._sel or {}
        leaf = next((l for l in self._leaves if l.get("path") == sel.get("path")), None)
        if leaf:
            return leaf["z1"] - leaf["z0"]
        div_e = next((d for d in self._dividers if d["path"] == sel.get("path")), None)
        return div_e["bnd_h"] if div_e else self._inner_h

    def _built_solo(self, node):
        """Column "built" of the single drawer Eingebaut (D160)."""
        box = node.get("drawer_box_heights") or []
        h = float(box[0]) if box and box[0] else self._box_auto(self._sel_height())
        exact = bool((node.get("drawer_exact") or [False])[0])
        built_set(self._lbl_sk_built_solo, h, self.box_built(h, exact, "drawer"), exact)
        self._box_max_note(node, [] if box and box[0] else [self._sel_height()])

    def _box_max_note(self, node, auto_fronts):
        """Note below the drawers when a box without its own height ends at the
        maximum (D431). auto_fronts: front heights of the boxes without their
        own value."""
        import actro_calc
        lbl = getattr(self, "_lbl_sk_box_max", None)
        if lbl is None:
            return
        deduction = self._raster()["deduction"]
        at = ((node or {}).get("front") == "drawer"
              and any(actro_calc.box_capped(h, deduction) for h in auto_fronts))
        if at:
            m = float(ES.get("drawer_boxes.box_height_max") or 0)
            lbl.setText(_tr("The box is at most {m} mm high. For more, enter the box height yourself."
                ).replace("{m}", f"{m:.0f}"))
        lbl.setVisible(at)

    def _on_sk_exact_changed(self, idx, at):
        """Tick boxes "Exact height" per drawer, order as drawer_box_heights
        (row 1 = top, D160/D161)."""
        if not self._sel:
            return
        node = self._get_node(self._sel["path"])
        n = max(1, len(self._sk_row_items))
        ex = list(node.get("drawer_exact") or [])
        while len(ex) < max(n, idx + 1):
            ex.append(False)
        ex[idx] = bool(at)
        if any(ex):
            node["drawer_exact"] = ex[:n]
        else:
            node.pop("drawer_exact", None)
        if self._sk_row_items:
            self._built_rows(node)
        else:
            self._built_solo(node)
        self._rebuild_canvas()

    def _on_sk_exact_solo(self, at):
        """Tick box "exakt" at the one box height field: with "gleich" for all."""
        if not self._sel:
            return
        node = self._get_node(self._sel["path"])
        n = self._box_all(node)
        if n <= 1:
            self._on_sk_exact_changed(0, at)
            return
        if at:
            node["drawer_exact"] = [True] * n
        else:
            node.pop("drawer_exact", None)
        self._built_solo(node)
        self._rebuild_canvas()

    def _on_sk_free_changed(self, idx, raster, cb=None):
        """Tick box "Raster" per drawer SK Eingebaut (D176): off = free, the
        drawer sits as computed, not in the 32 system. Order as
        drawer_box_heights (row 1 = top); the lowest one has no tick box."""
        if not self._sel:
            return
        node = self._get_node(self._sel["path"])
        n = max(1, len(self._sk_row_items))
        free = list(node.get("drawer_free") or [])
        while len(free) < max(n, idx + 1):
            free.append(False)
        free[idx] = not raster
        if any(free):
            node["drawer_free"] = free[:n]
        else:
            node.pop("drawer_free", None)
        self._raster_tip(cb)
        self._rebuild_canvas()

    @staticmethod
    def _raster_tip(cb):
        if isinstance(cb, QtWidgets.QCheckBox):
            cb.setToolTip(_tr("On the 32 system")
                          if cb.isChecked() else
                          _tr("Free, not on the 32 system"))

    def _on_sk_slot_add(self):
        if not self._sel:
            return
        node  = self._get_node(self._sel["path"])
        slots = list(node.get("drawer_slots") or [])
        if slots:
            last = slots[-1]
            next_start = int((last.get("start", 0) or 0) + (last.get("height", 200) or 200)
                              + self._cabinet_seam)
        else:
            # First drawer: the same start value as the builder default (distance
            # from bottom), so "+ Add drawer" does not start with
            # start=0 (directly on the compartment bottom edge).
            next_start = int(self._cabinet_from_bottom)
        slots.append({"start": next_start, "height": 200})
        node["drawer_slots"] = slots
        self._populate()

    def _on_sk_slot_remove(self, idx):
        if not self._sel:
            return
        node  = self._get_node(self._sel["path"])
        slots = list(node.get("drawer_slots") or [])
        if 0 <= idx < len(slots):
            slots.pop(idx)
        node["drawer_slots"] = slots
        self._populate()

    def _on_sk_slot_field_changed(self, idx, field, value):
        if not self._sel:
            return
        node  = self._get_node(self._sel["path"])
        slots = list(node.get("drawer_slots") or [])
        if 0 <= idx < len(slots):
            slots[idx] = dict(slots[idx], **{field: value})
            node["drawer_slots"] = slots

    def _on_sk_series_changed(self, idx):
        if not self._sel:
            return
        node  = self._get_node(self._sel["path"])
        series = self._combo_sk_series.currentData()
        if series == ACTRO_NO:
            node.pop("drawer_series", None)
            node.pop("drawer_nl", None)
        else:
            node["drawer_series"] = series
        self._update_sk_nl_combo(restore_nl=node.get("drawer_nl", 0))

    def _update_sk_nl_combo(self, restore_nl=0):
        series = self._combo_sk_series.currentData()
        kind = "drawer"
        if self._sel:
            node  = self._get_node(self._sel["path"])
            front = node.get("front", "")
            if front in _DOOR_TYPES:
                kind = "behind_door"                   # behind a door always Englisch
            else:
                kind = "drawer" if front == "drawer" else "inner_drawer"
        lengths = (fitting_nl_location(series, self._cabinet_lt, self._sk_location(kind))
                   if series != ACTRO_NO else [])
        self._combo_sk_nl.blockSignals(True)
        self._combo_sk_nl.clear()
        for nl in lengths:
            self._combo_sk_nl.addItem(f"{nl} mm")
        if lengths:
            idx = self._combo_sk_nl.findText(f"{restore_nl} mm") if restore_nl else -1
            self._combo_sk_nl.setCurrentIndex(idx if idx >= 0 else len(lengths) - 1)
        self._combo_sk_nl.blockSignals(False)
        self._on_sk_nl_changed(self._combo_sk_nl.currentIndex())

    def _on_sk_nl_changed(self, idx):
        if not self._sel:
            return
        node = self._get_node(self._sel["path"])
        text = self._combo_sk_nl.currentText()
        if text:
            try:
                node["drawer_nl"] = int(text.replace(" mm", "").strip())
            except ValueError:
                node.pop("drawer_nl", None)
        else:
            node.pop("drawer_nl", None)

    def _on_sk_n_changed(self, value):
        if not self._sel:
            return
        path  = self._sel["path"]
        node  = self._get_node(path)
        front = node.get("front", "")
        # Every stackable front (_STACKABLE); since 2026-09-28 also door types
        # (double door stack without a divider board). Door + inner pull-out
        # ("Schublade(n) dahinter") is a SEPARATE scheme (drawer_slots,
        # start+height per drawer instead of count+remainder) and stays untouched.
        is_sk_active = front in _STACKABLE
        if is_sk_active and value == 0:
            if front in choices.DRAWERS:
                # none: kind and settings stay, 1 brings one back
                node["drawer_none"] = True
            self._populate()
            return
        node.pop("drawer_none", None)
        if is_sk_active and not node.get("drawer_heights"):
            kh = [h for h in (node.get("drawer_box_heights") or []) if h]
            if kh and len(set(kh)) == 1 and front == "drawer":
                node["drawer_box_heights"] = [kh[0]] * max(1, value)
            ex = node.get("drawer_exact") or []
            if ex and all(ex):
                node["drawer_exact"] = [True] * max(1, value)
        if is_sk_active:
            if value > 1:
                node["drawer_n"] = value
                # Reset custom heights when count changes
                heights = list(node.get("drawer_heights") or [])
                if len(heights) != value and divider.is_fractions(heights):
                    node["drawer_heights"] = [f"1/{value}"] * value   # stays in fractions
                elif len(heights) != value:
                    node.pop("drawer_heights", None)
            else:
                node.pop("drawer_n", None)
                node.pop("drawer_heights", None)
        self._populate()

    def _sk_heights_kind(self, kind):
        """Equal: all drawers the same height (drawer_heights removed). Size: one
        height per drawer, starts with the same values. Fraction: "1/n" each
        (user 2026-12-04). kind True/False = dim/equal (old radio buttons)."""
        if not self._sel:
            return
        kind = {True: "dim", False: "equal"}.get(kind, kind)
        node = self._get_node(self._sel["path"])
        n = int(node.get("drawer_n") or 1)
        if kind == "fraction":
            if not divider.is_fractions(node.get("drawer_heights")) and n > 1:
                node["drawer_heights"] = [f"1/{n}"] * n
        elif kind == "dim":
            if divider.is_fractions(node.get("drawer_heights")):
                node.pop("drawer_heights", None)
            if not node.get("drawer_heights") and n > 1:
                leaf = next((l for l in self._leaves if l.get("path") == self._sel["path"]), None)
                total_h = (leaf["z1"] - leaf["z0"]) if leaf else self._inner_h
                equal = int(round(total_h / n))
                node["drawer_heights"] = [equal] * (n - 1) + [0]
        else:
            node.pop("drawer_heights", None)
        self._populate()

    def _sk_heights_visible(self):
        """Height rows only with Size; set the switch from the data."""
        if not (self._sel and not self._sk_n_row.isHidden()):   # also borrowed (editor)
            return
        node = self._get_node(self._sel["path"])
        dim = bool(node.get("drawer_heights"))
        (self._rb_sk_dim if dim else self._rb_sk_equal).setChecked(True)
        for rb in (self._rb_sk_equal, self._rb_sk_dim):
            rb.setVisible(int(node.get("drawer_n") or 1) > 1)
        if not dim:
            self._sk_rows_w.setVisible(False)

    def _rebuild_sk_rows(self, n, heights, total_h, box_heights=None, show_box=False):
        """Rebuilds the N height rows for drawer units. With show_box (only
        "SK Eingebaut") additionally an independent box height per row
        (0/empty = like the front height of this row)."""
        for _, rb in self._sk_row_items:
            self._sk_radio_group.removeButton(rb)
        self._sk_row_items = []
        self._sk_box_spinboxes = []
        self._sk_built = []
        lay = self._sk_rows_w.layout()
        while lay.count():
            item = lay.takeAt(0)
            w = item.widget()
            if w:
                w.setParent(None)
                w.deleteLater()
        if n <= 1:
            self._sk_rows_w.setVisible(False)
            return
        frac = divider.is_fractions(heights)
        if frac:
            # fractions of all fronts incl. the gaps (D59 a): mm only shown
            node_ = self._get_node(self._sel["path"]) if self._sel else {}
            gap = self._stack_gap(node_)
            display = divider.heights_resolve(n, heights, total_h - (n - 1) * gap, gap)
        else:
            display = divider.heights_resolve(n, heights, total_h)
        if frac or not heights or len(heights) < n:
            rest_idx = n - 1
        else:
            rest_idx = next((i for i, v in enumerate(heights[:n]) if float(v) == 0), n - 1)
        # if the input no longer fits (cabinet smaller): note per row (D109)
        adjusted = set(divider.heights_adjusted(n, heights, total_h))
        box_heights = box_heights or []
        # Columns with a header (D38, user 2026-11-09: what is front, what is box?)
        # Column widths by content (set below): the page must not get wider
        # than needed because of the "exakt, gebaut" column
        head_lbl, names = [], []
        exact_list = list((self._get_node(self._sel["path"]).get("drawer_exact") or [])
                           if self._sel else [])
        free_list = list((self._get_node(self._sel["path"]).get("drawer_free") or [])
                          if self._sel else [])
        exact_boxes = []
        # one grid instead of rows per drawer: headers and fields stand in
        # columns below each other (D372, user 2026-11-24)
        table = QtWidgets.QWidget()
        grid = QtWidgets.QGridLayout(table)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(4)
        grid.setVerticalSpacing(2)
        lay.addWidget(table)
        z0 = 0
        if show_box:
            # "exakt, gebaut" on two lines: the column is only as wide as the
            # tick box, otherwise the page gets too wide with "Raster" (D176)
            for column, text in ((1, _tr("Front height")), (3, _tr("Box height")), (4, _tr("exact,\nbuilt")),
                                 (5, "Raster")):
                lbl = QtWidgets.QLabel(text)
                lbl.setStyleSheet("font-weight: 600;")
                grid.addWidget(lbl, 0, column)
                head_lbl.append(lbl)
            z0 = 1
        for i in range(n):
            r = z0 + i
            wo = _tr(" (top)") if i == 0 else _tr(" (bottom)") if i == n - 1 else ""
            name = QtWidgets.QLabel(_tr("Dr. {0}{1}:").format(i + 1, wo))
            name._name_column = grid.horizontalSpacing()   # editor: column of the labels
            names.append(name)
            grid.addWidget(name, r, 0)
            sb = _OverridableSpinBox()
            sb.setRange(10, max(10, int(total_h) - 10))
            sb.setSuffix(" mm")
            sb.blockSignals(True)
            sb.setValue(max(10, int(round(display[i]))))
            # Deliberately ALWAYS enabled (also the current remainder row): the
            # user should be able to type every value directly without first moving
            # "remainder" to another row with a click (see memory/user feedback
            # 2026-08-22). Typing into the remainder row lets
            # _on_sk_heights_changed do the redistribution.
            sb.blockSignals(False)
            grid.addWidget(sb, r, 1)
            rb = QtWidgets.QRadioButton("Rest")
            rb.setChecked(i == rest_idx)
            # make the remainder row visible (H2, user 2026-11-09: "SK 2
            # aendert sich mit" looked like a bug); it stays editable
            # (user 2026-08-22: typing there moves the remainder on)
            sb.setPrefix(_tr("Rest ") if i == rest_idx else "")
            self._sk_radio_group.addButton(rb, i)
            grid.addWidget(rb, r, 2)
            if frac:
                # the fraction is typed, the mm follow (no "Rest" row: the last
                # front takes what the fractions leave, D59 a)
                sb.setEnabled(False)
                sb.setPrefix("")
                rb.setVisible(False)
                ed = QtWidgets.QLineEdit(str(heights[i]) if i < len(heights) else "")
                ed.setObjectName(f"sk_fraction_{i + 1}")
                ed.setPlaceholderText("1/3")
                ed.setMaximumWidth(60)
                ed.setToolTip(_tr("Fraction of all fronts, e.g. 1/3 or 2/6. "
                                  "The last front takes the rest."))
                ed.editingFinished.connect(lambda idx=i, e=ed: self._on_sk_fraction_changed(idx, e))
                grid.addWidget(ed, r, 2)
            if show_box:
                sb_k = _OverridableSpinBox()
                sb_k.setRange(0, 3000)
                sb_k.setSuffix(" mm")
                # 0 stays "automatic like front" internally, the display shows
                # the real number (user feedback 2026-08-22)
                sb_k.setSpecialValueText(_tr("{0:.0f} (auto)").format(self._box_auto(display[i])))
                sb_k.blockSignals(True)
                sb_k.setValue(int(box_heights[i]) if i < len(box_heights) else 0)
                sb_k.blockSignals(False)
                sb_k.valueChanged.connect(
                    lambda v, idx=i: self._on_sk_box_heights_changed(idx, v))
                grid.addWidget(sb_k, r, 3)
                self._sk_box_spinboxes.append(sb_k)
                cb_e = exact_box(i < len(exact_list) and exact_list[i])
                cb_e.setObjectName(f"sk_exact_{i + 1}")
                cb_e.toggled.connect(lambda at, idx=i: self._on_sk_exact_changed(idx, at))
                grid.addWidget(cb_e, r, 4)
                exact_boxes.append(cb_e)
                self._sk_built.append((sb, sb_k, cb_e, cb_e))
                # grid per drawer (D176); never the lowest (D157)
                if i < n - 1:
                    cb_r = QtWidgets.QCheckBox()
                    cb_r.setObjectName(f"sk_raster_{i + 1}")
                    cb_r.setChecked(not (i < len(free_list) and free_list[i]))
                    self._raster_tip(cb_r)
                    cb_r.toggled.connect(lambda at, idx=i, c=cb_r: self._on_sk_free_changed(idx, at, c))
                    grid.addWidget(cb_r, r, 5, QtCore.Qt.AlignHCenter)
            if i in adjusted:
                lay.addWidget(_adjusted_note(heights[i]))
            sb.valueChanged.connect(lambda v, idx=i: self._on_sk_heights_changed(edited_idx=idx))
            rb.clicked.connect(self._on_sk_heights_changed)
            self._sk_row_items.append((sb, rb))
        grid.setColumnStretch(6, 1)
        self._sk_rows_w.setVisible(True)
        if self._sel:
            self._built_rows(self._get_node(self._sel["path"]))

    def _built_rows(self, node=None):
        """Column "built" of the stacked drawers Eingebaut (D160)."""
        auto = []
        for sb, sb_k, cb_e, lbl in getattr(self, "_sk_built", []):
            h = float(sb_k.value()) or self._box_auto(sb.value())
            if not sb_k.value():
                auto.append(sb.value())
            built_set(lbl, h, self.box_built(h, cb_e.isChecked(), "drawer"),
                          cb_e.isChecked())
        if node is None and self._sel:
            node = self._get_node(self._sel["path"])
        self._box_max_note(node, auto)

    def _on_sk_box_heights_changed(self, idx, value):
        if not self._sel:
            return
        node   = self._get_node(self._sel["path"])
        n      = len(self._sk_row_items)
        box = list(node.get("drawer_box_heights") or [])
        while len(box) < n:
            box.append(0)
        if idx < len(box):
            box[idx] = value
        node["drawer_box_heights"] = box
        self._built_rows(node)

    def _on_sk_fraction_changed(self, idx, ed):
        """A fraction typed into a drawer row (user 2026-12-04): stored as
        "p/q"; a wrong entry is marked and not stored."""
        if not self._sel:
            return
        node = self._get_node(self._sel["path"])
        heights = list(node.get("drawer_heights") or [])
        f = divider.fraction(ed.text())
        if f is None or idx >= len(heights):
            ed.setStyleSheet("border: 1px solid #c0392b;")
            return
        ed.setStyleSheet("")
        text = f"{f[0]}/{f[1]}"
        if heights[idx] == text:
            return
        heights[idx] = text
        node["drawer_heights"] = heights
        self._populate()

    def _on_sk_heights_changed(self, edited_idx=None):
        if not self._sel:
            return
        path = self._sel["path"]
        node = self._get_node(path)
        n    = len(self._sk_row_items)
        if n == 0:
            return
        rest_idx = self._sk_radio_group.checkedId()
        if rest_idx < 0:
            rest_idx = n - 1
        if edited_idx is not None and edited_idx == rest_idx:
            # The user typed directly into the (so far current) remainder row
            # instead of first marking another row as remainder with a radio button;
            # the remainder moves on automatically, so exactly one row stays "the
            # remainder" (see memory/user feedback 2026-08-22: before, you always had
            # to click somewhere else first before the wanted value was editable).
            rest_idx = (n - 1) if rest_idx != n - 1 else max(0, n - 2)
            rb_new = self._sk_radio_group.button(rest_idx)
            if rb_new:
                rb_new.setChecked(True)
        heights = [0 if i == rest_idx else sb.value()
                  for i, (sb, _) in enumerate(self._sk_row_items)]
        node["drawer_heights"] = heights
        # Update the remainder row display (live preview of the computed
        # remainder); all rows stay enabled on purpose, see _rebuild_sk_rows.
        leaf    = next((l for l in self._leaves if l.get("path") == path), None)
        total_h = (leaf["z1"] - leaf["z0"]) if leaf else self._inner_h
        actual  = _compute_sk_heights(n, heights, total_h)
        for i, (sb, _) in enumerate(self._sk_row_items):
            sb.setPrefix(_tr("Rest ") if i == rest_idx else "")
            if i == rest_idx:
                sb.blockSignals(True)
                sb.setValue(max(10, int(round(actual[i]))))
                sb.blockSignals(False)
            # Update the box placeholder text ("wie Front") to the current front
            # height of this row; otherwise it gets stale as soon as (especially)
            # the remainder row height is recomputed without the rows being rebuilt
            # completely.
            if i < len(self._sk_box_spinboxes):
                self._sk_box_spinboxes[i].setSpecialValueText(
                    _tr("{0:.0f} mm (auto)").format(self._box_auto(actual[i])))
        self._built_rows(node)
        self._rebuild_canvas()

    def _remove(self):
        if not (self._sel and self._sel["type"] == "divider"):
            return
        path = self._sel["path"]
        node = self._get_node(path)
        if not node.get("divider"):
            return
        node["divider"] = None
        node.pop("sub_a", None)
        node.pop("sub_b", None)
        self._sel = None
        self._populate()
        self._select_path(path)            # the compartment that stays


# ── Hilfsfunktion ─────────────────────────────────────────────────────────────

def _edge_spin(default):
    """Edge band thickness in 0.1 mm steps like in the cabinet tab (e.g. a
    0.4 mm paper edge); used to be whole mm only (user 2026-11-08)."""
    sb = QtWidgets.QDoubleSpinBox()
    sb.setRange(0.0, 20.0)
    sb.setDecimals(1)
    sb.setSingleStep(0.1)
    sb.setSuffix(" mm")
    sb.setValue(default)
    return sb


def _setback_spin(value, i):
    """Setback of a divider: -1 = default from the setting (shows
    "Vorgabe (x mm)"), otherwise its own value."""
    try:
        import FreeCAD
        import interior_builder
        doc = FreeCAD.ActiveDocument
        default = interior_builder.divider_setback_default(doc)[i]
    except Exception:
        default = 0.0
    sb = _mm_spin(-1, 500, -1 if value is None else int(round(float(value))))
    sb.setSpecialValueText(_tr("Default ({0} mm)").format(f"{default:g}"))
    sb.setObjectName("setback_front" if i == 0 else "setback_back")
    return sb


def _mm_spin(min_v, max_v, default):
    sb = QtWidgets.QSpinBox()
    sb.setRange(min_v, max_v)
    sb.setSuffix(" mm")
    sb.setValue(default)
    return sb
