"""
part_material.py - board material per part: kind (MDF, chipboard, ...) and
decor (free text, e.g. "U999 ST2"), in layers (round Y step 2,
D149/D151/D179-D181, user 2026-11-12):

  part (cabinet property PartMaterials, per part_id)
  -> cabinet (cabinet property CabinetMaterials, per category)
  -> file (project.get) -> global (settings.json)
     materials.<category>.kind / .decor

A level applies as soon as kind OR decor is set (kind and decor belong
together, a decor without a matching kind would mislead). No effect on
geometry or colour; the build stamps the result into the build list
(material, material_kind, decor), BOM, label and part sheet read it there.

Pure data layer - no FreeCAD/Qt. `resolver(path) -> value` comes from the
caller (usually `lambda p: project.get(doc, p, "")`).
"""

import json

import part_groups
import part_names
import i18n

_tr = i18n.translator("part_material")


# built-in material kinds: id (stored) -> display name (translated). Own
# kinds the user adds in the settings are stored as typed and shown as is
# (D2 a, user 2026-12-03).
KIND_NAMES = {"mdf": _tr("MDF"), "chipboard": _tr("Chipboard"),
              "plywood": _tr("Plywood"), "blockboard": _tr("Blockboard"),
              "solid_wood": _tr("Solid wood")}


# fillers, plinth, outer sides: the material of the fronts or of the cabinet
# (D107 a, D109 b, user 2026-12-07)
LIKE_FRONTS = "like_fronts"
LIKE_CABINET = "like_cabinet"
# categories that offer these two choices
FOLLOWS = ("fillers", "plinth", "cover_panels")


def kind_name(kind):
    """Display name of a material kind id; an own kind comes back as is."""
    if kind == LIKE_FRONTS:
        return _tr("like fronts")
    if kind == LIKE_CABINET:
        return _tr("like cabinet")
    return KIND_NAMES.get(kind, kind or "")


# without a default: the finger-jointed drawer frame is solid wood (user
# 2026-11-15, D255: the bottom stays a board)


# material per category of a cabinet (MaterialKorpus): (key, label)
CATEGORIES = (("cabinet", _tr("Cabinet")), ("back_panels", _tr("Back panel")),
              ("fronts", _tr("Fronts")), ("fillers", _tr("Fillers")),
              ("plinth", _tr("Plinth")), ("cover_panels", _tr("Outer sides")),
              ("drawers", _tr("Drawers")), ("drawer_bottom", _tr("Drawer bottom")))
# parts with their own material row on their page (MaterialTeile):
# (part id, its group key)
PARTS = (("side_left", "side"), ("side_right", "side"),
         ("top", "bottom_top"), ("bottom", "bottom_top"),
         ("worktop", "worktop"))


def from_text(text):
    """CabinetMaterials / PartMaterials text -> {key: {kind, decor}}."""
    d = _json(text)
    return d if isinstance(d, dict) else {}


def _as_text(values, key):
    """{key: {kind, decor}} -> text as the editor always wrote it: keys in
    order, only entries with kind or decor, empty without any."""
    out = {}
    for k in key:
        e = values.get(k)
        if not isinstance(e, dict):
            continue
        a, d = str(e.get("kind") or "").strip(), str(e.get("decor") or "").strip()
        if a or d:
            out[k] = {"kind": a, "decor": d}
    return json.dumps(out, ensure_ascii=False) if out else ""


def cabinet_as_text(values):
    return _as_text(values, [k for k, _t in CATEGORIES])


def parts_as_text(values):
    return _as_text(values, [k for k, _t in PARTS])


def kinds(resolver):
    """List of material kinds from materials.kinds (a list, kept in the settings
    with + / -, D179)."""
    try:
        list_ = resolver("materials.kinds")
    except Exception:
        list_ = None
    if not isinstance(list_, list):
        return []
    return [str(a).strip() for a in list_ if str(a).strip()]


