"""Expanding out-of-time scoring. Fixed parameters, no test-period searches."""
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "data" / "continuation"

import numpy as np
import pandas as pd
import json
d=pd.read_pickle(DATA / 'results.pkl').sort_values(['time','symbol','side']).reset_index(drop=True)
minute=lambda text:int(pd.Timestamp(text,tz='UTC').timestamp()/60)
dates=['2026-11-01','2026-11-16','2026-12-01','2026-12-16','2026-12-30 22:00']
features='side risk distance liquidity trend beta 0_rv 0_rs 0_flow 0_rise 0_squeeze 0_move location accel touch expansion elapsed width beyond cushion impulse acceleration relative5 signed5 btc15 burst impact turn closepos rv atr breadth relativeMarket simultaneous rank'.split()
position='oiMissing oi60 oiSigned fundMissing funding'.split()
all_features=features+position
assert np.isfinite(d[all_features].to_numpy(float)).all()
def bins(training):
    X=[];ticks=[]
    for name in all_features:
        z=d[name].to_numpy(float)
        cuts=np.unique(np.quantile(z[training],[.01,.025,.05,.1,.2,.3,.4,.5,.6,.7,.8,.9,.95,.975,.99]))
        X.append(np.searchsorted(cuts,z,'left').astype('uint8'));ticks.append(cuts)
    return np.asarray(X),ticks

def fit(training,apply,target,positioning):
    y=d[target].to_numpy(float)
    base=y[training].mean()
    p=np.full(len(d),base)
    trees=[]
    variables=len(all_features) if positioning else len(features)
    for it in range(24):
        rem=y-p
        def branch(rows,use,depth):
            r=rem[rows];total=r.sum();best=0;split=None
            if len(rows)>=500 and depth>0:
                for j in range(variables):
                    vals=X[j,rows]
                    count=np.bincount(vals).cumsum()
                    left=np.bincount(vals,weights=r).cumsum()
                    right=len(rows)-count
                    g=left**2/(count+100)+(total-left)**2/(right+100)-total**2/(len(rows)+100)
                    g[(count<250)|(right<250)]=-np.inf
                    k=int(g.argmax())
                    if g[k]>best:
                        best=g[k];split=(j,k)
            if split is None:
                pred=.17*total/(len(rows)+100)
                p[use]+=pred
                return float(pred)
            j,k=split; a=X[j,rows]<=k;b=X[j,use]<=k
            return [all_features[j],float(ticks[j][k]),branch(rows[a],use[b],depth-1),branch(rows[~a],use[~b],depth-1)]
        trees.append(branch(training,apply,2))
    return p,dict(base=float(base),trees=trees)
if __name__=="__main__":
    details=[];output=[]
    for num,(start,end) in enumerate(zip(dates,dates[1:]),1):
        lo,hi=map(minute,[start,end])
        train=np.flatnonzero((d.symbol!='MAGMAUSDT')&(d.t+60<=lo))
        test=np.flatnonzero((d.time>=lo)&(d.time<hi))
        assert d.iloc[train].time.max()<lo
        apply=np.r_[train,test]
        X,ticks=bins(train)
        g=d.iloc[test].copy()
        g['fold']=num
        for model,target in [('continuation','clean'),('no_oi','clean'),('dollars','hold_net'),('vol','rv')]:
            if model=='vol':
                p=d.rv.values
            else:
                p,info=fit(train,apply,target,model!='no_oi')
            cutoff=np.quantile(p[train],.95)
            g[model]=p[test]
            g[model+'_ok']=p[test]>=cutoff
            if model!='vol' and num==4:
                with open(DATA / (model+'.json'),'w') as f:json.dump(dict(threshold=cutoff,**info),f)
            z=g[(g.symbol!='MAGMAUSDT') & g[model+'_ok']]
            details.append(dict(fold=num,start=start,end=end,model=model,train=len(train),test=(g.symbol!='MAGMAUSDT').sum(),threshold=cutoff,
                         selected=len(z),clean=z.clean.mean(),follow=z.follow.mean(),net=z.hold_net.mean(),stress=(z.hold_net-z.hold_fee).mean()))
        output.append(g)
        print('fold',num,len(train),len(test),flush=True)
    pd.DataFrame(details).to_csv(DATA / 'folds.csv',index=False)
    pd.concat(output).to_pickle(DATA / 'scores.pkl')
