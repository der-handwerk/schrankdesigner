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

import json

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


def strips(section, allowance, board, kerf, trim):
    """Like plan(), cut the way a panel saw works in strips (strip_plan.py,
    user 2026-12-19): full-length strips from the top, the fence measured from
    the bottom, then each strip crosscut; parts may share a piece. Same result
    as plan(), each board also has "strips" (n, y, width, fence, pieces) and
    each part strip, piece, rip, crosscut."""
    import strip_plan
    rows, pieces, too_large = {}, [], {}
    L, B = float(board[0]), float(board[1])
    for nr, z in numbers(section):
        l, b = part_size(z, allowance)
        rows[nr] = (z, l, b)
        for i in range(int(z["count"])):
            pieces.append({"key": f"{nr}/{i}", "l": l, "b": b, "grain": bool(z["grain"])})
    p = strip_plan.plan(pieces, (L, B), kerf, trim)
    for key in p["too_large"]:
        nr = int(key.split("/")[0])
        z, l, b = rows[nr]
        e = too_large.setdefault(nr, {"nr": nr, "key": z.get("key") or str(nr),
                                      "designation": cut_list.designation(z), "l": l, "b": b, "count": 0})
        e["count"] += 1
    boards = []
    for bd in p["boards"]:
        parts = []
        for t in bd["parts"]:
            nr = int(t["key"].split("/")[0])
            z = rows[nr][0]
            parts.append({"nr": nr, "key": z.get("key") or str(nr), "designation": cut_list.designation(z),
                          # l, b: drawn on the board (as plan()); along/across: in the strip
                          "x": t["x"], "y": t["y"], "l": t["w"], "b": t["h"], "rotated": t["rotated"],
                          "along": t["l"], "across": t["b"],
                          "grain": bool(z["grain"]), "contour": z.get("contour") or None,
                          "strip": t["strip"], "piece": t["piece"], "rip": t["rip"], "crosscut": t["crosscut"]})
        boards.append({"across": bd["across"], "parts": parts, "occupied": bd["occupied"], "strips": bd["strips"], "rest": bd["rest"]})
    face_parts = sum(t["l"] * t["b"] for bd in boards for t in bd["parts"])
    # across: standing strips, the saw turned (strip_plan.plan)
    return {"board": (L, B), "across": p["across"], "usable": p["usable"], "trim": p["trim"], "kerf": p["kerf"],
            "boards": boards, "too_large": sorted(too_large.values(), key=lambda e: e["nr"]),
            "face_parts": round(face_parts / 1e6, 2), "waste": p["waste"]}


# ── Strips with leftovers (user 2026-12-21, plan zuschnitt-r3.md) ─────────

def row_sig(z):
    """Stable key of a cut list row (parts_list._key as text): the record of
    cut parts (3a) finds the row again as long as the part is unchanged."""
    import hashlib
    k = parts_list._key(z)
    return hashlib.sha1(json.dumps(k, default=str, ensure_ascii=False).encode("utf-8")).hexdigest()[:16]


def section_key(section):
    """(material kind, decor, thickness) of a section: what a leftover must
    match."""
    z = section["rows"][0] if section.get("rows") else {}
    return (str(z.get("material_kind") or "").strip().lower(),
            str(z.get("decor") or "").strip().lower(), round(float(section.get("d") or 0), 1))


def _sheet_job(pieces, size, grain_across):
    """Pieces and board for strip_plan on one sheet (longer side first): a
    sheet whose grain runs along its SHORT side (a leftover cut that way)
    turns the grain parts, so their length lies across the board."""
    L, B = max(float(size[0]), float(size[1])), min(float(size[0]), float(size[1]))
    if grain_across:
        return [dict(p, l=p["b"], b=p["l"]) if p["grain"] else p for p in pieces], (L, B)
    return pieces, (L, B)


def _offcuts(bd, board, trim, kerf, across):
    """Rests of a sheet cut in strips: the band after the last strip (whole
    length) and the end of each strip -> [(along the board length, across)]."""
    L, B = board
    uL, uB = L - 2 * trim, B - 2 * trim
    frame_len = uB if across else uL
    out = []
    if bd.get("rest", 0) > 0:
        r = bd["rest"]
        out.append((r, uB) if across else (uL, r))
    for st in bd.get("strips") or []:
        if not st.get("pieces"):
            continue
        last = st["pieces"][-1]
        used = last["pos"] + last["len"] - trim
        tail = frame_len - used - kerf
        if tail > 0:
            out.append((st["width"], tail) if across else (tail, st["width"]))
    return out


