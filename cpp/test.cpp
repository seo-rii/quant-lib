#include "apthq.hpp"

#include <cassert>
#include <iostream>
#include <random>

using namespace apthq;

static void close_to(Real a, Real b, Real tolerance = 1e-12L) {
    assert(std::abs(a - b) <= tolerance);
}

template<class F> static void rejects(F f) {
    try {
        f();
    } catch (const std::invalid_argument&) {
        return;
    }
    assert(false);
}

static void windows() {
    std::mt19937 rng(2026);
    for (int width : {1, 2, 3, 20, 257}) {
        Window w(width);
        rejects([&] { w.mean(); });
        std::deque<Real> reference;
        for (int i = 0; i < 2500; ++i) {
            // A large offset and occasional outliers stress rolling variance.
            const Real x = 1e9L + (i % 300 == 0 ? 1e4L : (int(rng() % 100) - 50) / 100.0L);
            w.push(x);
            reference.push_back(x);
            if (reference.size() > static_cast<std::size_t>(width)) reference.pop_front();
            assert(w.ready() == (i + 1 >= width));
            assert(w.size() == reference.size());
            assert(w.low() == *std::min_element(reference.begin(), reference.end()));
            assert(w.high() == *std::max_element(reference.begin(), reference.end()));
            Real sum = 0, m2 = 0;
            for (auto v : reference) sum += v - 1e9L;
            const Real mean = 1e9L + sum / reference.size();
            for (auto v : reference) m2 += (v - mean) * (v - mean);
            close_to(mean, w.mean(), 1e-5L);
            close_to(std::sqrt(m2 / reference.size()), w.sd(), 1e-5L);
            if (reference.size() > 1)
                close_to(std::sqrt(m2 / (reference.size() - 1)), w.sd(true), 1e-5L);
        }
        for (int i = 0; i < width; ++i) w.push(7);
        assert(w.sd() == 0 && w.z(9) == 0);
        rejects([&] { w.push(std::numeric_limits<Real>::infinity()); });
        assert(w.mean() == 7);
    }
    Window w(2);
    w.push(-1);
    w.push(3);
    close_to(w.z(-3), -2);
    Ema ema(3);
    close_to(ema.push(10), 10);
    close_to(ema.push(20), 15);
    Vwap v;
    assert(!v.push(5, 0));
    close_to(*v.push(10, 1), 10);
    close_to(*v.push(14, 3), 13);
    close_to(*v.push(15, 0), 13);
    rejects([&] { v.push(15, -1); });
    assert(v.volume() == 4);
}

static void signals() {
    Momentum m(2);
    assert(m.push(3) == 0 && m.push(2) == 0 && m.push(3) == 0);
    assert(m.push(4) == 1 && m.push(1) == -1);

    Trend trend(1, 3, 100);
    assert(trend.push(100) == 0 && trend.push(100) == 0 && trend.push(101) == 0);
    assert(trend.push(120) == 1 && trend.push(90) == -1);

    Breakout b(3);
    assert(b.push(10) == 0 && b.push(11) == 0 && b.push(12) == 0);
    assert(b.push(13) == 1 && b.push(12) == 1 && b.push(10) == -1);
    assert(b.push(13) == -1);
    assert(b.push(14) == 1);

    Reversion r(2, 2, 0.25L);
    assert(r.push(-1) == 0 && r.push(1) == 0 && r.push(2) == -1);
    assert(r.push(1.8L) == -1 && r.push(1.9L) == 0);
    assert(r.push(-3) == 1 && r.push(10) == -1);

    VolTarget vt(2, 0.05L, 0.7L);
    assert(vt.push(100, 1) == 0 && vt.push(110, 1) == 0);
    close_to(vt.push(99, -1), -0.05L / std::sqrt(0.02L));
    close_to(vt.push(99, 1), 0.7L);
    assert(vt.push(99, 1) == 0);

    // Python conventions: dead band, arithmetic EMA seed, current value in the window.
    Momentum banded(1, 0.05L);
    assert(banded.push(100) == 0 && banded.push(104) == 0 && banded.push(110) == 1);
    assert(banded.push(104) == -1 && banded.push(104) == 0);
    SeededEma seeded(3);
    assert(!seeded.push(1) && !seeded.push(2));
    close_to(*seeded.push(3), 2);
    close_to(*seeded.push(4), 3);
    Reversion inclusive(3, 1.2L, 0.5L, true);
    assert(inclusive.push(1) == 0 && inclusive.push(1) == 0 && inclusive.push(4) == -1);
    assert(inclusive.push(4) == -1 && inclusive.push(4) == 0 && inclusive.push(1) == 1);

    rejects([] { Window x(0); });
    rejects([] { Momentum x(-1); });
    rejects([] { Momentum x(2, -0.1L); });
    rejects([] { SeededEma x(0); });
    rejects([] { Trend x(5, 5); });
    rejects([] { Reversion x(3, 1, 1); });
    rejects([&] { b.push(0); });
    rejects([&] { r.push(std::numeric_limits<Real>::quiet_NaN()); });
    rejects([&] { vt.push(100, 2); });
}

