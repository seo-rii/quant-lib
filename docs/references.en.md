# From a reading list to a reproducible test
[한국어](references.ko.md) · [Index](../README.md)

This index uses the titles and sections supplied in the 12 December 2026 review. Korean edition titles are retained for lookup. Parentheses give page numbers. The mappings describe our design choices. We have not independently checked the original PDFs or transcribed their equations. Local course paths elsewhere in these guides provide provenance. A checkout contains the implementations and fixtures required below.

| Book and location | Principle and implementation choice | API guide and test files |
|---|---|---|
| B1 · 퀀트 투자를 위한 머신러닝·딥러닝 알고리듬 트레이딩 2판 · 5 (228–236), 6 (285–287), 8 (363–368), 9 (445–459), 13 (664–670) | Forecasting and validation. Freeze membership and time of publication, purge overlapping labels, then compare fixed and filtered log hedges. | [as_of · chronological_folds · pairs_lab](pairs.en.md) · [data](../tests/test_data.py), [learning](../tests/test_learning.py), [pairs](../tests/test_pairs.py) |
| B2 · 파이썬으로 배우는 포트폴리오 · 3, 5.3–5.9 | Uncertain expected returns. Supply excess-return priors and view errors explicitly. Weak views must approach the prior. | [black_litterman](portfolio.en.md) · [allocation](../tests/test_allocation.py) |
| B3 · 금융 전략을 위한 머신러닝 · 7.2, 8.2, 8.4, 9.1.4 | Risk factors and clustering. Fit PCA in training and expose the HRP merge order. Compare with 1/N before considering complex policies. | [fit_pca · hrp · compare_allocations](portfolio.en.md) · [allocation](../tests/test_allocation.py) |
| B4 · 실전 시계열 분석 · 2.3.1, 2.7, 11.1, 11.3, 11.5, 14.2.2 | Timing, regime changes and forecast error. Use published vintages, common horizons and window sensitivity. | [as_of · arima_test · ou_sensitivity](autoreg.en.md) · [data](../tests/test_data.py), [ts_diagnostics](../tests/test_ts_diagnostics.py) |
| B5 · 머신러닝 시스템 설계 · 5.3, 6.1.3, 6.2, 8.2.3 | Learned transformations and calibration. Separate train, calibration and evaluation boundaries. Track delayed labels and trial IDs. | [fit · probability_validation · logged_call](probability.en.md) · [calibration](../tests/test_calibration.py), [learning](../tests/test_learning.py), [manifest](../tests/test_manifest.py) |
| B6 · 데이터 중심 애플리케이션 설계 · 11 (454–456, 466–467, 475–476) | Event time and replay. Keep reservations until acknowledgement, reject conflicting retransmissions and restore exact balances. | [OrderLedger · passive_replay](ledger.en.md) · [streaming](../tests/test_streaming.py) |
| B7 · 머신러닝 리스크 관리 with 파이썬 · 1.5.2, 3.1.3 | Model risk. State assumptions, thresholds and exclusion rules in advance. Track repeated holdout access. | [logged_call · history](audit.en.md) · [manifest](../tests/test_manifest.py) |
| B8 · 파이썬을 활용한 금융 분석 2판 · 11, 12.2.3, 12.3, 19.3 | Risk-neutral pricing and simulation. Treat each antithetic pair as one draw. Fit control coefficients on separate paths. Use a tree for early exercise. | [asian_option · crr_price](derivatives.en.md) · [options](../tests/test_options.py), [derivatives](../tests/test_derivatives.py) |
| B9 · 파이썬을 이용한 수치해석 · 3, 4.1, 8.1–8.2 | Root finding and differentiation. Safeguard Newton steps with a bracket and independently check Greeks by extrapolation. | [iv_diagnostics · greek_check](calculators.en.md) · [options](../tests/test_options.py) |
| B10 · 프로그래머를 위한 선형대수 · 2.6, 3.1 | Finite precision. Compare spectral rank and 2-norm conditioning after rescaling. Distinguish numerical tolerance from model uncertainty. | [estimate_covariance · optimize_portfolio](portfolio.en.md) · [allocation](../tests/test_allocation.py) |

## What to check before reuse

- Define the question and whether the result is an estimator, a simulation or an after-the-fact diagnostic. Record [availability](data-contract.en.md), dimensions, clock, scale, currency and [accounting](accounting.en.md).
- Document the mathematical definition, approximation, fitting window, warm-up, missing-data policy, solver termination and a case where the method fails. Link a hand calculation, a regression fixture and the source section. Record defaults, rejected candidates and [holdout lineage](audit.en.md).
- Match [validation dates](learning.en.md), lag and costs. [Newey and West](https://www.nber.org/papers/t0055) motivate the [mean IC interval](factors.en.md). [Lo](https://rpc.cfainstitute.org/research/financial-analysts-journal/2002/the-statistics-of-sharpe-ratios) discusses Sharpe inference under serial dependence. Keep [selection](multiple.en.md), [null simulations](nulls.en.md) and chronological evaluation distinct.
- [Chen et al.](https://arxiv.org/abs/0907.4698) motivate the scaled-identity OAS estimator. [Patton](https://public.econ.duke.edu/~ap172/Patton_vol_proxies_JoE_2011.pdf) motivates checking [variance loss](volatility.en.md) with imperfect proxies. See [Cox, Ross and Rubinstein](https://www.sciencedirect.com/science/article/abs/pii/0304405X79900151) for the tree. [Longstaff and Schwartz](https://escholarship.org/uc/item/43n1k4jb) is a possible extension for more complex stopping problems. LSM and combinatorial purged cross-validation are outside this release.

## One falsifiable comparison

Run `python3 -m examples.pairs_lab`. With the example seeds and 99 simulated null paths, independent walks give a formation p-value of 0.87. Both the stable and broken relationship give 0.01 because their first 120 observations match. The test has no knowledge of the later break. Inspect turnover, drawdown and net return after formation. In `python3 -m examples.allocation_lab`, hold the 80/20 training and test windows, one-step lag and 3 bp per-side replay cost fixed while changing covariance estimates. A lower risk error need not imply a higher realized return. Both examples use synthetic inputs.

## Recheck a boundary before deployment

| Starting point | Concrete adaptation | Counterexample and check |
|---|---|---|
| B6 · event time and B9 · finite precision | [Exact timestamps](data-contract.en.md), decimal order and queue floors | [Adjacent nanoseconds](../tests/test_boundaries.py) and [29% of 500 units](../tests/test_execution_edges.py) |
| B10 · projection | [Scale-aware residual checks](factors.en.md) before gross normalization | [Perfectly explained scores](../tests/test_residuals.py) must stay flat |
| B1 · selection and B4 · changes | [NIST CUSUM](https://www.itl.nist.gov/div898/handbook/pmc/section3/pmc323.htm) with local [finite-path calibration](pairs.en.md) | [Separate alarm and trading decisions](../tests/test_change.py) even when the formation passes |
| B5 · evaluation | [Paired forecast errors](forecast-comparison.en.md) and [inventory decisions](decision.en.md) | [Delayed outcomes](../tests/test_forecast.py), [one remaining turn](../tests/test_decision.py) and [unfilled quantity](../tests/test_shortfall.py) |

Run the [independent synthetic checks](../examples/quant_checks.py) from this checkout. The long version needs a local compiler. It adds the C++ fixtures and recalibrates thresholds. These thresholds, costs and breaks are choices for this simulation.

```sh
python3 -I -S examples/quant_checks.py --quick
python3 -I -S examples/quant_checks.py --cpp --compiler g++ --paths 2000
```
