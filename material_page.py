"""
material_page.py - the Material rows (user 2026-12-22, plan zuschnitt-r3.md
M1-M9; Plattenart round user 2026-12-24, plan material-katalog.md): one row
per part type, the same block in the settings, the editor's Material section
and the editor's part pages:

    Platte: Plattenart · Dicke · Dekor / Holz · Träger · Belag · Maserung
    Kanten: one line per edge (tick · Dicke · Material · Dekor / Holz)

The Plattenart decides which lines show (board_rows), so no impossible mix
can be typed; a solid wood board has no edges. Below the settings a level
shows what it inherits in grey; a change makes the values its own (↺ back).

ROWS says which settings path each value has; the places (settings_dialog,
cabinet_editor) say where they live on their level. Decor first (M2): a
search list of the catalog decors, the user's own and the used ones,
plus "Eigenes Dekor…" (M4); on a decor board the catalog's carrier follows.

ROWS and the pure helpers have no Qt (tests); the widgets need Qt.
"""

import i18n
import choices

_tr = i18n.translator("material_page")

# edge sides of a row's edge picture: stored name -> (place in the picture,
# label). The picture shows the part as you look at it when installed.
SIDES = {
    "cover_panels": {"front": ("left", _tr("Front")), "back": ("right", _tr("Back")),
                     "top": ("top", _tr("Top")), "bottom": ("bottom", _tr("Bottom"))},
    "plinth": {"top": ("top", _tr("Top")), "bottom": ("bottom", _tr("Bottom")),
               "left": ("left", _tr("Left")), "right": ("right", _tr("Right"))},
    "fillers": {"outer": ("left", _tr("Outside")), "inner": ("right", _tr("Next to the cabinet")),
                "top": ("top", _tr("Top")), "bottom": ("bottom", _tr("Bottom"))},
    "front_fillers": {"outer": ("left", _tr("Outside")), "inner": ("right", _tr("Next to the door")),
                      "top": ("top", _tr("Top")), "bottom": ("bottom", _tr("Bottom"))},
    # the cabinet seen from the side (user 2026-12-23): Vorne = the lipping
    # (its thickness, not clickable), Hinten, Oben / Unten = the edges on the
    # outside of the top / bottom corners
    "cabinet": {"front": ("left", _tr("Front")), "back": ("right", _tr("Back")),
                "top": ("top", _tr("Top")), "bottom": ("bottom", _tr("Bottom"))},
}

# decor of the cabinet front edge: like the cabinet or like the fronts (user
# 2026-12-23; only the front edge, part_material.front_edge_decor)
EDGE_FRONT = "materials.cabinet.edge_front"


def _side_paths(prefix):
    return {k: f"{prefix}.{k}" for k in ("active", "thickness", "kind", "decor")}


def _row_edges(row):
    """Edge lines of a row with its own sides (user 2026-12-24: each edge its
    own values): [(side, label, paths)]."""
    return [(side, label, _side_paths(f"materials.{row}.edges.{side}"))
            for side, (_place, label) in SIDES[row].items()]


# the cabinet (user 2026-12-24): Vorne = the lipping (thickness 0 = none,
# decor like the board / the fronts / a decor), Hinten, Oben, Unten
_CABINET_EDGES = ([("front", _tr("Front"), {"thickness": "material.lipping_thickness",
                                             "kind": "edge_band.front.kind", "decor": EDGE_FRONT})]
                  + [(k, label, _side_paths(f"edge_band.{k}"))
                     for k, label in (("back", _tr("Back")), ("top", _tr("Top")), ("bottom", _tr("Bottom")))])
CORNER_HINT = _tr("Top / bottom: the edge at the corner, on the part that runs through.")


# key, label, thickness path (None: like another row, text), grain path +
# choices, edges: [(side, label, {active, thickness, kind, decor: path})]
# (no "active": thickness 0 = no edge), None = no edge band
ROWS = [
    {"key": "cabinet", "label": _tr("Cabinet"), "thickness": "material.cabinet_thickness",
     "grain": "cabinet.grain", "grains": choices.GRAIN_EDGE, "edges": _CABINET_EDGES,
     "like_fronts": "front", "hint": CORNER_HINT},
    {"key": "back_panels", "label": _tr("Back panel"), "thickness": "material.back_panel_thickness",
     "grain": "back_panel.grain", "grains": choices.GRAIN_BACK, "edges": None},
    {"key": "fronts", "label": _tr("Fronts"), "thickness": "doors.thickness",
     "grain": "doors.grain_direction", "grains": choices.GRAIN_FRONT,
     "edges": [("all", _tr("All round"), {"thickness": "doors.lipping", "kind": "edge_band.fronts.kind",
                                           "decor": "edge_band.fronts.decor"})]},
    {"key": "cover_panels", "label": _tr("Outer sides"), "thickness": "cover_panels.strip_thickness",
     "grain": "materials.cover_panels.grain", "grains": choices.GRAIN_BACK, "edges": _row_edges("cover_panels")},
    {"key": "plinth", "label": _tr("Plinth"), "thickness": None, "like": _tr("like the cabinet"),
     "grain": "materials.plinth.grain", "grains": choices.GRAIN_PLINTH, "edges": _row_edges("plinth")},
    {"key": "fillers", "label": _tr("Fillers"), "thickness": "fillers.strip_thickness",
     "grain": "materials.fillers.grain", "grains": choices.GRAIN_EDGE, "edges": _row_edges("fillers")},
    {"key": "front_fillers", "label": _tr("Front fillers"), "thickness": None, "like": _tr("like the fillers"),
     "grain": "materials.front_fillers.grain", "grains": choices.GRAIN_EDGE, "edges": _row_edges("front_fillers")},
    {"key": "drawers", "label": _tr("Drawer frame"), "thickness": "drawer_boxes.wall_thickness",
     "grain": "materials.drawers.grain", "grains": choices.GRAIN_EDGE, "edges": None},
    {"key": "drawer_bottom", "label": _tr("Drawer bottom"), "thickness": "drawer_boxes.bottom_thickness",
     "grain": "materials.drawer_bottom.grain", "grains": choices.GRAIN_EDGE, "edges": None},
]

# thickness fields that live on the Material page while "material" is on;
# without it they stay on their old pages (settings_dialog, M1)
THICKNESS_PATHS = (tuple(r["thickness"] for r in ROWS if r["thickness"])
                   + ("doors.lipping", "material.lipping_thickness"))
CARRIER = "materials.carrier"
OWN_DECORS = "materials.own_decors"


def paths():
    """Every settings path the page writes (unit test: all in the defaults)."""
    out = [CARRIER, OWN_DECORS, "materials.kinds", "edge_band.kinds"]
    for r in ROWS:
        out += [f"materials.{r['key']}.{k}" for k in ("kind", "decor", "board", "layer")] + [r["grain"]]
        if r["thickness"]:
            out.append(r["thickness"])
        for _side, _label, ps in r["edges"] or []:
            out += list(ps.values())
    return out


def layer_thickness_note(finished, layer, thicknesses=None):
    """"Träger + 1,6 mm Belag = 20,6 mm" / "Träger 19 mm, auf 17,4 schleifen"."""
    import layers
    from cut_list import number
    s = layers.normalize(layer)
    if s is None:
        return ""
    if s["way"] == "glued":
        return _tr("carrier + {0} mm layers = {1} mm").format(number(layers.total(s)), number(finished or 0))
    d, ground = layers.carrier(finished, s, thicknesses)
    if ground is not None:
        return _tr("carrier {0} mm, ground to {1} mm").format(number(d), number(ground))
    return _tr("carrier {0} mm").format(number(d))


def catalog_note(kind, decor, d, edge_thickness=0.0, lists=None):
    """What the shown catalogs say about a Material row (C6, C9): kind or
    thickness not offered, the matching edge not in that thickness. The
    cut list's words (cut_list.catalog_notes). "" without catalogs."""
    import catalog
    import cut_list
    lists = catalog.shown() if lists is None else lists
    if not lists or not str(decor or "").strip():
        return ""
    sec = {"rows": [{"material_kind": kind or "", "decor": decor}], "d": float(d or 0),
           "edges_m": {("", float(edge_thickness), decor): 1} if edge_thickness else {}}
    return " ".join(cut_list.catalog_notes(sec, lists))


