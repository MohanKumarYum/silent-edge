# silent-edge audit: status and plan (Dec 2026)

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
correlated shorts were open at once. A cap on open positions is the next thing to test.

Decisions taken: longs off (`trade_longs = False`), reclaim close top 70%. Setup B left as is (fires ~8 times in 2 years). Numbers above predate the live-window parity change; rerun `split` for the current baseline.

## Open items (next steps, in order)

0. **Risk sizing: decided, no cap.** The owner takes or skips each alert in Telegram and accepts the drawdowns above; no limit on open trades in code.

1. **Live vs backtest replay: done.** `python audit_live_parity.py [coins] [days]` drives `live.Scanner.scan_once()` hour by hour with a replay client serving cached data as of each scan, and compares every alert with `backtest.scan_signals`. First run (30 coins, 20 days): 5 signals each side, identical prices and grades: PASS. Run larger (e.g. 60 coins, 60 days) on a fast machine. Known gap: live requests 1h open interest, the cache has 4h; both sides use 4h in the replay.
2. **Why longs fail.** Investigate on PERIOD 1 only (entry timing, regime filter letting longs through, late-impulse/extension rules, target placement), confirm on PERIOD 2.
3. **Gate tests on real data.** Liquidity, crowding and regime gates have only been checked by reading; add tests with recorded real snapshots.
4. **Live plumbing.** Fixed: `live.py` now loads `.env` and accepts `TELEGRAM_*` or `TG_*` names (`test_telegram_settings_accept_both_names`). Still open: post-loss cooldown in live relies on a manual stop callback; the backtest applies it automatically.
5. **Paper trading.** Run live alerts with no money for 2-4 weeks and compare every alert with what the backtest says for the same bars. Then trade the smallest size first.

## Known modelling choices (not bugs)

- If one hourly bar touches both stop and target, the stop is assumed first (5m replay found no such case in Sep-Dec 2026).
- Entry at the next bar's open plus 0.05% slippage; taker fee 0.055% on every fill; TP fills without slippage.
- Liquidity floor $15M/day ($22.5M weekends) keeps the bot to roughly 30-60 coins at any time.
