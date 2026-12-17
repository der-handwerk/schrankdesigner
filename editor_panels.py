"""
editor_panels.py - the cabinet editor's own panels (editor rebuild step 3,
2026-11-30): interior tree, connector drawing and cut-out list.

They keep their own state while the user works and hand it to the model as
JSON (InteriorData, ConnectorOverrides, CutOuts); the model writes it like
every other value. Their context (inner sizes, drawer and door values)
comes from the model, so they always follow what the user just typed.
"""
import json

from PySide6 import QtWidgets

import cabinet_depth
import i18n

_tr = i18n.translator("editor_panels")

JSON_PROPS = ("InteriorData", "ConnectorOverrides", "CutOuts")


class _ReadProxy:
    """Read-only stand-in for the builders: every property from the real
    cabinet, except the given overrides (e.g. the interior tree not saved
    yet). Never writes, so a live preview can't touch the cabinet."""

    def __init__(self, base, overrides):
        self._base = base
        self._overrides = overrides

    def __getattr__(self, name):
        if name in self._overrides:
            return self._overrides[name]
        return getattr(self._base, name)


def inner_sizes(get):
    """(inner width, inner height, inner depth) from the values get(prop),
    like the builder's inner space (rails.zone: flat rails limit it like a
    panel, standing ones by their width)."""
    import types
    import rails
    b, h = float(get("Width")), float(get("Height"))
    sl = float(get("LeftSideThickness")) if get("LeftSideKind") == "board" else 0.0
    sr = float(get("RightSideThickness")) if get("RightSideKind") == "board" else 0.0
    lw = b - sl - sr
    lt = cabinet_depth.clear_depth(float(get("Depth")), float(get("BackPanelThickness")),
                                  get("BackPanelConstruction"), float(get("BackPanelInset")))
    fields = types.SimpleNamespace(
        CabinetThickness=float(get("TopThickness")),
        **{p: get(p) for p in (
            "TopKind", "TopThickness", "BottomKind", "BottomThickness",
            "TopRailFrontWidth", "TopRailBackWidth", "BottomRailFrontWidth",
            "BottomRailBackWidth", "TopRailFrontOrient", "TopRailBackOrient",
            "BottomRailFrontOrient", "BottomRailBackOrient")})
    lh = h - rails.zone(fields, True)["height"] - rails.zone(fields, False)["height"]
    return _mm(lw), _mm(lh), _mm(lt)


def inner_offsets(get):
    """Board zones around the inner space (mm): left, right, bottom, top. With
    them a position inside becomes a measure from the outside of the cabinet
    (user 2026-12-14: "ab Unterkante Korpus"; the plinth is not part of it)."""
    import types
    import rails
    sl = float(get("LeftSideThickness")) if get("LeftSideKind") == "board" else 0.0
    sr = float(get("RightSideThickness")) if get("RightSideKind") == "board" else 0.0
    fields = types.SimpleNamespace(
        CabinetThickness=float(get("TopThickness")),
        **{p: get(p) for p in (
            "TopKind", "TopThickness", "BottomKind", "BottomThickness",
            "TopRailFrontWidth", "TopRailBackWidth", "BottomRailFrontWidth",
            "BottomRailBackWidth", "TopRailFrontOrient", "TopRailBackOrient",
            "BottomRailFrontOrient", "BottomRailBackOrient")})
    return {"left": sl, "right": sr, "bottom": float(rails.zone(fields, False)["height"]),
            "top": float(rails.zone(fields, True)["height"])}


def _mm(v):
    return int(round(v)) if abs(v - round(v)) < 1e-6 else round(v, 1)


