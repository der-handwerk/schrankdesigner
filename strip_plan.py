"""
strip_plan.py - strip cutting for the panel saw (user 2026-12-19).

The way the workshop cuts a board:
  1. both long edges are trimmed (trim per edge),
  2. full-length strips are ripped off, from the top down; the saw measures
     from the BOTTOM edge, so each strip carries its fence setting = what stays
     below the cut,
  3. each strip is crosscut into pieces, from the left,
  4. a piece may carry several rows across the strip (one more rip), and a
     row several parts one after another (one more crosscut, user
     2026-12-20: the extra level, as CutList Optimizer cuts); those (and
     parts clearly narrower or shorter than their piece) need more cuts.

Parts of different widths may share a strip. Parts with grain keep their
length along the board length; parts without grain may turn.

Pure Python, no imports from the addon: the Furnier-Planer server runs a
pinned copy of THIS file (python3 strip_plan.py < job.json > plan.json), so
there is one arranging code for the addon and the website.

Method: per strip a 0/1 knapsack along the length (most part area), then the
room above/below each piece is filled with smaller parts (stacking). Every
strip width that a part offers is tried; the choice looks one step ahead (this
strip + what the rest needs). Four plans are compared: no stacking,
stacking, + parts one after another in a stacked row (the extra level),
+ strip widths of two parts side by side (up to 40 parts); fewer boards,
then fewer saw cuts, then the larger rest, then fewer stacked pieces wins.
"""

import json
import sys

_EPS = 1e-6
# a part narrower/shorter than its piece by more than this needs its own cut;
# less goes off when cutting to size (rough allowance)
EXTRA_CUT = 10.0
# strip choices looked at closely per step (the rest by fill ratio only);
# fewer for big jobs, so 80+ parts stay a few seconds
# strip widths from two parts side by side only up to this many parts (time)
_PAIRS_UP_TO = 40


def _look(n):
    return 6 if n <= 40 else 3 if n <= 80 else 2


def _orientations(p, max_len, max_across):
    """(along, across, rotated) that fit; grain = along the board length only."""
    out = [(p["l"], p["b"], False)]
    if not p["grain"] and abs(p["l"] - p["b"]) > _EPS:
        out.append((p["b"], p["l"], True))
    return [o for o in out if o[0] <= max_len + _EPS and o[1] <= max_across + _EPS]


def _knapsack(rest, width, length, kerf, floor=0):
    """Parts in a row along the strip, most area. -> [(part, along, across, rotated)]
    floor: the shortest piece the saw crosscuts (a shorter part takes that much)."""
    cap = length + kerf
    # used length -> (area, chain); chain = (item, previous chain)
    states = {0: (0, None)}
    for p in rest:
        opts = _orientations(p, length, width)
        if not opts:
            continue
        new = dict(states)
        for used, (area, chain) in states.items():
            for l, c, rot in opts:
                u = used + max(l, floor) + kerf
                a = area + l * c
                if u <= cap and (u not in new or new[u][0] < a):
                    new[u] = (a, ((p, l, c, rot), chain))
        # keep only states that beat every shorter one (dominance)
        states, best = {}, -1
        for u in sorted(new):
            if new[u][0] > best:
                states[u] = new[u]
                best = new[u][0]
    area, chain = max(states.values(), key=lambda s: s[0])
    out = []
    while chain:
        out.append(chain[0])
        chain = chain[1]
    return out[::-1]


# a piece: {len, rows: [[(part, along, across, rotated), ...]]}; a row is
# ripped off the piece, its parts lie one after another along it
def _row_c(row):
    return max(x[2] for x in row)


def _row_l(row, kerf):
    return sum(x[1] for x in row) + kerf * (len(row) - 1)


def _across(pc, kerf):
    return sum(_row_c(r) for r in pc["rows"]) + kerf * (len(pc["rows"]) - 1)


def _items(pc):
    return [x for r in pc["rows"] for x in r]


