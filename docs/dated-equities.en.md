# Test a historical stock screen against an index

[한국어](dated-equities.ko.md) · [Skill](../SKILL.md) · [Information clocks](data-contract.en.md) · [Working example](../examples/dated_equities.py)

For Form 4 trades, split-day returns, ranking ties and retention rules see [signal diagnostics](equity-signals.en.md).

## Join two clocks

Determine which **security** could be bought and which **issuer** facts were observable at each decision. Resolve the two histories separately before joining them. The example uses synthetic observations. Set `QL` to the absolute skill directory.

```sh
python3 -I -S -B "$QL/examples/dated_equities.py"
```

- A Saturday filing enters Monday's screen. The earliest illustrative fill is Tuesday. This conservative convention works with date-only releases. For precise timestamps, use the exchange calendar and decision cutoff. Separate any extra publication delay from order latency and apply execution lag once.
- The first value for `A` is 0.08. `B` has a genuine reported zero. `C` lacks an issuer link, `D` has left, `E` is halted and `A2` is another share class of `A`. A separate ledger must still account for any positions in `D` and `E`.
- `as_of` takes the newest event known at the cutoff and then its latest known revision. Order simultaneous arrivals with `sequence`. For an original-only policy first retain the initial filing **per fiscal period**. Keep the accession number behind each score. A subsequent correction must leave earlier decisions intact.
- Integer YYYYMMDD labels in the example express ordering. Convert to contiguous ordinal days before applying a calendar-day `max_age`. Time since the fiscal period and time since publication answer different questions.

## Reconstruct the candidate set

| Check | Implementation |
| --- | --- |
| Security history | Join listing and membership spells as `[start, stop)`. Separate ticker reuse, predecessor issuers and share classes. Resolve class ties before observing future performance. Recompute any market-cap cutoff from shares listed on the decision date. |
| Coverage | Count members, tradable names, distinct issuers, filings, complete inputs for **each score** and actual holdings by date. Declare a fallback for too few names before testing. |
| Missing inputs | First reserve 1/N per unlinked issuer, then in a separate run reserve 1/N per unscorable issuer, where N counts eligible distinct names. Rank into the remaining budget. Apply real returns to the reserved names. The broader stress can change the portfolio's exposures substantially. |
| Departures | Block new buys while following existing positions through settlement. Failed orders leave cash. Record first executable sales, merger terms, locked proceeds and any recovery assumptions. Stress settlement delays and recoveries for unresolved cases. |
| Comparison | Align currency, closes, dividends, splits, benchmark type, cash yield and annualization. Show a frictionless index alongside a cost-matched investable control where useful. Add elapsed-time CAGR across changes in the trading calendar. |

Python `factor_report` takes positive finite prices and can represent missing scores as `None`. A [factor diagnostic](factors.en.md) and [target replay](research.en.md) require a separate treatment of suspensions and liquidations. A carried valuation does not establish an executable quote.

## Turn filings into ratios

Preserve issuer ID, accession, form, filing date, unit, period boundaries and concept from [SEC Company Facts](https://www.sec.gov/search-filings/edgar-application-programming-interfaces). Today's ticker alone can miss a predecessor.

1. Separate balances from cumulative flows. For a trailing year, take the previous fiscal year's 120 plus the new half-year's 75 less the comparable half-year's 60 disclosed in the new filing. The result is 135. Require compatible issuers, periods and units. Avoid summing quarters already included in a year-to-date number.
2. Avoid adding revenue aliases together. If one tag is zero and another is positive, check scope, dates, cost and gross profit. Abstain on unresolved conflicts. R&D can legitimately exceed revenue, especially for an early-stage biotech.
3. Use market value on the same basis as the share count. A 2-for-1 split changes 80 × 100 into 40 × 200, preserving a value of 8,000. Dividend-reinvested prices cannot directly value the business. Distinguish dated cover shares from weighted EPS denominators. Check magnitudes within the filing and against earlier reports. Both basic and diluted counts can share a thousandfold unit error.
4. At a merger, add cash and the contemporaneous value of stock received. With a final raw close of 50, cash of 10 and half an acquirer share worth 82 per whole share, proceeds are 51. Apply the ratio 51/50 once to a previously adjusted mark. Check whether the price feed already includes the distribution.

## Recompute orders with the future removed

1. Derive decisions and fills independently from the venue calendar and the rebalance schedule. Check them against the run log, including all-cash rounds.
2. At each decision, truncate prices and membership history through that date. Rejoin filings published strictly earlier under a date-only convention. Hide subsequent entries and future exit dates. Use the applicable cutoff instead when exact publication times and venue deadlines are available.
3. Compare eligible issuers, accessions, missingness, scores and target weights. Align by security ID because removing later entrants can change column order. A missing target in a complete list of long-only weights can represent zero. Missing accounting values and returns need their own treatment. Keep actual fills and subsequent profits out of the decision comparison.
4. At representative dates, truncate raw observations first and recompute the annual and year-to-date bridge. Slicing a table of derived features alone can miss contamination already present in the features. Source revisions and historical mapping errors require separate checks.

## Separate selection from attribution

- **Freeze the design.** Record candidate list, count, sizing, clocks, costs, objective, tie-break and date ranges. Distinguish a prespecified rule, a training-only selection and a hindsight winner. A blend of rules picked using both periods remains exploratory.
- **Replay chronologically.** Training must end by the first validation decision. Longer execution lags may require shifting both the first fill and its benchmark start. Change future prices and filings and check prefix orders for equality. Carry trapped positions and cash across strategy switches.
- **Match exposures.** Compare equal weights on the same score, the same sizing with no score, a price-only rule and all firms disclosing the input. Try random portfolios preserving historical industry budgets and name counts. Exclude the largest issuers at each decision or omit each holding in turn. A rank among random portfolios measures a different effect from a search-adjusted p-value.
- **Blend at the order level.** For a shared account, combine the last valid sleeve targets at the union of update times and charge costs on net trades by security. A risk review must not resurrect a canceled holding. For independent accounts combine evolving wealth after the initial split. Averaging daily returns implies daily restoration of the budget split.
- **Quantify uncertainty.** Use identical blocks of dates for every candidate and the benchmark. Recompute each compounded rate before subtracting them. Report candidate intervals separately from a family maximum test. Record block lengths, draws, seed and full search size. Overlapping windows and sensitivity scenarios are dependent.

[Python `spa`](forecast-comparison.en.md) takes aligned additive loss differentials for 1–32 fixed candidates. For compound growth with every return greater than −100%, use `log1p(net strategy return) − log1p(benchmark return)`. Beyond its limits, use a family-wide procedure that preserves common resampled dates across all candidates. Selecting the top few or reporting the smallest batch p-value fails to account for the entire search. The [random-sign null](nulls.en.md) tests a different hypothesis.
