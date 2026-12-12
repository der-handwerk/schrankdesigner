"""
custom_sizes.py - own dimensions on the part sheets (D428, user
2026-11-27/28: part sheets first, the dimensions follow size changes).

The SVG sheets are made new on every run; a dimension drawn by hand would
be gone. So each dimension is stored on the cabinet (property
"CustomSizes", JSON {part_id: [dim, ...]}) and drawn on every run.

A dimension: {"a": anchor, "b": anchor, "direction": "h" | "v"}
  h = horizontal (along the sheet length), v = vertical.
An anchor:
  {"type": "edge", "edge": "left" | "right" | "bottom" | "top"}
      the finished edge (with band) of the part
  {"type": "feature", "kind": "hole" | "slot" | "cut_out",
   "u0": mm, "v0": mm}
      a hole, groove or cut-out; u0/v0 from the lower left core corner when
      it was made. When drawing, the nearest feature of this kind (at most
      CATCH mm away): so the dimension follows when the cabinet changes size.
      If none is left, the dimension is dropped.

The maths is pure (no FreeCAD, unit tested); the editor field is at the
bottom (DimsBlock).
"""

import json
import i18n

_tr = i18n.translator("custom_sizes")

CATCH = 60.0                          # mm: how far a feature may move
EDGES = ("left", "right", "bottom", "top")
FEATURES = ("hole", "slot", "cut_out")


def read(obj, part_id=None):
    """All dimensions ({part_id: [...]}) or those of one part."""
    try:
        raw = json.loads(getattr(obj, "CustomSizes", "") or "{}")
    except (ValueError, TypeError):
        raw = {}
    if not isinstance(raw, dict):
        raw = {}
    if part_id is None:
        return raw
    list_ = raw.get(part_id) or []
    return [m for m in list_ if isinstance(m, dict)]


def write(obj, part_id, list_):
    all_ = read(obj)
    if list_:
        all_[part_id] = list_
    else:
        all_.pop(part_id, None)
    text = json.dumps(all_, ensure_ascii=False) if all_ else ""
    if getattr(obj, "CustomSizes", "") != text:
        obj.CustomSizes = text


def _middle(f):
    """(u, v) of a feature (middle), core middle as origin, or None."""
    if f.get("kind") in ("hole", "slot") and "u" in f and "v" in f:
        return float(f["u"]), float(f["v"])
    if f.get("kind") == "cut_out" and f.get("rect"):
        u0, v0, w, h = f["rect"]
        return float(u0) + float(w) / 2.0, float(v0) + float(h) / 2.0
    return None


def anchor_from_feature(f, l, b):
    """Anchor for a feature (when creating)."""
    p = _middle(f)
    if p is None:
        return None
    # reference: the nearer edge (user: the dimension follows the size - a hole
    # at the top moves with the top edge)
    bu = "right" if p[0] > 0 else "left"
    bv = "top" if p[1] > 0 else "bottom"
    return {"type": "feature", "kind": f["kind"],
            "u0": round(p[0] + l / 2.0, 1), "v0": round(p[1] + b / 2.0, 1),
            "reference": [bu, bv],
            "du": round(l / 2.0 - abs(p[0]), 1), "dv": round(b / 2.0 - abs(p[1]), 1)}


def anchor_text(a, d=None):
    """Short name for the choice list."""
    if not isinstance(a, dict):
        return "?"
    if a.get("type") == "edge":
        return {"left": _tr("Edge left"), "right": _tr("Edge right"),
                "bottom": _tr("Edge bottom"), "top": _tr("Edge top")}.get(a.get("edge"), _tr("Edge"))
    name = {"hole": _tr("Hole"), "slot": "Nut", "cut_out": _tr("Cut-out")}.get(a.get("kind"), _tr("Feature"))
    if d:
        name += f" Ø{d:g}"
    return f"{name} ({a.get('u0', 0):g} / {a.get('v0', 0):g})"


