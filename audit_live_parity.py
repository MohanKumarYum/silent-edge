"""Live vs backtest parity audit.

Replays the live scanner (live.Scanner.scan_once) hour by hour over recent cached data,
with a fake Bybit client that only serves what was known at each scan time, and compares
every alert with the backtest's signals (backtest.scan_signals) for the same bars.

Known gap: live requests 1h open interest; the cache only has 4h, so both sides use 4h.
Cooldown is switched off on both sides so signals can be compared one to one.

usage: python audit_live_parity.py [coins] [days]      (offline, uses bt_data/)
"""
import bisect
import json
import pickle
import sys
from datetime import datetime, timezone

import backtest
import live
from config import Config
from data import HOUR, DAY
from db import DB
from models import Candle


class ReplayClient:
    """Answers the BybitClient calls live.py makes, as of time self.T."""

    def __init__(self, data, symbols):
        _, self.c1h, self.c4h, self.fund, self.oi, self.meta, _ = data
        self.symbols = symbols
        self.T = 0
        self.ts1 = {s: [c.ts for c in v] for s, v in self.c1h.items()}
        self.ts4 = {s: [c.ts for c in v] for s, v in self.c4h.items()}
        self.tsf = {s: [r[0] for r in v] for s, v in self.fund.items()}
        self.tso = {s: [r[0] for r in v] for s, v in self.oi.items()}

    def instruments(self, status=None):
        return [dict(self.meta.get(s, {}), symbol=s) for s in self.symbols]

    def tickers(self):
        out = []
        for s in self.symbols:
            k = bisect.bisect_right(self.ts1.get(s, []), self.T - HOUR)   # closed bars
            if k < 24:
                continue
            bars = self.c1h[s][:k]
            price = bars[-1].close
            j = bisect.bisect_right(self.tso.get(s, []), self.T)
            oi = self.oi[s][j - 1][1] if j else 0.0
            out.append({"symbol": s, "lastPrice": price, "markPrice": price,
                        "turnover24h": sum(c.turnover for c in bars[-24:]),
                        "fundingRate": 0.0, "openInterest": oi,
                        "openInterestValue": oi * price})
        return out

    def klines(self, symbol, interval, limit=200, start=None, end=None):
        if interval == "D":
            return self._daily(symbol, limit)
        series, ts = (self.c1h, self.ts1) if int(interval) == 60 else (self.c4h, self.ts4)
        k = bisect.bisect_right(ts.get(symbol, []), self.T)   # includes the forming bar
        return series[symbol][max(0, k - limit):k]

    def _daily(self, symbol, limit):
        k = bisect.bisect_right(self.ts1[symbol], self.T)
        days = {}
        for c in self.c1h[symbol][:k]:
            d = (c.ts // DAY) * DAY
            if d not in days:
                days[d] = [c.open, c.high, c.low, c.close, c.volume, c.turnover]
            else:
                r = days[d]
                r[1], r[2], r[3] = max(r[1], c.high), min(r[2], c.low), c.close
                r[4] += c.volume
                r[5] += c.turnover
        return [Candle(d, *days[d]) for d in sorted(days)][-limit:]

    def funding_history(self, symbol, limit=200, end=None):
        k = bisect.bisect_right(self.tsf.get(symbol, []), self.T)
        return self.fund[symbol][max(0, k - limit):k]

    def open_interest(self, symbol, interval="1h", limit=200, end=None):
        k = bisect.bisect_right(self.tso.get(symbol, []), self.T)
        return self.oi[symbol][max(0, k - limit):k]


class FakeTelegram:
    def send_alert(self, text, sid):
        pass

    def send_watch(self, text):
        pass


def liquid_symbols(n):
    meta = json.load(open("bt_data/_instruments.json"))

    def score(s):
        try:
            return sum(c.turnover for c in pickle.load(open(f"bt_data/{s}_60.pkl", "rb"))[-24 * 30:])
        except Exception:
            return 0.0
    return sorted(meta, key=score, reverse=True)[:n]


def main():
    n_coins = int(sys.argv[1]) if len(sys.argv) > 1 else 40
    days = int(sys.argv[2]) if len(sys.argv) > 2 else 30
    cfg = Config()
    syms = sorted(set(liquid_symbols(n_coins)) | {"BTCUSDT"})
    data = backtest.prepare(months=max(2, days // 30 + 1), symbols=syms, offline=True)
    end = max(c.ts for c in data[1]["BTCUSDT"]) + HOUR
    start = end - days * DAY

    # backtest side (before cooldown)
    gated, _ = backtest.scan_signals(data, cfg, start, end)
    bt = {(s, g.ts, g.direction, g.setup): g for s, _, g in gated}

    # live side
    client = ReplayClient(data, syms)
    scanner = live.Scanner(cfg, client, DB(":memory:"), FakeTelegram())
    scanner._cooldown_ok = lambda *a, **k: True
    alerts = {}

    def capture(sig, gates, snapshot):
        alerts[(sig.symbol, sig.ts, sig.direction, sig.setup)] = sig
        return len(alerts)
    scanner._db_insert_signal = capture
    scanner._db_set_cooldown = lambda *a, **k: None
    scanner._db_mark_alert_sent = lambda *a, **k: None

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime.fromtimestamp(client.T / 1000, tz=tz or timezone.utc)
    live.datetime = Clock
    live.now_ms = lambda: client.T
    live.print = lambda *a, **k: None          # silence [ALERT] lines during replay
    T = start - start % HOUR
    while T <= end:
        if T >= start:
            client.T = T
            scanner.scan_once()
        T += HOUR
    del live.print

    only_bt = sorted(set(bt) - set(alerts))
    only_live = sorted(set(alerts) - set(bt))
    fields = ("entry_ref", "stop", "tp1", "tp2", "grade", "rs_flag", "crowd_state")
    diff = [k for k in set(bt) & set(alerts)
            if any((round(getattr(bt[k], f), 8) if isinstance(getattr(bt[k], f), float) else getattr(bt[k], f)) !=
                   (round(getattr(alerts[k], f), 8) if isinstance(getattr(alerts[k], f), float) else getattr(alerts[k], f))
                   for f in fields)]
    fmt = lambda k: f"{k[0]} {datetime.fromtimestamp(k[1] / 1000, tz=timezone.utc):%Y-%m-%d %H:%M} {k[2]} {k[3]}"
    print(f"{len(syms)} coins, {days} days: backtest {len(bt)} signals, live replay {len(alerts)} alerts")
    for k in only_bt[:10]:
        print("  backtest only:", fmt(k))
    for k in only_live[:10]:
        print("  live only:    ", fmt(k))
    for k in diff[:10]:
        print("  different:    ", fmt(k), {f: (getattr(bt[k], f), getattr(alerts[k], f)) for f in fields
                                           if getattr(bt[k], f) != getattr(alerts[k], f)})
    bad = len(only_bt) + len(only_live) + len(diff)
    print("live parity audit:", "PASS" if not bad else f"FAIL ({bad} differences)")
    return bad


if __name__ == "__main__":
    sys.exit(1 if main() else 0)
