"""Offline alert regression tests. No Bybit, Telegram or persistent database."""
import unittest
from unittest.mock import Mock, patch

import requests

from config import Config
from db import DB
from engine import detect_setup_a, detect_setup_b
from live import Scanner
from models import Candle
from telegram import Telegram, format_card
from test_setup_synthetic import make_1h_setup_a, make_4h_uptrend, make_4h_pullback, mirror


def short_signal():
    one = mirror(make_1h_setup_a())
    four = mirror(make_4h_uptrend() + make_4h_pullback())
    return detect_setup_a("TESTUSDT", one, four, Config(), "short")


class CardTests(unittest.TestCase):
    def test_short_sweep_explains_downtrend(self):
        why = short_signal().why
        self.assertIn("downtrend", why)
        self.assertIn("117", why)
        self.assertNotIn("-117", why)

    def test_short_breakdown_explains_positive_floor(self):
        four = [Candle(i, 99, 100, 98, 98.5 + (i % 2), 10, 1000) for i in range(40)]
        four += [Candle(i, 100, 100.5, 99.5, 100, 10, 1000) for i in range(40, 60)]
        one = four[-30:]
        one[-1] = Candle(60, 100, 101.1, 99.9, 101, 30, 3030)
        sig = detect_setup_b("X", mirror(one), mirror(four), Config(), "short")
        self.assertIsNotNone(sig)
        self.assertIn("below", sig.why)
        self.assertIn("129.5", sig.why)
        self.assertNotIn("-129.5", sig.why)

    def test_price_on_card_is_last_tick(self):
        sig = short_signal()
        before = sig.entry_ref
        card = format_card(sig, current=115.852, tick_size="0.05")
        self.assertIn("current: 115.85", card)
        self.assertEqual(before, sig.entry_ref)
        self.assertNotIn("current:", format_card(sig))

    def test_small_tick(self):
        sig = short_signal()
        self.assertIn("current: 0.00000013", format_card(sig, current=.00000013, tick_size="0.00000001"))


