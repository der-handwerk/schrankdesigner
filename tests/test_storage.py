"""storage.py: moving old files out of the addon folder (2026-11-19)."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import storage  # noqa: E402


class TestMove(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.old = os.path.join(self.tmp, "alt.json")
        self.new = os.path.join(self.tmp, "new", "settings.json")
        os.makedirs(os.path.dirname(self.new))

    def test_old_file_becomes_copied(self):
        with open(self.old, "w") as f:
            f.write('{"a": 1}')
        p = storage.with_move(self.new, self.old)
        self.assertEqual(p, self.new)
        self.assertEqual(open(self.new).read(), '{"a": 1}')
        self.assertTrue(os.path.exists(self.old))     # the old one stays

    def test_new_becomes_not_overridden(self):
        with open(self.old, "w") as f:
            f.write('{"a": 1}')
        with open(self.new, "w") as f:
            f.write('{"a": 2}')
        storage.with_move(self.new, self.old)
        self.assertEqual(open(self.new).read(), '{"a": 2}')

    def test_without_freecad_addon_folder(self):
        # unit tests run without FreeCAD: everything stays in the addon folder
        self.assertEqual(storage.root(), storage.ADDON)
        self.assertEqual(storage.settings_path(), os.path.join(storage.ADDON, "settings.json"))


if __name__ == "__main__":
    unittest.main()


class TestOwnOnlyDeviations(unittest.TestCase):
    """D395: own file = only deviations from the defaults, read on top of them."""

    def test_deviation_and_mix(self):
        import settings as ES
        std = {"a": {"x": 1.0, "y": [1, 2]}, "b": "s", "c": 0}
        own = {"a": {"x": 1, "y": [1, 3]}, "b": "s", "new": True}
        rest = ES._deviation(own, std)
        self.assertEqual(rest, {"a": {"y": [1, 3]}, "new": True})   # 1 == 1.0 drops out
        full = ES._mix(std, rest)
        self.assertEqual(full, {"a": {"x": 1.0, "y": [1, 3]}, "b": "s", "c": 0, "new": True})
        self.assertEqual(std["a"]["y"], [1, 2])                     # defaults unchanged

    def test_standard_file_complete(self):
        import settings as ES
        s = ES.standard()
        for path in ("doors.setback", "doors.setback_inset", "material.lipping_thickness",
                     "shelf_supports.margin_front", "cutting.saw_blade", "drawer_boxes.first_finger"):
            k = s
            for t in path.split("."):
                self.assertIn(t, k, path)
                k = k[t]
        self.assertEqual(s["server"]["api_token"], "")