static void execution() {
    Quote a({99, 30}, {101, 10});
    assert(a.mid() == 100 && a.spread() == 2);
    assert(a.imbalance() == 0.5L && a.weighted_mid() == 100.5L);
    assert(order_flow(a, a) == 0);
    assert(order_flow(a, {{99, 20}, {101, 5}}) == -5);
    assert(order_flow(a, {{100, 20}, {102, 5}}) == 30);
    assert(order_flow(a, {{98, 20}, {100, 5}}) == -35);
    rejects([] { Quote q({99, 1}, {99, 2}); });
    rejects([] { Quote q({99, 1}, {100, 0}); });

    const Units max = std::numeric_limits<Units>::max();
    assert(target_order(10, 100, 29, 17, 5) == 15);
    assert(target_order(-10, -100, 21, 17, 5) == -10);
    assert(target_order(-10, -1, 21, 17, 10) == 0);
    assert(target_order(-max, max, max, max) == max);
    assert(target_order(max, -max, max, max) == -max);
    rejects([] { target_order(11, 20, 10, 3); });
    rejects([] { target_order(0, 20, 10, 3, 0); });

    const std::vector<Level> asks{{101, 2}, {102, 3}, {103, 50}};
    const Fill buy = sweep(asks, 8, 102, 10);
    assert(buy.quantity == 5 && buy.notional == 508);
    close_to(buy.vwap(), 101.6L);
    close_to(buy.fee, 0.508L);
    close_to(buy.cash_change(), -508.508L);
    assert(sweep(asks, 8).quantity == 8);
    assert(sweep(asks, 200).quantity == 55);
    assert(sweep(asks, 0).quantity == 0);
    assert(sweep(asks, 1, 99).vwap() == 0);
    const Fill sell = sweep({{101, 2}, {100, 3}, {99, 10}}, -6, 100, 20);
    assert(sell.quantity == -5 && sell.notional == 502);
    close_to(sell.cash_change(), 500.996L);
    rejects([&] { sweep(asks, -1); });
    rejects([] { sweep({{1, 2}, {1, 3}}, 20); });
    rejects([] { sweep({}, std::numeric_limits<Units>::min()); });

    Ledger ledger(1000);
    ledger.apply(buy);
    assert(ledger.position() == 5);
    close_to(ledger.equity(100), 991.492L);
    ledger.apply(sell);
    assert(ledger.position() == 0);
    close_to(ledger.cash(), 992.488L);
    Ledger over(1, max);
    rejects([&] { over.apply(buy); });
    assert(over.position() == max && over.cash() == 1);
    rejects([&] { ledger.apply({1, 0, 10}); });
}

