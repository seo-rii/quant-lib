# 종목 간 팩터 진단

[English](factors.en.md) · [구현](../apthq/factors.py) · [테스트](../tests/test_factors.py) · [체결 비용 반영](research.ko.md)

`factor_report(prices, scores, horizons=(1, 5, 10), quantiles=3, lag=1)`은 한 시점에서 여러 종목에 매긴 점수를 평가합니다. 점수가 높을수록 기대수익률이 높다고 봅니다. 시간 × 자산 행렬 두 개를 시간순으로 정렬하고 같은 열은 항상 같은 종목에 대응시키세요. 가격은 양의 유한한 수여야 합니다. 점수에는 음수를 쓸 수 있습니다. Python에서는 지표를 계산하기 위한 초기 관측 구간처럼 점수가 없는 칸에 `None`을 넣습니다. 숫자 0은 유효한 점수입니다.

```python
from apthq.factors import factor_report, ranks

assert ranks([1, 2, 2, 3]) == [1.0, 2.5, 2.5, 4.0]
prices = [[95, 102, 95, 97], [100] * 4, [100, 110, 130, 140]]
scores = [[1, 2, 2, 3], [1, 2, 2, 3], [1, 2, 2, 3]]
out = factor_report(prices, scores, horizons=[1, 2], quantiles=2, lag=1)
one = out["horizons"]["1"]
assert one["ic_n"] == 1 and one["icir"] is None
assert abs(one["spread"] - 0.2) < 1e-12
assert out["horizons"]["2"]["rank_ic"] is None
```

### 예제 해석

시점 0에 점수를 확인합니다. 지연이 1이면 시점 1에 진입하고 보유 기간이 1이면 시점 2에 청산합니다. 종목별 비용 차감 전 수익률은 0%, 10%, 30%, 40%입니다. 가운데 두 종목은 동점이므로 두 분위에 각각 절반의 비중을 배분합니다. 하위 분위 수익률은 10%, 상위 분위는 30%입니다. 차이는 20%포인트입니다. 관측 가능한 미래 구간이 하나뿐이므로 표본표준편차와 ICIR은 정의되지 않습니다. 더 긴 보유 기간에는 수익률을 계산할 종점이 없습니다.

## 반환값 읽기

`horizons`의 문자열 키 h에 대해 시점 t의 점수와 비교하는 미래 단순 수익률은 P[t+lag+h]/P[t+lag] − 1입니다. 관측한 가격에 곧바로 체결할 수 있을 때만 lag를 0으로 두세요. 미래 수익률은 사후 평가용입니다. 진단 결과를 시점 t의 입력으로 사용하지 마세요.

| 필드 | 정의 |
|---|---|
| `available_rows`, `missing_scores` | 해당 기간에 수익률 계산이 가능한 시점 수와 최상위 항목에 기록한 전체 점수 결측 개수 |
| `rank_ic`, `ic_n` | 시점마다 점수와 미래 수익률의 스피어만 상관계수를 구한 뒤 동일 가중 평균한 값과 유효 시점 수입니다. 결측 종목은 제외하고, 남은 종목이 두 개 미만이거나 점수 또는 수익률이 전부 같으면 해당 시점을 제외합니다. |
| `ic_sd`, `icir`, `hit_rate` | 시점별 IC의 표본표준편차, 평균 IC를 이 표준편차로 나눈 값, IC가 양수인 시점의 비율입니다. 연율화하지 않으며 정의되지 않는 비율은 null입니다. |
| `quantile_returns`, `spread`, `spread_n` | 하위부터 상위까지 각 분위의 시점별 수익률 평균, 최상위와 최하위의 차이, 유효 시점 수입니다. 유효 점수가 분위 수 이상이고 점수 간 차이가 있어야 합니다. 수익률만 전부 같으면 차이를 0으로 집계합니다. |
| `signal_autocorrelation`, `autocorrelation_n` | t와 t+h에 공통으로 점수가 있는 종목만 다시 순위화한 뒤 구한 순위 상관계수 평균과 유효 시점 쌍의 수입니다. 체결 지연과 독립적으로 점수 행렬 전체를 씁니다. |

