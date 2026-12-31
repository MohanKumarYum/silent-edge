"""Offline watchlist replay, no order integration. No selection from later minutes."""
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "data" / "pressure"

import pandas as pd
import numpy as np
import json
d=pd.read_csv(DATA / 'test_events.csv.gz')
d['day']=d.t//1440
d['slot']=d.t//15
out=[]
for name,f in [('pressure',d[d.pressure]),('vol',d[d.vol])]:
    # First eligible minute in each 15m block. Highest simultaneous pressure wins.
    order=['t','score','symbol'] if name=='pressure' else ['t','vol_score','symbol']
    g=f.sort_values(order,ascending=[True,False,True]).drop_duplicates('slot')
    h=g[g.first_minute>=0]
    for label,z in [('raw',f),('throttled',g)]:
        out.append(dict(screen=name,mode=label,n=len(z),symbols=z.symbol.nunique(),runner=z.runner.mean(),cross=z.first_minute.ge(0).mean(),
              first=z.first_net.mean(),five=z.five_net.mean(),staged=z.staged_net.mean(),pull=z.pull_net.mean()))
    if name=='pressure':
        # Remove subsequent labels from the actual watch list.
        z=g[['symbol','t','side','level','price','stop','score']].copy()
        z['utc']=pd.to_datetime(z.pop('t'),unit='m')
        z.to_csv(DATA / 'paper_watchlist.csv',index=False)
pd.DataFrame(out).to_csv(DATA / 'routing.csv',index=False)
print(pd.DataFrame(out).to_string(index=False))
m=pd.read_csv(DATA / 'magma_watches.csv')
for file,name in [('runner','pressure'),('first_net','edge')]:
    model=json.load(open(DATA / (file+'_model.json')))
    def evaluate(tree,row):
        if isinstance(tree,float):return tree
        k,v,a,b=tree
        return evaluate(a if row[k]<=v else b,row)
    values=m.apply(lambda row:model['base']+sum(evaluate(tree,row) for tree in model['trees']),axis=1)
    assert np.allclose(values,m[name+'_score'],atol=1e-6)
