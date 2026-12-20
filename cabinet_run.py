"""
cabinet_run.py - connects cabinet_run_geometry.py (pure maths) with
real FreeCAD objects: places a cabinet relative to its
AttachedTo cabinet.

apply_attach_at() is the only place that sets placements, explicitly,
NOT from inside execute() (see child_objects.place_cabinet_complete's
own documentation: depending on the calling context that would cause
warnings or a FreeCAD crash, proven by testing in the layout attempt).
Callers: commands (phase 3) and onChanged (phase 4).

NO separate corner filler piece (any more), see apply_attach_at's own
docstring for the reasoning (2026-09-28, user decision). The earlier
EckpassleisteBuilder.py is removed (2026-11-11, unused).
"""

import math

import FreeCAD
try:
    from PySide2 import QtCore, QtWidgets
except ImportError:
    from PySide6 import QtCore, QtWidgets

import child_objects as KO
import fillers
import cabinet_run_geometry as KG


def _theta_from_placement(placement):
    """Robust against FreeCAD's own Rotation.Angle/Axis sign handling (Angle
    always lies in [0, pi], Axis can be (0,0,-1)): instead, ask for the
    actual world direction of local +X directly and derive the angle from it."""
    u_world = placement.Rotation.multVec(FreeCAD.Vector(1.0, 0.0, 0.0))
    return math.degrees(math.atan2(u_world.y, u_world.x))


def _filler_data(obj, side):
    typ = fillers.typ(obj, "right" if side == "right" else "left")
    return typ != "none", typ


def _fillers_offset(obj, side):
    """Reads the filler/door properties of `obj` relevant for the run and
    returns the offset value for cabinet_run_geometry. Distinguishes
    filler/front filler (see cabinet_run_geometry.fillers_offset's
    docstring for the derivation)."""
    return KG.fillers_offset(
        fillers.typ(obj, "right" if side == "right" else "left"),
        float(getattr(obj, "FillerWidth", 30.0)),
        float(getattr(obj, "FillerOverlap", 8.0)),
        float(getattr(obj, "DoorSetback", 0.0)),
        float(getattr(obj, "DoorThickness", 19.0)))


def _opposite_side(side):
    return "left" if side == "right" else "right"


_CHAINS_RELEVANT_PROPS = {"Width", "Height", "Depth", "PlinthKind", "PlinthHeight", "FootHeight",
                            "FillerWidth", "FillerOverlap",
                            "FillerKindLeft", "FillerKindRight",
                            "DoorSetback", "DoorThickness", "AttachMounting",
                            "AttachZMode", "AttachZOffset", "AttachYOffset",
                            # plinth around a corner (user 2026-12-20)
                            "PlinthSetback", "PlinthFlushFronts", "CabinetThickness"}
_LOCATION_EPS = 0.05  # mm, input in the dialog has 1 decimal place
_sync_active = {"value": False}
_planned = set()


def react_on_change(obj, prop):
    """Called from CabinetFeature.onChanged()/ApplianceSpaceFeature.onChanged()
    on EVERY property change; only reacts to the run-relevant ones
    (width/depth/filler*), otherwise an immediate no-op.

    IMPORTANT (really found, 2026-09-27/28, not just suspected): the
    actual correction must NOT run synchronously inside onChanged(),
    although that does not crash by itself (see phase 0). `AttachedTo`
    is an App::PropertyLink; FreeCAD apparently marks the ATTACHED cabinet
    as "touched" via this dependency edge only AFTER the current property
    set transaction has finished (not synchronously during onChanged),
    no matter how often recompute() is called in between. A synchronous
    correction is therefore undone by the next, later, completely
    independent recompute() (reproduced by testing: the cabinet falls back
    to its placement from BEFORE attaching as soon as any further
    recompute() happens afterwards, e.g. the next GUI redraw). Fix: defer
    the actual correction with QTimer.singleShot(0, ...) to the next event
    loop pass, AFTER the current transaction (including FreeCAD's own
    touched propagation through the dependency graph) has completely
    finished. Verified (also against a following independent recompute()):
    works reliably.

    _planned deduplicates several quick changes on the same object (e.g.
    type, then left, then right in a row) into one single pending
    correction, instead of stacking N needless ones."""
    # Placement from outside (property editor, room, ...): only the
    # successors move along, obj itself stays where it was put
    # (user list D449 point 4). While the run itself sets it: nothing.
    only_successor = prop == "Placement"
    if only_successor and (_sync_active["value"] or not _has_successor(obj)):
        return
    if prop not in _CHAINS_RELEVANT_PROPS and not only_successor:
        return
    doc = obj.Document
    # While loading, onChanged fires for every restored property; a
    # recompute on the half-loaded document crashes FreeCAD 1.1.3
    # (LocalCoordinateSystem::getAxis).
    if doc is None or doc.Restoring:
        return
    name = obj.Name
    # per file + name: two open files often both have "Korpus002"
    key = (doc.Name, name, only_successor)
    if key in _planned:
        return
    _planned.add(key)

    def _delayed():
        _planned.discard(key)
        try:
            target_obj = doc.getObject(name)
        except ReferenceError:
            # The document was closed between deferring and the timer actually
            # firing (really observed in headless tests that open/close several
            # documents in a row without pumping the event loop in between):
            # nothing to do.
            return
        if target_obj is None or _sync_active["value"]:
            return
        _sync_active["value"] = True
        try:
            if getattr(target_obj, "AttachedTo", None) is not None and not only_successor:
                apply_attach_at(doc, target_obj)
            apply_chain_from(doc, target_obj)
        finally:
            _sync_active["value"] = False

    if QtWidgets.QApplication.instance() is not None:
        QtCore.QTimer.singleShot(0, _delayed)
    else:
        # No event loop available (e.g. a plain batch script without a
        # QApplication): try synchronously as well as possible, without the
        # guarantee described above.
        _delayed()


