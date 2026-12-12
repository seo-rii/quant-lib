# 사건별 레이블과 시간순 학습

[English](learning.en.md) · [구현](../apthq/learning.py) · [테스트](../tests/test_learning.py) · [데이터 시각](data-contract.ko.md)

대회 준비용 소규모 릿지 회귀 예제입니다. 레이블을 언제 학습에 쓸 수 있고 여러 방법의 예측을 어떤 날짜에서 비교해야 하는지 보여 줍니다. 종목과 의사결정 시점별로 한 행을 만들고 시간순으로 정렬합니다. 각 특성은 당시 알 수 있던 값으로 만드세요. 미래 가격이나 나중에 발표된 수정치가 특성에 들어갔는지는 분할 함수로 판별할 수 없습니다.

```python
from apthq.learning import chronological_folds, learning_path, learning_test

times = list(range(10))
events = dict(
    times=times,
    label_start=list(range(1, 11)),
    label_end=list(range(2, 12)),
    label_available_at=list(range(2, 12)),
    train=6,
    test=2,
    warmup=1,
)
folds = chronological_folds(**events)
assert folds[0]["train"] == [1, 2, 3]
assert folds[0]["validation"] == [6, 7]
sample = dict(features=[[i, i % 3] for i in times], labels=times, **events)
path = learning_path(**sample)
assert path["states"][0].center[0] == 2.0
assert path["predictions"][:6] == [None] * 6
assert learning_test(**sample)["scores"]["scored"] == 4
```

첫 검증 시각 6에서 0번 행은 준비 구간입니다. 5번 행의 레이블 구간 [6,7]은 첫 검증 레이블 [7,8]과 끝점이 겹칩니다. 4번 행의 레이블은 시각 6에 끝나고 같은 시각에 공개됩니다. 적합은 그 시각 직전에 이뤄지므로 둘 다 제외합니다. 다음 적합 시각 8에는 1~5번 행을 쓸 수 있습니다. 예제는 분할 과정을 재현하기 위해 임의의 반응값을 넣었습니다.

## 시각과 제외 규칙

| 입력 | 의미 |
| --- | --- |
| `times` | 감소하지 않는 정수 시각입니다. CSV 호환을 위해 정수 값인 실수도 받습니다. 같은 시각의 모든 행은 하나의 검증 그룹에 속합니다. |
| `label_start`, `label_end` | 결과를 계산할 때 참조하는 관측 구간이며 양쪽 끝점을 포함합니다. 시작은 의사결정 시각 이상입니다. 진입 가격이 레이블 계산에 쓰이면 그 시각도 포함하세요. |
| `label_available_at` | 레이블 종료 이후 또는 종료와 동시에 처음 공개된 시각입니다. 학습에는 `fit_time` **직전까지** 공개된 값만 씁니다. 같은 시점의 순서가 중요하면 시각에 순번을 포함하세요. |
| `train`, `test` | 서로 다른 의사결정 시각의 개수입니다. 첫 검증 구간은 준비 구간과 gap을 포함한 train개 그룹 뒤에서 시작합니다. 검증 구간을 완성할 때마다 학습 범위를 test개 그룹만큼 늘립니다. |
| `warmup`, `gap` | 모든 적합에서 처음 warmup개 그룹을 제외하고 매 검증 구간 직전 gap개 그룹도 제외합니다. 검증 날짜는 고정하고 학습 가능 행만 줄입니다. |
| `embargo` | 기본 0입니다. 병합한 검증 레이블 구간 **직후**의 의사결정 그룹을 지정한 수만큼 선택적으로 제외합니다. 종속성과 기간을 어떻게 정했는지 기록하세요. 과거만 학습하는 분할에는 해당 후보가 없습니다. |

검증 레이블 구간이 겹치면 병합하고 구간 사이의 빈 곳은 유지합니다. 학습 후보에서 겹치는 레이블, 아직 미공개인 레이블, embargo 대상 순으로 제외하며 처음 해당한 이유로 한 번만 셉니다. 과거 자료로만 적합할 때는 특성 생성 시점도 확인하세요. 한 시각 안에서도 종목마다 공개 지연이나 레이블 길이가 다를 수 있습니다.

