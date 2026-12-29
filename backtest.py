import time
from bisect import bisect_right
from datetime import datetime, timezone
from config import Config
from models import Snapshot
from data import Cache, DAY, HOUR, download
from engine import (compute_regime, liquidity_gate, crowding_gate,
                    detect_setup_a, detect_setup_b, rs_flag, grade_signal)

WARMUP_DAYS = 70
BTC_DAILY_DAYS = 210  # hourly history behind BTC's daily regime candles   # BTC daily regime needs ~57 completed days before the first trade
FEE = 0.00055
SLIP = 0.0005

def prepare(months=6, symbols=None, offline=False, start_ms=None):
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
    start = start_ms if start_ms is not None else cache.now - months * 30 * DAY
    warm = start - WARMUP_DAYS * DAY      # candles before the window feed indicators only
    c1h, c4h, funding, oi = {}, {}, {}, {}
    for n, sym in enumerate(syms, 1):
        before = cache.fetched_calls
        # BTC needs ~200 days of hourly bars to build the 200 daily candles live uses
        c1h[sym] = cache.series(sym, "60", start - BTC_DAILY_DAYS * DAY if sym == "BTCUSDT" else warm)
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

def btc_upto(btc4, t, n=199):
    """The last n closed BTC 4H bars up to time t (matched by time, not by the coin's
    bar index). n=199 matches live: it requests 200 bars and the newest is still forming."""
    pb = _slice_4h(btc4, t)
    return btc4[max(0, pb - n + 1):pb + 1]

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

def run(months=6, symbols=None, offline=False, start_ms=None, end_ms=None, cfg=None, data=None, trace=None):
    """Backtest signals between start_ms and end_ms (default: the last `months` months).

    data: a prepare() result to reuse (the split test loads the cache once for both halves).
    """
    cfg = cfg or Config()
    if data is None:
        data = prepare(months, symbols, offline, start_ms)
    window_start = start_ms if start_ms is not None else data[6]
    window_end = end_ms if end_ms is not None else float("inf")
    if "BTCUSDT" not in data[2]:
        print("no BTCUSDT data"); return
    gated, stats = scan_signals(data, cfg, window_start, window_end, trace)
    if trace:
        trace.finish(gated, apply_cooldown_and_simulate)
        gated = [g for g in gated if (cfg.trade_longs if g[2].direction == "long" else cfg.trade_shorts)]
    print(f"coins liquid enough to scan: {stats['coins']} of {stats['symbols']}")
    if trace:
        print("Trace raw count includes both directions. Below gates only configured sides are reported.")
    print(f"raw signals: {stats['raw']} (liquid bars only)")
    print(f"after gates: {len(gated)}")
    trades = apply_cooldown_and_simulate(gated, data[1], data[3], cfg)
    print(f"after cooldown: {len(trades)} trades")
    report(trades)
    return trades


