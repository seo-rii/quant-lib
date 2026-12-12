# 지정가 주문 대기열과 체결 후 가격 변화

[English](making.en.md) · [시뮬레이터](../apthq/making.py) · [테스트](../tests/test_making.py) · [호가 계산](calculators.ko.md)

한 종목의 가격별 체결량과 외부 주문 취소량을 구분할 수 있으면 `passive_replay`를 씁니다. 현재 호가에 바로 체결하는 주문은 `replay_book`을 사용하세요. 중간가격만으로는 어떤 주문이 체결됐는지 알 수 없습니다.

## 체결 하나를 끝까지 따라가기

```python
from apthq.making import passive_replay

events = [
    {
        "kind": "place",
        "mid": 100,
        "id": "b",
        "side": "buy",
        "price": 99,
        "units": 3,
        "ahead": 4,
    },
    {"kind": "reduce", "mid": 100, "side": "buy", "price": 99, "units": 3},
    {"kind": "trade", "mid": 100, "side": "buy", "price": 99, "units": 5},
    {"kind": "mark", "mid": 97},
    {"kind": "cancel", "mid": 98, "id": "b"},
]
r = passive_replay(events, inventory_limit=3, cancel_fraction=0.5, horizons=[1, 2])
assert (r["filled_units"], r["cancelled_units"]) == (2, 1)
assert r["fills"][0]["spread_capture"] == 1
assert r["markouts"] == {"1": -2, "2": -1}
assert r["pnl"] == -2
```

99에 매수 주문을 놓을 때 앞에 4개가 있었습니다. 외부 취소 3개 중 절반을 내림한 1개가 내 앞에서 취소됐다고 가정합니다. 5개가 거래되면 남은 앞 수량 3개가 먼저 빠지고 내 주문 2개가 체결됩니다. 나머지 1개는 취소할 때까지 남습니다. 체결 시점의 중간가격보다 개당 1만큼 싸게 샀지만, 한 사건 뒤 중간가격이 97이 되어 매수가보다 2 낮아집니다. 마지막 현금은 −198이고 보유량 평가액은 196입니다. 체결 순간에는 유리했지만 최종 수수료 차감 전 손익은 −2입니다.

## 사건 입력 규칙

시간순으로 정렬한 딕셔너리 목록을 전달합니다. 모든 사건에는 `kind`와 양의 유한한 중간가격 `mid`가 필요합니다. 목록 순서가 시간을 나타냅니다. 가격 단위는 일관되게 맞추고 가능하면 정수 호가 단위를 쓰세요.

| kind | 추가 입력 | 처리 |
|---|---|---|
| `place` | `id`, `side`, `price`, `units`, `ahead` | 중간가격보다 낮게 매수하거나 높게 매도합니다. ID는 재사용하지 않는 비어 있지 않은 문자열입니다. 주문 수량은 양의 정수, 먼저 대기 중인 수량은 0 이상의 정수입니다. 같은 방향·가격에는 내 주문 하나만 둘 수 있습니다. |
| `trade` | `side`, `price`, `units` | **대기 중인 주문 방향**과 실제 거래된 양의 정수 수량을 전달합니다. 매도 주문이 매수 호가에 체결되면 `side="buy"`입니다. 같은 방향·가격에서 앞 수량을 먼저 소진하고 내 잔량 이내에서 체결합니다. |
| `reduce` | `side`, `price`, `units` | 외부 취소로 앞 수량을 최대 floor(units × cancel_fraction)만큼 줄입니다. 체결은 발생하지 않습니다. |
| `cancel` | `id` | 살아 있는 내 주문의 잔량을 취소합니다. 새로 주문할 때는 다른 ID와 새로 추정한 앞 수량을 씁니다. |
| `mark` | — | 평가 가격만 갱신합니다. |

