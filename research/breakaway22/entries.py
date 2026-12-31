"""Offline entry experiments on the audit.py snapshot."""
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "data" / "breakaway22"

from snapshot import snapshot
import sqlite3
import numpy as np
import pandas as pd
db=sqlite3.connect('file:../../bt_trace/breakaway/audit_store.db?mode=ro',uri=True)
b=snapshot(db,'candles_1m').sort_values('ts')
db.close()
bars={k:v.iloc[:,1:].values for k,v in b.groupby('symbol')}
btc=bars['BTCUSDT']
a=pd.read_pickle(DATA / 'events.pkl')
rows=[]
for z in a[(a.symbol!='BTCUSDT')&(a.obs_mins>=120)].itertuples():
    s=1 if z.side=='UP' else -1
    t=z.t_ms
    f=bars[z.symbol]
    i=int((t-f[0,0])/60000)
    j=int((t-btc[0,0])/60000)
    q=f[i:i+120]
    adverse=s*q[:,3 if s==1 else 2]
    good=s*q[:,2 if s==1 else 3]
    ref=z.ref_close
    stop=s*z.stop
    assert q[0,0]==t and t%300000==0
    # In every arm size from the same signal, never upsize on retracement.
    size=500*min(1,1/z.risk)
    orders={'now':(0,q[0,1])}
    for k in [5,15]:
        if adverse[:k].min()>stop:
            orders['wait'+str(k)]=(k,q[k,1])
            if s*(q[k-1,4]-ref)>0:orders['confirm'+str(k)]=(k,q[k,1])
    prior=s*f[i-5:i,3 if s==1 else 2].min() if s==1 else -f[i-5:i,2].max()
    for k in [5,10,15]:
        if adverse[:k].min()<=stop:break
        if adverse[k-5:k].min()<=prior+.0015*abs(prior) and s*q[k-1,4]>max(prior,s*q[k-5,1]):
            orders['retest']=(k,q[k,1]);break
    for share in [.25,.5]:
        px=ref+share*(z.stop-ref)
        fills=np.flatnonzero(adverse[1:15]<s*px)
        if adverse[0]>stop and len(fills):orders['limit'+str(share)]=(int(fills[0])+1,px)
    for name in ['now','wait5','wait15','confirm5','confirm15','retest','limit0.25','limit0.5']:
        k,e=orders.get(name,(0,0))
        filled=bool(e and s*e>stop)
        net=stress=factor=0.
        if filled:
            target=e*(1+s*.02)
            hit=(good>=s*target)
            if name.startswith('limit'):hit[k]=False
            indices=np.flatnonzero(((adverse<=stop)|hit)&(np.arange(120)>=k))
            end=indices[0] if len(indices) else 119
            px=z.stop if adverse[end]<=stop else target if hit[end] else q[end,4]
            gross=size*s*(px/e-1)
            fee=size*.00055*(1+px/e)
            net=gross-fee
            stress=gross-2*fee
            factor=size*s*z.beta*(btc[j+end,4]/btc[j+k,1]-1)
            if name=='now':assert abs(net-z.P2120*size/500)<1e-6
        rows.append([z.Index,t,z.symbol,z.side,z.kind,z.highest_level,name,filled,net,stress,stress-factor])
d=pd.DataFrame(rows,columns='id t symbol side kind level entry filled net stress residual'.split())
rng=np.random.default_rng(22)
out=[]
for label,sub in [('UP',d[d.side=='UP']),('DOWN',d[d.side=='DOWN']),('DOWNcont',d[(d.side=='DOWN')&(d.kind=='continuation')]),('DOWNcont5h',d[(d.side=='DOWN')&(d.kind=='continuation')&(d.level=='5h')])]:
    for cooldown in [0,120]:
        last={};keep=[]
        for z in sub[sub.entry=='now'].itertuples():
            if z.t>=last.get(z.symbol,0):
                last[z.symbol]=z.t+cooldown*60000;keep.append(z.id)
        g=sub[sub.id.isin(keep)]
        base=g[g.entry=='now'].set_index('id').stress
        for key,f in g.groupby('entry'):
            f=f.set_index('id').copy()
            f['delta']=f.stress-base
            row=dict(group=label,cooldown=cooldown,arm=key,n=len(f),fills=f.filled.sum(),symbols=f.symbol.nunique(),net=f.net.mean(),stress=f.stress.mean(),resid=f.residual.mean(),delta=f.delta.mean())
            for unit,ids in [('hour',f.t//3600000),('symbol',f.symbol)]:
                x=f.assign(n=1).groupby(ids)[['stress','delta','n']].sum().values
                n=len(x)
                rep=rng.multinomial(n,np.ones(n)/n,3000)@x
                for idx,metric in enumerate(['stress','delta']):
                    row[unit+metric+'Low'],row[unit+metric+'High']=np.quantile(rep[:,idx]/rep[:,2],[.025,.975])
            for j in range(4):
                w=f[(f.t>=a.t_ms.min()+j*306*60000)&(f.t<a.t_ms.min()+(j+1)*306*60000)]
                row['block'+str(j)]=w.stress.mean()
            out.append(row)
pd.DataFrame(out).to_csv(DATA / 'entries.csv',index=False,float_format='%.6g')
