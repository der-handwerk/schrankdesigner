# Translations

SchrankDesigner's code holds English text. Every module makes its own
translator with the module name as the context (see `i18n.py`):

```python
import i18n
_tr = i18n.translator("cabinet_editor")
label.setText(_tr("Left side"))
_tr("{0} parts").format(n)           # placeholders, never f-strings inside _tr
_tr("None", "plinth")                # same English, other word in a language: a comment
```

One file per language: `SchrankDesigner_<code>.ts` (Qt Linguist format) and
the compiled `SchrankDesigner_<code>.qm`. FreeCAD loads the `.qm` that fits its
language setting (Preferences > General > Language). In console mode and in the
unit tests the `.ts` file is read directly; `SD_LANG=de` forces a language.

## After changing texts in the code

```
python3 translations/update.py
```

collects the texts from the code, merges them into every `.ts` file (new ones
are marked unfinished, removed ones are dropped) and compiles the `.qm` files
with `lrelease` (`$LRELEASE`, the `PATH`, or the copy inside the FreeCAD
AppImage). `tests/test_i18n.py` fails while a text has no German translation.

## A new language

1. Copy `SchrankDesigner_de.ts` to `SchrankDesigner_<code>.ts` (e.g. `fr`) and
   set `language="fr_FR"` in its first line.
2. Translate it, with Qt Linguist or any tool that reads `.ts` files. The
   `<source>` is the English text; replace each `<translation>`.
3. `python3 translations/update.py` to compile the `.qm`.
4. `python3 survey.py` rewrites `aufmass_format/catalog_v2.json`: the survey
   catalog then names its items in the new language too (context
   `survey_catalog`). Copy it into the Aufmass app (`app/catalog_v2.json`)
   and add the app's own language file there (see its README).

What is not in the `.ts` files:

- FreeCAD property names and their tooltips in the property view (English).
- Stored values (settings keys, JSON keys and values): always English.
- Own material and edge kinds the user typed in the settings (shown as typed;
  the built-in kinds are ids with translated names).
- The survey app (Aufmass) has its own text files (`app/i18n/<code>.json`), the
  Furnier-Planer its own texts.
