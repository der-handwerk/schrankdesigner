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
import zipfile

import FreeCAD
import i18n

try:
    from PySide2 import QtCore, QtGui, QtWidgets
except ImportError:
    from PySide6 import QtCore, QtGui, QtWidgets

_tr = i18n.translator("feedback_dialog")

PRIVACY_URL = "https://der-handwerk.de/datenschutz"
# Version of the consent texts below; stored with each report as proof of
# what the person agreed to (privacy text, user 2026-12-13). Change it when
# a consent text changes.
CONSENT_VERSION = "2026-12-13"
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


# document properties that may name a person or a firm (File > Document
# information); cleared in the copy, the open document stays as it is
_PERSONAL_PROPS = ("Comment", "Company", "CreatedBy", "LastModifiedBy")
# the copy is sent under this name, its document label too: a file name like
# "Kitchen_Miller" names the customer
SENT_NAME = "feedback"


def strip_file_details(path):
    """Clear author, company, comment and the Meta map of the document in a
    saved .FCStd and set its label to SENT_NAME (only the document's own
    properties, not the objects')."""
    with zipfile.ZipFile(path) as z:
        items = [(i, z.read(i.filename)) for i in z.infolist()]
    out = []
    for info, data in items:
        if info.filename == "Document.xml":
            xml = data.decode("utf-8")
            cut = xml.find("<Objects")
            head, rest = (xml[:cut], xml[cut:]) if cut >= 0 else (xml, "")
            for name in _PERSONAL_PROPS:
                head = re.sub(r'(<Property name="%s" type="App::PropertyString"[^>]*>\s*<String value=")[^"]*(")' % name,
                              r"\1\2", head, count=1)
            head = re.sub(r'(<Property name="Label" type="App::PropertyString"[^>]*>\s*<String value=")[^"]*(")',
                          r"\g<1>%s\2" % SENT_NAME, head, count=1)
            head = re.sub(r'(<Property name="Meta" type="App::PropertyMap"[^>]*>\s*<Map count=")\d+(">).*?(</Map>)',
                          r"\g<1>0\2\n\3", head, count=1, flags=re.S)
            data = (head + rest).encode("utf-8")
        out.append((info, data))
    with zipfile.ZipFile(path, "w") as z:
        for info, data in out:
            z.writestr(info, data)


