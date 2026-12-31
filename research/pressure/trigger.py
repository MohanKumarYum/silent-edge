"""Exploratory follow-up after inspecting the holdout. No additional tuning."""
import pandas as pd, numpy as np, sys
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "data" / "pressure"

sys.path.insert(0,str(Path('../history').resolve()))
from reader import connect
db=connect()
events=pd.read_csv(DATA / 'test_events.csv.gz')
keys=events[events.pressure][['t','symbol','side']]
d=pd.read_pickle(DATA / 'panel.pkl')
g=d.merge(keys)
g=pd.concat([g,d[(d.t==29977426)&(d.symbol=='MAGMAUSDT')]])
rows=[]
for a in g.itertuples():
    s=a.side;t=int(a.t)*60000
    bars=db.execute('select open,high,low,close from candles_1m where symbol=? and ts>=? and ts<? order by ts',(a.symbol,t,t+3600000)).fetchall()
    assert len(bars)==60
    # Arm one minute after watch. Require a new trade through level from inside.
    st=a.stop;lev=a.level;first=a.first_minute
    for rule in ['instant_retest','through','hold1','hold2','hold3']:
        ix=None
        if rule=='instant_retest':
            ref=lev
            if first>0:
                ix=next((i for i in range(first,first+15) if s*(bars[i][2 if s==1 else 1]-lev)<0),None)
        elif rule=='through':
            if s*(bars[0][3]-lev)<=0:
                for i in range(1,15):
                    if s*(bars[i][1 if s==1 else 2]-lev)>0:
                        ix=i;break
            ref=lev
        elif first>0:
            end=first+int(rule[-1])
            if all(s*(r[2 if s==1 else 1]-lev)>0 for r in bars[first:end]):
                ix=end
            ref=bars[end-1][3]
        if ix is None or ix>a.stop_time:continue
        entry=lev if rule=='instant_retest' else bars[ix][0]
        if rule=='through':
            entry=max(lev,entry) if s==1 else min(lev,entry)
        if s*(entry-st)<=0:continue
        size=min(500,5*ref/abs(ref-st))
        sl=a.stop_time<60
        px=st if sl else bars[-1][3]
        pnl=size*s*(px/entry-1)-size*.00055*(1+px/entry)
        rows.append(dict(symbol=a.symbol,t=a.t,day=a.t//1440,rule=rule,sl=sl,entry=entry,wait=ix,net=pnl,stress=pnl-size*.00055*(1+px/entry),size=size))
z=pd.DataFrame(rows)
print(z[z.symbol.eq('MAGMAUSDT')])
z=z[z.symbol.ne('MAGMAUSDT')]
rng=np.random.default_rng(20)
out=[]
for rule,f in z.groupby('rule'):
    q=dict(rule=rule,trades=len(f),stop=f.sl.mean(),delay=f.wait.median(),net=f.net.mean(),stress=f.stress.mean(),per_watch=f.net.sum()/len(keys))
    for axis in ['day','symbol']:
        x=f.groupby(axis).net.agg(['sum','size']).values
        bs=rng.multinomial(len(x),np.ones(len(x))/len(x),3000)@x
        q[axis+'Low'],q[axis+'High']=np.quantile(bs[:,0]/bs[:,1],[.025,.975])
    out.append(q)
pd.DataFrame(out).to_csv(DATA / 'trigger.csv',index=False)
print(pd.DataFrame(out).round(3).to_string(index=False))
