"""
appliance_space_feature.py - placeholder object for appliances (dishwasher,
oven etc.). Drawn transparent, works with the arrange command.
"""

import FreeCAD
import Part
import i18n

_tr = i18n.translator("appliance_space_feature")


class ApplianceSpaceFeature:

    def __init__(self, obj):
        obj.addProperty("App::PropertyLength", "Width", "Dimensions",
                         "Width in mm").Width = 600
        obj.addProperty("App::PropertyLength", "Height",  "Dimensions",
                         "Height in mm").Height = 720
        obj.addProperty("App::PropertyLength", "Depth",  "Dimensions",
                         "Depth in mm").Depth = 560
        # Chain (see cabinet_feature.py) - an appliance space has no filler
        # properties, so it can join a chain (straight continuation) but never
        # form a corner side itself.
        # App::PropertyXLink instead of PropertyLink - see the property of the
        # same name in cabinet_feature.py for the reason (scope warning across
        # {Name}_Group boundaries).
        obj.addProperty("App::PropertyXLink", "AttachedTo", "Run",
                         "Cabinet this one is attached to (empty = place freely)")
        obj.addProperty("App::PropertyEnumeration", "AttachSide", "Run",
                         "Which side of AttachedTo")
        obj.AttachSide = ["left", "right"]
        import file_format
        file_format.stamp(obj)
        obj.Proxy = self

    def execute(self, obj):
        try:
            b = float(obj.Width)
            h = float(obj.Height)
            t = float(obj.Depth)
            obj.Shape = Part.makeBox(b, t, h)
        except Exception as e:
            FreeCAD.Console.PrintError(f"[ApplianceSpaceFeature] Error: {e}\n")

    def onChanged(self, obj, prop):
        import cabinet_run as _KF
        _KF.react_on_change(obj, prop)

    def __getstate__(self):
        return None

    def __setstate__(self, state):
        return None

    def onDocumentRestored(self, obj):
        # bring an object from an older addon to today's format (file_format.py)
        import file_format
        file_format.restore(obj)


class ApplianceSpaceViewProvider:

    def __init__(self, vobj):
        vobj.Proxy = self

    def attach(self, vobj):
        self.Object = vobj.Object

    def onSetDisplayMode(self, mode):
        return mode

    def getDisplayModes(self, obj):
        return ["Wireframe"]

    def getDefaultDisplayMode(self):
        return "Wireframe"

    def getIcon(self):
        return ""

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
        FreeCADGui.runCommand("SchrankDesigner_ApplianceSpaceEdit")
        return True

    def __getstate__(self):
        return None

    def __setstate__(self, state):
        return None


def create_open_compartment(doc=None):
    if doc is None:
        doc = FreeCAD.activeDocument()
    if doc is None:
        doc = FreeCAD.newDocument("ApplianceSpace")

    obj = doc.addObject("Part::FeaturePython", "ApplianceSpace")
    obj.Label = _tr("Appliance space")
    ApplianceSpaceFeature(obj)

    if FreeCAD.GuiUp:
        import FreeCADGui
        vp = ApplianceSpaceViewProvider(obj.ViewObject)
        obj.ViewObject.Transparency = 70
        obj.ViewObject.LineColor    = (0.2, 0.4, 0.8, 1.0)
        obj.ViewObject.LineWidth    = 2.0

    doc.recompute()

    if FreeCAD.GuiUp:
        import FreeCADGui
        import view3d
        view3d.fit()

    return obj
