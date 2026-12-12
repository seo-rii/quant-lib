"""Finite-horizon stopping and binary forecast diagnostics.

Original pre-event work after reading local kaist/lect/docs/quant/
14_probability_and_market_games.md sections 3, 4 and 6, plus archived
Udemy 3247064 Bayesian Statistics notes on Beta-binomial conjugacy.
"""

import math
from bisect import bisect_right

from .metrics import _numbers


def _stop_count(n, low, high):
    if type(n) is not int or not low <= n <= high:
        raise ValueError(f"expected an integer in [{low}, {high}]")
    return n


def _stop_matrix(matrix, max_rows):
    if not isinstance(matrix, (list, tuple)) or not 1 <= len(matrix) <= max_rows:
        raise ValueError("invalid number of rows")
    result = []
    for row in matrix:
        if not isinstance(row, (list, tuple)) or not 1 <= len(row) <= 32:
            raise ValueError("need 1..32 states per row")
        result.append(_numbers(row))
    return result


def optimal_stopping(rewards, transition, cost=0.0, discount=1.0):
    """Backward induction for a stationary Markov chain with dated stopping rewards."""
    _numbers([cost, discount])
    if cost < 0 or not 0 <= discount <= 1:
        raise ValueError("need cost >= 0 and discount in [0,1]")
    payoff = _stop_matrix(rewards, 512)
    kernel = _stop_matrix(transition, 32)
    n = len(kernel)
    if any(len(row) != n for row in kernel + payoff):
        raise ValueError("need a square transition matrix and matching rewards")
    for row in kernel:
        if min(row) < 0 or max(row) > 1 or abs(math.fsum(row) - 1) > 1e-12:
            raise ValueError("transition rows must be probability distributions")
    values = [payoff[-1]]
    actions = [["stop"] * n]
    continuation = [[None] * n]
    for row in reversed(payoff[:-1]):
        following = values[-1]
        wait = _numbers(
            [
                discount * math.fsum(p * v for p, v in zip(probs, following)) - cost
                for probs in kernel
            ]
        )
        continuation.append(wait)
        actions.append(["continue" if later > now else "stop" for now, later in zip(row, wait)])
        values.append([max(now, later) for now, later in zip(row, wait)])
    return {
        "values": values[::-1],
        "actions": actions[::-1],
        "continuation": continuation[::-1],
    }


def bayesian_stopping(horizon, alpha=1.0, beta=1.0, win=1.0, loss=0.0, cost=0.5, discount=1.0):
    """Optional draws with an unknown persistent success probability and additive payoffs.

    At each step take the signed outcome less cost or stop for zero. thresholds[t]
    is the fewest successes among t draws needed to continue, or None.
    """
    _stop_count(horizon, 0, 512)
    _numbers([alpha, beta, win, loss, cost, discount])
    _numbers([alpha + beta])
    if min(alpha, beta) <= 0 or loss > win or cost < 0 or not 0 <= discount <= 1:
        raise ValueError("need positive shapes, loss <= win, cost >= 0, discount in [0,1]")
    predictive = alpha / (alpha + beta)
    myopic = predictive * win + (1 - predictive) * loss - cost
    _numbers([myopic])
    thresholds = [None] * horizon
    values = [0.0] * (horizon + 1)
    continuation = None
    for t in range(horizon - 1, -1, -1):
        denom = alpha + beta + t
        # Ascending order preserves the next row's value at k+1.
        for k in range(t + 1):
            p = (alpha + k) / denom
            continuation = (
                p * (win + discount * values[k + 1])
                + (1 - p) * (loss + discount * values[k])
                - cost
            )
            if not math.isfinite(continuation):
                raise ValueError("nonfinite draw value")
            values[k] = max(0.0, continuation)
            if continuation > 0 and thresholds[t] is None:
                thresholds[t] = k
    return {
        "value": values[0],
        "action": "continue" if values[0] > 0 else "stop",
        "continuation": continuation,
        "predictive": predictive,
        "myopic": myopic,
        "thresholds": thresholds,
    }


def calibration(probabilities, outcomes, bins=10, epsilon=1e-15):
    """Score pre-outcome forecasts using binary Brier, log loss and equal-width ECE."""
    _stop_count(bins, 1, 100)
    _numbers([epsilon])
    if not 0 < epsilon < 0.5:
        raise ValueError("need epsilon in (0,0.5)")
    if not isinstance(probabilities, (list, tuple)) or not isinstance(outcomes, (list, tuple)):
        raise ValueError("need two vectors")
    n = _stop_count(len(probabilities), 1, 50000)
    if len(outcomes) != n or any(type(y) is not int or y not in (0, 1) for y in outcomes):
        raise ValueError("one integer binary outcome required per forecast")
    forecasts = _numbers(probabilities)
    if min(forecasts) < 0 or max(forecasts) > 1:
        raise ValueError("probabilities must be in [0,1]")
    groups = [[] for _ in range(bins)]
    edges = [i / bins for i in range(1, bins)]
    losses = []
    for p, y in zip(forecasts, outcomes):
        groups[bisect_right(edges, p)].append((p, y))
        # Clip only for log loss. log1p also handles tiny epsilon and exact hits.
        error = abs(p - y)
        if error > 0.5:
            losses.append(-math.log(max(epsilon, p if y else 1 - p)))
        else:
            losses.append(-math.log1p(-max(epsilon, p if not y else 1 - p)))
    rows = []
    for i, group in enumerate(groups):
        if group:
            rows.append(
                {
                    "index": i,
                    "count": len(group),
                    "mean_probability": math.fsum(p for p, _ in group) / len(group),
                    "frequency": sum(y for _, y in group) / len(group),
                }
            )
    ece = math.fsum(r["count"] * abs(r["mean_probability"] - r["frequency"]) for r in rows) / n
    return {
        "count": n,
        "brier": math.fsum((p - y) ** 2 for p, y in zip(forecasts, outcomes)) / n,
        "log_loss": math.fsum(losses) / n,
        "ece": ece,
        "mean_probability": math.fsum(forecasts) / n,
        "base_rate": sum(outcomes) / n,
        "bins": rows,
    }
