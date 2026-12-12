"""Selection diagnostics for a prespecified family of tests and per-bar Sharpe ratios.

Original pre-event implementations informed by local quant study notes, chapters 3
(validation) and 17 (experiment logs), and these web references:
https://www.statsmodels.org/stable/generated/statsmodels.stats.multitest.multipletests.html
https://stat.ethz.ch/R-manual/R-devel/library/stats/html/p.adjust.html
Bailey and López de Prado (2014), equations 1 and 2:
https://davidhbailey.com/dhbpapers/deflated-sharpe.pdf
"""

import math
from statistics import NormalDist, fmean, stdev

from .metrics import _numbers


def adjust_pvalues(pvalues, method="holm", alpha=0.05):
    """Return adjusted p-values and decisions in input order. BH controls FDR."""
    raw = _numbers(pvalues)
    if min(raw) < 0 or max(raw) > 1 or not 0 < _numbers([alpha])[0] < 1:
        raise ValueError("p-values must be in [0,1] and alpha in (0,1)")
    m = len(raw)
    if method == "bonferroni":
        adjusted = [min(1.0, p * m) for p in raw]
    elif method in ("holm", "bh"):
        order = sorted(range(m), key=raw.__getitem__)
        adjusted = [0.0] * m
        if method == "holm":
            # Running maximum preserves the first failed step-down test.
            bound = 0.0
            for k, index in enumerate(order):
                bound = max(bound, (m - k) * raw[index])
                adjusted[index] = min(1.0, bound)
        else:
            # Iterate backwards so that a later passing rank admits earlier ranks.
            bound = 1.0
            for rank in range(m, 0, -1):
                index = order[rank - 1]
                bound = min(bound, raw[index] * (m / rank))
                adjusted[index] = bound
    else:
        raise ValueError("method must be holm, bonferroni or bh")
    rejected = [value <= alpha for value in adjusted]
    return {
        "method": method,
        "alpha": alpha,
        "tests": m,
        "adjusted": adjusted,
        "rejected": rejected,
        "discoveries": sum(rejected),
    }


def _multiple_moments(changes, risk_free):
    xs = _numbers(changes, 4)
    _numbers([risk_free])
    if min(xs) < -1:
        raise ValueError("simple returns must be >= -1")
    n = len(xs)
    mean = fmean(xs)
    sd = stdev(xs)
    if sd == 0:
        raise ValueError("Sharpe requires nonconstant returns")
    sharpe = (mean - risk_free) / sd
    # Standardized central moments use divisor n, Sharpe uses sample sd (n-1).
    scale = sd * math.sqrt((n - 1) / n)
    centered = [(x - mean) / scale for x in xs]
    skew = fmean(z**3 for z in centered)
    kurt = fmean(z**4 for z in centered)
    factor = 1 - skew * sharpe + (kurt - 1) * sharpe**2 / 4
    if not math.isfinite(factor) or factor <= 0:
        raise ValueError("undefined Sharpe standard error")
    return {
        "observations": n,
        "sharpe": sharpe,
        "skewness": skew,
        "kurtosis": kurt,
        "standard_error": math.sqrt(factor / (n - 1)),
    }


def _multiple_score(moments, benchmark, key):
    z = (moments["sharpe"] - benchmark) / moments["standard_error"]
    if not math.isfinite(z):
        raise ValueError("nonfinite Sharpe statistic")
    return {
        **moments,
        "benchmark": benchmark,
        "z": z,
        key: 0.5 * math.erfc(-z / math.sqrt(2)),
        "pvalue": 0.5 * math.erfc(z / math.sqrt(2)),
    }


def probabilistic_sharpe(changes, benchmark=0.0, risk_free=0.0):
    """Approximate PSR at a fixed per-interval Sharpe benchmark, assuming IID returns."""
    _numbers([benchmark])
    return _multiple_score(_multiple_moments(changes, risk_free), benchmark, "psr")


def deflated_sharpe(changes, trial_sharpes, effective_trials=None, risk_free=0.0):
    """Compare a selected per-bar Sharpe to a zero-skill expected maximum.

    Supply all trial Sharpes at the same bar frequency. By default treat trials as
    independent. A supplied effective count changes the threshold, not return moments.
    """
    trials = _numbers(trial_sharpes)
    n = len(trials) if effective_trials is None else effective_trials
    if type(n) is not int or not 1 <= n <= len(trials):
        raise ValueError("effective_trials must be an integer from 1 to the trial count")
    dispersion = stdev(trials) if len(trials) > 1 else 0.0
    benchmark = 0.0
    if n > 1:
        gamma = 0.5772156649015329
        normal = NormalDist()
        benchmark = dispersion * (
            (1 - gamma) * normal.inv_cdf(1 - 1 / n)
            + gamma * normal.inv_cdf(1 - 1 / (math.e * n))
        )
    moments = _multiple_moments(changes, risk_free)
    result = _multiple_score(moments, benchmark, "dsr")
    result.update(
        trials=len(trials),
        effective_trials=n,
        trial_sd=dispersion,
        psr_zero=_multiple_score(moments, 0.0, "psr")["psr"],
    )
    return result
