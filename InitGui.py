import FreeCADGui
import i18n

# translations (translations/SchrankDesigner_<lang>.qm) before any module
# builds its texts
try:
    i18n.install()
except Exception as _e:      # noqa: BLE001 - never disturb the start
    import FreeCAD
    FreeCAD.Console.PrintWarning(f"[SchrankDesigner] translations: {_e}\n")

_tr = i18n.translator("InitGui")

# crash recorder (crash_log.py, 2026-12-25): the Python stack goes into a file
# when FreeCAD dies; a crashed last start is kept and named in the Report view
try:
    import crash_log
    _last = crash_log.start()
    if _last:
        import FreeCAD
        FreeCAD.Console.PrintWarning(
            _tr("[SchrankDesigner] FreeCAD closed unexpectedly last time. Please report it with "
                "the Feedback button: the crash report is attached there. Details: {0}").format(_last) + "\n")
except Exception as _e:      # noqa: BLE001 - never disturb the start
    import FreeCAD
    FreeCAD.Console.PrintWarning(f"[SchrankDesigner] crash log: {_e}\n")


class SchrankDesignerWorkbench(FreeCADGui.Workbench):
    MenuText = "SchrankDesigner"
    # FreeCAD runs InitGui.py with its own namespaces: names from the top of
    # this file are not visible in a class body (and not in methods), so no
    # _tr here; methods import what they need
    ToolTip  = __import__("i18n").translate("InitGui", "Create parametric cabinets")

    def Initialize(self):
        import commands
        import cabinet_selection
        cabinet_selection.register()
        # room deleted in the tree -> room data gone (room3d)
        import room3d
        room3d.observe()
        # a TechDraw page with Keep Updated slows down: ask once
        import techdraw_note
        techdraw_note.observe()

        import settings as ES

        # Tidied 2026-11-07 (user): edit by double click instead of own buttons,
        # only ONE drawing (SVG) in the toolbar - TechDraw pages exist in the
        # TechDraw workbench too. No longer shown: "arrange cabinets" (first try
        # before "attach cabinet", without chain) and "calculation" (prices belong
        # on the server, only hidden for now). The workshop link is removed
        # (user 2026-11-23).

        toolbar = [
            "SchrankDesigner_CabinetNew",
            "SchrankDesigner_DrawerNew",
            "SchrankDesigner_ApplianceSpaceNew",
            "SchrankDesigner_BoardNew",
            "Separator",
            "SchrankDesigner_CabinetAttach",
            "SchrankDesigner_CabinetMove",
            "SchrankDesigner_RoofSlope",
            "Separator",
            "SchrankDesigner_CutList",
            "SchrankDesigner_Svg",
            "Separator",
            "SchrankDesigner_PlannerSend",
            "Separator",
            "SchrankDesigner_Settings",
            # in the toolbar for the first releases: reports should be one click away (user 2026-12-12)
            "SchrankDesigner_Feedback",
        ]
        # The menu also shows everything that need not be in the toolbar.
        menu = [
            "SchrankDesigner_CabinetNew",
            "SchrankDesigner_DrawerNew",
            "SchrankDesigner_ApplianceSpaceNew",
            "SchrankDesigner_BoardNew",
            "Separator",
            "SchrankDesigner_CabinetEdit",
            "SchrankDesigner_DrawerEdit",
            "SchrankDesigner_ApplianceSpaceEdit",
            "SchrankDesigner_BoardEdit",
            "Separator",
            "SchrankDesigner_CabinetAttach",
            "SchrankDesigner_CabinetMove",
            "SchrankDesigner_RoofSlope",
            "Separator",
            "SchrankDesigner_CutList",
            "SchrankDesigner_Svg",
            "SchrankDesigner_OverallSvg",
            "Separator",
            "SchrankDesigner_PlannerSend",
            "Separator",
            "SchrankDesigner_TreeFold",
            "SchrankDesigner_Settings",
            "SchrankDesigner_Feedback",
        ]
        # switch per feature for the releases (feature_switches.py, D281)
        import feature_switches
        self.appendToolbar("SchrankDesigner", feature_switches.filter_(toolbar))
        self.appendMenu("&SchrankDesigner", feature_switches.filter_(menu))

    def ContextMenu(self, recipient):
        # "Fold the tree" acts on the tree, so it sits in the tree's
        # right-click menu (and in the menu), not in the toolbar (user 2026-12-15, a)
        if recipient == "Tree":
            import feature_switches
            if feature_switches.filter_(["SchrankDesigner_TreeFold"]):
                self.appendContextMenu("", ["Separator", "SchrankDesigner_TreeFold"])

    def Activated(self):
        pass

    def Deactivated(self):
        pass

    def GetClassName(self):
        return "Gui::PythonWorkbench"


FreeCADGui.addWorkbench(SchrankDesignerWorkbench())

# observers already at FreeCAD start, not only with the workbench
# (user 2026-11-20: file opened before the workbench, no notice)
try:
    import room3d
    room3d.observe()
    import techdraw_note
    techdraw_note.observe()
except Exception as _e:      # noqa: BLE001 - never disturb the start
    import FreeCAD
    FreeCAD.Console.PrintWarning(_tr("[SchrankDesigner] Observer: {0}").format(_e) + "\n")
