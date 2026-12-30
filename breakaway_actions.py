"""Safe interactive action store, sizing, quote guards, and paper-only handlers for Breakaway.

Paper-only: records simulated paper fills in SQLite. No exchange credentials or live order code.
Fixes all six engineering issues from the Telegram/terminal action prototype:
  1. Dedicated BREAKAWAY_TG_TOKEN conflict check (never steals live.py's getUpdates loop).
  2. Notional-capped, qtyStep-floored sizing (prevents tight-stop notional blowups).
  3. Non-blocking companion terminal CLI sharing the same SQLite ActionStore.
  4. Atomic SQLite compare-and-set (CAS) for every state transition (at-most-once execution).
  5. Live best-ask (LONG) / best-bid (SHORT) drift & stop guard + HTML-escaped message edits.
  6. Dynamic 5m / 15m timeframe preservation (never hardcoded to 5m).
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_FLOOR
from html import escape
from math import isfinite
import os
from pathlib import Path
import re
import sqlite3
import threading
import time
import uuid

from breakaway import chart_link, show, stamp_card

DEFAULT_STORE = Path("bt_trace/breakaway/actions.db")
CALLBACK_RE = re.compile(r"^bw:(take|skip|go):([a-f0-9]{12,24})$")


def _dec(val) -> Decimal | None:
    if val is None:
        return None
    try:
        d = Decimal(str(val))
        return d if d.is_finite() else None
    except (InvalidOperation, ValueError):
        return None


def _fmt_dec(d: Decimal) -> str:
    norm = d.normalize()
    text = format(norm, "f")
    return text.rstrip("0").rstrip(".") if "." in text else text


def size_order(
    entry: float,
    stop: float,
    margin_usd: float = 100.0,
    leverage: float = 5.0,
    max_risk_usd: float | None = None,
    qty_step: str | float | None = None,
    min_qty: str | float | None = None,
    max_qty: str | float | None = None,
) -> dict:
    """Compute safe position qty capped by margin*leverage notional AND optional max_risk_usd,
    floored strictly to exchange qtyStep and checked against min/max order bounds."""
    e = _dec(entry)
    s = _dec(stop)
    m = _dec(margin_usd)
    lev = _dec(leverage)
    if not e or not s or e <= 0 or s <= 0 or e == s:
        return dict(qty=None, notional_usd=0.0, risk_usd=0.0, capped_by=None, error="Invalid entry or stop")
    if not m or not lev or m <= 0 or lev <= 0:
        return dict(qty=None, notional_usd=0.0, risk_usd=0.0, capped_by=None, error="Invalid margin or leverage")

    notional_cap = m * lev
    raw_notional_qty = notional_cap / e
    capped_by = "notional"
    raw_qty = raw_notional_qty

    if max_risk_usd is not None:
        r_cap = _dec(max_risk_usd)
        if not r_cap or r_cap <= 0:
            return dict(qty=None, notional_usd=0.0, risk_usd=0.0, capped_by=None, error="Invalid max_risk_usd")
        stop_dist = abs(e - s)
        raw_risk_qty = r_cap / stop_dist
        if raw_risk_qty < raw_qty:
            raw_qty = raw_risk_qty
            capped_by = "risk"

    mx = _dec(max_qty)
    if mx is not None and mx > 0 and raw_qty > mx:
        raw_qty = mx
        capped_by = "max_qty"

    step = _dec(qty_step)
    if step is not None and step > 0:
        qty_dec = (raw_qty / step).to_integral_value(rounding=ROUND_FLOOR) * step
    else:
        qty_dec = raw_qty

    mn = _dec(min_qty)
    if qty_dec <= 0 or (mn is not None and qty_dec < mn):
        return dict(qty=None, notional_usd=0.0, risk_usd=0.0, capped_by=capped_by, error="Quantity below exchange minimum")

    notional = float(qty_dec * e)
    risk = float(qty_dec * abs(e - s))
    return dict(
        qty=_fmt_dec(qty_dec),
        notional_usd=round(notional, 2),
        risk_usd=round(risk, 2),
        capped_by=capped_by,
        error=None,
    )


def check_quote_guard(
    side: str,
    entry: float,
    stop: float,
    book: dict | None,
    max_drift_pct: float = 0.5,
) -> tuple[bool, float | None, str]:
    """Validate live best ask (LONG) / best bid (SHORT) against stop and max adverse drift."""
    if not book or not book.get("b") or not book.get("a"):
        return False, None, "Order book unavailable"
    try:
        bid = float(book["b"][0][0])
        ask = float(book["a"][0][0])
    except (IndexError, TypeError, ValueError):
        return False, None, "Invalid order book quote"
    if not (0 < bid <= ask) or not isfinite(ask):
        return False, None, "Invalid or crossed order book"

    up = side.lower() in ("up", "long")
    exec_px = ask if up else bid
    if (bid <= stop) if up else (ask >= stop):
        return False, exec_px, f"Stop already crossed (quote {show(bid if up else ask)} vs SL {show(stop)})"

    adverse_drift_pct = ((exec_px - entry) / entry * 100.0) if up else ((entry - exec_px) / entry * 100.0)
    if adverse_drift_pct > max_drift_pct:
        return False, exec_px, f"Adverse drift {adverse_drift_pct:.2f}% exceeds {max_drift_pct:.2f}% limit"

    return True, exec_px, "ok"


def token_conflicts_with_live(env: dict | None = None) -> bool:
    """Return True if polling Breakaway callbacks would collide with live.py's bot token."""
    src = os.environ if env is None else env
    live_tok = src.get("TG_TOKEN") or src.get("TELEGRAM_BOT_TOKEN") or ""
    bw_tok = src.get("BREAKAWAY_TG_TOKEN") or ""
    return (not bw_tok) or (bw_tok == live_tok)


