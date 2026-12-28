import os
from backtest import run

def main():
    trades = run(months=1, offline=os.environ.get("OFFLINE") == "1", symbols=["BTCUSDT", "ETHUSDT"])
    if trades is None:
        print("backtest returned None"); return
    print(f"smoke: {len(trades)} trades")
    if len(trades) == 0:
        print("WARNING: 0 trades — thresholds may be too tight")

if __name__ == "__main__":
    main()
