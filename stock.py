"""
stock.py - leftover boards in stock (user 2026-12-21, plan zuschnitt-r3.md
S1-S7).

One file: <FreeCAD user folder>/SchrankDesigner/stock.json, or the file
chosen in Settings > Cut list > Stock (K7, user 2026-12-22: e.g. in a
synced cloud folder, then several PCs share it; it is read again
before every change). Full boards are not counted (1a: you can always buy
more, their size is in Settings > Cut list); the stock holds the leftovers
and, with "edge band in stock" on, the edge band in meters (K1-K6):

  {"version": 1,
   "sheets": [{id, kind, decor, d, l, b, grain_along_l, count, place, note,
               added, source}],
   "bands": [{id, kind, thickness, decor, meters, place, note}],
   "journal": [{date, text, before, used}]}

  kind, decor   material kind id and decor as the cabinets have them
  d             thickness in mm
  l, b          usable size, l >= b
  grain_along_l True: the grain runs along l; False: along b; None: the
                board has no grain
  source        where it comes from (file and sheet of a cutting plan)
  bands         one entry per edge band kind, thickness and decor (K1), its
                meters (K2, no single rolls); below 0 = missing (K5)
  used          what a cut board took (for a later yearly overview): board,
                material, leftover or full, rests, band meters (K6: also
                bands that are not in stock)

Every change goes through commit(): the journal keeps what was there before,
undo() brings the last state back.

Pure data layer - no FreeCAD/Qt (the path comes from storage.py).
"""

import datetime
import json
import os
import uuid

VERSION = 1
_KEEP = 20                  # journal entries with a "before" state


def default_path():
    import storage
    return os.path.join(storage.root(), "stock.json")


def path():
    """The stock file: the one chosen in the settings, else the default."""
    try:
        import settings as ES
        own = str(ES.get("cutting.stock.file") or "").strip()
    except Exception:
        own = ""
    return os.path.expanduser(own) if own else default_path()


def empty():
    return {"version": VERSION, "sheets": [], "bands": [], "journal": []}


