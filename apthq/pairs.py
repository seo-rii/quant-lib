"""Two-leg log-price models. Trading paths only use a filter, never the smoother.

Online preparation sources, concepts only:
https://www.statsmodels.org/stable/generated/statsmodels.tsa.stattools.coint.html
https://www.econ.queensu.ca/research/working-papers/1227
https://portfoliooptimizationbook.com/book/15.6-kalman-pairs-trading.html
"""

import math
import random
from operator import mul
from statistics import fmean

from .backtest import replay
from .metrics import _numbers


def _pair_logs(y, x, formation):
    if (
        len(y) != len(x)
        or len(y) > 50000
        or type(formation) is not int
        or not 16 <= formation <= len(y)
    ):
        raise ValueError("need aligned prices with 16 <= formation <= length <= 50000")
    y, x = _numbers(y), _numbers(x)
    if min(y) <= 0 or min(x) <= 0:
        raise ValueError("positive pair prices required")
    return [math.log(v) for v in y], [math.log(v) for v in x]


def _pair_ols(y, x):
    """Log inputs, with intercept. The scale is the residual standard error."""
    xm, ym = fmean(x), fmean(y)
    xx = math.fsum((v - xm) ** 2 for v in x)
    if xx <= len(x) * 1e-24:
        raise ValueError("insufficient variation in log X")
    beta = math.fsum((a - ym) * (b - xm) for a, b in zip(y, x)) / xx
    e = [(a - ym) - beta * (b - xm) for a, b in zip(y, x)]
    sigma = math.sqrt(math.fsum(v * v for v in e) / (len(x) - 2))
    if sigma <= 1e-12:
        raise ValueError("degenerate residuals in log-price regression")
    return {"intercept": ym - beta * xm, "beta": beta, "residual_sd": sigma}, e


def _pair_adf(e, dx, lags):
    """t-statistic of the lagged level with `lags` lagged changes as extra regressors."""
    stop = len(dx)
    cols = [e[lags:stop]] + [dx[lags - i : stop - i] for i in range(1, lags + 1)]
    y = dx[lags:]
    k = lags + 1
    dof = len(y) - k
    if dof < 1:
        raise ValueError("too few residuals for the requested lags")
    # Solve the normal equations for the coefficients and the first inverse column.
    a = [[0.0] * (k + 2) for _ in range(k)]
    for i in range(k):
        for j in range(i, k):
            a[i][j] = a[j][i] = math.fsum(map(mul, cols[i], cols[j]))
        a[i][k] = math.fsum(map(mul, cols[i], y))
    a[0][k + 1] = 1.0
    moment = [row[k] for row in a]
    # In the remaining Gram block the diagonal entries are squared residual
    # column norms. Eliminate the largest first so dependent lags do not amplify
    # roundoff. Keeping the original indices preserves the coefficient order.
    tolerance = k * math.ulp(max(a[i][i] for i in range(k)))
    remaining = list(range(k))
    while remaining:
        col = max(remaining, key=lambda i: a[i][i])
        if a[col][col] <= tolerance:
            raise ValueError("degenerate lagged residuals")
        remaining.remove(col)
        for i in range(k):
            if i != col and a[i][col]:
                f = a[i][col] / a[col][col]
                a[i] = [x - f * y for x, y in zip(a[i], a[col])]
    beta = [a[i][k] / a[i][i] for i in range(k)]
    spread = a[0][k + 1] / a[0][0]
    total = math.fsum(map(mul, y, y))
    ss = total - math.fsum(b * m for b, m in zip(beta, moment))
    if ss <= 1e-9 * total:
        # The shortcut cancels badly on a near-perfect fit. Use explicit residuals.
        fit = [math.fsum(b * c[t] for b, c in zip(beta, cols)) for t in range(len(y))]
        ss = math.fsum((v - f) ** 2 for v, f in zip(y, fit))
    if ss <= 0 or spread <= 0:
        raise ValueError("no variation left in residual changes")
    return beta[0] / math.sqrt(ss / dof * spread)


