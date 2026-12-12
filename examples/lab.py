"""Run python3 -m examples.lab at the repository root."""

from pathlib import Path

from apthq.backtest import replay
from apthq.portfolio import allocation_path, pair_trade, rotate
from apthq.research import grid, walk_forward
from apthq.tools import read_csv


def main():
    data = read_csv(Path(__file__).with_name("market.csv"))
    market = list(zip(data["close"], data["peer"]))
    costs = dict(lag=1, fee_bps=2, slippage_bps=1)
    for name, weights in [
        ("rotation", rotate(market, window=12)),
        ("pairs", pair_trade(market, window=16, entry=1.6)),
        ("risk parity", allocation_path(market, window=30, step=10)),
        ("minimum variance", allocation_path(market, window=30, method="min_variance")),
    ]:
        stats = replay(market, weights, **costs)["stats"]
        print(name, stats["total_return"], stats["max_drawdown"], stats["turnover"])
    candidates = grid("momentum", window=[6, 12, 24], threshold=[0.0, 0.003])
    result = walk_forward(data["close"], 80, 24, candidates, gap=4, **costs)
    for fold in result["folds"]:
        print(fold["start"], fold["end"], fold["candidate"], fold["stats"]["total_return"])


if __name__ == "__main__":
    main()
