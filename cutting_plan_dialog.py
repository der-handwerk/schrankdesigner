"""
cutting_plan_dialog.py - window "Schnittplan" (step 4, user 2026-11-15,
D228-D230; strips, leftovers and stock user 2026-12-21, plan
zuschnitt-r3.md), opened from the cut list.

Per section of the cut list (material and thickness) the boards with the
parts, cut the way the panel saw works: full-length strips, then each strip
crosscut (cutting_plan.plan_sheets / strip_plan.py). At the top saw blade,
trim and "best / fast"; the full board comes per material kind from the
settings. With the stock switched on (Settings > Cut list) the leftovers of
the same material are used first, and after each sheet "Board cut" takes the
used leftover out of stock and puts the new rests in (stock_dialog.py).
Pieces already cut stay out of a new plan (record in the file's project
values, "cut_parts": per piece of a cabinet, see parts_list.merge "pieces";
a new cabinet with equal parts is planned in full, user 2026-12-22).
Per board a picture, the strips with their fence setting, and the parts with
key (A1, as in the cut list), name, size and count. "PDF speichern" writes
one page per board (A4 landscape).
"""

import html as _html
import threading
import traceback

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
_STRIP = "#3b78b5"                  # strip cuts
_EXTRA = "#c0601a"                  # a part that needs its own cut
_LEFTOVER = "#eef5ea"               # a leftover board

CUT_RECORDS = "cut_parts"           # project value: {piece id: row_sig when cut}


def _plan_board(plan, index):
    bd = plan["boards"][index]
    return bd, tuple(bd.get("board") or plan["board"]), float(bd.get("trim", plan["trim"]))


def draw_board(p, rect, plan, index, pt_nr=9.0):
    """One board in rect (QRectF, device coordinates): board outline, trim in
    grey, the strips (numbered, cut lines blue), parts with number and size
    (if there is room), grain as three strokes along the board's grain."""
    bd, (L, B), r = _plan_board(plan, index)
    f = min(rect.width() / L, rect.height() / B)
    x0 = rect.x() + (rect.width() - L * f) / 2
    y0 = rect.y() + (rect.height() - B * f) / 2
    pin = max(1.0, f * 1.5)
    p.save()
    p.setRenderHint(QtGui.QPainter.Antialiasing)
    p.setPen(QtGui.QPen(QtGui.QColor(_LINE), pin))
    p.setBrush(QtGui.QColor(_MARGIN))
    p.drawRect(QtCore.QRectF(x0, y0, L * f, B * f))
    p.setPen(QtCore.Qt.NoPen)
    p.setBrush(QtGui.QColor(_LEFTOVER if bd.get("source") == "leftover" else _BOARD))
    p.drawRect(QtCore.QRectF(x0 + r * f, y0 + r * f, (L - 2 * r) * f, (B - 2 * r) * f))
    font = QtGui.QFont("Sans")
    across_grain = bool(bd.get("grain_across"))
    for t in bd["parts"]:
        tr = QtCore.QRectF(x0 + t["x"] * f, y0 + t["y"] * f, t["l"] * f, t["b"] * f)
        p.setPen(QtGui.QPen(QtGui.QColor(_EXTRA if (t.get("rip") or t.get("crosscut")) else _LINE), pin))
        k = t.get("contour")
        if k:
            # not rectangular: rectangle light (waste), outline inside
            p.setBrush(QtGui.QColor("#faf6ef"))
            p.drawRect(tr)
            ku = max(q[0] for q in k) or 1.0
            kv = max(q[1] for q in k) or 1.0
            turned = (t["l"] >= t["b"]) != (ku >= kv)
            pts = [(q[1], q[0]) if turned else (q[0], q[1]) for q in k]
            su, sv = (kv, ku) if turned else (ku, kv)
            p.setBrush(QtGui.QColor(_PART))
            p.drawPolygon(QtGui.QPolygonF([QtCore.QPointF(tr.x() + u / su * tr.width(),
                                                          tr.bottom() - v / sv * tr.height()) for u, v in pts]))
        else:
            p.setBrush(QtGui.QColor(_PART))
            p.drawRect(tr)
        if t["grain"]:
            # the part keeps the board's grain: along the board length, on a
            # leftover with its grain across along the board width
            p.setPen(QtGui.QPen(QtGui.QColor(_GRAIN), pin * 0.7))
            if across_grain:
                long = tr.height() * 0.5
                for dx, ln in ((0.08, long * 0.6), (0.14, long), (0.20, long * 0.6)):
                    x = tr.left() + dx * tr.width()
                    p.drawLine(QtCore.QPointF(x, tr.center().y() - ln / 2),
                               QtCore.QPointF(x, tr.center().y() + ln / 2))
            else:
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
    # strips: outline dashed blue, number at the start
    pen = QtGui.QPen(QtGui.QColor(_STRIP), max(1.0, pin * 0.8), QtCore.Qt.DashLine)
    font.setPointSizeF(pt_nr * 0.85)
    font.setBold(True)
    for st in bd.get("strips") or []:
        sr = QtCore.QRectF(x0 + st["x"] * f, y0 + st["y"] * f, st["w"] * f, st["h"] * f)
        p.setPen(pen)
        p.setBrush(QtCore.Qt.NoBrush)
        p.drawRect(sr)
        p.setFont(font)
        lbl = QtCore.QRectF(sr.x() + 2, sr.y() + 1, 40, p.fontMetrics().height())
        p.setPen(QtGui.QColor(_STRIP))
        p.drawText(lbl, int(QtCore.Qt.AlignLeft | QtCore.Qt.AlignTop), f"S{st['n']}")
    p.restore()


