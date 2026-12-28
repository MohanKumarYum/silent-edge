from dataclasses import dataclass
from models import Candle, Snapshot, Signal
from indicators import ema, atr, bb_width, zscore, percentile_rank, median

def flip(candles):
    return [Candle(c.ts, -c.open, -c.low, -c.high, -c.close, c.volume, c.turnover)
            for c in candles]

def flip_signal(sig):
    sig.entry_lo, sig.entry_hi = -sig.entry_hi, -sig.entry_lo
    sig.entry_ref = -sig.entry_ref
    sig.stop, sig.tp1, sig.tp2 = -sig.stop, -sig.tp1, -sig.tp2
    sig.direction = "short"
    return sig

def returns(candles, lookback):
    if len(candles) < lookback + 1:
        return 0.0
    return candles[-1].close / candles[-1 - lookback].close - 1.0

@dataclass
class Regime:
    trend_4h: str
    trend_1d: str
    ret_3bar: float
    state: str
    allow_long: bool
    allow_short: bool
    require_rs_long: bool
    require_rw_short: bool
    label: str

def compute_regime(btc_4h, btc_1d, cfg):
    c4 = [c.close for c in btc_4h]
    c1 = [c.close for c in btc_1d]
    e4 = ema(c4, cfg.btc_ema_period)
    e1 = ema(c1, cfg.btc_ema_period)

    def trend(c, e):
        if c[-1] > e[-1] and e[-1] > e[-1 - cfg.btc_slope_bars]:
            return "up"
        if c[-1] < e[-1] and e[-1] < e[-1 - cfg.btc_slope_bars]:
            return "down"
        return "flat"

    t4, t1 = trend(c4, e4), trend(c1, e1)
    ret3 = returns(btc_4h, 3)

    allow_long = allow_short = True
    req_rs = req_rw = False
    state = "chop"

    if t4 == "down" and ret3 > 0.02:
        state, allow_long, allow_short = "squeeze", True, False
    elif t4 == "down" and ret3 < cfg.btc_3bar_dump_threshold:
        state, allow_long, allow_short = "dump", False, True
    elif t4 == "down" and cfg.btc_3bar_dump_threshold <= ret3 < cfg.btc_3bar_soft_dump:
        state, allow_long, allow_short, req_rs = "grind_down", True, True, True
    elif t4 == "down" and t1 == "down":
        state, allow_long, allow_short = "bear", False, True
    elif t4 == "up" and t1 == "up" and ret3 > cfg.btc_3bar_soft_dump:
        state, allow_long, allow_short, req_rw = "bull", True, True, True
    elif t4 == "up":
        state, allow_long, allow_short, req_rw = "bull_weak", True, True, True
    else:
        state = "chop"

    label = f"BTC 4H {t4} / 1D {t1}, 3-bar {ret3*100:+.1f}%"
    return Regime(t4, t1, ret3, state, allow_long, allow_short,
                  req_rs, req_rw, label)

@dataclass
class LiquidityResult:
    passed: bool
    reason: str
    tier: str
    oi_ratio: float

def liquidity_gate(snap, cfg, is_weekend, now_ms, trace=None):
    floor = cfg.min_turnover_24h_usd * (cfg.weekend_turnover_mult if is_weekend else 1.0)
    if snap.turnover24h < floor:
        _reject(trace, "turnover", snap.turnover24h, ">=", floor)
        return LiquidityResult(False,
            f"24h turnover ${snap.turnover24h/1e6:.1f}M < ${floor/1e6:.1f}M", "Low", 0)
    oi_ratio = snap.open_interest_value / snap.turnover24h if snap.turnover24h else 999
    if oi_ratio > cfg.max_oi_to_turnover:
        _reject(trace, "oi_ratio", oi_ratio, "<=", cfg.max_oi_to_turnover)
        return LiquidityResult(False,
            f"OI/turnover {oi_ratio:.2f} > {cfg.max_oi_to_turnover}", "Low", oi_ratio)
    if snap.spot_turnover24h > 0:
        ds = snap.turnover24h / snap.spot_turnover24h
        if ds > cfg.max_deriv_to_spot:
            _reject(trace, "derivs_spot", ds, "<=", cfg.max_deriv_to_spot)
            return LiquidityResult(False,
                f"derivs/spot {ds:.1f}x > {cfg.max_deriv_to_spot}x", "Low", oi_ratio)
    if snap.launch_time > 0:
        age_days = (now_ms - snap.launch_time) / 86_400_000
    else:
        age_days = 0
    if age_days < cfg.min_listing_age_days:
        if not (snap.turnover24h > cfg.new_listing_turnover_override
                and oi_ratio < cfg.new_listing_oi_override):
            _reject(trace, "listing_days", age_days, ">=", cfg.min_listing_age_days)
            return LiquidityResult(False,
                f"listed {age_days:.0f}d < {cfg.min_listing_age_days}d", "Low", oi_ratio)
    tier = "High" if snap.turnover24h > 100_000_000 and oi_ratio < 0.8 else "Med"
    return LiquidityResult(True, "ok", tier, oi_ratio)

