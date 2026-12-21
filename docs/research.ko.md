# 실험과 백테스트

[English](research.en.md) · [엔진](../apthq/backtest.py) · [지표](../apthq/metrics.py) · [실험 코드](../apthq/research.py)

## 작은 실험 재현하기

```sh
python3 -m apthq call experiment @examples/experiment.json --csv examples/market.csv
```

[설정 파일](../examples/experiment.json)은 합성 종가 181개로 전략 네 개를 비교합니다. 첫 학습에는 가격 0~80을 쓰고 선택에 쓰지 않는 네 구간을 둔 뒤 가격 84~108 사이의 움직임을 평가합니다. 다음 학습은 104까지이고 검증은 108에서 시작합니다. 네 번의 검증으로 서로 겹치지 않는 수익률 96개를 얻습니다. 제공한 파일과 설정 그대로라면 선택 전략의 복리 누적 수익률은 약 **+13.16%**, 고정 비중 기준선은 **−4.76%**입니다. 합성 경로 하나에서 재현 여부를 확인하는 숫자입니다. `demo` 명령은 데이터와 비용이 다릅니다.

```python
from apthq.research import grid, compare, walk_forward
from apthq.tools import read_csv

p = read_csv("examples/market.csv")["close"]
candidates = grid("momentum", window=[6, 12, 24], threshold=[0, 0.003])
costs = {"fee_bps": 2, "slippage_bps": 1, "lag": 1}
print(compare(p[:81], candidates, **costs)[0])
out = walk_forward(p, 80, 24, candidates, gap=4, **costs)
assert len(out["returns"]) == 96
print(out["stats"]["total_return"])
```

직접 만든 신호는 가격마다 목표 비중 하나씩 `backtest(prices, targets, **options)`에 넣습니다. 다자산은 `replay`에 행렬을 전달합니다. 뒷부분 가격을 바꿨을 때 그 이전 신호가 유지되는지 확인하세요. 백테스트가 정확해도 전략 내부에서 미래를 본 오류는 사라지지 않습니다. 평가 기준이 다르면 매 학습 구간에 실제 목적함수를 적용해 후보를 고정한 뒤 시간순으로 검증하세요.

## 한 구간의 계산

비중은 **거래 직전** 순자산 대비 부호 있는 명목금액입니다. 양수는 매수 포지션입니다. 가격 T개와 목표 T개를 넣으면 초기값 1을 포함한 자산 T개, 수익률·회전율·보유 비중 각각 T−1개를 반환합니다. 모두 과거부터 현재 순서입니다. 1bp는 0.0001입니다.

1. 종가 t에서 t−lag의 목표를 적용합니다. 그전에는 현금입니다. 기본 `lag=1`은 다음 종가에 체결합니다. 0은 관측 가격에 즉시 체결할 수 있다는 가정입니다. 마지막 가격은 평가와 청산에만 씁니다.
2. 가격 변동을 반영한 기존 비중 v에서 목표 w까지 필요한 회전율은 Σ|w−v|입니다. +1에서 −1로 바꾸면 2를 거래합니다. 필요한 회전율이 `band`를 넘으면 목표 비중까지 거래합니다. `band` 이하면 기존 비중을 유지하되 총노출이 한도를 넘을 때만 포지션을 줄입니다. 수수료·슬리피지·시장 충격을 반영한 뒤 한도를 충족하는 최소 비율을 모든 포지션에 적용합니다. 순자산을 양수로 유지하면서 한도를 충족할 수 없으면 전량 청산하고 파산을 기록합니다. 다음 단계에서는 실제 거래 후 비중 w와 회전율 u를 씁니다. `gross_limit` 또는 `long_only`를 위반한 목표는 거부합니다. 단일 자산 이름 기반 전략 도구는 매수 전용이면 음수 목표를 0으로 바꿉니다.
3. 종목별 다음 가격을 현재 가격으로 나눈 Rᵢ에 대해 평가액 비중 hᵢ = wᵢRᵢ입니다. 기본 `liquidate=True`에서는 마지막 구간 u에 Σ|h|를 더합니다. 기본 대칭 비용 모델의 수익률은 Σ(h−w)에서 u × (fee_bps + slippage_bps)/10,000, Σmax(−w,0) × borrow_bps/10,000, max(0, Σw − 1) × financing_bps/10,000을 뺀 값입니다. 대차 비용과 현금 차입 이자는 **구간당** 적용합니다. 각 비용의 기본값은 0입니다.
4. 순자산에 1+수익률을 곱합니다. h를 같은 값으로 나누면 다음 구간 v가 됩니다. 손실이 100%에 이르면 거래를 중단하고 순자산을 0으로 고정하며 `bankrupt_at`에 시점을 남깁니다. `trading_cost`·`borrow_cost`·`financing_cost`는 초기 순자산 단위로 누적한 금액입니다. `trade_bars`는 청산을 포함해 회전율이 1e−12를 넘는 구간 수입니다.

