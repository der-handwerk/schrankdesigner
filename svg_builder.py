"""
svg_builder.py - our own lightweight SVG drawing generator.

Replaces the earlier TechDraw output (TechDrawBuilder.py, removed
2026-11-25, still in git; the references below mean that file). Reason:
TechDraw ties dimensions to the DrawViewDimension/cosmetic-vertex API
(heavy, hard to style, see the orphan-object/cascade-delete bugs in the
TechDrawBuilder.py history) and only ends up in the FreeCAD tree/PDF. Plain
SVG: full control over line widths, web-native, `data-*` attributes per
element for later JS interaction (filtering/highlighting) and a tick-off
status that lives in an external DB instead of in the file.

No external dependencies (stdlib only): FreeCAD's bundled Python has no
svgwrite or similar.

Coordinate system:
  Page space: mm, origin BOTTOM LEFT, y up (like TechDraw's
  view.X/view.Y, see the TechDrawBuilder.py header comment). The flip to
  SVG's y-down only happens when the tag is written (Page._line/_rect/
  _circle/_text), never earlier. Callers never compute with SVG y.

  A `View` (page.view(cx, cy, scale)) defines a local, scaled area on
  the page: model mm coordinates (x,y) are translated to page coordinates
  via `cx + x*scale, cy + y*scale`, exactly like TechDraw's
  Vector(x,y,0) convention (origin = view centre), only without FreeCAD
  document objects.

  Dimension chain offsets (dim_x/dim_y `offset` parameter) are
  deliberately UNSCALED (page mm): a constant visual distance to the
  outline, independent of the scale, exactly like the d1/d2 constants in
  TechDrawBuilder.py.

ID convention for `data-id` (docstring agreement for a later web/ERP
connection, see memory erp-strategie.md/entwicklungs-strategie.md):
  "{cabinet_label}::{kind}::{disambiguator}"
  e.g. "Korpus1::cup_hole::DIN_L::Z812" or "Korpus1::cup_bore::Door1::0"
This ID should stay stable, so a future web UI can keep a
ticked/edited status for it in a DB without changing the SVG file
itself.
"""

import os
import math
import datetime
from xml.sax.saxutils import escape
import i18n

_tr = i18n.translator("svg_builder")

_STANDARD_SCALES = [1.0, 0.5, 0.2, 0.1, 1 / 15, 0.05, 0.02]

# Shown in the title block of every drawing. Enter it once. Shared by
# all SVG drawing types (hinge/cabinet/drawer), do not duplicate it per
# module.
WORKSHOP_NAME = "Der Handwerk"

DEFAULT_CSS = """
.cut{fill:none;stroke:#000;stroke-width:.25}
.detail{fill:none;stroke:#000;stroke-width:.18}
.hidden{fill:none;stroke:#000;stroke-width:.13;stroke-dasharray:2,1}
.hidden-fein{fill:none;stroke:#000;stroke-width:.13;stroke-dasharray:.8,.5}
.center{fill:none;stroke:#000;stroke-width:.13;stroke-dasharray:4,1,1,1}
.dim{fill:none;stroke:#000;stroke-width:.13}
.dim-text{fill:#000;font-family:sans-serif}
.hole{fill:none;stroke:#000;stroke-width:.18}
.section{fill:url(#schraffur);stroke:none}
.section2{fill:url(#schraffur2);stroke:none}
.piece{fill:#d8d8d8;stroke:#000;stroke-width:.18}
.hole-fill{fill:#fff;stroke:none}
.label{fill:#000;font-family:sans-serif}
.title{fill:#000;font-family:sans-serif;font-weight:bold}
.checked{opacity:.35}
"""


def _text_width_mm(text, size):
    """Rough width estimate for sans-serif body text: the bundled FreeCAD
    Python has no access to font metrics. ~0.52*size per character is
    slightly conservative (capitals/digits wider, i/l/space narrower);
    better to wrap a line too early than to run over the frame."""
    return len(str(text)) * size * 0.52


def auto_scale_fit(w_model, h_model, avail_w, avail_h):
    """Largest standard scale at which w_model×h_model (mm) fits into avail_w×avail_h (page mm)."""
    for s in _STANDARD_SCALES:
        if w_model * s <= avail_w and h_model * s <= avail_h:
            return s
    return _STANDARD_SCALES[-1]


