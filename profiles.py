"""Point-in-time daily features for offline short diagnostics. Times are UTC ms."""
from bisect import bisect_right
from collections import defaultdict
from math import log, sqrt
from statistics import median

from data import DAY, HOUR

FEATURES = ("vol7", "vol30", "vol_ratio", "wick", "btc_corr_abs", "btc_beta",
            "efficiency", "break_failure", "bounce", "turnover", "oi_move",
            "funding", "age_days")


def cutoff(trigger):
    """Exclude the entire trigger candle, including when it closes at midnight."""
    return (trigger-HOUR)//DAY*DAY


def series(rows, start, end):
    """Event timestamps in (start, end]."""
    left = bisect_right(rows, start, key=lambda r: r[0])
    right = bisect_right(rows, end, key=lambda r: r[0])
    return rows[left:right]


def daily_vol(rs):
    m = sum(rs)/len(rs)
    return sqrt(24*sum((x-m)**2 for x in rs)/len(rs))


def breakouts(bars):
    """Prior 24h high/low breaks, assessed at the sixth following close."""
    result = []
    for i in range(24, len(bars)-6):
        if bars[i+6].ts-bars[i-24].ts != 30*HOUR:
            continue
        prior = bars[i-24:i]
        high = max(b.high for b in prior)
        low = min(b.low for b in prior)
        if bars[i].close > high:
            result.append((bars[i].ts+HOUR, bars[i+6].close <= high))
        elif bars[i].close < low:
            result.append((bars[i].ts+HOUR, bars[i+6].close >= low))
    return result


def returns(bars):
    return {b.ts+HOUR: log(b.close/a.close) for a,b in zip(bars,bars[1:])
            if b.ts-a.ts == HOUR and min(a.close,b.close)>0}


def profile(day, bars, ret, btc, breaks, oi, funding, launch):
    """Use only closed bars, matured labels and dated events available by day."""
    end = bisect_right(bars,day-HOUR,key=lambda b:b.ts)
    if not end or bars[end-1].ts != day-HOUR:
        return None
    out = {}
    if launch and launch <= day:
        out["age_days"] = (day-launch)/DAY
    def window(n):
        if end < n or bars[end-n].ts != day-n*HOUR:
            return []
        return bars[end-n:end]
    last = window(24)
    if last:
        out["prior_turnover"] = sum(b.turnover for b in last)
    week = window(169)
    if week:
        vals = [ret.get(b.ts+HOUR) for b in week[1:]]
        if None not in vals:
            out["vol7"] = daily_vol(vals)
    fortnight = window(337)
    if fortnight:
        path = sum(abs(a.close-b.close) for a,b in zip(fortnight,fortnight[1:]))
        if path:
            out["efficiency"] = abs(fortnight[-1].close-fortnight[0].close)/path
    month = window(721)
    if month:
        cs = month[1:]
        vals = [ret.get(b.ts+HOUR) for b in cs]
        bench = [btc.get(b.ts+HOUR) for b in cs]
        if None not in vals:
            out["vol30"] = daily_vol(vals)
            if out["vol30"] and "vol7" in out:
                out["vol_ratio"] = out["vol7"]/out["vol30"]
            if None not in bench:
                mx, my = sum(bench)/720, sum(vals)/720
                vx = sum((x-mx)**2 for x in bench)
                vy = sum((y-my)**2 for y in vals)
                cov = sum((x-mx)*(y-my) for x,y in zip(bench,vals))
                if vx and vy:
                    out["btc_corr"] = cov/sqrt(vx*vy)
                    out["btc_corr_abs"] = abs(out["btc_corr"])
                    out["btc_beta"] = cov/vx
        ranges = sum(b.high-b.low for b in cs)
        if ranges:
            out["wick"] = 1-sum(abs(b.open-b.close) for b in cs)/ranges
        chunks = [cs[k:k+24] for k in range(0,720,24)]
        out["turnover"] = median(sum(b.turnover for b in chunk) for chunk in chunks)
        out["bounce"] = median(chunk[-1].close/min(b.low for b in chunk)-1
                               for chunk in chunks if min(b.low for b in chunk)>0)
    mature = series(breaks,day-60*DAY,day-6*HOUR)
    if window(61*24):
        out["break_count"] = len(mature)
        if len(mature)>=10:
            out["break_failure"] = sum(v for _,v in mature)/len(mature)
    # OI is sampled in contract units, not price-multiplied notional.
    events = dict(series(oi,day-30*DAY-1,day))
    shifts = [abs(v/events[t-DAY]-1) for t,v in events.items()
              if events.get(t-DAY,0)>0 and v>0]
    if len(shifts)>=150:
        out["oi_move"] = median(shifts)
    settlements = series(funding,day-30*DAY,day)
    if (len(settlements)>=90 and settlements[0][0]<=day-30*DAY+8*HOUR
            and settlements[-1][0]>=day-8*HOUR
            and all(b[0]-a[0]<=8*HOUR for a,b in zip(settlements,settlements[1:]))):
        out["funding"] = sum(v for _,v in settlements)/90
    return out


def daily_profiles(data, start, end):
    syms,hours,_,funding,oi,meta,_ = data
    btc = returns(hours["BTCUSDT"])
    profiles = defaultdict(dict)
    for i,sym in enumerate(syms,1):
        bars = hours.get(sym,[])
        if not bars:
            continue
        r = returns(bars)
        labels = breakouts(bars)
        launch = int(meta[sym].get("launchTime") or 0)
        for day in range(cutoff(start),end+1,DAY):
            p = profile(day,bars,r,btc,labels,oi[sym],funding[sym],launch)
            if p:
                profiles[day][sym] = p
        if i%50 == 0:
            print("Profiled",i,"of",len(syms),flush=True)
    return profiles


def thresholds(profiles):
    cut = {}
    for day,rows in profiles.items():
        liquid = [p for p in rows.values() if p.get("prior_turnover",0)>=15_000_000]
        limits = {"age_days":180}
        for k in FEATURES[:-1]:
            vals = [p[k] for p in liquid if k in p]
            if len(vals)>=10:
                limits[k] = median(vals)
        cut[day] = limits
    return cut


def group(row, limits, k):
    if k not in row or k not in limits:
        return "unknown"
    return "high" if row[k]>=limits[k] else "low"
