"""Offline entry delay diagnostic. Never regenerate signals from delayed prices."""
import csv
from collections import defaultdict
from pathlib import Path
from statistics import mean
from types import SimpleNamespace

from audit_fills import FIVE, load_5m
from backtest import simulate, SLIP
from breakout_study import candidates
from config import Config
from data import HOUR, DAY
from indicators import atr
from profiles import series

ROOT = Path("bt_trace/timing")
ARCHIVE = Path("../ohlc/candle_lab/phase6/5m")


def replay(bars, sig, funding, step, minutes):
    """bars begins at the first eligible open and ends at the fixed deadline."""
    k = minutes*60000//step
    entry = bars[k].open*(1-SLIP)
    initial = bars[0].open*(1-SLIP)
    stop = any(b.high>=sig.stop for b in bars[:k]) or bars[k].open>=sig.stop
    target = any(b.low<=sig.tp1 for b in bars[:k]) or entry<=sig.tp1
    row = dict(symbol=sig.symbol, signal=sig.ts, minutes=minutes, net=0., fixed=0.,
               used=100*(initial-entry)/(initial-sig.tp2), status='filled')
    if stop or target:
        row['status'] = 'both' if stop and target else 'stop' if stop else 'target'
        return row
    tr = simulate(bars,k-1,sig,funding,max_bars=len(bars)-k,bar_ms=step)
    risk = sig.stop-entry
    # Full remaining window, independent of execution. No assumed intrabar path.
    window = bars[k:]
    row.update(net=tr['r'], fixed=tr['r']*risk/(sig.stop-initial),
               rr=(entry-sig.tp2)/risk, stopped=tr['stopped'],
               loss_stop=tr['stopped'] and not tr['tp1_hit'],
               mfe=100*(entry-min(b.low for b in window))/entry,
               mae=100*(max(b.high for b in window)-entry)/entry,
               exit=tr['exit_ts'])
    return row


def daily(hours,start,end,funding):
    cfg = Config()
    for name,_,t,i,_ in candidates(hours,24,start,end):
        if name!='short_daily' or i+72>len(hours) or t+72*HOUR>end:
            continue
        prev = hours[i-100:i]
        entry = prev[-1].close
        vol = atr([x.high for x in prev],[x.low for x in prev],[x.close for x in prev])[-1]
        stop = max(x.high for x in prev[-24:])+max(cfg.stop_buffer_atr*vol,cfg.stop_buffer_pct*entry)
        risk = stop-entry
        if risk>cfg.max_stop_pct*entry:
            continue
        events = series(funding,t-8*HOUR-1,t+80*HOUR)
        if (not events or events[0][0]>t or events[-1][0]<t+72*HOUR or
                any(b[0]-a[0]>8*HOUR for a,b in zip(events,events[1:]))):
            continue
        yield SimpleNamespace(direction='short',ts=t,setup='daily',grade='?',
                              stop=stop,tp1=entry-cfg.tp1_r*risk,
                              tp2=entry-cfg.tp2_r*risk,rr=cfg.tp2_r)


def summarize(rows):
    filled = [r for r in rows if r['status']=='filled']
    result = dict(n=len(rows),fills=len(filled),mean_R=mean(r['net'] for r in rows),
                  fixed_R=mean(r['fixed'] for r in rows))
    for status in ('stop','target','both'):
        result[status+'_miss'] = sum(r['status']==status for r in rows)
    for k in ('net','used','rr','mfe','mae','stopped','loss_stop'):
        result[k] = mean(r[k] for r in filled) if filled else None
    return result


def save(name,rows):
    if not rows:
        return
    with (ROOT/name).open('w',newline='') as f:
        writer = csv.DictWriter(f,fieldnames=list(dict.fromkeys(k for r in rows for k in r)))
        writer.writeheader()
        writer.writerows(rows)


def study(data,start,end,trades,archive=False):
    ROOT.mkdir(exist_ok=True,parents=True)
    step = FIVE if archive else HOUR
    label = 'archive' if archive else 'p1'
    delays = (0,5,15,30,60,120,240) if archive else (0,60,120,240)
    selected = defaultdict(list)
    refs = {}
    for tr in trades:
        sig = tr['signal']
        selected[sig.symbol].append(sig)
        refs[sig.symbol,sig.ts] = tr['r']
    groups = defaultdict(list)
    for sym in sorted(data[0]):
        if archive and not (ARCHIVE/(sym+'.csv.gz')).exists():
            continue
        hours = [b for b in data[1][sym] if b.ts+HOUR<=end]
        funding = data[3][sym]
        bars = load_5m(ARCHIVE,sym) if archive else hours
        if not bars:
            continue
        ix = {b.ts:i for i,b in enumerate(bars)}
        signals = [('scanner',s) for s in selected[sym]]
        for sig in daily(hours,start,end,funding):
            sig.symbol = sym
            signals.append(('daily',sig))
        for kind,sig in signals:
            t = sig.ts
            if t not in ix or t+72*HOUR>end:
                continue
            i = ix[t]
            n = 72*HOUR//step
            window = bars[i:i+n]
            if len(window)!=n or any(b.ts!=t+j*step for j,b in enumerate(window)):
                continue
            if not sig.tp1 < window[0].open*(1-SLIP) or window[0].open>=sig.stop:
                continue
            for minutes in delays:
                r = replay(window,sig,funding,step,minutes)
                if kind=='scanner' and not archive and minutes==0:
                    assert abs(r['net']-refs[sym,t])<1e-9
                groups[kind,minutes].append(dict(sample=kind,**r))
    save(label+'_observations.csv',[r for rows in groups.values() for r in rows])
    save(label+'_results.csv',[dict(sample=k,minutes=m,**summarize(rows))
                               for (k,m),rows in sorted(groups.items())])
