# silent-edge — Bybit perp alert system

> **Resume here · 30 Dec 2026** — [Session handoff](HANDOFF.md) · [Experiment decisions](docs/Experiments.md) · [Saved evidence](docs/results/2026-12-30/README.md)
> Use the existing offline cache. Ask before downloading. Earlier plans below are historical where later results supersede them.

## Setup
    cp .env.example .env       # then fill in TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID
    pip install -r requirements.txt

live.py reads .env itself. TG_TOKEN / TG_ALERTS / TG_WATCH also work; the watch chat
falls back to the alerts chat.

## Test order (run first!)
    bash run_tests.sh

## Live
    python live.py

## Backtest data (download once, reuse)
    python backtest.py download 12      # fill bt_data/ for 12 months (~10-15 min first time)
    python backtest.py download 12      # rerun any time: only new bars are fetched; safe to stop and resume

Only crypto USDT perpetuals that are trading now are downloaded. Bybit's stock, ETF,
commodity and forex perps and delisted coins are left out, and any cached files for them
are deleted on the next download. bt_data/ keeps 1h and 4h candles, funding and open
interest per symbol; later runs only fetch bars newer than the cache, or older ones if you
ask for more months.

## Backtest
    python backtest.py 6                # top up the cache, then backtest 6 months
    python backtest.py 6 --offline      # backtest from bt_data/ only, no network
    python backtest.py split            # out-of-sample test: first half vs second half of bt_data/
    python backtest.py split --set=trade_longs=true             # same, with one setting changed

Longs are switched off by default (trade_longs in config.py) because they lost money in
both halves of the split test; only short setups are alerted and backtested.

## Testing changes without fooling yourself
Decide on a change using PERIOD 1 of `python backtest.py split` only, then check it once
on PERIOD 2 without further tweaks. Keep it only if it also holds in PERIOD 2.
Checks: `bash run_tests.sh`, `python audit_mirror.py` (long/short symmetry on real data),
`python audit_fills.py <5m folder>` (replays trades on 5-minute candles).

## Offline rejection analysis

    source .venv/bin/activate
    OFFLINE=1 bash run_tests.sh
    python backtest.py split --trace
    python funnel_report.py

The offline test mode skips the external connectivity test and runs the smoke test
against the existing cache. The trace evaluates both directions in isolation. Only
configured directions enter the printed trade totals. No Telegram or live database
access is needed. Files under ignored bt_trace/ are replaced on each run. Wait for
split to finish before generating reports.

* period1.csv and period2.csv contain one row per turnover-qualified symbol, hour
  and direction. The earlier turnover failures are in periodN_floor.csv once per
  symbol-hour, shared by both directions. Windows use UTC close times in milliseconds.
  Universe exclusions and hours before warm-up are outside the denominator.
* stage records the terminal decision in **backtest** order. A takes priority,
  B runs only when A fails. For dual failures read both a_check and b_check.
  The unprefixed check is the final failed comparison. op is the passing operator,
  gap is absolute distance, gap_fraction divides by the absolute threshold
  (blank for zero). Short price comparisons use signed, mirrored detector prices.
  return24, return7d, rs_diff and btc_return12 are fractions, atr_pct is percent.
  Blank data means unavailable or unevaluated. Full liquidity checks follow setup
  detection, so turnover-qualified hours need not pass OI or listing rules.
* funnel.csv counts surviving hours. reasons.csv summarises rejection distributions.
  groups.csv compares simulated fills and rejects by regime, with a separate
  flat-BTC subset (non-BTC symbols, absolute BTC 12h move below 1%).
  These are model trades, not Telegram decisions.
* missed_moves.csv lists every rejected start reaching 3 hourly ATR in its direction
  within 72 hours from the signal close. hit3_hours gives first touch, mfe24/48/72
  give maximum favourable excursion in ATR. Starts overlap. A touch doesn't
  establish a tradable entry or a win. observed counts available future bars.
  Compare full windows only. Outcomes crossing the split are censored in reports.
* period1_near.csv replays setup misses within 20% of a nonzero numeric threshold.
  One check is waived per scenario, all subsequent gates and cooldowns remain.
  Only candidates passing remaining gates appear. Price-level trend, slope,
  reclaim and invalid target ordering are excluded. The minimum coil length is
  used for a range miss. near_summary.csv describes extra simulated fills, not
  the net change to a portfolio. No replay alters the ordinary signal list.

