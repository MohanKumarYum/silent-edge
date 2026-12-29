import os, re, time, threading
import wick_forward
import shadow
from datetime import datetime, timezone
from config import Config
from models import Snapshot
from bybit import BybitClient
from db import DB
from data import is_crypto_usdt_perp
from telegram import Telegram, format_card, format_watch_forming
from engine import (compute_regime, liquidity_gate, crowding_gate,
                    detect_setup_a, detect_setup_b, detect_forming_coil,
                    detect_forming_sweep, rs_flag, grade_signal)

def now_ms():
    return int(time.time() * 1000)

class Scanner:
    def __init__(self, cfg, client, db, tg):
        self.cfg, self.client, self.db, self.tg = cfg, client, db, tg
        self.cache = {}
        self.wick_books = {}
        self.observer = None
        self.watch_buf = []
        self.watch_seen = {}
        self.last_digest = 0
        self.db_lock = threading.Lock()

    def _cached(self, key, ttl_ms, fn):
        hit = self.cache.get(key)
        if hit and now_ms() - hit[0] < ttl_ms:
            return hit[1]
        val = fn()
        self.cache[key] = (now_ms(), val)
        return val

    def _cached_closed(self, key, interval_ms, fn):
        """Cache klines keyed to the current bar-open time, and return only
        closed bars. Cache misses exactly when a new bar opens, so the bar
        that just closed is evaluated on the next scan."""
        now = now_ms()
        bar_open = (now // interval_ms) * interval_ms
        ck = (key, bar_open)
        hit = self.cache.get(ck)
        if hit:
            return hit[1]
        val = fn()
        closed = [c for c in val if c.ts + interval_ms <= now]
        self.cache[ck] = (now, closed)
        return closed

    def _prune_cache(self, now, max_age_ms=2 * 3600 * 1000):
        for k in list(self.cache.keys()):
            ts, _ = self.cache[k]
            if now - ts > max_age_ms:
                del self.cache[k]

    def _watch_ok(self, symbol, kind, now, min_gap_ms=12 * 3600 * 1000):
        key = (symbol, kind)
        last = self.watch_seen.get(key, 0)
        if now - last < min_gap_ms:
            return False
        self.watch_seen[key] = now
        return True

    def _db_insert_signal(self, sig, gates, snapshot):
        with self.db_lock:
            return self.db.insert_signal(sig, gates, snapshot)

    def _db_set_cooldown(self, symbol, direction, setup, price):
        with self.db_lock:
            self.db.set_cooldown(symbol, direction, setup, price)

    def _db_log_gate(self, ts, symbol, gate, passed, value, detail):
        with self.db_lock:
            self.db.log_gate(ts, symbol, gate, passed, value, detail)

    def _db_mark_alert_sent(self, sid):
        with self.db_lock:
            self.db.c.execute("UPDATE signals SET alert_sent=1 WHERE id=?", (sid,))
            self.db.c.commit()

    def _db_log_decision(self, sid, action, price):
        with self.db_lock:
            return self.db.log_decision(sid, action, price)

    def scan_once(self):
        cfg = self.cfg
        now = now_ms()
        checkpoint = shadow.slot(now) if self.observer else None
        observations = []
        self._prune_cache(now)
        is_weekend = datetime.now(timezone.utc).weekday() >= 5

        insts = self._cached("instruments", 6 * 3600 * 1000, self.client.instruments)
        inst_meta = {i["symbol"]: i for i in insts}
        tickers = self.client.tickers()

        snaps = []
        for t in tickers:
            sym = t["symbol"]
            m = inst_meta.get(sym)
            if not m:
                continue
            if not is_crypto_usdt_perp(m):
                continue
            fi = int(m.get("fundingInterval", 480))
            try:
                snap = Snapshot(
                    symbol=sym, last=float(t["lastPrice"]),
                    mark=float(t.get("markPrice", t["lastPrice"])),
                    turnover24h=float(t.get("turnover24h", 0)),
                    funding_rate_raw=float(t.get("fundingRate", 0)),
                    funding_interval_min=fi,
                    open_interest=float(t.get("openInterest", 0)),
                    open_interest_value=float(t.get("openInterestValue", 0)),
                    launch_time=int(m.get("launchTime", 0)),
                )
            except Exception:
                continue
            snap.funding_8h = snap.funding_rate_raw * 480.0 / fi
            snaps.append(snap)

        snaps.sort(key=lambda s: s.turnover24h, reverse=True)
        snaps = snaps[:cfg.universe_cap]

        btc4 = self._cached_closed("btc4h", 14_400_000,
                                   lambda: self.client.klines("BTCUSDT", 240, cfg.live_4h_bars))
        btc1 = self._cached_closed("btc1d", 86_400_000,
                                   lambda: self.client.klines("BTCUSDT", "D", cfg.live_1d_bars))
        if len(btc4) < 60 or len(btc1) < 60:
            return
        regime = compute_regime(btc4, btc1, cfg)

        survivors = []
        for s in snaps:
            r = liquidity_gate(s, cfg, is_weekend, now)
            self._db_log_gate(now, s.symbol, "liquidity", r.passed, r.oi_ratio, r.reason)
            if r.passed:
                survivors.append((s, r))

        for snap, liq in survivors:
            sym = snap.symbol
            c1h = self._cached_closed(f"1h:{sym}", 3_600_000,
                                      lambda: self.client.klines(sym, 60, cfg.live_1h_bars))
            c4h = self._cached_closed(f"4h:{sym}", 14_400_000,
                                      lambda: self.client.klines(sym, 240, cfg.live_4h_bars))
            fh = self._cached(f"fh:{sym}", 15 * 60 * 1000,
                              lambda: self.client.funding_history(sym, 200))
            oi = self._cached(f"oi:{sym}", 15 * 60 * 1000,
                              lambda: self.client.open_interest(sym, "1h", 200))
            if len(c1h) < 30 or len(c4h) < 60:
                continue
            fh8 = [(ts, r * 480.0 / snap.funding_interval_min) for ts, r in fh]

            rs = rs_flag(c4h, btc4, 6, cfg.rs_threshold)
            for direction in ("long", "short"):
                if not (cfg.trade_longs if direction == "long" else cfg.trade_shorts):
                    continue
                if direction == "long" and not regime.allow_long:
                    continue
                if direction == "short" and not regime.allow_short:
                    continue
                if direction == "long" and regime.require_rs_long and rs != "RS":
                    continue
                if direction == "short" and regime.require_rw_short and rs != "RW":
                    continue

                cr = crowding_gate(direction, fh8, oi, cfg)
                if not cr.passed:
                    self._db_log_gate(now, sym, "crowding", False,
                                      cr.detail.get("funding_8h"),
                                      f"blocked: {cr.detail}")
                    continue

                if checkpoint is not None and direction == "short":
                    observations.append((sym,c1h,c4h,rs,cr,liq.oi_ratio))

                sig = detect_setup_a(sym, c1h, c4h, cfg, direction) or \
                      detect_setup_b(sym, c1h, c4h, cfg, direction)
                if not sig:
                    if direction == "long":
                        fc = detect_forming_coil(c4h, cfg)
                        if fc and self._watch_ok(sym, "coil", now):
                            self.watch_buf.append(format_watch_forming(sym, "coil", fc))
                        fs = detect_forming_sweep(c1h, cfg)
                        if fs and self._watch_ok(sym, "sweep", now):
                            self.watch_buf.append(format_watch_forming(sym, "sweep", fs))
                    continue

                grade = grade_signal(sig, cfg, rs, cr.state, cr.penalties, liq.oi_ratio)
                if not grade:
                    continue
                sig.grade = grade
                sig.liquidity_tier = liq.tier
                sig.crowd_state = cr.state
                sig.btc_regime = regime.label
                sig.rs_flag = rs
                sig.ts = now
                sig.gates = {"liquidity": True, "crowding": True,
                             "regime": True, "setup": sig.setup,
                             "rr": round(sig.rr, 2)}

                if not self._cooldown_ok(sym, direction, sig.setup,
                                          sig.entry_ref, sig.atr4, now):
                    continue

                snapshot = {"btc": regime.label, "last": snap.last}
                trigger = c1h[-1].ts + 3_600_000
                try:
                    book = self.wick_books.get(wick_forward.cutoff(trigger))
                    snapshot["wick_v1"] = wick_forward.tag(book, sym, trigger)
                except Exception as exc:
                    print(f"[wick tracking] {exc}")
                sid = self._db_insert_signal(sig, sig.gates, snapshot)
                self._db_set_cooldown(sym, direction, sig.setup, sig.entry_ref)
                try:
                    tick = (inst_meta[sym].get("priceFilter") or {}).get("tickSize")
                    card = format_card(sig, current=snap.last, tick_size=tick)
                    self.tg.send_alert(card, sid)
                    self._db_mark_alert_sent(sid)
                except Exception as e:
                    print(f"[telegram error for {sym}] {e}")
                    continue
                print(f"[ALERT] {sym} {direction} {sig.setup} {grade} RR={sig.rr:.2f}")

        if checkpoint is not None:
            self.observer.submit(checkpoint,observations)

        # Cap watchlist buffer so it cannot grow unbounded under extreme conditions
        if len(self.watch_buf) > 500:
            self.watch_buf = self.watch_buf[-500:]

        if self.watch_buf and now - self.last_digest >= cfg.digest_minutes * 60 * 1000:
            chunk = self.watch_buf[:cfg.max_watch_lines]
            try:
                self.tg.send_watch("\n\n".join(chunk))
                self.watch_buf = self.watch_buf[cfg.max_watch_lines:]
            except Exception as e:
                print(f"[watch digest error] {e}")
                # Drop only if permanently failing? Keep buffer and retry next window,
                # but advance last_digest to avoid 60s retry spam.
            self.last_digest = now

    def _cooldown_ok(self, symbol, direction, setup, price, atr4, now):
        cfg = self.cfg
        row = self.db.get_cooldown(symbol, direction, setup)
        if not row:
            return True
        if row.get("last_stop_ts") and now - row["last_stop_ts"] < cfg.post_loss_hours * 3600 * 1000:
            return False
        if now - row["last_fire_ts"] < cfg.cooldown_hours * 3600 * 1000:
            if abs(price - row["last_price"]) < cfg.cooldown_price_delta_atr * atr4:
                return False
        return True

    def on_callback(self, cb):
        message = cb.get("message") or {}
        chat = message.get("chat") or {}
        if str(chat.get("id")) != str(self.tg.alerts_chat):
            return
        data = cb.get("data")
        if not isinstance(data, str) or not cb.get("id"):
            return
        match = re.fullmatch(r"(take|ignore):([1-9][0-9]{0,18})", data)
        if not match:
            return
        action, sid = match[1], int(match[2])
        if sid > 2**63 - 1:
            return
        # Compatibility with cards issued before the ticker was stored.
        try:
            price = float(message.get("text", "").split("current: ")[1].split(")")[0])
        except (IndexError, ValueError):
            price = None
        logged = self._db_log_decision(sid, action, price)
        text = f"Logged {action}" if logged else "Already recorded or unavailable"
        self.tg._post("answerCallbackQuery", {"callback_query_id": cb["id"], "text": text})

    def run(self):
        while True:
            try:
                self.scan_once()
            except Exception as e:
                print(f"[scan error] {e}")
            # Align scans just past each minute boundary so new closed bars are picked up promptly
            sleep_s = 60.0 - (time.time() % 60.0) + 2.0
            time.sleep(max(1.0, sleep_s))

def load_env(path=".env"):
    """Read KEY=VALUE lines from .env into os.environ (values already set win)."""
    try:
        with open(path) as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))
    except OSError:
        pass


