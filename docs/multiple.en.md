# Multiple testing and Sharpe selection bias

[한국어](multiple.ko.md) · [Source](../apthq/multiple.py) · [Tests](../tests/test_multiple.py)

Before looking at a ranking, define the family of alternatives and record all trials, including losing parameters. Reserve an untouched chronological test segment. Correction cannot fix a look-ahead error or a test set reused for tuning.

```python
from apthq.multiple import adjust_pvalues, probabilistic_sharpe, deflated_sharpe

p = [0.01, 0.001, 0.04, 0.03, 0.08]
assert adjust_pvalues(p, "holm")["discoveries"] == 2
assert adjust_pvalues(p, "bh")["discoveries"] == 4
r = [0.01, -0.02, 0.04, -0.01, 0.02, 0.01]
fixed = probabilistic_sharpe(r)
search = deflated_sharpe(r, [-0.2, 0.1, fixed["sharpe"]])
print(fixed["psr"], search["benchmark"], search["dsr"])
```

This six-observation arithmetic example gives approximately 0.8083, 0.2516 and 0.6214. Such a short sample provides little evidence for an asymptotic test.

## One family of p-values

`adjust_pvalues(pvalues, method="holm", alpha=.05)` expects valid raw p-values in [0,1]. It restores input order. A rejected null has adjusted p ≤ alpha. For m tests and ascending ranks i starting at one, clip each adjustment at one.

| Method | Calculation | Error criterion |
|---|---|---|
| bonferroni | m × p | Probability of any false rejection, arbitrary dependence |
| holm | Running maximum of (m−i+1) × sorted p | Same family-wise guarantee, step-down |
| bh | Reverse running minimum of m × sorted p / i | Expected fraction of false discoveries under independence or appropriate positive dependence |

Do not assume that correlated strategy variants satisfy the BH condition. For arbitrarily dependent tests prefer Holm. A raw p-value needs a valid null model, including treatment of serial dependence and overlapping horizons.

## Per-interval Sharpe

`probabilistic_sharpe(changes, benchmark=0, risk_free=0)` uses at least four nonconstant net simple returns and a per-bar risk-free return. Sharpe S divides mean excess return by **sample** standard deviation. Skewness g and Pearson kurtosis k use standardized empirical central moments (divisor T, Gaussian k = 3). Standard error is √[(1−gS+(k−1)S²/4)/(T−1)]. Given benchmark B the score is Φ((S−B)/SE). The one-sided upper-tail p-value is computed separately for numerical stability.

`deflated_sharpe(changes, trial_sharpes, effective_trials=None, risk_free=0)` substitutes a zero-skill expected maximum benchmark. Supply all trial Sharpe ratios including the selected one on the same sample, cost assumptions and **per-bar** units. Use periods=1 in performance. For effective count N > 1 and cross-trial sample deviation s, B ≈ s[(1−γ)Φ⁻¹(1−1/N)+γΦ⁻¹(1−1/(Ne))], γ ≈ 0.577216. One effective trial or zero dispersion gives B = 0. effective_trials accepts any real number from 1 to the trial count. Where the approximation turns negative for a count just above 1, B is set to 0. Compare dsr with psr_zero.

The default treats all trials as independent. A justified effective count between one and the full count can be supplied. The function cannot infer dependence from a list of Sharpes. The maximum approximation can be inaccurate for small N. Both scores rely on stable return moments and independence over time. They are normal approximations, with no posterior interpretation or future performance guarantee.

## References

