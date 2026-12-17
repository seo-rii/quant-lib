"""One bounded registry for MCP and the local JSON CLI. No model or network calls."""

import csv
import inspect
import math
import re
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from itertools import islice

from . import (
    alpha,
    audit,
    autoreg,
    change,
    data,
    decision,
    derivatives,
    execution,
    factors,
    forecast,
    indicators,
    inference,
    learning,
    ledger,
    making,
    metrics,
    multiple,
    nulls,
    options,
    overfit,
    pairs,
    portfolio,
    pricing,
    probability,
    research,
    shortfall,
    signals,
    slicing,
    stopping,
    technical,
    volatility,
)
from .allocation import allocation_report, compare_allocations, cvar_check, estimate_covariance
from .backtest import backtest, replay, trade_cost


def _timestamp(raw, fmt):
    """Return a clock family and a lossless comparison key, never a float."""
    text = raw.strip()
    if not text:
        raise ValueError("empty timestamp")
    fraction = Decimal(0)
    if fmt:
        dt = datetime.strptime(text, fmt)
        fraction = Decimal(dt.microsecond) / 1000000
    else:
        try:
            value = Decimal(text)
        except InvalidOperation:
            pass
        else:
            if not value.is_finite() or "_" in text:
                raise ValueError("invalid timestamp")
            return "numeric", int(text) if re.fullmatch(r"[+-]?[0-9]+", text) else value
        if not re.match(r"^\d{4}-\d{2}-\d{2}", text):
            return "lexical", text
        match = re.fullmatch(
            r"(\d{4}-\d\d-\d\d(?:[T ]\d\d:\d\d(?::\d\d)?)?)(?:[.,](\d+))?(Z|[+-]\d\d:?\d\d)?",
            text,
        )
        if not match:
            raise ValueError("invalid ISO timestamp")
        clock, dec, zone = match.groups()
        if (dec and clock.count(":") != 2) or (zone and ":" not in clock):
            raise ValueError("need full seconds for fractions and time for offsets")
        if zone and zone != "Z":
            zone = zone.replace(":", "")
            if int(zone[-2:]) >= 60 or int(zone[1:3]) >= 24:
                raise ValueError("invalid UTC offset")
            zone = zone[:3] + ":" + zone[3:]
        dt = datetime.fromisoformat(clock + ("+00:00" if zone == "Z" else zone or ""))
        fraction = Decimal("0." + (dec or "0"))
    key = dt.replace(microsecond=0)
    if dt.tzinfo is not None:
        return "utc", (key.astimezone(timezone.utc), fraction)
    return "naive", (key, fraction)


def read_dataset(path, time_format=None, metadata=None, *, sequence_column=None, max_rows=None):
    """Load explicitly selected, UTF-8 CSV with numeric columns. Optional first time column."""
    with open(path, "r", encoding="utf-8-sig", newline="") as file:
        reader = csv.reader(file, strict=True)
        header = next(reader, [])
        if (
            not header
            or len(set(header)) != len(header)
            or any(not k.strip() or "," in k for k in header)
        ):
            raise ValueError("unique, nonempty column names required")
        offset = int(header[0].lower() in ("time", "timestamp", "date", "gmt time", "datetime"))
        if time_format and not offset:
            raise ValueError("time format needs a timestamp as the first column")
        if max_rows is not None and (type(max_rows) is not int or not 1 <= max_rows <= 50000):
            raise ValueError("max_rows must be in 1..50000")
        if sequence_column is not None and (not offset or sequence_column not in header[1:]):
            raise ValueError("need timestamp and distinct sequence column")
        cols = {k: [] for k in header[offset:] if k != sequence_column}
        if not 1 <= len(cols) <= 32:
            raise ValueError("need 1..32 numeric columns")
        timestamps, sequences = [], []
        previous = clock_kind = None
        for i, row in enumerate(islice(reader, max_rows), 2):
            if len(row) != len(header) or i > 50001 or (i - 1) * len(cols) > 200000:
                raise ValueError("bad CSV width or too much data at line %d" % i)
            if offset:
                kind, stamp = _timestamp(row[0], time_format)
                seq = 0
                if sequence_column is not None:
                    token = row[header.index(sequence_column)]
                    if not re.fullmatch(r"[0-9]+", token):
                        raise ValueError("nonnegative integer sequence required")
                    seq = int(token)
                    sequences.append(seq)
                if previous is not None and (kind != clock_kind or (stamp, seq) <= previous):
                    raise ValueError(
                        "timestamps must strictly increase on a consistent clock, with sequence for ties"
                    )
                previous, clock_kind = (stamp, seq), kind
                timestamps.append(row[0])
            for k, value in zip(header[offset:], row[offset:]):
                if k == sequence_column:
                    continue
                try:
                    number = float(value)
                    if not math.isfinite(number):
                        raise ValueError
                except ValueError:
                    raise ValueError("invalid number at line %d in %s" % (i, k)) from None
                cols[k].append(number)
    if not next(iter(cols.values())):
        raise ValueError("empty CSV")
    if metadata is not None and not isinstance(metadata, dict):
        raise ValueError("metadata must be a mapping")
    return {
        "columns": cols,
        "timestamps": timestamps if offset else None,
        "time_column": header[0] if offset else None,
        "time_format": time_format,
        "metadata": dict(metadata or {}),
        "clock_kind": clock_kind,
        "sequences": sequences if sequence_column is not None else None,
    }


def read_csv(path, time_format=None):
    """Preserve the original columns-only interface."""
    return read_dataset(path, time_format)["columns"]


def _array(item, maximum=50000):
    return {"type": "array", "items": item, "maxItems": maximum}


def _enum(*values):
    return {"type": "string", "enum": list(values)}


def _obj(props, required=(), extra=False):
    return {
        "type": "object",
        "properties": props,
        "required": list(required),
        "additionalProperties": extra,
    }


