# How early could Silent Edge identify an alert?

30 December 2026 · Offline short research

Keep the hourly close and current volume requirement. The 15-minute
preview deserves observation on new data because the sample is small
and the apparent advantage disappears without one date.

## What was missing before the alert?

For each of the 176 completed Period 1 shorts, inspect the first recorded
blocker on the same coin at each prior close. When both setups fail,
use the detector for the eventual setup. This retrospective table cannot
be used to select trades.

| First blocker | 4h before | 2h before | 1h before |
|---|---:|---:|---:|
| Insufficient move above prior high | 75 | 84 | 62 |
| No close back below that level | 14 | 25 | 37 |
| Volume | 15 | 16 | 24 |
| Swing age | 33 | 13 | 5 |
| Below turnover or unavailable | 15 | 9 | 6 |
| Other | 24 | 29 | 24 |

A blocker can change as the rolling price window and market context change.
Missing volume alone does not imply all subsequent gates would pass.

## Market-wide hourly replay

Use the existing Period 1 scenario waiving only setup A volume. Apply
cooldowns before asking whether the same symbol subsequently alerted.
Baseline identities and returns were checked against a new split scan.

| Period 1 | Trades | Total R | Mean R |
|---|---:|---:|---:|
| Current | 176 | +21.04 | +0.120 |
| Waive volume | 671 | −5.29 | −0.008 |
| New fills only | 531 | −24.29 | −0.046 |
| New with an alert within 4 hours | 29 | −5.59 | −0.193 |
| New without one within 4 hours | 502 | −18.70 | −0.037 |

Of the new fills, 9 preceded an alert by one hour, 8 by two, 8 by
three and 4 by four. The 29 later entries totalled −1.27R. Matching
by symbol and time does not prove the same setup. The earlier schedule
also displaced 36 baseline fills. A single market-wide replay covers all
three hourly lead times because a prospective detector cannot know when
an alert will appear.

## Intrahour archive

Use every covered symbol-hour with a complete trailing day of five-minute
turnover, hourly history and 72 hours of forward coverage for every schedule.
The 100 covered symbols supplied 223,200 symbol-hours before market gates.
Rebuild the partial candle from completed five-minute bars. Use actual
volume without extrapolation, closed 4h and BTC context and as-of derivatives.
Apply normal setup, grade, cooldown, costs, funding and exit rules separately
for each schedule. These are alternative entry schedules, not extra trades
to layer on top of the scanner. Each has its own stop and targets.

| Schedule | Fills | Wins | UTC dates | Net R | Matched hourly entries | Excluding 13 Nov UTC |
|---|---:|---:|---:|---:|---:|---:|
| 30 min early | 6 | 3 | 4 | +1.88 | 3 | −1.72 |
| 15 min early | 11 | 9 | 7 | +11.14 | 4 | +2.12 |
| Hourly close | 17 | 13 | 11 | +10.21 | 17 | +4.87 |

Four paired 15-minute entries returned +4.56R versus +4.69R at the close.
The other seven returned +6.58R. Five 15-minute entries on 13 November
2026 contributed +9.02R, roughly 81% of the total. These simultaneous
exposures are correlated. Three paired 30-minute entries returned +2.31R
versus +3.92R at the close. All 17 hourly returns matched the earlier
timing replay exactly. DOGE on 17 September lacked a full preceding day.

The archive is later than P1 and covers a subset of instruments. It is
a descriptive check only. No setting was selected on it. Data coverage
is checked retrospectively. Future prices are excluded from signal logic.
The cache has 4h open interest, while live uses hourly data. A current
listing universe can omit delisted coins. Results assume next-bar fills.

## Reproduce

From the project venv run `python backtest.py split --early`. Requires
matching `split --research` and `split --trace` outputs, plus the sibling
`../ohlc/candle_lab/phase6/5m` archive for intrahour results. The local
`bt_trace/early/` directory contains summary, hourly states, extra fills,
archive coverage, states and trades CSVs. Timestamps are UTC milliseconds.
Archive state pairs list A/B first failures before cooldown. Lead is
minutes to the next baseline alert within the specified matching window.
