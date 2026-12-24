"""
cut_list_dialog.py - window of the cut list (step 3, user 2026-11-14),
replaces the old cutting dialog (D223).

At the top the cabinets of the file to tick and the allowance per edge
(pre-cut, D217, start value from Settings > Zuschnitt), below the note
when a part runs into a door (cabinet property Collisions), then the list
per material and thickness. Calmer design (D225-D227): edge image instead
of edge text, sums in the section band. Columns (user 2026-11-15): name,
count, pre-cut, cut, finished (bold), edge image, parts.
"PDF speichern" writes the same list as a PDF (A4 landscape), "Schnittplan"
spreads the parts over boards (cutting_plan_dialog.py).
The data comes from cut_list.py / parts_list.py.
"""

import datetime
import html as _html
import json
import os

try:
    from PySide2 import QtWidgets, QtCore, QtGui
except ImportError:
    from PySide6 import QtWidgets, QtCore, QtGui

import cut_list as ZL
import i18n

_tr = i18n.translator("cut_list_dialog")

IMAGE_B, IMAGE_H = 76, 40          # edge image in px
_BAND = "#e4ebf2"                 # section band
_ZEBRA = "#f5f5f5"


def _with_material():
    """Material feature switched on? (feature_switches.py, D343)"""
    import feature_switches
    return feature_switches.at("material")

def cabinets(doc):
    """Cabinets and loose boards ("New board", user 2026-12-15)."""
    return [o for o in (doc.Objects if doc is not None else [])
            if type(getattr(o, "Proxy", None)).__name__ in ("CabinetFeature", "BoardFeature")]


def edge_image(data, colors, b=IMAGE_B, h=IMAGE_H, scale=1):
    """QImage: rectangle in the ratio length x width (length horizontal), banded
    edges thick in their colour, grain as three strokes short/long/short
    (like in 3D)."""
    b, h = b * scale, h * scale
    img = QtGui.QImage(b, h, QtGui.QImage.Format_ARGB32)
    img.fill(QtCore.Qt.transparent)
    contour = data.get("contour")
    if contour:
        # not rectangular (contour.py): the image follows the outline
        L = max(pt[0] for pt in contour) or 1.0
        B = max(pt[1] for pt in contour) or 1.0
    else:
        L, B = float(data["length"] or 1), float(data["width"] or 1)
    margin = 6 * scale
    f = min((b - 2 * margin) / L, (h - 2 * margin) / B)
    w, hh = max(L * f, 6 * scale), max(B * f, 6 * scale)
    x0, y0 = (b - w) / 2, (h - hh) / 2
    p = QtGui.QPainter(img)
    p.setRenderHint(QtGui.QPainter.Antialiasing)
    p.setPen(QtGui.QPen(QtGui.QColor("#9a9a9a"), 1 * scale))
    p.setBrush(QtGui.QColor("#f3ead9"))
    if contour:
        point = lambda u, v: QtCore.QPointF(x0 + u * f, y0 + hh - v * f)
        p.drawPolygon(QtGui.QPolygonF([point(u, v) for u, v in contour]))
    else:
        p.drawRect(QtCore.QRectF(x0, y0, w, hh))
    if data.get("grain"):
        p.setPen(QtGui.QPen(QtGui.QColor("#8a6a40"), 1 * scale))
        long = w * 0.6
        for dy, ln in ((-0.25, long * 0.6), (0.0, long), (0.25, long * 0.6)):
            y = y0 + hh / 2 + dy * hh
            p.drawLine(QtCore.QPointF(x0 + (w - ln) / 2, y), QtCore.QPointF(x0 + (w + ln) / 2, y))
    thick = 3 * scale
    if contour:
        # bands only on outline edges on that side; slope cuts dashed
        def side_from(a, e):
            if abs(a[1] - e[1]) < 0.2:
                return "top" if abs(a[1] - B) < 0.2 else ("bottom" if abs(a[1]) < 0.2 else None)
            if abs(a[0] - e[0]) < 0.2:
                return "left" if abs(a[0]) < 0.2 else ("right" if abs(a[0] - L) < 0.2 else None)
            return None
        if data.get("contour_edges"):
            # the edge the band really sits on (contour.edges_assign)
            for k in data["contour_edges"]:
                p.setPen(QtGui.QPen(QtGui.QColor(colors.get(k["band"], "#555555")), thick,
                                    QtCore.Qt.SolidLine, QtCore.Qt.FlatCap))
                p.drawLine(point(*k["from"]), point(*k["to"]))
        else:
            for a, e in zip(contour, contour[1:] + contour[:1]):
                band = data.get(side_from(a, e) or "")
                if band:
                    p.setPen(QtGui.QPen(QtGui.QColor(colors.get(band, "#555555")), thick,
                                        QtCore.Qt.SolidLine, QtCore.Qt.FlatCap))
                    p.drawLine(point(*a), point(*e))
        for s in data.get("slopes") or []:
            p.setPen(QtGui.QPen(QtGui.QColor("#b05000"), 1.5 * scale, QtCore.Qt.DashLine))
            p.drawLine(point(*s["from"]), point(*s["to"]))
        p.end()
        return img
    sides = {"top": ((x0, y0), (x0 + w, y0)), "bottom": ((x0, y0 + hh), (x0 + w, y0 + hh)),
              "left": ((x0, y0), (x0, y0 + hh)), "right": ((x0 + w, y0), (x0 + w, y0 + hh))}
    for name, (a, e) in sides.items():
        band = data.get(name)
        if band:
            p.setPen(QtGui.QPen(QtGui.QColor(colors.get(band, "#555555")), thick,
                                QtCore.Qt.SolidLine, QtCore.Qt.FlatCap))
            p.drawLine(QtCore.QPointF(*a), QtCore.QPointF(*e))
    # rectangle with a slope cut (e.g. back panel under the roof slope)
    for s in data.get("slopes") or []:
        q = lambda u, v: QtCore.QPointF(x0 + u * f, y0 + hh - v * f)
        p.setPen(QtGui.QPen(QtGui.QColor("#b05000"), 1.5 * scale, QtCore.Qt.DashLine))
        p.drawLine(q(*s["from"]), q(*s["to"]))
    p.end()
    return img


