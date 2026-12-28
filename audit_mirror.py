"""Long/short symmetry audit on real cached data (run: python audit_mirror.py [coins] [bars]).
For each coin: long signals on the real series vs short signals on its mirror image
(K - price). A correct implementation fires at the same bars with mirrored prices."""
import sys, os, pickle, json, collections
sys.path.insert(0, os.getcwd()); sys.dont_write_bytecode = True
from models import Candle
from config import Config
from engine import detect_setup_a, detect_setup_b
D = "bt_data"
N = int(sys.argv[1]) if len(sys.argv) > 1 else 25        # most liquid coins to check
BARS = int(sys.argv[2]) if len(sys.argv) > 2 else 2000   # most recent 1h bars per coin
cfg = Config()
def mirror(cs, k):
    return [Candle(c.ts, k - c.open, k - c.low, k - c.high, k - c.close, c.volume, c.turnover) for c in cs]
def _liquidity(sym):
    try:
        c = pickle.load(open(f"{D}/{sym}_60.pkl", "rb"))[-24 * 90:]
    except Exception:
        return 0.0
    return sum(x.turnover for x in c)
syms = sorted(json.load(open(f"{D}/_instruments.json")), key=_liquidity, reverse=True)[:N]
tot = collections.Counter(); bad = []
for sym in syms:
    try:
        c1 = pickle.load(open(f'{D}/{sym}_60.pkl', 'rb')); c4 = pickle.load(open(f'{D}/{sym}_240.pkl', 'rb'))
    except Exception:
        continue
    k = 2 * max(c.high for c in c1[-BARS - 200:])          # keeps mirrored prices positive
    m1, m4 = mirror(c1, k), mirror(c4, k)
    j = 0
    for i in range(len(c1) - BARS, len(c1)):
        t = c1[i].ts + 3_600_000
        while j + 1 < len(c4) and c4[j + 1].ts + 14_400_000 <= t: j += 1
        if c4[j].ts + 14_400_000 > t: continue
        s1, s4 = c1[max(0, i - 100):i + 1], c4[max(0, j - 200):j + 1]
        r1, r4 = m1[max(0, i - 100):i + 1], m4[max(0, j - 200):j + 1]
        for name, fn in (('A', detect_setup_a), ('B', detect_setup_b)):
            L = fn(sym, s1, s4, cfg, 'long'); S = fn(sym, r1, r4, cfg, 'short')
            tot[(name, L is not None, S is not None)] += 1
            if (L is None) != (S is None):
                bad.append((sym, name, i, 'long' if L else 'short-only'))
            elif L and S:
                ok = abs((k - L.entry_ref) - S.entry_ref) < 1e-6 * k and abs((k - L.stop) - S.stop) < 1e-6 * k
                if not ok: bad.append((sym, name, i, 'price mismatch', L.stop, k - S.stop))
                if not (S.stop > S.entry_ref > S.tp1 > S.tp2 and L.stop < L.entry_ref < L.tp1 < L.tp2):
                    bad.append((sym, name, i, 'bad ordering'))
print('coins', len(syms), 'bars/coin', BARS)
for kk in sorted(tot): print(' ', kk, tot[kk])
print('mismatches', len(bad)); [print(' ', b) for b in bad[:15]]

# Differences are expected only from rules measured as a % of price (stop buffer floor,
# pullback depth), because mirroring changes the price level. Many mismatches, or any
# "bad ordering", point to a direction bug like the Dec 2026 short-side sign error.
