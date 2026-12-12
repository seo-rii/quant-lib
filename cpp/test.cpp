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

    rejects([] { Window x(0); });
    rejects([] { Momentum x(-1); });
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
    metrics();
    std::cout << "apthq C++ tests passed\n";
}
