"""
planner_client.py - network layer for the Furnier-Planer (step 5, user
2026-11-15, D237-D240).

  - Sign in through the browser: planner_login.py receives the code on
    127.0.0.1, token_swap() gets the token with the PKCE secret. No token
    copying.
  - Send: with a token to /api/uploads, without sign-in to
    /api/guest/uploads (a few times a day, the planner counts per
    connection and per installation).
  - Sign out: the token is deleted on the server too.

Security: the token lives in the FreeCAD user settings (user.cfg), never
in settings.json in the addon folder (that is the git repo), and is
never printed. The address is fixed (ADDRESS, user 2026-11-15: send only to
our own Furnier-Planer), not a setting.

Standard library only, no FreeCAD import at the top: testable by unittest.
"""

import base64
import hashlib
import json
import mimetypes
import os
import secrets
import socket
import ssl
import urllib.error
import urllib.parse
import urllib.request
import uuid

import settings as ES
import i18n

_tr = i18n.translator("planner_client")

_TIMEOUT = 60

# Our own Furnier-Planer, fixed (user 2026-11-15); no field for it in the UI.
# SD_PLANNER_ADDRESS (environment) points a developer's FreeCAD at a test server.
ADDRESS = os.environ.get("SD_PLANNER_ADDRESS") or "https://furnier.der-handwerk.com"
PARAM_PATH = "User parameter:BaseApp/Preferences/Mod/SchrankDesigner/FurnierPlaner"


class PlannerError(Exception):
    """Any error while talking to the Furnier-Planer, with a readable message."""


# ── Store for token / installation (FreeCAD user.cfg) ──────────────────────

class _ParamStore:
    def _p(self):
        import FreeCAD
        return FreeCAD.ParamGet(PARAM_PATH)

    def get(self, k):
        return self._p().GetString(k, "")

    def set(self, k, v):
        if v:
            self._p().SetString(k, v)
        else:
            self._p().RemString(k)


class DictStore:
    """For tests."""

    def __init__(self):
        self.d = {}

    def get(self, k):
        return self.d.get(k, "")

    def set(self, k, v):
        if v:
            self.d[k] = v
        else:
            self.d.pop(k, None)


store = _ParamStore()


def token():
    return "".join((store.get("Token") or "").split())


def signed_in_as():
    """E-mail of the signed-in account, "" = not signed in."""
    return store.get("Email") if token() else ""


def installation():
    """Random id of this FreeCAD installation (for the daily limit without an
    account). Created once, stays."""
    i = store.get("Installation")
    try:
        uuid.UUID(i)
    except (ValueError, TypeError, AttributeError):
        i = str(uuid.uuid4())
        store.set("Installation", i)
    return i


def _token_remember(t, email):
    store.set("Token", t)
    store.set("Email", email)


def token_forget():
    store.set("Token", "")
    store.set("Email", "")


# ── Address ────────────────────────────────────────────────────────────────

def basis_url():
    return ADDRESS.rstrip("/")


def _url(path):
    return basis_url() + "/" + path.lstrip("/")


# ── PKCE + sign-in address ─────────────────────────────────────────────────

def pkce():
    """(verifier, challenge) per RFC 7636, S256."""
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    return verifier, challenge


def calculator_name():
    try:
        return socket.gethostname()[:40] or _tr("Computer")
    except Exception:
        return _tr("Computer")


def login_url(redirect_uri, state, challenge):
    q = urllib.parse.urlencode({"redirect_uri": redirect_uri, "state": state,
                                "code_challenge": challenge, "code_challenge_method": "S256",
                                "rechner": calculator_name()})
    return _url("/freecad/connect") + "?" + q


# ── HTTP ───────────────────────────────────────────────────────────────────

def _multipart(fields, files):
    limit = "----SchrankDesigner" + uuid.uuid4().hex
    parts = []
    for name, value in fields.items():
        if value is None:
            continue
        parts += [b"--" + limit.encode(), ('Content-Disposition: form-data; name="%s"' % name).encode(),
                  b"", str(value).encode("utf-8")]
    for field, path in files.items():
        name = os.path.basename(path)
        with open(path, "rb") as f:
            content = f.read()
        parts += [b"--" + limit.encode(),
                  ('Content-Disposition: form-data; name="%s"; filename="%s"' % (field, name)).encode(),
                  ("Content-Type: %s" % (mimetypes.guess_type(name)[0] or "application/octet-stream")).encode(),
                  b"", content]
    parts += [b"--" + limit.encode() + b"--", b""]
    return b"\r\n".join(parts), "multipart/form-data; boundary=" + limit


