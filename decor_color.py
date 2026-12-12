"""
decor_color.py - colour of a board from its decor (D423/D426, user
2026-11-25: "if a user enters that decor we know the color").

The table egger_dekore.json comes once from the EGGER Decorative
Collection 2026 (EDC2026): per decor number (e.g. "H1145") the mean colour
of its decor image (like Dekor::mittelfarbe in the Furnier-Planer) and the
structures from the decor poster. The images themselves don't belong in
the addon.

If the decor text holds a known number ("H1145 ST10 Bardolino Eiche"),
color() gives its colour; otherwise None (the part keeps its colour).
Pure, no FreeCAD.
"""

import json
import os
import re

_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "egger_dekore.json")
_table = None
_NUMBER = re.compile(r"\b([A-Z]\d{3,4})\b")


def table():
    """{number: {kind, color "#rrggbb", structures}} (read once)."""
    global _table
    if _table is None:
        try:
            with open(_PATH, encoding="utf-8") as f:
                _table = json.load(f).get("decors", {})
        except (OSError, ValueError):
            _table = {}
    return _table


def number(decor):
    """First known decor number in the text, else None. Lower case counts too
    ("h1145")."""
    t = table()
    for m in _NUMBER.finditer(str(decor or "").upper()):
        if m.group(1) in t:
            return m.group(1)
    return None


def suggestions():
    """Egger numbers with their structures for the decor field ("H1145 ST10"),
    so the text carries the number (color())."""
    out = []
    for n, d in sorted(table().items()):
        out += [f"{n} {s}" for s in d.get("structures") or ()] or [n]
    return out


def color(decor):
    """(r, g, b) in 0..1 for the decor number in the text, else None."""
    n = number(decor)
    if n is None:
        return None
    h = table()[n]["color"].lstrip("#")
    return tuple(round(int(h[i:i + 2], 16) / 255.0, 4) for i in (0, 2, 4))
