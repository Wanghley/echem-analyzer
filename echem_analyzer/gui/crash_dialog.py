"""The dialog shown when the app hits an unexpected error: what happened, and a one-click "copy diagnostics" for a bug report."""
from __future__ import annotations

from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QGuiApplication
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QPlainTextEdit, QPushButton, QVBoxLayout

from .. import diagnostics


class CrashDialog(QDialog):
    def __init__(self, summary: str, trace: str, parent=None):
        super().__init__(parent)
        self.setObjectName("CrashDialog")
        self.setWindowTitle("Something went wrong")
        self.setMinimumWidth(560)
        lay = QVBoxLayout(self)
        lay.setSpacing(10)
        title = QLabel("Echem Analyzer hit an unexpected problem")
        title.setObjectName("CardTitle")
        lay.addWidget(title)
        self.summary = QLabel(summary)
        self.summary.setObjectName("CrashSummary")
        self.summary.setWordWrap(True)
        self.summary.setTextInteractionFlags(Qt.TextSelectableByMouse)
        lay.addWidget(self.summary)
        note = QLabel("You can usually carry on, but save your project now to be safe. If it keeps happening, copy the diagnostics "
                      "and send them with a description of what you were doing. Nothing is sent anywhere by the app.")
        note.setWordWrap(True)
        lay.addWidget(note)
        self.details = QPlainTextEdit(trace)
        self.details.setReadOnly(True)
        self.details.setMinimumHeight(150)
        lay.addWidget(self.details, 1)
        row = QHBoxLayout()
        self.copy_btn = QPushButton("Copy diagnostics")
        self.copy_btn.setToolTip("Copy the version information, this error and the end of the log to the clipboard")
        self.copy_btn.clicked.connect(self._copy)
        self.log_btn = QPushButton("Open log folder")
        self.log_btn.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(diagnostics.log_dir()))))
        self.close_btn = QPushButton("Close")
        self.close_btn.setDefault(True)
        self.close_btn.clicked.connect(self.accept)
        row.addWidget(self.copy_btn)
        row.addWidget(self.log_btn)
        row.addStretch(1)
        row.addWidget(self.close_btn)
        lay.addLayout(row)
        self._timer = QTimer(self)                        # a child of the dialog: it can never fire after the dialog is gone
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(lambda: self.copy_btn.setText("Copy diagnostics"))
        self._summary, self._trace = summary, trace

    def _copy(self) -> None:
        QGuiApplication.clipboard().setText(diagnostics.diagnostics_text() + f"\n\n--- this error ---\n{self._summary}\n{self._trace}")
        self.copy_btn.setText("Copied")
        self._timer.start(1800)


def show_error(summary: str, trace: str) -> None:
    """The ``show`` callback of :func:`diagnostics.install_excepthook`."""
    CrashDialog(summary, trace).exec()
