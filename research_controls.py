"""Randomisation diagnostics, never a source of trading signals."""
from bisect import bisect_right
from collections import defaultdict
from dataclasses import replace
from functools import lru_cache
import random
from statistics import mean

import backtest as bt
from data import DAY, HOUR
from engine import liquidity_gate, crowding_gate, rs_flag
from research import CFG, regime_map


def control_signal(sig, sym, ts, price):
    """Match direction, stop percentage and TP multiples at the peer's close."""
    factor = price / sig.entry_ref
    return replace(sig, symbol=sym, ts=ts, entry_ref=price,
                   entry_lo=sig.entry_lo*factor, entry_hi=sig.entry_hi*factor,
                   stop=sig.stop*factor, tp1=sig.tp1*factor, tp2=sig.tp2*factor)


def benchmark(trades, data, end, draws=2000):
    syms, hours, fours, funding, oi, meta, start = data
    regimes = regime_map(data)
    rng = random.Random(20261228)
    alerts = defaultdict(set)
    for tr in trades:
        sig = tr["signal"]
        alerts[sig.ts].add(sig.symbol)

    @lru_cache(maxsize=50000)
    def eligible(sym, t):
        bars = hours[sym]
        i = bisect_right(bars,t-HOUR,key=lambda c:c.ts)-1
        if i < 100 or bars[i].ts+HOUR != t:
            return None
        # Require complete outcome data for all candidates before comparison.
        if i+72 >= len(bars) or bars[i+72].ts != t+71*HOUR or t+72*HOUR>end:
            return None
        weekend = (t//DAY+3)%7>=5
        last = bars[i-23:i+1]
        if sum(c.turnover for c in last)<CFG.min_turnover_24h_usd:
            return None
        four = fours[sym]
        j = bt._slice_4h(four,t)
        if j<60:
            return None
        reg = regimes.get(four[j].ts+4*HOUR)
        if not reg or not reg.allow_short:
            return None
        if reg.require_rw_short and rs_flag(four[j-6:j+1],bt.btc_upto(fours["BTCUSDT"],t,7),
                                             6,CFG.rs_threshold)!="RW":
            return None
        fund, interest = funding[sym], oi[sym]
        k = bisect_right(fund,t,key=lambda x:x[0])
        m = bisect_right(interest,t,key=lambda x:x[0])
        rates = fund[max(0,k-90):k]
        hist = interest[max(0,m-10):m]
        snap = bt._make_snapshot(sym,t,last,rates,hist,meta[sym])
        if not liquidity_gate(snap,CFG,weekend,t).passed:
            return None
        rates8 = [(ts,r*480/snap.funding_interval_min) for ts,r in rates]
        if not crowding_gate("short",rates8,hist,CFG).passed:
            return None
        return i,reg.state

    def play(sig, sym, ts, i):
        bars=hours[sym]
        proxy=control_signal(sig,sym,ts,bars[i].close)
        tr=bt.simulate(bars,i,proxy,funding[sym])
        return tr["r"] if tr else None

    results, details=[],[]
    for mode in ("same_hour_other_coin", "same_coin_other_time", "same_coin_same_regime"):
        sums=[0.]*draws
        actual=[]
        for tr in trades:
            sig=tr["signal"]
            own=eligible(sig.symbol,sig.ts)
            if not own:
                continue
            if mode=="same_hour_other_coin":
                candidates=[(s,sig.ts) for s in syms if s not in alerts[sig.ts]]
            else:
                block=start+((sig.ts-start)//(30*DAY))*(30*DAY)
                first=((block+HOUR-1)//HOUR)*HOUR
                candidates=[(sig.symbol,t) for t in range(first,min(block+30*DAY,end),HOUR)
                            if sig.symbol not in alerts.get(t,())]
            pool=[]
            for sym,t in candidates:
                peer=eligible(sym,t)
                if not peer or (mode=="same_coin_same_regime" and peer[1]!=own[1]):
                    continue
                value=play(sig,sym,t,peer[0])
                if value is not None:
                    pool.append(value)
            if not pool:
                continue
            actual.append(tr["r"])
            for i,x in enumerate(rng.choices(pool,k=draws)):
                sums[i]+=x
            details.append(dict(control=mode,ts=sig.ts,symbol=sig.symbol,regime=own[1],
                                pool=len(pool),actual=tr["r"],peer_mean=mean(pool)))
        if not actual:
            continue
        draws_r=sorted(x/len(actual) for x in sums)
        results.append(dict(control=mode,n=len(actual),actual=mean(actual),control_mean=mean(draws_r),
                            p025=draws_r[int(.025*draws)],p975=draws_r[int(.975*draws)],
                            fraction_ge_actual=sum(x>=mean(actual) for x in draws_r)/draws))
    return results, details
