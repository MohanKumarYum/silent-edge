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

Telegram sends a locally rendered 2x Retina PNG card (~81 KB via
`card_render.py` and installed headless Chrome) with a 1-line HTML
lock-screen caption and a two-row inline keyboard: native Telegram
`copy_text` buttons for Entry and Stop on row 1, and an
`Open 5m/15m Bybit chart` URL button on row 2. None of these buttons
require callback polling. If Chrome rendering fails or times out,
delivery falls back automatically to the HTML text card with the same
buttons. Terminal cards render an aligned ANSI layout (respecting
`NO_COLOR`) with a risk bar, bid/ask depth bar, OSC 8 hyperlink on the
symbol, and the full chart URL on the bottom line.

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

## APRUSDT owner screenshot · 30 December 2026

The owner shared a live 15-minute continuation card for APRUSDT at
2026-12-30 00:00 UTC. It reported a +3.22% candle, entry reference
0.02600, ask 0.02607, stop 0.02461, and crossings of 5h 0.02552 and
20d 0.02585. Volume was 15.91× its recent median. Trailing turnover was
$2.143M and flagged thin; spread was 0.115%, with $12,452 bids and
$14,987 asks inside ±0.5%. One prior 15m block was near the 5h level.
The alert did not list 7d as a crossed level; treat the owner's visual
seven-day-high interpretation as unconfirmed by this card.

At 23:59:26 UTC, an owner 1m screenshot showed O 0.02555, H 0.02612,
L 0.02555, C 0.02603 with 33 seconds remaining in the candle. A daily
chart screenshot just after 00:00 UTC showed a new candle near 0.02600
and a displayed 24h high of 0.02699. These screenshots do not establish
the exact seven-day resistance level; no independent live quote was
queried in this review.

A later 5m screenshot showed O 0.02600, H 0.02655, L 0.02578,
C 0.02611. The owner suggested that a test and hold of the prior 5m
candle low could precede continuation. This is a single visual example,
not evidence that the cue works. No strategy rule changed. Any study
should define the low, retest tolerance, hold condition, and outcome
window before measuring all comparable Breakaway events.

## Reading an alert

Start with direction, candle duration and time. The time printed on the
card is the candle close in UTC. On 29 December in Sydney, 10:30 UTC
was 9:30 pm. The chart labels that 15-minute candle by its 9:15 pm open.

Example from the local MAGMA replay, with the cached price increment.

```text
🟢 UP / LONG · MAGMAUSDT · BREAKOUT CLOSE
CONTINUATION · 2026-12-29 10:30 UTC
15m candle +6.03%
Entry reference 1.2012
Stop loss 1.1106 (7.54% from close)
⚠ Wide stop
Above 5h 1.1826
1 prior 15m blocks near that level
Volume 3.44× recent median
24h turnover $362,700,119
⚠ Order book unavailable
```

| Label | Meaning |
|---|---|
| UP / LONG | A candle closed above one or more previous highs. |
| DOWN / SHORT | A candle closed below one or more previous lows. |
| HEADS-UP | A five-minute candle already closed through a level. The 15-minute close could still reverse. |
| BREAKOUT CLOSE | A 15-minute candle closed through a level. This confirms the crossing only. |
| INITIAL | First emitted card in that symbol, direction and duration in the past 24 hours of this ledger. |
| CONTINUATION | A later emitted card in the same direction and duration within 24 hours. The earlier signal may already have failed. |
| Candle % | Change from that candle's open to close. This differs from distance above resistance or distance to the stop. |
| Above / Below | The listed historical prices were crossed. 5h is a rolling five-hour range. 4h is the last complete aligned four-hour candle. 1d, 3d, 7d and 20d use complete UTC days. Several periods can share one price. |
| Prior 15m blocks | Number of 15-minute blocks in the preceding five hours with an extreme within 0.2% of the 5h level. Adjacent blocks may represent one test. |
| Volume | Units traded in the signal candle relative to the median of the preceding 20 candles of that duration. |
| Turnover | Approximate USDT value traded over the trailing 24 hours. Below $15M triggers a warning only. |
| Spread and depth | The spread is the gap between best bid and ask. Bids are displayed buying interest and asks are displayed selling interest. The card sums up to 50 levels within 0.5% of each best quote. |

