# 관측값으로 목표 비중 계산하기

[English](signals.en.md) · [전략 코드](../apthq/signals.py) · [지표 코드](../apthq/indicators.py) · [테스트](../tests/test_signals.py)

## 작은 예제로 시작하기

```python
from apthq.signals import signal
from apthq.backtest import backtest

p = [100, 99, 102, 103, 101, 99, 98, 102, 103]
w = signal("breakout", p, window=2)
assert w == [0, 0, 1, 1, -1, -1, -1, 1, 1]
trial = backtest(p, w, lag=1, fee_bps=2)
print(trial["stats"]["total_return"])
```

인덱스 2의 가격 102가 직전 종가 두 개를 모두 넘어섭니다. 한 구간 뒤에 체결하면 103에서 매수한 뒤 101까지 하락하는 구간을 겪습니다. 이 예제에서 손실이 발생하는 과정을 보면 체결 시점의 영향을 알 수 있습니다.

각 출력은 종가 `t`까지 관측한 뒤의 **부호가 있는 목표 투자 비중**입니다. 0은 포지션 청산, −1은 자산 전액에 해당하는 매도 포지션을 뜻합니다. 모든 함수는 시점 `t`까지 주어진 값만 씁니다. 종가는 일정 간격으로 과거부터 정렬한 유한한 양수여야 합니다. `int` 또는 `float`을 쓰세요. 결측값이나 잘못된 가격을 넣으면 `ValueError`가 발생합니다. 일괄 계산 결과는 입력과 같은 길이의 리스트입니다. 관측값이 부족한 구간에 지표는 `None`, 전략은 `0.0`을 반환합니다. 빈 입력은 빈 리스트를 반환합니다.

공매도가 금지된 시뮬레이션에서는 `[max(x, 0.0) for x in w]`로 음수 비중을 없애세요. 여러 자산에 적용할 때는 전체 비중이 제약을 만족하도록 조정하세요. 주문 집행을 모의할 때는 체결 내역, 보유 한도, 호가 단위와 수수료를 반영해야 합니다.

## 전략별 사용법

`signal(name, prices, **params)`을 호출하거나 `apthq.signals`에서 같은 이름의 함수를 가져와 첫 인수에 `prices`를 넘기세요. `STRATEGIES`는 이름을 함수에 연결하는 딕셔너리입니다. 아래 첫 인덱스는 0부터 세며 전략이 판단을 시작할 수 있는 시점입니다. 이때 비중이 계속 0일 수도 있습니다. `w`는 `window`를 나타냅니다. 기간은 1 이상 2,147,483,647 이하의 정수이며 두 기간을 함께 쓰면 `fast < slow`여야 합니다.

