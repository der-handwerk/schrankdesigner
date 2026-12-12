"""
cutting_plan_dialog.py - window "Schnittplan" (step 4, user 2026-11-15,
D228-D230), opened from the cut list.

Per section of the cut list (material and thickness) the boards with the
parts, the way the panel saw cuts (cutting_plan.py). At the top saw blade
and trim (start value from Settings > Zuschnitt); the board itself comes
per material kind from the settings. Per board a picture and next to it
the parts with key (A1, as in the cut list), name, size and count.
"PDF speichern" writes one page per board (A4 landscape).
"""

import html as _html

try:
    from PySide2 import QtWidgets, QtCore, QtGui
except ImportError:
    from PySide6 import QtWidgets, QtCore, QtGui

import cutting_plan as SP
import cut_list as ZL
import i18n

_tr = i18n.translator("cutting_plan_dialog")

_BAND = "#e4ebf2"
_BOARD = "#ffffff"
_MARGIN = "#d9d9d9"                 # trim
_PART = "#f3ead9"
_LINE = "#555555"
_GRAIN = "#8a6a40"

def draw_board(p, rect, plan, index, pt_nr=9.0):
    """One board in rect (QRectF, device coordinates): board outline, trim in
    grey, parts with number and size (if there is room), grain as three
    strokes."""
    L, B = plan["board"]
    f = min(rect.width() / L, rect.height() / B)
    x0 = rect.x() + (rect.width() - L * f) / 2
    y0 = rect.y() + (rect.height() - B * f) / 2
    pin = max(1.0, f * 1.5)
    p.save()
    p.setRenderHint(QtGui.QPainter.Antialiasing)
    p.setPen(QtGui.QPen(QtGui.QColor(_LINE), pin))
    p.setBrush(QtGui.QColor(_MARGIN))
    p.drawRect(QtCore.QRectF(x0, y0, L * f, B * f))
    r = plan["trim"]
    p.setPen(QtCore.Qt.NoPen)
    p.setBrush(QtGui.QColor(_BOARD))
    p.drawRect(QtCore.QRectF(x0 + r * f, y0 + r * f, (L - 2 * r) * f, (B - 2 * r) * f))
    font = QtGui.QFont("Sans")
    for t in plan["boards"][index]["parts"]:
        tr = QtCore.QRectF(x0 + t["x"] * f, y0 + t["y"] * f, t["l"] * f, t["b"] * f)
        p.setPen(QtGui.QPen(QtGui.QColor(_LINE), pin))
        k = t.get("contour")
        if k:
            # not rectangular: rectangle light (waste), outline inside
            p.setBrush(QtGui.QColor("#faf6ef"))
            p.drawRect(tr)
            ku = max(q[0] for q in k) or 1.0
            kv = max(q[1] for q in k) or 1.0
            pts = [(q[1], q[0]) if t["rotated"] else (q[0], q[1]) for q in k]
            su, sv = (kv, ku) if t["rotated"] else (ku, kv)
            p.setBrush(QtGui.QColor(_PART))
            p.drawPolygon(QtGui.QPolygonF([QtCore.QPointF(tr.x() + u / su * tr.width(),
                                                          tr.bottom() - v / sv * tr.height()) for u, v in pts]))
        else:
            p.setBrush(QtGui.QColor(_PART))
            p.drawRect(tr)
        if t["grain"]:
            # grain along the board length (the part never lies across)
            p.setPen(QtGui.QPen(QtGui.QColor(_GRAIN), pin * 0.7))
            # short/long/short like in 3D, in the top quarter (the middle belongs to
            # the number)
            long = tr.width() * 0.5
            for dy, ln in ((0.08, long * 0.6), (0.14, long), (0.20, long * 0.6)):
                y = tr.top() + dy * tr.height()
                p.drawLine(QtCore.QPointF(tr.center().x() - ln / 2, y),
                           QtCore.QPointF(tr.center().x() + ln / 2, y))
        # number bold, the size below, depending on room
        font.setPointSizeF(pt_nr)
        font.setBold(True)
        p.setFont(font)
        fm = p.fontMetrics()
        nr = t.get("key") or str(t["nr"])
        dim = f"{ZL.number(t['l'])} × {ZL.number(t['b'])}"
        p.setPen(QtGui.QColor("#000000"))
        if fm.horizontalAdvance(nr) < tr.width() - 2 and fm.height() < tr.height():
            font2 = QtGui.QFont(font)
            font2.setBold(False)
            font2.setPointSizeF(pt_nr * 0.8)
            fm2 = QtGui.QFontMetricsF(font2, p.device())
            with_dim = (fm2.horizontalAdvance(dim) < tr.width() - 4
                        and fm.height() + fm2.height() < tr.height() - 2)
            if with_dim:
                h = fm.height() + fm2.height()
                top = QtCore.QRectF(tr.x(), tr.center().y() - h / 2, tr.width(), fm.height())
                p.drawText(top, int(QtCore.Qt.AlignCenter), nr)
                p.setFont(font2)
                bottom = QtCore.QRectF(tr.x(), top.bottom(), tr.width(), fm2.height())
                p.drawText(bottom, int(QtCore.Qt.AlignCenter), dim)
            else:
                p.drawText(tr, int(QtCore.Qt.AlignCenter), nr)
    p.restore()


