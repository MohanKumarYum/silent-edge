"""Period 1 Bybit samples from the local cache. No network or cache required."""
import unittest
from types import SimpleNamespace

from config import Config
from engine import compute_regime, crowding_gate, liquidity_gate
from models import Snapshot


class RecordedGates(unittest.TestCase):
    def test_liquidity(self):
        # 2025-03-10 10:00 UTC. Last closed price, trailing turnover and latest
        # 4h OI in contracts, using the backtest conversion to USD.
        for sym, price, turnover, oi, launch, expected in (
            ("BRETTUSDT", .03177, 15682967.83, 214809790, 1714119444000, True),
            ("EIGENUSDT", 1.1924, 10112588.3531, 3989357, 1722915813000, False),
            ("FILUSDT", 2.909, 16898958.8192, 5951413.5, 1624950900000, True),
        ):
            with self.subTest(symbol=sym):
                snap = Snapshot(sym, price, price, turnover, 0, 480, oi, oi * price, launch)
                trace = []
                result = liquidity_gate(snap, Config(), False, 1741600800000, trace)
                self.assertEqual(result.passed, expected)
                if not expected:
                    self.assertEqual(trace[0][:4], ("turnover", turnover, ">=", 15_000_000))

    def test_crowding(self):
        # 1000BTTUSDT, three 8h settlements ending 2025-06-20 08:00 UTC.
        rates = [(1750348800000, -.00108423), (1750377600000, -.00106478),
                 (1750406400000, -.00150974)]
        oi = [(1750320000000, 2081995900), (1750334400000, 2045237600),
              (1750348800000, 1991586500), (1750363200000, 2242173300),
              (1750377600000, 2208821700), (1750392000000, 2186461100),
              (1750406400000, 2175912900)]
        short = crowding_gate("short", rates, oi, Config())
        self.assertFalse(short.passed)
        self.assertTrue(short.detail["sustained_low"])
        self.assertAlmostEqual(short.detail["oi_change"], 2175912900 / 2081995900 - 1)
        self.assertTrue(crowding_gate("long", rates, oi, Config()).passed)
        self.assertTrue(crowding_gate("short", rates[:2], oi[:-2], Config()).passed)

    def test_btc_regime(self):
        # Last 60 closed BTCUSDT bars at 2025-03-10 10:00 UTC, each timeframe.
        four = [
            80461.9, 83952.8, 84394.0, 84307.6, 85317.8, 84683.4, 84589.2, 84747.7,
            85440.1, 86024.4, 85830.9, 86213.7, 86055.0, 87416.7, 93517.4, 94259.7,
            92700.0, 92347.3, 92718.3, 90048.6, 85532.1, 86165.3, 83939.9, 83138.6,
            83900.0, 82950.0, 88183.9, 87260.1, 86829.0, 87579.7, 89776.5, 88306.1,
            89716.5, 90567.8, 91573.8, 91324.6, 91298.6, 90779.9, 88495.2, 89899.6,
            86952.3, 88324.2, 88946.6, 88439.9, 87792.8, 86758.5, 85869.9, 86165.6,
            85923.9, 86363.9, 86189.9, 86187.2, 86080.0, 85971.6, 84954.3, 83037.3,
            82545.7, 80692.3, 81994.3, 82272.0,
        ]
        daily = [
            92507.7, 94684.2, 94569.4, 94510.0, 94508.2, 96523.3, 100465.0, 99945.8,
            104048.8, 104520.0, 101310.7, 102258.7, 106133.3, 103670.4, 103862.4, 104800.1,
            104709.4, 102553.7, 102024.2, 101278.0, 103700.0, 104684.6, 102377.6, 100576.5,
            97645.7, 101294.8, 97706.0, 96568.5, 96500.0, 96440.6, 96406.8, 96428.6,
            97384.2, 95748.6, 97828.1, 96570.7, 97450.1, 97533.9, 96060.1, 95735.0,
            95618.8, 96616.4, 98246.7, 96198.4, 96554.4, 96262.6, 91478.2, 88665.3,
            84208.6, 84686.0, 84307.6, 86024.4, 94259.7, 86165.3, 87260.1, 90567.8,
            89899.6, 86758.5, 86187.2, 80692.3,
        ]
        def candles(values):
            return [SimpleNamespace(close=p) for p in values]
        regime = compute_regime(candles(four), candles(daily), Config())
        self.assertEqual((regime.trend_4h, regime.trend_1d, regime.state), ("down", "down", "bear"))
        self.assertAlmostEqual(regime.ret_3bar, 82272 / 82545.7 - 1)
        self.assertFalse(regime.allow_long)
        self.assertTrue(regime.allow_short)


if __name__ == "__main__":
    unittest.main()