def _has_successor(obj):
    try:
        return any(getattr(o, "AttachedTo", None) is obj for o in obj.Document.Objects)
    except Exception:
        return False


def taken_sides(doc, target, mounting_kind=None):
    """Which sides (left/right) of `target` are already taken by another
    cabinet (whose AttachedTo == target)? For CmdCabinetNew's attach
    decision (commands.py), so a new cabinet can pick the free side
    automatically instead of always asking. `is` comparison, like
    everywhere else in this file for AttachedTo (App::PropertyXLink).

    mounting_kind=None (default): all attachments count, as before; fits
    floor references with only floor successors or a wall reference with
    only wall successors (there is only ONE kind of occupancy per neighbour
    there anyway). "floor"/"wall": counts ONLY attachments of this mounting
    kind; needed since a wall cabinet can optionally start "beside"
    (AttachSide=left/right instead of same) a FLOOR neighbour: this
    occupancy is kept INDEPENDENTLY of that neighbour's floor run (user
    requirement 2026-09-29: own left/right bookkeeping only among wall
    cabinets, floor cabinets ignored).

    TARGET ITSELF can hang on its OWN predecessor; seen from target's own
    side that occupies the OPPOSITE side (really found 2026-09-30, user
    bug report: A->B attached on the right, then B chosen as reference:
    B's left was wrongly shown as free although A physically sits there;
    the same problem with a wall cabinet hanging "beside" a floor
    neighbour: seen from its own side the floor neighbour sits on the
    opposite side).

    IMPORTANT (user correction 2026-09-30, after a first version of this
    fix had applied the check ALWAYS, regardless of the mounting_kind
    filter): this check applies ONLY to target's OWN pool (target's own
    AttachMounting), not across the board for every request. A floor
    cabinet whose own predecessor sits on the opposite side blocks that
    side only for NEW floor attachments, NOT for a new wall cabinet there
    (it does not collide, different height; exactly the same independence
    as in the actual free_bottom/free_wall concept, see above). For a wall
    cabinet target whose own (floor) predecessor sits on the opposite side,
    the original intention stays: the predecessor really blocks wall
    attaching there physically (it often spans the full height, see the
    ORIGINALLY reported case: a tall cabinet next to a wall cabinet hanging
    on it); this comes out right automatically, because this case lies
    within target's OWN pool (wall)."""
    taken = set()
    # target hangs directly above a standing one ("same"): a standing
    # cabinet belongs to the one below, not to the wall cabinet
    # (2026-11-29, standing next to hanging)
    if mounting_kind == "floor" and getattr(target, "AttachMounting", "floor") == "wall" \
            and getattr(target, "AttachSide", None) == "same" \
            and getattr(target, "AttachedTo", None) is not None:
        return {"left", "right"}
    for o in doc.Objects:
        if getattr(o, "AttachedTo", None) is target:
            if mounting_kind is not None and \
               getattr(o, "AttachMounting", "floor") != mounting_kind:
                continue
            taken.add(getattr(o, "AttachSide", None))
    own_predecessor = getattr(target, "AttachedTo", None)
    if own_predecessor is not None:
        own_side = getattr(target, "AttachSide", None)
        own_mounting_kind = getattr(target, "AttachMounting", "floor")
        # a predecessor of another kind (tall cabinet next to wall cabinet,
        # wall cabinet next to a standing one) blocks its side in BOTH
        # pools (2026-11-29, standing next to hanging)
        kinds = {own_mounting_kind,
                 getattr(own_predecessor, "AttachMounting", "floor")}
        if own_side in ("left", "right") and \
           (mounting_kind is None or mounting_kind in kinds):
            taken.add(_opposite_side(own_side))
    return taken


