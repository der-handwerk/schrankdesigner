"""
Tests for connector_section.py (round N, N3a): machinings per type and
the section across the joint. No FreeCAD dependency.
    python3 -m unittest discover -s tests
"""

import unittest

import connectors
import connector_section as S


def _values(typ, thickness=19.0, **fields):
    # a count here is typed in (D438): it stays, without a guide value
    return connectors.resolve_from_override(dict(type=typ, **fields), "cabinet", thickness,
                                          count_own="count" in fields)


def _op(b, board, side):
    return [o for o in b["ops"] if o["board"] == board and o["side"] == side
            and o["role"] == "connectors"][0]


def setUpModule():
    # Independent of the user's local connector values
    # (connectors.types in settings.json, Einstellungen > Verbinder):
    # only the catalog's code defaults count
    import copy
    import settings as ES
    data = copy.deepcopy(ES.new_load())
    data.get("connectors", {}).pop("types", None)
    ES._cache = data


def tearDownModule():
    import settings as ES
    ES.new_load()


class TestBoards(unittest.TestCase):

    def test_corner_side_through(self):
        j = {"joint_id": "corner_top_left", "panels": ("top", "side_left")}
        self.assertEqual(S.boards(j, "side_through"), ("top", "side_left"))

    def test_corner_bottom_through_rotates_around(self):
        j = {"joint_id": "corner_top_left", "panels": ("top", "side_left")}
        self.assertEqual(S.boards(j, "Boden durch"), ("side_left", "top"))

    def test_partition_stays(self):
        j = {"joint_id": "partition_1::top", "panels": ("partition_1", "top")}
        self.assertEqual(S.boards(j, "Boden durch"), ("partition_1", "top"))