def auto_scale_fit3(w, h, d, margin_l, margin_r, margin_t, margin_b, gap,
                     page_w=297.0, page_h=210.0, gap_x=None):
    """Largest standard scale for the 3-view layout (top view at the bottom,
    front view above it, side view to the right of it). Shared by
    cabinet_svg.py/drawer_svg.py, ported from TechDrawBuilder._auto_scale.
    gap_x: the gap between front and side view, if not gap."""
    for s in _STANDARD_SCALES:
        total_w = margin_l + (w + d) * s + (gap if gap_x is None else gap_x) + margin_r
        total_h = margin_b + (h + d) * s + gap + margin_t
        if total_w <= page_w and total_h <= page_h:
            return s
    return _STANDARD_SCALES[-1]


def scale_str(s):
    if s >= 1.0:
        return f"{int(s)}:1"
    return f"1:{int(round(1 / s))}"


def file_name(text, fallback="File"):
    """A label as a file or folder name: spaces become _, no path
    separators or characters Windows refuses."""
    t = (text or "").strip().replace(" ", "_")
    t = "".join("_" if c in '/\\:*?"<>|' else c for c in t)
    return t or fallback


def project_dir(doc):
    """Default drawing folder of a file (plan zeichnung-ausgabe.md F2): a
    folder named like the file next to the FCStd; never saved:
    ~/SchrankDesigner_Zeichnungen/<Label> (German name, user 2026-12-29:
    not only SVG any more). Not created here."""
    name = file_name(os.path.splitext(os.path.basename(doc.FileName))[0]
                     if doc is not None and doc.FileName else getattr(doc, "Label", ""))
    if doc is not None and doc.FileName:
        base = os.path.dirname(doc.FileName)
    else:
        base = os.path.expanduser("~/" + file_name(_tr("SchrankDesigner_Drawings")))
    return os.path.join(base, name)


def svg_dir(folder, label):
    """Folder of one cabinet's single SVG files: <folder>/SVG/<label>/ (F3)."""
    return os.path.join(folder, "SVG", file_name(label))


def NOTE_MADE_WITH():
    """Where the drawing comes from, above the note on every sheet (user
    2026-12-29: a small line to make the add-on known)."""
    return _tr("Drawn with SchrankDesigner for FreeCAD · open source · "
               "github.com/der-handwerk/schrankdesigner")


def NOTE_NO_LIABILITY():
    """The note above every title block (user 2026-12-25)."""
    return _tr("All dimensions without guarantee. Carefully calculated and tested, "
               "but please check them before you build.")


def workshop_title_block(page, cabinet_label, title, s, sheet_nr, sheet_total,
                          page_w=297.0, w=150.0, h=16.0):
    """Title block 'workshop standard' (see the textbook "Bautechnik -
    Technisches Zeichnen" p.9, without the client/architect/planning office
    fields of the official building plan variant, which do not matter for
    workshop drawings). Shared by all SVG drawing types of this project, do
    not reinvent it per drawing kind. Sits flush in the bottom right corner
    of the sheet frame (see SvgPage.sheet_frame(), 5mm margin)."""
    x = (page_w - 5.0) - w
    y = 5.0
    rows = [
        [(_tr("Workshop"), WORKSHOP_NAME or "–", 2),
         (_tr("Order"), cabinet_label, 2),
         (_tr("Drawn"), "", 1),
         (_tr("Sheet"), f"{sheet_nr}/{sheet_total}", 1)],
        [(_tr("Drawing content"), title, 3),
         (_tr("Scale"), scale_str(s), 1.5),
         (_tr("Date"), datetime.date.today().strftime("%d.%m.%Y"), 1.5)],
    ]
    page.title_block(x, y, w, h, rows)


def projection_symbol(page, x, y, h=6.0):
    """Symbol for projection method 1 (DIN ISO 5456-2, European): truncated
    cone on the left, its view from the left (two circles) to the right of it.
    x, y = bottom left corner, h = height (page mm)."""
    r_large, r_small = h / 2.0, h / 4.0
    cy = y + h / 2.0
    long = h * 1.2
    # Truncated cone: narrow side left, wide side right
    page.line(x, cy - r_small, x + long, cy - r_large, cls="detail")
    page.line(x, cy + r_small, x + long, cy + r_large, cls="detail")
    page.line(x, cy - r_small, x, cy + r_small, cls="detail")
    page.line(x + long, cy - r_large, x + long, cy + r_large, cls="detail")
    kx = x + long + h * 0.4 + r_large
    page.circle(kx, cy, r_large, cls="detail")
    page.circle(kx, cy, r_small, cls="detail")
    page.line(x - 1.0, cy, kx + r_large + 1.0, cy, cls="center")


