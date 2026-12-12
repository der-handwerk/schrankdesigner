"""
survey.py - load a room from a survey (app "Aufmass", phase 1, user
2026-11-29, format in aufmass_format/).

The app measures the room on the phone and writes a ZIP file
(aufmass.json + photos/) or only aufmass.json. Here it becomes the file's
room (room.py), almost 1:1. Format version 2 uses the English keys of
room.py and wall_items.py; old German version 1 files are translated on
read (APP_WORDS).

Rules (spec section 4):
  - millimetres, floor plan x/y with y up.
  - walls clockwise (seen from above, the room on the right). If the file
    runs the other way it is turned round (safety net), the positions of
    the items on the walls are mirrored.
  - wall 1 (index 0) = back. raum.hinten in the file names it, the
    question while loading can change it (D510); after that the order is
    fixed.
  - corner 1 = start of the back wall, it lies at (0, 0) in the room, the
    back wall runs along +x.
Only items from the catalog (wall_items.KINDS), no "other" (D505).
Where each value comes from (laser, manual, ar, estimated) and the
tolerance stay in the new room key "survey", as do unknown entries.

Pure: no FreeCAD imports, testable by unittest. Run as a script it
rewrites the catalog (aufmass_format/catalog_v2.json).
"""

import base64
import copy
import datetime
import json
import math
import os
import re
import zipfile

import room as R
import wall_items as W
import i18n

_tr = i18n.translator("survey")

FORMAT = "survey"


# Words of the old German format (version 1, app until 2026-12). Version 2
# files use the English words on the right.
APP_WORDS = {
    "abfluss": "drain", "boden": "floor", "abstand": "distance", "anschlag": "hinge_side", "art": "kind",
    "arten": "kinds", "aufgehen": "opens", "aufmass": "survey", "bezug": "reference",
    "bis_ecke": "to_corner", "breite": "width", "bruestung": "sill", "datei": "file",
    "decke": "ceiling", "deckenhoehe": "ceiling_height", "diagonale": "diagonal",
    "durchmesser": "diameter", "ecken": "corners", "einheit": "unit_name", "erstellt": "created",
    "fenster": "window", "fensterbank": "window_sill", "fotos": "photos",
    "geschaetzt": "estimated", "groesse": "size", "hand": "manual", "heizkoerper": "radiator",
    "hinten": "back", "hoehe": "height", "hoehe_abstand": "height_distance",
    "hoehe_wand": "wall_height", "kasten": "box", "laengs": "along", "laibung": "reveal",
    "links": "left", "messungen": "measurements", "mitte": "middle", "notiz": "note_text",
    "oben": "top", "offen": "open", "pfeiler": "pillar", "projekt": "project",
    "quelle": "source_kind", "quer": "across", "raus": "out", "rechts": "right", "rein": "in",
    "rohr_senkrecht": "pipe_vertical", "rohr_waagerecht": "pipe_horizontal", "schraege": "slope",
    "schraegen": "slopes", "sockelleiste": "skirting", "steckdose": "socket", "stufe": "step",
    "teil": "part", "tiefe": "depth", "toleranz": "tolerance", "tuer": "door", "unten": "bottom",
    "unterzug": "beam_down", "von_ecke": "from_corner", "von_wand": "from_wall", "wand": "wall",
    "wandteile": "wall_items", "wasser": "water", "wert": "value", "zulauf": "supply",
    "schalter": "switch", "abluft": "exhaust", "ablauf": "outflow", "hoch": "item_height",
    "richtung": "direction", "abstand2": "distance2", "senkrecht": "vertical", "waagerecht": "horizontal",
    "nur_schraege": "slope_only", "raum": "room", "ort": "place", "namen": "names", "felder": "fields",
    "auswahl": "choices", "achsen": "axes", "quellen": "sources", "fest": "fixed", "winkel": "angle",
    "stativ": "tripod", "ausgleich": "fit", "passt_nicht": "misfit", "aufmass-katalog": "survey-catalog",
    "vorlage": "template", "ecke": "corner",
}
# free text: never translated
_FREE_TEXT = ("note_text", "name", "file", "id", "created", "de", "en")


