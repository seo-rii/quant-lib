"""One or two trading opportunities with a costly terminal sale."""

from apthq.decision import inventory_policy


def main():
    for steps, p in ((1, 0.9), (2, 0.2), (2, 1 / 3), (2, 0.9)):
        result = inventory_policy(steps, p)
        print(steps, p, result["first_action"], round(result["value"], 6))
    # Selling at the end changes the entry decision.
    print("free terminal exit", inventory_policy(1, 0.9, terminal=[0, 0])["first_action"])


if __name__ == "__main__":
    main()