def part_title_block(page, fields, page_w=297.0, w=182.0, h=28.0):
    """Title block for single part drawings (round N4b, based on DIN
    EN ISO 7200): 4 rows in the bottom right corner, with the symbol for
    projection method 1. fields: dict with name, part_no, count, material,
    thickness, edge_band, grain, cabinet, workshop, scale, date, drawn,
    sheet, file."""
    x = (page_w - 5.0) - w
    y = 5.0
    g = fields.get
    rows = [
        [(_tr("Name"), g("name", ""), 3), (_tr("Part no."), g("part_no", ""), 2),
         (_tr("Qty"), g("count", ""), 1)],
        [(_tr("Material"), g("material", ""), 2.5), (_tr("Thickness"), g("thickness", ""), 1),
         (_tr("Edge band"), g("edge_band", ""), 2.5)],
        [(_tr("Grain"), g("grain", ""), 1.5), (_tr("Cabinet / order"), g("cabinet", ""), 2.5),
         (_tr("Workshop"), g("workshop", WORKSHOP_NAME or "–"), 2)],
        [(_tr("Scale"), g("scale", ""), 1), (_tr("Projection"), "", 1.2),
         (_tr("Date"), g("date", datetime.date.today().strftime("%d.%m.%Y")), 1.3),
         (_tr("Drawn by"), g("drawn", ""), 1.3), (_tr("Sheet"), g("sheet", ""), 0.9),
         (_tr("File"), g("file", ""), 2.3)],
    ]
    page.title_block(x, y, w, h, rows, value_size=2.9)
    # Symbol in the projection cell (row 4, column 2)
    weights = [c[2] for c in rows[3]]
    zx = x + w * weights[0] / sum(weights)
    projection_symbol(page, zx + 3.0, y + 0.8, h=h / 4.0 - 3.2)
    return x, y, w, h


def _data_attrs(id=None, **data):
    parts = []
    if id:
        parts.append(f'id="{escape(str(id))}"')
    for k, v in data.items():
        if v is None:
            continue
        name = "data-" + k.replace("_", "-")
        parts.append(f'{name}="{escape(str(v))}"')
    return (" " + " ".join(parts)) if parts else ""


class _SilentPage:
    """Page that draws nothing (only measures chains, measure=True)."""

    def __getattr__(self, name):
        return lambda *a, **k: None


