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

Each variance path at index t incorporates residual x[t] and forecasts t+1. Supply a nonnegative prior variance. EWMA uses decay × previous variance + (1−decay) × squared residual. [GARCH(1,1)](https://arch.readthedocs.io/en/stable/univariate/univariate_volatility_modeling.html) adds a positive constant to alpha × squared residual + beta × previous variance. This implementation requires nonnegative coefficients summing to less than one. Local pre-event references include Quant chapter 2 and Udemy 2567312 lessons 77 and 94.

`volatility_test` assumes a zero mean for log returns. Train counts returns. The initial variance is the training mean square. `fit_garch` tries 25 (alpha, persistence) pairs on training data, setting omega to (1−persistence) × initial variance and minimizing the mean of log(h) + x²/h. This is a coarse variance-targeted grid. With `fit=false` in JSON use specified alpha and beta, default 0.05 and 0.90. The rolling baseline uses population variance over 20 returns and EWMA uses decay 0.94 by default. Train must cover the window and include at least three returns when fitting. At least one training return must be nonzero.

Holdout MAE and RMSE compare the variance **forecast before** each new observation against its squared return. `next_sigma` is the final forecast standard deviation, per interval. Keep timestamps evenly spaced. Compare models on the same horizon before changing risk exposure.

For vendor CSVs use `--time-format '%d/%m/%Y'` or `--time-format '%d.%m.%Y %H:%M:%S.%f'` with `--csv` in either CLI or MCP startup. The first header may also be `Gmt time` or `datetime`. Python accepts `read_csv(path, time_format=...)`. Timestamps must be strictly increasing. Data are never reordered or resampled. Use exact-case column references such as `@Close` and `@Volume`.