// Paired with tests/test_execution_edges.py. All quantities fit signed 64-bit.
static void quoting() {
    const std::vector<Level> bids{{9998, 3}, {9996, 25}, {9995, 25}};
    const std::vector<Level> asks{{10002, 4}, {10004, 25}};
    const auto fv = fair_value(bids, asks, 10);
    assert(fv.wall_bid == 9996 && fv.wall_ask == 10004);
    close_to(fv.wall_mid, 10000);
    close_to(*fv.filtered_mid, 10000);
    close_to(fv.mid, 10000);
    close_to(fv.weighted_mid, (10002.0L * 3 + 9998.0L * 4) / 7);
    assert(!fair_value({{9998, 3}}, {{10002, 4}}, 5).filtered_mid);

    auto plan = quote_plan({{10001, 5}, {9996, 25}}, {{10004, 25}}, 10000, 45, 50);
    assert(plan.orders.size() == 3);
    assert(!plan.orders[0].buy && plan.orders[0].kind == OrderKind::take);
    assert(plan.orders[0].ticks == 10001 && plan.orders[0].quantity == 5);
    assert(plan.bid && plan.bid->ticks == 9997 && plan.bid->quantity == 5);
    assert(plan.ask && plan.ask->ticks == 10003 && plan.ask->quantity == 90);
    assert(plan.buy_quantity == 5 && plan.sell_quantity == 95);

    QuoteRule rule;
    rule.clear = 20;
    plan = quote_plan({{9990, 5}}, {{9998, 5}, {10000, 10}}, 10000, -45, 50, rule);
    assert(plan.orders[1].buy && plan.orders[1].kind == OrderKind::clear);
    assert(plan.orders[1].ticks == 10000 && plan.orders[1].quantity == 10);

    rule = {};
    rule.make_edge = 0;
    plan = quote_plan({{9999, 3}}, {{10001, 4}}, 10000, 0, 10, rule);
    assert(plan.bid->ticks == 9999 && plan.ask->ticks == 10001);
    plan = quote_plan({{9999, 3}, {9990, 30}}, {{10001, 4}}, 10000, 0, 10);
    assert(plan.bid->ticks == 9999);
    rule = {};
    rule.skew = 0.125L;
    rule.quote_size = 7;
    plan = quote_plan(bids, asks, 10000, 40, 50, rule);
    close_to(plan.reference, 9995);
    assert(!plan.orders[0].buy && plan.orders[0].ticks == 9998 && plan.orders[0].quantity == 3);
    assert(plan.bid->ticks == 9994 && plan.bid->quantity == 7);
    plan = quote_plan({}, {}, 10000, 50, 50);
    assert(!plan.bid && plan.ask->quantity == 100);

    rejects([&] { quote_plan(bids, asks, 10000, 51, 50); });
    rejects([&] { quote_plan({{10, 1}}, {{10, 1}}, 10, 0, 5); });
    rejects([&] { quote_plan({{9, 1}, {9, 1}}, {}, 10, 0, 5); });
    rejects([&] { QuoteRule bad; bad.clear = 51; quote_plan(bids, asks, 10000, 0, 50, bad); });
    rejects([&] { fair_value(bids, {}, 1); });
}

