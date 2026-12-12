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

이 모델은 비용 민감도를 보는 용도입니다. 전량 체결과 일정한 유동성을 가정하고 이전 주문의 충격은 이월하지 않습니다. 분할 주문, 구간 내 지연, 영구적인 가격 변화는 모델링하지 않습니다. 호가 잔량을 소진해 얻은 체결가에 같은 충격을 중복 반영하지 마세요. 대회 전 로컬 Quant 교재 6장과 [제곱근 근사의 한계를 다룬 Zarinelli 외 논문](https://arxiv.org/abs/1412.2152)을 참고했습니다.
