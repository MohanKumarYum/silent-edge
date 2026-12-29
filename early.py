"""Pre-alert research. Later alert labels are assigned only after simulation."""
from bisect import bisect_right
from collections import defaultdict
from dataclasses import replace
from pathlib import Path
import csv

import backtest as bt
from audit_fills import FIVE, load_5m
from breakout_study import combine
from data import HOUR, DAY
from engine import detect_setup_a, detect_setup_b, rs_flag
from research import CFG, regime_map
from research_report import scenarios, write
from timing import ARCHIVE

OUT = Path("bt_trace/early")


def partial(bars, i):
    """At the boundary after i five-minute bars, use only the preceding day."""
    if i<288:
        return None
    t = bars[i-1].ts+FIVE
    n = t%HOUR//FIVE or 12
    window = bars[i-288:i]
    if any(x.ts!=t-DAY+j*FIVE for j,x in enumerate(window)):
        return None
    return combine(window[-n:]), sum(x.turnover for x in window)


def label(alerts,sym,t,horizon):
    times = alerts.get(sym,[])
    i = bisect_right(times,t)
    if i<len(times) and times[i]<=t+horizon:
        return (times[i]-t)//60000


def index(trades):
    times = defaultdict(list)
    for tr in trades:
        times[tr['symbol']].append(tr['signal'].ts)
    for v in times.values():
        v.sort()
    return times


def record(tr,alerts,horizon):
    s = tr['signal']
    return dict(symbol=s.symbol,ts=s.ts,setup=s.setup,net=tr['r'],
                stopped=tr['stopped'],tp1=tr['tp1_hit'],entry=s.entry_ref,
                stop=s.stop,tp2=s.tp2,lead=label(alerts,s.symbol,s.ts,horizon))


def hourly(data,start,end,reference):
    path = Path('bt_trace/research/p1_candidates.jsonl')
    groups = {}
    for name,gated,cfg,_ in scenarios(path):
        if name not in ('base','A_without_volume'):
            continue
        for sym,i,sig in gated:
            if data[1][sym][i].ts+HOUR!=sig.ts or not start<=sig.ts<=end:
                raise ValueError('Candidate cache misaligned. Rebuild split --research and --trace.')
        trades = bt.apply_cooldown_and_simulate(gated,data[1],data[3],cfg)
        groups[name] = [tr for tr in trades if tr['exit_ts']<=end]
    base = groups['base']
    def identities(rows):
        return {(tr['symbol'],tr['signal'].ts,tr['setup']):tr['r'] for tr in rows}
    if identities(base)!=identities([tr for tr in reference if tr['exit_ts']<=end]):
        raise ValueError('Refresh split --research and --trace for this cache')
    alerts = index(base)
    requested = {}
    for tr in base:
        s = tr['signal']
        for h in (4,2,1,0):
            requested.setdefault((s.symbol,s.ts-h*HOUR),[]).append(
                dict(symbol=s.symbol,alert=s.ts,setup=s.setup,hours_before=h,
                     state='below turnover or unavailable'))
    with open('bt_trace/period1.csv') as f:
        for r in csv.DictReader(f):
            if r['direction']!='short':
                continue
            for row in requested.get((r['symbol'],int(r['ts'])),[]):
                row['state'] = (r[row['setup'].lower()+'_check'] if r['stage']=='setups'
                                else r['check'] or r['stage'])
    rows = [x for v in requested.values() for x in v]
    if any(x['state']!='trade' for x in rows if not x['hours_before']):
        raise ValueError('Funnel does not match this split')
    write(OUT/'hourly_states.csv',rows)
    original = identities(base)
    extra = []
    for tr in groups['A_without_volume']:
        sig = tr['signal']
        if (sig.symbol,sig.ts,sig.setup) not in original:
            extra.append(dict(record(tr,alerts,4*HOUR),complete=sig.ts+4*HOUR<=end))
    write(OUT/'hourly_extra.csv',extra)
    return [dict(variant=k,n=len(v),net_R=sum(x['r'] for x in v)) for k,v in groups.items()]


