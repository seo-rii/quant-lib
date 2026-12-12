"""Conditional variance for zero-mean returns, computed after each observation.
QLIKE and proxy error, online preparation reading:
https://public.econ.duke.edu/~ap172/Patton_vol_proxies_JoE_2011.pdf
Residual diagnostics: https://otexts.com/fpp3/toolbox.html
References: local Quant 2, Udemy Time Series Analysis in Python 77/94,
https://arch.readthedocs.io/en/stable/univariate/univariate_volatility_modeling.html
Range estimators use the standard forms of Parkinson (1980), Garman and Klass (1980),
Rogers and Satchell (1991) and Yang and Zhang (2000), located by web search:
https://econpapers.repec.org/RePEc:ucp:jnlbus:v:73:y:2000:i:3:p:477-91
"""

import math
from statistics import NormalDist, fmean

from .indicators import RollingStats, rolling_std
from .metrics import _numbers, returns


def _vol_path(changes, initial, omega, alpha, beta):
    if min(_numbers([initial, omega, alpha, beta])) < 0:
        raise ValueError("expected nonnegative variance parameters")
    current = initial
    path = []
    for r in _numbers(changes):
        current = omega + alpha * r * r + beta * current
        if not math.isfinite(current):
            raise ValueError("variance overflow")
        path.append(current)
    return path


def ewma_variance(changes, initial, decay=0.94):
    """Output t forecasts variance at t+1 using the return at t."""
    if not 0 <= decay < 1:
        raise ValueError("decay in [0,1) required")
    return _vol_path(changes, initial, 0.0, 1 - decay, decay)


def garch_variance(changes, initial, omega, alpha=0.05, beta=0.90):
    """Stationary GARCH(1,1). Provide residuals for a nonzero conditional mean."""
    if alpha + beta >= 1 or omega <= 0:
        raise ValueError("positive omega and alpha+beta < 1 required")
    return _vol_path(changes, initial, omega, alpha, beta)


def fit_garch(changes):
    """Variance-targeted grid minimizing Gaussian negative log likelihood on training data."""
    xs = _numbers(changes, 3)
    initial = fmean(x * x for x in xs)
    if initial <= 0:
        raise ValueError("at least one nonzero training return required")
    best = None
    for alpha in (0.02, 0.05, 0.10, 0.15, 0.20):
        for persistence in (0.75, 0.90, 0.95, 0.98, 0.995):
            omega = (1 - persistence) * initial
            beta = persistence - alpha
            path = garch_variance(xs, initial, omega, alpha, beta)
            loss = fmean(math.log(h) + r * r / h for r, h in zip(xs, [initial] + path[:-1]))
            if best is None or loss < best["loss"]:
                best = {
                    "alpha": alpha,
                    "beta": beta,
                    "omega": omega,
                    "initial": initial,
                    "next_variance": path[-1],
                    "loss": loss,
                }
    return best


def _ts_acf(values, lags):
    """Sample ACF, lags 1..min(lags,n-1). Flat series have undefined correlations."""
    if type(lags) is not int or not 1 <= lags <= 60:
        raise ValueError("lags must be an integer from 1 to 60")
    n = len(values)
    count = min(lags, n - 1)
    low, high = min(values), max(values)
    if low == high:
        return [None] * count
    pivot = 0 if low < 0 < high else low
    scale = max(pivot - low, high - pivot)
    normalized = [(v - pivot) / scale for v in values]
    mean = fmean(normalized)
    centered = [x - mean for x in normalized]
    ss = math.fsum(x * x for x in centered)
    return [
        math.fsum(centered[i] * centered[i - k] for i in range(k, n)) / ss
        for k in range(1, count + 1)
    ]


def _ts_confidence(confidence):
    if not 0.5 < _numbers([confidence])[0] < 1:
        raise ValueError("confidence must be between 0.5 and 1")
    # Lower-tail evaluation avoids rounding (1 + confidence)/2 to 1.
    return -NormalDist().inv_cdf((1 - confidence) / 2)


def _variance_score(residuals, forecasts, floor, confidence):
    bounded = [max(h, floor) for h in forecasts]
    squares = _numbers(r * r for r in residuals)
    errors = [h - y for h, y in zip(forecasts, squares)]
    losses = _numbers(math.log(h) + y / h for h, y in zip(bounded, squares))
    z = _numbers(r / math.sqrt(h) for r, h in zip(residuals, bounded))
    threshold = NormalDist().inv_cdf(1 - confidence)
    exceedances = sum(x < threshold for x in z)
    n = len(z)
    return {
        "count": n,
        "rmse": math.sqrt(fmean(_numbers(e * e for e in errors))),
        "mae": fmean(map(abs, errors)),
        "qlike": fmean(losses),
        "floored": sum(h < floor for h in forecasts),
        "exceedances": exceedances,
        "exceedance_rate": exceedances / n,
        "expected_rate": 1 - confidence,
        "coverage_gap": (1 - exceedances / n) - confidence,
    }, z


