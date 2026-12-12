# 확률 게임
[English](probability.en.md) · [최적 정지](stopping.ko.md) · [가격 계산](derivatives.ko.md) · [C++](cpp.ko.md)

```python
from apthq.probability import bayes, beta_predictive, game_edge

assert abs(bayes([2, 1], [[0.1, 0.4]])[0] - 1 / 3) < 1e-10
print(beta_predictive(7, 1, draws=4)["pmf"])
r = game_edge([90, 110], [1, 1], [0.9, 0.1], 98, seed=42)
assert abs(r["edge_per_attempt"] + 3) < 1e-10
```

각 벡터의 상태 순서를 통일합니다. `bayes(prior, observations)`는 음수가 아닌 사전 가중치에 관측별 상태 우도를 로그 공간에서 누적한 뒤 정규화합니다. 관측이 서로 의존하면 이전 관측에 조건부인 우도를 넣으세요. 모든 상태에서 불가능한 관측은 오류입니다. MCP는 `posterior` 키로 반환합니다.

`beta_predictive(successes, failures, draws, alpha, beta)`는 기본 Beta(1,1)에 성공과 실패 횟수를 더합니다. 하나의 미지 확률을 공유하는 교환 가능한 미래 시행에서 k번 성공할 확률이 베타이항 분포 배열의 k번째 값입니다. 인덱스는 0부터 시작합니다. 시행 수는 라이브러리 0~10,000회, MCP 최대 512회입니다.

`game_edge(values, prior, fill_probabilities, price, side="buy", fee=0, samples=5000, seed=42)`는 한 단위 주문을 가정합니다. 수수료는 체결당 절대 금액입니다. 예제에서 사전 공정가치는 100, 체결 확률은 0.5, 체결 조건부 가치는 92입니다. 98에 사면 기대손실은 체결당 6, 시도당 3입니다. 정확한 값과 `simulation`, 추정 표준오차를 대조하세요. 드물게 체결될 경우 표본분산이 0이어도 위험이 클 수 있습니다. 두 방법 모두 입력한 상태 확률에 의존합니다. 로컬 Quant 교재 14장 3~5절과 7절을 참고했습니다.

