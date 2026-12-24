"""
edge_band_field.py - input of the edge band material: kind (choice from the
edge kinds list in the settings) + decor (free text with suggestions from
decors already used). Round Y step 3, D186-D188, user 2026-11-12.

Replaces the free "material" text field per edge (cabinet sides, dividers,
shelves). Stored per edge are "kind" and "decor"; edge_band.material_text
builds the text "ABS U999 ST2".
"""

from PySide6 import QtCore, QtWidgets

import edge_band
import i18n

_tr = i18n.translator("edge_band_field")



def _lies(doc):
    try:
        import project
        return lambda p: project.get(doc, p, None)
    except Exception:
        import settings as ES
        return lambda p: ES.get(p, None)


def boards_decor_suggestions(doc=None):
    """Board decors from all open files and the material defaults (D184),
    with the shown catalogs."""
    import part_material
    listen = []
    try:
        import FreeCAD
        for d in FreeCAD.listDocuments().values():
            for o in d.Objects:
                raw = getattr(o, "BuildList", "")
                if raw:
                    listen.append(raw)
    except Exception:
        pass
    lies = _lies(doc)
    more = [lies(f"materials.{k}.decor") or "" for k, _t in part_material.CATEGORIES
            if not part_material.has_wood(lies(f"materials.{k}.board") or "")]
    return part_material.decors(listen, more, catalogs=True)


def suggestions_set(field, suggestions):
    """Offer matching decors while typing (part of the word, any case);
    free text stays allowed."""
    c = QtWidgets.QCompleter(suggestions, field)
    c.setCaseSensitivity(QtCore.Qt.CaseInsensitive)
    c.setFilterMode(QtCore.Qt.MatchContains)
    field.setCompleter(c)


def decor_suggestions(doc=None):
    """Decors from all open files (boards and edges) and the defaults in the
    settings (D184)."""
    import part_material
    listen = []
    try:
        import FreeCAD
        for d in FreeCAD.listDocuments().values():
            for o in d.Objects:
                raw = getattr(o, "BuildList", "")
                if raw:
                    listen.append(raw)
    except Exception:
        pass
    lies = _lies(doc)
    more = []
    for path in ([f"materials.{k}.decor" for k in
                  ("cabinet", "back_panels", "fronts", "fillers",
                   "drawers", "drawer_bottom")]
                 + ["edge_band.fronts.decor", "materials.cabinet.edge_front"]):
        more.append(lies(path) or "")
    return part_material.decors(listen, more, catalogs=True)


class EdgeMaterial(QtWidgets.QWidget):
    """Material choice + decor (or wood) field in one row (edge model, user
    2026-12-24): the list has only materials; without its own material the
    edge shows the board's start value in grey (edge_band.from_board); the
    field is "decor" for ABS/Melamin/Papier, "wood" for Furnier/Massivholz."""

    editingFinished = QtCore.Signal()

    def __init__(self, parent=None, doc=None):
        super().__init__(parent)
        hb = QtWidgets.QHBoxLayout(self)
        hb.setContentsMargins(0, 0, 0, 0)
        hb.setSpacing(4)
        self.kind = QtWidgets.QComboBox()
        self.kind.setObjectName("edge_kind")
        self.kind.setMinimumWidth(95)
        self.decor = QtWidgets.QLineEdit()
        self.decor.setObjectName("edge_decor")
        self.decor.setMinimumWidth(80)
        self.decor.setMaximumWidth(140)
        hb.addWidget(self.kind)
        hb.addWidget(self.decor)
        self._doc = doc
        self._board = ""
        self._own = ""
        self._kinds = edge_band.kinds(_lies(doc))
        self._completer = QtWidgets.QCompleter(decor_suggestions(doc), self.decor)
        self._completer.setCaseSensitivity(QtCore.Qt.CaseInsensitive)
        self._completer.setFilterMode(QtCore.Qt.MatchContains)
        self._fill("")
        self.kind.activated.connect(self._picked)
        self.decor.editingFinished.connect(self.editingFinished.emit)

    def set_board(self, board_kind):
        """The board's kind: the start value of an edge without its own."""
        self._board = str(board_kind or "")
        self._fill(self._own)

    def _picked(self, *_):
        self._own = (self.kind.currentData() or "").strip()
        self._fill(self._own)
        self.editingFinished.emit()

    def _fill(self, kind):
        """The materials; a stored one no longer in the list stays as its own
        entry. Without its own: the start value from the board, grey."""
        self._own = str(kind or "")
        shown = edge_band.kind_of(self._own, self._board)
        self.kind.blockSignals(True)
        self.kind.clear()
        for a in self._kinds + [x for x in (shown,) if x not in self._kinds]:
            self.kind.addItem(edge_band.kind_name(a), a)
        self.kind.setCurrentIndex(max(0, self.kind.findData(shown)))
        self.kind.setStyleSheet("" if self._own else "color: #888;")
        self.kind.blockSignals(False)
        wood = edge_band.is_wood(shown)
        self.decor.setPlaceholderText(_tr("wood like the board") if wood else _tr("decor like the board"))
        self.decor.setCompleter(None if wood else self._completer)

    def set_(self, kind="", decor=""):
        self._fill(str(kind or ""))
        self.decor.setText(str(decor or ""))

    def set_from(self, e):
        """From an edge entry {"kind", "decor"} (missing -> empty)."""
        e = e or {}
        self.set_(e.get("kind", ""), e.get("decor", ""))

    def value(self):
        return {"kind": self._own, "decor": self.decor.text().strip()}

    def text(self):
        w = self.value()
        return edge_band.material_text(w["kind"], w["decor"])
