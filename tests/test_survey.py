import base64
import json
import math
import os
import sys
import tempfile
import unittest
import zipfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import survey as A  # noqa: E402
import room as R  # noqa: E402
import wall_items as W  # noqa: E402

EXAMPLES = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                         "aufmass_format", "examples")


def _load(name):
    with open(os.path.join(EXAMPLES, name), encoding="utf-8") as f:
        return A.from_app(json.load(f))


def _parts(r, wall):
    return r["wall_items"].get(str(wall), [])


class TestCatalog(unittest.TestCase):
    def test_file_fits_to_wall_items(self):
        # the app reads the file, FreeCAD wall_items.py: both the same
        with open(A.CATALOG_FILE, encoding="utf-8") as f:
            self.assertEqual(f.read(), A.catalog_json(),
                             "rewrite catalog_v2.json: python3 survey.py")

    def test_all_kinds_with_names(self):
        k = A.catalog()
        self.assertEqual([a["kind"] for a in k["kinds"]], list(W.KINDS))
        for a in k["kinds"]:
            self.assertTrue(a["names"]["de"] and a["names"]["en"])
        self.assertNotIn("sonstiges", [a["kind"] for a in k["kinds"]])


class TestCheck(unittest.TestCase):
    def test_examples_without_error(self):
        for n in sorted(os.listdir(EXAMPLES)):
            error, _h = A.check(_load(n))
            self.assertEqual(error, [], n)

    def test_error(self):
        self.assertTrue(A.check({"format": "anders"})[0])
        d = _load("rectangle.json")
        d["room"]["corners"] = d["room"]["corners"][:2]
        self.assertIn("at least three", A.check(d)[0][0])
        d = _load("rectangle.json")
        d["unit_name"] = "cm"
        self.assertTrue(A.check(d)[0])
        with self.assertRaises(ValueError):
            A.to_room({"format": "survey", "version": 1})

    def test_newer_version_note_and_extra(self):
        d = _load("rectangle.json")
        d["version"] = 3
        d["neu_oben"] = {"x": 1}
        d["room"]["neu_im_raum"] = [1, 2]
        error, notes = A.check(d)
        self.assertEqual(error, [])
        self.assertTrue(notes)
        r, b = A.to_room(d)
        self.assertEqual(r["survey"]["extra"], {"neu_oben": {"x": 1}})
        self.assertEqual(r["survey"]["extra_room"], {"neu_im_raum": [1, 2]})
        self.assertIn("newer", A.report_text(b))


class TestOldFormat(unittest.TestCase):
    def test_version_1_german_is_translated(self):
        old = {"format": "aufmass", "version": 1, "einheit": "mm",
               "projekt": {"name": "Küche oben", "notiz": "links"},
               "raum": {"hinten": 0, "deckenhoehe": {"wert": 2500, "quelle": "hand"},
                        "ecken": [{"x": 0, "y": 0}, {"x": 3000, "y": 0}, {"x": 3000, "y": -2000}, {"x": 0, "y": -2000}],
                        "wandteile": {"0": [{"art": "tuer", "abstand": 100, "anschlag": "links"}]}}}
        d = A.from_app(old)
        self.assertEqual(d["version"], 2)
        self.assertEqual(d["project"], {"name": "Küche oben", "note_text": "links"})
        self.assertEqual(d["room"]["wall_items"]["0"][0], {"kind": "door", "distance": 100, "hinge_side": "left"})
        self.assertEqual(A.check(d)[0], [])
        r, _b = A.to_room(old)
        self.assertEqual(_parts(r, 0)[0]["kind"], "door")

    def test_reverse_renumbers_corner_measurements(self):
        d = {"measurements": [{"kind": "angle", "corner": 1, "value": 90}]}
        ms = A._measurements_renumber(d["measurements"], lambda j: j, lambda i: (1 - i) % 4)
        self.assertEqual(ms[0]["corner"], 0)


