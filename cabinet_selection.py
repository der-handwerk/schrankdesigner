"""
Selection observer: clicking a cabinet object itself in the tree (instead
of its {Name}_Group) highlights nothing in the 3D view - since the
plinth/filler child migration the cabinet has no shape of its own (see
CabinetFeature.execute()), all visible geometry is in the child objects
inside the group. App::Part objects (like the group) highlight all their
children when clicked - built-in C++ behaviour
(GeoFeatureGroupExtension) with no Python view provider hook a
Part::FeaturePython like the cabinet could use.

Workaround: a document-wide selection observer notices "a cabinet was
selected" and selects its group too - so the group's built-in highlight
works, while the cabinet itself (for placement/properties) stays the
object that was clicked.
"""
import FreeCAD
import FreeCADGui


def _is_cabinet(obj):
    return obj is not None and hasattr(obj, "Proxy") and \
        type(obj.Proxy).__name__ == "CabinetFeature"


class _CabinetSelectionObserver:

    def addSelection(self, doc, obj, sub, pnt):
        d = FreeCAD.getDocument(doc)
        o = d.getObject(obj)
        if not _is_cabinet(o):
            return
        group_name = f"{obj}_Group"
        if d.getObject(group_name) is None:
            return
        already = {s.ObjectName for s in FreeCADGui.Selection.getSelectionEx(doc)}
        if group_name not in already:
            FreeCADGui.Selection.addSelection(doc, group_name)

    def removeSelection(self, doc, obj, sub):
        d = FreeCAD.getDocument(doc)
        o = d.getObject(obj)
        if not _is_cabinet(o):
            return
        group_name = f"{obj}_Group"
        if d.getObject(group_name) is not None:
            FreeCADGui.Selection.removeSelection(doc, group_name)


_observer = None


def register():
    global _observer
    if _observer is not None:
        return
    _observer = _CabinetSelectionObserver()
    FreeCADGui.Selection.addObserver(_observer)