def _strip(rest, width, length, kerf, stack, floor=0):
    """One strip of at most this width -> (real width, area, pieces) or None.
    floor: the narrowest strip and shortest piece the saw cuts; thinner parts
    share them (rows, parts one after another) and are split later."""
    pieces = [{"len": max(l, floor), "rows": [[(p, l, c, r)]]} for p, l, c, r in _knapsack(rest, width, length, kerf, floor)]
    if not pieces:
        return None
    if stack:
        used = {id(x[0]) for pc in pieces for x in _items(pc)}
        for p in sorted((p for p in rest if id(p) not in used), key=lambda p: -p["l"] * p["b"]):
            # the tightest fit: the smallest free area the part goes into
            best = None
            for pc in pieces:
                room = width - _across(pc, kerf) - kerf
                for l, c, r in _orientations(p, pc["len"], room):
                    score = room * pc["len"] - l * c
                    if best is None or score < best[0]:
                        best = (score, pc, None, (p, l, c, r))
                # the extra level: after the parts of a row, along the piece
                for row in (pc["rows"] if stack >= 2 else ()):
                    free, rc = pc["len"] - _row_l(row, kerf) - kerf, _row_c(row)
                    for l, c, r in _orientations(p, free, rc):
                        score = free * rc - l * c
                        if best is None or score < best[0]:
                            best = (score, pc, row, (p, l, c, r))
            if best:
                if best[2] is None:
                    best[1]["rows"].append([best[3]])
                else:
                    best[2].append(best[3])
    real = max(max(_across(pc, kerf) for pc in pieces), floor)
    area = sum(x[1] * x[2] for pc in pieces for x in _items(pc))
    return real, area, pieces


def _options(rest, max_width, length, kerf, stack, _memo=None, floor=0):
    # the look-ahead asks the same leftovers again and again: remembered per plan
    if _memo is not None:
        k = (frozenset(id(p) for p in rest), max_width, stack)
        if k not in _memo:
            _memo[k] = _options(rest, max_width, length, kerf, stack, floor=floor)
        return _memo[k]
    dims = {d for p in rest for d in (p["l"], p["b"])}
    # two parts side by side in one piece (the extra level): their widths
    # added up, from the narrow sides only (few, and the usual case)
    if stack == 3 and len(rest) <= _PAIRS_UP_TO:
        narrow = sorted({p["b"] for p in rest})
        dims |= {a + b + kerf for i, a in enumerate(narrow) for b in narrow[i:]}
    # no strip under floor: a thinner width is cut at floor (more fits on
    # it); a room under floor takes no strip (it stays on the one before)
    widths = sorted({max(d, floor) for d in dims if max(d, floor) <= max_width})
    out = []
    for w in widths:
        s = _strip(rest, w, length, kerf, stack, floor)
        if s:
            out.append(s)
    # by fill ratio of the strip
    out.sort(key=lambda s: -s[1] / (s[0] * length))
    return out


def _without(rest, pieces):
    used = {id(x[0]) for pc in pieces for x in _items(pc)}
    return [p for p in rest if id(p) not in used]


def _greedy_width(rest, length, kerf, stack, memo, floor=0):
    """Total strip width the rest needs, best fill ratio each time."""
    total = 0.0
    while rest:
        opts = _options(rest, float("inf"), length, kerf, stack, memo, floor)
        if not opts:
            break
        w, _a, pieces = opts[0]
        total += w + kerf
        rest = _without(rest, pieces)
    return total


