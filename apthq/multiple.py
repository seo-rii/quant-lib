"""Selection diagnostics for a prespecified family of tests and per-bar Sharpe ratios.

Original implementations informed by local quant study notes, chapters 3
(validation) and 17 (experiment logs), and these web references:
https://www.statsmodels.org/stable/generated/statsmodels.stats.multitest.multipletests.html
https://stat.ethz.ch/R-manual/R-devel/library/stats/html/p.adjust.html
Bailey and López de Prado (2014), equations 1 and 2:
https://davidhbailey.com/dhbpapers/deflated-sharpe.pdf
Minimum track record length, standard form from Bailey and López de Prado (2012),
located by web search: https://www.risk.net/journal-risk/2223785/sharpe-ratio-efficient-frontier
Reporting fields after https://papers.ssrn.com/abstract=5520741 (abstract only).
"""

import math
from fractions import Fraction
from statistics import NormalDist, fmean, stdev

from .metrics import _numbers


def test_budget(assets, simulations=199, observations=120, directions=1, windows=1, alpha=0.05):
    """Plan a family of pair tests before observing p-values or selecting pairs.

    The plus-one Monte Carlo floor must reach Holm's first threshold.
    Feasibility applies the per-call bounds of pairs.engle_granger.
    """
    if any(
        type(v) is not int or v < 1
        for v in (assets, simulations, observations, directions, windows)
    ):
        raise ValueError("positive integer counts required")
    if assets < 2 or observations < 16 or not 0 < _numbers([alpha])[0] < 1:
        raise ValueError("need at least two assets, 16 observations and alpha in (0,1)")
    pairs = assets * (assets - 1) // 2
    family = pairs * directions * windows
    # Preserve the decimal threshold at equality, e.g. 0.05 / 10 = 1/200.
    threshold = Fraction(str(alpha)) / family
    minimum = math.ceil(1 / threshold) - 1
    cap = min(1999, 2_000_000 // observations) if observations <= 50000 else 0
    warnings = []
    if simulations < minimum:
        warnings.append("Monte Carlo resolution cannot reach the first Holm cutoff")
    if not 19 <= simulations <= 1999:
        warnings.append("engle_granger requires 19..1999 simulations")
    if observations * simulations > 2_000_000:
        warnings.append("observations x simulations exceeds 2M")
    if observations > 50000:
        warnings.append("engle_granger limits observations to 50000")
    if minimum > 1999:
        warnings.append("required simulations exceed 1999")
    if minimum * observations > 2_000_000:
        warnings.append("observations x required simulations exceeds 2M")
    return {
        "assets": assets,
        "pairs": pairs,
        "directions": directions,
        "windows": windows,
        "family_size": family,
        "alpha": alpha,
        "observations": observations,
        "simulations": simulations,
        "min_pvalue": 1 / (simulations + 1),
        "first_holm": float(threshold),
        "min_simulations": minimum,
        "resolution_sufficient": simulations >= minimum,
        "max_simulations": cap,
        "feasible": max(19, minimum) <= cap,
        "requested_feasible": 19 <= simulations <= cap,
        "warnings": warnings,
    }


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
    if type(n) not in (int, float) or not 1 <= n <= len(trials):
        raise ValueError("effective_trials must be a number from 1 to the trial count")
    dispersion = stdev(trials) if len(trials) > 1 else 0.0
    benchmark = 0.0
    if n > 1:
        gamma = 0.5772156649015329
        normal = NormalDist()
        # The approximation turns negative for fractional counts just above one.
        benchmark = dispersion * max(
            0.0,
            (1 - gamma) * normal.inv_cdf(1 - 1 / n)
            + gamma * normal.inv_cdf(1 - 1 / (math.e * n)),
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


def sharpe_inference(changes, benchmark=0.0, risk_free=0.0, confidence=0.95, lags=0):
    """Per-interval Sharpe with a moment-adjusted interval and minimum track record.

    lags > 0 widens the error by the Bartlett long-run variance ratio of the returns.
    That ratio is an approximation for serial dependence, not a full GMM estimate.
    """
    xs = _numbers(changes, 4)
    n = len(xs)
    _numbers([benchmark, confidence])
    if not 0 < confidence < 1 or type(lags) is not int or not 0 <= lags < n:
        raise ValueError("confidence in (0,1) and 0 <= lags < observations required")
    moments = _multiple_moments(xs, risk_free)
    mean = fmean(xs)
    dev = [x - mean for x in xs]
    base = math.fsum(d * d for d in dev)
    ratio = 1.0 + 2.0 * math.fsum(
        (1 - k / (lags + 1)) * math.fsum(dev[i] * dev[i - k] for i in range(k, n)) / base
        for k in range(1, lags + 1)
    )
    if ratio <= 0:
        raise ValueError("nonpositive long-run variance ratio, use fewer lags")
    error = moments["standard_error"] * math.sqrt(ratio)
    normal = NormalDist()
    width = normal.inv_cdf(0.5 + confidence / 2) * error
    sharpe = moments["sharpe"]
    needed = None
    if sharpe > benchmark:
        # Bailey and Lopez de Prado: observations for PSR(benchmark) to reach confidence.
        # A positive Sharpe gap already meets any one-sided target up to 50%.
        required_z = max(0.0, normal.inv_cdf(confidence))
        needed = (
            1
            + moments["standard_error"] ** 2
            * (n - 1)
            * ratio
            * (required_z / (sharpe - benchmark)) ** 2
        )
    result = _multiple_score(dict(moments, standard_error=error), benchmark, "psr")
    result.update(
        standard_error=moments["standard_error"],
        adjusted_standard_error=error,
        dependence_ratio=ratio,
        lags=lags,
        confidence=confidence,
        interval=[sharpe - width, sharpe + width],
        min_track_record=needed,
        track_record_met=needed is not None and n >= needed,
    )
    return result
