"""Restricted causal factor formulas. No evaluation of Python code.
Design reading before the event: local Quant chapters 4 and 17.
"""

import ast
import math
from statistics import fmean

from .factors import ranks
from .indicators import RollingStats
from .portfolio import _pf_float, _pf_matrix


def _alpha_cross(row, name):
    live = [x for x in row if x is not None]
    if not live:
        return list(row)
    if name == "rank":
        values = iter((x - 0.5) / len(live) for x in ranks(live))
    else:
        center = fmean(live)
        sigma = (
            0.0 if max(live) == min(live) else math.sqrt(fmean((x - center) ** 2 for x in live))
        )
        values = iter((x - center) / sigma if sigma else 0.0 for x in live)
    return [next(values) if x is not None else None for x in row]


def _alpha_pair(op, a, b):
    if a is None or b is None:
        return None
    if op == "add":
        return _pf_float(a + b)
    if op == "sub":
        return _pf_float(a - b)
    if op == "mul":
        return _pf_float(a * b)
    if not b:
        return None
    return _pf_float(a / b - (1 if op == "ret" else 0))


def _alpha_window(rows, name, k):
    n = len(rows[0])
    if name in ("lag", "delta", "ret"):
        shifted = [[None] * n for _ in range(min(k, len(rows)))] + rows[:-k]
        if name == "lag":
            return shifted
        op = "sub" if name == "delta" else "ret"
        return [
            [_alpha_pair(op, a, b) for a, b in zip(left, right)]
            for left, right in zip(rows, shifted)
        ]
    stats = [RollingStats(k) for _ in range(n)]
    out = []
    for row in rows:
        values = []
        for i, x in enumerate(row):
            if x is None:
                stats[i] = RollingStats(k)
                values.append(None)
            else:
                pair = stats[i].update(x)
                values.append(None if pair is None else _pf_float(pair[name == "ts_std"]))
        out.append(values)
    return out


def formula(prices, expression, volume=None):
    """Evaluate a formula over a dense time-by-asset panel. None marks unavailable scores."""
    if (
        not isinstance(expression, str)
        or not 1 <= len(expression) <= 256
        or not expression.isascii()
    ):
        raise ValueError("use 1..256 ASCII characters")
    try:
        tree = ast.parse(expression.strip(), mode="eval")
    except (SyntaxError, RecursionError) as exc:
        raise ValueError("invalid formula") from exc
    nodes = sum(1 for _ in ast.walk(tree))
    close = _pf_matrix(prices, positive=True)
    size = len(close) * len(close[0])
    if nodes > 96 or size > 200000 or nodes * size > 6000000:
        raise ValueError("formula too large")
    fields = {"close": close}
    if volume is not None:
        v = _pf_matrix(volume)
        if len(v) != len(close) or len(v[0]) != len(close[0]) or any(min(row) < 0 for row in v):
            raise ValueError("need aligned nonnegative volume")
        fields["volume"] = v

    def visit(node, depth=0):
        if depth > 16:
            raise ValueError("formula too deep")
        if isinstance(node, ast.Name) and node.id in fields:
            return fields[node.id]
        if isinstance(node, ast.Constant):
            x = _pf_float(node.value)
            return [[x] * len(close[0]) for _ in close]
        ops = {ast.Add: "add", ast.Sub: "sub", ast.Mult: "mul", ast.Div: "div"}
        if isinstance(node, ast.BinOp) and type(node.op) in ops:
            left = visit(node.left, depth + 1)
            right = visit(node.right, depth + 1)
            return [
                [_alpha_pair(ops[type(node.op)], a, b) for a, b in zip(x, y)]
                for x, y in zip(left, right)
            ]
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
            return [
                [None if x is None else -x for x in row]
                for row in visit(node.operand, depth + 1)
            ]
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and not node.keywords:
            name = node.func.id
            if len(node.args) == 2 and name in ("lag", "delta", "ret", "ts_mean", "ts_std"):
                k = node.args[1]
                if (
                    not isinstance(k, ast.Constant)
                    or type(k.value) is not int
                    or not 1 <= k.value <= 50000
                ):
                    raise ValueError("use a literal window in 1..50000")
                return _alpha_window(visit(node.args[0], depth + 1), name, k.value)
            if len(node.args) == 1:
                rows = visit(node.args[0], depth + 1)
                if name in ("rank", "zscore"):
                    return [_alpha_cross(row, name) for row in rows]
                if name == "abs":
                    return [[None if x is None else abs(x) for x in row] for row in rows]
                if name == "log":
                    return [
                        [math.log(x) if x is not None and x > 0 else None for x in row]
                        for row in rows
                    ]
        raise ValueError("unsupported formula or missing field")

    return [list(row) for row in visit(tree.body)]


def factor_weights(scores, gross=1.0, long_only=False):
    """Demean available scores, normalize gross. Long-only keeps the positive deviations."""
    if _pf_float(gross) < 0 or type(long_only) is not bool:
        raise ValueError("invalid gross or long_only")
    width = len(scores[0]) if scores else 0
    if width < 2:
        raise ValueError("need at least two assets")
    out = []
    for row in scores:
        if len(row) != width:
            raise ValueError("inconsistent widths")
        valid = [_pf_float(x) for x in row if x is not None]
        center = fmean(valid) if valid else 0
        weights = [0.0 if x is None else x - center for x in row]
        if valid and min(valid) == max(valid):
            weights = [0.0] * width
        if long_only:
            weights = [max(x, 0.0) for x in weights]
        denom = math.fsum(map(abs, weights))
        out.append([x / denom * gross if denom else 0.0 for x in weights])
    return out
