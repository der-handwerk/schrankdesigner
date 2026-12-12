"""
board_panel.py - Qt dialog to create and edit a single board.
"""

import FreeCAD
import FreeCADGui

try:
    from PySide2 import QtWidgets
except ImportError:
    from PySide6 import QtWidgets

import choices
import i18n

_tr = i18n.translator("board_panel")


class BoardDialog(QtWidgets.QDialog):

    def __init__(self, obj=None, parent=None):
        super().__init__(parent or FreeCADGui.getMainWindow())
        self._obj = obj
        self.setWindowTitle(_tr("Edit board") if obj else _tr("New board"))
        self.setFixedWidth(300)

        layout = QtWidgets.QFormLayout(self)

        # Name
        self._label = QtWidgets.QLineEdit()
        layout.addRow(_tr("Name:"), self._label)

        # Typ
        self._typ = QtWidgets.QComboBox()
        for label, value in choices.items(choices.BOARD_KIND):
            self._typ.addItem(label, value)
        layout.addRow(_tr("Type / material:"), self._typ)

        # Dimensions
        def spinbox(lo=1, hi=10000, dez=1, suffix=" mm"):
            sb = QtWidgets.QDoubleSpinBox()
            sb.setRange(lo, hi)
            sb.setDecimals(dez)
            sb.setSuffix(suffix)
            return sb

        self._length = spinbox()
        self._width = spinbox()
        self._thickness  = spinbox()

        layout.addRow(_tr("Length (X):"), self._length)
        layout.addRow(_tr("Width (Y):"), self._width)
        layout.addRow(_tr("Thickness (Z):"),  self._thickness)

        # Buttons
        btns = QtWidgets.QDialogButtonBox(
            QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel
        )
        btns.accepted.connect(self._ok)
        btns.rejected.connect(self.reject)
        layout.addRow(btns)

        self._prefill()

    def _prefill(self):
        if self._obj:
            self._label.setText(self._obj.Label)
            idx = self._typ.findData(getattr(self._obj, "Kind", "cabinet"))
            if idx >= 0:
                self._typ.setCurrentIndex(idx)
            self._length.setValue(float(self._obj.Length))
            self._width.setValue(float(self._obj.Width))
            self._thickness.setValue(float(self._obj.Thickness))
        else:
            self._label.setText(_tr("Board"))
            self._length.setValue(600)
            self._width.setValue(400)
            # new board: general board thickness (problem 2026-08-26)
            import settings as ES
            self._thickness.setValue(float(ES.get("material.cabinet_thickness") or 19))

    def _ok(self):
        from board_feature import create_board

        obj = self._obj if self._obj else create_board(self._label.text() or _tr("Board"))

        obj.Label  = self._label.text() or _tr("Board")
        obj.Kind    = self._typ.currentData()
        obj.Length = self._length.value()
        obj.Width = self._width.value()
        obj.Thickness  = self._thickness.value()

        doc = FreeCAD.activeDocument()
        if doc:
            doc.recompute()

        self.accept()
