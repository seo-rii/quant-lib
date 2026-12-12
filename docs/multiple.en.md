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

`deflated_sharpe(changes, trial_sharpes, effective_trials=None, risk_free=0)` substitutes a zero-skill expected maximum benchmark. Supply all trial Sharpe ratios including the selected one on the same sample, cost assumptions and **per-bar** units. Use periods=1 in performance. For effective count N > 1 and cross-trial sample deviation s, B ≈ s[(1−γ)Φ⁻¹(1−1/N)+γΦ⁻¹(1−1/(Ne))], γ ≈ 0.577216. One effective trial or zero dispersion gives B = 0. Compare dsr with psr_zero.

The default treats all trials as independent. A justified integer effective count between one and the full count can be supplied. The function cannot infer dependence from a list of Sharpes. The maximum approximation can be inaccurate for small N. Both scores rely on stable return moments and independence over time. They are normal approximations, with no posterior interpretation or future performance guarantee.

## References

Local quant notes, chapters 3 and 17, motivated the comparison family and experiment history. We checked [statsmodels](https://www.statsmodels.org/stable/generated/statsmodels.stats.multitest.multipletests.html) and [R p.adjust](https://stat.ethz.ch/R-manual/R-devel/library/stats/html/p.adjust.html) for the corrections and [Bailey and López de Prado, equations 1–2](https://davidhbailey.com/dhbpapers/deflated-sharpe.pdf) for the selection benchmark.

Define the hypothesis family before selection. Keep failures, repeated parameters and follow-ups under one family ID. Report sensitivity of effective_trials. An eigenvalue heuristic alone cannot justify a trial count. Use paired differences and [HAC](factors.en.md) to assess **mean** differences. For Sharpe itself see [Lo](https://rpc.cfainstitute.org/research/financial-analysts-journal/2002/the-statistics-of-sharpe-ratios). Substituting an effective sample size into PSR does not provide dependence-robust Sharpe inference.
