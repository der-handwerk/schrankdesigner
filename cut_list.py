"""
cut_list.py - cut list from the parts list (step 3, user 2026-11-14):
sections per material and thickness (D221 A), rows of equal parts
(parts_list.merge, D224), edges as L / B (D222 A), pre-cut with allowance
on all edges (D217), sums (m² board, m edge), hardware; plus the page
break for the PDF.

Sizes in the workshop notation of the parts list: length along the grain,
without grain the longer side.

Pure data layer - no FreeCAD/Qt, unit tested. The window is in
cut_list_dialog.py.
"""

import part_groups
import part_names
import parts_list
import i18n

_tr = i18n.translator("cut_list")


def number(w):
    """325.5 -> "325,5", 720.0 -> "720"."""
    try:
        w = round(float(w), 1)
    except (TypeError, ValueError):
        return ""
    t = f"{w:.1f}".rstrip("0").rstrip(".")
    return t.replace(".", ",")


def dims(length, width):
    return f"{number(length)} × {number(width)}"


def _band_text(kind, thickness, decor):
    import edge_band
    return " ".join(x for x in ((edge_band.kind_name(kind) or _tr("Edge")), number(thickness), decor) if x)


def edges_text(edges_lb):
    """{"L": [(kind, thickness, decor)], "B": [...]} -> "L: 1× ABS 2 W1000 · B: –"
    (equal bands per side counted together)."""
    parts = []
    for side in ("L", "B"):
        list_ = (edges_lb or {}).get(side) or []
        counter = {}
        for b in list_:
            counter[tuple(b)] = counter.get(tuple(b), 0) + 1
        text = ", ".join(f"{n}× {_band_text(*b)}" for b, n in counter.items()) or "–"
        parts.append(f"{side}: {text}")
    return " · ".join(parts)


def positions_text(positions):
    """[(cabinet, part_id)] -> "K1: Seite Links, Seite Rechts; K2: Boden"."""
    per = {}
    for cabinet, tid in positions or []:
        names = per.setdefault(cabinet or "", [])
        if tid != "board":              # a loose board: its name alone (user 2026-12-15)
            names.append(part_names.name(tid))
    return "; ".join((f"{k}: " if k and v else k) + ", ".join(v) for k, v in per.items())


def letter(i):
    """0 -> "A", 25 -> "Z", 26 -> "AA"."""
    out = ""
    i += 1
    while i:
        i, rest = divmod(i - 1, 26)
        out = chr(65 + rest) + out
    return out


SOLID_WOOD = ["solid_wood"]


def solid_kinds():
    """Material kinds that don't come from boards (user 2026-11-15:
    "solid_wood" fixed, the wood species is in the decor)."""
    return list(SOLID_WOOD)


def sections(rows, solid=()):
    """Rows (parts_list.merge) -> sections per material and thickness:
    [{material, d, rows, face_m2, edges_m: {(kind, thickness, decor): metres},
    solid, volume_m3}], by material (without material last), then thick
    boards first; solid wood (solid = material kinds) at the end, with the
    finished size and m³ instead of cut size and m² (user 2026-11-15).
    Worktops bought in stock lengths (catalog worktop, glued panel;
    worktop_make.LENGTHS) get their own sections ("lengths": cut to length,
    not in the cutting plan) after the boards."""
    import worktop_make
    solid = {str(a).strip().lower() for a in solid if str(a).strip()}
    groups = {}
    for z in rows:
        lengths = z.get("make") in worktop_make.LENGTHS
        is_solid = not lengths and str(z.get("material_kind") or "").strip().lower() in solid
        # pressed parts (HPL / veneer, layers.py) and pieces listed only
        # (veneer, backing paper: m2, not on sheets) are their own sections
        pressed, listed = bool(z.get("pressed")), bool(z.get("listed"))
        groups.setdefault((is_solid, lengths, pressed, listed, z["material"], z["d"]), []).append(z)
    out = []
    for (is_solid, lengths, pressed, listed, material, d), list_ in groups.items():
        face = sum(z["cut_length"] * z["cut_width"] * z["count"]
                      for z in list_) / 1e6
        edges = {}
        for z in list_:
            for side, dim in (("L", z["length"]), ("B", z["width"])):
                for b in z["edges_lw"][side]:
                    edges[tuple(b)] = edges.get(tuple(b), 0.0) + dim * z["count"] / 1000.0
        volume = sum(z["length"] * z["width"] * z["d"] * z["count"] for z in list_) / 1e9
        for z in list_:
            z["solid"] = is_solid
            z["lengths"] = lengths
        out.append({"material": material, "d": d, "rows": list_,
                    "face_m2": round(face, 2),
                    "edges_m": {b: round(m, 2) for b, m in edges.items()},
                    "solid": is_solid, "lengths": lengths, "volume_m3": round(volume, 4),
                    "pressed": pressed, "listed": listed})
    out.sort(key=lambda a: (a["solid"], a["lengths"], a["pressed"], a["listed"], a["material"] == "",
                            a["material"].lower(), -a["d"]))
    # key per row (D231, user 2026-11-15): letter of the section + row number,
    # A1, A2, B1 - the same stands on the part in the cutting plan
    for i, a in enumerate(out):
        a["letter"] = letter(i)
        for n, z in enumerate(a["rows"], start=1):
            z["key"] = f"{a['letter']}{n}"
    return out


