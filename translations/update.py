"""
update.py - collect the UI source texts from the code into the .ts files
and compile the .qm files (instead of lupdate, which does not know _tr).

    python3 translations/update.py            # all SchrankDesigner_*.ts
    python3 translations/update.py --check    # exit 1 if a text has no translation

Source texts: _tr("...") where _tr = i18n.translator("<context>") in the
same module, and i18n.translate("<context>", "..."). Only plain string
literals count (no f-strings: use _tr("... {0}").format(x)).
A new text is added as unfinished, a text no longer in the code is
removed. lrelease: $LRELEASE, then PATH, then the FreeCAD AppImage copy.
"""

import ast
import glob
import os
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
import i18n  # noqa: E402

LRELEASE_FALLBACK = os.path.expanduser("~/freecad-appimage/squashfs-root/usr/lib/qt6/bin/lrelease")


def _is_i18n(node):
    """i18n, or __import__("i18n") (InitGui runs where a plain import is not kept)."""
    if isinstance(node, ast.Name):
        return node.id == "i18n"
    return (isinstance(node, ast.Call) and getattr(node.func, "id", "") == "__import__"
            and node.args and isinstance(node.args[0], ast.Constant) and node.args[0].value == "i18n")


def collect():
    """[(context, source, comment)] in code order, unique."""
    seen, out = set(), []
    for path in sorted(glob.glob(os.path.join(ROOT, "*.py"))):
        tree = ast.parse(open(path, encoding="utf-8").read(), path)
        names = {}
        for node in ast.walk(tree):
            if (isinstance(node, ast.Assign) and isinstance(node.value, ast.Call)
                    and getattr(node.value.func, "attr", getattr(node.value.func, "id", "")) == "translator"
                    and node.value.args and isinstance(node.value.args[0], ast.Constant)):
                for t in node.targets:
                    if isinstance(t, ast.Name):
                        names[t.id] = node.value.args[0].value
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            f = node.func
            fname = f.id if isinstance(f, ast.Name) else (f.attr if isinstance(f, ast.Attribute) else "")
            args = node.args
            consts = [a.value for a in args if isinstance(a, ast.Constant) and isinstance(a.value, str)]
            if fname in names and args and len(consts) == len(args) and 1 <= len(args) <= 2:
                key = (names[fname], consts[0], consts[1] if len(consts) > 1 else "")
            elif (fname in ("translate", "noop") and isinstance(f, ast.Attribute) and _is_i18n(f.value)
                  and len(args) >= 2 and len(consts) == len(args)):
                key = (consts[0], consts[1], consts[2] if len(consts) > 2 else "")
            else:
                continue
            if key not in seen:
                seen.add(key)
                out.append(key)
    return out


def write_ts(path, lang, entries, old):
    """entries [(context, source, comment)], old {(context, source, comment): translation}."""
    root = ET.Element("TS", {"version": "2.1", "language": lang, "sourcelanguage": "en"})
    by_ctx = {}
    for ctx, src, com in entries:
        by_ctx.setdefault(ctx, []).append((src, com))
    for ctx in sorted(by_ctx):
        c = ET.SubElement(root, "context")
        ET.SubElement(c, "name").text = ctx
        for src, com in by_ctx[ctx]:
            m = ET.SubElement(c, "message")
            ET.SubElement(m, "source").text = src
            if com:
                ET.SubElement(m, "comment").text = com
            tr = old.get((ctx, src, com))
            t = ET.SubElement(m, "translation")
            if tr:
                t.text = tr
            else:
                t.set("type", "unfinished")
    ET.indent(root, "    ")
    with open(path, "w", encoding="utf-8") as f:
        f.write('<?xml version="1.0" encoding="utf-8"?>\n<!DOCTYPE TS>\n')
        f.write(ET.tostring(root, encoding="unicode"))
        f.write("\n")


def lrelease():
    for c in (os.environ.get("LRELEASE"), shutil.which("lrelease"), shutil.which("lrelease-qt6"),
              LRELEASE_FALLBACK):
        if c and os.path.exists(c):
            return c
    return None


def main(argv):
    entries = collect()
    missing = 0
    for path in sorted(glob.glob(os.path.join(HERE, f"{i18n.NAME}_*.ts"))):
        lang = os.path.basename(path)[len(i18n.NAME) + 1:-3]
        old = i18n.read_ts(path)
        todo = [e for e in entries if e not in old]
        missing += len(todo)
        if "--check" in argv:
            for ctx, src, com in todo:
                print(f"{lang}: no translation [{ctx}] {src!r} {com}")
            continue
        write_ts(path, lang, entries, old)
        print(f"{os.path.basename(path)}: {len(entries)} texts, {len(todo)} without translation")
        lr = lrelease()
        if lr:
            subprocess.run([lr, "-silent", path, "-qm", path[:-3] + ".qm"], check=True)
        else:
            print("lrelease not found: .qm not updated")
    return 1 if ("--check" in argv and missing) else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
