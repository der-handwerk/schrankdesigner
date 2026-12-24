"""
decor_color.py - colour of a board from its decor (D423/D426).

User 2026-12-24 (EGGER's picture terms): no maker data in the addon, only
the user's own. A decor's colour is the colour of the user's own decor of
that name (settings materials.own_decors, "color", chosen in the "Eigenes
Dekor" window), else None (the part keeps its colour).
Pure, no FreeCAD (the settings are read only when no colours are given).
"""

import re


def key(decor):
    """A decor name compared: lower case, single spaces; None without."""
    t = " ".join(str(decor or "").split()).lower()
    return t or None


def valid(color):
    return isinstance(color, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", color) is not None


def own_colors(own_decors=None):
    """{key: "#rrggbb"} of the own decors (from the settings without them)."""
    if own_decors is None:
        try:
            import settings
            import part_material
            own_decors = part_material.own_decors(settings.get)
        except Exception:
            return {}
    return {key(d["name"]): d["color"] for d in own_decors
            if isinstance(d, dict) and key(d.get("name")) and valid(d.get("color"))}


def own(decor, colors=None):
    """The colour of the own decor ("#rrggbb"), else None."""
    k = key(decor)
    c = (own_colors() if colors is None else colors).get(k) if k else None
    return c if valid(c) else None


def color(decor, colors=None):
    """(r, g, b) in 0..1 for the decor's own colour, else None."""
    h = own(decor, colors)
    if h is None:
        return None
    h = h.lstrip("#")
    return tuple(round(int(h[i:i + 2], 16) / 255.0, 4) for i in (0, 2, 4))
