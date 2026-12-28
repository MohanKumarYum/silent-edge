# Silent Edge short-side diagnostics

28 December 2026 · starting commit 21fc761 · offline Bybit cache

## Decision

Keep the $15M weekday and $22.5M weekend turnover limits. The $10M
alternative ($15M on weekends) ranked highest in Period 1 and failed the
one permitted confirmation. The other two Period 1 survivors are unconfirmed.
No strategy change was applied.

| Exits inside period | Current | Lower turnover floor |
|---|---:|---:|
| P1 fills | 176 | 224 |
| P1 total / mean | +21.04R / +0.1195R | +34.52R / +0.1541R |
| P1 maximum drawdown | 22.93R | 22.46R |
| P2 fills | 103 | 130 |
| P2 total / mean | +6.22R / +0.0604R | +7.25R / +0.0558R |
| P2 maximum drawdown | 15.2R | 12.47R |

In Period 2 the lower floor added 28 fills and displaced one. Incremental
R across four consecutive blocks was −4.51, +7.30, −0.50 and −1.25.
Removing the best incremental day turned the +1.03R improvement into
−0.77R. Removing the best incremental coin instead left −1.27R.
Win rate fell from 54.4% to 53.1%, while the longest losing streak
shortened from 11 to 7. The mean declined even though both round to
+0.06R. The historical split has been used before and is not a fresh
independent validation sample.

## Is silence costing us good setups?

Period 1 provides little support for dropping the sweep, volume or late-impulse
checks. Removing the sweep increased active UTC dates from 81 to 196 and
turned +21.04R into −54.57R. Removing volume increased active dates to 164
and lost 5.29R in total. The turnover floor was the strongest candidate for
a separate confirmation. It increased active dates to 100 and improved the
result in three of four chronological blocks.

**Baseline.** Results here require a simulated exit by the end of Period 1.
One SANDUSDT short carried through that boundary. Excluding it leaves 176
exits and +21.04R, compared with 177 entries and +22.8R in the ordinary
split. All 176 retained trades matched the reference individually.
R is relative to initial trade risk and includes the existing fee, slippage
and funding model. Summed R does not model portfolio capital or signal selection
by the user.

## What the benchmark says about selection and timing

For each baseline trade, retain its short direction, percentage stop distance,
target multiples and exit rules. Change only the eligible coin or signal time.
Controls pass the pre-setup market gates. Same-hour controls exclude selected
symbols. Alternate times exclude selected coin-hours and stay within the same
30-day block. All 176 trades had controls. Each simulated set draws one
alternative for each trade, with replacement, using a fixed seed.

| Alternative | Median pool | Average R | Central 95% of simulated means | Sets matching or beating +0.120R |
|---|---:|---:|---:|---:|
| Other eligible coin at the exact hour | 55 | +0.002 | −0.125 to +0.126 | 3.4% |
| Same coin at another eligible hour | 407 | +0.078 | −0.085 to +0.242 | 31.4% |
| Same coin at another hour with the same BTC state | 134.5 | +0.063 | −0.089 to +0.225 | 23.8% |

Across 2,000 sets, selecting the coin looks more promising than timing the
hour. The same-hour comparison holds the BTC path fixed. The point estimate
still lies inside the central 95% range. The simulations reuse pools, 176
trades span just 121 distinct hours, and the control inherits the selected
trade's risk geometry. These figures do not prove an independent edge or
give a probability of future profit. Controls are individual opportunities,
without their own portfolio cooldowns.

## Setup B boundary

A four-hour close shared with the hourly trigger includes the trigger in
the range being broken. A close cannot be below a range low that already
includes it. Synthetic long and short tests reproduce this. Using the
previous closed map only on simultaneous closes added one eligible fill,
SOLUSDT on 5 May 2025 at 00:00 UTC. The close was 143.85, the previous
floor 144.60, and the simultaneous four-hour low 143.51. The standard
detector actually rejected this bar earlier on range width. The alternative
lost 1.04R. Shortening the minimum coil to six four-hour bars added four
trades for −0.97R. These samples are too small to settle Setup B. No live
change follows from the structural finding.

## Entry and exit behaviour

Across all 176 trades the median holding time was 13 hours. Excluding the
exit bar, median maximum favourable excursion was 1.22R and median adverse
excursion was 0.51R. Including the whole exit bar raises those to 1.25R and
0.83R, but prices in that bar may have occurred after exit. Of the 76 trades
stopped before TP1, only 9 reached +1R on an earlier completed bar. Their
median favourable excursion before the exit hour was 0.22R. Moving TP1
closer would not obviously rescue most of those losses.

Keeping the original stop after TP1 and using a ratcheting swing stop both
passed the Period 1 screen. Neither received a Period 2 test. The current
breakeven policy remains unchanged.

## Stability and costs

- Net R in four consecutive equal time blocks was +11.40, −0.58, −9.73
  and +19.95. Six of ten overlapping 60-day windows made money. The worst
  lost 13.17R. These are fixed-rule stability checks, with no retraining.
