"""
kinds_sketch.py - live sketch on the settings page "Cabinet kinds" (D78 a,
user 2026-12-05).

Two views, drawn with QPainter from the values in the dialog (not the saved
ones), so the sketch follows every input at once:

  front    tall, base and wall cabinet side by side: widths, heights, the
           edges banded because you see them (visible_edges)
  section  the kitchen from the side: depths, plinth, worktop, worktop
           height, hang distance and the top edge; the top panel as board or
           rails

Hovering (or focusing) a field highlights its dimension (Watcher).

The numbers are what a NEW cabinet gets: with "New cabinets follow the
kitchen" the heights come from the kitchen (model.kitchen_targets), and a
wall cabinet hangs at worktop height + hang distance.

cabinet_kinds.geometry() is pure (unit tested); the widget only draws its result.
"""

try:
    from PySide2 import QtCore, QtGui, QtWidgets
except ImportError:
    from PySide6 import QtCore, QtGui, QtWidgets

import i18n
from cabinet_kinds import geometry, target

_tr = i18n.translator("kinds_sketch")

KINDS = ("tall", "base", "wall")      # left to right in the front view
_EDGE_COLOUR = "#d9822b"


class KindsSketch(QtWidgets.QWidget):
    """The drawing. value(path) reads the dialog's current value."""

    def __init__(self, value, parent=None):
        super().__init__(parent)
        self._value = value
        self.highlight = None
        self.setObjectName("kinds_sketch")
        self.setMinimumHeight(320)
        self.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Fixed)

    def set_highlight(self, hid):
        if hid != self.highlight:
            self.highlight = hid
            self.update()

    # ── drawing ──────────────────────────────────────────────────────────

    def paintEvent(self, _event):
        try:
            g = geometry(self._value)
        except Exception:
            return
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        pal = self.palette()
        self._ink = pal.color(QtGui.QPalette.WindowText)
        self._muted = QtGui.QColor(self._ink)
        self._muted.setAlpha(110)
        self._fill = QtGui.QColor(self._ink)
        self._fill.setAlpha(22)
        self._hi = pal.color(QtGui.QPalette.Highlight)
        self._p = p
        k = g["kinds"]

        # sizes in mm of both views, plus room for the dimensions in px
        front_w = k["tall"]["w"] + max(k["base"]["w"], k["wall"]["w"])
        section_w = max(k[x]["d"] for x in KINDS) + 60.0
        top = max(g["top_edge"], k["tall"]["z"] + k["tall"]["h"], k["wall"]["z"] + k["wall"]["h"],
                  g["worktop_height"]) + 1.0
        left_px, gap_px, right_px, top_px, bottom_px = 54, 70, 150, 46, 46
        W, H = self.width(), self.height()
        s = min((W - left_px - gap_px - right_px) / max(front_w + section_w, 1.0),
                (H - top_px - bottom_px) / top)
        s = max(s, 0.01)
        self._s, self._floor = s, H - bottom_px
        used = left_px + (front_w + section_w) * s + gap_px + right_px
        fx = left_px + max((W - used) / 2, 0)        # centred
        sx = fx + front_w * s + gap_px

        self._front(g, fx)
        self._section(g, sx)
        p.end()

    def _pt(self, x0, x, z):
        return QtCore.QPointF(x0 + x * self._s, self._floor - z * self._s)

    def _rect(self, x0, x, z, w, h):
        a, b = self._pt(x0, x, z + h), self._pt(x0, x + w, z)
        return QtCore.QRectF(a, b)

    def _box(self, x0, x, z, w, h, hid=None, dashed=False):
        p = self._p
        on = hid is not None and self.highlight is not None and self.highlight.split(".")[0] == hid
        pen = QtGui.QPen(self._hi if on else (self._muted if dashed else self._ink), 2 if on else 1.2)
        if dashed:
            pen.setStyle(QtCore.Qt.DashLine)
        p.setPen(pen)
        p.setBrush(QtCore.Qt.NoBrush if dashed else self._fill)
        p.drawRect(self._rect(x0, x, z, w, h))

    def _line(self, a, b, colour, width=1.0):
        self._p.setPen(QtGui.QPen(colour, width))
        self._p.drawLine(a, b)

    def _text(self, point, text, colour, align=QtCore.Qt.AlignCenter, rotate=False):
        p = self._p
        p.save()
        p.setPen(colour)
        f = p.font()
        f.setPointSizeF(max(f.pointSizeF() * 0.85, 7.0))
        p.setFont(f)
        p.translate(point)
        if rotate:
            p.rotate(-90)
        r = QtCore.QRectF(-60, -9, 120, 18)
        p.drawText(r, align, text)
        p.restore()

    def _dim(self, a, b, offset, label, hid, vertical):
        """Dimension line from a to b (QPointF), moved by offset px (right for
        vertical, down for horizontal), with ticks and its number."""
        on = hid is not None and hid == self.highlight
        colour = self._hi if on else self._muted
        width = 2.0 if on else 1.0
        d = QtCore.QPointF(offset, 0) if vertical else QtCore.QPointF(0, offset)
        a2, b2 = a + d, b + d
        self._line(a, a2, colour, 0.8)
        self._line(b, b2, colour, 0.8)
        self._line(a2, b2, colour, width)
        t = QtCore.QPointF(4, 4) if vertical else QtCore.QPointF(4, -4)
        for q in (a2, b2):
            self._line(q - t, q + t, colour, width)
        mid = (a2 + b2) / 2
        if vertical:
            self._text(mid + QtCore.QPointF(-9 if offset < 0 else 9, 0), label, colour if on else self._ink,
                       rotate=True)
        else:
            self._text(mid + QtCore.QPointF(0, 9 if offset > 0 else -9), label, colour if on else self._ink)

    def _edges(self, x0, x, z, w, h, kind, edges):
        """The visible edges this kind bands, as a thick orange line."""
        for e, zz in (("bottom", z), ("top", z + h)):
            if edges[e]:
                on = self.highlight == f"{kind}.visible_edges.{e}"
                c = QtGui.QColor(self._hi if on else QtGui.QColor(_EDGE_COLOUR))
                self._line(self._pt(x0, x, zz), self._pt(x0, x + w, zz), c, 4.0 if on else 3.0)

    @staticmethod
    def _mm(v):
        return f"{v:g}"

    def _front(self, g, x0):
        k = g["kinds"]
        t, b, w = k["tall"], k["base"], k["wall"]
        self._line(self._pt(x0, -20, 0), self._pt(x0, t["w"] + max(b["w"], w["w"]) + 20, 0), self._ink, 1.5)
        xs = {"tall": 0.0, "base": t["w"], "wall": t["w"]}
        for kind in KINDS:
            c = k[kind]
            self._box(x0, xs[kind], c["z"], c["w"], c["h"], kind)
            self._edges(x0, xs[kind], c["z"], c["w"], c["h"], kind, c["edges"])
        if g["plinth"] > 0:
            for kind in ("tall", "base"):
                self._box(x0, xs[kind], 0, k[kind]["w"], g["plinth"], dashed=True)
        if g["worktop"] > 0:
            self._box(x0, xs["base"], b["z"] + b["h"], b["w"], g["worktop"], dashed=True)
        names = {"tall": _tr("Tall cabinet"), "base": _tr("Base cabinet"), "wall": _tr("Wall cabinet")}
        for kind in KINDS:
            c = k[kind]
            self._text(self._pt(x0, xs[kind] + c["w"] / 2, c["z"] + c["h"] / 2), names[kind], self._ink)
        # widths: tall and base under the floor, wall above it
        for kind in ("tall", "base"):
            c = k[kind]
            self._dim(self._pt(x0, xs[kind], 0), self._pt(x0, xs[kind] + c["w"], 0), 22,
                      self._mm(c["w"]), kind + ".width", False)
        self._dim(self._pt(x0, xs["wall"], w["z"] + w["h"]), self._pt(x0, xs["wall"] + w["w"], w["z"] + w["h"]),
                  -18, self._mm(w["w"]), "wall.width", False)
        # heights: tall on the left, base and wall on the right
        self._dim(self._pt(x0, 0, t["z"]), self._pt(x0, 0, t["z"] + t["h"]), -26,
                  self._mm(round(t["h"], 1)), "tall.height", True)
        right = max(b["w"], w["w"]) + t["w"]
        self._dim(self._pt(x0, right, b["z"]), self._pt(x0, right, b["z"] + b["h"]), 22,
                  self._mm(round(b["h"], 1)), "base.height", True)
        self._dim(self._pt(x0, right, w["z"]), self._pt(x0, right, w["z"] + w["h"]), 22,
                  self._mm(round(w["h"], 1)), "wall.height", True)

    def _section(self, g, x0):
        k = g["kinds"]
        t, b, w = k["tall"], k["base"], k["wall"]
        top = max(g["top_edge"], w["z"] + w["h"], t["z"] + t["h"])
        # back wall and floor
        self._line(self._pt(x0, 0, 0), self._pt(x0, 0, top + 40), self._ink, 2.0)
        self._line(self._pt(x0, 0, 0), self._pt(x0, max(t["d"], b["d"]) + 60, 0), self._ink, 1.5)
        # tall cabinet behind, dashed; base and wall in front
        self._box(x0, 0, t["z"], t["d"], t["h"], "tall", dashed=True)
        self._box(x0, 0, b["z"], b["d"], b["h"], "base")
        self._box(x0, 0, w["z"], w["d"], w["h"], "wall")
        for kind in ("base", "wall"):
            c = k[kind]
            self._top_kind(x0, c, kind)
        if g["plinth_kind"] == "plinth_front":
            front = max(b["d"] - g["plinth_setback"], 0.0)
            self._line(self._pt(x0, front, 0), self._pt(x0, front, g["plinth"]), self._ink, 1.2)
        elif g["plinth_kind"] == "feet":
            for x in (40.0, b["d"] - 60.0):
                self._box(x0, x, 0, 20.0, g["plinth"])
        if g["worktop"] > 0:
            self._box(x0, 0, b["z"] + b["h"], b["d"] + 20.0, g["worktop"])
        # depths
        self._dim(self._pt(x0, 0, 0), self._pt(x0, b["d"], 0), 22, self._mm(b["d"]), "base.depth", False)
        self._dim(self._pt(x0, 0, w["z"]), self._pt(x0, w["d"], w["z"]), 18, self._mm(w["d"]), "wall.depth", False)
        self._dim(self._pt(x0, 0, top), self._pt(x0, t["d"], top), -16, self._mm(t["d"]), "tall.depth", False)
        # kitchen heights on the right
        r = max(t["d"], b["d"], w["d"]) + 20.0
        self._dim(self._pt(x0, r, 0), self._pt(x0, r, g["worktop_height"]), 18,
                  self._mm(g["worktop_height"]), "worktop_height", True)
        self._dim(self._pt(x0, r, g["worktop_height"]), self._pt(x0, r, g["hang_bottom"]), 18,
                  self._mm(round(g["hang_bottom"] - g["worktop_height"], 1)), "hang_distance", True)
        self._dim(self._pt(x0, r, 0), self._pt(x0, r, g["top_edge"]), 58,
                  self._mm(g["top_edge"]), "top_edge", True)

    def _top_kind(self, x0, c, kind):
        """The top panel in the section: one board, or the rails."""
        on = self.highlight == kind + ".top_kind" or (
            self.highlight == "base.rail_width" and "rail" in c["top"])
        colour = self._hi if on else self._ink
        th = 19.0
        z = c["z"] + c["h"] - th
        rail = min(c["rail"], c["d"] / 2)
        spans = {"board": [(0.0, c["d"])], "two_rails": [(0.0, rail), (c["d"] - rail, c["d"])],
                 "rail_front": [(c["d"] - rail, c["d"])], "rail_back": [(0.0, rail)]}.get(c["top"], [])
        p = self._p
        p.setPen(QtGui.QPen(colour, 2.0 if on else 1.0))
        brush = QtGui.QColor(colour)
        brush.setAlpha(90 if on else 50)
        p.setBrush(brush)
        for a, b in spans:
            p.drawRect(self._rect(x0, a, z, b - a, th))


class Watcher(QtCore.QObject):
    """Hover or focus on a field (or its label) highlights its dimension."""

    def __init__(self, sketch, parent=None):
        super().__init__(parent)
        self._sketch = sketch
        self._ids = {}

    def watch(self, widget, path):
        hid = target(path)
        if hid is None:
            return
        self._ids[widget] = hid
        widget.installEventFilter(self)

    def eventFilter(self, obj, event):
        t = event.type()
        if t in (QtCore.QEvent.Enter, QtCore.QEvent.FocusIn):
            self._sketch.set_highlight(self._ids.get(obj))
        elif t in (QtCore.QEvent.Leave, QtCore.QEvent.FocusOut):
            self._sketch.set_highlight(None)
        return False