def scan_signals(data, cfg, window_start, window_end, trace=None):
    """Every signal that passes setup detection and all gates between window_start and
    window_end, before cooldown. Uses only data available at each bar's close; the
    look-ahead audit (audit_lookahead.py) checks this by rerunning on truncated data."""
    syms, c1h_all, c4h_all, funding_all, oi_all, inst_meta, _ = data
    n1, n4, nd = cfg.live_1h_bars - 1, cfg.live_4h_bars - 1, cfg.live_1d_bars - 1   # closed bars live sees
    btc4 = c4h_all["BTCUSDT"]
    btc1 = c1h_all["BTCUSDT"]

    regime_at = {}
    btc_daily = _daily_from_hourly(btc1)
    daily_closes = [c.ts + DAY for c in btc_daily]
    for i in range(59, len(btc4)):
        t = btc4[i].ts + 14_400_000
        n_daily = bisect_right(daily_closes, t)   # only completed daily candles
        if n_daily < 60:                          # live skips the scan with < 60 of either
            continue
        regime_at[t] = compute_regime(btc4[max(0, i - n4 + 1):i + 1],
                                      btc_daily[max(0, n_daily - nd):n_daily], cfg)

    # Liquidity pre-check. The liquidity gate rejects any signal whose trailing 24h
    # turnover is below the floor, so skipping those bars (and coins that never reach
    # the floor in the window) cannot change the trades; it only saves time.
    floor_wd = cfg.min_turnover_24h_usd
    floor_we = floor_wd * cfg.weekend_turnover_mult
    raw, n_coins = [], 0
    for sym in syms:
        c1h, c4h = c1h_all.get(sym, []), c4h_all.get(sym, [])
        if len(c1h) < 200 or len(c4h) < 80:
            continue
        # same elements, same order as _make_snapshot's sum(c1s[-24:]), so the result is identical
        t24 = lambda i: sum(c.turnover for c in c1h[max(0, i - 23):i + 1])
        first = next((i for i in range(len(c1h)) if c1h[i].ts + 3_600_000 >= window_start), len(c1h))
        last = next((i for i in range(len(c1h) - 1, -1, -1) if c1h[i].ts + 3_600_000 <= window_end), -1)
        if not trace and all(t24(i) < floor_wd for i in range(max(100, first), min(len(c1h), last + 1))):
            continue
        counted = not trace
        n_coins += int(counted)
        for i in range(100, len(c1h)):
            t = c1h[i].ts + 3_600_000
            if t < window_start:              # warm-up bars: indicators only, no trades
                continue
            if t > window_end:
                break
            weekend = datetime.fromtimestamp(t / 1000, tz=timezone.utc).weekday() >= 5
            floor = floor_we if weekend else floor_wd
            turnover = t24(i)
            if not counted and turnover >= floor_wd:
                n_coins += 1
                counted = True
            if turnover < floor:
                if trace:
                    trace.below(sym, t, turnover, floor)
                continue
            if trace:
                trace.start(sym, i, t, turnover)
            p4 = _slice_4h(c4h, t)
            if p4 < 60:
                if trace:
                    trace.missing("history", p4, 60)
                continue
            reg = regime_at.get(c4h[p4].ts + 14_400_000)
            if not reg:
                if trace:
                    trace.missing("regime_data", 0, 1)
                continue
            c4s = c4h[max(0, p4 - n4 + 1):p4 + 1]
            c1s = c1h[max(0, i - n1 + 1):i + 1]
            rs = rs_flag(c4s, btc_upto(btc4, t, n4), 6, cfg.rs_threshold)
            for d in ("long", "short"):
                if trace:
                    trace.direction(d, reg, c4s, btc_upto(btc4, t, n4))
                if not trace and not (cfg.trade_longs if d == "long" else cfg.trade_shorts):
                    continue
                if d == "long" and not reg.allow_long:
                    if trace:
                        trace.reject("regime", ("allowed", 0, "==", 1))
                    continue
                if d == "short" and not reg.allow_short:
                    if trace:
                        trace.reject("regime", ("allowed", 0, "==", 1))
                    continue
                if d == "long" and reg.require_rs_long and rs != "RS":
                    if trace:
                        trace.relative()
                    continue
                if d == "short" and reg.require_rw_short and rs != "RW":
                    if trace:
                        trace.relative()
                    continue
                a, b = ([], []) if trace else (None, None)
                sig = detect_setup_a(sym, c1s, c4s, cfg, d, trace=a) or \
                      detect_setup_b(sym, c1s, c4s, cfg, d, trace=b)
                if trace:
                    trace.setups(a, b, sig, c1s, c4s, rs)
                if not sig:
                    continue
                sig.ts = t
                raw.append((sym, i, t, d, sig, rs, c1s, reg.label))

    gated = []
    for sym, i, t, d, sig, rs, c1s, reg_label in raw:
        if not qualify_signal(sig, c1s, rs, reg_label, data, cfg, trace):
            continue
        gated.append((sym, i, sig))
    return gated, {"coins": n_coins, "symbols": len(syms), "raw": len(raw)}


