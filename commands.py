"""
commands.py - FreeCAD commands for the cabinet configurator.

Imported when the workbench is activated; registers the commands.
"""

import os
import json

import FreeCAD
import FreeCADGui
import i18n

_tr = i18n.translator("commands")

_ICON_DIR = os.path.join(os.path.dirname(__file__), "icons")


# ── Command: new cabinet ──────────────────────────────────────────────────────

def _show_3d_now():
    """Fit the view to everything and redraw the 3D view right away (without
    the event loop: no waiting timers run in between)."""
    import view3d
    view3d.fit()
    try:
        FreeCADGui.ActiveDocument.ActiveView.graphicsView().viewport().repaint()
    except Exception:
        pass


class CmdCabinetNew:
    def GetResources(self):
        return {
            "Pixmap":   os.path.join(_ICON_DIR, "cabinet_new.svg"),
            "MenuText": _tr("New cabinet"),
            "ToolTip":  _tr("Create a new parametric cabinet"),
            "Accel":    "K, N",
        }

    def IsActive(self):
        return True

    def Activated(self):
        import settings as ES
        if not ES.get("_configured"):
            from settings_dialog import SettingsDialog
            SettingsDialog(note_text=(
                _tr("Before the first cabinet is created: briefly check the project defaults (board thicknesses, "
                    "gaps, drawer hardware, …). You can open these values again at any time with the settings "
                    "command in the toolbar.")
            )).exec_()
            # Counts as seen on "Cancel" too, no nagging again.
            if not ES.get("_configured"):
                ES.mark_configured()

        reference, result = self._find_attach()
        if reference is not None and result is None:
            # User cancelled the small attach dialog: consistent with
            # CmdCabinetAttach's cancel behaviour, the whole action stops, no
            # editor opens (user-confirmed).
            return
        if reference is None:
            # placed freely: which kind (cabinet_kinds.py, own start values)
            kind = self._ask_kind()
            if kind is None:
                return
        else:
            kind = result["kind"]

        # New (E7, D20): the cabinet is created right away with the default
        # values (or those of the template), then the editor opens. Everything
        # is ONE undo step; Cancel in the editor removes the cabinet.
        import FreeCAD as App
        import cabinet_editor
        import model
        from cabinet_feature import create_cabinet
        if FreeCADGui.Control.activeDialog():
            FreeCADGui.Control.showTaskView()     # close the open editor first
            return
        doc = App.activeDocument() or App.newDocument("Cabinet")
        template = reference if (reference is not None and result["take_over"]) else None
        doc.openTransaction(_tr("New cabinet"))
        new = create_cabinet(doc, kind)
        if template is not None:
            # "Korpus Neu" with a selected cabinet (user 2026-09-28): a new
            # cabinet with its values
            model.copy_values(template, new)
        elif result is not None and result.get("same_materials"):
            # another kind next to it: its own sizes and construction, the
            # neighbour's look (D72 a)
            model.copy_materials(reference, new)
        doc.recompute()

        if new is not None and reference is not None and result is not None:
            import cabinet_run as KF
            new.AttachedTo = reference
            new.AttachMounting = "wall" if result["wall"] else "floor"
            new.AttachSide = result["side"]
            # taken over: no filler towards the neighbour's side (user
            # 2026-11-19: a copy to the left of a cabinet with a filler on the
            # right had it on the right too, right between the two)
            # hangs on a neighbour: the run decides the position, no
            # wall values taken over (user 2026-11-19)
            if int(getattr(new, "RoomWall", 0) or 0):
                new.RoomWall = 0
            to_neighbours = {"left": "right", "right": "left"}.get(result["side"])

            def _pl_set(pos, typ):
                setattr(new, fillers.KIND_PROP[pos], typ)
            # Filler on the neighbour = there is a wall there: the new one goes
            # around the corner (user 2026-11-27, D462 b). It gets the same
            # filler towards the corner, none at its other end.
            import fillers
            ref_typ = fillers.typ(reference, result["side"]) if to_neighbours else "none"
            new_run = result["wall"] != result["ref_wall"]
            if to_neighbours and not new_run and ref_typ in ("filler", "front_filler"):
                _pl_set(to_neighbours, ref_typ)
                _pl_set(result["side"], "none")
            elif template is not None and to_neighbours:
                _pl_set(to_neighbours, "none")
            if template is not None and to_neighbours:
                # a copy has no outer side towards the original (D100 a, user
                # 2026-12-07: it stood between the two cabinets)
                prop = "CoverPanelLeft" if to_neighbours == "left" else "CoverPanelRight"
                if getattr(new, prop, False):
                    setattr(new, prop, False)
            if not result["wall"] and result["ref_wall"]:
                new.AttachYOffset = 0.0          # standing next to hanging
                if result["side"] == "same":
                    # below a wall cabinet: its width to start with (D a)
                    new.Width = float(reference.Width)
            if result["wall"] and not result["ref_wall"]:
                # Start of a new wall run above/next to a floor reference
                # (whether "same" or "beside", see cabinet_run.
                # apply_attach_at).
                new.AttachZMode  = result["z_mode"]
                new.AttachZOffset = result["z_offset"]
                new.AttachYOffset = result["y_offset"]
                # an own height in the dialog: this one doesn't follow the
                # kitchen (point 4)
                bottom = float(new.WorktopHeight) + float(new.KitchenWallGap)
                if result["z_mode"] != "absolute" or abs(float(result["z_offset"]) - bottom) > 0.05:
                    new.KitchenFollows = False
            model.kitchen_start(new)
            doc.recompute()
            import room_placement
            if room_placement.narrow_to_wall(new, reference, result["side"]):
                doc.recompute()
            KF.apply_attach_at(doc, new)
            if template is not None:
                # Copy (user 2026-11-29): do not copy the cut-outs of the worktop and
                # the end panels (D498); next to a cabinet with a worktop, under the
                # same worktop (D497, D499)
                import json as _json
                import worktop
                try:
                    out = _json.loads(new.CutOuts or "[]")
                except ValueError:
                    out = []
                out = [e for e in (out if isinstance(out, list) else []) if not (
                    isinstance(e, dict) and str(e.get("part", "")).startswith(("worktop", "end_panel_")))]
                text = _json.dumps(out, ensure_ascii=False) if out else ""
                if new.CutOuts != text:
                    new.CutOuts = text
                doc.recompute()
                if not result["wall"]:
                    worktop.connect(doc, new, reference)
            if not result["wall"]:
                # put into a gap under a worktop: goes under it (user 2026-12-15)
                import worktop
                if worktop.join_pl(new):
                    doc.recompute()
        elif new is not None:
            model.kitchen_start(new)          # height from the kitchen (point 4)
            if kind == "wall":
                # hangs freely: its underside at the kitchen's hang height
                pl = new.Placement
                pl.Base.z = float(new.WorktopHeight) + float(new.KitchenWallGap)
                new.Placement = pl
            # in the room: at the back wall next to the last one (4e, D293 a)
            import room_placement
            if room_placement.at_the_back_panel(doc, new):
                doc.recompute()
        if new is not None:
            # show 3D right away, BEFORE the editor is built (user
            # 2026-11-30: the tree was quick, 3D only came after the editor,
            # because building it blocks the event loop for ~1.5 s)
            _show_3d_now()
            # attached (e.g. wall cabinet on top) or placed at the wall in the
            # room: fit the view to everything, only once
            # the editor is open (user 2026-11-30: the new one lay
            # outside, you had to zoom yourself)
            try:
                from PySide6 import QtCore as _QC
            except ImportError:
                from PySide2 import QtCore as _QC
            import view3d
            _QC.QTimer.singleShot(0, view3d.fit)
        if new is not None:
            if cabinet_editor.open_(new, new=True) is None:
                doc.commitTransaction()
        else:
            doc.abortTransaction()

    _last_kind = "base"

    def _ask_kind(self):
        """Kind of a freely placed new cabinet: base, tall or wall cabinet.
        The last choice is preselected (Enter takes it). None = cancelled."""
        try:
            from PySide2 import QtWidgets
        except ImportError:
            from PySide6 import QtWidgets
        tr = i18n.translator("commands")
        dlg = QtWidgets.QDialog(FreeCADGui.getMainWindow())
        dlg.setWindowTitle(tr("New cabinet"))
        vbox = QtWidgets.QVBoxLayout(dlg)
        grp = QtWidgets.QGroupBox(tr("Kind"))
        vbox.addWidget(grp)
        row = QtWidgets.QHBoxLayout(grp)
        group = QtWidgets.QButtonGroup(dlg)
        buttons = {}
        for key, text in (("base", tr("Base cabinet")), ("tall", tr("Tall cabinet")),
                          ("wall", tr("Wall cabinet"))):
            rb = QtWidgets.QRadioButton(text)
            rb.setObjectName("kind_" + key)
            group.addButton(rb)
            row.addWidget(rb)
            buttons[key] = rb
        buttons.get(CmdCabinetNew._last_kind, buttons["base"]).setChecked(True)
        note = QtWidgets.QLabel(tr("Sizes and construction come from the settings of the cabinet kind."))
        note.setWordWrap(True)
        vbox.addWidget(note)
        btns = QtWidgets.QDialogButtonBox(
            QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        btns.accepted.connect(dlg.accept)
        btns.rejected.connect(dlg.reject)
        vbox.addWidget(btns)
        if dlg.exec_() != QtWidgets.QDialog.Accepted:
            return None
        kind = next(k for k, rb in buttons.items() if rb.isChecked())
        CmdCabinetNew._last_kind = kind
        return kind

    def _find_attach(self):
        """(reference, result) for the attach decision when creating.
        reference=None -> free placement, unchanged as before (no/multiple
        selection). With reference!=None, result=None: the small dialog was
        cancelled, OR the reference is itself a wall cabinet and has no free
        side left (the same restriction as for floor cabinets; unlike a FLOOR
        reference, no new wall run can be started here, since that WOULD be
        this reference itself)."""
        sel = [o for o in FreeCADGui.Selection.getSelection()
               if hasattr(o, "Proxy") and
               type(o.Proxy).__name__ in ("CabinetFeature", "ApplianceSpaceFeature")]
        if len(sel) != 1:
            return None, None
        reference = sel[0]

        import FreeCAD as App
        import cabinet_run as KF
        doc = App.activeDocument()
        ref_wall = getattr(reference, "AttachMounting", "floor") == "wall"
        # Two INDEPENDENT occupancy pools (user requirement 2026-09-29): a
        # wall cabinet that starts "beside" a floor reference keeps its own
        # left/right bookkeeping and ignores the floor run completely (and
        # the other way round).
        free_wall = {"left", "right"} - KF.taken_sides(doc, reference, "wall") \
            - KF.spatial_occupied(doc, reference, "wall")
        # "Above" only once per neighbour (D449 point 2: two wall cabinets
        # lay exactly on top of each other)
        self._equal_free = "same" not in KF.taken_sides(doc, reference, "wall")
        # a standing one may also go next to a wall cabinet (2026-11-29)
        free_bottom = {"left", "right"} - KF.taken_sides(doc, reference, "floor") \
            - KF.spatial_occupied(doc, reference, "floor")
        # a base cabinet directly below a wall cabinet (user 2026-12-14, D a)
        self._below_free = ref_wall and "same" not in KF.taken_sides(doc, reference, "floor") \
            and not KF.below_occupied(doc, reference)
        if ref_wall and not (free_wall or free_bottom or self._below_free):
            return None, None
        # not through a wall of the room (user 2026-12-16)
        import room_placement
        self._at_wall = {k: room_placement.sides_at_wall(reference, k) for k in ("floor", "wall")}
        free_wall -= self._at_wall["wall"]
        free_bottom -= self._at_wall["floor"]
        # with a floor reference ALWAYS reachable, even if free_bottom is
        # empty: "directly above" needs no side at all.
        result = self._ask_attach(reference, free_bottom, free_wall, ref_wall)
        return reference, result

    def _ask_attach(self, reference, free_bottom, free_wall, ref_wall, append=None):
        """Small attach dialog before the cabinet editor.

        Rebuilt after the user test 2026-11-07: "Directly above" was a
        checkbox that overrode the side radios, "Flush with neighbour
        top edge" meant different things depending on the position, and
        texts were cut off at a fixed dialog width. Now ONE choice per question:
          Kind     - base cabinet / wall cabinet (next to a wall cabinet,
                     wall cabinet is preselected, a standing one goes
                     beside it, 2026-11-29).
          Position - left beside / right beside / above ("above" only
                     for a NEW wall run, see cabinet_run.
                     _apply_wall_attach_direct_at). Occupied sides grey.
          Height   - new wall run only: bottom edge from the floor (absolute)
                     or relative to the reference (above: gap on its top
                     edge, beside: top edges equal + offset, see
                     cabinet_run._z_for_wall_run). Prefilled from the kitchen
                     worktop height + hang distance (kitchen.hang_distance,
                     the ONE hang setting, D81 user 2026-12-05): "on the
                     neighbour" is prefilled with the distance that lands at
                     the same height (above; beside the offset is 0),
                     as long as the user does not change the field themselves.
        Preselection (user test 2026-11-07): switching to wall cabinet always
        selects "above" (a side left over from the base cabinet was
        confusing), height starts with "bottom edge from floor". For a base
        cabinet no side is preselected, OK only once chosen; if only one side
        is free, it is preselected. Within the same kind a chosen side is kept
        (user bug report 2026-09-30: "springt zurueck auf Rechts").

        Two INDEPENDENT occupancy pools (free_bottom / free_wall, see
        _find_attach). ref_wall=True with a wall cabinet (continuing a
        wall run): only left/right from free_wall and 'take over', the same
        run logic as on the floor ("100% the same"), no height. With a base
        cabinet: left/right from free_bottom, on the floor, backs flush,
        without 'take over' (cabinet_run._is_new_floor_run).

        'Take over' does not exist for a NEW wall run (the floor reference
        is e.g. a tall cabinet; copying its dimensions/plinth onto a wall
        cabinet would be wrong).

        Returns as before (side/take_over/wall/ref_wall/z_mode/
        z_offset/y_offset). "Towards the front" in the dialog = -AttachYOffset
        (+ AttachYOffset = towards the wall, see cabinet_run_geometry.
        wall_cabinet_y_offset). Cancel -> None."""
        try:
            from PySide2 import QtCore, QtWidgets
        except ImportError:
            from PySide6 import QtCore, QtWidgets
        import settings as ES

        tr = i18n.translator("commands")
        standard = lambda path: float(ES.get(path))
        # one hang height (D81, user 2026-12-05): "on the neighbour, distance"
        # starts where "bottom edge from the floor" starts, worktop height +
        # hang distance, measured from the neighbour's top edge (never below it)
        try:
            import cabinet_run
            top = float(reference.Placement.Base.z) + cabinet_run._cabinet_total_height(reference)
            distance = max(0.0, standard("kitchen.worktop_height") + standard("kitchen.hang_distance") - top)
        except Exception:
            distance = standard("kitchen.hang_distance")

        dlg = QtWidgets.QDialog(FreeCADGui.getMainWindow())
        # append = the cabinet that already exists (attach cabinet, D449
        # point 3): the same dialog, without "take over"
        dlg.setWindowTitle(tr("Attach cabinet", "dialog") if append is not None else tr("New cabinet"))
        dlg.setMinimumWidth(380)
        vbox = QtWidgets.QVBoxLayout(dlg)
        head = QtWidgets.QLabel(
            tr("Attach „{0}“ to „{1}“. A corner is found automatically (matching filler on both sides)."
               ).format(append.Label, reference.Label) if append is not None
            else tr("Attach a new cabinet to „{0}“.").format(reference.Label))
        head.setWordWrap(True)
        vbox.addWidget(head)

        def _group(title):
            grp = QtWidgets.QGroupBox(title)
            vbox.addWidget(grp)
            return grp, QtWidgets.QVBoxLayout(grp)

        def _radio(text, name, button_group):
            rb = QtWidgets.QRadioButton(text)
            rb.setObjectName(name)
            button_group.addButton(rb)
            return rb

        def _mm(value, name):
            sb = QtWidgets.QDoubleSpinBox()
            sb.setObjectName(name)
            sb.setRange(-3000, 5000)
            sb.setDecimals(1)
            sb.setSingleStep(10)
            sb.setSuffix(" mm")
            sb.setValue(value)
            return sb

        # ── Kind ── (also next to a wall cabinet: a standing one beside it,
        # 2026-11-29; there wall cabinet is preselected)
        _grp, lay = _group(tr("Kind"))
        kind = QtWidgets.QButtonGroup(dlg)
        rb_under = _radio(tr("Base cabinet"), "kind_under", kind)
        # tall cabinet: stands like a base cabinet, its own start values
        # (cabinet_kinds.py); an existing cabinet keeps its kind
        rb_tall = _radio(tr("Tall cabinet"), "kind_tall", kind)
        rb_tall.setVisible(append is None)
        rb_hanging = _radio(tr("Wall cabinet"), "kind_hanging", kind)
        grid_row = QtWidgets.QHBoxLayout()
        grid_row.addWidget(rb_under)
        grid_row.addWidget(rb_tall)
        grid_row.addWidget(rb_hanging)
        grid_row.addStretch()
        lay.addLayout(grid_row)
        # next to a wall cabinet, wall cabinet only works with a free side;
        # next to a standing one always ("above")
        hanging_free = bool(free_wall) or not ref_wall
        below_free = bool(getattr(self, "_below_free", False))
        import cabinet_kinds
        ref_kind = cabinet_kinds.kind_of(reference)
        if (free_bottom or below_free) and not (ref_wall and hanging_free):
            (rb_tall if ref_kind == "tall" and append is None else rb_under).setChecked(True)
        else:
            rb_hanging.setChecked(True)
        if not free_bottom:
            rb_tall.setEnabled(False)
        for rb, free, text in ((rb_under, free_bottom or below_free, tr("Base cabinet: both sides are taken.")),
                               (rb_hanging, hanging_free, tr("Wall cabinet: both sides are taken."))):
            if not free:
                rb.setEnabled(False)
                if rb.isChecked() or (rb is rb_under and rb_tall.isChecked()):
                    (rb_hanging if rb is rb_under else rb_under).setChecked(True)
                note = QtWidgets.QLabel(text)
                note.setWordWrap(True)
                lay.addWidget(note)

        # ── Position ──
        _grp, lay = _group(tr("Position"))
        pos = QtWidgets.QButtonGroup(dlg)
        pos_rb = {}
        for key, text in (("left", tr("Beside on the left")),
                          ("right", tr("Beside on the right")),
                          ("same", tr("Above"))):
            pos_rb[key] = _radio(text, "pos_" + key, pos)
            lay.addWidget(pos_rb[key])
        pos_text = {k: rb.text() for k, rb in pos_rb.items()}

        # ── Height (new wall run only) ──
        grp_height, lay = _group(tr("Height"))
        height = QtWidgets.QButtonGroup(dlg)
        rb_abs = _radio(tr("Underside above the floor"), "height_abs", height)
        rb_rel = _radio("", "height_rel", height)
        rb_abs.setChecked(True)
        # underside from the kitchen: worktop height + gap (point 4)
        sb_abs = _mm(standard("kitchen.worktop_height") + standard("kitchen.hang_distance"), "sb_abs")
        sb_rel = _mm(0.0, "sb_rel")
        rel_edited = {"yes": False}
        sb_rel.valueChanged.connect(lambda *_: rel_edited.__setitem__("yes", True))
        sb_front = _mm(0.0, "sb_front")
        sb_front.setToolTip(tr("From the back panel of the neighbour. No effect at a corner."))
        raster = QtWidgets.QGridLayout()
        raster.addWidget(rb_abs, 0, 0)
        raster.addWidget(sb_abs, 0, 1)
        raster.addWidget(rb_rel, 1, 0)
        raster.addWidget(sb_rel, 1, 1)
        raster.addWidget(QtWidgets.QLabel(tr("Moved to the front")), 2, 0)
        raster.addWidget(sb_front, 2, 1)
        raster.setColumnStretch(0, 1)
        lay.addLayout(raster)

        cb_take_over = QtWidgets.QCheckBox(tr("Take over dimensions and interior"))
        cb_take_over.setObjectName("cb_take_over")
        cb_take_over.setToolTip(tr("From „{0}“").format(reference.Label))
        cb_take_over.setChecked(True)
        vbox.addWidget(cb_take_over)
        # another kind: built from its own settings, the look from the
        # neighbour (D72 a, user 2026-12-04)
        cb_materials = QtWidgets.QCheckBox(tr("Same materials as „{0}“").format(reference.Label))
        cb_materials.setObjectName("cb_materials")
        cb_materials.setToolTip(tr("Materials, decors, board thicknesses and grain. Sizes and construction "
                                   "come from the settings of the cabinet kind."))
        cb_materials.setChecked(True)
        vbox.addWidget(cb_materials)

        btns = QtWidgets.QDialogButtonBox(
            QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        btns.accepted.connect(dlg.accept)
        btns.rejected.connect(dlg.reject)
        vbox.addWidget(btns)
        ok = btns.button(QtWidgets.QDialogButtonBox.Ok)

        def _is_wall():
            return rb_hanging.isChecked()

        def _new_wall_run():
            return not ref_wall and rb_hanging.isChecked()

        def _new_floor_run():
            return ref_wall and not rb_hanging.isChecked()

        def _kind():
            return "wall" if rb_hanging.isChecked() else ("tall" if rb_tall.isChecked() else "base")

        def _can_take_over():
            # a copy only within one kind (D71 a)
            return (not _new_wall_run() and not _new_floor_run() and append is None
                    and _kind() == ref_kind)

        def _selected():
            return next((k for k, rb in pos_rb.items() if rb.isChecked()), None)

        was_wall_run = {"yes": False}

        def _sync(*_args):
            free = set(free_wall if _is_wall() else free_bottom)
            if _new_wall_run() and getattr(self, "_equal_free", True):
                free.add("same")
                if not was_wall_run["yes"]:
                    pos_rb["same"].setChecked(True)
            was_wall_run["yes"] = _new_wall_run()
            # below a wall cabinet: base cabinet only, a tall one would run
            # into it (user 2026-12-14)
            below = _new_floor_run() and rb_under.isChecked()
            if below and below_free:
                free.add("same")
            pos_text["same"] = tr("Below") if _new_floor_run() else tr("Above")
            for key, rb in pos_rb.items():
                rb.setVisible(key != "same" or _new_wall_run() or below)
                rb.setEnabled(key in free)
                at_wall = key in getattr(self, "_at_wall", {}).get("wall" if _is_wall() else "floor", ())
                rb.setText(pos_text[key] if key in free
                           else pos_text[key] + (tr(" (wall)") if at_wall else tr(" (taken)")))
                rb.setToolTip(tr("The wall of the room is there. To go around the corner, first give „{0}“ "
                                 "a filler on this side.").format(reference.Label)
                              if at_wall and key not in free else "")
            side = _selected()
            if side is not None and side not in free:
                # An exclusive group cannot be unchecked directly
                pos.setExclusive(False)
                pos_rb[side].setChecked(False)
                pos.setExclusive(True)
            if _selected() is None and len(free) == 1:
                pos_rb[next(iter(free))].setChecked(True)
            side = _selected()
            grp_height.setVisible(_new_wall_run())
            grp_height.setEnabled(side is not None)
            # say what is measured, from which cabinet (D82 a, user 2026-12-05)
            rb_rel.setText(tr("Gap above „{0}“").format(reference.Label) if side == "same"
                           else tr("Top edge level with „{0}“, plus").format(reference.Label))
            if not rel_edited["yes"]:
                sb_rel.blockSignals(True)
                sb_rel.setValue(distance if side == "same" else 0.0)
                sb_rel.blockSignals(False)
            sb_abs.setEnabled(rb_abs.isChecked())
            sb_rel.setEnabled(rb_rel.isChecked())
            cb_take_over.setVisible(_can_take_over())
            cb_materials.setVisible(append is None and not _can_take_over())
            ok.setEnabled(side is not None and
                          (not _new_wall_run() or height.checkedButton() is not None))
            dlg.adjustSize()

        for rb in list(pos_rb.values()) + [rb_abs, rb_rel, rb_under, rb_tall, rb_hanging]:
            rb.toggled.connect(_sync)
        _sync()

        if dlg.exec_() != QtWidgets.QDialog.Accepted:
            return None

        return {
            "side": _selected(),
            "take_over": cb_take_over.isChecked() and _can_take_over(),
            "same_materials": cb_materials.isChecked() and append is None and not _can_take_over(),
            "kind": _kind(),
            "wall": _is_wall(),
            "ref_wall": ref_wall,
            "z_mode": "absolute" if rb_abs.isChecked() else "relative",
            "z_offset": sb_abs.value() if rb_abs.isChecked() else sb_rel.value(),
            "y_offset": -sb_front.value(),
        }


def _only_with_proxy(sel):
    """Filters a raw FreeCADGui selection down to objects with a proxy
    (i.e. real addon objects like CabinetFeature/DrawerFeature/...).
    Needed because cabinet_selection.py (selection observer) automatically
    co-selects a cabinet's {Name}_Group when it is clicked, so the built-in
    App::Part highlight behaviour applies (see there). A group is a plain
    App::Part WITHOUT a proxy, so it is excluded here automatically.
    Without this filter all "exactly 1 selected" commands would wrongly
    see 2 objects as soon as a cabinet is selected."""
    return [o for o in sel if hasattr(o, "Proxy")]


# ── Command: edit cabinet ─────────────────────────────────────────────────────

class CmdCabinetEdit:
    def GetResources(self):
        return {
            "Pixmap":   os.path.join(_ICON_DIR, "cabinet_edit.svg"),
            "MenuText": _tr("Edit cabinet"),
            "ToolTip":  _tr("Edit the selected cabinet in the form"),
        }

    def IsActive(self):
        sel = FreeCADGui.Selection.getSelection()
        return self._get_cabinet(sel) is not None

    def Activated(self):
        sel = FreeCADGui.Selection.getSelection()
        obj = self._get_cabinet(sel)
        if obj:
            # Editor in the task panel (E1-E7, 2026-11-08; the old dialog
            # is now only its invisible field store, D20)
            import cabinet_editor
            cabinet_editor.open_(obj)

    @staticmethod
    def _get_cabinet(sel):
        sel = _only_with_proxy(sel)
        if len(sel) != 1:
            return None
        obj = sel[0]
        if hasattr(obj, "Proxy") and type(obj.Proxy).__name__ == "CabinetFeature":
            return obj
        return None


class CmdWorktop:
    """One worktop over several cabinets (step 3, D308 a/b, user
    2026-11-21): the selected cabinets, with only one its whole row.
    Only over cabinets of the same height (D310 b)."""

    def GetResources(self):
        return {
            "Pixmap":   os.path.join(_ICON_DIR, "board.svg"),
            "MenuText": _tr("Worktop over selection"),
            "ToolTip":  _tr("A worktop over the selected cabinets. If only one is selected: over its whole row. "
                            "Cabinets of two rows over a corner: one worktop over the corner.")
                        ,
        }

    @staticmethod
    def _selected():
        return [o for o in _only_with_proxy(FreeCADGui.Selection.getSelection())
                if type(o.Proxy).__name__ == "CabinetFeature"]

    def IsActive(self):
        return bool(self._selected())

    def Activated(self):
        import worktop
        try:
            from PySide2 import QtWidgets
        except ImportError:
            from PySide6 import QtWidgets
        list_ = self._selected()
        if len(list_) == 1:
            list_ = worktop.row_pl(list_[0])
        # around a corner (L worktop, D453): cabinets of two rows selected
        rows = worktop.rows_to_rotation(list_)
        if len(rows) == 2 and worktop.vertical(rows[0][0], rows[1][0]):
            error = worktop.corner_check_pl(rows)
            if error:
                QtWidgets.QMessageBox.information(FreeCADGui.getMainWindow(), _tr("Worktop"), error)
                return
            doc = list_[0].Document
            doc.openTransaction(_tr("Worktop over the corner"))
            worktop.corner_set_pl(rows)
            doc.commitTransaction()
            doc.recompute()
            return
        error = worktop.check_pl(list_)
        if error is None and len(list_) < 2:
            error = _tr("No cabinet with the same height stands next to this cabinet. Please select several.")
        if error:
            QtWidgets.QMessageBox.information(FreeCADGui.getMainWindow(), _tr("Worktop"), error)
            return
        doc = list_[0].Document
        doc.openTransaction(_tr("Worktop"))
        worktop.group_set_pl(list_)
        doc.commitTransaction()
        doc.recompute()


def _all_cabinet(doc):
    """Returns all cabinet objects in the document."""
    return [o for o in doc.Objects
            if hasattr(o, "Proxy") and type(o.Proxy).__name__ == "CabinetFeature"]


# ── Command: new drawer ───────────────────────────────────────────────────────

class CmdDrawerNew:
    def GetResources(self):
        return {
            "Pixmap":   os.path.join(_ICON_DIR, "drawer_new.svg"),
            "MenuText": _tr("New drawer"),
            "ToolTip":  _tr("Create a new parametric drawer"),
            "Accel":    "K, S",
        }

    def IsActive(self):
        return True

    def Activated(self):
        from drawer_panel import DrawerTaskPanel
        panel = DrawerTaskPanel()
        FreeCADGui.Control.showDialog(panel)


class CmdDrawerEdit:
    def GetResources(self):
        return {
            "Pixmap":   os.path.join(_ICON_DIR, "drawer_edit.svg"),
            "MenuText": _tr("Edit drawer"),
            "ToolTip":  _tr("Edit the selected drawer in the form"),
        }

    def IsActive(self):
        sel = FreeCADGui.Selection.getSelection()
        return self._get_drawer(sel) is not None

    def Activated(self):
        sel = FreeCADGui.Selection.getSelection()
        obj = self._get_drawer(sel)
        if obj:
            from drawer_panel import DrawerTaskPanel
            panel = DrawerTaskPanel(obj)
            FreeCADGui.Control.showDialog(panel)

    @staticmethod
    def _get_drawer(sel):
        if len(sel) != 1:
            return None
        obj = sel[0]
        if hasattr(obj, "Proxy") and type(obj.Proxy).__name__ == "DrawerFeature":
            return obj
        return None


# ── Command: open compartment ─────────────────────────────────────────────────

class CmdApplianceSpaceNew:
    def GetResources(self):
        return {
            "Pixmap":   os.path.join(_ICON_DIR, "appliance_space_new.svg"),
            "MenuText": _tr("New appliance space"),
            "ToolTip":  _tr("Placeholder for appliances (dishwasher, oven …)"),
        }

    def IsActive(self):
        return True

    def Activated(self):
        from appliance_space_panel import ApplianceSpaceDialog
        ApplianceSpaceDialog().exec_()


class CmdApplianceSpaceEdit:
    def GetResources(self):
        return {
            "Pixmap":   os.path.join(_ICON_DIR, "appliance_space_edit.svg"),
            "MenuText": _tr("Edit appliance space"),
            "ToolTip":  _tr("Edit the selected appliance space"),
        }

    def IsActive(self):
        return self._get_open_compartment() is not None

    def Activated(self):
        obj = self._get_open_compartment()
        if obj:
            from appliance_space_panel import ApplianceSpaceDialog
            ApplianceSpaceDialog(obj).exec_()

    def _get_open_compartment(self):
        sel = FreeCADGui.Selection.getSelection()
        if len(sel) != 1:
            return None
        obj = sel[0]
        if hasattr(obj, "Proxy") and type(obj.Proxy).__name__ == "ApplianceSpaceFeature":
            return obj
        return None


# ── Command: move cabinet ─────────────────────────────────────────────────────

class CmdCabinetMove:
    def GetResources(self):
        return {
            "Pixmap":   os.path.join(_ICON_DIR, "move.svg"),
            "MenuText": _tr("Move cabinet"),
            "ToolTip":  _tr("Move the selected cabinet freely to a new position (X/Y/Z)"),
        }

    def IsActive(self):
        return len(self._get_cabinet()) == 1

    def Activated(self):
        cabinets = self._get_cabinet()
        if len(cabinets) != 1:
            return
        obj = cabinets[0]

        try:
            from PySide2 import QtCore, QtWidgets
        except ImportError:
            from PySide6 import QtCore, QtWidgets

        dlg = QtWidgets.QDialog(FreeCADGui.getMainWindow())
        dlg.setWindowTitle(_tr("Move cabinet"))
        dlg.setFixedWidth(280)
        vbox = QtWidgets.QVBoxLayout(dlg)
        vbox.addWidget(QtWidgets.QLabel(_tr("„{0}“: new position (mm):").format(obj.Label)))

        base = obj.Placement.Base

        def _sb(value):
            sb = QtWidgets.QDoubleSpinBox()
            sb.setRange(-100000, 100000)
            sb.setDecimals(1)
            sb.setSingleStep(10)
            sb.setValue(float(value))
            return sb

        sb_x, sb_y, sb_z = _sb(base.x), _sb(base.y), _sb(base.z)
        form = QtWidgets.QFormLayout()
        form.addRow("X:", sb_x)
        form.addRow("Y:", sb_y)
        form.addRow("Z:", sb_z)
        vbox.addLayout(form)

        btns = QtWidgets.QDialogButtonBox(
            QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel
        )
        btns.accepted.connect(dlg.accept)
        btns.rejected.connect(dlg.reject)
        vbox.addWidget(btns)

        if dlg.exec_() != QtWidgets.QDialog.Accepted:
            return

        import FreeCAD as App
        import cabinet_run as KF
        doc = FreeCAD.activeDocument()
        target = App.Vector(sb_x.value(), sb_y.value(), sb_z.value())
        resolve = False
        if KF.check_shift(obj, target) == "resolve":
            tr = i18n.translator("commands")
            answer = QtWidgets.QMessageBox.question(
                FreeCADGui.getMainWindow(), tr("Move cabinet"),
                tr("„{0}“ hangs on „{1}“.\nThis position does not fit the connection.\n\nDetach and move?"
                   ).format(obj.Label, obj.AttachedTo.Label),
                QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No,
                QtWidgets.QMessageBox.No)
            if answer != QtWidgets.QMessageBox.Yes:
                return
            resolve = True
        KF.move(doc, obj, target, resolve)
        if type(getattr(obj, "Proxy", None)).__name__ == "CabinetFeature":
            # moved into a gap under a worktop: goes under it (user 2026-12-15)
            import worktop
            if worktop.join_pl(obj):
                doc.recompute()

    def _get_cabinet(self):
        return [o for o in FreeCADGui.Selection.getSelection()
                if hasattr(o, "Proxy") and
                type(o.Proxy).__name__ in ("CabinetFeature", "ApplianceSpaceFeature")]


# ── Command: attach cabinet ─────────────────────────────────────────────────

class CmdCabinetAttach:
    """Attaches the cabinet selected last to the one selected first
    (left or right). Selection order = predecessor first, just like the
    old arrange command. Whether a corner results is detected
    automatically from matching fillers on the two adjoining sides
    (see cabinet_run_geometry.is_corner); only left/right is chosen here."""

    def GetResources(self):
        return {
            "Pixmap":   os.path.join(_ICON_DIR, "attach.svg"),
            "MenuText": _tr("Attach cabinet"),
            "ToolTip":  _tr("Select 2 cabinets (order = predecessor first), attach the second left/right to the first")
                        ,
        }

    def IsActive(self):
        return len(self._get_cabinets()) == 2

    def Activated(self):
        cabinets = self._get_cabinets()
        if len(cabinets) != 2:
            return
        predecessor, new = cabinets

        import FreeCAD as App
        import cabinet_run as KF
        doc = App.activeDocument()
        # the same dialog as for a new cabinet (D449 point 3): base or
        # wall cabinet, left/right/above, height; occupied sides grey
        ref_wall = getattr(predecessor, "AttachMounting", "floor") == "wall"

        def free(kind):
            taken = KF.taken_sides(doc, predecessor, kind)
            if getattr(new, "AttachedTo", None) is predecessor:
                taken.discard(getattr(new, "AttachSide", ""))
            # where a cabinet already stands (not the new one itself)
            return taken | KF.spatial_occupied(doc, predecessor, kind, except_=new)
        free_wall = {"left", "right"} - free("wall")
        free_bottom = {"left", "right"} - free("floor")
        cmd = CmdCabinetNew()
        # not through a wall of the room (user 2026-12-16)
        import room_placement
        cmd._at_wall = {k: room_placement.sides_at_wall(predecessor, k, new) for k in ("floor", "wall")}
        free_wall -= cmd._at_wall["wall"]
        free_bottom -= cmd._at_wall["floor"]
        cmd._equal_free = "same" not in free("wall")
        # an appliance space knows only left/right
        cmd._below_free = ref_wall and type(new.Proxy).__name__ == "CabinetFeature" \
            and "same" not in free("floor") and not KF.below_occupied(doc, predecessor, except_=new)
        if not (free_wall or free_bottom or cmd._below_free or (cmd._equal_free and not ref_wall)):
            try:
                from PySide2 import QtWidgets
            except ImportError:
                from PySide6 import QtWidgets
            QtWidgets.QMessageBox.information(
                FreeCADGui.getMainWindow(), _tr("Attach cabinet", "dialog"),
                _tr("There is no free place left on „{0}“.").format(predecessor.Label))
            return
        result = cmd._ask_attach(predecessor, free_bottom, free_wall, ref_wall, append=new)
        if result is None:
            return
        doc.openTransaction(_tr("Attach cabinet", "dialog"))
        new.AttachedTo = predecessor
        new.AttachMounting = "wall" if result["wall"] else "floor"
        new.AttachSide = result["side"]
        if result["wall"] and not result["ref_wall"]:
            new.AttachZMode = result["z_mode"]
            new.AttachZOffset = result["z_offset"]
            new.AttachYOffset = result["y_offset"]
        elif not result["wall"] and result["ref_wall"]:
            new.AttachYOffset = 0.0              # standing next to hanging
        doc.recompute()
        KF.apply_attach_at(doc, new)
        if not result["wall"] and type(new.Proxy).__name__ == "CabinetFeature":
            import worktop
            if worktop.join_pl(new):
                doc.recompute()
        doc.commitTransaction()
        import view3d
        view3d.fit()                         # like for a new cabinet

    def _append(self, predecessor, new, side):
        import FreeCAD as App
        import cabinet_run as KF

        doc = App.activeDocument()
        new.AttachedTo = predecessor
        new.AttachSide = side
        doc.recompute()
        KF.apply_attach_at(doc, new)

    def _get_cabinets(self):
        return [o for o in FreeCADGui.Selection.getSelection()
                if hasattr(o, "Proxy") and
                type(o.Proxy).__name__ in ("CabinetFeature", "ApplianceSpaceFeature")]


# ── Command: new board ────────────────────────────────────────────────────────

class CmdBoardNew:
    def GetResources(self):
        return {
            "Pixmap":   os.path.join(_ICON_DIR, "board_new.svg"),
            "MenuText": _tr("New board"),
            "ToolTip":  _tr("Create a single parametric board (L × W × T + material type)"),
        }

    def IsActive(self):
        return True

    def Activated(self):
        from board_panel import BoardDialog
        BoardDialog().exec_()


class CmdBoardEdit:
    def GetResources(self):
        return {
            "Pixmap":   os.path.join(_ICON_DIR, "board_edit.svg"),
            "MenuText": _tr("Edit board"),
            "ToolTip":  _tr("Edit the selected board"),
        }

    def IsActive(self):
        return self._get_board() is not None

    def Activated(self):
        obj = self._get_board()
        if obj:
            from board_panel import BoardDialog
            BoardDialog(obj).exec_()

    def _get_board(self):
        sel = FreeCADGui.Selection.getSelection()
        if len(sel) != 1:
            return None
        obj = sel[0]
        if hasattr(obj, "Proxy") and type(obj.Proxy).__name__ == "BoardFeature":
            return obj
        return None


# ══════════════════════════════════════════════════════════════════════════════
# PLACEHOLDER COMMANDS (not implemented yet)
# ══════════════════════════════════════════════════════════════════════════════

def _placeholder_msg(title, msg):
    try:
        from PySide2 import QtWidgets
    except ImportError:
        from PySide6 import QtWidgets
    QtWidgets.QMessageBox.information(None, title, msg)


def _svg_selection_dialog(parent, sheets):
    """Which sheets to create (W5, D427, user: "maybe ask which
    drawings to generate ... maybe open none"): one tick box per sheet, all
    on; "Open overview afterwards" off. -> (set of keys, open) or None
    on cancel. Without sheets: all (the message comes afterwards)."""
    try:
        from PySide2 import QtWidgets, QtCore
    except ImportError:
        from PySide6 import QtWidgets, QtCore
    if not sheets:
        return None, False
    import part_groups
    tr = i18n.translator("commands")
    dlg = QtWidgets.QDialog(parent)
    dlg.setObjectName("svg_selection")
    dlg.setWindowTitle(tr("Drawing as SVG"))
    dlg.setMinimumWidth(380)
    v = QtWidgets.QVBoxLayout(dlg)
    v.addWidget(QtWidgets.QLabel(tr("Which sheets do you want to create?")))
    # Heading per part group (user 2026-11-26): one tick box for the
    # whole group, every sheet stays selectable on its own
    tree = QtWidgets.QTreeWidget()
    tree.setObjectName("svg_sheets")
    tree.setHeaderHidden(True)
    triple = getattr(QtCore.Qt, "ItemIsAutoTristate", None) or QtCore.Qt.ItemIsTristate
    groups = {}
    grid_row = list(part_groups.CATEGORY_ORDER)
    sheets_n = [(b[0], b[1], b[2] if len(b) > 2 else None) for b in sheets]
    for _s, _t, g in sheets_n:
        if g and g not in grid_row:
            grid_row.append(g)
    sheets_n.sort(key=lambda b: -1 if b[0] == "overview" else
                    (len(grid_row) if b[2] is None else grid_row.index(b[2])))
    sheet_items = []
    for key, title, group in sheets_n:
        if group:
            parent_widget = groups.get(group)
            if parent_widget is None:
                parent_widget = QtWidgets.QTreeWidgetItem(tree, [tr(part_groups.category_name(group))])
                parent_widget.setFlags(parent_widget.flags() | QtCore.Qt.ItemIsUserCheckable | triple)
                parent_widget.setCheckState(0, QtCore.Qt.Checked)
                groups[group] = parent_widget
            it = QtWidgets.QTreeWidgetItem(parent_widget, [title])
        else:
            it = QtWidgets.QTreeWidgetItem(tree, [title])
        it.setData(0, QtCore.Qt.UserRole, key)
        it.setFlags(it.flags() | QtCore.Qt.ItemIsUserCheckable)
        it.setCheckState(0, QtCore.Qt.Checked)
        sheet_items.append(it)
    tree.setMinimumHeight(260)
    v.addWidget(tree)
    row = QtWidgets.QHBoxLayout()

    def all_(at):
        state = QtCore.Qt.Checked if at else QtCore.Qt.Unchecked
        for it in sheet_items:
            it.setCheckState(0, state)
    for text, at in ((tr("All"), True), (tr("None"), False)):
        b = QtWidgets.QPushButton(text)
        b.clicked.connect(lambda _c=False, a=at: all_(a))
        row.addWidget(b)
    row.addStretch()
    v.addLayout(row)
    # opens all sheets in one page with a tick box per layer (D480)
    cb = QtWidgets.QCheckBox(tr("Open in the browser afterwards"))
    cb.setObjectName("svg_open")
    v.addWidget(cb)
    buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
    buttons.button(QtWidgets.QDialogButtonBox.Ok).setText(tr("Create"))
    buttons.button(QtWidgets.QDialogButtonBox.Cancel).setText(tr("Cancel"))
    buttons.accepted.connect(dlg.accept)
    buttons.rejected.connect(dlg.reject)
    v.addWidget(buttons)

    def check(*_a):
        buttons.button(QtWidgets.QDialogButtonBox.Ok).setEnabled(any(
            it.checkState(0) == QtCore.Qt.Checked for it in sheet_items))
    tree.itemChanged.connect(check)
    tree.expandAll()
    if not dlg.exec_():
        return None
    selected = {it.data(0, QtCore.Qt.UserRole) for it in sheet_items
                if it.checkState(0) == QtCore.Qt.Checked}
    return selected, cb.isChecked()


def _svg_done_dialog(parent, title, paths, html=None):
    """Readable success message for the SVG export: count + folder once,
    below it only the file names (instead of the same absolute path N
    times in a QMessageBox). Button 'open folder'."""
    try:
        from PySide2 import QtWidgets, QtCore, QtGui
    except ImportError:
        from PySide6 import QtWidgets, QtCore, QtGui

    if not paths:
        QtWidgets.QMessageBox.warning(parent, _tr("Error"), _tr("No SVG file created."))
        return

    folder = os.path.dirname(paths[0])
    names  = sorted(os.path.basename(p) for p in paths)

    dlg = QtWidgets.QDialog(parent)
    dlg.setWindowTitle(title)
    dlg.setMinimumWidth(480)
    v = QtWidgets.QVBoxLayout(dlg)

    v.addWidget(QtWidgets.QLabel("<b>" + _tr("{0} SVG sheets created").format(len(paths)) + "</b>"))
    lbl_folder = QtWidgets.QLabel(folder)
    lbl_folder.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
    lbl_folder.setStyleSheet("color: gray;")
    v.addWidget(lbl_folder)

    list_ = QtWidgets.QListWidget()
    list_.addItems(names)
    list_.setMaximumHeight(260)
    list_.setAlternatingRowColors(True)
    list_.setToolTip(_tr("Double click opens the sheet."))
    # Double click opens a sheet (W5: nothing automatic any more)
    import open_with_system
    list_.itemDoubleClicked.connect(lambda it: open_with_system.open_(os.path.join(folder, it.text())))
    v.addWidget(list_)

    row = QtWidgets.QHBoxLayout()
    if html:
        # all sheets on one page, with a tick box per layer (D480)
        btn_html = QtWidgets.QPushButton(_tr("Open in the browser"))
        btn_html.setObjectName("svg_html")
        btn_html.setToolTip(_tr("All sheets on one page. With ticks you hide connectors, hinges and more. What you "
                                "see is printed.")
                            )
        btn_html.clicked.connect(lambda: open_with_system.open_(html))
        row.addWidget(btn_html)
    btn_open = QtWidgets.QPushButton(_tr("Open folder"))
    # own process with a clean environment (AppImage, user 2026-11-26: hangs)
    btn_open.clicked.connect(lambda: open_with_system.open_(folder))
    btn_close = QtWidgets.QPushButton(_tr("Close"))
    btn_close.clicked.connect(dlg.accept)
    row.addWidget(btn_open)
    row.addStretch()
    row.addWidget(btn_close)
    v.addLayout(row)

    dlg.exec_()


class CmdOverallSvg:
    """Overall drawing of all cabinets of the file (D422): floor plan, one
    view per wall, iso view on an A3 sheet (overall_svg.py)."""
    def GetResources(self):
        return {
            "MenuText": _tr("Overall drawing as SVG"),
            "ToolTip":  _tr("All cabinets of the file on one sheet: floor plan, view per wall, iso view"),
            "Pixmap":   os.path.join(_ICON_DIR, "svg_export.svg"),
        }

    def IsActive(self):
        import overall_svg
        return bool(overall_svg.cabinets(FreeCAD.ActiveDocument))

    def Activated(self):
        import overall_svg
        path = overall_svg.create(FreeCAD.ActiveDocument)
        _svg_done_dialog(FreeCADGui.getMainWindow(), _tr("Overall drawing created"),
                           [path] if path else [])


class CmdSvg:
    """SVG drawing: our own generator instead of TechDraw (see svg_builder.py)."""
    def GetResources(self):
        return {
            "MenuText": _tr("Drawing as SVG"),
            "ToolTip":  _tr("Create a workshop drawing as SVG file(s) (own generator, no TechDraw)"),
            "Pixmap":   os.path.join(_ICON_DIR, "svg_export.svg"),
        }

    def IsActive(self):
        obj = self._get_supported()
        return obj is not None

    def Activated(self):
        obj = self._get_supported()
        if obj is None:
            return
        proxy_name = type(obj.Proxy).__name__
        if proxy_name == "CabinetFeature":
            import cabinet_svg
            choice = _svg_selection_dialog(FreeCADGui.getMainWindow(), cabinet_svg.sheets(obj))
            if choice is None:
                return
            paths = cabinet_svg.create_cabinet_svg(obj, selection=choice[0], open_=choice[1])
            html = cabinet_svg.html_path(obj)
            if paths and os.path.exists(html):
                _svg_done_dialog(FreeCADGui.getMainWindow(), _tr("SVG created"), paths, html=html)
                return
        elif proxy_name == "DrawerFeature":
            from drawer_svg import create_drawer_svg
            paths = create_drawer_svg(obj)
        else:
            _placeholder_msg(_tr("Drawing as SVG"),
                _tr("The SVG drawing does not support this object type yet."))
            return

        _svg_done_dialog(FreeCADGui.getMainWindow(), _tr("SVG created"), paths)

    def _get_supported(self):
        sel = _only_with_proxy(FreeCADGui.Selection.getSelection())
        if len(sel) != 1:
            return None
        obj = sel[0]
        if type(obj.Proxy).__name__ in ("DrawerFeature", "CabinetFeature"):
            return obj
        return None


class CmdCutList:
    """Cutting optimisation: split boards optimally."""
    def GetResources(self):
        return {
            "MenuText": _tr("Cut list"),
            "ToolTip":  _tr("Cut list of all cabinets: per material and thickness, with edges, pre-cut and PDF"),
            "Pixmap":   os.path.join(_ICON_DIR, "cutting.svg"),
        }
    def IsActive(self):
        return FreeCAD.activeDocument() is not None
    def Activated(self):
        # new cut list (step 3, user 2026-11-14, D223: the old
        # cutting dialog is gone)
        from cut_list_dialog import CutListDialog
        dlg = CutListDialog(FreeCADGui.getMainWindow())
        (getattr(dlg, "exec", None) or dlg.exec_)()


class CmdSettings:
    """Project settings: global defaults for new objects."""
    def GetResources(self):
        return {
            "MenuText": _tr("Settings"),
            "ToolTip":  _tr("Edit the project defaults (apply to newly created cabinet/drawer objects)"),
            "Pixmap":   os.path.join(_ICON_DIR, "settings.svg"),
        }

    def IsActive(self):
        return True

    def Activated(self):
        import settings as ES
        from settings_dialog import SettingsDialog
        if SettingsDialog().exec_():
            pass
        elif not ES.get("_configured"):
            ES.mark_configured()


# ── Command: feedback (plan schrankdesigner-r1.md, user 2026-12-12) ──────────

class CmdFeedback:
    """A problem or a suggestion, sent without an account (feedback_dialog.py)."""
    def GetResources(self):
        return {
            "MenuText": _tr("Feedback ..."),
            "ToolTip":  _tr("Report a problem or suggest an idea"),
            "Pixmap":   os.path.join(_ICON_DIR, "feedback.svg"),
        }

    def IsActive(self):
        return True

    def Activated(self):
        import FreeCADGui
        from feedback_dialog import FeedbackDialog
        FeedbackDialog(FreeCADGui.getMainWindow()).exec_()


class CmdTreeFold:
    """Fold every cabinet in the model tree shut (tree_fold.py, user
    2026-12-14): in a kitchen the tree opens up while you click around."""
    def GetResources(self):
        return {
            "MenuText": _tr("Fold the tree"),
            "ToolTip":  _tr("Fold all cabinets in the model tree, so only one line per cabinet shows"),
            "Pixmap":   os.path.join(_ICON_DIR, "tree_fold.svg"),
        }

    def IsActive(self):
        import FreeCAD
        return FreeCAD.ActiveDocument is not None

    def Activated(self):
        import FreeCAD
        import tree_fold
        tree_fold.fold_all(FreeCAD.ActiveDocument)


# ── Command: room (D245, room step 1, user 2026-11-16) ────────────────────────

class CmdRoofSlope:
    """The room of the file: walls, ceiling, roof slopes, which cabinets
    follow the ceiling (room_dialog.py)."""
    def GetResources(self):
        return {
            "MenuText": _tr("Room"),
            "ToolTip":  _tr("Room of the file: walls, ceiling and roof slopes. Select cabinets that follow the ceiling"),
            "Pixmap":   os.path.join(_ICON_DIR, "roof_slope.svg"),
        }
    def IsActive(self):
        # also without a file: first the room, then the cabinets (room 4a,
        # user 2026-11-17)
        return True
    def Activated(self):
        from room_dialog import RoomDialog
        new = FreeCAD.activeDocument() is None
        doc = FreeCAD.activeDocument() or FreeCAD.newDocument("Cabinet")
        RoomDialog(FreeCADGui.getMainWindow(), doc=doc).exec_()
        # cancelled and nothing in it: close the empty new file again
        if new and not doc.Objects and FreeCAD.getDocument(doc.Name) is not None:
            FreeCAD.closeDocument(doc.Name)


# ── Command: send to Furnier-Planer (step 5, user 2026-11-15) ───────────────

class CmdPlannerSend:
    """Cabinets as STEP + parts list to the Furnier-Planer; signed in
    to the account, otherwise without an account (planner_send_dialog.py)."""
    def GetResources(self):
        return {
            "MenuText": _tr("Send to Furnier-Planer"),
            "ToolTip":  _tr("Send the cabinets to the Furnier-Planer, choose veneer and order there"),
            "Pixmap":   os.path.join(_ICON_DIR, "furnier_planer.svg"),
        }
    def IsActive(self):
        return FreeCAD.activeDocument() is not None
    def Activated(self):
        from planner_send_dialog import PlannerSendDialog
        PlannerSendDialog(FreeCADGui.getMainWindow()).exec_()


# ── Registrierung ─────────────────────────────────────────────────────────────

FreeCADGui.addCommand("SchrankDesigner_BoardNew",               CmdBoardNew())
FreeCADGui.addCommand("SchrankDesigner_BoardEdit",         CmdBoardEdit())
FreeCADGui.addCommand("SchrankDesigner_CabinetNew",               CmdCabinetNew())
FreeCADGui.addCommand("SchrankDesigner_CabinetEdit",         CmdCabinetEdit())
FreeCADGui.addCommand("SchrankDesigner_CabinetMove",        CmdCabinetMove())
FreeCADGui.addCommand("SchrankDesigner_TreeFold",           CmdTreeFold())
FreeCADGui.addCommand("SchrankDesigner_Worktop",       CmdWorktop())
FreeCADGui.addCommand("SchrankDesigner_CabinetAttach",          CmdCabinetAttach())
FreeCADGui.addCommand("SchrankDesigner_ApplianceSpaceNew",              CmdApplianceSpaceNew())
FreeCADGui.addCommand("SchrankDesigner_ApplianceSpaceEdit",       CmdApplianceSpaceEdit())
FreeCADGui.addCommand("SchrankDesigner_DrawerNew",           CmdDrawerNew())
FreeCADGui.addCommand("SchrankDesigner_DrawerEdit",    CmdDrawerEdit())
FreeCADGui.addCommand("SchrankDesigner_Svg",                CmdSvg())
FreeCADGui.addCommand("SchrankDesigner_OverallSvg",          CmdOverallSvg())
FreeCADGui.addCommand("SchrankDesigner_CutList",          CmdCutList())
FreeCADGui.addCommand("SchrankDesigner_PlannerSend",      CmdPlannerSend())
FreeCADGui.addCommand("SchrankDesigner_RoofSlope",       CmdRoofSlope())
FreeCADGui.addCommand("SchrankDesigner_Settings",      CmdSettings())
FreeCADGui.addCommand("SchrankDesigner_Feedback",      CmdFeedback())
