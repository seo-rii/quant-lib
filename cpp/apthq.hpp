#ifndef APTHQ_HPP_INCLUDED
#define APTHQ_HPP_INCLUDED

// Original implementation created with Codex. Access via the local
// checkout of https://github.com/seo-rii/quant-lib (cpp/apthq.hpp).
// Concept sources were consulted online in preparation and are linked below.
// Keep applicable credits and add actual source/access details for your code.

#include <algorithm>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <deque>
#include <limits>
#include <numeric>
#include <optional>
#include <stdexcept>
#include <utility>
#include <vector>

namespace apthq {
using Real = long double;
using Units = std::int64_t;

namespace detail {
inline void require(bool ok, const char* why) {
    if (!ok) throw std::invalid_argument(why);
}

inline Real finite(Real x) {
    require(std::isfinite(x), "expected finite number");
    return x;
}

inline Real positive(Real x) {
    require(finite(x) > 0, "expected positive value");
    return x;
}

inline std::size_t period(int n, int minimum = 1) {
    require(n >= minimum, "period too short");
    return static_cast<std::size_t>(n);
}

inline int sign(Real x) { return (x > 0) - (x < 0); }

// Parallel Welford moments. Merging two nonempty summaries avoids subtracting
// stale outliers from a nearly flat series when a window moves.
struct Stats {
    std::size_t n = 0;
    Real mean = 0, m2 = 0, low = 0, high = 0;

    void add(Real x) {
        low = n ? std::min(low, x) : x;
        high = n ? std::max(high, x) : x;
        const Real delta = x - mean;
        mean += delta / ++n;
        m2 += delta * (x - mean);
    }

    Stats merge(const Stats& other) const {
        if (!n) return other;
        if (!other.n) return *this;
        const Real delta = other.mean - mean;
        const Real w = static_cast<Real>(other.n) / (n + other.n);
        return {n + other.n, mean + delta * w,
                m2 + other.m2 + delta * delta * n * w,
                std::min(low, other.low), std::max(high, other.high)};
    }

    Real sd(bool sample) const {
        const std::size_t correction = sample ? 1 : 0;
        return n > correction ? std::sqrt(std::max(0.0L, m2) / (n - correction)) : 0;
    }
};
}  // namespace detail

// Two aggregate stacks implement a FIFO with amortized O(1) updates.
// Query BEFORE push for a strictly trailing band, AFTER push to include x.
class Window {
    struct Node { Real x; detail::Stats stats; };
    std::size_t width_;
    std::vector<Node> incoming_, outgoing_;

    static detail::Stats top(const std::vector<Node>& s) {
        return s.empty() ? detail::Stats{} : s.back().stats;
    }

    static void append(std::vector<Node>& s, Real x) {
        auto stats = top(s);
        stats.add(x);
        s.push_back({x, stats});
    }

    detail::Stats summary() const {
        detail::require(size() > 0, "empty window");
        return top(outgoing_).merge(top(incoming_));
    }

public:
    explicit Window(int width) : width_(detail::period(width)) {}
    std::size_t size() const { return incoming_.size() + outgoing_.size(); }
    bool ready() const { return size() == width_; }

    void push(Real x) {
        detail::finite(x);
        if (ready()) {
            if (outgoing_.empty()) {
                while (!incoming_.empty()) {
                    append(outgoing_, incoming_.back().x);
                    incoming_.pop_back();
                }
            }
            outgoing_.pop_back();
        }
        append(incoming_, x);
    }

