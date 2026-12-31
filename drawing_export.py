"""
drawing_export.py - one export of the drawings of a file (plan
zeichnung-ausgabe.md F1-F8, user 2026-12-29): the chosen cabinets and drawers
into one folder, one HTML page each, the single SVG files only on request,
the start page with the overall drawing. The window is in drawing_dialog.py.

Folder (F3):
    <folder>/<file>.html          start page (overall drawing + list)
    <folder>/<Label>.html         one per cabinet / drawer / L worktop
    <folder>/SVG/<Label>/*.svg    only with "save single SVG files"
"""

import datetime
import os
import shutil

import FreeCAD

import i18n
import svg_builder as SB

_tr = i18n.translator("drawing_export")

KINDS = ("CabinetFeature", "DrawerFeature")


def kind(o):
    """CabinetFeature, DrawerFeature or WorktopSet (an L worktop, worktop_svg)."""
    return getattr(o, "set_kind", None) or type(getattr(o, "Proxy", None)).__name__


def worktop_sets(doc):
    """The L worktops of the file, each with its own drawing set."""
    import worktop_svg
    try:
        return worktop_svg.sets(doc)
    except Exception as e:      # noqa: BLE001 - the cabinets still go out
        FreeCAD.Console.PrintWarning(_tr("[Drawing] Worktop sets: {0}").format(e) + "\n")
        return []


def objects(doc):
    """Cabinets and drawers of the file that can be drawn, in tree order."""
    return [o for o in (doc.Objects if doc is not None else []) if kind(o) in KINDS]


def _html(folder, o):
    return os.path.join(folder, SB.file_name(o.Label) + ".html")


def existing(folder, objs, start_page=False, doc=None):
    """Names whose drawings are already in the folder (F4): the start page
    and every object with its HTML page or SVG folder."""
    import overall_svg
    out = []
    if start_page and doc is not None and os.path.exists(overall_svg.start_page_path(doc, folder)):
        out.append(_tr("Start page"))
    for o in objs:
        if os.path.exists(_html(folder, o)) or os.path.isdir(SB.svg_dir(folder, o.Label)):
            out.append(o.Label)
    return out


def remove_old(folder, o):
    """Overwrite (F4 "Ja"): the object's old page and SVG folder go first,
    so no sheet of an earlier, bigger set stays behind."""
    p = _html(folder, o)
    if os.path.isfile(p):
        os.remove(p)
    d = SB.svg_dir(folder, o.Label)
    # only inside the chosen folder
    if os.path.isdir(d) and os.path.commonpath([os.path.abspath(d), os.path.abspath(folder)]) == os.path.abspath(folder):
        shutil.rmtree(d, ignore_errors=True)
    top = os.path.join(folder, "SVG")
    if os.path.isdir(top) and not os.listdir(top):
        os.rmdir(top)


def new_folder(folder):
    """F4 "In neuen Ordner": next to it, with date and time."""
    stamp = datetime.datetime.now().strftime("%Y-%m-%d_%H-%M")
    out = f"{folder}_{stamp}"
    n = 2
    while os.path.exists(out):
        out = f"{folder}_{stamp}_{n}"
        n += 1
    return out


def run(doc, folder, jobs, keep_svg=False, start_page=True, open_=True, overwrite=True):
    """jobs: [(object, sheet keys or None = all)]. Writes everything into
    folder; overwrite: remove the old files of each object first. Returns
    (pages, start page or None)."""
    import cabinet_svg
    import drawer_svg
    import overall_svg
    os.makedirs(folder, exist_ok=True)
    pages = []
    for o, selection in jobs:
        if overwrite:
            remove_old(folder, o)
        if kind(o) == "CabinetFeature":
            cabinet_svg.create_cabinet_svg(o, selection=selection, folder=folder, keep_svg=keep_svg)
        elif kind(o) == "WorktopSet":
            import worktop_svg
            worktop_svg.create(o, folder=folder, keep_svg=keep_svg)
        else:
            drawer_svg.create_drawer_svg(o, folder=folder, keep_svg=keep_svg)
        if os.path.exists(_html(folder, o)):
            pages.append(_html(folder, o))
    start = overall_svg.create(doc, folder=folder, keep_svg=keep_svg) if start_page else None
    FreeCAD.Console.PrintMessage(
        _tr("[Drawing] {0} pages written to {1}").format(len(pages) + (1 if start else 0), folder) + "\n")
    if open_:
        try:
            import open_with_system
            # start page, a single page, otherwise the folder (F2)
            open_with_system.open_(start or (pages[0] if len(pages) == 1 else folder))
        except Exception as e:
            FreeCAD.Console.PrintWarning(_tr("[Drawing] Open: {0}").format(e) + "\n")
    return pages, start