def title(section, with_material=True):
    """Title of a section. with_material=False (material not switched on yet,
    D343): only the thickness, solid wood stays recognisable."""
    head = f"{section['letter']}  " if section.get("letter") else ""
    if section.get("lengths"):
        head += _tr("Worktop: ")
    if section.get("pressed"):
        head += _tr("Pressed: ")
    if section.get("listed"):
        head += _tr("Layer (m²): ")
    if not with_material:
        kind = _tr("Solid wood, ") if section.get("solid") else ""
        return f"{head}{kind}{number(section['d'])} mm"
    return f"{head}{section['material'] or _tr('No material')}, {number(section['d'])} mm"


def _tr_parts(text):
    import parts_list
    return parts_list._tr(text)


def catalog_notes(section, lists):
    """What the shown catalogs say about a section (C6, C9; plan
    material-katalog.md): board kind or thickness not offered, the edge band
    not in that thickness. Only warnings, never a block. [] without lists."""
    import catalog
    import part_material
    if not lists or section.get("solid"):
        return []
    z = section["rows"][0] if section.get("rows") else {}
    kind, decor = z.get("material_kind", ""), str(z.get("decor") or "").strip()
    if section.get("lengths"):
        import worktop_make
        kind = worktop_make.catalog_type(z.get("make")) or kind
    out = []
    # a wood (veneer, solid wood) is no catalog decor (user 2026-12-24)
    if decor and not part_material.has_wood(z.get("board", "")):
        c = catalog.check(lists, kind, decor, section["d"])
        if c["state"] == "free":
            out.append(_tr("{0} is in no catalog.").format(decor))
        elif c["state"] == "no_type":
            out.append(_tr("{0}: as {1} not in the catalog ({2}), only as {3}.").format(
                decor, part_material.kind_name(kind) or _tr("this board"), c["source"],
                ", ".join(part_material.kind_name(t) for t in c["types"])))
        elif c["state"] == "no_thickness":
            out.append(_tr("{0}: {1} mm not in the catalog ({2}), only {3} mm.").format(
                decor, number(section["d"]), c["source"], ", ".join(number(t) for t in c["thicknesses"])))
    for band in section.get("edges_m") or {}:
        _kind, thickness, bdecor = band
        if not str(bdecor or "").strip() or bdecor == _tr_parts("decor missing"):
            continue
        e = catalog.edge_check(lists, bdecor, thickness)
        if e["state"] == "no_thickness":
            out.append(_tr("Edge {0}: {1} mm not in the catalog, only {2} mm.").format(
                bdecor, number(thickness), ", ".join(number(t) for t in e["thicknesses"])))
        elif e["state"] == "none":
            out.append(_tr("Edge {0}: no matching edge band in the catalog.").format(bdecor))
    return out


