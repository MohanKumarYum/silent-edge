"""Standalone Bybit price discovery. Public data only, no trading functions."""
import argparse
import csv
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from html import escape
from urllib.parse import quote
from decimal import Decimal, ROUND_FLOOR, ROUND_CEILING
from math import isfinite
import os
from zoneinfo import ZoneInfo
from config import Config
from indicators import atr
import json
from pathlib import Path
import sqlite3
from statistics import median
import threading
import time

from data import HOUR, DAY, is_crypto_usdt_perp
from models import Candle

FIVE = 300000
CFG = Config()
ROOT = Path('bt_trace/breakaway')
LOCAL = Path('../flowpilot/apps/server/data/flowpilot.sqlite')
try:
    LOCAL_TZ = ZoneInfo('Australia/Sydney')
except Exception:
    LOCAL_TZ = None


def stamp(t):
    return datetime.fromtimestamp(t/1000,timezone.utc).strftime('%Y-%m-%d %H:%M UTC')


def stamp_card(t):
    utc = datetime.fromtimestamp(t/1000,timezone.utc)
    if LOCAL_TZ is None:
        return utc.strftime('%d %b %H:%M UTC')
    loc = utc.astimezone(LOCAL_TZ)
    return f"{loc.strftime('%d %b %H:%M %Z')} · {utc.strftime('%H:%M UTC')}"


def compact_usd(value):
    if value>=1e9:
        return f'${value/1e9:.2f}B'
    if value>=1e8:
        return f'${value/1e6:.0f}M'
    if value>=1e6:
        return f'${value/1e6:.1f}M'
    if value>=1e4:
        return f'${value/1e3:.0f}K'
    if value>=1e3:
        return f'${value/1e3:.1f}K'
    return f'${value:,.0f}'


def stop_plan(before,current,up,close,tick):
    """Use the signal candle's extreme and volatility before the break."""
    n = len(current)
    blocks = [before[j:j+n] for j in range(len(before)-20*n,len(before),n)]
    volatility = atr([max(x.high for x in b) for b in blocks],
                     [min(x.low for x in b) for b in blocks],
                     [b[-1].close for b in blocks])[-1]
    pad = max(CFG.stop_buffer_atr*volatility,CFG.stop_buffer_pct*close)
    edge = min(b.low for b in current) if up else max(b.high for b in current)
    price = Decimal(str(edge)) + Decimal(str(-pad if up else pad))
    if tick and Decimal(str(tick))>0:
        step = Decimal(str(tick))
        price = (price/step).to_integral_value(rounding=ROUND_FLOOR if up else ROUND_CEILING)*step
    stop = float(price)
    if not isfinite(stop) or stop<=0 or (stop>=close if up else stop<=close):
        return None,None
    return stop,100*abs(stop-close)/close


def detect(bars,days,t,minutes,tick=None):
    """Strict close across a known level. Never count a forming candle."""
    n = minutes//5
    if minutes not in (5,15) or t%(n*FIVE):
        return None
    rows = [b for b in bars if b.ts<t][-288:]
    if not rows or rows[-1].ts!=t-FIVE:
        return None
    for i in range(len(rows)-1,0,-1):
        if rows[i].ts-rows[i-1].ts!=FIVE:
            rows = rows[i:]
            break
    if len(rows)<60+n:
        return None
    current = rows[-n:]
    start = t-n*FIVE
    before = rows[:-n]
    old = before[-1].close
    close = current[-1].close
    if close==old or min(old,close,current[0].open)<=0:
        return None
    up = close>old
    def level(window):
        return max(b.high for b in window) if up else min(b.low for b in window)
    history = before[-60:]
    levels = {'5h':level(history)}
    edge = start//(4*HOUR)*(4*HOUR)
    four = [b for b in before if edge-4*HOUR<=b.ts<edge]
    if len(four)==48:
        levels['4h'] = level(four)
    midnight = start//DAY*DAY
    closed = [b for b in days if b.ts<midnight]
    for k in (1,3,7,20):
        if len(closed)>=k and all(closed[-j].ts==midnight-j*DAY for j in range(1,k+1)):
            levels[f'{k}d'] = level(closed[-k:])
    crossed = {k:v for k,v in levels.items() if (old<=v<close if up else old>=v>close)}
    if not crossed:
        return None
    move = 100*(close/current[0].open-1)
    # A 5m preview needs a fast price move or a daily level. 15m has no speed floor.
    if minutes==5 and ((move<=0 if up else move>=0) or (abs(move)<2 and not any(k.endswith('d') for k in crossed))):
        return None
    vols = [sum(x.volume for x in before[j:j+n]) for j in range(len(before)-20*n,len(before),n)]
    typical = median(vols)
    recent = [level(history[j:j+3]) for j in range(0,60,3)]
    near = sum(abs(x/levels['5h']-1)<=.002 for x in recent) if levels['5h'] else 0
    turnover = sum(b.turnover for b in rows) if len(rows)==288 and all(
        b.turnover is not None for b in rows) else None
    stop,risk_pct = stop_plan(before,current,up,close,tick)
    return dict(stop=stop,risk_pct=risk_pct,t=t,minutes=minutes,side='up' if up else 'down',price=close,
                levels=crossed,move=move,near=near,turnover=turnover,
                multiple=sum(b.volume for b in current)/typical if typical else None)


