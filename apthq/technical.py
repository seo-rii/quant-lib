"""Causal rules for completed bars. All output indices denote observation times.

Concepts read before the event from archived Udemy captions and notebooks.
5267590 Algorithmic Trading Strategies in Python, lessons 48–49, 60, 64–65.
4292024 Cryptocurrency Algorithmic Trading, lessons 138 and 146–147.
Wilder smoothing checked via ChartSchool on the public web during preparation:
https://chartschool.stockcharts.com/table-of-contents/technical-indicators-and-overlays/technical-indicators/average-directional-index-adx
"""

import math
from collections import deque

from .indicators import _indicator_number, _indicator_prices, _indicator_window, atr


def _tech_bars(high, low, close):
    highs, lows, closes = map(_indicator_prices, (high, low, close))
    if (
        len(highs) != len(lows)
        or len(lows) != len(closes)
        or any(not b <= p <= a for a, b, p in zip(highs, lows, closes))
    ):
        raise ValueError("aligned bars with low <= close <= high required")
    return highs, lows, closes


def _tech_volumes(volume, n):
    values = [_indicator_number(v, "volume") for v in volume]
    if len(values) != n or any(v < 0 for v in values):
        raise ValueError("one nonnegative volume required per observation")
    return values


def _tech_sessions(sessions, n):
    ids = [0] * n if sessions is None else list(sessions)
    if (
        len(ids) != n
        or any(type(i) is not int for i in ids)
        or any(a > b for a, b in zip(ids, ids[1:]))
    ):
        raise ValueError("supply one nondecreasing integer session ID per bar")
    return ids


def session_vwap(high, low, close, volume, sessions=None):
    """Cumulative HLC3 VWAP, reset at session boundaries. None until positive volume."""
    highs, lows, closes = _tech_bars(high, low, close)
    v = _tech_volumes(volume, len(closes))
    ids = _tech_sessions(sessions, len(closes))
    out = []
    for i, p in enumerate(closes):
        if i == 0 or ids[i] != ids[i - 1]:
            total = value = 0.0
        if v[i]:
            total = _indicator_number(total + v[i], "cumulative volume")
            typical = lows[i] + (highs[i] - lows[i]) / 3 + (p - lows[i]) / 3
            value += (typical - value) * (v[i] / total)
        out.append(value if total else None)
    return out


def adx(high, low, close, window=14):
    """Per bar (ADX, +DI, -DI). First DI at index window, ADX at 2*window-1."""
    w = _indicator_window(window)
    highs, lows, closes = _tech_bars(high, low, close)
    out = [None] * len(closes)
    plus = minus = tr = strength = 0.0
    for i in range(1, len(closes)):
        up, down = highs[i] - highs[i - 1], lows[i - 1] - lows[i]
        hi = up if up > 0 and up > down else 0.0
        lo = down if down > 0 and down > up else 0.0
        distance = max(highs[i], closes[i - 1]) - min(lows[i], closes[i - 1])
        count = min(i, w)
        tr += (distance - tr) / count
        plus += (hi - plus) / count
        minus += (lo - minus) / count
        if i < w:
            continue
        pos = (plus / tr) * 100 if tr else 0.0
        neg = (minus / tr) * 100 if tr else 0.0
        dx = 100 * abs(pos - neg) / (pos + neg) if pos + neg else 0.0
        strength += (dx - strength) / min(i - w + 1, w)
        out[i] = (strength if i >= 2 * w - 1 else None, pos, neg)
    return out


def trend_filter(high, low, close, volume, sessions=None, window=14, threshold=25.0, confirm=5):
    """Confirm persistent VWAP direction with current ADX and DI. Unit signed targets."""
    highs, lows, closes = _tech_bars(high, low, close)
    v = _tech_volumes(volume, len(closes))
    ids = _tech_sessions(sessions, len(closes))
    _indicator_window(confirm)
    if not 0 <= _indicator_number(threshold) <= 100:
        raise ValueError("threshold must be in [0,100]")
    baseline = session_vwap(highs, lows, closes, v, ids)
    strength = adx(highs, lows, closes, window)
    out = [0.0] * len(closes)
    streak = 0
    for i, p in enumerate(closes):
        if i == 0 or ids[i] != ids[i - 1]:
            streak = 0
        if not v[i] or baseline[i] is None or p == baseline[i]:
            streak = 0
            continue
        sign = 1 if p > baseline[i] else -1
        streak = streak + sign if streak * sign > 0 else sign
        current = strength[i]
        if abs(streak) >= confirm and current and current[0] is not None:
            if current[0] >= threshold and sign * (current[1] - current[2]) > 0:
                out[i] = float(sign)
    return out


