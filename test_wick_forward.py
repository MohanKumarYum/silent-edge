import unittest
from types import SimpleNamespace
from data import DAY, HOUR
from models import Candle
from wick_forward import measure, build, tag, outcome, collect, ready


class ForwardTests(unittest.TestCase):
    def setUp(self):
        self.day = 40*DAY
        self.rows = [Candle(self.day-i*HOUR,100,103,99,102,1,625000)
                     for i in range(721,0,-1)]
        self.book = build(self.day, {str(i):measure(self.day,self.rows) for i in range(10)})

    def test_window(self):
        rows = self.rows
        self.assertEqual(measure(self.day,rows)['wick'],.5)
        self.assertIsNone(measure(self.day,rows[1:]))
        self.assertIsNone(measure(self.day,rows[:5]+rows[4:5]+rows[6:]))
        self.assertIsNone(measure(self.day,rows[1:]+[Candle(self.day,1,9,1,1,0,0)]))

    def test_tags(self):
        self.assertEqual(tag(self.book,'0',self.day+HOUR)['group'],'high')
        self.assertEqual(tag(self.book,'0',self.day)['group'],'unknown')
        self.assertEqual(tag(self.book,'x',self.day+HOUR)['group'],'unknown')
        self.assertEqual(tag(None,'0',self.day+HOUR)['group'],'unknown')
        rows = self.book['rows'].copy()
        rows['0'] = dict(rows['0'],prior_turnover=14999999)
        self.assertEqual(tag(build(self.day,rows),'1',self.day+HOUR)['group'],'unknown')

    def test_public_collection(self):
        meta = [dict(symbol=str(i),quoteCoin='USDT',contractType='LinearPerpetual',
                     status='Trading') for i in range(10)]
        def candles(sym, interval, limit, start, end):
            self.assertEqual((interval,limit,start,end),(60,721,self.day-721*HOUR,self.day-1))
            return self.rows
        client = SimpleNamespace(instruments=lambda:meta,klines=candles)
        self.assertEqual(collect(client,self.day)['limits']['wick'],.5)
        client.klines = lambda *a,**k: []
        with self.assertRaises(ValueError):
            collect(client,self.day)

    def test_checkpoint(self):
        rows = [(None,i%10,i%8,None) for i in range(30)]
        self.assertTrue(ready(dict(high=rows,low=rows)))
        for short in (rows[:-1],rows[:7]*5,rows[::2]*2):
            self.assertFalse(ready(dict(high=rows,low=short)))

    def test_complete_only(self):
        sig = SimpleNamespace(symbol='X',direction='short',stop=105,tp1=96,tp2=92,
                              setup='A',grade='A',rr=2)
        bars = self.rows[-72:]
        t = bars[0].ts
        funding = [(t+i*8*HOUR,.0001) for i in range(10)]
        self.assertIsNone(outcome(sig,t,bars[:-1],funding))
        self.assertIsNone(outcome(sig,t,bars,funding[:-1]))
        self.assertIsNone(outcome(sig,t,bars,funding[:2]+funding[3:]))
        self.assertEqual(outcome(sig,t,bars,funding)['entry_ts'],t)


if __name__ == '__main__':
    unittest.main()
