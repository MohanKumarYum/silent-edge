"""Chronological model comparison per protocol.md. Needs only numpy and pandas."""
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "data" / "pressure"

import json
import numpy as np
import pandas as pd
rng=np.random.default_rng(20261012)
d=pd.read_pickle(DATA / 'panel.pkl')
assert (d.loc[(d.stop_time<60) & (d.first_minute>=0), 'first_net']<0).all(), 'stop sign check'
d['day']=d.t//1440
d['sym']=pd.factorize(d.symbol)[0]
minute=lambda date: int(pd.Timestamp(date,tz='UTC').timestamp()/60)
features='side distance risk beta 0_move 0_rs 0_flow 0_rise 0_squeeze 0_rv liquidity location trend btc accel touch impact expansion'.split()
for col in ['net','stress','size','factor']:
    d['staged_'+col]=sum(w*d[k+'_'+col] for w,k in zip([.25,.35,.40],['first','five','fifteen']))
d['staged_minute']=d.first_minute
arms='watch first late five fifteen pull staged'.split()
assert not (d.staged_size>500.00001).any()
assert not ((d.five_minute>=0)&(d.first_minute<0)).any()
assert (d.first_minute.ge(0)==d.cross15).all()
assert np.isfinite(d[features].values).all()
def fit(train,score,target):
    cuts=np.unique
    X=[];bins={};trees=[]
    for k in features:
        edges=cuts(np.quantile(d[k].values[train],[.02,.05,.1,.2,.3,.4,.5,.6,.7,.8,.9,.95,.98,.99]))
        bins[k]=edges.tolist()
        X.append(np.searchsorted(edges,d[k].values,'left').astype('uint8'))
    X=np.asarray(X)
    y=d[target].to_numpy(float)
    p=np.full(len(d),y[train].mean())
    for it in range(20):
        rem=y-p
        def branch(rows,apply,depth):
            if not len(rows):return 0.
            r=rem[rows]
            total=r.sum()
            gain=0;split=None
            if depth and len(rows)>=1000:
                for j,x in enumerate(X):
                    v=x[rows]
                    n=np.bincount(v).cumsum()
                    a=np.bincount(v,weights=r).cumsum()
                    b=len(rows)-n
                    g=a*a/(n+200)+(total-a)**2/(b+200)-total**2/(len(rows)+200)
                    g[(n<500)|(b<500)]=-np.inf
                    z=g.argmax()
                    if g[z]>gain:gain=g[z];split=j,z
            if split is None:
                step=.18*total/(len(rows)+200)
                p[apply]+=step
                return float(step)
            else:
                j,z=split
                left=X[j,rows]<=z;use=X[j,apply]<=z
                return [features[j],bins[features[j]][z],branch(rows[left],apply[use],depth-1),branch(rows[~left],apply[~use],depth-1)]
        trees.append(branch(train,score,2))
    if fold=="test":
        with open(DATA / (target+"_model.json"),"w") as fp:json.dump(dict(base=float(y[train].mean()),trees=trees,threshold=float(np.quantile(p[train],.95))),fp)
    return p

summary=[];tests=[];profiles=[];thresholds=[];byday=[]
def compare(name,g,y,select=None,ref=None):
    w=np.ones(len(g)) if select is None else select.astype(float)
    v=np.zeros(len(g)) if ref is None else ref.astype(float)
    res={'test':name,'n':w.sum(),'effect':y@w/w.sum()-(y@v/max(1,v.sum()))}
    vals=np.c_[w*y,w,v*y,v]
    for axis in ['day','sym']:
        ids=np.unique(g[axis].values,return_inverse=True)[1]
        sums=np.stack([np.bincount(ids,weights=x) for x in vals.T],axis=1)
        n=len(sums)
        def est(z):return z[:,0]/z[:,1]-z[:,2]/np.maximum(1,z[:,3])
        bs=est(rng.multinomial(n,np.ones(n)/n,4000)@sums)
        jk=est(sums.sum(0)-sums)
        res[axis+'Lo'],res[axis+'Hi']=np.quantile(bs,[.025,.975])
        res[axis+'Min']=min(jk);res[axis+'Max']=max(jk)
        if axis=='day':
            z=sums[:,0]/w.sum()-sums[:,2]/max(1,v.sum())
            res['p']=(1+(abs(rng.choice([-1,1],(19999,n))@z)>=abs(res['effect'])-1e-10).sum())/20000
    tests.append(res)

