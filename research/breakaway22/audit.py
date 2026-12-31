"""Run here with Python 3.13, numpy and pandas. All timestamps UTC."""
from snapshot import snapshot
import sqlite3
import numpy as np
import pandas as pd
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "data" / "breakaway22"

db=sqlite3.connect('file:../../bt_trace/breakaway/audit_store.db?mode=ro',uri=True)
db.execute('begin')
read=lambda table: pd.read_sql('select * from '+table,db)
a=read('alert_metrics').sort_values('t_ms').reset_index(drop=True)
assert len(a)==5013 and not a.gap_count.sum()
def bars(table):
    b=snapshot(db,table).sort_values('ts')
    b.ts//=60000
    return {k:g[['ts','open','high','low','close']].values for k,g in b.groupby('symbol')}
M,D=bars('candles_1m'),bars('candles_1d')
db.close()
B=M['BTCUSDT']
assert all((np.diff(b[:,0])==1).all() for b in M.values())
H=[5,15,30,60,120,240]
def save(df,name):
    df.to_csv(DATA / (name+'.csv'),float_format='%.7g',index=False)
def slope(x,y):
    if len(x)<10 or np.std(x)<1e-7:return np.nan
    return np.dot(x-x.mean(),y-y.mean())/np.sum((x-x.mean())**2)
def ret(p):return 100*np.diff(np.log(p))
def state(x):
    r=100*(x[-1]/x[0]-1)
    v=np.linalg.norm(ret(x))
    return r,v,('up' if r>=.3 else 'dip' if r<=-.3 else 'quiet' if v<.40 else 'whip')
