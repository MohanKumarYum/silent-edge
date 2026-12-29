# Supplemental research methods

This appendix preserves the one-off analysis source behind the frozen
tables. These are historical notebook cells, outside the scanner. Read
the [handoff](../HANDOFF.md) first. Prefer the existing results when
answering questions. The date windows, settings and relative file names
refer to the December 2026 cache. Do not use these to tune against P2.

For reproduction, copy the required snippets into named files in an
ignored directory such as `bt_trace/notebooks/`. Run from the project
root with the venv active and `PYTHONPATH=.`. Keep bars.py beside the
other extracted files. Use a scratch copy of the research outputs, since
the historical scripts overwrite their corresponding CSVs.

* Create `bt_trace/breakout_study/{1h,4h,24h}` directories. Run measure.py
  once per argument 1, 4, 24. The 1h snapshot originally lived under
  hourly_breakouts. Descriptive results span both periods.
* investigate.py and matched.py use the P1 time boundaries. risk_check.py
  and paired.py consume the output from `split --breakouts`. timing_pairs.py
  also expects the risk CSV and `split --timing` observations. day_gap.py
  reads `split --context` output. For long_confirmation.py read the original
  rejection and stop at P1. Do not repeat an already used P2 comparison.
* magma.py requires the local FlowPilot DB and the corresponding Bybit
  hourly cache. Its CSV goes next to the extracted script. The two
  interactive HTML files are frozen standalone snapshots.

## bars.py

```python
from models import Candle
import data
def roll(bars,n):
 if n==1:return bars
 out=[]
 for i,b in enumerate(bars):
  if b.ts%(n*data.HOUR) or i+n>len(bars):continue
  x=bars[i:i+n]
  if any(v.ts!=b.ts+j*data.HOUR for j,v in enumerate(x)):continue
  out.append(Candle(b.ts,b.open,max(v.high for v in x),min(v.low for v in x),x[-1].close,sum(v.volume for v in x),sum(v.turnover for v in x)))
 return out
```

## measure.py

```python
import data,csv,gzip,json,statistics as st,datetime as dt,os
from collections import Counter
c=data.Cache(None,offline=True)
from bars import roll
import sys
n=int(sys.argv[1])
H=n*data.HOUR
end=c.index['BTCUSDT_60']['to']
limit=end+data.HOUR
end=limit//H*H-H
def stamp(t):return dt.datetime.fromtimestamp(t/1000,dt.timezone.utc).strftime('%Y-%m-%d %H:%M')
def pct(a,b):return 100*(a-b)/b
def avg(x):return sum(x)/len(x) if x else None
def median(x):return st.median(x) if x else None
def fmt(x):return round(x,6) if type(x)==float else x
def stats(rows):
 n=len(rows)
 if not n:return [None]*11
 h,p,r=zip(*rows)
 return [100*sum(v>0 for v in h)/n,avg(h),median(h),100*sum(v>0 for v in p)/n,avg(p),100*sum(v>0 for v in r)/n,avg(r),median(r),avg([v for v in r if v>0]),100*sum(v>=1 for v in r)/n,100*sum(v>=1 for v in p)/n]
root=f'bt_trace/breakout_study/{n}h/'
def output(name,cols):
 f=open(root+name+'.csv','w',newline='');w=csv.writer(f);w.writerow(cols);return f,w
cols='symbol breakout_close_utc preceding_high breakout_high breakout_close next_high next_close high_minus_breakout_high high_vs_breakout_high_pct high_vs_breakout_close_pct close_minus_breakout_close close_vs_breakout_close_pct'.split()
fields='higher_high_rate_pct mean_high_vs_high_pct median_high_vs_high_pct above_close_intrabar_rate_pct mean_high_vs_close_pct higher_close_rate_pct mean_close_change_pct median_close_change_pct mean_positive_close_change_pct close_up_1pct_rate_pct peak_up_1pct_rate_pct'.split()
sf,sw=output('symbols',['symbol','first_bar_utc','last_close_utc','events']+fields+['other_bars','other_higher_close_rate_pct','other_mean_close_change_pct','last_event_utc','last_high_vs_high_pct','last_close_change_pct'])
lf,lw=output('latest',cols)
allrows=[];others=[];summ=[];latest=[];first=end;coverage=0;combo=Counter()
with gzip.open(root+'events.csv.gz','wt',newline='',compresslevel=2) as f:
 w=csv.writer(f);w.writerow(cols)
 for s in sorted(c.instruments()):
  bars=roll([b for b in c.series(s,'60',0) if b.ts<limit],n)
  rows=[];other=[];last=None
  if bars:
   first=min(first,bars[0].ts);coverage+=bars[-1].ts==end
  for a,b,d in zip(bars,bars[1:],bars[2:]):
   if d.ts-b.ts!=H or b.ts-a.ts!=H or min(b.close,b.high)<=0:continue
   r=pct(d.close,b.close)
   if b.close<=a.high:
    other.append(r);continue
   h=pct(d.high,b.high);p=pct(d.high,b.close)
   rows.append((h,p,r));combo[h>0,r>0]+=1
   last=[s,stamp(d.ts),a.high,b.high,b.close,d.high,d.close, float('%.12g'%(d.high-b.high)),fmt(h),fmt(p),float('%.12g'%(d.close-b.close)),fmt(r)]
   w.writerow(last)
   if d.ts==end:latest.append(last)
  others.extend(other);allrows.extend(rows)
  row=[s,stamp(bars[0].ts) if bars else '',stamp(bars[-1].ts+H) if bars else '',len(rows)]+stats(rows)+[len(other),100*sum(v>0 for v in other)/len(other) if other else None,avg(other)]+([last[1],last[8],last[-1]] if last else [None]*3)
  row=list(map(fmt,row));sw.writerow(row);summ.append(row)
latest.sort(key=lambda r:-r[-1]);lw.writerows(latest);lf.close();sf.close()
print(stamp(first),stamp(end+H),coverage,len(summ),len(allrows),combo,dict(zip(fields,stats(allrows))))
print('other',len(others),100*sum(x>0 for x in others)/len(others),avg(others))
print('latest',len(latest),sum(r[-1]>0 for r in latest),sum(r[8]>0 for r in latest),latest[:4])
print('counts',sum(r[3]>0 for r in summ),sum(r[3]>=500 for r in summ))
print('extension',sum(h for h,p,r in allrows if h>0)/sum(h>0 for h,p,r in allrows))
print('top',[(r[0],r[3],r[9],r[10],r[12]) for r in sorted([r for r in summ if r[3]>=500],key=lambda r:-r[9])[:6]])
json.dump([summ,latest],open(root+'data.json','w'))
```

