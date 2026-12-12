"""Bounded experiments for one local process. Models are fixed, causal rules.
Sources consulted on the public web before the event:
https://scikit-learn.org/stable/modules/generated/sklearn.model_selection.TimeSeriesSplit.html
https://bashtage.github.io/arch/doc/bootstrap/timeseries-bootstraps.html
https://doi.org/10.2139/ssrn.2811989 (multiple testing motivation)
"""

import itertools
import math
import random
from statistics import median

from .backtest import backtest
from .metrics import _numbers, diagnostics, performance
from .signals import signal

DEFAULT_CANDIDATES = (
    {"name": "momentum", "window": 8},
    {"name": "breakout", "window": 16},
    {"name": "reversion", "window": 12, "entry": 1.5},
    {"name": "trend", "fast": 5, "slow": 20},
    {"name": "vol_momentum", "window": 12, "risk_window": 12},
    {"name": "ensemble", "window": 12},
)


def grid(name, **space):
    """Deterministic Cartesian parameter grid, up to 64 combinations."""
    choices = [list(seq) for seq in space.values()]
    if not 1 <= math.prod(map(len, choices)) <= 64:
        raise ValueError("need 1..64 candidates")
    return [dict(zip(space, params), name=name) for params in itertools.product(*choices)]


def _candidate_signals(prices, candidates, options):
    if not 1 <= len(candidates) <= 64:
        raise ValueError("need 1..64 candidates")
    for spec in candidates:
        if not isinstance(spec, dict) or "name" not in spec or "prices" in spec:
            raise ValueError("each candidate needs a name and strategy parameters")
        path = signal(prices=prices, **spec)
        if options.get("long_only"):
            path = [max(0.0, x) for x in path]
        yield spec, path


def _score(stats, objective):
    if objective == "utility":
        return stats["total_return"] - stats["max_drawdown"]
    if objective in ("total_return", "sharpe", "sortino", "calmar"):
        return stats[objective]
    raise ValueError("unknown objective")


def compare(prices, candidates=DEFAULT_CANDIDATES, objective="utility", **options):
    """In-sample ranking. Undefined scores come last, ties retain input order."""
    rows = []
    for spec, path in _candidate_signals(prices, candidates, options):
        stats = backtest(prices, path, **options)["stats"]
        rows.append({"candidate": spec, "score": _score(stats, objective), "stats": stats})
    return sorted(rows, key=lambda row: (row["score"] is not None, row["score"]), reverse=True)


def walk_forward(
    prices, train, test, candidates=DEFAULT_CANDIDATES, gap=0, objective="utility", **options
):
    """Expanding training windows, unscored gap, flat-to-flat test blocks.

    train, gap and test count returns. A full test block is required.
    Signals warm up on the history including the gap. No training trades carry.
    """
    if any(type(x) is not int for x in (train, test, gap)) or min(train, test) < 1 or gap < 0:
        raise ValueError("train/test must be positive integers, gap >= 0")
    if len(prices) <= train + test + gap:
        raise ValueError("need at least train + test + gap + 1 prices")
    if options.get("liquidate") is False:
        raise ValueError("folds require liquidation")
    folds, changes = [], []
    for start in range(train + gap, len(prices) - test, test):
        stop = start + test
        end = start - gap
        ranked = compare(prices[: end + 1], candidates, objective, **options)
        best = ranked[0]
        if best["score"] is None:
            raise ValueError(
                "undefined training scores, use utility or a longer training period"
            )
        _, path = next(_candidate_signals(prices[: stop + 1], [best["candidate"]], options))
        # Apply lag relative to the original series, even at fold boundaries.
        trial = _slice_trial(prices, path, start, stop, options, selected_at=end)
        folds.append(
            {
                "train_end": end,
                "start": start,
                "end": stop,
                "candidate": best["candidate"],
                "train_score": best["score"],
                "stats": trial["stats"],
            }
        )
        changes.extend(trial["returns"])
        if trial["stats"]["bankrupt_at"] is not None:
            break
    return {
        "folds": folds,
        "returns": changes,
        "stats": performance(changes, options.get("periods", 1)),
        "unused_bars": len(prices) - 1 - folds[-1]["end"],
    }


