"""
connector_catalog.py - hardware data of the connectors (round N, N1; user
2026-11-10: "domino different kinds, dowels in different dia, lamello 0 10
20, clamex different sizes").

Here are the FIXED sizes of the makers (sizes, groove/drill depths,
Minifix table), not the user's preferences: count and distances stay in
settings.json (connectors.types.<type>), code defaults live here as
a fallback. Values from maker documents, checked by the user (D54);
"assumption" = not found, set by us.

Type ids are English; the German names are labels (choices.CONNECTOR_TYPE,
D583 a).

Deliberately without FreeCAD import: connectors.py, the editor and the
drawings read the same data.
"""
import i18n

_tr = i18n.translator("connector_catalog")

# minimum rest in the face when a groove/hole goes into the face of the
# other board (user 2026-11-10: "from 3 mm, lamello 20 in a 16 mm board is
# fine")
REST_MIN_MM = 3.0

# Minifix 15 without cover rim (Häfele, list from the user 2026-11-10 and
# haefele.de 26226566): wood thickness from -> (size A, drill depth D); D +0.5
MINIFIX_15 = (
    (13, 6.5, 11.0), (15, 7.5, 12.0), (16, 8.0, 12.5), (18, 9.0, 13.5),
    (19, 9.5, 14.0), (22, 11.0, 16.0), (23, 11.5, 16.5), (26, 13.0, 18.0),
    (29, 14.5, 19.5),
)

# parts without maker data (assumption, user checks; round N3): Minifix
# bolt, shelf support pin.
MINIFIX_BOLT = {"d": 5.0, "depth": 11.0, "edge_d": 8.0}
SHELF_SUPPORT = {"d": 5.0, "depth": 12.0, "overhang": 8.0}
CABINET_CONNECTOR_D = 5.0

# Festool DF 500: depth stops (mm); clearance per cut at the domino end
DOMINO_STOPS = (12, 15, 20, 25, 28)
DOMINO_CLEARANCE_MM = 1.0

# types without a connector (D432/D435): "none" holds nothing here,
# "glue_only" is glued (glue mark on the part drawings, glue in the list)
WITHOUT = "none"
GLUE = "glue_only"

