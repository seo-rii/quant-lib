# 자기회귀, ARIMA와 평균회귀

[English](autoreg.en.md) · [구현](../apthq/autoreg.py) · [테스트](../tests/test_autoreg.py)

일정한 간격으로 관측한 유한한 값 최대 50,000개를 시간순 리스트나 튜플로 넣습니다. 스프레드와 수익률은 음수도 가능합니다. 학습 구간까지만 잘라 적합하세요. 아래 예제는 점화식을 손으로 검산할 수 있게 무작위성이 없는 데이터를 사용합니다.

```python
import math
from apthq.autoreg import difference, ar_fit, arima_forecast, ou_fit, ou_path

x = [0, 1, 4, 9, 16]
assert difference(x, d=2) == [2, 2, 2]
assert arima_forecast(x, p=0, d=2, steps=2)["forecast"] == [25, 36]

spread = ou_path(18, 10, math.log(2) / 2, 0, steps=5, dt=2)
assert abs(ar_fit(spread)["ar"][0] - 0.5) < 1e-9
assert abs(ou_fit(spread, dt=2)["half_life"] - 2) < 1e-9
```

## 조건부 예측

`difference(values, d=1)`는 1차 차분을 d번 적용해 관측값 수가 d개 줄어듭니다. d는 0·1·2 중 하나입니다. 0이면 복사본을 돌려줍니다. `ar_fit(values, p=1)`은 상수항과 직전 p개 관측값으로 현재 값을 회귀합니다. p=0이면 평균만 추정합니다. `ar` 계수는 1시차부터 시작하고 `residuals`의 첫 값은 시점 p의 잔차입니다. `nobs`는 회귀에 사용한 행 수이고 `innovation_sd`는 잔차제곱합을 잔차 자유도로 나눈 뒤 제곱근을 취한 값입니다.

`arima_forecast(values, p=1, d=0, q=0, steps=1)`는 차분 계열 z에 적합합니다. 조건부 예측식은 상수항 + Σ φᵢ z[t−i] + Σ θⱼ e[t−j]이며 e는 예측 오차입니다. 상수항은 차분 계열 기준입니다. 각 계수는 `ar`와 `ma`에 담깁니다. 예측 직전까지는 최종 회귀 잔차를 쓰고 미래 오차는 0으로 둡니다. 마지막 관측값들을 기준으로 차분을 역순으로 풀어 원래 단위로 복원합니다. `forecast`의 첫 값은 입력 직후 한 시점의 예측입니다.

- q=0이면 조건부 최소제곱법을 사용합니다. q>0이면 먼저 차수 max(5,p+q+2)의 AR로 오차를 추정합니다. 2차 회귀에는 이 오차의 시차와 AR 시차를 함께 넣습니다. Hannan–Rissanen 방식의 2단계 근사로 편향 보정·우도 최적화·계절성·정상성 및 가역성 제약은 생략합니다. 잔차 자기상관과 검증 구간 오차를 확인하세요. 차수가 높거나 불안정하면 장기 예측이 크게 빗나갈 수 있습니다.
- p와 q는 음이 아닌 정수이고 p+q ≤ 12, steps는 1~512입니다. 시차 항이 k개인 각 회귀에는 유효 행이 k+1개보다 많아야 합니다. MA 항을 쓰면 최종 행 수는 입력 길이 − d − 예비 AR 차수 − q입니다. 계산량을 제한하기 위해 각 회귀에서 행 수 × k² ≤ 5,000,000이어야 합니다. 메모리는 행 수 × (k+1)에 비례합니다.
- 열별로 평균을 빼고 크기를 조절한 뒤 수정 그람–슈미트 방식으로 두 번 직교화합니다. 상수 열이나 거의 선형 종속인 열은 `ValueError`로 거부합니다. 차수를 낮추거나 차분으로 모든 변동이 사라졌는지 확인하세요. 적합이 안정적이어도 예측력은 따로 검증해야 합니다. 같은 미래 구간에서 마지막 값 유지 및 평균 변화량 적용 기준선과 비교하세요.

