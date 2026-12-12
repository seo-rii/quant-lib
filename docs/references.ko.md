# 도서에서 검증 예제로
[English](references.en.md) · [처음으로](../README.ko.md)

2026년 12월 12일 제공된 검토문의 서명과 장·절을 기준으로 정리했습니다. 괄호 안은 쪽수입니다. 책과 API의 연결은 이 프로젝트의 설계 판단입니다. 원본 PDF 전체를 독립 대조하거나 변환본 수식을 그대로 옮기지 않았습니다. 다른 문서의 로컬 강의 경로는 출처를 추적할 때 참고하세요. 아래 구현과 검증 입력은 저장소만으로 실행할 수 있습니다.

| 도서와 위치 | 원리와 구현 선택 | API 안내와 테스트 파일 |
|---|---|---|
| B1 · 퀀트 투자를 위한 머신러닝·딥러닝 알고리듬 트레이딩 2판 · 5 (228–236), 6 (285–287), 8 (363–368), 9 (445–459), 13 (664–670) | 시점별 편입과 발표 시각을 고정하고 라벨 중첩을 제거한 뒤 고정·필터 헤지 비율을 비교합니다. | [as_of · chronological_folds · pairs_lab](pairs.ko.md) · [data](../tests/test_data.py), [learning](../tests/test_learning.py), [pairs](../tests/test_pairs.py) |
| B2 · 파이썬으로 배우는 포트폴리오 · 3, 5.3–5.9 | 기대수익의 불확실성을 사전 초과수익과 전망 오차로 나눕니다. 정보가 약할수록 사전값에 접근하는지 확인합니다. | [black_litterman](portfolio.ko.md) · [allocation](../tests/test_allocation.py) |
| B3 · 금융 전략을 위한 머신러닝 · 7.2, 8.2, 8.4, 9.1.4 | 위험요인은 학습 구간에서 PCA로 추정하고 HRP 병합 순서를 남깁니다. 복잡한 정책을 도입하기 전 동일비중과 비교합니다. | [fit_pca · hrp · compare_allocations](portfolio.ko.md) · [allocation](../tests/test_allocation.py) |
| B4 · 실전 시계열 분석 · 2.3.1, 2.7, 11.1, 11.3, 11.5, 14.2.2 | 사건 시점과 발표 시점, 구조 변화와 예측 오차를 구분합니다. 같은 예측 기간과 여러 학습창에서 비교합니다. | [as_of · arima_test · ou_sensitivity](autoreg.ko.md) · [data](../tests/test_data.py), [ts_diagnostics](../tests/test_ts_diagnostics.py) |
| B5 · 머신러닝 시스템 설계 · 5.3, 6.1.3, 6.2, 8.2.3 | 전처리·보정과 평가 구간을 분리합니다. 지연 라벨과 실험 ID를 기록합니다. | [fit · probability_validation · logged_call](probability.ko.md) · [calibration](../tests/test_calibration.py), [learning](../tests/test_learning.py), [manifest](../tests/test_manifest.py) |
| B6 · 데이터 중심 애플리케이션 설계 · 11 (454–456, 466–467, 475–476) | 이벤트 시각과 재생 순서를 구분합니다. 취소 확인까지 예약하고, 충돌하는 재전송을 거부하며 정확한 잔고를 복원합니다. | [OrderLedger · passive_replay](ledger.ko.md) · [streaming](../tests/test_streaming.py) |
| B7 · 머신러닝 리스크 관리 with 파이썬 · 1.5.2, 3.1.3 | 모형 위험을 검토할 수 있도록 가정·임계값·제외 규칙을 미리 정하고 최종 검증 구간 재사용을 표시합니다. | [logged_call · history](audit.ko.md) · [manifest](../tests/test_manifest.py) |
| B8 · 파이썬을 활용한 금융 분석 2판 · 11, 12.2.3, 12.3, 19.3 | 위험중립 평가에서 대칭 표본 한 쌍을 독립 단위로 세고 별도 경로로 통제변량 계수를 추정합니다. 조기 행사는 트리로 계산합니다. | [asian_option · crr_price](derivatives.ko.md) · [options](../tests/test_options.py), [derivatives](../tests/test_derivatives.py) |
| B9 · 파이썬을 이용한 수치해석 · 3, 4.1, 8.1–8.2 | 근을 포함하는 구간을 지키며 뉴턴법을 적용하고 외삽으로 그릭스를 독립 검산합니다. | [iv_diagnostics · greek_check](calculators.ko.md) · [options](../tests/test_options.py) |
| B10 · 프로그래머를 위한 선형대수 · 2.6, 3.1 | 스케일 변화 전후의 수치 계수와 2-노름 조건수를 비교합니다. 계산 허용오차와 모형의 불확실성을 구분합니다. | [estimate_covariance · optimize_portfolio](portfolio.ko.md) · [allocation](../tests/test_allocation.py) |

