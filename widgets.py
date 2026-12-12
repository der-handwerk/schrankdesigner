"""
widgets.py - inputs bound to a CabinetModel (editor rebuild step 1c,
2026-11-30).

One input type per kind of value, in one place: the mm spin boxes (cursor
never behind the unit, the wheel only after a click), choices, tick boxes
and text. Every input is bound two-way through a Binder:

    b = Binder(model)
    sb = b.length("Width", 100, 3000)
    cb = b.choice("BackPanelConstruction")
    b.changed.connect(editor_rebuilds_live)      # set of props

A user edit goes to model.set(); every property the rules changed with it
is shown again in its inputs (signals blocked, so that is no user edit).
"""
import html
import os

from PySide6 import QtCore, QtWidgets

import fields


def picture_tooltip(text, *files):
    """Tooltip with text and pictures from icons/tooltips (F4), one below
    the other. Missing pictures are left out."""
    folder = os.path.join(os.path.dirname(os.path.abspath(__file__)), "icons", "tooltips")
    pictures = [os.path.join(folder, f) for f in files if os.path.exists(os.path.join(folder, f))]
    if not pictures:
        return text
    return (f"<p style='max-width:340px'>{html.escape(text)}</p>"
            + "<br>".join(f"<img src='{p}' width='340'>" for p in pictures))


def _cursor_before_unit(sb, pos):
    """Cursor never behind " mm" (user 2026-11-17: a click at the end, then
    backspace deleted nothing, because Qt protects the unit)."""
    le = sb.lineEdit()
    if le.hasSelectedText():
        return
    end = len(le.text()) - len(sb.suffix())
    if pos > end:
        le.setCursorPosition(end)
    elif pos < len(sb.prefix()):
        le.setCursorPosition(len(sb.prefix()))


class _WheelAfterClick:
    """The wheel changes a value only when the input has focus (user
    2026-11-19); otherwise it scrolls the page."""

    def wheelEvent(self, event):
        if self.hasFocus():
            super().wheelEvent(event)
        else:
            event.ignore()


class MmSpinBox(_WheelAfterClick, QtWidgets.QSpinBox):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFocusPolicy(QtCore.Qt.StrongFocus)
        self.lineEdit().cursorPositionChanged.connect(lambda _a, b: _cursor_before_unit(self, b))


class MmDoubleSpinBox(_WheelAfterClick, QtWidgets.QDoubleSpinBox):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFocusPolicy(QtCore.Qt.StrongFocus)
        self.lineEdit().cursorPositionChanged.connect(lambda _a, b: _cursor_before_unit(self, b))


class ComboBox(_WheelAfterClick, QtWidgets.QComboBox):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFocusPolicy(QtCore.Qt.StrongFocus)


def mm(lo, hi, value=0, decimals=0):
    """A plain mm input (not bound)."""
    sb = MmDoubleSpinBox() if decimals else MmSpinBox()
    if decimals:
        sb.setDecimals(decimals)
    sb.setRange(lo, hi)
    sb.setValue(value)
    sb.setSuffix(" mm")
    return sb