class TestMachinings(unittest.TestCase):

    def test_dowel_8x40(self):
        b = S.machinings(_values("dowel"), 19, 19)
        self.assertEqual(_op(b, "through", "face")["depth"], 12.0)
        self.assertEqual(_op(b, "butt_joint", "edge")["depth"], 30.0)
        self.assertEqual(b["t"], 9.5)

    def test_screw_4x50(self):
        # plain hole through, pilot hole in the edge; no dowel unless ticked
        b = S.machinings(_values("screw"), 19, 19)
        screw = [o for o in b["ops"] if o["role"] == "screw"]
        self.assertEqual([(o["width"], o["depth"]) for o in screw], [(4.0, 19.0), (2.5, 31.0)])
        self.assertFalse([o for o in b["ops"] if o["beside"]])

    def test_screw_5x60_with_dowel_10x40(self):
        b = S.machinings(_values("screw", size="5x60", dowel=True, dowel_size="10x40"), 19, 19)
        screw = [o for o in b["ops"] if o["role"] == "screw"]
        self.assertEqual([(o["width"], o["depth"]) for o in screw], [(5.0, 19.0), (3.0, 41.0)])
        dowel = [o for o in b["ops"] if o["beside"]]
        self.assertEqual([(o["width"], o["depth"]) for o in dowel], [(10.0, 12.0), (10.0, 30.0)])

    def test_minifix_with_dowel_in_the_middle(self):
        b = S.machinings(_values("minifix", dowel=True), 19, 16)
        dowel = [o for o in b["ops"] if o["beside"]]
        self.assertEqual({o["t"] for o in dowel}, {8.0})          # middle of the 16 board
        self.assertFalse(S.machinings(_values("minifix"), 19, 16)["ops"][-1]["beside"])

    def test_lamello_20_rest_in_19er(self):
        b = S.machinings(_values("biscuit"), 19, 19)
        self.assertAlmostEqual(19 - _op(b, "through", "face")["depth"], 6.7)
        self.assertIsNone(b["warning"])

    def test_lamello_warning_to_through_board(self):
        # 19 butting board, but 15 through board: only 2.7 mm stay there
        b = S.machinings(_values("biscuit", size="20"), 15, 19)
        self.assertIn("2.7 mm left", b["warning"])

    def test_clamex_medius(self):
        b = S.machinings(_values("clamex_p", size="P-14/10 Medius"), 16, 16)
        self.assertEqual(_op(b, "through", "face")["depth"], 10.0)
        self.assertEqual(_op(b, "butt_joint", "edge")["depth"], 14.0)

    def test_domino_6x40_not_through_the_side(self):
        # like a dowel: flat into the face, the rest into the edge
        b = S.machinings(_values("domino"), 19, 19)
        self.assertEqual(_op(b, "through", "face")["depth"], 15.0)
        self.assertEqual(_op(b, "butt_joint", "edge")["depth"], 28.0)
        self.assertEqual(_op(b, "through", "face")["width"], 6.0)
        k = b["body"][0]["rect"]
        self.assertGreater(k[0], -15.0)
        self.assertIsNone(b["warning"])

    def test_domino_too_long_for_df500(self):
        b = S.machinings(_values("domino", size="10x50"), 19, 19)
        self.assertIn("Shorten", b["warning"])

    def test_minifix_from_outer(self):
        b = S.machinings(_values("minifix", drill_side="outer"), 19, 22)
        self.assertEqual(b["t"], 11.0)
        self.assertEqual(b["body"][0]["rect"][3], 22.0)
        go = _op(b, "butt_joint", "face")
        self.assertEqual(go["from"], "outer")

    def test_minifix_19(self):
        b = S.machinings(_values("minifix"), 19, 19)
        go = _op(b, "butt_joint", "face")
        self.assertEqual((go["x"], go["depth"]), (34.0, 14.0))
        self.assertEqual(b["t"], 9.5)

    def test_minifix_a_to_butt_joint_board(self):
        b = S.machinings(_values("minifix", size="B 24"), 19, 22)
        self.assertEqual(b["t"], 11.0)
        self.assertEqual(_op(b, "butt_joint", "face")["x"], 24.0)

    def test_height_from_inner(self):
        b = S.machinings(_values("domino", height_mode="distance_from_bottom",
                                   height_value_mm=6.0), 19, 19)
        self.assertEqual(b["t"], 6.0)

    def test_shelf_support_under_the_bottom(self):
        b = S.machinings(_values("shelf_support_row"), 19, 19)
        self.assertLess(b["t"], 0)
        self.assertEqual(b["ops"][0]["depth"], 12.0)


class TestCutA(unittest.TestCase):

    def test_boards_and_dims(self):
        r = S.cut_a(_values("biscuit"), 19, 19)
        kinds = [f["kind"] for f in r["shapes"]]
        self.assertEqual(kinds.count("board"), 2)
        self.assertEqual(kinds.count("hole"), 2)
        self.assertEqual(kinds.count("part"), 1)
        texts = [f["text"] for f in r["shapes"] if f["kind"] == "dim"]
        self.assertIn("12.3", texts)
        self.assertIn("9.5", texts)

    def test_minifix_piece_long_enough(self):
        r = S.cut_a(_values("minifix"), 19, 19)
        butt_joint = r["shapes"][1]["rect"]
        self.assertGreaterEqual(butt_joint[2], 34 + 7.5 + 10)

    def test_top_right_mirrored(self):
        # top at the top right: the through board (side) lies to the right of the top
        r = S.cut_a(_values("dowel"), 19, 19, "top",
                        (19, 701, 1181, 720), (1190, 710))
        through, butt_joint = r["shapes"][0]["rect"], r["shapes"][1]["rect"]
        self.assertGreater(through[0], butt_joint[0])

    def test_bottom_inner_face_top(self):
        r = S.cut_a(_values("dowel"), 19, 19, "bottom",
                        (19, 0, 1181, 19), (9, 9))
        through, butt_joint = r["shapes"][0]["rect"], r["shapes"][1]["rect"]
        # the side runs upwards from the bottom
        self.assertGreater(through[3], butt_joint[3])

    def test_bottom_through_side_stands(self):
        # "bottom through" at the top left: the side butts against the top from below
        r = S.cut_a(_values("dowel"), 19, 19, "side_left",
                        (0, 0, 19, 701), (9, 710))
        through, butt_joint = r["shapes"][0]["rect"], r["shapes"][1]["rect"]
        self.assertGreater(through[2] - through[0], through[3] - through[1])
        self.assertGreater(butt_joint[3] - butt_joint[1], butt_joint[2] - butt_joint[0])
        self.assertGreater(through[1], butt_joint[1])



