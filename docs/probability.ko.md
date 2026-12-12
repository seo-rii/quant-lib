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

`game_edge(values, prior, fill_probabilities, price, side="buy", fee=0, samples=5000, seed=42)`는 한 단위 주문을 가정합니다. 수수료는 체결당 절대 금액입니다. 예제에서 사전 공정가치는 100, 체결 확률은 0.5, 체결 조건부 가치는 92입니다. 98에 사면 기대손실은 체결당 6, 시도당 3입니다. 정확한 값과 `simulation`, 추정 표준오차를 대조하세요. 드물게 체결될 경우 표본분산이 0이어도 위험이 클 수 있습니다. 두 방법 모두 입력한 상태 확률에 의존합니다. 대회 전 로컬 Quant 교재 14장 3~5절과 7절을 참고했습니다.

[베타이항 분포 수식](https://docs.scipy.org/doc/scipy/tutorial/stats/discrete_betabinom.html)
