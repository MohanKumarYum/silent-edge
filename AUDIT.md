# silent-edge audit: status and plan (Dec 2026)

> **Latest Breakaway checkpoint** · [Research handoff, active download and next experiment](research/RESUME.md) · [Continuation study](research/continuation/README.md) · [Pullback study](research/pullback/README.md) · [Structural study](research/structural/README.md)

> **Resume here · 31 Dec 2026** — [Session handoff](HANDOFF.md) · [Experiment decisions](docs/Experiments.md) · [Saved evidence](docs/results/2026-12-30/README.md)
> Use the existing offline cache. Ask before downloading. Earlier plans below are historical where later results supersede them.

> **For the next reviewer.** Before this code existed, the owner and an earlier AI session
> wrote a design (`docs/AlertSystem_Design.md`) and a Phase 1 build spec
> (`docs/AlertSystem_Phase1_Spec.md`). They are earlier thinking, not a description of this
> code. Please review the current code against them: where they match, confirm it; where
> they differ, flag it and discuss with the owner before changing anything. The table under
> "Original design spec vs the code" lists the known differences. Decisions recorded in this
> audit (for example no caps on alerts or open trades, longs off) are newer and take priority.

Hand-off notes for anyone continuing the review. Read with README.md.

## How to check the code

All offline, using the cached data in `bt_data/` (rebuild with `python backtest.py download 24`).

| Command | What it proves |
|---|---|
| `bash run_tests.sh` | Unit tests (needs internet for the last two steps) |
| `python audit_lookahead.py [coins] [cutoffs]` | No signal uses data from after its bar: reruns the scan on data truncated at several cut-offs and compares |
| `python audit_live_parity.py [coins] [days]` | The live scanner produces the same alerts as the backtest for the same bars |
| `python audit_mirror.py [coins] [bars]` | Long and short logic are mirror images on real data |
| `python audit_fills.py <5m folder>` | Hourly trade simulation matches a 5-minute replay |
| `python backtest.py split` | Out-of-sample check: first half vs second half of the cache |
| `python backtest.py 9 --offline` | Repeatable 9-month backtest (window ends at the last cached bar) |

Rule for changes: decide on PERIOD 1 of `split` only, confirm once on PERIOD 2, keep only if it holds.

## Bugs found and fixed

| Area | Bug | Fix / test |
|---|---|---|
| Shorts | Setups run on sign-flipped prices; every price ratio (pullback depth, BB width, stop floor, max stop) flipped direction, so good shorts were rejected | `abs()` on price denominators; `test_a_short_real_prices`, `test_a_short_rejects_deep_bounce` |
| Setup A | Sweep loop overwrote the sweep low with the latest bar's low | keep the lowest sweeping low |
| Setup A | Level being swept included the earliest allowed sweep bar | window excludes the last `reclaim_max_bars + 1` bars; `test_sweep_two_bars_before_reclaim` |
| Setup A | `reclaim_close_top_pct` meant the opposite of its name | now "close in the top X%"; set to 0.70 per split test; `test_reclaim_close_setting` |
| Targets | Every 4H candle high counted as resistance (rejected ~94% of setups) | swing highs only |
| Backtest | Daily regime fed hourly candles | daily candles built from hourly, completed days only |
| Backtest | No warm-up: first ~2 months of every run had no regime | 70-day warm-up (210 days of BTC hourly for daily candles) |
| Backtest | RS compared coins with BTC by bar index, not time (wrong for newer coins) | `btc_upto()` by time; `test_rs_uses_btc_at_same_time` |
| Backtest | No cooldown: one persistent setup counted as several trades | live cooldown rules applied; `test_cooldown_blocks_repeat_alerts` |
| Backtest | Fees only on entry and final exit; funding ignored | fees on every fill, funding at each settlement; `test_costs_fees_on_every_fill_and_funding` |
| Backtest | 6-month window followed the clock, so results drifted run to run | offline window anchored to the last cached bar |
| Backtest | Indicator windows differed from live (101/201 vs 99/199 closed bars; daily EMA from ~70 days vs 199) | shared `live_1h_bars` / `live_4h_bars` / `live_1d_bars` in config, used by both |
| Data | Cache could be reused too short (smoke test poisoned 6-month runs), not atomic, downloaded stocks/ETFs/delisted | `data.py` cache with top-ups, atomic writes, crypto-only universe; `test_data_cache.py` |
| Config | `--set=flag=false` turned a flag on | explicit bool parsing; `test_direction_switches_and_bool_settings` |

Verified with no issues found: look-ahead audit (3 cut-offs, 40 coins, both directions: identical signals), mirror audit (signals match apart from %-of-price rules), 5-minute fill replay (25 trades, 0 ambiguous bars, identical R).

## Strategy findings (split test, Feb 2025 to Dec 2026)

| | Period 1 | Period 2 |
|---|---|---|
| Longs (old reclaim rule) | 186 @ -0.22R | 52 @ -0.08R |
| Shorts (old reclaim rule) | 177 @ +0.13R | 103 @ +0.06R |
| Setup B | 5 @ +1.01R | 3 @ -0.30R |

Current baseline (`python backtest.py split`, shorts only, live-matching windows, commit 0d9a47c):

| | Trades | Win | Avg | Total | Max drawdown | Longest losing streak | Most open at once |
|---|---|---|---|---|---|---|---|
| Period 1 (2025-02-28 to 2026-01-28) | 177 | 55.9% | +0.13R | +22.8R | 22.9R | 9 | 22 |
| Period 2 (2026-01-28 to 2026-12-27) | 103 | 54.4% | +0.06R | +6.2R | 15.2R | 11 | 6 |

Risk is the weak point: drawdowns are as large as a year's profit, and in a market dump up to 22
correlated shorts were open at once. The owner has explicitly declined position caps.

Decisions taken: longs off (`trade_longs = False`), reclaim close top 70%. Setup B left as is (4 shorts in P1 and 1 in P2). Baseline reproduced on 28 Dec 2026 at 3aaf10a.

## Open items (next steps, in order)

0. **Risk sizing: decided, no cap.** The owner takes or skips each alert in Telegram and accepts the drawdowns above; no limit on open trades in code.