def qualify_signal(sig, c1s, rs, reg_label, data, cfg, trace=None):
    """Run the same remaining gates for actual and diagnostic candidates."""
    sym, t, d = sig.symbol, sig.ts, sig.direction
    funding_all, oi_all, inst_meta = data[3:6]
    snap = _make_snapshot(sym, t, c1s, funding_all[sym], oi_all[sym], inst_meta[sym])
    is_weekend = datetime.fromtimestamp(t / 1000, tz=timezone.utc).weekday() >= 5
    events = [] if trace else None
    liq = liquidity_gate(snap, cfg, is_weekend, t, events)
    if not liq.passed:
        if trace:
            trace.drop(sig, "liquidity", events[-1])
        return False
    fi = snap.funding_interval_min
    f8h_hist = [(ts, r * 480.0 / fi) for ts, r in funding_all[sym] if ts <= t]
    oi_slice = [(ts, v) for ts, v in oi_all[sym] if ts <= t][-10:]
    cr = crowding_gate(d, f8h_hist, oi_slice, cfg, events)
    if not cr.passed:
        if trace:
            trace.drop(sig, "crowding", events[-1])
        return False
    grade = grade_signal(sig, cfg, rs, cr.state, cr.penalties, liq.oi_ratio, events)
    if not grade:
        if trace:
            trace.drop(sig, "grade", events[-1])
        return False
    sig.grade = grade
    sig.liquidity_tier = liq.tier
    sig.crowd_state = cr.state
    sig.btc_regime = reg_label
    sig.rs_flag = rs
    return True


def apply_cooldown_and_simulate(gated, c1h_all, funding_all, cfg, trace=None, *, simulation=None):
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
                if trace:
                    trace.drop(sig, "cooldown", ("post_loss_hours", (now - st["stop_ts"]) / HOUR, ">=", cfg.post_loss_hours))
                continue
            if now - st["fire_ts"] < cfg.cooldown_hours * HOUR and \
                    abs(sig.entry_ref - st["price"]) < cfg.cooldown_price_delta_atr * sig.atr4:
                if trace:
                    trace.repeat(sig, st)
                continue
        # Offline experiments may choose the exit policy from pre-entry data.
        options = simulation(sig) if callable(simulation) else simulation
        tr = simulate(c1h_all[sym], i, sig, funding_all.get(sym, []), **(options or {}))
        st = {"fire_ts": now, "price": sig.entry_ref, "stop_ts": (st or {}).get("stop_ts")}
        if trace:
            trace.outcome(sig, tr)
        if tr:
            trades.append(tr)
            if tr["stopped"] and tr["r"] < 0:
                st["stop_ts"] = tr["exit_ts"]
        state[key] = st
    return trades

def simulate(c1h, entry_idx, sig, funding=(), max_bars=72, bar_ms=HOUR, *,
             partial=0.5, move_to_entry=True, trail=None, fee=FEE, slip=SLIP):
    """Hourly-bar trade simulation: half off at TP1 then stop to breakeven, rest at TP2,
    stop or a time exit after max_bars bars (72 hourly bars by default). If one bar touches stop and target, the stop is assumed
    first (conservative). Costs: taker fee on every fill, slippage on market fills, and
    funding paid (longs) or received (shorts) at each settlement while the trade is open."""
    # Keyword-only overrides are restricted to offline research.
    if not 0 < partial < 1:
        raise ValueError("partial must be between 0 and 1")
    if entry_idx + 1 >= len(c1h):
        return None
    long = sig.direction == "long"
    eb = c1h[entry_idx + 1]
    entry = eb.open * (1 + slip if long else 1 - slip)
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
        if tp1_hit and trail:
            stop = trail(c1h, j, stop, long)
        hit_stop = bar.low <= stop if long else bar.high >= stop
        if hit_stop:
            exit_p = stop * (1 - slip) if long else stop * (1 + slip)
            stopped = True
            break
        hit_tp1 = bar.high >= tp1 if long else bar.low <= tp1
        if not tp1_hit and hit_tp1:
            realized += partial * gain(tp1)
            fills.append((partial, tp1))
            remaining = 1 - partial
            tp1_hit, just_tp1, tp1_bar = True, True, j
            if move_to_entry:
                stop = entry
            continue
        hit_tp2 = bar.high >= tp2 if long else bar.low <= tp2
        if tp1_hit and not just_tp1 and hit_tp2:
            exit_p = tp2
            break
        just_tp1 = False
    exit_reason = "stop" if stopped else ("time" if exit_p is None else "tp2")
    if exit_p is None:
        exit_p = c1h[exit_bar].close
    realized += remaining * gain(exit_p)
    fills.append((remaining, exit_p))
    fees_r = sum(q * fee * p for q, p in fills) / risk
    # funding settlements between the entry fill and the end of the exit bar
    t0, t1 = eb.ts, c1h[exit_bar].ts + bar_ms
    tp1_t = c1h[tp1_bar].ts + bar_ms if tp1_bar is not None else None
    funding_r = 0.0
    for ts, rate in funding:
        if t0 < ts <= t1:
            frac = remaining if (tp1_t is not None and ts >= tp1_t) else 1.0
            funding_r += (-rate if long else rate) * frac * entry / risk
    return {"symbol": sig.symbol, "direction": sig.direction,
            "setup": sig.setup, "grade": sig.grade or "?",
            "rr": sig.rr, "r": realized - fees_r + funding_r,
            "r_gross": realized, "fees_r": fees_r, "funding_r": funding_r,
            "tp1_hit": tp1_hit, "be": tp1_hit and move_to_entry, "stopped": stopped,
            "exit_reason": exit_reason, "entry_ts": eb.ts, "exit_ts": t1, "signal": sig}

