# 옵션과 금리

[English](derivatives.en.md) · [소스](../apthq/derivatives.py) · [테스트](../tests/test_derivatives.py) · [기초 가격 계산](calculators.ko.md)

기간은 연 단위, 연간 비율은 소수로 넣습니다. 금액은 같은 통화의 한 단위 기준입니다. 모든 실험은 로컬 입력과 가상 시나리오를 사용합니다. 시장 데이터로 보정한 매개변수를 제공하지 않습니다.

```python
from apthq.derivatives import (
    bond_metrics,
    delta_hedge,
    monte_carlo,
    put_call_parity,
    vasicek_discount,
)

mc = monte_carlo(100, 100, 1, 0.05, 0.2, pairs=10000, seed=42)
print(mc["price"], mc["standard_error"], mc["analytic"])
assert put_call_parity(8, 8, 100, 100, 1, 0)["residual"] == 0
hedge = delta_hedge([100, 103, 98, 105], 100, 0.25, 0.03, 0.2, fee_bps=2)
print(hedge["pnl"], hedge["fees"])
b = bond_metrics(100, 0.04, 5, 0.05)
assert round(b["price"], 4) == 95.6240
print(vasicek_discount(0.03, 5, 0.3, 0.05, 0.01)["discount"])
```

## 유럽형 옵션

- `monte_carlo(spot, strike, years, rate, vol, kind="call", dividend=0, pairs=10000, seed=42)`는 독립 표준정규 난수 Z마다 만기 가격 S exp((r−q−σ²/2)T ± σ√T Z) 두 개를 만듭니다. 할인한 만기 지급액 두 개의 평균을 독립 관측치 하나로 봅니다. 표준오차는 쌍 평균들의 표본표준편차를 √pairs로 나눈 값입니다. 쌍은 2~250,000개까지 가능합니다. 근사 95% 구간은 평균에서 표준오차의 1.96배를 더하고 뺀 값이며 관측 분산이 0이면 null입니다. 극단적인 외가격에서는 양의 지급액을 관측한 횟수 positive_payoffs도 확인하세요. 구간이 좁아도 모형 가정이 틀릴 수 있습니다. 예제는 해석 가격 10.4506에 대해 약 10.4561과 표준오차 0.0732를 얻습니다.
- `put_call_parity(call, put, spot, strike, years, rate, dividend=0)`는 만기·행사가·기초자산이 같은 옵션을 비교합니다. 잔차는 콜 − 풋 − [S exp(−qT) − K exp(−rT)]입니다. 양수면 풋으로부터 산출한 균형 가격보다 콜이 비쌉니다. 해석 전에 시각·호가 차이·행사 조건·거래 단위를 확인하세요.
- `delta_hedge(prices, strike, years, rate, vol, kind="call", fee_bps=0, step=1)`는 옵션 하나를 모형 가격에 매도하고 부호 있는 델타만큼 기초자산을 소수 수량으로 보유합니다. 시작부터 만기까지 같은 간격의 가격을 넣습니다. step 구간마다 현금과 차입금에 동일한 연속복리 금리를 적용한 뒤 델타를 다시 구해 관측 가격에 거래합니다. 만기에 기초자산을 청산하고 옵션을 현금 결제합니다. 수수료는 진입·청산을 포함한 기초자산 거래대금에 적용합니다. 이자에는 수수료를 조달한 효과도 반영합니다. 같은 경로에서 step을 바꿔 pnl·turnover·fees를 비교하세요. 무배당, 무제한 자금 조달, 대차 가산비용 없음, 즉시 체결을 가정합니다. 마지막 구간이 step보다 짧아도 반영합니다.

## 채권과 금리

