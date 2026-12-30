"""Offline, synthetic checks for historical signals. No positions or orders are sent."""
from bisect import bisect_right
from datetime import date
from hashlib import sha256
import json
from math import isfinite, log


def log_components(previous, current, opening, closing):
    """Adjusted close pair plus a same-session raw open and close on one price basis."""
    if not all(x is not None and isfinite(x) and x > 0 for x in (previous, current, opening, closing)):
        raise ValueError("missing or invalid bar")
    session = log(closing / opening)
    return dict(session=session, residual=log(current / previous) - session)


def reports(sessions, rows, decision, window, delay=0):
    """Count distinct reporters by issuer and direction in a release window.

    Each input is a screened, single-owner, direct common-stock P or S line
    of an original Form 4. Use opaque, stable issuer and owner identifiers.
    A missing key means no qualifying report was observed in this window.
    """
    if (type(window) is not int or window < 1 or type(delay) is not int or delay < 0
            or any(a >= b for a, b in zip(sessions, sessions[1:]))):
        raise ValueError("invalid window, delay or venue calendar")
    day = sessions.index(decision)
    # One session before the release window prevents arbitrarily old
    # filings from rolling to the first day of a truncated calendar.
    if day < window + delay:
        raise ValueError("insufficient venue history")
    seen = {}
    for row in rows:
        public = bisect_right(sessions, row["filed"]) + delay
        if not day - window < public <= day:
            continue
        if (row["trade"] > row["filed"] or row["code"] not in ("P", "S")
                or not row["owner"] or not row["issuer"]):
            raise ValueError("invalid transaction")
        seen.setdefault((row["issuer"], row["code"]), set()).add(row["owner"])
    return {key: len(value) for key, value in seen.items()}


def buffered(scores, previous, continuous, count, *, multiple=2, seed=None):
    """Select targets with unbroken membership. An optional seed only breaks ties."""
    if (type(count) is not int or count < 1 or type(multiple) is not int or multiple < 1
            or len(previous) > count or len(set(previous)) != len(previous)):
        raise ValueError("invalid size, retention threshold or previous targets")
    if not all(isinstance(name, str) and name for name in scores):
        raise ValueError("use stable nonempty security identifiers")

    def key(name):
        tie = name if seed is None else sha256(f"{seed}|{name}".encode()).hexdigest()
        return (-scores[name], tie, name)

    ranked = sorted((k for k, v in scores.items() if v is not None and isfinite(v)), key=key)
    entitled = set(previous).intersection(continuous, ranked[:count * multiple])
    kept = [k for k in ranked if k in entitled]
    entrants = [k for k in ranked if k not in entitled]
    return kept + entrants[:count - len(kept)]


def example():
    days = [date(2024, 2, 29)] + [date(2024, 3, d) for d in (1, 4, 5, 6)]
    row = dict(issuer="I", owner="O1", trade=days[1], filed=date(2024, 3, 2), code="P")
    lines = [row, dict(row, trade=days[0]), dict(row, owner="O2", filed=days[2])]
    values = dict(A=1., B=3., C=3., D=None)
    return {
        "known_monday": reports(days, lines, days[2], 2)[("I", "P")],
        "known_tuesday": reports(days, lines, days[3], 2)[("I", "P")],
        "continuous": buffered(values, ["A"], ["A"], 2),
        "removed_and_back": buffered(values, ["A"], [], 2),
        "split_day": log_components(100., 102., 50., 51.),
    }


if __name__ == "__main__":
    print(json.dumps(example(), indent=2))
