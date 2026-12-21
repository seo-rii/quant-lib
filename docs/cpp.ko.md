# C++ 실시간 계산 도구

[English](cpp.en.md) · [헤더](../cpp/apthq.hpp) · [예제](../cpp/example.cpp) · [테스트](../cpp/test.cpp)

종목별로 객체를 하나씩 만들고 시간 순서대로 관측값을 전달합니다. 모든 계산은 로컬에서 수행하며 C++17 표준 라이브러리만 사용합니다. 시세 데이터를 연결하기 전에 가격 단위, 수치 정밀도, 보유 한도와 메시지 형식을 확인하세요.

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

두 예제 모두 한 줄에 한 개씩 `0 0 0 1 1 -1`을 출력합니다. 처음 세 가격으로 범위를 만들고 13에서 매수 포지션으로 전환합니다. 12에서 유지하고 10에서 매도 포지션으로 바꿉니다. 예제는 EOF까지 읽습니다. 송신자가 응답을 기다렸다가 다음 관측값을 보내는 방식이라면 응답할 때마다 출력 버퍼를 비우세요. 다른 소스를 한 파일로 묶으려면 `#include "apthq.hpp"`를 한 줄에 그대로 넣으세요.

## 이벤트 루프 만들기

아래 예제는 네 번째 종가에서 매수를 결정합니다. 다음 시점에는 102 이하로 5개만 살 수 있어 마지막 시점에 나머지 5개를 체결합니다. 과거 데이터를 재생할 때는 각 시점에 관측할 수 있었던 호가 잔량을 쓰고 해당 거래소의 체결 규칙을 반영하세요. 컴파일할 때 `g++ -std=gnu++17 -Icpp` 뒤에 파일 이름을 붙이세요.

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

한 번에 체결되는 금액은 `2 × 101 + 3 × 102 = 508`이고 수수료율 10bp에 수수료는 0.508입니다. 마지막 평가액에는 보유 수량을 종가로 평가한 금액이 들어갑니다. 청산 가치를 구하려면 남은 매수 호가에 매도하고 수수료도 반영하세요.

## 지표와 신호

각 이름 앞에 `apthq::`를 붙입니다. `Real`은 `long double`입니다. 음수를 지원한다고 명시한 경우 외에는 유한한 양의 가격을 넣습니다. 잘못된 인자는 `std::invalid_argument` 예외를 발생시킵니다. 독립적인 시뮬레이션을 시작할 때 객체를 새로 만드세요.

