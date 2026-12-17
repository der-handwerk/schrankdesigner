"""
tree_fold.py - keep the model tree tidy in a kitchen (user 2026-12-14, c):
FreeCAD opens a cabinet in the tree whenever one of its parts is picked in
3D or it is built again. Closing the editor folds that cabinet shut again;
"Fold the tree" folds every cabinet of the file.
Display only (FreeCADGui.Document.toggleTreeItem), nothing in the file.
"""
import FreeCAD

_COLLAPSE = 1          # toggleTreeItem: 0 toggle, 1 collapse, 2 expand


def _is_cabinet(o):
    return type(getattr(o, "Proxy", None)).__name__ in ("CabinetFeature", "ApplianceSpaceFeature")


def fold(doc, obj):
    """Fold obj's group and obj itself shut, so only its line is seen."""
    import FreeCADGui
    gdoc = FreeCADGui.getDocument(doc.Name)
    if gdoc is None or obj is None:
        return
    group = doc.getObject(f"{obj.Name}_Group")
    for o in (group, obj):
        if o is None:
            continue
        try:
            gdoc.toggleTreeItem(o, _COLLAPSE)
        except Exception:
            pass


def fold_all(doc):
    for o in list(doc.Objects):
        if _is_cabinet(o):
            fold(doc, o)


def fold_later(doc, name):
    """After the editor has closed and the tree has caught up (a new
    cabinet that was cancelled is gone: nothing to do)."""
    try:
        from PySide6 import QtCore
    except ImportError:
        from PySide2 import QtCore
    doc_name = doc.Name

    def later():
        d = FreeCAD.listDocuments().get(doc_name)
        o = d.getObject(name) if d is not None else None
        if o is not None:
            fold(d, o)
    QtCore.QTimer.singleShot(0, later)
