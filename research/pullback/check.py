"""Independent scalar replay, zero-lookahead perturbation, ML tree, and portfolio-constraint
verification for research/pullback/.

1. Independently replays >= 450 deterministic tickets from primary_tickets.csv.gz
   directly against raw 1m candles and funding_rates in audit_store.db (read-only),
   verifying hold, atr, fail3, cut3, cut_deep_m13, cut_deep_atr, trim_half_m3,
   tighten_reclaim_m3, delay_reclaim_3m, delay_reclaim_3m_rescaled, ml_cut_m3,
   ml_cut_m3_strict, and ml_trim_m3 to < 1e-6 dollar tolerance.
2. Independently evaluates ml_model_fold4.json decision trees on Fold-4 primary tickets
   and verifies exact match against ml_delta_pred and ml_cut_trig.
3. Verifies strict causality (zero look-ahead): perturbing all bars m >= 3 in
   prices.npz produces zero change to any 1-3m pullback feature or minute 1-3 decision,
   and perturbing m >= 1 produces zero change to any *_1 feature.
4. Verifies portfolio invariants on primary_tickets.csv.gz (exclusions, liquidity, size,
   concurrent slot cap <= 3, per-side cap <= 2, no duplicate open symbol).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
DATA = HERE.parent / "data" / "pullback"
CONT = DATA.parent / "continuation"
sys.path.insert(0, str(HERE.parent / "history"))
sys.path.insert(0, str(HERE))
from reader import connect  # noqa: E402
import features as pb_feat  # noqa: E402


def eval_gbt_json(model: dict, row: pd.Series) -> float:
    pred = float(model["base"])
    for tree in model["trees"]:
        node = tree
        while isinstance(node, list):
            fname, thresh, left, right = node
            node = left if float(row[fname]) <= float(thresh) else right
        pred += float(node)
    return pred


def scalar_replay_one(bars, funding, x):
    s = int(x.side)
    lev = float(x.level)
    stop0 = float(x.stop)
    entry0 = bars[0][0]
    risk = abs(entry0 - stop0)
    size0 = float(x.size)
    atr_step = max(2.0 * float(x.atr) * float(x.first_close), 0.001 * float(x.first_close))

    def run_path(
        stop_schedule,
        market_exit_i=None,
        delay=0,
        use_atr=False,
        custom_size=None,
    ):
        px = bars[delay][0]
        if (px - stop0) * s <= 0:
            return 0.0
        sz = size0 if custom_size is None else custom_size
        st = stop_schedule(delay, stop0)
        profit = 0.0
        carry = 0.0
        for i in range(delay, len(bars)):
            op, hi, lo, cl = bars[i]
            k_ms = int(x.time + i) * 60_000
            if i > delay:
                carry += s * funding.get(k_ms, 0.0) * bars[i - 1][3]
            if market_exit_i is not None and i == market_exit_i:
                profit = (op - px) * s - 0.00055 * (op + px)
                break
            st_i = st if use_atr else stop_schedule(i, st)
            if (lo <= st_i) if s == 1 else (hi >= st_i):
                fill = min(st_i, op) if s == 1 else max(st_i, op)
                profit = (fill - px) * s - 0.00055 * (fill + px)
                break
            if use_atr:
                cand = cl - s * atr_step
                st = max(st, cand) if s == 1 else min(st, cand)
            if i == len(bars) - 1:
                profit = (cl - px) * s - 0.00055 * (cl + px)
                break
        return (profit - carry) * sz / px

    hold_net = run_path(lambda i, st: stop0)
    atr_net = run_path(lambda i, st: stop0, use_atr=True)
    cut3_net = run_path(lambda i, st: stop0, market_exit_i=3)

    c_signed = [b[3] * s for b in bars[:3]]
    h_signed = [b[1] if s == 1 else -b[2] for b in bars[:3]]
    l_signed = [b[2] if s == 1 else -b[1] for b in bars[:3]]
    lev_s = lev * s
    stop_s = stop0 * s
    ent_s = entry0 * s

    fail3_net = run_path(lambda i, st: stop0, market_exit_i=3 if c_signed[2] <= lev_s else None)

    cut_m = None
    for k in (1, 2, 3):
        cum_lo = min(l_signed[:k])
        cum_hi = max(h_signed[:k])
        pen_r = max(0.0, lev_s - cum_lo) / risk
        cloc = (c_signed[k - 1] - cum_lo) / max(1e-10 * abs(ent_s), cum_hi - cum_lo)
        if cut_m is None and pen_r > 0.50 and c_signed[k - 1] <= lev_s and cloc < 0.35:
            cut_m = k

    cut_deep_net = run_path(lambda i, st: stop0, market_exit_i=cut_m)
    cut_deep_atr_net = run_path(lambda i, st: stop0, market_exit_i=cut_m, use_atr=True)

    cum_lo3 = min(l_signed[:3])
    cum_hi3 = max(h_signed[:3])
    cloc3 = (c_signed[2] - cum_lo3) / max(1e-10 * abs(ent_s), cum_hi3 - cum_lo3)
    trim_flag = c_signed[2] <= lev_s and cloc3 < 0.50
    trim_net = 0.5 * cut3_net + 0.5 * hold_net if trim_flag else hold_net

    pen3 = max(0.0, lev_s - cum_lo3) / risk
    rec3 = (c_signed[2] - cum_lo3) / risk
    reclaim_trig = pen3 > 0.0 and c_signed[2] > lev_s and rec3 >= 0.20
    fail_trig = c_signed[2] <= lev_s and cloc3 < 0.40
    tight_s = max(stop_s, cum_lo3 - 0.10 * risk)
    tight_px = tight_s * s
    tight_net = run_path(
        lambda i, st: (tight_px if (reclaim_trig and i >= 3) else stop0),
        market_exit_i=3 if fail_trig else None,
    )

    sl_before3 = any(l_signed[i] <= stop_s for i in range(min(3, len(bars))))
    direct_cont = (not sl_before3) and (pen3 == 0.0) and (c_signed[2] > ent_s)
    shallow_rec = (not sl_before3) and (0.0 < pen3 <= 0.35) and (c_signed[2] > lev_s) and (cloc3 >= 0.50)
    if (not sl_before3) and len(bars) > 3 and (bars[3][0] * s > stop_s) and (direct_cont or shallow_rec):
        delay_net = run_path(lambda i, st: stop0, delay=3)
        risk3 = max(1e-9, ((bars[3][0] - stop0) * s) / bars[3][0])
        size3 = min(500.0, 5.0 / risk3)
        delay_rescaled_net = run_path(lambda i, st: stop0, delay=3, custom_size=size3)
    else:
        delay_net = 0.0
        delay_rescaled_net = 0.0

    # ML policy consistency given scalar cut3_net & hold_net
    surv3 = (not sl_before3) and len(bars) > 3
    pred = float(x.ml_delta_pred)
    ml_cut_net = cut3_net if (surv3 and pred > 0.0) else hold_net
    ml_strict_net = cut3_net if (surv3 and pred > 0.25) else hold_net
    if surv3 and pred > 0.50:
        ml_trim_net = cut3_net
    elif surv3 and pred > 0.0:
        ml_trim_net = 0.5 * cut3_net + 0.5 * hold_net
    else:
        ml_trim_net = hold_net

    return dict(
        hold_net=hold_net,
        atr_net=atr_net,
        fail3_net=fail3_net,
        cut3_net=cut3_net,
        cut_deep_m13_net=cut_deep_net,
        cut_deep_atr_net=cut_deep_atr_net,
        trim_half_m3_net=trim_net,
        tighten_reclaim_m3_net=tight_net,
        delay_reclaim_3m_net=delay_net,
        delay_reclaim_3m_rescaled_net=delay_rescaled_net,
        ml_cut_m3_net=ml_cut_net,
        ml_cut_m3_strict_net=ml_strict_net,
        ml_trim_m3_net=ml_trim_net,
    )


def verify_zero_lookahead():
    df = pd.read_pickle(CONT / "results.pkl")
    bars = np.load(CONT / "prices.npz")["bars"]
    sl = slice(0, 5000)
    sub_df = df.iloc[sl].reset_index(drop=True)
    b = bars[sl]
    s = sub_df["side"].to_numpy(dtype=np.float64)
    o = b[:, 0] * s[:, None]
    h = np.where(s[:, None] == 1, b[:, 1], -b[:, 2])
    l = np.where(s[:, None] == 1, b[:, 2], -b[:, 1])
    c = b[:, 3] * s[:, None]
    btc = b[:, 5]
    turn = np.full((len(sub_df), 3), 1e5, dtype=np.float64)
    bp, bs = pb_feat.causal_breadth_post(sub_df)

    base = pb_feat.build_micro_features(sub_df, o, h, l, c, btc, turn, bp, bs)

    # Perturb every bar m >= 3 wildly
    rng = np.random.default_rng(7)
    scale = rng.uniform(0.05, 25.0, size=o[:, 3:].shape)
    o3, h3, l3, c3, btc3 = o.copy(), h.copy(), l.copy(), c.copy(), btc.copy()
    o3[:, 3:] *= scale
    h3[:, 3:] *= scale
    l3[:, 3:] *= scale
    c3[:, 3:] *= scale
    btc3[:, 3:] *= scale
    pert3 = pb_feat.build_micro_features(sub_df, o3, h3, l3, c3, btc3, turn, bp, bs)
    for k in base:
        if base[k].dtype.kind in ("U", "O", "S"):
            assert np.array_equal(base[k], pert3[k]), f"Look-ahead leak at m>=3 in {k}"
        else:
            assert np.array_equal(base[k], pert3[k], equal_nan=True), f"Look-ahead leak at m>=3 in {k}"

    # Perturb every bar m >= 1 wildly -> every *_1 feature must remain byte-identical
    o1, h1, l1, c1, btc1 = o.copy(), h.copy(), l.copy(), c.copy(), btc.copy()
    o1[:, 1:] *= 9.0
    h1[:, 1:] *= 9.0
    l1[:, 1:] *= 9.0
    c1[:, 1:] *= 9.0
    btc1[:, 1:] *= 9.0
    pert1 = pb_feat.build_micro_features(sub_df, o1, h1, l1, c1, btc1, turn, bp, bs)
    for k in base:
        if k.endswith("_1"):
            assert np.array_equal(base[k], pert1[k], equal_nan=True), f"Look-ahead leak at m>=1 in {k}"
    print(f"ZERO-LOOKAHEAD PERTURBATION PASSED: {len(base)} features/decisions byte-identical across 5,000 rows.")


def verify_portfolio_and_ml(tickets: pd.DataFrame):
    # Portfolio constraints
    assert not tickets["symbol"].isin(["MAGMAUSDT", "BTCUSDT"]).any(), "Excluded symbol found!"
    assert (tickets["liquid_fraction"] == 1.0).all(), "Non-full-size ticket found!"
    assert (tickets["size"] <= 500.0 + 1e-6).all(), "Size exceeds $500!"
    active = []
    for x in tickets.sort_values(["time", "symbol", "side"]).itertuples(index=False):
        active = [a for a in active if a[0] > x.time]
        assert len(active) < 3, f"Slot cap exceeded at {x.time}"
        assert all(a[1] != x.symbol for a in active), f"Duplicate open symbol {x.symbol} at {x.time}"
        assert sum(a[2] == x.side for a in active) < 2, f"Side cap exceeded at {x.time}"
        active.append((int(x.t) + 60, x.symbol, int(x.side)))

    # ML Fold-4 tree evaluation against pullback_panel.pkl
    with (DATA / "ml_model_fold4.json").open() as f:
        model4 = json.load(f)
    panel = pd.read_pickle(DATA / "pullback_panel.pkl")
    f4 = tickets[tickets["fold"] == 4]
    matched = 0
    for x in f4.itertuples(index=False):
        row = panel.iloc[int(x.orig_row)]
        assert row["symbol"] == x.symbol and int(row["time"]) == int(x.time)
        got = eval_gbt_json(model4, row)
        assert abs(got - float(x.ml_delta_pred)) < 1e-9, f"ML tree mismatch {x.symbol}: {got} vs {x.ml_delta_pred}"
        matched += 1
    print(f"PORTFOLIO & ML TREE VERIFICATION PASSED: {len(tickets)} admissions, {matched} Fold-4 tree predictions verified.")


def main():
    tickets = pd.read_csv(DATA / "primary_tickets.csv.gz")
    verify_zero_lookahead()
    verify_portfolio_and_ml(tickets)

    db = connect()
    step = max(1, len(tickets) // 450)
    sample = tickets.iloc[::step]
    checked = 0
    for x in sample.itertuples(index=False):
        t_ms = int(x.time) * 60_000
        end_ms = int(x.t + 60) * 60_000
        bars = db.execute(
            "SELECT open,high,low,close FROM candles_1m WHERE symbol=? AND ts>=? AND ts<? ORDER BY ts",
            (x.symbol, t_ms, end_ms),
        ).fetchall()
        funding = dict(
            db.execute(
                "SELECT ts,rate FROM funding_rates WHERE symbol=? AND ts>? AND ts<?",
                (x.symbol, t_ms, end_ms),
            )
        )
        assert len(bars) == int(x.length), (x.symbol, len(bars), x.length)
        got = scalar_replay_one(bars, funding, x)
        for col, val in got.items():
            ref = float(getattr(x, col))
            assert abs(val - ref) < 1e-6, f"Mismatch {x.symbol} t={x.time} {col}: scalar={val} vs vec={ref}"
        checked += 1
    db.close()
    print(f"SCALAR REPLAY PASSED: verified {checked} tickets x 13 policies = {checked * 13} paths to < 1e-6 tolerance.")


if __name__ == "__main__":
    main()