10에 비중 1로 진입해 11에 청산하고 편도 비용이 100bp라면 총수익 10%에서 진입 1%, 청산 1.1%가 빠져 최종 자산이 1.079입니다. [매수·매도별 수수료와 시장 충격](costs.ko.md)을 지정하면 주문별로 계산합니다. 기본 모델은 소수 수량, 선형 비용, 무이자 현금, 무제한 유동성과 구간 내 반대매매 없음에 기반합니다. 정수 수량은 [호가 재생](calculators.ko.md)을 쓰세요. 체결, 비용과 지연에 대한 가정이 사용 중인 주문 집행 모형과 맞는지 확인하세요.

## 후보 선택과 검증

- `grid`는 매개변수의 모든 조합을 만듭니다. `compare`는 같은 표본으로 후보를 비교합니다. 기본 `utility`는 누적 수익률에서 양수 최대낙폭을 뺀 값입니다. `total_return`, `sharpe`, `sortino`, `calmar`도 선택할 수 있습니다. 큰 값이 우선이고 동점은 입력 순서를 유지합니다. 정의되지 않는 비율은 맨 뒤로 보내고 전부 정의되지 않으면 선택을 중단합니다.
- `walk_forward`는 매번 과거 학습 구간을 `test`만큼 늘립니다. 신호는 점수에서 제외한 간격까지 이미 관측한 가격으로 준비할 수 있습니다. 후보 선정 전에는 주문할 수 없어 첫 체결은 max(start, train_end + lag) 이후입니다. 각 검증 구간은 현금으로 시작하고 끝에 청산 비용을 반영합니다. 구간 수익률을 이어 복리로 계산하며 파산하면 중단합니다. 마지막에 길이가 모자라 남은 구간 수는 `unused_bars`입니다.
- `experiment`는 검증 시작 때부터 미리 고정한 min(1, gross_limit) 비중과 비교합니다. 마지막 구간에서 같은 후보를 한 구간 지연, 비용 5bp 추가, 한 구간 지연과 비용 10bp 추가 조건으로 재평가합니다. `market`은 마지막 검증 종점까지의 시장 전체 진단이고 `stats`는 검증 수익률만 합친 결과입니다. `stress` 단독 호출은 입력 전체를 평가합니다.
- `bootstrap`은 이미 계산한 순수익률에서 연속된 블록을 원형으로 이어 복원 추출합니다. 실험 기본값은 200회, 블록 크기 min(5, 검증 수익률 개수), 시드 42입니다. 분위수는 근처 관측값 간 의존성이 반복된다는 조건의 변동 폭입니다. 전략 선택의 불확실성과 시장 구조 변화는 반영하지 않습니다. 최종 구간을 따로 남겨 두고, 비용과 매개변수를 조금씩 바꾸고 최악의 구간을 살펴보세요. 검증 결과를 반복해서 보며 조정하면 독립성이 사라집니다.

## 평평한 영역에서 고르기

`compare`, `walk_forward`, `experiment`의 기본값 `selection="best"`는 학습 점수가 가장 높은 후보를 고릅니다. `selection="plateau"`는 후보마다 자기 점수와 인접 후보 점수의 평균인 `neighbor_score`를 구해 그 값으로 정렬합니다. 인접 후보는 이름이 같고 수치 인자 하나만 다르며 그 인자 값 사이에 다른 후보가 없는 후보입니다. `neighbors`는 평균에 들어간 인접 후보 수입니다. 인접 후보가 없으면 자기 점수를 그대로 씁니다. 따라서 이름이 서로 다른 후보만 있으면 `best`와 같은 순서입니다. `plateau(rows)`를 직접 호출해 `compare` 결과를 다시 정렬할 수도 있습니다.

