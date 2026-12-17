# AR, ARIMA and mean reversion

[한국어](autoreg.ko.md) · [Implementation](../apthq/autoreg.py) · [Tests](../tests/test_autoreg.py)

Pass an ordered list or tuple of up to 50,000 finite, equally spaced observations. Spreads and returns can be negative. Fit only the training prefix. The examples deliberately use deterministic data so you can check the recurrences by hand.

```python
import math
from apthq.autoreg import difference, ar_fit, arima_forecast, ou_fit, ou_path

x = [0, 1, 4, 9, 16]
assert difference(x, d=2) == [2, 2, 2]
assert arima_forecast(x, p=0, d=2, steps=2)["forecast"] == [25, 36]

spread = ou_path(18, 10, math.log(2) / 2, 0, steps=5, dt=2)
assert abs(ar_fit(spread)["ar"][0] - 0.5) < 1e-9
assert abs(ou_fit(spread, dt=2)["half_life"] - 2) < 1e-9
```

## Conditional forecasts

`difference(values, d=1)` returns d successive first differences, losing d observations. Choose d from 0, 1 or 2. Zero returns a copy. `ar_fit(values, p=1)` regresses each observation on a constant and its previous p observations. With p=0 it fits only the mean. The `ar` vector starts with lag one. `residuals` starts at time p. `nobs` counts fitted rows and `innovation_sd` is the square root of residual sum of squares divided by residual degrees of freedom.

`arima_forecast(values, p=1, d=0, q=0, steps=1)` fits the differenced sequence z. The conditional equation uses a constant plus Σ φᵢ z[t−i] plus Σ θⱼ e[t−j], where e are innovations. The intercept belongs to the differenced series. Its coefficients appear in `ar` and `ma`. In forecasting, initialize historical errors from the final regression residuals and set future innovations to zero. Recursively undo differencing with the last observed levels. The `forecast` vector starts one step after the input, in original units.

- With q=0 the fit is conditional least squares. With q>0 a preliminary AR supplies proxy innovations. Its order is max(5, p+q+2, m) with m = min(round(10 log₁₀ n), ⌊n/4⌋, ⌊√(5,000,000/n)⌋), where n is the length after differencing. A fixed order of 5 shrinks the coefficient when the MA root is near one. At θ = 0.9 and n = 1,000 the mean estimate was 0.84 and is now 0.90. A second regression uses their lagged values alongside the AR lags. This two-stage Hannan–Rissanen-style approximation omits bias correction, likelihood refinement, seasonal structure and constraints on stationarity or invertibility. Inspect residual dependence and holdout errors. High-order or unstable models may extrapolate poorly.
- Set p and q to nonnegative integers with p+q ≤ 12, and steps to 1–512. Each regression needs more than k+1 usable rows for k lag terms. With MA terms the final row count is length − d − preliminary order − q. Work per fit is bounded by rows × k² ≤ 5,000,000. Memory scales as rows × (k+1).
- Centered and scaled columns are orthogonalized twice by modified Gram–Schmidt. Constant or nearly dependent columns raise `ValueError`. Try a lower order or check whether differencing removed all variation. A stable fit alone cannot establish predictability. Compare a last-observation forecast and a drift baseline on the same future windows.

## Ornstein–Uhlenbeck mapping

`ou_fit(values, dt=1)` starts from a fitted AR(1) with intercept c and coefficient φ. A finite, stationary OU mapping needs 0 < φ < 1. The code rejects values within 1e−12 of either endpoint. The long-run mean is c/(1−φ), κ = −log(φ)/dt, and half-life is log(2)/κ. The stationary standard deviation is innovation_sd/√(1−φ²) and diffusion σ is stationary_sd × √(2κ). Changing dt changes the time units of κ, σ and the half-life. A large estimated half-life can be highly sensitive to small errors in φ.

`ou_path(start, mean, kappa, sigma, steps=100, dt=1, seed=42)` returns the initial value and 0–50,000 simulated steps. Each exact Gaussian transition has conditional mean μ + (x−μ)exp(−κdt) and variance σ²(1−exp(−2κdt))/(2κ). Use positive κ and dt, nonnegative diffusion and a local integer seed. A zero diffusion reproduces deterministic decay. Estimate the parameters again on each training prefix when using the process to model a spread.

## Sources

