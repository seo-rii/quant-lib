"""Probability games. Local Quant chapter 14, sections 3–5 and 7.
Beta-binomial PMF checked via https://docs.scipy.org/doc/scipy/tutorial/stats/discrete_betabinom.html
Wilson intervals https://www.itl.nist.gov/div898/handbook/prc/section2/prc241.htm
Estimation risk https://doi.org/10.1287/deca.2013.0271
Original implementations. Weights, values and observation likelihoods share state order.
"""

import math
import random
from bisect import bisect_right

from .metrics import _numbers
from .stopping import calibration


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


def _pv_wilson(wins, count):
    """Two-sided 95% Wilson score interval for an observed event frequency."""
    if not count:
        return None
    z = 1.959963984540054
    rate = wins / count
    center = wins + z * z / 2
    span = z * math.sqrt(count * rate * (1 - rate) + z * z / 4)
    return [
        max(0.0, (center - span) / (count + z * z)),
        min(1.0, (center + span) / (count + z * z)),
    ]


def _pv_se(values):
    n = len(values)
    if n < 2:
        return None
    mean = math.fsum(values) / n
    return math.sqrt(math.fsum((x - mean) ** 2 for x in values) / (n * (n - 1)))


def _pv_score(probabilities, labels, bins):
    if not labels:
        return {
            "count": 0,
            "brier": None,
            "log_loss": None,
            "ece": None,
            "mean_probability": None,
            "base_rate": None,
            "bins": [],
            "brier_iid_se": None,
            "log_loss_iid_se": None,
            "frequency_interval95": None,
        }
    scores = calibration(probabilities, labels, bins)
    for row in scores["bins"]:
        n = row["count"]
        row["frequency_interval95"] = _pv_wilson(round(n * row["frequency"]), n)
    scores["frequency_interval95"] = _pv_wilson(sum(labels), len(labels))
    scores["brier_iid_se"] = _pv_se([(p - y) ** 2 for p, y in zip(probabilities, labels)])
    scores["log_loss_iid_se"] = _pv_se(
        [
            -math.log(min(1 - 1e-15, max(1e-15, p if y else 1 - p)))
            for p, y in zip(probabilities, labels)
        ]
    )
    return scores


def _pv_sizing(stakes, labels, payoff, cost):
    n = len(stakes)
    spent = math.fsum(stakes)
    net = [stake * ((payoff if y else -1) - cost) for stake, y in zip(stakes, labels)]
    trades = sum(x > 0 for x in stakes)
    return {
        "count": n,
        "trades": trades,
        "abstained": n - trades,
        "mean_stake": spent / n if n else None,
        "total_cost": cost * spent,
        "net_pnl": math.fsum(net),
        "mean_net_pnl": math.fsum(net) / n if n else None,
        "net_iid_se": _pv_se(net),
        "mean_log_growth": math.fsum(math.log1p(x) for x in net) / n if n else None,
    }


def _pv_reserve(stakes, start, labels, dates, as_of, payoff, cost, mode):
    """Fixed original-bankroll requests. Free settled capital before the next order."""
    cash, reserved, peak, committed = 1.0, 0.0, 0.0, 0.0
    opened = settled = scaled = rejected = 0
    due = {}

    def settle(t):
        nonlocal cash, reserved, settled
        releases = due.pop(t, [])
        if releases:
            cash += math.fsum(payout for _, payout in releases)
            reserved -= math.fsum(hold for hold, _ in releases)
            settled += len(releases)
            if opened == settled:
                reserved = 0.0

    for t, request in enumerate(stakes, start):
        settle(t)
        if not request:
            continue
        needed = request * (1 + cost)
        if needed > cash:
            if mode == "reject" or cash <= 0:
                rejected += 1
                continue
            scaled += 1
            needed = cash
        size = needed / (1 + cost)
        cash -= needed
        reserved += needed
        committed += size
        opened += 1
        peak = max(peak, reserved)
        # Unresolved positions keep their full loss reserve through the cutoff.
        if dates[t] is not None and dates[t] <= as_of and labels[t] is not None:
            payout = size * (1 + payoff) if labels[t] else 0.0
            due.setdefault(dates[t], []).append((needed, payout))
    # The final cutoff can be later than the last forecast time.
    for t in sorted(due):
        settle(t)
    return {
        "free_cash": cash,
        "reserved": reserved,
        "equity": cash + reserved,
        "realized_pnl": cash + reserved - 1,
        "peak_reserved": peak,
        "trades": opened,
        "open": opened - settled,
        "settled": settled,
        "scaled": scaled,
        "rejected": rejected,
        "stake_total": committed,
    }