def depth(book):
    """Displayed USDT within 0.5% of each best quote, at most 50 levels."""
    def total(rows):
        best = float(rows[0][0])
        return sum(float(p)*float(q) for p,q in rows if abs(float(p)/best-1)<=.0050000001)
    return total(book['b']),total(book['a'])


def show(value):
    return format(Decimal(format(value,".12g")).normalize(),"f")


def analyze_card(x,book):
    up = x['side']=='up'
    entry,stop = x['price'],x['stop']
    quote,qside,live_risk = None,'Ask' if up else 'Bid',None
    spread,bid_depth,ask_depth = None,None,None
    flags = []
    if stop is None:
        flags.append(('crit','Stop loss unavailable'))
    if book:
        bid,ask = float(book['b'][0][0]),float(book['a'][0][0])
        if not 0<bid<=ask or not isfinite(ask):
            raise ValueError('Invalid quote')
        quote = ask if up else bid
        if stop is not None:
            if (bid<=stop if up else ask>=stop):
                flags.append(('crit','Setup invalidated at current quote'))
            else:
                live_risk = 100*abs(quote-stop)/quote
                if (bid<=max(x['levels'].values()) if up else ask>=min(x['levels'].values())):
                    flags.append(('warn','Price back inside a broken level'))
                if (quote-entry)*(1 if up else -1)>=.25*abs(entry-stop):
                    flags.append(('warn','Extended since close'))
        bid_depth,ask_depth = depth(book)
        spread = 100*(ask/bid-1)
    if max(x['risk_pct'] or 0,live_risk or 0)>100*CFG.max_stop_pct:
        flags.append(('crit','Wide stop'))
    if x['turnover'] is not None and x['turnover']<15e6:
        flags.append(('warn','Thin turnover'))
    if book:
        if spread>.2 or min(bid_depth,ask_depth)<10000:
            flags.append(('warn','Wide spread or shallow book'))
    else:
        flags.append(('warn','Order book unavailable'))
    return dict(
        entry=entry,stop=stop,risk_pct=x['risk_pct'],quote=quote,qside=qside,
        live_risk=live_risk,spread=spread,bid_depth=bid_depth,ask_depth=ask_depth,
        flags=flags,
    )


def chart_link(sym,minutes):
    return f"https://www.bybit.com/trade/usdt/{quote(sym, safe='')}?interval={minutes}"


def card_markup(sym,x):
    """Inline Telegram URL button — zero callback polling required."""
    return {"inline_keyboard": [[{
        "text": f"Open Bybit {x['minutes']}m Chart ↗",
        "url": chart_link(sym,x['minutes']),
    }]]}


