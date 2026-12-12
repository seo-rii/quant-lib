# 같은 관측치에서 예측과 정책 비교하기
[English](forecast-comparison.en.md) · [처음으로](../README.ko.md) · [구현](../apthq/forecast.py) · [테스트](../tests/test_forecast.py)

## 고정한 두 예측 중 어느 쪽의 오차가 작았나

종목과 예정된 결정 시점마다 한 행을 만듭니다. 두 예측을 종목, 결정 시각, 예측 기간, 목표 종료 시각으로 맞춘 다음 합칩니다. 한 호출에 후보와 예측 기간은 하나씩만 넣습니다. 실현값과 공개 시각은 두 예측에 공통입니다. `target_end`와 `available_at`은 다를 수 있습니다. fold, fit_id, candidate_id 및 기준선의 실험 이력을 보존하세요. JSON의 시각은 정수입니다. `as_of`까지 공개된 결과만 평가하며 실현값 0은 유효합니다.

```python
from apthq.forecast import loss_table, interval_score

rows = [
    dict(
        asset="A",
        decision=t,
        horizon=1,
        target_end=t + 1,
        available_at=a,
        prediction=p,
        reference=2,
        actual=0,
        candidate_id="fixed",
        fold=0,
        fit_id="v1",
    )
    for t, (a, p) in enumerate([(1, 1), (7, 1), (3, 3), (4, 1)])
]
out = loss_table(rows, as_of=3, lags=1)
assert out["differences"] == [3, None, -5, None]
assert out["hac"]["mean"] == -1
assert interval_score(3, 0, 2, alpha=0.1) == 22
```

시점 0의 기준 제곱오차 4에서 후보 오차 1을 빼면 3입니다. 시점 2의 차이는 −5입니다. 미확정 행은 자리를 유지하되 실현값과 순수익을 가립니다. 관측 가능한 종목이 하나도 없는 날도 빈 행으로 표시하세요. 시차는 날짜별로 묶은 뒤 행 순서로 세므로 간격이 불규칙하다면 사건 수입니다. 필요하면 `warmup`, `missing`, `pending`, `ineligible` 상태를 지정하세요. 기본 `ok`도 공개 시각을 확인합니다. 후보끼리 같은 유니버스를 쓰세요. 날짜마다 대응되는 종목에 한해 사전에 정한 양의 가중치를 재정규화합니다. 결측이 특정 원인에 편중될 수 있으니 표본 수를 확인하세요.

수준 예측에는 `absolute`·`squared`, 음수가 아닌 실현 대용치와 **분산** 예측에는 같은 하한의 `qlike`, 이진 결과와 확률에는 `brier`·`log`를 씁니다. 로그 손실은 [0,1] 확인 후에만 절단합니다. 비용·실제 보유 비중·순수익은 별도로 기록합니다. [forecast_lab.py](../examples/forecast_lab.py)는 교대 방향, 즉시 체결, 편도 10bp를 미리 정합니다. `python3 -m examples.forecast_lab`에서 제곱오차는 평균 9.90×10⁻⁷ 개선되지만 순수익률은 −1.1945%이고 현금은 0%입니다. 설명을 위해 만든 반례입니다.

## 각 통계량은 어떤 질문에 답하나

