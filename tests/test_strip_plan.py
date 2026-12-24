"""strip_plan.py: strip cutting for the panel saw (user 2026-12-19)."""
import io
import json
import os
import random
import subprocess
import sys
import unittest

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, _ROOT)

import strip_plan as SP

BOARD, KERF, TRIM = (2800, 2070), 4, 10
# finished sizes; rough = +5 mm per edge
_MIXED = [(497, 1796), (497, 1796), (797, 196), (797, 196), (797, 296), (797, 296), (597, 396),
          (597, 396), (397, 716), (397, 716), (447, 716), (797, 80), (50, 716), (560, 720)]


def _parts(sizes, grain=False):
    return [{"key": str(i + 1), "l": max(w, h) + 10, "b": min(w, h) + 10, "grain": grain}
            for i, (w, h) in enumerate(sizes)]


def _keys(p):
    return sorted(q["key"] for b in p["boards"] for q in b["parts"])


class TestStrips(unittest.TestCase):
    def test_mixed_fronts_fit_one_board_in_strips_from_the_top(self):
        p = SP.plan(_parts(_MIXED), BOARD, KERF, TRIM)
        self.assertEqual(SP.overlaps(p), [])
        self.assertEqual(len(p["boards"]), 1)
        self.assertEqual(_keys(p), sorted(str(i + 1) for i in range(len(_MIXED))))
        strips = p["boards"][0]["strips"]
        self.assertEqual(len(strips), 3)
        # the saw measures from the bottom: what stays below each cut
        below = 2070 - 2 * TRIM
        for s in strips:
            below -= s["width"] + KERF
            self.assertEqual(s["fence"], max(0, below))
        # every part lies inside its strip
        for q in p["boards"][0]["parts"]:
            s = strips[q["strip"] - 1]
            self.assertGreaterEqual(q["y"], s["y"])
            self.assertLessEqual(q["y"] + q["b"], s["y"] + s["width"] + 1e-6)

    def test_stacked_parts_are_marked_for_one_more_cut(self):
        p = SP.plan(_parts(_MIXED), BOARD, KERF, TRIM)
        parts = p["boards"][0]["parts"]
        stacks = {}
        for q in parts:
            stacks.setdefault((q["strip"], q["piece"]), []).append(q)
        stacked = [q for v in stacks.values() if len(v) > 1 for q in v]
        self.assertTrue(stacked)
        self.assertTrue(all(q["rip"] for q in stacked))

    def test_a_small_part_goes_where_it_needs_no_extra_crosscut(self):
        # no. 12 (807 x 90) belongs under no. 6 (807 long), not under the
        # 1806 long cabinet door (user 2026-12-19)
        p = SP.plan(_parts(_MIXED), BOARD, KERF, TRIM)
        parts = {q["key"]: q for q in p["boards"][0]["parts"]}
        self.assertEqual((parts["12"]["strip"], parts["12"]["piece"]), (parts["6"]["strip"], parts["6"]["piece"]))
        self.assertFalse(any(q["crosscut"] for q in parts.values()))

    def test_parts_one_after_another_in_a_row_save_a_board(self):
        # the extra cut level (user 2026-12-20, as CutList Optimizer): a row
        # ripped off a piece carries several parts along it; this job needs
        # 3 boards without it, 2 with it
        sizes = [(60, 1196), (396, 716), (446, 396), (110, 140), (396, 2692), (796, 246), (796, 2692),
                 (296, 140), (496, 196), (596, 396), (396, 2692), (446, 296), (446, 1796), (796, 246),
                 (496, 1196), (446, 2692), (396, 2003), (596, 296), (60, 296), (396, 1796)]
        p = SP.plan(_parts(sizes), BOARD, KERF, TRIM)
        self.assertEqual(SP.overlaps(p), [])
        self.assertEqual(len(p["boards"]), 2)
        self.assertEqual(_keys(p), sorted(str(i + 1) for i in range(len(sizes))))
        # parts sharing a row of a piece need their own crosscut
        rows = {}
        for b in p["boards"]:
            for q in b["parts"]:
                rows.setdefault((id(b), q["strip"], q["piece"], q["y"] if not b["across"] else q["x"]), []).append(q)
        self.assertTrue(any(len(r) > 1 and all(q["crosscut"] for q in r) for r in rows.values()))

    def test_no_strip_thinner_than_the_saw_minimum(self):
        # user 2026-12-20: the panel saw cuts no strip under ~60 mm; thin
        # parts share a wider strip and are split later, and a rest thinner
        # than that stays on the last strip (no cut at the fence)
        sizes = _MIXED + [(23, 2238), (23, 1612), (23, 1040), (23, 850), (23, 720), (23, 720)]
        p = SP.plan(_parts(sizes), BOARD, KERF, TRIM, 60)
        self.assertEqual(SP.overlaps(p), [])
        self.assertEqual(_keys(p), sorted(str(i + 1) for i in range(len(sizes))))
        for b in p["boards"]:
            for s in b["strips"]:
                self.assertTrue(s["fence"] == 0 or s["fence"] >= 60, s)
                if s["fence"] > 0:
                    self.assertGreaterEqual(s["width"], 60)
                # no crosscut piece shorter either
                self.assertTrue(all(pc["len"] >= 60 for pc in s["pieces"]), s)
            thin = [q for q in b["parts"] if q["b"] < 60]
            self.assertTrue(all(q["rip"] for q in thin))

    def test_each_sheet_has_its_own_direction(self):
        # user 2026-12-20: the saw direction per sheet, not once for all; this
        # job lies on the first sheet and stands on the second
        sizes = [(496, 1900), (296, 1900), (496, 716), (296, 1196), (596, 1196), (296, 716), (396, 1900),
                 (596, 296), (296, 396), (396, 2003)]
        p = SP.plan(_parts(sizes), BOARD, KERF, TRIM)
        self.assertEqual(SP.overlaps(p), [])
        self.assertEqual(_keys(p), sorted(str(i + 1) for i in range(len(sizes))))
        self.assertEqual([b["across"] for b in p["boards"]], [False, True])
        self.assertEqual(p["across"], p["boards"][0]["across"])

    def test_grain_parts_never_turn(self):
        p = SP.plan(_parts(_MIXED, grain=True), BOARD, KERF, TRIM)
        self.assertEqual(SP.overlaps(p), [])
        self.assertFalse(any(q["rotated"] for b in p["boards"] for q in b["parts"]))

    def test_many_parts_go_on_more_boards_each_once(self):
        random.seed(1)
        sizes = [(random.choice([397, 447, 597, 797]), random.choice([140, 283, 716, 1276])) for _ in range(40)]
        p = SP.plan(_parts(sizes), BOARD, KERF, TRIM)
        self.assertGreater(len(p["boards"]), 1)
        self.assertEqual(SP.overlaps(p), [])
        self.assertEqual(_keys(p), sorted(str(i + 1) for i in range(40)))

    def test_strips_across_stand_with_the_first_on_the_right(self):
        # the saw is turned, the board stays (user 2026-12-19): a set of long
        # narrow parts that only fits well across
        sizes = [(2000, 190)] * 10
        p = SP.plan(_parts(sizes), BOARD, KERF, TRIM)
        self.assertTrue(p["across"])
        self.assertEqual(p["board"], (2800.0, 2070.0))
        self.assertEqual(SP.overlaps(p), [])
        strips = p["boards"][0]["strips"]
        self.assertEqual(strips[0]["x"], max(s["x"] for s in strips))
        # standing: the strip runs from top to bottom
        self.assertEqual(strips[0]["h"], 2070 - 2 * TRIM)
        # fence from the left edge: what stays left of the cut
        self.assertEqual(strips[0]["fence"], 2800 - 2 * TRIM - strips[0]["width"] - KERF)
        self.assertAlmostEqual(strips[0]["x"] - TRIM, strips[0]["fence"] + KERF)

    def test_grain_parts_keep_their_length_along_the_board_both_ways(self):
        for sizes in (_MIXED, [(2000, 190)] * 10):
            p = SP.plan(_parts(sizes, grain=True), BOARD, KERF, TRIM)
            self.assertEqual(SP.overlaps(p), [])
            self.assertFalse(any(q["rotated"] for b in p["boards"] for q in b["parts"]))
            self.assertTrue(all(q["w"] >= q["h"] for b in p["boards"] for q in b["parts"]))

    def test_a_part_larger_than_the_board_is_named(self):
        p = SP.plan(_parts([(597, 716), (2100, 2900)]), BOARD, KERF, TRIM)
        self.assertEqual(p["too_large"], ["2"])
        self.assertEqual(_keys(p), ["1"])

    def test_the_server_runs_the_same_file(self):
        job = {"parts": _parts(_MIXED[:4]), "board": list(BOARD), "kerf": KERF, "trim": TRIM}
        out = subprocess.run([sys.executable, "-I", os.path.join(_ROOT, "strip_plan.py")],
                             input=json.dumps(job), capture_output=True, text=True, check=True)
        self.assertEqual(len(json.load(io.StringIO(out.stdout))["boards"][0]["parts"]), 4)


if __name__ == "__main__":
    unittest.main()
