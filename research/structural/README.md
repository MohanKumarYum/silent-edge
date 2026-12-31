# Multi-day breakout and BTC-regime study

**Checkpoint: 31 Dec 2026.** This is local Batch 2 research. It is not a production change and does not claim a forward-tested strategy. It follows the negative 5h-entry and 1–3m-management studies with a different structure: breaks of prior completed 3d, 7d and 20d extremes, conditioned on causal BTC state and simultaneous altcoin crowding.

The prespecified event replay is in [protocol.md](protocol.md). Results for a later, exploratory structural stop are in [stop_protocol.md](stop_protocol.md). Batch 3 was still downloading when checked; no writer was started by this study.

## Data audit

- Batch 2 1m cache: 66,832,431 of 66,832,734 scheduled bars, 303 missing across 8 gap chunks, no pending chunks or errors. Daily cache: 92,993 of 92,999 bars (6 missing). Funding: 247,179 observations, no recorded gaps. The replay uses only complete required windows and reports the resulting excluded paths below.
- Evaluation window: 2 Oct 2026 00:00 to 30 Dec 2026 22:00 UTC. The universe has 530 non-BTC contracts. There are 45,346 valid first-crossing signals across 88 signal days: 33,539 DOWN and 11,807 UP. Directional imbalance grows with lookback: 3d has 15,411 DOWN / 7,357 UP; 7d has 10,511 / 3,277; 20d has 7,617 / 1,173.
- There are 27,531 distinct symbol/side/timestamp opportunities after deduplicating signals shared by lookback, and 10,264 distinct timestamps. Across timestamp/side groups, 3,624 have more than one symbol, the 95th percentile cluster has 6 symbols, and the largest has 279. Signals are plainly dependent. Inference resamples whole UTC days and symbols, never individual alerts as independent observations.
- Replay exclusions: 72 non-positive signal-stop widths; 1 missing next-open entry; 6 gaps inside otherwise needed common 240m paths; for 1d holds, 51 incomplete paths and 9 censored at the frozen cutoff. The structural-stop follow-up also lacked the 14 closed daily bars needed for its stop buffer on 75 signals. No gaps were interpolated.
- The latest read-only Batch 3 check: 51,681,054 / 490,299,924 1m bars stored, 439,112 chunks pending, 18 gap chunks and zero errors. Daily bars had no pending chunks (10 gaps); funding had 38,384 chunks pending; OI had 146,186 pending. The 2y writer is still active. This study read Batch 2 only.

## Frozen event and execution definitions

For UTC day D, use the N completed daily candles dated D-N through D-1 to freeze the N-day high and low (N = 3, 7, 20). Aggregate UTC-aligned 1m bars to 5m. The first 5m close that crosses above the frozen high or below the frozen low, with the prior 5m close on the other side, is the signal. Entry is the following 1m open. One event per symbol, side and lookback per day. The decision uses no bar after the signal close.

BTC state at the signal close uses its trailing 60m return and realized volatility: dump if return < −0.3%; rise if > +0.3%; otherwise quiet if 60m realized volatility < 0.4%, else chop. Crowding counts distinct symbols of the same side and 5m close across all three level lookbacks: isolated=1, small=2–3, crowded>=4. These are fixed cutoffs; no flexible model was fitted.

Baseline uses $500 fixed notional, 5.5 bp taker fee per side on entry and exit, and 60m, 240m and 1,440m time exits. Stops/targets are a separate path policy. The no-stop primary hold is only a return measurement and is not a deployable risk rule. Fixed $100, `min($500,$5/stop_fraction)`, and a pre-entry turnover cap of `min($500, 1% × mean turnover in the previous 30 complete minutes)` are sizing sensitivities. Capacity is an OHLCV turnover proxy, not order-book depth. Reported stresses double fees to 11 bp per side and add 5 bp slippage per side. Actual cached funding is applied in the supplemental funding replay and the structural-stop replay.

## Finding 1: unconditional multi-day breaks still lose after fees

The 18 frozen fixed-$500 comparisons (3 level horizons × 3 time exits, directions pooled) all have negative mean net. Every BH-adjusted day sign-flip q-value is 0.99995. The 95% intervals below are UTC-day block bootstrap; symbol intervals are separate.