timeline=pd.DataFrame([state(B[i-61:i,4]) for i in range(65,len(B))],columns=['btc','rv','state'])
timeline['t']=pd.to_datetime(B[65:,0],unit='m')
save(timeline,'timeline')
rows=[]
for z in a.itertuples():
    t=z.t_ms//60000
    s=1 if z.side=='UP' else -1
    b=M[z.symbol]
    i=int(t-b[0,0]);j=int(t-B[0,0])
    n=z.obs_mins
    p=b[:i];q=b[i:i+n];e=z.entry_open;c=p[-1,4]
    assert len(q)==n and q[0,1]==e and i>=61 and j+n<=len(B)
    r=100*abs(e-z.stop)/e
    x=ret(B[j-61:j,4]);y=ret(p[-61:,4])
    btc,v,g=state(B[j-61:j,4])
    m=dict(btc=btc,rv=v,state=g,b15=100*(B[j-1,4]/B[j-16,4]-1),
           risk=100*abs(c-z.stop)/c,beta=slope(x,y),rho=np.corrcoef(x,y)[0,1],
           run=s*100*(c/p[-61,4]-1),days=0)
    m.update(extension=m['run']/m['risk'],body=abs(z.candle_pct)/m['risk'])
    if min(i,j)>=241:
        X=ret(B[j-241:j:5,4]);Y=ret(p[-241::5,4])
        m["longBeta"]=slope(X,Y)
        for sign,key in [(1,"U"),(-1,"D")]:
            mask=sign*X>0
            m["long"+key]=slope(X[mask],Y[mask])
    m["preBars"]=i
    m["closeError"]=abs(c-z.ref_close)
    m["dailyAge"]=(t//1440-D[z.symbol][D[z.symbol][:,0]+1440<=t][-1,0]//1440)
    for label,X,Y in [('pre',x,y),('post',ret(B[j-1:j+60,4]),ret(b[i-1:i+60,4]))]:
        if label=='post' and n<60:continue
        for sign,key in [(1,'U'),(-1,'D')]:
            mask=sign*X>0
            m[label+key]=slope(X[mask],Y[mask])
        m[label+'Spread']=m[label+'U']-m[label+'D']
        coef=np.linalg.lstsq(np.c_[np.ones(60),X,abs(X),X**2],Y,rcond=None)[0]
        m[label+'Abs'],m[label+'Quad']=coef[2:]
    for l in range(-10,11):
        m['lag'+str(l)]=np.corrcoef(x[max(0,-l):60-max(l,0)],y[max(l,0):60-max(-l,0)])[0,1]
    d=D[z.symbol];d=d[d[:,0]+1440<=t]
    m['days']=len(d)
    for k in [20,60]:
        if len(d)<k or np.any(np.diff(d[-k:,0])!=1440):continue
        hi=d[-k:,2].max();lo=d[-k:,3].min()
        m['pos'+str(k)]=(c-lo)/(hi-lo)
        h=d[-k:,2 if s==1 else 3]*s
        dist=100*(h[1:-1][(h[1:-1]>h[:-2])&(h[1:-1]>=h[2:])]-s*c)/c
        m['air'+str(k)]=min(dist[dist>0],default=999)
    if len(d)>=15:
        atr=np.maximum(d[-14:,2],d[-15:-1,4])-np.minimum(d[-14:,3],d[-15:-1,4])
        m['compression']=(max(p[-60:,2])-min(p[-60:,3]))/atr.mean()
    m['st']=s*100*(c/z.daily_st_val-1) if pd.notna(z.daily_st_val) and z.daily_st_val else np.nan
    fav=s*(q[:,2 if s==1 else 3]/e-1)*100
    adv=-s*(q[:,3 if s==1 else 2]/e-1)*100
    close=s*(q[:,4]/e-1)*100
    def first(mask):
        return np.argmax(mask)+1 if mask.any() else n+1
    sl=first(adv>=r-1e-10)
    assert sl==(int(z.sl_min) if z.sl_hit else n+1)
    m['SL']=sl
    exits={'hold':(sl,-r)}
    for name,target in zip(['R','R15','R2','P1','P2','P3'],[r,r*1.5,r*2,1,2,3]):
        px=e+s*abs(e-z.stop)*float(dict(R=1,R15=1.5,R2=2)[name]) if name.startswith("R") else e*(1+s*target/100)
        hit=first(s*q[:,2 if s==1 else 3]>=s*px)
        m['hit'+name]=hit
        exits[name]=(hit,target) if hit<sl else (sl,-r)
    for k in [5,15]:
        start=(-t)%k
        end=start+max(0,(n-start)//k)*k
        blocks=adv[start:end].reshape(-1,k)
        at=start+k*(1+first(close[start+2*k-1:end:k]<-blocks.max(axis=1)[:-1]))
        exits['T'+str(k)]=(at,close[at-1]) if at<sl else (sl,-r)
    be=first((np.arange(n)>=m['hitR'])&(s*q[:,3 if s==1 else 2]<=s*e*(1+s*.0012)))
    exits['BE']=(be,.12) if be<=min(n,exits['T15'][0]) and m['hitR']<sl else exits['T15']
    def factor(k):return s*500*m['beta']*(B[j+k-1,4]/B[j,1]-1)
    for h in H:
        if n<h:continue
        m['F'+str(h)]=max(0,max(fav[:h]))/r
        m['A'+str(h)]=max(0,max(adv[:h]))/r
        m['raw'+str(h)]=5*close[h-1]
        m['market'+str(h)]=factor(h)
        m['move'+str(h)]=s*100*(B[j+h-1,4]/B[j,1]-1)
    for h in H+[0]:
        if h>n:continue
        cap=h or n
        for key,(at,val) in exits.items():
            if key!='hold' and h not in [0,60,120,240]:continue
            k=min(at,cap)
            gross=5*(val if at<=cap else close[cap-1])
            name=key+str(h)
            fee=.00055*(1000+s*gross)
            m[name]=gross-fee
            m['stress'+name]=gross-2*fee
            m['fac'+name]=factor(k)
            if h in (0,120):m["longFac"+name]=s*500*m.get("longBeta",np.nan)*(B[j+k-1,4]/B[j,1]-1)
            m['open'+name]=int(at>cap)
    rows.append(m)
a=pd.concat([a,pd.DataFrame(rows)],axis=1)
a.to_pickle(DATA / 'events.pkl')
