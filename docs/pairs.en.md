# Pairs trading with a held-out period

[한국어](pairs.ko.md) · [Code](../apthq/pairs.py) · [Scenario runner](../examples/pairs_lab.py) · [Tests](../tests/test_pairs.py)

Run `python3 -m examples.pairs_lab` from the repository root. The experiment fixes costs and parameters before comparing independent log random walks, a shared trend with a stationary spread, and a structural break. All prices are synthetic. No data download or automatic pair selection occurs.

```python
from apthq.pairs import pairs_lab, pair_path, synthetic_pair

prices = synthetic_pair("break", n=300, seed=42)
lab = pairs_lab(
    **prices,
    formation=120,
    window=60,
    simulations=99,
    seed=104,
    options={"lag": 1, "fee_bps": 2, "slippage_bps": 1, "borrow_bps": 0.1},
)
print(lab["engle_granger"])
for method, row in lab["methods"].items():
    print(method, row["stats"]["total_return"], row["stats"]["turnover"], row["max_abs_z"])
path = pair_path(**prices, method="kalman", formation=120)
assert path["rows"][1]["beta"] == path["rows"][0]["filtered_beta"]
assert len(path["rows"]) == 180 and len(path["targets"]) == 300
```

## Fit, test, trade

1. Align positive Y and X closes to identical timestamps and currencies. Handle splits and stale prices explicitly. Pass vectors of equal length, up to 50,000 rows. The first F rows, `formation` (default 60, minimum 16), train the hedge. `pairs_lab` starts the trading account flat at F. The specified lag must be at least one, with at least lag + 2 holdout prices. The common starting assumptions are one bar of delay, 1 bp fees and 1 bp slippage. Pass `replay` options for other costs, borrow, band, ADV and liquidation. ADV uses initial equity units.
2. Estimate log Y = a + β log X + e. Regression direction matters. `engle_granger(y, x, simulations=199, seed=42)` uses all supplied rows, so pass only the formation slice when calling it directly. For an I(1) pair, regress Δe on lagged e with no intercept or augmentation lags. A more negative studentized slope favors stationary residuals. Ordinary regression and univariate unit-root cutoffs are inappropriate for these estimated residuals. See [Engle–Granger assumptions](https://www.statsmodels.org/stable/generated/statsmodels.tsa.stattools.coint.html) and [MacKinnon's critical-value research](https://www.econ.queensu.ca/research/working-papers/1227).
3. Each simulation draws two independent, driftless Gaussian walks in log space and repeats both regressions at the same sample size. `pvalue` = (1 + number of simulated statistics ≤ observed) / (1 + simulations). `critical_05` is the order statistic at floor(0.05 × (simulations + 1)), counted from 1. Prefer the p-value for ties. Use 19–1,999 simulations, with F × simulations ≤ 2 million. The reference is specific to this null. Serial correlation, non-Gaussian shocks, trends, searching many pairs or a break can distort interpretation. The diagnostic neither chooses a pair nor gates the replay.
4. `pair_path` returns `targets` aligned to the full series, zero during formation. `rows[i]` describes the observation at F+i. Enter against z when |z| ≥ entry (default 2), exit when the deviation shrinks to exit (default 0.5) or crosses through the center. A reversal closes first. Each target is recalculated using the current hedge, so turnover includes changes of β. Require 0 ≤ exit < entry.

| Method | Hedge and score at t |
| --- | --- |
| `ratio` | Baseline β = 1. Center and scale the log ratio by formation mean and sample SD. |
| `fixed` | Formation OLS coefficients and residual standard error, frozen. |
| `rolling` | OLS on [t−window, t), excluding the current row. Window defaults to 40 and must be 8–F. Trading rows × window ≤ 2 million. |
| `kalman` | Use the pre-update hedge and the innovation divided by its predictive SD. The updated coefficients inform the next bar. |

The two OLS approaches use the residual error scale with n−2 degrees of freedom. A nearly constant log X or degenerate regression residuals cause an explicit error. Each method in `pairs_lab` reports `replay` statistics, beta diagnostics, maximum |z| and maximum absolute net weight. Keep a separate final sample if choosing a method from these results.

## Causal filter and offline smoother

The [Kalman pairs model](https://portfoliooptimizationbook.com/book/15.6-kalman-pairs-trading.html) here uses random-walk intercept and slope. Log X is standardized with the formation population mean and SD. The initial state is formation OLS with covariance r/F × I. Each step adds q × I to the state covariance, with q = `process_variance` ≥ 0 (default 1e−5). The observation error has variance r = `observation_variance` > 0 (default 1e−4) in squared log units. Use training data to assess these settings.

`kalman_filter(y, x, formation, q, r)` returns one row per holdout price. `beta` and `intercept` use information through t−1 in original log coordinates, while `filtered_beta` and `filtered_intercept` include t. Appending future observations leaves earlier rows unchanged. `kalman_smoother` has a separate interface with `smoothed_beta` and `smoothed_intercept`. Its [RTS backward pass](https://users.aalto.fi/~ssarkka/course_s2014/handout6.pdf) can change past coefficients using later observations. Use it only for retrospective inspection. The trading API does not accept smoothed coefficients.

## From slopes to orders

`pair_weights(beta, side=1, mode="log", price_y=None, price_x=None, gross=1)` returns currency weights in Y,X order. Multiply the raw vector by side (−1, 0 or +1) and normalize its absolute sum to gross. A side of zero is flat.

| Mode | Raw exposures and interpretation |
| --- | --- |
| `log`, `returns` | [1, −β] hedges local log changes or return exposure to X. A log-level slope does not establish market beta neutrality. |
| `levels` | One unit of Y and −β units of X imply currency exposures [Pᵧ, −βPₓ]. Supply both positive prices. |
| `equal_dollars` | [1, −1] targets zero net currency exposure. |

For a cash equity account, divide equity × weight by each execution price, round for lots, then check borrowing, gross and cash limits again. A negative β can put both legs on the same side. The replay uses fractional weights. Actual borrow availability and asynchronous fills require a separate execution model.

In the example, the cointegrated and break cases share the same first 120 observations. Both have simulated p = 0.01. Their fixed-hedge holdout max |z| is about 4.01 versus 12.26 after a change at observation index 150. A tight formation relationship can fail after trading begins.
