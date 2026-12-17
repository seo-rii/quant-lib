// Reads whitespace-separated commands on stdin and prints one line per command.
// tests/test_cpp_parity.py feeds the same inputs to the Python package.
#include "apthq.hpp"

#include <iomanip>
#include <iostream>
#include <string>

using namespace apthq;

static std::vector<Level> levels(int n) {
    std::vector<Level> out(n);
    for (auto& level : out) std::cin >> level.ticks >> level.size;
    return out;
}

static std::vector<Real> series() {
    int n;
    std::cin >> n;
    std::vector<Real> out(n);
    for (auto& x : out) std::cin >> x;
    return out;
}

int main() {
    std::cout << std::setprecision(17);
    std::string command;
    while (std::cin >> command) {
        if (command == "ema") {
            int span;
            std::cin >> span;
            SeededEma ema(span);
            for (Real x : series()) {
                const auto value = ema.push(x);
                if (value) std::cout << *value << ' ';
                else std::cout << "none ";
            }
        } else if (command == "momentum") {
            int lag;
            Real threshold;
            std::cin >> lag >> threshold;
            Momentum signal(lag, threshold);
            for (Real x : series()) std::cout << signal.push(x) << ' ';
        } else if (command == "reversion") {
            int width, current;
            Real entry, exit;
            std::cin >> width >> entry >> exit >> current;
            Reversion signal(width, entry, exit, current != 0);
            for (Real x : series()) std::cout << signal.push(x) << ' ';
        } else if (command == "fair") {
            int nb, na;
            Units least;
            std::cin >> nb >> na >> least;
            const auto bids = levels(nb), asks = levels(na);
            const auto f = fair_value(bids, asks, least);
            std::cout << f.mid << ' ' << f.weighted_mid << ' ' << f.wall_bid << ' '
                      << f.wall_ask << ' ' << f.wall_mid << ' ';
            if (f.filtered_mid) std::cout << *f.filtered_mid;
            else std::cout << "none";
        } else if (command == "plan") {
            int nb, na;
            Real fair;
            Units position, limit, clear, size;
            QuoteRule rule;
            std::cin >> nb >> na >> fair >> position >> limit >> rule.take_edge
                     >> rule.make_edge >> rule.skew >> clear >> size;
            if (clear >= 0) rule.clear = clear;
            if (size >= 0) rule.quote_size = size;
            const auto bids = levels(nb), asks = levels(na);
            const auto plan = quote_plan(bids, asks, fair, position, limit, rule);
            std::cout << plan.reference << ' ' << plan.buy_quantity << ' '
                      << plan.sell_quantity;
            for (const auto& o : plan.orders)
                std::cout << ' ' << (o.buy ? "buy" : "sell") << ' ' << static_cast<int>(o.kind)
                          << ' ' << o.ticks << ' ' << o.quantity;
        } else {
            return 2;
        }
        std::cout << '\n';
    }
}
