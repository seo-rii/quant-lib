# One-step variance forecasts
[한국어](volatility.ko.md) · [ARIMA and OU](autoreg.en.md) · [OHLCV](technical.en.md)

```python
from apthq.tools import read_csv
from apthq.volatility import volatility_test, ewma_variance, garch_variance
from apthq.metrics import returns

p = read_csv("examples/market.csv")["close"]
result = volatility_test(p, train=100)
assert result["test"] == 80
print(result["scores"])
x = returns(p, log=True)
print(ewma_variance(x, initial=0.0001)[-1])
print(garch_variance(x, initial=0.0001, omega=0.000005)[-1])
```

Each variance path at index t incorporates residual x[t] and forecasts t+1. Supply a nonnegative prior variance. EWMA uses decay × previous variance + (1−decay) × squared residual. [GARCH(1,1)](https://arch.readthedocs.io/en/stable/univariate/univariate_volatility_modeling.html) adds a positive constant to alpha × squared residual + beta × previous variance. This implementation requires nonnegative coefficients summing to less than one. Local references include Quant chapter 2 and Udemy 2567312 lessons 77 and 94.

`volatility_test` assumes a zero mean for log returns. Train counts returns. The initial variance is the training mean square. `fit_garch` tries 25 (alpha, persistence) pairs on training data, setting omega to (1−persistence) × initial variance and minimizing the mean of log(h) + x²/h. This is a coarse variance-targeted grid. With `fit=false` in JSON use specified alpha and beta, default 0.05 and 0.90. The rolling baseline uses population variance over 20 returns and EWMA uses decay 0.94 by default. Train must cover the window and include at least three returns when fitting. At least one training return must be nonzero.

Holdout MAE and RMSE compare the variance **forecast before** each new observation against its squared return. `next_sigma` is the final forecast standard deviation, per interval. Keep timestamps evenly spaced. Compare models on the same horizon before changing risk exposure.

For vendor CSVs use `--time-format '%d/%m/%Y'` or `--time-format '%d.%m.%Y %H:%M:%S.%f'` with `--csv` in either CLI or MCP startup. The first header may also be `Gmt time` or `datetime`. Python accepts `read_csv(path, time_format=...)`. Timestamps must be strictly increasing. Data are never reordered or resampled. Use exact-case column references such as `@Close` and `@Volume`.

## Holdout scoring and tail checks

```python
from apthq.volatility import variance_diagnostics

v = variance_diagnostics(
    residuals=[0, -0.02, 0.01, 0.004],
    forecasts=[0, 0.0001, 0.0001, 0.0001],
    confidence=0.95,
    lags=2,
    subperiods=2,
)
assert v["floored"] == 1 and v["exceedances"] == 1
assert v["subperiods"][1]["start"] == 2
```

With this lower-level API, align the variance forecast at i **before** residual i. For example, pass `x[train:]` and `ewma_path[train-1:-1]`. The final variance in the path forecasts an unseen observation. `volatility_test` performs this alignment for you. Both accept at most 50,000 intervals.

| Output | Definition and use |
| --- | --- |
| `qlike`, `floored` | Average log(H) + r²/H, where H = max(h, variance_floor). Lower is better on the same sample and scale. A zero residual contributes log(H). We omit proxy-only terms, so the score may be negative. Every forecast below the positive floor (default 1e−12) is counted. Negative variance is invalid. MAE and RMSE still use raw h. |
| `acf`, `squared_acf` | Autocorrelations of z = r/√H and z² at lags 1 to min(lags, n−1). Use 1–60 lags, default 10. Constant data yield null entries. Persistent z² correlation suggests volatility structure remains. Inspect `standardized_mean` and `standardized_mean_square` against 0 and 1. |
| `exceedances`, `exceedance_rate`, `expected_rate` | Count z strictly below the standard Gaussian quantile at 1 − confidence, divide by sample size, and compare with that nominal probability. This is a one-sided loss check. `coverage_gap` is 1 − observed rate − confidence. Confidence must be strictly between 0.5 and 1. |
| `subperiods` | Chronological, nearly equal blocks. Choose 1–12, default two, capped at the sample length. Offsets [start, stop) count held-out returns. Each block reports QLIKE, floor count, errors and exceedance calibration using the original forecasts. No fitting on a holdout block. |

Squared log returns are noisy variance proxies. [Patton (2011)](https://public.econ.duke.edu/~ap172/Patton_vol_proxies_JoE_2011.pdf) studies forecast comparisons under proxy error. Compare the **same observations** across models and keep the floor fixed. A high floor count merits a sensitivity run. A better average QLIKE can coexist with clustered losses or poor tail calibration. Fat tails and dependence can invalidate Gaussian benchmarks, particularly in a short block. See also [residual diagnostics in Forecasting: Principles and Practice](https://otexts.com/fpp3/toolbox.html).

## Variance from highs and lows

`range_variance(open, high, low, close, estimator="yang_zhang", window=20)` estimates per-bar log-return variance from completed bars. Output t uses bars up to t and is `None` before the window fills. Inputs need 0 < low ≤ open, close ≤ high and at most 50,000 bars.

| estimator | Per-bar term and first valid index |
| --- | --- |
| `parkinson` | ln(H/L)² / (4 ln 2). Index `window − 1` |
| `garman_klass` | 0.5 ln(H/L)² − (2 ln 2 − 1) ln(C/O)². Index `window − 1` |
| `rogers_satchell` | ln(H/C) ln(H/O) + ln(L/C) ln(L/O). Small bias under drift. Index `window − 1` |
| `yang_zhang` | Sample variance of the gap from the prior close to the open + k × sample variance of open-to-close + (1 − k) × mean Rogers–Satchell, k = 0.34 / (1.34 + (w+1)/(w−1)). `window ≥ 2`, index `window` |

The first three ignore gaps between bars and understate total variance when gaps exist. Sparse observation inside a bar narrows the range, so all four read low. On a synthetic path with 200 observations per bar Parkinson was about 6% low and Rogers–Satchell about 11% low. Bias changes when highs and lows are not traded prices or the tick is coarse. Multiply by bars per year to annualize. The CLI and MCP tool `range_volatility` returns the last `tail` variances and the latest volatility.

```python
from apthq.volatility import range_variance

bars = dict(
    open=[10, 11, 12, 13, 14, 13],
    high=[11, 12, 13, 14, 15, 14],
    low=[9, 10, 11, 12, 13, 12],
    close=[10.5, 11.5, 12.5, 13.5, 13.5, 12.5],
)
assert range_variance(**bars, estimator="parkinson", window=3)[:2] == [None, None]
assert round(range_variance(**bars, estimator="yang_zhang", window=3)[-1], 6) == 0.012234
```

The definitions are the standard forms of Parkinson (1980), Garman and Klass (1980), Rogers and Satchell (1991) and [Yang and Zhang (2000)](https://econpapers.repec.org/RePEc:ucp:jnlbus:v:73:y:2000:i:3:p:477-91). The papers' numerical examples were not reproduced.
