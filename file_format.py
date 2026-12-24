"""
file_format.py - format number of the stored objects (D56 a, user 2026-12-04).

Every SchrankDesigner object in a drawing (cabinet, board, drawer, appliance
space) carries the hidden property FormatVersion: the format its values are
stored in. When the addon changes how values are stored (a renamed property,
a new meaning, a moved value), FORMAT goes up by one and STEPS gets a step
that converts an object from the old format to the new one. On opening a
drawing every object runs the steps it is missing, in order, once; after the
next save the drawing is current.

    FORMAT = 2
    STEPS = {1: _1_to_2}      # def _1_to_2(obj): obj.NewName = obj.OldName ...

One number for the whole addon. Each kind of stored data has its own steps:
STEPS for the objects, ROOM_STEPS for the room (doc.Meta, room.py),
SETTINGS_STEPS for the user's settings.json (settings.py); a dict step
returns the converted dict. A format change that does not touch a kind
has no step for it.

The addon version (package.xml) is separate: not every update changes the
format.

Format 1 = the English names (R1). Objects without the property were made
before the release; they are taken as format 1 (no conversion of pre-release
drawings, user rule 2026-11-30). An object from a NEWER format (made with a
newer addon) is left untouched and the user gets one message per drawing.

The maths (plan) is pure and unit tested; FreeCAD is only touched in
stamp/restore.
"""

import i18n

_tr = i18n.translator("file_format")

FORMAT = 1
PROP = "FormatVersion"

# {n: step(obj)}: converts an object from format n to n + 1
STEPS = {}
# {n: step(dict) -> dict}: converts the room data from format n to n + 1
ROOM_STEPS = {}
# {n: step(dict) -> dict}: converts the user's own settings.json (only the
# values that differ from default_settings.json, settings.py) from format n
# to n + 1
SETTINGS_STEPS = {}

_warned = set()   # drawings that already got the "newer format" message


class NewerFormat(Exception):
    """The object was stored by a newer SchrankDesigner."""


def plan(version, current=None, steps=None):
    """The step numbers that bring `version` to `current`, in order (formats
    without a step for this kind are skipped). Raises NewerFormat for a
    version above current."""
    steps = STEPS if steps is None else steps
    current = FORMAT if current is None else current
    version = int(version)
    if version > current:
        raise NewerFormat(version)
    return [n for n in range(max(version, 1), current) if n in steps]


def version_of(obj):
    """The object's format; objects from before the release count as 1."""
    try:
        return int(getattr(obj, PROP))
    except (AttributeError, TypeError, ValueError):
        return 1


def stamp(obj, version=None):
    """Give a new object the current format (hidden, read only)."""
    if not hasattr(obj, PROP):
        obj.addProperty("App::PropertyInteger", PROP, "Base",
                        "Format the values of this object are stored in (automatic)")
        obj.setEditorMode(PROP, 2)
    setattr(obj, PROP, int(FORMAT if version is None else version))


CUT_TOKEN = "CutToken"


def cut_token(obj):
    """A random text of the cabinet, made once (hidden, read only, does not
    touch the object). With FreeCAD's object ID it names this cabinet for the
    cut records of the cutting plan: the ID alone comes back for a new object
    after a deleted one once the file was saved and opened again, a copy
    gets a new ID (user 2026-12-22)."""
    import uuid
    if not hasattr(obj, CUT_TOKEN):
        # 4 hidden + 8 output (no recompute), FreeCAD Prop_Hidden | Prop_Output
        obj.addProperty("App::PropertyString", CUT_TOKEN, "Base",
                        "Names this cabinet for the cutting plan (automatic)", 12)
        obj.setEditorMode(CUT_TOKEN, 2)
    if not getattr(obj, CUT_TOKEN, ""):
        setattr(obj, CUT_TOKEN, uuid.uuid4().hex[:12])
    return getattr(obj, CUT_TOKEN)


def restore(obj):
    """On opening a drawing: bring the object to the current format.
    Returns True when steps ran (the object is touched for a recompute)."""
    version = version_of(obj)
    try:
        todo = plan(version)
    except NewerFormat:
        _warn_newer(getattr(obj, "Document", None), version)
        return False
    for n in todo:
        STEPS[n](obj)
        stamp(obj, n + 1)        # after each step: a failing later step resumes there
    if not hasattr(obj, PROP) or version < FORMAT:
        stamp(obj)
    if todo:
        obj.touch()
    return bool(todo)


def upgrade_dict(data, steps, doc=None, current=None):
    """Stored dict data (with its "format" key) brought to `current`.
    Data without the key counts as format 1. Data from a newer format is
    returned unchanged (one message per drawing)."""
    current = FORMAT if current is None else current
    data = dict(data or {})
    try:
        version = int(data.get("format") or 1)
    except (TypeError, ValueError):
        version = 1
    try:
        todo = plan(version, current, steps)
    except NewerFormat:
        _warn_newer(doc, version)
        return data
    for n in todo:
        data = steps[n](data)
    data["format"] = current
    return data


def _warn_newer(document, version):
    doc = getattr(document, "Name", "")
    if doc in _warned:
        return
    _warned.add(doc)
    text = _tr("This drawing was made with a newer SchrankDesigner (format {0}, this one reads "
               "format {1}). Please update the addon before you change the drawing.").format(version, FORMAT)
    try:
        import FreeCAD
        FreeCAD.Console.PrintWarning(text + "\n")
    except ImportError:
        return
    try:
        import FreeCADGui
        if not FreeCADGui.getMainWindow():
            return
        from PySide import QtCore, QtGui
        # after loading: no dialog while the document is still being read
        QtCore.QTimer.singleShot(0, lambda: QtGui.QMessageBox.warning(
            FreeCADGui.getMainWindow(), "SchrankDesigner", text))
    except Exception:
        pass
