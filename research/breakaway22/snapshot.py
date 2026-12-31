"""Preserve the original session windows after a historical backfill."""
import pandas as pd
from pathlib import Path

def snapshot(db,table):
    if table=='candles_1m':
        bounds=pd.read_csv(Path(__file__).resolve().parents[1] / "data" / "breakaway22" / ('session_bounds.csv'))
        return pd.concat([pd.read_sql("SELECT * FROM candles_1m WHERE symbol=? AND ts>=? AND ts<1798664460000",
                                      db,params=(r.symbol,r.lo)) for r in bounds.itertuples()],ignore_index=True)
    return pd.read_sql("""SELECT * FROM candles_1d WHERE symbol IN
            (SELECT DISTINCT symbol FROM alert_metrics) AND ts>=1793404800000
            AND ts<1798588800000""",db)