def parse_allowed_users(env: dict | None = None) -> set[int]:
    """Fail-closed allowlist parser for TG_ALLOWED_USER_IDS."""
    src = os.environ if env is None else env
    raw = src.get("TG_ALLOWED_USER_IDS", "")
    ids = set()
    for part in raw.split(","):
        part = part.strip()
        if part.isdigit():
            ids.add(int(part))
    return ids


def action_keyboard(alert: dict, step: str = "pending") -> dict:
    """Telegram inline keyboard with compact <=64-byte callback_data + chart URL."""
    aid = alert["id"]
    side = "LONG" if alert["side"] == "up" else "SHORT"
    chart_btn = {"text": f"Open Bybit {alert['minutes']}m Chart ↗", "url": chart_link(alert["symbol"], alert["minutes"])}
    if step == "pending":
        return {"inline_keyboard": [
            [
                {"text": f"Paper Take {side}", "callback_data": f"bw:take:{aid}"},
                {"text": "Skip", "callback_data": f"bw:skip:{aid}"},
            ],
            [chart_btn],
        ]}
    if step == "confirming":
        return {"inline_keyboard": [
            [
                {"text": f"Confirm {side} qty {alert['qty']}", "callback_data": f"bw:go:{aid}"},
                {"text": "Cancel", "callback_data": f"bw:skip:{aid}"},
            ],
            [chart_btn],
        ]}
    return {"inline_keyboard": [[chart_btn]]}


def format_action_card(base_card_html: str, alert: dict, note: str | None = None) -> str:
    """Append paper-sizing summary and optional HTML-escaped status note to a Breakaway card."""
    exp = stamp_card(alert["expires_at"])
    footer = (
        f"<b>PAPER</b> ({alert['minutes']}m) · Qty <code>{escape(str(alert['qty']))}</code> · "
        f"Notional ${alert['notional_usd']:,.2f} · Risk ${alert['risk_usd']:,.2f} · "
        f"Expires {escape(exp)}"
    )
    parts = [base_card_html, "", footer]
    if note:
        parts.append(f"<b>{escape(note)}</b>")
    return "\n".join(parts)


