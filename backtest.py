import time
from bisect import bisect_right
from datetime import datetime, timezone
from config import Config
from models import Snapshot
from data import Cache, DAY, HOUR, download
from engine import (compute_regime, liquidity_gate, crowding_gate,
                    detect_setup_a, detect_setup_b, rs_flag, grade_signal)

WARMUP_DAYS = 70   # BTC daily regime needs ~57 completed days before the first trade
FEE = 0.00055
SLIP = 0.0005

def prepare(months=6, symbols=None, offline=False):
    """Load history from bt_data/, topping it up from Bybit unless offline."""
    client = None
    if not offline:
        from bybit import BybitClient
        client = BybitClient()
    cache = Cache(client, offline=offline)
    if offline:
        # Anchor the window to the end of the saved data, not the clock, so the same
        # cache always gives the same backtest no matter when it is run.
        btc = cache.index.get("BTCUSDT_60", {})
        if btc.get("to"):
            cache.now = btc["to"] + HOUR
    if symbols is None:
        inst_meta = cache.instruments()
        syms = sorted(inst_meta)
    else:
        saved = cache.instruments()
        inst_meta = {s: saved.get(s, {}) for s in symbols}
        syms = list(symbols)
    start = cache.now - months * 30 * DAY
    warm = start - WARMUP_DAYS * DAY      # candles before the window feed indicators only
    c1h, c4h, funding, oi = {}, {}, {}, {}
    for n, sym in enumerate(syms, 1):
        before = cache.fetched_calls
        c1h[sym] = cache.series(sym, "60", warm)
        c4h[sym] = cache.series(sym, "240", warm)
        funding[sym] = cache.series(sym, "funding", start - 30 * DAY)
        oi[sym] = cache.series(sym, "oi", start - 7 * DAY)
        if not inst_meta[sym].get("launchTime") and c1h[sym]:
            # symbols named outside the universe have no metadata: use the first cached bar
            inst_meta[sym] = {**inst_meta[sym], "launchTime": c1h[sym][0].ts}
        if cache.fetched_calls > before:
            print(f"[{n}/{len(syms)}] updated {sym}")
            cache.save_index()
    cache.save_index()
    return syms, c1h, c4h, funding, oi, inst_meta, start

def _slice_4h(c4h, t):
    lo, hi, ans = 0, len(c4h) - 1, -1
    while lo <= hi:
        mid = (lo + hi) // 2
        if c4h[mid].ts + 14_400_000 <= t:
            ans, lo = mid, mid + 1
        else:
            hi = mid - 1
    return ans

def btc_upto(btc4, t):
    """Closed BTC 4H bars up to time t (matched by time, not by the coin's bar index)."""
    pb = _slice_4h(btc4, t)
    return btc4[max(0, pb - 200):pb + 1]

