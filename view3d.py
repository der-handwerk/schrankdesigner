"""
view3d.py - change the 3D view without animation (speed, user
2026-11-30). FreeCAD often has "navigation animation" on (500 ms): every
"front" and "fit" on a new cabinet ran as a camera move, the cabinet came
about a second after the tree. The user's setting stays; it is only off
briefly for our own calls.
"""

_PARAM = "User parameter:BaseApp/Preferences/View"
# straight to the 3D view (works without window focus)
_DIRECT = {"ViewFront": "viewFront", "ViewFit": "fitAll", "ViewIsometric": "viewIsometric"}


def at_once(*commands):
    """SendMsgToActiveView for each command ("ViewFront", "ViewFit", ...)
    without animation. Nothing without a GUI."""
    try:
        import FreeCAD
        import FreeCADGui
    except ImportError:
        return
    if not FreeCAD.GuiUp:
        return
    p = FreeCAD.ParamGet(_PARAM)
    old = p.GetBool("UseNavigationAnimations", True)
    try:
        if old:
            p.SetBool("UseNavigationAnimations", False)
        v = FreeCADGui.ActiveDocument.ActiveView if FreeCADGui.ActiveDocument else None
        for b in commands:
            f = getattr(v, _DIRECT.get(b, ""), None)
            if f is not None:
                f()
            else:
                FreeCADGui.SendMsgToActiveView(b)
    except Exception:
        pass
    finally:
        if old:
            p.SetBool("UseNavigationAnimations", True)


def fit():
    at_once("ViewFit")


def look(rotation):
    """Camera turned to the rotation, then everything in the picture, both
    without animation."""
    try:
        import FreeCAD
        import FreeCADGui
    except ImportError:
        return
    if not FreeCAD.GuiUp or not FreeCADGui.ActiveDocument:
        return
    p = FreeCAD.ParamGet(_PARAM)
    old = p.GetBool("UseNavigationAnimations", True)
    try:
        if old:
            p.SetBool("UseNavigationAnimations", False)
        v = FreeCADGui.ActiveDocument.ActiveView
        v.setCameraOrientation(rotation)
        v.fitAll()
    finally:
        if old:
            p.SetBool("UseNavigationAnimations", True)