# Per type: sizes with their dimensions, default size per board thickness,
# whether the height in the board is free, and the code defaults for the
# distances. guide_mm (D439, user 2026-11-26): rough distance between, the
# count follows the length of the joint (connector_section.count_for).
TYPES = {
    "dowel_screw": {
        # what the user chooses (user 2026-12-27, E1-E8): tick boxes Dübel and
        # Schraube; the build works with "dowel", "screw" or "screw" with a
        # dowel beside it (connectors.resolve_from_override). No sizes of its
        # own: dowel_size and screw_size.
        "sizes": {},
        "height_free": True,
        "family": True,
        "values": {"guide_mm": 150.0, "distance_front_mm": 50.0, "distance_back_mm": 50.0,
                  "height_mode": "centred", "height_value_mm": 0.0,
                  "dowel": True, "screw": True, "dowel_size": "8x40", "screw_size": "4x50",
                  "dowel_distance_mm": 15.0},
    },
    "dowel": {
        # part of "dowel_screw" (only Dübel ticked), not chosen by itself
        "internal": True,
        # drill depth face 12, edge length - 12 + 2 glue room (user: "seems right")
        "sizes": {"6x30": {"d": 6, "l": 30}, "8x40": {"d": 8, "l": 40},
                     "10x40": {"d": 10, "l": 40}},
        "standard": "8x40",
        "height_free": True,
        "values": {"guide_mm": 150.0, "distance_front_mm": 50.0, "distance_back_mm": 50.0,
                  "height_mode": "centred", "height_value_mm": 0.0},
    },
    "screw": {
        # part of "dowel_screw" (Schraube ticked), not chosen by itself
        "internal": True,
        # plain hole through the face of the through board (screw diameter,
        # no countersink) and a pilot hole in the edge of the butting board
        # (user 2026-12-27, V1-V3). Optional dowel beside it (DOWEL_OPTION).
        "sizes": {"4x40": {"d": 4, "l": 40, "pilot_hole_d": 2.5},
                  "4x50": {"d": 4, "l": 50, "pilot_hole_d": 2.5},
                  "5x50": {"d": 5, "l": 50, "pilot_hole_d": 3.0},
                  "5x60": {"d": 5, "l": 60, "pilot_hole_d": 3.0}},
        "standard": "4x50",
        "height_free": True,
        "dowel_option": True,
        "values": {"guide_mm": 150.0, "distance_front_mm": 50.0, "distance_back_mm": 50.0,
                  "height_mode": "centred", "height_value_mm": 0.0},
    },
    "biscuit": {
        # biscuit l x b x d, groove depth per board, groove length at the surface
        # (cutter D100); lamello.com, pictures from the user 2026-11-10
        "sizes": {"0": {"l": 47, "b": 15, "d": 4, "depth": 8.0, "groove_l": 54.0},
                     "10": {"l": 53, "b": 19, "d": 4, "depth": 10.0, "groove_l": 60.0},
                     "20": {"l": 56, "b": 23, "d": 4, "depth": 12.3, "groove_l": 65.7}},
        # user: 9-12 -> 0, 12-16 -> 10, from 16 -> 20
        "to_thickness": ((16, "20"), (12, "10"), (0, "0")),
        "height_free": True,
        "values": {"guide_mm": 150.0, "distance_front_mm": 40.0, "distance_back_mm": 40.0,
                  "height_mode": "centred", "height_value_mm": 0.0},
    },
    "clamex_p": {
        # Lamello P-System: groove 7 mm wide; butt joint from board thickness.
        # Body 7 thick (fits the groove), outside a rim of 9.7 that holds it in the
        # groove (user 2026-11-10). l3d = length along the seam: P-10 52, P-14 64 -
        # from a GPT answer, NOT checked; the Medius height there 13.5 instead of
        # 10 + 14, deliberately not taken
        "sizes": {"P-10": {"depth": 10.0, "groove_b": 7.0, "from_thickness": 12, "l3d": 52.0},
                     "P-14": {"depth": 14.0, "groove_b": 7.0, "from_thickness": 15, "l3d": 64.0},
                     "P-14/10 Medius": {"depth": 14.0, "groove_b": 7.0, "from_thickness": 16,
                                        "l3d": 64.0}},
        "to_thickness": ((15, "P-14"), (0, "P-10")),
        "height_free": True,
        "values": {"guide_mm": 225.0, "distance_front_mm": 50.0, "distance_back_mm": 50.0,
                  "height_mode": "centred", "height_value_mm": 0.0},
    },
    "domino": {
        # Festool DF 500 (user: only DF 500); cutting depth per board: half the
        # domino length + 1.5 clearance (assumption), stops 12/15/20/25/28.
        # w = width along the seam (from a GPT answer, NOT checked)
        "sizes": {"4x20": {"d": 4, "l": 20, "w": 17}, "5x30": {"d": 5, "l": 30, "w": 18.8},
                     "6x40": {"d": 6, "l": 40, "w": 20}, "8x40": {"d": 8, "l": 40, "w": 22},
                     "8x50": {"d": 8, "l": 50, "w": 22}, "10x50": {"d": 10, "l": 50, "w": 24}},
        # user: 6x40 for 19 mm; thinner boards: assumption
        "to_thickness": ((18, "6x40"), (13, "5x30"), (0, "4x20")),
        "height_free": True,
        "values": {"guide_mm": 225.0, "distance_front_mm": 50.0, "distance_back_mm": 50.0,
                  "height_mode": "centred", "height_value_mm": 0.0},
    },
    "minifix": {
        # housing D15; B = distance housing middle to board edge; the system sets
        # the height in the board (size A, see MINIFIX_15)
        "sizes": {"B 34": {"b": 34}, "B 24": {"b": 24}},
        "standard": "B 34",
        "height_free": False,
        "dowel_option": True,
        "values": {"guide_mm": 225.0, "distance_front_mm": 50.0, "distance_back_mm": 50.0,
                  "height_mode": "distance_from_bottom", "height_value_mm": 9.5,
                  "drill_side": "inner",
                  "dowel": False, "dowel_distance_mm": 15.0, "dowel_size": "8x40"},
    },
    "cabineo": {
        # Lamello data sheet (user 2026-11-10: "the one from lamello"): housing
        # 33.8 x 16.5 x 10.8 in a pocket in the face of the joining board, at its
        # edge (3x Ø15 at 3.6 / 14.8 / 26 from the edge or cutter Ø10/12), pocket
        # depth D 11; screw Ø5, X 8 or 12 deep into the through board, axis D - 5
        # from the pocket side. Cabineo 8 for middle walls from 16 mm.
        "sizes": {"12": {"x": 12.0}, "8": {"x": 8.0}},
        "standard": "12",
        "height_free": False,
        "pocket": {"l": 33.5, "b": 15.0, "depth": 11.0, "axis_from_face": 6.0,
                   "housing": (33.8, 16.5, 10.8), "drill_d": 5.0,
                   # the pocket is drilled with 3 holes Ø15, centres from the edge
                   "holes": (3.6, 14.8, 26.0), "holes_d": 15.0},
        "values": {"guide_mm": 225.0, "distance_front_mm": 50.0, "distance_back_mm": 50.0,
                  "height_mode": "distance_from_bottom", "height_value_mm": 6.0,
                  "drill_side": "inner"},
    },
    "cabinet_connector_screw": {
        # Hettich VHS, hole D5, sleeve 27 or 35; always centred
        "sizes": {"35": {"sleeve": 35}, "27": {"sleeve": 27}},
        "standard": "35",
        "height_free": False,
        "values": {"guide_mm": 150.0, "distance_front_mm": 50.0, "distance_back_mm": 50.0,
                  "height_mode": "centred", "height_value_mm": 0.0},
    },
    "shelf_support_row": {
        # count and position of the pins come from the shelf support row
        # (shelf_supports.rows, D417): no own distances
        "sizes": {},
        "height_free": False,
        "hole_row": True,
        "values": {"height_mode": "centred", "height_value_mm": 0.0},
    },
    WITHOUT: {
        # no connector, no hole, no entry (D432)
        "sizes": {},
        "height_free": False,
        "without": True,
        "values": {"count": 0, "height_mode": "centred", "height_value_mm": 0.0},
    },
    GLUE: {
        # glued only (D435): no hole, glue mark and glue row
        "sizes": {},
        "height_free": False,
        "without": True,
        "glue": True,
        "values": {"count": 0, "height_mode": "centred", "height_value_mm": 0.0},
    },
}