| 객체 | 호출 방법과 해석 |
| --- | --- |
| `Window(n)` | `push(x)`로 부호 있는 관측값을 최대 n개 보관합니다. `ready()`는 창이 찼는지 알려 줍니다. `size()`, `mean()`, `low()`, `high()`, 모집단 표준편차 `sd()`, 표본 표준편차 `sd(true)`를 제공합니다. 빈 창의 통계량 조회는 예외가 발생합니다. 관측값 한 개의 편차는 0입니다. `z(x)`는 (x − 평균) / 모집단 표준편차이며 표준편차가 0이면 0을 반환합니다. 현재 값을 제외하려면 추가 전에 조회하세요. |
| `Ema(span)` | `push(x)`는 음수도 받습니다. 첫 관측값을 초깃값으로 삼고 이후 α = 2 / (span + 1)을 사용합니다. |
| `SeededEma(span)` | Python `ema`와 같은 규약입니다. 처음 span개의 산술평균을 초깃값으로 삼고 그 전에는 빈 optional을 반환합니다. |
| `Vwap` | `push(price, volume)`은 누적 [거래량 가중 평균 가격](https://ibkrcampus.com/campus/glossary-terms/volume-weighted-average-price-vwap/)을 optional로 반환합니다. 거래량 0이면 그대로 두고, 첫 거래 전에는 값이 없습니다. `volume()`으로 누적 거래량을 확인하고 거래 세션마다 초기화하세요. |
| `Momentum(lag, threshold=0)` | `push(p)`는 lag개 전 가격과 현재 가격 차이의 부호를 반환합니다. 변화율 절댓값이 threshold 이하이면 0입니다. Python `momentum`과 같습니다. 첫 신호는 lag + 1번째부터 가능합니다. [시계열 모멘텀](https://www.aqr.com/insights/datasets/time-series-momentum-original-paper-data)에서 착안했습니다. |
| `Trend(fast, slow, band_bps=0)` | `push(p)`는 slow개부터 두 EMA를 비교합니다. 느린 EMA를 기준으로 ±band_bps / 10000 이내면 0입니다. fast < slow여야 합니다. |
| `Breakout(n)` | `push(p)`는 [돈치안 채널](https://chartschool.stockcharts.com/table-of-contents/technical-indicators-and-overlays/technical-overlays/price-channels)의 기준 시점을 종가에 적용해 직전 n개 종가와 비교합니다. 최고가를 초과하면 +1, 최저가 미만이면 −1, 그 외에는 이전 목표를 유지합니다. |
| `Reversion(n, entry=2, exit=0.5, include_current=false)` | `push(x)`는 부호 있는 스프레드나 가격을 받습니다. `include_current=true`이면 Python `reversion`처럼 현재 값을 포함한 n개로 z를 계산합니다. 기본값은 아래와 같습니다. [표준편차 밴드](https://chartschool.stockcharts.com/table-of-contents/technical-indicators-and-overlays/technical-overlays/bollinger-bands)를 응용해 직전 n개(n ≥ 2)로 z를 계산합니다. z ≥ entry에서 매도, z ≤ −entry에서 매수합니다. 매도 포지션은 z ≤ exit, 매수 포지션은 z ≥ −exit에서 청산합니다. 반대 방향 진입을 우선합니다. 0 ≤ exit < entry가 필요합니다. |
| `VolTarget(n, target, cap=1)` | `push(p, signal)`은 현재 수익률을 포함한 최근 n개(n ≥ 2) 단순수익률을 사용합니다. [−1, 1] 범위의 신호에 min(cap, target / 표본 표준편차)를 곱합니다. target은 **한 구간의** 목표 변동성을 소수로 넣습니다. 자료가 부족하거나 표준편차가 0이면 0입니다. [Moreira와 Muir](https://www.nber.org/papers/w22208)의 위험 조절 아이디어를 참고해 여기서는 표준편차의 역수를 씁니다. |

방향 신호는 −1, 0, +1이며 준비 구간에는 0입니다. 여러 전략을 혼합하려면 각 전략에 동일한 관측값을 한 번씩만 넣고 출력 평균에 `VolTarget`을 한 번 적용합니다. 예를 들어 `risk.push(p, (trend.push(p) + breakout.push(p)) / 2.0L)`로 계산합니다. Python 실험을 옮길 때는 C++ 버전의 기본 인자, 준비 구간, 배율과 청산 조건이 일치하는지 확인하세요.

`Window`는 통계량과 극값을 저장하는 스택 두 개로 구현했습니다. 갱신은 분할 상환 O(1)이며 가끔 스택 사이에 원소를 옮길 때 O(n)이 걸립니다. 조회는 O(1)입니다. 이동 창 전략과 모멘텀은 공간 O(n), EMA·Trend·VWAP·Ledger·Performance는 O(1)입니다. 종목이 많다면 메모리 제한을 확인하세요.

## 호가와 위험 관리

- `Units`는 부호 있는 64비트 정수입니다. `Level{ticks, size}`는 두 필드 모두 양수입니다. 먼저 가격을 정수 틱으로 변환하세요. 잔액 단위는 틱 × 수량으로 통일하고 계약 승수는 별도로 반영합니다. `Real`은 부동소수점 연산을 사용합니다. 정수 반올림 규칙은 별도로 적용하세요.
- `Quote q({99,30},{101,10})`는 매수 호가가 매도 호가보다 낮아야 합니다. `bid()`와 `ask()`로 각 호가를 조회합니다. 예제에서 `spread() = 2`, `mid() = 100`, [호가 잔량 불균형](https://arxiv.org/abs/1512.03492)은 `imbalance() = (30−10)/(30+10) = 0.5`입니다. `weighted_mid() = mid + spread × imbalance / 2 = 100.5`는 최우선 호가만 반영한 추정치입니다.
- `order_flow(prev, now)`는 이벤트 하나의 [주문 흐름 불균형](https://arxiv.org/abs/1011.6402)을 반환합니다. 가격이 그대로면 매수 잔량 변화에서 매도 잔량 변화를 뺍니다. 매수 가격이 오르면 새 잔량을 더하고 내리면 이전 잔량을 뺍니다. 매도는 반대로 계산합니다. 연속된 이벤트의 값을 합산하세요. 관측 간격이 멀면 중간 이벤트를 놓칠 수 있습니다.
- `target_order(current, desired, position_cap, order_cap, lot=1)`는 목표 보유량을 ±position_cap으로 제한하고, 주문량을 order_cap 이하에서 lot 단위로 0에 가깝게 줄여 부호 있는 수량을 반환합니다. 현재 보유량은 한도 안에 있어야 합니다. 미체결 주문, 잔고, 공매도 제약은 별도로 반영합니다.
- `fair_value(bids, asks, min_units=1)`은 최우선부터 나열한 두 호가 목록에서 `mid`, `weighted_mid`, 잔량이 가장 큰 호가의 `wall_bid`·`wall_ask`·`wall_mid`, 잔량이 min_units 이상인 최우선 호가의 `filtered_mid`(optional)를 반환합니다. `quote_plan(bids, asks, fair, position, limit, rule)`은 Python `quote_plan`을 틱 1로 옮긴 것입니다. `QuoteRule{take_edge=0, make_edge=1, skew=0, clear, quote_size}`를 받고 `QuotePlan{reference, orders, bid, ask, buy_quantity, sell_quantity}`를 반환합니다. 주문은 `PlanOrder{buy, kind, ticks, quantity}`이고 `kind`는 `OrderKind::take`, `clear`, `make`입니다. 순서와 규칙은 [Python 설명](calculators.ko.md)과 같습니다. 공정가와 간격은 `long double`이므로 정확히 표현되는 값(정수, 0.5, 0.125 등)을 쓰세요. Python은 십진수로 계산하므로 0.1 같은 값에서 경계 결과가 달라질 수 있습니다.
  - 주문 가능 수량은 `INT64_MAX`를 넘을 수 있습니다. 빈 호가창에서 `fair=100`, `position=1`, `limit=INT64_MAX`, `quote_size=1`이면 99에 매수 1개, 101에 매도 1개를 냅니다. 최종 호가나 매수·매도 중 한쪽의 주문 수량 합계가 `INT64_MAX`를 넘거나 기준가 또는 반올림 전 호가가 유한하지 않으면 `quote_plan`은 `std::invalid_argument` 예외를 던집니다.
- `sweep(levels, quantity, limit=std::nullopt, fee_bps=0)`은 즉시 체결 후 잔량 취소 주문을 모의 실행합니다. 매수(+)에는 오름차순 매도 호가, 매도(−)에는 내림차순 매수 호가를 사용합니다. 가격 중복을 허용하지 않으며 지정가와 같은 가격도 체결됩니다. 수량이 0이 아니면 전체 호가를 검증하므로 O(호가 수)입니다. 64비트 정수 최솟값은 거부합니다. 호가 배열은 바뀌지 않으므로 소진한 물량을 중복 사용하지 마세요. 대기 순서, 취소, 시장 충격, 지연과 수수료 반올림은 거래소에 맞게 별도로 구현하세요.
- `Fill`에는 부호 있는 체결 수량 `quantity`, 절댓값 기준 거래 대금 `notional`, 수수료 `fee`가 있습니다. `vwap()`은 미체결 시 0, `cash_change()`는 수수료를 반영한 현금 변동액입니다. 단일 종목용 `Ledger(cash, position=0)`는 `apply(fill)`, `position()`, `cash()`, `equity(mark)`를 제공하며 차입을 제한하지 않습니다.
- `Performance(initial)`에는 양의 초기 평가액을 넣습니다. 같은 간격으로 `push(equity)`에 양의 평가액을 넣으면 단순수익률을 반환합니다. 관측 수 `count()`, 누적수익률 `total_return()`, 양의 비율로 표현한 낙폭 `drawdown()`과 최대 낙폭 `max_drawdown()`, 구간별 표본 표준편차 `volatility()`를 조회합니다. 파산 처리는 호출 측에서 담당합니다. `sharpe(periods=1, rf_per_period=0)`은 optional [샤프 비율](https://web.stanford.edu/~wfsharpe/art/sr/sr.htm)을 반환하며 변동성이 0이면 값이 없습니다. 계산식은 (평균 수익률 − 구간별 고정 기준 수익률) × √periods / 표본 표준편차입니다. 연율화는 수익률의 자기상관이 충분히 작고 연간 동일 길이 구간 수를 아는 경우에 사용하세요. 시간 단위가 불명확하면 periods를 1로 둡니다.

## 가격·시간 우선순위에 따른 지정가 체결

로컬에서 열람한 강의 자료 `kaist/lect/docs/quant/15_order_book_and_market_making.md`의 3절과 6절을 참고해 선입선출 대기열을 근사합니다. 주문당 메모리와 이벤트별 처리 시간은 O(1)입니다. 아래 예제에서 100틱에 매수 5개를 올릴 때 앞에 8개가 있습니다. 이후 취소와 거래로 선행 잔량을 소진하고 2개가 체결되면 나머지 3개를 취소합니다.

```cpp
#include "apthq.hpp"
#include <cassert>

int main() {
    using namespace apthq;
    Ledger account(1000);
    if (!can_post(account.position(), 0, 0, 5, 10)) return 1;
    PassiveOrder bid(100, 5, 8, 10);
    bid.book_cancel(100, 4, 0.5L);
    Fill f = bid.trade(100, -8);
    account.apply(f);
    assert(f.quantity == 2 && bid.remaining() == 3);
    bid.cancel();
    assert(markout(f, 99) == -1);
}
```

1. 주문 전에 `can_post(position, bids, asks, quantity, cap)`을 호출합니다. 매수·매도 미체결 수량은 취소 승인 대기분을 포함해 각각 0 이상으로 넣습니다. 양쪽을 독립적으로 전량 체결한다고 가정해 한도를 확인하며 수량 0은 거부합니다. 잔고, 자전거래, 주문 제한, 즉시 체결 가능성은 별도로 검사하세요.
2. 접수 시 `PassiveOrder(ticks, quantity, ahead, fee_bps=0)`를 생성합니다. 양수는 매수, 음수는 매도입니다. 같은 가격에 이미 있던 수량을 ahead로 넣습니다. 뒤늦게 도착한 주문은 뒤에 섭니다. `ticks()`, 부호 있는 `remaining()`, 추정 선행 잔량 `ahead()`를 조회할 수 있습니다. 이벤트는 거래소 순서대로 넣으세요.
3. `book_cancel(ticks, quantity, rho=0)`은 같은 가격과 방향에서 타인이 취소한 수량 중 ρ ∈ [0, 1]만큼을 앞에서 차감합니다. 매수 취소는 양수, 매도 취소는 음수입니다. ρ를 0과 1로 각각 시뮬레이션해 민감도를 비교하세요. 취소만으로 체결되지는 않습니다. 자신의 주문을 일부 줄인 사실이 확정되면 `cancel(size)`, 전체를 취소했으면 `cancel()`을 호출합니다. 가격을 변경하면 새로 줄을 섭니다.
4. `trade(ticks, aggressor)`에는 해당 가격의 실제 거래량을 넣습니다. 매수 주도 거래는 양수, 매도 주도 거래는 음수입니다. 반대편의 거래만 대기열을 소진합니다. 기본값에서는 취소 이벤트마다 ρ × 취소량 절댓값을 내림하여 현재 선행 잔량까지만 차감합니다. 지정가 주문에 음수 fee_bps를 주면 Ledger 잔고에 리베이트가 반영됩니다. 반환된 `Fill`은 한 번만 반영하세요. 같은 가격의 여러 주문에 동일한 거래량을 중복 사용하지 마세요. 호가 도달, 봉의 고저가, 호가 소멸만으로 거래 여부를 알 수 없습니다.
5. 체결 수량이 있을 때 `markout(fill, future_mid)`은 단위당 수수료 차감 전 틱 손익을 방향에 맞춰 반환합니다. 체결 시점 중간가로 계산하면 스프레드 확보분이며 이후 시점에는 가격 변화도 반영합니다. 미래 중간가는 실제로 관측된 뒤에만 기록하세요. 이 진단값을 현금 손익과 수수료에 더하지 마세요.

## 확률 게임

로컬에서 열람한 강의 자료 `kaist/lect/docs/quant/14_probability_and_market_games.md`의 3절, 6절, 7절을 참고했습니다.

```cpp
#include "apthq.hpp"
#include <cassert>

int main() {
    using namespace apthq;
    CategoricalBayes state({3, 1});
    Real evidence = std::exp(state.update({0.2L, 0.8L}));
    assert(std::abs(evidence - 0.35L) < 1e-9L);
    assert(std::abs(state.expected({0.2L, 0.9L}) - 0.6L) < 1e-9L);
    BetaBernoulli coin;
    coin.update(3, 1);
    auto v = stopping_values({1,2,3,4,5,6}, {1,1,1,1,1,1}, 1);
    assert(std::abs(v[1] - 4.25L) < 1e-9L);
    MonteCarlo samples;
    samples.push(1);
    samples.push(3);
    assert(*samples.standard_error() == 1);
}
```

- `CategoricalBayes(prior_weights)`는 숨은 상태가 고정이라고 가정합니다. 음수가 없고 총합이 양수인 사전 가중치를 넣습니다. `update(likelihoods)`에 과거 관측을 조건으로 한 상태별 관측 확률을 [0, 1] 범위로 전달하면 **관측 확률의 자연로그**를 반환하고 사후분포를 로그 공간에서 갱신합니다. 불가능한 관측은 상태를 보존하며 예외를 발생시킵니다. `probabilities()`는 사후분포, `expected(values)`는 조건부 확률이나 보상의 사후 가중평균입니다. 예제의 첫 상태 사후확률은 3/7이며 다음 사건의 예측 확률은 0.6입니다. 갱신 시간은 O(상태 수)입니다.
- `BetaBernoulli(alpha=1, beta=1)`은 양의 사전 모수를 받습니다. 공통 성공 확률이 주어지면 각 시행이 독립이라고 가정하고 `update(wins, losses)`로 횟수를 누적합니다. 성공 3회와 실패 1회 후 `mean()`이 예측한 다음 성공 확률은 4/6입니다. `variance()`는 잠재 성공 확률의 불확실성을 나타냅니다.
- `stopping_values(rewards, weights, redraws, cost=0)`는 매번 같은 분포에서 독립적으로 뽑고 재시도마다 0 이상의 비용을 내며 마지막 결과는 반드시 받는다고 가정합니다. 재시도 기회가 k번이면 k가 0이거나 현재 보상이 `v[k-1] - cost` 이상일 때 멈춥니다. 공정한 주사위의 경우 무료 재시도 1회로 기댓값이 3.5에서 4.25로 오릅니다. 시간은 O(상태 수 × (재시도 수 + 1)), 공간은 O(상태 수 + 재시도 수)입니다.
- 독립 표본 보상을 `MonteCarlo::push`로 넣으면 상수 메모리로 `count()`, `mean()`, `standard_error()`를 계산합니다. 표준오차는 두 번째 표본부터 표본 표준편차 / √n이며 그 전에는 빈 optional을 반환합니다. 빈 표본에서 평균을 조회하면 예외가 발생합니다. 시드를 기록하세요. 테스트는 고정 시드 시뮬레이션 결과를 전수 열거와 동적 계획법 값과 비교합니다.

## 실시간 분산과 평균 회귀

각 갱신의 시간과 메모리는 O(1)입니다. 평균이 0인 소수 단위 수익률이나 수익률을 관측하기 전에 예측해 둔 값과의 오차를 넣습니다. 초기 분산 0.0001은 한 구간 변동성 1%에 해당합니다. t 구간 시작 시점의 `variance()`는 hₜ입니다. 잔차 εₜ가 확인된 뒤 `push(residual)`을 호출하면 hₜ₊₁을 반환하고 상태를 갱신합니다. 변동성은 분산의 제곱근입니다. 초기 분산은 0 이상이며 초기 분산과 모수 모두 시작 시점까지 알 수 있는 자료로 정하세요.

```cpp
#include "apthq.hpp"
#include <cassert>

int main() {
    using namespace apthq;
    EwmaVariance ewma(0.9L, 0.0001L);
    Garch11 garch(0.00001L, 0.1L, 0.8L, 0.0001L);
    for (Real r : {-0.02L, 0.0L}) {
        ewma.push(r);
        garch.push(r);
    }
    assert(std::abs(ewma.variance() - 0.000117L) < 1e-12L);
    assert(std::abs(garch.variance() - 0.000114L) < 1e-12L);
    Ar1 spread;
    for (Real x : {10, 6, 4, 3}) spread.push(x);
    auto fit = spread.fit();
    assert(fit && std::abs(fit->predict(3) - 2.5L) < 1e-12L);
}
```

- `EwmaVariance(decay, initial_variance)`는 [EWMA 점화식](https://arch.readthedocs.io/en/latest/univariate/generated/arch.univariate.EWMAVariance.html) hₜ₊₁ = λhₜ + (1 − λ)εₜ²를 사용하며 0 ≤ λ < 1입니다.
- `Garch11(omega, alpha, beta, initial_variance)`는 hₜ₊₁ = ω + αεₜ² + βhₜ를 사용합니다. ω > 0, α와 β ≥ 0, α + β < 1이어야 합니다. `long_run_variance()`는 ω / (1 − α − β)입니다. 갱신 후 `forecast(k)`는 k ≥ 1에 대해 t + k 한 구간의 기대 분산을 반환합니다. k가 커지면 장기 분산으로 수렴합니다. 다른 구간 분산은 합산하지 않으며 상태도 바꾸지 않습니다.
- `Ar1::push(x)`는 지금까지 관측한 모든 쌍으로 xₜ = 절편 + φxₜ₋₁ + εₜ를 추정합니다. `pairs()`는 관측 쌍 수입니다. `push`와 `fit()`은 직전 값이 서로 다른 쌍이 두 개 이상 모일 때까지 빈 optional을 반환합니다. `Ar1Fit::half_life()`는 0 < φ < 1일 때만 관측 간격 단위로 log(0.5) / log(φ)를 반환합니다. 계수가 음수이면 충격의 부호가 교대로 바뀝니다. 예제의 추정 반감기는 한 구간입니다. 표본이 짧으면 추정이 불안정할 수 있습니다. 로컬에서 열람한 강의 자료 `kaist/lect/docs/quant/02_statistics_and_timeseries.md`의 AR(1)과 GARCH 절을 참고했습니다.

## 팩터 순위와 정보계수

의사결정 시점마다 한 행씩 계산하며 두 벡터의 종목 순서를 맞춥니다. 의사결정할 때 점수를 확정하고 이후 수익률 구간이 모두 지난 뒤에만 평가합니다. 로컬에서 열람한 강의 자료 `kaist/lect/docs/quant/04_factor_research.md`의 정보계수 개념을 활용했습니다.

```cpp
#include "apthq.hpp"
#include <cassert>

int main() {
    using namespace apthq;
    const std::vector<Real> scores{1, 1, 3};
    auto w = rank_weights(scores);
    assert(w[0] == -0.25L && w[1] == -0.25L && w[2] == 0.5L);

    const std::vector<Real> realized{0.01L, 0.02L, 0.02L};
    auto ic = rank_ic(scores, realized);
    assert(ic && std::abs(*ic - 0.5L) < 1e-12L);
}
```

- `average_ranks(values)`는 오름차순으로 안정 정렬하고 1부터 순위를 매긴 뒤 원래 종목 순서대로 반환합니다. 정확히 같은 값에는 평균 순위를 줍니다. 예제의 두 순위 벡터는 [1.5, 1.5, 3]과 [1, 2.5, 2.5]입니다. 미세한 잡음을 무시하려면 순위를 계산하기 전에 의도한 틱 정밀도로 반올림하세요.
- `rank_weights(scores, gross=1)`는 순위에서 평균을 빼고 가중치 절댓값 합이 gross가 되도록 조정합니다. 순노출은 0이며 동점이면 가중치도 같습니다. 전 종목이 동점이면 현금을 유지합니다. 공매도 허용 여부를 확인하고 비용을 별도로 반영하세요.
- `pearson_ic(scores, forward_returns)`는 선형 상관계수입니다. `rank_ic`는 두 순위 벡터의 피어슨 상관계수로 스피어만 상관계수를 구해 점수와 수익률 양쪽의 동점을 처리합니다. 종목이 두 개 미만이거나 한 벡터가 상수이면 둘 다 빈 optional을 반환합니다. 평균을 낼 때 계산 불가 날짜 수를 따로 집계하세요. 벡터 길이가 다르거나 유한하지 않은 값이 있으면 예외가 발생합니다. 결측값을 제거할 때 두 벡터에 같은 마스크를 적용하세요.
- 정렬용 보조 메모리가 있으면 순위 계산에 시간 O(n log n), 공간 O(n)이 듭니다. 피어슨 상관계수에는 시간 O(n), 추가 공간 O(1)이 듭니다. 날짜별로 IC를 따로 계산하세요. 미래 수익률 측정 구간이 겹치면 연속된 IC가 서로 종속될 수 있습니다.

## 편도 거래비용과 현금 계좌 주문량

`CostModel{buy_fee_bps, sell_fee_bps, slippage_bps, impact_bps_at_adv}`의 네 인자는 모두 0 이상이며 단위는 bp입니다(1bp = 0.0001). 주문 금액, 현금, 일평균 거래대금(ADV)을 같은 통화 또는 틱 × 수량 단위로 통일합니다. ADV는 의사결정 이전 자료만으로 추정하세요. 충격 계수가 0보다 크면 양의 ADV가 필요합니다.

```cpp
#include "apthq.hpp"
#include <cassert>

int main() {
    using namespace apthq;
    const CostModel model{10, 20, 5, 20};
    const Real adv = 40000;
    const auto buy = trade_cost(10000, model, adv);
    const auto sell = trade_cost(-10000, model, adv);
    assert(std::abs(buy.cash_change() + 10025) < 1e-9L);
    assert(std::abs(sell.cash_change() - 9965) < 1e-9L);
    assert(cash_order(100, 100, 10020, 0, model, adv, 10) == 90);
    assert(cash_order(-100, 100, 0, 37, model, adv, 10) == -30);
}
```

- `trade_cost(signed_notional, model, adv)`는 매수에 양수, 매도에 음수 금액을 받습니다. 절대 거래대금 N에 대해 충격률은 impact_bps_at_adv × √(N / ADV) bp입니다. 각 요율에 N / 10000을 곱해 수수료 `fee`, 슬리피지 `slippage`, 충격 비용 `impact`를 구합니다. 양방향 모두 비용 합계 `total()`만큼 현금이 줄어 `cash_change()`는 −signed_notional − total입니다. 예제는 ADV의 25%를 거래하여 충격률이 10bp이고 매수 비용은 25, 매도 비용은 35입니다.
- `cash_order(request, price, free_cash, free_stock, model, adv, lot=1)`는 부호 있는 주문 수량을 반환합니다. 다른 미체결 주문에 묶인 금액과 수량을 뺀 잔고 및 양의 예상 체결 가격을 넣습니다. 충격이 없으면 ADV를 생략하거나 `std::nullopt`로 둡니다. 차입과 공매도 없이 요청량 안에서 주문 가능한 가장 큰 lot 배수를 이분 탐색합니다. 시간은 O(log(1 + |request| / lot)), 공간은 O(1)입니다. 예제에서 매수 예산은 100개를 사기에 5가 모자라고 매도 가능 수량은 37개입니다. 다른 보유 한도는 따로 적용하고 결정한 주문의 현금과 수량도 직접 예약하세요.
- 주문 전 비용 추정은 한 번에 체결한다고 가정합니다. 실제 체결 가격이나 수수료에 반영된 비용을 중복 차감하지 마세요. 체결 후에는 거래소별 수수료 반올림 규칙, 최저 수수료와 해당 세금을 적용하세요. 부동소수점 연산 때문에 화폐 최소 단위 경계에서 여유분이 필요할 수 있습니다.
- 로컬 강의 자료 `kaist/lect/docs/quant/06_backtesting_and_diagnostics.md`의 비대칭 수수료와 거래 규모별 충격을 참고했습니다. [Zarinelli 외 연구진](https://arxiv.org/abs/1412.2152)은 제곱근 모형이 잘 맞는 주문 규모에 한계가 있음을 보였습니다. 계수와 참여율을 바꿔 결과의 민감도를 확인하세요.

공통 입력을 비교하기 전에 [Python·C++ 정책 차이](contracts.ko.md)를 확인하세요.

## 대기열 취소량을 정수로 계산하기

`PassiveOrder::book_cancel_ratio(ticks, quantity, numerator, denominator, carry=false)`의 취소량에는 **대기 주문** 방향의 부호를 붙입니다. 0 ≤ 분자 ≤ 분모이고 분모는 양수입니다. 부호 있는 64비트 정수를 받으며 수량 0과 최솟값은 거부합니다. 비트 단위 나눗셈을 사용해 수량과 분자의 곱이 범위를 초과하는 문제를 피합니다.

```cpp
#include "apthq.hpp"
#include <cassert>

int main() {
    apthq::PassiveOrder bid(100, 1, 29);
    bid.book_cancel_ratio(100, 100, 29, 100);
    assert(bid.trade(100, -1).quantity == 1);
    apthq::PassiveOrder ask(102, -1, 1);
    ask.book_cancel_ratio(102, -1, 1, 2, true);
    ask.book_cancel_ratio(102, -1, 1, 2, true);
    assert(ask.trade(102, 1).quantity == -1);
}
```

기본값은 사건별로 내림합니다. 두 번째 주문에서 나머지를 이월하면 1개씩 두 번 취소돼 앞 수량 1개를 차감합니다. 기본값에서는 0개를 차감합니다. 이월분이 남아 있는 동안 분자와 분모를 동일하게 유지하세요. 이때 같은 가격과 방향에서 비율을 바꾸거나 사건별 내림 또는 실수형 `book_cancel`로 전환하면 오류가 납니다. 앞 수량을 모두 소진하거나 주문이 끝나면 이월분도 사라집니다. 기존 `book_cancel`은 플랫폼마다 정밀도가 다를 수 있는 `long double` 연산을 사용합니다. [언어 간 비교](contracts.ko.md)에는 정수 비율을 사용하세요.
