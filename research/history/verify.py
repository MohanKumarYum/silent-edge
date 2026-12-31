"""Check the frozen manifest, identify exact missing ranges, and verify shared data."""
from reader import connect
import csv
from pathlib import Path
from contextlib import closing
from collections import Counter
import datetime as dt

def iso(ms):
    return dt.datetime.fromtimestamp(ms / 1000,dt.timezone.utc).isoformat()

def verify(db,batch,check=True):
    rows=db.execute("""SELECT dataset,symbol,min(start_ms),max(end_ms),sum(stored),sum(expected),
                       sum(state='pending'),sum(state='error'),sum(end_ms-start_ms)
                       FROM sync_coverage WHERE batch=? GROUP BY dataset,symbol""",(batch,)).fetchall()
    totals=Counter()
    missing=[]
    for table,sym,start,end,stored,expected,pending,errors,span in rows:
        assert end-start==span
        if pending:
            totals['pending']+=pending
            continue
        totals['failed']+=errors
        filt=' AND interval_min=15' if table=='open_interest' else ''
        sql=' FROM '+table+' WHERE symbol=? AND ts>=? AND ts<?'+filt
        args=(sym,start,end)
        n=db.execute('SELECT count(*)'+sql,args).fetchone()[0]
        totals[table]+=n
        if n!=stored:
            totals['changed_since_sync']+=1
        if expected is None:
            for chunk in db.execute("SELECT start_ms,end_ms FROM sync_coverage WHERE batch=? AND symbol=? AND dataset=? AND stored=0",(batch,sym,table)):
                missing.append([table,sym,iso(chunk[0]),iso(chunk[1]),'empty response'])
            continue
        if n==expected:continue
        step={'candles_1m':60000,'candles_1d':86400000,'open_interest':900000}[table]
        cursor=start
        for (t,) in db.execute('SELECT ts'+sql+' ORDER BY ts',args):
            assert t>=cursor and (t-start)%step==0
            if t>cursor:missing.append([table,sym,iso(cursor),iso(t),(t-cursor)//step])
            cursor=t+step
        if cursor<end:missing.append([table,sym,iso(cursor),iso(end),(end-cursor)//step])
    print('Batch',batch,dict(totals))
    if totals['pending']:return
    path=Path(__file__).resolve().parents[1] / "data" / "history" / (f'gaps_{batch}.csv')
    with path.open('w',newline='') as f:
        w=csv.writer(f, lineterminator='\n')
        w.writerow(['dataset','symbol','start_utc','end_exclusive_utc','missing'])
        w.writerows(missing)
    print('Gap ranges',len(missing),Counter(r[0] for r in missing))
    if check:print('SQLite quick_check:',db.execute('PRAGMA quick_check').fetchall()[0][0])
    print('Alert rows:',db.execute('SELECT count(*) FROM alert_metrics').fetchone()[0])

if __name__=='__main__':
    with closing(connect()) as db:
        verify(db,db.execute("SELECT max(id) FROM sync_batches WHERE scope!='pilot'").fetchone()[0])
