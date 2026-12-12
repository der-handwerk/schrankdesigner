"""
planner_push.py - cabinets -> Furnier-Planer, FreeCAD side (step 5,
user 2026-11-15; ported from the old branch furnier-push, D233).

prepare(doc, cabinets) writes the STEP of the chosen cabinets (all parts
of their _Group except the connectors) and builds the sidecar
(planner_sidecar.py): visible faces in world coordinates, the whole parts
list, hardware, cup hinges. planner_client.py sends it.
"""

import json
import os
import tempfile

import FreeCAD
import Part

import planner_sidecar
import planner_client
import parts_list
import i18n

_tr = i18n.translator("planner_push")


def cabinets(doc):
    return [o for o in (doc.Objects if doc is not None else [])
            if type(getattr(o, "Proxy", None)).__name__ == "CabinetFeature"]


def _placement(obj):
    pl = obj.getGlobalPlacement() if hasattr(obj, "getGlobalPlacement") else obj.Placement
    m = pl.Rotation.toMatrix()
    return ([pl.Base.x, pl.Base.y, pl.Base.z],
            [[m.A11, m.A12, m.A13], [m.A21, m.A22, m.A23], [m.A31, m.A32, m.A33]])


def cup_hinges(obj):
    """Per door the cup hinges exactly as drawing, 3D and build list have them
    (hinge_calc.cup_hinges, one truth, D384): board, face, mounting plate,
    per hinge the cup and plate holes in the cabinet system (mm). Empty if
    there are no doors or something is missing."""
    try:
        import hinge_calc
        return hinge_calc.cup_hinges(obj)
    except Exception as e:      # noqa: BLE001 - sending must never fail on cup hinges
        FreeCAD.Console.PrintWarning(_tr("[Furnier-Planer] Cup hinges of {0} skipped: {1}").format(obj.Label, e) + "\n")
        return []


def shelf_support(obj):
    """Per board and face the shelf support holes, exactly as the drawing has
    them (shelf_supports.faces, one truth, P3). Empty if there are none or
    something is missing."""
    try:
        import shelf_supports
        return shelf_supports.faces(obj)
    except Exception as e:      # noqa: BLE001 - sending must never fail on shelf supports
        FreeCAD.Console.PrintWarning(_tr("[Furnier-Planer] Shelf supports of {0} skipped: {1}").format(obj.Label, e) + "\n")
        return []


def _build_list(obj):
    try:
        return json.loads(getattr(obj, "BuildList", "") or "[]")
    except ValueError:
        return []


def export_objects(doc, obj):
    """All parts of a cabinet with geometry, without connectors."""
    group = doc.getObject(f"{obj.Name}_Group")
    candidates = list(group.Group) if group is not None else [obj]
    out = []
    for o in candidates:
        if not o.isDerivedFrom("Part::Feature") or o.Name.startswith(f"{obj.Name}_Connector") \
                or o.Name.startswith(f"{obj.Name}_Hardware_"):
            continue
        sh = getattr(o, "Shape", None)
        if sh is not None and not sh.isNull() and sh.Faces:
            out.append(o)
    return out


def cabinet_data(obj):
    sl = _build_list(obj)
    return {"name": obj.Name, "label": obj.Label, "build_list": sl,
            "placement": _placement(obj),
            "parts": parts_list.from_cabinet(obj),
            "hardware": parts_list.hardware(sl, obj.Label),
            "hinges": cup_hinges(obj),
            "shelf_supports": shelf_support(obj),
            "size": {"width": float(obj.Width), "height": float(obj.Height), "depth": float(obj.Depth)}}


def prepare(doc, selected, target_dir=None):
    """Write the STEP + build the sidecar -> (step_path, sidecar)."""
    if not selected:
        raise planner_client.PlannerError(_tr("No cabinet selected."))
    try:
        doc.recompute()
    except Exception:
        pass
    objs = []
    for k in selected:
        objs += export_objects(doc, k)
    if not any("_Part_" in o.Name for o in objs):
        raise planner_client.PlannerError(
            _tr("No cabinet parts found. Please recompute (F5) and send again."))
    target_dir = target_dir or tempfile.mkdtemp(prefix="furnier_")
    basis = "".join(c if c.isalnum() or c in "-_" else "_" for c in (doc.Label or "schrank"))
    path = os.path.join(target_dir, basis + ".step")
    Part.export(objs, path)
    if not os.path.isfile(path) or os.path.getsize(path) == 0:
        raise planner_client.PlannerError(_tr("The STEP could not be written."))
    sidecar = planner_sidecar.build(doc.Label, [cabinet_data(k) for k in selected])
    return path, sidecar
