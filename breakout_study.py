"""Period 1 observations only. All event times refer to closed candles."""
import csv
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from statistics import mean, median

from backtest import FEE, SLIP
from data import HOUR, DAY
from models import Candle
from profiles import cutoff, group, series, thresholds
from wick_forward import measure


def combine(rows):
    return Candle(rows[0].ts, rows[0].open, max(b.high for b in rows),
                  min(b.low for b in rows), rows[-1].close,
                  sum(b.volume for b in rows), sum(b.turnover for b in rows))


def aggregate(hours, n):
    for i, b in enumerate(hours):
        if b.ts % (n*HOUR) or i+n > len(hours):
            continue
        rows = hours[i:i+n]
        if all(x.ts == b.ts+j*HOUR for j,x in enumerate(rows)):
            yield combine(rows)


def setup(a, b):
    return b.close > a.high


def confirm(hours, start, width, count):
    """Return index immediately after first completed downside break."""
    for i in range(start, start+width*count, width):
        if i+width > len(hours):
            break
        if hours[i+width-1].close < min(b.low for b in hours[i-width:i]):
            return i+width


def mark(rows, side, funding):
    """Percent of slipped entry notional. Apply adverse slippage to both fills."""
    first, last = rows[0].open, rows[-1].close
    carry = -side*sum(v for _,v in series(funding, rows[0].ts, rows[-1].ts+HOUR))

    def net(k):
        ratio = last*(1-side*k*SLIP)/(first*(1+side*k*SLIP))
        return 100*(side*(ratio-1)-k*FEE*(1+ratio)+carry)

    return 100*side*(last/first-1), net(1), net(2)


def candidates(hours, n, start, end):
    bars = list(aggregate(hours,n))
    index = {b.ts:i for i,b in enumerate(hours)}
    for j in range(20,len(bars)):
        a,b = bars[j-1:j+1]
        t = b.ts+n*HOUR
        if not start <= t < end or t-bars[j-20].ts != 21*n*HOUR:
            continue
        i = index[b.ts]+n
        if sum(x.turnover for x in hours[i-24:i]) < 15_000_000:
            continue
        normal = mean(x.high-x.low for x in bars[j-20:j])
        if normal <= 0:
            continue
        size = (b.high-b.low)/normal
        if n == 24 and setup(bars[j-2],a) and b.high>a.high and b.close<a.close:
            yield 'short_daily', -1, t, i, size
            k = confirm(hours,i,4,6)
            if k is not None:
                yield 'short_4h', -1, t, k, size
                m = confirm(hours,k,1,4)
                if m is not None:
                    yield 'short_1h', -1, t, m, size
        if not setup(a,b):
            continue
        if n == 24:
            yield 'long_daily', 1, t, i, size
            if b.high>b.low and b.high-b.close <= .1*(b.high-b.low):
                yield 'long_small_wick', 1, t, i, size
        else:
            yield 'long_4h', 1, t, i, size
            for k in range(i,min(i+4,len(hours))):
                if hours[k].low <= a.high < hours[k].close:
                    yield 'long_retest', 1, t, k+1, size
                    break


def stamp(t):
    return datetime.fromtimestamp(t/1000,timezone.utc).isoformat()


def describe(rows):
    days, coins = defaultdict(float), defaultdict(float)
    for r in rows:
        days[r['entry']//DAY] += r['net']
        coins[r['symbol']] += r['net']
    net = [r['net'] for r in rows]
    blocks = [sum(r['net'] for r in rows if r['block']==k) for k in range(4)]
    return [len(rows),len(days),len(coins),mean(r['gross'] for r in rows),
            mean(net),median(net),100*mean(v>0 for v in net),
            mean(r['stress'] for r in rows),sum(net)-max(days.values()),
            sum(net)-max(coins.values()),*blocks]


def study(data,start,end):
    profiles = defaultdict(dict)
    records = []
    for sym in sorted(data[0]):
        hours = [b for b in data[1][sym] if b.ts+HOUR <= end]
        funding = data[3][sym]
        for i,b in enumerate(hours):
            day = b.ts+HOUR
            if day%DAY or i<720 or day<cutoff(start):
                continue
            bars = hours[i-720:i+1]
            if sum(x.turnover for x in bars[-24:])>=15_000_000:
                p = measure(day,bars)
                if p:
                    profiles[day][sym] = p
        index = {b.ts:i for i,b in enumerate(hours)}
        last = {}
        for n in (24,4):
            for name,side,t,k,size in candidates(hours,n,start,end):
                window = hours[k:k+24]
                if len(window)!=24 or window[0].ts < last.get(name,0):
                    continue
                initial = index[t-HOUR]+1
                if any(x.ts != t+j*HOUR for j,x in enumerate(hours[initial:k+24])):
                    continue
                day = cutoff(t)
                if sym not in profiles[day]:
                    i = index.get(day-HOUR,-1)
                    if i>=720:
                        p = measure(day,hours[i-720:i+1])
                        if p:
                            profiles[day][sym] = p
                entry = window[0].ts
                last[name] = entry+DAY
                events = series(funding,entry-8*HOUR-1,entry+DAY+8*HOUR)
                if (not events or events[0][0]>entry or events[-1][0]<entry+DAY
                        or any(b[0]-a[0]>8*HOUR for a,b in zip(events,events[1:]))):
                    continue
                gross,net,stress = mark(window,side,funding)
                records.append(dict(name=name,symbol=sym,signal=t,entry=entry,
                                    block=4*(entry-start)//(end-start),range_ratio=size,
                                    gross=gross,net=net,stress=stress))
    limits = thresholds(profiles)
    groups = defaultdict(list)
    for r in records:
        day = cutoff(r['signal'])
        r['wick'] = group(profiles[day].get(r['symbol'],{}),limits.get(day,{}),'wick')
        for label in ('all',r['wick'],'large' if r['range_ratio']>=2 else 'normal'):
            groups[r['name'],label].append(r)
    root = Path('bt_trace/breakout_study')
    root.mkdir(parents=True,exist_ok=True)
    with (root/'entries.csv').open('w',newline='') as f:
        if records:
            writer = csv.DictWriter(f,fieldnames=list(records[0]))
            writer.writeheader()
            for r in records:
                writer.writerow(dict(r,signal=stamp(r['signal']),entry=stamp(r['entry'])))
    with (root/'diagnostics.csv').open('w',newline='') as f:
        w = csv.writer(f)
        w.writerow('variant group count days coins gross net median win_pct double_cost total_ex_best_day total_ex_best_coin q1 q2 q3 q4'.split())
        for (name,label),rows in sorted(groups.items()):
            values = [round(x,5) for x in describe(rows)]
            w.writerow([name,label,*values])
            if label=='all':
                print(name,*values)