def board_image(plan, index, width=620):
    _bd, (L, B), _r = _plan_board(plan, index)
    h = int(width * B / L) + 4
    img = QtGui.QImage(width + 4, h, QtGui.QImage.Format_ARGB32)
    img.fill(QtCore.Qt.transparent)
    p = QtGui.QPainter(img)
    draw_board(p, QtCore.QRectF(2, 2, width, h - 4), plan, index)
    p.end()
    return img


def parts_the_board(section, plan, index):
    """[(key, designation, row, count on this board, needs own cut)] in
    number order; size as cut, like in the cut list."""
    counter, extra = {}, {}
    for t in plan["boards"][index]["parts"]:
        counter[t["nr"]] = counter.get(t["nr"], 0) + 1
        extra[t["nr"]] = extra.get(t["nr"], False) or bool(t.get("rip") or t.get("crosscut"))
    rows = dict(SP.numbers(section))
    out = []
    for nr in sorted(counter):
        z = rows[nr]
        out.append((z.get("key") or str(nr), ZL.designation(z), z, counter[nr], extra[nr]))
    return out


def source_text(bd, stock_data=None):
    """"Full board 2800 × 2070" / "Leftover 1200 × 600 from stock (rack 2)"."""
    L, B = bd["board"]
    if bd.get("source") == "leftover":
        t = _tr("Leftover {0} × {1} from stock").format(ZL.number(L), ZL.number(B))
        if stock_data is not None and bd.get("leftover_id"):
            import stock
            s = stock.by_id(stock_data, bd["leftover_id"])
            if s and s.get("place"):
                t += f" ({s['place']})"
        return t
    if bd.get("source") == "longer":
        # a catalog size, only for parts longer than the standard board
        return _tr("Long board {0} × {1} (for {2})").format(ZL.number(L), ZL.number(B),
                                                            ", ".join(bd.get("oversize") or []))
    return _tr("Full board {0} × {1}").format(ZL.number(L), ZL.number(B))


def strip_lines(bd):
    """One line per strip: width, fence setting, the pieces crosscut from it."""
    out = []
    if bd.get("across"):
        out.append(_tr("Strips standing (board turned at the saw): fence from the left edge."))
    for st in bd.get("strips") or []:
        pieces = ", ".join(ZL.number(pc["len"]) for pc in st.get("pieces") or [])
        fence = _tr("last strip") if not st.get("fence") else _tr("fence {0}").format(ZL.number(st["fence"]))
        out.append(_tr("S{0}: {1} wide, {2}. Pieces: {3}").format(
            st["n"], ZL.number(st["width"]), fence, pieces))
    return out


