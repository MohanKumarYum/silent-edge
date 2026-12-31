# Silent Edge handoff · 31 December 2026 · Sydney

**Start here on a new session.** For Breakaway, read the
[research handoff](research/RESUME.md) first. It supersedes the overnight
audit instructions below. The 90-day batch finished. The two-year extension
was running at 13:14 AEDT. Check its status before any collection work.
The [pullback study](research/pullback/README.md) found negative net
expectancy across all tested policies and screens. The [structural study](research/structural/README.md)
identified one exploratory downside candidate. Freeze its rules for forward
validation on new data. See the [data layout](research/data/README.md).

Check `git status -sb` and `git log -10 --oneline`
for subsequent work. The owner pushes. No orders, exchange credentials or
trading integration.

## What the owner wants now

Find explosive price breaks promptly, including quiet contracts before
their 24h turnover grows. MAGMA is the motivating case. Avoid making
pullbacks, repeated confirmations, minimum turnover or a volume multiplier
prerequisites for Breakaway. Preserve short, plain-English messages with
entry and stop, no take-profit on these cards. The owner wants prompt
iteration and has already run the old baselines. Read the saved evidence
before repeating research. For a new session, read this, [AUDIT](AUDIT.md),
[README](README.md), [Breakaway](docs/Breakaway.md) and the
[experiment index](docs/Experiments.md). The two original design documents
are historical. The design comparison in AUDIT is complete.

## Keep the systems separate

| Process | Purpose and current policy |
|---|---|
| `live.py` | Core Bybit USDT-perp paper alerts. Shorts only, longs disabled. 4h context and hourly trigger. Keep 70% reclaim setting, existing gates, no daily or open-trade caps. Telegram Take/Ignore logging. |
| `wick_forward.py` | Daily profiles collected by live.py. Running this script directly reads the wick report. Outcomes depend on local history coverage. |
| `shadow.py` | Silent early checkpoints and daily reversal observations in a separate database. Starts on the next normal launch of updated live.py. Direct execution reads the report. |
| `breakaway.py` | Independent UP and DOWN discovery on 5m and 15m closes. No callbacks or position management. Sends 2x Retina PNG cards via `card_render.py` with native Copy Entry / Copy Stop and Bybit chart buttons (falling back to HTML text) plus matching ANSI terminal cards. Running without flags replays a local chart. |
| `card_render.py` | Renders the dark HTML/CSS Breakaway card to a local 2x Retina PNG (~81 KB) via installed headless Chrome with zero extra Python packages. |
| `breakaway_actions.py` | Standalone paper-only action store, notional-capped `qtyStep` sizing, ask/bid drift and stop guards, atomic SQLite CAS transitions, and non-blocking terminal companion. Not wired into `breakaway.py` live scanning. No exchange credentials or live order code. |
| `bt_trace/breakaway/session_audit.py` | Local (gitignored) incremental collector and analyzer. Reads `telegram.db` or `console.db` read-only, fetches closed 1m (`limit=1000`) and daily candles into `bt_trace/breakaway/audit_store.db`, resamples 5m/15m locally, and writes summary CSV and standalone HTML reports. |
| FlowPilot | Sibling charting app and read-only SQLite replay source. Independent repo with pre-existing work. Its application is not required for live Breakaway. |

## Check the actual machine before acting

On this Mac use `cd ~/code/personal/github/silent-edge`, then
`source .venv/bin/activate`. A fresh shell may have no global python.
The remote is `github-personal:MohanKumarYum/silent-edge`. Do not expose
.env, chat identifiers, API tokens, DB contents or private keys.

As of 07:41 Sydney on 31 December 2026:
- `silent-edge.db` had 0 signals and 717,317 gate evaluations through `2026-12-29 22:50 UTC`.
- `bt_trace/breakaway/telegram.db` held 5,189 total events (4,969 with stops) through `2026-12-30 20:40 UTC` (4,444 `printed`, 734 `sent`, 10 `recorded` at `09:55 UTC`, 1 `failed` at `10:30 UTC`). Breakaway ran overnight in `--live --telegram` focus mode.
- `bt_trace/breakaway/audit_store.db` held 432 scored alerts across 267 symbols (`2026-12-29 22:50 UTC` to `2026-12-30 02:20 UTC`), 45,652 1m candles, and 15,934 1d candles from the 30 December 13:21 AEDT audit run.

