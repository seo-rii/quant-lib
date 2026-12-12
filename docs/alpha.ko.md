# 알파 수식에서 주문 비중까지
[English](alpha.en.md) · [미래 수익률 진단](factors.ko.md) · [선택 편향](multiple.ko.md)

```python
from apthq.alpha import formula, factor_weights
from apthq.factors import factor_report
from apthq.backtest import replay
from apthq.tools import read_csv

data = read_csv("examples/market.csv")
prices = list(zip(data["close"], data["peer"]))
scores = formula(prices, "-rank(ret(close,5))")
weights = factor_weights(scores, gross=0.8)
print(factor_report(prices, scores, [1, 5], quantiles=2, lag=1)["horizons"])
print(replay(prices, weights, lag=1, fee_bps=2)["stats"])
```

```sh
python -m apthq call alpha_replay '{"prices":"@close,peer","expression":"-rank(ret(close,5))","quantiles":2,"options":{"fee_bps":2,"gross_limit":0.8}}' --csv examples/market.csv
```

최근 5개 구간의 수익률이 낮은 자산을 선호하는 예제입니다. 자산이 둘이면 동률이 없을 때 순위 상관은 ±1뿐입니다. 예제는 연결 확인용입니다. 실제 평가에는 해당 시점에 거래할 수 있었던 종목을 더 많이 쓰고 마지막 기간은 남겨두세요. 로컬 Quant 교재 4·17장을 읽고 설계했으며 이 수식 자체는 모수를 학습하지 않습니다.

## 수식 문법

- `close`는 시간 × 자산 순서의 양수 가격 행렬입니다. `volume`은 같은 크기의 음이 아닌 거래량입니다. JSON에서는 `@A,B,C`와 `@VA,VB,VC`처럼 동일한 종목 순서로 CSV 열을 지정할 수 있습니다.
- `+ - * /`, 괄호, 음수 부호, 수치 상수, `abs(x)`, 자연로그 `log(x)`를 지원합니다. 0으로 나누기, 양수가 아닌 값의 로그, 예열 구간, 결측 피연산자는 `None`입니다. 입력은 유한해야 합니다.
- `lag(x,k)`는 k구간 전 값, `delta(x,k)`는 그 값과의 차이, `ret(x,k)`는 그 값으로 나눈 뒤 1을 뺀 값입니다. `ts_mean(x,k)`와 `ts_std(x,k)`는 현재까지 연속으로 k개가 있어야 합니다. 표준편차는 모집단 기준입니다. 창 길이는 정수 상수 1~50,000입니다.
- `rank(x)`는 매 시점 (오름차순 동순위 평균 − 0.5) / 유효 개수입니다. `zscore(x)`는 행 평균을 빼고 모집단 표준편차로 나누며 상수면 0입니다. 두 함수 모두 결측 위치는 그대로 둡니다.
- `rank(ret(close,20)) - rank(ts_std(ret(close,1),10))`은 변동성에 불이익을 주는 모멘텀, `-zscore(delta(close,2)/lag(close,2))*rank(volume)`은 거래량을 반영한 단기 반전입니다. 거래량 순위는 단위가 비교 가능할 때 사용하세요.
- 허용 연산만 해석합니다. 임의 호출·인덱싱·가져오기는 불가합니다. ASCII 256자, 구문 노드 96개, 깊이 16, 20만 셀, 노드 수 × 셀 수 600만 이내입니다. [팩터 진단](factors.ko.md)에는 별도 한도가 있습니다.

`factor_weights`는 유효한 점수에서 행 평균을 빼고 매수 전용이면 음수를 0으로 바꾼 다음 절댓값 합을 총 노출에 맞춥니다. 결측 자산과 점수가 모두 같은 행은 비중이 0입니다. `alpha_replay`는 `options.gross_limit`을 예산으로 쓰고 진단과 백테스트에 같은 지연(기본 1)을 적용합니다. 비용과 거래 보류 구간은 백테스트에서만 반영합니다. 점수와 목표 비중은 최근 `tail`행(1~100)을 반환합니다. 미래 수익률은 평가에만 쓰세요.

### 비중이 0인 이유 확인하기

`factor_weights([[0.3, 0.1 + 0.2]], details=True)`의 `weights`는 `[[0.0, 0.0]]`이며 `diagnostics`의 상태는 `flat`입니다. 반올림 오차만큼의 차이이기 때문입니다. 반면 `factor_weights([[1e-20, 2e-20]])`는 작은 값 사이의 실제 차이를 유지해 `[[-0.5, 0.5]]`를 반환합니다. 상대 허용오차와 결측값, 기존 보유분 처리는 [중립화 진단](factors.ko.md)을 참고하세요.