def risk_stats(trades):
    """Worst peak-to-trough drop in cumulative R (by exit time), longest run of losing
    trades (by entry time) and the most trades open at the same time."""
    eq = peak = dd = 0.0
    for t in sorted(trades, key=lambda t: t["exit_ts"]):
        eq += t["r"]
        peak = max(peak, eq)
        dd = max(dd, peak - eq)
    streak = worst = 0
    for t in sorted(trades, key=lambda t: t["entry_ts"]):
        streak = streak + 1 if t["r"] < 0 else 0
        worst = max(worst, streak)
    events = sorted([(t["entry_ts"], 1) for t in trades] + [(t["exit_ts"], -1) for t in trades],
                    key=lambda e: (e[0], e[1]))       # exits before entries at the same time
    open_now = most = 0
    for _, step in events:
        open_now += step
        most = max(most, open_now)
    return {"max_drawdown_r": dd, "max_losing_streak": worst, "max_open": most}


def report(trades):
    if not trades:
        print("no trades"); return
    n = len(trades)
    if "exit_ts" in trades[0]:
        rs = risk_stats(trades)
        print(f"risk: max drawdown={rs['max_drawdown_r']:.1f}R "
              f"longest losing streak={rs['max_losing_streak']} "
              f"most trades open at once={rs['max_open']}")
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

def split_test(cfg=None, trace=False, research=False, breakouts=False, timing=False, early=False, context=False):
    """Out-of-sample check: backtest the first and second half of the cached history
    separately with the same settings. Decide changes on the first half only, then
    confirm once on the second half."""
    cache = Cache(None, offline=True)
    btc = cache.index.get("BTCUSDT_60", {})
    if not btc.get("from"):
        raise SystemExit("No cached BTC data. Run: python backtest.py download 24")
    first = btc["from"] + (WARMUP_DAYS + 1) * DAY
    end = btc["to"] + HOUR
    mid = first + (end - first) // 2
    day = lambda ms: datetime.fromtimestamp(ms / 1000, tz=timezone.utc).strftime("%Y-%m-%d")
    data = prepare(offline=True, start_ms=first)
    if context:
        from reversal_context import study
        return study(data, first, mid)
    if early:
        from early import study
        return study(data, first, mid, end)
    if breakouts:
        from breakout_study import study
        return study(data, first, mid)
    if research:
        from research import study
        return study(data, first, mid)
    out = {}
    for label, a, b in (("PERIOD 1 (decide here)", first, mid), ("PERIOD 2 (confirm here)", mid, end)):
        print(f"\n=== {label}: {day(a)} to {day(b)} ===")
        if trace:
            from funnel import Funnel
            with Funnel(len(out) + 1, data, cfg or Config(), b) as sink:
                out[label] = run(offline=True, start_ms=a, end_ms=b, cfg=cfg, data=data, trace=sink)
        else:
            out[label] = run(offline=True, start_ms=a, end_ms=b, cfg=cfg, data=data)
    if timing:
        from timing import study
        study(data,first,mid,out["PERIOD 1 (decide here)"])
        study(data,mid,end,out["PERIOD 2 (confirm here)"],archive=True)
    return out


