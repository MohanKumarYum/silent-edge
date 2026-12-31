"""Purged expanding evaluation, portfolio replay, cluster inference, and stress suite
for the causal 1-3 minute pullback study (research/pullback/protocol.md).
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
DATA = HERE.parent / "data" / "pullback"
CONT = DATA.parent / "continuation"

DATES = ["2026-11-01", "2026-11-16", "2026-12-01", "2026-12-16", "2026-12-30 22:00"]
EXCLUDED_SYMS = ("MAGMAUSDT", "BTCUSDT")

PRE_FEATURES = (
    "side risk distance liquidity trend beta 0_rv 0_rs 0_flow 0_rise 0_squeeze 0_move "
    "location accel touch expansion elapsed width beyond cushion impulse acceleration "
    "relative5 signed5 btc15 burst impact turn closepos rv atr breadth relativeMarket "
    "simultaneous rank oiMissing oi60 oiSigned fundMissing funding"
).split()

PULLBACK_FEATURES = (
    "pen_level_r_1 pen_level_atr_1 mae_r_1 mfe_r_1 frac_under_level_1 frac_under_entry_1 "
    "reclaimed_level_1 close_vs_level_r_1 close_vs_entry_r_1 close_loc_1 recovery_vel_r_1 "
    "turn_ratio_1 turn_miss_1 btc_adj_ret_1 breadth_1 breadth_delta_1 breadth_stale_1 "
    "pen_level_r_2 pen_level_atr_2 mae_r_2 mfe_r_2 frac_under_level_2 frac_under_entry_2 "
    "reclaimed_level_2 close_vs_level_r_2 close_vs_entry_r_2 close_loc_2 recovery_vel_r_2 "
    "turn_ratio_2 turn_trend_2 turn_miss_2 btc_adj_ret_2 breadth_2 breadth_delta_2 breadth_stale_2 "
    "pen_level_r_3 pen_level_atr_3 mae_r_3 mfe_r_3 frac_under_level_3 frac_under_entry_3 "
    "reclaimed_level_3 close_vs_level_r_3 close_vs_entry_r_3 close_loc_3 recovery_vel_r_3 "
    "turn_ratio_3 turn_trend_3 turn_miss_3 btc_adj_ret_3 breadth_3 breadth_delta_3 breadth_stale_3"
).split()


def minute(text: str) -> int:
    return int(pd.Timestamp(text, tz="UTC").timestamp() // 60)


def make_bins(df: pd.DataFrame, cols: list[str], train_idx: np.ndarray):
    X = []
    ticks = []
    qs = [0.01, 0.025, 0.05, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 0.95, 0.975, 0.99]
    for name in cols:
        z = df[name].to_numpy(dtype=np.float64)
        cuts = np.unique(np.quantile(z[train_idx], qs))
        X.append(np.searchsorted(cuts, z, "left").astype(np.uint8))
        ticks.append(cuts)
    return np.asarray(X), ticks


def fit_gbt(
    X: np.ndarray,
    ticks: list[np.ndarray],
    cols: list[str],
    y: np.ndarray,
    train_idx: np.ndarray,
    apply_idx: np.ndarray,
    rounds: int = 24,
    step: float = 0.17,
    min_leaf: int = 250,
    reg: float = 100.0,
):
    base = float(y[train_idx].mean())
    pred = np.full(X.shape[1], base, dtype=np.float64)
    trees = []
    split_counts = {}
    n_vars = len(cols)
    for _ in range(rounds):
        rem = y - pred

        def branch(rows: np.ndarray, use: np.ndarray, depth: int):
            r = rem[rows]
            total = float(r.sum())
            best = 0.0
            split = None
            if len(rows) >= 2 * min_leaf and depth > 0:
                for j in range(n_vars):
                    vals = X[j, rows]
                    count = np.bincount(vals).cumsum()
                    left = np.bincount(vals, weights=r).cumsum()
                    right = len(rows) - count
                    gain = (
                        left**2 / (count + reg)
                        + (total - left) ** 2 / (right + reg)
                        - total**2 / (len(rows) + reg)
                    )
                    gain[(count < min_leaf) | (right < min_leaf)] = -np.inf
                    k = int(gain.argmax())
                    if gain[k] > best:
                        best = float(gain[k])
                        split = (j, k)
            if split is None:
                val = step * total / (len(rows) + reg)
                pred[use] += val
                return float(val)
            j, k = split
            fname = cols[j]
            split_counts[fname] = split_counts.get(fname, 0) + 1
            a = X[j, rows] <= k
            b = X[j, use] <= k
            return [fname, float(ticks[j][k]), branch(rows[a], use[b], depth - 1), branch(rows[~a], use[~b], depth - 1)]

        trees.append(branch(train_idx, apply_idx, 2))
    return pred, dict(base=base, trees=trees, split_counts=split_counts)


def select_portfolio(
    p: pd.DataFrame,
    score_col: str,
    ok_col: str,
    limit: int,
    dynamic_free_col: str | None = None,
):
    """Admit trades sequentially under slot, symbol, and per-side limits.
    When dynamic_free_col is None ('reserved'), slot is held through watch end t + 60.
    When dynamic_free_col is set ('release'), slot frees at time + free_min (consistent across
    market open[k] exits, skips, and close/stop exits)."""
    candidates = p[p[ok_col]].sort_values(
        ["time", score_col, "symbol", "side"], ascending=[True, False, True, True]
    )
    active = []
    kept = []
    exposure = []
    rel = p[dynamic_free_col].to_numpy() if dynamic_free_col else None
    for x in candidates[["id", "time", "symbol", "side", "t", "size"]].itertuples(index=False):
        active = [a for a in active if a[0] > x.time]
        if len(active) >= limit or any(a[1] == x.symbol for a in active):
            continue
        if sum(a[2] == x.side for a in active) >= (limit + 1) // 2:
            continue
        end = x.t + 60 if dynamic_free_col is None else x.time + int(rel[x.id])
        active.append((end, x.symbol, x.side, x.size))
        kept.append(x.id)
        exposure.append(sum(a[3] for a in active))
    z = p.loc[kept].copy()
    z["exposure"] = exposure
    assert z["exposure"].max() <= limit * 500 + 0.001 if len(z) else True
    return z


def describe_policy(
    z: pd.DataFrame,
    days: np.ndarray,
    screen: str,
    liq_rule: str,
    cap: int,
    slot_mode: str,
    policy: str,
    acted_col: str | None = None,
    filled_col: str | None = None,
    lat_col: str | None = None,
    slip_col: str | None = None,
    partial_is_delayed: bool = False,
    baseline_hold_mean: float | None = None,
    lat_mean_override: float | None = None,
):
    n_orig = len(z)
    if n_orig == 0:
        return None
    y = z[policy + "_net"].to_numpy(dtype=np.float64)
    fee = z[policy + "_fee"].to_numpy(dtype=np.float64)
    fund = z[policy + "_fund"].to_numpy(dtype=np.float64)
    btc_f = z[policy + "_btc"].to_numpy(dtype=np.float64)
    hold_y = z["hold_net"].to_numpy(dtype=np.float64)

    filled_mask = (z[filled_col].to_numpy() == 1) if filled_col else np.ones(n_orig, dtype=bool)
    filled_n = int(filled_mask.sum())
    rejected_n = n_orig - filled_n
    acted_n = int((z[acted_col] != 0).sum()) if acted_col else 0

    # Separate skipped winners (unfilled) from degraded winners (filled/exited losing >= $2 vs hold)
    win5 = hold_y >= 5.0
    win10 = hold_y >= 10.0
    lose3 = hold_y <= -3.0
    winners_skipped_5 = int((win5 & (~filled_mask)).sum())
    winners_degraded_5 = int((win5 & filled_mask & (y <= hold_y - 2.0)).sum())
    winners_missed_5 = winners_skipped_5 + winners_degraded_5
    winners_skipped_10 = int((win10 & (~filled_mask)).sum())
    winners_degraded_10 = int((win10 & filled_mask & (y <= hold_y - 2.0)).sum())
    winners_missed_10 = winners_skipped_10 + winners_degraded_10
    losers_avoided_3 = int((lose3 & (y >= hold_y + 1.0)).sum())

    daily = pd.Series(y, index=z.index).groupby(z["day"]).sum().reindex(days, fill_value=0.0)
    cum = np.r_[0.0, daily.cumsum().to_numpy()]
    top2 = pd.Series(y, index=z.index).groupby(z["symbol"]).sum().nlargest(2).sum()

    if lat_mean_override is not None:
        lat_mean = float(lat_mean_override)
    else:
        lat_mean = float(z[lat_col].mean()) if (lat_col and lat_col in z.columns) else np.nan
    slip_mean = float(z[slip_col].mean()) if (slip_col and slip_col in z.columns) else np.nan
    uniform50_mean = float((0.5 * y).mean()) if partial_is_delayed else float(y.mean())
    adv_partial50_mean = float(np.where(y > 0.0, 0.5 * y, y).mean()) if partial_is_delayed else float(y.mean())

    net_opp = float(y.mean())
    # In reserved mode, paired per-trade difference == net_opp - hold_mean;
    # in release mode, compare portfolio net_per_opp against hold's own release portfolio!
    delta_hold = float((y - hold_y).mean()) if baseline_hold_mean is None else float(net_opp - baseline_hold_mean)

    return dict(
        screen=screen,
        liq_rule=liq_rule,
        cap=cap,
        slot_mode=slot_mode,
        policy=policy,
        n_orig=n_orig,
        filled_n=filled_n,
        rejected_n=rejected_n,
        acted_n=acted_n,
        symbols=int(z["symbol"].nunique()),
        active_days=int(z["day"].nunique()),
        win_rate=float((y > 0).mean()),
        net_per_opp=net_opp,
        net_per_fill=float(y.sum() / filled_n) if filled_n > 0 else 0.0,
        delta_vs_hold=delta_hold,
        total_net=float(y.sum()),
        gross=float((y + fee + fund).sum()),
        fees=float(fee.sum()),
        funding=float(fund.sum()),
        btc_residual_mean=float((y - btc_f).mean()),
        double_cost_mean=float((y - fee).mean()),
        lat1m_mean=lat_mean,
        slip10bp_mean=slip_mean,
        uniform50_mean=uniform50_mean,
        adv_partial50_mean=adv_partial50_mean,
        winners_total_5=int(win5.sum()),
        winners_skipped_5=winners_skipped_5,
        winners_degraded_5=winners_degraded_5,
        winners_missed_5=winners_missed_5,
        winners_total_10=int(win10.sum()),
        winners_skipped_10=winners_skipped_10,
        winners_degraded_10=winners_degraded_10,
        winners_missed_10=winners_missed_10,
        losers_total_3=int(lose3.sum()),
        losers_avoided_3=losers_avoided_3,
        ex_top2_total=float(y.sum() - top2),
        positive_days=int((daily > 0).sum()),
        worst_day=float(daily.min()),
        daily_dd=float((np.maximum.accumulate(cum) - cum).max()),
    )


def cluster_infer(z: pd.DataFrame, days: np.ndarray, label: str, col_a: str, col_b: str | None, rng):
    diff = z[col_a].to_numpy(dtype=np.float64) - (z[col_b].to_numpy(dtype=np.float64) if col_b else 0.0)
    w = pd.DataFrame({"day": z["day"].values, "symbol": z["symbol"].values, "a": diff, "n": 1.0})
    res = dict(test=label, n=len(z), mean=float(diff.mean()))
    for axis in ("day", "symbol"):
        mat = w.groupby(axis)[["a", "n"]].sum()
        if axis == "day":
            mat = mat.reindex(days, fill_value=0.0)
        sums = mat.to_numpy(dtype=np.float64)
        total = sums.sum(axis=0)
        N = len(sums)
        draws = rng.multinomial(N, np.ones(N) / N, 4000) @ sums
        means = draws[:, 0] / np.maximum(draws[:, 1], 1.0)
        res[f"{axis}Lo"], res[f"{axis}Hi"] = np.quantile(means, [0.025, 0.975])
        jk = (total - sums)[:, 0] / np.maximum((total - sums)[:, 1], 1.0)
        res[f"{axis}Min"], res[f"{axis}Max"] = float(jk.min()), float(jk.max())
        if axis == "day":
            scores = sums[:, 0] / total[1]
            signs = rng.choice([-1.0, 1.0], size=(19999, N))
            perm = np.abs(signs @ scores)
            res["p"] = float((1 + (perm >= abs(res["mean"]) - 1e-12).sum()) / 20000)
    return res


def main():
    rng = np.random.default_rng(20261231)
    print("Loading pullback_panel.pkl and sorting to match continuation/model.py...", flush=True)
    d = pd.read_pickle(DATA / "pullback_panel.pkl").sort_values(["time", "symbol", "side"]).reset_index(drop=True)
    assert np.isfinite(d[PRE_FEATURES + PULLBACK_FEATURES].to_numpy(dtype=np.float64)).all()
    assert (d["symbol"] != "BTCUSDT").all(), "BTCUSDT unexpectedly present!"

    ref_cuts = pd.read_csv(CONT / "extra_thresholds.csv")
    ml_cols = PRE_FEATURES + PULLBACK_FEATURES
    fold_frames = []
    fold_diag = []
    fold4_model = None

    for num, (start, end) in enumerate(zip(DATES, DATES[1:]), 1):
        lo, hi = minute(start), minute(end)
        train_all = np.flatnonzero((~d["symbol"].isin(EXCLUDED_SYMS)) & (d["t"] + 60 <= lo))
        test_idx = np.flatnonzero((d["time"] >= lo) & (d["time"] < hi))
        assert d.iloc[train_all]["time"].max() < lo

        X_pre, ticks_pre = make_bins(d, PRE_FEATURES, train_all)
        runner_pred, _ = fit_gbt(
            X_pre, ticks_pre, PRE_FEATURES, d["wins2"].to_numpy(dtype=np.float64),
            train_all, np.r_[train_all, test_idx],
        )
        runner_cut = float(np.quantile(runner_pred[train_all], 0.95))
        ref_row = ref_cuts[(ref_cuts["fold"] == num) & (ref_cuts["model"] == "runner")]
        assert len(ref_row) == 1 and abs(runner_cut - float(ref_row["cutoff"].iloc[0])) < 1e-10, (
            f"Runner cutoff mismatch fold {num}: {runner_cut} vs {ref_row['cutoff'].iloc[0]}"
        )

        vol_vals = d["rv"].to_numpy(dtype=np.float64)
        vol_cut = float(np.quantile(vol_vals[train_all], 0.95))

        train_surv = train_all[d.iloc[train_all]["survived_m3"].to_numpy() == 1]
        X_ml, ticks_ml = make_bins(d, ml_cols, train_surv)
        ml_pred, ml_info = fit_gbt(
            X_ml, ticks_ml, ml_cols, d["delta_cut3"].to_numpy(dtype=np.float64),
            train_surv, np.r_[train_surv, test_idx],
        )
        if num == 4:
            fold4_model = ml_info

        g = d.iloc[test_idx].copy()
        g["fold"] = num
        g["runner"] = runner_pred[test_idx]
        g["runner_ok"] = g["runner"] >= runner_cut
        g["vol"] = vol_vals[test_idx]
        g["vol_ok"] = g["vol"] >= vol_cut
        # Model-free tie-breaker for broad all_liquid benchmark (pre-entry liquidity descending)
        g["all_liquid"] = g["liquidity"]
        g["all_liquid_ok"] = True
        g["ml_delta_pred"] = ml_pred[test_idx]

        surv = g["survived_m3"].to_numpy() == 1
        pred_t = g["ml_delta_pred"].to_numpy(dtype=np.float64)
        cut_flag = surv & (pred_t > 0.0)
        strict_flag = surv & (pred_t > 0.25)
        trim_half_flag = surv & (pred_t > 0.0) & (pred_t <= 0.50)
        trim_full_flag = surv & (pred_t > 0.50)

        g["ml_cut_trig"] = cut_flag.astype(np.int8)
        g["ml_cut_strict_trig"] = strict_flag.astype(np.int8)
        g["ml_trim_trig"] = (trim_half_flag | trim_full_flag).astype(np.int8)

        for suf in ("net", "fee", "fund", "btc", "free"):
            h_v = g["hold_" + suf].to_numpy(dtype=np.float64)
            c3_v = g["cut3_" + suf].to_numpy(dtype=np.float64)
            g["ml_cut_m3_" + suf] = np.where(cut_flag, c3_v, h_v)
            g["ml_cut_m3_strict_" + suf] = np.where(strict_flag, c3_v, h_v)
            if suf == "free":
                g["ml_trim_m3_free"] = np.where(trim_full_flag, c3_v, h_v)
            else:
                g["ml_trim_m3_" + suf] = np.where(
                    trim_full_flag, c3_v, np.where(trim_half_flag, 0.5 * c3_v + 0.5 * h_v, h_v)
                )

        h_n = g["hold_net"].to_numpy(dtype=np.float64)
        h_f = g["hold_free"].to_numpy(dtype=np.float64)
        c3_ln = g["cut3_lat_net"].to_numpy(dtype=np.float64)
        c3_lf = g["cut3_lat_free"].to_numpy(dtype=np.float64)
        c3_sn = g["cut3_slip_net"].to_numpy(dtype=np.float64)

        g["ml_cut_m3_lat_net"] = np.where(cut_flag, c3_ln, h_n)
        g["ml_cut_m3_lat_free"] = np.where(cut_flag, c3_lf, h_f)
        g["ml_cut_m3_slip_net"] = np.where(cut_flag, c3_sn, h_n)
        g["ml_trim_m3_lat_net"] = np.where(
            trim_full_flag, c3_ln, np.where(trim_half_flag, 0.5 * c3_ln + 0.5 * h_n, h_n)
        )
        g["ml_trim_m3_lat_free"] = np.where(trim_full_flag, c3_lf, h_f)
        g["ml_trim_m3_slip_net"] = np.where(
            trim_full_flag, c3_sn, np.where(trim_half_flag, 0.5 * c3_sn + 0.5 * h_n, h_n)
        )

        fold_frames.append(g)
        non_m = g[~g["symbol"].isin(EXCLUDED_SYMS)]
        fold_diag.append(
            dict(
                fold=num,
                start=start,
                end=end,
                train_all=len(train_all),
                train_surv=len(train_surv),
                test_non_magma=len(non_m),
                ml_cut_rate=float(non_m["ml_cut_trig"].mean()),
                runner_cut=runner_cut,
                vol_cut=vol_cut,
            )
        )
        print(
            f"Fold {num}: train={len(train_all)} (surv={len(train_surv)}) test={len(non_m)} "
            f"runner_cut={runner_cut:.5f} (exact match) ml_cut_rate={non_m['ml_cut_trig'].mean():.3f}",
            flush=True,
        )

    test_all = pd.concat(fold_frames, ignore_index=True)

    magma = test_all[(test_all["symbol"] == "MAGMAUSDT") & (test_all["time"] == 29977427)]
    magma_cols = [
        "symbol", "t", "time", "side", "level", "stop", "first_entry", "size", "liquid_fraction",
        "state3", "pen_level_r_1", "pen_level_r_3", "close_loc_3", "recovery_vel_r_3",
        "turn_ratio_1", "turn_ratio_3", "btc_adj_ret_3", "ml_delta_pred",
        "cut_deep_trig", "trim_half_trig", "tighten_reclaim_act", "ml_cut_trig", "delay_reclaim_filled",
        "hold_net", "atr_net", "P2_net", "fail3_net", "cut_deep_m13_net", "cut_deep_atr_net",
        "trim_half_m3_net", "tighten_reclaim_m3_net", "ml_cut_m3_net", "ml_trim_m3_net",
        "delay_reclaim_3m_net", "delay_reclaim_3m_rescaled_net",
    ]
    magma[magma_cols].to_csv(DATA / "magma_pullback.csv", index=False, float_format="%.6g")

    p = test_all[~test_all["symbol"].isin(EXCLUDED_SYMS)].copy().reset_index(drop=True)
    p["id"] = np.arange(len(p))
    assert len(p) == 137_790, f"Expected 137,790 non-MAGMA test entries, got {len(p)}"
    days = np.arange(int(p["day"].min()), int(p["day"].max()) + 1)

    p["runner_liq_ok"] = p["runner_ok"] & p["liquid_fraction"].eq(1.0)
    z_runner_liq = select_portfolio(p, "runner", "runner_liq_ok", 3)
    assert len(z_runner_liq) == 1558, f"Expected 1,558 runner full_size fills, got {len(z_runner_liq)}"
    print(f"Verified exact 1,558 runner full_size 3-slot admissions (hold mean=${z_runner_liq['hold_net'].mean():.4f}).", flush=True)

    with (DATA / "ml_model_fold4.json").open("w") as f:
        json.dump(fold4_model, f, indent=2)

    # --- 1. Diagnostic 3-minute state taxonomy ---
    tax_rows = []
    for scope, sub in [
        ("all_test_137790", p),
        ("all_liquid_full_size", p[p["liquid_fraction"].eq(1.0)]),
        ("runner_full_size_3slot", z_runner_liq),
    ]:
        for st, g in sub.groupby("state3"):
            tax_rows.append(
                dict(
                    scope=scope,
                    state3=st,
                    n=len(g),
                    share=len(g) / len(sub),
                    wins2_rate=float(g["wins2"].mean()),
                    hold_mean=float(g["hold_net"].mean()),
                    atr_mean=float(g["atr_net"].mean()),
                    cut3_mean=float(g["cut3_net"].mean()),
                    delta_cut3_mean=float(g["delta_cut3"].mean()),
                    delay3_mean=float(g["delay_reclaim_3m_net"].mean()),
                    med_pen_r3=float(g["pen_level_r_3"].median()),
                    med_close_loc3=float(g["close_loc_3"].median()),
                    med_rec_vel3=float(g["recovery_vel_r_3"].median()),
                    med_turn_ratio3=float(g["turn_ratio_3"].median()),
                    med_btc_adj3=float(g["btc_adj_ret_3"].median()),
                )
            )
    pd.DataFrame(tax_rows).to_csv(DATA / "taxonomy.csv", index=False, float_format="%.6g")

    # --- 2. Full Portfolio Grid ---
    # Tuple: (policy, acted_col, filled_col, lat_net_col, lat_free_col, slip_col, is_delayed)
    policy_specs = [
        ("hold", None, None, None, None, None, False),
        ("atr", None, None, None, None, None, False),
        ("P2", None, None, None, None, None, False),
        ("fail3", "fail3_trig", None, None, None, None, False),
        ("cut_deep_m13", "cut_deep_trig", None, "cut_deep_m13_lat_net", "cut_deep_m13_lat_free", "cut_deep_m13_slip_net", False),
        ("cut_deep_atr", "cut_deep_atr_trig", None, None, None, None, False),
        ("trim_half_m3", "trim_half_trig", None, "trim_half_m3_lat_net", "trim_half_m3_lat_free", "trim_half_m3_slip_net", False),
        ("tighten_reclaim_m3", "tighten_reclaim_act", None, "tighten_reclaim_m3_lat_net", "tighten_reclaim_m3_lat_free", "tighten_reclaim_m3_slip_net", False),
        ("ml_cut_m3", "ml_cut_trig", None, "ml_cut_m3_lat_net", "ml_cut_m3_lat_free", "ml_cut_m3_slip_net", False),
        ("ml_cut_m3_strict", "ml_cut_strict_trig", None, None, None, None, False),
        ("ml_trim_m3", "ml_trim_trig", None, "ml_trim_m3_lat_net", "ml_trim_m3_lat_free", "ml_trim_m3_slip_net", False),
        ("delay_reclaim_3m", None, "delay_reclaim_filled", "delay_reclaim_3m_lat_net", "delay_reclaim_3m_lat_free", "delay_reclaim_3m_slip_net", True),
        ("delay_reclaim_3m_rescaled", None, "delay_reclaim_filled", None, None, None, True),
    ]

    port_rows = []
    fold_side_rows = []
    admitted_store = {}

    for screen in ("runner", "vol", "all_liquid"):
        for liq_rule in ("full_size", "original"):
            if screen == "all_liquid" and liq_rule == "original":
                continue
            ok_col = f"_{screen}_{liq_rule}_ok"
            if liq_rule == "full_size":
                p[ok_col] = p[screen + "_ok"] & p["liquid_fraction"].eq(1.0)
            else:
                p[ok_col] = p[screen + "_ok"]

            caps = (1, 3, 5, 10) if (screen in ("runner", "vol") and liq_rule == "full_size") else (3,)
            for cap in caps:
                z = select_portfolio(p, screen, ok_col, cap)
                if cap == 3:
                    admitted_store[(screen, liq_rule)] = z
                for pname, acted_c, filled_c, lat_c, _lat_f, slip_c, is_del in policy_specs:
                    row = describe_policy(
                        z, days, screen, liq_rule, cap, "reserved", pname,
                        acted_col=acted_c, filled_col=filled_c, lat_col=lat_c, slip_col=slip_c,
                        partial_is_delayed=is_del,
                    )
                    if row:
                        port_rows.append(row)

                if cap == 3 and liq_rule == "full_size" and screen in ("runner", "vol"):
                    z_rel_hold = select_portfolio(p, screen, ok_col, 3, dynamic_free_col="hold_free")
                    hold_rel_mean = float(z_rel_hold["hold_net"].mean())
                    for pname, acted_c, filled_c, lat_c, lat_f, slip_c, is_del in policy_specs:
                        z_rel = select_portfolio(p, screen, ok_col, 3, dynamic_free_col=pname + "_free")
                        lat_ovr = None
                        if lat_c and lat_f:
                            z_rel_lat = select_portfolio(p, screen, ok_col, 3, dynamic_free_col=lat_f)
                            lat_ovr = float(z_rel_lat[lat_c].mean())
                        row_rel = describe_policy(
                            z_rel, days, screen, liq_rule, 3, "release", pname,
                            acted_col=acted_c, filled_col=filled_c, lat_col=lat_c, slip_col=slip_c,
                            partial_is_delayed=is_del,
                            baseline_hold_mean=hold_rel_mean,
                            lat_mean_override=lat_ovr,
                        )
                        if row_rel:
                            port_rows.append(row_rel)

            if liq_rule == "full_size":
                z3 = admitted_store[(screen, liq_rule)]
                for (fold, side), g in z3.groupby(["fold", "side"]):
                    rec = dict(screen=screen, fold=int(fold), side=int(side), n=len(g))
                    for pname, *_ in policy_specs:
                        rec[pname] = float(g[pname + "_net"].mean())
                    fold_side_rows.append(rec)

    pd.DataFrame(port_rows).to_csv(DATA / "portfolio.csv", index=False, float_format="%.6g")
    pd.DataFrame(fold_side_rows).to_csv(DATA / "folds.csv", index=False, float_format="%.6g")

    z_primary = admitted_store[("runner", "full_size")]
    keep_cols = [
        "orig_row", "symbol", "t", "time", "side", "fold", "day", "level", "stop", "first_entry",
        "first_close", "atr", "size", "liquid_fraction", "length", "state3",
        "cut_deep_m", "cut_deep_trig", "cut_deep_atr_trig", "fail3_trig",
        "trim_half_trig", "tighten_reclaim_act", "ml_delta_pred", "ml_cut_trig",
        "ml_cut_strict_trig", "ml_trim_trig", "delay_reclaim_filled",
        "hold_net", "atr_net", "P2_net", "fail3_net", "cut3_net",
        "cut_deep_m13_net", "cut_deep_atr_net", "trim_half_m3_net",
        "tighten_reclaim_m3_net", "ml_cut_m3_net", "ml_cut_m3_strict_net",
        "ml_trim_m3_net", "delay_reclaim_3m_net", "delay_reclaim_3m_rescaled_net",
    ]
    z_primary[keep_cols].to_csv(DATA / "primary_tickets.csv.gz", index=False, float_format="%.12g")

    # --- 3. Primary Confirmatory Family (6 tests, BH FDR) + Full Policy Absolute CIs + Secondary ---
    primary_tests = [
        ("cut_deep_m13 - hold (runner)", z_primary, "cut_deep_m13_net", "hold_net"),
        ("trim_half_m3 - hold (runner)", z_primary, "trim_half_m3_net", "hold_net"),
        ("tighten_reclaim_m3 - hold (runner)", z_primary, "tighten_reclaim_m3_net", "hold_net"),
        ("ml_cut_m3 - hold (runner)", z_primary, "ml_cut_m3_net", "hold_net"),
        ("delay_reclaim_3m - hold (runner)", z_primary, "delay_reclaim_3m_net", "hold_net"),
        ("ml_cut_m3 absolute (runner)", z_primary, "ml_cut_m3_net", None),
    ]
    inf_rows = []
    for label, z_df, ca, cb in primary_tests:
        r = cluster_infer(z_df, days, label, ca, cb, rng)
        r["family"] = "primary"
        inf_rows.append(r)

    inf_df = pd.DataFrame(inf_rows).sort_values("p").reset_index(drop=True)
    m_tests = len(inf_df)
    inf_df["q"] = np.minimum.accumulate((inf_df["p"] * m_tests / np.arange(1, m_tests + 1))[::-1])[::-1].clip(upper=1.0)

    # Full absolute CIs + LOO min/max for every policy on primary runner 3-slot reserved (protocol.md requirement)
    abs_rows = []
    for pname, *_ in policy_specs:
        r = cluster_infer(z_primary, days, f"{pname} absolute (runner)", pname + "_net", None, rng)
        r["family"] = "policy_abs"
        r["q"] = np.nan
        abs_rows.append(r)

    # Secondary confirmatory checks (no BH mixed with primary family)
    z_vol = admitted_store[("vol", "full_size")]
    z_all = admitted_store[("all_liquid", "full_size")]
    sec_tests = [
        ("cut_deep_atr - atr (runner)", z_primary, "cut_deep_atr_net", "atr_net"),
        ("ml_trim_m3 - hold (runner)", z_primary, "ml_trim_m3_net", "hold_net"),
        ("delay_reclaim_3m_rescaled - hold (runner)", z_primary, "delay_reclaim_3m_rescaled_net", "hold_net"),
        ("cut_deep_m13 - hold (vol)", z_vol, "cut_deep_m13_net", "hold_net"),
        ("ml_cut_m3 - hold (vol)", z_vol, "ml_cut_m3_net", "hold_net"),
        ("delay_reclaim_3m - hold (vol)", z_vol, "delay_reclaim_3m_net", "hold_net"),
        ("ml_cut_m3 - hold (all_liquid)", z_all, "ml_cut_m3_net", "hold_net"),
        ("cut_deep_m13 - hold (all_liquid)", z_all, "cut_deep_m13_net", "hold_net"),
        ("delay_reclaim_3m - hold (all_liquid)", z_all, "delay_reclaim_3m_net", "hold_net"),
    ]
    sec_rows = []
    for label, z_df, ca, cb in sec_tests:
        r = cluster_infer(z_df, days, label, ca, cb, rng)
        r["family"] = "secondary"
        r["q"] = np.nan
        sec_rows.append(r)

    all_inf = pd.concat([inf_df, pd.DataFrame(abs_rows), pd.DataFrame(sec_rows)], ignore_index=True)
    all_inf.to_csv(DATA / "inference.csv", index=False, float_format="%.6g")
    pd.DataFrame(fold_diag).to_csv(DATA / "fold_diag.csv", index=False)

    print("\n=== PRIMARY CONFIRMATORY FAMILY (6 tests, BH-adjusted) ===")
    print(inf_df[["test", "n", "mean", "dayLo", "dayHi", "symbolLo", "symbolHi", "p", "q"]].to_string(index=False))

    print("\n=== RUNNER FULL_SIZE 3-SLOT RESERVED SUMMARY ===")
    p_df = pd.DataFrame(port_rows)
    sub = p_df[(p_df["screen"] == "runner") & (p_df["liq_rule"] == "full_size") & (p_df["cap"] == 3) & (p_df["slot_mode"] == "reserved")]
    cols_show = [
        "policy", "filled_n", "acted_n", "net_per_opp", "net_per_fill", "delta_vs_hold",
        "total_net", "double_cost_mean", "lat1m_mean", "slip10bp_mean", "adv_partial50_mean",
        "winners_skipped_5", "winners_degraded_5", "losers_avoided_3",
    ]
    print(sub[cols_show].to_string(index=False))

    print("\n=== RUNNER FULL_SIZE 3-SLOT RELEASE SUMMARY ===")
    sub_rel = p_df[(p_df["screen"] == "runner") & (p_df["liq_rule"] == "full_size") & (p_df["cap"] == 3) & (p_df["slot_mode"] == "release")]
    print(sub_rel[["policy", "n_orig", "filled_n", "acted_n", "net_per_opp", "delta_vs_hold", "total_net", "lat1m_mean"]].to_string(index=False))

    print("\n=== ML FOLD 4 TOP SPLIT FEATURES ===")
    top_f = sorted(fold4_model["split_counts"].items(), key=lambda kv: -kv[1])[:12]
    for k, v in top_f:
        print(f"  {k:24s}: {v}")


if __name__ == "__main__":
    main()
