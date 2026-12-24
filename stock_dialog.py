"""
stock_dialog.py - the leftover stock (user 2026-12-21, plan zuschnitt-r3.md
S1-S7), only with Settings > Cut list > "Use the stock" on.

StockDialog: the list of leftovers to look at and change by hand (add,
change a cell, delete, undo the last change); with "edge band in stock" on a
second tab with the edge band in meters (K1-K6, user 2026-12-22). Every
change reads the file again first (it may be shared, K7) and a conflict copy
of the cloud next to it is named.
BoardCutDialog: after a board of the cutting plan is cut (3b): what goes
out of stock and which rests come in; the rests can be changed, added or
deleted before OK.

The data is in stock.py.
"""

import html as _html

try:
    from PySide2 import QtWidgets, QtCore
except ImportError:
    from PySide6 import QtWidgets, QtCore

import cut_list as ZL
import i18n
import stock

_tr = i18n.translator("stock_dialog")

def grain_names():
    """Grain choice of a leftover: True along its length, False along its
    width, None no grain."""
    return ((True, _tr("along the length")), (False, _tr("along the width")), (None, _tr("no grain")))


def _grain_box(value):
    cb = QtWidgets.QComboBox()
    for v, t in grain_names():
        cb.addItem(t, v)
    values = [v for v, _t in grain_names()]
    cb.setCurrentIndex(values.index(value) if value in values else 0)
    return cb


def _spin(value, low=0.0, high=6000.0):
    sb = QtWidgets.QDoubleSpinBox()
    sb.setRange(low, high)
    sb.setDecimals(1)
    sb.setSuffix(" mm")
    sb.setValue(float(value or 0))
    return sb


def _kind_box(kind):
    import part_material
    import settings as ES
    cb = QtWidgets.QComboBox()
    cb.setEditable(False)
    kinds = part_material.kinds(lambda p: ES.get(p))
    cb.addItem("", "")
    for k in kinds:
        cb.addItem(part_material.kind_name(k), k)
    if kind and cb.findData(kind) < 0:
        cb.addItem(part_material.kind_name(kind), kind)
    cb.setCurrentIndex(max(0, cb.findData(kind)))
    return cb


def meters(m):
    """3.456 -> "3,46" (cm are enough for a roll), 50.0 -> "50"."""
    t = f"{round(float(m), 2):.2f}".rstrip("0").rstrip(".")
    return t.replace(".", ",") if i18n.language() != "en" else t


def band_text(kind, thickness, decor):
    return ZL._band_text(kind, thickness, decor)


def _edge_kind_box(kind):
    import edge_band
    import settings as ES
    cb = QtWidgets.QComboBox()
    cb.addItem("", "")
    for k in edge_band.kinds(ES.get):
        cb.addItem(edge_band.kind_name(k), k)
    if kind and cb.findData(kind) < 0:
        cb.addItem(edge_band.kind_name(kind), kind)
    cb.setCurrentIndex(max(0, cb.findData(kind)))
    return cb


def conflict_copies(file):
    """Copies the cloud made next to the stock file when two PCs changed it at
    once ("stock (conflicted copy ...).json" or
    "stock-PCNAME.json", depending on the cloud): names, not merged by us."""
    import os
    folder, name = os.path.split(file)
    stem, ext = os.path.splitext(name)
    try:
        names = os.listdir(folder or ".")
    except OSError:
        return []
    return sorted(n for n in names if n != name and n.startswith(stem) and n.endswith(ext)
                  and not n.endswith(".tmp"))


def material_text(s):
    import part_material
    return part_material.text({"kind": s.get("kind", ""), "decor": s.get("decor", "")}) or _tr("No material")


