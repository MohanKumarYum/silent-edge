# Breakaway price alerts

A separate Bybit USDT perpetual scanner for both upside and downside
breaks. This is price discovery. No trade execution, position sizing,
Take/Ignore callbacks or changes to the core short strategy.

## Start

From the repository root use one of these commands. Run only one live
instance. The existing scanner can keep running independently.

| Purpose | Command |
|---|---|
| Local MAGMA replay, last 72 cached hours | `.venv/bin/python breakaway.py` |
| Other local chart | `.venv/bin/python breakaway.py --symbol SOLUSDT --hours 24` |
| Public market feed, terminal only | `caffeinate -i .venv/bin/python breakaway.py --live` |
| Public feed with highlighted Telegram messages | `caffeinate -i .venv/bin/python breakaway.py --live --telegram` |
| Include quieter alerts on Telegram | `caffeinate -i .venv/bin/python breakaway.py --live --telegram --all-breaks` |

Live modes require public market connectivity. Telegram reads the same
.env credentials as live.py and does not poll updates. Previews go to
the watch chat and 15-minute breaks go to the alerts chat. The watch
chat defaults to the alerts chat if unset. There is no daily cap. A
broad move can produce many messages. Terminal mode never sends Telegram.
Stop just the Breakaway terminal with Ctrl-C.

## What triggers a card?

The scanner checks all trading crypto USDT perpetual contracts available
from the project's Bybit instrument filter. After each five-minute close
it checks a strict crossing from the previous close above resistance or
below support. Equality and a wick alone do not count. It needs five
continuous hours of history before the candidate candle. Thresholds use
only completed bars available before that candle started.

* Levels are the preceding five hours, previous completed UTC-aligned
  four-hour candle and previous 1, 3, 7 and 20 complete UTC days.
  Shorter listings use available levels. Multiple horizons can refer to
  the same price. The card counts prior 15-minute blocks whose extremes
  were within 0.2% of the five-hour level. This is context only.
* A five-minute heads-up requires a move in the breakout direction and
  either a 2% candle move or a daily level break. Fifteen-minute breaks
  have no minimum speed. A coincident 15-minute card takes priority.
  Neither stage requires the other. No retest is required.
* Every emitted card is logged locally. By default `--telegram` forwards
  candles with an absolute move of at least 2% or crossings of at least
  two distinct daily prices. `--all-breaks` removes this routing filter.
  These are initial visibility settings, not validated profit thresholds.
* Each symbol, direction and stage has its own repeat history. A two-hour
  repeat window allows a newly crossed daily horizon immediately or a new
  five-hour level beyond the last alert close after one hour. Another
  same-direction alert within 24 hours is labelled continuation. A
  continuation label does not verify uninterrupted trend or profitability.
* Volume compares contract units with the median of the preceding 20
  equal-duration candles. Turnover under 15M USDT is flagged. Neither
  measure blocks an alert. Spread over 0.2% or displayed depth under
  10,000 USDT on either side is flagged. Depth uses up to 50 levels within
  0.5% of each best quote. The book is sampled after detection. Displayed
  amounts can change before execution. Missing book data is reported.

## Operations and limits

The first public scan requests five-minute and daily history per symbol.
Subsequent passes refresh recent five-minute bars and cache daily levels
until midnight UTC. Instrument lists refresh hourly. Ticker changes
prioritize the request queue, never eligibility. This is close-based
REST polling. Delivery can lag the close, particularly at startup.
Late symbol results beyond the next five-minute boundary are skipped.
There is no catch-up for missed scans or automatic Telegram resend.
The terminal summarizes errors per pass. The alert time is the candle
close in UTC, not the time of receipt.

Replay reads the sibling FlowPilot SQLite candles table in read-only mode,
or a database specified by `--database`. CSVs and separate console.db and
telegram.db ledgers are under `bt_trace/breakaway/`. Each event is
reserved before delivery to avoid duplicate retries after a restart.
Status recorded means delivery has not been verified. Check failed
deliveries in the terminal or ledger. No writes to silent-edge.db,
FlowPilot or the backtest cache.

## MAGMA replay on 30 December 2026

| Sydney close | Observation | Price |
|---|---|---:|
| 27 Dec 13:35 | Downside heads-up that reversed | 0.1972 |
| 27 Dec 13:55 | Upside heads-up over 0.2026 and 0.2064 | 0.2174 |
| 27 Dec 14:00 | 15m close above the prior 1/3/7/20-day highs | 0.2463 |
| 29 Dec 21:30 | 15m continuation through 1.1826 | 1.2012 |

Only the later part of the day had a full 24h of five-minute candles
in this local extract. Earlier turnover was marked unavailable. MAGMA
informed the settings. These results demonstrate detection, not an
independent estimate of performance. The scanner cannot know in advance
whether a level will hold or a breakout will reverse.