@dataclass
class CrowdResult:
    passed: bool
    state: str
    penalties: int
    detail: dict

def crowding_gate(direction, funding_hist_8h, oi_hist, cfg, trace=None):
    rates = [r for _, r in funding_hist_8h[-90:]]
    current = rates[-1] if rates else 0.0
    last3 = rates[-cfg.funding_block_settlements:]
    sustained_high = (len(last3) == cfg.funding_block_settlements
                      and all(r >= cfg.funding_block_8h for r in last3))
    sustained_low = (len(last3) == cfg.funding_block_settlements
                     and all(r <= -cfg.funding_block_8h for r in last3))
    z = zscore(rates) if len(rates) >= 30 else 0.0
    # Use the same elapsed-time window live and in cached/backtest data.
    oi_change = oi_change_24h(oi_hist)

    penalties = 0
    blocked = False
    state = "Neutral"
    if direction == "long":
        if sustained_high:
            blocked = True
        if z > cfg.funding_z_penalty:
            penalties += 1
        if sustained_high and oi_change > cfg.oi_spike_pct:
            blocked = True
        if oi_change > cfg.oi_spike_pct and not blocked:
            penalties += 1
        if current <= 0.0002 and z < 0:
            state = "Uncrowded"
        elif current >= 0.0005 or (sustained_high and oi_change > cfg.oi_spike_pct):
            state = "Crowded"
    else:
        if sustained_low:
            blocked = True
        if z < -cfg.funding_z_penalty:
            penalties += 1
        if sustained_low and oi_change > cfg.oi_spike_pct:
            blocked = True
        if oi_change > cfg.oi_spike_pct and not blocked:
            penalties += 1
        if current >= -0.0002 and z > 0:
            state = "Uncrowded"
        elif current <= -0.0005 or (sustained_low and oi_change > cfg.oi_spike_pct):
            state = "Crowded"

    if blocked:
        _reject(trace, "sustained_funding", min(last3) if direction == "long" else -max(last3),
                "<", cfg.funding_block_8h)
    return CrowdResult(not blocked, state, penalties,
                       {"funding_8h": current, "z": z, "oi_change": oi_change,
                        "sustained_high": sustained_high, "sustained_low": sustained_low})

def oi_change_24h(oi_hist):
    """Return OI percentage change versus the latest observation >=24h earlier."""
    rows = sorted((int(ts), float(v)) for ts, v in oi_hist if float(v) > 0)
    if len(rows) < 2:
        return 0.0
    latest_ts, latest_value = rows[-1]
    cutoff = latest_ts - 24 * 60 * 60 * 1000
    baseline = next(((ts, value) for ts, value in reversed(rows) if ts <= cutoff), None)
    if baseline is None or baseline[1] <= 0:
        return 0.0
    return latest_value / baseline[1] - 1.0


def swing_highs(highs, w=2):
    """Highs that are the highest of the w bars on each side (real resistance, not every wick)."""
    return [highs[i] for i in range(w, len(highs) - w)
            if highs[i] == max(highs[i - w:i + w + 1])]