def catalog_carrier(decor, kinds, now="", lists=None):
    """The board kind the catalog sells this decor on (C6): the current one
    when the catalog has it, else the first of the catalog's that is in the
    kinds list; None when the catalog says nothing."""
    import catalog
    lists = catalog.shown() if lists is None else lists
    if not lists or not str(decor or "").strip():
        return None
    types = catalog.check(lists, now or "", decor, 0)["types"]
    if not types:
        return None
    if now in types:
        return now
    return next((t for t in types if t in kinds), None)


def follow_row(kind):
    """The row a "like ..." carrier takes its values from."""
    import part_material
    return {part_material.LIKE_CABINET: "cabinet", part_material.LIKE_FRONTS: "fronts"}.get(kind)


# ── Widgets (Qt) ────────────────────────────────────────────────────────────

try:
    from PySide2 import QtWidgets, QtCore, QtGui
except ImportError:
    try:
        from PySide6 import QtWidgets, QtCore, QtGui
    except ImportError:          # unit tests without Qt: ROWS only
        QtWidgets = None

if QtWidgets is not None:

    class Custom(QtWidgets.QWidget):
        """A field of the settings dialog with value() / set_() / changed
        (settings_dialog treats it like its own list fields)."""
        changed = QtCore.Signal()

        def value(self):
            raise NotImplementedError

        def set_(self, value):
            raise NotImplementedError

    class ListValue(Custom):
        """An invisible list field (material kinds, edge kinds, own decors):
        the windows change it, the dialog saves it. names(key) -> shown text."""

        def __init__(self, names=None, parent=None):
            super().__init__(parent)
            self.names = names or (lambda k: k)
            self._v = []
            self.hide()

        def value(self):
            return [dict(x) if isinstance(x, dict) else x for x in self._v]

        def set_(self, value):
            self._v = list(value) if isinstance(value, list) else []
            self.changed.emit()

    from widgets import ComboBox as _w_ComboBox

    class _LazyCombo(_w_ComboBox):
        """A combo box that fills its entries just before the list opens."""
        before_popup = None

        def showPopup(self):
            if self.before_popup is not None:
                self.before_popup()
            super().showPopup()

    class DecorBox(Custom):
        """Decor of a row: a list with search (own, used, catalogs) and
        "Eigenes Dekor…" at the end (M2, M4). Empty = no decor, then the
        carrier alone counts. A typed text that is no known decor asks to
        add it as an own decor."""
        own_wanted = QtCore.Signal(str)

        def __init__(self, decors, parent=None, fixed=None, placeholder=None):
            """fixed: [(label, value)] at the top of the list (front edge:
            like the board / like the fronts; editor: like the settings);
            value() gives their value, set_ shows their label."""
            super().__init__(parent)
            self._fixed = list(fixed or [])
            self._fixed_off = []        # [(label, hint)]: shown greyed, not pickable
            self._wood = False
            hb = QtWidgets.QHBoxLayout(self)
            hb.setContentsMargins(0, 0, 0, 0)
            import widgets
            self.box = _LazyCombo()             # the wheel only after a click
            self.box.before_popup = self.items
            self.box.setEditable(True)
            self.box.setInsertPolicy(QtWidgets.QComboBox.NoInsert)
            self.box.setMinimumWidth(170)
            self.box.lineEdit().setPlaceholderText(placeholder or _tr("no decor"))
            hb.addWidget(self.box)
            self._decors = []
            self._decor_list = list(decors)
            self.fill(decors)
            self.box.activated.connect(self._picked)
            self.box.lineEdit().editingFinished.connect(self._typed)
            # a click into the text opens the list too (user 2026-12-25: only
            # the arrow did); typing filters it
            self.box.lineEdit().installEventFilter(self)

        def eventFilter(self, obj, ev):
            if obj is self.box.lineEdit() and ev.type() == QtCore.QEvent.MouseButtonRelease \
                    and obj.isEnabled():
                QtCore.QTimer.singleShot(0, self.show_list)
            return False

        def items(self):
            """The list's entries (built on the first opening)."""
            if getattr(self, "_items_done", False):
                return
            self._items_done = True
            now = self.box.currentText()
            old = self.box.blockSignals(True)
            self.box.clear()
            if self._fixed:
                for label, v in self._fixed:
                    self.box.addItem(label, v)
            elif not self._fixed_off:
                self.box.addItem("", "")
            # a choice that doesn't fit now: greyed, its reason as tooltip
            # (user 2026-12-25: "wie Fronten" with raw fronts)
            for label, hint in self._fixed_off:
                self.box.addItem(label, "")
                it = self.box.model().item(self.box.count() - 1)
                it.setEnabled(False)
                it.setToolTip(hint)
            # wood (veneer, solid wood): the woods, an own one is typed
            for d in self._decors:
                self.box.addItem(d, d)
            if not self._wood:
                self.box.addItem(_tr("Own decor …"), None)
            self.box.setEditText(now)
            self.box.blockSignals(old)

        def show_list(self):
            """All entries below the field, the text selected to type over."""
            c = self.box.completer()
            if c is None:
                return
            self.box.lineEdit().selectAll()
            c.setCompletionPrefix("")
            c.complete()

        def fill(self, decors):
            now = self.value()
            key = (bool(self._wood), tuple(decors), tuple(self._fixed), tuple(self._fixed_off))
            if key == getattr(self, "_filled", None):
                self.box.setEditText(self._label(now))
                self.box.lineEdit().setCursorPosition(0)
                return                      # nothing new: no refill (big lists)
            self._filled = key
            self._decors = list(decors)
            if not self._wood:
                self._decor_list = list(decors)     # the decors, kept while it shows woods
            old = self.box.blockSignals(True)
            # the list's entries come when it opens (items(): speed, user
            # 2026-12-25, ~300 decors in every field of a page)
            self._items_done = False
            if self.box.count():
                self.box.clear()
            c = self.box.completer() if getattr(self, "_own_completer", False) else None
            if c is None:
                c = QtWidgets.QCompleter(self.box)
                c.setCaseSensitivity(QtCore.Qt.CaseInsensitive)
                c.setFilterMode(QtCore.Qt.MatchContains)
                self._own_completer = True
                self.box.setCompleter(c)
                # a pick from the list counts at once (not only on leaving)
                c.activated.connect(lambda _t: QtCore.QTimer.singleShot(0, self._typed))
            # the click list shows the greyed choices too (user 2026-12-25:
            # "wie Fronten" with raw fronts was only in the arrow list)
            m = QtGui.QStandardItemModel(c)
            for label, _v in self._fixed:
                m.appendRow(QtGui.QStandardItem(label))
            for label, hint in self._fixed_off:
                it = QtGui.QStandardItem(label)
                it.setEnabled(False)
                it.setToolTip(hint)
                m.appendRow(it)
            for d in self._decors:
                m.appendRow(QtGui.QStandardItem(d))
            c.setModel(m)
            self.box.setEditText(self._label(now))
            self.box.blockSignals(old)

        def _label(self, value):
            for label, v in self._fixed:
                if v == value:
                    return label
            return str(value or "")

        def placeholder(self, text):
            self.box.lineEdit().setPlaceholderText(text)

        def set_wood(self, wood, decors=None):
            """Wood edge (Furnier, Massivholz, user 2026-12-24): the field is
            "Holz", the fixed entries + free text (e.g. "Eiche"), no decor
            list and no own decor."""
            wood = bool(wood)
            self._wood = wood
            if decors is None:
                decors = self._decors if wood else self._decor_list
            self.fill(decors)                                         # fill skips an equal list

        def set_decors(self, decors):
            """A new decor list (an own decor added): shown now, or when the
            field shows decors again."""
            self._decor_list = list(decors)
            if not self._wood:
                self.fill(decors)

        def known(self, text):
            if self._wood:
                return True
            t = str(text or "").strip().lower()
            return (not t or any(d.lower() == t for d in self._decors)
                    or any(label.lower() == t for label, _v in self._fixed))

        def _picked(self, i):
            if self.box.itemData(i) is None:          # "Own decor …"
                self.box.setEditText(self._label(getattr(self, "_last", "")))
                self.own_wanted.emit("")
                return
            self._last = self.value()
            self.changed.emit()

        def _typed(self):
            text = self.box.currentText().strip()
            if not self.known(text):
                self.own_wanted.emit(text)
                return
            t = self.value()
            # the spelling of the list ("h1145" -> "H1145 ST10" only when equal)
            for d in self._decors + [label for label, _v in self._fixed]:
                if d.lower() == text.lower() and d != text:
                    self.box.setEditText(d)
                    t = self.value()
            if t != getattr(self, "_last", None):
                self._last = t
                self.changed.emit()

        def value(self):
            t = self.box.currentText().strip()
            for label, v in self._fixed:
                if label == t:
                    return v
            return t

        def set_(self, value):
            old = self.box.blockSignals(True)
            self.box.setEditText(self._label(value))
            self.box.lineEdit().setCursorPosition(0)      # the start of the text, not its end
            self.box.blockSignals(old)
            self._last = self.value()
            self.changed.emit()

    class LayerBox(Custom):
        """Belag of a row (HPL / veneer on the board, layers.py, user
        2026-12-24): type + face thickness, one side + backing or both
        sides, backing type + thickness, and what the thickness field means
        (carrier + layers = standard, or the finished part). Value: the
        Belag dict, {} = none. first: the label of the empty entry."""

        def __init__(self, parent=None, first=None, with_none=False):
            import layers
            import widgets
            super().__init__(parent)
            g = QtWidgets.QGridLayout(self)
            g.setContentsMargins(0, 0, 0, 0)
            g.setHorizontalSpacing(6)
            self.type = widgets.ComboBox()
            self.type.addItem(first or _tr("none", "layer"), "")
            if with_none:                 # editor: "none" against the settings' Belag
                self.type.addItem(_tr("none", "layer"), "none")
            for k, t in layers.TYPES.items():
                self.type.addItem(t, k)
            self.face = widgets.MmDoubleSpinBox()
            self.face.setRange(0.1, 3.0)
            self.face.setDecimals(1)
            self.face.setSingleStep(0.1)
            self.face.setSuffix(" mm")
            self.sides = widgets.ComboBox()
            for k, t in layers.SIDES.items():
                self.sides.addItem(t, k)
            self.backing = widgets.ComboBox()
            self.back_t = widgets.MmDoubleSpinBox()
            self.back_t.setRange(0.1, 3.0)
            self.back_t.setDecimals(1)
            self.back_t.setSingleStep(0.1)
            self.back_t.setSuffix(" mm")
            self.way = widgets.ComboBox()
            for k, t in layers.WAYS.items():
                self.way.addItem(t, k)
            self._lbl_back = QtWidgets.QLabel(_tr("Backing"))
            self._lbl_way = QtWidgets.QLabel(_tr("Thickness field"))
            for w in (self.type, self.sides, self.backing, self.way):
                w.setSizeAdjustPolicy(QtWidgets.QComboBox.AdjustToContents)
            g.addWidget(self.type, 0, 0)
            g.addWidget(self.face, 0, 1)
            g.addWidget(self.sides, 1, 0, 1, 2)
            g.addWidget(self._lbl_back, 2, 0, 1, 2)
            g.addWidget(self.backing, 3, 0)
            g.addWidget(self.back_t, 3, 1)
            g.addWidget(self._lbl_way, 4, 0, 1, 2)
            g.addWidget(self.way, 5, 0, 1, 2)
            g.setColumnStretch(2, 1)
            self._value = {}
            self._fill_backing("hpl")
            for w in (self.type, self.sides, self.backing, self.way):
                w.activated.connect(self._edited)
            for w in (self.face, self.back_t):
                w.editingFinished.connect(self._edited)
            self._show()

        def _fill_backing(self, t):
            import layers
            old = self.backing.blockSignals(True)
            now = self.backing.currentData()
            self.backing.clear()
            for k in layers.BACKING_FOR.get(t, ()):
                self.backing.addItem(layers.BACKINGS[k], k)
            i = self.backing.findData(now)
            self.backing.setCurrentIndex(max(0, i))
            self.backing.blockSignals(old)

        def _edited(self, *_a):
            import layers
            t = self.type.currentData() or ""
            if not t:
                self._value = {}
            elif t == "none":
                self._value = {"type": "none"}
            else:
                new_type = t != self._value.get("type")
                if new_type:
                    self._fill_backing(t)
                v = {"type": t, "thickness": (layers.FACE_THICKNESS[t] if new_type else self.face.value()),
                     "sides": self.sides.currentData(), "backing": self.backing.currentData(),
                     "backing_thickness": None if new_type else self.back_t.value(),
                     "way": self.way.currentData()}
                self._value = layers.normalize(v)
            self._show()
            self.changed.emit()

        def _show(self):
            import layers
            v = layers.normalize(self._value)
            ws = (self.type, self.face, self.sides, self.backing, self.back_t, self.way)
            old = [w.blockSignals(True) for w in ws]
            try:
                self.type.setCurrentIndex(max(0, self.type.findData(
                    v["type"] if v else (self._value or {}).get("type", ""))))
                on = v is not None
                for w in (self.face, self.sides, self.way, self._lbl_way):
                    w.setVisible(on)
                one = on and v["sides"] == "one"
                for w in (self.backing, self.back_t, self._lbl_back):
                    w.setVisible(one)
                if on:
                    self._fill_backing(v["type"])
                    self.face.setValue(v["thickness"])
                    self.sides.setCurrentIndex(max(0, self.sides.findData(v["sides"])))
                    self.backing.setCurrentIndex(max(0, self.backing.findData(v["backing"])))
                    self.back_t.setValue(v["backing_thickness"])
                    self.back_t.setEnabled(v["backing"] != "blind_veneer")
                    self.way.setCurrentIndex(max(0, self.way.findData(v["way"])))
            finally:
                for w, b in zip(ws, old):
                    w.blockSignals(b)

        def value(self):
            return dict(self._value) if self._value else {}

        def set_(self, value):
            import layers
            if isinstance(value, dict) and value.get("type") == "none":
                self._value = {"type": "none"}
            else:
                self._value = layers.normalize(value) or {}
            self._show()
            self.changed.emit()

    class LayerThickness(Custom):
        """The thickness field of a row with a Belag (user 2026-12-24, QH1):
        shows and takes the carrier (way glued, standard) or the finished
        part; value() is always the finished part (the construction's)."""

        def __init__(self, layer, parent=None):
            super().__init__(parent)
            hb = QtWidgets.QHBoxLayout(self)
            hb.setContentsMargins(0, 0, 0, 0)
            import widgets
            self.spin = widgets.MmDoubleSpinBox()
            self.spin.setRange(0.0, 200.0)
            self.spin.setDecimals(1)
            self.spin.setSuffix(" mm")
            self.note = QtWidgets.QLabel("")
            self.note.setStyleSheet("color: #888;")
            hb.addWidget(self.spin)
            hb.addWidget(self.note)
            hb.addStretch(1)
            self._layer = layer            # callable -> Belag dict
            self._finished = 0.0
            self.spin.editingFinished.connect(self._typed)

        def _typed(self):
            import layers
            v = layers.stored(self.spin.value(), self._layer())
            if abs(v - self._finished) > 1e-6:
                self._finished = v
                self._show()
                self.changed.emit()

        def _show(self):
            import layers
            lay = self._layer()
            self._last_lay = layers.normalize(lay)
            self._last_way = (self._last_lay or {}).get("way")
            old = self.spin.blockSignals(True)
            self.spin.setValue(layers.shown(self._finished, lay))
            self.spin.blockSignals(old)
            self.note.setText(layer_thickness_note(self._finished, lay))

        def layer_changed(self):
            """A new Belag: within "carrier + layers" the carrier stays, so
            the finished part changes, also when the Belag goes away (no
            adding up when the Plattenart is switched back and forth, user
            2026-12-25); switching the way or "finished part" keeps the
            finished part (user 2026-12-24)."""
            import layers
            lay = layers.normalize(self._layer())
            prev_lay = getattr(self, "_last_lay", None)
            prev, self._last_way = getattr(self, "_last_way", None), (lay or {}).get("way")
            if lay is None:
                if prev_lay is not None and prev_lay["way"] == "glued":
                    v = layers.shown(self._finished, prev_lay)      # the carrier
                    if abs(v - self._finished) > 1e-6:
                        self._finished = v
                        self._show()
                        self.changed.emit()
                        return
                self._show()
                return
            if lay["way"] == "ground" or prev == "ground":
                self._show()
                return
            v = layers.stored(self.spin.value(), lay)
            if abs(v - self._finished) > 1e-6:
                self._finished = v
                self._show()
                self.changed.emit()
            else:
                self._show()

        def value(self):
            return self._finished

        def setValue(self, typed):
            """Like typing into the field (what the user sees)."""
            self.spin.setValue(float(typed))
            self._typed()

        def set_(self, value):
            try:
                self._finished = float(value or 0)
            except (TypeError, ValueError):
                self._finished = 0.0
            self._show()
            self.changed.emit()

    class OwnDecorDialog(QtWidgets.QDialog):
        """Add an own decor: name + the sheet's Maserung (M4)."""

        def __init__(self, name="", parent=None, grain="along", color=None):
            super().__init__(parent)
            self.setWindowTitle(_tr("Own decor"))
            form = QtWidgets.QFormLayout(self)
            self.name = QtWidgets.QLineEdit(name)
            self.name.setObjectName("own_decor_name")
            form.addRow(_tr("Name:"), self.name)
            self.grain = QtWidgets.QComboBox()
            self.grain.setObjectName("own_decor_grain")
            for value, text in GRAIN_CHOICES():
                self.grain.addItem(text, value)
            # like a decor nobody knows (user 2026-12-24): Maserung along
            self.grain.setCurrentIndex(max(0, self.grain.findData(grain)))
            form.addRow(_tr("Grain of the sheet:"), self.grain)
            # colour in 3D, kept with the decor (user 2026-12-24: no maker
            # colours; only here, not next to every decor field)
            self.color = ColorButton(color)
            self.color.setObjectName("own_decor_color")
            form.addRow(_tr("Colour in 3D:"), self.color)
            buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
            buttons.accepted.connect(self.accept)
            buttons.rejected.connect(self.reject)
            form.addRow(buttons)

        def entry(self):
            e = {"name": self.name.text().strip(), "grain": self.grain.currentData()}
            if self.color.value():
                e["color"] = self.color.value()
            return e

    class ColorButton(QtWidgets.QWidget):
        """A colour or none: a swatch button (click = pick) and "none"."""

        def __init__(self, color=None, parent=None):
            super().__init__(parent)
            hb = QtWidgets.QHBoxLayout(self)
            hb.setContentsMargins(0, 0, 0, 0)
            self.button = QtWidgets.QPushButton()
            self.button.setObjectName("color_pick")
            self.button.setIconSize(QtCore.QSize(20, 20))
            self.button.clicked.connect(self._pick)
            self.clear = QtWidgets.QPushButton(_tr("No colour"))
            self.clear.setObjectName("color_clear")
            self.clear.clicked.connect(lambda: self.set_(None))
            hb.addWidget(self.button)
            hb.addWidget(self.clear)
            hb.addStretch(1)
            self.set_(color)

        def value(self):
            return self._color

        def set_(self, color):
            import decor_color
            self._color = color if decor_color.valid(color) else None
            pix = QtGui.QPixmap(20, 20)
            pix.fill(QtGui.QColor(self._color) if self._color else QtCore.Qt.transparent)
            p = QtGui.QPainter(pix)
            p.setPen(QtGui.QColor("#666666"))
            p.drawRect(0, 0, 19, 19)
            if not self._color:
                p.drawLine(0, 19, 19, 0)
            p.end()
            self.button.setIcon(QtGui.QIcon(pix))
            self.button.setText(_tr("Pick colour …") if not self._color else "")
            self.clear.setEnabled(bool(self._color))

        def _pick(self):
            c = QtWidgets.QColorDialog.getColor(QtGui.QColor(self._color or "#ffffff"), self, _tr("Colour in 3D"))
            if c.isValid():
                self.set_(c.name())

    class KindsDialog(QtWidgets.QDialog):
        """Plattenarten / Kantenarten (M8): the shipped kinds with a tick each
        (only ticked ones are offered), own kinds ticked or removed, "Eigene
        Art hinzufügen" asks for one name. Material kinds also list the own
        decors (remove only)."""

        def __init__(self, title, shipped, names, value, own_decors=None, fixed=(), parent=None):
            super().__init__(parent)
            self.setWindowTitle(title)
            self.names = names
            self.fixed = list(fixed)
            vb = QtWidgets.QVBoxLayout(self)
            self.list_ = QtWidgets.QListWidget()
            self.list_.setObjectName("kinds_list")
            vb.addWidget(self.list_)
            for k in list(shipped) + [k for k in value if k not in shipped]:
                self._row(k, k in value or k in self.fixed, own=k not in shipped)
            add = QtWidgets.QPushButton(_tr("Add own kind …"))
            add.setObjectName("kinds_add")
            add.clicked.connect(self._add)
            self.remove = QtWidgets.QPushButton(_tr("Remove own kind"))
            self.remove.setObjectName("kinds_remove")
            self.remove.clicked.connect(self._remove)
            hb = QtWidgets.QHBoxLayout()
            hb.addWidget(add)
            hb.addWidget(self.remove)
            hb.addStretch(1)
            vb.addLayout(hb)
            self.decors = None
            if own_decors is not None:
                vb.addWidget(QtWidgets.QLabel(_tr("Own decors")))
                # name + Maserung of the sheet, changeable here (user
                # 2026-12-24: längs / quer / ohne per own decor)
                self.decors = QtWidgets.QTableWidget(0, 2)
                self.decors.setObjectName("own_decors_list")
                self.decors.setHorizontalHeaderLabels([_tr("Decor"), _tr("Grain of the sheet")])
                self.decors.verticalHeader().hide()
                self.decors.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
                self.decors.setSelectionMode(QtWidgets.QAbstractItemView.SingleSelection)
                self.decors.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
                self.decors.horizontalHeader().setStretchLastSection(True)
                for d in own_decors:
                    r = self.decors.rowCount()
                    self.decors.insertRow(r)
                    it = QtWidgets.QTableWidgetItem(d["name"])
                    it.setData(QtCore.Qt.UserRole, d)
                    self.decors.setItem(r, 0, it)
                    box = QtWidgets.QComboBox()
                    box.setObjectName("own_decor_grain_" + str(r))
                    for value, text in GRAIN_CHOICES():
                        box.addItem(text, value)
                    box.setCurrentIndex(max(0, box.findData(d.get("grain"))))
                    self.decors.setCellWidget(r, 1, box)
                self.decors.resizeColumnToContents(0)
                vb.addWidget(self.decors)
                rm = QtWidgets.QPushButton(_tr("Remove own decor"))
                rm.setObjectName("own_decor_remove")
                rm.clicked.connect(lambda: self.decors.currentRow() >= 0
                                   and self.decors.removeRow(self.decors.currentRow()))
                vb.addWidget(rm, 0, QtCore.Qt.AlignLeft)
            buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
            buttons.accepted.connect(self.accept)
            buttons.rejected.connect(self.reject)
            vb.addWidget(buttons)

        def _row(self, key, ticked, own):
            it = QtWidgets.QListWidgetItem(self.names(key))
            it.setData(QtCore.Qt.UserRole, key)
            it.setData(QtCore.Qt.UserRole + 1, own)
            if key in self.fixed:
                it.setFlags(it.flags() & ~QtCore.Qt.ItemIsUserCheckable)
            else:
                it.setFlags(it.flags() | QtCore.Qt.ItemIsUserCheckable)
            it.setCheckState(QtCore.Qt.Checked if ticked else QtCore.Qt.Unchecked)
            self.list_.addItem(it)
            return it

        def _add(self):
            name, ok = QtWidgets.QInputDialog.getText(self, _tr("Own kind"), _tr("Name:"))
            name = str(name or "").strip()
            if ok and name and name not in self.value():
                self.list_.setCurrentItem(self._row(name, True, own=True))

        def _remove(self):
            it = self.list_.currentItem()
            if it is not None and it.data(QtCore.Qt.UserRole + 1):
                self.list_.takeItem(self.list_.row(it))

        def value(self):
            out = []
            for i in range(self.list_.count()):
                it = self.list_.item(i)
                if it.checkState() == QtCore.Qt.Checked or it.data(QtCore.Qt.UserRole) in self.fixed:
                    out.append(it.data(QtCore.Qt.UserRole))
            return out

        def own_decors(self):
            if self.decors is None:
                return None
            out = []
            for r in range(self.decors.rowCount()):
                d = dict(self.decors.item(r, 0).data(QtCore.Qt.UserRole))
                d["grain"] = self.decors.cellWidget(r, 1).currentData()
                out.append(d)
            return out