def card(sym,x,book,channel='plain'):
    up = x['side']=='up'
    stage = 'HEADS-UP' if x['minutes']==5 else 'BREAKOUT CLOSE'
    kind = x.get('kind','initial').upper()
    icon = '🟢' if up else '🔴'
    side_lbl = 'LONG' if up else 'SHORT'
    chart_url = chart_link(sym,x['minutes'])
    info = analyze_card(x,book)
    entry_s = show(info['entry'])
    stop_s = show(info['stop']) if info['stop'] is not None else None
    quote_s = show(info['quote']) if info['quote'] is not None else None
    lvl_dir = 'Above' if up else 'Below'
    lvl_str = ', '.join(f'{k} {v:.10g}' for k,v in x['levels'].items())
    near_str = f" ({x['near']}× near 5h)" if '5h' in x['levels'] else ''
    vol_str = f"Vol {x['multiple']:.2f}×" if x['multiple'] is not None else 'Vol n/a'
    turn_str = f"24h {compact_usd(x['turnover'])}" if x['turnover'] is not None else '24h n/a'
    flag_text = ' · '.join(msg for _,msg in info['flags'])
    has_crit = any(sev=='crit' for sev,_ in info['flags'])
    when = stamp_card(x['t'])

    if channel=='telegram':
        link = f'<a href="{escape(chart_url, quote=True)}">{escape(sym)}</a>'
        head = f"{icon} <b>{side_lbl}</b> · {link} · {x['minutes']}m {stage} ({kind})"
        sub = f"<i>{escape(when)} · {x['minutes']}m {x['move']:+.2f}%</i>"
        ent = f"<b>Entry</b> <code>{entry_s}</code>" + (f"  ({info['qside']} <code>{quote_s}</code>)" if quote_s else '')
        if stop_s is None:
            stp = '<b>Stop</b>  ⚠ <b>Stop loss unavailable</b>'
        else:
            dist = f"{info['risk_pct']:.2f}%"
            if info['live_risk'] is not None:
                dist += f" · {info['live_risk']:.2f}% @{info['qside'].lower()}"
            stp = f"<b>Stop</b>  <code>{stop_s}</code>  ({dist})"
        brk = f"<b>Breaks</b> {lvl_dir} {escape(lvl_str)}{escape(near_str)}"
        flow_parts = [vol_str,turn_str]
        if info['spread'] is not None:
            flow_parts.append(f"Spr {info['spread']:.2f}%")
            flow_parts.append(f"Depth {compact_usd(info['bid_depth'])} / {compact_usd(info['ask_depth'])}")
        flow = '<b>Flow</b> ' + ' · '.join(flow_parts)
        lines = [head,sub,'',ent,stp,'',brk,flow]
        if flag_text:
            lines.append(f"⚠ <b>{escape(flag_text)}</b>")
        return '\n'.join(lines)

    if channel=='terminal':
        use_color = not os.environ.get('NO_COLOR')
        def style(code,text):
            return f'\x1b[{code}m{text}\x1b[0m' if use_color else text
        dim = lambda s: style('2',s)
        bold = lambda s: style('1',s)
        bold_ul = lambda s: style('1;4',s)
        accent = lambda s: style('1;32' if up else '1;31',s)
        move_col = lambda s: style('32' if x['move']>=0 else '31',s)
        warn_col = lambda s: style('1;31' if has_crit else '1;33',s)
        osc = bold_ul(f'\x1b]8;;{chart_url}\x1b\\{sym}\x1b]8;;\x1b\\')
        divider = dim('─'*62)
        stage_lbl = f"{x['minutes']}m {stage}"
        move_s = f"{x['move']:+.2f}%"
        head = f"{accent(f'● {side_lbl:<5}')} {osc}  {bold(stage_lbl)} · {kind}  {dim(when)}"
        thin_mark = ' ⚠' if x['turnover'] is not None and x['turnover']<15e6 else ''
        move_line = f"{dim('Move ')} {move_col(move_s)}   {dim('Vol')} {vol_str[4:]}   {dim('24h')} {turn_str[4:]}{thin_mark}"
        entry_line = f"{dim('Entry')} {bold(f'{entry_s:<10}')}" + (f" {dim(info['qside'])} {quote_s}" if quote_s else '')
        if stop_s is None:
            stop_line = f"{dim('Stop ')} {warn_col('⚠ Stop loss unavailable')}"
        else:
            dist = f"{info['risk_pct']:.2f}% close"
            if info['live_risk'] is not None:
                dist += f" ({info['live_risk']:.2f}% @{info['qside'].lower()})"
            stop_line = f"{dim('Stop ')} {bold(f'{stop_s:<10}')} {dist}"
        lvl_line = f"{dim('Level')} {lvl_dir} {lvl_str}{dim(near_str)}"
        lines = [divider,head,move_line,entry_line,stop_line,lvl_line]
        if info['spread'] is not None:
            shallow_mark = ' ⚠' if (info['spread']>.2 or min(info['bid_depth'],info['ask_depth'])<10000) else ''
            book_line = (f"{dim('Book ')} Spr {info['spread']:.3f}% {dim('│')} "
                         f"Bids {compact_usd(info['bid_depth'])} / Asks {compact_usd(info['ask_depth'])}{shallow_mark}")
            lines.append(book_line)
        if flag_text:
            lines.append(f"{dim('Flags')} {warn_col('⚠ ' + flag_text)}")
        lines.append(f"{dim('Chart')} {dim(chart_url)}")
        return '\n'.join(lines)

    # Plain monochrome channel
    head = f"{icon} {side_lbl} · {sym} · {x['minutes']}m {stage} ({kind})"
    sub = f"{when} · {x['minutes']}m {x['move']:+.2f}%"
    ent = f"Entry  {entry_s}" + (f" ({info['qside']} {quote_s})" if quote_s else '')
    if stop_s is None:
        stp = 'Stop   ⚠ Stop loss unavailable'
    else:
        dist = f"{info['risk_pct']:.2f}%"
        if info['live_risk'] is not None:
            dist += f" · {info['live_risk']:.2f}% @{info['qside'].lower()}"
        stp = f"Stop   {stop_s} ({dist})"
    brk = f"Breaks {lvl_dir} {lvl_str}{near_str}"
    flow_parts = [vol_str,turn_str]
    if info['spread'] is not None:
        flow_parts.append(f"Spr {info['spread']:.3f}%")
        flow_parts.append(f"Depth {compact_usd(info['bid_depth'])} / {compact_usd(info['ask_depth'])}")
    flow = 'Flow   ' + ' · '.join(flow_parts)
    lines = [head,sub,'',ent,stp,'',brk,flow]
    if flag_text:
        lines.append(f"⚠ {flag_text}")
    return '\n'.join(lines)


