"""Furnier-Planer: client, browser sign-in, sidecar (step 5). A fake
Planer runs locally (http.server), no network to the outside."""
import base64
import hashlib
import http.server
import json
import os
import sys
import tempfile
import threading
import unittest
import urllib.parse
import urllib.request
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import planner_login as FA
import planner_sidecar as SC
import planner_client as FC

_DATA = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                     "data", "parts_list_sample.json"), encoding="utf-8"))


class _Planner:
    """A fake Furnier-Planer with the four routes."""

    def __init__(self):
        self.codes, self.uploads, self.deleted = {}, [], []
        p = self

        class H(http.server.BaseHTTPRequestHandler):
            def _answer(self, code, data=None):
                raw = json.dumps(data).encode() if data is not None else b""
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def _body(self):
                return self.rfile.read(int(self.headers.get("Content-Length", 0)))

            def do_POST(self):
                body = self._body()
                if self.path == "/api/freecad/token":
                    d = json.loads(body)
                    c = p.codes.pop(d["code"], None)
                    ch = base64.urlsafe_b64encode(hashlib.sha256(d["code_verifier"].encode()).digest()).decode().rstrip("=")
                    if not c or c["challenge"] != ch or c["redirect"] != d["redirect_uri"]:
                        return self._answer(400, {"message": "ungueltig"})
                    return self._answer(200, {"token": "7|geheim", "email": "kunde@example.com"})
                if self.path == "/api/feedback":
                    p.uploads.append((self.path, self.headers.get("Authorization"), body))
                    return self._answer(201, {"id": 1, "message": "Danke!"})
                if self.path in ("/api/uploads", "/api/guest/uploads"):
                    if self.path == "/api/uploads" and self.headers.get("Authorization") != "Bearer 7|geheim":
                        return self._answer(401, {"message": "Unauthenticated."})
                    p.uploads.append((self.path, self.headers.get("Authorization"), body))
                    if self.path == "/api/guest/uploads" and len(p.uploads) > 5:
                        return self._answer(429, {"message": "Ohne Konto geht das Senden 5 Mal am Tag."})
                    return self._answer(201, {"upload_id": 1, "status": "ready", "url": "http://x/uploads/1"})
                self._answer(404)

            def do_DELETE(self):
                p.deleted.append(self.headers.get("Authorization"))
                self._answer(204)

            def log_message(self, *a):
                pass

        self.server = http.server.HTTPServer(("127.0.0.1", 0), H)
        self.url = "http://127.0.0.1:%d" % self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def allow(self, login_url):
        """What the browser does: the Planer remembers the code and sends the
        browser to the address in FreeCAD."""
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(login_url).query))
        self.codes["c0de"] = {"challenge": q["code_challenge"], "redirect": q["redirect_uri"]}
        target = q["redirect_uri"] + "?" + urllib.parse.urlencode({"code": "c0de", "state": q["state"]})
        return urllib.request.urlopen(target, timeout=5).read().decode()


