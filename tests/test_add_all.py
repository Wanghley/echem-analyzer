"""'Add all of this technique' runs the analysis with the settings on screen, not each run's untouched defaults."""
import math

import pytest

from echem_analyzer import analyzers
from helpers import make_window
from test_gui_platform import dpv_curves, lab  # noqa: F401  (the lab fixture builds a folder of synthetic measurements)

PEAK = analyzers.ANALYZERS["peak"]


def heights(win):
    return {r.source_uid: r.value for r in win.session.responses if r.quantity == "Peak height"}


def expected(win, **settings):
    return {c.uid: PEAK.run(c, {**PEAK.defaults(), **settings}).responses[0].value for c in dpv_curves(win)}


def open_ten_micromolar(win):
    first = next(c for c in dpv_curves(win) if "10 µM" in c.meta["run_title"])
    win.open_in_analysis(first.uid)
    return first


def test_add_all_uses_the_settings_that_were_tuned_on_the_open_measurement(qapp, lab, tmp_path):
    win = make_window(tmp_path / "w")
    win.show()
    win.load_paths([lab])
    at = win.analysis_tab
    open_ten_micromolar(win)
    at._widgets["baseline"].setCurrentIndex(at._widgets["baseline"].findData("none"))      # raw current: a different height on a sloping baseline
    default, tuned = expected(win), expected(win, baseline="none")
    assert any(not math.isclose(default[u], tuned[u], rel_tol=1e-3) for u in default)      # the setting matters for these traces

    assert at.send_all() == 14
    got = heights(win)
    assert got.keys() == tuned.keys()
    for uid, value in tuned.items():
        assert got[uid] == pytest.approx(value), uid                                       # every run, including the ones never opened
        assert win.session.get_params("peak", uid)["baseline"] == "none"                   # remembered, so the report re-runs the same analysis


def test_a_run_with_its_own_settings_asks_before_they_are_replaced(qapp, lab, tmp_path, monkeypatch):
    win = make_window(tmp_path / "w")
    win.show()
    win.load_paths([lab])
    at = win.analysis_tab
    shown = open_ten_micromolar(win)
    other = next(c for c in dpv_curves(win) if c.uid != shown.uid and "2 µM" in c.meta["run_title"])
    own = {**PEAK.defaults(), "baseline": "poly"}
    win.session.set_params("peak", other.uid, own)                                         # tuned separately by hand
    at._widgets["baseline"].setCurrentIndex(at._widgets["baseline"].findData("none"))

    asked = []
    monkeypatch.setattr(type(at), "_ask_settings", lambda self, n_own, n_all: asked.append((n_own, n_all)) or "shown")
    at.send_all()
    assert asked == [(1, 7)]                                                               # one run has settings of its own, of seven
    assert heights(win)[other.uid] == pytest.approx(expected(win, baseline="none")[other.uid])
    assert win.session.get_params("peak", other.uid)["baseline"] == "none"


def test_keeping_each_runs_own_settings_is_still_possible(qapp, lab, tmp_path, monkeypatch):
    win = make_window(tmp_path / "w")
    win.show()
    win.load_paths([lab])
    at = win.analysis_tab
    shown = open_ten_micromolar(win)
    other = next(c for c in dpv_curves(win) if c.uid != shown.uid and "2 µM" in c.meta["run_title"])
    win.session.set_params("peak", other.uid, {**PEAK.defaults(), "baseline": "poly"})
    at._widgets["baseline"].setCurrentIndex(at._widgets["baseline"].findData("none"))
    monkeypatch.setattr(type(at), "_ask_settings", lambda self, n_own, n_all: "own")
    at.send_all()
    assert heights(win)[other.uid] == pytest.approx(expected(win, baseline="poly")[other.uid])    # kept its own
    assert win.session.get_params("peak", other.uid)["baseline"] == "poly"
    assert heights(win)[shown.uid] == pytest.approx(expected(win, baseline="none")[shown.uid])      # the open one uses what is on screen


def test_cancelling_adds_nothing(qapp, lab, tmp_path, monkeypatch):
    win = make_window(tmp_path / "w")
    win.show()
    win.load_paths([lab])
    at = win.analysis_tab
    shown = open_ten_micromolar(win)
    other = next(c for c in dpv_curves(win) if c.uid != shown.uid and "2 µM" in c.meta["run_title"])
    win.session.set_params("peak", other.uid, {**PEAK.defaults(), "baseline": "poly"})
    at._widgets["baseline"].setCurrentIndex(at._widgets["baseline"].findData("none"))
    monkeypatch.setattr(type(at), "_ask_settings", lambda self, n_own, n_all: "cancel")
    assert at.send_all() == 0 and not win.session.responses
    assert win.session.get_params("peak", other.uid)["baseline"] == "poly"


def test_no_question_is_asked_when_no_run_has_settings_of_its_own(qapp, lab, tmp_path, monkeypatch):
    win = make_window(tmp_path / "w")
    win.show()
    win.load_paths([lab])
    at = win.analysis_tab
    open_ten_micromolar(win)
    monkeypatch.setattr(type(at), "_ask_settings", lambda *a: pytest.fail("nothing was tuned separately, so there is nothing to ask"))
    assert at.send_all() == 14


@pytest.mark.parametrize("label, answer", [("Use the settings shown here", "shown"), ("Keep each one's own", "own"), ("Cancel", "cancel")])
def test_the_question_dialog_returns_the_button_that_was_clicked(qapp, lab, tmp_path, label, answer):
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QAbstractButton, QApplication, QMessageBox
    win = make_window(tmp_path / "w")
    win.show()

    def click():
        box = QApplication.activeModalWidget()
        assert isinstance(box, QMessageBox) and "2 of the 7" in box.text()
        next(b for b in box.findChildren(QAbstractButton) if b.text().replace("&", "") == label).click()

    timer = QTimer(win)
    timer.setSingleShot(True)
    timer.timeout.connect(click)
    timer.start(50)
    assert win.analysis_tab._ask_settings(2, 7) == answer
