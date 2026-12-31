"""Exploratory follow-up. Eligibility before ranking, contemporaneous relative-size screen."""
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "data" / "continuation"

import numpy as np
import pandas as pd
import portfolio as book
import model as m
d=m.d
models=['continuation','vol','dollars','runner','followRank','geometry']
scores=[];cutoffs=[]
for num,(start,end) in enumerate(zip(m.dates,m.dates[1:]),1):
    t,hi=map(m.minute,(start,end))
    train=np.flatnonzero((d.symbol!='MAGMAUSDT')&(d.t+60<=t))
    test=np.flatnonzero((d.time>=t)&(d.time<hi))
    m.X,m.ticks=m.bins(train)
    g=pd.read_pickle(DATA / 'scores.pkl').query('fold==@num').copy()
    assert (g.index==test).all()
    for name,target in [('runner','wins2'),('followRank','follow'),('geometry',None)]:
        if target:
            pred,_=m.fit(train,np.r_[train,test],target,True)
        else:pred=(d.beyond/d.rv).to_numpy()
        threshold=np.quantile(pred[train],.95)
        cutoffs.append([num,name,threshold])
        g[name]=pred[test];g[name+'_ok']=pred[test]>=threshold
    scores.append(g)
d=pd.concat(scores)
d.loc[(d.symbol=='MAGMAUSDT')&(d.time==29977427),['symbol','time','liquid_fraction','clean','wins2','follow']+models+[k+'_ok' for k in models]].to_csv(DATA / 'magma_screen.csv',index=False)
p=d[d.symbol.ne('MAGMAUSDT')].copy().reset_index(drop=True)
assert (book.p.time==p.time).all()
p['id']=np.arange(len(p))
book.p=p
rows=[];checks=[];byfold=[];tickets=[]
for name in models:
    for rule in ['original','full_size','50k_min']:
        flag=name+'_ok'
        initial=p[flag].copy()
        if rule=='full_size':p[flag]=initial & p.liquid_fraction.eq(1)
        if rule=='50k_min':p[flag]=initial & (np.expm1(p.liquidity)>=50000)
        z=book.select(name,3)
        cand=p[p[flag]]
        if rule=='full_size':
            tickets.append(z[['time','symbol','side','fold','level','stop','first_entry','size','clean','wins2','retouch_min','R1_net','P2_net','atr_net','hold_net','P2_fee','time15_net']].assign(model=name,score=z[name],utc=pd.to_datetime(z.time,unit='m')))
        for k in book.strategies:
            row=book.describe(z,name,3,k,rule)
            row.update(wins2=z.wins2.mean(),eligible=len(cand),before_cap=cand[k+'_net'].mean(),
                       turnover=np.median(np.expm1(z.liquidity)),beyond=z.beyond.median(),ratio=z.cushion.median())
            for axis in ['day','symbol']:
                mat=z.groupby(axis)[k+'_net'].agg(['sum','size'])
                if axis=='day':mat=mat.reindex(book.days,fill_value=0)
                a=mat.values;N=len(a)
                rep=book.rng.multinomial(N,np.ones(N)/N,2000)@a
                row[axis+'Lo'],row[axis+'Hi']=np.nanquantile(rep[:,0]/rep[:,1],[.025,.975])
                jk=(a.sum(0)-a)
                row[axis+'Min']=min(jk[:,0]/jk[:,1])
            rows.append(row)
        for fold,f in z.groupby('fold'):
            byfold.append(dict(model=name,rule=rule,fold=fold,n=len(f),wins2=f.wins2.mean(),clean=f.clean.mean(),**{k:f[k+'_net'].mean() for k in book.strategies}))
        p[flag]=initial
pd.DataFrame(rows).to_csv(DATA / 'liquidity.csv',index=False,float_format='%.8g')
pd.DataFrame(byfold).to_csv(DATA / 'liquidity_folds.csv',index=False)
pd.DataFrame(cutoffs,columns=['fold','model','cutoff']).to_csv(DATA / 'extra_thresholds.csv',index=False)

pd.concat(tickets).to_csv(DATA / 'liquid_tickets.csv.gz',index=False,float_format='%.8g')
