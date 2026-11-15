"""Two small things that were mislabelled or unweighted: the effective capacitance of a CPE, and R² of a weighted straight line."""
import numpy as np
import pytest

from echem_analyzer import analyzers, calibration as cal, eis
from echem_analyzer.models import Curve


def randles_fit(rs=100.0, rct=1000.0, q=2e-6, n=0.9):
    f = np.logspace(5, -1, 60)
    true = {"Rs": rs, "Rct": rct, "Q": q, "n": n}
    z = eis.impedance("randles", true, f)
    return eis.fit_circuit(f, z.real, z.imag, "randles"), true, f


# ===================================================================== effective capacitance of a CPE

def test_the_effective_capacitance_is_the_hsu_mansfeld_value_and_matches_the_top_of_the_semicircle():
    """C = Q·ω″^(n−1) at the frequency ω″ where −Z″ of the parallel R-CPE peaks: the definition Hsu and Mansfeld's formula comes from."""
    fit, true, _ = randles_fit()
    q, n, r = true["Q"], true["n"], true["Rct"]
    w_peak = (1.0 / (r * q)) ** (1.0 / n)                                                   # where −Z″ of R ∥ CPE is largest
    from_peak = q * w_peak ** (n - 1.0)
    assert fit.c_eff == pytest.approx(from_peak, rel=0.02)
    assert fit.c_eff == pytest.approx(q ** (1 / n) * r ** ((1 - n) / n), rel=0.02)          # the closed form, written the other way


def test_the_brug_capacitance_uses_the_series_resistance_too():
    fit, true, _ = randles_fit(rs=100.0, rct=1000.0, q=2e-6, n=0.9)
    q, n = true["Q"], true["n"]
    expected = q ** (1 / n) * (1 / 100.0 + 1 / 1000.0) ** ((n - 1) / n)                     # Brug et al. 1984, surface distribution of time constants
    assert fit.c_brug == pytest.approx(expected, rel=0.02)
    assert fit.c_brug != pytest.approx(fit.c_eff, rel=0.02)                                 # a different quantity, not the same number under another name


def test_both_capacitances_agree_for_an_ideal_capacitor_and_need_what_they_use():
    ideal, true, _ = randles_fit(q=3e-6, n=1.0)
    assert ideal.c_eff == pytest.approx(3e-6, rel=0.03) and ideal.c_brug == pytest.approx(3e-6, rel=0.03)
    rc = eis.EISFit("rc", {"Rs": 10.0, "Rct": 100.0, "C": 5e-7}, {}, np.array([1.0]), np.array([1 + 0j]), np.array([1 + 0j]))
    assert rc.c_eff == 5e-7 and rc.c_brug == 5e-7                                           # a plain RC has the capacitance itself
    no_rs = eis.EISFit("randles", {"Rs": 0.0, "Rct": 100.0, "Q": 1e-6, "n": 0.9}, {}, np.array([1.0]), np.array([1 + 0j]), np.array([1 + 0j]))
    assert np.isnan(no_rs.c_brug) and np.isfinite(no_rs.c_eff)                              # Brug's formula divides by Rs


def test_the_analysis_names_the_formula_it_used():
    fit, _, f = randles_fit()
    z = eis.impedance("randles", fit.params, f)
    c = Curve(kind="EIS", title="eis", x=f, y=z.real, x_unit="Hz", y_unit="Ω", meta={}, uid="e#0", extra={"freq": f, "zre": z.real, "zim": z.imag})
    res = analyzers.ANALYZERS["eis_fit"].run(c, analyzers.ANALYZERS["eis_fit"].defaults())
    labels = [row[0] for row in res.rows]
    assert "C effective (Hsu–Mansfeld)" in labels and "C effective (Brug)" in labels
    values = {row[0]: float(row[1]) for row in res.rows if row[0].startswith("C effective")}
    assert values["C effective (Hsu–Mansfeld)"] != pytest.approx(values["C effective (Brug)"], rel=1e-3)
    assert {r.quantity for r in res.responses} >= {"C effective"}                           # the number sent to the study keeps its name and its meaning


# ===================================================================== weighted straight line

def test_a_weighted_fit_reports_a_weighted_r_squared():
    x = np.array([1, 2, 3, 4, 5, 6.0])
    y = np.array([1.1, 1.9, 3.2, 3.8, 5.3, 5.5])
    w = np.array([4.0, 4.0, 1.0, 1.0, 0.25, 0.25])
    f = cal.fit_linear(x, y, weights=w)
    xm, ym = np.average(x, weights=w), np.average(y, weights=w)
    b = np.sum(w * (x - xm) * (y - ym)) / np.sum(w * (x - xm) ** 2)
    yhat = ym + b * (x - xm)
    expected = 1 - np.sum(w * (y - yhat) ** 2) / np.sum(w * (y - ym) ** 2)
    assert f.r2 == pytest.approx(expected)
    assert f.r2 != pytest.approx(cal.fit_linear(x, y).r2, abs=1e-6)                         # it is not the unweighted number


def test_equal_weights_change_nothing():
    x = np.array([1, 2, 3, 4, 5.0])
    y = np.array([2.1, 3.9, 6.2, 7.8, 10.1])
    plain, ones = cal.fit_linear(x, y), cal.fit_linear(x, y, weights=np.ones(5))
    for name in ("r2", "adj_r2", "rmse", "aic"):
        assert getattr(ones, name) == pytest.approx(getattr(plain, name))


# ===================================================================== numbers printed the same way everywhere

def test_r_squared_and_adjusted_r_squared_are_printed_with_the_same_decimals():
    from echem_analyzer import study_analysis as sa
    from echem_analyzer.models import Response
    rs = [Response(id=f"r{i}", quantity="Peak height", unit="µA", value=0.8 * c, conc=float(c), conc_unit="µM", group="E1", role="standard")
          for i, c in enumerate((1, 2, 5, 10, 20))]
    cs = sa.run_calibration(rs, sa.CalibrationOptions(quantity="Peak height", model="linear"))
    _heads, rows, _caption = sa.model_table(cs)
    linear = next(r for r in rows if r[0].startswith("Linear"))
    assert linear[1] == "1.0000" and linear[2] == "1.0000"                                 # was "1.0000" next to "1"


def test_a_peak_potential_keeps_its_millivolts_in_the_tile_as_in_the_title():
    import synth
    from echem_analyzer import analyzers
    e, i = synth.dpv_trace(10.0)                                                           # a peak at exactly 0.2 V
    c = Curve(kind="DPV", title="DPV", x=e, y=i, x_unit="V", y_unit="µA", meta={}, uid="d#0")
    peak = analyzers.ANALYZERS["peak"]
    res = peak.run(c, peak.defaults())
    tile = next(m for m in res.metrics if m.label == "Peak potential")
    assert tile.value == f"{res.data.e_peak:.3f}" and len(tile.value.split(".")[1]) == 3   # "0.200", not "0.2"
    assert next(v for n, v, _u in res.rows if n == "Peak potential") == tile.value
