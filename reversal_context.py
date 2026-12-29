"""Frozen, one-variable diagnostics for failed daily breakouts. P1 only."""
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean
import random

from backtest import simulate, risk_stats, FEE, SLIP
from breakout_study import aggregate
from data import HOUR, DAY
from profiles import cutoff, group, thresholds, series
from research_report import write
from timing import daily
from wick_forward import measure


def failures(hours):
    bars = list(aggregate(hours,24))
    for a,b,c in zip(bars,bars[1:],bars[2:]):
        if (c.ts-a.ts==2*DAY and b.close>a.high and c.high>b.high
                and c.close<b.close and c.turnover>=15_000_000):
            yield c.ts+DAY


def features(t,count,btc,coin,funding,oi,wick):
    paid = series(funding,t-8*HOUR-1,t)
    events = dict(series(oi,t-DAY-1,t))
    return dict(cluster=count>=5,btc_down=btc<0,weak=coin-btc<=-.02,
                positive_funding=bool(paid and paid[-1][1]>0),
                rising_oi=t in events and t-DAY in events and events[t]>events[t-DAY],
                high_wick=wick=='high')


def stats(name,rows):
    if not rows:
        return dict(variant=name,n=0)
    dates,coins,blocks = defaultdict(list),Counter(),Counter()
    for r in rows:
        dates[r['entry_ts']].append(r['r'])
        coins[r['symbol']] += r['r']
        blocks[r['block']] += r['r']
    weeks = defaultdict(list)
    for t,x in dates.items():
        weeks[(t//DAY+3)//7].append(mean(x))
    samples = [(sum(x),len(x)) for x in weeks.values()]
    rng = random.Random(42)
    draws = []
    for _ in range(10000):
        a,b = zip(*rng.choices(samples,k=len(samples)))
        draws.append(sum(a)/sum(b))
    draws.sort()
    total = sum(coins.values())
    return dict(variant=name,n=len(rows),days=len(dates),symbols=len(coins),
                net=total,avg=total/len(rows),date_avg=mean(map(mean,dates.values())),
                low99=draws[49],high99=draws[9949],stress=mean(r['stress'] for r in rows),
                ex_day=total-max(map(sum,dates.values())),ex_coin=total-max(coins.values()),
                dd=risk_stats(rows)['max_drawdown_r'],
                **{f'q{k+1}':blocks[k] for k in range(4)})


def study(data,start,end):
    pending = []
    counts = Counter()
    profiles = defaultdict(dict)
    btc = {b.ts+HOUR:b.close for b in data[1]['BTCUSDT']}
    for sym in sorted(data[0]):
        hours = [b for b in data[1][sym] if b.ts+HOUR<=end]
        counts.update(failures(hours))
        funding = data[3][sym]
        ix = {b.ts:i for i,b in enumerate(hours)}
        for i,b in enumerate(hours):
            day = b.ts+HOUR
            if i>=720 and day%DAY==0 and day>=cutoff(start):
                p = measure(day,hours[i-720:i+1])
                if p:
                    profiles[day][sym] = p
        for sig in daily(hours,start,end,funding):
            sig.symbol = sym
            t = sig.ts
            i = ix[t]
            if hours[i+71].ts!=t+71*HOUR:
                continue
            tr = simulate(hours,i-1,sig,funding)
            if not tr:
                continue
            stress = simulate(hours,i-1,sig,funding,fee=2*FEE,slip=2*SLIP)
            pending.append(dict(symbol=sym,entry_ts=t,exit_ts=tr['exit_ts'],
                                block=4*(t-start)//(end-start),r=tr['r'],
                                stress=stress['r'] if stress else 0.,
                                coin=hours[i-1].close/hours[i-25].close-1))
    cuts = thresholds(profiles)
    rows = []
    for r in pending:
        t,s = r['entry_ts'],r['symbol']
        day = cutoff(t)
        wick = group(profiles[day].get(s,{}),cuts.get(day,{}),'wick')
        flags = features(t,counts[t],btc[t]/btc[t-DAY]-1,r['coin'],data[3][s],data[4][s],wick)
        rows.append(dict(r,count=counts[t],wick=wick,**flags))
    if not rows:
        raise ValueError('No eligible daily observations')
    summary = [stats('base',rows)]
    for key in flags:
        summary.append(stats(key,[r for r in rows if r[key]]))
    root = Path('bt_trace/context')
    root.mkdir(exist_ok=True,parents=True)
    write(root/'trades.csv',rows)
    write(root/'summary.csv',summary)
    for item in summary:
        print(item['variant'],item['n'],item.get('avg'),item.get('date_avg'))
