"""divider.py: dimension dividers after a cabinet change (round S, D107/D109)."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import divider


def _tree(lw_a=None, lw_b=None, typ="ZS"):
    return {"divider": {"type": typ, "lw_a": lw_a, "lw_b": lw_b, "thickness": 19},
            "sub_a": {"divider": None}, "sub_b": {"divider": None}}


def _b(width):
    return {"x0": 0, "x1": width, "z0": 0, "z1": 700}


class TestDimAdjust(unittest.TestCase):
    def test_fits_stays(self):
        k = _tree(400)
        divider.resolve_equal(k, _b(562))
        self.assertEqual(k["divider"]["lw_a"], 400)
        self.assertFalse(divider.is_adjusted(k["divider"]))

    def test_too_large_at_the_margin(self):
        k = _tree(400)
        divider.resolve_equal(k, _b(312))          # space 293, remainder 100
        self.assertEqual(k["divider"]["lw_a"], 193.0)
        self.assertTrue(divider.is_adjusted(k["divider"]))
        self.assertEqual(k["divider"]["lw_input"]["lw_a"], 400)

    def test_from_right_measured(self):
        k = _tree(lw_b=400)
        divider.resolve_equal(k, _b(312))
        self.assertIsNone(k["divider"]["lw_a"])
        self.assertEqual(k["divider"]["lw_b"], 193.0)

    def test_again_larger_applies_input(self):
        k = _tree(400)
        divider.resolve_equal(k, _b(312))
        divider.resolve_equal(k, _b(600))
        self.assertEqual(k["divider"]["lw_a"], 400)
        self.assertFalse(divider.is_adjusted(k["divider"]))

    def test_very_few_space_half_half(self):
        k = _tree(400)
        divider.resolve_equal(k, _b(119))          # space 100 -> 50/50
        self.assertEqual(k["divider"]["lw_a"], 50.0)

    def test_height(self):
        k = _tree(500, typ="ZB")
        divider.resolve_equal(k, {"x0": 0, "x1": 600, "z0": 0, "z1": 412})
        self.assertEqual(k["divider"]["lw_a"], 293.0)

    def test_new_input_replaced(self):
        k = _tree(400)
        divider.resolve_equal(k, _b(312))
        divider.input_set(k["divider"], 150)
        divider.resolve_equal(k, _b(600))
        self.assertEqual(k["divider"]["lw_a"], 150)
        self.assertNotIn("lw_input", k["divider"])

    def test_equal_without_input(self):
        k = divider.chain("ZS", 3, {"thickness": 19})
        divider.resolve_equal(k, _b(300))
        self.assertNotIn("lw_input", k["divider"])



class TestHeightsResolve(unittest.TestCase):
    def test_fits_rest_gets_rest(self):
        self.assertEqual(divider.heights_resolve(3, [150, 150, 0], 600), [150, 150, 300])
        self.assertEqual(divider.heights_adjusted(3, [150, 150, 0], 600), [])

    def test_too_small_at_the_margin(self):
        is_ = divider.heights_resolve(3, [300, 300, 0], 446)
        self.assertEqual(is_, [246, 100, 100])
        self.assertAlmostEqual(sum(is_), 446)
        self.assertEqual(divider.heights_adjusted(3, [300, 300, 0], 446), [0, 1])

    def test_without_rest_overflows_not(self):
        is_ = divider.heights_resolve(2, [300, 300], 450)
        self.assertLessEqual(sum(is_), 450)

    def test_without_dims_equal(self):
        self.assertEqual(divider.heights_resolve(3, [], 300), [100, 100, 100])

    def test_very_few_space(self):
        is_ = divider.heights_resolve(3, [300, 300, 0], 150)
        self.assertEqual(is_, [50, 50, 50])


class TestChainCutOuts(unittest.TestCase):
    """D209: cut-outs stay on their own board, the template passes none on."""

    def _divs(self, k):
        out = []
        while k.get("divider"):
            out.append(k["divider"])
            k = k["sub_b"]
        return out

    def test_template_gives_no_further(self):
        template = {"thickness": 19, "cut_outs": [{"shape": "round"}]}
        divs = self._divs(divider.chain("ZB", 3, template))
        self.assertEqual([d.get("cut_outs") for d in divs], [None, None])

    def test_own_the_row_to(self):
        a, b = [{"shape": "round"}], [{"shape": "rect"}]
        divs = self._divs(divider.chain("ZB", 3, {"thickness": 19}, None, [a, b]))
        self.assertEqual([d.get("cut_outs") for d in divs], [a, b])
        # fewer parts: the cut-out of the dropped board drops out
        divs = self._divs(divider.chain("ZB", 2, {"thickness": 19}, None, [a, b]))
        self.assertEqual([d.get("cut_outs") for d in divs], [a])


if __name__ == "__main__":
    unittest.main()


class FractionHeightsTest(unittest.TestCase):
    """Front heights as fractions (user 2026-12-04, D59 a)."""

    def test_a_two_thirds_front_lines_up_with_two_one_third_fronts(self):
        import divider as D
        gap = 3.0
        one, two = D.heights_resolve(2, ["1/3", "2/3"], 700 - gap, gap)
        thirds = D.heights_resolve(3, ["1/3", "1/3", "1/3"], 700 - 2 * gap, gap)
        self.assertAlmostEqual(one, thirds[0])
        self.assertAlmostEqual(two, thirds[1] + gap + thirds[2])
        self.assertAlmostEqual(one + gap + two, 700)

    def test_the_last_front_takes_the_rest_and_bad_entries_are_no_fraction(self):
        import divider as D
        a, b = D.heights_resolve(2, ["1/3", "1/3"], 697, 3)
        self.assertAlmostEqual(a + b, 697)
        self.assertEqual(D.fraction(" 2 / 6 "), (2, 6))
        for bad in ("0/3", "1/0", "1.5/3", "abc", 250):
            self.assertIsNone(D.fraction(bad))
        self.assertEqual(D.heights_adjusted(2, ["1/3", "2/3"], 100), [])