_PANELS = {"side_left": (0, 0, 19, 720), "side_right": (581, 0, 600, 720),
           "bottom": (19, 0, 581, 19), "top": (19, 701, 581, 720)}
_CORNER = {"joint_id": "corner_top_left", "panels": ("top", "side_left"), "pos": (0, 720),
         "category": "cabinet"}


def _inner(box, rects):
    """Does the front view of the body lie completely within the boards?"""
    x0, _, z0, x1, _, z1 = box
    return all(any(r[0] - 0.01 <= x <= r[2] + 0.01 and r[1] - 0.01 <= z <= r[3] + 0.01
                   for r in rects)
               for x, z in ((x0, z0), (x1, z0), (x0, z1), (x1, z1)))


class TestCutDims(unittest.TestCase):

    def test_minifix_34_only_once(self):
        # housing middle 34 from the edge = bolt hole 34 deep: one dimension
        shapes = S.cut_a(_values("minifix"), 19, 19)["shapes"]
        texts = [f["text"] for f in shapes if f["kind"] == "dim"]
        self.assertEqual(texts.count("34"), 1, texts)

    def test_cabineo_pocket_length_instead_middle(self):
        shapes = S.cut_a(_values("cabineo"), 19, 19)["shapes"]
        texts = [f["text"] for f in shapes if f["kind"] == "dim"]
        self.assertIn("33.5", texts)
        self.assertNotIn("16.75", texts)


