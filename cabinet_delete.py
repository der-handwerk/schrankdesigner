"""
cabinet_delete.py - deleting a cabinet (R2 point 2, user 2026-12-14, 2 c).

FreeCAD's own Delete calls the cabinet's view provider (CabinetViewProvider
.onDelete / canDelete). Rules (user OK 2026-12-14):
  - the cabinet always takes its group, parts, fronts and drawers with it,
    without FreeCAD's "delete the group content?" question;
  - cabinets of the same run that hang on it: ONE question per delete
    ("Lücke schließen" / "Lücke lassen" / "Abbrechen"), also when several
    cabinets are selected;
      close: the next one takes the deleted one's place: it hangs on the
        deleted one's predecessor on the same side, or (run start) moves into
        its place and starts the run; the rest of the run follows;
      keep: the next one stays where it is, no longer attached;
  - a cabinet above or below it (wall cabinet on a standing one and the
    other way round, or one that starts a run of the other kind beside it)
    stays where it is, no longer attached (user a);
  - worktop: "keep" leaves the panel over the gap (like a dishwasher gap),
    "close" makes it shorter; a deleted carrier hands the panel to the
    left-most cabinet left, with the same values; cut-outs stay in the
    panel (user a), with "close" they move along with the cabinets on
    their side.
Everything happens inside FreeCAD's "Delete" transaction: one undo.
"""
import i18n

_tr = i18n.translator("cabinet_delete")

CLOSE, KEEP, CANCEL = "close", "keep", "cancel"

# checks set this instead of clicking the question
ANSWER = None

# one question per delete command, also for several cabinets
_asked = {"answer": None}


def is_cabinet(o):
    return o is not None and type(getattr(o, "Proxy", None)).__name__ in ("CabinetFeature", "ApplianceSpaceFeature")


def hanging_on(doc, obj):
    """Cabinets whose AttachedTo is obj."""
    return [o for o in doc.Objects if getattr(o, "AttachedTo", None) is obj]


def _mounting(o):
    return getattr(o, "AttachMounting", "floor")


def same_run(obj, s):
    """s (hanging on obj) continues obj's run beside it: same mounting, left
    or right. Above/below and a run of the other kind beside it do not."""
    return getattr(s, "AttachSide", "") in ("left", "right") and _mounting(s) == _mounting(obj)


def needs_question(doc, obj):
    return any(same_run(obj, s) for s in hanging_on(doc, obj))


def _selected_cabinets(doc):
    try:
        import FreeCADGui
        return {o.Name for o in FreeCADGui.Selection.getSelection(doc.Name) if is_cabinet(o)}
    except Exception:
        return set()


def _answer_for(obj):
    """The answer already given in this delete command: it holds for the
    cabinets that were selected when it was asked, each uses it once."""
    import time
    waiting = _asked.get("for") or set()
    if _asked["answer"] is None or obj.Name not in waiting or time.time() - _asked.get("at", 0) > 60:
        return None
    waiting.discard(obj.Name)
    answer = _asked["answer"]
    if not waiting:
        _asked["answer"] = None
    return answer


def _ask(obj):
    if ANSWER is not None:
        return ANSWER
    earlier = _answer_for(obj)
    if earlier is not None:
        return earlier
    try:
        from PySide6 import QtCore, QtWidgets
    except ImportError:
        from PySide2 import QtCore, QtWidgets
    import FreeCADGui
    box = QtWidgets.QMessageBox(FreeCADGui.getMainWindow())
    box.setWindowTitle(_tr("Delete cabinet"))
    box.setText(_tr("Other cabinets hang on „{0}“. What should happen to the gap?").format(obj.Label))
    b_close = box.addButton(_tr("Close the gap"), QtWidgets.QMessageBox.AcceptRole)
    b_keep = box.addButton(_tr("Keep the gap"), QtWidgets.QMessageBox.AcceptRole)
    box.addButton(QtWidgets.QMessageBox.Cancel)
    box.setDefaultButton(b_close)
    box.exec_()
    clicked = box.clickedButton()
    answer = CLOSE if clicked is b_close else KEEP if clicked is b_keep else CANCEL
    # the same answer for the other selected cabinets of this delete
    # command (FreeCAD runs events and even undo steps inside it, so no
    # timer or undo count can tell when it ends)
    import time
    _asked.update(answer=answer, at=time.time(), **{"for": _selected_cabinets(obj.Document) - {obj.Name}})
    if not _asked["for"]:
        _asked["answer"] = None
    return answer