## investigate.py

```python
from bars import roll
from data import Cache,HOUR,DAY
from collections import defaultdict,Counter
import csv
c=Cache(None,offline=True)
m=c.index['BTCUSDT_60'];start=m['from']+71*DAY;mid=(start+m['to']+HOUR)//2
out='bt_trace/breakout_study/'
g=defaultdict(lambda:[0]*8);touch=Counter();seq=Counter()
def series(s):
 return [b for b in c.series(s,'60',start-30*DAY) if b.ts+HOUR<=mid]
btc=series('BTCUSDT')
bench={n:{b.ts:b.close>b.open for b in roll(btc,n)} for n in (1,4,24)}
for s in sorted(c.instruments()):
 h=series(s);ix={b.ts:i for i,b in enumerate(h)}
 for n in (1,4,24):
  bars=roll(h,n);step=n*HOUR
  for i in range(21,len(bars)-1):
   a,b,d=bars[i-1:i+2]
   if d.ts<start or d.ts-bars[i-20].ts!=21*step or b.close<=a.high:continue
   peak=100*(d.high/b.close-1);r=100*(d.close/b.close-1)
   prior=bars[i-20:i]
   size=(b.high-b.low)*20/sum(x.high-x.low for x in prior) if sum(x.high-x.low for x in prior)>0 else 0
   wick=(b.high-b.close)/(b.high-b.low) if b.high>b.low else 0
   vol=b.volume*20>=2*sum(x.volume for x in prior)
   keys=['all','range >= 2x' if size>=2 else 'range < 2x','upper wick <= 10%' if wick<=.1 else 'upper wick > 10%','volume >= 2x' if vol else 'volume < 2x','repeat' if a.close>bars[i-2].high else 'first','BTC up' if bench[n].get(b.ts) else 'BTC flat/down','first half' if d.ts<(start+mid)//2 else 'second half']
   def add(k,x):
    v=g[n,k];v[0]+=1;v[1]+=x>0;v[2]+=x;v[3]+=x<0;v[4]+=x==0
   for k in keys:add(k,r)
   if i+2<len(bars) and bars[i+2].ts==d.ts+step:
    f=bars[i+2];x=100*(f.close/d.close-1)
    add('next after all',x)
    if d.high>b.high and d.close<b.close:add('next after failed push',x)
    if d.close<a.high:add('next after lost level',x)
   for z in (.25,.5,1,1.5,2):
    if d.high>=b.close*(1+z/100):touch[n,z]+=1
   for x in h[ix[d.ts]:ix[d.ts]+n]:
    up=x.high>=b.close*1.01;down=x.low<=b.close*.99
    if up or down:
     label='both in same hour' if up and down else 'up first' if up else 'down first'
     break
   else:label='neither'
   seq[n,label]+=1
with open(out+'period1.csv','w') as f:
 w=csv.writer(f);w.writerow(['hours','group','events','higher_close_pct','mean_close_return_pct','lower_close_pct','flat_pct'])
 for (n,k),(a,b,r,d,e,*_) in sorted(g.items()):w.writerow([n,k,a,round(100*b/a,3),round(r/a,5),round(100*d/a,3),round(100*e/a,3)])
with open(out+'touches.csv','w') as f:
 w=csv.writer(f);w.writerow(['hours','condition','count','percent'])
 for (n,k),v in list(touch.items())+list(seq.items()):w.writerow([n,k,v,round(100*v/g[n,'all'][0],3)])
```

