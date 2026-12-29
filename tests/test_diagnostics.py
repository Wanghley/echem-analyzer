"""A failure in the windowed app leaves a trace: a log file, a crash file, an error dialog and a one-click "copy diagnostics"."""
import faulthandler
import logging
import sys
import threading
from logging.handlers import RotatingFileHandler
from pathlib import Path

import pytest
from PySide6.QtCore import qInstallMessageHandler, qWarning
from PySide6.QtGui import QGuiApplication

from echem_analyzer import diagnostics


@pytest.fixture()
def logs(tmp_path):
    """Logging pointed at a temporary folder and put back afterwards, so no test writes into the real user folder."""
    folder = tmp_path / "logs"
    diagnostics.use_dir(folder)
    previous_hook, previous_thread_hook = sys.excepthook, threading.excepthook
    was_enabled = faulthandler.is_enabled()
    yield folder
    diagnostics.shutdown()
    sys.excepthook, threading.excepthook = previous_hook, previous_thread_hook
    qInstallMessageHandler(None)
    faulthandler.disable()
    if was_enabled:
        faulthandler.enable()
    diagnostics.use_dir(None)


def log_text(folder: Path) -> str:
    return (folder / diagnostics.LOG_NAME).read_text(encoding="utf-8")


def raise_and_report():
    try:
        1 / 0
    except ZeroDivisionError:
        sys.excepthook(*sys.exc_info())


# ===================================================================== the log file

def test_the_log_is_a_small_rotating_file_in_the_chosen_folder(logs):
    diagnostics.setup()
    logging.getLogger("echem_analyzer.test").warning("something odd: %s", 42)
    handlers = [h for h in logging.getLogger("echem_analyzer").handlers if isinstance(h, RotatingFileHandler)]
    assert len(handlers) == 1 and handlers[0].maxBytes <= 1_000_000 and handlers[0].backupCount >= 2
    text = log_text(logs)
    assert "something odd: 42" in text and "WARNING" in text and "echem_analyzer.test" in text
    assert "Echem Analyzer" in text and diagnostics.version() in text                      # the first lines say what is running


def test_setting_up_twice_does_not_duplicate_lines(logs):
    diagnostics.setup()
    diagnostics.setup()
    logging.getLogger("echem_analyzer.test").error("once")
    assert log_text(logs).count("once") == 1


def test_an_unwritable_folder_never_stops_the_app(tmp_path):
    blocker = tmp_path / "file"
    blocker.write_text("not a folder")
    diagnostics.use_dir(blocker / "logs")                                                   # a folder cannot be made under a file
    try:
        diagnostics.setup()
        logging.getLogger("echem_analyzer.test").error("still fine")
        assert diagnostics.diagnostics_text().startswith("Echem Analyzer")                  # and the report still works, without a log
    finally:
        diagnostics.shutdown()
        diagnostics.use_dir(None)


# ===================================================================== uncaught exceptions

def test_an_uncaught_exception_is_logged_with_its_traceback_and_shown_once(logs):
    shown = []
    diagnostics.setup()
    diagnostics.install_excepthook(lambda summary, trace: shown.append((summary, trace)))
    raise_and_report()
    text = log_text(logs)
    assert "Uncaught exception" in text and "ZeroDivisionError" in text and "raise_and_report" in text
    assert len(shown) == 1 and "ZeroDivisionError" in shown[0][0] and "Traceback" in shown[0][1]


def test_an_error_inside_the_error_dialog_does_not_loop(logs):
    diagnostics.setup()
    calls = []

    def dialog(summary, trace):
        calls.append(1)
        raise_and_report()                                                                   # something fails while the dialog is up
        raise RuntimeError("the dialog itself broke")

    diagnostics.install_excepthook(dialog)
    raise_and_report()
    assert len(calls) == 1                                                                   # no second dialog on top of the first
    assert log_text(logs).count("ZeroDivisionError") >= 2 and "the dialog itself broke" in log_text(logs)


def test_a_burst_of_errors_shows_a_few_dialogs_and_logs_them_all(logs):
    diagnostics.setup()
    shown = []
    diagnostics.install_excepthook(lambda s, t: shown.append(1))
    for _ in range(12):
        raise_and_report()
    assert 1 <= len(shown) <= 3 and log_text(logs).count("Uncaught exception") == 12


