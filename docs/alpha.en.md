# From a formula to a trade
[한국어](alpha.ko.md) · [Forward diagnostics](factors.en.md) · [Selection bias](multiple.en.md)

```python
from apthq.alpha import formula, factor_weights
from apthq.factors import factor_report
from apthq.backtest import replay
from apthq.tools import read_csv

data = read_csv("examples/market.csv")
prices = list(zip(data["close"], data["peer"]))
scores = formula(prices, "-rank(ret(close,5))")
weights = factor_weights(scores, gross=0.8)
print(factor_report(prices, scores, [1, 5], quantiles=2, lag=1)["horizons"])
print(replay(prices, weights, lag=1, fee_bps=2)["stats"])
```

```sh
python -m apthq call alpha_replay '{"prices":"@close,peer","expression":"-rank(ret(close,5))","quantiles":2,"options":{"fee_bps":2,"gross_limit":0.8}}' --csv examples/market.csv
```

The example favors laggards over the previous five bars. Each row ranks two assets. Two non-tied observations can only produce ±1 rank correlation, so this fixture checks plumbing. Use a broader point-in-time universe and reserve unseen periods for evaluation. Local Quant chapters 4 and 17 inspired this example. These formulas have no fitted parameters.

## Formula reference

- `close` is a rectangular time × asset matrix of positive prices. Optional `volume` has the same shape, nonnegative. JSON accepts preloaded columns like `@A,B,C` and `@VA,VB,VC`. Keep asset order identical.
- Arithmetic `+ - * /`, parentheses, unary minus, numeric constants, `abs(x)`, natural `log(x)`. Division by zero, nonpositive logs, warm-up and missing operands yield `None`. Finite inputs required.
- `lag(x,k)` shifts back k bars, `delta(x,k)` subtracts the lag, `ret(x,k)` divides by the lag and subtracts one. `ts_mean(x,k)` and `ts_std(x,k)` need k consecutive available observations including the current one. Population standard deviation. Windows are integer literals 1–50,000.
- `rank(x)` is (average ascending rank − 0.5) / valid count per row. `zscore(x)` centers each row and divides by population deviation, zero for constants. Both ignore missing cells and preserve their positions.
- Try `rank(ret(close,20)) - rank(ts_std(ret(close,1),10))` for risk-penalized momentum or `-zscore(delta(close,2)/lag(close,2))*rank(volume)` for volume-conditioned reversal. Absolute volume ranks require comparable units.
- Only these operations are interpreted. No arbitrary calls, indexing or imports. At most 256 ASCII characters, 96 syntax nodes, depth 16, 200,000 cells, and 6M nodes × cells. The [factor report](factors.en.md) has separate limits.

`factor_weights` subtracts the available cross-sectional mean, clips negatives in long-only mode, and scales absolute weights to gross. Unavailable assets and constant rows have zero weights. `alpha_replay` uses `options.gross_limit` as budget and shares lag (default one) between diagnostics and replay. Only replay charges costs and applies the trading band. Returned scores and targets are the last `tail` rows (1–100). Forward labels are diagnostics and must stay out of the formula.

### Inspect a zero allocation

`factor_weights([[0.3, 0.1 + 0.2]], details=True)` returns `weights` equal to `[[0.0, 0.0]]` and a `flat` row in `diagnostics`. The difference is only roundoff. In contrast, `factor_weights([[1e-20, 2e-20]])` retains the genuine difference and produces `[[-0.5, 0.5]]`. The [neutralization diagnostics](factors.en.md) explain the relative tolerance, masks and existing holdings.
