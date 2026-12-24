"""
layers.py - HPL or veneer on a board ("Belag", plan material-katalog.md H,
user 2026-12-22/24). Pure, no FreeCAD.

A Material row (or a cabinet's row) can have a Belag:
  {"type": "hpl" | "veneer", "thickness": face mm, "sides": "one" | "both",
   "backing": "hpl_blank" | "paper" | "blind_veneer", "backing_thickness": mm,
   "way": "glued" | "ground"}
The row's decor is then the decor of the face (HPL / veneer), its carrier
the raw board below; the edge "like the board", the 3D colour and the
grain follow the face decor (H5-H7, H9).

Thickness (user 2026-12-24, QH1: both ways, standard = carrier + cover):
the construction fields always hold the FINISHED part, the builders don't
change. The way decides what the user types:
  glued  (standard): the carrier; finished = carrier + layers
  ground: the finished part; carrier = next bought thickness >= finished -
          layers, ground down to that (cut list "auf 17,4 schleifen")
Backing (QH4): HPL -> HPL without decor 0.8 or backing paper 0.2-0.5;
veneer -> blind veneer (as thick as the face) or backing paper.
"""

import i18n

_tr = i18n.translator("layers")

TYPES = {"hpl": _tr("HPL"), "veneer": _tr("Veneer")}
BACKINGS = {"hpl_blank": _tr("HPL without decor"), "paper": _tr("Backing paper"),
            "blind_veneer": _tr("Blind veneer")}
# which backing goes with which face, the first is the start value
BACKING_FOR = {"hpl": ("hpl_blank", "paper"), "veneer": ("blind_veneer", "paper")}
FACE_THICKNESS = {"hpl": 0.8, "veneer": 0.6}
PAPER = (0.2, 0.5)               # backing paper: from .. to mm
WAYS = {"glued": _tr("Carrier + layers"), "ground": _tr("Finished part")}
SIDES = {"one": _tr("One side + backing"), "both": _tr("Both sides")}
# raw boards one can buy (way "ground": the next one up), setting
# layers.board_thicknesses overrides
BOARD_THICKNESSES = (8.0, 10.0, 12.0, 16.0, 19.0, 22.0, 25.0, 28.0, 30.0, 38.0)


def _f(v, default=0.0):
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def normalize(spec):
    """A clean Belag or None (no Belag)."""
    if not isinstance(spec, dict) or spec.get("type") not in TYPES:
        return None
    t = spec["type"]
    face = _f(spec.get("thickness"), FACE_THICKNESS[t]) or FACE_THICKNESS[t]
    sides = spec.get("sides") if spec.get("sides") in SIDES else "one"
    backing = spec.get("backing") if spec.get("backing") in BACKING_FOR[t] else BACKING_FOR[t][0]
    if backing == "blind_veneer":
        bt = face                                   # as thick as the face veneer
    elif backing == "paper":
        bt = min(max(_f(spec.get("backing_thickness"), PAPER[0]), PAPER[0]), PAPER[1])
    else:
        bt = _f(spec.get("backing_thickness"), 0.8) or 0.8
    way = spec.get("way") if spec.get("way") in WAYS else "glued"
    return {"type": t, "thickness": face, "sides": sides, "backing": backing,
            "backing_thickness": bt, "way": way}


def total(spec):
    """Thickness of all layers together (face + backing or two faces)."""
    s = normalize(spec)
    if s is None:
        return 0.0
    return round(s["thickness"] * 2 if s["sides"] == "both" else s["thickness"] + s["backing_thickness"], 2)


def shown(finished, spec):
    """The thickness the user sees and types: the carrier (glued) or the
    finished part (ground, or no Belag)."""
    s = normalize(spec)
    if s is None or s["way"] == "ground":
        return _f(finished)
    return round(_f(finished) - total(s), 2)


def stored(typed, spec):
    """The construction value (finished part) from what the user typed."""
    s = normalize(spec)
    if s is None or s["way"] == "ground":
        return _f(typed)
    return round(_f(typed) + total(s), 2)


