"""
open_with_system.py - open a file or folder with the system's program
(user 2026-11-26: "Open folder" hangs / does nothing).

QDesktopServices.openUrl and webbrowser go through xdg-open or the desktop
portal on Linux and inherit the FreeCAD AppImage environment
(LD_LIBRARY_PATH, PYTHONHOME, QT_PLUGIN_PATH ...): the file manager then
does not start or FreeCAD waits. Here: an own, detached process with a
cleaned environment; Windows os.startfile, Mac "open".
"""

import os
import subprocess
import sys

# variables an AppImage/FreeCAD bundle sets that disturb other programs
# (own libraries, own Python, own Qt plugins)
_DISTURBS = ("LD_LIBRARY_PATH", "LD_PRELOAD", "PYTHONHOME", "PYTHONPATH", "QT_PLUGIN_PATH",
           "QT_QPA_PLATFORM_PLUGIN_PATH", "QML2_IMPORT_PATH", "GIO_MODULE_DIR",
           "GDK_PIXBUF_MODULE_FILE", "GDK_PIXBUF_MODULEDIR", "GTK_PATH", "GTK_EXE_PREFIX",
           "GTK_DATA_PREFIX", "GSETTINGS_SCHEMA_DIR", "XDG_DATA_DIRS_ORIG", "SSL_CERT_FILE",
           "FONTCONFIG_FILE", "FONTCONFIG_PATH", "APPDIR", "APPIMAGE", "ARGV0", "OWD")


def clean_environment(env=None):
    """Copy of the environment without the bundle variables. If the AppImage
    kept the old value under *_ORIG, that comes back."""
    env = dict(os.environ if env is None else env)
    for k in _DISTURBS:
        old = env.pop(k + "_ORIG", None)
        env.pop(k, None)
        if old:
            env[k] = old
    # XDG_DATA_DIRS: drop paths the bundle put in front (mimetypes, programs)
    dirs = env.get("XDG_DATA_DIRS", "")
    appdir = os.environ.get("APPDIR", "")
    if dirs and appdir:
        env["XDG_DATA_DIRS"] = ":".join(d for d in dirs.split(":") if not d.startswith(appdir))
    return env


def open_(path):
    """Open a file or folder with the default program, without waiting.
    True if the start worked."""
    path = os.path.abspath(path)
    try:
        if sys.platform.startswith("win"):
            os.startfile(path)                      # noqa: S606 - Absicht
            return True
        command = ["open", path] if sys.platform == "darwin" else ["xdg-open", path]
        subprocess.Popen(command, env=clean_environment(), stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True, close_fds=True)
        return True
    except Exception:
        return False