def board_image(plan, index, width=620):
    L, B = plan["board"]
    h = int(width * B / L) + 4
    img = QtGui.QImage(width + 4, h, QtGui.QImage.Format_ARGB32)
    img.fill(QtCore.Qt.transparent)
    p = QtGui.QPainter(img)
    draw_board(p, QtCore.QRectF(2, 2, width, h - 4), plan, index)
    p.end()
    return img


def parts_the_board(section, plan, index):
    """[(nr, designation, length, width, count on this board)] in number
    order; size as cut, like in the cut list."""
    counter = {}
    for t in plan["boards"][index]["parts"]:
        counter[t["nr"]] = counter.get(t["nr"], 0) + 1
    rows = dict(SP.numbers(section))
    out = []
    for nr in sorted(counter):
        z = rows[nr]
        out.append((z.get("key") or str(nr), ZL.designation(z), z, counter[nr]))
    return out


def short(plan):
    """"2 Platten 2800 × 2070, Verschnitt 31 %"."""
    n = len(plan["boards"])
    L, B = plan["board"]
    text = _tr("1 board") if n == 1 else _tr("{0} boards").format(n)
    return _tr("{0} {1} × {2}, offcut {3}").format(
        text, ZL.number(L), ZL.number(B), SP.percent(plan["waste"]))


def too_large_text(plan):
    if not plan["too_large"]:
        return ""
    parts = ", ".join(f"{e.get('key') or e['nr']} {e['designation']} ({ZL.number(e['l'])} × {ZL.number(e['b'])})"
                      for e in plan["too_large"])
    return _tr("Does not fit on the board: {0}.").format(parts)


# ── PDF: one page per board ──────────────────────────────────────────────
_MM = 300 / 25.4


