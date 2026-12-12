# 전략 탐색을 검증하고 기록하기

[English](audit.en.md) · [실행 설정](../examples/audit.json) · [과적합 확률](overfit.ko.md) · [무신호 실험](nulls.ko.md) · [워크포워드](research.ko.md)

```sh
python3 -m apthq call audit @examples/audit.json --csv examples/market.csv --history runs/audit.jsonl
python3 -m apthq history runs/audit.jsonl
```

```python
from apthq.tools import read_csv
from apthq.audit import audit
from apthq.research import grid

prices = read_csv("examples/market.csv")["close"]
r = audit(
    prices,
    120,
    grid("breakout", window=[4, 8, 16]),
    gap=2,
    blocks=6,
    samples=9,
    lag=1,
    fee_bps=2,
    slippage_bps=1,
)
assert r["holdout"]["start"] == 122 and r["selection"]["splits"] == 20
print(r["candidate"], r["null"]["pvalue"], r["holdout"]["excess_return"])
```

## 결과 해석

1. 결과를 보기 전에 가격 열 하나, 서로 다른 가설 2~32개, 체결 가정, 학습 종료 시점과 공백 구간을 정하세요. 목적함수는 `utility`(비용 차감 후 총수익률 − 최대 낙폭) 또는 `total_return`입니다. 중복 후보는 순위를 왜곡합니다. 마지막 구간은 따로 남기고 반복 수정에는 별도 개발 자료에서 `experiment`를 쓰세요.
2. `train`은 구간 개수입니다. 가격 인덱스 0부터 train까지만 `trials`, `null`, `selection`에 사용합니다. 무신호 검정은 무작위 경로마다 **전체 탐색의 최고 점수**와 비교합니다. (samples + 1) × 학습 가격 개수 × 후보 수는 최대 100만입니다. 학습 단순수익률의 절댓값은 모두 1 미만이어야 합니다. `samples`는 1~999입니다.
3. `selection.pbo`는 후보 순서대로 학습 순수익률 행렬을 검사합니다. `blocks`는 평가 구간 수가 나누어떨어지는 2~12의 짝수로 정합니다. 수익률은 20만 셀 이내입니다. 이 분할은 기존 이력을 재사용해 선택의 불안정성을 진단합니다. 시간순 예측 성과와 구분하세요.
4. `winner`는 최고 학습 점수의 0부터 시작하는 인덱스입니다. 동점이면 앞의 후보를 택합니다. 선택을 고정한 후 `train+gap`부터 무포지션으로 검증합니다. 지표는 공백 구간까지 반영하고 선택 전의 주문은 이월하지 않습니다. 기본적으로 선택 전략과 기준 전략(총노출 한도 내 1배 매수)에 같은 지연·거래 보류 구간·비용·최종 청산을 적용합니다. `excess_return`은 기본 시나리오 순수익률에서 기준 전략 순수익률을 뺀 값입니다. `stress`는 1구간 추가 지연, 편도 5bp 추가, 1구간 지연과 10bp 추가도 평가합니다. 이 결과로 후보를 바꾸지 않습니다.

CLI 예제는 합성 가격과 후보 세 개를 사용합니다. 시드 42에서 모멘텀 8을 선택하고 상보 분할 20개에서 PBO는 0.05입니다. 무작위 최고점 39개 중 3개가 관측값 이상이라 보정 p값은 0.10입니다. 재현을 확인하는 작은 예제입니다. 마지막 구간을 본 뒤 다시 튜닝했다면 새 검증 자료가 필요합니다.

## 홀드아웃 열람 전 민감도 점검

