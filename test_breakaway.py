import unittest
from unittest.mock import Mock, patch
import sqlite3
from models import Candle
from breakaway import detect, FIVE, HOUR, DAY, ledger, reserve, card, card_markup, depth, notify


class TestBreakaway(unittest.TestCase):
    def setUp(self):
        self.t = 30*DAY + 9*FIVE
        self.rows = [Candle(self.t-i*FIVE,100,101,99,100,10,1000) for i in range(300,0,-1)]
        self.days = [Candle(self.t//DAY*DAY-i*DAY,100,102,98,100,0,0) for i in range(20,0,-1)]
        self.rows[-1].high = 104
        self.rows[-1].close = 103
        self.rows[-1].volume = 1

    def test_price_only(self):
        x = detect(self.rows,self.days,self.t,15)
        self.assertEqual(x['side'],'up')
        self.assertIn('20d',x['levels'])
        self.assertLess(x['multiple'],1)
        text=card('TEST',x,None)
        self.assertIn('Thin',text)
        self.assertNotIn('<a href=',text)
        self.assertNotIn('\x1b[',text)
        tg=card('TEST',x,None,channel='telegram')
        self.assertIn('<a href="https://www.bybit.com/trade/usdt/TEST?interval=15">TEST</a>',tg)
        self.assertIn('▲ LONG',tg)
        self.assertIn('<i>',tg)
        self.assertIn('<b>Entry</b>',tg)
        self.assertIn('<code>103</code>',tg)
        self.assertIn('<b>Stop</b>',tg)
        self.assertIn('/ 5%',tg)
        self.assertIn('<b>Breaks</b>',tg)
        self.assertIn('<blockquote>',tg)
        terminal=card('TEST',x,None,channel='terminal')
        self.assertIn('\x1b]8;;https://www.bybit.com/trade/usdt/TEST?interval=15\x1b\\TEST\x1b]8;;\x1b\\',terminal)
        self.assertIn('https://www.bybit.com/trade/usdt/TEST?interval=15',terminal)
        self.assertIn('▲ LONG',terminal)
        self.assertIn('/ 5%',terminal)
        # Header line stays compact and is not split by the raw URL
        header_line=terminal.splitlines()[1]
        self.assertNotIn('(https://',header_line)
        self.assertIn('+3.00%',header_line)
        five=detect(self.rows,self.days,self.t,5)
        self.assertIsNotNone(five)
        self.assertIn('https://www.bybit.com/trade/usdt/TEST?interval=5',card('TEST',five,None,channel='telegram'))
        self.assertIn('https://www.bybit.com/trade/usdt/TEST?interval=5',card('TEST',five,None,channel='terminal'))

    def test_telegram_chart_button_markup(self):
        x=detect(self.rows,self.days,self.t,15,tick='0.25')
        kb=card_markup('TESTUSDT',x)
        self.assertIn('inline_keyboard',kb)
        self.assertEqual(len(kb['inline_keyboard']),2)
        copy_row=kb['inline_keyboard'][0]
        self.assertEqual(copy_row[0]['copy_text'],{'text':'103'})
        self.assertEqual(copy_row[1]['copy_text'],{'text':'98.25'})
        chart_btn=kb['inline_keyboard'][1][0]
        self.assertEqual(chart_btn['url'],'https://www.bybit.com/trade/usdt/TESTUSDT?interval=15')
        self.assertIn('15m',chart_btn['text'])
        # Without stop, only Copy Entry button appears in row 1
        no_stop=dict(x,stop=None,risk_pct=None)
        self.assertEqual(len(card_markup('TESTUSDT',no_stop)['inline_keyboard'][0]),1)
        tg=Mock(watch_chat='-1',alerts_chat='-2')
        # Photo render succeeds -> uses send_photo with caption + copy/chart markup
        with patch('bybit.BybitClient._get',side_effect=RuntimeError('offline')), \
             patch('card_render.render_card_png',return_value=b'\x89PNG\r\n\x1a\nimg'), \
             patch('builtins.print'):
            notify('TESTUSDT',x,tg)
        tg.send_photo.assert_called_once()
        self.assertEqual(tg.send_photo.call_args.kwargs['reply_markup'],kb)
        tg.send.assert_not_called()

        # Photo render unavailable -> gracefully falls back to HTML text card + markup
        tg2=Mock(watch_chat='-1',alerts_chat='-2')
        with patch('bybit.BybitClient._get',side_effect=RuntimeError('offline')), \
             patch('card_render.render_card_png',return_value=None), \
             patch('builtins.print'):
            notify('TESTUSDT',x,tg2)
        tg2.send.assert_called_once()
        self.assertEqual(tg2.send.call_args.kwargs['reply_markup'],kb)
        tg2.send_photo.assert_not_called()

    def test_wick_and_equality(self):
        self.rows[-1].close=101
        self.assertIsNone(detect(self.rows,self.days,self.t,15))
        self.rows[-1].close=100
        self.assertIsNone(detect(self.rows,self.days,self.t,15))

    def test_mirror(self):
        self.rows[-1].close=97
        self.rows[-1].low=96
        self.assertEqual(detect(self.rows,self.days,self.t,15)['side'],'down')

    def test_cutoff(self):
        a=detect(self.rows,self.days,self.t,15)
        self.rows.append(Candle(self.t,100,500,5,100,100,100))
        self.days.append(Candle(self.t//DAY*DAY,1,500,1,1,1,1))
        self.assertEqual(a,detect(self.rows,self.days,self.t,15))
        del self.rows[-6]
        self.assertIsNone(detect(self.rows,self.days,self.t,15))

    def test_restart(self):
        db=ledger(':memory:')
        self.addCleanup(db.close)
        a=detect(self.rows,self.days,self.t,15)
        self.assertEqual(reserve(db,'X',a),'initial')
        self.assertIsNone(reserve(db,'X',a))
        self.assertIsNone(reserve(db,'X',dict(a,t=self.t+3*FIVE)))
        self.assertEqual(reserve(db,'X',dict(a,t=self.t+24*FIVE)),'continuation')
        self.assertEqual(reserve(db,'Y',a),'initial')

    def test_fresh_level(self):
        db=ledger(':memory:')
        self.addCleanup(db.close)
        a=detect(self.rows,self.days,self.t,15)
        reserve(db,'X',dict(a,t=self.t-HOUR,price=99,levels={'5h':98}))
        self.assertEqual(reserve(db,'X',dict(a,levels={'5h':101})),'continuation')

    def test_stop_and_quotes(self):
        x=detect(self.rows,self.days,self.t,15,tick="0.25")
        self.assertEqual(x['stop'],98.25)
        self.assertAlmostEqual(x['risk_pct'],100*4.75/103)
        book={'b':[['104','500']], 'a':[['104.25','500']]}
        text=card('TEST',x,book)
        for part in ('Entry','103','Ask 104.25','Stop','98.25','4.61%','5.76%','Extended','UTC'):
            self.assertIn(part,text)
        self.assertNotIn('TP',text)
        self.assertIn('invalidated',card('TEST',x,{'b':[['97','500']],'a':[['97.25','500']]}))

    def test_clean_card_omits_warnings(self):
        for r in self.rows:
            r.turnover = 100_000
        x=detect(self.rows,self.days,self.t,15,tick='0.25')
        book={'b':[['103.05','500']], 'a':[['103.10','500']]}
        for ch in ('plain','telegram','terminal'):
            out=card('CLEANUSDT',x,book,channel=ch)
            self.assertNotIn('⚠',out)
            self.assertNotIn('Flags',out)
            self.assertNotIn('<blockquote>',out)
            self.assertNotIn('TP',out)
        self.assertIn('🟩',card('CLEANUSDT',x,book,channel='telegram'))
        self.assertIn('🟥',card('CLEANUSDT',x,book,channel='telegram'))

    def test_short_stop(self):
        self.rows[-1].close=97
        self.rows[-1].low=96
        x=detect(self.rows,self.days,self.t,5,tick='0.25')
        self.assertEqual(x['stop'],104.75)
        text=card('TEST',x,{'b':[['96','500']],'a':[['96.25','500']]})
        self.assertIn('Bid 96',text)
        self.assertIn('Wide stop',text)
        self.assertIn('104.75',card('TEST',x,None))

    def test_trigger_range_and_quote_return(self):
        self.rows[-3].low=92
        x=detect(self.rows,self.days,self.t,15)
        self.assertAlmostEqual(x['stop'],91.3)
        self.assertIn('back inside',card('X',x,{'b':[['100','500']],'a':[['100.5','500']]}))
        self.assertAlmostEqual(detect(self.rows,self.days,self.t,5)['stop'],99-.35*(2+7/14*13/14))

    def test_impossible_stop(self):
        self.rows[-1].low=.01
        x=detect(self.rows,self.days,self.t,15)
        self.assertIsNone(x['stop'])
        self.assertIn('Stop loss unavailable',card('X',x,None))

    def test_depth(self):
        bid,ask=depth({'b':[['100','5'],['99','5']],'a':[['100.1','10'],['101','10']]})
        self.assertAlmostEqual(bid,500)
        self.assertAlmostEqual(ask,1001)