TYPES_LIST = [t for t in TYPES if not TYPES[t].get("internal")]    # to choose
FAMILY = "dowel_screw"


def label(typ):
    """German display name of a connector type id (data text, no Qt)."""
    import choices
    return choices.CONNECTOR_TYPE.get(typ) or choices.CONNECTOR_PART.get(typ, str(typ))

# sloped corner (roof slope left/right, sloped top): the top meets the side
# at an angle (D425 R2). Only connectors that sit in the plane of the board
# or go square into the seam face are allowed; all others become a biscuit
# (R3)
MITRE_TYPES = ("dowel", "biscuit", "clamex_p", "domino", WITHOUT, GLUE)
MITRE_SUBSTITUTE = "biscuit"


def mitre_allowed(typ):
    return typ in MITRE_TYPES


# adjustable shelves always lie on shelf supports (D421): fixed type of the
# category "shelf", no choice
SHELF_TYP = "shelf_support_row"

# fixed letter per connector type on the part sheets, plus a number per
# variant (size, position in the board) in the whole project (D89, user
# 2026-11-11: "one letter per project and maybe even fixed letter")
SHORT_CODE = {
    "dowel": "D", "screw": "S", "dowel_screw": "S", "biscuit": "L",
    "clamex_p": "P", "domino": "O", "minifix": "M", "cabineo": "C",
    "cabinet_connector_screw": "K", "shelf_support_row": "B",
}


def short_code(typ):
    return SHORT_CODE.get(typ, "X")


def data(typ):
    return TYPES.get(typ) or {}


def sizes(typ):
    """Size names of a type in catalog order ([] = no choice)."""
    return list(data(typ).get("sizes", {}))


def size_dims(typ, size):
    return dict(data(typ).get("sizes", {}).get(size, {}))


def standard_size(typ, thickness):
    """Size that applies without an own choice - per board thickness where
    there is a rule (biscuit, Clamex, Domino), else the default size."""
    d = data(typ)
    for start, g in d.get("to_thickness", ()):
        if float(thickness) >= start:
            return g
    if d.get("standard"):
        return d["standard"]
    names = sizes(typ)
    return names[0] if names else ""


