"""
survey_dialog.py - "Load survey" in the room window (Aufmass app, phase 1,
user 2026-11-29). Choose a file (ZIP or JSON), confirm or change the back
wall (D510), take the room into the room window. Nothing is written before
Apply; then the photos also go into the folder aufmass_fotos next to the
file.

Only in a file without a room (D503). The logic is in survey.py.
"""

import math
import os

try:
    from PySide2 import QtWidgets, QtCore, QtGui
except ImportError:
    from PySide6 import QtWidgets, QtCore, QtGui

import survey as A
import room as R
import i18n

_tr = i18n.translator("survey_dialog")

class _Plan(QtWidgets.QWidget):
    """Floor plan from the survey: walls with number and length, the back one
    blue. Clicking a wall makes it the back wall."""

    def __init__(self, points, back, parent=None):
        super().__init__(parent)
        self.points = points
        self.back = back
        self.setMinimumSize(460, 360)
        self.setMouseTracking(True)
        self._over = None

    def _abb(self):
        xs = [p[0] for p in self.points]
        ys = [p[1] for p in self.points]
        margin = 50.0
        w = max(max(xs) - min(xs), 1.0)
        h = max(max(ys) - min(ys), 1.0)
        s = min((self.width() - 2 * margin) / w, (self.height() - 2 * margin) / h)
        ox = margin + (self.width() - 2 * margin - w * s) / 2
        oy = margin + (self.height() - 2 * margin - h * s) / 2
        # y up in the plan, down on screen
        return lambda p: QtCore.QPointF(ox + (p[0] - min(xs)) * s, oy + (max(ys) - p[1]) * s)

    def _wall_at(self, pos):
        abb = self._abb()
        n = len(self.points)
        best, dmin = None, 18.0
        for i in range(n):
            a, b = abb(self.points[i]), abb(self.points[(i + 1) % n])
            dx, dy = b.x() - a.x(), b.y() - a.y()
            l2 = dx * dx + dy * dy or 1.0
            t = max(0.0, min(1.0, ((pos.x() - a.x()) * dx + (pos.y() - a.y()) * dy) / l2))
            d = math.hypot(a.x() + t * dx - pos.x(), a.y() + t * dy - pos.y())
            if d < dmin:
                best, dmin = i, d
        return best

    def mouseMoveEvent(self, ev):
        pos = ev.position() if hasattr(ev, "position") else ev.pos()
        w = self._wall_at(pos)
        if w != self._over:
            self._over = w
            self.setCursor(QtCore.Qt.PointingHandCursor if w is not None else QtCore.Qt.ArrowCursor)
            self.update()

    def mousePressEvent(self, ev):
        pos = ev.position() if hasattr(ev, "position") else ev.pos()
        w = self._wall_at(pos)
        if w is not None:
            self.back = w
            self.update()

    def paintEvent(self, _ev):
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        pal = self.palette()
        p.fillRect(self.rect(), pal.color(QtGui.QPalette.Base))
        abb = self._abb()
        n = len(self.points)
        poly = QtGui.QPolygonF([abb(q) for q in self.points])
        p.setPen(QtCore.Qt.NoPen)
        p.setBrush(QtGui.QColor(128, 128, 128, 40))
        p.drawPolygon(poly)
        text_color = pal.color(QtGui.QPalette.Text)
        for i in range(n):
            a, b = abb(self.points[i]), abb(self.points[(i + 1) % n])
            back = i == self.back
            color = QtGui.QColor(47, 111, 208) if back else (
                QtGui.QColor(120, 160, 220) if i == self._over else text_color)
            p.setPen(QtGui.QPen(color, 5 if back else 2))
            p.drawLine(a, b)
            # number and length outside next to the wall middle
            mx, my = (a.x() + b.x()) / 2, (a.y() + b.y()) / 2
            dx, dy = b.x() - a.x(), b.y() - a.y()
            l = math.hypot(dx, dy) or 1.0
            # room to the right of the walking direction (screen: y down) -> outside left
            nx, ny = dy / l, -dx / l
            length = math.hypot(self.points[(i + 1) % n][0] - self.points[i][0],
                                self.points[(i + 1) % n][1] - self.points[i][1])
            txt = f"{_tr('Back') + ': ' if back else ''}{length:.0f}"
            f = p.font()
            f.setBold(back)
            p.setFont(f)
            p.setPen(color)
            r = QtCore.QRectF(mx + nx * 22 - 80, my + ny * 22 - 10, 160, 20)
            p.drawText(r, QtCore.Qt.AlignCenter, txt)
        p.end()