NUM = {"type": "number"}
INT = {"type": "integer"}
BOOL = {"type": "boolean"}
VECTOR = _array(NUM)
MATRIX = _array(_array(NUM, 32))
LEVELS = _array(_array(NUM, 2), 2048)
PRICE = {
    "anyOf": [VECTOR, {"type": "string"}],
    "description": "Positive closes, or preloaded @close.",
}
MARKET = {
    "anyOf": [MATRIX, {"type": "string"}],
    "description": "Time by asset prices, or @A,B.",
}
SERIES = {"anyOf": [VECTOR, {"type": "string"}], "description": "Numeric array or @column."}
MAYBE_NUM = {"type": ["number", "null"]}
MAYBE_INT = {"type": ["integer", "null"]}
GAPPED = {"anyOf": [_array(MAYBE_NUM), {"type": "string"}]}
SCORES = {"anyOf": [_array(_array(MAYBE_NUM, 32)), {"type": "string"}]}
SPEC = _obj({"name": _enum(*signals.STRATEGIES)}, ["name"], NUM)
OPTIONS = _obj(
    {
        "lag": INT,
        "fee_bps": NUM,
        "buy_fee_bps": NUM,
        "sell_fee_bps": NUM,
        "impact_bps_at_adv": {"anyOf": [NUM, _array(NUM, 32)]},
        "adv": {"anyOf": [NUM, _array(NUM, 32)]},
        "slippage_bps": NUM,
        "borrow_bps": NUM,
        "financing_bps": NUM,
        "periods": NUM,
        "gross_limit": NUM,
        "band": NUM,
        "long_only": BOOL,
        "liquidate": BOOL,
    }
)
OPTIONS["description"] = (
    "Default lag 1, costs 0 bps, periods 1, gross_limit 1. long_only clips named signals."
)
TIMING = _enum("precommitted", "selection_lag")
SELECTION = _enum("best", "plateau")
SEARCH = {
    "eligibility": _enum("from_start", "common_ready"),
    "prices": PRICE,
    "candidates": _array(SPEC, 64),
    "objective": _enum("utility", "total_return", "sharpe", "sortino", "calmar"),
    "options": OPTIONS,
}
FOLDS = dict(SEARCH, train=INT, test=INT, gap=INT)
_REGISTRY = {}


def _tool(name, help_text, **fields):
    def register(fn):
        params = inspect.signature(fn).parameters
        schema = {}
        required = []
        for key, param in params.items():
            default = param.default
            if default is inspect.Parameter.empty:
                required.append(key)
            field = fields.get(key, INT if type(default) is int else NUM)
            if default is not inspect.Parameter.empty and default is not None:
                field = dict(field, default=default)
            schema[key] = field
        if fields.keys() - params.keys():
            raise ValueError("unknown schema fields")
        _REGISTRY[name] = (fn, help_text, _obj(schema, required))
        return fn

    return register


@_tool("catalog", "List strategy names, numeric defaults, meanings and registered CSV columns.")
def catalog():
    return {
        "strategies": {
            name: {
                "defaults": {
                    k: p.default
                    for k, p in inspect.signature(fn).parameters.items()
                    if k != "prices"
                },
                "description": fn.__doc__,
            }
            for name, fn in signals.STRATEGIES.items()
        },
        "default_candidates": list(research.DEFAULT_CANDIDATES),
        "groups": GROUPS,
        "example_keys": "examples/calls.json uses each tool name",
        "limits": {
            "numeric_vector": 50000,
            "csv_assets": 32,
            "csv_cells": 200000,
            "candidates": 64,
            "walk_forward_folds": 32,
            "single_schema": "apthq list NAME",
        },
        "retrospective": "Training comparisons, forecast losses, future labels and fill diagnostics are for evaluation only.",
    }


@_tool(
    "snapshot",
    "Latest SMA, EMA, RSI, population sigma, z-score, regression, bands and prior channel.",
    prices=PRICE,
)
def snapshot(prices, window=14):
    if window < 2 or not prices:
        raise ValueError("window >= 2 and prices required")
    funcs = [
        indicators.sma,
        indicators.ema,
        indicators.rsi,
        indicators.rolling_std,
        indicators.zscore,
        indicators.rolling_regression,
        indicators.bollinger,
        indicators.donchian,
    ]
    return {f.__name__: f(prices, window)[-1] for f in funcs}


@_tool(
    "signals",
    "Trailing signed unit targets after each observed close. Use catalog for parameters.",
    prices=PRICE,
    candidate=SPEC,
)
def signal_tail(prices, candidate, tail=10):
    if not 1 <= tail <= 500 or not prices:
        raise ValueError("need prices and tail between 1 and 500")
    return {"targets": signals.signal(prices=prices, **candidate)[-tail:]}


def _opts(options):
    return options or {}


@_tool(
    "backtest",
    "Net close replay for one strategy or explicit targets. Returns stats and optional tail.",
    prices=PRICE,
    candidate=SPEC,
    targets=VECTOR,
    options=OPTIONS,
)
def single(prices, candidate=None, targets=None, options=None, tail=0):
    if (candidate is None) == (targets is None) or not 0 <= tail <= 500:
        raise ValueError("supply exactly one of candidate, targets and tail 0..500")
    if candidate is not None:
        targets = signals.signal(prices=prices, **candidate)
        if _opts(options).get("long_only"):
            targets = [max(0, x) for x in targets]
    result = backtest(prices, targets, **_opts(options))
    return {
        "stats": result["stats"],
        **({k: v[-tail:] for k, v in result.items() if k != "stats"} if tail else {}),
    }


@_tool(
    "compare",
    "Rank up to 64 candidates in sample. Utility is total return minus max drawdown. Plateau averages adjacent grid points.",
    selection=SELECTION,
    **SEARCH,
)
def ranking(
    prices,
    candidates=None,
    objective="utility",
    options=None,
    eligibility="from_start",
    selection="best",
):
    return {
        "ranking": research.compare(
            prices, _choices(candidates), objective, eligibility, selection, **_opts(options)
        )
    }


def _choices(candidates):
    return research.DEFAULT_CANDIDATES if candidates is None else candidates


