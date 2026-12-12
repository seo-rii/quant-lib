# Execution and accounting
[한국어](accounting.ko.md) · [Index](../README.md)

|Model|Unit and fill|Funding and cancel|End and fee|
|---|---|---|---|
|replay|fractional weight, full fills|exposure cap and borrowing cost|liquidate by default, nonnegative costs|
|replay_book|target units, IOC visible depth|reject insufficient cash, residual expires|mid, nonnegative|
|passive_replay|integer FIFO by price|negative cash possible, cancel on arrival|mid, rebates allowed|
|order_ledger|confirmed units across assets|reserve cash or stock until ACK, long only|external valuation, nonnegative|
|C++ Ledger|one asset Fill|borrowing possible, cancel managed by caller|caller mark, negative fee allowed|

At zero starting cash the queue can fill a bid at 99 and show −99 cash. The reservation ledger rejects the submission. An inserted mark changes a one-event markout, with no change to final P&L. Use a market or time clock when message counts differ.

```python
from apthq.making import passive_replay
from apthq.ledger import order_ledger

base = [
    dict(kind="place", mid=100, id="b", side="buy", price=99, units=1, ahead=0),
    dict(kind="trade", mid=100, side="buy", price=99, units=1),
    dict(kind="mark", mid=97),
]
a, b = [
    passive_replay(seq, 1, horizons=[1])
    for seq in (base, base[:2] + [dict(kind="mark", mid=100)] + base[2:])
]
assert a["pnl"] == b["pnl"] == -2
assert (a["markouts"]["1"], b["markouts"]["1"]) == (-2, 1)
events = [
    dict(type="submit", order_id="b", symbol="A", side="buy", quantity=5, limit=100),
    dict(type="fill", order_id="b", fill_id="1", quantity=2, price=99),
    dict(type="cancel", order_id="b"),
    dict(type="fill", order_id="b", fill_id="2", quantity=1, price=99),
    dict(type="cancel_ack", order_id="b"),
]
assert order_ledger(1000, events[:4], fee_bps=10)["reserved_cash"] == 200.2
assert order_ledger(1000, events, fee_bps=10)["cash"] == 702.703
```

**Hand trace**. Start with 1,000 cash, no stock, offer to buy 5 at 100 and pay 10 bp. Reserved units stay zero because the bid locks cash. Mark remaining shares at 98 after the ACK. Total wealth is 702.703 + 3 × 98 = 996.703.

|Event|Cash|Reserved cash|Units|Cumulative fees|
|---|---:|---:|---:|---:|
|Observe|1000|0|0|0|
|Bid|1000|500.5|0|0|
|Fill 2 at 99|801.802|300.3|2|.198|
|Cancel sent|801.802|300.3|2|.198|
|Fill 1 at 99|702.703|200.2|3|.297|
|ACK and mark|702.703|0|3|.297|

See [ledger](ledger.en.md), [queue](making.en.md) and [execution costs](costs.en.md).

## A fill while cancellation is pending

A [FIX cancellation race](https://www.fixtrading.org/online-specification/order-state-changes/) needs two projections. With 100 cash and zero fee, submit a bid for one at 99. The ledger reserves 99. Keep that reservation and the live simulated queue position on the cancel request. A trade ahead of the ACK consumes the bid. Apply the confirmed fill **once** and record the late reply. The queue has no live cancellation target. Sending another cancel there is an error. A queue prediction alone never settles real balances.

```python
from apthq.ledger import order_ledger
from apthq.making import passive_replay

events = [
    dict(type="submit", order_id="b", symbol="A", side="buy", quantity=1, limit=99),
    dict(type="cancel", order_id="b"),
    dict(type="fill", order_id="b", fill_id="x", quantity=1, price=99),
    dict(type="cancel_ack", order_id="b"),
]
book = order_ledger(100, events)
assert (book["cash"], book["holdings"]["A"], book["late_cancel_replies"]) == (1, 1, 1)
queue = passive_replay(
    [
        dict(kind="place", id="b", mid=100, price=99, side="buy", units=1, ahead=0),
        dict(kind="trade", mid=100, side="buy", price=99, units=1),
    ],
    inventory_limit=1,
    initial_cash=100,
)
assert queue["cash"] == 1 and not queue["open_orders"]
```

Parent-level [implementation shortfall](costs.en.md) attributes realized execution and missed volume. Deduct neither that total nor the realized spread again from ledger cash.
