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

## 옵션 가격과 위험 예산

```python
from apthq.pricing import black_scholes, implied_vol, kelly, position_size

quote = black_scholes(100, 100, 1, 0.05, 0.2)
assert round(quote["price"], 4) == 10.4506
assert abs(implied_vol(quote["price"], 100, 100, 1, 0.05) - 0.2) < 1e-8
assert position_size(10000, 100, 95, 0.01, lot=3, fee_bps=10)["units"] == 18
assert round(kelly(0.6, 1)["weight"], 3) == 0.1
```

[유럽형 블랙–숄즈–머튼 모형](https://formal-applied-math.github.io/formal-mathfin/m/MathFin.Models.BlackScholes.DividendsGreeks.html)은 연속복리 금리와 연속 배당수익률, 고정 변동성, 조기 행사 불가를 가정합니다. 비율은 소수, 기간은 연 단위이고 현물·행사가·잔존기간·변동성은 모두 양수입니다. `kind="call"` 또는 `"put"`을 선택합니다. 델타·감마는 현물 기준, 세타는 달력상 1년 기준입니다. 베가·로는 변동성과 금리의 절대값 1.0 변화 기준이므로 1%포인트 변화로 보려면 100으로 나눕니다. 내재변동성은 열린 범위 (1e−8, 10)에서 이분법 64회로 구합니다. 극단적인 내가격 등 경곗값과 수치상 구별할 수 없는 가격은 거부합니다.

`position_size`는 순자산 × 위험 비율을 진입가와 손절가의 절대 차이 및 양쪽 수수료의 합으로 나누고 주문 단위로 내립니다. 현금과 명목금액은 별도로 확인하세요. 가격이 뛰면 실제 손실이 가정을 넘을 수 있습니다. 이항 결과의 `kelly`는 p−(1−p)/손익비를 계산하고 기본 0.5배를 적용한 다음 [0, cap]으로 제한합니다. 더 구체적인 제약은 [Busseti, Ryu, Boyd의 연구](https://www.web.stanford.edu/~boyd/papers/kelly.html)를 참고하세요. 여기서는 고정 손익비와 추정 승률을 가정하므로 낙폭 한도를 보장하지 않습니다. 모든 예제는 모의 계산용입니다.
