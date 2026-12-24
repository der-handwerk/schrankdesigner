"""
cabinet_kinds.py - the three kinds of cabinet and their own defaults
(plan schrankdesigner-library.md, D71 a, D73 a-D75 a, user 2026-12-04/05).

A base cabinet, a tall cabinet and a wall cabinet are built from the same
general settings (materials, thicknesses, doors, drawers, connectors ...).
What differs per kind lives in settings.json under cabinet_kinds.<kind>:

    width, height, depth   start sizes of a new cabinet
    top_kind               top panel: rails on a base cabinet, a board else
    visible_edges.top/bottom
                           band the edges you see at the cabinet's top /
                           bottom: the sides' bottom (top) edges where the
                           sides run through, the bottom (top) panel's ends
                           where it runs through. A wall cabinet shows its
                           bottom edges, so it bands them by default.

The general edge flags (edge_band.back/top/bottom.active, every panel) and
kind, decor and thickness of the band stay general (edge_band.*).

A cabinet's kind is not stored: it follows from AttachMounting (wall =
hangs) and KitchenKind (tall), like model.kitchen_kind.

Pure apart from settings.get (unit tested without FreeCAD).
"""

KINDS = ("base", "tall", "wall")
SECTION = "cabinet_kinds"

# model.kitchen_kind's names -> kind id
_FROM_KITCHEN = {"under": "base", "high": "tall", "wall": "wall"}

# cabinet property -> key in cabinet_kinds.<kind>
START = {"Width": "width", "Height": "height", "Depth": "depth", "TopKind": "top_kind"}


def kind_of(values):
    """base | tall | wall of a cabinet (an object or a {prop: value} dict)."""
    if not isinstance(values, dict):
        values = {p: getattr(values, p, None) for p in ("AttachMounting", "KitchenKind")}
    import model
    return _FROM_KITCHEN[model.kitchen_kind(values)]


def _kind(kind):
    return kind if kind in KINDS else "base"


def path(kind, key):
    """Settings path of a kind value, e.g. path("wall", "depth")."""
    return f"{SECTION}.{_kind(kind)}.{key}"


def get(kind, key, getter=None):
    if getter is None:
        import settings
        getter = settings.get
    return getter(path(kind, key))


def start_values(kind, getter=None):
    """{prop: value} a new cabinet of this kind starts with (on top of the
    field table): sizes and top kind; a wall cabinet has no plinth and is
    marked as hanging, a tall one as tall."""
    out = {}
    for prop, key in START.items():
        v = get(kind, key, getter)
        if v is not None:
            out[prop] = v
    kind = _kind(kind)
    out["KitchenKind"] = "tall" if kind == "tall" else "base"
    if kind == "wall":
        out["AttachMounting"] = "wall"
        out["PlinthKind"] = "none"
    return out


def visible_edges(kind, getter=None):
    """{"top": bool, "bottom": bool}: band the edges you see at the top /
    bottom of a cabinet of this kind (on top of the general edge flags)."""
    return {k: bool(get(kind, "visible_edges." + k, getter)) for k in ("top", "bottom")}


def _side_free(panel_kind, corner):
    """A side's top/bottom edge is seen when the top/bottom panel doesn't run
    through there (same rule as geometry_builder._side_z_free)."""
    return not (panel_kind != "none" and corner != "side_through")


def _end_free(corner):
    """The end of the top/bottom panel is seen when it runs through there
    (geometry_builder._bottom_x_free)."""
    return corner != "side_through"


def visible_bands(values, getter=None):
    """{(part, edge): "top" | "bottom"}: the cabinet panel edges this cabinet's
    kind bands because you see them at its top / bottom (visible_edges). The
    value names the edge band setting (edge_band.top / .bottom) that gives
    thickness, kind and decor. Edge names as in edge_band.CABINET_PARTS (on
    the top and bottom panel "top" is the right end, "bottom" the left end)."""
    if not isinstance(values, dict):
        values = {p: getattr(values, p, None) for p in _VALUE_PROPS}
    vis = visible_edges(kind_of(values), getter)
    return outer_bands(values, vis["top"], vis["bottom"])