Use only Period 1 for investigation. Period 2 has no near-miss replay or tuning reports.

## Period 1 short research

    source .venv/bin/activate
    python backtest.py split --research

This opt-in command uses only cached data. It runs the short baseline and
single-change comparisons for the first split window. No Telegram, live
database, changes to defaults or Period 2 strategy evaluation are involved.
Reports are regenerated under ignored `bt_trace/research/`.

- `p1_candidates.jsonl` stores pre-cooldown baseline signals and changes.
  Shared detection saves repeated scans. A setup variant replays its first
  failed check and still has to pass every remaining check. Setup A keeps
  priority over B. The scanner tests turnover down to $10M, not zero.
  Each scenario gets an independent cooldown and cost simulation.
- `scenarios.csv` compares filled trades that exited by the split. Positive
  deltas mean gains versus baseline. Columns delta_q1 through delta_q4 use
  four equal periods by signal time. Changed days count UTC entry dates.
  The screen and limitations are in AUDIT.md. `trades.csv` is the trade ledger.
- `B_prior_map` uses the last four-hour map already closed at the beginning
  of the trigger hour. `B_min_6` permits 6–20 four-hour candles.
  `B_without_coil_range` uses 12 bars if no standard coil fits. Removing A's
  sweep condition uses the extreme across the three candidate bars for the
  stop. It can include candles with no sweep. A volume waiver retains the
  requirement for a valid positive volume ratio.
- `excursions.csv` measures favourable and adverse extremes in initial R.
  Complete bars exclude the exit hour. Including it can count prices after
  the exit. Neither metric recovers the intrabar sequence.
- Exit scenarios vary one of the first-target fraction, holding deadline,
  or post-TP1 stop policy. The swing trail uses a pivot with two closed bars
  on either side, ratchets only tighter and starts from the original stop.
  Fee and slippage stress rows are sensitivity checks only.
- `benchmark.csv` and `matched.csv` compare the same short stop percentage
  and target multiples on alternative eligible coin-hours. Controls preserve
  the turnover, listing, OI, funding, BTC regime and relative weakness gates.
  They do not require a setup or simulate a portfolio cooldown. Compare
  different coins at the same hour, then the same coin in the same 30-day
  block, with and without exact BTC state matching. Require 72 hours of
  follow-up. Exclude actual selected coin-hours. Draw one peer per trade
  independently with replacement in each of 2,000 seeded simulations.
  Matched subsets can differ. Ranges describe the controls, not confidence
  intervals for future earnings.
- `blocks.csv` and `rolling.csv` describe fixed rules over four time blocks
  and overlapping 60-day windows stepped by 30 days. There is no refitting.
  Rolling windows require entry and exit inside the window. `robustness.csv`
  includes 5,000 seeded resamples of contiguous seven-day groups with
  replacement, including quiet groups, and concentration checks.

## Behaviour profiles and conditional replays

Run `python backtest.py split --behaviour` from the activated venv. This
offline command needs `split --trace` and `split --research` outputs from
the same cache. It checks the candidate times, prices and completed P1
baseline trades against the saved ledger. Use a fresh pair of outputs after
any cache or strategy change. No live defaults or Telegram messages change.

Files under `bt_trace/research/behaviour/`:

- `daily.csv` contains one row per symbol at each UTC midnight with a closed
  hour available. `thresholds.csv` contains that day's reference medians.
  The signal uses the last midnight at or before the **opening** of its
  trigger candle. Example: a 00:00 UTC close uses the previous day's 00:00
  snapshot. Profiles can be nearly 24 hours old. Short histories or missing
  features stay unknown. Returns, ratios and wick shares are fractions.
- `entries.csv` records the original completed P1 short outcomes and their
  groups. `groups.csv` compares each characteristic separately. High means
  at least the daily median among symbols with $15M prior-day turnover
  and the feature present (minimum 10). Age is split at 180 days.
- `tests.csv` compares each preselected conditional replay with the same
  baseline, and tests the complementary group separately. Each run starts
  with the original pre-cooldown queue and replays cooldowns chronologically.
  Unknown feature values retain the original rule. `changes.csv` includes
  displaced trades and any downstream differences, even outside the group.
  `lower99` and `upper99` are percentiles of 10,000 paired resamples of
  seven-day blocks, in incremental total R. Quiet weeks are included.
- `missed.csv` groups rejected short coin-hours by stage and behaviour.
  It requires 72 observed bars. A drop of three hourly ATR from the trigger
  close is a movement label. Starts overlap and are not simulated profits.