def _reject(trace, name, value, op, limit):
    """Record the first failed comparison. Only diagnostic replays can waive it."""
    if trace is not None:
        if getattr(trace, "waive", None) == name:
            return False
        trace.append((name, value, op, limit))
    return True


def _targets_and_validate(entry, stop, tp1_levels, tp2_levels, cfg, trace=None):
    """Build long-oriented targets shared by both setup types.

    Resistance is taken from 4H swing highs only. Using every candle high
    rejected ~94% of otherwise valid setups in a 6-month backtest of the 50
    most liquid coins (33 raw signals vs 127 with swing highs).
    """
    risk = entry - stop
    # abs(): short setups run on sign-flipped (negative) prices, see flip()
    if risk <= 0:
        _reject(trace, "risk", risk, ">", 0)
        return None
    if risk / abs(entry) > getattr(cfg, "max_stop_pct", 0.06):
        if trace is None or _reject(trace, "stop_fraction", risk / abs(entry), "<=", cfg.max_stop_pct):
            return None
    tp1_levels, tp2_levels = swing_highs(tp1_levels), swing_highs(tp2_levels)
    # Nearby resistance (<1R) is not a usable TP1. Fall back to configured TP1.
    valid_tp1 = sorted(p for p in tp1_levels if p >= entry + risk)
    tp1_default = entry + cfg.tp1_r * risk
    tp1 = min(tp1_default, valid_tp1[0]) if valid_tp1 else tp1_default
    # A swing high between 1R and configured TP2 caps TP2.
    valid_tp2 = sorted(p for p in tp2_levels if p >= entry + risk)
    tp2_default = entry + cfg.tp2_r * risk
    tp2 = min(tp2_default, valid_tp2[0]) if valid_tp2 else tp2_default
    r1, r2 = (tp1 - entry) / risk, (tp2 - entry) / risk
    blended_r = 0.5 * r1 + 0.5 * r2
    if tp2 <= tp1:
        _reject(trace, "target_order", r2, ">", r1)
        return None
    if r2 < cfg.min_rr:
        if trace is None or _reject(trace, "tp2_r", r2, ">=", cfg.min_rr):
            return None
    if blended_r < getattr(cfg, "min_blended_rr", 1.5):
        if trace is None or _reject(trace, "blended_r", blended_r, ">=", cfg.min_blended_rr):
            return None
    return tp1, tp2, r2