@_tool(
    "experiment",
    "Select by expanding training windows. Evaluate flat test folds, stress the last pick, resample net returns. Counts are intervals.",
    reference_timing=TIMING,
    selection=SELECTION,
    **FOLDS,
)
def experiment(
    prices,
    train,
    test,
    candidates=None,
    gap=0,
    objective="utility",
    seed=42,
    options=None,
    eligibility="from_start",
    reference_timing="precommitted",
    selection="best",
):
    return research.experiment(
        prices,
        train,
        test,
        _choices(candidates),
        gap,
        objective,
        seed,
        eligibility,
        reference_timing,
        selection,
        **_opts(options),
    )


@_tool(
    "walk_forward",
    "Expanding training, gap, non-overlapping test intervals. Returns fold scores and net performance.",
    selection=SELECTION,
    **FOLDS,
)
def walk_forward(
    prices,
    train,
    test,
    candidates=None,
    gap=0,
    objective="utility",
    options=None,
    eligibility="from_start",
    selection="best",
):
    result = research.walk_forward(
        prices,
        train,
        test,
        _choices(candidates),
        gap,
        objective,
        eligibility,
        selection,
        **_opts(options),
    )
    result.pop("returns")
    return result


@_tool(
    "stress",
    "Compare base, one bar later, +5 bps, and late +10 bps per side.",
    prices=PRICE,
    candidate=SPEC,
    options=OPTIONS,
)
def stress(prices, candidate, options=None):
    return research.stress(prices, candidate, **_opts(options))


@_tool(
    "book_replay",
    "Replay delayed integer target inventory on fresh two-sided snapshots. Mark to mid, no forced close.",
    snapshots=_array(_obj({"bids": LEVELS, "asks": LEVELS}, ["bids", "asks"]), 2048),
    targets=_array(_obj({"units": INT, "limit": NUM}, ["units"]), 2048),
    max_units=INT,
    allow_short=BOOL,
)
def book_replay(snapshots, targets, cash, max_units, lag=1, fee_bps=0.0, allow_short=False):
    result = execution.replay_book(
        snapshots, targets, cash, max_units, lag, fee_bps, allow_short
    )
    equity = result.pop("equity")
    trades = result.pop("trades")
    return {
        **result,
        "end_equity": equity[-1],
        "max_drawdown": max(metrics.drawdowns(equity)),
        "tail": [{k: v for k, v in row.items() if k != "fills"} for row in trades[-10:]],
    }


@_tool(
    "allocation",
    "Weights fitted on entire price history for NEXT allocation. Includes risk and variance shares.",
    prices=MARKET,
    method=_enum("equal", "inverse_volatility", "min_variance", "risk_parity"),
)
def allocation(prices, method="risk_parity", shrinkage=0.1, cap=1.0, periods=1):
    weights = portfolio.allocate(prices, method, shrinkage, cap)
    cov = portfolio.covariance(portfolio.asset_returns(prices), shrinkage)
    risk = portfolio.portfolio_risk(weights, cov, periods)
    return {
        "weights": weights,
        "volatility": risk,
        "contributions": portfolio.risk_contributions(weights, cov) if risk else None,
    }


@_tool(
    "portfolio_replay",
    "Multi-asset rotation, two-column pair, or explicit weight path. Prices and weights are time-major.",
    prices=MARKET,
    method=_enum("rotate", "pair", "custom"),
    targets=MATRIX,
    params=_obj(
        {"window": INT, "top": INT, "skip": INT, "long_short": BOOL, "entry": NUM, "exit": NUM}
    ),
    options=OPTIONS,
)
def portfolio_replay(prices, method="rotate", params=None, targets=None, options=None):
    params = params or {}
    if method == "custom":
        if targets is None or params:
            raise ValueError("custom requires targets and no params")
    elif targets is not None:
        raise ValueError("use method custom for explicit targets")
    else:
        fn = portfolio.rotate if method == "rotate" else portfolio.pair_trade
        targets = fn(prices, **params)
    trial = replay(prices, targets, **_opts(options))
    return {"stats": trial["stats"], "latest_target": targets[-1]}


_tool(
    "diagnostics",
    "Return statistics, lag-1 correlation and path efficiency of prices.",
    prices=PRICE,
)(metrics.diagnostics)
_tool(
    "performance",
    "Simple decimal returns. Sample Sharpe, drawdown, loss VaR and CVaR. Risk-free is per bar.",
    changes=VECTOR,
)(metrics.performance)
_tool("bootstrap", "Seeded circular block bootstrap of net simple returns.", changes=VECTOR)(
    research.bootstrap
)
_tool(
    "book",
    "Best-first [price, units] sides. Previous is [bid, bid_size, ask, ask_size].",
    bids=LEVELS,
    asks=LEVELS,
    previous=_array(NUM, 4),
)(execution.book_features)
_tool(
    "fair_value",
    "Mid, size-weighted mid, largest-level wall mid and size-filtered mid from one book.",
    bids=LEVELS,
    asks=LEVELS,
)(execution.fair_value)
_tool(
    "quote_plan",
    "Take mispriced depth, clear excess inventory at fair, quote one tick inside. Respects the position limit.",
    bids=LEVELS,
    asks=LEVELS,
    position=INT,
    limit=INT,
    clear=INT,
    quote_size=INT,
)(execution.quote_plan)
_tool(
    "micro_price",
    "Stoikov micro-price adjustments to the mid by spread and imbalance bin, estimated in sample.",
    quotes=_array(
        _obj(
            {"bid": NUM, "ask": NUM, "bid_size": INT, "ask_size": INT},
            ["bid", "ask", "bid_size", "ask_size"],
        ),
        2048,
    ),
)(making.micro_price)
_tool(
    "sweep",
    "Consume best-first [price, units] levels up to limit. Positive quantity buys, negative sells.",
    levels=LEVELS,
    quantity=INT,
)(execution.sweep)
_tool(
    "maker_quote",
    "Inventory skew with exponential fills. Sigma in price units per square root time. Intensity is decay per price unit.",
)(execution.maker_quote)
_tool(
    "target_order",
    "Compute signed lot-rounded quantity at touch with cash and unit limits.",
    position=INT,
    max_units=INT,
    allow_short=BOOL,
)(execution.target_order)
_tool(
    "schedule",
    "Split signed integer quantity proportionally to expected integer volumes.",
    quantity=INT,
    volumes=_array(INT, 2048),
)(execution.schedule)
_tool(
    "black_scholes",
    "European price and Greeks with continuous decimal rate and dividend yield.",
    kind=_enum("call", "put"),
)(pricing.black_scholes)
_tool(
    "implied_vol",
    "European implied annual volatility via safeguarded Newton and bisection from premium.",
    kind=_enum("call", "put"),
)(pricing.implied_vol)
_tool(
    "position_size",
    "Magnitude from stop risk and two-sided fees, before cash or leverage constraints.",
)(pricing.position_size)
_tool("kelly", "Binary fractional Kelly allocation. Payoff is net win per unit lost.")(
    pricing.kelly
)


