"""Offline unit tests for card_render.py (HTML card generation, escaping, graceful fallback)."""
import unittest
from unittest.mock import patch

from card_render import build_card_html, card_caption, render_card_png


class CardRenderTests(unittest.TestCase):
    def sample(self, **overrides):
        base = dict(
            side="down",
            minutes=5,
            kind="initial",
            t=1_798_603_200_000,
            move=-2.94,
            price=0.0702,
            stop=0.07332,
            risk_pct=4.44,
            levels={"5h": 0.07157, "4h": 0.07096},
            near=5,
            multiple=3.32,
            turnover=844_000.0,
        )
        base.update(overrides)
        return base

    def test_html_contains_design_sections_and_escapes_symbol(self):
        book = {"b": [["0.06989", "105880"]], "a": [["0.07000", "62857"]]}
        doc, h = build_card_html("OROCHIUSDT", self.sample(), book)
        self.assertGreaterEqual(h, 400)
        for token in (
            'class="card short"', "OROCHIUSDT", "5m HEADS-UP", "INITIAL",
            "0.0702", "0.07332", "Risk to stop 4.44%", "Book depth", "Thin turnover",
        ):
            self.assertIn(token, doc)

        esc_doc, _ = build_card_html("BAD<SYM>&", self.sample(), None)
        self.assertIn("BAD&lt;SYM&gt;&amp;", esc_doc)
        self.assertNotIn("BAD<SYM>", esc_doc)

    def test_clean_card_omits_flags_and_missing_stop_hides_risk_bar(self):
        book = {"b": [["100.0", "500"]], "a": [["100.05", "500"]]}
        clean = self.sample(side="up", move=1.5, price=100.0, stop=99.0, risk_pct=1.0,
                            levels={"5h": 99.5}, turnover=50_000_000.0)
        doc, _ = build_card_html("CLEANUSDT", clean, book)
        self.assertNotIn('<div class="flags', doc)
        self.assertIn('class="card long"', doc)

        no_stop_doc, _ = build_card_html("TESTUSDT", self.sample(stop=None, risk_pct=None), None)
        self.assertNotIn('class="risk"', no_stop_doc)
        self.assertIn("Stop loss unavailable", no_stop_doc)

    def test_caption_and_missing_chrome_fallback(self):
        cap = card_caption("OROCHIUSDT", self.sample())
        self.assertIn("OROCHIUSDT", cap)
        self.assertIn("<code>0.0702</code>", cap)
        self.assertIn("<code>0.07332</code>", cap)
        with patch("card_render.find_chrome", return_value=None):
            self.assertIsNone(render_card_png("OROCHIUSDT", self.sample(), None))


if __name__ == "__main__":
    unittest.main()
