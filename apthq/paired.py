"""Paired comparison of two programs scored on the same seeds.

Reads judge logs with `(seed N): score X` lines, or two columns `seed,score`. A seed that has an
error line, or the bare `score 0` a judge prints for a rejected run, counts as a failed run with
score 0. Seeds are treated as independent.
"""

import math
import re
from pathlib import Path
from statistics import NormalDist, fmean, stdev

LINE = re.compile(r"\(seed (\d+)\):\s*(.*)")
SCORE = re.compile(r"score (\S+?)(?:,|$)")
MIN_PAIRS = 30
POWER = (NormalDist().inv_cdf(0.975) + NormalDist().inv_cdf(0.8)) ** 2


def read_scores(path):
    """Return ({seed: score}, [failed seeds])."""
    text = Path(path).read_text(encoding="utf-8-sig", errors="replace")
    scores, failed = {}, []

    def store(seed, raw):
        value = float(raw)
        if not math.isfinite(value):
            raise ValueError(f"{path}: seed {seed} has a non-finite score")
        if scores.setdefault(seed, value) != value:
            raise ValueError(f"{path}: seed {seed} has two different scores")

    found = LINE.findall(text)
    if found:
        for seed, detail in found:
            match = SCORE.match(detail)
            if match:
                store(seed, match[1])
            if (not match or match[1] == "0") and seed not in failed:
                failed.append(seed)
        for seed in failed:
            store(seed, 0.0)
    else:
        for number, line in enumerate(text.splitlines()):
            cells = [c for c in re.split(r"[,\s]+", line.strip()) if c]
            if not cells or (number == 0 and cells == ["seed", "score"]):
                continue
            if len(cells) != 2 or not cells[0].isdigit():
                raise ValueError(f"{path}: expected judge lines or seed,score rows")
            if cells[0] in scores:
                raise ValueError(f"{path}: seed {cells[0]} is repeated")
            store(*cells)
    if not scores:
        raise ValueError(f"{path}: no scores found")
    return scores, failed


def paired(baseline, candidate, target=None):
    """Compare {seed: score} maps. `pairs_needed` gives 80% power at two-sided 5%."""
    if target is not None and not (math.isfinite(target) and target > 0):
        raise ValueError("target must be positive")
    seeds = [s for s in baseline if s in candidate]
    if len(seeds) < 2:
        raise ValueError("need at least two common seeds")
    diffs = [candidate[s] - baseline[s] for s in seeds]
    mean, sd = fmean(diffs), stdev(diffs)
    se = sd / math.sqrt(len(diffs))
    z = mean / se if se else None
    effect = target if target is not None else abs(mean)
    if not se:
        verdict = "better" if mean > 0 else "worse" if mean < 0 else "identical"
    elif len(diffs) < MIN_PAIRS or abs(z) < NormalDist().inv_cdf(0.975):
        verdict = "undecided"
    else:
        verdict = "better" if mean > 0 else "worse"
    return {
        "pairs": len(diffs),
        "unmatched": len(baseline) + len(candidate) - 2 * len(diffs),
        "baseline_mean": fmean(baseline[s] for s in seeds),
        "candidate_mean": fmean(candidate[s] for s in seeds),
        "difference": mean,
        "se": se,
        "z": z,
        "interval95": [mean - 1.959964 * se, mean + 1.959964 * se],
        "wins": sum(d > 0 for d in diffs),
        "losses": sum(d < 0 for d in diffs),
        "pairs_needed": math.ceil(POWER * sd * sd / effect**2) if se and effect else None,
        "verdict": verdict,
    }


def compare_files(baseline, candidate, target=None):
    base, base_failed = read_scores(baseline)
    cand, cand_failed = read_scores(candidate)
    return {
        "baseline": str(baseline),
        "candidate": str(candidate),
        "failed": {"baseline": len(base_failed), "candidate": len(cand_failed)},
        **paired(base, cand, target),
    }