기본값 `eligibility="from_start"`는 학습 구간 전체를 평가합니다. 우승 후보가 체결할 수 있는 구간이 하나도 없으면 상태가 `no_eligible_intervals`입니다. `eligibility="common_ready"`는 모든 후보가 체결할 수 있는 첫 시점부터 평가합니다. 공통 구간이 없으면 `audit`은 `incomparable`을 표시하고 우승 후보·PBO·홀드아웃을 null로 두며 무작위 경로도 만들지 않습니다. 공통 구간이 있으면 `scored_intervals`를 나누어떨어지게 하는 블록 수를 고릅니다. `holdout.references`의 두 기준은 [진입 시점](research.ko.md)을 참고하세요. `reference_timing="precommitted"`를 지정하면 미리 주문한 기준으로 초과수익률을 계산합니다.

파이썬 함수 `training_sensitivity`는 가격 인덱스 0~train만 사용합니다. 최종 검증 구간을 열기 전에 예제와 같은 후보 3개와 비용으로 확인하세요.

```python
import json
from pathlib import Path
from apthq.audit import training_sensitivity
from apthq.tools import read_dataset

cfg = json.loads(Path("examples/audit.json").read_text())
prices = read_dataset("examples/market.csv", max_rows=121)["columns"]["close"]
checks = training_sensitivity(prices, cfg["train"], cfg["candidates"], **cfg["options"])
print([(r["blocks"], r["pbo"]) for r in checks["pbo"]])
print([(r["samples"], r["pvalue"]) for r in checks["null"]])
```

CLI로 처음 39개 무작위 경로만 확인할 때는 `--rows 121`을 지정해 CSV에서 앞의 학습 자료 121행만 읽습니다.

```sh
python3 -m apthq call null_search '{"prices":"@close","samples":39,"candidates":[{"name":"momentum","window":8},{"name":"trend","fast":5,"slow":20},{"name":"breakout","window":16}],"options":{"lag":1,"fee_bps":2,"slippage_bps":1}}' --csv examples/market.csv --rows 121
```

| 블록 수 | 블록당 수익률 수 | 분할 수 | PBO |
| --- | --- | --- | --- |
| 2 | 60 | 2 | 50.00% |
| 4 | 30 | 6 | 33.33% |
| 6 | 20 | 20 | 5.00% |
| 8 | 15 | 70 | 35.00% |
| 10 | 12 | 252 | 35.71% |
| 12 | 10 | 924 | 11.63% |

학습 점수 1위는 모두 모멘텀 8입니다. 시드 42에서 처음 39회 중 관측값 이상인 경우는 3회로 p = (3+1)/40 = 0.100입니다. 999회 중 111회여서 p = 0.112입니다. 모든 블록 수에서 같은 수익률 행렬을 쓰므로 겹치는 분할 924개가 서로 의존합니다. 앞의 39회도 999회 안에 포함됩니다. 표를 본 뒤 6개만 고르면 선택이 한 번 더 생깁니다. 표 전체를 남기세요. 파이썬 함수에는 `blocks`와 `sample_counts`를 각각 목록으로 넘깁니다. 나누어떨어지지 않는 경우에는 데이터를 자르지 않고 `incompatible_blocks`를 표시합니다.

## 로컬 이력

CLI에서 `audit`, `compare`, `experiment`, `walk_forward`, `null_search`에 `--history`를 선택적으로 붙입니다. 전용 .jsonl 파일을 한 프로세스에서 사용하세요. 추가 기록 전에 기존 체크섬을 검사합니다. `history 경로`는 검증한 실행 목록을 보여줍니다. 성공하면 UTC 시각, 버전, 패키지 소스·요청·수치 자료의 SHA-256, 입력 설정(생략한 기본값은 해당 버전 기준), 도구 출력을 기록합니다. `audit`에서는 학습 후보별 성과도 보존합니다. 재현에 필요한 입력과 설정은 별도 보관하세요. 가격 원본과 경로는 기록하지 않습니다. 계산 실패 시 해시와 예외 종류를 기록합니다. CLI 구문 분석 및 파일 읽기 오류는 기록 전에 발생합니다.