def _after_step(doc, fn):
    """fn() once FreeCAD's "Delete" has added its step to the undo list and
    nothing more comes (or after about 2 s, e.g. without undo)."""
    try:
        from PySide6 import QtCore
    except ImportError:
        from PySide2 import QtCore
    name, count = doc.Name, doc.UndoCount
    state = {"n": 0, "last": count, "calm": 0}

    def later():
        import FreeCAD
        d = FreeCAD.listDocuments().get(name)
        if d is not None and state["n"] < 100:
            state["n"] += 1
            now = d.UndoCount
            state["calm"] = state["calm"] + 1 if now == state["last"] else 0
            state["last"] = now
            if now <= count or state["calm"] < 5:
                QtCore.QTimer.singleShot(20, later)
                return
        fn()
    QtCore.QTimer.singleShot(0, later)


def on_delete(obj):
    """Before FreeCAD removes obj (view provider onDelete). False = do not
    delete (cancelled)."""
    doc = obj.Document
    answer = KEEP
    waiting = _asked.get("for") or set()
    if obj.Name in waiting and not needs_question(doc, obj):
        _answer_for(obj)
    if needs_question(doc, obj):
        answer = _ask(obj)
        if answer == CANCEL:
            _undo_later(doc)
            return False
    import cabinet_editor
    cabinet_editor.close_for(obj)
    prepare(doc, obj, answer)
    _remove_children(doc, obj)
    return True


def _undo_later(doc):
    """Cancelled: FreeCAD still deletes the rest of the selection (the
    cabinet's group was selected with it), so the whole "Delete" step is
    undone right after the command, once per command."""
    if _asked.get("undo"):
        return
    _asked["undo"] = True
    name, count = doc.Name, doc.UndoCount

    def undo():
        import FreeCAD
        _asked["undo"] = False
        d = FreeCAD.listDocuments().get(name)
        while d is not None and d.UndoCount > count:
            d.undo()
        if d is not None:
            d.recompute()
    _after_step(doc, undo)


def prepare(doc, obj, answer):
    """Everything around obj before it goes: neighbours, worktop."""
    import cabinet_run as KF
    shift = _worktop_before(doc, obj)
    moved = []
    successors = hanging_on(doc, obj)
    run = [s for s in successors if same_run(obj, s)]
    others = [s for s in successors if s not in run]
    KF._sync_active["value"] = True
    try:
        # its predecessor's plinth no longer goes around the corner to it
        predecessor = getattr(obj, "AttachedTo", None)
        if predecessor is not None and getattr(obj, "AttachSide", "") in ("left", "right"):
            KF.set_plinth_corner(predecessor, obj.AttachSide, 0.0)
        for s in others:
            _detach(s)
        if answer == CLOSE and run:
            moved = _close(doc, obj, run)
        else:
            for s in run:
                _detach(s)
        # the panel over the cabinets that are left
        _worktop_after(doc, obj, shift, moved)
    finally:
        KF._sync_active["value"] = False
    # outer side and flush plinth end where the fronts of the row are: the row is
    # another now
    import worktop
    for o in doc.Objects:
        if o is not obj and is_cabinet(o) and worktop.follows_fronts(o):
            o.touch()
    return moved


def _detach(s):
    import cabinet_run as KF
    side = getattr(s, "AttachSide", "right")
    if side in ("left", "right"):
        KF._set_corner_allowance(s, side, False, 0.0)
        KF.set_plinth_corner(s, KF._opposite_side(side), 0.0)
    s.AttachedTo = None


