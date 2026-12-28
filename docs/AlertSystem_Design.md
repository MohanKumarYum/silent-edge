# Silent Crypto Alert System: Master Design (source of truth)

Status: agreed with user on 2026-12-27. All thresholds live in `config.yaml` and are starting values to be tuned by the Phase 3 backtest.

## 1. What it is

A separate, always-on service that scans Bybit USDT linear perpetuals every hour and sends 0 to 5 Telegram alerts per day for high-conviction LONG or SHORT setups. Each alert is a plain-English decision card with Take / Skip buttons.

Hard boundaries:
- The service NEVER places, edits or cancels orders. The Bybit API key is read-only.
- No indicator jargon (FVG, BOS, ATR, RSI, EMA, etc.) ever appears in Telegram. All math stays internal.
- Silence is a feature. 0 alerts on a choppy day is correct.

## 2. User decisions

| Topic | Decision |
|---|---|
| Exchange / data | Bybit v5 API, USDT linear perps only |
| Runtime | Separate service (not inside FlowPilot) |
| Delivery | Telegram bot, Take / Skip inline buttons |
| Risk per trade | 3% of current account equity |
| Max leverage | 5x (cap on position notional = 5 x equity) |
| Account size | Read from Bybit with a read-only key; manual value fallback, starting at $500 |
| Backtest | Yes |
| Paper log | Yes |

Defaults set by agent (user can change): no quiet hours; follow-up messages only for trades the user Took; total open risk cap 6% (= 2 full trades at once); daily health message at 08:00 Australia/Sydney.

## 3. Definitions (internal only)

- `ATR(tf, 14)`: Wilder average true range, 14 bars.
- `EMA(tf, n)`: exponential moving average of close.
- Swing high/low: 3-bar pivot (bar high greater than 3 bars each side; mirror for lows).
- `RVOL`: today's 24h turnover / median daily turnover of prior 14 days.
- `vol_med20(1H)`: median 1H volume of the prior 20 closed bars.
- All signals use CLOSED candles only. Never act intra-candle.
- Bybit kline arrays come newest first: `[startTime, open, high, low, close, volume, turnover]`. Reverse before use.

## 4. Gate 1: Liquidity and anti-manipulation

1. Universe: `instruments-info` with status `Trading`, quote `USDT`, contractType `LinearPerpetual`.
2. Exclude non-crypto perps (stocks, ETFs, metals, indices) via `config.exclude_symbols` denylist (e.g. MSTR, COIN, HOOD, NVDA, TSLA, AAPL, XAU, XAG, PAXG, SPX, QQQ, CRCL). Exclude listing age < 14 days. Exclude coins whose funding interval Bybit has cut to 60 minutes.
3. Hard floor: 24h turnover >= $3M AND 7-day median daily turnover >= $2M.
   - Wake-up lane: coins with 24h turnover >= $1.5M and RVOL >= 3 may pass the floor. They are tagged `wakeup`, forced to Liquidity tier Low, and are Setup B only.
4. Execution check (main gate), using order book `limit=500`:
   - Depth within +/-1% of mid on the thinner side >= max($30,000, 5 x max position notional).
   - Spread <= 0.08%.
   - Use the median of the last 3 snapshots taken 10 minutes apart (anti-spoof).
5. Open interest vs turnover: reject if `OI_value / turnover24h` > 2 x the coin's own 30-day median of that ratio, OR > 4.0.
6. Liquidity tier, ranked by depth (thinner side) among survivors: High = top 30, Med = 31 to 80, Low = rest.
   - Low tier: needs score >= 80, stop buffer x1.5, position size x0.5, card says `Liquidity: Low (half size)`.
7. Fresh participation: RVOL >= 1.3 earns ranking points (not a gate).

Measured live on 2026-12-27 (holiday Sunday, one snapshot): 84 crypto perps >= $3M turnover; 60 pass $30k depth + spread.

## 5. Gate 2: Market regime and BTC tide

BTC regime (recomputed every 4H close):
- Bull: 4H close > EMA(4H,50), EMA(4H,50) higher than 10 bars ago, daily close > EMA(1D,50).
- Bear: mirror.
- Chop: otherwise. Both directions allowed but alert score threshold rises to 80.

BTC shock mute (every 1H close):
- If BTC 1H (close - open) <= -2 x ATR(1H,14) OR BTC 4H return <= -3%: mute alt LONGS for 2 hours.
- If BTC 1H (close - open) >= +2 x ATR(1H,14) OR BTC 4H return >= +3%: mute alt SHORTS for 2 hours.