Sent means the Telegram request succeeded, without proof of device delivery.
Existing processes may predate the latest code. Never infer the loaded
version from Git HEAD. A fresh terminal or ending the assistant session
does not update running Python processes. Logs previously showed extended
clamshell sleep gaps. Keeping the lid closed can interrupt scans even with
`caffeinate -i`.

Safe read-only status checks, from the repo root, when those files exist:

```bash
git status -sb
git log -10 --oneline
source .venv/bin/activate
python shadow.py
python wick_forward.py
sqlite3 -readonly silent-edge.db "select datetime(max(ts)/1000,'unixepoch'),count(*) from gate_evals"
sqlite3 -readonly silent-edge.db "select alert_sent,count(*) from signals group by alert_sent"
sqlite3 -readonly bt_trace/breakaway/telegram.db "select status,count(*),datetime(max(t)/1000,'unixepoch') from events group by status"
sqlite3 -readonly bt_trace/breakaway/telegram.db "select datetime(t/1000,'unixepoch'),json_type(payload,'$.stop') from events order by t desc limit 5"
```

SQLite examples assume the default DB path. The last check distinguishes
missing stop fields from new records with numeric or explicit null stops.
Old alerts are not rewritten. Terminal-only events can be due to focus
routing. A failed delivery is recorded without automatic retry.

**Do not stop, restart or duplicate a running scanner.** These commands
are for the owner when deliberately starting a single instance of each.
They can send real Telegram messages. No test sends without permission.

```bash
caffeinate -i .venv/bin/python live.py
caffeinate -i .venv/bin/python breakaway.py --live --telegram --all-breaks
```

Use separate terminals. Omitting --all-breaks forwards only moves of at
least 2% or breaks through two distinct daily prices. Omitting --telegram
keeps live Breakaway in the terminal. All-breaks still respects the
detector and repeat suppression. It can create substantial alert volume.

## Guardrails and evidence

* Ask before altering production thresholds, setups or filters. For a clear
  bug, reproduce it with a failing test first. Never place trades or add
  order code. Preserve live DBs, scanner processes and user changes.
* Work offline. Do not run a download, ordinary online backtest or refresh
  without explicit permission. The owner's refresh command, only on request,
  is `python backtest.py download 24`. Keep .env, bt_data/, bt_trace/,
  live DBs and virtual environments out of version control.
* One hypothesis at a time. Use `python backtest.py split`. Decide on P1,
  freeze one survivor, confirm on P2 once. Keep only if both hold. Do not
  retune on P2. Prior P2 comparisons and the later five-minute archive
  have already been inspected. Treat them accordingly. Breakaway detection
  and stop arithmetic are verified, profitability is unproven.
* After code changes use the full offline checks below. Expect 177 shorts
  at +0.13R in P1 and 103 at +0.06R in P2 on this cache. Research with
  completed exits uses 176 in P1 because one trade crossed the boundary.
  The ten existing mirror discrepancies are documented. Compare to the
  saved output. The five-minute audit covers only part of the universe.
* Commit explicit paths only. Do not stage private data, temporary SQLite
  journals or unrelated edits. Keep AUDIT updated. If quota is tight,
  finish the current verified unit and record the next step.

```bash
OFFLINE=1 bash run_tests.sh
python audit_lookahead.py
python audit_mirror.py
python audit_live_parity.py 60 60
python audit_fills.py ../ohlc/candle_lab/phase6/5m
python backtest.py split
```

Most recent application check passed offline. Network connectivity was
skipped. Look-ahead matched 9/8/22, mirror unchanged, 13/13 alerts, 18/66
covered fills identical at +9.11R, normal split unchanged. See
[baseline output](docs/results/2026-12-30/split.txt),
[mirror output](docs/results/2026-12-30/mirror.txt) and
[trade identities](docs/results/2026-12-30/baseline.csv).

## What to do next

### Session update · 30-31 December 2026

