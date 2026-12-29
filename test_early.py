import unittest
from early import partial, label
from audit_fills import FIVE
from models import Candle
from data import HOUR


class EarlyTests(unittest.TestCase):
    def test_partial_ignores_later_high(self):
        bars = [Candle(i*FIVE,100,101,99,100,1,i) for i in range(300)]
        bars[294].high = 900
        b,total = partial(bars,294)
        self.assertEqual((b.ts,b.volume,b.high),(24*HOUR,6,101))
        self.assertEqual(total,sum(range(6,294)))
        self.assertEqual(partial(bars[:294],294),(b,total))
        self.assertEqual(partial(bars,297)[0].high,900)
        bars[250].ts += FIVE
        self.assertIsNone(partial(bars,294))

    def test_future_match(self):
        alerts = {'X':[3*HOUR,9*HOUR]}
        self.assertEqual(label(alerts,'X',2*HOUR,4*HOUR),60)
        self.assertIsNone(label(alerts,'X',3*HOUR,4*HOUR))
        self.assertIsNone(label(alerts,'Y',2*HOUR,4*HOUR))
