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

공분산행렬은 대칭 양의 준정부호여야 합니다. 최적화에 쓰는 자산은 각각 표본 분산이 양수여야 합니다. 가격이 고정된 열을 발견하면 데이터 갱신이 멈췄는지 확인하고 제외하거나 현금으로 분리하세요. 특이행렬에서는 수렴하지 않을 수 있으니 훈련 구간에서 축소 강도를 높여 보세요. 최소분산은 비중 이동 10,000번, 위험 예산은 전체 좌표 순회 2,000번 이내에 수렴하지 않으면 `ValueError`를 발생시킵니다. 자산 수가 적은 경우에 적합합니다. 공분산 추정은 O(TN²), 공분산 검사는 O(N³), 위험 예산 계산의 한 번 순회는 O(N²)입니다.

## 시점별 목표 비중 만들기

각 함수는 입력과 같은 T행을 반환합니다. 준비 구간의 비중은 0입니다. 각 시점에 실제로 보유할 수 있는 종목을 사용하세요. 전체 기간의 성과를 보고 거래할 두 종목을 고르면 미래 정보가 유입됩니다.

- `allocation_path(prices, window=60, step=20, method="risk_parity", shrinkage=0.1, cap=1.0)`는 행 번호 `window, window + step, ...`에서 각각 최근 `window + 1`개 가격을 씁니다. 갱신 사이에는 목표 비중이 유지됩니다. 매 구간 리밸런싱하는 시뮬레이터는 가격 변동으로 달라진 비중을 복원하기 위해 중간에도 거래할 수 있습니다.
- `rotate(prices, window=20, top=1, skip=0, long_short=False)`는 `t-skip-window`부터 `t-skip`까지 가격 상승률로 순위를 매깁니다. 매수 전용이면 상위 종목에 총 1, 롱숏이면 상하위에 각각 0.5씩 배정합니다. 롱숏에는 최소 `2 * top`종목이 필요합니다. 경계에 동점이 있으면 남은 몫을 균등 배분하고 겹친 매수와 매도 비중은 상계합니다. 롱숏에서 전부 동점이면 모두 0입니다. 시간 복잡도는 O(TN log N)입니다.
- `pair_trade(prices, window=20, entry=2.0, exit=0.5)`는 두 자산을 받습니다. log(A)−log(B)를 **직전** window개 관측값의 평균과 표본 표준편차로 표준화합니다. z ≥ entry이면 A를 공매도하고 B를 매수하며 각 비중의 절댓값은 0.5입니다. z ≤ −entry이면 반대 방향입니다. 평균 쪽으로 이동해 청산 경계에 도달하거나 스프레드 표준편차가 1e−12 이하가 되면 청산합니다. 반대 방향 진입은 다음 행부터 가능합니다. 블록의 앞뒤 구간 통계량을 합산해 O(T) 시간에 계산합니다. 이동 z점수만으로 공적분 관계가 성립한다고 볼 수 없습니다. 양쪽 비용과 공매도 가능 여부를 확인하세요.

## 목표 비중에 제약 적용하기

- `limit_weights(weights, gross=1.0, cap=1.0)`는 개별 비중의 절댓값부터 제한하고 총노출 Σ|wᵢ|이 한도를 넘으면 일괄 축소합니다. 개별 상한이 적용되면 헤지 비율이 달라질 수 있습니다.
- `scale_to_risk(weights, cov, target, periods=1, gross=1.0, cap=1.0)`는 한 가지 배율로 전체 비중을 조정해 상대 비율을 보존합니다. `target`은 지정한 구간 수 기준의 목표 변동성을 소수로 입력합니다. 한도 때문에 목표보다 낮은 변동성이 나올 수 있습니다. 추정 위험이 0이면 전액 현금입니다.
- `rebalance(current, target, band=0.0, turnover_limit=2.0)`에는 가격 변동을 반영한 현재 비중을 넣습니다. 최대 절대 차이가 허용 폭 이내면 유지합니다. 초과하면 목표에 도달하거나 Σ|Δwᵢ|이 거래 한도에 이를 때까지 전체 비중을 같은 비율로 조정합니다. 반환값은 거래 후 비중입니다. 시작점이 제약을 위반했다면 결과도 다시 확인하세요. 별도 함수 `replay`의 허용 폭은 절대 거래량의 합을 기준으로 삼습니다.

## 사전 준비 중 참고한 자료

대회 전에 웹에서 열람한 자료의 아이디어를 독립적으로 구현했습니다.

- [Markowitz의 포트폴리오 선택 연구](https://doi.org/10.1111/j.1540-6261.1952.tb01525.x)를 참고해 포트폴리오 분산을 최소화합니다.
- [Ledoit와 Wolf의 공분산 축소 연구](https://ledoit.net/honey.pdf)는 추정 오차를 다룹니다. 여기서는 대각행렬 방향으로 축소하는 강도를 직접 지정합니다.
- [Griveau-Billion, Richard와 Roncalli](https://arxiv.org/abs/1311.4057)는 리스크 패리티를 위한 좌표 하강법을 다룹니다.
- [Jegadeesh와 Titman](https://doi.org/10.1111/j.1540-6261.1993.tb04702.x)의 상대 모멘텀 연구를 바탕으로 관측 기간과 보유 방식을 단순화했습니다.
- [Gatev, Goetzmann과 Rouwenhorst](https://www.nber.org/papers/w7032)는 상대가치 거래를 연구했습니다. 여기서는 사용자가 두 자산을 정하고 이동 구간의 로그 가격 비율을 사용합니다.
