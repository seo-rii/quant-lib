"""Probability games. Pre-event local Quant chapter 14, sections 3–5 and 7.
Beta-binomial PMF checked via https://docs.scipy.org/doc/scipy/tutorial/stats/discrete_betabinom.html
Original implementations. Weights, values and observation likelihoods share state order.
"""

import math
import random

from .metrics import _numbers


def bayes(prior, observations):
    """Update a finite belief state using one likelihood vector per observation."""
    prior = _numbers(prior)
    if min(prior) < 0 or max(prior) == 0:
        raise ValueError("need nonnegative prior mass")
    scores = [math.log(p) if p else -math.inf for p in prior]
    for row in observations:
        row = _numbers(row)
        if len(row) != len(prior) or min(row) < 0 or max(row) > 1:
            raise ValueError("provide one probability per state")
        scores = [s + math.log(x) if x else -math.inf for s, x in zip(scores, row)]
    peak = max(scores)
    if peak == -math.inf:
        raise ValueError("observation impossible under every supported state")
    scaled = [math.exp(s - peak) for s in scores]
    total = math.fsum(scaled)
    return [x / total for x in scaled]


def beta_predictive(successes, failures, draws=1, alpha=1.0, beta=1.0):
    """Beta posterior and the beta-binomial PMF of successes in the next draws."""
    if any(type(x) is not int or x < 0 for x in (successes, failures, draws)) or draws > 10000:
        raise ValueError("nonnegative integer counts, at most 10000 draws")
    if min(_numbers([alpha, beta])) <= 0:
        raise ValueError("positive prior parameters required")
    a, b = alpha + successes, beta + failures
    log_mass = [0.0]
    for k in range(draws):
        log_mass.append(
            log_mass[-1]
            + math.log(draws - k)
            - math.log(k + 1)
            + math.log(a + k)
            - math.log(b + (draws - k - 1))
        )
    peak = max(log_mass)
    weights = [math.exp(x - peak) for x in log_mass]
    total = math.fsum(weights)
    return {
        "alpha": a,
        "beta": b,
        "probability": a / (a + b),
        "expected": draws * a / (a + b),
        "pmf": [x / total for x in weights],
    }


def game_edge(
    values, prior, fill_probabilities, price, side="buy", fee=0.0, samples=5000, seed=42
):
    """Conditional value, per-attempt EV and an independent seeded Monte Carlo check."""
    values = _numbers(values)
    probs = bayes(prior, [])
    fills = _numbers(fill_probabilities)
    if not len(values) == len(probs) == len(fills) or min(fills) < 0 or max(fills) > 1:
        raise ValueError("matching states and valid fill probabilities required")
    if type(samples) is not int or not 2 <= samples <= 250000 or type(seed) is not int:
        raise ValueError("integer seed and 2..250000 samples required")
    if side not in ("buy", "sell"):
        raise ValueError("side must be buy or sell")
    _numbers([price, fee])
    sign = 1 if side == "buy" else -1

    def expectation(mass, payoffs):
        return math.fsum(p * x for p, x in zip(mass, payoffs))

    pnl = [sign * (v - price) - fee for v in values]
    mass = [p * q for p, q in zip(probs, fills)]
    chance = math.fsum(mass)
    exact = expectation(mass, pnl)
    rng = random.Random(seed)
    cumulative = []
    for p in probs:
        cumulative.append((cumulative[-1] if cumulative else 0.0) + p)
    hits = 0
    mean = m2 = 0.0
    for n in range(1, samples + 1):
        state = rng.choices(range(len(probs)), cum_weights=cumulative)[0]
        filled = rng.random() < fills[state]
        hits += filled
        outcome = pnl[state] if filled else 0.0
        change = outcome - mean
        mean += change / n
        m2 += change * (outcome - mean)
    return {
        "fair": expectation(probs, values),
        "fill_probability": chance,
        "conditional_fair": expectation(mass, values) / chance if chance else None,
        "edge_per_fill": exact / chance if chance else None,
        "edge_per_attempt": exact,
        "samples": samples,
        "hits": hits,
        "simulation": mean,
        "standard_error": math.sqrt(max(m2, 0) / ((samples - 1) * samples)),
    }
