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

분산 배열의 t번째 값은 잔차 x[t]를 반영한 t+1의 예측입니다. 초기 분산은 0 이상이어야 합니다. EWMA는 decay × 직전 분산 + (1−decay) × 잔차 제곱을 사용합니다. [GARCH(1,1)](https://arch.readthedocs.io/en/stable/univariate/univariate_volatility_modeling.html)은 양수 상수에 alpha × 잔차 제곱과 beta × 직전 분산을 더합니다. 두 계수는 음수가 아니며 합이 1 미만이어야 합니다. 대회 전 로컬 Quant 교재 2장 및 Udemy 2567312의 77·94강을 참고했습니다.

`volatility_test`는 로그수익률 평균을 0으로 가정합니다. train은 수익률 개수입니다. 초기 분산은 학습 구간 수익률 제곱의 평균입니다. `fit_garch`는 학습 구간에서 alpha와 지속성의 조합 25개를 비교합니다. omega는 (1−지속성) × 초기 분산으로 두고 log(h) + x²/h의 평균이 작은 조합을 고릅니다. 제한된 격자 추정입니다. JSON의 `fit=false`는 지정된 계수를 쓰며 기본 alpha·beta는 0.05와 0.90입니다. 이동 분산은 기본 20개 수익률의 모집단 분산, EWMA의 기본 decay는 0.94입니다. 학습 길이는 창 이상, 적합 시 최소 3개이며 수익률이 전부 0이면 안 됩니다.

검증 MAE와 RMSE는 **새 관측 전** 예측한 분산과 실제 수익률 제곱의 차이로 계산합니다. `next_sigma`는 마지막 관측 후 다음 한 구간의 표준편차입니다. 시간 간격을 통일하고 같은 예측 구간에서 비교한 뒤 비중을 조절하세요.

CSV의 날짜가 일/월/연도 순이면 CLI 또는 MCP 시작 시 `--csv`와 함께 `--time-format '%d/%m/%Y'`를 줍니다. 시각까지 있으면 `--time-format '%d.%m.%Y %H:%M:%S.%f'`처럼 지정하세요. 첫 열에 `Gmt time`이나 `datetime`도 허용합니다. Python은 `read_csv(path, time_format=...)`로 읽습니다. 시간은 엄격히 증가해야 하며 정렬·재표본추출은 자동으로 하지 않습니다. `@Close`, `@Volume` 등 열 이름은 대소문자를 구분합니다.