Three local commits landed after `804cd14`:
- `4a96cc0`: Redesigned Breakaway Telegram HTML and terminal ANSI cards, added an inline Bybit chart URL button, and added `answer_callback`, `edit_markup`, and `edit_message` to `telegram.py`.
- `1ad85d6`: Added `breakaway_actions.py` (paper-only, zero order code) fixing six issues reviewed in an interactive action prototype: `BREAKAWAY_TG_TOKEN` conflict check against `live.py`, notional-capped `Decimal` `qtyStep` sizing (capping tight stops such as `ETHBTCUSDT` to margin times leverage), non-blocking companion terminal CLI, atomic SQLite CAS transitions (`BEGIN IMMEDIATE`), best-ask/best-bid drift and stop guards with HTML-escaped edits, and dynamic 5m/15m timeframes.
- `5631187`: Added `card_render.py` to render the dark HTML/CSS alert card locally as a 2x Retina PNG (~81 KB, ~0.6-0.7s via installed headless Chrome), added `send_photo` with 0.4s pacing and `429 retry_after` retry to `telegram.py`, added native Telegram `copy_text` Entry and Stop buttons alongside the Bybit chart button, and kept automatic fallback to HTML text when rendering is unavailable.

All offline unit tests (`OFFLINE=1 bash run_tests.sh`, including `test_breakaway.py` 13/13, `test_breakaway_actions.py` 12/12, `test_card_render.py` 3/3, `test_alerts.py` 14/14) passed on `5631187`. Restart an existing Breakaway process to load `5631187`; do not stop `live.py`.

#### Breakaway live-ledger session audits (30 December 2026)

Two live-ledger audits ran on `bt_trace/breakaway/telegram.db` using closed 1-minute Bybit candles (`$100` margin at `5x` leverage = `$500` notional, `0.055%` taker fee per side, next 1m open entry, SL winning any same-minute tie, open positions marked to the observation cutoff). Full details are in [AUDIT](AUDIT.md#breakaway-live-ledger-session-audit--30-december-2026) and [Breakaway](docs/Breakaway.md#live-ledger-audit--30-december-2026).

1. **First audit (`n = 175` sent alerts with SL, 127 symbols, `22:50 UTC` Dec 29 to `00:53 UTC` Dec 30, 0 missing bars):**
   - All 175 combined lost under every mechanical exit (`-$254.01` MTM, `-$257.12` at `+1R`, `-$167.93` at `+2%`). The 24 `focus` chase bars (`|move| >= 2%` or `>= 2` distinct daily prices, median SL `4.02%` = `-$20.60`) accounted for `-$256.12` MTM.
   - APRUSDT's three early tight-stop alerts (`09:55`, `10:00`, `10:15` AEDT, SL `1.05%` to `2.37%`) reached `+10.5%` to `+12.9%` MFE without hitting SL (`+$19.50` to `+$30.81` MTM). Its two late wide-stop climax alerts (`10:55` and `11:00` AEDT, SL `5.68%` and `5.35%`) both stopped out (`-$28.92` at 4m and `-$27.27` at 30m after peaking `+2.12%` at 2m, matching the owner's quick scalp near the 7d high and daily Supertrend).
   - Splitting UP (`n = 113`) vs DOWN (`n = 62`) with concentration checks: `UP SL <= 2.5%` (`n = 100`, 77 symbols) made `+$89.00` MTM / `+$72.73` at `+1R` (still `+$11.85` MTM / `+$46.47` at `+1R` excluding APRUSDT; still `+$23.40` at `+1R` excluding both APRUSDT and BARDUSDT). `DOWN` lost `-$180.99` MTM overall; only `7d`/`20d` or `>= 3`-level breakdowns made money on quick `+2%`/`+3%` fixed targets (`+$9.90`/`+$13.63` on `includes 7d` excluding BTWUSDT).

