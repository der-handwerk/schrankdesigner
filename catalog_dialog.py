"""
catalog_dialog.py - the catalog window (plan material-katalog.md C3, C4,
C10; user 2026-12-22), from Settings > Edges + material > Catalogs.

CatalogDialog: every catalog (shipped makers, own and dealer lists) with a
tick "shown", up / down (the higher list wins on sheet sizes), import a
table file, delete an own list. Saves at once (settings catalog.order,
catalog.off).
ImportDialog: a CSV or Excel file of a dealer or maker -> own catalog:
name, dealer or maker, which column is what (guessed from the headers,
kept for the next list), default board type, preview.
"""

import json
import os

try:
    from PySide2 import QtWidgets, QtCore
except ImportError:
    from PySide6 import QtWidgets, QtCore

import catalog
import catalog_import
import i18n

_tr = i18n.translator("catalog_dialog")


def _save_settings(order, off):
    import settings as ES
    data = json.loads(json.dumps(ES.load()))
    c = data.setdefault("catalog", {})
    c["order"] = list(order)
    c["off"] = sorted(set(off))
    ES.save(data)


def field_names():
    return {"decor": _tr("Decor number"), "structure": _tr("Structure"), "name": _tr("Decor name"),
            "type": _tr("Board type"), "d": _tr("Thickness"), "l": _tr("Length"), "b": _tr("Width"),
            "size": _tr("Size (L × W in one column)"), "grain": _tr("Grain"), "widths": _tr("Edge widths"),
            "article": _tr("Article number"), "price": _tr("Price")}


def type_names():
    import part_material
    out = [(t, part_material.kind_name(t)) for t in ("chipboard", "mdf", "plywood", "blockboard", "solid_wood")]
    return out + [("hpl", _tr("HPL / laminate")), ("compact", _tr("Compact board")),
                  ("worktop", _tr("Worktop")), ("edge", _tr("Edge band"))]


