"""
compartment_page.py - the page of a compartment or a divided area in the
cabinet editor.

Round navigation, step 5 (user 2026-11-11, draft v7): one form with a
column of labels instead of three frames with picture tiles. The rows
always stand in the same place:
  divide   undivided | fixed shelves | partitions
           (area: below it parts equal|size and the sizes)
  front    per compartment | open | door | drawers
           (below it hinge side or kind and their fields)
  inside   per compartment | empty | shelves | inner drawers
Text only (D142). What doesn't fit is grey, the tooltip says why.
"Je Fach" replaces the check box "One front over all parts". Thickness,
setback and edge band of the dividers are on the board's page
(cabinet_editor._divider3d_page).

The data and the logic of the drawer/door fields stay in the
InteriorWidget; the page borrows its fields into its rows.
"""

try:
    from PySide2 import QtWidgets, QtCore
except ImportError:
    from PySide6 import QtWidgets, QtCore

import json

import choices
import cut_list
import divider
import feature_switches
import editor_style
from interior_dialog import exact_box, built_set
import i18n

_tr = i18n.translator("compartment_page")

DOOR = choices.DOORS
STANDARD_H = 250      # start height of a drawer without its own front (user 2026-11-09)
SK = choices.DRAWERS



_HOLDER = None


def _holder():
    """A new page row waits in this hidden holder until the form takes it. A
    widget without a parent is a window: setting it visible before that
    flashed it in the middle of the screen (Windows, user 2026-12-14, the
    same as 1e1c5d7 in widgets.py)."""
    global _HOLDER
    if _HOLDER is None:
        _HOLDER = QtWidgets.QWidget()
    return _HOLDER


def _new_row():
    return QtWidgets.QWidget(_holder())


class DepthRows(QtWidgets.QWidget):
    """Depth (nominal length) per drawer (D196, user 2026-11-13: "i cant set
    different depth for drawers"): one choice per drawer, first "wie Fach:
    500 mm". Own block under the drawer rows, there is no room left in the
    width there. Only from two drawers (with one it is the compartment depth).
    Stored: for drawers with gap + height (inner drawer, behind a door)
    slot["nl"], for built-in drawers node["drawer_nls"] in row order (row 1 =
    top, like drawer_exact).
    Rebuilds when the number of drawers changes (user 2026-11-13: for
    built-in the block only appeared after switching to inner and back)."""

    def __init__(self, side):
        super().__init__(_holder())
        self._editor_own = True
        self.side = side
        self.selection = []
        self._grid = QtWidgets.QGridLayout(self)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setHorizontalSpacing(6)
        side._depths = self
        if (side.node.get("front") or "") == "drawer":
            # for built-in the count only changes the rows, not the page
            side.ia._sb_sk_n.valueChanged.connect(self.new)
        self.new()

    def new(self, *_):
        try:
            self._new()
        except RuntimeError:        # block of a page already dropped
            pass

    def _new(self):
        ia, node = self.side.ia, self.side.node
        while self._grid.count():
            w = self._grid.takeAt(0).widget()
            if w is not None:
                w.deleteLater()
        self.selection = []
        if node.get("drawer_none"):            # 0 drawers (D466): no depths
            self.hide()
            return
        self.with_slots = (node.get("front") or "") != "drawer"
        if self.with_slots:
            self.slots = sorted(node.get("drawer_slots") or [], key=lambda s: float(s.get("start") or 0))
            n = len(self.slots)
            values = [s.get("nl") for s in self.slots]
            names = [_tr("Drawer {0}").format(i + 1) + (_tr(" (bottom)") if i == 0 and n > 1 else
                                      _tr(" (top)") if i == n - 1 and n > 1 else "") for i in range(n)]
        else:
            n = max(1, int(node.get("drawer_n") or 1))
            values = list(node.get("drawer_nls") or [])
            names = [_tr("Drawer {0}").format(i + 1) + (_tr(" (top)") if i == 0 else _tr(" (bottom)") if i == n - 1 else "")
                     for i in range(n)]
        values += [None] * (n - len(values))
        combo = ia._combo_sk_nl
        lengths = []
        for i in range(combo.count()):
            try:
                lengths.append(int(combo.itemText(i).replace(" mm", "").strip()))
            except ValueError:
                pass
        compartment = node.get("drawer_nl")
        nl_row = getattr(self.side, "_nl_row", None)
        try:
            if nl_row is not None and not _hidden(self.side.ia._sk_actro_row):
                # one drawer: depth there; from two: here per drawer
                nl_row.setVisible(n < 2 or not lengths)
        except RuntimeError:
            pass
        if n < 2 or not lengths:
            self.hide()
            return
        head = QtWidgets.QLabel(_tr("Depth (nominal length)"))
        head.setStyleSheet("font-weight: 600;")
        self._grid.addWidget(head, 0, 1)
        for i in range(n):
            self._grid.addWidget(_name(names[i] + ":", self._grid), i + 1, 0)
            cb = QtWidgets.QComboBox()
            cb.setObjectName(f"sk_depth_{i + 1}")
            cb.addItem(_tr("{0} mm (default)").format(compartment) if compartment else _tr("Default"), 0)
            for nl in lengths:
                cb.addItem(f"{nl} mm", nl)
            w = int(values[i] or 0)
            if w and w not in lengths:
                # no longer fits (cabinet shallower): stays visible, the build takes the
                # longest that fits
                cb.addItem(_tr("{0} mm (does not fit)").format(w), w)
            cb.setCurrentIndex(max(0, cb.findData(w)) if w else 0)
            cb.currentIndexChanged.connect(self._write)
            self._grid.addWidget(cb, i + 1, 1)
            self.selection.append(cb)
        self._grid.setColumnStretch(2, 1)
        self.show()

    def _write(self, *_):
        values = [int(cb.currentData() or 0) for cb in self.selection]
        node = self.side.node
        if self.with_slots:
            for slot, w in zip(self.slots, values):
                if w:
                    slot["nl"] = w
                else:
                    slot.pop("nl", None)
        elif any(values):
            node["drawer_nls"] = values
        else:
            node.pop("drawer_nls", None)
        self.side.ia._populate()


