# Silent Edge · Breakaway research handoff

**Checkpoint 31 December 2026, 14:23 AEDT (Sydney).** Research scripts and reports live in each study folder. [Research data](data/README.md) describes the saved results and local files. The earlier handoff ZIP predates the structural study. The owner controls pushing.

## Paste into the next session

> Read research/RESUME.md first. Review research/continuation/README.md, research/pullback/README.md and research/structural/README.md. The higher-timeframe study found no unconditional edge and one promising but exploratory 20d downside / BTC non-dump / structural-stop candidate. Do not tune it further on Batch 2. If the approved Batch 3 writer is still active, leave it alone; use the read-only research/history/reader.py status check. Next work is a frozen post-cutoff forward validation with the exact sample gates in the structural report. Preserve no-lookahead, actual funding, fee/slippage and capacity checks. Make no production changes.

## Boundaries

- No changes to running scanners, live orders, Telegram routing, thresholds or risk settings. Do not run, restart or modify live.py or breakaway.py. Do not touch silent-edge.db, bt_data/ or .env. Open bt_trace/breakaway/telegram.db only with SQLite URI ?mode=ro if needed.
- The owner approved the ongoing public Bybit backfill and local consolidation. Use the cache for analysis. Ask before new downloads outside that scope. Never start a parallel backfill. No automatic model resumption, recurring market sync or live signal service is configured.
- Local references: HANDOFF.md, AUDIT.md, docs/Breakaway.md and bt_trace/breakaway/session_audit.py. The old request to run the first overnight audit is superseded. The session audit utility is gitignored. Its local bounded-read changes are recorded in [the patch](history/session_audit.patch). Do not apply it twice.
- Late December and MAGMA influenced the questions. Neither is a pristine forward test. Never use future extrema, future retest labels or unclosed bars as features. A 2% excursion is not a realized gain.

## Check the shared store first

From the repository root these checks do not start a downloader.

~~~sh
.venv/bin/python research/history/reader.py
.venv/bin/python research/history/coverage.py BTCUSDT ETHUSDT MAGMAUSDT
tail -5 research/history/two_year.log
tail -5 research/history/two_year_error.log
sqlite3 -readonly bt_trace/breakaway/audit_store.db "SELECT id,version,count(*) FROM experiment_runs JOIN experiment_results ON run_id=id GROUP BY id,version"
~~~

The owner wants **one shared SQLite store**, bt_trace/breakaway/audit_store.db. Use [reader.py](history/reader.py) for indexed, bounded read-only windows. SQL candle times are UTC milliseconds at bar open. Pressure and continuation frames use UTC minutes with decisions at the next bar open. Use research_candles and research_funding views. Keep venues, unverified sources and testnet separate. See [storage and recovery](history/README.md).

|Batch|State at checkpoint|
|---|---|
|1|BTC/ETH pilot, overlaps batch 2. Never add its counts.|
|2|90-day backfill finished. 66,832,431 / 66,832,734 minute bars, 92,993 / 92,999 dailies, 4,455,489 / 4,455,519 15m OI samples and 247,179 funding events. Missing 303 minutes, 6 dailies and 30 OI samples. Funding has variable frequency.|
|3|**Still running**. At 14:23 AEDT: 51,681,054 / 490,299,924 1m bars stored, 439,112 chunks pending, 18 gaps and 0 errors. Daily bars had 0 pending chunks (319,998 / 320,011, 10 gaps); funding had 38,384 pending; OI had 146,186 pending. Check current status before proceeding; do not start a second writer.|

Combined plan covers 557,132,658 scheduled minutes across 780 contracts including closed listings. Minute history starts 29 Dec 2024 22:00 UTC with a warm-up day. The two-year simulation window ends 30 Dec 2026 22:00 UTC. Daily warm-up starts 31 Oct 2024. Actual availability varies by listing. Historic membership can be incomplete. Avoid selecting the cross-section by which chunks finished first.

A one-time macOS job named local.silent-edge.research-backfill-3 runs [finish.py](history/finish.py). It holds the writer lock, retries incomplete tasks and verifies both manifests after collection. Look for gaps_2.csv, gaps_3.csv and final quick_check output. Sleep delays downloading. After a reboot, only if the job is absent, no writer holds the lock and work remains, resume the approved job with `.venv/bin/python -u research/history/finish.py`. Do not use --full for resumption or delete WAL, SHM or lock files. The 12 continuation summary tables are in experiment run 1, version continuation-5e1aff9eda229335. Local imports include 8,253,719 candles and 177,796 funding observations plus archived research. These overlap some exchange data.

