"""Offline tests for data.Cache using a fake Bybit client (no network)."""
import shutil
import tempfile
from models import Candle
from data import Cache, HOUR, DAY


class FakeClient:
    """Serves hourly-aligned candles/funding/OI between listed and delisted."""

    def __init__(self, listed, now, delisted=None, bad=()):
        self.listed, self.now, self.delisted, self.bad = listed, now, delisted, set(bad)
        self.calls = 0

    def _range(self, step, end, limit):
        hi = min(end, self.now, self.delisted or end)
        t = hi - hi % step
        out = []
        while t >= self.listed and len(out) < limit:
            out.append(t)
            t -= step
        return sorted(out)

    def klines(self, sym, interval, limit, end):
        self.calls += 1
        if sym in self.bad:
            raise RuntimeError("bybit 10001: symbol invalid")
        step = interval * 60_000
        return [Candle(t, 1, 2, 0.5, 1.5, 10, 15) for t in self._range(step, end, limit)]

    def funding_history(self, sym, limit, end):
        self.calls += 1
        return [(t, 0.0001) for t in self._range(8 * HOUR, end, limit)]

    def open_interest(self, sym, interval, limit, end):
        self.calls += 1
        return [(t, 100.0) for t in self._range(4 * HOUR, end, limit)]


NOW = 1_800_000_000_000 - (1_800_000_000_000 % HOUR) + 30 * 60_000   # mid-hour


def test_fill_reuse_topup_extend():
    d = tempfile.mkdtemp()
    try:
        fc = FakeClient(listed=NOW - 400 * DAY, now=NOW)
        c = Cache(fc, data_dir=d, now_ms=NOW)
        rows = c.series("AAAUSDT", "60", NOW - 30 * DAY)
        assert rows[0].ts <= NOW - 30 * DAY + HOUR and rows[-1].ts + HOUR <= NOW, "forming bar saved"
        assert len(rows) >= 30 * 24 - 1
        c.save_index()

        fc.calls = 0
        c2 = Cache(fc, data_dir=d, now_ms=NOW)
        assert len(c2.series("AAAUSDT", "60", NOW - 30 * DAY)) == len(rows)
        assert fc.calls == 0, "second run should not call the API"

        later = NOW + 5 * HOUR
        fc.now, fc.calls = later, 0
        c3 = Cache(fc, data_dir=d, now_ms=later)
        r3 = c3.series("AAAUSDT", "60", later - 30 * DAY)
        assert fc.calls == 1 and r3[-1].ts + HOUR <= later and r3[-1].ts > rows[-1].ts, "top-up"

        fc.calls = 0
        r4 = c3.series("AAAUSDT", "60", later - 90 * DAY)
        assert fc.calls >= 1 and r4[0].ts <= later - 90 * DAY + HOUR, "extend older"
        assert len({r.ts for r in r4}) == len(r4), "duplicate bars"
    finally:
        shutil.rmtree(d)


def test_new_listing_and_delisted_stop_asking():
    d = tempfile.mkdtemp()
    try:
        fc = FakeClient(listed=NOW - 10 * DAY, now=NOW)
        c = Cache(fc, data_dir=d, now_ms=NOW)
        c.series("NEWUSDT", "240", NOW - 180 * DAY)
        fc.calls = 0
        c.series("NEWUSDT", "240", NOW - 180 * DAY)
        assert fc.calls == 0, "listed after start: must not keep fetching older history"

        dl = FakeClient(listed=NOW - 300 * DAY, now=NOW, delisted=NOW - 60 * DAY)
        c = Cache(dl, data_dir=d, now_ms=NOW)
        rows = c.series("OLDUSDT", "oi", NOW - 180 * DAY)
        assert rows and rows[-1][0] <= NOW - 60 * DAY
        c.save_index()
        later = NOW + DAY
        dl.now, dl.calls = later, 0
        Cache(dl, data_dir=d, now_ms=later).series("OLDUSDT", "oi", later - 180 * DAY)
        assert dl.calls == 0, "delisted coin: should stop asking for newer data"
    finally:
        shutil.rmtree(d)


def test_offline_and_bad_symbol():
    d = tempfile.mkdtemp()
    try:
        fc = FakeClient(listed=NOW - 400 * DAY, now=NOW, bad={"GONEUSDT"})
        c = Cache(fc, data_dir=d, now_ms=NOW)
        n = len(c.series("AAAUSDT", "funding", NOW - 60 * DAY))
        assert c.series("GONEUSDT", "60", NOW - 60 * DAY) == []
        c.save_index()
        fc.calls = 0
        assert Cache(fc, data_dir=d, now_ms=NOW).series("GONEUSDT", "60", NOW - 60 * DAY) == []
        assert fc.calls == 0, "rejected symbol should not be retried"
        off = Cache(None, offline=True, data_dir=d, now_ms=NOW)
        assert len(off.series("AAAUSDT", "funding", NOW - 60 * DAY)) == n
    finally:
        shutil.rmtree(d)


if __name__ == "__main__":
    test_fill_reuse_topup_extend()
    test_new_listing_and_delisted_stop_asking()
    test_offline_and_bad_symbol()
    print("test_data_cache: PASS")