```python
from apthq.research import compare, grid
from apthq.tools import read_csv

p = read_csv("examples/market.csv")["close"][:121]
rules = grid("momentum", window=[4, 6, 8, 12, 16, 24], threshold=[0, 0.003])
costs = {"lag": 1, "fee_bps": 2}
assert compare(p, rules, **costs)[0]["candidate"]["threshold"] == 0.003
top = compare(p, rules, selection="plateau", **costs)[0]
assert top["candidate"] == {"window": 8, "threshold": 0, "name": "momentum"}
assert top["neighbors"] == 3 and top["neighbor_score"] < top["score"]
```

격자 간격과 범위가 결과를 좌우합니다. 격자 가장자리의 후보는 인접 후보가 적습니다. 평균이 높아도 검증 구간의 성과를 보장하지 않으므로 [최종 검증](audit.ko.md)은 그대로 수행하세요. `audit`, `null_search`, `pbo`는 이 옵션을 받지 않습니다. 최고점 대신 안정된 영역을 고른다는 발상은 [Frankfurt Hedgehogs의 공개 글](https://github.com/HendrikMS/imc-prosperity-3)에서 참고했고 인접 평균 규칙은 이 프로젝트에서 정했습니다.

## 평가에 쓰는 구간

`compare`, `walk_forward`, `experiment`, [audit](audit.ko.md), [null_search](nulls.ko.md)에 `eligibility`를 지정합니다. 기본값 `from_start`는 첫 구간부터 모두 채점합니다. 지표 준비 중에는 현금 수익률이 0입니다. 각 후보의 학습 점수와 함께 아래 인덱스를 확인하세요. 0부터 셉니다.

| 필드 | 의미 |
| --- | --- |
| `first_valid_decision` | 가격의 실제 움직임과 무관하게 지표 계산에 필요한 이력이 처음 확보되는 종가 |
| `first_fill_opportunity` | 첫 판단 시점에 체결 지연을 더한 값. 마지막 거래 가능 시점을 넘을 수 있음 |
| `eligible_intervals` | max(0, 수익률 개수 − 첫 체결 가능 시점) |
| `first_nonzero_decision` | 공매도 제한을 반영한 뒤 처음으로 목표 비중이 0이 아닌 시점. 공통 평가 시작 전 이력도 포함 |
| `first_fill_index` | 평가 구간에서 최초로 실제 거래가 발생한 시점. 신호가 없거나 거래 보류 조건에 걸리면 null |
| `scored_from`, `scored_intervals` | 모든 후보에 공통으로 적용하는 평가 시작 종가와 수익률 개수 |

`eligibility="common_ready"`는 모든 후보의 첫 체결 가능 시점 중 가장 늦은 시점부터 무포지션으로 평가합니다. 지표에는 앞선 가격을 그대로 쓰고 체결 지연은 한 번 적용합니다. 무작위 경로 재탐색과 PBO 행렬에도 같은 기준을 씁니다. 준비가 끝난 뒤에도 신호가 없어 현금 상태인 전략은 유효합니다. 무거래 자체를 검정하려면 `{"name":"cash"}`를 후보에 넣습니다. 공통 구간이 하나도 없으면 `compare`는 전부 `incomparable`과 null 점수를 반환하고, 순차 검증에서는 오류로 선택을 중단합니다.

```python
from apthq.research import compare, grid

p = [100, 101, 102, 100, 99, 98, 97, 96, 95]
rules = grid("momentum", window=[1, 4])
old = compare(p[:5], rules, lag=1)
assert old[0]["status"] == "no_eligible_intervals" and old[0]["score"] == 0
assert old[1]["stats"]["trade_bars"] == 2 and round(old[1]["score"], 6) == -0.058824
assert all(r["score"] is None for r in compare(p[:5], rules, eligibility="common_ready"))
```

## 기준 전략의 진입 시점

`experiment`와 `audit`의 `references`는 고정 비중 기준 전략을 두 시점에서 모두 계산합니다. `reference_timing`으로 `reference`에 쓸 결과를 고릅니다. `experiment` 기본값 `precommitted`는 검증 시작 시점부터 체결하도록 미리 주문합니다. `audit` 기본값 `selection_lag`는 후보 선택 시점에 주문해 max(start, train_end + lag)부터 체결 가능합니다. 공백이 체결 지연 이상이면 두 기준의 진입 시점이 같습니다. 각 검증 구간이나 홀드아웃의 `first_fill_index`와 `reference_first_fill_index`로 실제 첫 거래 시점을 확인합니다.

종가 100~119, 학습 12구간, 모멘텀 3, 돌파 5, 지연 2, 비용 0에서 공백이 0이면 사전 주문 기준은 112에 진입해 +6.25%입니다. 선택된 모멘텀과 선택 후 주문 기준은 114에 진입해 +4.386%입니다. 공백을 2로 두면 셋 모두 119까지 +4.386%입니다. `fold_boundary="flat_to_flat"`은 구간마다 청산하고 새로 진입한다는 뜻입니다. 연속 운용은 바뀐 보유 비중을 다음 구간으로 넘겨 이 거래를 줄일 수 있습니다. 비용을 비교할 때 경계 처리부터 맞추세요.

## 지표 읽기

`performance`에는 단순 수익률을 소수로 넣습니다. `periods=1`이면 한 구간 단위입니다. 하루 한 관측이며 1년에 거래일 252일을 가정할 때만 252를 사용하세요. 평균과 risk_free는 구간당 값입니다. 변동성은 표본표준편차에 √periods를 곱합니다. 샤프 비율은 초과수익 평균을 표본표준편차로 나누고 √periods를 곱합니다. 소르티노 비율의 분모는 양의 초과수익을 0으로 놓은 전체 구간 제곱평균의 제곱근입니다. 정의되지 않는 비율은 null입니다. 복리 환산율은 최종 자산을 periods/count 제곱한 뒤 1을 뺀 값입니다. 칼마 비율은 이를 최대낙폭으로 나눕니다. 낙폭에는 초기 자산도 포함합니다. 고점 미회복 기간은 직전 최고 자산에 못 미친 연속 관측 횟수이고 승률은 양의 수익률 구간 비율입니다.

과거 VaR는 손실 −r의 누적 확률이 신뢰수준에 처음 이르는 값입니다. CVaR는 최악의 1−confidence 비중을 평균하며 경계 관측값은 필요한 만큼만 가중합니다. 손실 지표가 음수일 수도 있습니다. 진단에는 연속한 수익률의 상관계수, 인접 수익률 곱이 양수인 비율, 순가격 변화 절댓값을 전체 이동 거리로 나눈 효율도 포함됩니다.

### 참고한 자료

[시계열 분할 안내](https://scikit-learn.org/stable/modules/generated/sklearn.model_selection.TimeSeriesSplit.html)에서 확장 학습 구간과 간격을, [Bailey 등의 연구](https://doi.org/10.2139/ssrn.2811989)에서 반복적인 후보 선택의 함정을 참고했습니다. [Lo의 연구](https://rpc.cfainstitute.org/research/financial-analysts-journal/2002/the-statistics-of-sharpe-ratios)는 자기상관이 있을 때 샤프 비율의 제곱근 환산이 왜곡될 수 있음을 설명합니다. [arch 안내서](https://bashtage.github.io/arch/doc/bootstrap/timeseries-bootstraps.html)는 원형 블록 추출을 설명합니다. 이 자료들을 웹에서 열람해 표준 라이브러리로 직접 구현했습니다.

## 결정 시점 맞추기

t=0에 10을 보고 50%를 요청합니다. 한 구간 뒤 t=1에 12로 매수하고 t=2에 15로 평가합니다. 자본 100 중 50을 매수해 현금 50이 남고 62.5에 청산합니다. 편도 10bp면 최종 자산은 112.3875입니다. 가장 긴 예열 구간 이후로 첫 결정을 통일하고 지표 계산에는 이전 관측치를 유지합니다. 이력이 부족한 후보의 제외 이유를 기록합니다. 독립 구간은 청산 후 현금을 재설정합니다. 연속 운용은 변동된 비중·미체결 주문·비용·학습 상태를 이어갑니다. [시각](data-contract.ko.md) · [회계](accounting.ko.md)
```python
from apthq.backtest import backtest

assert (
    abs(100 * backtest([10, 12, 15], [0.5, 0, 0], lag=1, fee_bps=10)["equity"][-1] - 112.3875)
    < 1e-9
)
```
