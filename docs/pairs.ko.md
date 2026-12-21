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
2. log Y = a + β log X + e를 적합합니다. 회귀 방향이 결과에 영향을 줍니다. `engle_granger(y, x, simulations=199, seed=42, lags=0)`는 입력 전체를 쓰므로 직접 호출할 때 학습 구간까지만 자르세요. 두 시계열을 I(1)로 가정하고 Δe를 직전 e에 회귀합니다. 절편은 없습니다. `lags`를 주면 그 수만큼 Δe의 시차를 회귀에 더하고 귀무 경로에도 같은 회귀를 적용합니다. 범위는 0 이상 min(12, (길이 − 4) // 2) 이하입니다. 증분에 자기상관이 있으면 시차 0의 검정은 크게 왜곡됩니다. 증분이 MA(−0.6)인 독립 랜덤워크 150개 관측을 120번 만들어 귀무 경로 99개로 검정하면 명목 5%에서 시차 0은 91%, `lags=4`는 4%를 기각했습니다. 표준오차로 나눈 기울기가 더 작은 음수일수록 잔차 정상성을 지지합니다. 추정한 잔차에 일반 회귀나 단변량 단위근 검정의 임계값을 적용하면 부적절합니다. [Engle–Granger 가정](https://www.statsmodels.org/stable/generated/statsmodels.tsa.stattools.coint.html)과 [MacKinnon의 임계값 연구](https://www.econ.queensu.ca/research/working-papers/1227)를 참고하세요.
3. 모의실험마다 로그 공간에서 추세 없는 독립 가우스 랜덤워크 두 개를 만들고 같은 표본 수로 두 회귀를 모두 다시 적합합니다. `pvalue`는 (관측 통계량 이하인 모의 통계량 수 + 1) / (모의 횟수 + 1)입니다. `critical_05`는 작은 순서대로 1부터 세어 floor(0.05 × (모의 횟수 + 1))번째 값입니다. 동점이면 p값을 보세요. 모의 횟수는 19~1,999이고 F × 모의 횟수는 200만 이하입니다. 이 귀무모형에 한정된 비교입니다. 자기상관, 비정규 충격, 추세, 다수 페어 탐색과 구조변화에 주의하세요. 검정 결과는 종목 선택이나 매매 여부를 자동으로 결정하지 않습니다.
4. `pair_path`의 `targets`는 전체 시계열에 맞춰 학습 중에는 0입니다. `rows[i]`는 F+i에 해당합니다. |z| ≥ entry(기본 2)에서 z 반대 방향으로 진입하고 편차가 exit(기본 0.5)까지 줄거나 중심선을 넘으면 청산합니다. 방향이 바뀌면 먼저 닫습니다. 매 시점 헤지 비율을 다시 적용하므로 β 변화도 회전율에 반영됩니다. 0 ≤ exit < entry여야 합니다.

`lags > 0`일 때 직전 잔차와 잔차 변화량의 시차 변수들이 수치 정밀도 범위에서 선형 종속이면 `engle_granger`가 `ValueError`를 냅니다. 가격이 주기적으로 반복되는지 확인하고 시차 수를 줄이는 방법을 검토하세요.

| 방법 | t 시점의 헤지와 점수 |
| --- | --- |
| `ratio` | 기준선 β = 1입니다. 학습 구간 로그 비율의 평균과 표본 표준편차를 고정합니다. |
| `fixed` | 학습 구간의 OLS 계수와 잔차 표준오차를 고정합니다. |
| `rolling` | 현재 행을 제외한 [t−window, t)에서 OLS를 적합합니다. window는 기본 40, 범위 8~F입니다. 거래 행 수 × window는 200만 이하입니다. |
| `kalman` | 갱신 직전의 헤지 계수를 씁니다. z는 예측 오차를 그 이전 예측 오차들의 제곱평균제곱근으로 나눈 값입니다. 갱신된 계수는 다음 시점에 반영합니다. |

칼만 z의 척도는 `z_scale`로 정합니다. 기본값 `"empirical"`은 학습 구간에서 필터를 한 번 돌려 얻은 예측 오차 제곱합 / (F−2)에서 시작하고, 거래 구간에서는 t 이전 오차만으로 가중치 1/F의 지수평균을 갱신합니다. 행마다 `innovation_scale`로 그 값을 줍니다. `"model"`은 모형의 예측 표준편차 √`innovation_variance`로 나눕니다. 이 값은 q와 r에 좌우되어, 합성 공적분 자료에서 z의 표준편차가 0.36~0.71에 그쳤고 `entry=2`로는 거의 진입하지 못했습니다. 기본 척도에서는 0.94~1.04입니다. 계수와 `innovation_variance`는 두 방식에서 같습니다.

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

## 변화 탐지와 대응 정책 분리하기

여러 페어를 검정하기 전에 [test_budget](multiple.ko.md)으로 가능한 최소 p값과 Holm의 첫 임계값을 비교하세요. 학습 구간에서 검정을 통과해도 이후 관계가 바뀔 수 있습니다. [변화 탐지 모듈](../apthq/change.py)은 경보와 선택적 거래 중단을 분리합니다.

```python
from apthq.change import pair_alarm, stop_on_alarm
from apthq.pairs import pair_path, synthetic_pair
from apthq.backtest import replay

data = synthetic_pair("weak_break", n=300, seed=20000)
alarm = pair_alarm(**data, formation=120, threshold=38.511602783372275)
base = pair_path(**data, formation=120, method="fixed")["targets"]
stop = stop_on_alarm(base, alarm["first_alarm"])
prices = list(zip(data["y"], data["x"]))
for target in (base, stop):
    print(replay(prices[120:], target[120:], lag=1, fee_bps=1, slippage_bps=1)["stats"])
```

`pair_alarm`은 처음 F개 행으로 로그가격 헤지를 고정합니다. 학습 잔차 e로 절편 없이 φ = Σ eₜ eₜ₋₁ / Σ eₜ₋₁²를 추정합니다. `prewhiten=False`면 φ = 0으로 두고 원잔차를 씁니다. 척도 s는 F−1개 오차 eₜ − φ eₜ₋₁의 제곱평균제곱근입니다. 계수와 척도를 고정하고 학습 마지막 잔차를 초깃값으로 삼아 t = F부터 감시합니다.

[NIST 누적합 관리도](https://www.itl.nist.gov/div898/handbook/pmc/section3/pmc323.htm)를 참고했습니다. `CUSUM(threshold, k=0.5).update(u)`에 u = (eₜ − φ eₜ₋₁)/s를 넣습니다. 둘 다 0에서 시작해 plus = max(0, plus + u − k), minus = max(0, minus − u − k)로 갱신합니다. 한 번 갱신할 때 시간과 메모리는 일정합니다. 두 값 중 하나라도 처음 h를 초과할 때만 참을 반환하고 경로 최댓값을 계속 기록합니다. `cusum(values, threshold)`은 이미 표준화한 입력을 받습니다. 인덱스는 0부터 세며 `pair_alarm`은 전체 자료의 절대 인덱스 또는 null을 반환합니다. φ를 추정해도 오차가 독립이라는 보장은 없습니다.

`stop_on_alarm`은 원본 목표 비중을 보존하고 경보 행부터 끝까지 목표를 0으로 지정합니다. 지연이 한 구간이면 체결 가능한 경우 다음 구간에 청산됩니다. 그 전까지 기존 보유분이나 대기 주문에서 추가 손실이 생길 수 있습니다. 신규 진입 차단, 점진적 축소, 대기 후 재추정은 각각 따로 검증할 정책입니다.

## 합성 실험 재현

```sh
python3 -m examples.change_lab --trials 20
python3 -m examples.change_lab --trials 2000
```

[실행기](../examples/change_lab.py)는 19~2,000회를 받습니다. 20회는 동작 확인용입니다. 아래 수치는 시나리오별 2,000회 결과입니다. 가격은 300개이고 F = 120입니다. 인덱스 150에서 로그 Y의 관계가 바뀝니다. `weak_break`는 같은 충격에서 안정 경로와 변화 경로의 로그 Y 차이를 1/4만 반영합니다. 특정한 인위적 변화에 대한 실험입니다.

안정 경로 시드 0~1,999에서 탐지 방식별 경로 최댓값을 정렬해 ceil(0.95 × 2,001) = 1,901번째 값을 h로 정합니다. 탐지 평가는 시드 10,000~11,999를 씁니다. 인덱스 150 이전 경보가 조기 경보입니다. 지연은 변화 시점 이후에 탐지한 경우에만 경보 인덱스에서 150을 뺍니다. 경보가 전혀 없으면 미탐입니다. 두 변화 시나리오의 조기 경보 수는 같습니다.

| 입력 | h | 안정 경로 오경보 | 조기 경보 | 지연 중앙값, 강 / 약 | 미탐, 강 / 약 |
| --- | --- | --- | --- | --- | --- |
| raw | 5 | 1,994 | 1,189 | 0 / 1 | 0 / 0 |
| raw | 109.9916 | 103 | 0 | 5 / 22 | 2 / 156 |
| AR(1) | 38.5116 | 94 | 0 | 2 / 14 | 0 / 142 |

거래 결과는 별도 시드 20,000~21,999로 평가합니다. 같은 가격으로 기본 정책과 보정한 AR(1) 경보 후 영구 중단 정책을 짝지어 비교합니다. 고정 헤지, 진입 2, 청산 0.5, 지연 1, 수수료 1bp, 슬리피지 1bp, 차입 비용 0, 마지막 청산을 적용합니다. 화살표는 기본에서 중단으로 바꿀 때의 평균값입니다. 효용은 순누적수익률에서 최대낙폭을 뺀 값입니다. 회전율은 거래한 노출의 절댓값 합계입니다.

| 경로 | 순수익률 % | 최대낙폭 % | 회전율 | 효용 % | 순수익 차이 ± 모의 표준오차, bp |
| --- | --- | --- | --- | --- | --- |
| cointegrated | 3.644 → 3.601 | 0.841 → 0.833 | 15.35 → 15.18 | 2.803 → 2.769 | −4.23 ± 0.77 |
| weak_break | 1.045 → 0.905 | 2.512 → 1.377 | 9.26 → 6.53 | −1.467 → −0.472 | −13.98 ± 3.69 |
| break | 0.788 → 0.506 | 5.873 → 1.506 | 7.24 → 4.60 | −5.084 → −1.001 | −28.28 ± 10.04 |

강한 변화에서 중단 정책은 수익률 기준 960승, 1,035패, 5무입니다. 정책별 하위 5% 경로 평균 손실은 13.23%에서 11.72%로 낮아집니다. 낙폭이 줄어드는 동시에 평균 수익률도 낮아집니다. 짝지은 몬테카를로 표준오차는 경로별 차이의 표본표준편차를 √2,000으로 나눈 값입니다. 보정된 임계값을 고정한 조건부 결과여서 임계값 추정 및 모형의 불확실성은 빠집니다. 감시 기간, 잔차 과정, 경보 초기화 정책이 바뀌면 다시 보정하세요.

## 첫 경보 이후 대응 비교

`alarm_policies`의 `continue`는 기존 고정 헤지를 유지한다. 첫 경보 시 `no_entry`는 직전 포지션의 정상 청산까지만 허용한다. 아래 `taper`는 네 번의 결정에 걸쳐 직전 목표를 선형으로 축소한다. `exit`는 즉시 목표를 0으로 둔다. `reform`은 목표를 0으로 두고 경보 다음 32개 관측으로 한 번 다시 적합한다. 경보 후 33번째 관측부터 재진입할 수 있다. 두 번째 경보에는 반응하지 않는다. 실제 체결에는 재생기의 지연이 적용된다.

```python
from apthq.backtest import replay
from apthq.change import alarm_policies
from apthq.pairs import synthetic_pair

p = synthetic_pair("break", 300, seed=20000)
trial = alarm_policies(**p, formation=120, threshold=38.5116, taper=4, refit=32)
market = list(zip(p["y"][120:], p["x"][120:]))
for name, targets in trial["targets"].items():
    out = replay(market, targets[120:], lag=1, fee_bps=1, slippage_bps=1, liquidate=True)
    print(name, out["stats"]["total_return"], out["stats"]["max_drawdown"])
```

위 표는 유지와 중단 두 정책을 비교했다. 과거 목표의 불변성은 [테스트](../tests/test_change.py)로 확인한다. 큰 변화 경로에서 낙폭 벌점 계수를 λ로 두면 평균 효용 차이는 약 −0.2828 + 4.3661λ%p다. 순위가 바뀌는 0.065 부근은 이 생성기와 평가 구간에 의존한다.