def test_ctrl_c_is_left_to_python(logs):
    diagnostics.setup()
    seen = []
    diagnostics.install_excepthook(lambda s, t: seen.append(1))
    try:
        raise KeyboardInterrupt
    except KeyboardInterrupt:
        sys.excepthook(*sys.exc_info())
    assert seen == [] and "KeyboardInterrupt" not in log_text(logs)


def test_an_exception_in_another_thread_is_logged_too(logs):
    diagnostics.setup()
    diagnostics.install_excepthook(None)
    t = threading.Thread(target=lambda: (_ for _ in ()).throw(ValueError("worker failed")), name="worker")
    t.start()
    t.join()
    assert "worker failed" in log_text(logs) and "worker" in log_text(logs)


# ===================================================================== Qt and fatal errors

def test_qt_warnings_end_up_in_the_log(logs, qapp):
    diagnostics.setup()
    diagnostics.install_qt_handler()
    qWarning("Could not parse stylesheet of object QPushButton")
    assert "Could not parse stylesheet" in log_text(logs) and "Qt" in log_text(logs)


def test_a_fatal_error_has_somewhere_to_write_even_without_a_console(logs):
    diagnostics.setup()
    diagnostics.enable_faulthandler()
    assert faulthandler.is_enabled() and (logs / diagnostics.CRASH_NAME).exists()


# ===================================================================== diagnostics for a bug report

def test_the_diagnostics_say_what_is_running_and_end_with_the_last_log_lines(logs):
    diagnostics.setup()
    for k in range(200):
        logging.getLogger("echem_analyzer.test").info("line %d", k)
    text = diagnostics.diagnostics_text(tail_lines=20)
    assert text.startswith("Echem Analyzer") and "Python" in text and "Qt" in text and diagnostics.version() in text
    assert "line 199" in text and "line 100" not in text and str(logs) in text
    assert len([ln for ln in text.splitlines() if "echem_analyzer.test" in ln]) <= 20


def test_diagnostics_without_a_log_still_work(logs):
    text = diagnostics.diagnostics_text()
    assert "Echem Analyzer" in text and "no log" in text.lower()


# ===================================================================== in the windows

def test_about_copies_the_diagnostics_and_opens_the_log_folder(qapp, logs, monkeypatch):
    from PySide6.QtGui import QDesktopServices
    from echem_analyzer.gui.about_dialog import AboutDialog
    diagnostics.setup()
    logging.getLogger("echem_analyzer.test").error("visible in the report")
    dlg = AboutDialog()
    dlg.copy_diagnostics()
    assert "visible in the report" in QGuiApplication.clipboard().text()
    opened = []
    monkeypatch.setattr(QDesktopServices, "openUrl", staticmethod(lambda url: opened.append(url.toLocalFile()) or True))
    dlg.open_log_folder()
    assert [Path(o) for o in opened] == [Path(logs)]


def test_the_error_dialog_shows_the_error_and_copies_the_diagnostics_without_closing(qapp, logs):
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QAbstractButton, QApplication, QDialog, QLabel, QPlainTextEdit
    from echem_analyzer.gui.crash_dialog import show_error
    diagnostics.setup()
    logging.getLogger("echem_analyzer.test").error("context for the report")
    seen = {}

    def inspect():
        box = QApplication.activeModalWidget()
        assert isinstance(box, QDialog)
        seen["summary"] = box.findChild(QLabel, "CrashSummary").text()
        seen["trace"] = box.findChild(QPlainTextEdit).toPlainText()
        buttons = {b.text().replace("&", ""): b for b in box.findChildren(QAbstractButton)}
        buttons["Copy diagnostics"].click()
        seen["open_after_copy"] = box.isVisible()                                            # copying is not an answer: the dialog stays
        buttons["Close"].click()

    timer = QTimer()
    timer.setSingleShot(True)
    timer.timeout.connect(inspect)
    timer.start(50)
    show_error("ZeroDivisionError: division by zero", "Traceback (most recent call last):\n  boom")
    assert "ZeroDivisionError" in seen["summary"] and "boom" in seen["trace"] and seen["open_after_copy"]
    clip = QGuiApplication.clipboard().text()
    assert "context for the report" in clip and "ZeroDivisionError" in clip and "boom" in clip
