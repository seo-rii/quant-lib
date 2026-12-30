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

## Combining strategies on different schedules

1. **Separate budget shares from security weights.** Suppose 60% funds a strategy targeting 50% X and 25% Y. The remaining 40% funds a strategy targeting 50% X and 50% Z. The account targets 50% X, 15% Y, 20% Z and 15% cash. If Y leaves and returns before a fresh selection, the `joint_targets` example leaves its allocation in cash, raising cash to 30%. Opposing trades in a common account incur costs on the net order.
2. **State when each account trades.** Restoring every active target whenever any strategy trades also rebalances the slower strategies. Compare the union of active schedules with subaccounts funded once and left to drift. For the latter, sum daily wealth across subaccounts. When dropping a strategy, drop trading dates used only by that strategy.
3. **Compare over the same dates.** Let index weights drift between preset resets. Averaging daily index returns at fixed weights implies daily rebalancing. Compare a segment of a continuing account with a fresh start on the same date. Move the first trade through a complete trading cycle and report the median and range of matched excess returns. Overlapping windows do not provide independent replications.

## Staggering the same strategy across dates

1. Choose a cycle and tranche count before seeing performance. A 63-session rule could start with equal capital at offsets 0, 21 and 42. Shift selection, interim reviews, exposure changes and any scheduled liquidation together. With a 126-session liquidation cycle, clocks 0 and 63 share later selection dates but liquidate on different dates. Recompute each decision using the universe and filings then available. Shifting a realized return series would use the wrong inputs.
2. Earn the stated cash return before entry. Without transfers, **sum wealth before computing returns**. In `staggered_wealth` one account doubles and then halves. The other waits a day and then stays flat. Combined wealth is 1 → 1.5 → 1. Averaging daily returns ends at 1.125 because it silently transfers capital. Weight turnover by prior balances too. State whether orders can cross between accounts.
3. Report the actual launch and a common interval starting after the last tranche has earned its first return. Compare with both a fully invested index and an index bought in the same installments. Keep accrued balances in the live path. Normalizing all balances at the common close is a separate diagnostic for timing.
4. Rotate launch offsets over the full repeating cycle. Keep the returns on their original dates. Pair the single and staggered accounts at each origin over identical dates. Count duplicate combinations and report the 10th–90th percentile spread in annualized return, worst drawdown and fraction ahead of the index. A smaller spread can coexist with lower growth or a deeper drawdown. Overlapping histories are dependent.

5. If regular liquidations reset the schedule, also test without them. An uninterrupted five-session review and 63-session selection repeat together every 315 sessions, their least common multiple. Compare both calendars again after an identical warm-up.
6. **Group orders by actual execution date to measure concentration.** A sale at today’s close may appear in the return ending today while a purchase at the same close appears in the next return. Put both on today’s ledger. Gross traded value can exceed capital when selling and reinvesting. Report annual volume, peak daily volume, active trading dates and the effect of a common terminal exit separately.
7. To check spacing sensitivity, hold the first launch fixed and move the others independently by up to one session. Report the range across all combinations. Shift the decision dates too. Delaying fills while retaining decisions tests a different assumption. To see whether one year drives the timing spread, omit that same year's realized returns from every tranche after the common close and recompute aggregate wealth. Label checks added after reviewing results as post hoc and keep the original schedule.

## Distinguishing data coverage from exit proceeds

- Count candidates, distinct issuers, valid filings, scorable names per signal and their intersection at each decision. Compare ranked selections with the same sizing formula applied to all scorable names. If sampling the same count randomly, also compare results before costs because turnover can change. A separate control granting each unscorable name 1/N must include its realized returns and removal losses.
- Suppose the final adjusted mark is 80, the corresponding raw close is 40 and the payout is 10 cash plus half a successor share worth 70 per share. The new mark is `80 × (10 + 0.5 × 70) / 40 = 90`. Use raw prices on the same share basis in `exit_mark`. Keep proceeds locked until settlement and record the payout once. Exclude the synthetic mark from signals and new purchases.
- Check for simultaneous holdings across venues when a listing moves. Record the last trade, settlement date, source and estimation method for each missing exit. A missing quote alone cannot establish a total loss. Also report zero recovery on unresolved amounts. Label terms researched after observing the portfolio as a retrospective diagnostic.
