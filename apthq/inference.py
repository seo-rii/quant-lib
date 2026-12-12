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


def _neutral_center(values, partitions):
    """Subtract group means in local coordinates before restoring the row layout."""
    result = [0.0] * len(values)
    for indices in partitions:
        # A deterministic anchor keeps a large common offset out of the sum.
        group = _numbers([values[i] for i in indices])
        anchor = min(group)
        shifted = [x - anchor for x in group]
        try:
            mean = math.fsum(shifted) / len(group)
        except OverflowError as exc:
            raise ValueError("rescale large score or exposure values") from exc
        if not math.isfinite(mean):
            raise ValueError("rescale large score or exposure values")
        for i, x in zip(indices, shifted):
            result[i] = x - mean
        correction = math.fsum(result[i] for i in indices) / len(indices)
        for i in indices:
            result[i] -= correction
    return result


def _neutral_project(scores, groups=None, styles=None):
    keep = [i for i, x in enumerate(scores) if x is not None]
    by_group = {}
    for i in keep:
        by_group.setdefault(groups[i] if groups is not None else 0, []).append(i)
    partitions = list(by_group.values())
    dim = len(styles[0]) if styles is not None else 0
    if dim and keep and len(keep) <= len(partitions) + dim:
        raise ValueError("insufficient residual degrees of freedom")
    centered = _neutral_center(scores, partitions)
    norm = math.hypot(*centered)
    original = math.hypot(*(scores[i] for i in keep))
    if not math.isfinite(original):
        raise ValueError("score norm overflow")
    # Account for input quantization separately from QR roundoff. No constant
    # floor in score units, so rescaling a small genuine signal preserves it.
    rounding = 2 * math.hypot(*(math.ulp(scores[i]) for i in keep))
    tolerance = max(rounding, 1e-12 * norm)
    basis = []

    def remove(row):
        for _ in range(2):
            for vector in basis:
                dot = math.fsum(x * y for x, y in zip(row, vector))
                row = [x - dot * y for x, y in zip(row, vector)]
        return row

    if dim and keep:
        for col in zip(*styles):
            x = _neutral_center(col, partitions)
            scale = math.hypot(*x)
            y = remove(x)
            size = math.hypot(*y)
            noise = 2 * math.hypot(*(math.ulp(col[i]) for i in keep))
            if not math.isfinite(size) or size <= max(scale * 1e-10, noise):
                raise ValueError("rank-deficient style matrix after group demeaning")
            basis.append([v / size for v in y])
    residual = remove(centered)
    size = math.hypot(*residual)
    status = "ok"
    if not keep:
        status = "missing"
    elif norm <= tolerance:
        status = "flat"
    elif size <= tolerance:
        status = "explained"
    if status != "ok":
        residual = [0.0] * len(scores)
    return [None if x is None else residual[i] for i, x in enumerate(scores)], {
        "nobs": len(keep),
        "status": status,
        "original_norm": original,
        "centered_norm": norm,
        "residual_norm": size,
        "tolerance": tolerance,
        "style_rank": len(basis),
    }


def neutralize(scores, groups=None, styles=None, details=False):
    """Demean by group and remove styles. Optionally include pre-threshold norms."""
    n = len(scores)
    if not 1 <= n <= 2048 or type(details) is not bool:
        raise ValueError("use 1..2048 assets and a boolean details flag")
    if groups is not None and len(groups) != n:
        raise ValueError("align group labels with assets")
    if styles is not None and (
        len(styles) != n
        or any(not isinstance(r, (list, tuple)) for r in styles)
        or any(len(r) != len(styles[0]) for r in styles)
        or len(styles[0]) > 16
    ):
        raise ValueError("align a rectangular asset by style matrix of width <= 16")
    residuals, info = _neutral_project(scores, groups, styles)
    return {"residuals": residuals, **info} if details else residuals
