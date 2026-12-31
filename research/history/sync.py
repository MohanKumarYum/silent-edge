"""Public-only Bybit backfill. Single writer, fixed UTC manifest, bounded network queue."""
import argparse, concurrent.futures as futures, fcntl, json, math, sqlite3, subprocess
import threading, time, urllib.parse
from pathlib import Path

HERE = Path(__file__).resolve().parent
DB = HERE.parents[1]/'bt_trace/breakaway/audit_store.db'
M = 60000
DAY = 1440*M
# step, max timestamps per request
SPEC = {'candles_1m':(M,1000),'candles_1d':(DAY,180),
        'open_interest':(15*M,200),'funding_rates':(60*M,192)}
lock = threading.Lock()
next_call = 0.

def connect():
    db = sqlite3.connect(DB.as_uri()+'?mode=rw',uri=True,timeout=60)
    db.execute('pragma journal_mode=WAL')
    db.executescript((HERE/'schema.sql').read_text())
    return db

def api(endpoint, **params):
    global next_call
    url = 'https://api.bybit.com/v5/market/'+endpoint+'?'+urllib.parse.urlencode(dict(category='linear',**params))
    for attempt in range(5):
        with lock:
            time.sleep(max(0,next_call-time.monotonic()))
            next_call=time.monotonic()+.065
        try:
            raw=subprocess.check_output(['/usr/bin/curl','-q','-fsS','--max-time','25',url],stderr=subprocess.PIPE)
            data=json.loads(raw)
            if data['retCode']==0:
                result=data['result']
                if result.get('symbol',params.get('symbol'))!=params.get('symbol'):
                    raise ValueError('wrong symbol')
                return data
            if data['retCode'] not in (10006,10000,10016):
                raise ValueError(str(data['retMsg']))
            raise RuntimeError(data['retMsg'])
        except (subprocess.CalledProcessError,RuntimeError,json.JSONDecodeError) as exc:
            if attempt==4:raise RuntimeError(getattr(exc,'stderr',str(exc))) from exc
            time.sleep(2**attempt)

def instruments(status):
    cursor=''
    while True:
        data=api('instruments-info',status=status,limit=1000,**({'cursor':cursor} if cursor else {}))
        for r in data['result']['list']:
            if (r.get('quoteCoin')==r.get('settleCoin')=='USDT' and r.get('contractType')=='LinearPerpetual'
                    and (r.get('symbolType') or '') in ('','innovation')):
                yield data['time'],r
        cursor=data['result'].get('nextPageCursor')
        if not cursor:break

def uncovered(start,end,ranges):
    """Subtract sorted previously committed [lo,hi) intervals without bridging gaps."""
    pos=start
    for lo,hi in ranges:
        if lo>=end:break
        if hi<=pos:continue
        if lo>pos:yield pos,lo
        pos=max(pos,hi)
    if pos<end:yield pos,end

