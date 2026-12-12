"""Bounded experiments for one local process. Models are fixed, causal rules.
Sources consulted on the public web:
https://scikit-learn.org/stable/modules/generated/sklearn.model_selection.TimeSeriesSplit.html
https://bashtage.github.io/arch/doc/bootstrap/timeseries-bootstraps.html
https://doi.org/10.2139/ssrn.2811989 (multiple testing motivation)
Plateau selection idea: https://github.com/HendrikMS/imc-prosperity-3 (README read online).
"""

import itertools
import math
import random
from statistics import median

from .backtest import backtest
from .metrics import _numbers, diagnostics, performance
from .signals import first_valid_decision, signal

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


def _candidate_specs(candidates):
    if not 1 <= len(candidates) <= 64:
        raise ValueError("need 1..64 candidates")
    for spec in candidates:
        if not isinstance(spec, dict) or "name" not in spec or "prices" in spec:
            raise ValueError("each candidate needs a name and strategy parameters")
        yield spec


def _candidate_signals(prices, candidates, options):
    for spec in _candidate_specs(candidates):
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


def _first_fill_index(trial, start):
    return next((start + i for i, v in enumerate(trial["turnover"]) if v > 0), None)


def _training_trials(prices, candidates, objective, eligibility, options, collect=False):
    """Apply one deterministic readiness rule to rankings, PBO and randomized searches."""
    if eligibility not in ("from_start", "common_ready"):
        raise ValueError("eligibility must be from_start or common_ready")
    if objective not in ("utility", "total_return", "sharpe", "sortino", "calmar"):
        raise ValueError("unknown objective")
    lag = options.get("lag", 1)
    if type(lag) is not int or lag < 0:
        raise ValueError("lag must be a nonnegative integer")
    if len(prices) < 2:
        raise ValueError("need at least two prices")
    ready = [first_valid_decision(**s) for s in _candidate_specs(candidates)]
    stop = len(prices) - 1
    start = max(ready) + lag if eligibility == "common_ready" else 0
    rows, columns = [], []
    for (spec, path), decision in zip(_candidate_signals(prices, candidates, options), ready):
        eligible = max(0, stop - decision - lag)
        row = {
            "candidate": spec,
            "eligibility": eligibility,
            "first_valid_decision": decision,
            "first_fill_opportunity": decision + lag,
            "first_nonzero_decision": next((i for i, x in enumerate(path) if x), None),
            "first_fill_index": None,
            "eligible_intervals": eligible,
            "scored_from": start,
            "scored_intervals": max(0, stop - start),
            "score": None,
            "stats": None,
            "status": "incomparable",
        }
        if start < stop:
            if eligibility == "common_ready":
                # Indicators can carry history. Holdings and costs start fresh.
                trial = _slice_trial(prices, path, start, stop, options, selected_at=max(ready))
            else:
                trial = backtest(prices, path, **options)
            row.update(
                stats=trial["stats"],
                score=_score(trial["stats"], objective),
                status="ok" if eligible else "no_eligible_intervals",
                first_fill_index=_first_fill_index(trial, start),
            )
            if collect:
                columns.append(trial["returns"])
        rows.append(row)
    return rows, columns


def plateau(rows):
    """Re-rank scored rows by the mean score over adjacent grid points.

    Neighbours share a name and every parameter but one, with no candidate between
    them on that parameter. A candidate without neighbours keeps its own score.
    """
    rows = [dict(row) for row in rows]
    links = [set() for _ in rows]
    families = {}
    for i, row in enumerate(rows):
        spec = row["candidate"]
        keys = tuple(sorted(k for k in spec if k != "name"))
        if all(type(spec[k]) in (int, float) for k in keys):
            families.setdefault((spec["name"], keys), []).append(i)
    for (_, keys), members in families.items():
        for axis in keys:
            lines = {}
            for i in members:
                spec = rows[i]["candidate"]
                rest = tuple(spec[k] for k in keys if k != axis)
                lines.setdefault(rest, {}).setdefault(spec[axis], []).append(i)
            for line in lines.values():
                steps = [line[value] for value in sorted(line)]
                for left, right in zip(steps, steps[1:]):
                    for i in left:
                        links[i].update(right)
                    for j in right:
                        links[j].update(left)
    for i, row in enumerate(rows):
        near = [rows[j]["score"] for j in sorted(links[i]) if rows[j]["score"] is not None]
        row["neighbors"] = len(near)
        row["neighbor_score"] = (
            None if row["score"] is None else math.fsum([row["score"]] + near) / (len(near) + 1)
        )
    return sorted(
        rows,
        key=lambda row: (row["neighbor_score"] is not None, row["neighbor_score"]),
        reverse=True,
    )