1. **Live vs backtest replay: done.** `python audit_live_parity.py [coins] [days]` drives `live.Scanner.scan_once()` hour by hour with a replay client serving cached data as of each scan, and compares every alert with `backtest.scan_signals`. 60 coins, 60 days: 13 signals each side, identical prices and grades: PASS. Cooldowns are disabled in this comparison. Known gap: live requests 1h open interest, the cache has 4h; both sides use 4h in the replay.
2. **Rejection funnel implemented and verified.**
   Run `python backtest.py split --trace`, then `python funnel_report.py`.
   README describes the CSV schemas, denominator, censoring and counterfactual scope.
   Offline tests, lookahead and 60x60 replay passed. Mirror output including all
   10 differences identical to original commit 3aaf10a on the same cache.
   No strategy rule changes. Original analysis brief follows.
   Over two years BTC trended up, crashed and ranged, and many alts pumped and dumped
   while BTC was flat, so the cache has enough variety to see exactly which rule stops
   the bot, for longs and shorts alike.

   *What to record.* For every liquid coin-hour and each direction, the first step that
   rejects it, the metric that failed, its threshold and how close it came, plus context:

   | Stage | Checks (in code order) | Metric to log |
   |---|---|---|
   | Universe / liquidity pre-check | 24h turnover vs floor (weekend x1.5) | turnover, floor |
   | BTC regime | regime state allows the direction | state, 4H/1D trend, 3-bar BTC return |
   | Relative strength | RS required for longs / RW for shorts in some regimes | coin minus BTC 6-bar return |
   | Setup A | 4H trend (close vs EMA50, EMA slope), swing high too recent, pullback depth, pullback bar body, late impulse, sweep below recent low, close back above level, close position in range, reclaim volume, news-size candle, extended from level, stop size, targets / RR | value and threshold for the failing check |
   | Setup B | coil found (range vs ATR), BB-width percentile, ceiling touches, breakout distance, breakout body, breakout volume, news-size candle, resistance wall, stop size, targets / RR | value and threshold |
   | Gates | liquidity (turnover, OI/turnover, derivs/spot, listing age), crowding (sustained funding, OI spike, funding z-score), grade (RR, penalties) | value and threshold |
   | Cooldown | repeat within 6h at similar price, post-loss block | hours since last, price move in ATR |
   | Outcome | trade result | R, TP1 hit, exit reason |

   Context on every row: time, coin, BTC regime, coin 24h and 7d return, ATR as % of price.

   *How (no behaviour change).* Give the detectors and gates an optional `trace` argument
   that records the failing check and its numbers; normal runs pass nothing. Add
   `python backtest.py split --trace` to write `bt_trace/period1.csv` and `period2.csv`.
   Prove behaviour is unchanged by rerunning `audit_lookahead.py`, `audit_mirror.py`,
   `audit_live_parity.py` and the split baseline: signals must be identical.

   *Reports to build from the trace (PERIOD 1 only for decisions):*
   - Funnel per direction: how many coin-hours survive each stage, and where most die.
   - Top rejection reasons per setup and direction, with value distributions.
   - Near misses: candidates that failed one check by less than 10-20% of its threshold,
     and what those trades would have returned (re-simulated with that one check removed).
   - Missed moves: find every large move (for example at least 3x ATR within 24-72h,
     up or down, on liquid coins) and show which step rejected the coin around its start.
     This shows where the bot is blind to the volatility that was there.
   - Taken trades vs rejected candidates by regime (BTC up / down / ranging / alt-only moves).

   *Guardrail.* Change at most one rule at a time, decide on PERIOD 1, confirm once on
   PERIOD 2, and keep only what holds in both. A rule that only helps one period is noise.
3. **Long analysis complete for Period 1.** See findings below. Discuss before any experiment.
4. **Recorded gate examples added.** `python test_gate_snapshots.py` runs
   liquidity, funding/OI and BTC regime checks with embedded cache samples.
   These cover representative cases, not all branches or live ticker parity.
5. **Live plumbing.** Alert and callback fixes below. Fixed: `live.py` now loads `.env` and accepts `TELEGRAM_*` or `TG_*` names (`test_telegram_settings_accept_both_names`). Still open: no live callback invokes mark_stop. The backtest applies post-loss cooldown automatically.
6. **Paper trading.** Paper alerts started Dec 2026 (`caffeinate -i python live.py`); every alert is stored in `silent-edge.db`. Run live alerts with no money for 2-4 weeks and compare every alert with what the backtest says for the same bars. Then trade the smallest size first.

## Original design spec vs the code

`docs/AlertSystem_Design.md` (master design) and `docs/AlertSystem_Phase1_Spec.md` (Phase 1
build spec) were written in an Aside session on 2026-12-27 for a separate always-on scanner.
The Phase 1 spec assumes a Node.js/TypeScript service; silent-edge is Python. Treat the
design as the reference for intent, not as a description of this code. Where a later
decision in this audit differs, the later decision wins (for example: no cap on open
trades or alerts per day, longs off, owner takes or skips each alert).

Gaps between the design and silent-edge today, to review one by one with the split test:

| Area | Design | silent-edge now |
|---|---|---|
| Liquidity gate | $3M 24h turnover + $2M 7-day median, order-book depth within 1% >= max($30k, 5x position), spread <= 0.08%, wake-up lane, OI/turnover vs the coin's own 30-day median | $15M 24h turnover ($22.5M weekends), OI/turnover <= 1.2, no order-book check |
| Universe | denylist of non-crypto, listing age >= 14 days, skip 60-minute funding coins | Bybit `symbolType` crypto filter, listing age >= 30 days |
| Stop | buffer max(0.3x ATR(1H), 0.1%), min 0.6x ATR(1H), max min(2.5x ATR(4H), 8%), round-number nudge | buffer max(0.35x ATR(1H), 0.15%), max 6% |
| Targets | TP1 = nearest 4H swing minus 0.15x ATR(4H), reject if < 1R net; TP2 capped at 1.618 extension, reject if < 2.5R net of 0.16% costs | swing-high TP1 in 1-1.2R, TP2 <= 2.5R, min 2R gross |
| After TP1 | trail stop to last 1H higher low (backtest vs breakeven) | stop to breakeven |
| Sizing | 3% risk of equity, 5x cap, 20% of depth, open-risk cap 6% | none (alerts only) |
| Ranking / caps | score 0-100, fire >= 70, max 2 per scan / 5 per day, cluster and market-wide limits | none; grade A/A+ only (owner decided: no caps) |
| Cooldowns | 24h per symbol, 48h after a stop | 6h unless price moved 1.5x ATR(4H), 12h after a stop |
| Cards / health | "Valid: 2h" line, daily health message 08:00 Sydney, Telegram commands | alert card with Take/Ignore only |
| Near misses | score 60-69 logged to the paper log | offline single-check replay in period1_near.csv, no live score log |

## Known modelling choices (not bugs)