Breadth (every 4H close): % of eligible universe with 4H close > EMA(4H,50).
- < 30%: mute longs unless coin RS percentile >= 90.
- > 70%: mute shorts unless coin RS percentile <= 10.

Relative strength:
- beta = 30-day beta of coin 1H log returns vs BTC 1H log returns.
- residual(window) = coin return - beta x BTC return, for 24h and 72h. RS score = average of the two cross-sectional percentiles.
- Longs need RS percentile >= 50; max points at >= 80. Shorts mirror (<= 50, max at <= 20).
- Dip-hold bonus: when BTC is >= 1% below its 12h high, coin drawdown from its own 12h high <= 0.5 x BTC's drawdown. Mirror "bounce-fail" bonus for shorts.

Regime vs direction:
- Bull: longs Setup A or B. Shorts only Setup A with RS percentile <= 10.
- Bear: mirror.

## 6. Gate 3: Crowding and derivatives

- funding_8h = fundingRate x (480 / fundingInterval_minutes). Neutral = 0.01%.
- OI change 24h from `open-interest` endpoint (intervalTime 1h), in USD value.

LONG:
- BLOCK: funding_8h >= 0.05% AND OI 24h change >= +20% AND price 24h change >= +10%.
- PENALTY (crowd label at best Neutral): funding_8h between 0.03% and 0.05%, OR funding in top 10% of universe.
- BONUS (label Uncrowded): funding_8h <= 0 AND OI 24h change between -10% and +25% while price is within +/-3% over 24h.

SHORT: mirror. BLOCK at funding_8h <= -0.03% AND OI +20% AND price -10%.

Trigger-candle OI (scoring only): Setup A gets bonus if OI falls >= 1% during the sweep hour. Setup B gets bonus if OI rises >= 1% on the breakout hour, unless funding_8h also jumps >= 0.02% in the same window.

Crowd label shown on card: Uncrowded or Neutral. Crowded setups are never shown.

## 7. Setup A: Shakeout and Snapback (long; short mirrors)

4H map:
- Trend: last 2 swing highs and last 2 swing lows both higher; close > EMA(4H,50) and EMA rising; last impulse leg (swing low to swing high) >= 3 x ATR(4H,14).
- Orderly pullback: retrace 38% to 79% of the impulse; no pullback 4H candle body > 1.8 x ATR(4H); average pullback candle range <= 0.8 x impulse average range; average pullback volume <= 0.8 x impulse average volume.
- At level: pullback low within 0.5 x ATR(4H) of a prior 4H swing high (flipped resistance) or of the impulse origin.

1H trigger:
- ref_low = lowest low of prior 12 to 24 closed 1H bars (config default 18).
- Sweep: wick goes below ref_low by >= 0.1 x ATR(1H) and <= 1.5 x ATR(1H).
- Reclaim: same bar or next bar closes >= ref_low + 0.25 x ATR(1H), close in top 40% of that bar's range.
- Volume: reclaim bar volume >= 1.5 x vol_med20(1H).
- Fake-sweep check: using 1m klines of the sweep hour, reject if a single 1m bar holds > 50% of the hour's volume.
- Not chasing: current price <= reclaim close + 1 x ATR(1H).

## 8. Setup B: Quiet Coil, then Volume Expansion (long; short mirrors)

- Ceiling: a 4H level with >= 2 tests (highs within 0.3 x ATR(4H)) in the last 10 to 60 4H bars.
- Coil: >= 12 closed 1H bars; coil range (max high - min low) <= 1.5 x ATR(4H); ATR(1H,14) / ATR(1H,100) <= 0.7; coil top within 0.5 x ATR(4H) of ceiling. Rising coil lows = bonus.
- Breakout bar (1H close): close >= ceiling + 0.2 x ATR(1H) and <= ceiling + 1.5 x ATR(1H); body >= 60% of range; close in top 25% of range; volume >= 2.0 x vol_med20(1H) and > every coil bar's volume.
- Entry zone: ceiling to midpoint of breakout bar (retest entry, not chase).

## 9. Extension and news filters (both setups)

Reject if any:
- |price - EMA(4H,20)| > 2.5 x ATR(4H).
- 24h change > +25% for longs (< -25% for shorts).
- Long in top 10% of 30-day range (short in bottom 10%), except Setup B to new extremes.
- Trigger bar range > 3 x ATR(1H) OR volume > 10 x vol_med20(1H) (news candle). Re-evaluate after the next 4H close.
- Within macro mute window: 30 min before to 60 min after CPI, FOMC, NFP (calendar in config).
- Symbol on Bybit delisting announcement list. Flag (scoring penalty) if a large token unlock is within 72h when that data is available.
- Weekend (Sat/Sun UTC) and 21:00 to 00:00 UTC: volume thresholds x1.25.