def _quiet():
    """"Nothing" values say nothing in the summary (user 2026-12-23: a lot
    of text)."""
    return (_tr("no decor"), _tr("no grain"), _tr("no edge"))


def summary_html(items):
    """One line per row (user 2026-12-23): [(text, own)] in the form's order
    -> "19 mm · H1145 ST10 auf Spanplatte · ..."; a value that only follows
    the settings (editor) in grey."""
    import html
    out = []
    quiet = _quiet()
    for text, own in items:
        if not text or text in quiet:
            continue
        t = html.escape(str(text))
        out.append(t if own else f'<span style="color:#888;">{t}</span>')
    return " · ".join(out)


def thickness_text(row, value):
    from cut_list import number
    return f"{number(float(value or 0))} mm" if row["thickness"] else _tr("thickness {0}").format(row["like"])


def grain_item(sheet_none, text):
    return _tr("no grain") if sheet_none or not text else _tr("grain {0}").format(str(text).lower())


if QtWidgets is not None:

    ROW_STYLE = (
        'QFrame[sd_row="true"] { border: 1px solid palette(mid); border-radius: 6px;'
        ' background: palette(base); margin-bottom: 6px; }'
        ' QWidget[sd_row_body="true"] { background: palette(alternate-base); border-radius: 4px; }'
        ' QPushButton[sd_row_button="true"] { min-width: 0px; padding: 2px 10px;'
        ' color: palette(highlight); border: 1px solid palette(highlight); border-radius: 4px; }'
        ' QPushButton[sd_row_button="true"]:checked { color: palette(highlighted-text);'
        ' background: palette(highlight); }')

    class RowPanel(QtWidgets.QFrame):
        """A row of the Material page and of the editor's Material section
        (user 2026-12-23): name, a summary line and "Change" that opens the
        form below it, the fields in the agreed order (thickness, decor,
        carrier, grain, edge thickness, edge kind, front edge decor, which
        edges)."""

        def __init__(self, label, parent=None):
            super().__init__(parent)
            self.setObjectName("material_row")
            # each row its own light box, the open form a shade darker, the
            # button in the accent colour (user 2026-12-25, "very busy");
            # palette colours so dark themes keep working. A property, not
            # the object name: the places rename the frame per row.
            self.setProperty("sd_row", True)
            self.setStyleSheet(ROW_STYLE)
            vb = QtWidgets.QVBoxLayout(self)
            vb.setContentsMargins(8, 4, 6, 4)
            vb.setSpacing(2)
            head = QtWidgets.QHBoxLayout()
            self.name = QtWidgets.QLabel(f"<b>{label}</b>")
            self.name.setMinimumWidth(95)
            self.summary = QtWidgets.QLabel("")
            self.summary.setWordWrap(True)
            self.summary.setTextFormat(QtCore.Qt.RichText)
            self.summary.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Preferred)
            self.button = QtWidgets.QPushButton(_tr("Change") + "  ▾")
            self.button.setCheckable(True)
            self.button.setProperty("sd_row_button", True)
            self.button.setCursor(QtCore.Qt.PointingHandCursor)
            self.tail = QtWidgets.QHBoxLayout()
            head.addWidget(self.name)
            head.addWidget(self.summary, 1)
            head.addLayout(self.tail)
            head.addWidget(self.button)
            vb.addLayout(head)
            self.body = QtWidgets.QWidget()
            self.body.setProperty("sd_row_body", True)
            self.body.setAttribute(QtCore.Qt.WA_StyledBackground, True)
            self.form = QtWidgets.QFormLayout(self.body)
            self.form.setContentsMargins(10, 2, 0, 8)
            self.form.setLabelAlignment(QtCore.Qt.AlignLeft)
            self.body.hide()
            vb.addWidget(self.body)
            self.button.toggled.connect(self.body.setVisible)
            # open: the same button closes it again (user 2026-12-25)
            self.button.toggled.connect(lambda on: self.button.setText(_tr("Close") + "  ▴" if on else _tr("Change") + "  ▾"))

        def add(self, label, widget):
            """A form line; a widget (or a layout of several) with its label."""
            if isinstance(widget, QtWidgets.QLayout):
                w = QtWidgets.QWidget()
                w.setLayout(widget)
                widget.setContentsMargins(0, 0, 0, 0)
                widget = w
            self.form.addRow(label, widget)
            return widget

        def set_summary(self, items):
            self.summary.setText(summary_html(items))

    def line(*widgets):
        """Widgets side by side for one form line, left aligned."""
        hb = QtWidgets.QHBoxLayout()
        for w in widgets:
            hb.addWidget(w)
        hb.addStretch(1)
        return hb