- If one hourly bar touches both stop and target, the stop is assumed first (5m replay found no such case in Sep-Dec 2026).
- Entry at the next bar's open plus 0.05% slippage; taker fee 0.055% on every fill; TP fills without slippage.
- Liquidity floor $15M/day ($22.5M weekends) keeps the bot to roughly 30-60 coins at any time.

## Review of 3aaf10a (28 Dec)

Shared closed-bar indicators, two mirrored setups, public Bybit market data, structural
stops and Telegram decisions match the design in principle. Additional differences:
6-bar BTC return spread instead of beta ranks, no breadth or timed shock mute,
three sustained funding settlements instead of a funding/OI/price conjunction.
A rejects large late impulses and uses a 12-hour reference. B coils on 4H bars
and enters around the breakout close. No macro calendar or book snapshots.
The 30-day listing rule has a high-turnover/low-OI exception.

At review time the short explanation, ticker, Telegram response and callback
checks were incorrect. See fixes below. Still deferred: A+ requires 3R despite
the 2.5R cap, and the forming-watch path requires longs.
No live caller of DB.mark_stop exists. Replay bypasses cooldowns and uses 4H OI.
Owner chose funnel first, then offline strategy experiments and alert fixes.

## Period 1 diagnostic findings (28 Dec 2026)

No rule changes. Diagnostic longs are hypothetical. Live and ordinary split remain
shorts-only. No tuning or long-outcome analysis on Period 2.

### What passed

| Period 1 stage | Long | Short |
|---|---:|---:|
| Symbol-hours after history warm-up, before turnover | 2,903,339 | 2,903,339 |
| Turnover floor | 592,305 | 592,305 |
| History and regime available | 581,380 | 581,380 |
| BTC direction allowed | 470,777 | 568,406 |
| Relative strength / weakness | 426,084 | 368,303 |
| Either setup | 303 | 276 |
| Full liquidity | 216 | 200 |
| Crowding and grade | 216 | 195 |
| After cooldown | 186 | 177 |

The setup stage retains about 0.07% in both directions. A first fails trend
173,242 times for longs. B fails coil range 414,777 times for longs, 358,130
for shorts. Only one long and four shorts from B reached simulation.
Do not infer profitability from that sample. B is tried only if A fails.

The missed-move report has 302,253 long and 330,669 short rejected starts
including partial windows. Among starts with 72 observed bars, 176,977 long
and 181,281 short starts reached 3 hourly ATR within 24h. These are overlapping
observations, often from the same move, and include rejections before full
liquidity checks. They do not count independent opportunities or wins.

### Long losses

* Longs lost 40.77R across 186 trades (-0.219R each), including 30.96R of
  losses before fees and funding. Setup A accounts for 185 of the 186.
  Longs lost in 10 of 11 UTC entry months with trades.
* 111 longs stopped before TP1. 69 stopped in the first four hours, compared
  with 36 of 176 fully observed shorts. TP1 was reached by 74/186 longs and
  96/176 shorts. Among long stops, just 27 first reached +3 ATR from the
  trigger close after the stop within 72 hours. This does not establish that
  a different stop or later entry would help.
* Chop accounted for -24.98R on 45 longs. At 2025-07-22 02:00 UTC, 19 chop
  signals lost 19.65R together and 18 stopped within four hours. Excluding
  that hour still leaves -21.12R overall. Bull lost 6.38R on 67 longs and
  bull_weak lost 9.41R on 74. Excluding all chop still leaves -15.78R.
  No caps added. Hourly clusters make independent-trade assumptions unsafe.
* Signal-level median TP1 distance was 1.77 hourly ATR for longs and 2.49
  for shorts. Longs failing to reach TP1 had a median distance of 2.15 ATR
  versus 1.54 for those reaching it. These are descriptive comparisons.
  Recreate from detector outputs at each trade timestamp using the last 99
  closed hourly and 199 closed four-hour bars, abs(tp1-entry_ref)/atr1.
* Diagnostic replays within 20% of one failed setup threshold did not support
  loosening long A volume (108 extra fills, -18.49R), late impulse (66, -5.58R)
  or pullback depth (22, -5.03R). Short A volume misses also lost (78, -19.54R).
  Extra fills are scenario-specific and cannot be summed across scenarios.

Local files: bt_trace/funnel.csv, reasons.csv, groups.csv, missed_moves.csv,
period1_near.csv and near_summary.csv. A local one-off entry_review.csv contains
the 362 fully observed P1 trade rows and reconstructed target distances.
One short exits after the split. Its outcome is censored in diagnostic reports,
but included in the unchanged reference backtest. This explains 176 vs 177.

### Discussion before any experiment

Keep longs disabled. First proposed experiment, subject to owner approval:
require one closed hour of follow-through for Setup A longs before entry.
Define the confirmation, invalidation and fill timing before testing, then
use a single Period 1 split comparison including costs and losses by entry
hour. Check whether any benefit survives removing the July cluster. Confirm
once on Period 2 only if justified. No threshold or timing edits made.

### Verification record

* Ordinary offline split before vs after edits: identical console output.
  P1 177 shorts +0.13R, P2 103 shorts +0.06R. Traced run matched all 280
  short entry keys (symbol, close timestamp, direction, setup) and all 279
  uncensored exit timestamps and net R values. Downstream gate counts and
  printed short trade summaries match. Trace raw counts include both sides.
* The long trace job started before final cleanup of the shared qualification
  helper and scanned-symbol counter. Its coin count used the actual weekend
  floor (418/436), whereas normal output counts symbols reaching the weekday
  floor (425/442). The committed code preserves the ordinary counter. The
  final code also reproduced the 19-long cluster in a focused 20-symbol replay.
* OFFLINE=1 bash run_tests.sh passed including 4 funnel tests. The two-coin
  offline smoke returned no trades. Live connectivity skipped per offline
  constraint. Lookahead passed all three cutoffs, mirror identical to 3aaf10a
  including 10 known differences, 60x60 parity passed 13/13. Five-minute
  fill audit covered 18 of 66 nine-month trades, same +9.11R, no ambiguous
  bars. No cache refresh, live DB write, scanner restart or remote push.

## Short Setup A pullback-depth experiment (28 Dec 2026)

Owner approved investigating short pullback depth first. Test only
`pullback_max_drawdown_atr=3.0` versus 2.5, the upper edge of the previously
defined 20% near-miss band. No threshold search. Longs remain disabled.
Use the existing offline split runner with a checkpoint between periods.
Equivalent CLI: `python backtest.py split --set=pullback_max_drawdown_atr=3.0`.
Require higher total and mean net R and a positive incremental total excluding
the strongest incremental UTC entry day. For this decision exclude outcomes
after each period end. Review drawdown, concentration and displaced trades.
No config change in the working tree.