def _boards(parts, usable, kerf, stack, floor=0, fast=False):
    """-> [[(width, pieces)]] per board. fast: look only two strip choices ahead."""
    length, height = usable
    rest = list(parts)
    boards = []
    memo = {}
    while rest:
        room = height
        strips = []
        while rest:
            opts = _options(rest, room, length, kerf, stack, memo, floor)
            if not opts:
                break
            look = opts[:2 if fast else _look(len(rest))]
            w, _a, pieces = min(look, key=lambda o: (o[0] + kerf + _greedy_width(_without(rest, o[2]), length, kerf, stack, memo, floor), -o[1]))
            strips.append((w, pieces))
            rest = _without(rest, pieces)
            room -= w + kerf
        if not strips:
            break       # nothing fits an empty board (too_large is sorted out before)
        boards.append(strips)
    return boards


def _room(w, pc, kerf):
    return w - _across(pc, kerf) - kerf


def _tidy(strips, kerf, extra, floor=0):
    """After the whole board: a stacked part that needs its own crosscut moves
    to the piece (any strip) where it fits with the least length to cut off,
    best the same length (user 2026-12-19: no. 12 belongs under no. 6). Then
    every strip is as wide as its widest stack again."""
    strips = [[w, ps] for w, ps in strips]
    moved = True
    while moved:
        moved = False
        for si, (w, ps) in enumerate(strips):
            for pc in ps:
                for row in list(pc["rows"][1:]):
                    if len(row) != 1:
                        continue
                    item = row[0]
                    p, l, c, r = item
                    now = pc["len"] - l
                    if now <= extra:
                        continue
                    best = None
                    for tj, (w2, ps2) in enumerate(strips):
                        for pc2 in ps2:
                            if pc2 is pc:
                                continue
                            for l2, c2, r2 in _orientations(p, pc2["len"], _room(w2, pc2, kerf)):
                                cut = pc2["len"] - l2
                                if cut < now and (best is None or cut < best[0]):
                                    best = (cut, pc2, (p, l2, c2, r2))
                    if best:
                        pc["rows"].remove(row)
                        best[1]["rows"].append([best[2]])
                        moved = True
        for st in strips:
            st[0] = max(floor, max(_across(pc, kerf) for pc in st[1]))
    return [(w, ps) for w, ps in strips]


def _score(boards, kerf, usable, extra):
    """Fewer boards, then fewer saw cuts in all (strips, crosscuts, extra cuts;
    user 2026-12-19), then the bigger rest, then fewer stacks."""
    strips = sum(len(b) for b in boards)
    pieces = sum(len(ps) for b in boards for _w, ps in b)
    # a part needing a rip and a crosscut of its own counts twice
    extras = sum((len(pc["rows"]) > 1 or w - x[2] > extra) + (len(row) > 1 or pc["len"] - x[1] > extra)
                 for b in boards for w, ps in b for pc in ps for row in pc["rows"] for x in row)
    used = sum(w + kerf for w, _p in boards[-1]) if boards else 0
    rest = max(0, usable[1] - used + kerf) * usable[0] if boards else 0
    stacked = sum(len(_items(pc)) > 1 for b in boards for _w, ps in b for pc in ps)
    return (len(boards), strips + pieces + extras, -rest, stacked)


