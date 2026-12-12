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

- With q=0 the fit is conditional least squares. With q>0 a preliminary AR of order max(5,p+q+2) supplies proxy innovations. A second regression uses their lagged values alongside the AR lags. This two-stage Hannan–Rissanen-style approximation omits bias correction, likelihood refinement, seasonal structure and constraints on stationarity or invertibility. Inspect residual dependence and holdout errors. High-order or unstable models may extrapolate poorly.
- Set p and q to nonnegative integers with p+q ≤ 12, and steps to 1–512. Each regression needs more than k+1 usable rows for k lag terms. With MA terms the final row count is length − d − preliminary order − q. Work per fit is bounded by rows × k² ≤ 5,000,000. Memory scales as rows × (k+1).
- Centered and scaled columns are orthogonalized twice by modified Gram–Schmidt. Constant or nearly dependent columns raise `ValueError`. Try a lower order or check whether differencing removed all variation. A stable fit alone cannot establish predictability. Compare a last-observation forecast and a drift baseline on the same future windows.

## Ornstein–Uhlenbeck mapping

`ou_fit(values, dt=1)` starts from a fitted AR(1) with intercept c and coefficient φ. A finite, stationary OU mapping needs 0 < φ < 1. The code rejects values within 1e−12 of either endpoint. The long-run mean is c/(1−φ), κ = −log(φ)/dt, and half-life is log(2)/κ. The stationary standard deviation is innovation_sd/√(1−φ²) and diffusion σ is stationary_sd × √(2κ). Changing dt changes the time units of κ, σ and the half-life. A large estimated half-life can be highly sensitive to small errors in φ.

`ou_path(start, mean, kappa, sigma, steps=100, dt=1, seed=42)` returns the initial value and 0–50,000 simulated steps. Each exact Gaussian transition has conditional mean μ + (x−μ)exp(−κdt) and variance σ²(1−exp(−2κdt))/(2κ). Use positive κ and dt, nonnegative diffusion and a local integer seed. A zero diffusion reproduces deterministic decay. Estimate the parameters again on each training prefix when using the process to model a spread.

## Sources consulted before the event

Local Udemy *Algorithmic Trading & Time Series Analysis in Python and R* course 1422920 notes, sections 15–18 and 24, and local `kaist/lect/docs/quant/02_statistics_and_timeseries.md` on AR(1) and OU. The proxy-innovation method draws on [Hannan and Rissanen (1982)](https://doi.org/10.1093/biomet/69.1.81). This is an independent standard-library implementation.
