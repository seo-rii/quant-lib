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
- `buy_fee_bps`와 `sell_fee_bps`는 생략한 쪽만 `fee_bps`를 따릅니다. 명시적으로 0을 줄 수도 있습니다. `slippage_bps`는 양쪽에 적용합니다. 비용은 음수가 될 수 없습니다. `borrow_bps`는 공매도에 부과하는 별도 구간당 비용입니다. `financing_bps`는 빌린 현금 max(0, Σw − 1)에 부과하는 구간당 이자이고 `financing_cost`로 누적합니다. 공매도 대금이 매수를 충당한다고 보므로 130/30 포트폴리오에는 붙지 않습니다. CLI와 MCP에서 비중 시뮬레이션과 탐색의 `options`에 넣습니다.
- 시세 변동과 거래 보류 조건을 반영한 후 비중 변화량에 거래 직전 자산을 곱해 금액을 구합니다. 종목별로 따로 부과하고 마지막 청산은 최종 평가가에서 별도 주문으로 계산합니다. 비용은 초기 자본 단위로 누적됩니다. `trading_cost`는 `fee_cost`, `slippage_cost`, `impact_cost`의 합입니다. 대차 비용은 `borrow_cost`입니다. [자산 배분 비교](portfolio.ko.md)에서도 `options`에 `financing_bps`를 지정할 수 있습니다. 현금 차입 이자는 `financing_cost`에 따로 기록하며 순노출이 1 이하면 0입니다. 독립 검증 구간마다 초기 자본을 1로 재설정합니다.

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

## 이론 손익과 실제 손익의 차이 분해

[구현](../apthq/shortfall.py) · [회귀 테스트](../tests/test_shortfall.py)

```python
from apthq.shortfall import implementation_shortfall, cumulative_impact

fills = [{"quantity": 6, "price": 102, "fee": 1}]
r = implementation_shortfall(10, 100, 101, fills, 104)
assert [r[k] for k in ("delay", "execution", "missed", "fees")] == [6, 6, 16, 1]
assert r["total"] == r["paper_pnl"] - r["actual_pnl"] == 29
assert r["bps"] == 290
assert implementation_shortfall(10, 100, 101, [], 104)["total"] == 40

for n, expected in [(1, 20), (4, 10), (100, 2)]:
    costs = cumulative_impact([10000 / n] * n, adv=10000, impact_bps_at_adv=20)
    assert abs(costs["independent_cost"] - expected) < 1e-9
    assert abs(costs["cumulative_cost"] - 20) < 1e-9
```

`implementation_shortfall(quantity, decision, arrival, fills, terminal, multiplier=1)`은 모주문 하나를 평가합니다. 종목·모주문 ID·방향·기준 시각이 같은 자주문 체결을 모읍니다. 중복 체결을 제거하고 정정 내역을 먼저 반영하세요. 통화를 통일합니다. 모주문은 매수 양수, 매도 음수입니다. 각 체결에는 양의 정수 수량과 단위당 가격, 선택적으로 해당 체결의 총수수료를 넣습니다. 리베이트는 음수입니다. 계약 승수는 가격 차이와 명목금액에 적용합니다. 수수료는 이미 현금 단위입니다. Python은 최대 4,096건의 체결과 모주문 수량 10¹²개를 지원합니다.

방향 부호 s, 모주문 절대 수량 Q, 총체결량 F, 승수 m, 결정 가격 D, 도착 가격 A, 실제 체결 가중평균 가격 V, 종료 평가 가격 T로 둡니다. [CFA Institute의 기회비용 설명](https://www.cfainstitute.org/sites/default/files/-/media/documents/book/rf-publication/2015/rf-v2015-n4-1-pdf.pdf#page=43)을 참고해 다음 기준으로 나눕니다.

| 항목 | 현금 비용 | 예제 |
|---|---|---:|
| 체결분 지연 | s m F (A − D) | 6 |
| 도착 후 체결 비용 | s m F (V − A), 미체결 시 0 | 6 |
| 미체결분 기회비용 | s m (Q − F)(T − D) | 16 |
| 명시적 수수료 | 체결별 수수료 합계 | 1 |

결정 시점에 전량 매수했다고 가정하면 이익은 40입니다. 실제 체결된 6개는 수수료 차감 전 12, 차감 후 11의 이익을 냅니다. 차이는 29이며 10,000 × 29 / (m Q D) = 290bp입니다. 10개를 매도하면서 결정 100, 도착 99, 6개 체결가 98, 종료 96, 수수료 1인 경우에도 비용은 같습니다. D에서 수수료 없이 전량 체결하면 비용은 0입니다. 손실을 냈을 거래를 놓치면 기회비용은 음수가 됩니다. 이미 체결 내역에 반영된 손익을 설명하는 값이므로 다시 차감하면 중복입니다.

## 주문별 충격과 누적 충격 비교

같은 방향으로 나눈 **주문 금액**에 대해 C(X) = X × k/10,000 × √(X/ADV)로 둡니다. X는 누적 절대 거래대금이며 k는 거래대금이 ADV와 같을 때의 충격률(bp)입니다. `cumulative_impact(slices, adv, impact_bps_at_adv)`는 각 주문 금액 q마다 C(X + |q|) − C(X)를 부과합니다. 중간 항이 소거되어 같은 방향의 분할 방식과 무관하게 합계가 같습니다. 마지막 소액 주문도 반영하기 위해 세제곱 차를 인수분해합니다. 반면 주문별 독립 비용 Σ C(|q|)는 n등분할 때 1/√n에 비례해 줄어듭니다. 예제에서 전체 거래대금과 ADV가 각각 10,000일 때 1·4·100등분하면 독립 비용은 20·10·2이고 누적 비용은 모두 20입니다.

Python에서는 1~4,096개로 나눌 수 있습니다. 종목·방향·모주문이 바뀌면 별도로 집계합니다. 누적을 초기화할 시간 범위는 실험 전에 정해 고정합니다. 부호가 섞이면 오류입니다. [모주문 단위의 시장 충격 연구](https://arxiv.org/abs/1102.5457)를 참고한 민감도 계산으로 한 집계 구간 안에서 충격이 회복되지 않는다고 가정합니다. 영구적 변화, 시간에 따른 감쇠, 실제 체결 여부는 추정하지 않습니다. 같은 비용에는 한 가지 충격 모형을 사용하세요.
