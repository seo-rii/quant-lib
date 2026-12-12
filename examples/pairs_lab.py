"""Synthetic experiment. Freeze cost and model choices before looking at the holdout."""

import json

from apthq.pairs import pairs_lab, synthetic_pair


def main():
    result = {}
    costs = {
        "lag": 1,
        "buy_fee_bps": 1,
        "sell_fee_bps": 3,
        "slippage_bps": 2,
        "borrow_bps": 0.1,
        "impact_bps_at_adv": 8,
        "adv": [20, 30],
    }
    for scenario in ("independent", "cointegrated", "break"):
        sample = synthetic_pair(scenario, n=300, seed=42)
        lab = pairs_lab(
            **sample,
            formation=120,
            window=60,
            entry=1.5,
            process_variance=1e-6,
            simulations=99,
            seed=104,
            options=costs,
        )
        result[scenario] = {
            "formation": lab["engle_granger"],
            "holdout": {
                method: {
                    "return": row["stats"]["total_return"],
                    "drawdown": row["stats"]["max_drawdown"],
                    "turnover": row["stats"]["turnover"],
                    "trading_cost": row["stats"]["trading_cost"],
                    "borrow_cost": row["stats"]["borrow_cost"],
                    "max_abs_z": row["max_abs_z"],
                }
                for method, row in lab["methods"].items()
            },
        }
    return {"synthetic": True, "costs": costs, "results": result}


if __name__ == "__main__":
    print(json.dumps(main(), sort_keys=True, allow_nan=False, indent=2))
