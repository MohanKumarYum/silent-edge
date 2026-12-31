"""Build a causal watch list and paired paper outcomes from the shared store."""
import sys,collections
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "data" / "pressure"

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'history'))
from reader import connect
import numpy as np
import pandas as pd

M=60000
minute=lambda d:int(pd.Timestamp(d,tz='UTC').timestamp()/60)
A=minute('2026-10-12'); B=minute('2026-12-30 22:00')
START=A-360
db=connect()
def load(sym):
    bars=db.execute('select ts,open,high,low,close,turnover from candles_1m where symbol=? and ts>=? and ts<? order by ts',(sym,START*M,B*M)).fetchall()
    x=np.full((B-START,5),np.nan)
    if bars:
        v=np.asarray([tuple(r) for r in bars],dtype=float)
        x[v[:,0].astype('int64')//M-START]=v[:,1:]
    return x.T

btc=load('BTCUSDT')
assert np.isfinite(btc).all()
symbols=db.execute("""select distinct c.symbol,i.launch_ms,i.delivery_ms from sync_coverage c
join sync_batches b on b.id=c.batch join instruments i on i.observed_ms=b.observed_ms and i.symbol=c.symbol
where c.batch=2 and c.dataset='candles_1m' and c.symbol!='BTCUSDT'""").fetchall()
counts=collections.Counter()
arms=['watch','first','late','five','fifteen','pull']
lags=[30,15,10,5,3,1,0]
def roll(x,n,kind):
    return getattr(pd.Series(x).rolling(n),kind)().to_numpy()
def panel(sym,launch,delivery):
    o,h,l,c,v=load(sym)
    # j is the index of the final CLOSED minute when a watch becomes observable.
    j=np.arange(A-START-1,B-START-1)
    j=j[((START+j+1)*M>=launch+360*M)&((START+j+1)*M<(delivery or B*M))]
    counts['eligible_symbol_minutes']+=len(j)
    valid=np.isfinite(roll(c,360,'min')[j])
    counts['missing_history_minutes']+=(~valid).sum()
    j=j[valid]
    # Freeze each level for the full UTC-aligned five-minute block.
    anchor=(j//5)*5-1
    rv=roll(np.diff(np.log(c),prepend=np.nan)**2,15,'sum')**.5
    avgvol=roll(v,30,'mean')
    logp=np.log(c)
    r=np.diff(logp,prepend=np.nan)
    bx=np.diff(np.log(btc[3]),prepend=np.nan)
    avg=lambda x:roll(x,60,'mean')
    beta=(avg(r*bx)-avg(r)*avg(bx))/np.maximum(avg(bx*bx)-avg(bx)**2,1e-12)
    for s in [1,-1]:
        hi,lo=(h,l) if s==1 else (-l,-h)
        price=s*c
        ref=roll(hi,300,'max')[anchor]
        near=(price[j]<=ref)&(price[j]>=ref-.005*abs(ref))&(price[j]>price[j-1])
        near&=(price[j-1]<=ref)
        for k in range(2,5):
            near&=((j%5<k)|(price[j-k]<=ref))
        # One watch per symbol/side per hour. No outcome-dependent rearming.
        chosen=[];next_idx=0
        for n in np.flatnonzero(near):
            if j[n]>=next_idx:
                chosen.append(n);next_idx=j[n]+60
        if not chosen:continue
        w=j[chosen];level=ref[chosen]
        counts['watches']+=len(w)
        ok=(w+60<len(c))
        counts['censored']+=(~ok).sum()
        valid=ok.copy()
        valid[ok]=np.isfinite(roll(c,60,'min')[w[ok]+60])
        counts['future_gap']+=(ok&~valid).sum()
        w=w[valid];level=level[valid]
        if not len(w):continue
        N=len(w);idx=np.arange(N)
        stop=roll(lo,5,'min')[w]-.001*c[w]
        f=dict(symbol=sym,t=w+1+START,side=s,level=s*level,stop=s*stop,price=c[w],
               distance=(level-price[w])/c[w],risk=(price[w]-stop)/c[w],beta=beta[w])
        low5=roll(lo,5,'min')
        high5=roll(hi,5,'max')
        range5=high5-low5
        vol3=roll(v,3,'mean')
        for k in lags:
            a=w-k
            # Each observation ends before its own cutoff. The outcome and watch level
            # are never inputs to these retrospective lead profiles.
            prefix=str(k)+'_'
            move=s*(logp[a]-logp[a-5])
            f[prefix+'move']=move
            f[prefix+'rs']=move-s*beta[a]*np.log(btc[3,a]/btc[3,a-5])
            f[prefix+'flow']=np.log((1+vol3[a])/(1+avgvol[a-3]))
            f[prefix+'rise']=(low5[a]-low5[a-5])/c[a]
            f[prefix+'squeeze']=np.log((range5[a]+1e-7*c[a])/(range5[a-5]+1e-7*c[a]))
            f[prefix+'rv']=rv[a]
        f['liquidity']=np.log1p(avgvol[w])
        f['location']=(price[w]-low5[w])/np.maximum(range5[w],1e-12)
        f['trend']=s*(logp[w]-logp[w-60])
        f['btc']=s*np.log(btc[3,w]/btc[3,w-15])
        f['accel']=s*(logp[w]-2*logp[w-3]+logp[w-6])
        f['touch']=np.sum(hi[w[:,None]-np.arange(30)]>=level[:,None]-.002*c[w,None],axis=1)
        f['impact']=f['0_move']/(1+np.exp(f['0_flow']))
        f['expansion']=rv[w]/(1e-7+rv[w-15])
        # Future offsets 0..59, entry at open, decision at preceding close.
        offset=np.arange(60);q=w[:,None]+1+offset
        def first(mask):return np.where(mask.any(1),mask.argmax(1),60)
        sl=first(lo[q]<=stop[:,None])
        crossed=price[q]>level[:,None]
        hit=first(hi[q]>=price[w,None]+.02*c[w,None])
        f['runner']=(hit<30)&(hit<sl)
        f['stop_time']=sl
        f['first_hit']=hit
        trigger=first(crossed)
        f['cross15']=((trigger<15)&(trigger<sl))
        orders={'watch':np.zeros(N,dtype=int)}
        for k,name in [(1,'first'),(5,'five'),(15,'fifteen')]:
            found=first(crossed&((q+1)%k==0))
            orders[name]=np.where(found<15,found+1,61)
        orders['late']=orders['first']+1
        orders['pull']=first((offset>orders['first'][:,None])&(offset<=orders['first'][:,None]+15)&(lo[q]<level[:,None]))
        for name,k in orders.items():
            at=w+1+np.minimum(k,59)
            entry=abs(level) if name=='pull' else o[at]
            filled=(k<=sl)&(k<60)&(entry*s>stop)
            # Size is set at the decision, including for a delayed execution.
            basis=abs(level) if name=='pull' else c[at-1-int(name=='late')]
            size=np.minimum(500,5/np.maximum(1e-8,(basis*s-stop)/basis))
            ex=np.where(sl<60,stop,price[w+60])
            gross=size*(ex/entry-s)
            fee=.00055*size*(1+s*ex/entry)
            factor=s*size*beta[w]*(btc[3,w+np.minimum(sl+1,60)]/btc[0,at]-1)
            for col,value in [('net',gross-fee),('stress',gross-2*fee),('factor',factor),('size',size),('entry',entry)]:
                f[name+'_'+col]=np.where(filled,value,0.)
            f[name+'_minute']=np.where(filled,k,-1)
        yield pd.DataFrame(f)
if __name__=='__main__':
    frames=[]
    for n,(sym,launch,delivery) in enumerate(symbols):
        frames.extend(panel(sym,launch,delivery))
        if n%50==0:print(n,counts,flush=True)
    df=pd.concat(frames,ignore_index=True).sort_values('t').reset_index(drop=True)
    assert df.filter(regex='_(net|factor|size)$').notna().all().all()
    df.to_pickle(DATA / 'panel.pkl')
    pd.Series(counts).to_csv(DATA / 'counts.csv')
    print(len(df),counts)
