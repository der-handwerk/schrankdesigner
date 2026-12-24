"""New cabinet window: reading the typed sizes (user 2026-12-21)."""
import ast
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _pure():
    """number() and check() without Qt."""
    tree = ast.parse(open(os.path.join(ROOT, "new_cabinet.py"), encoding="utf-8").read())
    keep = [n for n in tree.body if isinstance(n, ast.FunctionDef)
            or isinstance(n, ast.Assign) and n.targets[0].id == "SIZES"]
    space = {"_tr": lambda t: t}
    exec(compile(ast.Module(keep, []), "new_cabinet", "exec"), space)
    return space


class TestSizes(unittest.TestCase):
    def test_number(self):
        n = _pure()["number"]
        self.assertEqual([n(t) for t in ("600", " 600 mm", "600,0", "600,5", "", "abc", "nan", "inf")],
                         [600, 600, 600, None, None, None, None, None])

    def test_check(self):
        c = _pure()["check"]
        self.assertEqual(c({"Width": "600", "Height": "720", "Depth": "560"}),
                         ({"Width": 600, "Height": 720, "Depth": 560}, [], ""))
        _v, bad, message = c({"Width": "", "Height": "50", "Depth": "560"})
        self.assertEqual(bad, ["Width", "Height"])
        self.assertIn("Please enter: Width.", message)
        self.assertIn("Height: whole mm from 100 to 4000.", message)


if __name__ == "__main__":
    unittest.main()