def _detect_setup_a_long(c1h, c4h, cfg, trace=None, *, mirrored=False):
    if len(c1h) < 30 or len(c4h) < 60:
        _reject(trace, "history_1h" if len(c1h) < 30 else "history_4h",
                len(c1h) if len(c1h) < 30 else len(c4h), ">=", 30 if len(c1h) < 30 else 60)
        return None
    closes4 = [c.close for c in c4h]
    ema50 = ema(closes4, 50)
    if closes4[-1] <= ema50[-1]:
        _reject(trace, "trend", closes4[-1], ">", ema50[-1])
        return None
    if ema50[-1] <= ema50[-1 - cfg.btc_slope_bars]:
        _reject(trace, "slope", ema50[-1], ">", ema50[-1 - cfg.btc_slope_bars])
        return None
    atr4_arr = atr([c.high for c in c4h], [c.low for c in c4h], closes4, 14)
    atr4 = atr4_arr[-1]
    if atr4 is None:
        return None
    atr4_pct = atr4 / abs(closes4[-1])     # abs(): shorts use flipped negative prices

    look = c4h[-20:]
    sh_idx = max(range(len(look)), key=lambda i: look[i].high)
    swing_high = look[sh_idx].high
    after = look[sh_idx:]
    if len(after) < 2:
        _reject(trace, "swing_age", len(after) - 1, ">=", 1)
        return None
    min_close = min(c.close for c in after)
    if (swing_high - min_close) / abs(swing_high) > cfg.pullback_max_drawdown_atr * atr4_pct:
        if trace is None or _reject(trace, "pullback", (swing_high - min_close) / abs(swing_high) / atr4_pct, "<=", cfg.pullback_max_drawdown_atr):
            return None
    if max(abs(c.close - c.open) for c in after) > cfg.pullback_max_bar_body_atr * atr4:
        if trace is None or _reject(trace, "pullback_body", max(abs(c.close - c.open) for c in after) / atr4, "<=", cfg.pullback_max_bar_body_atr):
            return None

    before = look[max(0, sh_idx - 5):sh_idx]
    if before:
        before_low = min(c.low for c in before)
        if (swing_high - before_low) / atr4 > cfg.late_impulse_atr:
            if trace is None or _reject(trace, "late_impulse", (swing_high - before_low) / atr4, "<=", cfg.late_impulse_atr):
                return None

    closes1 = [c.close for c in c1h]
    atr1_arr = atr([c.high for c in c1h], [c.low for c in c1h], closes1, 14)
    atr1 = atr1_arr[-1]
    if atr1 is None:
        return None
    # The sweep may happen on any of the last reclaim_max_bars + 1 bars, so the level
    # being swept is set by the 12 bars before those (they must not overlap).
    nb = cfg.reclaim_max_bars + 1
    recent_low = min(c.low for c in c1h[-(12 + nb):-nb])

    sweep_low = None
    for k in range(nb, 0, -1):
        if k >= len(c1h):
            continue
        bar = c1h[-k]
        if bar.low < recent_low - cfg.sweep_atr * atr1:
            if sweep_low is None or bar.low < sweep_low:
                sweep_low = bar.low
    if sweep_low is None:
        if trace is None:
            return None
        if not atr1:
            _reject(trace, "atr1", 0, ">", 0)
            return None
        low = min(c.low for c in c1h[-nb:])
        if _reject(trace, "sweep", (recent_low - low) / atr1, ">", cfg.sweep_atr):
            return None
        sweep_low = low

    last = c1h[-1]
    if last.close <= recent_low:
        _reject(trace, "reclaim", last.close, ">", recent_low)
        return None
    rng = last.high - last.low
    # The reclaim candle must close in the top reclaim_close_top_pct of its range
    # (0.30 = top 30%, i.e. at least 70% of the way from low to high).
    if rng <= 0 or (last.close - last.low) / rng < 1.0 - cfg.reclaim_close_top_pct:
        if trace is None or _reject(trace, "close_position", (last.close - last.low) / rng if rng else 0, ">=", 1 - cfg.reclaim_close_top_pct):
            return None
    vol_med = median([c.volume for c in c1h[-21:-1]])
    if vol_med == 0 or last.volume < cfg.reclaim_vol_mult * vol_med:
        if trace is None or _reject(trace, "volume", last.volume / vol_med if vol_med else 0, ">=", cfg.reclaim_vol_mult):
            return None
    if rng > cfg.news_candle_atr * atr1:
        if trace is None or _reject(trace, "news_range", rng / atr1, "<=", cfg.news_candle_atr):
            return None
    if last.close > recent_low + cfg.extended_atr * atr4:
        if trace is None or _reject(trace, "extension", (last.close - recent_low) / atr4, "<=", cfg.extended_atr):
            return None

    entry = last.close
    buffer = max(cfg.stop_buffer_atr * atr1, cfg.stop_buffer_pct * abs(entry))
    stop = sweep_low - buffer
    risk = entry - stop
    if risk <= 0:
        _reject(trace, "risk", risk, ">", 0)
        return None

    targets = _targets_and_validate(
        entry, stop,
        [c.high for c in c4h[-40:]],
        [c.high for c in c4h[-60:]], cfg, trace)
    if targets is None:
        return None
    tp1, tp2, rr = targets

    half = min(0.15 * atr1, 0.002 * abs(entry))
    if mirrored:
        why = (f"4H downtrend intact. Price reached {-sweep_low:.8g} then closed "
               f"back below the prior high on {last.volume/vol_med:.1f}x volume.")
    else:
        why = (f"4H uptrend intact; swept {sweep_low:.4g} and reclaimed on "
               f"{last.volume/vol_med:.1f}x volume.")
    return Signal("", "long", "A", "", entry - half, entry + half, entry,
                  stop, tp1, tp2, rr, "", "", "", "", why, 0, atr4, atr1)