TEXT = {"type": "string", "minLength": 1, "maxLength": 256}
PASSIVE_EVENT = _obj(
    {
        "kind": _enum("place", "cancel", "trade", "reduce", "mark"),
        "mid": NUM,
        "id": TEXT,
        "price": NUM,
        "units": INT,
        "side": _enum("buy", "sell"),
        "ahead": INT,
        "timestamp": NUM,
    },
    ["kind", "mid"],
)


@_tool(
    "passive_replay",
    "Resting orders by price. Supply mid on every event and ahead on placement. Returns PnL and future signed markouts.",
    events=_array(PASSIVE_EVENT, 10000),
    inventory_limit=INT,
    clock=_enum("event", "market", "timestamp"),
    cancel_policy=_enum("event", "carry"),
    cancel_ratio=_array(INT, 2),
    horizons=_array(INT, 16),
    trade_through=BOOL,
)
def passive_replay(
    events,
    inventory_limit,
    maker_bps=0.0,
    cancel_fraction=0.0,
    horizons=None,
    initial_cash=0.0,
    clock="event",
    cancel_policy="event",
    cancel_ratio=None,
    trade_through=False,
):
    result = making.passive_replay(
        events,
        inventory_limit,
        maker_bps,
        cancel_fraction,
        (1, 5) if horizons is None else horizons,
        initial_cash,
        clock,
        cancel_policy,
        cancel_ratio,
        trade_through,
    )
    for key in ("open_orders", "fills"):
        result[key + "_count"] = len(result[key])
        result[key] = result[key][-10:]
    return result


_tool(
    "hedge_order",
    "Integer futures adjustment and residual cash exposure before and after hypothetical fill.",
    spot_units=INT,
)(making.hedge_order)


@_tool(
    "bayes",
    "Discrete posterior. One likelihood row per observation, one column per state.",
    prior=_array(NUM, 32),
    observations=_array(_array(NUM, 32), 2048),
)
def bayes(prior, observations):
    return {"posterior": probability.bayes(prior, observations)}


@_tool(
    "beta_predictive",
    "Beta posterior and predictive success count probabilities for up to 512 draws.",
    successes=INT,
    failures=INT,
)
def beta_predictive(successes, failures, draws=1, alpha=1.0, beta=1.0):
    if draws > 512:
        raise ValueError("use the library above 512 draws")
    return probability.beta_predictive(successes, failures, draws, alpha, beta)


_tool(
    "game_edge",
    "Exact and simulated one-unit edge with state-dependent fill probabilities.",
    values=_array(NUM, 512),
    prior=_array(NUM, 512),
    fill_probabilities=_array(NUM, 512),
    side=_enum("buy", "sell"),
)(probability.game_edge)


@_tool(
    "optimal_stopping",
    "Finite horizon stopping DP. Returns first decision per state.",
    rewards=_array(_array(NUM, 32), 512),
    transition=_array(_array(NUM, 32), 32),
)
def optimal_stopping(rewards, transition, cost=0.0, discount=1.0):
    result = stopping.optimal_stopping(rewards, transition, cost, discount)
    return {k: v[0] for k, v in result.items()}


_tool(
    "bayesian_stopping",
    "Optional sequence of costly Bernoulli trials. Loss is signed.",
    horizon=INT,
)(stopping.bayesian_stopping)
_tool(
    "calibration",
    "Binary forecast Brier, log loss and binned calibration errors.",
    probabilities=VECTOR,
    outcomes=_array(INT),
)(stopping.calibration)
_tool(
    "monte_carlo",
    "Antithetic European option value and sampling error.",
    kind=_enum("call", "put"),
)(derivatives.monte_carlo)
_tool("put_call_parity", "Check European call minus put against discounted spot and strike.")(
    derivatives.put_call_parity
)
_tool(
    "delta_hedge",
    "Delta hedge a short option along an evenly spaced spot path including expiry.",
    prices=PRICE,
    kind=_enum("call", "put"),
)(derivatives.delta_hedge)
_tool("bond_metrics", "Coupon bond price, duration, convexity. Rates are annual decimals.")(
    derivatives.bond_metrics
)
_tool("vasicek_discount", "Vasicek zero-coupon discount factor with constant parameters.")(
    derivatives.vasicek_discount
)


_tool(
    "volatility_test",
    "Compare rolling, EWMA and GARCH variance on held-out squared log returns. Train counts intervals.",
    prices=PRICE,
    train=INT,
    fit=BOOL,
)(volatility.volatility_test)
_tool(
    "arima_forecast",
    "Forecast levels with a small autoregressive integrated moving-average model.",
    values=SERIES,
)(autoreg.arima_forecast)
_tool(
    "ou_fit",
    "Fit stationary mean-reverting OU levels by AR(1) and estimate half-life.",
    values=SERIES,
)(autoreg.ou_fit)


@_tool("ou_path", "Seeded mean-reverting path including its starting value.")
def ou_path(start, mean, kappa, sigma, steps=100, dt=1.0, seed=42):
    if not 1 <= steps <= 512:
        raise ValueError("use 1..512 steps")
    return {"path": autoreg.ou_path(start, mean, kappa, sigma, steps, dt, seed)}


