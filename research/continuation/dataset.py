"""Minute-close decision features and full execution paths, no changes to shared tables."""
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "data" / "continuation"

import sys
sys.path.insert(0,'../pressure')
import build as b
import numpy as np
import pandas as pd
b.A=b.minute('2026-10-02 04:00')
b.START=b.A-360
b.btc=b.load('BTCUSDT')
assert np.isfinite(b.btc).all()
db=b.db
orig=b.load
D=b.B-b.START
symbols=sorted(b.symbols,key=lambda row:row[0])
frames=[];paths=[]
breadth=np.zeros((D,3))
offset=np.arange(60)
for n,(sym,launch,delivery) in enumerate(symbols):
    data=orig(sym)
    o,h,l,c,v=data
    # Reuse the exact earlier watch definition without loading history twice.
    b.load=lambda name:data
    batch=list(b.panel(sym,launch,delivery))
    if n%50==0:print(n,sym,b.counts,flush=True)
    p=np.log(c)
    m=p[5:]-p[:-5]
    if sym!='MAGMAUSDT':
        valid=np.isfinite(m)&np.isfinite(b.roll(c,6,'min')[5:])
        breadth[5:,0]+=valid
        breadth[5:,1]+=(m>0)&valid
        breadth[5:,2]+=np.where(valid,m,0.)
    if not batch:continue
    w=pd.concat(batch,ignore_index=True)
    w=w[w.first_minute>=0].reset_index(drop=True)
    if w.empty:continue
    t=w.t.values
    a=t+w.first_minute.values
    s=w.side.values
    i=a-b.START
    j=i-1
    lev=w.level.values
    stop=w.stop.values
    rel=s*(c[j]-lev)/lev
    risk=s*(c[j]-stop)/c[j]
    assert np.allclose(w.first_entry,o[i]) and (risk>0).all()
    prev=b.roll(v,30,'mean')[j-1]
    move=s*(p[j]-p[j-1])
    x=w[['symbol','t','side','risk','distance','liquidity','trend','beta','level','stop','0_rv','0_rs','0_flow','0_rise','0_squeeze','0_move','location','accel','touch','expansion','first_net','first_size','first_entry']].copy()
    x['time']=a
    x['elapsed']=a-t
    x['width']=risk
    x['beyond']=rel
    x['cushion']=rel/risk
    x['impulse']=move
    x['acceleration']=move-s*(p[j-1]-p[j-4])/3
    x['relative5']=s*(p[j]-p[j-5]-w.beta.values*np.log(b.btc[3,j]/b.btc[3,j-5]))
    x['signed5']=s*(p[j]-p[j-5])
    x['btc15']=s*np.log(b.btc[3,j]/b.btc[3,j-15])
    x['burst']=np.log((v[j]+1)/(prev+1))
    x['impact']=move/(1+np.exp(x.burst))
    x['turn']=np.log1p(v[j])
    x['closepos']=np.where(s==1,c[j]-l[j],h[j]-c[j])/np.maximum(1e-10*c[j],h[j]-l[j])
    x['rv']=b.roll(np.diff(p,prepend=np.nan)**2,15,'sum')[j]**.5
    x['atr']=b.roll(np.maximum(h,np.roll(c,1))-np.minimum(l,np.roll(c,1)),15,'mean')[j]/c[j]
    x['size']=np.minimum(500,5/risk)
    assert np.allclose(x['size'],x.first_size)
    def history(table,field):
        rows=db.execute('SELECT ts,'+field+' FROM '+table+' WHERE symbol=? AND ts>=? AND ts<?'+(' AND interval_min=15' if table=='open_interest' else '')+' ORDER BY ts',(sym,b.START*60000,b.B*60000)).fetchall()
        out=np.full(D,np.nan)
        for ts,y in rows:
            out[ts//60000-b.START]=y
        return out
    oi=history('open_interest','contracts')
    # The last OI timestamp must be at least one completed 15m interval old.
    z=(a//15)*15-15-b.START
    x['oiMissing']=~((oi[z]>0)&(oi[z-60]>0))
    x['oi60']=np.where(x.oiMissing,0,np.log(np.maximum(oi[z],1e-9)/np.maximum(oi[z-60],1e-9)))
    x['oiSigned']=s*x.oi60
    fund=history('funding_rates','rate')
    known=pd.Series(fund).ffill(limit=12*60).values[j]
    x['fundMissing']=~np.isfinite(known)
    x['funding']=np.nan_to_num(known)*s
    # Settlement at time u priced from minute u-1 close. Signed cost per unit.
    x['first_close']=c[j]
    end=t+60-a
    idx=i[:,None]+offset
    idx=np.minimum(idx,(i+end-1)[:,None])
    feeidx=idx.copy()
    carry=np.where(offset==0,0,np.nan_to_num(fund[feeidx])*c[feeidx-1]*s[:,None])
    # Use original OHLC for both long and short, fund amount per base unit.
    paths.append(np.stack([o[idx],h[idx],l[idx],c[idx],carry,b.btc[3,idx]],axis=1))
    x['btc_open']=b.btc[0,i]
    x['btc_late_open']=b.btc[0,i+1]
    x['length']=end
    frames.append(x)
df=pd.concat(frames,ignore_index=True)
br=breadth[df.time.to_numpy()-b.START-1]
assert (br[:,0]>0).all()
df['breadth']=df.side*(br[:,1]/br[:,0]-.5)
df['relativeMarket']=df.signed5-df.side*br[:,2]/br[:,0]
df['peers']=br[:,0]
df['day']=df.time//1440
df['simultaneous']=df.groupby(['time','side']).symbol.transform('size')
df['rank']=df.groupby(['time','side']).relativeMarket.rank(pct=True)
df.to_pickle(DATA / 'decisions.pkl')
np.savez(DATA / 'prices.npz',bars=np.concatenate(paths))
pd.Series(b.counts).to_csv(DATA / 'coverage.csv')
print(df.shape,b.counts)
