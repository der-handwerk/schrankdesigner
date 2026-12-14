"""
editor_style.py - shared look of the cabinet editor (structure rework S1,
user 2026-11-24): fixed headings that fold to one line, selected buttons
filled, note line on the page. Own module so cabinet_editor and
compartment_page use the same.
"""
import i18n

_tr = i18n.translator("editor_style")
try:
    from PySide2 import QtCore, QtGui, QtWidgets
except ImportError:
    from PySide6 import QtCore, QtGui, QtWidgets

def _dark(w):
    return w.palette().color(QtGui.QPalette.Window).lightness() < 128


def style_selected(w, kind="QPushButton"):
    """Selected (checked) button filled: in the light theme in the highlight
    colour, in the dark one light (user 2026-11-08). kind: Qt class in the
    style sheet (QPushButton, QToolButton)."""
    pal = w.palette()
    if _dark(w):
        fill, text = "#f2f2f2", "#1a1a1a"
    else:
        fill = pal.color(QtGui.QPalette.Highlight).name()
        text = pal.color(QtGui.QPalette.HighlightedText).name()
    return ("%s:checked { background-color: %s; color: %s; "
            "font-weight: 600; border: 1px solid %s; }" % (kind, fill, text, fill))


def summary(container, at_most=3):
    """One line from the visible values of a section: choices, numbers, texts,
    selected buttons (for the folded heading)."""
    values = []
    for w in container.findChildren(QtWidgets.QWidget):
        if len(values) >= at_most:
            break
        if not w.isVisibleTo(container) and w.isHidden():
            continue
        text = ""
        if isinstance(w, QtWidgets.QComboBox):
            text = w.currentText()
        elif isinstance(w, QtWidgets.QAbstractSpinBox):
            text = w.text()
        elif isinstance(w, QtWidgets.QLineEdit) and not isinstance(w.parent(), QtWidgets.QAbstractSpinBox):
            text = w.text()
        elif isinstance(w, QtWidgets.QAbstractButton) and w.isCheckable() and w.isChecked() \
                and not isinstance(w, QtWidgets.QRadioButton):
            text = w.text()
        text = (text or "").strip()
        if text and text not in values:
            values.append(text)
    return " · ".join(values)


def _mix(a, b, share):
    """Colour a mixed with share of colour b (0..1)."""
    return QtGui.QColor(int(a.red() + (b.red() - a.red()) * share),
                        int(a.green() + (b.green() - a.green()) * share),
                        int(a.blue() + (b.blue() - a.blue()) * share)).name()


# Cabinet level vs part level (user 2026-12-08/12: fields of both "looked"
# the same; tint chosen over a side stripe): heads on the cabinet overview
# blue, on a part page violet.
LEVEL_COLOR = {"cabinet": "#3b82e0", "part": "#8b5cf6"}   # blue, violet