[베타이항 분포 수식](https://docs.scipy.org/doc/scipy/tutorial/stats/discrete_betabinom.html)

## 결과가 늦게 확정되는 확률 예측 검증

[`probability_validation`](../apthq/probability.py)에는 결과를 알기 전에 만든 확률을 시간순으로 넣습니다. 학습 구간에서 이용 가능한 정보로 모델을 훈련하고 고정하세요. 이 Python 함수는 학습 구간에서 기초 발생률을 추정하고 별도 구간에서 확률을 보정한 뒤 마지막 평가 구간의 성과만 측정합니다. 외부에서 만든 예측에 미래 정보가 들어갔는지는 함수가 판별할 수 없습니다. [확률 보정 안내](https://scikit-learn.org/stable/modules/calibration.html)와 [회귀 테스트](../tests/test_calibration.py)를 참고하세요.

```python
from apthq.probability import probability_validation

p = [0.1, 0.9, 0.2, 0.3, 0.5, 1.0, 0.8, 0.9]
y = [0, 1, 0, 0, 1, 1, 1, 0]
params = dict(
    train=2,
    calibrate=4,
    bins=2,
    available_at=[1, 2, 3, 4, 5, 6, 7, 12],
    regimes=["history"] * 6 + ["quiet", "busy"],
    threshold=0.6,
    cost_bps=100,
    min_count=10,
)
early = probability_validation(p, y, as_of=8, **params)
late = probability_validation(p, y, as_of=12, **params)
assert early["test"]["pending"] == 1 and late["test"]["pending"] == 0
assert early["calibration"] == late["calibration"]
assert late["test"]["calibrated"]["brier"] == 0.3125
assert late["test"]["sizing"]["guarded"]["trades"] == 0
print(late["regimes"]["busy"]["raw"]["bins"])
```

학습 결과 두 건으로 추정한 기초 발생률은 0.5입니다. 보정 구간에서 상위 확률 구간의 두 건은 모두 성공했고 평활화한 추정 확률은 0.75입니다. 경계 시점 8에서는 평가 구간의 결과 한 건만 확인할 수 있습니다. 시점 12에서는 성공과 실패가 한 건씩입니다. 원래 예측의 브라이어 점수는 0.425, 보정 후 점수는 0.3125입니다. 두 건만으로 일반적인 개선 효과를 판단하기는 어렵습니다.

### 시점과 불확실성

- `train`과 `calibrate`는 의사결정 횟수입니다. 각 구간은 [0, train), [train, train + calibrate), [train + calibrate, min(as_of, N))입니다. 시점 t의 결과는 정수 0 또는 1이며 `available_at[t]`부터 이용할 수 있습니다. 기본값은 t + 1입니다. 결과나 공개 시점이 `None`이면 미확정으로 처리합니다. `as_of`의 기본값은 N이고 마지막 예측 이후에 결과가 나오면 N보다 크게 지정할 수 있습니다. 학습과 보정은 각 구간의 종료 시점에 고정하므로 뒤늦게 확정된 결과를 소급 반영하지 않습니다. 각 구간의 `count`와 `pending`을 함께 보세요.
- 같은 너비로 확률 구간을 나누고 왼쪽 경계를 포함합니다. 확률 1은 마지막 구간에 넣습니다. 학습 기초 발생률 r은 (성공 수 + 1)/(확정 건수 + 2)입니다. 보정용 `mapping`에는 (해당 구간 성공 수 + 2r)/(해당 구간 확정 건수 + 2)를 저장하며 빈 구간은 r을 씁니다. 평가 전에 변환표, 구간 수, 진입 기준과 거래 규모 설정을 고정하세요. 평가 결과를 보고 바꾸면 별도 최종 평가 데이터가 필요합니다.
- `test.raw`와 `test.calibrated`에서 브라이어 점수, 자연로그 손실, 기대 보정 오차와 관측값이 있는 확률 구간별 실제 빈도·평균 예측을 비교합니다. 로그 손실을 계산할 때만 확률을 [10⁻¹⁵, 1−10⁻¹⁵]로 제한합니다. `regimes`는 같은 보정표를 유지한 채 평가 사례를 입력한 시장 국면별로 나눕니다. 의사결정 당시에 알 수 있는 정보로 국면을 정하세요. 확정된 결과가 없으면 점수는 `None`입니다.
- `frequency_interval95`는 [윌슨 신뢰구간](https://www.itl.nist.gov/div898/handbook/prc/section2/prc241.htm)입니다. `*_iid_se`는 표본 표준편차를 √확정 건수로 나눈 값이며 두 건 미만이면 계산하지 않습니다. 각 통계는 보정표가 고정되어 있고 관측값이 서로 독립이라고 가정합니다. 자기상관, 예측 기간의 중첩, 결과에 따른 지연 차이, 발생률 변화가 있으면 해석에 주의하세요. 국면별 미확정 비율을 확인하고 기간이 겹치지 않는 의사결정이나 연속 시간 블록으로도 비교하세요.

### 같은 비용으로 거래 규모 축소 효과 비교

한 단위를 걸면 성공 시 `payoff`만큼 벌고 실패 시 한 단위를 잃습니다. 어느 경우든 거래액 한 단위당 c = `cost_bps`/10,000의 비용이 듭니다. 켈리 비중 f = p/(1+c) − (1−p)/(payoff−c)를 0과 `cap` 사이로 제한하고 확률이 `threshold` 미만이면 쉽니다. [Baker와 McHale의 확률 추정 오차 연구](https://doi.org/10.1287/deca.2013.0271)를 참고하세요. 이 예제는 보수적인 기준을 적용할 때 결과가 얼마나 바뀌는지 보여 줍니다.

| `test.sizing` 키 | 평가 전 고정한 방식 |
|---|---|
| `no_trade` | 거래를 쉬며 비용도 0입니다. |
| `raw_kelly`, `calibrated_kelly` | 원래 확률과 보정한 확률에 각각 f를 적용합니다. |
| `fractional` | 상한을 적용한 보정 비중에 `fraction`을 곱합니다. |
| `guarded` | 해당 보정 구간의 확정 건수가 `min_count` 미만이면 쉽니다. 그 외에는 보정 확률과 해당 보정 구간의 윌슨 하한 중 작은 값으로 비중을 정한 뒤 `fraction`을 곱합니다. |

예제에서 비용이 100bp일 때 보정 전략은 두 번에 걸쳐 각각 0.25를 걸고 비용을 차감한 뒤 0.005단위를 잃습니다. 비중을 절반으로 줄이면 손실은 0.0025이고 보수적인 전략은 거래를 쉽니다. `net_pnl`은 매번 같은 단위 예산을 기준으로 합산한 손익입니다. `mean_log_growth`는 거래를 쉰 경우까지 포함한 기회당 평균 로그 성장률입니다. 이 고정 금액 통계에는 결과가 확정된 기회만 포함합니다. 미결제 약정은 아래 자금 원장에서 따로 확인합니다.

기본 설정은 확률 구간 10개, 성공 보상 1, 비용 0, 비중 배율 0.5, 상한 0.25, 최소 확정 건수 10, 진입 기준 0입니다. 행은 3~50,000개, 확률 구간은 1~50개, 국면 이름은 최대 16개까지 받습니다. 학습과 보정에는 각각 확정된 결과가 한 건 이상 필요합니다. 0 ≤ c < payoff ≤ 10⁶, 0 < cap × (1+c) < 1이며 비중 배율과 진입 기준은 [0,1] 범위입니다.

제공된 독서 목록에서 연결되는 항목은 B5 `머신러닝 시스템 설계` 6.2.2·8.2.3절과 B7 `머신러닝 리스크 관리 with 파이썬` 3.1.3절입니다.

### 겹치는 의사결정에 필요한 현금 확보

`test.capital`은 각 정책을 독립적인 자금 원장으로 `as_of`까지 시뮬레이션합니다. 각 원장은 현금 한 단위로 시작합니다. `test.sizing`과 마찬가지로 주문 요청액은 **최초** 한 단위에 대한 비율입니다. 시점 t에는 t에 공개되는 결과를 먼저 정산하고 새 주문을 받습니다. 최대 손실인 주문액 × (1 + 비용률)을 묶어 둡니다. 실패하면 묶은 금액을 전액 소진하고 성공하면 주문액 × (1 + payoff)를 가용 현금으로 돌려줍니다. 비용은 한 번만 반영됩니다. 결과나 공개 시점이 없으면 전액을 계속 묶어 둡니다. 자산가치는 가용 현금과 원가 기준 미결제 약정액의 합입니다.

```python
from apthq.probability import probability_validation

settings = dict(train=2, calibrate=2, cap=0.25, available_at=[1, 2, 3, 4] + [10] * 6)
p, y = [0.99] * 10, [1] * 10
early = probability_validation(p, y, as_of=9, **settings)
late = probability_validation(p, y, as_of=10, **settings)
open_book = early["test"]["capital"]["raw_kelly"]
assert open_book["reserved"] == 1 and open_book["free_cash"] == 0
book = late["test"]["capital"]["raw_kelly"]
assert book["settled"] == 4 and book["rejected"] == 2
assert book["free_cash"] == 2 and book["reserved"] == 0
```

0.25씩 여섯 건을 동시에 내면 1.5단위가 필요하므로 네 건만 가능합니다. `reservation="scale"`은 주문액이 가용 현금을 초과하면 가능한 만큼 줄이고 현금이 남지 않았으면 거절합니다. `"reject"`는 조금이라도 부족하면 전액 거절합니다. `scaled`, `rejected`, `peak_reserved`, `open`을 확인하세요. 최종 평가 시점은 마지막 예측 이후로 지정할 수 있습니다. 시장 국면이 달라도 같은 자금을 쓰므로 원장은 전체 평가 구간에서만 제공합니다. [테스트](../tests/test_policies.py)에서 동일 시점 정산과 양의 비용도 확인합니다.

이 시뮬레이션은 지급액이 정해진 이진 결과와 고정 예산을 가정합니다. 낙폭 발생 확률을 제한하려면 별도의 [위험제약 켈리 모형](https://web.stanford.edu/~boyd/papers/kelly.html)이 필요합니다. [이중강건 방식](https://arxiv.org/abs/1503.02834)으로 다른 정책의 성과를 평가하려면 과거 행동 선택 확률, 충분한 행동 표본과 보상 모형이 필요합니다. 확률 예측과 이진 결과만으로는 그 정책을 따랐을 때의 성과를 식별할 수 없습니다.