def _copy_open_file():
    """Save a copy of the open document as it is now (saved or not) into a
    temp folder, without author and company."""
    doc = FreeCAD.ActiveDocument
    folder = tempfile.mkdtemp(prefix="sd_feedback_")
    path = os.path.join(folder, SENT_NAME + ".FCStd")
    doc.saveCopy(path)
    strip_file_details(path)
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
        # slim window (user 2026-12-25): the hint is the placeholder, details in (i)
        self._body.setPlaceholderText(_tr("No names, addresses or customer data."))
        self._steps = QtWidgets.QPlainTextEdit()
        self._steps.setMinimumHeight(70)
        self._steps.setPlaceholderText(_tr("1. New cabinet\n2. ..."))
        self._steps_label = QtWidgets.QLabel(_tr("Steps to see it (optional)"))
        form.addRow(self._steps_label, self._steps)
        self._email = QtWidgets.QLineEdit()
        self._email.setPlaceholderText(_tr("only for answers to your report, never published"))
        try:
            import planner_client
            self._email.setText(planner_client.signed_in_as() or "")
        except Exception:
            pass
        form.addRow(_tr("E-mail (optional)"), self._email)
        lay.addLayout(form)

        # the last crash (crash_log.py): ticked, its text behind "Show" (2026-12-25)
        self._crash = self._crash_text = None
        try:
            import crash_log
            self._crash_report = crash_log.last_report()
        except Exception:       # noqa: BLE001 - the window opens anyway
            self._crash_report = None
        self._crash_row = None
        if self._crash_report:
            _path, text, when = self._crash_report
            self._crash = QtWidgets.QCheckBox(
                _tr("Attach the crash report from {0}.").format(when.strftime("%d.%m.%Y, %H:%M")))
            self._crash.setChecked(True)
            show = QtWidgets.QPushButton(_tr("Show"))
            show.setFlat(True)
            show.setCheckable(True)
            show.setCursor(QtCore.Qt.PointingHandCursor)
            self._crash_row = self._row(lay, self._crash, _tr(
                "It shows where FreeCAD stopped. Your home folder and login name are hidden. "
                "The crash report is never published."), show)
            self._crash_text = QtWidgets.QPlainTextEdit(text)
            self._crash_text.setReadOnly(True)
            # about 8 lines, long lines wrapped (user 2026-12-25: too small)
            self._crash_text.setMinimumHeight(self._crash_text.fontMetrics().lineSpacing() * 8 + 12)
            self._crash_text.setLineWrapMode(QtWidgets.QPlainTextEdit.WidgetWidth)
            self._crash_text.setVisible(False)
            lay.addWidget(self._crash_text)
            show.toggled.connect(lambda on: self._crash_text.setVisible(on and self.kind() == "problem"))
            self._crash_show = show

        name = _open_file_name()
        self._attach = QtWidgets.QCheckBox()
        if name:
            self._attach.setText(_tr("Attach the open file ({0}).").format(name))
        else:
            self._attach.setText(_tr("Attach the open file (no file open)."))
            self._attach.setEnabled(False)
        # the file may hold customers' names (user 2026-12-13, privacy page)
        self._attach_row = self._row(lay, self._attach, _tr(
            "The file is only used to find the error and is never published. "
            "Please remove customer names and other personal data first, also in cabinet names. "
            "File name, author and company are removed when sending."))

        try:
            import planner_client
            self._installation = planner_client.installation()
        except Exception:
            self._installation = ""
        self._row(lay, QtWidgets.QLabel(_tr("Technical details are sent along.")), _tr(
            "Sent along: SchrankDesigner {0}, FreeCAD {1}, Python {2}, {3}, language {4}, "
            "installation id {5}.").format(
            self._info["addon_version"] or "?", self._info["freecad_version"], self._info["python"],
            self._info["os"], self._info["language"], self._installation or "?"))

        # two separate consents, neither ticked in advance (privacy text 2026-12-13):
        # 1 handling the report (needed to send), 2 publishing it on GitHub (optional)
        self._consent = self._consent_row(lay, _tr(
            'I agree that my details are processed to handle my report. '
            'Details: <a href="{0}">privacy policy</a>. I can withdraw this at any time.').format(PRIVACY_URL))
        self._public = self._consent_row(lay, _tr(
            "My report (title, description, steps, technical details) may appear publicly on GitHub. "
            "E-mail, file and IP address stay private."),
            tip=_tr("Public reports cannot be fully removed again."))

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

    @staticmethod
    def _hint(text):
        """A small grey note under a field."""
        label = QtWidgets.QLabel(text)
        label.setWordWrap(True)
        pal = label.palette()
        pal.setColor(QtGui.QPalette.WindowText, pal.color(QtGui.QPalette.Disabled, QtGui.QPalette.WindowText))
        label.setPalette(pal)
        return label

    @staticmethod
    def _info_icon(tip):
        """A small drawn (i) with the hint as its tooltip (like the editor's)."""
        size = 14
        icon = QtWidgets.QLabel()
        pm = QtGui.QPixmap(size, size)
        pm.fill(QtCore.Qt.transparent)
        p = QtGui.QPainter(pm)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        color = icon.palette().color(QtGui.QPalette.WindowText)
        p.setPen(QtGui.QPen(color, 1.2))
        p.drawEllipse(QtCore.QRectF(1, 1, size - 2, size - 2))
        p.setBrush(color)
        p.drawEllipse(QtCore.QRectF(size / 2 - 1, 3.2, 2, 2))
        p.drawRect(QtCore.QRectF(size / 2 - 0.8, 6, 1.6, 5))
        p.end()
        icon.setPixmap(pm)
        icon.setToolTip(tip)
        return icon

    def _row(self, lay, widget, tip, extra=None):
        """widget (i) [extra] in one line; the hint also as the widget's tooltip.
        Returns the row (to hide it as a whole)."""
        row = QtWidgets.QWidget()
        h = QtWidgets.QHBoxLayout(row)
        h.setContentsMargins(0, 0, 0, 0)
        h.addWidget(widget)
        widget.setToolTip(tip)
        h.addWidget(self._info_icon(tip))
        if extra is not None:
            h.addWidget(extra)
        h.addStretch(1)
        lay.addWidget(row)
        return row

    def _consent_row(self, lay, text, tip=None):
        """A checkbox with a wrapping text (and a working link) next to it."""
        box = QtWidgets.QCheckBox()
        label = QtWidgets.QLabel(text)
        label.setOpenExternalLinks(True)
        label.setWordWrap(True)
        row = QtWidgets.QHBoxLayout()
        row.addWidget(box, 0, QtCore.Qt.AlignTop)
        row.addWidget(label, 1)
        if tip:
            label.setToolTip(tip)
            row.addWidget(self._info_icon(tip), 0, QtCore.Qt.AlignTop)
        lay.addLayout(row)
        return box

    def kind(self):
        return "problem" if self._problem.isChecked() else "suggestion"

    def _kind_changed(self, *_):
        problem = self.kind() == "problem"
        self._body_label.setText(_tr("What happened?") if problem else _tr("What would help you?"))
        for w in (self._steps, self._steps_label, self._attach_row, self._crash_row):
            if w is not None:
                w.setVisible(problem)
        if self._crash_text is not None:
            self._crash_text.setVisible(problem and self._crash_show.isChecked())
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
            "info": self._info_sent(),
            "public": "1" if self._public.isChecked() else "0",
            "consent_version": CONSENT_VERSION,
        }

    def _crash_sent(self):
        """Is the crash report part of this report?"""
        return bool(self._crash is not None and self._crash.isChecked() and self.kind() == "problem")

    def _info_sent(self):
        """The technical details, with the crash report when ticked (the server
        never publishes it: only versions, system and language go to GitHub)."""
        info = dict(self._info)
        if self._crash_sent():
            info["crash_report"] = self._crash_report[1]
        return info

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
        if self._crash_sent():
            import crash_log
            crash_log.mark_sent(self._crash_report[0])
        QtWidgets.QMessageBox.information(self, _tr("Feedback"),
                                          answer.get("message") or _tr("Thank you! Your feedback has arrived."))
        self.accept()