def GRAIN_CHOICES():
    """Maserung of a sheet: (value, text) for the choice boxes."""
    return (("along", _tr("Along the sheet length")), ("across", _tr("Across the sheet length")),
            ("none", _tr("No grain")))


def grain_text(g):
    return {"none": _tr("no grain"), "along": _tr("grain along"), "across": _tr("grain across")}.get(g, g)


# ── Plattenart block + edge table (user 2026-12-24, mockup_kanten.py) ───────
# One block for the settings rows, the editor rows and the part pages: Platte
# (Plattenart, Dicke, Dekor / Holz, Träger, Belag, Maserung) and Kanten (one
# line per edge: tick, Dicke, Material, Dekor / Holz). A level below the
# settings shows the values it inherits in grey; a change makes them its own
# (black, ↺ takes them back). The places only say where the values live.

GREY = "color: #888;"
ORANGE = "color: #b06000;"


def board_rows(board, layers=None):
    """Which lines a Plattenart shows (pure with `layers` given, tests): third
    field label key (decor / hpl_decor / wood / None), carrier label (carrier /
    board / None), Belag line. Without the "layers" switch an HPL or veneered
    board is a bought, finished board: no Belag line (user 2026-12-24)."""
    if layers is None:
        import part_material
        layers = part_material.layers_on()
    third = {"decor": "decor", "hpl": "hpl_decor", "veneer": "wood", "solid": "wood"}.get(board)
    carrier = None if board in ("solid", "follow") else ("board" if board == "raw" else "carrier")
    return {"third": third if board != "follow" else None, "carrier": carrier,
            "layer": bool(layers) and board in ("hpl", "veneer")}


