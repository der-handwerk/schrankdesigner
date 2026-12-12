"""
appliance_space_panel.py - dialog to create / edit an appliance space.
"""

import FreeCAD
import FreeCADGui

try:
    from PySide2 import QtWidgets, QtCore
except ImportError:
    from PySide6 import QtWidgets, QtCore

from appliance_space_feature import create_open_compartment
import i18n

_tr = i18n.translator("appliance_space_panel")


class _SpinBox(QtWidgets.QSpinBox):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFocusPolicy(QtCore.Qt.StrongFocus)

    def wheelEvent(self, event):
        if self.hasFocus():
            super().wheelEvent(event)
        else:
            event.ignore()


class ApplianceSpaceDialog(QtWidgets.QDialog):

    def __init__(self, obj=None, parent=None):
        super().__init__(parent or FreeCADGui.getMainWindow())
        self.obj = obj
        self.setWindowTitle(_tr("New appliance space") if obj is None else _tr("Edit appliance space – {0}").format(obj.Label))
        self.setFixedWidth(320)
        self._build_ui()
        if obj is not None:
            self._prefill()

    def _build_ui(self):
        layout = QtWidgets.QFormLayout(self)
        layout.setFieldGrowthPolicy(QtWidgets.QFormLayout.AllNonFixedFieldsGrow)

        self.le_name = QtWidgets.QLineEdit()
        self.le_name.setPlaceholderText(_tr("e.g. dishwasher, oven, fridge …"))
        layout.addRow(_tr("Name:"), self.le_name)

        self.sb_width = self._mm_spin(100, 4000, 600)
        self.sb_height  = self._mm_spin(100, 4000, 720)
        self.sb_depth  = self._mm_spin(100, 1500, 560)
        layout.addRow(_tr("Width (mm):"), self.sb_width)
        layout.addRow(_tr("Height (mm):"),   self.sb_height)
        layout.addRow(_tr("Depth (mm):"),  self.sb_depth)

        btns = QtWidgets.QDialogButtonBox(
            QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel
        )
        btns.accepted.connect(self._on_accept)
        btns.rejected.connect(self.reject)
        layout.addRow(btns)

    def _prefill(self):
        o = self.obj
        self.le_name.setText(o.Label)
        self.sb_width.setValue(int(float(getattr(o, "Width", 600))))
        self.sb_height.setValue( int(float(getattr(o, "Height",  720))))
        self.sb_depth.setValue( int(float(getattr(o, "Depth",  560))))

    def _on_accept(self):
        if self.obj is None:
            doc = FreeCAD.activeDocument() or FreeCAD.newDocument("ApplianceSpace")
            self.obj = create_open_compartment(doc)

        o = self.obj
        name = self.le_name.text().strip()
        if name:
            o.Label = name

        o.Width = self.sb_width.value()
        o.Height  = self.sb_height.value()
        o.Depth  = self.sb_depth.value()

        o.Document.recompute()
        self.accept()

    def _mm_spin(self, min_v, max_v, default):
        sb = _SpinBox()
        sb.setRange(min_v, max_v)
        sb.setValue(default)
        sb.setSuffix(" mm")
        return sb