class CatalogDialog(QtWidgets.QDialog):

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(_tr("Catalogs"))
        self.resize(860, 420)
        vb = QtWidgets.QVBoxLayout(self)
        expl = QtWidgets.QLabel(_tr(
            "Which decor exists on which board, thickness and size. Ticked lists are used: decor suggestions, "
            "sheet size and grain in the cutting plan, notes in the cut list. A product counts as available "
            "when any ticked list has it; on sizes the higher list wins. Your dealer's list (Excel or CSV) "
            "can be imported."))
        expl.setWordWrap(True)
        expl.setEnabled(False)
        vb.addWidget(expl)
        self.table = QtWidgets.QTableWidget(0, 6)
        self.table.setObjectName("catalog_table")
        self.table.setHorizontalHeaderLabels([_tr("Shown"), _tr("Name"), _tr("Kind"), _tr("Decors"),
                                              _tr("Articles"), _tr("Source")])
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QtWidgets.QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        vb.addWidget(self.table, 1)
        row = QtWidgets.QHBoxLayout()
        self.btn_up = QtWidgets.QPushButton(_tr("Up"))
        self.btn_up.setObjectName("catalog_up")
        self.btn_up.clicked.connect(lambda: self._move(-1))
        self.btn_down = QtWidgets.QPushButton(_tr("Down"))
        self.btn_down.setObjectName("catalog_down")
        self.btn_down.clicked.connect(lambda: self._move(1))
        self.btn_import = QtWidgets.QPushButton(_tr("Import list …"))
        self.btn_import.setObjectName("catalog_import")
        self.btn_import.clicked.connect(self._import)
        self.btn_delete = QtWidgets.QPushButton(_tr("Delete own list"))
        self.btn_delete.setObjectName("catalog_delete")
        self.btn_delete.clicked.connect(self._delete)
        close = QtWidgets.QPushButton(_tr("Close"))
        close.clicked.connect(self.accept)
        for w in (self.btn_up, self.btn_down, self.btn_import, self.btn_delete):
            row.addWidget(w)
        row.addStretch(1)
        row.addWidget(close)
        vb.addLayout(row)
        self._fill()

    # ── state ──────────────────────────────────────────────────────────────
    def _state(self):
        import settings as ES
        lists = catalog.all_lists()
        off = set(ES.get("catalog.off") or [])
        order = [c["id"] for c in catalog.ordered(lists, ES.get("catalog.order") or [], [])]
        return lists, order, off

    def _fill(self, select=None):
        lists, order, off = self._state()
        by_id = {c["id"]: c for c in lists}
        self.order, self.off = order, off
        t = self.table
        t.setRowCount(len(order))
        for r, cid in enumerate(order):
            c = by_id[cid]
            box = QtWidgets.QCheckBox()
            box.setChecked(cid not in off)
            box.toggled.connect(lambda on, cid=cid: self._shown(cid, on))
            cell = QtWidgets.QWidget()
            hb = QtWidgets.QHBoxLayout(cell)
            hb.setContentsMargins(6, 0, 0, 0)
            hb.addWidget(box)
            t.setCellWidget(r, 0, cell)
            kind = _tr("Dealer") if c["kind"] == "dealer" else _tr("Maker")
            if c["shipped"]:
                kind += " " + _tr("(shipped)")
            for col, v in enumerate((c["name"], kind, str(len(c["decors"])), str(len(c["articles"])),
                                     " ".join(x for x in (c["date"], c["source"]) if x)), start=1):
                it = QtWidgets.QTableWidgetItem(v)
                it.setToolTip(v)
                t.setItem(r, col, it)
        t.resizeColumnsToContents()
        t.horizontalHeader().setStretchLastSection(True)
        if select is not None and select in order:
            t.selectRow(order.index(select))

    def _selected(self):
        rows = self.table.selectionModel().selectedRows()
        return self.order[rows[0].row()] if rows else None

    def _shown(self, cid, on):
        off = set(self.off)
        (off.discard if on else off.add)(cid)
        self.off = off
        _save_settings(self.order, off)

    def _move(self, step):
        cid = self._selected()
        if cid is None:
            return
        i = self.order.index(cid)
        j = i + step
        if not 0 <= j < len(self.order):
            return
        order = list(self.order)
        order[i], order[j] = order[j], order[i]
        _save_settings(order, self.off)
        self._fill(select=cid)

    def _delete(self):
        cid = self._selected()
        c = next((x for x in catalog.all_lists() if x["id"] == cid), None)
        if c is None or c["shipped"]:
            return
        answer = QtWidgets.QMessageBox.question(self, _tr("Delete own list"),
                                                _tr("Delete the list \"{0}\"?").format(c["name"]))
        if answer != QtWidgets.QMessageBox.Yes:
            return
        try:
            os.remove(c["file"])
        except OSError:
            pass
        catalog._cache["stamp"] = None
        _save_settings([x for x in self.order if x != cid], [x for x in self.off if x != cid])
        self._fill()

    def _import(self):
        path, _f = QtWidgets.QFileDialog.getOpenFileName(self, _tr("Import list"), "",
                                                         _tr("Tables (*.xlsx *.csv *.txt)"))
        if not path:
            return
        dlg = ImportDialog(self, path)
        if dlg.exec_():
            self._fill(select=dlg.saved_id)