**Rejected. Keep 2.5.** The single Period 2 confirmation failed.

| Split | Setting | Trades | Mean R | Net R | Max drawdown | Longest losing streak |
|---|---:|---:|---:|---:|---:|---:|
| P1 | 2.5 | 177 | +0.13 | +22.8 | 22.9R | 9 |
| P1 | 3.0 | 208 | +0.14 | +29.8 | 20.3R | 10 |
| P2 | 2.5 | 103 | +0.06 | +6.2 | 15.2R | 11 |
| P2 | 3.0 | 131 | +0.02 | +2.3 | 19.8R | 10 |

Ordinary split totals above. Excluding the common short exiting after P1,
P1 mean rose from +0.1195R to +0.1357R, +7.06R from 31 additions,
+4.77R excluding the best incremental day. Four AVAX trades accounted for
+5.01R. P2's 28 additions lost 3.90R and increased drawdown by 4.6R.
No baseline trades displaced or changed in either period. Do not retune the
threshold against P2. Experiment only, no code or cache changes.

## Follow-up test plan (28 Dec 2026)

Owner authorised sequential experiments and the previously recommended alert
bug fixes. No live strategy changes. Hold the current shorts-only baseline
fixed for each experiment. Do not combine settings or search P2.

1. Short A late impulse: 3.0 to 3.6 ATR, the same preselected 20% band.
   Run offline split with the pullback experiment's P1 checkpoint and criteria.
   Require higher mean and total net R, plus positive incremental R removing
   the single best incremental day, in both periods.
2. Long A only, offline: compare original gated candidates with one extra
   closed hourly candle. The close must be above the trigger close, with
   neither original stop nor TP1 touched. Retain existing targets and stop.
   Recheck max stop fraction, minimum TP2 R and blended R at confirmation.
   Use the following hourly open with regular costs, chronological cooldowns
   from confirmation, and no fills across a missing hour. Other gates refer
   to the original trigger. Exclude trades exiting beyond each period.
   Require total and average net R to be positive and improve on original
   long A, with positive net excluding the best UTC entry day, before P2.
3. Correct reproducible Telegram and card defects separately from experiments.
   Do not enable a new class of notifications, change grades, introduce
   new cooldown triggers, place orders, restart the paper scanner or push.

### Short A late impulse rejected in P1

`python backtest.py split --set=late_impulse_atr=3.6` via the checkpointed
offline split runner. 244 vs 177 trades, +31.7R vs +22.8R, 54.5% vs 55.9%
wins. Drawdown worsened from 22.9R to 28.9R. Excluding the same boundary
trade in each run, mean rose from +0.1195R to +0.1233R. All existing
trades matched. 67 extra fills added 8.93R, but seven entries at 10:00 UTC
on 10 March 2025 alone added 12.52R. Without that day the increment was
-3.59R. Failed the predeclared concentration test. No P2 run. Keep 3.0.

### Long A follow-through rejected in P1

The existing split windows and scan_signals generated 215 long A candidates
before cooldown. 20 touched stop or TP1 during the confirmation hour, 114
others lacked follow-through, 62 more failed the rechecked risk limits.
19 qualified across 17 UTC entry days. Confirmed trades returned -4.51R,
-0.24R per trade, 42.1% wins, -7.46R without the best day. Original long A
returned -40.35R over 185 trades, -0.22R each with 40.0% wins. Fewer fills
explain the smaller total loss. No P2 run. Longs remain off. The local
research script is saved under ignored bt_trace/long_confirmation.py.

## Alert correctness and recorded gate tests (28 Dec 2026)

Before editing production code, the 12 offline alert tests had 7 failures and
4 errors. The remaining test covers compatibility with older cards. All 12
pass after the fixes. `python test_alerts.py` uses a mocked Telegram client
or mocked requests and an in-memory database.

- Both short explanations now show positive prices and describe the correct
  direction. Mirrored detector calculations, price levels and grades are unchanged.
- The current price is the last ticker in the scan. Price fields use the
  exchange tick when available. Percentages remain relative to the trigger
  close. Decision price is the stored quote at scan time, not a fill price
  or a new quote when the button is pressed.
- Telegram HTTP errors and unsuccessful API responses no longer mark alerts
  as sent. Request errors are sanitised to avoid logging bot URLs. Cooldown
  is still set at signal time. An unsent alert does not auto-retry.
- Only Take/Ignore callbacks in the configured alert chat can log decisions.
  First valid decision wins for each sent signal. No schema migration.
  Chat validation is per chat, not per member of a group.
- `test_gate_snapshots.py` uses recorded BTC closes and three actual turnover/OI
  examples from 10 March 2025, plus 1000BTTUSDT funding and OI from June.
  The BTC fixture is a 60-bar example, not the full production history.

Existing scanner left running on the old code. Changes apply on its next
normal launch. The tests do not contact Telegram, modify the live database,
or exercise real network delivery.

Post-fix verification: OFFLINE=1 bash run_tests.sh passed (connectivity
skipped, two-coin smoke completed with no fills). Lookahead 9/8/22 matches
at the three cutoffs. Mirror output exactly matches 3aaf10a including all
10 known differences. 60-coin 60-day replay 13/13. The unmodified split
settings reproduced identical printed output and all 280 baseline records
(symbol, signal timestamp, direction, setup, exit timestamp, net R).
P1 177 shorts +0.13R mean, P2 103 +0.06R. Five-minute replay covered
18 of 66 trades in the nine-month run, +9.11R on both resolutions with
no ambiguous bars or changes above 0.05R.

## Period 1 diagnostics plan (28 Dec, after 21fc761)

Run a shared offline scan, varying one condition per scenario. Primary checks:
remove individual gates, test the previous 4H map for coincident B triggers,
measure in-trade excursions, compare against same-hour eligible coins, screen
exit choices, then check temporal and cost sensitivity. All comparisons keep
the original 2.5 pullback and 3.0 impulse limits unless explicitly ablated.
An exploratory candidate must raise net total and mean R, avoid higher max
drawdown, improve at least 3 of 4 equal time blocks, and retain a positive
increment excluding the best UTC day. Require at least 30 changed trades
on 20 entry days. Select at most one survivor for a single P2 comparison,
ranked by incremental net R excluding the best day. No P2 tuning. No live
changes. Rules deliberately disabled for diagnosis are not proposals to
remove risk protections in production.

### Candidate locked before confirmation

