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
