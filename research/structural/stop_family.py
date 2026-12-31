from pathlib import Path
import numpy as np,pandas as pd
R=Path(__file__).resolve().parents[1] / "data" / "structural";B=4000;P=20000;SEED=31122026
D0=int(pd.Timestamp('2026-10-02',tz='UTC').timestamp()//86400);D1=int(pd.Timestamp('2026-12-30',tz='UTC').timestamp()//86400)
z=pd.read_csv(R/'stop_outcomes.csv.gz');z=z[(z.hold==1440)&(z.sizing=='fixed500')]
groups=[]
for n in (3,7,20):
 for side in (-1,1):
  for regime in ('dump','rise','quiet','chop'):
   groups.append((f'state_{regime}',n,side,z[(z.n==n)&(z.side==side)&(z.regime==regime)]))
for n in (3,7,20):groups.append(('not_dump',n,-1,z[(z.n==n)&(z.side==-1)&(z.regime!='dump')]))
rows=[]
for typ,n,side,g in groups:
 if len(g)<40:continue
 row=dict(group=typ,n=n,side=side,events=len(g),symbols=g.symbol.nunique(),days=g.day.nunique(),stop_rate=g.stop_hit.mean(),gross=g.gross.mean(),fees=g.fees.mean(),funding=g.funding.mean(),net=g.net.mean(),net2x=g.net2xfee.mean(),netslip5=g.netslip5.mean(),median=g.net.median())
 for key in ('day','symbol'):
  a=g.groupby(key).net.agg(['sum','count'])
  if key=='day':a=a.reindex(range(D0,D1+1),fill_value=0)
  rng=np.random.default_rng(SEED+n+side+sum(map(ord,typ+key)));ix=rng.integers(0,len(a),(B,len(a)));v=a['sum'].to_numpy()[ix].sum(1)/np.maximum(a['count'].to_numpy()[ix].sum(1),1)
  row[key+'_ci_low'],row[key+'_ci_high']=np.quantile(v,[.025,.975])
 d=g.groupby('day').net.sum().to_numpy();sg=np.random.default_rng(SEED+44).choice([-1.,1.],(P,len(d)))@d;row['p_day_signflip']=(1+np.sum(sg>=g.net.sum()))/(P+1)
 rows.append(row)
out=pd.DataFrame(rows);p=out.p_day_signflip.to_numpy();order=np.argsort(p);v=p[order]*len(p)/np.arange(1,len(p)+1);v=np.minimum.accumulate(v[::-1])[::-1];q=np.empty_like(v);q[order]=np.minimum(v,1);out['q_BH_25']=q
out.rename(columns={'q_BH_25':'q_BH_27'},inplace=True)
out.to_csv(R/'stop_family.csv',index=False);print(out.sort_values('net',ascending=False).to_string(index=False))
