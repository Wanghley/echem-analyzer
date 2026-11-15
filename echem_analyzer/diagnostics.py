"""What the app leaves behind when something goes wrong: a rotating log, a crash file, and a text to paste into a bug report.

The installed app is windowed, so it has no console: a Python exception inside a Qt slot, a Qt warning or even a hard crash would
otherwise vanish.  This module writes them to a small log in the per-user folder (next to the presets), installs an exception hook
that logs the traceback and (in the GUI) shows an error dialog, and builds the "diagnostics" text that About copies.

Nothing here can stop the app: every step that touches the disk is allowed to fail quietly.  Nothing is sent anywhere.
"""
from __future__ import annotations

import faulthandler
import logging
import sys
import threading
import time
import traceback
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Callable, Optional

from . import __version__
from .presets import default_store_path

LOG_NAME = "echem-analyzer.log"
CRASH_NAME = "crash.log"
LOGGER = "echem_analyzer"
MAX_BYTES = 512 * 1024
BACKUPS = 3
MAX_DIALOGS = 3                      # a burst of errors (a broken redraw fires on every event) shows a few dialogs, not hundreds
DIALOG_WINDOW_S = 30.0

_dir: Optional[Path] = None
_handler: Optional[RotatingFileHandler] = None
_crash_file = None
_showing = False
_shown_at: list[float] = []


def version() -> str:
    return __version__


def use_dir(folder: Optional[Path]) -> None:
    """Keep the logs in ``folder`` (tests); None goes back to the per-user folder."""
    global _dir
    _dir = Path(folder) if folder is not None else None


def log_dir() -> Path:
    return _dir if _dir is not None else default_store_path().parent / "logs"


def log_path() -> Path:
    return log_dir() / LOG_NAME


def setup() -> None:
    """Start the log file (once; a second call changes nothing) and note what is running.  Never raises."""
    global _handler
    if _handler is not None:
        return
    try:
        log_dir().mkdir(parents=True, exist_ok=True)
        handler = RotatingFileHandler(log_path(), maxBytes=MAX_BYTES, backupCount=BACKUPS, encoding="utf-8")
    except OSError:
        return                                                   # a read-only profile: the app runs, just without a log
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)-8s %(name)s: %(message)s"))
    logger = logging.getLogger(LOGGER)
    logger.setLevel(logging.INFO)
    logger.addHandler(handler)
    _handler = handler
    logger.info("Echem Analyzer %s starting: Python %s on %s", __version__, sys.version.split()[0], sys.platform)


def shutdown() -> None:
    """Close the files (and forget the hook state).  The app does not need this; tests do."""
    global _handler, _crash_file, _showing
    logger = logging.getLogger(LOGGER)
    if _handler is not None:
        logger.removeHandler(_handler)
        _handler.close()
        _handler = None
    if _crash_file is not None:
        try:
            faulthandler.disable()
            _crash_file.close()
        except (OSError, ValueError):
            pass
        _crash_file = None
    _showing = False
    _shown_at.clear()


def enable_faulthandler() -> None:
    """Send a hard crash's Python traceback to ``crash.log``.  A windowed app has no stderr, so ``faulthandler`` needs a file."""
    global _crash_file
    if _crash_file is not None:
        return
    try:
        log_dir().mkdir(parents=True, exist_ok=True)
        _crash_file = open(log_dir() / CRASH_NAME, "a", encoding="utf-8")
        faulthandler.enable(file=_crash_file, all_threads=True)
    except (OSError, ValueError, RuntimeError):
        _crash_file = None


# ----------------------------------------------------------------------------- exceptions

def _may_show_dialog() -> bool:
    now = time.monotonic()
    _shown_at[:] = [t for t in _shown_at if now - t < DIALOG_WINDOW_S]
    if _showing or len(_shown_at) >= MAX_DIALOGS:
        return False
    _shown_at.append(now)
    return True


def install_excepthook(show: Optional[Callable[[str, str], None]] = None) -> None:
    """Log every uncaught exception (main thread and worker threads) and, if ``show(summary, traceback)`` is given, tell the user.

    The dialog is shown only a few times in a burst and never from inside itself, and an error in the dialog is logged, not
    raised again.  Ctrl+C still behaves as Python does.
    """
    logger = logging.getLogger(LOGGER + ".crash")

    def hook(exc_type, exc, tb) -> None:
        global _showing
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc, tb)
            return
        text = "".join(traceback.format_exception(exc_type, exc, tb))
        logger.critical("Uncaught exception\n%s", text)
        if show is None or not _may_show_dialog():
            return
        _showing = True
        try:
            show(f"{exc_type.__name__}: {exc}", text)
        except Exception:  # noqa: BLE001 - the error dialog must never become a second problem
            logger.exception("The error dialog itself failed")
        finally:
            _showing = False

    def thread_hook(args) -> None:
        if issubclass(args.exc_type, KeyboardInterrupt):
            return
        name = args.thread.name if args.thread is not None else "?"
        logger.critical("Uncaught exception in thread %r", name, exc_info=(args.exc_type, args.exc_value, args.exc_traceback))

    sys.excepthook = hook
    threading.excepthook = thread_hook


def install_qt_handler() -> None:
    """Qt's own warnings (a style sheet that does not parse, a bad connection) go to the log instead of a console nobody sees."""
    from PySide6.QtCore import QtMsgType, qInstallMessageHandler

    logger = logging.getLogger(LOGGER + ".qt")
    levels = {QtMsgType.QtWarningMsg: logging.WARNING, QtMsgType.QtCriticalMsg: logging.ERROR, QtMsgType.QtFatalMsg: logging.CRITICAL}

    def handler(mode, _context, message) -> None:
        level = levels.get(mode)
        if level is not None:                                    # debug and info chatter is not worth keeping
            logger.log(level, "Qt: %s", message)

    qInstallMessageHandler(handler)


# ----------------------------------------------------------------------------- for a bug report

def log_tail(lines: int = 80) -> str:
    """The last ``lines`` lines of the log, or "" if there is none."""
    try:
        if _handler is not None:
            _handler.flush()
        text = log_path().read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    return "\n".join(text.splitlines()[-lines:])


def diagnostics_text(tail_lines: int = 80) -> str:
    """The version information plus the end of the log: what a bug report needs, in one paste."""
    from .gui.about_dialog import details_text            # the same rows About shows (app, install, system, libraries)

    tail = log_tail(tail_lines)
    return "\n".join([details_text(), "", f"Log folder: {log_dir()}", "", f"--- last {tail_lines} log lines ---",
                      tail if tail else "(no log file yet)"])
