# Multi-asset strategies and constraints

[한국어](portfolio.ko.md)

Use **time × asset** lists in oldest-first order. Keep each column tied to one asset, align timestamps and use finite positive prices. A target at row `t` may use that row. Apply a delay reflecting how observations become available. This example uses the next close and small illustrative costs. The prices are synthetic.

```python
from apthq.backtest import replay
from apthq.portfolio import (
    asset_returns,
    covariance,
    min_variance,
    risk_budget,
    risk_contributions,
    allocation_path,
    rotate,
    pair_trade,
    scale_to_risk,
    rebalance,
)

px = [[100, 100, 100], [102, 99, 103], [105, 101, 101], [104, 100, 106], [108, 103, 105]]
cov = covariance(asset_returns(px))
w = min_variance(cov, cap=0.5)
print([round(x, 4) for x in w])  # [0.2824, 0.3534, 0.3642]
b = risk_budget(cov, [2, 1, 1])
print([round(x, 3) for x in risk_contributions(b, cov)])  # [0.5, 0.25, 0.25]

# Last observation only, assuming 252 intervals per year
desired = scale_to_risk(b, cov, target=0.08, periods=252, gross=1, cap=0.6)
print(rebalance([0.3, 0.3, 0.4], desired, band=0.01, turnover_limit=0.2))

# Historical replay requires targets computed from each available prefix
path = allocation_path(px, window=2, step=1, method="min_variance", cap=0.6)
print(replay(px, path, lag=1, fee_bps=2)["equity"])
print(rotate(px, window=2, top=1, long_short=True)[-1])
print(pair_trade([row[:2] for row in px], window=3)[-1])
```

## Estimate one allocation

| Call | Meaning |
|---|---|
| `asset_returns(prices)` | For T ≥ 2, yields T−1 rows of simple returns, each price divided by the preceding price minus one. |
| `covariance(returns, shrinkage=0.1)` | At least two return rows. Unbiased sample covariance S with off-diagonal entries multiplied by 1−shrinkage. A setting of 1 removes correlations. |
| `portfolio_risk(weights, cov, periods=1)` | Standard deviation √(periods × wᵀΣw). Scaling assumes uncorrelated returns across intervals. |
| `risk_contributions(weights, cov)` | Fractional contributions wᵢ(Σw)ᵢ / (wᵀΣw). They sum to one. Hedging can give negative shares. Zero variance raises `ValueError`. |
| `inverse_volatility(cov)` | Normalize reciprocal standard deviations. Correlations do not affect these weights. |
| `min_variance(cov, cap=1.0)` | Fully invested, long only. Move weight between the highest and lowest feasible marginal risks until no profitable variance reduction remains within tolerance. Each cap must be between 1/N and 1. |
| `risk_budget(cov, budget)` | Normalize strictly positive budget ratios, solve for matching risk shares by cyclical coordinate descent. |
| `risk_parity(cov)` | Equal risk budgets. For diagonal covariance this gives inverse volatility weights. |
| `allocate(prices, method="risk_parity", shrinkage=0.1, cap=1.0)` | At least three rows. Use all supplied history. Methods are `equal`, `inverse_volatility`, `min_variance`, `risk_parity`. Only minimum variance accepts a custom cap. |

A covariance matrix must be symmetric and positive semidefinite. Optimizers require positive sample variances. A flat asset can represent stale data. Review it before dropping the column or modeling cash separately. Singular matrices can prevent convergence. Try increasing shrinkage on training data. Minimum variance stops after 10,000 transfers, risk budgeting after 2,000 sweeps. They raise `ValueError` on failure. Use these solvers on modest universes. Estimation takes O(TN²), covariance validation O(N³) and each risk-budget sweep O(N²).

## Generate a target path

Each function returns T rows with zero weights during warm-up. Use only columns available at each decision. Selecting the most profitable pair on the full sample leaks future information.

- `allocation_path(prices, window=60, step=20, method="risk_parity", shrinkage=0.1, cap=1.0)` re-estimates on `window + 1` prices at indices `window, window + step, ...`. The target stays fixed between updates. A simulator that rebalances every bar may trade to restore that target as positions drift.
- `rotate(prices, window=20, top=1, skip=0, long_short=False)` ranks price relatives from `t-skip-window` to `t-skip`. Long only assigns unit gross across winners. Long/short assigns half to each side and requires at least `2 * top` assets. Ties share remaining slots and opposing exposures net out. Fully tied long/short scores produce zero exposure. Complexity is O(TN log N).
- `pair_trade(prices, window=20, entry=2.0, exit=0.5)` uses exactly two assets. Standardize log(A)−log(B) against the **preceding** window with sample standard deviation. At z ≥ entry, short A and buy B with 0.5 per leg. Reverse those signs at z ≤ −entry. Close on crossing the exit boundary toward the mean or on spread deviation ≤ 1e−12. A reversal requires a fresh bar. Prefix and suffix moments give O(T) runtime. A moving z-score offers no proof of cointegration. Account for both legs’ costs and short constraints.

## Translate a target to feasible weights

- `limit_weights(weights, gross=1.0, cap=1.0)` clips each magnitude then scales down to meet gross exposure Σ|wᵢ|. Clipping may change hedge ratios.
- `scale_to_risk(weights, cov, target, periods=1, gross=1.0, cap=1.0)` uses one common multiplier to preserve ratios. Use decimal `target` over the specified number of periods. Limits may bind before the target is reached. Zero estimated risk returns all cash.
- `rebalance(current, target, band=0.0, turnover_limit=2.0)` takes drifted current weights. If the largest absolute gap is within the band, do nothing. Otherwise move along the full vector until Σ|Δwᵢ| reaches the limit or the target is attained. It returns post-trade weights. Check hard constraints again if the starting point violates them. The separate `replay` band measures total absolute turnover.

## Preparation references

Read online during pre-event preparation. The implementations are independent adaptations.

- [Markowitz, Portfolio Selection](https://doi.org/10.1111/j.1540-6261.1952.tb01525.x) motivates minimizing portfolio variance.
- [Ledoit and Wolf, Honey, I Shrunk the Sample Covariance Matrix](https://ledoit.net/honey.pdf) discusses estimation noise. This toolkit uses a user-set diagonal shrinkage strength.
- [Griveau-Billion, Richard and Roncalli](https://arxiv.org/abs/1311.4057) develop coordinate descent for risk parity.
- [Jegadeesh and Titman](https://doi.org/10.1111/j.1540-6261.1993.tb04702.x) study relative momentum. The lookback and holding conventions here are configurable simplifications.
- [Gatev, Goetzmann and Rouwenhorst](https://www.nber.org/papers/w7032) motivate relative-value trading. Here the caller selects the pair and the signal uses a rolling log ratio.