def check(sym,one,t,total,data,regimes):
    weekend = (t//DAY+3)%7>=5
    if total<CFG.min_turnover_24h_usd*(CFG.weekend_turnover_mult if weekend else 1):
        return 'turnover',None
    four = data[2][sym]
    j = bt._slice_4h(four,t)
    if j<60:
        return 'history',None
    reg = regimes.get(four[j].ts+4*HOUR)
    if not reg or not reg.allow_short:
        return 'regime',None
    window = four[max(0,j-198):j+1]
    rs = rs_flag(window,bt.btc_upto(data[2]['BTCUSDT'],t),6,CFG.rs_threshold)
    if reg.require_rw_short and rs!='RW':
        return 'relative',None
    a,b = [],[]
    sig = detect_setup_a(sym,one,window,CFG,'short',a) or detect_setup_b(
        sym,one,window,CFG,'short',b)
    if not sig:
        return '/'.join(x[0][0] if x else '?' for x in (a,b)),None
    sig.ts = t
    # Snapshot turnover uses only the final 24 elements. A partial hour needs
    # the extra fraction of the oldest hour, already measured from 5m bars.
    snapshot = [replace(one[-1],turnover=total)]
    if not bt.qualify_signal(sig,snapshot,rs,reg.label,data,CFG):
        return 'final gates',None
    return 'qualified',sig


def archive(data,start,end):
    regimes = regime_map(data)
    results = defaultdict(list)
    states = {}
    coverage = []
    for sym in data[0]:
        if not (ARCHIVE/(sym+'.csv.gz')).exists():
            continue
        bars = load_5m(ARCHIVE,sym)
        if not bars:
            continue
        hours = data[1][sym]
        ix = {b.ts:i for i,b in enumerate(hours)}
        gated = defaultdict(list)
        valid = 0
        # Common support: all snapshots plus 72h after the normal close.
        run = 0
        for i,x in enumerate(bars):
            run = run+1 if i and x.ts==bars[i-1].ts+FIVE else 1
            if run<288+6+864:
                continue
            t = x.ts+FIVE-72*HOUR
            if t%HOUR or t<start+HOUR or x.ts+FIVE>end:
                continue
            j = ix.get(t-HOUR,0)
            if j<100 or hours[j-98].ts!=t-99*HOUR:
                continue
            valid += 1
            for lead in (30,15,0):
                k = i+1-864-lead//5
                candle,total = partial(bars,k)
                state,sig = check(sym,hours[j-98:j]+[candle],t-lead*60000,total,data,regimes)
                if state!='turnover':
                    states[sym,t,lead] = state
                if sig:
                    gated[lead].append((sym,k-1,sig))
        coverage.append(dict(symbol=sym,eligible_hours=valid))
        for lead in (30,15,0):
            results[lead].extend(bt.apply_cooldown_and_simulate(
                gated[lead],{sym:bars},data[3],CFG,simulation=dict(bar_ms=FIVE,max_bars=864)))
    alerts = index(results[0])
    write(OUT/'archive_coverage.csv',coverage)
    write(OUT/'archive_states.csv',[
        dict(symbol=sym,ts=t,lead=m,state=states.get((sym,t,m),'turnover'))
        for sym,times in alerts.items() for t in times for m in (30,15,0)])
    write(OUT/'archive_trades.csv',[
        dict(record(tr,alerts,m*60000),minutes_before=m)
        for m,rows in results.items() for tr in rows])
    return [dict(variant=f'archive_{m}',n=len(v),net_R=sum(x['r'] for x in v))
            for m,v in results.items()]


def study(data,start,mid,end):
    OUT.mkdir(exist_ok=True,parents=True)
    reference = bt.run(offline=True,start_ms=start,end_ms=mid,data=data)
    summary = hourly(data,start,mid,reference)
    write(OUT/'summary.csv',summary)
    write(OUT/'summary.csv',summary+archive(data,mid,end))
