"""
shape_projection.py - real edge projection for SVG drawings (front, side
and top view) WITHOUT creating TechDraw document objects.

Uses `TechDraw.projectEx()` - the same HLR engine (hidden line removal)
`TechDraw::DrawViewPart` uses internally, but as a pure, stateless
function: no DrawPage/DrawView/template, no GUI, no risk of orphan objects
(see the git history of TechDrawBuilder.py). It shows EVERYTHING that
really exists in the shape (sides, panels, partitions, doors, any interior
structure) - no rebuilding of single features in drawing code, unlike the
purely parametric approach (cup hinge pilot), which needs its own position
maths per feature.

Confirmed by a headless test: `projectEx()` splits visibility per edge
segment (not only per part) - e.g. a loose shelf at one height can be
partly visible and partly hidden (at another X), sorted correctly into V
and H.

Coordinates: `projectEx()` returns its OWN 2D basis per view direction,
chosen inside FreeCAD (output points always flattened to Z=0, X/Y = some
combination of the original axes depending on the direction). For the 3
directions used here it was found empirically (a simple box projected,
known corners compared with original coordinates) and is fixed:
  - front (looking along −Y) and side (looking along −X): (u,v) = (out.y, −out.x)
  - top   (looking along +Z):                             (u,v) = (out.x, out.y)
A new view direction needs this found empirically again (test script:
project a simple Part.makeBox(), compare corners) - it can't be derived
from the direction without knowing FreeCAD's internal convention.
"""

import FreeCAD

FRONT_DIRECTION = FreeCAD.Vector(0, -1, 0)
SIDE_DIRECTION = FreeCAD.Vector(-1, 0, 0)
TOP_DIRECTION = FreeCAD.Vector(0, 0, 1)


def _front_side_transform(p):
    return (p.y, -p.x)


def _top_transform(p):
    return (p.x, p.y)


_TRANSFORMS = {"front": _front_side_transform, "side": _front_side_transform, "top": _top_transform}
_DIRECTIONS = {"front": FRONT_DIRECTION, "side": SIDE_DIRECTION, "top": TOP_DIRECTION}


def project_view(shape, view_name):
    """Projects shape for view_name ('front'/'side'/'top').
    Returns (visible_segments, hidden_segments, (u_min,u_max,v_min,v_max)).
    Each segment a (u1,v1,u2,v2) tuple, RAW - not yet relative to a view
    centre (the caller does that, like svg_builder.View)."""
    import TechDraw
    transform = _TRANSFORMS[view_name]
    direction = _DIRECTIONS[view_name]
    result = TechDraw.projectEx(shape, direction)
    visible, hidden = result[0], result[5]

    def segments(compound):
        segs = []
        for e in compound.Edges:
            # All edges in this project are straight (only flat board parts) - vertexes
            # are enough, no curve discretisation needed.
            pts = [transform(v.Point) for v in e.Vertexes]
            for i in range(len(pts) - 1):
                segs.append((pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1]))
        return segs

    vis_segs = segments(visible)
    hid_segs = segments(hidden)

    all_segs = vis_segs + hid_segs
    if not all_segs:
        return vis_segs, hid_segs, (0.0, 0.0, 0.0, 0.0)
    us = [s[0] for s in all_segs] + [s[2] for s in all_segs]
    vs = [s[1] for s in all_segs] + [s[3] for s in all_segs]
    return vis_segs, hid_segs, (min(us), max(us), min(vs), max(vs))