def pdf_write(path, data):
    """data: head, allowance, plans [(section, plan)] -> PDF, A4 landscape, one
    page per board. -> page count."""
    sides = [(a, pl, i) for a, pl in data["plans"] for i in range(len(pl["boards"]))]
    writer = QtGui.QPdfWriter(path)
    writer.setResolution(300)
    writer.setPageLayout(QtGui.QPageLayout(
        QtGui.QPageSize(QtGui.QPageSize.A4), QtGui.QPageLayout.Landscape,
        QtCore.QMarginsF(10, 10, 10, 10), QtGui.QPageLayout.Millimeter))
    width_mm, height_mm = 277.0, 190.0
    p = QtGui.QPainter(writer)
    mm = lambda v: v * _MM

    def text(x, y, w, h, t, pt=9, bold=False, color="#000000", right=False):
        f = QtGui.QFont("Sans")
        f.setPointSizeF(pt)
        f.setBold(bold)
        p.setFont(f)
        p.setPen(QtGui.QColor(color))
        r = QtCore.QRectF(mm(x), mm(y), mm(w), mm(h))
        t = p.fontMetrics().elidedText(t, QtCore.Qt.ElideRight, int(r.width()))
        p.drawText(r, int((QtCore.Qt.AlignRight if right else QtCore.Qt.AlignLeft)
                          | QtCore.Qt.AlignVCenter), t)

    if not sides:
        text(0, 0, 200, 9, _tr("Cutting plan: no parts."), 12, True)
    for nr, (a, pl, i) in enumerate(sides, start=1):
        if nr > 1:
            writer.newPage()
        text(0, 0, 200, 9, _tr("Cutting plan"), 15, True)
        text(0, 9, 200, 5, data["head"], 9)
        p.fillRect(QtCore.QRectF(mm(0), mm(16), mm(width_mm), mm(7)), QtGui.QColor(_BAND))
        text(2, 16, 160, 7, ZL.title(a) + "  ·  " + _tr("Board {0} of {1}").format(
            i + 1, len(pl["boards"])), 10, True)
        text(width_mm - 102, 16, 100, 7, short(pl), 9, right=True)
        info = _tr("Saw blade {0} mm, trimming {1} mm per edge.").format(
            ZL.number(pl["kerf"]), ZL.number(pl["trim"]))
        if data["allowance"] and float(data["allowance"]) > 0:
            info += " " + _tr("Parts with pre-cut (allowance {0} mm per edge).").format(
                ZL.number(data["allowance"]))
        info += " " + _tr("Board length horizontal, grain along the length.")
        text(0, 24, width_mm, 5, info, 8, color="#666666")
        top = 31.0
        image_w = 196.0
        draw_board(p, QtCore.QRectF(mm(0), mm(top), mm(image_w), mm(height_mm - top - 10)),
                       pl, i, pt_nr=11)
        # parts of this board to the right of it
        x = image_w + 5
        w = width_mm - x
        text(x, top, 10, 5, _tr("No."), 8, True, "#555555")  # key as in the list
        text(x + 10, top, w - 34, 5, _tr("Name"), 8, True, "#555555")
        text(x + w - 24, top, 24, 5, _tr("Qty"), 8, True, "#555555", right=True)
        y = top + 6
        allowance = data["allowance"]
        for n, name, z, num in parts_the_board(a, pl, i):
            if y > height_mm - 16:
                text(x, y, w, 5, "…", 9)
                break
            l, b = SP.part_size(z, allowance)
            text(x, y, 10, 5, str(n), 9, True)
            text(x + 10, y, w - 34, 5, name, 9)
            text(x + w - 24, y, 24, 5, f"{num}×", 9, True, right=True)
            text(x + 10, y + 4.2, w - 10, 4, f"{ZL.number(l)} × {ZL.number(b)}", 7.5, color="#666666")
            y += 9.5
        note = too_large_text(pl)
        if note and i == 0:
            text(0, height_mm - 13, width_mm - 60, 5, note, 9, color="#b05000")
        text(width_mm - 60, height_mm - 5, 60, 5,
             _tr("Page {0} of {1}").format(nr, len(sides)), 8, color="#666666", right=True)
    p.end()
    return max(1, len(sides))