def spatial_occupied(doc, target, mounting_kind, except_=None):
    """Sides (left/right) next to `target` where a cabinet already STANDS,
    whatever it hangs on (user 2026-11-30: to the right of a wall cabinet
    a base cabinet already stood below, hanging on another cabinet; the
    dialog still offered "Rechts daneben").
    A narrow test box next to the side, at the back against the wall:
      floor: 50-400 mm above the floor (that of the wall run, see _z_bottom)
      wall:  at the height of `target` (only if target itself hangs; next
             to a standing one the height of the new one is still open).
    `except_`: this cabinet does not count (attach cabinet)."""
    target_wall = getattr(target, "AttachMounting", "floor") == "wall"
    if mounting_kind == "wall" and not target_wall:
        return set()
    b, t = float(target.Width), float(target.Depth)
    z_basis = float(target.Placement.Base.z)
    if mounting_kind == "floor":
        bottom = _z_bottom(target) if target_wall else z_basis
        z0, z1 = bottom + 50.0 - z_basis, bottom + 400.0 - z_basis   # also above feet
    else:
        hg = _cabinet_total_height(target)
        z0, z1 = 0.4 * hg, 0.6 * hg
    y0, y1 = max(t - 120.0, 0.0), max(t - 20.0, 1.0)
    return _occupied(doc, target, (("left", (-45.0, -5.0)), ("right", (b + 5.0, b + 45.0))),
                     (y0, y1), (z0, z1), except_)


def below_occupied(doc, target, except_=None):
    """Whether a cabinet already stands on the floor under the wall cabinet
    `target` (user 2026-12-14: a base cabinet "below" a hanging one). The
    same test box as spatial_occupied's floor check, but under target's
    own width. True for a standing target (nothing can go below it)."""
    if getattr(target, "AttachMounting", "floor") != "wall":
        return True
    b, t = float(target.Width), float(target.Depth)
    z_basis = float(target.Placement.Base.z)
    bottom = _z_bottom(target)
    y0, y1 = max(t - 120.0, 0.0), max(t - 20.0, 1.0)
    hit = _occupied(doc, target, (("same", (5.0, max(b - 5.0, 6.0))),), (y0, y1),
                    (bottom + 50.0 - z_basis, bottom + 400.0 - z_basis), except_)
    return bool(hit)


def _occupied(doc, target, regions, y_range, z_range, except_=None):
    """Names of the regions (name, (x0, x1)) in target's own system where
    another cabinet's parts reach in (more than 1 mm3)."""
    import Part
    (y0, y1), (z0, z1) = y_range, z_range
    other = []
    for o in doc.Objects:
        if o is target or o is except_ or not hasattr(o, "Proxy") or \
                type(o.Proxy).__name__ not in ("CabinetFeature", "ApplianceSpaceFeature"):
            continue
        group = doc.getObject(f"{o.Name}_Group")
        parts = [k.Shape for k in (group.Group if group else [])
                 if k.Name.startswith(f"{o.Name}_Part_") and getattr(k, "Shape", None)
                 and not k.Shape.isNull()]
        if parts:
            other.append(Part.makeCompound(parts))
    occupied = set()
    for name, (x0, x1) in regions:
        cuboid = Part.makeBox(x1 - x0, y1 - y0, z1 - z0, FreeCAD.Vector(x0, y0, z0))
        cuboid.Placement = target.Placement
        bb = cuboid.BoundBox
        for form in other:
            if not bb.intersect(form.BoundBox):
                continue
            cut = cuboid.common(form)
            if cut and not cut.isNull() and cut.Volume > 1.0:
                occupied.add(name)
                break
    return occupied


def apply_chain_from(doc, obj, _visited=None):
    """Finds all cabinets whose AttachedTo == obj, applies
    apply_attach_at() to them and descends recursively (their own
    successors etc.), for the case that obj changes in a way that the
    whole following run must be recomputed
    (e.g. the width changes, all successors move along)."""
    if _visited is None:
        _visited = set()
    if obj.Name in _visited:
        return
    _visited.add(obj.Name)
    for candidate in doc.Objects:
        if getattr(candidate, "AttachedTo", None) is obj:
            apply_attach_at(doc, candidate)
            apply_chain_from(doc, candidate, _visited)


