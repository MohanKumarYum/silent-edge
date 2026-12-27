from models import Candle
from config import Config
from engine import detect_setup_a
from test_setup_synthetic import (make_4h_uptrend, make_4h_pullback,
                                  make_1h_setup_a)

def test_no_volume_expansion():
    cfg = Config()
    c4 = make_4h_uptrend() + make_4h_pullback()
    c1 = make_1h_setup_a()
    last = c1[-1]
    c1[-1] = Candle(last.ts, last.open, last.high, last.low, last.close,
                    1000, 1000 * last.close)
    assert detect_setup_a("TESTUSDT", c1, c4, cfg, "long") is None

def test_news_candle():
    cfg = Config()
    c4 = make_4h_uptrend() + make_4h_pullback()
    c1 = make_1h_setup_a()
    last = c1[-1]
    c1[-1] = Candle(last.ts, last.open, last.open + 5.0, last.open - 0.1,
                    last.open + 0.5, 3000, 3000 * last.close)
    assert detect_setup_a("TESTUSDT", c1, c4, cfg, "long") is None

def test_extended_price():
    cfg = Config()
    c4 = make_4h_uptrend() + make_4h_pullback()
    c1 = make_1h_setup_a()
    last = c1[-1]
    # Extended but small range so not caught by news-candle check
    c1[-1] = Candle(last.ts, 116.3, 117.1, 116.3, 117.0,
                    3000, 3000 * 117.0)
    assert detect_setup_a("TESTUSDT", c1, c4, cfg, "long") is None

def test_low_rr():
    cfg = Config()
    cfg.tp2_r = 1.0
    c4 = make_4h_uptrend() + make_4h_pullback()
    c1 = make_1h_setup_a()
    assert detect_setup_a("TESTUSDT", c1, c4, cfg, "long") is None

if __name__ == "__main__":
    test_no_volume_expansion()
    test_news_candle()
    test_extended_price()
    test_low_rr()
    print("test_setup_negative: PASS")