| 함수와 가격 다음 인수의 기본값 | 첫 인덱스 | 판단 기준과 주의점 |
| --- | --- | --- |
| `cash()` | 0 | 수익률 0인 현금 상태를 유지합니다. 무거래 선택지를 평가하려면 직접 후보에 넣습니다. |
| `momentum(window=20, threshold=0.0)` | `w` | `w`구간 단순 수익률의 절댓값이 임계값을 넘으면 수익률 부호를 따릅니다. 임계값은 0 이상인 소수입니다. 경계 근처를 오가면 회전율이 높아집니다. |
| `breakout(window=20)` | `w` | 직전 `w`개 종가의 최고가를 넘으면 매수, 최저가를 밑돌면 매도합니다. 경계와 같거나 안쪽이면 기존 비중을 유지하므로 잘못된 돌파의 영향이 길어질 수 있습니다. |
| `reversion(window=20, entry=2.0, exit=0.5)` | `w-1` | 종가의 표준점수 z가 ±entry에 닿거나 더 벌어지면 반대 방향으로 진입합니다. 매수는 `z >= -exit`, 매도는 `z <= exit`에서 청산하고 반대 극단에 닿으면 즉시 방향을 바꿉니다. 긴 추세에 취약합니다. `w >= 2`, `0 <= exit < entry`여야 합니다. |
| `trend(fast=10, slow=30)` | `slow-1` | 단기 EMA에서 장기 EMA를 뺀 값의 부호입니다. 짧은 기간은 빠르게 반응하지만 횡보 중 잦은 반전을 일으킬 수 있습니다. |
| `rsi_reversion(window=14, lower=30.0, upper=70.0)` | `w` | lower 이하에서 매수, upper 이상에서 매도합니다. 50을 통과하면 청산하고 반대 극단에 닿으면 방향을 바꿉니다. 추세가 강하면 RSI가 극단에 머물 수 있습니다. `0 <= lower < 50 < upper <= 100`이어야 합니다. |
| `macd(fast=12, slow=26, smooth=9)` | `slow+smooth-2` | 두 EMA의 차이에서 그 차이의 `smooth`기간 EMA를 뺀 값의 부호입니다. 상승 속도만 둔화해도 매도 신호가 나올 수 있습니다. `smooth=1`이면 항상 0입니다. |
| `vol_momentum(window=20, risk_window=20, target=0.01)` | `max(w,risk_window)` | 모멘텀 부호에 `min(1, target / sd)`를 곱합니다. 최근 `risk_window >= 2`개 로그수익률의 표준편차와 한 구간당 양의 목표 변동성을 씁니다. 변동성이 0이면 배율은 1입니다. 가격 충격이 비중 축소보다 앞설 수 있습니다. |
| `regression_trend(window=20, min_r2=0.25)` | `w-1` | 로그 가격 회귀의 R²가 [0, 1] 범위의 `min_r2` 이상이면 기울기 부호를 따릅니다. `w >= 2`여야 합니다. 과거 적합도만으로 미래 가격을 예측하기는 어렵습니다. |
| `adaptive_trend(window=10, fast=2, slow=30)` | `w` | 카우프만 적응이동평균 변화량의 부호입니다. 일방향 움직임에 빠르게 반응해 방향 전환이 갑작스러울 수 있습니다. |
| `ensemble(window=20)` | `w` | 같은 `w >= 2`를 쓰는 모멘텀, 돌파, 회귀 추세의 평균입니다. 세 전략 모두 같은 방향의 위험을 질 수 있습니다. |

`first_valid_decision("momentum", window=4)`는 가격이 한 번도 움직이지 않아도 4를 반환합니다. 지연이 한 구간이면 첫 체결 가능 인덱스는 5이고 한 구간의 수익률을 재려면 인덱스 6까지 필요합니다. [전략 비교](research.ko.md)에서는 이 시점과 처음으로 0이 아닌 목표를 낸 시점, 첫 거래가 발생한 시점을 구분합니다.

표준점수의 평균과 모집단 표준편차 계산에 현재 종가가 포함됩니다. 따라서 표준점수 절댓값의 상한은 √(w−1)입니다. 관측값 네 개로 계산하면 진입 기준 2에 닿을 수 없습니다. 부동소수점 반올림에 따라 경계 근처 판단이 달라질 수 있습니다. 검증용 데이터를 분리하고 인접한 설정, 더 큰 비용, 더 긴 체결 지연에서 회전율과 안정성을 비교하세요.

## 지표별 사용법

`apthq.indicators`에서 가져옵니다. `values`에는 음수가 있어도 됩니다. 가격을 받는 함수에는 양수를 넣으세요.

| 함수 | 첫 인덱스 | 시점별 반환값 |
| --- | --- | --- |
| `sma(values, window=20)` | `w-1` | 현재 관측값을 포함한 이동평균 |
| `ema(values, window=20)` | `w-1` | 첫 단순평균 이후 α = 2/(w+1)로 갱신하는 지수이동평균 |
| `rolling_std(values, window=20)` | `w-1` | 분모에 `w`를 쓰는 모집단 표준편차 |
| `zscore(values, window=20)` | `w-1` | 현재 편차를 모집단 표준편차로 나눈 값. 구간 내 모든 값이 같으면 0 |
| `bollinger(values, window=20, width=2.0)` | `w-1` | `(평균 − width × 표준편차, 평균, 평균 + width × 표준편차)`, width ≥ 0 |
| `rolling_regression(values, window=20)` | `w-1` | 시간 인덱스를 독립변수로 쓰는 절편 포함 최소제곱회귀의 `(기울기, R²)`. 값이 모두 같거나 하나뿐이면 `(0, 0)` |
| `rsi(prices, window=14)` | `w` | 와일더 방식으로 평활한 상승폭이 평활한 전체 변동폭에서 차지하는 백분율. 두 방향의 변동폭이 모두 사라지면 50 |
| `donchian(prices, window=20)` | `w` | 현재 종가를 제외한 직전 `w`개 종가의 `(최저가, 최고가)` |
| `kama(prices, window=10, fast=2, slow=30)` | `w-1` | 단순평균에서 시작합니다. `w`구간 순변화의 절댓값을 변화량 절댓값의 합으로 나눠 효율을 구합니다. 움직임이 없으면 0입니다. 효율에 따라 장기와 단기 EMA 계수를 선형 보간한 뒤 제곱해 갱신 계수로 씁니다. |
| `atr(high, low, close, window=14)` | `w-1` | 직전 종가까지 포함한 고가와 저가의 차이를 와일더 방식으로 평활한 값입니다. 첫 구간은 고가와 저가만 씁니다. 세 입력은 길이가 같고 `low <= close <= high`여야 합니다. |

