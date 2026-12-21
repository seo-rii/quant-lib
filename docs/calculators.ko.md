# 체결 모델과 계산기

[English](calculators.en.md) · [체결](../apthq/execution.py) · [가격 계산](../apthq/pricing.py) · [JSON 예제](../examples/calls.json)

## 호가를 보고 주문한 뒤 실제 체결 반영하기

```python
from apthq.execution import book_features, target_order, sweep, replay_book

bids, asks = [[99, 6], [98, 3]], [[101, 2], [102, 3]]
features = book_features(bids, asks, previous=[99, 3, 102, 5])
assert features["weighted_mid"] == 100.5 and features["ofi"] == 1
order = target_order(1000, 1000, 0, 0.5, 99, 101, max_units=6)
fill = sweep(asks, order["quantity"], order["limit"], fee_bps=2)
assert fill["filled"] == 2 and fill["remaining"] == 3

books = [{"bids": bids, "asks": asks} for _ in range(3)]
orders = [{"units": 5, "limit": 101}, {"units": 0}, {"units": 0}]
ledger = replay_book(books, orders, cash=1000, max_units=6, lag=1)
assert ledger["position"] == 0 and ledger["cash"] == 996
```

호가는 [양의 가격, 양의 정수 잔량]입니다. 매수는 내림차순, 매도는 오름차순으로 중복 없이 정렬하고 최우선 매수가는 최우선 매도가보다 낮아야 합니다. 최우선 매수·매도 가격이 b,a이고 잔량이 x,y일 때 가중 중간값은 (ax+by)/(x+y), 잔량 불균형은 (x−y)/(x+y)입니다. 전체 불균형은 입력한 모든 단계의 수량을 합산합니다. `book_features`는 [Cont, Kukanov, Stoikov의 연구](https://arxiv.org/abs/1011.6402)를 참고해 직전 최우선 호가와 비교합니다. 매수 가격이 같으면 잔량 차이, 올라가면 새 잔량, 내려가면 이전 잔량의 음수를 더합니다. 매도 쪽은 부호가 반대입니다. 스냅샷 간격이 길면 중간 사건은 알 수 없습니다.

- `target_order`는 중간값 기준 목표 수량을 0 방향으로 버리고 보유 한도를 적용합니다. 매수는 수수료까지 포함해 가용 현금으로 제한하고 주문 단위에 맞춰 0 방향으로 버립니다. 상대 최우선 호가가 지정가입니다. 공매도는 `allow_short=True`를 명시합니다. 기존 주문과 증거금은 별도로 반영하세요.
- `sweep`는 매수 시 매도 호가, 매도 시 매수 호가를 지정가와 같은 가격까지 순서대로 소진합니다. 부호 있는 체결량·잔량, 거래량 가중 평균 체결가, 수수료와 현금 변화를 반환합니다. 체결이 전혀 없으면 VWAP는 null입니다. 입력 호가는 바뀌지 않으므로 호출할 때 새 잔량을 준비하세요.
- `replay_book`은 보유량 0에서 출발합니다. 각 지시에는 **목표 보유 수량**과 선택적으로 지정가를 넣습니다. 지연 후 목표에서 실제 보유량을 뺀 만큼 주문합니다. 미체결분은 취소하고 다음 지시에서도 실제 보유량을 사용합니다. 보유 한도 초과, 현금 부족, 지급 불능은 오류입니다. 매 사건 후 중간값으로 평가하고 강제 청산하지 않습니다. 대기열·시장 충격·금융 비용·주문 우선순위는 포함하지 않습니다. MCP의 `book_replay`는 요약 원장을 반환합니다.
- `schedule(quantity, volumes)`는 비중대로 정수 수량을 나눈 뒤 소수 부분이 큰 순으로 잔량을 배정합니다. 같은 양의 가중치를 주면 시간 균등 분할(TWAP), 예상 거래량을 주면 거래량 비례 분할(VWAP)에 가깝습니다. 결정 시점에 알 수 있는 예상치만 사용하세요.

## 재고를 반영한 호가

`maker_quote`는 [Avellaneda와 Stoikov](https://math.nyu.edu/~avellane/HighFrequencyTrading.pdf)의 유보가격 아이디어를 응용합니다. σ는 시간 단위의 제곱근당 절대 가격 변동성, γ는 양의 위험회피 계수, `intensity`인 k는 가격 거리에 따른 체결 강도의 양의 지수 감쇠 계수, τ는 남은 시간입니다. A = γσ²τ라 두면 유보가격은 mid + edge − inventory × A, 반스프레드는 A/2 + log(1+γ/k)/γ입니다. 매수가는 `tick`에 맞춰 내리고 매도가는 올립니다. 보유 한도에 닿으면 재고를 더 늘리는 방향의 호가를 생략합니다. **주문 수량**은 별도로 제한하고 현재 모의 호가와 교차하는지 확인하세요. 대기 주문의 체결 여부를 예측하지 않습니다.

## 공정가를 기준으로 한 주문 목록

`fair_value(bids, asks, min_units=1)`는 호가 한 장에서 기준가격 네 가지를 구합니다. `mid`는 최우선 호가의 중간, `weighted_mid`는 최우선 잔량 가중 중간입니다. `wall_mid`는 양쪽에서 잔량이 가장 큰 호가의 중간입니다. 잔량이 같으면 최우선에 가까운 쪽을 씁니다. `filtered_mid`는 잔량이 `min_units` 이상인 가장 좋은 호가의 중간이고 한쪽에 그런 호가가 없으면 null입니다. 어느 값이 이후 가격을 더 잘 설명하는지는 [호가 예측 비교](making.ko.md)로 확인하세요.

`quote_plan(bids, asks, fair, position, limit, take_edge=0, make_edge=1, tick=1, skew=0, clear=None, quote_size=None)`는 주문 목록을 순서대로 만듭니다. 매수·매도 호가의 모든 가격은 `tick`의 정수배여야 합니다. 한 가격이라도 틱에 맞지 않으면 주문을 만들기 전에 `ValueError`를 냅니다. 기준가는 fair − skew × position이며 틱 사이에 있어도 됩니다.

1. **take** — 기준가보다 `take_edge` 이상 유리하고 차이가 0보다 큰 상대 호가를 가까운 것부터 체결합니다.
2. **clear** — `clear`를 지정했고 위 체결 후 예상 보유량의 절댓값이 `clear`를 넘으면 초과분을 fair 이상(매도) 또는 이하(매수)의 호가에 정리합니다. 여기에는 skew를 적용하지 않습니다.
3. **make** — 기준가에서 `make_edge`만큼 떨어진 가격을 틱에 맞춰 안전한 방향으로 내림·올림합니다. 내림·올림한 가격이 기준가와 같으면 한 틱 물러납니다. 같은 쪽 최우선 호가가 그 가격보다 뒤에 있으면 그 호가의 한 틱 앞까지만 나갑니다. 최우선 호가가 그 가격과 같거나 앞에 있으면 그 가격에 둡니다. 남은 상대 호가와는 한 틱 이상 간격을 둡니다.

매수 합계는 limit − position, 매도 합계는 limit + position을 넘지 않으므로 어느 주문이 체결돼도 보유량은 `position_range` 안에 있습니다. `quote_size`는 지정가 주문 하나의 수량 상한입니다. 가격 비교는 십진수로 정확히 계산합니다. 한쪽 또는 양쪽 호가가 비어 있어도 됩니다. 체결 확률, 대기 순서, 수수료, 다른 미체결 주문은 반영하지 않습니다. 주문이 다음 구간까지 남는 시장에서는 [post_only_quote](making.ko.md)로 미체결 수량을 함께 확인하세요.

```python
from apthq.execution import fair_value, quote_plan

assert fair_value([[9998, 3], [9996, 25]], [[10002, 4], [10004, 25]])["wall_mid"] == 10000
plan = quote_plan([[10001, 5], [9996, 25]], [[10004, 25]], fair=10000, position=45, limit=50)
assert [(o["kind"], o["side"], o["price"], o["quantity"]) for o in plan["orders"]] == [
    ("take", "sell", 10001, 5),
    ("make", "buy", 9997.0, 5),
    ("make", "sell", 10003.0, 90),
]
```

체결·정리·호가 제시의 세 단계와 잔량이 큰 호가를 기준가로 쓰는 방식은 [Frankfurt Hedgehogs의 공개 글](https://github.com/HendrikMS/imc-prosperity-3)을 참고해 일반화했습니다. 그 글의 상품별 수치는 쓰지 않았습니다.

## 옵션 가격과 위험 예산

```python
from apthq.pricing import black_scholes, implied_vol, kelly, position_size

quote = black_scholes(100, 100, 1, 0.05, 0.2)
assert round(quote["price"], 4) == 10.4506
assert abs(implied_vol(quote["price"], 100, 100, 1, 0.05) - 0.2) < 1e-8
assert position_size(10000, 100, 95, 0.01, lot=3, fee_bps=10)["units"] == 18
assert round(kelly(0.6, 1)["weight"], 3) == 0.1
```

[유럽형 블랙–숄즈–머튼 모형](https://formal-applied-math.github.io/formal-mathfin/m/MathFin.Models.BlackScholes.DividendsGreeks.html)은 연속복리 금리와 연속 배당수익률, 고정 변동성, 조기 행사 불가를 가정합니다. 비율은 소수, 기간은 연 단위이고 현물·행사가·잔존기간·변동성은 모두 양수입니다. `kind="call"` 또는 `"put"`을 선택합니다. 델타·감마는 현물 기준, 세타는 달력상 1년 기준입니다. 베가·로는 변동성과 금리의 절대값 1.0 변화 기준이므로 1%포인트 변화로 보려면 100으로 나눕니다. `implied_vol`은 열린 범위 (1e−8, 10)에서 뉴턴법과 이분법을 결합해 내재변동성 하나를 반환합니다. 극단적인 내가격 등 경곗값과 수치상 구별할 수 없는 가격은 거부합니다.

`position_size`는 순자산 × 위험 비율을 진입가와 손절가의 절대 차이 및 양쪽 수수료의 합으로 나누고 주문 단위로 내립니다. 현금과 명목금액은 별도로 확인하세요. 가격이 뛰면 실제 손실이 가정을 넘을 수 있습니다. 이항 결과의 `kelly`는 p−(1−p)/손익비를 계산하고 기본 0.5배를 적용한 다음 [0, cap]으로 제한합니다. 더 구체적인 제약은 [Busseti, Ryu, Boyd의 연구](https://www.web.stanford.edu/~boyd/papers/kelly.html)를 참고하세요. 여기서는 고정 손익비와 추정 승률을 가정하므로 낙폭 한도를 보장하지 않습니다. 모든 예제는 모의 계산용입니다.

## 내재변동성과 그릭스 진단

```python
from apthq.pricing import iv_diagnostics
from apthq.options import greek_check

iv = iv_diagnostics(10.45, 100, 100, 1, 0.05)
assert iv["converged"] and abs(iv["residual"]) < 1e-10
assert round(iv["vol"], 6) == 0.199984
check = greek_check(100, 100, 1, 0.05, 0.2)
assert max(check["absolute_error"].values()) < 1e-6
```

`iv_diagnostics(price, spot, strike, years, rate, kind="call", dividend=0, price_tol=1e-10, vol_tol=1e-10, max_iter=128)`는 변동성 0.2에서 시작합니다. 가격을 평가한 뒤 변동성 탐색 구간을 좁힙니다. [뉴턴법](https://www.interactivebrokers.com/campus/ibkr-quant-news/implied-volatility-formulation-computation-and-robust-numerical-methods/)은 부호 있는 가격 오차를 베가로 나눈 값을 현재 변동성에서 뺍니다. 베가가 0이거나 후보가 열린 탐색 구간을 벗어나거나 직전 뉴턴 단계에서 절대 오차가 4분의 1 이하로 줄지 않으면 이분법을 씁니다. 최초 검사에서 양 끝 가격은 제외합니다. 두 허용오차는 양수이며 반복 한도는 1~256입니다.

- `residual`은 모형 가격에서 입력 가격을 뺀 값입니다. `vega`는 연환산 변동성 1.0 변화당 가격 변화입니다. 예제에서 복원한 가격은 10.45이고 베가는 약 37.52입니다. 베가가 작으면 작은 가격 차이도 큰 변동성 차이로 이어질 수 있습니다. 매수·매도 호가에 각각 적용해 민감도를 확인하세요.
- `iterations`는 초기 구간 확인 이후 시도한 가격 수로 1 + `newton_steps` + `bisections`입니다. `bracket_width`는 변동성 단위의 남은 탐색 폭입니다. 가격이 일치하면 구간이 넓어도 탐색이 끝날 수 있습니다.
- `exact_price`는 부동소수점 계산상 가격이 일치했다는 뜻입니다. `price_tolerance`는 가격 오차와 국소 변동성 보정량이 모두 허용오차 이내인 경우입니다. `bracket_tolerance`는 변동성 구간이 충분히 좁아진 경우이므로 `price_within_tolerance`를 별도로 확인하세요. `max_iterations`, `machine_precision`, `flat_price`는 `converged=False`입니다. `vol_resolution`은 호가의 최소 표현 단위 하나가 바꾸는 변동성 크기(ulp(price)/vega)이고 1e−6을 넘으면 `flat_price`로 판정합니다. 시간가치가 반올림으로 사라진 호가에서는 내재변동성을 신뢰하기 어렵습니다.

[`greek_check(spot, strike, years, rate, vol, kind="call", dividend=0, step=0.01)`](../apthq/options.py)는 각 입력을 양쪽으로 움직여 가격을 다시 계산합니다. 현물·변동성·잔존기간은 상대 간격을 쓰고 금리는 절대 간격을 씁니다. 0 < step < 0.5입니다. 델타·베가·로는 중앙차분으로 계산하며 세타는 잔존기간 미분의 부호를 바꿉니다. 감마는 [P(S+h) − 2P(S) + P(S−h)]/h²입니다. [리처드슨 외삽](https://ece.uwaterloo.ca/~dwharder/NumericalAnalysis/12Differentiation/richardson/complete.html)은 `coarse`와 `fine`을 (4D(h/2) − D(h))/3으로 결합합니다. 여러 간격에서 해석적 그릭스와의 차이 `absolute_error`를 비교하세요. 특히 감마와 만기 부근에서 간격을 지나치게 줄이면 상쇄 오차가 커질 수 있습니다.

함께 보기 좋은 예제로 [실제 호가 노출에 따른 체결률 추정](making.ko.md), [수량 제약이 있는 분할 주문](costs.ko.md), [이항트리와 아시안 옵션 가격](derivatives.ko.md)이 있습니다. 제공된 독서 목록 중 B9 《파이썬을 이용한 수치해석》 3장·4.1절·8.1~8.2절을 관련 학습 범위로 권합니다.

## 정수 수량 경계 확인

```python
import math
from apthq.execution import target_order
from apthq.pricing import position_size

for lot in (1, 5):
    order = target_order(50000, 50000, 0, 0.29, 99, 101, 200, lot=lot)
    assert order["quantity"] == 145
assert target_order(1, 0.30, 0, 1, 0.09, 0.10, 100)["quantity"] == 3
below = math.nextafter(0.3003, 0.0)
assert target_order(1, below, 0, 1, 0.09, 0.10, 100, fee_bps=10)["quantity"] == 2
assert target_order(1, 0.3003, 0, 1, 0.09, 0.10, 100, fee_bps=10)["quantity"] == 3
assert position_size(1, 0.2, 0.1, 0.3)["units"] == 3
```

`target_order`는 자산 × 비중 / 중간가격을 0 방향으로 절삭한 뒤 보유 한도를 적용합니다. 현재 수량을 빼고 매수량을 floor(현금 / [매도 1호가 × (1 + fee_bps/10,000)])로 제한한 다음 주문 수량을 거래 단위에 맞춰 0 방향으로 절삭합니다. 첫 예제에서 공매도를 허용하고 비중을 −0.29로 주면 목표는 −145입니다. 거래 단위 제약은 보유량 변화분에 적용합니다. `position_size`는 진입과 청산 수수료를 포함한 손절 시 손실을 기준으로 수량을 구합니다.

두 함수는 가격이나 비율을 계산하기 **전에** 각 유한한 입력을 `Fraction(str(x))`로 변환합니다. API에 전달된 소수 표기값을 정확한 값으로 취급합니다. 이전에 실수로 변환하면서 이미 정보가 사라졌을 수 있으므로 가능하면 정수 틱과 최소 화폐 단위를 쓰세요. 일괄 허용오차를 더하지 않습니다. 두 번째 사례에서 0.10에 수수료 10bp를 적용하면 0.3003으로 3개를 살 수 있습니다. 바로 아래 실수로는 2개를 삽니다. `replay_book`도 체결 사이의 현금을 정확히 유지하고 잔고가 음수면 거부합니다. 외부로 반환하는 금액과 평가액은 부동소수점입니다. [경계값 테스트](../tests/test_execution_edges.py)와 [C++ 비교](contracts.ko.md)를 참고하세요.
