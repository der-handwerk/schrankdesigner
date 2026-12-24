"""
child_objects.py - reusable helper for persistent, typed child objects
(e.g. Front_1, Front_2 per cabinet), as an alternative to baking all parts
into one single compound shape.

Core principle: child objects are updated IN PLACE on every recompute
(shape assigned again), never deleted and created again while their role
stays active - only when the role really goes away are they removed. This
is what keeps downstream features added by hand (e.g. a Part::Cut for a
drilled hole) valid across recomputes - verified by the prototype scripts
(_checks/kind_objekt_helfer_check.py, downstream_feature_check.py,
korpus_gruppe_check.py).
"""

import FreeCAD


def _frame_to_placement(frame):
    """Turns a parts frame dict {o, x, y, z} (origin + three axis directions,
    see edge_band.axis_parallel_frame) into a FreeCAD.Placement. For today's
    axis-parallel case the rotation is the identity and Base == o; once parts
    are rotated, the column basis maps the rotation correctly."""
    o = frame.get("o") or [0.0, 0.0, 0.0]
    x = frame.get("x") or [1.0, 0.0, 0.0]
    y = frame.get("y") or [0.0, 1.0, 0.0]
    z = frame.get("z") or [0.0, 0.0, 1.0]
    m = FreeCAD.Matrix(
        x[0], y[0], z[0], o[0],
        x[1], y[1], z[1], o[1],
        x[2], y[2], z[2], o[2],
        0.0,  0.0,  0.0,  1.0,
    )
    return FreeCAD.Placement(m)


def get_or_create_group(doc, name):
    """Returns the App::Part grouping object for a cabinet, creates it if
    needed. The group has no shape itself (App::Part has no Shape property)
    - that matters for a clean export."""
    group = doc.getObject(name)
    if group is None:
        group = doc.addObject("App::Part", name)
    return group


def update_child(doc, group, name, shape, color=None,
                       label_suffix=None, prefix=None, transparency=None,
                       frame=None, display=None, fine=False):
    """Creates the child object if needed, else updates it IN PLACE (never
    delete and create again, see the module docstring).

    frame: optional parts frame dict {o, x, y, z}. Mirrored as a hidden,
      read-only property "PartBounds" (App::PropertyPlacement) - purely
      DESCRIPTIVE (selection, inspection, a future room/layout), NO geometry
      transformation: obj.Shape stays in local cabinet coordinates,
      obj.Placement follows the cabinet.

    fine: show curves finely (fronts with a grip: FreeCAD's default drew an
      S-curve on a 700 mm door as three straight lines, user 2026-12-21).

    label_suffix: the part of the label AFTER the cabinet label prefix - the
      front_id/part_id. Stored as its own hidden property (LabelSuffix) on the
      object (created once, then updated on every call) - not just cosmetic: a
      plain cabinet rename (triggers NO recompute by itself, see
      CabinetFeature.onChanged) can then update the label WITHOUT rebuilding
      geometry, through update_labels_prefix() below. Without this stored copy
      the old prefix could not be cut out of the finished label reliably.
    display: display text after the prefix (German part name); default
      label_suffix. Kept in the hidden LabelText, LabelSuffix stays the id.
    prefix: the cabinet label prefix, put together with the display text into
      the full label ("{prefix} – {display}"). Set on every call (not only on
      creation), so it stays in sync if the mapping moves between recomputes.
    transparency: optional Transparency value (0-100), e.g. for
      FrontsTransparent (see CabinetFeature). Like label_suffix set on EVERY
      call, not only on creation, so flipping the toggle acts on existing
      objects right away."""
    obj = doc.getObject(name)
    if obj is None:
        obj = doc.addObject("Part::Feature", name)
        if color is not None and FreeCAD.GuiUp:
            obj.ViewObject.ShapeColor = color
        if group is not None:
            group.addObject(obj)
        if label_suffix is not None and not hasattr(obj, "LabelSuffix"):
            obj.addProperty("App::PropertyString", "LabelSuffix", "Base",
                             "Internal label part after the cabinet prefix")
            obj.setEditorMode("LabelSuffix", 2)  # hidden
        if label_suffix is not None and not hasattr(obj, "LabelText"):
            obj.addProperty("App::PropertyString", "LabelText", "Base",
                             "Display text after the cabinet prefix")
            obj.setEditorMode("LabelText", 2)
    elif group is not None and obj not in group.Group:
        # dragged out of the cabinet group in the tree (D96 a, user
        # 2026-12-07): back into it, otherwise it no longer follows colour,
        # transparency and visibility of the cabinet
        for g in obj.InList:
            if g is not group and g.hasExtension("App::GroupExtension") and obj in g.Group:
                g.removeObject(obj)
        group.addObject(obj)
    obj.Shape = shape
    # Assigning the shape resets obj.Placement to identity - follow the
    # cabinet, otherwise every moved cabinet visibly drops to (0,0,0) on every
    # rebuild although the cabinet placement stays right (user bug report
    # 2026-11-06, see _checks/haengeschrank_position_check.py). The cabinet
    # placement is what counts. The group can carry a placement itself:
    # cabinet_selection selects it too, a value in the property window then
    # lands in cabinet AND group (real file CPH_v3) - it must not act twice.
    cabinet = doc.getObject(group.Name[:-len("_Group")]) if group is not None else None
    if cabinet is not None:
        obj.Placement = group.Placement.inverse().multiply(cabinet.Placement)
    if label_suffix is not None:
        obj.LabelSuffix = label_suffix
        text = display or label_suffix
        if hasattr(obj, "LabelText"):
            obj.LabelText = text
        obj.Label = f"{prefix} – {text}" if prefix else text
    if transparency is not None and FreeCAD.GuiUp:
        obj.ViewObject.Transparency = transparency
    if FreeCAD.GuiUp and fine and hasattr(obj.ViewObject, "Deviation"):
        obj.ViewObject.Deviation = 0.02
        obj.ViewObject.AngularDeflection = 6.0
    if frame is not None:
        if not hasattr(obj, "PartBounds"):
            obj.addProperty("App::PropertyPlacement", "PartBounds", "Base",
                             "Local part frame (descriptive only, no geometry transformation)"
                             )
            obj.setEditorMode("PartBounds", 2)  # hidden
        try:
            obj.PartBounds = _frame_to_placement(frame)
        except Exception:
            pass
    return obj


