"""
catalog.py - material catalogs: which decor exists on which board type, in
which thickness and sheet size (plan material-katalog.md C1-C10, user
2026-12-22).

Catalog files (JSON), one per maker or dealer:

  {"version": 1, "name": "Maker", "kind": "maker" | "dealer",
   "source": "where it comes from", "date": "2026-12-22",
   "decors":   [{decor, structure, name, grain}],          known decors
   "articles": [{decor, structure, name, type, d, l, b, grain, widths,
                 article, price}],                        what can be bought
   "mapping":  {...}}                                     the import's columns

  decor      the maker's number ("H1145") or a name ("Eiche")
  structure  "ST10" or ""
  type       a board kind of materials.kinds (chipboard, mdf, plywood,
             blockboard, solid_wood) or hpl, compact, worktop, edge
  d          thickness in mm; l, b sheet size (l >= b) or 0 when unknown
  widths     edge band widths (type edge)
  grain      True / False / None

Places: shipped with the add-on in catalogs/ (C2: facts only, no
pictures), own and dealer lists in <FreeCAD user folder>/SchrankDesigner/
catalogs/. Which are shown and in which order: settings catalog.order /
catalog.off (C4, C10: the higher list wins on sizes; a product is there
when any shown list has it).

A catalog only warns, it never blocks (C6: dealers differ). Without
articles for a decor (only "decors") nothing is said about availability.

Pure apart from the folders (storage.py) and the switch; no FreeCAD/Qt.
"""

import json
import os
import re

VERSION = 1
TYPES = ("chipboard", "mdf", "plywood", "blockboard", "solid_wood", "hpl", "compact", "worktop", "edge")

_NUMBER = re.compile(r"\b([A-Za-z]{1,2}\d{3,5})\b")
_STRUCTURE = re.compile(r"\b((?:ST|st|SM|sm|PG|pg|PM|pm|PT|pt)\s?\d{1,3}|PA|MAT|HG)\b")

_cache = {"stamp": None, "lists": []}


# ── places ─────────────────────────────────────────────────────────────────

def shipped_folder():
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "catalogs")


def user_folder():
    import storage
    return os.path.join(storage.root(), "catalogs")


def enabled():
    """The catalog feature switch (off: no catalog anywhere)."""
    try:
        import feature_switches
        return bool(feature_switches.at("catalog"))
    except Exception:
        return False


def _files():
    out = []
    for folder, shipped in ((shipped_folder(), True), (_user_folder_safe(), False)):
        if not folder or not os.path.isdir(folder):
            continue
        for n in sorted(os.listdir(folder)):
            if n.lower().endswith(".json"):
                out.append((os.path.join(folder, n), shipped))
    return out


def _user_folder_safe():
    try:
        return user_folder()
    except Exception:
        return ""


# ── reading ────────────────────────────────────────────────────────────────

def _number(v, default=0.0):
    try:
        return round(float(str(v).replace(",", ".")), 2)
    except (TypeError, ValueError):
        return default


def split_decor(text):
    """"H1145 ST10 Bardolino Eiche" -> ("h1145", "st10"); a text without a
    number -> (the text in small letters, "")."""
    t = str(text or "").strip()
    m = _NUMBER.search(t)
    s = _STRUCTURE.search(t)
    structure = s.group(1).replace(" ", "").lower() if s else ""
    if m and not (s and m.group(1).lower() == structure):
        return m.group(1).lower(), structure
    rest = t.lower()
    if s:
        rest = rest.replace(s.group(1).lower(), "").strip()
    return rest, structure


def article(a):
    """An article with every field (l >= b)."""
    l, b = _number(a.get("l")), _number(a.get("b"))
    g = a.get("grain")
    widths = a.get("widths") or []
    if not isinstance(widths, list):
        widths = [widths]
    return {"decor": str(a.get("decor") or "").strip(), "structure": str(a.get("structure") or "").strip(),
            "name": str(a.get("name") or "").strip(), "type": str(a.get("type") or "").strip().lower(),
            "d": _number(a.get("d")), "l": max(l, b), "b": min(l, b),
            "grain": g if isinstance(g, bool) else None,
            "widths": [w for w in (_number(x) for x in widths) if w > 0],
            "article": str(a.get("article") or "").strip(), "price": a.get("price")}


