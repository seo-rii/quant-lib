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

대회 준비 단계에서 로컬 Udemy 자막과 학습 노트를 참고했습니다. *Financial Derivatives: A Quantitative Finance View* (1913642, 110·126강)에서 패리티와 델타 재조정을, *Quantitative Finance & Algorithmic Trading in Python* (1350350, 92~94·109~113강)에서 몬테카를로 가격과 바시체크 할인을, *Fixed Income Analytics: Pricing and Risk Management* (3613634, 58·62·71강)에서 금리 민감도를 참고했습니다. 대칭 난수의 쌍별 표준오차와 금리 적분은 별도로 구현했습니다. [바시체크 가격 공식](https://formal-applied-math.github.io/formal-mathfin/m/MathFin.Models.Rates.VasicekBondPrice.html)으로 교차 확인했습니다.
