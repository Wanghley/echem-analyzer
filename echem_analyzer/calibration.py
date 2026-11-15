"""Calibration and analytical figures of merit for any sensor response (no Qt).

Fits response vs concentration with a linear, log-linear (Nernstian), Michaelis-Menten or Hill model, finds the
linear range, computes sensitivity, LOD / LOQ and predicts concentrations of unknowns with uncertainty.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Callable, Optional, Sequence

import numpy as np
from scipy import optimize, stats

NAN = float("nan")
LINEAR, LOGLIN, MICHAELIS, HILL = "linear", "loglinear", "michaelis", "hill"
MODEL_LABELS = {LINEAR: "Linear", LOGLIN: "Log-linear (Nernstian)", MICHAELIS: "Michaelis–Menten / Langmuir",
                HILL: "Hill"}


@dataclass
class Param:
    name: str
    value: float
    se: float = NAN


@dataclass
class ModelFit:
    model: str
    params: list[Param]
    x: np.ndarray
    y: np.ndarray
    r2: float = NAN
    adj_r2: float = NAN
    rmse: float = NAN
    aic: float = NAN
    ok: bool = True
    message: str = ""
    _predict: Optional[Callable[[np.ndarray], np.ndarray]] = field(default=None, repr=False)

    def p(self, name: str) -> float:
        return next((q.value for q in self.params if q.name == name), NAN)

    def se(self, name: str) -> float:
        return next((q.se for q in self.params if q.name == name), NAN)

    def predict(self, x) -> np.ndarray:
        return self._predict(np.asarray(x, float)) if self._predict else np.full(np.shape(x), NAN)

    @property
    def residuals(self) -> np.ndarray:
        return self.y - self.predict(self.x)

    @property
    def aicc(self) -> float:
        """AIC with the small-sample correction, for least squares: n·ln(SSE/n) + 2K + 2K(K+1)/(n − K − 1), K = parameters + 1.

        K counts the error variance as well as the model's parameters, which is the form for Gaussian least squares.  NaN when
        there is no spare degree of freedom (n ≤ K + 1): such a model cannot be compared at all.
        """
        n, big_k = len(self.x), len(self.params) + 1
        if not self.ok or not math.isfinite(self.aic) or n - big_k - 1 <= 0:
            return NAN
        return self.aic + 2.0 + 2.0 * big_k * (big_k + 1) / (n - big_k - 1)


def _clean(x, y):
    x = np.asarray(x, float)
    y = np.asarray(y, float)
    ok = np.isfinite(x) & np.isfinite(y)
    return x[ok], y[ok]


def _stats(y: np.ndarray, yhat: np.ndarray, k: int, w: Optional[np.ndarray] = None) -> tuple[float, float, float, float]:
    """R², adjusted R², RMSE and AIC; with weights ``w`` the sums are weighted (and the mean is the weighted mean), so that a
    weighted fit is judged by the quantity it minimised."""
    n = len(y)
    w = np.ones(n) if w is None else np.asarray(w, float)
    ss_res = float(np.sum(w * (y - yhat) ** 2))
    ss_tot = float(np.sum(w * (y - np.average(y, weights=w)) ** 2))
    r2 = 1.0 - ss_res / ss_tot if ss_tot > 0 else NAN
    adj = 1.0 - (1.0 - r2) * (n - 1) / (n - k - 1) if n > k + 1 and math.isfinite(r2) else NAN
    rmse = math.sqrt(ss_res / float(np.sum(w))) if n else NAN
    aic = n * math.log(max(ss_res, 1e-300) / n) + 2 * k if n else NAN
    return r2, adj, rmse, aic


def _failed(model: str, x, y, msg: str) -> ModelFit:
    return ModelFit(model, [], np.asarray(x, float), np.asarray(y, float), ok=False, message=msg)


# --------------------------------------------------------------------------- models

def fit_linear(x, y, weights: Optional[Sequence[float]] = None) -> ModelFit:
    """y = a + b·x (ordinary or weighted least squares) with parameter standard errors.

    With ``weights`` (1/variance of each point, or any relative weights) R², RMSE and AIC are the weighted ones.  The interval and
    inverse-prediction routines below assume equal weights.
    """
    x, y = _clean(x, y)
    n = len(x)
    if n < 2 or np.ptp(x) == 0:
        return _failed(LINEAR, x, y, "needs at least two distinct concentrations")
    w = np.ones(n) if weights is None else np.asarray(weights, float)[: n]
    xm, ym = np.average(x, weights=w), np.average(y, weights=w)
    sxx = float(np.sum(w * (x - xm) ** 2))
    b = float(np.sum(w * (x - xm) * (y - ym)) / sxx)
    a = ym - b * xm
    yhat = a + b * x
    r2, adj, rmse, aic = _stats(y, yhat, 2, w)
    if n > 2:
        s2 = float(np.sum(w * (y - yhat) ** 2) / (n - 2))
        se_b, se_a = math.sqrt(s2 / sxx), math.sqrt(s2 * (1.0 / np.sum(w) + xm ** 2 / sxx))
    else:
        se_a = se_b = NAN
    return ModelFit(LINEAR, [Param("intercept", a, se_a), Param("slope", b, se_b)], x, y, r2, adj, rmse, aic,
                    _predict=lambda xx: a + b * xx)


def fit_loglinear(x, y) -> ModelFit:
    """y = a + b·log10(x): potentiometric sensors (b is the Nernstian slope per decade)."""
    x, y = _clean(x, y)
    keep = x > 0
    if keep.sum() < 2:
        return _failed(LOGLIN, x, y, "needs at least two positive concentrations")
    lx = np.log10(x[keep])
    f = fit_linear(lx, y[keep])
    if not f.ok:
        return _failed(LOGLIN, x, y, f.message)
    a, b = f.p("intercept"), f.p("slope")
    return ModelFit(LOGLIN, [Param("intercept", a, f.se("intercept")), Param("slope", b, f.se("slope"))], x[keep], y[keep],
                    f.r2, f.adj_r2, f.rmse, f.aic, _predict=lambda xx: a + b * np.log10(np.maximum(xx, 1e-300)))


def _nl(model: str, func, p0, bounds, x, y, names) -> ModelFit:
    x, y = _clean(x, y)
    k = len(names)
    if len(x) < k + 1:
        return _failed(model, x, y, f"needs at least {k + 1} points")
    try:
        popt, pcov = optimize.curve_fit(func, x, y, p0=p0, bounds=bounds, maxfev=20000)
    except (RuntimeError, ValueError) as exc:
        return _failed(model, x, y, f"fit did not converge ({exc})")
    se = np.sqrt(np.diag(pcov)) if np.all(np.isfinite(pcov)) else np.full(k, NAN)
    r2, adj, rmse, aic = _stats(y, func(x, *popt), k)
    return ModelFit(model, [Param(n_, float(v), float(e)) for n_, v, e in zip(names, popt, se)], x, y, r2, adj, rmse,
                    aic, _predict=lambda xx, p=tuple(popt): func(xx, *p))


def fit_michaelis(x, y) -> ModelFit:
    """y = ymax·x / (K + x): saturating (enzyme / Langmuir) response; K is the apparent Km (or 1/affinity)."""
    xx, yy = _clean(x, y)
    if len(xx) < 3:
        return _failed(MICHAELIS, xx, yy, "needs at least 3 points")
    ymax0 = float(np.max(np.abs(yy))) * 1.5 or 1.0
    k0 = float(np.median(xx[xx > 0])) if np.any(xx > 0) else 1.0
    sign = 1.0 if np.mean(yy) >= 0 else -1.0
    lo, hi = (0, np.inf) if sign > 0 else (-np.inf, 0)
    f = lambda c, ymax, K: ymax * c / (K + c)                                           # noqa: E731
    return _nl(MICHAELIS, f, [sign * ymax0, k0], ([lo, 1e-12], [hi, np.inf]), xx, yy, ["ymax", "K"])


def fit_hill(x, y) -> ModelFit:
    """y = ymax·x^n / (K^n + x^n): cooperative / non-ideal binding (affinity sensors)."""
    xx, yy = _clean(x, y)
    if len(xx) < 4:
        return _failed(HILL, xx, yy, "needs at least 4 points")
    pos = xx[xx > 0]
    ymax0 = float(np.max(np.abs(yy))) * 1.3 or 1.0
    k0 = float(np.median(pos)) if pos.size else 1.0
    sign = 1.0 if np.mean(yy) >= 0 else -1.0
    lo, hi = (0, np.inf) if sign > 0 else (-np.inf, 0)
    f = lambda c, ymax, K, n: ymax * np.power(np.maximum(c, 0), n) / (K ** n + np.power(np.maximum(c, 0), n))   # noqa: E731
    return _nl(HILL, f, [sign * ymax0, k0, 1.0], ([lo, 1e-12, 0.2], [hi, np.inf, 6.0]), xx, yy, ["ymax", "K", "n"])


def fit_all(x, y) -> dict[str, ModelFit]:
    return {LINEAR: fit_linear(x, y), LOGLIN: fit_loglinear(x, y), MICHAELIS: fit_michaelis(x, y), HILL: fit_hill(x, y)}


@dataclass
class ModelRank:
    """One candidate calibration model in the comparison: AICc, how far it is from the best, and its Akaike weight."""
    key: str
    aicc: float
    delta: float            # AICc − the best AICc (0 for the best)
    weight: float           # Akaike weight: the share of support the data give this model among those compared
    n_params: int


PARSIMONY_DELTA = 2.0       # models within this AICc of the best are statistically hard to tell apart: the simplest of them wins
_SIMPLICITY = {LINEAR: 0, LOGLIN: 1, MICHAELIS: 2, HILL: 3}


def rank_models(fits: dict[str, ModelFit]) -> list[ModelRank]:
    """Rank the converged models by AICc, best first.

    Only models fitted to the same standards are compared: the log-linear model drops a zero concentration, and an AIC
    computed on fewer points is not comparable with one computed on more.  Models with no spare degree of freedom are left out.
    """
    converged = {k: f for k, f in fits.items() if f.ok}
    if not converged:
        return []
    n_all = max(len(f.x) for f in converged.values())
    usable = {k: f for k, f in converged.items() if len(f.x) == n_all and math.isfinite(f.aicc)}
    if not usable:
        return []
    best = min(f.aicc for f in usable.values())
    rel = {k: math.exp(-(f.aicc - best) / 2.0) for k, f in usable.items()}
    total = sum(rel.values())
    ranks = [ModelRank(k, usable[k].aicc, usable[k].aicc - best, rel[k] / total, len(usable[k].params)) for k in usable]
    return sorted(ranks, key=lambda r: (r.delta, _SIMPLICITY.get(r.key, 9)))


def best_model(fits: dict[str, ModelFit]) -> Optional[str]:
    """The model the automatic choice uses: lowest AICc on a common set of points, preferring the simpler model within 2 units.

    A curved model has to earn its extra parameters: when a straight line is within :data:`PARSIMONY_DELTA` of the best,
    the line is used, because it gives a plain sensitivity and detection limit and does not bend towards noise.
    """
    ranks = rank_models(fits)
    if not ranks:
        return None
    near = [r for r in ranks if r.delta < PARSIMONY_DELTA]
    return min(near, key=lambda r: (_SIMPLICITY.get(r.key, 9), r.delta)).key


# --------------------------------------------------------------------------- linear range and figures of merit

def linear_range(x, y, r2_min: float = 0.99, dev_max: float = 0.10, min_points: int = 3) -> tuple[float, float, int]:
    """Widest run of consecutive concentration levels that is still linear.

    Levels are the sorted distinct concentrations (replicates averaged).  A run qualifies if its linear fit has
    R² >= ``r2_min`` and no level deviates from the line by more than ``dev_max`` of its response.  Returns
    ``(c_low, c_high, n_levels)`` or ``(nan, nan, 0)``.
    """
    x, y = _clean(x, y)
    levels = np.unique(x)
    if levels.size < min_points:
        return NAN, NAN, 0
    means = np.array([y[x == c].mean() for c in levels])
    best = (NAN, NAN, 0)
    for i in range(levels.size):
        for j in range(i + min_points, levels.size + 1):
            xs, ys = levels[i:j], means[i:j]
            f = fit_linear(xs, ys)
            if not f.ok or not (f.r2 >= r2_min) or f.p("slope") == 0:
                continue
            dev = np.abs(ys - f.predict(xs)) / np.maximum(np.abs(ys), 1e-12)
            if dev.max() <= dev_max and (j - i) > best[2]:
                best = (float(xs[0]), float(xs[-1]), j - i)
    return best


@dataclass
class FiguresOfMerit:
    sensitivity: float = NAN
    sensitivity_se: float = NAN
    intercept: float = NAN
    r2: float = NAN
    sigma: float = NAN
    sigma_source: str = ""
    lod: float = NAN
    loq: float = NAN
    range_low: float = NAN
    range_high: float = NAN
    n_range: int = 0
    n_points: int = 0
    fit: Optional[ModelFit] = None
    warnings: list[str] = field(default_factory=list)


def figures_of_merit(x, y, blank: Optional[Sequence[float]] = None, k_lod: float = 3.0, k_loq: float = 10.0,
                     sigma_from: str = "auto", restrict_to_range: bool = True, r2_min: float = 0.99,
                     dev_max: float = 0.10) -> FiguresOfMerit:
    """Sensitivity, LOD, LOQ and linear range from a calibration.

    ``sigma_from``: ``"blank"`` (SD of blank responses), ``"residual"`` (SD of the linear fit's residuals) or
    ``"auto"`` (the blank if at least 3 blank values are given, else the residuals).  The sensitivity is the slope
    of the linear part (the detected linear range when ``restrict_to_range``).
    """
    x, y = _clean(x, y)
    out = FiguresOfMerit(n_points=len(x))
    if len(np.unique(x)) < 2:
        out.warnings.append("A calibration needs at least two different concentrations.")
        return out
    lo, hi, nlev = linear_range(x, y, r2_min=r2_min, dev_max=dev_max)
    out.range_low, out.range_high, out.n_range = lo, hi, nlev
    sel = (x >= lo) & (x <= hi) if (restrict_to_range and nlev) else np.ones(len(x), bool)
    if restrict_to_range and not nlev:
        out.warnings.append("No linear range met the criteria (R² ≥ %.3g, deviation ≤ %.0f %%); using all points." % (r2_min, dev_max * 100))
    f = fit_linear(x[sel], y[sel])
    out.fit = f
    if not f.ok:
        out.warnings.append(f.message)
        return out
    out.sensitivity, out.sensitivity_se = f.p("slope"), f.se("slope")
    out.intercept, out.r2 = f.p("intercept"), f.r2
    blank = np.asarray([b for b in (blank if blank is not None else []) if np.isfinite(b)], float)
    use_blank = sigma_from == "blank" or (sigma_from == "auto" and blank.size >= 3)
    if use_blank:
        if blank.size < 2:
            out.warnings.append("Need at least two blank measurements for a blank-based σ.")
        else:
            out.sigma, out.sigma_source = float(np.std(blank, ddof=1)), f"blank (n = {blank.size})"
    if not math.isfinite(out.sigma):
        n = int(sel.sum())
        if n > 2:
            out.sigma, out.sigma_source = float(np.sqrt(np.sum(f.residuals ** 2) / (n - 2))), "fit residuals"
    if math.isfinite(out.sigma) and out.sensitivity:
        out.lod = k_lod * out.sigma / abs(out.sensitivity)
        out.loq = k_loq * out.sigma / abs(out.sensitivity)
    elif not math.isfinite(out.sigma):
        out.warnings.append("σ could not be estimated (too few points): LOD / LOQ unavailable.")
    if out.sensitivity <= 0 and np.mean(y) > 0:
        out.warnings.append("The sensitivity is not positive.")
    return out


# --------------------------------------------------------------------------- prediction

def predict_concentration(fit: ModelFit, y0: float, n_rep: int = 1) -> tuple[float, float]:
    """Concentration for a measured response ``y0`` and its standard uncertainty (NaN outside the model's range).

    Linear: the textbook inverse-prediction formula (Harris).  Other models: the analytic inverse, with the
    uncertainty propagated from the residual scatter through the local slope.
    """
    if not fit.ok or not math.isfinite(y0):
        return NAN, NAN
    n = len(fit.x)
    if fit.model == LINEAR:
        a, b = fit.p("intercept"), fit.p("slope")
        if b == 0:
            return NAN, NAN
        x0 = (y0 - a) / b
        if n > 2:
            sxx = float(np.sum((fit.x - fit.x.mean()) ** 2))
            s = math.sqrt(float(np.sum(fit.residuals ** 2)) / (n - 2))
            se = s / abs(b) * math.sqrt(1.0 / n_rep + 1.0 / n + (y0 - fit.y.mean()) ** 2 / (b ** 2 * sxx))
        else:
            se = NAN
        return float(x0), float(se)
    if fit.model == LOGLIN:
        a, b = fit.p("intercept"), fit.p("slope")
        x0 = 10 ** ((y0 - a) / b) if b else NAN
    elif fit.model == MICHAELIS:
        ymax, K = fit.p("ymax"), fit.p("K")
        x0 = K * y0 / (ymax - y0) if (ymax - y0) * ymax > 0 and y0 * ymax >= 0 else NAN
    elif fit.model == HILL:
        ymax, K, nn = fit.p("ymax"), fit.p("K"), fit.p("n")
        r = y0 / (ymax - y0) if (ymax - y0) != 0 else NAN
        x0 = K * r ** (1.0 / nn) if r == r and r > 0 else NAN
    else:
        return NAN, NAN
    if not math.isfinite(x0):
        return NAN, NAN
    h = max(abs(x0) * 1e-4, 1e-12)
    slope = (fit.predict(x0 + h) - fit.predict(x0 - h)) / (2 * h)
    se = (fit.rmse * math.sqrt(n / max(n - len(fit.params), 1)) / abs(slope)) if slope else NAN
    return float(x0), float(se)



# --------------------------------------------------------------------------- diagnostics and intervals

@dataclass
class PointDiagnostics:
    """How much each standard shapes a straight-line calibration (linear, or log-linear in log10 of the concentration)."""
    model: str
    leverage: np.ndarray           # h_i: how far a point's x is from the others (the sum is 2, the number of parameters)
    studentized: np.ndarray        # externally studentized residual: the residual in units of the SD of a fit without that point
    cooks: np.ndarray              # Cook's distance: how far deleting the point moves the fitted line
    outlier_limit: float           # |studentized| beyond this is an outlier (Bonferroni-corrected, 5 % for the whole set)
    outliers: list[int] = field(default_factory=list)
    influential: list[int] = field(default_factory=list)
    dof: int = 0

    @property
    def flagged(self) -> list[int]:
        return sorted(set(self.outliers) | set(self.influential))

    def reason(self, i: int) -> str:
        why = []
        if i in self.outliers:
            why.append(f"far from the line (studentized residual {self.studentized[i]:+.1f}, limit ±{self.outlier_limit:.1f})")
        if i in self.influential:
            why.append(f"moves the line a lot (Cook's distance {self.cooks[i]:.2f})")
        return "; ".join(why)


def diagnostics(fit: ModelFit, alpha: float = 0.05, cooks_limit: float = 1.0, min_residual: float = 0.0) -> Optional[PointDiagnostics]:
    """Leverage, studentized residuals and Cook's distance of a linear or log-linear calibration; None for any other model.

    A point is an *outlier* when its externally studentized residual is beyond the two-sided limit of a t distribution with
    n − 3 degrees of freedom at ``alpha``/n (a Bonferroni correction, so a clean calibration is wrongly flagged in about 5 % of
    cases at most, however many standards it has) and *influential* when Cook's distance exceeds ``cooks_limit``.  Needs four
    points or more; with fewer there is nothing to compare a point against.

    ``min_residual`` (in the unit of y) is the smallest distance from the line that matters in practice: a point closer than that
    is never flagged, however many noise standard deviations it is.  Very quiet data otherwise flag deviations far smaller than
    anything the measurement is used to resolve.
    """
    if not fit.ok or fit.model not in (LINEAR, LOGLIN):
        return None
    x = np.log10(fit.x) if fit.model == LOGLIN else np.asarray(fit.x, float)
    n, p = len(x), 2
    if n < p + 2 or np.ptp(x) == 0:
        return None
    design = np.column_stack([np.ones(n), x])
    h = np.einsum("ij,jk,ik->i", design, np.linalg.inv(design.T @ design), design)
    e = np.asarray(fit.residuals, float)
    dof = n - p
    sse = float(np.sum(e ** 2))
    limit = float(stats.t.ppf(1.0 - alpha / (2.0 * n), dof - 1))
    if sse <= 1e-300:                                           # a perfect fit: nothing deviates, nothing to flag
        zeros = np.zeros(n)
        return PointDiagnostics(fit.model, h, zeros, zeros.copy(), limit, dof=dof)
    room = np.maximum(1.0 - h, 1e-12)
    s2 = sse / dof
    s2_without = np.maximum((sse - e ** 2 / room) / (dof - 1), 1e-300)
    studentized = e / np.sqrt(s2_without * room)
    cooks = (e ** 2 / (s2 * room ** 2)) * h / p
    return PointDiagnostics(fit.model, h, studentized, cooks, limit,
                            outliers=[int(i) for i in np.flatnonzero((np.abs(studentized) > limit) & (np.abs(e) >= min_residual))],
                            influential=[int(i) for i in np.flatnonzero((cooks > cooks_limit) & (np.abs(e) >= min_residual))], dof=dof)


@dataclass
class ConcInterval:
    """A concentration read off a calibration with its confidence interval."""
    x: float = NAN
    lo: float = NAN
    hi: float = NAN
    level: float = 0.95
    method: str = ""

    @property
    def ok(self) -> bool:
        return math.isfinite(self.lo) and math.isfinite(self.hi)


def prediction_interval(fit: ModelFit, y0: float, n_rep: int = 1, level: float = 0.95) -> ConcInterval:
    """The concentration for a response ``y0`` (mean of ``n_rep`` readings) with a ``level`` confidence interval.

    Linear and log-linear calibrations: the interval is where the calibration line stays within the ``level`` prediction band of
    the response (Fieller's solution), so it is exact for the straight-line model and asymmetric when the line is poorly
    determined; for a log-linear fit it is computed in log10(x) and transformed back.  If the slope is not distinguishable from
    zero at this level the concentration cannot be bounded and the interval is empty.  Saturating models (Michaelis–Menten, Hill)
    use x ± t·SE from :func:`predict_concentration`, which is approximate.
    """
    out = ConcInterval(level=level)
    if not fit.ok or not math.isfinite(y0):
        return out
    n = len(fit.x)
    x0, se = predict_concentration(fit, y0, n_rep)
    if not math.isfinite(x0):
        return out
    out.x = x0
    if fit.model in (LINEAR, LOGLIN):
        if n < 3:
            return out
        xs = np.log10(fit.x) if fit.model == LOGLIN else np.asarray(fit.x, float)
        b = fit.p("slope")
        xbar, ybar = float(xs.mean()), float(np.mean(fit.y))
        sxx = float(np.sum((xs - xbar) ** 2))
        s2 = float(np.sum(fit.residuals ** 2)) / (n - 2)
        t2s2 = float(stats.t.ppf(0.5 + level / 2.0, n - 2)) ** 2 * s2
        g, c0, d = t2s2 / sxx, t2s2 * (1.0 / n_rep + 1.0 / n), y0 - ybar
        out.method = f"inverse of the {level * 100:g} % prediction band"
        if b * b <= g:
            return out                                            # the slope is not significant: no finite interval
        root = math.sqrt(max(g * d * d + c0 * (b * b - g), 0.0))
        u = sorted(((b * d - root) / (b * b - g), (b * d + root) / (b * b - g)))
        lo, hi = xbar + u[0], xbar + u[1]
        out.lo, out.hi = (10.0 ** lo, 10.0 ** hi) if fit.model == LOGLIN else (lo, hi)
        return out
    if not math.isfinite(se):
        return out
    dof = max(n - len(fit.params), 1)
    half = float(stats.t.ppf(0.5 + level / 2.0, dof)) * se
    out.lo, out.hi = max(x0 - half, 0.0), x0 + half
    out.method = f"x ± t·SE ({level * 100:g} %, approximate)"
    return out


def replicate_summary(x, y) -> list[tuple[float, float, float, int]]:
    """(concentration, mean, sd, n) for every distinct concentration (sd is NaN for n = 1)."""
    x, y = _clean(x, y)
    out = []
    for c in np.unique(x):
        v = y[x == c]
        out.append((float(c), float(v.mean()), float(v.std(ddof=1)) if v.size > 1 else NAN, int(v.size)))
    return out


def nernst_slope(z: int = 1, temp_c: float = 25.0) -> float:
    """Theoretical Nernstian slope in mV per decade for a species of charge ``z`` at ``temp_c``."""
    return 1000.0 * math.log(10) * 8.314462618 * (temp_c + 273.15) / (abs(z) * 96485.33212)