# ── PDF: drawn by hand (a row is never split, fixed columns) ──
_MM = 300 / 25.4                  # points per mm at 300 dpi
# widths in mm, order like cut_list.COLUMNS; "parts" gets the rest
_COLUMNS_MM = {"nr": 11, "designation": 46, "count": 12, "v_length": 19, "v_width": 19,
               "z_length": 19, "z_width": 19, "length": 20, "width": 20, "image": 24}
# weight per column: finished sizes bold and dark, cut/pre-cut grey
_STYLE = {"count": (True, "#000000"), "length": (True, "#000000"), "width": (True, "#000000"),
         "z_length": (False, "#777777"), "z_width": (False, "#777777"),
         "v_length": (False, "#555555"), "v_width": (False, "#555555")}
_H = {"head": 30, "section": 19, "continuation": 19, "part": 14, "hardware": 13,
      "hardware_item": 6.5}           # heights in mm


def _x_columns(allowance, total=277.0):
    x, out = 0.0, {}
    for name in ZL.columns_key(allowance):
        w = _COLUMNS_MM.get(name, 0.0)
        if name == "parts":
            w = total - x
        out[name] = (x, w)
        x += w
    return out


def pdf_write(path, data):
    """data: dict head, notes, sections, hardware, allowance -> PDF A4
    landscape, 10 mm margin, "Seite n von N" bottom right."""
    writer = QtGui.QPdfWriter(path)
    writer.setResolution(300)
    writer.setPageLayout(QtGui.QPageLayout(
        QtGui.QPageSize(QtGui.QPageSize.A4), QtGui.QPageLayout.Landscape,
        QtCore.QMarginsF(10, 10, 10, 10), QtGui.QPageLayout.Millimeter))
    width_mm, height_mm = 277.0, 190.0
    allowance = data["allowance"]
    sp = _x_columns(allowance, width_mm)
    heads = {k: _tr(t) for k, t in ZL.COLUMNS}
    note_h = 5 * len(data["notes"])
    elements = [("head", _H["head"] + note_h, None)]
    for a in data["sections"]:
        elements.append(("section", _H["section"], a))
        colors = ZL.band_colors(a)
        elements += [("part", _H["part"], (z, i, colors)) for i, z in enumerate(a["rows"])]
    if data["hardware"]:
        elements.append(("hardware", _H["hardware"], None))
        elements += [("hardware_item", _H["hardware_item"], (b, i)) for i, b in enumerate(data["hardware"])]
    sides = ZL.sides(elements, height_mm - 8)          # 8 mm for the page number

    p = QtGui.QPainter(writer)
    mm = lambda v: v * _MM

    def font(pt, bold=False):
        f = QtGui.QFont("Sans")
        f.setPointSizeF(pt)
        f.setBold(bold)
        p.setFont(f)

    def text(x, y, w, h, t, pt=9, bold=False, color="#000000", right=False):
        font(pt, bold)
        p.setPen(QtGui.QColor(color))
        flags = (QtCore.Qt.AlignRight if right else QtCore.Qt.AlignLeft) | QtCore.Qt.AlignVCenter
        r = QtCore.QRectF(mm(x), mm(y), mm(w), mm(h))
        t = p.fontMetrics().elidedText(t, QtCore.Qt.ElideRight, int(r.width()))
        p.drawText(r, int(flags), t)

    def column_head(y):
        for name, (x, w) in sp.items():
            right = name in ZL.NUMBERS
            text(x + 1.5, y, w - 3, 5, heads[name], 8, True, "#555555", right=right)

    def section_head(y, a, further=False):
        p.fillRect(QtCore.QRectF(mm(0), mm(y), mm(width_mm), mm(7)), QtGui.QColor(_BAND))
        title = ZL.title(a, _with_material()) + (_tr(" (continued)") if further else "")
        text(2, y, 180, 7, title, 10, True)
        text(width_mm - 92, y, 90, 7, ZL.sum_text(a), 9, right=True)
        x = 2.0
        for color, t in ZL.legend(a):
            p.fillRect(QtCore.QRectF(mm(x), mm(y + 8.6), mm(2.6), mm(2.6)), QtGui.QColor(color))
            font(8)
            width = p.fontMetrics().horizontalAdvance(t) / _MM
            text(x + 3.6, y + 7.4, width + 2, 5, t, 8)
            x += width + 9
        column_head(y + 13)

    for nr, side in enumerate(sides, start=1):
        if nr > 1:
            writer.newPage()
        y = 0.0
        for kind, d in side:
            if kind == "head":
                text(0, y, 200, 9, _tr("Cut list"), 15, True)
                text(0, y + 9, 200, 5, data["head"], 9)
                row = y + 14
                if allowance and float(allowance) > 0:
                    text(0, row, 200, 5, _tr("Pre-cut: allowance {0} mm per edge.").format(
                        ZL.number(allowance)), 9)
                row += 5
                text(0, row, width_mm, 5, _tr(
                    "Dimensions in mm. Length along the grain, without grain the longer side. Finished = with "
                    "edge, cut = without edge. Picture: length horizontal, thick line = edge, strokes = grain."
                    ), 8, color="#666666")
                row += 6
                for h in data["notes"]:
                    text(0, row, width_mm, 5, h, 9, color="#b05000")
                    row += 5
                y += _H["head"] + note_h
            elif kind in ("section", "continuation"):
                section_head(y, d, further=(kind == "continuation"))
                y += _H["section"]
            elif kind == "part":
                z, i, colors = d
                w = ZL.values(z, allowance)
                hz = _H["part"]
                if i % 2:
                    p.fillRect(QtCore.QRectF(mm(0), mm(y), mm(width_mm), mm(hz)), QtGui.QColor(_ZEBRA))
                bx, bw = sp["image"]
                img = edge_image(ZL.edge_image(z), colors, scale=4)
                p.drawImage(QtCore.QRectF(mm(bx + 1), mm(y + 1), mm(bw - 2), mm(hz - 2)), img)
                x, wd = sp["nr"]
                text(x + 1.5, y, wd - 2, hz, w["nr"], 10, True)
                x, wd = sp["designation"]
                text(x + 2, y, wd - 3, hz, w["designation"], 10)
                # parts: up to two lines, wrapped
                x, wd = sp["parts"]
                font(7.5)
                p.setPen(QtGui.QColor("#666666"))
                p.drawText(QtCore.QRectF(mm(x + 2), mm(y + 1), mm(wd - 3), mm(hz - 2)),
                           int(QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter | QtCore.Qt.TextWordWrap),
                           w["parts"])
                for name, (bold, color) in _STYLE.items():
                    if name in sp:
                        x, wd = sp[name]
                        text(x + 1.5, y, wd - 3, hz, w[name], 10, bold, color, right=True)
                y += hz
            elif kind == "hardware":
                p.fillRect(QtCore.QRectF(mm(0), mm(y + 3), mm(width_mm), mm(7)), QtGui.QColor(_BAND))
                text(2, y + 3, 180, 7, _tr("Hardware"), 10, True)
                y += _H["hardware"]
            elif kind == "hardware_item":
                b, i = d
                if i % 2:
                    p.fillRect(QtCore.QRectF(mm(0), mm(y), mm(width_mm), mm(_H["hardware_item"])),
                               QtGui.QColor(_ZEBRA))
                # own layout (user 2026-11-15): count in front, the text over the whole
                # width, independent of the columns
                text(0, y, 24, _H["hardware_item"], f"{b['count']} {b['unit_name']}", 9, True, right=True)
                text(28, y, width_mm - 30, _H["hardware_item"], b["designation"], 9)
                y += _H["hardware_item"]
        text(width_mm - 60, height_mm - 5, 60, 5,
             _tr("Page {0} of {1}").format(nr, len(sides)), 8, color="#666666", right=True)
        # on every page, like the drawings (user 2026-12-25)
        import svg_builder
        text(0, height_mm - 5, width_mm - 65, 5, svg_builder.NOTE_NO_LIABILITY(), 7, color="#666666")
    p.end()
    return len(sides)


