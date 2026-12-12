# Aufmass format v2

Files exchanged between the Aufmass app (phone) and SchrankDesigner (FreeCAD).
Specification: SPEC_v1.md (Aufmass project).

- `catalog_v2.json` – the shared item catalog. Generated from `wall_items.py` with `python3 survey.py`;
  a unit test fails when they differ.
- `aufmass-v2.schema.json` – JSON Schema of `aufmass.json`.
- `examples/` – sample files used by the tests and for trying the import in FreeCAD.

A transfer file is one of:
- a ZIP with `aufmass.json`, `photos/<id>.jpg` and `Aufmass_ansehen.html` (app: Speichern),
- one HTML page (app: Teilen) with the data in `<script type="application/json" id="survey-data">`
  and each photo as `<img data-file="photos/<id>.jpg" src="data:image/jpeg;base64,...">`,
- a bare `aufmass.json`.

Version 2 (2026-12) uses English keys and values, the same words as SchrankDesigner's room.py and
wall_items.py. Version 1 files (German words, `fotos/`, `aufmass-daten`, `data-datei`) are still read:
SchrankDesigner translates them with `survey.APP_WORDS`, the app with its own copy of that table.

Open walls (2026-11-30): `room.open` lists wall indices where there is no wall (only a corner or one
wall measured, open kitchen). The corners still close the floor plan. FreeCAD draws them dashed, builds
no wall there and drops windows, doors and sockets on them (room items like a pillar stay).
