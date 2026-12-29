# Daily failed breakouts and market context

30 December 2026 · Offline Period 1 research

Keep the production strategy unchanged. The most useful candidate for
new observations is a failed breakout on a day when at least five liquid
contracts failed together. The comparison is exploratory. Even after
grouping, results vary substantially from week to week.

## Candidate under observation

1. The breakout day closes above the prior UTC day's high.
2. The next day sets a higher high and closes below the breakout day's
   close, with at least 15M USDT turnover. Count all such symbols at the
   same UTC close before applying stop or outcome filters.
3. Observe every eligible reversal and separately label days with at
   least five failures. Separately label the higher historical wick group
   using the median from before the failure day. No intersections.
4. Model the next open as a short. Invalidation is the failure high plus
   the greater of 0.35 hourly ATR or 0.15% of the close. Skip risk over
   6%. Model half off at 1.2R, stop to entry, remainder at 2.5R, at most
   72 hours. Use the original simulator with costs, funding and stop first
   on ambiguity. This is a research model with fixed targets, independent
   of the scanner's nearby price wall checks. No orders or alerts.

The 501 historical outcomes match the [prior study](Breakout_Study.md).
These are overlapping observations. Net R sums and exit-ordered drawdowns
assume equal risk per observation without a portfolio exposure limit.

| Single condition | Fills | Dates | Net R | Mean R | Mean R weighting dates equally | Max drawdown R |
|---|---:|---:|---:|---:|---:|---:|
| All | 501 | 142 | 64.96 | +0.130 | −0.077 | 45.91 |
| Five or more failures | 427 | 80 | 94.11 | +0.220 | +0.141 | 39.49 |
| BTC down over 24h | 282 | 74 | 56.17 | +0.199 | −0.025 | 32.32 |
| Trails BTC by ≥2 percentage points over 24h | 149 | 67 | 8.99 | +0.060 | −0.037 | 21.96 |
| Last funding positive | 387 | 112 | 56.18 | +0.145 | −0.103 | 38.83 |
| Contract open interest up over 24h | 199 | 84 | 31.18 | +0.157 | −0.0005 | 17.18 |
| Higher 30-day wick share | 246 | 82 | 65.14 | +0.265 | +0.111 | 27.00 |

## What survived further checks?

* Five or more failures averaged +0.166R per observation at double fees
  and slippage. Removing the best date left +67.41R total. The other 74
  observations averaged −0.394R. Up to 20 eligible observations occurred
  on one date, so market-wide shocks can dominate results.
* Both the five-failure and higher-wick groups made money in three of
  four time blocks, but their first blocks lost 31.35R and 23.02R.
* Resampling active UTC weeks 10,000 times (seed 42), the 99% interval
  for equal-date mean R was −0.140 to +0.450 for five or more failures
  and −0.198 to +0.428 for higher wick share. None of the six lower
  bounds exceeded zero. No candidate reached the predeclared P2 gate.
* A supplemental same-date comparison on 60 dates with both wick
  groups found a +0.046R mean gap. Across different dates, the five
  or more versus fewer failures gap was +0.498R, with a 99% interval
  from −0.014 to +0.956. A broad market decline could explain some of
  that difference. This does not establish causation or a safe sizing rule.

The historical universe excludes unavailable contracts. There is no
adjustment for choosing among multiple hypotheses, liquidity impact,
leverage, or simultaneous portfolio losses. These results are insufficient
to authorize a rule change.

## Reproduce

Run `python backtest.py split --context` in the project venv. The two files
in `bt_trace/context/` give per-event inputs and aggregate results. The
supplemental date comparisons are descriptive checks. No P2 candidate
was run. The plain split remains the production regression check.
