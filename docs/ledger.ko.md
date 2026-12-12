# 여러 종목의 공유 현금과 미체결 주문

[English](ledger.en.md) · [구현](../apthq/ledger.py) · [테스트](../tests/test_ledger.py)

`order_ledger(initial_cash, events, holdings=None, fee_bps=0, buy_fee_bps=None, sell_fee_bps=None)`는 모의 세션 하나의 이벤트를 시간순으로 받습니다. 여러 종목이 현금을 공유합니다. 초기 현금은 0 이상이고 종목별 초기 보유 수량을 정수로 지정할 수 있습니다. 호출마다 최종 요약을 반환합니다. 중간 상태를 확인하려면 메모리에 `OrderLedger` 객체를 유지하세요. 두 방식 모두 오프라인에서 동작합니다.

```python
from apthq.ledger import order_ledger

events = [
    {
        "type": "submit",
        "order_id": "a",
        "symbol": "A",
        "side": "buy",
        "quantity": 5,
        "limit": 100,
    },
    {"type": "cancel", "order_id": "a"},
    {"type": "fill", "order_id": "a", "fill_id": "f1", "quantity": 2, "price": 99},
    {"type": "cancel_ack", "order_id": "a"},
]
pending = order_ledger(1000, events[:3], holdings={"B": 3}, fee_bps=10)
assert pending["reserved_cash"] == 300.3
assert pending["available_cash"] == 501.502
final = order_ledger(1000, events, holdings={"B": 3}, fee_bps=10)
assert final["available_cash"] == 801.802
assert final["holdings"] == {"A": 2, "B": 3}
```

매수 시 500.5를 예약합니다. 취소 대기 중 2개가 체결되어 거래대금 198과 수수료 0.198을 차감합니다. 남은 3개에 해당하는 300.3은 취소 확인까지 유지합니다. 이때 B 종목도 매수하려면 가용 현금 안에서 주문해야 합니다.

## 이벤트 형식

모든 이벤트에 `type`과 원래 주문을 가리키는 `order_id`가 필요합니다. 주문 ID는 세션 내에서 유일합니다. 아래에 명시된 추가 필드만 사용할 수 있습니다.

| 종류 | 추가 필드 | 처리 |
|---|---|---|
| submit | symbol, side (buy/sell), quantity, limit | 매수는 지정가 × 수량 × (1+매수 수수료율)을, 매도는 보유 수량을 예약합니다. 주문 ID를 재사용할 수 없습니다. |
| fill | fill_id, quantity, price | 이번 체결분만 넣습니다. 해당 수량의 원래 예약액을 해제하고 실제 체결가로 결제합니다. 매수는 지정가 이하, 매도는 지정가 이상이어야 합니다. |
| correct_fill | fill_id, ref_fill_id, price | 현재 유효한 체결을 참조하는 가격 정정 사건을 추가합니다. |
| cancel | 선택적 cancel_id | 응답 전까지 예약을 유지하고 체결을 받습니다. 주문당 취소 요청 하나만 대기할 수 있습니다. 재시도에는 새 cancel_id가 필요합니다. |
| cancel_ack | 요청에 지정한 경우 동일한 cancel_id | 남은 주문을 전부 취소하고 예약을 해제합니다. |
| cancel_reject | 요청에 지정한 경우 동일한 cancel_id | 취소 요청만 거절합니다. 남은 주문과 예약은 유지합니다. |
| reject | 없음 | 잔여 주문을 종료하고 예약을 해제합니다. 앞선 체결은 유지합니다. |

동일한 (fill_id, order_id, quantity, price)가 반복되면 종료 후에도 한 번만 반영합니다. 같은 체결 ID의 내용이 바뀌면 ValueError입니다. 취소 대기 중 전량 체결되거나 주문이 거절되면 그 결과가 우선합니다. 뒤늦게 도착한 일치하는 취소 응답 한 건은 잔액 변경 없이 late_cancel_replies만 늘립니다. 미등록·종료된 주문 참조, 중복 주문, 불일치 응답, 차입, 공매도, 잔량 초과 체결은 재생을 중단합니다. 거래소별 정정 내역과 순서는 먼저 정리하세요.

## 결과 해석

