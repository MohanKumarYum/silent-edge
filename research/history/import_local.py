"""Read only market and research files from sibling projects. Never extract archives to disk."""
from sync import HERE, connect
from datetime import datetime
from pathlib import Path
import csv,gzip,hashlib,io,json,math,sqlite3,zipfile,zlib

ROOT=HERE.parents[2]
def timestamp(x):
    if x.isdigit():return int(x)
    t=datetime.fromisoformat(x)
    if t.tzinfo is None:raise ValueError(x)
    return int(t.timestamp()*1000)

def sources():
    root=ROOT/'ohlc'
    for p in sorted(root.rglob('*')):
        if p.is_symlink() or not p.is_file():continue
        if p.name.endswith(('.csv','.csv.gz')):
            yield str(p.relative_to(ROOT)),p.read_bytes()
        elif p.suffix=='.zip':
            with zipfile.ZipFile(p) as archive:
                for r in archive.infolist():
                    if r.filename.endswith(('.csv','.csv.gz')) and r.file_size<100_000_000:
                        yield str(p.relative_to(ROOT))+'!'+r.filename,archive.read(r)
    # Archive previous simulator outputs separately from exchange observations.
    trace=ROOT/'silent-edge/bt_trace'
    for folder in ['','breakaway','research','early','timing','context','breakout_study/4h','breakout_study/24h','hourly_breakouts']:
        for p in sorted((trace/folder).glob('*')):
            if p.is_file() and not p.is_symlink() and p.name.endswith(('.csv','.csv.gz','p1_candidates.jsonl')):
                yield str(p.relative_to(ROOT)),p.read_bytes()
    for p in sorted((HERE.parent/'data'/'breakaway22').glob('*.csv')):
        yield str(p.relative_to(ROOT)),p.read_bytes()
    q=ROOT/'trading-quant-bot/data_cache'
    for p in sorted([*q.rglob('*.csv'),*q.glob('catalog*.json'),q/'market_events.json',q/'news_cache.json']):
        if p.is_file() and not p.is_symlink():yield str(p.relative_to(ROOT)),p.read_bytes()

def ingest(db,path,raw):
    if path.endswith('.gz'):raw=gzip.decompress(raw)
    name=Path(path).name.split('.')[0]
    header=raw.split(b'\n',1)[0].strip()
    venue=sym=''
    mins=0
    kind='artifact'
    if path.startswith('trading-quant-bot/') and path.endswith('.csv'):
        venue='bybit-testnet' if 'testnet' in path else ('bybit' if '/mainnet/' in path else 'quant-unverified')
        sym,quote,tf,*_=name.split('_')
        sym+=quote
        mins={'15m':15,'5m':5,'1h':60,'4h':240,'1d':1440,'1m':1,'funding':0}[tf]
        kind='bars' if mins else 'funding'
    elif path.startswith('ohlc/') and (header.startswith(b'timestamp,open,high,low,close') or header==b'timestamp,rate'):
        sym=name.split('_funding')[0]
        venue=path.split('/raw/')[1].split('/')[0] if '/raw/' in path else 'bybit'
        kind='funding' if header.endswith(b',rate') else 'bars'
        if kind=='bars':mins=240 if '/raw/' in path else 5 if '/5m/' in path else 15
    args=(hashlib.sha256(raw).hexdigest(),kind,venue,sym,mins)
    found=db.execute('select id from source_files where fingerprint=? and kind=? and venue=? and symbol=? and minutes=?',args).fetchone()
    if found:
        with db:db.execute('insert or ignore into source_locations values(?,?)',(path,found[0]))
        return
    rows=[]
    if kind=='artifact':
        blob=zlib.compress(raw,2)
    else:
        for row in csv.DictReader(io.StringIO(raw.decode('utf-8-sig'))):
            ts=timestamp(row.get('timestamp') or row['datetime'])
            if kind=='bars':
                if ts%(mins*60000):raise ValueError(('off grid',ts,mins))
                o,h,l,c=[float(row[k]) for k in ('open','high','low','close')]
                if not (0<l<=min(o,c)<=max(o,c)<=h):raise ValueError(('bad prices',ts))
                values=(o,h,l,c,*[float(row[k]) if row.get(k) else None for k in ('volume','turnover')])
            else:
                values=(float(row.get('rate') or row['funding_rate']),float(row['mark_price']) if row.get('mark_price') else None,
                        int(float(row['interval_minutes'])) if row.get('interval_minutes') else None)
            if any(x is not None and not math.isfinite(x) for x in values):raise ValueError(('nonfinite',ts))
            rows.append((ts,*values))
    with db:
        sid=db.execute('insert into source_files values(NULL,?,?,?,?,?,?,0,0)',(*args,len(rows))).lastrowid
        db.execute('insert into source_locations values(?,?)',(path,sid))
        if kind=='artifact':
            db.execute("insert into research_artifacts values(?,'zlib',?)",(sid,blob))
            return
        prefix=(venue,sym,mins) if mins else (venue,sym)
        table='imported_candles' if mins else 'imported_funding'
        existing={r[len(prefix)]:r[len(prefix)+1:-1] for r in db.execute('select * from '+table+' where venue=? and symbol=?'+(' and minutes=?' if mins else ''),prefix)}
        fresh=[];variants=[]
        for ts,*vals in rows:
            if ts in existing:
                if tuple(vals)!=existing[ts]:variants.append((sid,ts,json.dumps(vals)))
            else:
                fresh.append((*prefix,ts,*vals,sid))
                existing[ts]=tuple(vals)
        if fresh:db.executemany('insert into '+table+' values('+','.join('?'*len(fresh[0]))+')',fresh)
        db.executemany('insert or ignore into source_variants values(?,?,?)',variants)
        db.execute('update source_files set added=?,conflicts=? where id=?',(len(fresh),len(variants),sid))

