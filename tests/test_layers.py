"""HPL / veneer on a board (layers.py, plan material-katalog.md H, user 2026-12-24)."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import layers as L  # noqa: E402


class TestLayers(unittest.TestCase):
    def test_glued_is_standard(self):
        # QH1: carrier + cover is the standard; the construction holds the finished part
        s = {"type": "hpl"}
        self.assertEqual(L.normalize(s)["way"], "glued")
        self.assertEqual(L.total(s), 1.6)                       # 0.8 face + 0.8 HPL backing
        self.assertEqual(L.stored(19, s), 20.6)
        self.assertEqual(L.shown(20.6, s), 19.0)
        self.assertEqual(L.carrier(20.6, s), (19.0, None))

    def test_ground(self):
        s = {"type": "hpl", "way": "ground"}
        self.assertEqual(L.shown(19, s), 19.0)
        self.assertEqual(L.carrier(19, s), (19.0, 17.4))        # bought 19, ground to 17.4

    def test_backings(self):
        # QH4: HPL -> HPL without decor or paper 0.2-0.5; veneer -> blind veneer or paper
        self.assertEqual(L.normalize({"type": "hpl", "backing": "blind_veneer"})["backing"], "hpl_blank")
        self.assertEqual(L.normalize({"type": "hpl", "backing": "paper", "backing_thickness": 0.9})
                         ["backing_thickness"], 0.5)
        v = L.normalize({"type": "veneer", "thickness": 0.9})
        self.assertEqual((v["backing"], v["backing_thickness"]), ("blind_veneer", 0.9))
        self.assertEqual(L.total({"type": "veneer", "sides": "both"}), 1.2)
        self.assertIsNone(L.normalize({"type": ""}))

    def test_pieces(self):
        z = {"designation": "Seite", "count": 2, "d": 20.6, "cut_length": 720.0, "cut_width": 560.0,
             "decor": "F186 ST9", "grain": "", "material_kind": "chipboard"}
        ps = L.pieces(z, {"type": "hpl"}, "chipboard", oversize=10)
        self.assertEqual([(p["material_kind"], p["d"], p["count"], p["listed"]) for p in ps],
                         [("chipboard", 19.0, 2, False), ("hpl", 0.8, 2, False), ("hpl", 0.8, 2, False)])
        self.assertEqual((ps[0]["cut_length"], ps[0]["cut_width"]), (740.0, 580.0))
        self.assertEqual((ps[1]["decor"], ps[2]["decor"]), ("F186 ST9", ""))
        v = L.pieces(z, {"type": "veneer", "backing": "paper", "backing_thickness": 0.3}, "mdf")
        self.assertEqual([(p["material_kind"], p["listed"]) for p in v],
                         [("mdf", False), ("veneer", True), ("backing_paper", True)])


if __name__ == "__main__":
    unittest.main()