### Entry and stop

The entry reference is the signal candle close. The ask for a long or bid
for a short is a later snapshot when the live card is prepared. The second
stop distance uses that quote. Neither price guarantees a fill. Without a
valid book, the reference and stop remain visible and the quote is omitted.

For an upside break, the stop is below the lowest price of the entire
signal candle. For a downside break, it is above the highest price.
The buffer is the larger of 0.15% of the reference and 0.35 times the
14-period average true range computed from the prior 20 candles of the
same duration. The trigger candle is excluded from that volatility
calculation. Round down for longs and up for shorts to the exchange
tick when known. Replays use cached instrument increments, which may
differ from historical ones. A nonpositive stop is shown as unavailable.

Distance is the absolute gap to the stop divided by the reference or
quote. It excludes trading costs, slippage, leverage and position size.
The scanner sends information only. It does not place a stop, manage an
existing position, or replace a previous stop on a continuation card.

| Warning | Interpretation |
|---|---|
| Wide stop | The close or current quote is more than 6% from the stop. |
| Extended since close | The quote has moved further in the breakout direction by at least one quarter of the original stop distance. |
| Price back inside a broken level | The best bid for an upside break, or best ask for a downside break, has crossed back to at least one listed level. |
| Setup invalidated at current quote | The bid for a long is at or below the stop, or the ask for a short is at or above it. Intermediate price movements are not monitored by this check. |
| Wide spread or shallow book | Spread above 0.2% or less than $10,000 visible on either side within the measured depth. |
| Order book unavailable | No usable snapshot, including during offline replay. |

These warnings never suppress a detection. The stop convention has been
checked for arithmetic and direction. Its trading performance is untested.

## Live-ledger audit · 30 December 2026

A local incremental script at `bt_trace/breakaway/session_audit.py`
reads `telegram.db` (or `console.db`) in read-only mode, syncs closed 1m
(`limit=1000`) and daily candles into `bt_trace/breakaway/audit_store.db`,
resamples complete 5m and 15m bars locally, and writes
`bt_trace/breakaway/session_audit_latest.csv` and
`bt_trace/breakaway/session_audit_latest.html`.

Run `.venv/bin/python bt_trace/breakaway/session_audit.py` after
collecting alerts (use `--offline` to rescore cached candles without
network calls).

Summary of the 30 December 2026 3.5-hour audit (`n = 432` alerts across
267 symbols, `22:50 UTC` Dec 29 to `02:21 UTC` Dec 30, `$100` margin at
`5x` leverage = `$500` notional, `0.055%` taker fee per side, next 1m
open entry, SL wins ties):

| Slice | Alerts | SL hit | Hit +1R | MTM net | +2% TP | 5m trail |
|---|---:|---:|---:|---:|---:|---:|
| All scored | 432 | 39.6% | 29.2% | -$602.78 | -$279.73 | -$361.38 |
| Focus (`\|mv\| >= 2%` or `>= 2d`) | 45 | 46.7% | 17.8% | -$412.18 | -$17.34 | -$219.16 |
| UP multi-day (`3d/7d/20d`) + `SL <= 2.5%` | 26 | 46.2% | 76.9% | +$108.05 | +$71.63 | +$223.19 |
| UP continuation + `SL <= 3%` | 96 | 27.1% | 31.2% | +$52.24 | -$4.06 | +$69.68 |
| UP `highest=5h` | 117 | 41.9% | 32.5% | -$268.21 | -$118.48 | -$210.82 |
| DOWN all | 153 | 39.2% | 17.0% | -$532.61 | -$196.23 | -$307.38 |
| DOWN `highest=20d` | 13 | 53.8% | 30.8% | -$72.67 | +$28.57 | -$32.10 |

The causal 5m retest-and-hold cue triggered on 146 of 432 alerts and
underperformed immediate entry (`-$60.71` vs `-$18.55` MTM). These
numbers are exploratory observations from a single 3.5-hour window; no
production rules or routing thresholds changed. See [AUDIT](../AUDIT.md)
for concentration checks and full breakdown.
