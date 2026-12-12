// Local demonstration only. Replace I/O and constraints for the given problem.
// Uses pre-event cpp/apthq.hpp from https://github.com/seo-rii/apth-quant
// via a local clone. Add actual access details and any other sources used.
#include "apthq.hpp"
#include <iostream>

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    apthq::Breakout breakout(3);
    apthq::Real close;
    while (std::cin >> close) {
        if (!std::isfinite(close) || close <= 0) return 1;
        // Target after this close. No assumption of a fill at this close.
        std::cout << breakout.push(close) << '\n';
    }
    return std::cin.eof() ? 0 : 1;
}
