"""Independently replay a deterministic sample of OOS admissions against the raw store."""
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "data" / "continuation"

import sys,json
sys.path.insert(0,'../history')
import pandas as pd
import numpy as np
from reader import connect
db=connect()
p=pd.read_pickle(DATA / 'scores.pkl')
g=pd.read_csv(DATA / 'admissions.csv.gz')
z=p.merge(g[['symbol','t','side']].astype({'t':'int64'}))
assert len(z)==len(g)
active=[]
for x in z.sort_values('time').itertuples():
    active=[i for i in active if i[0]>x.time]
    assert x.symbol not in [i[1] for i in active]
    active.append((x.t+60,x.symbol,x.side))
    assert len(active)<=3 and sum(i[2]==x.side for i in active)<=2
tree=json.load(open(DATA / 'continuation.json'))
def evaluate(branch,r):
    if isinstance(branch,float):return branch
    key,cut,left,right=branch
    return evaluate(left if r[key]<=cut else right,r)
for _,r in p[p.fold.eq(4)].iloc[::50].iterrows():
    assert np.isclose(tree['base']+sum(evaluate(t,r) for t in tree['trees']),r.continuation)
tested=0
for _,x in z.iloc[::max(1,len(z)//400)].iterrows():
    t=int(x.time)*60000
    end=int(x.t+60)*60000
    bars=db.execute('select open,high,low,close from candles_1m where symbol=? and ts>=? and ts<? order by ts',(x.symbol,t,end)).fetchall()
    funding=dict(db.execute('select ts,rate from funding_rates where symbol=? and ts>? and ts<?',(x.symbol,t,end)))
    s=x.side;entry=bars[0][0];risk=abs(entry-x.stop)
    assert len(bars)==x.length
    assert x.clean==all((lo>=x.level if s==1 else hi<=x.level) for _,hi,lo,_ in bars[:15])
    for key in ['hold','R1','P2','half','atr','fail3','time15','asymmetric','late']:
        method=('atr' if s==1 else 'P2') if key=='asymmetric' else key
        px=entry;left=1.;profit=0.;st=x.stop;carry=0.
        for i,(op,hi,lo,cl) in enumerate(bars):
            k=t+i*60000
            if method=='late':
                if i==0:
                    if (lo<=st if s==1 else hi>=st):break
                    continue
                if i==1:
                    px=op
                    if (op-st)*s<=0:break
            if i>int(method=='late'):carry+=left*s*funding.get(k,0)*bars[i-1][3]
            def take(amt,v):
                return amt*((v-px)*s-.00055*(v+px))
            if method=='fail3' and i==3 and (bars[2][3]-x.level)*s<=0:
                profit+=take(left,op);break
            if (lo<=st if s==1 else hi>=st):
                profit+=take(left,min(st,op) if s==1 else max(st,op));break
            if method in ('P2','R1','half') and left==1:
                target=px+s*(.02*px if method=='P2' else risk)
                if (hi>=target if s==1 else lo<=target):
                    if method=='half':
                        profit+=take(.5,target);left=.5
                        st=px+s*min(.0012*px,.9*risk)
                    else:
                        profit+=take(1,target);break
            if method=='atr':
                new=cl-s*max(2*x.atr,.001)*x.first_close
                st=max(st,new) if s==1 else min(st,new)
            if (method=='time15' and i==14) or i==len(bars)-1:
                profit+=take(left,cl);break
        assert abs((profit-carry)*x['size']/px-x[key+'_net'])<1e-6,(x.symbol,t,key,profit,carry)
        tested+=1
print('Verified',tested,'execution paths and',len(z),'portfolio admissions')
