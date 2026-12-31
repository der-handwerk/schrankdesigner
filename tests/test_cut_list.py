"""cut_list.py on real build lists (tests/data/parts_list_sample.json)."""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import parts_list as TL
import cut_list as ZL

_DATA = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                     "data", "parts_list_sample.json"), encoding="utf-8"))
_STANDARD = {"cabinet": "none", "back_panel": "vertical", "fronts": "vertical"}


class _K:
    """Cabinet stand-in: only what parts_list.from_cabinet reads."""

    def __init__(self, label, parts, **settings):
        self.Label = label
        self.BuildList = json.dumps(parts)
        self.CabinetGrain = settings.get("cabinet", "none")
        self.BackPanelGrain = settings.get("back_panel", "vertical")
        self.FrontGrain = settings.get("fronts", "vertical")


def _with_material(parts, category_label, material, kind="chipboard", decor="U999"):
    out = json.loads(json.dumps(parts))
    for p in out:
        if p.get("label") in category_label:
            p["material"], p["material_kind"], p["decor"] = material, kind, decor
    return out


class TestText(unittest.TestCase):
    def test_number(self):
        self.assertEqual((ZL.number(325.5), ZL.number(720.0), ZL.number(0.04)), ("325,5", "720", "0"))

    def test_edges(self):
        self.assertEqual(ZL.edges_text({"L": [("abs", 2.0, "W1000")] * 2, "B": []}),
                         "L: 2× ABS 2 W1000 · B: –")
        self.assertEqual(ZL.edges_text({"L": [("", 2.0, "")], "B": [("solid_wood", 5.0, "Eiche")]}),
                         "L: 1× Edge 2 · B: 1× Solid wood 5 Eiche")

    def test_positions(self):
        self.assertEqual(ZL.positions_text([("K1", "side_left"), ("K1", "side_right"),
                                             ("K2", "side_left")]),
                         "K1: Left side, Right side; K2: Left side")


class TestSections(unittest.TestCase):
    def setUp(self):
        cabinet = ("Seite Links", "Seite Rechts", "Boden", "Deckel", "Zwischenboden",
                  "Verstellbarer Boden")
        parts = _with_material(_DATA["Tueren"], cabinet, "Spanplatte U999")
        self.sec, self.hw = ZL.list_([_K("T", parts), _K("L", _with_material(
            _DATA["Leer"], cabinet, "Spanplatte U999"))])

    def test_per_material_and_thickness(self):
        title = [ZL.title(a) for a in self.sec]
        # doors (19) and back panel (8) without own material: the carrier
        # (materials.carrier, user 2026-12-25), thick ones first
        self.assertEqual(title, ["A  Chipboard, 19 mm", "B  Chipboard, 8 mm", "C  Spanplatte U999, 19 mm"])

    def test_key(self):
        self.assertEqual([z["key"] for z in self.sec[0]["rows"]][:2], ["A1", "A2"])
        self.assertEqual(self.sec[1]["rows"][0]["key"], "B1")
        self.assertEqual((ZL.letter(0), ZL.letter(25), ZL.letter(26)), ("A", "Z", "AA"))

    def _u999(self):
        return next(a for a in self.sec if a["material"] == "Spanplatte U999")

    def test_sides_from_two_cabinets_one_row(self):
        a = self._u999()
        side = next(z for z in a["rows"] if z["normalized"] == "side")
        self.assertEqual(side["count"], 4)
        w = ZL.values(side, 0)
        self.assertEqual((w["designation"], w["count"], w["done"], w["cutting"], w["pre_cut"]),
                         ("Side", "4×", "720 × 552", "720 × 550", ""))
        self.assertEqual(w["parts"], "T: Left side, Right side; L: Left side, Right side")

    def test_sums(self):
        a = self._u999()
        expected = sum(z["cut_length"] * z["cut_width"] * z["count"]
                       for z in a["rows"]) / 1e6
        self.assertAlmostEqual(a["face_m2"], round(expected, 2))
        # front edge on 4 sides (720), 4 bottom/top (562), 1 adjustable
        # shelf (562): all along the length
        self.assertAlmostEqual(a["edges_m"][("", 2.0, "")],
                               round((4 * 720 + 4 * 562 + 562) / 1000.0, 2))

    def test_hardware_over_cabinets(self):
        b = {x["designation"]: x["count"] for x in self.hw}
        self.assertEqual(sum(n for l, n in b.items() if l.startswith("Verbinder: Schraube")), 24 + 16)


