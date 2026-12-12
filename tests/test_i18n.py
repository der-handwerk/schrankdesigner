import os
import re
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "translations"))
import i18n  # noqa: E402
import update  # noqa: E402


class TestTranslations(unittest.TestCase):
    def setUp(self):
        self._env = os.environ.get("SD_LANG")

    def tearDown(self):
        if self._env is None:
            os.environ.pop("SD_LANG", None)
        else:
            os.environ["SD_LANG"] = self._env

    def test_every_text_has_german(self):
        """Every _tr text in the code has a German translation (run
        translations/update.py and translate the new ones)."""
        de = i18n.read_ts(i18n.ts_file("de"))
        missing = [e for e in update.collect() if e not in de]
        self.assertEqual(missing, [])

    def test_sources_are_english(self):
        """Source texts are English: no German letters (the German goes into
        the .ts file)."""
        german = [e for e in update.collect() if re.search(r"[äöüÄÖÜß]", e[1])]
        self.assertEqual(german, [])

    def test_qm_files_exist(self):
        for ts in os.listdir(i18n.FOLDER):
            if ts.endswith(".ts"):
                self.assertTrue(os.path.exists(os.path.join(i18n.FOLDER, ts[:-3] + ".qm")), ts)

    def test_language_switch_and_disambiguation(self):
        os.environ["SD_LANG"] = "en"
        self.assertEqual(i18n.translate("choices", "None", "plinth"), "None")
        os.environ["SD_LANG"] = "de"
        self.assertEqual(i18n.translate("choices", "None", "plinth"), "Kein")
        self.assertEqual(i18n.translate("choices", "None"), "Keine")
        self.assertEqual(i18n.translate("room", "Back"), "Hinten")
        # unknown text: the source comes back
        self.assertEqual(i18n.translate("room", "No such text"), "No such text")
        tr = i18n.translator("part_names")
        self.assertEqual(tr("Left side"), "Seite Links")

    def test_catalog_names_in_every_language(self):
        """The survey catalog names its items in every language with a .ts
        file (a new language there names them in the app too)."""
        self.assertEqual(i18n.languages()[:2], ["de", "en"])
        self.assertEqual(i18n.translate_to("de", "survey_catalog", "Window"), "Fenster")
        import survey
        self.assertEqual(sorted(survey.catalog_names("door")), i18n.languages())


if __name__ == "__main__":
    unittest.main()