def variance_diagnostics(
    residuals, forecasts, lags=10, confidence=0.95, subperiods=2, variance_floor=1e-12
):
    """Score already aligned one-period forecasts against held-out signed residuals.

    Forecast h[t] must be known before residual[t]. Zero realized variance is valid:
    QLIKE uses log(max(h, floor)) + r²/max(h, floor), omitting all proxy-only terms.
    """
    if type(subperiods) is not int or not 1 <= subperiods <= 12:
        raise ValueError("subperiods must be an integer from 1 to 12")
    _ts_confidence(confidence)
    if _numbers([variance_floor])[0] <= 0:
        raise ValueError("positive variance floor required")
    if not (len(residuals) == len(forecasts) <= 50000):
        raise ValueError("need matching input lengths up to 50000")
    residuals, forecasts = _numbers(residuals), _numbers(forecasts)
    if min(forecasts) < 0:
        raise ValueError("negative variance forecast")
    summary, z = _variance_score(residuals, forecasts, variance_floor, confidence)
    n = len(z)
    parts = min(n, subperiods)
    rows = []
    for part in range(parts):
        a, b = part * n // parts, (part + 1) * n // parts
        scores, _ = _variance_score(residuals[a:b], forecasts[a:b], variance_floor, confidence)
        rows.append({"start": a, "stop": b, **scores})
    return {
        **summary,
        "confidence": confidence,
        "variance_floor": variance_floor,
        "standardized_mean": fmean(z),
        "standardized_mean_square": fmean(v * v for v in z),
        "acf": _ts_acf(z, lags),
        "squared_acf": _ts_acf([v * v for v in z], lags),
        "subperiods": rows,
    }


def volatility_test(
    prices,
    train,
    window=20,
    decay=0.94,
    fit=True,
    alpha=0.05,
    beta=0.90,
    lags=10,
    confidence=0.95,
    subperiods=2,
    variance_floor=1e-12,
):
    """Hold out every return after train. Compare next-interval squared log return errors."""
    if len(prices) > 50001 or type(fit) is not bool:
        raise ValueError("limit 50000 intervals, fit must be boolean")
    xs = returns(prices, log=True)
    if type(train) is not int or type(window) is not int or not 2 <= window <= train < len(xs):
        raise ValueError("need 2 <= window <= train < number of returns")
    initial = fmean(r * r for r in xs[:train])
    if not initial:
        raise ValueError("training log returns cannot all be zero")
    if fit:
        model = fit_garch(xs[:train])
        alpha, beta = model["alpha"], model["beta"]
    omega = initial * (1 - alpha - beta)
    paths = {
        "rolling": [None if x is None else x * x for x in rolling_std(xs, window)],
        "ewma": ewma_variance(xs, initial, decay),
        "garch": garch_variance(xs, initial, omega, alpha, beta),
    }
    scores = {}
    for key, path in paths.items():
        scores[key] = variance_diagnostics(
            xs[train:], path[train - 1 : -1], lags, confidence, subperiods, variance_floor
        )
        scores[key]["next_sigma"] = math.sqrt(path[-1])
    return {
        "train": train,
        "test": len(xs) - train,
        "scores": scores,
        "garch": {"omega": omega, "alpha": alpha, "beta": beta, "fitted": fit},
    }


def range_variance(open, high, low, close, estimator="yang_zhang", window=20):
    """Per-bar log-return variance from completed OHLC bars. Output t uses bars up to t.

    parkinson, garman_klass and rogers_satchell average one term per bar and ignore
    gaps between bars. yang_zhang adds the close-to-open gap and needs window >= 2.
    """
    names = ("parkinson", "garman_klass", "rogers_satchell", "yang_zhang")
    if estimator not in names:
        raise ValueError("estimator must be one of " + ", ".join(names))
    least = 2 if estimator == "yang_zhang" else 1
    if type(window) is not int or window < least:
        raise ValueError("window must be an integer >= %d" % least)
    bars = list(zip(_numbers(open), _numbers(high), _numbers(low), _numbers(close)))
    if len({len(bars), len(open), len(high), len(low), len(close)}) != 1 or len(bars) > 50000:
        raise ValueError("need 1..50000 aligned bars")
    if any(lo <= 0 or lo > min(o, c) or hi < max(o, c) for o, hi, lo, c in bars):
        raise ValueError("need 0 < low <= open, close <= high")
    inside, gap, body = RollingStats(window), RollingStats(window), RollingStats(window)
    weight = 0.34 / (1.34 + (window + 1) / (window - 1)) if window > 1 else 0.0
    out, last = [], None
    for o, hi, lo, c in bars:
        span, move = math.log(hi / lo), math.log(c / o)
        if estimator == "parkinson":
            term = span * span / (4 * math.log(2))
        elif estimator == "garman_klass":
            term = 0.5 * span * span - (2 * math.log(2) - 1) * move * move
        else:
            term = math.log(hi / c) * math.log(hi / o) + math.log(lo / c) * math.log(lo / o)
        if estimator != "yang_zhang":
            ready = inside.update(term)
            out.append(None if ready is None else max(0.0, ready[0]))
        elif last is None:
            out.append(None)
        else:
            parts = inside.update(term), gap.update(math.log(o / last)), body.update(move)
            if parts[0] is None:
                out.append(None)
            else:
                unbias = window / (window - 1)
                out.append(
                    unbias * parts[1][1] ** 2
                    + weight * unbias * parts[2][1] ** 2
                    + (1 - weight) * max(0.0, parts[0][0])
                )
        last = c
    return out
