import math
import unittest

from apthq.decision import finite_horizon, inventory_policy
from apthq.stopping import optimal_stopping


def enumerate_policies(steps, signal, inventory, persistence):
    """Enumerate all contingent policy trees, with no memoization or pruning."""
    if not steps:
        return [-2 * inventory]
    values = []
    for target in (inventory, 1 - inventory):
        reward = target * signal * 3 - abs(target - inventory) * 2
        for up in enumerate_policies(steps - 1, signal, target, persistence):
            for down in enumerate_policies(steps - 1, -signal, target, persistence):
                values.append(reward + persistence * up + (1 - persistence) * down)
    return values


class DecisionTests(unittest.TestCase):
    def test_entry_threshold(self):
        for horizon, p, action, value in (
            (1, 0.9, "hold", 0),
            (2, 0.2, "hold", 0),
            (2, 1 / 3, "hold", 0),
            (2, 0.9, "buy", 1.7),
            (2, 1.0, "buy", 2),
        ):
            with self.subTest(horizon=horizon, p=p):
                out = inventory_policy(horizon, p)
                self.assertEqual(out["first_action"], action)
                self.assertAlmostEqual(out["value"], value)

    def test_policy_enumeration_and_feasibility(self):
        for steps in (1, 2, 3):
            for p in (0.0, 0.35, 0.93, 1.0):
                out = inventory_policy(steps, p)
                for idx, (sign, q) in enumerate(out["states"]):
                    values = enumerate_policies(steps, sign, q, p)
                    self.assertAlmostEqual(max(values), out["values"][idx])
                    for row in out["policy"]:
                        self.assertNotEqual(row[idx], "sell" if q == 0 else "buy")

    def test_stopping_reduction(self):
        rewards = [[1, 2], [2, 1], [0, 4], [3, 2]]
        transition = [[0.3, 0.7], [0.6, 0.4]]
        ref = optimal_stopping(rewards, transition, cost=0.1, discount=0.94)

        def available(t, state):
            return [
                ("continue", -0.1, list(enumerate(transition[state]))),
                ("stop", rewards[t][state], []),
            ]

        out = finite_horizon(3, rewards[-1], available, 0.94, "stop")
        self.assertEqual(out["policy"], ref["actions"][:-1])
        self.assertEqual(out["values"], ref["values"][0])
        tied = finite_horizon(
            1, [1], [[[("continue", 0, [(0, 1)]), ("stop", 1, [])]]], no_order="stop"
        )
        self.assertEqual(tied["policy"], [["stop"]])

    def test_terminal_only_custom_and_value_only(self):
        self.assertEqual(inventory_policy(0, 0.5, initial_inventory=1)["value"], -2)
        self.assertEqual(inventory_policy(1, 0.5, terminal=[0, 0])["first_action"], "buy")
        default = inventory_policy(1, 0, initial_signal=-1, initial_inventory=2, limit=2)
        self.assertEqual(default["value"], -7)
        table = [[[("hold", 2, [(1, 1)])], [("exit", 5, [])]]]
        out = finite_horizon(1, [10, 20], table, discount=0.5, return_policy=False)
        self.assertEqual(out["values"], [12, 5])
        self.assertIsNone(out["policy"])
        self.assertEqual(finite_horizon(0, [2], [])["values"], [2])

    def test_bad_kernel_and_bounds(self):
        for actions in (
            [],
            [("a", 0, [(1, 1)])],
            [("a", 0, [(0, -0.1)])],
            [("a", math.nan, [])],
            [("a", 0, [(0, 0.9)])],
            [("a", 0, []), ("a", 1, [])],
            [("a", 0, [(0, False)])],
        ):
            with self.assertRaises(ValueError):
                finite_horizon(1, [1], [[actions]])
        for bad in (
            dict(limit=0),
            dict(initial_signal=0),
            dict(initial_inventory=2),
            dict(buy_cost=-1),
            dict(terminal=[1]),
            dict(discount=1.2),
        ):
            with self.assertRaises(ValueError):
                inventory_policy(2, 0.5, **bad)
        with self.assertRaises(ValueError):
            inventory_policy(3, 1.1)
        with self.assertRaises(ValueError):
            finite_horizon(10**9, [1], [])