def _resync_chain_recursive(doc, root, except_, _visited=None):
    """Applies place_cabinet_complete(doc, obj, obj.Placement) to
    `root` AND recursively to the WHOLE hanging run below it
    (every object whose AttachedTo chain leads to `root`); closes the
    "ordering trap" (placement correct, rendered child objects fall back
    to identity) not only for direct siblings but at any depth (see
    apply_attach_at's docstring for the full derivation, really found
    2026-09-30 with a wall cabinet run 2 levels deep). `except_` is neither
    resynced nor walked further; the caller (apply_attach_at) sets its final
    placement itself, so any in-between placement here would only be wasted
    work before this function returns."""
    if _visited is None:
        _visited = set()
    if root.Name in _visited:
        return
    _visited.add(root.Name)
    # only pull the children along, no rebuild (speed, user 2026-11-30):
    # update_child has kept them at the cabinet placement on every rebuild
    # itself since 2026-11-06
    KO.children_follow(doc, root)
    for candidate in doc.Objects:
        if candidate is except_:
            continue
        if getattr(candidate, "AttachedTo", None) is root:
            _resync_chain_recursive(doc, candidate, except_, _visited)


def apply_attach_at(doc, new):
    """Places `new` relative to its AttachedTo (empty -> nothing to do,
    the cabinet stays where it is: free/run start placement).

    Corner filler (separate L-shaped filler piece) DELIBERATELY
    REMOVED (2026-09-28, user decision after a live test): with the
    corrected corner point based on the filler width, every cabinet
    already has its OWN filler up to the corner point; an extra filler
    piece landed in a completely wrong place and overlapped real carcass
    panels. The fix suggested by the user instead (lengthen one of the two
    fillers by the thickness of the other, see filler_builder.py) is done
    below via `FillerCornerAllowance{Left,Right}` on `new`: purely cosmetic
    at the end of the function, does NOT affect the position calculation
    above."""
    predecessor = getattr(new, "AttachedTo", None)
    if predecessor is None:
        return
    side = getattr(new, "AttachSide", "right")

    # Resync defensively: if one of predecessor's own properties was changed
    # AFTER its last place_cabinet_complete() (e.g. filler only switched on
    # just before attaching), its own execute() rebuild has long since reset
    # its children (Part_N/Front_N) to identity. predecessor.Placement itself
    # still shows the correct value, only the actually rendered carcass lags
    # behind (really found, 2026-09-27: the BoundBox stayed at (0,0,0)
    # although the placement was correct). Applying the same placement again
    # is idempotent and cheap if already in sync.
    # (Speed 2026-11-30: now only pulls the children along, see _resync_chain_recursive)

    # SAME ordering trap, but for the WHOLE hanging run, not only direct
    # SIBLINGS (first found 2026-09-28 in the U-shape test: A has B attached
    # on the right AND C on the left; when attaching C, B.Placement stayed
    # correct, but B's actually rendered carcass fell back to (0,0,0)). The
    # resync of `predecessor` itself above is not enough: as soon as any
    # recompute() marks predecessor as "touched", FreeCAD propagates that
    # over the AttachedTo PropertyLink edge to ALL children of predecessor,
    # not only to `new`.
    #
    # The ORIGINAL fix covered only ONE level (direct siblings of
    # predecessor); reproduced 2026-09-30 (user bug report: 2 wall
    # cabinets hang A->B->C on a tall cabinet X, a THIRD wall cabinet is
    # NEWLY attached directly to X): X's direct child A was resynced
    # correctly, but A's own child B (grandchild of X, not a sibling) was
    # NOT; B's child objects fell back to (0,0,0) although B.Placement itself
    # stayed correct (the same symptom as the 2026-09-28 find, only one level
    # deeper in the run). Fix: resync the WHOLE run below predecessor
    # recursively, not only one level. `new` stays excluded (the caller has
    # already set `new.AttachedTo`, but `new` only gets its own final
    # placement further down in this function).
    _resync_chain_recursive(doc, predecessor, new)

    # "Directly above" (AttachSide=same): its own simple path without the
    # side/corner concept (see _apply_wall_attach_direct_at's docstring).
    # ALL other cases (floor->floor (unchanged), wall->wall ("continuing
    # a wall run", unchanged, "100% the same", user requirement 2026-09-29),
    # AND "beside" (a wall cabinet that NEWLY starts on a FLOOR neighbour,
    # but with a real side instead of same)) run through the IDENTICAL
    # side/corner/corner allowance/place_link logic further down, UNCHANGED:
    # corner detection was never floor-specific (it only reads width/filler*),
    # so a wall cabinet automatically gets the same corner support as a
    # floor cabinet (user requirement 2026-09-29, see the comment further
    # down at the Z/Y adjustment for the exact reason).
    is_new_wall_run = _is_new_wall_run(new, predecessor)
    if is_new_wall_run and side == "same":
        _apply_wall_attach_direct_at(doc, new, predecessor)
        return
    if _is_new_floor_run(new, predecessor) and side == "same":
        # directly below a wall cabinet (user 2026-12-14, D a): the mirror of
        # "directly above", same x/rotation, backs flush, on the floor
        base, theta, z = _below_xyz(new, predecessor)
        KO.place_cabinet_complete(doc, new, FreeCAD.Placement(
            FreeCAD.Vector(base[0], base[1], z), FreeCAD.Rotation(FreeCAD.Vector(0, 0, 1), theta)))
        return

    corner, v_typ, n_typ = _corner_data(new, predecessor, side)

    # MUST happen before the final place_cabinet_complete(new, ...),
    # not after it: FillerCornerAllowance* is a property that affects
    # geometry (it goes into filler_builder). Set afterwards, it falls into
    # exactly the already documented "ordering trap" (own docstring above):
    # the next recompute() rebuilds `new`'s children and falls back to
    # identity placement in doing so, because execute() does not align them
    # to `target` again; only place_cabinet_complete() does that. Reproduced
    # 2026-09-28 (kette_live_check.py step 3 failed on exactly this), not
    # just suspected.
    _set_corner_allowance(new, side, corner, _corner_allowance_value(predecessor, new, v_typ, n_typ) if corner else 0.0)

    new_base, new_theta = _expected_xy(new, predecessor, side, corner,
                                   is_new_wall_run or _is_new_floor_run(new, predecessor))
    z_new = _z_expected(new, predecessor)

    target = FreeCAD.Placement(
        FreeCAD.Vector(new_base[0], new_base[1], z_new),
        FreeCAD.Rotation(FreeCAD.Vector(0, 0, 1), new_theta))
    # plinths around the corner (user 2026-12-20): the predecessor's ends at
    # the front face of new's plinth, new's runs through to the back face of
    # the predecessor's; before placing new (ordering trap above)
    v_pl, n_pl = _plinth_corner_values(predecessor, new, target, side) if corner else (0.0, 0.0)
    set_plinth_corner(new, _opposite_side(side), n_pl)
    if set_plinth_corner(predecessor, side, v_pl):
        KO.place_cabinet_complete(doc, predecessor, FreeCAD.Placement(predecessor.Placement))
    KO.place_cabinet_complete(doc, new, target)


