# 학습과 거래를 분리한 페어 트레이딩

[English](pairs.en.md) · [구현](../apthq/pairs.py) · [시나리오 실행기](../examples/pairs_lab.py) · [테스트](../tests/test_pairs.py)

저장소 루트에서 `python3 -m examples.pairs_lab`을 실행하세요. 비용과 모수를 먼저 고정하고 독립적인 로그 랜덤워크, 정상 스프레드를 가진 공통 추세, 구조변화 시나리오를 비교합니다. 가격은 모두 합성 자료입니다. 외부 자료를 내려받거나 페어를 자동 선정하지 않습니다.

```python
from apthq.pairs import pairs_lab, pair_path, synthetic_pair

prices = synthetic_pair("break", n=300, seed=42)
lab = pairs_lab(
    **prices,
    formation=120,
    window=60,
    simulations=99,
    seed=104,
    options={"lag": 1, "fee_bps": 2, "slippage_bps": 1, "borrow_bps": 0.1},
)
print(lab["engle_granger"])
for method, row in lab["methods"].items():
    print(method, row["stats"]["total_return"], row["stats"]["turnover"], row["max_abs_z"])
path = pair_path(**prices, method="kalman", formation=120)
assert path["rows"][1]["beta"] == path["rows"][0]["filtered_beta"]
assert len(path["rows"]) == 180 and len(path["targets"]) == 300
```

## 추정, 검정, 거래

