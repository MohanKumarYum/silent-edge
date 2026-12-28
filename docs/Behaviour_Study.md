# Which coin characteristics matter for Silent Edge?

28 December 2026 · Period 1 · baseline commit 8dcf372

**Keep the current strategy.** None of the three planned adaptations met the
requirements for changing a rule. The most promising observation was a
difference in performance associated with candle wicks. It was discovered
during the comparison, so it needs fresh data before it can guide alerts.

## What stood out

Wick share measures how much of the total hourly price range over the last
30 days lay outside candle bodies. Both upper and lower wicks count. Each
coin is compared to that day's liquid-market median. A coin can change
groups. This is a history of price behaviour, distinct from the single
sweep candle that triggers an alert.

| Period 1 shorts | Higher wick share | Lower wick share |
|---|---:|---:|
| Completed trades | 89 | 87 |
| Distinct symbols | 50 | 53 |
| UTC entry days | 55 | 46 |
| Wins | 57 (64.0%) | 41 (47.1%) |
| Reached TP1 | 56 | 40 |
| Mean net R | +0.345 | −0.111 |
| Total net R | +30.66 | −9.62 |
| First half / second half | +19.56 / +11.11 | −8.74 / −0.88 |
| After excluding best symbol | +26.33 | −13.10 |

The average difference was +0.455R per trade. It stayed between +0.394R and
+0.543R when omitting any one seven-day block. Setup A alone had 86 trades
in each group, returning +25.92R versus −10.37R. The four B trades do not
explain the gap.

**How much could the timing explain?** At the same hours, the average
returns on other eligible coins were +0.100R for the higher-wick entries
and −0.100R for the lower-wick entries. Subtracting these peer returns
leaves a smaller gap of +0.255R. A comparison to other times on the same
coin under the same BTC state left +0.356R. The peers use the original
percentage stop distance and target multiples. See [the control design](Short_Research.md).

Only 19 symbols had entries in both groups. Of those, 13 did better in the
higher-wick group, with an equally weighted difference of +0.326R. Just 14
entry hours had both groups represented. Only six favoured the higher-wick
group despite the positive mean difference (+0.221R). Timing, market
conditions and coin selection remain plausible explanations.

The daily median boundary varied. Its median over the sample was around
52%. **Do not turn 52% into a fixed cutoff.** This is an exploratory
association across the signals the scanner already selected. It does not
establish that rejecting low-wick signals will improve future returns.

## Three proposed adjustments

The baseline had 176 completed shorts, +21.04R net, +0.120R per trade and
22.93R maximum drawdown. One ordinary P1 entry closed after the split, so
it is excluded here. Each scenario starts with the same pre-cooldown
candidates. All other rules stay fixed. A positive difference means more
total net R than baseline. The comparison column applies the same adjustment
only to the opposite group in a separate replay.

| Adjustment | Changed trades / days | Net change | Other group | Max drawdown | 99% interval for change |
|---|---:|---:|---:|---:|---:|
| Allow 3.0 instead of 2.5 pullback depth with high 30-day volatility | 12 / 12 | +4.02R | +3.04R | 22.87R | −5.81 to +14.52R |
| Keep original stop after TP1 when 14-day trend efficiency is high | 29 / 16 | +5.43R | −1.18R | 23.15R | −4.85 to +19.75R |
| Waive relative weakness when absolute BTC correlation is low | 13 / 12 | +4.38R | −0.68R | 20.67R | −4.71 to +14.71R |

- Wider pullbacks helped both groups in this period. The incremental
  high-volatility result came from only 12 new trades. The unconditional
  change had already failed prior out-of-sample testing.
- Holding the stop made the biggest difference, but increased drawdown.
  The 29 changed results occurred across just 16 entry days.
- Relaxing the BTC condition lost 0.28R in the first half and gained 4.66R
  in the second. The association was unstable over time.

All three fell below the 30 changed trades and 20 days minimum, and each
interval included losses. The intervals use 10,000 paired resamples of
seven-day blocks including quiet weeks. These are estimates of historical
sensitivity. No Period 2 outcomes were used to evaluate these adjustments.

## All 13 characteristics

Each line compares the original strategy's **mean net R per trade**.
The groups overlap across rows. Each feature is considered independently.
Counts exclude missing observations. Age is split at 180 days. The other
boundaries are daily medians among coins with at least $15M turnover on
the prior UTC day and a valid observation, requiring at least ten coins.