def load(file=None):
    file = file or path()
    try:
        with open(file, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return empty()
    if not isinstance(data, dict):
        return empty()
    data.setdefault("version", VERSION)
    data["sheets"] = [normalized(s) for s in data.get("sheets") or [] if isinstance(s, dict)]
    data["bands"] = [band_normalized(b) for b in data.get("bands") or [] if isinstance(b, dict)]
    data["journal"] = [j for j in data.get("journal") or [] if isinstance(j, dict)]
    return data


def save(data, file=None):
    file = file or path()
    folder = os.path.dirname(file)
    if folder:
        os.makedirs(folder, exist_ok=True)
    tmp = file + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(tmp, file)


def _number(v, default=0.0):
    try:
        return round(float(v), 1)
    except (TypeError, ValueError):
        return default


def normalized(s):
    """A sheet with every field, l >= b (the grain turns with it)."""
    l, b = _number(s.get("l")), _number(s.get("b"))
    g = s.get("grain_along_l")
    g = g if isinstance(g, bool) else None
    if b > l:
        l, b = b, l
        g = (not g) if g is not None else None
    try:
        count = max(0, int(s.get("count", 1)))
    except (TypeError, ValueError):
        count = 1
    return {"id": str(s.get("id") or uuid.uuid4().hex[:8]),
            "kind": str(s.get("kind") or "").strip(), "decor": str(s.get("decor") or "").strip(),
            "d": _number(s.get("d")), "l": l, "b": b, "grain_along_l": g, "count": count,
            "place": str(s.get("place") or ""), "note": str(s.get("note") or ""),
            "added": str(s.get("added") or datetime.date.today().isoformat()),
            "source": str(s.get("source") or "")}


def _meters(v):
    try:
        return round(float(v), 2)
    except (TypeError, ValueError):
        return 0.0


def band_normalized(b):
    """An edge band entry with every field; meters may be below 0 (K5)."""
    return {"id": str(b.get("id") or uuid.uuid4().hex[:8]),
            "kind": str(b.get("kind") or "").strip(), "thickness": _number(b.get("thickness")),
            "decor": str(b.get("decor") or "").strip(), "meters": _meters(b.get("meters")),
            "place": str(b.get("place") or ""), "note": str(b.get("note") or "")}


def band_key(b):
    """(kind, thickness, decor) of an edge band (K1), like the cut list's
    band tuples."""
    if isinstance(b, (tuple, list)):
        kind, thickness, decor = (list(b) + ["", 0, ""])[:3]
    else:
        kind, thickness, decor = b.get("kind"), b.get("thickness"), b.get("decor")
    return (str(kind or "").strip().lower(), round(_number(thickness), 1), str(decor or "").strip().lower())


def band_by_key(data, k):
    k = band_key(k)
    return next((b for b in data.get("bands") or [] if band_key(b) == k), None)


def key(s):
    """What a cut list section must match: (kind, decor, thickness)."""
    return (str(s.get("kind") or "").strip().lower(), str(s.get("decor") or "").strip().lower(),
            round(_number(s.get("d")), 1))


def matching(data, section_key):
    """Leftovers of this material, kind, decor and thickness, with count > 0,
    as cutting_plan.plan_sheets wants them."""
    return [{"id": s["id"], "l": s["l"], "b": s["b"], "count": s["count"],
             "grain_along_l": s["grain_along_l"]}
            for s in data.get("sheets") or [] if s["count"] > 0 and key(s) == tuple(section_key)]


def by_id(data, sid):
    return next((s for s in data.get("sheets") or [] if s["id"] == sid), None)


def commit(data, text, change=None, bands=None, used=None):
    """change(sheets) edits a copy of the sheet list, bands(bands) a copy of
    the edge band list; the old state goes into the journal (used: what a cut
    board took). -> new data (not saved)."""
    before = {"sheets": json.loads(json.dumps(data.get("sheets") or [])),
              "bands": json.loads(json.dumps(data.get("bands") or []))}
    sheets = json.loads(json.dumps(before["sheets"]))
    band_list = json.loads(json.dumps(before["bands"]))
    if change:
        change(sheets)
    if bands:
        bands(band_list)
    sheets = [normalized(s) for s in sheets if normalized(s)["count"] > 0]
    entry = {"date": datetime.datetime.now().isoformat(timespec="seconds"), "text": str(text), "before": before}
    if used:
        entry["used"] = used
    journal = list(data.get("journal") or []) + [entry]
    # only the last ones keep their state (the file stays small)
    for j in journal[:-_KEEP]:
        j.pop("before", None)
    return dict(data, sheets=sheets, bands=[band_normalized(b) for b in band_list], journal=journal)


def can_undo(data):
    j = data.get("journal") or []
    return bool(j) and "before" in j[-1]


def undo(data):
    """The state before the last change; that journal entry goes."""
    if not can_undo(data):
        return data
    journal = list(data["journal"])
    last = journal.pop()
    before = last["before"]
    if isinstance(before, list):            # sheets only (first files of 2026-12-21)
        before = {"sheets": before, "bands": data.get("bands") or []}
    return dict(data, sheets=[normalized(s) for s in before.get("sheets") or []],
                bands=[band_normalized(b) for b in before.get("bands") or []], journal=journal)


def last_text(data):
    j = data.get("journal") or []
    return j[-1]["text"] if j else ""


def cut_sheet(data, text, used_id=None, new=(), band_use=None, used=None):
    """A sheet of a plan is cut (S5, 3b): the used leftover (used_id) goes out
    once, the new rests come in (sheet dicts, count each). band_use
    {(kind, thickness, decor): meters} comes off the edge band in stock (K4;
    a band not in stock stays out, K6; below 0 is allowed, K5). used: the
    journal note for the yearly overview. -> new data."""
    def change(sheets):
        if used_id:
            s = next((x for x in sheets if x["id"] == used_id), None)
            if s is not None:
                s["count"] = int(s["count"]) - 1
        for n in new:
            sheets.append(normalized(dict(n, id=None)))

    def bands(band_list):
        for k, m in (band_use or {}).items():
            b = next((x for x in band_list if band_key(x) == band_key(k)), None)
            if b is not None:
                b["meters"] = round(float(b["meters"]) - float(m), 2)
    return commit(data, text, change, bands if band_use else None, used)