class CutListDialog(QtWidgets.QDialog):

    def __init__(self, parent=None, doc=None):
        super().__init__(parent)
        import FreeCAD
        import settings as ES
        self.doc = doc or FreeCAD.ActiveDocument
        self.setWindowTitle(_tr("Cut list"))
        self.resize(1100, 760)
        vb = QtWidgets.QVBoxLayout(self)

        top = QtWidgets.QHBoxLayout()
        self.cabinet_list = QtWidgets.QListWidget()
        self.cabinet_list.setObjectName("zl_cabinets")
        self.cabinet_list.setMaximumHeight(110)
        for k in cabinets(self.doc):
            it = QtWidgets.QListWidgetItem(k.Label)
            it.setData(QtCore.Qt.UserRole, k.Name)
            it.setFlags(it.flags() | QtCore.Qt.ItemIsUserCheckable)
            it.setCheckState(QtCore.Qt.Checked)
            self.cabinet_list.addItem(it)
        left = QtWidgets.QVBoxLayout()
        left.addWidget(QtWidgets.QLabel(_tr("Cabinets:")))
        left.addWidget(self.cabinet_list)
        top.addLayout(left, 2)
        right = QtWidgets.QFormLayout()
        self.sb_allowance = QtWidgets.QDoubleSpinBox()
        self.sb_allowance.setObjectName("zl_allowance")
        self.sb_allowance.setRange(0.0, 50.0)
        self.sb_allowance.setDecimals(1)
        self.sb_allowance.setSingleStep(0.5)
        self.sb_allowance.setSuffix(" mm")
        try:
            self.sb_allowance.setValue(float(ES.get("cutting.allowance") or 0.0))
        except (TypeError, ValueError):
            self.sb_allowance.setValue(0.0)
        self.sb_allowance.setToolTip(_tr("Pre-cut for the panel saw: this much more on every edge. 0 = no "
                                         "pre-cut. Default: Settings > Cut list."
                                      ))
        right.addRow(_tr("Allowance per edge:"), self.sb_allowance)
        top.addLayout(right, 1)
        vb.addLayout(top)

        self.lbl_note = QtWidgets.QLabel("")
        self.lbl_note.setObjectName("zl_note")
        self.lbl_note.setWordWrap(True)
        self.lbl_note.setStyleSheet("color: #b05000;")
        self.lbl_note.setVisible(False)
        vb.addWidget(self.lbl_note)

        expl = QtWidgets.QLabel(_tr("Dimensions in mm. Length along the grain, without grain the longer side. "
                                    "Finished = with edge, cut = without edge. Picture: length horizontal, "
                                    "thick line = edge, strokes = grain."
                                    ))
        expl.setWordWrap(True)
        expl.setEnabled(False)
        vb.addWidget(expl)

        self.table = QtWidgets.QTableWidget()
        self.table.setObjectName("zl_table")
        self.table.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self.table.setSelectionMode(QtWidgets.QAbstractItemView.NoSelection)
        self.table.setFocusPolicy(QtCore.Qt.NoFocus)
        self.table.verticalHeader().setVisible(False)
        self.table.setShowGrid(False)
        self.table.setWordWrap(False)
        self.table.setIconSize(QtCore.QSize(IMAGE_B, IMAGE_H))
        vb.addWidget(self.table, 1)

        buttons = QtWidgets.QHBoxLayout()
        # cutting plan (step 4, D228): parts spread over boards
        self.btn_plan = QtWidgets.QPushButton(_tr("Cutting plan …"))
        self.btn_plan.setObjectName("zl_cutting_plan")
        self.btn_plan.clicked.connect(self._cutting_plan_click)
        buttons.addWidget(self.btn_plan)
        import feature_switches
        import settings as _ES
        if not feature_switches.at("cutting_plan"):          # Release R3
            self.btn_plan.hide()
        # leftovers in stock (user 2026-12-21): only with the setting on
        self.btn_stock = QtWidgets.QPushButton(_tr("Stock …"))
        self.btn_stock.setObjectName("zl_stock")
        self.btn_stock.clicked.connect(self._stock_click)
        buttons.addWidget(self.btn_stock)
        self.btn_stock.setVisible(feature_switches.at("cutting_plan") and feature_switches.at("stock")
                                  and bool(_ES.get("cutting.stock.on")))
        buttons.addStretch(1)
        # CSV of the parts (user 2026-12-21): for a spreadsheet or another optimiser
        self.btn_csv = QtWidgets.QPushButton(_tr("Save CSV …"))
        self.btn_csv.setObjectName("zl_csv")
        self.btn_csv.setToolTip(_tr("The parts as a table file (CSV) for a spreadsheet or another cutting "
                                    "program."))
        self.btn_csv.clicked.connect(self._csv_click)
        self.btn_pdf = QtWidgets.QPushButton(_tr("Save PDF …"))
        self.btn_pdf.setObjectName("zl_pdf")
        self.btn_pdf.clicked.connect(self._pdf_click)
        to = QtWidgets.QPushButton(_tr("Close"))
        to.clicked.connect(self.reject)
        buttons.addWidget(self.btn_csv)
        buttons.addWidget(self.btn_pdf)
        buttons.addWidget(to)
        vb.addLayout(buttons)

        self.cabinet_list.itemChanged.connect(lambda *_: self.new())
        self.sb_allowance.valueChanged.connect(lambda *_: self.new())
        self.new()

    # ── Data ──────────────────────────────────────────────────────────────
    def selected(self):
        names = [self.cabinet_list.item(i).data(QtCore.Qt.UserRole)
                 for i in range(self.cabinet_list.count())
                 if self.cabinet_list.item(i).checkState() == QtCore.Qt.Checked]
        return [self.doc.getObject(n) for n in names if self.doc.getObject(n) is not None]

    def notes(self):
        out = []
        for k in self.selected():
            try:
                out += [f"{k.Label}: {t}" for t in json.loads(getattr(k, "Collisions", "[]") or "[]")]
            except (ValueError, TypeError):
                pass
        return out

    def head(self):
        return f"{self.doc.Label}, {datetime.date.today().strftime('%d.%m.%Y')}"

    def rows_values(self):
        """For checks: [(kind, values)] as in the table, kind in
        {"section", "part", "hardware_item"}."""
        return list(self._rows)

    # ── Table ─────────────────────────────────────────────────────────────
    def _label(self, text_html, reason=None, right=False):
        lbl = QtWidgets.QLabel(text_html)
        lbl.setTextFormat(QtCore.Qt.RichText)
        lbl.setContentsMargins(6, 2, 6, 2)
        if right:
            lbl.setAlignment(QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter)
        if reason:
            lbl.setAutoFillBackground(True)
            lbl.setStyleSheet(f"background: {reason};")
        return lbl

    def _colors(self):
        """Screen colours readable on light and dark ground (user 2026-11-15:
        FreeCAD's dark mode is a style sheet, the palette stays light). Half
        transparent over the theme's ground, grey as the middle tone. The PDF
        stays light (paper)."""
        return {"band": "rgba(70, 130, 200, 60)", "zebra": "rgba(128, 128, 128, 28)",
                "grey": "#8c8c8c", "middle": "#a0a0a0"}

    @staticmethod
    def _qcolor(text):
        if text.startswith("rgba("):
            r, g, b, a = (int(x) for x in text[5:-1].split(","))
            return QtGui.QColor(r, g, b, a)
        return QtGui.QColor(text)

    def _item(self, text, reason=None, grey=False, bold=False, right=False, color=None):
        it = QtWidgets.QTableWidgetItem(text)
        it.setTextAlignment((QtCore.Qt.AlignRight if right else QtCore.Qt.AlignLeft)
                            | QtCore.Qt.AlignVCenter)
        if color:
            it.setForeground(self._qcolor(color))
        if reason:
            it.setBackground(self._qcolor(reason))
        if grey:
            it.setForeground(QtGui.QColor(self._colors()["grey"]))
        if bold:
            f = it.font()
            f.setBold(True)
            it.setFont(f)
        return it

    def new(self):
        self.sections, self.hardware = ZL.list_(self.selected())
        h = self.notes()
        self.lbl_note.setText("\n".join(h))
        self.lbl_note.setVisible(bool(h))
        allowance = self.sb_allowance.value()
        sp = [_tr(s) for s in ZL.columns(allowance)]
        key = ZL.columns_key(allowance)
        column = {k: i for i, k in enumerate(key)}
        n = len(sp)
        t = self.table
        fb = self._colors()
        t.clearSpans()      # merged cells of the section rows gone
        t.clear()
        t.setColumnCount(n)
        t.setHorizontalHeaderLabels(sp)
        for k, i in column.items():
            if k in ZL.NUMBERS:
                t.horizontalHeaderItem(i).setTextAlignment(QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter)
        self._rows = []
        plan = []           # (kind, data)
        for a in self.sections:
            plan.append(("section", a))
            plan += [("part", (z, i, ZL.band_colors(a))) for i, z in enumerate(a["rows"])]
        if self.hardware:
            plan.append(("hardware", None))
            plan += [("hardware_item", b) for b in self.hardware]
        t.setRowCount(len(plan))
        import catalog
        import settings as _ES
        lists = catalog.shown()
        self.catalog_notes = []           # (section title, notes) for checks
        self.make_lines = []              # (section title, [(text, warning)]) worktops
        for r, (kind, d) in enumerate(plan):
            if kind == "section":
                leg = " &nbsp; ".join(f"<span style='color:{f}'>&#9632;</span> {_html.escape(tx)}"
                                      for f, tx in ZL.legend(d))
                notes = ZL.catalog_notes(d, lists) if _with_material() else []
                lines = ZL.make_lines(d, lists, _ES.get) if _with_material() else []
                text = (f"<b>{_html.escape(ZL.title(d, _with_material()))}</b>"
                        + (f"<br><span style='font-size:small'>{leg}</span>" if leg else "")
                        + "".join(f"<br><span style='font-size:small; color:#b45309'>&#9888; {_html.escape(x)}</span>"
                                  for x in notes + [t for t, warn in lines if warn])
                        + "".join(f"<br><span style='font-size:small'>{_html.escape(t)}</span>"
                                  for t, warn in lines if not warn))
                band = QtWidgets.QWidget()
                band.setAutoFillBackground(True)
                band.setStyleSheet(f"background: {fb['band']};")
                hb = QtWidgets.QHBoxLayout(band)
                hb.setContentsMargins(0, 0, 0, 0)
                hb.addWidget(self._label(text), 1)
                if _with_material() and not d.get("solid"):
                    hb.addWidget(self._grain_choice(d))
                hb.addWidget(self._label(_html.escape(ZL.sum_text(d)), right=True))
                t.setSpan(r, 0, 1, n)
                t.setCellWidget(r, 0, band)
                t.setRowHeight(r, (44 if leg else 30) + 16 * (len(notes) + len(lines)))
                self._rows.append(("section", {"title": ZL.title(d, _with_material()), "sum": ZL.sum_text(d)}))
                self.catalog_notes.append((ZL.title(d, _with_material()), notes))
                self.make_lines.append((ZL.title(d, _with_material()), lines))
            elif kind == "part":
                z, i, colors = d
                w = ZL.values(z, allowance)
                reason = fb["zebra"] if i % 2 else None
                image = self._item("", reason)
                image.setData(QtCore.Qt.DecorationRole,
                             QtGui.QPixmap.fromImage(edge_image(ZL.edge_image(z), colors)))
                t.setItem(r, column["image"], image)
                t.setItem(r, column["nr"], self._item(w["nr"], reason, bold=True))
                t.setItem(r, column["designation"], self._item(w["designation"], reason))
                parts = self._item(w["parts"], reason, color=fb["grey"])
                parts.setToolTip(w["parts"])
                t.setItem(r, column["parts"], parts)
                for k in key:
                    if k in ZL.NUMBERS:
                        bold = k in ("count", "length", "width")
                        color = None if bold else (fb["grey"] if k.startswith("z_") else fb["middle"])
                        t.setItem(r, column[k], self._item(w[k], reason, bold=bold, right=True,
                                                           color=color))
                t.setRowHeight(r, IMAGE_H + 8)
                self._rows.append(("part", w))
            elif kind == "hardware":
                band = self._label(f"<b>{_html.escape(_tr('Hardware'))}</b>", fb["band"])
                t.setSpan(r, 0, 1, n)
                t.setCellWidget(r, 0, band)
                t.setRowHeight(r, 30)
                self._rows.append(("section", {"title": _tr("Hardware"), "sum": ""}))
            else:
                # own layout over the whole width (user 2026-11-15: the long connector
                # texts made the name column too wide)
                i_b = sum(1 for a, _d in plan[:r] if a == "hardware_item")
                reason = fb["zebra"] if i_b % 2 else None
                cell = self._label(
                    "<table cellspacing='0' cellpadding='0'><tr>"
                    f"<td width='90' align='right'><b>{_html.escape(str(d['count']))} "
                    f"{_html.escape(d['unit_name'])}</b></td>"
                    f"<td>&nbsp;&nbsp;&nbsp;{_html.escape(d['designation'])}</td></tr></table>", reason)
                cell.setObjectName("zl_hardware")
                t.setSpan(r, 0, 1, n)
                t.setCellWidget(r, 0, cell)
                self._rows.append(("hardware_item", d))
        t.resizeColumnsToContents()
        t.setColumnWidth(column["image"], IMAGE_B + 8)
        for k in ("length", "width", "z_length", "z_width", "v_length", "v_width"):
            if k in column:
                t.setColumnWidth(column[k], max(t.columnWidth(column[k]), 80))
        t.setColumnWidth(column["designation"], max(min(t.columnWidth(column["designation"]), 240), 140))
        # parts (last column) takes the rest and wraps instead of widening the
        # table sideways (user 2026-11-15: many drawer fronts in one row); the
        # whole text in the tooltip
        t.setWordWrap(True)
        t.setTextElideMode(QtCore.Qt.ElideRight)
        t.setColumnWidth(column["parts"], 200)
        t.horizontalHeader().setStretchLastSection(True)
        self.btn_pdf.setEnabled(bool(self.sections))
        self.btn_csv.setEnabled(bool(self.sections))
        self.btn_plan.setEnabled(bool(self.sections))

    # ── Sheet Maserung, shown only (M6: set in Settings > Material) ───────
    def _grain_choice(self, section):
        """What Maserung the sheet of this section has: a grey note, so a
        board without Maserung explains why every part may turn. Set on the
        Material page (decor, own decor or sheet list), not here."""
        import part_material
        import settings as ES
        z = section["rows"][0]
        g = part_material.sheet_grain(z.get("material_kind", ""), z.get("decor", ""),
                                      part_material.sheets(ES.get))
        lbl = QtWidgets.QLabel({"none": _tr("Sheet without grain: every part may turn"),
                                "along": _tr("Sheet grain along"),
                                "across": _tr("Sheet grain across")}[g])
        lbl.setObjectName("zl_board_grain")
        lbl.setProperty("grain", g)
        lbl.setProperty("decor", z.get("decor", ""))
        lbl.setStyleSheet("color: #666;")
        lbl.setToolTip(_tr("Set in Settings > Material: by the decor, an own decor or the sheet list."))
        return lbl

    # ── CSV ───────────────────────────────────────────────────────────────
    def csv_text(self):
        import i18n
        return ZL.csv_text(self.sections, self.sb_allowance.value(),
                           decimal_comma=i18n.language() != "en")

    def _csv_click(self):
        folder = os.path.dirname(getattr(self.doc, "FileName", "") or "") or os.path.expanduser("~")
        suggestion = os.path.join(folder, _tr("Cut list_{0}.csv").format(self.doc.Label))
        path, _f = QtWidgets.QFileDialog.getSaveFileName(
            self, _tr("Cut list as CSV"), suggestion, "CSV (*.csv)")
        if not path:
            return
        if not path.lower().endswith(".csv"):
            path += ".csv"
        # with BOM: Excel then reads the umlauts right
        with open(path, "w", encoding="utf-8-sig", newline="") as f:
            f.write(self.csv_text())

    # ── Cutting plan ──────────────────────────────────────────────────────
    def cutting_plan(self):
        import cutting_plan_dialog
        return cutting_plan_dialog.CuttingPlanDialog(
            self, sections=self.sections, allowance=self.sb_allowance.value(),
            head=self.head(), doc=self.doc)

    def _cutting_plan_click(self):
        self.cutting_plan().exec_()

    def _stock_click(self):
        import stock_dialog
        stock_dialog.StockDialog(self).exec_()

    # ── PDF ───────────────────────────────────────────────────────────────
    def pdf_data(self):
        return {"head": self.head(), "notes": self.notes(), "sections": self.sections,
                "hardware": self.hardware, "allowance": self.sb_allowance.value()}

    def _pdf_click(self):
        folder = os.path.dirname(getattr(self.doc, "FileName", "") or "") or os.path.expanduser("~")
        suggestion = os.path.join(folder, _tr("Cut list_{0}.pdf").format(self.doc.Label))
        path, _f = QtWidgets.QFileDialog.getSaveFileName(
            self, _tr("Cut list as PDF"), suggestion, "PDF (*.pdf)")
        if not path:
            return
        if not path.lower().endswith(".pdf"):
            path += ".pdf"
        pdf_write(path, self.pdf_data())