def make_lines(section, lists, get):
    """Worktops (worktop_make.py, user 2026-12-22): for a section cut to
    length the length plan (W3: which piece from which stock length), for
    solid wood glued up the raw panel, strips and rough lumber per row (S2).
    get(path) reads the settings. -> [(text, warning)]"""
    import worktop_make
    out = []
    rows = section.get("rows") or []
    if section.get("lengths") and rows:
        z = rows[0]
        decor = str(z.get("decor") or "").strip()
        depth = max(float(r["width"]) for r in rows)
        stocks = worktop_make.stocks(lists, decor, z.get("make"), section["d"], depth)
        if not stocks:
            out.append((_tr("No stock length in the catalogs for {0}, {1} mm, {2} mm deep.").format(
                decor or _tr("this worktop"), number(section["d"]), number(depth)), True))
            return out
        pieces = [(r.get("key", ""), r["length"], r["width"]) for r in rows for _n in range(int(r["count"]))]
        plan = worktop_make.length_plan(pieces, stocks, kerf=float(get("cutting.saw_blade") or 0),
                                        end_allowance=float(get("worktop.end_allowance") or 0))
        for i, bar in enumerate(plan["bars"], start=1):
            out.append((_tr("Length {0}: {1} × {2}: {3}, rest {4}").format(
                i, number(bar["stock"][0]), number(bar["stock"][1]),
                ", ".join(f"{k} {number(l)}" for k, l in bar["pieces"]), number(bar["rest"])), False))
        for k in plan["too_long"]:
            out.append((_tr("{0} is longer than every stock length in the catalogs: it needs a joint.").format(k),
                        True))
    if section.get("solid"):
        settings = {k: get("solid_wood." + k) for k in ("allowance_length", "allowance_width",
                                                       "allowance_thickness", "strip_width", "strip_loss", "waste_percent")}
        for r in rows:
            if r.get("make") != "solid_glued":
                continue
            s = worktop_make.solid_raw(r["length"], r["width"], section["d"], settings)
            l, b, d = s["raw"]
            out.append((_tr("{0}: glued up, raw {1} × {2} × {3} mm, {4} strips of {5} mm, rough lumber {6} m³").format(
                r.get("key", ""), number(l), number(b), number(d), s["strips"], number(s["strip_width"]),
                f"{s['rough_m3'] * r['count']:.3f}".replace(".", ",")), False))
    return out


def hardware(listen):
    """Hardware of several cabinets counted together: [{designation, unit,
    count}]."""
    counter = {}
    for list_ in listen:
        for b in list_:
            k = (b["designation"], b["unit_name"])
            counter[k] = counter.get(k, 0) + b["count"]
    return [{"designation": l, "unit_name": e, "count": n} for (l, e), n in counter.items()]


def list_(cabinets, solid=None):
    """cabinets: [obj] (build list, label, grain properties) -> (sections,
    hardware). solid: solid wood kinds (None = setting)."""
    parts = []
    hw = []
    for k in cabinets:
        parts += parts_list.from_cabinet(k)
        hw.append(parts_list.hardware(getattr(k, "BuildList", "") or "[]",
                                           str(getattr(k, "Label", ""))))
    if solid is None:
        solid = solid_kinds()
    return sections(parts_list.merge(parts), solid), hardware(hw)


# columns (user 2026-11-15): name (only the name), count, pre-cut, cut,
# finished (bold), edge image, then which parts it is in; length and width
# each in its own column (right aligned, the digits line up)
COLUMNS = [("nr", _tr("No.")), ("designation", _tr("Name")), ("count", _tr("Qty")),
           ("v_length", _tr("Pre-cut L")), ("v_width", _tr("Pre-cut W")),
           ("z_length", _tr("Cut L")), ("z_width", _tr("Cut W")),
           ("length", _tr("Finished L")), ("width", _tr("Finished W")),
           ("image", _tr("Edge")), ("parts", _tr("Parts"))]
NUMBERS = {"count", "length", "width", "z_length", "z_width", "v_length", "v_width"}