## 10. Gate 5: Stop, targets, R:R, size

Stop:
- Setup A: sweep wick low - buffer. Setup B: last coil higher low (or coil low if coil range <= 1.0 x ATR(4H)) - buffer.
- buffer = max(0.3 x ATR(1H), 0.1% of price); x1.5 for Low tier.
- If stop is within 0.2% of a round number, push it beyond that number.
- Stop distance must be >= 0.6 x ATR(1H) and <= min(2.5 x ATR(4H), 8%) or reject.

Targets:
- TP1: nearest opposing 4H swing level, placed 0.15 x ATR(4H) in front of it. If TP1 < 1.0R, reject.
- TP2: prior major 4H/daily swing (Setup B may use coil-height projection), capped at 1.618 extension of the setup leg, placed 0.15 x ATR(4H) in front.
- R measured from entry-zone midpoint. Costs: 0.16% round trip (taker both sides + slippage) subtracted.
- Hard reject: TP2 < 2.5R net or TP1 < 1.0R net.
- After TP1: stop moves to the most recent 1H higher low (lower high for shorts). Backtest compares this to plain breakeven.

Size:
- risk_usd = equity x 3% (x0.5 for Low tier).
- notional = risk_usd / stop_distance_pct; capped at 5 x equity and at 20% of the thinner-side 1% depth.
- margin = notional / 5.
- Reject new alert if open risk (Taken, unresolved trades) + this risk > 6% of equity, or if user already holds a position in that symbol.

## 11. Ranking and cooldowns

Score (0 to 100): setup quality 30, RS 20, crowding 15, R:R 15, liquidity 10, regime alignment 10.

Fire rules:
- Score >= 70 (>= 80 in Chop or for Low tier).
- Max 2 alerts per hourly scan, max 5 per day (Australia/Sydney day), highest scores first.

Cooldowns:
- Same symbol: 24h after any alert; 48h if the alert hit its stop.
- Correlation cluster: max 1 alert per cluster per 4h. Clusters = 30-day correlation of BTC-residual 1H returns > 0.7, plus sector tags in config.
- Market-wide: if > 8% of universe triggers the same direction in the same hour, fire only the single best and add "Market-wide move" to the card.
- Max 3 unresolved alerts in the same direction.

Near-misses (score 60 to 69) are logged to the paper log, never sent.

## 12. Alert card (Telegram)

```text
🟢 LONG — SYMBOL
Why: <1-2 plain sentences: trend, what happened, volume, BTC context>

Entry zone:    <low> – <high> (current: <price>)
Stop loss:     <price> (<pct>% away)  ← idea is invalid here
Take Profit 1: <price> (<pct>% away)  ← sell 50%, move stop up
Take Profit 2: <price> (<pct>% away)  ← prior high / main target

Reward/Risk: <x.x>R | Liquidity: <High/Med/Low (half size)> | Crowd: <Uncrowded/Neutral>
Size: $<notional> position ($<margin> margin at 5x) | Risk: $<risk> (3% of $<equity>)
Valid: 2h, skip if price hits TP1 before entry
[ Take ]  [ Skip ]
```

Short cards use 🔴 SHORT. Prices rounded to the symbol's tickSize. Symbols shown as Bybit lists them (e.g. 1000PEPEUSDT).

Follow-ups (Taken trades only): "TP1 hit: sell 50%, move stop to X", "Stopped out", "TP2 hit", "Expired unfilled", and a one-time warning if BTC regime flips against the open trade.

## 13. Daily health message (08:00 Australia/Sydney)

```text
Scanner OK | Pairs listed: 847 | Passed liquidity: 61 | BTC: Chop
Alerts last 24h: 0 | Near-misses: 3 | Data gaps: none
```

If the scanner misses 2 consecutive hourly scans, send "Scanner problem: <reason>" immediately.

## 14. Build phases (one feature at a time, each verified before the next)

1. Phase 1: Service skeleton, Bybit data layer, Gates 1 to 3, account equity read, Telegram bot (buttons, /status, /balance, health message, test card). No real alerts.
2. Phase 2: Setup A detection + extension/news filters + Gate 5 (stop, targets, R:R, size) + real cards + paper log with outcome tracking.
3. Phase 3: Backtester reusing the exact Phase 2 detection code; 90+ days, net of fees; tune thresholds to hit 0 to 5 alerts/day with positive expectancy.
4. Phase 4: Setup B (+ backtest).
5. Phase 5: Ranking, cooldowns, correlation clusters, market-wide filter, follow-up messages.
