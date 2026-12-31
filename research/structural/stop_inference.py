from pathlib import Path
import numpy as np,pandas as pd
R=Path(__file__).resolve().parents[1] / "data" / "structural";B=4000;P=20000;SEED=31122026
D0=int(pd.Timestamp('2026-10-02',tz='UTC').timestamp()//86400);D1=int(pd.Timestamp('2026-12-30',tz='UTC').timestamp()//86400)
z=pd.read_csv(R/'stop_outcomes.csv.gz')
z=z[(z.n==20)&(z.side==-1)&(z.regime!='dump')&(z.hold==1440)]
rows=[]
for sizing in ('fixed500','risk500','capacity'):
 g=z[z.sizing==sizing].copy();row=dict(sizing=sizing,n=len(g),symbols=g.symbol.nunique(),days=g.day.nunique(),
 mean_size=g['size'].mean(),mean_risk=g.risk.mean(),stop_rate=g.stop_hit.mean(),median_stop_min=g.loc[g.stop_hit,'held_min'].median(),
 gross=g.gross.mean(),fees=g.fees.mean(),funding=g.funding.mean(),net=g.net.mean(),net2x=g.net2xfee.mean(),netslip5=g.netslip5.mean(),
 median=g.net.median(),win=(g.net>0).mean(),q05=g.net.quantile(.05),q95=g.net.quantile(.95),total=g.net.sum())
 for key in ('day','symbol'):
  a=g.groupby(key).net.agg(['sum','count'])
  if key=='day':a=a.reindex(range(D0,D1+1),fill_value=0)
  rng=np.random.default_rng(SEED+sum(map(ord,sizing+key)));ii=rng.integers(0,len(a),(B,len(a)))
  v=a['sum'].to_numpy()[ii].sum(1)/np.maximum(a['count'].to_numpy()[ii].sum(1),1)
  row[key+'_ci_low'],row[key+'_ci_high']=np.quantile(v,[.025,.975])
  vals=(g.net.sum()-a['sum'])/(len(g)-a['count']).replace(0,np.nan)
  row['loo_'+key+'_min'],row['loo_'+key+'_max']=vals.min(),vals.max()
 h=g.assign(hour=g.t.astype('int64')//60).groupby('hour').net.agg(['sum','count'])
 vals=(g.net.sum()-h['sum'])/(len(g)-h['count']).replace(0,np.nan);row['loo_hour_min'],row['loo_hour_max']=vals.min(),vals.max()
 ds=g.groupby('day').net.sum().to_numpy();sg=np.random.default_rng(SEED+99).choice([-1.,1.],(P,len(ds)))@ds;row['p_day_signflip']=(1+np.sum(sg>=g.net.sum()))/(P+1)
 sym=g.groupby('symbol').net.sum();row['top5_abs_symbol_share']=sym.abs().nlargest(5).sum()/sym.abs().sum()
 rows.append(row)
out=pd.DataFrame(rows);out.to_csv(R/'stop_inference.csv',index=False);print(out.to_string(index=False))