def _daily_from_hourly(candles):
    """Aggregate closed hourly candles into UTC daily OHLCV candles."""
    from models import Candle
    days = {}
    for c in candles:
        day_ts = (c.ts // DAY) * DAY
        if day_ts not in days:
            days[day_ts] = [c.open, c.high, c.low, c.close, c.volume, c.turnover]
        else:
            row = days[day_ts]
            row[1] = max(row[1], c.high)
            row[2] = min(row[2], c.low)
            row[3] = c.close
            row[4] += c.volume
            row[5] += c.turnover
    return [Candle(ts, *days[ts]) for ts in sorted(days)]


def _make_snapshot(sym, t, c1h_slice, funding_hist, oi_hist, meta):
    fi = int(meta.get("fundingInterval", 480))
    turnover24h = sum(c.turnover for c in c1h_slice[-24:])
    f_before = [(ts, r) for ts, r in funding_hist if ts <= t]
    f_raw = f_before[-1][1] if f_before else 0.0
    f_8h = f_raw * 480.0 / fi
    oi_before = [(ts, v) for ts, v in oi_hist if ts <= t]
    oi_now = oi_before[-1][1] if oi_before else 0.0
    price = c1h_slice[-1].close
    launch = int(meta.get("launchTime", 0))
    return Snapshot(sym, last=price, mark=price, turnover24h=turnover24h,
                    funding_rate_raw=f_raw, funding_interval_min=fi,
                    open_interest=oi_now, open_interest_value=oi_now * price,
                    launch_time=launch, funding_8h=f_8h)

def run(months=6, symbols=None, offline=False):
    cfg = Config()
    syms, c1h_all, c4h_all, funding_all, oi_all, inst_meta, window_start = prepare(months, symbols, offline)
    if "BTCUSDT" not in c4h_all:
        print("no BTCUSDT data"); return
    btc4 = c4h_all["BTCUSDT"]
    btc1 = c1h_all["BTCUSDT"]

    regime_at = {}
    btc_daily = _daily_from_hourly(btc1)
    daily_closes = [c.ts + DAY for c in btc_daily]
    min_daily = max(60, cfg.btc_ema_period + cfg.btc_slope_bars + 1)
    for i in range(60, len(btc4)):
        t = btc4[i].ts + 14_400_000
        n_daily = bisect_right(daily_closes, t)
        if n_daily < min_daily:
            continue
        # Timestamp join: only completed daily candles available at this time.
        regime_at[t] = compute_regime(btc4[:i + 1], btc_daily[:n_daily], cfg)

    # Liquidity pre-check. The liquidity gate rejects any signal whose trailing 24h
    # turnover is below the floor, so skipping those bars (and coins that never reach
    # the floor in the window) cannot change the trades; it only saves time.
    floor_wd = cfg.min_turnover_24h_usd
    floor_we = floor_wd * cfg.weekend_turnover_mult
    raw, n_coins, skipped_bars = [], 0, 0
    for sym in syms:
        c1h, c4h = c1h_all.get(sym, []), c4h_all.get(sym, [])
        if len(c1h) < 200 or len(c4h) < 80:
            continue
        # same elements, same order as _make_snapshot's sum(c1s[-24:]), so the result is identical
        t24 = lambda i: sum(c.turnover for c in c1h[max(0, i - 23):i + 1])
        first = next((i for i in range(len(c1h)) if c1h[i].ts + 3_600_000 >= window_start), len(c1h))
        if all(t24(i) < floor_wd for i in range(max(100, first), len(c1h) - 1)):
            continue
        n_coins += 1
        for i in range(100, len(c1h) - 1):
            t = c1h[i].ts + 3_600_000
            if t < window_start:              # warm-up bars: indicators only, no trades
                continue
            weekend = datetime.fromtimestamp(t / 1000, tz=timezone.utc).weekday() >= 5
            if t24(i) < (floor_we if weekend else floor_wd):
                skipped_bars += 1
                continue
            p4 = _slice_4h(c4h, t)
            if p4 < 60:
                continue
            reg = regime_at.get(c4h[p4].ts + 14_400_000)
            if not reg:
                continue
            c4s = c4h[max(0, p4 - 200):p4 + 1]
            c1s = c1h[max(0, i - 100):i + 1]
            rs = rs_flag(c4s, btc_upto(btc4, t), 6, cfg.rs_threshold)
            for d in ("long", "short"):
                if d == "long" and not reg.allow_long:
                    continue
                if d == "short" and not reg.allow_short:
                    continue
                if d == "long" and reg.require_rs_long and rs != "RS":
                    continue
                if d == "short" and reg.require_rw_short and rs != "RW":
                    continue
                sig = detect_setup_a(sym, c1s, c4s, cfg, d) or \
                      detect_setup_b(sym, c1s, c4s, cfg, d)
                if not sig:
                    continue
                sig.ts = t
                raw.append((sym, i, t, d, sig, rs, c1s, reg.label))

    print(f"coins liquid enough to scan: {n_coins} of {len(syms)}")
    print(f"raw signals: {len(raw)} (liquid bars only)")

    gated = []
    for sym, i, t, d, sig, rs, c1s, reg_label in raw:
        snap = _make_snapshot(sym, t, c1s, funding_all[sym], oi_all[sym], inst_meta[sym])
        is_weekend = datetime.fromtimestamp(t / 1000, tz=timezone.utc).weekday() >= 5
        liq = liquidity_gate(snap, cfg, is_weekend, t)
        if not liq.passed:
            continue
        fi = snap.funding_interval_min
        f8h_hist = [(ts, r * 480.0 / fi) for ts, r in funding_all[sym] if ts <= t]
        oi_slice = [(ts, v) for ts, v in oi_all[sym] if ts <= t][-10:]
        cr = crowding_gate(d, f8h_hist, oi_slice, cfg)
        if not cr.passed:
            continue
        grade = grade_signal(sig, cfg, rs, cr.state, cr.penalties, liq.oi_ratio)
        if not grade:
            continue
        sig.grade = grade
        sig.liquidity_tier = liq.tier
        sig.crowd_state = cr.state
        sig.btc_regime = reg_label
        sig.rs_flag = rs
        gated.append((sym, i, sig))

    print(f"after gates: {len(gated)}")
    trades = apply_cooldown_and_simulate(gated, c1h_all, funding_all, cfg)
    print(f"after cooldown: {len(trades)} trades")
    report(trades)
    return trades

def apply_cooldown_and_simulate(gated, c1h_all, funding_all, cfg):
    """Simulate signals in time order with the live scanner's cooldown rules.

    Live (live.py _cooldown_ok) suppresses a repeat alert for the same symbol,
    direction and setup within cooldown_hours unless price moved at least
    cooldown_price_delta_atr * ATR(4H), and blocks it for post_loss_hours after a
    stop-out. Without this the backtest counted one persistent setup as several trades.
    """
    trades, state = [], {}
    for sym, i, sig in sorted(gated, key=lambda g: g[2].ts):
        key = (sym, sig.direction, sig.setup)
        st = state.get(key)
        now = sig.ts
        if st:
            if st.get("stop_ts") and st["stop_ts"] <= now < st["stop_ts"] + cfg.post_loss_hours * HOUR:
                continue
            if now - st["fire_ts"] < cfg.cooldown_hours * HOUR and \
                    abs(sig.entry_ref - st["price"]) < cfg.cooldown_price_delta_atr * sig.atr4:
                continue
        tr = simulate(c1h_all[sym], i, sig, funding_all.get(sym, []))
        st = {"fire_ts": now, "price": sig.entry_ref, "stop_ts": (st or {}).get("stop_ts")}
        if tr:
            trades.append(tr)
            if tr["stopped"] and tr["r"] < 0:
                st["stop_ts"] = tr["exit_ts"]
        state[key] = st
    return trades

def simulate(c1h, entry_idx, sig, funding=(), max_bars=72, bar_ms=HOUR):
    """Hourly-bar trade simulation: half off at TP1 then stop to breakeven, rest at TP2,
    stop or a time exit after max_bars bars (72 hourly bars by default). If one bar touches stop and target, the stop is assumed
    first (conservative). Costs: taker fee on every fill, slippage on market fills, and
    funding paid (longs) or received (shorts) at each settlement while the trade is open."""
    if entry_idx + 1 >= len(c1h):
        return None
    long = sig.direction == "long"
    eb = c1h[entry_idx + 1]
    entry = eb.open * (1 + SLIP if long else 1 - SLIP)
    stop, tp1, tp2 = sig.stop, sig.tp1, sig.tp2
    risk = (entry - stop) if long else (stop - entry)
    if risk <= 0:
        return None
    gain = (lambda p: (p - entry) / risk) if long else (lambda p: (entry - p) / risk)
    remaining, realized, fills = 1.0, 0.0, [(1.0, entry)]
    tp1_hit, just_tp1, tp1_bar = False, False, None
    stopped, exit_bar, exit_p = False, entry_idx + 1, None
    for j in range(entry_idx + 1, min(len(c1h), entry_idx + 1 + max_bars)):
        bar = c1h[j]
        exit_bar = j
        hit_stop = bar.low <= stop if long else bar.high >= stop
        if hit_stop:
            exit_p = stop * (1 - SLIP) if long else stop * (1 + SLIP)
            stopped = True
            break
        hit_tp1 = bar.high >= tp1 if long else bar.low <= tp1
        if not tp1_hit and hit_tp1:
            realized += 0.5 * gain(tp1)
            fills.append((0.5, tp1))
            remaining = 0.5
            tp1_hit, just_tp1, tp1_bar, stop = True, True, j, entry
            continue
        hit_tp2 = bar.high >= tp2 if long else bar.low <= tp2
        if tp1_hit and not just_tp1 and hit_tp2:
            exit_p = tp2
            break
        just_tp1 = False
    if exit_p is None:
        exit_p = c1h[exit_bar].close
    realized += remaining * gain(exit_p)
    fills.append((remaining, exit_p))
    fees_r = sum(q * FEE * p for q, p in fills) / risk
    # funding settlements between the entry fill and the end of the exit bar
    t0, t1 = eb.ts, c1h[exit_bar].ts + bar_ms
    tp1_t = c1h[tp1_bar].ts + bar_ms if tp1_bar is not None else None
    funding_r = 0.0
    for ts, rate in funding:
        if t0 < ts <= t1:
            frac = 0.5 if (tp1_t is not None and ts >= tp1_t) else 1.0
            funding_r += (-rate if long else rate) * frac * entry / risk
    return {"symbol": sig.symbol, "direction": sig.direction,
            "setup": sig.setup, "grade": sig.grade or "?",
            "rr": sig.rr, "r": realized - fees_r + funding_r,
            "r_gross": realized, "fees_r": fees_r, "funding_r": funding_r,
            "tp1_hit": tp1_hit, "be": tp1_hit, "stopped": stopped,
            "entry_ts": eb.ts, "exit_ts": t1, "signal": sig}

def report(trades):
    if not trades:
        print("no trades"); return
    n = len(trades)
    wins = [t for t in trades if t["r"] > 0]
    if "fees_r" in trades[0]:
        print(f"costs per trade: gross={sum(t['r_gross'] for t in trades)/n:+.2f}R "
              f"fees={-sum(t['fees_r'] for t in trades)/n:.2f}R "
              f"funding={sum(t['funding_r'] for t in trades)/n:+.3f}R")
        for d in ("long", "short"):
            sub = [t for t in trades if t["direction"] == d]
            if sub:
                print(f"  {d}: n={len(sub)} win={len([t for t in sub if t['r'] > 0])/len(sub):.1%} "
                      f"exp={sum(t['r'] for t in sub)/len(sub):+.2f}R")
    print(f"trades={n} hit_rate={len(wins)/n:.1%} "
          f"expectancy={sum(t['r'] for t in trades)/n:.2f}R "
          f"total={sum(t['r'] for t in trades):.1f}R")
    for k in ("A+", "A"):
        sub = [t for t in trades if t["grade"] == k]
        if sub:
            w = len([t for t in sub if t["r"] > 0])
            print(f"  {k}: n={len(sub)} win={w/len(sub):.1%} "
                  f"exp={sum(t['r'] for t in sub)/len(sub):.2f}R")
    for s in ("A", "B"):
        sub = [t for t in trades if t["setup"] == s]
        if sub:
            print(f"  setup {s}: n={len(sub)} "
                  f"exp={sum(t['r'] for t in sub)/len(sub):.2f}R")

USAGE = """usage:
  python backtest.py download [months]   fill/top up bt_data/ (crypto USDT perps trading now), no backtest
  python backtest.py [months]            top up the cache, then backtest
  python backtest.py [months] --offline  backtest from bt_data/ only, no network"""

if __name__ == "__main__":
    import sys
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    flags = {a for a in sys.argv[1:] if a.startswith("--")}
    if flags - {"--offline"} or (args and args[0] in ("-h", "help")):
        print(USAGE); sys.exit(0)
    if args and args[0] == "download":
        download(int(args[1]) if len(args) > 1 else 6)
    else:
        run(months=int(args[0]) if args else 6, offline="--offline" in flags)