| Level lookback | Hold | Events | Mean gross | Fees | Mean net | Day 95% CI | Symbol 95% CI |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 3d | 60m | 22,765 | −$0.27 | $0.55 | **−$0.82** | [−1.29, −0.37] | [−0.99, −0.64] |
| 3d | 240m | 22,765 | −$0.71 | $0.55 | **−$1.26** | [−2.46, +0.06] | [−1.56, −0.97] |
| 3d | 1,440m | 22,740 | −$1.74 | $0.55 | **−$2.29** | [−5.68, +1.80] | [−3.00, −1.56] |
| 7d | 60m | 13,786 | −$0.44 | $0.55 | **−$0.99** | [−1.57, −0.45] | [−1.23, −0.74] |
| 7d | 240m | 13,786 | −$0.70 | $0.55 | **−$1.25** | [−3.00, +0.68] | [−1.63, −0.84] |
| 7d | 1,440m | 13,771 | −$1.21 | $0.55 | **−$1.76** | [−6.42, +3.47] | [−2.74, −0.74] |
| 20d | 60m | 8,789 | −$0.58 | $0.55 | **−$1.13** | [−1.95, −0.37] | [−1.44, −0.79] |
| 20d | 240m | 8,789 | −$0.69 | $0.55 | **−$1.24** | [−3.71, +1.60] | [−1.82, −0.66] |
| 20d | 1,440m | 8,775 | −$0.56 | $0.55 | **−$1.11** | [−7.70, +6.31] | [−2.38, +0.30] |

The fixed 1R/2R exits against the signal 5m candle stop also fail. For 20d DOWN breaks, R1 hits 47.9% and stop hits 44.2%, yet mean net is −$0.47; R2 net is −$0.87. Across the table, +5 bp/side slippage and doubled fees make the same negative direction worse. This rejects the simple idea that a longer lookback alone creates enough move to pay costs.

## Finding 2: BTC state and crowding are strongly non-linear, but the broad cells are not multiplicity-safe

Among 240m fixed-$500 holds, short breaks of 7d/20d lows are positive in BTC chop and negative in BTC dumps. Actual funding shifts the means only slightly:

| Signal | Events | Net after fees + funding | 2× fee stress | 5 bp/side slippage stress | Day CI before funding | Symbol CI before funding |
|---|---:|---:|---:|---:|---:|---:|
| 7d DOWN, BTC chop | 1,166 | +$2.75 | +$2.20 | +$2.25 | [+0.17, +5.43] | [+1.69, +3.95] |
| 20d DOWN, BTC chop | 783 | +$2.83 | +$2.29 | +$2.34 | [+0.01, +5.51] | [+1.44, +4.42] |
| 20d DOWN, BTC dump | 5,304 | −$2.09 | −$2.64 | −$2.59 | [−5.76, +2.31] | [−2.55, −1.62] |

The difference has a plausible rotation interpretation: breaks of altcoin lows during a recent BTC dump often reverse, while selected low breaks during BTC chop can continue idiosyncratically. It is not a validated classifier. Across 162 directional, regime, crowding and sizing subgroup tests, the smallest exploratory BH q is 0.475. The two positive chop cells have q=0.735; the bootstrap intervals do not account for trying many subgroup definitions.

Crowding reinforces that caution. For 20d DOWN, 240m fixed-$500 holds, mean net was −$1.86 when crowded (5,357 events), +$0.91 isolated (1,175), and +$1.46 for small clusters (1,084). These are overlapping, descriptive cells; the all-state crowded result includes the many BTC-dump observations.

## Finding 3: the BTC non-dump 20d-short signal has an idiosyncratic component, but broad no-stop holds are not a trade

Define `not_dump` as the already-frozen BTC state rule `ret60 >= −0.3%` (rise, quiet or chop). For a 20d DOWN break and 1d no-stop hold, 2,307 events across 507 symbols and 87 days average +$4.91 after fees and actual funding. Doubled fees leave +$4.37; 5 bp/side slippage leaves +$4.41. A causal 240m pre-entry alt/BTC OLS beta averaged 0.89. The mean BTC component is +$2.52, leaving +$2.39 net after beta subtraction. Thus about 51% of the mean net dollars are mechanically attributable to BTC's subsequent move in this cell.