## 오른슈타인–울렌베크 과정으로 변환하기

`ou_fit(values, dt=1)`은 절편 c와 계수 φ를 가진 AR(1)에서 출발합니다. 정상 OU 과정에 대응하려면 0 < φ < 1이어야 합니다. 양 끝에서 1e−12 이내인 추정치는 거부합니다. 장기 평균은 c/(1−φ), 회귀 속도 κ는 −log(φ)/dt, 반감기는 log(2)/κ입니다. 정상분포 표준편차는 innovation_sd/√(1−φ²), 확산계수 σ는 stationary_sd × √(2κ)입니다. dt를 바꾸면 κ·σ·반감기의 시간 단위도 바뀝니다. 추정 반감기가 길면 φ의 작은 오차에도 크게 달라질 수 있습니다.

`ou_path(start, mean, kappa, sigma, steps=100, dt=1, seed=42)`는 시작값과 이후 0~50,000개 모의 관측값을 반환합니다. 매 시점 정확한 가우스 전이분포의 조건부 평균은 μ + (x−μ)exp(−κdt), 분산은 σ²(1−exp(−2κdt))/(2κ)입니다. κ와 dt는 양수, 확산계수는 0 이상이고 전용 난수 생성기에 정수 시드를 사용합니다. 확산계수가 0이면 결정론적인 감쇠를 재현합니다. 스프레드 모형에 쓸 때는 각 학습 구간에서 모수를 다시 적합하세요.

## 참고 자료

