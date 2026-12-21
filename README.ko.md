# quant-lib

[English](README.md) · [에이전트 스킬](SKILL.md) · [CLI와 MCP](docs/tools.ko.md) · [C++](docs/cpp.ko.md) · [실험 설계](docs/research.ko.md)

시간순 가격과 주문 이벤트를 받아 매매 신호를 계산하고, 거래 비용을 반영한 성과와 후보 선택의 안정성을 평가하는 독립 라이브러리입니다. Python과 C++ 표준 라이브러리만 사용합니다. 예제 데이터는 합성 자료입니다.

설치 패키지 이름은 `quant-lib`입니다. 기존 코드를 그대로 쓸 수 있게 Python 모듈과 CLI는 `apthq`, C++ 헤더는 `apthq.hpp`, 네임스페이스는 `apthq`를 유지합니다.

## Codex 스킬로 사용하기

저장소 루트가 [스킬](SKILL.md) 디렉터리입니다. 실행 파일과 라이브러리, 예제 데이터를 함께 사용할 수 있도록 저장소 전체를 복제하세요. Python 3.9 이상이면 패키지 설치나 MCP 서버 설정 없이 예제를 실행할 수 있습니다.

```sh
QL="${CODEX_HOME:-$HOME/.codex}/skills/quant-lib"
git clone --depth 1 https://github.com/seo-rii/quant-lib.git "$QL"
python3 -I -S -B "$QL/run.py" call experiment "@$QL/examples/experiment.json" --csv "$QL/examples/market.csv"
```

새 Codex 세션에서 `$quant-lib 내장 합성 데이터로 워크포워드 실험을 실행하고 네 검증 구간 전체의 순수익률과 최대 낙폭을 기준선과 비교해 줘.`라고 요청하세요.

## 처음 실행하기

Python 3.9 이상이면 설치 없이 저장소 루트에서 실행할 수 있습니다.

```sh
git clone https://github.com/seo-rii/quant-lib.git
cd quant-lib
python3 -m apthq demo
python3 -m apthq call experiment @examples/experiment.json --csv examples/market.csv
python3 -m examples.lab
python3 -m unittest discover -s tests
```

첫 명령은 합성 파형을 세 구간에서 평가합니다. 두 번째 명령은 별도의 가상 두 종목 CSV로 네 구간을 검증합니다. 수익률을 비교하기 전에 `stats.max_drawdown`으로 낙폭을, `reference`로 고정 비중 기준선의 결과를, `last_fold_stress`로 마지막 구간의 비용·체결 지연 영향을 확인하세요. 이 수치는 동작 확인용입니다.

```python
from apthq.signals import breakout
from apthq.backtest import backtest

prices = [100, 99, 102, 103, 101, 99, 98, 102, 103]
targets = breakout(prices, window=2)
trial = backtest(prices, targets, lag=1, fee_bps=2, slippage_bps=1)
print(trial["weights"], trial["stats"]["total_return"])
```

## 입력 형태로 시작하기

| 가진 자료 | 첫 계산과 최소 입력 | 알 수 없는 것과 다음 검산 |
|---|---|---|
| 종가 한 열 | `breakout`은 창보다 관측치가 하나 더 필요 | 대기열 순서는 알 수 없습니다. [공통 워밍업](docs/research.ko.md) 확인 |
| 종목별 점수와 노출 | `neutralize`에 점수 3개와 스타일 한 열 | 잔차가 작으면 [정규화 전 노름](docs/factors.ko.md) 확인 |
| 한 호가와 체결 기록 | `target_order`에 현금·호가·로트, `implementation_shortfall`에 결정·도착·종료가 | [미체결 비용](docs/costs.ko.md)을 현금에서 다시 빼지 않기 |
| 남은 기회와 신호 | `inventory_policy`에 2회, 유지 확률 0.9 | 지연 주문은 [상태 확장](docs/decision.ko.md) 필요 |
| 같은 시점의 두 예측 | `loss_table`에 목표와 공개 시각 | [오차와 순수익](docs/forecast-comparison.ko.md)의 순위가 다를 수 있습니다. |

[합성 검산 스크립트](examples/quant_checks.py)는 기본 2,000개 경로로 변화를 감시합니다. `--quick`은 대규모 경로 실험을 건너뜁니다. `--cpp`를 추가하면 컴파일러로 언어별 경계도 확인합니다. 한영 문서의 검산 입력은 같은 예제를 공유합니다.

```sh
python3 -I -S examples/quant_checks.py --quick
python3 -m examples.decision_lab
python3 -m examples.forecast_lab
python3 -m apthq list --group execution
```

## 목적별 바로가기