Uncertainty remains large: residual day bootstrap 95% CI [−$1.13, +$5.78], symbol CI [+$0.43, +$4.45], one-sided day sign-flip p=0.096 and BH q=0.597 across the eight 7d/20d × 4h/1d × dump/non-dump comparisons. Leave-one-day, hour and symbol minima of residual net stay positive (+$1.54, +$2.13, +$1.95), but the day-bootstrap interval crossing zero and the multiple-test result prevent an edge claim. Most importantly, the no-stop hold is not a risk-managed strategy.

## Exploratory follow-up: structural invalidation stop

The no-stop conditional result motivated a wider stop, so this section is explicitly exploratory, not a confirmatory rescue. The stop was frozen before its outcomes in [stop_protocol.md](stop_protocol.md): place the invalidation at the broken 20d level plus/minus 0.25 times the mean daily high-low range of the prior 14 closed days. Exit on the first touch or at the 1d close. At a touch, fill at the worse of stop and minute open. This level-based stop is distinct from the signal 5m wick used by the failed R1/R2 policies.

For the predeclared 20d DOWN / BTC non-dump / 1d cell, the structural stop was hit in 49.4% of 2,307 events (507 symbols, 87 days); median time to stop among stopped events was 365 minutes. The fixed-$500 result is heavily right-skewed: 42.5% winners, median −$6.74, 5th percentile −$25.67 and 95th percentile +$62.96. Average dollars are not typical trade dollars.

| Sizing | Mean notional | Mean net / event | Net at 2× fees | Net at +5 bp/side | Day CI | Symbol CI |
|---|---:|---:|---:|---:|---:|---:|
| Fixed $500 | $500.00 | +$4.47 | +$3.92 | +$3.97 | [+0.44, +9.00] | [+2.86, +6.23] |
| Risk budget $5, capped $500 | $199.52 | +$1.30 | +$1.08 | +$1.10 | [−0.21, +3.13] | [+0.89, +1.70] |
| 1% turnover cap, max $500 | $48.79 | +$1.03 | +$0.97 | +$0.98 | [+0.39, +1.72] | [+0.33, +1.90] |

The fixed-$500 mean decomposes to +$5.20 gross, $0.55 fees and −$0.19 actual funding. Its nominal p=0.0197 does **not** survive the 27-cell lookback/direction/regime family: BH q=0.151. Across months, the fixed-$500 event mean was −$0.34 in October, +$8.84 in November and +$7.07 in December. The capacity-sized event mean was positive in each: +$0.41, +$1.66, +$1.07. This is not stable enough to override the exploratory multiple-testing result.

Using the same causal 240m pre-entry beta, the stopped fixed-$500 cell has +$1.78 mean BTC component and +$2.69 residual net after actual funding. Residual day CI is [+0.06, +$5.41] and symbol CI [+1.13, +$4.29]. At the capacity size, mean beta component is +$0.23 and residual net +$0.79; residual day CI [+0.22, +$1.49], symbol CI [+0.08, +$1.66]. BTC attribution is approximate because the exact cross-asset stop instant is not observable inside 1m OHLC bars; on stop exits the BTC factor is measured at that minute's open.

### Slot and capacity check

Admission is chronological, at most two concurrent shorts, one position per symbol, and an early structural stop releases its slot. The third slot is unused because this test only admits shorts. Of 2,307 eligible candidates, 212 were admitted (9.2%) across 150 symbols and 87 days.

| Sizing | Mean notional | Filled mean net | 2× fees | +5 bp/side | Total net | Day CI | Symbol CI | Worst monthly mean |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Fixed $500 | $500.00 | +$6.80 | +$6.25 | +$6.30 | +$1,441 | [−$0.15, +$14.35] | [−$0.10, +$14.23] | +$2.30 |
| Risk budget $5 | $160.21 | +$1.81 | +$1.64 | +$1.65 | +$384 | [+$0.28, +$3.61] | [+$0.26, +$3.50] | +$0.54 |
| 1% turnover cap | $81.78 | +$4.30 | +$4.21 | +$4.22 | +$912 | [+$0.50, +$8.65] | [+$0.44, +$9.00] | +$2.64 |

