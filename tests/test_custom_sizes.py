import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import custom_sizes as EM  # noqa: E402


class _Obj:
    def __init__(self, text=""):
        self.CustomSizes = text


class TestOwnDims(unittest.TestCase):
    feats = [{"kind": "hole", "u": -200.0, "v": 50.0, "d": 8},
             {"kind": "cut_out", "rect": (0.0, 0.0, 100.0, 40.0)}]

    def test_anchor_list_edges_and_features(self):
        list_ = EM.anchor_list(self.feats, 600, 400)
        self.assertEqual([t for t, _a in list_[:4]], ["Edge left", "Edge right", "Edge bottom", "Edge top"])
        self.assertEqual(list_[4][1], {"type": "feature", "kind": "hole", "u0": 100.0, "v0": 250.0,
                                       "reference": ["left", "top"], "du": 100.0, "dv": 150.0})
        self.assertIn("Ø8", list_[4][0])

    def test_feature_follows_size(self):
        a = {"type": "feature", "kind": "hole", "u0": 100.0, "v0": 250.0}
        # part 20 mm wider: the middle moves, the hole stays 100 from the left
        p = EM.resolve(a, [{"kind": "hole", "u": -210.0, "v": 50.0}], 620, 400)
        self.assertEqual(p, {"u": -210.0, "v": 50.0})
        # too far away: drops out
        self.assertIsNone(EM.resolve(a, [{"kind": "hole", "u": 200.0, "v": 50.0}], 620, 400))

    def test_hole_top_follows_top_edge(self):
        f = {"kind": "hole", "u": 250.0, "v": 50.0}
        a = EM.anchor_from_feature(f, 600, 400)
        # 100 higher: the hole 50 below the top edge moves 50 along
        p = EM.resolve(a, [{"kind": "hole", "u": 250.0, "v": 100.0}], 600, 500)
        self.assertEqual(p, {"u": 250.0, "v": 100.0})

    def test_features_direction_fits(self):
        o = _Obj('{"bottom": [{"a": {"type": "edge", "edge": "left"}, '
                 '"b": {"type": "feature", "kind": "hole", "u0": 100, "v0": 250}, "richtung": "h"}, '
                 '{"a": {"type": "edge", "edge": "bottom"}, "b": {"type": "edge", "edge": "left"}, "richtung": "h"}]}')
        m = EM.features(o, "bottom", self.feats, 600, 400)
        self.assertEqual(len(m), 1)           # the second one: edge bottom does not fit horizontal
        self.assertEqual(EM.coordinate(m[0]["a"], "h", 301, 201), -301)
        self.assertEqual(EM.coordinate(m[0]["b"], "h", 301, 201), -200.0)

    def test_write_empty_clears(self):
        o = _Obj()
        EM.write(o, "bottom", [{"a": {}, "b": {}, "direction": "h"}])
        self.assertIn("bottom", o.CustomSizes)
        EM.write(o, "bottom", [])
        self.assertEqual(o.CustomSizes, "")


if __name__ == "__main__":
    unittest.main()
