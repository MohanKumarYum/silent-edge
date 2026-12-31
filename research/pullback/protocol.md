# Causal 1–3 minute pullback quality protocol · 31 December 2026

Recorded and frozen in `research/pullback/protocol.md` **before** computing any pullback-policy outcomes. This is a retrospective chronological study on Batch 2 (90-day 1m history, `2026-10-02 04:00 UTC` through `2026-12-30 22:00 UTC`). Because December was inspected in prior pressure and continuation studies, these expanding folds are retrospective time splits, not untouched forward validation. No production scanner, routing, threshold, or trading setting changes.

## 1. Frozen universe, opportunity IDs, splits and costs

- Reuse the exact 209,444 eligible first entries from `research/continuation/` (`results.pkl` and `prices.npz`), joined 1-to-1 by `(symbol, t, side)` with an explicit assertion against `first_entry`.
- Exclude `MAGMAUSDT` and `BTCUSDT` from all training, ranking, and performance statistics. Preserve `MAGMAUSDT` (`2026-12-30 15:47 UTC`) as a separate diagnostic illustration only.
- Use the exact four purged expanding chronological folds:
  - Fold 1: Nov 1–15 | Fold 2: Nov 16–30 | Fold 3: Dec 1–15 | Fold 4: Dec 16–30 22:00 UTC (`137,790` non-MAGMA test entries across 520 symbols and 60 calendar days).
  - Training cutoff purge: `t + 60 <= fold_start` (entire 60-minute watch path completed before the test fold begins).
- Preserve **all** initial entries in every denominator, including trades that hit the initial stop during minutes 0–2 before later management decisions.
- Exact baseline sizing and cost convention:
  - `size = min($500, $5 / width)` where `width = side * (first_close - stop) / first_close`.
  - Taker fee `5.5 bp` (`0.00055`) per side on actual entry and exit notional (`units * (|entry| + |exit|)`), doubled to `11 bp` per side for fee stress.
  - Explicit funding carry across settlement boundaries from `prices.npz`.
  - Stops fill at the worse of bar `open` and `stop` (gap-through included). Initial stop strictly wins any same-minute tie against any target.

## 2. Causal 1–3 minute features (zero look-ahead)

At each completed post-entry minute `k in {1, 2, 3}` (bar index `m = k - 1`), compute strictly from closed bars `0..m` and pre-entry state (decisions apply only at `open[k]`):

- Adverse penetration below broken level `lev`: `pen_level_r = max(0, lev - min_low_0..m) / risk` and `pen_level_atr = max(0, lev - min_low_0..m) / (atr * first_close)`.
- Max adverse and favorable excursion in initial R: `mae_r = max(0, entry - min_low_0..m) / risk`, `mfe_r = max(0, max_high_0..m - entry) / risk`.
- Time underwater and reclaim: `frac_under_level` (fraction of closed bars `0..m` with `close <= lev`), `frac_under_entry`, `reclaimed_level` (`pen_level_r > 0` and `close[m] > lev`), `close_vs_level_r`, `close_vs_entry_r`.
- Range location and recovery velocity: `close_loc_k = (close[m] - min_low_0..m) / max(1e-10*|entry|, max_high_0..m - min_low_0..m)`, `recovery_vel_r = (close[m] - min_low_0..m) / risk`.
- Turnover relative to pre-watch 30m mean (OHLCV turnover proxy, not aggressor flow): `turn_ratio_m = log((turnover[m] + 1) / (expm1(liquidity) + 1))` and `turn_trend_k = log((turnover[m] + 1) / (turnover[0] + 1))` fetched read-only from `candles_1m`.
- Market context at `k`: `btc_adj_ret_k = side * (log(close[m]/entry) - beta * log(btc_close[m]/btc_open))`, causal peer breadth at `time + k` (forward-filled at most 3m with a staleness flag), and `breadth_delta_k`.

## 3. Causal 3-minute state taxonomy (diagnostic)

Partition all initial entries into five mutually exclusive, strictly causal groups observable at `open[3]`:
0. `stopped_early`: hit initial stop during minutes `0..2`.
1. `direct_cont`: survived `0..2`, never breached broken level (`pen_level_r == 0`), and `close[2] > entry`.
2. `shallow_reclaim`: survived `0..2`, breached level modestly (`0 < pen_level_r <= 0.35`), and reclaimed (`close[2] > lev` and `close_loc_3 >= 0.50`).
3. `deep_failure`: survived `0..2`, either breached deeply (`pen_level_r > 0.35`) or closed inside level (`close[2] <= lev`) with weak recovery (`close_loc_3 < 0.50`).
4. `flat_stall`: all other surviving trades (neither clean breakout nor deep failure).

