"""
worktop_make.py - how a worktop is made (plan material-katalog.md W1-W4,
S1-S3, user 2026-12-22): "Bauart" of the worktop.

  board        from a board with edge band (as before: in the cutting plan)
  catalog      a worktop from a catalog: bought in stock lengths
               (e.g. 4100 x 600 x 38), cut to length (W2, W3)
  glued_panel  a bought glued solid wood panel (Leimholzplatte), cut to
               length like a catalog worktop (S1)
  solid_glued  glued up in the workshop from boards: solid wood section of
               the cut list with raw size, strips and rough lumber (S2)

catalog and glued_panel go into their own section of the cut list
("lengths") with a length plan: which piece from which stock length (W3).
Pure, no FreeCAD/Qt.
"""

import math

MAKES = ("board", "catalog", "glued_panel", "solid_glued")
LENGTHS = ("catalog", "glued_panel")          # cut to length from stock lengths
NO_BAND = ("glued_panel", "solid_glued")      # S3: solid wood gets no edge band


def catalog_type(make):
    """Article type in the catalogs for a make (None: not from a catalog)."""
    return {"catalog": "worktop", "glued_panel": "solid_wood"}.get(make)


def stocks(lists, decor, make, thickness, depth=0.0):
    """Stock pieces [(length, depth)] the shown catalogs offer for this decor,
    make and thickness, at least this deep; shortest first."""
    typ = catalog_type(make)
    if not typ or not lists:
        return []
    import catalog
    out = set()
    for _c, a in catalog.articles_for(lists, decor, typ):
        if a["l"] > 0 and a["b"] >= float(depth or 0) - 0.05 and abs(a["d"] - float(thickness or 0)) < 0.05:
            out.add((a["l"], a["b"]))
    return sorted(out)


def max_length(lists, decor, make, thickness):
    """Longest stock length (the worktop is split above it, D309), else None."""
    s = stocks(lists, decor, make, thickness)
    return max(l for l, _b in s) if s else None


def length_plan(pieces, stock_list, kerf=4.0, end_allowance=10.0):
    """Pieces [(key, length, depth)] -> {"bars": [{"stock": (l, b), "pieces":
    [(key, length)], "rest": mm}], "too_long": [key]}. Each piece needs its
    length + end_allowance at each end, a kerf between pieces; longest pieces
    first into the first open bar with room, a new bar is the stock size
    the open pieces fill best (W3)."""
    kerf, extra = float(kerf), 2 * float(end_allowance)
    todo = sorted(pieces, key=lambda p: -float(p[1]))
    bars, too_long = [], []

    def fill(stock, first, rest):
        """Greedy: the first piece, then every later one that still fits.
        -> (used mm, [indices of rest taken])"""
        free = stock[0] - (float(first[1]) + extra)
        taken = []
        for i, (_k, length, depth) in enumerate(rest):
            need = float(length) + extra + kerf
            if stock[1] >= float(depth) - 0.05 and free >= need:
                free -= need
                taken.append(i)
        return stock[0] - free, taken

    while todo:
        key, length, depth = todo[0]
        rest = todo[1:]
        bar = next((b for b in bars if b["stock"][1] >= float(depth) - 0.05
                    and b["free"] >= float(length) + extra + kerf), None)
        if bar is not None:
            bar["free"] -= float(length) + extra + kerf
            bar["pieces"].append((key, float(length)))
            todo = rest
            continue
        fit = [s for s in stock_list if s[1] >= float(depth) - 0.05 and s[0] >= float(length) + extra]
        if not fit:
            too_long.append(key)
            todo = rest
            continue
        # a new stock piece: the size the open pieces fill best (least
        # waste share), on a tie the shorter one
        best = max(fit, key=lambda st: (fill(st, todo[0], rest)[0] / st[0], -st[0]))
        bars.append({"stock": best, "pieces": [(key, float(length))],
                     "free": best[0] - (float(length) + extra)})
        todo = rest
    return {"bars": [{"stock": b["stock"], "pieces": b["pieces"], "rest": round(b["free"], 1)} for b in bars],
            "too_long": too_long}


def solid_raw(length, width, thickness, settings):
    """Glued up from boards (S2): raw panel, strips and rough lumber.
    settings: solid_wood.* (allowance_length/_width/_thickness, strip_width,
    strip_loss, waste_percent). -> {"raw": (l, b, d), "strips": n, "strip_width",
    "rough_m3"}"""
    def g(k, d):
        try:
            return float(settings.get(k, d))
        except (TypeError, ValueError, AttributeError):
            return d
    rl = float(length) + g("allowance_length", 20.0)
    rb = float(width) + g("allowance_width", 10.0)
    rd = float(thickness) + g("allowance_thickness", 5.0)
    sw = max(1.0, g("strip_width", 70.0))
    n = max(1, int(math.ceil(rb / sw - 1e-9)))
    rough_b = n * (sw + g("strip_loss", 5.0))
    m3 = rl * rough_b * rd / 1e9 * (1 + g("waste_percent", 30.0) / 100.0)
    return {"raw": (round(rl, 1), round(rb, 1), round(rd, 1)), "strips": n, "strip_width": sw,
            "rough_m3": round(m3, 4)}
