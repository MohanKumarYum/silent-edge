"""Distinguish a wick before a winning target from one after the position closed."""
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "data" / "continuation"

import pandas as pd
import numpy as np
g=pd.read_csv(DATA / 'liquid_tickets.csv.gz')
d=pd.read_pickle(DATA / 'results.pkl')
hits=np.load(DATA / 'prices.npz')['bars']
best=np.where(d.side.to_numpy()[:,None]>0,hits[:,1],-hits[:,2])
touch=best>=(d.first_entry*(d.side+.02)).to_numpy()[:,None]
# Signed target for shorts is -entry + .02*entry.
d['hit2']=np.where(touch.any(1),touch.argmax(1),60)
out=[]
for name,f in g.groupby('model'):
    z=f.merge(d[['symbol','time','side','hit2']],on=['symbol','time','side'],validate='one_to_one')
    winners=z[z.wins2==1]
    out.append(dict(model=name,n=len(z),hit2_in30=len(winners),strict_retest_15=(winners.clean==0).sum(),
       retest_before_target=((winners.retouch_min<15)&(winners.retouch_min<winners.hit2)).sum(),
       same_minute=((winners.retouch_min<15)&(winners.retouch_min==winners.hit2)).sum(),
       first_minute=(winners.retouch_min==0).sum(),p2_avg_win=z.loc[z.P2_net>0,'P2_net'].mean(),p2_avg_loss=z.loc[z.P2_net<=0,'P2_net'].mean()))
pd.DataFrame(out).to_csv(DATA / 'retest_audit.csv',index=False)
