"""Synthetic, offline example of two separate clocks for stocks and their issuers."""
import json
import sys
from bisect import bisect_right
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from apthq.data import as_of, check_times


def releases(sessions, statements, delay=0):
    """Date-only convention. Allow one complete session boundary after filing.

    Inputs use YYYYMMDD integers on one venue calendar. This example consumes
    distinct releases of a single issuer-level factor. A null value invalidates
    an earlier observation. A revision can only affect subsequent decisions.
    """
    if not sessions or any(a >= b for a, b in zip(sessions, sessions[1:])):
        raise ValueError("expected ordered, distinct sessions")
    if type(delay) is not int or delay < 0:
        raise ValueError("delay counts additional sessions")
    out = []
    for row in statements:
        if row["filed"] < row["period"]:
            raise ValueError("filing predates its period")
        pos = bisect_right(sessions, row["filed"]) + delay
        if pos < len(sessions):
            out.append(dict(symbol=row["issuer"], event_time=row["period"],
                            available_at=sessions[pos], sequence=row.get("sequence", 0),
                            value=row["score"], accession=row["accession"]))
    return out


def screen(quotes, reports, decision):
    """Join a current tradable security to an issuer report known at the decision.

    Require an actual close on the decision day. Use one share class per issuer,
    resolving ties by security id before looking at scores. This example assumes
    no stale filing cutoff. Production screens should specify their own limit.
    """
    market = as_of(quotes, decision, tradable_only=False)
    statements = as_of(reports, decision, tradable_only=False)
    excluded, unavailable, missing, scored, duplicates = [], [], [], [], []
    seen = set()
    for symbol, quote in sorted(market.items()):
        if not quote["member"]:
            excluded.append(symbol)
            continue
        if (quote["event_time"] != decision or not quote["tradable"]
                or quote["value"] is None or quote["value"] <= 0):
            unavailable.append(symbol)
            continue
        issuer = quote.get("issuer")
        if issuer is not None and issuer in seen:
            duplicates.append(symbol)
            continue
        if issuer is not None:
            seen.add(issuer)
        statement = statements.get(issuer)
        if statement is None or statement["value"] is None:
            missing.append(symbol)
            continue
        scored.append((symbol, statement["value"], statement["accession"]))
    scored.sort(key=lambda r: (-r[1], r[0]))
    return dict(scored=scored, missing=missing, unavailable=unavailable,
                excluded=excluded, duplicate_classes=duplicates)


def example():
    sessions = [20240301, 20240304, 20240305, 20240306, 20240307]
    saturday = dict(issuer="I1", period=20231231, filed=20240302,
                    score=0.08, accession="first")
    reports = releases(sessions, [
        saturday,
        dict(saturday, filed=20240305, score=-0.01, accession="revised"),
        dict(saturday, issuer="I2", score=0.0, accession="zero"),
    ])
    monday, tuesday = sessions[1:3]
    check_times(saturday["period"], reports[0]["available_at"], monday, tuesday, sessions[3])

    def quote(symbol, issuer, **updates):
        fields = dict(symbol=symbol, issuer=issuer, event_time=monday, available_at=monday,
                      value=100.0, member=True, tradable=True)
        return {**fields, **updates}

    quotes = [
        quote("A", "I1"), quote("A2", "I1"), quote("B", "I2"),
        quote("C", None), quote("D", "I4", member=False),
        quote("E", "I5", event_time=sessions[0], available_at=sessions[0]),
        quote("E", "I5", tradable=False, value=None),
    ]
    return dict(decision=monday, first_possible_fill=tuesday,
                **screen(quotes, reports, monday))


if __name__ == "__main__":
    print(json.dumps(example(), indent=2))
