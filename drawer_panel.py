"""
drawer_panel.py - Qt task panel to create/edit a drawer.
"""

import choices
import FreeCAD
import FreeCADGui

try:
    from PySide2 import QtWidgets, QtCore
except ImportError:
    from PySide6 import QtWidgets, QtCore

import settings as ES
from drawer_feature import (
    create_drawer,
    ACTRO_NO,
    compute_box_depth, fitting_nominal_lengths, max_nominal_length,
)
import i18n

_tr = i18n.translator("drawer_panel")


class DrawerTaskPanel:
    """
    obj=None  -> create a new drawer
    obj=<obj> -> edit an existing drawer
    """

    def __init__(self, obj=None):
        self.obj = obj
        self.form = self._build_form()

    def _build_form(self):
        widget = QtWidgets.QWidget()
        widget.setWindowTitle(
            _tr("New drawer") if self.obj is None
            else _tr("Edit drawer – {0}").format(self.obj.Label)
        )

        root   = QtWidgets.QVBoxLayout(widget)
        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        inner  = QtWidgets.QWidget()
        layout = QtWidgets.QFormLayout(inner)
        layout.setFieldGrowthPolicy(QtWidgets.QFormLayout.AllNonFixedFieldsGrow)
        scroll.setWidget(inner)
        root.addWidget(scroll)

        # ── Typ ───────────────────────────────────────────────────────
        layout.addRow(self._heading(_tr("Construction")))
        self.combo_typ = QtWidgets.QComboBox()
        for text, value in choices.items(choices.DRAWER_KIND):
            self.combo_typ.addItem(text, value)
        self.combo_typ.currentIndexChanged.connect(self._on_typ_changed)
        layout.addRow(_tr("Type:"), self.combo_typ)
        layout.addRow(self._separator())

        # ── Hettich Actro 5D ──────────────────────────────────────────
        layout.addRow(self._heading("Hettich Actro 5D"))

        self.combo_series = QtWidgets.QComboBox()
        for text, value in choices.items(choices.ACTRO_SERIES):
            self.combo_series.addItem(text, value)
        self.combo_series.currentIndexChanged.connect(self._on_series_changed)
        layout.addRow(_tr("Series:"), self.combo_series)

        # cabinet depth for filtering (0 = not given)
        self.sb_kor = QtWidgets.QSpinBox()
        self.sb_kor.setRange(0, 2000)
        self.sb_kor.setValue(0)
        self.sb_kor.setSuffix(" mm")
        self.sb_kor.setSpecialValueText(_tr("– not given"))
        self.sb_kor.valueChanged.connect(self._on_kor_changed)
        self.sb_kor.setEnabled(False)
        layout.addRow(_tr("Cabinet depth (filter):"), self.sb_kor)

        self.combo_nl = QtWidgets.QComboBox()
        self.combo_nl.setEnabled(False)
        self.combo_nl.currentIndexChanged.connect(self._update_depth_label)
        layout.addRow(_tr("Nominal length:"), self.combo_nl)

        # info: max nominal length for the cabinet depth entered
        self.lbl_max_nl = QtWidgets.QLabel("–")
        self.lbl_max_nl.setStyleSheet("color: #666666; font-style: italic;")
        self._lbl_max_nl_key = QtWidgets.QLabel(_tr("Max. NL (theoretical):"))
        layout.addRow(self._lbl_max_nl_key, self.lbl_max_nl)

        # computed box depth (info label)
        self.lbl_kt = QtWidgets.QLabel("–")
        self.lbl_kt.setStyleSheet("font-weight: bold; color: #0055aa;")
        self._lbl_kt_key = QtWidgets.QLabel(_tr("Box depth (drawer):"))
        layout.addRow(self._lbl_kt_key, self.lbl_kt)
        layout.addRow(self._separator())

        # ── Dimensions ────────────────────────────────────────────────
        layout.addRow(self._heading(_tr("Dimensions")))
        self.sb_width = self._mm_spin(100, 2000, 500)
        self.sb_height  = self._mm_spin(60,  600,  150)
        self.sb_height.valueChanged.connect(self._update_height_info)

        self.cb_exact = QtWidgets.QCheckBox(_tr("Force exact height"))
        self.cb_exact.toggled.connect(self._update_height_info)

        self.lbl_height_info = QtWidgets.QLabel("–")
        self.lbl_height_info.setStyleSheet("color: #666666; font-style: italic;")

        # manual depth (only visible without Actro)
        self.sb_depth  = self._mm_spin(100, 1000, 450)
        self._lbl_depth_key = QtWidgets.QLabel(_tr("Depth (mm):"))

        layout.addRow(_tr("Width (mm):"), self.sb_width)
        layout.addRow(_tr("Height (mm):"),   self.sb_height)
        layout.addRow("",             self.cb_exact)
        layout.addRow("",             self.lbl_height_info)
        layout.addRow(self._lbl_depth_key, self.sb_depth)
        layout.addRow(self._separator())

        # ── Material ──────────────────────────────────────────────────
        layout.addRow(self._heading("Material"))
        self.sb_wall  = self._mm_spin(6,  30, ES.get("drawer_boxes.wall_thickness"))
        self.sb_bottom = self._mm_spin(4,  20, ES.get("drawer_boxes.bottom_thickness"))
        self.sb_bottom_h  = self._mm_spin(4,  50, ES.get("drawer_boxes.bottom_height_built_in"))
        self.sb_groove   = self._mm_spin(3,  15, ES.get("drawer_boxes.groove_depth"))
        self.sb_wall.valueChanged.connect(self._on_wall_changed)
        self.sb_bottom.valueChanged.connect(self._on_bottom_changed)
        self.sb_bottom_h.valueChanged.connect(self._on_bottom_changed)
        layout.addRow(_tr("Wall thickness (mm):"),      self.sb_wall)
        layout.addRow(_tr("Bottom thickness (mm):"),     self.sb_bottom)
        layout.addRow(_tr("Bottom groove from below (mm):"),    self.sb_bottom_h)
        layout.addRow(_tr("Groove depth (mm):"),        self.sb_groove)
        layout.addRow(self._separator())

        # ── Finger joints ─────────────────────────────────────────────
        layout.addRow(self._heading(_tr("Box finger joints")))
        self.sb_zt = self._mm_spin(8,  30, ES.get("drawer_boxes.finger_pitch"))
        self.sb_zt.valueChanged.connect(self._update_height_info)
        # first finger: built-in = BH + BT (computed, read only)
        #               inner    = free to set
        self.sb_z1 = self._mm_spin(8,  50, ES.get("drawer_boxes.first_finger"))
        self._lbl_z1_key = QtWidgets.QLabel(_tr("First finger (mm):"))
        self.lbl_z1_info = QtWidgets.QLabel("–")
        self.lbl_z1_info.setStyleSheet("color: #666666; font-style: italic;")
        self._lbl_z1_info_key = QtWidgets.QLabel(_tr("First finger:"))
        layout.addRow(_tr("Finger pitch (mm):"), self.sb_zt)
        layout.addRow(self._lbl_z1_key,      self.sb_z1)
        layout.addRow(self._lbl_z1_info_key, self.lbl_z1_info)

        # ── Fill in when editing ──────────────────────────────────────
        if self.obj is not None:
            self._prefill()

        # initialise the Z1 display (built-in = computed, inner = editable)
        self._update_z1_display()
        # initialise the height info
        self._update_height_info()

        return widget

    # ── Actro-Logik ──────────────────────────────────────────────────

    def _on_series_changed(self):
        has_actro = self.combo_series.currentIndex() > 0
        self.combo_nl.setEnabled(has_actro)
        self.sb_kor.setEnabled(has_actro)
        # show/hide the manual depth
        self._lbl_depth_key.setVisible(not has_actro)
        self.sb_depth.setVisible(not has_actro)
        # show/hide the info labels
        self._lbl_max_nl_key.setVisible(has_actro)
        self.lbl_max_nl.setVisible(has_actro)
        self._lbl_kt_key.setVisible(has_actro)
        self.lbl_kt.setVisible(has_actro)
        if has_actro:
            self._update_nl_combo(restore_nl=0)
        else:
            self.combo_nl.clear()
            self.lbl_kt.setText("–")

    def _on_kor_changed(self):
        if self.combo_series.currentIndex() > 0:
            self._update_nl_combo(restore_nl=self._current_nl())

    def _on_wall_changed(self):
        if self.combo_series.currentIndex() > 0:
            self._update_nl_combo(restore_nl=self._current_nl())
        self._update_depth_label()

    def _on_bottom_changed(self):
        """BT or BH changed -> update the Z1 display for built-in + the height info."""
        self._update_z1_display()
        self._update_height_info()

    def _update_height_info(self):
        """
        Shows under the height spin box:
          exact=False -> "Eff. height: 144mm (−13mm fitted to the finger joints)"
          exact=True  -> "Letzter Zinken: 10mm (von 12mm ZT)"  or  "Zinken passen exakt"
        """
        H   = self.sb_height.value()
        ZT  = self.sb_zt.value()
        typ = self.combo_typ.currentData()
        BH  = self.sb_bottom_h.value()
        BT  = self.sb_bottom.value()
        Z1  = BH + BT if typ == "drawer" else self.sb_z1.value()

        # simulate the effective height (like _finger_joints without exact)
        y = Z1
        while y + ZT <= H:
            y += ZT
        h_eff  = y          # height with exact=False
        rest   = H - y      # remainder for the cut finger

        if self.cb_exact.isChecked():
            if rest == 0:
                self.lbl_height_info.setText(_tr("Finger joints fit exactly ✓"))
                self.lbl_height_info.setStyleSheet("color: #007700; font-style: italic;")
            else:
                self.lbl_height_info.setText(
                    _tr("Last finger: {0}mm  (instead of {1}mm pitch)").format(rest, ZT)
                )
                self.lbl_height_info.setStyleSheet("color: #aa5500; font-style: italic;")
        else:
            if rest == 0:
                self.lbl_height_info.setText(_tr("Finger joints fit exactly ✓"))
                self.lbl_height_info.setStyleSheet("color: #007700; font-style: italic;")
            else:
                self.lbl_height_info.setText(
                    _tr("Eff. height: {0}mm  (−{1}mm, finger joints adjusted)").format(h_eff, rest)
                )
                self.lbl_height_info.setStyleSheet("color: #666666; font-style: italic;")

    def _update_z1_display(self):
        """
        Built-in: Z1 = BH + BT (computed, shown read only).
        Inner:    Z1 free to edit.
        """
        typ = self.combo_typ.currentData()
        built_in = (typ == "drawer")
        # built-in: show the info label, hide the spin box
        self._lbl_z1_key.setVisible(not built_in)
        self.sb_z1.setVisible(not built_in)
        self._lbl_z1_info_key.setVisible(built_in)
        self.lbl_z1_info.setVisible(built_in)
        if built_in:
            z1_eff = self.sb_bottom_h.value() + self.sb_bottom.value()
            self.lbl_z1_info.setText(
                f"{z1_eff} mm  (BH {self.sb_bottom_h.value()} + BT {self.sb_bottom.value()})"
            )

    def _on_typ_changed(self):
        typ = self.combo_typ.currentData()
        # only adjust automatically when creating
        if self.obj is None:
            if typ == "inner_drawer":
                self.sb_z1.setValue(17)
                self.sb_bottom_h.setValue(29)
                self.sb_bottom.setValue(9)
            else:
                self.sb_bottom_h.setValue(14)
                self.sb_bottom.setValue(9)
        # Z1: computed for built-in, editable for inner
        self._update_z1_display()
        self._update_height_info()
        # recompute the nominal length filter and depth if Actro is active
        if self.combo_series.currentIndex() > 0:
            self._update_nl_combo(restore_nl=self._current_nl())
        self._update_depth_label()

    def _update_nl_combo(self, restore_nl=0):
        """Fills combo_nl from series, cabinet depth and kind."""
        series  = self.combo_series.currentData()
        kor    = self.sb_kor.value()
        typ    = self.combo_typ.currentData()
        wall   = self.sb_wall.value()

        lengths = fitting_nominal_lengths(series, kor, typ, wall)

        self.combo_nl.blockSignals(True)
        self.combo_nl.clear()
        for nl in lengths:
            self.combo_nl.addItem(f"{nl} mm")

        if lengths:
            # restore the previous choice, else the largest
            idx = self.combo_nl.findText(f"{restore_nl} mm") if restore_nl else -1
            self.combo_nl.setCurrentIndex(idx if idx >= 0 else len(lengths) - 1)

        self.combo_nl.blockSignals(False)
        self._update_depth_label()

    def _current_nl(self):
        """Returns the chosen nominal length as int (0 = no Actro)."""
        if self.combo_series.currentIndex() == 0:
            return 0
        text = self.combo_nl.currentText()
        if not text:
            return 0
        try:
            return int(text.replace(" mm", "").strip())
        except ValueError:
            return 0

    def _update_depth_label(self):
        """Updates the info labels for max nominal length and computed box depth."""
        typ  = self.combo_typ.currentData()
        wall = self.sb_wall.value()
        kor  = self.sb_kor.value()

        # max nominal length (only if a cabinet depth is given)
        if kor > 0 and self.combo_series.currentIndex() > 0:
            nl_max = max_nominal_length(kor, typ, wall)
            if typ == "drawer":
                formula_max = f"{kor} − 5"
            else:
                formula_max = f"{kor} − 5 − {wall}"
            self.lbl_max_nl.setText(f"{nl_max:.0f} mm  ({formula_max})")
        else:
            self.lbl_max_nl.setText("–")

        # box depth
        nl = self._current_nl()
        if nl == 0:
            self.lbl_kt.setText("–")
            return
        kt = compute_box_depth(nl, typ, wall)
        if typ == "drawer":
            formula = f"{nl} − 10"
        else:
            formula = f"{nl} − 10 + {wall}"
        self.lbl_kt.setText(f"{kt} mm  ({formula})")

    # ── Task-Panel-Interface ──────────────────────────────────────────

    def getStandardButtons(self):
        try:
            from PySide2 import QtWidgets as Qw
            return int(Qw.QDialogButtonBox.Ok | Qw.QDialogButtonBox.Cancel)
        except ImportError:
            from PySide6 import QtWidgets as Qw
            return (Qw.QDialogButtonBox.StandardButton.Ok | Qw.QDialogButtonBox.StandardButton.Cancel).value

    def accept(self):
        if self.obj is None:
            doc = FreeCAD.activeDocument() or FreeCAD.newDocument("Drawer")
            self.obj = create_drawer(doc)

        o = self.obj
        o.DrawerKind      = self.combo_typ.currentData()
        o.Width        = self.sb_width.value()
        o.Height         = self.sb_height.value()
        o.ExactHeight   = self.cb_exact.isChecked()
        o.SideThickness   = self.sb_wall.value()
        o.BottomThickness  = self.sb_bottom.value()
        o.BottomHeight    = self.sb_bottom_h.value()
        o.GrooveDepth      = self.sb_groove.value()
        o.FingerPitch = self.sb_zt.value()
        o.FirstFinger  = self.sb_z1.value()

        # Actro
        o.ActroSeries        = self.combo_series.currentData()
        o.RunnerNominalLength = self._current_nl()

        # set the manual depth only if no Actro is chosen
        if o.RunnerNominalLength == 0:
            o.Depth = self.sb_depth.value()

        # override tracking now runs in DrawerFeature.onChanged().

        o.Document.recompute()
        FreeCADGui.Control.closeDialog()

    def reject(self):
        FreeCADGui.Control.closeDialog()

    def _prefill(self):
        o = self.obj

        # Typ
        idx = self.combo_typ.findData(o.DrawerKind)
        if idx >= 0:
            self.combo_typ.setCurrentIndex(idx)

        # dimensions
        self.sb_width.setValue(int(float(o.Width)))
        self.sb_height.setValue( int(float(o.Height)))
        self.cb_exact.setChecked(bool(getattr(o, "ExactHeight", False)))
        self.sb_depth.setValue( int(float(o.Depth)))
        self.sb_wall.setValue(  int(float(o.SideThickness)))
        self.sb_bottom.setValue( int(float(o.BottomThickness)))
        self.sb_bottom_h.setValue(  int(float(o.BottomHeight)))
        self.sb_groove.setValue(   int(float(o.GrooveDepth)))
        self.sb_zt.setValue(    int(float(o.FingerPitch)))
        self.sb_z1.setValue(    int(float(o.FirstFinger)))

        # Actro - order matters: series first (-> fills the nominal lengths)
        series = getattr(o, "ActroSeries", ACTRO_NO)
        nl    = getattr(o, "RunnerNominalLength", 0)

        idx = self.combo_series.findData(series)
        if idx > 0:
            self.combo_series.setCurrentIndex(idx)   # triggers _on_series_changed -> combo_nl filled
            if nl > 0:
                nl_idx = self.combo_nl.findText(f"{nl} mm")
                if nl_idx >= 0:
                    self.combo_nl.setCurrentIndex(nl_idx)

    # ── Hilfsmethoden ────────────────────────────────────────────────

    def _mm_spin(self, min_v, max_v, default):
        sb = QtWidgets.QSpinBox()
        sb.setRange(min_v, max_v)
        sb.setValue(default)
        sb.setSuffix(" mm")
        return sb

    def _heading(self, text):
        return QtWidgets.QLabel(f"<b>{text}</b>")

    def _separator(self):
        sep = QtWidgets.QFrame()
        sep.setFrameShape(QtWidgets.QFrame.HLine)
        sep.setFrameShadow(QtWidgets.QFrame.Sunken)
        return sep