def outer_bands(values, top, bottom):
    """{(part, edge): "top" | "bottom"}: the panel edges on the outside of
    the cabinet's top / bottom corners (user 2026-12-23, "Oben" / "Unten"):
    a panel that runs through bands its two ends, sides that run through
    band their end. Only the faces asked for (top, bottom: bool)."""
    if not isinstance(values, dict):
        values = {p: getattr(values, p, None) for p in _VALUE_PROPS}
    vis = {"top": bool(top), "bottom": bool(bottom)}
    v = lambda p: str(values.get(p) or "")
    out = {}
    for where, panel in (("bottom", "Bottom"), ("top", "Top")):
        if not vis[where]:
            continue
        kind = v(panel + "Kind") or "board"
        for side, lr in (("side_left", "Left"), ("side_right", "Right")):
            if _side_free(kind, v(f"CornerJoint{panel}{lr}")):
                out[(side, where)] = where
        if kind == "board":
            if _end_free(v(f"CornerJoint{panel}Right")):
                out[(where, "top")] = where
            if _end_free(v(f"CornerJoint{panel}Left")):
                out[(where, "bottom")] = where
    return out


_VALUE_PROPS = ("AttachMounting", "KitchenKind", "TopKind", "BottomKind",
                "CornerJointTopLeft", "CornerJointTopRight",
                "CornerJointBottomLeft", "CornerJointBottomRight")


# ── the sketch on the settings page (kinds_sketch.py, D78 a) ─────────────

def geometry(v):
    """What the sketch shows, in mm, from v(path) (the dialog's values).
    Returns {"kinds": {kind: {w, h, d, z, top, rail, edges}}, "plinth", "plinth_kind",
    "plinth_setback", "worktop", "worktop_height", "top_edge", "hang_bottom",
    "follows", "follows_wall"}. z = bottom edge above the floor."""
    num = lambda p: float(v(p) or 0.0)
    follows = bool(v("kitchen.follows"))
    plinth_kind = str(v("plinth.type") or "none")
    plinth = {"plinth_front": num("plinth.height"), "feet": num("plinth.foot_height")}.get(plinth_kind, 0.0)
    worktop = num("worktop.thickness")
    wh, te = num("kitchen.worktop_height"), num("kitchen.top_edge")
    hang_bottom = wh + num("kitchen.hang_distance")
    follows_wall = follows and v("kitchen.hang_mode") == "both_edges"
    out = {}
    for kind in KINDS:
        p = f"{SECTION}.{kind}."
        k = {"w": num(p + "width"), "h": num(p + "height"), "d": num(p + "depth"),
             "top": str(v(p + "top_kind") or "board"),
             # one rail width for every kind (only the base cabinet has the field, D87 a)
             "rail": num(SECTION + ".base.rail_width"),
             "edges": {e: bool(v(p + "visible_edges." + e)) for e in ("top", "bottom")}}
        if kind == "wall":
            k["z"] = hang_bottom
            if follows_wall:
                k["h"] = te - hang_bottom
        else:
            k["z"] = plinth
            if follows and kind == "base":
                k["h"] = wh - plinth - worktop
            elif follows:
                k["h"] = te - plinth
        k["h"] = max(k["h"], 1.0)
        out[kind] = k
    return {"kinds": out, "plinth": plinth, "plinth_kind": plinth_kind,
            "plinth_setback": num("plinth.setback"), "worktop": worktop,
            "worktop_height": wh, "top_edge": te, "hang_bottom": hang_bottom,
            "follows": follows, "follows_wall": follows_wall}


# field path -> the dimension / part it highlights
def target(path):
    """The highlight id of a field path, or None."""
    parts = path.split(".")
    if parts[0] == "cabinet_kinds" and len(parts) >= 3:
        return ".".join(parts[1:])            # "base.width", "wall.visible_edges.bottom"
    if parts[0] == "kitchen" and parts[1] in ("worktop_height", "top_edge", "hang_distance"):
        return parts[1]
    return None
