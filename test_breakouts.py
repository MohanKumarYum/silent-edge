import unittest
from models import Candle
from data import HOUR
from breakout_study import aggregate, confirm, mark, setup, candidates


def bar(i, high=102, low=98, close=100):
    return Candle(i*HOUR,100,high,low,close,1,1e6)


class BreakoutTests(unittest.TestCase):
    def test_complete(self):
        bars = [bar(i) for i in range(9)]
        self.assertEqual([b.ts for b in aggregate(bars,4)], [0,4*HOUR])
        self.assertEqual(len(list(aggregate(bars[1:],4))),1)
        self.assertFalse(list(aggregate([bars[i] for i in (0,1,1,3)],4)))

    def test_timing(self):
        bars = [bar(i) for i in range(12)]
        self.assertIsNone(confirm(bars,4,4,1))
        bars[7] = bar(7,101,96,97)
        self.assertEqual(confirm(bars,4,4,1),8)
        self.assertIsNone(confirm(bars[:7],4,4,1))
        self.assertIsNone(confirm(bars,8,1,4))
        bars[8] = bar(8,101,94,95)
        self.assertEqual(confirm(bars,8,1,4),9)

    def test_strict(self):
        self.assertFalse(setup(bar(0),bar(1,103,99,102)))
        self.assertTrue(setup(bar(0),bar(1,103,99,103)))

    def test_later_gap(self):
        bars = [bar(i) for i in range(120)]
        bars[83] = bar(83,104,99,103)
        del bars[110]
        rows = list(candidates(bars,4,84*HOUR,85*HOUR))
        self.assertEqual(rows[0][:4],('long_4h',1,84*HOUR,84))

    def test_costs(self):
        bars = [bar(i) for i in range(24)]
        for side in (1,-1):
            gross,net,stress = mark(bars,side,[(0,.05)])
            self.assertEqual(gross,0)
            self.assertLess(stress,net)
            self.assertLess(net,0)
            self.assertAlmostEqual(mark(bars,side,[(24*HOUR,.001)])[1]-net,-side*.1)
