"""
techdraw_note.py - note about a TechDraw page that recomputes on every
change (user 2026-11-19: kitchen file very slow, a page made by hand with
"Keep Updated" cost 12 of 14 s per change).

When: as soon as a view of a cabinet lands on a page with KeepUpdated
(user 2026-11-20: "usually you draw something and then go to techdraw"),
and when a file with such a page opens. Once per page; "So lassen" is
remembered in the file (doc.Meta), then the question doesn't come again.
"""
import i18n

_tr = i18n.translator("techdraw_note")

MARKER = "SchrankDesigner_TechDrawOK"


def _is_cabinet_part(o, names):
    if type(getattr(o, "Proxy", None)).__name__ == "CabinetFeature":
        return True
    return str(getattr(o, "Name", "")).split("_")[0] in names


def sides(doc):
    """TechDraw pages with KeepUpdated that show cabinets."""
    if doc is None:
        return []
    names = {o.Name for o in doc.Objects if type(getattr(o, "Proxy", None)).__name__ == "CabinetFeature"}
    if not names:
        return []
    out = []
    for p in doc.Objects:
        if p.TypeId != "TechDraw::DrawPage" or not bool(getattr(p, "KeepUpdated", False)):
            continue
        sources = []
        for v in getattr(p, "Views", []) or []:
            sources += list(getattr(v, "Source", []) or []) + list(getattr(v, "XSource", []) or [])
            for kind in getattr(v, "Views", []) or []:
                sources += list(getattr(kind, "Source", []) or [])
        if any(_is_cabinet_part(q, names) for q in sources):
            out.append(p)
    return out


def check(doc, ask=None):
    """Ask once; ask(labels) -> True = switch off (replaceable for checks).
    -> list of the pages switched off."""
    if doc is None:
        return []
    ok = set(str(dict(doc.Meta).get(MARKER) or "").split(","))
    ps = [p for p in sides(doc) if p.Name not in ok and "1" not in ok]
    if not ps:
        return []
    ask = ask or _ask
    if ask([p.Label for p in ps]):
        for p in ps:
            p.KeepUpdated = False
        return ps
    meta = dict(doc.Meta)
    meta[MARKER] = ",".join(sorted((ok - {""}) | {p.Name for p in ps}))
    doc.Meta = meta
    return []


def _ask(labels):
    import FreeCADGui
    try:
        from PySide2 import QtWidgets
    except ImportError:
        from PySide6 import QtWidgets
    import FreeCAD
    tr = i18n.translator("techdraw_note")
    box = QtWidgets.QMessageBox(FreeCADGui.getMainWindow())
    box.setWindowTitle(tr("Drawing slows down"))
    box.setText(tr("The drawing „{0}“ is recomputed on every change to the cabinets. That makes FreeCAD slow."
                   ).format(", ".join(labels)))
    box.setInformativeText(tr("Switch off automatic updates? Then you update the drawing yourself when you need it."
                              ))
    out = box.addButton(tr("Switch off"), QtWidgets.QMessageBox.AcceptRole)
    box.addButton(tr("Leave it"), QtWidgets.QMessageBox.RejectRole)
    box.setDefaultButton(out)
    box.exec_()
    return box.clickedButton() is out


_planned = set()


def later(doc, ms=500):
    """Check after the running change (once, even if many views come at once)."""
    import FreeCAD
    if not FreeCAD.GuiUp or doc is None or doc.Name in _planned:
        return
    try:
        from PySide2 import QtCore
    except ImportError:
        from PySide6 import QtCore
    name = doc.Name
    _planned.add(name)

    def go():
        _planned.discard(name)
        d = FreeCAD.listDocuments().get(name)
        try:
            if d is not None and check(d):
                d.recompute()
        except Exception as e:      # noqa: BLE001 - never disturb the work
            FreeCAD.Console.PrintWarning(_tr("[TechDraw note] {0}").format(e) + "\n")
    QtCore.QTimer.singleShot(ms, go)


class _Observer:
    def slotFinishRestoreDocument(self, doc):
        # after opening, once the window stands
        later(doc)

    def slotChangedObject(self, obj, prop):
        # a view gets its source (new view, ProjGroup)
        if prop not in ("Source", "XSource", "KeepUpdated"):
            return
        try:
            if not str(obj.TypeId).startswith("TechDraw::"):
                return
            doc = obj.Document
        except Exception:
            return
        if getattr(doc, "Restoring", False) or "Restoring" in getattr(obj, "State", []):
            return
        later(doc, 800)


_OBSERVER = None


def observe():
    global _OBSERVER
    if _OBSERVER is None:
        import FreeCAD
        _OBSERVER = _Observer()
        FreeCAD.addDocumentObserver(_OBSERVER)