`ranks(values)`는 유한한 수를 받아 원래 순서대로 1부터 시작하는 순위를 반환합니다. 동점은 순위를 평균합니다. IC를 계산할 때 **양쪽** 모두 이 방식으로 순위를 구한 뒤 피어슨 상관계수를 계산합니다. 동점 그룹이 분위 경계에 걸리면 비례 배분합니다. 종목 3개를 2분위로 나누면 각 분위가 종목 1.5개 분량의 가중치를 받습니다. 두 행렬의 열 순서를 함께 바꿔도 결과는 유지됩니다.

기간별 `rank_ic`를 비교하면 예측력의 감쇠를 살펴볼 수 있습니다. 이와 별도로 `signal_lag1`은 점수 순서의 지속성을 측정합니다. AR(1) 근사하에서 `signal_half_life`는 log(0.5)/log(signal_lag1)이며 단위는 관측 간격입니다. 1시차 값이 0과 1 사이이고 다른 관측 시차의 값도 음수가 아니며 시차가 길어질수록 증가하지 않을 때만 계산합니다. 시차를 추가하면 결과가 달라질 수 있습니다. 순위가 오래 유지돼도 예측 IC가 낮을 수 있습니다.

## 실험 시 확인할 사항

표본 수를 확인하고 후보별로 같은 평가 기간을 비교하세요. 여러 시점을 보유한 미래 수익률끼리는 기간이 겹칠 수 있습니다. ICIR은 서술 통계이며 기간이 겹치면 독립 표본 가정이 깨집니다. 겹치지 않는 시점에서 비교하거나 연속 블록을 재표본추출하세요. 분위 차이에는 비용·공매도 제약·자본 정규화·거래 회전율이 반영되지 않습니다. 순성과 비교에는 `alpha_replay`를 쓰고, 직접 계산한 수치 점수는 `factor_report` 도구로 전달하세요. 결측 점수에는 Python `None` 또는 JSON `null`을 넣으세요.

행은 2~50,000개, 종목은 2개 이상, 행렬당 최대 200,000칸입니다. 시차는 중복 없는 양의 정수 1~16개이며 분위 수는 2~20개입니다. 행 × 종목 × 시차 개수는 1,000,000 이하여야 합니다. 각 시점의 순위 계산에는 O(N log N) 시간이 듭니다.

## 참고 자료