`bond_metrics(face, coupon, years, ytm, frequency=2)`는 이표 지급 직후의 고정 이표채를 평가합니다. 이표율과 만기수익률은 명목 연율입니다. 연 지급 횟수 m과 지급 순번 i에 대해 face × coupon/m의 이표와 만기 원금을 (1+ytm/m)⁻ⁱ로 할인합니다. 전체 지급 횟수는 1~10,000의 정수이며 ytm > −m이어야 합니다. 매콜리 듀레이션은 지급 시점의 현재가치 가중평균 연수입니다. 이를 1+ytm/m으로 나누면 수정 듀레이션 D입니다. 볼록성 C는 i(i+1)/(m+ytm)²의 현재가치 가중평균입니다. 작은 수익률 변화 h에 대해 ΔP/P ≈ −Dh + Ch²/2입니다. DV01은 price × D × 0.0001로 계산한 1bp 변화의 1차 근사 금액입니다. 불규칙 지급일·경과이자·부도·내재 옵션은 제외합니다.

`vasicek_discount(rate, years, kappa, theta, sigma)`는 위험중립 단기금리 모형 dr = κ(θ−r)dt + σdW를 사용합니다. B(t) = (1−exp(−κt))/κ라 두면 단기금리 적분의 평균은 θT+(rate−θ)B(T), 분산은 σ²∫₀ᵀB(t)²dt입니다. 원금 1의 할인인자는 exp(−평균+분산/2)입니다. 적분을 해석적으로 구하고 κT가 0에 가까우면 급수를 사용합니다. 격자 시뮬레이션에서 양 끝점을 모두 한 구간씩 세는 오류를 피할 수 있습니다. 음의 금리도 가능하며 zero_rate는 연속복리 기준입니다.

### 개념 출처