등간격 자료에서 고정 길이 h인 레이블이 t+h에 종료되고 바로 공개되면 `gap=h`와 gap 없이 자동 필터링한 결과가 같습니다. 기간이나 공개 지연이 달라지면 고정 간격만으로는 미공개 레이블을 남기거나 쓸 수 있는 행을 버릴 수 있습니다. 60구간 이동평균은 직전 60개 관측값을 쓰므로 검증 시점의 특성을 구할 때 학습 구간의 과거 값도 활용할 수 있습니다. 이를 이유로 gap을 60으로 둘 필요는 없습니다. 후보들을 비교할 때는 가장 긴 준비 구간에 맞추세요. 고정 간격의 의미는 [TimeSeriesSplit](https://scikit-learn.org/stable/modules/generated/sklearn.model_selection.TimeSeriesSplit.html)을 참고하세요.

```python
from apthq.learning import purge_labels

t = list(range(8))
end = [0, 2, 3, 3, 4, 5, 6, 7]
offline = purge_labels(t, t, end, end, validation=[2], fit_time=8, embargo=1)
assert offline["train"] == [0, 5, 6, 7]
```

`purge_labels`는 0부터 세는 검증 행 번호를 받고 해당 시각의 모든 종목을 함께 검증합니다. 예제에서 1·3번 행은 [2,3]과 겹치고 4번 행은 embargo로 제외됩니다. 적합 시각을 뒤로 두면 검증보다 미래인 자료가 들어올 수 있으므로 이 분할은 사후 분석용입니다. 실제 시간 순서를 모의하려면 `chronological_folds`를 쓰세요. 조합적 퍼지 교차검증(CPCV)은 시간 그룹을 여러 방식으로 조합해 모형을 다시 적합하고 여러 검증 경로를 구성할 수 있습니다. 이 모듈은 시간순 검증과 개별 분할의 겹침 제거를 구현합니다. [PBO](overfit.ko.md)는 미리 계산한 후보별 수익률로 선정한 우승자가 다른 후보보다 뒤처지는 빈도를 살핍니다. 두 방법의 질문과 입력이 다릅니다.

## 고정 상태와 온라인 상태

```python
from apthq.learning import fit, predict, transform, update

state = fit([[0, 7], [2, 7]], [0, 4], penalty=2)
assert transform([3, 99], state) == [2, 0]
assert abs(predict([3, 99], state) - 4) < 1e-10
moments = update(2)
later = update(6, moments)
assert moments.count == 1 and later.mean == 4
```

- 매 분할의 최종 학습 행만 사용해 열별 평균과 모집단 표준편차, 벌점을 주지 않는 절편과 회귀 계수를 구합니다. 학습 중 상수였던 열은 새로운 값이 들어와도 0으로 바꿉니다. 목적함수는 오차 제곱합 + penalty × 계수 제곱합이며 양의 penalty를 사용해 촐레스키 분해로 풉니다. 변경할 수 없는 적합 상태는 해당 분할 안에서만 공유합니다. [릿지 회귀](https://scikit-learn.org/stable/modules/generated/sklearn.linear_model.Ridge.html)와 [전처리 누수](https://scikit-learn.org/stable/common_pitfalls.html)를 참고하세요.
- `predict(raw_row, fitted)` 내부에서 특성을 변환합니다. `update(observation, online_state)`는 모형과 기존 상태를 바꾸지 않고 스칼라 누적 통계량(개수, 평균, 편차 제곱합)을 새로 반환합니다. 관측값이 공개된 뒤에만 갱신하세요. 과거 자료로 만든 예측 변수라면 예측 후 갱신하고, 독립 실험마다 상태를 초기화하세요.
- `learning_path`는 원래 행 순서의 예측값, 학습 평균 기준선, 분할별 적합 상태를 제공합니다. `learning_test`는 표본 외 MAE·RMSE, 제외 행 수와 미사용 꼬리 행 수를 요약합니다. 검증 구간 내에서는 적합 상태를 고정합니다. 점수는 사후에 행별로 같은 가중치를 적용해 계산합니다. Python API에서 아직 결과가 없으면 레이블과 공개 시각 모두 `None`으로 넣습니다. CLI와 MCP에서는 두 값에 모두 JSON `null`을 넣으세요. 해당 행도 예측값은 받되 오차 계산에서 제외합니다. 공개된 행에는 유한한 실제값을 쓰고 미공개 결과를 0으로 대체하지 마세요.
- 최대 50,000행, 준비 구간 이후 유한한 특성 1~16개, 완전한 분할 1~64개, 적합마다 유효한 학습 행 최소 2개가 필요합니다. 전체 행 수 × 분할 수는 200만 이하, 분할별 학습 행 수 합계 × 특성 수²는 500만 이하입니다. 마지막 불완전한 구간은 사용하지 않습니다. 초모수를 바꾸면 최종 평가 구간을 따로 보존하세요.

리뷰에서 제공한 참고 위치는 B1 《퀀트 투자를 위한 머신러닝·딥러닝 알고리듬 트레이딩》 2판 6장 285~287쪽, B4 《실전 시계열 분석》 §14.2.2, B5 《머신러닝 시스템 설계》 §5.3입니다. 로컬 강의 자료 `kaist/lect/docs/quant/03_validation_and_leakage.md`는 겹침 제거, embargo, CPCV와 PBO를 설명합니다.

[자료 시각](data-contract.ko.md)과 [손실 평가 시각](forecast-comparison.ko.md)을 구분하세요. 학습 시각 t 직전까지 발표된 값으로만 적합합니다. 사후 손실은 평가 기준 시각까지 공개된 결과를 등호 포함해 집계합니다. 같은 시각의 선후는 분할 전에 순번으로 구분하고 미확정 날짜도 유지하세요.
