# Phase 1 Spec: Scanner Service Skeleton, Data Layer, Gates 1-3, Telegram Bot

Read `AlertSystem_Design.md` first. It is the source of truth for every rule and threshold. This file says what to build NOW and how it will be verified.

Phase 1 sends NO trade alerts. It builds the foundation and proves the data and gates are correct.

## 0. Hard rules for the builder

- Separate service. Do not put it inside the FlowPilot web app. Suggested location: `apps/scanner/` in the flowpilot repo, run as its own Node process.
- Never call any Bybit endpoint that creates, amends or cancels orders, or changes account/leverage settings. Only `GET` market endpoints and the two read-only private endpoints listed below.
- Secrets only in `apps/scanner/.env` (gitignored): `BYBIT_API_KEY`, `BYBIT_API_SECRET`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`. Never log them. Never commit them.
- Every threshold in `config.yaml`. No magic numbers in code.
- Indicator math (ATR, EMA, pivots, beta, percentiles) as pure functions in `src/indicators/` taking candle arrays, with unit tests. Phase 3 backtest will reuse them unchanged.

## 1. Stack

- Node.js 20+, TypeScript.
- SQLite via `better-sqlite3` (single file `data/scanner.db`).
- Process manager: `pm2` (or launchd) so it restarts on crash and on boot.
- Telegram: plain Bot API over HTTPS with long polling (`getUpdates`). No webhook, no public server needed.
- Local HTTP status server on `127.0.0.1:8787` (read-only JSON) for verification.

Runtime note: the service must run 24/7. If it runs on a Mac, it must not sleep (`caffeinate -s` or Energy settings). A small VPS with a static IP is the better long-term home (also lets the Bybit key be IP-locked).

## 2. Bybit data layer (`src/bybit/`)

Base URL `https://api.bybit.com`. Keep total REST usage under 10 requests/second with a shared rate limiter and retry with backoff on HTTP 429 / retCode 10006 / network errors (max 3 retries).

Public endpoints:
| Purpose | Endpoint | Refresh |
|---|---|---|
| Instruments (status, launchTime, fundingInterval, tickSize) | `GET /v5/market/instruments-info?category=linear&limit=1000` (follow `nextPageCursor`) | every 4h |
| Tickers (turnover24h, openInterestValue, fundingRate, price24hPcnt, bid1/ask1) | `GET /v5/market/tickers?category=linear` | every hourly scan |
| Candles 1H, 4H, 1D | `GET /v5/market/kline?category=linear&symbol=X&interval=60|240|D&limit=...` | hourly scan (only symbols passing the hard floor) |
| Order book | `GET /v5/market/orderbook?category=linear&symbol=X&limit=500` | every 10 min for hard-floor survivors |
| Open interest history | `GET /v5/market/open-interest?category=linear&symbol=X&intervalTime=1h&limit=48` and `intervalTime=1d&limit=30` | hourly / daily |

Candle storage:
- Backfill on first run: 1000 x 1H, 500 x 4H, 200 x 1D for every hard-floor survivor plus BTCUSDT.
- Then fetch only the latest few bars each scan and upsert.
- Kline arrays are newest first; reverse before storing. Store only CLOSED bars (bar start + interval <= now).
- Detect gaps (missing bar timestamps). A symbol with a gap in the last 100 bars of a timeframe is skipped for that scan and counted in the health report.

Private read-only endpoints (signed):
- `GET /v5/account/wallet-balance?accountType=UNIFIED` -> use `totalEquity`.
- `GET /v5/position/list?category=linear&settleCoin=USDT` -> open symbols and sizes.
- Signature: headers `X-BAPI-API-KEY`, `X-BAPI-TIMESTAMP` (ms), `X-BAPI-RECV-WINDOW` (5000), `X-BAPI-SIGN` = hex HMAC-SHA256(secret, timestamp + apiKey + recvWindow + queryString).
- If keys are missing or the call fails: use `config.account.manual_equity_usd` (default 500) and mark equity source as `manual` / `stale`.

## 3. Scheduler (`src/scheduler.ts`)

- Hourly scan at HH:00:20 UTC (20s after bar close so Bybit has the closed bar).
- 4H-specific work (BTC regime, breadth) at 00/04/08/12/16/20 UTC scans.
- Order book snapshots every 10 min.
- Instruments refresh every 4h.
- Daily health message at 08:00 Australia/Sydney (use a timezone-aware library; handle DST).
- If a scan is still running when the next is due, skip and log (never overlap).

## 4. Gates to implement (exact rules in Design doc)

Gate 1 (Design section 4), all steps including wake-up lane, 3-snapshot median depth, OI/turnover vs own 30-day median, and High/Med/Low tiers.

Gate 2 (Design section 5): BTC regime, shock mute windows, breadth, beta, RS percentiles (24h and 72h residuals), dip-hold / bounce-fail flags. Compute per symbol; store per scan.

Gate 3 (Design section 6): funding normalised to 8h, OI 24h change, per-symbol crowding status for BOTH directions: `long: BLOCK|PENALTY|NEUTRAL|BONUS`, `short: ...`, plus display label.

Output of every hourly scan, written to table `scan_results`:
`scan_ts, symbol, passed_gate1, gate1_reject_reason, liq_tier, depth_min_usd, spread_pct, turnover24h, rvol, oi_turnover_ratio, wakeup, rs_pct, beta, dip_hold, bounce_fail, funding_8h, oi_chg_24h, crowd_long, crowd_short`

