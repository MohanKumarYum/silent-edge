"""Local cache of Bybit history for backtests.

Every series (1h candles, 4h candles, funding, open interest) is stored once in
bt_data/ and only topped up afterwards:
  - older history is fetched only when a run asks for more months than are cached,
    and never again once Bybit has returned the start of a coin's history;
  - newer bars are fetched from the last cached bar up to now;
  - candles that are still forming are never saved;
  - files are written atomically, so an interrupted run cannot corrupt the cache.

The universe is crypto USDT perpetuals that are trading now (no stocks, ETFs,
commodities, forex or delisted coins). bt_data/_index.json records what each file
covers; bt_data/_instruments.json keeps the symbol list so backtests can run with --offline.
"""
import json
import os
import pickle
import time

DATA_DIR = "bt_data"
INDEX_PATH = os.path.join(DATA_DIR, "_index.json")
INSTRUMENTS_PATH = os.path.join(DATA_DIR, "_instruments.json")

HOUR = 3_600_000
DAY = 86_400_000

# kind -> (bar length in ms, or None for event series)
KINDS = {"60": HOUR, "240": 4 * HOUR, "funding": None, "oi": 4 * HOUR}


def _atomic_write(path, data, as_json=False):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    tmp = path + ".tmp"
    if as_json:
        with open(tmp, "w") as f:
            json.dump(data, f, indent=1, sort_keys=True)
    else:
        with open(tmp, "wb") as f:
            pickle.dump(data, f)
    os.replace(tmp, path)


def _load_json(path, default):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def _ts(row):
    return row.ts if hasattr(row, "ts") else row[0]


def _page_back(page, start_cursor, stop_ts):
    """Page backwards from start_cursor until a row at or before stop_ts.

    Returns (rows ascending, exhausted) where exhausted means Bybit had nothing
    older, i.e. we reached the start of the coin's history.
    """
    rows, cursor = [], start_cursor
    while True:
        batch = page(cursor)
        if not batch:
            return rows, True
        rows = batch + rows
        first = _ts(batch[0])
        if first <= stop_ts:
            return rows, False
        if first - 1 >= cursor:          # no progress: stop rather than loop
            return rows, True
        cursor = first - 1


