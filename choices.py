"""
choices.py - the fixed choice values of cabinet properties and settings.

Values are stored English (in properties, settings and JSON). Each group
maps value -> label in the UI language (translated when the module is
loaded). The property view of FreeCAD shows the raw value.
"""
import i18n

_tr = i18n.translator("choices")

CORNER_TOP = {"side_through": _tr("Side through"), "top_through": _tr("Top panel through")}
CORNER_BOTTOM = {"side_through": _tr("Side through"), "bottom_through": _tr("Bottom panel through")}

KITCHEN_KIND = {"base": _tr("Base cabinet"), "tall": _tr("Tall cabinet")}
KITCHEN_WALL_MODE = {"bottom_edge": _tr("Bottom edge"), "both_edges": _tr("Bottom and top edge")}

RAIL_ORIENT = {"flat": _tr("Flat"), "on_edge": _tr("On edge")}

# top and bottom panel
PANEL_KIND = {"board": _tr("Board"), "two_rails": _tr("2 rails"), "rail_front": _tr("1 rail front"),
              "rail_back": _tr("1 rail back"), "none": _tr("None")}
SIDE_KIND = {"board": _tr("Board"), "none": _tr("None")}

BACK_PANEL = {"applied": _tr("Applied"), "rebated": _tr("Rebated"), "grooved": _tr("Grooved"),
              "inset": _tr("Inset", "back panel"), "none": _tr("No back panel")}

# cabinet grain runs relative to each part's banded edge
# how sizes of divider boards/partitions and fixed shelves are entered
# (user 2026-12-14): clear between boards, or from the outside of the cabinet
MEASURE_REF = {"clear": _tr("Clear dimension"), "carcass": _tr("From the cabinet edge")}
GRAIN_EDGE = {"none": _tr("None"), "along": _tr("Along"), "across": _tr("Across")}
GRAIN_BACK = {"none": _tr("None"), "vertical": _tr("Vertical"), "horizontal": "Horizontal"}
GRAIN_FRONT = {"vertical": _tr("Vertical"), "horizontal": "Horizontal"}

FILLER_KIND = {"none": _tr("None"), "filler": _tr("Filler"), "front_filler": _tr("Front filler")}

MOUNTING = {"floor": _tr("Floor"), "wall": _tr("Wall")}
ATTACH_SIDE = {"left": _tr("Left"), "right": _tr("Right"), "same": _tr("Same")}
ATTACH_Z_MODE = {"relative": _tr("Relative"), "absolute": _tr("Absolute")}

ROOF_SLOPE_LID = {"sloped": _tr("Sloped"), "straight_filler": _tr("Straight + front filler")}

PLINTH_KIND = {"none": _tr("None", "plinth"), "plinth_front": _tr("Plinth panel"), "feet": _tr("Plastic feet")}

MOUNTING_PLATE = {"cross": _tr("Cross plate"), "linear": "Linear"}
DOOR_POSITION = {"overlay": _tr("Overlay"), "inset": _tr("Inset", "door")}

# material group of a single board (board_feature), sets its colour
BOARD_KIND = {"cabinet": _tr("Cabinet"), "front": "Front", "filler": _tr("Filler"),
              "back_panel": _tr("Back panel"), "plinth": _tr("Plinth"), "cover_panel": _tr("Outer side")}

# side / edge / position keys -> words in visible text and part names
SIDE_NAMES = {"left": _tr("left"), "right": _tr("right"), "front": _tr("front"), "back": _tr("back"),
           "top": _tr("top"), "bottom": _tr("bottom")}

# product names stay as labels
DRAWER_SYSTEM = {"finger_joint_actro": _tr("Dovetailed on Actro"), "arcitech": "ArciTech",
                 "innotech_atira": "InnoTech Atira", "avantech_you": "AvanTech YOU"}


# front of a compartment in the interior tree (None = open)
FRONT_KIND = {"door_left": _tr("Door left"), "door_right": _tr("Door right"), "door_pair": _tr("2 doors"),
              "drawer": _tr("Drawer"), "inner_drawer": _tr("Inner drawer")}
DOORS = ("door_left", "door_right", "door_pair")
DRAWERS = ("drawer", "inner_drawer")
# box construction of a drawer (behind_door: inner drawer behind a door,
# built like inner_drawer)
DRAWER_KIND = {"drawer": _tr("Built-in"), "inner_drawer": _tr("Inner")}
# connector types (connector_catalog.TYPES has their manufacturer data;
# product names stay as labels)
CONNECTOR_TYPE = {"dowel": _tr("Dowel"), "dowel_screw": _tr("Dowel + screw"), "biscuit": _tr("Lamello (biscuit)"),
                  "clamex_p": "Clamex P", "domino": "Domino", "minifix": "Minifix",
                  "cabineo": "Cabineo", "cabinet_connector_screw": _tr("Cabinet connector screw"),
                  "shelf_support_row": _tr("Shelf supports (hole row)"), "none": _tr("Without"),
                  "glue_only": _tr("Glue only")}
# Hettich Actro series (load class); value = short name
ACTRO_SERIES = {"none": _tr("– no Actro"), "XS": "XS – 10 kg", "L": "L – 40 kg", "XL": "XL – 70 kg"}



def items(group):
    """[(label, value)] for a combo box."""
    return [(_tr(label), value) for value, label in group.items()]


def label(group, value):
    return _tr(group.get(value, str(value)))