def carriers(board, kinds):
    """The carriers a Plattenart offers: its list in the order of the
    user's kinds (materials.kinds), then the user's own kinds."""
    import part_material
    shipped = set(part_material.KIND_NAMES)
    base = part_material.CARRIERS.get(board, ())
    ks = [k for k in kinds if k != "solid_wood"]
    return [k for k in ks if k in base] + [k for k in ks if k not in shipped]


def edge_choices(edge_kind, board, front_board=None, like_fronts=False):
    """Fixed entries of an edge's third field (E2-E5): [(value, label key)];
    "" = like the board (only when the material can be), "fronts" = like the
    fronts (only the cabinet front edge)."""
    import part_material
    out = []
    if part_material.edge_like_ok(edge_kind, board):
        out.append(("", "like_board"))
    if like_fronts and (front_board is None or part_material.edge_like_ok(edge_kind, front_board)):
        out.append(("fronts", "like_fronts"))
    return out


# the thickness a ticked edge starts with when it has none (user 2026-12-25)
EDGE_START = 2.0


def board_shown(v, follows=()):
    """A level's board as the block shows it (pure): "follow" for a row that
    follows the cabinet / fronts, else normalized; {} -> Rohe Platte."""
    import part_material
    v = v or {}
    if v.get("kind") in follows:
        return {"kind": v["kind"], "board": "follow", "decor": ""}
    return part_material.normalize_board(v) if v else {"board": "raw", "kind": "", "decor": ""}