class StockDialog(QtWidgets.QDialog):
    """All leftovers: one row each, cells changed in place."""

    COLUMNS = ("kind", "decor", "d", "l", "b", "grain", "count", "place", "note", "added", "source")

    BAND_COLUMNS = ("kind", "thickness", "decor", "meters", "place", "note")

    def __init__(self, parent=None, file=None):
        super().__init__(parent)
        import settings as ES
        self.file = file or stock.path()
        self.data = stock.load(self.file)
        self.edges_on = bool(ES.get("cutting.stock.edges"))
        self.setWindowTitle(_tr("Stock: leftovers"))
        self.resize(1150, 560)
        vb = QtWidgets.QVBoxLayout(self)
        expl = QtWidgets.QLabel(_tr("Leftover boards you keep. The cutting plan uses them first, the smallest "
                                    "that fits, when material, decor and thickness are the same. Full boards are "
                                    "not counted: their size is in Settings > Cut list. Length and width: what "
                                    "can be used, without damaged edges."))
        expl.setWordWrap(True)
        expl.setEnabled(False)
        vb.addWidget(expl)
        where = QtWidgets.QLabel(_tr("File: {0}").format(self.file))
        where.setObjectName("stock_file")
        where.setEnabled(False)
        where.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
        vb.addWidget(where)
        copies = conflict_copies(self.file)
        self.lbl_conflict = QtWidgets.QLabel(
            _tr("Your cloud made a conflict copy next to the stock file: {0}. Two PCs changed the stock at "
                "the same time. Look at it and take over by hand what is missing, then delete the copy.").format(
                ", ".join(copies)) if copies else "")
        self.lbl_conflict.setObjectName("stock_conflict")
        self.lbl_conflict.setWordWrap(True)
        self.lbl_conflict.setStyleSheet("color: #b00020;")
        self.lbl_conflict.setVisible(bool(copies))
        vb.addWidget(self.lbl_conflict)
        self.tabs = QtWidgets.QTabWidget()
        self.tabs.setObjectName("stock_tabs")
        vb.addWidget(self.tabs, 1)
        self.table = QtWidgets.QTableWidget()
        self.table.setObjectName("stock_table")
        heads = (_tr("Material kind"), _tr("Decor"), _tr("Thickness"), _tr("Length"), _tr("Width"),
                 _tr("Grain"), _tr("Qty"), _tr("Place"), _tr("Note"), _tr("Added"), _tr("From"))
        self.table.setColumnCount(len(heads))
        self.table.setHorizontalHeaderLabels(heads)
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self.tabs.addTab(self.table, _tr("Leftover boards"))
        self.bands = QtWidgets.QTableWidget()
        self.bands.setObjectName("stock_bands")
        heads = (_tr("Edge kind"), _tr("Thickness"), _tr("Decor"), _tr("Meters"), _tr("Place"), _tr("Note"))
        self.bands.setColumnCount(len(heads))
        self.bands.setHorizontalHeaderLabels(heads)
        self.bands.verticalHeader().setVisible(False)
        self.bands.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self.bands.setToolTip(_tr("Edge band in meters, one row per kind, thickness and decor. A new roll: add "
                                  "its meters. Each board cut takes the banded edges of its parts plus the "
                                  "extra at each end (Settings > Cut list). Below 0: missing."))
        if self.edges_on:
            self.tabs.addTab(self.bands, _tr("Edge band"))
        else:
            self.tabs.tabBar().setVisible(False)
        row = QtWidgets.QHBoxLayout()
        self.btn_add = QtWidgets.QPushButton(_tr("Add leftover"))
        self.btn_add.setObjectName("stock_add")
        self.btn_add.clicked.connect(self._add)
        self.btn_delete = QtWidgets.QPushButton(_tr("Delete selected"))
        self.btn_delete.setObjectName("stock_delete")
        self.btn_delete.clicked.connect(self._delete)
        self.btn_undo = QtWidgets.QPushButton(_tr("Undo the last change"))
        self.btn_undo.setObjectName("stock_undo")
        self.btn_undo.clicked.connect(self._undo)
        self.lbl_last = QtWidgets.QLabel("")
        self.lbl_last.setEnabled(False)
        close = QtWidgets.QPushButton(_tr("Close"))
        close.clicked.connect(self.accept)
        for w in (self.btn_add, self.btn_delete, self.btn_undo):
            row.addWidget(w)
        row.addWidget(self.lbl_last, 1)
        row.addWidget(close)
        vb.addLayout(row)
        self._fill()

    def _save(self, data):
        self.data = data
        stock.save(data, self.file)
        self._fill()

    def _commit(self, text, change=None, bands=None):
        """Read the file again (another PC may have changed it, K7), then the
        change on top of that."""
        self._save(stock.commit(stock.load(self.file), text, change, bands))

    def _on_bands(self):
        return self.edges_on and self.tabs.currentWidget() is self.bands

    def _fill(self):
        t = self.table
        sheets = self.data.get("sheets") or []
        t.setRowCount(len(sheets))
        self._widgets = []
        for r, s in enumerate(sheets):
            kind = _kind_box(s["kind"])
            decor = QtWidgets.QLineEdit(s["decor"])
            d = _spin(s["d"], 0, 200)
            l, b = _spin(s["l"]), _spin(s["b"])
            grain = _grain_box(s["grain_along_l"])
            count = QtWidgets.QSpinBox()
            count.setRange(0, 999)
            count.setValue(int(s["count"]))
            place = QtWidgets.QLineEdit(s["place"])
            note = QtWidgets.QLineEdit(s["note"])
            for c, w in enumerate((kind, decor, d, l, b, grain, count, place, note)):
                t.setCellWidget(r, c, w)
            for c, v in ((9, s["added"]), (10, s["source"])):
                it = QtWidgets.QTableWidgetItem(v)
                it.setFlags(it.flags() & ~QtCore.Qt.ItemIsEditable)
                it.setToolTip(v)
                t.setItem(r, c, it)
            sid = s["id"]

            def take(*_a, sid=sid, w=(kind, decor, d, l, b, grain, count, place, note)):
                self._change_row(sid, w)
            kind.currentIndexChanged.connect(take)
            grain.currentIndexChanged.connect(take)
            for e in (decor, place, note):
                e.editingFinished.connect(take)
            for e in (d, l, b, count):
                e.editingFinished.connect(take)
            self._widgets.append((sid, (kind, decor, d, l, b, grain, count, place, note)))
        t.resizeColumnsToContents()
        t.horizontalHeader().setStretchLastSection(True)
        self._fill_bands()
        self.btn_undo.setEnabled(stock.can_undo(self.data))
        last = stock.last_text(self.data)
        self.lbl_last.setText(_tr("Last change: {0}").format(last) if last else "")

    def _fill_bands(self):
        t = self.bands
        bands = self.data.get("bands") or []
        t.setRowCount(len(bands))
        self._band_widgets = []
        for r, b in enumerate(bands):
            kind = _edge_kind_box(b["kind"])
            thickness = _spin(b["thickness"], 0, 20)
            decor = QtWidgets.QLineEdit(b["decor"])
            meters = QtWidgets.QDoubleSpinBox()
            meters.setRange(-99999.0, 99999.0)
            meters.setDecimals(2)
            meters.setSuffix(" m")
            meters.setValue(float(b["meters"]))
            if float(b["meters"]) < 0:
                meters.setStyleSheet("color: #b00020;")
                meters.setToolTip(_tr("Missing: {0} m").format(meters(-float(b["meters"]))))
            place = QtWidgets.QLineEdit(b["place"])
            note = QtWidgets.QLineEdit(b["note"])
            w = (kind, thickness, decor, meters, place, note)
            for c, x in enumerate(w):
                t.setCellWidget(r, c, x)
            bid = b["id"]

            def take(*_a, bid=bid, w=w):
                self._change_band(bid, w)
            kind.currentIndexChanged.connect(take)
            for e in (thickness, decor, meters, place, note):
                e.editingFinished.connect(take)
            self._band_widgets.append((bid, w))
        t.resizeColumnsToContents()
        t.horizontalHeader().setStretchLastSection(True)

    def _change_band(self, bid, w):
        kind, thickness, decor, meters, place, note = w
        v = {"kind": kind.currentData() or "", "thickness": thickness.value(), "decor": decor.text().strip(),
             "meters": round(meters.value(), 2), "place": place.text(), "note": note.text()}
        b = next((x for x in self.data.get("bands") or [] if x["id"] == bid), None)
        if b is None or all(b.get(k) == v[k] for k in v):
            return

        def bands(list_):
            for x in list_:
                if x["id"] == bid:
                    x.update(v)
        QtCore.QTimer.singleShot(0, lambda: self._commit(_tr("changed by hand"), bands=bands))

    def _values(self, w):
        kind, decor, d, l, b, grain, count, place, note = w
        return {"kind": kind.currentData() or "", "decor": decor.text().strip(), "d": d.value(),
                "l": l.value(), "b": b.value(), "grain_along_l": grain.currentData(),
                "count": count.value(), "place": place.text(), "note": note.text()}

    def _change_row(self, sid, w):
        v = self._values(w)
        s = stock.by_id(self.data, sid)
        if s is None or all(s.get(k) == v[k] for k in v):
            return

        def change(sheets):
            for x in sheets:
                if x["id"] == sid:
                    x.update(v)
        QtCore.QTimer.singleShot(0, lambda: self._commit(_tr("changed by hand"), change))

    def _add(self):
        import datetime
        if self._on_bands():
            new = {"kind": "", "thickness": 2.0, "decor": "", "meters": 0.0}
            self._commit(_tr("edge band added by hand"), bands=lambda bl: bl.append(new))
            return
        new = {"kind": "", "decor": "", "d": 19.0, "l": 1000.0, "b": 500.0, "grain_along_l": True, "count": 1,
               "added": datetime.date.today().isoformat(), "source": _tr("by hand")}
        self._commit(_tr("added by hand"), lambda sh: sh.append(new))

    def _delete(self):
        if self._on_bands():
            rows = sorted({i.row() for i in self.bands.selectionModel().selectedRows()})
            ids = {self._band_widgets[r][0] for r in rows if r < len(self._band_widgets)}
            if ids:
                self._commit(_tr("edge band deleted by hand"),
                             bands=lambda bl: bl.__setitem__(slice(None), [x for x in bl if x["id"] not in ids]))
            return
        rows = sorted({i.row() for i in self.table.selectionModel().selectedRows()})
        if not rows:
            return
        ids = {self._widgets[r][0] for r in rows if r < len(self._widgets)}
        self._commit(_tr("deleted by hand"),
                     lambda sh: sh.__setitem__(slice(None), [x for x in sh if x["id"] not in ids]))

    def _undo(self):
        self._save(stock.undo(stock.load(self.file)))


