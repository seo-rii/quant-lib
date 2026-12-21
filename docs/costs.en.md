# Execution costs and capacity

[한국어](costs.ko.md) · [Weight accounting](research.en.md) · [Order reservations](ledger.en.md) · [Tests](../tests/test_costs.py)

```python
from apthq.backtest import trade_cost, replay

quote = trade_cost(
    -2500, adv=10000, impact_bps_at_adv=20, buy_fee_bps=1, sell_fee_bps=3, slippage_bps=1
)
assert quote["trading_cost"] == 3.5 and quote["cash_change"] == 2496.5
p = [[100, 100], [101, 99], [102, 98], [100, 98]]
targets = [[0.4, -0.3]] * len(p)
stats = replay(
    p,
    targets,
    lag=1,
    adv=[10, 5],
    impact_bps_at_adv=[20, 30],
    fee_bps=2,
    sell_fee_bps=4,
    slippage_bps=1,
)["stats"]
print(stats["fee_cost"], stats["impact_cost"], stats["trading_cost"])
```

## Units and assumptions

- A signed trade value Q is positive for a buy or cover, negative for a sale or short. Use the same currency for Q and average daily traded **value** (ADV). At 25% of ADV, the example pays 20 × √0.25 = 10 bp impact plus 3 bp selling fee and 1 bp slippage. The charge is 2,500 × 14/10,000. `cash_change` includes principal.
- In `replay` and `backtest`, divide ADV by initial capital. With 1M starting equity and 10M daily value pass `adv=10`. The rate is `impact_bps_at_adv` × √(|Q| / ADV). A hypothetical volatility scale η σ maps to 10,000 η σ bps for decimal daily σ. Both parameters accept a scalar or one number per asset in price column order. Use prior estimates only. Defaults are 1 and 0 bps. Impact is disabled until a rate is supplied.
- `buy_fee_bps` and `sell_fee_bps` independently fall back to `fee_bps`. Explicit zero overrides the fallback. `slippage_bps` applies to both sides. Costs are nonnegative. `borrow_bps` remains a separate per-bar short charge. `financing_bps` is per-bar interest on borrowed cash max(0, Σw − 1), accumulated in `financing_cost`. Short proceeds are assumed to fund longs, so a 130/30 book pays none. Supply these in `options` in CLI/MCP weight simulations and searches.
- Size every trade from pre-trade equity times signed weight change, after drift and the no-trade band. Charge each asset separately. Terminal liquidation is a distinct trade at the final mark. Costs accumulate in starting-capital units. `trading_cost` adds `fee_cost`, `slippage_cost` and `impact_cost`. Short positions incur `borrow_cost`. [Allocation comparisons](portfolio.en.md) accept `financing_bps` in `options` and report `financing_cost` separately. It is zero when net exposure stays at or below one. A flat-to-flat fold resets capital to one.

