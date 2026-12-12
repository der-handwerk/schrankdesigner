"""
wheel.py - mouse wheel/touchpad changes fields only after a click (user
2026-11-19: scrolling with the laptop touchpad changed settings by
accident).

One filter for the whole application that only acts in our windows (root
widget marked with mark()): number fields, lists and sliders without focus
pass the wheel to the window above, which scrolls as usual.
"""

try:
    from PySide2 import QtCore, QtWidgets
except ImportError:
    from PySide6 import QtCore, QtWidgets

_FEATURE = "sd_rad_only_with_focus"
_FIELDS = (QtWidgets.QAbstractSpinBox, QtWidgets.QComboBox, QtWidgets.QAbstractSlider)
_POLISH, _SHOW, _RAD = QtCore.QEvent.Polish, QtCore.QEvent.Show, QtCore.QEvent.Wheel
_filter = None


class _Filter(QtCore.QObject):
    def eventFilter(self, obj, ev):
        # never an error from the filter (it sees EVERY event of the application,
        # also while quitting and from half-deleted objects)
        try:
            return self._filter(obj, ev)
        except Exception:
            return False

    def _filter(self, obj, ev):
        # first the object's kind (fast, almost all events go to other objects);
        # ev.type() is expensive in PySide6 (speed, user 2026-11-30: ~60000 events
        # per new cabinet)
        if not isinstance(obj, _FIELDS):
            return False
        typ = ev.type()
        if typ == _POLISH or typ == _SHOW:
            # fields built later (drawer rows, depths, pages in the editor): focus
            # only by click, not by wheel - otherwise the field takes the focus before
            # the filter sees the wheel (user 2026-11-27: depth/box height changed
            # while scrolling)
            if isinstance(obj, (QtWidgets.QAbstractSpinBox, QtWidgets.QComboBox)) \
                    and obj.focusPolicy() == QtCore.Qt.WheelFocus and _in_marked(obj):
                obj.setFocusPolicy(QtCore.Qt.StrongFocus)
            return False
        if typ != _RAD:
            return False
        if isinstance(obj, QtWidgets.QScrollBar) or obj.hasFocus():
            return False
        w = obj
        while w is not None:
            if w.property(_FEATURE):
                break
            w = w.parentWidget()
        if w is None:
            return False
        # to the window above: the area scrolls there
        parent = obj.parentWidget()
        if parent is not None:
            QtCore.QCoreApplication.sendEvent(parent, ev)
        return True


def _in_marked(w):
    while w is not None:
        if w.property(_FEATURE):
            return True
        w = w.parentWidget()
    return False


def mark(root):
    """In this window (and everything in it) the wheel only works with focus."""
    global _filter
    app = QtWidgets.QApplication.instance()
    if app is None or root is None:
        return
    if _filter is None:
        _filter = _Filter()
        if _pause["depth"] == 0:
            app.installEventFilter(_filter)
    root.setProperty(_FEATURE, True)
    for w in root.findChildren(QtWidgets.QComboBox) + root.findChildren(QtWidgets.QAbstractSpinBox):
        if w.focusPolicy() == QtCore.Qt.WheelFocus:
            w.setFocusPolicy(QtCore.Qt.StrongFocus)


_pause = {"depth": 0}


class quiet:
    """Filter off while a window is built that isn't visible yet (speed, user
    2026-11-30: building a form sends ~50000 events through Python, ~0.6 s).
    The fields still get their focus rule: on the first show (Show) the
    filter runs again."""

    def __enter__(self):
        app = QtWidgets.QApplication.instance()
        if _pause["depth"] == 0 and _filter is not None and app is not None:
            app.removeEventFilter(_filter)
        _pause["depth"] += 1
        return self

    def __exit__(self, *_a):
        _pause["depth"] -= 1
        app = QtWidgets.QApplication.instance()
        if _pause["depth"] == 0 and _filter is not None and app is not None:
            app.installEventFilter(_filter)
        return False