Feature definitions are in [the behaviour report](docs/Behaviour_Study.md).
No new rule is enabled by running the report.

`comparisons.csv` reports the baseline high-minus-low differences with
weekly resampling, within-symbol and simultaneous-entry comparisons, and
differences after subtracting the matched controls from `split --research`.
It is descriptive and does not select strategies.

### Forward wick study

On the next normal start of `caffeinate -i python live.py`, a background
thread collects one public Bybit hourly history per eligible USDT perpetual
(roughly 500 requests daily, spaced at least 250 ms apart). It runs at
startup and shortly after UTC midnight. It can also fetch yesterday's
snapshot during the first UTC hour. Daily files under `bt_trace/forward/`
are reused after restarts. This does not refresh `bt_data/`.

Each signal's existing SQLite snapshot includes `wick_v1` with the trigger
close, UTC cutoff, wick share, median, peer count and group. Missing
coverage, including during startup, gives unknown. No retrospective
classification. No effect on selection, Telegram cards or decisions.

Run `python wick_forward.py` from the project venv for offline status.
It reads DB_PATH (default silent-edge.db) in read-only mode. No scanner
restart is needed to read a report. An already running older scanner
continues to log untagged signals until its next normal restart.

The first checkpoint ends when **each** group has at least 30 delivered
short alerts across 10 symbols and 8 UTC ISO weeks. The report counts
unknown and older untagged alerts separately. It withholds returns until
all enrolled alerts have model outcomes. Scoring needs a manually updated
offline cache covering 72 closed hours from each trigger and funding
settlements bracketing that period. Missing data or invalid model entries
can leave the report pending indefinitely. No automatic download.

Results use the backtest model, including costs and the opening price of
the hour following the trigger candle. This price can precede actual
Telegram delivery. The report includes ignored alerts and excludes
undelivered ones. It measures model returns, independent of user fills.

### Breakout timing research

Run `python backtest.py split --breakouts` offline to compare seven Period 1
entry variants with 24-hour marks. See [methods and results](docs/Breakout_Study.md).

### Forward research and daily market context

Run `python backtest.py split --context` offline for the
[daily reversal study](docs/Reversal_Context.md). Run `python shadow.py`
to read local forward observation counts. Both commands are independent
of Telegram decisions.

The next normal launch of `caffeinate -i python live.py` starts the paper
observer. An existing process continues running its original code.
The observer writes only to `bt_trace/forward/shadow-v1.db` and reads
public Bybit data. It does not refresh backtest history. The daily
collector saves additional reversal plans alongside wick snapshots.

* At minutes 30, 45 and 00, use the first scan starting within two
  minutes of the boundary. Reuse live eligibility and closed 4h data.
  For each eligible symbol, a separate worker requests closed five-minute
  bars for the partial hour at 30 and 45. The close uses scanner candles.
  Each schedule has independent repeat suppression. There is no simulated
  post-loss cooldown before delayed scoring. These observations are
  separate from delivered alerts and never suppress them.
* The report compares only hours with all three scans and no recorded
  input errors. It counts early-only, close-only and matching symbols.
  Signal gates use scanner-time ticker, funding and open interest inputs
  which can lag the candle boundary. Fills at the boundary are hypothetical.
* Daily observations use the UTC close. The worker records the new day's
  snapshot only in the first 30 minutes after midnight UTC. Older snapshots
  without plans are skipped. Young listings can contribute to breadth after
  three days, need 21 full days for a paper observation, and can have unknown
  wick history. Wick collection retains its 95% coverage check. Incomplete
  coverage can undercount failures. Missing younger listing history skips
  that day's plans without disabling wick classification.
* After 80 hours the worker requests public candles and funding for each
  observation, with retries for incomplete outcomes. Hourly bars score daily
  reversals and five-minute bars score intrahour observations. Missing bars,
  unbracketed funding, funding gaps over eight hours or invalid entries can
  leave observations pending. Returns appear per group after 30 scored
  observations on 20 UTC dates. Treat these summaries as monitoring only.
  No automatic changes to trading rules are made.

### Breakaway scanner

[Breakaway](docs/Breakaway.md) monitors upside and downside price breaks
independently of live.py. Replay the local FlowPilot chart with
`.venv/bin/python breakaway.py`. Use `--live` for terminal-only monitoring.
Telegram delivery requires an explicit `--telegram` flag.