class TestLocationAnd3D(unittest.TestCase):

    def test_location_corner(self):
        lg = S.location(_CORNER, _PANELS, 19, 720)
        self.assertEqual((lg["butt_joint"], lg["through"]), ("top", "side_left"))
        self.assertEqual((lg["d_butt_joint"], lg["d_through"]), (19, 19))
        self.assertFalse(lg["continuous"])

    def test_location_partition_from_beam(self):
        j = {"joint_id": "partition_1::top", "panels": ("partition_1", "top"),
             "pos": (300, 720), "beam": (290.5, 19, 309.5, 701), "category": "cabinet"}
        lg = S.location(j, _PANELS, 19, 720)
        self.assertEqual(lg["butt_joint_rect"], (290.5, 19, 309.5, 701))
        self.assertTrue(lg["continuous"])

    def test_corner_joint_from_obj(self):
        class O:
            CornerJointTopRight = "Boden durch"
        self.assertEqual(S.corner_joint(O(), "corner_top_right"), "Boden durch")
        self.assertEqual(S.corner_joint(O(), "partition_1::top"), "side_through")

    def test_body_in_the_boards_all_types(self):
        lg = S.location(_CORNER, _PANELS, 19, 720)
        for typ in ("dowel", "screw", "biscuit", "clamex_p",
                    "domino", "minifix", "cabinet_connector_screw"):
            body = S.body_3d(_values(typ), lg, 560)
            self.assertTrue(body, typ)
            for k in body:
                self.assertTrue(_inner(k["box"], _PANELS.values()), (typ, k))
                self.assertGreaterEqual(k["box"][1], 0, typ)
                self.assertLessEqual(k["box"][4], 560, typ)

    def test_screw_with_dowel_15_mm_beside(self):
        # screws on the spots, one dowel 15 mm beside each, towards the
        # middle of the joint (user 2026-12-27); the distance can be changed
        lg = S.location(_CORNER, _PANELS, 19, 720)
        middle = lambda k: (k["box"][1] + k["box"][4]) / 2
        body = S.body_3d(_values("screw", count=3, dowel=True), lg, 560)
        screws = sorted({middle(k) for k in body if k["role"] == "screw"})
        dowel = sorted(middle(k) for k in body if k["beside"])
        self.assertEqual(screws, [50.0, 280.0, 510.0])
        self.assertEqual(dowel, [65.0, 295.0, 495.0])
        body = S.body_3d(_values("screw", count=3, dowel=True, dowel_distance_mm=32), lg, 560)
        self.assertEqual(sorted(middle(k) for k in body if k["beside"]), [82.0, 312.0, 478.0])
        # without the tick: no dowel
        self.assertFalse([k for k in S.body_3d(_values("screw", count=3), lg, 560) if k["beside"]])

    def test_shapes_distinct(self):
        lg = S.location(_CORNER, _PANELS, 19, 720)
        form = lambda typ: S.body_3d(_values(typ), lg, 560)[0]["shape"]
        self.assertEqual(form("dowel"), "cylinder")
        self.assertEqual(form("biscuit"), "stadium")
        self.assertEqual(form("domino"), "stadium")
        self.assertEqual(form("clamex_p"), "stadium")     # like Lamello, black

    def test_minifix_outer_height_from_cover_panel(self):
        w = _values("minifix", drill_side="outer")
        self.assertEqual(w["height_mode"], "distance_from_top")
        self.assertEqual(connectors.HEIGHT_MODES_LABEL[w["height_mode"]], "Distance from the outer face")
        self.assertEqual(_values("minifix")["height_mode"], "distance_from_bottom")

    def test_clamex_length_to_lamello(self):
        lg = S.location(_CORNER, _PANELS, 19, 720)
        k = S.body_3d(_values("clamex_p", size="P-14"), lg, 560)[0]
        self.assertEqual(k["box"][4] - k["box"][1], 64)
        x0, _, _, x1, _, _ = k["box"]
        self.assertAlmostEqual(x1 - x0, 27)                    # height P-14

    def test_domino_width_along_the_seam(self):
        lg = S.location(_CORNER, _PANELS, 19, 720)
        k = S.body_3d(_values("domino"), lg, 560)[0]
        self.assertEqual(k["box"][4] - k["box"][1], 20)       # 6x40: 20 wide

    def test_bottom_through_right_top(self):
        j = {"joint_id": "corner_top_right", "panels": ("top", "side_right"),
             "pos": (600, 720), "category": "cabinet"}
        pan = dict(_PANELS, **{"side_right": (581, 0, 600, 701),
                                "top": (19, 701, 600, 720)})
        lg = S.location(j, pan, 19, 720, corner="Boden durch")
        for k in S.body_3d(_values("dowel"), lg, 560):
            self.assertTrue(_inner(k["box"], pan.values()), k)
            self.assertEqual(k["axis"], "z")



_PAN_MS = {"side_left": (0, 0, 19, 720), "side_right": (781, 0, 800, 720),
           "bottom": (19, 0, 781, 19), "top": (19, 701, 781, 720),
           "partition_1": (390.5, 19, 409.5, 701)}
_ZB_L = {"joint_id": "ZB1::partition_1", "panels": ("ZB1", "partition_1"),
         "pos": (390.5, 360), "beam": (19, 350.5, 390.5, 369.5), "category": "cabinet"}
_ZB_R = {"joint_id": "ZB2::partition_1", "panels": ("ZB2", "partition_1"),
         "pos": (409.5, 360), "beam": (409.5, 350.5, 781, 369.5), "category": "cabinet"}


