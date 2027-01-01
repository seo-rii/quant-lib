# CLI와 MCP 도구 목록

[English](tools.en.md) · [환경 설정](../README.ko.md) · [90개 도구 입력 예제](../examples/calls.json) · [구현](../apthq/tools.py)

## 직접 호출하기

```sh
python3 -m apthq list
python3 -m apthq list backtest
python3 -m apthq call catalog --csv examples/market.csv
python3 -m apthq call signals '{"prices":[10,11,12,13,12,10],"candidate":{"name":"breakout","window":3}}'
python3 -m apthq call portfolio_replay '{"prices":"@close,peer","method":"rotate","params":{"window":12}}' --csv examples/market.csv
python3 -m apthq call experiment @examples/experiment.json --csv examples/market.csv
```

심판 로그 두 개를 시드별로 비교할 때는 JSON 요청 없이 `paired`를 씁니다.

```sh
python3 -m apthq paired baseline.log candidate.log --target 5000
```

서로 독립인 시드를 골라 두 프로그램에 똑같이 사용하세요. 각 파일에는 `(seed N): score X`가 있는 채점 결과나 `seed,score` 두 열을 시드당 한 건씩 넣습니다. `score 0`만 있는 줄과 같은 시드의 `Day N:` 오류는 실패 한 건으로 세고 0점을 반영합니다. 최종 현금이 함께 출력된 0점이나 두 열 파일의 0점은 정상 점수입니다.

- `pairs`가 계획한 시드 수와 같은지 확인하세요. 두 파일에서 똑같이 누락된 시드는 감지할 수 없습니다. 공통 시드에서 후보 점수와 기준 점수의 차이(후보 − 기준)를 평균하고, 표준오차와 정규 근사 95% 신뢰구간을 구합니다.
- 한쪽이라도 실패가 있거나 시드 집합이 다르거나 공통 시드가 30개 미만이거나 신뢰구간이 0을 포함하면 `verdict`는 `undecided`입니다. 단, 같은 시드 30개 이상에서 두 프로그램 모두 실패 없이 매번 같은 점수를 받으면 `identical`입니다.
- `pairs_needed`는 양측 유의수준 5%, 검정력 80%에 필요한 **전체 시드 수**의 추정치이며 최솟값은 30입니다. `--target`에 감지하려는 개선 폭을 양수로 지정하세요. 이 옵션은 표본 수 계획에만 쓰며 생략하면 관측된 평균 차이의 절댓값을 씁니다. 개선 폭이나 차이의 표준편차가 0이면 추정치는 `null`입니다. 여러 후보 중 하나를 고른 뒤에는 새 시드에서 다시 비교하세요.

`paired`는 CLI 전용 명령입니다.

`list 이름`은 필수 키·자료형·기본값이 있는 실제 JSON 스키마를 보여 줍니다. `call 이름` 뒤에 JSON 객체를 직접 쓰거나 표준 입력이면 `-`, CLI 전용 요청 파일이면 `@경로.json`을 넣습니다. `catalog`는 객체를 생략할 수 있습니다. MCP에서는 같은 이름과 인자 객체를 씁니다. Python에서는 `apthq.tools.call(name, arguments, columns)` 또는 개별 계산 함수를 사용합니다. CLI 입력 오류는 종료 코드 2, MCP 도구 오류는 `isError`와 짧은 원인을 반환합니다.

## 가격 데이터

시간순 양의 유한한 종가 배열이나 시간 × 자산 행렬을 넣습니다. 배열은 CSV 없이도 쓸 수 있습니다. CSV는 UTF-8 파일 하나로, 수치 열의 이름은 서로 달라야 합니다. 첫 줄에 `time,close,peer`, 다음 줄에 `0,100,102`처럼 씁니다. 첫 열이 `time`·`date`·`timestamp`라면 [정밀 시각 키](data-contract.ko.md)가 엄격히 증가해야 합니다. 날짜는 시간대와 길이를 통일한 ISO 형식을 권합니다. 시간 열이 없으면 입력 순서를 따릅니다. 시각 정렬과 간격은 직접 확인합니다. 잘못된 행이 있으면 전체 로드를 중단합니다.

