"""
settings_dialog.py - editor for the global defaults (settings.json),
see settings.py.

On save all cabinet/drawer objects in the active document are synced with
the new values automatically - except fields overridden on the object
(see settings.sync_document).
"""

import json
import os

try:
    from PySide2 import QtWidgets, QtCore
except ImportError:
    from PySide6 import QtWidgets, QtCore

import FreeCAD
import FreeCADGui
import settings as ES
import connectors
import connector_catalog
import choices
import part_material
import material_page
from material_page import Custom as _Custom

# factory settings: target of ↺ (V4) = the shipped defaults
# (default_settings.json, D395). Connectors per type/size: catalog.
def factory(path):
    """Factory value of a path or None."""
    node = ES.standard()
    for part in path.split("."):
        if not isinstance(node, dict) or part not in node:
            return None
        node = node[part]
    return node


def _such_norm(text):
    """For the search: lower case, without umlauts, "Shelves" is found with "boden"."""
    t = str(text).lower()
    for a, b in (("ä", "a"), ("ö", "o"), ("ü", "u"), ("ß", "ss")):
        t = t.replace(a, b)
    return t


# wheel only after a click, cursor never behind the unit (widgets.py)
from widgets import MmSpinBox as _SpinBox, MmDoubleSpinBox as _DoubleSpinBox  # noqa: E402
import i18n

_tr = i18n.translator("settings_dialog")

class _Choice(QtCore.QObject):
    """Radio buttons that together are ONE field (default size of a connector
    type, value = key of the chosen button)."""

    def __init__(self, parent):
        super().__init__(parent)
        self._group = QtWidgets.QButtonGroup(parent)
        self.buttons = {}

    def extra(self, key, button):
        self._group.addButton(button)
        self.buttons[key] = button

    def value(self):
        for s, k in self.buttons.items():
            if k.isChecked():
                return s
        return None

    def set_(self, key):
        k = self.buttons.get(key)
        if k is not None:
            k.setChecked(True)


class _FileField(QtWidgets.QLineEdit):
    """A file path (cutting.stock.file, K7): text plus a "…" picker. Picking a
    new file that does not exist yet offers to copy the current stock there."""

    def __init__(self, parent=None):
        super().__init__(parent)
        import stock
        self.setPlaceholderText(stock.default_path())
        act = self.addAction(self.style().standardIcon(QtWidgets.QStyle.SP_DirOpenIcon),
                             QtWidgets.QLineEdit.TrailingPosition)
        act.setToolTip(_tr("Choose the file …"))
        act.triggered.connect(self.choose)

    def choose(self):
        import shutil
        import stock
        now = self.text().strip() or stock.default_path()
        path, _f = QtWidgets.QFileDialog.getSaveFileName(
            self, _tr("Stock file"), now, _tr("Stock (*.json)"),
            options=QtWidgets.QFileDialog.DontConfirmOverwrite)
        if not path:
            return
        if not path.lower().endswith(".json"):
            path += ".json"
        old = stock.path()
        if not os.path.exists(path) and os.path.exists(old) and os.path.abspath(old) != os.path.abspath(path):
            answer = QtWidgets.QMessageBox.question(
                self, _tr("Stock file"),
                _tr("There is no stock in the new file yet. Copy the current stock ({0}) there?").format(old))
            if answer == QtWidgets.QMessageBox.Yes:
                os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
                shutil.copyfile(old, path)
        self.setText(path)
        self.editingFinished.emit()


class _ListField(QtWidgets.QWidget):
    """A list of names (e.g. material kinds), one row per name, with + (new
    entry, type the name) and - (remove the chosen one). No comma text (user
    2026-11-12). fixed: entries that are always there and can't be changed
    (material kind "solid_wood", user 2026-11-15: never counts as a board)."""
    changed = QtCore.Signal()

    def __init__(self, parent=None, fixed=(), fixed_tip="", names=None):
        super().__init__(parent)
        self.fixed = [str(f) for f in fixed]
        self.names = names or (lambda k: k)
        self._fixed_tip = fixed_tip
        hb = QtWidgets.QHBoxLayout(self)
        hb.setContentsMargins(0, 0, 0, 0)
        self.list_ = QtWidgets.QListWidget()
        self.list_.setObjectName("list")
        self.list_.setMaximumHeight(110)
        self.list_.setMinimumWidth(180)
        hb.addWidget(self.list_)
        buttons = QtWidgets.QVBoxLayout()
        self.plus = QtWidgets.QToolButton()
        self.plus.setText("+")
        self.plus.setObjectName("list_plus")
        self.plus.setToolTip(_tr("Add entry"))
        self.minus = QtWidgets.QToolButton()
        self.minus.setText("−")
        self.minus.setObjectName("list_minus")
        self.minus.setToolTip(_tr("Remove the selected entry"))
        buttons.addWidget(self.plus)
        buttons.addWidget(self.minus)
        buttons.addStretch(1)
        hb.addLayout(buttons)
        hb.addStretch(1)
        self.plus.clicked.connect(self._extra)
        self.minus.clicked.connect(self._away)
        self.list_.itemChanged.connect(lambda *_: self.changed.emit())

    def _entry(self, key):
        # shows the name, keeps the stored key (built-in kind ids, D2 a);
        # renaming an entry makes the typed text its key
        it = QtWidgets.QListWidgetItem(self.names(key))
        it.setData(QtCore.Qt.UserRole, key)
        if key in self.fixed:
            it.setToolTip(self._fixed_tip)
        else:
            it.setFlags(it.flags() | QtCore.Qt.ItemIsEditable)
        self.list_.addItem(it)
        return it

    def _extra(self):
        it = self._entry(_tr("New"))
        self.list_.setCurrentItem(it)
        self.list_.editItem(it)
        self.changed.emit()

    def _away(self):
        row = self.list_.currentRow()
        if row >= 0 and self._key(self.list_.item(row)) not in self.fixed:
            self.list_.takeItem(row)
            self.changed.emit()

    def _key(self, it):
        key = it.data(QtCore.Qt.UserRole)
        text = it.text().strip()
        return key if key and self.names(key) == text else text

    def value(self):
        out = []
        for i in range(self.list_.count()):
            t = self._key(self.list_.item(i))
            if t and t not in out:
                out.append(t)
        return out

    def set_(self, values):
        self.list_.blockSignals(True)
        self.list_.clear()
        values = [str(t) for t in (values if isinstance(values, list) else [])]
        for t in values + [f for f in self.fixed if f not in values]:
            self._entry(t)
        self.list_.blockSignals(False)


class _BoardField(QtWidgets.QWidget):
    """Board format per material kind (cutting plan, D228): at the top
    "Standard", below one row with length, width and the sheet's Maserung
    (M4) per kind from "Plattenarten". Value: {"": [L, B], kind: [L, B(,
    grain)]} - a kind is only in it if it differs from the default (so the
    factory value stays the same)."""
    changed = QtCore.Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.grid = QtWidgets.QGridLayout(self)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setHorizontalSpacing(8)
        self.rows = {}            # kind -> (label, spin_l, spin_b, grain or None)
        self._kinds = []
        self._values = {"": [2800.0, 2070.0]}
        self._build()

    def _spin(self, value):
        w = _DoubleSpinBox()
        w.setDecimals(0)
        w.setRange(100.0, 6000.0)
        w.setSuffix(" mm")
        w.setMaximumWidth(110)
        w.setValue(float(value))
        w.valueChanged.connect(self._spin_changed)
        return w

    def _build(self):
        while self.grid.count():
            it = self.grid.takeAt(0)
            if it.widget():
                # hide at once: deleteLater alone left the old table painted
                # under the new one for a while (user 2026-12-07)
                it.widget().hide()
                it.widget().deleteLater()
        self.rows = {}
        std = self._values.get("", [2800.0, 2070.0])
        head = [QtWidgets.QLabel(""), QtWidgets.QLabel(_tr("Length")),
                QtWidgets.QLabel(_tr("Width")), QtWidgets.QLabel(_tr("Grain of the sheet"))]
        for c, k in enumerate(head):
            k.setStyleSheet("color: #666;")
            self.grid.addWidget(k, 0, c)
        for r, kind in enumerate([""] + self._kinds, start=1):
            w = self._values.get(kind, std)
            lbl = QtWidgets.QLabel(_tr("Default") if kind == "" else part_material.kind_name(kind))
            sl, sb = self._spin(w[0]), self._spin(w[1])
            sl.setObjectName("board_l_" + (kind or "standard"))
            sb.setObjectName("board_b_" + (kind or "standard"))
            self.grid.addWidget(lbl, r, 0)
            self.grid.addWidget(sl, r, 1)
            self.grid.addWidget(sb, r, 2)
            gr = None
            if kind:
                # Maserung of a raw sheet of this kind (M4): none / along /
                # across its length; a decor decides over it
                gr = QtWidgets.QComboBox()
                gr.setObjectName("board_grain_" + kind)
                for value, text in (("none", _tr("No grain")), ("along", _tr("Along")),
                                    ("across", _tr("Across"))):
                    gr.addItem(text, value)
                now = w[2] if len(w) > 2 else part_material.kind_grain(kind)
                gr.setCurrentIndex(max(0, gr.findData(now)))
                gr.currentIndexChanged.connect(self._spin_changed)
                self.grid.addWidget(gr, r, 3)
            self.rows[kind] = (lbl, sl, sb, gr)
        self.grid.setColumnStretch(4, 1)

    def _spin_changed(self, *_):
        self._values = self._read()
        self.changed.emit()

    def _read(self):
        out = {}
        std = None
        for kind, (_l, sl, sb, gr) in self.rows.items():
            w = [float(sl.value()), float(sb.value())]
            if kind == "":
                std = w
                out[""] = w
                continue
            g = gr.currentData() if gr is not None else None
            if g and g != part_material.kind_grain(kind):
                out[kind] = w + [g]
            elif std is None or w != std:
                out[kind] = w
        return out

    def kinds_set(self, kinds):
        self._values = self._read() if self.rows else self._values
        self._kinds = [a for a in kinds if a]
        self._build()

    def value(self):
        return self._read()

    def set_(self, values):
        if isinstance(values, dict) and values:
            self._values = {str(k): [float(v[0]), float(v[1])] + ([v[2]] if len(v) > 2 else [])
                           for k, v in values.items()
                           if isinstance(v, (list, tuple)) and len(v) in (2, 3)}
            self._values.setdefault("", [2800.0, 2070.0])
        self._build()


