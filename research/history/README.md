# Shared market research database

Use the existing **bt_trace/breakaway/audit_store.db** inside silent-edge. One SQLite file serves all projects. Connect read-only to its real path. Leave the WAL and SHM sidecars with SQLite. Do not copy the DB file while a writer is active. No other project has to migrate its code or own a copy.

From any sibling project:

```python
from pathlib import Path
from contextlib import closing
import sys
sys.path.insert(0,str(Path.home()/'code/personal/github/silent-edge/research/history'))
import reader

with closing(reader.connect()) as db:
    bars = list(reader.candles(db, 'BTCUSDT', 1, 1798664400000, 1798668000000))
    print(len(bars), dict(bars[-1]))
```

For other languages use the resolved SQLite URI with `?mode=ro`. Never use immutable mode during downloads. UTC integer milliseconds denote the open of a candle. A bar is eligible only after ts + minutes × 60000. Use [start, end) bounds. Default reader rejects missing bars and future time windows. For a partial export use strict=False explicitly. Venue defaults to bybit. No implicit conversion between venues, timeframes or test environments. The reader queries stored intervals. Resample only complete, aligned minute blocks when deriving additional timeframes.

## Inventory

* `research_candles` and `research_funding` are shared SQL views. The original exchange cache wins over overlapping imported bars and rates. Filter by venue, symbol, minutes (bars only) and ts. `candles_1m`, `candles_1d`, `funding_rates` and `open_interest` are directly indexed Bybit data. OI is the API openInterest value, with 15-minute sampling. Funding is the decimal event rate. Do not treat future settlement or unverified publication times as known at a signal.
* `instruments` preserves the V5 snapshot including metadata and launch/delivery dates. Universe follows the repo's USDT linear crypto filter for active symbols plus returned closed instruments delivered within 180 days. A current snapshot cannot establish complete historical membership. Check for recycled symbols, truncated listings and unavailable closed histories.
* `imported_candles`, `imported_funding` retain sibling data separately from the exchange fetch. Bybit Candle Lab 5m/15m and Phase 8 four-venue 4h archives, plus trading-quant-bot cached 15m/1h/4h/daily series. Unlabelled multi-exchange caches use quant-unverified and testnet uses bybit-testnet. Some archives lack volume or turnover. Missing values remain NULL. Some dashboard snapshots can end mid-candle. Don't assume their last bar is final. Where material, check against official bars before research use.
* `source_files` stores SHA-256 of decompressed contents and import counts. `source_locations` maps relative paths including archive members to source IDs. Identical content within the same series is loaded once. For local overlaps first accepted rows remain in place. `source_variants` retains differing values keyed by subsequent source_id and timestamp, including differences in field availability. For bars values_json is [open,high,low,close,volume,turnover]. Sources are untouched. The initial import had 6,600 Bybit variants, 6,578 with matching OHLC, and 14 testnet/unverified variants.
* `research_artifacts` holds legacy result files, catalogs and research outputs compressed with zlib. Join source_id to source_locations to find files. Read with zlib.decompress, never execute archive contents. `observed_signals` contains selected radar, observation triggers and demo journal fields. Outcomes are labels only. Credentials, account balances, live settings, raw order records, private execution logs and unrelated application databases are out of scope.
* `alert_metrics` remains the scored live-ledger snapshot. Historical alerts, market regimes, features and experiment tables are reserved for future replay. They are not populated by a download. The original 22h study uses session_bounds.csv to prevent history from changing the baseline. The bounded audit helper lives in the gitignored bt_trace directory. session_audit.patch records its change for other checkouts.

## Operations from silent-edge

```sh
.venv/bin/python research/history/reader.py
.venv/bin/python research/history/test_history.py
.venv/bin/python research/history/import_local.py
```

The first command reports current progress, the second tests in-memory fixtures and the third reimports local research sources. Public network use is separate. Batch 1 is the BTC/ETH pilot. Batch 2 is frozen at 2026-12-30 22:00 UTC for 90 days of minutes, OI and funding, and 180 days of completed UTC dailies. The backfill runs from recent to old within the universe after daily history. An interrupted download can resume from incomplete chunks with `.venv/bin/python -u research/history/sync.py --resume 2`. Only one downloader can run. Use --full only for a new cutoff. Public Bybit requests use macOS curl, no credentials and a process-wide rate cap. Data inserts ignore existing keys. Coverage and each chunk commit together. No synthetic fills. The downloader retries partial windows. Funding events have variable frequency, so a nonempty chunk indicates a successful response only. Gaps are explicit. A manifest count is per batch, not additive across batches.

```sql
SELECT dataset,symbol,start_ms,end_ms,expected,stored,state,error
FROM sync_coverage WHERE batch=2 AND state IN ('gap','error');
```

### Incremental use

`coverage.py BTCUSDT ETHUSDT` lists the first and last open, number of stored bars and internal missing slots per symbol and timeframe. Omit symbols for the full inventory. Optional `--venue okx` etc. These are stored ranges across sources, not evidence of availability beyond those endpoints. `verify.py` audits the latest all-market batch, writes exact gap ranges after completion and runs SQLite quick_check. `sync.py --full` now subtracts completed windows from the requested range before creating tasks. Increasing `--days` or `--daily-days` includes older history and retains the present cache. A later manifest therefore contains only incremental work. To retry a prior interrupted manifest use --resume with that batch number.

### Two-year extension, 31 December Sydney time

Batch 3 extends batch 2 backward without overlap. Together they target 731 days of minute, 15-minute open interest and event funding data, plus 790 closed daily candles for warm-up. The 730-day simulation interval ends 2026-12-30 22:00 UTC. The extra day provides minute warm-up. Respect launch/delivery times and missing intervals. The plan has 557,132,658 minute slots over 780 contracts, 37,142,315 OI slots and 413,010 daily slots across 789 contracts. These are planned slots, not a guarantee of exchange availability.

The one-time macOS job local.silent-edge.research-backfill-3 runs finish.py after the writer lock is free. It checks unfinished batch 2 work, runs batch 3 and verifies both. Logs are full.log (initial process), two_year.log and two_year_error.log under research/history. Progress is read directly from SQLite with `.venv/bin/python research/history/reader.py`. Sleep delays work and a reboot can end the one-off process. To resume after a reboot run `.venv/bin/python -u research/history/finish.py` once from the repository root. No recurring daemon or auto-start on login. The default future --full window is now 731/790 days. Previously completed windows are excluded, even when increasing the lookback. Coverage is never purged.

For overview across batches 2 and 3 only, which have non-overlapping intervals:

```sql
SELECT dataset,COUNT(DISTINCT symbol) AS contracts,SUM(stored) AS rows_loaded,
       SUM(expected) AS scheduled,SUM(state='pending') AS pending_chunks,
       SUM(state='gap') AS incomplete_chunks,SUM(state='error') AS failed_chunks
FROM sync_coverage WHERE batch IN (2,3) GROUP BY dataset;
```
