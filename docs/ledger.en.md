# Shared cash and pending orders

[한국어](ledger.ko.md) · [Code](../apthq/ledger.py) · [Tests](../tests/test_ledger.py)

`order_ledger(initial_cash, events, holdings=None, fee_bps=0, buy_fee_bps=None, sell_fee_bps=None)` accepts a complete ordered event stream for a single simulated session. Cash is shared across symbols. Start with nonnegative cash and optionally a map of integer holdings. One call returns a summary. For intermediate states, keep an `OrderLedger` in memory. Both interfaces are offline.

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
| correct_fill | fill_id, ref_fill_id, price | Append a price correction for the latest version of a fill. |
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

## Apply one event and resume from a checkpoint

`OrderLedger(initial_cash, holdings=None, fee_bps=0, buy_fee_bps=None, sell_fee_bps=None)` accepts the same balances and rates. Use a single writer. Each `apply(event)` validates one transition and returns a detached `summary()`. On `ValueError` the state, counters and ID registers stay unchanged. Batch replay uses this same method. A transition uses expected constant-time map operations and copies up to 128 symbols for the summary. The ledger never replays a prefix on update or restore.

```python
import json
from apthq.ledger import OrderLedger

book = OrderLedger(101, fee_bps=10)
book.apply(dict(type="submit", order_id="b", symbol="A", side="buy", quantity=1, limit=100))
book.apply(dict(type="cancel", order_id="b"))
book = OrderLedger.restore(json.loads(json.dumps(book.snapshot())))
assert book.summary()["reserved_cash"] == 100.1
trade = dict(type="fill", order_id="b", fill_id="f", quantity=1, price=100)
book.apply(trade)
book.apply(dict(type="cancel_ack", order_id="b"))
book.apply(dict(type="correct_fill", order_id="b", ref_fill_id="f", fill_id="c", price=99))
out = book.apply(trade)
assert out["cash"] == 1.901 and out["fees"] == 0.099
assert out["corrected_fills"] == out["duplicate_fills"] == out["late_cancel_replies"] == 1
```

The fill wins the cancellation race. Append a `correct_fill` event with a fresh `fill_id`, the same `order_id`, the current `ref_fill_id` and a replacement `price`. This updates cash, turnover and fees by the difference, even on a closed order. Quantity, holdings and outstanding reservations stay fixed. Reference the newest correction for the next revision. A stale reference, limit violation or shortfall against reserved cash rejects the correction. Redelivery of an identical fill or correction only increments `duplicate_fills`. Keep the original event journal. Resolve busts and quantity changes upstream. The reference chain draws on [FIX order state changes](https://www.fixtrading.org/wp-content/uploads/download-manager-files/FIX-Latest-as-of-EP284-Order-State-Changes.pdf).

`snapshot()` contains exact rational strings, the accepted event count, live and closed orders, cancellation requests, outstanding replies and all fill identities. Save it separately from the event journal. Snapshot size grows with session history. The 10,000-event limit includes accepted duplicates and survives restoration. The SHA-256 checksum detects accidental changes. Load only trusted checkpoints because a checksum cannot authenticate the writer. CLI and MCP calls remain independent batch replays.
