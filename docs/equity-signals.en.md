# Counterexamples for historical stock signals

[한국어](equity-signals.ko.md) · [Historical equities](dated-equities.en.md) · [Synthetic example](../examples/equity_signals.py)

Set `QL` to the skill directory. The example checks three independent cases involving filings, a split and a re-entering security.

```sh
python3 -I -S -B "$QL/examples/equity_signals.py"
```

## Count observed insider reports

1. Join submissions, reporting owners and transactions from the [SEC data sets](https://www.sec.gov/data-research/sec-markets-data/insider-transactions-data-sets) by accession. Joining multiple owners to multiple transactions can duplicate amounts. Exclude joint filings or resolve ownership and count each trade once. Apply amendments only when available.
2. For a direct, non-derivative common-stock screen, check acquisition or disposition alongside the [Form 4](https://www.sec.gov/files/form4.pdf) P and S codes. These codes can include private transactions. Separate awards, exercises, tax withholding and zero-price rows. Keep transaction, filing, first decision and fill dates.
3. `reports` takes prefiltered rows. Eligibility starts on the first session strictly after the filing date plus any extra delay in sessions. Include a calendar boundary before the release window to keep old reports from rolling to the first session. One person reports two trades over the weekend and another reports on Monday. The example counts one distinct buyer on Monday and two on Tuesday.
4. Distinguish an absence of qualifying rows, a missing quarterly file and an unmapped issuer. Restrict the screen to buyers, or count zero observed buyers only for covered issuers. Report candidates, purchases, cash and coverage. Late filings near a quarter boundary may appear in the next release.

## Decompose a close-to-close return

- `log_components` computes `log(C/O)` from a same-basis open and close. Subtract this session return from the adjusted close-to-close log return. The residual includes dividends when the adjusted series includes them. It does not establish that an overnight trade could be executed.
- The example has adjusted closes of 100 and 102 and a raw open and close of 50 and 51 on a split day. The session gains 2% with zero residual. Comparing 50 directly with 100 creates a spurious loss. Keep absent opens or volume missing and set coverage requirements before testing. Check the split basis of price and share quantities.
- After a halt, compare price and market-capitalization ratios since the last **traded** quote. A large price increase alongside a falling market cap warrants checking reverse splits, liquidation terms, share entitlements and cash. Market cap includes external capital flows. When terms are unresolved, report results on the original series and under a conservative scenario.
- Changes in market cap net of price changes can proxy for issuance. Dividends, rights offerings and mergers can matter. Confirm buybacks and cancellations separately.

## Isolate the effect of retaining holdings

`buffered` gives previous targets priority inside the top 2N only with uninterrupted membership. Fill remaining slots by rank. In the example, A and B qualify with continuous membership. Removing A and adding it back leaves B and C. This defines target selection. A separate ledger must track failed fills and trapped holdings.

- Match signals, universe, allocation and trade dates against reselecting the top N at every decision. Compare gross and net returns, purchases plus sales relative to assets, and drawdown in pairs. Retention can change both trading and exposure.
- Record the number and weight of ties around the cutoff. Sector medians, binary scores and counts of reporters often tie. Compare ordering by identifier with the range over several fixed `seed` values. A stable key per security makes ties independent of row order and future entrants. Keep all seeds in the report.
- Compare jump-excluded momentum with ordinary momentum over the same window. Compare margin changes within the same reporting and industry coverage. Recompounding returns with one calendar year left out at a time measures dependence on particular years. These exercises cannot supply an independent holdout.

## Controls for changing equity exposure

1. Keep the same securities and decision dates. Compare the original targets, a preset constant multiplier and a multiplier driven by market trend or volatility. The constant control measures the effect of holding less equity. Matching it to the realized average exposure in the test period makes it a retrospective control.
2. Distinguish the signal index through the decision close from the performance index, which may include dividends. A 63-return volatility estimate needs 64 closes. Specify annualization, zero-volatility behavior, the exposure ceiling and the adjustment schedule. Volatility of the selected holdings may differ from that of the index.
3. Scale security targets **before** execution. Multiplying 30% and 50% targets by 0.5 gives 15% and 25%, leaving a 60% cash target. Suspensions and unfilled orders can change the realized cash balance. Scaling previously simulated daily returns misses trading costs and weight drift.
4. Retain the original market hurdle. Also simulate holding only the index with the same multipliers, fill delays, liquidations and fees. Report actual average cash and drawdown for both accounts. The comparison depends on tradability and tracking assumptions, so it cannot isolate security selection completely.
5. Subtract the matching index CAGR on each scenario's own dates before taking the minimum. Choosing a rule for that minimum after observing multiple periods adds a selection step. Changes in trading assumptions on the same price path do not create independent holdouts.
