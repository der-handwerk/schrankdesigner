"""
rails.py - what sits at the top (top panel) or bottom (bottom panel) of a
cabinet: a board, rails or nothing (round T, user 2026-11-11).

One source for the inner space (compute_ia_bounds), fronts (door like on a
board, D114) and connectors (own corners per rail, D116). The geometry
itself is still built by GeometryBuilder._traverse_shapes; the part names
("Traverse vorne OB" etc.) must match it.

Deliberately without FreeCAD import.
"""

RAILS_TYPES = ("two_rails", "rail_front", "rail_back")


def zone(obj, top):
    """Top panel (top=True) or bottom panel of the cabinet:
    {"type", "thickness", "height", "parts"}.
    height = how far the zone reaches from the outer edge into the cabinet
    (front view): board = thickness, rail on edge = its width, nothing = 0.
    parts = [{"part_id", "position" ("front"/"back"/None), "upright",
    "height"}] - the boards that sides and partitions join."""
    p = "Top" if top else "Bottom"
    s = float(getattr(obj, "CabinetThickness", 19) or 19)
    typ = str(getattr(obj, p + "Kind", "board"))
    thickness = float(getattr(obj, p + "Thickness", s) or s)
    if typ == "board":
        name = "top" if top else "bottom"
        return {"type": typ, "thickness": thickness, "height": thickness,
                "parts": [{"part_id": name, "position": None, "upright": False, "height": thickness}]}
    parts = []
    if typ in RAILS_TYPES:
        short = "OB" if top else "UB"
        for location, k in (("front", "Front"), ("back", "Back")):
            if typ == "rail_front" and location == "back":
                continue
            if typ == "rail_back" and location == "front":
                continue
            width = float(getattr(obj, f"{p}Rail{k}Width", 0) or 0)
            if width <= 0:
                continue
            on_edge = str(getattr(obj, f"{p}Rail{k}Orient", "flat")) == "on_edge"
            parts.append({"part_id": f"rail_{'top' if top else 'bottom'}_{location}", "position": location,
                          "upright": on_edge, "height": width if on_edge else thickness})
    return {"type": typ, "thickness": thickness,
            "height": max([t["height"] for t in parts], default=0.0), "parts": parts}


def is_bottom(part_id):
    """Is the board at the bottom (bottom panel, lower rail)? Its inner face
    then points up."""
    return part_id == "bottom" or str(part_id).startswith("rail_bottom_")


def is_top(part_id):
    return part_id == "top" or str(part_id).startswith("rail_top_")


def corner_basis(joint_id):
    """Corner id without the rail suffix: "corner_top_left#front" -> "corner_top_left"."""
    return str(joint_id).split("#", 1)[0]
