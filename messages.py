"""
messages.py - collect notes while a cabinet builds (structure rework S4,
W1g, user 2026-11-24: "Box shortened to 131 mm on the 32 grid" was only
in the report view, which nobody sees).

CabinetFeature.execute calls begin(obj.Name) / end(); the builders call
report(text). The editor shows for_(obj.Name) on its page. The report view
still gets every text, but only once (the editor rebuilds on every change).
"""
import re

try:
    import FreeCAD
except ImportError:          # unit tests without FreeCAD
    FreeCAD = None

_active = None
_listen = {}
_printed = set()

# "[Korpus] ", "[Innenausbau] " etc. in front: removed for the page
_PREFIX = re.compile(r"^\s*\[[^\]]*\]\s*")


def begin(name):
    """A cabinet rebuilds: empty its list."""
    global _active
    _active = name
    _listen[name] = []


def end():
    global _active
    _active = None


def report(text):
    """Note for the user: into the list of the cabinet that is building, and
    (once per text) into the report view."""
    text = str(text)
    if text not in _printed:
        _printed.add(text)
        if FreeCAD is not None:
            # as a message, not a warning: FreeCAD shows every new warning as a
            # message box, many at once (user 2026-11-27); the editor shows the
            # notes itself
            FreeCAD.Console.PrintMessage(text if text.endswith("\n") else text + "\n")
    if _active is None:
        return
    short = _PREFIX.sub("", text.strip())
    list_ = _listen.setdefault(_active, [])
    if short and short not in list_:
        list_.append(short)


def for_(name):
    """Notes of this cabinet's last build."""
    return list(_listen.get(name, []))
