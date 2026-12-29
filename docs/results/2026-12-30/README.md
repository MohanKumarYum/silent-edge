# Frozen evidence · 30 December 2026

[Experiment decisions](../../Experiments.md) · [Next session](../../../HANDOFF.md)
· [Supplemental notebooks](../../Research_Methods.md)

Open the [timeframe explorer](breakout_study/report.html) and
[coin behaviour explorer](research/behaviour/explorer.html) from disk
in a browser. Both are self-contained snapshots. GitHub may show source.
Latest means latest complete cached bar. The hourly cache ends 27 December
2026 23:00 UTC, the four-hour series at 20:00 UTC, and the daily series
at 00:00 UTC that day. The separate FlowPilot replay covers later dates.

| Files | Provenance |
|---|---|
| [split](split.txt), [baseline](baseline.csv), [mirror](mirror.txt) | Ordinary split totals, all 280 trade identities and historical mirror discrepancies |
| [funnel](funnel.csv), [reasons](reasons.csv), [groups](groups.csv), [entry review](entry_review.csv), [near misses](period1_near.csv) | P1 trace diagnostics. Larger raw trace and missed-move files remain local. |
| [Short research](research/scenarios.csv) | P1 variants, blocks, rolling results, matched controls, costs and one P2 comparison in confirmation.csv |
| [Behaviour](research/behaviour/tests.csv) | Groups, thresholds, tests, changes, comparisons, misses and observations. Full daily profile matrix remains local. |
| [1h](hourly_breakouts/symbols.csv), [4h](breakout_study/4h/symbols.csv), [daily](breakout_study/24h/symbols.csv) | All symbols, including no-data rows. Each folder also contains latest.csv. |
| [Breakout study](breakout_study/diagnostics.csv) | P1 marks, targets, failed pushes, matched controls, paired returns and structural stop sample |
| [Entry timing](timing/p1_results.csv) | P1 and later archive observations, summaries and paired weekly uncertainty estimates |
| [Pre-alert](early/summary.csv) | Earlier blockers, additional fills and later five-minute archive states, coverage and trades |
| [Context](context/summary.csv) | Six P1 filters and 501 underlying observations |
| [MAGMA](breakaway/MAGMAUSDT-breaks.csv) | FlowPilot replay with stops. Missing turnover and order books were not inferred. |

## Reproduction order

Use the existing cache only. Check commands and dependencies in the
[handoff](../../../HANDOFF.md). Running the full suite below is optional
and can replace local diagnostic CSVs. Preserve any previous work first.
No raw DBs or private delivery logs are included.

```bash
source .venv/bin/activate
python backtest.py split
python backtest.py split --trace
python funnel_report.py
python backtest.py split --research
python backtest.py split --behaviour
python backtest.py split --breakouts
python backtest.py split --context
python backtest.py split --timing
python backtest.py split --early
python breakaway.py --symbol MAGMAUSDT --hours 72
```

These regenerate core outputs under ignored bt_trace/ and leave this
snapshot intact. Some one-off analyses need the supplemental notebook
sources. Do not repeat held-out selection or confirmation on this snapshot.
Historical MAGMA bars may rotate out of the sibling chart cache. For exact
results use the frozen tables. Timestamps are UTC unless labelled Sydney.
Net R fields, percentages and decimal fractions differ by study. See each
study's metric definitions. Summed R across overlapping positions is not
a portfolio return.

Verify file integrity from this directory with `shasum -a 256 -c SHA256SUMS`.