static void quote_limits() {
    constexpr Units max = std::numeric_limits<Units>::max();
    QuoteRule rule;
    rule.quote_size = 1;
    // The available capacity can exceed INT64_MAX even for a one-unit order.
    for (Units position : {Units(1), Units(-1), max, -max}) {
        const auto plan = quote_plan({}, {}, 100, position, max, rule);
        assert(plan.buy_quantity == (position < max ? 1 : 0));
        assert(plan.sell_quantity == (position > -max ? 1 : 0));
        if (position < max) assert(plan.bid && plan.bid->ticks == 99);
        if (position > -max) assert(plan.ask && plan.ask->ticks == 101);
        rejects([&] { quote_plan({}, {}, 100, position, max); });
    }
    // Check each side's total, including both aggressive and resting orders.
    assert(quote_plan({}, {{99, max - 1}}, 100, -1, max, rule).buy_quantity == max);
    assert(quote_plan({{101, max - 1}}, {}, 100, 1, max, rule).sell_quantity == max);
    rejects([&] { quote_plan({}, {{99, max}}, 100, -1, max, rule); });
    rejects([&] { quote_plan({{101, max}}, {}, 100, 1, max, rule); });
    rejects([&] { quote_plan({}, {{98, max}, {99, 1}}, 100, -1, max, rule); });
    rejects([&] { quote_plan({{102, max}, {101, 1}}, {}, 100, 1, max, rule); });

    // 2^63 is exactly representable even when long double has 53 significant bits.
    constexpr Real upper = 0x1p63L;
    rejects([&] { quote_plan({}, {}, Real(max), 0, 1, rule); });
    rule.make_edge = 0;
    assert(quote_plan({}, {}, upper, -1, 1, rule).bid.value().ticks == max);
    rejects([&] { quote_plan({}, {}, upper, 0, 1, rule); });
    rejects([&] { quote_plan({}, {}, 2 * upper, -1, 1, rule); });
    assert(quote_plan({{99, 1}}, {}, 2 * upper, -1, 1, rule).bid.value().ticks == 100);
    assert(quote_plan({}, {{max, 1}}, 100, 0, 1, rule).ask.value().ticks == max - 1);
    rule.take_edge = upper;
    assert(quote_plan({{max - 1, 1}}, {}, 100, 0, 1, rule).ask.value().ticks == max);
    rejects([&] { quote_plan({{max, 1}}, {}, 100, 0, 1, rule); });
    rule.make_edge = std::numeric_limits<Real>::max();
    rejects([&] { quote_plan({}, {}, rule.make_edge, 0, 1, rule); });
    rule.make_edge = 1;
    rule.skew = std::numeric_limits<Real>::max();
    rejects([&] { quote_plan({}, {}, 100, 2, 2, rule); });
}

static void exact_edges() {
    for (Real last : {12.0L, 12.0000000000000001L}) {
        Breakout b(3);
        for (Real price : {10.0L, 11.0L, 12.0L}) assert(!b.push(price));
        assert(b.push(last) == (last > 12 ? 1 : 0));
    }
    Breakout ticks(3);
    for (Real price : {1000, 1100, 1200}) assert(!ticks.push(price));
    assert(ticks.push(1201) == 1);
    PassiveOrder exact(100, 1, 29);
    exact.book_cancel_ratio(100, 100, 29, 100);
    assert(exact.trade(100, -1).quantity == 1);
    for (bool carry : {false, true}) {
        PassiveOrder merged(100, 1, 1), split(100, 1, 1);
        merged.book_cancel_ratio(100, 2, 1, 2, carry);
        split.book_cancel_ratio(100, 1, 1, 2, carry);
        split.book_cancel_ratio(100, 1, 1, 2, carry);
        assert(merged.trade(100, -1).quantity == 1);
        assert(split.trade(100, -1).quantity == (carry ? 1 : 0));
    }
    constexpr Units m = std::numeric_limits<Units>::max();
    PassiveOrder huge(100, -1, m - 1);
    huge.book_cancel_ratio(100, -m, m - 1, m);
    assert(huge.trade(100, 1).quantity == -1);
    PassiveOrder q(100, 1, 1);
    rejects([&] { q.book_cancel_ratio(100, 1, 2, 1); });
    rejects([&] { q.book_cancel_ratio(100, 1, 1, 0); });
    rejects([&] { q.book_cancel_ratio(100, -m - 1, 1, 2); });
    q.book_cancel_ratio(100, 1, 1, 2, true);
    rejects([&] { q.book_cancel_ratio(100, 1, 1, 3, true); });
    q.book_cancel_ratio(100, 1, 1, 2, true);
    assert(q.ahead() == 0);
    for (int d = 1; d < 16; ++d)
        for (int n = 0; n <= d; ++n)
            for (int size = 1; size < 128; ++size) {
                PassiveOrder order(100, 3, 250);
                order.book_cancel_ratio(100, size, n, d);
                assert(order.ahead() == 250 - size * n / d);
            }
}

