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
              "solid_wood": _tr("Solid wood"), "hdf": _tr("HDF"), "osb": _tr("OSB")}


# ── Plattenart (user 2026-12-24, plan material-katalog.md "Plattenart round")
# What a board is decides which fields it has: a decor board (decor first,
# the catalog's carrier), HPL or veneer on a carrier (Belag, layers.py), a
# raw board (no decor) or solid wood (a wood, no carrier, no edges).
BOARDS = ("decor", "hpl", "veneer", "raw", "solid")
BOARD_NAMES = {"decor": _tr("Decor board"), "hpl": _tr("HPL on a carrier"),
               "veneer": _tr("Veneer on a carrier"), "raw": _tr("Raw board"), "solid": _tr("Solid wood")}
# carriers (raw: the board itself) per Plattenart; own kinds of the user are
# offered with every one
CARRIERS = {"decor": ("chipboard", "mdf", "hdf", "plywood"),
            "hpl": ("chipboard", "mdf", "plywood", "blockboard"),
            "veneer": ("chipboard", "mdf", "plywood", "blockboard"),
            "raw": ("mdf", "chipboard", "hdf", "osb", "blockboard", "plywood")}
# woods of veneer and solid wood (list + own, typed)
WOODS = (_tr("Oak"), _tr("Walnut"), _tr("Ash"), _tr("Maple"), _tr("Cherry"), _tr("Beech"))


def board_of(entry):
    """Plattenart of a material entry {board, kind, decor, layer}: the stored
    one, without it from the values (solid_wood -> solid, a Belag -> its
    type, a decor -> decor, else raw)."""
    if not isinstance(entry, dict):
        return "raw"
    b = entry.get("board")
    if b in BOARDS:
        return b
    if str(entry.get("kind") or "") == "solid_wood":
        return "solid"
    lay = entry.get("layer")
    if isinstance(lay, dict) and lay.get("type") in ("hpl", "veneer"):
        return lay["type"]
    return "decor" if str(entry.get("decor") or "").strip() else "raw"


def normalize_board(entry):
    """Only the fields its Plattenart has (no impossible mix, user
    2026-12-24): raw no decor and no Belag, solid wood kind solid_wood and
    no Belag, a decor board no Belag, HPL / veneer the Belag of that type."""
    import layers
    e = dict(entry) if isinstance(entry, dict) else {}
    b = board_of(e)
    out = {"board": b, "kind": str(e.get("kind") or ""), "decor": str(e.get("decor") or "").strip()}
    if b == "raw":
        out["decor"] = ""
    if b == "solid":
        out["kind"] = "solid_wood"
    elif out["kind"] == "solid_wood":
        out["kind"] = ""
    if b in ("hpl", "veneer"):
        lay = dict(e.get("layer") or {}) if isinstance(e.get("layer"), dict) else {}
        if lay.get("type") != b:
            lay = {"type": b}
        out["layer"] = layers.normalize(lay)
    return out


def has_decor(board):
    """A decor the edges can be like (E2): decor board, HPL."""
    return board in ("decor", "hpl")


def has_wood(board):
    """A wood the edges can be like (E3): veneer, solid wood."""
    return board in ("veneer", "solid")


def edge_like_ok(edge_kind, board):
    """Can an edge of this material be "like the board" (E2/E3)?"""
    import edge_band
    return has_wood(board) if edge_band.is_wood(edge_kind) else has_decor(board)


# fillers, plinth, outer sides: the material of the fronts or of the cabinet
# (D107 a, D109 b, user 2026-12-07)
LIKE_FRONTS = "like_fronts"
LIKE_CABINET = "like_cabinet"
# categories that offer these two choices
FOLLOWS = ("fillers", "front_fillers", "plinth", "cover_panels")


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
              ("front_fillers", _tr("Front fillers")),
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


# a row's own grain on a cabinet (Material page rows, M5): like the
# settings, vertical/horizontal on the installed part or along/across
ROW_GRAINS = ("none", "vertical", "horizontal", "along", "across")
# decor of the cabinet front edge (user 2026-12-23): "board" (like the board,
# the edge rule), "fronts" (like the fronts of this cabinet) or a decor name
EDGE_FRONT = ("board", "fronts")


def _side_entry(e):
    """One own edge of a row: {active, thickness, kind, decor}, each only
    when set (the rest comes from the level above)."""
    if not isinstance(e, dict):
        return None
    out = {}
    if "active" in e:
        out["active"] = bool(e["active"])
    if "thickness" in e:
        try:
            out["thickness"] = float(e.get("thickness") or 0.0)
        except (TypeError, ValueError):
            pass
    for k in ("kind", "decor"):
        if k in e:
            out[k] = str(e.get(k) or "")
    return out or None