def detect_setup_a(symbol, c1h, c4h, cfg, direction, trace=None):
    if direction == "long":
        s = _detect_setup_a_long(c1h, c4h, cfg, trace)
    else:
        s = _detect_setup_a_long(flip(c1h), flip(c4h), cfg, trace, mirrored=True)
        if s:
            flip_signal(s)
    if s:
        s.symbol = symbol
    return s

def _detect_setup_b_long(c1h, c4h, cfg, trace=None, *, mirrored=False):
    if len(c4h) < 60 or len(c1h) < 30:
        _reject(trace, "history_4h" if len(c4h) < 60 else "history_1h",
                len(c4h) if len(c4h) < 60 else len(c1h), ">=", 60 if len(c4h) < 60 else 30)
        return None
    closes4 = [c.close for c in c4h]
    atr4_arr = atr([c.high for c in c4h], [c.low for c in c4h], closes4, 14)
    atr4 = atr4_arr[-1]
    if atr4 is None:
        return None

    coil_len = None
    for n in range(cfg.coil_max_bars, cfg.coil_min_bars - 1, -1):
        if len(c4h) < n + 5:
            continue
        seg = c4h[-n:]
        width = max(c.high for c in seg) - min(c.low for c in seg)
        if width <= cfg.coil_max_range_atr * atr4:
            coil_len = n
            break
    if coil_len is None:
        if trace is None:
            return None
        if atr4 == 0 or cfg.coil_min_bars + 5 > len(c4h):
            _reject(trace, "coil_data", 0, "==", 1)
            return None
        if _reject(trace, "coil_range", width / atr4, "<=", cfg.coil_max_range_atr):
            return None
        coil_len = cfg.coil_min_bars
    seg = c4h[-coil_len:]
    ceiling = max(c.high for c in seg)
    floor = min(c.low for c in seg)

    bbw = [w for w in bb_width(closes4, 20, 2.0)[-180:] if w is not None]
    cur_bbw = bb_width(closes4, 20, 2.0)[-1]
    if not bbw or cur_bbw is None:
        _reject(trace, "band_data", 0, "==", 1)
        return None
    if percentile_rank(bbw, cur_bbw) > cfg.coil_bb_width_pctile:
        if trace is None or _reject(trace, "compression", percentile_rank(bbw, cur_bbw), "<=", cfg.coil_bb_width_pctile):
            return None

    touches = sum(1 for c in seg if abs(c.high - ceiling) <= 0.15 * atr4)
    if touches < cfg.level_touches:
        if trace is None or _reject(trace, "touches", touches, ">=", cfg.level_touches):
            return None

    closes1 = [c.close for c in c1h]
    atr1_arr = atr([c.high for c in c1h], [c.low for c in c1h], closes1, 14)
    atr1 = atr1_arr[-1]
    if atr1 is None:
        return None
    last = c1h[-1]
    if last.close <= ceiling + cfg.breakout_atr * atr1:
        if trace is None or _reject(trace, "breakout", (last.close - ceiling) / atr1 if atr1 else 0, ">", cfg.breakout_atr):
            return None
    body = abs(last.close - last.open)
    if body > cfg.breakout_max_body_atr * atr1:
        if trace is None or _reject(trace, "body", body / atr1 if atr1 else float("inf"), "<=", cfg.breakout_max_body_atr):
            return None
    vol_med = median([c.volume for c in c1h[-21:-1]])
    if vol_med == 0 or last.volume < cfg.breakout_vol_mult * vol_med:
        if trace is None or _reject(trace, "volume", last.volume / vol_med if vol_med else 0, ">=", cfg.breakout_vol_mult):
            return None
    if (last.high - last.low) > cfg.news_candle_atr * atr1:
        if trace is None or _reject(trace, "news_range", (last.high - last.low) / atr1, "<=", cfg.news_candle_atr):
            return None

    prior_highs = [c.high for c in c4h[-60:-coil_len] if c.high > ceiling]
    if prior_highs:
        wall = min(prior_highs)
        if wall - ceiling < cfg.wall_atr * atr4:
            if sum(1 for h in prior_highs if abs(h - wall) <= 0.15 * atr4) >= 2:
                if trace is None or _reject(trace, "wall", (wall - ceiling) / atr4, ">=", cfg.wall_atr):
                    return None

    entry = last.close
    buffer = max(cfg.stop_buffer_atr * atr1, cfg.stop_buffer_pct * abs(entry))
    stop = floor - buffer
    risk = entry - stop
    if risk <= 0:
        _reject(trace, "risk", risk, ">", 0)
        return None

    targets = _targets_and_validate(
        entry, stop,
        [c.high for c in c4h[-40:]],
        [c.high for c in c4h[-60:]], cfg, trace)
    if targets is None:
        return None
    tp1, tp2, rr = targets

    half = min(0.15 * atr1, 0.002 * abs(entry))
    if mirrored:
        why = (f"After {coil_len} four-hour candles in a tight range, price closed "
               f"below {-ceiling:.8g} on {last.volume/vol_med:.1f}x volume.")
    else:
        why = (f"Tight {coil_len}-bar 4H coil pressing {ceiling:.4g}; "
               f"broke out on {last.volume/vol_med:.1f}x volume.")
    return Signal("", "long", "B", "", entry - half, entry + half, entry,
                  stop, tp1, tp2, rr, "", "", "", "", why, 0, atr4, atr1)

