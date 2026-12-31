"""Offline equivalent of a per-series timerange listing for the shared store."""
import argparse
from contextlib import closing
from reader import connect

parser=argparse.ArgumentParser()
parser.add_argument('symbols',nargs='*')
parser.add_argument('--venue',default='bybit')
args=parser.parse_args()
with closing(connect()) as db:
    symbols=[s.upper() for s in args.symbols]
    if not symbols:
        symbols=sorted({r[0] for r in db.execute('select distinct symbol from imported_candles where venue=?',(args.venue,))})
        if args.venue=='bybit':
            symbols=sorted(set(symbols)|{r[0] for r in db.execute('select distinct symbol from instruments')})
    print('venue,symbol,minutes,first_utc,last_open_utc,bars,interior_missing')
    for sym in symbols:
        for interval in (1,5,15,60,240,1440):
            if interval==1 and args.venue=='bybit':
                query='SELECT ts FROM candles_1m WHERE symbol=?'
                params=(sym,)
            else:
                query='SELECT ts FROM research_candles WHERE venue=? AND symbol=? AND minutes=?'
                params=(args.venue,sym,interval)
            r=db.execute(f"""SELECT datetime(min(ts)/1000,'unixepoch'),datetime(max(ts)/1000,'unixepoch'),
                          count(*),(max(ts)-min(ts))/{interval*60000}+1-count(*) FROM ({query})""",params).fetchone()
            if r[2]:print(args.venue,sym,interval,*r,sep=',')