def _translate(o, table):
    if isinstance(o, dict):
        out = {}
        for k, v in o.items():
            k2 = table.get(k, k)
            out[k2] = v if k2 in _FREE_TEXT or k in _FREE_TEXT else _translate(v, table)
        return out
    if isinstance(o, list):
        return [_translate(v, table) for v in o]
    if isinstance(o, str):
        return table.get(o, o)
    return o


def from_app(d):
    """File data -> the English words of room.py. Version 2 files (app from
    2026-12) are English already; version 1 files are German and get
    translated (APP_WORDS), then count as version 2."""
    if not isinstance(d, dict) or not isinstance(d.get("version"), int) or d["version"] >= 2:
        return d
    d = _translate(d, APP_WORDS)
    d["version"] = 2
    for f in d.get("photos") or []:
        if isinstance(f, dict) and str(f.get("file", "")).startswith("fotos/"):
            f["file"] = "photos/" + f["file"][6:]
    return d


VERSION = 2
CATALOG_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                             "aufmass_format", "catalog_v2.json")

# where a value comes from, default tolerance in mm (spec 5.1)
SOURCES = {"laser": 2.0, "manual": 3.0, "ar": 15.0, "estimated": 30.0}
UNCHECKED = ("ar", "estimated")

# names of the catalog items, English; the catalog carries them in every
# language that has a translations/SchrankDesigner_<lang>.ts (context
# "survey_catalog"), so a new language there names the items in the app too
_N = "survey_catalog"
NAMES_EN = {"window": i18n.noop("survey_catalog", "Window"), "door": i18n.noop("survey_catalog", "Door"),
            "socket": i18n.noop("survey_catalog", "Socket"), "switch": i18n.noop("survey_catalog", "Switch"),
            "water": i18n.noop("survey_catalog", "Water"), "box": i18n.noop("survey_catalog", "Wall box"),
            "radiator": i18n.noop("survey_catalog", "Radiator"), "exhaust": i18n.noop("survey_catalog", "Exhaust vent"),
            "skirting": i18n.noop("survey_catalog", "Skirting board"),
            "pipe_horizontal": i18n.noop("survey_catalog", "Pipe (horizontal)"), "drain": i18n.noop("survey_catalog", "Drain"),
            "pipe_vertical": i18n.noop("survey_catalog", "Pipe (vertical)"), "pillar": i18n.noop("survey_catalog", "Pillar"),
            "beam_down": i18n.noop("survey_catalog", "Beam"), "step": i18n.noop("survey_catalog", "Step")}


def catalog_names(kind):
    """{lang: name} of a catalog item in every language."""
    return {lang: i18n.translate_to(lang, _N, NAMES_EN[kind]) for lang in i18n.languages()}


# fixed choice for text fields
SELECTION = {"hinge_side": ["left", "right"], "opens": ["in", "out"],
           "water": ["supply", "outflow"],
           "direction": ["across", "along"], "top": ["ceiling", "slope", "slope_only"]}

# fields of an item that are no dimension (stay as they are)
_META = ("id", "kind", "note_text", "photos", "source_kind", "tolerance")


# ── Catalog ──────────────────────────────────────────────────────────────

def catalog():
    """The shared catalog for app, FreeCAD and planner, made from wall_items.py
    (spec section 3)."""
    kinds = []
    for kind in W.KINDS:
        fields = dict(W.STANDARD[kind])
        kinds.append({
            "kind": kind,
            "place": "wall" if kind in W.WALL_KINDS else "room",
            "middle": kind in W.MIDDLE,
            "names": catalog_names(kind),
            "fields": fields,
            "choices": {f: SELECTION[f] for f in fields if f in SELECTION},
            "axes": _axes(kind),
        })
    return {"format": "survey-catalog", "version": VERSION, "unit_name": "mm",
            "kinds": kinds,
            "slope": {"fields": dict(R.SLOPE_STANDARD)},
            "sources": dict(SOURCES)}