로컬 Udemy *Algorithmic Trading & Time Series Analysis in Python and R* 강좌 1422920의 15~18절·24절 노트와 `kaist/lect/docs/quant/02_statistics_and_timeseries.md`의 AR(1)·OU 부분을 참고했습니다. 오차를 먼저 추정하는 방식은 [Hannan과 Rissanen의 1982년 연구](https://doi.org/10.1093/biomet/69.1.81)를 참고해 표준 라이브러리로 직접 구현했습니다.

## 표본 외 예측과 불확실성 진단

```python
from apthq.autoreg import arima_forecast, arima_test, ou_path, ou_sensitivity

x = ou_path(10, 10, 0.1, 0.05, steps=200)
model = arima_forecast(x[:140], steps=3, lags=8, confidence=0.95)
study = arima_test(x, train=140, horizon=3, lags=8)
assert study["test"] == 59
assert study["scores"]["arima"]["first_forecast"] == model["forecast"][2]
print(study["scores"], study["diagnostics"])
print(ou_sensitivity(x[:140], [40, 80, 140]))
```

1. `arima_forecast`는 입력과 같은 단위로 정규분포 양측 예측구간 `lower`와 `upper`를 반환합니다. h시점 뒤 분산은 추정한 오차 분산에 0에서 h−1까지 충격반응 제곱합을 곱합니다. AR·MA 계수로 충격반응을 계산하고 d번 누적해 원래 수준으로 복원합니다. confidence는 기본 0.95이고 0.5 초과 1 미만입니다. 추정한 모수를 고정하고 오차가 서로 무상관이며 분산이 일정한 정규분포라고 가정합니다.
2. `arima_test`는 처음 `train`개 수준값으로 한 번 적합합니다. 매 시점 h개 뒤를 예측하고 관측값을 하나씩 공개하며 시차 값과 **한 시점 뒤** 예측 오차를 갱신합니다. N개 관측값에서 모든 방법을 같은 목표 날짜 N − train − h + 1개로 평가합니다. 학습 관측값이 3개 이상이고 시차 회귀에도 충분해야 합니다. h는 1~512이고 예측 횟수 × h × (1+p+q)는 300만 이하입니다.
3. 기준선은 마지막 값 유지(`naive`), 지금까지의 평균 변화량을 h배만큼 연장(`drift`), 관측 수준값 평균(`mean`)입니다. 점예측은 매번 당시까지의 자료를 쓰고 예측구간 폭은 학습 시점 추정치로 고정합니다. 학습 관측값이 n개일 때 기준선별 반폭은 정규분포 임계값에 각각 변화량의 제곱평균제곱근 × √h, 변화량 표본 표준편차 × √(h × (1 + h/(n−1))), 수준값 표본 표준편차 × √(1 + 1/n)을 곱합니다. 기준선마다 가정이 다릅니다. MAE·RMSE·반폭·실제 포함률 `coverage`를 함께 비교하세요. 예측 구간은 겹칠 수 있습니다.
4. 두 함수 모두 `diagnostics`를 반환합니다. 단독 검사는 `arima_diagnostics(ar, ma, residuals, lags=10)`로 합니다. 차분 후 계열의 1 − ΣφᵢLⁱ와 1 + ΣθᵢLⁱ에 Schur 역방향 재귀를 적용합니다. 모든 반사계수 절댓값이 1 미만이어야 통과합니다. 배열은 높은 차수부터 최초 실패까지 기록합니다. 안정성 또는 가역성이 깨지면 표시하고 자동 재적합하지 않습니다. 장기 예측 전에 경계값 근처의 계수를 확인하세요. [ARIMA 모형 조건](https://otexts.com/fpp3/arima.html)을 참고하세요.
5. `residual_acf`는 학습 잔차 n개에 대해 1부터 m = min(lags, n−1)까지의 자기상관입니다. lags는 1~60입니다. [Ljung–Box 통계량](https://www.statsmodels.org/stable/generated/statsmodels.stats.diagnostic.acorr_ljungbox.html)은 n(n+2) Σ rₖ²/(n−k)이며 근사 카이제곱 분포의 자유도는 m−p−q입니다. 자유도가 양수가 아니거나 자기상관이 정의되지 않으면 p값은 null입니다. p값이 커도 독립성을 단정할 수 없습니다. [예측 기준선과 구간 진단](https://otexts.com/fpp3/toolbox.html)도 참고하세요.

## OU 민감도

`ou_sensitivity(values, windows, dt=1, confidence=0.95)`에 해당 시점까지의 자료를 넣습니다. 끝점이 같은 최근 관측 창 1~24개를 지정하고 창마다 최소 4개 값을 사용합니다. 각 창의 φ, 반감기, 경고 표시를 비교하세요. Wald 구간에서 기울기 표준오차는 회귀 오차 표준편차를 직전 관측값의 평균 중심화 제곱합의 제곱근으로 나눕니다. OU 정의역 안의 구간 끝점만 시간 단위로 바꿉니다. 정의역을 벗어난 끝점은 null이고 직전 값이 모두 같으면 별도 상태로 표시합니다.

`near_unit`은 추정치가 1에서 0.02 이내이거나 구간이 1을 포함할 때 켜집니다. dt = 1에서 φ가 0.98에서 0.99로 변하면 반감기는 약 34에서 69구간으로 늘어납니다. 이 구간은 민감도 확인용입니다. 단위근 근처에서는 정규근사가 크게 빗나갈 수 있습니다. 관측 시각이 불규칙하면 경과 시간을 반영하는 전이 모형을 쓰거나 타당한 등간격 격자로 맞추세요. 구조변화가 있으면 이전 체제가 계속된다고 가정하지 말고 변화 전후 학습 창을 비교하세요. [페어 예제](pairs.ko.md)에 구조변화 시나리오가 있습니다.

`details=True`로 나이브 예측과 [시점별 손실](forecast-comparison.ko.md)을 비교합니다. t에서 마지막으로 사용한 가격은 x[t]이고 목표 x[t+h]는 t+h에 공개된다고 가정합니다. HAC 시작 시차는 h−1입니다. 신뢰수준 c에 대해 α=1−c로 점수를 계산합니다. 경험적 기준선은 정렬한 학습 h단계 변화량 n개 중 인덱스 floor(αn/2)와 n−1−floor(αn/2)를 고정하고 최신 관측 수준에 더합니다. 변화량이 없으면 기준 구간을 비웁니다.