static void passive() {
    assert(can_post(3, 2, 10, 5, 10));
    assert(!can_post(3, 2, 10, 6, 10));
    assert(!can_post(3, 2, 10, -4, 10));
    assert(!can_post(3, 8, 0, -1, 10));
    const Units max = std::numeric_limits<Units>::max();
    assert(can_post(-max, max, 0, max, max));
    assert(can_post(max, 0, max, -max, max));
    assert(!can_post(max, 0, 0, 1, max));
    assert(!can_post(0, 0, 0, -max - 1, max));
    rejects([] { can_post(0, 0, -1, 1, 1); });

    PassiveOrder bid(100, 5, 8, 10);
    assert(!bid.trade(101, -20).quantity && !bid.trade(100, 20).quantity);
    bid.book_cancel(101, 5, 1);
    bid.book_cancel(100, -5, 1);
    bid.book_cancel(100, 5);
    assert(bid.ahead() == 8 && bid.remaining() == 5);
    bid.book_cancel(100, 4, 0.5L);
    assert(!bid.trade(100, -6).quantity && bid.ahead() == 0);
    Fill first = bid.trade(100, -2);
    assert(first.quantity == 2 && bid.remaining() == 3);
    close_to(first.fee, 0.2L);
    close_to(markout(first, 100.5L), 0.5L);
    close_to(markout(first, 99), -1);
    bid.cancel(1);
    assert(bid.trade(100, -20).quantity == 2 && !bid.remaining());
    assert(bid.trade(100, -20).quantity == 0);

    PassiveOrder ask(103, -4, 3);
    ask.book_cancel(103, -3, 0.5L);
    assert(ask.ahead() == 2);
    ask.book_cancel(103, -1, 0.5L);
    ask.book_cancel(103, -1, 0.5L);
    assert(ask.ahead() == 2);  // each event rounds down independently
    auto second = ask.trade(103, 3);
    assert(second.quantity == -1 && ask.remaining() == -3);
    close_to(markout(second, 101), 2);
    ask.cancel();
    assert(!ask.trade(103, 9).quantity);
    rejects([] { PassiveOrder invalid(10, 0, 1); });
    rejects([] { markout({}, 100); });
    rejects([&] { ask.book_cancel(103, -4, 2); });
    rejects([&] { ask.trade(103, 0); });
    rejects([&] { ask.cancel(-1); });

    PassiveOrder maker(100, 2, 0, -5);
    Ledger account(1000);
    const auto fill_with_rebate = maker.trade(100, -3);
    close_to(fill_with_rebate.fee, -0.1L);
    account.apply(fill_with_rebate);
    close_to(account.cash(), 800.1L);
    close_to(account.equity(100), 1000.1L);

    // Conservative and optimistic cancel attribution bound same-price fills.
    for (int ahead = 0; ahead < 8; ++ahead)
        for (int cancel = 0; cancel < 8; ++cancel)
            for (int traded = 1; traded < 15; ++traded)
                for (int rho : {0, 1}) {
                    PassiveOrder q(100, 3, ahead);
                    q.book_cancel(100, cancel + 1, rho);
                    const int depth = std::max(0, ahead - (cancel + 1) * rho);
                    const auto fill = q.trade(100, -traded);
                    assert(fill.quantity == std::clamp(traded - depth, 0, 3));
                    assert(q.remaining() + fill.quantity == 3);
                }
}