def plan(db,smoke,days=731,daily_days=790):
    items=list(instruments('Trading'))
    observed=items[0][0]
    cutoff=observed//(60*M)*(60*M)
    if not smoke:
        try:items+=list(instruments('Closed'))
        except ValueError as exc:print('Closed instruments unavailable',exc)
    universe={r['symbol']:r for _,r in items if r['status']=='Trading' or (r['status']=='Closed' and
              cutoff-max(days,daily_days)*DAY<int(r.get('deliveryTime') or 0)<=cutoff)}
    if smoke:universe={s:universe[s] for s in ['BTCUSDT','ETHUSDT']}
    if not {'BTCUSDT','ETHUSDT'}<=universe.keys():raise ValueError('invalid universe')
    with db:
        batch=db.execute('insert into sync_batches(cutoff,observed_ms,scope,created) values(?,?,?,?)',
                         (cutoff,observed,'pilot' if smoke else 'all',int(time.time()))).lastrowid
        for sym,r in universe.items():
            launch=int(r['launchTime']);delivery=int(r.get('deliveryTime') or 0)
            db.execute('insert or ignore into instruments values(?,?,?,?,?,?)',
                       (sym,observed,launch,delivery,r['status'],json.dumps(r)))
            for table,(step,limit) in SPEC.items():
                end=min(cutoff,delivery or cutoff)//step*step
                start=max(cutoff//step*step-(daily_days if table=='candles_1d' else days)*DAY,launch//step*step)
                existing=[] if smoke else db.execute("""
                  SELECT start_ms,end_ms FROM sync_coverage
                  WHERE symbol=? AND dataset=? AND state='ok' AND end_ms>? AND start_ms<?
                  ORDER BY start_ms""",(sym,table,start,end))
                for left,right in uncovered(start,end,existing):
                    while right>left:
                        low=max(left,right-limit*step)
                        count=None if table=='funding_rates' else (right-low)//step
                        db.execute("insert into sync_coverage values(?,?,?,?,?,?,0,'pending',0,NULL,NULL)",
                                   (batch,table,sym,low,right,count))
                        right=low
                        if smoke:break
    print('Batch',batch,'symbols',len(universe),'closed',sum(r['status']=='Closed' for r in universe.values()),'cutoff',cutoff)
    return batch

def fetch(job):
    table,sym,lo,hi,expected=job
    step,limit=SPEC[table]
    if table.startswith('candles'):
        result=api('kline',symbol=sym,start=lo,end=hi-1,interval='1' if step==M else 'D',limit=1000)
    else:
        params=dict(symbol=sym,startTime=lo,endTime=hi-1,limit=200)
        result=api('open-interest',intervalTime='15min',**params) if table=='open_interest' else api('funding/history',**params)
    rows=[]
    for r in result['result']['list']:
        if table.startswith('candles'):
            ts=int(r[0]);o,h,l,c,v,t=map(float,r[1:7])
            if not (0<l<=min(o,c)<=max(o,c)<=h and v>=0 and t>=0):raise ValueError('invalid candle')
            values=(o,h,l,c,v,t)
        elif table=='open_interest':
            ts=int(r['timestamp']);values=(15,float(r['openInterest']))
            if values[1]<0:raise ValueError('negative OI')
        else:
            ts=int(r['fundingRateTimestamp']);values=(float(r['fundingRate']),)
        if not all(map(math.isfinite,values)):raise ValueError('non-finite')
        if lo<=ts<hi:
            if expected is not None and ts%step:raise ValueError('off-grid time')
            rows.append((sym,ts,*values))
    return rows

def count(db,job):
    table,sym,lo,hi,_=job
    extra=' and interval_min=15' if table=='open_interest' else ''
    return db.execute(f'select count(*) from {table} where symbol=? and ts>=? and ts<?'+extra,(sym,lo,hi)).fetchone()[0]

def record(db,batch,job,rows,error=None):
    table,sym,lo,hi,expected=job
    with db:
        if rows:
            db.executemany(f'insert or ignore into {table} values('+','.join('?'*len(rows[0]))+')',rows)
        n=count(db,job)
        state='error' if error else ('ok' if n==expected or (expected is None and n) else 'gap')
        db.execute('update sync_coverage set stored=?, state=?, attempts=attempts+1,error=?,updated=? where batch=? and dataset=? and symbol=? and start_ms=?',
                   (n,state,error,int(time.time()),batch,table,sym,lo))
    return state,n

def run(db,batch):
    db.execute('pragma synchronous=NORMAL')
    total=0
    with futures.ThreadPoolExecutor(max_workers=10) as pool:
        for attempt in [1,2]:
            jobs=db.execute("""select dataset,symbol,start_ms,end_ms,expected from sync_coverage
                where batch=? and state!='ok' order by dataset='candles_1d' desc,
                end_ms desc, symbol not in ('BTCUSDT','ETHUSDT'),dataset,symbol""",(batch,)).fetchall()
            print('Pass',attempt,'requests remaining',len(jobs))
            for i in range(0,len(jobs),48):
                pending={}
                for j in jobs[i:i+48]:
                    if j[-1] and count(db,j)==j[-1]:record(db,batch,j,[])
                    else:pending[pool.submit(fetch,j)]=j
                failures=0
                for fut in futures.as_completed(pending):
                    j=pending[fut]
                    try:rows=fut.result()
                    except Exception as exc:
                        failures+=1
                        record(db,batch,j,[],str(exc)[:240])
                        if failures==1:print('Error',j,str(exc)[:180])
                        continue
                    state,n=record(db,batch,j,rows)
                    total+=n
                    if len(jobs)<20:print(j,state,n)
                if failures>=40:raise RuntimeError('too many errors, resume batch later')
                if i%480==0:print(time.strftime('%FT%T'),i+len(pending),'/',len(jobs),'stored',total)
    print(db.execute('select dataset,state,count(*),sum(stored) from sync_coverage where batch=? group by 1,2',(batch,)).fetchall())

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    group=parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--pilot',action='store_true')
    group.add_argument('--full',action='store_true')
    group.add_argument('--resume',type=int)
    parser.add_argument('--days',type=int,default=731)
    parser.add_argument('--daily-days',type=int,default=790)
    args=parser.parse_args()
    if min(args.days,args.daily_days)<1:parser.error('days must be positive')
    with (HERE/'sync.lock').open('a') as handle:
        fcntl.flock(handle,fcntl.LOCK_EX|fcntl.LOCK_NB)
        db=connect()
        run(db,args.resume or plan(db,args.pilot,args.days,args.daily_days))