def update_labels_prefix(group, new_prefix):
    """Updates the label prefix of all child objects with a stored LabelSuffix
    WITHOUT rebuilding geometry - for when ONLY the cabinet label changes (a
    plain rename in the tree triggers no recompute by itself). Called from
    CabinetFeature.onChanged for prop == "Label"."""
    if group is None:
        return
    for kind in group.Group:
        text = getattr(kind, "LabelText", None) or getattr(kind, "LabelSuffix", None)
        if text:
            kind.Label = f"{new_prefix} – {text}"


def _equal(a, b):
    return a.Base.distanceToPoint(b.Base) < 1e-6 and a.Rotation.isSame(b.Rotation, 1e-9)


def children_follow(doc, obj):
    """Children of the group onto obj.Placement, WITHOUT a rebuild (speed, user
    2026-11-30). update_child() makes the children follow on every rebuild
    (since 2026-11-06); here only what still differs.
    True if something was set."""
    group = doc.getObject(f"{obj.Name}_Group")
    if group is None:
        return False
    changed = False
    if not _equal(group.Placement, FreeCAD.Placement()):
        group.Placement = FreeCAD.Placement()
        changed = True
    for kind in group.Group:
        if kind.Name != obj.Name and not _equal(kind.Placement, obj.Placement):
            kind.Placement = obj.Placement
            changed = True
    return changed


def place_cabinet_complete(doc, obj, target):
    """Sets obj.Placement AND the placement of every current child in
    {obj.Name}_Group (Front_N/IAFront_N/Part_N/...) to the same target
    placement. All are built in the same local cabinet coordinate system
    (origin front-bottom-left, see geometry_builder.py), so one shared target
    placement is right for all.

    Found empirically (see _checks/layout_placement_propagation_check.py):
    Group.Placement (App::Part) alone moves NOTHING that .Shape-based code
    (BoundBox, TechDraw, glTF/Blender export) actually sees - only
    getGlobalPlacement() reflects it. Only setting the child placements one
    by one really works.

    Order matters: obj first + a doc.recompute(), so obj's own rebuild (which
    assigns every child again through update_child() and resets it to
    identity) is finished BEFORE the children are set. Objects without a group
    (e.g. appliance spaces) run the same code, the group lookup just returns
    None.

    IMPORTANT: calls doc.recompute() - must NEVER be called from inside the
    execute() of a FreeCAD object. A reactive call from there (nested
    recompute) crashes FreeCAD 1.1.0 (recursive recompute, confirmed once).
    Only call from commands/dialog accept handlers, never from execute()."""
    # already there: no rebuild (speed, user 2026-11-30)
    if _equal(obj.Placement, target) and "Touched" not in obj.State:
        if children_follow(doc, obj):
            doc.recompute()
        return
    obj.Placement = target
    doc.recompute()
    group = doc.getObject(f"{obj.Name}_Group")
    if group is not None:
        # a placement on the group would act twice and export/BoundBox ignore it
        # anyway (see above) - clean it up here.
        group.Placement = FreeCAD.Placement()
        for kind in group.Group:
            if kind.Name != obj.Name:
                kind.Placement = target
    doc.recompute()


def remove_inactive_children(doc, active_names, all_possible_names):
    """Removes child objects whose role no longer appears in the current
    configuration.

    Known edge case: a downstream feature (e.g. Part::Cut for a drilled hole)
    on a removed child gets orphaned (Base=None) - FreeCAD reports that
    visibly in the report view instead of silently computing wrong."""
    removed = []
    for name in all_possible_names:
        if name not in active_names:
            obj = doc.getObject(name)
            if obj is not None:
                doc.removeObject(name)
                removed.append(name)
    return removed
