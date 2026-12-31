"""Causal pre-entry BTC-beta decomposition for structural-stop candidate; 1m stop timing is coarse."""
from pathlib import Path
import sys,numpy as np,pandas as pd
sys.path.insert(0,str(Path(__file__).resolve().parent.parent/'history'))
from reader import connect
from build import make_array,BASE,END
R=Path(__file__).resolve().parents[1] / "data" / "structural";z=pd.read_csv(R/'stop_outcomes.csv.gz')
z=z[(z.n==20)&(z.side==-1)&(z.regime!='dump')&(z.hold==1440)].copy()
b=pd.read_csv(R/'beta_attribution.csv.gz');b=b[(b.hold==1440)][['symbol','side','t','n','beta240']]
z=z.merge(b,on=['symbol','side','t','n'],how='left',validate='many_to_one')
db=connect();btc=make_array(db,'BTCUSDT',BASE,END+1441);db.close()
rets=[]
for r in z.itertuples():
 en=int(r.t-BASE+1);idx=en+int(r.held_min)-1
 if r.stop_hit:
  bp=btc[idx,0]
 else:
  bp=btc[idx,3]
 bo=btc[en,0]
 rets.append(bp/bo-1 if np.isfinite(bp) and np.isfinite(bo) and bo>0 else np.nan)
z['btc_ret_exit']=rets;z['beta_cash']=z.side*z['size']*z.beta240*z.btc_ret_exit;z['funded_residual_net']=z.net-z.beta_cash
z.to_csv(R/'stop_beta.csv.gz',index=False)
print(z.groupby('sizing').agg(events=('net','size'),beta=('beta240','mean'),btc_ret=('btc_ret_exit','mean'),net=('net','mean'),beta_cash=('beta_cash','mean'),residual=('funded_residual_net','mean'),net2x=('net2xfee','mean'),slip5=('netslip5','mean')).to_string())
for sizing,g in z.groupby('sizing'):
 for col in ('net','funded_residual_net'):
  vals=[]
  for key in ('day','symbol'):
   a=g.groupby(key)[col].agg(['sum','count'])
   if key=='day':a=a.reindex(range(int(pd.Timestamp('2026-10-02',tz='UTC').timestamp()//86400),int(pd.Timestamp('2026-12-30',tz='UTC').timestamp()//86400)+1),fill_value=0)
   rng=np.random.default_rng(31122026+sum(map(ord,sizing+col+key)));ii=rng.integers(0,len(a),(4000,len(a)));v=a['sum'].to_numpy()[ii].sum(1)/np.maximum(a['count'].to_numpy()[ii].sum(1),1);vals.extend(np.quantile(v,[.025,.975]))
  print(sizing,col,'day_ci',vals[:2],'symbol_ci',vals[2:])