## 4. Policies compared on identical admissions

### Liquidity and admission screens
- Primary liquidity screen (`full_size`): require `liquid_fraction == 1.0` (entire simulated size fits within 1% of trailing 30m average pre-watch minute turnover) **before** ranking.
- Secondary unscreened pool (`original`): exact baseline admission rules from `research/continuation/`.
- Evaluate across three entry screens under 3-slot (max 2/side, 1/symbol) reserved portfolios:
  1. `runner` (the fresh +2% model from `continuation/liquid.py`, primary screen)
  2. `vol` (top 5% 15m realized volatility, model-free movement benchmark)
  3. `all_liquid` (all `full_size` entries without top-5% pre-filtering, tie-broken strictly by pre-entry `liquidity` descending so it stays model-free)

### Early participation + conditional management (decisions strictly at `open[k]`)
- `hold`: baseline (initial stop or watch `+60m` deadline).
- `atr`: baseline 2-ATR close-based trail from `continuation`.
- `P2`: baseline `+2%` target / stop / deadline.
- `fail3`: legacy full exit at `open[3]` if `close[2] <= lev`.
- `cut_deep_m13`: at each minute `k in {1, 2, 3}`, exit 100% at `open[k]` if `pen_level_r > 0.50` and `close[k-1] <= lev` and `close_loc_k < 0.35`; otherwise `hold`.
- `cut_deep_atr`: same causal deep-failure cut paired with `atr` trail on survivors.
- `trim_half_m3`: at `open[3]`, cut 50% of exposure if `close[2] <= lev` and `close_loc_3 < 0.50`; hold remaining 50% on initial stop to deadline.
- `tighten_reclaim_m3`: at `open[3]`, if dipped below level and reclaimed (`pen_level_r > 0`, `close[2] > lev`, `recovery_vel_r >= 0.20`), ratchet stop to `max(stop, min_low_0..2 - 0.10 * risk)`; if failed (`close[2] <= lev` and `close_loc_3 < 0.40`), exit 100% at `open[3]`.
- `ml_cut_m3`: expanding 4-fold depth-2 regularized gradient-boosted tree (24 trees, step 0.17, min leaf 250, reg 100) trained only on `t + 60 <= fold_start` survivors to predict `cut3_net - hold_net`; exits 100% at `open[3]` when predicted incremental gain `> 0` (also report `> $0.25` threshold as `ml_cut_m3_strict`).
- `ml_trim_m3`: uses the same OOS incremental prediction to cut 50% when `> 0` and 100% when `> $0.50`.

### Delayed entry (separated from early participation)
- `delay_reclaim_3m`: do not enter at `open[0]`; wait through minutes `0..2`, and enter at `open[3]` (same original stop and size, plus a risk-budget-preserving rescaled diagnostic `delay_reclaim_3m_rescaled`) only if trade did not hit stop in `0..2`, `open[3] > stop`, and minute-3 state is `direct_cont` or `shallow_reclaim`. Evaluated strictly per **original** opportunity (skipped entries contribute `$0`, reported alongside `filled_n`, `rejected_n`, `winners_skipped`, `winners_degraded`, and `losers_avoided`).

## 5. Primary tests, uncertainty and stress suite

- Primary confirmatory family (6 tests on `runner` `full_size` 3-slot reserved portfolio, 19,999 UTC-day sign permutations with Benjamini-Hochberg FDR):
  1. `cut_deep_m13 - hold`
  2. `trim_half_m3 - hold`
  3. `tighten_reclaim_m3 - hold`
  4. `ml_cut_m3 - hold`
  5. `delay_reclaim_3m - hold` (per original opportunity)
  6. `ml_cut_m3` absolute net per original opportunity
- Report for every policy: net per original opportunity, total net, gross, fees, funding, BTC residual, winners missed (`hold_net >= $5` and `>= $10`), losers avoided (`hold_net <= -$3`), top-2 symbol removal (`ex_top2`), UTC-day and symbol 4,000-draw cluster bootstrap 95% CIs, leave-one-day-out and leave-one-symbol-out min/max.
- Execution stresses on primary policies: double fees (`11 bp`/side), `+1m` extra latency (acting at `open[k+1]`), `10 bp` market-exit slippage, uniform `50%` size and adverse-selection partial fills (`50%` fill on winning delayed entries, `100%` on losing delayed entries), capacities `1, 3, 5, 10` slots, and `reserved` vs `release` slot policies.
- Independent scalar replay verification (`check.py`) against raw `audit_store.db` 1m bars and funding rates on >= 400 deterministic test tickets to `< 1e-6` dollar tolerance.
