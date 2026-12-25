"""
crash_log.py - a small crash recorder (2026-12-25).

Two Linux users had FreeCAD 26.3 close without any message right after OK
in the new-cabinet window, and FreeCAD left no crash report. Python's
faulthandler writes the Python stack of every thread into a file when the
process dies of a fatal signal (segfault, abort); afterwards it hands the
signal on, so FreeCAD's own crash reporter still runs.

  <UserAppData>/SchrankDesigner/crash_log.txt   this start (a header line,
                                                 the stack only on a crash)
  <UserAppData>/SchrankDesigner/crash_last.txt  the last start that crashed

Nothing leaves the PC: the user sends the file if they want to.
"""

import datetime
import faulthandler
import os

LOG = "crash_log.txt"
LAST = "crash_last.txt"
# what faulthandler writes on a fatal signal (Linux/macOS, Windows)
_MARKS = ("Fatal Python error", "Windows fatal exception")

_file = None        # must stay open for faulthandler


def _folder():
    import storage
    path = storage.root()
    return None if path == storage.ADDON else path


def start():
    """Keep the log of a crashed last start, then record this start.
    Returns the message for the Report view, or None."""
    global _file
    if _file is not None or faulthandler.is_enabled():
        return None                 # already on (a test runner, the console)
    folder = _folder()
    if folder is None:
        return None
    log, last = os.path.join(folder, LOG), os.path.join(folder, LAST)
    note = None
    try:
        with open(log, encoding="utf-8", errors="replace") as f:
            crashed = any(m in f.read() for m in _MARKS)
        if crashed:
            os.replace(log, last)
            note = last
    except OSError:
        pass
    _file = open(log, "w", encoding="utf-8")
    _file.write(_header() + "\n")
    _file.flush()
    faulthandler.enable(_file, all_threads=True)
    return note


def _header():
    import FreeCAD
    import platform
    import re
    version = "?"
    try:
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "package.xml"),
                  encoding="utf-8") as f:
            m = re.search(r"<version>\s*([^<\s]+)\s*</version>", f.read())
        version = m.group(1) if m else "?"
    except OSError:
        pass
    fc = ".".join(str(x) for x in FreeCAD.Version()[:3])
    return "SchrankDesigner %s, FreeCAD %s, %s %s, Python %s, started %s" % (
        version, fc, platform.system(), platform.release(), platform.python_version(),
        datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"))


# ── sending it (Feedback window) ─────────────────────────────────────────────

SENT = "crash_sent.txt"
MAX_CHARS = 15000           # the server takes 20000 for all technical details


def redact(text):
    """The home folder becomes ~ and the login name <user>: a crash report
    names paths inside the home folder."""
    home = os.path.expanduser("~")
    if home and home not in ("/", "~"):
        text = text.replace(home, "~")
    try:
        import getpass
        name = getpass.getuser()
    except Exception:       # noqa: BLE001 - no name, nothing to hide
        name = ""
    if len(name) >= 3:
        import re
        text = re.sub(r"(?<![A-Za-z0-9])%s(?![A-Za-z0-9])" % re.escape(name), "<user>", text)
    if len(text) > MAX_CHARS:
        text = text[:MAX_CHARS] + "\n[...]"
    return text


def last_report():
    """(path, text for sending, time) of the last crash, or None."""
    folder = _folder()
    if folder is None:
        return None
    path = os.path.join(folder, LAST)
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            text = f.read()
        when = datetime.datetime.fromtimestamp(os.path.getmtime(path))
    except OSError:
        return None
    return (path, redact(text), when) if text.strip() else None


def mark_sent(path):
    """Sent: not offered again (kept once as crash_sent.txt)."""
    try:
        os.replace(path, os.path.join(os.path.dirname(path), SENT))
    except OSError:
        pass
