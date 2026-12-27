from bybit import BybitClient

def main():
    c = BybitClient()
    insts = c.instruments()
    m = next((x for x in insts if x["symbol"] == "BTCUSDT"), None)
    assert m, "BTCUSDT not in instruments"
    fi = m.get("fundingInterval")
    print(f"fundingInterval: {fi!r}")
    if fi is not None:
        if int(fi) in (60, 120, 240, 480):
            print("  -> minutes OK")
        elif int(fi) in (3600, 7200, 14400, 28800):
            print("  -> SECONDS! Fix needed: 480.0/fi -> 28800.0/fi in engine.py, live.py, backtest.py")
        else:
            print(f"  -> unknown unit {fi}")
    print(f"launchTime: {m.get('launchTime')!r}")

    tk = c.tickers()
    t = next((x for x in tk if x["symbol"] == "BTCUSDT"), None)
    assert t, "BTCUSDT not in tickers"
    for k in ["turnover24h", "openInterest", "openInterestValue",
              "markPrice", "lastPrice", "fundingRate"]:
        if k not in t:
            print(f"MISSING ticker field: {k}")
    print(f"last={t['lastPrice']} turnover={t.get('turnover24h')} "
          f"funding={t.get('fundingRate')}")

    kl = c.klines("BTCUSDT", 60, 5)
    print(f"klines 1h: {len(kl)} close={kl[-1].close}")
    fh = c.funding_history("BTCUSDT", 5)
    print(f"funding: {len(fh)} latest={fh[-1] if fh else None}")
    oi = c.open_interest("BTCUSDT", "1h", 5)
    print(f"oi: {len(oi)} latest={oi[-1] if oi else None}")
    print("connectivity: PASS")

if __name__ == "__main__":
    main()
