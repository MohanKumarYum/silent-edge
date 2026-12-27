# silent-edge — Bybit perp alert system

## Setup
    export TG_TOKEN=...        # @BotFather token
    export TG_ALERTS=-100...   # alerts channel
    export TG_WATCH=-100...    # watchlist channel
    pip install -r requirements.txt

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
