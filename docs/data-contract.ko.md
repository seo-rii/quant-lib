# 정보 가용 시각과 수정 이력
[English](data-contract.en.md) · [처음으로](../README.ko.md)

`tools.read_csv`는 기존처럼 수치 열만 반환합니다. `read_dataset`은 원본 시각 문자열, 형식과 선택한 메타데이터도 보존합니다. 일반 CSV는 시각이 엄격히 증가하고 수치가 유한해야 합니다. 시간 열이 없으면 timestamps는 None입니다. 시각을 합치기 전에 시간대와 서머타임을 처리해 공통 기준으로 환산하세요. 보고 대상 기간에서 발표 시각을 추정하지 않습니다.

```python
from apthq.data import as_of, check_times
from apthq.tools import read_dataset

d = read_dataset("examples/market.csv", metadata={"timezone": "UTC", "revision": "r1"})
assert len(d["timestamps"]) == 181
r = dict(symbol="A", event_time=2, available_at=5, sequence=1, value=10, revision="v1")
rows = [r, dict(r, sequence=2, value=11), dict(r, available_at=8, value=12)]
assert as_of(rows, 4) == {}
assert as_of(rows, 5, 1)["A"]["value"] == 10
assert as_of(rows, 5, 2)["A"]["value"] == 11
assert as_of(rows, 8)["A"]["value"] == 12
assert check_times(2, 5, 6, 7, 8)
```

`as_of`는 결정 시각과 순번까지 알려진 자료 중 가장 최근 사건을 고르고 그 사건의 최신 수정본을 반환합니다. 순번을 생략하면 해당 시각의 끝입니다. 같은 종목·공개 시각에는 서로 다른 순번을 부여하세요. 정정은 새 행으로 추가합니다. `check_times`는 사건 → 가용 → 결정 → 체결 → 평가 시각의 순서를 검사합니다. 같은 시각 안의 거래소 처리 순서는 별도로 확인합니다.

메타데이터에 거래일·시간대·종목 ID·통화·호가 단위·수량 단위·승수·가격 조정 방식·유니버스·수정 버전을 기록합니다. 가격 조정과 현금 흐름의 기준을 맞추세요. 매번 편입 여부와 거래 가능 여부를 포함합니다. 편출 후 member는 false, 정지 시 tradable은 false, 미수집이면 value는 None으로 두고 사유를 기록합니다. 최신 행이 이런 상태라면 과거 호가를 되살리지 않습니다. 전체 확인은 tradable_only=False로 합니다. 이전 값을 사용할 때는 사건 시각부터 max_age 이내로 제한하고 상장폐지 정산은 따로 처리하세요. 결측 가격을 0으로 채우거나 표본 전체에서 종목을 삭제하면 결과가 달라집니다.

[ALFRED 과거 시점 조회](https://fred.stlouisfed.org/docs/api/fred/realtime_period.html) · [테스트](../tests/test_data.py) · [B1·B4·B6](references.ko.md)