static void games() {
    CategoricalBayes regimes({3, 1});
    close_to(regimes.expected({20, 40}), 25);
    close_to(std::exp(regimes.update({0.2L, 0.8L})), 0.35L);
    close_to(regimes.probabilities()[0], 3.0L / 7);
    close_to(regimes.expected({0.2L, 0.9L}), 0.6L);
    rejects([&] { regimes.update({0, 0}); });
    rejects([&] { regimes.update({0.5L, 1.1L}); });
    rejects([&] { regimes.expected({1}); });
    close_to(regimes.probabilities()[0], 3.0L / 7);
    regimes.update({0, 1});
    close_to(regimes.expected({-3, 8}), 8);
    rejects([] { CategoricalBayes b({}); });
    rejects([] { CategoricalBayes b({-1, 3}); });
    rejects([] { CategoricalBayes b({0, 0}); });
    CategoricalBayes rare({1, 1});
    for (int i = 0; i < 200; ++i) rare.update({1e-40L, 1});
    for (int i = 0; i < 200; ++i) rare.update({1, 1e-40L});
    close_to(rare.probabilities()[0], 0.5L, 1e-8L);

    BetaBernoulli coin;
    close_to(coin.mean(), 0.5L);
    close_to(coin.variance(), 1.0L / 12);
    coin.update(3, 1);
    close_to(coin.mean(), 2.0L / 3);
    close_to(coin.variance(), 2.0L / 63);
    rejects([&] { coin.update(1, -1); });
    rejects([] { BetaBernoulli b(0, 1); });

    auto v = stopping_values({1,2,3,4,5,6}, {1,1,1,1,1,1}, 2);
    assert(v.size() == 3);
    close_to(v[0], 3.5L);
    close_to(v[1], 4.25L);
    close_to(v[2], 28.0L / 6);
    close_to(stopping_values({-4,-2}, {1,3}, 1, 1)[1], -2.375L);
    close_to(stopping_values({-1}, {1}, 10)[10], -1);
    rejects([] { stopping_values({1}, {1}, -1); });
    rejects([] { stopping_values({1}, {1,2}, 1); });

    MonteCarlo mc;
    rejects([&] { mc.mean(); });
    mc.push(1);
    assert(!mc.standard_error());
    mc.push(3);
    close_to(*mc.standard_error(), 1);
    MonteCarlo exact;
    for (int x = 1; x <= 6; ++x)
        for (int y = 1; y <= 6; ++y)
            exact.push(x < 4 ? y : x);
    close_to(exact.mean(), v[1]);
    std::mt19937 random(1406);
    std::uniform_int_distribution<int> dice(1, 6);
    MonteCarlo sim;
    for (int i = 0; i < 30000; ++i) {
        const int x = dice(random);
        sim.push(x < 4 ? dice(random) : x);
    }
    assert(std::abs(sim.mean() - v[1]) <= 6 * *sim.standard_error());
}