def decor_entry(d):
    g = d.get("grain")
    return {"decor": str(d.get("decor") or "").strip(), "structure": str(d.get("structure") or "").strip(),
            "name": str(d.get("name") or "").strip(), "grain": g if isinstance(g, bool) else None}


def load_file(path, shipped=False):
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, dict):
        raise ValueError("no catalog")
    cid = ("shipped:" if shipped else "own:") + os.path.splitext(os.path.basename(path))[0]
    return {"id": cid, "file": path, "shipped": shipped,
            "name": str(data.get("name") or os.path.splitext(os.path.basename(path))[0]),
            "kind": "dealer" if data.get("kind") == "dealer" else "maker",
            "source": str(data.get("source") or ""), "date": str(data.get("date") or ""),
            "decors": [decor_entry(d) for d in data.get("decors") or [] if isinstance(d, dict)],
            "articles": [article(a) for a in data.get("articles") or [] if isinstance(a, dict)],
            "mapping": data.get("mapping") if isinstance(data.get("mapping"), dict) else {}}


def all_lists():
    """Every catalog file (shipped and own), read once until a file changes."""
    files = _files()
    stamp = tuple((p, os.stat(p).st_mtime_ns) for p, _s in files)
    if stamp != _cache["stamp"]:
        lists = []
        for p, shipped in files:
            try:
                lists.append(load_file(p, shipped))
            except (OSError, ValueError):
                continue
        _cache.update(stamp=stamp, lists=lists)
    return _cache["lists"]


def ordered(lists, order=(), off=()):
    """The lists in the user's order (catalog.order: ids), the rest after it
    (dealers before makers, then by name); off ones left out."""
    order = [str(x) for x in order or []]
    off = {str(x) for x in off or []}
    rank = {cid: i for i, cid in enumerate(order)}
    rest = sorted((c for c in lists if c["id"] not in rank),
                  key=lambda c: (c["kind"] != "dealer", c["name"].lower()))
    first = sorted((c for c in lists if c["id"] in rank), key=lambda c: rank[c["id"]])
    return [c for c in first + rest if c["id"] not in off]


def shown(get=None):
    """The shown lists in order ([] with the switch off)."""
    if not enabled():
        return []
    if get is None:
        import settings as ES
        get = ES.get
    return ordered(all_lists(), get("catalog.order") or [], get("catalog.off") or [])


# ── questions (pure: lists given) ──────────────────────────────────────────

def _match(entry, number, structure):
    n, s = split_decor(entry["decor"] + " " + entry["structure"])
    return n == number and (not structure or not s or s == structure)


def articles_for(lists, decor, type_=None):
    """[(list, article)] for this decor (and type), lists in order."""
    number, structure = split_decor(decor)
    if not number:
        return []
    return [(c, a) for c in lists for a in c["articles"]
            if (type_ is None or a["type"] == type_) and _match(a, number, structure)]


def known(lists, decor):
    """Is the decor in any shown list (as article or as decor)?"""
    number, structure = split_decor(decor)
    if not number:
        return False
    return any(_match(e, number, structure) for c in lists for e in c["decors"] + c["articles"])


def check(lists, kind, decor, d):
    """Board kind + decor + thickness against the catalogs (C6).
    -> {"state": "ok" | "unknown" | "no_type" | "no_thickness" | "free",
        "types": [...], "thicknesses": [...], "source": list name}
    free: decor in no list; unknown: known decor but no articles (nothing to
    say); no_type: there are articles, not on this kind; no_thickness: on
    this kind, not in this thickness."""
    decor = str(decor or "").strip()
    if not decor:
        return {"state": "unknown", "types": [], "thicknesses": [], "source": ""}
    found = [(c, a) for c, a in articles_for(lists, decor) if a["type"] != "edge"]
    if not found:
        return {"state": "unknown" if known(lists, decor) else "free", "types": [], "thicknesses": [],
                "source": ""}
    types = sorted({a["type"] for _c, a in found})
    same = [(c, a) for c, a in found if a["type"] == str(kind or "").strip().lower()]
    if not same:
        return {"state": "no_type", "types": types, "thicknesses": [], "source": found[0][0]["name"]}
    thick = sorted({a["d"] for _c, a in same if a["d"] > 0})
    hit = [(c, a) for c, a in same if abs(a["d"] - _number(d)) < 0.05]
    if thick and not hit:
        return {"state": "no_thickness", "types": types, "thicknesses": thick, "source": same[0][0]["name"]}
    return {"state": "ok", "types": types, "thicknesses": thick, "source": (hit or same)[0][0]["name"]}