def _usable(size, minimum):
    a, b = max(size), min(size)
    return a >= float(minimum[0]) - _EPS and b >= float(minimum[1]) - _EPS


def plan_sheets(section, allowance, board, kerf, trim, leftovers=(), fast=False, cut=None,
                minimum=(300.0, 100.0), grain_board=True, sheet_across=False, longer=()):
    """A section of the cut list in strips (strip_plan.py), leftovers first:
    leftovers = [{id, l, b, count, grain_along_l}] (l >= b, usable, no trim;
    grain_along_l False: the grain runs along the short side);
    each is tried, the smallest first, and keeps what fits on it; the rest
    goes on full boards (board, trimmed; sheet_across: their Maserung runs
    along the short side). cut = {piece id: row_sig} pieces
    already cut (3a, parts_list.merge "pieces"): left out while the same piece
    of the same cabinet is unchanged; a new cabinet with equal parts is planned. minimum: (length, width) a rest must have to
    become a leftover.
    -> {board, trim, kerf, boards: [{board, source ("full"|"leftover"),
        leftover_id, grain_across, across, strips, parts, occupied, rest,
        offcuts: [{l, b, grain_along_l}]}], too_large, waste, face_parts,
        already_cut}"""
    import strip_plan
    cut = cut or {}
    rows, pieces, too_large, already = {}, [], {}, 0
    for nr, z in numbers(section):
        l, b = part_size(z, allowance)
        rows[nr] = (z, l, b)
        sig, ids = row_sig(z), list(z.get("pieces") or [])
        for i in range(int(z["count"])):
            pid = ids[i] if i < len(ids) else None
            if pid and cut.get(pid) == sig:
                already += 1
                continue
            pieces.append({"key": f"{nr}/{i}", "l": l, "b": b, "grain": bool(z["grain"])})
    kerf = max(0.0, float(kerf or 0))
    trim = max(0.0, float(trim or 0))
    sheets = []

    def take(p, size, trim_, source, lo_id=None, grain_across=False, first_only=False):
        boards = p["boards"][:1] if first_only else p["boards"]
        for bd in boards:
            L, B = p["board"]
            # a rest keeps the board's grain: along its own longer side or not
            rests = [{"l": max(o), "b": min(o),
                      "grain_along_l": ((o[0] >= o[1]) != grain_across) if grain_board else None}
                     for o in _offcuts(bd, (L, B), trim_, kerf, bd["across"]) if _usable(o, minimum)]
            sheets.append(dict(bd, board=(L, B), source=source, leftover_id=lo_id, trim=trim_,
                               grain_across=grain_across, offcuts=rests))
        return {pp["key"] for bd in boards for pp in bd["parts"]}

    # leftovers: the smallest first (user: use them up), each piece of stock once
    for lo in sorted(leftovers or [], key=lambda x: float(x["l"]) * float(x["b"])):
        for _n in range(int(lo.get("count") or 1)):
            if not pieces:
                break
            across = bool(grain_board and lo.get("grain_along_l") is False)
            ps, size = _sheet_job(pieces, (lo["l"], lo["b"]), across)
            p = strip_plan.plan(ps, size, kerf, 0.0, 0, fast)
            if not p["boards"] or not p["boards"][0]["parts"]:
                break
            used = take(p, size, 0.0, "leftover", lo.get("id"), across, first_only=True)
            pieces = [x for x in pieces if x["key"] not in used]
    L, B = float(board[0]), float(board[1])
    # a sheet whose Maserung runs across (plywood 2500 x 1250 the other way,
    # M4): the grain parts lie across it, like on a leftover cut that way
    across_full = bool(grain_board and sheet_across)
    ps, _size = _sheet_job(pieces, (L, B), across_full)
    p = strip_plan.plan(ps, (L, B), kerf, trim, 0, fast) if pieces else {"boards": [], "too_large": []}
    take(p, (L, B), trim, "full", grain_across=across_full)
    # parts too big for the standard board: the smallest longer size that
    # takes them (catalog), the rest of the parts stays on standard boards
    rest = list(p.get("too_large") or [])
    for size in longer or ():
        if not rest:
            break
        ps = [x for x in pieces if x["key"] in set(rest)]
        q = strip_plan.plan(ps, (float(size[0]), float(size[1])), kerf, trim, 0, fast)
        if any(bd["parts"] for bd in q["boards"]):
            take(q, (float(size[0]), float(size[1])), trim, "longer")
        rest = list(q.get("too_large") or [])
    for key in rest:
        nr = int(key.split("/")[0])
        z, l, b = rows[nr]
        e = too_large.setdefault(nr, {"nr": nr, "key": z.get("key") or str(nr),
                                      "designation": cut_list.designation(z), "l": l, "b": b, "count": 0})
        e["count"] += 1
    boards, face_parts, face_boards = [], 0.0, 0.0
    for sh in sheets:
        parts = []
        for t in sh["parts"]:
            nr, i = (int(v) for v in t["key"].split("/"))
            z = rows[nr][0]
            ids = z.get("pieces") or []
            parts.append({"nr": nr, "key": z.get("key") or str(nr), "designation": cut_list.designation(z),
                          "x": t["x"], "y": t["y"], "l": t["w"], "b": t["h"], "rotated": t["rotated"],
                          "along": t["l"], "across": t["b"], "grain": bool(z["grain"]),
                          "contour": z.get("contour") or None, "sig": row_sig(z),
                          "piece_id": ids[i] if i < len(ids) else None,
                          "strip": t["strip"], "piece": t["piece"], "rip": t["rip"], "crosscut": t["crosscut"]})
        face_parts += sum(t["l"] * t["b"] for t in parts)
        face_boards += sh["board"][0] * sh["board"][1]
        # on a longer board: which parts needed it (did not fit the standard)
        free_l, free_b = L - 2 * trim, B - 2 * trim
        oversize = sorted({t["key"] for t in parts if sh["source"] == "longer"
                           and (max(t["l"], t["b"]) > free_l or min(t["l"], t["b"]) > free_b)})
        boards.append({"oversize": oversize,
                       "board": sh["board"], "source": sh["source"], "leftover_id": sh["leftover_id"],
                       "trim": sh["trim"], "grain_across": sh["grain_across"], "across": sh["across"],
                       "strips": sh["strips"], "parts": parts, "occupied": sh["occupied"],
                       "rest": sh["rest"], "offcuts": sh["offcuts"]})
    return {"board": (L, B), "trim": trim, "kerf": kerf, "boards": boards,
            "too_large": sorted(too_large.values(), key=lambda e: e["nr"]),
            "face_parts": round(face_parts / 1e6, 2), "already_cut": already,
            "waste": round(1 - face_parts / face_boards, 4) if face_boards else 0.0}


