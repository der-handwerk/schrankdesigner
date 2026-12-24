"""
divider.py - equal parts in the interior (UI/UX D13, editor step E6,
user 2026-11-08).

The interior tree stays binary (divider with sub_a/sub_b). "Into n equal
parts" is a chain: the first divider has "equal": n, its sub_b a divider of
the same direction with "equal": n-1, ... down to 2. A divider with
"equal": k divides ITS space into k equal parts and sits after the first -
so the parts stay equal when the cabinet changes.

resolve_equal writes the computed clear width into lw_a before building or
drawing; all readers (builder, sketch, hole row, cup hinge) keep reading
only lw_a/lw_b.

Sizes after a cabinet change (round S, D107, user 2026-11-11): a sized
divider that no longer fits is pushed to the edge (the other part keeps
MIN_PART), never deleted. The input stays in "lw_input" - if the cabinet
grows again, it applies again. A new input in the editor replaces it
(input_set).

Deliberately without FreeCAD import.
"""

import copy
import re

MIN_PART = 100.0   # mm, smallest remaining part when adjusting (D107)


def count(div):
    """Equal count of a divider (0 = fixed sizes)."""
    try:
        n = int((div or {}).get("equal") or 0)
    except (TypeError, ValueError):
        return 0
    return n if n >= 2 else 0


def _axis(div, bounds):
    if div.get("type", "ZS") == "ZS":
        return bounds["x0"], bounds["x1"], "x0", "x1"
    return bounds["z0"], bounds["z1"], "z0", "z1"


def resolve_equal(node, bounds):
    """In the tree (in place) compute lw_a from its space for every divider
    with "equal". bounds needs x0/x1/z0/z1."""
    if not isinstance(node, dict):
        return
    div = node.get("divider")
    if not div:
        return
    thickness = float(div.get("thickness", 19))
    a0, a1, k0, k1 = _axis(div, bounds)
    n = count(div)
    if n:
        # exact, not rounded to 0.1 one after another: otherwise the last
        # part took the rest (476.2 / 476.3) and equal parts differed in the
        # cut list (user 2026-12-22); lists and drawings round when shown
        div["lw_a"] = round(max(1.0, (a1 - a0 - (n - 1) * thickness) / n), 6)
        div["lw_b"] = None
        div.pop("lw_input", None)
    else:
        _dim_adjust(div, a1 - a0 - thickness)
    if div.get("lw_a") is not None:
        pos = a0 + float(div["lw_a"])
    elif div.get("lw_b") is not None:
        pos = a1 - float(div["lw_b"]) - thickness
    else:
        return
    resolve_equal(node.get("sub_a"), dict(bounds, **{k1: pos}))
    resolve_equal(node.get("sub_b"), dict(bounds, **{k0: pos + thickness}))


def _dim_adjust(div, space):
    """Fit a sized divider into its space (both parts together) (D107). The
    input always applies (lw_input, else lw_a/lw_b); if it doesn't fit, to
    the edge with MIN_PART for the other part, half-half with very little
    room. The input then stays in lw_input."""
    on = div.get("lw_input")
    if isinstance(on, dict):
        div["lw_a"], div["lw_b"] = on.get("lw_a"), on.get("lw_b")
    side = "lw_a" if div.get("lw_a") is not None else (
        "lw_b" if div.get("lw_b") is not None else None)
    if side is None:
        return
    value = float(div[side])
    rest = min(MIN_PART, space / 2.0)
    most = space - rest
    if 0 < value <= most:
        div.pop("lw_input", None)
        return
    div["lw_input"] = {"lw_a": div.get("lw_a"), "lw_b": div.get("lw_b")}
    div[side] = round(max(1.0, min(value, most)), 1)


def fraction(v):
    """(p, q) for a fraction entry like "2/6" (front heights as fractions,
    user 2026-12-04), else None."""
    if isinstance(v, str):
        m = re.fullmatch(r"\s*(\d+)\s*/\s*(\d+)\s*", v)
        if m and int(m.group(1)) > 0 and int(m.group(2)) > 0:
            return int(m.group(1)), int(m.group(2))
    return None


def is_fractions(heights_raw):
    """True when the heights are given as fractions."""
    return any(fraction(v) for v in (heights_raw or []))


def fractions_to_mm(n, heights_raw, total_h, gap=0.0):
    """Fractions -> mm entries for heights_resolve (D59 a): a fraction is of
    ALL fronts together incl. the gaps between them, so a 2/3 front is as
    high as two 1/3 fronts plus the gap between them, and the joints line up
    with a neighbour of 3 x 1/3. total_h = the fronts without the gaps.
    The last part takes the rest (fractions that don't add up to 1)."""
    outer = float(total_h) + (n - 1) * float(gap)
    out = []
    for v in heights_raw[:n]:
        f = fraction(v)
        out.append(f[0] / f[1] * (outer + gap) - gap if f else float(v or 0))
    if 0 not in out:
        out[-1] = 0
    return out


