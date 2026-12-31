"""Independent scalar verification of paired executions against stored raw minutes."""
import pandas as pd
import sys
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "data" / "pressure"

sys.path.insert(0,str(Path('../history').resolve()))
from reader import connect
db=connect()
d=pd.read_pickle(DATA / 'panel.pkl')
# Random sampling is for accounting tests only, never validation.
sample=pd.concat([d.sample(n=500,random_state=9),d[(d.t==29977426)&(d.symbol=='MAGMAUSDT')]])
n=0
for x in sample.itertuples():
    t=x.t;up=x.side==1
    bars=db.execute("select open,high,low,close from candles_1m where symbol=? and ts>=? and ts<? order by ts",(x.symbol,int((t-305)*60000),int((t+60)*60000))).fetchall()
    assert len(bars)==365
    b=bars[305:];pre=bars[:305];boundary=305-((t-1)%5+1)
    level=(max(r[1] for r in pre[boundary-300:boundary]) if up else min(r[2] for r in pre[boundary-300:boundary]))
    assert level==x.level
    stop=min(r[2] for r in pre[-5:])-.001*x.price if up else max(r[1] for r in pre[-5:])+.001*x.price
    assert abs(stop-x.stop)<1e-8
    for arm,k in [('watch',0),('first',1),('late',1),('five',5),('fifteen',15),('pull',1)]:
        pending=None;entry=None;result=0;offset=-1
        if k==0:pending=0
        for i,(o,h,l,c) in enumerate(b):
            if entry is None and pending is not None:
                if arm=='pull':
                    if pending<i<=pending+15 and (l<level if up else h>level):entry=level
                elif i==pending:
                    if (o<=stop if up else o>=stop):break
                    entry=o
                if entry is not None:
                    offset=i
                    basis=level if arm=='pull' else x.price if arm=='watch' else b[i-1-(arm=='late')][3]
                    usd=min(500,5*basis/abs(basis-stop))
            sl=l<=stop if up else h>=stop
            if sl or i==59:
                if entry is not None:
                    exit_px=stop if sl else c
                    qty=usd/entry
                    result=x.side*qty*(exit_px-entry)-.00055*qty*(entry+exit_px)
                break
            if pending is None and i<15 and (t+i+1)%k==0 and (c>level if up else c<level):
                pending=i+1+(arm=='late')
        assert offset==getattr(x,arm+'_minute') and abs(result-getattr(x,arm+'_net'))<1e-6,(x.symbol,t,arm,result,offset)
        n+=1
print('Verified',n,'entry paths')
