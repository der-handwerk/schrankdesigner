"""
hettich_systems.py - Hettich drawer systems with metal box sides (D314 a,
user 2026-11-22): ArciTech, InnoTech Atira, AvanTech YOU. The box sides are
hardware (not in the cut list); bottom and back (wood) are cut, the front
as before.

Values from the Hettich assembly instructions (MTA sheets):
  ArciTech        MTA_934962600 p. 1-2
  InnoTech Atira  MTA_921842002 p. 1-2 (wood back, H70)
  AvanTech YOU    MTA_926400706 p. 1-3
LB = clear width of the cabinet, NL = nominal length, KD = thickness of the
cabinet side, EB per KD from the table in the instructions.

Runner holes (reading of the drawings, to be checked): front 37 from the
cabinet front edge, then 32; the rear group b1 from the first hole (b1 per
NL from the table), then 32. Height of the hole row above the shelf:
ArciTech 33, AvanTech YOU 38, InnoTech Atira (Quadro V6) 37.

Pure (no FreeCAD), unit tested (tests/test_hettich.py).
"""
import choices
import i18n

_tr = i18n.translator("hettich_systems")

FINGER_JOINTED = "finger_joint_actro"
SYSTEMS_NAMES = list(choices.DRAWER_SYSTEM)

_EB_ARCITECH = {16: 15.0, 18: 13.0, 19: 12.0}
_EB_INNOTECH = {16: 12.5, 18: 10.5, 19: 9.5}
# A = gap from cabinet side to the outside of the box side (p. 2, ArciTech + InnoTech)
_A_SIDE = {16: 23.0, 18: 21.0, 19: 20.0}

SYSTEMS = {
    "arcitech": {
        "heights": {94: 84.5, 126: 116.5, 186: 176.0, 218: 208.0, 250: 240.0, 282: 272.0},
        "b1": {270: 128, 300: 160, 350: 192, 400: 192, 450: 192, 500: 224, 550: 256, 650: 288},
        "bottom": lambda lb, nl, eb: (nl - 24.5, lb - 2 * eb - 52.5),
        "back_panel": lambda lb, eb: lb - 2 * eb - 64.0,
        "eb": _EB_ARCITECH,
        "a": _A_SIDE,
        "hole_height": 33.0,
        "runner": "Actro 5D",
    },
    "innotech_atira": {
        "heights": {70: 65.5},
        "b1": {260: 160, 310: 160, 350: 160, 420: 224, 470: 256, 520: 256},
        "bottom": lambda lb, nl, eb: (nl + 10.0, lb - 2 * eb - 51.5),
        "back_panel": lambda lb, eb: lb - 2 * eb - 63.0,
        "eb": _EB_INNOTECH,
        "a": _A_SIDE,
        "hole_height": 37.0,
        "runner": "Quadro V6",
    },
    "avantech_you": {
        "heights": {101: 54.0, 139: 92.0, 187: 140.5, 251: 204.5},
        "b1": {270: 160, 300: 160, 350: 224, 400: 224, 450: 256, 500: 256, 550: 256, 600: 256, 650: 256},
        "bottom": lambda lb, nl, eb: (nl - 21.0, lb - 24.0),
        "back_panel": lambda lb, eb: lb - 24.0,
        "eb": None,
        "a": {16: 6.0, 18: 6.0, 19: 6.0},
        "box_side": 14.0,          # p. 2: box side 14 wide, inside 20 from the cabinet side
        # p. 2: runner under the bottom, 1.25 above the shelf, 14.5 high
        "bottom_z": 15.75,
        "hole_height": 38.0,
        "runner": "Actro YOU",
    },
}

BOTTOM_THICKNESS = 16.0
BACK_PANEL_THICKNESS = 16.0
BOX_SIDE_THICKNESS = 16.0          # placeholder for 3D (box side + runner)


def is_hettich(system):
    return system in SYSTEMS


def eb(system, kd):
    """Fitting size EB per side thickness KD (nearest table value)."""
    tab = SYSTEMS[system]["eb"]
    if not tab:
        return 0.0
    k = min(tab, key=lambda x: abs(x - float(kd)))
    return tab[k]


def heights(system):
    return sorted(SYSTEMS[system]["heights"])


def nominal_lengths(system):
    return sorted(SYSTEMS[system]["b1"])


def height_for(system, space):
    """Highest box side height that fits into space; None if none."""
    fitting = [h for h in heights(system) if h <= space + 0.05]
    return max(fitting) if fitting else None


def nl_for(system, nl_wish, depth_max=None):
    """Longest nominal length <= wish (and <= depth_max); else the shortest."""
    list_ = nominal_lengths(system)
    limit = min(nl_wish, depth_max) if depth_max else nl_wish
    fitting = [n for n in list_ if n <= limit + 0.05]
    return max(fitting) if fitting else None


def bottom(system, lb, nl, kd):
    """(length, width, thickness) of the bottom."""
    l, b = SYSTEMS[system]["bottom"](float(lb), float(nl), eb(system, kd))
    return round(l, 1), round(b, 1), BOTTOM_THICKNESS


def back_panel(system, lb, h, kd):
    """(width, height, thickness) of the wooden back for box side height h."""
    b = SYSTEMS[system]["back_panel"](float(lb), eb(system, kd))
    return round(b, 1), SYSTEMS[system]["heights"][h], BACK_PANEL_THICKNESS


def box_side_x(system, lb, nl, kd):
    """(outer, inner) of the box side from the cabinet inner face: outer = gap A,
    inner = edge of the bottom (ArciTech/InnoTech) or A + 14 (AvanTech, the
    bottom lies under the box side there)."""
    sy = SYSTEMS[system]
    tab = sy["a"]
    a = tab[min(tab, key=lambda x: abs(x - float(kd)))]
    if sy.get("box_side"):
        return a, a + sy["box_side"]
    _l, b, _d = bottom(system, lb, nl, kd)
    return a, (float(lb) - b) / 2.0


def bottom_z(system):
    """Underside of the box bottom above the shelf."""
    return SYSTEMS[system].get("bottom_z", 2.0)


def runner_profile(system, lb, nl, kd):
    """Runner placeholder in cross section: [(x0, x1, z0, z1)], x from the
    cabinet inner face inwards, z from the shelf (p. 2 of the instructions).
    ArciTech/InnoTech: low in gap A, a foot under the box side; AvanTech:
    under the bottom up to under the box side."""
    za, zi = box_side_x(system, lb, nl, kd)
    lh = hole_height(system)
    if SYSTEMS[system].get("box_side"):
        return [(0.0, 3.0, 1.25, lh + 10.0), (0.0, zi + 10.0, 1.25, bottom_z(system))]
    return [(0.0, za, 0.0, lh + 10.0), (0.0, zi, 0.0, bottom_z(system))]


def holes_y(system, nl):
    """y of the runner holes from the cabinet front edge."""
    b1 = SYSTEMS[system]["b1"][nl]
    return [37.0, 69.0, 37.0 + b1, 37.0 + b1 + 32.0]


def hole_height(system):
    """Height of the hole row above the shelf (underside of the drawer)."""
    return SYSTEMS[system]["hole_height"]


def hardware_text(system, h, nl):
    return _tr("Hettich {0} H{1} NL{2} (side walls + {3})").format(
        choices.DRAWER_SYSTEM[system], h, nl, SYSTEMS[system]['runner'])