def _edges_entry(edges):
    """A cabinet's own edges of a row {side: {active, thickness, kind,
    decor}} or None."""
    if not isinstance(edges, dict):
        return None
    out = {str(k): v for k, v in ((k, _side_entry(v)) for k, v in edges.items()) if v}
    return out or None


def _as_text(values, key, rows=False):
    """{key: {kind, decor[, grain][, edge]}} -> text as the editor always
    wrote it: keys in order, only entries with kind, decor, an own grain (per
    part, user 2026-12-21; per row on a cabinet, M5) or an own edge band
    (rows, M7), empty without any."""
    out = {}
    for k in key:
        e = values.get(k)
        if not isinstance(e, dict):
            continue
        a, d = str(e.get("kind") or "").strip(), str(e.get("decor") or "").strip()
        b = e.get("board") if e.get("board") in BOARDS else ""
        g = e.get("grain") if rows and e.get("grain") in ROW_GRAINS else own_grain(e)
        # a row's own edges per side (user 2026-12-24: each its own values)
        edges = _edges_entry(e.get("edges")) if rows else None
        # an own Belag (HPL / veneer, layers.py), on a row or a part
        layer = e.get("layer") if isinstance(e.get("layer"), dict) and e["layer"] else None
        if a or d or b or g or edges or layer:
            out[k] = {"kind": a, "decor": d}
            if b:
                out[k]["board"] = b
            if layer:
                out[k]["layer"] = layer
            if g:
                out[k]["grain"] = g
            if edges:
                out[k]["edges"] = edges
    return json.dumps(out, ensure_ascii=False) if out else ""


def cabinet_as_text(values):
    return _as_text(values, [k for k, _t in CATEGORIES], rows=True)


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


def decors(build_lists, more=(), catalogs=False):
    """Suggestions for the decor field (D184): all decors already in use,
    sorted, without doubles (case doesn't matter).
    build_lists: build list JSON texts (the build stamps "decor" per part),
    more: single texts (e.g. the defaults in the settings),
    catalogs: then the decors of the shown catalogs (C5, switch "catalog");
    no maker list is shipped (user 2026-12-24: only own data)."""
    seen = {}
    for raw in build_lists:
        try:
            parts = json.loads(raw or "[]")
        except Exception:
            continue
        for p in parts if isinstance(parts, list) else []:
            if not isinstance(p, dict):
                continue
            # a wood (veneer, solid wood board or edge) is no decor (user
            # 2026-12-25: "Eiche" was offered on a Dekorplatte)
            if has_wood(p.get("board")) or p.get("material_kind") in ("veneer", "solid_wood"):
                continue
            d = p.get("decor")
            if isinstance(d, str) and d.strip():
                seen.setdefault(d.strip().lower(), d.strip())
    for d in more:
        if isinstance(d, str) and d.strip():
            seen.setdefault(d.strip().lower(), d.strip())
    out = sorted(seen.values(), key=str.lower)
    if catalogs:
        import catalog
        lists = catalog.shown()
        if lists:
            out += [d for d in catalog.suggestions(lists) if d.lower() not in seen]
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
    """The board of a level, or None: a level applies as a whole (kind,
    decor, Plattenart and Belag together, user 2026-12-24) when it has a
    kind, a decor or a Plattenart."""
    if not isinstance(entry, dict):
        return None
    kind = str(entry.get("kind") or "").strip()
    decor = str(entry.get("decor") or "").strip()
    if not (kind or decor or entry.get("board") in BOARDS):
        return None
    out = {"kind": kind, "decor": decor, "board": board_of(entry)}
    lay = entry.get("layer")
    if out["board"] in ("hpl", "veneer") and isinstance(lay, dict) and lay.get("type") == out["board"]:
        out["layer"] = lay
    return out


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
        return {"kind": "", "decor": "", "board": "raw", "level": ""}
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
    try:
        lay = resolver(f"materials.{cat}.layer")
    except Exception:
        lay = None
    p = _pair({"kind": value("kind"), "decor": value("decor"), "board": value("board"),
               "layer": lay if isinstance(lay, dict) else None})
    if p:
        return dict(p, level="default")
    return {"kind": "", "decor": "", "board": "raw", "level": ""}


