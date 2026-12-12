"""Conditional variance for zero-mean returns, computed after each observation.
Pre-event reading: local Quant 2, Udemy Time Series Analysis in Python 77/94,
https://arch.readthedocs.io/en/stable/univariate/univariate_volatility_modeling.html
"""

import math
from statistics import fmean

from .indicators import rolling_std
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


def volatility_test(prices, train, window=20, decay=0.94, fit=True, alpha=0.05, beta=0.90):
    """Hold out every return after train. Compare next-interval squared log return errors."""
    xs = returns(prices, log=True)
    if type(train) is not int or type(window) is not int or not 2 <= window <= train < len(xs):
        raise ValueError("need 2 <= window <= train < number of returns")
    initial = fmean(r * r for r in xs[:train])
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
        errors = [path[i - 1] - xs[i] ** 2 for i in range(train, len(xs))]
        scores[key] = {
            "rmse": math.sqrt(fmean(e * e for e in errors)),
            "mae": fmean(map(abs, errors)),
            "next_sigma": math.sqrt(path[-1]),
        }
    return {
        "train": train,
        "test": len(xs) - train,
        "scores": scores,
        "garch": {"omega": omega, "alpha": alpha, "beta": beta, "fitted": fit},
    }