Local quant notes, chapters 3 and 17, motivated the comparison family and experiment history. We checked [statsmodels](https://www.statsmodels.org/stable/generated/statsmodels.stats.multitest.multipletests.html) and [R p.adjust](https://stat.ethz.ch/R-manual/R-devel/library/stats/html/p.adjust.html) for the corrections and [Bailey and López de Prado, equations 1–2](https://davidhbailey.com/dhbpapers/deflated-sharpe.pdf) for the selection benchmark.

Define the hypothesis family before selection. Keep failures, repeated parameters and follow-ups under one family ID. Report sensitivity of effective_trials. An eigenvalue heuristic alone cannot justify a trial count. Use paired differences and [HAC](factors.en.md) to assess **mean** differences. For Sharpe itself see [Lo](https://rpc.cfainstitute.org/research/financial-analysts-journal/2002/the-statistics-of-sharpe-ratios). Substituting an effective sample size into PSR does not provide dependence-robust Sharpe inference.

## Plan Monte Carlo resolution before scanning pairs

```python
from apthq.multiple import test_budget

plan = test_budget(6, simulations=199, observations=120)
assert plan["family_size"] == 15 and plan["min_simulations"] == 299
assert plan["feasible"] and not plan["resolution_sufficient"]
assert test_budget(5, directions=2, windows=3)["family_size"] == 60
```

For n assets the unordered pair count is n(n−1)/2. Multiply by regression directions and window choices to get family size m. Count both directions when trying both Y on X and X on Y. Include all additional variants or prior searches in the family definition. The [plus-one Monte Carlo rule](https://pubmed.ncbi.nlm.nih.gov/21044043/) has a floor of 1/(B+1). At least one [Holm](https://stat.ethz.ch/R-manual/R-devel/library/stats/html/p.adjust.html) rejection requires reaching α/m, so B must be at least ceil(m/α)−1. At α = 0.05 with one direction and one window the requirements are as follows.

| Assets | m | First cutoff | Minimum B |
| --- | --- | --- | --- |
| 5 | 10 | 0.005000 | 199 |
| 6 | 15 | 0.003333 | 299 |
| 14 | 91 | 0.000549 | 1,819 |
| 15 | 105 | 0.000476 | 2,099 |
| 20 | 190 | 0.000263 | 3,799 |

`resolution_sufficient` checks the requested B against this floor. `requested_feasible` checks the [pair test](pairs.en.md) limits for the requested B. `feasible` means **some** allowed B reaches the cutoff. Each call requires 16–50,000 observations, 19–1,999 simulations and observations × B ≤ 2 million. For 14 assets and 2,000 observations the cap falls to 1,000 and rejection becomes impossible. Inspect `warnings` before spending the budget.

Resolution alone says nothing about power or model validity. Holm permits dependence among valid p-values. Reusing the same seed and length creates a common simulated null distribution for these tests. Its estimation errors co-move, even across unrelated pairs. Count every prespecified test, check the reference model and fix the simulation budget before looking at p-values.

## Sharpe interval and minimum track record

`sharpe_inference(changes, benchmark=0, risk_free=0, confidence=0.95, lags=0)` returns the per-interval Sharpe S, the PSR standard error √[(1 − γ₃S + (γ₄ − 1)S²/4)/(T − 1)] and a two-sided normal interval. When S exceeds the benchmark S*, `min_track_record` estimates how many observations PSR needs to reach the confidence level. The formula is 1 + (1 − γ₃S + (γ₄ − 1)S²/4) × ratio × (z/(S − S*))² with z = max(0, Φ⁻¹(confidence)). For `confidence ≤ 0.5` the positive Sharpe gap already meets the one-sided target, so the formula gives its lower bound of 1. When S ≤ S*, the estimate is null. `track_record_met` is true only when an estimate exists and the current count reaches it.

A positive `lags` multiplies the standard error by the square root of `dependence_ratio` = 1 + 2Σ(1 − k/(lags+1))ρₖ, the Bartlett long-run variance ratio of the returns. The result feeds `adjusted_standard_error`, the interval, z and PSR. This approximates dependence in the mean only. Negative autocorrelation gives a ratio below one and a narrower interval. A nonpositive ratio is an error. At least four observations are required.

```python
from apthq.multiple import sharpe_inference

r = sharpe_inference([0.01, -0.02, 0.04, -0.01, 0.02, 0.01, 0.03, -0.01])
assert round(r["sharpe"], 4) == 0.4166 and round(r["standard_error"], 4) == 0.3783
assert r["interval"][0] < 0 < r["interval"][1] and not r["track_record_met"]
```

A per-interval Sharpe of 0.42 is indistinguishable from zero on eight observations. After choosing among candidates also read the [selection adjustment](#per-interval-sharpe). The minimum track record follows [Bailey and López de Prado](https://www.risk.net/journal-risk/2223785/sharpe-ratio-efficient-frontier). The reported fields follow [López de Prado, Lipton and Zoonekynd](https://papers.ssrn.com/abstract=5520741). The papers' numerical examples were not reproduced.