# ── Maserung (user 2026-12-21/22, plan zuschnitt-r3.md M4-M6) ─────────
# Two questions: has the SHEET Maserung and which way does it run (ohne /
# längs / quer to the sheet length), and which way must a PART lie on it
# (own value on the part, else the cabinet's, else the settings' row).

# own grain of a part, stored next to its kind/decor: along its l axis,
# across it, or any (may turn)
PART_GRAINS = ("along", "across", "any")

# Maserung of a sheet: none, along its length, across it (plywood 2500 x
# 1250 with the grain across, some decors)
SHEET_GRAINS = ("none", "along", "across")

# raw sheets without a decor: the start value of the sheet list (settings
# cutting.boards, third value); the user changes it there per sheet
KIND_GRAIN = {"mdf": "none", "chipboard": "none", "hdf": "none", "osb": "none", "plywood": "along",
              "blockboard": "along", "solid_wood": "along"}


def own_grain(entry):
    """The own grain of a part from its material entry, "" without."""
    g = entry.get("grain") if isinstance(entry, dict) else None
    return g if g in PART_GRAINS else ""


def own_decors(resolver):
    """Own decors of the user (settings materials.own_decors, added with
    "Eigenes Dekor…"): [{"name", "grain", "color"?}], names without doubles."""
    try:
        raw = resolver("materials.own_decors")
    except Exception:
        raw = None
    out, seen = [], set()
    for e in raw if isinstance(raw, list) else []:
        name = str((e or {}).get("name") or "").strip() if isinstance(e, dict) else ""
        if not name or name.lower() in seen:
            continue
        seen.add(name.lower())
        g = e.get("grain")
        d = {"name": name, "grain": g if g in SHEET_GRAINS else "none"}
        import decor_color
        if decor_color.valid(e.get("color")):
            d["color"] = e["color"]         # colour in 3D (user 2026-12-24)
        out.append(d)
    return out


def sheets(resolver):
    """What decides a sheet's Maserung, as plain data (parts_list and the
    cutting plan are pure): {"decors": {name lower: grain}, "boards":
    cutting.boards}."""
    try:
        boards = resolver("cutting.boards")
    except Exception:
        boards = None
    return {"decors": {d["name"].lower(): d["grain"] for d in own_decors(resolver)},
            "boards": boards if isinstance(boards, dict) else {}}


def kind_grain(kind, boards=None):
    """Maserung of a raw sheet of this kind: the sheet list (cutting.boards
    {kind: [L, B, grain]}), else the start value; an unknown kind "along"
    (then the directions decide, nothing is switched off unseen)."""
    kind = str(kind or "").strip().lower()
    w = (boards or {}).get(kind) if isinstance(boards, dict) else None
    if isinstance(w, (list, tuple)) and len(w) > 2 and w[2] in SHEET_GRAINS:
        return w[2]
    return KIND_GRAIN.get(kind, "along")


def sheet_grain(kind, decor, sheets_=None, lists=None):
    """Maserung of the sheet a part comes from (M4): an own decor as the user
    added it, then the catalog (C8); a decor nobody knows "along" (user
    2026-12-24: no maker letter rule, the user sets the Maserung per own
    decor); a raw sheet (no decor) from the sheet list.
    lists: the shown catalogs (None: catalog.shown()).
    -> "none" / "along" / "across"."""
    sheets_ = sheets_ or {}
    decor = str(decor or "").strip()
    if decor:
        own = (sheets_.get("decors") or {}).get(decor.lower())
        if own in SHEET_GRAINS:
            return own
        try:
            import catalog
            g = catalog.grain(catalog.shown() if lists is None else lists, kind, decor)
        except Exception:
            g = None
        if g is not None:
            return "along" if g else "none"
        return "along"
    return kind_grain(kind, sheets_.get("boards"))


def board_grain(kind, decor, sheets_=None, lists=None):
    """Has the sheet Maserung? True / False."""
    return sheet_grain(kind, decor, sheets_, lists) != "none"


def board_has_grain(board, kind, decor, sheets_=None, lists=None):
    """Has the board Maserung, by its Plattenart (user 2026-12-24): veneer
    and solid wood always, else the sheet (board_grain)."""
    return has_wood(board) or board_grain(kind, decor, sheets_, lists)


def text(m):
    """Display/export text: "Chipboard U999 ST2"."""
    return " ".join(x for x in (kind_name(m.get("kind", "")), m.get("decor", "")) if x)


