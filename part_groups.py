"""
part_groups.py - Grouping of build-list parts: group key ("normalized"),
category and material default path, all from type, part_id and piece
(D581 a: labels stay German display text, code never reads them).

Pure data layer (no FreeCAD/Qt): parts_list, part_material, cabinet_svg,
commands and `python3 -m unittest` share these rules.
"""

import re

import part_names
import i18n

_tr = i18n.translator("part_groups")

# a part's own kind where its part_id does not tell it (drawer box parts,
# door lippings, front panels, hinge rows): "piece" in the build list
PIECES = ("drawer_side", "drawer_front_wall", "drawer_back_wall", "drawer_front_piece",
          "drawer_back_piece", "drawer_bottom", "door_lipping_side", "door_lipping_cross",
          "door", "drawer_front", "inner_drawer_front", "hardware", "grip_insert")

# rows without board size (counted in parts_list.hardware)
HARDWARE_TYPES = ("hardware_item", "connectors")

# group key -> German display name (stays German until S8)
NAMES = {
    "side": _tr("Side"),
    "bottom_top": _tr("Bottom/top"),
    "loose_shelf": _tr("Loose shelf"),
    "worktop": _tr("Worktop"),
    "end_panel": _tr("End panel"),
    "door_stop": _tr("Door stop centre side"),
    "fixed_shelf": _tr("Divider board"),
    "partition": _tr("Partition"),
    "back_panel": _tr("Back panel"),
    "plinth_foot": _tr("Plastic foot"),
    "filler": _tr("Filler"),
    "filler_top": _tr("Filler top"),
    "front_filler": _tr("Front filler"),
    "front_filler_top": _tr("Front filler top"),
    "door": _tr("Door"),
    "drawer_front": _tr("Drawer front"),
    "grip_insert": _tr("Grip insert"),
    "inner_drawer_front": _tr("Inner drawer front"),
    "lipping": _tr("Lipping"),
    "door_lipping_side": _tr("Door lipping side"),
    "door_lipping_cross": _tr("Door lipping cross"),
    "drawer_side": _tr("Drawer side"),
    "drawer_front_wall": _tr("Drawer front wall"),
    "drawer_back_wall": _tr("Drawer back wall"),
    "drawer_front_piece": _tr("Drawer front piece"),
    "drawer_back_piece": _tr("Drawer back piece"),
    "drawer_bottom": _tr("Drawer bottom"),
    "spacer": _tr("Spacer"),
    "hardware": _tr("Hardware"),
    "rail": _tr("Rail"),
}

# loose board ("New board", board_feature): its "Type / material" choice ->
# group key; the cut list shows the board's own name (user 2026-12-15)
BOARD_KEYS = {"cabinet": "board_cabinet", "front": "board_front", "filler": "board_filler",
              "back_panel": "board_back_panel", "plinth": "board_plinth",
              "cover_panel": "board_cover_panel"}

# part ids (without number/side/slope) that share one group
_BY_ID = (
    (re.compile(r"^side_(left|right)$"), "side"),
    (re.compile(r"^(bottom|top)$"), "bottom_top"),
    (re.compile(r"^(shelf_\d+|loose_shelf_\d+_\d+)$"), "loose_shelf"),
    (re.compile(r"^worktop(_\d+)?$"), "worktop"),
    (re.compile(r"^end_panel_(left|right)$"), "end_panel"),
    (re.compile(r"^door_stop_\d+$"), "door_stop"),
    (re.compile(r"^fixed_shelf_\d+$"), "fixed_shelf"),
    (re.compile(r"^partition_\d+$"), "partition"),
    (re.compile(r"^back_panel$"), "back_panel"),
    (re.compile(r"^plinth_feet$"), "plinth_foot"),
    # plinth panels and outer sides have their own material (D109 b, user 2026-12-07)
    (re.compile(r"^plinth_(front|back|left|right)$"), "plinth_panel"),
    (re.compile(r"^cover_panel_(left|right)$"), "cover_panel"),
    (re.compile(r"^filler_(left|right)$"), "filler"),
    (re.compile(r"^filler_top$"), "filler_top"),
    (re.compile(r"^front_filler_(left|right)$"), "front_filler"),
    (re.compile(r"^front_filler_top$"), "front_filler_top"),
    # rails (Traversen) are cut from the cabinet board (R2 point 4, user 2026-12-15)
    (re.compile(r"^rail_(top|bottom)_(front|back)$"), "rail"),
)

# category ids in display order, German display name, colour
CATEGORY_ORDER = ["cabinet", "back_panels", "plinth", "fillers", "cover_panels", "fronts", "cabinet_lipping",
                  "front_lipping", "drawers", "spacers", "hardware", "other"]
