from indicators import ema, sma, atr, zscore, percentile_rank, median

def test_ema():
    out = ema([1, 2, 3, 4, 5], 3)
    assert len(out) == 5 and out[0] == 1 and out[-1] > out[0]

def test_sma():
    out = sma([1, 2, 3, 4, 5], 3)
    assert out[0] is None and out[1] is None
    assert out[2] == 2.0 and out[-1] == 4.0

def test_atr_handcomputed():
    h = [10, 11, 12]; l = [9, 10, 11]; c = [9.5, 10.5, 11.5]
    out = atr(h, l, c, period=2)
    assert abs(out[1] - 1.25) < 1e-9
    assert abs(out[2] - 1.375) < 1e-9

def test_zscore():
    assert abs(zscore([1, 2, 3, 4, 5]) - 1.414) < 0.01

def test_percentile():
    vals = list(range(1, 11))
    assert percentile_rank(vals, 5) == 0.5
    assert percentile_rank(vals, 10) == 1.0

def test_median():
    assert median([1, 2, 3, 4, 5]) == 3
    assert median([]) == 0.0

if __name__ == "__main__":
    for f in [test_ema, test_sma, test_atr_handcomputed, test_zscore,
              test_percentile, test_median]:
        f()
    print("test_indicators: PASS")
