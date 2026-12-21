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
2. Estimate log Y = a + β log X + e. Regression direction matters. `engle_granger(y, x, simulations=199, seed=42, lags=0)` uses all supplied rows, so pass only the formation slice when calling it directly. For an I(1) pair, regress Δe on lagged e with no intercept. `lags` adds that many lagged Δe terms and applies the same regression to every null path. It ranges from 0 to min(12, (length − 4) // 2). Serially correlated increments distort the zero-lag test badly. Over 120 independent random-walk pairs of 150 observations with MA(−0.6) increments and 99 null paths, the zero-lag test rejected 91% at a nominal 5% and `lags=4` rejected 4%. A more negative studentized slope favors stationary residuals. Ordinary regression and univariate unit-root cutoffs are inappropriate for these estimated residuals. See [Engle–Granger assumptions](https://www.statsmodels.org/stable/generated/statsmodels.tsa.stattools.coint.html) and [MacKinnon's critical-value research](https://www.econ.queensu.ca/research/working-papers/1227).
3. Each simulation draws two independent, driftless Gaussian walks in log space and repeats both regressions at the same sample size. `pvalue` = (1 + number of simulated statistics ≤ observed) / (1 + simulations). `critical_05` is the order statistic at floor(0.05 × (simulations + 1)), counted from 1. Prefer the p-value for ties. Use 19–1,999 simulations, with F × simulations ≤ 2 million. The reference is specific to this null. Serial correlation, non-Gaussian shocks, trends, searching many pairs or a break can distort interpretation. The diagnostic neither chooses a pair nor gates the replay.
4. `pair_path` returns `targets` aligned to the full series, zero during formation. `rows[i]` describes the observation at F+i. Enter against z when |z| ≥ entry (default 2), exit when the deviation shrinks to exit (default 0.5) or crosses through the center. A reversal closes first. Each target is recalculated using the current hedge, so turnover includes changes of β. Require 0 ≤ exit < entry.

With `lags > 0`, `engle_granger` raises `ValueError` if the lagged residual level and changes are linearly dependent within numerical precision. Repeating prices can cause this. Check the data for repeated sequences and consider fewer lags.

| Method | Hedge and score at t |
| --- | --- |
| `ratio` | Baseline β = 1. Center and scale the log ratio by formation mean and sample SD. |
| `fixed` | Formation OLS coefficients and residual standard error, frozen. |
| `rolling` | OLS on [t−window, t), excluding the current row. Window defaults to 40 and must be 8–F. Trading rows × window ≤ 2 million. |
| `kalman` | Use the pre-update hedge. z is the innovation divided by the root mean square of earlier innovations. The updated coefficients inform the next bar. |

`z_scale` sets the scale of the Kalman z. The default `"empirical"` starts from the sum of squared innovations of one filter pass over the formation rows, divided by F−2, and then updates an exponential mean with weight 1/F from innovations before t only. Each row reports it as `innovation_scale`. `"model"` divides by the model predictive deviation √`innovation_variance`. That value depends on q and r: on synthetic cointegrated data the z deviation was only 0.36–0.71, so `entry=2` rarely opened a trade. The default scale gives 0.94–1.04. Coefficients and `innovation_variance` are identical under both.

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

## Detecting a change and choosing a response

Before testing many pairs, use [test_budget](multiple.en.md) to check the Monte Carlo floor against the first Holm cutoff. A pair that passed a formation diagnostic can still break. The [change module](../apthq/change.py) separates a detector from an optional policy.

```python
from apthq.change import pair_alarm, stop_on_alarm
from apthq.pairs import pair_path, synthetic_pair
from apthq.backtest import replay

data = synthetic_pair("weak_break", n=300, seed=20000)
alarm = pair_alarm(**data, formation=120, threshold=38.511602783372275)
base = pair_path(**data, formation=120, method="fixed")["targets"]
stop = stop_on_alarm(base, alarm["first_alarm"])
prices = list(zip(data["y"], data["x"]))
for target in (base, stop):
    print(replay(prices[120:], target[120:], lag=1, fee_bps=1, slippage_bps=1)["stats"])
```

`pair_alarm` fits a fixed log hedge on the first F rows. For formation residuals e, estimate φ = Σ eₜ eₜ₋₁ / Σ eₜ₋₁² without an intercept. Set `prewhiten=False` for the raw detector with φ = 0. Scale s is the RMS of the F−1 errors eₜ − φ eₜ₋₁. Freeze the fit and use the last formation residual to start monitoring at t = F.

Following the [NIST tabular CUSUM](https://www.itl.nist.gov/div898/handbook/pmc/section3/pmc323.htm), feed u = (eₜ − φ eₜ₋₁)/s to `CUSUM(threshold, k=0.5).update(u)`. Starting from zero, update plus = max(0, plus + u − k) and minus = max(0, minus − u − k). Each update uses constant time and state, returns true on the first strict crossing of either statistic above h, and retains the running maximum. `cusum(values, threshold)` takes already standardized inputs. Indices start at zero. `pair_alarm` reports the absolute row or null. Estimating φ cannot guarantee independent innovations.

`stop_on_alarm` requests zero weights from the alarm row onward without modifying the original targets. A one-bar lag fills that request one bar later when possible. Exposure and queued orders can still cause losses before execution. Blocking new entries, scaling down or refitting after a pause are distinct policies requiring their own evaluation.

## Reproduce the synthetic experiment

```sh
python3 -m examples.change_lab --trials 20
python3 -m examples.change_lab --trials 2000
```

The [runner](../examples/change_lab.py) accepts 19–2,000 trials. Use 20 for a quick functionality check. Results below use 2,000 per scenario. Paths have 300 prices with F = 120. Index 150 changes log Y from the stable relationship to the broken one. `weak_break` moves a quarter of that log difference with the same shocks. This is a specific artificial shift.

Calibrate h separately on stable seeds 0–1,999 as rank ceil(0.95 × 2,001) = 1,901 of path maxima. Check detection on seeds 10,000–11,999. An early alarm precedes index 150. Delay is alarm index minus 150, conditional on detection at or after the change. A miss has no alarm. Early counts are identical in both break scenarios.

| Input | h | Stable false alarms | Early | Median delay, break / weak | Misses, break / weak |
| --- | --- | --- | --- | --- | --- |
| raw | 5 | 1,994 | 1,189 | 0 / 1 | 0 / 0 |
| raw | 109.9916 | 103 | 0 | 5 / 22 | 2 / 156 |
| AR(1) | 38.5116 | 94 | 0 | 2 / 14 | 0 / 142 |

Use separate seeds 20,000–21,999 for trading. Pair each base replay with its calibrated AR(1) stop on the same prices. Fix the hedge, entry 2, exit 0.5, lag 1, 1 bp fee and 1 bp slippage, zero borrow cost and terminal liquidation. Each arrow shows the mean from base to stop. Utility subtracts maximum drawdown from net total return. Turnover sums absolute traded exposure.

| Path | Net % | Drawdown % | Turnover | Utility % | Net difference ± MC SE, bp |
| --- | --- | --- | --- | --- | --- |
| cointegrated | 3.644 → 3.601 | 0.841 → 0.833 | 15.35 → 15.18 | 2.803 → 2.769 | −4.23 ± 0.77 |
| weak_break | 1.045 → 0.905 | 2.512 → 1.377 | 9.26 → 6.53 | −1.467 → −0.472 | −13.98 ± 3.69 |
| break | 0.788 → 0.506 | 5.873 → 1.506 | 7.24 → 4.60 | −5.084 → −1.001 | −28.28 ± 10.04 |

For a full break the stop beats the base on 960 paths, loses on 1,035 and ties on 5. Average loss over each policy’s worst 5% of paths falls from 13.23% to 11.72%. The table shows the cost in mean return alongside the lower drawdown. Paired Monte Carlo SE is the sample SD of pathwise differences divided by √2,000, conditional on the fitted threshold. It omits calibration and model uncertainty. Recalibrate for a different horizon, residual process or reset policy.

## Compare responses after one alarm

`alarm_policies` keeps the fixed hedge for `continue`. At the first alarm `no_entry` permits only the previous position through its next normal exit. `taper` requests a linear reduction of that previous target over four decisions here. `exit` goes flat. `reform` goes flat and uses the next 32 observations to fit a fresh hedge once. It cannot trade again until observation 33 after the alarm. This comparison makes no second alarm decision. All paths are requests. Fills still obey the replay clock.

```python
from apthq.backtest import replay
from apthq.change import alarm_policies
from apthq.pairs import synthetic_pair

p = synthetic_pair("break", 300, seed=20000)
trial = alarm_policies(**p, formation=120, threshold=38.5116, taper=4, refit=32)
market = list(zip(p["y"][120:], p["x"][120:]))
for name, targets in trial["targets"].items():
    out = replay(market, targets[120:], lag=1, fee_bps=1, slippage_bps=1, liquidate=True)
    print(name, out["stats"]["total_return"], out["stats"]["max_drawdown"])
```

Use the table above for the two-policy experiment only. Inspect the separate scenario [tests](../tests/test_change.py) for prefix stability. On the full breaks the average utility difference in percentage points was about −0.2828 + 4.3661λ when penalizing drawdown by λ. The crossing near 0.065 depends on this generator and evaluation window.
