"""catalog.py + catalog_import.py (plan material-katalog.md, user 2026-12-22)."""
import json
import os
import sys
import tempfile
import unittest
import zipfile
import io

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import catalog as CA
import catalog_import as CI


def _list(cid, kind, articles, decors=(), name=None):
    return {"id": cid, "name": name or cid, "kind": kind, "shipped": False, "source": "", "date": "",
            "decors": [CA.decor_entry(d) for d in decors], "articles": [CA.article(a) for a in articles],
            "mapping": {}}


MAKER = _list("shipped:egger", "maker",
              [{"decor": "H1145", "structure": "ST10", "type": "chipboard", "d": 19, "l": 2800, "b": 2070,
                "grain": True},
               {"decor": "H1145", "structure": "ST10", "type": "chipboard", "d": 25, "l": 2800, "b": 2070},
               {"decor": "H1145", "structure": "ST10", "type": "edge", "d": 2, "widths": [23, 43]},
               {"decor": "U999", "structure": "ST2", "type": "mdf", "d": 19, "l": 2800, "b": 2070}],
              decors=[{"decor": "W1000", "structure": "ST9", "grain": False}], name="EGGER")
DEALER = _list("own:aj", "dealer",
               [{"decor": "H1145", "structure": "ST10", "type": "chipboard", "d": 19, "l": 5610, "b": 2070}],
               name="A&J")


class TestDecor(unittest.TestCase):
    def test_split(self):
        self.assertEqual(CA.split_decor("H1145 ST10 Bardolino Eiche"), ("h1145", "st10"))
        self.assertEqual(CA.split_decor("u999"), ("u999", ""))
        self.assertEqual(CA.split_decor("Eiche"), ("eiche", ""))

    def test_order_dealer_first_and_off(self):
        lists = CA.ordered([MAKER, DEALER])
        self.assertEqual([c["id"] for c in lists], ["own:aj", "shipped:egger"])
        self.assertEqual([c["id"] for c in CA.ordered([MAKER, DEALER], ["shipped:egger"])],
                         ["shipped:egger", "own:aj"])
        self.assertEqual([c["id"] for c in CA.ordered([MAKER, DEALER], off=["own:aj"])], ["shipped:egger"])


class TestCheck(unittest.TestCase):
    def setUp(self):
        self.lists = CA.ordered([MAKER, DEALER])

    def test_states(self):
        self.assertEqual(CA.check(self.lists, "chipboard", "H1145 ST10", 19)["state"], "ok")
        c = CA.check(self.lists, "chipboard", "H1145 ST10", 22)
        self.assertEqual((c["state"], c["thicknesses"]), ("no_thickness", [19.0, 25.0]))
        c = CA.check(self.lists, "mdf", "H1145", 19)
        self.assertEqual((c["state"], c["types"]), ("no_type", ["chipboard"]))
        self.assertEqual(CA.check(self.lists, "mdf", "W1000 ST9", 19)["state"], "unknown")
        self.assertEqual(CA.check(self.lists, "mdf", "Ahorn natur", 19)["state"], "free")

    def test_size_highest_list_wins(self):
        self.assertEqual(CA.sheet_size(self.lists, "chipboard", "H1145 ST10", 19), (5610.0, 2070.0))
        self.assertEqual(CA.sheet_size(CA.ordered([MAKER, DEALER], ["shipped:egger"]), "chipboard",
                                       "H1145", 19), (2800.0, 2070.0))
        self.assertEqual(CA.sheet_size(self.lists, "chipboard", "H1145", 25), (2800.0, 2070.0))
        self.assertIsNone(CA.sheet_size(self.lists, "chipboard", "H1145", 22))

    def test_grain_and_edge(self):
        self.assertIs(CA.grain(self.lists, "chipboard", "H1145 ST10"), True)
        self.assertIs(CA.grain(self.lists, "mdf", "W1000"), False)
        self.assertIsNone(CA.grain(self.lists, "mdf", "U999"))
        self.assertEqual(CA.edge_check(self.lists, "H1145", 2)["state"], "ok")
        self.assertEqual(CA.edge_check(self.lists, "H1145", 1)["state"], "no_thickness")
        self.assertEqual(CA.edge_check(self.lists, "U999", 1)["state"], "none")

    def test_suggestions(self):
        s = CA.suggestions(self.lists)
        self.assertIn("H1145 ST10", s)
        self.assertIn("W1000 ST9", s)
        self.assertEqual(len([x for x in s if x.startswith("H1145")]), 1)