## matched.py

```python
import csv,gzip,datetime as dt,statistics as st,collections
T=lambda x:dt.datetime.fromtimestamp(x/1000,dt.timezone.utc)
start=T(1734580800000+71*86400000);mid=T((1734580800000+71*86400000+1798412400000)//2)
from bars import roll
from data import Cache,HOUR,DAY
c=Cache(None,offline=True)
groups=collections.defaultdict(lambda:[[],[]])
for sym in c.instruments():
 bars=roll([b for b in c.series(sym,'60',int(start.timestamp()*1000)-30*DAY) if T(b.ts+HOUR)<=mid],24)
 for i in range(21,len(bars)-2):
  a,b,d,f=bars[i-1:i+3]
  if T(d.ts)<start or f.ts-bars[i-20].ts!=22*DAY or b.close<=a.high:continue
  fail=d.high>b.high and d.close<b.close
  for k in ['all']+(['liquid'] if d.turnover>=15000000 else []):
   groups[k,T(f.ts)][int(fail)].append(100*(f.close/d.close-1))
with open('bt_trace/breakout_study/matched.csv','w') as f:
 w=csv.writer(f);w.writerow(['universe','utc_date','failed_count','others_count','failed_mean_pct','others_mean_pct','gap_pp'])
 for k in ['all','liquid']:
  data=[]
  for (u,t),(b,a) in sorted(groups.items()):
   if k==u and a and b:
    x=st.mean(a);y=st.mean(b);data.append((t,x,y,x-y,len(a)));w.writerow([k,t.date(),len(a),len(b),x,y,x-y])
  for rows in (data,[r for r in data if r[0]<(start+(mid-start)/2)],[r for r in data if r[0]>=(start+(mid-start)/2)]):
   print(k,len(rows),sum(r[4] for r in rows),[round(st.mean(r[j] for r in rows),4) for j in (1,2,3)],round(st.median(r[3] for r in rows),4))
```

## risk_check.py