def _axes(kind):
    """Measured sides per direction (D521-D529): size field, bottom edge field
    (None: middle), fixed value (door: floor = 0)."""
    t = W.new(kind)
    out = {"x": {"size": W._X_SIZE.get(kind, "width")}}
    if "z" in W.axes(t):
        bottom, g, f = W._Z[kind]
        out["z"] = {"size": g, "bottom": bottom, "fixed": list(f) if f else None}
    return out


def catalog_json():
    return json.dumps(catalog(), ensure_ascii=False, indent=2) + "\n"


# ── Read and check ───────────────────────────────────────────────────────

# version 2: id "survey-data", data-file; version 1: id "aufmass-daten", data-datei
_HTML_DATA = re.compile(r'<script type="application/json" id="(?:survey-data|aufmass-daten)">(.*?)</script>', re.S)
_HTML_PHOTO = re.compile(r'<img data-(?:file|datei)="([^"]+)" src="data:image/jpeg;base64,([A-Za-z0-9+/=]+)"')


def html_read(text):
    """Shared page from the app (D515): data in the script block, photos as
    data: images with data-file. -> (data, photos)."""
    m = _HTML_DATA.search(text)
    if not m:
        raise ValueError(_tr("There is no survey in the page."))
    data = from_app(json.loads(m.group(1)))
    photos = {f"photos/{os.path.basename(n)}": base64.b64decode(b) for n, b in _HTML_PHOTO.findall(text)}
    return data, photos


def read(path):
    """-> (data, photos) from a ZIP (aufmass.json + photos/...), a shared HTML
    page of the app or a JSON file. photos: {path in the ZIP: bytes}.
    ValueError for anything unreadable."""
    photos = {}
    try:
        if not zipfile.is_zipfile(path):
            with open(path, "rb") as f:
                head = f.read(512).lstrip()
            if head[:1] == b"<":
                with open(path, encoding="utf-8") as f:
                    return html_read(f.read())
        if zipfile.is_zipfile(path):
            with zipfile.ZipFile(path) as z:
                names = z.namelist()
                js = "aufmass.json" if "aufmass.json" in names else next(
                    (n for n in names if n.endswith(".json") and "/" not in n.strip("/")), None)
                if js is None:
                    raise ValueError(_tr("There is no aufmass.json in the ZIP file."))
                data = json.loads(z.read(js).decode("utf-8"))
                for n in names:
                    if n.startswith(("photos/", "fotos/")) and not n.endswith("/"):
                        photos["photos/" + n.split("/", 1)[1]] = z.read(n)
        else:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, zipfile.BadZipFile) as e:
        raise ValueError(_tr("The file cannot be read: {0}").format(e))
    return from_app(data), photos


def _number(v):
    """Number from v or {"wert": v}; None if none."""
    if isinstance(v, dict):
        v = v.get("value")
    if isinstance(v, bool):
        return None
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if math.isfinite(x) else None


def check(d):
    """-> (errors, notes): lists of short sentences. With errors the file can't
    be loaded."""
    d = from_app(d)
    error, notes = [], []
    if not isinstance(d, dict) or d.get("format") != FORMAT:
        return [_tr("This is not a survey file.")], notes
    v = d.get("version")
    if not isinstance(v, int) or v < 1:
        error.append(_tr("The file has no valid version."))
    elif v > VERSION:
        notes.append(_tr("The file is newer than SchrankDesigner. Unknown entries are kept."))
    if d.get("unit_name", "mm") != "mm":
        error.append(_tr("The file is not in millimetres."))
    room = d.get("room")
    if not isinstance(room, dict):
        error.append(_tr("There is no room in the file."))
        return error, notes
    corners = room.get("corners")
    if not isinstance(corners, list) or len(corners) < 3:
        error.append(_tr("The room needs at least three corners."))
    elif any(not isinstance(e, dict) or _number(e.get("x")) is None or _number(e.get("y")) is None
             for e in corners):
        error.append(_tr("A corner has no valid coordinates."))
    h = _number(room.get("ceiling_height"))
    if room.get("ceiling_height") is not None and (h is None or h <= 0):
        error.append(_tr("The room height is not valid."))
    return error, notes


# ── Turn round and rotate ────────────────────────────────────────────────