class TestDrain(unittest.TestCase):
    def setUp(self):
        self.planner = _Planner()
        self.p = mock.patch.object(FC, "ADDRESS", self.planner.url)
        self.p.start()
        self.s = mock.patch.object(FC, "store", FC.DictStore())
        self.s.start()
        self.step = tempfile.NamedTemporaryFile(suffix=".step", delete=False)
        self.step.write(b"ISO-10303-21;")
        self.step.close()

    def tearDown(self):
        self.p.stop()
        self.s.stop()
        self.planner.server.shutdown()
        os.unlink(self.step.name)

    def test_login_send_logout(self):
        verifier, challenge = FC.pkce()
        recv = FA.Receiver()
        try:
            url = FC.login_url(recv.redirect_uri, recv.state, challenge)
            self.assertTrue(url.startswith(self.planner.url + "/freecad/connect?"))
            side = self.planner.allow(url)
            self.assertIn("signed in", side)
            self.assertEqual(recv.result(), {"code": "c0de"})
        finally:
            recv.stop()
        self.assertEqual(FC.token_swap("c0de", verifier, recv.redirect_uri), "kunde@example.com")
        self.assertEqual(FC.signed_in_as(), "kunde@example.com")
        a = FC.upload(self.step.name, {"fronts": []}, "Küche")
        self.assertEqual(a["status"], "ready")
        away, auth, body = self.planner.uploads[-1]
        self.assertEqual((away, auth), ("/api/uploads", "Bearer 7|geheim"))
        self.assertIn(b'name="sidecar"', body)
        FC.logout()
        self.assertEqual(self.planner.deleted, ["Bearer 7|geheim"])
        self.assertEqual((FC.token(), FC.signed_in_as()), ("", ""))

    def test_wrong_secret_gives_nothing(self):
        _v, challenge = FC.pkce()
        recv = FA.Receiver()
        try:
            self.planner.allow(FC.login_url(recv.redirect_uri, recv.state, challenge))
        finally:
            recv.stop()
        with self.assertRaises(FC.PlannerError):
            FC.token_swap("c0de", "anderes-geheimnis-" * 3, recv.redirect_uri)
        self.assertEqual(FC.token(), "")

    def test_without_account_with_installation_and_limit(self):
        for _i in range(5):
            FC.upload(self.step.name, {}, "K")
        away, auth, body = self.planner.uploads[-1]
        self.assertEqual((away, auth), ("/api/guest/uploads", None))
        self.assertIn(FC.installation().encode(), body)
        with self.assertRaises(FC.PlannerError) as f:
            FC.upload(self.step.name, {}, "K")
        self.assertIn("5 Mal am Tag", str(f.exception))
        # the same installation stays
        self.assertEqual(FC.installation(), FC.installation())

    def test_feedback_without_account_with_file(self):
        """Feedback goes without a token, with consent, details and the file."""
        a = FC.feedback({"kind": "problem", "title": "T", "body": "B", "steps": None,
                         "email": None, "info": {"freecad_version": "1.1.3"}}, self.step.name)
        self.assertEqual(a["message"], "Danke!")
        away, auth, body = self.planner.uploads[-1]
        self.assertEqual((away, auth), ("/api/feedback", None))
        for part in (b'name="consent"', b'name="installation"', b'1.1.3', b'filename="', b"ISO-10303-21;"):
            self.assertIn(part, body)
        # empty fields are left out, no file without a path
        FC.feedback({"kind": "suggestion", "title": "T", "body": "B", "steps": None, "email": None})
        body = self.planner.uploads[-1][2]
        self.assertNotIn(b'name="steps"', body)
        self.assertNotIn(b'name="file"', body)

    def test_expired_token_becomes_forget(self):
        FC.store.set("Token", "9|alt")
        FC.store.set("Email", "a@b.de")
        with self.assertRaises(FC.PlannerError) as f:
            FC.upload(self.step.name, {}, "K")
        self.assertIn("sign in again", str(f.exception))
        self.assertEqual(FC.token(), "")



class TestFixedAddress(unittest.TestCase):
    def test_settings_change_the_address_not(self):
        # user 2026-11-15: send only to your own Furnier-Planer
        with mock.patch.object(FC.ES, "get", lambda k, d=None: "https://fremd.example"):
            self.assertEqual(FC.basis_url(), FC.ADDRESS)
            self.assertTrue(FC.login_url("http://127.0.0.1:1/fertig", "s" * 10, "c" * 43)
                            .startswith(FC.ADDRESS + "/freecad/connect?"))


class TestReceiver(unittest.TestCase):
    def test_foreign_state_becomes_ignored(self):
        e = FA.Receiver()
        try:
            with self.assertRaises(urllib.error.HTTPError):
                urllib.request.urlopen(e.redirect_uri + "?code=x&state=falsch", timeout=5)
            self.assertIsNone(e.result())
            urllib.request.urlopen(e.redirect_uri + "?" + urllib.parse.urlencode(
                {"error": "abgelehnt", "state": e.state}), timeout=5).read()
            self.assertEqual(e.result(), {"error": "abgelehnt"})
        finally:
            e.stop()

    def test_only_own_calculator(self):
        e = FA.Receiver()
        try:
            self.assertTrue(e.redirect_uri.startswith("http://127.0.0.1:"))
            self.assertEqual(e._server.server_address[0], "127.0.0.1")
        finally:
            e.stop()

    def test_pkce_s256(self):
        v, c = FC.pkce()
        self.assertGreaterEqual(len(v), 43)
        self.assertEqual(c, base64.urlsafe_b64encode(hashlib.sha256(v.encode()).digest()).decode().rstrip("="))


