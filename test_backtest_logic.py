"""Offline tests for backtest/engine logic found in the Dec 2026 audit."""
from models import Candle, Signal
from config import Config
from engine import detect_setup_a
from backtest import _slice_4h, btc_upto, simulate, apply_cooldown_and_simulate, risk_stats, FEE
from data import HOUR
from test_setup_synthetic import make_4h_uptrend, make_4h_pullback


def test_rs_uses_btc_at_same_time():
    # BTC history starts 30 days before the coin's; slicing by time must line up.
    btc = [Candle(i * 4 * HOUR, 1, 1, 1, 1, 1, 1) for i in range(400)]
    coin = [Candle((180 + i) * 4 * HOUR, 1, 1, 1, 1, 1, 1) for i in range(220)]
    t = coin[150].ts + 4 * HOUR
    p4 = _slice_4h(coin, t)
    assert btc_upto(btc, t)[-1].ts == coin[p4].ts  # what backtest.run now passes to rs_flag
    assert btc[:p4 + 1][-1].ts != coin[p4].ts      # the old index-based slice was 180 bars stale


def test_sweep_two_bars_before_reclaim():
    # Sweep on bar -3, one inside bar, then the reclaim: allowed by reclaim_max_bars=2.
    cs = []
    for i in range(27):
        o = 115.0 - i * (1.2 / 28); c = o - 0.05
        cs.append(Candle(1_000_000 + (480 + i) * HOUR, o, max(o, c) + 0.15, min(o, c) - 0.15, c, 1000, 1000 * c))
    nxt = lambda k: 1_000_000 + (480 + 27 + k) * HOUR
    cs.append(Candle(nxt(0), 113.75, 113.8, 113.0, 113.7, 1000, 1000 * 113.7))   # sweep
    cs.append(Candle(nxt(1), 113.7, 113.85, 113.6, 113.8, 1000, 1000 * 113.8))   # inside bar
    cs.append(Candle(nxt(2), 113.8, 114.3, 113.75, 114.2, 2000, 2000 * 114.2))   # reclaim
    sig = detect_setup_a("T", cs, make_4h_uptrend() + make_4h_pullback(), Config(), "long")
    assert sig is not None and abs(sig.stop - (113.0 - max(0.35 * sig.atr1, 0.0015 * 114.2))) < 1e-9


def _bars(prices, start=0):
    return [Candle(start + k * HOUR, p, p + 0.2, p - 0.2, p, 1, 1) for k, p in enumerate(prices)]


def _sig(direction, ts, entry=100.0, setup="A"):
    if direction == "long":
        return Signal("X", "long", setup, "A", entry, entry, entry, 98.0, 102.4, 105.0, 2.5,
                      "", "", "", "", "", ts, 1.0, 1.0)
    return Signal("X", "short", setup, "A", entry, entry, entry, 102.0, 97.6, 95.0, 2.5,
                  "", "", "", "", "", ts, 1.0, 1.0)


def test_costs_fees_on_every_fill_and_funding():
    c1 = _bars([100.0] * 10)                       # flat: time exit at 100 after 72h cap (here 9 bars)
    fund = [(c1[0].ts + 3 * HOUR, 0.001), (c1[0].ts + 7 * HOUR, 0.001)]
    lt = simulate(c1, 0, _sig("long", c1[0].ts + HOUR), fund)
    st = simulate(c1, 0, _sig("short", c1[0].ts + HOUR), fund)
    assert lt["funding_r"] < 0 < st["funding_r"]   # longs pay positive funding, shorts receive it
    entry = 100.0 * 1.0005                         # next-bar open plus slippage
    assert abs(lt["fees_r"] - FEE * (entry + 100.0) / (entry - 98.0)) < 1e-9
    assert abs(lt["funding_r"] - (-0.002 * entry / (entry - 98.0))) < 1e-9


def test_cooldown_blocks_repeat_alerts():
    c1 = _bars([100.0] * 120)
    cfg = Config()
    g = [("X", 1, _sig("long", c1[1].ts + HOUR)), ("X", 3, _sig("long", c1[3].ts + HOUR)),
         ("X", 20, _sig("long", c1[20].ts + HOUR))]
    trades = apply_cooldown_and_simulate(g, {"X": c1}, {"X": []}, cfg)
    assert len(trades) == 2                        # bar 3 is inside the 6h cooldown at the same price


def test_reclaim_close_setting():
    from test_setup_synthetic import make_1h_setup_a
    c4 = make_4h_uptrend() + make_4h_pullback()
    c1 = make_1h_setup_a()
    last = c1[-1]                                   # range 113.5-114.65; close 114.2 is 61% up
    c1[-1] = Candle(last.ts, last.open, 114.65, 113.5, 114.2, 2000, 2000 * 114.2)
    strict = Config(); strict.reclaim_close_top_pct = 0.30   # top 30% only
    assert detect_setup_a("T", c1, c4, strict, "long") is None
    assert detect_setup_a("T", c1, c4, Config(), "long") is not None   # default: top 70%


def test_direction_switches_and_bool_settings():
    from backtest import _parse_cfg
    assert Config().trade_longs is False and Config().trade_shorts is True
    assert _parse_cfg(["trade_longs=true"]).trade_longs is True
    assert _parse_cfg(["trade_longs=False"]).trade_longs is False


def test_risk_stats():
    H = HOUR
    tr = [{"r": 1.0, "entry_ts": 0, "exit_ts": 5 * H}, {"r": -1.0, "entry_ts": 1 * H, "exit_ts": 6 * H},
          {"r": -1.0, "entry_ts": 2 * H, "exit_ts": 7 * H}, {"r": 2.0, "entry_ts": 8 * H, "exit_ts": 9 * H}]
    rs = risk_stats(tr)
    assert rs == {"max_drawdown_r": 2.0, "max_losing_streak": 2, "max_open": 3}


def test_telegram_settings_accept_both_names():
    import live
    assert live.telegram_settings({"TELEGRAM_BOT_TOKEN": "t", "TELEGRAM_CHAT_ID": "1"}) == ("t", "1", "1")
    assert live.telegram_settings({"TG_TOKEN": "t", "TG_ALERTS": "1", "TG_WATCH": "2"}) == ("t", "1", "2")
    try:
        live.telegram_settings({})
        assert False, "missing settings should stop the bot"
    except SystemExit:
        pass


if __name__ == "__main__":
    test_rs_uses_btc_at_same_time()
    test_sweep_two_bars_before_reclaim()
    test_costs_fees_on_every_fill_and_funding()
    test_cooldown_blocks_repeat_alerts()
    test_reclaim_close_setting()
    test_direction_switches_and_bool_settings()
    test_risk_stats()
    test_telegram_settings_accept_both_names()
    print("test_backtest_logic: PASS")
