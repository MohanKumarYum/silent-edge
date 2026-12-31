"""Read the shared SQLite store from any Python project using only the standard library."""
import os
from pathlib import Path
import sqlite3
import time

DEFAULT = Path(__file__).resolve().parents[2]/'bt_trace/breakaway/audit_store.db'

def connect():
    path = Path(os.environ.get('BREAKAWAY_RESEARCH_DB', DEFAULT)).expanduser().resolve()
    db = sqlite3.connect(path.as_uri()+'?mode=ro', uri=True, timeout=30)
    db.row_factory = sqlite3.Row
    db.execute('PRAGMA query_only=1')
    return db

def candles(db, symbol, minutes, start_ms, end_ms, venue='bybit', strict=True):
    """Yield bounded UTC bars with close at or before end_ms. Require grid completeness by default."""
    step = minutes*60000
    if minutes not in (1,5,15,60,240,1440) or start_ms%step or end_ms%step or end_ms<=start_ms:
        raise ValueError('Use aligned, increasing UTC millisecond boundaries')
    if end_ms > time.time_ns()//1000000:
        raise ValueError('Unclosed time interval')
    expected = start_ms
    # Keep read transactions short so active writers can checkpoint their WAL.
    while expected < end_ms:
        stop = min(end_ms, expected + 5000*step)
        if venue=='bybit' and minutes in (1,1440):
            table = 'candles_1m' if minutes==1 else 'candles_1d'
            rows = db.execute(f"""SELECT ts,open,high,low,close,volume,turnover,'audit' AS origin
                                FROM {table} WHERE symbol=? AND ts>=? AND ts<?""",
                              (symbol,expected,stop)).fetchall()
        else:
            rows = []
        bars = {r['ts']:r for r in rows}
        if len(rows) < (stop-expected)//step:
            for row in db.execute("""SELECT ts,open,high,low,close,volume,turnover,'local' AS origin
                            FROM imported_candles WHERE venue=? AND symbol=? AND minutes=? AND ts>=? AND ts<?""",
                            (venue,symbol,minutes,expected,stop)):
                bars.setdefault(row['ts'],row)
        for ts in range(expected,stop,step):
            if ts in bars:
                yield bars[ts]
            elif strict:
                raise LookupError(f'Missing {venue} {symbol} {minutes}m at {ts}')
        expected = stop

if __name__=='__main__':
    db=connect()
    for batch in db.execute("SELECT * FROM sync_batches WHERE scope!='pilot' ORDER BY id"):
        print('Batch',batch['id'],batch['scope'],'cutoff UTC ms',batch['cutoff'])
        for r in db.execute("""SELECT dataset,count(*) AS chunks,sum(state='pending') AS pending,
                            sum(state='gap') AS gaps,sum(state='error') AS errors,
                            sum(stored) AS stored,sum(expected) AS expected,
                            datetime(max(updated),'unixepoch') AS latest_utc FROM sync_coverage
                            WHERE batch=? GROUP BY dataset""",(batch['id'],)):
            print(dict(r))
    db.close()
