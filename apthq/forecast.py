"""Paired forecast evaluation on a predeclared clock. These outputs are diagnostics.
Scoring rules https://sites.stat.washington.edu/raftery/Research/PDF/Gneiting2007jasa.pdf
Forecast comparisons https://www.nber.org/papers/w18391
"""

import math
import random
from statistics import fmean, stdev

from .inference import hac_mean
from .metrics import _numbers


def interval_score(actual, lower, upper, alpha=0.05):
    """Central interval score in target units. Smaller is better."""
    _numbers([actual, lower, upper, alpha])
    if lower > upper or not 0 < alpha < 1:
        raise ValueError("ordered bounds and alpha in (0,1) required")
    return upper - lower + 2 / alpha * max(0, lower - actual, actual - upper)


def _fc_loss(y, p, metric, floor, clip):
    _numbers([y, p])
    if metric == "squared":
        return (y - p) ** 2
    if metric == "absolute":
        return abs(y - p)
    if metric == "qlike":
        if y < 0 or p < 0:
            raise ValueError("supply a nonnegative variance proxy and forecast")
        h = max(p, floor)
        return math.log(h) + y / h
    if y not in (0, 1) or not 0 <= p <= 1:
        raise ValueError("binary outcome and forecast probability required")
    if metric == "brier":
        return (y - p) ** 2
    p = min(1 - clip, max(clip, p))
    return -math.log(p) if y else -math.log1p(-p)


def loss_table(rows, as_of, metric="squared", lags=0, floor=1e-12, clip=1e-12):
    """One paired row per asset and decision. Numeric clocks, homogeneous target horizon.
    Include empty scheduled dates explicitly. Positive differences favor the candidate.
    """
    if metric not in ("squared", "absolute", "qlike", "brier", "log"):
        raise ValueError("unknown loss")
    _numbers([as_of, floor, clip])
    if not 0 < floor or not 0 < clip < 0.5 or 1 - clip == 1 or not 1 <= len(rows) <= 50000:
        raise ValueError(
            "positive floor, representable clip in (0,0.5), 1..50000 rows required"
        )
    table = []
    groups = {}
    seen = set()
    endpoints = {}
    for row in rows:
        needed = {
            "asset",
            "decision",
            "horizon",
            "target_end",
            "actual",
            "available_at",
            "prediction",
            "reference",
        }
        if not isinstance(row, dict) or not needed <= row.keys():
            raise ValueError("need asset, clock, outcome and paired forecasts")
        asset, t, h, end, avail = (
            row[k] for k in ("asset", "decision", "horizon", "target_end", "available_at")
        )
        if not isinstance(asset, str) or not asset.strip() or (asset, t) in seen:
            raise ValueError("one nonempty asset ID per decision")
        _numbers([t, h, end])
        if avail is not None and _numbers([avail])[0] < end:
            raise ValueError("target released before target_end")
        if (
            h <= 0
            or h != rows[0]["horizon"]
            or t >= end
            or endpoints.setdefault(t, end) != end
            or row.get("candidate_id") != rows[0].get("candidate_id")
        ):
            raise ValueError(
                "one candidate, fixed horizon and same end at each decision required"
            )
        for k, v in (
            ("asset", asset),
            ("decision", t),
            ("horizon", h),
            ("end", end),
            ("target_end", end),
        ):
            if row.get("reference_" + k, v) != v:
                raise ValueError("reference has a different " + k)
        seen.add((asset, t))
        w = _numbers([row.get("weight", 1.0)])[0]
        if w <= 0:
            raise ValueError("positive ex ante asset weights required")
        status = row.get("status", "ok")
        if status not in ("ok", "pending", "warmup", "missing", "ineligible"):
            raise ValueError("invalid forecast status")
        y = row["actual"]
        if status == "ok":
            if t > as_of:
                status = "ineligible"
            elif avail is None or avail > as_of:
                status = "pending"
            elif y is None or row["prediction"] is None or row["reference"] is None:
                status = "missing"
        out = {
            k: row.get(k)
            for k in (
                "asset",
                "decision",
                "horizon",
                "target_end",
                "available_at",
                "fold",
                "fit_id",
                "candidate_id",
                "prediction",
                "reference",
                "cost",
                "position",
                "net_return",
            )
        }
        out.update(
            actual=None,
            as_of=as_of,
            status=status,
            weight=w,
            loss=None,
            reference_loss=None,
            difference=None,
        )
        bucket = groups.setdefault(t, [])
        if status == "ok":
            a = _fc_loss(y, row["prediction"], metric, floor, clip)
            b = _fc_loss(y, row["reference"], metric, floor, clip)
            out.update(actual=y, loss=a, reference_loss=b, difference=b - a)
            bucket.append((w, b - a))
        else:
            out["net_return"] = None
            if t > as_of:
                for key in ("reference", "prediction", "cost", "position"):
                    out[key] = None
        table.append(out)
    dates = sorted(groups)
    diffs = []
    for date in dates:
        items = groups[date]
        diffs.append(
            math.fsum(w * d for w, d in items) / math.fsum(w for w, _ in items)
            if items
            else None
        )
    return {
        "metric": metric,
        "floor": floor,
        "clip": clip,
        "rows": table,
        "dates": dates,
        "counts": [len(groups[d]) for d in dates],
        "differences": diffs,
        "hac": hac_mean(diffs, lags),
    }


