"""Combinatorially symmetric cross-validation of precomputed strategy returns.

Independent implementation after reading local Quant chapters
03_validation_and_leakage.md and 17_systematic_research_engineering.md
and Bailey, Borwein, López de Prado & Zhu via the authors' public paper:
https://www.davidhbailey.com/dhbpapers/backtest-prob.pdf
"""

import math
from itertools import combinations

from .metrics import _numbers


def _pbo_block(changes, start, end, column):
    # All marks below include a unit initial balance.
    equity = peak = low = 1.0
    drawdown = 0.0
    for t in range(start, end):
        equity *= 1 + changes[t][column]
        if not math.isfinite(equity):
            raise ValueError("wealth overflow")
        peak = max(peak, equity)
        low = min(low, equity)
        drawdown = max(drawdown, 1 - equity / peak)
    return equity, peak, low, drawdown


def _pbo_scores(summaries, chosen, utility):
    scores, totals = [], []
    for column in summaries:
        equity = peak = 1.0
        drawdown = 0.0
        for i in chosen:
            growth, high, low, local = column[i]
            if not math.isfinite(equity * high):
                raise ValueError("wealth overflow when combining blocks")
            # The worst peak-to-trough pair is local to one block or crosses
            # a boundary from the preceding high to the new block's low.
            drawdown = max(drawdown, local, 1 - equity * low / peak)
            peak = max(peak, equity * high)
            equity *= growth
        totals.append(equity - 1)
        scores.append(equity - 1 - drawdown if utility else equity - 1)
    return scores, totals


def _pbo_median(histogram, total):
    # Integer weights keep a half-mass boundary exact even for 3-way ties.
    before = 0
    left = None
    for value in sorted(histogram):
        before += histogram[value]
        if left is None and 2 * before >= total:
            left = value
        if 2 * before > total:
            return (left + value) / 2
    raise ValueError("missing selections")


def pbo(changes, blocks=8, objective="utility"):
    """Estimate selection failure on time x candidate simple net returns.

    Train on each chronological half-block subset and evaluate on its
    complement. Training ties split weight. Test ties share midrank. A
    selected candidate exactly on the median contributes half a failure.
    Constant return streams remain eligible, including a no-trade baseline.
    """
    if type(blocks) is not int or not 2 <= blocks <= 12 or blocks % 2:
        raise ValueError("blocks must be even and in 2..12")
    if objective not in ("utility", "total_return"):
        raise ValueError("objective must be utility or total_return")
    if not isinstance(changes, (list, tuple)) or not changes or len(changes) % blocks:
        raise ValueError("need nonempty rows divisible into equal contiguous blocks")
    if not isinstance(changes[0], (list, tuple)):
        raise ValueError("expected time-by-candidate matrix")
    rows, n = len(changes), len(changes[0])
    if not 2 <= n <= 32 or rows * n > 200000:
        raise ValueError("need 2..32 candidates and at most 200000 entries")
    for row in changes:
        if not isinstance(row, (list, tuple)) or len(row) != n or min(_numbers(row)) < -1:
            raise ValueError("need rectangular simple returns >= -1")

    width = rows // blocks
    columns = range(n)
    summaries = [
        [_pbo_block(changes, t, t + width, j) for t in range(0, rows, width)] for j in columns
    ]
    constants = [j for j in columns if all(row[j] == changes[0][j] for row in changes)]
    splits = math.comb(blocks, blocks // 2)
    unit = math.lcm(*range(1, n + 1))
    mass = unit * splits
    counts = [0] * n
    failures_twice = losses = 0
    histogram = {}
    weighted_scores, percentiles = [], []
    indices = range(blocks)
    utility = objective == "utility"
    for train in combinations(indices, blocks // 2):
        test = [i for i in indices if i not in train]
        fit, _ = _pbo_scores(summaries, train, utility)
        scores, totals = _pbo_scores(summaries, test, utility)
        best = max(fit)
        winners = [i for i in columns if fit[i] == best]
        weight = unit // len(winners)
        for i in winners:
            counts[i] += weight
            score = scores[i]
            # Twice the average one-based rank. Worst score ranks first.
            rank2 = 1 + sum((other < score) + (other <= score) for other in scores)
            percentile = rank2 / (2 * (n + 1))
            logit = math.log(percentile) - math.log1p(-percentile)
            histogram[logit] = histogram.get(logit, 0) + weight
            failures_twice += weight * ((rank2 < n + 1) + (rank2 <= n + 1))
            if totals[i] < 0:
                losses += weight
            weighted_scores.append((weight / mass) * score)
            percentiles.append((weight / mass) * percentile)
    return {
        "pbo": failures_twice / (2 * mass),
        "splits": splits,
        "blocks": blocks,
        "block_size": width,
        "objective": objective,
        "candidates": n,
        "observations": rows,
        "constant_columns": constants,
        "selection_counts": [count / unit for count in counts],
        "mean_oos_percentile": math.fsum(percentiles),
        "mean_oos_score": math.fsum(weighted_scores),
        "loss_probability": losses / mass,
        "median_logit": _pbo_median(histogram, mass),
    }
