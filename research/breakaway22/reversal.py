"""Exploratory failed-level reversals. Run in this directory with stdlib Python."""
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "data" / "breakaway22"

import sqlite3,json,statistics as st,collections as co,random,csv
root='file:../../bt_trace/breakaway/'
db=sqlite3.connect(root+'audit_store.db?mode=ro',uri=True)
ledger=sqlite3.connect(root+'telegram.db?mode=ro',uri=True)
levels={(s,d.upper(),t,m):json.loads(p)['levels'] for s,d,t,m,p in ledger.execute('select symbol,side,t,minutes,payload from events where t<1798664460000')}
groups=co.defaultdict(list)
rng=random.Random(104)
def bars(sym,start,end):
    return list(db.execute('select open,high,low,close from candles_1m where symbol=? and ts>=? and ts<? order by ts',(sym,start,end)))
for sym,d,t,m in db.execute("select symbol,side,t_ms,minutes from alert_metrics where symbol!='BTCUSDT' and obs_mins>=40 and t_ms<1798664460000 order by t_ms"):
    sign=1 if d=='UP' else -1
    level=max(sign*float(x) for x in levels[sym,d,t,m].values())
    b=bars(sym,t-m*60000,t+40*60000)
    assert len(b)==m+40
    hi=[sign*x[1 if sign==1 else 2] for x in b]
    lo=[sign*x[2 if sign==1 else 1] for x in b]
    close=[sign*x[3] for x in b]
    fail=next((k for k in range(1,6) if close[m+k-1]<level),None)
    confirm=next((k for k in range(fail+1,11) if close[m+k-1]<level and close[m+k-1]<lo[m+k-2]),None) if fail else None
    for arm,k in [('fade',0),('wait5',5),('failure',fail),('confirmed',confirm)]:
        if k is None:continue
        i=m+k
        e=b[i][0];stop=max(hi[:i])+.001*e
        risk=stop-sign*e
        if risk<=0:continue
        target=sign*e-risk
        result='time';exit_px=close[i+29]
        for j in range(i,i+30):
            if hi[j]>=stop:result='SL';exit_px=stop;break
            if lo[j]<=target:result='TP';exit_px=target;break
        gross=500*(sign*e-exit_px)/e
        fee=.00055*500*(1+sign*exit_px/e)
        groups[d,arm].append((t//3600000,sym,k,result,gross-fee,gross-2*fee))
with open(DATA / 'reversals.csv','w',newline='') as f:
    writer=csv.writer(f, lineterminator='\n')
    writer.writerow('original arm eligible trades median_min TP SL time net stress net_per_eligible hour_low hour_high symbol_low symbol_high'.split())
    for (d,arm),rows in groups.items():
        N=len(groups[d,'fade']);n=len(rows)
        line=[d,arm,N,n,st.median(x[2] for x in rows),*[sum(x[3]==r for x in rows) for r in ['TP','SL','time']],st.mean(x[4] for x in rows),st.mean(x[5] for x in rows),sum(x[4] for x in rows)/N]
        for col in (0,1):
            g=co.defaultdict(list)
            for x in rows:g[x[col]].append(x[4])
            v=[(sum(y),len(y)) for y in g.values()]
            bs=[]
            for _ in range(2000):
                p=rng.choices(v,k=len(v))
                bs.append(sum(y[0] for y in p)/sum(y[1] for y in p))
            line.extend([sorted(bs)[50],sorted(bs)[1949]])
        writer.writerow([round(x,3) if isinstance(x,float) else x for x in line])
# At minute five compare defensive exits with keeping the original stop through minute sixty.
obs=co.defaultdict(list)
for sym,d,t,m,sl,e,net in db.execute("select symbol,side,t_ms,minutes,sl_min,entry_open,net_60m_usd from alert_metrics where symbol!='BTCUSDT' and obs_mins>=60 and (sl_min is null or sl_min>5) and t_ms<1798664460000"):
    s=1 if d=='UP' else -1
    level=max(s*float(x) for x in levels[sym,d,t,m].values())
    b=bars(sym,t,t+6*60000)
    lost=s*b[4][3]<level
    gross=s*500*(b[5][0]/e-1)
    obs[d,lost].append((int(sl is not None and sl<=60),gross-.00055*(1000+s*gross)-net,t//3600000))
with open(DATA / 'warning.csv','w',newline='') as f:
    w=csv.writer(f, lineterminator='\n');w.writerow(['side','lost','n','SL60','exit_minus_hold','hourLow','hourHigh'])
    for (d,lost),rows in obs.items():
        by=co.defaultdict(list)
        for x,y,h in rows:by[h].append(y)
        v=[(sum(y),len(y)) for y in by.values()]
        bs=[]
        for _ in range(2000):
            p=rng.choices(v,k=len(v))
            bs.append(sum(y[0] for y in p)/sum(y[1] for y in p))
        w.writerow([d,lost,len(rows),st.mean(x[0] for x in rows),st.mean(x[1] for x in rows),sorted(bs)[50],sorted(bs)[1949]])