Of the scenarios passing the P1 screen, lowering turnover from $15M to
$10M ($22.5M to $15M weekends) led on incremental R excluding the best day
(+9.87R), ahead of the confirmed-pivot trail (+2.30R) and holding the
initial stop (+1.81R). Only the $10M floor goes to P2. Run exactly one
standard split with --set=min_turnover_24h_usd=10000000, using the same
comparison screen, no further tuning. Keep production unchanged.

### Research implementation and checks

Run `python backtest.py split --research` from the activated venv.
See [the diagnostic report](docs/Short_Research.md) and README for the
37 rows (baseline, 33 variants and three cost stresses). The optional
research path does not send messages or write to the scanner database.
Only this run's turnover winner received separate P2 confirmation.

- All 176 completed P1 baseline results matched individually, excluding
  the single cross-boundary SANDUSDT fill. The ordinary split reproduced
  the printed baseline plus all 280 trade keys, exit timestamps and net R.
- A targeted eight-day comparison against ten direct scans matched on
  symbol, index, timestamp, setup, entry, stop, targets and grade.
- Offline suite passed, including eight research tests. Connectivity skipped,
  BTC/ETH smoke returned zero fills. Lookahead identical at three cutoffs,
  mirror byte-identical to 3aaf10a (ten known differences), 60×60 replay
  13/13, 5m fills +9.11R on both resolutions for 18 covered trades out of 66.
- Synthetic tests reproduce the simultaneous 4H/1H breakout obstruction
  in both directions. Using the prior map added just one short in P1.
  Any change to the reference window still needs owner review.
- Same-hour comparison points toward selection contributing. Substantial
  timing uncertainty and a weekly resampling interval crossing zero remain.
  Unseen paper data is important given repeated use of the historical split.

### Confirmation failed, retain the $15M / $22.5M floors

Standard split with `--set=min_turnover_24h_usd=10000000` once. P1 printed
226 entries +38.0R including two outcomes after the cutoff. The 224
completed P1 outcomes matched the research variant individually. P2 had
130 trades versus 103, total +7.25R versus +6.22R, drawdown 12.47R versus
15.2R. Mean fell to +0.0558R from +0.0604R. Only one of four blocks
improved. The +1.03R increment became −0.77R without the best day.
29 changed outcomes across 25 days. No retuning or other P2 experiments.
See docs/Short_Research.md and local bt_trace/research/confirmation.csv.
No live scanner restart, strategy changes, cache refresh or push.

## Behaviour study plan (28 Dec, starting at 8dcf372)

Exploration on Period 1 only. Keep strategies and scanner settings unchanged.
For each coin use the UTC midnight at or before the start of the hourly
trigger bar. No trigger or future candles. Rank continuous features against
the contemporary median of coins with at least $15M prior-day turnover,
requiring at least 10 peers including self. Split listing age at 180 days.
Groups are independent comparisons, not intersected. Missing data stays
unknown. No scoring, coin blacklists, threshold search or P2 diagnostics.

Preselected contrasts for isolated P1 replays: 3.0 instead of 2.5 pullback
limit only for high 30-day realised volatility, hold initial stop after TP1
only for high trend efficiency, waive relative weakness only for low absolute
BTC correlation. All other rules unchanged. Require baseline research screen
plus a positive lower endpoint of a 99% paired seven-day resampling interval
for incremental net R, positive increments in each half, and a positive
increment excluding the best coin. Compare against the complementary group.
Treat historical patterns as exploratory even if the screen passes. No
further use of P2 to select or retune these previously investigated rules.

### Behaviour results · 28 December 2026

[Full study](docs/Behaviour_Study.md) covers 121,979 daily profiles and
176 completed P1 shorts across 84 coins. One boundary-crossing trade is
excluded from research only. All 176 baseline exits matched. Reconstructing
110 snapshots from truncated inputs across ten symbols gave identical
features. Reproduce the CSVs with `python backtest.py split --behaviour`
after the research and trace runs in README. The interactive snapshot
`bt_trace/research/behaviour/explorer.html` is local and ignored by Git.

None of the three planned changes passed. Higher-volatility pullbacks
added 4.02R over 12 changed trades, holding the original stop in stronger
trends added 5.43R over 29, and waiving relative weakness for low absolute
BTC correlation added 4.38R over 13. Each 99% interval included losses.
No P2 experiment or live change.

Of 13 comparisons, 30-day wick share stood out. Above the daily median,
89 trades averaged +0.345R. Below it, 87 averaged −0.111R. This exploratory
finding warrants forward paper observation with the definition frozen.
Keep all alerts. Forward tagging has not been enabled.

Offline suite passed with network checks skipped. Look-ahead passed,
mirror output retained the same ten differences, live replay matched
13/13, and the 18 trades with five-minute coverage matched at +9.11R.
The standard split matched all 280 trade identities and outputs
(P1 177 +0.13R, P2 103 +0.06R).

### Forward observation · 28 December 2026

Freeze the [behaviour study](docs/Behaviour_Study.md) wick definition.
Use the UTC midnight at or before the trigger candle's **open**. Require
721 consecutive hourly bars, measure the last 720. High includes equality
with the same-day median among at least ten peers with prior-day turnover
of at least 15M USDT. Require 95% coverage of eligible listed contracts
old enough for the window. This is a data quality check for tagging only.
A collection error retries after 15 minutes. Alerts continue without tags
or with unknown values when necessary.

Precommitted descriptive checkpoint, chosen before any delivered shorts
in the local DB: first chronological prefix meeting 30 classified alerts,
10 distinct coins and 8 distinct ISO weeks **per group**. Use all delivered
shorts with known group in that prefix, independent of Telegram choices.
Report net and mean R overall and by BTC regime. No repeat tuning or
automatic rule promotion. Eight hours is the maximum permitted gap between
funding observations. Shorter missing settlements can still go undetected.

Validation: five unit tests cover continuity, cutoff, peers, public client
arguments, incomplete snapshots, checkpoint and outcome maturity. Cached
collection yielded 496/497 eligible profiles with 31 liquid peers and
53.076% median. Every fifteenth symbol matched the historical calculation.
A temporary SQLite replay of 62 synthetic alerts stopped at signal 60.
The live DB was opened read-only. No scanner restart or data refresh.

Regression checks passed offline (connectivity skipped, smoke zero trades).
Look-ahead passed, mirror output unchanged, live replay matched 13/13.
Five-minute coverage 18/66 with +9.11R on both resolutions. Standard
split output byte-identical to baseline (177 +0.13R, 103 +0.06R).

## Breakout follow-through plan · 30 December 2026