def decors(build_lists, more=(), egger=False):
    """Suggestions for the decor field (D184): all decors already in use,
    sorted, without doubles (case doesn't matter).
    build_lists: build list JSON texts (the build stamps "decor" per part),
    more: single texts (e.g. the defaults in the settings),
    egger: then the Egger numbers (decor_color.suggestions, D426)."""
    seen = {}
    for raw in build_lists:
        try:
            parts = json.loads(raw or "[]")
        except Exception:
            continue
        for p in parts if isinstance(parts, list) else []:
            d = p.get("decor") if isinstance(p, dict) else None
            if isinstance(d, str) and d.strip():
                seen.setdefault(d.strip().lower(), d.strip())
    for d in more:
        if isinstance(d, str) and d.strip():
            seen.setdefault(d.strip().lower(), d.strip())
    out = sorted(seen.values(), key=str.lower)
    if egger:
        import decor_color
        out += [d for d in decor_color.suggestions() if d.lower() not in seen]
    return out


def category(key):
    """Group key (part_groups.normalized) -> material category ("cabinet",
    "back_panels", "fronts", "fillers", "drawers", "drawer_bottom") or None."""
    path = part_groups.material_path(key)
    return path.split(".", 1)[1] if path else None


def _json(text):
    if isinstance(text, dict):
        return text
    try:
        d = json.loads(text or "{}")
    except Exception:
        return {}
    return d if isinstance(d, dict) else {}


def _pair(entry):
    if not isinstance(entry, dict):
        return None
    kind = str(entry.get("kind") or "").strip()
    decor = str(entry.get("decor") or "").strip()
    return {"kind": kind, "decor": decor} if (kind or decor) else None


def resolve(key, part_id, resolver, cabinet_json="", parts_json="", own=None):
    """See _resolve; "like the fronts" (fillers, D107 a) takes what the
    fronts of this cabinet have, at the level it was chosen on."""
    m = _resolve(key, part_id, resolver, cabinet_json, parts_json, own)
    if m.get("kind") in (LIKE_FRONTS, LIKE_CABINET):
        f = _resolve("door" if m["kind"] == LIKE_FRONTS else "side", None, resolver, cabinet_json)
        return dict(f, level=m["level"])
    return m


def _resolve(key, part_id, resolver, cabinet_json="", parts_json="", own=None):
    """{"kind", "decor", "level"} for a part, level in
    {"part", "cabinet", "default", ""}; empty without a category.
    own: material on the part itself (front in a compartment, shelf, divider
    in the interior tree), wins over PartMaterials."""
    cat = category(key)
    if not cat:
        return {"kind": "", "decor": "", "level": ""}
    p = _pair(own)
    if p:
        return dict(p, level="part")
    if part_id and part_id != "back_panel":
        # the back panel has one value with the cabinet (D110, user
        # 2026-12-07: one back panel per cabinet, two levels were strange)
        parts = _json(parts_json)
        pid = str(part_id)
        ids = [pid]
        # a worktop end panel (Wange) has the worktop's material (user 2026-12-02)
        if pid.startswith("end_panel_"):
            ids.append("worktop")
        # the piece under a roof slope ("top_slope") has the material the
        # part page set on its part ("top"), user 2026-12-07
        if pid.endswith(part_names.SLOPE):
            ids.append(pid[:-len(part_names.SLOPE)])
        for t in ids:
            p = _pair(parts.get(t))
            if p:
                return dict(p, level="part")
    p = _pair(_json(cabinet_json).get(cat))
    if p:
        return dict(p, level="cabinet")

    def value(field):
        try:
            v = resolver(f"materials.{cat}.{field}")
        except Exception:
            v = ""
        return v if isinstance(v, str) else ""
    p = _pair({"kind": value("kind"), "decor": value("decor")})
    if p:
        return dict(p, level="default")
    return {"kind": "", "decor": "", "level": ""}


def text(m):
    """Display/export text: "Chipboard U999 ST2"."""
    return " ".join(x for x in (kind_name(m.get("kind", "")), m.get("decor", "")) if x)


def stamp(parts, resolver, cabinet_json="", parts_json=""):
    """Writes material_kind, decor and material (text) into every part dict with
    a category. Also sets empty values, so a removed default doesn't stay.
    `parts` is changed in place and returned."""
    for p in parts:
        if not isinstance(p, dict):
            continue
        key = part_groups.normalized(p)
        own = p.pop("material_own", None)
        if not category(key):
            continue
        m = resolve(key, p.get("part_id"), resolver, cabinet_json, parts_json, own)
        p["material_kind"] = m["kind"]
        p["decor"] = m["decor"]
        p["material"] = text(m)
    return parts
