"""Replay simultaneous arrivals and compare matched exits with fixed admission budgets."""
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "data" / "continuation"

import numpy as np
import pandas as pd
rng=np.random.default_rng(109)
p=pd.read_pickle(DATA / 'scores.pkl')
p[p.symbol.eq('MAGMAUSDT')].to_csv(DATA / 'magma.csv',index=False,float_format='%.8g')
p=p[~p.symbol.eq('MAGMAUSDT')].copy().reset_index(drop=True)
p['id']=np.arange(len(p))
strategies=['hold','R1','P2','half','atr','fail3','time15','asymmetric','late']
models=['continuation','no_oi','dollars','vol']
days=np.arange(p.day.min(),p.day.max()+1)
def select(model,limit,dynamic=None):
    candidates=p[p[model+'_ok']].sort_values(['time',model,'symbol','side'],ascending=[True,False,True,True])
    active=[];kept=[];exposure=[]
    release=p[dynamic+'_end'].values if dynamic else None
    for x in candidates[['id','time','symbol','side','t','size']].itertuples(index=False):
        active=[a for a in active if a[0]>x.time]
        if len(active)>=limit or any(a[1]==x.symbol for a in active):continue
        if sum(a[2]==x.side for a in active)>=(limit+1)//2:continue
        end=x.t+60 if dynamic is None else x.time+int(release[x.id])+1
        active.append((end,x.symbol,x.side,x.size));kept.append(x.id)
        exposure.append(sum(a[3] for a in active))
    z=p.loc[kept].copy()
    z['exposure']=exposure
    assert z.exposure.max()<=limit*500+.001
    return z
def describe(f,model,limit,exit,mode):
    k=exit+'_'
    y=f[k+'net']
    daily=y.groupby(f.day).sum().reindex(days,fill_value=0)
    cum=np.r_[0,daily.cumsum()]
    largest=y.groupby(f.symbol).sum().nlargest(2).sum()
    return dict(model=model,cap=limit,policy=mode,exit=exit,n=len(f),symbols=f.symbol.nunique(),
           active_days=f.day.nunique(),clean=f.clean.mean(),follow=f.follow.mean(),win=(y>0).mean(),
           avgsize=f['size'].mean(),peak_notional=f.exposure.max(),mean=y.mean(),total=y.sum(),
           gross=(y+f[k+'fee']+f[k+'fund']).sum(),fees=f[k+'fee'].sum(),funding=f[k+'fund'].sum(),
           stress=(y-f[k+'fee']).mean(),residual=(y-f[k+'btc']).mean(),
           liquid=(y*f.liquid_fraction).mean(),ex_top2=y.sum()-largest,
           positive_days=(daily>0).sum(),worst_day=daily.min(),daily_dd=(np.maximum.accumulate(cum)-cum).max())
if __name__=="__main__":
    out=[];base={};byday=[];byfold=[]
    for model in models:
        for lim in [1,3,5,10]:
            z=select(model,lim)
            for key in strategies:out.append(describe(z,model,lim,key,'reserved'))
            if lim!=3:continue
            base[model]=z
            for key in strategies:
                if key!='late':out.append(describe(select(model,3,key),model,3,key,'release'))
            for dt,g in z.groupby('day'):
                byday.append(dict(model=model,date=str(pd.Timestamp(dt,unit='D').date()),n=len(g),**{key:g[key+'_net'].sum() for key in strategies}))
            for (fold,side),g in z.groupby(['fold','side']):
                byfold.append(dict(model=model,fold=fold,side=side,n=len(g),clean=g.clean.mean(),
                      **{key:g[key+'_net'].mean() for key in strategies}))
    for file,data in [('portfolio',out),('daily',byday),('direction',byfold)]:
        pd.DataFrame(data).to_csv(DATA / (file+'.csv'),index=False,float_format='%.8g')
    g=base['continuation']
    g.to_csv(DATA / 'admissions.csv.gz',index=False,float_format='%.8g')
    results=[]
    def test(label,w,metric,control=None,other=None):
        z=w[['day','symbol']].copy()
        z['a']=w[metric] if other is None else w[metric]-w[other]
        z['n']=1.;z['b']=0.;z['m']=0.
        if control is not None:
            v=control[['day','symbol']].copy()
            v['a']=0.;v['n']=0.;v['b']=control[metric];v['m']=1.
            z=pd.concat([z,v])
        def effect(x):return x[...,0]/x[...,1]-x[...,2]/np.maximum(x[...,3],1)
        d=dict(test=label,n=len(w))
        for axis in ['day','symbol']:
            mat=z.groupby(axis)[['a','n','b','m']].sum()
            if axis=='day':mat=mat.reindex(days,fill_value=0)
            sums=mat.to_numpy();total=sums.sum(0);d['mean']=effect(total)
            N=len(sums)
            sims=effect(rng.multinomial(N,np.ones(N)/N,4000)@sums)
            d[axis+'Lo'],d[axis+'Hi']=np.quantile(sims,[.025,.975])
            jk=effect(total-sums)
            d[axis+'Min']=jk.min();d[axis+'Max']=jk.max()
            if axis=='day':
                scores=sums[:,0]/total[1]-sums[:,2]/max(1,total[3])
                d['p']=(1+(abs(rng.choice([-1,1],(19999,N))@scores)>=abs(d['mean'])-1e-10).sum())/20000
        results.append(d)

    test('clean vs vol',g,'clean',base['vol'])
    test('clean vs no positioning',g,'clean',base['no_oi'])
    test('hold',g,'hold_net')
    for key in ['half','fail3','atr','asymmetric']:test(key+' minus hold',g,key+'_net',other='hold_net')
    test('dollars hold',base['dollars'],'hold_net')
    r=pd.DataFrame(results).sort_values('p')
    r['q']=np.minimum(1,(r.p*len(r)/np.arange(1,len(r)+1))[::-1].cummin()[::-1])
    r.to_csv(DATA / 'inference.csv',index=False,float_format='%.8g')
    print(r.round(4).to_string(index=False))
    p['bin']=p.groupby('fold').continuation.transform(lambda x:pd.qcut(x.rank(method='average'),10,labels=False,duplicates='drop'))
    p.groupby('bin').agg(n=('clean','size'),score=('continuation','mean'),clean=('clean','mean'),follow=('follow','mean'),hold=('hold_net','mean'),half=('half_net','mean'),p2=('P2_net','mean'),size=('size','mean')).to_csv(DATA / 'deciles.csv')
    print('All',len(p),'nonreturn',p.clean.mean(),'follow',p.follow.mean(),'hold',p.hold_net.mean(),'missing oi,funding',p.oiMissing.sum(),p.fundMissing.sum())