def _points(d):
    return [(float(_number(e["x"])), float(_number(e["y"]))) for e in d["room"]["corners"]]


def _face(pts):
    return 0.5 * sum(pts[i][0] * pts[(i + 1) % len(pts)][1] - pts[(i + 1) % len(pts)][0] * pts[i][1]
                     for i in range(len(pts)))


def against_clockwise(d):
    """Do the corners run counter-clockwise (room on the left)?"""
    return _face(_points(d)) > 0


def _length(a, b):
    return math.hypot(b[0] - a[0], b[1] - a[1])


def _mirror(t, L):
    """Position of an item on a wall that now runs the other way."""
    t = dict(t)
    kind = t.get("kind")
    for field in ("distance", "distance2"):
        a = _number(t.get(field))
        if a is None:
            continue
        if kind in W.MIDDLE:
            t[field] = round(L - a, 3)
        else:
            b = _number(t.get("width"))
            if b is None:
                b = float(W.STANDARD.get(kind, {}).get("width", 0.0) or 0.0)
            t[field] = round(L - a - b, 3)
    return t


def _wall_key(dct, f):
    """{"<wall>": x} with new wall numbers f(old)."""
    return {str(f(int(k))): v for k, v in (dct or {}).items() if str(k).lstrip("-").isdigit()}


def _measurements_renumber(ms, wall_f, corner_f):
    out = []
    for m in ms or []:
        m = dict(m)
        if isinstance(m.get("wall"), int):
            m["wall"] = wall_f(m["wall"])
        for k in ("from_corner", "to_corner", "corner"):
            if isinstance(m.get(k), int):
                m[k] = corner_f(m[k])
        out.append(m)
    return out


def _is_open_list(list_, n, wall=lambda j: j):
    """Open walls (D538): valid numbers, renumbered."""
    out = set()
    for j in list_ or []:
        if isinstance(j, int) and not isinstance(j, bool) and 0 <= j < n:
            out.add(wall(j))
    return sorted(out)


def reverse(d):
    """Corners the other way (clockwise), the same back wall. New wall k = old
    wall (n - k) % n, backwards; the items on it mirrored."""
    d = copy.deepcopy(d)
    room = d["room"]
    old = room["corners"]
    pts = _points(d)
    n = len(old)
    room["corners"] = [old[(1 - k) % n] for k in range(n)]
    wall = lambda j: (n - j) % n
    corner = lambda i: (1 - i) % n
    new_wt = {}
    for k, parts in (room.get("wall_items") or {}).items():
        j = int(k)
        L = _length(pts[j % n], pts[(j + 1) % n])
        new_wt[str(wall(j))] = [_mirror(t, L) if isinstance(t, dict) else t for t in parts]
    room["wall_items"] = new_wt
    room["slopes"] = _wall_key(room.get("slopes"), wall)
    room["open"] = _is_open_list(room.get("open"), n, wall)
    if isinstance(room.get("back"), int):
        room["back"] = wall(room["back"])
    d["measurements"] = _measurements_renumber(d.get("measurements"), wall, corner)
    for f in d.get("photos") or []:
        b = f.get("reference") if isinstance(f, dict) else None
        if isinstance(b, dict) and isinstance(b.get("wall"), int):
            b["wall"] = wall(b["wall"])
    return d


def rotate(d, h):
    """Wall h becomes wall 1 (back): new wall k = old wall (k + h) % n."""
    d = copy.deepcopy(d)
    room = d["room"]
    n = len(room["corners"])
    h %= n
    if h == 0:
        room["back"] = 0
        return d
    room["corners"] = [room["corners"][(k + h) % n] for k in range(n)]
    wall = lambda j: (j - h) % n
    room["wall_items"] = _wall_key(room.get("wall_items"), wall)
    room["slopes"] = _wall_key(room.get("slopes"), wall)
    room["open"] = _is_open_list(room.get("open"), n, wall)
    room["back"] = 0
    d["measurements"] = _measurements_renumber(d.get("measurements"), wall, wall)
    for f in d.get("photos") or []:
        b = f.get("reference") if isinstance(f, dict) else None
        if isinstance(b, dict) and isinstance(b.get("wall"), int):
            b["wall"] = wall(b["wall"])
    return d