And table `scan_summary`:
`scan_ts, listed, after_exclusions, after_floor, after_depth, after_oi_ratio, tier_high, tier_med, tier_low, btc_regime, breadth_pct, long_mute_until, short_mute_until, gaps, duration_ms, errors`

## 5. Other tables (create now, used from Phase 2)

- `alerts(id, ts, symbol, side, setup, entry_lo, entry_hi, stop, tp1, tp2, r_tp1, r_tp2, score, liq_tier, crowd, equity, risk_usd, notional, why_text, telegram_msg_id, is_test)`
- `decisions(alert_id, ts, action TAKE|SKIP)`
- `outcomes(alert_id, status, filled_ts, tp1_ts, tp2_ts, stop_ts, expired_ts, r_result_net)`
- `near_misses(ts, symbol, side, setup, score, reason)`

## 6. Telegram bot (`src/telegram/`)

- Only respond to `TELEGRAM_CHAT_ID`. Ignore everyone else silently.
- Commands:
  - `/status`: BTC regime, breadth %, mute windows active, pairs listed / passed liquidity, last scan time and duration, equity and its source (bybit / manual / stale).
  - `/balance`: equity, open positions count, current open risk (0 in Phase 1).
  - `/setbalance <usd>`: sets manual equity fallback.
  - `/testcard`: sends a sample card (Design section 12 format) using a real liquid symbol and live price, header prefixed `[TEST]`, stored with `is_test=1`.
  - `/universe`: top 10 by liquidity tier and count per tier.
- Take / Skip: inline keyboard, `callback_data` = `take:<alert_id>` / `skip:<alert_id>`. On press: insert into `decisions`, `answerCallbackQuery`, then `editMessageReplyMarkup` to replace buttons with a single disabled-looking label `Taken ✓` or `Skipped`. A second press must not create a duplicate decision.
- Daily health message per Design section 13. Immediate "Scanner problem" message after 2 consecutive failed/missed hourly scans.
- Telegram text must contain zero indicator jargon.

## 7. Local status server (for verification)

`127.0.0.1:8787`, GET only, JSON:
- `/status`: same data as `/status` command.
- `/funnel`: latest `scan_summary` row.
- `/symbol/:symbol`: latest `scan_results` row for that symbol.
- `/health`: `{ ok, last_scan_ts, consecutive_failures }`.

## 8. config.yaml (Phase 1 keys, defaults)

```yaml
universe:
  min_listing_days: 14
  exclude_symbols: [MSTRUSDT, COINUSDT, HOODUSDT, NVDAUSDT, TSLAUSDT, AAPLUSDT, XAUUSDT, XAGUSDT, PAXGUSDT, SPXUSDT, QQQUSDT, CRCLUSDT]
  exclude_1h_funding: true
liquidity:
  floor_turnover_24h: 3000000
  floor_median_7d: 2000000
  wakeup_min_turnover: 1500000
  wakeup_min_rvol: 3.0
  min_depth_usd: 30000
  depth_x_notional: 5
  depth_band_pct: 1.0
  max_spread_pct: 0.08
  depth_snapshots: 3
  oi_ratio_vs_own_median_max: 2.0
  oi_ratio_abs_max: 4.0
  tier_high_rank: 30
  tier_med_rank: 80
  rvol_bonus_min: 1.3
regime:
  ema_4h: 50
  ema_slope_bars: 10
  ema_1d: 50
  shock_atr_mult: 2.0
  shock_4h_pct: 3.0
  mute_hours: 2
  breadth_mute_longs_below: 30
  breadth_mute_shorts_above: 70
  beta_days: 30
  dip_btc_min_pct: 1.0
  dip_hold_ratio: 0.5
crowding:
  funding_neutral_8h: 0.0001
  long_block_funding: 0.0005
  long_penalty_funding: 0.0003
  short_block_funding: -0.0003
  short_penalty_funding: -0.0002
  oi_spike_pct: 20
  price_move_pct: 10
  funding_top_pct: 10
account:
  risk_pct: 3.0
  max_leverage: 5
  max_open_risk_pct: 6.0
  manual_equity_usd: 500
telegram:
  health_time_local: "08:00"
  timezone: "Australia/Sydney"
  quiet_hours: null
```

## 9. Acceptance criteria (how Phase 1 will be verified)

1. Service runs under pm2, survives `kill -9` (auto-restart) and resumes without duplicating candles.
2. Two consecutive hourly scans complete with `errors = 0`; `/funnel` shows plausible counts (expect roughly 800+ listed, roughly 50 to 120 passing liquidity, depending on market).
3. `/symbol/BTCUSDT` and 3 random symbols: ATR(1H,14), EMA(4H,50) and funding_8h match values computed independently from Bybit data within 0.5%.
4. Excluded stock/metal perps never appear as passed.
5. A symbol with high turnover but thin book (e.g. one with 24h turnover > $20M but < $30k depth) is rejected with reason `depth`.
6. `/status` shows BTC regime and breadth; values change only on 4H closes.
7. `/balance` shows Bybit equity when keys are set, and `manual` with $500 when keys are removed.
8. `/testcard` arrives in Telegram in the exact card format; Take writes one `decisions` row and replaces buttons; pressing again creates no duplicate.
9. Messages from any other chat ID get no response.
10. Health message arrives at 08:00 Sydney. Stopping network for 2+ scans triggers the "Scanner problem" message.
11. Grep of repo and logs finds no API secret or bot token.
12. No code path calls any Bybit order / position-modifying endpoint.
