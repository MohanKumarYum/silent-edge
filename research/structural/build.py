"""Replay frozen multi-day breakout protocol on Batch 2, using SQLite read-only."""
from __future__ import annotations
import collections
import sys
from pathlib import Path
import numpy as np
import pandas as pd
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'history'))
from reader import connect

MIN = 60_000
DAY = 1_440
START = int(pd.Timestamp('2026-10-02T00:00:00Z').timestamp() // 60)
END = int(pd.Timestamp('2026-12-30T22:00:00Z').timestamp() // 60)
BASE = START - 300
LEVELS = (3, 7, 20)
HOLDS = (60, 240, 1440)

def make_array(db, sym, start, end):
    a = np.full((end - start, 6), np.nan, dtype=np.float64)
    rows = db.execute('''SELECT ts,open,high,low,close,volume,turnover FROM candles_1m
                         WHERE symbol=? AND ts>=? AND ts<? ORDER BY ts''',
                      (sym, start * MIN, end * MIN)).fetchall()
    if rows:
        q = np.asarray([tuple(r) for r in rows], dtype=np.float64)
        ii = (q[:, 0] // MIN).astype(np.int64) - start
        good = (ii >= 0) & (ii < len(a))
        a[ii[good]] = q[good, 1:]
    return a

def safe_state(btc, t):
    j = t - BASE
    close = btc[j - 60:j + 1, 3]
    if len(close) != 61 or not np.isfinite(close).all() or np.any(close <= 0):
        return 'missing', np.nan, np.nan
    lr = np.diff(np.log(close))
    ret = (close[-1] / close[0] - 1) * 100
    rv = np.sqrt(np.square(lr * 100).sum())
    regime = 'dump' if ret < -.3 else 'rise' if ret > .3 else 'quiet' if rv < .4 else 'chop'
    return regime, ret, rv

def outcomes(events, arrays):
    out, missing = [], collections.Counter()
    for e in events:
        a = arrays[e['symbol']]
        side, entry, stop, risk, en = e['side'], e['entry'], e['stop'], e['risk'], e['entry_i']
        common_path = a[en:en + 240]
        common_ok = e['t'] + 241 <= END and len(common_path) == 240 and np.isfinite(common_path[:, :5]).all()
        if not common_ok:
            missing['common_240_censored' if e['t'] + 241 > END else 'common_240_gap'] += 1
        for horizon in HOLDS:
            # 60/240m share the common complete 240m pool; 1d has its own pool.
            if horizon <= 240 and not common_ok:
                continue
            if horizon == 1440 and e['t'] + horizon + 1 > END:
                missing['hold_1440_censored'] += 1
                continue
            last = en + horizon - 1
            path = a[en:last + 1]
            if len(path) != horizon or not np.isfinite(path[:, :5]).all():
                missing[f'hold_{horizon}'] += 1
                continue
            exit_px = path[-1, 3]
            sizes = (('fixed100', 100.), ('fixed500', 500.), ('risk500', e['risk_size']),
                     ('capacity', e['capacity_size']))
            for sizing, size in sizes:
                if size <= 0 or not np.isfinite(size):
                    continue
                gross = size * side * (exit_px / entry - 1)
                fees = .00055 * size * (1 + exit_px / entry)
                slip = .0005 * size * (1 + exit_px / entry)
                out.append({**e, 'hold': horizon, 'policy': 'hold', 'sizing': sizing,
                            'size': size, 'exit': exit_px, 'gross': gross, 'fees': fees,
                            'net': gross - fees, 'net_2xfee': gross - 2 * fees,
                            'net_slip5': gross - fees - slip})
        horizon = 240
        if not common_ok:
            continue
        last = en + horizon - 1
        path = a[en:last + 1]
        if len(path) != horizon or not np.isfinite(path[:, :5]).all():
            missing['target_240'] += 1
            continue
        for target_r in (1., 2.):
            target = entry * (1 + side * risk * target_r)
            hit, exit_px = None, path[-1, 3]
            for k, bar in enumerate(path):
                op, hi, lo = bar[:3]
                stop_hit = lo <= stop if side == 1 else hi >= stop
                target_hit = hi >= target if side == 1 else lo <= target
                if stop_hit:
                    exit_px = min(op, stop) if side == 1 else max(op, stop)
                    hit = ('stop', k + 1); break
                if target_hit:
                    exit_px = target
                    hit = ('target', k + 1); break
            for sizing, size in (('fixed500', 500.), ('risk500', e['risk_size'])):
                gross = size * side * (exit_px / entry - 1)
                fees = .00055 * size * (1 + exit_px / entry)
                slip = .0005 * size * (1 + exit_px / entry)
                out.append({**e, 'hold': 240, 'policy': f'R{int(target_r)}', 'sizing': sizing,
                            'size': size, 'exit': exit_px, 'gross': gross, 'fees': fees,
                            'net': gross - fees, 'net_2xfee': gross - 2 * fees,
                            'net_slip5': gross - fees - slip,
                            'touch': hit[0] if hit else 'time',
                            'touch_min': hit[1] if hit else 240})
    return pd.DataFrame(out), missing

def main():
    db = connect()
    syms = [r['symbol'] for r in db.execute('''SELECT DISTINCT symbol FROM sync_coverage
        WHERE batch=2 AND dataset='candles_1m' AND symbol!='BTCUSDT' ORDER BY symbol''')]
    arrays = {'BTCUSDT': make_array(db, 'BTCUSDT', BASE, END + 1441)}
    events, miss = [], collections.Counter()
    day0, day1 = START // DAY + 1, END // DAY
    for si, sym in enumerate(syms, 1):
        a = make_array(db, sym, BASE, END + 1441)
        arrays[sym] = a
        ds = db.execute('''SELECT ts,high,low FROM candles_1d WHERE symbol=? AND ts>=? AND ts<? ORDER BY ts''',
                        (sym, (day0 - 21) * DAY * MIN, (day1 + 1) * DAY * MIN)).fetchall()
        daily = {int(r['ts'] // (DAY * MIN)): (r['high'], r['low']) for r in ds}
        for n in LEVELS:
            for day in range(day0, day1):
                if any(d not in daily for d in range(day - n, day)):
                    miss[f'daily_n{n}'] += 1
                    continue
                hi = max(daily[d][0] for d in range(day - n, day))
                lo = min(daily[d][1] for d in range(day - n, day))
                st, en = max(START, day * DAY), min(END, (day + 1) * DAY)
                for side, level in ((1, hi), (-1, lo)):
                    found = None
                    first = st + ((4 - st) % 5)
                    for t in range(first, en, 5):
                        j = t - BASE
                        block = a[j - 4:j + 1, :5]
                        prev = a[j - 9, 3]
                        if len(block) != 5 or not np.isfinite(block).all() or not np.isfinite(prev):
                            continue
                        close = block[-1, 3]
                        crossed = close > level and prev <= level if side == 1 else close < level and prev >= level
                        if crossed:
                            found = (t, block); break
                    if found is None:
                        continue
                    t, block = found
                    j = t - BASE
                    entry_i = j + 1
                    entry, turnover = a[entry_i, 0], a[entry_i - 30:entry_i, 5]
                    if not np.isfinite(entry) or entry <= 0:
                        miss['entry'] += 1; continue
                    stop = float(block[:, 2].min() if side == 1 else block[:, 1].max())
                    risk = side * (entry - stop) / entry
                    if not np.isfinite(risk) or risk <= 0:
                        miss['risk'] += 1; continue
                    if len(turnover) != 30 or not np.isfinite(turnover).all():
                        miss['capacity'] += 1; cap = 0.
                    else:
                        cap = max(0., .01 * float(turnover.mean()))
                    regime, btc60, rv60 = safe_state(arrays['BTCUSDT'], t)
                    if regime == 'missing': miss['btc_state'] += 1
                    events.append(dict(symbol=sym, side=side, t=t, day=day, n=n, level=level,
                                       entry=entry, stop=stop, risk=risk,
                                       risk_size=min(500., 5. / risk), capacity_size=min(500., cap),
                                       turnover30=float(turnover.mean()) if np.isfinite(turnover).all() else np.nan,
                                       regime=regime, btc60=btc60, rv60=rv60, entry_i=entry_i))
        if si % 50 == 0:
            print(f'symbols {si}/{len(syms)} events={len(events)} missing={dict(miss)}', flush=True)
    db.close()
    e = pd.DataFrame(events)
    if e.empty: raise RuntimeError('No breakout events were reconstructed')
    cc = e.groupby(['t', 'side']).symbol.nunique()
    e['cluster_n'] = [int(cc.loc[(r.t, r.side)]) for r in e.itertuples()]
    e['crowding'] = np.where(e.cluster_n == 1, 'isolated', np.where(e.cluster_n <= 3, 'small', 'crowded'))
    res, outmiss = outcomes(events, arrays)
    res = res.merge(e[['symbol', 'side', 't', 'n', 'cluster_n', 'crowding']],
                    on=['symbol', 'side', 't', 'n'], how='left', validate='many_to_one')
    miss.update(outmiss)
    outdir = Path(__file__).resolve().parents[1] / "data" / "structural"
    e.drop(columns=['entry_i']).to_csv(outdir / 'events.csv.gz', index=False)
    res.drop(columns=['entry_i']).to_csv(outdir / 'outcomes.csv.gz', index=False)
    pd.DataFrame([dict(key=k, count=v) for k, v in miss.items()]).to_csv(outdir / 'missing.csv', index=False)
    print('SUMMARY', dict(symbols=len(syms), events=len(e), outcome_rows=len(res), missing=dict(miss)), flush=True)
    print(e.groupby(['n', 'side']).size().rename('events').to_string(), flush=True)

if __name__ == '__main__': main()
