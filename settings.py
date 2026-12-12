"""
settings.py - global defaults for cabinet/drawer objects, with sync for
fields not overridden per object.

Values are the start values of a new object (see CabinetFeature.__init__
(fields.create) / DrawerFeature.__init__).

Each object also remembers (property "Overridden", JSON list of field
names) which fields differ from the default on purpose. When a value in
settings.json changes (through the settings dialog),
sync_document() updates all objects in the document whose field is NOT
overridden - fields changed per object stay untouched. A field "unlocks"
by itself as soon as its value equals the current default again (see
update_override).

Two files (D395, user 2026-11-25): default_settings.json in the
addon (all values, shipped, never written) and the own settings.json
in the user folder, which holds ONLY the differences. get() reads the own
one before the default. New values of an update arrive by themselves.
"""

import json
import os

# in FreeCAD's user folder, not in the addon folder (storage.py)
import storage
_PATH = storage.settings_path()
_STANDARD_PATH = storage.standard_path()

_cache = None

# ── Field name (FreeCAD property) -> settings path ───────────────────────────
# One source for every place that needs to know "which property belongs to
# which settings.json path" (override tracking, document sync).
# Override compare, sync and field() (value of a property an older file
# still lacks).

# derived from the cabinet field table (fields.py), so the two can't drift
import fields as _fields
CABINET_FIELD_TO_PATH = _fields.SETTING_OF

DRAWER_FIELD_TO_PATH = {
    "SideThickness":   "drawer_boxes.wall_thickness",
    "BottomThickness":  "drawer_boxes.bottom_thickness",
    "BottomHeight":    "drawer_boxes.bottom_height_built_in",
    "GrooveDepth":      "drawer_boxes.groove_depth",
    "FingerPitch": "drawer_boxes.finger_pitch",
    "FirstFinger":  "drawer_boxes.first_finger",
}

_PROXY_FIELD_MAPS = {
    "CabinetFeature":     CABINET_FIELD_TO_PATH,
    "DrawerFeature": DRAWER_FIELD_TO_PATH,
}


def _lies(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=4)
        f.write("\n")


def _mix(basis, top):
    """base with top over it (nested), both stay unchanged."""
    out = dict(basis)
    for k, v in top.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _mix(out[k], v)
        else:
            out[k] = v
    return out


def _equal(a, b):
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(_equal(a[k], b[k]) for k in a)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(_equal(x, y) for x, y in zip(a, b))
    return _normalized(a) == _normalized(b)


def _deviation(data, standard):
    """Only the values from data that differ from the default (nested)."""
    out = {}
    for k, v in data.items():
        s = standard.get(k) if isinstance(standard, dict) else None
        if isinstance(v, dict) and isinstance(s, dict):
            rest = _deviation(v, s)
            if rest:
                out[k] = rest
        elif k not in (standard or {}) or not _equal(v, s):
            out[k] = v
    return out


_standard_cache = None


def standard():
    """The shipped defaults (never change at runtime)."""
    global _standard_cache
    if _standard_cache is None:
        _standard_cache = _lies(_STANDARD_PATH)
    return _standard_cache


def load():
    """Defaults with the own differences over them (cached). If the own file
    still holds a value equal to the default (old full copy), it goes once;
    a backup next to it first."""
    global _cache
    if _cache is None:
        std = standard()
        own = _converted(_lies(_PATH))
        rest = _deviation(own, std)
        if own and rest != own and _real_file():
            try:
                backup = _PATH[:-5] + ".before_cleanup.json"
                if not os.path.exists(backup):
                    _write(backup, own)
                _write(_PATH, rest)
            except OSError:
                pass
        _cache = _mix(std, rest)
        import file_format
        _cache["format"] = file_format.FORMAT      # save() keeps it in the own file
    return _cache


def _real_file():
    """Only the real file in the user folder is rewritten (without FreeCAD
    it lives in the addon folder: that one stays untouched)."""
    return os.path.exists(_PATH) and os.path.dirname(os.path.abspath(_PATH)) != storage.ADDON


