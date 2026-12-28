"""Look-ahead audit: no signal may depend on data from after the bar it fires on.

For several cut-off times T it runs the signal scan twice over the 30 days before T:
once with the full cache, once with every series truncated to what was known at T
(closed 1h/4h candles, funding and open interest stamped at or before T). Any
difference in signals, prices or grades means the code used future data somewhere.

usage: python audit_lookahead.py [coins] [cutoffs]      (offline, uses bt_data/)
"""
import sys
from config import Config
from backtest import prepare, scan_signals
from data import HOUR, DAY


def truncate(data, T):
    syms, c1h, c4h, fund, oi, meta, start = data
    return (syms,
            {s: [c for c in v if c.ts + HOUR <= T] for s, v in c1h.items()},
            {s: [c for c in v if c.ts + 4 * HOUR <= T] for s, v in c4h.items()},
            {s: [r for r in v if r[0] <= T] for s, v in fund.items()},
            {s: [r for r in v if r[0] <= T] for s, v in oi.items()},
            meta, start)


def key(sym, sig):
    return (sym, sig.ts, sig.direction, sig.setup)


def detail(sig):
    return (round(sig.entry_ref, 10), round(sig.stop, 10), round(sig.tp1, 10),
            round(sig.tp2, 10), sig.grade, sig.rs_flag, sig.crowd_state, sig.btc_regime)


def liquid(data, n):
    syms, c1h = data[0], data[1]
    score = {s: sum(c.turnover for c in c1h.get(s, [])[-24 * 90:]) for s in syms}
    return sorted(syms, key=score.get, reverse=True)[:n]


def main():
    n_coins = int(sys.argv[1]) if len(sys.argv) > 1 else 40
    n_cut = int(sys.argv[2]) if len(sys.argv) > 2 else 3
    cfg = Config()
    cfg.trade_longs = True                      # check both directions
    full = prepare(months=9, offline=True)
    keep = set(liquid(full, n_coins)) | {"BTCUSDT"}
    full = (sorted(keep),) + tuple({s: v for s, v in d.items() if s in keep} if isinstance(d, dict) else d
                                   for d in full[1:])
    end = max(c.ts for c in full[1]["BTCUSDT"]) + HOUR
    cutoffs = [end - k * 60 * DAY - 7 * HOUR for k in range(1, n_cut + 1)]
    problems = 0
    for T in cutoffs:
        a, _ = scan_signals(full, cfg, T - 30 * DAY, T)
        b, _ = scan_signals(truncate(full, T), cfg, T - 30 * DAY, T)
        A = {key(s, g): detail(g) for s, _, g in a}
        B = {key(s, g): detail(g) for s, _, g in b}
        only_full = sorted(set(A) - set(B))
        only_trunc = sorted(set(B) - set(A))
        changed = sorted(k for k in set(A) & set(B) if A[k] != B[k])
        status = "OK" if not (only_full or only_trunc or changed) else "LOOK-AHEAD"
        print(f"cutoff {T}: {len(A)} signals with full data, {len(B)} with data up to T -> {status}")
        for k in only_full[:5]:
            print("   only with future data:", k)
        for k in only_trunc[:5]:
            print("   only without future data:", k)
        for k in changed[:5]:
            print("   different:", k, A[k], "vs", B[k])
        problems += len(only_full) + len(only_trunc) + len(changed)
    print("look-ahead audit:", "PASS" if problems == 0 else f"FAIL ({problems} differences)")
    return problems


if __name__ == "__main__":
    sys.exit(1 if main() else 0)
