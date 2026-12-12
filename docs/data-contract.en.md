# Information clocks and revisions
[한국어](data-contract.ko.md) · [Index](../README.md)

`tools.read_csv` keeps the original columns-only API. `read_dataset` also preserves the original timestamp strings, format and optional metadata. The wide CSV has strictly increasing times and finite numbers. Without a time column timestamps are None. Convert local times to a consistent epoch and resolve DST before joins. The loader never infers publication time from a reporting period.

```python
from apthq.data import as_of, check_times
from apthq.tools import read_dataset

d = read_dataset("examples/market.csv", metadata={"timezone": "UTC", "revision": "r1"})
assert len(d["timestamps"]) == 181
r = dict(symbol="A", event_time=2, available_at=5, sequence=1, value=10, revision="v1")
rows = [r, dict(r, sequence=2, value=11), dict(r, available_at=8, value=12)]
assert as_of(rows, 4) == {}
assert as_of(rows, 5, 1)["A"]["value"] == 10
assert as_of(rows, 5, 2)["A"]["value"] == 11
assert as_of(rows, 8)["A"]["value"] == 12
assert check_times(2, 5, 6, 7, 8)
```

`as_of` uses the latest event among releases known by (decision_time, sequence), then the most recent revision of that event. Omitting sequence means the end of that instant. For equal release times within a symbol assign distinct sequence numbers. Later corrections are new rows. `check_times` checks numeric order from event to availability to decision to optional fill and valuation. Enforce venue order separately within ties.

Record session calendar, timezone, instrument IDs, currency, tick, lot, multiplier, raw or adjusted prices, universe and revision in metadata. Keep prices and cash flows consistent with the selected adjustment. Record membership and tradability on each update. Set member false on exit, tradable false on halt and value None with a reason for missing collection. The latest such row blocks resurrection of an earlier quote. For a full audit use tradable_only=False. Apply max_age in clock units since the event for any carry. Separate delisting settlement from quote selection. Do not silently replace missing prices with zero or remove failed assets from the entire history.

See [ALFRED real-time periods](https://fred.stlouisfed.org/docs/api/fred/realtime_period.html), [tests](../tests/test_data.py) and [B1/B4/B6](references.en.md).