## 관측값이 하나씩 들어올 때

```python
from apthq.indicators import Donchian, EMA, RSI, RollingStats

channel, baseline = Donchian(20), EMA(30)
oscillator, stats = RSI(14), RollingStats(20)
for price in range(100, 142):
    bounds = channel.update(price)
    average = baseline.update(price)
    strength = oscillator.update(price)
    moments = stats.update(price)  # (평균, 표준편차)
    fit = stats.regression()  # (기울기, R²), 같은 가격을 다시 넣지 않음
    if bounds and average is not None and price > max(bounds[1], average):
        print(price, strength, fit)
```

독립된 시계열마다 새 객체를 만드세요. `update`의 분할 상환 시간 복잡도는 O(1)입니다. EMA와 RSI는 상수 공간을 씁니다. Donchian은 단조 큐를 씁니다. RollingStats는 스택 두 개에 중심 모멘트를 저장하고 결합해 큰 수의 뺄셈과 분산을 반복해서 차감할 때 생기는 오차를 줄입니다. 둘 다 O(min(관측 수, 기간)) 공간을 씁니다. 일괄 계산은 시간과 공간 모두 O(관측 수)입니다. 제곱할 때 넘칠 만큼 큰 수는 먼저 단위를 조절하세요.

## 설계 참고 자료

2026-12-12에 공개 웹에서 개념과 수식을 확인해 간소화한 구현입니다. 논문의 수익률은 이 구현에 그대로 적용되지 않습니다.

- [Moskowitz, Ooi & Pedersen, Time series momentum](https://doi.org/10.1016/j.jfineco.2011.11.003)에서 자산 자체의 과거 수익률 방향을 참고했습니다. 여기서는 사용자 지정 구간의 종가를 씁니다.
- [Moreira & Muir, Volatility Managed Portfolios](https://www.nber.org/papers/w22208)에서 높은 변동성에 대응해 비중을 줄이는 발상을 참고했습니다. 구현은 표준편차 역수에 비례하는 배율에 상한을 둡니다.
- ChartSchool의 [가격 채널](https://chartschool.stockcharts.com/table-of-contents/technical-indicators-and-overlays/technical-overlays/price-channels), [볼린저 밴드](https://chartschool.stockcharts.com/table-of-contents/technical-indicators-and-overlays/technical-overlays/bollinger-bands), [이동평균](https://chartschool.stockcharts.com/table-of-contents/technical-indicators-and-overlays/technical-overlays/moving-averages-simple-and-exponential), [KAMA](https://chartschool.stockcharts.com/table-of-contents/technical-indicators-and-overlays/technical-overlays/kaufmans-adaptive-moving-average-kama)를 참고했습니다. 채널은 종가 기준으로 구성하고 진입·청산 규칙은 별도로 정했습니다.
- [MACD](https://chartschool.stockcharts.com/table-of-contents/technical-indicators-and-overlays/technical-indicators/macd-moving-average-convergence-divergence-oscillator), [RSI](https://chartschool.stockcharts.com/table-of-contents/technical-indicators-and-overlays/technical-indicators/relative-strength-index-rsi), [ATR](https://chartschool.stockcharts.com/table-of-contents/technical-indicators-and-overlays/technical-indicators/average-true-range-atr)의 계산식도 ChartSchool에서 확인했습니다.
