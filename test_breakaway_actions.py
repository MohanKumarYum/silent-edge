"""Offline tests for breakaway_actions.py (sizing, atomic CAS, quote guards, HTML safety, auth)."""
import threading
import unittest
from unittest.mock import Mock

from breakaway_actions import (
    ActionStore,
    PaperActionHandler,
    check_quote_guard,
    format_action_card,
    size_order,
    token_conflicts_with_live,
)


class SizingTests(unittest.TestCase):
    def test_tight_stop_capped_by_margin_leverage_notional(self):
        # Reproduces index.html ETHBTCUSDT bug: 0.37% stop + $50 risk would be $13,441 notional!
        # With $100 margin @ 5x ($500 notional cap), qty MUST be capped at $500 / 0.03226 = 15,499.
        res = size_order(
            entry=0.03226,
            stop=0.03214,
            margin_usd=100.0,
            leverage=5.0,
            max_risk_usd=50.0,
            qty_step="1",
            min_qty="1",
        )
        self.assertIsNone(res["error"])
        self.assertEqual(res["capped_by"], "notional")
        self.assertEqual(res["qty"], "15499")
        self.assertLessEqual(res["notional_usd"], 500.0)
        self.assertAlmostEqual(res["risk_usd"], 15499 * (0.03226 - 0.03214), places=2)

    def test_wide_stop_capped_by_max_risk_when_smaller_than_notional(self):
        # 5% stop with $10 max risk -> risk qty = 10 / 0.05 = 200 ($200 notional < $500 cap)
        res = size_order(
            entry=1.0,
            stop=0.95,
            margin_usd=100.0,
            leverage=5.0,
            max_risk_usd=10.0,
            qty_step="0.1",
            min_qty="1",
        )
        self.assertIsNone(res["error"])
        self.assertEqual(res["capped_by"], "risk")
        self.assertEqual(res["qty"], "200")
        self.assertAlmostEqual(res["notional_usd"], 200.0)

    def test_qty_step_rounding_and_min_max_bounds(self):
        # Floors to qtyStep=10 (never rounds up past notional cap)
        res = size_order(entry=0.0702, stop=0.07332, margin_usd=100.0, leverage=5.0, qty_step="10", min_qty="10")
        self.assertEqual(res["qty"], "7120")
        self.assertLessEqual(float(res["qty"]) * 0.0702, 500.0)

        # Below min_qty is rejected cleanly
        too_small = size_order(entry=1000.0, stop=990.0, margin_usd=10.0, leverage=1.0, qty_step="0.1", min_qty="0.1")
        self.assertIsNotNone(too_small["error"])
        self.assertIsNone(too_small["qty"])

        # Capped at max_qty
        capped = size_order(entry=0.001, stop=0.0009, margin_usd=100.0, leverage=5.0, qty_step="1", max_qty="1000")
        self.assertEqual(capped["qty"], "1000")
        self.assertEqual(capped["capped_by"], "max_qty")

    def test_invalid_inputs_rejected(self):
        for kwargs in (
            dict(entry=0.0, stop=1.0),
            dict(entry=1.0, stop=1.0),
            dict(entry=1.0, stop=0.9, margin_usd=0.0),
            dict(entry=1.0, stop=0.9, leverage=-5.0),
        ):
            res = size_order(**kwargs)
            self.assertIsNotNone(res["error"])


