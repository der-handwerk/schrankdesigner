"""cutting_plan.py: board optimisation on real build lists
(tests/data/parts_list_sample.json) and made-up parts."""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import cutting_plan as SP
import parts_list as TL
import cut_list as ZL

_DATA = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                     "data", "parts_list_sample.json"), encoding="utf-8"))
_STANDARD = {"cabinet": "none", "back_panel": "vertical", "fronts": "vertical"}


def _row(name, l, b, count=1, grain="", kind=""):
    return {"designation": name, "normalized": name, "cut_length": l, "cut_width": b,
            "count": count, "grain": grain, "material_kind": kind}


def _section(*rows):
    return {"rows": list(rows)}


def _count(p):
    return sum(len(pl["parts"]) for pl in p["boards"])


class TestFormat(unittest.TestCase):
    def test_per_kind_else_standard(self):
        pl = {"": [2800, 2070], "MDF": [2620, 2070]}
        self.assertEqual(SP.board_format(pl, "MDF"), (2620.0, 2070.0))
        self.assertEqual(SP.board_format(pl, "plywood"), (2800.0, 2070.0))
        self.assertEqual(SP.board_format({}, "plywood"), (2800.0, 2070.0))   # from default_settings.json
        # length is always the longer side
        self.assertEqual(SP.board_format({"": [2070, 2800]}, ""), (2800.0, 2070.0))

    def test_part_size_pre_cut(self):
        z = _row("Seite", 720, 550)
        self.assertEqual(SP.part_size(z, 0), (720.0, 550.0))
        self.assertEqual(SP.part_size(z, 5), (730.0, 560.0))


class TestPack(unittest.TestCase):
    def test_no_overlap_with_saw_blade_and_margin(self):
        a = _section(_row("Seite", 720, 550, 8), _row("Boden", 562, 550, 8),
                       _row("Fach", 562, 530, 12), _row("Leiste", 1200, 80, 6))
        p = SP.plan(a, 0, (2800, 2070), 4, 10)
        self.assertEqual(SP.overlaps(p), [])
        self.assertEqual(_count(p), 34)
        self.assertEqual(p["too_large"], [])

    def test_exact_fitting_with_kerf(self):
        # usable area 1000 x 500, two parts 498 wide + 4 saw blade = 1000
        a = _section(_row("A", 498, 500, 2))
        p = SP.plan(a, 0, (1020, 520), 4, 10)
        self.assertEqual(len(p["boards"]), 1)
        a = _section(_row("A", 499, 500, 2))
        p = SP.plan(a, 0, (1020, 520), 4, 10)
        self.assertEqual(len(p["boards"]), 2)

    def test_grain_rotates_never(self):
        # fits only rotated -> too big with grain, on the board without grain
        a = _section(_row("Tuer", 600, 900, 1, grain="along"))
        p = SP.plan(a, 0, (1000, 700), 0, 0)
        self.assertEqual([e["nr"] for e in p["too_large"]], [1])
        a = _section(_row("Tuer", 600, 900, 1))
        p = SP.plan(a, 0, (1000, 700), 0, 0)
        self.assertEqual((p["too_large"], p["boards"][0]["parts"][0]["rotated"]), ([], True))

    def test_grain_length_along_board(self):
        a = _section(_row("Front", 400, 300, 10, grain="along"))
        p = SP.plan(a, 0, (2800, 2070), 4, 10)
        self.assertTrue(all(t["l"] == 400 and not t["rotated"]
                            for pl in p["boards"] for t in pl["parts"]))

    def test_several_boards_and_waste(self):
        a = _section(_row("Gross", 1300, 1000, 5))
        p = SP.plan(a, 0, (2800, 2070), 4, 10)
        self.assertEqual(len(p["boards"]), 2)          # 4 on the first
        self.assertEqual(SP.overlaps(p), [])
        share = 5 * 1300 * 1000 / (2 * 2800 * 2070)
        self.assertAlmostEqual(p["waste"], round(1 - share, 4), places=3)

    def test_pre_cut_needs_more_space(self):
        a = _section(_row("A", 690, 2050, 4))
        self.assertEqual(len(SP.plan(a, 0, (2800, 2070), 0, 0)["boards"]), 1)
        # 4 x 700 = 2800 still fits exactly, 4 x 710 no longer
        self.assertEqual(len(SP.plan(a, 5, (2800, 2070), 0, 0)["boards"]), 1)
        self.assertEqual(len(SP.plan(a, 10, (2800, 2070), 0, 0)["boards"]), 2)


