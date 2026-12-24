"""
catalog_import.py - a table file (CSV or Excel .xlsx) of a dealer or maker
into an own catalog (plan material-katalog.md C3, user 2026-12-22).

read_table(path) -> rows (lists of text). guess(header) -> mapping
{field: column index}. articles(rows, mapping, ...) -> catalog articles.
The mapping is kept in the catalog, so the next list of the same dealer
needs no new choice.

Fields: decor, structure, name, type, d (thickness), l, b (sheet size),
size (one column "2800 x 2070"), grain, widths (edge band), article, price.

Excel without extra libraries: an .xlsx is a zip of XML files; the first
sheet is read (shared strings, inline strings, numbers). Pure, no
FreeCAD/Qt.
"""

import csv
import io
import re
import zipfile
import xml.etree.ElementTree as ET

FIELDS = ("decor", "structure", "name", "type", "d", "l", "b", "size", "grain", "widths", "article", "price")

# header words per field (small letters, German and English)
_WORDS = {
    "decor": ("dekor", "decor", "dekornummer", "dekor-nr", "dekornr", "farbe", "colour", "color"),
    "structure": ("struktur", "structure", "oberfläche", "oberflaeche", "surface"),
    "name": ("bezeichnung", "dekorname", "name", "description", "beschreibung", "text"),
    "type": ("produkt", "product", "trägermaterial", "traegermaterial", "träger", "material", "art", "typ",
             "type", "warengruppe"),
    "d": ("dicke", "stärke", "staerke", "thickness", "mm dicke", "st."),
    "l": ("länge", "laenge", "length", "lg"),
    "b": ("breite", "width", "br"),
    "size": ("format", "abmessung", "abmessungen", "size", "maße", "masse"),
    "grain": ("maserung", "grain", "faser", "laufrichtung"),
    "widths": ("kantenbreite", "edge width", "bandbreite"),
    "article": ("artikel", "artikelnummer", "art.-nr.", "art.nr.", "artnr", "article", "sku", "nummer"),
    "price": ("preis", "price", "ek", "vk"),
}

# words in the type column -> type (first hit wins, checked in this order)
_TYPE_WORDS = (
    ("edge", ("kante", "kanten", "abs", "edge", "umleimer")),
    ("worktop", ("arbeitsplatte", "worktop", "küchenarbeitsplatte")),
    ("compact", ("kompakt", "compact")),
    ("hpl", ("hpl", "laminat", "schichtstoff", "laminate", "cpl")),
    ("solid_wood", ("leimholz", "massivholz", "massiv", "solid", "3-schicht", "dreischicht")),
    ("blockboard", ("tischlerplatte", "tipla", "blockboard", "stäbchen")),
    ("plywood", ("sperrholz", "multiplex", "plywood", "birke", "furniersperrholz")),
    ("mdf", ("mdf", "hdf")),
    ("chipboard", ("span", "eurodekor", "p2", "p3", "chipboard", "particle", "melamin", "mfc", "dekorspan")),
)


# ── reading ────────────────────────────────────────────────────────────────

def _decode(raw):
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", "replace")


def read_csv(raw):
    text = _decode(raw)
    sample = text[:4096]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=";,\t|")
    except csv.Error:
        class dialect(csv.excel):
            delimiter = ";" if sample.count(";") > sample.count(",") else ","
    return [[c.strip() for c in row] for row in csv.reader(io.StringIO(text), dialect)]


_NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}


def _col(ref):
    n = 0
    for ch in re.match(r"[A-Z]+", ref).group(0):
        n = n * 26 + (ord(ch) - 64)
    return n - 1


