#!/usr/bin/env bash
set -e
echo "=== offline unit tests ==="
python test_indicators.py
python test_setup_synthetic.py
python test_setup_negative.py
python test_db.py
python test_data_cache.py
python test_backtest_logic.py
python test_funnel.py
python test_alerts.py
python test_gate_snapshots.py
python test_research.py
python test_behaviour.py
python test_wick_forward.py
python -m unittest test_breakouts
echo ""
if [[ "${OFFLINE:-0}" == 1 ]]; then
    echo "=== offline mode, skipping Bybit connectivity ==="
else
    echo "=== connectivity (needs internet) ==="
    python test_bybit_connectivity.py
fi
echo ""
echo "=== backtest smoke (~2 min) ==="
python test_backtest_smoke.py
python -m unittest test_timing
python -m unittest test_early
python -m unittest test_context
python -m unittest test_shadow
python -m unittest test_breakaway
python -m unittest test_breakaway_actions
python -m unittest test_card_render
