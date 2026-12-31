"""Exploratory funding-adjusted rolling BTC beta attribution, with cluster uncertainty."""
from pathlib import Path
import numpy as np
import pandas as pd
ROOT=Path(__file__).resolve().parents[1] / "data" / "structural"; SEED=31122026; B=4000; P=20000
D0=int(pd.Timestamp('2026-10-02',tz='UTC').timestamp()//86400);D1=int(pd.Timestamp('2026-12-30',tz='UTC').timestamp()//86400)
a=pd.read_csv(ROOT/'beta_attribution.csv.gz')
f=pd.read_csv(ROOT/'outcomes_funding.csv.gz')
f=f[(f.policy=='hold')&(f.sizing=='fixed500')][['symbol','side','t','n','hold','net_with_funding','funding_pnl','net_with_funding_2xfee','net_with_funding_slip5']]
x=a.merge(f,on=['symbol','side','t','n','hold'],how='inner',validate='one_to_one')
x['btc_class']=np.where(x.regime=='dump','dump','not_dump')
x['funded_resid_net']=x.net_with_funding-x.btcbeta_cash

def bh(p):
 p=np.asarray(p);o=np.argsort(p);v=p[o]*len(p)/np.arange(1,len(p)+1);v=np.minimum.accumulate(v[::-1])[::-1];q=np.empty_like(v);q[o]=np.minimum(v,1);return q
def calc(g,col,seed):
 rng=np.random.default_rng(seed)
 def boot(key):
  a=g.groupby(key)[col].agg(['sum','count'])
  if key=='day':a=a.reindex(range(D0,D1+1),fill_value=0)
  su=a['sum'].to_numpy();ct=a['count'].to_numpy();ix=rng.integers(0,len(su),(B,len(su)))
  return np.quantile(su[ix].sum(1)/np.maximum(ct[ix].sum(1),1),[.025,.975])
 cd,cs=boot('day'),boot('symbol');ds=g.groupby('day')[col].sum().to_numpy();sg=rng.choice([-1.,1.],(P,len(ds)));pv=(1+np.sum(sg@ds>=ds.sum()))/(P+1)
 h=g.assign(hour=g.t.astype('int64')//60).groupby('hour')[col].sum();hc=g.assign(hour=g.t.astype('int64')//60).groupby('hour').size();
 sl=g.groupby('symbol')[col].sum();sc=g.groupby('symbol').size();d=g.groupby('day')[col].sum();dc=g.groupby('day').size()
 return cd,cs,pv,float(((g[col].sum()-h)/(len(g)-hc)).min()),float(((g[col].sum()-sl)/(len(g)-sc)).min()),float(((g[col].sum()-d)/(len(g)-dc)).min())
rows=[]
for n in (7,20):
 for h in (240,1440):
  for state in ('not_dump','dump'):
   g=x[(x.n==n)&(x.hold==h)&(x.side==-1)&(x.btc_class==state)].copy()
   if len(g)<40:continue
   row=dict(n=n,hold=h,state=state,events=len(g),symbols=g.symbol.nunique(),days=g.day.nunique(),
            mean_beta=g.beta240.mean(),mean_btc_ret=g.btc_ret.mean(),mean_net=g.net_with_funding.mean(),
            mean_funding=g.funding_pnl.mean(),beta_dollars=g.btcbeta_cash.mean(),
            mean_residual_net=g.funded_resid_net.mean(),beta_share_of_net=g.btcbeta_cash.mean()/g.net_with_funding.mean(),
            net_2xfee=g.net_with_funding_2xfee.mean(),net_slip5=g.net_with_funding_slip5.mean())
   for col,label in [('net_with_funding','net'),('btcbeta_cash','beta'),('funded_resid_net','residual')]:
    cd,cs,pv,lh,ls,ld=calc(g,col,SEED+n+h+sum(map(ord,state+col)))
    row.update({label+'_day_lo':cd[0],label+'_day_hi':cd[1],label+'_symbol_lo':cs[0],label+'_symbol_hi':cs[1],
                label+'_p':pv,label+'_loo_hour_min':lh,label+'_loo_symbol_min':ls,label+'_loo_day_min':ld})
   rows.append(row)
d=pd.DataFrame(rows);d['residual_q_BH_8']=bh(d.residual_p);d['net_q_BH_8']=bh(d.net_p)
d.to_csv(ROOT/'beta_inference.csv',index=False)
print(d[['n','hold','state','events','symbols','days','mean_beta','mean_btc_ret','mean_net','mean_funding','beta_dollars','mean_residual_net','beta_share_of_net','net_2xfee','net_slip5','residual_day_lo','residual_day_hi','residual_symbol_lo','residual_symbol_hi','residual_p','residual_q_BH_8','residual_loo_hour_min','residual_loo_symbol_min','residual_loo_day_min']].to_string(index=False))