def _corner_data(new, predecessor, side):
    """(corner, v_typ, n_typ) for `new` at `side` of `predecessor`."""
    v_active, v_typ = _filler_data(predecessor, side)
    n_active, n_typ = _filler_data(new, _opposite_side(side))
    corner, _style = KG.is_corner(v_active, v_typ, n_active, n_typ)
    return corner, v_typ, n_typ


def _expected_xy(new, predecessor, side, corner, is_new_wall_run):
    """(base, theta) from side/corner/offset; only reads, sets nothing."""
    v_pl = predecessor.Placement
    v_base = (v_pl.Base.x, v_pl.Base.y)
    v_theta = _theta_from_placement(v_pl)

    new_base, new_theta = KG.place_link(
        v_base, v_theta, float(predecessor.Width),
        _fillers_offset(predecessor, side),
        side, corner, float(new.Width),
        _fillers_offset(new, _opposite_side(side)))

    if is_new_wall_run and not corner:
        # At a corner, place_link's corner point positioning (filler width
        # instead of depth) is already correct independent of the depth (see
        # cabinet_run_geometry module doc); an extra back offset would be a
        # double correction. Only needed in the straight case, where the depth
        # goes into the X/Y position at all. Known, deliberate simplification:
        # AttachYOffset therefore has no effect at a corner; a good follow-up
        # point if it is needed in practice.
        y_offset = float(getattr(new, "AttachYOffset", 0.0))
        dx, dy = KG.wall_cabinet_y_offset(
            new_theta, float(predecessor.Depth), float(new.Depth), y_offset)
        new_base = (new_base[0] + dx, new_base[1] + dy)
    return new_base, new_theta