class Header(QtWidgets.QFrame):
    """Fixed heading above a section: coloured bar, title on the left, folded:
    small and grey behind it what is set. A click folds the section or opens
    it. Several may be open (D354, user 2026-11-24: try it like that first).
    remembered: dict that gets the state per key."""

    def __init__(self, title, container, is_open=True, remembered=None, key=None, short=None,
                 level="cabinet"):
        """short: own summary (function -> text) instead of the one from the
        fields. level: "cabinet" or "part" (colour, see LEVEL_COLOR)."""
        super().__init__()
        self.level = level
        self._editor_own = True
        self._short_fn = short
        self.setObjectName("head")
        self.container = container
        self._remembered = remembered
        self._key = key
        self._is_open = bool(is_open)
        self.title = title
        self.setCursor(QtCore.Qt.PointingHandCursor)
        self.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Fixed)
        hb = QtWidgets.QHBoxLayout(self)
        hb.setContentsMargins(8, 5, 8, 5)
        hb.setSpacing(6)
        self._arrow = QtWidgets.QLabel()
        self._arrow.setFixedWidth(self._arrow.fontMetrics().horizontalAdvance("⌄") + 4)
        self._title = QtWidgets.QLabel(title)
        f = self._title.font()
        f.setBold(True)
        self._title.setFont(f)
        self._short = QtWidgets.QLabel()
        fk = self._short.font()
        fk.setPointSizeF(fk.pointSizeF() * 0.9)
        self._short.setFont(fk)
        self._short.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Preferred)
        for w in (self._arrow, self._title, self._short):
            w._editor_own = True
            w.setAttribute(QtCore.Qt.WA_TransparentForMouseEvents)
        hb.addWidget(self._arrow)
        hb.addWidget(self._title)
        hb.addWidget(self._short, 1)
        pal = self.palette()
        window = pal.color(QtGui.QPalette.Window)
        # light blue like a selected row in the model tree (D359); fixed colour,
        # the theme's highlight looked greenish (user 2026-11-24)
        reason = _mix(window, QtGui.QColor(LEVEL_COLOR[self.level]), 0.40 if _dark(self) else 0.30)
        grey = _mix(pal.color(QtGui.QPalette.WindowText), window, 0.22)
        self.setStyleSheet("QFrame#head { background: %s; border: none; border-radius: 3px; }" % reason)
        self._short.setStyleSheet("color: %s;" % grey)
        self._show(self._is_open)

    def mousePressEvent(self, event):
        if event.button() == QtCore.Qt.LeftButton:
            self._toggle(not self._is_open)
            event.accept()
            return
        super().mousePressEvent(event)

    def _toggle(self, is_open):
        self._is_open = bool(is_open)
        if self._remembered is not None and self._key is not None:
            self._remembered[self._key] = self._is_open
        self._show(self._is_open)
        if self._is_open:
            # the new height is only known after the layout
            QtCore.QTimer.singleShot(0, self._ins_image)

    def _ins_image(self):
        """Opened: scroll so far that the section is visible but the head stays at
        the top (user 2026-11-24)."""
        w = self.parentWidget()
        while w is not None and not isinstance(w, QtWidgets.QScrollArea):
            w = w.parentWidget()
        if w is None or not self.container.isVisible():
            return
        w.ensureWidgetVisible(self.container, 0, 10)
        w.ensureWidgetVisible(self, 0, 10)

    def _show(self, is_open):
        # without a parent show() would make a window of its own (briefly visible,
        # flickers): open shows it only in the layout (section_frame)
        if self.container.parentWidget() is not None or not is_open:
            self.container.setVisible(is_open)
        self._arrow.setText("⌄" if is_open else "›")
        if is_open:
            self._short.setText("")
            self.setToolTip(_tr("Collapse"))
        else:
            self._short.setText(self._short_fn() if self._short_fn else summary(self.container))
            self.setToolTip(_tr("Expand"))

    def is_open(self):
        return self._is_open

    def open_(self, is_open=True):
        if bool(is_open) != self._is_open:
            self._toggle(is_open)


def section_frame(head, container):
    """Head and section in one box with a thin line, so it is clear what belongs
    together (user 2026-11-24: no clear separation)."""
    frame = QtWidgets.QFrame()
    frame._editor_own = True
    frame.setObjectName("section_frame")
    pal = frame.palette()
    line = _mix(pal.color(QtGui.QPalette.Window), pal.color(QtGui.QPalette.WindowText), 0.25)
    frame.setStyleSheet("QFrame#section_frame { border: 1px solid %s; border-radius: 4px; }" % line)
    vb = QtWidgets.QVBoxLayout(frame)
    vb.setContentsMargins(1, 1, 1, 1)
    vb.setSpacing(0)
    vb.addWidget(head)
    vb.addWidget(container)
    container.setVisible(head.is_open())
    return frame


class Note(QtWidgets.QLabel):
    """Short note on the page (orange line on the left) instead of only in the
    report view (structure rework S4)."""

    def __init__(self, text=""):
        super().__init__(text)
        self._editor_own = True
        self.setObjectName("note_text")
        self.setWordWrap(True)
        color = "#e0a24a" if _dark(self) else "#a15c00"
        self.setStyleSheet("QLabel { color: %s; border-left: 3px solid %s; padding: 2px 6px; }"
                           % (color, color))


class OpenHeading(str):
    """Heading that stands open by itself (compartment page: divide, front,
    inside are the main choice, S3)."""