def compare(
    prices,
    candidates=DEFAULT_CANDIDATES,
    objective="utility",
    eligibility="from_start",
    selection="best",
    **options,
):
    """Rank from bar zero or the first joint fill opportunity, with stable ties.

    selection="plateau" orders by the neighbour-averaged score, see plateau().
    """
    if selection not in ("best", "plateau"):
        raise ValueError("selection must be best or plateau")
    rows, _ = _training_trials(prices, candidates, objective, eligibility, options)
    rows.sort(key=lambda row: (row["score"] is not None, row["score"]), reverse=True)
    return plateau(rows) if selection == "plateau" else rows


def walk_forward(
    prices,
    train,
    test,
    candidates=DEFAULT_CANDIDATES,
    gap=0,
    objective="utility",
    eligibility="from_start",
    selection="best",
    **options,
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
        ranked = compare(
            prices[: end + 1], candidates, objective, eligibility, selection, **options
        )
        best = ranked[0]
        if best["status"] == "incomparable":
            raise ValueError("incomparable training fold: no common eligible intervals")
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
                "train_status": best["status"],
                "train_scored_from": best["scored_from"],
                "train_scored_intervals": best["scored_intervals"],
                "fold_boundary": "flat_to_flat",
                "first_fill_index": _first_fill_index(trial, start),
                "stats": trial["stats"],
            }
        )
        if selection == "plateau":
            folds[-1].update(
                train_neighbor_score=best["neighbor_score"], train_neighbors=best["neighbors"]
            )
        changes.extend(trial["returns"])
        if trial["stats"]["bankrupt_at"] is not None:
            break
    out = {
        "folds": folds,
        "eligibility": eligibility,
        "fold_boundary": "flat_to_flat",
        "first_fill_index": next(
            (f["first_fill_index"] for f in folds if f["first_fill_index"] is not None), None
        ),
        "returns": changes,
        "stats": performance(changes, options.get("periods", 1)),
        "unused_bars": len(prices) - 1 - folds[-1]["end"],
    }
    if selection == "plateau":
        out["selection"] = selection
    return out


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
    if type(lag) is not int or lag < 0:
        raise ValueError("lag must be a nonnegative integer")
    aligned = [path[i - lag] if i - lag >= selected_at else 0.0 for i in range(start, stop + 1)]
    return backtest(prices[start : stop + 1], aligned, **dict(options, lag=0))


def _reference_trials(prices, start, stop, options, selected_at):
    """Constant exposure known ex ante, or first requested upon model selection."""
    size = min(1.0, options.get("gross_limit", 1.0))
    path = [size] * (stop + 1)
    return {
        "precommitted": _slice_trial(
            prices, path, start, stop, dict(options, lag=0), selected_at
        ),
        "selection_lag": _slice_trial(prices, path, start, stop, options, selected_at),
    }


def _stress_trials(prices, path, a, b, options, selected_at=0):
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
        adverse[label] = _slice_trial(prices, path, a, b, opts, selected_at)
    return adverse


def _stress(prices, path, a, b, options, selected_at=0):
    cases = _stress_trials(prices, path, a, b, options, selected_at)
    return {label: trial["stats"] for label, trial in cases.items()}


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
    eligibility="from_start",
    reference_timing="precommitted",
    selection="best",
    **options,
):
    """Validate a selection policy, stress its last pick on the SAME last fold."""
    if reference_timing not in ("precommitted", "selection_lag"):
        raise ValueError("reference_timing must be precommitted or selection_lag")
    out = walk_forward(
        prices, train, test, candidates, gap, objective, eligibility, selection, **options
    )
    changes = out.pop("returns")
    last = out["folds"][-1]
    a, b = last["start"], last["end"]
    _, path = next(_candidate_signals(prices[: b + 1], [last["candidate"]], options))
    adverse = _stress(prices, path, a, b, options, last["train_end"])
    reference = {"precommitted": [], "selection_lag": []}
    first_fills = dict.fromkeys(reference)
    for fold in out["folds"]:
        start, end = fold["start"], fold["end"]
        trials = _reference_trials(prices, start, end, options, fold["train_end"])
        fold["reference_timing"] = reference_timing
        fold["references"] = {k: v["stats"] for k, v in trials.items()}
        fold["reference_first_fill_index"] = {
            k: _first_fill_index(v, start) for k, v in trials.items()
        }
        for key, trial in trials.items():
            reference[key].extend(trial["returns"])
            if first_fills[key] is None:
                first_fills[key] = fold["reference_first_fill_index"][key]
    references = {
        key: performance(path, options.get("periods", 1)) for key, path in reference.items()
    }
    return {
        **out,
        "objective": objective,
        "trials_per_fold": len(candidates),
        "market": diagnostics(prices[: b + 1], options.get("periods", 1)),
        "reference": references[reference_timing],
        "references": references,
        "reference_first_fill_index": first_fills,
        "reference_timing": reference_timing,
        "last_fold_stress": adverse,
        "resampling": bootstrap(changes, min(5, len(changes)), seed=seed),
    }
