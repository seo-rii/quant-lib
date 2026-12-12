"""Reproduce the user-supplied CUSUM and stop-policy experiment on synthetic pairs.

Run python3 -m examples.change_lab --trials 2000. No live data or orders.
"""

import argparse
import json
import math
from statistics import fmean, median, stdev

from apthq.backtest import replay
from apthq.change import pair_alarm, stop_on_alarm
from apthq.pairs import pair_path, synthetic_pair

N = 300
FORMATION = 120
BREAK = 150
SCENARIOS = ("cointegrated", "weak_break", "break")
COSTS = dict(lag=1, fee_bps=1, slippage_bps=1, borrow_bps=0, liquidate=True)


def _alarm(prices, threshold, ar):
    return pair_alarm(**prices, formation=FORMATION, threshold=threshold, prewhiten=ar)


def calibrate(trials):
    """Select one finite-horizon threshold per statistic using stable paths only."""
    rank = math.ceil(0.95 * (trials + 1))
    maxima = {"raw": [], "ar1": []}
    for seed in range(trials):
        prices = synthetic_pair("cointegrated", N, seed)
        for key in maxima:
            maxima[key].append(_alarm(prices, 5, key == "ar1")["maximum"])
    return {"rank": rank, **{name: sorted(values)[rank - 1] for name, values in maxima.items()}}


def evaluate_detection(trials, calibration):
    methods = {
        "raw_5": (5, False),
        "raw_calibrated": (calibration["raw"], False),
        "ar1_calibrated": (calibration["ar1"], True),
    }
    result = {name: {} for name in methods}
    for kind in SCENARIOS:
        events = {key: [] for key in methods}
        for seed in range(10000, 10000 + trials):
            prices = synthetic_pair(kind, N, seed)
            for key, (threshold, ar) in methods.items():
                events[key].append(_alarm(prices, threshold, ar)["first_alarm"])
        for key, alarms in events.items():
            delays = [t - BREAK for t in alarms if t is not None and t >= BREAK]
            early = sum(t is not None and t < BREAK for t in alarms)
            if kind == "cointegrated":
                count = trials - alarms.count(None)
                result[key][kind] = {"false_alarms": count, "false_rate": count / trials}
            else:
                result[key][kind] = {
                    "early": early,
                    "misses": alarms.count(None),
                    "detected": len(delays),
                    "median_delay": median(delays) if delays else None,
                }
    return result


def _outcome(prices, targets):
    trial = replay(prices, targets, **COSTS)["stats"]
    return {
        **{key: trial[key] for key in ("total_return", "max_drawdown", "turnover")},
        "utility": trial["total_return"] - trial["max_drawdown"],
    }


def _paired_summary(rows):
    n = len(rows)
    report = {}
    for key in rows[0][0]:
        base = [a[key] for a, b in rows]
        stop = [b[key] for a, b in rows]
        delta = [b - a for a, b in zip(base, stop)]
        report[key] = {
            "base": fmean(base),
            "stop": fmean(stop),
            "stop_minus_base": fmean(delta),
            "paired_mc_se": stdev(delta) / math.sqrt(n),
        }
        if key == "total_return":
            report["wins"] = sum(x > 0 for x in delta)
            report["ties"] = delta.count(0)
            report["losses"] = sum(x < 0 for x in delta)
            k = math.ceil(0.05 * n)
            report["worst_5pct_loss"] = {
                "base": -fmean(sorted(base)[:k]),
                "stop": -fmean(sorted(stop)[:k]),
            }
    return report


def evaluate_trading(trials, threshold):
    report = {}
    for kind in SCENARIOS:
        pairs = []
        for seed in range(20000, 20000 + trials):
            data = synthetic_pair(kind, N, seed)
            alarm = _alarm(data, threshold, True)["first_alarm"]
            targets = pair_path(**data, formation=FORMATION, method="fixed", entry=2, exit=0.5)[
                "targets"
            ]
            prices = list(zip(data["y"][FORMATION:], data["x"][FORMATION:]))
            base = _outcome(prices, targets[FORMATION:])
            if alarm is None:
                stopped = base
            else:
                stopped = _outcome(prices, stop_on_alarm(targets, alarm)[FORMATION:])
            pairs.append((base, stopped))
        report[kind] = _paired_summary(pairs)
    return report


def run(trials=2000):
    if type(trials) is not int or not 19 <= trials <= 2000:
        raise ValueError("use 19..2000 trials")
    cal = calibrate(trials)
    return {
        "synthetic": True,
        "trials": trials,
        "seed_starts": [0, 10000, 20000],
        "length": N,
        "formation": FORMATION,
        "break_index": BREAK,
        "k": 0.5,
        "costs": COSTS,
        "calibration": cal,
        "detection": evaluate_detection(trials, cal),
        "trading": evaluate_trading(trials, cal["ar1"]),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trials", type=int, default=2000)
    print(json.dumps(run(parser.parse_args().trials), indent=2, allow_nan=False))