# ── small line pictures for the choice buttons (S3, D356) ─────────────────
# per picture a list of strokes in a 20x20 field: ("r", x, y, b, h) rectangle,
# ("l", x1, y1, x2, y2) line, ("p", x, y) point, ("s", x1, y1, x2, y2)
# dashed line. The cabinet is always the rectangle 3,2 .. 17,18.
_K = ("r", 3, 2, 14, 16)
SYMBOLS = {
    "undivided":   [_K],
    "ZB":          [_K, ("l", 3, 10, 17, 10)],
    "ZS":          [_K, ("l", 10, 2, 10, 18)],
    "per_compartment":      [_K, ("l", 3, 10, 17, 10), ("l", 10, 2, 10, 10), ("s", 10, 10, 10, 18)],
    "open":       [_K],                      # no front: an empty box (user 2026-12-14)
    "door":        [("r", 4, 2, 12, 16), ("p", 14, 10)],
    "door_left":  [("r", 4, 2, 12, 16), ("l", 5, 5, 5, 7), ("l", 5, 13, 5, 15), ("p", 13.5, 10)],
    "door_right": [("r", 4, 2, 12, 16), ("l", 15, 5, 15, 7), ("l", 15, 13, 15, 15), ("p", 6.5, 10)],
    "2tueren":     [("r", 2, 2, 7.5, 16), ("r", 10.5, 2, 7.5, 16), ("p", 8, 10), ("p", 12, 10)],
    "schubkasten": [("r", 3, 2, 14, 7), ("r", 3, 11, 14, 7), ("l", 8, 5.5, 12, 5.5), ("l", 8, 14.5, 12, 14.5)],
    "empty":        [_K],
    "shelves":  [_K, ("l", 4, 8, 16, 8), ("l", 4, 13, 16, 13)],
    "inner_drawer":     [_K, ("r", 5, 10, 10, 3.5), ("r", 5, 14.5, 10, 3.5)],
}


def _symbol_image(lines, color):
    pm = QtGui.QPixmap(40, 40)
    pm.fill(QtCore.Qt.transparent)
    p = QtGui.QPainter(pm)
    p.setRenderHint(QtGui.QPainter.Antialiasing)
    p.scale(2, 2)                       # sharp on screens with factor 2
    pin = QtGui.QPen(color, 1.3)
    dashed = QtGui.QPen(color, 1.1, QtCore.Qt.DashLine)
    for s in lines:
        kind = s[0]
        if kind == "r":
            p.setPen(pin)
            p.setBrush(QtCore.Qt.NoBrush)
            p.drawRect(QtCore.QRectF(*s[1:]))
        elif kind in ("l", "s"):
            p.setPen(pin if kind == "l" else dashed)
            p.drawLine(QtCore.QPointF(s[1], s[2]), QtCore.QPointF(s[3], s[4]))
        elif kind == "p":
            p.setPen(QtCore.Qt.NoPen)
            p.setBrush(color)
            p.drawEllipse(QtCore.QPointF(s[1], s[2]), 1.4, 1.4)
    p.end()
    pm.setDevicePixelRatio(2)
    return pm


def symbol(name, w):
    """QIcon of a line picture: normal in the text colour, selected in the text
    colour of the filled button (style_selected)."""
    lines = SYMBOLS.get(name)
    if not lines:
        return None
    pal = w.palette()
    at = QtGui.QColor("#1a1a1a") if _dark(w) else pal.color(QtGui.QPalette.HighlightedText)
    icon = QtGui.QIcon()
    icon.addPixmap(_symbol_image(lines, pal.color(QtGui.QPalette.ButtonText)),
                   QtGui.QIcon.Normal, QtGui.QIcon.Off)
    icon.addPixmap(_symbol_image(lines, at), QtGui.QIcon.Normal, QtGui.QIcon.On)
    grey = pal.color(QtGui.QPalette.Disabled, QtGui.QPalette.ButtonText)
    icon.addPixmap(_symbol_image(lines, grey), QtGui.QIcon.Disabled, QtGui.QIcon.Off)
    return icon