| 할 일 | 문서와 예제 |
|---|---|
| 어떤 입력을 언제 쓸 수 있는지 확인 | [시점·수정 이력](docs/data-contract.ko.md) · [라벨과 학습 상태](docs/learning.ko.md) |
| 수량·비용·체결 가정과 이식 차이 확인 | [회계 비교표](docs/accounting.ko.md) · [Python과 C++](docs/contracts.ko.md) |
| 모델의 검증 범위와 출처 찾기 | [도서·원전과 테스트](docs/references.ko.md) · [페어 형성과 헤지](docs/pairs.ko.md) |
| CLI나 MCP로 90개 계산 도구 실행 | [전체 도구](docs/tools.ko.md) · [도구별 요청 예시](examples/calls.json) |
| 미래 가격을 쓰지 않는 신호 구현 | [전략 11개, 지표 10개, 스트리밍 클래스 4개](docs/signals.ko.md) |
| 리스크 배분, 페어 매매, 종목 교체, 회전율 제한 | [다자산 전략](docs/portfolio.ko.md) |
| 비용 반영, 파라미터 선택, 과적합 점검 | [시뮬레이션 수식과 실험 절차](docs/research.ko.md) · [실습 코드](examples/lab.py) |
| 호가 체결, 옵션 가격, 주문 수량 계산 | [체결 모델과 계산기](docs/calculators.ko.md) |
| 지정가 체결·예약 자금·거래대금 영향 점검 | [대기열](docs/making.ko.md) · [주문 원장](docs/ledger.ko.md) · [체결 비용](docs/costs.ko.md) |
| 확률 게임·순차 의사결정·계약 가격 계산 | [베이즈](docs/probability.ko.md) · [최적 정지](docs/stopping.ko.md) · [파생상품과 채권](docs/derivatives.ko.md) |
| 시계열 모형과 OHLCV 신호 구현 | [EWMA·GARCH](docs/volatility.ko.md) · [ARIMA·OU](docs/autoreg.ko.md) · [VWAP·ATR](docs/technical.ko.md) |
| 수식으로 팩터 포트폴리오 만들기 | [수식 문법](docs/alpha.ko.md) · [순위 IC](docs/factors.ko.md) · [다중검정](docs/multiple.ko.md) |
| 후보 탐색 과정과 검증 결과 기록 | [최종 검증과 이력](docs/audit.ko.md) · [과적합 확률](docs/overfit.ko.md) · [무신호 검정](docs/nulls.ko.md) |
| 빠른 실시간 처리 구현 | [C++17·20](docs/cpp.ko.md) · [예제](cpp/example.cpp) |

## 한 번에 검증하기

[통합 실습](examples/strategy_lab.py)은 가상 자산 네 개를 만들고 80구간에서 후보와 변동성 모수를 고정합니다. 남은 40구간에서 선택한 전략과 미리 정한 팩터의 손익을 확인합니다. [실험 설정](examples/audit.json)을 쓰면 후보별 성과와 실행 조건을 별도 파일에 기록할 수 있습니다.

```sh
python3 -m examples.strategy_lab
python3 -m examples.factor_trade
python3 -m examples.pairs_lab
python3 -m examples.allocation_lab
python3 -m apthq call audit @examples/audit.json --csv examples/market.csv --manifest examples/manifest.json --history runs/audit.jsonl
python3 -m apthq history runs/audit.jsonl
```

예제의 `@close`는 CSV 열 이름입니다. `python3 -m apthq list audit`로 인자와 기본값을 확인하세요. [이력 파일](docs/audit.ko.md)은 CLI에서만 씁니다. 처음 설치할 때는 이 페이지의 첫 실행 예제를 이용하세요.

## 검토 가능한 단일 파일 만들기

```sh
python3 -m apthq bundle examples/stream.py -o build/stream.py
printf '10\n11\n12\n13\n12\n10\n' | python3 -I build/stream.py
python3 -m apthq bundle cpp/example.cpp -o build/stream.cpp
g++ -O2 -std=gnu++17 build/stream.cpp -o build/stream
printf '10 11 12 13 12 10\n' | ./build/stream
```

두 예제 모두 `0 0 0 1 1 -1`을 한 줄에 하나씩 출력합니다. 출력 파일에는 새 이름을 쓰세요. Python 진입점은 `from apthq.signals import breakout`처럼 파일 최상위에 명시적으로 가져옵니다. [번들러의 MODULES](apthq/bundle.py)에 있는 모듈만 지원합니다. 별표나 동적 import는 피하고 외부 의존성은 따로 확인하세요. C++에서는 `#include "apthq.hpp"`를 한 줄에 한 번만 씁니다. 진입점 옆 헤더를 우선하고 그다음 이 저장소의 `cpp/`를 찾습니다.

## 다른 프로젝트에서 재사용하기

- Python 프로젝트의 새 가상환경에서 `python3 -m pip install /path/to/quant-lib`로 로컬 복제본을 설치합니다. 같은 모듈을 제공하는 예전 `apth-quant` 배포본이 설치된 환경과 분리하세요. 고정하려면 설치하기 전에 원하는 커밋을 체크아웃하고 저장소와 커밋 해시를 기록하세요.
- C++은 빌드에 `-I/path/to/quant-lib/cpp`를 추가합니다. 예제·헤더·한영 문서가 필요하면 저장소도 유지하세요.
- MCP 클라이언트에는 Python 실행 파일과 `-I -S /path/to/quant-lib/run.py mcp`를 지정합니다. 시작할 때만 `--csv /path/to/market.csv`로 열을 읽습니다. 인자와 예제는 [도구 목록](docs/tools.ko.md)에 있습니다.
