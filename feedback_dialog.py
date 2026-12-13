"""
feedback_dialog.py - "Feedback ..." in the SchrankDesigner menu (plan
schrankdesigner-r1.md, user 2026-12-11/12): a problem or a suggestion, no
account needed. Goes privately to the server; the maintainer publishes the
real ones as GitHub issues, never with the e-mail or the file.
"""

import os
import platform
import re
import shutil
import tempfile

import FreeCAD
import i18n

try:
    from PySide2 import QtCore, QtGui, QtWidgets
except ImportError:
    from PySide6 import QtCore, QtGui, QtWidgets

_tr = i18n.translator("feedback_dialog")

PRIVACY_URL = "https://der-handwerk.de/datenschutz"
_HERE = os.path.dirname(os.path.abspath(__file__))


def addon_version():
    """Version from package.xml ("" if it can't be read)."""
    try:
        with open(os.path.join(_HERE, "package.xml"), encoding="utf-8") as f:
            m = re.search(r"<version>\s*([^<\s]+)\s*</version>", f.read())
        return m.group(1) if m else ""
    except OSError:
        return ""


def technical_info():
    """What is sent along with every report (shown in the dialog)."""
    v = FreeCAD.Version()
    return {
        "addon_version": addon_version(),
        "freecad_version": ".".join(str(x) for x in v[:3]),
        "os": "%s %s" % (platform.system(), platform.release()),
        "language": i18n.language(),
        "python": platform.python_version(),
    }


def _open_file_name():
    """File name for a copy of the open document, or None without one."""
    doc = FreeCAD.ActiveDocument
    if not doc:
        return None
    path = getattr(doc, "FileName", "")
    return os.path.basename(path) if path else (doc.Label or "Unnamed") + ".FCStd"


def _copy_open_file():
    """Save a copy of the open document as it is now (saved or not) into a temp folder."""
    doc = FreeCAD.ActiveDocument
    folder = tempfile.mkdtemp(prefix="sd_feedback_")
    path = os.path.join(folder, _open_file_name())
    doc.saveCopy(path)
    return path