def aligned(d):
    """The data clockwise (turned round if needed), unchanged otherwise.
    -> (data, turned)."""
    if against_clockwise(d):
        return reverse(d), True
    return copy.deepcopy(d), False


def back_from_file(d):
    h = d.get("room", {}).get("back", 0)
    n = len(d.get("room", {}).get("corners") or [])
    return h % n if isinstance(h, int) and n else 0


def floor_plan(d):
    """Corners clockwise, for the back wall question: -> (points, back)."""
    a, _u = aligned(d)
    return _points(a), back_from_file(a)


# ── Into the room ────────────────────────────────────────────────────────

def _source(x):
    if isinstance(x, dict):
        q = x.get("source_kind")
        tol = _number(x.get("tolerance"))
        if q is None and tol is None:
            return None
        return {"source_kind": q, "tolerance": tol if tol is not None else SOURCES.get(q)}
    return None


def to_room(d, back=None, file=None, now=None):
    """Room (room.py) from the survey data. back: wall that becomes wall 1
    (index in the aligned file, None = as in the file).
    -> (room, report). ValueError if it doesn't work."""
    d = from_app(d)
    error, notes = check(d)
    if error:
        raise ValueError(" ".join(error))
    a, reversed_ = aligned(d)
    h = back_from_file(a) if back is None else int(back)
    a = rotate(a, h)
    room = a["room"]
    pts = _points(a)
    n = len(pts)
    # corner 1 to (0, 0), back wall along +x
    x0, y0 = pts[0]
    w = math.atan2(pts[1][1] - y0, pts[1][0] - x0)
    c, s = math.cos(-w), math.sin(-w)
    pts = [((x - x0) * c - (y - y0) * s, (x - x0) * s + (y - y0) * c) for x, y in pts]
    r = R.from_corners(R.new(), pts)
    r["origin"], r["rotation"] = [0.0, 0.0], 0.0
    height = _number(room.get("ceiling_height"))
    if height is not None:
        r["ceiling_height"] = height
    r["clearance"] = 0.0

    left_out = []
    slopes = {}
    for k, sch in (room.get("slopes") or {}).items():
        if not isinstance(sch, dict) or not (0 <= int(k) < n):
            continue
        values = {f: _number(sch.get(f)) for f in R.SLOPE_STANDARD}
        if any(v is None for v in values.values()) or values["distance"] <= 0:
            left_out.append(_tr("Slope at wall {0}: data missing.").format(int(k) + 1))
            continue
        slopes[str(int(k))] = values
    r["slopes"] = slopes
    # open walls (D538): no slope there
    r["open"] = _is_open_list(room.get("open"), n)
    for j in r["open"]:
        r["slopes"].pop(str(j), None)

    parts = {}
    n_parts = 0
    for k, list_ in (room.get("wall_items") or {}).items():
        j = int(k)
        for t in list_ or []:
            if not isinstance(t, dict):
                continue
            kind = t.get("kind")
            if kind not in W.KINDS:
                left_out.append(_tr("Unknown item '{0}' on wall {1}.").format(kind, j + 1))
                continue
            if not (0 <= j < n):
                left_out.append(_tr("{0} on wall {1}: this wall does not exist.").format(W.NAMES[kind], j + 1))
                continue
            values = {f: v for f, v in t.items() if f != "kind"}
            new = W.new(kind, **values)
            for f, v0 in W.STANDARD[kind].items():
                if isinstance(v0, float):
                    x = _number(new.get(f))
                    new[f] = x if x is not None else v0
                elif isinstance(v0, int) and not isinstance(v0, bool):
                    x = _number(new.get(f))
                    new[f] = int(round(x)) if x is not None else v0
                elif f in SELECTION and new.get(f) not in SELECTION[f]:
                    new[f] = v0
            m = new.get("size")
            if m is not None:
                # measured sides (D521): only [key, number] pairs
                clean = {}
                for axis, list_ in (m.items() if isinstance(m, dict) else []):
                    pairs = [[p[0], _number(p[1])] + ([0] if len(p) == 3 and not p[2] else [])
                             for p in (list_ or []) if isinstance(p, (list, tuple)) and len(p) in (2, 3)
                             and isinstance(p[0], str) and _number(p[1]) is not None]
                    if axis in ("x", "z") and pairs:
                        clean[axis] = pairs
                if clean:
                    new["size"] = clean
                else:
                    new.pop("size")
            if new.get("distance2") is not None:
                x = _number(new["distance2"])
                if x is None:
                    new.pop("distance2")
                else:
                    new["distance2"] = x
            if j in r["open"] and kind not in W.ALSO_IS_OPEN:
                left_out.append(_tr("{0} on wall {1}: the wall is open.").format(W.NAMES[kind], j + 1))
                continue
            parts.setdefault(str(j), []).append(new)
            n_parts += 1
    r["wall_items"] = parts
    # measured sides (D521): helper values from them
    r = W.match(r)

    error_r = R.error(r)
    if error_r:
        raise ValueError(error_r)

    # origin and everything unknown (spec 7/8)
    known_top = {"format", "version", "app", "created", "project", "unit_name", "room",
                    "measurements", "photos"}
    known_room = {"corners", "ceiling_height", "slopes", "wall_items", "back"}
    corners_q = [_source(e) for e in room["corners"]]
    height_q = _source(room.get("ceiling_height"))
    slopes_q = {k: _source(v) for k, v in (room.get("slopes") or {}).items()
                   if isinstance(v, dict) and _source(v)}
    r["survey"] = {
        "version": a.get("version"),
        "app": a.get("app"),
        "created": a.get("created"),
        "project": a.get("project"),
        "file": os.path.basename(file) if file else None,
        "imported": now or datetime.datetime.now().isoformat(timespec="seconds"),
        "flipped": reversed_,
        "corners": corners_q,
        "ceiling_height": height_q,
        "slopes": slopes_q,
        "measurements": a.get("measurements") or [],
        "photos": a.get("photos") or [],
        "extra": {k: v for k, v in a.items() if k not in known_top},
        "extra_room": {k: v for k, v in room.items() if k not in known_room},
    }

    unchecked = sum(1 for q in corners_q if q and q.get("source_kind") in UNCHECKED)
    unchecked += 1 if height_q and height_q.get("source_kind") in UNCHECKED else 0
    unchecked += sum(1 for q in slopes_q.values() if q.get("source_kind") in UNCHECKED)
    unchecked += sum(1 for ts in parts.values() for t in ts if t.get("source_kind") in UNCHECKED)
    report = {"walls": n, "parts": n_parts, "slopes": len(slopes),
               "unchecked": unchecked, "left_out": left_out,
               "notes": notes, "flipped": reversed_,
               "photos": len(a.get("photos") or [])}
    return r, report