`"prices":"@close"`는 시작할 때 읽어 둔 열 하나를, `"prices":"@peer,close"`는 지정 순서로 조립한 행렬을 뜻합니다. 도구 요청으로 경로를 열지 않습니다. MCP 클라이언트에 제공할 열만 준비하세요. CSV가 바뀌면 서버를 다시 시작합니다. 기본 설정은 전체 파일을 미리 읽으므로 선택 단계에서 따로 남긴 최종 검증 구간을 열람하지 않도록 주의하세요.

첫 열이 `Gmt time`이나 `datetime`인 파일도 읽습니다. 일·월·연도 순서라면 CLI 또는 MCP 시작 시 `--csv`와 함께 `--time-format '%d/%m/%Y'`를 추가하세요. [시간 형식과 변동성 검증](volatility.ko.md)을 참고하세요.

## 기능별 입출력

| 도구 | 입력과 반환값 |
|---|---|
| `catalog` | 전략 인자, 기본 후보 6개, CSV 열별 길이 |
| `diagnostics` | 가격으로 경로 효율, 1시차 자기상관, 무변동 구간 수와 위험 지표 계산 |
| `snapshot` | 가격과 2 이상 창 길이로 최근 이동평균·RSI·변동성·표준점수·회귀·밴드·직전 채널 계산 |
| `signals` | 가격·후보·tail 1~500으로 최근 목표 비중 반환 |
| `backtest` | 가격과 후보 또는 목표 배열 중 하나, 선택 인자 options와 tail 0~500을 받아 통계와 최근 경로 반환 |
| `compare` | 후보를 같은 표본에서 평가해 내림차순 정렬. `selection="plateau"`는 [인접 격자 평균](research.ko.md)으로 정렬 |
| `walk_forward` | train·test·선택적 gap과 후보로 구간별 선택·경계·누적 순성과 계산 |
| `stress` | 후보 하나를 비용·체결 지연 조건 네 가지에서 평가 |
| `experiment` | 순차 검증에 고정 비중 기준선, 진단, 마지막 구간 스트레스, 시드 재표본추출 추가 |
| `performance` | 단순 수익률 changes, 환산 구간 수 periods, 구간당 risk_free로 성과와 꼬리위험 계산 |
| `bootstrap` | 수익률·블록 크기·시행 수·시드로 수익률과 낙폭 분위수 추정 |
| `allocation` | 전체 가격 행렬로 다음 목표 비중·변동성·위험 기여율 계산 |
| `portfolio_replay` | 행렬, rotate·pair·custom 방식과 params 또는 목표 행렬로 순성과와 최신 목표 계산 |
| `book` | 매수·매도 호가와 선택적 직전 최우선 호가로 스프레드·불균형·가중 중간값·OFI 계산 |
| [`fair_value`](calculators.ko.md) · [`quote_plan`](calculators.ko.md) | 호가 한 장의 기준가격 네 가지, 보유 한도 안의 즉시 체결·재고 정리·지정가 주문 목록 |
| `sweep` | 한쪽 호가, 부호 있는 수량, 선택적 지정가와 수수료로 체결·잔량·VWAP·현금 변화 반환 |
| `book_replay` | 새 호가 스냅샷, 목표 보유량, 초기 현금, 한도로 최종 평가와 최근 주문 시도 10건 반환 |
| `maker_quote` | 재고와 모형 인자로 유보가격과 호가 단위에 맞춘 매수·매도 가격 계산 |
| `target_order` | 계좌·목표 비중·호가·한도·주문 단위로 주문 수량 계산 |
| `schedule` | 부호 있는 정수 수량과 예상 거래량으로 구간별 정수 분할 |
| `black_scholes` | 현물·행사가·잔존 연수·금리·변동성과 선택적 종류·배당률로 유럽형 가격과 민감도 계산 |
| `implied_vol` | 변동성 대신 옵션 가격을 넣어 연 내재변동성 추정 |
| `position_size` | 손절 기준 위험 예산으로 수량·예상 손실·명목금액 계산 |
| `kelly` | 승률과 손익비로 원래 비중과 제한 적용 비중 계산 |
| [`passive_replay`](making.ko.md) · [`hedge_order`](making.ko.md) | 대기열과 역선택을 재현하고 헤지 수량과 잔여 노출 계산 |
| [`bayes`](probability.ko.md) · [`beta_predictive`](probability.ko.md) · [`game_edge`](probability.ko.md) | 이산 사후확률·베타이항 예측과 체결 조건부 기대손익 계산 |
| [`optimal_stopping`](stopping.ko.md) · [`bayesian_stopping`](stopping.ko.md) · [`calibration`](stopping.ko.md) | 즉시 중단과 계속 진행의 가치 비교, 이진 확률 예측 보정 검사 |
| [`monte_carlo`](derivatives.ko.md) · [`put_call_parity`](derivatives.ko.md) · [`delta_hedge`](derivatives.ko.md) | 대칭 표본을 이용한 유럽형 옵션 가격, 풋콜 패리티 오차, 이산 헤지 손익 |
| [`bond_metrics`](derivatives.ko.md) · [`vasicek_discount`](derivatives.ko.md) | 이표채 가격·DV01·듀레이션과 단기금리 기반 할인계수 계산 |
| [`volatility_test`](volatility.ko.md) | 이동 분산·EWMA·GARCH 예측 오차와 다음 구간 변동성 비교 |
| [`range_volatility`](volatility.ko.md) | 시가·고가·저가·종가로 구간당 로그수익률 분산 추정 |
| [`arima_forecast`](autoreg.ko.md) · [`ou_fit`](autoreg.ko.md) · [`ou_path`](autoreg.ko.md) | ARIMA 수준 예측, OU 모수·반감기와 시드 기반 모의 경로 |
| [`technicals`](technical.ko.md) · [`atr_trailing`](technical.ko.md) · [`volume_filter`](technical.ko.md) | 세션 VWAP·방향성·확정 피벗·추적 청산·학습 구간에서 고정한 가격 및 거래량 기준 |
| [`alpha_replay`](alpha.ko.md) | 수식과 가격 행렬로 점수·목표 비중·팩터 진단과 비용 차감 성과 계산 |
| [`factor_report`](factors.ko.md) | 외부 점수 행렬로 기간별 Rank IC·ICIR·분위 수익률·지속성 측정 |
| [`adjust_pvalues`](multiple.ko.md) · [`probabilistic_sharpe`](multiple.ko.md) · [`deflated_sharpe`](multiple.ko.md) · [`sharpe_inference`](multiple.ko.md) | Holm·Bonferroni·BH 다중검정 보정과 구간 단위 PSR·DSR, 샤프 구간과 최소 실적 기간 계산 |
| [`null_search`](nulls.ko.md) | 수익률 부호를 무작위로 바꿔 전체 후보 탐색 반복 |
| [`pbo`](overfit.ko.md) | 후보별 순수익률로 상보 구간 분할 후 순위 하락 빈도 평가 |
| [`audit`](audit.ko.md) | 학습 후보 이력, 무신호 실험, 과적합 확률, 선택 고정 후 마지막 구간의 비용·지연 검증 |
| [`trade_cost`](costs.ko.md) | 주문 금액·일평균 거래대금으로 매수·매도별 비용·시장 충격·현금 흐름 계산 |
| [`order_ledger`](ledger.ko.md) | 주문 이벤트로 공유 현금·예약 수량·체결·중복 처리 내역 확인 |
| [`as_of`](data-contract.ko.md) | 시각·순서로 당시 공개된 버전 선택 |
| [`learning_test`](learning.ko.md) | 겹치거나 미공개인 라벨을 빼고 구간별 릿지 회귀 고정 |
| [`hac_mean`](factors.ko.md) · [`neutralize`](factors.ko.md) · [`factor_experiment`](factors.ko.md) | 짝지은 평균 차이의 구간, 그룹·스타일 제거, 중첩 보유와 비용 |
| [`estimate_covariance`](portfolio.ko.md) · [`allocation_report`](portfolio.ko.md) · [`compare_allocations`](portfolio.ko.md) | 수동 축소·OAS·지수 가중 추정과 배분법을 같은 구간에서 비교 |
| [`arima_test`](autoreg.ko.md) · [`ou_sensitivity`](autoreg.ko.md) | 기준 예측·구간 포함률·반감기 안정성 비교 |
| [`engle_granger`](pairs.ko.md) · [`pairs_lab`](pairs.ko.md) | 귀무모형을 지정한 잔차 검정 및 표본 밖 헤지 비교 |
| [`post_only_quote`](making.ko.md) · [`quote_calibration`](making.ko.md) | 대기 수량·틱과 미체결 노출시간 반영 |
| [`execution_schedule`](costs.ko.md) | 주문 단위·참여율 한도 안에서 일시 충격과 재고 위험 비교 |
| [`iv_diagnostics`](calculators.ko.md) | 베가·가격 잔차·변동성 탐색 구간 폭 |
| [`greek_check`](derivatives.ko.md) · [`crr_price`](derivatives.ko.md) · [`asian_option`](derivatives.ko.md) | 유한차분, 미국형 조기 행사 및 경로의존 가격평가 |
| [`probability_validation`](probability.ko.md) | 확률 보정을 고정하고 이후 결과를 시장 상태와 수량 정책별로 평가 |
| [`test_budget`](multiple.ko.md) | 페어 검정군과 Holm 임계값·필요 모의 횟수 |
| [`cusum`](pairs.ko.md) · [`pair_alarm`](pairs.ko.md) | 표준화한 오차 또는 고정 헤지 관계 감시. 경보는 주문과 분리 |
| [`inventory_policy`](decision.ko.md) | 유한기간 재고별 최적 행동과 가치표 |
| [`implementation_shortfall`](costs.ko.md) · [`cumulative_impact`](costs.ko.md) | 부모 주문별 기회비용과 같은 유동성 구간의 분할 불변 충격 |
| [`book_forecast`](making.ko.md) · [`competing_events`](making.ko.md) | 조건부 중간가 변화와 검열을 반영한 최초 사건 누적확률 |
| [`micro_price`](making.ko.md) | 스프레드·잔량 불균형 상태별 중간가 보정값(Stoikov 마이크로프라이스), 표본 내 추정 |
| [`option_chain_checks`](derivatives.ko.md) | 단일 만기 유럽형 콜과 선택적 풋콜 등가 검산 |
| [`cvar_check`](portfolio.ko.md) | 부분 꼬리 질량과 고정 배분 CVaR 목적식 대조 |
| [`loss_table`](forecast-comparison.ko.md) · [`sum_sharpe`](forecast-comparison.ko.md) | 시점별 대응 손실·HAC와 산술 합의 시계열 공분산 |

