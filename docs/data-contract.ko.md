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

## 불러올 때 시각 정렬

`read_dataset`은 정수는 그대로, 십진 문자열은 Decimal로 비교합니다. ISO 8601 시각의 명시적 오프셋은 UTC로 환산하고 초 이하 나노초 차이도 유지합니다. 날짜·현지 시각·오프셋 표기 규칙을 통일하세요. 오프셋이 있는 값과 없는 값, 숫자와 문자열의 혼합은 거부합니다. 그 밖의 라벨은 사전순입니다. `time_format`은 strptime 형식으로 마이크로초까지 지정합니다. 메타데이터의 시간대는 설명용입니다. 시간대를 붙이거나 단위를 바꾸지 않으므로 숫자 단위·거래일·시간대를 명시하고 `as_of`와 `check_times`까지 정수를 유지하세요. 입력 전에 실수로 변환해 잃은 정밀도는 복원하지 못합니다.

봉의 시각은 엄격히 증가해야 합니다. 같은 시각의 사건은 `sequence_column="sequence"`로 음이 아닌 정수 순번을 지정합니다. 원문, 정수 순번과 시계 종류는 수치 행렬과 따로 반환합니다. 같은 종목의 발표와 결정에도 이 순번을 적용해 다음 사건을 미리 읽지 않도록 하세요.

```python
from tempfile import TemporaryDirectory
from pathlib import Path
from apthq.tools import read_dataset

with TemporaryDirectory() as folder:
    source = Path(folder) / "events.csv"
    source.write_text(
        "time,sequence,price\n1700000000000000000,0,1\n1700000000000000001,0,2\n1700000000000000001,1,3\n"
    )
    data = read_dataset(
        source, sequence_column="sequence", metadata={"time_unit": "ns", "timezone": "UTC"}
    )
    assert data["sequences"] == [0, 0, 1] and data["columns"] == {"price": [1, 2, 3]}
```

`max_rows=121` 또는 CLI·MCP 시작 옵션 `--rows 121`은 처음 121개 레코드까지만 해석합니다. 실제 분리가 필요하면 개발 구간만 담은 파일을 준비하세요. 이 옵션으로 원본 접근을 통제할 수는 없습니다. [경계 테스트](../tests/test_boundaries.py)
