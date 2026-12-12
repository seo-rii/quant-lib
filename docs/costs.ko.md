# 체결 비용과 시장 수용력

[English](costs.en.md) · [비중 회계](research.ko.md) · [주문 예약](ledger.ko.md) · [계산 테스트](../tests/test_costs.py)

```python
from apthq.backtest import trade_cost, replay

quote = trade_cost(
    -2500, adv=10000, impact_bps_at_adv=20, buy_fee_bps=1, sell_fee_bps=3, slippage_bps=1
)
assert quote["trading_cost"] == 3.5 and quote["cash_change"] == 2496.5
p = [[100, 100], [101, 99], [102, 98], [100, 98]]
targets = [[0.4, -0.3]] * len(p)
stats = replay(
    p,
    targets,
    lag=1,
    adv=[10, 5],
    impact_bps_at_adv=[20, 30],
    fee_bps=2,
    sell_fee_bps=4,
    slippage_bps=1,
)["stats"]
print(stats["fee_cost"], stats["impact_cost"], stats["trading_cost"])
```

## 단위와 가정

- 주문 금액 Q는 매수·숏 청산이면 양수, 매도·공매도면 음수입니다. Q와 일평균 **거래대금**(ADV)은 같은 화폐 단위로 넣습니다. 예제는 ADV의 25%를 매도하므로 충격 20 × √0.25 = 10bp, 매도 수수료 3bp, 슬리피지 1bp입니다. 비용은 2,500 × 14/10,000입니다. `cash_change`에는 원금도 반영합니다.
- `replay`와 `backtest`에서는 ADV를 초기 자본으로 나눕니다. 초기 자본 100만 원, 거래대금 1,000만 원이면 `adv=10`입니다. 충격률은 `impact_bps_at_adv` × √(|Q| / ADV)입니다. 일간 변동성 σ를 소수로 넣고 η σ를 가정한다면 10,000 η σ bp로 환산하세요. 두 변수 모두 단일 값이나 가격 열 순서의 종목별 배열을 받습니다. 해당 시점에 알 수 있었던 추정치만 쓰세요. 기본값은 각각 ADV 1, 충격 0bp입니다.
- `buy_fee_bps`와 `sell_fee_bps`는 생략한 쪽만 `fee_bps`를 따릅니다. 명시적으로 0을 줄 수도 있습니다. `slippage_bps`는 양쪽에 적용합니다. 비용은 음수가 될 수 없습니다. `borrow_bps`는 공매도에 부과하는 별도 구간당 비용입니다. CLI와 MCP에서 비중 시뮬레이션과 탐색의 `options`에 넣습니다.
- 시세 변동과 거래 보류 조건을 반영한 후 비중 변화량에 거래 직전 자산을 곱해 금액을 구합니다. 종목별로 따로 부과하고 마지막 청산은 최종 평가가에서 별도 주문으로 계산합니다. 비용은 초기 자본 단위로 누적됩니다. `trading_cost`는 `fee_cost`, `slippage_cost`, `impact_cost`의 합입니다. 대차 비용은 `borrow_cost`입니다. 독립 검증 구간마다 초기 자본을 1로 재설정합니다.

제곱근 근사는 비용 민감도를 보는 용도입니다. 전량 체결과 일정한 유동성을 가정하고 이전 주문의 충격은 이월하지 않습니다. 분할 주문, 구간 내 지연, 영구적인 가격 변화는 모델링하지 않습니다. 호가 잔량을 소진해 얻은 체결가에 같은 충격을 중복 반영하지 마세요. 로컬 Quant 교재 6장과 [제곱근 근사의 한계를 다룬 Zarinelli 외 논문](https://arxiv.org/abs/1412.2152)을 참고했습니다.

## 동일한 길이의 구간에 주문 나누기

[`execution_schedule(quantity, periods, impact=1, risk=0, lot=1, caps=None, volumes=None, participation=1)`](../apthq/slicing.py)은 정수 수량을 받습니다. 매수는 양수, 매도는 음수입니다. 구간별 상한은 전체 주문량의 절댓값, 선택적으로 입력한 `caps[i]`와 `participation × volumes[i]`를 내림한 값 중 최솟값입니다. 다시 거래 단위의 배수로 내림합니다. `volumes`는 구간별 예상 거래 수량이며 앞서 사용한 일평균 거래대금과 단위가 다릅니다. 계획 시점에 알 수 있는 예상치만 쓰고 주문 직전의 유동성을 반영하세요.

```python
from apthq.slicing import execution_schedule

plan = execution_schedule(
    -103, periods=3, risk=0.2, lot=5, volumes=[100, 200, 200], participation=0.25
)
assert plan["slices"] == [-25, -40, -35]
assert plan["remaining"] == [-78, -38, -3]
assert sum(plan["slices"]) + plan["residual"] == -103
assert plan["temporary_cost"] == 3450 and plan["risk_penalty"] == 1507.4
```

우선 허용된 최대 거래 단위 수를 배정합니다. 상한이나 거래 단위 때문에 배정하지 못한 수량은 부호를 유지해 `residual`로 표시합니다. 이 제약 아래 **impact × Σqᵢ² + risk × Σxᵢ²**를 최소화합니다. qᵢ는 구간별 주문 수량이며 xᵢ는 해당 주문 직후의 부호 있는 잔량입니다. 최종 미배정 수량도 잔량에 포함합니다. 예제의 유효 상한은 [25, 50, 50]이고 목적함숫값은 4,957.4입니다. 수량 제곱당 일시적 충격 비용은 양수, 잔량 위험 비용은 0 이상이며 단위를 통일합니다. 구간 길이가 같다면 위험 계수에 위험 회피도와 구간당 가격 변화 분산의 곱을 쓸 수 있습니다. 위험 계수가 커지면 주문이 앞당겨집니다. 0이면 거래 단위와 상한에 맞춰 균등하게 나눕니다. 한계비용이 같으면 앞 구간을 우선합니다.

[최적화 검증](../tests/test_slicing.py)에서는 이전 구간들과 새 구간의 한계비용을 오름차순으로 병합하고 잔량 위험 비용을 더한 뒤 최소 비용 경로를 역추적한 결과를 전수 탐색과 비교합니다. 구간은 최대 128개이며 구간 수 × 배정할 거래 단위 수는 100만 이하입니다. 각 상한까지 모두 사용해야 해 계획이 유일하면 곱 제한을 적용하지 않습니다. 수량의 절댓값은 10¹² 이하의 정수입니다. 참여율은 0~1이며 1 미만이면 거래량 배열이 필요합니다. 대기열을 생략하고 전량 체결을 가정하므로 실제 체결량을 반영하고 미체결 주문을 예약한 뒤 다시 계획하세요.

위험과 비용의 관계는 [Almgren과 Chriss](https://www.smallake.kr/wp-content/uploads/2016/03/optliq.pdf)를 참고했습니다. 일시적 충격은 현재 체결 가격에 영향을 줍니다. 영구적 충격은 이후 가격에 남습니다. [시간에 따라 감쇠하는 충격](https://arxiv.org/abs/1901.02327)은 여러 구간에 걸쳐 사라집니다. 이 계획에는 단위당 선형인 일시적 충격만 적용해 총비용이 수량의 제곱에 비례합니다. 앞의 제곱근 근사는 주문마다 독립적으로 계산합니다. 같은 충격을 두 방식으로 중복 차감하지 마세요.