class SvgPage:
    """One A4 drawing. Coordinates in page mm, origin bottom left (y up)."""

    def __init__(self, width_mm=297.0, height_mm=210.0, title=""):
        self.w = width_mm
        self.h = height_mm
        self.title = title
        self._body = []
        # Layer of the following elements (D480): data-layer, the HTML view
        # hides them via a tick box. None = always visible.
        self._layer = None

    def set_layer(self, name):
        """Set the layer for all following elements (None = none).
        Returns the previous one, for resetting."""
        old, self._layer = self._layer, name
        return old

    def sheet_frame(self, left=20.0, right=5.0, top=5.0, bottom=5.0, cls="cut"):
        """Sheet frame (border line) per DIN: 5mm margin on 3 sides, a wider
        filing margin on the left (18-20mm) for binders, see textbook p.9."""
        self.rect(left, bottom, self.w - left - right, self.h - top - bottom, cls=cls)

    # ── Raw primitives (page space, y up; the flip happens here) ────────────
    def line(self, x1, y1, x2, y2, cls="cut", id=None, **data):
        y1s, y2s = self.h - y1, self.h - y2
        self._body.append(
            f'<line x1="{x1:.3f}" y1="{y1s:.3f}" x2="{x2:.3f}" y2="{y2s:.3f}" '
            f'class="{cls}"{_data_attrs(id=id, layer=self._layer, **data)}/>')

    def tick(self, x, y, t=1.4, cls="dim"):
        """Slash (45°) as dimension line terminator instead of an arrowhead, DIN 406:
        from bottom left to top right, about 4mm long (t=1.4 → diagonal ≈4mm)."""
        self.line(x - t, y - t, x + t, y + t, cls=cls)

    def title_block(self, x, y, w, h, rows, label_size=2.0, value_size=3.4, cls="cut"):
        """Title block as a table grid (DIN style, see Bautechnik textbook p.9).
        x,y = BOTTOM left corner (page space, y up), w/h = total size.
        rows: list of rows (equal height), each row a list of
        (label, value, weight). weight sets the column width WITHIN its own
        row (rows may have different column splits, like in the original;
        columns do not need to line up across rows)."""
        n = len(rows)
        row_h = h / n
        self.rect(x, y, w, h, cls=cls)
        for i in range(1, n):
            yy = y + h - i * row_h
            self.line(x, yy, x + w, yy, cls=cls)
        for ri, row in enumerate(rows):
            row_top = y + h - ri * row_h
            row_bot = row_top - row_h
            total_weight = sum(c[2] for c in row) or 1
            cx = x
            for ci, (label, value, weight) in enumerate(row):
                cw = w * weight / total_weight
                if ci > 0:
                    self.line(cx, row_bot, cx, row_top, cls=cls)
                if label:
                    self.text(cx + 1.5, row_top - 2.6, label, size=label_size,
                              anchor="start", cls="label")
                self._cell_value(cx + 1.5, row_bot, row_h, cw - 3.0, str(value), value_size)
                cx += cw
        # on every sheet (user 2026-12-25): the measures are checked by the
        # workshop, no liability
        self.text(x + w - 1.0, y + h + 1.2, NOTE_NO_LIABILITY(), size=1.8, anchor="end", cls="label")
        self.text(x + w - 1.0, y + h + 3.6, NOTE_MADE_WITH(), size=1.8, anchor="end", cls="label",
                  id="made_with")

    def _cell_value(self, x, row_bot, row_h, avail, txt, size):
        """Value of a title block cell inside its width (user 2026-12-25: the
        edge band ran out of the field): one line if it fits, otherwise two
        lines under the label, smaller if needed."""
        if _text_width_mm(txt, size) <= avail:
            self.text(x, row_bot + 1.6, txt, size=size, anchor="start", cls="label")
            return
        words = txt.split()
        size2 = min(size, (row_h - 3.3) / 2.15)
        best = None
        for i in range(1, len(words)):
            a, b = " ".join(words[:i]), " ".join(words[i:])
            w_ = max(_text_width_mm(a, 1.0), _text_width_mm(b, 1.0))
            if best is None or w_ < best[0]:
                best = (w_, a, b)
        one = size * avail / _text_width_mm(txt, size)
        two = min(size2, avail / best[0]) if best else 0.0
        # a little smaller in one line, otherwise two lines; much smaller only
        # as the last resort
        if one < 0.8 * size and (two >= size2 - 1e-9 or two >= one):
            gap = row_bot + 0.6
            self.text(x, gap + two * 1.1, best[1], size=round(two, 2), anchor="start", cls="label")
            self.text(x, gap, best[2], size=round(two, 2), anchor="start", cls="label")
        else:
            self.text(x, row_bot + 1.6, txt, size=round(one, 2), anchor="start", cls="label")

    def rect(self, x, y, w, h, cls="cut", id=None, **data):
        """x,y = BOTTOM left corner (page space, y up), w/h positive."""
        svg_y = self.h - (y + h)
        self._body.append(
            f'<rect x="{x:.3f}" y="{svg_y:.3f}" width="{w:.3f}" height="{h:.3f}" '
            f'class="{cls}"{_data_attrs(id=id, layer=self._layer, **data)}/>')

    def polyline(self, points, cls="cut", id=None, **data):
        """Polyline through points [(x, y), ...] (page space, y up), open."""
        pts = " ".join(f"{x:.3f},{self.h - y:.3f}" for x, y in points)
        self._body.append(
            f'<polyline points="{pts}" class="{cls}"{_data_attrs(id=id, layer=self._layer, **data)}/>')

    def circle(self, cx, cy, r, cls="hole", id=None, **data):
        svg_y = self.h - cy
        self._body.append(
            f'<circle cx="{cx:.3f}" cy="{svg_y:.3f}" r="{r:.3f}" '
            f'class="{cls}"{_data_attrs(id=id, layer=self._layer, **data)}/>')

    def text(self, x, y, s, size=3.5, anchor="middle", cls="label", rotate=0, id=None, **data):
        svg_y = self.h - y
        transform = f' transform="rotate({rotate} {x:.3f} {svg_y:.3f})"' if rotate else ""
        self._body.append(
            f'<text x="{x:.3f}" y="{svg_y:.3f}" font-size="{size}" text-anchor="{anchor}" '
            f'class="{cls}"{transform}{_data_attrs(id=id, layer=self._layer, **data)}>{escape(str(s))}</text>')

    def text_block(self, x, y, s, max_width, size=3.0, cls="label",
                   line_gap=1.35, id=None):
        """Multi-line, left-aligned text, word-wrapped at max_width
        (page mm). Only breaks at spaces; a single overlong word is not
        hard-split (practically never needed in labels).
        Lines run DOWNWARDS (page space y up -> smaller y). Returns the
        y of the last written line, so the caller can stack more content
        below it. Meant for the zone free of the title block.
        Collision avoidance stays with the caller (start y + line count)."""
        words = str(s).split()
        if not words:
            return y
        rows, cur = [], words[0]
        for w in words[1:]:
            if _text_width_mm(cur + " " + w, size) <= max_width:
                cur += " " + w
            else:
                rows.append(cur)
                cur = w
        rows.append(cur)
        step = size * line_gap
        for i, row in enumerate(rows):
            self.text(x, y - i * step, row, size=size, anchor="start",
                      cls=cls, id=(f"{id}::{i}" if id else None))
        return y - (len(rows) - 1) * step

    class _GroupCtx:
        def __init__(self, page, open_tag):
            self._page, self._open_tag, self._start = page, open_tag, None

        def __enter__(self):
            self._start = len(self._page._body)
            return self

        def __exit__(self, *exc):
            inner = self._page._body[self._start:]
            del self._page._body[self._start:]
            self._page._body.append(self._open_tag)
            self._page._body.extend(inner)
            self._page._body.append("</g>")

    def group(self, cls=None, id=None, **data):
        """Context manager: wraps all elements added in the with block in a <g>
        (basis for later JS filtering/highlighting/ticking per logical unit)."""
        cls_attr = f' class="{cls}"' if cls else ""
        tag = f'<g{cls_attr}{_data_attrs(id=id, **data)}>'
        return SvgPage._GroupCtx(self, tag)

    def view(self, cx, cy, scale=1.0):
        return View(self, cx, cy, scale)

    # ── Ausgabe ─────────────────────────────────────────────────────────
    def to_svg_string(self):
        body = "\n".join(self._body)
        # Opaque white sheet as the lowest element. Without it image
        # viewers (xviewer/eog/gwenview) show the transparent background
        # as a checkerboard; browsers (mostly) render it white. Making it
        # explicit makes both the same.
        return (
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{self.w}mm" height="{self.h}mm" '
            f'viewBox="0 0 {self.w:.3f} {self.h:.3f}">\n'
            f'<title>{escape(self.title)}</title>\n'
            f'<style>{DEFAULT_CSS}</style>\n'
            # Hatching for section faces (DIN ISO 128-50: thin lines
            # at 45 degrees, class .section)
            '<defs><pattern id="schraffur" width="1.5" height="1.5" '
            'patternUnits="userSpaceOnUse" patternTransform="rotate(45)">'
            '<line x1="0" y1="0" x2="0" y2="1.5" stroke="#000" stroke-width=".13"/>'
            '</pattern>'
            # adjacent part: hatching in the other direction
            '<pattern id="schraffur2" width="1.5" height="1.5" '
            'patternUnits="userSpaceOnUse" patternTransform="rotate(-45)">'
            '<line x1="0" y1="0" x2="0" y2="1.5" stroke="#000" stroke-width=".13"/>'
            '</pattern></defs>\n'
            f'<rect x="0" y="0" width="{self.w:.3f}" height="{self.h:.3f}" fill="#fff"/>\n'
            f'{body}\n'
            '</svg>\n'
        )

    def save(self, path):
        with open(path, "w", encoding="utf-8") as f:
            f.write(self.to_svg_string())
        return path