def dowel_option(typ):
    """Can the type have a dowel beside every connector ("mit Dübel",
    user 2026-12-27: screw and Minifix)?"""
    return bool(data(typ).get("dowel_option"))


def with_dowel(values):
    """Dowel beside every connector of this joint?"""
    return dowel_option(values.get("type")) and bool(values.get("dowel"))


def variant_size(size, dowel=""):
    """Size key of a variant for the letters on the drawings (D89): a screw
    or Minifix with a dowel beside it is its own variant ("4x50+8x40")."""
    return f"{size}+{dowel}" if dowel else (size or "")


def hole_row(typ):
    """Does the connector sit in the shelf support row? Then the row sets count
    and position (shelf_supports.rows), not count and distances."""
    return bool(data(typ).get("hole_row"))


def without(typ):
    """No connector, no hole ("none" and "glue_only", D432/D435)?"""
    return bool(data(typ).get("without"))


def glue(typ):
    """Glued only (D435)?"""
    return bool(data(typ).get("glue"))


def height_free(typ):
    """May the height in the board be changed? (Minifix not: system)"""
    return bool(data(typ).get("height_free", True))


def minifix_dims(thickness):
    """(size A, drill depth D) for the wood thickness; None below 13 mm."""
    fitting = None
    for start, a, depth in MINIFIX_15:
        if float(thickness) >= start:
            fitting = (a, depth)
    return fitting


def domino_depths(length, thickness):
    """(depth in the face, depth in the edge) like the dowel: shallow into the
    face of the through board (rest at least REST_MIN_MM, at most half the
    length), the rest into the edge; both on DF 500 stops.
    User 2026-11-10: "the domino goes through the side panel"."""
    allowed = min(float(length) / 2.0, float(thickness) - REST_MIN_MM)
    fitting = [a for a in DOMINO_STOPS if a <= allowed]
    face = fitting[-1] if fitting else DOMINO_STOPS[0]
    needed = float(length) - face + DOMINO_CLEARANCE_MM
    edge = next((a for a in DOMINO_STOPS if a >= needed), DOMINO_STOPS[-1])
    return float(face), float(edge)


def fixed_height(typ, thickness):
    """(height_mode, height_value_mm) if the system sets the height."""
    if typ == "cabineo":
        return "distance_from_bottom", TYPES["cabineo"]["pocket"]["axis_from_face"]
    if typ == "minifix":
        m = minifix_dims(thickness)
        return "distance_from_bottom", (m[0] if m else round(float(thickness) / 2, 1))
    if not height_free(typ):
        return "centred", 0.0
    return None


def warning(typ, size, thickness):
    """Short note when size and board thickness don't fit (None = fits).
    thickness = thickness of the board whose face is milled or drilled."""
    thickness = float(thickness)
    m = size_dims(typ, size)
    if typ == "biscuit" and m:
        rest = thickness - m["depth"]
        if rest < REST_MIN_MM:
            return _tr("Only {0:g} mm left in the {1:g} mm board (at least {2:g}).").format(
                round(rest, 1), thickness, REST_MIN_MM)
    if typ == "clamex_p" and m and thickness < m["from_thickness"]:
        return _tr("{0} needs a board from {1} mm.").format(size, m["from_thickness"])
    if typ == "domino" and m:
        face, edge = domino_depths(m["l"], thickness)
        if thickness - face < REST_MIN_MM:
            return _tr("Only {0:g} mm left under the Domino.").format(round(thickness - face, 1))
        too_long = m["l"] - (face + edge - 2 * DOMINO_CLEARANCE_MM)
        if too_long > 0:
            return _tr("Shorten Domino {0} by {1:g} mm.").format(size, round(too_long, 1))
    if typ == "cabineo" and m and thickness - m["x"] < REST_MIN_MM:
        # screw in the through board; connector_section checks the pocket at the
        # joining board
        return _tr("Only {0:g} mm left behind the Cabineo screw.").format(round(thickness - m["x"], 1))
    if typ == "minifix" and minifix_dims(thickness) is None:
        return _tr("Minifix 15 needs a board from 13 mm.")
    if typ == "dowel" and m and thickness - 12.0 < REST_MIN_MM:
        return _tr("Only {0:g} mm left under the dowel hole.").format(round(thickness - 12.0, 1))
    return None
