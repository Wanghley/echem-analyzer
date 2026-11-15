"""Spike recovery in a real sample: the analyte already in the sample is not recovered, so it is subtracted using the unspiked sample."""
import math

import pytest
from PySide6.QtWidgets import QFormLayout

from echem_analyzer import study_analysis as sa
from echem_analyzer.models import Response

SLOPE = 0.8                                           # µA per µM
OPTS = sa.CalibrationOptions(quantity="Peak height", model="linear", restrict_range=False)


def resp(i, value, conc=None, role="standard", label=""):
    return Response(id=f"r{i}", source_label=label, quantity="Peak height", unit="µA", value=value, conc=conc, conc_unit="µM", condition="analyte",
                    group="E1", role=role)


def standards():
    return [resp(f"s{i}", SLOPE * c, conc=float(c)) for i, c in enumerate((1, 2, 5, 10, 20, 50))]


def at(micromolar):
    return SLOPE * micromolar


def test_the_background_is_subtracted_when_an_unspiked_sample_is_given():
    rs = standards() + [resp("u", at(2.0), role="unspiked", label="CSF"),                       # the sample already holds 2 µM
                        resp("a", at(2.0 + 9.6), conc=10.0, role="sample", label="CSF + 10 µM")]  # 10 µM added, 9.6 µM of it found
    cs = sa.run_calibration(rs, OPTS)
    (spiked,) = cs.samples
    assert spiked.conc == pytest.approx(11.6) and cs.background == pytest.approx(2.0)
    assert spiked.recovery_pct == pytest.approx(96.0)                                              # (11.6 − 2.0) / 10, not 116 %
    assert cs.recovery.mean_pct == pytest.approx(96.0) and cs.recovery.rows[0].found == pytest.approx(9.6)


def test_without_an_unspiked_sample_recovery_is_found_over_added_as_before():
    rs = standards() + [resp("a", at(2.0 + 9.6), conc=10.0, role="sample", label="CSF + 10 µM")]
    cs = sa.run_calibration(rs, OPTS)
    assert cs.samples[0].recovery_pct == pytest.approx(116.0) and math.isnan(cs.background) and not cs.unspiked
    buffer = standards() + [resp("b", at(9.6), conc=10.0, role="sample")]                          # a clean matrix has nothing to subtract
    assert sa.run_calibration(buffer, OPTS).samples[0].recovery_pct == pytest.approx(96.0)


def test_replicate_unspiked_samples_are_averaged():
    rs = standards() + [resp("u1", at(1.8), role="unspiked"), resp("u2", at(2.2), role="unspiked"), resp("u3", at(2.0), role="unspiked"),
                        resp("a", at(2.0 + 9.0), conc=10.0, role="sample")]
    cs = sa.run_calibration(rs, OPTS)
    assert cs.background == pytest.approx(2.0) and len(cs.unspiked) == 3
    assert cs.background_sd == pytest.approx(0.2)
    assert cs.samples[0].recovery_pct == pytest.approx(90.0)


def test_unspiked_samples_are_not_counted_as_spikes_or_as_standards():
    rs = standards() + [resp("u", at(2.0), conc=3.0, role="unspiked"), resp("a", at(11.0), conc=10.0, role="sample")]
    cs = sa.run_calibration(rs, OPTS)
    assert len(cs.x) == 6 and len(cs.samples) == 1                                                 # the unspiked row is neither a standard nor a spike
    assert [s.label for s in cs.unspiked] == ["r" + "u"] and cs.unspiked[0].conc == pytest.approx(2.0)
    assert math.isnan(cs.unspiked[0].recovery_pct)                                                 # whatever was typed in Conc, it is not a recovery


def test_the_tables_name_the_unspiked_sample_and_say_added():
    rs = standards() + [resp("u", at(2.0), role="unspiked", label="CSF"), resp("a", at(11.6), conc=10.0, role="sample", label="CSF + 10 µM")]
    heads, rows = sa.sample_table(sa.run_calibration(rs, OPTS))
    assert heads[4].startswith("Added")
    assert rows[0][0] == "CSF (unspiked)" and rows[0][4] == "—" and rows[0][5] == "—"
    assert rows[1][0] == "CSF + 10 µM" and rows[1][5] == "96.0 %"
    plain_heads, _ = sa.sample_table(sa.run_calibration(standards() + [resp("a", at(9.6), conc=10.0, role="sample")], OPTS))
    assert plain_heads[4].startswith("Expected")


def test_a_background_below_the_detection_limit_is_flagged_and_a_missing_added_amount_is_pointed_out():
    noisy = [resp(f"s{i}", SLOPE * c + e, conc=float(c)) for i, (c, e) in enumerate(zip((1, 2, 5, 10, 20, 50), (0.08, -0.07, 0.06, -0.09, 0.07, -0.06)))]
    low = sa.run_calibration(noisy + [resp("u", 0.0, role="unspiked"), resp("a", at(9.0), conc=10.0, role="sample")], OPTS)
    assert any("below the detection limit" in w and "unspiked" in w for w in low.warnings)
    forgot = sa.run_calibration(standards() + [resp("u", at(2.0), role="unspiked"), resp("a", at(11.6), role="sample")], OPTS)
    assert any("amount added" in w for w in forgot.warnings) and math.isnan(forgot.samples[0].recovery_pct)


def test_the_unspiked_sample_is_read_like_a_sample_when_the_response_is_a_change_from_the_blank():
    rs = standards()[:0]
    rs += [resp(f"s{i}", 5.0 + SLOPE * c, conc=float(c)) for i, c in enumerate((1, 2, 5, 10, 20, 50))] + [resp("b", 5.0, conc=0.0, role="blank")]
    rs += [resp("u", 5.0 + at(2.0), role="unspiked"), resp("a", 5.0 + at(11.6), conc=10.0, role="sample")]
    cs = sa.run_calibration(rs, sa.CalibrationOptions(quantity="Peak height", model="linear", restrict_range=False, normalise="delta"))
    assert cs.background == pytest.approx(2.0, abs=1e-6) and cs.samples[0].recovery_pct == pytest.approx(96.0, abs=1e-4)


def test_the_unspiked_role_can_be_chosen_in_the_tables(qapp, tmp_path):
    from helpers import make_window
    win = make_window(tmp_path / "w")
    win.show()
    win.session.responses[:] = standards() + [resp("u", at(2.0), role="sample", label="CSF"), resp("a", at(11.6), conc=10.0, role="sample", label="CSF + 10 µM")]
    win.session.responses_changed.emit()
    rp = win.study_tab.responses
    row = next(i for i, r in enumerate(rp._rows) if r.id == "ru")
    rp.table.item(row, 12).setText("unspiked")                                                   # the Role column
    assert next(r for r in win.session.responses if r.id == "ru").role == "unspiked"
    cs = win.study_tab.calibration.study
    assert cs.background == pytest.approx(2.0) and cs.samples[0].recovery_pct == pytest.approx(96.0)
    assert "unspiked" in rp.table.toolTip()                                                      # the table's help explains the role
    hint = win.study_tab.recovery.form.itemAt(0, QFormLayout.SpanningRole).widget()
    assert "unspiked" in hint.text()