def _is_new_wall_run(new, predecessor):
    return (getattr(new, "AttachMounting", "floor") == "wall"
            and getattr(predecessor, "AttachMounting", "floor") == "floor")


def _is_new_floor_run(new, predecessor):
    """Standing cabinet next to a wall cabinet (2026-11-29): side and
    corner as in any run, backs flush, height on the floor."""
    return (getattr(new, "AttachMounting", "floor") == "floor"
            and getattr(predecessor, "AttachMounting", "floor") == "wall")


def _below_xyz(new, predecessor):
    """(base, theta, z) of a standing cabinet directly below the wall
    cabinet `predecessor`: x and rotation like it, backs flush
    (+ AttachYOffset), z the floor of its run (_z_bottom)."""
    v_pl = predecessor.Placement
    base, theta = KG.place_wall_cabinet_xy(
        (v_pl.Base.x, v_pl.Base.y), _theta_from_placement(v_pl),
        float(predecessor.Depth), float(new.Depth),
        float(getattr(new, "AttachYOffset", 0.0)))
    return base, theta, _z_bottom(predecessor)


def _z_bottom(predecessor):
    """Floor below a wall cabinet: z of the standing cabinet where its wall
    run starts; without one 0 (room floor)."""
    o, seen = predecessor, set()
    while o is not None and id(o) not in seen:
        seen.add(id(o))
        if getattr(o, "AttachMounting", "floor") == "floor":
            return float(o.Placement.Base.z)
        o = getattr(o, "AttachedTo", None)
    return 0.0


def _z_expected(new, predecessor):
    if _is_new_wall_run(new, predecessor):
        return _z_for_wall_run(new, predecessor)
    if _is_new_floor_run(new, predecessor):
        return _z_bottom(predecessor)
    return predecessor.Placement.Base.z


def _expected_position(new):
    """(x, y, z, theta, corner) from the attach settings of `new`."""
    predecessor = new.AttachedTo
    side = getattr(new, "AttachSide", "right")
    wall_run = _is_new_wall_run(new, predecessor)
    if _is_new_floor_run(new, predecessor) and side == "same":
        base, theta, z = _below_xyz(new, predecessor)
        return base[0], base[1], z, theta, False
    if wall_run and side == "same":
        v_pl = predecessor.Placement
        base, theta = KG.place_wall_cabinet_xy(
            (v_pl.Base.x, v_pl.Base.y), _theta_from_placement(v_pl),
            float(predecessor.Depth), float(new.Depth),
            float(getattr(new, "AttachYOffset", 0.0)))
        corner = False
    else:
        corner = _corner_data(new, predecessor, side)[0]
        base, theta = _expected_xy(new, predecessor, side, corner,
                               wall_run or _is_new_floor_run(new, predecessor))
    z = _z_expected(new, predecessor)
    return base[0], base[1], z, theta, corner


def check_shift(new, target):
    """What "Korpus verschieben" must do with the cabinet at position `target`
    (user decision 2026-11-06), measured against the position from the
    settings, not the stored one; in older files they can differ:
      "free"     - not attached, simply set it.
      "save"     - attached, the target can be kept in the settings
                   (or already matches them).
      "resolve"  - attached, the target does not fit the connection."""
    predecessor = getattr(new, "AttachedTo", None)
    if predecessor is None:
        return "free"
    x, y, z, theta, corner = _expected_position(new)
    sideways, depth = KG.split_shift(theta, target.x - x, target.y - y)
    if abs(sideways) > _LOCATION_EPS:
        return "resolve"
    if _is_new_wall_run(new, predecessor):
        return "resolve" if corner and abs(depth) > _LOCATION_EPS else "save"
    if _is_new_floor_run(new, predecessor):
        # Depth becomes offset, the height stays the floor
        return "resolve" if (corner and abs(depth) > _LOCATION_EPS) or abs(target.z - z) > _LOCATION_EPS else "save"
    return "resolve" if abs(depth) > _LOCATION_EPS or abs(target.z - z) > _LOCATION_EPS else "save"