- cash는 예약액 reserved_cash를 포함하며 두 값의 차이가 available_cash입니다. 종목별 available_units는 holdings에서 reserved_units를 뺀 수량입니다. open_orders에는 pending_cancels도 포함됩니다. submitted는 open_orders, filled_orders, cancelled_orders, rejected_orders의 합입니다. 일부 체결된 주문은 최종 상태에 따라 집계합니다.
- turnover는 체결대금 절댓값의 합입니다. fees는 방향별 수수료를 0이라도 명시하면 그 값을 쓰고 생략하면 fee_bps를 따릅니다. 수수료율은 0 이상 10,000 미만의 bp입니다. 입력 소수를 내부에서 분수로 계산해 누적 반올림 오차를 막고 요약에서만 금액을 실수로 변환합니다. 즉시 결제를 가정하며 거래소 반올림, 세금, 시가 평가, 증거금은 제외합니다.
- Python은 이벤트 10,000개, MCP는 1,024개까지입니다. 종목은 128개까지이며 ID와 종목명은 빈칸으로만 구성할 수 없고 최대 256자입니다. 수량 입력은 건당 최대 10¹²개, 금액 입력은 최대 10³⁰입니다. 주문·체결 수량은 양의 정수입니다. 재생은 이벤트 수에 비례하는 시간이 걸리며 중복 확인을 위해 세션 내 ID를 유지합니다.

로컬 퀀트 강의 8·18장에서 주문 체결, 부분 체결, 이벤트 중복 처리를 참고했습니다. 위 이벤트 형식과 회계 기준은 모의 실험용이므로 사용할 이벤트 데이터와 결제 규칙에 맞춰 조정하세요.

## 한 건씩 반영하고 체크포인트에서 재개하기

`OrderLedger(initial_cash, holdings=None, fee_bps=0, buy_fee_bps=None, sell_fee_bps=None)`는 일괄 처리와 같은 초기 잔고와 요율을 받습니다. 한 곳에서 순서대로 갱신하세요. `apply(event)`는 한 건을 검증해 반영한 뒤 독립된 `summary()` 사본을 반환합니다. `ValueError`가 발생하면 상태, 집계값, ID 기록이 모두 그대로입니다. 일괄 처리도 같은 메서드를 사용합니다. 상태 변경에는 평균 상수 시간의 사전 연산을 쓰고 요약에는 최대 128개 종목을 복사합니다. 갱신하거나 복원할 때 이전 사건을 다시 재생하지 않습니다.

```python
import json
from apthq.ledger import OrderLedger

book = OrderLedger(101, fee_bps=10)
book.apply(dict(type="submit", order_id="b", symbol="A", side="buy", quantity=1, limit=100))
book.apply(dict(type="cancel", order_id="b"))
book = OrderLedger.restore(json.loads(json.dumps(book.snapshot())))
assert book.summary()["reserved_cash"] == 100.1
trade = dict(type="fill", order_id="b", fill_id="f", quantity=1, price=100)
book.apply(trade)
book.apply(dict(type="cancel_ack", order_id="b"))
book.apply(dict(type="correct_fill", order_id="b", ref_fill_id="f", fill_id="c", price=99))
out = book.apply(trade)
assert out["cash"] == 1.901 and out["fees"] == 0.099
assert out["corrected_fills"] == out["duplicate_fills"] == out["late_cancel_replies"] == 1
```

예제는 취소 확인 전에 전량 체결됩니다. 가격을 정정하려면 새 `fill_id`, 기존 `order_id`, 현재 유효한 `ref_fill_id`, 새 체결가 `price`를 담은 `correct_fill`을 추가합니다. 종료된 주문도 현금·거래대금·수수료에 차액을 반영합니다. 체결 수량·보유량·미체결 예약은 유지합니다. 다시 정정할 때는 직전 정정 ID를 참조합니다. 오래된 참조, 지정가 위반, 예약 현금 부족은 거부합니다. 같은 체결이나 정정을 그대로 다시 보내면 `duplicate_fills`만 늘어납니다. 원본 이벤트 기록을 보존하세요. 체결 무효와 수량 정정은 외부에서 처리합니다. 정정 참조 방식은 [FIX 주문 상태 변경 문서](https://www.fixtrading.org/wp-content/uploads/download-manager-files/FIX-Latest-as-of-EP284-Order-State-Changes.pdf)를 참고했습니다.

`snapshot()`은 정확한 분수 문자열, 수락한 사건 수, 진행·종료된 주문, 취소 요청, 대기 중인 응답과 체결 ID 기록을 담습니다. 이벤트 원본과 별도로 보관하세요. 크기는 세션 이력에 따라 증가합니다. 수락한 중복까지 포함하는 사건 10,000건 한도는 복원해도 유지됩니다. SHA-256 체크섬은 우발적인 변경을 감지합니다. 작성자를 인증할 수 없으므로 신뢰할 수 있는 체크포인트만 복원하세요. CLI와 MCP는 호출마다 독립된 일괄 처리를 수행합니다.