def band_use(section, board, extra=40.0):
    """Edge band a cut board takes (K3, user 2026-12-22): per banded edge of
    each part on it its length + extra at each end (setting
    cutting.stock.edge_extra), the edges as the cut list counts them.
    -> {(kind, thickness, decor): meters}"""
    rows = dict(numbers(section))
    out = {}
    for t in board.get("parts") or []:
        z = rows.get(t["nr"])
        if z is None:
            continue
        for side, dim in (("L", z["length"]), ("B", z["width"])):
            for b in z["edges_lw"][side]:
                k = tuple(b)
                out[k] = out.get(k, 0.0) + (float(dim) + 2 * float(extra)) / 1000.0
    return {k: round(m, 3) for k, m in out.items()}


def section_board(section, boards):
    """The standard board of a section: per material kind from the settings
    (first material kind of its rows). The user's standard, also when a
    catalog sells bigger ones (user 2026-12-22: 5610 is for industry)."""
    kind = next((z.get("material_kind", "") for z in section["rows"] if z.get("material_kind")), "")
    return board_format(boards, kind)


def longer_boards(section, standard, lists):
    """Bigger sizes the catalogs offer for this board (decor + kind +
    thickness), smallest first: only for parts that don't fit the standard
    (user 2026-12-22, replaces C7 "the catalog size wins")."""
    kind = next((z.get("material_kind", "") for z in section["rows"] if z.get("material_kind")), "")
    decor = next((z.get("decor", "") for z in section["rows"] if z.get("decor")), "")
    if not decor or not lists:
        return []
    import catalog
    L, B = standard
    return [s for s in catalog.sheet_sizes(lists, kind, decor, section.get("d"))
            if s[0] > L or s[1] > B]


def all_(sections, allowance, boards, kerf, trim):
    """All sections -> [(section, plan)]; board format per material kind (first
    row of the section)."""
    out = []
    for a in sections:
        if a.get("solid") or a.get("lengths") or a.get("pressed") or a.get("listed"):
            continue        # solid wood, worktops cut to length, pressed parts, veneer / paper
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
