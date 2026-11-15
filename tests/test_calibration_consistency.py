"""One calibration line drives every number reported from it: the sensitivity, the detection limit and the samples."""
import math

import numpy as np
import pytest

from echem_analyzer import calibration as cal, study_analysis as sa
from echem_analyzer.models import Response


def resp(i, value, conc=None, role="standard"):
    return Response(id=f"r{i}", quantity="Peak height", unit="µA", value=value, conc=conc, conc_unit="µM", condition="analyte",
                    group="E1", role=role)


def saturating(extra=()):
    """2 µA/µM up to 20 µM, then the electrode saturates: the linear range is 1–20 µM."""
    levels = [1, 2, 5, 10, 20, 50, 100, 200]
    return [resp(i, 2.0 * c if c <= 20 else 40.0 + 0.1 * (c - 20), conc=c) for i, c in enumerate(levels)] + list(extra)


LINEAR_ON = sa.CalibrationOptions(quantity="Peak height", model="linear", restrict_range=True)


# ===================================================================== bug 1: unknowns are read off the reported line

def test_a_sample_is_read_off_the_same_line_as_the_reported_sensitivity():
    cs = sa.run_calibration(saturating([resp("s", 30.0, role="sample")]), LINEAR_ON)
    assert cs.sensitivity == pytest.approx(2.0, rel=0.01) and cs.fom.range_high == 20
    assert cs.samples[0].conc == pytest.approx(15.0, rel=0.01)                    # 30 µA on a 2 µA/µM line, not on the bent all-points line
    assert cs.fit.p("slope") == pytest.approx(cs.sensitivity)                      # the drawn, diagnosed and reported line are one line
    assert cs.fit.r2 == pytest.approx(cs.fom.r2)


def test_the_interval_of_a_sample_comes_from_that_line_too():
    cs = sa.run_calibration(saturating([resp("s", 30.0, role="sample")]), LINEAR_ON)
    s = cs.samples[0]
    assert s.lo <= 15.0 <= s.hi and s.hi - s.lo < 2.0                              # a line that fits well gives a tight interval


def test_the_all_points_line_is_kept_for_comparison_and_never_used_for_the_numbers():
    cs = sa.run_calibration(saturating(), LINEAR_ON)
    assert cs.fits[cal.LINEAR].p("slope") < 1.0                                    # the bent line over all eight standards
    assert cs.fit is not cs.fits[cal.LINEAR] and len(cs.fit.x) == cs.fom.n_range
    assert cs.all_points_fit is cs.fits[cal.LINEAR]


def test_a_sample_beyond_the_linear_range_is_flagged_as_an_extrapolation():
    cs = sa.run_calibration(saturating([resp("in", 30.0, role="sample"), resp("out", 70.0, role="sample")]), LINEAR_ON)
    inside, outside = cs.samples
    assert not inside.extrapolated and outside.extrapolated
    assert any("outside the linear range" in w and "out" in w for w in cs.warnings)
    assert not any("“in”" in w and "linear range" in w for w in cs.warnings)


def test_without_the_range_restriction_everything_uses_all_points_as_before():
    cs = sa.run_calibration(saturating([resp("s", 30.0, role="sample")]),
                            sa.CalibrationOptions(quantity="Peak height", model="linear", restrict_range=False))
    assert cs.fit is cs.fits[cal.LINEAR] and len(cs.fit.x) == 8 and not cs.samples[0].extrapolated


def test_diagnostics_judge_the_line_that_is_reported():
    ys = [2.0 * c for c in (1, 2, 5, 10, 20)]
    ys[2] += 2.5                                                                   # a bad standard inside the range
    levels = [1, 2, 5, 10, 20, 50, 100, 200]
    rs = [resp(i, ys[i] if i < 5 else 40.0 + 0.1 * (c - 20), conc=c) for i, c in enumerate(levels)]
    cs = sa.run_calibration(rs, sa.CalibrationOptions(quantity="Peak height", model="linear", restrict_range=True, r2_min=0.95, dev_max=0.3))
    assert cs.fom.n_range >= 3
    assert all(0 <= i < len(cs.x) for i, _ in cs.flagged_points())                  # indices still point into the full standard list


def test_a_bad_standard_that_shortens_the_linear_range_is_still_flagged():
    concs = np.repeat([1, 2, 5, 10, 20, 50.0], 2)
    values = 0.8 * concs + 0.2 + np.random.default_rng(8).normal(0, 0.15, concs.size)
    values[7] += 6.0                                                                   # the second 10 µM standard is wrong
    rs = [Response(id=f"s{i}", source_label=f"std {c:g}", quantity="Peak height", unit="µA", value=float(v), conc=float(c), conc_unit="µM",
                   group="E1", role="standard") for i, (c, v) in enumerate(zip(concs, values))]
    cs = sa.run_calibration(rs, LINEAR_ON)
    assert cs.fit_range and cs.fit_range[1] < 10.0                                     # the bad replicate cut the range short ...
    assert [i for i, _ in cs.flagged_points()] == [7]                                  # ... and it is still the standard we are told to check
