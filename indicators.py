import statistics

def ema(values, period):
    if not values:
        return []
    k = 2.0 / (period + 1)
    out = [0.0] * len(values)
    e = values[0]
    for i, v in enumerate(values):
        e = v * k + e * (1 - k)
        out[i] = e
    return out

def sma(values, period):
    out = [None] * len(values)
    s = 0.0
    for i, v in enumerate(values):
        s += v
        if i >= period:
            s -= values[i - period]
        if i >= period - 1:
            out[i] = s / period
    return out

def true_range(highs, lows, closes):
    trs = [0.0] * len(closes)
    for i in range(len(closes)):
        if i == 0:
            trs[i] = highs[i] - lows[i]
        else:
            trs[i] = max(highs[i] - lows[i],
                         abs(highs[i] - closes[i - 1]),
                         abs(lows[i] - closes[i - 1]))
    return trs

def atr(highs, lows, closes, period=14):
    trs = true_range(highs, lows, closes)
    out = [None] * len(closes)
    if len(trs) < period:
        return out
    out[period - 1] = sum(trs[:period]) / period
    for i in range(period, len(trs)):
        out[i] = (out[i - 1] * (period - 1) + trs[i]) / period
    return out

def bb_width(closes, period=20, mult=2.0):
    mid = sma(closes, period)
    out = [None] * len(closes)
    for i in range(period - 1, len(closes)):
        window = closes[i - period + 1 : i + 1]
        m = mid[i]
        if m:
            sd = statistics.pstdev(window)
            out[i] = (2 * mult * sd) / abs(m)   # abs(): shorts use flipped negative prices
    return out

def zscore(series):
    if len(series) < 2:
        return 0.0
    m = sum(series) / len(series)
    sd = statistics.pstdev(series)
    if sd == 0:
        return 0.0
    return (series[-1] - m) / sd

def percentile_rank(values, value):
    if not values:
        return 0.5
    return sum(1 for v in values if v <= value) / len(values)

def median(values):
    if not values:
        return 0.0
    return statistics.median(values)
