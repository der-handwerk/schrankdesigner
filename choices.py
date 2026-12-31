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
# grips (grips.py, user 2026-12-20)
GRIP_KIND = {"none": _tr("None"), "edge": _tr("At the edge"), "round": _tr("Round")}
GRIP_EDGE = {"top": _tr("Top"), "bottom": _tr("Bottom"), "left": _tr("Left"), "right": _tr("Right")}
GRIP_LEAD = {"45": "45°", "90": "90°", "s": _tr("S-curve")}
GRIP_CORNER = {"top_left": _tr("Top left"), "top_right": _tr("Top right"),
               "bottom_left": _tr("Bottom left"), "bottom_right": _tr("Bottom right")}
MEASURE_REF = {"clear": _tr("Clear dimension"), "carcass": _tr("From the cabinet edge")}
# direction of a part on a sheet with grain (user 2026-12-23): a direction
# first, "any" (stored "none") = the part may turn (hidden parts, saves sheet)
GRAIN_EDGE = {"along": _tr("Along"), "across": _tr("Across"), "none": _tr("Any (may turn)")}
GRAIN_BACK = {"vertical": _tr("Vertical"), "horizontal": "Horizontal", "none": _tr("Any (may turn)")}
GRAIN_PLINTH = {"horizontal": "Horizontal", "vertical": _tr("Vertical"), "none": _tr("Any (may turn)")}
# decor of the cabinet front edge (user 2026-12-23): like the board, like the
# fronts, or a decor from the list (material_page.FrontEdgeBox)
EDGE_FRONT = {"board": _tr("like the board"), "fronts": _tr("like the fronts")}
GRAIN_FRONT = {"vertical": _tr("Vertical"), "horizontal": "Horizontal"}

FILLER_KIND = {"none": _tr("None"), "filler": _tr("Filler"), "front_filler": _tr("Front filler")}

MOUNTING = {"floor": _tr("Floor"), "wall": _tr("Wall")}
ATTACH_SIDE = {"left": _tr("Left"), "right": _tr("Right"), "same": _tr("Same")}
ATTACH_Z_MODE = {"relative": _tr("Relative"), "absolute": _tr("Absolute")}

ROOF_SLOPE_LID = {"sloped": _tr("Sloped"), "straight_filler": _tr("Straight + front filler")}

PLINTH_KIND = {"none": _tr("None", "plinth"), "plinth_front": _tr("Plinth panel"), "feet": _tr("Plastic feet")}
# how the worktop is made (worktop_make.py, user 2026-12-22)
WORKTOP_MAKE = {"board": _tr("Board with edge band"), "catalog": _tr("Worktop (catalog)"),
                "glued_panel": _tr("Glued panel (bought)"), "solid_glued": _tr("Solid wood, glued up")}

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
CONNECTOR_TYPE = {"dowel_screw": _tr("Dowel / screw"), "biscuit": _tr("Lamello (biscuit)"),
                  "clamex_p": "Clamex P", "domino": "Domino", "minifix": "Minifix",
                  "cabineo": "Cabineo", "cabinet_connector_screw": _tr("Cabinet connector screw"),
                  "shelf_support_row": _tr("Shelf supports (hole row)"), "none": _tr("Without"),
                  "glue_only": _tr("Glue only")}
# parts of "Dowel / screw" (connector_catalog.FAMILY): the type the build
# works with, by the tick boxes; names on drawings and in the hardware list
CONNECTOR_PART = {"dowel": _tr("Dowel"), "screw": _tr("Screw")}
# Hettich Actro series (load class); value = short name
ACTRO_SERIES = {"none": _tr("– no Actro"), "XS": "XS – 10 kg", "L": "L – 40 kg", "XL": "XL – 70 kg"}



def items(group):
    """[(label, value)] for a combo box."""
    return [(_tr(label), value) for value, label in group.items()]


def label(group, value):
    return _tr(group.get(value, str(value)))
