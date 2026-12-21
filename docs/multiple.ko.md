# 다중검정과 샤프 비율 선택 편향

[English](multiple.en.md) · [소스](../apthq/multiple.py) · [테스트](../tests/test_multiple.py)

순위를 확인하기 전에 함께 비교할 가설 집합을 정하고 성과가 나빴던 매개변수도 모두 기록합니다. 시간순으로 마지막 구간을 따로 남겨 두세요. 보정 기법으로 미래 참조나 평가 구간 재사용을 해결할 수 없습니다.

```python
from apthq.multiple import adjust_pvalues, probabilistic_sharpe, deflated_sharpe

p = [0.01, 0.001, 0.04, 0.03, 0.08]
assert adjust_pvalues(p, "holm")["discoveries"] == 2
assert adjust_pvalues(p, "bh")["discoveries"] == 4
r = [0.01, -0.02, 0.04, -0.01, 0.02, 0.01]
fixed = probabilistic_sharpe(r)
search = deflated_sharpe(r, [-0.2, 0.1, fixed["sharpe"]])
print(fixed["psr"], search["benchmark"], search["dsr"])
```

관측값 6개로 계산한 예제의 결과는 약 0.8083, 0.2516, 0.6214입니다. 이처럼 짧은 표본으로는 점근적 근사를 신뢰하기 어렵습니다.

## 하나의 가설 집합 보정

`adjust_pvalues(pvalues, method="holm", alpha=.05)`는 [0,1] 범위의 원래 p값을 받아 입력 순서대로 보정값을 돌려줍니다. 보정값이 alpha 이하인 귀무가설을 기각합니다. 검정 수 m, 1부터 시작하는 오름차순 순위 i에 대해 보정값 상한은 1입니다.

| 방법 | 계산 | 통제 대상 |
|---|---|---|
| bonferroni | m × p | 검정 간 의존 구조와 무관하게 한 건 이상 잘못 기각할 확률 |
| holm | (m−i+1) × 정렬한 p의 앞에서부터 누적 최댓값 | 같은 가족단위 오류율을 단계적으로 통제 |
| bh | m × 정렬한 p / i의 뒤에서부터 누적 최솟값 | 독립 또는 적절한 양의 의존 조건에서 기각 중 거짓 발견 비율의 기댓값 |

비슷한 전략들이 상관된다는 사실만으로 BH의 조건을 충족한다고 볼 수 없습니다. 의존 구조가 불분명하면 Holm을 우선 고려하세요. 원래 p값을 계산할 때도 수익률 자기상관이나 관측 기간 중첩을 반영한 타당한 귀무모형이 필요합니다.

## 구간별 샤프 비율

`probabilistic_sharpe(changes, benchmark=0, risk_free=0)`는 상수가 아닌 비용 차감 후 단순 수익률 4개 이상과 구간당 무위험 수익률을 받습니다. 샤프 비율 S는 평균 초과수익률을 **표본** 표준편차로 나눕니다. 왜도 g와 피어슨 첨도 k는 표준화한 경험적 중심 모멘트입니다. 분모는 T이며 정규분포의 k는 3입니다. 표준오차는 √[(1−gS+(k−1)S²/4)/(T−1)]입니다. 기준 B에 대한 점수는 Φ((S−B)/SE)입니다. 우측 단측 p값은 수치 안정성을 위해 따로 계산합니다.

`deflated_sharpe(changes, trial_sharpes, effective_trials=None, risk_free=0)`는 실력이 없다고 가정할 때의 기대 최대 샤프 비율을 기준으로 사용합니다. 선택한 전략까지 포함해 같은 표본·비용 조건에서 계산한 후보 전체의 **구간당** 샤프 비율을 넣습니다. performance에서 periods=1을 사용하세요. 유효 시행 수 N > 1, 후보 간 샤프 비율의 표본표준편차 s, γ ≈ 0.577216일 때 B ≈ s[(1−γ)Φ⁻¹(1−1/N)+γΦ⁻¹(1−1/(Ne))]입니다. 유효 시행이 한 번이거나 후보 간 분산이 0이면 B = 0입니다. effective_trials에는 1 이상 후보 수 이하의 실수를 넣을 수 있습니다. 1에 가까운 소수에서 근사식이 음수가 되면 B = 0으로 둡니다. dsr과 psr_zero를 비교하세요.

기본값은 모든 후보가 독립이라고 가정합니다. 근거가 있다면 1부터 전체 후보 수까지의 수로 유효 시행 수를 지정할 수 있습니다. 샤프 비율 목록만으로 의존성을 추정하지 않습니다. N이 작으면 최대값 근사 오차가 커질 수 있습니다. 두 점수는 수익률 모멘트가 안정적이고 시간상 독립이라는 가정 아래의 정규 근사입니다. 전략이 참일 사후확률이나 미래 성과 보장을 의미하지 않습니다.

## 참고 자료

