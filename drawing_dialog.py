"""
drawing_dialog.py - the one window before the drawing export (plan
zeichnung-ausgabe.md F1, F2, F4, user 2026-12-29): folder, which cabinets
and sheets, start page, single SVG files, open afterwards. Nothing comes
up after the export; only the overwrite question in between.
"""

import os

try:
    from PySide2 import QtWidgets, QtCore
except ImportError:
    from PySide6 import QtWidgets, QtCore

import i18n
import svg_builder as SB
import drawing_export as DE

_tr = i18n.translator("drawing_dialog")

# chosen folder per file, for this FreeCAD session (F2: the default stays
# next to the FCStd, a folder chosen once is offered again)
_FOLDERS = {}

_ROLE_OBJ = QtCore.Qt.UserRole
_ROLE_KEY = QtCore.Qt.UserRole + 1


def _check(at):
    return QtCore.Qt.Checked if at else QtCore.Qt.Unchecked


class DrawingDialog(QtWidgets.QDialog):

    def __init__(self, doc, selected=(), parent=None):
        super().__init__(parent)
        self.doc = doc
        self.setObjectName("drawing_export")
        self.setWindowTitle(_tr("Drawings"))
        self.setMinimumWidth(460)
        objs = DE.objects(doc)
        names = {o.Name for o in selected}
        # nothing selected: all (user 2026-12-29)
        ticked = {o.Name for o in objs if o.Name in names} or {o.Name for o in objs}
        # an L worktop: its own entry after the cabinets (user 2026-12-30),
        # ticked with any of its cabinets
        self._sets = {w.Name: w for w in DE.worktop_sets(doc)}
        ticked |= {n for n, w in self._sets.items() if any(m.Name in ticked for m in w.cabinets)}
        objs = objs + list(self._sets.values())
        v = QtWidgets.QVBoxLayout(self)

        v.addWidget(QtWidgets.QLabel(_tr("Folder:")))
        row = QtWidgets.QHBoxLayout()
        self.folder = QtWidgets.QLineEdit(_FOLDERS.get(doc.Name) or SB.project_dir(doc))
        self.folder.setObjectName("drawing_folder")
        row.addWidget(self.folder, 1)
        b = QtWidgets.QPushButton(_tr("Change ..."))
        b.clicked.connect(self._choose)
        row.addWidget(b)
        v.addLayout(row)

        v.addWidget(QtWidgets.QLabel(_tr("Which cabinets and sheets?")))
        self.tree = QtWidgets.QTreeWidget()
        self.tree.setObjectName("drawing_tree")
        self.tree.setHeaderHidden(True)
        self.tree.setMinimumHeight(260)
        self._items = []
        for o in objs:
            it = QtWidgets.QTreeWidgetItem(self.tree, [o.Label])
            it.setData(0, _ROLE_OBJ, o.Name)
            it.setFlags(it.flags() | QtCore.Qt.ItemIsUserCheckable)
            it.setCheckState(0, _check(o.Name in ticked))
            if DE.kind(o) == "CabinetFeature":
                # the sheets only when opened (reading them takes time per cabinet)
                it.setChildIndicatorPolicy(QtWidgets.QTreeWidgetItem.ShowIndicator)
            self._items.append(it)
        self.tree.itemExpanded.connect(self._fill)
        self.tree.itemChanged.connect(self._changed)
        v.addWidget(self.tree)
        if len(ticked) == 1:
            one = next(it for it in self._items if it.data(0, _ROLE_OBJ) in ticked)
            one.setExpanded(True)
        row = QtWidgets.QHBoxLayout()
        for text, at in ((_tr("All"), True), (_tr("None"), False)):
            b = QtWidgets.QPushButton(text)
            b.clicked.connect(lambda _c=False, a=at: self._all(a))
            row.addWidget(b)
        row.addStretch()
        v.addLayout(row)

        has_cabinets = any(DE.kind(o) == "CabinetFeature" for o in objs)
        self.cb_start = QtWidgets.QCheckBox(_tr("Overall drawing and start page"))
        self.cb_start.setObjectName("drawing_start")
        self.cb_start.setChecked(has_cabinets)
        self.cb_start.setEnabled(has_cabinets)
        self.cb_start.setToolTip(_tr("One page with the floor plan, the views and all cabinets "
                                     "with a link to their drawings."))
        v.addWidget(self.cb_start)
        self.cb_svg = QtWidgets.QCheckBox(_tr("Also save single SVG files"))
        self.cb_svg.setObjectName("drawing_svg")
        self.cb_svg.setToolTip(_tr("The HTML pages hold every sheet. The SVG files are only "
                                   "needed for other programs."))
        v.addWidget(self.cb_svg)
        self.cb_open = QtWidgets.QCheckBox(_tr("Open in the browser afterwards"))
        self.cb_open.setObjectName("drawing_open")
        self.cb_open.setChecked(True)
        v.addWidget(self.cb_open)

        self.buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        self.buttons.button(QtWidgets.QDialogButtonBox.Ok).setText(_tr("Create"))
        self.buttons.button(QtWidgets.QDialogButtonBox.Cancel).setText(_tr("Cancel"))
        self.buttons.accepted.connect(self._create)
        self.buttons.rejected.connect(self.reject)
        v.addWidget(self.buttons)
        self.result_ = None
        self._ok()

    # ── tree ──────────────────────────────────────────────────────────────

    def _obj(self, it):
        name = it.data(0, _ROLE_OBJ)
        return self._sets.get(name) or self.doc.getObject(name)

    def _fill(self, it):
        """Sheets of a cabinet, grouped like before (D427), on first opening."""
        if it.parent() is not None or it.childCount() or self._obj(it) is None:
            return
        import cabinet_svg
        import part_groups
        tr = i18n.translator("commands")
        self.tree.blockSignals(True)
        state = it.checkState(0)
        order = list(part_groups.CATEGORY_ORDER)
        sheets = [(b[0], b[1], b[2] if len(b) > 2 else None) for b in cabinet_svg.sheets(self._obj(it))]
        for _k, _t, g in sheets:
            if g and g not in order:
                order.append(g)
        sheets.sort(key=lambda b: -1 if b[0] == "overview" else
                    (len(order) if b[2] is None else order.index(b[2])))
        groups = {}
        for key, title, group in sheets:
            parent = it
            if group:
                parent = groups.get(group)
                if parent is None:
                    parent = QtWidgets.QTreeWidgetItem(it, [tr(part_groups.category_name(group))])
                    parent.setFlags(parent.flags() | QtCore.Qt.ItemIsUserCheckable)
                    parent.setCheckState(0, state)
                    groups[group] = parent
            s = QtWidgets.QTreeWidgetItem(parent, [title])
            s.setData(0, _ROLE_KEY, key)
            s.setFlags(s.flags() | QtCore.Qt.ItemIsUserCheckable)
            s.setCheckState(0, state)
        it.setExpanded(True)
        for g in groups.values():
            g.setExpanded(True)
        self.tree.blockSignals(False)

    def _leaves(self, it):
        out = []
        for i in range(it.childCount()):
            c = it.child(i)
            out += self._leaves(c) if c.childCount() else [c]
        return out

    def _changed(self, it, _col=0):
        """Ticks down to the sheets and back up (own, so a closed cabinet
        is simply on or off)."""
        self.tree.blockSignals(True)
        state = it.checkState(0)
        if state != QtCore.Qt.PartiallyChecked:
            for c in self._leaves(it) + self._groups(it):
                c.setCheckState(0, state)
        p = it.parent()
        while p is not None:
            kids = [p.child(i).checkState(0) for i in range(p.childCount())]
            if all(k == QtCore.Qt.Checked for k in kids):
                p.setCheckState(0, QtCore.Qt.Checked)
            elif all(k == QtCore.Qt.Unchecked for k in kids):
                p.setCheckState(0, QtCore.Qt.Unchecked)
            else:
                p.setCheckState(0, QtCore.Qt.PartiallyChecked)
            p = p.parent()
        self.tree.blockSignals(False)
        self._ok()

    def _groups(self, it):
        return [it.child(i) for i in range(it.childCount()) if it.child(i).childCount()]

    def _all(self, at):
        for it in self._items:
            it.setCheckState(0, _check(at))

    def _ok(self):
        self.buttons.button(QtWidgets.QDialogButtonBox.Ok).setEnabled(bool(self.jobs()))

    def jobs(self):
        """[(object, sheet keys or None = all)] of what is ticked."""
        out = []
        for it in self._items:
            o = self._obj(it)
            if o is None or it.checkState(0) == QtCore.Qt.Unchecked:
                continue
            leaves = self._leaves(it)
            if it.checkState(0) == QtCore.Qt.Checked or not leaves:
                out.append((o, None))
                continue
            keys = {c.data(0, _ROLE_KEY) for c in leaves if c.checkState(0) == QtCore.Qt.Checked}
            if keys:
                out.append((o, keys))
        return out

    # ── folder and export ─────────────────────────────────────────────────

    def _choose(self):
        start = self.folder.text().strip() or SB.project_dir(self.doc)
        while start and not os.path.isdir(start):
            start = os.path.dirname(start)
        d = QtWidgets.QFileDialog.getExistingDirectory(self, _tr("Folder for the drawings"), start)
        if d:
            self.folder.setText(d)

    def _create(self):
        folder = os.path.abspath(os.path.expanduser(self.folder.text().strip() or SB.project_dir(self.doc)))
        jobs = self.jobs()
        old = DE.existing(folder, [o for o, _s in jobs], self.cb_start.isChecked(), self.doc)
        if old:
            box = QtWidgets.QMessageBox(self)
            box.setObjectName("drawing_overwrite")
            box.setIcon(QtWidgets.QMessageBox.Question)
            box.setWindowTitle(_tr("Overwrite?"))
            box.setText(_tr("There are already drawings in this folder:") + "\n" + ", ".join(old)
                        + "\n\n" + _tr("Overwrite them?"))
            yes = box.addButton(_tr("Yes"), QtWidgets.QMessageBox.YesRole)
            new = box.addButton(_tr("Into a new folder"), QtWidgets.QMessageBox.AcceptRole)
            no = box.addButton(_tr("No"), QtWidgets.QMessageBox.NoRole)
            box.setDefaultButton(no)
            box.exec_()
            if box.clickedButton() is new:
                folder = DE.new_folder(folder)
            elif box.clickedButton() is not yes:
                return          # back to the window
        _FOLDERS[self.doc.Name] = self.folder.text().strip()
        self.result_ = dict(folder=folder, jobs=jobs, keep_svg=self.cb_svg.isChecked(),
                            start_page=self.cb_start.isChecked(), open_=self.cb_open.isChecked())
        self.accept()


def run(doc, selected=(), parent=None):
    """The window, then the export. Returns DE.run's result or None."""
    dlg = DrawingDialog(doc, selected, parent)
    if not (getattr(dlg, "exec", None) or dlg.exec_)() or not dlg.result_:
        return None
    QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
    try:
        return DE.run(doc, **dlg.result_)
    finally:
        QtWidgets.QApplication.restoreOverrideCursor()