```python
import csv,statistics as st
from collections import defaultdict,Counter
from datetime import datetime
from types import SimpleNamespace
from data import Cache,HOUR,DAY
from indicators import atr
from config import Config
from backtest import simulate,WARMUP_DAYS
from profiles import series
root='bt_trace/breakout_study/'
c=Cache(None,offline=True);cfg=Config();btc=c.index['BTCUSDT_60']
start=btc['from']+(WARMUP_DAYS+1)*DAY
mid=(start+btc['to']+HOUR)//2
g=defaultdict(list)
for r in csv.DictReader(open(root+'entries.csv')):
 if r['name']=='short_daily':g[r['symbol']].append(r)
counts=Counter();out=[]
for s,rows in g.items():
 h=[b for b in c.series(s,'60',start-70*DAY) if b.ts+HOUR<=mid]
 ix={b.ts:i for i,b in enumerate(h)}
 funding=c.series(s,'funding',start-DAY)
 for r in rows:
  t=int(datetime.fromisoformat(r['entry']).timestamp()*1000);i=ix[t]
  prev=h[i-100:i];entry=prev[-1].close
  vol=atr([x.high for x in prev],[x.low for x in prev],[x.close for x in prev])[-1]
  stop=max(x.high for x in prev[-24:])+max(cfg.stop_buffer_atr*vol,cfg.stop_buffer_pct*entry)
  risk=stop-entry
  if risk>cfg.max_stop_pct*entry:
   counts['too wide']+=1;continue
  events=series(funding,t-8*HOUR-1,t+80*HOUR)
  if (len(h[i:i+72])<72 or h[i+71].ts!=t+71*HOUR or events[-1][0]<t+72*HOUR
      or any(b[0]-a[0]>8*HOUR for a,b in zip(events,events[1:]))):
   counts['incomplete']+=1;continue
  sig=SimpleNamespace(symbol=s,direction='short',setup='diagnostic',grade='?',rr=cfg.tp2_r,stop=stop,tp1=entry-cfg.tp1_r*risk,tp2=entry-cfg.tp2_r*risk)
  tr=simulate(h,i-1,sig,funding)
  if not tr:counts['gap']+=1;continue
  counts['scored']+=1
  out.append(dict(symbol=s,entry=r['entry'],block=r['block'],ratio=r['range_ratio'],stop_pct=100*risk/entry,net_R=tr['r'],exit=tr['exit_reason']))
print(counts)
for values in [out,[r for r in out if float(r['ratio'])<2]]:
 print(len(values),len(set(x['entry'] for x in values)),st.mean(x['net_R'] for x in values),[round(sum(x['net_R'] for x in values if x['block']==str(b)),2) for b in range(4)])
with open(root+'risk.csv','w') as f:
 w=csv.DictWriter(f,fieldnames=list(out[0]));w.writeheader();w.writerows(out)
```

## paired.py

```python
import csv,collections,statistics as st
from pathlib import Path
root=Path('bt_trace/breakout_study')
g=collections.defaultdict(dict)
for r in csv.DictReader(open(root/'entries.csv')):
 g[r['name']][r['symbol'],r['signal']]=r
with open(root/'paired.csv','w') as f:
 w=csv.writer(f);w.writerow(['reference','variant','matched','baseline_mean_pct','variant_mean_pct','mean_difference_pp','median_difference_pp','improved_pct'])
 for a,b in [('short_daily','short_4h'),('short_4h','short_1h'),('short_daily','short_1h'),('long_4h','long_retest')]:
  k=g[a].keys()&g[b].keys()
  x=[float(g[a][i]['net']) for i in k];y=[float(g[b][i]['net']) for i in k]
  z=[v-u for u,v in zip(x,y)]
  line=[a,b,len(z),st.mean(x),st.mean(y),st.mean(z),st.median(z),100*st.mean(d>0 for d in z)]
  w.writerow(line);print(line)
for name,rs in g.items():
 d=collections.defaultdict(list);v=list(rs.values())
 for r in v:d[r['entry'][:10]].append(float(r['net']))
 print(name, 'date weighted',round(st.mean(map(st.mean,d.values())),3),'halves',*[round(st.mean(float(r['net']) for r in v if int(r['block'])//2==j),3) for j in [0,1]],'worst',min((round(float(r['net']),2),r['symbol'],r['entry'][:10]) for r in v))
```

## timing_pairs.py

```python
from pathlib import Path
from datetime import datetime,timezone
import csv,collections,random,statistics as st
p=Path('bt_trace/timing')
def ts(r):return datetime.fromtimestamp(int(r['signal'])/1000,timezone.utc)
def val(r):return float(r['net'])
def key(r):return r['symbol'],r['signal']
def avg(vals):
 a=list(vals)
 return st.mean(a) if a else 0
def compute(file):
 groups=collections.defaultdict(dict)
 for r in csv.DictReader(open(p/(file+'_observations.csv'))):
  groups[r['sample'],int(r['minutes'])][key(r)]=r
 rows=[]
 for (name,m),obs in sorted(groups.items()):
  b=groups[name,0]
  assert set(obs)==set(b)
  if name=='daily' and file=='p1' and not m:
   original={(r['symbol'],str(int(datetime.fromisoformat(r['entry']).timestamp()*1000))):float(r['net_R']) for r in csv.DictReader(open('bt_trace/breakout_study/risk.csv'))}
   print('daily previously scored',len(original),'unmatched',len(set(original)^set(obs)))
   assert all(abs(val(o)-original[k])<1e-9 for k,o in obs.items() if k in original)
  wk=collections.defaultdict(list);dates=collections.defaultdict(list)
  for k,r in obs.items():
   dt=ts(r)
   wk[dt.strftime('%G-%V')].append(val(r)-val(b[k]))
   dates[dt.date()].append(val(r))
  a=[(sum(x),len(x)) for x in wk.values()]
  rng=random.Random(42);res=[]
  if m:
   for _ in range(10000):
    x,y=zip(*rng.choices(a,k=len(a)));res.append(sum(x)/sum(y))
  else:res=[0]*10000
  res.sort()
  filled=[k for k in obs if obs[k]['status']=='filled']
  missed=[k for k in obs if k not in filled]
  paired=sum(val(obs[k])-val(b[k]) for k in filled)/len(obs)
  skip=-sum(val(b[k]) for k in missed)/len(obs)
  rows.append(dict(sample=name,delay=m,n=len(obs),weeks=len(wk),date_weighted_R=avg(map(avg,dates.values())),delta=paired+skip,lo=res[249],hi=res[9749],from_fills=paired,from_skips=skip,immediate_on_fills=avg(val(b[k]) for k in filled),delayed_on_fills=avg(val(obs[k]) for k in filled)))
  print(file,name,m,*[round(v,4) for v in (avg(map(avg,dates.values())),paired+skip,res[249],res[9749],paired,skip)])
 with open(p/(file+'_pairs.csv'),'w') as f:
  w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
for file in ('p1','archive'):compute(file)
```