def heights_resolve(n, heights_raw, total_h, gap=0.0):
    """Real heights of stacked parts (drawers, doors).
    heights_raw: one height per part, 0 = rest; missing/too short = all equal.
    An entry can be a fraction "1/3" (see fractions_to_mm; gap = the gap
    between the fronts).
    If the sizes no longer fit (cabinet smaller, D107): push to the edge in
    list order (row 1 in the editor first), every later part keeps MIN_PART
    (with little room total_h/n). The input list stays unchanged."""
    n = max(1, int(n))
    if not heights_raw or len(heights_raw) < n:
        return [total_h / n] * n
    if is_fractions(heights_raw):
        heights_raw = fractions_to_mm(n, heights_raw, total_h, gap)
    heights = [float(v) for v in heights_raw[:n]]
    mins = min(MIN_PART, max(0.0, total_h) / n)
    rest_idx = next((i for i, v in enumerate(heights) if v == 0), None)
    out, free, is_open = list(heights), float(total_h), n
    for i, v in enumerate(heights):
        if i == rest_idx:
            continue
        is_open -= 1
        out[i] = max(1.0, min(v, free - is_open * mins))
        free -= out[i]
    if rest_idx is not None:
        out[rest_idx] = max(1.0, free)
    return out


def heights_adjusted(n, heights_raw, total_h):
    """Indexes of the parts whose height currently differs from the input
    (D109; the rest part doesn't count)."""
    if not heights_raw or len(heights_raw) < int(n) or is_fractions(heights_raw):
        return []    # fractions always fit: they follow the cabinet
    is_ = heights_resolve(n, heights_raw, total_h)
    return [i for i, v in enumerate(heights_raw[:int(n)])
            if float(v) != 0 and abs(is_[i] - float(v)) > 0.05]


def is_adjusted(div):
    """True if the divider currently doesn't use its input (D109)."""
    return isinstance((div or {}).get("lw_input"), dict)


def input_set(div, lw_a=None, lw_b=None):
    """New input in the editor: it becomes the intent, the old input goes."""
    div["lw_a"], div["lw_b"] = lw_a, lw_b
    div.pop("lw_input", None)


def contents(node):
    """The parts of an equal chain in order (left->right or bottom->top).
    Divider without a chain: its two parts; without a divider: [node].
    (Earlier [node] also for a divider without a chain - "equal" on a sized
    divider then hung the node into itself, user 2026-11-09: "Circular
    reference detected".)"""
    div = (node or {}).get("divider")
    n = count(div)
    if not div:
        return [node]
    if not n:
        return [node.get("sub_a") or {"divider": None},
                node.get("sub_b") or {"divider": None}]
    parts = [node.get("sub_a") or {"divider": None}]
    rest = node.get("sub_b") or {"divider": None}
    rdiv = rest.get("divider")
    if n > 2 and rdiv and rdiv.get("type") == div.get("type") and count(rdiv) == n - 1:
        return parts + contents(rest)
    return parts + [rest]


def chain(typ, n, template, parts=None, cut_outs=None):
    """Node for n equal parts. template = divider data (thickness, edges,
    setback); parts = existing contents (taken in order, missing ones are
    empty, extra ones drop). cut_outs = per divider its own cut-outs (D209:
    only that one board), in order like parts; the template passes none on."""
    parts = list(parts or [])
    cut_outs = list(cut_outs or [])
    parts += [{"divider": None} for _ in range(n - len(parts))]   # one own compartment each
    if n <= 1:
        return parts[0]
    div = copy.deepcopy(template)
    div.pop("cut_outs", None)
    if cut_outs and cut_outs[0]:
        div["cut_outs"] = cut_outs[0]
    div.update({"type": typ, "equal": n, "lw_a": None, "lw_b": None})
    return {"divider": div, "sub_a": parts[0],
            "sub_b": chain(typ, n - 1, template, parts[1:], cut_outs[1:])}


def _node(root, path):
    k = root
    for step in path:
        k = k[step]
    return k


def group(root, path):
    """The group the divider at path belongs to (user 2026-11-09: all
    distances in one place): dividers of the same direction hanging on each
    other through sub_b - whether an equal chain or divided by hand.
    Returns (top path, paths of the dividers in order, parts)."""
    path = list(path)
    typ = _node(root, path)["divider"].get("type", "ZS")
    while path and path[-1] == "sub_b":
        top = (_node(root, path[:-1]).get("divider") or {})
        if top.get("type") != typ:
            break
        path = path[:-1]
    paths, parts = [], []
    q = list(path)
    k = _node(root, q)
    while k.get("divider") and k["divider"].get("type", "ZS") == typ:
        paths.append(q)
        parts.append(k.get("sub_a") or {"divider": None})
        q = q + ["sub_b"]
        k = k.get("sub_b") or {"divider": None}
    parts.append(k)
    return path, paths, parts
