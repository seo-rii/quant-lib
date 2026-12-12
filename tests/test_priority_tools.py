"""Test the public schemas, model decisions and group visibility together."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from apthq.bundle import bundle
from apthq.history import logged_call
from apthq.server import Session
from apthq.tools import GROUPS, call, descriptors, read_csv
from examples.forecast_lab import run

ROOT = Path(__file__).resolve().parents[1]


class PublicInterfaces(unittest.TestCase):
    def test_catalog(self):
        all_names = set(json.loads((ROOT / "examples/calls.json").read_text()))
        names = [name for group in GROUPS.values() for name in group]
        self.assertEqual(set(names), all_names - {"catalog"})
        self.assertEqual(len(names), len(set(names)))
        for group, expected in GROUPS.items():
            self.assertEqual(set(t["name"] for t in descriptors(group)), {"catalog", *expected})
        for lang in ("ko", "en"):
            text = (ROOT / "docs" / ("tools." + lang + ".md")).read_text(encoding="utf-8")
            for key in all_names:
                self.assertIn("`" + key + "`", text)

    def test_group_filters_call(self):
        session = Session(group="execution")

        def send(method, params):
            return session.respond(dict(method=method, params=params, id=1, jsonrpc="2.0"))

        send("initialize", dict(protocolVersion="2025-11-25"))
        session.respond(dict(method="notifications/initialized", jsonrpc="2.0"))
        self.assertIn("error", send("tools/call", dict(name="inventory_policy")))
        self.assertEqual(
            len(send("tools/list", {})["result"]["tools"]), len(GROUPS["execution"]) + 1
        )

    def test_research_paths(self):
        args = dict(
            prices=[100, 101, 102, 100, 99, 98, 97, 96, 95],
            train=4,
            samples=1,
            eligibility="common_ready",
            candidates=[dict(name="momentum", window=w) for w in (1, 4)],
        )
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "runs.jsonl"
            report = logged_call(path, "audit", args, manifest={"holdout_id": "test"})
            self.assertEqual(report["status"], "incomparable")
            self.assertFalse(json.loads(path.read_text())["record"]["opened"])
        args = dict(
            prices=list(range(100, 120)),
            train=12,
            test=7,
            options={"lag": 2},
            candidates=[dict(name="momentum", window=3), dict(name="breakout", window=5)],
        )
        r = call("experiment", dict(args, reference_timing="selection_lag"))
        self.assertEqual(r["reference"], r["references"]["selection_lag"])
        self.assertAlmostEqual(r["reference"]["total_return"], 119 / 114 - 1)
        self.assertEqual(
            call("neutralize", dict(scores=[1, 2, 3], styles=[[1], [2], [3]], details=True))[
                "status"
            ],
            "explained",
        )
        self.assertAlmostEqual(
            call("inventory_policy", dict(horizon=2, persistence=0.9))["value"], 1.7
        )
        self.assertEqual(call("test_budget", dict(assets=20))["min_simulations"], 3799)

    def test_internal_clock(self):
        cfg = dict(
            prices="@close",
            train=60,
            test=20,
            methods=["equal", "hrp_tree", "bl_cost_aware"],
            optimizer_costs={"buy_cost_bps": 1, "impact_bps": [1, 2]},
        )
        r = call(
            "compare_allocations",
            dict(cfg, prices="@close,peer"),
            read_csv(ROOT / "examples/market.csv"),
        )
        self.assertEqual(set(r["methods"]), set(cfg["methods"]))
        x = run()
        self.assertGreater(x["mean_loss_gain"], 0)
        self.assertLess(x["strategy_net"], x["cash_net"])

    def test_new_bundle(self):
        s = """from apthq.change import cusum
from apthq.decision import inventory_policy
from apthq.forecast import interval_score, loss_table
from apthq.shortfall import implementation_shortfall
from apthq.allocation import hrp
from apthq.multiple import test_budget
from apthq.execution import target_order
from apthq.alpha import factor_weights
from apthq.options import option_chain_checks
assert interval_score(3,0,2,.1)==22
assert inventory_policy(2,.9)['first_action']=='buy'
assert test_budget(15)['min_simulations']==2099
assert implementation_shortfall(10,100,101,[],104)['total']==40
assert cusum([1,1,1],1)['first_alarm']==2
assert target_order(50000,50000,0,.29,99,101,200,lot=5)['quantity']==145
assert factor_weights([[.3,.1+.2]])==[[0,0]]
assert hrp([[1,.8],[.8,1]],split="tree")
assert option_chain_checks(100,1,0,[dict(strike=100,call=1)])
assert loss_table([dict(asset="A",decision=0,horizon=1,target_end=1,available_at=1,actual=1,prediction=1,reference=0)],1)["differences"]==[1]
"""
        with tempfile.TemporaryDirectory() as d:
            src, out = Path(d) / "src.py", Path(d) / "out.py"
            src.write_text(s)
            bundle(src, out)
            subprocess.run([sys.executable, "-I", "-S", str(out)], cwd=d, check=True)
