"""
cutting_plan.py - board optimisation for the cut list (step 4, user
2026-11-15, D228-D230).

Per section of the cut list (material and thickness) the parts are spread
over boards the way a panel saw cuts: only through cuts (guillotine). The
core is taken from the old cutting optimizer (D229): parts by their larger
side descending, per part the free area with the smallest rest, then split
"horizontal first" (a strip over the whole board, rip cuts inside it).
New: several sort orders are tried, the best wins; no edge band batching.

Sizes:
  - part size = pre-cut (allowance > 0) else cut size.
  - board: length x width per material kind (Settings > Zuschnitt, D228),
    the board's grain runs along its length.
  - trim: this much goes off every board edge before parts are cut
    (damaged, crooked edges).
  - saw blade: kerf between two parts.
  - parts with grain lie with their length along the board length and
    never turn; without grain they may turn.

Pure data layer - no FreeCAD/Qt, unit tested. The window is in
cutting_plan_dialog.py.
"""

import parts_list
import cut_list


_EPS = 1e-6


def board_format(boards, material_kind):
    """boards: {kind: [L, B]} from the settings, "" = default -> (L, B) for this
    material kind."""
    boards = boards if isinstance(boards, dict) else {}
    for key in (material_kind or "", ""):
        w = boards.get(key)
        try:
            l, b = float(w[0]), float(w[1])
            if l > 0 and b > 0:
                return (max(l, b), min(l, b))
        except (TypeError, ValueError, IndexError, KeyError):
            pass
    # no format for this kind and none for "": the shipped default
    # (cutting.boards, D395)
    import settings as ES
    w = ES.standard()["cutting"]["boards"][""]
    return (max(w), min(w))


def part_size(z, allowance):
    """(length, width) to cut: pre-cut with allowance > 0, else cut size."""
    if allowance and float(allowance) > 0:
        return parts_list.pre_cut(z, allowance)
    return float(z["cut_length"]), float(z["cut_width"])


# ── Guillotine core (from the old cutting optimizer's GuillotineNester) ───

def _orientations(piece):
    l, b = piece["l"], piece["b"]
    out = [(l, b, False)]
    if not piece["grain"] and abs(l - b) > _EPS:
        out.append((b, l, True))
    return out


def _best_place(piece, free, flat=True):
    """Best area fit: smallest area rest; on a tie lying (length along the
    board) or, in the second pass, standing."""
    best = None
    for i, (fx, fy, fl, fb) in enumerate(free):
        for l, b, rot in _orientations(piece):
            if l <= fl + _EPS and b <= fb + _EPS:
                score = (fl * fb - l * b, 0 if (l >= b) == flat else 1)
                if best is None or score < best[0]:
                    best = (score, i, l, b, rot)
    return best


def _one_board(pieces, usable, kerf, flat=True):
    """Packs as many pieces as possible onto one board (usable area
    usable = (L, B), origin 0/0). -> (placed, left over)."""
    free = [(0.0, 0.0, usable[0], usable[1])]
    placed, left_over = [], []
    for s in pieces:
        best = _best_place(s, free, flat)
        if best is None:
            left_over.append(s)
            continue
        _sc, i, l, b, rot = best
        fx, fy, fl, fb = free.pop(i)
        placed.append(dict(s, x=fx, y=fy, pl=l, pb=b, rotated=rot))
        # "horizontal first": at the top the full width of the area (next strip),
        # on the right only as high as the part (current strip)
        top = fb - b - kerf
        right = fl - l - kerf
        if top > _EPS:
            free.append((fx, fy + b + kerf, fl, top))
        if right > _EPS:
            free.append((fx + l + kerf, fy, right, b))
    return placed, left_over


_SORTINGS = (
    lambda s: (max(s["l"], s["b"]), s["l"] * s["b"]),     # as before
    lambda s: (s["l"] * s["b"], max(s["l"], s["b"])),
    lambda s: (s["b"], s["l"]),                            # Reihenhoehe
    lambda s: (s["l"], s["b"]),
)


def _pack(pieces, usable, kerf, key, flat):
    rest = sorted(pieces, key=key, reverse=True)
    boards = []
    while rest:
        placed, rest_new = _one_board(rest, usable, kerf, flat)
        if not placed:
            break
        boards.append(placed)
        rest = rest_new
    return boards, rest


def _largest_rest(placed, usable):
    """Rough quality of the last board: length of the free strip behind the
    last part (bigger = better offcut)."""
    if not placed:
        return usable[0]
    return usable[0] - max(p["x"] + p["pl"] for p in placed)


# ── Section ───────────────────────────────────────────────────────────────

def numbers(section):
    """The rows of a section with number 1..n (order of the cut list)."""
    return [(i + 1, z) for i, z in enumerate(section["rows"])]


