import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from apthq.bundle import bundle
from apthq.tools import call, read_csv
from examples.strategy_lab import main


class ExpansionTests(unittest.TestCase):
    def standalone(self, entry, output):
        bundle(entry, output)
        r = subprocess.run(
            [sys.executable, "-I", "-S", str(output)],
            cwd=output.parent,
            check=True,
            capture_output=True,
            text=True,
        )
        return r.stdout

    def test_strategy_lab(self):
        with tempfile.TemporaryDirectory() as d:
            actual = json.loads(self.standalone("examples/strategy_lab.py", Path(d) / "lab.py"))
        self.assertEqual(actual, main())
        self.assertEqual(actual["factor"]["bars"], 40)
        self.assertGreater(actual["holdout"]["fee_cost"], 0)

    def test_other_bundled_primitives(self):
        source = """from apthq.making import passive_replay
from apthq.ledger import order_ledger
from apthq.multiple import adjust_pvalues
from apthq.probability import bayes
from apthq.stopping import optimal_stopping
from apthq.derivatives import monte_carlo
from apthq.autoreg import ou_path
from apthq.technical import session_vwap
assert passive_replay([dict(kind='mark',mid=9)], 1)['pnl']==0
assert order_ledger(10,[])['available_cash']==10
assert adjust_pvalues([0.001,0.9])['discoveries']==1
assert bayes([1,1],[[1,0]])==[1,0]
assert optimal_stopping([[1],[2]],[[1]])
assert monte_carlo(100,100,1,0,.2,pairs=10)
assert len(ou_path(100,99,.1,2,steps=5))==6
assert session_vwap([10],[10],[10],[1])==[10]
print('ok')
"""
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "entry.py"
            p.write_text(source)
            self.assertEqual(self.standalone(p, Path(d) / "out.py").strip(), "ok")

    def test_mcp_cost_vectors(self):
        opts = {"adv": [10, 5], "impact_bps_at_adv": [20, 10], "buy_fee_bps": 2}
        args = {"prices": "@close,peer", "expression": "-rank(ret(close,4))", "options": opts}
        data = read_csv("examples/market.csv")
        r = call("alpha_replay", args, data)
        self.assertGreater(r["stats"]["impact_cost"], 0)
        self.assertGreater(r["stats"]["fee_cost"], 0)
        with self.assertRaises(ValueError):
            call("alpha_replay", dict(args, options={"adv": [1]}), data)
