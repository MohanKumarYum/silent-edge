"""Execution engine. Signed prices ensure identical long and short ordering."""
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "data" / "continuation"

import numpy as np
import pandas as pd
df=pd.read_pickle(DATA / 'decisions.pkl')
a=np.load(DATA / 'prices.npz')['bars']
n=len(df);rows=np.arange(n)
s=df.side.to_numpy()
o=a[:,0]*s[:,None]
h=np.where(s[:,None]==1,a[:,1],-a[:,2])
l=np.where(s[:,None]==1,a[:,2],-a[:,1])
c=a[:,3]*s[:,None]
carry=a[:,4].cumsum(axis=1)
btc=a[:,5]
assert np.isfinite(a).all()
last=df.length.values-1
lev=s*df.level.values
stop=s*df.stop.values
size=df['size'].values
assert np.allclose(o[:,0],s*df.first_entry.values)
def at(x,k):return x[rows,k]
def first(x):
    return np.where(x.any(axis=1),x.argmax(axis=1),60)
def pnl(exitpx,k,delay=0):
    # funding at a boundary is charged on a position held through that boundary.
    notional=size
    entry=o[:,delay]
    units=notional/abs(entry)
    gross=units*(exitpx-entry)
    fee=.00055*units*(abs(entry)+abs(exitpx))
    financing=units*(at(carry,k)-carry[:,delay])
    fac=s*notional*df.beta.values*(at(btc,k)/(df.btc_late_open.values if delay else df.btc_open.values)-1)
    return np.stack([gross-fee-financing,fee,financing,fac,k],axis=1)
def walk(sl,target=None,cap=None,delay=0,market=None):
    cut=last if cap is None else np.minimum(cap,last)
    loss=l<=sl[:,None] if sl.ndim==1 else l<=sl
    loss[:,:delay]=False
    li=first(loss)
    tp=np.full(n,60) if target is None else first(h>=target[:,None])
    k=np.minimum(cut,np.minimum(li,tp))
    sx=sl if sl.ndim==1 else at(sl,k)
    px=np.where(k==li,np.minimum(sx,at(o,k)),np.where(k==tp,0 if target is None else target,at(c,k)))
    if market is not None:
        hit=(market<=k)
        k=np.where(hit,market,k)
        px=np.where(hit,at(o,k),px)
    return pnl(px,k,delay)
entry=o[:,0]
risk=entry-stop
assert (risk>0).all()
sl=first(l<=stop[:,None])
touch=first(l<lev[:,None])
gain=first(h>=(entry+risk)[:,None])
df['clean']=(touch>=15).astype(float)
df['follow']=((gain<15)&(gain<touch)&(gain<sl)).astype(float)
df['retouch_min']=touch
df['wins2']=((first(h>=(entry+.02*abs(entry))[:,None])<np.minimum(30,sl))).astype(float)
hold=walk(stop)
# Reconcile the legacy convention independently, before opening-gap and funding adjustments.
oldpx=np.where(sl<=last,stop,at(c,last))
old=pnl(oldpx,np.minimum(sl,last))
assert np.allclose(old[:,0]+old[:,2],df.first_net,atol=1e-7)
r1=walk(stop,entry+risk)
fixed=walk(stop,entry+.02*abs(entry))
k=np.arange(60)
be=entry+np.minimum(.0012*abs(entry),risk*.9)
scratch=np.where(k[None,:]>gain[:,None],be[:,None],stop[:,None])
rest=walk(scratch)
half=(r1+rest)*.5
half[:,4]=rest[:,4]
# Ratchet from previous CLOSED bar only. Start after one full minute.
distance=np.maximum(2*df.atr.values*df.first_close.values,.001*df.first_close.values)
trail=np.maximum(stop[:,None],np.maximum.accumulate(c,axis=1)-distance[:,None])
trail=np.column_stack((stop,trail[:,:-1]))
atr=walk(trail)
failed=walk(stop,market=np.where(c[:,2]<=lev,3,60))
late=walk(stop,delay=1)
late[(sl==0)|(o[:,1]<=stop)]=0
out=dict(hold=hold,R1=r1,P2=fixed,half=half,atr=atr,fail3=failed,time15=walk(stop,cap=np.full(n,14)),
         asymmetric=np.where(s[:,None]==1,atr,fixed),late=late)
for key,m in out.items():
    assert np.isfinite(m).all()
    for i,label in enumerate(['net','fee','fund','btc','end']):
        df[key+'_'+label]=m[:,i]
df['liquid_fraction']=np.minimum(1,.01*np.expm1(df.liquidity)/size)
df.to_pickle(DATA / 'results.pkl')
print('Matched all',n,'baseline paths; gap stops',sum(abs(hold[:,0]-old[:,0])>1e-8))