def move(doc, new, target, resolve=False):
    """Sets `new` to `target` (FreeCAD.Vector), keeps the position permanently
    and pulls the run hanging on it along. Without that, the old setting
    wins again on the next run update and the cabinet jumps.
    resolve=True detaches a cabinet that check_shift classes as "resolve";
    without resolve=True such a cabinet stays unchanged."""
    status = check_shift(new, target)
    if status == "resolve" and not resolve:
        return False
    _sync_active["value"] = True
    try:
        if status == "save":
            predecessor = new.AttachedTo
            if _is_new_wall_run(new, predecessor):
                x, y, z, theta, corner = _expected_position(new)
                _sideways, depth = KG.split_shift(theta, target.x - x, target.y - y)
                if not corner:
                    new.AttachYOffset = float(new.AttachYOffset) + depth
                if new.AttachZMode == "absolute":
                    new.AttachZOffset = target.z
                else:
                    new.AttachZOffset = float(new.AttachZOffset) + target.z - z
            elif _is_new_floor_run(new, predecessor):
                x, y, z, theta, corner = _expected_position(new)
                _sideways, depth = KG.split_shift(theta, target.x - x, target.y - y)
                if not corner:
                    new.AttachYOffset = float(new.AttachYOffset) + depth
            apply_attach_at(doc, new)
        else:
            if status == "resolve":
                side = getattr(new, "AttachSide", "right")
                _set_corner_allowance(new, side, False, 0.0)
                new.AttachedTo = None
            pl = FreeCAD.Placement(new.Placement)
            pl.Base = target
            KO.place_cabinet_complete(doc, new, pl)
        apply_chain_from(doc, new)
    finally:
        _sync_active["value"] = False
    return True


def _cabinet_total_height(obj):
    """Height including plinth/feet, the same formula as the old arrange
    command (commands.py), needed again here for the wall cabinet Z
    calculation (not invented twice, only reused)."""
    total_h = float(obj.Height)
    plinth = getattr(obj, "PlinthKind", "none")
    if plinth == "plinth_front":
        total_h += float(getattr(obj, "PlinthHeight", 0))
    elif plinth == "feet":
        total_h += float(getattr(obj, "FootHeight", 0))
    # the worktop adds to it (D304 a)
    import worktop
    return total_h + worktop.thickness(obj)


def _z_for_wall_run(new, predecessor):
    """Z (bottom edge of `new`) for the FIRST wall attachment to a floor
    neighbour. Absolute = simply AttachZOffset itself (real target height
    from the room floor, independent of the neighbour). Relative depends on
    the placement style (user correction 2026-09-29 after a live test:
    "both top edges should be flush", not bottom edge on top edge):
      "same" (directly above): bottom edge = neighbour top edge + offset;
        `new` STACKS on the neighbour, hence bottom edge to top edge.
      "left"/"right" (beside): top edge of `new` = neighbour top edge +
        offset; `new` stands NEXT TO the neighbour, both top edges should be
        at the same height (e.g. a wall cabinet up to the ceiling like a
        tall cabinet next to it), so bottom edge = target top edge minus
        its own total height."""
    z_mode  = getattr(new, "AttachZMode", "relative")
    z_offset = float(getattr(new, "AttachZOffset", 0.0))
    if z_mode == "absolute":
        return z_offset
    neighbour_top = predecessor.Placement.Base.z + _cabinet_total_height(predecessor)
    if getattr(new, "AttachSide", "same") == "same":
        return neighbour_top + z_offset
    return neighbour_top + z_offset - _cabinet_total_height(new)


def _apply_wall_attach_direct_at(doc, new, predecessor):
    """AttachMounting=wall, AttachSide=same ("directly above"), the
    neighbour is a FLOOR cabinet (the start of a new wall run, e.g. a wall
    cabinet directly above a tall cabinet or base cabinet, same X
    position/rotation); see the roadmap point "Raum-Layout" in
    KNOWN_ISSUES.md, user design 2026-09-29.

    X/rotation identical to the neighbour, Y back flush (+ AttachYOffset);
    see cabinet_run_geometry.place_wall_cabinet_xy's docstring for the
    derivation. Z via _z_for_wall_run() (relative/absolute, see there).

    NO corner/filler corner allowance logic here: "same" conceptually has
    no side, so there is nothing to detect. For "beside"
    (AttachSide=left/right) that NO LONGER holds (unlike in an earlier
    version of this function): that case runs through apply_attach_at()'s
    normal side/corner/corner allowance/place_link logic instead (user
    requirement 2026-09-29: corner detection should work for a wall cabinet
    "beside" just like for two floor cabinets, since it only reads
    width/filler*/depth, no floor-specific properties). If a SECOND wall
    cabinet hangs on THIS one (AttachMounting=wall on BOTH), this function
    does not apply anyway; apply_attach_at() then falls back to the normal,
    unchanged run logic."""
    v_pl = predecessor.Placement
    v_theta = _theta_from_placement(v_pl)
    y_offset = float(getattr(new, "AttachYOffset", 0.0))
    new_base, new_theta = KG.place_wall_cabinet_xy(
        (v_pl.Base.x, v_pl.Base.y), v_theta,
        float(predecessor.Depth), float(new.Depth), y_offset)

    z_new = _z_for_wall_run(new, predecessor)

    target = FreeCAD.Placement(
        FreeCAD.Vector(new_base[0], new_base[1], z_new),
        FreeCAD.Rotation(FreeCAD.Vector(0, 0, 1), new_theta))
    KO.place_cabinet_complete(doc, new, target)