    Real mean() const { return summary().mean; }
    Real low() const { return summary().low; }
    Real high() const { return summary().high; }
    Real sd(bool sample = false) const { return summary().sd(sample); }
    Real z(Real x) const {
        const auto a = summary();
        const Real sigma = a.sd(false);
        detail::finite(x);
        return sigma > 0 ? (x - a.mean) / sigma : 0;
    }
};

class Ema {
    Real alpha_, value_ = 0;
    bool started_ = false;
public:
    explicit Ema(int span) : alpha_(2 / (detail::period(span) + 1.0L)) {}
    Real push(Real x) {
        detail::finite(x);
        value_ = started_ ? value_ + alpha_ * (x - value_) : x;
        started_ = true;
        return value_;
    }
};

// Python EMA convention: arithmetic mean over the first span values, empty before.
class SeededEma {
    std::size_t span_, count_ = 0;
    Real alpha_, value_ = 0;
public:
    explicit SeededEma(int span) : span_(detail::period(span)), alpha_(2 / (span_ + 1.0L)) {}
    std::optional<Real> push(Real x) {
        detail::finite(x);
        ++count_;
        const Real weight = count_ <= span_ ? 1 / static_cast<Real>(count_) : alpha_;
        value_ = weight == 1 ? x : value_ + weight * (x - value_);
        if (count_ < span_) return std::nullopt;
        return detail::finite(value_);
    }
};

// https://ibkrcampus.com/campus/glossary-terms/volume-weighted-average-price-vwap/
class Vwap {
    Real volume_ = 0, average_ = 0;
public:
    std::optional<Real> push(Real price, Real volume) {
        detail::positive(price);
        detail::require(detail::finite(volume) >= 0, "negative volume");
        if (volume > 0) {
            volume_ = detail::finite(volume_ + volume);
            average_ += (price - average_) * (volume / volume_);
        }
        if (!volume_) return std::nullopt;
        return average_;
    }
    Real volume() const { return volume_; }
};

// Sign of price change over a fixed horizon. Adapted from the momentum idea:
// https://www.aqr.com/insights/datasets/time-series-momentum-original-paper-data
// threshold is a decimal dead band on the simple return, as in Python momentum().
class Momentum {
    std::size_t lag_;
    Real threshold_;
    std::deque<Real> prices_;
public:
    explicit Momentum(int lag, Real threshold = 0)
        : lag_(detail::period(lag)), threshold_(detail::finite(threshold)) {
        detail::require(threshold >= 0, "negative threshold");
    }
    int push(Real price) {
        detail::positive(price);
        int side = 0;
        if (prices_.size() == lag_) {
            const Real old = prices_.front(), move = price - old;
            if (std::abs(move) > threshold_ * old) side = detail::sign(move);
            prices_.pop_front();
        }
        prices_.push_back(price);
        return side;
    }
};

// Suppress small EMA differences inside a symmetric band around the slow EMA.
class Trend {
    Ema fast_, slow_;
    std::size_t warmup_;
    Real band_;
public:
    Trend(int fast, int slow, Real band_bps = 0)
        : fast_(fast), slow_(slow), warmup_(detail::period(slow)),
          band_(detail::finite(band_bps) / 10000) {
        detail::require(fast < slow && band_bps >= 0, "invalid trend parameters");
    }
    int push(Real price) {
        detail::positive(price);
        const Real f = fast_.push(price), s = slow_.push(price);
        if (warmup_) --warmup_;
        if (warmup_ || std::abs(f - s) <= s * band_) return 0;
        return detail::sign(f - s);
    }
};

// Prior-close channel. Persist until a strict opposite breakout.
// https://chartschool.stockcharts.com/table-of-contents/technical-indicators-and-overlays/technical-overlays/price-channels
class Breakout {
    Window prior_;
    int side_ = 0;
public:
    explicit Breakout(int width) : prior_(width) {}
    int push(Real price) {
        detail::positive(price);
        if (prior_.ready()) {
            if (price > prior_.high()) side_ = 1;
            else if (price < prior_.low()) side_ = -1;
        }
        prior_.push(price);
        return side_;
    }
};

// Fade deviations from prior observations. May also be applied to a spread.
// Band idea: https://chartschool.stockcharts.com/table-of-contents/technical-indicators-and-overlays/technical-overlays/bollinger-bands
// include_current scores x against a window that already holds it, as in
// Python reversion(). The default scores x against the window before it.
class Reversion {
    Window prior_;
    Real entry_, exit_;
    bool current_;
    int side_ = 0;
public:
    Reversion(int width, Real entry = 2, Real exit = 0.5L, bool include_current = false)
        : prior_(width), entry_(detail::positive(entry)), exit_(detail::finite(exit)),
          current_(include_current) {
        detail::require(width >= 2 && exit >= 0 && exit < entry, "invalid reversion parameters");
    }
    int push(Real x) {
        detail::finite(x);
        if (current_) prior_.push(x);
        if (prior_.ready()) {
            const Real z = prior_.z(x);
            if (z >= entry_) side_ = -1;
            else if (z <= -entry_) side_ = 1;
            else if (side_ * z >= -exit_) side_ = 0;
        }
        if (!current_) prior_.push(x);
        return side_;
    }
};

// RiskMetrics recurrence, consulted online in preparation:
// https://arch.readthedocs.io/en/latest/univariate/generated/arch.univariate.EWMAVariance.html
// Supply decimal zero-mean returns or one-step residuals. Before push(e_t),
// variance() is h_t. After push, it is h_(t+1), never a volatility.
class EwmaVariance {
    Real decay_, h_;
public:
    EwmaVariance(Real decay, Real initial_variance)
        : decay_(decay), h_(detail::finite(initial_variance)) {
        detail::require(decay >= 0 && decay < 1 && h_ >= 0, "invalid EWMA parameters");
    }
    Real variance() const { return h_; }
    Real push(Real residual) {
        detail::finite(residual);
        h_ = detail::finite(decay_ * h_ + (1 - decay_) * residual * residual);
        return h_;
    }
};

// GARCH and AR concepts from local preparation material
// kaist/lect/docs/quant/02_statistics_and_timeseries.md, GARCH(1,1) and AR(1).
class Garch11 {
    Real omega_, alpha_, beta_, h_;
public:
    Garch11(Real omega, Real alpha, Real beta, Real initial_variance)
        : omega_(detail::positive(omega)), alpha_(alpha), beta_(beta),
          h_(detail::finite(initial_variance)) {
        detail::require(alpha >= 0 && beta >= 0 && alpha + beta < 1 && h_ >= 0,
                        "invalid or nonstationary GARCH parameters");
        detail::finite(long_run_variance());
    }
    Real variance() const { return h_; }
    Real long_run_variance() const { return omega_ / (1 - (alpha_ + beta_)); }
    Real push(Real residual) {
        detail::finite(residual);
        h_ = detail::finite(omega_ + alpha_ * residual * residual + beta_ * h_);
        return h_;
    }
    // Expected variance of the single period k steps ahead, without updating.
    Real forecast(int k = 1) const {
        detail::require(k > 0, "invalid horizon");
        if (k == 1) return h_;
        const Real persistence = alpha_ + beta_;
        if (!persistence) return omega_;
        const Real log_weight = (k - 1) * std::log(persistence);
        return detail::finite(std::exp(log_weight) * h_
                              - std::expm1(log_weight) * long_run_variance());
    }
};

// Expanding ordinary least squares on (x_{t-1}, x_t), with intercept.
struct Ar1Fit {
    Real intercept, phi;
    Real predict(Real x) const { return detail::finite(intercept + phi * detail::finite(x)); }
    std::optional<Real> half_life() const {
        if (!(phi > 0 && phi < 1)) return std::nullopt;
        return std::log(0.5L) / std::log(phi);
    }
};

class Ar1 {
    std::optional<Real> last_;
    std::size_t pairs_ = 0;
    Real xbar_ = 0, ybar_ = 0, xx_ = 0, xy_ = 0;
public:
    std::size_t pairs() const { return pairs_; }
    std::optional<Ar1Fit> fit() const {
        if (pairs_ < 2 || xx_ <= 0) return std::nullopt;
        const Real phi = detail::finite(xy_ / xx_);
        return Ar1Fit{detail::finite(ybar_ - phi * xbar_), phi};
    }
    std::optional<Ar1Fit> push(Real x) {
        detail::finite(x);
        if (last_) {
            const Real dx = *last_ - xbar_;
            const Real new_xbar = xbar_ + dx / (pairs_ + 1);
            const Real new_ybar = ybar_ + (x - ybar_) / (pairs_ + 1);
            const Real xx = detail::finite(xx_ + dx * (*last_ - new_xbar));
            const Real xy = detail::finite(xy_ + dx * (x - new_ybar));
            xbar_ = new_xbar;
            ybar_ = new_ybar;
            xx_ = xx;
            xy_ = xy;
            ++pairs_;
        }
        last_ = x;
        return fit();
    }
};

// Per-bar volatility targeting with a hard gross cap. Risk timing background:
// https://www.nber.org/papers/w22208 (different scaling in the paper).
class VolTarget {
    Window returns_;
    Real target_, cap_, last_ = 0;
public:
    VolTarget(int width, Real target, Real cap = 1)
        : returns_(width), target_(detail::positive(target)), cap_(detail::positive(cap)) {
        detail::require(width >= 2, "need at least two returns");
    }
    Real push(Real price, Real signal) {
        detail::positive(price);
        detail::require(std::abs(detail::finite(signal)) <= 1, "signal outside [-1,1]");
        if (last_) returns_.push(price / last_ - 1);
        last_ = price;
        if (!returns_.ready()) return 0;
        const Real sigma = returns_.sd(true);
        return sigma > 0 ? signal * std::min(cap_, target_ / sigma) : 0;
    }
};

struct Level { Units ticks, size; };

namespace detail {
inline void validate(Level l) {
    require(l.ticks > 0 && l.size > 0, "invalid book level");
}
}  // namespace detail

// https://arxiv.org/abs/1512.03492 (top-queue imbalance).
// weighted_mid is a first-level approximation only.
class Quote {
    Level bid_, ask_;
public:
    Level bid() const { return bid_; }
    Level ask() const { return ask_; }
    Quote(Level b, Level a) : bid_(b), ask_(a) {
        detail::validate(bid_);
        detail::validate(ask_);
        detail::require(bid_.ticks < ask_.ticks, "crossed or locked book");
    }
    Units spread() const { return ask_.ticks - bid_.ticks; }
    Real mid() const { return bid_.ticks + 0.5L * spread(); }
    Real imbalance() const {
        return (bid_.size - ask_.size) / (static_cast<Real>(bid_.size) + ask_.size);
    }
    Real weighted_mid() const { return mid() + 0.5L * spread() * imbalance(); }
};

// Event contribution to order flow imbalance. Sum across events for a bucket.
// Cont, Kukanov & Stoikov, https://arxiv.org/abs/1011.6402
inline Real order_flow(const Quote& prev, const Quote& now) {
    Real flow = 0;
    if (now.bid().ticks >= prev.bid().ticks) flow += now.bid().size;
    if (now.bid().ticks <= prev.bid().ticks) flow -= prev.bid().size;
    if (now.ask().ticks <= prev.ask().ticks) flow -= now.ask().size;
    if (now.ask().ticks >= prev.ask().ticks) flow += prev.ask().size;
    return flow;
}

namespace detail {
inline void validate_side(const std::vector<Level>& side, bool bid) {
    Units prev = 0;
    for (auto level : side) {
        validate(level);
        require(!prev || (bid ? level.ticks < prev : level.ticks > prev),
                "levels must be unique and best first");
        prev = level.ticks;
    }
}
}  // namespace detail

// Reference prices from one book, best level first. wall_mid averages the
// largest level per side, nearest the touch on ties. filtered_mid averages the
// best level per side holding at least min_units. The wall and take, clear,
// make ideas generalize the public write-up
// https://github.com/HendrikMS/imc-prosperity-3 (README read online, no code copied).
struct FairValue {
    Real mid, weighted_mid, wall_mid;
    Units wall_bid, wall_ask;
    std::optional<Real> filtered_mid;
};

inline FairValue fair_value(const std::vector<Level>& bids, const std::vector<Level>& asks,
                            Units min_units = 1) {
    detail::validate_side(bids, true);
    detail::validate_side(asks, false);
    detail::require(!bids.empty() && !asks.empty() && bids[0].ticks < asks[0].ticks,
                    "two nonempty uncrossed sides required");
    detail::require(min_units >= 1, "min_units must be positive");
    const auto wall = [](const std::vector<Level>& side) {
        Level best = side[0];
        for (auto level : side) if (level.size > best.size) best = level;
        return best.ticks;
    };
    const auto kept = [&](const std::vector<Level>& side) -> std::optional<Units> {
        for (auto level : side) if (level.size >= min_units) return level.ticks;
        return std::nullopt;
    };
    const Level b = bids[0], a = asks[0];
    FairValue f{};
    f.mid = (static_cast<Real>(a.ticks) + b.ticks) / 2;
    f.weighted_mid = (static_cast<Real>(a.ticks) * b.size + static_cast<Real>(b.ticks) * a.size)
                     / (static_cast<Real>(b.size) + a.size);
    f.wall_bid = wall(bids);
    f.wall_ask = wall(asks);
    f.wall_mid = (static_cast<Real>(f.wall_bid) + f.wall_ask) / 2;
    const auto kb = kept(bids), ka = kept(asks);
    if (kb && ka) f.filtered_mid = (static_cast<Real>(*kb) + *ka) / 2;
    return f;
}

enum class OrderKind { take, clear, make };
struct PlanOrder {
    bool buy;
    OrderKind kind;
    Units ticks, quantity;
};
struct QuoteRule {
    Real take_edge = 0, make_edge = 1, skew = 0;
    std::optional<Units> clear, quote_size;
};
struct QuotePlan {
    Real reference = 0;
    std::vector<PlanOrder> orders;
    std::optional<PlanOrder> bid, ask;
    Units buy_quantity = 0, sell_quantity = 0;
};

// Take mispriced depth, flatten excess inventory at fair, then quote inside the
// book. Prices are integer ticks and fair is in ticks. The reference is
// fair - skew * position. Buys never exceed limit - position and sells never
// exceed limit + position, whatever fills. Mirrors Python quote_plan with tick 1.
// Edges and fair use long double, so keep them exactly representable.
inline QuotePlan quote_plan(std::vector<Level> bids, std::vector<Level> asks, Real fair,
                            Units position, Units limit, QuoteRule rule = {}) {
    detail::validate_side(bids, true);
    detail::validate_side(asks, false);
    detail::require(bids.empty() || asks.empty() || bids[0].ticks < asks[0].ticks,
                    "uncrossed book required");
    detail::require(limit >= 1 && position >= -limit && position <= limit,
                    "position must lie within a positive limit");
    detail::positive(fair);
    detail::require(detail::finite(rule.take_edge) >= 0 && detail::finite(rule.make_edge) >= 0
                    && detail::finite(rule.skew) >= 0, "negative edge or skew");
    detail::require(!rule.clear || (*rule.clear >= 0 && *rule.clear <= limit),
                    "clear must lie in 0..limit");
    detail::require(!rule.quote_size || *rule.quote_size >= 1, "quote_size must be positive");
    QuotePlan plan;
    plan.reference = detail::finite(fair - rule.skew * position);
    // As in can_post, capacity can reach 2 * INT64_MAX. Only actual orders
    // and the total on each side need to fit in signed Units.
    using U = std::uint64_t;
    U room_buy = U(limit) - U(position), room_sell = U(limit) + U(position);
    const auto add_order = [&](bool buy, OrderKind kind, Units ticks, U quantity) {
        Units& total = buy ? plan.buy_quantity : plan.sell_quantity;
        detail::require(quantity <= U(std::numeric_limits<Units>::max() - total),
                        "order quantity exceeds signed range");
        const Units units = static_cast<Units>(quantity);
        total += units;
        (buy ? room_buy : room_sell) -= quantity;
        plan.orders.push_back({buy, kind, ticks, units});
        return plan.orders.back();
    };
    const auto hit = [&](bool buy, OrderKind kind, Real anchor, Real edge, U cap) {
        auto& book = buy ? asks : bids;
        const U& room = buy ? room_buy : room_sell;
        for (auto& level : book) {
            if (!level.size) continue;
            const Real gain = buy ? anchor - level.ticks : level.ticks - anchor;
            const U units = std::min({U(level.size), room, cap});
            if (gain < edge || (kind == OrderKind::take && gain <= 0) || !units) break;
            add_order(buy, kind, level.ticks, units);
            level.size -= static_cast<Units>(units);
            cap -= units;
        }
    };
    hit(true, OrderKind::take, plan.reference, rule.take_edge, room_buy);
    hit(false, OrderKind::take, plan.reference, rule.take_edge, room_sell);
    const Units expected = position + plan.buy_quantity - plan.sell_quantity;
    if (rule.clear && expected > *rule.clear)
        hit(false, OrderKind::clear, fair, 0, expected - *rule.clear);
    else if (rule.clear && expected < -*rule.clear)
        hit(true, OrderKind::clear, fair, 0, -*rule.clear - expected);
    const auto post = [&](bool buy) -> std::optional<PlanOrder> {
        const U room = buy ? room_buy : room_sell;
        if (!room) return std::nullopt;
        const int sign = buy ? 1 : -1;
        const Real raw = detail::finite(plan.reference - sign * rule.make_edge);
        const Real price = buy ? std::floor(raw) : std::ceil(raw);
        // 2^63 is exact even when long double rounds INT64_MAX up to 2^63.
        // Keep out-of-range prices until the book has constrained the quote.
        constexpr U upper = U(std::numeric_limits<Units>::max()) + 1;
        U ticks = 0;
        if (price > Real(upper)) {
            ticks = upper;
        } else if (price >= 0) {
            ticks = static_cast<U>(price);
            // A zero edge on a grid reference would put both quotes at one price.
            if (price == plan.reference) {
                if (!buy) ++ticks;
                else if (ticks) --ticks;
            }
        }
        // Step one tick ahead of the best resting level only when it leaves more
        // edge than required. Stay one tick inside the remaining opposite quotes.
        for (auto level : buy ? bids : asks) {
            if (!level.size) continue;
            const U same = U(level.ticks);
            ticks = buy ? std::min(ticks, same + 1) : std::max(ticks, same - 1);
            break;
        }
        for (auto level : buy ? asks : bids) {
            if (!level.size) continue;
            const U other = U(level.ticks);
            ticks = buy ? std::min(ticks, other - 1) : std::max(ticks, other + 1);
            break;
        }
        if (!ticks) return std::nullopt;
        detail::require(ticks < upper, "quote price exceeds signed range");
        const U units = rule.quote_size ? std::min(room, U(*rule.quote_size)) : room;
        return add_order(buy, OrderKind::make, static_cast<Units>(ticks), units);
    };
    plan.bid = post(true);
    plan.ask = post(false);
    return plan;
}

// Signed order toward desired units, respecting inventory and lot constraints.
// In-flight orders must already be accounted for by the caller.
inline Units target_order(Units current, Units desired, Units position_cap,
                          Units order_cap, Units lot = 1) {
    detail::require(position_cap >= 0 && order_cap >= 0 && lot > 0, "invalid caps or lot");
    detail::require(-position_cap <= current && current <= position_cap, "inventory over cap");
    const Units goal = std::clamp(desired, -position_cap, position_cap);
    // Unsigned modular subtraction preserves the distance even across zero
    // when the full signed distance would overflow int64_t.
    const auto delta = static_cast<std::uint64_t>(std::max(goal, current))
                     - static_cast<std::uint64_t>(std::min(goal, current));
    const Units amount = static_cast<Units>(std::min<std::uint64_t>(delta, order_cap));
    return (goal < current ? -1 : 1) * (amount / lot * lot);
}

struct Fill {
    Units quantity = 0;  // signed, negative for sells
    Real notional = 0;   // absolute, ticks * units
    Real fee = 0;        // same units as notional, negative for a rebate
    Real vwap() const {
        return quantity ? notional / std::abs(static_cast<Real>(quantity)) : 0;
    }
    Real cash_change() const { return (quantity < 0 ? notional : -notional) - fee; }
};

// Local preparation source: kaist/lect/docs/quant/06_backtesting_and_diagnostics.md
// (asymmetric costs and nonlinear impact). Online caveat on square-root fits:
// Zarinelli et al., https://arxiv.org/abs/1412.2152. Scenario assumptions only.
struct CostModel {
    Real buy_fee_bps = 0, sell_fee_bps = 0, slippage_bps = 0, impact_bps_at_adv = 0;
};

struct TradeCost {
    Real signed_notional;  // positive buy, negative sell
    Real fee, slippage, impact;
    Real total() const { return detail::finite(fee + slippage + impact); }
    Real cash_change() const { return detail::finite(-signed_notional - total()); }
};

namespace detail {
inline void validate_cost(CostModel model, std::optional<Real> adv) {
    for (Real rate : {model.buy_fee_bps, model.sell_fee_bps,
                      model.slippage_bps, model.impact_bps_at_adv})
        require(finite(rate) >= 0, "negative trading cost");
    if (adv) positive(*adv);
    require(!model.impact_bps_at_adv || adv.has_value(), "impact requires ADV");
}
}  // namespace detail

// ADV is mean daily traded VALUE in the same currency as signed notional.
inline TradeCost trade_cost(Real signed_notional, CostModel model,
                            std::optional<Real> adv = std::nullopt) {
    detail::validate_cost(model, adv);
    const Real value = std::abs(detail::finite(signed_notional));
    const Real fee_bps = signed_notional > 0 ? model.buy_fee_bps : model.sell_fee_bps;
    const Real impact_bps = model.impact_bps_at_adv == 0 ? 0 :
        model.impact_bps_at_adv * std::sqrt(value / *adv);
    TradeCost result{signed_notional, value * (fee_bps / 10000),
                     value * (model.slippage_bps / 10000), value * (impact_bps / 10000)};
    result.cash_change();  // check arithmetic before handing the estimate to the caller
    return result;
}

// Largest whole-lot quantity toward the requested order for a cash account.
// Pass unreserved cash and stock after accounting for outstanding orders.
// With nonnegative rates the funding shortfall is convex in absolute size
// and starts nonpositive, so feasible sizes form a prefix even on sells.
inline Units cash_order(Units request, Real price, Real free_cash, Units free_stock,
                        CostModel model, std::optional<Real> adv = std::nullopt,
                        Units lot = 1) {
    detail::validate_cost(model, adv);
    detail::positive(price);
    detail::require(detail::finite(free_cash) >= 0 && free_stock >= 0 &&
                    request != std::numeric_limits<Units>::min() && lot > 0,
                    "invalid cash order");
    const Units sign = request < 0 ? -1 : 1;
    const Units limit = request < 0 ? std::min(-request, free_stock) : request;
    Units low = 0, high = limit / lot;
    while (low < high) {
        const Units mid = high - (high - low) / 2;
        const auto costs = trade_cost(Real(sign * mid * lot) * price, model, adv);
        if (costs.cash_change() >= -free_cash) low = mid;
        else high = mid - 1;
    }
    return sign * low * lot;
}

// Concept reference, read from the local course checkout:
// kaist/lect/docs/quant/15_order_book_and_market_making.md §§3,6.
// Worst-case inventory assumes all active orders of either side can fill.
// Active bids/asks are unsigned sizes, including pending cancels until ACK.
inline bool can_post(Units position, Units bids, Units asks, Units quantity, Units cap) {
    detail::require(cap >= 0 && bids >= 0 && asks >= 0, "invalid cap or open size");
    if (position < -cap || position > cap || quantity == 0 ||
        quantity == std::numeric_limits<Units>::min()) return false;
    using U = std::uint64_t;
    const U room_long = U(cap) - U(position);
    const U room_short = U(cap) + U(position);
    return U(bids) + U(std::max<Units>(0, quantity)) <= room_long &&
           U(asks) + U(std::max<Units>(0, -quantity)) <= room_short;
}

// One resting order at one price in FIFO time priority. Feed only executions
// actually reaching this level, in exchange order, after better prices trade.
class PassiveOrder {
    Units ticks_, left_, ahead_;
    Real fee_bps_;
    Units remainder_ = 0, numerator_ = 0, denominator_ = 1;
public:
    PassiveOrder(Units ticks, Units quantity, Units ahead, Real fee_bps = 0)
        : ticks_(ticks), left_(quantity), ahead_(ahead), fee_bps_(fee_bps) {
        detail::require(ticks > 0 && quantity && quantity != std::numeric_limits<Units>::min()
                        && ahead >= 0 && std::isfinite(fee_bps), "invalid passive order");
    }
    Units ahead() const { return ahead_; }
    Units remaining() const { return left_; }  // signed
    Units ticks() const { return ticks_; }

