"""Exploratory causal rolling BTC beta attribution for fixed-$500 HTF holds."""
import sys
from pathlib import Path
import numpy as np
import pandas as pd
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'history'))
from reader import connect
MIN=60000; DAY=1440
START=int(pd.Timestamp('2026-10-02T00:00:00Z').timestamp()//60)
END=int(pd.Timestamp('2026-12-30T22:00:00Z').timestamp()//60)
BASE=START-300

def load(db,sym):
    rows=db.execute('SELECT ts,open,close FROM candles_1m WHERE symbol=? AND ts>=? AND ts<? ORDER BY ts',
        (sym,BASE*MIN,(END+1441)*MIN)).fetchall()
    a=np.full((END+1441-BASE,3),np.nan)
    if rows:
        x=np.asarray([tuple(r) for r in rows],float); ii=(x[:,0]//MIN).astype('int64')-BASE
        a[ii,0]=x[:,1];a[ii,1]=x[:,2];a[ii,2]=x[:,0]
    return a

def main():
    root=Path(__file__).resolve().parents[1] / "data" / "structural"; e=pd.read_csv(root/'events.csv.gz')
    o=pd.read_csv(root/'outcomes.csv.gz')
    o=o[(o.policy=='hold')&(o.sizing=='fixed500')].copy()
    db=connect(); btc=load(db,'BTCUSDT'); rows=[]
    for k,sym in enumerate(e.symbol.unique(),1):
        z=e[e.symbol==sym]
        a=load(db,sym)
        for r in z.itertuples():
            j=int(r.t-BASE); en=j+1
            ac=a[j-240:j+1,1];bc=btc[j-240:j+1,1]
            beta=np.nan
            if len(ac)==241 and len(bc)==241 and np.isfinite(ac).all() and np.isfinite(bc).all() and np.all(ac>0) and np.all(bc>0):
                ar=np.diff(np.log(ac));br=np.diff(np.log(bc));den=np.square(br-br.mean()).sum()
                if den>1e-12: beta=float(((ar-ar.mean())*(br-br.mean())).sum()/den)
            for h in (60,240,1440):
                ix=en+h-1
                if ix>=len(a) or ix>=len(btc): continue
                bo,bcx=a[ix,0],btc[ix,1]
                bopen=btc[en,0]
                if not np.isfinite([bo,bcx,bopen]).all() or bopen<=0: continue
                bret=bcx/bopen-1
                rows.append(dict(symbol=sym,side=r.side,t=r.t,n=r.n,hold=h,beta240=beta,
                                 btc_ret=bret,btcbeta_cash=r.side*500*beta*bret if np.isfinite(beta) else np.nan))
        if k%100==0: print('symbols',k,flush=True)
    db.close()
    b=pd.DataFrame(rows)
    x=o.merge(b,on=['symbol','side','t','n','hold'],how='left',validate='one_to_one')
    x['residual_gross']=x.gross-x.btcbeta_cash
    x['residual_net']=x.net-x.btcbeta_cash
    x.to_csv(root/'beta_attribution.csv.gz',index=False)
    # Candidate comparison: short level breaks in BTC non-dump (causal ret60 >= -0.3%).
    x['btc_class']=np.where(x.regime=='dump','dump','not_dump')
    print('beta coverage',x.beta240.notna().mean(), 'rows',len(x))
    cols=['events','symbols','beta240','btc_ret','gross','fees','net','btcbeta_cash','residual_gross','residual_net']
    for n in (3,7,20):
      for h in (60,240,1440):
       z=x[(x.n==n)&(x.hold==h)&(x.side==-1)]
       print('\nGLOBAL',n,h,z[cols].agg({'events':'count','symbols':'nunique','beta240':'mean','btc_ret':'mean','gross':'mean','fees':'mean','net':'mean','btcbeta_cash':'mean','residual_gross':'mean','residual_net':'mean'}).to_dict())
       if n in (7,20) and h in (240,1440):
        print(z.groupby('btc_class')[cols].agg({'events':'count','symbols':'nunique','beta240':'mean','btc_ret':'mean','gross':'mean','fees':'mean','net':'mean','btcbeta_cash':'mean','residual_gross':'mean','residual_net':'mean'}).to_string())
if __name__=='__main__':main()