def read_xlsx(raw):
    """First sheet of an .xlsx as rows of text."""
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        names = z.namelist()
        shared = []
        if "xl/sharedStrings.xml" in names:
            root = ET.fromstring(z.read("xl/sharedStrings.xml"))
            for si in root.findall("m:si", _NS):
                shared.append("".join(t.text or "" for t in si.iter("{%s}t" % _NS["m"])))
        sheet = "xl/worksheets/sheet1.xml"
        if sheet not in names:
            sheet = sorted(n for n in names if n.startswith("xl/worksheets/sheet"))[0]
        root = ET.fromstring(z.read(sheet))
    rows = []
    for r in root.iter("{%s}row" % _NS["m"]):
        row = []
        for c in r.findall("m:c", _NS):
            i = _col(c.get("r", "A1"))
            t = c.get("t")
            if t == "inlineStr":
                v = "".join(x.text or "" for x in c.iter("{%s}t" % _NS["m"]))
            else:
                ve = c.find("m:v", _NS)
                v = ve.text if ve is not None and ve.text is not None else ""
                if t == "s" and v != "":
                    v = shared[int(v)]
                elif t not in ("s", "str") and re.fullmatch(r"-?\d+\.0+", v or ""):
                    v = v.split(".")[0]
            while len(row) < i:
                row.append("")
            row.append(str(v).strip())
        rows.append(row)
    return rows


def read_table(path):
    with open(path, "rb") as f:
        raw = f.read()
    if raw[:2] == b"PK":
        return read_xlsx(raw)
    return read_csv(raw)


def header_row(rows, look=15):
    """Index of the row with the most known header words (lists often start
    with a title)."""
    best, best_n = 0, -1
    for i, row in enumerate(rows[:look]):
        n = sum(1 for c in row if _field_of(c))
        if n > best_n:
            best, best_n = i, n
    return best


def _field_of(cell):
    c = str(cell or "").strip().lower().rstrip(":")
    if not c:
        return None
    for f, words in _WORDS.items():
        if c in words:
            return f
    for f, words in _WORDS.items():
        if any(len(w) > 2 and w in c for w in words):
            return f
    return None


def guess(header):
    """{field: column index} from the header texts (first column per field)."""
    out = {}
    for i, c in enumerate(header):
        f = _field_of(c)
        if f and f not in out:
            out[f] = i
    return out


# ── values ─────────────────────────────────────────────────────────────────

def number(text):
    m = re.search(r"-?\d+(?:[.,]\d+)?", str(text or ""))
    return float(m.group(0).replace(",", ".")) if m else 0.0


def size(text):
    """"2800 x 2070" / "2.800 × 2.070 mm" -> (2800, 2070) or (0, 0)."""
    t = str(text or "").replace(".", "") if re.search(r"\d\.\d{3}\b", str(text or "")) else str(text or "")
    nums = re.findall(r"\d+(?:[.,]\d+)?", t)
    if len(nums) < 2:
        return 0.0, 0.0
    a, b = (float(x.replace(",", ".")) for x in nums[:2])
    return max(a, b), min(a, b)


def type_of(text, default=""):
    t = str(text or "").strip().lower()
    for typ, words in _TYPE_WORDS:
        # short words whole (abs, mdf, p2), longer ones also as the start of a
        # compound ("Leimholzplatte", "Spanplatte")
        if any(re.search(r"\b" + re.escape(w) + (r"\b" if len(w) <= 3 else ""), t) for w in words):
            return typ
    return default


def grain_of(text):
    t = str(text or "").strip().lower()
    if t in ("ja", "yes", "x", "1", "true", "mit", "with", "längs", "laengs"):
        return True
    if t in ("nein", "no", "0", "false", "ohne", "without", "-"):
        return False
    return None


def articles(rows, mapping, start=1, default_type="chipboard"):
    """Rows from index start on -> catalog articles. A row without decor is
    skipped."""
    def cell(row, f):
        i = mapping.get(f)
        return row[i] if isinstance(i, int) and 0 <= i < len(row) else ""

    out = []
    for row in rows[start:]:
        decor = cell(row, "decor")
        if not str(decor).strip():
            continue
        l, b = number(cell(row, "l")), number(cell(row, "b"))
        if (not l or not b) and "size" in mapping:
            l, b = size(cell(row, "size"))
        typ = type_of(cell(row, "type"), default_type) if "type" in mapping else default_type
        widths = [number(w) for w in re.split(r"[/;,]| und ", cell(row, "widths")) if number(w) > 0]
        price = number(cell(row, "price")) if "price" in mapping else None
        out.append({"decor": str(decor).strip(), "structure": cell(row, "structure"), "name": cell(row, "name"),
                    "type": typ, "d": number(cell(row, "d")), "l": l, "b": b,
                    "grain": grain_of(cell(row, "grain")) if "grain" in mapping else None,
                    "widths": widths, "article": cell(row, "article"), "price": price or None})
    return out
