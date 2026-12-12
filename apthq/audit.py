"""Pre-event research workflow from local Quant chapters 3, 6 and 17."""

from .backtest import backtest
from .metrics import _numbers
from .nulls import null_search
from .overfit import pbo
from .research import DEFAULT_CANDIDATES, _candidate_signals, _score, _slice_trial, _stress


def audit(
    prices,
    train,
    candidates=DEFAULT_CANDIDATES,
    gap=0,
    blocks=4,
    objective="utility",
    samples=39,
    seed=42,
    **options,
):
    """Freeze one selection on the prefix. Test only that rule and a fixed reference on the suffix."""
    xs = _numbers(prices, 3)
    if (
        type(train) is not int
        or type(gap) is not int
        or train < 2
        or gap < 0
        or train + gap >= len(xs) - 1
    ):
        raise ValueError("train + gap must leave a holdout")
    if type(blocks) is not int or blocks not in (2, 4, 6, 8, 10, 12) or train % blocks:
        raise ValueError("train must be divisible by an even block count in 2..12")
    if not 2 <= len(candidates) <= 32 or options.get("liquidate") is False:
        raise ValueError("use 2..32 candidates and liquidate at boundaries")
    prefix = xs[: train + 1]
    null = null_search(prefix, candidates, objective, samples, seed, **options)
    changes = []
    trials = []
    for spec, path in _candidate_signals(prefix, candidates, options):
        result = backtest(prefix, path, **options)
        changes.append(result["returns"])
        stats = result["stats"]
        trials.append({"candidate": spec, "score": _score(stats, objective), "stats": stats})
    selection = pbo([list(row) for row in zip(*changes)], blocks, objective)
    winner = max(range(len(trials)), key=lambda i: trials[i]["score"])
    spec = trials[winner]["candidate"]
    _, path = next(_candidate_signals(xs, [spec], options))
    start = train + gap
    stop = len(xs) - 1
    adverse = _stress(xs, path, start, stop, options, selected_at=train)
    size = min(1.0, options.get("gross_limit", 1.0))
    base = _slice_trial(xs, [size] * len(xs), start, stop, options, selected_at=train)["stats"]
    return {
        "train": train,
        "gap": gap,
        "trials": trials,
        "winner": winner,
        "candidate": spec,
        "selection": selection,
        "null": null,
        "holdout": {
            "start": start,
            "end": stop,
            "reference": base,
            "stress": adverse,
            "excess_return": adverse["base"]["total_return"] - base["total_return"],
        },
    }
