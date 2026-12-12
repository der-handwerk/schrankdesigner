"""
planner_login.py - receives the browser sign-in on this computer
(step 5, D237): a small HTTP receiver on 127.0.0.1 only, free port, one
request on /fertig, then it is done. After "Allow" in the Furnier-Planer
the browser comes here with code and state; the state must match
(otherwise ignored). The code alone is useless to anyone: it only works
with the PKCE secret that only this FreeCAD knows.

Standard library only, runs in a background thread; the UI polls with
result() (QTimer) and never blocks.
"""

import html
import http.server
import secrets
import threading
import urllib.parse
import i18n

_tr = i18n.translator("planner_login")

PATH = "/fertig"

_SIDE = """<!doctype html><html lang="{lang}"><meta charset="utf-8"><title>SchrankDesigner</title>
<body style="font-family:sans-serif;max-width:32em;margin:4em auto;color:#333">
<h2>{title}</h2><p>{text}</p></body></html>"""


class Receiver:
    def __init__(self):
        self.state = secrets.token_urlsafe(24)
        self._result = None           # {"code": ...} or {"error": ...}
        recv = self

        class _Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                parts = urllib.parse.urlsplit(self.path)
                q = dict(urllib.parse.parse_qsl(parts.query))
                if parts.path != PATH or q.get("state") != recv.state:
                    self.send_response(404)
                    self.end_headers()
                    return
                if q.get("code"):
                    recv._result = {"code": q["code"]}
                    title, text = _tr("Done"), _tr("SchrankDesigner is signed in. You can close this window and go back to FreeCAD.")
                else:
                    recv._result = {"error": q.get("error") or "abgebrochen"}
                    title, text = _tr("Cancelled"), _tr("The sign-in was cancelled. You can close this window.")
                side = _SIDE.format(lang=i18n.language(), title=html.escape(title), text=html.escape(text)).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(side)))
                self.end_headers()
                self.wfile.write(side)
                threading.Thread(target=recv.stop, daemon=True).start()

            def log_message(self, *a):      # nothing to the console (code!)
                pass

        self._server = http.server.HTTPServer(("127.0.0.1", 0), _Handler)
        self.port = self._server.server_address[1]
        self.redirect_uri = f"http://127.0.0.1:{self.port}{PATH}"
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()

    def result(self):
        """None = nothing yet; else {"code"} or {"error"}."""
        return self._result

    def stop(self):
        try:
            self._server.shutdown()
            self._server.server_close()
        except Exception:
            pass