- Removing the best UTC day, best seven-day block or best symbol separately
  left +12.59R, +8.33R and +16.71R respectively.
- Resampling seven-day groups 5,000 times gave a central 95% interval of
  −0.089 to +0.287R per trade. 13.04% of the resampled means were nonpositive.
  This is a historical sensitivity test, not a forecast.
- Doubling fees and slippage together reduced +21.04R to +8.37R and
  increased maximum drawdown from 22.93R to 26.25R. The cache lacks historical
  spread and depth. Lower-turnover execution could be more expensive.
- The cache excludes delisted contracts, uses four-hour OI, and cannot
  establish survivorship-free performance or historical execution quality.

## Period 1 comparisons

Each scenario is relative to the same baseline. The screen required higher
total and average net R, no greater drawdown, gains in at least three of
four blocks, positive incremental R excluding the best day, and at least 30
changed outcomes across 20 days. The last column is a research screen, not
approval to change live behaviour. All counterfactuals replay cooldowns.

| Variant | Trades | Total R | Mean R | Drawdown R | ΔR excluding best day | Passed |
|---|---:|---:|---:|---:|---:|---|
| Current rules | 176 | +21.04 | +0.120 | 22.93 | +0.00 | — |
| A without close position | 195 | +15.70 | +0.081 | 27.29 | -7.02 | No |
| A without extension | 176 | +21.04 | +0.120 | 22.93 | +0.00 | No |
| A without late impulse | 392 | -8.68 | -0.022 | 56.87 | -44.73 | No |
| A without news range | 182 | +27.57 | +0.151 | 22.93 | +4.73 | No |
| A without pullback | 245 | +34.53 | +0.141 | 23.15 | -1.63 | No |
| A without pullback body | 183 | +18.74 | +0.102 | 24.00 | -3.93 | No |
| A without sweep | 786 | -54.57 | -0.069 | 77.30 | -102.28 | No |
| A without volume | 671 | -5.29 | -0.008 | 53.72 | -34.58 | No |
| B minimum 6 bars | 180 | +20.07 | +0.112 | 23.97 | -1.53 | No |
| B prior map | 177 | +20.00 | +0.113 | 22.93 | +0.00 | No |
| B without body | 176 | +21.04 | +0.120 | 22.93 | +0.00 | No |
| B without coil range | 179 | +20.86 | +0.117 | 23.81 | -0.84 | No |
| B without compression | 176 | +21.04 | +0.120 | 22.93 | +0.00 | No |
| B without news range | 176 | +21.04 | +0.120 | 22.93 | +0.00 | No |
| B without touches | 176 | +21.04 | +0.120 | 22.93 | +0.00 | No |
| B without volume | 178 | +20.59 | +0.116 | 22.64 | -1.03 | No |
| B without wall | 179 | +25.97 | +0.145 | 21.58 | +3.13 | No |
| $10M turnover floor | 224 | +34.52 | +0.154 | 22.46 | +9.87 | Yes |
| Remove listing age | 184 | +27.30 | +0.148 | 21.24 | +4.46 | No |
| Remove sustained funding block | 180 | +19.39 | +0.108 | 22.54 | -2.04 | No |
| Remove OI ratio ceiling | 229 | +14.58 | +0.064 | 40.99 | -10.05 | No |
| Remove BTC direction block | 190 | +18.11 | +0.095 | 23.43 | -4.52 | No |
| Remove relative weakness requirement | 211 | +25.84 | +0.122 | 19.51 | -0.49 | No |
| No weekend turnover premium | 183 | +24.96 | +0.136 | 22.96 | +1.67 | No |
| 1% relative weakness threshold | 179 | +19.49 | +0.109 | 22.41 | -2.07 | No |
| Remove repeat cooldown | 191 | +24.83 | +0.130 | 21.61 | +1.52 | No |
| Remove post-loss cooldown | 177 | +20.00 | +0.113 | 23.97 | +0.00 | No |
| Hold original stop after TP1 | 176 | +25.29 | +0.144 | 22.35 | +1.81 | Yes |
| Trail confirmed swing after TP1 | 177 | +24.79 | +0.140 | 20.71 | +2.30 | Yes |
| Close 25% at TP1 | 176 | +17.85 | +0.101 | 25.30 | -4.15 | No |
| Close 75% at TP1 | 176 | +24.22 | +0.138 | 20.57 | -1.02 | No |
| Exit by 24 hours | 177 | +12.08 | +0.068 | 19.12 | -12.14 | No |
| Exit by 48 hours | 176 | +24.76 | +0.141 | 23.19 | +1.98 | No |
| Double fee | 176 | +14.82 | +0.084 | 25.07 | -6.20 | — |
| Double slippage | 176 | +14.46 | +0.082 | 24.15 | -6.57 | — |
| Double fees and slippage | 176 | +8.37 | +0.048 | 26.25 | -12.64 | — |
