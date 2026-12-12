"""file_format.py: format number per object, steps on opening (D56 a)."""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import file_format as F
import room as R


class _Obj:
    """A FreeCAD object as far as file_format needs it."""

    def __init__(self, **props):
        self.__dict__.update(props)
        self.touched = False

    def addProperty(self, kind, name, group, doc):
        setattr(self, name, 0)

    def setEditorMode(self, name, mode):
        pass

    def touch(self):
        self.touched = True


class _Doc:
    Name = "Test"

    def __init__(self):
        self.Meta = {}


class FileFormatTest(unittest.TestCase):

    def setUp(self):
        self._saved = F.FORMAT, dict(F.STEPS), dict(F.ROOM_STEPS)

    def tearDown(self):
        F.FORMAT, F.STEPS, F.ROOM_STEPS = self._saved[0], self._saved[1], self._saved[2]

    def test_plan_runs_only_the_steps_of_this_kind_in_order(self):
        steps = {1: None, 3: None}
        self.assertEqual(F.plan(1, 4, steps), [1, 3])
        self.assertEqual(F.plan(2, 4, steps), [3])
        self.assertEqual(F.plan(4, 4, steps), [])
        with self.assertRaises(F.NewerFormat):
            F.plan(5, 4, steps)

    def test_a_new_object_gets_the_format_and_an_old_one_is_converted(self):
        new = _Obj()
        F.stamp(new)
        self.assertEqual(new.FormatVersion, F.FORMAT)

        # pretend the addon is at format 3 with a rename in 1 -> 2
        F.FORMAT = 3
        F.STEPS[1] = lambda o: setattr(o, "NewName", o.OldName)
        old = _Obj(OldName=7, FormatVersion=1)
        self.assertTrue(F.restore(old))
        self.assertEqual((old.NewName, old.FormatVersion, old.touched), (7, 3, True))
        self.assertFalse(F.restore(old))          # once only

    def test_an_object_from_before_the_release_counts_as_format_1(self):
        old = _Obj()
        self.assertFalse(F.restore(old))
        self.assertEqual(old.FormatVersion, F.FORMAT)

    def test_a_newer_object_is_left_alone(self):
        newer = _Obj(FormatVersion=F.FORMAT + 1, Document=_Doc())
        self.assertFalse(F.restore(newer))
        self.assertEqual(newer.FormatVersion, F.FORMAT + 1)

    def test_the_room_carries_the_format_and_old_room_data_is_converted(self):
        doc = _Doc()
        R.write(doc, R.new())
        self.assertEqual(json.loads(doc.Meta[R.KEY])["format"], F.FORMAT)

        F.FORMAT = 2
        F.ROOM_STEPS[1] = lambda d: {**d, "ceiling_height": d.pop("height")}
        doc.Meta = {R.KEY: json.dumps({"height": 2400.0})}   # format 1, old key
        self.assertEqual(R.read(doc)["ceiling_height"], 2400.0)


if __name__ == "__main__":
    unittest.main()
