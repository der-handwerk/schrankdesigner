"""stock.py: leftovers in stock (user 2026-12-21)."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import stock as ST


def _sheet(**k):
    return dict({"kind": "chipboard", "decor": "H1145 ST10", "d": 19, "l": 1200, "b": 600,
                 "grain_along_l": True, "count": 1}, **k)


class TestStock(unittest.TestCase):
    def test_turned_on_entry(self):
        s = ST.normalized(_sheet(l=400, b=900, grain_along_l=True))
        self.assertEqual((s["l"], s["b"], s["grain_along_l"]), (900.0, 400.0, False))

    def test_matching(self):
        d = ST.commit(ST.empty(), "add", lambda sh: sh.extend([_sheet(), _sheet(d=8), _sheet(count=0)]))
        m = ST.matching(d, ("chipboard", "h1145 st10", 19.0))
        self.assertEqual(len(m), 1)
        self.assertEqual(m[0]["l"], 1200.0)

    def test_cut_sheet_and_undo(self):
        d = ST.commit(ST.empty(), "add", lambda sh: sh.append(_sheet(count=2)))
        sid = d["sheets"][0]["id"]
        d2 = ST.cut_sheet(d, "plan K, sheet 1", sid, [_sheet(l=700, b=300)])
        self.assertEqual([(s["l"], s["count"]) for s in d2["sheets"]], [(1200.0, 1), (700.0, 1)])
        d3 = ST.cut_sheet(d2, "plan K, sheet 2", sid, [])
        self.assertEqual([s["l"] for s in d3["sheets"]], [700.0])          # the last one is gone
        self.assertTrue(ST.can_undo(d3))
        self.assertEqual(ST.undo(d3)["sheets"], d2["sheets"])
        self.assertEqual(ST.last_text(d3), "plan K, sheet 2")

    def test_file(self):
        with tempfile.TemporaryDirectory() as t:
            f = os.path.join(t, "stock.json")
            self.assertEqual(ST.load(f)["sheets"], [])
            d = ST.commit(ST.empty(), "add", lambda sh: sh.append(_sheet(place="Regal 2")))
            ST.save(d, f)
            self.assertEqual(ST.load(f)["sheets"][0]["place"], "Regal 2")

    def test_journal_stays_small(self):
        d = ST.empty()
        for i in range(30):
            d = ST.commit(d, str(i), lambda sh: sh.append(_sheet()))
        self.assertEqual(sum("before" in j for j in d["journal"]), ST._KEEP)


if __name__ == "__main__":
    unittest.main()


class TestBands(unittest.TestCase):
    """Edge band in meters (K1-K6, user 2026-12-22)."""

    def _data(self):
        return ST.commit(ST.empty(), "add", bands=lambda bl: bl.append(
            {"kind": "abs", "thickness": 2, "decor": "W1000", "meters": 50}))

    def test_cut_takes_meters_and_undo(self):
        d = self._data()
        d2 = ST.cut_sheet(d, "K, sheet 1", band_use={("abs", 2.0, "w1000"): 3.5, ("abs", 1.0, "x"): 1.0},
                          used={"parts": 4})
        self.assertEqual([b["meters"] for b in d2["bands"]], [46.5])        # K6: the other band stays out
        self.assertEqual(d2["journal"][-1]["used"], {"parts": 4})
        d3 = ST.cut_sheet(d2, "K, sheet 2", band_use={("ABS", 2, "W1000"): 50.0})
        self.assertEqual(d3["bands"][0]["meters"], -3.5)                    # K5: below 0 = missing
        self.assertEqual(ST.undo(d3)["bands"], d2["bands"])

    def test_old_journal_without_bands(self):
        d = self._data()
        d["journal"].append({"date": "2026-12-21", "text": "old", "before": []})
        u = ST.undo(d)
        self.assertEqual(u["sheets"], [])
        self.assertEqual(u["bands"], d["bands"])

    def test_band_key(self):
        self.assertEqual(ST.band_key(("ABS", "2", " W1000 ")), ("abs", 2.0, "w1000"))
        self.assertIsNotNone(ST.band_by_key(self._data(), ("abs", 2.0, "W1000")))


class TestBandUse(unittest.TestCase):
    def test_edges_plus_extra_each_end(self):
        import cutting_plan as SP
        band = ("abs", 2.0, "W1000")
        section = {"rows": [{"length": 720.0, "width": 560.0, "edges_lw": {"L": [band], "B": []}},
                            {"length": 600.0, "width": 300.0, "edges_lw": {"L": [band, band], "B": [band]}}]}
        board = {"parts": [{"nr": 1}, {"nr": 1}, {"nr": 2}]}
        use = SP.band_use(section, board, extra=40)
        # 2 x (720 + 80) + 2 x (600 + 80) + (300 + 80) = 1600 + 1360 + 380
        self.assertEqual(use, {band: 3.34})


class TestPath(unittest.TestCase):
    def test_own_file_from_settings(self):
        import settings as ES
        old = ES.get
        try:
            ES.get = lambda p, d=None: "/x/cloud/stock.json" if p == "cutting.stock.file" else old(p, d)
            self.assertEqual(ST.path(), "/x/cloud/stock.json")
            ES.get = lambda p, d=None: "" if p == "cutting.stock.file" else old(p, d)
            self.assertEqual(ST.path(), ST.default_path())
        finally:
            ES.get = old