로컬 퀀트 강의 3·17장에서 비교 집합과 실험 기록 원칙을 참고했습니다. [statsmodels](https://www.statsmodels.org/stable/generated/statsmodels.stats.multitest.multipletests.html)와 [R p.adjust](https://stat.ethz.ch/R-manual/R-devel/library/stats/html/p.adjust.html)에서 보정법을, [Bailey와 López de Prado 논문 식 1~2](https://davidhbailey.com/dhbpapers/deflated-sharpe.pdf)에서 선택 편향 기준값을 대조했습니다.

선택 전에 가설군을 정의하고 실패·중복 인자·후속 실험을 같은 family ID로 연결하세요. effective_trials의 가정과 민감도를 남기세요. 고유값 요약만으로 시행 수를 확정하기 어렵습니다. **평균** 비교에는 같은 날짜의 차이와 [HAC](factors.ko.md)를 씁니다. 샤프 자체는 [Lo의 연구](https://rpc.cfainstitute.org/research/financial-analysts-journal/2002/the-statistics-of-sharpe-ratios)를 참고하세요. PSR의 표본 수를 유효 표본 수로 바꾸는 것만으로 시계열 의존성이 보정되지는 않습니다.

## 페어 탐색 전에 모의실험 횟수 정하기

```python
from apthq.multiple import test_budget

plan = test_budget(6, simulations=199, observations=120)
assert plan["family_size"] == 15 and plan["min_simulations"] == 299
assert plan["feasible"] and not plan["resolution_sufficient"]
assert test_budget(5, directions=2, windows=3)["family_size"] == 60
```

자산 n개에서 순서를 무시한 페어 수는 n(n−1)/2입니다. 회귀 방향과 학습창 개수를 곱하면 검정군 크기 m입니다. Y를 X에 회귀하고 X를 Y에 회귀하는 두 방향을 모두 시도하면 2배로 셉니다. 추가 설정과 앞서 시도한 탐색도 검정군 정의에 반영하세요. [1을 더하는 몬테카를로 보정](https://pubmed.ncbi.nlm.nih.gov/21044043/)에서 가능한 최소 p값은 1/(B+1)입니다. [Holm 보정](https://stat.ethz.ch/R-manual/R-devel/library/stats/html/p.adjust.html)으로 하나라도 기각하려면 α/m에 도달해야 하므로 B가 최소 ceil(m/α)−1회 필요합니다. α = 0.05에서 한 방향과 학습창 한 개를 쓸 때의 값입니다.

| 자산 수 | m | 첫 임계값 | 최소 B |
| --- | --- | --- | --- |
| 5 | 10 | 0.005000 | 199 |
| 6 | 15 | 0.003333 | 299 |
| 14 | 91 | 0.000549 | 1,819 |
| 15 | 105 | 0.000476 | 2,099 |
| 20 | 190 | 0.000263 | 3,799 |

`resolution_sufficient`는 요청한 B가 이 해상도를 만족하는지, `requested_feasible`은 요청한 B로 [페어 검정](pairs.ko.md)을 호출할 수 있는지 나타냅니다. `feasible`은 허용 범위 안에 임계값에 도달할 B가 존재하는지 표시합니다. 호출당 관측 수는 16~50,000개, 모의실험 횟수는 19~1,999회, 두 수의 곱은 200만 이하입니다. 자산이 14개여도 관측 수가 2,000개면 최대 1,000회여서 기각이 불가능합니다. 실행 전에 `warnings`를 확인하세요.

해상도가 충분해도 검정력과 모형의 타당성은 따로 평가해야 합니다. Holm 보정은 각각 유효한 p값 사이의 의존을 허용합니다. 같은 시드와 같은 길이로 검정하면 모의 귀무분포가 같아 무관한 페어에서도 분포 추정 오차가 함께 움직입니다. 사전 정의한 검정을 빠짐없이 세고 기준 모형을 확인한 뒤 p값을 보기 전에 반복 수를 고정합니다.

## 샤프 비율의 구간과 최소 실적 기간

`sharpe_inference(changes, benchmark=0, risk_free=0, confidence=0.95, lags=0)`는 구간당 샤프 비율 S, PSR과 같은 표준오차 √[(1 − γ₃S + (γ₄ − 1)S²/4)/(T − 1)], 양측 정규 구간을 반환합니다. `min_track_record`는 S가 기준 S*보다 클 때 PSR이 confidence에 이르는 데 필요한 관측 수 1 + (1 − γ₃S + (γ₄ − 1)S²/4) × ratio × (z/(S − S*))²입니다. z = max(0, Φ⁻¹(confidence))입니다. `confidence ≤ 0.5`이면 S가 기준을 넘는 순간 단측 확률 목표를 이미 충족하므로 이 식의 하한인 1을 반환합니다. S가 기준 이하이면 null입니다. `track_record_met`은 추정값이 있고 현재 관측 수가 그 값 이상일 때만 참입니다.

`lags`가 양수이면 수익률의 바틀렛 가중 장기분산 비율 `dependence_ratio` = 1 + 2Σ(1 − k/(lags+1))ρₖ의 제곱근을 표준오차에 곱해 `adjusted_standard_error`와 구간, z, PSR에 반영합니다. 평균 추정의 의존성만 반영하는 근사입니다. 음의 자기상관이면 비율이 1보다 작아 구간이 좁아집니다. 비율이 0 이하이면 오류입니다. 관측치는 4개 이상이어야 합니다.

```python
from apthq.multiple import sharpe_inference

r = sharpe_inference([0.01, -0.02, 0.04, -0.01, 0.02, 0.01, 0.03, -0.01])
assert round(r["sharpe"], 4) == 0.4166 and round(r["standard_error"], 4) == 0.3783
assert r["interval"][0] < 0 < r["interval"][1] and not r["track_record_met"]
```

구간당 샤프 0.42도 관측치 8개로는 0과 구분되지 않습니다. 후보를 고른 뒤라면 [선택 보정](#구간별-샤프-비율)을 함께 보세요. 최소 실적 기간은 [Bailey와 López de Prado](https://www.risk.net/journal-risk/2223785/sharpe-ratio-efficient-frontier), 보고 항목 구성은 [López de Prado, Lipton, Zoonekynd](https://papers.ssrn.com/abstract=5520741)를 참고했습니다. 논문 전문의 수치를 대조하지는 않았습니다.
