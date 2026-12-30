# Silent Edge handoff · 30 December 2026 · Sydney

**Start here on a new session.** Latest application change at this
checkpoint is `c901133`. The research and handoff are committed locally.
Check `git status -sb` and `git log -10 --oneline` for subsequent work.
The owner pushes. No orders, exchange credentials or trading integration.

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
| `breakaway.py` | Independent UP and DOWN discovery on 5m and 15m closes. No callbacks or position management. Stop and quote information added in 2b6db0f. Running this without flags replays a local chart. |
| FlowPilot | Sibling charting app and read-only SQLite replay source. Independent repo with pre-existing work. Its application is not required for live Breakaway. |

## Check the actual machine before acting

On this Mac use `cd ~/code/personal/github/silent-edge`, then
`source .venv/bin/activate`. A fresh shell may have no global python.
The remote is `github-personal:MohanKumarYum/silent-edge`. Do not expose
.env, chat identifiers, API tokens, DB contents or private keys.

As of 09:45 Sydney, the local core signals table contained zero signals.
Breakaway's Telegram ledger showed 79 sent and 141 printed. Sent means
the Telegram request succeeded, without proof of device delivery. No
shadow DB was present at the previous check. Existing processes may
predate the latest code. Never infer the loaded version from Git HEAD.
A fresh terminal or ending the assistant session does not update running
Python processes. Logs showed extended clamshell sleep gaps. Keeping the
lid closed can interrupt scans even with caffeinate -i.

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

### Session update · 30 December 2026

Breakaway Telegram and terminal symbols now link to the Bybit USDT
perpetual chart at the alert's timeframe (5m heads-up, 15m breakout
close). Terminal output includes OSC 8 plus a visible URL. Commit
`c901133` is local and unpushed. Restart an existing Breakaway process to
load it; the assistant did not stop or restart the scanner.

APRUSDT generated a 15m `BREAKOUT CLOSE CONTINUATION` at 00:00 UTC:
reference 0.02600, scan ask 0.02607, stop 0.02461 (5.35% below close,
5.60% below ask), crossed 5h 0.02552 and 20d 0.02585, volume 15.91x
recent median, turnover $2.143M, spread 0.115%. It counted one nearby
prior 15m block. The card did not list 7d among crossed levels, so the
claimed seven-day break was not confirmed by that alert.

The owner proposed a possible 5m continuation cue: price tests the
previous 5m candle low, holds it and moves higher. One screenshot showed
a 5m candle O 0.02600, H 0.02655, L 0.02578, C 0.02611. This is a
hypothesis only, with no strategy change or validation. If investigated,
define the retest and hold without look-ahead and compare outcomes against
the base Breakaway events. The APRUSDT long screenshots also showed an
entry at 0.02542 and a market close at average 0.02631; order history
displayed $2,503.05 and $2,591.49 filled values and $1.03149/$2.85064
fees. This is an owner trade example, not a strategy result.

1. The owner screenshot confirms that Breakaway sent at least one APRUSDT
   15m continuation card with a stop. The latest local commit adds chart
   links to Telegram and terminal output, but the assistant did not restart
   the running process or test a real tap. Restart Breakaway to load those
   links and verify one message when convenient. Do not stop live.py for this.
2. The highest-value new analysis is **Breakaway itself**. Use recorded
   events and complete subsequent candles, group first break vs continuation,
   5m vs 15m and direction. Preserve losers and missing-data counts. Examine
   retests, adverse moves, time to stop, quote delay and clustered alerts.
   No TP convention has been requested. Avoid inventing realised returns.
   Historical ledger rows lack live book snapshots, exact receipt times
   and some older stops. Reconstruct only where data supports it.
3. Monitor the frozen daily breadth and wick cohorts separately. Count
   active dates and matched opportunities. Avoid tuning on preliminary
   returns. No rule change cleared all research screens.
4. Suggested only, not built: startup/health notifications, downtime
   detection, an always-on host, portfolio exposure tests, older histories
   and cross-exchange validation. Ask before external actions or downloads.
   Do not restart a long test campaign just to answer a status question.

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
