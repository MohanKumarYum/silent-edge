import unittest
from data import HOUR, DAY
from models import Candle
from reversal_context import features, failures


class ContextTests(unittest.TestCase):
    def test_count_ignores_future_and_stop(self):
        bars = [Candle(i*HOUR,100,102,99,100,1,1e6) for i in range(72)]
        bars[47].high = 105
        bars[47].close = 104
        bars[71].high = 130
        self.assertEqual(list(failures(bars)),[3*DAY])
        bars[71].high = 105
        self.assertFalse(list(failures(bars)))

    def test_point_in_time(self):
        t = 4*DAY
        flags = features(t,5,-.01,-.04,[(t,.002),(t+HOUR,-.003)],
                         [(t-DAY,10),(t,11),(t+HOUR,2)],'high')
        self.assertTrue(all(flags.values()))
        flags = features(t,4,.01,0,[(t-DAY,.01)],[(t,10)],'unknown')
        self.assertFalse(any(flags.values()))
