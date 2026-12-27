import truststore
truststore.inject_into_ssl()

import time
import requests
from models import Candle, Snapshot

BASE = "https://api.bybit.com"

class BybitClient:
    def __init__(self, timeout=10, min_interval=0.06):
        self.s = requests.Session()
        self.timeout = timeout
        self._last = 0.0
        self._min_interval = min_interval

    def _get(self, path, params):
        dt = time.time() - self._last
        if dt < self._min_interval:
            time.sleep(self._min_interval - dt)
        self._last = time.time()
        for attempt in range(4):
            try:
                r = self.s.get(BASE + path, params=params, timeout=self.timeout)
                r.raise_for_status()
                j = r.json()
                if j.get("retCode") != 0:
                    raise RuntimeError(f"bybit {j.get('retCode')}: {j.get('retMsg')}")
                return j["result"]
            except Exception:
                if attempt == 3:
                    raise
                time.sleep(1.5 ** attempt)

    def instruments(self, status=None):
        out, cursor = [], None
        while True:
            p = {"category": "linear", "limit": 1000}
            if status:
                p["status"] = status
            if cursor:
                p["cursor"] = cursor
            res = self._get("/v5/market/instruments-info", p)
            out.extend(res.get("list", []))
            cursor = res.get("nextPageCursor")
            if not cursor:
                break
        return out

    def tickers(self):
        return self._get("/v5/market/tickers", {"category": "linear"}).get("list", [])

    def klines(self, symbol, interval, limit=200, start=None, end=None):
        p = {"category": "linear", "symbol": symbol,
             "interval": str(interval), "limit": limit}
        if start:
            p["start"] = start
        if end:
            p["end"] = end
        rows = self._get("/v5/market/kline", p).get("list", [])
        rows.reverse()
        return [Candle(int(r[0]), float(r[1]), float(r[2]), float(r[3]),
                       float(r[4]), float(r[5]), float(r[6])) for r in rows]

    def funding_history(self, symbol, limit=200, end=None):
        p = {"category": "linear", "symbol": symbol, "limit": limit}
        if end:
            p["endTime"] = end
        rows = self._get("/v5/market/funding/history", p).get("list", [])
        rows.reverse()
        return [(int(r["fundingRateTimestamp"]), float(r["fundingRate"])) for r in rows]

    def open_interest(self, symbol, interval="1h", limit=200, end=None):
        p = {"category": "linear", "symbol": symbol,
             "intervalTime": interval, "limit": limit}
        if end:
            p["endTime"] = end
        rows = self._get("/v5/market/open-interest", p).get("list", [])
        rows.reverse()
        return [(int(r["timestamp"]), float(r["openInterest"])) for r in rows]

    def spot_turnover24h(self, symbol_base):
        try:
            res = self._get("/v5/market/tickers",
                            {"category": "spot", "symbol": symbol_base + "USDT"})
            lst = res.get("list", [])
            if lst:
                return float(lst[0].get("turnover24h", 0.0))
        except Exception:
            pass
        return 0.0