2. **Expanded audit via `bt_trace/breakaway/session_audit.py` (`n = 432` scored alerts, 267 symbols, `22:50 UTC` Dec 29 to `02:21 UTC` Dec 30, 0 missing bars, 1 to 211m observed):**
   - `ALL SCORED` (`n = 432`): `-$602.78` MTM (`focus` `n = 45` lost `-$412.18` MTM, though `51.1%` hit `+2%` for `-$17.34`).
   - `UP multi-day (3d/7d/20d) + SL <= 2.5%` (`n = 26`): `76.9%` hit `+1R`, positive across all seven exits (`+$108.05` MTM, `+$85.70` `+1R`, `+$71.63` `+2%`, `+$110.37` `+3%`, `+$223.19` 5m candle trail, `+$159.98` 15m trail, `+$177.24` BE+15m trail).
   - `UP CONT + SL <= 3%` (`n = 96`): `27.1%` SL hit, `+$52.24` MTM, `+$69.68` 5m trail, `+$72.87` 15m trail, `+$86.16` BE+15m trail.
   - `UP w/ Daily Supertrend` (`n = 67`): `29.9%` SL hit (vs `42.9%` counter-Supertrend) and positive on `+2%` (`+$8.64`), `+3%` (`+$4.15`), and 5m trail (`+$10.60`).
   - `5h`-only breaks were the largest drag on both sides (`UP highest=5h` `-$268.21` MTM; `DOWN highest=5h` `-$303.32` MTM).
   - `DOWN` (`n = 153`): `-$532.61` MTM overall; `highest=20d` (`n = 13`) made `+$24.49` / `+$28.57` / `+$53.57` at `+1R`/`+2%`/`+3%` (losing `-$72.67` on hold); `isolated (cluster <= 3)` (`n = 27`) was near breakeven on fixed TPs (`-$1.61` to `-$0.48`) while `clustered (> 3)` (`n = 126`) lost `-$422.38` MTM.
   - Causal 5m retest-and-hold cue (`146/432` triggered): underperformed immediate entry (`-$60.71` vs `-$18.55` MTM; `-$43.36` vs `-$23.70` at `+2%`).

These results come from a single 3.5-hour window and include recent alerts with short observation windows (1 to 211m). No production thresholds, routing rules, or detector filters were changed.

#### Immediate next steps for the next session

1. **Run the full overnight audit (with owner permission for public Bybit sync):** `telegram.db` now has **4,969 alerts with stops** across roughly 22 hours (through `2026-12-30 20:40 UTC`). Running `.venv/bin/python bt_trace/breakaway/session_audit.py` incrementally fetches only new 1m (`limit=1000`) and daily candles into `bt_trace/breakaway/audit_store.db`.
2. **Add mature-window and regime-split checks before considering any routing change:** Filter to alerts with at least 60m (or 120m) observed, split by BTC regime (`btc_ret_60m_pct > 0` vs `< 0`), check single-symbol and single-hour concentration, and test whether `UP multi-day + SL <= 2.5%`, `UP CONT + SL <= 3%`, `5m` candle trailing, `Daily Supertrend`, and `cluster <= 3` hold across the full 22-hour cycle (including red/down tape).
3. **Evaluate Telegram `focus()` routing only after the 22-hour audit:** Current `focus()` forwards `|move| >= 2%` or `>= 2` distinct daily prices, which sent wide-stop chase candles to Telegram while keeping tighter early multi-day and continuation breaks terminal-only. Ask the owner before altering `focus()` or any threshold.
4. **Monitor frozen daily breadth and wick cohorts separately** (`python shadow.py`, `python wick_forward.py`). Count active dates and matched opportunities without tuning on preliminary returns.
5. **Keep trading integration off unless explicitly approved:** `breakaway_actions.py` is strictly paper-only. Before any live Bybit testnet integration, require a dedicated `BREAKAWAY_TG_TOKEN`, `TG_ALLOWED_USER_IDS`, and explicit owner sign-off.

## Local assets and continuity

The frozen [research archive](docs/results/2026-12-30/README.md) works
without the raw cache. Full reproduction needs the owner's ignored
bt_data/ files. Archive 5m CSVs are in `../ohlc/candle_lab/phase6/5m`
(100 symbols from September 2026). FlowPilot replay reads
`../flowpilot/apps/server/data/flowpilot.sqlite` in read-only mode.
Coverage and timestamps vary by symbol. Its SQLite WAL and companion
files are live state. Never delete them. A new clone has no local DBs,
market cache, secrets or venv. Ask for existing trusted local assets if
needed. Do not silently replace this cache with a different market window.