def plan(section, allowance, board, kerf, trim):
    """A section of the cut list -> {board, usable, trim, kerf,
    boards: [{parts: [{nr, key, designation, x, y, l, b, rotated, grain}],
    occupied}], too_large: [{nr, key, designation, l, b, count}], face_parts,
    waste}. x/y from the board corner (trim included), x along the board
    length; occupied = part area / board area."""
    L, B = float(board[0]), float(board[1])
    margin = max(0.0, float(trim or 0.0))
    kerf = max(0.0, float(kerf or 0.0))
    usable = (L - 2 * margin, B - 2 * margin)
    pieces, too_large = [], {}
    for nr, z in numbers(section):
        l, b = part_size(z, allowance)
        s = {"nr": nr, "key": z.get("key") or str(nr),
             "designation": cut_list.designation(z), "l": l, "b": b,
             "grain": bool(z["grain"]),
             # not rectangular: the enclosing rectangle is packed, the outline only
             # drawn (contour.py)
             "contour": z.get("contour") or None}
        if _best_place(s, [(0.0, 0.0, usable[0], usable[1])]) is None:
            too_large[nr] = {"nr": nr, "key": s["key"], "designation": s["designation"],
                            "l": l, "b": b, "count": int(z["count"])}
            continue
        pieces += [dict(s) for _i in range(int(z["count"]))]

    best = None
    # all sort orders, each preferring lying and standing; the best wins
    for key, flat in [(s, l) for l in (True, False) for s in _SORTINGS]:
        boards, rest = _pack(pieces, usable, kerf, key, flat)
        score = (len(rest), len(boards),
                 -_largest_rest(boards[-1] if boards else [], usable))
        if best is None or score < best[0]:
            best = (score, boards, rest)
    _sc, boards, rest = best
    for s in rest:            # should not happen (fits on its own)
        e = too_large.setdefault(s["nr"], {"nr": s["nr"], "key": s["key"],
                                          "designation": s["designation"],
                                          "l": s["l"], "b": s["b"], "count": 0})
        e["count"] += 1

    face_board = L * B
    from_boards = []
    for placed in boards:
        parts = [{"nr": p["nr"], "key": p["key"], "designation": p["designation"],
                  "x": round(p["x"] + margin, 1), "y": round(p["y"] + margin, 1),
                  "l": p["pl"], "b": p["pb"], "rotated": p["rotated"],
                  "grain": p["grain"], "contour": p.get("contour")}
                 for p in sorted(placed, key=lambda p: (p["y"], p["x"]))]
        occupied = sum(t["l"] * t["b"] for t in parts) / face_board
        from_boards.append({"parts": parts, "occupied": round(occupied, 4)})
    face_parts = sum(t["l"] * t["b"] for p in from_boards for t in p["parts"])
    total = face_board * len(from_boards)
    return {"board": (L, B), "usable": usable, "trim": margin, "kerf": kerf,
            "boards": from_boards, "too_large": sorted(too_large.values(), key=lambda e: e["nr"]),
            "face_parts": round(face_parts / 1e6, 2),
            "waste": round(1 - face_parts / total, 4) if total else 0.0}


def all_(sections, allowance, boards, kerf, trim):
    """All sections -> [(section, plan)]; board format per material kind (first
    row of the section)."""
    out = []
    for a in sections:
        if a.get("solid"):
            continue        # solid wood doesn't come from boards
        kind = next((z.get("material_kind", "") for z in a["rows"] if z.get("material_kind")), "")
        out.append((a, plan(a, allowance, board_format(boards, kind), kerf, trim)))
    return out


def percent(share):
    """0.8234 -> "82 %"."""
    return f"{round(100 * float(share))} %"


def overlaps(p):
    """For tests: pairs of parts on one board that overlap (with saw blade),
    and parts outside the usable area."""
    error = []
    margin, kerf = p["trim"], p["kerf"]
    L, B = p["board"]
    for n, pl in enumerate(p["boards"]):
        t = pl["parts"]
        for i, a in enumerate(t):
            if (a["x"] < margin - _EPS or a["y"] < margin - _EPS
                    or a["x"] + a["l"] > L - margin + 1e-3 or a["y"] + a["b"] > B - margin + 1e-3):
                error.append(("outer", n, a["nr"]))
            for c in t[i + 1:]:
                free_x = (a["x"] + a["l"] + kerf <= c["x"] + 1e-3
                          or c["x"] + c["l"] + kerf <= a["x"] + 1e-3)
                free_y = (a["y"] + a["b"] + kerf <= c["y"] + 1e-3
                          or c["y"] + c["b"] + kerf <= a["y"] + 1e-3)
                if not (free_x or free_y):
                    error.append(("over", n, a["nr"], c["nr"]))
    return error