def probability_validation(
    probabilities,
    outcomes,
    train,
    calibrate,
    bins=10,
    available_at=None,
    as_of=None,
    regimes=None,
    payoff=1.0,
    cost_bps=0.0,
    fraction=0.5,
    cap=0.25,
    min_count=10,
    threshold=0.0,
    reservation="scale",
):
    """Freeze a historical histogram calibrator and compare test-only Kelly policies.

    Forecast t precedes its outcome. available_at[t] is the first integer boundary
    at which that label can be used (default t+1). Train and calibration labels
    unavailable at their respective boundaries remain excluded, even on later runs.
    See docs/probability.en.md for the assumptions behind the uncertainty intervals.
    """
    if not isinstance(probabilities, (list, tuple)) or not 3 <= len(probabilities) <= 50000:
        raise ValueError("need 3..50000 chronological forecasts")
    n = len(probabilities)
    if not isinstance(outcomes, (list, tuple)) or len(outcomes) != n:
        raise ValueError("one outcome or None required per forecast")
    if any(type(x) is not int or x < 1 for x in (train, calibrate, bins, min_count)):
        raise ValueError("train, calibrate, bins and min_count must be positive integers")
    split = train + calibrate
    as_of = n if as_of is None else as_of
    if split >= n or bins > 50 or type(as_of) is not int or as_of < split:
        raise ValueError("need a held-out period, bins <= 50 and as_of >= train+calibrate")
    probs = _numbers(probabilities)
    if min(probs) < 0 or max(probs) > 1:
        raise ValueError("probabilities must be in [0,1]")
    if any(y is not None and (type(y) is not int or y not in (0, 1)) for y in outcomes):
        raise ValueError("binary integer labels or None required")
    if available_at is None:
        available_at = list(range(1, n + 1))
    if (
        not isinstance(available_at, (list, tuple))
        or len(available_at) != n
        or any(
            x is not None and (type(x) is not int or x <= t) for t, x in enumerate(available_at)
        )
    ):
        raise ValueError("each availability boundary must follow its forecast, or be None")
    if regimes is not None and (
        not isinstance(regimes, (list, tuple))
        or len(regimes) != n
        or any(not isinstance(s, str) or not 1 <= len(s) <= 64 for s in regimes)
        or len(set(regimes)) > 16
    ):
        raise ValueError("supply up to 16 distinct regime names of 1..64 characters")
    if reservation not in ("scale", "reject"):
        raise ValueError("reservation must be scale or reject")
    _numbers([payoff, cost_bps, fraction, cap, threshold])
    cost = cost_bps / 10000
    if not (
        0 <= cost < payoff <= 1e6
        and 0 < cap * (1 + cost) < 1
        and 0 <= fraction <= 1
        and 0 <= threshold <= 1
    ):
        raise ValueError(
            "check positive net win, payoff <= 1e6, stake cap, fraction or threshold"
        )

    def segment(first, last, cutoff):
        indices = [
            i
            for i in range(first, last)
            if outcomes[i] is not None
            and available_at[i] is not None
            and available_at[i] <= cutoff
        ]
        return indices, {
            "start": first,
            "end": last,
            "as_of": cutoff,
            "count": len(indices),
            "pending": last - first - len(indices),
        }

    training, train_info = segment(0, train, train)
    held, cal_info = segment(train, split, split)
    test, test_info = segment(split, min(n, as_of), as_of)
    if not training or not held:
        raise ValueError("training and calibration each require a resolved outcome")
    # Two prior observations at the independently estimated, smoothed training rate.
    base = (sum(outcomes[i] for i in training) + 1) / (len(training) + 2)
    train_info["smoothed_rate"] = base
    edges = [i / bins for i in range(1, bins)]
    totals, wins = [0] * bins, [0] * bins
    for i in held:
        j = bisect_right(edges, probs[i])
        totals[j] += 1
        wins[j] += outcomes[i]
    mapping = []
    for j, (count, positive) in enumerate(zip(totals, wins)):
        interval = _pv_wilson(positive, count)
        prob = (positive + 2 * base) / (count + 2)
        guarded = min(prob, interval[0]) if count >= min_count else None
        mapping.append(
            {
                "index": j,
                "count": count,
                "wins": positive,
                "frequency": positive / count if count else None,
                "frequency_interval95": interval,
                "probability": prob,
                "guarded_probability": guarded,
            }
        )
    cal_info["mapping"] = mapping

    def stake(prob):
        if prob is None or prob < threshold:
            return 0.0
        # A win pays payoff minus costs. A loss consumes the stake plus costs.
        return min(cap, max(0.0, prob / (1 + cost) - (1 - prob) / (payoff - cost)))

    def decisions(indices):
        raw = [probs[i] for i in indices]
        rows = [mapping[bisect_right(edges, p)] for p in raw]
        adjusted = [r["probability"] for r in rows]
        point = [stake(p) for p in adjusted]
        policies = {
            "no_trade": [0.0] * len(indices),
            "raw_kelly": [stake(p) for p in raw],
            "calibrated_kelly": point,
            "fractional": [fraction * x for x in point],
            "guarded": [fraction * stake(r["guarded_probability"]) for r in rows],
        }
        return raw, adjusted, policies

    def evaluate(indices):
        raw, adjusted, policies = decisions(indices)
        labels = [outcomes[i] for i in indices]
        return {
            "raw": _pv_score(raw, labels, bins),
            "calibrated": _pv_score(adjusted, labels, bins),
            "sizing": {
                name: _pv_sizing(sizes, labels, payoff, cost)
                for name, sizes in policies.items()
            },
        }

    # The ledger includes every decision, even if no label is available yet.
    policies = decisions(range(split, test_info["end"]))[2]
    capital = {
        name: _pv_reserve(
            stakes, split, outcomes, available_at, as_of, payoff, cost, reservation
        )
        for name, stakes in policies.items()
    }
    groups, observed = {}, {}
    if regimes is not None:
        for name in regimes[split : test_info["end"]]:
            observed[name] = observed.get(name, 0) + 1
            groups.setdefault(name, [])
        for i in test:
            groups[regimes[i]].append(i)
    return {
        "train": train_info,
        "calibration": cal_info,
        "test": {**test_info, **evaluate(test), "capital": capital},
        "regimes": {
            name: {
                "count": len(indices),
                "pending": observed[name] - len(indices),
                **evaluate(indices),
            }
            for name, indices in groups.items()
        },
        "frozen": {
            "bins": bins,
            "threshold": threshold,
            "reservation": reservation,
            "min_count": min_count,
            "cap": cap,
            "fraction": fraction,
            "payoff": payoff,
            "cost_bps": cost_bps,
        },
    }