Offline P1 diagnostics only. Compare a failed daily push (new high,
close below breakout close) immediately, then first 4h close below
preceding low within 24h, then first 1h close below preceding low in
the next 4h. Separate long comparisons: daily breakout vs upper wick
at most 10% of range, 4h breakout vs first next-four-hour retest of
the broken high with an hourly close back above. Require $15M trailing
24h turnover at the initial decision, one observation per symbol per
variant per 24h holding window, next open to 24h close. Apply project
fees, slippage and funding. Check 30-day wick share at original trigger
and preceding 20-bar range normalisation. Require positive net average
in both halves, at least three positive quarters, 30 samples on 20 days,
positive excluding best day and coin and at double friction before
considering a separate risk-managed split test. No live or P2 experiment.

### Results

[Full study](docs/Breakout_Study.md). Run `python backtest.py split --breakouts`.
Immediate daily short +0.585% net over 24h, after 4h confirmation +0.193%,
after hourly confirmation −0.579%. All four long means negative. Immediate
shorts below twice the previous 20-day average range warranted an additional
risk check. The 6% cap removed 1,066 of 1,567 observations. Remaining 501
averaged +0.130R per observation but −0.077R per equally weighted entry date.
The narrower group also reversed under equal date weighting. Neither weekly
interval excluded losses. Stop here. No experimental P2 or scanner change.

Five new tests cover bar alignment, strict breakout, confirmation timing,
costs and a later gap incorrectly excluding a complete observation (reproduced
before correction). Offline suite passed, connectivity skipped and smoke zero
trades. Look-ahead 9/8/22 matched. Mirror output byte-identical. Live parity
13/13. Plain split output byte-identical (177 +0.13R, 103 +0.06R).

## Entry delay protocol · 30 December 2026

Fix opportunities at the original closed signal. Compare 0/60/120/240
minutes on P1 hourly history. The separate five-minute archive is entirely
later, so use it once for a descriptive replay at 0/5/15/30/60/120/240
minutes only, never for choosing a delay. Keep original targets, stop,
72h deadline, fills, fees and funding. If TP1 or stop is touched first,
skip with zero R in the opportunity mean. Keep the scanner and daily
failed-push samples separate. Report filled and full-cohort averages,
original-risk and resized-risk results, target distance, excursions and
stop counts. No threshold search, retuning or live implementation.

[Timing results](docs/Entry_Timing.md) · No timing change. All 176 scanner
and 501 daily P1 immediate returns matched. Holding quantity fixed, the
scanner averaged +0.120R immediately vs +0.013R at 4h (73 expired).
Two-hour resizing heavily depended on STRKUSDT. Archive sample 18/63
scanner/daily. Three timing tests passed with the offline suite (connectivity
skipped). Look-ahead passed, mirror unchanged, live parity 13/13, five-minute
fill audit matched 18/66 covered at +9.11R. Both plain split and timing
split printed the identical baseline (P1 177 +0.13R, P2 103 +0.06R).

## Pre-alert protocol · 30 December 2026

Reconstruct the first blocking check at 4h, 2h and 1h before each completed
P1 scanner short. Test a prospective sweep and rejection before volume
confirmation using the existing A detector with only its volume rejection
waived. Preserve other checks and run normal cooldown over the whole
universe before labelling later alerts. Compare to default results and
the prior A volume diagnostic. Separately, on the later five-minute
archive only, apply unchanged gates 30 and 15 minutes before each hourly
close, using the forming candle as observed, actual cumulative volume
and trailing 24h turnover. Compare against the same archive at the hour.
No optimisation on archive results. No changes to live rules.

[Pre-alert results](docs/Pre_Alert.md) · `python backtest.py split --early`.
99/176 lacked the sweep or reclaim an hour earlier. Waiving A volume
added 531 fills, only 29 followed by an alert within four hours, with
total scenario return −5.29R vs +21.04R. On 100 archive symbols, early
30m/15m/close schedules yielded +1.88/+11.14/+10.21R on 6/11/17 fills.
One day supplied 81% of 15m net R. No rule change or P2 tuning.
Two new tests check prefix isolation, gaps and forward labels. All 17
overlapping archive close returns matched. Offline suite passed with
connectivity skipped. Look-ahead 9/8/22, mirror unchanged, live parity
13/13. 5m replay 18/66 covered, both +9.11R. Plain split byte-identical
(P1 177 +0.13R, P2 103 +0.06R).

## Daily reversal context protocol · 30 December 2026

Use P1 only. Reproduce the 501 daily shorts. Test separately (1) at
least five liquid failed pushes on the same UTC close, (2) negative
BTC 24h return, (3) underperformance vs BTC by at least 2 percentage
points, (4) positive last funding, (5) rising contract OI in 24h, and
(6) higher wick share. Count simultaneous failures from completed prices
and turnover before stops, fills and future availability. No intersections,
threshold tuning or P2 selection. Require 30 fills on 20 dates, higher
total and mean R than unfiltered, no deeper drawdown, positive after
dropping best date and symbol and doubling fees/slip, both halves and
three of four blocks positive, and a positive lower 99% weekly resampling
bound for mean active-date R. Unavailable features cannot qualify.

### Results and paper tracking

[Study](docs/Reversal_Context.md) · `python backtest.py split --context`
reproduced all 501 P1 outcomes. Five or more liquid daily failures yielded
427 observations across 80 dates, +0.220R each and +0.141R by date.
High wick share yielded 246 on 82 dates, +0.265R each and +0.111R by
date. All six date-weighted lower bounds included downside. No P2
candidate confirmation and no change to alerts or production rules.

Added independent paper tracking of those two daily cohorts and
30/45/60-minute observations on the next scanner launch. See README
for coverage, separate cooldown and delayed scoring limitations.
`python shadow.py` is read-only. Existing scanner left running.
New tests cover future timestamps, strict failures, incomplete bars,
deduplication, independent phases, settlement and daily collection.
An insufficient-history fixture failed before adding explicit handling
for young instruments. All 501 historical stop-eligible events also
qualified under the forward daily plan. Archived partial candles and
outcomes matched 34/34. Observer-enabled simulated replay with in-memory
storage matched 13/13 alerts on 1,441 hourly scans, 12 shadow records
after independent repeat suppression. Public network paths untested.

Final offline suite passed with connectivity skipped. Look-ahead 9/8/22
matched. Mirror output unchanged. Live replay 13/13. Fill audit matched
18/66 covered at +9.11R. Standard split byte-identical to baseline,
P1 177 +0.13R and P2 103 +0.06R.

## Standalone Breakaway discovery · 30 December 2026