def sum_sharpe(excess, periods):
    """Arithmetic sums under covariance stationarity. Autocovariances divide by n."""
    xs = _numbers(excess, 2)
    n = len(xs)
    if type(periods) is not int or not 1 <= periods <= n or n * periods > 5000000:
        raise ValueError("periods in 1..n, at most 5M row-lags")
    mu = fmean(xs)
    z = [x - mu for x in xs]
    gamma = [math.fsum(z[i] * z[i - k] for i in range(k, n)) / n for k in range(periods)]
    base = periods * gamma[0]
    variance = base + 2 * math.fsum((periods - k) * gamma[k] for k in range(1, periods))
    ok = variance > 1e-12 * base
    return dict(
        nobs=n,
        periods=periods,
        mean=periods * mu,
        variance=variance,
        autocovariance=gamma,
        sharpe=periods * mu / math.sqrt(variance) if ok else None,
        status="ok" if ok else "degenerate_variance",
    )


def bounded_sequence(scores, lower, upper, alpha=0.05):
    """Anytime Hoeffding bands for bounded independent path scores with common mean."""
    _numbers([lower, upper, alpha])
    if lower >= upper or not 0 < alpha < 1:
        raise ValueError("fixed bounds and alpha in (0,1) required")
    total = 0
    result = []
    for n, x in enumerate(_numbers(scores), 1):
        if not lower <= x <= upper:
            raise ValueError("outside prespecified score bounds")
        total += x
        delta = alpha / (n * (n + 1))
        radius = (upper - lower) * math.sqrt(math.log(2 / delta) / (2 * n))
        result.append(
            dict(
                n=n,
                mean=total / n,
                lower=max(lower, total / n - radius),
                upper=min(upper, total / n + radius),
            )
        )
    return result


