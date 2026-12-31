"""Exploratory HTF structural-stop replay; read-only Batch-2 cache."""
from pathlib import Path
import sys,bisect,collections
import numpy as np,pandas as pd
sys.path.insert(0,str(Path(__file__).resolve().parent.parent/'history'))
from reader import connect
from build import make_array,BASE,END,MIN,DAY
ROOT=Path(__file__).resolve().parents[1] / "data" / "structural"

def main():
 e=pd.read_csv(ROOT/'events.csv.gz'); db=connect();out=[];miss=collections.Counter()
 for si,sym in enumerate(e.symbol.unique(),1):
  q=e[e.symbol==sym]
  daily=db.execute('SELECT ts,high,low FROM candles_1d WHERE symbol=? AND ts>=? AND ts<? ORDER BY ts',
      (sym,(int(q.day.min())-14)*DAY*MIN,(int(q.day.max())+1)*DAY*MIN)).fetchall()
  d={int(r['ts']//(DAY*MIN)):(r['high'],r['low']) for r in daily}
  fr=db.execute('SELECT ts,rate FROM funding_rates WHERE symbol=? AND ts>=? AND ts<=? ORDER BY ts',
      (sym,(int(q.t.min())-10)*MIN,(END+1)*MIN)).fetchall()
  fts=[r['ts'] for r in fr];frate=[r['rate'] for r in fr]
  a=make_array(db,sym,BASE,END+1441)
  for r in q.itertuples():
   dates=range(int(r.day)-14,int(r.day))
   if any(x not in d for x in dates):miss['atr14_daily']+=1;continue
   rng=float(np.mean([d[x][0]-d[x][1] for x in dates]));stop=float(r.level-r.side*.25*rng)
   risk=r.side*(r.entry-stop)/r.entry
   if not np.isfinite(risk) or risk<=0:miss['pre_cross_through_buffer']+=1;continue
   en=int(r.t-BASE+1);p240=a[en:en+240]
   common_ok=(r.t+241<=END and len(p240)==240 and np.isfinite(p240[:,:5]).all())
   if not common_ok:miss['common240_censored' if r.t+241>END else 'common240_gap']+=1
   for h in (60,240,1440):
    if h<=240 and not common_ok:continue
    if r.t+h+1>END:miss[f'hold{h}_censored']+=1;continue
    p=a[en:en+h]
    if len(p)!=h or not np.isfinite(p[:,:5]).all():miss[f'hold{h}_gap']+=1;continue
    hitidx=np.flatnonzero(p[:,2]<=stop) if r.side==1 else np.flatnonzero(p[:,1]>=stop)
    if len(hitidx):
     k=int(hitidx[0]);exit_px=min(p[k,0],stop) if r.side==1 else max(p[k,0],stop)
     stop_hit=True;held=k+1;exit_ms=(int(r.t)+held+1)*MIN
    else:
     exit_px=float(p[-1,3]);stop_hit=False;held=h;exit_ms=(int(r.t)+h+1)*MIN
    ent_ms=(int(r.t)+1)*MIN;lo=bisect.bisect_right(fts,ent_ms);hi=bisect.bisect_right(fts,exit_ms);rs=float(np.sum(frate[lo:hi]))
    sizes={'fixed500':500.,'risk500':min(500.,5./risk),'capacity':float(r.capacity_size)}
    for sizing,size in sizes.items():
     gross=size*r.side*(exit_px/r.entry-1);fees=.00055*size*(1+exit_px/r.entry);fund=-r.side*size*rs;slip=.0005*size*(1+exit_px/r.entry)
     out.append(dict(symbol=sym,side=r.side,t=r.t,day=r.day,n=r.n,regime=r.regime,crowding=r.crowding,
       risk=risk,entry=r.entry,stop=stop,atr14range=rng,hold=h,sizing=sizing,size=size,stop_hit=stop_hit,
       held_min=held,exit=exit_px,gross=gross,fees=fees,funding=fund,net=gross-fees+fund,
       net2xfee=gross-2*fees+fund,netslip5=gross-fees+fund-slip))
  if si%100==0: print('symbols',si,'rows',len(out),flush=True)
 db.close();z=pd.DataFrame(out);z.to_csv(ROOT/'stop_outcomes.csv.gz',index=False)
 pd.DataFrame([{'key':k,'count':v} for k,v in miss.items()]).to_csv(ROOT/'stop_missing.csv',index=False)
 primary=z[(z.n==20)&(z.side==-1)&(z.regime!='dump')&(z.hold==1440)]
 print('miss',dict(miss),'all rows',len(z),'candidate rows',len(primary),flush=True)
 print(primary.groupby('sizing').agg(events=('net','size'),symbols=('symbol','nunique'),days=('day','nunique'),stop_rate=('stop_hit','mean'),median_stop_min=('held_min',lambda x:x[primary.loc[x.index,'stop_hit']].median()),mean_size=('size','mean'),gross=('gross','mean'),fees=('fees','mean'),funding=('funding','mean'),net=('net','mean'),net2x=('net2xfee','mean'),netslip=('netslip5','mean'),median_net=('net','median')).to_string(),flush=True)
 print('by month, fixed500');
 primary[primary.sizing=='fixed500'].assign(month=pd.to_datetime(primary[primary.sizing=='fixed500'].day*86400,unit='s',utc=True).dt.strftime('%Y-%m')).groupby('month').agg(n=('net','size'),stops=('stop_hit','mean'),net=('net','mean'),med=('net','median')).to_csv(ROOT/'stop_month.csv')
 print(pd.read_csv(ROOT/'stop_month.csv').to_string(index=False),flush=True)
if __name__=='__main__':main()