def row_summary(row, v, thickness, grain_label, has_grain, edge_lines, own=None):
    """[(text, own)] of a Material row for RowPanel.set_summary (pure, also
    for a row whose block is not built yet): v the shown board, edge_lines
    [(label, values)] or None (no edge table); own: {"thickness", "board",
    "grain", "edges"} -> bool (grey = inherited)."""
    import layers
    own = own or {}
    items = [(thickness_text(row, thickness), own.get("thickness", True)),
             (board_summary(v), own.get("board", True))]
    if board_rows(v["board"])["layer"]:
        items.append((layers.text(v.get("layer")), own.get("board", True)))
    items.append((grain_item(not has_grain, grain_label), own.get("grain", True)))
    if edge_lines is not None:
        if v["board"] == "solid":
            items.append((_tr("no edges"), own.get("edges", True)))
        else:
            items.append((edges_summary(edge_lines), own.get("edges", True)))
    return items


if QtWidgets is not None:
    import widgets as _w

    def _style(ws, style):
        # only a change: setStyleSheet polishes the widget again each time
        # (the refreshes after every edit were most of the editor's time)
        for w in ws:
            if w is not None and w.styleSheet() != style:
                w.setStyleSheet(style)

    class BoardFields(QtCore.QObject):
        """Plattenart, Dekor / Holz, Träger, Belag of one level. state:
        own (dict or None) and inherited (dict or None: settings level);
        changed(dict or None) gives the level's new own value."""
        changed = QtCore.Signal(object)
        own_wanted = QtCore.Signal(str)

        def __init__(self, decors, kinds, follows=(), parent=None):
            import part_material
            super().__init__(parent)
            self.kinds = list(kinds)
            self.follows = list(follows)
            self.board = _w.ComboBox()
            self.board.setObjectName("board_kind")
            for f in self.follows:
                self.board.addItem(part_material.kind_name(f), f)
            for b in part_material.BOARDS:
                self.board.addItem(part_material.BOARD_NAMES[b], b)
            self.board.setSizeAdjustPolicy(QtWidgets.QComboBox.AdjustToContents)
            self.decor = DecorBox(decors)
            self.decor.setObjectName("board_decor")
            self._decors = list(decors)
            self.carrier = _w.ComboBox()
            self.carrier.setObjectName("board_carrier")
            self.carrier.setSizeAdjustPolicy(QtWidgets.QComboBox.AdjustToContents)
            self.layer = LayerBox()
            self.layer.type.hide()
            self.layer.setObjectName("board_layer")
            self.reset = QtWidgets.QToolButton()
            self.reset.setText("↺")
            self.reset.setObjectName("board_reset")
            self.reset.setToolTip(_tr("Back to the inherited board"))
            self.reset.hide()
            self._own, self._inh = None, None
            self.board.activated.connect(lambda _i: self._edited("board"))
            self.decor.changed.connect(lambda: self._edited("decor"))
            self.decor.own_wanted.connect(self.own_wanted)
            self.carrier.activated.connect(lambda _i: self._edited("carrier"))
            self.layer.changed.connect(lambda: self._edited("layer"))
            self.reset.clicked.connect(lambda: self.changed.emit(None))

        # -- values
        def shown(self):
            """The values shown: own, else inherited (normalized), else {}."""
            return board_shown(self._own if self._own else (self._inh or {}), self.follows)

        def board_kind(self):
            return self.shown()["board"]

        def set_state(self, own, inherited=None):
            self._own = dict(own) if isinstance(own, dict) and own else None
            self._inh = dict(inherited) if isinstance(inherited, dict) else None
            self.refresh()

        def _edited(self, what):
            import part_material
            import layers
            v = dict(self.shown())
            if what == "board":
                b = self.board.currentData()
                if b in self.follows:
                    self.changed.emit({"kind": b, "decor": ""})
                    return
                old = v.get("board")
                v["board"] = b
                if old == "follow":
                    v["kind"] = ""
                if b != old and (part_material.has_wood(b) != part_material.has_wood(old)
                                 or b == "raw" or old == "raw"):
                    v["decor"] = ""          # a decor is no wood and the other way round
                if b == "solid":
                    v["kind"] = "solid_wood"
                elif v.get("kind") not in carriers(b, self.kinds):
                    cs = carriers(b, self.kinds)
                    v["kind"] = cs[0] if cs else ""
                v.pop("layer", None)
            elif what == "decor":
                v["decor"] = self.decor.value()
                if v.get("board") == "decor":
                    # decor first: the catalog's carrier (C6)
                    k = catalog_carrier(v["decor"], carriers("decor", self.kinds), v.get("kind", ""))
                    if k:
                        v["kind"] = k
            elif what == "carrier":
                v["kind"] = self.carrier.currentData() or ""
            elif what == "layer":
                lay = self.layer.value()
                v["layer"] = layers.normalize(dict(lay, type=v.get("board"))) if lay else {"type": v.get("board")}
            self.changed.emit(part_material.normalize_board(v))

        # -- display
        def refresh(self):
            import part_material
            v = self.shown()
            b = v["board"]
            own = self._own is not None or self._inh is None
            ws = (self.board, self.decor, self.carrier, self.layer)
            old = [w.blockSignals(True) for w in ws]
            try:
                self.board.setCurrentIndex(max(0, self.board.findData(v["kind"] if b == "follow" else b)))
                rows = board_rows(b)
                wood = rows["third"] == "wood"
                self.decor.set_wood(wood, list(part_material.WOODS) if wood else None)
                self.decor.placeholder(_tr("e.g. oak") if wood else _tr("pick a decor"))
                self.decor.set_(v.get("decor", ""))
                cs = carriers(b, self.kinds)
                cs = cs + ([v["kind"]] if v.get("kind") and v["kind"] not in cs and b not in ("solid", "follow")
                           else [])
                if [self.carrier.itemData(i) for i in range(self.carrier.count())] != cs:
                    self.carrier.clear()             # only a new list (speed)
                    for k in cs:
                        self.carrier.addItem(part_material.kind_name(k), k)
                self.carrier.setCurrentIndex(max(0, self.carrier.findData(v.get("kind", ""))))
                if rows["layer"]:
                    self.layer.set_(dict(v.get("layer") or {"type": b}))
            finally:
                for w, o in zip(ws, old):
                    w.blockSignals(o)
            st = "" if own else GREY
            _style((self.board, self.carrier), st)
            self.reset.setVisible(self._own is not None and self._inh is not None)
            # a decor / veneer / solid board without its decor or wood: say it
            # (E7 style; "z.B. Eiche" read like a value, user 2026-12-25)
            missing = rows["third"] in ("decor", "hpl_decor", "wood") and not v.get("decor")
            _style((self.decor.box,), ORANGE if missing else st)
            if missing:
                self.decor.placeholder(_tr("please pick"))

        def labels(self):
            """Texts of the lines for the current Plattenart."""
            rows = board_rows(self.board_kind())
            return {"third": {"decor": _tr("Decor"), "hpl_decor": _tr("HPL decor"), "wood": _tr("Wood")}.get(
                rows["third"], ""), "carrier": _tr("Board") if rows["carrier"] == "board" else _tr("Carrier")}

    def grain_none_box():
        """The greyed "ohne" shown instead of the grain field on a board
        without grain (user 2026-12-24); the real field keeps its value."""
        import widgets
        cb = widgets.ComboBox()
        cb.addItem(_tr("none", "grain"))
        cb.setEnabled(False)
        cb.setObjectName("grain_none")
        cb.hide()
        return cb

    def grain_show(combo, has_grain, note=None, none_box=None):
        """Maserung without grain on the sheet: the field stays in place,
        greyed, showing "ohne" (none_box), the stored direction untouched."""
        if none_box is not None:
            combo.setVisible(bool(has_grain))
            none_box.setVisible(not has_grain)
        else:
            combo.setEnabled(bool(has_grain))
        if note is not None:
            note.setText("" if has_grain else _tr("board without grain"))

    class EdgeRow(QtCore.QObject):
        """One edge line: tick, Dicke, Material, Dekor / Holz (+ ↺ below the
        settings). get() -> (own dict or None, inherited dict or None),
        set(dict or None); values {active, thickness, kind, decor}; kind ""
        = from the board (E6), decor "" = like the board, "fronts" = like the
        fronts. board() -> Plattenart the edge sits on, front_board() for
        "wie Fronten"."""
        changed = QtCore.Signal()

        def __init__(self, label, get, set_, board, decors, kinds, like_fronts=False,
                     front_board=None, name=""):
            import edge_band
            super().__init__()
            self._get, self._set, self._board = get, set_, board
            self._front_board = front_board or (lambda: None)
            self.like_fronts = like_fronts
            self._decors = list(decors)
            self.tick = QtWidgets.QCheckBox(label)
            self.tick.setObjectName(f"edge_tick_{name}")
            self.th = _w.mm(0, 20, decimals=1)
            self.th.setSingleStep(0.1)
            self.th.setObjectName(f"edge_thickness_{name}")
            self.kind = _w.ComboBox()
            self.kind.setObjectName(f"edge_kind_{name}")
            for k in kinds:
                self.kind.addItem(edge_band.kind_name(k), k)
            self.decor = DecorBox(decors)
            self.decor.setObjectName(f"edge_decor_{name}")
            # narrow columns: the table must fit the editor's task panel
            # (user 2026-12-25); the decor column takes the rest
            self.decor.box.setMinimumWidth(110)
            self.decor.box.setSizeAdjustPolicy(QtWidgets.QComboBox.AdjustToMinimumContentsLengthWithIcon)
            self.decor.box.setMinimumContentsLength(8)
            self.kind.setSizeAdjustPolicy(QtWidgets.QComboBox.AdjustToMinimumContentsLengthWithIcon)
            self.kind.setMinimumContentsLength(7)
            self.reset = QtWidgets.QToolButton()
            self.reset.setText("↺")
            self.reset.setObjectName(f"edge_reset_{name}")
            self.reset.setToolTip(_tr("Back to the inherited edge"))
            self._last_th = 0.0
            self.tick.toggled.connect(lambda _b: self._edited())
            self.th.editingFinished.connect(self._edited)
            self.kind.activated.connect(lambda _i: self._edited())
            self.decor.changed.connect(self._edited)
            self.reset.clicked.connect(lambda: (self._set(None), self.changed.emit()))
            self.refresh()

        def set_kinds(self, kinds):
            import edge_band
            old = self.kind.blockSignals(True)
            self.kind.clear()
            for k in kinds:
                self.kind.addItem(edge_band.kind_name(k), k)
            self.kind.blockSignals(old)
            self.refresh()

        def values(self):
            own, inh = self._get()
            v = dict(inh or {})
            v.update(own or {})
            v.setdefault("active", False)
            v.setdefault("thickness", 0.0)
            v.setdefault("kind", "")
            v.setdefault("decor", "")
            return v

        def _edited(self):
            import edge_band
            v = self.values()
            v["active"] = self.tick.isChecked()
            th = float(self.th.value())
            v["thickness"] = th if th > 0 else (self._last_th or float(v.get("thickness") or 0) or EDGE_START)
            k = self.kind.currentData() or ""
            # a pick of the start value keeps "" (from the board)
            v["kind"] = "" if (k == edge_band.from_board(self._board()) and not v.get("kind")) else k
            v["decor"] = self.decor.value()
            self._set(v)
            self.changed.emit()

        def refresh(self):
            import edge_band
            import part_material
            own, inh = self._get()
            v = self.values()
            board = self._board()
            kind = edge_band.kind_of(v["kind"], board)
            ws = (self.tick, self.th, self.kind, self.decor)
            old = [w.blockSignals(True) for w in ws]
            try:
                self.tick.setChecked(bool(v["active"]))
                if float(v["thickness"] or 0) > 0:
                    self._last_th = float(v["thickness"])
                # an edge without a thickness shows where a tick starts (2 mm)
                self.th.setValue(float(v["thickness"] or 0) or self._last_th or EDGE_START)
                i = self.kind.findData(kind)
                if i < 0:
                    self.kind.addItem(edge_band.kind_name(kind), kind)
                    i = self.kind.count() - 1
                self.kind.setCurrentIndex(i)
                wood = edge_band.is_wood(kind)
                fixed = [(_tr("like the board") if key == "like_board" else _tr("like the fronts"), val)
                         for val, key in edge_choices(kind, board, self._front_board(), self.like_fronts)]
                self.decor._fixed = fixed
                # "wie Fronten" that doesn't fit: greyed with the reason
                off = []
                if self.like_fronts and "fronts" not in [x for _l, x in fixed]:
                    fb = self._front_board()
                    off = [(_tr("like the fronts") + " (" + (_tr("fronts without decor") if fb in (None, "raw")
                                                              else _tr("does not fit this edge")) + ")",
                            _tr("The fronts have no decor or wood this edge material can take."))]
                self.decor._fixed_off = off
                self.decor.set_wood(wood, list(part_material.WOODS) if wood else None)
                self.decor.set_(v["decor"])
                missing = v["decor"] in ("", "fronts") and v["decor"] not in [x for _l, x in fixed]
                if missing:
                    self.decor.box.setEditText("")
                    self.decor.placeholder(_tr("please pick"))
            finally:
                for w, o in zip(ws, old):
                    w.blockSignals(o)
            on = bool(v["active"])
            for w in (self.th, self.kind, self.decor):
                w.setEnabled(on)
            inherited = own is None and inh is not None
            _style((self.tick, self.th, self.kind), GREY if inherited else "")
            _style((self.decor.box,), ORANGE if (on and missing) else (GREY if inherited else ""))
            self.reset.setVisible(own is not None and inh is not None)

    class EdgeTable(QtWidgets.QWidget):
        """The Kanten lines of a block (user 2026-12-24); a solid wood board
        shows "Massivholz: keine Kanten." instead (E1). materials=False (the
        material switch off, R1): only tick and Dicke."""
        changed = QtCore.Signal()

        def __init__(self, rows, hint="", board=None, parent=None, materials=True):
            super().__init__(parent)
            self.rows = list(rows)
            self._board = board or (lambda: "raw")
            vb = QtWidgets.QVBoxLayout(self)
            vb.setContentsMargins(0, 0, 0, 0)
            self.grid_w = QtWidgets.QWidget()
            g = QtWidgets.QGridLayout(self.grid_w)
            g.setContentsMargins(0, 0, 0, 0)
            g.setHorizontalSpacing(6)
            heads = ("", _tr("Thickness"), _tr("Material"), _tr("Decor / wood"))
            for c, t in enumerate(heads if materials else heads[:2]):
                lab = QtWidgets.QLabel(t)
                lab.setStyleSheet("color: #555;")
                g.addWidget(lab, 0, c)
            for r, row in enumerate(self.rows, start=1):
                for c, w in enumerate((row.tick, row.th, row.kind, row.decor, row.reset)):
                    g.addWidget(w, r, c)
                if not materials:
                    row.kind.hide()
                    row.decor.hide()
                row.changed.connect(self.changed)
            g.setColumnStretch(3 if materials else 5, 1)
            vb.addWidget(self.grid_w)
            self.hint = QtWidgets.QLabel(hint)
            self.hint.setWordWrap(True)
            self.hint.setStyleSheet(GREY)
            self.hint.setVisible(bool(hint))
            vb.addWidget(self.hint)
            self.none = QtWidgets.QLabel(_tr("Solid wood: no edges."))
            self.none.setStyleSheet(GREY)
            vb.addWidget(self.none)
            self.refresh()

        def refresh(self):
            solid = self._board() == "solid"
            self.grid_w.setVisible(not solid)
            self.hint.setVisible(not solid and bool(self.hint.text()))
            self.none.setVisible(solid)
            if not solid:
                for r in self.rows:
                    r.refresh()

    def heading(text):
        lab = QtWidgets.QLabel(f"<b>{text}</b>")
        lab.setStyleSheet("color: #555; margin-top: 6px;")
        return lab

    class PathValue(Custom):
        """A settings path held for a block (settings dialog: save, reset,
        search treat it like any field)."""

        def __init__(self, parent=None):
            super().__init__(parent)
            self._v = None
            self.hide()

        def value(self):
            import copy
            return copy.deepcopy(self._v)

        def set_(self, value):
            import copy
            self._v = copy.deepcopy(value)
            self.changed.emit()

        def put(self, value):
            """Set from the block (a user edit)."""
            self.set_(value)


