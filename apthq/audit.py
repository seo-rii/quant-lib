"""Research workflow from local Quant chapters 3, 6 and 17."""

from .metrics import _numbers
from .nulls import _null_summary, null_search
from .overfit import pbo
from .research import (
    DEFAULT_CANDIDATES,
    _candidate_signals,
    _first_fill_index,
    _reference_trials,
    _stress_trials,
    _training_trials,
)


def _audit_training(
    prefix, candidates, blocks, objective, samples, seed, eligibility, options, strict
):
    if not 2 <= len(candidates) <= 32 or options.get("liquidate") is False:
        raise ValueError("use 2..32 candidates and liquidate at boundaries")
    if objective not in ("utility", "total_return"):
        raise ValueError("use utility or total_return")
    if type(samples) is not int or not 1 <= samples <= 999 or type(seed) is not int:
        raise ValueError("samples must be 1..999 and seed an integer")
    if (samples + 1) * len(prefix) * len(candidates) > 1_000_000:
        raise ValueError("limit 1M (samples+1) x prices x candidates")
    if (
        not isinstance(blocks, (list, tuple))
        or not 1 <= len(blocks) <= 6
        or any(type(b) is not int or b not in (2, 4, 6, 8, 10, 12) for b in blocks)
        or len(set(blocks)) != len(blocks)
    ):
        raise ValueError("use distinct even block counts in 2..12")
    trials, columns = _training_trials(
        prefix, candidates, objective, eligibility, options, collect=True
    )
    count = trials[0]["scored_intervals"]
    matrix = list(zip(*columns))
    selections = []
    for b in blocks:
        if not count or count % b:
            if strict and count:
                raise ValueError(f"{count} scored intervals must divide evenly into {b} blocks")
            selections.append(
                {
                    "blocks": b,
                    "observations": count,
                    "pbo": None,
                    "status": "incompatible_blocks" if count else "incomparable",
                }
            )
        else:
            selections.append({"status": "ok", **pbo(matrix, b, objective)})
    null = null_search(prefix, candidates, objective, samples, seed, eligibility, **options)
    winner = max(range(len(trials)), key=lambda i: trials[i]["score"]) if count else None
    return (
        {
            "status": null["status"],
            "train": len(prefix) - 1,
            "eligibility": eligibility,
            "scored_from": trials[0]["scored_from"],
            "scored_intervals": count,
            "objective": objective,
            "seed": seed,
            "trials": trials,
            "winner": winner,
            "candidate": trials[winner]["candidate"] if count else None,
        },
        selections,
        null,
    )


def training_sensitivity(
    prices,
    train,
    candidates=DEFAULT_CANDIDATES,
    blocks=(2, 4, 6, 8, 10, 12),
    sample_counts=(39, 999),
    objective="utility",
    seed=42,
    eligibility="from_start",
    **options,
):
    """Vary CSCV partitions and nested simulation counts on the training prefix only."""
    if type(train) is not int or train < 2 or train >= len(prices):
        raise ValueError("need train >= 2 and train+1 training prices")
    if (
        not isinstance(sample_counts, (list, tuple))
        or not 1 <= len(sample_counts) <= 12
        or any(type(v) is not int or not 1 <= v <= 999 for v in sample_counts)
        or len(set(sample_counts)) != len(sample_counts)
    ):
        raise ValueError("use 1..12 distinct sample counts in 1..999")
    prefix = _numbers(prices[: train + 1], 3)
    training, selections, null = _audit_training(
        prefix,
        candidates,
        blocks,
        objective,
        max(sample_counts),
        seed,
        eligibility,
        options,
        False,
    )
    checks = [
        {
            "requested_samples": n,
            "observed_max": null["observed_max"],
            **_null_summary(null["observed_max"], null["null_maxima"][:n]),
        }
        for n in sample_counts
    ]
    return {**training, "pbo": selections, "null": checks}


def audit(
    prices,
    train,
    candidates=DEFAULT_CANDIDATES,
    gap=0,
    blocks=4,
    objective="utility",
    samples=39,
    seed=42,
    eligibility="from_start",
    reference_timing="selection_lag",
    **options,
):
    """Freeze one selection on the prefix. Open the suffix once if comparable."""
    if reference_timing not in ("precommitted", "selection_lag"):
        raise ValueError("reference_timing must be precommitted or selection_lag")
    if (
        type(train) is not int
        or type(gap) is not int
        or train < 2
        or gap < 0
        or train + gap >= len(prices) - 1
    ):
        raise ValueError("train + gap must leave a holdout")
    prefix = _numbers(prices[: train + 1], 3)
    training, selections, null = _audit_training(
        prefix, candidates, [blocks], objective, samples, seed, eligibility, options, True
    )
    result = {
        **training,
        "gap": gap,
        "reference_timing": reference_timing,
        "fold_boundary": "flat_to_flat",
        "selection": selections[0] if training["winner"] is not None else None,
        "null": null,
        "holdout": None,
    }
    if training["winner"] is None:
        return result
    xs = _numbers(prices, 3)
    _, path = next(_candidate_signals(xs, [training["candidate"]], options))
    start = train + gap
    stop = len(xs) - 1
    cases = _stress_trials(xs, path, start, stop, options, selected_at=train)
    adverse = {key: value["stats"] for key, value in cases.items()}
    refs = _reference_trials(xs, start, stop, options, selected_at=train)
    references = {key: value["stats"] for key, value in refs.items()}
    base = references[reference_timing]
    result["holdout"] = {
        "start": start,
        "end": stop,
        "first_fill_index": _first_fill_index(cases["base"], start),
        "reference_timing": reference_timing,
        "fold_boundary": "flat_to_flat",
        "reference_first_fill_index": {
            key: _first_fill_index(trial, start) for key, trial in refs.items()
        },
        "reference": base,
        "references": references,
        "stress": adverse,
        "excess_return": adverse["base"]["total_return"] - base["total_return"],
    }
    return result