class TestPreCutAndHtml(unittest.TestCase):
    def test_columns(self):
        self.assertEqual(ZL.columns(0), ["No.", "Name", "Qty", "Cut L", "Cut W",
                                         "Finished L", "Finished W", "Edge", "Parts"])
        self.assertEqual(ZL.columns(5)[3:5], ["Pre-cut L", "Pre-cut W"])

    def test_pre_cut_cell(self):
        z = TL.merge(TL.parts(_DATA["Leer"], "K", _STANDARD))
        side = next(r for r in z if r["normalized"] == "side")
        w = ZL.values(side, 5)
        self.assertEqual((w["pre_cut"], w["v_length"], w["v_width"]), ("730 × 560", "730", "560"))
        self.assertEqual((w["length"], w["width"], w["z_length"], w["z_width"]),
                         ("720", "552", "720", "550"))

    def test_sides_row_never_split(self):
        el = [("head", 30, None), ("section", 19, "A")] + [("part", 14, i) for i in range(20)]
        s = ZL.sides(el, 180)
        height = {"head": 30, "section": 19, "continuation": 19, "part": 14}
        for side in s:
            self.assertLessEqual(sum(height[a] for a, _d in side), 180)
        self.assertEqual(sum(1 for side in s for a, _d in side if a == "part"), 20)
        # continuation: header once more at the top of page 2
        self.assertEqual(s[1][0], ("continuation", "A"))

    def test_sides_head_never_alone_bottom(self):
        # 12 rows fill almost everything (30 + 19 + 9*14 = 175); the next
        # section header still fits, its first row does not -> both on
        # page 2
        el = ([("head", 30, None), ("section", 19, "A")] + [("part", 14, i) for i in range(9)]
              + [("section", 19, "B"), ("part", 14, "b1")])
        s = ZL.sides(el, 200)
        self.assertEqual(s[0][-1][0], "part")
        self.assertEqual(s[1][:2], [("section", "B"), ("part", "b1")])


class TestEdgeImage(unittest.TestCase):
    def _rows(self, settings=_STANDARD):
        return {z["part_id"]: z for z in TL.parts(_DATA["Tueren"], "T", settings)}

    def test_door_all_round_with_grain(self):
        kb = ZL.edge_image(self._rows()["front_1"])
        self.assertEqual((kb["length"], kb["width"], kb["grain"]), (325.5, 596.0, True))
        self.assertTrue(all(kb[s] for s in ("top", "bottom", "left", "right")))

    def test_side_only_one_long_edge(self):
        kb = ZL.edge_image(self._rows()["side_left"])
        self.assertEqual(kb["top"], ("", 2.0, ""))
        self.assertEqual((kb["bottom"], kb["left"], kb["right"], kb["grain"]),
                         (None, None, None, False))

    def test_colors_and_legend(self):
        a = {"rows": [{"edges_lw": {"L": [("abs", 2.0, "W1000")], "B": [("solid_wood", 5.0, "Eiche")]}},
                        {"edges_lw": {"L": [("abs", 2.0, "W1000")], "B": []}}]}
        f = ZL.band_colors(a)
        self.assertEqual(list(f), [("abs", 2.0, "W1000"), ("solid_wood", 5.0, "Eiche")])
        self.assertEqual(len(set(f.values())), 2)
        self.assertEqual([t for _f, t in ZL.legend(a)], ["ABS 2 W1000", "Solid wood 5 Eiche"])


if __name__ == "__main__":
    unittest.main()


class TestCsv(unittest.TestCase):
    """CSV of the cut list (user 2026-12-21)."""

    def _sections(self):
        import cut_list as ZL
        row = {"designation": "Seite", "normalized": "side", "category": "cabinet", "positions": [("K1", "side_left")],
               "count": 2, "length": 720.0, "width": 552.0, "d": 19.0, "cut_length": 720.0, "cut_width": 550.5,
               "material": "Spanplatte H1145; Eiche", "material_kind": "chipboard", "grain": "along",
               "edges_lw": {"L": [("abs", 2.0, "H1145")], "B": []}}
        return ZL.sections([row])

    def test_german(self):
        import cut_list as ZL
        t = ZL.csv_text(self._sections(), 0)
        lines = t.split("\r\n")
        self.assertEqual(len(lines[0].split(";")), 13)       # without pre-cut
        self.assertIn("550,5", lines[1])
        self.assertIn('"Spanplatte H1145; Eiche"', lines[1])  # the ; inside is quoted

    def test_english_with_pre_cut(self):
        import cut_list as ZL
        t = ZL.csv_text(self._sections(), 5, decimal_comma=False)
        lines = t.split("\r\n")
        self.assertEqual(len(lines[0].split(",")), 15)
        self.assertIn("560.5", lines[1])                     # 550.5 + 2 x 5