`factor_report`에 정렬된 문자열 `dates`, `details=true`, `hac_lags`를 지정하면 날짜별 관측치와 평균 IC의 구간을 얻습니다. 상세 행은 시간 수 × 예측 기간 종류 수 2,048까지입니다. `volatility_test`는 QLIKE와 표준화 잔차 진단도 제공합니다. `passive_replay`의 시계는 [호가 가이드](making.ko.md)를 참고하세요. 원장을 사건 하나씩 갱신하거나 복원하려면 Python [OrderLedger](ledger.ko.md)를 쓰세요.

인라인 JSON의 `null`은 공개 자료의 결측값, HAC 입력·점수 결측, 미확정 이진 결과와 공개 시각, 호가가 없는 한쪽에 사용할 수 있습니다. CSV는 유한한 수치만 받습니다. [실험 계보](audit.ko.md)는 CLI에서 `--manifest examples/manifest.json --history runs/family.jsonl`로 남깁니다.

수식은 [허용 연산](alpha.ko.md)만 해석합니다. 순위 진단과 매매 손익을 비교할 때 `options.lag`와 종목 순서를 맞추세요. `audit`는 별도 입력 파일 없이도 쓸 수 있습니다. CLI에서만 `--history runs/audit.jsonl`로 [기록](audit.ko.md)을 선택합니다. 도구별 한도는 `python3 -m apthq list 도구명`과 각 문서를 확인하세요.