class BackChoice(QtWidgets.QDialog):
    """D510: which wall is the back? Preselected the one from the app."""

    def __init__(self, points, back, name="", parent=None):
        super().__init__(parent)
        self.setObjectName("aufmass_hinten")
        self.setWindowTitle(_tr("Load survey"))
        v = QtWidgets.QVBoxLayout(self)
        head = QtWidgets.QLabel((f"<b>{name}</b><br>" if name else "")
                                + _tr("Which wall is at the back? Blue is the wall from the survey. A click on "
                                      "another wall changes it. After that the order of the walls stays fixed."
                                      ))
        head.setWordWrap(True)
        v.addWidget(head)
        self.plan = _Plan(points, back, self)
        self.plan.setObjectName("aufmass_plan")
        v.addWidget(self.plan, 1)
        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        buttons.button(QtWidgets.QDialogButtonBox.Ok).setText(_tr("Apply"))
        buttons.button(QtWidgets.QDialogButtonBox.Cancel).setText(_tr("Cancel"))
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        v.addWidget(buttons)
        self.resize(560, 500)

    @property
    def back(self):
        return self.plan.back


def photo_folder(doc):
    """Folder for the photos: next to the file, else in the home folder."""
    base = os.path.dirname(doc.FileName) if getattr(doc, "FileName", "") else \
        os.path.expanduser("~/SchrankDesigner_Aufmass")
    return os.path.join(base, "aufmass_fotos")


def load(dlg, path=None, back=None, ask=True):
    """'Load survey' in the room window dlg. path/back for checks (without file
    dialog or without asking). -> report or None (cancelled, not possible)."""
    if R.present(R.read(dlg.doc)):
        if ask:
            QtWidgets.QMessageBox.information(
                dlg, _tr("Load survey"),
                _tr("This file already has a room. You load a survey into a file without a room."))
        return None
    if path is None:
        path, _f = QtWidgets.QFileDialog.getOpenFileName(
            dlg, _tr("Load survey"), os.path.expanduser("~"),
            _tr("Survey") + " (*.zip *.html *.json)")
        if not path:
            return None
    try:
        data, photos = A.read(path)
        error, _h = A.check(data)
        if error:
            raise ValueError(" ".join(_tr(f) for f in error))
        points, h_file = A.floor_plan(data)
        if back is None:
            if ask:
                choice = BackChoice(points, h_file, (data.get("project") or {}).get("name", ""), dlg)
                if not choice.exec_():
                    return None
                back = choice.back
            else:
                back = h_file
        r, report = A.to_room(data, back=back, file=path)
    except ValueError as e:
        if ask:
            QtWidgets.QMessageBox.warning(dlg, _tr("Load survey"), _tr(str(e)))
        return None
    # into the file only with Apply; the photos then too
    dlg._survey_photos = photos
    dlg.selection = None
    dlg.middle = 0
    dlg._plan_dir = None
    dlg._new(r)
    if ask:
        QtWidgets.QMessageBox.information(
            dlg, _tr("Load survey"),
            A.report_text(report, _tr) + "\n\n" + _tr("With Apply the room goes into the file."))
    return report


def photos_store(dlg):
    """On Apply: photos of the loaded survey next to the file."""
    photos = getattr(dlg, "_survey_photos", None)
    if not photos:
        return 0
    folder = photo_folder(dlg.doc)
    n = A.photos_save(photos, folder)
    if isinstance(dlg.r.get("survey"), dict):
        dlg.r["survey"]["photo_folder"] = folder
    dlg._survey_photos = None
    return n