def _fpl_depth(obj):
    """How far a front filler sticks out in front of the carcass (see
    front_filler_builder.py: fpl_s = DoorSetback+DoorThickness): the
    front filler size that matters for the corner allowance (NOT
    FillerThickness, which the front filler does not use at all)."""
    return float(getattr(obj, "DoorSetback", 0.0)) + float(getattr(obj, "DoorThickness", 19.0))


def _corner_allowance_value(predecessor, new, v_typ, n_typ):
    """Amount by which NEW's own filler (facing the predecessor) should be
    lengthened at a detected corner, to close the point-contact gap (see
    filler_builder.py/front_filler_builder.py's docstrings for the
    derivation in each case); 0.0 if no safe rule applies.

    "filler": always safe (the box only gets wider by
    predecessor.FillerThickness, its depth range does not change; cannot
    overlap with any thickness combination).

    "front_filler": ONLY if predecessor and new have the same depth
    (DoorSetback+DoorThickness); worked through for real (not just
    suspected): with DIFFERENT depths the corner hole has a different width
    than height (predecessor depth x new depth), and a single rectangular
    box extension can then no longer close it exactly without overlap (the
    obvious extension by its OWN depth would overlap real neighbour
    geometry in that case)."""
    if v_typ == "filler" and n_typ == "filler":
        return float(getattr(predecessor, "FillerThickness", 0.0))
    if v_typ == "front_filler" and n_typ == "front_filler":
        depth_v, depth_n = _fpl_depth(predecessor), _fpl_depth(new)
        if abs(depth_v - depth_n) < 1e-6:
            return depth_n
    return 0.0


# more than this is no real corner of two plinths (sanity limit)
_PLINTH_CORNER_MAX = 300.0


def _plinth_corner_values(predecessor, new, new_pl, side):
    """(predecessor, new): how much further each plinth front goes at the
    corner. Only if both have a plinth front."""
    import plinth_builder as PB
    if str(getattr(predecessor, "PlinthKind", "")) != "plinth_front" \
            or str(getattr(new, "PlinthKind", "")) != "plinth_front":
        return 0.0, 0.0
    own = _opposite_side(side)
    # predecessor: up to the front face of new's plinth
    p = new_pl.multVec(FreeCAD.Vector(0, PB.front_y(new), 0))
    x = predecessor.Placement.inverse().multVec(p).x
    if side == "right":
        v = x - (float(predecessor.Width) + PB.width_outer(predecessor, "right"))
    else:
        v = -PB.width_outer(predecessor, "left") - x
    # new: through to the back face of the predecessor's plinth
    back = PB.front_y(predecessor) + float(predecessor.CabinetThickness)
    q = predecessor.Placement.multVec(FreeCAD.Vector(0, back, 0))
    x = new_pl.inverse().multVec(q).x
    if own == "left":
        n = -PB.width_outer(new, "left") - x
    else:
        n = x - (float(new.Width) + PB.width_outer(new, "right"))
    ok = lambda w: round(w, 1) if 0.0 < w <= _PLINTH_CORNER_MAX else 0.0
    return ok(v), ok(n)


def set_plinth_corner(obj, own_side, value):
    """Sets the plinth corner allowance of obj at own_side. True if it changed."""
    import plinth_builder as PB
    prop = PB.CORNER_ALLOWANCE_PROP.get(own_side)
    if prop is None or not hasattr(obj, prop):
        return False
    if abs(float(getattr(obj, prop)) - float(value)) > 1e-6:
        setattr(obj, prop, float(value))
        return True
    return False


def _set_corner_allowance(new, side, corner, value):
    """Sets/clears the corner allowance on NEW's own side facing the
    PREDECESSOR (see apply_attach_at's docstring and
    _corner_allowance_value() for the derivation of the value)."""
    own_side = _opposite_side(side)
    prop = "FillerCornerAllowanceLeft" if own_side == "left" else "FillerCornerAllowanceRight"
    if not hasattr(new, prop):
        return
    value = float(value) if corner else 0.0
    if abs(float(getattr(new, prop)) - value) > 1e-6:
        setattr(new, prop, value)
