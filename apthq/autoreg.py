"""Conditional least squares and exact OU transitions on equally spaced data.

Background reading via locally archived Udemy course 1422920 sections 15–18 and 24
and kaist/lect/docs/quant/02_statistics_and_timeseries.md (AR and OU).
Two-stage MA approximation inspired by Hannan and Rissanen (1982),
https://doi.org/10.1093/biomet/69.1.81 . All implementations are independent.
Public diagnostics consulted online:
https://otexts.com/fpp3/arima.html and https://otexts.com/fpp3/toolbox.html
https://www.statsmodels.org/stable/generated/statsmodels.stats.diagnostic.acorr_ljungbox.html
"""

import math
import random
from statistics import fmean, stdev

from .forecast import interval_score, loss_table
from .metrics import _numbers
from .volatility import _ts_acf, _ts_confidence


def _ar_order(value, low, high):
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f"expected an integer from {low} to {high}")
    return value


def difference(values, d=1):
    """Successive differences; d=0 copies the input."""
    _ar_order(d, 0, 2)
    if not isinstance(values, (list, tuple)) or len(values) > 50000:
        raise ValueError("need an ordered vector of up to 50000 observations")
    seq = _numbers(values, d + 1)
    for _ in range(d):
        seq = _numbers([b - a for a, b in zip(seq, seq[1:])])
    return seq


def _ar_dot(a, b):
    return math.fsum(x * y for x, y in zip(a, b))


def _ar_regress(values, p, innovations=None, q=0):
    """Fit centered, column-scaled OLS by twice-orthogonalized Gram-Schmidt QR."""
    start = p if not q else len(values) - len(innovations) + q
    n = len(values) - start
    size = p + q
    if n <= size + 1:
        raise ValueError("insufficient data for positive residual degrees of freedom")
    if size * size * n > 5000000:
        raise ValueError("reduce the fitting window or order (rows × order² <= 5M)")
    target = values[start:]
    columns = [values[start - j : len(values) - j] for j in range(1, p + 1)]
    if q:
        columns += [innovations[q - j : len(innovations) - j] for j in range(1, q + 1)]
    center = math.fsum(target) / n
    response = [y - center for y in target]
    means, scales, basis, projections = [], [], [], []
    r = [[0.0] * size for _ in range(size)]
    for j, column in enumerate(columns):
        mean = math.fsum(column) / n
        centered = [x - mean for x in column]
        scale = max(map(abs, centered))
        if scale == 0 or min(column) == max(column):
            raise ValueError("constant lag column")
        vec = [x / scale for x in centered]
        initial = math.sqrt(_ar_dot(vec, vec))
        for _ in range(2):
            for i, direction in enumerate(basis):
                projection = _ar_dot(direction, vec)
                r[i][j] += projection
                vec = [x - projection * u for x, u in zip(vec, direction)]
        norm = math.sqrt(_ar_dot(vec, vec))
        if norm <= initial * 1e-10:
            raise ValueError("ill-conditioned lag matrix, reduce model order")
        r[j][j] = norm
        direction = [x / norm for x in vec]
        basis.append(direction)
        projections.append(_ar_dot(direction, response))
        means.append(mean)
        scales.append(scale)
    slopes = [0.0] * size
    for j in reversed(range(size)):
        slopes[j] = (projections[j] - _ar_dot(r[j], slopes)) / r[j][j]
    slopes = [a / b for a, b in zip(slopes, scales)]
    intercept = center - _ar_dot(slopes, means)
    residuals = response
    for b, col, m in zip(slopes, columns, means):
        residuals = [v - b * (x - m) for v, x in zip(residuals, col)]
    sd = math.sqrt(_ar_dot(residuals, residuals) / (n - size - 1))
    _numbers([intercept, sd, *slopes])
    return {
        "intercept": intercept,
        "ar": slopes[:p],
        "ma": slopes[p:],
        "nobs": n,
        "innovation_sd": sd,
        "residuals": residuals,
    }


def ar_fit(values, p=1):
    """Fit y[t] to a constant and p lagged values. Coefficients start with lag 1."""
    return _ar_regress(difference(values, 0), _ar_order(p, 0, 12))


