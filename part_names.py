"""
part_names.py - Part ids (English, stored in the build list and in cabinet
data) and their German display names (D580 a, D581 a).

Labels stay German until the i18n step (S8). Code compares ids, never
display names; everything a person reads goes through name().
"""

import re
import i18n

_tr = i18n.translator("part_names")

# fixed ids -> German display name
NAMES = {
    "side_left": _tr("Left side"),
    "side_right": _tr("Right side"),
    "bottom": _tr("Bottom"),
    "top": _tr("Top"),
    "back_panel": _tr("Back panel"),
    "worktop": _tr("Worktop"),
    "end_panel_left": _tr("End panel left"),
    "end_panel_right": _tr("End panel right"),
    "cover_panel_left": _tr("Outer side left"),
    "cover_panel_right": _tr("Outer side right"),
    "filler_left": _tr("Filler left"),
    "filler_right": _tr("Filler right"),
    "filler_top": _tr("Filler top"),
    "front_filler_left": _tr("Front filler left"),
    "front_filler_right": _tr("Front filler right"),
    "front_filler_top": _tr("Front filler top"),
    "plinth_front": _tr("Plinth panel"),
    "plinth_left": _tr("Plinth panel left"),
    "plinth_right": _tr("Plinth panel right"),
    "plinth_back": _tr("Plinth panel back"),
    "plinth_feet": _tr("Plinth feet"),
    "rail_top_front": _tr("Rail front top"),
    "rail_top_back": _tr("Rail back top"),
    "rail_bottom_front": _tr("Rail front bottom"),
    "rail_bottom_back": _tr("Rail back bottom"),
    "drawer": _tr("Drawer"),
    "board": _tr("Board"),
    "corner_top_left": _tr("Corner top left"),
    "corner_top_right": _tr("Corner top right"),
    "corner_bottom_left": _tr("Corner bottom left"),
    "corner_bottom_right": _tr("Corner bottom right"),
}

# the piece over a roof-slope bend: id + SLOPE ("top_slope")
SLOPE = "_slope"

_SIDE = {"left": _tr("Left"), "right": _tr("Right")}

# numbered ids -> German display name
_PATTERNS = (
    (re.compile(r"^partition_(\d+)$"), lambda m: _tr("Partition {0}").format(m[1])),
    (re.compile(r"^fixed_shelf_(\d+)$"), lambda m: _tr("Divider board {0}").format(m[1])),
    (re.compile(r"^shelf_(\d+)$"), lambda m: _tr("Shelf {0}").format(m[1])),
    (re.compile(r"^loose_shelf_(\d+)_(\d+)$"), lambda m: _tr("Adjustable shelf {0} (compartment {1})").format(m[2], m[1])),
    (re.compile(r"^door_stop_(\d+)$"), lambda m: _tr("Door stop centre side (compartment {0})").format(m[1])),
    (re.compile(r"^worktop_(\d+)$"), lambda m: _tr("Worktop {0}").format(m[1])),
    (re.compile(r"^front_(\d+)_(left|right)$"), lambda m: _tr("Section {0} ({1})").format(m[1], _SIDE[m[2]][0])),
    (re.compile(r"^front_(\d+)_(\d+)$"), lambda m: _tr("Section {0} #{1}").format(m[1], m[2])),
    (re.compile(r"^front_(\d+)$"), lambda m: _tr("Section {0}").format(m[1])),
    (re.compile(r"^(?:(front_\d+(?:_\d+)?)_)?spacer_(\d+)_(left|right)$"),
     lambda m: _tr("Spacer {0} (drawer {1})").format(_SIDE[m[3]], m[2])),
)


def front_id(n):
    """Id of the n-th front section (1-based, tree order)."""
    return f"front_{n}"


def spacer_id(front, nr, side):
    """Spacer beside drawer nr; side "left"/"right"."""
    return f"{front}_spacer_{nr}_{side}" if front else f"spacer_{nr}_{side}"


# front panel piece -> kind word in the FreeCAD tree label
_FRONT_WORD = {"door": _tr("Door"), "drawer_front": _tr("Drawer", "front"), "inner_drawer_front": _tr("Inner drawer")}


def front_label(fid, piece=None):
    """Tree label of a front: "Section 2 – Door"."""
    word = _FRONT_WORD.get(piece)
    return f"{name(fid)} – {word}" if word else name(fid)


def name(pid):
    """Display name of a part id (UI language); unknown ids come back unchanged."""
    pid = str(pid or "")
    if pid.endswith(SLOPE):
        return name(pid[:-len(SLOPE)]) + _tr(" sloped")
    if pid in NAMES:
        return NAMES[pid]
    for rx, fn in _PATTERNS:
        m = rx.match(pid)
        if m:
            return fn(m)
    return pid


def base(pid):
    """Id without number, side and slope suffix: "partition_2" ->
    "partition", "side_left" -> "side", "front_3_1" -> "front"."""
    pid = str(pid or "")
    if pid.endswith(SLOPE):
        pid = pid[:-len(SLOPE)]
    if "spacer" in pid:
        return "spacer"
    pid = re.sub(r"(_\d+)+$", "", pid)
    pid = re.sub(r"_(\d+)_(left|right)$", "", pid)
    return re.sub(r"_(left|right|top|back|front)$", "", pid) if not pid.startswith(("rail_", "plinth_")) else pid
