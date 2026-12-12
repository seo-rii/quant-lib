# 체결과 회계 모델 선택
[English](accounting.en.md) · [처음으로](../README.ko.md)

|모델|단위와 체결|자금 및 취소|최종 평가와 수수료|
|---|---|---|---|
|replay|소수 비중·전량|노출 한도와 차입 비용|기본 청산, 비용 음수 불가|
|replay_book|정수 목표·잔량 내 IOC|잔고 부족 거부, 미체결 소멸|중간가, 음수 불가|
|passive_replay|정수 지정가·가격별 FIFO|음수 현금 가능, 취소 도착 시 반영|중간가, 리베이트 가능|
|order_ledger|다자산 정수 체결 확인|ACK까지 현금·재고 예약, 매수 전용|평가 별도, 음수 불가|
|C++ Ledger|단일 종목 Fill|차입 가능, 취소는 호출자 관리|호출자 평가, 음수 가능|

초기 현금 0이면 대기열 모델에서는 99 매수로 현금 −99가 가능하지만 예약 원장은 주문을 거절합니다. 평가 사건을 하나 끼우면 최종 손익이 같아도 한 사건 뒤의 markout이 달라집니다. 메시지 수가 다른 전략은 시장 사건이나 시각으로 비교하세요.

```python
from apthq.making import passive_replay
from apthq.ledger import order_ledger

base = [
    dict(kind="place", mid=100, id="b", side="buy", price=99, units=1, ahead=0),
    dict(kind="trade", mid=100, side="buy", price=99, units=1),
    dict(kind="mark", mid=97),
]
a, b = [
    passive_replay(seq, 1, horizons=[1])
    for seq in (base, base[:2] + [dict(kind="mark", mid=100)] + base[2:])
]
assert a["pnl"] == b["pnl"] == -2
assert (a["markouts"]["1"], b["markouts"]["1"]) == (-2, 1)
events = [
    dict(type="submit", order_id="b", symbol="A", side="buy", quantity=5, limit=100),
    dict(type="fill", order_id="b", fill_id="1", quantity=2, price=99),
    dict(type="cancel", order_id="b"),
    dict(type="fill", order_id="b", fill_id="2", quantity=1, price=99),
    dict(type="cancel_ack", order_id="b"),
]
assert order_ledger(1000, events[:4], fee_bps=10)["reserved_cash"] == 200.2
assert order_ledger(1000, events, fee_bps=10)["cash"] == 702.703
```

**손계산**. 현금 1,000, 보유량 0에서 100에 5개를 매수 주문하고 수수료는 10bp입니다. 매수는 현금을 잠그므로 예약 수량은 계속 0입니다. ACK 후 98로 평가하면 최종 자산은 702.703 + 3 × 98 = 996.703입니다.

|사건|현금|예약 현금|보유량|누적 수수료|
|---|---:|---:|---:|---:|
|관측|1000|0|0|0|
|주문|1000|500.5|0|0|
|99에 2개 체결|801.802|300.3|2|.198|
|취소 요청|801.802|300.3|2|.198|
|99에 1개 추가 체결|702.703|200.2|3|.297|
|ACK 및 평가|702.703|0|3|.297|

[주문 원장](ledger.ko.md) · [대기열](making.ko.md) · [거래 비용](costs.ko.md)

## 취소 요청과 확인 사이의 체결

[FIX 취소 경합](https://www.fixtrading.org/online-specification/order-state-changes/)을 두 관점에서 기록합니다. 현금 100, 수수료 0에서 99에 한 주를 주문하면 99를 예약합니다. 취소 요청 시점에는 예약과 대기열을 모두 유지합니다. 확인보다 체결이 먼저면 대기열의 주문은 사라집니다. 원장에 확인된 체결을 **한 번만** 반영하고 늦은 응답을 기록합니다. 대기열에는 취소할 주문이 없어 재취소하면 오류입니다. 큐의 예측만으로는 잔고를 바꾸지 않습니다.

```python
from apthq.ledger import order_ledger
from apthq.making import passive_replay

events = [
    dict(type="submit", order_id="b", symbol="A", side="buy", quantity=1, limit=99),
    dict(type="cancel", order_id="b"),
    dict(type="fill", order_id="b", fill_id="x", quantity=1, price=99),
    dict(type="cancel_ack", order_id="b"),
]
book = order_ledger(100, events)
assert (book["cash"], book["holdings"]["A"], book["late_cancel_replies"]) == (1, 1, 1)
queue = passive_replay(
    [
        dict(kind="place", id="b", mid=100, price=99, side="buy", units=1, ahead=0),
        dict(kind="trade", mid=100, side="buy", price=99, units=1),
    ],
    inventory_limit=1,
    initial_cash=100,
)
assert queue["cash"] == 1 and not queue["open_orders"]
```

부모 주문별 [집행 비용](costs.ko.md)은 실현 가격 차이와 놓친 수량을 나눠 설명합니다. 총비용이나 체결가에 포함된 스프레드를 원장 현금에서 다시 빼지 마세요.
