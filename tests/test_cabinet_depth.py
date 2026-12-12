"""
Tests for cabinet_depth.py: pure standard library, no FreeCAD
dependency. Run from the SchrankDesigner root folder:
    python3 -m unittest discover -s tests
"""

import unittest

import cabinet_depth as kt


class TestPanelDepth(unittest.TestCase):
    def test_applied_drags_rw_and_lipping_from(self):
        self.assertEqual(kt.panel_depth(560, 2, 8, "applied"), 550)

    def test_remaining_constructions_full_depth_minus_lipping(self):
        for k in ("rebated", "grooved", "inset", "none"):
            self.assertEqual(kt.panel_depth(560, 2, 8, k), 558, k)

    def test_lipping_null(self):
        self.assertEqual(kt.panel_depth(560, 0, 8, "applied"), 552)
        self.assertEqual(kt.panel_depth(560, 0, 8, "grooved"), 560)

    def test_unknown_value_like_applied(self):
        self.assertEqual(kt.panel_depth(560, 2, 8, "Quatsch"), 550)

    def test_lipping_back_default_null_unchanged(self):
        # Without a value the new parameter must not change the old results.
        self.assertEqual(kt.panel_depth(560, 2, 8, "applied"),
                         kt.panel_depth(560, 2, 8, "applied", 0.0))
        for k in ("rebated", "grooved", "inset", "none"):
            self.assertEqual(kt.panel_depth(560, 2, 8, k),
                             kt.panel_depth(560, 2, 8, k, 0.0), k)

    def test_lipping_back_becomes_always_deducted(self):
        # In EVERY construction (applied too) a back band shortens the cut
        # length by its thickness, exposed or not.
        self.assertEqual(kt.panel_depth(560, 2, 8, "applied", 0.4), 549.6)
        for k in ("rebated", "grooved", "inset", "none"):
            self.assertEqual(kt.panel_depth(560, 2, 8, k, 0.4), 557.6, k)

    def test_lipping_back_and_front_combined(self):
        self.assertEqual(kt.panel_depth(560, 2, 8, "applied", 2), 548)
        self.assertEqual(kt.panel_depth(560, 0, 8, "grooved", 2), 558)


class TestClearDepth(unittest.TestCase):
    def test_applied(self):
        self.assertEqual(kt.clear_depth(560, 8, "applied", 0), 552)

    def test_no_back_panel_full_depth(self):
        self.assertEqual(kt.clear_depth(560, 8, "none", 20), 560)

    def test_inset_drag_indent_size_and_rw_from(self):
        # the inset is measured to the back of the back panel -> the front face
        # (= clear depth) lies one back panel thickness further forward.
        for k in ("rebated", "grooved", "inset"):
            self.assertEqual(kt.clear_depth(560, 8, k, 20), 532, k)

    def test_indent_size_null_at_inset(self):
        # groove directly at the back edge -> the back panel lies flush -> like applied.
        self.assertEqual(kt.clear_depth(560, 8, "grooved", 0), 552)

    def test_unknown_value_like_applied(self):
        self.assertEqual(kt.clear_depth(560, 8, "Quatsch", 20), 552)


if __name__ == "__main__":
    unittest.main()