def board_summary(v):
    """Summary text of a board by its Plattenart (user 2026-12-24):
    "F235 ST76 auf Spanplatte", "HPL F235 auf MDF", "Eiche furniert auf
    Spanplatte", "Spanplatte roh", "Eiche massiv", "Platte wie Korpus"."""
    import part_material
    b, k, d = v.get("board"), part_material.kind_name(v.get("kind", "")), v.get("decor", "")
    if b == "follow":
        return _tr("board {0}").format(part_material.kind_name(v.get("kind", "")))
    if b == "solid":
        return _tr("{0} solid").format(d or _tr("wood?"))
    if b == "raw":
        return _tr("{0} raw").format(k)
    if b == "veneer":
        return _tr("{0} veneered on {1}").format(d or _tr("wood?"), k)
    if b == "hpl":
        return _tr("HPL {0} on {1}").format(d or _tr("decor?"), k)
    return _tr("{0} on {1}").format(d or _tr("decor?"), k)


def edges_summary(lines):
    """"Kanten: vorne 2 mm ABS, hinten 1 mm Papier" from [(label, values)]."""
    import edge_band
    out = []
    for label, v in lines:
        if v.get("active") and float(v.get("thickness") or 0) > 0:
            d = str(v.get("decor") or "")
            third = "" if d == "" else (" " + (_tr("like the fronts") if d == "fronts" else d))
            from cut_list import number
            out.append(f"{str(label).lower()} {number(float(v['thickness']))} mm "
                       f"{edge_band.kind_name(v.get('kind') or 'abs')}"
                       + third)
    return _tr("edges: {0}").format(", ".join(out)) if out else _tr("no edges")


