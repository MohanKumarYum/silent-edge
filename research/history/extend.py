"""Prepare the historical extension while the initial backfill runs. No overlapping jobs."""
from sync import DAY, M, SPEC, connect, instruments, uncovered
import json,time

def prepare(db):
    prev=db.execute("select id,cutoff from sync_batches where scope='all' order by id limit 1").fetchone()
    if not prev:raise ValueError('No base batch')
    base,cutoff=prev
    existing=db.execute("select id from sync_batches where scope='two-year' and cutoff=?",(cutoff,)).fetchone()
    if existing:return existing[0]
    items=list(instruments('Trading'))+list(instruments('Closed'))
    observed=items[0][0]
    eligible=[r for _,r in items if r['status']=='Trading' or (r['status']=='Closed'
              and cutoff-790*DAY<int(r['deliveryTime'] or 0)<=cutoff)]
    if len({r['symbol'] for r in eligible})!=len(eligible):raise ValueError('reused contract, resolve before loading')
    if len(eligible)<499:raise ValueError('incomplete instrument response')
    ranges={}
    for sym,table,lo,hi in db.execute('select symbol,dataset,start_ms,end_ms from sync_coverage where batch=? order by start_ms',(base,)):
        ranges.setdefault((sym,table),[]).append((lo,hi))
    with db:
        batch=db.execute("insert into sync_batches(cutoff,observed_ms,scope,created) values(?,?,'two-year',?)",
                         (cutoff,observed,int(time.time()))).lastrowid
        for r in eligible:
            sym=r['symbol']; launch=int(r['launchTime']);delivery=int(r['deliveryTime'] or 0)
            db.execute('insert into instruments values(?,?,?,?,?,?)',(sym,observed,launch,delivery,r['status'],json.dumps(r)))
            for table,(step,limit) in SPEC.items():
                end=min(cutoff,delivery or cutoff)//step*step
                start=max(cutoff//step*step-(790 if table=='candles_1d' else 731)*DAY,launch//step*step)
                for lo,hi in uncovered(start,end,ranges.get((sym,table),[])):
                    while hi>lo:
                        left=max(lo,hi-step*limit)
                        n=None if table=='funding_rates' else (hi-left)//step
                        db.execute("insert into sync_coverage values(?,?,?,?,?,?,0,'pending',0,NULL,NULL)",
                                   (batch,table,sym,left,hi,n))
                        hi=left
    return batch

if __name__=='__main__':
    db=connect()
    print('extension',prepare(db))
    print(db.execute("select dataset,count(distinct symbol),count(*),sum(expected),datetime(min(start_ms)/1000,'unixepoch') from sync_coverage where batch>1 group by 1").fetchall())
    db.close()