def short(plan):
    """"2 boards, offcut 31 %"."""
    n = len(plan["boards"])
    text = _tr("1 board") if n == 1 else _tr("{0} boards").format(n)
    lo = sum(1 for b in plan["boards"] if b.get("source") == "leftover")
    if lo:
        text += ", " + (_tr("1 leftover") if lo == 1 else _tr("{0} leftovers").format(lo))
    return _tr("{0}, offcut {1}").format(text, SP.percent(plan["waste"]))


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
        bd = pl["boards"][i]
        text(0, 0, 200, 9, _tr("Cutting plan"), 15, True)
        text(0, 9, 200, 5, data["head"], 9)
        p.fillRect(QtCore.QRectF(mm(0), mm(16), mm(width_mm), mm(7)), QtGui.QColor(_BAND))
        text(2, 16, 160, 7, ZL.title(a) + "  ·  " + _tr("Board {0} of {1}").format(
            i + 1, len(pl["boards"])), 10, True)
        text(width_mm - 102, 16, 100, 7, source_text(bd, data.get("stock")), 9, right=True)
        info = _tr("Saw blade {0} mm, trimming {1} mm per edge.").format(
            ZL.number(pl["kerf"]), ZL.number(bd.get("trim", pl["trim"])))
        if data["allowance"] and float(data["allowance"]) > 0:
            info += " " + _tr("Parts with pre-cut (allowance {0} mm per edge).").format(
                ZL.number(data["allowance"]))
        info += " " + _tr("Orange outline: the part needs its own cut in its piece.")
        text(0, 24, width_mm, 5, info, 8, color="#666666")
        top = 31.0
        image_w = 190.0
        draw_board(p, QtCore.QRectF(mm(0), mm(top), mm(image_w), mm(height_mm - top - 10)),
                   pl, i, pt_nr=11)
        # right of the picture: the parts of this board, then the strips
        x = image_w + 5
        w = width_mm - x
        text(x, top, 10, 5, _tr("No."), 8, True, "#555555")  # key as in the list
        text(x + 10, top, w - 34, 5, _tr("Name"), 8, True, "#555555")
        text(x + w - 24, top, 24, 5, _tr("Qty"), 8, True, "#555555", right=True)
        y = top + 6
        allowance = data["allowance"]
        rows = parts_the_board(a, pl, i)
        lines = strip_lines(bd)
        bottom = height_mm - 16 - 4.5 * (len(lines) + 1)
        for n, name, z, num, extra in rows:
            if y > bottom:
                text(x, y, w, 5, "…", 9)
                y += 5
                break
            l, b = SP.part_size(z, allowance)
            text(x, y, 10, 5, str(n), 9, True, _EXTRA if extra else "#000000")
            text(x + 10, y, w - 34, 5, name, 9)
            text(x + w - 24, y, 24, 5, f"{num}×", 9, True, right=True)
            text(x + 10, y + 4.2, w - 10, 4, f"{ZL.number(l)} × {ZL.number(b)}", 7.5, color="#666666")
            y += 9.0
        y = max(y + 2, bottom + 2)
        text(x, y, w, 5, _tr("Strips (saw)"), 8, True, "#555555")
        y += 5
        for line in lines:
            text(x, y, w, 4.5, line, 7.5)
            y += 4.5
        note = too_large_text(pl)
        if note and i == 0:
            text(0, height_mm - 13, width_mm - 60, 5, note, 9, color="#b05000")
        text(width_mm - 60, height_mm - 5, 60, 5,
             _tr("Page {0} of {1}").format(nr, len(sides)), 8, color="#666666", right=True)
        # on every page, like the drawings (user 2026-12-25)
        import svg_builder
        text(0, height_mm - 5, width_mm - 65, 5, svg_builder.NOTE_NO_LIABILITY(), 7, color="#666666")
    p.end()
    return max(1, len(sides))


