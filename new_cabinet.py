"""
new_cabinet.py - the small window of "New cabinet" (user 2026-12-21): EITHER
a preset (base, tall, wall cabinet: sizes and construction from the settings,
cabinet_kinds.py) OR own width, height and depth: then a plain cabinet that
stands on the floor, no plinth, no worktop, not following the kitchen, to
build a sideboard or a wardrobe from.

Typing a size takes the preset away, choosing a preset empties the sizes.
Nothing chosen or a size missing is no error: OK keeps the window open and
says what is missing.
"""

try:
    from PySide2 import QtWidgets, QtCore
except ImportError:
    from PySide6 import QtWidgets, QtCore

import i18n

_tr = i18n.translator("new_cabinet")

# property -> (label, smallest, largest), the limits of the editor's fields
SIZES = {"Width": (_tr("Width"), 100, 4000), "Height": (_tr("Height"), 100, 4000),
         "Depth": (_tr("Depth"), 100, 1500)}
KINDS = {"base": _tr("Base cabinet"), "tall": _tr("Tall cabinet"), "wall": _tr("Wall cabinet")}


def number(text):
    """Whole mm from what was typed ("600", "600 mm", "600,0") or None."""
    t = str(text).lower().replace("mm", "").replace(",", ".").strip()
    try:
        v = float(t)
    except ValueError:
        return None
    return int(v) if v == v and abs(v) < 1e6 and v == int(v) else None


def check(texts):
    """texts {prop: text} -> ({prop: mm}, [props to correct], message)."""
    empty = [p for p in SIZES if not str(texts.get(p, "")).strip()]
    values = {p: number(texts.get(p, "")) for p in SIZES}
    wrong = [p for p, (_l, lo, hi) in SIZES.items()
             if p not in empty and (values[p] is None or not lo <= values[p] <= hi)]
    lines = []
    if empty:
        lines.append(_tr("Please enter: {0}.").format(", ".join(SIZES[p][0] for p in empty)))
    for p in wrong:
        lines.append(_tr("{0}: whole mm from {1} to {2}.").format(*SIZES[p]))
    return values, [p for p in SIZES if p in empty + wrong], "\n".join(lines)


class NewCabinetDialog(QtWidgets.QDialog):
    def __init__(self, kind="base", parent=None):
        """kind: the preset chosen at the start, None = own sizes."""
        super().__init__(parent)
        self.setObjectName("new_cabinet")
        self.setWindowTitle(_tr("New cabinet"))
        self.sizes = None
        vbox = QtWidgets.QVBoxLayout(self)
        vbox.addWidget(QtWidgets.QLabel("<b>" + _tr("Preset") + "</b>"))
        kinds = QtWidgets.QHBoxLayout()
        self.kinds = {}
        for key, text in KINDS.items():
            rb = QtWidgets.QRadioButton(text)
            rb.setObjectName("kind_" + key)
            rb.setAutoExclusive(False)          # none chosen = own sizes
            rb.clicked.connect(lambda _c=False, k=key: self._preset(k))
            kinds.addWidget(rb)
            self.kinds[key] = rb
        vbox.addLayout(kinds)
        note = QtWidgets.QLabel(_tr("Sizes, plinth, top and edges from the settings of the cabinet kind."))
        note.setStyleSheet("color: grey;")
        note.setWordWrap(True)
        vbox.addWidget(note)
        vbox.addSpacing(8)
        vbox.addWidget(QtWidgets.QLabel("<b>" + _tr("Or own sizes") + "</b>"))
        row = QtWidgets.QHBoxLayout()
        self.fields = {}
        for prop, (label, _lo, _hi) in SIZES.items():
            col = QtWidgets.QVBoxLayout()
            col.addWidget(QtWidgets.QLabel(_tr("{0} (mm)").format(label)))
            le = QtWidgets.QLineEdit()
            le.setObjectName("new_" + prop)
            le.setMinimumWidth(90)
            le.textEdited.connect(lambda _t, p=prop: self._typed(p))
            col.addWidget(le)
            row.addLayout(col)
            self.fields[prop] = le
        vbox.addLayout(row)
        note = QtWidgets.QLabel(_tr("A cabinet standing on the floor. No plinth, no worktop, "
                                    "not following the kitchen."))
        note.setStyleSheet("color: grey;")
        note.setWordWrap(True)
        vbox.addWidget(note)
        self.message = QtWidgets.QLabel()
        self.message.setObjectName("new_message")
        self.message.setWordWrap(True)
        self.message.setStyleSheet("color: #d04040;")
        self.message.hide()
        vbox.addWidget(self.message)
        btns = QtWidgets.QDialogButtonBox(
            QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        btns.accepted.connect(self.accept)
        btns.rejected.connect(self.reject)
        vbox.addWidget(btns)
        if kind in self.kinds:
            self.kinds[kind].setChecked(True)
        else:
            self.fields["Width"].setFocus(QtCore.Qt.OtherFocusReason)

    def _preset(self, key):
        for k, rb in self.kinds.items():
            rb.setChecked(k == key)
        for le in self.fields.values():
            le.clear()
        self._clear_marks()

    def _typed(self, prop):
        for rb in self.kinds.values():
            rb.setChecked(False)
        self._mark(prop, False)

    def _mark(self, prop, wrong):
        self.fields[prop].setStyleSheet("border: 1px solid #d04040;" if wrong else "")

    def _clear_marks(self):
        for p in SIZES:
            self._mark(p, False)
        self.message.hide()

    def kind(self):
        """The chosen preset, None = own sizes."""
        return next((k for k, rb in self.kinds.items() if rb.isChecked()), None)

    def accept(self):
        if self.kind():
            self.sizes = {}
            super().accept()
            return
        texts = {p: le.text() for p, le in self.fields.items()}
        values, bad, message = check(texts)
        if not any(t.strip() for t in texts.values()):
            message = _tr("Choose a preset or enter width, height and depth.")
        for p in SIZES:
            self._mark(p, p in bad)
        self.message.setText(message)
        self.message.setVisible(bool(message))
        if bad:
            self.fields[bad[0]].setFocus(QtCore.Qt.OtherFocusReason)
            self.fields[bad[0]].selectAll()
            return
        self.sizes = values
        super().accept()