class TestImport(unittest.TestCase):
    ROWS = [["A&J Holzzentrum Lagerliste 2026"], [],
            ["Art.-Nr.", "Dekor", "Struktur", "Bezeichnung", "Produkt", "Dicke", "Format", "Preis"],
            ["100", "H1145", "ST10", "Bardolino Eiche", "Eurodekor P2", "19 mm", "2.800 x 2.070", "120,50"],
            ["101", "U999", "ST2", "Schwarz", "MDF", "19", "2800x2070", ""],
            ["102", "H1145", "ST10", "Kante", "ABS-Kante", "2", "", ""],
            ["", "", "", "", "", "", "", ""]]

    def test_guess_and_articles(self):
        h = CI.header_row(self.ROWS)
        self.assertEqual(h, 2)
        m = CI.guess(self.ROWS[h])
        self.assertEqual((m["article"], m["decor"], m["structure"], m["name"], m["type"], m["d"], m["size"],
                          m["price"]), (0, 1, 2, 3, 4, 5, 6, 7))
        arts = CI.articles(self.ROWS, m, start=h + 1)
        self.assertEqual(len(arts), 3)
        a = arts[0]
        self.assertEqual((a["type"], a["d"], a["l"], a["b"], a["price"]), ("chipboard", 19.0, 2800.0, 2070.0, 120.5))
        self.assertEqual(arts[1]["type"], "mdf")
        self.assertEqual(arts[2]["type"], "edge")
        self.assertEqual(CI.type_of("Leimholzplatte Eiche"), "solid_wood")
        self.assertEqual(CI.type_of("Spanplatte roh"), "chipboard")
        self.assertEqual(CI.type_of("Arbeitsplatte 38"), "worktop")
        self.assertEqual(CI.type_of("Absatz"), "")

    def test_csv_and_xlsx(self):
        rows = CI.read_csv("Dekor;Dicke\nH1145 ST10;19\n".encode("cp1252"))
        self.assertEqual(rows, [["Dekor", "Dicke"], ["H1145 ST10", "19"]])
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("xl/sharedStrings.xml",
                       '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                       '<si><t>Dekor</t></si><si><t>Dicke</t></si><si><t>H1145</t></si></sst>')
            z.writestr("xl/worksheets/sheet1.xml",
                       '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
                       '<row r="1"><c r="A1" t="s"><v>0</v></c><c r="C1" t="s"><v>1</v></c></row>'
                       '<row r="2"><c r="A2" t="s"><v>2</v></c><c r="C2"><v>19.0</v></c></row>'
                       '</sheetData></worksheet>')
        self.assertEqual(CI.read_xlsx(buf.getvalue()), [["Dekor", "", "Dicke"], ["H1145", "", "19"]])

    def test_save_and_load(self):
        with tempfile.TemporaryDirectory() as t:
            p = CA.save_own("A&J Holzzentrum", "dealer", CI.articles(self.ROWS, CI.guess(self.ROWS[2]), 3),
                            folder=t, mapping={"columns": {"decor": 1}})
            self.assertTrue(p.endswith("a_j_holzzentrum.json"))
            c = CA.load_file(p)
            self.assertEqual((c["id"], c["kind"], len(c["articles"])), ("own:a_j_holzzentrum", "dealer", 3))
            self.assertEqual(c["mapping"]["columns"]["decor"], 1)


class TestShipped(unittest.TestCase):
    def test_no_shipped_maker_list(self):
        # only own data (user 2026-12-24): no maker catalog ships
        folder = CA.shipped_folder()
        self.assertFalse(os.path.isdir(folder) and [n for n in os.listdir(folder) if n.endswith(".json")])

