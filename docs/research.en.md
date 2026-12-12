# Research and backtesting

[한국어](research.ko.md) · [Engine](../apthq/backtest.py) · [Metrics](../apthq/metrics.py) · [Experiments](../apthq/research.py)

## Reproduce the small experiment

```sh
python3 -m apthq call experiment @examples/experiment.json --csv examples/market.csv
```

The [configuration](../examples/experiment.json) compares four rules on 181 synthetic closes. The first fit uses prices 0 through 80, skips four intervals for selection and evaluates moves from 84 through 108. The next training prefix ends at 104 and its test starts at 108. The four tests cover 96 unique return intervals. With this file and the exact settings, the selected policy compounds to approximately **+13.16%** against **−4.76%** for the fixed reference. These figures check reproducibility on one artificial series. The separate `demo` command has different data and costs.

```python
from apthq.research import grid, compare, walk_forward
from apthq.tools import read_csv

p = read_csv("examples/market.csv")["close"]
candidates = grid("momentum", window=[6, 12, 24], threshold=[0, 0.003])
costs = {"fee_bps": 2, "slippage_bps": 1, "lag": 1}
print(compare(p[:81], candidates, **costs)[0])
out = walk_forward(p, 80, 24, candidates, gap=4, **costs)
assert len(out["returns"]) == 96
print(out["stats"]["total_return"])
```

For your own signal, pass a weight per price to `backtest(prices, targets, **options)` or use matrices with `replay`. Verify causality by replacing the suffix and checking that signals for the unchanged prefix stay identical. A correct replay cannot repair a forward-looking strategy. For different scoring rules, compute the actual objective on each training path, freeze the winner, then repeat the test chronologically.

## How a bar works

Weights use signed notional divided by **pre-trade** equity. Positive means long. Supply T prices and T targets. Results have T equity points starting at 1 and T−1 returns, turnover amounts and exposure rows. All arrays run oldest to newest. One basis point is 0.0001.

1. At close t use target t−lag, or zero until available. Default `lag=1` waits one close. A zero lag assumes the observed price is executable immediately. The final observation only marks holdings.
2. Let v be the incoming drifted weights and w the target. Turnover u is Σ|w−v|. A flip from +1 to −1 trades two units. With `band` ≥ u and v inside the gross limit, retain v without trading. Targets violating `gross_limit` or `long_only` raise an error. The single-asset named-strategy tools clip negative targets to zero when long-only is selected.
3. For price relatives Rᵢ compute next marked exposures hᵢ = wᵢRᵢ. If `liquidate=True`, add Σ|h| to u on the final interval. Under symmetric linear costs, return is Σ(h−w) minus u × (fee_bps + slippage_bps)/10,000 minus Σmax(−w,0) × borrow_bps/10,000. Borrow is **per interval**. Each cost defaults to zero.
4. Multiply equity by one plus return. Divide h by that factor to obtain next period's v. Losses reaching 100% stop trading, set equity to zero and record `bankrupt_at`. `trading_cost` and `borrow_cost` accumulate amounts in units of initial equity. `trade_bars` counts intervals with turnover above 1e−12, including the exit.

A position of 1 entered at 10, exited at 11, with 100 bps one-way cost earns 10% gross, pays 1% on entry and 1.1% on exit, finishing at 1.079. [Side-specific fees and market impact](costs.en.md) enable order-level charges. The default proxy permits fractional positions and assumes constant linear costs, no deposit interest, unlimited liquidity and no intrabar margin calls. Use [depth replay](calculators.en.md) for integer fills. Check that the fill, cost and latency assumptions match your execution model.

## Choose and evaluate

- `grid` computes a Cartesian product. `compare` runs the same data for each candidate. Default `utility` equals total return minus positive max drawdown. Other objectives are `total_return`, `sharpe`, `sortino` and `calmar`. Higher wins, ties preserve order, undefined ratios rank last. All undefined scores stop selection.
- `walk_forward` expands the training prefix by `test` intervals each fold. The selected strategy can warm indicators on every observed price, including the unscored gap. It cannot submit before selection. The first possible fill is at max(start, train_end + lag). Test folds start flat, charge liquidation and compound together. Stop after insolvency. `unused_bars` counts leftover intervals. A partial last test is excluded.
- `experiment` also tracks a known constant positive exposure min(1, gross_limit) from each test start. It recomputes the same last winner at one extra bar of lag, an extra 5 bps, and one extra bar plus 10 bps. `market` describes the price prefix through the last completed fold. `stats` covers only concatenated test returns. `stress` alone uses the whole provided path.
- `bootstrap` resamples contiguous circular blocks of realized net returns with replacement. The experiment uses 200 paths, block length min(5, test return count), seed 42 by default. Quantiles describe conditional variation assuming reusable local dependence. They omit selection uncertainty and structural breaks. Keep an untouched final segment, vary costs, compare adjacent parameter choices and check the worst fold. Repeatedly tuning on held-out results uses up their independence.

## Reading the metrics

Use simple decimal returns in `performance`. `periods=1` gives per-interval units. Choose 252 only when one observation represents a trading day and the intended year has 252 such intervals. Mean and risk_free are per bar. Volatility is sample deviation times √periods. Sharpe uses excess mean divided by sample deviation and scales by √periods. Sortino uses the RMS of negative excess returns over all intervals. Undefined ratios are null. Compound rate is ending wealth raised to periods/count minus one. Calmar divides it by max drawdown. Drawdown includes initial capital, and underwater duration counts consecutive observations below a running peak. Win rate counts positive intervals.

Historical VaR is the nearest-rank quantile of losses −r. CVaR averages the worst 1−confidence mass, weighting the boundary observation fractionally. Losses may be negative. Diagnostics add the correlation of adjacent returns, the fraction of adjacent pairs with positive product and absolute net price movement divided by total absolute price movement.

### Source notes

The [time-series split guide](https://scikit-learn.org/stable/modules/generated/sklearn.model_selection.TimeSeriesSplit.html) illustrates expanding prefixes and a gap. [Bailey et al.](https://doi.org/10.2139/ssrn.2811989) discuss repeated strategy selection. [Lo](https://rpc.cfainstitute.org/research/financial-analysts-journal/2002/the-statistics-of-sharpe-ratios) explains why serial correlation can distort square-root Sharpe scaling. The [arch resampling guide](https://bashtage.github.io/arch/doc/bootstrap/timeseries-bootstraps.html) describes circular blocks. These online sources informed the independent standard-library implementations.

## Align decisions

At t=0 see 10, request 50%. At t=1 buy at 12 with lag one. At t=2 mark at 15. Starting at 100, spend 50, retain 50 cash and liquidate 62.5 of stock. At 10 bp per side final equity is 112.3875. Use a common first eligible decision after the longest warm-up, retaining prefix observations for features. Record any candidate excluded for insufficient history. Independent folds reset cash and close trades. For continuous execution carry drifted positions, pending orders, fees and fitted state between decisions. See [time](data-contract.en.md) and [accounting](accounting.en.md).
```python
from apthq.backtest import backtest

assert (
    abs(100 * backtest([10, 12, 15], [0.5, 0, 0], lag=1, fee_bps=10)["equity"][-1] - 112.3875)
    < 1e-9
)
```