class QuoteGuardTests(unittest.TestCase):
    def test_uses_ask_for_long_and_bid_for_short(self):
        # LONG: entry 100, stop 98. Ask 100.3 is +0.3% drift (ok); Ask 100.8 is +0.8% (>0.5% reject)
        ok, px, msg = check_quote_guard("up", 100.0, 98.0, {"b": [["100.2", "10"]], "a": [["100.3", "10"]]}, 0.5)
        self.assertTrue(ok)
        self.assertEqual(px, 100.3)

        ok2, _, msg2 = check_quote_guard("up", 100.0, 98.0, {"b": [["100.2", "10"]], "a": [["100.8", "10"]]}, 0.5)
        self.assertFalse(ok2)
        self.assertIn("drift", msg2.lower())

        # LONG stop crossed at bid -> reject even if ask > stop
        ok3, _, msg3 = check_quote_guard("up", 100.0, 98.0, {"b": [["97.9", "10"]], "a": [["98.5", "10"]]}, 0.5)
        self.assertFalse(ok3)
        self.assertIn("stop", msg3.lower())

        # SHORT: entry 100, stop 102. Bid 99.7 is +0.3% adverse drift (ok); Bid 99.0 is +1.0% (>0.5% reject)
        ok4, px4, _ = check_quote_guard("down", 100.0, 102.0, {"b": [["99.7", "10"]], "a": [["99.8", "10"]]}, 0.5)
        self.assertTrue(ok4)
        self.assertEqual(px4, 99.7)

        ok5, _, msg5 = check_quote_guard("down", 100.0, 102.0, {"b": [["99.0", "10"]], "a": [["99.1", "10"]]}, 0.5)
        self.assertFalse(ok5)
        self.assertIn("drift", msg5.lower())

        # SHORT stop crossed at ask -> reject
        ok6, _, msg6 = check_quote_guard("down", 100.0, 102.0, {"b": [["101.8", "10"]], "a": [["102.1", "10"]]}, 0.5)
        self.assertFalse(ok6)
        self.assertIn("stop", msg6.lower())

    def test_missing_or_crossed_book_rejected(self):
        for bad in (None, {}, {"b": [], "a": []}, {"b": [["101", "1"]], "a": [["100", "1"]]}):
            ok, _, _ = check_quote_guard("up", 100.0, 98.0, bad, 0.5)
            self.assertFalse(ok)