@_tool(
    "technicals",
    "OHLCV snapshot. Session VWAP, ADX and directional indicators, confirmed pivots and trend target.",
    high=PRICE,
    low=PRICE,
    close=PRICE,
    volume=SERIES,
    sessions=_array(INT),
)
def technicals(
    high,
    low,
    close,
    volume,
    sessions=None,
    window=14,
    threshold=25.0,
    confirm=5,
    left=8,
    right=8,
    tail=5,
):
    if not close or not 1 <= tail <= 200:
        raise ValueError("need prices and tail in 1..200")
    return {
        "vwap": technical.session_vwap(high, low, close, volume, sessions)[-tail:],
        "adx_di": technical.adx(high, low, close, window)[-tail:],
        "pivots": technical.confirmed_pivots(high, low, left, right)[-tail:],
        "targets": technical.trend_filter(
            high, low, close, volume, sessions, window, threshold, confirm
        )[-tail:],
    }


@_tool(
    "range_volatility",
    "Per-bar log variance from OHLC bars. Parkinson, Garman-Klass, Rogers-Satchell or Yang-Zhang.",
    open=PRICE,
    high=PRICE,
    low=PRICE,
    close=PRICE,
    estimator=_enum("parkinson", "garman_klass", "rogers_satchell", "yang_zhang"),
)
def range_volatility(open, high, low, close, estimator="yang_zhang", window=20, tail=5):
    if not 1 <= tail <= 500:
        raise ValueError("use 1..500 observations")
    path = volatility.range_variance(open, high, low, close, estimator, window)
    latest = path[-1] if path else None
    return {
        "estimator": estimator,
        "window": window,
        "first_valid": next((i for i, v in enumerate(path) if v is not None), None),
        "variance": path[-tail:],
        "latest_volatility": None if latest is None else math.sqrt(latest),
    }


@_tool(
    "atr_trailing",
    "Apply ATR trailing exit to a target path. Return final observations.",
    high=PRICE,
    low=PRICE,
    close=PRICE,
    targets=SERIES,
)
def atr_trailing(high, low, close, targets, window=14, multiple=3.0, tail=10):
    if not 1 <= tail <= 500:
        raise ValueError("use 1..500 observations")
    return {
        "targets": technical.atr_trailing(high, low, close, targets, window, multiple)[-tail:]
    }


@_tool(
    "volume_filter",
    "Freeze price and volume quantiles on train intervals and compare with full exposure over the remaining prices.",
    prices=PRICE,
    volume=SERIES,
    train=INT,
    options=OPTIONS,
)
def volume_filter(prices, volume, train, return_q=0.9, low_q=0.05, high_q=0.2, options=None):
    result = technical.volume_filter(prices, volume, train, return_q, low_q, high_q)
    path = result.pop("targets")
    # Both policies begin at the first decision eligible under the frozen thresholds.
    start = train + 1
    sample = prices[start:]
    if len(sample) < 2:
        raise ValueError("need at least train+3 observations")
    result["filter"] = backtest(sample, path[start:], **_opts(options))["stats"]
    result["baseline"] = backtest(sample, [1.0] * len(sample), **_opts(options))["stats"]
    result["latest_target"] = path[-1]
    return result


@_tool(
    "alpha_replay",
    "Causal formula on close and optional volume matrices. Same lag for factor diagnostics and net replay. Example rank(ret(close,5)).",
    prices=MARKET,
    expression=TEXT,
    volume=MARKET,
    horizons=_array(INT, 16),
    options=OPTIONS,
)
def alpha_replay(
    prices, expression, volume=None, horizons=None, quantiles=3, options=None, tail=3
):
    if not 1 <= tail <= 100:
        raise ValueError("use 1..100 tail rows")
    opts = _opts(options)
    scores = alpha.formula(prices, expression, volume)
    weights = alpha.factor_weights(
        scores, opts.get("gross_limit", 1.0), opts.get("long_only", False)
    )
    report = factors.factor_report(
        prices,
        scores,
        (1, 5, 10) if horizons is None else horizons,
        quantiles,
        opts.get("lag", 1),
    )
    return {
        "report": report,
        "scores": scores[-tail:],
        "targets": weights[-tail:],
        "stats": replay(prices, weights, **opts)["stats"],
    }


@_tool(
    "factor_report",
    "Forward rank IC and quantile spreads for aligned external scores.",
    prices=MARKET,
    scores=SCORES,
    horizons=_array(INT, 16),
    dates=_array(TEXT),
    details=BOOL,
    hac_lags=INT,
)
def factor_report(
    prices, scores, horizons=None, quantiles=3, lag=1, dates=None, details=False, hac_lags=None
):
    if details and len(prices) * len(horizons if horizons is not None else (1, 5, 10)) > 2048:
        raise ValueError("use direct Python for more than 2048 detailed date horizons")
    return factors.factor_report(
        prices,
        scores,
        (1, 5, 10) if horizons is None else horizons,
        quantiles,
        lag,
        dates,
        details,
        hac_lags,
    )


_tool(
    "adjust_pvalues",
    "Multiple comparisons via Holm, Bonferroni or Benjamini-Hochberg.",
    pvalues=_array(NUM, 1024),
    method=_enum("holm", "bonferroni", "bh"),
)(multiple.adjust_pvalues)
_tool(
    "probabilistic_sharpe",
    "Probability against a benchmark Sharpe. Use per-bar units.",
    changes=SERIES,
)(multiple.probabilistic_sharpe)
_tool(
    "deflated_sharpe",
    "Selection-adjusted Sharpe probability. Supply all per-bar trial Sharpes.",
    changes=SERIES,
    trial_sharpes=_array(NUM, 4096),
    effective_trials=NUM,
)(multiple.deflated_sharpe)
_tool(
    "sharpe_inference",
    "Per-bar Sharpe interval, optional serial-dependence widening and minimum track record.",
    changes=SERIES,
)(multiple.sharpe_inference)


AUDIT_FIELDS = dict(SEARCH, objective=_enum("utility", "total_return"), seed=INT, samples=INT)


@_tool(
    "null_search",
    "Repeat the complete candidate search on seeded random-sign price paths.",
    **AUDIT_FIELDS,
)
def null_search(
    prices,
    candidates=None,
    objective="utility",
    samples=39,
    seed=42,
    options=None,
    eligibility="from_start",
):
    return nulls.null_search(
        prices, _choices(candidates), objective, samples, seed, eligibility, **_opts(options)
    )


