"""First daily failed breakdown, 60 UTC days. Discovery only. Run in this directory."""
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "data" / "history"

from reader import connect
from datetime import datetime,timezone
import numpy as np
import pandas as pd
D=86400000
M=60000
db=connect()
end=int(datetime(2026,12,30,tzinfo=timezone.utc).timestamp()*1000)
start=end-60*D
events=[]
counts=dict(missing_prior=0,gap=0,censored=0,no_break=0,no_reclaim=0)
symbols=db.execute("select symbol,launch_ms,delivery_ms from instruments where observed_ms=(select observed_ms from sync_batches where id=2)").fetchall()
for sym,launch,delivery in symbols:
    levels=dict(db.execute("select ts,low from candles_1d where symbol=? and ts>=? and ts<?",(sym,start-D,end-D)))
    rows=db.execute("select ts,open,low,close,turnover from candles_1m where symbol=? and ts>=? and ts<? order by ts",(sym,start-M*30,end+60*M)).fetchall()
    if not rows:continue
    ts,op,low,cl,vol=np.array([tuple(r) for r in rows],dtype=float).T
    for t in range(start,end,D):
        if t<launch or (delivery and t>=delivery):continue
        if t-D not in levels or t-D<launch:
            counts['missing_prior']+=1;continue
        level=levels[t-D]
        j=ts.searchsorted(t)
        if j+1440>len(ts) or ts[j]!=t or ts[j+1439]!=t+D-M:
            counts['gap']+=1;continue
        broken=np.flatnonzero(cl[j:j+1440]<level)
        if not len(broken):counts['no_break']+=1;continue
        b=j+broken[0]
        recover=np.flatnonzero(cl[b+1:b+16]>level)
        if not len(recover):counts['no_reclaim']+=1;continue
        i=b+2+recover[0]
        if i+60>len(ts) or ts[i+59]-ts[b]!=(i+59-b)*M:
            counts['censored']+=1;continue
        stop=low[b:i].min()-.001*level
        risk=(cl[i-1]-stop)/cl[i-1]
        size=min(500,5/risk)
        orders={'early':(i,op[i]),'delay1':(i+1,op[i+1])}
        for k in [5,15]:
            at=i+(-int(ts[i]//M)%k)
            if cl[at-1]>level and (at==i or low[i:at].min()>stop):
                orders['close'+str(k)]=(at,op[at])
        hits=np.flatnonzero(low[i+1:i+16]<level)
        if len(hits) and low[i]>stop:orders['retest']=(i+1+hits[0],level)
        for arm in ['early','delay1','close5','close15','retest']:
            at,entry=orders.get(arm,(i,0))
            filled=entry>stop
            net=stress=0.;sl=False
            if filled:
                sl=bool(low[at:i+60].min()<=stop)
                exit_px=stop if sl else cl[i+59]
                gross=size*(exit_px/entry-1)
                fees=.00055*size*(1+exit_px/entry)
                net=gross-fees;stress=gross-2*fees
            events.append(dict(symbol=sym,day=str(pd.Timestamp(t,unit='ms').date()),time=str(pd.Timestamp(ts[i],unit='ms')),arm=arm,filled=filled,entry=entry,stop=stop,sl=sl,net=net,stress=stress,notional=size,turnover=vol[i-1],level=level))
df=pd.DataFrame(events)
df.to_csv(DATA / 'reclaim_events.csv',index=False)
print(counts)
print(df[df.symbol.eq('MAGMAUSDT') & df.day.eq('2026-12-27')].to_string(index=False))
rng=np.random.default_rng(17)
out=[]
for name,d in [('other',df[df.symbol!='MAGMAUSDT']),('all',df)]:
    base=d[d.arm=='early'].net.to_numpy()
    for arm,f in d.groupby('arm'):
        row=dict(group=name,arm=arm,n=len(f),fills=f.filled.sum(),sl=f.sl.sum(),net=f.net.mean(),stress=f.stress.mean(),early_minus_arm=(base-f.net.values).mean(),missed_early_wins=((base>0)&~f.filled).sum(),avoided_early_losses=((base<0)&~f.filled).sum())
        for tag in ['day','symbol']:
            z=f.assign(delta=base-f.net.values,n=1).groupby(tag)[['net','delta','n']].sum().values
            n=len(z);samples=rng.multinomial(n,np.ones(n)/n,2000)@z
            for k,col in enumerate(['net','delta']):
                row[tag+col+'Lo'],row[tag+col+'Hi']=np.quantile(samples[:,k]/samples[:,2],[.025,.975])
        out.append(row)
pd.DataFrame(out).to_csv(DATA / 'reclaim_summary.csv',index=False)
print(pd.DataFrame(out).iloc[:5,:14].round(3).to_string(index=False))