def report_text(b, tr=None):
    """Report text in the UI language (tr is not needed any more)."""
    rows = [_tr("Room taken over: {0} walls, {1} items, {2} slopes.").format(
        b["walls"], b["parts"], b["slopes"])]
    if b.get("unchecked"):
        rows.append(_tr("{0} measurements are unchecked (AR or estimated).").format(b["unchecked"]))
    if b.get("photos"):
        rows.append(_tr("{0} photos go into the folder aufmass_fotos.").format(b["photos"]))
    if b.get("flipped"):
        rows.append(_tr("The corners ran counter-clockwise. They were turned round."))
    for t in b.get("left_out") or []:
        rows.append(_tr("Left out: {0}").format(t))
    rows += list(b.get("notes") or [])
    return "\n".join(rows)


def photos_save(photos, folder):
    """Write the photos from the ZIP into the folder (sub folders become flat,
    only the file name). -> count."""
    if not photos:
        return 0
    os.makedirs(folder, exist_ok=True)
    n = 0
    for name, data in photos.items():
        target = os.path.join(folder, os.path.basename(name))
        if not os.path.basename(name):
            continue
        with open(target, "wb") as f:
            f.write(data)
        n += 1
    return n


if __name__ == "__main__":
    with open(CATALOG_FILE, "w", encoding="utf-8") as f:
        f.write(catalog_json())
    print(CATALOG_FILE)
