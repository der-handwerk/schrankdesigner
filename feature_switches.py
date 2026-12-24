"""
feature_switches.py - switch per feature for the releases (D281, user
2026-11-17).

------------------------------------------------------------------------
EN: SchrankDesigner is released step by step. Some features are already
in the code but switched off below. You may switch them on for yourself:
it is allowed. Please keep it quiet online (no posts, videos or guides
about hidden features) until they are released. Thank you!

DE: SchrankDesigner erscheint Schritt fuer Schritt. Manche Funktionen
stehen schon im Code, sind unten aber aus. Du darfst sie fuer dich
einschalten, das ist erlaubt. Bitte sprich online nicht darueber (keine
Beitraege, Videos oder Anleitungen zu versteckten Funktionen), bis sie
erscheinen. Danke!
------------------------------------------------------------------------

To switch on for yourself: in <FreeCAD user folder>/SchrankDesigner/
feature_switches.json e.g. {"room": true}. This wins over STANDARD.

Per feature: name, the commands in toolbar and menu, on or off. Whatever
else a feature shows (fields in the editor) asks at() itself.
"""

import json
import os
import i18n

_tr = i18n.translator("feature_switches")

# Name, commands, default (on/off) per feature. Change here before a
# release. R1 (D334-D340, user 2026-12-13): cabinet editor + simple cut
# list; R2 (0.2.0, 2026-12-17): worktop/fillers/attach on; R3 (0.2.4, user
# 2026-12-24): drawings/material/cutting plan on. Still off: R4 connectors/cut-outs, R5 room, R6 planner; single drawer, appliance
# space and single board stay private.
FUNCTIONS = {
    "drawer": (_tr("Drawer"), ["SchrankDesigner_DrawerNew", "SchrankDesigner_DrawerEdit"], False),
    "appliance_space":    (_tr("Appliance space"), ["SchrankDesigner_ApplianceSpaceNew", "SchrankDesigner_ApplianceSpaceEdit"], False),
    "board":      (_tr("Single board"), ["SchrankDesigner_BoardNew", "SchrankDesigner_BoardEdit"], False),
    "attach":   (_tr("Cabinets side by side"), ["SchrankDesigner_CabinetAttach", "SchrankDesigner_CabinetMove"], True),
    # no own command: 'Over the whole row' in the editor does it, also around a corner (user 2026-12-20)
    "worktop": (_tr("Worktop over several cabinets"), [], True),
    "room":        (_tr("Room and roof slopes"), ["SchrankDesigner_RoofSlope"], False),
    "cutting":   (_tr("Cut list"), ["SchrankDesigner_CutList"], True),
    "drawings":   (_tr("Drawings"), ["SchrankDesigner_Svg", "SchrankDesigner_OverallSvg"], True),
    # off until the Planer goes live (16.01.2027, user 2026-12-12); feedback stays on
    "planner":     (_tr("Send to Furnier-Planer"), ["SchrankDesigner_PlannerSend"], False),
    # without own commands: only rows, buttons, tabs and settings pages in
    # the editor (concept 2026-11-23, D334 b); everything is always built
    "fillers": (_tr("Fillers"), [], True),
    "material":    (_tr("Material, decor, grain"), [], True),
    "cutting_plan": (_tr("Cutting plan"), [], True),
    # leftovers + edge band in stock (user 2026-12-22): not in R3, own switch
    # until it is proven in the workshop; needs cutting_plan too
    "stock": (_tr("Stock (leftovers, edge band)"), [], False),
    # material catalogs of makers and dealers (plan material-katalog.md, user
    # 2026-12-22): off until released; needs material too
    "catalog": (_tr("Material catalogs"), [], False),
    # HPL or veneer on a board ("Belag", plan material-katalog.md H, user
    # 2026-12-24): off until the user has clicked it through; needs material
    "layers": (_tr("HPL and veneer on boards"), [], False),
    "connectors":   (_tr("Set up connectors"), [], False),
    "cut_outs": (_tr("Cut-outs"), [], False),
    # grips on doors and drawer fronts (plan rahmentuer-griffe.md, user 2026-12-20): prototype, off
    "grips": (_tr("Grips"), [], False),
}

_FILE = "feature_switches.json"


_keep = {"stamp": None, "values": {}}


def _own():
    """Own switches from feature_switches.json (missing: none). Remembered until
    the file changes (the editor asks often while building)."""
    try:
        import storage
        path = os.path.join(storage.root(), _FILE)
        stamp = os.stat(path).st_mtime_ns
        if stamp == _keep["stamp"]:
            return _keep["values"]
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        values = {k: bool(v) for k, v in data.items() if k in FUNCTIONS}
        _keep.update(stamp=stamp, values=values)
        return values
    except (OSError, ValueError, AttributeError):
        return {}


def at(key, own=None):
    """Is the feature on? Unknown keys are on."""
    if key not in FUNCTIONS:
        return True
    own = _own() if own is None else own
    return own.get(key, FUNCTIONS[key][2])


def command_at(name, own=None):
    """A command is on if its feature is on (no feature: on)."""
    own = _own() if own is None else own
    for key, (_n, commands, _s) in FUNCTIONS.items():
        if name in commands:
            return at(key, own)
    return True


def filter_(list_, own=None):
    """Toolbar/menu without the commands of features that are off; no double
    or edge separators."""
    own = _own() if own is None else own
    out = []
    for name in list_:
        if name == "Separator":
            if out and out[-1] != "Separator":
                out.append(name)
        elif command_at(name, own):
            out.append(name)
    while out and out[-1] == "Separator":
        out.pop()
    return out
