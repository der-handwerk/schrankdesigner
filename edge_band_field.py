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
    with the Egger list."""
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
    more = [lies(f"materials.{k}.decor") or "" for k, _t in part_material.CATEGORIES]
    return part_material.decors(listen, more, egger=True)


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
                 + [f"edge_band.{k}.decor" for k in
                    ("front", "back", "top", "bottom", "fronts")]):
        more.append(lies(path) or "")
    return part_material.decors(listen, more, egger=True)


class EdgeMaterial(QtWidgets.QWidget):
    """Kind choice + decor field in one row."""

    editingFinished = QtCore.Signal()

    def __init__(self, parent=None, doc=None):
        super().__init__(parent)
        hb = QtWidgets.QHBoxLayout(self)
        hb.setContentsMargins(0, 0, 0, 0)
        hb.setSpacing(4)
        self.kind = QtWidgets.QComboBox()
        self.kind.setObjectName("edge_kind")
        self.kind.setMinimumWidth(95)
        self.kind.setPlaceholderText(_tr("Kind"))
        self.decor = QtWidgets.QLineEdit()
        self.decor.setObjectName("edge_decor")
        self.decor.setPlaceholderText(_tr("Decor"))
        self.decor.setMinimumWidth(80)
        self.decor.setMaximumWidth(140)
        hb.addWidget(self.kind)
        hb.addWidget(self.decor)
        self._doc = doc
        self._kinds = edge_band.kinds(_lies(doc))
        self._fill("")
        c = QtWidgets.QCompleter(decor_suggestions(doc), self.decor)
        c.setCaseSensitivity(QtCore.Qt.CaseInsensitive)
        c.setFilterMode(QtCore.Qt.MatchContains)
        self.decor.setCompleter(c)
        self.kind.activated.connect(lambda *_: self.editingFinished.emit())
        self.decor.editingFinished.connect(self.editingFinished.emit)

    def _fill(self, kind):
        """Empty + edge kinds; a stored kind that is no longer in the list stays
        as its own entry."""
        self.kind.blockSignals(True)
        self.kind.clear()
        self.kind.addItem("", "")
        for a in self._kinds:
            self.kind.addItem(edge_band.kind_name(a), a)
        if kind and kind not in self._kinds:
            self.kind.addItem(edge_band.kind_name(kind), kind)
        # no kind: choice empty, grey "Art" (the empty entry stays for resetting)
        self.kind.setCurrentIndex(max(0, self.kind.findData(kind)) if kind else -1)
        self.kind.blockSignals(False)

    def set_(self, kind="", decor=""):
        self._fill(str(kind or ""))
        self.decor.setText(str(decor or ""))

    def set_from(self, e):
        """From an edge entry {"kind", "decor"} (missing -> empty)."""
        e = e or {}
        self.set_(e.get("kind", ""), e.get("decor", ""))

    def value(self):
        return {"kind": (self.kind.currentData() or "").strip(),
                "decor": self.decor.text().strip()}

    def text(self):
        w = self.value()
        return edge_band.material_text(w["kind"], w["decor"])
