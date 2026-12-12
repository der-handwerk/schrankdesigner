<!-- ENTWURF 2026-11-29 (R1): Platzhalter in [eckigen Klammern] fuellt der Nutzer -->
# SchrankDesigner

Parametric cabinets for FreeCAD. Design a cabinet by its sizes, and
SchrankDesigner builds every board, front, drawer and connector for you.
Change a size and everything follows.

The user interface follows FreeCAD's language setting: English or German.
More languages can be added (see `translations/README.md`).

## What it does (first release)

- **Carcass:** sides, top, bottom, back panel (grooved, rebated or
  surface-mounted), plinth or feet, outer sides, rails, edge banding per edge.
- **Inside and fronts:** dividers, shelves, doors with hinges, drawers
  (dovetailed, Actro and Hettich systems, built-in and behind a door), with
  real runner and hinge positions.
- **Cut list:** all boards of the ticked cabinets, with oversize, as a list
  and as PDF.

## Coming next

One release about every week:

1. Worktops, filler strips, cabinets side by side and moving them.
2. Part drawings, materials and decors, cutting plan.
3. Connectors (dowels, Minifix, Clamex, Domino), cut-outs.
4. Room with sloped ceilings, windows and doors, cabinets cut by the slope.
5. Sending fronts to der-handwerk.com.

## Install

**Addon Manager (custom repository):** until SchrankDesigner is listed in
the Addon Manager, add it once by hand:

1. *Edit → Preferences → Addon Manager*, under *Custom repositories* add
   `https://github.com/derhandwerkcom/schrankdesigner` with branch `main`.
2. *Tools → Addon manager*, search for *SchrankDesigner*, install, restart
   FreeCAD.

Once it is listed, step 1 is no longer needed.

**By hand:** copy this folder into FreeCAD's `Mod` folder, named `SchrankDesigner`, and restart:

- Windows: `%APPDATA%\FreeCAD\v1-1\Mod\SchrankDesigner`
- Linux: `~/.local/share/FreeCAD/v1-1/Mod/SchrankDesigner`
- macOS: `~/Library/Application Support/FreeCAD/v1-1/Mod/SchrankDesigner`

Needs FreeCAD 1.1 or newer. Used on Windows and Linux. macOS is not
tested yet.

## First steps

1. Choose the workbench *SchrankDesigner*.
2. Click *New cabinet*. On the first start you are asked to check the
   default values (board thickness, gaps, drawer fittings).
3. Set width, height and depth. Click a part in 3D to edit it.
4. *Cut list* lists all boards of your cabinets.

## Your files

Settings and per-file values live in FreeCAD's user folder, under
`SchrankDesigner/`, not in the addon folder. An update does not touch them.

## Feature switches

SchrankDesigner is released step by step. Some features are already in
the code but switched off. You may switch them on for yourself: create
`feature_switches.json` in the folder `SchrankDesigner/` of FreeCAD's user
folder, for example `{"room": true}`. The names are listed in
`feature_switches.py`. Please keep it quiet online until they are released.
Thank you!

## Ordering

[Cabinets, veneered fronts, hinges or drawers can be ordered from
der-handwerk.de. Short text and link: you decide.]

## License

Copyright (C) 2026 Tim Gnepper

SchrankDesigner is free software: you can redistribute it and/or modify
it under the terms of the GNU General Public License as published by the
Free Software Foundation, either version 3 of the License, or (at your
option) any later version. See [LICENSE](LICENSE).