def _parse_cfg(sets):
    cfg = Config()
    for kv in sets:
        k, v = kv.split("=", 1)
        if not hasattr(cfg, k):
            raise SystemExit(f"unknown setting: {k}")
        cur = getattr(cfg, k)
        if isinstance(cur, bool):              # bool("False") is True, so parse it explicitly
            if v.lower() not in ("true", "false", "1", "0", "yes", "no"):
                raise SystemExit(f"{k} needs true or false, got {v}")
            setattr(cfg, k, v.lower() in ("true", "1", "yes"))
        else:
            setattr(cfg, k, type(cur)(v))
        print(f"setting {k} = {getattr(cfg, k)}")
    return cfg


def _ms(day):
    return int(datetime.strptime(day, "%Y-%m-%d").replace(tzinfo=timezone.utc).timestamp() * 1000)


USAGE = """usage:
  python backtest.py download [months]   fill/top up bt_data/ (crypto USDT perps trading now), no backtest
  python backtest.py [months]            top up the cache, then backtest
  python backtest.py [months] --offline  backtest from bt_data/ only, no network
  python backtest.py split --context     daily reversal context, Period 1 only
  python backtest.py split --early       pre-alert research using cached P1 diagnostics
  python backtest.py split --timing      paired delay observations and archive replay
  python backtest.py split --breakouts   offline Period 1 breakout observations
  python backtest.py split --behaviour   offline rolling profiles and Period 1 contrasts
  python backtest.py split --research    offline short diagnostics on Period 1 only
  python backtest.py split --trace       write both diagnostic directions to bt_trace/
  python backtest.py split               out-of-sample test: first half vs second half of the cache
options (offline runs and split):
  --from=YYYY-MM-DD --to=YYYY-MM-DD      backtest an exact date range (offline)
  --set=name=value                       try a setting without editing config.py, e.g.
                                         --set=trade_longs=true  (longs are off by default)"""

if __name__ == "__main__":
    import sys
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    flags = [a for a in sys.argv[1:] if a.startswith("--")]
    opts = {f.split("=", 1)[0]: f.split("=", 1)[1] for f in flags if "=" in f and not f.startswith("--set=")}
    sets = [f[len("--set="):] for f in flags if f.startswith("--set=")]
    if "--context" in flags:
        if args != ["split"] or set(flags) - {"--offline", "--context"}:
            raise SystemExit("--context requires split with default settings")
        split_test(context=True)
        sys.exit(0)
    if "--early" in flags:
        if args != ["split"] or set(flags) - {"--offline", "--early"}:
            raise SystemExit("--early requires split with default settings")
        split_test(early=True)
        sys.exit(0)
    if "--timing" in flags:
        if args != ["split"] or set(flags) - {"--offline", "--timing"}:
            raise SystemExit("--timing requires split with default settings")
        split_test(timing=True)
        sys.exit(0)
    if "--breakouts" in flags:
        if args != ["split"] or set(flags) - {"--offline", "--breakouts"}:
            raise SystemExit("--breakouts requires split with default settings")
        split_test(breakouts=True)
        sys.exit(0)
    if "--behaviour" in flags:
        if args != ["split"] or set(flags) - {"--offline", "--behaviour"}:
            raise SystemExit("--behaviour requires split with default settings")
        from behaviour import main
        main()
        sys.exit(0)
    known = {"--offline", "--trace", "--research"} | {"--from", "--to"}
    bad = [f for f in flags if f.split("=", 1)[0] not in known and not f.startswith("--set=")]
    if "--research" in flags and (args != ["split"] or set(flags) - {"--offline", "--research"}):
        raise SystemExit("--research requires split with default settings")
    if "--trace" in flags and args != ["split"]:
        raise SystemExit("--trace requires split")
    if bad or (args and args[0] in ("-h", "help")):
        print(USAGE); sys.exit(0)
    if args and args[0] == "download":
        download(int(args[1]) if len(args) > 1 else 6)
    elif args and args[0] == "split":
        split_test(_parse_cfg(sets), "--trace" in flags, "--research" in flags)
    elif "--from" in opts:
        run(offline=True, start_ms=_ms(opts["--from"]),
            end_ms=_ms(opts["--to"]) if "--to" in opts else None, cfg=_parse_cfg(sets))
    else:
        run(months=int(args[0]) if args else 6, offline="--offline" in flags, cfg=_parse_cfg(sets))