## day_gap.py

```python
import statistics as s,random,collections,csv
rows=list(csv.DictReader(open('bt_trace/context/trades.csv')))
for test in ('cluster','high_wick'):
 d=collections.defaultdict(lambda:[[],[]])
 for r in rows:
  if test=='high_wick' and r['wick']=='unknown':continue
  d[int(r['entry_ts'])][int(r[test]=='True')].append(float(r['r']))
 if test=='high_wick':
  d={t:groups for t,groups in d.items() if all(groups)}
 w=collections.defaultdict(lambda:[[],[]])
 for t,groups in d.items():
  for i,g in enumerate(groups):
   if g:w[(t//86400000+3)//7][i].append(s.mean(g))
 def gap(ws):
  a=[x for u in ws for x in u[0]];b=[x for u in ws for x in u[1]]
  return s.fmean(b)-s.fmean(a)
 rng=random.Random(42);v=list(w.values());dist=sorted(gap(rng.choices(v,k=len(v))) for _ in range(10000))
 print(test,len(d),len(w),gap(v),dist[49],dist[9949])
 print('each half', [gap([g for k,g in w.items() if (k<(min(w)+max(w))/2)==side]) for side in [True,False]])
```

## long_confirmation.py

```python
"""Run with PYTHONPATH=. python bt_trace/long_confirmation.py from silent-edge."""
from collections import Counter
from dataclasses import replace
from datetime import datetime,timezone
import backtest as bt

def confirm(sig, bar, cfg):
    if bar.ts!=sig.ts:
        return 'gap'
    if bar.low<=sig.stop or bar.high>=sig.tp1:
        return 'invalidated'
    if bar.close<=sig.entry_ref:
        return 'no follow-through'
    risk=bar.close-sig.stop
    r1=(sig.tp1-bar.close)/risk
    r2=(sig.tp2-bar.close)/risk
    if risk/bar.close>cfg.max_stop_pct or r2<cfg.min_rr or (r1+r2)/2<cfg.min_blended_rr:
        return 'risk gate'
    half=(sig.entry_hi-sig.entry_lo)/2
    return replace(sig, ts=bar.ts+bt.HOUR, entry_ref=bar.close, entry_lo=bar.close-half,entry_hi=bar.close+half,rr=r2)

def validate():
    from test_backtest_logic import _sig
    from models import Candle
    s=_sig('long',bt.HOUR)
    bar=Candle(bt.HOUR,100,100.4,99.7,100.1,1,100)
    cfg=bt.Config()
    assert confirm(s,bar,cfg).ts==2*bt.HOUR
    assert confirm(s,replace(bar,low=s.stop),cfg)=='invalidated'
    assert confirm(s,replace(bar,high=s.tp1),cfg)=='invalidated'
    assert confirm(s,replace(bar,close=100),cfg)=='no follow-through'
    assert confirm(s,replace(bar,close=101,high=101.1),cfg)=='risk gate'
    assert confirm(s,replace(bar,ts=0),cfg)=='gap'
    assert s.ts==bt.HOUR and s.entry_ref==100

period=0
def comparison(*,offline,start_ms,end_ms,cfg,data):
    global period
    period+=1
    assert offline and cfg.trade_longs and not cfg.trade_shorts
    gated,_=bt.scan_signals(data,cfg,start_ms,end_ms)
    original=[g for g in gated if g[2].setup=='A']
    held=[]
    counts=Counter()
    for sym,i,sig in original:
        bars=data[1][sym]
        if i+2>=len(bars) or sig.ts+bt.HOUR>=end_ms:
            counts['boundary']+=1
            continue
        c=confirm(sig,bars[i+1],cfg)
        if isinstance(c,str):
            counts[c]+=1
        elif bars[i+2].ts!=c.ts:
            counts['gap']+=1
        else:
            held.append((sym,i+1,c))
    print('signals',len(original),'excluded',counts,'confirmed',len(held))
    results=[]
    for label,entries in [('original',original),('confirmed',held)]:
        trades=bt.apply_cooldown_and_simulate(entries,data[1],data[3],cfg)
        trades=[t for t in trades if t['exit_ts']<=end_ms]
        if period==1 and label=='original':
            assert len(trades)==185 and round(sum(t['r'] for t in trades),2)==-40.35
        print(label)
        bt.report(trades)
        days=Counter()
        for t in trades:
            days[datetime.fromtimestamp(t['signal'].ts/1000,timezone.utc).date().isoformat()]+=t['r']
        net=sum(days.values())
        best=max(days.values(),default=0)
        print('days',len(days),'best',days.most_common(1),'ex best',net-best)
        results.append((net,net/len(trades) if trades else 0,net-best))
    ok=results[1][0]>max(0,results[0][0]) and results[1][1]>max(0,results[0][1]) and results[1][2]>0
    print('pass',ok)
    if period==1 and not ok:
        raise SystemExit('Rejected before P2')
    return trades

if __name__=='__main__':
    validate()
    bt.run=comparison
    bt.split_test(bt.Config(trade_longs=True,trade_shorts=False))
```

