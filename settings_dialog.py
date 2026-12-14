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
    "Standard", below one row with length and width per kind from
    "Materialarten". Value: {"": [L, B], kind: [L, B]} - a kind is only in it
    if it differs from the default (so the factory value stays the same)."""
    changed = QtCore.Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.grid = QtWidgets.QGridLayout(self)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setHorizontalSpacing(8)
        self.rows = {}            # art -> (label, spin_l, spin_b)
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
                QtWidgets.QLabel(_tr("Width"))]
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
            self.rows[kind] = (lbl, sl, sb)
        self.grid.setColumnStretch(3, 1)

    def _spin_changed(self, *_):
        self._values = self._read()
        self.changed.emit()

    def _read(self):
        out = {}
        std = None
        for kind, (_l, sl, sb) in self.rows.items():
            w = [float(sl.value()), float(sb.value())]
            if kind == "":
                std = w
                out[""] = w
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
            self._values = {str(k): [float(v[0]), float(v[1])] for k, v in values.items()
                           if isinstance(v, (list, tuple)) and len(v) == 2}
            self._values.setdefault("", [2800.0, 2070.0])
        self._build()


# ── Pages (round V, user 2026-11-11) ────────────────────────────────────────
# A fixed page list on the left, one page on the right. Each page: (key,
# title, note, [(group title or None, [fields])]).
# Field: (path, label, type, [extra]). Paths = keys in settings.json.
# Type: "length" (mm) | "length_signed" | "enum" | "bool" | "text" (free
# text, e.g. material names).

_CONNECTOR_TABLE = "connector_table"   # placeholder instead of a field list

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
            # along/across relative to the banded edge (edge_l/edge_k) - every cabinet
            # part follows its OWN edge, no vertical/horizontal conversion.
            ("cabinet.grain", _tr("Grain"), "enum", choices.GRAIN_EDGE),
        ]),
        # inset/rebate depth not here: model.rule_back_panel derives them from the
        # construction. The back cut is the same value in every branch.
        (_tr("Back panel"), [
            ("back_panel.construction", _tr("Construction"), "enum",
             choices.BACK_PANEL),
            ("material.back_panel_thickness", _tr("Thickness"), "length"),
            ("back_panel.cut_back", _tr("Cut back all round"), "length"),
            ("back_panel.grain", _tr("Grain"), "enum", choices.GRAIN_BACK),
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
            ("doors.grain_direction", _tr("Grain"), "enum", choices.GRAIN_FRONT),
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
    # lipping: thickness under cabinet > lipping front, here kind + decor
    # (D187). Kind from the list "Kantenarten", decor free text, no inheriting
    # of the board's decor (D186-D188).
    ("edges", _tr("Edges + material"), _tr("Edge band per edge and material per category."), [
        # one row per edge: active, thickness, kind, decor
        (_tr("Edge band"), [
            ("edge_band.kinds", _tr("Edge kinds"), "list"),
            [("edge_band.front.kind", _tr("Front (lipping)"), "edge_kind"),
             ("edge_band.front.decor", _tr("Decor"), "text")],
            [("edge_band.back.active", _tr("Back"), "bool"),
             ("edge_band.back.thickness", _tr("Thickness"), "length"),
             ("edge_band.back.kind", _tr("Kind"), "edge_kind"),
             ("edge_band.back.decor", _tr("Decor"), "text")],
            [("edge_band.top.active", _tr("Top (lying: left)"), "bool"),
             ("edge_band.top.thickness", _tr("Thickness"), "length"),
             ("edge_band.top.kind", _tr("Kind"), "edge_kind"),
             ("edge_band.top.decor", _tr("Decor"), "text")],
            [("edge_band.bottom.active", _tr("Bottom (lying: right)"), "bool"),
             ("edge_band.bottom.thickness", _tr("Thickness"), "length"),
             ("edge_band.bottom.kind", _tr("Kind"), "edge_kind"),
             ("edge_band.bottom.decor", _tr("Decor"), "text")],
            [("edge_band.fronts.kind", _tr("Fronts (lipping of the door)"), "edge_kind"),
             ("edge_band.fronts.decor", _tr("Decor"), "text")],
        ]),
        # kind + decor per category (round Y step 2, D149/D179): kind from the
        # editable list "Materialarten", decor free text
        (_tr("Material per category"), [
            ("materials.kinds", _tr("Material kinds"), "list"),
            [("materials.cabinet.kind", _tr("Cabinet"), "material_kind"),
             ("materials.cabinet.decor", _tr("Decor"), "text")],
            [("materials.back_panels.kind", _tr("Back panels"), "material_kind"),
             ("materials.back_panels.decor", _tr("Decor"), "text")],
            [("materials.fronts.kind", _tr("Fronts"), "material_kind"),
             ("materials.fronts.decor", _tr("Decor"), "text")],
            [("materials.fillers.kind", _tr("Fillers"), "material_kind"),
             ("materials.fillers.decor", _tr("Decor"), "text")],
            [("materials.plinth.kind", _tr("Plinth"), "material_kind"),
             ("materials.plinth.decor", _tr("Decor"), "text")],
            [("materials.cover_panels.kind", _tr("Outer sides"), "material_kind"),
             ("materials.cover_panels.decor", _tr("Decor"), "text")],
            [("materials.drawers.kind", _tr("Drawers (frame)"), "material_kind"),
             ("materials.drawers.decor", _tr("Decor"), "text")],
            [("materials.drawer_bottom.kind", _tr("Drawer bottom"), "material_kind"),
             ("materials.drawer_bottom.decor", _tr("Decor"), "text")],
        ]),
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
_SIDE_SWITCH = {"fillers": "fillers", "connectors": "connectors"}


def _field_switch(path):
    """Switch without which a field is not shown (or None)."""
    if path.startswith("materials.") or "grain" in path:
        return "material"
    if path == "edge_band.kinds" or (path.startswith("edge_band.")
                                      and path.endswith((".art", ".dekor"))):
        return "material"
    if path in ("cutting.saw_blade", "cutting.trim", "cutting.boards"):
        return "cutting_plan"
    return None


def visible_sides(at=None):
    """_PAGES without switched-off pages, groups and fields.
    at(key) -> bool, default feature_switches.at."""
    if at is None:
        import feature_switches
        at = feature_switches.at

    def show(field):
        k = _field_switch(field[0])
        return k is None or at(k)

    sides = []
    for key, title, note, groups in _SIDES:
        if key in _SIDE_SWITCH and not at(_SIDE_SWITCH[key]):
            continue
        new = []
        for gtitle, fields in groups:
            if fields == _CONNECTOR_TABLE:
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
        if key == "edges" and not at("material"):
            title, note = _tr("Edges"), _tr("Edge band per edge.")
        sides.append((key, title, note, new))
    return sides


def all_fields():
    """All fields of all pages: [(page_key, field)]."""
    return [(key, field)
            for key, _t, _h, groups in _SIDES
            for _g, fields in groups if fields != _CONNECTOR_TABLE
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
        width, height = 1120, 640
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
        else:  # "length" / "length_signed"
            w = _DoubleSpinBox()
            w.setDecimals(2)
            w.setSuffix(" mm")
            if typ == "length_signed":
                w.setRange(-2000.0, 2000.0)
            else:
                w.setRange(0.0, 5000.0)
            w.setMaximumWidth(130)
        if typ in ("enum", "text", "material_kind", "edge_kind"):
            w.setMinimumWidth(220)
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
            c = QtWidgets.QCompleter(part_material.decors(listen, more, egger=True), w)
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
                    self._fields[e[0]] = w
                    self._side_from[e[0]] = key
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
            g.setColumnStretch(8, 1)
            g.setRowStretch(row + 1, 1)
            self._such_index.append((key, _such_norm(connector_catalog.label(typ)), None, typ))
            self._verb_stack.addWidget(tab)
        return box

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
        for path, button in self._reset.items():
            start = self._differs_from(path)
            button.setVisible(start)
            if start:
                button.setToolTip(_tr("Reset to factory setting ({0})").format(
                    self._factory(path)))
        for button, paths in self._reset_rows:
            button.setVisible(any(self._differs_from(p) for p in paths))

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
        if isinstance(w, (_ListField, _BoardField)):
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
        boards = self._fields.get("cutting.boards")
        kinds_list = self._fields.get("materials.kinds")
        if isinstance(boards, _BoardField) and kinds_list is not None:
            boards.kinds_set(kinds_list.value())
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
        if isinstance(w, (_Choice, _ListField, _BoardField)):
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
        if isinstance(w, (_Choice, _ListField, _BoardField)):
            w.set_(value)
            if isinstance(w, _ListField):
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
        if changed_paths and doc is not None:
            n_obj, n_field = ES.sync_document(doc, changed_paths)
            if n_obj:
                doc.recompute()
                QtWidgets.QMessageBox.information(
                    self, _tr("Settings applied"),
                    _tr("{0} object(s) in this file updated ({1} field(s)). Values you changed on the object "
                        "itself stay."
                            ).format(n_obj, n_field))
        if cabinets:
            # an open "Korpus bearbeiten" shows the rebuild right away (user
            # 2026-11-25: only after closing and opening)
            import cabinet_editor
            ed = cabinet_editor.open_editor()
            if ed is not None:
                ed.update()

        self.accept()
