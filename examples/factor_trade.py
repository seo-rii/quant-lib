"""A single cross-section through integer fills, including an explicit spread."""

from apthq.alpha import factor_weights
from apthq.execution import target_order
from apthq.ledger import order_ledger


def factor_trade():
    scores = [3, 1, 2]
    weights = factor_weights([scores], gross=0.5, long_only=True)[0]
    order = target_order(1000, 1000, 0, weights[0], 99, 101, 10, fee_bps=10)
    events = [
        dict(
            type="submit",
            order_id="a",
            symbol="A",
            side="buy",
            quantity=order["quantity"],
            limit=order["limit"],
        ),
        dict(type="fill", order_id="a", fill_id="f", quantity=3, price=101),
        dict(type="cancel", order_id="a"),
        dict(type="cancel_ack", order_id="a"),
    ]
    account = order_ledger(1000, events, fee_bps=10)
    pnl = account["cash"] + 104 * account["holdings"]["A"] - 1000
    return {
        "scores": scores,
        "weights": weights,
        "order": order,
        "account": account,
        "net_pnl": pnl,
    }


if __name__ == "__main__":
    print(factor_trade())
