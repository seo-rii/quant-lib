"""Paired comparison of two programs scored on the same independent seeds."""

import math
import re
from pathlib import Path
from statistics import NormalDist, fmean, stdev

from .metrics import _numbers

LINE = re.compile(r"(?:Market [0-9]+ )?\(seed ([0-9]+)\):\s*(.+)")
SCORE = re.compile(
    r"score ([^,\s]+)(?:,\s*final cash ([^,\s]+))?(?:,\s*perfect-information score ([^,\s]+))?"
)
COLUMNS = re.compile(r"([0-9]+)(?:\s*,\s*|\s+)([^,\s]+)")
MIN_PAIRS = 30
CRITICAL = NormalDist().inv_cdf(0.975)
POWER = (CRITICAL + NormalDist().inv_cdf(0.8)) ** 2


def read_scores(path):
    """Read judge output or two seed,score columns. Return scores and failed seeds."""
    text = Path(path).read_text(encoding="utf-8-sig")
    judge = "(seed " in text
    scores, failed, errors = {}, {}, {}
    reported_failures = 0
    for number, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if not line:
            continue
        if judge:
            if line.startswith("Average score:") and math.isfinite(
                float(line.partition(":")[2])
            ):
                continue
            if re.fullmatch(r"Failed markets: [0-9]+", line):
                reported_failures += int(line.split()[-1])
                continue
            row = LINE.fullmatch(line)
            if not row:
                raise ValueError(f"{path}:{number}: expected a judge result")
            seed, detail = str(int(row[1])), row[2]
            if re.fullmatch(r"Day [0-9]+: .+", detail):
                if seed in errors:
                    raise ValueError(f"{path}: seed {seed} has repeated errors")
                errors[seed] = None
                continue
            result = SCORE.fullmatch(detail)
            if not result:
                raise ValueError(f"{path}:{number}: expected the program score")
            raw, cash, oracle = result.groups()
            if any(x is not None and not math.isfinite(float(x)) for x in (cash, oracle)):
                raise ValueError(f"{path}:{number}: invalid judge result")
            # Rejections print a bare zero, possibly followed by the optional oracle score.
            # A valid zero earns a final cash field and must not be marked as a failure.
            if raw == "0" and cash is None:
                failed[seed] = None
        else:
            if not scores and re.fullmatch(r"seed(?:\s*,\s*|\s+)score", line):
                continue
            row = COLUMNS.fullmatch(line)
            if not row:
                raise ValueError(f"{path}:{number}: expected seed,score")
            seed, raw = str(int(row[1])), row[2]
        if seed in scores:
            raise ValueError(f"{path}: seed {seed} is repeated")
        value = float(raw)
        if not math.isfinite(value):
            raise ValueError(f"{path}: seed {seed} has a non-finite score")
        scores[seed] = value

    # stderr may arrive before or after stdout, or without a matching score line.
    for seed in errors:
        if seed in scores and seed not in failed:
            raise ValueError(f"{path}: seed {seed} has both a valid result and an error")
        scores[seed] = 0.0
        failed[seed] = None
    if reported_failures > len(failed):
        raise ValueError(f"{path}: missing failed runs")
    if not scores:
        raise ValueError(f"{path}: no scores found")
    return scores, list(failed)


def paired(baseline, candidate, target=None):
    """Compare {seed: score} maps. Plan total pairs for 80% power at two-sided 5%."""
    if target is not None and _numbers([target])[0] <= 0:
        raise ValueError("target must be positive")
    _numbers(baseline.values())
    _numbers(candidate.values())
    seeds = [s for s in baseline if s in candidate]
    n = len(seeds)
    if n < 2:
        raise ValueError("need at least two common seeds")
    unmatched = len(baseline) + len(candidate) - 2 * n
    diffs = _numbers(candidate[s] - baseline[s] for s in seeds)
    mean = fmean(diffs)
    # Keep squared differences in range on Python versions that square in float.
    exponent = math.frexp(max(map(abs, diffs)))[1]
    sd = math.ldexp(stdev(math.ldexp(d, -exponent) for d in diffs), exponent)
    se = sd / math.sqrt(n)
    z = mean / se if se else None
    interval = [mean - CRITICAL * se, mean + CRITICAL * se]
    if unmatched or n < MIN_PAIRS:
        verdict = "undecided"
    elif not sd and not mean:
        verdict = "identical"
    elif interval[0] <= 0 <= interval[1]:
        verdict = "undecided"
    else:
        verdict = "better" if mean > 0 else "worse"

    effect = target if target is not None else abs(mean)
    needed = None
    if sd and effect:
        ratio = sd / effect
        estimate = POWER * ratio * ratio
        if math.isfinite(estimate):
            needed = max(MIN_PAIRS, math.ceil(estimate))

    return {
        "pairs": n,
        "unmatched": unmatched,
        "baseline_mean": fmean(baseline[s] for s in seeds),
        "candidate_mean": fmean(candidate[s] for s in seeds),
        "difference": mean,
        "se": se,
        "z": z,
        "interval95": interval,
        "wins": sum(d > 0 for d in diffs),
        "losses": sum(d < 0 for d in diffs),
        "pairs_needed": needed,
        "verdict": verdict,
    }


def compare_files(baseline, candidate, target=None):
    base, base_failed = read_scores(baseline)
    cand, cand_failed = read_scores(candidate)
    result = paired(base, cand, target)
    if base_failed or cand_failed:
        result["verdict"] = "undecided"
    return {
        "baseline": str(baseline),
        "candidate": str(candidate),
        "failed": {"baseline": len(base_failed), "candidate": len(cand_failed)},
        **result,
    }