def _pair_df(e, lags=0):
    # No constant after the first-stage intercept regression.
    dx = [b - a for a, b in zip(e, e[1:])]
    if lags:
        return _pair_adf(e, dx, lags)
    xx = math.fsum(v * v for v in e[:-1])
    if not xx:
        raise ValueError("degenerate lagged residuals")
    gamma = math.fsum(a * b for a, b in zip(e, dx)) / xx
    ss = math.fsum((b - gamma * a) ** 2 for a, b in zip(e, dx))
    if not ss:
        raise ValueError("no variation left in residual changes")
    return gamma * math.sqrt(xx * (len(dx) - 1) / ss)


def engle_granger(y, x, simulations=199, seed=42, lags=0):
    """Two-stage residual test with a simulated no-cointegration reference.

    Fit an intercept and log-X slope to log Y. Refit BOTH regressions on
    each independent pair of driftless Gaussian random walks of the same length.
    lags adds that many lagged residual changes, for serially correlated increments.
    """
    n = len(y)
    if (
        type(simulations) is not int
        or not 19 <= simulations <= 1999
        or n * simulations > 2000000
        or type(seed) is not int
    ):
        raise ValueError("integer seed, 19..1999 simulations, length × simulations <= 2M")
    if type(lags) is not int or not 0 <= lags <= min(12, (n - 4) // 2):
        raise ValueError("lags must be an integer from 0 to min(12, (length - 4) // 2)")
    ly, lx = _pair_logs(y, x, n)
    model, e = _pair_ols(ly, lx)
    stat = _pair_df(e, lags)
    rng = random.Random(seed)

    def walk():
        sample = [0.0]
        for _ in range(n - 1):
            sample.append(sample[-1] + rng.gauss(0, 1))
        return sample

    null = sorted(_pair_df(_pair_ols(walk(), walk())[1], lags) for _ in range(simulations))
    count = sum(v <= stat for v in null)
    return {
        **model,
        "n": n,
        "statistic": stat,
        "pvalue": (count + 1) / (simulations + 1),
        "critical_05": null[(simulations + 1) // 20 - 1],
        "simulations": simulations,
        "seed": seed,
        "adf_lags": lags,
        "null": "independent driftless Gaussian log random walks",
    }


def pair_weights(beta, side=1.0, mode="log", price_y=None, price_x=None, gross=1.0):
    """Convert a spread direction to gross-normalized Y, X currency weights."""
    _numbers([beta, side, gross])
    if gross < 0 or side not in (-1, 0, 1):
        raise ValueError("expected nonnegative gross and side -1, 0 or 1")
    ratio = beta
    if mode == "levels":
        if min(_numbers([price_y, price_x])) <= 0:
            raise ValueError("positive prices required to convert share quantities")
        ratio = beta * (price_x / price_y)
    elif mode == "equal_dollars":
        ratio = 1.0
    elif mode not in ("log", "returns"):
        raise ValueError("mode must be log, returns, levels or equal_dollars")
    _numbers([ratio])
    norm = 1 + abs(ratio)
    return _numbers([side * gross / norm, -side * (ratio / norm) * gross])


def _pair_filter(
    ly,
    lx,
    formation,
    process_variance,
    observation_variance,
    keep_covariance=False,
    z_scale="empirical",
    first=None,
):
    """Two random-walk coefficients in standardized formation log-X coordinates."""
    q, r = _numbers([process_variance, observation_variance])
    if q < 0 or r <= 0:
        raise ValueError(
            "nonnegative state variance and positive observation variance required"
        )
    if z_scale not in ("empirical", "model"):
        raise ValueError("z_scale must be empirical or model")
    level = None
    if z_scale == "empirical" and first is None:
        # The model variance depends on q and r, which are rarely the true noise
        # levels. Start from the formation innovations and track their mean square.
        fitted = _pair_filter(ly, lx, formation, q, r, False, "model", 0)[0]
        level = math.fsum(v["spread"] ** 2 for v in fitted) / (formation - 2)
        if not level > 0:
            raise ValueError("constant formation innovations, use z_scale model")
    initial, _ = _pair_ols(ly[:formation], lx[:formation])
    center = fmean(lx[:formation])
    scale = math.sqrt(fmean((v - center) ** 2 for v in lx[:formation]))
    # Under known observation variance, OLS covariance is r/n times identity
    # because the two columns in this coordinate system are orthogonal.
    a = fmean(ly[:formation])
    b = initial["beta"] * scale
    p00, p01, p11 = r / formation, 0.0, r / formation
    rows = []
    states = []
    for t in range(*((formation, len(ly)) if first is None else (first, formation))):
        u = (lx[t] - center) / scale
        innovation = ly[t] - a - b * u
        p00 += q
        p11 += q
        v0, v1 = p00 + p01 * u, p01 + p11 * u
        s = v0 + u * v1 + r
        if not math.isfinite(s) or s <= 0:
            raise ValueError("ill-conditioned innovation variance, rescale inputs")
        k0, k1 = v0 / s, v1 / s
        row = {
            "beta": b / scale,
            "intercept": a - b / scale * center,
            "spread": innovation,
            "z": innovation / math.sqrt(s if level is None else level),
            "innovation_variance": s,
        }
        if level is not None:
            # Only innovations before t enter the scale used at t.
            row["innovation_scale"] = math.sqrt(level)
            level += (innovation * innovation - level) / formation
        a += k0 * innovation
        b += k1 * innovation
        # Joseph covariance update (I-KH)P(I-KH)' + KRK'.
        j00, j01, j10, j11 = 1 - k0, -k0 * u, -k1, 1 - k1 * u
        m00, m01 = j00 * p00 + j01 * p01, j00 * p01 + j01 * p11
        m10, m11 = j10 * p00 + j11 * p01, j10 * p01 + j11 * p11
        p00 = m00 * j00 + m01 * j01 + r * k0 * k0
        p01 = m00 * j10 + m01 * j11 + r * k0 * k1
        p11 = m10 * j10 + m11 * j11 + r * k1 * k1
        row.update(filtered_beta=b / scale, filtered_intercept=a - b / scale * center)
        _numbers(row.values())
        rows.append(row)
        if keep_covariance:
            states.append((a, b, p00, p01, p11))
    return rows, states, center, scale


def kalman_filter(
    y, x, formation=60, process_variance=1e-5, observation_variance=1e-4, z_scale="empirical"
):
    """One row per index t >= formation. Unprefixed beta is known before t.

    z divides the innovation by the root mean square of earlier innovations, started
    on the formation rows. z_scale="model" divides by the model standard deviation.
    """
    ly, lx = _pair_logs(y, x, formation)
    return _pair_filter(
        ly, lx, formation, process_variance, observation_variance, False, z_scale
    )[0]


def kalman_smoother(y, x, formation=60, process_variance=1e-5, observation_variance=1e-4):
    """Offline RTS means. These estimates condition on future data, never trade them."""
    ly, lx = _pair_logs(y, x, formation)
    q = process_variance
    _, states, center, scale = _pair_filter(
        ly, lx, formation, q, observation_variance, True, "model"
    )
    if not states:
        return []
    sa, sb = states[-1][:2]
    result = []
    for a, b, p00, p01, p11 in reversed(states):
        if result:
            # The transition matrix is I, so J=P(P+qI)^-1=I-q(P+qI)^-1.
            det = (p00 + q) * (p11 + q) - p01 * p01
            if det <= 0 or not math.isfinite(det):
                raise ValueError("ill-conditioned smoothing covariance")
            da, db = sa - a, sb - b
            sa = a + da - q * ((p11 + q) * da - p01 * db) / det
            sb = b + db - q * ((p00 + q) * db - p01 * da) / det
        intercept, beta = _numbers([sa - sb / scale * center, sb / scale])
        result.append({"smoothed_intercept": intercept, "smoothed_beta": beta})
    return list(reversed(result))


def pair_path(
    y,
    x,
    formation=60,
    window=40,
    entry=2.0,
    exit=0.5,
    method="fixed",
    process_variance=1e-5,
    observation_variance=1e-4,
    z_scale="empirical",
):
    """Causal log-spread paths and exposure targets. The formation prefix is flat."""
    ly, lx = _pair_logs(y, x, formation)
    n = len(ly)
    entry, exit = _numbers([entry, exit])
    if not 0 <= exit < entry or (
        method == "rolling" and (type(window) is not int or not 8 <= window <= formation)
    ):
        raise ValueError("need 0 <= exit < entry and 8 <= window <= formation")
    if method not in ("ratio", "fixed", "rolling", "kalman"):
        raise ValueError("method must be ratio, fixed, rolling or kalman")
    if method == "rolling" and (n - formation) * window > 2000000:
        raise ValueError("limit trading rows × rolling window to 2M")
    if method == "kalman":
        rows = _pair_filter(
            ly, lx, formation, process_variance, observation_variance, False, z_scale
        )[0]
    else:
        if method == "ratio":
            spreads = [a - b for a, b in zip(ly[:formation], lx[:formation])]
            intercept = fmean(spreads)
            sigma = math.sqrt(
                math.fsum((v - intercept) ** 2 for v in spreads) / (formation - 1)
            )
            if sigma <= 1e-12:
                raise ValueError("constant formation log ratio")
            model = {"beta": 1.0, "intercept": intercept, "residual_sd": sigma}
        elif method == "fixed":
            model, _ = _pair_ols(ly[:formation], lx[:formation])
        rows = []
        for t in range(formation, n):
            if method == "rolling":
                model, _ = _pair_ols(ly[t - window : t], lx[t - window : t])
            spread = ly[t] - model["intercept"] - model["beta"] * lx[t]
            rows.append(
                {
                    "beta": model["beta"],
                    "intercept": model["intercept"],
                    "spread": spread,
                    "z": spread / model["residual_sd"],
                }
            )
    targets = [[0.0, 0.0] for _ in range(formation)]
    side = 0
    for row in rows:
        z = row["z"]
        if side == 0:
            if abs(z) >= entry:
                side = -1 if z > 0 else 1
        elif side * z >= -exit:
            side = 0
        targets.append(pair_weights(row["beta"], side))
    return {"method": method, "formation": formation, "rows": rows, "targets": targets}


def pairs_lab(
    y,
    x,
    formation=60,
    window=40,
    entry=2.0,
    exit=0.5,
    process_variance=1e-5,
    observation_variance=1e-4,
    simulations=199,
    seed=42,
    options=None,
    z_scale="empirical",
):
    """Holdout replay of a ratio baseline and three hedge models on the same costs."""
    _pair_logs(y, x, formation)
    if options is not None and not isinstance(options, dict):
        raise ValueError("options must be a replay settings object")
    settings = {"lag": 1, "fee_bps": 1.0, "slippage_bps": 1.0, **(options or {})}
    lag = settings["lag"]
    if type(lag) is not int or lag < 1 or len(y) - formation <= lag + 1:
        raise ValueError("need lag >= 1 and at least lag+2 trading prices")
    diagnostic = engle_granger(y[:formation], x[:formation], simulations, seed)
    prices = list(zip(y[formation:], x[formation:]))
    report = {}
    for method in ("ratio", "fixed", "rolling", "kalman"):
        path = pair_path(
            y,
            x,
            formation,
            window,
            entry,
            exit,
            method,
            process_variance,
            observation_variance,
            z_scale,
        )
        result = replay(prices, path["targets"][formation:], **settings)
        rows = path["rows"]
        betas = [v["beta"] for v in rows]
        report[method] = {
            "stats": result["stats"],
            "mean_beta": fmean(betas),
            "first_beta": betas[0],
            "last_beta": betas[-1],
            "max_abs_z": max(abs(v["z"]) for v in rows),
            "max_abs_net": max(abs(a + b) for a, b in result["weights"]),
        }
    return {
        "formation": formation,
        "trading_prices": len(prices),
        "engle_granger": diagnostic,
        "options": settings,
        "methods": report,
    }


def synthetic_pair(kind="cointegrated", n=360, seed=42):
    """Labeled educational scenarios. A break shifts the relation halfway through."""
    if (
        kind not in ("independent", "cointegrated", "weak_break", "break")
        or type(n) is not int
        or not 16 <= n <= 50000
        or type(seed) is not int
    ):
        raise ValueError(
            "choose independent, cointegrated, weak_break or break, 16..50000 prices and integer seed"
        )
    rng = random.Random(seed)
    x, y = [], []
    u = v = e = 0.0
    for t in range(n):
        u += rng.gauss(0, 0.012)
        shock = rng.gauss(0, 0.008)
        if kind == "independent":
            v += shock
        else:
            e = 0.55 * e + shock
            v = 1.35 * u + e
            if t >= n // 2:
                broken = 0.18 + 0.65 * u + e
                if kind == "break":
                    v = broken
                elif kind == "weak_break":
                    v += 0.25 * (broken - v)
        x.append(100 * math.exp(u))
        y.append(80 * math.exp(v))
    return {"y": y, "x": x}