def own_grain_of(part_id, parts_json="", own=None):
    """A part's own grain: on the part itself (interior tree: front, shelf,
    divider), else in PartMaterials (sides, top, bottom, worktop; like the
    material, a sloped piece and a worktop end panel follow their part)."""
    g = own_grain(own)
    if g or not part_id:
        return g
    parts = _json(parts_json)
    pid = str(part_id)
    ids = [pid]
    if pid.startswith("end_panel_"):
        ids.append("worktop")
    if pid.endswith(part_names.SLOPE):
        ids.append(pid[:-len(part_names.SLOPE)])
    for t in ids:
        g = own_grain(parts.get(t))
        if g:
            return g
    return ""


def layers_on():
    """The "layers" switch (with "material")."""
    try:
        import feature_switches
        return bool(feature_switches.at("layers") and feature_switches.at("material"))
    except Exception:
        return False


def layer_of(cat, resolver, cabinet_json=""):
    """The Belag of a row on a cabinet: that of the level whose board counts
    (the cabinet's own board, else the settings'); None without one."""
    import layers
    key = next((k for k, c in ((k, category(k)) for k in _CAT_KEYS) if c == cat), None)
    if key is None:
        return None
    m = resolve(key, None, resolver, cabinet_json)
    return layers.normalize(m.get("layer")) if isinstance(m.get("layer"), dict) else None


# a group key per category (resolve needs one)
_CAT_KEYS = ("side", "back_panel", "door", "filler", "front_filler", "plinth_panel", "cover_panel",
             "drawer_side", "drawer_bottom")


def stamp(parts, resolver, cabinet_json="", parts_json=""):
    """Writes material_kind, decor and material (text) into every part dict with
    a category. Also sets empty values, so a removed default doesn't stay.
    `parts` is changed in place and returned."""
    front = front_edge_like(resolver, cabinet_json)
    fm = resolve("door", None, resolver, cabinet_json)
    fronts = (fm.get("decor", ""), fm.get("board", "raw"))
    on_layers = layers_on()
    for p in parts:
        if not isinstance(p, dict):
            continue
        key = part_groups.normalized(p)
        own = p.pop("material_own", None)
        if not category(key):
            continue
        g = own_grain_of(p.get("part_id"), parts_json, own)
        if g:
            p["grain_own"] = g
        else:
            p.pop("grain_own", None)
        m = resolve(key, p.get("part_id"), resolver, cabinet_json, parts_json, own)
        if p.get("solid_like_front"):
            # grip insert (grips.py, G8): solid wood of the front's wood
            m = dict(m, kind="solid_wood")
        p["material_kind"] = m["kind"]
        p["decor"] = m["decor"]
        p["board"] = m.get("board", "raw")
        p["material"] = text(m)
        import layers
        lay = layers.normalize(m["layer"]) if on_layers and isinstance(m.get("layer"), dict) else None
        if lay:
            p["layer"] = lay
        else:
            p.pop("layer", None)
        edges_like_board(p, front if category(key) == "cabinet" else ("", None), fronts)
    strips_like_board(parts, front)
    return parts


def _cabinet_front(cabinet_json):
    """The cabinet's own front edge {kind, decor} (strings, "" = not own)."""
    e = ((_json(cabinet_json).get("cabinet") or {}).get("edges") or {})
    f = e.get("front") if isinstance(e, dict) else None
    f = f if isinstance(f, dict) else {}
    return {k: str(f.get(k) or "").strip() for k in ("kind", "decor")}


def front_edge_decor(resolver, cabinet_json=""):
    """Decor for the cabinet front edges, or "" (= like the board): the
    cabinet's value (CabinetMaterials.cabinet.edges.front.decor), else the settings'
    (materials.cabinet.edge_front): "fronts" = the fronts' decor, a decor
    name = that decor (user 2026-12-23, only the front edge, the one seen
    next to the door)."""
    v = _cabinet_front(cabinet_json).get("decor", "")
    if not v:
        try:
            v = resolver("materials.cabinet.edge_front")
        except Exception:
            v = ""
        v = str(v or "").strip() if isinstance(v, str) else ""
    if v in ("", "board"):
        return ""
    if v == "fronts":
        return resolve("door", None, resolver, cabinet_json).get("decor", "")
    return v


def front_edge_like(resolver, cabinet_json=""):
    """(decor, board) of the cabinet front edges when they are not like the
    board: "wie Fronten" -> the fronts' decor and Plattenart (E5, its rule
    E2/E3 counts against the fronts), a decor name -> (name, None = always
    fits); ("", None) = like the board."""
    v = _cabinet_front(cabinet_json).get("decor", "")
    if not v:
        try:
            v = resolver("materials.cabinet.edge_front")
        except Exception:
            v = ""
        v = str(v or "").strip() if isinstance(v, str) else ""
    if v in ("", "board"):
        return "", None
    if v == "fronts":
        m = resolve("door", None, resolver, cabinet_json)
        return m.get("decor", ""), m.get("board", "raw")
    return v, None


