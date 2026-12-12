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


if __name__ == "__main__":
    unittest.main()