## Established evidence

1. [22-hour audit](breakaway22/README.md). 5,013 alerts, 498 symbols, 256 unique instants. DOWN focus underperformed other DOWN by $6.99 per alert at 120m, mostly associated with wide stops. Removing RED and ACU erased the UP trail advantage over +2%. DOWN continuation hold relied on unrealized marks. Correct short fees use actual exit notional. Keep open positions and losers.
2. [Early pressure study](pressure/README.md). Approach within 0.5% of the prior 5h level armed a watch. In the later test 25.97% reached a favorable 2% from watch before stop versus 23.77% for volatility. This measured movement, with negative trade expectancy.
3. [Continuation protocol](continuation/protocol.md) and [full report](continuation/README.md). 765,888 watches, 337 censored, 22 incomplete future paths and 209,444 eligible entries. Four expanding fits evaluated 137,790 entries across 520 symbols and 60 days from Nov 1 through Dec 30. BTC was the market factor. MAGMA was excluded from training and performance evaluation. Entry is next open after the first one-minute close beyond the frozen five-hour level within 15 minutes. The watch stop and watch +60m deadline remain fixed.
4. The three-slot portfolio admitted 2,563 trades. No-retrace frequency was 61.1% versus 22.3% for volatility. Clearance divided by volatility alone gave 61.2%. Removing OI and funding changed zero continuation scores. The model selected thin markets and extended entries. Median turnover was $107/min versus mean size $405. Hold lost $0.602 per fill. ATR trail lost $0.442, a $0.160 improvement with day interval [−0.037,+0.343]. Third-minute failure and partial profit taking did not establish edge. [Inference](data/continuation/inference.csv) and [portfolio](data/continuation/portfolio.csv).
5. [Exploratory liquidity replay](data/continuation/liquidity.csv). Require the entire size to fit within 1% of average pre-watch minute turnover before ranking. The fresh +2% model admitted 1,558 trades. Of 832 reaching +2% within 30m, 619 recrossed the level within 15m, **462 strictly before reaching target**, 21 in the same minute and 136 later. These are outcome labels. The +2% exit won 61.36% of fills but averaged +$2.53 per winner against −$4.35 per loser. Gross +$55.90, fees $252.26, estimated funding received $0.45, net −$195.91. No positive double-cost mean among 162 exploratory combinations. [Timing counts](data/continuation/retest_audit.csv).

**MAGMA anchor.** On 30 Dec 2026 UTC, watch 15:46 at 4.6614, prior high 4.6756, first 1m entry 15:47 at 4.6780, brief dip to 4.6717 (0.083% below resistance). The 5m alert was at 15:50 at 4.7317. The 15m confirmation came at 16:00 at 6.1777. Add 11 hours for Sydney. Strict no-retrace score .060 versus .483 cutoff. Both movement and volatility screens accepted it. Common-stop hold +$79.64, half +$42.20, trail +$19.65 and +2% +$3.93 including funding. The earlier hand replay used a different stop and deadline. Do not mix P&Ls. This illustration is not independent validation.

6. [Causal 1-3m pullback study](pullback/README.md) ([protocol](pullback/protocol.md), [inference](data/pullback/inference.csv), [portfolio](data/pullback/portfolio.csv), [taxonomy](data/pullback/taxonomy.csv)). Reused all 209,444 eligible entries and exact 1,558 liquid `runner` 3-slot admissions (`hold -$0.347/opp`, `-$540.59`). Tested five causal 1-3m management policies (`cut_deep_m13`, `cut_deep_atr`, `trim_half_m3`, `tighten_reclaim_m3`, `ml_cut_m3`, `ml_trim_m3`) and delayed entry (`delay_reclaim_3m`, plus risk-rescaled diagnostic). **No policy established positive net expectancy or beat `hold` after BH adjustment (`q = 0.8339` on all five differential tests; `ml_cut_m3` absolute `-$0.318/opp`, day 95% CI `[-0.540, -0.074]`, `p = 0.0097`).** Deep failures (`31.7%`) and flat stalls (`19.2%`) already absorbed most losses by minute 3 and slightly mean-reverted afterward, so cutting at minute 3 lost money vs holding (`-$0.083` and `-$0.189`). Clean breakouts (`direct_cont`, `26.6%`) peaked at minute 3 (`+$1.642`) and faded to `+$0.916` by minute 60 (shorts `+$1.481` to `+$0.114`), whereas `shallow_reclaim` (`19.3%`) climbed from `+$0.894` at minute 3 to `+$1.613` at minute 30 before fading to `+$0.871`. Waiting 3 minutes (`delay_reclaim_3m`) lost `-$0.587/fill` fixed notional (`-$0.347/fill` risk-rescaled) and collapsed to `-$0.853/opp` under adverse-selection partial fills. `check.py` verified 6,760 scalar paths against raw `audit_store.db` (`< 1e-6`), 409 Fold-4 ML tree predictions, portfolio constraints, and zero-lookahead perturbation across 5,000 rows.