class Cache:
    def __init__(self, client=None, offline=False, data_dir=DATA_DIR, now_ms=None):
        self.client = client
        self.offline = offline
        self.dir = data_dir
        self.index_path = os.path.join(data_dir, "_index.json")
        self.instruments_path = os.path.join(data_dir, "_instruments.json")
        self.index = _load_json(self.index_path, {})
        self.now = now_ms if now_ms is not None else int(time.time() * 1000)
        self.fetched_calls = 0

    # ---- pages from the Bybit client -------------------------------------
    def _pager(self, sym, kind):
        c = self.client

        def page(cursor):
            self.fetched_calls += 1
            if kind in ("60", "240"):
                return c.klines(sym, int(kind), 1000, end=cursor)
            if kind == "funding":
                return c.funding_history(sym, 200, end=cursor)
            return c.open_interest(sym, "4h", 200, end=cursor)
        return page

    def _path(self, sym, kind):
        return os.path.join(self.dir, f"{sym}_{kind}.pkl")

    def series(self, sym, kind, start_ms):
        """Rows from start_ms to now, topping up the cache unless offline."""
        path = self._path(sym, kind)
        key = f"{sym}_{kind}"
        meta = self.index.get(key, {})
        try:
            with open(path, "rb") as f:
                rows = pickle.load(f)
        except OSError:
            rows = []
            if meta.get("from") is not None:   # file was deleted: start this series over
                meta = {}
        except (EOFError, pickle.UnpicklingError):
            rows, meta = [], {}                # damaged file: start this series over

        if not self.offline:
            try:
                rows, meta = self._update(sym, kind, path, key, rows, meta, start_ms)
            except Exception as e:
                if "bybit " in str(e) and not rows:
                    # Bybit rejected the symbol (typically delisted with no history):
                    # remember that so later runs don't keep asking.
                    meta.update(history_start=self.now, error=str(e)[:200])
                    self.index[key] = meta
                print(f"warning: {sym} {kind} not updated ({e}); using cached data")
        return [r for r in rows if _ts(r) >= start_ms]

    def _update(self, sym, kind, path, key, rows, meta, start_ms):
        bar = KINDS[kind]
        changed = False
        by_ts = {_ts(r): r for r in rows}

        # Fetch older rows only if we haven't yet reached the coin's first row
        # and the cache starts later than requested (one bar of slack).
        have_from = _ts(rows[0]) if rows else None
        tol = bar or 8 * HOUR
        need_older = meta.get("history_start") is None and \
            (have_from is None or have_from > start_ms + tol)
        if need_older:
            cursor = (have_from - 1) if have_from else self.now
            older, exhausted = _page_back(self._pager(sym, kind), cursor, start_ms)
            for r in older:
                by_ts.setdefault(_ts(r), r)
            if exhausted:
                first = min(by_ts) if by_ts else self.now
                meta["history_start"] = first
            changed = True

        if by_ts and not meta.get("ended"):
            last = max(by_ts)
            step = bar or 8 * HOUR
            # the next candle after `last` is only complete once a further bar has passed
            due = last + (2 * step if kind in ("60", "240") else step)
            if self.now >= due:
                newer, _ = _page_back(self._pager(sym, kind), self.now, last)
                for r in newer:
                    by_ts[_ts(r)] = r        # newer data wins
                if max(by_ts) == last and self.now - last > 7 * DAY:
                    meta["ended"] = last     # delisted: stop asking for newer data
                changed = True

        if changed:
            rows = [by_ts[t] for t in sorted(by_ts)]
            if bar and kind in ("60", "240"):
                rows = [r for r in rows if _ts(r) + bar <= self.now]   # closed bars only
            meta["from"] = _ts(rows[0]) if rows else None
            meta["to"] = _ts(rows[-1]) if rows else None
            meta["updated"] = self.now
            self.index[key] = meta
            _atomic_write(path, rows)
        return rows, meta

    def save_index(self):
        if not self.offline:
            _atomic_write(self.index_path, self.index, as_json=True)

    # ---- universe -------------------------------------------------------
    def instruments(self):
        """{symbol: metadata} for crypto USDT perpetuals that are trading now.

        Bybit also lists stocks, ETFs, commodities and forex as USDT perps; those
        are left out, as are delisted and not-yet-open contracts.
        """
        if self.offline:
            saved = _load_json(self.instruments_path, {})
            if not saved:
                raise SystemExit("No saved instruments. Run: python backtest.py download <months>")
            return {k: v for k, v in saved.items() if is_crypto_usdt_perp(v)}

        meta, skipped = {}, {}
        for m in self.client.instruments():
            if is_crypto_usdt_perp(m):
                meta[m["symbol"]] = m
            else:
                why = m.get("symbolType") or m.get("status") or "other"
                skipped[why] = skipped.get(why, 0) + 1
        _atomic_write(self.instruments_path, meta, as_json=True)
        extra = ", ".join(f"{v} {k}" for k, v in sorted(skipped.items()))
        print(f"universe: {len(meta)} crypto USDT perps" + (f" (left out: {extra})" if extra else ""))
        return meta

    def prune(self, keep):
        """Delete cached files and index entries for symbols outside `keep`."""
        removed = set()
        for f in os.listdir(self.dir):
            if f.endswith(".pkl") or f.endswith(".pkl.tmp"):
                sym = f.split(".pkl")[0].rsplit("_", 1)[0]
                if sym not in keep:
                    os.remove(os.path.join(self.dir, f))
                    removed.add(sym)
        for key in [k for k in self.index if k.rsplit("_", 1)[0] not in keep]:
            del self.index[key]
        self.save_index()
        if removed:
            print(f"removed cached data for {len(removed)} symbols outside the universe "
                  f"(stocks, ETFs, commodities, forex or delisted)")


CRYPTO_TYPES = {"", "innovation"}   # Bybit symbolType: "" = main crypto, "innovation" = new-listing zone


def is_crypto_usdt_perp(m):
    return (m.get("quoteCoin") == "USDT" and m.get("settleCoin", "USDT") == "USDT"
            and m.get("contractType") == "LinearPerpetual"
            and m.get("status") == "Trading"
            and (m.get("symbolType") or "") in CRYPTO_TYPES)


def download(months, symbols=None, client=None):
    """Fill or top up the cache for every symbol. Safe to stop and rerun."""
    if client is None:
        from bybit import BybitClient
        client = BybitClient()
    cache = Cache(client)
    if symbols is None:
        meta = cache.instruments()
        if len(meta) >= 50:          # guard: never wipe the cache on a bad instruments reply
            cache.prune(set(meta))
    else:
        meta = {s: {} for s in symbols}
    syms = sorted(meta)
    start = cache.now - months * 30 * DAY
    t0 = time.time()
    for n, sym in enumerate(syms, 1):
        before = cache.fetched_calls
        try:
            sizes = []
            for kind, extra in (("60", 0), ("240", 0), ("funding", 30 * DAY), ("oi", 7 * DAY)):
                sizes.append(len(cache.series(sym, kind, start - extra)))
        except Exception as e:
            print(f"[{n}/{len(syms)}] {sym}: failed ({e}); rerun to retry")
            continue
        finally:
            cache.save_index()
        calls = cache.fetched_calls - before
        tag = "cached" if calls == 0 else f"{calls} calls"
        print(f"[{n}/{len(syms)}] {sym}: 1h={sizes[0]} 4h={sizes[1]} "
              f"funding={sizes[2]} oi={sizes[3]} ({tag})")
    print(f"done in {time.time() - t0:.0f}s, {cache.fetched_calls} API calls")