# ── Pages (round V, user 2026-11-11) ────────────────────────────────────────
# A fixed page list on the left, one page on the right. Each page: (key,
# title, note, [(group title or None, [fields])]).
# Field: (path, label, type, [extra]). Paths = keys in settings.json.
# Type: "length" (mm) | "length_signed" | "enum" | "bool" | "text" (free
# text, e.g. material names) | "file" (a path, text with a picker).

_CONNECTOR_TABLE = "connector_table"   # placeholder instead of a field list
_MATERIAL_TABLE = "material_table"     # the Material page (material_page.py)
_CATALOGS = "catalogs"                  # placeholder: button to the catalog window
_TABLES = (_CONNECTOR_TABLE, _MATERIAL_TABLE, _CATALOGS)


def _grip_bits():
    import grips
    return grips.BitChoices()

def _kind_fields(kind):
    """The rows of one cabinet kind on the "Cabinet kinds" page."""
    p = f"cabinet_kinds.{kind}."
    return [
        [(p + "width", _tr("Width"), "length"), (p + "height", _tr("Height"), "length"),
         (p + "depth", _tr("Depth"), "length")],
        (p + "top_kind", _tr("Top panel"), "enum", choices.PANEL_KIND),
    ] + ([
        # one width for every rail (front and back, top and bottom) of every
        # new cabinet; only the base cabinet starts with rails (D87 a)
        (p + "rail_width", _tr("Rail width"), "length"),
    ] if kind == "base" else []) + [
        [(p + "visible_edges.bottom", _tr("Edge band on the visible edges at the bottom"), "bool"),
         (p + "visible_edges.top", _tr("at the top"), "bool")],
    ]


_SIDES = [
    ("cabinet", _tr("Cabinet"), _tr("Default for new cabinets."), [
        (_tr("Boards"), [
            ("material.cabinet_thickness", _tr("Board thickness"), "length"),
            ("material.lipping_thickness", _tr("Lipping front"), "length"),
        ]),
        # which edges of the cabinet parts are banded: construction, here (M7);
        # kind and thickness on the Material page (without "material": below)
        (_tr("Edge band"), [
            [("edge_band.back.active", _tr("Back"), "bool"),
             ("edge_band.top.active", _tr("Top (outer corners)"), "bool"),
             ("edge_band.bottom.active", _tr("Bottom (outer corners)"), "bool")],
            ("edge_band.back.thickness", _tr("Edge thickness"), "length_multi",
             ["edge_band.top.thickness", "edge_band.bottom.thickness"]),
        ]),
        # inset/rebate depth not here: model.rule_back_panel derives them from the
        # construction. The back cut is the same value in every branch.
        (_tr("Back panel"), [
            ("back_panel.construction", _tr("Construction"), "enum",
             choices.BACK_PANEL),
            ("material.back_panel_thickness", _tr("Thickness"), "length"),
            ("back_panel.cut_back", _tr("Cut back all round"), "length"),
            ("back_panel.rebate_top", _tr("Groove/rebate top panel"), "bool"),
            ("back_panel.rebate_bottom", _tr("Groove/rebate bottom panel"), "bool"),
            ("back_panel.rebate_left", _tr("Groove/rebate left side"), "bool"),
            ("back_panel.rebate_right", _tr("Groove/rebate right side"), "bool"),
        ]),
        (_tr("Outer sides"), [
            ("cover_panels.strip_thickness", _tr("Thickness"), "length"),
        ]),
    ]),
    # Cabinet kinds (D73 a-D75 a, D77 a, user 2026-12-04/05): what a base, tall
    # and wall cabinet start with (cabinet_kinds.py), with the kitchen heights
    # (point 4, D562) they follow. Everything else on the other pages holds
    # for every kind.
    ("cabinet_kinds", _tr("Cabinet kinds"),
     _tr("Start values of a new base, tall and wall cabinet. Everything else holds for every kind."), [
        (None, [
            ("kitchen.follows", _tr("New cabinets follow the kitchen"), "bool"),
        ]),
        (_tr("Base cabinet"), _kind_fields("base") + [
            ("kitchen.worktop_height", _tr("Worktop height"), "length"),
        ]),
        (_tr("Tall cabinet"), _kind_fields("tall") + [
            ("kitchen.top_edge", _tr("Top edge of tall cabinets"), "length"),
        ]),
        # default in the attach dialog of "Neuer Korpus" (commands.py
        # _ask_attach), still changeable there
        (_tr("Wall cabinet"), _kind_fields("wall") + [
            ("kitchen.hang_distance", _tr("Distance above the worktop"), "length"),
            ("kitchen.hang_mode", _tr("Follows"), "enum", choices.KITCHEN_WALL_MODE),
        ]),
    ]),
    ("fronts", _tr("Fronts"), _tr("Default for new doors."), [
        (None, [
            ("doors.position", _tr("Door position"), "enum", choices.DOOR_POSITION),
            ("doors.thickness", _tr("Door thickness"), "length"),
            ("doors.gap", _tr("Gap all round"), "length"),
            ("doors.setback", _tr("Projection in front of the cabinet"), "length"),
            ("doors.setback_inset", _tr("Setback inset"), "length"),
            ("doors.lipping", _tr("Lipping of the door"), "length"),
            ("doors.mounting_plate", _tr("Mounting plate"), "enum", choices.MOUNTING_PLATE),
        ]),
        (_tr("Overlay on partitions"), [
            ("doors.half_overlay", _tr("Both sides door"), "length"),
            ("doors.full_overlay", _tr("Neighbour open"), "length"),
        ]),
    ]),
    ("drawers", _tr("Drawers"), _tr("Default for new drawers (Actro)."), [
        (_tr("Box"), [
            ("drawer_boxes.system", "System", "enum",
             choices.DRAWER_SYSTEM),
            ("drawer_boxes.wall_thickness", _tr("Wall thickness"), "length"),
            ("drawer_boxes.bottom_thickness", _tr("Bottom thickness"), "length"),
            ("drawer_boxes.bottom_height_built_in", _tr("Groove bottom edge (built-in)"), "length"),
            ("drawer_boxes.bottom_height_inner", _tr("Groove bottom edge (inner)"), "length"),
            ("drawer_boxes.groove_depth", _tr("Groove depth"), "length"),
            ("drawer_boxes.finger_pitch", _tr("Finger pitch"), "length"),
            ("drawer_boxes.first_finger", _tr("First finger"), "length"),
            ("drawer_boxes.box_height_max", _tr("Box at most (built-in, auto)"), "length"),
        ]),
        (_tr("Distances"), [
            ("drawer_boxes.distance_bottom", _tr("Lowest drawer (inner)"), "length"),
            ("drawer_boxes.distance_bottom_box", _tr("Gap runner (built-in)"), "length"),
            ("drawer_boxes.joint_gap", _tr("Joint between drawers"), "length"),
        ]),
        (_tr("Spacer (door with inner runner)"), [
            [("spacer.thickness", _tr("Thickness"), "length"),
             ("spacer.height", _tr("Height"), "length")],
            ("spacer.depth", _tr("Depth (0 = full depth)"), "length"),
            ("spacer.z_offset", _tr("Start from the bottom edge of the box"), "length_signed"),
        ]),
    ]),
    ("shelves", _tr("Shelves"), _tr("Distances for loose shelves, shelves, divider boards and partitions."), [
        (_tr("Loose shelf"), [
            ("interior.eb_offset_front", _tr("Gap front"), "length"),
        ]),
        (_tr("Shelf"), [
            [("interior.shelf_setback_front", _tr("Setback front"), "length"),
             ("interior.shelf_setback_back", "back", "length")],
        ]),
        # fixed shelf/partition from the finished cabinet front edge (D205, user
        # 2026-11-14); a board can set it itself
        (_tr("Divider board and partition"), [
            [("interior.divider_setback_front", _tr("Setback front"), "length"),
             ("interior.divider_setback_back", "back", "length")],
        ]),
        # start value; each cabinet can switch it at the fields (user 2026-12-14, 1c)
        (_tr("Dimensions"), [
            ("interior.measure_reference", _tr("Enter dimensions as"), "enum", choices.MEASURE_REF),
        ]),
    ]),
    # count/distances per type (connectors.types.<type>) come as a table in V3,
    # until then only in settings.json.
    ("connectors", _tr("Connectors"), _tr("Default per kind of joint."), [
        (None, [
            ("connectors.default_type_cabinet", _tr("Corners, partitions and divider boards"),
             "enum", choices.CONNECTOR_TYPE),
            # shelves: always shelf supports, no choice (D421)
        ]),
        # one row per type (D53/D125): writes connectors.types.<type>.<field>, the
        # same keys connectors._catalog_type reads
        (_tr("Per type"), _CONNECTOR_TABLE),
    ]),
    # edge band per named edge (edge_band.py): start value for new
    # dividers/shelves. active technically hangs on thickness > 0. top/bottom
    # are the canonical keys, left/right for lying boards. Front is the
    # Material (user 2026-12-22, plan zuschnitt-r3.md M1-M9): one row per
    # part type with decor, carrier, thickness, grain and edge band
    # (material_page.py); the page key stays "edges"
    ("edges", _tr("Material"), _tr("Decor, carrier, thickness, grain and edge band per part type."), [
        (None, _MATERIAL_TABLE),
        # makers' and dealers' lists (plan material-katalog.md C4, user 2026-12-22)
        (_tr("Catalogs"), _CATALOGS),
    ]),
    ("plinth", _tr("Plinth"), _tr("Default for new cabinets."), [
        (None, [
            ("plinth.type", _tr("Plinth kind"), "enum", choices.PLINTH_KIND),
        ]),
        (_tr("Plinth panel"), [
            [("plinth.height", _tr("Height"), "length"),
             ("plinth.setback", _tr("Offset from the front"), "length_signed")],
        ]),
        (_tr("Plastic feet"), [
            [("plinth.foot_height", _tr("Height"), "length"),
             ("plinth.foot_diameter", _tr("Diameter"), "length")],
        ]),
    ]),
    ("fillers", _tr("Fillers"), _tr("Default for new fillers."), [
        (None, [
            ("fillers.width", _tr("Visible width"), "length"),
            ("fillers.strip_thickness", _tr("Thickness"), "length"),
            ("fillers.overlap", _tr("Overlap front filler"), "length"),
        ]),
    ]),
    # cut list (step 3, D217, user 2026-11-14): pre-cut for the panel saw,
    # allowance on all four edges
    ("cutting", _tr("Cut list"), _tr("Cut list and panel saw."), [
        (None, [
            ("cutting.allowance", _tr("Allowance per edge (pre-cut)"), "length"),
        ]),
        # cutting plan (step 4, D228, user 2026-11-15)
        (_tr("Cutting plan"), [
            ("cutting.saw_blade", _tr("Saw blade (cut width)"), "length"),
            ("cutting.trim", _tr("Trimming per board edge"), "length"),
            ("cutting.boards", _tr("Board size"), "boards"),
        ]),
        # leftovers in stock (user 2026-12-21, plan zuschnitt-r3.md): off by default
        (_tr("Stock"), [
            ("cutting.stock.on", _tr("Keep leftovers in stock and use them first"), "bool"),
            [("cutting.stock.min_length", _tr("A leftover from length"), "length"),
             ("cutting.stock.min_width", _tr("and width"), "length")],
            # K1-K7 (user 2026-12-22): edge band in meters, its own switch
            # for those who only keep boards; the file may be in a cloud folder
            ("cutting.stock.edges", _tr("Keep edge band in stock (meters)"), "bool"),
            ("cutting.stock.edge_extra", _tr("Edge band extra at each end"), "length"),
            ("cutting.stock.file", _tr("Stock file (empty: in the FreeCAD folder)"), "file"),
        ]),
        # worktops and solid wood table tops (worktop_make.py, user 2026-12-22)
        (_tr("Worktops and solid wood"), [
            ("worktop.make", _tr("Worktop made as"), "enum", choices.WORKTOP_MAKE),
            ("worktop.end_allowance", _tr("Bought worktop: allowance at each end"), "length"),
            [("solid_wood.allowance_length", _tr("Glued up: raw allowance length"), "length"),
             ("solid_wood.allowance_width", _tr("width"), "length"),
             ("solid_wood.allowance_thickness", _tr("thickness"), "length")],
            [("solid_wood.strip_width", _tr("Strip width"), "length"),
             ("solid_wood.strip_loss", _tr("loss per strip"), "length"),
             ("solid_wood.waste_percent", _tr("rough lumber waste"), "percent")],
        ]),
    ]),
    # grips (plan rahmentuer-griffe.md G12, user 2026-12-20); the bit list
    # itself is edited in the settings file for now (G10)
    ("grips", _tr("Grips"), _tr("Grips on doors and drawer fronts. Bits: in the settings file under grips.bits."), [
        (None, [
            ("grips.bit", _tr("Bit"), "enum", _grip_bits()),
            [("grips.length", _tr("Length at the edge"), "length"),
             ("grips.reach", _tr("Depth from the edge"), "length")],
            [("grips.lead", _tr("Lead-in / lead-out"), "enum", choices.GRIP_LEAD),
             ("grips.s_radius", _tr("S-curve radius"), "length")],
        ]),
        (_tr("Round grip"), [
            [("grips.round_diameter", _tr("Opening diameter"), "length"),
             ("grips.edge_distance", _tr("Middle from the edges"), "length")],
            ("grips.tall_height", _tr("Tall cabinet: middle above the floor"), "length"),
        ]),
        (_tr("Solid insert"), [
            ("grips.insert_extra", _tr("Extra beyond the bit"), "length"),
        ]),
    ]),
    ("display", _tr("Display"), _tr("How the model is shown in 3D."), [
        (None, [
            ("display.drawer_finger_joints", _tr("Show finger joints (slower)"), "bool"),
            ("display.fronts_transparent", _tr("Fronts see-through (new cabinets)"), "bool"),
        ]),
    ]),
]