CATEGORY_NAMES = {
    "cabinet": _tr("Cabinet"),
    "back_panels": _tr("Back panels"),
    "plinth": _tr("Plinth"),
    "fillers": _tr("Fillers"),
    "cover_panels": _tr("Outer sides"),
    "fronts": _tr("Fronts"),
    "cabinet_lipping": _tr("Lipping cabinet"),
    "front_lipping": _tr("Lipping fronts"),
    "drawers": _tr("Drawers"),
    "spacers": _tr("Spacers"),
    "hardware": _tr("Hardware", "category"),
    "other": _tr("Other"),
}
CATEGORY_COLORS = {
    "cabinet": "#d0e8ff",
    "back_panels": "#e0d0ff",
    "plinth": "#d0f0e8",
    "fillers": "#fce8d0",
    "cover_panels": "#e8f0d8",
    "fronts": "#d0ffd8",
    "cabinet_lipping": "#fff3cc",
    "front_lipping": "#ffe0cc",
    "drawers": "#d8f0ff",
    "spacers": "#f0e0d0",
    "hardware": "#f0d0f0",
    "other": "#e8e8e8",
}

_CATEGORY = {
    "cabinet": ("side", "bottom_top", "loose_shelf", "worktop", "end_panel", "door_stop",
                "fixed_shelf", "partition", "rail", "board_cabinet"),
    "back_panels": ("back_panel", "board_back_panel"),
    "plinth": ("plinth_foot", "plinth_panel", "board_plinth"),
    "cover_panels": ("cover_panel", "board_cover_panel"),
    "fillers": ("filler", "filler_top", "front_filler", "front_filler_top", "board_filler"),
    "fronts": ("door", "drawer_front", "board_front", "grip_insert"),
    "cabinet_lipping": ("lipping",),
    "front_lipping": ("door_lipping_side", "door_lipping_cross"),
    # the inner drawer front stand-in (no drawer system set) is what the
    # drawer box front wall is with one (R2 point 4, user 2026-12-15)
    "drawers": ("drawer_side", "drawer_front_wall", "drawer_back_wall", "drawer_front_piece",
                "drawer_back_piece", "drawer_bottom", "inner_drawer_front"),
    "spacers": ("spacer",),
    "hardware": ("hardware",),
}
_KEY_CATEGORY = {k: c for c, keys in _CATEGORY.items() for k in keys}


def normalized(p):
    """Group key of a build-list part: parts with the same key and size
    are one row in the cut list. Parts without a group keep their id."""
    if not isinstance(p, dict):
        return ""
    if p.get("piece"):
        return str(p["piece"])
    typ = p.get("type")
    if typ in HARDWARE_TYPES:
        return "hardware"
    if typ == "lipping":
        return "lipping"
    if typ == "spacer":
        return "spacer"
    if typ == "board":
        return BOARD_KEYS.get(str(p.get("board_kind") or ""), "board_cabinet")
    pid = str(p.get("part_id") or "")
    if pid.endswith(part_names.SLOPE):
        pid = pid[:-len(part_names.SLOPE)]
    for rx, key in _BY_ID:
        if rx.match(pid):
            return key
    return pid


def is_board(key):
    """Group key of a loose board (its row shows the board's own name)."""
    return str(key or "").startswith("board_")


def name(key):
    """German display name of a group key."""
    if is_board(key):
        return _tr("Board")
    return NAMES.get(key) or part_names.name(key)


def category(key):
    """Category id of a group key ("other" when it has none)."""
    return _KEY_CATEGORY.get(key, "other")


def category_name(cat):
    return CATEGORY_NAMES.get(cat, cat)


# material default per category: path in the settings / project
MATERIAL_PATHS = {
    "cabinet": "materials.cabinet",
    "back_panels": "materials.back_panels",
    "fronts": "materials.fronts",
    "fillers": "materials.fillers",
    "plinth": "materials.plinth",
    "cover_panels": "materials.cover_panels",
}


def material_path(key):
    """Group key -> settings path of its default material, or None
    (hardware, other, lippings, plinth)."""
    cat = category(key)
    if key == "plinth_foot":
        return None              # plastic feet: no board
    if cat == "drawers":
        return "materials.drawer_bottom" if key == "drawer_bottom" else "materials.drawers"
    if key in ("front_filler", "front_filler_top"):
        # own row on the Material page (user 2026-12-22, M1)
        return "materials.front_fillers"
    if cat == "spacers":
        # like the drawer frame, default solid wood (user 2026-11-15)
        return "materials.drawers"
    return MATERIAL_PATHS.get(cat)