def columns_key(allowance):
    with_before = bool(allowance and float(allowance) > 0)
    return [k for k, _t in COLUMNS if with_before or not k.startswith("v_")]


def columns(allowance):
    """Column heads; pre-cut only with allowance > 0."""
    texts = dict(COLUMNS)
    return [texts[k] for k in columns_key(allowance)]


def designation(z):
    name = part_groups.name(z["normalized"]) \
        if z.get("normalized") and not part_groups.is_board(z["normalized"]) else z["designation"]
    # make the scribe visible (per edge, user 2026-11-26)
    if z.get("scribe_edges"):
        import scribe
        name += " " + _tr("(scribe {0} mm)").format(scribe.text(z['scribe_edges']))
    if z.get("round"):
        name += f" ({z['round']})"
    if z.get("note"):
        name += f" ({z['note']})"
    return name


def values(z, allowance):
    """One row as a dict: designation, parts (own column at the end), count,
    done, cutting (grey, D227), pre_cut ("" without allowance)."""
    vl = vb = ""
    # solid wood and worktops cut to length: only the finished size
    solid = bool(z.get("solid") or z.get("lengths"))
    if allowance and float(allowance) > 0 and not solid:
        vl, vb = (number(v) for v in parts_list.pre_cut(z, allowance))
    if solid:
        # solid wood: only the finished size (user 2026-11-15, D256)
        return {"nr": z.get("key", ""),
                "designation": designation(z), "parts": positions_text(z["positions"]),
                "count": f"{z['count']}×",
                "length": number(z["length"]), "width": number(z["width"]),
                "z_length": "", "z_width": "", "v_length": "", "v_width": "",
                "done": dims(z["length"], z["width"]), "cutting": "", "pre_cut": ""}
    return {"nr": z.get("key", ""),
            "designation": designation(z), "parts": positions_text(z["positions"]),
            "count": f"{z['count']}×",
            "length": number(z["length"]), "width": number(z["width"]),
            "z_length": number(z["cut_length"]), "z_width": number(z["cut_width"]),
            "v_length": vl, "v_width": vb,
            # together, for text/export
            "done": dims(z["length"], z["width"]),
            "cutting": dims(z["cut_length"], z["cut_width"]),
            "pre_cut": f"{vl} × {vb}" if vl else ""}


# ── Edge image (D225): rectangle in the ratio L x B, length horizontal,
#    banded edges thick in their band's colour, grain as strokes
BAND_COLORS = ["#1f6fb2", "#c0392b", "#2e8b57", "#8e44ad", "#d68910", "#555555"]


def band_colors(section):
    """{band: colour} per section, in the order they appear."""
    out = {}
    for z in section["rows"]:
        for side in ("L", "B"):
            for b in z["edges_lw"][side]:
                if tuple(b) not in out:
                    out[tuple(b)] = BAND_COLORS[len(out) % len(BAND_COLORS)]
    return out


def legend(section):
    """[(colour, text)] of the section's bands."""
    return [(f, _band_text(*b)) for b, f in band_colors(section).items()]


def edge_image(z):
    """What the image shows: {length, width, top, bottom, left, right, grain}.
    Edges along the length top/bottom, along the width left/right; per side
    the band or None."""
    lb = z["edges_lw"]
    long = list(lb["L"]) + [None, None]
    wide = list(lb["B"]) + [None, None]
    return {"length": z["length"], "width": z["width"],
            "top": long[0] and tuple(long[0]), "bottom": long[1] and tuple(long[1]),
            "left": wide[0] and tuple(wide[0]), "right": wide[1] and tuple(wide[1]),
            "grain": bool(z["grain"]),
            # not rectangular (contour.py): outline and slope cuts
            "contour": z.get("contour") or None, "slopes": z.get("slopes") or [],
            # band per outline edge [{from, to, band}] (empty = by side)
            "contour_edges": [dict(k, band=tuple(k["band"])) for k in z.get("contour_edges") or []]}


