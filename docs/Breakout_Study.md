# Breakout timing study

30 December 2026 · Bybit USDT perpetuals · Period 1 only

**Keep the scanner unchanged.** Waiting for a downside break reduced
the average short return. All four long comparisons lost money. Immediate
daily shorts looked positive when busy dates received more weight, but the
result reversed with equal weight per active date.

Run `python backtest.py split --breakouts` in the venv. This produces
`bt_trace/breakout_study/entries.csv` and `diagnostics.csv` offline. The
paired and risk checks below are additional local analyses. Period 1 ends
at the existing split midpoint. No observations extend beyond it.

## Method

Aggregate consecutive closed hourly bars into UTC 4h and daily bars.
A breakout closes strictly above the preceding high. Require $15M
turnover over the 24 hours ending at the initial decision. This diagnostic
uses a common liquidity floor across weekdays and weekends. The scanner's
other gates do not apply. Require 20 preceding bars to measure typical
range. Within each variant and symbol, skip entries during the 24h hold.
Different coins and scenarios can overlap.

* **Immediate short.** The day after a daily breakout exceeds its high
  but closes below the breakout close. Observe a short from the next open.
* **4h confirmation.** Wait up to six 4h bars for the first close below the
  previous 4h low. Enter on the next open.
* **Hourly confirmation.** After that 4h break, wait up to four hourly
  bars for the first hourly close below the previous hourly low.
* **Daily long.** Enter after a daily breakout. Separately restrict the
  upper wick to at most 10% of the breakout candle's range.
* **4h long.** Enter after a 4h breakout. Separately wait for the first of
  the next four hourly bars to touch or cross the broken high and close
  above it.

Mark each position at the close of hour 24, using 0.055% taker fees
and 0.05% adverse slippage per fill and signed funding settlements as a
fraction of initial notional. Require funding bracketing the window with
no gap over eight hours. Shorter missing settlements may go undetected.
Stress doubles fees and slippage. These are diagnostic returns without
stops, leverage or liquidation modelling. They are not portfolio returns.

| Entry | Count | Positive net | Gross mean | Net mean | Double costs |
|---|---:|---:|---:|---:|---:|
| Immediate short | 1,567 | 58.58% | +0.880% | +0.585% | +0.376% |
| 4h confirmation | 1,290 | 55.74% | +0.473% | +0.193% | −0.017% |
| Hourly confirmation | 865 | 50.29% | −0.283% | −0.579% | −0.790% |
| Daily long | 6,439 | 41.89% | −0.408% | −0.404% | −0.613% |
| Small upper wick | 1,369 | 45.07% | −0.315% | −0.411% | −0.621% |
| 4h long | 16,488 | 43.10% | −0.268% | −0.308% | −0.517% |
| Hourly retest | 9,561 | 43.57% | −0.163% | −0.238% | −0.448% |

Matching by symbol and original signal timestamp, the hourly-confirmed
entry improved on the 4h entry in only 22.4% of 865 pairs. This is a
retrospective timing comparison. Knowing which signals will later confirm
requires future data. The long retest improved mean return by 0.135
percentage points on 6,032 shared events, still averaging −0.459%.

## What drove the immediate short result?

Across 265 entry dates the equal-date mean was −0.255%. Two of four
equal-duration blocks lost money. The worst individual short, PIPPINUSDT
on 24 November 2025, lost 131.93% of initial notional in the uncapped
model. The model assumes the position can remain open throughout.

The pre-trigger 30-day wick groups averaged +0.857% (756 high) and
+0.405% (785 low), with 26 unknown. Neither group had three positive
blocks. The failure day's range was more informative. Below twice the
preceding 20-day mean range, 1,268 observations averaged +0.952%, versus
−0.973% for the other 299. The narrower group had three positive blocks
and a +0.167% equal-date mean. This justified checking stop feasibility.

## Structural stop check

Use the failed day's high plus the greater of 0.35 hourly ATR and 0.15%
of the signal close. Compute ATR on 100 closed hours. Reject distances
over 6%. Use project simulation with targets at 1.2R and 2.5R, half off
at the first, stop moved to entry, stop first on ambiguity and 72h time
exit. Targets are fixed multiples without the scanner's nearby wall checks.
These observations are independent and can overlap. This is a feasibility
check, not a full scanner replay.

| Sample | Count | Mean R | Equal-date mean R | Weekly resampling 95% interval |
|---|---:|---:|---:|---:|
| All eligible | 501 | +0.130 | −0.077 | −0.098 to +0.360 |
| Below 2× prior range | 492 | +0.137 | −0.054 | −0.094 to +0.376 |

The cap excluded 1,066 events and left only nine large-range observations.
Intervals resample active ISO entry weeks with replacement 10,000 times
(seed 42), preserving all observations in each sampled week. These are
exploratory intervals for observation-weighted means. Both include losses.
The first of four blocks lost 41.85R for either sample. The apparent
advantage depends on concentrated exposure. No P2 strategy test warranted.

The offline universe omits unavailable and delisted instruments. Earlier
descriptive comparisons used both periods, so the historical second period
would not constitute fresh independent evidence for the pattern.
