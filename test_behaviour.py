"""Temporal alignment, cohort construction and independent exit-policy checks."""
import math
import unittest
from dataclasses import replace
from behaviour import completed, weekly_interval
from profiles import breakouts, cutoff, group, profile, returns, thresholds
from data import DAY, HOUR
from profile_stats import gap, within, resample_gap
from backtest import apply_cooldown_and_simulate
from config import Config
from test_backtest_logic import _bars, _sig


class BehaviourTests(unittest.TestCase):
    def setUp(self):
        self.day = 65*DAY
        self.bars = _bars([100+math.sin(i/9)+math.cos(i/7)+i*.01 for i in range(67*24)])
        self.oi = [(i*4*HOUR,1000+i) for i in range(67*6)]
        self.funding = [(i*8*HOUR,.0001) for i in range(67*3)]

    def snapshot(self, bars, oi, funding):
        r = returns(bars)
        return profile(self.day, bars, r, r, breakouts(bars), oi, funding, DAY)

    def test_no_future_input(self):
        past = [b for b in self.bars if b.ts < self.day]
        full = self.snapshot(self.bars,self.oi,self.funding)
        short = self.snapshot(past, [r for r in self.oi if r[0]<=self.day],
                              [r for r in self.funding if r[0]<=self.day])
        self.assertEqual(full,short)
        self.assertAlmostEqual(full["btc_corr"],1.)
        self.assertAlmostEqual(full["btc_beta"],1.)
        self.assertAlmostEqual(full["funding"],.0001)
        self.assertEqual(full["age_days"],64)

    def test_cutoff_precedes_trigger(self):
        self.assertEqual(cutoff(self.day),self.day-DAY)
        for h in range(1,25):
            self.assertEqual(cutoff(self.day+h*HOUR),self.day)

    def test_gap_and_missing_data_not_zero(self):
        bars = [b for b in self.bars if b.ts != self.day-9*DAY]
        p = self.snapshot(bars,[],[])
        self.assertIn("vol7",p)
        for k in ("vol30","efficiency","oi_move","funding","break_failure"):
            self.assertNotIn(k,p)
        self.assertEqual(group(p,{"vol30":.01},"vol30"),"unknown")
        self.assertEqual(group(p,{},"vol7"),"unknown")

    def test_breakout_label_waits_six_bars(self):
        bars = _bars([100]*24+[102]+[100]*6)
        self.assertFalse(breakouts(bars[:-1]))
        self.assertEqual(breakouts(bars),[(25*HOUR,True)])
        self.assertEqual(breakouts([replace(b,close=102) if i==30 else b
                                    for i,b in enumerate(bars)]),[(25*HOUR,False)])

    def test_median_from_contemporaneous_liquid_cohort(self):
        rows = {i:{"prior_turnover":15e6,"vol7":i} for i in range(10)}
        rows[10] = {"prior_turnover":1e6,"vol7":100}
        limits = thresholds({DAY:rows,2*DAY:{0:rows[0]}})
        self.assertEqual(limits[DAY]["vol7"],4.5)
        self.assertNotIn("vol7",limits[2*DAY])
        self.assertEqual(group(rows[4],limits[DAY],"vol7"),"low")
        self.assertEqual(group(rows[5],limits[DAY],"vol7"),"high")

    def test_per_signal_stop_and_boundary(self):
        bars = _bars([100,100,97,99,100,101])
        bars[1].low=97
        entries=[(s,0,replace(_sig("short",HOUR),symbol=s)) for s in ("X","Y")]
        trades=apply_cooldown_and_simulate(entries,{"X":bars,"Y":bars},{},Config(),
                                          simulation=lambda sig: {"move_to_entry":sig.symbol=="X"})
        self.assertTrue(trades[0]["stopped"])
        self.assertFalse(trades[1]["stopped"])
        self.assertEqual(completed(trades,6*HOUR),trades[:1])

    def test_contrasts_require_both_groups(self):
        a = dict(symbol="A",wick="high",net=2)
        b = dict(symbol="A",wick="low",net=-1)
        c = dict(symbol="B",wick="low",net=1)
        self.assertIsNone(gap([b,c],"wick"))
        self.assertEqual(gap([a,b,c],"wick"),2)
        self.assertEqual(within([a,b,c],"wick","symbol")["symbol_mean"],3)
        self.assertEqual(resample_gap([[a],[b,c]],"wick",[[0,0],[1,1],[0,1]]),(2,2))

    def test_block_interval_keeps_cluster(self):
        changes = {(HOUR,"X","A"):2.,(2*HOUR,"Y","A"):-2.}
        self.assertEqual(weekly_interval(changes,0,28*DAY),(0.,0.))


if __name__=="__main__":
    unittest.main()