class TestReal(unittest.TestCase):
    def test_cabinets_from_probe(self):
        parts = []
        for k in ("Tueren", "Schubkaesten", "Leer"):
            parts += TL.parts(_DATA[k], k, _STANDARD)
        sec = ZL.sections(TL.merge(parts))
        for a, p in SP.all_(sec, 3, {"": [2800, 2070]}, 4.4, 10):
            self.assertEqual(SP.overlaps(p), [], ZL.title(a))
            self.assertEqual(_count(p) + sum(e["count"] for e in p["too_large"]),
                             sum(z["count"] for z in a["rows"]), ZL.title(a))
            self.assertGreaterEqual(len(p["boards"]), 1)
            # id as in the cut list (D231): letter + row
            self.assertTrue(all(t["key"].startswith(a["letter"])
                                for pl in p["boards"] for t in pl["parts"]))

    def test_percent(self):
        self.assertEqual(SP.percent(0.8234), "82 %")




class TestPlanSheets(unittest.TestCase):
    """Strips with leftovers first, parts already cut, rests (user 2026-12-21)."""

    def _section(self, rows):
        import cut_list as ZL
        out = []
        for name, l, b, n, grain in rows:
            out.append({"designation": name, "normalized": "side", "category": "cabinet",
                        "positions": [("K1", name)], "count": n, "length": l, "width": b, "d": 19.0,
                        "cut_length": l, "cut_width": b, "material": "Spanplatte", "material_kind": "chipboard",
                        "decor": "", "grain": "along" if grain else "", "edges_lw": {"L": [], "B": []}})
        return ZL.sections(out)[0]

    def test_without_leftovers_like_strips(self):
        a = self._section([("Seite", 720, 560, 4, True), ("Boden", 562, 560, 2, False)])
        p = SP.plan_sheets(a, 0, (2800, 2070), 4, 10)
        q = SP.strips(a, 0, (2800, 2070), 4, 10)
        self.assertEqual(len(p["boards"]), len(q["boards"]))
        self.assertEqual(sorted((t["x"], t["y"]) for t in p["boards"][0]["parts"]),
                         sorted((t["x"], t["y"]) for t in q["boards"][0]["parts"]))
        self.assertEqual(p["boards"][0]["source"], "full")

    def test_sheet_across(self):
        """A sheet whose Maserung runs across (M4, plywood 2500 x 1250 the
        other way): a grain part longer than the sheet width does not fit,
        without grain it may turn."""
        long_ = self._section([("Seite", 2000, 500, 1, True)])
        self.assertEqual(len(SP.plan_sheets(long_, 0, (2500, 1250), 4, 10, sheet_across=True)["too_large"]), 1)
        self.assertEqual(SP.plan_sheets(long_, 0, (2500, 1250), 4, 10)["too_large"], [])
        free = self._section([("Seite", 2000, 500, 1, False)])
        self.assertEqual(SP.plan_sheets(free, 0, (2500, 1250), 4, 10, sheet_across=True)["too_large"], [])
        short = SP.plan_sheets(self._section([("Seite", 1000, 500, 1, True)]), 0, (2500, 1250), 4, 10,
                               sheet_across=True)
        self.assertTrue(short["boards"][0]["grain_across"])

    def test_leftover_first(self):
        a = self._section([("Seite", 720, 560, 4, True), ("Boden", 562, 560, 2, False)])
        lo = [{"id": "r1", "l": 1500, "b": 600, "count": 1, "grain_along_l": True}]
        p = SP.plan_sheets(a, 0, (2800, 2070), 4, 10, leftovers=lo)
        self.assertEqual(p["boards"][0]["source"], "leftover")
        self.assertEqual(p["boards"][0]["leftover_id"], "r1")
        self.assertEqual(sum(len(b["parts"]) for b in p["boards"]), 6)
        self.assertEqual(SP.overlaps(dict(p, board=p["boards"][0]["board"], trim=0,
                                          boards=p["boards"][:1])), [])

    def test_leftover_grain_across_keeps_grain(self):
        # grain along the short side: a side (grain along 720) fits only standing
        a = self._section([("Seite", 720, 300, 1, True)])
        lo = [{"id": "r1", "l": 800, "b": 750, "count": 1, "grain_along_l": False}]
        p = SP.plan_sheets(a, 0, (2800, 2070), 4, 10, leftovers=lo)
        t = p["boards"][0]["parts"][0]
        self.assertEqual(p["boards"][0]["source"], "leftover")
        self.assertEqual((t["l"], t["b"]), (300, 720))      # drawn: 720 across the board

    def test_too_small_leftover_skipped(self):
        a = self._section([("Seite", 720, 560, 1, True)])
        lo = [{"id": "r1", "l": 500, "b": 400, "count": 3, "grain_along_l": True}]
        p = SP.plan_sheets(a, 0, (2800, 2070), 4, 10, leftovers=lo)
        self.assertEqual([b["source"] for b in p["boards"]], ["full"])

    def test_already_cut_left_out(self):
        a = self._section([("Seite", 720, 560, 4, True)])
        z = a["rows"][0]
        z["pieces"] = ["1/side_left/0", "1/side_right/0", "2/side_left/0", "2/side_right/0"]
        sig = SP.row_sig(z)
        # cabinet 1 cut: its two pieces stay out, cabinet 2 is planned
        p = SP.plan_sheets(a, 0, (2800, 2070), 4, 10, cut={"1/side_left/0": sig, "1/side_right/0": sig})
        self.assertEqual(sum(len(b["parts"]) for b in p["boards"]), 2)
        self.assertEqual(p["already_cut"], 2)
        ids = sorted(t["piece_id"] for b in p["boards"] for t in b["parts"])
        self.assertEqual(ids, ["2/side_left/0", "2/side_right/0"])
        # a new cabinet (other ID) with equal parts: nothing counts as cut
        p = SP.plan_sheets(a, 0, (2800, 2070), 4, 10, cut={"5/side_left/0": sig})
        self.assertEqual(p["already_cut"], 0)
        # the piece changed since the cut (other size, material ...): cut again
        p = SP.plan_sheets(a, 0, (2800, 2070), 4, 10, cut={"1/side_left/0": "other"})
        self.assertEqual(p["already_cut"], 0)

    def test_longer_board_only_for_long_parts(self):
        a = self._section([("Seite", 720, 560, 4, True), ("Wange", 3200, 600, 1, True)])
        p = SP.plan_sheets(a, 0, (2800, 2070), 4, 10, longer=[(4100, 2070), (5610, 2070)])
        src = [(b["source"], b["board"]) for b in p["boards"]]
        self.assertIn(("longer", (4100.0, 2070.0)), src)
        self.assertNotIn((5610.0, 2070.0), [b for _s, b in src])
        longer = [b for b in p["boards"] if b["source"] == "longer"]
        self.assertEqual(len(longer), 1)
        wange = next(z for z in a["rows"] if z["designation"] == "Wange")
        self.assertEqual(longer[0]["oversize"], [wange["key"]])
        self.assertEqual(p["too_large"], [])
        # without longer sizes the long part is too large, as before
        self.assertEqual(len(SP.plan_sheets(a, 0, (2800, 2070), 4, 10)["too_large"]), 1)

    def test_rests_big_enough(self):
        a = self._section([("Seite", 720, 560, 2, True)])
        p = SP.plan_sheets(a, 0, (2800, 2070), 4, 10, minimum=(300, 100))
        rests = p["boards"][0]["offcuts"]
        self.assertTrue(rests)
        self.assertTrue(all(r["l"] >= 300 and r["b"] >= 100 for r in rests))
        # two sides: one standing strip 720 wide; the rest beside it is the
        # whole usable width, the end of the strip keeps its grain across
        self.assertIn({"l": 2056.0, "b": 2050.0, "grain_along_l": True}, rests)
        self.assertIn({"l": 922.0, "b": 720.0, "grain_along_l": False}, rests)

    def test_fast(self):
        a = self._section([("Seite", 720, 560, 6, True), ("Boden", 562, 560, 4, False)])
        p = SP.plan_sheets(a, 0, (2800, 2070), 4, 10, fast=True)
        self.assertEqual(sum(len(b["parts"]) for b in p["boards"]), 10)