class ActionStore:
    """Thread- and process-safe SQLite state machine with atomic compare-and-set transitions."""

    def __init__(self, path: str | Path = DEFAULT_STORE):
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self.db = sqlite3.connect(path, check_same_thread=False, timeout=5.0)
        self.db.row_factory = sqlite3.Row
        if str(path) != ":memory:":
            self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA busy_timeout=5000")
        self.db.execute("""
            CREATE TABLE IF NOT EXISTS actions (
                id TEXT PRIMARY KEY,
                symbol TEXT NOT NULL,
                side TEXT NOT NULL,
                minutes INTEGER NOT NULL,
                entry REAL NOT NULL,
                stop REAL NOT NULL,
                qty TEXT NOT NULL,
                notional_usd REAL NOT NULL,
                risk_usd REAL NOT NULL,
                state TEXT NOT NULL,
                created_at INTEGER NOT NULL,
                expires_at INTEGER NOT NULL,
                updated_at INTEGER NOT NULL,
                actor TEXT,
                fill_price REAL,
                note TEXT,
                chat_id TEXT,
                message_id INTEGER,
                base_html TEXT
            )
        """)
        self.db.commit()

    def close(self):
        with self._lock:
            self.db.close()

    def create(
        self,
        symbol: str,
        side: str,
        minutes: int,
        entry: float,
        stop: float,
        qty: str,
        notional_usd: float,
        risk_usd: float,
        created_ms: int | None = None,
        ttl_sec: int = 180,
        chat_id: str | None = None,
        message_id: int | None = None,
        base_html: str | None = None,
    ) -> dict:
        now = int(time.time() * 1000) if created_ms is None else int(created_ms)
        aid = uuid.uuid4().hex[:16]  # 16 hex chars: fits TG 64B callback & Bybit 36B orderLinkId
        expires = now + ttl_sec * 1000
        with self._lock, self.db:
            self.db.execute(
                """INSERT INTO actions
                   (id,symbol,side,minutes,entry,stop,qty,notional_usd,risk_usd,
                    state,created_at,expires_at,updated_at,chat_id,message_id,base_html)
                   VALUES (?,?,?,?,?,?,?,?,?,'pending',?,?,?,?,?,?)""",
                (aid, symbol, side, int(minutes), float(entry), float(stop), str(qty),
                 float(notional_usd), float(risk_usd), now, expires, now, chat_id, message_id, base_html),
            )
        return self.get(aid)

    def get(self, alert_id: str) -> dict | None:
        with self._lock:
            row = self.db.execute("SELECT * FROM actions WHERE id=?", (alert_id,)).fetchone()
            return dict(row) if row else None

    def list_pending(self, now_ms: int | None = None) -> list[dict]:
        now = int(time.time() * 1000) if now_ms is None else int(now_ms)
        with self._lock:
            rows = self.db.execute(
                "SELECT * FROM actions WHERE state IN ('pending','confirming') AND expires_at > ? ORDER BY created_at ASC",
                (now,),
            ).fetchall()
            return [dict(r) for r in rows]

    def transition(
        self,
        alert_id: str,
        expected_states: tuple[str, ...],
        new_state: str,
        now_ms: int | None = None,
        require_unexpired: bool = True,
        actor: str | None = None,
        fill_price: float | None = None,
        note: str | None = None,
    ) -> bool:
        """Atomic compare-and-set state transition. Returns True iff exactly one row changed."""
        now = int(time.time() * 1000) if now_ms is None else int(now_ms)
        placeholders = ",".join("?" for _ in expected_states)
        exp_clause = "AND expires_at > ?" if require_unexpired else ""
        params = [new_state, now, actor, fill_price, note, alert_id, *expected_states]
        if require_unexpired:
            params.append(now)
        with self._lock:
            self.db.execute("BEGIN IMMEDIATE")
            try:
                cur = self.db.execute(
                    f"""UPDATE actions
                        SET state=?, updated_at=?,
                            actor=COALESCE(?, actor),
                            fill_price=COALESCE(?, fill_price),
                            note=COALESCE(?, note)
                        WHERE id=? AND state IN ({placeholders}) {exp_clause}""",
                    params,
                )
                self.db.commit()
                return cur.rowcount == 1
            except Exception:
                self.db.rollback()
                raise