    // Other traders' cancels. Sign is the resting side (+bid, -ask).
    void book_cancel(Units ticks, Units quantity, Real rho = 0) {
        detail::require(ticks > 0 && quantity && rho >= 0 && rho <= 1, "invalid cancel");
        if (left_ && ticks == ticks_ && (quantity > 0) == (left_ > 0)) {
            detail::require(!remainder_, "finish rational cancellation carry first");
            const Real credit = std::floor(rho * std::abs(Real(quantity)));
            ahead_ = credit >= ahead_ ? 0 : ahead_ - static_cast<Units>(credit);
        }
    }

    // Exact attribution of an external cancellation. Carry mode is per
    // resting order and requires the same ratio while a fraction is pending.
    void book_cancel_ratio(Units ticks, Units quantity, Units numerator, Units denominator,
                           bool carry = false) {
        detail::require(ticks > 0 && quantity && quantity != std::numeric_limits<Units>::min()
                        && denominator > 0 && numerator >= 0 && numerator <= denominator,
                        "invalid cancellation ratio or size");
        if (!left_ || ticks != ticks_ || (quantity > 0) != (left_ > 0)) return;
        detail::require(!remainder_ || (carry && numerator_ == numerator
                                       && denominator_ == denominator),
                        "cannot change a pending cancellation fraction");

        // Long division of size * numerator, one size bit at a time. The
        // quotient never exceeds size. Each remainder sum is below 2*d,
        // which fits uint64_t even when the full product would overflow.
        using U = std::uint64_t;
        const U size = static_cast<U>(std::abs(quantity));
        const U n = static_cast<U>(numerator), d = static_cast<U>(denominator);
        U credit = 0, rem = 0;
        const auto add = [&](U x) {
            rem += x;
            if (rem >= d) { rem -= d; ++credit; }
        };
        for (int bit = std::numeric_limits<Units>::digits - 1; bit >= 0; --bit) {
            credit *= 2;
            add(rem);
            if ((size >> bit) & 1U) add(n);
        }
        add(static_cast<U>(remainder_));
        ahead_ = credit >= static_cast<U>(ahead_) ? 0 : ahead_ - static_cast<Units>(credit);
        remainder_ = carry && ahead_ ? static_cast<Units>(rem) : 0;
        numerator_ = numerator;
        denominator_ = denominator;
    }

