"""Independent paper observations. No Telegram, orders or scanner DB access."""
import json
import sqlite3
import threading
import time
from pathlib import Path
from queue import Queue, Empty, Full
from types import SimpleNamespace
from statistics import mean
from collections import defaultdict

from config import Config
from data import HOUR, DAY
from engine import detect_setup_a, detect_setup_b, grade_signal
from indicators import atr
from models import Candle

FIVE = 300000
PATH = Path('bt_trace/forward/shadow-v1.db')


def slot(now):
    t = now//(3*FIVE)*(3*FIVE)
    if now-t < 120000 and t%HOUR != 3*FIVE:
        return t


def forming(bars,t):
    start = t//HOUR*HOUR
    rows = [x for x in bars if start<=x.ts<t]
    if (not rows or len(rows)*FIVE!=t-start or
            any(b.ts!=start+i*FIVE for i,b in enumerate(rows))):
        return None
    return Candle(start,rows[0].open,max(x.high for x in rows),min(x.low for x in rows),
                  rows[-1].close,sum(x.volume for x in rows),sum(x.turnover for x in rows))


def database(path):
    db = sqlite3.connect(path)
    db.executescript("""
      CREATE TABLE IF NOT EXISTS signals (
        t INTEGER, phase TEXT, symbol TEXT, setup TEXT, payload TEXT,
        recorded INTEGER, net REAL, status TEXT DEFAULT 'pending', retry INTEGER DEFAULT 0,
        PRIMARY KEY(t,phase,symbol));
      CREATE TABLE IF NOT EXISTS coverage (
        t INTEGER, phase TEXT, eligible INTEGER, errors INTEGER, PRIMARY KEY(t,phase));
    """)
    return db