# ── the cut records of a file (3a: parts already cut stay out) ───────────

def cut_records(doc):
    import project
    try:
        v = project.get(doc, CUT_RECORDS, None)
    except Exception:
        v = None
    return dict(v) if isinstance(v, dict) else {}


def cut_records_set(doc, records):
    import project
    try:
        if records:
            project.set_(doc, CUT_RECORDS, records)
        else:
            project.remove(doc, CUT_RECORDS)
    except Exception:
        pass


def compute(job):
    """The plans of all sections (pure, runs in a thread). job: sections,
    allowance, boards, kerf, trim, fast, stock (data or None), cut, minimum,
    sheets (part_material.sheets: what decides a sheet's Maserung)."""
    import part_material
    import stock
    out = []
    for a in job["sections"]:
        if a.get("solid") or a.get("lengths") or a.get("pressed") or a.get("listed"):
            continue        # solid wood, stock-length worktops, pressed parts (cut after
                            # pressing) and veneer / paper (m2) don't come from boards
        z = a["rows"][0]
        lists = job.get("catalogs") or []
        sheet = part_material.sheet_grain(z.get("material_kind"), z.get("decor"), job.get("sheets"), lists)
        leftovers = stock.matching(job["stock"], SP.section_key(a)) if job.get("stock") else []
        board = SP.section_board(a, job["boards"])
        out.append((a, SP.plan_sheets(a, job["allowance"], board,
                                      job["kerf"], job["trim"], leftovers=leftovers, fast=job["fast"],
                                      cut=job["cut"], minimum=job["minimum"], grain_board=sheet != "none",
                                      sheet_across=sheet == "across",
                                      longer=SP.longer_boards(a, board, lists))))
    return out