# switches per release (feature_switches.py, D334 b): whole pages or single
# fields disappear while their feature is off. Only what is visible is
# saved, the values in the file stay.
_SIDE_SWITCH = {"fillers": "fillers", "connectors": "connectors", "grips": "grips", "edges": "material"}


def _field_switch(path):
    """Switch without which a field is not shown (or None); "!material":
    shown only while "material" is off (then the Material page with these
    thicknesses is not there, M1)."""
    import material_page
    if (path in material_page.THICKNESS_PATHS or path == "edge_band.back.thickness"
            or path in [p_ for _s, _l, ps in material_page.ROWS[0]["edges"]
                        for k_, p_ in ps.items() if k_ in ("active", "thickness")]):
        return "!material"
    if path.startswith("materials.") or "grain" in path:
        return "material"
    if path == "edge_band.kinds" or (path.startswith("edge_band.")
                                      and path.endswith((".art", ".dekor"))):
        return "material"
    if path in ("cutting.saw_blade", "cutting.trim", "cutting.boards"):
        return "cutting_plan"
    if path.startswith("cutting.stock."):
        return "stock"
    if path.startswith(("worktop.make", "worktop.end_allowance", "solid_wood.")):
        return "catalog"
    return None


def visible_sides(at=None):
    """_PAGES without switched-off pages, groups and fields.
    at(key) -> bool, default feature_switches.at."""
    if at is None:
        import feature_switches
        at = feature_switches.at

    def show(field):
        k = _field_switch(field[0])
        if k and k.startswith("!"):
            return not at(k[1:])
        if k == "stock":            # stock lives in the cutting plan
            return at("stock") and at("cutting_plan")
        return k is None or at(k)

    sides = []
    for key, title, note, groups in _SIDES:
        if key in _SIDE_SWITCH and not at(_SIDE_SWITCH[key]):
            continue
        new = []
        for gtitle, fields in groups:
            if fields == _CATALOGS:
                if at("catalog") and at("material"):
                    new.append((gtitle, fields))
                continue
            if fields in _TABLES:
                new.append((gtitle, fields))
                continue
            rest = []
            for entry in fields:
                if isinstance(entry, list):
                    part = [f for f in entry if show(f)]
                    if part:
                        rest.append(part if len(part) > 1 else part[0])
                elif show(entry):
                    rest.append(entry)
            if rest:
                new.append((gtitle, rest))
        if not new:
            continue
        sides.append((key, title, note, new))
    return sides


def all_fields():
    """All fields of all pages: [(page_key, field)]."""
    return [(key, field)
            for key, _t, _h, groups in _SIDES
            for _g, fields in groups if fields not in _TABLES
            for entry in fields
            for field in (entry if isinstance(entry, list) else [entry])]


def connector_path(typ, field, size=None):
    """Path of a connector value: per size, for types without sizes directly on
    the type (see connectors._catalog_type)."""
    if size is None:
        return f"connectors.types.{typ}.{field}"
    return f"connectors.types.{typ}.sizes.{size}.{field}"