class TestN4Null(unittest.TestCase):
    """Round N4-0: Cabineo, face names by position, both sides."""

    def test_cabineo_pocket_and_screw(self):
        lg = S.location(_CORNER, _PANELS, 19, 720)
        b = S.machinings(_values("cabineo"), 19, 19)
        pocket = _op(b, "butt_joint", "face")
        self.assertEqual((pocket["kind"], pocket["depth"], pocket["length_seam"]), ("pocket", 11.0, 15.0))
        self.assertEqual(_op(b, "through", "face")["depth"], 12.0)
        self.assertEqual(b["t"], 6.0)
        for k in S.body_3d(_values("cabineo"), lg, 560):
            self.assertTrue(_inner(k["box"], _PANELS.values()), k)

    def test_cabineo_8_and_warnings(self):
        self.assertEqual(S.machinings(_values("cabineo", size="8"), 19, 19)["ops"][1]["depth"], 8.0)
        self.assertIn("left", S.machinings(_values("cabineo", size="12"), 13, 19)["warning"])
        self.assertIn("from 14", S.machinings(_values("cabineo", size="8"), 19, 12)["warning"])

    def test_cabineo_from_outer(self):
        w = _values("cabineo", drill_side="outer")
        self.assertEqual(w["height_mode"], "distance_from_top")
        self.assertEqual(S.machinings(w, 19, 19)["t"], 13.0)

    def test_sides_names(self):
        self.assertEqual(S.sides_names(_CORNER, S.location(_CORNER, _PANELS, 19, 720)),
                         ("Inner face", "Outer face"))
        self.assertEqual(S.sides_names(_ZB_L, S.location(_ZB_L, _PAN_MS, 19, 720)), ("bottom", "top"))
        ms = {"joint_id": "partition_1::top", "panels": ("partition_1", "top"),
              "pos": (400, 720), "beam": (390.5, 19, 409.5, 701), "category": "cabinet"}
        self.assertEqual(S.sides_names(ms, S.location(ms, _PAN_MS, 19, 720)), ("right", "left"))

    def test_collision_minifix_both_sides(self):
        e = [(j["joint_id"], j["joint_id"], _values("minifix"), S.location(j, _PAN_MS, 19, 720))
             for j in (_ZB_L, _ZB_R)]
        k = S.collisions(e, 560)
        self.assertEqual(set(k), {"ZB1::partition_1", "ZB2::partition_1"})
        self.assertIn("11 + 11", k["ZB1::partition_1"])

    def test_no_collision_cabineo_8_or_offset(self):
        e = [(j["joint_id"], j["joint_id"], _values("cabineo", size="8"),
              S.location(j, _PAN_MS, 19, 720)) for j in (_ZB_L, _ZB_R)]
        self.assertEqual(S.collisions(e, 560), {})
        offset = dict(_ZB_R, pos=(409.5, 500), beam=(409.5, 490.5, 781, 509.5))
        e = [(j["joint_id"], j["joint_id"], _values("minifix"), S.location(j, _PAN_MS, 19, 720))
             for j in (_ZB_L, offset)]
        self.assertEqual(S.collisions(e, 560), {})



