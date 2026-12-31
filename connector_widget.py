"""
connector_widget.py - graphical connector widget for the editor's connector
view "Verbinder": 2D front view to scale (real side/bottom/top panels as
bars, cabinet thickness) with clickable joints for ALL joint
categories: corners, divider side/divider board (interior tree
dividers), shelf/loose shelf supports. Each one already brings its own
position from the builder (additionally, see connectors.py/
CabinetFeature._connector_parts). Like interior_dialog.py's _Canvas
pattern (click selects, detail panel edits). The list below the drawing
is a fallback for a future joint type without "pos".

Round N3 (D60/D61): instead of coloured dots the view draws every
connector in its real shape and size (connector_section); a click zooms
to the joint and shows the dimensions there, a click beside it/Esc/"Alle
Verbinder" shows everything again. Own values: a small ↺ next to the
connector.

Changes are ONLY collected in the local self._overrides dict (never
written directly to a FreeCAD object). The editor passes
get_overrides_json() to its model (editor_panels.py), which writes in the
editor's transaction. Every field has its own reset button ("↺"), which
removes the individual override for EXACTLY this field (not the whole
joint_id) and shows the category/type default again.
"""

import json

try:
    from PySide2 import QtWidgets, QtCore, QtGui
except ImportError:
    from PySide6 import QtWidgets, QtCore, QtGui

import settings as ES
import choices
import connectors
import connector_catalog
import connector_section
import i18n

_tr = i18n.translator("connector_widget")

_M = 20                                   # margin of the drawing area (px)
# Click area: drawn connector plus this much margin (user
# 2026-11-10: corners "feel really small")
_CLICK_TOLERANCE_PX = 20
_BUTTON_PX = 22                  # round ↺ button in the drawing
_C_BG     = QtGui.QColor(250, 245, 235)
_C_FRAME  = QtGui.QColor(50, 50, 50)
_C_BOTTOM_BEAM = QtGui.QColor(120, 120, 120)   # adjustable shelf: thin, dashed


class _Canvas(QtWidgets.QWidget):
    """Delegates paintEvent/mousePressEvent to the ConnectorWidget owner
    (same pattern as interior_dialog._Canvas)."""

    def __init__(self, owner):
        super().__init__(owner)
        self._owner = owner
        self.setMinimumHeight(140)
        self.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Expanding)
        self.setFocusPolicy(QtCore.Qt.ClickFocus)
        self.setMouseTracking(True)

    def paintEvent(self, event):
        p = QtGui.QPainter(self)
        self._owner._paint(p, self.width(), self.height())
        p.end()

    def mousePressEvent(self, event):
        self._owner._mouse_press(event.x(), event.y(), self.width(), self.height())

    def mouseMoveEvent(self, event):
        self._owner._mouse_move(event.x(), event.y(), self.width(), self.height())

    def leaveEvent(self, event):
        self._owner._mouse_move(-1000, -1000, self.width(), self.height())

    def resizeEvent(self, event):
        button = getattr(self._owner, "_btn_whole", None)
        if button is not None:
            button.move(8, 8)
        super().resizeEvent(event)

    def keyPressEvent(self, event):
        # Esc: back to the whole cabinet
        if event.key() == QtCore.Qt.Key_Escape and self._owner._zoom is not None:
            self._owner._zoom_from()
            event.accept()
            return
        super().keyPressEvent(event)


class _Detail(QtWidgets.QWidget):
    """Area around the selected joint with dimensions, below the fields
    in the task panel (W4, user 2026-11-24: instead of zooming the big
    drawing). Paints with the owner, only with its area."""

    def __init__(self, owner, part="main"):
        super().__init__()
        self._owner = owner
        # "beside": the section through the dowel beside a screw/Minifix,
        # below the first one (user 2026-12-27)
        self._part = part
        self.setObjectName("connector_detail" if part == "main" else "connector_detail_dowel")
        self.setMinimumHeight(300)     # Minifix/Cabineo: cup depth readable (user 2026-11-24)
        self.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Fixed)

    def sizeHint(self):
        return QtCore.QSize(300, 320)

    def paintEvent(self, event):
        o = self._owner
        joint = o._current_joint()
        o._section_part = self._part
        try:
            window = o._cut_out(joint) if joint is not None and joint.get("pos") is not None else None
        finally:
            o._section_part = "main"
        p = QtGui.QPainter(self)
        if window is None:
            p.end()
            return
        old = o._zoom
        o._zoom, o._in_detail, o._section_part = window, True, self._part
        try:
            o._paint(p, self.width(), self.height())
        finally:
            o._zoom, o._in_detail, o._section_part = old, False, "main"
            p.end()


_C_HOLE   = QtGui.QColor(255, 255, 255)
_C_PART   = QtGui.QColor(110, 110, 110)
_C_DIM   = QtGui.QColor(60, 60, 60)
# Zoom to a joint: show at least this much cabinet (mm)
# Area around a joint: 90 mm was too close (user 2026-11-11)
_ZOOM_MIN_MM = 220.0
# Detail below the fields (W4): tight around the connector, some margin for the dimensions
_DETAIL_MIN_MM = 30.0
# Field around a joint without a connector (selection frame, click), mm
_WITHOUT_FIELD_MM = 8.0
_DETAIL_MARGIN_MM = 3.0