For capacity sizing, leave-one-day/hour/symbol minima were +$3.21 / +$3.66 / +$2.76 per fill and nominal sign-flip p=0.017. The beta-subtracted residual averaged +$3.56, but its day CI lower bound is only +$0.003 and symbol CI lower bound +$0.003. The 4h structural-stop comparator admits 604 capacity-sized fills but averages only +$0.29; its day CI crosses zero and October's mean is negative. The apparent longer-horizon advantage needs replication. The small admitted count (212) and adaptive historical selection dominate the result's practical uncertainty.

## Illusions and limits

1. **Longer level lookback alone is not alpha.** All nine unconditional time exits lost after fees; widening from 5h to 20d only creates room for a few conditional right-tail runs.
2. **BTC beta is material.** In the no-stop 20d non-dump cell, BTC explains about half the mean dollars. A 60m state can precede a later BTC move; conditional group P&L is not automatically altcoin alpha.
3. **Mean expectancy hides ugly trade paths.** The structural-stop fixed-$500 median is −$6.74 despite +$4.47 mean; the mean is pulled up by the right tail. Stop-out frequency is about one half.
4. **Clustering and selection matter.** 279 symbols can signal on one 5m close. Event-wise means count overlapping signals; the two-slot portfolio changes both the sample and uncertainty. The positive stop result was selected after inspecting the same sample, and q=0.151 in the defined 27-cell family.
5. **Execution remains approximate.** The $500 / 1% turnover check is only an OHLCV proxy. 5 bp/side and 2x fees are stresses, not measured impact. Funding observations are applied at recorded settlements. Liquidation, spread, queue position, partial fills and market impact beyond the stress remain unmodeled.
6. **This is a short retrospective window.** Previous work already examined Nov-Dec. The three month blocks do not replace a preregistered untouched test, and the BTC regime sample contains only two months where the fixed-$500 event mean is strongly positive.

## Forward hypotheses (not production recommendations)

1. **Primary:** first 5m close below the prior completed 20d UTC low; require BTC trailing 60m return >= −0.30%; short next 1m open; stop at the frozen low + 0.25 × prior 14d mean daily range; exit on stop or at 1,440m; size `min($500, 1% × prior 30m mean 1m turnover)`. Enforce at most two concurrent shorts and one per symbol, with slots released at stops. Validate on post-cutoff data with at least **210 calendar days (5,040 hours), 500 admitted fills, 100 distinct symbols, and 3 BTC regimes including dump and non-dump**. Require positive net after recorded funding, 2x fees and 5 bp/side stress; day/symbol CI above zero; and a fresh frozen-family multiplicity correction before any production review.
2. **Comparator:** run the exact same entry, stop, sizing and capacity rule with a 240m timeout. It had 604 fills but only +$0.29 per capacity-sized fill and a day interval crossing zero in the retrospective replay. Keep it as a predeclared challenger in the same forward sample; do not tune intermediate horizons on the test.

## Artifacts

- [Primary frozen results](../data/structural/primary.csv), [state map](../data/structural/btc_states.csv), [crowding map](../data/structural/crowding.csv), [sizing comparison](../data/structural/sizing.csv), [R-target comparison](../data/structural/targets.csv), [primary and subgroup inference](../data/structural/conditional_inference.csv).
- [Event rows](../data/structural/events.csv.gz), [time-exit outcomes](../data/structural/outcomes.csv.gz), [funding-adjusted outcomes](../data/structural/outcomes_funding.csv.gz), [read-only data exclusions](../data/structural/missing.csv).
- [Causal BTC-beta attribution](../data/structural/beta_attribution.csv.gz), [funding-adjusted beta inference](../data/structural/beta_inference.csv).
- [Exploratory structural stop outcomes](../data/structural/stop_outcomes.csv.gz), [stop candidate inference](../data/structural/stop_inference.csv), [27-cell multiple-test table](../data/structural/stop_family.csv), [portfolio replay](../data/structural/stop_portfolio.csv), [selected portfolio tickets](../data/structural/stop_portfolio_selected.csv.gz), [stop beta attribution](../data/structural/stop_beta.csv.gz).
- Reproduce from the repository root with the existing local Python 3.13 cached-wheel environment described in [RESUME.md](../RESUME.md): run `research/structural/build.py`, then `analyze.py`, `funding.py`, `beta.py`, `beta_inference.py`, `stop_replay.py`, `stop_inference.py`, `stop_family.py`, `stop_beta.py` and `stop_portfolio.py`. These read the shared store read-only. No production process or database is modified.