The square-root approximation is a sensitivity model. It assumes complete fills, constant liquidity and no memory across orders. It does not model order slicing, delays within bars or permanent price moves. Avoid adding the same impact to prices already obtained by walking a book. Local Quant chapter 6 motivated the implementation. See [Zarinelli et al. on limits of square-root fits](https://arxiv.org/abs/1412.2152).

## Schedule a signed order over equal periods

[`execution_schedule(quantity, periods, impact=1, risk=0, lot=1, caps=None, volumes=None, participation=1)`](../apthq/slicing.py) uses integer units. Positive orders buy and negative orders sell. Each unsigned cap is the minimum of the parent size, the optional `caps[i]` and floor(`participation × volumes[i]`) when supplied. Round each cap down to whole lots. Volumes are interval forecasts in units, separate from the daily currency ADV above. Use forecasts available when planning and adjust to realized liquidity before releasing orders.

```python
from apthq.slicing import execution_schedule

plan = execution_schedule(
    -103, periods=3, risk=0.2, lot=5, volumes=[100, 200, 200], participation=0.25
)
assert plan["slices"] == [-25, -40, -35]
assert plan["remaining"] == [-78, -38, -3]
assert sum(plan["slices"]) + plan["residual"] == -103
assert plan["temporary_cost"] == 3450 and plan["risk_penalty"] == 1507.4
```

The plan executes the largest feasible number of lots. It leaves the signed `residual` explicit when capacity or lot size prevents completion. Within that constraint it minimizes **impact × Σqᵢ² + risk × Σxᵢ²**, where qᵢ is a child order and xᵢ is the remaining signed parent quantity just after it. Include the residual in xᵢ. The example gives effective caps [25, 50, 50] and objective 4,957.4. These are model units. Supply positive temporary cost per squared unit and nonnegative inventory penalty in the same units. For equal periods, risk can represent risk aversion times one-period price variance. Higher risk favors earlier trades. Zero risk produces even slices subject to caps and lots. Equal marginal costs favor earlier periods.

The [discrete optimizer](../tests/test_slicing.py) merges increasing marginal costs of the preceding periods and the next child, adds the inventory penalty and backtracks the minimum. At most 128 periods and 1,000,000 periods × executable lots, except when capacities force every slice. Use integer magnitudes up to 10¹². Participation ranges from zero to one and needs a volume array for a rate below one. A schedule assumes complete fills and does not model a queue. Replan from actual fills, reserving outstanding quantities first.

[Almgren and Chriss](https://www.smallake.kr/wp-content/uploads/2016/03/optliq.pdf) motivate the risk tradeoff. Temporary impact affects the current execution. Permanent impact shifts subsequent prices. [Transient impact](https://arxiv.org/abs/1901.02327) decays across periods. This scheduler uses only linear temporary impact per unit, producing quadratic total cost. The separate square-root approximation above charges each order independently. Do not add both estimates for the same impact.

## Reconcile implementation shortfall

[Source](../apthq/shortfall.py) · [Regression tests](../tests/test_shortfall.py)

```python
from apthq.shortfall import implementation_shortfall, cumulative_impact

fills = [{"quantity": 6, "price": 102, "fee": 1}]
r = implementation_shortfall(10, 100, 101, fills, 104)
assert [r[k] for k in ("delay", "execution", "missed", "fees")] == [6, 6, 16, 1]
assert r["total"] == r["paper_pnl"] - r["actual_pnl"] == 29
assert r["bps"] == 290
assert implementation_shortfall(10, 100, 101, [], 104)["total"] == 40

for n, expected in [(1, 20), (4, 10), (100, 2)]:
    costs = cumulative_impact([10000 / n] * n, adv=10000, impact_bps_at_adv=20)
    assert abs(costs["independent_cost"] - expected) < 1e-9
    assert abs(costs["cumulative_cost"] - 20) < 1e-9
```

`implementation_shortfall(quantity, decision, arrival, fills, terminal, multiplier=1)` measures one parent order. Group child fills by instrument, parent ID, side and benchmark times. Deduplicate reports and resolve corrections first. Use one currency. Sign the parent quantity positive for buys and negative for sells. Supply each filled quantity as a positive integer, price per unit and optional total cash fee, negative for a rebate. The contract multiplier applies to price differences and notional. Fees are already cash. Up to 4,096 fills and 10¹² parent units are supported in Python.

Let s be the side sign, Q the absolute parent size, F the total filled units, m the multiplier, D the decision price, A arrival, V actual VWAP and T the terminal mark. This attribution uses the [CFA Institute discussion of opportunity costs](https://www.cfainstitute.org/sites/default/files/-/media/documents/book/rf-publication/2015/rf-v2015-n4-1-pdf.pdf#page=43).

| Component | Cash cost | Example |
|---|---|---:|
| Delay on filled units | s m F (A − D) | 6 |
| Execution after arrival | s m F (V − A), zero without fills | 6 |
| Missed opportunity on residual | s m (Q − F)(T − D) | 16 |
| Explicit fees | Sum of fill fees | 1 |

A paper purchase earns 40. The six executed units earn 12 before the fee and 11 after it. The difference is 29, or 10,000 × 29 / (m Q D) = 290 bp. A sale of 10 at decision 100, arrival 99, six filled at 98 and terminal 96 has the same cost with a fee of one. Full execution at D without fees costs zero. Missing a losing trade gives a negative missed cost. Use the diagnostic to explain performance already reflected in fills. Subtracting it again would duplicate the cost.

## Compare one impact bucket with independent charges

For signed **notional** slices in one direction, define C(X) = X × k/10,000 × √(X/ADV), with X the nonnegative accumulated notional and k the impact in bp at one ADV. `cumulative_impact(slices, adv, impact_bps_at_adv)` charges each child q the increment C(X + |q|) − C(X). These increments telescope to the same total under any same-side split. The code factors the difference of cubes to preserve tiny late increments. Independent charges Σ C(|q|) fall as 1/√n for n equal slices. With the example's 10,000 total and ADV, splitting into 1, 4 or 100 parts gives costs of 20, 10 or 2, while one cumulative bucket always costs 20.

Use 1–4,096 slices in Python. Start a separate bucket for a different instrument, direction or parent. Choose a reset horizon before testing and keep it fixed. Mixed signs raise an error. This sensitivity calculation uses a [metaorder perspective](https://arxiv.org/abs/1102.5457) and assumes no recovery within the bucket. It does not estimate a permanent shift, transient decay or actual fills. Use one impact model per cost source.