def confirmed_pivots(high, low, left=8, right=8):
    """Return strict (support, resistance) events at pivot index + right, never backfill."""
    _indicator_window(left)
    _indicator_window(right)
    highs, lows = map(_indicator_prices, (high, low))
    if len(highs) != len(lows) or any(a < b for a, b in zip(highs, lows)):
        raise ValueError("aligned high and low required with high >= low")
    upper, lower = deque(), deque()
    out = []
    for i in range(len(highs)):
        start = i - left - right
        pivot = i - right
        events = []
        for values, queue, sign in ((lows, lower, -1), (highs, upper, 1)):
            if queue and queue[0] < start:
                queue.popleft()
            # Keep ties to exclude plateaus, even with the candidate at queue front.
            while queue and sign * values[i] > sign * values[queue[-1]]:
                queue.pop()
            queue.append(i)
            unique = len(queue) == 1 or values[queue[0]] != values[queue[1]]
            events.append(
                values[pivot] if start >= 0 and queue[0] == pivot and unique else None
            )
        out.append(tuple(events))
    return out


def atr_trailing(high, low, close, targets, window=14, multiple=3.0):
    """Stop a signal at the prior trailing level and lock that side until reset."""
    highs, lows, closes = _tech_bars(high, low, close)
    weights = [_indicator_number(x, "target") for x in targets]
    if len(weights) != len(closes) or any(abs(x) > 1 for x in weights):
        raise ValueError("need one target in [-1,1] per bar")
    if _indicator_number(multiple) <= 0:
        raise ValueError("multiple must be positive")
    ranges = atr(highs, lows, closes, window)
    out = [0.0] * len(closes)
    side = blocked = 0
    stop = 0.0
    for i, w in enumerate(weights):
        direction = (w > 0) - (w < 0)
        if side and (lows[i] <= stop if side > 0 else highs[i] >= stop):
            blocked, side = side, 0
        if direction != blocked:
            blocked = 0
        if not direction or blocked or ranges[i] is None:
            side = 0
            continue
        distance = multiple * ranges[i]
        if side != direction:
            side = direction
            stop = closes[i] - side * distance
        elif side > 0:
            stop = max(stop, highs[i] - distance)
        else:
            stop = min(stop, lows[i] + distance)
        out[i] = w
    return out


def _tech_quantile(ordered, q):
    offset = q * (len(ordered) - 1)
    lower = int(offset)
    return ordered[lower] + (offset - lower) * (ordered[math.ceil(offset)] - ordered[lower])


def volume_filter(prices, volume, train, return_q=0.9, low_q=0.05, high_q=0.2):
    """Learn log-change cutoffs on train intervals and freeze for later long/cash targets."""
    p = _indicator_prices(prices)
    v = _tech_volumes(volume, len(p))
    _indicator_window(train, 2)
    if len(p) <= train:
        raise ValueError("need at least train+1 observations")
    for q in (return_q, low_q, high_q):
        if not 0 <= _indicator_number(q) <= 1:
            raise ValueError("quantiles must be in [0,1]")
    if low_q >= high_q:
        raise ValueError("require low_q < high_q")
    price_changes = [math.log(b) - math.log(a) for a, b in zip(p, p[1:])]
    changes = []
    for a, b in zip(v, v[1:]):
        diff = math.log(b) - math.log(a) if a and b else None
        changes.append(diff if diff is not None and abs(diff) <= 3 else None)
    cutoff = _tech_quantile(sorted(price_changes[:train]), return_q)
    training = sorted(x for x in changes[:train] if x is not None)
    if not training:
        raise ValueError("no usable volume changes in training period")
    low, high = _tech_quantile(training, low_q), _tech_quantile(training, high_q)
    targets = [0.0] * len(p)
    neutral = 0
    for i in range(train, len(price_changes)):
        if (
            price_changes[i] > 0
            and price_changes[i] >= cutoff
            and changes[i] is not None
            and changes[i] < 0
            and low <= changes[i] <= high
        ):
            neutral += 1
        else:
            targets[i + 1] = 1.0
    return {
        "targets": targets,
        "return_cutoff": cutoff,
        "volume_low": low,
        "volume_high": high,
        "train": train,
        "neutral_count": neutral,
        "valid_training_changes": len(training),
        "missing_test_changes": changes[train:].count(None),
    }