class PositionRows(QtWidgets.QWidget):
    """Where the drawers of this compartment really sit, as built (wish
    2026-11-12, user 2026-12-15): only to read. On the 32 grid a drawer moves
    to the next hole, so this can differ from what was entered. Values from the
    build list ("runner": path, nr, box, z). Order and names like the rows
    above (built-in: from the top, inner: from the bottom)."""

    def __init__(self, side):
        super().__init__(_holder())
        self._editor_own = True
        self.side = side
        self.setObjectName("drawer_positions")
        self._grid = QtWidgets.QGridLayout(self)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setHorizontalSpacing(10)
        self.values = []
        side.ed.__dict__.setdefault("_to_build", []).append(self.new)
        self.new()

    def _built(self):
        """[{nr, below, gap, height, hole, grid}] from the bottom, mm from the
        cabinet's bottom edge (without plinth)."""
        import hinge_calc
        import interior_builder
        obj = self.side.ed.obj
        leaf = next((l for l in self.side.ia._leaves if l["path"] == self.side.path), None)
        if leaf is None:
            return []
        uk, hole0 = hinge_calc.cabinet_uk_z(obj), hinge_calc.first_hole_z(obj)
        under = interior_builder.compute_ia_bounds(obj)["z0"] + float(leaf["z0"])
        found = {}
        for p in json.loads(obj.BuildList or "[]"):
            r = p.get("runner") if isinstance(p, dict) else None
            if isinstance(r, dict) and r.get("box") and list(r.get("path") or []) == list(self.side.path):
                found[int(r["nr"])] = r
        out = []
        for nr in sorted(found):
            (z, h), hole = found[nr]["box"], float(found[nr]["z"])
            n = (hole - hole0) / 32.0
            out.append({"nr": nr, "below": z - uk, "gap": z - under, "height": h,
                        "hole": hole - uk, "grid": abs(n - round(n)) < 0.01})
            under = z + h
        return out

    def new(self, *_):
        try:
            self._new()
        except RuntimeError:        # rows of a page already gone
            dest = getattr(self.side.ed, "_to_build", [])
            if self.new in dest:
                dest.remove(self.new)

    def _new(self):
        while self._grid.count():
            w = self._grid.takeAt(0).widget()
            if w is not None:
                w.deleteLater()
        self.values = []
        node = self.side.node
        if not node.get("drawer_none"):
            try:
                self.values = self._built()
            except (ValueError, TypeError, KeyError, AttributeError):
                self.values = []
        if not self.values:
            self.hide()
            return
        built_in = (node.get("front") or "") == "drawer"
        n = max(1, int(node.get("drawer_n") or 1)) if built_in else len(node.get("drawer_slots") or [1])
        head = QtWidgets.QLabel(_tr("Position as built (mm)"))
        head.setObjectName("drawer_positions_head")
        head.setStyleSheet("font-weight: 600;")
        self._grid.addWidget(head, 0, 1, 1, 5)
        for column, (text, tip) in enumerate((
                (_tr("Underside"), _tr("Underside of the box, from the bottom edge of the cabinet (without plinth)")),
                (_tr("Gap below"), _tr("Clear gap to the box below or to the bottom of the compartment")),
                (_tr("Height"), _tr("Height of the box as built")),
                (_tr("Hole row"), _tr("Holes for the runner, from the bottom edge of the cabinet (without plinth)")),
                (_tr("Grid"), _tr("✓ = the runner sits on the 32 grid"))), 1):
            lbl = QtWidgets.QLabel(text)
            lbl.setToolTip(tip)
            self._grid.addWidget(lbl, 1, column, QtCore.Qt.AlignRight)
        rows = list(reversed(self.values)) if built_in else self.values
        for row, v in enumerate(rows, 2):
            # built-in: number 1 is the top drawer, like in the rows above
            no = n + 1 - v["nr"] if built_in else v["nr"]
            where = "" if n < 2 else _tr(" (bottom)") if v["nr"] == 1 else _tr(" (top)") if v["nr"] == n else ""
            self._grid.addWidget(_name(_tr("Drawer {0}").format(no) + where + ":", self._grid), row, 0)
            texts = [cut_list.number(v[k]) for k in ("below", "gap", "height", "hole")] + ["✓" if v["grid"] else "–"]
            for column, text in enumerate(texts, 1):
                lbl = QtWidgets.QLabel(text)
                lbl.setObjectName(f"sk_place_{no}_{column}")
                self._grid.addWidget(lbl, row, column, QtCore.Qt.AlignRight)
        self._grid.setColumnStretch(6, 1)
        self.show()