class TestPartMachinings(unittest.TestCase):
    """Round N4a: machinings per part in part coordinates."""

    def _part(self, typ, board, **fields):
        lg = S.location(_CORNER, _PANELS, 19, 720)
        return S.part_machinings(board, _PANELS[board], 560,
                                    [(_values(typ, **fields), lg, typ)], 560)

    def test_screw_with_dowel_side(self):
        fs = self._part("screw", "side_left", dowel=True)
        dowel = [f for f in fs if f["role"] == "connectors"]
        screw = [f for f in fs if f["role"] == "screw"]
        self.assertEqual({(f["d"], f["depth"], f["from"]) for f in dowel}, {(8.0, 12.0, "inner")})
        self.assertEqual({(f["d"], f["from"]) for f in screw}, {(4.0, "through")})
        # guide value 150 (D439): 4 screws at 50 / 203.3 / 356.7 / 510 from the front
        self.assertEqual(sorted(f["v"] for f in screw), [-230.0, -76.7, 76.7, 230.0])
        self.assertEqual(sorted(f["v"] for f in dowel), [-215.0, -61.7, 61.7, 215.0])
        self.assertEqual({f["dowel"] for f in fs}, {"8x40"})
        self.assertEqual(dowel[0]["u"], 350.5)                             # 710.5 - 360

    def test_short_partition_positions_from_their_back_edge(self):
        # partition_2..532 (in front of the back panel), top 0..558: the joint
        # is 2..532, back 40 from 532 instead of from the cabinet depth (user
        # 2026-11-11: "the lamello sits only half in the side")
        j = {"joint_id": "partition_1::top", "panels": ("partition_1", "top"),
             "pos": (300, 720), "beam": (290.5, 19, 309.5, 701), "category": "cabinet"}
        depths = {"partition_1": (2.0, 532.0), "top": (0.0, 558.0)}
        lg = S.location(j, _PANELS, 19, 720, depths=depths)
        self.assertEqual(lg["joint_gap"], (2.0, 532.0))
        locations, next_to = S.positions(_values("biscuit", count=2), lg, 560)
        self.assertEqual(locations, [42.0, 492.0])     # Lamello: 40 front/back
        # at the divider side (board 2..532, b 530) the back spot lies
        # 40 in front of its back edge
        fs = S.part_machinings("partition_1", lg["butt_joint_rect"], 530,
                                  [(_values("biscuit", count=2), lg, "L")], 560)
        self.assertEqual(sorted({f["v"] for f in fs}), [-225.0, 225.0])
        # with edge band at the front (finished 0..532, core 2..532): positions
        # from the finished front edge, v around the core middle
        depths2 = {"partition_1": (0.0, 532.0, 2.0, 532.0), "top": (0.0, 558.0, 2.0, 558.0)}
        lg2 = S.location(j, _PANELS, 19, 720, depths=depths2)
        self.assertEqual(S.positions(_values("biscuit", count=2), lg2, 560)[0],
                         [40.0, 492.0])
        fs2 = S.part_machinings("partition_1", lg2["butt_joint_rect"], 530,
                                   [(_values("biscuit", count=2), lg2, "L")], 560)
        self.assertEqual(sorted({f["v"] for f in fs2}), [-227.0, 225.0])
        # without depths as before over the whole cabinet depth
        lg0 = S.location(j, _PANELS, 19, 720)
        self.assertEqual(S.positions(_values("biscuit", count=2), lg0, 560)[0],
                         [40.0, 520.0])

    def test_minifix_lid(self):
        fs = self._part("minifix", "top")
        go = [f for f in fs if f["kind"] == "hole"]
        self.assertEqual({(f["d"], f["depth"], f["from"]) for f in go}, {(15.0, 14.0, "inner")})
        self.assertEqual(go[0]["u"], 53 - 300)                             # 19 + 34
        edge = [f for f in fs if f["kind"] == "edge"]
        self.assertEqual({(f["end"], f["depth"], f["w"]) for f in edge}, {(-1, 34.0, 9.5)})

    def test_lamello_slot_and_edge(self):
        side = self._part("biscuit", "side_left")
        self.assertEqual({(f["kind"], f["length_u"], f["length_v"]) for f in side},
                         {("slot", 4.0, 65.7)})
        lid = self._part("biscuit", "top")
        self.assertEqual({(f["kind"], f["width_w"], f["length_v"], f["round"]) for f in lid},
                         {("edge", 4.0, 65.7, False)})

    def test_cabineo_pocket_from_outer(self):
        fs = self._part("cabineo", "top", drill_side="outer")
        pocket = [f for f in fs if f["kind"] == "slot"]
        self.assertEqual({(f["length_u"], f["length_v"], f["depth"], f["from"]) for f in pocket},
                         {(33.5, 15.0, 11.0, "outer")})


if __name__ == "__main__":
    unittest.main()


_PAN_ST = dict(_PANELS, **{"rail_top_front": (19, 640, 581, 720),
                           "rail_top_back": (19, 640, 581, 720),
                           "rail_bottom_front": (19, 0, 581, 80)})
_DEEP_ST = {"rail_top_front": (2.0, 21.0, 2.0, 21.0), "rail_top_back": (531.0, 550.0),
            "rail_bottom_front": (2.0, 21.0, 2.0, 21.0), "side_left": (0.0, 552.0, 2.0, 552.0)}