def sheet_size(lists, kind, decor, d):
    """(l, b) of the first list (in order) that sells this board, else None
    (C7, C10). The biggest size of that list when it has several."""
    for c in lists:
        sizes = [(a["l"], a["b"]) for cc, a in articles_for([c], decor, str(kind or "").strip().lower())
                 if a["l"] > 0 and a["b"] > 0 and abs(a["d"] - _number(d)) < 0.05]
        if sizes:
            return max(sizes, key=lambda s: s[0] * s[1])
    return None


def sheet_sizes(lists, kind, decor, d):
    """Every sheet size the shown lists offer for this board, smallest
    first [(l, b)]."""
    out = set()
    for c in lists:
        for _cc, a in articles_for([c], decor, str(kind or "").strip().lower()):
            if a["l"] > 0 and a["b"] > 0 and abs(a["d"] - _number(d)) < 0.05:
                out.add((a["l"], a["b"]))
    return sorted(out, key=lambda s: (s[0] * s[1], s[0]))


def grain(lists, kind, decor):
    """Has the board a grain by the catalog? True / False / None (C8)."""
    for c, a in articles_for(lists, decor, str(kind or "").strip().lower() or None):
        if a["grain"] is not None:
            return a["grain"]
    number, structure = split_decor(decor)
    if not number:
        return None
    for c in lists:
        for e in c["decors"]:
            if e["grain"] is not None and _match(e, number, structure):
                return e["grain"]
    return None


def edge_check(lists, decor, thickness):
    """The matching edge band (C9): {"state": "ok" | "no_thickness" |
    "none" | "unknown", "thicknesses": [...]}. unknown: the lists have no
    edge articles at all for this decor's maker (nothing to say)."""
    edges = [a for _c, a in articles_for(lists, decor, "edge")]
    if not edges:
        any_edges = any(a["type"] == "edge" for c in lists for a in c["articles"])
        return {"state": "none" if any_edges and known(lists, decor) else "unknown", "thicknesses": []}
    thick = sorted({a["d"] for a in edges if a["d"] > 0})
    if thick and not any(abs(t - _number(thickness)) < 0.05 for t in thick):
        return {"state": "no_thickness", "thicknesses": thick}
    return {"state": "ok", "thicknesses": thick}


def suggestions(lists):
    """Decor texts for the decor field (C5): "H1145 ST10 Bardolino Eiche"."""
    seen, out = set(), []
    for c in lists:
        for e in c["decors"] + [a for a in c["articles"] if a["type"] != "edge"]:
            t = " ".join(x for x in (e["decor"], e["structure"], e["name"]) if x)
            k = split_decor(t)
            if t and k not in seen:
                seen.add(k)
                out.append(t)
    return out


# ── writing an own list ────────────────────────────────────────────────────

def file_name(name):
    base = re.sub(r"[^A-Za-z0-9_-]+", "_", str(name or "").strip()).strip("_").lower() or "catalog"
    return base + ".json"


def save_own(name, kind, articles, decors=(), source="", mapping=None, folder=None):
    """Write an own catalog (import). -> path."""
    import datetime
    folder = folder or user_folder()
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, file_name(name))
    data = {"version": VERSION, "name": str(name), "kind": "dealer" if kind == "dealer" else "maker",
            "source": str(source), "date": datetime.date.today().isoformat(),
            "decors": [decor_entry(d) for d in decors], "articles": [article(a) for a in articles],
            "mapping": mapping or {}}
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)
    _cache["stamp"] = None
    return path