class BoardCutDialog(QtWidgets.QDialog):
    """3b, per board: out of stock (the used leftover; a full board is not
    counted) and in (the rests over the minimum size). The rests can be
    changed, added and deleted; place and note go with all of them."""

    def __init__(self, parent, board, material, title="", stock_data=None, band_use=None):
        super().__init__(parent)
        self.board = board
        self.kind, self.decor, self.d = material
        self.title = title
        self.setWindowTitle(_tr("Board cut"))
        self.resize(640, 460)
        vb = QtWidgets.QVBoxLayout(self)
        vb.addWidget(QtWidgets.QLabel(f"<b>{_html.escape(title)}</b>"))
        L, B = board["board"]
        mat = material_text({"kind": self.kind, "decor": self.decor}) + f", {ZL.number(self.d)} mm"
        if board.get("source") == "leftover":
            s = stock.by_id(stock_data or {}, board.get("leftover_id"))
            where = f" ({s['place']})" if s and s.get("place") else ""
            out = _tr("Out of stock: leftover {0} × {1}, {2}{3}.").format(ZL.number(L), ZL.number(B), mat, where)
        else:
            out = _tr("A full board {0} × {1} was used ({2}). Full boards are not counted in stock.").format(
                ZL.number(L), ZL.number(B), mat)
        lbl = QtWidgets.QLabel(out)
        lbl.setObjectName("cut_out_text")
        lbl.setWordWrap(True)
        vb.addWidget(lbl)
        if band_use:
            # K4: the edge band of these parts comes off the stock with OK
            lines = []
            for k, m in sorted(band_use.items()):
                b = stock.band_by_key(stock_data or {}, k)
                if b is None:
                    after = _tr("not in stock")
                else:
                    rest = float(b["meters"]) - m
                    after = (_tr("{0} m left").format(meters(rest)) if rest >= 0 else
                             _tr("{0} m missing").format(meters(-rest)))
                lines.append(f"{_html.escape(band_text(*k))}: {meters(m)} m ({_html.escape(after)})")
            bl = QtWidgets.QLabel(_tr("Edge band out of stock:") + "<br>" + "<br>".join(lines))
            bl.setObjectName("cut_band_text")
            bl.setWordWrap(True)
            vb.addWidget(bl)
        vb.addWidget(QtWidgets.QLabel(_tr("Into stock (change, add or delete before OK):")))
        self.table = QtWidgets.QTableWidget(0, 4)
        self.table.setObjectName("cut_in_table")
        self.table.setHorizontalHeaderLabels([_tr("Length"), _tr("Width"), _tr("Grain"), _tr("Qty")])
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        vb.addWidget(self.table, 1)
        for r in board.get("offcuts") or []:
            self.add_row(r["l"], r["b"], r["grain_along_l"])
        row = QtWidgets.QHBoxLayout()
        add = QtWidgets.QPushButton(_tr("Add leftover"))
        add.setObjectName("cut_in_add")
        add.clicked.connect(lambda: self.add_row(500.0, 300.0, True))
        delete = QtWidgets.QPushButton(_tr("Delete selected"))
        delete.setObjectName("cut_in_delete")
        delete.clicked.connect(self._delete)
        row.addWidget(add)
        row.addWidget(delete)
        row.addStretch(1)
        vb.addLayout(row)
        form = QtWidgets.QFormLayout()
        self.place = QtWidgets.QLineEdit("")
        self.place.setObjectName("cut_place")
        self.note = QtWidgets.QLineEdit("")
        self.note.setObjectName("cut_note")
        form.addRow(_tr("Place:"), self.place)
        form.addRow(_tr("Note:"), self.note)
        vb.addLayout(form)
        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        buttons.button(QtWidgets.QDialogButtonBox.Ok).setText(_tr("Board cut"))
        buttons.button(QtWidgets.QDialogButtonBox.Cancel).setText(_tr("Cancel"))
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        vb.addWidget(buttons)

    def add_row(self, l, b, grain):
        r = self.table.rowCount()
        self.table.insertRow(r)
        count = QtWidgets.QSpinBox()
        count.setRange(1, 99)
        for c, w in enumerate((_spin(l), _spin(b), _grain_box(grain), count)):
            self.table.setCellWidget(r, c, w)
        self.table.resizeColumnsToContents()

    def _delete(self):
        for r in sorted({i.row() for i in self.table.selectionModel().selectedRows()}, reverse=True):
            self.table.removeRow(r)

    def new_sheets(self):
        """The rests as stock sheets."""
        import datetime
        out = []
        for r in range(self.table.rowCount()):
            l, b, g, n = (self.table.cellWidget(r, c) for c in range(4))
            if l.value() <= 0 or b.value() <= 0:
                continue
            out.append({"kind": self.kind, "decor": self.decor, "d": self.d, "l": l.value(), "b": b.value(),
                        "grain_along_l": g.currentData(), "count": n.value(), "place": self.place.text(),
                        "note": self.note.text(), "added": datetime.date.today().isoformat(),
                        "source": self.title})
        return out