_tool(
    "pbo",
    "Estimate selection instability on contiguous complementary blocks. Rows of net returns by candidate.",
    changes=MARKET,
    objective=AUDIT_FIELDS["objective"],
)(overfit.pbo)


@_tool(
    "audit",
    "Check the entire search on a prefix. Freeze the winner before evaluating the holdout with stressed costs.",
    train=INT,
    reference_timing=TIMING,
    **AUDIT_FIELDS,
)
def run_audit(
    prices,
    train,
    candidates=None,
    gap=0,
    blocks=4,
    objective="utility",
    samples=39,
    seed=42,
    options=None,
    eligibility="from_start",
    reference_timing="selection_lag",
):
    return audit.audit(
        prices,
        train,
        _choices(candidates),
        gap,
        blocks,
        objective,
        samples,
        seed,
        eligibility,
        reference_timing,
        **_opts(options),
    )


_tool(
    "trade_cost",
    "One signed order with per-side fees, slippage and square-root impact. Use matching units for notional and ADV.",
)(trade_cost)


LEDGER_EVENT = _obj(
    {
        "type": _enum(
            "submit", "fill", "cancel", "cancel_ack", "cancel_reject", "correct_fill", "reject"
        ),
        "order_id": TEXT,
        "symbol": TEXT,
        "side": _enum("buy", "sell"),
        "quantity": INT,
        "limit": NUM,
        "fill_id": TEXT,
        "ref_fill_id": TEXT,
        "price": NUM,
        "cancel_id": TEXT,
    },
    ["type", "order_id"],
)


_tool(
    "order_ledger",
    "Multi-asset long-only account with reservations, partial fills and asynchronous cancellation.",
    events=_array(LEDGER_EVENT, 1024),
    holdings=_obj({}, extra=INT),
)(ledger.order_ledger)


VINTAGE = _obj(
    {
        "symbol": TEXT,
        "event_time": NUM,
        "available_at": NUM,
        "sequence": INT,
        "revision": TEXT,
        "reason": TEXT,
        "value": MAYBE_NUM,
        "member": BOOL,
        "tradable": BOOL,
    },
    ["symbol", "event_time", "available_at", "value"],
)
_tool(
    "as_of",
    "Latest released vintage per symbol on a numeric clock. Apply tradability and age after revision selection.",
    records=_array(VINTAGE, 4096),
    sequence=INT,
    tradable_only=BOOL,
)(data.as_of)
_tool(
    "hac_mean",
    "Bartlett/Newey-West normal interval for a mean or aligned paired differences.",
    values=GAPPED,
    benchmark=GAPPED,
)(inference.hac_mean)


@_tool(
    "neutralize",
    "Remove groups then cross-sectional styles. One snapshot only.",
    scores=_array(MAYBE_NUM, 2048),
    groups=_array(TEXT, 2048),
    styles=MATRIX,
    details=BOOL,
)
def neutralized(scores, groups=None, styles=None, details=False):
    if details:
        return inference.neutralize(scores, groups, styles, True)
    return {"residuals": inference.neutralize(scores, groups, styles)}


_tool(
    "factor_experiment",
    "Overlapping sleeves, cap and costs. Time-major groups, exposures and beta panels.",
    prices=MARKET,
    scores=SCORES,
    groups=MATRIX,
    styles=_array(_array(_array(NUM, 16), 32)),
    betas=MARKET,
    options=OPTIONS,
)(alpha.factor_experiment)

ESTIMATOR = _enum("fixed", "oas", "ew")
METHOD = _enum(
    "equal",
    "inverse_volatility",
    "min_variance",
    "risk_parity",
    "hrp",
    "pca",
    "cost_aware",
    "black_litterman",
    "hrp_tree",
    "bl_cost_aware",
)
PENALTIES = _obj(
    {
        k: {"anyOf": [NUM, _array(NUM, 20)]}
        for k in ("buy_cost_bps", "sell_cost_bps", "impact_bps")
    }
)
VIEWS = _obj({"prior": VECTOR, "p": MATRIX, "q": VECTOR, "omega": MATRIX, "tau": NUM})
_tool(
    "estimate_covariance",
    "Time by asset decimal returns. Sample diagonal, OAS or EW, with spectral diagnostics.",
    returns=MARKET,
    estimator=ESTIMATOR,
)(estimate_covariance)
_tool(
    "allocation_report",
    "Estimate from training prices only. Return weights, risk and solver diagnostics.",
    prices=MARKET,
    method=METHOD,
    estimator=ESTIMATOR,
    current=VECTOR,
    expected=VECTOR,
    views=VIEWS,
    optimizer_costs=PENALTIES,
)(allocation_report)
_tool(
    "compare_allocations",
    "Rolling common dates and costs for allocation methods. Long only. Compare realized net returns and risk errors.",
    prices=MARKET,
    methods=_array(METHOD, 10),
    estimator=ESTIMATOR,
    options=_obj(
        {
            key: value
            for key, value in OPTIONS["properties"].items()
            if key not in ("long_only", "gross_limit")
        }
    ),
    views=VIEWS,
    optimizer_costs=PENALTIES,
)(compare_allocations)
_tool(
    "arima_test",
    "Train once. Compare forecast error and interval coverage at a common horizon.",
    values=SERIES,
    train=INT,
    details=BOOL,
)(autoreg.arima_test)
_tool(
    "ou_sensitivity",
    "Half-life uncertainty and stability by training window.",
    values=SERIES,
    windows=_array(INT, 24),
)(autoreg.ou_sensitivity)
_tool(
    "engle_granger",
    "Log-price residual test with simulated independent Gaussian walks. Use formation data only.",
    y=PRICE,
    x=PRICE,
)(pairs.engle_granger)
_tool(
    "pairs_lab",
    "Compare equal-dollar, fixed, rolling and Kalman hedge ratios after a fixed formation period.",
    y=PRICE,
    x=PRICE,
    options=OPTIONS,
    z_scale=_enum("empirical", "model"),
)(pairs.pairs_lab)
_tool(
    "post_only_quote",
    "Check tick, crossing and inventory including pending orders.",
    bid=MAYBE_NUM,
    ask=MAYBE_NUM,
    position=INT,
    inventory_limit=INT,
    quantity=INT,
)(making.post_only_quote)
_tool(
    "quote_calibration",
    "Poisson fill intensity by quote distance, including exposure with no fills.",
    observations=_array(
        _obj(
            {"distance": NUM, "exposure": NUM, "fills": INT}, ["distance", "exposure", "fills"]
        ),
        4096,
    ),
)(making.quote_calibration)
_tool(
    "execution_schedule",
    "Signed lots with temporary impact, inventory risk, volume caps and explicit remainder.",
    quantity=INT,
    periods=INT,
    caps=_array(INT, 128),
    volumes=_array(INT, 128),
)(slicing.execution_schedule)

