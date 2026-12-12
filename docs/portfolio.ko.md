# 다자산 전략과 비중 제약

[English](portfolio.en.md)

가격은 **시간 × 자산** 순서의 리스트로 넣습니다. 가장 오래된 관측값이 첫 행입니다. 자산별 열 순서를 고정하고 시점을 맞춘 뒤 유한한 양수 가격만 사용하세요. 시점 `t`의 목표 비중은 해당 행을 관찰한 뒤 정합니다. 실제로 정보를 알게 되는 시각에 맞춰 체결을 늦추세요. 아래 예시는 합성 가격에 다음 종가 체결과 예시 수수료를 적용합니다.

```python
from apthq.backtest import replay
from apthq.portfolio import (
    asset_returns,
    covariance,
    min_variance,
    risk_budget,
    risk_contributions,
    allocation_path,
    rotate,
    pair_trade,
    scale_to_risk,
    rebalance,
)

px = [[100, 100, 100], [102, 99, 103], [105, 101, 101], [104, 100, 106], [108, 103, 105]]
cov = covariance(asset_returns(px))
w = min_variance(cov, cap=0.5)
print([round(x, 4) for x in w])  # [0.2824, 0.3534, 0.3642]
b = risk_budget(cov, [2, 1, 1])
print([round(x, 3) for x in risk_contributions(b, cov)])  # [0.5, 0.25, 0.25]

# 연간 252구간으로 가정한 마지막 관측 시점의 목표 비중
desired = scale_to_risk(b, cov, target=0.08, periods=252, gross=1, cap=0.6)
print(rebalance([0.3, 0.3, 0.4], desired, band=0.01, turnover_limit=0.2))

# 과거 시뮬레이션에서는 각 시점까지의 데이터로만 목표 비중 계산
path = allocation_path(px, window=2, step=1, method="min_variance", cap=0.6)
print(replay(px, path, lag=1, fee_bps=2)["equity"])
print(rotate(px, window=2, top=1, long_short=True)[-1])
print(pair_trade([row[:2] for row in px], window=3)[-1])
```

## 한 시점의 포트폴리오 계산

| 함수 | 사용법 |
|---|---|
| `asset_returns(prices)` | 가격 T행에서 T−1행의 단순수익률을 구합니다. 각 가격을 직전 가격으로 나눈 뒤 1을 뺍니다. 최소 두 행이 필요합니다. |
| `covariance(returns, shrinkage=0.1)` | 두 행 이상의 수익률에서 분모가 표본 수−1인 표본 공분산 S를 구하고 비대각 성분에 1−shrinkage를 곱합니다. 1이면 자산 간 상관을 0으로 처리합니다. |
| `portfolio_risk(weights, cov, periods=1)` | 표준편차 √(periods × wᵀΣw)를 구합니다. 시간 단위 환산에는 구간별 수익률 간 상관이 없다고 가정합니다. |
| `risk_contributions(weights, cov)` | 위험 기여율 wᵢ(Σw)ᵢ / (wᵀΣw)를 구합니다. 총합은 1이고 헤지 자산의 기여율은 음수일 수 있습니다. 분산이 0이면 `ValueError`가 발생합니다. |
| `inverse_volatility(cov)` | 표준편차의 역수에 비례해 배분합니다. 상관관계는 비중에 영향을 주지 않습니다. |
| `min_variance(cov, cap=1.0)` | 공매도 없이 합계 1로 배분합니다. 분산을 줄일 여지가 허용오차 이내가 될 때까지 한계 위험이 높은 자산에서 낮은 자산으로 비중을 옮깁니다. 종목별 상한은 1/N 이상 1 이하입니다. |
| `risk_budget(cov, budget)` | 양수인 위험 예산 비율을 정규화한 뒤 순환 좌표 하강법으로 각 자산의 위험 기여율을 맞춥니다. |
| `risk_parity(cov)` | 위험 예산을 균등하게 줍니다. 공분산이 대각행렬이면 역변동성 비중과 같습니다. |
| `allocate(prices, method="risk_parity", shrinkage=0.1, cap=1.0)` | 세 행 이상의 입력 전체를 사용합니다. `equal`, `inverse_volatility`, `min_variance`, `risk_parity` 중 하나를 선택합니다. 상한 변경은 최소분산 방식만 지원합니다. |