주문할 때 현재 보유량에 매수 대기량을 전부 더해도 `inventory_limit` 이하여야 합니다. 현재 보유량에서 매도 대기량을 전부 빼도 한도의 음수 이상이어야 합니다. 한 방향만 전부 체결되는 경우를 고려합니다. 사건 입력이 잘못되거나 주문 한도를 초과하면 `ValueError`가 발생합니다. 중복 시장 메시지는 제거하고 거래소 지연은 사건 순서에 미리 반영하세요.

## 원장과 진단값

- 초기 보유량은 0, `initial_cash` 기본값은 0입니다. `maker_bps`가 양수면 체결 대금에 수수료를 부과하고 음수면 환급합니다. 최종 `pnl`은 현금 + 보유량 × 마지막 중간가격 − 초기 현금입니다. 보유분은 강제 청산 없이 평가합니다. 자금 조달, 증거금, 숨은 유동성, 청산 비용은 별도로 반영하세요.
- `placed_units`는 총주문량, `filled_units`는 체결량, `cancelled_units`는 내 취소량입니다. `open_orders`에는 주문별 잔량 `remaining`과 앞 수량 `ahead`가 있습니다. `fill_ratio`는 주문량 대비 체결량이고 `peak_inventory`는 보유량 절댓값의 최댓값입니다.
- `fills`에는 0부터 세는 사건 번호 `event`, 주문 `id`, 방향, 가격, 수량이 기록됩니다. 매수 부호 s를 +1, 매도를 −1로 두면 `spread_capture`는 s × (체결 당시 중간가격 − 체결가)입니다. h만큼 뒤의 `markout`은 s × (h번째 후속 사건의 중간가격 − 체결가)입니다. 둘 다 수수료 차감 전 개당 가격 차이입니다. 기본 `horizons=(1, 5)`은 주문과 취소까지 모든 사건을 셉니다.
- 시차마다 서로 다른 양의 정수를 넣습니다. 반환된 키는 문자열입니다. 미래 관측값이 부족하면 `None`을 씁니다. `markouts`는 시차별로 관측 가능한 체결만 수량 가중 평균합니다. 분모가 된 체결량은 `markout_units`에서 확인합니다. 미래 가격은 평가에만 사용하세요. 같은 주문 흐름에서 `cancel_fraction`을 0(기본값), 0.5, 1로 바꾸며 대기열 가정에 얼마나 민감한지 확인합니다.
- CLI와 MCP는 같은 인자를 받는 `passive_replay`를 제공하며 최대 10,000개 사건과 시차 16개를 지원합니다. 체결과 미체결 주문은 각각 마지막 10건까지 보여 주며 전체 건수는 `fills_count`와 `open_orders_count`입니다. `python3 -m apthq list passive_replay`로 스키마를 확인하세요. 전체 원장은 Python 함수로 조회합니다.

## 로컬 참고 자료

구현에서는 로컬 *Quant* 15장 호가창과 시장조성의 6~8절을 인용합니다. 대회 준비 중 로컬에 보관된 Udemy Business 강좌 4292024 *Cryptocurrency Algorithmic Trading with Python and Binance*의 029·084강 지정가 주문과 취소 관련 자막, `kaist/quant/docs/08_execution_and_operations.md`의 주문 생명주기와 부분 체결 예시를 참고했습니다. 대기열 가정과 체결 후 가격 변화의 정의는 이 시뮬레이터에서 별도로 정했습니다.

### 정수 계약 헤지

ETF와 선물을 묶을 때 `apthq.making`의 `hedge_order(34, 100, 100, future_multiplier=10, filled=-2)`는 이론 목표 −3.4계약을 −3으로 반올림해 1계약 매도를 요청합니다. 현재 잔여 노출은 금액 기준 1,400이고 전량 체결 시 400입니다. 현물 수량 × 승수 × 현물 가격 × 베타에 실제 선물 보유량 × 선물 가격 × 선물 승수를 더합니다. 통화를 통일하세요. 반올림 동점은 짝수로 처리합니다. 절대 계약 한도와 금액 기준 무거래 구간을 적용합니다. 체결 확인 후 재계산하세요. 베이시스 변화·이자·증거금은 제외합니다. MCP에서도 같은 이름을 씁니다.
