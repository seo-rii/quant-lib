# C++ 실시간 계산 도구

[English](cpp.en.md) · [헤더](../cpp/apthq.hpp) · [예제](../cpp/example.cpp) · [테스트](../cpp/test.cpp)

종목별로 객체를 하나씩 만들고 시간 순서대로 관측값을 전달합니다. 모든 계산은 로컬에서 수행하며 C++17 표준 라이브러리만 사용합니다. [APTH 참가 환경](https://apth.kr/environment#languages)과 [대회 규칙](https://apth.kr/rules#workspace)을 읽고, 문제별 허용 언어, 파일 크기, 수치 정밀도, 거래 제약과 입출력을 확인하세요. 헤더의 출처 주석을 보존하고 실제로 가져온 코드와 활용한 자료의 출처 및 접근 경위를 추가하세요.

## 저장소 루트에서 실행하기

```sh
mkdir -p build
g++ -O2 -std=gnu++17 cpp/test.cpp -o build/test
./build/test
g++ -O2 -std=gnu++17 cpp/example.cpp -o build/example
printf '10 11 12 13 12 10\n' | ./build/example
python3 -m apthq bundle cpp/example.cpp -o build/main.cpp
g++ -O2 -std=gnu++17 build/main.cpp -o build/main
printf '10 11 12 13 12 10\n' | ./build/main
```

두 예제 모두 한 줄에 한 개씩 `0 0 0 1 1 -1`을 출력합니다. 처음 세 가격으로 범위를 만들고 13에서 매수 포지션으로 전환합니다. 12에서 유지하고 10에서 매도 포지션으로 바꿉니다. 예제는 EOF까지 읽습니다. 상호작용형 문제라면 턴마다 지정된 형식으로 응답하고 필요할 때 출력을 비우세요. 다른 소스를 한 파일로 묶으려면 `#include "apthq.hpp"`를 한 줄에 그대로 넣으세요.

## 이벤트 루프 만들기

아래 예제는 네 번째 종가에서 매수를 결정합니다. 다음 시점에는 102 이하로 5개만 살 수 있어 마지막 시점에 나머지 5개를 체결합니다. 모의 호가를 새로 관측한 호가로 교체하고 문제의 실제 체결 규칙을 적용하세요. 컴파일할 때 `g++ -std=gnu++17 -Icpp` 뒤에 파일 이름을 붙이세요.

```cpp
#include "apthq.hpp"
#include <cassert>

int main() {
    using namespace apthq;
    Breakout strategy(3);
    Ledger account(10000);
    Performance perf(account.cash());
    Units pending = 0;
    for (Real close : {97, 98, 99, 100, 101, 102}) {
        // 이번 구간 시작 시점의 가상 매도 호가입니다. 직전 종가의 판단을 사용합니다.
        const std::vector<Level> asks{{101, 2}, {102, 3}, {103, 50}};
        if (pending > 0) account.apply(sweep(asks, pending, 102, 10));
        perf.push(account.equity(close));
        const Units goal = 10 * std::max(0, strategy.push(close));
        pending = target_order(account.position(), goal, 10, 10);
        // 이 예제는 매수만 모의 실행합니다. 매도할 때는 매수 호가를 추가하세요.
    }
    assert(account.position() == 10 && perf.count() == 6);
    assert(std::abs(account.equity(102) - 10002.984L) < 1e-9L);
}
```

한 번에 체결되는 금액은 `2 × 101 + 3 × 102 = 508`이고 수수료율 10bp에 수수료는 0.508입니다. 마지막 평가액에는 보유 수량을 종가로 평가한 금액이 들어갑니다. 청산이 필수라면 남은 매수 호가에 매도하고 수수료도 반영하세요.

## 지표와 신호

각 이름 앞에 `apthq::`를 붙입니다. `Real`은 `long double`입니다. 음수를 지원한다고 명시한 경우 외에는 유한한 양의 가격을 넣습니다. 잘못된 인자는 `std::invalid_argument` 예외를 발생시킵니다. 독립적인 시뮬레이션을 시작할 때 객체를 새로 만드세요.

| 객체 | 호출 방법과 해석 |
| --- | --- |
| `Window(n)` | `push(x)`로 부호 있는 관측값을 최대 n개 보관합니다. `ready()`는 창이 찼는지 알려 줍니다. `size()`, `mean()`, `low()`, `high()`, 모집단 표준편차 `sd()`, 표본 표준편차 `sd(true)`를 제공합니다. 빈 창의 통계량 조회는 예외가 발생합니다. 관측값 한 개의 편차는 0입니다. `z(x)`는 (x − 평균) / 모집단 표준편차이며 표준편차가 0이면 0을 반환합니다. 현재 값을 제외하려면 추가 전에 조회하세요. |
| `Ema(span)` | `push(x)`는 음수도 받습니다. 첫 관측값을 초깃값으로 삼고 이후 α = 2 / (span + 1)을 사용합니다. |
| `Vwap` | `push(price, volume)`은 누적 [거래량 가중 평균 가격](https://ibkrcampus.com/campus/glossary-terms/volume-weighted-average-price-vwap/)을 optional로 반환합니다. 거래량 0이면 그대로 두고, 첫 거래 전에는 값이 없습니다. `volume()`으로 누적 거래량을 확인하고 거래 세션마다 초기화하세요. |
| `Momentum(lag)` | `push(p)`는 lag개 전 가격과 현재 가격 차이의 부호를 반환합니다. 첫 신호는 lag + 1번째부터 가능합니다. [시계열 모멘텀](https://www.aqr.com/insights/datasets/time-series-momentum-original-paper-data)에서 착안했습니다. |
| `Trend(fast, slow, band_bps=0)` | `push(p)`는 slow개부터 두 EMA를 비교합니다. 느린 EMA를 기준으로 ±band_bps / 10000 이내면 0입니다. fast < slow여야 합니다. |
| `Breakout(n)` | `push(p)`는 [돈치안 채널](https://chartschool.stockcharts.com/table-of-contents/technical-indicators-and-overlays/technical-overlays/price-channels)의 기준 시점을 종가에 적용해 직전 n개 종가와 비교합니다. 최고가를 초과하면 +1, 최저가 미만이면 −1, 그 외에는 이전 목표를 유지합니다. |
| `Reversion(n, entry=2, exit=0.5)` | `push(x)`는 부호 있는 스프레드나 가격을 받습니다. [표준편차 밴드](https://chartschool.stockcharts.com/table-of-contents/technical-indicators-and-overlays/technical-overlays/bollinger-bands)를 응용해 직전 n개(n ≥ 2)로 z를 계산합니다. z ≥ entry에서 매도, z ≤ −entry에서 매수합니다. 매도 포지션은 z ≤ exit, 매수 포지션은 z ≥ −exit에서 청산합니다. 반대 방향 진입을 우선합니다. 0 ≤ exit < entry가 필요합니다. |
| `VolTarget(n, target, cap=1)` | `push(p, signal)`은 현재 수익률을 포함한 최근 n개(n ≥ 2) 단순수익률을 사용합니다. [−1, 1] 범위의 신호에 min(cap, target / 표본 표준편차)를 곱합니다. target은 **한 구간의** 목표 변동성을 소수로 넣습니다. 자료가 부족하거나 표준편차가 0이면 0입니다. [Moreira와 Muir](https://www.nber.org/papers/w22208)의 위험 조절 아이디어를 참고해 여기서는 표준편차의 역수를 씁니다. |

방향 신호는 −1, 0, +1이며 준비 구간에는 0입니다. 여러 전략을 혼합하려면 각 전략에 동일한 관측값을 한 번씩만 넣고 출력 평균에 `VolTarget`을 한 번 적용합니다. 예를 들어 `risk.push(p, (trend.push(p) + breakout.push(p)) / 2.0L)`로 계산합니다. Python 실험을 옮길 때는 C++ 버전의 기본 인자, 준비 구간, 배율과 청산 조건이 일치하는지 확인하세요.

`Window`는 통계량과 극값을 저장하는 스택 두 개로 구현했습니다. 갱신은 분할 상환 O(1)이며 가끔 스택 사이에 원소를 옮길 때 O(n)이 걸립니다. 조회는 O(1)입니다. 이동 창 전략과 모멘텀은 공간 O(n), EMA·Trend·VWAP·Ledger·Performance는 O(1)입니다. 종목이 많다면 메모리 제한을 확인하세요.

## 호가와 위험 관리

- `Units`는 부호 있는 64비트 정수입니다. `Level{ticks, size}`는 두 필드 모두 양수입니다. 먼저 가격을 정수 틱으로 변환하세요. 잔액 단위는 틱 × 수량으로 통일하고 계약 승수는 별도로 반영합니다. `Real`은 부동소수점 연산을 사용합니다. 문제의 정수 반올림 규칙은 직접 적용하세요.
- `Quote q({99,30},{101,10})`는 매수 호가가 매도 호가보다 낮아야 합니다. `bid()`와 `ask()`로 각 호가를 조회합니다. 예제에서 `spread() = 2`, `mid() = 100`, [호가 잔량 불균형](https://arxiv.org/abs/1512.03492)은 `imbalance() = (30−10)/(30+10) = 0.5`입니다. `weighted_mid() = mid + spread × imbalance / 2 = 100.5`는 최우선 호가만 반영한 추정치입니다.
- `order_flow(prev, now)`는 이벤트 하나의 [주문 흐름 불균형](https://arxiv.org/abs/1011.6402)을 반환합니다. 가격이 그대로면 매수 잔량 변화에서 매도 잔량 변화를 뺍니다. 매수 가격이 오르면 새 잔량을 더하고 내리면 이전 잔량을 뺍니다. 매도는 반대로 계산합니다. 연속된 이벤트의 값을 합산하세요. 관측 간격이 멀면 중간 이벤트를 놓칠 수 있습니다.
- `target_order(current, desired, position_cap, order_cap, lot=1)`는 목표 보유량을 ±position_cap으로 제한하고, 주문량을 order_cap 이하에서 lot 단위로 0에 가깝게 줄여 부호 있는 수량을 반환합니다. 현재 보유량은 한도 안에 있어야 합니다. 미체결 주문, 잔고, 공매도 제약은 별도로 반영합니다.
- `sweep(levels, quantity, limit=std::nullopt, fee_bps=0)`은 즉시 체결 후 잔량 취소 주문을 모의 실행합니다. 매수(+)에는 오름차순 매도 호가, 매도(−)에는 내림차순 매수 호가를 사용합니다. 가격 중복을 허용하지 않으며 지정가와 같은 가격도 체결됩니다. 수량이 0이 아니면 전체 호가를 검증하므로 O(호가 수)입니다. 64비트 정수 최솟값은 거부합니다. 호가 배열은 바뀌지 않으므로 소진한 물량을 중복 사용하지 마세요. 대기 순서, 취소, 시장 충격, 지연과 수수료 반올림은 문제에 맞게 구현하세요.
- `Fill`에는 부호 있는 체결 수량 `quantity`, 절댓값 기준 거래 대금 `notional`, 수수료 `fee`가 있습니다. `vwap()`은 미체결 시 0, `cash_change()`는 수수료를 반영한 현금 변동액입니다. 단일 종목용 `Ledger(cash, position=0)`는 `apply(fill)`, `position()`, `cash()`, `equity(mark)`를 제공하며 차입을 제한하지 않습니다.
- `Performance(initial)`에는 양의 초기 평가액을 넣습니다. 같은 간격으로 `push(equity)`에 양의 평가액을 넣으면 단순수익률을 반환합니다. 관측 수 `count()`, 누적수익률 `total_return()`, 양의 비율로 표현한 낙폭 `drawdown()`과 최대 낙폭 `max_drawdown()`, 구간별 표본 표준편차 `volatility()`를 조회합니다. 파산 처리는 호출 측에서 담당합니다. `sharpe(periods=1, rf_per_period=0)`은 optional [샤프 비율](https://web.stanford.edu/~wfsharpe/art/sr/sr.htm)을 반환하며 변동성이 0이면 값이 없습니다. 계산식은 (평균 수익률 − 구간별 고정 기준 수익률) × √periods / 표본 표준편차입니다. 연율화는 수익률의 자기상관이 충분히 작고 연간 동일 길이 구간 수를 아는 경우에 사용하세요. 시간 단위가 불명확하면 periods를 1로 둡니다.