Local Udemy *Algorithmic Trading & Time Series Analysis in Python and R* course 1422920 notes, sections 15–18 and 24, and local `kaist/lect/docs/quant/02_statistics_and_timeseries.md` on AR(1) and OU. The proxy-innovation method draws on [Hannan and Rissanen (1982)](https://doi.org/10.1093/biomet/69.1.81). This is an independent standard-library implementation.

## Holdout forecasts, uncertainty and diagnostics

```python
from apthq.autoreg import arima_forecast, arima_test, ou_path, ou_sensitivity

x = ou_path(10, 10, 0.1, 0.05, steps=200)
model = arima_forecast(x[:140], steps=3, lags=8, confidence=0.95)
study = arima_test(x, train=140, horizon=3, lags=8)
assert study["test"] == 59
assert study["scores"]["arima"]["first_forecast"] == model["forecast"][2]
print(study["scores"], study["diagnostics"])
print(ou_sensitivity(x[:140], [40, 80, 140]))
```

1. `arima_forecast` returns central Gaussian `lower` and `upper` arrays in the input units. The horizon-h variance is the fitted innovation variance times the sum of squared impulse responses at 0 through h−1. The recursion uses the fitted AR and MA terms, then cumulative sums d times to restore levels. Confidence defaults to 0.95 and must lie strictly between 0.5 and 1. Intervals assume uncorrelated Gaussian innovations with constant variance, treating the fitted parameters as known.
2. `arima_test` fits once to the first `train` levels. At every origin it issues a forecast h observations ahead and advances by one observed point. It updates lagged observations and the **one-step** error. For N levels it scores N − train − h + 1 forecasts on identical target dates. Supply at least 3 training levels and enough data for the lag regressions. Use h = 1–512, with origins × h × (1+p+q) ≤ 3 million.
3. The benchmarks repeat the last level (`naive`), extrapolate the observed average step by h (`drift`), or average the observed levels (`mean`). These forecasts use the available prefix. All interval widths stay fixed at their training estimates. For n training observations, the Gaussian baseline half-widths multiply the normal critical value by RMS(change) × √h, sample SD(change) × √(h × (1 + h/(n−1))), and sample SD(level) × √(1 + 1/n), respectively. These working assumptions differ across baselines. Compare MAE, RMSE, interval half-width and empirical `coverage` together. Horizons may overlap.
4. Both APIs include `diagnostics`. For a standalone check call `arima_diagnostics(ar, ma, residuals, lags=10)`. A Schur step-down recursion tests 1 − ΣφᵢLⁱ and 1 + ΣθᵢLⁱ on the differenced series. Every reflection magnitude must be below one. The arrays list checks from highest order down and stop at the first failure. Unstable or noninvertible estimates are flagged, with no automatic refit. Inspect near-boundary values before trusting long forecasts. See [ARIMA conditions](https://otexts.com/fpp3/arima.html).
5. `residual_acf` uses lags 1 through m = min(lags, n−1) of n training residuals. Choose 1–60 lags. The [Ljung–Box statistic](https://www.statsmodels.org/stable/generated/statsmodels.stats.diagnostic.acorr_ljungbox.html) is n(n+2) Σ rₖ²/(n−k). The approximate chi-square tail uses m−p−q degrees of freedom. Nonpositive degrees of freedom or undefined ACF give a null p-value. High p-values cannot establish independence. See [forecast benchmarks and interval diagnostics](https://otexts.com/fpp3/toolbox.html).

## OU sensitivity

Use `ou_sensitivity(values, windows, dt=1, confidence=0.95)` on the available prefix. Supply 1–24 trailing window lengths, each at least four. Compare estimated φ, half-life, and flags across windows sharing the same end date. The Wald interval uses the fitted innovation SD divided by the square root of centered lag sum of squares as the slope standard error. The endpoints are mapped to time units only within the OU domain. A null endpoint is outside the mapping. Constant lags have their own status.

`near_unit` flags estimates within 0.02 of 1 or intervals spanning 1. At dt = 1, changing φ from 0.98 to 0.99 raises half-life from about 34 to 69 observations. This is a sensitivity diagnostic. Near a unit root the normal approximation can be very poor. For irregular spacing use elapsed-time transition models or a justified regular grid. Across structural changes compare pre- and post-break training windows, and avoid assuming the previous regime still applies. The [pairs example](pairs.en.md) includes a deliberate break.

Set `details=True` for a dated [loss comparison](forecast-comparison.en.md) against the naive path. The last input used at origin t is x[t], the target is x[t+h], and the realized label is assumed available at t+h. HAC uses h−1 as a starting lag. Score at confidence c with α=1−c. The empirical baseline fixes the two order statistics at indices floor(αn/2) and n−1−floor(αn/2) of the n training h-step changes. The interval moves with the latest known level. With no such training changes the baseline is unavailable.