def _ar_model(values, p, d, q):
    _ar_order(p, 0, 12)
    _ar_order(q, 0, 12 - p)
    data = difference(values, d)
    if q:
        # The first-stage AR must lengthen with the sample, or a strong MA root is
        # truncated and its coefficient shrinks. The caps keep the regression feasible.
        n = max(len(data), 1)
        long = min(round(10 * math.log10(n)), n // 4, math.isqrt(5000000 // n))
        preliminary = _ar_regress(data, max(5, p + q + 2, long))
        model = _ar_regress(data, p, preliminary["residuals"], q)
    else:
        model = _ar_regress(data, p)
    return {**model, "p": p, "d": d, "q": q}, data


def _ar_schur(coefficients):
    """Reverse Levinson recursion for 1 - sum a[j]*L**(j+1)."""
    coeffs = list(coefficients)
    reflections = []
    while coeffs:
        k = coeffs.pop()
        reflections.append(k)
        if abs(k) >= 1:
            return False, reflections
        coeffs = [(a + k * b) / ((1 - k) * (1 + k)) for a, b in zip(coeffs, reversed(coeffs))]
    return True, reflections


def _ar_chisq_tail(value, df):
    """Integer-df chi-square survival via the upper gamma recurrence."""
    x = value / 2
    if not x:
        return 1.0
    half = 0.5 if df % 2 else 1.0
    tail = math.erfc(math.sqrt(x)) if df % 2 else math.exp(-x)
    while 2 * half < df:
        tail += math.exp(half * math.log(x) - x - math.lgamma(half + 1))
        half += 1
    return min(tail, 1.0)


def arima_diagnostics(ar, ma, residuals, lags=10):
    """AR stationarity and MA invertibility after differencing, plus Ljung-Box."""
    if len(ar) + len(ma) > 12 or len(residuals) > 50000:
        raise ValueError("limit combined order 12 and 50000 residuals")
    stable, ar_checks = _ar_schur(_numbers(ar, 0))
    invertible, ma_checks = _ar_schur([-x for x in _numbers(ma, 0)])
    xs = _numbers(residuals)
    acf = _ts_acf(xs, lags)
    n = len(xs)
    df = len(acf) - len(ar) - len(ma)
    q_stat = None
    if acf and acf[0] is not None:
        q_stat = n * (n + 2) * math.fsum(r * r / (n - k) for k, r in enumerate(acf, 1))
    return {
        "ar_stable": stable,
        "ma_invertible": invertible,
        "ar_reflections": ar_checks,
        "ma_reflections": ma_checks,
        "residual_acf": acf,
        "ljung_box": {
            "lags": len(acf),
            "statistic": q_stat,
            "df": df,
            "pvalue": _ar_chisq_tail(q_stat, df) if df > 0 and q_stat is not None else None,
        },
    }


def _ar_predict(model, data, errors, levels, steps):
    z = data[-model["p"] :] if model["p"] else []
    innovations = errors[-model["q"] :] if model["q"] else []
    forecast = []
    for _ in range(steps):
        value = (
            model["intercept"]
            + _ar_dot(model["ar"], reversed(z))
            + _ar_dot(model["ma"], reversed(innovations))
        )
        z.append(value)
        innovations.append(0.0)
        for j in reversed(range(model["d"])):
            levels[j] += value
            value = levels[j]
        forecast.append(value)
    return _numbers(forecast)


def _ar_widths(model, steps, confidence):
    """Impulse response of MA(L) / (AR(L)*(1-L)^d), in original units."""
    scale = _ts_confidence(confidence) * model["innovation_sd"]
    psi = [1.0]
    for j in range(1, steps):
        theta = model["ma"][j - 1] if j <= model["q"] else 0.0
        psi.append(theta + _ar_dot(model["ar"], reversed(psi)))
    for _ in range(model["d"]):
        for j in range(1, steps):
            psi[j] += psi[j - 1]
    widths = []
    norm = 0
    for value in psi:
        norm = math.hypot(norm, value)
        widths.append(scale * norm)
    return _numbers(widths)


def arima_forecast(values, p=1, d=0, q=0, steps=1, confidence=0.95, lags=10):
    """Conditional forecasts with Gaussian intervals and unconstrained fit diagnostics."""
    _ar_order(steps, 1, 512)
    model, data = _ar_model(values, p, d, q)
    errors = model.pop("residuals")
    levels = [difference(values, i)[-1] for i in range(d)]
    forecast = _ar_predict(model, data, errors, levels, steps)
    widths = _ar_widths(model, steps, confidence)
    return {
        **model,
        "forecast": forecast,
        "confidence": confidence,
        "lower": _numbers(x - w for x, w in zip(forecast, widths)),
        "upper": _numbers(x + w for x, w in zip(forecast, widths)),
        "diagnostics": arima_diagnostics(model["ar"], model["ma"], errors, lags),
    }


def arima_test(
    values, train, p=1, d=0, q=0, lags=10, confidence=0.95, horizon=1, details=False
):
    """Fixed training fit, rolling origins. Forecast h ahead, then reveal one point."""
    xs = difference(values, 0)
    _ar_order(horizon, 1, 512)
    _ar_order(train, 3, len(xs) - horizon)
    _ar_order(p, 0, 12)
    _ar_order(q, 0, 12 - p)
    n = len(xs) - train - horizon + 1
    if n * horizon * (1 + p + q) > 3000000:
        raise ValueError("limit origins × horizon × (1+p+q) to 3M")
    model, data = _ar_model(xs[:train], p, d, q)
    errors = model.pop("residuals")
    checks = arima_diagnostics(model["ar"], model["ma"], errors, lags)
    width = _ar_widths(model, horizon, confidence)[-1]
    z = _ts_confidence(confidence)
    train_changes = difference(xs[:train])
    rw = math.sqrt(horizon * fmean(v * v for v in train_changes))
    drift = stdev(train_changes) * math.sqrt(horizon * (1 + horizon / (train - 1)))
    mean = stdev(xs[:train]) * math.sqrt(1 + 1 / train)
    half = {"arima": width, "naive": z * rw, "drift": z * drift, "mean": z * mean}
    _numbers(half.values())
    predictions = {name: [] for name in half}
    running_mean = fmean(xs[:train])
    for t in range(train, len(xs) - horizon + 1):
        levels = [xs[t - 1], xs[t - 1] - xs[t - 2]][:d]
        path = _ar_predict(model, data, errors, levels, horizon)
        predictions["arima"].append(path[-1])
        predictions["naive"].append(xs[t - 1])
        predictions["drift"].append(xs[t - 1] + horizon * (xs[t - 1] - xs[0]) / (t - 1))
        predictions["mean"].append(running_mean)
        # Only the next observation is available to the next origin.
        errors.append(xs[t] - path[0])
        data.append(difference(xs[t - d : t + 1], d)[-1])
        running_mean += (xs[t] - running_mean) / (t + 1)
    actual = xs[train + horizon - 1 :]
    scores = {}
    for name, estimates in predictions.items():
        e = _numbers(y - yhat for y, yhat in zip(actual, estimates))
        covered = sum(abs(v) <= half[name] for v in e)
        scores[name] = {
            "rmse": math.sqrt(fmean(_numbers(v * v for v in e))),
            "mae": fmean(map(abs, e)),
            "coverage": covered / n,
            "covered": covered,
            "interval_score": fmean(
                interval_score(y, point - half[name], point + half[name], 1 - confidence)
                for y, point in zip(actual, estimates)
            ),
            "half_width": half[name],
            "first_forecast": estimates[0],
            "last_forecast": estimates[-1],
        }
    # Fix empirical h-step change quantiles using only training targets.
    baseline = None
    if train > horizon:
        diffs = sorted(xs[i] - xs[i - horizon] for i in range(horizon, train))
        k = int((1 - confidence) * len(diffs) / 2)
        low, high = diffs[k], diffs[-1 - k]
        errors = [y - pred for y, pred in zip(actual, predictions["naive"])]
        baseline = dict(
            lower_offset=low,
            upper_offset=high,
            training_count=len(diffs),
            coverage=sum(low <= e <= high for e in errors) / n,
            interval_score=fmean(interval_score(e, low, high, 1 - confidence) for e in errors),
        )
    extra = {}
    if details:
        rows = [
            dict(
                asset="series",
                decision=train + i - 1,
                horizon=horizon,
                target_end=train + i + horizon - 1,
                available_at=train + i + horizon - 1,
                actual=y,
                prediction=predictions["arima"][i],
                reference=predictions["naive"][i],
                candidate_id="arima",
                fit_id="train-" + str(train),
                fold=0,
            )
            for i, y in enumerate(actual)
        ]
        extra["losses"] = loss_table(rows, len(xs) - 1, lags=horizon - 1)
    return {
        **extra,
        "interval_baselines": {"empirical": baseline},
        "train": train,
        "test": n,
        "horizon": horizon,
        "confidence": confidence,
        "model": model,
        "diagnostics": checks,
        "scores": scores,
    }


def ou_fit(values, dt=1.0):
    """Map a fitted AR(1) with 0 < phi < 1 to continuous-time OU parameters."""
    if _numbers([dt])[0] <= 0:
        raise ValueError("need positive time step")
    fit = ar_fit(values)
    phi = fit["ar"][0]
    if not 1e-12 < phi < 1 - 1e-12:
        raise ValueError("OU requires a positive mean-reverting AR coefficient below one")
    kappa = -math.log(phi) / dt
    if not 0 < kappa < math.inf:
        raise ValueError("rescale the time step")
    stationary = fit["innovation_sd"] / math.sqrt((1 - phi) * (1 + phi))
    result = {
        "phi": phi,
        "kappa": kappa,
        "mean": fit["intercept"] / (1 - phi),
        "innovation_sd": fit["innovation_sd"],
        "stationary_sd": stationary,
        "sigma": stationary * math.sqrt(2 * kappa),
        "half_life": math.log(2) / kappa,
    }
    _numbers(result.values())
    return result


def ou_path(start, mean, kappa, sigma, steps=100, dt=1.0, seed=42):
    """Sample an exact Gaussian OU transition on each step, including start at index 0."""
    _ar_order(steps, 0, 50000)
    _numbers([start, mean, kappa, sigma, dt])
    if min(dt, kappa) <= 0 or sigma < 0 or type(seed) is not int:
        raise ValueError("need positive dt and kappa, nonnegative sigma, integer seed")
    rng = random.Random(seed)
    decay = math.exp(-kappa * dt)
    noise = sigma * math.sqrt(-math.expm1(-2 * kappa * dt) / (2 * kappa))
    path = [start]
    for _ in range(steps):
        path.append(mean + (path[-1] - mean) * decay + noise * rng.gauss(0, 1))
    return _numbers(path)


def ou_sensitivity(values, windows, dt=1.0, confidence=0.95):
    """Expanding trailing-window comparisons and descriptive OLS Wald bands.

    The Gaussian approximation is unreliable close to a unit root. Open half-life
    endpoints are reported as None, never silently clipped into the OU domain.
    """
    xs = difference(values, 0)
    if (
        _numbers([dt])[0] <= 0
        or not isinstance(windows, (list, tuple))
        or not 1 <= len(windows) <= 24
    ):
        raise ValueError("positive dt and 1..24 window lengths required")
    z = _ts_confidence(confidence)
    rows = []
    for w in windows:
        _ar_order(w, 4, len(xs))
        sample = xs[-w:]
        lagged = sample[:-1]
        if max(lagged) == min(lagged):
            rows.append(
                {"window": w, "status": "constant_lags", "phi": None, "half_life": None}
            )
            continue
        fit = ar_fit(sample)
        phi = fit["ar"][0]
        center = fmean(lagged)
        se = fit["innovation_sd"] / math.sqrt(math.fsum((v - center) ** 2 for v in lagged))
        lower, upper = _numbers([phi - z * se, phi + z * se])

        def half_life(coef):
            return dt * math.log(0.5) / math.log(coef) if 1e-12 < coef < 1 - 1e-12 else None

        estimate = half_life(phi)
        rows.append(
            {
                "window": w,
                "status": "ok" if estimate is not None else "outside_ou_domain",
                "phi": phi,
                "phi_se": se,
                "phi_interval": [lower, upper],
                "half_life": estimate,
                "half_life_interval": [half_life(lower), half_life(upper)]
                if estimate is not None
                else None,
                "near_unit": abs(phi - 1) <= 0.02 or lower <= 1 <= upper,
                "unit_root_in_interval": lower <= 1 <= upper,
            }
        )
    return {"dt": dt, "confidence": confidence, "windows": rows}