1. 양의 종가 Y와 X를 같은 시각과 통화로 맞추고 분할이나 갱신되지 않은 가격을 따로 처리하세요. 길이가 같은 두 벡터를 각각 최대 50,000행까지 받습니다. 처음 F개 행인 `formation`(기본 60, 최소 16)에서 헤지를 추정합니다. `pairs_lab`은 F번째 인덱스부터 빈 계좌로 시작합니다. 지연은 최소 한 구간이고 검증 가격은 lag + 2개 이상이어야 합니다. 기본값은 지연 한 구간, 수수료 1bp, 슬리피지 1bp입니다. 차입 비용·리밸런싱 밴드·ADV·청산 등은 `replay` 옵션으로 설정합니다. ADV는 초기 자산 단위입니다.
2. log Y = a + β log X + e를 적합합니다. 회귀 방향이 결과에 영향을 줍니다. `engle_granger(y, x, simulations=199, seed=42)`는 입력 전체를 쓰므로 직접 호출할 때 학습 구간까지만 자르세요. 두 시계열을 I(1)로 가정하고 Δe를 직전 e에 회귀합니다. 절편과 추가 시차는 없습니다. 표준오차로 나눈 기울기가 더 작은 음수일수록 잔차 정상성을 지지합니다. 추정한 잔차에 일반 회귀나 단변량 단위근 검정의 임계값을 적용하면 부적절합니다. [Engle–Granger 가정](https://www.statsmodels.org/stable/generated/statsmodels.tsa.stattools.coint.html)과 [MacKinnon의 임계값 연구](https://www.econ.queensu.ca/research/working-papers/1227)를 참고하세요.
3. 모의실험마다 로그 공간에서 추세 없는 독립 가우스 랜덤워크 두 개를 만들고 같은 표본 수로 두 회귀를 모두 다시 적합합니다. `pvalue`는 (관측 통계량 이하인 모의 통계량 수 + 1) / (모의 횟수 + 1)입니다. `critical_05`는 작은 순서대로 1부터 세어 floor(0.05 × (모의 횟수 + 1))번째 값입니다. 동점이면 p값을 보세요. 모의 횟수는 19~1,999이고 F × 모의 횟수는 200만 이하입니다. 이 귀무모형에 한정된 비교입니다. 자기상관, 비정규 충격, 추세, 다수 페어 탐색과 구조변화에 주의하세요. 검정 결과는 종목 선택이나 매매 여부를 자동으로 결정하지 않습니다.
4. `pair_path`의 `targets`는 전체 시계열에 맞춰 학습 중에는 0입니다. `rows[i]`는 F+i에 해당합니다. |z| ≥ entry(기본 2)에서 z 반대 방향으로 진입하고 편차가 exit(기본 0.5)까지 줄거나 중심선을 넘으면 청산합니다. 방향이 바뀌면 먼저 닫습니다. 매 시점 헤지 비율을 다시 적용하므로 β 변화도 회전율에 반영됩니다. 0 ≤ exit < entry여야 합니다.

| 방법 | t 시점의 헤지와 점수 |
| --- | --- |
| `ratio` | 기준선 β = 1입니다. 학습 구간 로그 비율의 평균과 표본 표준편차를 고정합니다. |
| `fixed` | 학습 구간의 OLS 계수와 잔차 표준오차를 고정합니다. |
| `rolling` | 현재 행을 제외한 [t−window, t)에서 OLS를 적합합니다. window는 기본 40, 범위 8~F입니다. 거래 행 수 × window는 200만 이하입니다. |
| `kalman` | 갱신 직전의 헤지 계수를 쓰고 예측 오차를 예측 표준편차로 나눕니다. 갱신된 계수는 다음 시점에 반영합니다. |

두 OLS 방식은 자유도 n−2로 잔차 오차를 추정합니다. 로그 X가 거의 상수이거나 잔차 변동이 지나치게 작으면 오류를 냅니다. `pairs_lab`은 방법별로 `replay` 통계량, β 진단, 최대 |z|와 순노출 절댓값 최대치를 제공합니다. 이 결과로 방법을 선택한다면 최종 평가 표본을 따로 남기세요.

## 실시간 필터와 사후 평활

[칼만 페어 모형](https://portfoliooptimizationbook.com/book/15.6-kalman-pairs-trading.html)에서 절편과 기울기는 랜덤워크입니다. 로그 X는 학습 구간의 평균과 모집단 표준편차로 표준화합니다. 초깃값은 학습 구간 OLS이며 초기 공분산은 r/F × I입니다. 매 시점 상태 공분산에 q × I를 더합니다. q는 `process_variance` ≥ 0(기본 1e−5), 측정 오차 분산 r은 로그 단위 제곱의 `observation_variance` > 0(기본 1e−4)입니다. 학습 구간에서 이 값들을 점검하세요.

`kalman_filter(y, x, formation, q, r)`는 거래 가격마다 한 행을 반환합니다. 원래 로그 좌표의 `beta`와 `intercept`는 t−1까지만 반영하고 `filtered_beta`와 `filtered_intercept`는 t까지 반영합니다. 미래 자료를 붙여도 앞부분은 그대로입니다. 별도 함수 `kalman_smoother`는 `smoothed_beta`와 `smoothed_intercept`를 제공합니다. [RTS 역방향 계산](https://users.aalto.fi/~ssarkka/course_s2014/handout6.pdf)이 이후 관측값으로 과거 추정치를 바꿀 수 있으므로 사후 분석에만 사용하세요. 매매 API에는 평활 계수를 넣을 수 없습니다.

## 기울기를 주문으로 변환하기

`pair_weights(beta, side=1, mode="log", price_y=None, price_x=None, gross=1)`은 Y, X 순서로 금액 비중을 반환합니다. 원래 벡터에 방향(−1, 0, +1)을 곱하고 절댓값의 합을 gross에 맞춥니다. 방향이 0이면 보유하지 않습니다.

| 방식 | 원래 노출과 해석 |
| --- | --- |
| `log`, `returns` | [1, −β]로 미소 로그가격 변화나 X 수익률에 대한 노출을 헤지합니다. 로그가격 회귀 기울기만으로 시장 베타 중립이 보장되지는 않습니다. |
| `levels` | Y 1단위와 X −β단위의 금액 노출은 [Pᵧ, −βPₓ]입니다. 두 가격 모두 양수로 넣으세요. |
| `equal_dollars` | [1, −1]로 순금액 노출 0을 목표로 합니다. |

현물 주식 계좌에서는 자산 × 비중을 각각의 체결 가격으로 나누고 주문 단위에 맞춘 뒤 차입, 총노출과 현금 한도를 재확인하세요. β가 음수이면 두 종목이 같은 방향일 수도 있습니다. 이 시뮬레이션은 소수 비중을 사용합니다. 실제 대차 가능 여부와 두 주문의 체결 시차는 별도로 모형화해야 합니다.

예제에서 공적분과 구조변화 시나리오는 처음 120개 관측값이 같고 모의 p값도 0.01로 같습니다. 인덱스 150에서 관계가 바뀌면 고정 헤지의 검증 최대 |z|는 약 4.01에서 12.26으로 커집니다. 학습 구간에서 강한 관계가 있어도 거래가 시작된 뒤 깨질 수 있습니다.
