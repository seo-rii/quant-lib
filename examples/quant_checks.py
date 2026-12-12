"""Offline reproduction from a trusted checkout. Supports python -I -S.
The synthetic scenarios and parameter choices follow the supplied priority review.
"""

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path


def cpp_check(lib, compiler):
    with tempfile.TemporaryDirectory() as d:
        result = {}
        for std in ("gnu++17", "gnu++20"):
            for name in ("test", "example"):
                exe = Path(d) / (name + ".exe")
                subprocess.run(
                    [
                        compiler,
                        "-std=" + std,
                        "-O2",
                        str(lib / "cpp" / (name + ".cpp")),
                        "-o",
                        str(exe),
                    ],
                    check=True,
                )
                if name == "test":
                    result[std] = {
                        "tests": subprocess.check_output([str(exe)]).decode().strip()
                    }
                else:
                    for last in ("12", "12.0000000000000001"):
                        result[std][last] = (
                            subprocess.check_output(
                                [str(exe)], input=("10 11 12 " + last + "\n").encode()
                            )
                            .decode()
                            .split()
                        )
        return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "directory", nargs="?", type=Path, default=Path(__file__).resolve().parents[1]
    )
    p.add_argument("--quick", action="store_true")
    p.add_argument("--paths", type=int, choices=None, default=2000)
    p.add_argument("--cpp", action="store_true")
    p.add_argument("--compiler", default="g++")
    args = p.parse_args()
    if not 20 <= args.paths <= 2000:
        p.error("use 20..2000 paths")
    lib = args.directory.resolve()
    if not (lib / "apthq/__init__.py").is_file():
        p.error("pass a trusted quant-lib root")
    sys.path.insert(0, str(lib))
    from apthq import __version__
    from apthq.allocation import hrp_sensitivity
    from apthq.alpha import factor_experiment
    from apthq.audit import training_sensitivity
    from apthq.decision import inventory_policy
    from apthq.execution import target_order
    from apthq.multiple import test_budget
    from apthq.shortfall import implementation_shortfall
    from apthq.tools import read_dataset
    from examples import change_lab, forecast_lab

    request = json.loads((lib / "examples/audit.json").read_text())
    train = request["train"]
    prices = read_dataset(lib / "examples/market.csv", max_rows=train + 1)["columns"]["close"]
    checks = training_sensitivity(
        prices,
        train,
        request["candidates"],
        sample_counts=(39,) if args.quick else (39, 999),
        objective=request["objective"],
        seed=request["seed"],
        **request["options"],
    )
    factor = factor_experiment(
        [[100] * 3] * 3,
        [[1, 2, 3]] * 3,
        styles=[[[1], [2], [3]]] * 3,
        options={"fee_bps": 2, "lag": 0},
    )
    result = dict(
        version=__version__,
        orders=[
            target_order(50000, 50000, 0, 0.29, 99, 101, 200, lot=lot)["quantity"]
            for lot in [1, 5]
        ],
        neutralization=factor["neutralization"],
        net=factor["stats"]["total_return"],
        dp=[inventory_policy(h, p)["value"] for h, p in [(1, 0.9), (2, 0.2), (2, 0.9)]],
        partial_fill=implementation_shortfall(
            10, 100, 101, [dict(quantity=6, price=102, fee=1)], 104
        ),
        test_budgets=[test_budget(n, 199 if n <= 6 else 1999) for n in (5, 6, 14, 15, 20)],
        pbo=checks["pbo"],
        null=checks["null"],
        forecast=forecast_lab.run(),
        hrp=hrp_sensitivity([[1, 0.8, 0.1], [0.8, 1, 0.2], [0.1, 0.2, 1]]),
    )
    if not args.quick:
        result["changes"] = change_lab.run(args.paths)
    if args.cpp:
        result["cpp"] = cpp_check(lib, args.compiler)
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