if QtWidgets is not None:

    class RowBlock(QtCore.QObject):
        """A Material row in one of the three places: the panel's lines in
        the agreed order and its summary (user 2026-12-24). The place hands
        in its bound thickness and grain inputs, the board fields and the
        edge lines; refresh() after any change."""

        def __init__(self, row, panel, board, thickness, grain, edges, sheets, show_grain=None,
                     thickness_note=None, catalog=True, layer_changed=None):
            super().__init__(panel)
            self.row, self.panel, self.board = row, panel, board
            self.thickness, self.grain = thickness, grain
            self._sheets, self._show_grain = sheets, show_grain
            self._catalog = catalog
            self._layer_changed = layer_changed
            f = panel.form
            f.addRow(heading(_tr("Board")))
            f.addRow(_tr("Board kind"), _hbox(board.board, board.reset))
            f.addRow(_tr("Thickness"), _hbox(thickness, thickness_note) if thickness_note else _hbox(thickness))
            self.third_lbl = QtWidgets.QLabel(_tr("Decor"))
            f.addRow(self.third_lbl, _hbox(board.decor))
            self.carrier_lbl = QtWidgets.QLabel(_tr("Carrier"))
            f.addRow(self.carrier_lbl, _hbox(board.carrier))
            self.layer_lbl = QtWidgets.QLabel(_tr("Layer"))
            f.addRow(self.layer_lbl, board.layer)
            self.grain_note = QtWidgets.QLabel("")
            self.grain_note.setStyleSheet(GREY)
            self.grain_none = grain_none_box()
            f.addRow(_tr("Grain"), _hbox(grain, self.grain_none, self.grain_note))
            self.cat_note = QtWidgets.QLabel("")
            self.cat_note.setWordWrap(True)
            self.cat_note.setStyleSheet(ORANGE)
            self.cat_note.setObjectName(f"catalog_note_{row['key']}")
            f.addRow("", self.cat_note)
            self.edges = None
            if edges:
                f.addRow(heading(_tr("Edges")))
                self.edges = EdgeTable(edges, row.get("hint", ""), board.board_kind)
                f.addRow(self.edges)
            board.changed.connect(lambda _v: QtCore.QTimer.singleShot(0, self.refresh))

        def has_grain(self):
            import part_material
            v = self.board.shown()
            return part_material.board_has_grain(v["board"], v.get("kind", ""), v.get("decor", ""),
                                                 self._sheets())

        def refresh(self):
            import layers
            try:
                self.board.refresh()
                lab = self.board.labels()
                rows = board_rows(self.board.board_kind())
                f = self.panel.form
                f.setRowVisible(self.third_lbl, rows["third"] is not None)
                self.third_lbl.setText(lab["third"])
                f.setRowVisible(self.carrier_lbl, rows["carrier"] is not None)
                self.carrier_lbl.setText(lab["carrier"])
                f.setRowVisible(self.layer_lbl, rows["layer"])
                grain_show(self.grain, self.has_grain(), self.grain_note, self.grain_none)
                if self.edges is not None:
                    self.edges.refresh()
                v = self.board.shown()
                note = ""
                if self._catalog and v["board"] in ("decor", "hpl") and v.get("decor"):
                    et = 0.0
                    if self.edges is not None:
                        ev = [r.values() for r in self.edges.rows if r.values().get("active")]
                        et = float(ev[0]["thickness"]) if ev else 0.0
                    th = self.thickness.value() if hasattr(self.thickness, "value") else 0
                    note = catalog_note(v.get("kind", ""), v["decor"], th, et)
                self.cat_note.setText(note)
                self.cat_note.setVisible(bool(note))
            except RuntimeError:
                pass

        def summary(self, own=None):
            """[(text, own)] for RowPanel.set_summary; own: {"thickness",
            "board", "grain", "edges"} -> bool (grey = inherited)."""
            return row_summary(self.row, self.board.shown(),
                               self.thickness.value() if self.row["thickness"] else 0,
                               self.grain.currentText(), self.has_grain(),
                               None if self.edges is None else
                               [(r.tick.text(), r.values()) for r in self.edges.rows], own)

    def _hbox(*ws):
        w = QtWidgets.QWidget()
        hb = QtWidgets.QHBoxLayout(w)
        hb.setContentsMargins(0, 0, 0, 0)
        for x in ws:
            if x is not None:
                hb.addWidget(x)
        hb.addStretch(1)
        return w


if QtWidgets is not None:

    class BoardForm(QtWidgets.QWidget):
        """The board lines of a part page (user 2026-12-24: the whole block
        on the part pages): Plattenart (+ ↺), Dekor / Holz, Träger, Belag;
        grey until this part has its own."""

        def __init__(self, fields, parent=None):
            super().__init__(parent)
            self._editor_own = True
            self.fields = fields
            self.form = QtWidgets.QFormLayout(self)
            self.form.setContentsMargins(0, 0, 0, 0)
            self.form.addRow(_tr("Board kind"), _hbox(fields.board, fields.reset))
            self.third_lbl = QtWidgets.QLabel(_tr("Decor"))
            self.form.addRow(self.third_lbl, _hbox(fields.decor))
            self.carrier_lbl = QtWidgets.QLabel(_tr("Carrier"))
            self.form.addRow(self.carrier_lbl, _hbox(fields.carrier))
            self.layer_lbl = QtWidgets.QLabel(_tr("Layer"))
            self.form.addRow(self.layer_lbl, fields.layer)

        def refresh(self):
            try:
                self.fields.refresh()
                rows = board_rows(self.fields.board_kind())
                lab = self.fields.labels()
                self.form.setRowVisible(self.third_lbl, rows["third"] is not None)
                self.third_lbl.setText(lab["third"])
                self.form.setRowVisible(self.carrier_lbl, rows["carrier"] is not None)
                self.carrier_lbl.setText(lab["carrier"])
                self.form.setRowVisible(self.layer_lbl, rows["layer"])
            except RuntimeError:
                pass
