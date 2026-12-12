# CLI와 MCP 도구 목록

[English](tools.en.md) · [환경 설정](contest.ko.md) · [23개 도구 입력 예제](../examples/calls.json) · [구현](../apthq/tools.py)

## 직접 호출하기

```sh
python3 -m apthq list
python3 -m apthq list backtest
python3 -m apthq call catalog --csv examples/market.csv
python3 -m apthq call signals '{"prices":[10,11,12,13,12,10],"candidate":{"name":"breakout","window":3}}'
python3 -m apthq call portfolio_replay '{"prices":"@close,peer","method":"rotate","params":{"window":12}}' --csv examples/market.csv
python3 -m apthq call experiment @examples/experiment.json --csv examples/market.csv
```

`list 이름`은 필수 키·자료형·기본값이 있는 실제 JSON 스키마를 보여 줍니다. `call 이름` 뒤에 JSON 객체를 직접 쓰거나 표준 입력이면 `-`, CLI 전용 요청 파일이면 `@경로.json`을 넣습니다. `catalog`는 객체를 생략할 수 있습니다. MCP에서는 같은 이름과 인자 객체를 씁니다. Python에서는 `apthq.tools.call(name, arguments, columns)` 또는 개별 계산 함수를 사용합니다. CLI 입력 오류는 종료 코드 2, MCP 도구 오류는 `isError`와 짧은 원인을 반환합니다.

## 가격 데이터

시간순 양의 유한한 종가 배열이나 시간 × 자산 행렬을 넣습니다. 배열은 CSV 없이도 쓸 수 있습니다. CSV는 UTF-8 파일 하나로, 수치 열의 이름은 서로 달라야 합니다. 첫 줄에 `time,close,peer`, 다음 줄에 `0,100,102`처럼 씁니다. 첫 열이 `time`·`date`·`timestamp`라면 숫자 또는 사전순 문자열로 엄격히 증가해야 합니다. 날짜는 시간대와 길이를 통일한 ISO 형식을 권합니다. 시간 열이 없으면 입력 순서를 따릅니다. 시각 정렬과 간격은 직접 확인합니다. 잘못된 행이 있으면 전체 로드를 중단합니다.

`"prices":"@close"`는 시작할 때 읽어 둔 열 하나를, `"prices":"@peer,close"`는 지정 순서로 조립한 행렬을 뜻합니다. 도구 요청으로 경로를 열지 않습니다. 공식 클라이언트에서 다뤄도 되는 열만 준비하세요. CSV가 바뀌면 서버를 다시 시작합니다. 전체 파일을 미리 읽으므로 선택 단계에서 따로 남긴 최종 검증 구간을 열람하지 않도록 주의하세요.

## 기능별 입출력

| 도구 | 입력과 반환값 |
|---|---|
| `catalog` | 전략 인자, 기본 후보 6개, CSV 열별 길이 |
| `diagnostics` | 가격으로 경로 효율, 1시차 자기상관, 무변동 구간 수와 위험 지표 계산 |
| `snapshot` | 가격과 2 이상 창 길이로 최근 이동평균·RSI·변동성·표준점수·회귀·밴드·직전 채널 계산 |
| `signals` | 가격·후보·tail 1~500으로 최근 목표 비중 반환 |
| `backtest` | 가격과 후보 또는 목표 배열 중 하나, 선택 인자 options와 tail 0~500을 받아 통계와 최근 경로 반환 |
| `compare` | 후보를 같은 표본에서 평가해 내림차순 정렬 |
| `walk_forward` | train·test·선택적 gap과 후보로 구간별 선택·경계·누적 순성과 계산 |
| `stress` | 후보 하나를 비용·체결 지연 조건 네 가지에서 평가 |
| `experiment` | 순차 검증에 고정 비중 기준선, 진단, 마지막 구간 스트레스, 시드 재표본추출 추가 |
| `performance` | 단순 수익률 changes, 환산 구간 수 periods, 구간당 risk_free로 성과와 꼬리위험 계산 |
| `bootstrap` | 수익률·블록 크기·시행 수·시드로 수익률과 낙폭 분위수 추정 |
| `allocation` | 전체 가격 행렬로 다음 목표 비중·변동성·위험 기여율 계산 |
| `portfolio_replay` | 행렬, rotate·pair·custom 방식과 params 또는 목표 행렬로 순성과와 최신 목표 계산 |
| `book` | 매수·매도 호가와 선택적 직전 최우선 호가로 스프레드·불균형·가중 중간값·OFI 계산 |
| `sweep` | 한쪽 호가, 부호 있는 수량, 선택적 지정가와 수수료로 체결·잔량·VWAP·현금 변화 반환 |
| `book_replay` | 새 호가 스냅샷, 목표 보유량, 초기 현금, 한도로 최종 평가와 최근 주문 시도 10건 반환 |
| `maker_quote` | 재고와 모형 인자로 유보가격과 호가 단위에 맞춘 매수·매도 가격 계산 |
| `target_order` | 계좌·목표 비중·호가·한도·주문 단위로 주문 수량 계산 |
| `schedule` | 부호 있는 정수 수량과 예상 거래량으로 구간별 정수 분할 |
| `black_scholes` | 현물·행사가·잔존 연수·금리·변동성과 선택적 종류·배당률로 유럽형 가격과 민감도 계산 |
| `implied_vol` | 변동성 대신 옵션 가격을 넣어 연 내재변동성 추정 |
| `position_size` | 손절 기준 위험 예산으로 수량·예상 손실·명목금액 계산 |
| `kelly` | 승률과 손익비로 원래 비중과 제한 적용 비중 계산 |

세부 정의는 [신호](signals.ko.md), [실험](research.ko.md), [다자산](portfolio.ko.md), [계산기](calculators.ko.md)에 있습니다. 전략 인자는 `{"name":"momentum","window":8}`처럼 `name` 옆에, 체결 조건은 `options` 안에 넣습니다. 어떤 도구도 실행할 코드·명령·URL·임의의 파일명을 받지 않습니다.

## 한도와 검증

JSON 인터페이스에서 벡터는 최대 50,000개, 행렬·CSV는 자산 32개와 수치 200,000개, 호가 깊이·이벤트 배열은 각각 2,048개, 후보는 64개, 순차 검증 구간은 32개까지입니다. 행 × 구간 × 후보는 1,000,000 이하, 직접 호출한 부트스트랩의 반복 수 × 행은 10,000,000 이하여야 합니다. 큰 실험은 후보를 줄이거나 Python 라이브러리를 직접 쓰세요. stdio 서버는 UTF-8 JSON-RPC를 입력 한 줄당 2 MiB까지 받고 한 번에 하나씩 처리합니다. [MCP 도구 규격](https://modelcontextprotocol.io/specification/2025-11-25/server/tools) 중 2024-11-05, 2025-03-26, 2025-06-18, 2025-11-25 버전을 협상합니다. 최근 클라이언트에는 구조화 객체와 JSON 텍스트를 함께 반환합니다.

`python3 -m unittest discover -s tests`로 CLI, 독립 번들, 전체 예제 호출, 프로토콜 오류, 시간 순서와 수식을 검증합니다. **대회 전** 별도 상호운용성 검사는 공식 클라이언트를 설치한 임시 Python 3.11 환경에서 `python3 tests/sdk_smoke.py`로 실행합니다. 검증에 사용한 선택 의존성은 `mcp==1.30.0`과 `jsonschema==4.26.0`입니다. 서버 자체는 이들을 불러오지 않고 `-I -S`로 동작합니다.