    // Own cancel acknowledgement, size reduction preserves priority.
    void cancel(Units size = std::numeric_limits<Units>::max()) {
        detail::require(size >= 0, "negative cancel size");
        const Units reduce = std::min(size, std::abs(left_));
        left_ += left_ > 0 ? -reduce : reduce;
        if (!left_) ahead_ = remainder_ = 0;
    }

    // Sign is the aggressor side (+buy, -sell). Never fill on a quote touch.
    Fill trade(Units ticks, Units aggressor) {
        detail::require(ticks > 0 && aggressor && aggressor != std::numeric_limits<Units>::min(),
                        "invalid trade");
        if (!left_ || ticks != ticks_ || (aggressor > 0) == (left_ > 0)) return {};
        const Units volume = std::abs(aggressor);
        if (volume <= ahead_) {
            ahead_ -= volume;
            if (!ahead_) remainder_ = 0;
            return {};
        }
        const Units available = volume - ahead_;
        const Units amount = std::min(available, std::abs(left_));
        const Real notional = Real(amount) * ticks_;
        const Real fee = detail::finite(notional * (fee_bps_ / 10000));
        const Units signed_amount = left_ > 0 ? amount : -amount;
        ahead_ = 0;
        left_ -= signed_amount;
        return {signed_amount, notional, fee};
    }
};

// Signed gross ticks per filled unit. Use the fill-time mid for spread capture.
inline Real markout(const Fill& fill, Real future_mid) {
    detail::require(fill.quantity != 0 && detail::positive(fill.notional) > 0, "empty fill");
    return (fill.quantity > 0 ? 1 : -1) * (detail::positive(future_mid) - fill.vwap());
}

// Hypothetical immediate-or-cancel sweep of ONE fresh side. Best price first.
// Submit positive quantity against asks, negative against bids.
inline Fill sweep(const std::vector<Level>& book, Units quantity,
                  std::optional<Units> limit = std::nullopt, Real fee_bps = 0) {
    detail::require(quantity != std::numeric_limits<Units>::min(), "quantity too negative");
    detail::require(!limit || *limit > 0, "invalid limit price");
    detail::require(detail::finite(fee_bps) >= 0, "negative fee");
    if (quantity == 0) return {};
    const bool buy = quantity > 0;
    Fill f;
    Units prev = 0, left = buy ? quantity : -quantity;
    for (auto level : book) {
        detail::validate(level);
        detail::require(!prev || (buy ? level.ticks > prev : level.ticks < prev),
                        "levels must be unique and best first");
        prev = level.ticks;
        if (!left || (limit && (buy ? level.ticks > *limit : level.ticks < *limit))) continue;
        const Units take = std::min(left, level.size);
        left -= take;
        f.quantity += buy ? take : -take;
        f.notional += static_cast<Real>(take) * level.ticks;
    }
    f.fee = detail::finite(f.notional * (fee_bps / 10000));
    return f;
}

// Single instrument, unrestricted borrowing and shorting. Supply constraints
// in the caller. Balances use ticks * units, without contract multipliers.
class Ledger {
    Real cash_;
    Units position_;
public:
    explicit Ledger(Real cash, Units position = 0)
        : cash_(detail::finite(cash)), position_(position) {}