class SettingsDialog(QtWidgets.QDialog):

    def __init__(self, parent=None, note_text=None):
        super().__init__(parent or FreeCADGui.getMainWindow())
        import wheel
        wheel.mark(self)
        self.setWindowTitle(_tr("Settings"))
        # wide enough for the connector table (user 2026-11-11), but never wider
        # than the screen
        width, height = 1300, 680      # Material table (user 2026-12-23)
        image = QtWidgets.QApplication.primaryScreen()
        if image is not None:
            free = image.availableGeometry()
            width = min(width, free.width() - 40)
            height = min(height, free.height() - 60)
        self.resize(width, height)
        self._fields = {}       # path -> widget
        self._side_from = {}    # path -> page_key
        self._sides_index = {}  # page_key -> index
        self._default = {}      # path -> catalog value (connectors per size)
        self._height_pairs = []  # (mode_combo, value_spin) of the connector table
        self._reset = {}        # path -> ↺ button
        self._reset_rows = []  # (↺ button, [paths]) of the connector table
        self._such_index = []   # (page_key, normalised text, QLabel or None, type)
        # choice "Art" per list: material (materials.kinds) and edge
        # (edge_band.kinds), follows its list
        self._kind_fields = {"materials.kinds": [], "edge_band.kinds": []}
        self._build_ui(note_text)
        self._prefill()
        for mode, value in self._height_pairs:
            value.setEnabled(mode.currentData() != "centred")
        for path in self._fields:
            self._change_connect(path)
        self._reset_state()

    def _field_widget(self, entry):
        typ = entry[2]
        if typ == "enum":
            w = QtWidgets.QComboBox()
            if isinstance(entry[3], dict):
                for label, value in choices.items(entry[3]):
                    w.addItem(label, value)
            else:
                w.addItems(entry[3])
        elif typ == "material_kind":
            # plain choice from "Materialarten" (D179, no free text)
            import part_material
            w = QtWidgets.QComboBox()
            # like the cabinet / like the fronts (D107 a, D109 b)
            w._follow = ([part_material.LIKE_CABINET, part_material.LIKE_FRONTS]
                         if entry[0].split(".")[1] in part_material.FOLLOWS else [])
            for k in [""] + w._follow + part_material.kinds(ES.get):
                w.addItem(part_material.kind_name(k), k)
            self._kind_fields["materials.kinds"].append(w)
        elif typ == "edge_kind":
            # plain choice from "Kantenarten" (D186)
            import edge_band
            w = QtWidgets.QComboBox()
            for k in [""] + edge_band.kinds(ES.get):
                w.addItem(edge_band.kind_name(k), k)
            self._kind_fields["edge_band.kinds"].append(w)
        elif typ == "boards":
            import part_material
            w = _BoardField()
            w.kinds_set(part_material.kinds(ES.get))
        elif typ == "list":
            if entry[0] == "materials.kinds":
                import part_material
                w = _ListField(fixed=["solid_wood"], names=part_material.kind_name,
                               fixed_tip=_tr("Solid wood does not come from boards: its own section in the cut "
                                             "list, not in the cutting plan. Wood species (oak, beech) as "
                                             "decor."
                                                ))
            elif entry[0] == "edge_band.kinds":
                import edge_band
                w = _ListField(names=edge_band.kind_name)
            else:
                w = _ListField()
            w.changed.connect(self._kinds_new)
        elif typ == "bool":
            w = QtWidgets.QCheckBox()
        elif typ == "text":
            w = QtWidgets.QLineEdit()
        elif typ == "file":
            w = _FileField(self)
        elif typ == "percent":
            w = _DoubleSpinBox()
            w.setDecimals(0)
            w.setSuffix(" %")
            w.setRange(0.0, 300.0)
            w.setMaximumWidth(130)
        else:  # "length" / "length_signed"
            w = _DoubleSpinBox()
            w.setDecimals(2)
            w.setSuffix(" mm")
            if typ == "length_signed":
                w.setRange(-2000.0, 2000.0)
            else:
                w.setRange(0.0, 5000.0)
            w.setMaximumWidth(130)
        if typ == "text":
            w.setMinimumWidth(220)
        if typ in ("enum", "material_kind", "edge_kind"):
            # as wide as the longest choice, not the whole page (user
            # 2026-12-23: huge dropdowns with short texts)
            w.setMinimumWidth(120)
            w.setSizeAdjustPolicy(QtWidgets.QComboBox.AdjustToContents)
            w.setSizePolicy(QtWidgets.QSizePolicy.Maximum, QtWidgets.QSizePolicy.Fixed)
        if typ == "file":
            w.setMinimumWidth(420)
        if entry[0].startswith("edge_band.") and entry[0].endswith(".decor"):
            w.setPlaceholderText(_tr("like the board"))
        w.setObjectName("field_" + entry[0])
        if entry[0].startswith(("materials.", "edge_band.")) and entry[0].endswith(".decor"):
            # suggestions from decors already used (D184), free text stays
            import part_material
            listen = [getattr(o, "BuildList", "") for d in FreeCAD.listDocuments().values()
                      for o in d.Objects if getattr(o, "BuildList", "")]
            more = [ES.get(f"materials.{k}.decor", "") for k in
                       ("cabinet", "back_panels", "fronts", "fillers",
                        "drawers", "drawer_bottom")]
            more += [ES.get(f"edge_band.{k}.decor", "") for k in
                        ("front", "back", "top", "bottom", "fronts")]
            c = QtWidgets.QCompleter(part_material.decors(listen, more, catalogs=True), w)
            c.setCaseSensitivity(QtCore.Qt.CaseInsensitive)
            c.setFilterMode(QtCore.Qt.MatchContains)
            w.setCompleter(c)
        return w

    def _side_build(self, key, title, note, groups):
        content = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(content)
        head = QtWidgets.QLabel(_tr(title))
        f = head.font()
        f.setPointSizeF(f.pointSizeF() * 1.3)
        f.setBold(True)
        head.setFont(f)
        lay.addWidget(head)
        hw = QtWidgets.QLabel(_tr(note))
        hw.setWordWrap(True)
        hw.setStyleSheet("color: #666;")
        lay.addWidget(hw)
        lay.addSpacing(6)
        watcher = None
        if key == "cabinet_kinds":
            # live sketch of the three kinds (D78 a): follows the inputs,
            # hovering a field highlights its dimension
            import kinds_sketch
            self._sketch = kinds_sketch.KindsSketch(self._current)
            watcher = kinds_sketch.Watcher(self._sketch, self)
            lay.addWidget(self._sketch)
            lay.addSpacing(6)

        # one shared grid per page, so all fields stand in one column (also across
        # groups)
        grid = QtWidgets.QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.setColumnStretch(3, 1)
        self._such_index.append((key, _such_norm(_tr(title)), None, None))
        row = 0
        for gtitle, fields in groups:
            if gtitle:
                gl = QtWidgets.QLabel(_tr(gtitle))
                gf = gl.font()
                gf.setBold(True)
                gl.setFont(gf)
                self._such_index.append((key, _such_norm(gl.text()), gl, None))
                if row:
                    grid.setRowMinimumHeight(row, 10)
                    row += 1
                grid.addWidget(gl, row, 0, 1, 3)
                row += 1
            if fields == _CONNECTOR_TABLE:
                grid.addWidget(self._connector_table(key), row, 0, 1, 3)
                row += 1
                continue
            if fields == _MATERIAL_TABLE:
                grid.addWidget(self._material_table(key), row, 0, 1, 4)
                row += 1
                continue
            if fields == _CATALOGS:
                grid.addWidget(self._catalogs_row(), row, 0, 1, 3)
                row += 1
                continue
            for entry in fields:
                # a list = fields that belong together, in ONE row (user 2026-11-12); the
                # row's label = first field, the others with their short label in front
                parts = entry if isinstance(entry, list) else [entry]
                lbl = QtWidgets.QLabel(_tr(parts[0][1]))
                if len(parts) == 1:
                    field = self._field_widget(parts[0])
                    widgets = [field]
                else:
                    field = QtWidgets.QWidget()
                    hb = QtWidgets.QHBoxLayout(field)
                    hb.setContentsMargins(0, 0, 0, 0)
                    hb.setSpacing(6)
                    widgets = []
                    for i, e in enumerate(parts):
                        w = self._field_widget(e)
                        if e[2] in ("text", "material_kind", "edge_kind", "enum"):
                            w.setMinimumWidth(130)
                        if i:
                            next_to = QtWidgets.QLabel(_tr(e[1]))
                            next_to.setBuddy(w)
                            hb.addWidget(next_to)
                            self._such_index.append((key, _such_norm(next_to.text()), next_to, None))
                        hb.addWidget(w)
                        widgets.append(w)
                    hb.addStretch(1)
                lbl.setBuddy(widgets[0])
                grid.addWidget(lbl, row, 0)
                grid.addWidget(field, row, 1)
                self._such_index.append((key, _such_norm(lbl.text()), lbl, None))
                paths = [e[0] for e in parts if factory(e[0]) is not None]
                if paths:
                    button = self._reset_button(paths)
                    for pf in paths:
                        self._reset[pf] = button
                    grid.addWidget(button, row, 2)
                for e, w in zip(parts, widgets):
                    for pf in [e[0]] + (list(e[3]) if e[2] == "length_multi" else []):
                        # one field for several paths (the cabinet's edge thickness)
                        self._fields[pf] = w
                        self._side_from[pf] = key
                    if watcher is not None:
                        watcher.watch(w, e[0])
                if watcher is not None:
                    watcher.watch(lbl, parts[0][0])

                row += 1
        lay.addLayout(grid)
        lay.addStretch()

        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QtWidgets.QFrame.NoFrame)
        scroll.setWidget(content)
        scroll.setObjectName("side_" + key)
        return scroll

    def _catalogs_row(self):
        """Which catalogs are shown, and a button to the catalog window (it
        saves on its own, like the stock)."""
        import catalog
        box = QtWidgets.QWidget()
        hb = QtWidgets.QHBoxLayout(box)
        hb.setContentsMargins(0, 0, 0, 0)
        lbl = QtWidgets.QLabel("")
        lbl.setObjectName("catalogs_shown")
        lbl.setWordWrap(True)

        def show():
            names = [c["name"] for c in catalog.shown()]
            lbl.setText(_tr("Shown: {0}").format(", ".join(names)) if names else _tr("No catalog shown."))
        show()
        btn = QtWidgets.QPushButton(_tr("Catalogs …"))
        btn.setObjectName("catalogs_open")

        def open_():
            import catalog_dialog
            catalog_dialog.CatalogDialog(self).exec_()
            show()
        btn.clicked.connect(open_)
        hb.addWidget(lbl, 1)
        hb.addWidget(btn)
        return box

    def _connector_table(self, key):
        """At the top the type, below one row per size of this type (user
        2026-11-11: "make a dropdown for eg. domino and then show all domino"):
        default choice, count, distance front/back, height in the board. Every
        size has its own values (connectors.types.<type>.sizes.<size>.<field>),
        types without sizes directly under connectors.types.<type>. Filled with
        connectors._catalog_type. Where the system sets the height (Minifix,
        Cabineo, VHS, shelf supports) there is no height field."""
        box = QtWidgets.QWidget()
        box.setObjectName("connector_table")
        vb = QtWidgets.QVBoxLayout(box)
        vb.setContentsMargins(0, 0, 0, 0)
        row_typ = QtWidgets.QHBoxLayout()
        row_typ.addWidget(QtWidgets.QLabel(_tr("Type")))
        self._verb_typ = QtWidgets.QComboBox()
        self._verb_typ.setObjectName("connector_typ_choice")
        self._verb_typ.addItems([connector_catalog.label(t) for t in connector_catalog.TYPES_LIST])
        row_typ.addWidget(self._verb_typ)
        row_typ.addStretch(1)
        vb.addLayout(row_typ)
        self._verb_stack = QtWidgets.QStackedWidget()
        vb.addWidget(self._verb_stack)
        self._verb_typ.currentIndexChanged.connect(self._verb_stack.setCurrentIndex)

        def remember(path, w, default):
            if isinstance(w, QtWidgets.QWidget):
                w.setObjectName("field_" + path)
            self._fields[path] = w
            self._side_from[path] = key
            self._default[path] = default

        def mm_spin():
            w = _DoubleSpinBox()
            w.setDecimals(1)
            w.setRange(0.0, 2000.0)
            w.setSuffix(" mm")
            w.setMinimumWidth(90)
            return w

        for typ in connector_catalog.TYPES_LIST:
            tab = QtWidgets.QWidget()
            g = QtWidgets.QGridLayout(tab)
            g.setContentsMargins(0, 6, 0, 0)
            g.setHorizontalSpacing(10)
            if connector_catalog.without(typ):
                # glued only (D432): nothing to set
                k = QtWidgets.QLabel(_tr("Glued only. No hole.") if connector_catalog.glue(typ)
                                     else _tr("Without connector. No hole."))
                k.setStyleSheet("color: #666;")
                g.addWidget(k, 0, 0)
                g.setRowStretch(1, 1)
                self._such_index.append((key, _such_norm(connector_catalog.label(typ)), None, typ))
                self._verb_stack.addWidget(tab)
                continue
            names = connector_catalog.sizes(typ)
            free = connector_catalog.height_free(typ)
            # shelf supports: the hole row sets count and position; the distances here
            # ARE those of the row (shelf_supports.margin_*, D417)
            grid_row = connector_catalog.hole_row(typ)
            head = [_tr("Default"), _tr("Size"), "" if grid_row else _tr("Distance between"), _tr("Distance front"), _tr("Distance back")]
            if free:
                head += [_tr("Height in the board"), _tr("Distance")]
            # screw / Minifix: dowel beside it (user 2026-12-27); columns after ↺ col 7
            kit = connector_catalog.dowel_option(typ)
            family = bool(connector_catalog.data(typ).get("family"))
            for sp, text in enumerate(head):
                k = QtWidgets.QLabel(_tr(text))
                k.setStyleSheet("color: #666;")
                g.addWidget(k, 0, sp)
            row = 1

            if names:
                choice = _Choice(tab)
                if connector_catalog.data(typ).get("to_thickness"):
                    # "" = size per board thickness (connectors.chosen_size)
                    rb = QtWidgets.QRadioButton()
                    choice.extra("", rb)
                    g.addWidget(rb, row, 0, QtCore.Qt.AlignCenter)
                    g.addWidget(QtWidgets.QLabel(_tr("by board thickness")), row, 1, 1, 4)
                    row += 1
                    default = ""
                else:
                    default = connector_catalog.standard_size(typ, 19)
                remember(f"connectors.types.{typ}.size", choice, default)
                rows = [(n, f"connectors.types.{typ}.sizes.{n}.") for n in names]
            else:
                choice = None
                rows = [(None, f"connectors.types.{typ}.")]

            if grid_row:
                rows = [(None, "shelf_supports.")]
            for n, basis in rows:
                code = dict(connector_catalog.data(typ).get("values", {}))
                if choice is not None:
                    rb = QtWidgets.QRadioButton()
                    choice.extra(n, rb)
                    g.addWidget(rb, row, 0, QtCore.Qt.AlignCenter)
                g.addWidget(QtWidgets.QLabel(n if n is not None else "-"), row, 1)
                if grid_row:
                    for sp, field in ((3, "margin_front"), (4, "margin_back")):
                        w = mm_spin()
                        remember(basis + field, w, factory(basis + field))
                        g.addWidget(w, row, sp)
                else:
                    # guide distance between (D439) instead of a count
                    sb = mm_spin()
                    remember(basis + "guide_mm", sb, code.get("guide_mm", 150.0))
                    g.addWidget(sb, row, 2)
                    for sp, field in ((3, "distance_front_mm"), (4, "distance_back_mm")):
                        w = mm_spin()
                        remember(basis + field, w, code.get(field, 50.0))
                        g.addWidget(w, row, sp)
                if free:
                    mode = QtWidgets.QComboBox()
                    for m in connectors.HEIGHT_MODES:
                        mode.addItem(_tr(connectors.HEIGHT_MODES_LABEL[m]), m)
                    value = mm_spin()
                    remember(basis + "height_mode", mode, code.get("height_mode", "centred"))
                    remember(basis + "height_value_mm", value, code.get("height_value_mm", 0.0))
                    self._height_pairs.append((mode, value))
                    mode.currentIndexChanged.connect(
                        lambda _i, m=mode, w=value: w.setEnabled(m.currentData() != "centred"))
                    g.addWidget(mode, row, 5)
                    g.addWidget(value, row, 6)
                def tick(field, text):
                    cb = QtWidgets.QCheckBox(text)
                    f = factory(basis + field)
                    remember(basis + field, cb, code.get(field, False) if f is None else f)
                    return cb

                def size_box(field, part):
                    w = QtWidgets.QComboBox()
                    w.addItems(connector_catalog.sizes(part))
                    remember(basis + field, w, code.get(field, connector_catalog.standard_size(part, 19)))
                    return w

                def follows(cb, *ws):
                    # the fields of a tick box only while it is ticked
                    for w in ws:
                        w.setEnabled(False)
                    cb.toggled.connect(lambda v, ws=ws: [w.setEnabled(v) for w in ws])

                if family:
                    # Dowel / screw (user 2026-12-27, E8): one row
                    cb_d, cb_s = tick("dowel", _tr("Dowel")), tick("screw", _tr("Screw"))
                    d_size, s_size = size_box("dowel_size", "dowel"), size_box("screw_size", "screw")
                    dist = mm_spin()
                    remember(basis + "dowel_distance_mm", dist, code.get("dowel_distance_mm", 15.0))
                    follows(cb_d, d_size)
                    follows(cb_s, s_size)
                    for sp, w in ((8, cb_d), (9, d_size), (10, cb_s), (11, s_size), (12, dist)):
                        g.addWidget(w, row, sp)
                elif kit:
                    cb = tick("dowel", _tr("with dowel"))
                    dist = mm_spin()
                    remember(basis + "dowel_distance_mm", dist, code.get("dowel_distance_mm", 15.0))
                    d_size = size_box("dowel_size", "dowel")
                    follows(cb, dist, d_size)
                    g.addWidget(cb, row, 8)
                    g.addWidget(dist, row, 9)
                    g.addWidget(d_size, row, 10)
                # one ↺ per row: resets the whole size to the catalog
                paths = [p for p in self._default if p.startswith(basis)
                         and p[len(basis):].count(".") == 0]
                button = self._reset_button(paths)
                self._reset_rows.append((button, paths))
                g.addWidget(button, row, 7)
                row += 1
            if grid_row:
                fixed = QtWidgets.QLabel(_tr(
                    "The pins sit in the hole row, one at the front and one at the back. Front counts from the "
                    "front edge of the cabinet. Back counts from the back edge of the side."
                    ))
                fixed.setWordWrap(True)
                fixed.setStyleSheet("color: #666;")
                g.addWidget(fixed, row, 0, 1, 5)
            elif not free:
                fixed = QtWidgets.QLabel(_tr("The system sets the height in the board."))
                fixed.setStyleSheet("color: #666;")
                g.addWidget(fixed, row, 0, 1, 5)
            heads = (((9, _tr("Dowel size")), (11, _tr("Screw size")), (12, _tr("Dowel distance")))
                     if family else ((9, _tr("Dowel distance")), (10, _tr("Dowel size"))) if kit else ())
            for sp, text in heads:
                k = QtWidgets.QLabel(text)
                k.setStyleSheet("color: #666;")
                g.addWidget(k, 0, sp)
            g.setColumnStretch(13 if family else 11 if kit else 8, 1)
            g.setRowStretch(row + 1, 1)
            self._such_index.append((key, _such_norm(connector_catalog.label(typ)), None, typ))
            self._verb_stack.addWidget(tab)
        return box

    # ── Material page (user 2026-12-22, plan zuschnitt-r3.md M1-M9) ───────

    def _material_decors(self):
        """Decor list of the page: own decors, decors already used, catalogs."""
        # every cabinet's parts list: read once while the dialog is open
        # (a big project took seconds per row, 2026-12-25)
        if getattr(self, "_used_decors", None) is None:
            self._used_decors = part_material.decors(
                [getattr(o, "BuildList", "") for d in FreeCAD.listDocuments().values()
                 for o in d.Objects if getattr(o, "BuildList", "")])
        own = [d["name"] for d in part_material.own_decors(self._current)]
        # a veneer / solid wood row's "decor" is its wood: not offered as a decor
        more = self._used_decors + own + [ES.get(f"materials.{r['key']}.decor", "") for r in material_page.ROWS
                                          if not part_material.has_wood(ES.get(f"materials.{r['key']}.board", ""))]
        return part_material.decors([], more, catalogs=True)

    def _material_table(self, key):
        """One row per part type (material_page.ROWS); every cell writes the
        settings path ROWS names for it, like any field of the dialog."""
        box = QtWidgets.QWidget()
        box.setObjectName("material_table")
        vb = QtWidgets.QVBoxLayout(box)
        vb.setContentsMargins(0, 0, 0, 0)

        def remember(path, w):
            if isinstance(w, QtWidgets.QWidget) and not w.objectName():
                w.setObjectName("field_" + path)
            self._fields[path] = w
            self._side_from[path] = key

        # lists edited in the two windows, saved like fields
        kinds = material_page.ListValue(part_material.kind_name, box)
        remember("materials.kinds", kinds)
        import edge_band
        edge_kinds = material_page.ListValue(edge_band.kind_name, box)
        remember("edge_band.kinds", edge_kinds)
        own = material_page.ListValue(parent=box)
        remember(material_page.OWN_DECORS, own)
        for w in (kinds, edge_kinds):
            w.changed.connect(self._kinds_new)
        vb.addWidget(kinds)
        vb.addWidget(edge_kinds)
        vb.addWidget(own)

        top = QtWidgets.QHBoxLayout()
        lbl = QtWidgets.QLabel(_tr("Standard carrier:"))
        carrier = self._field_widget((material_page.CARRIER, "", "material_kind"))
        carrier.setMinimumWidth(160)
        carrier.setToolTip(_tr("Picking a decor on a row without a carrier puts this carrier there."))
        remember(material_page.CARRIER, carrier)
        top.addWidget(lbl)
        top.addWidget(carrier)
        top.addSpacing(20)
        b_kinds = QtWidgets.QPushButton(_tr("Board kinds …"))
        b_kinds.setObjectName("material_kinds_button")
        b_kinds.clicked.connect(lambda: self._kinds_window("materials.kinds"))
        b_edges = QtWidgets.QPushButton(_tr("Edge kinds …"))
        b_edges.setObjectName("edge_kinds_button")
        b_edges.clicked.connect(lambda: self._kinds_window("edge_band.kinds"))
        top.addWidget(b_kinds)
        top.addWidget(b_edges)
        top.addStretch(1)
        vb.addLayout(top)
        self._such_index.append((key, _such_norm(lbl.text()), lbl, None))

        # one panel per row: name, summary, "Change" opens the form; the
        # block (Platte + Kanten) is the same as in the editor (user 2026-12-24)
        decors = self._material_decors()
        self._decor_boxes = []
        self._material_panels = {}
        self._blocks = {}
        import feature_switches
        import edge_band
        layers_on = feature_switches.at("layers")
        self._sheets_fn = sheets = lambda: {"decors": {d["name"].lower(): d["grain"] for d in part_material.own_decors(self._current)},
                          "boards": self._current("cutting.boards") or {}}
        self._row_specs = {}
        self._board_gets = {}
        for row in material_page.ROWS:
            cat = row["key"]
            panel = material_page.RowPanel(row["label"])
            panel.setObjectName(f"material_row_{cat}")
            self._material_panels[cat] = panel
            vb.addWidget(panel)
            self._such_index.append((key, _such_norm(row["label"]), panel.name, None))
            paths = []
            pv = {}

            def hold(path, pv=pv, paths=paths):
                w = material_page.PathValue(box)
                remember(path, w)
                pv[path] = w
                paths.append(path)
                return w
            for k in ("kind", "decor", "board", "layer"):
                hold(f"materials.{cat}.{k}")
            follows = [part_material.LIKE_CABINET, part_material.LIKE_FRONTS] if cat in part_material.FOLLOWS else []

            def board_get(cat=cat, pv=pv):
                v = {k: pv[f"materials.{cat}.{k}"].value() for k in ("kind", "decor", "board", "layer")}
                v = {k: x for k, x in v.items() if x not in (None, "", {})}
                if not v.get("kind") and v.get("board") != "solid":
                    v["kind"] = self._current(material_page.CARRIER) or ""
                return v
            self._board_gets[cat] = board_get
            # thickness: with a Belag the field shows the carrier (layers.py, QH1)
            lay_now = (lambda cat=cat, pv=pv: (pv[f"materials.{cat}.layer"].value() or {})
                       if self._board_kind(cat) in ("hpl", "veneer") else {})
            if row["thickness"] and layers_on:
                th = material_page.LayerThickness(lay_now, box)
                th.hide()
                th.setObjectName("field_" + row["thickness"])
                remember(row["thickness"], th)
                paths.append(row["thickness"])
                pv[f"materials.{cat}.layer"].changed.connect(th.layer_changed)
            elif row["thickness"]:
                th = self._field_widget((row["thickness"], "", "length"))
                remember(row["thickness"], th)
                paths.append(row["thickness"])
            else:
                th = QtWidgets.QLabel(row["like"])
                th.setStyleSheet("color: #666;")
            grain = self._field_widget((row["grain"], "", "enum", row["grains"]))
            remember(row["grain"], grain)
            paths.append(row["grain"])

            edges = []
            for side, label, ps in row["edges"] or []:
                for pth in ps.values():
                    hold(pth)

                def e_get(ps=ps, pv=pv):
                    v = {k: pv[p_].value() for k, p_ in ps.items()}
                    th_ = float(v.get("thickness") or 0)
                    if "active" not in ps:
                        v["active"] = th_ > 0
                    if ps.get("decor") == material_page.EDGE_FRONT:
                        v["decor"] = "" if v.get("decor") in (None, "", "board") else v["decor"]
                    return v, None

                def e_set(v, ps=ps, pv=pv):
                    v = dict(v or {})
                    if "active" not in ps and not v.get("active"):
                        v["thickness"] = 0.0
                    if ps.get("decor") == material_page.EDGE_FRONT:
                        v["decor"] = v.get("decor") or "board"
                    for k, p_ in ps.items():
                        pv[p_].put(v.get(k, False if k == "active" else ("" if k in ("kind", "decor") else 0.0)))
                edges.append((side, label, e_get, e_set))
            # the block (Platte + Kanten) is built when the row is opened
            # (speed, user 2026-12-25: ~300 widgets for closed rows)
            self._row_specs[cat] = {"row": row, "panel": panel, "pv": pv, "follows": follows, "th": th,
                                    "grain": grain, "edges": edges}
            panel.button.toggled.connect(lambda on, c=cat: on and self._block(c))
            for w in pv.values():
                w.changed.connect(lambda c=cat: self._block_soon(c))
            paths = [pf for pf in paths if factory(pf) is not None]
            button = self._reset_button(paths)
            self._reset_rows.append((button, paths))
            panel.tail.addWidget(button)
        hint = QtWidgets.QLabel(_tr(
            "Grain: the direction a part has when the sheet has grain. Whether a sheet has grain comes from "
            "your own decor (Maserung chosen when added; an unknown decor has grain), or without a decor from the sheet list (Cut list page). "
            "Edge band decor: like the board, the cabinet front edge can differ. Which cabinet edges are banded: Cabinet page. A cabinet or a single part can differ in the editor."))
        hint.setWordWrap(True)
        hint.setStyleSheet("color: #666;")
        vb.addWidget(hint)
        QtCore.QTimer.singleShot(0, self._grain_notes_new)
        return box

    def _own_decor(self, decor, text):
        """Add an own decor (name + Maserung of the sheet, M4); it is offered
        on every row right away."""
        dlg = material_page.OwnDecorDialog(text, self)
        if dlg.exec_() != QtWidgets.QDialog.Accepted or not dlg.entry()["name"]:
            decor.set_(getattr(decor, "_last", "") if text else decor.value())
            return
        e = dlg.entry()
        own = self._fields[material_page.OWN_DECORS]
        value = [d for d in own.value() if str(d.get("name", "")).lower() != e["name"].lower()] + [e]
        own.set_(value)
        for box in self._decor_boxes:
            box.set_decors(self._material_decors_with(value))
        decor.set_(e["name"])

    def _material_decors_with(self, own):
        names = [d["name"] for d in own]
        rest = [d for d in self._material_decors() if d.lower() not in {n.lower() for n in names}]
        return sorted(names, key=str.lower) + rest

    def _kinds_window(self, path):
        """Plattenarten… / Kantenarten… (M8): tick list + own kinds; the
        board kinds also list the own decors to remove them."""
        import edge_band
        w = self._fields[path]
        if path == "materials.kinds":
            # the carriers / raw boards; solid wood is a Plattenart (user 2026-12-24)
            dlg = material_page.KindsDialog(_tr("Board kinds"),
                                            [k for k in part_material.KIND_NAMES if k != "solid_wood"],
                                            part_material.kind_name, [k for k in w.value() if k != "solid_wood"],
                                            own_decors=self._fields[material_page.OWN_DECORS].value(),
                                            parent=self)
        else:
            dlg = material_page.KindsDialog(_tr("Edge kinds"), list(edge_band.KIND_NAMES),
                                            edge_band.kind_name, w.value(), parent=self)
        dlg.setObjectName("kinds_dialog")
        self._kinds_dlg = dlg
        if dlg.exec_() != QtWidgets.QDialog.Accepted:
            return
        w.set_(dlg.value())
        own = dlg.own_decors()
        if own is not None:
            self._fields[material_page.OWN_DECORS].set_(own)
            for box in self._decor_boxes:
                box.set_decors(self._material_decors_with(own))
        self._grain_notes_new()

    def _grain_notes_new(self, *_):
        """The Material rows again (board, grain "ohne", edges, notes)."""
        for cat in list(getattr(self, "_blocks", {})):
            self._block_new(cat, summary=False)
        self._material_summaries()

    def _block(self, cat):
        """The block of a Material row, built on first use (opening the row,
        tools): BoardFields, the edge lines and material_page.RowBlock."""
        b = self._blocks.get(cat)
        if b is not None:
            return b
        import edge_band
        sp = self._row_specs[cat]
        row, panel, pv = sp["row"], sp["panel"], sp["pv"]
        decors = self._material_decors_with(self._current(material_page.OWN_DECORS) or [])
        board = material_page.BoardFields(decors, self._current("materials.kinds") or [], sp["follows"])
        board.decor.setObjectName(f"field_materials.{cat}.decor")
        board.board.setObjectName(f"board_kind_{cat}")
        board.carrier.setObjectName(f"board_carrier_{cat}")
        board.layer.setObjectName(f"board_layer_{cat}")
        self._decor_boxes.append(board.decor)
        board.own_wanted.connect(lambda text, d=board.decor: self._own_decor(d, text))

        def board_set(v):
            v = v or {}
            for k in ("kind", "decor", "board"):
                pv[f"materials.{cat}.{k}"].put(v.get(k, ""))
            pv[f"materials.{cat}.layer"].put(v.get("layer") or {})
        board.changed.connect(board_set)
        board.set_state(self._board_gets[cat](), None)
        ek = self._current("edge_band.kinds") or list(edge_band.KIND_NAMES)
        lines = []
        for side, label, e_get, e_set in sp["edges"]:
            fb = (lambda: self._board_kind("fronts")) if side == row.get("like_fronts") else None
            ln = material_page.EdgeRow(label, e_get, e_set, board.board_kind, decors, ek,
                                       like_fronts=side == row.get("like_fronts"),
                                       front_board=fb, name=f"set_{cat}_{side}")
            lines.append(ln)
            self._decor_boxes.append(ln.decor)        # an own decor shows here too
        sp["th"].show()
        block = material_page.RowBlock(row, panel, board, sp["th"], sp["grain"], lines, self._sheets_fn)
        self._blocks[cat] = block
        block.refresh()
        return block

    def _block_soon(self, cat):
        """A value of a row changed: its block and the summaries once, after
        the current change (many paths change together)."""
        pend = self.__dict__.setdefault("_blocks_pending", set())
        if not pend:
            QtCore.QTimer.singleShot(0, self._blocks_due)
        pend.add(cat)

    def _blocks_due(self):
        pend, self._blocks_pending = self.__dict__.get("_blocks_pending", set()), set()
        try:
            for cat in pend:
                self._block_new(cat, summary=False)
            self._material_summaries()
        except RuntimeError:
            pass

    def _block_new(self, cat, summary=True):
        """One Material row from the dialog's values (user 2026-12-24); a
        change of the fronts also concerns the cabinet front edge."""
        b = getattr(self, "_blocks", {}).get(cat)
        if b is None:
            return
        try:
            b.board.kinds = list(self._current("materials.kinds") or [])
            b.board.set_state(self._board_gets[cat](), None)
            b.refresh()
            if cat == "fronts" and "cabinet" in self._blocks:
                self._blocks["cabinet"].refresh()
        except RuntimeError:
            return
        if summary:
            self._material_summaries()

    def show_connector_typ(self, typ):
        self._verb_typ.setCurrentIndex(connector_catalog.TYPES_LIST.index(typ))

    # ── ↺ Werkseinstellung (V4) ─────────────────────────────────────────

    def _factory(self, path):
        w = factory(path)
        return w if w is not None else self._default.get(path)

    def _reset_button(self, paths):
        k = QtWidgets.QToolButton()
        k.setText("↺")
        k.setAutoRaise(True)
        k.setObjectName("reset_" + paths[0] if len(paths) == 1 else
                        "reset_row_" + paths[0].rsplit(".", 1)[0])
        k.setToolTip(_tr("Reset to factory setting"))
        sp = k.sizePolicy()
        sp.setRetainSizeWhenHidden(True)     # nothing jumps when it appears
        k.setSizePolicy(sp)
        k.clicked.connect(lambda _c=False, p=list(paths): self._reset_to_default(p))
        return k

    def _equal(self, a, b):
        if isinstance(a, bool) or isinstance(b, bool):
            return bool(a) == bool(b)
        if isinstance(a, (int, float)) and isinstance(b, (int, float)):
            return abs(float(a) - float(b)) < 1e-6
        if isinstance(a, dict) and isinstance(b, dict):
            # Plattenformate: {art: [L, B]}
            return (set(a) == set(b) and all(
                len(a[k]) == len(b[k]) and all(self._equal(x, y) for x, y in zip(a[k], b[k]))
                for k in a))
        return str(a) == str(b)

    def _differs_from(self, path):
        w = self._factory(path)
        return w is not None and not self._equal(self._value(self._fields[path]), w)

    def _current(self, path):
        """A value as it stands in the dialog now (not yet saved)."""
        w = self._fields.get(path)
        return self._value(w) if w is not None else ES.get(path)

    def _kinds_state(self):
        """Cabinet kinds page: heights that follow the kitchen can't be typed
        (a new cabinet takes the kitchen's), the sketch draws the new values."""
        if not hasattr(self, "_sketch"):
            return
        follows = bool(self._current("kitchen.follows"))
        both = follows and self._current("kitchen.hang_mode") == "both_edges"
        for kind, off in (("base", follows), ("tall", follows), ("wall", both)):
            w = self._fields.get(f"cabinet_kinds.{kind}.height")
            if w is not None:
                w.setEnabled(not off)
                w.setToolTip(_tr("Follows the kitchen (worktop height, top edge).") if off else "")
        self._sketch.update()

    def _reset_state(self, *_):
        self._kinds_state()
        self._grain_notes_new()
        self._material_summaries()
        for path, button in self._reset.items():
            start = self._differs_from(path)
            button.setVisible(start)
            if start:
                button.setToolTip(_tr("Reset to factory setting ({0})").format(
                    self._factory(path)))
        for button, paths in self._reset_rows:
            button.setVisible(any(self._differs_from(p) for p in paths))

    def _board_kind(self, cat):
        """The Plattenart of a Material row as it stands in the dialog."""
        b = getattr(self, "_blocks", {}).get(cat)
        if b is not None:
            return b.board.board_kind()
        sp = getattr(self, "_row_specs", {}).get(cat)
        return material_page.board_shown(self._board_gets[cat](), sp["follows"])["board"] if sp else "raw"

    def _material_summaries(self):
        """The summary line of every Material row from the current fields
        (a row not opened yet: from its values, material_page.row_summary)."""
        for cat, sp in getattr(self, "_row_specs", {}).items():
            try:
                b = self._blocks.get(cat)
                if b is not None:
                    items = b.summary()
                else:
                    v = material_page.board_shown(self._board_gets[cat](), sp["follows"])
                    row = sp["row"]
                    has = part_material.board_has_grain(v["board"], v.get("kind", ""), v.get("decor", ""),
                                                        self._sheets_fn())
                    lines = None if not row["edges"] else [
                        (label, dict({"active": False, "thickness": 0.0, "kind": "", "decor": ""},
                                     **e_get()[0])) for _s, label, e_get, _e in sp["edges"]]
                    items = material_page.row_summary(row, v, sp["th"].value() if row["thickness"] else 0,
                                                      sp["grain"].currentText(), has, lines)
                self._material_panels[cat].set_summary(items)
            except RuntimeError:
                pass

    def _reset_to_default(self, paths):
        for p in paths:
            w = self._factory(p)
            if w is not None:
                self._set_value(self._fields[p], w)
        self._reset_state()

    def _change_connect(self, path):
        w = self._fields[path]
        if isinstance(w, _Choice):
            return
        if isinstance(w, (_ListField, _BoardField, _Custom)):
            w.changed.connect(self._reset_state)
            return
        if isinstance(w, QtWidgets.QComboBox):
            w.currentIndexChanged.connect(self._reset_state)
            if w.isEditable():
                w.editTextChanged.connect(self._reset_state)
        elif isinstance(w, QtWidgets.QCheckBox):
            w.toggled.connect(self._reset_state)
        elif isinstance(w, QtWidgets.QLineEdit):
            w.textChanged.connect(self._reset_state)
        else:
            w.valueChanged.connect(self._reset_state)

    # ── Search (V4) ───────────────────────────────────────────────────────

    def _search_changed(self, text):
        """Hide pages without hits, mark the hit labels, jump to the first page with
        a hit. A connector type as a hit is chosen right away."""
        t = _such_norm(text.strip())
        hits = set()
        for key, norm, lbl, typ in self._such_index:
            hit = bool(t) and t in norm
            if hit:
                hits.add(key)
            if lbl is not None:
                lbl.setStyleSheet("background-color: palette(highlight); "
                                  "color: palette(highlighted-text);" if hit else "")
        typ_hit = next((typ for _k, norm, _l, typ in self._such_index
                        if typ and t and t in norm), None)
        if typ_hit:
            self.show_connector_typ(typ_hit)
        for i in range(self._list.count()):
            item = self._list.item(i)
            item.setHidden(bool(t) and item.data(QtCore.Qt.UserRole) not in hits)
        self._nothing.setVisible(bool(t) and not hits)
        current = self._list.currentItem()
        if current is None or current.isHidden():
            for i in range(self._list.count()):
                if not self._list.item(i).isHidden():
                    self._list.setCurrentRow(i)
                    break

    def _build_ui(self, note_text):
        root = QtWidgets.QVBoxLayout(self)

        if note_text:
            info = QtWidgets.QLabel(note_text)
            info.setWordWrap(True)
            info.setStyleSheet("color: #555;")
            root.addWidget(info)

        such = QtWidgets.QHBoxLayout()
        self._search = QtWidgets.QLineEdit()
        self._search.setObjectName("search")
        self._search.setPlaceholderText(_tr("Search"))
        self._search.setClearButtonEnabled(True)
        self._search.setFixedWidth(260)
        such.addStretch(1)
        such.addWidget(self._search)
        root.addLayout(such)

        middle = QtWidgets.QHBoxLayout()
        left = QtWidgets.QVBoxLayout()
        self._list = QtWidgets.QListWidget()
        self._list.setObjectName("sides_list")
        self._list.setFixedWidth(170)
        self._stack = QtWidgets.QStackedWidget()
        self._stack.setObjectName("sides")
        for key, title, note, groups in visible_sides():
            self._sides_index[key] = self._stack.count()
            self._stack.addWidget(self._side_build(key, title, note, groups))
            entry = QtWidgets.QListWidgetItem(_tr(title))
            entry.setData(QtCore.Qt.UserRole, key)
            self._list.addItem(entry)
        self._list.currentRowChanged.connect(self._stack.setCurrentIndex)
        self._list.setCurrentRow(0)
        left.addWidget(self._list, 1)
        self._nothing = QtWidgets.QLabel(_tr("Nothing found."))
        self._nothing.setStyleSheet("color: #666;")
        self._nothing.setVisible(False)
        left.addWidget(self._nothing)
        middle.addLayout(left)
        middle.addWidget(self._stack, 1)
        self._search.textChanged.connect(self._search_changed)
        root.addLayout(middle, 1)

        foot = QtWidgets.QLabel(_tr(
            "Cabinets in this file take over changed values when saving. Values you changed on the cabinet "
            "itself stay."
            ))
        foot.setWordWrap(True)
        foot.setStyleSheet("color: #666;")
        root.addWidget(foot)

        btn_box = QtWidgets.QDialogButtonBox(
            QtWidgets.QDialogButtonBox.Save | QtWidgets.QDialogButtonBox.Cancel)
        btn_box.accepted.connect(self._save)
        btn_box.rejected.connect(self.reject)
        root.addWidget(btn_box)

    def show_side(self, key):
        """Show a page by key ("cabinet", "connectors", ...) or by the path of a
        field."""
        path = key
        key = self._side_from.get(key, key)
        if path.startswith("connectors.types."):
            self.show_connector_typ(path.split(".")[2])
        self._list.setCurrentRow(self._sides_index[key])

    def _kinds_new(self):
        """The choice "Art" follows its list (material kinds or edge kinds); a
        chosen kind no longer in the list stays."""
        import edge_band
        boards = self._fields.get("cutting.boards")
        kinds_list = self._fields.get("materials.kinds")
        if isinstance(boards, _BoardField) and kinds_list is not None:
            boards.kinds_set(kinds_list.value())
        lst = self._fields.get("edge_band.kinds")
        for b in getattr(self, "_blocks", {}).values():
            for r in (b.edges.rows if b.edges is not None else []):
                if lst is not None:
                    r.set_kinds(lst.value())
        self._grain_notes_new()
        for key, fields in self._kind_fields.items():
            list_ = self._fields.get(key)
            if list_ is None:
                continue
            kinds = list_.value()
            for w in fields:
                now = w.currentData() or ""
                w.blockSignals(True)
                w.clear()
                follow = list(getattr(w, "_follow", []))
                for k in [""] + follow + kinds + ([now] if now and now not in kinds + follow else []):
                    w.addItem(list_.names(k), k)
                w.setCurrentIndex(max(0, w.findData(now)))
                w.blockSignals(False)

    def _value(self, w):
        if isinstance(w, (_Choice, _ListField, _BoardField, _Custom)):
            return w.value()
        if isinstance(w, QtWidgets.QComboBox):
            # entries with data (connector table): the key, not the displayed text
            d = w.currentData()
            return d if d is not None else w.currentText()
        if isinstance(w, QtWidgets.QCheckBox):
            return w.isChecked()
        if isinstance(w, QtWidgets.QLineEdit):
            return w.text()
        return w.value()

    def _set_value(self, w, value):
        if isinstance(w, (_Choice, _ListField, _BoardField, _Custom)):
            w.set_(value)
            if isinstance(w, (_ListField, material_page.ListValue)):
                self._kinds_new()
        elif isinstance(w, QtWidgets.QComboBox):
            idx = w.findData(value)
            if idx < 0:
                idx = w.findText(str(value))
            if idx >= 0:
                w.setCurrentIndex(idx)
            elif w.isEditable():
                w.setEditText(str(value))
        elif isinstance(w, QtWidgets.QCheckBox):
            w.setChecked(bool(value))
        elif isinstance(w, QtWidgets.QLineEdit):
            w.setText(str(value))
        elif isinstance(w, QtWidgets.QSpinBox):
            w.setValue(int(value))
        else:
            w.setValue(float(value))

    def _prefill(self):
        # every path is in the defaults (D395); only what differs is saved
        for path, w in self._fields.items():
            value = ES.get(path)
            if value is None:
                # connectors per size: the catalog is the source (_default)
                value = self._default.get(path)
            if isinstance(w, _Choice):
                w.set_(value if value in w.buttons else self._default.get(path))
            elif value is not None:
                self._set_value(w, value)

    def _confirm_connector(self, count):
        """Warning before the connectors are rebuilt (D129). True = go on."""
        box = QtWidgets.QMessageBox(self)
        box.setIcon(QtWidgets.QMessageBox.Warning)
        box.setWindowTitle(_tr("Update connectors"))
        box.setText(_tr(
            "Caution: all connectors in the current drawing are updated ({0} cabinet(s))."
            ).format(count))
        box.setInformativeText(_tr(
            "Connectors you changed on a cabinet yourself stay."))
        ok = box.addButton(_tr("Update"), QtWidgets.QMessageBox.AcceptRole)
        box.addButton(_tr("Cancel"), QtWidgets.QMessageBox.RejectRole)
        box.exec_()
        return box.clickedButton() is ok

    def _save(self):
        # all values (defaults + own), ES.save writes only the differences into the
        # own file (D395)
        data = json.loads(json.dumps(ES.load()))

        changed_paths = {}
        for path, w in self._fields.items():
            value = self._value(w)
            # connectors per size: equal to the catalog = no own change
            if ES.get(path) is None and value == self._default.get(path):
                continue
            if ES.get(path) != value:
                changed_paths[path] = value

            parts = path.split(".")
            node = data
            for part in parts[:-1]:
                node = node.setdefault(part, {})
            node[parts[-1]] = value

        # types with sizes: values directly on the type are read by no one any more
        # (they live per size), only the default choice "size" stays
        for typ, entry in data.get("connectors", {}).get("types", {}).items():
            if connector_catalog.sizes(typ) and isinstance(entry, dict):
                for field in connectors._PARAMETER_FIELDS:
                    if field != "size":
                        entry.pop(field, None)

        # D129 (user 2026-11-11): changed connector values rebuild all cabinets of
        # the open drawing, with a warning first
        doc = FreeCAD.ActiveDocument
        cabinets = []
        # shelf support rows are on the connector page and rebuild the same way
        if doc is not None and any(p.startswith(("connectors.", "shelf_supports."))
                                   for p in changed_paths):
            cabinets = [o for o in doc.Objects if hasattr(o, "ConnectorOverrides")]
        if cabinets and not self._confirm_connector(len(cabinets)):
            return

        data["_configured"] = True
        ES.save(data)
        if material_page.OWN_DECORS in changed_paths:
            # an own decor's colour in 3D (user 2026-12-24): no rebuild
            try:
                import cabinet_feature
                cabinet_feature.recolor_all()
            except Exception:
                pass

        if cabinets:
            for o in cabinets:
                o.touch()
            QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
            try:
                doc.recompute()
            finally:
                QtWidgets.QApplication.restoreOverrideCursor()
        if doc is not None and "display.drawer_finger_joints" in changed_paths:
            # finger joints on/off: rebuild only the cabinets with a drawer (when
            # switching on ~2 s per box)
            for o in doc.Objects:
                if doc.getObject(f"{o.Name}_IABox_1") is not None:
                    o.touch()
            QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
            try:
                doc.recompute()
            finally:
                QtWidgets.QApplication.restoreOverrideCursor()
        gripped = []
        if doc is not None and any(p.startswith("grips.") for p in changed_paths):
            # grip values are read when building: rebuild the cabinets that
            # have a grip (user 2026-12-21: existing ones kept the old radius)
            gripped = [o for o in doc.Objects if '"front_grip' in str(getattr(o, "InteriorData", ""))]
        if gripped:
            for o in gripped:
                o.touch()
            QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
            try:
                doc.recompute()
            finally:
                QtWidgets.QApplication.restoreOverrideCursor()
        if changed_paths and doc is not None:
            n_obj, n_field = ES.sync_document(doc, changed_paths)
            if n_obj:
                doc.recompute()
                QtWidgets.QMessageBox.information(
                    self, _tr("Settings applied"),
                    _tr("{0} object(s) in this file updated ({1} field(s)). Values you changed on the object "
                        "itself stay."
                            ).format(n_obj, n_field))
        if cabinets or gripped:
            # an open "Korpus bearbeiten" shows the rebuild right away (user
            # 2026-11-25: only after closing and opening)
            import cabinet_editor
            ed = cabinet_editor.open_editor()
            if ed is not None:
                ed.update()

        self.accept()
