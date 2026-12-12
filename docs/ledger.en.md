# Shared cash and pending orders

[한국어](ledger.ko.md) · [Code](../apthq/ledger.py) · [Tests](../tests/test_ledger.py)

`order_ledger(initial_cash, events, holdings=None, fee_bps=0, buy_fee_bps=None, sell_fee_bps=None)` accepts a complete ordered event stream for a single simulated session. Cash is shared across symbols. Start with nonnegative cash and optionally a map of integer holdings. One call returns a summary. Replay an event prefix to inspect intermediate state. There is no exchange connection or persistent state.

```python
from apthq.ledger import order_ledger

events = [
    {
        "type": "submit",
        "order_id": "a",
        "symbol": "A",
        "side": "buy",
        "quantity": 5,
        "limit": 100,
    },
    {"type": "cancel", "order_id": "a"},
    {"type": "fill", "order_id": "a", "fill_id": "f1", "quantity": 2, "price": 99},
    {"type": "cancel_ack", "order_id": "a"},
]
pending = order_ledger(1000, events[:3], holdings={"B": 3}, fee_bps=10)
assert pending["reserved_cash"] == 300.3
assert pending["available_cash"] == 501.502
final = order_ledger(1000, events, holdings={"B": 3}, fee_bps=10)
assert final["available_cash"] == 801.802
assert final["holdings"] == {"A": 2, "B": 3}
```

The buy reserves 500.5. While cancellation is pending, two units fill for 198 plus 0.198 in fees. The remaining three still reserve 300.3 until the acknowledgement. A concurrent buy of symbol B must fit the available balance.

## Event contract

Each event has `type` and a session-unique `order_id` referencing the original submission. Only the fields below are allowed in addition.

| Type | Additional fields | Effect |
|---|---|---|
| submit | symbol, side (buy/sell), quantity, limit | Reserve limit × units × (1+buy rate) or lock sell inventory. Order IDs cannot be reused. |
| fill | fill_id, quantity, price | Incremental units, including partial fills. Release this quantity at the original limit and settle at the actual price. Buy prices must be ≤ limit and sell prices ≥ limit. |
| cancel | optional cancel_id | Keep the remaining reservation and accept fills until a response. Only one request can be pending per order. Retries require a new cancel_id. |
| cancel_ack | matching cancel_id if supplied | Cancel the entire remainder and release the reservation. |
| cancel_reject | matching cancel_id if supplied | Reject the cancellation. The remaining order stays live and reserved. |
| reject | none | Close the remaining order and release it. Previous fills stand. |

Identical repeats of (fill_id, order_id, quantity, price) count once even after closure. Reuse of a fill ID with a different payload raises ValueError. A full fill or order rejection during cancellation wins the race. One matching late cancellation reply increments late_cancel_replies without changing balances. Unknown or stale references, duplicate submissions, unmatched replies, borrowing, short sales and overfills stop replay. Normalize exchange-specific corrections and ordering before calling.

## Reading the summary

- cash includes reserved_cash. available_cash is their difference. Per symbol, available_units is holdings minus reserved_units. open_orders includes pending_cancels. submitted equals open_orders + filled_orders + cancelled_orders + rejected_orders. Partially filled orders count under their final state.
- turnover is absolute executed notional. fees use each side's override if present, including zero. Otherwise fee_bps applies. Rates are in [0,10000) basis points. Exact fractions of decimal inputs avoid rounding drift internally. Money is converted to floats at the output boundary. The model assumes immediate settlement, no exchange rounding, tax, mark-to-market or margin.
- Python allows up to 10,000 events and MCP 1,024. Limits are 128 distinct symbols, 256 characters per nonblank ID or symbol, 10¹² units per input and 10³⁰ per monetary input. Submit and fill quantities must be positive integers. The replay takes linear event processing time and retains session IDs for consistency checks.

Chapters 8 and 18 of the local quant notes cover execution, partial fills and replay deduplication. The event schema and accounting conventions above are local simulation choices. Adapt them to the event feed and settlement rules you use.
