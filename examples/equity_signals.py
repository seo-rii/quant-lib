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


def joint_targets(budgets, instructions, canceled):
    """Combine current goals by security, excluding invalidated instructions.

    The caller first updates the selection state through the decision time.
    Cancellations are per strategy and persist until a fresh selection.
    Leftover budget remains cash, including canceled and unallocated slots.
    """
    if (len(budgets) != len(instructions) or len(canceled) != len(budgets)
            or any(not isfinite(b) or b < 0 for b in budgets) or sum(budgets) > 1 + 1e-12):
        raise ValueError("invalid budgets or strategy alignment")
    targets = {}
    for fraction, goals, blocked in zip(budgets, instructions, canceled):
        if (any(not isfinite(w) or w < 0 for w in goals.values())
                or sum(goals.values()) > 1 + 1e-12):
            raise ValueError("invalid component goals")
        for key, weight in goals.items():
            if key not in blocked and fraction * weight > 0:
                targets[key] = targets.get(key, 0.) + fraction * weight
    return targets, max(0., 1 - sum(targets.values()))


def staggered_wealth(starts, paths, *, rebase=None):
    """Equal initial capital, idle at zero interest until each independent launch.

    starts are session offsets. Each path begins with the first NET return after
    that close and ends at the same close. Rebase only for a common-date diagnostic.
    """
    if (not starts or len(starts) != len(paths)
            or any(type(s) is not int or s < 0 for s in starts)
            or len(set(starts)) != len(starts)):
        raise ValueError("supply distinct launch offsets and a path for each")
    end = starts[0] + len(paths[0])
    if any(not path or s + len(path) != end
           or any(not isfinite(r) or r <= -1 for r in path)
           for s, path in zip(starts, paths)):
        raise ValueError("need aligned paths with strictly positive gross returns")
    if rebase is not None and (type(rebase) is not int or not max(starts) < rebase < end):
        raise ValueError("rebase after each first return and before the end")
    total = [1.]
    values = [1.] * len(starts)
    for t in range(rebase or 0, end):
        for j, s in enumerate(starts):
            if t >= s:
                values[j] *= 1 + paths[j][t-s]
        total.append(sum(values) / len(values))
    return total


def exit_mark(last_mark, last_close, cash, shares=0., successor_close=0.):
    """Compute a one-time exit mark using the raw predecessor and successor closes."""
    numbers = [last_mark, last_close, cash, shares, successor_close]
    if (any(not isfinite(x) or x < 0 for x in numbers)
            or not last_mark or not last_close or (shares and not successor_close)):
        raise ValueError("incomplete payout terms")
    return last_mark * ((cash + shares * successor_close) / last_close)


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
        "net_targets_and_cash": joint_targets([.6, .4], [dict(X=.5, Y=.25), dict(X=.5, Z=.5)],
                                             [{"Y"}, set()]),
        "payout_mark": exit_mark(80., 40., 10., .5, 70.),
        "staggered_wealth": staggered_wealth([0, 1], [[1., -.5], [0.]]),
    }


if __name__ == "__main__":
    print(json.dumps(example(), indent=2))