def anchor_list(feats, l, b):
    """[(text, anchor)] for the choice: the four edges, then the features
    (double places only once)."""
    out = [(anchor_text({"type": "edge", "edge": k}), {"type": "edge", "edge": k}) for k in EDGES]
    seen = set()
    for f in feats:
        if f.get("kind") not in FEATURES:
            continue
        a = anchor_from_feature(f, l, b)
        if a is None:
            continue
        key = (a["kind"], a["u0"], a["v0"])
        if key in seen:
            continue
        seen.add(key)
        out.append((anchor_text(a, f.get("d") if f.get("kind") == "hole" else None), a))
    return out


def equal(a, b):
    """The same anchor (for preselecting the list)."""
    if not (isinstance(a, dict) and isinstance(b, dict)) or a.get("type") != b.get("type"):
        return False
    if a.get("type") == "edge":
        return a.get("edge") == b.get("edge")
    return a.get("kind") == b.get("kind") and abs(float(a.get("u0", 0)) - float(b.get("u0", 0))) < 0.5 \
        and abs(float(a.get("v0", 0)) - float(b.get("v0", 0))) < 0.5


def resolve(a, feats, l, b):
    """Anchor -> {"edge": name} or {"u": .., "v": ..} (core middle as origin,
    like the features), None if the feature is missing."""
    if not isinstance(a, dict):
        return None
    if a.get("type") == "edge":
        return {"edge": a.get("edge")} if a.get("edge") in EDGES else None
    reference = a.get("reference")
    if isinstance(reference, (list, tuple)) and len(reference) == 2 and "du" in a and "dv" in a:
        target_u = (l / 2.0 - float(a["du"])) * (1 if reference[0] == "right" else -1)
        target_v = (b / 2.0 - float(a["dv"])) * (1 if reference[1] == "top" else -1)
    else:
        target_u = float(a.get("u0", 0)) - l / 2.0
        target_v = float(a.get("v0", 0)) - b / 2.0
    best = None
    for f in feats:
        if f.get("kind") != a.get("kind"):
            continue
        p = _middle(f)
        if p is None:
            continue
        d = ((p[0] - target_u) ** 2 + (p[1] - target_v) ** 2) ** 0.5
        if d <= CATCH and (best is None or d < best[0]):
            best = (d, p)
    if best is None:
        return None
    return {"u": best[1][0], "v": best[1][1]}


def features(obj, part_id, feats, l, b):
    """Features "own_dim" for the part sheet. A dimension whose anchor is missing
    or doesn't fit its direction (bottom edge for a horizontal dimension) is
    dropped."""
    out = []
    for nr, m in enumerate(read(obj, part_id)):
        r = "v" if m.get("direction") == "v" else "h"
        pa, pb = resolve(m.get("a"), feats, l, b), resolve(m.get("b"), feats, l, b)
        if pa is None or pb is None or not fits(pa, r) or not fits(pb, r):
            continue
        out.append({"kind": "own_dim", "nr": nr, "direction": r, "a": pa, "b": pb})
    return out


def fits(p, direction):
    """An edge gives only one coordinate: left/right for horizontal,
    bottom/top for vertical."""
    if "edge" not in p:
        return True
    return p["edge"] in (("left", "right") if direction == "h" else ("bottom", "top"))


def coordinate(p, direction, hw, hh):
    """Value of the point in the direction, sheet coordinates (finished edges at
    +-hw / +-hh)."""
    if "edge" in p:
        return {"left": -hw, "right": hw, "bottom": -hh, "top": hh}[p["edge"]]
    return float(p["u"] if direction == "h" else p["v"])


def move(f, du, dv):
    """Move the points of an own dimension with the other features."""
    for k in ("a", "b"):
        p = f.get(k)
        if isinstance(p, dict) and "u" in p:
            p["u"] += du
            p["v"] += dv


# ── Field in the editor ────────────────────────────────────────────────────

