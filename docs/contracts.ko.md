# Python과 C++ 이식 계약
[English](contracts.en.md) · [처음으로](../README.ko.md)

|정책|Python|C++|
|---|---|---|
|EMA 초기값|최초 창 SMA, 이전 None|첫 관측값|
|평균회귀 기준|현재 포함|직전 창|
|변동성 비중|로그수익률·모집단 표준편차|단순수익률·표본 표준편차|
|지정가 거래 방향|대기 주문 방향|공격 주문 부호|
|미체결 VWAP|None|0|
|원장|다자산 현금·수량 예약|단일 종목 차입 가능|
|가격|통화|호가 처리 시 정수 틱|
|파산|비중 재생은 0 유지|Performance는 양의 자산 필요|

```python
from apthq.indicators import ema

assert ema([1, 2, 3, 4], 3) == [None, None, 2, 3]
cpp = [1.0]
for x in [2, 3, 4]:
    cpp.append(0.5 * x + 0.5 * cpp[-1])
assert cpp == [1, 1.5, 2.25, 3.125]


def aggressor(resting, size):
    return -size if resting == "buy" else size


assert aggressor("buy", 3) == -3
```

Python EMA에 맞추려면 C++ Ema 새 객체에 최초 창의 평균을 먼저 주고 이후 관측값을 넣습니다. 틱은 호가 단위와 승수로 현금액으로 환산합니다. 미체결 VWAP는 평균 전에 결측으로 변환하세요. 정책이 일치할 때만 같은 입력의 값을 대조합니다. 난수 생성기가 다르면 공통 추출값을 제공하거나 분포를 비교합니다. [C++ 소스](../cpp/apthq.hpp) · [Python](../apthq/indicators.py)