def detect_setup_b(symbol, c1h, c4h, cfg, direction, trace=None):
    if direction == "long":
        s = _detect_setup_b_long(c1h, c4h, cfg, trace)
    else:
        s = _detect_setup_b_long(flip(c1h), flip(c4h), cfg, trace, mirrored=True)
        if s:
            flip_signal(s)
    if s:
        s.symbol = symbol
    return s

def detect_forming_coil(c4h, cfg):
    if len(c4h) < cfg.coil_max_bars + 5:
        return None
    closes4 = [c.close for c in c4h]
    atr4 = atr([c.high for c in c4h], [c.low for c in c4h], closes4, 14)[-1]
    if atr4 is None:
        return None
    for n in range(cfg.coil_max_bars, cfg.coil_min_bars - 1, -1):
        seg = c4h[-n:]
        width = max(c.high for c in seg) - min(c.low for c in seg)
        if width <= cfg.coil_max_range_atr * atr4:
            return {"bars": n, "ceiling": max(c.high for c in seg),
                    "floor": min(c.low for c in seg), "atr4": atr4}
    return None

def detect_forming_sweep(c1h, cfg):
    if len(c1h) < 30:
        return None
    closes1 = [c.close for c in c1h]
    atr1 = atr([c.high for c in c1h], [c.low for c in c1h], closes1, 14)[-1]
    if atr1 is None:
        return None
    recent_low = min(c.low for c in c1h[-14:-2])
    last = c1h[-1]
    if last.low < recent_low - cfg.sweep_atr * atr1 and last.close <= recent_low:
        return {"sweep_low": last.low, "reclaim_level": recent_low, "atr1": atr1}
    return None

def rs_flag(coin_4h, btc_4h, lookback=6, thr=0.02):
    if len(coin_4h) < lookback + 1 or len(btc_4h) < lookback + 1:
        return "NONE"
    cr = returns(coin_4h, lookback)
    br = returns(btc_4h, lookback)
    diff = cr - br
    if diff >= thr:
        return "RS"
    if diff <= -thr:
        return "RW"
    return "NONE"

def grade_signal(sig, cfg, rs, crowd, penalties, oi_ratio, trace=None):
    if sig.rr < cfg.min_rr:
        _reject(trace, "grade_rr", sig.rr, ">=", cfg.min_rr)
        return None
    if penalties > 2:
        _reject(trace, "penalties", penalties, "<=", 2)
        return None
    expected_rs = "RS" if sig.direction == "long" else "RW"
    aplus = (sig.rr >= cfg.aplus_rr
             and rs == expected_rs
             and crowd == "Uncrowded"
             and oi_ratio < 0.8
             and penalties == 0)
    return "A+" if aplus else "A"
