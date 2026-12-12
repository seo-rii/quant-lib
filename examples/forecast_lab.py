"""Deterministic alternating market. Decisions use the calendar only."""

from apthq.backtest import backtest
from apthq.forecast import loss_table


def run():
    prices = [100.0]
    forecasts = []
    for t in range(12):
        direction = 1 if t % 2 == 0 else -1
        forecasts.append(0.0009 * direction)
        prices.append(prices[-1] * (1 + 0.001 * direction))
    targets = [1 if x > 0 else -1 for x in forecasts] + [0]
    # Synthetic immediate fills for this example only. Fixed before scoring.
    strategy = backtest(prices, targets, lag=0, fee_bps=10, liquidate=True)
    cash = backtest(prices, [0] * len(targets), lag=0, fee_bps=10)
    table = loss_table(
        [
            dict(
                asset="A",
                decision=t,
                horizon=1,
                target_end=t + 1,
                available_at=t + 1,
                actual=prices[t + 1] / prices[t] - 1,
                prediction=x,
                reference=0,
                position=targets[t],
                net_return=strategy["returns"][t],
                fit_id="fixed",
                candidate_id="calendar",
                fold=0,
            )
            for t, x in enumerate(forecasts)
        ],
        12,
    )
    return dict(
        mean_loss_gain=table["hac"]["mean"],
        strategy_net=strategy["stats"]["total_return"],
        cash_net=cash["stats"]["total_return"],
        turnover=strategy["stats"]["turnover"],
    )


if __name__ == "__main__":
    print(run())