_OPTION_KIND = _enum("call", "put")
_tool(
    "iv_diagnostics",
    "Bracketed Newton and bisection. Return price residual, bracket, vega and termination.",
    kind=_OPTION_KIND,
)(pricing.iv_diagnostics)
_tool(
    "greek_check", "Compare analytic Greeks with Richardson extrapolation.", kind=_OPTION_KIND
)(options.greek_check)
_tool(
    "crr_price",
    "European or American binomial tree and comparison with the European formula.",
    kind=_OPTION_KIND,
    american=BOOL,
)(options.crr_price)
_tool(
    "asian_option",
    "Arithmetic Asian price with antithetic pairs and a geometric control fit on a pilot.",
    kind=_OPTION_KIND,
)(options.asian_option)


_tool(
    "learning_test",
    "Expanding supervised ridge, trained on published nonoverlapping labels only. Times must be integers.",
    features=MARKET,
    labels=GAPPED,
    times=_array(INT),
    label_start=_array(INT),
    label_end=_array(INT),
    label_available_at=_array(MAYBE_INT),
    train=INT,
    test=INT,
)(learning.learning_test)


_tool(
    "probability_validation",
    "Frozen calibration bins, delayed label availability and cost-aware Kelly policy checks.",
    probabilities=SERIES,
    outcomes=_array(MAYBE_INT),
    train=INT,
    calibrate=INT,
    available_at=_array(MAYBE_INT),
    as_of=INT,
    regimes=_array(TEXT),
    reservation=_enum("scale", "reject"),
)(probability.probability_validation)


_tool(
    "test_budget",
    "Check Monte Carlo resolution before screening a family of pairs.",
    assets=INT,
)(multiple.test_budget)
_tool(
    "cusum",
    "Two-sided first alarm on standardized observations. No policy change.",
    values=SERIES,
)(change.cusum)
_tool(
    "pair_alarm",
    "Freeze hedge and innovation scale in formation, then monitor residuals.",
    x=PRICE,
    y=PRICE,
    formation=INT,
    prewhiten=BOOL,
)(change.pair_alarm)
_tool(
    "sum_sharpe",
    "Arithmetic sum Sharpe on per-period excess returns, including serial covariance.",
    excess=SERIES,
    periods=INT,
)(forecast.sum_sharpe)
_tool(
    "cvar_check", "Compare fixed portfolio tail mean with the CVaR objective.", changes=SERIES
)(cvar_check)
_tool(
    "implementation_shortfall",
    "Signed parent quantity. Reconcile delay, execution, missed shares and explicit cash costs.",
    quantity=INT,
    fills=_array(
        _obj({"quantity": INT, "price": NUM, "fee": NUM}, ["quantity", "price"]), 4096
    ),
)(shortfall.implementation_shortfall)
_tool(
    "cumulative_impact",
    "Compare independent and cumulative square-root impact within one same-side liquidity bucket.",
    slices=_array(NUM, 4096),
)(shortfall.cumulative_impact)
_tool(
    "inventory_policy",
    "Finite horizon immediate inventory decisions. Up to 4096 time-state cells.",
    horizon=INT,
    terminal=_array(NUM, 128),
)(decision.inventory_policy)
_tool(
    "book_forecast",
    "Train on a book prefix, compare frozen next mid changes after delay and explicit costs.",
    quotes=_array(
        _obj(
            {"bid": NUM, "ask": NUM, "bid_size": INT, "ask_size": INT},
            ["bid", "ask", "bid_size", "ask_size"],
        ),
        512,
    ),
    train=INT,
    prior=_enum("global", "zero"),
)(making.book_forecast)
_tool(
    "competing_events",
    "First fills, cancellation acknowledgements, moves and right censoring. Include losing quotes.",
    observations=_array(
        _obj(
            {
                "step": INT,
                "event": _enum("fill", "cancel_ack", "move", "censored"),
                "markout": NUM,
            },
            ["step", "event"],
        ),
        4096,
    ),
    horizon=INT,
)(making.competing_events)
_tool(
    "option_chain_checks",
    "European calls for one expiry. Check slope, convexity and optional parity.",
    quotes=_array(_obj({"strike": NUM, "call": NUM, "put": NUM}, ["strike", "call"]), 256),
)(options.option_chain_checks)
_LOSS_ROW = _obj(
    {
        "asset": TEXT,
        "decision": INT,
        "target_end": INT,
        "horizon": INT,
        "available_at": MAYBE_INT,
        "actual": MAYBE_NUM,
        "prediction": MAYBE_NUM,
        "reference": MAYBE_NUM,
        "fold": INT,
        "fit_id": TEXT,
        "candidate_id": TEXT,
        "cost": NUM,
        "position": NUM,
        "net_return": NUM,
        "weight": NUM,
        "status": _enum("ok", "warmup", "missing", "pending", "ineligible"),
    },
    [
        "asset",
        "decision",
        "target_end",
        "horizon",
        "available_at",
        "actual",
        "prediction",
        "reference",
    ],
)
_tool(
    "loss_table",
    "Compare same-target forecast losses by decision date with paired HAC and explicit pending dates.",
    rows=_array(_LOSS_ROW, 256),
    as_of=INT,
    metric=_enum("squared", "absolute", "qlike", "brier", "log"),
)(forecast.loss_table)