for fold,begin,finish in [('check','2026-11-21','2026-12-10'),('test','2026-12-10','2026-12-30')]:
    t=minute(begin);end=minute(finish)
    alt=d.symbol.ne('MAGMAUSDT')
    train=np.flatnonzero(alt & (d.t+60<=t))
    test=np.flatnonzero(alt & (d.t>=t)&(d.t+60<=end))
    score=np.arange(len(d))
    g=d.iloc[test].copy()
    screens={'all':np.ones(len(g),bool)}
    for name,key in [('vol','0_rv'),('pressure','runner'),('edge','first_net')]:
        p=d[key].values if name=='vol' else fit(train,score,key)
        threshold=np.quantile(p[train],.95)
        screens[name]=p[test]>=threshold
        g[name]=screens[name]
        thresholds.append([fold,name,len(train),len(test),threshold])
        if fold=='test':
            d[name+'_score']=p
            d[name+'_selected']=p>=threshold
    print(fold,len(train),len(g),flush=True)
    for key,mask in screens.items():
        z=g.loc[mask]
        for label,f in [('all',z),('up',z[z.side==1]),('down',z[z.side==-1])]:
            for arm in arms:
                k=arm+'_'
                entry=f[k+'minute']
                net=f[k+'net']
                filled=entry>=0
                miss=~filled
                summary.append(dict(fold=fold,screen=key,side=label,arm=arm,n=len(f),symbols=f.sym.nunique(),
                    runner=f.runner.mean(),cross=f.cross15.mean(),fills=filled.sum(),stop=(filled&(f.stop_time<60)).sum(),
                    missed_winners=(miss&(f.first_net>0)).sum(),avoided_losers=(miss&(f.first_net<0)).sum(),
                    median_delay=entry[filled].median(),mean=net.mean(),per_fill=net[filled].mean(),stress=f[k+'stress'].mean(),
                    residual=(net-f[k+'factor']).mean(),avg_size=f[k+'size'].mean(),total=net.sum()))
        for day,f in z.groupby('day'):
            byday.append(dict(day=str(pd.Timestamp(day,unit='D').date()),fold=fold,screen=key,n=len(f),runner=f.runner.mean(),
                      **{k:f[k+'_net'].mean() for k in arms}))
    if fold=='test':
        f=g[g.pressure]
        compare('runner minus volatility',g,g.runner.to_numpy(float),screens['pressure'],screens['vol'])
        for arm,other in [('first','five'),('first','pull'),('staged','five'),('first',None)]:
            compare(arm+' minus '+str(other),f,(f[arm+'_net']-(f[other+'_net'] if other else 0)).values)
        z=g[g.edge]
        compare('edge first net',z,z.first_net.values)
        for k in [30,15,10,5,3,1,0]:
            for var in ['move','rs','flow','rise','squeeze','rv']:
                x=g[str(k)+'_'+var]
                # Matching on pre-watch volatility decile and direction for diagnostic only.
                strata=[pd.qcut(g['0_rv'],10,labels=False,duplicates='drop'),g.side]
                matched=x.where(~g.runner).groupby(strata).transform('mean')
                profiles.append([k,var,x[g.runner].median(),x[~g.runner].median(),(x-matched)[g.runner].mean()])
        g['score']=d.loc[g.index,'pressure_score']
        g['vol_score']=d.loc[g.index,'vol_score']
        g[['vol_score','score','symbol','side','t','level','price','stop','runner','pressure','edge','vol','first_minute','first_net','five_net','pull_net','staged_net']].to_csv(DATA / 'test_events.csv.gz',index=False,float_format='%.7g')
for data,file,cols in [(summary,'performance',None),(byday,'daily',None),(thresholds,'thresholds','fold screen train test threshold'),(profiles,'lead_profile','minutes_before_watch feature runner_median other_median matched_difference')]:
    pd.DataFrame(data,columns=cols.split() if cols else None).to_csv(DATA / (file+'.csv'),index=False,float_format='%.8g')
r=pd.DataFrame(tests).sort_values('p')
r['q']=np.minimum(1,(r.p*len(r)/np.arange(1,len(r)+1))[::-1].cummin()[::-1])
r.to_csv(DATA / 'inference.csv',index=False,float_format='%.8g')
m=d[(d.symbol=='MAGMAUSDT')&(d.t>=minute('2026-12-27'))].copy()
m['utc']=pd.to_datetime(m.t,unit='m')
m.to_csv(DATA / 'magma_watches.csv',index=False,float_format='%.8g')
print(r.round(4).to_string(index=False))
