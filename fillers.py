"""
fillers.py - which filler sits where? (UI/UX D21, user 2026-11-08:
"we have 2 different passleisten and frontpassleisten, and they can be
different on the side or/and the top").

Each place (left, right, top) has its own kind: none, filler or front
filler - stored in FillerKindLeft/-Right/-Top (created by CabinetFeature).
The old model (one filler kind + on/off per place) is removed (F4); a
missing property counts as "none".

Deliberately without FreeCAD import: builder, chain and dialog read the
same rule.
"""
import choices

POSITIONS = ("left", "right", "top")
# property of the filler kind / corner allowance per position
KIND_PROP = {"left": "FillerKindLeft", "right": "FillerKindRight", "top": "FillerKindTop"}
CORNER_ALLOWANCE_PROP = {"left": "FillerCornerAllowanceLeft", "right": "FillerCornerAllowanceRight"}
TYPES = tuple(choices.FILLER_KIND)


def typ(obj, pos):
    """Kind at pos ("left"/"right"/"top")."""
    t = str(getattr(obj, KIND_PROP[pos], "none") or "none")
    if t not in TYPES:
        return "none"
    if pos == "top" and t != "none":
        # with a worktop no filler on top, no front filler either (user
        # 2026-11-20); only on the sloped piece of a cabinet cut at the corner
        # (user 2026-11-21)
        import worktop
        if worktop.covered(obj) and not strip_on_slope(obj):
            return "none"
    return t


def strip_on_slope(obj):
    """Corner under the slope cut left/right: there a strip may sit on top
    with a worktop (only the sloped piece)."""
    try:
        import roof_slope
        return roof_slope.free(obj, with_strip=False) == "sideways"
    except Exception:
        return False


def at(obj, pos, kind):
    """Is there a filler of this kind at pos?"""
    return typ(obj, pos) == kind


def all_(obj):
    """{pos: kind} for all three places."""
    return {pos: typ(obj, pos) for pos in POSITIONS}