class TestToRoom(unittest.TestCase):
    def test_rect(self):
        r, b = A.to_room(_load("rectangle.json"), file="/x/rectangle.json", now="2026-11-29T12:00:00")
        self.assertEqual(R.error(r), "")
        self.assertEqual([round(x) for x in r["lengths"]], [3520, 2810, 3520])
        self.assertEqual([round(x) for x in r["angle"]], [90, 90])
        self.assertEqual(r["origin"], [0.0, 0.0])
        self.assertEqual(r["ceiling_height"], 2500.0)
        f = _parts(r, 0)[0]
        self.assertEqual((f["kind"], f["id"], f["distance"], f["width"]), ("window", "fen00001", 900.0, 1200.0))
        self.assertEqual(f["photos"], ["f1"])
        d = next(t for t in _parts(r, 1) if t["kind"] == "socket")
        self.assertEqual((d["width"], d["item_height"]), (160.0, 80.0))     # D527: two side by side
        w = next(t for t in _parts(r, 1) if t["kind"] == "water")
        self.assertEqual(w["note_text"], "Eckventil")
        t = _parts(r, 2)[0]
        self.assertEqual((t["hinge_side"], t["opens"]), ("right", "in"))
        # corner estimated + socket from AR
        self.assertEqual(b["unchecked"], 2)
        self.assertEqual(b["parts"], 4)
        self.assertEqual(r["survey"]["file"], "rectangle.json")
        self.assertEqual(r["survey"]["corners"][2]["source_kind"], "estimated")
        self.assertEqual(len(r["survey"]["measurements"]), 4)
        # the diagonal fits the floor plan
        e = R.corners(r)
        self.assertAlmostEqual(math.hypot(e[2][0] - e[0][0], e[2][1] - e[0][1]), 4504, delta=1.0)

    def test_l_form(self):
        r, b = A.to_room(_load("l_shape.json"))
        self.assertEqual(R.error(r), "")
        self.assertEqual(R.count(r), 6)
        self.assertEqual(sorted(round(x) for x in r["angle"]), [90, 90, 90, 270])
        e = R.corners(r)
        for i, expected in ((2, 4472), (3, 3202), (4, 4301)):
            self.assertAlmostEqual(math.hypot(e[i][0], e[i][1]), expected, delta=1.0)
        self.assertEqual(_parts(r, 3)[0]["kind"], "radiator")

    def test_back_from_the_file(self):
        # in the app the second measured wall was at the back
        r, b = A.to_room(_load("attic_hidden_corner.json"))
        self.assertEqual(R.error(r), "")
        self.assertEqual([round(x) for x in r["lengths"]], [4200, 3000, 4200])
        self.assertEqual(_parts(r, 0)[0]["kind"], "socket")
        self.assertEqual(list(r["slopes"]), ["2"])
        self.assertEqual(b["unchecked"], 2)

    def test_back_at_load_changed(self):
        # D510: the question when loading picks a different wall
        r, _b = A.to_room(_load("rectangle.json"), back=2)
        self.assertEqual(R.error(r), "")
        self.assertEqual(_parts(r, 0)[0]["kind"], "door")
        self.assertEqual(_parts(r, 2)[0]["kind"], "window")
        self.assertEqual(_parts(r, 2)[0]["distance"], 900.0)

    def test_against_clockwise_becomes_reversed(self):
        d = _load("counter_clockwise.json")
        self.assertTrue(A.against_clockwise(d))
        r, b = A.to_room(d)
        self.assertTrue(b["flipped"])
        self.assertEqual(R.error(r), "")
        self.assertEqual([round(x) for x in r["lengths"]], [3520, 2810, 3520])
        # window on the same wall, now measured from the other corner
        f = _parts(r, 0)[0]
        self.assertEqual(f["distance"], 3520 - 900 - 1200)
        # socket (middle) from wall 2 onto wall 4, mirrored
        d_ = _parts(r, 3)[0]
        self.assertEqual((d_["kind"], d_["distance"]), ("socket", 2810 - 400))

    def test_all_parts(self):
        r, b = A.to_room(_load("all_items.json"))
        self.assertEqual(R.error(r), "")
        kinds = {t["kind"] for ts in r["wall_items"].values() for t in ts}
        self.assertEqual(kinds, set(W.KINDS))
        self.assertEqual(b["left_out"], [])
        u = next(t for t in _parts(r, 3) if t["kind"] == "beam_down")
        self.assertEqual((u["direction"], u["top"]), ("across", "ceiling"))

    def test_unknown_and_wrong_wall_left_out(self):
        d = _load("rectangle.json")
        d["room"]["wall_items"]["0"].append({"kind": "sonstiges", "distance": 10})
        d["room"]["wall_items"]["9"] = [{"kind": "socket", "distance": 10}]
        d["room"]["wall_items"]["1"][0]["water"] = "quatsch"
        r, b = A.to_room(d)
        self.assertEqual(len(b["left_out"]), 2)
        self.assertNotIn("9", r["wall_items"])
        # invalid choice -> default
        self.assertEqual(_parts(r, 1)[0]["water"], "supply")
        self.assertIn("Left out", A.report_text(b))

    def test_measured_sides(self):
        # D521: window measured from the left and right -> the width follows
        d = _load("rectangle.json")
        f = d["room"]["wall_items"]["0"][0]
        f["size"] = {"x": [["left", 900], ["right", 1420]], "z": [["boden", 900], ["ceiling", 300]],
                      "y": "quatsch"}
        r, _b = A.to_room(d)
        f2 = _parts(r, 0)[0]
        self.assertAlmostEqual(f2["distance"], 900)
        self.assertAlmostEqual(f2["width"], 3520 - 900 - 1420)
        self.assertAlmostEqual(f2["height"], 2500 - 900 - 300)
        self.assertNotIn("y", f2["size"])
        d["room"]["wall_items"]["0"][0]["size"] = "kaputt"
        r, _b = A.to_room(d)
        self.assertNotIn("size", _parts(r, 0)[0])

    def test_missing_fields_get_standard(self):
        d = _load("rectangle.json")
        d["room"]["wall_items"] = {"0": [{"kind": "window", "distance": 500}]}
        r, _b = A.to_room(d)
        f = _parts(r, 0)[0]
        self.assertEqual(f["width"], W.STANDARD["window"]["width"])
        self.assertTrue(f["id"])


