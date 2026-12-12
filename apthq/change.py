"""Two-sided mean shift diagnostic and a separate irreversible stop policy.

Independent implementation using the scenario supplied in the review.
Online reference: https://www.itl.nist.gov/div898/handbook/pmc/section3/pmc323.htm
"""

import math
from statistics import fmean

from .metrics import _numbers
from .pairs import _pair_logs, _pair_ols, pair_path


class CUSUM:
    """Process one standardized value in O(1) time and memory. No automatic reset."""

    def __init__(self, threshold, k=0.5):
        self.threshold, self.k = _numbers([threshold, k])
        if threshold <= 0 or k < 0:
            raise ValueError("positive threshold and nonnegative allowance required")
        self.plus = self.minus = self.maximum = 0.0
        self.first_alarm = None
        self.count = 0

    def update(self, value):
        if type(value) not in (int, float) or not math.isfinite(value):
            raise ValueError("finite standardized value required")
        plus = max(0.0, self.plus + value - self.k)
        minus = max(0.0, self.minus - value - self.k)
        if not math.isfinite(plus + minus):
            raise ValueError("CUSUM overflow")
        self.plus, self.minus = plus, minus
        self.maximum = max(self.maximum, plus, minus)
        alarm = self.first_alarm is None and self.maximum > self.threshold
        if alarm:
            self.first_alarm = self.count
        self.count += 1
        return alarm

    def summary(self):
        return {
            "plus": self.plus,
            "minus": self.minus,
            "maximum": self.maximum,
            "first_alarm": self.first_alarm,
            "count": self.count,
            "threshold": self.threshold,
            "k": self.k,
        }


def cusum(values, threshold, k=0.5):
    """Monitor standardized observations. Return the first strict crossing index or None."""
    if not 1 <= len(values) <= 50000:
        raise ValueError("supply 1..50000 observations")
    state = CUSUM(threshold, k)
    for value in values:
        state.update(value)
    return state.summary()


def pair_alarm(y, x, formation, threshold, k=0.5, prewhiten=True):
    """Fit the log hedge, optional AR(1) and RMS on formation only. Return absolute indices."""
    ly, lx = _pair_logs(y, x, formation)
    if len(ly) == formation or type(prewhiten) is not bool:
        raise ValueError("need a trading sample and boolean prewhiten")
    state = CUSUM(threshold, k)
    model, e = _pair_ols(ly[:formation], lx[:formation])
    phi = 0.0
    if prewhiten:
        den = math.fsum(v * v for v in e[:-1])
        if not den:
            raise ValueError("zero lagged residual energy")
        phi = math.fsum(a * b for a, b in zip(e, e[1:])) / den
    scale = math.sqrt(fmean((b - phi * a) ** 2 for a, b in zip(e, e[1:])))
    if not math.isfinite(scale) or scale <= 1e-12:
        raise ValueError("degenerate innovation scale")
    previous = e[-1]
    for i in range(formation, len(ly)):
        residual = ly[i] - model["intercept"] - model["beta"] * lx[i]
        state.update((residual - phi * previous) / scale)
        previous = residual
    first = state.first_alarm
    return {
        **state.summary(),
        "formation": formation,
        "phi": phi,
        "scale": scale,
        "prewhiten": prewhiten,
        "first_alarm": None if first is None else formation + first,
    }


def stop_on_alarm(targets, first_alarm):
    """Copy signed target rows, requesting zero exposure from the alarm row onward.

    This policy does not execute orders. The next fill still obeys replay lag and costs.
    """
    n = len(targets)
    if not 1 <= n <= 50000 or not isinstance(targets[0], (list, tuple)):
        raise ValueError("supply a time by asset matrix")
    width = len(targets[0])
    if not 1 <= width <= 32 or n * width > 200000:
        raise ValueError("limit 32 assets and 200000 target values")
    if first_alarm is not None and (type(first_alarm) is not int or not 0 <= first_alarm < n):
        raise ValueError("alarm index outside the target path")
    result = []
    for i, row in enumerate(targets):
        if not isinstance(row, (list, tuple)) or len(row) != width:
            raise ValueError("expected rectangular target rows")
        values = _numbers(row)
        result.append(values if first_alarm is None or i < first_alarm else [0.0] * width)
    return result


def alarm_policies(y, x, formation, threshold, taper=5, refit=60, k=0.5, entry=2.0, exit=0.5):
    """Request five target paths conditional on the first AR(1) alarm. Apply lag in replay."""
    if type(taper) is not int or not 1 <= taper <= 50000:
        raise ValueError("taper must be 1..50000 rows")
    if type(refit) is not int or not 16 <= refit <= 50000:
        raise ValueError("refit must be 16..50000 rows")
    alarm = pair_alarm(y, x, formation, threshold, k=k)
    at = alarm["first_alarm"]
    base = pair_path(y, x, formation=formation, entry=entry, exit=exit)["targets"]
    paths = {"continue": base}
    for name in ("exit", "no_entry", "taper", "reform"):
        paths[name] = stop_on_alarm(base, at)
    if at is not None:
        previous = base[at - 1]
        for i in range(at, len(base)):
            if previous[0] * base[i][0] <= 0:
                break
            paths["no_entry"][i] = previous.copy()
        for i in range(at, min(at + taper - 1, len(base))):
            paths["taper"][i] = [v * (1 - (i - at + 1) / taper) for v in previous]
        start = at + 1
        if len(y) > start + refit:
            paths["reform"][start:] = pair_path(
                y[start:], x[start:], formation=refit, entry=entry, exit=exit
            )["targets"]
    return {"alarm": alarm, "targets": paths}
