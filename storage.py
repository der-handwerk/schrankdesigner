"""
storage.py - where SchrankDesigner keeps its own files (release
preparation, user 2026-11-19).

No longer in the addon folder (an update through the Addon Manager
replaces it completely, the settings would be gone), but in FreeCAD's user
folder: <UserAppData>/SchrankDesigner/
  settings.json     only the user's own changes from the defaults (D395)
  projekte/              project values per file (project.py)

The addon ships the defaults (default_settings.json in the addon
folder, never written). Without FreeCAD (unit tests) the own file lives in
the addon folder.
"""

import os
import shutil

ADDON = os.path.dirname(os.path.abspath(__file__))


def root():
    """Folder for SchrankDesigner files (created); without FreeCAD the addon
    folder."""
    try:
        import FreeCAD
        basis = FreeCAD.getUserAppDataDir()
    except Exception:
        return ADDON
    path = os.path.join(basis, "SchrankDesigner")
    try:
        os.makedirs(path, exist_ok=True)
    except OSError:
        return ADDON
    return path


def directory(name):
    """Sub folder (created); without FreeCAD the addon folder."""
    w = root()
    if w == ADDON:
        return ADDON
    path = os.path.join(w, name)
    os.makedirs(path, exist_ok=True)
    return path


def with_move(new, old):
    """New path; if the file is missing there but the old one exists: copy once."""
    if new != old and not os.path.exists(new) and os.path.exists(old):
        try:
            shutil.copy2(old, new)
        except OSError:
            return old
    return new


def settings_path():
    """The user's own settings (only changes from the defaults)."""
    return os.path.join(root(), "settings.json")


def standard_path():
    """The shipped defaults (read only)."""
    return os.path.join(ADDON, "default_settings.json")
