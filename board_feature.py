"""
board_feature.py - FeaturePython object for a single parametric board.

Dimensions: length (X), width (Y), thickness (Z).
The kind sets the DiffuseColor for the glTF/Blender export.
"""

import FreeCAD
import Part
import json


# colours from cabinet_feature - the same RGBA values
def _c(r, g, b):
    return (r / 255.0, g / 255.0, b / 255.0)


_TYP_COLORS = {
    "cabinet":     _c(175, 175, 175),
    "front":       _c(173, 175, 175),
    "filler":      _c(174, 174, 175),
    "back_panel":  _c(175, 174, 175),
    "plinth":      _c(175, 175, 174),
    "cover_panel": _c(173, 174, 174),
}

TYPES = list(_TYP_COLORS.keys())


class BoardFeature:

    def __init__(self, obj):
        # ── Typ ───────────────────────────────────────────────────────────
        obj.addProperty("App::PropertyEnumeration", "Kind", "1 - Kind",
                        "Material group, sets the colour in the render")
        obj.Kind = TYPES

        # ── Dimensions ─────────────────────────────────────────────────────
        obj.addProperty("App::PropertyLength", "Length", "2 - Dimensions",
                        "Length of the board (X axis) in mm").Length = 600
        obj.addProperty("App::PropertyLength", "Width", "2 - Dimensions",
                        "Width of the board (Y axis) in mm").Width = 400
        obj.addProperty("App::PropertyLength", "Thickness",  "2 - Dimensions",
                        "Thickness of the board (Z axis) in mm").Thickness = 19

        # ── Info ──────────────────────────────────────────────────────────
        obj.addProperty("App::PropertyString", "BuildList", "3 - Info",
                        "Build list as JSON (automatic)")
        obj.setEditorMode("BuildList", 1)

        import file_format
        file_format.stamp(obj)
        obj.Proxy = self

    def execute(self, obj):
        try:
            l = float(obj.Length)
            b = float(obj.Width)
            d = float(obj.Thickness)
            obj.Shape = Part.makeBox(l, b, d)

            # build list (one row)
            # build list (one row): in the cut list under its "Type /
            # material" group with that group's default material (user 2026-12-15)
            part = {"label": obj.Label, "type": "board", "part_id": "board",
                    "board_kind": str(obj.Kind),
                    "l": round(l, 1), "b": round(b, 1), "d": round(d, 1)}
            try:
                import part_material
                import project
                doc = obj.Document
                part_material.stamp([part], lambda p: project.get(doc, p, ""))
            except Exception as e:
                FreeCAD.Console.PrintWarning(f"[BoardFeature] material: {e}\n")
            obj.BuildList = json.dumps([part], ensure_ascii=False)

            self._set_color(obj)
        except Exception as e:
            FreeCAD.Console.PrintError(f"[BoardFeature] Error: {e}\n")

    def onChanged(self, obj, prop):
        if prop == "Kind":
            self._set_color(obj)

    @staticmethod
    def _set_color(obj):
        try:
            color = _TYP_COLORS.get(obj.Kind, _TYP_COLORS["cabinet"])
            obj.ViewObject.ShapeColor = color
        except Exception:
            pass

    def __getstate__(self):
        return None

    def __setstate__(self, state):
        return None

    def onDocumentRestored(self, obj):
        # bring an object from an older addon to today's format (file_format.py)
        import file_format
        file_format.restore(obj)


class BoardViewProvider:

    def __init__(self, vobj):
        vobj.Proxy = self

    def attach(self, vobj):
        pass

    def getIcon(self):
        import os
        return os.path.join(os.path.dirname(__file__), "icons", "board.svg")

    def doubleClicked(self, vobj):
        # Double click (tree or own shape) opens the edit dialog - replaces the
        # edit button in the toolbar (user 2026-11-07).
        import FreeCADGui
        FreeCADGui.Selection.clearSelection()
        FreeCADGui.Selection.addSelection(vobj.Object)
        FreeCADGui.runCommand("SchrankDesigner_BoardEdit")
        return True

    def __getstate__(self):
        return None

    def __setstate__(self, state):
        return None


def create_board(label="Board"):
    """Object name always "Board" (English), the label is the shown name."""
    doc = FreeCAD.activeDocument()
    if not doc:
        doc = FreeCAD.newDocument()
    obj = doc.addObject("Part::FeaturePython", "Board")
    obj.Label = label
    BoardFeature(obj)
    BoardViewProvider(obj.ViewObject)
    doc.recompute()
    return obj
