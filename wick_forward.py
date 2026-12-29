"""Observe wick share without feeding any values into the trading rules."""
import json
import os
from pathlib import Path
import sqlite3
import time
from types import SimpleNamespace
from datetime import datetime, timezone
from collections import defaultdict

from data import Cache, DAY, HOUR, is_crypto_usdt_perp
from profiles import cutoff, group, thresholds

ROOT = Path("bt_trace/forward")


def measure(day, bars):
    # Same 721-bar continuity requirement as profiles.profile.
    if len(bars) != 721 or any(b.ts != day-(721-i)*HOUR for i,b in enumerate(bars)):
        return None
    span = sum(b.high-b.low for b in bars[1:])
    if span > 0:
        return dict(wick=1-sum(abs(b.open-b.close) for b in bars[1:])/span,
                    prior_turnover=sum(b.turnover for b in bars[-24:]))


def build(day, rows):
    limits = thresholds({day:rows})[day]
    return dict(day=day, rows=rows, limits=limits,
                peers=sum(p['prior_turnover'] >= 15_000_000 for p in rows.values()))


def tag(book, symbol, trigger):
    day = cutoff(trigger)
    if not book or book['day'] != day:
        book = build(day,{})
    row = book['rows'].get(symbol,{})
    return dict(trigger=trigger, day=day, wick=row.get('wick'),
                median=book['limits'].get('wick'), peers=book['peers'],
                group=group(row,book['limits'],'wick'))


def collect(client, day):
    launches = {m["symbol"]:int(m.get('launchTime') or 0)
                for m in client.instruments() if is_crypto_usdt_perp(m)}
    symbols = sorted(s for s,ts in launches.items() if ts<=day-721*HOUR)
    from shadow import daily_plan
    plans = {}
    rows = {}
    for sym in symbols:
        bars = client.klines(sym,60,721,start=day-721*HOUR,end=day-1)
        row = measure(day,bars)
        if row:
            rows[sym] = row
            if row['prior_turnover'] >= 15_000_000:
                plan = daily_plan(bars)
                if plan:
                    plans[sym] = plan
    if not symbols or len(rows) < .95*len(symbols):
        raise ValueError(f"incomplete wick coverage {len(rows)}/{len(symbols)}")
    book = build(day,rows)
    if 'wick' not in book['limits']:
        raise ValueError("fewer than ten liquid peers")
    book['universe'] = len(symbols)
    # Younger listings can contribute to daily breadth before a wick profile exists.
    # Missing public history must not invalidate the independent wick calculation.
    for sym,ts in launches.items():
        if day-721*HOUR < ts <= day-72*HOUR:
            try:
                bars = client.klines(sym,60,504,start=day-504*HOUR,end=day-1)
                if len(bars)<72 or any(b.ts!=day-(len(bars)-i)*HOUR for i,b in enumerate(bars)):
                    raise ValueError('missing history')
                plan = daily_plan(bars)
                if plan:
                    plans[sym] = plan
            except Exception as exc:
                print(f'[shadow] daily breadth unavailable for {sym}: {exc}')
                return book
    book['plans'] = plans
    return book


def watch(books):
    """Dedicated public client. Publish only complete snapshots, never block a scan."""
    from bybit import BybitClient
    client = BybitClient(min_interval=.25)
    while True:
        now = int(time.time()*1000)
        today = now//DAY*DAY
        try:
            for day in sorted({cutoff(now//HOUR*HOUR),today}):
                if day in books or now < day+120000:
                    continue
                path = ROOT / f"wick-v1-{day}.json"
                if path.exists():
                    book = json.loads(path.read_text())
                    if book['day'] != day or 'wick' not in book['limits'] or not book['rows']:
                        raise ValueError("invalid saved wick data")
                else:
                    book = collect(client,day)
                    ROOT.mkdir(parents=True,exist_ok=True)
                    tmp = path.with_suffix(".tmp")
                    tmp.write_text(json.dumps(book))
                    tmp.replace(path)
                books[day] = book
            for day in list(books):
                if day < today-DAY:
                    books.pop(day)
        except Exception as exc:
            print(f"[wick tracking] {exc}, retrying in 15 minutes")
            time.sleep(900)
            continue
        time.sleep(30)


def outcome(sig, trigger, bars, funding):
    """Use the backtest entry convention. Never score a truncated time exit."""
    from backtest import simulate
    end = trigger+72*HOUR
    bars = [b for b in bars if trigger <= b.ts < end]
    if len(bars)!=72 or any(b.ts != trigger+i*HOUR for i,b in enumerate(bars)):
        return None
    events = [t for t,_ in funding if trigger-8*HOUR <= t <= end+8*HOUR]
    if (not events or events[0]>trigger or events[-1]<end
            or any(not 0 < b-a <= 8*HOUR for a,b in zip(events,events[1:]))):
        return None
    # simulate enters one bar after the trigger index. First supplied bar is entry.
    return simulate(bars,-1,sig,funding)


def ready(rows):
    return all(len(rows[k]) >= 30 and len({r[1] for r in rows[k]}) >= 10
               and len({r[2] for r in rows[k]}) >= 8 for k in ("high","low"))


def report(path):
    from live import load_env
    load_env()
    path = Path(path or os.environ.get("DB_PATH","silent-edge.db"))
    db = sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True)
    db.row_factory = sqlite3.Row
    try:
        alerts = db.execute("SELECT * FROM signals WHERE alert_sent=1 AND direction='short' ORDER BY ts,id").fetchall()
    finally:
        db.close()
    cache = Cache(None,offline=True)
    stats = defaultdict(list)
    counts = defaultdict(int)
    enrolled = defaultdict(list)
    for row in alerts:
        w = json.loads(row['snapshot'] or '{}').get('wick_v1')
        if not w:
            counts['untagged'] += 1
            continue
        bucket = w['group']
        counts[bucket] += 1
        if bucket == 'unknown':
            continue
        sym, t = row['symbol'],w['trigger']
        week = datetime.fromtimestamp(t/1000,timezone.utc).strftime('%G-W%V')
        enrolled[bucket].append((None,sym,week,row['btc_regime']))
        result = outcome(SimpleNamespace(**dict(row)),t,cache.series(sym,'60',t),
                         cache.series(sym,'funding',t-8*HOUR))
        if not result:
            counts['unscored'] += 1
        else:
            stats[bucket].append((result['r'],sym,week,row['btc_regime']))
        if ready(enrolled):
            print("Checkpoint ends at signal", row['id'])
            break
    print("Delivered shorts in database",len(alerts),"unknown",counts['unknown'],
          "untagged",counts['untagged'],"unscored tagged",counts['unscored'])
    for k in ('high','low'):
        rows = stats[k]
        print(k,counts[k],"alerts,",len(rows),"scored,",len({r[1] for r in rows}),
              "coins,",len({r[2] for r in rows}),"weeks")
    if not ready(stats) or counts['unscored']:
        print("Checkpoint pending. Returns withheld.")
        return
    for k,rows in stats.items():
        for regime in [None]+sorted({r[3] for r in rows if r[3]}):
            values = [r for r,_,_,label in rows if regime is None or regime==label]
            print(k,regime or 'all',len(values),f"net {sum(values):+.2f}R mean {sum(values)/len(values):+.3f}R")


if __name__ == "__main__":
    report(None)