class Binder(QtCore.QObject):
    """Binds inputs to the model's properties, both ways."""

    changed = QtCore.Signal(object)          # set of properties

    def __init__(self, model, parent=None):
        super().__init__(parent)
        self.model = model
        self._inputs = {}                    # prop -> [(widget, show)]
        self._entries = {}                   # (prop, path) -> [widget], JSON entries
        # called before a user edit reaches the model (the editor writes
        # pending edits of inputs that aren't bound yet, editor rebuild 2)
        self.before_user = None
        self._nest_w = None

    def _nest(self, widget):
        """A new input waits in a hidden holder until a form takes it. A
        widget without a parent is a window: showing it early (e.g. a rule
        that sets visibility) flashed it in the screen corner."""
        if widget.parentWidget() is None:
            if self._nest_w is None:
                self._nest_w = QtWidgets.QWidget()
            widget.setParent(self._nest_w)

    # ── factories ──────────────────────────────────────────────────────

    def length(self, prop, lo, hi, decimals=0, step=None, sign=1):
        """sign=-1: the input shows the value with the other sign (a side
        "longer to the front" is stored as a negative setback)."""
        sb = mm(lo, hi, decimals=decimals)
        if step is not None:
            sb.setSingleStep(step)
        self._bind(prop, sb, lambda v: sb.setValue(sign * float(v) if decimals else int(round(sign * float(v)))))
        sb.valueChanged.connect(lambda v: self._user(prop, sign * float(v) + 0.0))
        return sb

    def number(self, prop, lo, hi):
        sb = MmSpinBox()
        sb.setRange(lo, hi)
        self._bind(prop, sb, lambda v: sb.setValue(int(v)))
        sb.valueChanged.connect(lambda v: self._user(prop, int(v)))
        return sb

    def choice(self, prop, items=None):
        """items: [(label, value)]; default: the table's choices as labels."""
        cb = ComboBox()
        for label, value in (items or fields.BY_PROP[prop].choice_items()):
            cb.addItem(label, value)

        def show(v):
            i = cb.findData(v)
            cb.setCurrentIndex(i if i >= 0 else 0)
        self._bind(prop, cb, show)
        cb.currentIndexChanged.connect(lambda _i: self._user(prop, cb.currentData()))
        return cb

    def check(self, prop, text=""):
        c = QtWidgets.QCheckBox(text)
        self._bind(prop, c, lambda v: c.setChecked(bool(v)))
        c.toggled.connect(lambda v: self._user(prop, bool(v)))
        return c

    def text(self, prop):
        le = QtWidgets.QLineEdit()
        self._bind(prop, le, lambda v: le.setText(str(v or "")))
        le.editingFinished.connect(lambda: self._user(prop, le.text()))
        return le

    def entry_length(self, prop, path, lo, hi, decimals=0, step=None, default=0.0):
        """A length at path inside prop's JSON text (model.CODECS)."""
        sb = mm(lo, hi, decimals=decimals)
        if step is not None:
            sb.setSingleStep(step)

        def show(_text):
            v = float(self.model.entry(prop, path, default) or 0)
            sb.setValue(v if decimals else int(round(v)))
        self._bind(prop, sb, show)
        self._entry(prop, path, sb)
        sb.valueChanged.connect(lambda v: self._user(prop, float(v), path=tuple(path)))
        return sb

    def custom(self, prop, widget, show, path=None):
        """Bind an own widget (e.g. a row of choice buttons): show(value)
        displays the model's value; the widget calls user(prop, value).
        path: the widget edits that entry of a JSON value (see entries)."""
        self._bind(prop, widget, show)
        if path is not None:
            self._entry(prop, path, widget)
        return widget

    def entry_input(self, prop, path, widget):
        """Name widget as the input of that JSON entry (for entries() and
        tools); its showing is done by an own custom binding."""
        self._entry(prop, path, widget)
        return widget

    def user(self, prop, value, path=None):
        """A user edit from an own widget (see custom); with path, value is
        that entry's new value."""
        self._user(prop, value, path=path)

    # ── binding ────────────────────────────────────────────────────────

    def _entry(self, prop, path, widget):
        self._nest(widget)
        key = (prop, tuple(path))
        self._entries.setdefault(key, []).append(widget)

        def forget(*_a):
            ws = self._entries.get(key, [])
            if widget in ws:
                ws.remove(widget)
        widget.destroyed.connect(forget)

    def _bind(self, prop, widget, show):
        self._nest(widget)
        self._inputs.setdefault(prop, []).append((widget, show))
        self._show(widget, show, self.model.get(prop))
        # a page that closes deletes its inputs: forget them
        widget.destroyed.connect(lambda *_a, p=prop, w=widget: self._unbind(p, w))

    def _unbind(self, prop, widget):
        inputs = [(w, s) for w, s in self._inputs.get(prop, []) if w is not widget]
        if inputs:
            self._inputs[prop] = inputs
        else:
            self._inputs.pop(prop, None)

    @staticmethod
    def _show(widget, show, value):
        old = widget.blockSignals(True)
        try:
            show(value)
        finally:
            widget.blockSignals(old)

    def _user(self, prop, value, path=None):
        if self.before_user is not None:
            self.before_user()
        if path is not None:                 # one entry of a JSON value
            value = self.model.with_entry(prop, path, value)
        props = self.model.set(prop, value)
        if props:
            self.refresh(props)          # other inputs of prop and the cascade
            self.changed.emit(props)
        else:
            self.refresh({prop})         # the model kept its value (e.g. empty name)

    def refresh(self, props=None):
        """Show the model's values again (all, or only props)."""
        for prop, inputs in self._inputs.items():
            if props is not None and prop not in props:
                continue
            value = self.model.get(prop)
            for widget, show in list(inputs):
                try:
                    self._show(widget, show, value)
                except RuntimeError:          # already deleted
                    self._unbind(prop, widget)

    def bound(self):
        return set(self._inputs)

    def entries(self):
        """(prop, path) of every bound JSON entry."""
        return {k for k, ws in self._entries.items() if ws}
