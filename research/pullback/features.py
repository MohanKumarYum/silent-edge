"""Causal 1-3m pullback features and vectorized execution engine.

Reads research/data/continuation/{results.pkl,prices.npz} and performs short, indexed,
read-only per-symbol turnover lookups against audit_store.db via reader.connect().
Never writes to shared tables or modifies continuation caches.
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
DATA = HERE.parent / "data" / "pullback"
CONT = DATA.parent / "continuation"
sys.path.insert(0, str(HERE.parent / "history"))
from reader import connect  # noqa: E402


def fetch_post_turnover(df: pd.DataFrame) -> np.ndarray:
    """Fetch exact 1m bar turnover for minutes [time, time+1, time+2] per entry.
    Uses short per-symbol read-only queries so the active Batch 3 writer can checkpoint WAL."""
    n = len(df)
    out = np.full((n, 3), np.nan, dtype=np.float64)
    db = connect()
    try:
        grouped = df.groupby("symbol", sort=False).indices
        total_syms = len(grouped)
        t0 = time.time()
        for idx_s, (sym, row_idxs) in enumerate(grouped.items(), 1):
            times = df["time"].values[row_idxs]
            req_min = np.unique(np.concatenate([times, times + 1, times + 2]))
            req_ms = req_min * 60_000
            lookup = {}
            for start in range(0, len(req_ms), 400):
                chunk = req_ms[start : start + 400].tolist()
                q = f"SELECT ts, turnover FROM candles_1m WHERE symbol=? AND ts IN ({','.join('?' * len(chunk))})"
                for ts, turn in db.execute(q, [sym, *chunk]):
                    lookup[ts // 60_000] = float(turn)
            for r_i, tm in zip(row_idxs, times):
                for k in (0, 1, 2):
                    val = lookup.get(int(tm + k))
                    if val is not None:
                        out[r_i, k] = val
            if idx_s % 100 == 0 or idx_s == total_syms:
                print(
                    f"  turnover sync: {idx_s}/{total_syms} symbols ({time.time() - t0:.1f}s)",
                    flush=True,
                )
    finally:
        db.close()
    return out


def causal_breadth_post(df: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
    """Build strictly causal signed peer breadth at time+1, time+2, time+3 from non-MAGMA/non-BTC
    rows of results.pkl. Forward-fills up to 3 minutes from earlier minutes only; records staleness."""
    clean = df[~df["symbol"].isin(["MAGMAUSDT", "BTCUSDT"])]
    raw_b = (clean["side"] * clean["breadth"]).groupby(clean["time"]).first().sort_index()
    min_t = int(df["time"].min())
    max_t = int(df["time"].max()) + 4
    grid = pd.Series(np.nan, index=np.arange(min_t, max_t + 1, dtype=np.int64))
    grid.loc[raw_b.index] = raw_b.values
    exact = grid.notna().to_numpy()
    filled = grid.ffill(limit=3).to_numpy()

    times = df["time"].to_numpy(dtype=np.int64) - min_t
    side = df["side"].to_numpy(dtype=np.float64)
    b0_raw = side * df["breadth"].to_numpy(dtype=np.float64)
    b_post = np.zeros((len(df), 3), dtype=np.float64)
    stale = np.zeros((len(df), 3), dtype=np.float64)
    for k in (1, 2, 3):
        vals = filled[times + k]
        is_exact = exact[times + k]
        use = np.where(np.isfinite(vals), vals, b0_raw)
        b_post[:, k - 1] = side * use
        stale[:, k - 1] = (~is_exact).astype(np.float64)
    return b_post, stale


def first_hit(mask: np.ndarray) -> np.ndarray:
    return np.where(mask.any(axis=1), mask.argmax(axis=1), 60)


def build_micro_features(
    df: pd.DataFrame,
    o: np.ndarray,
    h: np.ndarray,
    l: np.ndarray,
    c: np.ndarray,
    btc: np.ndarray,
    turn_post: np.ndarray,
    b_post: np.ndarray,
    b_stale: np.ndarray,
) -> dict[str, np.ndarray]:
    """Compute strictly causal 1-3m pullback features and 3m state taxonomy.
    Uses ONLY bars m in {0, 1, 2} (strictly observable by open[3])."""
    n = len(df)
    s = df["side"].to_numpy(dtype=np.float64)
    last = df["length"].to_numpy(dtype=np.int64) - 1
    lev = s * df["level"].to_numpy(dtype=np.float64)
    stop = s * df["stop"].to_numpy(dtype=np.float64)
    entry = o[:, 0]
    risk = entry - stop
    atr_px = df["atr"].to_numpy(dtype=np.float64) * df["first_close"].to_numpy(dtype=np.float64)
    beta = df["beta"].to_numpy(dtype=np.float64)
    btc_open = df["btc_open"].to_numpy(dtype=np.float64)
    b0 = df["breadth"].to_numpy(dtype=np.float64)
    pre_turn = np.expm1(df["liquidity"].to_numpy(dtype=np.float64))

    # Stop survival strictly within minutes 0..2 (never inspect m >= 3 here)
    sl_02 = first_hit(l[:, :3] <= stop[:, None])
    sl_min_02 = np.where(sl_02 < 3, sl_02, 60)

    feat: dict[str, np.ndarray] = {}
    feat["survived_m1"] = ((sl_min_02 >= 1) & (last >= 1)).astype(np.int8)
    feat["survived_m2"] = ((sl_min_02 >= 2) & (last >= 2)).astype(np.int8)
    feat["survived_m3"] = ((sl_min_02 >= 3) & (last >= 3)).astype(np.int8)

    for k in (1, 2, 3):
        m = k - 1
        cum_low = l[:, :k].min(axis=1)
        cum_high = h[:, :k].max(axis=1)
        cum_rng = np.maximum(1e-10 * np.abs(entry), cum_high - cum_low)
        pen_px = np.maximum(0.0, lev - cum_low)
        feat[f"pen_level_r_{k}"] = pen_px / risk
        feat[f"pen_level_atr_{k}"] = pen_px / np.maximum(1e-10 * np.abs(entry), atr_px)
        feat[f"mae_r_{k}"] = np.maximum(0.0, entry - cum_low) / risk
        feat[f"mfe_r_{k}"] = np.maximum(0.0, cum_high - entry) / risk
        feat[f"frac_under_level_{k}"] = (c[:, :k] <= lev[:, None]).mean(axis=1)
        feat[f"frac_under_entry_{k}"] = (c[:, :k] <= entry[:, None]).mean(axis=1)
        feat[f"reclaimed_level_{k}"] = ((pen_px > 0) & (c[:, m] > lev)).astype(np.float64)
        feat[f"close_vs_level_r_{k}"] = (c[:, m] - lev) / risk
        feat[f"close_vs_entry_r_{k}"] = (c[:, m] - entry) / risk
        feat[f"close_loc_{k}"] = (c[:, m] - cum_low) / cum_rng
        feat[f"recovery_vel_r_{k}"] = (c[:, m] - cum_low) / risk

        tk = turn_post[:, m]
        t_miss = ~np.isfinite(tk)
        tk_safe = np.where(t_miss, pre_turn, tk)
        feat[f"turn_miss_{k}"] = t_miss.astype(np.float64)
        feat[f"turn_ratio_{k}"] = np.log((tk_safe + 1.0) / (pre_turn + 1.0))
        if k > 1:
            t0_safe = np.where(np.isfinite(turn_post[:, 0]), turn_post[:, 0], pre_turn)
            feat[f"turn_trend_{k}"] = np.log((tk_safe + 1.0) / (t0_safe + 1.0))

        raw_ret = s * np.log(np.abs(c[:, m]) / np.abs(entry))
        btc_ret = np.log(btc[:, m] / btc_open)
        feat[f"btc_adj_ret_{k}"] = raw_ret - s * beta * btc_ret
        feat[f"breadth_{k}"] = b_post[:, m]
        feat[f"breadth_delta_{k}"] = b_post[:, m] - b0
        feat[f"breadth_stale_{k}"] = b_stale[:, m]

    stopped_early = sl_min_02 < 3
    direct_cont = (~stopped_early) & (feat["pen_level_r_3"] == 0.0) & (c[:, 2] > entry)
    shallow_reclaim = (
        (~stopped_early)
        & (feat["pen_level_r_3"] > 0.0)
        & (feat["pen_level_r_3"] <= 0.35)
        & (c[:, 2] > lev)
        & (feat["close_loc_3"] >= 0.50)
    )
    deep_failure = (
        (~stopped_early)
        & (~direct_cont)
        & (~shallow_reclaim)
        & ((feat["pen_level_r_3"] > 0.35) | ((c[:, 2] <= lev) & (feat["close_loc_3"] < 0.50)))
    )
    feat["state3"] = np.where(
        stopped_early,
        "stopped_early",
        np.where(
            direct_cont,
            "direct_cont",
            np.where(shallow_reclaim, "shallow_reclaim", np.where(deep_failure, "deep_failure", "flat_stall")),
        ),
    )

    # Strictly causal 1-3m rule decisions (observable by open[3])
    cut_m = np.full(n, 60, dtype=np.int64)
    for k in (1, 2, 3):
        trig = (feat[f"pen_level_r_{k}"] > 0.50) & (c[:, k - 1] <= lev) & (feat[f"close_loc_{k}"] < 0.35)
        cut_m = np.where((cut_m == 60) & trig, k, cut_m)
    feat["cut_deep_m"] = cut_m
    feat["cut_deep_trig"] = ((cut_m < 60) & (cut_m <= sl_min_02) & (cut_m <= last)).astype(np.int8)
    feat["fail3_trig"] = ((c[:, 2] <= lev) & (sl_min_02 >= 3) & (last >= 3)).astype(np.int8)

    trim_flag = (c[:, 2] <= lev) & (feat["close_loc_3"] < 0.50)
    feat["trim_half_trig"] = (trim_flag & (sl_min_02 >= 3) & (last >= 3)).astype(np.int8)

    reclaim_trig = (feat["pen_level_r_3"] > 0.0) & (c[:, 2] > lev) & (feat["recovery_vel_r_3"] >= 0.20)
    fail_trig = (c[:, 2] <= lev) & (feat["close_loc_3"] < 0.40)
    feat["tighten_reclaim_act"] = np.where(
        (sl_min_02 < 3) | (last < 3), 0, np.where(fail_trig, -1, np.where(reclaim_trig, 1, 0))
    ).astype(np.int8)

    return feat


def main():
    t_start = time.time()
    print("Loading continuation results.pkl and prices.npz...", flush=True)
    df = pd.read_pickle(CONT / "results.pkl")
    assert (df["symbol"] != "BTCUSDT").all(), "BTCUSDT unexpectedly present in results.pkl!"
    bars = np.load(CONT / "prices.npz")["bars"]
    n = len(df)
    assert bars.shape == (n, 6, 60), bars.shape
    rows = np.arange(n)

    s = df["side"].to_numpy(dtype=np.float64)
    o = bars[:, 0] * s[:, None]
    h = np.where(s[:, None] == 1, bars[:, 1], -bars[:, 2])
    l = np.where(s[:, None] == 1, bars[:, 2], -bars[:, 1])
    c = bars[:, 3] * s[:, None]
    carry = bars[:, 4].cumsum(axis=1)
    btc = bars[:, 5]

    assert np.isfinite(bars).all()
    assert np.allclose(o[:, 0], s * df["first_entry"].to_numpy()), "prices.npz misaligned with results.pkl!"

    last = df["length"].to_numpy(dtype=np.int64) - 1
    lev = s * df["level"].to_numpy(dtype=np.float64)
    stop = s * df["stop"].to_numpy(dtype=np.float64)
    size = df["size"].to_numpy(dtype=np.float64)
    entry = o[:, 0]
    risk = entry - stop
    assert (risk > 0).all()
    atr_px = df["atr"].to_numpy(dtype=np.float64) * df["first_close"].to_numpy(dtype=np.float64)
    beta = df["beta"].to_numpy(dtype=np.float64)
    btc_open = df["btc_open"].to_numpy(dtype=np.float64)

    def at(arr, k_idx):
        return arr[rows, k_idx]

    def calc_pnl(
        exitpx,
        k_idx,
        free_min,
        exited_at_open=None,
        delay=0,
        entry_slip_bp=0.0,
        custom_size=None,
    ):
        ent = o[:, delay]
        if entry_slip_bp > 0:
            ent = ent + (entry_slip_bp / 10_000.0) * np.abs(ent)
        sz = size if custom_size is None else custom_size
        units = sz / np.abs(ent)
        gross = units * (exitpx - ent)
        fee = 0.00055 * units * (np.abs(ent) + np.abs(exitpx))
        financing = units * (at(carry, k_idx) - carry[:, delay])
        btc_ref = btc_open if delay == 0 else btc[:, delay - 1]
        # For market exits at open[k], BTC at exit is btc_close[k-1] (or btc_open if k==0);
        # for intrabar stop / close[k] exits, BTC at exit is btc_close[k].
        btc_close_k = at(btc, k_idx)
        if exited_at_open is not None:
            prev_k = np.maximum(k_idx - 1, 0)
            btc_at_open = np.where(k_idx > 0, at(btc, prev_k), btc_open)
            btc_exit = np.where(exited_at_open, btc_at_open, btc_close_k)
        else:
            btc_exit = btc_close_k
        fac = s * sz * beta * (btc_exit / btc_ref - 1.0)
        return np.stack([gross - fee - financing, fee, financing, fac, free_min.astype(np.float64)], axis=1)

    def walk(
        sl_arr,
        target=None,
        cap=None,
        delay=0,
        market=None,
        market_slip_bp=0.0,
        entry_slip_bp=0.0,
        custom_size=None,
    ):
        cut = last if cap is None else np.minimum(cap, last)
        loss = (l <= sl_arr[:, None]) if sl_arr.ndim == 1 else (l <= sl_arr)
        if delay > 0:
            loss[:, :delay] = False
        li = first_hit(loss)
        if target is None:
            tp = np.full(n, 60, dtype=np.int64)
        else:
            tp_mask = h >= target[:, None]
            if delay > 0:
                tp_mask[:, :delay] = False
            tp = first_hit(tp_mask)
        k_idx = np.minimum(cut, np.minimum(li, tp))
        sx = sl_arr if sl_arr.ndim == 1 else at(sl_arr, k_idx)
        px = np.where(
            k_idx == li,
            np.minimum(sx, at(o, k_idx)),
            np.where(k_idx == tp, 0.0 if target is None else target, at(c, k_idx)),
        )
        exited_at_open = np.zeros(n, dtype=bool)
        if market is not None:
            hit = market <= k_idx
            k_idx = np.where(hit, market, k_idx)
            px = np.where(hit, at(o, k_idx), px)
            exited_at_open = hit
            if market_slip_bp > 0:
                px = np.where(hit, px - (market_slip_bp / 10_000.0) * np.abs(px), px)
        # Slot frees at k_idx if closed at open[k_idx], else k_idx + 1 (end of bar k_idx)
        free_min = np.where(exited_at_open, k_idx, k_idx + 1)
        return calc_pnl(
            px,
            k_idx,
            free_min,
            exited_at_open=exited_at_open,
            delay=delay,
            entry_slip_bp=entry_slip_bp,
            custom_size=custom_size,
        )

    # Reconcile baseline paths against results.pkl to 1e-7
    hold = walk(stop)
    assert np.allclose(hold[:, 0], df["hold_net"].to_numpy(), atol=1e-7), "hold_net mismatch!"
    fail3 = walk(stop, market=np.where(c[:, 2] <= lev, 3, 60))
    assert np.allclose(fail3[:, 0], df["fail3_net"].to_numpy(), atol=1e-7), "fail3_net mismatch!"
    distance = np.maximum(2.0 * atr_px, 0.001 * df["first_close"].to_numpy())
    trail_arr = np.maximum(stop[:, None], np.maximum.accumulate(c, axis=1) - distance[:, None])
    trail_arr = np.column_stack((stop, trail_arr[:, :-1]))
    atr_path = walk(trail_arr)
    assert np.allclose(atr_path[:, 0], df["atr_net"].to_numpy(), atol=1e-7), "atr_net mismatch!"
    print("Reconciled hold, fail3, and atr_net to < 1e-7 against continuation/results.pkl.", flush=True)

    # Fetch 1m turnover for minutes 0, 1, 2 from audit_store.db (read-only)
    print("Fetching 1m turnover for bars 0..2 from audit_store.db (read-only)...", flush=True)
    turn_post = fetch_post_turnover(df)
    missing_turn = int(np.isnan(turn_post).sum())
    print(f"Turnover fetched. Missing cells: {missing_turn} / {turn_post.size}", flush=True)

    # Causal post-entry breadth at time+1, time+2, time+3 (MAGMA & BTC excluded)
    b_post, b_stale = causal_breadth_post(df)

    # Build strictly causal 1-3m features and decisions
    feat = build_micro_features(df, o, h, l, c, btc, turn_post, b_post, b_stale)
    feat["orig_row"] = rows

    sl_min = first_hit(l <= stop[:, None])
    atr_sl_min = first_hit(l <= trail_arr)
    feat["sl_min"] = sl_min

    # --- Compute Frozen Causal Policies (all strictly at open[k]) ---
    cut3 = walk(stop, market=np.full(n, 3, dtype=np.int64))
    cut3_lat = walk(stop, market=np.full(n, 4, dtype=np.int64))
    cut3_slip = walk(stop, market=np.full(n, 3, dtype=np.int64), market_slip_bp=10.0)

    cut_m = feat["cut_deep_m"]
    cut_deep_m13 = walk(stop, market=cut_m)
    cut_deep_m13_lat = walk(stop, market=np.where(cut_m < 60, cut_m + 1, 60))
    cut_deep_m13_slip = walk(stop, market=cut_m, market_slip_bp=10.0)
    cut_deep_atr = walk(trail_arr, market=cut_m)
    feat["cut_deep_atr_trig"] = ((cut_m < 60) & (cut_m <= atr_sl_min) & (cut_m <= last)).astype(np.int8)

    # Also update baseline free_min (consistent slot release: end = time + free_min)
    # For P2 (from results.pkl, exited intrabar or at close[end]), free_min = P2_end + 1
    feat["hold_free"] = hold[:, 4]
    feat["atr_free"] = atr_path[:, 4]
    feat["P2_free"] = df["P2_end"].to_numpy(dtype=np.float64) + 1.0
    feat["fail3_free"] = fail3[:, 4]
    # Also update fail3_btc with open[3]-aligned BTC exit
    feat["fail3_btc_aligned"] = fail3[:, 3]

    # 3) trim_half_m3: cut 50% at open[3] if c[2] <= lev & close_loc_3 < 0.50
    trim_flag = (c[:, 2] <= lev) & (feat["close_loc_3"] < 0.50)
    trim_half_m3 = np.where(trim_flag[:, None], 0.5 * cut3 + 0.5 * hold, hold)
    trim_half_m3[:, 4] = hold[:, 4]  # remaining 50% holds slot until hold free_min
    trim_half_m3_lat = np.where(trim_flag[:, None], 0.5 * cut3_lat + 0.5 * hold, hold)
    trim_half_m3_lat[:, 4] = hold[:, 4]
    trim_half_m3_slip = np.where(trim_flag[:, None], 0.5 * cut3_slip + 0.5 * hold, hold)
    trim_half_m3_slip[:, 4] = hold[:, 4]

    # 4) tighten_reclaim_m3
    reclaim_trig = (feat["pen_level_r_3"] > 0.0) & (c[:, 2] > lev) & (feat["recovery_vel_r_3"] >= 0.20)
    fail_trig = (c[:, 2] <= lev) & (feat["close_loc_3"] < 0.40)
    tight_stop_px = np.maximum(stop, l[:, :3].min(axis=1) - 0.10 * risk)
    sl_mat = np.repeat(stop[:, None], 60, axis=1)
    sl_mat[:, 3:] = np.where(reclaim_trig[:, None], tight_stop_px[:, None], sl_mat[:, 3:])
    tight_mkt = np.where(fail_trig, 3, 60)
    tighten_reclaim_m3 = walk(sl_mat, market=tight_mkt)
    sl_mat_lat = np.repeat(stop[:, None], 60, axis=1)
    sl_mat_lat[:, 4:] = np.where(reclaim_trig[:, None], tight_stop_px[:, None], sl_mat_lat[:, 4:])
    tighten_reclaim_m3_lat = walk(sl_mat_lat, market=np.where(fail_trig, 4, 60))
    tighten_reclaim_m3_slip = walk(sl_mat, market=tight_mkt, market_slip_bp=10.0)

    # 5) delay_reclaim_3m (frozen fixed-notional + diagnostic risk-rescaled)
    st3 = feat["state3"]
    delay_ok = (sl_min >= 3) & (last >= 3) & (o[:, 3] > stop) & ((st3 == "direct_cont") | (st3 == "shallow_reclaim"))
    delay_raw = walk(stop, delay=3)
    delay_reclaim_3m = np.where(delay_ok[:, None], delay_raw, 0.0)
    delay_reclaim_3m[:, 4] = np.where(delay_ok, delay_raw[:, 4], 3.0)  # flat/skipped at open[3] -> time+3

    delay_raw_slip = walk(stop, delay=3, entry_slip_bp=10.0)
    delay_reclaim_3m_slip = np.where(delay_ok[:, None], delay_raw_slip, 0.0)
    delay_reclaim_3m_slip[:, 4] = np.where(delay_ok, delay_raw_slip[:, 4], 3.0)

    delay_ok_lat = (sl_min >= 4) & (last >= 4) & (o[:, 4] > stop) & ((st3 == "direct_cont") | (st3 == "shallow_reclaim"))
    delay_raw_lat = walk(stop, delay=4)
    delay_reclaim_3m_lat = np.where(delay_ok_lat[:, None], delay_raw_lat, 0.0)
    delay_reclaim_3m_lat[:, 4] = np.where(delay_ok_lat, delay_raw_lat[:, 4], 4.0)

    # Diagnostic risk-rescaled delay_reclaim_3m (preserves $5 risk budget at open[3])
    risk3 = np.maximum(1e-9, (o[:, 3] - stop) / np.abs(o[:, 3]))
    size3 = np.minimum(500.0, 5.0 / risk3)
    delay_rescaled_raw = walk(stop, delay=3, custom_size=size3)
    delay_reclaim_3m_rescaled = np.where(delay_ok[:, None], delay_rescaled_raw, 0.0)
    delay_reclaim_3m_rescaled[:, 4] = np.where(delay_ok, delay_rescaled_raw[:, 4], 3.0)

    feat["delay_reclaim_filled"] = delay_ok.astype(np.int8)

    policies = {
        "cut3": cut3,
        "cut3_lat": cut3_lat,
        "cut3_slip": cut3_slip,
        "cut_deep_m13": cut_deep_m13,
        "cut_deep_m13_lat": cut_deep_m13_lat,
        "cut_deep_m13_slip": cut_deep_m13_slip,
        "cut_deep_atr": cut_deep_atr,
        "trim_half_m3": trim_half_m3,
        "trim_half_m3_lat": trim_half_m3_lat,
        "trim_half_m3_slip": trim_half_m3_slip,
        "tighten_reclaim_m3": tighten_reclaim_m3,
        "tighten_reclaim_m3_lat": tighten_reclaim_m3_lat,
        "tighten_reclaim_m3_slip": tighten_reclaim_m3_slip,
        "delay_reclaim_3m": delay_reclaim_3m,
        "delay_reclaim_3m_lat": delay_reclaim_3m_lat,
        "delay_reclaim_3m_slip": delay_reclaim_3m_slip,
        "delay_reclaim_3m_rescaled": delay_reclaim_3m_rescaled,
    }
    for pname, mat in policies.items():
        assert np.isfinite(mat).all(), f"Non-finite values in {pname}"
        for col_i, suf in enumerate(("net", "fee", "fund", "btc", "free")):
            feat[f"{pname}_{suf}"] = mat[:, col_i]

    feat["delta_cut3"] = feat["cut3_net"] - df["hold_net"].to_numpy(dtype=np.float64)

    out_df = pd.concat([df, pd.DataFrame(feat, index=df.index)], axis=1)
    # Replace fail3_btc with open[3]-aligned BTC exit factor
    out_df["fail3_btc"] = out_df["fail3_btc_aligned"]
    out_df.drop(columns=["fail3_btc_aligned"], inplace=True)
    out_df.to_pickle(DATA / "pullback_panel.pkl")
    print(f"Saved research/data/pullback/pullback_panel.pkl shape={out_df.shape} in {time.time() - t_start:.1f}s", flush=True)


if __name__ == "__main__":
    main()
