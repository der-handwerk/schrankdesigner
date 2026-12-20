"""
room_dialog.py - window "Raum" (room step 1, user 2026-11-16; one large
drawing 2026-12-16): either the floor plan or one wall (room_view.py), the
buttons of a wall next to it, its slope on the right (room_wall_panel.py).
All numbers are in the drawing. Click a number, type, Enter (Esc cancels).

  - floor plan: walls with length (the last one follows, grey), angle only
    if not 90 degrees; drag a wall, split it, make it open.
  - wall (double click or "View"): windows, doors, sockets, water, the
    slopes of the neighbours in profile, the cabinets with their outline.
  - cabinets grey, blue = up to the ceiling; click a cabinet, then a wall:
    it stands there.

Before the first input the room is only a draft (dashed, D266), laid
around the cabinets (D274). Apply writes into the file, delete removes the
room, the cabinets keep their height (D262).
"""

import math

try:
    from PySide2 import QtWidgets, QtCore, QtGui
except ImportError:
    from PySide6 import QtWidgets, QtCore, QtGui

import room as R
from room_view import RoomDrawing, PartFields, WallPreview, view_title
from room_wall_panel import WallBar, WallFields
import i18n

_tr = i18n.translator("room_dialog")

def _shape_icon(key, pal):
    """Small floor plan of a start shape: walls solid, open walls dashed."""
    pm = QtGui.QPixmap(64, 48)
    pm.fill(QtCore.Qt.transparent)
    r = R.start_shape(dict(R.new(), origin=[0.0, 3000.0]), key)
    pts = R.corners(r)
    s_ = 40.0 / 4200.0
    q = [QtCore.QPointF(10 + x * s_, 6 + (3000.0 - y) * s_ * 1.2) for x, y in pts]
    p = QtGui.QPainter(pm)
    p.setRenderHint(QtGui.QPainter.Antialiasing)
    for i in range(len(q)):
        is_open = R.is_open(r, i)
        pen = QtGui.QPen(pal.color(QtGui.QPalette.Mid) if is_open else pal.color(QtGui.QPalette.WindowText),
                         1.0 if is_open else 3.0)
        if is_open:
            pen.setStyle(QtCore.Qt.DashLine)
        p.setPen(pen)
        p.drawLine(q[i], q[(i + 1) % len(q)])
    p.end()
    return QtGui.QIcon(pm)


def _free_icon(pal):
    """An unfinished room with a corner dot: drawing it yourself."""
    pm = QtGui.QPixmap(64, 48)
    pm.fill(QtCore.Qt.transparent)
    p = QtGui.QPainter(pm)
    p.setRenderHint(QtGui.QPainter.Antialiasing)
    p.setPen(QtGui.QPen(pal.color(QtGui.QPalette.WindowText), 3.0))
    q = [QtCore.QPointF(x, y) for x, y in ((12, 40), (12, 8), (40, 8), (40, 22), (54, 22))]
    for a, b in zip(q, q[1:]):
        p.drawLine(a, b)
    pen = QtGui.QPen(QtGui.QColor(230, 110, 20), 2.0, QtCore.Qt.DashLine)
    p.setPen(pen)
    p.drawLine(q[-1], QtCore.QPointF(54, 40))
    p.setPen(QtCore.Qt.NoPen)
    p.setBrush(QtGui.QColor(40, 120, 220))
    p.drawEllipse(QtCore.QPointF(54, 40), 4, 4)
    p.end()
    return QtGui.QIcon(pm)


def _from_front():
    """3D view from the front, everything in the picture."""
    import view3d
    view3d.at_once("ViewFront", "ViewFit")     # without camera move (speed)