def sum_text(a):
    if a.get("solid"):
        return f"{a.get('volume_m3', 0.0):.3f}".replace(".", ",") + " m³"
    if a.get("lengths"):
        # worktops cut to length: running metres
        m = sum(z["length"] * z["count"] for z in a["rows"]) / 1000.0
        return _tr("{0} m").format(number(round(m, 2)))
    edges = ", ".join(f"{_band_text(*b)}: {number(m)} m" for b, m in a["edges_m"].items())
    return f"{number(a['face_m2'])} m²" + (f" · {edges}" if edges else "")


def sides(elements, usable_height):
    """Page break for the PDF: elements = [(kind, height, data)] with kind in
    {"head", "section", "part", "hardware", "hardware_item"}. A row is never
    split; a section head never stands alone at the bottom (it needs one more
    row after it); if a section continues on the next page, its head comes
    there again ("continuation", same height).
    -> [[(kind, data), ...] per page]."""
    sides_, current, y = [], [], 0.0
    head_active = None          # (kind, height, data) of the current section

    def new_side():
        nonlocal current, y
        if current:
            sides_.append(current)
        current, y = [], 0.0

    for i, (kind, h, d) in enumerate(elements):
        if kind in ("section", "hardware"):
            next_ = elements[i + 1][1] if i + 1 < len(elements) else 0.0
            if current and y + h + next_ > usable_height:
                new_side()
            head_active = (kind, h, d)
        elif kind in ("part", "hardware_item") and current and y + h > usable_height:
            new_side()
            if head_active is not None:
                current.append(("continuation", head_active[2]))
                y += head_active[1]
        current.append((kind, d))
        y += h
    new_side()
    return sides_


# ── CSV (user 2026-12-21): the parts of the cut list, one row per row of
#    the list, for a spreadsheet or another optimiser

CSV_COLUMNS = [("nr", _tr("No.")), ("designation", _tr("Name")), ("count", _tr("Qty")),
               ("material", _tr("Material")), ("d", _tr("Thickness")), ("grain", _tr("Grain")),
               ("v_length", _tr("Pre-cut L")), ("v_width", _tr("Pre-cut W")),
               ("z_length", _tr("Cut L")), ("z_width", _tr("Cut W")),
               ("length", _tr("Finished L")), ("width", _tr("Finished W")),
               ("edges_l", _tr("Edge L")), ("edges_w", _tr("Edge W")), ("parts", _tr("Parts"))]


def _edges_side(list_):
    counter = {}
    for b in list_ or []:
        counter[tuple(b)] = counter.get(tuple(b), 0) + 1
    return ", ".join(f"{n}× {_band_text(*b)}" for b, n in counter.items())


def csv_rows(sections, allowance):
    """[[cell, ...]] with the head first; numbers as number() makes them
    (decimal comma). Solid wood: only the finished size."""
    with_before = bool(allowance and float(allowance) > 0)
    keys = [k for k, _t in CSV_COLUMNS if with_before or not k.startswith("v_")]
    heads = dict(CSV_COLUMNS)
    out = [[heads[k] for k in keys]]
    for a in sections:
        for z in a["rows"]:
            w = values(z, allowance)
            w.update(count=str(z["count"]), material=z.get("material") or "",
                     d=number(z["d"]),
                     grain=_tr("along the length") if z.get("grain") else "",
                     edges_l=_edges_side(z["edges_lw"]["L"]), edges_w=_edges_side(z["edges_lw"]["B"]))
            out.append([w.get(k, "") for k in keys])
    return out


def csv_text(sections, allowance, decimal_comma=True):
    """The CSV file as text: with a decimal comma (German Excel) the cells are
    split by ";", else by "," with a decimal point. Cells with the
    separator, quotes or line breaks are quoted."""
    import csv
    import io
    sep = ";" if decimal_comma else ","
    buf = io.StringIO()
    wr = csv.writer(buf, delimiter=sep, lineterminator="\r\n")
    for row in csv_rows(sections, allowance):
        if not decimal_comma:
            row = [_point(c) for c in row]
        wr.writerow(row)
    return buf.getvalue()


def _point(cell):
    """"325,5" -> "325.5" (only plain numbers)."""
    t = cell.replace(",", ".")
    try:
        float(t)
        return t
    except ValueError:
        return cell

