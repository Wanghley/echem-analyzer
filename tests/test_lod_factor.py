"""The LOD factor is one setting: the one in Settings is the default for every new analysis, and a project keeps the one it was analysed with."""
import math

import pytest

from echem_analyzer import datasheet, devices as dv, study_analysis as sa, variants as vr
from echem_analyzer.models import CAAnalysisSettings, ProjectData, ProjectMeta, Response
from echem_analyzer.prefs import prefs
from echem_analyzer.study_report import compute_study
from helpers import make_window
from test_variants import batch


def standards(quantity, slope, noise=(0.02, -0.03, 0.01, -0.02, 0.03)):
    return [Response(id=f"{quantity}|{c}", quantity=quantity, unit="µA", value=0.1 + slope * c + e, conc=float(c), conc_unit="µM", role="standard", group="E1")
            for c, e in zip((1, 2, 5, 10, 20), noise)]


# ===================================================================== defaults

def test_every_new_analysis_starts_from_the_factor_chosen_in_settings():
    assert CAAnalysisSettings().lod_k == 3.0 and sa.CalibrationOptions().k_lod == 3.0 and prefs.get("lod_k") == 3.0      # one default, not 3.3 here and 3 there
    prefs.set("lod_k", 3.3)
    assert CAAnalysisSettings().lod_k == 3.3
    assert sa.lod_factors(None) == (3.3, 10.0)                                       # the LOQ factor is its own setting, 10 unless changed


def test_a_saved_analysis_keeps_the_factor_it_was_made_with():
    prefs.set("lod_k", 3.3)
    old = CAAnalysisSettings.from_dict({"lod_k": 3.0})
    assert old.lod_k == 3.0
    assert sa.lod_factors({"k_lod": 3.0, "k_loq": 9.0}) == (3.0, 9.0)


def test_nonsense_stored_factors_are_ignored():
    for bad in ({"k_lod": "three"}, {"k_lod": float("nan")}, {"k_lod": 0.2}, {"k_lod": None}, {}, None):
        assert sa.lod_factors(bad) == (3.0, 10.0), bad


# ===================================================================== a project reports the same LOD on every computer

def test_every_calibration_in_a_project_uses_the_projects_factor_not_this_computers():
    rs = standards("Peak height", 0.8) + standards("Peak area", 2.0)
    extras = {"study": {"calibration": {"quantity": "Peak height", "k_lod": 3.3, "k_loq": 10.0}}}     # tuned on the first quantity only
    prefs.set("lod_k", 3.0)                                                          # this computer prefers 3
    study = compute_study(rs, extras)
    assert {c.options.quantity: c.options.k_lod for c in study.calibrations} == {"Peak height": 3.3, "Peak area": 3.3}
    assert all(c.options.k_loq == 10.0 for c in study.calibrations)
    again = compute_study(rs, {})                                                    # nothing stored: the computer's own default
    assert {c.options.k_lod for c in again.calibrations} == {3.0}


def test_the_lod_scales_with_the_factor():
    rs = standards("Peak height", 0.8)
    plain = sa.run_calibration(rs, sa.CalibrationOptions(quantity="Peak height", model="linear", sigma_from="residual", k_lod=3.0))
    ich = sa.run_calibration(rs, sa.CalibrationOptions(quantity="Peak height", model="linear", sigma_from="residual", k_lod=3.3))
    assert ich.lod / plain.lod == pytest.approx(1.1) and ich.loq == plain.loq        # LOQ keeps its own factor


def test_variants_and_the_datasheet_use_the_same_factor():
    rs, devs = batch()
    k3, k33 = vr.compare_variants(rs, devs, "Peak", k_lod=3.0), vr.compare_variants(rs, devs, "Peak", k_lod=3.3)
    assert all(a.pooled_lod / b.pooled_lod == pytest.approx(3.3 / 3.0) for a, b in zip(k33.rows, k3.rows) if math.isfinite(a.pooled_lod))
    extras = {"study": {"calibration": {"k_lod": 3.3}}}
    dv.save(extras, devs)
    data = ProjectData(meta=ProjectMeta(name="p"), responses=rs, extras=extras)
    report = datasheet.build(data, "Peak")
    notes = " ".join(getattr(b, "text", "") for s in report.sections for b in s.blocks)
    assert "k = 3.3" in notes                                                        # the page says which factor made its detection limit


# ===================================================================== the Calibration panel

def test_the_calibration_panel_has_its_own_loq_factor(qapp, tmp_path):
    win = make_window(tmp_path / "w")
    win.show()
    win.session.responses[:] = standards("Peak height", 0.8)
    win.session.responses_changed.emit()
    panel = win.study_tab.calibration
    assert panel.k_lod.value() == 3.0 and panel.k_loq.value() == 10.0
    panel.k_lod.setValue(3.3)
    assert panel.options().k_lod == 3.3 and panel.options().k_loq == 10.0            # changing k no longer drags the LOQ factor along
    panel.k_loq.setValue(12.0)
    assert panel.options().k_loq == 12.0
    saved = win.session.extras["study"]["calibration"]
    assert saved["k_lod"] == 3.3 and saved["k_loq"] == 12.0                          # kept in the project
    panel.k_lod.setValue(3.0)
    panel.k_loq.setValue(10.0)
    panel.refresh()
    assert (panel.k_lod.value(), panel.k_loq.value()) == (3.0, 10.0)
    win.session.extras["study"]["calibration"] = saved
    panel.refresh()
    assert (panel.k_lod.value(), panel.k_loq.value()) == (3.3, 12.0)                 # and read back
