# Cross-sectional factor diagnostics

[한국어](factors.ko.md) · [Implementation](../apthq/factors.py) · [Tests](../tests/test_factors.py) · [Replay](research.en.md)

Use `factor_report(prices, scores, horizons=(1, 5, 10), quantiles=3, lag=1)` to evaluate one score across instruments. Higher scores indicate a higher expected return. Supply two aligned time × asset matrices, oldest observation first and a fixed asset per column. Prices must be positive and finite. Scores may be signed. In Python, mark unavailable scores as `None`, including indicator warmup. Zero counts as a real observation.

```python
from apthq.factors import factor_report, ranks

assert ranks([1, 2, 2, 3]) == [1.0, 2.5, 2.5, 4.0]
prices = [[95, 102, 95, 97], [100] * 4, [100, 110, 130, 140]]
scores = [[1, 2, 2, 3], [1, 2, 2, 3], [1, 2, 2, 3]]
out = factor_report(prices, scores, horizons=[1, 2], quantiles=2, lag=1)
one = out["horizons"]["1"]
assert one["ic_n"] == 1 and one["icir"] is None
assert abs(one["spread"] - 0.2) < 1e-12
assert out["horizons"]["2"]["rank_ic"] is None
```

### Interpret the example

At time 0 you observe the scores. With lag 1, enter at time 1 and exit at time 2 for horizon 1. Gross individual returns are 0%, 10%, 30% and 40%. The two middle assets have tied scores, so each of the two buckets receives half of their combined weight. The low bucket earns 10% and the high bucket 30%. The spread is 20 percentage points. Only one forward window fits, so a sample standard deviation and ICIR are unavailable. The longer horizon has no observable return.

## What the fields measure

Each string key h in `horizons` uses forward simple returns P[t+lag+h]/P[t+lag] − 1 for scores at t. Set lag to zero only if the contemporaneous price can be used for execution. Forward returns are retrospective labels. Never use the diagnostics as features at t.

| Field | Definition |
|---|---|
| `available_rows`, `missing_scores` | Number of possible decision dates for this horizon, and panel-wide missing score count at the top level |
| `rank_ic`, `ic_n` | Equal-date mean of Spearman correlations between scores and future returns, and count of valid dates. Exclude missing scores, fewer than two assets and constant score or return vectors. |
| `ic_sd`, `icir`, `hit_rate` | Sample deviation of daily or per-bar IC, mean IC divided by that deviation, and fraction of valid dates with positive IC. No annualization. Undefined ratios are null. |
| `quantile_returns`, `spread`, `spread_n` | Equal-date average return per bucket, low to high, highest minus lowest and valid date count. Require at least as many valid scores as buckets and some score variation. Constant returns still contribute a zero spread. |
| `signal_autocorrelation`, `autocorrelation_n` | Mean cross-sectional rank correlation of scores at t and t+h and valid pair count. Re-rank on the common available assets. This uses the entire score panel independently of execution lag. |

`ranks(values)` takes finite numbers, retains original ordering and assigns the average of one-based tied ranks. IC is Pearson correlation of these ranks on **both** sides. Equal scores split every bucket boundary proportionally. If three assets form two buckets, each bucket has 1.5 units of weight. Permuting asset columns together preserves the statistics.

Compare `rank_ic` across horizons for predictive decay. Separately, `signal_lag1` measures persistence of score ordering. `signal_half_life` is log(0.5)/log(signal_lag1) in observation intervals under an AR(1) approximation. It is defined only for a lag-one estimate strictly between zero and one and nonnegative, nonincreasing estimates at the other observed lags. It can change when horizons are added. Persistent scores can have poor predictive IC.

## Practical checks

Inspect sample counts and compare the same evaluation dates across candidate factors. Multi-period forward returns can overlap. ICIR is descriptive, and overlapping windows undermine independent-sample inference. Compare nonoverlapping decisions or resample contiguous blocks. Quantile spreads exclude costs, short constraints, capital normalization and turnover. Use `alpha_replay` for a net portfolio comparison or pass precomputed numeric scores to the `factor_report` tool. For missing scores use Python `None` or inline JSON `null`.

Allow 2–50,000 rows, at least two assets, up to 200,000 cells per matrix, 1–16 distinct positive integer horizons and 2–20 buckets. Rows × assets × horizon count must be at most 1,000,000. Ranking takes O(N log N) per cross-section.

## Sources