class ImportDialog(QtWidgets.QDialog):
    """One table file -> own catalog."""

    PREVIEW = 12

    def __init__(self, parent, path, rows=None):
        super().__init__(parent)
        self.path = path
        self.saved_id = None
        self.setWindowTitle(_tr("Import list"))
        self.resize(980, 600)
        try:
            self.rows = rows if rows is not None else catalog_import.read_table(path)
        except Exception as e:
            self.rows = []
            QtWidgets.QMessageBox.warning(self, _tr("Import list"), _tr("The file cannot be read: {0}").format(e))
        self.head = catalog_import.header_row(self.rows) if self.rows else 0
        header = self.rows[self.head] if self.rows else []
        name = os.path.splitext(os.path.basename(path))[0]
        old = next((c for c in catalog.all_lists() if not c["shipped"] and c["name"] == name), None)
        mapping = dict(old["mapping"].get("columns", {})) if old else {}
        mapping = {k: v for k, v in mapping.items() if isinstance(v, int) and v < len(header)} \
            or catalog_import.guess(header)

        vb = QtWidgets.QVBoxLayout(self)
        form = QtWidgets.QFormLayout()
        self.name = QtWidgets.QLineEdit(name)
        self.name.setObjectName("import_name")
        form.addRow(_tr("Name of the list:"), self.name)
        self.kind = QtWidgets.QComboBox()
        self.kind.setObjectName("import_kind")
        self.kind.addItem(_tr("Dealer (what you can buy there)"), "dealer")
        self.kind.addItem(_tr("Maker"), "maker")
        form.addRow(_tr("Kind:"), self.kind)
        self.default_type = QtWidgets.QComboBox()
        self.default_type.setObjectName("import_default_type")
        for t, n in type_names():
            self.default_type.addItem(n, t)
        form.addRow(_tr("Board type when the list does not say:"), self.default_type)
        self.head_spin = QtWidgets.QSpinBox()
        self.head_spin.setRange(1, max(1, len(self.rows)))
        self.head_spin.setValue(self.head + 1)
        self.head_spin.valueChanged.connect(self._head_changed)
        form.addRow(_tr("Row with the column names:"), self.head_spin)
        vb.addLayout(form)

        vb.addWidget(QtWidgets.QLabel(_tr("Which column is what (guessed from the column names):")))
        grid = QtWidgets.QGridLayout()
        self.columns = {}
        for i, (f, label) in enumerate(field_names().items()):
            cb = QtWidgets.QComboBox()
            cb.setObjectName("import_col_" + f)
            grid.addWidget(QtWidgets.QLabel(label), i // 3, (i % 3) * 2)
            grid.addWidget(cb, i // 3, (i % 3) * 2 + 1)
            self.columns[f] = cb
        vb.addLayout(grid)
        self._column_items(header, mapping)

        self.preview = QtWidgets.QTableWidget()
        self.preview.setObjectName("import_preview")
        self.preview.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        vb.addWidget(self.preview, 1)
        self.lbl_count = QtWidgets.QLabel("")
        self.lbl_count.setObjectName("import_count")
        vb.addWidget(self.lbl_count)
        for cb in self.columns.values():
            cb.currentIndexChanged.connect(self._update)
        self.default_type.currentIndexChanged.connect(self._update)

        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        buttons.button(QtWidgets.QDialogButtonBox.Ok).setText(_tr("Save list"))
        buttons.button(QtWidgets.QDialogButtonBox.Cancel).setText(_tr("Cancel"))
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        vb.addWidget(buttons)
        self._update()

    def _column_items(self, header, mapping):
        for f, cb in self.columns.items():
            cb.blockSignals(True)
            cb.clear()
            cb.addItem(_tr("(none)"), None)
            for i, h in enumerate(header):
                cb.addItem(f"{i + 1}: {h}" if h else str(i + 1), i)
            idx = cb.findData(mapping.get(f)) if f in mapping else 0
            cb.setCurrentIndex(max(0, idx))
            cb.blockSignals(False)

    def _head_changed(self, v):
        self.head = v - 1
        header = self.rows[self.head] if self.rows else []
        self._column_items(header, catalog_import.guess(header))
        self._update()

    def mapping(self):
        return {f: cb.currentData() for f, cb in self.columns.items() if cb.currentData() is not None}

    def result(self):
        return catalog_import.articles(self.rows, self.mapping(), start=self.head + 1,
                                       default_type=self.default_type.currentData())

    def _update(self, *_a):
        arts = self.result()
        names = dict(type_names())
        cols = ("decor", "structure", "name", "type", "d", "l", "b", "grain", "widths", "article")
        heads = field_names()
        p = self.preview
        p.setColumnCount(len(cols))
        p.setHorizontalHeaderLabels([heads[c] for c in cols])
        p.setRowCount(min(self.PREVIEW, len(arts)))
        for r, a in enumerate(arts[:self.PREVIEW]):
            for c, f in enumerate(cols):
                v = a.get(f)
                if f == "type":
                    v = names.get(v, v)
                elif f == "grain":
                    v = {True: _tr("yes"), False: _tr("no")}.get(v, "")
                elif f == "widths":
                    v = ", ".join(str(x) for x in v)
                elif isinstance(v, float):
                    v = ("%g" % v) if v else ""
                p.setItem(r, c, QtWidgets.QTableWidgetItem(str(v or "")))
        p.resizeColumnsToContents()
        self.lbl_count.setText(_tr("{0} articles from {1} rows.").format(len(arts), max(0, len(self.rows) - self.head - 1)))

    def _save(self):
        arts = self.result()
        name = self.name.text().strip()
        if not name or not arts:
            QtWidgets.QMessageBox.warning(self, _tr("Import list"),
                                          _tr("Give the list a name and choose at least the decor column."))
            return
        path = catalog.save_own(name, self.kind.currentData(), arts, source=os.path.basename(self.path),
                                mapping={"columns": self.mapping(), "header_row": self.head,
                                         "default_type": self.default_type.currentData()})
        self.saved_id = "own:" + os.path.splitext(os.path.basename(path))[0]
        self.accept()