def plan(parts, board, kerf, trim, min_strip=0, fast=False):
    """parts: [{key, l, b, grain}] one entry per piece to cut (rough size;
    l along the board length if grain). board: (length, width).
    -> {board, usable, trim, kerf, across, boards: [{across, strips, parts,
        occupied, rest}], too_large: [keys], waste}

    Each sheet has its own direction (boards[].across, user 2026-12-20; the
    top-level across is the first sheet's). The board never turns in the
    drawing (user 2026-12-19). across = False:
    lying strips, strip 1 on top, fence = from the bottom edge to the cut.
    across = True (the saw is turned): standing strips, strip 1 on the right,
    fence = from the left edge to the cut; pieces in a strip from the top.
    strips: [{n, x, y, w, h, width, fence, pieces: [{pos, len}]}]
      (x, y, w, h: the strip on the board; fence 0 = last strip, no cut;
      pos: where the piece starts along the strip)
    parts: [{key, x, y, w, h, l, b, rotated, strip, piece, rip, crosscut}]
      x, y, w, h on the board from its top left corner (x along the length);
      l along the strip, b across it; rotated = its l is not along the
      board length.
    fast (user 2026-12-21, "fast / best"): one way of arranging instead of
    four, a shorter look-ahead; without it the result is the same as before
    (the Furnier-Planer's copy)."""
    L, B = float(max(board)), float(min(board))
    trim = max(0.0, float(trim or 0))
    kerf = max(0.0, float(kerf or 0))
    usable = (L - 2 * trim, B - 2 * trim)
    # the arranging counts in whole tenths of a millimetre (exact and fast)
    t = lambda v: int(round(float(v) * 10))
    work = [dict(p, l=t(p["l"]), b=t(p["b"]), grain=bool(p.get("grain"))) for p in parts]
    u10, k10, x10 = (t(usable[0]), t(usable[1])), t(kerf), t(EXTRA_CUT)
    # the narrowest strip the saw cuts (user 2026-12-20: not under 50-80 mm,
    # thin parts are cut together and split later)
    min_strip = max(0.0, float(min_strip or 0))
    f10 = t(min_strip)
    fits = [p for p in work if _orientations(p, u10[0], u10[1])]
    too_large = [p["key"] for p in work if not _orientations(p, u10[0], u10[1])]

    def arrange(ps, u):
        # 0 no stacking, 1 stacking, 2 + parts one after another in a row
        # (the extra level), 3 + strip widths of two parts side by side; each
        # must win on its own (more choices can mislead the look-ahead)
        if fast:
            return [_tidy(b, k10, x10, f10) for b in _boards(ps, u, k10, 1, f10, True)]
        modes = (1, 2, 3) if len(ps) <= _PAIRS_UP_TO else (1, 2)
        tries = [_boards(ps, u, k10, 0, f10)] + [[_tidy(b, k10, x10, f10) for b in _boards(ps, u, k10, m, f10)]
                                            for m in modes]
        return min(tries, key=lambda b: _score(b, k10, u, x10))

    boards10, frame = arrange(fits, u10), u10
    # strips across the board (the saw turned): a grain part keeps its length
    # along the board length, so across the strip there
    across_u = (u10[1], u10[0])
    across_ps = [dict(p, l=p["b"], b=p["l"]) if p["grain"] else p for p in fits]
    across = False
    if fits and all(_orientations(p, *across_u) for p in across_ps):
        other = arrange(across_ps, across_u)
        if _score(other, k10, across_u, x10) < _score(boards10, k10, u10, x10):
            boards10, frame, across = other, across_u, True
    # the direction per sheet (user 2026-12-20): a sheet's own parts are
    # arranged the other way too and that one is kept when it is better (a
    # sheet with two long strips lies, even when the first one stands)
    lying_of = {p["key"]: p for p in fits}
    across_of = {p["key"]: p for p in across_ps}
    sheets = []
    for b in boards10:
        keys = [x[0]["key"] for _w, ps in b for pc in ps for x in _items(pc)]
        best = (b, across)
        d, u, of = (False, u10, lying_of) if across else (True, across_u, across_of)
        ps = [of[k] for k in keys]
        if all(_orientations(p, *u) for p in ps):
            alt = arrange(ps, u)
            if len(alt) == 1 and _score(alt, k10, u, x10) < _score([b], k10, frame, x10):
                best = (alt[0], d)
        sheets.append(best)

    mm = lambda v: v / 10

    # frame: x along the strips, y across them from the first strip; to the
    # board: lying strips as they are, standing strips turned (first strip on
    # the right, the start of a strip at the top)
    def place(fx, fy, along, acr, turned):
        if not turned:
            return fx, fy, along, acr
        return L - fy - acr, fx, acr, along

    out = []
    placed_area = 0.0
    for strips, turned in sheets:
        frame = across_u if turned else u10
        height = mm(frame[1])
        place_b = lambda fx, fy, along, acr: place(fx, fy, along, acr, turned)
        fy, below = trim, height
        s_out, p_out = [], []
        for n, (w10, pieces) in enumerate(strips, 1):
            w = mm(w10)
            below -= w + kerf
            # the last strip keeps a rest too thin to cut off (split later)
            if n == len(strips) and 0 < below < min_strip:
                w, below = w + below + kerf, 0.0
            fx = trim
            pc_out = []
            # wide to narrow across the strip, then long to short (user
            # 2026-12-19: calmer to look at); the order changes no cut
            for k, pc in enumerate(sorted(pieces, key=lambda pc: (-_across(pc, k10), -pc["len"])), 1):
                ln = mm(pc["len"])
                yy = fy
                rows = sorted(pc["rows"], key=lambda r: -_row_c(r))
                for row in rows:
                    xx = fx
                    for p, l10, c10, rot in row:
                        l, c = mm(l10), mm(c10)
                        x, y, dw, dh = place_b(xx, yy, l, c)
                        p_out.append({"key": p["key"], "x": round(x, 1), "y": round(y, 1), "w": dw, "h": dh,
                                      "l": l, "b": c, "rotated": rot != (turned and not p["grain"]), "strip": n, "piece": k,
                                      "rip": len(rows) > 1 or w - c > EXTRA_CUT,
                                      "crosscut": len(row) > 1 or ln - l > EXTRA_CUT})
                        placed_area += l * c
                        xx += l + kerf
                    yy += mm(_row_c(row)) + kerf
                pc_out.append({"pos": round(fx, 1), "len": ln})
                fx += ln + kerf
            x, y, dw, dh = place_b(trim, fy, frame[0] / 10, w)
            s_out.append({"n": n, "x": round(x, 1), "y": round(y, 1), "w": dw, "h": dh,
                          "width": w, "fence": max(0.0, round(below, 1)), "pieces": pc_out})
            fy += w + kerf
        occupied = sum(p["l"] * p["b"] for p in p_out) / (L * B)
        out.append({"across": turned, "strips": s_out, "parts": p_out, "occupied": round(occupied, 4),
                    "rest": round(max(0.0, height - (fy - trim)), 1)})
    total = L * B * len(out)
    # across: the first sheet's direction (each sheet has its own)
    return {"board": (L, B), "usable": usable, "trim": trim, "kerf": kerf,
            "across": sheets[0][1] if sheets else across,
            "boards": out, "too_large": too_large,
            "waste": round(1 - placed_area / total, 4) if total else 0.0}