def ledger(path):
    db = sqlite3.connect(path)
    db.execute("""CREATE TABLE IF NOT EXISTS events (
        symbol TEXT,side TEXT,minutes INTEGER,t INTEGER,payload TEXT,status TEXT,
        PRIMARY KEY(symbol,side,minutes,t))""")
    return db


def reserve(db,sym,x):
    """Separate preview and close histories. New daily horizons override repeats."""
    key = sym,x['side'],x['minutes']
    with db:
        prev = db.execute('SELECT t,payload FROM events WHERE symbol=? AND side=? AND minutes=? ORDER BY t DESC LIMIT 1',key).fetchone()
        kind = 'initial'
        if prev:
            gap = x['t']-prev[0]
            if gap<=0:
                return None
            old = json.loads(prev[1])
            new = set(x['levels'])-set(old['levels'])
            level = x['levels'].get('5h')
            fresh = level is not None and gap>=HOUR and (
                level>old['price'] if x['side']=='up' else level<old['price'])
            if gap<2*HOUR and not fresh and not any(k.endswith('d') for k in new):
                return None
            if gap<=DAY:
                kind = 'continuation'
        result = db.execute('INSERT OR IGNORE INTO events VALUES(?,?,?,?,?,?)',
                            (*key,x['t'],json.dumps(dict(x,kind=kind)),'recorded'))
        return kind if result.rowcount else None


def evaluate(db,sym,rows,days,t,tick=None):
    # Prefer the completed 15m card at a coincident boundary.
    for m in (15,5):
        x = detect(rows,days,t,m,tick)
        if x:
            kind = reserve(db,sym,x)
            if kind:
                return dict(x,kind=kind)