def _close(doc, obj, run):
    """The next cabinet takes obj's place. Returns the cabinets that moved."""
    import FreeCAD
    import cabinet_run as KF
    import child_objects as KO
    predecessor = getattr(obj, "AttachedTo", None)
    if predecessor is not None:
        # obj has one side towards its predecessor, so at most one run
        # successor (on the other side)
        s = run[0]
        for r in run[1:]:
            _detach(r)
        s.AttachedTo = predecessor
        s.AttachSide = obj.AttachSide
        for p in ("AttachYOffset", "AttachZMode", "AttachZOffset"):
            if hasattr(obj, p) and hasattr(s, p):
                setattr(s, p, getattr(obj, p))
        doc.recompute()
        KF.apply_attach_at(doc, s)
        KF.apply_chain_from(doc, s)
        return [s]
    # obj started the run: the right one (else the left one) moves into its
    # place and starts the run; a left one then hangs on it
    right = next((r for r in run if r.AttachSide == "right"), None)
    left = next((r for r in run if r.AttachSide == "left"), None)
    first = right or left
    pl = FreeCAD.Placement(obj.Placement)
    if first is left:
        # its right edge where obj's right edge was
        d = float(obj.Width) - float(first.Width)
        pl.Base = pl.Base + pl.Rotation.multVec(FreeCAD.Vector(d, 0, 0))
    if _corner(obj, first):
        # around a corner there is no place to move into: it stays
        _detach(first)
        if left is not None and left is not first:
            _detach(left)
        return []
    first.AttachedTo = None
    KO.place_cabinet_complete(doc, first, pl)
    KF.apply_chain_from(doc, first)
    moved = [first]
    if right is not None and left is not None:
        if _corner(obj, left):
            _detach(left)
        else:
            left.AttachedTo = first
            left.AttachSide = "left"
            doc.recompute()
            KF.apply_attach_at(doc, left)
            KF.apply_chain_from(doc, left)
            moved.append(left)
    return moved


def _corner(obj, s):
    import cabinet_run as KF
    try:
        return bool(KF._corner_data(s, obj, s.AttachSide)[0])
    except Exception:
        return False


def _remove_children(doc, obj):
    """Empty obj's group, so FreeCAD does not ask about its content; the
    group itself goes with the delete command (or, if it was not selected,
    right after it)."""
    group = doc.getObject(f"{obj.Name}_Group")
    if group is None:
        return
    for k in list(group.Group):
        if k is obj or k.Name == obj.Name:
            continue
        try:
            doc.removeObject(k.Name)
        except Exception:
            pass
    name, group_name = doc.Name, group.Name
    try:
        from PySide6 import QtCore
    except ImportError:
        from PySide2 import QtCore

    def later():
        import FreeCAD
        d = FreeCAD.listDocuments().get(name)
        if d is None or getattr(d, "Transacting", False):
            return
        g = d.getObject(group_name)
        if g is not None and not [k for k in g.Group if k.TypeId != "App::Origin"]:
            d.removeObject(group_name)
    QtCore.QTimer.singleShot(0, later)


# ── worktop ───────────────────────────────────────────────────────────────

def _worktop_before(doc, obj):
    """What the panel over obj looked like: (carrier, others, values, old
    world box, cut-outs of obj's own). None without a panel."""
    import json
    import worktop
    if not worktop.covered(obj):
        return None
    t = worktop.carrier(obj) or obj
    rest = [m for m in worktop.group(t) if m is not obj]
    values = {n: getattr(t, n) for n in worktop.VALUES + ("WorktopMaxLength",) if hasattr(t, n)}
    values["Worktop"] = True
    try:
        own = [e for e in json.loads(getattr(obj, "CutOuts", "") or "[]")
               if isinstance(e, dict) and e.get("part") == "worktop"]
    except (ValueError, TypeError):
        own = []
    import FreeCAD
    return {"carrier": t, "rest": rest, "values": values, "box": worktop.board_box(t),
            "placement": FreeCAD.Placement(t.Placement), "own": own, "obj_box": _world_box(obj)}


def _box_to(pl_from, pl_to, box):
    """Box (x0, x1, y0, y1, z0, z1) in the system pl_from, seen in pl_to
    (a group's cabinets share their rotation, so it stays a box)."""
    import FreeCAD
    if box is None:
        return None
    m = pl_to.inverse().multiply(pl_from)
    pts = [m.multVec(FreeCAD.Vector(x, y, z)) for x in box[0:2] for y in box[2:4] for z in box[4:6]]
    return (min(p.x for p in pts), max(p.x for p in pts), min(p.y for p in pts),
            max(p.y for p in pts), min(p.z for p in pts), max(p.z for p in pts))


def _world_box(obj):
    bb = None
    try:
        group = obj.Document.getObject(f"{obj.Name}_Group")
        for k in (group.Group if group else []):
            if getattr(k, "Shape", None) is not None and not k.Shape.isNull():
                bb = k.Shape.BoundBox if bb is None else bb.united(k.Shape.BoundBox)
    except Exception:
        return None
    return bb


