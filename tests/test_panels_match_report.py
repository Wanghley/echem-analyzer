"""What a Study panel shows and what the report prints for the same project are the same numbers.

The panels compute from their own widgets and the report from the settings stored in the project (`compute_study`), so nothing forced
them to agree until now.  Each test sets the panel the way a user would, then asks the report path for the same study.
"""
import math

import pytest

from echem_analyzer.study_report import compute_study
from helpers import make_window
from test_study_report import project  # noqa: F401  (a project of two electrodes with DPV responses, stability points, an interferent and spikes)


def same(a, b, tol=1e-9):
    if isinstance(a, float) or isinstance(b, float):
        return (math.isnan(a) and math.isnan(b)) or a == pytest.approx(b, rel=tol, abs=1e-12)
    return a == b


@pytest.fixture()
def win(qapp, tmp_path, project):
    w = make_window(tmp_path / "w")
    w.show()
    w.session.responses[:] = project.responses
    w.session.responses_changed.emit()
    return w


def report_study(win):
    return compute_study(list(win.session.responses), win.session.extras)


def calibration_numbers(cs):
    return {"model": cs.model, "n": len(cs.x), "sensitivity": cs.sensitivity, "lod": cs.lod, "loq": cs.loq, "r2": cs.fit.r2,
            "range": (cs.fom.range_low, cs.fom.range_high) if cs.fom else None, "k": (cs.options.k_lod, cs.options.k_loq),
            "samples": [(s.label, s.conc, s.lo, s.hi, s.recovery_pct) for s in cs.samples], "flagged": [i for i, _ in cs.flagged_points()],
            "warnings": cs.warnings}


def assert_same(left, right, what):
    assert left.keys() == right.keys()
    for key in left:
        a, b = left[key], right[key]
        if isinstance(a, (list, tuple)):
            assert len(a) == len(b), (what, key, a, b)
            for x, y in zip(a, b):
                if isinstance(x, tuple):
                    assert all(same(p, q) for p, q in zip(x, y)), (what, key, x, y)
                else:
                    assert same(x, y), (what, key, x, y)
        else:
            assert same(a, b), (what, key, a, b)


# ===================================================================== calibration

@pytest.mark.parametrize("settings", [
    {},                                                                                  # the panel as it opens
    {"model": "linear"},
    {"model": "linear", "k_lod": 3.3},
    {"model": "linear", "restrict": False},
    {"model": "michaelis"},
    {"k_lod": 3.3, "k_loq": 12.0},
    {"group": "E1"},
    {"sigma": "residual", "r2": 0.999},
], ids=["opening", "linear", "linear-ich", "all-points", "michaelis", "factors", "one-electrode", "residual-sigma"])
def test_the_calibration_panel_and_the_report_agree(win, settings):
    panel = win.study_tab.calibration
    for key, value in settings.items():
        if key in ("model", "sigma"):
            widget = getattr(panel, key)
            widget.setCurrentIndex(widget.findData(value))
        elif key == "group":
            panel.group.setCurrentIndex(panel.group.findText(value))
        elif key == "restrict":
            panel.restrict.setChecked(value)
        else:
            getattr(panel, {"k_lod": "k_lod", "k_loq": "k_loq", "r2": "r2"}[key]).setValue(value)
    shown = panel.study
    assert shown is not None and shown.ok
    reported = next(c for c in report_study(win).calibrations
                    if c.options.quantity == shown.options.quantity and c.options.condition == shown.options.condition)
    assert_same(calibration_numbers(shown), calibration_numbers(reported), str(settings))


# ===================================================================== the other studies

def test_the_reproducibility_panel_and_the_report_agree(win):
    panel = win.study_tab.repro
    panel.refresh()
    shown = panel.study
    reported = next(r for r in report_study(win).repros if r.quantity == shown.quantity and r.condition == shown.condition)
    assert [(r.conc, r.n_groups) for r in shown.rows] == [(r.conc, r.n_groups) for r in reported.rows]
    assert all(same(a.stats.mean, b.stats.mean) and same(a.stats.rsd_pct, b.stats.rsd_pct) for a, b in zip(shown.rows, reported.rows))
    assert same(shown.sensitivity_stats.mean, reported.sensitivity_stats.mean)


def test_the_stability_panel_and_the_report_agree(win):
    panel = win.study_tab.stability
    panel.refresh()
    shown = panel.study
    assert shown is not None and shown.result is not None
    reported = next(s for s in report_study(win).stabilities if s.quantity == shown.quantity and s.condition == shown.condition)
    a, b = shown.result, reported.result
    assert list(a.t) == list(b.t) and list(a.y) == pytest.approx(list(b.y))
    for name in ("drift_per_unit", "drift_pct_per_unit", "tau", "half_life", "t_90", "final_retention_pct"):
        assert same(getattr(a, name), getattr(b, name)), name


def test_the_selectivity_panel_and_the_report_agree(win):
    panel = win.study_tab.selectivity
    panel.refresh()
    shown = panel.study
    assert shown is not None and shown.rows
    reported = next(s for s in report_study(win).selectivities if s.quantity == shown.quantity)
    assert same(shown.analyte_response, reported.analyte_response) and same(shown.analyte_conc, reported.analyte_conc)
    assert [r.interferent for r in shown.rows] == [r.interferent for r in reported.rows]
    for a, b in zip(shown.rows, reported.rows):
        assert all(same(getattr(a, n), getattr(b, n)) for n in ("response", "conc", "interference_pct", "k_sel", "change_pct"))


def test_the_comparison_would_notice_a_disagreement(win):
    """A check that cannot fail checks nothing: store a different LOD factor than the panel shows and the two sides must differ."""
    panel = win.study_tab.calibration
    panel.model.setCurrentIndex(panel.model.findData("linear"))
    panel.k_lod.setValue(3.3)
    shown = panel.study
    win.session.extras["study"]["calibration"]["k_lod"] = 5.0
    reported = next(c for c in report_study(win).calibrations if c.options.quantity == shown.options.quantity)
    with pytest.raises(AssertionError):
        assert_same(calibration_numbers(shown), calibration_numbers(reported), "tampered")
    assert reported.lod / shown.lod == pytest.approx(5.0 / 3.3)
