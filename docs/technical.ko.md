# 완료된 봉으로 계산하는 신호

[English](technical.en.md) · [소스](../apthq/technical.py) · [테스트](../tests/test_technical.py)

각 배열은 같은 시점끼리 맞춰 시간순으로 넣습니다. 0 < 저가 ≤ 종가 ≤ 고가이며 거래량은 음수가 될 수 없습니다. 결과는 각 봉이 **종료된 뒤** 알 수 있습니다. 문제의 주문 지연을 따로 적용하세요. 예제 수치는 동작 확인용입니다.

```python
from apthq.technical import trend_filter, atr_trailing, confirmed_pivots, volume_filter

p = [10, 11, 12, 13, 14, 15]
h, low = [x + 1 for x in p], [x - 1 for x in p]
v = [1, 3, 1, 2, 2, 2]
w = trend_filter(h, low, p, v, window=2, confirm=2)
assert w == [0, 0, 0, 1, 1, 1]
print(atr_trailing(h, low, p, w, window=2))
assert confirmed_pivots([10, 13, 12, 11], [8, 9, 8, 7], 1, 2)[3] == (None, 13)
print(volume_filter(p, v, train=3))
```

## 신호를 사용할 수 있는 시점

- `session_vwap(high, low, close, volume, sessions=None)`은 대표 가격 (고가+저가+종가)/3을 거래량으로 가중해 누적합니다. 감소하지 않는 정수 세션 ID를 주면 세션이 바뀔 때 초기화합니다. 생략하면 전체가 한 세션입니다. 거래량이 0이면 직전 값을 유지하고, 첫 양의 거래량 전에는 None입니다. 봉 근삿값은 실제 거래별 VWAP와 다를 수 있습니다.
- `adx(high, low, close, window=14)`는 고가 상승폭과 저가 하락폭 중 더 큰 양수만 남기며 동률이면 둘 다 0입니다. 와일더 평활은 평균으로 시작하고 이후 새 값에 1/window를 적용합니다. 인덱스 window부터 (ADX, +DI, −DI)를 반환합니다. DI는 평활한 방향 이동량을 평활한 실제 변동폭으로 나눠 100을 곱합니다. ADX는 두 DI의 차이 절댓값을 합으로 나눠 100을 곱한 뒤 평활합니다. 분모가 0이면 0으로 둡니다. ADX는 2×window−1부터 유효하며 준비 전 행이나 ADX 값은 None입니다.
- `trend_filter(high, low, close, volume, sessions=None, window=14, threshold=25, confirm=5)`는 현재까지 연속 confirm개 종가가 VWAP의 같은 쪽에 있고 DI 방향이 일치하며 ADX가 threshold 이상인지 검사합니다. 결과는 +1, −1 또는 0입니다. 세션 변경·종가와 VWAP 일치·거래량 0이면 연속 횟수를 초기화합니다. ADX는 세션을 넘어 이어집니다.
- `confirmed_pivots(high, low, left=8, right=8)`는 최근 left+right+1개 봉 중 t−right 시점이 유일한 최저점·최고점이면 t에서 (지지, 저항)을 반환합니다. 해당하지 않는 값은 None입니다. 과거 봉에 신호를 소급하지 않습니다. 확정된 수준을 유지하려면 별도 저장하세요.
- `atr_trailing(high, low, close, targets, window=14, multiple=3)`은 ATR이 준비될 때까지 현금을 유지합니다. 처음에는 진입 신호 종가에서 ATR의 multiple배 떨어진 곳에 손절선을 둡니다. 직전 손절선에 롱의 저가 또는 숏의 고가가 닿았는지 확인하고 나서 유리한 고가·저가 기준으로 손절선을 좁힙니다. 손절 후 원신호가 0 또는 반대 방향이 될 때까지 같은 방향을 막습니다. 결과는 [−1,1] 목표 비중이며 손절가 체결이나 주문 지연을 모의하지 않습니다.

## 임곗값 고정

`volume_filter(prices, volume, train, return_q=.9, low_q=.05, high_q=.2)`는 처음 train개 로그 변화율로 가격과 거래량의 분위수를 선형 보간합니다. train은 2 이상입니다. 거래량이 0인 봉에 인접하거나 절대 로그 변화가 3을 넘는 거래량 변화율은 제외합니다. 가격 변화율은 유지합니다. 학습에 쓸 거래량 변화가 하나도 없으면 오류입니다. 학습 중 비중은 0이고 첫 평가 시점은 인덱스 train+1입니다. 이후 기본 비중은 1입니다. 양의 로그 수익률이 고정 기준 이상이고 음의 로그 거래량 변화가 학습한 범위 안에 있으면 해당 시점에 0으로 바꿉니다. 양 끝을 포함하며 거래량 변화가 결측이면 1을 유지합니다. 유효 학습 건수 valid_training_changes, 검증 중 결측 건수 missing_test_changes, 현금 전환 신호 수 neutral_count를 확인하세요. 동일한 검증 구간과 지연·수수료로 고정 비중 전략과 비교하세요.

### 출처

대회 전에 로컬 자료를 열람했습니다. Udemy *Algorithmic Trading Strategies in Python* (5267590, 48~49·60·64~65강)에서 VWAP 확인, 지연된 피벗과 ATR 청산을 참고했습니다. *Cryptocurrency Algorithmic Trading with Python and Binance* (4292024, 138·146~147강)는 가격·거래량 가설과 후속 구간에서 그 효과가 약해진 사례를 다룹니다. 규칙과 기본값은 독립적으로 구성했습니다. 방향 이동량은 [ChartSchool](https://chartschool.stockcharts.com/table-of-contents/technical-indicators-and-overlays/technical-indicators/average-directional-index-adx)도 참고했습니다.
