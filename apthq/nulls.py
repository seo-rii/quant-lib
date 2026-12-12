"""Randomize the signs of a single market's simple returns, rerunning a fixed search.

Sources: local quant study notes chapter 17, synthetic null section.
Public web reading on finite-sample p-values and numerical ties:
https://pubmed.ncbi.nlm.nih.gov/21044043/
https://docs.scipy.org/doc/scipy/reference/generated/scipy.stats.permutation_test.html
"""

import math
import random
from statistics import fmean, median

from .metrics import _numbers, returns
from .research import compare


def _null_path(start, magnitudes, rng):
    prices = [start]
    for magnitude in magnitudes:
        shock = magnitude if rng.random() < 0.5 else -magnitude
        price = prices[-1] * (1.0 + shock)
        if price <= 0 or not math.isfinite(price):
            raise ValueError("synthetic price overflow or underflow, use a shorter window")
        prices.append(price)
    return prices


def _null_summary(observed, maxima):
    """One prefix of a single simulated sequence, including near-equal maxima."""
    if not maxima:
        return {
            "samples": 0,
            "exceedances": None,
            "pvalue": None,
            "null_mean": None,
            "null_median": None,
            "null_p95": None,
        }
    samples = len(maxima)
    # Simple-return reconstruction can lose a few ulps.
    cutoff = observed - 1e-14 * max(1.0, abs(observed))
    exceedances = sum(score >= cutoff for score in maxima)
    return {
        "samples": samples,
        "exceedances": exceedances,
        "pvalue": (exceedances + 1) / (samples + 1),
        "null_mean": fmean(maxima),
        "null_median": median(maxima),
        "null_p95": sorted(maxima)[math.ceil(0.95 * samples) - 1],
    }


def null_search(
    prices,
    candidates,
    objective="utility",
    samples=39,
    seed=42,
    eligibility="from_start",
    **options,
):
    """One-sided max-score sign test conditional on the observed volatility path.

    Use training prices only. All candidates share each synthetic price path.
    The null assumes independent fair signs given the entire magnitude sequence.
    """
    if objective not in ("utility", "total_return"):
        raise ValueError("use utility or total_return")
    if type(samples) is not int or not 1 <= samples <= 999 or type(seed) is not int:
        raise ValueError("samples must be 1..999 and seed an integer")
    if not 1 <= len(candidates) <= 64:
        raise ValueError("need 1..64 candidates")
    path = _numbers(prices, 2)
    if (samples + 1) * len(path) * len(candidates) > 1_000_000:
        raise ValueError("limit 1M (samples+1) x prices x candidates")
    magnitudes = [abs(change) for change in returns(path)]
    if max(magnitudes) >= 1:
        raise ValueError("absolute simple returns must be below 1 for sign randomization")
    winner = compare(path, candidates, objective, eligibility, **options)[0]
    observed = winner["score"]
    rng = random.Random(seed)
    maxima = []
    if observed is not None:
        for _ in range(samples):
            trial = _null_path(path[0], magnitudes, rng)
            maxima.append(
                compare(trial, candidates, objective, eligibility, **options)[0]["score"]
            )
    return {
        "status": winner["status"],
        "eligibility": eligibility,
        "scored_from": winner["scored_from"],
        "scored_intervals": winner["scored_intervals"],
        "candidate": winner["candidate"] if observed is not None else None,
        "objective": objective,
        "trials_per_path": len(candidates),
        "observed_max": observed,
        "requested_samples": samples,
        "seed": seed,
        **_null_summary(observed, maxima),
        "null_maxima": maxima,
    }