공분산행렬은 대칭 양의 준정부호여야 합니다. 위 표의 최소분산과 위험예산 함수는 개별 자산의 양의 분산을 요구합니다. 가격이 고정된 열을 발견하면 데이터 갱신이 멈췄는지 확인하고 제외하거나 현금으로 분리하세요. 특이행렬에서는 수렴하지 않을 수 있으니 훈련 구간에서 축소 강도를 높여 보세요. 최소분산은 비중 이동 10,000번, 위험 예산은 전체 좌표 순회 2,000번 이내에 수렴하지 않으면 `ValueError`를 발생시킵니다. 자산 수가 적은 경우에 적합합니다. 공분산 추정은 O(TN²), 공분산 검사는 O(N³), 위험 예산 계산의 한 번 순회는 O(N²)입니다.

## 같은 날짜에 포트폴리오 비교하기

저장소 루트에서 `python3 -m examples.allocation_lab`을 실행하세요. [실습 코드](../examples/allocation_lab.py)는 상관관계가 있는 네 자산의 합성 가격을 만들고 중간에 공통 변동성을 바꿉니다. 공분산 추정법 세 가지와 배분법 일곱 가지를 같은 검증 구간 다섯 개에서 비교합니다. [구현](../apthq/allocation.py)과 [테스트](../tests/test_allocation.py)는 Python 3.9 표준 라이브러리로 실행됩니다.

```python
from apthq.allocation import (
    allocation_report,
    black_litterman,
    compare_allocations,
    estimate_covariance,
    fit_pca,
    hrp,
    optimize_portfolio,
    project_pca,
)
from apthq.portfolio import asset_returns
from examples.allocation_lab import synthetic_prices

prices = synthetic_prices()
history = prices[:81]
train = asset_returns(history)
risk = estimate_covariance(train, estimator="oas")
cov = risk["covariance"]
print(risk["rank"], risk["condition_number"], risk["shrinkage"])
print(hrp(cov)["order"])
fit = fit_pca(train, components=2)
print(project_pca(fit, asset_returns(prices[80:82])))

current = [0.3, 0.2, 0.3, 0.2]
solution = optimize_portfolio(cov, current=current, cost_bps=3, risk_aversion=10, cap=0.4)
assert solution["converged"] and solution["constraint_violation"] < 1e-10
views = {"p": [[1, -1, 0, 0]], "q": [0.0002], "omega": [[0.00001]]}
prior = [0.0001] * 4
print(black_litterman(cov, prior, **views)["posterior"])
print(allocation_report(history, "black_litterman", "oas", views=views)["weights"])

results = compare_allocations(
    prices,
    train=80,
    test=20,
    estimator="oas",
    components=2,
    views=views,
    cost_bps=3,
    risk_aversion=10,
    options={"lag": 1, "fee_bps": 2, "slippage_bps": 1},
)
assert len(results["folds"]) == 5
for name, row in results["methods"].items():
    print(
        name,
        row["risk_rmse"],
        row["mean_concentration"],
        row["stats"]["turnover"],
        row["stats"]["total_return"],
    )
```

위 예제에서 OAS를 적용한 동일비중 전략의 구간당 위험 예측 RMSE는 약 0.00234, 누적 회전율은 2.63, 비용 차감 후 수익률은 −0.76%입니다. 최소분산 전략은 오차가 0.00165로 작지만 회전율은 3.12로 높습니다. 거래 비용에 벌점을 주면 회전율을 낮출 수 있고 실현 위험도 달라집니다. 수치는 합성 가격의 경로와 체결 가정에 따라 달라집니다.

### 공분산과 조건수