class TestSidecar(unittest.TestCase):
    def _sc(self, placement=SC.UNIT):
        k = SC.from_build_list("Korpus", "K1", _DATA["Tueren"])
        k["placement"] = placement
        return SC.build("Küche", [k])

    def test_fronts_and_parts(self):
        sc = self._sc()
        self.assertEqual((sc["source"], sc["version"]), ("schrankdesigner", 4))
        tags = [f["type_tag"] for f in sc["fronts"]]
        self.assertEqual(tags, ["front", "front"])
        door = sc["fronts"][0]
        # door 592 wide, 321.5 high, room side at y = -19, normal -y
        self.assertEqual((door["w_mm"], door["h_mm"], door["cy"], door["ny"]), (592.0, 321.5, -19.0, -1.0))
        self.assertTrue(door["part_id"].startswith("Korpus:"))
        k = sc["cabinets"][0]
        self.assertEqual(len(k["parts"]), 9)
        self.assertTrue(all(t["contour"] is None for t in k["parts"]))
        self.assertIn("Topfband Ø35", [b["designation"] for b in k["hardware"]])
        json.dumps(sc)          # JSON-safe

    def test_placement_moves_and_rotates(self):
        # cabinet 1000 to the right, rotated by 90 degrees (z axis)
        rot = [[0.0, -1.0, 0.0], [1.0, 0.0, 0.0], [0.0, 0.0, 1.0]]
        sc = self._sc(([1000.0, 0.0, 0.0], rot))
        t0 = self._sc()["fronts"][0]
        t = sc["fronts"][0]
        self.assertAlmostEqual(t["cx"], 1000.0 - t0["cy"])
        self.assertAlmostEqual(t["cy"], t0["cx"])
        self.assertEqual((t["nx"], t["ny"]), (1.0, 0.0))

    def test_cover_panel_and_strips(self):
        r = lambda o, m: {"o": o, "x": [1, 0, 0], "y": [0, 1, 0], "z": [0, 0, 1], "size": m}
        parts = [{"label": "Außenseite Links", "type": "cover_panel", "part_id": "cover_panel_left",
                  "shape": "board", "bounds": r([-19, 0, 0], [19, 560, 720])},
                 {"label": "Außenseite Rechts", "type": "cover_panel", "part_id": "cover_panel_right",
                  "shape": "board", "bounds": r([600, 0, 0], [19, 560, 720])},
                 {"label": "Passleiste Oben", "type": "filler", "part_id": "filler_top", "shape": "board", "bounds": r([0, -19, 720], [600, 19, 50])},
                 {"label": "Frontpassleiste Links", "type": "filler", "part_id": "front_filler_left", "shape": "board", "bounds": r([0, -19, 0], [50, 19, 720])},
                 {"label": "Sockelblende", "type": "plinth", "part_id": "plinth_front", "shape": "board", "bounds": r([0, -19, -100], [600, 19, 100])},
                 {"label": "Fuss", "type": "plinth", "part_id": "plinth_feet", "shape": "cylinder"}]
        f = SC.fronts("K", parts)
        self.assertEqual([x["type_tag"] for x in f],
                         ["cover_panel", "cover_panel", "filler_top", "front_filler", "plinth"])
        left, right = f[0], f[1]
        self.assertEqual((left["cx"], left["nx"], left["w_mm"]), (-19.0, -1.0, 560.0))
        self.assertEqual((right["cx"], right["nx"]), (619.0, 1.0))
        self.assertTrue(all(x["type_tag"] in SC.TAGS for x in f))


if __name__ == "__main__":
    unittest.main()