def DimsBlock(editor, obj, part_id):
    """List of a part's own dimensions: per row from, to, direction, delete;
    below "Add size"."""
    try:
        from PySide2 import QtWidgets, QtCore
    except ImportError:
        from PySide6 import QtWidgets, QtCore
    import part_features

    tr = i18n.translator("custom_sizes")

    w = QtWidgets.QWidget()
    w._editor_own = True
    w.setObjectName("own_dims")
    lay = QtWidgets.QVBoxLayout(w)
    lay.setContentsMargins(0, 0, 0, 0)

    def part_dims():
        try:
            list_ = json.loads(obj.BuildList or "[]")
        except (ValueError, TypeError):
            list_ = []
        p = next((p for p in list_ if isinstance(p, dict) and p.get("part_id") == part_id
                  and p.get("shape") in ("board", "bounds") and float(p.get("l") or 0) > 0), None)
        if p is None:
            return None
        return float(p["l"]), float(p["b"])

    def new():
        while lay.count():
            it = lay.takeAt(0)
            if it.widget() is not None:
                it.widget().deleteLater()
            elif it.layout() is not None:
                _empty(it.layout())
        lb = part_dims()
        if lb is None:
            lay.addWidget(QtWidgets.QLabel(tr("This part has no part sheet.")))
            return
        l, b = lb
        feats = part_features.part_features(obj, part_id, l=l, b=b)
        anchor = anchor_list(feats, l, b)
        dims = read(obj, part_id)
        if dims:
            head = QtWidgets.QHBoxLayout()
            for text in (tr("from"), tr("to"), tr("Direction")):
                k = QtWidgets.QLabel(text)
                k.setStyleSheet("font-weight: 600;")
                head.addWidget(k, 1 if text != tr("Direction") else 0)
            head.addSpacing(30)
            lay.addLayout(head)
        for i, m in enumerate(dims):
            row = QtWidgets.QHBoxLayout()
            cbs = []
            for key in ("a", "b"):
                cb = QtWidgets.QComboBox()
                cb.setObjectName(f"dim_{i + 1}_{key}")
                for text, a in anchor:
                    cb.addItem(text, a)
                hits = next((j for j, (_t, a) in enumerate(anchor) if equal(a, m.get(key))), -1)
                if hits < 0:
                    cb.addItem(tr("missing: ") + anchor_text(m.get(key)), m.get(key))
                    hits = cb.count() - 1
                cb.setCurrentIndex(hits)
                cbs.append(cb)
                row.addWidget(cb, 1)
            rcb = QtWidgets.QComboBox()
            rcb.setObjectName(f"dim_{i + 1}_direction")
            rcb.addItem(tr("horizontal"), "h")
            rcb.addItem(tr("vertical"), "v")
            rcb.setCurrentIndex(1 if m.get("direction") == "v" else 0)
            row.addWidget(rcb)
            away = QtWidgets.QPushButton("✕")
            away.setObjectName(f"dim_{i + 1}_away")
            away.setToolTip(tr("Delete this dimension"))
            away.setFixedWidth(30)
            row.addWidget(away)
            lay.addLayout(row)

            def change(_x=None, i=i, cbs=cbs, rcb=rcb):
                list_ = read(obj, part_id)
                if i < len(list_):
                    list_[i] = {"a": cbs[0].currentData(), "b": cbs[1].currentData(),
                                "direction": rcb.currentData()}
                    write(obj, part_id, list_)

            def delete(_x=False, i=i):
                list_ = read(obj, part_id)
                if i < len(list_):
                    del list_[i]
                    write(obj, part_id, list_)
                QtCore.QTimer.singleShot(0, new)
            for cb in cbs + [rcb]:
                cb.currentIndexChanged.connect(change)
            away.clicked.connect(delete)
        extra = QtWidgets.QPushButton(tr("+ Dimension"))
        extra.setObjectName("dim_extra")
        extra.setToolTip(tr("A dimension of your own on the part sheet, between two edges or holes. It follows "
                            "when the size changes."
                           ))

        def extra_click(_x=False):
            list_ = read(obj, part_id)
            list_.append({"a": {"type": "edge", "edge": "left"},
                          "b": anchor[4][1] if len(anchor) > 4 else {"type": "edge", "edge": "right"},
                          "direction": "h"})
            write(obj, part_id, list_)
            QtCore.QTimer.singleShot(0, new)
        extra.clicked.connect(extra_click)
        bottom = QtWidgets.QHBoxLayout()
        bottom.addWidget(extra)
        bottom.addStretch(1)
        lay.addLayout(bottom)

    def _empty(l_):
        while l_.count():
            it = l_.takeAt(0)
            if it.widget() is not None:
                it.widget().deleteLater()
            elif it.layout() is not None:
                _empty(it.layout())

    new()
    return w