class FeedbackDialog(QtWidgets.QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(_tr("Feedback"))
        self.setMinimumWidth(520)
        self._info = technical_info()
        lay = QtWidgets.QVBoxLayout(self)

        # problem or suggestion: chosen once at the top
        kinds = QtWidgets.QHBoxLayout()
        self._problem = QtWidgets.QRadioButton(_tr("Report a problem"))
        self._suggestion = QtWidgets.QRadioButton(_tr("Suggest an idea"))
        self._problem.setChecked(True)
        kinds.addWidget(self._problem)
        kinds.addWidget(self._suggestion)
        kinds.addStretch(1)
        lay.addLayout(kinds)

        form = QtWidgets.QFormLayout()
        self._title = QtWidgets.QLineEdit()
        self._title.setMaxLength(150)
        form.addRow(_tr("Title"), self._title)
        self._body = QtWidgets.QPlainTextEdit()
        self._body.setMinimumHeight(110)
        self._body_label = QtWidgets.QLabel()
        form.addRow(self._body_label, self._body)
        self._steps = QtWidgets.QPlainTextEdit()
        self._steps.setMinimumHeight(70)
        self._steps.setPlaceholderText(_tr("1. New cabinet\n2. ..."))
        self._steps_label = QtWidgets.QLabel(_tr("Steps to see it (optional)"))
        form.addRow(self._steps_label, self._steps)
        self._email = QtWidgets.QLineEdit()
        self._email.setPlaceholderText(_tr("only if you want an answer"))
        try:
            import planner_client
            self._email.setText(planner_client.signed_in_as() or "")
        except Exception:
            pass
        form.addRow(_tr("E-mail (optional)"), self._email)
        lay.addLayout(form)

        name = _open_file_name()
        self._attach = QtWidgets.QCheckBox()
        if name:
            self._attach.setText(_tr("Attach the open file ({0}). It stays private.").format(name))
        else:
            self._attach.setText(_tr("Attach the open file (no file open)."))
            self._attach.setEnabled(False)
        lay.addWidget(self._attach)
        # the file may hold customers' names (user 2026-12-13, privacy page)
        self._attach_hint = QtWidgets.QLabel(_tr(
            "Please remove customer names, addresses and other personal data "
            "from the file first, also in cabinet names."))
        self._attach_hint.setWordWrap(True)
        self._attach_hint.setContentsMargins(24, 0, 0, 0)
        lay.addWidget(self._attach_hint)

        sent = QtWidgets.QLabel(_tr("Sent along: SchrankDesigner {0}, FreeCAD {1}, {2}.").format(
            self._info["addon_version"] or "?", self._info["freecad_version"], self._info["os"]))
        sent.setWordWrap(True)
        pal = sent.palette()
        pal.setColor(QtGui.QPalette.WindowText, pal.color(QtGui.QPalette.Disabled, QtGui.QPalette.WindowText))
        sent.setPalette(pal)
        lay.addWidget(sent)

        self._consent = QtWidgets.QCheckBox()
        consent_text = QtWidgets.QLabel(_tr(
            'I agree that my feedback is stored to handle it. E-mail and file stay private. '
            '<a href="{0}">Privacy policy</a>').format(PRIVACY_URL))
        consent_text.setOpenExternalLinks(True)
        consent_text.setWordWrap(True)
        row = QtWidgets.QHBoxLayout()
        row.addWidget(self._consent, 0, QtCore.Qt.AlignTop)
        row.addWidget(consent_text, 1)
        lay.addLayout(row)

        buttons = QtWidgets.QDialogButtonBox()
        self._send = buttons.addButton(_tr("Send"), QtWidgets.QDialogButtonBox.AcceptRole)
        buttons.addButton(QtWidgets.QDialogButtonBox.Cancel)
        buttons.accepted.connect(self._do_send)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)

        for w in (self._problem, self._suggestion):
            w.toggled.connect(self._kind_changed)
        self._title.textChanged.connect(self._ready)
        self._body.textChanged.connect(self._ready)
        self._consent.toggled.connect(self._ready)
        self._kind_changed()

    def kind(self):
        return "problem" if self._problem.isChecked() else "suggestion"

    def _kind_changed(self, *_):
        problem = self.kind() == "problem"
        self._body_label.setText(_tr("What happened?") if problem else _tr("What would help you?"))
        for w in (self._steps, self._steps_label, self._attach, self._attach_hint):
            w.setVisible(problem)
        self._ready()

    def _ready(self, *_):
        self._send.setEnabled(bool(self._title.text().strip() and self._body.toPlainText().strip()
                                   and self._consent.isChecked()))

    def fields(self):
        problem = self.kind() == "problem"
        return {
            "kind": self.kind(),
            "title": self._title.text().strip(),
            "body": self._body.toPlainText().strip(),
            "steps": self._steps.toPlainText().strip() if problem else None,
            "email": self._email.text().strip() or None,
            "info": self._info,
        }

    def _do_send(self):
        import planner_client
        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
        path = None
        try:
            if self.kind() == "problem" and self._attach.isChecked():
                path = _copy_open_file()
            answer = planner_client.feedback(self.fields(), path) or {}
        except Exception as e:
            QtWidgets.QApplication.restoreOverrideCursor()
            QtWidgets.QMessageBox.warning(self, _tr("Feedback"),
                                          _tr("Sending did not work: {0}").format(str(e)))
            return
        finally:
            if path:
                shutil.rmtree(os.path.dirname(path), ignore_errors=True)
        QtWidgets.QApplication.restoreOverrideCursor()
        QtWidgets.QMessageBox.information(self, _tr("Feedback"),
                                          answer.get("message") or _tr("Thank you! Your feedback has arrived."))
        self.accept()