## 재사용 전 확인할 내용

- 어떤 질문에 답하는 추정기·시뮬레이터·사후 진단인지 구분합니다. [가용 시점](data-contract.ko.md), 차원, 시계, 단위, 통화와 [회계 기준](accounting.ko.md)을 기록합니다.
- 수학적 정의와 근사법, 학습창·예열·결측 처리, 수렴 조건과 적용할 수 없는 사례를 적습니다. 손계산, 회귀 테스트, 출처의 절을 연결합니다. 기본값·제외 사유와 [홀드아웃 이력](audit.ko.md)을 남깁니다.
- [검증 날짜](learning.ko.md)·체결 지연·비용을 맞춥니다. [Newey와 West](https://www.nber.org/papers/t0055)는 [평균 IC 구간](factors.ko.md)의 근거입니다. 시계열 의존성이 있는 샤프 지수 추론은 [Lo](https://rpc.cfainstitute.org/research/financial-analysts-journal/2002/the-statistics-of-sharpe-ratios)를 참고하세요. [선택 보정](multiple.ko.md), [귀무모형 실험](nulls.ko.md), 시간순 평가를 구분합니다.
- 단위행렬에 비례하는 목표로 축소하는 OAS는 [Chen 외](https://arxiv.org/abs/0907.4698), 불완전한 대용치로 [분산 손실](volatility.ko.md)을 비교하는 조건은 [Patton](https://public.econ.duke.edu/~ap172/Patton_vol_proxies_JoE_2011.pdf), 이항트리는 [Cox, Ross, Rubinstein](https://www.sciencedirect.com/science/article/abs/pii/0304405X79900151)을 참고하세요. 복잡한 최적 정지 문제에는 [Longstaff와 Schwartz](https://escholarship.org/uc/item/43n1k4jb)의 방법을 고려할 수 있습니다. LSM과 조합형 퍼지 교차검증은 이번 구현에서 제외했습니다.

## 직접 확인하는 비교 실험

`python3 -m examples.pairs_lab`을 실행합니다. 예제의 시드와 귀무 경로 99개를 사용하면 독립 랜덤워크의 형성 구간 p값은 0.87입니다. 관계가 유지되는 경로와 이후 깨지는 경로는 처음 120개 관측치가 같아 둘 다 0.01입니다. 형성 구간 검정으로 이후 붕괴를 알 수 없습니다. 이후 회전율·낙폭·순수익을 비교하세요. `python3 -m examples.allocation_lab`은 학습 80구간, 검증 20구간, 지연 한 구간과 편도 비용 3bp를 고정하고 공분산 추정기를 바꿉니다. 위험 오차가 작아도 실현 수익률은 더 낮을 수 있습니다. 두 예제 모두 합성 자료를 씁니다.

## 배포 전 경계 검산

| 출발점 | 적용한 방식 | 반례와 검산 |
|---|---|---|
| B6 사건 시각과 B9 유한 정밀도 | [정확한 시각](data-contract.ko.md)과 십진 기준 주문·대기열 내림 | [1ns 차이](../tests/test_boundaries.py)와 [500주의 29%](../tests/test_execution_edges.py) |
| B10 투영 | 총노출 정규화 전 [규모에 따른 잔차 검사](factors.ko.md) | [스타일로 전부 설명되는 점수](../tests/test_residuals.py)의 노출은 0 |
| B1 선택과 B4 구조 변화 | [NIST CUSUM](https://www.itl.nist.gov/div898/handbook/pmc/section3/pmc323.htm)에 [유한 경로 보정](pairs.ko.md) 적용 | 형성 검정을 통과해도 [경보와 거래 결정을 구분](../tests/test_change.py) |
| B5 평가 | [대응 예측 오차](forecast-comparison.ko.md)와 [재고 결정](decision.ko.md) | [지연된 결과](../tests/test_forecast.py), [남은 한 차례](../tests/test_decision.py), [미체결 수량](../tests/test_shortfall.py) |

저장소 루트에서 [독립 합성 검산](../examples/quant_checks.py)을 실행한다. 긴 버전은 로컬 컴파일러로 C++ 예제를 확인하고 문턱값을 다시 보정한다. 문턱값·비용·변화 시나리오는 이 실험에서 정한 조건이다.

```sh
python3 -I -S examples/quant_checks.py --quick
python3 -I -S examples/quant_checks.py --cpp --compiler g++ --paths 2000
```