| Characteristic | Lower group (n) | Higher group (n) | High minus low | Adjusted interval |
|---|---:|---:|---:|---:|
| 7-day volatility | +0.186 (91) | +0.048 (85) | -0.138 | -0.738 to +0.563 |
| 30-day volatility | +0.219 (82) | +0.032 (94) | -0.187 | -0.711 to +0.360 |
| 7-day / 30-day volatility | +0.055 (103) | +0.211 (73) | +0.156 | -0.405 to +0.717 |
| Wick share | -0.111 (87) | +0.345 (89) | +0.455 | +0.078 to +0.971 |
| Absolute BTC correlation | +0.032 (75) | +0.185 (101) | +0.153 | -0.499 to +0.779 |
| BTC beta | +0.179 (62) | +0.087 (114) | -0.093 | -0.748 to +0.397 |
| Trend efficiency | +0.218 (70) | +0.054 (106) | -0.164 | -0.636 to +0.385 |
| Breakout failure rate | +0.112 (75) | +0.122 (90) | +0.010 | -0.488 to +0.428 |
| Bounce from daily low | +0.237 (82) | +0.017 (94) | -0.219 | -0.802 to +0.454 |
| Median daily turnover | +0.200 (67) | +0.070 (109) | -0.129 | -0.678 to +0.320 |
| Open interest movement | +0.121 (91) | +0.118 (85) | -0.002 | -0.577 to +0.731 |
| Funding | +0.090 (88) | +0.149 (88) | +0.060 | -0.487 to +0.495 |
| Listing age | +0.187 (24) | +0.109 (152) | -0.078 | -0.909 to +0.731 |

The intervals use 20,000 resamples of 48 consecutive seven-day groups
including the last partial group, with the same draw for both sides.
Percentile tails are 0.025/13 each to account for examining 13 features.
Only the wick-share interval excluded zero. This adjustment does not
account for earlier project research, dependence across weeks or changes
in market conditions. The initial finding remains exploratory.

## Rejected opportunities

Of the short candidate hours rejected at the setup stage with a known
wick profile and 72 hours of follow-up, 100,324 of 177,602 higher-wick starts
(56.5%) reached three hourly ATR below the trigger close. In the lower-wick
group, 91,400 of 167,335 (54.6%) did. The difference is small relative to
the return difference on accepted trades. It does not establish that more
wick-heavy entries should be admitted. Adjacent hours overlap and the
movement check ignores stop sequence, costs and later liquidity gates.
The three conditional replays above instead require actual entry and exit
rules and include costs.

## Profile definitions and audit trail

Period 1 starts 28 February 2025 and ends 28 January 2026 UTC. The cache
contains 499 symbols. 444 had at least one usable midnight observation,
giving 121,979 symbol-days across 335 dates. The daily snapshot used for
a signal is frozen at or before the trigger candle's opening time. Missing
observations never default to the lower group.

| Feature | Computation |
|---|---|
| Volatility | Population standard deviation of hourly log returns times the square root of 24, over 7 and 30 days. The ratio divides those measures. |
| Wick share | One minus total absolute candle bodies divided by total high-low ranges, using 720 closed hourly candles. |
| BTC linkage | 30-day absolute correlation and signed beta on aligned hourly log returns. The signed correlation is also saved. |
| Trend efficiency | Absolute net change divided by total absolute hourly changes over 14 days. It measures persistence in either direction. |
| Failed breakouts | A close beyond the previous 24 hourly highs or lows that no longer clears that boundary six hours later. Only matured events from the last 60 days, at least ten and a full preceding day of reference history. |
| Bounce | Median daily close relative to that day's low, minus one, across 30 days. A proxy for rebounds against shorts. |
| Turnover | Median of 30 daily turnover totals. |
| Open interest | Median absolute 24-hour fractional change in contract OI sampled every four hours, at least 150 valid pairs in 30 days. |
| Funding | Trailing 30-day funding sum divided by 90 eight-hour equivalents. History with missing coverage stays unknown. |
| Age | Time since recorded listing. |

All trading results use the existing short-side model. This analysis does
not capture delisted contracts, order-book impact or human trade selection.
Entry decisions do not consume the feature reports.

## Forward validation proposal

Freeze the current 30-day wick definition and daily median rule. On fresh
paper alerts, record the group before the outcome and keep every alert.
Track model outcomes separately from Telegram decisions. At a checkpoint
chosen before viewing results, compare the two groups by net R, active
weeks, symbol and BTC regime. Revisit only after observing enough distinct
weeks and symbols on both sides. No automatic suppression, sizing, alert
format or order behaviour was introduced.