def replay(path,symbol,hours):
    from data import Cache
    meta = Cache(None,offline=True).instruments().get(symbol,{})
    tick = (meta.get('priceFilter') or {}).get('tickSize')
    db = ledger(':memory:')
    con = sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True)
    def load(interval):
        return [Candle(*r) for r in con.execute('SELECT time,open,high,low,close,volume,turnover FROM candles WHERE symbol=? AND interval=? ORDER BY time',(symbol,interval))]
    rows,days = load('5'),load('D')
    con.close()
    if not rows:
        raise SystemExit('No local five-minute candles for '+symbol)
    end = min(rows[-1].ts+FIVE,int(time.time()*1000)//FIVE*FIVE)
    ROOT.mkdir(parents=True,exist_ok=True)
    with (ROOT/(symbol+'-breaks.csv')).open('w',newline='') as f:
        writer = csv.writer(f)
        writer.writerow(['UTC close','minutes','side','stage','price','move_pct','levels','volume_multiple','turnover','stop','risk_pct'])
        for i,b in enumerate(rows):
            t = b.ts+FIVE
            if end-hours*HOUR<t<=end:
                x = evaluate(db,symbol,rows[max(0,i-287):i+1],days,t,tick)
                if x:
                    writer.writerow([stamp(t),x['minutes'],x['side'],x['kind'],x['price'],x['move'],
                                     json.dumps(x['levels']),x['multiple'],x['turnover'],x['stop'],x['risk_pct']])
                    print(card(symbol,x,None,channel='terminal'),'\n')
    db.close()


_local = threading.local()


def fetch(sym,t,cache):
    from bybit import BybitClient
    if not hasattr(_local,'client'):
        _local.client = BybitClient(timeout=6,min_interval=.25)
    client = _local.client
    prev,days,expiry = cache.get(sym,([],[],0))
    if t>=expiry:
        days = client.klines(sym,'D',22,end=t-1)
        expiry = (t//DAY+1)*DAY
    refresh = not prev or t-prev[-1].ts>4*FIVE
    rows = client.klines(sym,5,288 if refresh else 4,end=t-1)
    merged = {b.ts:b for b in prev+rows if b.ts<t}
    bars = [merged[k] for k in sorted(merged)[-288:]]
    if not bars or bars[-1].ts!=t-FIVE:
        raise ValueError('latest candle missing')
    return bars,days,expiry


def notify(sym,x,tg):
    from bybit import BybitClient
    book = None
    try:
        book = BybitClient(timeout=3)._get('/v5/market/orderbook',dict(
            category='linear',symbol=sym,limit=50))
    except Exception:
        pass
    print(card(sym,x,book,channel='terminal'),'\n',flush=True)
    if tg:
        chat = tg.watch_chat if x['minutes']==5 else tg.alerts_chat
        tg.send(chat,card(sym,x,book,channel='telegram'),reply_markup=card_markup(sym,x))


def focus(x):
    # Routing only. Every observed break stays in the local ledger.
    return abs(x['move'])>=2 or len({v for k,v in x['levels'].items() if k.endswith('d')})>=2


def live(telegram,all_breaks=False):
    from bybit import BybitClient
    from live import load_env, telegram_settings
    from telegram import Telegram
    tg = None
    if telegram:
        load_env()
        tg = Telegram(*telegram_settings())
    ROOT.mkdir(parents=True,exist_ok=True)
    db = ledger(ROOT/('telegram.db' if tg else 'console.db'))
    client = BybitClient()
    cache,universe,prices = {},set(),{}
    last = 0
    pending = {}
    with ThreadPoolExecutor(5) as scans,ThreadPoolExecutor(3) as messages:
        while True:
            now = int(time.time()*1000)
            t = (now-3000)//FIVE*FIVE
            for future in list(pending):
                if future.done():
                    key,sending = pending.pop(future)
                    status = 'failed' if future.exception() else ('sent' if sending else 'printed')
                    if status=='failed':
                        print('Delivery failed',key,flush=True)
                    with db:
                        db.execute('UPDATE events SET status=? WHERE symbol=? AND side=? AND minutes=? AND t=?',
                                   (status,*key))
            if t<=last:
                time.sleep(1)
                continue
            try:
                if not universe or last//HOUR!=t//HOUR:
                    universe = {m['symbol']:(m.get('priceFilter') or {}).get('tickSize')
                                for m in client.instruments() if is_crypto_usdt_perp(m)}
                quotes = {q['symbol']:float(q['lastPrice']) for q in client.tickers()
                          if q['symbol'] in universe and q.get('lastPrice')}
            except Exception as exc:
                print('Public data unavailable',type(exc).__name__,flush=True)
                time.sleep(10)
                continue
            def change(s):
                return abs(quotes[s]/prices[s]-1) if prices.get(s) and s in quotes else 0
            jobs = {scans.submit(fetch,s,t,cache):s for s in sorted(universe,key=change,reverse=True)}
            errors = 0
            for future in as_completed(jobs):
                sym = jobs[future]
                try:
                    cache[sym] = future.result()
                    bars,days,_ = cache[sym]
                    if int(time.time()*1000)>=t+FIVE:
                        errors += 1
                        continue
                    x = evaluate(db,sym,bars,days,t,universe[sym])
                    if x:
                        route = tg if all_breaks or focus(x) else None
                        pending[messages.submit(notify,sym,x,route)] = (
                            (sym,x['side'],x['minutes'],t),bool(route))
                except Exception as exc:
                    errors += 1
                    if errors<=3:
                        print(sym,type(exc).__name__,flush=True)
            print(stamp(t),len(jobs),'contracts',errors,'late or missing',flush=True)
            last,prices = t,quotes


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--live',action='store_true',help='poll public Bybit data')
    parser.add_argument('--telegram',action='store_true',help='explicitly send live cards')
    parser.add_argument('--all-breaks',action='store_true',help='include quieter breaks on Telegram')
    parser.add_argument('--symbol',default='MAGMAUSDT',type=str.upper)
    parser.add_argument('--hours',type=int,default=72)
    parser.add_argument('--database',type=Path,default=LOCAL)
    args = parser.parse_args()
    if args.telegram and not args.live:
        parser.error('--telegram requires --live')
    if args.live:
        live(args.telegram,args.all_breaks)
    elif args.symbol.isalnum() and args.hours>0:
        replay(args.database,args.symbol,args.hours)
    else:
        parser.error('Use a positive replay duration and an alphanumeric symbol')