The local notes `kaist/lect/docs/quant/04_factor_research.md` cover signal decay and timing. The companion chapter `06_backtesting_and_diagnostics.md` covers IC, ICIR and spread. The public [Alphalens performance reference](https://alphalens.ml4trading.io/api-reference.html#module-alphalens.performance) also describes rank IC and factor autocorrelation. Fractional tie handling and the half-life filter above specify this implementation.

## Date alignment and uncertainty

Pass ordered dates and details=True to include decision labels, execution and valuation indices, valid asset counts, effective bucket mass (fractional under ties), IC and quantile returns per eligible date. Missing IC stays None. Match dates across candidates before comparison. For each horizon a chosen hac_lags adds uncertainty for the **mean** IC. Rows with unavailable future prices at the end are outside the eligible set.

```python
from apthq.factors import factor_report
from apthq.inference import hac_mean
from apthq.alpha import factor_experiment

p = [[1, 1], [2, 1], [2, 2], [2, 3]]
s = [[1, 2]] * 4
r = factor_report(p, s, [1], 2, lag=0, dates=list("abcd"), details=True, hac_lags=1)
assert r["horizons"]["1"]["observations"][0]["ic"] == -1
assert r["horizons"]["1"]["hac"]["nobs"] == 3
print(hac_mean([0.01, 0.02, -0.02], lags=1, benchmark=[0, 0.01, 0]))
print(factor_experiment(p, s, holding=2, cap=0.25, options={"fee_bps": 2})["stats"])
```

For [Newey–West](https://www.nber.org/papers/t0055), set z to deviations from the observed mean, zero on missing rows without collapsing elapsed bars. The SE is the square root of Σz² + 2Σₖ(1−k/(L+1))Σₜ zₜ zₜ₋ₖ, divided by the number of valid dates. No finite-sample correction. The normal interval assumes enough regular observations, weak dependence and meaningful missingness. Constant samples have zero SE and no interval. Fewer than two values or L ≥ valid count yields insufficient. Check multiple bandwidths including h−1 for overlapping h-bar labels. Dependence can extend further.

`neutralize` removes available group means then projects out within-group styles by reorthogonalized QR, rejecting singular designs. `factor_experiment` takes time-indexed groups, styles and optional betas. Supply only contemporaneously available exposures. Holding H equally funded cohorts leaves cash during warm-up. Scale all positions to the per-name cap, then apply the lag and [costs](costs.en.md). Long-only clipping changes neutrality. Missing scores block new allocations, existing sleeves run off. This assumes every trade can execute. For halts use an explicit order simulator. The mean rank change uses the common names. Drift, terminal exits and fees affect realized turnover even if ranks stay unchanged. Net, gross, beta and squared normalized concentration describe executed positions.

[Integer trace](../examples/factor_trade.py) converts scores 3,1,2 into half capital in A. With 1,000 cash and mid 100, bid/ask 99/101, request 5 and fill 3 at 101. Cancel two, pay .303, mark at 104. Net P&L is 8.697 with no additional spread charge.

### Distinguish roundoff from a new trade

Pass `details=True` to `neutralize` for `residuals`, available count, style rank, status and L2 norms. The location of each missing score is preserved. Each group's minimum anchors its differences before compensated mean subtraction. This avoids subtracting a rounded, large group mean directly. Styles are projected out twice using an orthonormal basis. See [Python summation and floating-point spacing](https://docs.python.org/3/library/math.html#math.ulp).

`original_norm` measures the available input. `centered_norm` follows group demeaning. `residual_norm` is measured after projection **before** zeroing. The cutoff is the larger of twice the L2 norm of the input floating-point spacings and 10⁻¹² times `centered_norm`. There is no fixed minimum score in currency units. Numerically flat rows are `flat`, negligible residuals are `explained`, empty rows are `missing` and usable signals are `ok`. A rank-deficient design raises an error.

```python
from apthq.alpha import factor_experiment
from apthq.inference import neutralize

x, styles = [1, 2, 3], [[1], [2], [3]]
fit = neutralize(x, styles=styles, details=True)
assert fit["status"] == "explained"
assert fit["residual_norm"] <= fit["tolerance"]
trial = factor_experiment(
    [[100] * 3] * 3, [x] * 3, styles=[styles] * 3, options={"lag": 0, "fee_bps": 2}
)
assert trial["stats"]["turnover"] == trial["stats"]["trading_cost"] == 0
```

`factor_experiment` reports status counts, the latest diagnostic and the latest **new** sleeve under `neutralization`. A zero new sleeve leaves unexpired cohorts in the combined `latest_target`. Exiting an older holding can still incur costs.
