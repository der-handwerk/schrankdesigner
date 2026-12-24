"""worktop_make.py + the worktop sections of the cut list (user 2026-12-22)."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import catalog as CA
import cut_list as ZL
import worktop_make as WM

LISTS = [{"id": "own:aj", "name": "A&J", "kind": "dealer", "shipped": False, "source": "", "date": "",
          "decors": [], "mapping": {},
          "articles": [CA.article(a) for a in (
              {"decor": "H1145", "type": "worktop", "d": 38, "l": 4100, "b": 600},
              {"decor": "H1145", "type": "worktop", "d": 38, "l": 3000, "b": 600},
              {"decor": "H1145", "type": "worktop", "d": 38, "l": 4100, "b": 900},
              {"decor": "Eiche", "type": "solid_wood", "d": 40, "l": 3000, "b": 650})]}]


class TestLengthPlan(unittest.TestCase):
    def test_stocks(self):
        self.assertEqual(WM.stocks(LISTS, "H1145", "catalog", 38, 600),
                         [(3000.0, 600.0), (4100.0, 600.0), (4100.0, 900.0)])
        self.assertEqual(WM.stocks(LISTS, "H1145", "catalog", 38, 650), [(4100.0, 900.0)])
        self.assertEqual(WM.stocks(LISTS, "Eiche", "glued_panel", 40), [(3000.0, 650.0)])
        self.assertEqual(WM.max_length(LISTS, "H1145", "catalog", 38), 4100.0)
        self.assertIsNone(WM.max_length(LISTS, "H1145", "board", 38))

    def test_plan_first_fit(self):
        stocks = WM.stocks(LISTS, "H1145", "catalog", 38, 600)
        p = WM.length_plan([("A1", 1800, 600), ("A2", 1600, 600), ("A3", 2500, 600)], stocks, 4, 10)
        # 2500 alone: shortest that takes it is 3000; 1800 + 1600 + 40 + 4 = 3444 -> 4100
        self.assertEqual([(b["stock"], [k for k, _l in b["pieces"]]) for b in p["bars"]],
                         [((3000.0, 600.0), ["A3"]), ((4100.0, 600.0), ["A1", "A2"])])
        self.assertEqual(p["bars"][1]["rest"], 4100 - 1820 - 1620 - 4)
        self.assertEqual(WM.length_plan([("A9", 5000, 600)], stocks)["too_long"], ["A9"])

    def test_solid_raw(self):
        s = WM.solid_raw(1800, 600, 40, {})
        self.assertEqual(s["raw"], (1820.0, 610.0, 45.0))
        self.assertEqual(s["strips"], 9)                         # 610 / 70 -> 9
        self.assertAlmostEqual(s["rough_m3"], 1820 * 9 * 75 * 45 / 1e9 * 1.3, places=4)


def _row(name, l, b, d, make, kind="chipboard", decor="H1145", count=1):
    return {"designation": name, "normalized": "worktop", "category": "cabinet", "positions": [("K", name)],
            "count": count, "length": l, "width": b, "d": d, "cut_length": l, "cut_width": b,
            "material": f"x {decor}", "material_kind": kind, "decor": decor, "grain": "along", "make": make,
            "edges_lw": {"L": [], "B": []}}


class TestSections(unittest.TestCase):
    def test_lengths_own_section_and_plan(self):
        rows = [_row("Arbeitsplatte", 1800, 600, 38, "catalog", count=2),
                _row("Seite", 720, 560, 38, "")]
        secs = ZL.sections(rows, solid=["solid_wood"])
        self.assertEqual([bool(a["lengths"]) for a in secs], [False, True])
        a = secs[1]
        self.assertIn("1800", ZL.values(a["rows"][0], 0)["length"])
        self.assertEqual(ZL.values(a["rows"][0], 5)["v_length"], "")          # no pre-cut
        get = {"cutting.saw_blade": 4.0, "worktop.end_allowance": 10.0}.get
        lines = ZL.make_lines(a, LISTS, get)
        self.assertEqual(len(lines), 1)
        self.assertFalse(lines[0][1])
        self.assertIn("4100", lines[0][0])
        self.assertIn(ZL.number(3.6), ZL.sum_text(a))

    def test_no_stock_is_a_warning(self):
        a = ZL.sections([_row("Arbeitsplatte", 1800, 600, 25, "catalog")], solid=[])[0]
        lines = ZL.make_lines(a, LISTS, {}.get)
        self.assertTrue(lines and lines[0][1])

    def test_solid_glued_lines(self):
        a = ZL.sections([_row("Tischplatte", 1800, 600, 40, "solid_glued", kind="solid_wood", decor="Eiche")],
                        solid=["solid_wood"])[0]
        self.assertTrue(a["solid"])
        lines = ZL.make_lines(a, [], {}.get)
        self.assertEqual(len(lines), 1)
        self.assertIn("1820", lines[0][0])