    void apply(Fill f) {
        detail::require(std::isfinite(f.fee) && f.notional >= 0 &&
                        (f.quantity == 0 ? f.notional == 0 && f.fee == 0 : f.notional > 0),
                        "invalid fill");
        if (f.quantity > 0)
            detail::require(position_ <= std::numeric_limits<Units>::max() - f.quantity,
                            "position overflow");
        if (f.quantity < 0)
            detail::require(position_ >= std::numeric_limits<Units>::min() - f.quantity,
                            "position overflow");
        cash_ = detail::finite(cash_ + f.cash_change());
        position_ += f.quantity;
    }

    Units position() const { return position_; }
    Real cash() const { return cash_; }
    Real equity(Real mark) const {
        return detail::finite(cash_ + position_ * detail::positive(mark));
    }
};

// Factor IC concepts from local course reading:
// kaist/lect/docs/quant/04_factor_research.md, Information Coefficient.
// Rank one cross-section, smallest first, preserving the input asset order.
inline std::vector<Real> average_ranks(const std::vector<Real>& values) {
    for (Real value : values) detail::finite(value);
    std::vector<std::size_t> order(values.size());
    std::iota(order.begin(), order.end(), std::size_t{0});
    std::stable_sort(order.begin(), order.end(), [&](std::size_t a, std::size_t b) {
        return values[a] < values[b];
    });
    std::vector<Real> ranks(values.size());
    for (std::size_t i = 0; i < order.size();) {
        std::size_t j = i + 1;
        while (j < order.size() && values[order[i]] == values[order[j]]) ++j;
        const Real rank = (Real(i) + 1 + Real(j)) / 2;
        while (i < j) ranks[order[i++]] = rank;
    }
    return ranks;
}

// A simple market-neutral baseline with equal allocations for tied scores.
// A flat signal produces no positions, even when requested gross is positive.
inline std::vector<Real> rank_weights(const std::vector<Real>& scores, Real gross = 1) {
    detail::require(detail::finite(gross) >= 0, "negative gross exposure");
    auto w = average_ranks(scores);
    const Real mean = (Real(w.size()) + 1) / 2;
    Real norm = 0;
    for (auto& weight : w) {
        weight -= mean;
        norm += std::abs(weight);
    }
    if (norm > 0)
        for (auto& weight : w) weight = (weight / norm) * gross;
    return w;
}

// Scoring only. Forward returns must be observed over a completed horizon.
inline std::optional<Real> pearson_ic(const std::vector<Real>& scores,
                                      const std::vector<Real>& forward_returns) {
    detail::require(scores.size() == forward_returns.size(), "IC dimension mismatch");
    for (Real x : scores) detail::finite(x);
    for (Real y : forward_returns) detail::finite(y);
    if (scores.size() < 2) return std::nullopt;

    // Shift before scaling for nearly equal large inputs. A zero pivot for a
    // mixed-sign range prevents overflow when spanning both finite extremes.
    auto normalize = [](const std::vector<Real>& a) {
        auto [lo, hi] = std::minmax_element(a.begin(), a.end());
        const Real pivot = *lo < 0 && *hi > 0 ? 0 : *lo;
        const Real scale = std::max(pivot - *lo, *hi - pivot);
        return [pivot, scale](Real x) { return scale ? (x - pivot) / scale : 0.0L; };
    };
    const auto sx = normalize(scores), sy = normalize(forward_returns);
    Real mx = 0, my = 0, xx = 0, yy = 0, xy = 0;
    for (std::size_t i = 0; i < scores.size(); ++i) {
        const Real x = sx(scores[i]), y = sy(forward_returns[i]);
        const Real dx = x - mx, dy = y - my;
        mx += dx / (i + 1);
        my += dy / (i + 1);
        xx += dx * (x - mx);
        yy += dy * (y - my);
        xy += dx * (y - my);
    }
    if (xx <= 0 || yy <= 0) return std::nullopt;
    return std::clamp(xy / std::sqrt(xx * yy), -1.0L, 1.0L);
}

// Spearman = Pearson on average ranks, including ties on either side.
inline std::optional<Real> rank_ic(const std::vector<Real>& scores,
                                   const std::vector<Real>& forward_returns) {
    detail::require(scores.size() == forward_returns.size(), "IC dimension mismatch");
    return pearson_ic(average_ranks(scores), average_ranks(forward_returns));
}

// Concept reference, read from the local course checkout:
// kaist/lect/docs/quant/14_probability_and_market_games.md §§3,6,7.
// Fixed categorical state. Keep log probabilities between observations so
// that a very unlikely hypothesis can recover after contradictory evidence.
class CategoricalBayes {
    std::vector<Real> logp_;

