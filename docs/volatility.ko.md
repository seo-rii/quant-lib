# 다음 구간 분산 예측
[English](volatility.en.md) · [ARIMA와 OU](autoreg.ko.md) · [OHLCV](technical.ko.md)

```python
from apthq.tools import read_csv
from apthq.volatility import volatility_test, ewma_variance, garch_variance
from apthq.metrics import returns

p = read_csv("examples/market.csv")["close"]
result = volatility_test(p, train=100)
assert result["test"] == 80
print(result["scores"])
x = returns(p, log=True)
print(ewma_variance(x, initial=0.0001)[-1])
print(garch_variance(x, initial=0.0001, omega=0.000005)[-1])
```

분산 배열의 t번째 값은 잔차 x[t]를 반영한 t+1의 예측입니다. 초기 분산은 0 이상이어야 합니다. EWMA는 decay × 직전 분산 + (1−decay) × 잔차 제곱을 사용합니다. [GARCH(1,1)](https://arch.readthedocs.io/en/stable/univariate/univariate_volatility_modeling.html)은 양수 상수에 alpha × 잔차 제곱과 beta × 직전 분산을 더합니다. 두 계수는 음수가 아니며 합이 1 미만이어야 합니다. 로컬 Quant 교재 2장 및 Udemy 2567312의 77·94강을 참고했습니다.

`volatility_test`는 로그수익률 평균을 0으로 가정합니다. train은 수익률 개수입니다. 초기 분산은 학습 구간 수익률 제곱의 평균입니다. `fit_garch`는 학습 구간에서 alpha와 지속성의 조합 25개를 비교합니다. omega는 (1−지속성) × 초기 분산으로 두고 log(h) + x²/h의 평균이 작은 조합을 고릅니다. 제한된 격자 추정입니다. JSON의 `fit=false`는 지정된 계수를 쓰며 기본 alpha·beta는 0.05와 0.90입니다. 이동 분산은 기본 20개 수익률의 모집단 분산, EWMA의 기본 decay는 0.94입니다. 학습 길이는 창 이상, 적합 시 최소 3개이며 수익률이 전부 0이면 안 됩니다.

검증 MAE와 RMSE는 **새 관측 전** 예측한 분산과 실제 수익률 제곱의 차이로 계산합니다. `next_sigma`는 마지막 관측 후 다음 한 구간의 표준편차입니다. 시간 간격을 통일하고 같은 예측 구간에서 비교한 뒤 비중을 조절하세요.

CSV의 날짜가 일/월/연도 순이면 CLI 또는 MCP 시작 시 `--csv`와 함께 `--time-format '%d/%m/%Y'`를 줍니다. 시각까지 있으면 `--time-format '%d.%m.%Y %H:%M:%S.%f'`처럼 지정하세요. 첫 열에 `Gmt time`이나 `datetime`도 허용합니다. Python은 `read_csv(path, time_format=...)`로 읽습니다. 시간은 엄격히 증가해야 하며 정렬·재표본추출은 자동으로 하지 않습니다. `@Close`, `@Volume` 등 열 이름은 대소문자를 구분합니다.

## 표본 외 손실과 꼬리 위험 진단

```python
from apthq.volatility import variance_diagnostics

v = variance_diagnostics(
    residuals=[0, -0.02, 0.01, 0.004],
    forecasts=[0, 0.0001, 0.0001, 0.0001],
    confidence=0.95,
    lags=2,
    subperiods=2,
)
assert v["floored"] == 1 and v["exceedances"] == 1
assert v["subperiods"][1]["start"] == 2
```

직접 호출할 때는 i번째 잔차를 보기 **전에** 추정한 분산을 i번째 칸에 넣습니다. 예를 들어 `x[train:]`과 `ewma_path[train-1:-1]`을 짝지으세요. 분산 경로의 마지막 값은 아직 관측되지 않은 시점의 예측입니다. `volatility_test`는 이 정렬을 자동으로 수행합니다. 두 함수 모두 최대 50,000구간을 지원합니다.

| 출력 | 계산법과 활용법 |
| --- | --- |
| `qlike`, `floored` | H = max(h, variance_floor)로 두고 log(H) + r²/H의 평균을 구합니다. 같은 표본과 단위에서는 작을수록 좋습니다. 잔차가 0이면 log(H)만 더합니다. 대용변수에만 의존하는 항은 생략하므로 값이 음수일 수도 있습니다. 예측 분산이 양의 하한(기본 1e−12)보다 작은 횟수를 셉니다. 음의 분산은 거부하며 MAE와 RMSE에는 원래 h를 씁니다. |
| `acf`, `squared_acf` | z = r/√H와 z²의 1시차부터 min(lags, n−1)시차까지의 자기상관입니다. lags는 1~60, 기본 10입니다. 상수 계열의 값은 null입니다. z²에 자기상관이 남으면 변동성 구조를 더 점검하세요. `standardized_mean`과 `standardized_mean_square`가 각각 0과 1에 가까운지도 봅니다. |
| `exceedances`, `exceedance_rate`, `expected_rate` | z가 표준정규분포의 1 − confidence 분위수보다 작은 횟수와 비율을 구해 명목 확률과 비교합니다. 손실 방향 단측 점검입니다. `coverage_gap`은 1 − 실제 초과율 − confidence입니다. confidence는 0.5 초과 1 미만입니다. |
| `subperiods` | 시간순으로 길이가 거의 같은 구간으로 나눕니다. 지정 범위는 1~12, 기본값은 2이며 표본 수를 넘지 않습니다. [start, stop)은 검증 수익률 기준 위치입니다. 각 구간에서 원래 예측값으로 QLIKE, 하한 적용 수, 오차와 초과율을 계산합니다. 검증 중 모수는 다시 추정하지 않습니다. |

로그수익률 제곱은 잡음이 큰 분산 대용변수입니다. [Patton(2011)](https://public.econ.duke.edu/~ap172/Patton_vol_proxies_JoE_2011.pdf)은 대용변수에 오차가 있을 때의 예측 비교를 다룹니다. 모형별로 **같은 관측값**과 하한을 사용하세요. 하한 적용 횟수가 많으면 하한을 바꿔 민감도를 확인하세요. 평균 QLIKE가 좋아져도 손실이 몰리거나 초과율이 나빠질 수 있습니다. 꼬리가 두껍거나 관측값이 종속적이면 특히 짧은 구간에서 정규분포 기준이 부정확할 수 있습니다. [Forecasting: Principles and Practice의 잔차 진단](https://otexts.com/fpp3/toolbox.html)도 참고하세요.

## 고가와 저가를 쓰는 분산 추정

`range_variance(open, high, low, close, estimator="yang_zhang", window=20)`는 완성된 봉으로 구간당 로그수익률 분산을 추정합니다. 출력 t는 t번째 봉까지 사용합니다. 준비 전에는 `None`입니다. 0 < low ≤ open, close ≤ high여야 하고 최대 50,000봉입니다.

| estimator | 봉 하나의 항과 첫 유효 위치 |
| --- | --- |
| `parkinson` | ln(H/L)² / (4 ln 2). 위치 `window − 1` |
| `garman_klass` | 0.5 ln(H/L)² − (2 ln 2 − 1) ln(C/O)². 위치 `window − 1` |
| `rogers_satchell` | ln(H/C) ln(H/O) + ln(L/C) ln(L/O). 추세가 있어도 편향이 작습니다. 위치 `window − 1` |
| `yang_zhang` | 직전 종가 대비 시가 갭의 표본분산 + k × 시가 대비 종가의 표본분산 + (1 − k) × Rogers–Satchell 평균, k = 0.34 / (1.34 + (w+1)/(w−1)). `window ≥ 2`, 위치 `window` |

앞의 세 방식은 봉 사이 갭을 무시하므로 갭이 있으면 전체 분산보다 작습니다. 봉 안에서 가격을 드물게 관측하면 고가와 저가가 덜 벌어져 네 방식 모두 작게 나옵니다. 봉마다 200번 관측하는 합성 경로에서는 Parkinson이 약 6%, Rogers–Satchell이 약 11% 작았습니다. 고가·저가가 실제 체결가가 아니거나 호가 단위가 크면 편향이 달라집니다. 연율화하려면 연간 봉 수를 곱합니다. CLI와 MCP의 `range_volatility`는 최근 `tail`개 분산과 마지막 변동성을 반환합니다.

```python
from apthq.volatility import range_variance

bars = dict(
    open=[10, 11, 12, 13, 14, 13],
    high=[11, 12, 13, 14, 15, 14],
    low=[9, 10, 11, 12, 13, 12],
    close=[10.5, 11.5, 12.5, 13.5, 13.5, 12.5],
)
assert range_variance(**bars, estimator="parkinson", window=3)[:2] == [None, None]
assert round(range_variance(**bars, estimator="yang_zhang", window=3)[-1], 6) == 0.012234
```

정의는 Parkinson (1980), Garman과 Klass (1980), Rogers와 Satchell (1991), [Yang과 Zhang (2000)](https://econpapers.repec.org/RePEc:ucp:jnlbus:v:73:y:2000:i:3:p:477-91)의 표준식을 따랐습니다. 원문의 수치 예제는 대조하지 않았습니다.