[Operation and assumptions](docs/Breakaway.md). Separate process for
public price-break observations, no modification to live.py, trading
rules or core DB. Breakaway has no hard turnover or volume requirement.
Replay from FlowPilot and a simulated incremental public feed both found
MAGMA at 0.2174 and 0.2463 on 27 December and 1.2012 on 29 December.
A downside heads-up at 0.1972 reversed. The initial two-hour repeat
filter missed the later 1.2012 break. Added a failing fresh-level test
and permitted a higher resistance or lower support break after an hour.
This example informed the detector. No profitability claim.

Seven tests passed. Mock Telegram routing verified both destinations.
No live Bybit requests, Telegram deliveries or new running process.
Offline suite passed, connectivity skipped. Look-ahead passed and
mirror identical. Live parity 13/13. Fill replay 18/66 covered with
+9.11R on both resolutions. Standard split byte-identical to baseline
(P1 177 +0.13R, P2 103 +0.06R).

## Breakaway entry and stop cards · 30 December 2026

Added the candle close, side-specific quote, buffered signal-candle stop,
both price distances and warnings. See docs/Breakaway.md for calculations.
No target, order handling, scanner restart or change to qualification.
The stop is informational and its trading performance is untested.

Four new tests initially failed on the missing fields and now pass
(11 Breakaway tests total). Across 4,044 cached candle closes, all 131
emitted events matched the previous version's original fields and focus
routing. Simulated feed and mock delivery passed. No real sends.
Offline suite passed with connectivity skipped. Look-ahead passed, mirror
unchanged, live replay 13/13. Five-minute audit matched 18/66 covered at
+9.11R. Plain split byte-identical (P1 177 +0.13R, P2 103 +0.06R).

## Continuity checkpoint · 30 December 2026

[Handoff](HANDOFF.md) supersedes the initial review queue. Design review,
funnel, missed moves and long diagnosis have been completed. Six application
commits after 1d9c3b8 are 4504cdf, 4ba499d, 7fc1ef2, dd658d9, 33a5b04 and
2b6db0f. See the [decision index](docs/Experiments.md), [frozen outputs](docs/results/2026-12-30/README.md)
and [supplemental analysis source](docs/Research_Methods.md). Documentation
and evidence only. No live settings, credentials, cache or scanner changes.

## Breakaway Bybit chart links · 30 December 2026

Telegram Breakaway cards now render the symbol as a Bybit USDT perpetual
chart link. The URL interval follows the event candle (`5` for heads-up,
`15` for breakout close). Symbols and URL attributes are HTML escaped for
Telegram's HTML parse mode. Terminal cards use OSC 8 on the symbol and also
print the URL for terminals without OSC 8 support. No detection,
routing, stop or other alert fields changed. The focused test asserts both
timeframe links in both output modes. An already-running scanner
must be restarted to load this formatting change. `OFFLINE=1 bash run_tests.sh`
and `python audit_lookahead.py` passed. `python audit_mirror.py` reproduced
the saved 10 known differences byte-for-byte. `python audit_live_parity.py
60 60` passed with 13/13. `python backtest.py split` reproduced the baseline:
P1 177 shorts at +0.13R, P2 103 at +0.06R.

The owner-provided APRUSDT alert and the untested 5m prior-low retest
hypothesis from this session are recorded in [Breakaway](docs/Breakaway.md)
and the [handoff](HANDOFF.md). They are observations only; no strategy
rule or threshold changed.

## Breakaway live-ledger session audit · 30 December 2026

Built a local incremental collector and analyzer at gitignored
`bt_trace/breakaway/session_audit.py` writing to
`bt_trace/breakaway/audit_store.db` (read-only on `telegram.db` and
`console.db`; zero writes to `silent-edge.db` or `bt_data/`). It fetches
closed 1-minute Bybit candles (`limit=1000`, 16.6 hours per request) and
60 closed UTC daily candles per alerted symbol plus `BTCUSDT`, resamples
complete 5m and 15m bars locally, and scores every alert with a recorded
stop on `$100` margin at `5x` leverage (`$500` notional, `0.055%` taker
fee per side, next 1m bar open entry, SL winning any same-minute tie,
open positions marked to the latest closed 1m bar). Six offline unit
tests verified fee math, aligned resampling and gap rejection,
SL-wins-ties sequencing, Wilder Supertrend(10,3) flips, candle trailing
stops with breakeven ratcheting, and causal 5m retest-and-hold entries.

Two snapshots ran on 30 December 2026:

1. **Initial 95-minute window (`n = 175` sent alerts with SL, 127 symbols,
   `22:50 UTC` Dec 29 to `00:53 UTC` Dec 30, 0 missing bars, 28 to 123m
   observed):**
   - Combined portfolio lost under all tested mechanical exits: `-$254.01`
     MTM (`38.9%` SL hit), `-$144.88` 5m hold, `-$187.13` 15m hold,
     `-$257.12` `+1R`, `-$167.93` `+2%`, `-$234.53` `+3%`.
   - The 24 `focus` alerts (`|move| >= 2%` or `>= 2` distinct daily prices,
     median SL `4.02%` = `-$20.60`) lost `-$256.12` MTM (more than the
     entire 175-alert net loss).
   - APRUSDT's three early tight-stop alerts (`09:55`, `10:00`, `10:15`
     AEDT, SL `1.05%` to `2.37%`) reached `+10.52%` to `+12.93%` MFE
     without stopping out (`+$19.50` to `+$30.81` MTM). Its two late
     wide-stop alerts (`10:55`, `11:00` AEDT, SL `5.68%` and `5.35%`)
     stopped out at 4m (`-$28.92`) and 30m (`-$27.27`, after peaking
     `+2.12%` at 2m).
   - UP (`n = 113`, 83 symbols): `-$73.02` MTM overall, but `SL <= 2.5%`
     (`n = 100`, 77 symbols) made `+$89.00` MTM, `+$72.73` `+1R`,
     `+$28.15` `+2%`, `+$57.39` `+3%`. Excluding APRUSDT (`n = 97`),
     `SL <= 2.5%` stayed positive on MTM (`+$11.85`), `+1R` (`+$46.47`),
     and `+3%` (`+$14.07`); excluding both APRUSDT and BARDUSDT (`n = 94`),
     `+1R` remained `+$23.40` (`46.8%` hit `+1R` vs `33.0%` SL).
   - DOWN (`n = 62`, 49 symbols): `-$180.99` MTM overall (`50.0%` SL hit,
     `14.5%` `+1R`). `includes 20d` (`n = 6`) made `+$51.94` MTM (driven
     by BTWUSDT `+$62.72`; `-$10.78` ex-BTW). `includes 7d` (`n = 10`) and
     `>= 3 levels` (`n = 12`) remained positive on quick `+2%`/`+3%` fixed
     targets even excluding BTWUSDT (`+$9.90`/`+$13.63` and `+$6.73`/`+$10.46`).

