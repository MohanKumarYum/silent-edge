#!/usr/bin/env bash
set -e
echo "=== offline unit tests ==="
python test_indicators.py
python test_setup_synthetic.py
python test_setup_negative.py
python test_db.py
python test_data_cache.py
python test_backtest_logic.py
echo ""
echo "=== connectivity (needs internet) ==="
python test_bybit_connectivity.py
echo ""
echo "=== backtest smoke (~2 min) ==="
python test_backtest_smoke.py
