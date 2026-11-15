"""The automatic calibration model choice compares like with like: AICc, on the same standards, simplest model within 2."""
import math

import numpy as np
import pytest

from echem_analyzer import calibration as cal


def test_aicc_is_the_small_sample_corrected_aic():
    x = np.array([1, 2, 3, 4, 5, 6.0])
    f = cal.fit_linear(x, 2 * x + np.array([0.1, -0.2, 0.15, -0.1, 0.05, 0.0]))
    n, big_k = len(x), len(f.params) + 1                                          # parameters plus the error variance
    assert f.aicc == pytest.approx(n * math.log(np.sum(f.residuals ** 2) / n) + 2 * big_k + 2 * big_k * (big_k + 1) / (n - big_k - 1))
    assert f.aicc > f.aic + 2                                                       # the correction always costs something


def test_a_fit_with_no_spare_degrees_of_freedom_has_no_aicc():
    f = cal.fit_hill([1, 2, 5, 10.0], [1, 2, 3.5, 4.2])                             # three parameters and the variance, four points
    assert not math.isfinite(f.aicc)


def test_models_fitted_to_different_points_are_not_compared():
    x = np.array([0, 1, 2, 5, 10, 20.0])                                            # the zero standard cannot be logged
    y = 3.0 + 2.0 * x + np.array([0.05, -0.04, 0.03, -0.02, 0.04, -0.03])
    fits = cal.fit_all(x, y)
    assert len(fits[cal.LOGLIN].x) == 5 and len(fits[cal.LINEAR].x) == 6
    ranks = {r.key: r for r in cal.rank_models(fits)}
    assert cal.LOGLIN not in ranks and cal.LINEAR in ranks
    assert cal.best_model(fits) == cal.LINEAR


def test_akaike_weights_sum_to_one_and_the_best_model_has_delta_zero():
    x = np.array([1, 2, 5, 10, 20, 50, 100, 200.0])
    fits = cal.fit_all(x, 80.0 * x / (25.0 + x) + np.random.default_rng(3).normal(0, 0.4, x.size))
    ranks = cal.rank_models(fits)
    assert sum(r.weight for r in ranks) == pytest.approx(1.0)
    assert ranks[0].delta == 0.0 and all(a.delta <= b.delta for a, b in zip(ranks, ranks[1:]))


def test_a_straight_line_is_not_traded_for_a_curve_on_a_few_noisy_points():
    wrong = 0
    for seed in range(200):
        x = np.array([1, 2, 4, 8, 16, 32.0])
        y = 1.5 * x + np.random.default_rng(seed).normal(0, 1.5, x.size)
        wrong += cal.best_model(cal.fit_all(x, y)) != cal.LINEAR
    assert wrong / 200 < 0.10


def test_a_clearly_saturating_response_still_picks_a_curve():
    x = np.array([1, 2, 5, 10, 20, 50, 100, 200.0])
    y = 80.0 * x / (25.0 + x) + np.random.default_rng(5).normal(0, 0.3, x.size)
    assert cal.best_model(cal.fit_all(x, y)) in (cal.MICHAELIS, cal.HILL)


def test_a_three_parameter_curve_is_not_chosen_when_two_parameters_explain_the_data():
    x = np.array([1, 2, 5, 10, 20, 50, 100, 200.0])
    picks = [cal.best_model(cal.fit_all(x, 80.0 * x / (25.0 + x) + np.random.default_rng(s).normal(0, 0.4, x.size))) for s in range(200)]
    assert picks.count(cal.MICHAELIS) / 200 > 0.9 and picks.count(cal.HILL) / 200 < 0.05