def _st(part, on_edge=True):
    corner = "corner_bottom_left" if part.startswith("rail_bottom_") else "corner_top_left"
    j = {"joint_id": f"{corner}#{part.rsplit('_', 1)[1]}", "panels": (part, "side_left"),
         "upright": on_edge, "across_mm": 80, "category": "cabinet"}
    return S.location(j, _PAN_ST, 19, 720, depths=_DEEP_ST)


class TestStandingTraverse(unittest.TestCase):
    """Round X (D137): on a standing rail the connectors run in the height,
    with the same rules (distance bottom/top) as elsewhere."""

    D2 = dict(count=2, distance_front_mm=20, distance_back_mm=20)

    def test_location(self):
        lg = _st("rail_top_front")
        self.assertTrue(lg["across"])
        self.assertEqual((lg["d_butt_joint"], lg["joint_gap"]), (19.0, (640, 720)))
        self.assertIsNone(_st("rail_top_front", on_edge=False)["across"])

    def test_two_dowel_stacked(self):
        lg = _st("rail_top_front")
        w = _values("dowel", **self.D2)
        self.assertEqual(S.positions(w, lg, 560)[0], [660.0, 700.0])
        ks = S.body_3d(w, lg, 560)
        self.assertEqual([round((k["box"][2] + k["box"][5]) / 2, 1) for k in ks], [660.0, 700.0])
        for k in ks:
            x0, y0, z0, x1, y1, z1 = k["box"]
            self.assertTrue(x0 < 19 < x1 and 2 <= y0 and y1 <= 21, k)   # in the rail thickness
            self.assertEqual(round((y0 + y1) / 2, 1), 11.5)

    def test_lamello_stands(self):
        k = S.body_3d(_values("biscuit"), _st("rail_top_front"), 560)[0]
        x0, y0, z0, x1, y1, z1 = k["box"]
        self.assertGreater(z1 - z0, 40)      # long in the height
        self.assertLess(y1 - y0, 5)          # thin in the depth

    def test_exact_filled_on_connector(self):
        # 40 + 40 = 80: not three at one spot, one in the middle
        self.assertEqual(S.positions(_values("biscuit"), _st("rail_top_front"), 560)[0],
                         [680.0])

    def test_parts(self):
        lg = _st("rail_top_front")
        w = _values("dowel", **self.D2)
        side = S.part_machinings("side_left", _PAN_ST["side_left"], 550, [(w, lg, "D")], 560)
        self.assertEqual(sorted(f["u"] for f in side), [300.0, 340.0])     # 660/700 - 360
        self.assertEqual({(f["v"], f["from"]) for f in side}, {(-265.5, "inner")})
        rail = S.part_machinings("rail_top_front", _PAN_ST["rail_top_front"], 80,
                                    [(w, lg, "D")], 560)
        self.assertEqual(sorted(f["v"] for f in rail), [-20.0, 20.0])       # from the middle, bottom -
        self.assertEqual({(f["kind"], f["end"], f["w"]) for f in rail}, {("edge", -1, 9.5)})

    def test_back_and_bottom(self):
        w = _values("dowel", **self.D2)
        lg = _st("rail_top_back")
        y = [round((k["box"][1] + k["box"][4]) / 2, 1) for k in S.body_3d(w, lg, 560)]
        self.assertEqual(y, [540.5, 540.5])
        lg = _st("rail_bottom_front")
        ks = S.body_3d(w, lg, 560)
        self.assertEqual([round((k["box"][2] + k["box"][5]) / 2, 1) for k in ks], [20.0, 60.0])
        self.assertEqual({round((k["box"][1] + k["box"][4]) / 2, 1) for k in ks}, {11.5})

    def test_front_view(self):
        fr = S.cut_in_cabinet(_values("dowel", **self.D2), _st("rail_top_front"))
        dims = [x["text"] for x in fr["shapes"] if x["kind"] == "dim"]
        self.assertEqual(dims[:3], ["20", "40", "20"])
        self.assertEqual(len([x for x in fr["shapes"] if x["kind"] == "part"]), 2)