class PaperActionHandler:
    """Handles Telegram inline callbacks in paper-only mode with strict auth, CAS, and quote guards."""

    def __init__(
        self,
        store: ActionStore,
        tg,
        allowed_user_ids: set[int],
        get_book,
        max_drift_pct: float = 0.5,
        now_ms=None,
    ):
        self.store = store
        self.tg = tg
        self.allowed_user_ids = set(allowed_user_ids)
        self.get_book = get_book
        self.max_drift_pct = max_drift_pct
        self.now_ms = now_ms or (lambda: int(time.time() * 1000))

    def _finish_msg(self, chat_id, message_id, alert: dict, fallback_text: str, note: str):
        base = alert.get("base_html") or escape(fallback_text or "")
        body = format_action_card(base, alert, note=note)
        self.tg.edit_message(chat_id, message_id, body, reply_markup=action_keyboard(alert, step="done"))

    def handle_callback(self, cb: dict):
        cb_id = cb.get("id")
        if not cb_id:
            return
        user = cb.get("from") or {}
        uid = user.get("id")
        if not self.allowed_user_ids or uid not in self.allowed_user_ids:
            self.tg.answer_callback(cb_id, "Not authorised", show_alert=True)
            return

        data = cb.get("data") or ""
        m = CALLBACK_RE.fullmatch(data)
        if not m:
            self.tg.answer_callback(cb_id, "Unknown action")
            return
        action, aid = m[1], m[2]
        alert = self.store.get(aid)
        if not alert or alert["state"] not in ("pending", "confirming"):
            self.tg.answer_callback(cb_id, "Already handled")
            return

        msg = cb.get("message") or {}
        chat_id = (msg.get("chat") or {}).get("id") or alert.get("chat_id")
        message_id = msg.get("message_id") or alert.get("message_id")
        fallback_text = msg.get("text") or ""
        actor = str(user.get("first_name") or uid)
        now = self.now_ms()

        if now >= alert["expires_at"]:
            if self.store.transition(aid, ("pending", "confirming"), "expired", now, require_unexpired=False, note="EXPIRED"):
                self._finish_msg(chat_id, message_id, alert, fallback_text, "EXPIRED")
            self.tg.answer_callback(cb_id, "Alert expired", show_alert=True)
            return

        if action == "skip":
            if self.store.transition(aid, ("pending", "confirming"), "skipped", now, require_unexpired=False, actor=actor, note=f"SKIPPED · {actor}"):
                self._finish_msg(chat_id, message_id, alert, fallback_text, f"SKIPPED · {actor}")
                self.tg.answer_callback(cb_id, "Skipped")
            else:
                self.tg.answer_callback(cb_id, "Already handled")
            return

        if action == "take":
            if self.store.transition(aid, ("pending",), "confirming", now, require_unexpired=True, actor=actor):
                self.tg.edit_markup(chat_id, message_id, action_keyboard(alert, step="confirming"))
                self.tg.answer_callback(cb_id, "Tap Confirm to log paper trade")
            else:
                self.tg.answer_callback(cb_id, "Already handled")
            return

        if action == "go":
            if not self.store.transition(aid, ("confirming",), "executing", now, require_unexpired=True, actor=actor):
                self.tg.answer_callback(cb_id, "Already handled or expired")
                return
            self.tg.answer_callback(cb_id, "Checking live quote...")
            try:
                book = self.get_book(alert["symbol"])
            except Exception as exc:
                err_note = f"PAPER ERROR · {type(exc).__name__}: {exc}"
                self.store.transition(aid, ("executing",), "error", self.now_ms(), require_unexpired=False, note=err_note)
                self._finish_msg(chat_id, message_id, alert, fallback_text, err_note)
                return

            ok, exec_px, reason = check_quote_guard(
                alert["side"], alert["entry"], alert["stop"], book, self.max_drift_pct
            )
            if not ok:
                rej_note = f"NOT FILLED · {reason}"
                self.store.transition(aid, ("executing",), "rejected", self.now_ms(), require_unexpired=False, note=rej_note)
                self._finish_msg(chat_id, message_id, alert, fallback_text, rej_note)
                return

            side_lbl = "LONG" if alert["side"] == "up" else "SHORT"
            fill_note = f"PAPER FILLED · {side_lbl} {alert['qty']} @ ~{show(exec_px)} · SL {show(alert['stop'])}"
            self.store.transition(
                aid, ("executing",), "paper_filled", self.now_ms(),
                require_unexpired=False, actor=actor, fill_price=exec_px, note=fill_note,
            )
            self._finish_msg(chat_id, message_id, alert, fallback_text, fill_note)