비공개 이력은 Git에서 제외된 `runs/`를 권장합니다. 체크섬은 우발적인 편집과 잘린 줄을 찾습니다. 작성자 인증과 삭제 탐지는 제공하지 않습니다. MCP 서버는 이력을 쓰지 않습니다. 로컬 Quant 교재 3·6·17장을 참고했습니다.

## 후보 계보와 검증 구간 열람 기록

```sh
python3 -m apthq call audit @examples/audit.json --csv examples/market.csv --manifest examples/manifest.json --history runs/family.jsonl
python3 -m apthq history runs/family.jsonl
```

[메타데이터 파일](../examples/manifest.json)은 CLI 전용입니다. `pairs_lab`, `compare_allocations`, `learning_test`, `volatility_test`, `arima_test`, `probability_validation`도 기록합니다. 버전 2는 버전 1 이력도 읽습니다. trial_id를 생략하면 고유 ID를 생성합니다. parent_trial_id는 같은 파일의 앞선 ID로 지정하세요. 사전 정의한 검정군에서는 research_id, candidate_family_id, hypothesis를 유지합니다. 기본값을 반영한 뒤 인자가 같은 후보도 순서대로 남기고 duplicate_of에 첫 인덱스를 표시합니다. 수동 제외 항목과 사유는 excluded에 적습니다. 계산 실패도 예외 종류·사유·후보 해시를 남깁니다. 재현을 위해 입력 파일을 별도 보관하세요.

`effective`에는 도구 기본값과 방향별 수수료·후보 인자가 포함됩니다. 결과에는 해당 도구의 분할 경계, 진단값과 점수가 있습니다. `inputs`에는 수치 입력 해시가 있고 CSV 시간 문자열은 별도 지문으로 남깁니다. dataset에 조정 방식·수정 버전·시각 의미·통화·유니버스를 기록합니다. 필요하면 preprocessing, solver, fitted_state_sha256, effective_trials_basis를 제공합니다. 소스 복제본에서는 CLI가 Git 커밋과 수정 상태를 확인합니다. release_sha256, bundle_sha256, fixture_sha256으로 외부 증거와 연결합니다. 휠 설치에는 Git 정보가 없을 수 있습니다. 실행기·소스·출력 지문을 대조하세요.

같은 구간에는 같은 holdout_id를 부여하세요. 성공한 호출에 이 ID가 붙으면 열람으로 기록합니다. 같은 파일에서 다시 쓰면 개발 구간으로 표시하고 이전 실험과 열람 횟수를 남깁니다. 기록 밖의 열람·파일 삭제는 탐지할 수 없습니다. 검증 결과를 보고 수정했다면 새 평가 자료가 필요합니다. 메타데이터와 출력이 그대로 저장되므로 민감 정보나 원본 자료를 넣지 마세요.

## 검증 구간이 겹치는지 확인하기

홀드아웃을 확인할 때 CLI의 선택적 메타데이터 파일에 구간을 넣습니다. 자료 출처마다 고정된 ID와 일관된 정수 시계를 사용합니다. 아래 [122, 180)은 종가 인덱스 180에서 끝나는 수익률 58개가 시작하는 인덱스 범위입니다. 끝값은 제외합니다.

```json
{
  "holdout_id": "market-122-180",
  "holdout_range": [122, 180],
  "dataset": {"source_id": "fixed-source-id", "clock": "bar"}
}
```

구간을 지정하면 `holdout_id`와 `dataset.source_id`가 필요합니다. 같은 이력 파일에서 `previous_views`는 정확히 같은 홀드아웃 ID로 열람에 성공한 이전 횟수입니다. `overlap_views`는 같은 출처에서 구간이 겹치는 이전 열람의 성공한 실험 ID 목록입니다. 이름을 바꿔도 겹치는 구간을 찾습니다. 끝점만 맞닿으면 겹치지 않습니다. 둘 중 하나라도 재사용하면 개발 자료로 표시합니다. 이력은 경고용입니다. CLI 밖의 열람은 막을 수 없고 생략되거나 일관되지 않은 메타데이터는 알아내지 못합니다.