def _worktop_after(doc, obj, before, moved):
    """The panel without obj: the group shrinks (a carrier hands over to the
    left-most one left), cut-outs stay in the panel."""
    import json
    import worktop
    if before is None:
        return
    rest = before["rest"]
    t = before["carrier"]
    if t is obj:
        obj.WorktopWith = []
    else:
        t.WorktopWith = [m for m in worktop.members(t) if m is not obj]
    if not rest:
        return
    if len(rest) >= 2:
        carrier = worktop.group_set_pl(rest, source=t if t is not obj else None, without=obj)
    else:
        carrier = rest[0]
        carrier.WorktopWith = []
    if t is obj or len(rest) < 2:
        for m in rest:
            for n, v in before["values"].items():
                if n != "Worktop" and hasattr(m, n):
                    setattr(m, n, v)
        carrier.Worktop = True
    # obj's own cut-outs go to the new carrier
    if before["own"]:
        try:
            data = json.loads(getattr(carrier, "CutOuts", "") or "[]")
        except (ValueError, TypeError):
            data = []
        if not isinstance(data, list):
            data = []
        carrier.CutOuts = json.dumps(data + before["own"], ensure_ascii=False)
    for m in rest:
        m.touch()
    doc.recompute()
    import FreeCAD
    new_box = worktop.board_box(carrier)
    old_box = _box_to(before["placement"], carrier.Placement, before["box"])
    ob = before.get("obj_box")
    obj_box = None
    if ob is not None:
        obj_box = _box_to(FreeCAD.Placement(), carrier.Placement,
                          (ob.XMin, ob.XMax, ob.YMin, ob.YMax, ob.ZMin, ob.ZMax))
    _cut_outs_keep(old_box, new_box, rest, obj_box, moved, obj)
    doc.recompute()


def _cut_outs_keep(old, new, list_, obj_box, moved, obj):
    """Every worktop cut-out stays at its place in the room; with the gap
    closed, the ones on the side of the cabinets that moved go along by
    the width of the deleted cabinet."""
    import json
    import cut_out
    if not old or not new:
        return
    a1, a2 = cut_out.faces_axes(new)
    shift = {"x": 0.0, "y": 0.0, "z": 0.0}
    mid = None
    if moved and obj_box is not None:
        # how far the run moved, along the panel (from the box sizes)
        for axis, i in (("x", 0), ("y", 2)):
            d = (old[i + 1] - old[i]) - (new[i + 1] - new[i])
            if abs(d) > 0.5:
                # the side that kept its edge stays, the other one moved
                lo_kept = abs(old[i] - new[i]) < 0.5
                shift[axis] = -d if lo_kept else d
        mid = ((obj_box[0] + obj_box[1]) / 2.0, (obj_box[2] + obj_box[3]) / 2.0)
    for m in list_:
        try:
            data = json.loads(getattr(m, "CutOuts", "") or "[]")
        except (ValueError, TypeError):
            continue
        if not isinstance(data, list):
            continue
        changed = False
        for e in data:
            if not isinstance(e, dict) or e.get("part") != "worktop":
                continue
            w, h = cut_out.dims(e)
            moving = False
            if mid is not None:
                c = {}
                for axis, key, ref, size in ((a1, "a", "a_ref", w), (a2, "b", "b_ref", h)):
                    lo0, hi0 = cut_out._range(old, axis)
                    a = float(e.get(key) or 0)
                    c[axis] = (hi0 - a - size / 2.0) if e.get(ref) == "max" else (lo0 + a + size / 2.0)
                # on the moving side: away from the deleted cabinet's middle
                # in the direction opposite to the shift
                for axis, i in (("x", 0), ("y", 1)):
                    if shift[axis] and axis in c and (c[axis] - mid[i]) * shift[axis] < 0:
                        moving = True
            for axis, key, ref in ((a1, "a", "a_ref"), (a2, "b", "b_ref")):
                lo0, hi0 = cut_out._range(old, axis)
                lo1, hi1 = cut_out._range(new, axis)
                s_ = shift.get(axis, 0.0) if moving else 0.0
                d = (hi1 - hi0 - s_) if e.get(ref) == "max" else (lo0 - lo1 + s_)
                if abs(d) > 0.05:
                    e[key] = int(round(float(e.get(key) or 0) + d))
                    changed = True
        if changed:
            m.CutOuts = json.dumps(data, ensure_ascii=False)
            m.touch()
