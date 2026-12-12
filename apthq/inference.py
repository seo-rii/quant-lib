"""Newey-West inference for a mean on a regular row clock.
Online source https://www.nber.org/papers/t0055. No small-sample correction.
"""

import math
from statistics import NormalDist, fmean

from .metrics import _numbers


def hac_mean(values, lags=0, confidence=0.95, benchmark=None):
    """Bartlett HAC for a mean or paired mean difference, preserving missing row positions."""
    if type(lags) is not int or lags < 0 or (lags + 1) * len(values) > 5000000:
        raise ValueError("use nonnegative lags within 5M row-lag products")
    if not 0 < _numbers([confidence])[0] < 1:
        raise ValueError("confidence in (0,1) required")
    if benchmark is None:
        benchmark = [0] * len(values)
    if len(values) != len(benchmark):
        raise ValueError("align paired values on the same clock")
    xs = []
    for x, y in zip(values, benchmark):
        if x is None or y is None:
            xs.append(None)
        else:
            _numbers([x, y])
            xs.append(x - y)
    live = [x for x in xs if x is not None]
    n = len(live)
    mean = fmean(live) if n else None
    out = {
        "mean": mean,
        "nobs": n,
        "excluded": len(xs) - n,
        "lags": lags,
        "confidence": confidence,
        "se": None,
        "interval": None,
        "kernel": "bartlett",
        "status": "insufficient",
    }
    if n < 2 or lags >= n:
        return out
    if max(live) == min(live):
        return dict(out, status="constant", se=0.0)
    z = [x - mean if x is not None else 0 for x in xs]
    variance = math.fsum(v * v for v in z)
    for k in range(1, lags + 1):
        variance += (
            2 * (1 - k / (lags + 1)) * math.fsum(z[i] * z[i - k] for i in range(k, len(z)))
        )
    se = math.sqrt(max(0, variance)) / n
    margin = -NormalDist().inv_cdf((1 - confidence) / 2) * se
    return dict(out, status="ok", se=se, interval=[mean - margin, mean + margin])


def neutralize(scores, groups=None, styles=None):
    """One cross-section. Remove group means and then style exposures via QR."""
    n = len(scores)
    if not 1 <= n <= 2048:
        raise ValueError("use 1..2048 assets")
    if groups is None:
        groups = [0] * n
    if styles is None:
        styles = [[] for _ in scores]
    if (
        len(groups) != n
        or len(styles) != n
        or any(len(r) != len(styles[0]) for r in styles)
        or len(styles[0]) > 16
    ):
        raise ValueError("align groups and a rectangular asset by style matrix")
    keep = [i for i, x in enumerate(scores) if x is not None]
    if not keep:
        return list(scores)
    by_group = {}
    for i in keep:
        by_group.setdefault(groups[i], []).append(i)
    if len(styles[0]) and len(keep) <= len(by_group) + len(styles[0]):
        raise ValueError("insufficient residual degrees of freedom")

    def within(row):
        result = [0.0] * n
        for indices in by_group.values():
            avg = fmean(_numbers([row[i] for i in indices]))
            for i in indices:
                result[i] = row[i] - avg
        return result

    basis = []

    def remove(row):
        for _ in range(2):
            for vector in basis:
                dot = math.fsum(x * y for x, y in zip(row, vector))
                row = [x - dot * y for x, y in zip(row, vector)]
        return row

    for col in zip(*styles):
        x = within(col)
        scale = math.hypot(*x)
        y = remove(x)
        size = math.hypot(*y)
        if size <= scale * 1e-10:
            raise ValueError("rank-deficient style matrix after group demeaning")
        basis.append([v / size for v in y])
    residual = remove(within(scores))
    return [None if x is None else residual[i] for i, x in enumerate(scores)]