`estimate_covariance(returns, estimator="fixed", shrinkage=0.1, decay=0.94)`에는 T × N의 **수익률**을 입력합니다. `allocation_report(prices, method="risk_parity", ...)`에는 **가격**을 넣으면 수익률을 먼저 계산합니다. 두 함수 모두 `covariance`, `nobs`, `nassets`, `effective_nobs`, `estimator`, `shrinkage`, `target`을 반환합니다. 세 방식 모두 자산별 평균을 빼며 관측 시각이 일치하고 누락된 값이 없어야 합니다.

| 추정법 | 계산 방식 |
|---|---|
| `fixed` | T−1로 나눈 표본 공분산을 S라고 두면 결과는 (1−λ)S + λ diag(S)입니다. λ는 0 이상 1 이하로 지정하며 0이면 S입니다. |
| `oas` | S를 tr(S)I/N 방향으로 축소합니다. [Chen 외 논문 식 23](https://arxiv.org/pdf/0907.4698#page=8)에 평균 추정 후의 자유도 ν = T−1을 사용합니다. A = tr(S²), B = tr(S)²일 때 λ = min(1, ((1−2/N)A + B) / ((ν+1−2/N)(A−B/N)))입니다. 분모가 0이면 λ = 1을 씁니다. 이 방식의 배경인 독립 정규표본 가정이 금융 시계열에서는 맞지 않을 수 있습니다. |
| `ew` | 최신 관측값부터 0, 1, 2, … 순으로 `decay`를 거듭제곱하고 가중치 합을 1로 정규화합니다. 가중평균을 뺀 뒤 계산한 가중 공분산을 1−Σw²로 나눕니다. 유효 표본 크기는 1/Σw²입니다. 감쇠율은 0 초과 1 이하이며 1이면 S입니다. [가중 공분산 보정식](https://pandas.pydata.org/docs/user_guide/window.html#exponentially-weighted-window)을 참고하세요. |

입력한 축소 강도는 `fixed`에만 적용됩니다. `ew`는 축소하지 않습니다. OAS의 축소 목표 때문에 가격이 멈춘 자산에도 양의 분산이 생길 수 있으므로 원자료를 먼저 확인하세요.

`rank`와 `condition_number`를 함께 보세요. 행렬의 크기를 조정한 뒤 순환 야코비 방식으로 최대 64회 순회하며 실제 횟수는 `eigen_sweeps`입니다. 고유값 절댓값의 최댓값에 10⁻¹²을 곱한 값을 허용오차로 씁니다. 고유값 절댓값이 이 허용오차보다 큰 개수가 수치 순위입니다. `psd`는 최소 고유값이 음의 허용오차 이상인지 확인합니다. 양의 정부호 행렬의 [2-노름 조건수](https://numpy.org/doc/stable/reference/generated/numpy.linalg.cond.html)는 최대 고유값을 최소 고유값으로 나눈 값입니다. 수치적으로 특이하면 `None`을 반환합니다. 예를 들어 10⁻¹⁰ I는 행렬식이 매우 작아도 조건수는 1입니다. 축소 효과를 보려면 먼저 `fixed`의 축소 강도를 0으로 두고 비교하세요.

### 배분법과 진단 해석

`allocation_report`에는 `weights`, 구간당 예측 위험 `predicted_risk`, `risk_contributions`, `concentration`과 계산 상태가 포함됩니다. `violations`는 비중 합의 절대 오차, 음수 비중의 크기, 종목 상한 초과량을 구분합니다. `constraint_violation`은 이 세 값의 최댓값입니다. 결과를 쓰기 전 `converged`를 확인하세요. `iterations`는 비중 이동 횟수, 좌표 순회 횟수 또는 HRP 병합 횟수입니다. `residual`은 이차 최적화에서 크기를 조정한 방향미분 격차, 위험 패리티에서는 위험예산 방정식의 오차입니다. 반복 한도에 도달하면 비중 제약을 지켜도 `converged=False`일 수 있습니다. 비교 함수는 이 경우 중단합니다.

- `equal`, `inverse_volatility`, `min_variance`, `risk_parity`는 기존 기준 전략입니다. 위험 패리티는 위험 예산을 균등하게 배정합니다. 단일 보고서의 최소분산·PCA·거래비용 반영·Black–Litterman 방식에서는 `cap`을 1/N 이상 1 이하로 지정할 수 있습니다. 일괄 비교에서는 모든 방식의 상한이 1입니다.
- `cost_aware`는 `optimize_portfolio(cov, expected=None, current=None, risk_aversion=1, cost_bps=0, cap=1, max_iter=10000, tol=1e-10)`을 사용합니다. 공매도 없이 전액 투자하면서 γwᵀΣw/2 − μᵀw + (cost_bps/10000) Σ|w−current|를 최소화합니다. 기대수익률과 공분산의 시간 단위를 맞추세요. 기본값은 기대수익률 0과 전액 현금입니다. 매번 제약을 지키면서 현재 보유 비중, 상한, 0 또는 해당 방향의 최솟값에 도달할 때까지 비중을 옮깁니다. 전액 현금에서 출발해 전액 투자하면 대칭 수수료가 모든 배분에서 같습니다. 이미 보유한 포지션을 입력하면 벌점이 배분을 바꿀 수 있습니다. [거래비용을 반영한 최적화](https://www.cvxportfolio.com/en/stable/costs.html)를 참고하세요.
- `hrp(cov)`는 Dᵢⱼ = √((1−ρᵢⱼ)/2)를 구한 뒤 D의 행 사이 유클리드 거리로 단일 연결 군집화를 수행합니다. 동률이면 자산 번호 나열을 사전순으로 비교하므로 열 순서를 유지하세요. `order`와 `merges`에서 순서와 병합 이력을 볼 수 있습니다. 순서대로 정렬한 자산을 재귀적으로 양분한 뒤 각 묶음에서 역분산 비중으로 구성한 포트폴리오의 분산에 반비례해 자금을 나눕니다. 양쪽 분산이 모두 0이면 절반씩 배분합니다. [López de Prado 연구](https://papers.ssrn.com/sol3/Delivery.cfm?abstractid=2708678)와 [거리 계산식](https://link.springer.com/article/10.1007/s00181-026-02900-x)을 참고하세요.
- `fit_pca(train_returns, components=1)`는 자산별 평균만 뺀 표본 공분산을 사용합니다. `project_pca(model, returns)`는 학습 평균과 주성분 축을 고정해 새 수익률을 투영합니다. 절댓값이 가장 큰 적재량이 양수가 되도록 부호를 정합니다. 고유값이 같으면 여러 기저가 가능합니다. `explained_variance_ratio`와 `residual_variance`를 확인하세요. `pca` 배분은 각 학습 구간에서 지정한 공분산 추정법을 적용하고 상위 고유값·고유벡터를 남긴 뒤 빠진 대각 분산을 복원해 최소분산 비중을 계산합니다. 위험 예측에는 `pca.factor_covariance`를 씁니다. [PCA의 평균 제거와 설명 분산](https://scikit-learn.org/stable/modules/generated/sklearn.decomposition.PCA.html)을 참고하세요.
- `black_litterman(cov, prior, p=None, q=None, omega=None, tau=0.05)`는 N개 자산의 사전 초과수익률 π, K × N 전망 행렬 P, K개 전망 수익률 Q, K × K 양의 준정부호 전망 오차 공분산 Ω, 양수 τ를 받습니다. 모든 값의 기준 기간을 맞추세요. 예제의 전망은 자산 0이 자산 1보다 2bp 더 오른다는 뜻입니다. 사후 평균은 π + τΣPᵀ(PτΣPᵀ + Ω)⁻¹(Q − Pπ)입니다. 전망에 해당하는 연립방정식의 크기를 조정한 뒤 촐레스키 분해로 풀기 때문에 자산 공분산이 특이해도 계산할 수 있습니다. 전망 연립방정식이 특이하면 오차가 0인 중복 전망을 제거하세요. Ω의 기본값은 PτΣPᵀ의 대각행렬입니다. 이때 τ가 약분되어 사후 평균은 τ와 무관하고 `mean_covariance`만 달라집니다. Ω가 크면 전망의 영향이 약해지고 전망을 생략하면 사전 평균을 그대로 반환합니다. `mean_covariance`는 사후 평균 추정의 불확실성이고 `predictive_covariance`는 여기에 Σ를 더한 값입니다. [Black–Litterman 유도 과정](https://quantseminar.de/book/chapter5.html)을 참고하세요. 배분에는 사후 평균과 원래 Σ를 씁니다. `views.prior` 또는 `expected`를 지정하면 동일비중 내재 수익률 γΣ(1/N)을 대체합니다. 외부 전망은 평가 전에 확정하세요.

### 공통 체결 조건과 한도

k번째 학습 구간은 가격 행 k × `test`에서 시작하는 `train`개 수익률을 씁니다. `train_end`에 비중을 결정하고 `start = train_end + lag`에서 첫 거래를 합니다. 위 예제에서는 가격 행 0~80으로 학습하고 81→82부터 100→101까지를 평가합니다. 다음 검증은 101에서 시작합니다. 목표 비중은 `test`구간 동안 고정합니다. [리플레이](research.ko.md)는 동일한 거래 허용 폭을 적용해 매 구간 목표 비중으로 조정하며 포지션을 다음 검증 구간으로 넘깁니다. 청산은 설정에 따라 전체 마지막 시점에 한 번 합니다. 완전한 검증 구간만 집계합니다. 벌점은 결정 시점까지 관찰할 수 있는 가격 변동 반영 후 비중을 사용합니다. 실제 수수료·슬리피지·시장 충격은 공통 `options`에서 정하며 `cost_bps`는 최적화에만 쓰입니다.

`methods[name].stats`에서 실제 회전율·거래비용·낙폭과 순수익률을 보세요. 각 방식의 `folds`에는 목표 비중, 순수익률, 회전율과 예측 위험에서 실현 위험을 뺀 값이 있습니다. `risk_rmse`와 `risk_mae`는 한 구간 단위입니다. 실현 위험은 실제 보유 비중으로 얻은 비용 차감 전 수익률의 표본 표준편차입니다. `mean_concentration`은 검증 구간별 목표 비중의 Σw² 평균입니다. `mean_weight_change`는 연속한 목표 비중 사이의 L1 거리 평균입니다. 비교 결과를 보고 배분법을 고른다면 최종 검증 데이터는 따로 남겨 두세요.

자산 수는 1~20개, 입력 행렬당 원소는 최대 20만 개, 전망은 최대 20개, 서로 다른 배분법은 1~10개입니다. 학습과 검증에는 각각 최소 두 개의 수익률이 필요합니다. 완전한 검증 구간은 1~64개이고 검증 구간 수 × train × N²는 3천만 이하여야 합니다. 벌점 산출을 위한 과거 구간 재실행 상한까지 합쳐 시뮬레이션할 자산별 구간 수는 200만 개 이하입니다. 로컬 학습 자료 `kaist/lect/docs/quant/05_portfolio_construction.md`의 추정 오차와 표본 밖 비교 부분도 참고했습니다.

## 시점별 목표 비중 만들기

각 함수는 입력과 같은 T행을 반환합니다. 준비 구간의 비중은 0입니다. 각 시점에 실제로 보유할 수 있는 종목을 사용하세요. 전체 기간의 성과를 보고 거래할 두 종목을 고르면 미래 정보가 유입됩니다.

- `allocation_path(prices, window=60, step=20, method="risk_parity", shrinkage=0.1, cap=1.0)`는 행 번호 `window, window + step, ...`에서 각각 최근 `window + 1`개 가격을 씁니다. 갱신 사이에는 목표 비중이 유지됩니다. 매 구간 리밸런싱하는 시뮬레이터는 가격 변동으로 달라진 비중을 복원하기 위해 중간에도 거래할 수 있습니다.
- `rotate(prices, window=20, top=1, skip=0, long_short=False)`는 `t-skip-window`부터 `t-skip`까지 가격 상승률로 순위를 매깁니다. 매수 전용이면 상위 종목에 총 1, 롱숏이면 상하위에 각각 0.5씩 배정합니다. 롱숏에는 최소 `2 * top`종목이 필요합니다. 경계에 동점이 있으면 남은 몫을 균등 배분하고 겹친 매수와 매도 비중은 상계합니다. 롱숏에서 전부 동점이면 모두 0입니다. 시간 복잡도는 O(TN log N)입니다.
- `pair_trade(prices, window=20, entry=2.0, exit=0.5)`는 두 자산을 받습니다. log(A)−log(B)를 **직전** window개 관측값의 평균과 표본 표준편차로 표준화합니다. z ≥ entry이면 A를 공매도하고 B를 매수하며 각 비중의 절댓값은 0.5입니다. z ≤ −entry이면 반대 방향입니다. 평균 쪽으로 이동해 청산 경계에 도달하거나 스프레드 표준편차가 1e−12 이하가 되면 청산합니다. 반대 방향 진입은 다음 행부터 가능합니다. 블록의 앞뒤 구간 통계량을 합산해 O(T) 시간에 계산합니다. 이동 z점수만으로 공적분 관계가 성립한다고 볼 수 없습니다. 양쪽 비용과 공매도 가능 여부를 확인하세요.

## 목표 비중에 제약 적용하기

- `limit_weights(weights, gross=1.0, cap=1.0)`는 개별 비중의 절댓값부터 제한하고 총노출 Σ|wᵢ|이 한도를 넘으면 일괄 축소합니다. 개별 상한이 적용되면 헤지 비율이 달라질 수 있습니다.
- `scale_to_risk(weights, cov, target, periods=1, gross=1.0, cap=1.0)`는 한 가지 배율로 전체 비중을 조정해 상대 비율을 보존합니다. `target`은 지정한 구간 수 기준의 목표 변동성을 소수로 입력합니다. 한도 때문에 목표보다 낮은 변동성이 나올 수 있습니다. 추정 위험이 0이면 전액 현금입니다.
- `rebalance(current, target, band=0.0, turnover_limit=2.0)`에는 가격 변동을 반영한 현재 비중을 넣습니다. 최대 절대 차이가 허용 폭 이내면 유지합니다. 초과하면 목표에 도달하거나 Σ|Δwᵢ|이 거래 한도에 이를 때까지 전체 비중을 같은 비율로 조정합니다. 반환값은 거래 후 비중입니다. 시작점이 제약을 위반했다면 결과도 다시 확인하세요. 별도 함수 `replay`의 허용 폭은 절대 거래량의 합을 기준으로 삼습니다.

## 참고 자료

아래 웹 자료의 아이디어를 바탕으로 직접 구현했습니다.

- [Markowitz의 포트폴리오 선택 연구](https://doi.org/10.1111/j.1540-6261.1952.tb01525.x)를 참고해 포트폴리오 분산을 최소화합니다.
- [Ledoit와 Wolf의 공분산 축소 연구](https://ledoit.net/honey.pdf)는 추정 오차를 다룹니다. 여기서는 대각행렬 방향으로 축소하는 강도를 직접 지정합니다.
- [Griveau-Billion, Richard와 Roncalli](https://arxiv.org/abs/1311.4057)는 리스크 패리티를 위한 좌표 하강법을 다룹니다.
- [Jegadeesh와 Titman](https://doi.org/10.1111/j.1540-6261.1993.tb04702.x)의 상대 모멘텀 연구를 바탕으로 관측 기간과 보유 방식을 단순화했습니다.
- [Gatev, Goetzmann과 Rouwenhorst](https://www.nber.org/papers/w7032)는 상대가치 거래를 연구했습니다. 여기서는 사용자가 두 자산을 정하고 이동 구간의 로그 가격 비율을 사용합니다.

## 입력 순서와 예상 거래비용, 꼬리 손실 확인하기

```python
from apthq.allocation import allocation_report, compare_allocations, cvar_check, hrp_sensitivity
from apthq.portfolio import rebalance
from examples.allocation_lab import synthetic_prices

cov = [[1, 0.8, 0.1], [0.8, 1, 0.2], [0.1, 0.2, 1]]
check = hrp_sensitivity(cov)
assert check["midpoint"]["max_l1"] > 0.32
assert check["tree"]["max_l1"] < 1e-12

prices = synthetic_prices()
prior_weights = [0.3, 0.2, 0.3, 0.2]
views = {"p": [[1, -1, 0, 0]], "q": [0.0003]}
penalties = {"buy_cost_bps": 1, "sell_cost_bps": 2, "impact_bps": [1, 2, 3, 4]}
fit = allocation_report(
    prices[:81],
    "bl_cost_aware",
    current=prior_weights,
    risk_aversion=10,
    views=views,
    optimizer_costs=penalties,
)
assert fit["converged"]
partial = rebalance(prior_weights, fit["weights"], turnover_limit=fit["turnover"] / 2)
print(partial)
run = compare_allocations(
    prices,
    80,
    20,
    methods=["equal", "hrp", "hrp_tree", "black_litterman", "bl_cost_aware"],
    views=views,
    optimizer_costs=penalties,
    risk_aversion=10,
    options={
        "lag": 1,
        "buy_fee_bps": 1,
        "sell_fee_bps": 2,
        "impact_bps_at_adv": [1, 2, 3, 4],
        "adv": 1.0,
    },
)
for name, report in run["methods"].items():
    print(name, report["stats"]["turnover"], report["stats"]["total_return"])
tail = cvar_check([-0.30, -0.20, -0.20, -0.10] + [0.01] * 76)
assert tail["tail_mass"] == 4 and abs(tail["minimum"] - 0.2) < 1e-12
```

### 순열 적용 후 원래 자산 순서 복구

`hrp(cov, split="midpoint")`는 기존 방식입니다. 거리에 동점이 없어도 하위 트리의 방향이 바뀌면 중간 지점에서 나뉘는 자산 구성이 달라집니다. `split="tree"`는 실제 두 자식 묶음을 따라 재귀적으로 배분합니다. 일괄 비교에서는 `hrp_tree`를 사용하세요. 병합 거리가 같을 때는 이 방식도 동점 처리 순서의 영향을 받습니다.

예제에서 중간 분할법을 ABC 순서로 적용하면 (0.375, 0.3125, 0.3125)입니다. CAB 순서로 계산한 후 ABC로 복원하면 (0.2632, 0.2632, 0.4737)입니다. [회귀 테스트](../tests/test_policies.py)에서 다음 결과를 확인합니다.

| 배분 방식 | 원래 비중에서 최대 L1 변화 | 예측 위험 범위 | 동일비중 기준 회전율 범위 |
|---|---:|---:|---:|
| 중간 분할 | 0.3224 | 0.7406~0.7655 | 0.0430~0.2807 |
| 실제 자식 묶음 | 0 | 0.7406 | 0.2807 |
| 동일비중 | 0 | 0.7601 | 0 |

`hrp_sensitivity(cov, current=None, permutations=None)`는 행과 열에 같은 순열을 적용해 배분한 뒤 원래 자산 순서로 되돌려 L1 변화를 측정합니다. 위험은 원래 공분산으로 계산한 √(wᵀΣw), 회전율은 Σ|w−current|입니다. 기본 현재 비중은 동일비중입니다. 6종목까지 모든 순열을 검사하고 더 크면 순환 이동과 역순을 검사합니다. 0부터 시작하는 자산 번호로 최대 720개 순열을 직접 지정할 수 있습니다. 원래 순서는 항상 포함합니다. 중복을 제외한 순열 수 × N³는 100만 이하여야 합니다.

### 전망과 거래 마찰 함께 반영하기

`bl_cost_aware`는 Black–Litterman 사후 평균을 비용 최적화의 μ로 사용합니다. `current`는 거래 직전 시가로 평가한 비중입니다. 체결이 지연되면 비중 결정 시점까지 관찰한 보유분만 최적화에 씁니다. 실제 체결에는 체결 시점까지의 가격 변동을 반영합니다. 전망을 생략하면 사전 평균이 유지되고 벌점이 0이면 일반 사후 평균 배분과 같아집니다. 벌점이 충분히 크면 제약을 충족하는 기존 비중을 유지할 수 있습니다.

`compare_allocations`의 `equivalent`는 모든 구간에서 비중이 1e-6 이내로 같은 방식의 묶음입니다. 기본 인자에서는 전망이 없는 `black_litterman`이 `equal`과, 기대수익률과 벌점이 없는 `cost_aware`가 `min_variance`와 같으므로 `[["equal", "black_litterman"], ["min_variance", "cost_aware"]]`가 나옵니다. 같은 묶음은 한 결과로 세고, 구분하려면 `views`나 `cost_bps`를 주세요.

d = w − current일 때 γwᵀΣw/2 − μᵀw + Σ[bᵢ max(dᵢ,0) + sᵢ max(−dᵢ,0) + kᵢ |dᵢ|^1.5]를 최소화합니다. `buy_cost_bps`, `sell_cost_bps`, `impact_bps`는 `optimize_portfolio`에 직접 전달하거나 보고서와 비교 함수의 `optimizer_costs`에 넣습니다. 음수가 아닌 단일 값 또는 종목별 벡터를 받아 10,000으로 나눕니다. 매수·매도 비용이 생략되면 해당 방향에 `cost_bps`를 쓰고 충격 비용의 기본값은 0입니다. 좌우 미분을 구분하며 비선형 비용에는 단조 방향미분의 근을 이분법으로 구합니다. [두 종목 격자 검사](../tests/test_policies.py)에서 목적함수를 독립적으로 계산합니다.

충격 계수는 포트폴리오 비중 한 단위 기준입니다. [리플레이의 제곱근 충격](costs.ko.md)과 특정 자산가치에서 일치시키려면 자산가치와 ADV의 단위를 맞춘 뒤 k의 bp 값으로 impact_bps_at_adv × √(자산가치 / ADV)를 넣습니다. 자산가치가 달라지면 고정 계수는 근삿값입니다. 최적화의 `estimated_cost`는 `linear_cost`와 `impact_cost`로 나뉩니다. 실제 리플레이 비용은 `options`에 따라 한 번만 차감합니다. 예제의 부분 조정은 회전율을 제한해 목표까지 절반만 이동합니다. 모든 주문이 같은 비율로 체결된다고 가정하는 간이 규칙이므로 실제 대기열의 체결을 예측하지는 않습니다.

### 꼬리 관측 수 확인하기

`cvar_check(changes, confidence=0.95, eta=None)`는 구간 수익률의 음수를 손실로 두고 η + Σ max(손실 − η, 0) / (T(1−α))를 최소화합니다. 표본 α 분위수가 이 [Rockafellar–Uryasev 목적함수](https://sites.math.washington.edu/~rtr/papers/rtr179-CVaR1.pdf)의 최솟값을 줍니다. 경계 관측의 부분 가중치까지 반영해 `tail_risk`와 대조합니다. η를 직접 주면 해당 후보의 목적함수 값도 계산합니다. 표본 밖 비교에는 순수익률에 대한 `cvar_validation`이 포함됩니다. 80개 관측에서 95% 신뢰수준의 꼬리 표본은 4개에 불과합니다. `short_tail`은 꼬리 가중치 합이 10 미만일 때 주의를 표시하는 예시 기준입니다. 주어진 수익률 경로에서의 검산만으로 새 데이터의 꼬리 추정 정확도를 보장할 수 없습니다.