def run_terminal_companion(store: ActionStore, max_drift_pct: float = 0.5):
    """Non-blocking companion CLI: acts on pending actions in a separate terminal
    without ever blocking breakaway.py's 5-minute scan loop."""
    from bybit import BybitClient
    client = BybitClient(timeout=4)
    print("Breakaway paper-action companion running (separate from scanner). Ctrl-C to exit.")
    while True:
        pending = store.list_pending()
        if not pending:
            time.sleep(1.0)
            continue
        alert = pending[0]
        aid = alert["id"]
        side_lbl = "LONG" if alert["side"] == "up" else "SHORT"
        rem_s = max(0, (alert["expires_at"] - int(time.time() * 1000)) // 1000)
        print(
            f"\n[PAPER] {side_lbl} {alert['symbol']} ({alert['minutes']}m) · "
            f"Entry {show(alert['entry'])} · SL {show(alert['stop'])} · "
            f"Qty {alert['qty']} (${alert['notional_usd']:,.2f}) · expires {rem_s}s"
        )
        k = input("Action [t=paper take / s=skip / Enter=refresh]: ").strip().lower()
        if k == "s":
            ok = store.transition(aid, ("pending", "confirming"), "skipped", require_unexpired=False, actor="terminal")
            print("Skipped." if ok else "Already handled.")
        elif k == "t":
            if not store.transition(aid, ("pending",), "confirming", require_unexpired=True, actor="terminal"):
                print("Already handled or expired.")
                continue
            c = input(f"Confirm PAPER {side_lbl} {alert['symbol']} qty {alert['qty']}? [y/N]: ").strip().lower()
            if c != "y":
                store.transition(aid, ("confirming",), "skipped", require_unexpired=False, actor="terminal")
                print("Cancelled.")
                continue
            if not store.transition(aid, ("confirming",), "executing", require_unexpired=True, actor="terminal"):
                print("Expired or already handled.")
                continue
            try:
                book = client._get("/v5/market/orderbook", dict(category="linear", symbol=alert["symbol"], limit=5))
                ok, px, reason = check_quote_guard(alert["side"], alert["entry"], alert["stop"], book, max_drift_pct)
                if not ok:
                    store.transition(aid, ("executing",), "rejected", require_unexpired=False, note=reason)
                    print(f"Rejected: {reason}")
                else:
                    store.transition(aid, ("executing",), "paper_filled", require_unexpired=False, fill_price=px, actor="terminal")
                    print(f"PAPER FILLED {side_lbl} {alert['symbol']} qty {alert['qty']} @ ~{show(px)} (SL {show(alert['stop'])})")
            except Exception as exc:
                store.transition(aid, ("executing",), "error", require_unexpired=False, note=str(exc))
                print(f"Quote check error: {exc}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--store", type=Path, default=DEFAULT_STORE)
    ap.add_argument("--terminal", action="store_true", help="Run non-blocking paper terminal companion")
    ap.add_argument("--max-drift-pct", type=float, default=0.5)
    args = ap.parse_args()
    store = ActionStore(args.store)
    try:
        if args.terminal:
            run_terminal_companion(store, args.max_drift_pct)
        else:
            print(f"Pending paper actions in {args.store}: {len(store.list_pending())}")
    finally:
        store.close()
