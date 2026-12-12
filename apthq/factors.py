"""Cross-sectional signal diagnostics for pre-aligned time-by-asset panels.

Independent implementation. Background reading via local kaist/lect/docs/quant/
04_factor_research.md and 06_backtesting_and_diagnostics.md. Public web reference
https://alphalens.ml4trading.io/api-reference.html (IC and rank autocorrelation).
"""

import math
from statistics import fmean, stdev

from .inference import hac_mean
from .metrics import _numbers


def _factor_groups(values):
    """Yield slices of the ordered asset indices for tied observations."""
    order = sorted(range(len(values)), key=values.__getitem__)
    start = 0
    while start < len(order):
        end = start + 1
        while end < len(order) and values[order[end]] == values[order[start]]:
            end += 1
        yield start, end, order[start:end]
        start = end


def ranks(values):
    """Return ascending, one-based midranks in the original asset order."""
    xs = _numbers(values)
    result = [0.0] * len(xs)
    for start, end, group in _factor_groups(xs):
        average = (start + 1 + end) / 2
        for index in group:
            result[index] = average
    return result


def _factor_corr(left, right):
    """Spearman correlation as Pearson correlation of tied midranks."""
    if len(left) < 2:
        return None
    center = (len(left) + 1) / 2
    x = [v - center for v in ranks(left)]
    y = [v - center for v in ranks(right)]
    product = math.fsum(a * a for a in x) * math.fsum(b * b for b in y)
    return math.fsum(a * b for a, b in zip(x, y)) / math.sqrt(product) if product else None


def _factor_buckets(scores, returns, count):
    # Give each asset count slots and each bucket n slots. A tied group
    # contributes the same mean to every slot it covers, even across a cut.
    n = len(scores)
    buckets = [[] for _ in range(count)]
    for start, end, group in _factor_groups(scores):
        payoff = fmean(returns[i] for i in group)
        left, right = start * count, end * count
        while left < right:
            key = left // n
            stop = min(right, (key + 1) * n)
            buckets[key].append(payoff * ((stop - left) / n))
            left = stop
    return [math.fsum(row) for row in buckets]


def _factor_persistence(scores, h):
    values = []
    for t in range(len(scores) - h):
        a, b = [], []
        for x, y in zip(scores[t], scores[t + h]):
            if x is not None and y is not None:
                a.append(x)
                b.append(y)
        rho = _factor_corr(a, b)
        if rho is not None:
            values.append(rho)
    return (fmean(values) if values else None), len(values)


def _factor_horizon(prices, scores, h, quantiles, lag, dates, details, hac_lags):
    timeline = []
    ic_path = []
    ics, buckets = [], []
    available = max(0, len(prices) - h - lag)
    for t in range(available):
        first, last = prices[t + lag], prices[t + lag + h]
        row, returns = [], []
        for value, a, b in zip(scores[t], first, last):
            if value is not None:
                row.append(value)
                returns.append(b / a - 1)
        eligible = len(row) >= 2 and min(row) != max(row)
        ic = _factor_corr(row, returns) if eligible else None
        ic_path.append(ic)
        if details:
            timeline.append(
                {
                    "date": dates[t] if dates is not None else t,
                    "index": t,
                    "start": t + lag,
                    "end": t + lag + h,
                    "ic": ic,
                    "assets": len(row),
                    "bucket_mass": len(row) / quantiles
                    if eligible and len(row) >= quantiles
                    else 0,
                    "quantile_returns": None,
                }
            )
        if not eligible:
            continue
        if ic is not None:
            ics.append(ic)
        if len(row) >= quantiles:
            buckets.append(_factor_buckets(row, returns, quantiles))
            if details:
                timeline[-1]["quantile_returns"] = buckets[-1]
    averages = [fmean(column) for column in zip(*buckets)] if buckets else None
    mean = fmean(ics) if ics else None
    sd = stdev(ics) if len(ics) >= 2 else None
    return {
        **({"observations": timeline} if details else {}),
        **({"hac": hac_mean(ic_path, hac_lags)} if hac_lags is not None else {}),
        "available_rows": available,
        "ic_n": len(ics),
        "rank_ic": mean,
        "ic_sd": sd,
        "icir": mean / sd if sd else None,
        "hit_rate": sum(ic > 0 for ic in ics) / len(ics) if ics else None,
        "spread_n": len(buckets),
        "quantile_returns": averages,
        "spread": averages[-1] - averages[0] if averages else None,
    }


def factor_report(
    prices,
    scores,
    horizons=(1, 5, 10),
    quantiles=3,
    lag=1,
    dates=None,
    details=False,
    hac_lags=None,
):
    """Score[t] predicts returns from t+lag to t+lag+h. Missing scores use None.

    Signal persistence uses the common universe at t and t+h, independently
    of the execution lag and forward labels. Raw returns exclude all costs.
    """
    if (
        not isinstance(horizons, (list, tuple))
        or not 1 <= len(horizons) <= 16
        or any(type(h) is not int or h < 1 for h in horizons)
        or len(set(horizons)) != len(horizons)
    ):
        raise ValueError("need 1..16 distinct positive integer horizons")
    if (
        type(lag) is not int
        or lag < 0
        or type(quantiles) is not int
        or not 2 <= quantiles <= 20
    ):
        raise ValueError("need nonnegative integer lag and 2..20 quantiles")
    if (
        not isinstance(prices, (list, tuple))
        or not isinstance(scores, (list, tuple))
        or not 2 <= len(prices) <= 50000
        or len(prices) != len(scores)
        or not isinstance(prices[0], (list, tuple))
    ):
        raise ValueError("need aligned price and score matrices with 2..50000 rows")
    n = len(prices[0])
    if n < 2 or len(prices) * n > 200000 or len(prices) * n * len(horizons) > 1000000:
        raise ValueError("need 2+ assets, up to 200k cells and 1M cells × horizons")
    if dates is not None and (
        len(dates) != len(prices) or any(a >= b for a, b in zip(dates, dates[1:]))
    ):
        raise ValueError("one ordered date per row required")
    if hac_lags is not None and (
        type(hac_lags) is not int
        or hac_lags < 0
        or (hac_lags + 1) * len(prices) * len(horizons) > 5000000
    ):
        raise ValueError("use nonnegative lags within 5M row-lag-horizon products")
    missing = 0
    for x, y in zip(prices, scores):
        if any(not isinstance(row, (list, tuple)) or len(row) != n for row in (x, y)):
            raise ValueError("ragged or misaligned matrices")
        if min(_numbers(x)) <= 0:
            raise ValueError("positive prices required")
        valid = [v for v in y if v is not None]
        if valid:
            _numbers(valid)
        missing += n - len(valid)

    persistence = {h: _factor_persistence(scores, h) for h in sorted({1, *horizons})}
    phi = persistence[1][0]
    observed = [r for r, _ in persistence.values() if r is not None]
    half_life = None
    if (
        phi is not None
        and 0 < phi < 1
        and all(0 <= b <= a for a, b in zip(observed, observed[1:]))
    ):
        half_life = math.log(0.5) / math.log(phi)
    rows = {}
    for h in horizons:
        summary = _factor_horizon(prices, scores, h, quantiles, lag, dates, details, hac_lags)
        summary["signal_autocorrelation"], summary["autocorrelation_n"] = persistence[h]
        rows[str(h)] = summary
    return {
        "rows": len(prices),
        "assets": n,
        "lag": lag,
        "quantiles": quantiles,
        "missing_scores": missing,
        "signal_lag1": phi,
        "signal_half_life": half_life,
        "horizons": rows,
    }
