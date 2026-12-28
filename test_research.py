"""Small regression checks for offline experiments, no cache required."""
import unittest
from tempfile import TemporaryDirectory
from pathlib import Path
from dataclasses import replace
from types import SimpleNamespace

import backtest as bt
from data import DAY, HOUR
from engine import detect_setup_b
from models import Candle
from research import CFG, admission, prior_map
from research_report import swing_stop, summarise, scenarios
from research_controls import control_signal
from test_backtest_logic import _bars, _sig
from test_setup_synthetic import mirror


class ResearchTests(unittest.TestCase):
    def test_missing_baseline(self):
        with TemporaryDirectory() as folder:
            p = Path(folder)/"empty.jsonl"
            p.touch()
            with self.assertRaisesRegex(ValueError, "baseline"):
                next(scenarios(p))

    def test_independent_admission(self):
        reg = SimpleNamespace(allow_short=True, require_rw_short=True)
        self.assertEqual(admission(16e6, True, reg, -.01), [])
        self.assertEqual(admission(16e6, True, reg, -.02), ["floor_10m","no_weekend_premium"])
        self.assertEqual(admission(14e6, False, reg, -.03), ["floor_10m"])
        self.assertEqual(admission(16e6, False, reg, -.015), ["no_rw","rw_1pct"])
        self.assertEqual(admission(15e6, False, reg, -.02), ["base"])

    def test_concurrent_breakout(self):
        # A valid hourly break becomes part of its own map at the 4H close.
        four = [Candle(i*4*HOUR,99,100,98,98.5+(i%2),10,1000) for i in range(40)]
        four += [Candle(i*4*HOUR,100,100.5,99.5,100,10,1000) for i in range(40,60)]
        t=61*4*HOUR
        one=[Candle(t-i*HOUR,100,100.5,99.5,100,10,1000) for i in range(30,0,-1)]
        one[-1]=Candle(t-HOUR,100,101.1,99.9,101,30,3030)
        four.append(Candle(t-4*HOUR,100,101.1,99.5,101,60,6030))
        for direction,bars,h in [("long",four,one),("short",mirror(four),mirror(one))]:
            self.assertIsNone(detect_setup_b("X",h,bars,CFG,direction))
            self.assertEqual(prior_map(bars,60,t),bars[:-1])
            self.assertEqual(prior_map(bars,60,t+HOUR),bars)
            self.assertIsNotNone(detect_setup_b("X",h,prior_map(bars,60,t),CFG,direction))

    def test_exit_policy(self):
        sig=_sig("short",0)
        bars=_bars([100,100,97,99,100,101])
        bars[1].low=97
        original=bt.simulate(bars,0,sig)
        held=bt.simulate(bars,0,sig,move_to_entry=False)
        self.assertTrue(original["stopped"])
        self.assertFalse(held["stopped"])
        self.assertLess(held["r"],original["r"])
        self.assertEqual(bt.simulate(bars,0,sig,fee=2*bt.FEE)["fees_r"],2*original["fees_r"])
        self.assertEqual(bt.simulate(bars,0,sig,max_bars=2)["exit_ts"],3*HOUR)
        self.assertLess(bt.simulate(bars,0,sig,partial=.25)["r"],original["r"])
        self.assertEqual(bt.simulate(bars,0,sig),original)

    def test_partial_funding(self):
        bars=_bars([100,100,97,97])
        bars[1].low=97
        s=_sig("short",0)
        half=bt.simulate(bars,0,s,[(3*HOUR,.001)])
        quarter=bt.simulate(bars,0,s,[(3*HOUR,.001)],partial=.25)
        self.assertAlmostEqual(quarter["funding_r"],1.5*half["funding_r"])

    def test_trail_only_closed_bars(self):
        bars=_bars([97,98,100,98,97,150])
        self.assertEqual(swing_stop(bars,5,105,False),100.2)
        self.assertEqual(swing_stop(bars,5,99,False),99)
        self.assertEqual(swing_stop(bars,4,105,False),105)

    def test_matched_control(self):
        sig=_sig("short",0)
        control=control_signal(sig,"Y",HOUR,5)
        self.assertEqual(control.symbol,"Y")
        self.assertAlmostEqual(control.stop/control.entry_ref,1.02)
        self.assertAlmostEqual(control.tp2/control.entry_ref,.95)
        self.assertEqual(sig.symbol,"X")

    def test_one_day_cannot_win_screen(self):
        def make(i,r):
            return {"signal":replace(_sig("short",i*DAY),symbol=str(i)), "r":r,
                    "entry_ts":i*DAY,"exit_ts":i*DAY+HOUR}
        ref=[make(i,-.1) for i in range(40)]
        alt=[make(i,.1 if i else 10) for i in range(40)]
        self.assertTrue(summarise("x",alt,ref,0,40*DAY)["passed"])
        alt=[make(i,-.11 if i else 10) for i in range(40)]
        self.assertFalse(summarise("x",alt,ref,0,40*DAY)["passed"])


if __name__ == "__main__":
    unittest.main()