def _message(raw):
    try:
        return json.loads(raw).get("message") or ""
    except (ValueError, AttributeError):
        return ""


def _request(method, path, data=None, head=None, with_token=False):
    req = urllib.request.Request(_url(path), data=data, method=method)
    req.add_header("Accept", "application/json")
    for k, v in (head or {}).items():
        req.add_header(k, v)
    if with_token:
        req.add_header("Authorization", "Bearer " + token())
    try:
        with urllib.request.urlopen(req, timeout=_TIMEOUT, context=ssl.create_default_context()) as a:
            raw = a.read()
            return json.loads(raw.decode("utf-8")) if raw else None
    except urllib.error.HTTPError as e:
        try:
            text = _message(e.read().decode("utf-8", "replace"))
        except Exception:
            text = ""
        if e.code == 401 and with_token:
            # token expired or revoked: forget it, sign in again
            token_forget()
            raise PlannerError(_tr("Your sign-in is no longer valid. Please sign in again."))
        if e.code == 413:
            raise PlannerError(_tr("The file is too large for the Furnier-Planer."))
        if e.code == 429:
            raise PlannerError(text or _tr("Too many requests. Please try again later."))
        raise PlannerError(text or _tr("The Furnier-Planer reports an error (%s).") % e.code)
    except urllib.error.URLError as e:
        raise PlannerError(_tr("The Furnier-Planer cannot be reached (%s).") % getattr(e, "reason", e))
    except socket.timeout:
        raise PlannerError(_tr("The Furnier-Planer does not answer."))
    except ValueError:
        raise PlannerError(_tr("The answer of the Furnier-Planer was not readable."))


# ── Oeffentlich ────────────────────────────────────────────────────────────

def token_swap(code, verifier, redirect_uri):
    """Code from the browser + PKCE secret -> token (remembered). -> e-mail."""
    body = json.dumps({"code": code, "code_verifier": verifier, "redirect_uri": redirect_uri}).encode()
    a = _request("POST", "/api/freecad/token", body, {"Content-Type": "application/json"}) or {}
    if not a.get("token"):
        raise PlannerError(_tr("The sign-in did not deliver access."))
    _token_remember(a["token"], a.get("email", ""))
    return a.get("email", "")


def logout():
    """Delete the token on the server (if reachable) and forget it here."""
    try:
        if token():
            _request("DELETE", "/api/freecad/token", with_token=True)
    except PlannerError:
        pass
    finally:
        token_forget()


def upload(step_path, sidecar, name):
    """Send STEP + sidecar; signed in into the account, else without one.
    -> the planner's answer ({upload_id, status, url, ...})."""
    if not os.path.isfile(step_path):
        raise PlannerError(_tr("The STEP file is missing."))
    fields = {"name": name, "sidecar": json.dumps(sidecar, ensure_ascii=False)}
    if token():
        body, typ = _multipart(fields, {"step": step_path})
        return _request("POST", "/api/uploads", body, {"Content-Type": typ}, with_token=True)
    fields["installation"] = installation()
    body, typ = _multipart(fields, {"step": step_path})
    return _request("POST", "/api/guest/uploads", body, {"Content-Type": typ})


def feedback(fields, file_path=None):
    """Feedback from the addon (plan schrankdesigner-r1.md): a problem or a
    suggestion, no account needed; lands privately on the server. fields:
    kind, title, body, steps, email, info (dict), public ("1"/"0": may
    appear on GitHub), consent_version. -> the server's answer."""
    data = dict(fields)
    data["info"] = json.dumps(data.get("info") or {}, ensure_ascii=False)
    data["installation"] = installation()
    data["consent"] = "1"
    files = {"file": file_path} if file_path and os.path.isfile(file_path) else {}
    body, typ = _multipart(data, files)
    return _request("POST", "/api/feedback", body, {"Content-Type": typ})