class TestFiles(unittest.TestCase):
    def test_zip_with_photos(self):
        with tempfile.TemporaryDirectory() as tmp:
            z = os.path.join(tmp, "Aufmass_Test.zip")
            with zipfile.ZipFile(z, "w") as zf:
                zf.writestr("aufmass.json", json.dumps(_load("rectangle.json")))
                zf.writestr("photos/f1.jpg", b"\xff\xd8bild")
            d, photos = A.read(z)
            self.assertEqual(d["project"]["name"], "Rechteck")
            self.assertEqual(list(photos), ["photos/f1.jpg"])
            folder = os.path.join(tmp, "aufmass_fotos")
            self.assertEqual(A.photos_save(photos, folder), 1)
            self.assertTrue(os.path.exists(os.path.join(folder, "f1.jpg")))

    def test_split_html_side(self):
        # D515: the app splits a side, data and photos are inside it
        d = _load("rectangle.json")
        image = base64.b64encode(b"\xff\xd8bild").decode()
        html = ("<!doctype html><html><body><figure><img data-file=\"photos/f1.jpg\" "
                f"src=\"data:image/jpeg;base64,{image}\" alt=\"\"></figure>"
                "<script type=\"application/json\" id=\"survey-data\">"
                + json.dumps(d).replace("<", "\\u003c") + "</script></body></html>")
        with tempfile.TemporaryDirectory() as tmp:
            p = os.path.join(tmp, "Aufmass_Rechteck_2026-11-29.html")
            with open(p, "w", encoding="utf-8") as f:
                f.write(html)
            d2, photos = A.read(p)
            self.assertEqual(d2, d)
            self.assertEqual(photos, {"photos/f1.jpg": b"\xff\xd8bild"})
            with open(p, "w", encoding="utf-8") as f:
                f.write("<html>nichts</html>")
            with self.assertRaises(ValueError):
                A.read(p)

    def test_open_walls(self):
        # D538: open is renumbered along, wall items there drop out
        d = _load("rectangle.json")
        d["room"]["open"] = [2, 3, 9, "x"]
        d["room"].setdefault("wall_items", {})["2"] = [{"kind": "window"}, {"kind": "pillar"}]
        r, b = A.to_room(d, back=0)
        self.assertEqual(r["open"], [2, 3])
        self.assertEqual([t["kind"] for t in _parts(r, 2)], ["pillar"])
        self.assertTrue(any("open" in w for w in b["left_out"]))
        r1, _b = A.to_room(d, back=1)
        self.assertEqual(r1["open"], [1, 2])

    def test_json_and_broken(self):
        d, photos = A.read(os.path.join(EXAMPLES, "l_shape.json"))
        self.assertEqual(photos, {})
        with tempfile.TemporaryDirectory() as tmp:
            p = os.path.join(tmp, "kaputt.json")
            with open(p, "w") as f:
                f.write("{nicht json")
            with self.assertRaises(ValueError):
                A.read(p)

    def test_room_saves_survey(self):
        class Doc:
            Meta = {}
        r, _b = A.to_room(_load("rectangle.json"))
        doc = Doc()
        R.write(doc, r)
        r2 = R.read(doc)
        self.assertEqual(r2["survey"]["project"]["name"], "Rechteck")
        self.assertEqual(r2["wall_items"]["0"][0]["id"], "fen00001")


if __name__ == "__main__":
    unittest.main()