## Structural breakout study · completed on Batch 2

[Research report](structural/README.md), [frozen protocol](structural/protocol.md), [exploratory stop protocol](structural/stop_protocol.md). Reconstructed 45,346 first breaks of prior completed 3d/7d/20d highs/lows across 530 symbols and 88 days. All nine unconditional fixed-$500 time-exit means were negative; BH q=0.99995 across the 18 primary comparisons. BTC regime/crowding maps show a possible conditional short-side edge, but the smallest q across the 162 descriptive state/crowding/sizing tests was 0.475.

The follow-up candidate is a 20d DOWN close break with BTC trailing 60m return >= −0.30%, a stop 0.25× prior-14d mean daily range above the broken low, and a 1d maximum hold. With the 1% prior-turnover cap, the event-wise mean was +$1.03 after actual fees/funding; a chronological two-short-slot portfolio admitted 212 fills and averaged +$4.30/fill at mean $81.78 notional. It stayed positive at doubled fees and +5bp/side slippage. But this stop rule was designed after seeing the preceding hold results; the 27-cell event family BH q was 0.151, the portfolio had only 212 fills, and beta-subtracted portfolio CI lower bounds were near zero. **Exploratory candidate only; no production change.** The next legitimate test is frozen and post-cutoff, requiring at least 210 calendar days / 5,040 hours, 500 admitted fills, 100 symbols and 3 BTC regimes (including dump and non-dump).

At the latest read-only Batch 3 check, 51,681,054 / 490,299,924 1m bars were stored, 439,112 chunks remained pending, 18 gaps were recorded, and there were zero errors. Daily work had no pending chunks; funding had 38,384 pending; OI had 146,186 pending. The approved one-time writer was still active. **Do not launch a second writer.** The structural replay used Batch 2 only.

Research scripts and outputs are under `research/structural/`: `build.py`, `analyze.py`, `funding.py`, `beta.py`, `beta_inference.py`, `stop_replay.py`, `stop_inference.py`, `stop_family.py`, `stop_beta.py`, `stop_portfolio.py`. The full event-level artifacts are local and gitignored selectively; use the report and CSVs as summaries. Do not call this historical interval untouched forward validation. No production code, thresholds, scanners or order logic changed.

## Reproduction

Most results are CSV. Local trusted caches in research/continuation/ include decisions.pkl, prices.npz, results.pkl and scores.pkl. Never deserialize untrusted pickles. Arrays correspond to **decisions/results row order**, not the sorted scores frame. Join by (symbol,t,side) and assert one-to-one. Prices are [open,high,low,close,signed funding per unit,BTC close], padded with the last bar. Respect length. The model input time is time, the watch time is t. Keep test outcomes out of every feature and rank.

The project venv supports history scripts. Research used Python 3.13 with NumPy 2.5.5 and pandas 3.1.1. These zsh commands use existing packages on this Mac without installing anything. Run from the repo root. Use an equivalent isolated environment elsewhere.

~~~zsh
export PYTHONDONTWRITEBYTECODE=1
export PYTHONPATH=$(echo ~/.cache/uv/wheels-v6/pypi/{numpy/2.5.5-cp313*arm64,pandas/3.1.1-cp313*arm64,python-dateutil/2.9*any,six/1*any} | tr ' ' ':')
PY=~/.local/share/uv/python/cpython-3.13-macos-aarch64-none/bin/python3
"$PY" -c 'import numpy,pandas; print(numpy.__version__,pandas.__version__)'
(cd research/continuation && "$PY" check.py)
~~~

The check uses local scores and the raw DB. It verified 3,852 execution paths and 2,563 admissions. If rebuilding from scratch, run from research/continuation in this order: dataset.py, exits.py, model.py, portfolio.py, check.py, liquid.py, retest.py. These overwrite local results. archive.py writes aggregate results to SQLite and is unnecessary for analysis. Preserve the baseline. A ZIP-only recipient can review the evidence but needs the original store or equivalent history to reproduce it.