static void forecasts() {
    EwmaVariance e(0.9L, 0.0001L);
    close_to(e.variance(), 0.0001L);
    close_to(e.push(-0.02L), 0.00013L);
    close_to(e.push(0), 0.000117L);
    rejects([&] { e.push(std::numeric_limits<Real>::quiet_NaN()); });
    close_to(e.variance(), 0.000117L);
    rejects([] { EwmaVariance x(1, 0); });
    rejects([] { EwmaVariance x(0.9L, -1); });
    close_to(EwmaVariance(0, 1).push(2), 4);

    Garch11 g(0.00001L, 0.1L, 0.8L, 0.0001L);
    close_to(g.long_run_variance(), 0.0001L);
    close_to(g.push(0.02L), 0.00013L);
    close_to(g.forecast(2), 0.000127L);
    close_to(g.forecast(10000), g.long_run_variance());
    close_to(g.forecast(), 0.00013L);
    close_to(g.push(0), 0.000114L);
    rejects([&] { g.push(std::numeric_limits<Real>::max()); });
    close_to(g.variance(), 0.000114L);
    rejects([&] { g.forecast(0); });
    rejects([] { Garch11 x(1, 0.5L, 0.5L, 0); });
    rejects([] { Garch11 x(1, -1, 0, 0); });
    rejects([] { Garch11 x(1, 0, 0, -1); });
    rejects([] { Garch11 x(0, 0, 0, 1); });
    close_to(Garch11(2, 0, 0, 5).forecast(2), 2);

    Ar1 ar;
    assert(!ar.push(10) && !ar.push(6));
    ar.push(4);
    auto fit = ar.push(3);
    assert(fit && ar.pairs() == 3);
    close_to(fit->intercept, 1);
    close_to(fit->phi, 0.5L);
    close_to(fit->predict(3), 2.5L);
    close_to(*fit->half_life(), 1);
    rejects([&] { ar.push(std::numeric_limits<Real>::infinity()); });
    assert(ar.pairs() == 3);
    Ar1 constant;
    for (int i = 0; i < 10; ++i) assert(!constant.push(5));
    for (Real phi : {-0.5L, 0.0L, 1.0L, 1.2L}) {
        Ar1Fit other{0, phi};
        assert(!other.half_life());
    }
}

static void factors() {
    const std::vector<Real> x{4, -1, 4, 0, -1};
    const std::vector<Real> tied{4.5L, 1.5L, 4.5L, 3, 1.5L};
    assert(average_ranks(x) == tied);
    assert(average_ranks({}).empty());
    assert(average_ranks({-0.0L, 0.0L}) == std::vector<Real>({1.5L, 1.5L}));
    assert(rank_weights(x, 2) == std::vector<Real>({0.5L, -0.5L, 0.5L, 0, -0.5L}));
    assert(rank_weights({1,1}) == std::vector<Real>({0,0}));
    assert(rank_weights({1,2}, 0) == std::vector<Real>({0,0}));
    rejects([] { rank_weights({1,2}, -1); });
    rejects([] { average_ranks({std::numeric_limits<Real>::quiet_NaN()}); });
    rejects([] { rank_ic({1}, {1,2}); });
    rejects([] { pearson_ic({1}, {std::numeric_limits<Real>::infinity()}); });
    assert(!rank_ic({}, {}));
    assert(!rank_ic({1}, {1}));
    assert(!rank_ic({1,2}, {0,0}));
    assert(!pearson_ic({0,0}, {1,2}));

    // Tied scores and returns have different tie groups.
    close_to(*rank_ic({1,1,3}, {1,2,2}), 0.5L);
    close_to(*rank_ic({3,1,1}, {2,1,2}), 0.5L);
    close_to(*rank_ic({1,1,3}, {5,5,1}), -1);
    close_to(*rank_ic({4,1,7}, {16,1,49}), 1);
    close_to(*rank_ic({1,2,3,4,5}, {2,1,3,4,5}), 0.9L);
    const Real max = std::numeric_limits<Real>::max();
    close_to(*pearson_ic({-max,0,max}, {1,0,-1}), -1);
    const Real below = std::nextafter(max, 0.0L);
    close_to(*pearson_ic({below,max}, {1,2}), 1);
    close_to(*pearson_ic({1,2,3}, {1,3,2}), 0.5L);

    std::mt19937 random(704);
    for (int n = 2; n <= 64; ++n) {
        std::vector<Real> a(n);
        for (auto& value : a) value = random() % 7;
        auto ranks = average_ranks(a);
        auto weights = rank_weights(a);
        Real net = 0, gross = 0;
        for (int i = 0; i < n; ++i) {
            Real rank = 1;
            for (int j = 0; j < n; ++j) {
                if (a[j] < a[i]) rank += 1;
                if (a[j] == a[i] && j != i) rank += 0.5L;
            }
            close_to(ranks[i], rank);
            net += weights[i];
            gross += std::abs(weights[i]);
        }
        close_to(net, 0);
        close_to(gross, rank_ic(a, a) ? 1 : 0);
    }
}