class AtomicStoreAndHandlerTests(unittest.TestCase):
    def setUp(self):
        self.store = ActionStore(":memory:")
        self.addCleanup(self.store.close)
        self.now = 1_798_600_000_000
        self.alert = self.store.create(
            symbol="OROCHIUSDT",
            side="down",
            minutes=15,
            entry=0.0702,
            stop=0.07332,
            qty="7120",
            notional_usd=499.82,
            risk_usd=22.21,
            created_ms=self.now,
            ttl_sec=180,
        )

    def test_id_fits_telegram_and_bybit_limits(self):
        self.assertLessEqual(len(self.alert["id"]), 24)
        self.assertLessEqual(len(f"bw:go:{self.alert['id']}"), 64)
        self.assertLessEqual(len(self.alert["id"]), 36)

    def test_atomic_cas_blocks_concurrent_double_confirm(self):
        self.assertTrue(self.store.transition(self.alert["id"], ("pending",), "confirming", self.now + 1000))
        # Second transition from pending fails
        self.assertFalse(self.store.transition(self.alert["id"], ("pending",), "confirming", self.now + 1000))

        # Race 8 threads trying to claim confirming -> executing simultaneously
        wins = []
        barrier = threading.Barrier(8)
        def racer():
            barrier.wait()
            if self.store.transition(self.alert["id"], ("confirming",), "executing", self.now + 2000):
                wins.append(1)
        threads = [threading.Thread(target=racer) for _ in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(len(wins), 1)

    def test_handler_auth_two_step_expiry_and_html_escape(self):
        tg = Mock()
        book_fn = Mock(return_value={"b": [["0.0701", "100000"]], "a": [["0.0702", "100000"]]})
        clock = [self.now + 5_000]
        handler = PaperActionHandler(
            self.store, tg, allowed_user_ids={42}, get_book=book_fn, now_ms=lambda: clock[0]
        )

        # Unauthorised user rejected
        handler.handle_callback({
            "id": "cb0", "from": {"id": 999, "first_name": "Mallory"},
            "message": {"chat": {"id": -7}, "message_id": 10, "text": "card"},
            "data": f"bw:take:{self.alert['id']}",
        })
        tg.answer_callback.assert_called_with("cb0", "Not authorised", show_alert=True)
        self.assertEqual(self.store.get(self.alert["id"])["state"], "pending")

        # Empty allowlist fails closed
        closed_handler = PaperActionHandler(self.store, tg, allowed_user_ids=set(), get_book=book_fn)
        closed_handler.handle_callback({
            "id": "cb0b", "from": {"id": 42, "first_name": "Owner"},
            "message": {"chat": {"id": -7}, "message_id": 10, "text": "card"},
            "data": f"bw:take:{self.alert['id']}",
        })
        self.assertEqual(self.store.get(self.alert["id"])["state"], "pending")

        # Step 1: Take -> confirming (replaces buttons with Confirm / Cancel)
        handler.handle_callback({
            "id": "cb1", "from": {"id": 42, "first_name": "Owner"},
            "message": {"chat": {"id": -7}, "message_id": 10, "text": "card"},
            "data": f"bw:take:{self.alert['id']}",
        })
        self.assertEqual(self.store.get(self.alert["id"])["state"], "confirming")
        tg.edit_markup.assert_called_once()

        # Step 2: Confirm -> paper_filled (buttons cleared)
        handler.handle_callback({
            "id": "cb2", "from": {"id": 42, "first_name": "Owner"},
            "message": {"chat": {"id": -7}, "message_id": 10, "text": "card"},
            "data": f"bw:go:{self.alert['id']}",
        })
        final = self.store.get(self.alert["id"])
        self.assertEqual(final["state"], "paper_filled")
        self.assertAlmostEqual(final["fill_price"], 0.0701)
        tg.edit_message.assert_called_once()
        self.assertIn("PAPER FILLED", tg.edit_message.call_args.args[2])

        # Second tap on already-handled alert is ignored
        tg.edit_message.reset_mock()
        handler.handle_callback({
            "id": "cb3", "from": {"id": 42, "first_name": "Owner"},
            "message": {"chat": {"id": -7}, "message_id": 10, "text": "card"},
            "data": f"bw:go:{self.alert['id']}",
        })
        tg.edit_message.assert_not_called()

    def test_error_messages_are_html_escaped(self):
        tg = Mock()
        bad_book = Mock(side_effect=RuntimeError("API <bad> & 'quoted'"))
        handler = PaperActionHandler(
            self.store, tg, allowed_user_ids={42}, get_book=bad_book, now_ms=lambda: self.now + 5_000
        )
        self.store.transition(self.alert["id"], ("pending",), "confirming", self.now + 1000)
        handler.handle_callback({
            "id": "cb_err", "from": {"id": 42, "first_name": "Owner"},
            "message": {"chat": {"id": -7}, "message_id": 10, "text": "base <tag>"},
            "data": f"bw:go:{self.alert['id']}",
        })
        sent_html = tg.edit_message.call_args.args[2]
        self.assertIn("&lt;bad&gt; &amp;", sent_html)
        self.assertNotIn("<bad>", sent_html)
        self.assertEqual(self.store.get(self.alert["id"])["state"], "error")

    def test_expired_alert_refused(self):
        tg = Mock()
        handler = PaperActionHandler(
            self.store, tg, allowed_user_ids={42}, get_book=Mock(), now_ms=lambda: self.now + 200_000
        )
        handler.handle_callback({
            "id": "cb_exp", "from": {"id": 42, "first_name": "Owner"},
            "message": {"chat": {"id": -7}, "message_id": 10, "text": "card"},
            "data": f"bw:take:{self.alert['id']}",
        })
        self.assertEqual(self.store.get(self.alert["id"])["state"], "expired")
        self.assertIn("EXPIRED", tg.edit_message.call_args.args[2])

    def test_token_conflict_guard_and_dynamic_timeframe_card(self):
        self.assertTrue(token_conflicts_with_live({"TELEGRAM_BOT_TOKEN": "abc", "BREAKAWAY_TG_TOKEN": "abc"}))
        self.assertTrue(token_conflicts_with_live({"TG_TOKEN": "abc"}))
        self.assertFalse(token_conflicts_with_live({"TELEGRAM_BOT_TOKEN": "abc", "BREAKAWAY_TG_TOKEN": "xyz"}))

        txt = format_action_card("base", self.alert)
        self.assertIn("PAPER", txt)
        self.assertIn("7120", txt)
        self.assertIn("15m", txt)


if __name__ == "__main__":
    unittest.main()
