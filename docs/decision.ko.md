# 유한기간 의사결정

[English](decision.en.md) · [구현](../apthq/decision.py) · [실습](../examples/decision_lab.py) · [테스트](../tests/test_decision.py)

## 기다리는 편이 유리한 경우

양의 신호와 재고 0에서 시작합니다. 재고는 0~1개이며 매번 한 개까지 사고팔 수 있습니다. 주문은 즉시 체결되고 매수와 매도에 각각 개당 2틱이 듭니다. 거래 후 보유한 재고마다 현재 신호에 따라 +3틱 또는 −3틱의 손익이 납니다. 다음 신호는 확률 p로 유지되고 나머지 경우 반전됩니다. 만기에 남은 재고는 개당 2틱을 내고 모두 팝니다.

```python
from apthq.decision import inventory_policy

for t, p in [(1, 0.9), (2, 0.2), (2, 1 / 3), (2, 0.9)]:
    out = inventory_policy(t, p)
    print(out["first_action"], round(out["value"], 6))
assert out["first_action"] == "buy"
assert abs(out["value"] - 1.7) < 1e-12
```

한 번 남았을 때 매수하면 3 − 2 − 2 = −1이고 현금을 보유하면 0입니다. 두 번 남았을 때 먼저 사면 당장 1틱을 얻습니다. 마지막에 한 개를 들고 있을 때 양의 신호가 유지되면 최선의 가치는 1, 반전되면 −2입니다. 따라서 진입 가치는 1 + p − 2(1−p) = 3p − 1입니다. p가 1/3을 넘을 때만 삽니다. 위 순서대로 결과는 0, 0, 0, 1.7입니다. [테스트](../tests/test_decision.py)는 1~3단계의 모든 조건부 정책을 열거해 대조합니다.

`inventory_policy(horizon, persistence, move=3, buy_cost=2, sell_cost=2, limit=1, initial_signal=1, initial_inventory=0, terminal=None, discount=1)`의 재고 상한은 1~127입니다. `states`에 있는 [신호, 재고] 순서를 `values`와 `policy`의 각 행에 사용합니다. 재고 0부터 상한까지의 만기 가치를 입력하면 기본 강제 청산 방식을 대체합니다. 남은 단계가 0이면 만기 가치와 행동 없음이 반환됩니다. 이 예제에서는 지연과 부분체결이 없고 현재 가격 변화량을 이미 안다고 가정합니다.

## 다른 의사결정 문제 만들기

`finite_horizon(horizon, terminal, actions, discount=1, no_order="hold", return_policy=True)`에는 `actions(t, state)` 함수 또는 시간 × 상태 표를 넣습니다. 가능한 행동만 `(이름, 즉시 기대보상, [(다음 상태, 확률), ...])` 형태의 리스트로 제공합니다. 다음 상태 목록이 비어 있으면 해당 보상을 받고 즉시 종료합니다. 그 외에는 확률 합이 1이어야 하며 상태 번호는 0부터 시작합니다. `terminal[s]`에는 만기에 상태 s에 도달했을 때의 가치를 넣습니다.

[유한기간 벨만 재귀식](https://introml.mit.edu/notes/dev/mdp.html)에 따라 즉시 기대보상과 할인한 조건부 다음 가치의 합을 최대화합니다. 보상·계속 가치·합계의 부동소수점 간격 중 큰 값의 8배 이내에서 동점이면 `no_order`를 우선하고 나머지는 먼저 나온 행동을 고릅니다. 만기 가치는 한 번만 반영합니다. 아래 [최적 정지](stopping.ko.md) 예제에서 행사하면 즉시 종료하고 기다리면 0.1을 냅니다.

```python
from apthq.decision import finite_horizon
from apthq.stopping import optimal_stopping

pay = [[1, 2], [2, 1], [0, 4]]
kernel = [[0.3, 0.7], [0.6, 0.4]]


def choices(t, s):
    return [("stop", pay[t][s], []), ("continue", -0.1, list(enumerate(kernel[s])))]


out = finite_horizon(2, pay[-1], choices, discount=0.94, no_order="stop")
ref = optimal_stopping(pay, kernel, cost=0.1, discount=0.94)
assert out["values"] == ref["values"][0]
assert out["policy"] == ref["actions"][:-1]
```

기간 T, 상태 수 S, 최대 행동 수 A, 행동당 최대 다음 상태 수 K일 때 시간은 O(TSAK), 두 시점의 가치 저장은 O(S)입니다. 정책을 저장하면 O(TS)가 추가됩니다. 초기 가치만 필요하면 `return_policy=False`를 사용합니다. 최대 512단계·256상태이며 단계와 상태의 곱은 10만 이하입니다. 한 칸에 행동은 최대 32개, 행동마다 다음 상태는 최대 256개, 전체 전이 항은 최대 200만 개입니다. 즉시 종료도 한 항으로 셉니다.

미래 보상과 전이를 결정하는 정보가 상태에 모두 들어 있어야 합니다. 낙폭에 벌점을 주려면 자산과 누적 고점을, 최대 낙폭이 목적이면 지금까지의 최대 낙폭도 상태에 넣습니다. 샤프 비율은 전체 수익률 분포에 의존하므로 구간별 샤프 비율을 더하면 목적이 달라집니다. 별도 평가 경로에서 산출하거나 필요한 누적 통계와 만기 목적함수를 명시적으로 정의하세요.