class CuttingPlanDialog(QtWidgets.QDialog):

    def __init__(self, parent=None, sections=None, allowance=0.0, head="", doc=None):
        super().__init__(parent)
        import settings as ES
        self.sections = sections or []
        self.allowance = float(allowance or 0.0)
        self.head = head
        self.doc = doc
        self.boards = ES.get("cutting.boards")
        self.setWindowTitle(_tr("Cutting plan"))
        self.resize(1100, 800)
        vb = QtWidgets.QVBoxLayout(self)

        top = QtWidgets.QHBoxLayout()

        def spin(key, name, tip):
            w = QtWidgets.QDoubleSpinBox()
            w.setObjectName(name)
            w.setRange(0.0, 50.0)
            w.setDecimals(1)
            w.setSingleStep(0.5)
            w.setSuffix(" mm")
            w.setValue(float(ES.get(key)))
            w.setToolTip(tip)
            return w

        self.sb_kerf = spin("cutting.saw_blade", "sp_kerf",
                            _tr("Cut width of the saw blade between two parts."))
        self.sb_margin = spin("cutting.trim", "sp_trim",
                            _tr("This much goes off every board edge before parts are cut."
                                ))
        top.addWidget(QtWidgets.QLabel(_tr("Saw blade:")))
        top.addWidget(self.sb_kerf)
        top.addSpacing(16)
        top.addWidget(QtWidgets.QLabel(_tr("Trimming per edge:")))
        top.addWidget(self.sb_margin)
        top.addSpacing(16)
        self.lbl_info = QtWidgets.QLabel("")
        self.lbl_info.setObjectName("sp_info")
        self.lbl_info.setEnabled(False)
        top.addWidget(self.lbl_info, 1)
        vb.addLayout(top)

        expl = QtWidgets.QLabel(_tr("Board size per material kind: Settings > Cut list. Board length "
                                    "horizontal, grain along the length. The key (A1, A2, B1) is the same as "
                                    "in the cut list."
                                    ))
        expl.setWordWrap(True)
        expl.setEnabled(False)
        vb.addWidget(expl)

        self.scroll = QtWidgets.QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setObjectName("sp_scroll")
        vb.addWidget(self.scroll, 1)

        buttons = QtWidgets.QHBoxLayout()
        buttons.addStretch(1)
        self.btn_pdf = QtWidgets.QPushButton(_tr("Save PDF …"))
        self.btn_pdf.setObjectName("sp_pdf")
        self.btn_pdf.clicked.connect(self._pdf_click)
        to = QtWidgets.QPushButton(_tr("Close"))
        to.clicked.connect(self.reject)
        buttons.addWidget(self.btn_pdf)
        buttons.addWidget(to)
        vb.addLayout(buttons)

        self.sb_kerf.valueChanged.connect(lambda *_: self.new())
        self.sb_margin.valueChanged.connect(lambda *_: self.new())
        self.new()

    def new(self):
        self.plans = SP.all_(self.sections, self.allowance, self.boards,
                              self.sb_kerf.value(), self.sb_margin.value())
        content = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(content)
        self.images = []         # for checks: (section title, index, QLabel)
        self.warnings = []
        for a, pl in self.plans:
            band = QtWidgets.QWidget()
            band.setAutoFillBackground(True)
            # half transparent: readable in light and dark theme (user 2026-11-15,
            # like the cut list); the PDF stays light
            band.setStyleSheet("background: rgba(70, 130, 200, 60);")
            hb = QtWidgets.QHBoxLayout(band)
            hb.setContentsMargins(8, 4, 8, 4)
            t = QtWidgets.QLabel(f"<b>{_html.escape(ZL.title(a))}</b>")
            hb.addWidget(t, 1)
            hb.addWidget(QtWidgets.QLabel(_html.escape(short(pl))))
            lay.addWidget(band)
            w = too_large_text(pl)
            if w:
                lbl = QtWidgets.QLabel(w)
                lbl.setObjectName("sp_too_large")
                lbl.setWordWrap(True)
                lbl.setStyleSheet("color: #b05000;")
                lay.addWidget(lbl)
                self.warnings.append(w)
            for i in range(len(pl["boards"])):
                row = QtWidgets.QHBoxLayout()
                image = QtWidgets.QLabel()
                image.setPixmap(QtGui.QPixmap.fromImage(board_image(pl, i)))
                image.setAlignment(QtCore.Qt.AlignTop)
                row.addWidget(image)
                self.images.append((ZL.title(a), i, image))
                rows = [f"<b>{_html.escape(_tr('Board {0} of {1}').format(i + 1, len(pl['boards'])))}"
                          f"</b> &nbsp; <span style='color:#8c8c8c'>"
                          f"{_html.escape(_tr('occupied {0}').format(SP.percent(pl['boards'][i]['occupied'])))}"
                          f"</span><br>"]
                rows.append("<table cellspacing='0' cellpadding='2'>")
                for n, name, z, num in parts_the_board(a, pl, i):
                    l, b = SP.part_size(z, self.allowance)
                    rows.append(
                        f"<tr><td align='right'><b>{n}</b></td><td>&nbsp;{_html.escape(name)}</td>"
                        f"<td align='right'>&nbsp;<b>{num}×</b></td>"
                        f"<td style='color:#8c8c8c'>&nbsp;{ZL.number(l)} × {ZL.number(b)}</td></tr>")
                rows.append("</table>")
                legend = QtWidgets.QLabel("".join(rows))
                legend.setTextFormat(QtCore.Qt.RichText)
                legend.setAlignment(QtCore.Qt.AlignTop | QtCore.Qt.AlignLeft)
                row.addWidget(legend, 1)
                lay.addLayout(row)
                lay.addSpacing(8)
        if not self.plans:
            lay.addWidget(QtWidgets.QLabel(_tr("No parts.")))
        lay.addStretch(1)
        self.scroll.setWidget(content)
        n = sum(len(pl["boards"]) for _a, pl in self.plans)
        self.lbl_info.setText(_tr("{0} boards in total").format(n) if n != 1 else _tr("1 board in total"))
        self.btn_pdf.setEnabled(n > 0)

    def pdf_data(self):
        return {"head": self.head, "allowance": self.allowance, "plans": self.plans}

    def _pdf_click(self):
        import os
        folder = os.path.dirname(getattr(self.doc, "FileName", "") or "") or os.path.expanduser("~")
        name = getattr(self.doc, "Label", "") or _tr("Cutting plan")
        suggestion = os.path.join(folder, _tr("Cutting plan_{0}.pdf").format(name))
        path, _f = QtWidgets.QFileDialog.getSaveFileName(
            self, _tr("Cutting plan as PDF"), suggestion, "PDF (*.pdf)")
        if not path:
            return
        if not path.lower().endswith(".pdf"):
            path += ".pdf"
        pdf_write(path, self.pdf_data())
