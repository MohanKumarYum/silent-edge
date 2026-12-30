import truststore
truststore.inject_into_ssl()

import json, requests, threading, time
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

def fmt_price(p, tick_size=None):
    if tick_size:
        try:
            tick = Decimal(str(tick_size)).normalize()
            if tick.is_finite() and tick > 0:
                units = (Decimal(str(p)) / tick).to_integral_value(rounding=ROUND_HALF_UP)
                return format(units * tick, "f")
        except InvalidOperation:
            pass

    if abs(p) >= 10000:
        return f"{p:.1f}"
    if abs(p) >= 100:
        return f"{p:.2f}"
    if abs(p) >= 1:
        return f"{p:.4f}"
    return f"{p:.6f}"

class Telegram:
    def __init__(self, token, alerts_chat, watch_chat):
        self.base = f"https://api.telegram.org/bot{token}"
        self.alerts_chat = alerts_chat
        self.watch_chat = watch_chat
        self._stop = False
        self._photo_lock = threading.Lock()
        self._last_photo = 0.0

    def _post(self, method, payload):
        try:
            r = requests.post(f"{self.base}/{method}", json=payload, timeout=15)
            r.raise_for_status()
            body = r.json()
        except (requests.RequestException, ValueError):
            # Request exceptions can include the URL containing the bot token.
            raise RuntimeError(f"Telegram {method} request failed") from None
        if not isinstance(body, dict) or body.get("ok") is not True:
            raise RuntimeError(f"Telegram {method} rejected the request")
        return body

    def send(self, chat_id, text, reply_markup=None):
        p = {"chat_id": chat_id, "text": text, "parse_mode": "HTML",
             "disable_web_page_preview": True}
        if reply_markup:
            p["reply_markup"] = reply_markup
        return self._post("sendMessage", p)

    def send_alert(self, text, signal_id):
        markup = {"inline_keyboard": [[
            {"text": "Take", "callback_data": f"take:{signal_id}"},
            {"text": "Ignore", "callback_data": f"ignore:{signal_id}"},
        ]]}
        return self.send(self.alerts_chat, text, markup)

    def send_watch(self, text):
        return self.send(self.watch_chat, text)

    def send_photo(self, chat_id, photo_bytes, caption="", reply_markup=None, min_interval=0.4):
        """Send a PNG card via multipart/form-data with polite pacing and 429 retry_after handling."""
        data = {"chat_id": str(chat_id), "parse_mode": "HTML"}
        if caption:
            data["caption"] = caption
        if reply_markup is not None:
            data["reply_markup"] = json.dumps(reply_markup)
        for attempt in range(2):
            with self._photo_lock:
                wait = min_interval - (time.monotonic() - self._last_photo)
                if wait > 0:
                    time.sleep(wait)
                try:
                    r = requests.post(
                        f"{self.base}/sendPhoto",
                        data=data,
                        files={"photo": ("card.png", photo_bytes, "image/png")},
                        timeout=20,
                    )
                    self._last_photo = time.monotonic()
                    if r.status_code == 429 and attempt == 0:
                        try:
                            retry_after = float((r.json().get("parameters") or {}).get("retry_after", 2))
                        except ValueError:
                            retry_after = 2.0
                        time.sleep(min(max(retry_after, 0.5), 15.0))
                        continue
                    r.raise_for_status()
                    body = r.json()
                except (requests.RequestException, ValueError):
                    raise RuntimeError("Telegram sendPhoto request failed") from None
            if not isinstance(body, dict) or body.get("ok") is not True:
                raise RuntimeError("Telegram sendPhoto rejected the request")
            return body
        raise RuntimeError("Telegram sendPhoto rate-limited")

    def answer_callback(self, callback_query_id, text="", show_alert=False):
        p = {"callback_query_id": callback_query_id, "text": text, "show_alert": bool(show_alert)}
        return self._post("answerCallbackQuery", p)

    def edit_markup(self, chat_id, message_id, reply_markup=None):
        p = {"chat_id": chat_id, "message_id": message_id,
             "reply_markup": reply_markup if reply_markup is not None else {"inline_keyboard": []}}
        return self._post("editMessageReplyMarkup", p)

    def edit_message(self, chat_id, message_id, text, reply_markup=None):
        p = {"chat_id": chat_id, "message_id": message_id, "text": text,
             "parse_mode": "HTML", "disable_web_page_preview": True,
             "reply_markup": reply_markup if reply_markup is not None else {"inline_keyboard": []}}
        return self._post("editMessageText", p)

    def poll(self, on_callback):
        offset = None
        while not self._stop:
            p = {"timeout": 30}
            if offset is not None:
                p["offset"] = offset
            try:
                r = requests.get(f"{self.base}/getUpdates", params=p, timeout=40)
                for upd in r.json().get("result", []):
                    offset = upd["update_id"] + 1
                    if "callback_query" in upd:
                        on_callback(upd["callback_query"])
            except Exception:
                time.sleep(3)

def format_card(sig, current=None, tick_size=None):
    arrow = "LONG" if sig.direction == "long" else "SHORT"
    def fp(value):
        return fmt_price(value, tick_size)
    quote = f" (current: {fp(current)})" if current is not None else ""
    def pct(x):
        return (x / sig.entry_ref - 1) * 100
    lines = [
        f"{arrow} — {sig.symbol}  [Grade: {sig.grade}]",
        f"Why: {sig.why}",
        "",
        f"Entry zone:    {fp(sig.entry_lo)} – {fp(sig.entry_hi)}{quote}",
        f"Stop loss:     {fp(sig.stop)} ({pct(sig.stop):+.2f}%)",
        f"Take Profit 1: {fp(sig.tp1)} ({pct(sig.tp1):+.2f}%)",
        f"Take Profit 2: {fp(sig.tp2)} ({pct(sig.tp2):+.2f}%)",
        "",
        f"Reward/Risk:   {sig.rr:.1f}R | Liquidity: {sig.liquidity_tier} | Crowd: {sig.crowd_state}",
    ]
    return "\n".join(lines)

def format_watch_forming(symbol, kind, info):
    if kind == "coil":
        return (f"FORMING — {symbol}  [Setup B coil, {info['bars']} bars]\n"
                f"Pressing 4H ceiling {fmt_price(info['ceiling'])} "
                f"(floor {fmt_price(info['floor'])}).")
    if kind == "sweep":
        return (f"FORMING — {symbol}  [Setup A sweep, no reclaim]\n"
                f"Swept {fmt_price(info['sweep_low'])} below "
                f"{fmt_price(info['reclaim_level'])}.")
    return ""