세부 정의는 [신호](signals.ko.md), [실험](research.ko.md), [다자산](portfolio.ko.md), [계산기](calculators.ko.md)에 있습니다. 전략 인자는 `{"name":"momentum","window":8}`처럼 `name` 옆에, 체결 조건은 `options` 안에 넣습니다. 어떤 도구도 실행할 코드·명령·URL·임의의 파일명을 받지 않습니다.

## 한도와 검증

JSON 인터페이스에서 벡터는 최대 50,000개, 행렬·CSV는 자산 32개와 수치 200,000개, 호가 스냅샷은 2,048개, 대기열 이벤트는 10,000개, 주문 원장 이벤트는 1,024개, 후보는 64개, 순차 검증 구간은 32개까지입니다. 행 × 구간 × 후보는 1,000,000 이하, 직접 호출한 부트스트랩의 반복 수 × 행은 10,000,000 이하여야 합니다. 큰 실험은 후보를 줄이거나 Python 라이브러리를 직접 쓰세요. stdio 서버는 UTF-8 JSON-RPC를 입력 한 줄당 2 MiB까지 받고 한 번에 하나씩 처리합니다. [MCP 도구 규격](https://modelcontextprotocol.io/specification/2025-11-25/server/tools) 중 2024-11-05, 2025-03-26, 2025-06-18, 2025-11-25 버전을 협상합니다. 최근 클라이언트에는 구조화 객체와 JSON 텍스트를 함께 반환합니다.

`python3 -m unittest discover -s tests`로 CLI, 독립 번들, 전체 예제 호출, 프로토콜 오류, 시간 순서와 수식을 검증합니다. MCP Python SDK와의 호환성을 확인하려면 별도의 Python 3.11 환경에 테스트 의존성을 설치하고 `python3 tests/sdk_smoke.py`를 실행하세요. 검증에 사용한 선택 의존성은 `mcp==1.30.0`과 `jsonschema==4.26.0`입니다. 서버 자체는 이들을 불러오지 않고 `-I -S`로 동작합니다.

## 선택 범위와 한도

`python3 -m apthq mcp --group execution`처럼 범위를 제한하면 해당 그룹과 `catalog`만 나열하고 호출합니다. `list --group 이름`으로 미리 확인하세요. `research`, `series`, `portfolio`, `execution`, `probability`, `pricing`을 지원합니다. 생략 시 전체입니다. `examples/calls.json`의 키가 도구 이름입니다. `--rows 121`은 시작할 때 처음 121행만 읽습니다. 학습·검증에는 `eligibility="common_ready"`를 선택할 수 있으며 `experiment`와 `audit`은 두 기준선의 첫 체결 시점을 구분합니다.

| 작업 | JSON 한도 | Python 직접 호출과 번들 |
|---|---|---|
| 주문·집행 | 호가 학습 512행, 경쟁 사건·슬라이스·체결 각 4,096개, 옵션 체인 256개 | 계산 함수 번들 가능. 호가와 최초 사건은 Python 10,000행 |
| 평가 | 손실표 256행, ARIMA 상세 입력 512행, 페어 회귀 19~1,999회 및 200만 행×반복 | 손실표 Python 50,000행. 검정 예산을 먼저 계산 |
| 결정·배분 | 재고 DP 단계×상태 4,096, 배분 20자산·10방식 | 일반 `finite_horizon`과 `hrp_sensitivity`는 Python 전용 |
| 대규모 진단 | `training_sensitivity`, `spa`, `mcs`, `paired_sharpe`는 도구 미등록 | 로컬 Python 계산. 재표집·경보 실험은 개발 환경에서 실행 |
| 입출력·기록 | MCP는 도구 입력으로 파일을 열지 않음 | CSV·이력·등록부는 번들에서 제외 |

`tools.call` 대신 각 모듈에서 계산 함수를 직접 가져오세요. 번들러는 구현을 한 번 넣고 원래 import 위치에서 별칭을 연결합니다. 여러 줄 주석과 중간 재대입을 [검증](../tests/test_boundaries.py)합니다. 동적·중첩·와일드카드 import는 지원하지 않습니다.