def phase(t):
    return str((t//60000)%60 or 60)


def record(db,t,sig,kind=None):
    label = kind or phase(t)
    data = vars(sig).copy()
    data.update(direction='short',ts=t)
    if label!='daily':
        prev = db.execute("""SELECT t,payload FROM signals WHERE phase=? AND
                          symbol=? AND setup=? AND t<? ORDER BY t DESC LIMIT 1""",
                          (label,sig.symbol,sig.setup,t)).fetchone()
        cfg = Config()
        if (prev and t-prev[0]<cfg.cooldown_hours*HOUR and
                abs(json.loads(prev[1])['entry_ref']-sig.entry_ref)<cfg.cooldown_price_delta_atr*sig.atr4):
            return
    db.execute('INSERT OR IGNORE INTO signals(t,phase,symbol,setup,payload,recorded) VALUES(?,?,?,?,?,?)',
               (t,label,sig.symbol,sig.setup,json.dumps(data),int(time.time()*1000)))


def settle(sig,t,bars,events,step=FIVE):
    from backtest import simulate
    end = t+72*HOUR
    rows = [b for b in bars if t<=b.ts<end]
    if len(rows)*step!=72*HOUR or any(x.ts!=t+i*step for i,x in enumerate(rows)):
        return None
    times = [ts for ts,_ in events if t-8*HOUR<=ts<=end+8*HOUR]
    if (not times or times[0]>t or times[-1]<end or
            any(not 0<b-a<=8*HOUR for a,b in zip(times,times[1:]))):
        return None
    return simulate(rows,-1,sig,events,bar_ms=step,max_bars=len(rows))


def daily_plan(bars):
    """A failed push counts toward breadth even if its stop is too wide."""
    if len(bars)<72:
        return None
    a,b,c = bars[-72:-48],bars[-48:-24],bars[-24:]
    if not (b[-1].close>max(x.high for x in a) and max(x.high for x in c)>max(x.high for x in b)
            and c[-1].close<b[-1].close and sum(x.turnover for x in c)>=15_000_000):
        return None
    if len(bars)<21*24:
        return {'insufficient':True}
    cfg = Config()
    last = bars[-100:]
    vol = atr([x.high for x in last],[x.low for x in last],[x.close for x in last])[-1]
    price = c[-1].close
    stop = max(x.high for x in c)+max(cfg.stop_buffer_atr*vol,cfg.stop_buffer_pct*price)
    risk = stop-price
    if risk>cfg.max_stop_pct*price:
        return {'wide':True}
    return dict(wide=False,entry_ref=price,stop=stop,tp1=price-cfg.tp1_r*risk,
                tp2=price-cfg.tp2_r*risk,rr=cfg.tp2_r,setup='daily',grade='paper')


def observe_daily(db,books,now):
    day = now//DAY*DAY
    book = books.get(day)
    if not book or now-day>30*60000 or 'plans' not in book:
        return
    if db.execute("SELECT 1 FROM coverage WHERE t=? AND phase='daily'",(day,)).fetchone():
        return
    from wick_forward import tag
    plans = book['plans']
    with db:
        for symbol,p in plans.items():
            if not p.get('insufficient') and not p['wide']:
                wick = tag(books.get(day-DAY),symbol,day)['group']
                record(db,day,SimpleNamespace(symbol=symbol,count=len(plans),wick=wick,**p),'daily')
        db.execute("INSERT OR IGNORE INTO coverage VALUES(?,'daily',?,0)",(day,len(plans)))


def observe(db,client,t,batch):
    label = phase(t)
    if db.execute("SELECT 1 FROM coverage WHERE t=? AND phase=?",(t,label)).fetchone():
        return
    cfg = Config()
    failures = 0
    ready = []
    for sym,one,four,rs,cr,ratio in batch:
        try:
            if (one[-1].ts+HOUR!=t//HOUR*HOUR or
                    four[-1].ts+4*HOUR!=t//(4*HOUR)*(4*HOUR)):
                failures += 1
                continue
            if t%HOUR:
                bar = forming(client.klines(sym,5,12,start=t//HOUR*HOUR,end=t-1),t)
                if not bar:
                    failures += 1
                    continue
                one = one[-98:]+[bar]
            sig = (detect_setup_a(sym,one,four,cfg,'short') or
                   detect_setup_b(sym,one,four,cfg,'short'))
            if sig:
                sig.grade = grade_signal(sig,cfg,rs,cr.state,cr.penalties,ratio)
                if sig.grade:
                    ready.append(sig)
        except Exception as exc:
            failures += 1
            print(f'[shadow] {sym} {exc}')
    with db:
        for sig in ready:
            record(db,t,sig)
        db.execute("INSERT OR IGNORE INTO coverage VALUES(?,?,?,?)",(t,label,len(batch),failures))


def score_one(db,client,now):
    item = db.execute("""SELECT t,phase,symbol,payload FROM signals WHERE status='pending'
                        AND t<=? AND retry<=? ORDER BY t LIMIT 1""",(now-80*HOUR,now)).fetchone()
    if not item:
        return
    t,label,sym,payload = item
    with db:
        db.execute('UPDATE signals SET retry=? WHERE t=? AND phase=? AND symbol=?',
                   (now+6*HOUR,t,label,sym))
    step = HOUR if label=='daily' else FIVE
    bars = client.klines(sym,step//60000,72*HOUR//step,start=t,end=t+72*HOUR-1)
    events = client.funding_history(sym,100,end=t+80*HOUR)
    tr = settle(SimpleNamespace(**json.loads(payload)),t,bars,events,step)
    if tr:
        with db:
            db.execute("UPDATE signals SET status='scored', net=? WHERE t=? AND phase=? AND symbol=?",
                       (tr['r'],t,label,sym))


class Observer:
    def __init__(self,books):
        self.books = books
        self.queue = Queue(maxsize=3)
        self.last = None
        threading.Thread(target=self.work,daemon=True).start()

    def submit(self,t,rows):
        if t is not None and t!=self.last:
            try:
                self.queue.put_nowait((t,rows))
                self.last = t
            except Full:
                print('[shadow] queue full')

    def work(self):
        from bybit import BybitClient
        client = BybitClient(min_interval=.25)
        PATH.parent.mkdir(parents=True,exist_ok=True)
        db = database(PATH)
        while True:
            try:
                try:
                    observe(db,client,*self.queue.get(timeout=20))
                except Empty:
                    pass
                now = int(time.time()*1000)
                observe_daily(db,self.books,now)
                score_one(db,client,now)
            except Exception as exc:
                print(f'[shadow] {exc}')
                time.sleep(10)


def report():
    if not PATH.exists():
        print('No shadow database yet. Collection starts with the next live.py launch.')
        return
    db = sqlite3.connect(PATH.resolve().as_uri()+'?mode=ro',uri=True)
    for row in db.execute('SELECT phase,count(*),sum(errors),max(t) FROM coverage GROUP BY phase'):
        print('Checkpoint, scans, missing inputs, last UTC ms',*row)
    # Compare only hours where all three scans completed without missing data.
    complete = defaultdict(set)
    for t,label in db.execute("SELECT t,phase FROM coverage WHERE phase!='daily' AND errors=0"):
        complete[(t+HOUR-1)//HOUR].add(label)
    common = {k for k,v in complete.items() if v=={'30','45','60'}}
    print(len(common),'hours with all three checkpoints')
    groups = defaultdict(list)
    ids = defaultdict(set)
    for t,label,sym,payload,net in db.execute('SELECT t,phase,symbol,payload,net FROM signals ORDER BY t'):
        if label!='daily':
            hour = (t+HOUR-1)//HOUR
            if hour not in common:
                continue
            ids[label].add((hour,sym))
        groups[label].append((t,net))
        if label=='daily':
            p = json.loads(payload)
            if p['count']>=5:
                groups['daily_cluster'].append((t,net))
            if p['wick']=='high':
                groups['daily_high_wick'].append((t,net))
    for label in ('30','45'):
        print(label,len(ids[label]&ids['60']),'also qualified at close,',
              len(ids[label]-ids['60']),'early only,',len(ids['60']-ids[label]),'close only')
    for name,rows in groups.items():
        days = defaultdict(list)
        for t,r in rows:
            if r is not None:
                days[t//DAY].append(r)
        done = sum(map(len,days.values()))
        print(name,len(rows),'observations',done,'scored',len(days),'dates')
        if done>=30 and len(days)>=20:
            print('Mean R across dates',round(mean(map(mean,days.values())),3))
    db.close()


if __name__=='__main__':
    report()