class Panels:
    """The editor's interior tree, connector drawing and cut-out list."""

    def __init__(self, editor):
        from interior_dialog import InteriorWidget
        from connector_widget import ConnectorWidget
        self.ed = editor
        self.model = editor.model
        # never shown: holds the panels while no page shows them
        self.holder = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(self.holder)
        self.interior = InteriorWidget()
        lay.addWidget(self.interior)
        get = self.model.get
        # finger joint grid for "built" and box height "auto" (D39, D160)
        self.interior.sk_raster = lambda: {
            "zt": float(get("DrawerFingerPitch")), "z1": float(get("DrawerFirstFinger")),
            "z1_built_in": float(get("DrawerBottomHeightBuiltIn")) + float(get("DrawerBottomThickness")),
            "deduction": float(get("DrawerBoxDeduction"))}
        self.context()
        self.interior.load_json(str(get("InteriorData") or ""))
        self.connectors = ConnectorWidget()
        lay.addWidget(self.connectors)
        try:
            out = json.loads(str(get("CutOuts") or "") or "[]")
        except ValueError:
            out = []
        self.cutouts = out if isinstance(out, list) else []
        self.connectors_reload()

    # ── context from the model ─────────────────────────────────────────

    def _door(self):
        get = self.model.get
        return {"door_location": get("DoorPosition"), "door_thickness": float(get("DoorThickness")),
                "door_rear_inner": float(get("DoorSetbackInset")),
                "clearance_inner": float(get("DrawerClearanceBehindDoor"))}

    def context(self):
        """Inner sizes, edging and drawer/door values for the interior
        tree. -> (inner width, height, depth)."""
        get = self.model.get
        lw, lh, lt = inner_sizes(get)
        self.interior.set_lipping(float(get("LippingThickness")))
        if (int(lw), int(lh)) != getattr(self, "_dims", None):     # rebuilds the tree list
            self._dims = (int(lw), int(lh))
            self.interior.set_inner_dims(lw, lh)
        self.interior.set_cabinet_context(lt, float(get("DrawerSideThickness")),
                                         float(get("DrawerGapBottom")),
                                         float(get("DrawerGap")), self._door(),
                                         front_gap=float(get("DoorGap")))
        return lw, lh, lt

    # ── to the model ───────────────────────────────────────────────────

    def values(self):
        """{prop: JSON text} of the panels, in the form the cabinet keeps."""
        return {"InteriorData": self.interior.get_json(),
                "ConnectorOverrides": self.connectors.get_overrides_json(),
                "CutOuts": json.dumps(self.cutouts, ensure_ascii=False) if self.cutouts else ""}

    def to_model(self):
        """Hand changed panel values to the model. -> changed props."""
        out = set()
        for prop, text in self.values().items():
            out |= self.model.set(prop, text)
        return out

    # ── connectors ─────────────────────────────────────────────────────

    def connectors_reload(self):
        """Fill the connector drawing with the joints and sizes: corners from
        connectors, the interior's joints live from the tree not saved yet
        (read-only proxy), shelf supports and mitre joints from the last build
        (build list)."""
        import FreeCAD
        import hinge_calc
        import connectors
        import connector_section
        from interior_builder import build_interior, compute_ia_bounds
        obj = self.ed.obj
        width, height, depth = float(obj.Width), float(obj.Height), float(obj.Depth)
        panels = connectors.panel_geometry(obj)
        overrides_json = getattr(obj, "ConnectorOverrides", "{}") or "{}"
        positions = connectors.positions_cabinet_joints(obj)
        try:
            build_list = json.loads(obj.BuildList) if obj.BuildList else []
        except (ValueError, TypeError):
            build_list = []
        # shelf support rows per board from the last build (D417)
        rows = {p["joint_id"]: p["rows_y"] for p in build_list
                  if p.get("type") == "connectors" and p.get("rows_y") is not None}
        # plane of the sloped top from the last build (D425/D429)
        planes = {p["joint_id"]: p["lid_plane"] for p in build_list
                  if p.get("type") == "connectors" and p.get("lid_plane")}
        # mitre at the bend (D434) and the sloped top piece at the sides
        # (D436 B), from the last build
        from_build = [p for p in build_list if p.get("type") == "connectors"
                   and p.get("joint_id") == connectors.KINK_ID]
        from_build += [dict(p, corner=connector_section.corner_joint(obj, p["joint_id"]))
                    for p in build_list if p.get("type") == "connectors"
                    and str(p.get("joint_id", "")).endswith("#slope")]
        cabinet = [{"joint_id": j["joint_id"], "label": j["label"], "category": "cabinet",
                   "pos": positions.get(j["joint_id"]) or positions.get(j.get("inherits")),
                   "panels": j.get("panels"), "corner": connector_section.corner_joint(obj, j["joint_id"]),
                   "inherits": j.get("inherits"), "across_mm": j.get("across_mm"), "upright": j.get("upright")}
                  for j in connectors.enumerate_cabinet_joints(obj)]
        # only the joints are wanted, not the shapes: drawers plain
        proxy = _ReadProxy(obj, {"InteriorData": self.interior.get_json(), "PlainDrawers": True})
        parts = []
        try:
            build_interior(proxy, compute_ia_bounds(proxy), [], parts)
        except Exception as e:
            parts = []
            FreeCAD.Console.PrintWarning(_tr("[ConnectorWidget] Interior preview failed: {0}").format(e) + "\n")
        uk = hinge_calc.cabinet_uk_z(obj)
        inner = [connectors.ins_cabinet_system(p, uk) for p in parts if p.get("type") == "connector_joint"]
        # live tree before the last build; first of a joint id wins
        seen, all_ = set(), []
        for e in cabinet + inner + from_build:
            if e.get("joint_id") not in seen:
                seen.add(e.get("joint_id"))
                all_.append(e)
        joints = [{"joint_id": p["joint_id"],
                   "label": p.get("joint_label") or p.get("label", p["joint_id"]),
                   "category": p.get("category", "cabinet"), "pos": p.get("pos"),
                   "beam": p.get("beam"), "panels": p.get("panels"),
                   "corner": p.get("corner", "side_through"),
                   "inherits": p.get("inherits"), "across_mm": p.get("across_mm"),
                   "upright": p.get("upright"),
                   "rows_y": p.get("rows_y", rows.get(p["joint_id"])),
                   "kink": p.get("kink"),
                   "lid_plane": p.get("lid_plane", planes.get(p["joint_id"])),
                   # sloped corner: only kinds that hold at an angle (D425)
                   "mitre": bool(p.get("kink")) or bool(connectors.at_slope(obj, p))}
                  for p in all_]
        vw = self.connectors
        vw._plinth = uk                       # plinth under the drawing, as in the front view
        vw._outlines = connectors.panel_outlines(obj)      # true outline of sloped boards (D429)
        vw.set_context(joints, width, height, depth, overrides_json, float(obj.CabinetThickness),
                       panels, connectors.depths_ranges(obj))

    def close(self):
        self.holder.deleteLater()