로컬 `kaist/lect/docs/quant/04_factor_research.md`의 신호 감쇠와 시점 정렬, `06_backtesting_and_diagnostics.md`의 IC·ICIR·분위 차이를 참고했습니다. 공개 [Alphalens 성과 진단 문서](https://alphalens.ml4trading.io/api-reference.html#module-alphalens.performance)에서도 순위 IC와 팩터 자기상관을 다룹니다. 동점의 비례 배분과 반감기 표시 조건은 위 명세를 따릅니다.

## 날짜 정렬과 불확실성

정렬한 dates와 details=True를 지정하면 결정일·체결 및 평가 인덱스·유효 종목 수·동점 분할 후 분위당 유효 질량·IC·분위 수익률을 반환합니다. 결측 IC는 None으로 남기고 후보 간 공통 날짜를 맞춰 비교합니다. hac_lags를 주면 기간별 **평균** IC의 불확실성을 계산합니다. 끝에서 미래 가격이 없는 행은 평가 대상에서 빠집니다.

```python
from apthq.factors import factor_report
from apthq.inference import hac_mean
from apthq.alpha import factor_experiment

p = [[1, 1], [2, 1], [2, 2], [2, 3]]
s = [[1, 2]] * 4
r = factor_report(p, s, [1], 2, lag=0, dates=list("abcd"), details=True, hac_lags=1)
assert r["horizons"]["1"]["observations"][0]["ic"] == -1
assert r["horizons"]["1"]["hac"]["nobs"] == 3
print(hac_mean([0.01, 0.02, -0.02], lags=1, benchmark=[0, 0.01, 0]))
print(factor_experiment(p, s, holding=2, cap=0.25, options={"fee_bps": 2})["stats"])
```

[Newey–West](https://www.nber.org/papers/t0055) 계산에서 z는 유효값의 평균을 뺀 값입니다. 결측은 시간 간격을 유지하고 z에만 0을 둡니다. Σz² + 2Σₖ(1−k/(L+1))Σₜ zₜ zₜ₋ₖ의 제곱근을 유효 날짜 수로 나누며 소표본 보정은 없습니다. 정규근사 구간은 충분한 등간격 표본, 약한 의존성, 타당한 결측 가정을 요구합니다. 상수 표본은 표준오차 0에 구간은 없고, 유효값이 둘 미만이거나 L 이상을 관측하지 못하면 insufficient입니다. h구간 중첩 수익률은 h−1을 포함해 여러 시차를 비교하세요. 의존성은 더 길 수 있습니다.

`neutralize`는 유효한 그룹 평균을 뺀 후 그룹 내 스타일을 재직교화 QR로 제거합니다. 특이한 설계는 거부합니다. `factor_experiment`에는 시점별 그룹·스타일·선택적 베타를 넣습니다. 당시 알고 있던 노출만 쓰세요. H개 진입 시점에 균등 배분해 예열 중 일부는 현금입니다. 종목 상한에 맞춰 비중을 일괄 축소하고 지연과 [비용](costs.ko.md)을 적용합니다. 매수 전용 제한은 중립성을 바꿉니다. 결측 점수는 새 진입에서 제외하고 기존 비중은 만기까지 둡니다. 전량 거래를 가정하므로 거래정지는 별도 주문 시뮬레이터에서 처리하세요. 평균 순위 변화는 공통 종목만 사용합니다. 순위가 같아도 비중 변동·청산·비용 때문에 회전율은 달라집니다. 총노출·순노출·베타·정규화 비중 제곱합은 실제 보유 비중으로 구합니다.

[정수 체결 예제](../examples/factor_trade.py)는 점수 3,1,2로 자본의 절반을 A에 배정합니다. 자본 1,000, 중간가 100, 호가 99/101에서 5개 주문 후 101에 3개 체결됩니다. 2개 취소 후 수수료 .303을 내고 104로 평가하면 순손익은 8.697입니다. 스프레드를 다시 차감하지 않습니다.

### 반올림 오차로 주문이 생기는 경우

`neutralize`에 `details=True`를 주면 `residuals`, 유효 관측 수, 스타일 행렬의 순위, 상태와 L2 노름을 반환합니다. 결측 점수의 위치는 유지합니다. 각 그룹에서 최솟값과의 차이를 구한 뒤 정밀 합산으로 평균을 빼므로 큰 기준값을 포함한 평균을 직접 뺄 때 생기는 오차를 줄입니다. 직교정규 기저로 스타일 성분을 두 번 제거합니다. [Python의 합산과 부동소수점 간격](https://docs.python.org/3/library/math.html#math.ulp)을 참고하세요.

`original_norm`은 유효 입력, `centered_norm`은 그룹 평균 제거 후의 크기입니다. `residual_norm`은 투영 후 **0으로 바꾸기 전** 잔차의 크기입니다. 입력값별 부동소수점 간격의 L2 노름을 두 배 한 값과 `centered_norm`의 10⁻¹²배 중 큰 값을 허용오차로 사용합니다. 점수 단위에 고정된 하한은 두지 않습니다. 수치상 차이가 없는 행은 `flat`, 잔차가 허용오차 이하면 `explained`, 유효값이 없으면 `missing`, 사용 가능한 신호는 `ok`입니다. 스타일 행렬의 순위가 부족하면 오류가 발생합니다.

```python
from apthq.alpha import factor_experiment
from apthq.inference import neutralize

x, styles = [1, 2, 3], [[1], [2], [3]]
fit = neutralize(x, styles=styles, details=True)
assert fit["status"] == "explained"
assert fit["residual_norm"] <= fit["tolerance"]
trial = factor_experiment(
    [[100] * 3] * 3, [x] * 3, styles=[styles] * 3, options={"lag": 0, "fee_bps": 2}
)
assert trial["stats"]["turnover"] == trial["stats"]["trading_cost"] == 0
```

`factor_experiment`의 `neutralization`에서 상태별 횟수와 최신 진단, 이번에 **새로 편입할** 비중을 확인할 수 있습니다. 신규 비중이 0이라도 아직 보유 기간이 끝나지 않은 이전 비중은 `latest_target`에 남습니다. 기존 보유분을 청산할 때는 비용이 발생할 수 있습니다.