로컬 Udemy 자막과 학습 노트를 참고했습니다. *Financial Derivatives: A Quantitative Finance View* (1913642, 110·126강)에서 패리티와 델타 재조정을, *Quantitative Finance & Algorithmic Trading in Python* (1350350, 92~94·109~113강)에서 몬테카를로 가격과 바시체크 할인을, *Fixed Income Analytics: Pricing and Risk Management* (3613634, 58·62·71강)에서 금리 민감도를 참고했습니다. 대칭 난수의 쌍별 표준오차와 금리 적분은 별도로 구현했습니다. [바시체크 가격 공식](https://formal-applied-math.github.io/formal-mathfin/m/MathFin.Models.Rates.VasicekBondPrice.html)으로 교차 확인했습니다.

## 행사 권리와 평균 가격

[구현](../apthq/options.py) · [수치 검증](../tests/test_options.py)

관측 결과와 미래 예측을 다루는 실제 확률측도 **P**와 가격 계산에 쓰는 위험중립 측도 **Q**를 구분합니다. 여기서 Q 아래 주가의 드리프트는 연속복리 금리 r에서 연속 배당수익률 q를 뺀 값이며, 만기 지급액은 금리 r로 할인합니다. 과거 드리프트 추정은 예측에 해당합니다. 가격 계산에 쓰는 확률만으로 실제 수익률을 예측할 수 없습니다.

```python
from apthq.options import crr_price, asian_option

params = (100, 100, 1, 0.05, 0.2)
errors = [crr_price(*params, steps=n)["european_error"] for n in (50, 100, 200, 400)]
assert abs(errors[-1]) < 0.006
put = crr_price(*params, kind="put", american=True)
assert put["early_exercise_premium"] > 0.5
assert crr_price(*params, american=True)["first_exercise_step"] is None
asian = asian_option(*params, fixings=12, pairs=4096, pilot=512, seed=42)
assert asian["standard_error"] < asian["raw_standard_error"]
```

### 유럽형과 미국형 비교

`crr_price(spot, strike, years, rate, vol, kind="call", dividend=0, steps=200, american=False)`는 재결합하는 [Cox–Ross–Rubinstein 이항트리](https://bpb-us-w2.wpmucdn.com/u.osu.edu/dist/7/36891/files/2017/07/CRR79-1yy8av8.pdf)를 씁니다. Δt = T/steps일 때 u = exp(σ√Δt), d = 1/u, p = [exp((r−q)Δt)−d]/(u−d)입니다. p가 (0,1)을 벗어나면 시간 격자를 더 잘게 나누세요. 1~1,024단계를 지원하며 시간은 단계 수의 제곱, 메모리는 단계 수에 비례합니다.

다음 두 노드 가격의 확률 가중 평균에 exp(−rΔt)를 곱해 할인합니다. 미국형은 시작 시점을 포함해 이 계속 가치와 즉시 행사에 따른 내재가치 중 큰 값을 씁니다. 예제의 200단계 미국형 풋은 약 6.0864이고 같은 격자의 유럽형은 5.5635입니다. 양의 금리에 배당이 없는 콜은 여기서 조기행사 프리미엄이 없습니다. `first_exercise_step`은 수치상 동점을 제외하고 한 노드라도 즉시 행사가 유리한 첫 단계입니다. `early_exercise_nodes`는 이전에 행사한 경로 아래의 노드까지 포함한 해당 노드 수입니다. 두 값 모두 행사 확률로 해석할 수 없습니다. 여러 격자 크기에서 블랙–숄즈 가격과의 차이 `european_error`를 확인하세요. 홀수와 짝수 격자가 서로 다른 방향에서 수렴할 수 있습니다. 미국형도 단계 수를 늘려 가격이 안정되는지 확인하세요.

### 기하평균을 제어변수로 쓰는 산술평균 아시안 옵션

`asian_option(spot, strike, years, rate, vol, kind="call", dividend=0, fixings=12, pairs=4096, pilot=512, seed=42)`는 T/n부터 T까지 균등한 시각 n개에서 관측합니다. [산술평균 아시안 옵션](https://www.mathworks.com/help/fininst/pricing-asian-options.html)은 산술평균과 고정 행사가의 차이에 콜·풋 부호를 곱한 뒤 양의 부분만 지급합니다. 한 쌍의 경로에 부호가 반대인 충격을 적용합니다. 만기 한 번만 관측하면 일반 유럽형 옵션과 같습니다.

기하평균 G의 로그는 평균 log(S) + (r−q−σ²/2)T(n+1)/(2n), 분산 σ²T(n+1)(2n+1)/(6n²)인 정규분포입니다. 이로부터 기하평균 옵션의 정확한 할인 가격 g를 구합니다. [제어변수 기법](https://ai.stanford.edu/~bangpeng/download/book/Monte_Carlo_Methods_in_Financial_Engineering__--_by_Paul_Glasserman.pdf#page=203)을 적용해 **별도의 예비 난수열**에서 β = Cov(X,Y)/Var(Y)를 추정합니다. X와 Y는 산술·기하평균 옵션의 할인 지급액을 경로 한 쌍 안에서 평균한 값입니다. β를 고정하고 새 경로 쌍에서 X − β(Y−g)를 평균합니다. 예비 표본의 분산이 0이면 β = 0을 씁니다. `pilot`을 바꿔도 평가 경로는 그대로입니다.

예제에서 보정 가격은 약 6.15354, 표준오차는 0.00262이며 보정 전 표준오차는 0.06379입니다. 예비 표본이 주어졌을 때 독립된 평가용 경로 쌍의 평균값들에서 표본표준편차를 구하고 √pairs로 나눕니다. 선택적 `ci95`는 정규근사 구간입니다. 표본분산이 0이거나 `positive_pairs`가 작으면 희귀한 결과를 놓쳤을 수 있습니다. 관측 시점은 1~512개, 난수열별 경로 쌍은 최소 2개, (pilot + pairs) × fixings는 100만 이하입니다.

향후 조기행사 모의 실험으로 확장할 때 최소제곱 몬테카를로로 계속 가치를 추정할 수 있습니다. 한 경로 집합에서 만기부터 거꾸로 회귀식을 학습하고 행사 규칙을 고정한 다음 별도 경로에서 할인 현금흐름을 평가하세요. 같은 경로의 미래 현금흐름을 해당 경로의 행사 결정 학습에 사용하면 [미래 정보 편향](https://arxiv.org/abs/1810.02071)이 생깁니다. 현재 아시안 옵션은 만기에만 행사합니다.

제공된 독서 목록 중 B8 《파이썬을 활용한 금융 분석》 2판 11장·12.2.3절·12.3절·19.3절을 관련 학습 범위로 권합니다. 로컬 Quant 16장에서도 옵션 가격 경계, 변동성과 헤지를 다룹니다.

## 단일 만기 유럽형 옵션 체인 검사

[`option_chain_checks(spot, years, rate, quotes, dividend=0, tolerance=1e-8, multiplier=1)`](../apthq/options.py)는 Python에서 1~4,096행을 받습니다. 관측 시각, 통화, 기초자산, 결제 조건, 계약 승수와 만기를 통일합니다. 단위당 콜 가격, 선택적으로 단위당 풋 가격을 넣고 양의 행사가를 엄격한 오름차순으로 정렬해 전달하세요. 원본 호가는 별도로 보존합니다. 함수는 가격을 정렬·삭제·수정하지 않고 위반 내역을 반환합니다.

```python
from apthq.options import option_chain_checks

quotes = [
    {"strike": 90, "call": 18, "put": 8},
    {"strike": 95, "call": 13, "put": 8},
    {"strike": 105, "call": 7, "put": 12},
]
d = option_chain_checks(100, 1, 0, quotes)
assert d["valid"] and d["slopes"] == [-1, -0.6]
assert d["parity_residuals"] == [0, 0, 0]
bad = [dict(quotes[0], call=15), *quotes[1:]]
errors = option_chain_checks(100, 1, 0, bad, multiplier=100)
assert errors["parity_residuals"][0] == -300
assert "convexity" in [v["type"] for v in errors["violations"]]
```

B = exp(−rT), 선불 기초자산 가격 F = S exp(−qT)로 둡니다. 행사가 K에서 max(0, F − KB) ≤ 콜 ≤ F, max(0, KB − F) ≤ 풋 ≤ KB를 검사합니다. 짝을 이루는 풋이 있으면 부호 있는 현금 패리티 잔차는 승수 × (콜 − 풋 − F + KB)입니다. 풋이 없는 행의 값은 `None`입니다. 허용오차는 승수를 곱하기 전의 단위당 금액입니다.

행사가가 커질 때 이웃한 콜 기울기 ΔC/ΔK는 [−B, 0] 사이이며 감소하지 않아야 합니다. 중앙 콜 가격과 양 끝 가격의 선형 보간값을 비교해 볼록성 오차를 가격 단위로 측정합니다. 정상 예제의 행사가 간격은 5와 10입니다. 간격을 무시한 이차 차분은 −1이지만 기울기는 증가합니다. 첫 콜 가격을 15로 낮추면 두 기울기가 −0.4와 −0.6이 되어 볼록성을 위반합니다. 위반별로 유형, 0부터 세는 행 번호, 행사가와 초과분을 가격·현금 단위로 표시합니다. 두 행 비교는 오른쪽 행, 세 행 비교는 중앙 행을 가리킵니다.

이 검사는 선택한 가격 열의 국소적인 불일치를 찾습니다. 중간가격을 썼다면 **매수·매도 호가 범위 안에서** 일관된 가격 조합이 존재하는지 따로 검사하세요. 실제 체결 가능성은 매수 시 매도 호가, 매도 시 매수 호가를 쓰고 잔량·수수료·자금 조달·결제 조건까지 반영해야 합니다. 중간가격 위반만으로 실행 가능한 차익거래를 입증할 수 없습니다. [Gerhold와 Gülüm의 호가 범위 일관성 연구](https://arxiv.org/abs/1608.05585)와 [불균일 행사가 테스트](../tests/test_chain.py)를 참고하세요.
