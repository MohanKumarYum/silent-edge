from unittest.mock import patch
import unittest
from types import SimpleNamespace
from data import HOUR
from models import Candle
from shadow import observe, observe_daily, daily_plan, slot, forming, database, record, settle, FIVE


class ShadowTests(unittest.TestCase):
    def test_slot(self):
        self.assertEqual(slot(HOUR+2000),HOUR)
        self.assertEqual(slot(HOUR+30*60000+3000),HOUR+30*60000)
        self.assertEqual(slot(HOUR+45*60000),HOUR+45*60000)
        self.assertIsNone(slot(HOUR+15*60000))
        self.assertIsNone(slot(HOUR+3*60000))

    def test_forming(self):
        bars = [Candle(HOUR+i*FIVE,100,102,99,101,1,10) for i in range(12)]
        bars[6].high = 900
        self.assertEqual(forming(bars,HOUR+6*FIVE).high,102)
        self.assertEqual(forming(bars,HOUR+9*FIVE).volume,9)
        self.assertIsNone(forming(bars[1:],HOUR+6*FIVE))

    def test_short_history_counts_only(self):
        bars = [Candle(i*HOUR,100,102,99,100,1,1e6) for i in range(72)]
        bars[-25].close = 103
        bars[-25].high = 104
        bars[-1].high = 104.2
        self.assertIsNone(daily_plan(bars[:24]))
        self.assertTrue(daily_plan(bars)['insufficient'])

    def test_daily_collection(self):
        db = database(':memory:')
        self.addCleanup(db.close)
        t = 528*HOUR
        bars = [Candle(i*HOUR,100,102,99,100,1,1e6) for i in range(528)]
        bars[-25].close = 103
        bars[-25].high = 104
        bars[-1].high = 104.2
        plan = daily_plan(bars)
        self.assertFalse(plan['wide'])
        bars[-1].high = 125
        self.assertTrue(daily_plan(bars)['wide'])
        books = {t:dict(plans={'X':plan,'Y':{'wide':True}})}
        for _ in range(2):
            observe_daily(db,books,t+600000)
        self.assertEqual(db.execute('SELECT symbol,phase FROM signals').fetchall(),[('X','daily')])

    def test_observe_independent_and_idempotent(self):
        db = database(':memory:')
        self.addCleanup(db.close)
        t = 100*HOUR
        def bar(ts): return Candle(ts,100,102,99,100,1,10)
        client = SimpleNamespace(klines=lambda *a,**k:[bar(t+i*FIVE) for i in range(6)])
        batch = [('X',[bar(t-HOUR)],[bar(t-4*HOUR)],'RW',
                  SimpleNamespace(state='neutral',penalties=0),.1)]
        sig = SimpleNamespace(symbol='X',entry_ref=100,stop=105,tp1=94,tp2=88,
                              setup='A',grade='A',atr4=2,rr=2.4)
        with patch('shadow.detect_setup_a',return_value=sig), patch('shadow.grade_signal',return_value='A'):
            for x in (t,t+6*FIVE,t+6*FIVE):
                observe(db,client,x,batch)
        self.assertEqual(db.execute('select count(*) from signals').fetchone()[0],2)
        self.assertEqual(db.execute('select sum(errors) from coverage').fetchone()[0],0)

    def test_dedup_and_maturity(self):
        db = database(':memory:')
        self.addCleanup(db.close)
        sig = SimpleNamespace(symbol='X',entry_ref=100,stop=105,tp1=94,tp2=88,
                              setup='A',grade='A',atr4=2,rr=2.4)
        t = 100*HOUR
        for _ in range(2):
            record(db,t,sig)
        self.assertEqual(db.execute('select count(*) from signals').fetchone()[0],1)
        bars = [Candle(t+i*FIVE,100,101,99,100,1,10) for i in range(864)]
        events = [(t+i*8*HOUR,0.) for i in range(10)]
        self.assertIsNone(settle(sig,t,bars[:-1],events))
        self.assertIsNone(settle(sig,t,bars,events[:-1]))
        sig.direction = 'short'
        self.assertLess(settle(sig,t,bars,events)['r'],0)
