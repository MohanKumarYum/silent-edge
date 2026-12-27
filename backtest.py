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
            rs = rs_flag(c4s, btc4[:p4 + 1], 6, cfg.rs_threshold)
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
    trades = []
    for sym, i, sig in gated:
        tr = simulate(c1h_all[sym], i, sig)
        if tr:
            trades.append(tr)
    report(trades)
    return trades

def simulate(c1h, entry_idx, sig):
    if entry_idx + 1 >= len(c1h):
        return None
    eb = c1h[entry_idx + 1]
    entry = eb.open * (1 + SLIP if sig.direction == "long" else 1 - SLIP)
    stop, tp1, tp2 = sig.stop, sig.tp1, sig.tp2
    risk = (entry - stop) if sig.direction == "long" else (stop - entry)
    if risk <= 0:
        return None
    remaining, realized = 1.0, 0.0
    tp1_hit, be, just_tp1 = False, False, False
    exit_bar, exit_p = entry_idx + 1, eb.open
    for j in range(entry_idx + 1, min(len(c1h), entry_idx + 1 + 72)):
        bar = c1h[j]
        exit_bar = j
        if sig.direction == "long":
            if bar.low <= stop:
                exit_p = stop * (1 - SLIP)
                realized += remaining * (exit_p - entry) / risk
                return _finish(sig, realized, exit_p, tp1_hit, be, entry)
            if not tp1_hit and bar.high >= tp1:
                realized += 0.5 * (tp1 - entry) / risk
                remaining -= 0.5
                tp1_hit, be, stop, just_tp1 = True, True, entry, True
                continue
            if tp1_hit and not just_tp1 and bar.high >= tp2:
                realized += remaining * (tp2 - entry) / risk
                return _finish(sig, realized, tp2, tp1_hit, be, entry)
        else:
            if bar.high >= stop:
                exit_p = stop * (1 + SLIP)
                realized += remaining * (entry - exit_p) / risk
                return _finish(sig, realized, exit_p, tp1_hit, be, entry)
            if not tp1_hit and bar.low <= tp1:
                realized += 0.5 * (entry - tp1) / risk
                remaining -= 0.5
                tp1_hit, be, stop, just_tp1 = True, True, entry, True
                continue
            if tp1_hit and not just_tp1 and bar.low <= tp2:
                realized += remaining * (entry - tp2) / risk
                return _finish(sig, realized, tp2, tp1_hit, be, entry)
        just_tp1 = False
    exit_p = c1h[exit_bar].close
    realized += remaining * ((exit_p - entry) if sig.direction == "long"
                              else (entry - exit_p)) / risk
    return _finish(sig, realized, exit_p, tp1_hit, be, entry)

def _finish(sig, r, exit_p, tp1_hit, be, entry):
    fees_r = FEE * (entry + exit_p) / max(1e-9, abs(entry - sig.stop))
    return {"symbol": sig.symbol, "direction": sig.direction,
            "setup": sig.setup, "grade": sig.grade or "?",
            "rr": sig.rr, "r": r - fees_r,
            "tp1_hit": tp1_hit, "be": be}

def report(trades):
    if not trades:
        print("no trades"); return
    n = len(trades)
    wins = [t for t in trades if t["r"] > 0]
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
