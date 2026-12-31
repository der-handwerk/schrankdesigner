"""feature_switches.py: switch per feature (D281)."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import feature_switches as F  # noqa: E402


class TestFunctions(unittest.TestCase):
    def test_r4_defaults(self):
        # R2 (0.2.0, 2026-12-17); the cabinet editor itself has no switch
        on = [k for k in F.FUNCTIONS if F.at(k, {})]
        self.assertEqual(on, ["attach", "worktop", "cutting", "drawings", "fillers", "material", "cutting_plan",
                              "connectors", "cut_outs"])
        self.assertTrue(F.at("planner", {"planner": True}))
        self.assertTrue(F.command_at("SchrankDesigner_Feedback", {}))

    def test_own_switch_go_before(self):
        self.assertFalse(F.at("room", {"room": False}))
        self.assertTrue(F.at("unknown", {}))

    def test_filter_without_double_separator(self):
        list_ = ["SchrankDesigner_CabinetNew", "Separator", "SchrankDesigner_RoofSlope", "Separator", "SchrankDesigner_CutList",
                 "Separator", "SchrankDesigner_PlannerSend"]
        out = F.filter_(list_, {"room": False, "planner": False})
        self.assertEqual(out, ["SchrankDesigner_CabinetNew", "Separator", "SchrankDesigner_CutList"])


    def test_cut_title_without_material(self):
        import cut_list as ZL
        a = {"letter": "A", "material": "Spanplatte U999", "d": 19.0}
        self.assertEqual(ZL.title(a), "A  Spanplatte U999, 19 mm")
        self.assertEqual(ZL.title(a, with_material=False), "A  19 mm")
        self.assertEqual(ZL.title(dict(a, solid=True, d=14.0), False), "A  Solid wood, 14 mm")


if __name__ == "__main__":
    unittest.main()
