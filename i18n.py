"""
i18n.py - translated UI text (S8, D579 a, user 2026-12-02).

The code holds English source text. Every module that shows text makes its
own translator with the module name as the context:

    import i18n
    _tr = i18n.translator("cabinet_editor")
    label.setText(_tr("Left side"))
    _tr("{0} parts").format(n)
    _tr("None", "plinth")       # same English, other German: disambiguation

The translations live in translations/SchrankDesigner_<lang>.ts (Qt
Linguist format; German first, more languages are new files).
translations/update.py collects the source texts from the code, merges them
into the .ts files and compiles the .qm files with lrelease.

Inside FreeCAD the .qm files are loaded by FreeCAD (InitGui calls
install()), so Qt translates. Where no Qt translation is loaded (console
mode, unit tests) the .ts file is read directly. The language is FreeCAD's
language setting; the environment variable SD_LANG (e.g. "de", "en")
overrides it, for tests.
"""

import os
import xml.etree.ElementTree as ET

NAME = "SchrankDesigner"
FOLDER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "translations")

# FreeCAD stores the language by its English name
_CODES = {"German": "de", "English": "en", "French": "fr", "Spanish": "es", "Italian": "it",
          "Dutch": "nl", "Polish": "pl", "Czech": "cs", "Swedish": "sv", "Danish": "da",
          "Norwegian": "no", "Finnish": "fi", "Portuguese": "pt", "Russian": "ru",
          "Hungarian": "hu", "Turkish": "tr", "Japanese": "ja", "Chinese Simplified": "zh-CN"}

_tables = {}
_param_code = None


def language():
    """Two letter code of the UI language ("en" when nothing is set)."""
    env = os.environ.get("SD_LANG")
    if env:
        return env
    global _param_code
    if _param_code is None:
        _param_code = "en"
        try:
            import FreeCAD
            name = FreeCAD.ParamGet("User parameter:BaseApp/Preferences/General").GetString("Language", "")
            if not name:
                # nothing saved: FreeCAD follows the PC's language without
                # writing it down (26.3, German PC: FreeCAD German, add-on
                # was English). Ask FreeCAD which language it really uses.
                import FreeCADGui
                name = FreeCADGui.getLocale()
            _param_code = _code(name)
        except Exception:
            pass
    return _param_code


def _code(name):
    """Two letter code of a FreeCAD language name ("German", or "de")."""
    name = (name or "").strip()
    if name in _CODES:
        return _CODES[name]
    if len(name) == 2 and name.isalpha():
        return name.lower()
    return "en"


def ts_file(lang):
    return os.path.join(FOLDER, f"{NAME}_{lang}.ts")


def read_ts(path):
    """{(context, source, comment): translation} of a .ts file (unfinished
    ones too, empty translations left out; comment "" without one)."""
    out = {}
    if not os.path.exists(path):
        return out
    root = ET.parse(path).getroot()
    for ctx in root.iter("context"):
        name = ctx.findtext("name") or ""
        for m in ctx.iter("message"):
            src = m.findtext("source")
            tr = m.find("translation")
            if src is not None and tr is not None and tr.text:
                out[(name, src, m.findtext("comment") or "")] = tr.text
    return out


def _table(lang):
    if lang not in _tables:
        _tables[lang] = read_ts(ts_file(lang))
    return _tables[lang]


def _qt_translate(context, text, comment):
    try:
        from PySide6 import QtCore
    except ImportError:
        try:
            from PySide import QtCore
        except ImportError:
            return None
    if QtCore.QCoreApplication.instance() is None:
        return None
    return QtCore.QCoreApplication.translate(context, text, comment or None)


def translate(context, text, comment=""):
    """Text in the UI language; the source text when there is no translation.
    comment: disambiguation when the same English needs other words."""
    lang = language()
    if lang == "en":
        return text
    r = _qt_translate(context, text, comment)
    if r and r != text:
        return r
    return _table(lang).get((context, text, comment), text)


def translate_to(lang, context, text, comment=""):
    """Text in a given language (not the UI language), from its .ts file;
    the source text when there is none. For data made for every language
    (the survey catalog)."""
    if lang == "en":
        return text
    return _table(lang).get((context, text, comment), text)


def languages():
    """Codes of all languages: English (the source) and one per .ts file."""
    out = {"en"}
    for name in os.listdir(FOLDER) if os.path.isdir(FOLDER) else []:
        if name.startswith(NAME + "_") and name.endswith(".ts"):
            out.add(name[len(NAME) + 1:-3])
    return sorted(out)


def noop(context, text, comment=""):
    """Marks a text for translations/update.py without translating it now
    (tables that must stay English, translated later with translate_to)."""
    return text


def translator(context):
    """_tr for a module: _tr(text, comment="") -> translate(context, text, comment)."""
    def _tr(text, comment=""):
        return translate(context, text, comment)
    _tr.context = context
    return _tr


def install():
    """Let FreeCAD load the .qm files (InitGui)."""
    import FreeCADGui
    FreeCADGui.addLanguagePath(FOLDER)
    FreeCADGui.updateLocale()
