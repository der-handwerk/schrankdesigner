"""
planner_send_dialog.py - window "An Furnier-Planer senden" (step 5,
user 2026-11-15, D237-D240).

Top: signed in as ... (sign out) or not signed in (sign in; sending works
anyway, without an account a few times a day). Below the cabinets to tick,
the name, what gets sent. "Senden" writes STEP + sidecar, uploads and
opens the result in the browser (without an account: the one-time link
that gives the draft to this browser).

Sign in: the browser opens, the customer clicks "Erlauben" once in the
planner, the browser comes back to FreeCAD (planner_login, 127.0.0.1);
here a QTimer polls, nothing blocks.
"""

import time

try:
    from PySide2 import QtWidgets, QtCore, QtGui
except ImportError:
    from PySide6 import QtWidgets, QtCore, QtGui

import planner_client as FC
import i18n

_tr = i18n.translator("planner_send_dialog")

WAIT_S = 300          # how long the sign-in waits for the browser

def browser_open(url):
    QtGui.QDesktopServices.openUrl(QtCore.QUrl(url))


class PlannerSendDialog(QtWidgets.QDialog):

    def __init__(self, parent=None, doc=None):
        super().__init__(parent)
        import FreeCAD
        import planner_push
        self.doc = doc or FreeCAD.ActiveDocument
        self._login = None          # (receiver, verifier, start)
        self.setWindowTitle(_tr("Send to Furnier-Planer"))
        self.resize(520, 480)
        vb = QtWidgets.QVBoxLayout(self)

        account = QtWidgets.QHBoxLayout()
        self.lbl_account = QtWidgets.QLabel("")
        self.lbl_account.setObjectName("fp_account")
        self.lbl_account.setWordWrap(True)
        account.addWidget(self.lbl_account, 1)
        self.btn_login = QtWidgets.QPushButton(_tr("Sign in"))
        self.btn_login.setObjectName("fp_login")
        self.btn_login.clicked.connect(self._login_click)
        self.btn_logout = QtWidgets.QPushButton(_tr("Sign out"))
        self.btn_logout.setObjectName("fp_logout")
        self.btn_logout.clicked.connect(self._logout_click)
        account.addWidget(self.btn_login)
        account.addWidget(self.btn_logout)
        vb.addLayout(account)

        vb.addWidget(QtWidgets.QLabel(_tr("Cabinets:")))
        self.cabinet_list = QtWidgets.QListWidget()
        self.cabinet_list.setObjectName("fp_cabinets")
        for k in planner_push.cabinets(self.doc):
            it = QtWidgets.QListWidgetItem(k.Label)
            it.setData(QtCore.Qt.UserRole, k.Name)
            it.setFlags(it.flags() | QtCore.Qt.ItemIsUserCheckable)
            it.setCheckState(QtCore.Qt.Checked)
            self.cabinet_list.addItem(it)
        vb.addWidget(self.cabinet_list, 1)

        form = QtWidgets.QFormLayout()
        self.ed_name = QtWidgets.QLineEdit(self.doc.Label if self.doc else "")
        self.ed_name.setObjectName("fp_name")
        form.addRow(_tr("Name in the Planer:"), self.ed_name)
        vb.addLayout(form)

        what = QtWidgets.QLabel(_tr(
            "Sent are the shape of the selected cabinets (STEP), their parts with dimensions, material and "
            "edges, the hardware and the cup hinges. Nothing else."
            ))
        what.setWordWrap(True)
        what.setEnabled(False)
        vb.addWidget(what)

        self.lbl_message = QtWidgets.QLabel("")
        self.lbl_message.setObjectName("fp_message")
        self.lbl_message.setWordWrap(True)
        self.lbl_message.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
        vb.addWidget(self.lbl_message)

        buttons = QtWidgets.QHBoxLayout()
        buttons.addStretch(1)
        self.btn_send = QtWidgets.QPushButton(_tr("Send"))
        self.btn_send.setObjectName("fp_send")
        self.btn_send.setDefault(True)
        self.btn_send.clicked.connect(self._send_click)
        to = QtWidgets.QPushButton(_tr("Close"))
        to.clicked.connect(self.reject)
        buttons.addWidget(self.btn_send)
        buttons.addWidget(to)
        vb.addLayout(buttons)

        self._timer = QtCore.QTimer(self)
        self._timer.setInterval(300)
        self._timer.timeout.connect(self._wait)
        self.cabinet_list.itemChanged.connect(lambda *_: self._state())
        self._state()

    # ── Display ───────────────────────────────────────────────────────────
    def _state(self):
        email = FC.signed_in_as()
        waits = self._login is not None
        if waits:
            self.lbl_account.setText(_tr("Waiting for the browser: sign in to the Furnier-Planer and click „Allow“."))
        elif email:
            self.lbl_account.setText(_tr("Signed in as {0}. What you send lands in your account.").format(email))
        else:
            self.lbl_account.setText(_tr("Not signed in. Sending works anyway, without an account a few times a day."))
        self.btn_login.setVisible(not email)
        self.btn_login.setText(_tr("Cancel") if waits else _tr("Sign in"))
        self.btn_logout.setVisible(bool(email) and not waits)
        self.btn_send.setEnabled(not waits and bool(self.selected()))

    def _message(self, text, error=False):
        self.lbl_message.setStyleSheet("color: #b00020;" if error else "color: #2e7d32;")
        self.lbl_message.setText(text)

    def selected(self):
        names = [self.cabinet_list.item(i).data(QtCore.Qt.UserRole)
                 for i in range(self.cabinet_list.count())
                 if self.cabinet_list.item(i).checkState() == QtCore.Qt.Checked]
        return [self.doc.getObject(n) for n in names if self.doc.getObject(n) is not None]

    # ── Sign in ───────────────────────────────────────────────────────────
    def _login_click(self):
        if self._login is not None:
            self._login_end()
            self._message("")
            return
        try:
            import planner_login
            verifier, challenge = FC.pkce()
            recv = planner_login.Receiver()
            url = FC.login_url(recv.redirect_uri, recv.state, challenge)
        except FC.PlannerError as e:
            self._message(str(e), True)
            return
        except OSError as e:
            self._message(_tr("The sign-in could not start: {0}").format(e), True)
            return
        self._login = (recv, verifier, time.monotonic())
        self._timer.start()
        self._state()
        browser_open(url)

    def _login_end(self):
        self._timer.stop()
        if self._login is not None:
            self._login[0].stop()
        self._login = None
        self._state()

    def _wait(self):
        recv, verifier, start = self._login
        e = recv.result()
        if e is None:
            if time.monotonic() - start > WAIT_S:
                self._login_end()
                self._message(_tr("The sign-in took too long. Please try again."), True)
            return
        redirect = recv.redirect_uri
        self._login_end()
        if "code" not in e:
            self._message(_tr("Sign-in cancelled."), True)
            return
        try:
            email = FC.token_swap(e["code"], verifier, redirect)
            self._message(_tr("Signed in as {0}.").format(email))
        except FC.PlannerError as f:
            self._message(str(f), True)
        self._state()

    def _logout_click(self):
        FC.logout()
        self._message(_tr("Signed out."))
        self._state()

    # ── Send ──────────────────────────────────────────────────────────────
    def send(self):
        """-> the planner's answer. Raises PlannerError."""
        import planner_push
        path, sidecar = planner_push.prepare(self.doc, self.selected())
        return FC.upload(path, sidecar, self.ed_name.text().strip() or self.doc.Label)

    def _send_click(self):
        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
        try:
            answer = self.send() or {}
        except FC.PlannerError as e:
            self._message(str(e), True)
            return
        except Exception as e:      # noqa: BLE001 - message instead of a crash
            self._message(_tr("Sending failed: {0}").format(e), True)
            return
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()
        self._state()
        if answer.get("status") == "error":
            self._message(_tr("The Planer could not read the file: {0}").format(answer.get("error") or ""), True)
        else:
            self._message(_tr("Sent. The Furnier-Planer opens in the browser."))
        if answer.get("url"):
            browser_open(answer["url"])

    def reject(self):
        self._login_end()
        super().reject()