def adaptive_intervals(
    predictions, actual, available_at, calibration, alpha=0.1, step=0.01, as_of=None
):
    """Fixed empirical absolute-error grid with clipped online miss-rate feedback.
    Decisions indexed 0..N-1. Resolve earlier labels before a same-tick decision.
    """
    n = len(predictions)
    _numbers([alpha, step])
    grid = sorted(_numbers(calibration))
    if (
        len(actual) != n
        or len(available_at) != n
        or min(grid) < 0
        or not 0 < alpha < 1
        or not 0 < step <= 1
    ):
        raise ValueError(
            "aligned arrays, nonnegative errors and valid adaptation parameters required"
        )
    as_of = n if as_of is None else as_of
    if type(as_of) is not int or as_of < 0:
        raise ValueError("integer cutoff required")
    pending = []
    for i, t in enumerate(available_at):
        if t is not None:
            if type(t) is not int or t <= i:
                raise ValueError("release must follow prediction")
            if t <= as_of and actual[i] is not None:
                pending.append((t, i))
    pending.sort()
    level = alpha
    revealed = []
    bounds = []
    scores = []
    # A split-conformal rank, clipped to available finite calibration errors.
    for t in range(min(n, as_of) + 1):
        cutoff = t if t < min(n, as_of) else as_of
        while len(revealed) < len(pending) and pending[len(revealed)][0] <= cutoff:
            _, i = pending[len(revealed)]
            lo, hi = bounds[i]
            y = _numbers([actual[i]])[0]
            miss = int(not lo <= y <= hi)
            level = max(0.0, min(1.0, level + step * (alpha - miss)))
            scores.append(
                dict(index=i, miss=miss, width=hi - lo, score=interval_score(y, lo, hi, alpha))
            )
            revealed.append(i)
        if t < min(n, as_of):
            rank = min(len(grid), max(1, math.ceil((len(grid) + 1) * (1 - level))))
            r = grid[rank - 1]
            point = _numbers([predictions[t]])[0]
            bounds.append([point - r, point + r])
    return dict(bounds=bounds, reveal_order=revealed, scores=scores, level=level)


def block_indices(n, block=5, samples=199, seed=42):
    """Stationary bootstrap with circular traversal and expected run length block."""
    if any(type(v) is not int for v in (n, block, samples, seed)) or not (
        2 <= n <= 50000 and 1 <= block <= n and 2 <= samples <= 9999 and n * samples <= 2000000
    ):
        raise ValueError(
            "require 2..50000 dates, 1..n mean block, 2..9999 draws and at most 2M indices"
        )
    rng = random.Random(seed)
    result = []
    for _ in range(samples):
        draw = [rng.randrange(n)]
        while len(draw) < n:
            draw.append(rng.randrange(n) if rng.random() < 1 / block else (draw[-1] + 1) % n)
        result.append(draw)
    return result


def _fc_draws(n, block, samples, seed, indices):
    if indices is None:
        return block_indices(n, block, samples, seed)
    if (
        not 2 <= len(indices) <= 9999
        or n * len(indices) > 2000000
        or any(
            len(row) != n or any(type(i) is not int or not 0 <= i < n for i in row)
            for row in indices
        )
    ):
        raise ValueError("expected 2..9999 complete, in-range index rows, 2M entries maximum")
    return indices


def _fc_means(data, block, samples, seed, indices):
    n = len(data)
    if (
        not 4 <= n <= 50000
        or not 1 <= len(data[0]) <= 32
        or any(len(row) != len(data[0]) for row in data)
    ):
        raise ValueError("require 4..50000 aligned dates and 1..32 columns")
    draws = _fc_draws(n, block, samples, seed, indices)
    if len(draws) * n * len(data[0]) > 10000000:
        raise ValueError("limit 10M date by draw by model cells")
    columns = [_numbers(col) for col in zip(*data)]
    means = [fmean(col) for col in columns]
    deviations = [
        [fmean(col[i] for i in ix) - m for ix in draws] for m, col in zip(means, columns)
    ]
    return means, deviations


def _fc_tail(distribution, observed):
    return (1 + sum(x >= observed for x in distribution)) / (len(distribution) + 1)