|질문|방법|한계|
|---|---|---|
|평균 손실 차이가 양수인가?|`loss_table`과 [HAC](factors.ko.md), h−1 부근과 더 긴 시차 비교|두 예측열의 정규근사 구간입니다. DM 소표본 보정과 내포 모형의 Clark–West 보정은 적용하지 않습니다. [Diebold](https://www.nber.org/papers/w18391)를 참고하세요.|
|부호가 무작위여도 이런 최고점이 나오나?|[null_search](nulls.ko.md)|특정 귀무모형에서 재선택합니다. [PBO](overfit.ko.md)는 분할에 따른 순위 불안정성을 봅니다.|
|기준보다 평균 손실이 낮은 후보가 하나라도 있나?|T × K 기준 손실 − 후보 손실 행렬의 `spa`|고정된 후보와 같은 시각의 가산 손실, 약한 의존성, 타당한 블록 길이가 필요합니다.|
|범위 검정에서 살아남은 후보는?|작을수록 좋은 손실 행렬의 `mcs`|제외하지 못했다는 사실로 동등성을 입증할 수 없습니다.|
|샤프 차이가 얼마나 변하나?|초과수익 열의 `paired_sharpe`|두 열에 같은 재표본 인덱스를 적용해 백분위 구간을 구합니다. 분산 0으로 제외한 횟수를 확인하세요.|
|평가 도중 중단해도 되나?|독립된 전체 경로별 차이의 `bounded_sequence`|고정된 사전 범위와 공통 평균이 필요합니다. α/[n(n+1)]에 Hoeffding과 합집합 상계를 적용합니다. 관측한 극값으로 범위를 정하지 마세요. [신뢰수열](https://arxiv.org/abs/1810.08240)|

[SPA](https://arch.readthedocs.io/en/stable/multiple-comparison/generated/arch.bootstrap.SPA.html)와 [MCS](https://doi.org/10.3982/ECTA5771)에 쓰는 `block_indices(n, block, samples, seed)`는 균일한 위치에서 시작해 확률 1/block로 다시 뽑고, 나머지 경우 원형으로 다음 행을 사용합니다. 다른 구현과 대조할 때는 같은 `indices` 행렬을 넘기세요. 열 평균과 쌍별 차이를 부트스트랩 평균의 표본 표준편차로 나눕니다. SPA는 max(0, 평균/표준오차)를 재표집 최댓값과 비교합니다. 통계량이 −√(2 log log T) 이상인 열은 평균을 빼고 그보다 낮은 후보는 음의 평균을 유지합니다. 항상 0인 열은 표시하고 제외합니다. MCS는 표준화한 쌍별 차이의 절댓값 최댓값으로 검정하고 기각되면 가장 불리한 차이를 보인 후보를 제거합니다. 동일한 경로는 동률이고 그 외 분산 0인 차이는 거부합니다. 꼬리 비율은 동점을 포함하고 분자·분모에 1을 더합니다. `spa`는 `expected_blocks` = T/block도 반환합니다. 블록 수가 적으면 부트스트랩 표준오차가 작게 잡혀 과하게 기각합니다. 독립 정규 손실 차이, K = 5, 199회 재표집, 명목 5%에서 측정한 기각률은 T/block = 6(120/20)에서 20%, 12에서 16%, 24에서 10%, 50에서 6.5%였고 block = 1이면 6.5%였습니다(조건마다 400회). 블록 수가 50 미만이면 p값을 느슨한 쪽으로 읽으세요. 구현 규칙을 명시한 자체 연구 함수입니다. 학습·선택 과정을 평가하려면 시간순 자료에서 다시 적합하세요.

완전한 날짜 4~50,000개, 1~32열, 인덱스 최대 200만 개, 재표집 손실 최대 1천만 셀입니다. MCS의 K³ × 반복 수는 800만 이하입니다. 시간은 O(TKB)에 MCS의 O(K³B)가 더해집니다. 인덱스와 평균 저장은 O((T+K)B), 쌍별 차이는 O(K²B)입니다. 손실표는 Python 50,000행, 도구 256행까지입니다. HAC는 O(T × 시차)가 추가됩니다. 경로 효용을 날짜별로 쪼개거나 재고·대기열 상태를 잘라 붙이지 마세요. 비가산 점수는 같은 외생 경로에서 정책 전체를 재실행합니다.

## 시계열 의존성과 예측구간

`sum_sharpe`는 분모 n의 자기공분산으로 산술 합의 qμ / √[qγ₀ + 2Σ(q−k)γₖ]를 구합니다. 분산이 0에 가까워 불안정하면 추정치를 비웁니다. [Lo](https://rpc.cfainstitute.org/research/financial-analysts-journal/2002/the-statistics-of-sharpe-ratios)를 참고하세요. [구간 점수](https://sites.stat.washington.edu/raftery/Research/PDF/Gneiting2007jasa.pdf)는 폭에 구간 밖 거리의 2/α배를 더합니다. [ARIMA](autoreg.ko.md)는 학습 구간의 h단계 변화량 분위수와 비교합니다.

`adaptive_intervals`는 별도 보정 표본의 절대오차를 고정합니다. 결정은 0부터 as_of−1까지 최대 N개입니다. 다음 결정 전에 공개 순으로 결과를 반영합니다. 구간 밖 여부 m이 확인되면 수준에 step × (α−m)을 더하고 [0,1]로 제한합니다. 경험 순위도 1~보정 표본 수 사이로 제한합니다. 시장 상태별로 누락률·폭·점수를 확인하세요. [Gibbs와 Candès](https://arxiv.org/abs/2106.00170)를 참고한 변형입니다. 지연과 절단으로 이론적 조건이 달라지며 시점별 조건부 보장을 제공하지 않습니다.
