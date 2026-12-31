"""Supplemental actual-funding replay from the local Batch-2 cache (read-only)."""
from pathlib import Path
import bisect,sqlite3
import numpy as np,pandas as pd
sys_path=Path(__file__).resolve().parents[1]/'history'
import sys;sys.path.insert(0,str(sys_path))
from reader import connect
ROOT=Path(__file__).resolve().parents[1] / "data" / "structural";MIN=60000

def main():
 e=pd.read_csv(ROOT/'events.csv.gz');o=pd.read_csv(ROOT/'outcomes.csv.gz')
 db=connect(); rates={}
 for r in db.execute('SELECT symbol,ts,rate FROM funding_rates WHERE ts>=? AND ts<=? ORDER BY symbol,ts',
                    (int(pd.Timestamp('2026-10-01',tz='UTC').timestamp()*1000),int(pd.Timestamp('2026-12-31',tz='UTC').timestamp()*1000))):
  rates.setdefault(r['symbol'],([],[]));rates[r['symbol']][0].append(r['ts']);rates[r['symbol']][1].append(r['rate'])
 db.close()
 rows=[]
 for r in e.itertuples():
  ts,rr=rates.get(r.symbol,([],[]));entry=(r.t+1)*MIN
  for h in (60,240,1440):
   exit_ms=(r.t+h+1)*MIN
   lo=bisect.bisect_right(ts,entry);hi=bisect.bisect_right(ts,exit_ms)
   rows.append(dict(symbol=r.symbol,side=r.side,t=r.t,n=r.n,hold=h,rate_sum=float(np.sum(rr[lo:hi])),settles=hi-lo))
 f=pd.DataFrame(rows)
 o=o.merge(f,on=['symbol','side','t','n','hold'],how='left',validate='many_to_one')
 o['funding_pnl']=-o.side*o['size']*o.rate_sum
 o['net_with_funding']=o.net+o.funding_pnl
 o['net_with_funding_2xfee']=o.net_2xfee+o.funding_pnl
 o['net_with_funding_slip5']=o.net_slip5+o.funding_pnl
 o.to_csv(ROOT/'outcomes_funding.csv.gz',index=False)
 p=o[(o.policy=='hold')&(o.side==-1)&(o.regime!='dump')&(o.n.isin([7,20]))&(o.hold.isin([240,1440]))]
 print('funding rows by hold/sizing:')
 print(o[(o.policy=='hold')].groupby(['hold','sizing']).agg(events=('funding_pnl','size'),settle_events=('settles',lambda x:(x>0).sum()),mean_settles=('settles','mean'),fund_pnl=('funding_pnl','mean')).to_string())
 print('candidate subset:')
 print(p.groupby(['n','hold','sizing']).agg(events=('net','size'),mean_size=('size','mean'),fee_net=('net','mean'),funding=('funding_pnl','mean'),funded_net=('net_with_funding','mean'),funded_2x=('net_with_funding_2xfee','mean'),funded_slip5=('net_with_funding_slip5','mean'),total_funding=('funding_pnl','sum')).to_string())
if __name__=='__main__': main()