static void costs() {
    const CostModel model{10, 20, 5, 20};
    const auto buy = trade_cost(10000, model, 40000);
    close_to(buy.fee, 10);
    close_to(buy.slippage, 5);
    close_to(buy.impact, 10);
    close_to(buy.total(), 25);
    close_to(buy.cash_change(), -10025);
    const auto sell = trade_cost(-10000, model, 40000);
    close_to(sell.total(), 35);
    close_to(sell.cash_change(), 9965);
    close_to(trade_cost(40000, model, 40000).impact, 80);
    close_to(trade_cost(0, model, 40000).total(), 0);
    close_to(trade_cost(100, {0, 10, 5, 0}).cash_change(), -100.05L);
    rejects([&] { trade_cost(42, model); });
    rejects([&] { trade_cost(42, model, 0); });
    rejects([] { trade_cost(42, {0,-1,0,0}); });
    rejects([] { trade_cost(42, {0,0,0,-1}, 100); });
    rejects([] { trade_cost(std::numeric_limits<Real>::infinity(), {}); });
    rejects([] { trade_cost(0, {0,0,std::numeric_limits<Real>::quiet_NaN(),0}); });

    assert(cash_order(100, 100, 10025, 0, model, 40000, 10) == 100);
    assert(cash_order(100, 100, 10020, 0, model, 40000, 10) == 90);
    assert(cash_order(-100, 100, 0, 37, model, 40000, 10) == -30);
    assert(cash_order(-10, 100, 1000, 0, {}) == 0);
    assert(cash_order(0, 100, 1000, 10, {}) == 0);
    const Units max = std::numeric_limits<Units>::max();
    assert(cash_order(max, 2, 20, 1, {}) == 10);
    assert(cash_order(-max, 2, 20, max, {}) == -max);
    rejects([] { cash_order(-1, 100, 1, -1, {}); });
    rejects([] { cash_order(0, 100, 1, 1, {}, std::nullopt, 0); });
    rejects([] { cash_order(std::numeric_limits<Units>::min(), 1, 1, 1, {}); });
    rejects([&] { cash_order(0, 100, 1, 1, model); });

    // Compare the binary search to exhaustive whole-lot funding checks,
    // including a high-impact stress where sale costs can exceed proceeds.
    for (Real impact : {0.0L, 80.0L, 20000.0L})
        for (int lot : {1, 2, 7})
            for (int sign : {-1, 1})
                for (int cash = 0; cash < 400; cash += 7) {
                    const CostModel test{5, 10, 2, impact};
                    Units expected = 0;
                    for (int q = lot; q <= (sign < 0 ? 21 : 33); q += lot)
                        if (trade_cost(10 * q * sign, test, 300).cash_change() >= -cash)
                            expected = q * sign;
                    assert(cash_order(33 * sign, 10, cash, 21, test, 300, lot) == expected);
                }
}

static void metrics() {
    Performance p(100);
    assert(!p.sharpe());
    close_to(p.push(110), 0.1L);
    assert(!p.sharpe());
    close_to(p.push(88), -0.2L);
    close_to(p.total_return(), -0.12L);
    close_to(p.volatility(), std::sqrt(0.045L));
    close_to(*p.sharpe(4, 0.01L), -0.12L / std::sqrt(0.045L));
    close_to(p.drawdown(), 0.2L);
    p.push(120);
    close_to(p.max_drawdown(), 0.2L);
    assert(p.drawdown() == 0);
    rejects([&] { p.push(0); });
    assert(p.count() == 3);
}

int main() {
    windows();
    signals();
    execution();
    quoting();
    quote_limits();
    exact_edges();
    passive();
    games();
    forecasts();
    factors();
    costs();
    metrics();
    std::cout << "apthq C++ tests passed\n";
}
