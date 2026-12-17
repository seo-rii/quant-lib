# Python과 C++ 이식 계약
[English](contracts.en.md) · [처음으로](../README.ko.md)

|정책|Python|C++|
|---|---|---|
|EMA 초기값|최초 창 SMA, 이전 None|`Ema`는 첫 관측값, `SeededEma`는 Python과 같음|
|평균회귀 기준|현재 포함|기본은 직전 창, `include_current=true`이면 Python과 같음|
|모멘텀 무반응 구간|`threshold`|`Momentum(lag, threshold)`, 기본 0|
|호가 계획 가격|임의 틱, 십진 계산|정수 틱, `long double`|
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

Python EMA에 맞추려면 `SeededEma`를 쓰거나, C++ Ema 새 객체에 최초 창의 평균을 먼저 주고 이후 관측값을 넣습니다. [`tests/test_cpp_parity.py`](../tests/test_cpp_parity.py)는 g++가 있으면 [`cpp/parity.cpp`](../cpp/parity.cpp)를 컴파일해 같은 입력에서 `SeededEma`, `Momentum`, `Reversion`, `fair_value`, `quote_plan`을 Python과 대조합니다. 틱은 호가 단위와 승수로 현금액으로 환산합니다. 미체결 VWAP는 평균 전에 결측으로 변환하세요. 정책이 일치할 때만 같은 입력의 값을 대조합니다. 난수 생성기가 다르면 공통 추출값을 제공하거나 분포를 비교합니다. [C++ 소스](../cpp/apthq.hpp) · [Python](../apthq/indicators.py)

## 수치 경계 재현

| 사례 | Python | C++ |
|---|---|---|
| 직전 종가 3개 기준 10, 11, 12, 12 | 동점이므로 0 | 0 |
| 마지막 값을 12.0000000000000001로 읽음 | binary64에서 0 | 유효숫자 64비트인 `long double`로 바로 읽으면 1 |
| 정수 틱 1000, 1100, 1200, 1201 | 1 | 1 |
| 앞 수량 29, 취소 100 × 29/100, 거래 1 | `cancel_ratio=[29,100]`으로 1개 체결 | `book_cancel_ratio(100,100,29,100)`으로 1개 체결 |
| 앞 수량 1, 1개씩 두 번 취소 × 1/2, 거래 1 | event 0개, carry 1개 | 기본값 0개, 이월 시 1개 |

두 돌파 신호 모두 직전 구간과 비교하고 동점이면 직전 방향을 유지합니다. 네 번째 소수 입력은 CPython의 binary64에서 12로 반올림됩니다. 여기서 검증한 Linux GNU C++17과 C++20 환경은 `std::numeric_limits<apthq::Real>::digits == 64`였고 `12.0000000000000001L` 리터럴에서 차이를 보존했습니다. `long double` 유효숫자가 53비트이거나 먼저 `double`을 거치면 차이가 사라질 수 있습니다. 원본 소수 문자열을 **실수로 변환하기 전에** 공통 정수 틱으로 바꾸세요. 두 신호 엔진에서 모두 정확한 정수로 표현할 수 있도록 예를 들어 2⁵³ 이내로 유지하세요. [Python 사례](../tests/test_execution_edges.py)와 [C++ 사례](../cpp/test.cpp)를 비교하세요.

Python은 자산·비중·최우선 호가·현금의 소수 표기값으로 목표 수량을 계산합니다. 자산과 현금이 각각 50,000, 비중이 0.29, 호가가 99/101이면 거래 단위 1과 5에서 모두 145개입니다. C++ `target_order`는 정수 목표를 직접 받으므로 충분한 보유·주문 한도와 함께 145를 넣습니다. 별도 함수 `cash_order`의 비용 추정은 부동소수점을 사용합니다. 대기열 취소량은 분자와 분모를 정수로 전달하면 플랫폼에서 100 × 0.29를 정확히 29로 반올림하는지에 따라 결과가 달라지는 문제를 피할 수 있습니다.

## 번들에 포함될 C++ 헤더 확인

`#include "apthq.hpp"`를 별도 줄에 넣은 경우 `python3 -m apthq bundle`은 **진입 소스와 같은 디렉터리**의 `apthq.hpp`를 먼저 확인합니다. 해당 파일이 있으면 [cpp/apthq.hpp](../cpp/apthq.hpp)보다 우선합니다. 없으면 저장소 헤더를 사용합니다. 번들을 만들기 전에 선택되는 파일을 확인하세요. 헤더 경로와 내용 해시, 컴파일러 옵션, 대상 환경, 생성한 소스 해시를 함께 기록하세요. 인접한 예전 헤더가 남아 있으면 저장소 버전이 같아도 결과가 달라질 수 있습니다.