def bootstrap(changes, block=5, samples=200, seed=42):
    """Circular block resampling. Summarizes conditional path dispersion."""
    xs = _numbers(changes)
    if min(xs) < -1 or type(block) is not int or not 1 <= block <= len(xs):
        raise ValueError("require returns >= -1 and 1 <= block <= count")
    if type(samples) is not int or not 1 <= samples <= 10000:
        raise ValueError("samples must be 1..10000")
    rng = random.Random(seed)
    results, depths = [], []
    n = len(xs)
    for _ in range(samples):
        level = peak = 1.0
        depth = 0.0
        for i in range(n):
            if i % block == 0:
                start = rng.randrange(n)
            level *= 1 + xs[(start + i % block) % n]
            if not math.isfinite(level):
                raise ValueError("bootstrap overflow")
            peak = max(peak, level)
            depth = max(depth, 1 - level / peak)
        results.append(level - 1)
        depths.append(depth)

    def quantiles(values):
        values.sort()
        return {
            "p05": values[math.ceil(0.05 * samples) - 1],
            "median": median(values),
            "p95": values[math.ceil(0.95 * samples) - 1],
        }

    return {
        "samples": samples,
        "block": block,
        "seed": seed,
        "total_return": quantiles(results),
        "max_drawdown": quantiles(depths),
        "loss_fraction": sum(x < 0 for x in results) / samples,
    }


def _slice_trial(prices, path, start, stop, options, selected_at):
    lag = options.get("lag", 1)
    aligned = [path[i - lag] if i - lag >= selected_at else 0.0 for i in range(start, stop + 1)]
    return backtest(prices[start : stop + 1], aligned, **dict(options, lag=0))


def _stress(prices, path, a, b, options, selected_at=0):
    adverse = {}
    for label, delay, extra in [
        ("base", 0, 0),
        ("late", 1, 0),
        ("extra_5bps", 0, 5),
        ("late_extra_10bps", 1, 10),
    ]:
        lag = options.get("lag", 1) + delay
        if type(options.get("lag", 1)) is not int or lag < 0:
            raise ValueError("lag must be a nonnegative integer")
        opts = dict(options, lag=lag, slippage_bps=options.get("slippage_bps", 0) + extra)
        adverse[label] = _slice_trial(prices, path, a, b, opts, selected_at)["stats"]
    return adverse


def stress(prices, candidate, **options):
    """One change at a time with a combined adverse fill case."""
    _, targets = next(_candidate_signals(prices, [candidate], options))
    return _stress(prices, targets, 0, len(prices) - 1, options)


def experiment(
    prices,
    train,
    test,
    candidates=DEFAULT_CANDIDATES,
    gap=0,
    objective="utility",
    seed=42,
    **options,
):
    """Validate a selection policy, stress its last pick on the SAME last fold."""
    out = walk_forward(prices, train, test, candidates, gap, objective, **options)
    changes = out.pop("returns")
    last = out["folds"][-1]
    a, b = last["start"], last["end"]
    _, path = next(_candidate_signals(prices[: b + 1], [last["candidate"]], options))
    adverse = _stress(prices, path, a, b, options, last["train_end"])
    reference = []
    for fold in out["folds"]:
        start, end = fold["start"], fold["end"]
        # A known, constant unit allocation can be requested before the fold.
        size = min(1.0, options.get("gross_limit", 1.0))
        reference.extend(
            backtest(prices[start : end + 1], [size] * (test + 1), **dict(options, lag=0))[
                "returns"
            ]
        )
    return {
        **out,
        "objective": objective,
        "trials_per_fold": len(candidates),
        "market": diagnostics(prices[: b + 1], options.get("periods", 1)),
        "reference": performance(reference, options.get("periods", 1)),
        "last_fold_stress": adverse,
        "resampling": bootstrap(changes, min(5, len(changes)), seed=seed),
    }
