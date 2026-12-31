"""Chronological two-short-slot portfolio check for the structural-stop candidate."""
from pathlib import Path
import numpy as np,pandas as pd
R=Path(__file__).resolve().parents[1] / "data" / "structural";B=4000;P=20000;SEED=31122026
D0=int(pd.Timestamp('2026-10-02',tz='UTC').timestamp()//86400);D1=int(pd.Timestamp('2026-12-30',tz='UTC').timestamp()//86400)
z=pd.read_csv(R/'stop_outcomes.csv.gz');z=z[(z.n==20)&(z.side==-1)&(z.regime!='dump')&(z.hold.isin([240,1440]))]
rows=[];selected=[]
for h in (240,1440):
 for sizing in ('fixed500','risk500','capacity'):
  q=z[(z.hold==h)&(z.sizing==sizing)].sort_values(['t','symbol']);active=[];taken=[];blocked=0
  for r in q.itertuples():
   ent=r.t+1;active=[x for x in active if x[0]>ent]
   if len(active)>=2 or any(x[1]==r.symbol for x in active):blocked+=1;continue
   active.append((ent+r.held_min,r.symbol));taken.append(r)
  g=pd.DataFrame([r._asdict() for r in taken]);g['sizing']=sizing;selected.append(g)
  row=dict(hold=h,sizing=sizing,candidates=len(q),fills=len(g),blocked=blocked,fill_rate=len(g)/len(q),symbols=g.symbol.nunique(),days=g.day.nunique(),stop_rate=g.stop_hit.mean(),mean_size=g['size'].mean(),gross=g.gross.mean(),fees=g.fees.mean(),funding=g.funding.mean(),net=g.net.mean(),net2x=g.net2xfee.mean(),slip5=g.netslip5.mean(),total=g.net.sum(),median=g.net.median(),win=(g.net>0).mean())
  for key in ('day','symbol'):
   a=g.groupby(key).net.agg(['sum','count'])
   if key=='day':a=a.reindex(range(D0,D1+1),fill_value=0)
   rng=np.random.default_rng(SEED+h+sum(map(ord,sizing+key)));ix=rng.integers(0,len(a),(B,len(a)));v=a['sum'].to_numpy()[ix].sum(1)/np.maximum(a['count'].to_numpy()[ix].sum(1),1)
   row[key+'_ci_low'],row[key+'_ci_high']=np.quantile(v,[.025,.975]);lo=(g.net.sum()-a['sum'])/(len(g)-a['count']).replace(0,np.nan);row['loo_'+key+'_min']=lo.min()
  hgr=g.assign(hour=g.t.astype('int64')//60).groupby('hour').net.agg(['sum','count']);row['loo_hour_min']=((g.net.sum()-hgr['sum'])/(len(g)-hgr['count']).replace(0,np.nan)).min()
  d=g.groupby('day').net.sum().to_numpy();sg=np.random.default_rng(SEED+88+h).choice([-1.,1.],(P,len(d)))@d;row['p_signflip']=(1+np.sum(sg>=g.net.sum()))/(P+1)
  m=g.assign(month=pd.to_datetime(g.day*86400,unit='s',utc=True).dt.strftime('%Y-%m')).groupby('month').net.mean();row['worst_month']=m.min();rows.append(row)
out=pd.DataFrame(rows);out.to_csv(R/'stop_portfolio.csv',index=False)
pd.concat(selected,ignore_index=True).to_csv(R/'stop_portfolio_selected.csv.gz',index=False)
print(out.to_string(index=False))
