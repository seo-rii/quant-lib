# Compare forecasts and policies on shared observations
[한국어](forecast-comparison.ko.md) · [Index](../README.md) · [Python](../apthq/forecast.py) · [Tests](../tests/test_forecast.py)

## Which frozen forecast made the smaller error?

Build one row per asset and scheduled decision. Align the two forecasts by asset, decision, horizon and target end before joining. Use one candidate and horizon per call. Supply one realized target and availability for both. `target_end` and `available_at` can differ. Keep fold, fit_id and candidate_id, including the baseline in your trial manifest. Use integer timestamps in JSON. An outcome must be released by `as_of`. A target of zero is observable data.

```python
from apthq.forecast import loss_table, interval_score

rows = [
    dict(
        asset="A",
        decision=t,
        horizon=1,
        target_end=t + 1,
        available_at=a,
        prediction=p,
        reference=2,
        actual=0,
        candidate_id="fixed",
        fold=0,
        fit_id="v1",
    )
    for t, (a, p) in enumerate([(1, 1), (7, 1), (3, 3), (4, 1)])
]
out = loss_table(rows, as_of=3, lags=1)
assert out["differences"] == [3, None, -5, None]
assert out["hac"]["mean"] == -1
assert interval_score(3, 0, 2, alpha=0.1) == 22
```

At decision 0, baseline squared error 4 minus candidate error 1 gives 3. At decision 2 the difference is −5. Pending rows keep their place and hide the actual and net return. Supply a placeholder row for a date with no usable observations. The clock is row order after grouping, so irregular intervals represent events. Choose `warmup`, `missing`, `pending` or `ineligible` when appropriate. The default `ok` is also checked against publication time. Compare the same universe across candidates. Positive predeclared weights are renormalized among matched assets on each date. Inspect counts. Missingness can be informative.

Use `absolute` or `squared` for levels, `qlike` for a **variance** forecast and nonnegative realized proxy with a common floor, `brier` or `log` for binary outcomes and probabilities. Log loss clips only after validating [0,1]. Supply execution cost, actual position and net return separately. [forecast_lab.py](../examples/forecast_lab.py) prespecifies alternating directions, immediate trades and a 10 bp one-way fee. Running `python3 -m examples.forecast_lab` gives mean squared-error improvement 9.90×10⁻⁷ but a net return of −1.1945% against cash at 0%. This is a constructed counterexample.

## What can the statistic answer?

|Question|Use|Limit|
|---|---|---|
|Is a mean loss difference positive?|`loss_table` with [HAC](factors.en.md), check lags near h−1 and longer|A normal interval for two forecast sequences. No small-sample DM or nested-model Clark–West correction. See [Diebold](https://www.nber.org/papers/w18391).|
|Could sign randomness produce this best score?|[null_search](nulls.en.md)|Reruns selection under a particular null. [PBO](overfit.en.md) instead measures rank instability across splits.|
|Can any candidate beat the benchmark in mean loss?|`spa` on a T × K matrix of baseline minus candidate losses|Fixed candidates, aligned additive losses. Presumes weak dependence and a defensible block length.|
|Which models survive a range test?|`mcs` on aligned losses, smaller is better|Failure to eliminate a model does not establish equality.|
|How variable is a Sharpe difference?|`paired_sharpe` on excess returns|Percentile interval recomputed with paired indices. Inspect degenerate draws, which are excluded.|
|Can the evaluation stop early?|`bounded_sequence` on independent whole-path differences with known fixed bounds and common expectation|Hoeffding at α/[n(n+1)] and a union bound. Never estimate bounds from the observed extremes. See [confidence sequences](https://arxiv.org/abs/1810.08240).|

For [SPA](https://arch.readthedocs.io/en/stable/multiple-comparison/generated/arch.bootstrap.SPA.html) and [MCS](https://doi.org/10.3982/ECTA5771), `block_indices(n, block, samples, seed)` starts uniformly and restarts with probability 1/block, otherwise continuing circularly. Pass a fixed `indices` matrix to reproduce the same draws across implementations. Column means and pair differences use the sample SD of the bootstrapped means for studentization. SPA compares max(0, mean/SE) to a bootstrap maximum. Center columns whose observed statistic is at least −√(2 log log T). Retain the negative mean of worse alternatives. Zero columns are reported and ignored. MCS uses the largest absolute standardized pair difference, dropping the model with the largest adverse difference when rejected. Identical paths tie. Other zero-variance contrasts fail. Tail fractions include ties and add one to numerator and denominator. `spa` also returns `expected_blocks` = T/block. Few blocks understate the bootstrap standard error and reject too often. With independent normal loss differences, K = 5, 199 draws and a nominal 5% level, measured rejection rates were 20% at T/block = 6 (120/20), 16% at 12, 10% at 24 and 6.5% at 50, and 6.5% with block = 1 (400 runs each). Read the p-value as optimistic below about 50 blocks. These research routines are independent implementations with explicit conventions. Refit on original chronological data for inference about model selection.

Use 4–50,000 complete dates, 1–32 columns, at most 2 million index cells and 10 million resampled loss cells. MCS additionally limits K³ × samples to 8 million. Time is O(TKB) plus O(K³B) for MCS. Index and mean storage is O((T+K)B), pair contrasts O(K²B). Per-date scoring uses up to 50,000 rows in Python or 256 in the tool. HAC adds O(T × lags). Never slice path utility or splice inventory and queue states. Simulate full policies on common exogenous paths for nonadditive objectives.

## Serial dependence and intervals

`sum_sharpe` uses n-denominator autocovariances and qμ / √[qγ₀ + 2Σ(q−k)γₖ] for arithmetic sums. Unstable near-zero variance returns no estimate. See [Lo](https://rpc.cfainstitute.org/research/financial-analysts-journal/2002/the-statistics-of-sharpe-ratios). The [interval score](https://sites.stat.washington.edu/raftery/Research/PDF/Gneiting2007jasa.pdf) adds 2/α times distance outside the interval to its width. [ARIMA](autoreg.en.md) compares it against training-only empirical h-step changes.

`adaptive_intervals` uses a separate fixed calibration sample of absolute errors. Decisions are 0 through as_of−1, capped at N. Resolve outcomes in publication order before the next decision. After a revealed miss indicator m, update level by step × (α−m) and clip to [0,1]. The finite empirical rank is clipped to 1..Ncal. Inspect realized misses, widths and scores across regimes. This bounded variant is inspired by [Gibbs and Candès](https://arxiv.org/abs/2106.00170). Delays and clipping change the theory. No pointwise conditional guarantee is claimed.
