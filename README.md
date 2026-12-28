# silent-edge — Bybit perp alert system

## Setup
    cp .env.example .env       # then fill in TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID
    pip install -r requirements.txt

live.py reads .env itself. TG_TOKEN / TG_ALERTS / TG_WATCH also work; the watch chat
falls back to the alerts chat.

## Test order (run first!)
    bash run_tests.sh

## Live
    python live.py

## Backtest data (download once, reuse)
    python backtest.py download 12      # fill bt_data/ for 12 months (~10-15 min first time)
    python backtest.py download 12      # rerun any time: only new bars are fetched; safe to stop and resume

Only crypto USDT perpetuals that are trading now are downloaded. Bybit's stock, ETF,
commodity and forex perps and delisted coins are left out, and any cached files for them
are deleted on the next download. bt_data/ keeps 1h and 4h candles, funding and open
interest per symbol; later runs only fetch bars newer than the cache, or older ones if you
ask for more months.

## Backtest
    python backtest.py 6                # top up the cache, then backtest 6 months
    python backtest.py 6 --offline      # backtest from bt_data/ only, no network
    python backtest.py split            # out-of-sample test: first half vs second half of bt_data/
    python backtest.py split --set=trade_longs=true             # same, with one setting changed

Longs are switched off by default (trade_longs in config.py) because they lost money in
both halves of the split test; only short setups are alerted and backtested.

## Testing changes without fooling yourself
Decide on a change using PERIOD 1 of `python backtest.py split` only, then check it once
on PERIOD 2 without further tweaks. Keep it only if it also holds in PERIOD 2.
Checks: `bash run_tests.sh`, `python audit_mirror.py` (long/short symmetry on real data),
`python audit_fills.py <5m folder>` (replays trades on 5-minute candles).

## Offline rejection analysis

    source .venv/bin/activate
    OFFLINE=1 bash run_tests.sh
    python backtest.py split --trace
    python funnel_report.py

The offline test mode skips the external connectivity test and runs the smoke test
against the existing cache. The trace evaluates both directions in isolation. Only
configured directions enter the printed trade totals. No Telegram or live database
access is needed. Files under ignored bt_trace/ are replaced on each run. Wait for
split to finish before generating reports.

* period1.csv and period2.csv contain one row per turnover-qualified symbol, hour
  and direction. The earlier turnover failures are in periodN_floor.csv once per
  symbol-hour, shared by both directions. Windows use UTC close times in milliseconds.
  Universe exclusions and hours before warm-up are outside the denominator.
* stage records the terminal decision in **backtest** order. A takes priority,
  B runs only when A fails. For dual failures read both a_check and b_check.
  The unprefixed check is the final failed comparison. op is the passing operator,
  gap is absolute distance, gap_fraction divides by the absolute threshold
  (blank for zero). Short price comparisons use signed, mirrored detector prices.
  return24, return7d, rs_diff and btc_return12 are fractions, atr_pct is percent.
  Blank data means unavailable or unevaluated. Full liquidity checks follow setup
  detection, so turnover-qualified hours need not pass OI or listing rules.
* funnel.csv counts surviving hours. reasons.csv summarises rejection distributions.
  groups.csv compares simulated fills and rejects by regime, with a separate
  flat-BTC subset (non-BTC symbols, absolute BTC 12h move below 1%).
  These are model trades, not Telegram decisions.
* missed_moves.csv lists every rejected start reaching 3 hourly ATR in its direction
  within 72 hours from the signal close. hit3_hours gives first touch, mfe24/48/72
  give maximum favourable excursion in ATR. Starts overlap. A touch doesn't
  establish a tradable entry or a win. observed counts available future bars.
  Compare full windows only. Outcomes crossing the split are censored in reports.
* period1_near.csv replays setup misses within 20% of a nonzero numeric threshold.
  One check is waived per scenario, all subsequent gates and cooldowns remain.
  Only candidates passing remaining gates appear. Price-level trend, slope,
  reclaim and invalid target ordering are excluded. The minimum coil length is
  used for a range miss. near_summary.csv describes extra simulated fills, not
  the net change to a portfolio. No replay alters the ordinary signal list.

Use only Period 1 for investigation. Period 2 has no near-miss replay or tuning reports.