class RoomDialog(QtWidgets.QDialog):

    def __init__(self, parent=None, doc=None):
        super().__init__(parent)
        import FreeCAD
        import planner_push
        import roof_slope as DS
        self.DS = DS
        self.doc = doc or FreeCAD.ActiveDocument
        self.cabinets = planner_push.cabinets(self.doc)
        self._floor_plan = {k.Name: DS.world_floor_plan(k) for k in self.cabinets}
        self._hulls = {k.Name: self._hulls_from(k) for k in self.cabinets}
        self.r = R.read(self.doc)
        self.draft = not R.present(self.r)
        # cut by a slope without going up to the ceiling (D288): as built, and as
        # it would be with the room drawn here
        self._cut_built = self._cut_now()
        self.cut = set(self._cut_built)
        if self.draft:
            from cabinet_feature import STANDARD_DEPTH
            # to the outer edge: a filler at the end stays inside (user 2026-12-18)
            import room_placement
            self.r = R.room_around([room_placement.outer_world_rect(k) for k in self.cabinets],
                                   STANDARD_DEPTH)
        self._first = self.draft
        self.follow = {k.Name: bool(getattr(k, "FollowsRoofSlope", False)) for k in self.cabinets}
        self.selection = None
        # the wall shown large (zoom) or chosen last; without zoom the floor plan
        # at first the one with the most cabinets
        at = [self.wall_from(k) for k in self.cabinets]
        self.middle = max(range(R.count(self.r)), key=lambda i: (at.count(i), -i))
        self._plan_dir = None
        self.zoom = False
        self._at_wall = {}
        self.free_draw = None            # drawing layer "Own shape"
        self.setWindowTitle(_tr("Room"))
        # wider: the values of the chosen item stand on the right (D493)
        self.resize(1580, 880)
        # smaller gets too tight for numbers and buttons (raum_ansichten_check)
        self.setMinimumSize(1270, 720)
        vb = QtWidgets.QVBoxLayout(self)

        self.lbl_help = QtWidgets.QLabel("")
        self.lbl_help.setObjectName("room_help")
        self.lbl_help.setWordWrap(True)
        # fixed height (two lines): another text doesn't push the drawing (user
        # 2026-11-28)
        self.lbl_help.setFixedHeight(2 * self.lbl_help.fontMetrics().lineSpacing() + 4)
        vb.addWidget(self.lbl_help)
        # start shapes as pictures, only while there is no room yet (user 2026-12-19)
        self.shape_row = QtWidgets.QWidget()
        self.shape_row.setObjectName("room_shapes")
        sr = QtWidgets.QHBoxLayout(self.shape_row)
        sr.setContentsMargins(0, 0, 0, 0)
        self.shape_buttons = {}
        names = {"rectangle": _tr("Rectangle"), "l_room": _tr("L-shaped room"),
                 "corner": _tr("Corner"), "single_wall": _tr("Single wall")}
        for key in R.SHAPES:
            tb = QtWidgets.QToolButton()
            tb.setObjectName(f"room_shape_{key}")
            tb.setText(names[key])
            tb.setIcon(_shape_icon(key, tb.palette()))
            tb.setIconSize(QtCore.QSize(64, 48))
            tb.setToolButtonStyle(QtCore.Qt.ToolButtonTextUnderIcon)
            tb.setCheckable(True)
            tb.setAutoRaise(True)
            tb.clicked.connect(lambda _c=False, k=key: self.shape_set(k))
            self.shape_buttons[key] = tb
            sr.addWidget(tb)
        # own shape: draw it wall by wall (user 2026-12-19)
        tb = QtWidgets.QToolButton()
        tb.setObjectName("room_shape_free")
        tb.setText(_tr("Own shape"))
        tb.setToolTip(_tr("Draw the room wall by wall: click the corners, type exact lengths."))
        tb.setIcon(_free_icon(tb.palette()))
        tb.setIconSize(QtCore.QSize(64, 48))
        tb.setToolButtonStyle(QtCore.Qt.ToolButtonTextUnderIcon)
        tb.setAutoRaise(True)
        tb.clicked.connect(self.draw_start)
        self.btn_free = tb
        sr.addWidget(tb)
        sr.addStretch(1)
        vb.addWidget(self.shape_row)
        self.ask = True                  # questions (checks: off)
        self.last_dim_warning = None     # D528
        self.drawing = RoomDrawing(self)
        # on the right the values of the chosen item, always there (D493)
        middle_row = QtWidgets.QHBoxLayout()
        middle_row.addWidget(self.drawing, 1)
        self.part_fields = PartFields(self)
        # one place for both, the drawing must not change its width
        self.side = QtWidgets.QStackedWidget()
        # above it, beside the floor plan: the wall with its cabinets from the front
        self.right = QtWidgets.QWidget()
        rl = QtWidgets.QVBoxLayout(self.right)
        rl.setContentsMargins(0, 0, 0, 0)
        # in the floor plan, bottom right beside the pictures: on into 3D for
        # windows, doors, sockets (user 2026-12-19: at the bottom, at the top and
        # beside the plan it was out of sight); placed by RoomDrawing
        self.btn_3d = QtWidgets.QPushButton(_tr("In 3D: windows, doors, sockets"), self.drawing)
        self.btn_3d.setObjectName("room_details_3d")
        f3 = self.btn_3d.font()
        f3.setBold(True)
        f3.setPointSizeF(f3.pointSizeF() * 1.15)
        self.btn_3d.setFont(f3)
        self.btn_3d.setMinimumHeight(44)
        self.btn_3d.setToolTip(_tr("Applies the room. Then you place windows, doors and sockets "
                                   "by clicking on the wall in 3D."))
        self.lbl_preview = QtWidgets.QLabel("")
        self.lbl_preview.setObjectName("room_preview_title")
        self.preview_small = WallPreview(self)
        rl.addWidget(self.lbl_preview)
        rl.addWidget(self.preview_small, 1)
        rl.addWidget(self.side, 2)
        self.side.addWidget(self.part_fields)
        middle_row.addWidget(self.right)
        # a wall is selected: its slope there instead, its buttons next to it
        self.wall_fields = WallFields(self)
        self.side.addWidget(self.wall_fields)
        self.wall_bar = WallBar(self.drawing)
        b = self.wall_bar
        self.btn_split, self.btn_is_open, self.btn_corner_away = b.split, b.is_open, b.corner
        b.split.clicked.connect(self._split)
        b.offset.clicked.connect(self._offset)
        b.slope.clicked.connect(lambda: self.slope_enter())
        b.is_open.clicked.connect(self._is_open)
        b.view.clicked.connect(lambda: self.show_large(self.wall_selected()))
        b.in_3d.clicked.connect(lambda: self._apply_3d(self.wall_selected()))
        b.corner.clicked.connect(self._corner_away)
        b.inwards.clicked.connect(lambda: self._offset_by(-1.0))
        b.outwards.clicked.connect(lambda: self._offset_by(1.0))
        vb.addLayout(middle_row, 1)

        # the chosen cabinet (4c, D291 a): to a wall, up to the ceiling
        self._old = {}
        self.cabinet_row = QtWidgets.QWidget()
        self.cabinet_row.setObjectName("room_cabinet_row")
        sz = QtWidgets.QHBoxLayout(self.cabinet_row)
        sz.setContentsMargins(0, 0, 0, 0)
        self.lbl_cabinet = QtWidgets.QLabel("")
        self.lbl_cabinet.setObjectName("room_cabinet_name")
        f_ = self.lbl_cabinet.font()
        f_.setBold(True)
        self.lbl_cabinet.setFont(f_)
        sz.addWidget(self.lbl_cabinet)
        sz.addSpacing(12)
        self.cb_ceiling = QtWidgets.QCheckBox(_tr("Up to the ceiling"))
        self.cb_ceiling.setObjectName("room_until_ceiling")
        self.cb_ceiling.toggled.connect(self._ceiling_from_field)
        sz.addWidget(self.cb_ceiling)
        # gap to the ceiling (D487): one value for the whole room, applies to all
        # cabinets that go up to the ceiling
        sz.addSpacing(6)
        sz.addWidget(QtWidgets.QLabel(_tr("Gap to the ceiling")))
        from widgets import MmSpinBox as _SB
        self.sb_clearance = _SB()
        self.sb_clearance.setObjectName("room_clearance")
        self.sb_clearance.setRange(0, 500)
        self.sb_clearance.setSuffix(" mm")
        self.sb_clearance.setToolTip(_tr("This much room all cabinets leave that go up to the ceiling. One "
                                         "value for the whole room."
                                    ))
        self.sb_clearance.valueChanged.connect(lambda v: self.set_(("clearance",), str(v)))
        sz.addWidget(self.sb_clearance)
        sz.addSpacing(12)
        sz.addWidget(QtWidgets.QLabel(_tr("Wall")))
        self.combo_wall = QtWidgets.QComboBox()
        self.combo_wall.setObjectName("room_wall")
        self.combo_wall.currentIndexChanged.connect(self._space_from_fields)
        sz.addWidget(self.combo_wall)
        sz.addSpacing(8)
        self.lbl_distance = QtWidgets.QLabel(_tr("Distance"))
        sz.addWidget(self.lbl_distance)
        self.combo_from = QtWidgets.QComboBox()
        self.combo_from.setObjectName("room_from")
        self.combo_from.addItem(_tr("from the left"), False)
        self.combo_from.addItem(_tr("from the right"), True)
        self.combo_from.currentIndexChanged.connect(self._space_from_fields)
        sz.addWidget(self.combo_from)
        from widgets import MmSpinBox as _SpinBox
        self.sb_distance = _SpinBox()
        self.sb_distance.setObjectName("room_distance")
        self.sb_distance.setRange(0, 20000)
        self.sb_distance.setSuffix(" mm")
        # while typing, place after a short pause, like in the editor (user
        # 2026-11-17: only Apply showed it, and that closed the window)
        self._distance_tick = QtCore.QTimer(self)
        self._distance_tick.setSingleShot(True)
        self._distance_tick.setInterval(400)
        self._distance_tick.timeout.connect(self._space_from_fields)
        self.sb_distance.valueChanged.connect(lambda *_: self._distance_tick.start())
        self.sb_distance.editingFinished.connect(self._distance_now)
        sz.addWidget(self.sb_distance)
        # kitchen island (user 2026-11-19): away from the wall, also turned round
        sz.addSpacing(8)
        self.lbl_from_wall = QtWidgets.QLabel(_tr("from the wall"))
        sz.addWidget(self.lbl_from_wall)
        self.sb_from_wall = _SpinBox()
        self.sb_from_wall.setObjectName("room_from_wall")
        self.sb_from_wall.setRange(0, 20000)
        self.sb_from_wall.setSuffix(" mm")
        self.sb_from_wall.setToolTip(_tr("0: at the wall. More: this far into the room, e.g. for a kitchen island."))
        self.sb_from_wall.valueChanged.connect(lambda *_: self._distance_tick.start())
        self.sb_from_wall.editingFinished.connect(self._distance_now)
        sz.addWidget(self.sb_from_wall)
        self.cb_rotated = QtWidgets.QCheckBox(_tr("Front to the wall"))
        self.cb_rotated.setObjectName("room_rotated")
        self.cb_rotated.setToolTip(_tr("Turned round: the front faces the wall. This way two rows of an island "
                                       "stand back to back."
                                       ))
        self.cb_rotated.toggled.connect(self._space_from_fields)
        sz.addWidget(self.cb_rotated)
        sz.addStretch(1)
        self.cabinet_row.setVisible(False)
        vb.addWidget(self.cabinet_row)
        import wheel
        wheel.mark(self)

        row = QtWidgets.QHBoxLayout()
        self.lbl_error = QtWidgets.QLabel("")
        self.lbl_error.setObjectName("room_error")
        self.lbl_error.setStyleSheet("color: #d04040;")
        row.addWidget(self.lbl_error, 1)
        # what the colours mean (user 2026-11-17)
        def square(color, margin=None):
            r_ = margin or "#777"
            return (f"<span style='background:{color}; border:2px solid {r_};'>"
                    f"&nbsp;&nbsp;&nbsp;&nbsp;</span>")
        self.lbl_legend = QtWidgets.QLabel(
            square("rgba(128,128,128,90)") + " " + _tr("Cabinet") + "&nbsp;&nbsp;&nbsp;"
            + square("rgba(70,130,200,120)") + " " + _tr("up to the ceiling") + "&nbsp;&nbsp;&nbsp;"
            + square("rgba(128,128,128,90)", "rgb(220,120,30)") + " " + _tr("cut by a slope")
            + "&nbsp;&nbsp;&nbsp;" + square("rgba(230,150,60,110)", "rgba(230,150,60,110)") + " " + _tr("Slope"))
        self.lbl_legend.setObjectName("room_legend")
        self.lbl_legend.setTextFormat(QtCore.Qt.RichText)
        row.addWidget(self.lbl_legend)
        vb.addLayout(row)

        bottom = QtWidgets.QHBoxLayout()
        # load a survey from the app (survey_dialog.py, D503: only without a room)
        self._survey_photos = None
        self.btn_survey = QtWidgets.QPushButton(_tr("Load survey"))
        self.btn_survey.setObjectName("room_survey")
        self.btn_survey.setToolTip(_tr("Loads the room from a survey of the app (ZIP or JSON). Only in a file without a room."
                                        ))
        self.btn_survey.clicked.connect(self._survey_load)
        self.btn_delete = QtWidgets.QPushButton(_tr("Delete"))
        self.btn_delete.setObjectName("room_delete")
        self.btn_delete.setToolTip(_tr("Removes the room. The cabinets keep their height."))
        self.btn_delete.clicked.connect(lambda: self.delete(ask=True))
        self.btn_cancel = QtWidgets.QPushButton(_tr("Cancel"))
        self.btn_cancel.setObjectName("room_cancel")
        self.btn_cancel.clicked.connect(self.reject)
        self.btn_apply = QtWidgets.QPushButton(_tr("Apply"))
        self.btn_apply.setObjectName("room_apply")
        self.btn_apply.clicked.connect(self.apply)
        # test (user 2026-12-19): windows, sockets ... by clicking on the wall in 3D
        self.open_3d = False
        self.open_3d_wall = None
        self.btn_3d.clicked.connect(lambda: self._apply_3d())
        for b in (self.btn_survey, self.btn_delete, self.btn_cancel, self.btn_3d, self.btn_apply):
            b.setAutoDefault(False)
            b.setDefault(False)
        # beside a wall instead of Cancel/Apply: only back (user
        # 2026-11-29: Apply closed the whole room)
        self.btn_back = QtWidgets.QPushButton(_tr("Back to the floor plan"))
        self.btn_back.setObjectName("room_back")
        self.btn_back.setAutoDefault(False)
        self.btn_back.clicked.connect(lambda: self.zoom_toggle())
        bottom.addWidget(self.btn_survey)
        bottom.addWidget(self.btn_delete)
        bottom.addStretch(1)
        bottom.addWidget(self.btn_back)
        bottom.addWidget(self.btn_cancel)
        bottom.addWidget(self.btn_apply)
        vb.addLayout(bottom)
        self._state()

    RIGHT, RIGHT_WALL = 400, 270       # width of the right side: floor plan, one wall

    # ── Data ─────────────────────────────────────────────────────────────
    def floor_plan(self, k):
        return self._floor_plan.get(k.Name, [])

    def preview(self, k, view, hull, top_max=None):
        """Outline of a cabinet front/side before Apply rebuilds it: at the bottom
        as built, at the top the ceiling over its floor plan (per place the
        highest ceiling over its depth/width, gap deducted), at most top_max (own
        height if it doesn't go up to the ceiling: then you see the cut corner)."""
        if not R.present(self.r) or len(hull) < 3:
            return None
        g = self.floor_plan(k)
        xs, ys = [p[0] for p in g], [p[1] for p in g]
        x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
        clearance = float(self.r.get("clearance") or 0)
        bottom = min(p[1] for p in hull)
        n = 24
        top = []
        if view == "front":
            for j in range(n + 1):
                x = x0 + (x1 - x0) * j / n
                z = max(R.ceiling_at(self.r, x, y0 + (y1 - y0) * m / 6.0) for m in range(7)) - clearance
                top.append((x, z))
        else:
            for j in range(n + 1):
                y = y0 + (y1 - y0) * j / n
                z = max(R.ceiling_at(self.r, x0 + (x1 - x0) * m / 6.0, y) for m in range(7)) - clearance
                top.append((y, z))
        if top_max is not None:
            top = [(t, min(z, top_max)) for t, z in top]
        return [(top[0][0], bottom)] + top + [(top[-1][0], bottom)]

    def _cut_now(self):
        """Names of the cabinets that reach into a slope of the room drawn here."""
        out = set()
        for k in self.cabinets:
            try:
                if self.DS.free(k, self.r) is not None:
                    out.add(k.Name)
            except Exception:
                pass
        return out

    def shape_old(self, k):
        """The built shape does not show what the room drawn here makes of the
        cabinet (cut by a slope, or no longer)."""
        return bool(getattr(k, "FollowsRoofSlope", False)) or k.Name in self.cut or k.Name in self._cut_built

    def own_top_edge(self, k, hull):
        """Top (world) of a cabinet with its own height."""
        h = float(getattr(k, "CustomHeight", 0) or 0) or float(k.Height)
        bottom = min(p[1] for p in hull) if hull else 0.0
        import worktop
        return bottom + h + self.DS.bottom_z(k) + self.DS.strip_top(k) + worktop.thickness(k)

    def hull(self, k, plane):
        """Outline of the cabinet from the front ("xz") or from the side ("yz"),
        from its real parts (D279: the cut under the ceiling)."""
        return self._hulls.get(k.Name, {}).get(plane, [])

    def _hulls_from(self, k):
        import planner_push
        import contour
        pts = []
        parts = []
        try:
            for o in planner_push.export_objects(self.doc, k):
                tp = [(v.Point.x, v.Point.y, v.Point.z) for v in o.Shape.Vertexes]
                pts += tp
                if tp:
                    parts.append(tp)
        except Exception:
            pts = []
            parts = []
        if not pts:
            x0, x1, y0, y1 = self.DS.world_rect(k)
            z0 = float(k.getGlobalPlacement().Base.z) if hasattr(k, "getGlobalPlacement") else 0.0
            z1 = z0 + float(k.Height) + self.DS.bottom_z(k)
            pts = [(x, y, z) for x in (x0, x1) for y in (y0, y1) for z in (z0, z1)]
        out = {"xz": contour.hull([(x, z) for x, _y, z in pts]),
               "yz": contour.hull([(y, z) for _x, y, z in pts]),
               # the points per part: outline from every wall (D481)
               "parts": parts or [pts]}
        # real outline: union of the hulls of the single parts (the hull of the
        # whole cabinet made e.g. a sloped top with a strip on top, user 2026-11-17)
        for eb, (i, j) in (("xz", (0, 2)), ("yz", (1, 2))):
            path = QtGui.QPainterPath()
            for tp in parts:
                hu = contour.hull([(p[i], p[j]) for p in tp])
                if len(hu) >= 3:
                    q = QtGui.QPainterPath()
                    q.addPolygon(QtGui.QPolygonF([QtCore.QPointF(a, b) for a, b in hu]))
                    q.closeSubpath()
                    path = path.united(q)
            outline = path.simplified().toFillPolygon()
            if outline.count() >= 3:
                out[eb + "_outline"] = [(outline.at(m).x(), outline.at(m).y()) for m in range(outline.count())]
        return out

    def z_top(self, k):
        """Highest point of the cabinet (world)."""
        return max((p[2] for tp in self._hulls.get(k.Name, {}).get("parts", []) for p in tp), default=0.0)

    def outline_at_wall(self, k, j):
        """(distance to the wall, outline [(s, z)]) of the cabinet seen from wall j,
        None if it doesn't stand in front of it (D481)."""
        key = (k.Name, j)
        if key in self._at_wall:
            return self._at_wall[key]
        import contour
        out = None
        g = self.floor_plan(k)
        l = R.wall_length(self.r, j)
        if g:
            sd = [R.on_wall_from(self.r, j, x, y) for x, y in g]
            s0, s1 = min(p[0] for p in sd), max(p[0] for p in sd)
            d0, d1 = min(p[1] for p in sd), max(p[1] for p in sd)
            # in front of the wall, not too far into the room (an island stands free)
            if d1 > -1.0 and d0 < 1200.0 and s1 > 1.0 and s0 < l - 1.0:
                path = QtGui.QPainterPath()
                for tp in self._hulls.get(k.Name, {}).get("parts", []):
                    hu = contour.hull([(R.on_wall_from(self.r, j, p[0], p[1])[0], p[2]) for p in tp])
                    if len(hu) >= 3:
                        q = QtGui.QPainterPath()
                        q.addPolygon(QtGui.QPolygonF([QtCore.QPointF(a, b) for a, b in hu]))
                        q.closeSubpath()
                        path = path.united(q)
                around = path.simplified().toFillPolygon()
                if around.count() >= 3:
                    out = (d0, [(around.at(m).x(), around.at(m).y()) for m in range(around.count())])
        self._at_wall[key] = out
        return out

    def preview_wall(self, k, j, outline, top_max=None):
        """Outline of a cabinet seen from wall j before Apply rebuilds it: at the
        bottom as built, at the top the ceiling over its floor plan (per place
        the highest over its depth, gap deducted), at most top_max."""
        g = self.floor_plan(k)
        if not R.present(self.r) or len(outline) < 3 or len(g) < 4:
            return None
        clearance = float(self.r.get("clearance") or 0)
        bottom = min(p[1] for p in outline)
        points = []
        for a in range(17):
            for b in range(7):
                u_, v_ = a / 16.0, b / 6.0
                x = (1 - u_) * (1 - v_) * g[0][0] + u_ * (1 - v_) * g[1][0] + u_ * v_ * g[2][0] + (1 - u_) * v_ * g[3][0]
                y = (1 - u_) * (1 - v_) * g[0][1] + u_ * (1 - v_) * g[1][1] + u_ * v_ * g[2][1] + (1 - u_) * v_ * g[3][1]
                points.append((R.on_wall_from(self.r, j, x, y)[0], R.ceiling_at(self.r, x, y) - clearance))
        s0, s1 = min(p[0] for p in points), max(p[0] for p in points)
        n = 16
        compartments = [None] * (n + 1)
        for t, z in points:
            i = int(round((t - s0) / max(s1 - s0, 1e-9) * n))
            compartments[i] = z if compartments[i] is None else max(compartments[i], z)
        top = [(s0 + (s1 - s0) * i / n, z) for i, z in enumerate(compartments) if z is not None]
        if top_max is not None:
            top = [(t, min(z, top_max)) for t, z in top]
        if len(top) < 2:
            return None
        return [(top[0][0], bottom)] + top + [(top[-1][0], bottom)]

    def outline(self, k, plane):
        """The real outline (union of the parts), else the hull."""
        h = self._hulls.get(k.Name, {})
        return h.get(plane + "_outline") or h.get(plane, [])

    def _new(self, r):
        if any(r.get(k_) != self.r.get(k_) for k_ in ("origin", "rotation", "lengths", "angle")):
            self._at_wall = {}
        import wall_items
        # measured sides (D521): wall, height or slope changed -> the items' helper
        # values again
        r = wall_items.match(r)
        self.r = r
        self.draft = False
        self._state()

    def set_(self, key, text):
        """A number from the drawing (also for checks)."""
        try:
            v = float(str(text).replace(",", "."))
        except ValueError:
            return
        r = self.r
        kind = key[0]
        n = R.count(r)
        if kind == "cut":
            # typed while splitting: from the left or right corner of the wall
            self.split_at(key[1], R.wall_length(r, key[1]) - v if key[2] else v)
            return
        if kind == "length":
            if key[1] >= n - 1 or v < R.MIN_WALL:
                return
            r = R.set_length(r, key[1], v)
        elif kind == "angle":
            if not (1 <= key[1] <= n - 2) or not (1.0 <= v <= 359.0):
                return
            r = R.set_angle(r, key[1], v)
        elif kind == "ceiling":
            if v <= 0:
                return
            r = dict(r, ceiling_height=v)
        elif kind == "clearance":
            r = dict(r, clearance=max(0.0, v))
        elif kind == "wt" and len(key) == 6 and key[3] == "m":
            # measured side (D521): ("wt", wall, id, "m", axis, key)
            if v < 0:
                return
            warning = self.wall_item_dim(key[1], key[2], key[4], key[5], v)
            if warning:
                self._dim_warning(key[1], warning)
            return
        elif kind == "wt":
            self._wt_number(key[1], key[2], key[3], v)
            return
        else:
            i = str(key[1])
            s = dict((r.get("slopes") or {}).get(i) or R.SLOPE_STANDARD)
            if kind == "s_wall":
                s["wall_height"] = v
            elif kind == "s_height":
                s["height_distance"] = v
            elif kind == "s_distance":
                if v <= 0:
                    return
                s["distance"] = v
            elif kind == "s_incline":
                if not (0.0 <= v < 80.0):
                    return
                s = R.with_incline(s, v)
            r = dict(r, slopes=dict(r.get("slopes") or {}, **{i: s}))
        self._new(r)

    def button(self, action, i):
        sch = dict(self.r.get("slopes") or {})
        if action == "slope_extra":
            if R.is_open(self.r, i):
                return
            sch[str(i)] = dict(R.SLOPE_STANDARD)
            # chosen right away: its numbers stand there at once (user 2026-11-28)
            self.selection = ("slope", i)
        elif action == "slope_away":
            sch.pop(str(i), None)
            if self.selection == ("slope", i):
                self.selection = ("wall", i)
        self._new(dict(self.r, slopes=sch))

    def select(self, what):
        # cabinet chosen, then a wall: it stands there (4c)
        if what and what[0] == "wall" and self.selection and self.selection[0] == "cabinet":
            k = self.cabinet(self.selection[1])
            if k is not None and self.wall_from(k) == what[1]:
                return      # already stands there
            if k is not None and getattr(k, "AttachedTo", None) is None:
                import room_placement
                self.space_change(k.Name, wall=what[1] + 1,
                                   distance=room_placement.distance_from_location(self.r, what[1], k), from_right=False)
                return
        if not what:
            self.selection = None
        elif what[0] == "wall_item":
            self.selection = ("wall_item", what[1], what[2])
        else:
            self.selection = (what[0], what[1])
        if self.wall_selected() is not None and not self.zoom:
            self.middle = self.wall_selected()      # new items go there
        elif self.selection and self.selection[0] == "cabinet" and not self.zoom:
            # the front view shows the wall it stands at
            w = self.wall_from(self.cabinet(self.selection[1]))
            self.middle = self.middle if w is None else w
        self._state()
        self._row_load()

    def wall_selected(self):
        """The selected wall, also if its slope is selected."""
        return self.selection[1] if self.selection and self.selection[0] in ("wall", "slope") else None

    def slope_enter(self):
        """Slope at the selected wall: create it if needed, then type (user
        2026-12-16: easy to enter)."""
        i = self.wall_selected()
        if i is None or R.is_open(self.r, i):
            return
        if str(i) not in (self.r.get("slopes") or {}):
            self.button("slope_extra", i)
        self.select(("slope", i))
        self.wall_fields.start()

    # ── Chosen cabinet (4c) ──────────────────────────────────────────────
    def cabinet(self, name):
        return next((k for k in self.cabinets if k.Name == name), None)

    def wall_from(self, k):
        w = int(getattr(k, "RoomWall", 0) or 0)
        return w - 1 if 1 <= w <= R.count(self.r) else None

    def _row_load(self):
        k = self.cabinet(self.selection[1]) if self.selection and self.selection[0] == "cabinet" else None
        self.cabinet_row.setVisible(k is not None)
        if k is None:
            return
        hangs = getattr(k, "AttachedTo", None) is not None
        names = [_tr("Free")] + [R.wall_name(self.r, i, _tr) for i in range(R.count(self.r))]
        w = self.wall_from(k)
        for wd in (self.cb_ceiling, self.combo_wall, self.combo_from, self.sb_distance,
                   self.sb_from_wall, self.cb_rotated):
            wd.blockSignals(True)
        self.lbl_cabinet.setText(k.Label)
        self.cb_ceiling.setChecked(self.follow.get(k.Name, False))
        self.sb_clearance.blockSignals(True)
        self.sb_clearance.setValue(int(round(float(self.r.get("clearance") or 0))))
        self.sb_clearance.blockSignals(False)
        self.combo_wall.clear()
        self.combo_wall.addItems(names)
        self.combo_wall.setCurrentIndex(0 if w is None else w + 1)
        self.combo_from.setCurrentIndex(1 if bool(getattr(k, "RoomFromRight", False)) else 0)
        self.sb_distance.setValue(int(round(float(getattr(k, "RoomDistance", 0) or 0))))
        self.sb_from_wall.setValue(int(round(float(getattr(k, "RoomFromWall", 0) or 0))))
        self.cb_rotated.setChecked(bool(getattr(k, "RoomTurned", False)))
        for wd in (self.cb_ceiling, self.combo_wall, self.combo_from, self.sb_distance,
                   self.sb_from_wall, self.cb_rotated):
            wd.blockSignals(False)
        at = w is not None and not hangs
        self.combo_wall.setEnabled(not hangs)
        self.combo_wall.setToolTip(_tr("Hangs on a neighbour: the run decides the position.") if hangs else "")
        for wd in (self.lbl_distance, self.combo_from, self.sb_distance,
                   self.lbl_from_wall, self.sb_from_wall, self.cb_rotated):
            wd.setEnabled(at)

    def _distance_now(self):
        if self._distance_tick.isActive():
            self._distance_tick.stop()
            self._space_from_fields()

    def _ceiling_from_field(self, at):
        if self.selection and self.selection[0] == "cabinet":
            self.follow[self.selection[1]] = bool(at)
            self._state()

    def _space_from_fields(self, *_):
        if not (self.selection and self.selection[0] == "cabinet"):
            return
        k = self.cabinet(self.selection[1])
        w = self.combo_wall.currentIndex()
        distance = float(self.sb_distance.value())
        if k is not None and w > 0 and self.wall_from(k) != w - 1:
            # new wall: as close as possible to the current position
            import room_placement
            distance = room_placement.distance_from_location(self.r, w - 1, k)
            if bool(self.combo_from.currentData()):
                distance = max(0.0, R.wall_length(self.r, w - 1) - distance - float(k.Width))
        self.space_change(self.selection[1], wall=w, distance=distance,
                           from_right=bool(self.combo_from.currentData()),
                           from_wall=float(self.sb_from_wall.value()), rotated=self.cb_rotated.isChecked())

    def space_change(self, name, wall=None, distance=None, from_right=None, new_build=True,
                      from_wall=None, rotated=None):
        """Place the cabinet right away (preview in the file; Cancel puts
        everything back). rebuild=False while dragging: only the position."""
        import room_placement
        k = self.cabinet(name)
        if k is None:
            return
        self._remember(k)
        if wall is not None and int(k.RoomWall) != int(wall):
            k.RoomWall = int(wall)
        if distance is not None and abs(float(k.RoomDistance) - float(distance)) > 0.01:
            k.RoomDistance = float(distance)
        if from_right is not None and bool(k.RoomFromRight) != bool(from_right):
            k.RoomFromRight = bool(from_right)
        if from_wall is not None and abs(float(k.RoomFromWall) - float(from_wall)) > 0.01:
            k.RoomFromWall = float(from_wall)
        if rotated is not None and bool(k.RoomTurned) != bool(rotated):
            k.RoomTurned = bool(rotated)
        room_placement.places(self.doc, k, self.r)
        if new_build:
            self.doc.recompute()
            self._hulls[name] = self._hulls_from(k)
            try:
                # built with the room in the file, not with the one drawn here
                if self.DS.free(k) is not None:
                    self._cut_built.add(name)
                else:
                    self._cut_built.discard(name)
            except Exception:
                pass
        self._floor_plan[name] = self.DS.world_floor_plan(k)
        self._at_wall = {s_: v for s_, v in self._at_wall.items() if s_[0] != name}
        self.selection = ("cabinet", name)
        self._row_load()
        self._state()

    def _back(self):
        """Cancel: every cabinet moved here back as before."""
        if not self._old:
            return
        import cabinet_run as KF
        import child_objects as KO
        for name, (pl, w, start, vr, vw, gd) in self._old.items():
            k = self.cabinet(name)
            if k is None:
                continue
            k.RoomWall, k.RoomDistance, k.RoomFromRight = w, start, vr
            k.RoomFromWall, k.RoomTurned = vw, gd
            KF._sync_active["value"] = True
            try:
                KO.place_cabinet_complete(self.doc, k, pl)
                KF.apply_chain_from(self.doc, k)
            finally:
                KF._sync_active["value"] = False
        self._old = {}
        self.doc.recompute()

    def done(self, r):
        super().done(r)
        # afterwards always from the front, the whole room in the picture (user
        # 2026-11-29: the view stood skewed and small)
        QtCore.QTimer.singleShot(0, _from_front)

    def reject(self):
        if self.drawing.cutting():
            self.split_cancel()
            return
        # Esc in the large view: close only that
        if self.zoom:
            self.zoom_toggle()
            return
        self._back()
        super().reject()

    def showEvent(self, ev):
        import room_placement
        room_placement.quiet["value"] = True
        super().showEvent(ev)

    def hideEvent(self, ev):
        import room_placement
        room_placement.quiet["value"] = False
        super().hideEvent(ev)

    def follow_toggle(self, name):
        self.follow[name] = not self.follow.get(name, False)
        self._state()

    def _split(self):
        """Asks in the floor plan for the new corner; again: cancels."""
        if self.drawing.cutting():
            self.split_cancel()
            return
        self.zoom = False
        self._state()
        self.drawing.cut_start(self.wall_selected())
        self.drawing.place_bar()
        self.lbl_help.setText(_tr("Click in the floor plan where the new corner goes. Or point at the wall and type "
                                  "the length from the nearer corner, then Enter. Esc cancels."))

    def split_cancel(self):
        self._state()

    def split_at(self, i, at):
        """New corner on wall i, at mm from its left corner. The piece for a niche
        stays selected, so it can be offset right away."""
        l = R.wall_length(self.r, i)
        if not (R.MIN_WALL - 0.01 <= at <= l - R.MIN_WALL + 0.01):
            self._state()
            self.lbl_error.setText(_tr("Each piece must be at least {0} mm long.").format(f"{R.MIN_WALL:.0f}"))
            return
        self._wall_renumber(R.wall_numbers_split(R.count(self.r), i))
        for k in self.cabinets:
            if self.wall_from(k) == i:
                self._cabinet_split(k, i, at, l)
        r = R.wall_split(self.r, i, at)
        # a piece between two straight corners (second split), else the shorter one
        n = R.count(r)
        straight = [abs(w - 180.0) < 0.1 for w in R.inner_angle(r)]
        piece = min((i, i + 1), key=lambda j: (not (straight[j] and straight[(j + 1) % n]), R.wall_length(r, j)))
        self._new(r)
        self.selection = ("wall", piece)
        self.middle = piece
        self._state()

    def _cabinet_split(self, k, i, at, l):
        """The cabinet stays where it is: behind the new corner it belongs to the
        new wall, the distance counts from the new corner."""
        right, d, b = bool(k.RoomFromRight), float(k.RoomDistance), float(k.Width)
        left = l - d - b if right else d
        if left >= at - 0.5:
            self._remember(k)
            k.RoomWall = i + 2
            if not right:
                k.RoomDistance = max(0.0, left - at)
        elif right:
            self._remember(k)
            if at - left - b >= 0.0:
                k.RoomDistance = at - left - b
            else:
                # stands across the corner: only from the left it keeps its place
                k.RoomFromRight = False
                k.RoomDistance = max(0.0, left)

    def _is_open(self):
        i = self.wall_selected()
        if i is None:
            return
        self.selection = ("wall", i)
        self._new(R.set_open(self.r, i, not R.is_open(self.r, i)))
        self._state()

    def _corner_away(self):
        if self.selection and self.selection[0] == "corner" and R.count(self.r) > 3:
            k = self.selection[1]
            self.selection = None
            i = (k - 1) % R.count(self.r)
            self._wall_renumber(R.wall_numbers_corner_away(R.count(self.r), i))
            self._new(R.corner_remove(self.r, i))

    def _offset(self):
        """Asks for the distance, in the bar at the wall."""
        self.wall_bar.ask_distance(self.wall_bar.offset.isChecked())
        self.drawing.place_bar()

    def _offset_by(self, sign):
        i = self.wall_selected()
        v = float(self.wall_bar.distance.value())
        if i is not None and v > 0:
            self.offset(i, sign * v)

    def offset(self, i, depth):
        """Push wall i outwards (plus) or inwards (minus)."""
        if abs(depth) < 0.5:
            return
        r, numbers = R.wall_offset(self.r, i, depth)
        f = R.error(r)
        if f:
            self._state()
            self.lbl_error.setText(_tr(f))
            return
        self._wall_renumber(numbers)
        self._new(r)
        self.selection = ("wall", numbers[i])
        self.middle = numbers[i]
        self._state()

    def _wall_renumber(self, numbers):
        """Cabinets at a wall keep their wall when the numbers shift (split, corner
        away, offset)."""
        self.middle = numbers.get(self.middle % R.count(self.r), self.middle)
        for k in self.cabinets:
            w = int(getattr(k, "RoomWall", 0) or 0)
            if w <= 0 or (w - 1) not in numbers:
                continue
            new = numbers[w - 1] + 1
            if new != w:
                self._remember(k)
                k.RoomWall = new

    def _remember(self, k):
        """Where the cabinet stood when the window opened, for Cancel."""
        if k.Name not in self._old:
            self._old[k.Name] = (k.Placement.copy(), int(k.RoomWall), float(k.RoomDistance),
                                 bool(k.RoomFromRight), float(k.RoomFromWall), bool(k.RoomTurned))

    def shape_set(self, key):
        """Start shape (user 2026-12-19): the draft becomes that shape, its
        outer size and the back left corner stay."""
        self.r = R.start_shape(self.r, key)
        self.selection = None
        self._at_wall = {}
        self.middle = 0
        self._state()

    def draw_start(self):
        """Own shape (user 2026-12-19): a drawing layer over the floor plan."""
        import room_draw_view
        self.free_draw = room_draw_view.FreeDraw(self)
        self.shape_row.setEnabled(False)

    def draw_done(self, r):
        """From the drawing layer: the drawn room, or None (cancelled)."""
        self.free_draw = None
        self.shape_row.setEnabled(True)
        if r is None:
            return
        import wall_items
        self.r = wall_items.match(r)
        self.selection = None
        self._at_wall = {}
        self.middle = 0
        self._state()

    def _state(self):
        no_room = not R.present(R.read(self.doc))
        self.shape_row.setVisible(no_room and not self.zoom)
        now = R.shape_of(self.r)
        for k_, tb in self.shape_buttons.items():
            tb.setChecked(k_ == now)
        f = R.error(self.r)
        self.lbl_error.setText(_tr(f) if f else "")
        self.btn_apply.setEnabled(not f)
        self.btn_3d.setEnabled(not f)
        self.btn_split.setChecked(False)
        self.wall_bar.ask_distance(False)
        self.btn_delete.setEnabled(R.present(R.read(self.doc)))
        self.btn_survey.setEnabled(not R.present(R.read(self.doc)))
        self.cut = self._cut_now()
        large = bool(self.zoom)
        self.right.setFixedWidth(self.RIGHT_WALL if large else self.RIGHT)
        self.lbl_preview.setText(f"<b>{view_title(self.r, self.middle % R.count(self.r))}</b>")
        for w in (self.lbl_preview, self.preview_small):
            w.setVisible(not large)
        self.btn_back.setVisible(large)
        for b in (self.btn_survey, self.btn_delete, self.btn_cancel, self.btn_apply):
            b.setVisible(not large)
        self.drawing.place_3d_button()
        t_ = None
        if self.selection and self.selection[0] == "wall_item":
            t_ = self.wall_item(self.selection[1], self.selection[2])
            if t_ is None:
                self.selection = None
        self.part_fields.show(self.selection[1] if t_ is not None else None, t_)
        self.wall_fields.show_wall(self.wall_selected())
        self.side.setCurrentWidget(self.part_fields if self.wall_selected() is None else self.wall_fields)
        if self.draft:
            self.lbl_help.setText(_tr("No room yet. Pick a shape, then click a number, type the value, Enter. "
                                      "Apply creates the room."))
        else:
            self.lbl_help.setText(_tr("Only to look at. Windows, doors, slopes and the room height are changed "
                                      "\u201eIn 3D\u201c. Click beside the wall: back to the floor plan.") if self.zoom else
                                  _tr("Click a wall: its buttons appear next to it. Drag a wall: it moves into the "
                                      "room or outwards. Click a number, type the value, Enter. Click a cabinet, "
                                      "then a wall: it stands with its back against it."))
        self.drawing.new_plan()
        self.preview_small.new_plan()

    # ── Views (D481) ─────────────────────────────────────────────────────
    def plan_direction(self):
        """Direction that runs to the right in the floor plan: the first wall when
        the window opened. It stays, also when walls are split or removed."""
        if self._plan_dir is None:
            self._plan_dir = R.wall_normal(self.r, 0)[1]
        return self._plan_dir

    def middle_set(self, j):
        self.middle = int(j) % R.count(self.r)
        self._state()

    def zoom_toggle(self):
        """The wall <-> the floor plan."""
        self.zoom = not self.zoom
        self._state()

    def show_large(self, j):
        """This wall alone and large (D484)."""
        self.middle = int(j) % R.count(self.r)
        self.zoom = True
        self.drawing.setFocus()
        self.selection = None       # a selected cabinet must not move to this wall
        self.select(("wall", self.middle))

    # ── Windows, doors, sockets, water (D472, D477) ──────────────────────
    def wall_item(self, j, tid):
        import wall_items
        return next((t for t in wall_items.at_wall(self.r, j) if t.get("id") == tid), None)

    def wall_item_extra(self, j, t):
        import wall_items
        if R.is_open(self.r, j) and t.get("kind") not in wall_items.ALSO_IS_OPEN:
            # open wall (D538): there is no wall there
            self.lbl_error.setText(_tr("An open wall has no windows, doors or sockets."))
            self.drawing.update()
            return
        self.selection = ("wall_item", j, t["id"])
        self.middle = int(j)
        self.drawing.setFocus()
        self._new(wall_items.set_(self.r, j, wall_items.at_wall(self.r, j) + [t]))

    def wall_item_change(self, j, tid, **values):
        import wall_items
        t = self.wall_item(j, tid)
        if t is not None and t.get("kind") == "beam_down":
            # skewed (D496): the other end only if it is really different; a straight
            # beam stays straight with the new distance
            if "distance2" in values and t.get("distance2") is None \
                    and abs(float(values["distance2"]) - float(t.get("distance", 0) or 0)) < 0.5:
                values.pop("distance2")
            if "distance" in values and "distance2" not in values and t.get("distance2") is not None \
                    and abs(wall_items.offset(t)) < 0.5:
                values["distance2"] = values["distance"]
        if not values:
            return
        # changed directly (drag, number in the view): the measured sides get the
        # new values, their keys stay (D526)
        parts = [wall_items.follow(self.r, j, dict(t_, **values)) if t_.get("id") == tid else t_
                 for t_ in wall_items.at_wall(self.r, j)]
        self._new(wall_items.set_(self.r, j, parts))

    def wall_item_dim(self, j, tid, axis, key, value):
        """A measured value (left/width/right, floor/height/ceiling, D525): it and
        the one typed last before it apply. -> warning or None (the three don't
        add up, D528)."""
        import wall_items
        t = self.wall_item(j, tid)
        if t is None:
            return None
        new_t, warning = wall_items.dim_set(self.r, j, t, axis, key, value)
        parts = [new_t if t_.get("id") == tid else t_ for t_ in wall_items.at_wall(self.r, j)]
        self._new(wall_items.set_(self.r, j, parts))
        return warning

    def wall_item_away(self, j, tid):
        import wall_items
        parts = [t for t in wall_items.at_wall(self.r, j) if t.get("id") != tid]
        if self.selection and self.selection[0] == "wall_item" and self.selection[2] == tid:
            self.selection = None
        self._new(wall_items.set_(self.r, j, parts))

    def _wt_number(self, j, tid, field, v):
        """A number on the chosen wall item (dims in the view)."""
        import wall_items
        t = self.wall_item(j, tid)
        if t is None or v < 0:
            return
        s0, s1, z0, z1 = wall_items.range_(t, self.r)
        edge = t["kind"] not in wall_items.MIDDLE
        l = R.wall_length(self.r, j)
        if field == "rest":
            values = {"distance": l - v - ((s1 - s0) if edge else 0.0)}
        elif field in ("width", "height") and v <= 0:
            return
        elif field in ("distance", "distance2", "width", "height", "sill", "bottom", "from_wall"):
            values = {field: v}
        else:
            return
        self.wall_item_change(j, tid, **values)

    def wall_item_values(self, j, tid, values):
        """Values from the fields on the right (D493); the direction of beam and
        pipe turns or switches the kind."""
        import wall_items
        t = self.wall_item(j, tid)
        if t is None:
            return
        values = dict(values)
        direction = values.pop("direction", None)
        if direction is not None and t.get("kind") == "beam_down":
            if direction != t.get("direction", "across"):
                new_t = wall_items.beam_rotate(self.r, j, dict(t, **values), direction)
                parts = [new_t if x.get("id") == tid else x for x in wall_items.at_wall(self.r, j)]
                self._new(wall_items.set_(self.r, j, parts))
                return
        elif direction is not None:
            # pipe switched (D489): new kind, same id and position
            new_t = wall_items.direction_switch(dict(t, **values), direction)
            if new_t.get("kind") != t.get("kind"):
                parts = [new_t if x.get("id") == tid else x for x in wall_items.at_wall(self.r, j)]
                self._new(wall_items.set_(self.r, j, parts))
                return
        if any(t.get(k) != v for k, v in values.items()):
            self.wall_item_change(j, tid, **values)

    def _dim_warning(self, j, w):
        """D528: the three values don't add up. Note; where possible, set the wall
        (or the flat ceiling) to the sum."""
        self.last_dim_warning = w
        if not getattr(self, "ask", True):
            return
        n = R.count(self.r)
        if w["axis"] == "x":
            text = _tr("Left + width + right = {0} mm. The wall is {1} mm long ({2} mm difference).")
            works = j < n - 1          # the last wall follows from the others
        else:
            text = _tr("Floor + height + ceiling = {0} mm. The ceiling is {1} mm high there ({2} mm difference).")
            works = not (self.r.get("slopes") or {})
        text = text.format(f"{w['sum']:.0f}", f"{w['expected']:.0f}", f"{w['difference']:+.0f}")
        text += " " + _tr("The two values typed last count.")
        if not works:
            QtWidgets.QMessageBox.information(self, _tr("Dimensions do not fit"), text)
            return
        ask = (_tr("Change the wall to {0} mm?") if w["axis"] == "x" else _tr("Change the room height to {0} mm?")).format(
            f"{w['sum']:.0f}")
        a = QtWidgets.QMessageBox.question(self, _tr("Dimensions do not fit"), text + "\n\n" + ask)
        if a != QtWidgets.QMessageBox.Yes:
            return
        if w["axis"] == "x":
            self._new(R.set_length(self.r, j, w["sum"]))
        else:
            self._new(dict(self.r, ceiling_height=float(w["sum"])))

    def wall_item_repeat(self, j, tid, count, distance):
        """D494: count - 1 copies, each distance further; each on its own."""
        import wall_items
        t = self.wall_item(j, tid)
        if t is None:
            return
        self._new(wall_items.set_(self.r, j, wall_items.at_wall(self.r, j) + wall_items.repeat(t, count, distance)))

    # ── Buttons ──────────────────────────────────────────────────────────
    def _survey_load(self):
        import survey_dialog
        survey_dialog.load(self)

    def _all_new(self):
        for k in self.cabinets:
            k.touch()
        # the room in 3D (step 3): build, rebuild or remove
        import room3d
        room3d.update(self.doc)
        # cabinets at a wall follow when the wall has moved (step 4)
        import room_placement
        room_placement.all_places(self.doc)
        self.doc.recompute()
        # open cabinet editor: show/hide the wall row
        import cabinet_editor
        cabinet_editor.room_changed()

    def apply(self):
        self._distance_now()
        if R.error(self.r):
            return
        # photos of a loaded survey next to the file
        if self._survey_photos:
            import survey_dialog
            survey_dialog.photos_store(self)
        # D294 (user 2026-11-17): Apply also creates the unchanged proposal (before
        # D266: only after an input)
        R.write(self.doc, self.r)
        if self._first:
            # first room: cabinets with their back at a wall stand at it (user 2026-12-18)
            import room_placement
            room_placement.at_wall_first(self.doc, self.r)
        for k in self.cabinets:
            if bool(k.FollowsRoofSlope) != self.follow.get(k.Name, False):
                k.FollowsRoofSlope = self.follow.get(k.Name, False)
        self._all_new()
        # cabinets onto a step or down from it (user 2026-12-20)
        import room_floor
        if room_floor.follow(self.doc, self.r):
            self.doc.recompute()
        self._wall_items_check()
        self.accept()

    def _apply_3d(self, wall=None):
        """Apply, then the 3D panel opens (commands.CmdRoofSlope), looking at
        the wall if one is given."""
        self.open_3d = True
        self.open_3d_wall = wall
        self.apply()
        if self.result() != QtWidgets.QDialog.Accepted:
            self.open_3d = False

    def _wall_items_check(self, ask=True):
        """After Apply (D472): sockets/water behind cabinets -> offer a cut-out in
        the back panel; report cabinets in front of windows/doors.
        -> (created, warnings)."""
        import FreeCAD
        import wall_items_cabinet as WK
        created = 0
        try:
            vs = WK.suggestions(self.doc, self.r)
        except Exception as e:
            FreeCAD.Console.PrintWarning(_tr("[Room] Cut-outs for sockets: {0}").format(e) + "\n")
            vs = []
        if vs:
            yes = not ask or QtWidgets.QMessageBox.question(
                self, _tr("Cut-outs in the back panel"),
                _tr("There is a socket or a water connection behind these cabinets:") + "\n"
                + "\n".join(t for _k, _e, t in vs) + "\n\n"
                + _tr("Cut cut-outs into the back panels?")) == QtWidgets.QMessageBox.Yes
            if yes:
                created = WK.create(vs)
                self.doc.recompute()
        warn = []
        try:
            import wall_items
            warn = [_tr("{0} on wall {1} does not lie fully on the wall.").format(
                _tr(wall_items.text(t)), R.wall_name(self.r, i, _tr)) for i, t in wall_items.outside(self.r)]
            warn += WK.overlap_texts(self.r)
            warn += WK.warnings(self.doc, self.r)
            warn += WK.notes(self.doc, self.r)
        except Exception as e:
            FreeCAD.Console.PrintWarning(_tr("[Room] Check windows/doors: {0}").format(e) + "\n")
        for w in warn:
            FreeCAD.Console.PrintMessage(_tr("[Room] {0}").format(w) + "\n")
        if warn and ask:
            QtWidgets.QMessageBox.information(self, _tr("Windows and doors"), "\n".join(warn))
        return created, warn

    def delete(self, ask=True):
        if ask:
            a = QtWidgets.QMessageBox.question(
                self, _tr("Delete room"),
                _tr("Delete the room with walls and slopes? The cabinets keep their height."))
            if a != QtWidgets.QMessageBox.Yes:
                return
        R.delete(self.doc)
        for k in self.cabinets:
            if bool(getattr(k, "FollowsRoofSlope", False)):
                # D262: the height stays (not the own one from before, D289)
                if hasattr(k, "CustomHeight"):
                    k.CustomHeight = 0
                k.FollowsRoofSlope = False
        self._all_new()
        self.accept()