class DeliveryTests(unittest.TestCase):
    def scan(self, success):
        client = Mock()
        client.instruments.return_value = [{
            "symbol": "TESTUSDT", "quoteCoin": "USDT", "contractType": "LinearPerpetual",
            "status": "Trading", "priceFilter": {"tickSize": "0.05"}, "launchTime": "1000",
        }]
        client.tickers.return_value = [{
            "symbol": "TESTUSDT", "turnover24h": "90000000", "lastPrice": "115.852",
        }]
        client.funding_history.return_value = client.open_interest.return_value = []
        def klines(sym, interval, limit):
            if sym == "BTCUSDT":
                return [Candle(i, 100, 101, 99, 100, 1000, 100000) for i in range(70)]
            if interval == 60:
                return mirror(make_1h_setup_a())
            return mirror(make_4h_uptrend() + make_4h_pullback())
        client.klines.side_effect = klines
        db = DB(":memory:")
        self.addCleanup(db.c.close)
        scanner = Scanner(Config(), client, db, Telegram("fake", "-7", "-8"))
        with patch("telegram.requests.post") as post, patch("builtins.print"):
            post.return_value.json.return_value = {"ok": success}
            scanner.scan_once()
            post.assert_called_once()
            card = post.call_args.kwargs["json"]["text"]
        row = db.c.execute("SELECT * FROM signals").fetchone()
        self.assertIsNotNone(row)
        return row, card

    def test_successful_scan_card(self):
        row, card = self.scan(True)
        self.assertEqual(row["alert_sent"], 1)
        self.assertIn("current: 115.85", card)
        self.assertIn("downtrend", card)
        self.assertAlmostEqual(row["entry_ref"], 115.8)

    def test_failed_scan_not_marked_sent(self):
        row, _ = self.scan(False)
        self.assertEqual(row["alert_sent"], 0)

    @patch("telegram.requests.post")
    def test_rejected_delivery(self, post):
        post.return_value.json.return_value = {"ok": False, "description": "failed"}
        with self.assertRaises(RuntimeError):
            Telegram("fake", "7", "8").send_alert("price", 1)

    @patch("telegram.requests.post")
    def test_network_failure_redacts_bot_url(self, post):
        post.side_effect = requests.ConnectionError("https://example.org/botSECRET/sendMessage")
        with self.assertRaises(RuntimeError) as err:
            Telegram("SECRET", "7", "8").send_alert("price", 1)
        self.assertNotIn("SECRET", str(err.exception))

    @patch("telegram.requests.post")
    def test_callback_and_edit_helpers(self, post):
        post.return_value.json.return_value = {"ok": True, "result": True}
        tg = Telegram("fake", "-7", "-8")
        tg.answer_callback("cb1", "Done", show_alert=True)
        self.assertTrue(post.call_args.args[0].endswith("/answerCallbackQuery"))
        self.assertEqual(post.call_args.kwargs["json"],
                         {"callback_query_id": "cb1", "text": "Done", "show_alert": True})
        tg.edit_markup("-7", 42, {"inline_keyboard": []})
        self.assertTrue(post.call_args.args[0].endswith("/editMessageReplyMarkup"))
        self.assertEqual(post.call_args.kwargs["json"]["message_id"], 42)
        tg.edit_message("-7", 42, "<b>Updated</b>", reply_markup=None)
        self.assertTrue(post.call_args.args[0].endswith("/editMessageText"))
        self.assertEqual(post.call_args.kwargs["json"]["reply_markup"], {"inline_keyboard": []})

    @patch("telegram.time.sleep")
    @patch("telegram.requests.post")
    def test_send_photo_and_429_retry_and_redaction(self, post, _sleep):
        tg = Telegram("SECRET", "-7", "-8")
        # 429 on first attempt -> retries and succeeds on second
        r429 = Mock(status_code=429)
        r429.json.return_value = {"ok": False, "parameters": {"retry_after": 1}}
        rok = Mock(status_code=200)
        rok.json.return_value = {"ok": True, "result": {"message_id": 99}}
        post.side_effect = [r429, rok]
        res = tg.send_photo("-7", b"\x89PNG\r\n\x1a\nfake", caption="<b>hi</b>",
                            reply_markup={"inline_keyboard": []}, min_interval=0)
        self.assertTrue(res["ok"])
        self.assertEqual(post.call_count, 2)
        self.assertTrue(post.call_args.args[0].endswith("/sendPhoto"))
        self.assertEqual(post.call_args.kwargs["files"]["photo"][0], "card.png")

        # Network error never leaks bot token
        post.side_effect = requests.ConnectionError("https://api.telegram.org/botSECRET/sendPhoto")
        with self.assertRaises(RuntimeError) as err:
            tg.send_photo("-7", b"\x89PNG\r\n\x1a\nfake", min_interval=0)
        self.assertNotIn("SECRET", str(err.exception))


class DecisionTests(unittest.TestCase):
    def setUp(self):
        self.db = DB(":memory:")
        self.addCleanup(self.db.c.close)
        self.tg = Mock(alerts_chat="-7")
        self.scanner = Scanner(Config(), None, self.db, self.tg)
        self.sid = self.db.insert_signal(short_signal(), {}, {"last": 115.852})
        self.scanner._db_mark_alert_sent(self.sid)

    def callback(self, chat=-7, data=None):
        self.scanner.on_callback({"id": "c", "message": {"chat": {"id": chat}, "message_id": 2,
                                  "text": "(current: 115.85)"}, "data": data or f"take:{self.sid}"})

    def rows(self):
        return [tuple(r) for r in self.db.c.execute("SELECT action,price FROM decisions")]

    def test_other_chat_ignored(self):
        self.callback(chat=7)
        self.assertEqual(self.rows(), [])
        self.assertFalse(self.tg._post.called)

    def test_first_decision_wins(self):
        self.callback()
        self.callback(data=f"ignore:{self.sid}")
        self.assertEqual(self.rows(), [("take", 115.852)])

    def test_malformed_and_unknown_ignored(self):
        for data in ("take:abc", "ignore:0", "take:99", "invalid:1", "take:1:2", "take:999999999999999999999"):
            self.callback(data=data)
        self.assertEqual(self.rows(), [])

    def test_old_cards_still_work(self):
        sid = self.db.insert_signal(short_signal(), {}, {})
        self.scanner._db_mark_alert_sent(sid)
        self.callback(data=f"ignore:{sid}")
        self.assertEqual(self.rows(), [("ignore", 115.85)])


if __name__ == "__main__":
    unittest.main()
