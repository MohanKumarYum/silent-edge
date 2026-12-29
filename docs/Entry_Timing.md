# Does waiting cost the opportunity?

30 December 2026 · Offline Bybit replay

Keep the current alert timing. The larger sample shows substantial loss
of opportunity at four hours. Short delays were less consequential in the
limited five-minute archive. Neither finding establishes an optimal delay.

## Period 1 · fixed position quantity

Mean net R per original opportunity. The denominator stays at the initial
dollar risk, with zero for skipped entries. Filled-only columns describe
the price at entry and potential movement through the original deadline.

| Sample | Delay | Fills | Mean R | TP2 distance consumed | TP2 / risk | Favorable | Adverse | Initial stop hit |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Scanner | 0 | 176 | +0.120 | 0% | 2.38 | 8.32% | 7.38% | 43.2% |
| Scanner | 1h | 163 | +0.123 | 0.58% | 2.86 | 8.30% | 7.29% | 39.9% |
| Scanner | 2h | 136 | +0.073 | 3.31% | 3.02 | 7.99% | 7.79% | 39.7% |
| Scanner | 4h | 103 | +0.013 | 7.70% | 2.82 | 7.08% | 8.05% | 38.8% |
| Daily | 0 | 501 | +0.130 | 0% | 2.45 | 6.16% | 5.75% | 42.3% |
| Daily | 1h | 492 | +0.141 | 0.48% | 2.60 | 6.08% | 5.65% | 41.5% |
| Daily | 2h | 483 | +0.157 | 0.61% | 2.77 | 6.08% | 5.48% | 40.6% |
| Daily | 4h | 466 | +0.097 | 3.57% | 2.75 | 5.83% | 5.59% | 39.5% |

By four hours, 34 scanner setups had hit the stop, 35 the first target,
and four both. The recorded 7.70% consumption is among the remaining
103 only. A better average price on some survivors can obscure lost trades.

## Five-minute archive · fixed quantity, net R per original opportunity

| Sample | 0 | 5m | 15m | 30m | 1h | 2h | 4h |
|---|---:|---:|---:|---:|---:|---:|---:|
| Scanner (18) | +0.506 | +0.514 | +0.501 | +0.468 | +0.422 | +0.515 | +0.441 |
| Daily (63) | +0.408 | +0.397 | +0.404 | +0.378 | +0.354 | +0.254 | +0.225 |

All remained eligible for 30 minutes. These later observations are restricted
to available symbols and complete windows. The archive starts in September
2026, outside P1. It cannot establish a safe response time or confirm a
strategy. No delay was selected on this sample.

## Sensitivity to sizing

With quantity resized to keep dollar risk constant, scanner means at
0/1/2/4 hours were +0.120/+0.135/+0.192/+0.003R. Daily means were
+0.130/+0.155/+0.204/+0.148R. The two-hour scanner average fell to
+0.062R excluding one STRKUSDT observation (+22.86R resized, +2.36R
fixed). Entering near a stop can imply very large positions. No leverage
or liquidity cap is modelled. Each P1 delay's paired resized difference
from immediate entry included zero in a 95% interval resampling active
ISO weeks (10,000 repetitions, seed 42). No change is justified.

## Reproduction and limitations

Run `python backtest.py split --timing` in the project venv. Results under
`bt_trace/timing/` include p1 and archive observations and results CSVs.
The archive requires sibling `../ohlc/candle_lab/phase6/5m` files.
The local pairs CSVs are supplemental weekly analyses.

Scanner opportunities are original post-cooldown shorts. Daily events
use the [failed-push risk check](Breakout_Study.md). All require 72 hours
of continuous data within the period. Every immediate P1 return matched
the corresponding earlier result. Delays start at the first eligible open
after candle close. This tests elapsed time after a signal, not whether
to remove the confirmation needed to generate it. Telegram latency,
fill availability and interaction between delayed trades are unmodelled.

Use the existing simulator with fees, slippage, funding, partial exit,
stop to entry and conservative same-bar treatment. Each replay ends by
the original 72-hour deadline. Expire if stop or TP1 already touched or
the entry gaps through either. Do not reapply scanner gates at later prices.
Reward/risk is gross remaining distance to TP2 divided by stop distance.
Favorable and adverse excursions include movement after a simulated exit,
through the common deadline. Consumed distance is signed, negative for
a better short entry. Stop frequency above excludes post-TP1 stops.

CSV fields: fixed_R holds quantity fixed, mean_R resizes at each fill,
net is the filled-only mean of resized R in summary files, used/mfe/mae
are percentages, stopped/loss_stop are fractions including/excluding
post-TP1 stops respectively. Signal and exit timestamps are UTC milliseconds.
