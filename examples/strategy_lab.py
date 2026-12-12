"""Bundlable synthetic research example. See docs/audit and docs/alpha."""

import json
import math

from apthq.alpha import factor_weights, formula
from apthq.audit import audit
from apthq.backtest import replay
from apthq.factors import factor_report
from apthq.research import grid
from apthq.volatility import volatility_test


def main():
    panel = [
        [100 + 2 * math.sin(t / (5 + j) + j) + 0.01 * t for j in range(4)] for t in range(121)
    ]
    single = [row[0] for row in panel]
    # Prespecify strategies, costs and cutoff. Keep the final 40 intervals for validation.
    costs = dict(
        lag=1, buy_fee_bps=1, sell_fee_bps=3, slippage_bps=1, adv=10, impact_bps_at_adv=12
    )
    search = audit(single, 80, grid("breakout", window=[4, 8, 12]), samples=9, seed=4, **costs)
    risk = volatility_test(single, 80)
    scores = formula(panel, "-rank(ret(close,5))")
    # Warm indicators on the prefix. Start flat at the same boundary for the fixed factor.
    targets = factor_weights(scores, gross=0.8)
    factor = replay(panel[80:], targets[80:], **costs)
    diagnostic = factor_report(
        panel[80:], scores[80:], horizons=[1, 5], quantiles=2, lag=costs["lag"]
    )
    return {
        "synthetic": True,
        "selected": search["candidate"],
        "pbo": search["selection"]["pbo"],
        "null_p": search["null"]["pvalue"],
        "holdout": search["holdout"]["stress"]["base"],
        "variance": risk["scores"],
        "factor": factor["stats"],
        "rank_ic": diagnostic["horizons"]["1"]["rank_ic"],
    }


if __name__ == "__main__":
    print(json.dumps(main(), sort_keys=True, allow_nan=False, indent=2))
