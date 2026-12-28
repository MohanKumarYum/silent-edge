"""Replay backtest trades on 5-minute candles to check the hourly simulation's fills.

The hourly simulation can't tell whether the stop or a target was hit first when one
hourly candle touches both; it assumes the stop (conservative). This replays every
trade inside the 5m data's date range with the same rules on 5m candles.

usage: python audit_fills.py <folder with SYMBOL.csv.gz 5m files> [months]
"""
import csv, gzip, os, sys
from datetime import datetime
from models import Candle
import backtest
from backtest import simulate, HOUR

FIVE = 5 * 60_000


def load_5m(folder, sym):
    path = os.path.join(folder, f"{sym}.csv.gz")
    if not os.path.exists(path):
        return None
    out = []
    with gzip.open(path, "rt") as f:
        for r in csv.DictReader(f):
            ts = int(datetime.fromisoformat(r["timestamp"]).timestamp() * 1000)
            out.append(Candle(ts, float(r["open"]), float(r["high"]), float(r["low"]),
                              float(r["close"]), float(r["volume"]), float(r["turnover"])))
    return out


def ambiguous(c1h_bars, sig, entry_ts, exit_ts):
    """Hourly bars inside the trade that touched both the stop and TP1."""
    n = 0
    for c in c1h_bars:
        if entry_ts <= c.ts < exit_ts:
            if sig.direction == "long" and c.low <= sig.stop and c.high >= sig.tp1:
                n += 1
            if sig.direction == "short" and c.high >= sig.stop and c.low <= sig.tp1:
                n += 1
    return n


def main():
    folder = sys.argv[1]
    months = int(sys.argv[2]) if len(sys.argv) > 2 else 9
    loaded = {}
    real_prepare = backtest.prepare
    def prepare_once(*a, **k):                 # load the cache once for run() and below
        if "r" not in loaded:
            loaded["r"] = real_prepare(*a, **k)
        return loaded["r"]
    backtest.prepare = prepare_once
    trades = backtest.run(months=months, offline=True) or []
    cache5, rows = {}, []
    syms, c1h_all, _, funding_all, _, _, _ = backtest.prepare(months, None, True)
    for tr in trades:
        sym, sig = tr["symbol"], tr["signal"]
        if sym not in cache5:
            cache5[sym] = load_5m(folder, sym)
        c5 = cache5[sym]
        if not c5 or not (c5[0].ts <= tr["entry_ts"] and tr["exit_ts"] <= c5[-1].ts + FIVE):
            continue
        idx = next((k for k, c in enumerate(c5) if c.ts == tr["entry_ts"]), None)
        if idx is None or idx == 0:
            continue
        r5 = simulate(c5, idx - 1, sig, funding_all.get(sym, []), max_bars=72 * 12, bar_ms=FIVE)
        if r5:
            rows.append((tr, r5, ambiguous(c1h_all[sym], sig, tr["entry_ts"], tr["exit_ts"])))
    if not rows:
        print("no trades inside the 5m data range"); return
    n = len(rows)
    h = sum(t["r"] for t, _, _ in rows); f = sum(r["r"] for _, r, _ in rows)
    amb = [x for x in rows if x[2] > 0]
    diff = [x for x in rows if abs(x[0]["r"] - x[1]["r"]) > 0.05]
    print(f"trades replayed on 5m: {n} of {len(trades)}")
    print(f"hourly sim: total {h:+.2f}R ({h/n:+.3f}R/trade) | 5m sim: total {f:+.2f}R ({f/n:+.3f}R/trade)")
    print(f"trades with an hourly bar touching stop and TP1: {len(amb)}")
    print(f"trades whose result changed by more than 0.05R: {len(diff)}")
    for t, r, a in diff[:20]:
        print(f"  {t['symbol']} {t['direction']} {datetime.utcfromtimestamp(t['entry_ts']/1000):%m-%d %H:%M} "
              f"hourly {t['r']:+.2f}R -> 5m {r['r']:+.2f}R (ambiguous bars {a})")


if __name__ == "__main__":
    main()