2. **Expanded 3.5-hour window (`n = 432` scored alerts across both `sent`
   and `printed`, 267 symbols, `22:50 UTC` Dec 29 to `02:21 UTC` Dec 30,
   0 missing bars, 1 to 211m observed):**
   - `ALL SCORED` (`n = 432`): `-$602.78` MTM, `-$573.03` `+1R`,
     `-$279.73` `+2%`, `-$361.38` 5m trail. `focus` (`n = 45`) lost
     `-$412.18` MTM (`51.1%` hit `+2%` for `-$17.34`).
   - `UP multi-day (3d/7d/20d) + SL <= 2.5%` (`n = 26`): `76.9%` hit
     `+1R`, `38.5%` hit `+2%`, positive on all seven exits (`+$108.05`
     MTM, `+$85.70` `+1R`, `+$71.63` `+2%`, `+$110.37` `+3%`, `+$223.19`
     5m candle trail, `+$159.98` 15m trail, `+$177.24` BE+15m trail).
   - `UP CONT + SL <= 3%` (`n = 96`): `27.1%` SL hit, `+$52.24` MTM,
     `+$69.68` 5m trail, `+$72.87` 15m trail, `+$86.16` BE+15m trail.
   - `UP w/ Daily Supertrend` (`n = 67`): `29.9%` SL hit (vs `42.9%`
     counter-Supertrend), positive on `+2%` (`+$8.64`), `+3%` (`+$4.15`),
     and 5m trail (`+$10.60`).
   - `5h`-only breaks caused most losses on both sides (`UP highest=5h`
     `n = 117`, `-$268.21` MTM; `DOWN highest=5h` `n = 68`, `-$303.32`
     MTM).
   - `DOWN` (`n = 153`): `-$532.61` MTM; `highest=20d` (`n = 13`) made
     `+$24.49` / `+$28.57` / `+$53.57` on `+1R`/`+2%`/`+3%` (losing
     `-$72.67` MTM on hold). `isolated (cluster <= 3)` (`n = 27`) was
     near breakeven on fixed TPs (`-$1.61` to `-$0.48`) while
     `clustered (> 3)` (`n = 126`) lost `-$422.38` MTM.
   - Causal 5m retest-and-hold cue (`146/432` triggered): `39.7%` SL hit,
     `-$60.71` MTM vs `-$18.55` immediate entry on the same 146 events
     (`-$43.36` vs `-$23.70` at `+2%`).

Limitations: single 3.5-hour live window, mixed observation lengths down
to 1 minute for the newest alerts, and no live order-book slippage model
beyond the next 1m open and taker fee. No production thresholds or
routing rules changed. As of `2026-12-30 20:40 UTC`, `telegram.db` holds
4,969 alerts with stops ready for a full 22-hour audit on owner approval.

## Breakaway card rendering, PNG delivery and paper action safety · 30 December 2026

Three commits updated presentation and built a paper-only action module
without touching detection, stop math, `live.py`, or adding live trading
code:

- `4a96cc0`: Redesigned `breakaway.py` Telegram HTML and terminal ANSI
  cards with Sydney AEDT plus UTC timestamps, compact dollar formatting,
  consolidated warning flags, and an inline Bybit chart URL button. Added
  `answer_callback`, `edit_markup`, and `edit_message` to `telegram.py`.
- `1ad85d6`: Added standalone `breakaway_actions.py` and
  `test_breakaway_actions.py` (12 tests, added to `run_tests.sh`)
  addressing six issues found in an owner-supplied action prototype:
  dedicated `BREAKAWAY_TG_TOKEN` check preventing Telegram `409 Conflict`
  with `live.py`, fail-closed `TG_ALLOWED_USER_IDS`, notional-capped
  `Decimal` `qtyStep` sizing preventing tight-stop notional blowups,
  non-blocking companion CLI sharing SQLite WAL storage, atomic
  `BEGIN IMMEDIATE` CAS state transitions verified under an 8-thread
  race, live ask/bid drift and stop guards with HTML-escaped status
  edits, and dynamic 5m/15m timeframes. Paper-only; not wired into
  `breakaway.py` live scanning.
- `5631187`: Added `card_render.py` and `test_card_render.py` (3 tests,
  added to `run_tests.sh`) to render the owner's dark HTML/CSS alert card
  to a 2x Retina PNG locally via installed headless Chrome (~81 to 82 KB,
  ~0.6 to 0.7s, isolated temp profile, serialized with a lock). Added
  `send_photo` to `telegram.py` with 0.4s pacing, single `429 retry_after`
  retry, and bot-token redaction. Updated `breakaway.py` `notify()` to
  send the PNG card with a 1-line HTML lock-screen caption and a 2-row
  inline keyboard (`Copy Entry` and `Copy Stop` via Telegram `copy_text`
  plus `Open 5m/15m Bybit chart`), falling back to the HTML text card if
  rendering fails or Chrome is unavailable. Aligned terminal ANSI cards
  with risk and bid/ask depth bars.

`OFFLINE=1 bash run_tests.sh` passed on `5631187` (14/14 in
`test_alerts.py`, 13/13 in `test_breakaway.py`, 12/12 in
`test_breakaway_actions.py`, 3/3 in `test_card_render.py`). No live
scanner was restarted automatically.

## Breakaway continuation and portfolio checkpoint · 31 December 2026

The 90-day batch finished with 303 missing one-minute slots. The two-year
extension was in progress at 11:59 AEDT. See the [resume guide](research/RESUME.md)
for writer status, local commands and offline boundaries. No production
scanner, routing or trading settings changed.

Across 137,790 chronological test entries, the three-slot no-retrace model
admitted 2,563 trades and lost $0.602 per hold. The ATR trail lost $0.442.
Its paired advantage was uncertain. In the liquidity-screened follow-up,
462 of 832 +2% successes crossed back through the level in an earlier
minute than the target. A tiny retrace also occurred on MAGMA. This prompted a
causal 1–3 minute pullback study. The [full report](research/continuation/README.md)
and experiment run 1 in audit_store.db preserve the evidence and limitations.

The pullback study found negative net expectancy across all policies and
screens. The structural study found no unconditional edge. Its exploratory
20-day downside candidate with a BTC filter and structural stop needs
forward validation under frozen rules. See the [structural report](research/structural/README.md)
for the cutoff and sample requirements.
