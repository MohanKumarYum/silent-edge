"""Offline, one-change short experiments. Never imported by live.py."""
from bisect import bisect_right
from dataclasses import asdict, replace
from pathlib import Path
from statistics import median
import json

import backtest as bt
from config import Config
from data import DAY, HOUR
from engine import compute_regime, detect_setup_a, detect_setup_b, returns
from funnel import Replay

OUT = Path("bt_trace/research")
CFG = Config()
A_CHECKS = {"volume", "news_range", "late_impulse", "pullback", "pullback_body",
            "extension", "close_position", "sweep"}
B_CHECKS = {"coil_range", "compression", "body", "volume", "touches", "wall", "news_range"}
POST = {
    "no_oi_ratio": replace(CFG, max_oi_to_turnover=float("inf")),
    "no_age": replace(CFG, min_listing_age_days=0),
    "no_funding_block": replace(CFG, funding_block_8h=float("inf")),
}
FLOORS = {
    "floor_10m": replace(CFG, min_turnover_24h_usd=10_000_000),
    "no_weekend_premium": replace(CFG, weekend_turnover_mult=1),
}


def regime_map(data):
    four = data[2]["BTCUSDT"]
    days = bt._daily_from_hourly(data[1]["BTCUSDT"])
    closes = [c.ts + DAY for c in days]
    result = {}
    for j in range(59, len(four)):
        t = four[j].ts + 4*HOUR
        n = bisect_right(closes, t)
        if n >= 60:
            result[t] = compute_regime(four[max(0, j-198):j+1], days[max(0,n-199):n], CFG)
    return result


def admission(turnover, weekend, reg, diff):
    """Return all single relaxations admitting this hour, or baseline only."""
    allowed = []
    if turnover < CFG.min_turnover_24h_usd * (CFG.weekend_turnover_mult if weekend else 1):
        if turnover >= 10_000_000 * (CFG.weekend_turnover_mult if weekend else 1):
            allowed.append("floor_10m")
        if weekend and turnover >= CFG.min_turnover_24h_usd:
            allowed.append("no_weekend_premium")
        if not allowed:
            return []
    if not reg.allow_short:
        return [] if allowed else ["no_regime"]
    if reg.require_rw_short and diff > -CFG.rs_threshold:
        if allowed:
            return []
        return ["no_rw", "rw_1pct"] if diff <= -.01 else ["no_rw"]
    return allowed or ["base"]


def prior_map(four, j, t):
    """Only a simultaneous close embeds this hour in the latest closed 4H bar."""
    if four[j].ts + 4*HOUR == t:
        j -= 1
    return four[max(0,j-198):j+1]


def changes(sym, one, four, j, t, a, b):
    """Only the first failed check can be solely responsible for blocking a setup."""
    window = four[max(0,j-198):j+1]
    if b and b[0][0] == "coil_range":
        # A shorter (or wider) coil must still break the six-bar low on volume.
        # This cheap necessary condition avoids recomputing band widths at every hour.
        if (one[-1].close < min(c.low for c in window[-6:]) and
                one[-1].volume >= CFG.breakout_vol_mult * median(c.volume for c in one[-21:-1])):
            alt = detect_setup_b(sym, one, window, replace(CFG, coil_min_bars=6), "short")
            if alt:
                yield "B_min_6", alt
            wider = detect_setup_b(sym, one, window, CFG, "short", trace=Replay("coil_range"))
            if wider:
                yield "B_without_coil_range", wider
    for prefix, failures, checks, detector in (
        ("A", a, A_CHECKS, detect_setup_a), ("B", b, B_CHECKS, detect_setup_b)
    ):
        if not failures or failures[0][0] not in checks:
            continue
        check = failures[0][0]
        if check == "coil_range":
            continue
        if check == "volume" and failures[0][1] == 0:
            continue
        alt = detector(sym, one, window, CFG, "short", trace=Replay(check))
        if alt:
            yield prefix + "_without_" + check, alt
    if b and four[j].ts + 4*HOUR == t:
        alt = detect_setup_b(sym, one, prior_map(four, j, t), CFG, "short")
        if alt:
            yield "B_prior_map", alt


def scan(data, start, end, path):
    syms, hours, fours = data[:3]
    regimes = regime_map(data)
    with path.open("w") as f:
        for number, sym in enumerate(syms, 1):
            if number % 50 == 0:
                print(f"Scanned {number-1}/{len(syms)} symbols", flush=True)
            bars, four = hours[sym], fours[sym]
            if len(bars)<200 or len(four)<80:
                continue
            last_j = None
            for i in range(100,len(bars)):
                t = bars[i].ts + HOUR
                if t < start:
                    continue
                if t > end:
                    break
                turnover = sum(c.turnover for c in bars[i-23:i+1])
                if turnover < 10_000_000:
                    continue
                weekend = (t//DAY + 3) % 7 >= 5
                if weekend and turnover < 15_000_000:
                    continue
                j = bt._slice_4h(four,t)
                if j < 60:
                    continue
                if j != last_j:
                    window = four[max(0,j-198):j+1]
                    reg = regimes.get(four[j].ts + 4*HOUR)
                    last_j = j
                if not reg:
                    continue
                diff = returns(window,6) - returns(bt.btc_upto(fours["BTCUSDT"],t,199),6)
                routes = admission(turnover, weekend, reg, diff)
                if not routes:
                    continue
                rs = "RW" if diff <= -CFG.rs_threshold else ("RS" if diff >= CFG.rs_threshold else "NONE")
                one = bars[i-98:i+1]
                a, b = [], []
                sig = detect_setup_a(sym, one, window, CFG, "short", a) or detect_setup_b(
                    sym, one, window, CFG, "short", b)

                def save(name, candidate, cfg):
                    candidate.ts = t
                    if not bt.qualify_signal(candidate, one, rs, reg.label, data, cfg):
                        if name.startswith("A_without_") and sig and sig.setup == "B":
                            # An earlier successful A now takes priority even if it fails a later gate.
                            f.write(json.dumps([name, i, {"remove": [sym, t]}])+"\n")
                        return False
                    f.write(json.dumps([name, i, asdict(candidate)])+"\n")
                    return True

                if sig:
                    for route in routes:
                        passed = save(route, sig, FLOORS.get(route, CFG))
                        if route == "base" and not passed:
                            for name, config in POST.items():
                                save(name, sig, config)
                if routes == ["base"] and a:
                    for name, alt in changes(sym, one, four, j, t, a, b):
                        save(name, alt, CFG)


def study(data, start, end):
    OUT.mkdir(parents=True, exist_ok=True)
    tmp = OUT / "p1_candidates.tmp"
    scan(data, start, end, tmp)
    path = tmp.replace(OUT / "p1_candidates.jsonl")
    from research_report import analyse
    return analyse(data, start, end, path)
