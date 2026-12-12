"""Synthetic common-fold benchmark. Run with python3 -m examples.allocation_lab."""

import math
import random

from apthq.allocation import allocation_report, compare_allocations, fit_pca, project_pca
from apthq.portfolio import asset_returns


def synthetic_prices(seed=113):
    """Four correlated assets with a change in common volatility."""
    rng = random.Random(seed)
    prices = [[100.0] * 4]
    for t in range(181):
        market = rng.gauss(0, 0.004 if t < 110 else 0.012)
        sector = rng.gauss(0, 0.006)
        moves = [
            market + sector + rng.gauss(0, 0.003),
            0.8 * market + sector + rng.gauss(0, 0.006),
            0.5 * market - sector + rng.gauss(0, 0.004),
            -0.1 * market + rng.gauss(0, 0.007),
        ]
        prices.append([x * math.exp(y) for x, y in zip(prices[-1], moves)])
    return prices


def main():
    prices = synthetic_prices()
    history = prices[:81]
    fit = fit_pca(asset_returns(history), components=2)
    next_row = project_pca(fit, asset_returns(prices[80:82]))[0]
    print("Training variance ratios", fit["explained_variance_ratio"])
    print("Frozen PCA scores at row 81", next_row)
    # Prespecify a relative return view and its error variance in daily units.
    views = {"p": [[1, -1, 0, 0]], "q": [0.0002], "omega": [[0.00001]], "tau": 0.05}
    options = {"lag": 1, "fee_bps": 2, "slippage_bps": 1, "liquidate": True}
    for estimator in ("fixed", "oas", "ew"):
        fit = allocation_report(history, estimator=estimator)
        print(
            estimator,
            "rank",
            fit["rank"],
            "condition",
            fit["condition_number"],
            "shrinkage",
            fit["shrinkage"],
        )
        out = compare_allocations(
            prices,
            train=80,
            test=20,
            estimator=estimator,
            options=options,
            views=views,
            components=2,
            cost_bps=3,
            risk_aversion=10,
        )
        print("method              risk_RMSE   turnover       HHI     costs      net")
        for method, result in out["methods"].items():
            stats = result["stats"]
            print(
                f"{method:18} {result['risk_rmse']:10.6f} {stats['turnover']:10.3f}"
                f" {result['mean_concentration']:9.3f} {stats['trading_cost']:9.5f}"
                f" {stats['total_return']:9.3%}"
            )


if __name__ == "__main__":
    main()
