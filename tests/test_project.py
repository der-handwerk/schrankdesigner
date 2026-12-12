"""
Tests for project.py: per-document defaults layer (layered lookup
project -> global -> default). No FreeCAD dependency: a simple fake
object takes the role of FreeCAD.ActiveDocument (only .FileName/.Name
are read by document_key()). Run from the SchrankDesigner root folder:
    python3 -m unittest discover -s tests

_path() is redirected to a temporary folder per test, so nothing ends
up in the real addon folder.
"""

import json
import os
import shutil
import tempfile
import unittest

import settings as ES
import project


class _FakeDoc:
    def __init__(self, name, file_name=""):
        self.Name = name
        self.FileName = file_name


class TestProject(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.mkdtemp(prefix="project_test_")
        self._orig_path = project._path
        project._path = lambda doc: (
            None if project.document_key(doc) is None else
            os.path.join(self._tmp, f"project_{project.document_key(doc)}.json"))

    def tearDown(self):
        project._path = self._orig_path
        shutil.rmtree(self._tmp, ignore_errors=True)

    def test_document_key_saved_document_uses_file_names(self):
        doc = _FakeDoc("Unbenannt", "/pfad/zu/MeinProjekt.FCStd")
        self.assertEqual(project.document_key(doc), "MeinProjekt")

    def test_document_key_none_at_none(self):
        self.assertIsNone(project.document_key(None))

    def test_get_without_project_value_uses_default(self):
        doc = _FakeDoc("Test1")
        self.assertEqual(project.get(doc, "testpfad.nicht_vorhanden", "STANDARD"),
                          "STANDARD")

    def test_is_set_false_without_project_value(self):
        doc = _FakeDoc("Test2")
        self.assertFalse(project.is_set(doc, "materials.cabinet"))

    def test_set_and_get_returns_project_value(self):
        doc = _FakeDoc("Test3")
        project.set_(doc, "materials.cabinet", "FPY 19mm")
        self.assertEqual(project.get(doc, "materials.cabinet", ""), "FPY 19mm")
        self.assertTrue(project.is_set(doc, "materials.cabinet"))

    def test_project_value_overrides_default_also_if_global_empty(self):
        doc = _FakeDoc("Test4")
        project.set_(doc, "testpfad.richtung", "vertical")
        self.assertEqual(project.get(doc, "testpfad.richtung", "Keine"), "vertical")

    def test_two_documents_stay_separate(self):
        doc_a = _FakeDoc("A")
        doc_b = _FakeDoc("B")
        project.set_(doc_a, "materials.cabinet", "FPY 19mm")
        project.set_(doc_b, "materials.cabinet", "Spanplatte 19mm")
        self.assertEqual(project.get(doc_a, "materials.cabinet", ""), "FPY 19mm")
        self.assertEqual(project.get(doc_b, "materials.cabinet", ""), "Spanplatte 19mm")

    def test_remove_falls_back_on_default(self):
        doc = _FakeDoc("Test5")
        project.set_(doc, "testpfad.nicht_vorhanden", "MDF 8mm")
        project.remove(doc, "testpfad.nicht_vorhanden")
        self.assertFalse(project.is_set(doc, "testpfad.nicht_vorhanden"))
        self.assertEqual(project.get(doc, "testpfad.nicht_vorhanden", "FALLBACK"), "FALLBACK")

    def test_set_persists_over_new_load_across(self):
        doc = _FakeDoc("Test6")
        project.set_(doc, "materials.drawer_bottom", "MDF 12mm")
        path = project._path(doc)
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        self.assertEqual(data["materials"]["drawer_bottom"], "MDF 12mm")

    def test_edge_band_path_set_get_remove(self):
        """The edge band default per edge (phase 7) goes through the same layered
        lookup: the project value shadows the global one, remove falls back
        again."""
        doc = _FakeDoc("KB1")
        self.assertFalse(project.is_set(doc, "edge_band.back.thickness"))
        project.set_(doc, "edge_band.back.thickness", 1.0)
        self.assertEqual(project.get(doc, "edge_band.back.thickness", 0.0), 1.0)
        self.assertTrue(project.is_set(doc, "edge_band.back.thickness"))
        project.remove(doc, "edge_band.back.thickness")
        self.assertFalse(project.is_set(doc, "edge_band.back.thickness"))
        # after remove, get() returns the global default again
        # (settings.get) instead of the project value
        self.assertEqual(project.get(doc, "edge_band.back.thickness", 0.0),
                         ES.get("edge_band.back.thickness", 0.0))

    def test_get_without_active_document(self):
        self.assertEqual(project.get(None, "testpfad.nicht_vorhanden", "STANDARD"), "STANDARD")

    def test_load_returns_empty_dict_if_no_file_exists(self):
        doc = _FakeDoc("Test7")
        self.assertEqual(project.load(doc), {})


if __name__ == "__main__":
    unittest.main()