def telegram_settings(env=os.environ):
    """Token, alerts chat and watch chat. Accepts TG_* or TELEGRAM_* names; the watch
    chat falls back to the alerts chat so one chat is enough."""
    token = env.get("TG_TOKEN") or env.get("TELEGRAM_BOT_TOKEN")
    alerts = env.get("TG_ALERTS") or env.get("TELEGRAM_CHAT_ID")
    watch = env.get("TG_WATCH") or env.get("TELEGRAM_WATCH_CHAT_ID") or alerts
    missing = [n for n, v in (("TG_TOKEN or TELEGRAM_BOT_TOKEN", token),
                              ("TG_ALERTS or TELEGRAM_CHAT_ID", alerts)) if not v]
    if missing:
        raise SystemExit("Missing in .env or environment: " + ", ".join(missing))
    return token, alerts, watch


def main():
    load_env()
    token, alerts_chat, watch_chat = telegram_settings()

    cfg = Config()
    db = DB(os.environ.get("DB_PATH", "silent-edge.db"))
    client = BybitClient()
    tg = Telegram(token, alerts_chat, watch_chat)
    scanner = Scanner(cfg, client, db, tg)
    scanner.observer = shadow.Observer(scanner.wick_books)
    threading.Thread(target=wick_forward.watch, args=(scanner.wick_books,), daemon=True).start()
    threading.Thread(target=tg.poll, args=(scanner.on_callback,), daemon=True).start()
    print("scanner running...")
    scanner.run()

if __name__ == "__main__":
    main()