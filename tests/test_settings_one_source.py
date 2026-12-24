"""D390/D395: default values live ONLY in default_settings.json.
Every settings name the code names literally (ES.get / project.get)
must be there, and no call may pass its own fallback number."""
import ast
import json
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NAMES = {"ES", "_ES", "Einstellungen", "_Einstellungen"}


def _calls():
    for root, _d, files in os.walk(ROOT):
        if any(x in root for x in ("/.", "_checks", "tests", "__pycache__")):
            continue
        for fn in files:
            if not fn.endswith(".py"):
                continue
            path = os.path.join(root, fn)
            tree = ast.parse(open(path, encoding="utf-8").read())
            for n in ast.walk(tree):
                if not (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
                        and n.func.attr == "get" and isinstance(n.func.value, ast.Name)):
                    continue
                head, args = n.func.value.id, n.args
                if head in NAMES and args and isinstance(args[0], ast.Constant) \
                        and isinstance(args[0].value, str):
                    yield f"{fn}:{n.lineno}", args[0].value, args[1:] + n.keywords
                elif head in ("Projekt", "_Projekt") and len(args) >= 2 \
                        and isinstance(args[1], ast.Constant) and isinstance(args[1].value, str):
                    yield f"{fn}:{n.lineno}", args[1].value, args[2:] + n.keywords


class TestOneSource(unittest.TestCase):
    def test_each_name_in_standard_and_without_own_number(self):
        std = json.load(open(os.path.join(ROOT, "default_settings.json"), encoding="utf-8"))

        def da(p):
            k = std
            for t in p.split("."):
                if not isinstance(k, dict) or t not in k:
                    return False
                k = k[t]
            return True
        missing = [(wo, p) for wo, p, _r in _calls() if not da(p)]
        with_number = [(wo, p) for wo, p, rest in _calls() if rest]
        self.assertEqual(missing, [], "nicht in default_settings.json")
        self.assertEqual(with_number, [], "eigene Ersatz-Zahl im Code")


if __name__ == "__main__":
    unittest.main()


class TestMaterialPage(unittest.TestCase):
    """Every cell of the Material page writes a path the defaults have
    (user 2026-12-22, M1)."""

    def test_paths_in_standard(self):
        import sys
        sys.path.insert(0, ROOT)
        import material_page
        std = json.load(open(os.path.join(ROOT, "default_settings.json"), encoding="utf-8"))

        def da(p):
            k = std
            for t in p.split("."):
                if not isinstance(k, dict) or t not in k:
                    return False
                k = k[t]
            return True
        self.assertEqual([p for p in material_page.paths() if not da(p)], [])
        # each row with own sides has one line per side the defaults know
        for r in material_page.ROWS:
            if r["key"] in material_page.SIDES and r["key"] != "cabinet":
                self.assertEqual(set(std["materials"][r["key"]]["edges"]), set(material_page.SIDES[r["key"]]),
                                 r["key"])