def carrier(finished, spec, thicknesses=None):
    """(board thickness to buy, ground to or None): glued: finished - layers;
    ground: the next bought thickness >= finished - layers, ground down."""
    s = normalize(spec)
    if s is None:
        return _f(finished), None
    need = round(_f(finished) - total(s), 2)
    if s["way"] == "glued":
        return need, None
    for t in sorted(_f(x) for x in (thicknesses or BOARD_THICKNESSES)):
        if t >= need - 1e-6:
            return t, (need if abs(t - need) > 1e-6 else None)
    return need, None


def text(spec):
    """"HPL 0,8 + HPL ohne Dekor 0,8" for summaries."""
    s = normalize(spec)
    if s is None:
        return ""
    n = lambda v: f"{v:g}".replace(".", ",")
    face = f"{TYPES[s['type']]} {n(s['thickness'])} mm"
    if s["sides"] == "both":
        return _tr("{0} both sides").format(face)
    return f"{face} + {BACKINGS[s['backing']]} {n(s['backing_thickness'])} mm"


def pieces(z, spec, carrier_kind, oversize=10.0, thicknesses=None):
    """The cut list rows of one pressed part z (parts_list.part dict, finished
    size and thickness): the carrier and the layer sheets, each cut with the
    pressing oversize at every edge (H4). The part itself is cut to format
    after pressing. -> [row dicts like parts_list.part]."""
    s = normalize(spec)
    if s is None:
        return []
    ov = max(0.0, _f(oversize))
    d, ground = carrier(z["d"], s, thicknesses)
    l = round(_f(z["cut_length"]) + 2 * ov, 1)
    w = round(_f(z["cut_width"]) + 2 * ov, 1)
    def row(kind, decor, thick, count, designation, note, listed=False, grain=""):
        return dict(z, material_kind=kind, decor=decor,
                    material=" ".join(x for x in (kind_name(kind), decor) if x),
                    d=round(thick, 2), l=l, b=w, cut_l=l, cut_w=w, length=l, width=w,
                    cut_length=l, cut_width=w, edges={}, edges_lw={"L": [], "B": []},
                    contour=None, slopes=[], contour_edges=[], scribe_edges={}, round="",
                    count=int(z["count"]) * count, grain=grain, note=note,
                    designation=designation, layer_piece=True, listed=listed, pressed=False,
                    layer=None)
    note = (_tr("for pressing, grind to {0:g} mm").format(ground) if ground is not None
            else _tr("for pressing"))
    out = [row(carrier_kind, "", d, 1, z["designation"], note)]
    face_kind = "hpl" if s["type"] == "hpl" else "veneer"
    faces = 2 if s["sides"] == "both" else 1
    out.append(row(face_kind, z["decor"], s["thickness"], faces, z["designation"],
                   _tr("face"), listed=face_kind == "veneer", grain=z.get("grain") or ""))
    if s["sides"] == "one":
        bk = {"hpl_blank": "hpl", "paper": "backing_paper", "blind_veneer": "veneer"}[s["backing"]]
        out.append(row(bk, "", s["backing_thickness"], 1, z["designation"], _tr("backing"),
                       listed=bk != "hpl"))
    return out


def pressed_text(spec, decor, carrier_kind):
    """Material text of a pressed part: "HPL F186 ST9 auf Spanplatte"."""
    s = normalize(spec)
    if s is None:
        return ""
    face = " ".join(x for x in (TYPES[s["type"]], str(decor or "").strip()) if x)
    return _tr("{0} on {1}").format(face, kind_name(carrier_kind)) if carrier_kind else face


# kind names of the layer pieces (the board kinds come from part_material)
_LAYER_KINDS = {"hpl": _tr("HPL"), "veneer": _tr("Veneer"), "backing_paper": _tr("Backing paper")}


def kind_name(kind):
    if kind in _LAYER_KINDS:
        return _LAYER_KINDS[kind]
    try:
        import part_material
        return part_material.kind_name(kind)
    except Exception:
        return str(kind or "")
