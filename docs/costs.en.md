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
- `buy_fee_bps` and `sell_fee_bps` independently fall back to `fee_bps`. Explicit zero overrides the fallback. `slippage_bps` applies to both sides. Costs are nonnegative. `borrow_bps` remains a separate per-bar short charge. Supply these in `options` in CLI/MCP weight simulations and searches.
- Size every trade from pre-trade equity times signed weight change, after drift and the no-trade band. Charge each asset separately. Terminal liquidation is a distinct trade at the final mark. Costs accumulate in starting-capital units. `trading_cost` adds `fee_cost`, `slippage_cost` and `impact_cost`. Financing is in `borrow_cost`. A flat-to-flat fold resets capital to one.

This is a sensitivity model. It assumes complete fills, constant liquidity and no memory across orders. It does not model order slicing, delays within bars or permanent price moves. Avoid adding the same impact to prices already obtained by walking a book. Local Quant chapter 6 motivated the implementation. See [Zarinelli et al. on limits of square-root fits](https://arxiv.org/abs/1412.2152), read before the event.