class HingeRows(QtWidgets.QWidget):
    """Hinges per door (point 3, user 2026-12-02, S1-S11): Automatisch shows
    the cup heights, 32er-Raster and Frei let you set them. Values are cup
    centres from the door's bottom edge (S3, D565). Stored in
    node["hinges"][key], key = door number from the bottom of the stack
    plus L/R for "2 doors"; missing = Automatisch (S10). Values that break a
    limit are not stored, the row says why (S6)."""

    KINDS = (("auto", _tr("Automatic")), ("grid", _tr("32 grid")), ("free", _tr("Free")),
             ("none", _tr("None")))

    def __init__(self, side):
        super().__init__(_holder())
        self._editor_own = True
        self.side = side
        self._grid = QtWidgets.QGridLayout(self)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setHorizontalSpacing(6)
        side._hinges = self
        self._reason = {}             # key -> why the last input was not taken
        dest = side.ed.__dict__.setdefault("_to_build", [])
        dest.append(self.new)
        self.new()

    # ── data ──────────────────────────────────────────────────────────────

    def _doors(self):
        """[(key, name)] of this leaf's doors, lowest first."""
        node = self.side.node
        front = node.get("front") or ""
        n = max(1, int(node.get("drawer_n") or 1))
        out = []
        for i in range(n):
            stack = "" if n == 1 else _tr("Door {0}").format(i + 1) + (
                _tr(" (bottom)") if i == 0 else _tr(" (top)") if i == n - 1 else "")
            if front == "door_pair":
                for s_, t_ in (("L", _tr("left")), ("R", _tr("right"))):
                    out.append((f"{i + 1}{s_}", (stack + " " + t_).strip()))
            else:
                out.append((f"{i + 1}", stack or _tr("Door")))
        return out

    def _built(self):
        """{key: door_hardware} of this leaf from the last build."""
        try:
            import hinge_calc
            obj = self.side.ed.obj
            z0 = hinge_calc.first_hole_z(obj)
            out = {}
            for t in hinge_calc.cup_hinges(obj):
                if list(t.get("path") or []) == list(self.side.path):
                    out[t.get("key")] = dict(t, z_hole0=z0)
            return out
        except Exception:
            return {}

    def _own(self, key):
        e = (self.side.node.get("hinges") or {}).get(key)
        return e if isinstance(e, dict) else None

    # ── rows ──────────────────────────────────────────────────────────────

    def new(self, *_):
        try:
            self._new()
        except RuntimeError:        # rows of a page already gone
            dest = getattr(self.side.ed, "_to_build", [])
            if self.new in dest:
                dest.remove(self.new)

    def _new(self):
        while self._grid.count():
            w = self._grid.takeAt(0).widget()
            if w is not None:
                w.deleteLater()
        built = self._built()
        head = QtWidgets.QLabel(_tr("Hinges (cup centre from the bottom edge of the door)"))
        head.setStyleSheet("font-weight: 600;")
        self._grid.addWidget(head, 0, 1)
        row = 1
        for key, name in self._doors():
            self._grid.addWidget(_name(name + ":", self._grid), row, 0)
            self._grid.addWidget(self._door_row(key, built.get(key)), row, 1)
            row += 1
        self._grid.setColumnStretch(2, 1)

    def _door_row(self, key, tb):
        import hinge_calc
        w = _new_row()
        w._editor_own = True
        vb = QtWidgets.QVBoxLayout(w)
        vb.setContentsMargins(0, 0, 0, 0)
        vb.setSpacing(2)
        own = self._own(key)
        kind = own.get("kind") if own and own.get("kind") in hinge_calc.OWN_KINDS + (hinge_calc.NONE_KIND,) \
            else "auto"
        choice = Choice(self.KINDS, lambda a, k=key, t=tb: self._kind(k, t, a), name=f"hinge_{key}")
        choice.set_(kind)
        vb.addWidget(choice)
        if kind == hinge_calc.NONE_KIND:
            # H1/H2 (user 2026-12-29): e.g. a door on the door of a built-in fridge
            lbl = QtWidgets.QLabel(_tr("No hinges: no holes in the door and the side, "
                                       "no hinges in the parts list."))
            lbl.setWordWrap(True)
            vb.addWidget(lbl)
            return w
        values = [b["cup"]["z_door"] for b in tb["hinge_list"]] if tb else []
        if kind == "auto" or not tb:
            text = " · ".join(f"{z:g}" for z in values) + " mm" if values else "–"
            if tb and tb.get("custom_discarded"):
                text += "  " + _tr("(own values no longer fit the door)")
            vb.addWidget(QtWidgets.QLabel(text))
            warn = [b["warning"] for b in (tb or {}).get("hinge_list", []) if b.get("warning")]
            if warn:
                lbl = QtWidgets.QLabel(warn[0])
                lbl.setStyleSheet("color: #c62828;")
                vb.addWidget(lbl)
            return w
        zs = [float(v) for v in own.get("z") or []]
        h, z_bot, z0 = tb["door"]["h"], tb["door"]["z_bot"], tb["z_hole0"]
        lo, hi = hinge_calc.band_limits(h)
        row = QtWidgets.QHBoxLayout()
        row.setSpacing(4)
        count = QtWidgets.QSpinBox()
        count.setObjectName(f"hinge_{key}_count")
        count.setRange(1, 8)
        count.setValue(len(zs))
        count.setPrefix(_tr("Count "))
        count.setKeyboardTracking(False)
        row.addWidget(count)
        fields = []
        for i, z in enumerate(zs):
            sb = QtWidgets.QDoubleSpinBox()
            sb.setObjectName(f"hinge_{key}_{i + 1}")
            sb.setRange(lo, hi)
            sb.setDecimals(1 if kind == "free" else 0)
            sb.setSingleStep(0.5 if kind == "free" else hinge_calc.HOLE_ROW_RASTER)
            sb.setSuffix(" mm")
            sb.setKeyboardTracking(False)
            sb.setValue(z)
            row.addWidget(sb)
            fields.append(sb)
        row.addStretch(1)
        vb.addLayout(row)
        error = QtWidgets.QLabel("")
        error.setStyleSheet("color: #c62828;")
        error.setWordWrap(True)
        warn = [b["warning"] for b in tb["hinge_list"] if b.get("warning")]
        error.setText(self._reason.pop(key, "") or (warn[0] if warn else ""))
        vb.addWidget(error)

        def write(*_):
            new = [sb.value() for sb in fields]
            if kind == "grid":
                middle = hinge_calc.raster_middle(h, z_bot, z0)
                new = [min(middle, key=lambda m: abs(m - v)) for v in new] if middle else new
            ok, reason = hinge_calc.own_check(h, z_bot, z0, {"kind": kind, "z": new})
            if ok is None:
                error.setText(reason)
                return
            error.setText("")
            for sb, v in zip(fields, sorted(new)):
                sb.blockSignals(True)
                sb.setValue(v)
                sb.blockSignals(False)
            self._save(key, {"kind": kind, "z": ok})

        for sb in fields:
            sb.valueChanged.connect(write)
        count.valueChanged.connect(lambda n, k=key: self._count(k, tb, kind, zs, n))
        return w

    # ── changes ───────────────────────────────────────────────────────────

    def _save(self, key, own):
        node = self.side.node
        all_ = dict(node.get("hinges") or {})
        if own:
            all_[key] = own
        else:
            all_.pop(key, None)
        if all_:
            node["hinges"] = all_
        else:
            node.pop("hinges", None)
        self.side.ia._populate()

    def _kind(self, key, tb, kind):
        """S9: Auto -> grid/free starts with the current heights; free -> grid
        snaps; back to Automatisch drops the own values."""
        import hinge_calc
        if kind == hinge_calc.NONE_KIND:
            self._save(key, {"kind": hinge_calc.NONE_KIND})
            self.new()
            return
        if kind == "auto" or not tb:
            self._save(key, None)
            self.new()
            return
        old = self._own(key)
        h, z_bot, z0 = tb["door"]["h"], tb["door"]["z_bot"], tb["z_hole0"]
        if old and old.get("z"):
            values = [float(v) for v in old["z"]]
        elif tb["hinge_list"]:
            values = [b["cup"]["z_door"] for b in tb["hinge_list"]]
        else:
            # from "none": start with the automatic heights
            values = [float(p["cup_z"]) for p in hinge_calc.compute_cup_hinge_positions(
                h, tb["door"]["w"], z_bot=z_bot, z_hole0=z0)]
        ok, _reason = hinge_calc.own_check(h, z_bot, z0, {"kind": kind, "z": values})
        if ok is None:       # e.g. two hinges on the same pair after snapping
            ok, _reason = hinge_calc.own_check(
                h, z_bot, z0, {"kind": kind, "z": [b["cup"]["z_door"] for b in tb["hinge_list"]] or values})
        if ok is not None:
            self._save(key, {"kind": kind, "z": ok})
        self.new()

    def _count(self, key, tb, kind, zs, n):
        """One more: in the biggest gap (or above/below the only one); one
        less: the middle one goes (the outer ones stay at the edges)."""
        import hinge_calc
        zs = sorted(zs)
        h = tb["door"]["h"]
        lo, hi = hinge_calc.band_limits(h)
        while len(zs) < n:
            edges = [lo] + zs + [hi] if len(zs) < 2 else zs
            gaps = [(b - a, a, b) for a, b in zip(edges, edges[1:])]
            _g, a, b = max(gaps)
            zs = sorted(zs + [(a + b) / 2])
        while len(zs) > n:
            zs.pop(len(zs) // 2 if len(zs) > 2 else len(zs) - 1)
        if kind == "grid":
            middle = hinge_calc.raster_middle(h, tb["door"]["z_bot"], tb["z_hole0"])
            zs = sorted({min(middle, key=lambda m: abs(m - v)) for v in zs}) if middle else zs
        ok, reason = hinge_calc.own_check(h, tb["door"]["z_bot"], tb["z_hole0"],
                                                {"kind": kind, "z": zs})
        if ok is not None:
            self._save(key, {"kind": kind, "z": ok})
        else:
            self._reason[key] = reason
        self.new()


def _name(text, grid):
    """Label in column 0 of an own table: the editor sets it as wide as the
    form's labels (D372), then the fields stand under the other fields."""
    lbl = QtWidgets.QLabel(text)
    lbl._name_column = grid.horizontalSpacing()
    return lbl


class DrawerRows(QtWidgets.QWidget):
    """Drawers without their own front (inner drawer, inner drawers behind a
    door): per drawer "Abstand darunter" (to the shelf or the drawer below)
    and "Box height", from the bottom (user 2026-11-09: "then I have to
    calculate gap + sk1 + gap + sk2"). Still stored as bottom + height
    (node["drawer_slots"]), as the build reads it. The number of drawers
    comes from "Anzahl:" like for built-in (user 2026-11-10: instead of
    "+ Schublade", uniform)."""

    def __init__(self, side):
        super().__init__(_holder())
        self._editor_own = True
        self.side = side
        ia, node = side.ia, side.node
        leaf = next((l for l in ia._leaves if l["path"] == side.path), None)
        self.compartment_h = (leaf["z1"] - leaf["z0"]) if leaf else ia._inner_h
        # behind a door: room as in the build, up to the lowest shelf (user
        # 2026-11-12: the page said "fits", the build shortened)
        self.until_bottom = False
        self._leaf, self._top = leaf, None
        space = getattr(ia, "box_space", None)
        if leaf and space and (node.get("front") or "") in DOOR:
            bottom, top = space(node, leaf["z0"], leaf["z1"])
            self._top = top
            self.until_bottom = top < leaf["z1"] - 0.5
            self.compartment_h = top - bottom
        if not node.get("drawer_slots"):     # one drawer, at most STANDARD_H high
            start_at, seam = float(ia._cabinet_from_bottom), float(ia._cabinet_seam)
            node["drawer_slots"] = [{"start": int(start_at),
                                 "height": int(max(10, min(STANDARD_H, self.compartment_h - start_at - seam)))}]
        slots = sorted(node["drawer_slots"], key=lambda s: float(s.get("start") or 0))
        grid = QtWidgets.QGridLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(6)
        # count like for built-in; label in the form's column (D372)
        grid.addWidget(_name(_tr("Count:"), grid), 0, 0)
        self.sb_count = QtWidgets.QSpinBox()
        self.sb_count.setObjectName("drawer_count")
        # 0 = none (D466): the kind stays, 1 brings one back
        no = bool(node.get("drawer_none"))
        self.sb_count.setRange(0, 6)
        self.sb_count.setValue(0 if no else min(6, max(1, len(slots))))
        self.sb_count.setToolTip(_tr("0 = no drawers. With 1 there is one again."))
        # always the same width (like the mm fields below), also without rows
        # (user 2026-11-27: narrow at 0, else wide)
        _pattern = QtWidgets.QSpinBox()
        _pattern.setRange(0, 3000)
        _pattern.setSuffix(" mm")
        # the editor makes all number fields of the page the same width, at least
        # this
        self.sb_count._min_width = _pattern.sizeHint().width()
        grid.setColumnMinimumWidth(1, _pattern.sizeHint().width())
        _pattern.deleteLater()
        # after the rebuild (count changed) you stay in the field
        if getattr(ia, "_focus_sk_count", False):
            QtCore.QTimer.singleShot(0, self._count_focus)
        if no:
            slots = []
        self.sb_count.valueChanged.connect(self._count)
        grid.addWidget(self.sb_count, 0, 1)
        # behind a door: per drawer "Raster" (32 system, D162-D164); an inner drawer
        # with its own front drills where needed (D156), no column
        self.with_raster = (node.get("front") or "") in DOOR
        # exact + built per drawer like in the drawer tool (D160/D161)
        heads = [(1, _tr("Distance below")), (2, _tr("Box height")), (3, _tr("exact, built"))]
        if self.with_raster:
            heads.append((4, _tr("Grid")))
        for column, text in heads:
            lbl = QtWidgets.QLabel(text)
            lbl.setStyleSheet("font-weight: 600;")
            grid.addWidget(lbl, 1, column)
        self.fields = []
        self.exact = []
        self.raster = []
        end = 0.0
        n = len(slots)
        for i, sl in enumerate(slots):
            start, h = float(sl.get("start") or 0), float(sl.get("height") or 0)
            wo = _tr(" (bottom)") if i == 0 and n > 1 else _tr(" (top)") if i == n - 1 and n > 1 else ""
            grid.addWidget(_name(_tr("Drawer {0}{1}:").format(i + 1, wo), grid), i + 2, 0)
            sb_a = QtWidgets.QSpinBox()
            sb_a.setRange(0, 3000)
            sb_a.setSuffix(" mm")
            sb_a.setValue(int(round(start - end)))
            sb_a.setObjectName(f"sk_distance_{i + 1}")
            sb_h = QtWidgets.QSpinBox()
            sb_h.setRange(10, 3000)
            sb_h.setSuffix(" mm")
            sb_h.setValue(int(round(h)))
            sb_h.setObjectName(f"sk_box_{i + 1}")
            for sb in (sb_a, sb_h):
                sb.valueChanged.connect(self._write)
            grid.addWidget(sb_a, i + 2, 1)
            grid.addWidget(sb_h, i + 2, 2)
            cb_e = exact_box(sl.get("exact"))
            cb_e.setObjectName(f"sk_exact_{i + 1}")
            cb_e.toggled.connect(self._write)
            grid.addWidget(cb_e, i + 2, 3)
            self.fields.append((sb_a, sb_h))
            self.exact.append((cb_e, cb_e))       # the tick carries the built value
            if self.with_raster and i == 0:
                self.raster.append(None)        # the lowest never on the grid
            elif self.with_raster:
                cb_r = QtWidgets.QCheckBox()
                cb_r.setObjectName(f"sk_raster_{i + 1}")
                cb_r.setChecked(not sl.get("free"))
                cb_r.toggled.connect(self._write)
                self._raster_tip(cb_r)
                grid.addWidget(cb_r, i + 2, 4, QtCore.Qt.AlignHCenter)
                self.raster.append(cb_r)
            end = start + h
        self.lbl_free = QtWidgets.QLabel()
        self.lbl_free.setWordWrap(True)
        grid.addWidget(self.lbl_free, n + 2, 0, 1, 5)
        grid.setColumnStretch(5, 1)
        self._free()
        self._built()

    @staticmethod
    def _raster_tip(cb):
        cb.setToolTip(_tr("On the 32 system") if cb.isChecked()
                      else _tr("Free, not on the 32 system"))

    def _free_list(self):
        return [cb is not None and not cb.isChecked() for cb in self.raster] \
            or [False] * len(self.fields)

    def _built_location(self):
        """{nr: (z0, z1)} as built (with grid), else None."""
        location = getattr(self.side.ia, "box_location", None)
        if not (self.with_raster and location and self._leaf):
            return None
        return {nr: (z0, z1) for nr, z0, z1 in
                location(self.side.node, self._leaf["z0"], self._leaf["z1"])}

    def _built(self):
        ia = self.side.ia
        built = self._built_location()
        for i, ((_a, h), (cb, lbl)) in enumerate(zip(self.fields, self.exact)):
            value = ia.box_built(h.value(), cb.isChecked())
            if built is not None and i + 1 in built:
                # built height, even if it gets one finger lower at the top (D163)
                value = built[i + 1][1] - built[i + 1][0]
            built_set(lbl, h.value(), value, cb.isChecked())

    def _sum(self):
        return sum(a.value() + h.value() for a, h in self.fields)

    def _free(self):
        free = self.compartment_h - self._sum()
        built = self._built_location()
        if built is not None and self._top is not None:
            # as built, with grid (D162): room above the top drawer
            if len(built) < len(self.fields):
                text = (_tr("Does not fit down to the lowest shelf: drawer {0} has no room left")
                        if self.until_bottom else _tr("Does not fit: drawer {0} has no room left"))
                self.lbl_free.setText(text.format(
                    min(set(range(1, len(self.fields) + 1)) - set(built))))
                self.lbl_free.setStyleSheet("color: #d04040; font-weight: 600;")
                return
            if built:
                free = self._top - max(z1 for _z0, z1 in built.values())
        if free < 0:
            text = (_tr("Does not fit down to the lowest shelf: {0:.0f} mm too much")
                    if self.until_bottom else _tr("Does not fit: {0:.0f} mm too much"))
            self.lbl_free.setText(text.format(-free))
            self.lbl_free.setStyleSheet("color: #d04040; font-weight: 600;")
        else:
            text = (_tr("Free down to the lowest shelf: {0:.0f} mm")
                    if self.until_bottom else _tr("Free above: {0:.0f} mm"))
            self.lbl_free.setText(text.format(free))
            self.lbl_free.setStyleSheet("")

    def _old_nl(self):
        """Depth per drawer (D196) in row order, so it stays when the list is
        written again."""
        old = sorted(self.side.node.get("drawer_slots") or [], key=lambda s: float(s.get("start") or 0))
        return [s.get("nl") for s in old]

    def _write(self, *_):
        z, slots = 0, []
        old_nl = self._old_nl()
        for i, ((a, h), (cb, _l), free) in enumerate(zip(self.fields, self.exact, self._free_list())):
            z += a.value()
            slot = {"start": z, "height": h.value()}
            if cb.isChecked():
                slot["exact"] = True
            if free:
                slot["free"] = True
            if i < len(old_nl) and old_nl[i]:
                slot["nl"] = old_nl[i]
            slots.append(slot)
            z += h.value()
        for cb in self.raster:
            if cb is not None:
                self._raster_tip(cb)
        self.side.node["drawer_slots"] = slots
        self._free()
        self._built()
        self.side.ia._populate()

    def _count_focus(self):
        try:
            if self.sb_count.isVisible() or self.sb_count.isVisibleTo(self.window()):
                self.sb_count.setFocus(QtCore.Qt.OtherFocusReason)
                self.side.ia._focus_sk_count = False
        except RuntimeError:          # page already dropped (a new one comes)
            pass

    def _count(self, n):
        """Fewer: the top ones go. More: one more each, as high as the last. If that
        no longer fits, all get the same height so they fit (user 2026-11-09: not
        first full and then "doesn't fit")."""
        node = self.side.node
        self.side.ia._focus_sk_count = True
        if n == 0:
            node["drawer_none"] = True
            self.side.ia._populate()
            self.side._new()
            return
        if node.pop("drawer_none", None):
            # back again: the old drawers (as many as chosen)
            old = sorted(node.get("drawer_slots") or [], key=lambda s_: float(s_.get("start") or 0))
            if 0 < n <= len(old):
                node["drawer_slots"] = old[:n]
                self.side.ia._populate()
                self.side._new()
                return
        seam = float(self.side.ia._cabinet_seam)
        dist = [a.value() for a, _h in self.fields][:n]
        heights = [h.value() for _a, h in self.fields][:n]
        exact = [cb.isChecked() for cb, _l in self.exact][:n]
        free = self._free_list()[:n]
        while len(heights) < n:
            dist.append(int(seam))
            heights.append(heights[-1] if heights else STANDARD_H)
        clearance = sum(dist) + seam                       # gaps + joint at the top
        if sum(heights) + clearance > self.compartment_h:
            equal = max(10, int((self.compartment_h - clearance) // len(heights)))
            heights = [equal] * len(heights)
        z, slots = 0, []
        old_nl = self._old_nl()
        for i, (a, h) in enumerate(zip(dist, heights)):
            z += a
            slots.append({"start": int(z), "height": int(h)})
            if i < len(exact) and exact[i]:
                slots[-1]["exact"] = True
            if i < len(free) and free[i]:
                slots[-1]["free"] = True
            if i < len(old_nl) and old_nl[i]:
                slots[-1]["nl"] = old_nl[i]
            z += h
        self.side.node["drawer_slots"] = slots
        depths = getattr(self.side, "_depths", None)
        if depths is not None:
            try:
                depths.new()
            except RuntimeError:            # page already dropped
                pass
        self.side.ia._populate()
        self.side._new()


class _Mirror(QtCore.QObject):
    """Own row shows/hides like the InteriorWidget row its fields are borrowed
    from (whose visibility the InteriorWidget still controls). Child of the
    own row - dropped with the page."""

    def __init__(self, source, row):
        super().__init__(row)
        self._source, self._row = source, row
        source.installEventFilter(self)

    def eventFilter(self, obj, ev):
        if ev.type() in (QtCore.QEvent.ShowToParent, QtCore.QEvent.HideToParent):
            try:
                self._row.setHidden(obj.isHidden())
            except RuntimeError:
                pass
        return False


class _Flow(QtWidgets.QLayout):
    """Buttons in a row that move to the next line when the page is too narrow
    ("Für" buttons, user 2026-12-14 1a). Its minimum width = the widest button."""

    def __init__(self, parent=None, spacing=2):
        super().__init__(parent)
        self._items = []
        self._sp = spacing
        self.setContentsMargins(0, 0, 0, 0)

    def addItem(self, item):
        self._items.append(item)

    def count(self):
        return len(self._items)

    def itemAt(self, i):
        return self._items[i] if 0 <= i < len(self._items) else None

    def takeAt(self, i):
        return self._items.pop(i) if 0 <= i < len(self._items) else None

    def expandingDirections(self):
        return QtCore.Qt.Orientations()

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, width):
        return self._place(QtCore.QRect(0, 0, width, 0), False)

    def setGeometry(self, rect):
        super().setGeometry(rect)
        self._place(rect, True)

    def sizeHint(self):
        w = sum(i.sizeHint().width() for i in self._items) + self._sp * max(0, len(self._items) - 1)
        h = max((i.sizeHint().height() for i in self._items), default=0)
        return QtCore.QSize(w, h)

    def minimumSize(self):
        w = max((i.minimumSize().width() for i in self._items), default=0)
        return QtCore.QSize(w, self.heightForWidth(w) if self._items else 0)

    def _place(self, rect, move):
        x, y, line = rect.x(), rect.y(), 0
        for it in self._items:
            hint = it.sizeHint()
            if x > rect.x() and x + hint.width() > rect.right() + 1:
                x, y, line = rect.x(), y + line + self._sp, 0
            if move:
                it.setGeometry(QtCore.QRect(QtCore.QPoint(x, y), hint))
            x += hint.width() + self._sp
            line = max(line, hint.height())
        return y + line - rect.y()


def _hidden(w):
    """Like cabinet_editor._hidden: explicitly hidden?"""
    return w.isHidden() and w.testAttribute(QtCore.Qt.WA_WState_ExplicitShowHide)


class Choice(QtWidgets.QWidget):
    """A row of text buttons (round navigation, D142: text only, no pictures).
    exclusive: like radio buttons; else single on/off. What doesn't fit stays,
    is grey and says why in the tooltip - so nothing jumps (user 2026-11-11)."""

    # line picture per key (S3, D356: small pictures after all, user checks)
    SYMBOL_TO = {"door_left": "door_left", "door_right": "door_right", "door_pair": "2tueren"}

    def __init__(self, entries, at_click, exclusive=True, name="", symbols=False, icons_only=False,
                 wrap=False):
        super().__init__(_holder())
        self._editor_own = True
        if wrap:
            hb = _Flow(self)
            sp = QtWidgets.QSizePolicy(QtWidgets.QSizePolicy.Preferred, QtWidgets.QSizePolicy.Preferred)
            sp.setHeightForWidth(True)
            self.setSizePolicy(sp)
        else:
            hb = QtWidgets.QHBoxLayout(self)
            hb.setContentsMargins(0, 0, 0, 0)
            hb.setSpacing(2)
        fm = self.fontMetrics()
        self.buttons = {}
        group = QtWidgets.QButtonGroup(self) if exclusive else None
        for key, text in entries:
            k = QtWidgets.QToolButton()
            k.setText(text)
            k.setCheckable(True)
            image = (editor_style.symbol(self.SYMBOL_TO.get(key, key), k)
                    if symbols else None)
            if image is not None and icons_only:
                # picture only, the word as tooltip (user 2026-12-14: rows too wide)
                k.setIcon(image)
                k.setIconSize(QtCore.QSize(20, 20))
                k.setToolButtonStyle(QtCore.Qt.ToolButtonIconOnly)
                k.setToolTip(text)
                k.setAccessibleName(text)
                k.setMinimumWidth(34)
            elif image is not None:
                k.setIcon(image)
                k.setIconSize(QtCore.QSize(20, 20))
                k.setToolButtonStyle(QtCore.Qt.ToolButtonTextBesideIcon)
                k.setMinimumWidth(max(44, fm.horizontalAdvance(text) + 42))
            else:
                k.setToolButtonStyle(QtCore.Qt.ToolButtonTextOnly)
                k.setMinimumWidth(max(44, fm.horizontalAdvance(text) + 16))
            if name:
                k.setObjectName(f"{name}_{key}")
            if group is not None:
                group.addButton(k)
            k.clicked.connect(lambda _c=False, s=key: at_click(s))
            # selected = filled (structure rework S1, W1c: hardly visible before)
            k.setStyleSheet(editor_style.style_selected(k, "QToolButton"))
            hb.addWidget(k)
            self.buttons[key] = k
        if not wrap:
            hb.addStretch(1)

    def set_(self, at):
        """at: key (exclusive) or a set of keys."""
        at = at if isinstance(at, (set, list, tuple)) else {at}
        for s, k in self.buttons.items():
            k.blockSignals(True)
            k.setChecked(s in at)
            k.blockSignals(False)

    def lock(self, key, reason):
        k = self.buttons[key]
        k.setEnabled(False)
        if k.toolButtonStyle() == QtCore.Qt.ToolButtonIconOnly:
            reason = k.accessibleName() + ": " + reason
        k.setToolTip(reason)


class CompartmentPage:
    """Builds the rows of the page (for cabinet_editor.rows_insert): one form
    with a column of labels (round navigation, step 5, draft v7). The rows
    divide, front and inside always stand in the same place; what belongs to
    a choice stands right below it."""

    def __init__(self, editor, sel):
        self.ed = editor
        self.ia = editor.panels.interior
        self.sel = sel
        self.is_range = sel["type"] == "divider"
        self.path = list(sel["path"])
        self.node = self.ia._get_node(self.path)
        self.tiles = {}

    # ── Hilfen ────────────────────────────────────────────────────────────

    def _new(self):
        """After a change: page fresh (after the signal, not inside it)."""
        QtCore.QTimer.singleShot(0, self.ed._side_new)

    def _front(self):
        return self.node.get("front") or ""

    def _inherited_front(self):
        """Path of the area above that has a shared front."""
        root = self.ia._root
        for i in range(len(self.path) - 1, -1, -1):
            top = self.path[:i]
            k = divider._node(root, top)
            if k.get("divider") and k.get("front"):
                return top
        return None

    def _front_in_it(self):
        """Has any compartment below this area its own front?"""
        def has(k):
            return isinstance(k, dict) and (bool(k.get("front")) or has(k.get("sub_a")) or has(k.get("sub_b")))
        return has(self.node.get("sub_a")) or has(self.node.get("sub_b"))

    def _door_in_it(self):
        """Has any compartment below this area its own door?"""
        def has(k):
            return isinstance(k, dict) and ((k.get("front") or "") in DOOR
                                            or has(k.get("sub_a")) or has(k.get("sub_b")))
        return has(self.node.get("sub_a")) or has(self.node.get("sub_b"))

    def _group(self):
        """(area path, part paths) of the area this compartment sits in: the
        group of its divider (all parts side by side or stacked), or None for
        an undivided cabinet or an area page."""
        if self.is_range or not self.path:
            return None
        top, dpaths, _parts = divider.group(self.ia._root, self.path[:-1])
        if not dpaths:
            return None
        return top, [d + ["sub_a"] for d in dpaths] + [dpaths[-1] + ["sub_b"]]

    def _scope(self, which, choices_):
        """Remembered "Für" choice of this page (front / inside); a new
        compartment starts with "Dieses Fach"."""
        store = getattr(self.ed, "_scope_store", None)
        if not store or store.get("path") != tuple(self.path):
            store = {"path": tuple(self.path)}
            self.ed._scope_store = store
        v = store.get(which)
        return v if v in choices_ else None

    def _scope_set(self, which, value):
        self._scope(which, ())
        self.ed._scope_store[which] = value
        self._new()

    def _scope_row(self, which, entries, now):
        """ "Für:" as buttons in one row; they wrap when the page is narrow
        (user 2026-12-14 1a: the dropdown hid the choices)."""
        def build():
            k = Choice(entries, lambda key: self._scope_set(which, key), name=which + "_scope",
                       wrap=True)
            k.set_(now)
            k.current = now
            self.tiles[which + "_scope"] = k
            return k
        return (_tr("For:"), build)

    def _node_at(self, path):
        return divider._node(self.ia._root, list(path))

    def _set_front(self, path, value):
        """Front of the compartment or area at path, like the choice list does
        for the selected one (drawers behind an area door: D102 R2)."""
        ia = self.ia
        node = self._node_at(path)
        ia._sel = {"type": "divider" if node.get("divider") else "leaf", "path": list(path)}
        ia._on_front_changed(value)

    def _reselect(self):
        """Back to this page's compartment without the page jumping."""
        ia = self.ia
        self.ed._ia_still = True
        try:
            ia._select_path(list(self.path))
        finally:
            self.ed._ia_still = False

    def _fronts_under(self, path):
        """Paths below path (not path itself) that have their own front."""
        out = []

        def walk(k, p):
            if not isinstance(k, dict):
                return
            if p != list(path) and k.get("front"):
                out.append(p)
            for sub in ("sub_a", "sub_b"):
                if isinstance(k.get(sub), dict):
                    walk(k[sub], p + [sub])
        walk(self._node_at(path), list(path))
        return out

    def _note(self, text):
        lbl = QtWidgets.QLabel(text)
        lbl.setWordWrap(True)
        lbl.setStyleSheet("font-style: italic;")
        lbl.setEnabled(False)
        lbl._editor_own = True
        return lbl

    def _from(self, row):
        """Fields of an InteriorWidget row without their label in front: the page
        has its own in the label column. The row follows the old one's
        visibility."""
        def build():
            w = _new_row()
            w._editor_own = True
            hb = QtWidgets.QHBoxLayout(w)
            hb.setContentsMargins(0, 0, 0, 0)
            hb.setSpacing(4)
            lay = row.layout()
            parts = [lay.itemAt(i).widget() for i in range(lay.count())]
            parts = [t for t in parts if t is not None]
            if parts and isinstance(parts[0], QtWidgets.QLabel):
                parts = parts[1:]
            for t in parts:
                hidden = _hidden(t)
                self.ed._borrow.borrow(t)
                hb.addWidget(t)
                t.setHidden(hidden)
            hb.addStretch(1)
            w.setHidden(_hidden(row))
            _Mirror(row, w)
            return w
        return build

    def _count_row(self):
        """Number of fronts or drawers, next to it equal | size like for divide
        (D372; before radio buttons "Heights: Equal Size")."""
        ia = self.ia

        def build():
            w = _new_row()
            w._editor_own = True
            hb = QtWidgets.QHBoxLayout(w)
            hb.setContentsMargins(0, 0, 0, 0)
            hb.setSpacing(4)
            self.ed._borrow.borrow(ia._sb_sk_n)
            hb.addWidget(ia._sb_sk_n)
            ia._sb_sk_n.show()
            # fraction: 1/3, 2/6 ... of all fronts (user 2026-12-04, D59 a)
            kind = Choice((("equal", _tr("equal")), ("dim", _tr("Dimension")),
                           ("fraction", _tr("Fraction"))),
                       lambda s_: self._heights_kind(s_), name="drawer_heights")
            heights = self.node.get("drawer_heights")
            kind.set_("fraction" if divider.is_fractions(heights) else "dim" if heights else "equal")
            self.tiles["drawer_heights"] = kind
            hb.addWidget(kind)
            hb.addStretch(1)
            # equal | size only from two, like the radio buttons before
            kind.setHidden(_hidden(ia._rb_sk_equal))
            _Mirror(ia._rb_sk_equal, kind)
            w.setHidden(_hidden(ia._sk_n_row))
            _Mirror(ia._sk_n_row, w)
            return w
        return build

    def _actro_rows(self):
        """Actro: only the series; the depth (nominal length) below only with one
        drawer, from two per drawer in the depth table (user 2026-11-24: "500 mm"
        stood twice)."""
        ia = self.ia

        def row(field, from_two_away=False):
            def build():
                w = _new_row()
                w._editor_own = True
                hb = QtWidgets.QHBoxLayout(w)
                hb.setContentsMargins(0, 0, 0, 0)
                self.ed._borrow.borrow(field)
                hb.addWidget(field)
                field.show()
                hb.addStretch(1)
                w.setHidden(_hidden(ia._sk_actro_row))
                if from_two_away:
                    # visible depending on the number of drawers: DepthRows
                    self._nl_row = w
                else:
                    _Mirror(ia._sk_actro_row, w)
                return w
            return build
        return [(_tr("Actro:"), row(ia._combo_sk_series)),
                (_tr("Depth:"), row(ia._combo_sk_nl, True))]

    def _heights_kind(self, kind):
        self.ia._sk_heights_kind(kind)
        self._new()

    def rows(self):
        self.ed.compartment_side = self            # the page shown (for the checks)
        # fixed heads instead of separator lines (S3); open by themselves
        O = editor_style.OpenHeading
        rows = ([(O(_tr("Divide")), None)] + self._split()
                  + [(O(_tr("Front")), None)] + self._front_rows()
                  + [(O(_tr("Inside")), None)] + self._inner())
        return rows

    # ── Divide ────────────────────────────────────────────────────────────

    def _split(self):
        k = Choice((("undivided", _tr("Undivided")),
                  ("ZB", _tr("Divider boards")),
                  ("ZS", _tr("Partitions"))), self._split_click, name="split",
                 symbols=True, icons_only=True)
        self.tiles["split"] = k
        k.set_(self.node["divider"]["type"] if self.is_range else "undivided")
        rows = [("", lambda: k)]
        if self.is_range:
            # parts and sizes right below divide (draft v7, state 2)
            rows += self.ed._divider_rows(self.sel)
        else:
            # D145 (user 2026-11-12): the same rows grey, so front and inside don't
            # slide down when dividing
            rows += self._division_grey()
        return rows

    def _division_grey(self):
        reason = _tr("First choose divider boards or partitions")

        def parts():
            w = _new_row()
            w._editor_own = True
            hb = QtWidgets.QHBoxLayout(w)
            hb.setContentsMargins(0, 0, 0, 0)
            sb = QtWidgets.QSpinBox()
            sb.setObjectName("divider_parts_grey")
            sb.setRange(1, 1)
            sb._equal_wide = True
            sb.setEnabled(False)
            sb.setToolTip(reason)
            kind = Choice((("equal", _tr("equal")), ("dim", _tr("Dimension"))), lambda _s: None)
            for s_ in kind.buttons:
                kind.lock(s_, reason)
            hb.addWidget(sb)
            hb.addWidget(kind)
            hb.addStretch(1)
            return w

        def dims():
            w = _new_row()
            w._editor_own = True
            vb = QtWidgets.QVBoxLayout(w)
            vb.setContentsMargins(0, 0, 0, 0)
            vb.setSpacing(2)
            r = Choice((("bottom", _tr("from below")), ("top", _tr("from above"))), lambda _s: None)
            for s_ in r.buttons:
                r.lock(s_, reason)
            vb.addWidget(r)
            sb = QtWidgets.QSpinBox()
            sb.setSpecialValueText("–")
            sb._equal_wide = True
            sb.setEnabled(False)
            sb.setToolTip(reason)
            hb = QtWidgets.QHBoxLayout()
            hb.setContentsMargins(0, 0, 0, 0)
            hb.addWidget(sb)
            hb.addStretch(1)
            vb.addLayout(hb)
            return w
        return [(_tr("Parts:"), parts), (_tr("Dimensions:"), dims)]

    def _split_click(self, kind):
        ia = self.ia
        if not self.is_range:
            if kind in ("ZB", "ZS"):               # then selects the new divider
                ia.same_parts(kind, max(2, int(getattr(self.ed, "_parts_remember", 2))))
            self._new()
            return
        top, paths, parts = divider.group(ia._root, self.path)
        if kind == "undivided":
            full = [t for t in parts if t.get("divider") or t.get("front")
                    or (t.get("shelves") or {}).get("mode", "none") != "none"]
            if full and not self.ed._ask_remove(len(parts)):
                self.tiles["split"].set_(self.node["divider"]["type"])
                return
            # boards with cut-outs (D212)
            names = [] if full else self.ed.boards_with_cut_outs(paths)
            if names and not self.ed.ask_cut_outs(names):
                self.tiles["split"].set_(self.node["divider"]["type"])
                return
            ia._sel = {"type": "divider", "path": top,
                       "_div": next(d for d in ia._dividers if d["path"] == top)}
            ia._remove()                          # selects the compartment that stays
        elif kind != self.node["divider"]["type"]:
            for p in paths:                       # switch direction, the parts stay
                divider._node(ia._root, p)["divider"]["type"] = kind
            ia._rebuild_canvas()
            ia._select_path(top)
            ia.set_equal(len(parts))
        self._new()

    # ── Front ─────────────────────────────────────────────────────────────

    # front icons: open, door left/right, 2 doors, drawers (user 2026-12-14:
    # one row instead of front + hinge side)
    FRONT_ICONS = (("open", "Open"), ("door_left", "Door left"), ("door_right", "Door right"),
                   ("door_pair", "2 doors"), ("schubkasten", "Drawers"))

    def _front_choice(self, shown):
        k = Choice(tuple((key, _tr(text)) for key, text in self.FRONT_ICONS),
                   self._front_click, name="front", symbols=True, icons_only=True)
        k.set_("schubkasten" if shown in SK else shown if shown in DOOR else "open")
        self.tiles["front"] = k
        return k

    def _front_rows(self):
        ia = self.ia
        self.ed._borrow.hide(ia._lbl_front)      # the icons replace the choice list
        self.ed._borrow.hide(ia._combo_front)
        rows = []
        grp = self._group()
        top = None if self.is_range else self._inherited_front()
        if self.is_range:
            scope = "area"
            front = self._front()
        else:
            front = self._front()
            if top is not None:
                front = self._node_at(top).get("front") or ""
            entries = [("this", _tr("This compartment"))]
            if grp is not None:
                n = len(grp[1])
                entries += [("each", _tr("Each of {0}").format(n)),
                            ("over", _tr("Over all {0}").format(n))]
            if self.ia._root.get("divider") and (grp is None or grp[0] != []):
                entries.append(("whole", _tr("Whole cabinet")))
            keys = [e[0] for e in entries]
            if top is not None:
                # a door over an area: its scope shows (Über alle / Ganzer Korpus)
                default = "whole" if top == [] and "whole" in keys else "over" if "over" in keys else "this"
            else:
                default = "this"
            scope = self._scope("front", keys) or default
            if len(entries) > 1:
                rows.append(self._scope_row("front", entries, scope))
        self._front_scope = scope
        k = self._front_choice(front)
        if scope in ("over", "whole", "area"):
            k.lock("schubkasten", _tr("Drawers only per compartment"))
        rows.append(("", lambda: k))
        if top is not None and scope in ("over", "whole"):
            # the door belongs to the area: its settings are on the area page
            rows.append((lambda: self._note(_tr("The door belongs to the area. Its settings: click "
                                                  "the area in the breadcrumb.")), None))
            return rows
        if top is not None:
            return rows
        if front in DOOR:
            rows += [*([(_tr("Material:"), self._material_front(front)),
                        (_tr("Grain:"), self._grain_front(front))]
                       if feature_switches.at("material") else []),
                     (_tr("Stacked:"), self._count_row()),
                     (SPAN_, ia._sk_rows_w),
                     (lambda: HingeRows(self), None)]
        elif front in SK:
            a = Choice((("drawer", _tr("Built-in")), ("inner_drawer", _tr("Inner"))),
                     self._variant, name="kind")
            a.set_(front)
            self.tiles["kind"] = a
            rows.append((_tr("Kind:"), lambda: a))
            if front == "drawer" and feature_switches.at("material"):
                # inner drawer: the front piece is part of the box (material drawers)
                rows.append((_tr("Material:"), self._material_front(front)))
                rows.append((_tr("Grain:"), self._grain_front(front)))
            if front == "inner_drawer":
                # D38: gap + box height per drawer, no rest
                rows += [(lambda: DrawerRows(self), None),
                           *self._actro_rows(),
                           (lambda: DepthRows(self), None),
                           (lambda: PositionRows(self), None)]
            else:
                # front height (equal/size, rest) + box height
                rows += [(_tr("Count:"), self._count_row()), (SPAN_, ia._sk_rows_w),
                           (_tr("Box height:"), self._from(ia._sk_box_height_row)),
                           *self._actro_rows(),
                           (lambda: DepthRows(self), None),
                           (lambda: PositionRows(self), None)]
        return rows

    def _material_front(self, front):
        """Material of this compartment's front (node["front_material"])."""
        return self.ed._material_field(
            self.node.get("front_material"), "drawer_front" if front in SK else "door",
            lambda m: self._material_set(self.node, "front_material", m))

    def _grain_front(self, front):
        """Own grain of this compartment's front, stored with its material
        (node["front_material"], user 2026-12-21)."""
        return self.ed._grain_field(
            self.node.get("front_material"), "drawer_front" if front in SK else "door",
            lambda m: self._material_set(self.node, "front_material", m))

    def _material_set(self, target, key, m):
        if m:
            target[key] = m
        else:
            target.pop(key, None)
        self.ia._populate()

    def _front_click(self, kind):
        """Icon clicked: the front for "Für" (user 2026-12-14). Dieses Fach =
        this compartment, Jedes der N = every part of the area its own,
        Über alle N / Ganzer Korpus = one front over the area. A door over an
        area above goes first; fronts that get overwritten: ask (3b)."""
        node = self.node
        if kind == "schubkasten":
            value = self._front() if self._front() in SK else "drawer"
        elif kind == "open":
            value = ""
        else:
            value = kind
        scope = getattr(self, "_front_scope", "this")
        grp = self._group()
        top = None if self.is_range else self._inherited_front()
        clear, sets, skipped = [], [], 0
        if scope in ("this", "each"):
            targets = [self.path] if scope == "this" or grp is None else grp[1]
            if top is not None:
                clear.append(top)                  # the door over the area goes
            for t in targets:
                k = self._node_at(t)
                if k.get("divider") and value in SK:
                    skipped += 1                   # drawers only in a single compartment
                    continue
                sets.append(t)
            others = [t for t in sets if t != self.path and (self._node_at(t).get("front") or "")
                      not in ("", value)]
            if top is not None:
                others.append(top)                 # the area door goes for all of them
        else:
            area = self.path if scope == "area" else (grp[0] if scope == "over" and grp else [])
            if top is not None and top != area and len(top) < len(area):
                clear.append(top)                  # a door further up goes
            if value:
                # own doors below go; drawers stay and become inner drawers (D102 R2)
                clear += [p for p in self._fronts_under(area)
                          if (self._node_at(p).get("front") or "") in DOOR or self._node_at(p).get("divider")]
            sets.append(area)
            others = [p for p in clear if p != top and p != self.path]
        if others and not self.ed._ask_overwrite(len(others)):
            self._new()
            return
        for p in clear:
            self._set_front(p, "")
        for t in sets:
            self._set_front(t, value)
        self._reselect()
        if skipped:
            self.ed._notice(_tr("Kept their front (divided parts): {0}. Drawers only per compartment."
                                ).format(skipped))
        self._new()

    def _variant(self, value):
        if (self.ia._combo_front.currentData() or "") != value:
            self.ia._combo_front.setCurrentIndex(self.ia._combo_front.findData(value))
        self._new()

    # ── Inside ────────────────────────────────────────────────────────────

    def _inner(self):
        ia = self.ia
        self.ed._borrow.hide(ia._cb_sk_behind)   # replaced by the button inner drawers
        if self.is_range:
            # the inside is set per compartment (user 2026-12-14: "Je Fach" as a
            # grey button was confusing)
            return [(lambda: self._note(_tr("Inside per compartment: click the compartment in the picture.")),
                     None)]
        rows = []
        grp = self._group()
        scope = "this"
        if grp is not None:
            n = len(grp[1])
            entries = [("this", _tr("This compartment")), ("each", _tr("Each of {0}").format(n))]
            scope = self._scope("inner", ("this", "each")) or "this"
            rows.append(self._scope_row("inner", entries, scope))
        self._inner_scope = scope
        k = Choice((("empty", _tr("Empty")), ("shelves", _tr("Shelves")),
                    ("inner_drawer", _tr("Inner drawers"))),
                   self._inner_click, exclusive=False, name="inner", symbols=True, icons_only=True)
        self.tiles["inner"] = k
        rows.append(("", lambda: k))
        front = self._front()
        top = self._inherited_front()
        if not front and top is not None:
            # behind a door over the area: inner drawers allowed (D102 R1)
            front = divider._node(self.ia._root, top).get("front") or ""
        if front in SK:
            k.set_({"empty"})
            for s in ("shelves", "inner_drawer"):
                k.lock(s, _tr("Behind drawers there is no room for shelves or inner drawers."
                                ))
            return rows
        b = ia._bottom_dict(self.node)
        fb = b.get("mode", "none") != "none"
        isk = bool(self.node.get("drawer_behind"))
        if front not in DOOR:
            k.lock("inner_drawer", _tr("Inner drawers only behind a door"))
        at = {s for s, yes in (("shelves", fb), ("inner_drawer", isk)) if yes}
        k.set_(at or {"empty"})
        if fb:
            rows += [(lambda: self.ed._compartment_shelves_new(), None)]
            if b.get("mode") == "single":
                # fixed heights: clear or from the cabinet underside (user 2026-12-14)
                rows.append((_tr("Dimensions:"), self.ed._measure_choice))
            rows.append((SPAN_, ia._fb_section_w))
            if feature_switches.at("material"):
                rows.append((_tr("Material:"), self.ed._material_field(
                    b.get("material"), "loose_shelf",
                    lambda m: self._material_set(b, "material", m))))
                rows.append((_tr("Grain:"), self.ed._grain_field(
                    b.get("material"), "loose_shelf",
                    lambda m: self._material_set(b, "material", m))))
        if isk:
            # behind a door always inner, no box kind (user 2026-11-12)
            rows += [(lambda: DrawerRows(self), None),
                       *self._actro_rows(),
                       (lambda: DepthRows(self), None),
                       (lambda: PositionRows(self), None)]
        return rows

    def _inner_each(self, kind):
        """ "Jedes der N": the inside this compartment gets now, on every part
        of the area (shelves with the same count). Parts behind drawers get no
        shelves, inner drawers only behind a door; divided parts stay."""
        ia = self.ia
        b = ia._bottom_dict(self.node)
        fb = b.get("mode", "none") != "none"
        isk = bool(self.node.get("drawer_behind"))
        fb_new = (not fb) if kind == "shelves" else False if kind == "empty" else fb
        isk_new = (not isk) if kind == "inner_drawer" else False if kind == "empty" else isk
        count = int(b.get("count") or ia._bottom_count.value() or 2)
        plan, skipped = [], 0
        for t in self._group()[1]:
            k = self._node_at(t)
            if k.get("divider"):
                skipped += 1
                continue
            page = CompartmentPage(self.ed, {"type": "leaf", "path": t})
            f = page._front()
            top = page._inherited_front()
            if not f and top is not None:
                f = self._node_at(top).get("front") or ""
            want_fb = fb_new and f not in SK
            want_isk = isk_new and f in DOOR
            if (fb_new and not want_fb) or (isk_new and not want_isk):
                skipped += 1
            plan.append((t, k, want_fb, want_isk))
        differs = 0
        for t, k, want_fb, want_isk in plan:
            if t == self.path:
                continue
            had_fb = ia._bottom_dict(k).get("mode", "none") != "none"
            had_isk = bool(k.get("drawer_behind"))
            if (had_fb or had_isk) and (had_fb, had_isk) != (want_fb, want_isk):
                differs += 1
        if differs and not self.ed._ask_overwrite(differs):
            self._new()
            return
        for t, k, want_fb, want_isk in plan:
            ia._sel = {"type": "leaf", "path": list(t)}
            mode = ia._bottom_dict(k).get("mode", "none")
            if want_fb and mode == "none":
                ia._on_bottom_mode_changed(1)
                ia._bottom_dict(self._node_at(t))["count"] = count
            elif not want_fb and mode != "none":
                ia._on_bottom_mode_changed(0)
            if want_isk != bool(self._node_at(t).get("drawer_behind")):
                ia._on_sk_behind_toggled(want_isk)
        ia._populate()
        self._reselect()
        if skipped:
            self.ed._notice(_tr("Left out: {0}. No shelves behind drawers, inner drawers only "
                                "behind a door, divided parts per compartment.").format(skipped))
        self._new()

    def _inner_click(self, kind):
        ia = self.ia
        if getattr(self, "_inner_scope", "this") == "each" and self._group() is not None:
            self._inner_each(kind)
            return
        if kind == "per_compartment":                       # display only in an area
            self._new()
            return
        b = ia._bottom_dict(self.node)
        fb = b.get("mode", "none") != "none"
        isk = bool(self.node.get("drawer_behind"))
        if kind in ("empty", "shelves") and fb:
            ia._bottom_mode.setCurrentIndex(0)
        elif kind == "shelves":
            ia._bottom_count.setValue(int(b.get("count") or 2))
            ia._bottom_mode.setCurrentIndex(1)
        if (kind == "empty" and isk) or kind == "inner_drawer":
            ia._cb_sk_behind.setChecked(not isk if kind == "inner_drawer" else False)
        self._new()


# row mark "whole row" (like cabinet_editor.SPAN); set there
SPAN_ = None
