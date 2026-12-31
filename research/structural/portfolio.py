"""No-ranking, timestamp-order slot-capacity replay for the causal non-dump short candidates."""
from pathlib import Path
import numpy as np,pandas as pd
ROOT=Path(__file__).resolve().parents[1] / "data" / "structural";B=4000;SEED=31122026
D0=int(pd.Timestamp('2026-10-02',tz='UTC').timestamp()//86400);D1=int(pd.Timestamp('2026-12-30',tz='UTC').timestamp()//86400)
o=pd.read_csv(ROOT/'outcomes_funding.csv.gz')
o=o[(o.policy=='hold')&(o.side==-1)&(o.regime!='dump')&(o.n.isin([7,20]))&(o.hold.isin([240,1440]))&(o.sizing.isin(['fixed500','capacity']))].copy()
rows=[]
for n,h in [(7,240),(7,1440),(20,240),(20,1440)]:
 z=o[(o.n==n)&(o.hold==h)]
 for sizing in ('fixed500','capacity'):
  q=z[z.sizing==sizing].sort_values(['t','symbol']);active=[];taken=[];blocked=0
  for r in q.itertuples():
   ent=r.t+1;active=[a for a in active if a[0]>ent]
   if len(active)>=2 or any(a[1]==r.symbol for a in active):blocked+=1;continue
   active.append((ent+h,r.symbol));taken.append(r)
  g=pd.DataFrame([r._asdict() for r in taken])
  row=dict(n=n,hold=h,sizing=sizing,candidates=len(q),filled=len(g),blocked=blocked,
       fill_rate=len(g)/len(q),symbols=g.symbol.nunique(),days=g.day.nunique(),
       mean_gross=g.gross.mean(),mean_fees=g.fees.mean(),mean_funding=g.funding_pnl.mean(),
       mean_net=g.net_with_funding.mean(),mean_2xfee=g.net_with_funding_2xfee.mean(),
       mean_slip5=g.net_with_funding_slip5.mean(),total_net=g.net_with_funding.sum(),
       worst_month=g.assign(month=pd.to_datetime(g.day*86400,unit='s',utc=True).dt.strftime('%Y-%m')).groupby('month').net_with_funding.mean().min())
  for col,label in [('net_with_funding','net'),('net_with_funding_2xfee','2xfee'),('net_with_funding_slip5','slip5')]:
   day=g.groupby('day')[col].agg(['sum','count']).reindex(range(D0,D1+1),fill_value=0)
   sym=g.groupby('symbol')[col].agg(['sum','count'])
   rng=np.random.default_rng(SEED+n+h+sum(map(ord,sizing+col)))
   for name,a in [('day',day),('symbol',sym)]:
    ix=rng.integers(0,len(a),(B,len(a)));v=a['sum'].to_numpy()[ix].sum(1)/np.maximum(a['count'].to_numpy()[ix].sum(1),1)
    lo,hi=np.quantile(v,[.025,.975]);row[f'{label}_{name}_ci_low']=lo;row[f'{label}_{name}_ci_high']=hi
   dsum=g.groupby('day')[col].sum(); ss=dsum.sum(); pv=np.random.default_rng(SEED+91).choice([-1.,1.],(20000,len(dsum)))@dsum.to_numpy()
   row[f'{label}_p_signflip']=(1+np.sum(pv>=ss))/20001
   row[f'{label}_loo_day_min']=(ss-dsum).div(len(g)-g.groupby('day').size()).min()
   sy=g.groupby('symbol')[col].sum();row[f'{label}_loo_symbol_min']=(ss-sy).div(len(g)-g.groupby('symbol').size()).min()
  rows.append(row)
out=pd.DataFrame(rows);out.to_csv(ROOT/'portfolio.csv',index=False);print(out.to_string(index=False))
