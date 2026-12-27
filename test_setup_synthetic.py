from models import Candle
from config import Config
from engine import detect_setup_a, detect_setup_b

def make_4h_uptrend(n=60, start=100, end=115, base_vol=1000):
    candles = []
    step = (end - start) / n
    price = start
    for i in range(n):
        o, c = price, price + step
        h = max(o, c) + 0.5
        l = min(o, c) - 0.5
        ts = 1_000_000 + i * 14_400_000
        candles.append(Candle(ts, o, h, l, c, base_vol, base_vol * c))
        price = c
    return candles

def make_4h_pullback(n=6, start=115, end=114, base_vol=1000):
    candles = []
    step = (end - start) / n
    price = start
    for i in range(n):
        o, c = price, price + step
        h = max(o, c) + 0.3
        l = min(o, c) - 0.3
        ts = 1_000_000 + (60 + i) * 14_400_000
        candles.append(Candle(ts, o, h, l, c, base_vol, base_vol * c))
        price = c
    return candles

def make_1h_setup_a():
    candles = []
    for i in range(28):
        o = 115.0 - i * (1.2 / 28)
        c = o - 0.05
        h = max(o, c) + 0.15
        l = min(o, c) - 0.15
        ts = 1_000_000 + (80 * 6 + i) * 3_600_000
        candles.append(Candle(ts, o, h, l, c, 1000, 1000 * c))
    o, h, l, c = 113.75, 113.8, 113.0, 113.7
    candles.append(Candle(1_000_000 + (80 * 6 + 28) * 3_600_000,
                          o, h, l, c, 1000, 1000 * c))
    o, h, l, c = 113.7, 114.3, 113.5, 114.2
    candles.append(Candle(1_000_000 + (80 * 6 + 29) * 3_600_000,
                          o, h, l, c, 2000, 2000 * c))
    return candles

def flip(cs):
    return [Candle(c.ts, -c.open, -c.low, -c.high, -c.close, c.volume, c.turnover)
            for c in cs]

def test_a_long():
    cfg = Config()
    c4 = make_4h_uptrend() + make_4h_pullback()
    c1 = make_1h_setup_a()
    sig = detect_setup_a("TESTUSDT", c1, c4, cfg, "long")
    assert sig is not None, "Setup A long should fire"
    assert sig.direction == "long"
    assert sig.stop < sig.entry_ref < sig.tp1 < sig.tp2
    assert sig.rr >= 2.0, f"RR {sig.rr} < 2.0"

def test_a_short():
    cfg = Config()
    c4 = make_4h_uptrend() + make_4h_pullback()
    c1 = make_1h_setup_a()
    sig = detect_setup_a("TESTUSDT", flip(c1), flip(c4), cfg, "short")
    assert sig is not None, "Setup A short should fire"
    assert sig.direction == "short"
    assert sig.stop > sig.entry_ref > sig.tp1 > sig.tp2

def mirror(cs, k=230.0):
    """Mirror image with positive prices: an uptrend becomes a real downtrend."""
    return [Candle(c.ts, k - c.open, k - c.low, k - c.high, k - c.close, c.volume, c.turnover)
            for c in cs]

def test_a_short_real_prices():
    # Real (positive) downtrend data, as the backtest and live scanner pass it.
    cfg = Config()
    c4 = mirror(make_4h_uptrend() + make_4h_pullback())
    c1 = mirror(make_1h_setup_a())
    sig = detect_setup_a("TESTUSDT", c1, c4, cfg, "short")
    assert sig is not None, "Setup A short should fire on a real downtrend"
    assert sig.stop > sig.entry_ref > sig.tp1 > sig.tp2 > 0
    assert sig.entry_lo < sig.entry_ref < sig.entry_hi

def test_a_short_rejects_deep_bounce():
    # A bounce far deeper than the pullback limit must be rejected for shorts too.
    cfg = Config()
    cfg.pullback_max_drawdown_atr = 0.5
    c4 = mirror(make_4h_uptrend() + make_4h_pullback())
    c1 = mirror(make_1h_setup_a())
    assert detect_setup_a("TESTUSDT", c1, c4, cfg, "short") is None
    long_c4 = make_4h_uptrend() + make_4h_pullback()
    assert detect_setup_a("TESTUSDT", make_1h_setup_a(), long_c4, cfg, "long") is None

if __name__ == "__main__":
    test_a_long()
    test_a_short()
    test_a_short_real_prices()
    test_a_short_rejects_deep_bounce()
    print("test_setup_synthetic: PASS")
