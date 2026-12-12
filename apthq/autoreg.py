"""Conditional least squares and exact OU transitions on equally spaced data.

Background reading via locally archived Udemy course 1422920 sections 15–18 and 24
and kaist/lect/docs/quant/02_statistics_and_timeseries.md (AR and OU).
Two-stage MA approximation inspired by Hannan and Rissanen (1982),
https://doi.org/10.1093/biomet/69.1.81 . All implementations are independent.
"""

import math
import random

from .metrics import _numbers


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


def arima_forecast(values, p=1, d=0, q=0, steps=1):
    """Nonseasonal point forecasts. For q>0 use a two-stage residual regression."""
    _ar_order(p, 0, 12)
    _ar_order(q, 0, 12 - p)
    _ar_order(steps, 1, 512)
    data = difference(values, d)
    # Last observed level of each lower-order series for undoing differences.
    levels = [difference(values, i)[-1] for i in range(d)]
    if q:
        preliminary_order = max(5, p + q + 2)
        innovations = _ar_regress(data, preliminary_order)["residuals"]
        model = _ar_regress(data, p, innovations, q)
    else:
        model = _ar_regress(data, p)
    errors = model.pop("residuals")
    forecast = []
    for _ in range(steps):
        value = (
            model["intercept"]
            + _ar_dot(model["ar"], reversed(data))
            + _ar_dot(model["ma"], reversed(errors))
        )
        data.append(value)
        errors.append(0.0)
        for j in reversed(range(d)):
            levels[j] += value
            value = levels[j]
        forecast.append(value)
    return {**model, "p": p, "d": d, "q": q, "forecast": _numbers(forecast)}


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
