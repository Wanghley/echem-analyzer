import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")   # no display needed for GUI tests

import pytest

from echem_analyzer.headless import use_system_fonts

use_system_fonts()

PROJECT = Path(__file__).resolve().parents[1]
DATA_DIR = (
    PROJECT.parents[1] / "Fabrication & Profilometry" / "2026-11-02 LPA GY CSF data"
)


@pytest.fixture(scope="session")
def data_dir(tmp_path_factory) -> Path:
    """A folder with the four measurement files the data-driven tests read.

    On the developer's machine that is the real folder; everywhere else (CI, a fresh clone) a synthetic stand-in with the same names,
    run titles, point counts and structure (see ``fake_lab``), so these tests never silently skip.  Set ``ECHEM_FAKE_LAB=1`` to use the
    stand-in even when the real folder exists.
    """
    if DATA_DIR.is_dir() and not os.environ.get("ECHEM_FAKE_LAB"):
        return DATA_DIR
    from fake_lab import write_fake_lab
    return write_fake_lab(tmp_path_factory.mktemp("lab") / "2026-11-02 stand-in data")


import shutil  # noqa: E402

from PySide6.QtWidgets import QApplication  # noqa: E402

from helpers import FILES  # noqa: E402


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


def _copy_of(source: Path, tmp_path: Path) -> Path:
    d = tmp_path / "data"
    d.mkdir()
    for n in FILES:
        shutil.copy(source / n, d / n)
    return d


@pytest.fixture()
def workdir(tmp_path, data_dir) -> Path:
    """Temporary copies of the four data files (real or stand-in), so GUI tests never touch the original folder."""
    return _copy_of(data_dir, tmp_path)


@pytest.fixture(scope="session")
def real_data_dir() -> Path:
    """The real measurement folder, for the few tests that pin values read off the real instrument output (hand-inspected peak
    heights, a sensitivity worked out by hand).  They are skipped, loudly, where the folder is not available."""
    if not DATA_DIR.is_dir():
        pytest.skip(f"needs the real measurement folder (values pinned to real instrument output): {DATA_DIR}")
    return DATA_DIR


@pytest.fixture()
def real_workdir(tmp_path, real_data_dir) -> Path:
    """Temporary copies of the four real data files."""
    return _copy_of(real_data_dir, tmp_path)


import sys  # noqa: E402
import traceback  # noqa: E402


@pytest.fixture(autouse=True)
def fail_on_exceptions_in_qt_slots():
    """PySide6 reports an exception raised inside a slot via ``sys.excepthook`` and then carries on, so a
    broken redraw would leave the test green. Collect them and fail the test instead."""
    caught: list[str] = []
    previous = sys.excepthook

    def hook(exc_type, exc, tb):
        caught.append("".join(traceback.format_exception(exc_type, exc, tb)))

    sys.excepthook = hook
    yield
    sys.excepthook = previous
    if caught:
        pytest.fail("exception(s) raised inside a Qt slot:\n" + "\n---\n".join(caught[:3]))


import gc  # noqa: E402


@pytest.fixture(autouse=True)
def isolated_preferences(tmp_path_factory):
    """Preferences live in a temp file for every test and start from the defaults, so a test can neither read nor
    change the developer's real settings, and a plot-style test cannot leak into the next test."""
    from echem_analyzer import report
    from echem_analyzer.prefs import prefs
    prefs.use_path(tmp_path_factory.mktemp("prefs") / "preferences.json")
    report.clear_figure_cache()
    yield
    changed = not prefs.is_default()
    prefs.use_path(tmp_path_factory.mktemp("prefs") / "preferences.json")
    if changed:                                    # a plot-style test must not leave its rcParams / palette behind
        from echem_analyzer import theme
        theme.refresh_plots()


@pytest.fixture(autouse=True)
def delete_windows_after_each_test():
    """Windows left alive by a test keep listening to the global theme / session signals, so every later test would
    redraw them too (cost grows with the number of tests). Delete them without triggering the unsaved-changes prompt."""
    yield
    app = QApplication.instance()
    if app is None:
        return
    from PySide6.QtCore import QEvent
    for w in app.topLevelWidgets():
        w.deleteLater()
    app.sendPostedEvents(None, QEvent.DeferredDelete)
    gc.collect()
