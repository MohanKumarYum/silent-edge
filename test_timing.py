import unittest
from types import SimpleNamespace
from models import Candle
from data import HOUR
from timing import replay


class TimingTests(unittest.TestCase):
    def setUp(self):
        self.sig = SimpleNamespace(ts=0, symbol="X", direction="short", setup="A",
                                    grade="A", stop=105, tp1=94, tp2=88, rr=2.4)
        self.bars = [Candle(i*HOUR,100,101,99,100,1,1) for i in range(72)]

    def run_delay(self, delay):
        return replay(self.bars,self.sig,[],HOUR,delay)

    def test_expired(self):
        self.bars[0].low = 93
        self.assertEqual(self.run_delay(60)['status'],'target')
        self.bars[0].high = 106
        self.assertEqual(self.run_delay(60)['status'],'both')
        self.bars[0].low = 99
        self.assertEqual(self.run_delay(60)['status'],'stop')
        self.assertEqual(self.run_delay(60)['net'],0)

    def test_fixed_deadline(self):
        self.assertEqual(self.run_delay(240)['exit'],72*HOUR)
        self.assertEqual(self.run_delay(0)['net'],self.run_delay(240)['net'])
        self.bars[1].open = 99
        self.assertLess(self.run_delay(60)['rr'],self.run_delay(0)['rr'])
        self.assertGreater(self.run_delay(60)['used'],0)

    def test_skip_gap(self):
        self.bars[1].open = 93
        self.assertEqual(self.run_delay(60)['status'],'target')
