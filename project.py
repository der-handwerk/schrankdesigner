"""
project.py - per-document defaults (overrides on top of the global
settings.json), e.g. material per category and grain direction per
project/file.

Layered lookup: get(doc, path, default) returns the project value if set,
else falls back to settings.get(path, default) - the same idea as the
existing pattern "global default -> object override" in settings.py, only
one level put in BEFORE it (global -> project -> object -> single part).

Stored as its own JSON file per document (project_<key>.json) - on purpose
ONLY the paths this feature brings (materials.*, doors.grain_direction,
cabinet.grain_direction), never the whole settings.json tree, so a
stray project file never shadows unrelated global settings by accident.
"""

import json
import os
import re
import uuid

import settings as ES

# Rolled once per process start - makes a document not saved yet uniquely
# identifiable across FreeCAD sessions without losing stability within a
# session (see document_key).
_SESSION_TOKEN = uuid.uuid4().hex[:8]


def document_key(doc):
    """Stable file name piece per document. None for doc=None (no active
    document). For a SAVED document: the file name (survives a FreeCAD
    restart too). For a document NOT saved yet: its internal name +
    _SESSION_TOKEN - the internal name alone would not be unique across
    sessions (FreeCAD gives it deterministically, e.g. always "Unbenannt" for
    the first new document of a session)."""
    if doc is None:
        return None
    if doc.FileName:
        basis = os.path.splitext(os.path.basename(doc.FileName))[0]
    else:
        basis = f"{doc.Name}_{_SESSION_TOKEN}"
    return re.sub(r"[^A-Za-z0-9_.-]", "_", basis) or "unnamed"


# Speed (user 2026-11-30): a new cabinet asks ~1500 values, each read the
# file again (and created the folder). Now: path per key once, content
# remembered until the file changes.
_paths = {}
_content = {}          # path -> (stamp, data)


def _path(doc):
    key = document_key(doc)
    if key is None:
        return None
    if key in _paths:
        return _paths[key]
    # in the user folder (storage.py); move an old file from the addon folder once
    import storage
    name = f"project_{key}.json"
    path = storage.with_move(os.path.join(storage.directory("projects"), name),
                            os.path.join(os.path.dirname(os.path.abspath(__file__)), name))
    _paths[key] = path
    return path


def _stamp(path):
    try:
        st = os.stat(path)
        return (st.st_mtime_ns, st.st_size)
    except OSError:
        return None


def _data(doc):
    """Remembered content (read only, don't change)."""
    path = _path(doc)
    if path is None:
        return {}
    stamp = _stamp(path)
    if stamp is None:
        return {}
    old = _content.get(path)
    if old is not None and old[0] == stamp:
        return old[1]
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        data = {}
    _content[path] = (stamp, data)
    return data


def load(doc):
    return json.loads(json.dumps(_data(doc)))


def save(doc, data):
    path = _path(doc)
    if path is None:
        return
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    _content.pop(path, None)


def _node(data, path):
    """Like settings.get, but works on an already loaded dict instead of the
    global file - returns (found: bool, value)."""
    node = data
    for part in path.split("."):
        if not isinstance(node, dict) or part not in node:
            return False, None
        node = node[part]
    return True, node


def is_set(doc, path):
    """True if the project level ITSELF (not the global fallback) holds a value
    for `path` - for telling "inherited vs. own value" apart in the file
    defaults dialog."""
    found, _ = _node(_data(doc), path)
    return found


def get(doc, path, default=None):
    """Layered lookup: project value if set, else the global default
    (settings.get), else `default`. This is the ONE place every "new
    cabinet/new sub group" default lookup for the paths of this feature should
    use instead of a bare ES.get(...)."""
    found, value = _node(_data(doc), path)
    if found:
        return json.loads(json.dumps(value)) if isinstance(value, (dict, list)) else value
    return ES.get(path, default)


def set_(doc, path, value):
    """Writes a single path into the project level (nested dict structure, same
    dot notation as settings.json)."""
    data = load(doc)
    parts = path.split(".")
    node = data
    for part in parts[:-1]:
        node = node.setdefault(part, {})
    node[parts[-1]] = value
    save(doc, data)


def remove(doc, path):
    """Removes a path from the project level again (then falls back to the
    global default) - for a "reset to the global default" action."""
    data = load(doc)
    parts = path.split(".")
    node = data
    for part in parts[:-1]:
        if not isinstance(node, dict) or part not in node:
            return
        node = node[part]
    node.pop(parts[-1], None)
    save(doc, data)