def overlaps(p):
    """For tests: pairs of parts on one board that overlap (with saw blade),
    and parts outside the usable area."""
    error = []
    trim, kerf = p["trim"], p["kerf"]
    L, B = p["board"]
    for n, bd in enumerate(p["boards"]):
        t = bd["parts"]
        for i, a in enumerate(t):
            if (a["x"] < trim - 1e-3 or a["y"] < trim - 1e-3
                    or a["x"] + a["w"] > L - trim + 1e-3 or a["y"] + a["h"] > B - trim + 1e-3):
                error.append(("outer", n, a["key"]))
            for c in t[i + 1:]:
                free_x = a["x"] + a["w"] + kerf <= c["x"] + 1e-3 or c["x"] + c["w"] + kerf <= a["x"] + 1e-3
                free_y = a["y"] + a["h"] + kerf <= c["y"] + 1e-3 or c["y"] + c["h"] + kerf <= a["y"] + 1e-3
                if not (free_x or free_y):
                    error.append(("over", n, a["key"], c["key"]))
    return error


if __name__ == "__main__":
    # job: {"parts": [...], "board": [L, B], "kerf": 4, "trim": 10, "min_strip": 60}
    job = json.load(sys.stdin)
    json.dump(plan(job["parts"], job["board"], job.get("kerf", 4), job.get("trim", 10), job.get("min_strip", 0),
                   bool(job.get("fast"))), sys.stdout)