def _like(e, decor, board):
    """An edge without its own decor gets the decor / wood it is like, when
    its material can be (E2/E3); else none and "decor_missing" (E7: no
    wrong decor in the cut list). In place."""
    import edge_band
    if str(e.get("decor") or "").strip():
        e.pop("decor_missing", None)
    elif board is None or edge_like_ok(e.get("kind", ""), board):
        if decor:
            e["decor"] = decor
        e.pop("decor_missing", None)
    else:
        e["decor"] = ""
        e["decor_missing"] = True
    e["material"] = edge_band.material_text(e.get("kind", ""), e.get("decor", ""))


def edges_like_board(p, front=("", None), fronts=("", None)):
    """An edge without its own decor has the board's decor or wood (user
    2026-12-22, replaces D188; E2/E3/E7): H1145 ST10 on H1145 ST10, as the
    makers sell them. The kind without an own one from the Plattenart (E6).
    front: (decor, board) of the cabinet front edge (front_edge_like). In place."""
    import edge_band
    edges = p.get("edges")
    if not isinstance(edges, dict):
        return
    board = p.get("board") or board_of({"kind": p.get("material_kind"), "decor": p.get("decor")})
    for name, e in edges.items():
        if not isinstance(e, dict):
            continue
        e["kind"] = edge_band.kind_of(e.get("kind"), board)
        if str(e.get("decor") or "") == "fronts":
            # a part's own "wie Fronten" (E5): the fronts' decor, their rule
            e["decor"] = ""
            _like(e, fronts[0], fronts[1])
        elif name == "front" and (front[0] or front[1] is not None):
            _like(e, front[0], front[1])
        else:
            _like(e, p.get("decor", ""), board)


def front_edge_kind(resolver, cabinet_json=""):
    """Material of the cabinet front edges, or "" (= from the board): the
    cabinet's own (CabinetMaterials.cabinet.edges.front.kind), else the settings'
    (edge_band.front.kind) (edge model, user 2026-12-24)."""
    v = _cabinet_front(cabinet_json).get("kind", "")
    if not v:
        try:
            v = resolver("edge_band.front.kind")
        except Exception:
            v = ""
        v = str(v or "").strip() if isinstance(v, str) else ""
    return v


def strips_like_board(parts, front=""):
    """The 3D edge strips (lipping, door lipping) of a board: the same rule,
    the decor of the board they sit on (part_id / front_id). front: decor
    of the cabinet front edges (front_edge_decor), "" = like the board."""
    import edge_band
    decor, board = {}, {}
    cabinet = set()
    for p in parts:
        if isinstance(p, dict) and p.get("type") not in ("lipping", "door_lipping"):
            if p.get("part_id") and category(part_groups.normalized(p)) == "cabinet":
                cabinet.add(p["part_id"])
            for k in ("part_id", "front_id"):
                if p.get(k):
                    board.setdefault((k, p[k]), p.get("board") or board_of(
                        {"kind": p.get("material_kind"), "decor": p.get("decor")}))
                    if p.get("decor"):
                        decor.setdefault((k, p[k]), p["decor"])
    front = front if isinstance(front, tuple) else ((front or ""), None)
    for p in parts:
        if not isinstance(p, dict) or p.get("type") not in ("lipping", "door_lipping"):
            continue
        keys = (("part_id", p.get("part_id")), ("front_id", p.get("front_id")))
        bk = next((board[k] for k in keys if k in board), "raw")
        p["material_kind"] = edge_band.kind_of(p.get("material_kind"), bk)
        e = {"kind": p["material_kind"], "decor": p.get("decor", "")}
        if (front[0] or front[1] is not None) and p.get("type") == "lipping" and p.get("edge") == "front" \
                and p.get("part_id") in cabinet:
            _like(e, front[0], front[1])
        else:
            _like(e, decor.get(keys[0]) or decor.get(keys[1]) or "", bk)
        p["decor"] = e.get("decor", "")
        if e.get("decor_missing"):
            p["decor_missing"] = True
        else:
            p.pop("decor_missing", None)
        p["material"] = edge_band.material_text(p["material_kind"], p.get("decor", ""))
