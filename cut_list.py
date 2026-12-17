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
    finished size and m³ instead of cut size and m² (user 2026-11-15)."""
    solid = {str(a).strip().lower() for a in solid if str(a).strip()}
    groups = {}
    for z in rows:
        is_solid = str(z.get("material_kind") or "").strip().lower() in solid
        groups.setdefault((is_solid, z["material"], z["d"]), []).append(z)
    out = []
    for (is_solid, material, d), list_ in groups.items():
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
        out.append({"material": material, "d": d, "rows": list_,
                    "face_m2": round(face, 2),
                    "edges_m": {b: round(m, 2) for b, m in edges.items()},
                    "solid": is_solid, "volume_m3": round(volume, 4)})
    out.sort(key=lambda a: (a["solid"], a["material"] == "", a["material"].lower(), -a["d"]))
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
    if not with_material:
        kind = _tr("Solid wood, ") if section.get("solid") else ""
        return f"{head}{kind}{number(section['d'])} mm"
    return f"{head}{section['material'] or _tr('No material')}, {number(section['d'])} mm"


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
    return name


def values(z, allowance):
    """One row as a dict: designation, parts (own column at the end), count,
    done, cutting (grey, D227), pre_cut ("" without allowance)."""
    vl = vb = ""
    solid = bool(z.get("solid"))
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