## magma.py

```python
import sqlite3,statistics as st,datetime as dt,csv
from pathlib import Path
from zoneinfo import ZoneInfo
c=sqlite3.connect('file:../flowpilot/apps/server/data/flowpilot.sqlite?mode=ro',uri=True)
b=list(c.execute("select time,open,high,low,close,volume,turnover from candles where symbol='MAGMAUSDT' and interval='15' order by time"))
t0=int(dt.datetime(2026,12,27,tzinfo=dt.timezone.utc).timestamp()*1000)
d=list(c.execute("select high from candles where symbol='MAGMAUSDT' and interval='D' and time<? order by time desc limit 30",(t0,)))
levels={f'{n}d':max(v[0] for v in d[:n]) for n in [1,3,7,20,30]}
print(levels)
from data import Cache
hour=Cache(None,offline=True).series('MAGMAUSDT','60',t0-86400000)
seen=set()
with open(Path(__file__).with_name('magma.csv'),'w') as f:
 w=csv.writer(f);w.writerow(['Sydney close','open','high','low','close','volume','turnover','24h turnover USD exact on hour','minimum USD','maximum USD','volume vs prior 20','prior 5h high','first events'])
 for i,(t,o,h,l,p,v,q) in enumerate(b):
  if t<t0 or t>=t0+86400000:continue
  assert t-b[i-96][0]==86400000
  r=sum(x[6] or x[4]*x[5] for x in b[i-95:i+1]);m=v/st.median(x[5] for x in b[i-20:i]);high=max(x[2] for x in b[i-20:i])
  stop=t+900000; start=stop-86400000
  full=sum(x.turnover for x in hour if start<=x.ts and x.ts+3600000<=stop)
  pieces=[x for x in b[i-95:i+1] if x[0]//3600000*3600000<start or x[0]//3600000*3600000+3600000>stop]
  lo=full+sum(x[3]*x[5] for x in pieces);hi=full+sum(x[2]*x[5] for x in pieces)
  r=lo
  if stop>hour[-1].ts+3600000:break
  conditions={**{k:p>level for k,level in levels.items()},'5h':p>high,'15m':r>=15e6,'20m':r>=20e6,'2x':m>=2}
  new=[k for k in conditions if conditions[k] and k not in seen];seen.update(new)
  row=[dt.datetime.fromtimestamp((t+900000)/1000,ZoneInfo('Australia/Sydney')).strftime('%d %b %H:%M'),o,h,l,p,v,q,round(full) if not pieces else None,round(lo),round(hi),round(m,2),high,' '.join(new)]
  if new or (p>high and p<.25):print(row)
  w.writerow(row)
```