def signals(db):
    def put(source,t,sym,kind,r,keys):
        values=json.dumps({k:r.get(k) for k in keys.split()},sort_keys=True)
        db.execute('insert or ignore into observed_signals values(?,?,?,?,?)',(source,t,sym,kind,values))
    with db:
        for p in (ROOT/'bybit-sniper/data/logs').glob('mainnet*.jsonl'):
            for line in p.open():
                r=json.loads(line)
                for item in r.get('radar',[]):
                    put('sniper-radar',r['server_now_ms'],item['symbol'],'snapshot',item,
                        'armed last_price spread_bps turnover_24h price_24h_pcnt vol_3s_usdt buy_ratio_3s quarantined')
        p=ROOT/'bybit-sniper/data/mainnet/observe/sniper.db'
        if p.exists():
            src=sqlite3.connect(p.as_uri()+'?mode=ro',uri=True)
            src.row_factory=sqlite3.Row
            for row in src.execute('select symbol,trigger_ts_ms,side,ref_level,coil_high,coil_low,best_bid,best_ask,mark_price,outcome from signal_triggers'):
                put('sniper-observe',row['trigger_ts_ms'],row['symbol'],row['side'],dict(row),'ref_level coil_high coil_low best_bid best_ask mark_price outcome')
            src.close()
        p=ROOT/'bybit-demo-bot/logs/trade_journal.jsonl'
        if p.exists():
            for line in p.open():
                r=json.loads(line)
                put('demo-journal',timestamp(r['ts_utc']),r.get('symbol',''),r['action'],r,'side entry_price stop_loss take_profit stop_pct')

if __name__=='__main__':
    db=connect()
    db.executescript((HERE/'local.sql').read_text())
    errors=0
    for i,(path,raw) in enumerate(sources()):
        try:ingest(db,path,raw)
        except (ValueError,KeyError,TypeError) as exc:
            errors+=1
            print('Rejected',path,str(exc)[:100])
        if i%100==0:print('files',i)
    print('errors',errors)
    signals(db)
    print(db.execute('select kind,venue,minutes,count(*),sum(added),sum(conflicts) from source_files group by 1,2,3').fetchall())