def spa(differences, block=5, samples=199, seed=42, indices=None):
    """Studentized Hansen SPA with consistent recentering and bootstrap mean SE.
    Input is T × K benchmark loss minus candidate loss. No search is rerun.
    """
    means, dev = _fc_means(differences, block, samples, seed, indices)
    se = [stdev(d) for d in dev]
    constants = [
        j for j in range(len(means)) if all(r[j] == differences[0][j] for r in differences)
    ]
    if any(means[j] != 0 for j in constants) or any(
        s == 0 and j not in constants for j, s in enumerate(se)
    ):
        raise ValueError(
            "nonzero constant or zero bootstrap variance, review input and indices"
        )
    active = [j for j in range(len(means)) if j not in constants]
    threshold = math.sqrt(2 * math.log(math.log(len(differences))))
    retained = [j for j in active if means[j] / se[j] >= -threshold]
    obs = max([0.0] + [means[j] / se[j] for j in active])
    simulated = [
        max([0.0] + [(dev[j][i] + (0 if j in retained else means[j])) / se[j] for j in active])
        for i in range(len(dev[0]))
    ]
    return dict(
        statistic=obs,
        pvalue=_fc_tail(simulated, obs),
        mean=means,
        se=se,
        constant=constants,
        recentered=retained,
        samples=len(simulated),
        nobs=len(differences),
        # Few expected blocks understate the bootstrap error and over-reject.
        expected_blocks=len(differences) / block if indices is None else None,
    )


def mcs(losses, alpha=0.1, block=5, samples=199, seed=42, indices=None):
    """Model confidence set using the pairwise range statistic and common block draws."""
    if not 0 < _numbers([alpha])[0] < 1:
        raise ValueError("alpha in (0,1) required")
    means, dev = _fc_means(losses, block, samples, seed, indices)
    active = list(range(len(means)))
    if len(active) ** 3 * len(dev[0]) > 8000000:
        raise ValueError("reduce model count or draws")
    pairs = {}
    for i in active:
        for j in active[:i]:
            if all(row[i] == row[j] for row in losses):
                continue
            diff = [u - v for u, v in zip(dev[i], dev[j])]
            se = stdev(diff)
            if not se or all(row[i] - row[j] == losses[0][i] - losses[0][j] for row in losses):
                raise ValueError("non-identical models with degenerate loss difference")
            pairs[i, j] = ((means[i] - means[j]) / se, [abs(d) / se for d in diff])
    steps = []
    adjusted = 0
    while len(active) > 1:
        observed = {k: 0.0 for k in active}
        distribution = [0.0] * len(dev[0])
        for (i, j), (score, bootstrap) in pairs.items():
            if i in observed and j in observed:
                observed[i] = max(observed[i], score)
                observed[j] = max(observed[j], -score)
                distribution = list(map(max, distribution, bootstrap))
        worst = max(active, key=observed.get)
        p = _fc_tail(distribution, observed[worst])
        adjusted = max(adjusted, p)
        steps.append(
            dict(
                t=observed[worst],
                pvalue=p,
                adjusted=adjusted,
                removed=worst if adjusted <= alpha else None,
            )
        )
        if adjusted > alpha:
            break
        active.remove(worst)
    return dict(survivors=active, steps=steps, alpha=alpha, samples=len(dev[0]))


def paired_sharpe(
    candidate, reference, block=5, samples=199, seed=42, indices=None, alpha=0.05
):
    """Unannualized Sharpe difference on aligned excess returns. Percentile diagnostic."""
    x, y = _numbers(candidate, 2), _numbers(reference, 2)
    if len(x) != len(y) or not 0 < _numbers([alpha])[0] < 1:
        raise ValueError("aligned excess returns and alpha in (0,1) required")

    def delta(a, b):
        s, t = stdev(a), stdev(b)
        return fmean(a) / s - fmean(b) / t if s and t else None

    draws = _fc_draws(len(x), block, samples, seed, indices)
    distribution = [delta([x[i] for i in draw], [y[i] for i in draw]) for draw in draws]
    valid = sorted(v for v in distribution if v is not None)
    k = int(len(valid) * alpha / 2)
    return dict(
        difference=delta(x, y),
        valid=len(valid),
        excluded=len(draws) - len(valid),
        interval=[valid[k], valid[-k - 1]] if len(valid) > 1 else None,
    )