def _converted(own):
    """The own settings brought to today's format (file_format.py,
    SETTINGS_STEPS), written back once with a backup of the old file."""
    import file_format
    if not own:
        return own
    try:
        version = int(own.get("format") or 1)
    except (TypeError, ValueError):
        version = 1
    if version >= file_format.FORMAT:
        return own
    new = file_format.upgrade_dict(own, file_format.SETTINGS_STEPS)
    if _real_file():
        try:
            backup = _PATH[:-5] + f".before_format_{file_format.FORMAT}.json"
            if not os.path.exists(backup):
                _write(backup, own)
            _write(_PATH, new)
        except OSError:
            pass
    return new


def new_load():
    """Drop the cache - e.g. after editing the JSON file outside."""
    global _cache
    _cache = None
    return load()


def save(data):
    """data = the complete settings (e.g. from the dialog); only what differs
    from the default goes into the own file."""
    _write(_PATH, _deviation(data, standard()))
    new_load()


def get(path, default=None):
    """
    Reads a value by dotted path, e.g. get("drawers.wall_thickness").
    Every path is in default_settings.json (D395, a unit test checks
    this for every fixed name in the code); `default` only for names made at
    runtime.
    """
    node = load()
    for part in path.split("."):
        if not isinstance(node, dict) or part not in node:
            return default
        node = node[part]
    return node


def _normalized(value):
    """Normalised for comparing: FreeCAD often returns length properties as
    float, JSON sometimes as int - 19 and 19.0 count as equal."""
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return round(float(value), 6)
    return value


def _overrides_read(obj):
    try:
        raw = getattr(obj, "Overridden", "") or "[]"
        return set(json.loads(raw))
    except (ValueError, TypeError):
        return set()


def _overrides_write(obj, overrides):
    if hasattr(obj, "Overridden"):
        obj.Overridden = json.dumps(sorted(overrides), ensure_ascii=False)


def update_override(obj, field, path, current_value):
    """
    Call after writing `field` on `obj`: compares `current_value` with the
    current default at `path` and marks the field as overridden or (again)
    following the default. No effect if `obj` has no "Overridden" property.
    """
    if not hasattr(obj, "Overridden"):
        return
    overrides = _overrides_read(obj)
    global_value = get(path)
    if _normalized(current_value) != _normalized(global_value):
        overrides.add(field)
    else:
        overrides.discard(field)
    _overrides_write(obj, overrides)


def sync_document(doc, changed_paths):
    """
    changed_paths: {path: new_value} - only paths really changed in the
    settings dialog.

    Writes new_value onto every cabinet/drawer object in `doc` whose field
    for this path is NOT overridden. Overridden fields stay untouched.
    Returns (updated_objects, updated_fields) as counts.
    """
    if doc is None or not changed_paths:
        return 0, 0

    objects_affected = set()
    fields_total = 0

    for obj in doc.Objects:
        proxy = getattr(obj, "Proxy", None)
        if proxy is None:
            continue
        field_map = _PROXY_FIELD_MAPS.get(type(proxy).__name__)
        if field_map is None:
            continue

        overrides = _overrides_read(obj)
        new = {}
        for field, path in field_map.items():
            if path not in changed_paths or field in overrides:
                continue
            if not hasattr(obj, field):
                continue
            new_value = changed_paths[path]
            if _normalized(getattr(obj, field)) == _normalized(new_value):
                continue
            if obj.getTypeIdOfProperty(field) == "App::PropertyEnumeration" \
               and new_value not in obj.getEnumerationsOfProperty(field):
                continue
            new[field] = new_value
        if not new:
            continue

        if type(proxy).__name__ == "CabinetFeature":
            # through the cabinet model, so its rules follow (D554)
            import model
            m = model.CabinetModel(obj)
            m.apply_settings(new)
            fields_total += len(m.write())
            changed = True
        else:
            changed = False
            for field, new_value in new.items():
                try:
                    setattr(obj, field, new_value)
                except Exception:
                    continue
                changed = True
                fields_total += 1

        if changed:
            objects_affected.add(obj.Name)
            obj.touch()

    return len(objects_affected), fields_total


def mark_configured():
    """
    Sets only "_configured" = true in the own file, without touching other
    values. For the first-run note (see the new cabinet command) - counts as
    seen also on "Abbrechen", so the note doesn't come with every new cabinet.
    """
    data = _lies(_PATH)
    data["_configured"] = True
    _write(_PATH, data)
    new_load()