class ConnectorWidget(QtWidgets.QWidget):
    """
    Interface:
      set_context(joints, width, height, depth, overrides_json)
      get_overrides_json() -> str
    joints: list of dicts {"joint_id", "label", "category", "pos": (x,z)|None}
    """

    # Name of the selected joint (or None); the cabinet editor shows
    # it in its breadcrumb (navigation round)
    selection_changed = QtCore.Signal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._joints   = []
        self._b        = 0.0
        self._h        = 0.0
        self._depth    = 0.0
        self._s        = 19.0
        self._panels   = {}
        self._plinth   = 0.0          # below the cabinet bottom, like the front drawing
        self._outlines  = {}           # {board: [(x, z)]} real outline (D429)
        self._overrides = {}
        self._sel      = None
        self._section_part = "main"   # detail of the dowel: "beside" (_Detail)
        # Zoom to the selected joint (x0, z0, x1, z1 in mm), None =
        # whole cabinet (N3, D60: connectors in the drawing instead of dots)
        self._zoom     = None

        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)

        self._hover = None
        self._hover_button = None

        self._canvas = _Canvas(self)
        layout.addWidget(self._canvas, stretch=2)

        # The back button sits IN the drawing at the top left (no jump in
        # the layout); own stylesheet, because the FreeCAD theme otherwise
        # shrinks the height (like the tiles, round L)
        self._btn_whole = QtWidgets.QPushButton(_tr("‹ All connectors"), self._canvas)
        self._btn_whole.setObjectName("connector_whole")
        self._btn_whole.setCursor(QtCore.Qt.PointingHandCursor)
        high = max(28, QtGui.QFontMetrics(self._btn_whole.font()).height() + 12)
        self._btn_whole.setStyleSheet(
            "QPushButton { min-height: %dpx; padding: 0 12px; }" % high)
        self._btn_whole.clicked.connect(self._zoom_from)
        self._btn_whole.adjustSize()
        self._btn_whole.move(8, 8)
        self._btn_whole.setVisible(False)

        self._lbl_info = QtWidgets.QLabel(_tr(
            "Click a joint: its settings are on the right, below them the detail with dimensions."
            ))
        self._lbl_info.setWordWrap(True)
        self._lbl_info.setStyleSheet("color:#444; padding:2px 4px;")
        layout.addWidget(self._lbl_info)

        self._list_not_spatial = QtWidgets.QListWidget()
        self._list_not_spatial.setMaximumHeight(90)
        self._list_not_spatial.itemClicked.connect(self._on_list_click)
        layout.addWidget(self._list_not_spatial)

        self._panel = QtWidgets.QGroupBox(_tr("Selected joint"))
        # hidden it keeps its space: the drawing no longer jumps when
        # clicking (problem 2026-08-26 "Rescaling")
        sp = self._panel.sizePolicy()
        sp.setRetainSizeWhenHidden(True)
        self._panel.setSizePolicy(sp)
        self._panel.setVisible(False)
        outer = QtWidgets.QVBoxLayout(self._panel)

        self._lbl_sel = QtWidgets.QLabel("")
        f = self._lbl_sel.font()
        f.setBold(True)
        self._lbl_sel.setFont(f)
        self._lbl_sel.setWordWrap(True)
        outer.addWidget(self._lbl_sel)
        form = QtWidgets.QGridLayout()
        outer.addLayout(form)

        self._combo_typ = QtWidgets.QComboBox()
        for text, value in choices.items(choices.CONNECTOR_TYPE):
            self._combo_typ.addItem(text, value)
        self._combo_typ.currentIndexChanged.connect(
            lambda _i: self._on_field_changed("type", self._combo_typ.currentData()))
        _lbl_typ = QtWidgets.QLabel(_tr("Type:"))
        _typ_reset = self._reset_btn("type")
        form.addWidget(_lbl_typ, 1, 0)
        form.addWidget(self._combo_typ, 1, 1)
        form.addWidget(_typ_reset, 1, 2)
        # adjustable shelf: always shelf supports, no choice (D421)
        self._typ_row = (_lbl_typ, self._combo_typ, _typ_reset)

        # Size per type (N1, connector_catalog); without a choice by board thickness
        self._combo_size = QtWidgets.QComboBox()
        self._combo_size.setObjectName("connector_size")
        self._combo_size.currentTextChanged.connect(
            lambda v: v and self._on_field_changed("size", v))
        self._lbl_size = QtWidgets.QLabel(_tr("Size:"))
        self._size_reset = self._reset_btn("size")
        form.addWidget(self._lbl_size, 7, 0)
        form.addWidget(self._combo_size, 7, 1)
        form.addWidget(self._size_reset, 7, 2)
        self._lbl_warning = QtWidgets.QLabel("")
        self._lbl_warning.setObjectName("connector_warning")
        self._lbl_warning.setWordWrap(True)
        self._lbl_warning.setStyleSheet("color: #c04020;")
        form.addWidget(self._lbl_warning, 8, 0, 1, 3)

        # Minifix: housing drilled from inside or outside (customer request,
        # user 2026-11-10)
        self._combo_drill_side = QtWidgets.QComboBox()
        self._combo_drill_side.setObjectName("connector_drill_side")
        self._combo_drill_side.addItem(_tr("Inner face"), "inner")
        self._combo_drill_side.addItem(_tr("Outer face"), "outer")
        self._combo_drill_side.currentIndexChanged.connect(
            lambda i: self._on_field_changed("drill_side", self._combo_drill_side.itemData(i)))
        self._lbl_drill_side = QtWidgets.QLabel(_tr("Housing from:"))
        self._drill_side_reset = self._reset_btn("drill_side")
        form.addWidget(self._lbl_drill_side, 9, 0)
        form.addWidget(self._combo_drill_side, 9, 1)
        form.addWidget(self._drill_side_reset, 9, 2)

        # Guide value "distance in between" (D439): gives the count per length
        self._sb_guide = QtWidgets.QDoubleSpinBox()
        self._sb_guide.setObjectName("connector_guide")
        self._sb_guide.setRange(20, 2000)
        self._sb_guide.setSuffix(" mm")
        self._sb_guide.valueChanged.connect(lambda v: self._on_field_changed("guide_mm", v))
        self._lbl_guide = QtWidgets.QLabel(_tr("Distance between about:"))
        self._rw_reset = self._reset_btn("guide_mm")
        form.addWidget(self._lbl_guide, 10, 0)
        form.addWidget(self._sb_guide, 10, 1)
        form.addWidget(self._rw_reset, 10, 2)
        # the real distance, read only (D62)
        self._lbl_between = QtWidgets.QLabel(_tr("Actual distance:"))
        self._value_between = QtWidgets.QLabel("")
        self._value_between.setObjectName("connector_between")
        form.addWidget(self._lbl_between, 12, 0)
        form.addWidget(self._value_between, 12, 1)

        self._sb_count = QtWidgets.QSpinBox()
        self._sb_count.setRange(1, 12)
        self._sb_count.valueChanged.connect(lambda v: self._on_field_changed("count", v))
        _lbl_count = QtWidgets.QLabel(_tr("Count:"))
        _at_reset = self._reset_btn("count")
        form.addWidget(_lbl_count, 2, 0)
        form.addWidget(self._sb_count, 2, 1)
        form.addWidget(_at_reset, 2, 2)

        self._sb_front = QtWidgets.QDoubleSpinBox()
        self._sb_front.setRange(0, 5000)
        self._sb_front.setSuffix(" mm")
        self._sb_front.valueChanged.connect(lambda v: self._on_field_changed("distance_front_mm", v))
        self._lbl_front = QtWidgets.QLabel(_tr("Distance front:"))
        _vo_reset = self._reset_btn("distance_front_mm")
        form.addWidget(self._lbl_front, 3, 0)
        form.addWidget(self._sb_front, 3, 1)
        form.addWidget(_vo_reset, 3, 2)

        self._sb_back = QtWidgets.QDoubleSpinBox()
        self._sb_back.setRange(0, 5000)
        self._sb_back.setSuffix(" mm")
        self._sb_back.valueChanged.connect(lambda v: self._on_field_changed("distance_back_mm", v))
        self._lbl_back = QtWidgets.QLabel(_tr("Distance back:"))
        _hi_reset = self._reset_btn("distance_back_mm")
        form.addWidget(self._lbl_back, 4, 0)
        form.addWidget(self._sb_back, 4, 1)
        form.addWidget(_hi_reset, 4, 2)

        # Shelf supports: count and position are set by the hole row (D417),
        # a note instead of the fields
        self._count_rows = (_lbl_count, self._sb_count, _at_reset,
                               self._lbl_front, self._sb_front, _vo_reset,
                               self._lbl_back, self._sb_back, _hi_reset)
        self._text_hole_row = _tr(
            "The pins sit in the hole row, one at the front and one at the back. You set the distances in the "
            "settings under Connectors."
            )
        # glue only (D432): the same note space instead of the fields
        self._text_without = _tr("Without connector. No hole.")
        self._text_glue = _tr("Glued only. No hole. The part drawing shows the glue symbol.")
        self._lbl_hole_row = QtWidgets.QLabel(self._text_hole_row)
        self._lbl_hole_row.setObjectName("connector_hole_row_note")
        self._lbl_hole_row.setWordWrap(True)
        self._lbl_hole_row.setStyleSheet("color: #666;")
        self._lbl_hole_row.setVisible(False)
        form.addWidget(self._lbl_hole_row, 2, 0, 1, 3)
        # fewer connectors than set (share rule D437)
        self._lbl_share = QtWidgets.QLabel("")
        self._lbl_share.setObjectName("connector_share_note")
        self._lbl_share.setWordWrap(True)
        self._lbl_share.setStyleSheet("color: #666;")
        self._lbl_share.setVisible(False)
        form.addWidget(self._lbl_share, 13, 0, 1, 3)   # below "Actual distance"

        # "Dowel / screw": tick boxes Dübel and Schraube, each with its size;
        # Minifix: "mit Dübel" (user 2026-12-27, E1-E7)
        self._cb_dowel = QtWidgets.QCheckBox(_tr("Dowel"))
        self._cb_dowel.setObjectName("connector_dowel")
        self._cb_dowel.toggled.connect(lambda v: self._on_tick("dowel", bool(v)))
        self._dowel_reset = self._reset_btn("dowel")
        form.addWidget(self._cb_dowel, 14, 1)
        form.addWidget(self._dowel_reset, 14, 2)
        self._combo_dowel_size = QtWidgets.QComboBox()
        self._combo_dowel_size.setObjectName("connector_dowel_size")
        self._combo_dowel_size.addItems(connector_catalog.sizes("dowel"))
        self._combo_dowel_size.currentTextChanged.connect(
            lambda v: v and self._on_field_changed("dowel_size", v))
        self._lbl_dowel_size = QtWidgets.QLabel(_tr("Dowel size:"))
        _ds_reset = self._reset_btn("dowel_size")
        form.addWidget(self._lbl_dowel_size, 15, 0)
        form.addWidget(self._combo_dowel_size, 15, 1)
        form.addWidget(_ds_reset, 15, 2)
        self._cb_screw = QtWidgets.QCheckBox(_tr("Screw"))
        self._cb_screw.setObjectName("connector_screw")
        self._cb_screw.toggled.connect(lambda v: self._on_tick("screw", bool(v)))
        _sc_reset = self._reset_btn("screw")
        form.addWidget(self._cb_screw, 16, 1)
        form.addWidget(_sc_reset, 16, 2)
        self._combo_screw_size = QtWidgets.QComboBox()
        self._combo_screw_size.setObjectName("connector_screw_size")
        self._combo_screw_size.addItems(connector_catalog.sizes("screw"))
        self._combo_screw_size.currentTextChanged.connect(
            lambda v: v and self._on_field_changed("screw_size", v))
        self._lbl_screw_size = QtWidgets.QLabel(_tr("Screw size:"))
        _ss_reset = self._reset_btn("screw_size")
        form.addWidget(self._lbl_screw_size, 17, 0)
        form.addWidget(self._combo_screw_size, 17, 1)
        form.addWidget(_ss_reset, 17, 2)
        self._sb_dowel_distance = QtWidgets.QDoubleSpinBox()
        self._sb_dowel_distance.setObjectName("connector_dowel_distance")
        self._sb_dowel_distance.setRange(5, 500)
        self._sb_dowel_distance.setSuffix(" mm")
        self._sb_dowel_distance.valueChanged.connect(
            lambda v: self._on_field_changed("dowel_distance_mm", v))
        self._lbl_dowel_distance = QtWidgets.QLabel(_tr("Dowel distance:"))
        self._lbl_dowel_distance.setToolTip(_tr("From the middle of the connector to the middle of the dowel."))
        _dd_reset = self._reset_btn("dowel_distance_mm")
        form.addWidget(self._lbl_dowel_distance, 18, 0)
        form.addWidget(self._sb_dowel_distance, 18, 1)
        form.addWidget(_dd_reset, 18, 2)
        self._dowel_tick_row = (self._cb_dowel, self._dowel_reset)
        self._dowel_size_row = (self._lbl_dowel_size, self._combo_dowel_size, _ds_reset)
        self._screw_tick_row = (self._cb_screw, _sc_reset)
        self._screw_size_row = (self._lbl_screw_size, self._combo_screw_size, _ss_reset)
        self._dowel_distance_row = (self._lbl_dowel_distance, self._sb_dowel_distance, _dd_reset)

        self._combo_height_mode = QtWidgets.QComboBox()
        for mode in connectors.HEIGHT_MODES:
            self._combo_height_mode.addItem(_tr(connectors.HEIGHT_MODES_LABEL[mode]), mode)
        self._combo_height_mode.currentIndexChanged.connect(self._on_height_mode_changed)
        self._lbl_height_mode = QtWidgets.QLabel(_tr("Height position in the board:"))
        _hm_reset = self._reset_btn("height_mode")
        form.addWidget(self._lbl_height_mode, 5, 0)
        form.addWidget(self._combo_height_mode, 5, 1)
        form.addWidget(_hm_reset, 5, 2)

        self._sb_height_value = QtWidgets.QDoubleSpinBox()
        self._sb_height_value.setRange(0, 200)
        self._sb_height_value.setSuffix(" mm")
        self._sb_height_value.valueChanged.connect(lambda v: self._on_field_changed("height_value_mm", v))
        self._lbl_height_value = QtWidgets.QLabel(_tr("Height value:"))
        _hw_reset = self._reset_btn("height_value_mm")
        form.addWidget(self._lbl_height_value, 6, 0)
        form.addWidget(self._sb_height_value, 6, 1)
        form.addWidget(_hw_reset, 6, 2)

        # The "height position in the board" rows are a corner/structure
        # connector concept (position in the cross section of the opposite panel)
        # and make no sense for an adjustable shelf on 32 system holes; hidden
        # for category=="shelf" (type/count/distance stay; later maybe own
        # shelf support types (glass shelf, hidden) come here).
        self._height_row = (self._lbl_height_mode, self._combo_height_mode, _hm_reset,
                             self._lbl_height_value, self._sb_height_value, _hw_reset)

        # Detail of the selected joint below the fields (W4); with a dowel
        # beside the screw/Minifix a second one through the dowel below it
        # (user 2026-12-27), each with a title
        self._lbl_detail = QtWidgets.QLabel("")
        self._lbl_detail.setStyleSheet("color:#444;")
        outer.addWidget(self._lbl_detail)
        self._detail = _Detail(self)
        outer.addWidget(self._detail)
        self._lbl_detail_dowel = QtWidgets.QLabel("")
        self._lbl_detail_dowel.setStyleSheet("color:#444;")
        outer.addWidget(self._lbl_detail_dowel)
        self._detail_dowel = _Detail(self, "beside")
        outer.addWidget(self._detail_dowel)
        # free height at the bottom, not between the rows: otherwise the
        # detail slides down and gets cut off (user 2026-11-25)
        outer.addStretch(1)

        layout.addWidget(self._panel)
        # Fix the panel height: showing/hiding the "height position" rows
        # (slim editor for adjustable shelves) must NOT reflow the layout,
        # otherwise the canvas above rescales on every click (user report
        # 2026-09-08 "svg jumping in size, rescaling w/h ratio").
        # the dowel detail only with a dowel: not part of the fixed height
        for w in (self._lbl_detail, self._lbl_detail_dowel, self._detail_dowel):
            w.setVisible(False)
        self._panel.setMinimumHeight(self._panel.sizeHint().height())

    def _reset_btn(self, field):
        btn = QtWidgets.QPushButton("↺")
        btn.setToolTip(_tr("Reset to the category/type default"))
        btn.setFixedWidth(28)
        btn.clicked.connect(lambda: self._on_field_reset(field))
        return btn

    # ── Public API ────────────────────────────────────────────────────────

    def set_context(self, joints, width, height, depth, overrides_json, cabinet_thickness=19.0,
                     panels=None, depths=None):
        self._joints = joints
        # Depth position of the boards (connectors.depths_ranges): positions from
        # the front/back edge of the joint instead of the whole cabinet depth
        self._depths = depths or {}
        self._b, self._h, self._depth = float(width), float(height), float(depth)
        self._s = float(cabinet_thickness)
        self._panels = panels if panels is not None else {
            "side_left": (0, 0, self._s, self._h),
            "side_right": (self._b - self._s, 0, self._b, self._h),
            "bottom": (0, 0, self._b, self._s),
            "top": (0, self._h - self._s, self._b, self._h),
        }
        try:
            self._overrides = json.loads(overrides_json) if overrides_json else {}
        except (ValueError, TypeError):
            self._overrides = {}
        self._sel = None
        self._zoom = None
        self._btn_whole.setVisible(False)
        self._fill_list_not_spatial()
        self._panel.setVisible(False)
        self._canvas.update()
        self.selection_changed.emit(None)

    def get_overrides_json(self):
        return json.dumps(self._overrides, ensure_ascii=False)

    # ── List (non-spatial joints) ────────────────────────────────────────

    def _fill_list_not_spatial(self):
        self._list_not_spatial.clear()
        for j in self._joints:
            if j.get("pos") is None:
                item = QtWidgets.QListWidgetItem(j["label"])
                item.setData(QtCore.Qt.UserRole, j["joint_id"])
                self._list_not_spatial.addItem(item)
        # An empty box between drawing and detail panel looked like a
        # broken/empty element (bug 2026-08-26). Since every joint type brings
        # its own position, this list is normally empty; only visible when
        # there really is something to show (fallback for a future joint type
        # without "pos").
        has_entries = self._list_not_spatial.count() > 0
        self._list_not_spatial.setVisible(has_entries)

    def _on_list_click(self, item):
        self._select(item.data(QtCore.Qt.UserRole))

    # ── Drawing ───────────────────────────────────────────────────────────

    def _scale(self, cw, ch):
        """ONE shared scale for X and Z (not two independent ones,
        compare interior_dialog._scale: THERE it is deliberate, because the
        area should fit the canvas exactly; here it was a bug: a 600x720mm
        cabinet was stretched to e.g. a 550x430px canvas rectangle and looked
        wider than high, although it really is not; user report 2026-08-26
        "height gets adjusted, width didn't"). Also centred (off_x/off_y),
        since the drawing no longer fills the whole canvas with an unequal
        aspect ratio."""
        margin = 6 if getattr(self, "_in_detail", False) else _M
        avail_w = max(1.0, cw - 2 * margin)
        avail_h = max(1.0, ch - 2 * margin)
        if self._zoom is None:
            # whole cabinet exactly like the front drawing (front_view.
            # _FrontFace._location): plinth included, bottom left, no
            # jump when switching front <-> connectors (user 2026-11-11)
            sk = max(0.0, float(self._plinth or 0.0))
            s = min(avail_w / max(1.0, self._b), avail_h / max(1.0, self._h + sk))
            return s, float(_M), _M + sk * s
        x0, z0, x1, z1 = self._zoom
        s = min(avail_w / max(1.0, x1 - x0), avail_h / max(1.0, z1 - z0))
        off_x = margin + (avail_w - (x1 - x0) * s) / 2 - x0 * s
        off_y = margin + (avail_h - (z1 - z0) * s) / 2 - z0 * s
        return s, off_x, off_y

    def _to_px(self, x_mm, z_mm, s, off_x, off_y, ch):
        return off_x + x_mm * s, (ch - off_y) - z_mm * s

    def _spatial_joints(self):
        return [j for j in self._joints if j.get("pos") is not None]

    def _paint(self, p, cw, ch):
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        p.fillRect(0, 0, cw, ch, self.palette().window())
        if self._b <= 0 or self._h <= 0:
            return
        scale, off_x, off_y = self._scale(cw, ch)

        def R(x0_mm, z0_mm, x1_mm, z1_mm):
            px0, py0 = self._to_px(x0_mm, z1_mm, scale, off_x, off_y, ch)
            px1, py1 = self._to_px(x1_mm, z0_mm, scale, off_x, off_y, ch)
            return QtCore.QRectF(px0, py0, px1 - px0, py1 - py0)

        def P(points):
            return QtGui.QPolygonF([QtCore.QPointF(*self._to_px(x_, z_, scale, off_x, off_y, ch))
                                    for x_, z_ in points])

        # Interior fill (rough approximation of the interior, only for the
        # background: the real panel bars below paint over the edges exactly,
        # here only the full outer outline should not be coloured).
        s = max(0.0, min(self._s, self._b / 2 - 1, self._h / 2 - 1))
        p.fillRect(R(s, s, self._b - s, self._h - s), _C_BG)

        # Real panels as bars: side left/right/bottom/top come from
        # connectors.panel_geometry() (respects CornerJointTopLeft/TopRight/
        # BottomLeft/BottomRight: side through/bottom through, see
        # geometry_builder._side_z_h/_bottom_x) instead of a fixed assumption
        # (bug 2026-08-26: before, sides were always drawn full + bottom/top
        # full, whatever was painted last "won" visually at the corner,
        # regardless of the real construction, but with "side through"
        # (default) the SIDES run through).
        p.setPen(QtGui.QPen(QtGui.QColor(90, 60, 20), 1))
        p.setBrush(QtGui.QColor(175, 135, 80))
        # Boards with a real outline (sloped top, D429) as a polygon
        outlines = getattr(self, "_outlines", None) or {}
        for name, beam in self._panels.items():
            if name in outlines:
                p.drawPolygon(P(outlines[name]))
            else:
                p.drawRect(R(*beam))
        for name, outline in outlines.items():
            if name not in self._panels:
                p.drawPolygon(P(outline))

        # Divider side/divider board (interior tree dividers; bug
        # 2026-08-26: they were missing completely here, only dot markers without
        # a visible panel behind them) bring their own extent directly
        # in the "beam" field (from the builder, see interior_builder.py).
        # Two joints each (top/bottom or left/right) share the same
        # beam, hence deduplicated by divider name.
        divider_beam = {}      # fixed structure (divider side/board): full
        bottom_beam = {}        # adjustable shelf (loose/fixed shelf): thin
        for j in self._spatial_joints():
            if j.get("beam") is not None:
                target = (bottom_beam if j.get("category") == "shelf"
                        else divider_beam)
                target[j["joint_id"].split("::")[0]] = j["beam"]
        for beam in divider_beam.values():
            p.drawRect(R(*beam))

        # Adjustable shelves: thinner, dashed bar (no fill), clearly
        # separated visually from the fixed structure (full brown bar).
        pen_bb = QtGui.QPen(_C_BOTTOM_BEAM, 1, QtCore.Qt.DashLine)
        p.setPen(pen_bb)
        p.setBrush(QtCore.Qt.NoBrush)
        for beam in bottom_beam.values():
            p.drawRect(R(*beam))

        p.setPen(QtGui.QPen(_C_FRAME, 2))
        p.setBrush(QtCore.Qt.NoBrush)
        p.drawRect(R(0, 0, self._b, self._h))

        # Connectors in real shape and size instead of coloured dots (D60):
        # holes/grooves dashed, the connector grey. The front view is itself
        # a section, connector_section already delivers the shapes at the
        # right place.
        # larger in the detail (user 2026-11-24: dimensions hard to read)
        font = QtGui.QFont("Sans", 10 if getattr(self, "_in_detail", False) else 8)
        p.setFont(font)
        fm = QtGui.QFontMetrics(font)
        style = {"hole": (QtGui.QPen(_C_FRAME, 1, QtCore.Qt.DashLine), QtGui.QBrush(_C_HOLE)),
                "part": (QtGui.QPen(_C_PART.darker(140), 1), QtGui.QBrush(_C_PART))}
        marking = self.palette().highlight().color()
        for j in self._spatial_joints():
            cut = self._cut_for(j)
            # without a connector ("none", "glue only"): nothing to draw, but
            # selection and hover at the place of the joint (user 2026-11-26)
            shapes = cut["shapes"] if cut else []
            for kind in ("hole", "part"):
                pen, brush = style[kind]
                p.setPen(pen)
                p.setBrush(brush)
                for f in shapes:
                    if f["kind"] == kind:
                        if f.get("poly"):
                            p.drawPolygon(P(f["poly"]))     # gekippt (D429)
                        else:
                            p.drawRect(R(*f["rect"]))
            box = self._box_from(j, cut)
            if j["joint_id"] == self._hover and j["joint_id"] != self._sel:
                p.setPen(QtGui.QPen(marking, 1, QtCore.Qt.DotLine))
                p.setBrush(QtCore.Qt.NoBrush)
                p.drawRect(R(*box).adjusted(-4, -4, 4, 4))
            if j["joint_id"] == self._sel:
                # red, easy to see; no frame in the detail (user 2026-11-24)
                if not getattr(self, "_in_detail", False):
                    # the whole corner, not only the connector, with some space
                    frame = R(*box)
                    if j.get("pos") is not None:
                        px, pz = j["pos"]
                        frame = frame.united(R(px, pz, px, pz))
                    p.setPen(QtGui.QPen(QtGui.QColor(210, 30, 30), 2))
                    p.setBrush(QtCore.Qt.NoBrush)
                    p.drawRect(frame.adjusted(-12, -12, 12, 12))
                if self._zoom is not None and shapes:
                    self._dims_paint(p, shapes, R, fm)
            if self._overrides.get(self._target(j["joint_id"])) and not getattr(self, "_in_detail", False):
                # own values (D61): round ↺ button, click = back to the
                # global values (user 2026-11-10: too small, did not work)
                k = self._button_rect(R(*box), cw, ch)
                active = j["joint_id"] == self._hover_button
                p.setPen(QtGui.QPen(_C_DIM, 1))
                p.setBrush(marking.lighter(170) if active else QtGui.QColor(255, 255, 255))
                p.drawEllipse(k)
                kf = QtGui.QFont(font)
                kf.setPointSize(11)
                p.setFont(kf)
                p.drawText(k, QtCore.Qt.AlignCenter, "↺")
                p.setFont(font)

    def _dims_paint(self, p, shapes, R, fm):
        """Dimension lines of the selected joint (only in the zoom)."""
        p.setPen(QtGui.QPen(_C_DIM, 1))
        p.setBrush(QtCore.Qt.NoBrush)
        # Texts not on top of each other and not on the connector (user
        # 2026-11-24: cup depth of the Minifix not readable)
        occupied = [R(*f["rect"]) for f in shapes if f["kind"] in ("part", "hole")]
        # also the dimension lines themselves (user 2026-11-24: text on the line)
        for f in shapes:
            if f["kind"] == "dim":
                a_ = R(f["p0"][0], f["p0"][1], f["p0"][0], f["p0"][1]).topLeft()
                b_ = R(f["p1"][0], f["p1"][1], f["p1"][0], f["p1"][1]).topLeft()
                occupied.append(QtCore.QRectF(a_, b_).normalized().adjusted(-3, -3, 3, 3))
        texts = []
        for f in shapes:
            if f["kind"] != "dim":
                continue
            a = R(f["p0"][0], f["p0"][1], f["p0"][0], f["p0"][1]).topLeft()
            b = R(f["p1"][0], f["p1"][1], f["p1"][0], f["p1"][1]).topLeft()
            p.drawLine(a, b)
            vertical = abs(a.x() - b.x()) < abs(a.y() - b.y())
            for q in (a, b):
                if vertical:
                    p.drawLine(QtCore.QPointF(q.x() - 3, q.y()), QtCore.QPointF(q.x() + 3, q.y()))
                else:
                    p.drawLine(QtCore.QPointF(q.x(), q.y() - 3), QtCore.QPointF(q.x(), q.y() + 3))
            m = QtCore.QPointF((a.x() + b.x()) / 2, (a.y() + b.y()) / 2)
            width = (fm.horizontalAdvance(f["text"]) if hasattr(fm, "horizontalAdvance")
                      else fm.width(f["text"]))
            high = fm.height()
            # Places for the text (top left corner), the first free one wins
            # 5 px distance: its own line (3 px wide) does not get in the way
            if vertical:
                places = [(m.x() + 5, m.y() - high / 2), (m.x() - 5 - width, m.y() - high / 2)]
                for n in (1, 2, 3):
                    places += [(m.x() + 5 + n * (width + 4), m.y() - high / 2),
                             (m.x() - 5 - width - n * (width + 4), m.y() - high / 2)]
            else:
                places = [(m.x() - width / 2, m.y() - 5 - high), (m.x() - width / 2, m.y() + 5)]
                for n in (1, 2, 3):
                    places += [(m.x() - width / 2, m.y() - 5 - high - n * high),
                             (m.x() - width / 2, m.y() + 5 + n * high)]
            space = None
            for x, y in places:
                r = QtCore.QRectF(x - 1, y, width + 2, high)
                if not any(r.intersects(t) for t in texts + occupied):
                    space = r
                    break
            space = space or QtCore.QRectF(places[0][0] - 1, places[0][1], width + 2, high)
            texts.append(space)
            p.drawText(QtCore.QPointF(space.x() + 1, space.y() + fm.ascent()), f["text"])

    @staticmethod
    def _button_rect(corner, cw, ch):
        """Round reset button at the top right of the connector, kept in the picture."""
        d = _BUTTON_PX
        x = min(max(corner.right() + 4, 2), cw - d - 2)
        y = min(max(corner.top() - d - 2, 2), ch - d - 2)
        return QtCore.QRectF(x, y, d, d)

    def _buttons(self, cw, ch):
        """{joint_id: reset button in px} for joints with own values."""
        scale, off_x, off_y = self._scale(cw, ch)
        out = {}
        for j in self._spatial_joints():
            if not self._overrides.get(self._target(j["joint_id"])):   # only own values, not the default
                continue
            x0, z0, x1, z1 = self._box_from(j, self._cut_for(j))
            l, o = self._to_px(x0, z1, scale, off_x, off_y, ch)
            r, u = self._to_px(x1, z0, scale, off_x, off_y, ch)
            out[j["joint_id"]] = self._button_rect(QtCore.QRectF(l, o, r - l, u - o), cw, ch)
        return out

    def _button_hits(self, px_x, px_y):
        cw, ch = self._canvas.width(), self._canvas.height()
        for jid, k in self._buttons(cw, ch).items():
            if k.adjusted(-4, -4, 4, 4).contains(QtCore.QPointF(px_x, px_y)):
                return jid
        return None

    def _joint_reset(self, joint_id):
        """Delete all own values of a joint: global values."""
        self._overrides.pop(self._target(joint_id), None)
        if joint_id == self._sel:
            joint = self._current_joint()
            self._widgets_from_resolve_fill(joint["category"])
            self._details_update()
        self._canvas.update()

    def _box_from(self, joint, cut):
        """Outline of the joint: holes and connector; without any
        ("none", "glue only") a small field around its place."""
        shapes = cut["shapes"] if cut else []
        if any(f["kind"] in ("hole", "part") for f in shapes):
            return self._box(shapes)
        x, z = joint.get("pos") or (0.0, 0.0)
        r = _WITHOUT_FIELD_MM
        return (x - r, z - r, x + r, z + r)

    @staticmethod
    def _box(shapes):
        """Outline of holes and connector (without boards and dimensions)."""
        rs = [f["rect"] for f in shapes if f["kind"] in ("hole", "part")]
        if not rs:
            return (0.0, 0.0, 0.0, 0.0)
        return (min(r[0] for r in rs), min(r[1] for r in rs),
                max(r[2] for r in rs), max(r[3] for r in rs))

    # ── Mouse / selection ─────────────────────────────────────────────────

    def _hits(self, px_x, px_y, cw, ch):
        """Joint under the mouse pointer: distance to the drawn connector
        (0 = on it), at most _CLICK_TOLERANCE_PX."""
        scale, off_x, off_y = self._scale(cw, ch)
        next_, next_dist = None, None
        for j in self._spatial_joints():
            x0, z0, x1, z1 = self._box_from(j, self._cut_for(j))
            l, o = self._to_px(x0, z1, scale, off_x, off_y, ch)
            r, u = self._to_px(x1, z0, scale, off_x, off_y, ch)
            dx = max(l - px_x, 0.0, px_x - r)
            dy = max(o - px_y, 0.0, px_y - u)
            dist = (dx * dx + dy * dy) ** 0.5
            if dist <= _CLICK_TOLERANCE_PX and (next_dist is None or dist < next_dist):
                next_, next_dist = j["joint_id"], dist
        return next_

    def _mouse_move(self, px_x, px_y, cw, ch):
        if self._b <= 0 or self._h <= 0:
            return
        button = self._button_hits(px_x, px_y)
        jid = None if button else self._hits(px_x, px_y, cw, ch)
        self._canvas.setCursor(QtCore.Qt.PointingHandCursor if (jid or button)
                               else QtCore.Qt.ArrowCursor)
        self._canvas.setToolTip(_tr("Reset to the global values") if button else "")
        if jid != self._hover or button != self._hover_button:
            self._hover, self._hover_button = jid, button
            self._canvas.update()

    def _mouse_press(self, px_x, px_y, cw, ch):
        if self._b <= 0 or self._h <= 0:
            return
        self._canvas.setFocus()
        button = self._button_hits(px_x, px_y)
        if button:
            self._joint_reset(button)
            return
        next_ = self._hits(px_x, px_y, cw, ch)
        if next_ is None and self._zoom is not None:
            # Click beside it in the zoom: back to the whole cabinet, selection stays
            self._zoom_from()
            return
        self._select(next_)

    def _anchor(self, joint):
        """Click point of a joint: middle of the drawn connector."""
        x0, z0, x1, z1 = self._box_from(joint, self._cut_for(joint))
        if x1 > x0 or z1 > z0:
            return (x0 + x1) / 2.0, (z0 + z1) / 2.0
        return joint["pos"]

    def _zoom_from(self):
        self._zoom = None
        self._btn_whole.setVisible(False)
        self._canvas.update()

    def _details_update(self):
        self._detail.update()
        self._detail_dowel.update()

    def _cut_out(self, joint):
        """(x0, z0, x1, z1) in mm around a joint, None without a drawing.
        Tight around the connector including dimensions (user 2026-11-24: in
        the detail the dimensions were hard to read, too much board visible)."""
        cut = self._cut_for(joint)
        if not cut:
            return None
        # only connectors and dimensions, not the board pieces (they are
        # at least 60 mm long and kept the detail far away)
        x0, z0, x1, z1 = connector_section.window(
            [f for f in cut["shapes"] if f["kind"] != "board"])
        mx, mz = (x0 + x1) / 2.0, (z0 + z1) / 2.0
        hb = max(x1 - x0 + 2 * _DETAIL_MARGIN_MM, _DETAIL_MIN_MM) / 2.0
        hh = max(z1 - z0 + 2 * _DETAIL_MARGIN_MM, _DETAIL_MIN_MM) / 2.0
        return (mx - hb, mz - hh, mx + hb, mz + hh)

    def _zoom_on(self, joint):
        """No more zoom in the big drawing (W4): the detail below the fields
        shows the joint large."""
        self._details_update()

    def _select(self, joint_id):
        self._sel = joint_id
        if joint_id is None:
            self._zoom_from()
            self._panel.setVisible(False)
            self.selection_changed.emit(None)
            return
        joint = next(j for j in self._joints if j["joint_id"] == joint_id)
        self._lbl_sel.setText(joint["label"])
        self.selection_changed.emit(joint["label"])
        self._panel.setVisible(True)
        self._widgets_from_resolve_fill(joint["category"])
        self._detail.setVisible(joint.get("pos") is not None)
        self._details_update()
        self._canvas.update()

    def _current_joint(self):
        if self._sel is None:
            return None
        return next(j for j in self._joints if j["joint_id"] == self._sel)

    def _target(self, joint_id):
        """Under which id the values of a joint are stored: rails share them
        with their corner (D116, user 2026-11-11: Clamex on the front rail
        must also apply to the back one)."""
        j = next((j for j in self._joints if j["joint_id"] == joint_id), {})
        return j.get("inherits") or joint_id

    def _share(self, joint_id):
        """Is the count typed in at this joint (or its corner)?
        Then it stays, otherwise it follows the guide value (D438/D439)."""
        return {"count_own": "count" in (self._overrides.get(self._target(joint_id)) or {})}

    def _typ_selected(self, joint_id):
        """Type chosen at this joint itself (not from the default)?"""
        return "type" in (self._overrides.get(self._target(joint_id)) or {})

    def _override_for(self, joint_id):
        """Values of a joint (rails: those of their corner) on top of the
        cabinet default (W6)."""
        j = next((j for j in self._joints if j["joint_id"] == joint_id), {})
        return connectors.with_standard(self._overrides, self._target(joint_id),
                                      j.get("category", "cabinet"))

    def _widgets_from_resolve_fill(self, category):
        entry = self._override_for(self._sel)
        j = self._current_joint() or {}
        values = connectors.resolve_from_override(entry, category, self._s,
                                               mitre=bool(j.get("mitre")),
                                               typ_selected=self._typ_selected(self._sel), **self._share(self._sel))
        for w in self._height_row + self._typ_row:
            w.setVisible(category != "shelf")
        for w in (self._combo_typ, self._sb_count, self._sb_front, self._sb_back,
                  self._combo_height_mode, self._sb_height_value, self._combo_size,
                  self._combo_drill_side, self._sb_guide, self._cb_dowel,
                  self._sb_dowel_distance, self._combo_dowel_size, self._cb_screw,
                  self._combo_screw_size):
            w.blockSignals(True)
        chosen = values.get("family") or values["type"]
        self._combo_typ.setCurrentIndex(max(0, self._combo_typ.findData(chosen)))
        # "Dowel / screw": its sizes in the tick box rows
        names = [] if values.get("family") else connector_catalog.sizes(values["type"])
        self._combo_size.clear()
        self._combo_size.addItems(names)
        self._combo_size.setCurrentText(values.get("size", ""))
        for w in (self._lbl_size, self._combo_size, self._size_reset):
            w.setVisible(bool(names))
        # Face names by the position of the board (corner inner/outer, middle
        # right/left or bottom/top, D70)
        joint = self._current_joint()
        inner, outer = connector_section.sides_names(
            joint, connector_section.location(joint, self._panels, self._s, self._h, self._joints,
                                   depths=self._depths))
        self._combo_drill_side.setItemText(0, _tr(inner[0].upper() + inner[1:]))
        self._combo_drill_side.setItemText(1, _tr(outer[0].upper() + outer[1:]))
        corner = inner == _tr("Inner face")
        for i in range(self._combo_height_mode.count()):
            mode = self._combo_height_mode.itemData(i)
            if mode == "distance_from_bottom":
                text = _tr("Distance from the inner face") if corner else _tr("Distance from ") + inner
            elif mode == "distance_from_top":
                text = _tr("Distance from the outer face") if corner else _tr("Distance from ") + outer
            else:
                text = connectors.HEIGHT_MODES_LABEL[mode]
            self._combo_height_mode.setItemText(i, _tr(text))
        idx = self._combo_drill_side.findData(values.get("drill_side", "inner"))
        self._combo_drill_side.setCurrentIndex(max(0, idx))
        for w in (self._lbl_drill_side, self._combo_drill_side, self._drill_side_reset):
            w.setVisible(values["type"] in ("minifix", "cabineo"))
        family = bool(values.get("family"))
        minifix = values["type"] == "minifix"
        dowel, screw = bool(values.get("dowel")), bool(values.get("screw"))
        self._cb_dowel.setText(_tr("Dowel") if family else _tr("with dowel"))
        self._cb_dowel.setChecked(dowel)
        self._cb_screw.setChecked(screw)
        self._sb_dowel_distance.setValue(float(values.get("dowel_distance_mm") or 15.0))
        self._combo_dowel_size.setCurrentText(values.get("dowel_size") or "8x40")
        self._combo_screw_size.setCurrentText(values.get("screw_size") or "4x50")
        # Titles of the details; the dowel detail only with a dowel beside it
        beside = connector_catalog.with_dowel(values)
        part = connector_catalog.label(values["type"])
        self._lbl_detail.setText(f"{part} {values.get('size', '')}".strip() if beside else "")
        self._lbl_detail.setVisible(beside)
        self._lbl_detail_dowel.setText(_tr("Dowel {0} ({1:g} mm beside it)").format(
            values.get("dowel_size", ""), float(values.get("dowel_distance_mm") or 0)) if beside else "")
        for w in (self._lbl_detail_dowel, self._detail_dowel):
            w.setVisible(beside)
        # rows by type; a tick box only greys its fields out (hiding them made
        # the panel jump when unticking, user 2026-12-27)
        for row, show, on in ((self._dowel_tick_row, family or minifix, True),
                              (self._dowel_size_row, family or minifix, dowel),
                              (self._screw_tick_row, family, True),
                              (self._screw_size_row, family, screw),
                              (self._dowel_distance_row, family or minifix, dowel and (screw or minifix))):
            for w in row:
                w.setVisible(show)
                w.setEnabled(on)
        cut = self._cut_shapes(values)
        warning = cut["warning"] if cut else values.get("warning")
        # Connectors from both sides of the same board (D70)
        warning = warning or self._collisions().get(self._sel)
        self._lbl_warning.setText(warning or "")
        self._lbl_warning.setVisible(bool(warning))
        row = connector_catalog.hole_row(values["type"])
        without = connector_catalog.without(values["type"])
        for w in self._count_rows + (self._lbl_guide, self._sb_guide, self._rw_reset):
            w.setVisible(not row and not without)
        for w in self._height_row:
            w.setVisible(category != "shelf" and not without)
        self._lbl_hole_row.setText(
            self._text_glue if connector_catalog.glue(values["type"])
            else self._text_without if without else self._text_hole_row)
        self._lbl_hole_row.setVisible(row or without)
        joint = next((j for j in self._joints if j["joint_id"] == self._sel), None)
        lg = (connector_section.location(joint, self._panels, self._s, self._h, self._joints,
                                    depths=self._depths) if joint else None)
        locations, _ = connector_section.positions(values, lg, self._depth)
        # standing rail: the joint runs in the height (round X)
        across = bool(lg and lg.get("across"))
        self._lbl_front.setText(_tr("Distance bottom:") if across else _tr("Distance front:"))
        self._lbl_back.setText(_tr("Distance top:") if across else _tr("Distance back:"))
        # Count: how many really sit there; typed in it stays (D438),
        # otherwise it follows the guide value and the length (D439)
        self._sb_count.setValue(max(1, len(locations)))
        own = bool(values.get("count_own"))
        self._sb_guide.setValue(float(values.get("guide_mm") or 150.0))
        self._sb_guide.setEnabled(not own)
        note = (not row and not without and own)
        self._lbl_share.setText(_tr(
            "Count set by hand. ↺ at count: it follows the distance again.") if note else "")
        self._lbl_share.setVisible(bool(note))
        between = len(locations) >= 2 and not row
        self._value_between.setText(
            "{0:g} mm".format(round(locations[1] - locations[0], 1)) if between else "")
        for w in (self._lbl_between, self._value_between):
            w.setVisible(between)
        self._sb_front.setValue(float(values.get("distance_front_mm", 0.0)))
        self._sb_back.setValue(float(values.get("distance_back_mm", 0.0)))
        idx = self._combo_height_mode.findData(values["height_mode"])
        self._combo_height_mode.setCurrentIndex(idx if idx >= 0 else 0)
        self._sb_height_value.setValue(float(values["height_value_mm"]))
        # Height only where the type allows it (Minifix: the system sets it)
        free = values.get("height_free", True)
        self._combo_height_mode.setEnabled(free)
        self._sb_height_value.setEnabled(free and values["height_mode"] != "centred")
        tip = (_tr("Position of the connector in the thickness of the butting board. Inner face = the side "
                   "towards the interior."
                        ) if free
                else _tr("With {0} the system sets the height.").format(connector_catalog.label(values["type"])))
        for w in (self._combo_height_mode, self._sb_height_value):
            w.setToolTip(tip)
        for w in (self._combo_typ, self._sb_count, self._sb_front, self._sb_back,
                  self._combo_height_mode, self._sb_height_value, self._combo_size,
                  self._combo_drill_side, self._sb_guide, self._cb_dowel,
                  self._sb_dowel_distance, self._combo_dowel_size, self._cb_screw,
                  self._combo_screw_size):
            w.blockSignals(False)

    def _cut_for(self, joint, values=None):
        """Shapes of a joint in cabinet coordinates; None without boards
        (position of the boards: connector_section.location, the same as in 3D)."""
        if joint.get("kink"):
            # Mitre at the kink (D434): own section across the mitre
            if values is None:
                values = connectors.resolve_from_override(
                    self._override_for(joint["joint_id"]), joint["category"], self._s,
                    mitre=True, typ_selected=self._typ_selected(joint["joint_id"]), **self._share(joint["joint_id"]))
            return connector_section.kink_cut(values, joint["kink"])
        lg = connector_section.location(joint, self._panels, self._s, self._h, self._joints,
                                   depths=self._depths)
        if lg is None:
            return None
        if values is None:
            values = connectors.resolve_from_override(
                self._override_for(joint["joint_id"]), joint["category"], self._s,
                mitre=bool(joint.get("mitre")), typ_selected=self._typ_selected(joint["joint_id"]), **self._share(joint["joint_id"]))
        part = self._section_part if joint.get("joint_id") == self._sel else "main"
        return connector_section.cut_in_cabinet(values, lg, part)

    def _collisions(self):
        """{joint_id: text} for connectors whose holes meet in the same
        board (connector_section.collisions)."""
        entries = []
        for j in self._spatial_joints():
            # Shelf support hole rows often go through or from both sides
            if j.get("category") == "shelf":
                continue
            values = connectors.resolve_from_override(
                self._override_for(j["joint_id"]), j["category"], self._s,
                mitre=bool(j.get("mitre")), typ_selected=self._typ_selected(j["joint_id"]), **self._share(j["joint_id"]))
            entries.append((j["joint_id"], j.get("label", j["joint_id"]), values,
                              connector_section.location(j, self._panels, self._s, self._h,
                                                    self._joints, depths=self._depths)))
        return connector_section.collisions(entries, self._depth)

    def _cut_shapes(self, values):
        """Section of the selected joint (for the warning)."""
        joint = self._current_joint()
        return self._cut_for(joint, values) if joint else None

    def _on_field_changed(self, field, value):
        if self._sel is None:
            return
        target = self._target(self._sel)
        entry = dict(self._overrides.get(target, {}))
        entry[field] = value
        self._overrides[target] = entry
        joint = self._current_joint()
        self._widgets_from_resolve_fill(joint["category"])
        self._details_update()
        self._canvas.update()

    def _on_tick(self, field, value):
        """Dübel / Schraube tick box. Unticking the last of both: the joint
        becomes "without connector" (user 2026-12-27, E1 b)."""
        if self._sel is None:
            return
        values = connectors.resolve_from_override(self._override_for(self._sel), "cabinet", self._s)
        other = "screw" if field == "dowel" else "dowel"
        if values.get("family") and not value and not values.get(other):
            target = self._target(self._sel)
            entry = {k: v for k, v in self._overrides.get(target, {}).items()
                     if k not in ("dowel", "screw")}
            self._overrides[target] = entry
            self._on_field_changed("type", connector_catalog.WITHOUT)
            return
        self._on_field_changed(field, value)

    def _on_height_mode_changed(self, index):
        mode = self._combo_height_mode.itemData(index)
        self._on_field_changed("height_mode", mode)

    def _on_field_reset(self, field):
        if self._sel is None:
            return
        target = self._target(self._sel)
        entry = dict(self._overrides.get(target, {}))
        entry.pop(field, None)
        if entry:
            self._overrides[target] = entry
        else:
            self._overrides.pop(target, None)
        joint = self._current_joint()
        self._widgets_from_resolve_fill(joint["category"])
        self._details_update()
        self._canvas.update()