class CuttingPlanDialog(QtWidgets.QDialog):

    def __init__(self, parent=None, sections=None, allowance=0.0, head="", doc=None):
        super().__init__(parent)
        import settings as ES
        self.sections = sections or []
        self.allowance = float(allowance or 0.0)
        self.head = head
        self.doc = doc
        self.boards = ES.get("cutting.boards")
        import feature_switches
        self.stock_on = feature_switches.at("stock") and bool(ES.get("cutting.stock.on"))
        self.minimum = (float(ES.get("cutting.stock.min_length")), float(ES.get("cutting.stock.min_width")))
        self.plans = []
        self.images = []         # for checks: (section title, index, QLabel)
        self.warnings = []
        self.boards_cut = set()        # (section index, board index) cut in this window
        self._job = None
        self._result = None
        self._again = False
        self.setWindowTitle(_tr("Cutting plan"))
        self.resize(1150, 820)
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
                              _tr("This much goes off every board edge before parts are cut."))
        top.addWidget(QtWidgets.QLabel(_tr("Saw blade:")))
        top.addWidget(self.sb_kerf)
        top.addSpacing(16)
        top.addWidget(QtWidgets.QLabel(_tr("Trimming per edge:")))
        top.addWidget(self.sb_margin)
        top.addSpacing(16)
        # best / fast (user 2026-12-21): best tries four ways, fast one
        self.cb_mode = QtWidgets.QComboBox()
        self.cb_mode.setObjectName("sp_mode")
        self.cb_mode.addItem(_tr("Best"), False)
        self.cb_mode.addItem(_tr("Fast"), True)
        self.cb_mode.setToolTip(_tr("Best: tries several ways and keeps the one with the fewest boards and "
                                    "cuts. With many parts this takes some seconds. Fast: one way, about "
                                    "five times quicker, sometimes one board more."))
        top.addWidget(QtWidgets.QLabel(_tr("Calculation:")))
        top.addWidget(self.cb_mode)
        if self.stock_on:
            top.addSpacing(16)
            self.cb_stock = QtWidgets.QCheckBox(_tr("Leftovers from stock first"))
            self.cb_stock.setObjectName("sp_use_stock")
            self.cb_stock.setChecked(True)
            top.addWidget(self.cb_stock)
        else:
            self.cb_stock = None
        top.addSpacing(16)
        self.lbl_info = QtWidgets.QLabel("")
        self.lbl_info.setObjectName("sp_info")
        top.addWidget(self.lbl_info, 1)
        vb.addLayout(top)

        expl = QtWidgets.QLabel(_tr("Cut in strips like a panel saw: first the strips over the whole board "
                                    "(S1, S2, ... blue, fence measured from the bottom edge), then each strip "
                                    "crosscut. Orange outline: the part needs its own cut in its piece. Board "
                                    "size per material kind: Settings > Cut list. The key (A1, A2, B1) is the "
                                    "same as in the cut list."))
        expl.setWordWrap(True)
        expl.setEnabled(False)
        vb.addWidget(expl)

        self.lbl_cut = QtWidgets.QLabel("")
        self.lbl_cut.setObjectName("sp_already_cut")
        self.btn_reset = QtWidgets.QPushButton(_tr("Plan all parts again"))
        self.btn_reset.setObjectName("sp_reset_cut")
        self.btn_reset.setToolTip(_tr("Forget which parts are already cut. The stock stays as it is."))
        self.btn_reset.clicked.connect(self._reset_cut)
        cut_row = QtWidgets.QHBoxLayout()
        cut_row.addWidget(self.lbl_cut)
        cut_row.addWidget(self.btn_reset)
        cut_row.addStretch(1)
        vb.addLayout(cut_row)

        self.scroll = QtWidgets.QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setObjectName("sp_scroll")
        vb.addWidget(self.scroll, 1)

        buttons = QtWidgets.QHBoxLayout()
        if self.stock_on:
            self.btn_stock = QtWidgets.QPushButton(_tr("Stock …"))
            self.btn_stock.setObjectName("sp_stock")
            self.btn_stock.clicked.connect(self._stock_click)
            buttons.addWidget(self.btn_stock)
        buttons.addStretch(1)
        self.btn_pdf = QtWidgets.QPushButton(_tr("Save PDF …"))
        self.btn_pdf.setObjectName("sp_pdf")
        self.btn_pdf.clicked.connect(self._pdf_click)
        to = QtWidgets.QPushButton(_tr("Close"))
        to.clicked.connect(self.reject)
        buttons.addWidget(self.btn_pdf)
        buttons.addWidget(to)
        vb.addLayout(buttons)

        # a change starts a new calculation after a short pause (typing 4,5)
        self._timer = QtCore.QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(350)
        self._timer.timeout.connect(self._start)
        self._poll = QtCore.QTimer(self)
        self._poll.setInterval(100)
        self._poll.timeout.connect(self._poll_tick)
        for w in (self.sb_kerf, self.sb_margin):
            w.valueChanged.connect(lambda *_: self._timer.start())
        self.cb_mode.currentIndexChanged.connect(lambda *_: self._timer.start())
        if self.cb_stock is not None:
            self.cb_stock.toggled.connect(lambda *_: self._timer.start())
        self.stock_data = None
        self._show()
        self._start()

    # ── calculation ───────────────────────────────────────────────────────
    def job(self):
        import settings as ES
        import catalog
        import part_material
        st = None
        if self.stock_on and self.cb_stock is not None and self.cb_stock.isChecked():
            import stock
            st = stock.load()
        self.stock_data = st
        return {"sections": self.sections, "allowance": self.allowance, "boards": self.boards,
                "kerf": self.sb_kerf.value(), "trim": self.sb_margin.value(),
                "fast": bool(self.cb_mode.currentData()), "stock": st,
                "cut": cut_records(self.doc), "minimum": self.minimum,
                "sheets": part_material.sheets(ES.get), "catalogs": catalog.shown()}

    def new(self):
        """Calculate now and show (checks; the window itself uses _start)."""
        self.plans = compute(self.job())
        self.boards_cut = set()
        self._show()

    def _start(self):
        if self._job is not None and self._job.is_alive():
            self._again = True
            return
        job = self.job()
        self._result = None

        def work():
            try:
                self._result = ("ok", compute(job))
            except Exception:
                self._result = ("error", traceback.format_exc())
        self._job = threading.Thread(target=work, daemon=True)
        self._job.start()
        self.lbl_info.setText(_tr("Calculating …"))
        self._poll.start()

    def _poll_tick(self):
        if self._job is not None and self._job.is_alive():
            return
        self._poll.stop()
        if self._again:
            self._again = False
            self._start()
            return
        kind, value = self._result or ("error", "")
        if kind == "ok":
            self.plans = value
            self.boards_cut = set()
            self._show()
        else:
            self.lbl_info.setText(_tr("The calculation failed. Details are in the report view."))
            try:
                import FreeCAD
                FreeCAD.Console.PrintError(str(value) + "\n")
            except ImportError:
                pass

    def wait(self, seconds=120):
        """For checks: until a running calculation has been shown."""
        import time
        end = time.time() + seconds
        while (self._timer.isActive() or self._poll.isActive()) and time.time() < end:
            QtWidgets.QApplication.processEvents()
            time.sleep(0.02)

    # ── showing ───────────────────────────────────────────────────────────
    def _show(self):
        content = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(content)
        self.images = []
        self.warnings = []
        self.cut_buttons = []
        for si, (a, pl) in enumerate(self.plans):
            band = QtWidgets.QWidget()
            band.setAutoFillBackground(True)
            # half transparent: readable in light and dark theme (user 2026-11-15,
            # like the cut list); the PDF stays light
            # only the band itself: without the selector every label in it
            # painted the colour again (darker boxes behind the texts, user 2026-12-25)
            band.setObjectName("sp_band")
            band.setStyleSheet("#sp_band { background: rgba(70, 130, 200, 60); }")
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
            for i, bd in enumerate(pl["boards"]):
                row = QtWidgets.QHBoxLayout()
                image = QtWidgets.QLabel()
                image.setPixmap(QtGui.QPixmap.fromImage(board_image(pl, i)))
                image.setAlignment(QtCore.Qt.AlignTop)
                row.addWidget(image)
                self.images.append((ZL.title(a), i, image))
                rows = [f"<b>{_html.escape(_tr('Board {0} of {1}').format(i + 1, len(pl['boards'])))}"
                        f"</b> &nbsp; <span style='color:#8c8c8c'>"
                        f"{_html.escape(_tr('occupied {0}').format(SP.percent(bd['occupied'])))}"
                        f"</span><br><span style='color:#8c8c8c'>"
                        f"{_html.escape(source_text(bd, self.stock_data))}</span><br>"]
                rows.append("<table cellspacing='0' cellpadding='2'>")
                for n, name, z, num, extra in parts_the_board(a, pl, i):
                    l, b = SP.part_size(z, self.allowance)
                    color = f" style='color:{_EXTRA}'" if extra else ""
                    rows.append(
                        f"<tr><td align='right'><b{color}>{n}</b></td><td>&nbsp;{_html.escape(name)}</td>"
                        f"<td align='right'>&nbsp;<b>{num}×</b></td>"
                        f"<td style='color:#8c8c8c'>&nbsp;{ZL.number(l)} × {ZL.number(b)}</td></tr>")
                rows.append("</table><br>")
                rows.append("<br>".join(f"<span style='color:{_STRIP}'>{_html.escape(x)}</span>"
                                        for x in strip_lines(bd)))
                legend = QtWidgets.QLabel("".join(rows))
                legend.setTextFormat(QtCore.Qt.RichText)
                legend.setWordWrap(True)
                legend.setAlignment(QtCore.Qt.AlignTop | QtCore.Qt.AlignLeft)
                side = QtWidgets.QVBoxLayout()
                side.addWidget(legend)
                if self.stock_on:
                    btn = QtWidgets.QPushButton(_tr("Board cut …"))
                    btn.setObjectName("sp_board_cut")
                    btn.setToolTip(_tr("When this board is cut: the used leftover goes out of stock, the new "
                                       "leftovers come in. You check the list first."))
                    if (si, i) in self.boards_cut:
                        btn.setText(_tr("Cut ✓"))
                        btn.setEnabled(False)
                    btn.clicked.connect(lambda _c=False, s=si, k=i: self._board_cut(s, k))
                    self.cut_buttons.append(((si, i), btn))
                    side.addWidget(btn, 0, QtCore.Qt.AlignLeft)
                side.addStretch(1)
                row.addLayout(side, 1)
                lay.addLayout(row)
                lay.addSpacing(8)
        if not self.plans:
            lay.addWidget(QtWidgets.QLabel(_tr("No parts.")))
        lay.addStretch(1)
        self.scroll.setWidget(content)
        n = sum(len(pl["boards"]) for _a, pl in self.plans)
        self.lbl_info.setText(_tr("{0} boards in total").format(n) if n != 1 else _tr("1 board in total"))
        self.btn_pdf.setEnabled(n > 0)
        already = sum(pl.get("already_cut", 0) for _a, pl in self.plans)
        self.lbl_cut.setText(_tr("{0} parts are already cut and not planned again.").format(already)
                             if already else "")
        self.lbl_cut.setVisible(bool(already))
        self.btn_reset.setVisible(bool(already))

    # ── cut / stock ───────────────────────────────────────────────────────
    def _board_cut(self, si, i):
        """3b: list of what goes out and comes in, rests editable; OK writes
        the stock and the cut record."""
        import stock
        import stock_dialog
        a, pl = self.plans[si]
        bd = pl["boards"][i]
        z = a["rows"][0]
        title = f"{getattr(self.doc, 'Label', '')}: {ZL.title(a)}, " + _tr("board {0}").format(i + 1)
        import settings as ES
        # edge band of the parts on it (K3/K4): off the stock only with
        # "edge band in stock" on, noted in the journal always (K6)
        use = SP.band_use(a, bd, float(ES.get("cutting.stock.edge_extra") or 0))
        edges_on = bool(ES.get("cutting.stock.edges"))
        dlg = stock_dialog.BoardCutDialog(self, bd, material=(z.get("material_kind", ""), z.get("decor", ""), a["d"]),
                                          title=title, stock_data=stock.load(),
                                          band_use=use if edges_on else None)
        if not dlg.exec_():
            return
        new = dlg.new_sheets()
        used = {"file": getattr(self.doc, "Label", ""),
                "material": [z.get("material_kind", ""), z.get("decor", ""), a["d"]],
                "board": list(bd["board"]), "source": bd.get("source", "full"), "parts": len(bd["parts"]),
                "rests": [[n["l"], n["b"], n["count"]] for n in new],
                "bands": [[k[0], k[1], k[2], m] for k, m in use.items()]}
        # read again just before the change: the file may be shared (K7)
        data = stock.cut_sheet(stock.load(), title, bd.get("leftover_id") if bd.get("source") == "leftover" else None,
                               new, band_use=use if edges_on else None, used=used)
        stock.save(data)
        # pieces of deleted cabinets or parts go out of the record
        alive = {pid for sec in self.sections for z in sec.get("rows") or [] for pid in z.get("pieces") or []}
        records = {k: v for k, v in cut_records(self.doc).items() if k in alive}
        for t in bd["parts"]:
            if t.get("piece_id"):
                records[t["piece_id"]] = t["sig"]
        cut_records_set(self.doc, records)
        self.boards_cut.add((si, i))
        for key, btn in self.cut_buttons:
            if key == (si, i):
                btn.setText(_tr("Cut ✓"))
                btn.setEnabled(False)

    def _reset_cut(self):
        cut_records_set(self.doc, {})
        self._timer.start()

    def _stock_click(self):
        import stock_dialog
        stock_dialog.StockDialog(self).exec_()
        self._timer.start()

    def pdf_data(self):
        return {"head": self.head, "allowance": self.allowance, "plans": self.plans,
                "stock": getattr(self, "stock_data", None)}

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
