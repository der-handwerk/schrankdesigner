"""
drawer_feature.py - FeaturePython object for a parametric drawer.
"""

import FreeCAD
import Part
import json

import settings as ES
from drawer_builder import build_drawer_shapes
from actro_calc import (
    ACTRO_NO, ACTRO_LENGTHS,
    compute_box_depth, max_nominal_length, fitting_nominal_lengths,
)
import i18n

_tr = i18n.translator("drawer_feature")


# ─────────────────────────────────────────────────────────────────────────────
#  Feature
# ─────────────────────────────────────────────────────────────────────────────

class DrawerFeature:

    def __init__(self, obj):
        # ── Typ ───────────────────────────────────────────────────────
        obj.addProperty("App::PropertyEnumeration", "DrawerKind", "1 - Kind",
                        "Construction of the drawer")
        obj.DrawerKind = ["drawer", "inner_drawer"]

        # ── Runner ────────────────────────────────────────────────────
        obj.addProperty("App::PropertyEnumeration", "ActroSeries", "2 - Runner",
                        "Hettich Actro 5D: load series")
        obj.ActroSeries = [ACTRO_NO, "XS", "L", "XL"]

        obj.addProperty("App::PropertyInteger", "RunnerNominalLength", "2 - Runner",
                        "Actro 5D nominal length in mm (0 = depth by hand)")
        obj.RunnerNominalLength = 0

        # ── Dimensions ────────────────────────────────────────────────
        obj.addProperty("App::PropertyLength", "Width",  "3 - Dimensions",
                        "Outer width in mm").Width = 500
        obj.addProperty("App::PropertyLength", "Height",   "3 - Dimensions",
                        "Total height in mm").Height = 150
        obj.addProperty("App::PropertyBool", "ExactHeight", "3 - Dimensions",
                        "Keep the height exactly, the last finger is cut if needed"
                        ).ExactHeight = False
        obj.addProperty("App::PropertyLength", "Depth",   "3 - Dimensions",
                        "Outer depth in mm (ignored when an Actro NL is set)")
        obj.Depth = 450

        # ── Material ──────────────────────────────────────────────────
        obj.addProperty("App::PropertyLength", "SideThickness",  "4 - Material",
                        "Wall thickness in mm").SideThickness = ES.get("drawer_boxes.wall_thickness")
        obj.addProperty("App::PropertyLength", "BottomThickness", "4 - Material",
                        "Bottom thickness in mm").BottomThickness = ES.get("drawer_boxes.bottom_thickness")
        obj.addProperty("App::PropertyLength", "BottomHeight",   "4 - Material",
                        "Groove bottom from the lower edge of the side in mm").BottomHeight = ES.get("drawer_boxes.bottom_height_inner")
        obj.addProperty("App::PropertyLength", "GrooveDepth",     "4 - Material",
                        "Groove depth into the wood in mm").GrooveDepth = ES.get("drawer_boxes.groove_depth")

        # ── Finger joints ─────────────────────────────────────────────
        obj.addProperty("App::PropertyLength", "FingerPitch", "5 - Finger joints",
                        "Finger pitch in mm").FingerPitch = ES.get("drawer_boxes.finger_pitch")
        obj.addProperty("App::PropertyLength", "FirstFinger",  "5 - Finger joints",
                        "Height of the first finger in mm").FirstFinger = ES.get("drawer_boxes.first_finger")

        # ── Info ──────────────────────────────────────────────────────
        obj.addProperty("App::PropertyString", "BuildList", "6 - Info",
                        "Build list as JSON (automatic)")
        obj.setEditorMode("BuildList", 1)
        obj.addProperty("App::PropertyString", "Overridden", "6 - Info",
                        "Fields that differ from the project default "
                        "(JSON list, managed automatically)").Overridden = "[]"
        obj.setEditorMode("Overridden", 1)

        import file_format
        file_format.stamp(obj)
        obj.Proxy = self

    def execute(self, obj):
        try:
            # box depth: computed from the Actro nominal length or by hand
            nl  = getattr(obj, "RunnerNominalLength", 0)
            depth_override = None
            if nl and nl > 0:
                depth_override = compute_box_depth(
                    nl,
                    obj.DrawerKind,
                    float(obj.SideThickness)
                )

            shapes, parts = build_drawer_shapes(obj, depth_override)

            # Hettich Actro 5D as a hardware row
            series = getattr(obj, "ActroSeries", ACTRO_NO)
            if nl and nl > 0 and series != ACTRO_NO:
                series_short = series
                parts.append({
                    "label":   f"Hettich Actro 5D {series_short} {nl}mm",
                    "series":   series,
                    "nl":      nl,
                    "l":       nl,
                    "b":       0,
                    "d":       0,
                    "unit_name": _tr("pair"),
                    "type":     "hardware_item",
                })

            if shapes:
                obj.Shape = Part.makeCompound(shapes)
            obj.BuildList = json.dumps(parts, ensure_ascii=False)

        except Exception as e:
            FreeCAD.Console.PrintError(f"[DrawerFeature] Error: {e}\n")

    def onChanged(self, obj, prop):
        """Fires on EVERY property change - whether set through the dialog or
        directly in the property editor (see cabinet_feature.py)."""
        path = ES.DRAWER_FIELD_TO_PATH.get(prop)
        if path is not None and hasattr(obj, "Overridden"):
            ES.update_override(obj, prop, path, getattr(obj, prop))

    def __getstate__(self):
        return None

    def __setstate__(self, state):
        return None

    def onDocumentRestored(self, obj):
        # bring an object from an older addon to today's format (file_format.py)
        import file_format
        file_format.restore(obj)


class DrawerViewProvider:

    def __init__(self, vobj):
        vobj.Proxy = self

    def attach(self, vobj):
        pass

    def getIcon(self):
        import os
        path = os.path.join(os.path.dirname(__file__), "icons", "drawer.svg")
        return path if os.path.exists(path) else ""

    def updateData(self, fp, prop):
        pass

    def onChanged(self, vp, prop):
        pass

    def doubleClicked(self, vobj):
        # Double click (tree or own shape) opens the edit dialog - replaces the
        # edit button in the toolbar (user 2026-11-07).
        import FreeCADGui
        FreeCADGui.Selection.clearSelection()
        FreeCADGui.Selection.addSelection(vobj.Object)
        FreeCADGui.runCommand("SchrankDesigner_DrawerEdit")
        return True

    def __getstate__(self):
        return None

    def __setstate__(self, state):
        return None


def create_drawer(doc=None):
    """Creates a new drawer object in the document and returns it."""
    if doc is None:
        doc = FreeCAD.activeDocument()
    if doc is None:
        doc = FreeCAD.newDocument("Drawer")

    obj = doc.addObject("Part::FeaturePython", "Drawer")
    obj.Label = _tr("Drawer")
    DrawerFeature(obj)

    if FreeCAD.GuiUp:
        import FreeCADGui
        DrawerViewProvider(obj.ViewObject)

    doc.recompute()

    if FreeCAD.GuiUp:
        import FreeCADGui
        import view3d
        view3d.fit()

    return obj
