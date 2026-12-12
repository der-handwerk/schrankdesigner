"""Solid wood (user 2026-11-15, D255/D256): the dovetailed drawer frame is
solid wood, not boards; its own section with finished size and m³, no
cutting plan; the bottom stays a board."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import cutting_plan as SP
import parts_list as TL
import part_material as TM
import cut_list as ZL


_PIECE = {"Schubkasten Seite": "drawer_side", "Schubkasten Boden": "drawer_bottom"}


def _part(label, kind, l, b, d, count=1):
    return {"label": label, "type": "drawer", "part_id": "drawer", "piece": _PIECE.get(label, "drawer_side"),
            "l": l, "b": b, "d": d,
            "shape": "board", "material_kind": kind, "material": kind, "count": count}



def _standard(path):
    """Value from default_settings.json (not ES.get: without FreeCAD the
    local settings.json in the addon folder would be the user's own file)."""
    import settings as ES
    k = ES.standard()
    for t in path.split("."):
        k = k.get(t) if isinstance(k, dict) else None
    return k

class TestSolidWood(unittest.TestCase):
    def _sections(self):
        parts = [TL.part(_part("Schubkasten Seite", "solid_wood", 500, 120, 15, 2), "K"),
                 TL.part(_part("Schubkasten Boden", "plywood", 500, 400, 8), "K"),
                 TL.part(_part("side_left", "chipboard", 720, 560, 19), "K")]
        return ZL.sections(TL.merge(parts), ["solid_wood"])

    def test_own_section_at_end_with_m3(self):
        a = self._sections()
        self.assertEqual([x["solid"] for x in a], [False, False, True])
        m = a[-1]
        self.assertAlmostEqual(m["volume_m3"], 500 * 120 * 15 * 2 / 1e9, places=4)
        self.assertEqual(ZL.sum_text(m), "0,002 m³")
        self.assertTrue(ZL.sum_text(a[0]).endswith("m²"))

    def test_only_finished_size(self):
        z = self._sections()[-1]["rows"][0]
        w = ZL.values(z, 5.0)
        self.assertEqual((w["length"], w["width"]), ("500", "120"))
        self.assertEqual((w["z_length"], w["v_length"], w["cutting"]), ("", "", ""))

    def test_not_in_cutting_plan(self):
        a = self._sections()
        plans = SP.all_(a, 0.0, {"": [2800.0, 2070.0]}, 4.0, 10.0)
        self.assertEqual(len(plans), 2)
        self.assertFalse(any(x["solid"] for x, _p in plans))

    def test_without_solid_wood_kinds_all_board(self):
        parts = [TL.part(_part("Schubkasten Seite", "solid_wood", 500, 120, 15), "K")]
        self.assertFalse(ZL.sections(TL.merge(parts))[0]["solid"])

    def test_large_small_any(self):
        parts = [TL.part(_part("Schubkasten Seite", "Solid_Wood ", 500, 120, 15), "K")]
        self.assertTrue(ZL.sections(TL.merge(parts), ["solid_wood"])[0]["solid"])

    def test_standard_drawer_frame_solid_bottom_not(self):
        # solid wood for the frame is in the defaults (D395), not in the code
        frame = TM.resolve("drawer_side", None, _standard)
        bottom = TM.resolve("drawer_bottom", None, _standard)
        self.assertEqual(TM.category("drawer_side"), "drawers")
        self.assertEqual(frame["kind"], "solid_wood")
        self.assertEqual(bottom["kind"], "")

    def test_spacer_also_solid(self):
        # user 2026-11-15: spacers are solid wood, like the frame
        self.assertEqual(TM.category("spacer"), "drawers")
        self.assertEqual(TM.resolve("spacer", None, _standard)["kind"], "solid_wood")

    def test_default_works_before_standard(self):
        r = TM.resolve("drawer_side", None, lambda p: "chipboard" if p.endswith(".kind") else "")
        self.assertEqual(r["kind"], "chipboard")


if __name__ == "__main__":
    unittest.main()


class TestBandTop(unittest.TestCase):
    """D258: under the roof slope the topmost hinge sits 64 mm lower."""

    def test_topmost_band_64_deeper(self):
        import hinge_calc as TC
        normal = TC.compute_cup_hinge_positions(1200, 500, z_bot=100, z_hole0=37)
        deeper = TC.compute_cup_hinge_positions(1200, 500, z_bot=100, z_hole0=37, top_down=64)
        self.assertEqual(len(normal), len(deeper))
        self.assertAlmostEqual(normal[-1]["cup_z"] - deeper[-1]["cup_z"], 64.0, places=1)
        self.assertEqual(normal[0]["cup_z"], deeper[0]["cup_z"])