    static Real normalize(std::vector<Real>& scores) {
        const Real largest = *std::max_element(scores.begin(), scores.end());
        detail::require(std::isfinite(largest), "zero total weight or impossible evidence");
        Real sum = 0;
        for (Real x : scores) sum += std::exp(x - largest);
        const Real shift = std::log(sum);
        for (Real& x : scores) x = (x - largest) - shift;
        return largest + shift;
    }
    static Real log_weight(Real x) {
        detail::require(detail::finite(x) >= 0, "negative probability weight");
        return x == 0 ? -std::numeric_limits<Real>::infinity() : std::log(x);
    }

public:
    explicit CategoricalBayes(std::vector<Real> prior_weights)
        : logp_(std::move(prior_weights)) {
        detail::require(!logp_.empty(), "empty prior");
        for (Real& x : logp_) x = log_weight(x);
        normalize(logp_);
    }
    // P(observation | state, history). Return natural log of evidence.
    Real update(const std::vector<Real>& likelihoods) {
        detail::require(likelihoods.size() == logp_.size(), "likelihood dimension");
        auto scores = logp_;
        for (std::size_t i = 0; i < scores.size(); ++i) {
            detail::require(likelihoods[i] <= 1, "probability exceeds one");
            scores[i] += log_weight(likelihoods[i]);
        }
        const Real evidence = normalize(scores);
        logp_.swap(scores);
        return evidence;
    }
    std::vector<Real> probabilities() const {
        auto p = logp_;
        for (Real& x : p) x = std::exp(x);
        return p;
    }
    // State-contingent rewards or conditional event probabilities.
    Real expected(const std::vector<Real>& values) const {
        detail::require(values.size() == logp_.size(), "reward dimension");
        Real value = 0;
        for (std::size_t i = 0; i < values.size(); ++i)
            value += std::exp(logp_[i]) * detail::finite(values[i]);
        return detail::finite(value);
    }
};

class BetaBernoulli {
    Real a_, b_;
public:
    BetaBernoulli(Real alpha = 1, Real beta = 1)
        : a_(detail::positive(alpha)), b_(detail::positive(beta)) {
        detail::finite(a_ + b_);
    }
    void update(Units wins, Units losses) {
        detail::require(wins >= 0 && losses >= 0, "negative counts");
        const Real a = a_ + wins, b = b_ + losses;
        detail::finite(a + b);
        a_ = a;
        b_ = b;
    }
    Real mean() const { return a_ / (a_ + b_); }
    Real variance() const { return mean() * (b_ / (a_ + b_)) / (a_ + b_ + 1); }
};

// IID offers, compulsory acceptance on the last draw, fixed redraw cost.
// value[k] is the pre-draw expected reward with k redraws remaining.
// After observing x with k > 0, stop iff x >= value[k - 1] - cost.
inline std::vector<Real> stopping_values(const std::vector<Real>& rewards,
                                         const std::vector<Real>& weights,
                                         int redraws, Real cost = 0) {
    detail::require(redraws >= 0 && detail::finite(cost) >= 0, "invalid redraw terms");
    const CategoricalBayes law(weights);
    const auto p = law.probabilities();
    std::vector<Real> values{law.expected(rewards)};
    for (int k = 0; k < redraws; ++k) {
        const Real threshold = detail::finite(values.back() - cost);
        Real value = 0;
        for (std::size_t i = 0; i < p.size(); ++i)
            value += p[i] * std::max(rewards[i], threshold);
        values.push_back(detail::finite(value));
    }
    return values;
}

// Feed one independent payoff per trial. The caller controls RNG and seed.
class MonteCarlo {
    detail::Stats stats_;
public:
    void push(Real payoff) { stats_.add(detail::finite(payoff)); }
    std::size_t count() const { return stats_.n; }
    Real mean() const {
        detail::require(count() > 0, "empty simulation");
        return stats_.mean;
    }
    std::optional<Real> standard_error() const {
        if (count() < 2) return std::nullopt;
        return stats_.sd(true) / std::sqrt(static_cast<Real>(count()));
    }
};

// Mark at regular intervals. All returns are simple decimal returns.
// https://web.stanford.edu/~wfsharpe/art/sr/sr.htm
class Performance {
    Real start_, peak_, last_, mdd_ = 0;
    detail::Stats returns_;
public:
    explicit Performance(Real initial)
        : start_(detail::positive(initial)), peak_(initial), last_(initial) {}
    Real push(Real equity) {
        detail::positive(equity);
        const Real r = detail::finite(equity / last_ - 1);
        returns_.add(r);
        last_ = equity;
        peak_ = std::max(peak_, equity);
        mdd_ = std::max(mdd_, drawdown());
        return r;
    }
    std::size_t count() const { return returns_.n; }
    Real total_return() const { return last_ / start_ - 1; }
    Real drawdown() const { return 1 - last_ / peak_; }
    Real max_drawdown() const { return mdd_; }
    Real volatility() const { return returns_.sd(true); }
    std::optional<Real> sharpe(Real periods = 1, Real rf_per_period = 0) const {
        detail::positive(periods);
        detail::finite(rf_per_period);
        const Real sigma = volatility();
        if (!sigma) return std::nullopt;
        return (returns_.mean - rf_per_period) / sigma * std::sqrt(periods);
    }
};

}  // namespace apthq
#endif  // APTHQ_HPP_INCLUDED