class View:
    """Local, scaled area on an SvgPage. Model mm coordinates,
    origin = view centre (like TechDraw's Vector(x,y,0) convention)."""

    def __init__(self, page, cx, cy, scale=1.0):
        self.page, self.cx, self.cy, self.scale = page, cx, cy, scale

    def _p(self, x, y):
        return (self.cx + x * self.scale, self.cy + y * self.scale)

    def line(self, x1, y1, x2, y2, cls="cut", id=None, **data):
        p1, p2 = self._p(x1, y1), self._p(x2, y2)
        self.page.line(*p1, *p2, cls=cls, id=id, **data)

    def rect(self, x, y, w, h, cls="cut", id=None, **data):
        p1 = self._p(x, y)
        self.page.rect(p1[0], p1[1], w * self.scale, h * self.scale, cls=cls, id=id, **data)

    def polyline(self, points, cls="cut", id=None, **data):
        self.page.polyline([self._p(x, y) for x, y in points], cls=cls, id=id, **data)

    def circle(self, cx, cy, r, cls="hole", id=None, **data):
        """r = model mm. The radius on the page has a minimum size (0.5mm), so
        drill markers at a small scale (cabinet overview) do not shrink below
        the line width and show up as a blob instead of a ring."""
        p = self._p(cx, cy)
        r_page = max(r * self.scale, 0.5)
        self.page.circle(p[0], p[1], r_page, cls=cls, id=id, **data)

    def text(self, x, y, s, size=3.5, anchor="middle", cls="label", id=None, **data):
        p = self._p(x, y)
        self.page.text(p[0], p[1], s, size=size, anchor=anchor, cls=cls, id=id, **data)

    def group(self, cls=None, id=None, **data):
        return self.page.group(cls=cls, id=id, **data)

    def dim_x(self, x1, x2, y0, value, offset, label=None, id=None, flip_small=False, text_shift=0.0, **data):
        """Horizontal dimension chain. x1,x2,y0 = model mm; offset = page mm (unscaled, sign = side).
        text_shift: page mm along the line for the figure (chains move a
        flipped figure clear of its flipped neighbour)."""
        p1x, p1y = self._p(x1, y0)
        p2x, _ = self._p(x2, y0)
        sign = 1.0 if offset >= 0 else -1.0
        y_dim = p1y + offset
        gap, over = 1.5 * sign, 2.0 * sign
        self.page.line(p1x, p1y + gap, p1x, y_dim + over, cls="dim")
        self.page.line(p2x, p1y + gap, p2x, y_dim + over, cls="dim")
        self.page.line(p1x, y_dim, p2x, y_dim, cls="dim")
        self.page.tick(p1x, y_dim)
        self.page.tick(p2x, y_dim)
        txt = label if label is not None else f"{value:.0f}"
        # Dimension figure ALWAYS above the dimension line (DIN 406/1356),
        # whichever side the dimension line is on (do not scale with `sign`,
        # otherwise the figure ends up below a dimension line that lies below
        # instead of above it).
        lo, hi = min(p1x, p2x), max(p1x, p2x)
        needed = 1.8 * len(txt) + 2.0
        fits = (hi - lo) >= needed
        cx = (p1x + p2x) / 2 if fits or flip_small else hi + needed / 2 + 1.0
        cx += text_shift
        # flip_small (chains, user 2026-12-14): a figure that does not fit goes
        # centred to the other side of the line instead of onto its neighbour
        # away from the part, clear of the extension lines (user 2026-12-14)
        ty = y_dim + 2.2 if fits or not flip_small else (y_dim - 4.6 if sign < 0 else y_dim + 2.8)
        self.page.text(cx, ty, txt, size=3.2,
                        anchor="middle", cls="dim-text", id=id, **data)

    def dim_y(self, y1, y2, x0, value, offset, label=None, id=None, flip_small=False, text_shift=0.0, **data):
        """Vertical dimension chain. y1,y2,x0 = model mm; offset = page mm (unscaled, sign = side).
        text_shift: like dim_x."""
        p1x, p1y = self._p(x0, y1)
        _, p2y = self._p(x0, y2)
        sign = 1.0 if offset >= 0 else -1.0
        x_dim = p1x + offset
        gap, over = 1.5 * sign, 2.0 * sign
        self.page.line(p1x + gap, p1y, x_dim + over, p1y, cls="dim")
        self.page.line(p1x + gap, p2y, x_dim + over, p2y, cls="dim")
        self.page.line(x_dim, p1y, x_dim, p2y, cls="dim")
        self.page.tick(x_dim, p1y)
        self.page.tick(x_dim, p2y)
        txt = label if label is not None else f"{value:.0f}"
        # Like dim_x: dimension figure always on the same fixed side of the
        # dimension line (confirmed by testing, do not scale with `sign`).
        lo, hi = min(p1y, p2y), max(p1y, p2y)
        needed = 1.8 * len(txt) + 2.0
        fits = (hi - lo) >= needed
        cy = (p1y + p2y) / 2 if fits or flip_small else hi + needed / 2 + 1.0
        cy += text_shift
        # away from the part, clear of the extension lines (user 2026-12-14:
        # the 19s of the left chain sat on them); rotated text lies left of tx
        tx = x_dim - 2.2 if fits or not flip_small else (x_dim - 3.0 if sign < 0 else x_dim + 4.6)
        self.page.text(tx, cy, txt, size=3.2,
                        anchor="middle", cls="dim-text", rotate=-90, id=id, **data)

    def dim_running(self, positions, x0, offset, label_size=2.6,
                    min_label_gap_mm=4.0, id_prefix=None, null_circle=False, rotated=False,
                    shift=False, measure=False):
        """Running dimension chain / datum dimensioning as 'ordinate
        dimensioning' (DIN 406/1356: values added up from a datum, along a
        continuous extension line, see textbook p.18). One reference line
        through ALL positions (model mm, along y at a fixed x0), with a
        slash tick at EVERY position; the figure (cumulative value from
        positions[0]) is only written at as many ticks as fit without
        overlapping (e.g. for a dovetail division that shrinks to 1-2mm
        paper distance at the scale; in-between ticks stay without a
        figure, but visible).
        offset = page mm (unscaled, sign = side, as with dim_x/dim_y).
        IMPORTANT: do not leave it out or set it to 0, otherwise the
        reference line lies exactly on the outline edge and paints over the
        real (e.g. dovetail) profile that reaches the same x coordinate."""
        if len(positions) < 2:
            return {"away": 0.0, "forth": 0.0}
        if measure:
            # only measure how far the figures reach across the chain
            # (spacing of several chains, user 2026-11-13: "measurements are
            # too close between Laufschiene and S1")
            real, self.page = self.page, _SilentPage()
            try:
                return self.dim_running(positions, x0, offset, label_size, min_label_gap_mm,
                                        id_prefix, null_circle, rotated, shift)
            finally:
                self.page = real
        ext = {"away": 0.0, "forth": 0.0}
        ref = positions[0]
        sign = 1.0 if offset >= 0 else -1.0
        p0x, p0y = self._p(x0, positions[0])
        _, p1y = self._p(x0, positions[-1])
        x_dim = p0x + offset
        self.page.line(x_dim, p0y, x_dim, p1y, cls="dim")
        gaps = [positions[i + 1] - positions[i] for i in range(len(positions) - 1)]
        min_gap_model = min(gaps) if gaps else 0
        page_gap = min_gap_model * self.scale
        step = max(1, math.ceil(min_label_gap_mm / page_gap)) if page_gap > 1e-6 else len(positions)
        anchor = "start" if sign >= 0 else "end"
        if shift:
            # write every figure (the workshop needs all dimensions); if two are
            # too close, the next one goes to the other side of the dimension line
            step = 1
        last_py, other_side = None, False
        for i, z in enumerate(positions):
            _, py = self._p(x0, z)
            if shift and rotated and i > 0:
                # rotated figures only need their text height across
                # (user 2026-11-16: chains switched sides too often)
                if last_py is not None and abs(py - last_py) < label_size * 1.25:
                    other_side = not other_side
                else:
                    other_side = False
                last_py = py
            if i == 0 and null_circle:
                last_py = py
                # origin as a small circle instead of "0" (DIN 406, ordinate
                # dimensioning; user 2026-11-10: "a few 0 measurements")
                self.page.circle(x_dim, py, 0.8, cls="dim")
                continue
            self.page.tick(x_dim, py)
            if i % step == 0 or i == len(positions) - 1:
                # absolute value: a chain can also run from top to bottom
                val = abs(z - ref)
                pid = f"{id_prefix}::{i}" if id_prefix else None
                if rotated:
                    # vertical dimension figure, readable from the right (DIN 406)
                    tx = x_dim + label_size + 0.4 if other_side else x_dim - 1.2
                    side = "away" if (1.0 if other_side else -1.0) == sign else "forth"
                    ext[side] = max(ext[side], label_size + 1.2)
                    self.page.text(tx, py, f"{round(val, 1):g}" if shift else f"{val:.0f}",
                                   size=label_size, anchor="middle", cls="dim-text",
                                   rotate=-90, id=pid)
                else:
                    # workshop chains (staggered) with tenths like the
                    # rotated ones, otherwise 56.5 rounded to 56 (standing parts,
                    # height chain; found 2026-11-12)
                    txt = f"{round(val, 1):g}" if shift else f"{val:.0f}"
                    ext["away"] = max(ext["away"], 2.0 + len(txt) * label_size * 0.55)
                    self.page.text(x_dim + 2.0 * sign, py, txt,
                                   size=label_size, anchor=anchor, cls="dim-text", id=pid)
        return ext

    def dim_running_x(self, positions, y0, offset, label_size=2.6,
                      min_label_gap_mm=4.0, id_prefix=None, null_circle=False,
                      shift=False, rotated=False, measure=False):
        """Like dim_running, but the reference line runs along x at a fixed
        y0 (model mm); the cumulative values from positions[0] run to the
        right (or, when positions fall, to the left: values as absolute
        amount from the right edge). For rows that lie along the HORIZONTAL
        part axis (hinge/mounting plate heights on a panel drawn upright,
        shelf support hole row)."""
        if len(positions) < 2:
            return {"away": 0.0, "forth": 0.0}
        if measure:
            real, self.page = self.page, _SilentPage()
            try:
                return self.dim_running_x(positions, y0, offset, label_size, min_label_gap_mm,
                                          id_prefix, null_circle, shift, rotated)
            finally:
                self.page = real
        ext = {"away": 0.0, "forth": 0.0}
        ref = positions[0]
        sign = 1.0 if offset >= 0 else -1.0
        p0x, p0y = self._p(positions[0], y0)
        p1x, _ = self._p(positions[-1], y0)
        y_dim = p0y + offset
        self.page.line(p0x, y_dim, p1x, y_dim, cls="dim")
        gaps = [abs(positions[i + 1] - positions[i]) for i in range(len(positions) - 1)]
        page_gap = (min(gaps) if gaps else 0) * self.scale
        step = max(1, math.ceil(min_label_gap_mm / page_gap)) if page_gap > 1e-6 else len(positions)
        if shift:
            step = 1
        last_px, other_side = None, False
        for i, x in enumerate(positions):
            px, _ = self._p(x, y0)
            if shift:
                limit = label_size * 1.25 if rotated else min_label_gap_mm * 1.6
                if last_px is not None and abs(px - last_px) < limit:
                    other_side = not other_side
                else:
                    other_side = False
                last_px = px
            if i == 0 and null_circle:
                self.page.circle(px, y_dim, 0.8, cls="dim")
                continue
            self.page.tick(px, y_dim)
            if i % step == 0 or i == len(positions) - 1:
                val = abs(x - ref)
                pid = f"{id_prefix}::{i}" if id_prefix else None
                if rotated:
                    # figure in the direction of the extension line (ordinate dimensioning,
                    # DIN 406), readable from the right; only needs one text height
                    # across (dense chains, standing parts W4)
                    away = -sign if other_side else sign
                    txt = f"{round(val, 1):g}" if shift else f"{val:.0f}"
                    # rotated, the figure stands across the chain: it reaches as far
                    # as it is long
                    side = "away" if away == sign else "forth"
                    ext[side] = max(ext[side], 1.2 + _text_width_mm(txt, label_size))
                    self.page.text(px + label_size * 0.35, y_dim + 1.2 * away, txt,
                                   size=label_size, anchor="start" if away > 0 else "end",
                                   cls="dim-text", rotate=-90, id=pid)
                    continue
                ty = y_dim + (-1.0 * sign if other_side else 2.5 * sign)
                if other_side and sign < 0:
                    ty = y_dim + 1.0
                side = "forth" if other_side else "away"
                ext[side] = max(ext[side], 1.0 + label_size)
                self.page.text(px, ty, f"{round(val, 1):g}" if shift else f"{val:.0f}",
                               size=label_size, anchor="middle", cls="dim-text", id=pid)
        return ext