GROUPS = {
    "research": "diagnostics snapshot signals backtest compare walk_forward experiment stress bootstrap performance adjust_pvalues probabilistic_sharpe deflated_sharpe sharpe_inference pbo audit null_search as_of hac_mean learning_test test_budget sum_sharpe loss_table".split(),
    "portfolio": "allocation portfolio_replay position_size alpha_replay factor_report neutralize factor_experiment estimate_covariance allocation_report compare_allocations cvar_check".split(),
    "series": "volatility_test arima_forecast ou_fit ou_path technicals range_volatility atr_trailing volume_filter arima_test ou_sensitivity engle_granger pairs_lab cusum pair_alarm".split(),
    "execution": "book fair_value quote_plan micro_price book_replay passive_replay hedge_order sweep maker_quote target_order schedule trade_cost order_ledger post_only_quote quote_calibration execution_schedule implementation_shortfall cumulative_impact book_forecast competing_events".split(),
    "probability": "kelly bayes beta_predictive game_edge optimal_stopping bayesian_stopping calibration probability_validation inventory_policy".split(),
    "pricing": "black_scholes implied_vol monte_carlo put_call_parity delta_hedge bond_metrics vasicek_discount iv_diagnostics greek_check crr_price asian_option option_chain_checks".split(),
}


def descriptors(group=None):
    if group is not None and group not in GROUPS:
        raise ValueError("unknown group")
    return [
        {
            "name": name,
            "description": desc,
            "inputSchema": schema,
            "annotations": {
                "readOnlyHint": True,
                "destructiveHint": False,
                "idempotentHint": True,
                "openWorldHint": False,
            },
        }
        for name, (_, desc, schema) in _REGISTRY.items()
        if group is None or name == "catalog" or name in GROUPS[group]
    ]


def _validate(value, schema, path):
    # Exactly the small JSON Schema subset used above. CSV references have
    # already been resolved by the caller and must now validate as arrays.
    if "anyOf" in schema:
        choices = schema["anyOf"]
        schema = (
            choices[1]
            if choices[1]["type"] == "array" and isinstance(value, list)
            else choices[0]
        )
    kind = schema["type"]
    if isinstance(kind, list):
        if value is None and "null" in kind:
            return
        kind = kind[0]
    if kind == "object" and isinstance(value, dict):
        for key in schema["required"]:
            if key not in value:
                raise ValueError(path + " needs " + key)
        for key, item in value.items():
            field = schema["properties"].get(key, schema["additionalProperties"])
            if not field:
                raise ValueError("unknown argument " + path + "." + key)
            _validate(item, field, path + "." + key)
        return
    if kind == "array" and isinstance(value, list) and len(value) <= schema["maxItems"]:
        for i, item in enumerate(value):
            _validate(item, schema["items"], "%s[%d]" % (path, i))
        return
    if (
        kind == "string"
        and isinstance(value, str)
        and (
            value in schema["enum"]
            if "enum" in schema
            else schema["minLength"] <= len(value) <= schema["maxLength"]
        )
    ):
        return
    if kind == "boolean" and type(value) is bool:
        return
    if kind == "integer" and type(value) is int:
        return
    if kind == "number" and type(value) in (int, float) and math.isfinite(value):
        return
    raise ValueError("invalid " + kind + " at " + path)


def _resolve_columns(name, arguments, columns):
    """Materialize the actual vector or time-major matrix for evaluation and hashing."""
    schema = _REGISTRY[name][2]
    args = dict(arguments)
    cols = columns or {}
    for field, definition in schema["properties"].items():
        ref = args.get(field)
        if "anyOf" not in definition or not isinstance(ref, str):
            continue
        keys = ref[1:].split(",")
        if (
            not ref.startswith("@")
            or len(set(keys)) != len(keys)
            or any(k not in cols for k in keys)
        ):
            raise ValueError("use @column from catalog or inline arrays")
        if (
            definition["anyOf"][0]["type"] == "array"
            and definition["anyOf"][0]["items"]["type"] == "array"
        ):
            if len({len(cols[k]) for k in keys}) != 1:
                raise ValueError("column lengths do not match")
            args[field] = [list(row) for row in zip(*(cols[k] for k in keys))]
        elif len(keys) == 1:
            args[field] = cols[keys[0]]
        else:
            raise ValueError("single column expected")
    return args


def call(name, arguments, columns=None):
    """Execute a registered calculation with no dynamic imports, code or file access."""
    if not isinstance(name, str) or name not in _REGISTRY or not isinstance(arguments, dict):
        raise ValueError("unknown tool or invalid arguments")
    fn, _, schema = _REGISTRY[name]
    cols = columns or {}
    args = _resolve_columns(name, arguments, cols)
    prices = args.get("prices")
    _validate(args, schema, name)
    n = len(prices or [])
    if name in ("allocation", "portfolio_replay") and sum(map(len, prices)) > 200000:
        raise ValueError("limit 200000 matrix entries")
    if name in ("compare", "walk_forward", "experiment"):
        folds = 1
        if name != "compare":
            if min(args["train"], args["test"]) < 1 or args.get("gap", 0) < 0:
                raise ValueError("invalid fold sizes")
            folds = (n - 1 - args["train"] - args.get("gap", 0)) // args["test"]
        if folds > 32 or n * folds * len(_choices(args.get("candidates"))) > 1000000:
            raise ValueError("limit 32 folds and 1M price x fold x candidate evaluations")
    if name == "arima_test" and args.get("details") and len(args["values"]) > 512:
        raise ValueError("detailed arima_test is limited to 512 rows")
    if name == "inventory_policy" and args["horizon"] * 2 * (1 + args.get("limit", 1)) > 4096:
        raise ValueError("limit 4096 time-state cells")
    if name == "bootstrap" and len(args["changes"]) * args.get("samples", 200) > 10000000:
        raise ValueError("limit 10M resampled observations")
    result = fn(**args)
    if name == "catalog":
        result["columns"] = {k: len(v) for k, v in cols.items()}
    if isinstance(result, list):
        return {"slices": result}
    if not isinstance(result, dict):
        return {"vol": result}
    return result
