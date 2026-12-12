"""Point-in-time observations on a caller-supplied numeric clock.
Vintage semantics inspired by https://fred.stlouisfed.org/docs/api/fred/realtime_period.html
"""

from .metrics import _numbers


def check_times(event_time, available_at, decision_time, fill_time=None, valuation_time=None):
    """Use a common numeric epoch. Equal times additionally need an ordered event stream."""
    times = _numbers(
        [event_time, available_at, decision_time]
        + [x for x in (fill_time, valuation_time) if x is not None]
    )
    if times != sorted(times):
        raise ValueError("event <= availability <= decision <= fill <= valuation required")
    return True


def as_of(records, decision_time, sequence=None, max_age=None, tradable_only=True):
    """Latest event, then latest known revision per symbol. Filter only after selection."""
    _numbers([decision_time])
    if sequence is not None and (type(sequence) is not int or sequence < 0):
        raise ValueError("invalid decision sequence")
    if max_age is not None and _numbers([max_age])[0] < 0:
        raise ValueError("negative max_age")
    seen = set()
    chosen = {}
    for r in records:
        if (
            not isinstance(r, dict)
            or not {"symbol", "event_time", "available_at", "value"} <= r.keys()
        ):
            raise ValueError("need symbol, event_time, available_at and value")
        symbol = r["symbol"]
        t, a = _numbers([r["event_time"], r["available_at"]])
        seq = r.get("sequence", 0)
        if (
            not isinstance(symbol, str)
            or not symbol.strip()
            or t > a
            or type(seq) is not int
            or seq < 0
        ):
            raise ValueError("invalid symbol, availability or sequence")
        if a > decision_time or (
            a == decision_time and sequence is not None and seq > sequence
        ):
            continue
        key = (symbol, a, seq)
        if key in seen:
            raise ValueError("ambiguous release order, supply distinct sequence values")
        seen.add(key)
        if r["value"] is not None:
            _numbers([r["value"]])
        if any(type(r.get(k, True)) is not bool for k in ("tradable", "member")):
            raise ValueError("expected boolean tradable and member")
        priority = (t, a, seq)
        if symbol not in chosen or priority > chosen[symbol][0]:
            chosen[symbol] = (priority, r)
    result = {}
    for symbol in sorted(chosen):
        (t, a, seq), row = chosen[symbol]
        if max_age is not None and decision_time - t > max_age:
            continue
        if tradable_only and (
            not row.get("tradable", True) or not row.get("member", True) or row["value"] is None
        ):
            continue
        result[symbol] = dict(row)
    return result
