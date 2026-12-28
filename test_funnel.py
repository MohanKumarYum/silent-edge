import csv
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from backtest import apply_cooldown_and_simulate
from data import HOUR
from funnel import Funnel, Replay, distance, movement
from funnel_report import report
from test_backtest_logic import _bars, _sig
from config import Config
from engine import detect_setup_a
from test_setup_synthetic import make_4h_uptrend, make_4h_pullback, make_1h_setup_a


class FunnelTest(unittest.TestCase):
    def test_trace_does_not_change_detector(self):
        h = make_1h_setup_a()
        four = make_4h_uptrend() + make_4h_pullback()
        args = ('X', h, four, Config(), 'long')
        events = []
        self.assertEqual(detect_setup_a(*args), detect_setup_a(*args, trace=events))
        h[-1].volume = 0
        self.assertIsNone(detect_setup_a(*args, trace=events))
        self.assertEqual(events[-1][:4], ('volume', 0, '>=', 1.8))


    def test_replay_one_check_only(self):
        one = make_1h_setup_a()
        four = make_4h_uptrend() + make_4h_pullback()
        one[-1].volume = 1700
        args = ("X", one, four, Config(), "long")
        failures = []
        self.assertIsNone(detect_setup_a(*args, trace=failures))
        self.assertAlmostEqual(distance(failures[0])[-1], 1/18)
        self.assertIsNotNone(detect_setup_a(*args, trace=Replay("volume")))
        self.assertIsNone(detect_setup_a(*args, trace=Replay("news_range")))
        self.assertIsNone(detect_setup_a(*args))

    def test_horizon_and_split_end(self):
        bars = _bars([100] * 24 + [103] + [96] * 48)
        self.assertEqual(movement(bars, 0, 24*HOUR, 1, "long"), ("", 23, "", "", ""))
        self.assertEqual(movement(bars, 0, 73*HOUR, 1, "long")[:2], (24, 72))
        self.assertEqual(movement(bars, 0, 73*HOUR, 1, "short")[:2], (25, 72))
        self.assertEqual(distance(("zero", 1, ">", 0))[-1], "")

    def test_ledger_and_reports(self):
        bars = _bars([100]*110 + [96]*80)
        data = (["X"], {"X": bars}, {}, {"X": []}, {}, {}, 0)
        cfg = Config()
        signals = []
        with TemporaryDirectory() as root:
            with Funnel(1, data, cfg, 190*HOUR, root) as f:
                f.below("X", HOUR, 1, 10)
                for i in (105, 106, 112):
                    t = (i+1)*HOUR
                    f.start("X", i, t, 2e7)
                    f.ctx = (*f.base, "long", "chop", "up", "down", 0, 0)
                    sig = _sig("long", t)
                    sig.atr4 = 1
                    f.setups([], [], sig, [], [], "NONE")
                    signals.append(("X", i, sig))
                f.ctx = (*f.base, "short", "chop", "up", "down", 0, 0)
                f.reject("regime", ("allowed", 0, "==", 1))
                f.finish(signals, apply_cooldown_and_simulate)
            report(root)
            with (Path(root)/"period1.csv").open() as file:
                rows = list(csv.DictReader(file))
            self.assertEqual(len(rows), 4)
            self.assertTrue(all(None not in r and None not in r.values() for r in rows))
            self.assertEqual([r["check"] for r in rows if r["stage"] == "cooldown"],
                             ["move_atr", "post_loss_hours"])
            self.assertEqual([r["exit"] for r in rows if r["stage"] == "trade"], ["stop"])


if __name__ == '__main__':
    unittest.main()
