# Pullback quality in the first three minutes after a five-hour level break

**Early pullback management in minutes 1 to 3 did not rescue a negative-expectancy breakout entry, and waiting three minutes for confirmation lost more per fill than entering at minute 0.** Across 1,558 liquid `runner` admissions over 60 days (November 1 to December 30, 2026), no causal 1 to 3 minute management rule produced positive net expectancy or a statistically significant improvement over holding to the initial stop and 60-minute deadline.

The microstructure explanation is direct. In the first three minutes after entry, the 54.1% of trades that stop early, stall flat, or fail deep below the level already absorb most of their damage (`-$1.65` on deep failures at minute 3) and then mean-revert slightly upward through minute 60 (`-$1.57`), so cutting them at minute 3 loses money compared with holding. Meanwhile, clean breakouts (`direct_cont`) peak at minute 3 (`+$1.64`) and bleed down to `+$0.92` by minute 60 (on shorts, from `+$1.48` down to `+$0.11`). Entering at minute 3 after a clean break or shallow reclaim misses that initial impulse and nets `-$0.587` per fill at fixed notional (`-$0.347` per fill when rescaled to preserve the `$5` risk cap).

## What was tested

The frozen [protocol](protocol.md) preceded the pullback outcomes. This study reuses the exact 209,444 eligible first entries from `research/continuation/` (`results.pkl` and `prices.npz`) joined 1-to-1 by `(symbol, t, side)` and reconciled to `< 1e-7` on `hold`, `fail3`, and `atr`. Per-minute bar turnover for minutes 0, 1, and 2 was fetched read-only from `bt_trace/breakaway/audit_store.db` (`0 / 628,332` missing cells). `MAGMAUSDT` and `BTCUSDT` were excluded from all training, peer breadth updates, ranking, and performance statistics; `MAGMAUSDT` (`2026-12-30 15:47 UTC`) is kept separately as an illustration.

Four expanding chronological fits tested November 1 to 15, November 16 to 30, December 1 to 15, and December 16 to 30 22:00 UTC (`137,790` non-MAGMA test entries across 520 symbols and 60 calendar days). Every training set was purged to `t + 60 <= fold_start`. Because December was inspected in prior pressure and continuation work, these are retrospective chronological splits, not untouched forward validation. All initial entries, including stops hit in minutes 0 to 2, stay in every denominator.

Every 1 to 3 minute feature uses closed bars `0..m` only, with decisions executed at `open[m+1]`. Costs match `research/continuation/`: `5.5 bp` per side on actual entry and exit notional, explicit funding across settlement boundaries, conservative stop-first tie resolution, and worse-of-open-or-stop fills.

Verification in [check.py](check.py) confirmed:
- Zero look-ahead across 5,000 rows: perturbing all bars `m >= 3` left all 62 minute 1 to 3 features and decisions byte-identical, and perturbing `m >= 1` left every minute-1 feature byte-identical.
- Portfolio and ML tree integrity: all 1,558 primary admissions satisfied exclusion, liquidity, size, slot (`<= 3`), per-side (`<= 2`), and single-symbol constraints, and all 409 Fold-4 `ml_model_fold4.json` tree predictions matched `evaluate.py` to `< 1e-9`.
- Independent scalar replay against raw `candles_1m` and `funding_rates` in `audit_store.db`: 520 deterministic tickets across 13 policies (6,760 execution paths) matched vectorized outputs to `< 1e-6` dollars.

## Causal 3-minute state taxonomy

At `open[3]`, every entry falls into one of five mutually exclusive causal states. The table below shows outcomes on the primary `runner` `full_size` 3-slot reserved portfolio (`n = 1,558`). Full tables across all 137,790 test entries and `all_liquid` are in [taxonomy.csv](../data/pullback/taxonomy.csv).

| State at `open[3]` | n | Share | Hit +2% | Hold net | ATR trail | Exit at `open[3]` | Delta (`cut3 - hold`) | Delayed entry at `open[3]` |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `direct_cont` | 415 | 26.6% | 73.0% | +$0.916 | +$1.666 | +$1.642 | +$0.726 | -$0.881 |
| `shallow_reclaim` | 300 | 19.3% | 72.3% | +$0.871 | +$1.412 | +$0.894 | +$0.023 | -$0.181 |
| `flat_stall` | 299 | 19.2% | 46.2% | -$0.502 | -$0.694 | -$0.691 | -$0.189 | $0.000 |
| `deep_failure` | 494 | 31.7% | 34.6% | -$1.572 | -$1.605 | -$1.655 | -$0.083 | $0.000 |
| `stopped_early` | 50 | 3.2% | 6.0% | -$5.112 | -$4.488 | -$5.112 | $0.000 | $0.000 |

Two findings stand out across this split:
1. Cutting failed trades at minute 3 hurts rather than helps. On `deep_failure` (`31.7%` of fills), exiting at `open[3]` averages `-$1.655` versus `-$1.572` for holding (`-$0.083` worse). On `flat_stall` (`19.2%`), exiting at `open[3]` is `-$0.189` worse.
2. Healthy pullbacks and clean breakouts behave differently after minute 3. An exploratory horizon check on the same 1,558 fills (stopping at initial stop or exiting at `open[m]`) shows `direct_cont` peaking at minute 3 (`+$1.642`) before fading to `+$1.375` at minute 10, `+$1.248` at minute 30, and `+$0.916` at minute 60 (shorts fade from `+$1.481` at minute 3 to `+$0.114` at minute 60). By contrast, `shallow_reclaim` rises from `+$0.894` at minute 3 to `+$1.227` at minute 15 and `+$1.613` at minute 30 before giving back to `+$0.871` at minute 60. Across all 1,558 fills combined, however, unconditional net expectancy is negative at every horizon (`m1 -$0.185`, `m2 -$0.189`, `m3 -$0.212`, `m5 -$0.240`, `m10 -$0.208`, `m15 -$0.138`, `m30 -$0.137`, `m60 -$0.347`).

## Primary confirmatory tests

The pre-registered confirmatory family contains six tests on the `runner` `full_size` 3-slot reserved portfolio (`n = 1,558`), evaluated with 4,000-draw UTC-day and symbol cluster bootstraps, leave-one-cluster-out bounds, 19,999 day-level sign permutations, and Benjamini-Hochberg adjustment ([inference.csv](../data/pullback/inference.csv)).

| Primary test (`runner`, `n = 1,558`) | Mean ($/opp) | Day 95% CI | Symbol 95% CI | Day p | BH q |
|---|---:|---|---|---:|---:|
| `cut_deep_m13 - hold` | -$0.016 | [-0.093, +0.052] | [-0.080, +0.051] | 0.7030 | 0.8339 |
| `trim_half_m3 - hold` | -$0.009 | [-0.075, +0.059] | [-0.101, +0.075] | 0.8073 | 0.8339 |
| `tighten_reclaim_m3 - hold` | -$0.020 | [-0.200, +0.161] | [-0.215, +0.166] | 0.8339 | 0.8339 |
| `ml_cut_m3 - hold` | +$0.029 | [-0.196, +0.264] | [-0.218, +0.299] | 0.8085 | 0.8339 |
| `delay_reclaim_3m - hold` | +$0.077 | [-0.128, +0.280] | [-0.147, +0.300] | 0.4698 | 0.8339 |
| `ml_cut_m3` absolute | -$0.318 | [-0.540, -0.074] | [-0.484, -0.145] | 0.0097 | 0.0579 |

Zero differential tests approached significance (`q = 0.8339` for all five). The absolute net expectancy of `ml_cut_m3` was negative across both day and symbol 95% intervals (`-$0.318/opp`, `p = 0.0097`), and every leave-one-day-out (`[-0.364, -0.285]`) and leave-one-symbol-out (`[-0.353, -0.296]`) estimate stayed negative. Full absolute intervals and leave-one-out bounds for all 13 policies are recorded in [inference.csv](../data/pullback/inference.csv).

In Fold 4 ([ml_model_fold4.json](../data/pullback/ml_model_fold4.json)), the causal tree predicting `cut3_net - hold_net` split most often on `breadth_3` (26 splits), `simultaneous` (8), `btc15` (6), `recovery_vel_r_3` (5), `trend` (4), and `mfe_r_3` (3). Rather than identifying deep pullbacks to cut, the model mostly tried to exit 3-minute bursts when contemporaneous peer breadth or crowded simultaneous signals suggested short-term exhaustion. Even with that behavior, its `+0.029` nominal lift over `hold` vanished under `+10 bp` market-exit slippage (`-$0.401/opp`, worse than `hold`).

## Execution, winners missed, stresses, and capacity

On the primary `runner` `full_size` 3-slot reserved portfolio (`n = 1,558`, 218 symbols, 60 active days, 256 baseline `hold` winners `>= $5`, 112 winners `>= $10`, 769 losers `<= -$3`), here are all policies side by side ([portfolio.csv](../data/pullback/portfolio.csv)). `Winners skipped` counts unfilled delayed entries where `hold_net >= $5`; `winners degraded` counts filled or managed trades where `hold_net >= $5` and the policy gave up at least `$2` versus `hold`; `losers avoided` counts trades where `hold_net <= -$3` and the policy improved by at least `$1`.

| Policy (`runner full_size`, 3 slots reserved) | Filled | Acted | Net/opp | Net/fill | Total net | Gross | Fees | Funding | BTC resid | Double fee | +1m lat | +10bp slip | Win skip / deg (`>= $5`) | Losers avoided (`<= -$3`) | Ex top-2 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `hold` | 1,558 | 0 | -$0.347 | -$0.347 | -$540.59 | -$298.48 | $252.37 | -$10.27 | -$0.357 | -$0.509 | - | - | 0 / 0 | 0 | -$659.22 |
| `atr` | 1,558 | 0 | -$0.070 | -$0.070 | -$109.66 | +$138.34 | $252.21 | -$4.21 | -$0.045 | -$0.232 | - | - | 0 / 189 | 634 | -$227.28 |
| `P2` | 1,558 | 0 | -$0.126 | -$0.126 | -$195.91 | +$55.90 | $252.26 | -$0.45 | -$0.111 | -$0.288 | - | - | 0 / 241 | 288 | -$305.79 |
| `fail3` | 1,558 | 478 | -$0.383 | -$0.383 | -$596.81 | -$351.78 | $252.39 | -$7.35 | -$0.400 | -$0.545 | - | - | 0 / 49 | 268 | -$712.27 |
| `cut_deep_m13` | 1,558 | 97 | -$0.363 | -$0.363 | -$565.64 | -$324.99 | $252.41 | -$11.76 | -$0.365 | -$0.525 | -$0.371 | -$0.374 | 0 / 5 | 67 | -$681.62 |
| `cut_deep_atr` | 1,558 | 70 | -$0.075 | -$0.075 | -$117.24 | +$130.43 | $252.23 | -$4.57 | -$0.037 | -$0.237 | - | - | 0 / 190 | 668 | -$227.16 |
| `trim_half_m3` | 1,558 | 435 | -$0.356 | -$0.356 | -$553.93 | -$310.45 | $252.38 | -$8.90 | -$0.369 | -$0.518 | -$0.358 | -$0.377 | 0 / 41 | 217 | -$668.58 |
| `tighten_reclaim_m3` | 1,558 | 746 | -$0.367 | -$0.367 | -$571.13 | -$327.71 | $252.40 | -$8.97 | -$0.345 | -$0.529 | -$0.364 | -$0.406 | 0 / 58 | 375 | -$706.31 |
| `ml_cut_m3` | 1,558 | 897 | -$0.318 | -$0.318 | -$494.95 | -$239.66 | $252.31 | +$2.98 | -$0.325 | -$0.480 | -$0.326 | -$0.401 | 0 / 168 | 419 | -$591.61 |
| `ml_cut_m3_strict` | 1,558 | 104 | -$0.406 | -$0.406 | -$632.24 | -$388.06 | $252.35 | -$8.16 | -$0.407 | -$0.568 | - | - | 0 / 32 | 39 | -$750.49 |
| `ml_trim_m3` | 1,558 | 897 | -$0.351 | -$0.351 | -$547.53 | -$297.84 | $252.34 | -$2.64 | -$0.362 | -$0.513 | -$0.352 | -$0.396 | 0 / 160 | 396 | -$640.74 |
| `delay_reclaim_3m` | 715 | 0 | -$0.270 | -$0.587 | -$420.06 | -$311.27 | $112.16 | -$3.36 | -$0.284 | -$0.342 | -$0.285 | -$0.335 | 101 / 58 | 480 | -$513.15 |
| `delay_reclaim_3m_rescaled` | 715 | 0 | -$0.159 | -$0.347 | -$247.90 | -$160.56 | $89.68 | -$2.33 | -$0.172 | -$0.217 | - | - | 101 / 102 | 479 | -$327.36 |

Notes on delayed entry, partial fills, capacity, screens, and fold stability:
- **Delayed entry risk budget and partial fills:** Reusing minute-0 notional at a higher `open[3]` price widens the stop distance to the original stop, causing 175 of 715 filled `delay_reclaim_3m` trades (24.5%) to lose more than `$6` (worst `-$13.95`, versus 1 of 1,558 for `hold`, worst `-$6.51`). Rescaling size at `open[3]` to preserve the `$5` risk cap (`delay_reclaim_3m_rescaled`) cuts total loss to `-$247.90`, but net per fill is still `-$0.347`, identical to `hold`. Under adverse-selection partial fills (50% fill on winning delayed entries, 100% fill on losing delayed entries), `delay_reclaim_3m` drops to `-$0.853/opp` (`-$0.625/opp` rescaled).
- **Capacity (`1, 3, 5, 10` slots reserved):** Every policy remained negative at every capacity on `runner` `full_size`. For `ml_cut_m3`, net per opportunity across 1/3/5/10 slots was `-$0.321 / -$0.318 / -$0.261 / -$0.277`. For `cut_deep_m13`, it was `-$0.194 / -$0.363 / -$0.334 / -$0.332`. For `delay_reclaim_3m`, it was `-$0.206 / -$0.270 / -$0.253 / -$0.243`.
- **Dynamic slot release (`3` slots, `runner full_size`):** Releasing slots at the exact flat minute (`time + free_min`) admitted more trades without turning any policy positive: `hold` `-$0.327` (`n = 1,654`, `-$540.77`), `atr` `-$0.049` (`n = 1,791`, `-$87.46`), `cut_deep_m13` `-$0.325` (`n = 1,663`, `-$541.27`), `tighten_reclaim_m3` `-$0.368` (`n = 1,725`, `-$634.87`), `ml_cut_m3` `-$0.259` (`n = 1,777`, `-$460.78`, `+$0.068/opp` vs hold release), and `delay_reclaim_3m` `-$0.261` (`n = 1,766`, 813 fills, `-$461.65`).
- **Alternate screens (`vol`, `all_liquid`, and unscreened `original`):** On `vol` `full_size` (`n = 1,498`), `hold` netted `-$0.275`, `cut_deep_m13` `-$0.289`, `ml_cut_m3` `-$0.243`, `delay_reclaim_3m` `-$0.214` (`-$0.472/fill`), and `atr` `-$0.051`. On model-free `all_liquid` (`n = 2,318`, tie-broken by pre-entry `liquidity` descending), `hold` netted `-$0.434`, `ml_cut_m3` `-$0.413`, and `delay_reclaim_3m` `-$0.201` (`+$0.233/opp` vs hold, `p = 0.0058`), purely from sitting out 56% of losing entries while still losing `-$0.456` per filled trade (`-$0.367/fill` rescaled). On unscreened `runner original` (`n = 3,067`), every policy lost between `-$0.247` and `-$0.662/opp`.
- **Fold and direction stability ([folds.csv](../data/pullback/folds.csv)):** On `runner` `full_size`, `hold` was positive in only 2 of 8 `(fold, side)` cells (Fold 3 UP `+$0.626`, Fold 4 DOWN `+$0.161`) and negative in all 6 others (worst: Fold 1 DOWN `-$1.127`). `cut_deep_m13`, `trim_half_m3`, and `tighten_reclaim_m3` tracked `hold` closely and stayed negative in the same 6 of 8 cells. `ml_cut_m3` was positive only in Fold 4 (UP `+$0.061`, DOWN `+$0.228`) and negative in all 6 cells of Folds 1 to 3.

## MAGMA illustration (excluded from all statistics)

On 30 December 2026 at `15:47 UTC`, `MAGMAUSDT` broke `4.6756`, entered at `4.6780` (`size = $207.80`, `stop = 4.56544`), dipped `0.035 R` below the level (`4.6717`), and closed minute 2 above the level with `close_loc_3 = 0.644`, `recovery_vel_r_3 = 0.533 R`, and `turn_ratio_3 = +0.787` ([magma_pullback.csv](../data/pullback/magma_pullback.csv)).

- Classified as `shallow_reclaim`.
- `hold`, `fail3`, `cut_deep_m13`, `trim_half_m3`, and `tighten_reclaim_m3` all kept the trade and earned `+$79.64`.
- `delay_reclaim_3m` entered at `open[3]` and earned `+$76.37` at fixed notional (`+$52.30` when risk-rescaled).
- `ml_cut_m3` predicted `+$0.173` from cutting at `open[3]` and exited for `+$2.16` (forfeiting `$77.48` of the move), illustrating the risk of allowing an ML cut rule to take tiny 3-minute profits on outliers.

## Limitations

- 1-minute OHLCV turnover is an activity proxy, not signed aggressor order flow or resting order-book depth.
- `causal_breadth_post` reconstructs post-entry market breadth from non-MAGMA/non-BTC entry instants in `results.pkl`, forward-filled up to 3 minutes (`30.8%` stale at minute 3), so breadth availability inherits upstream watch censoring in the final hour before cutoff.
- UTC-day cluster boundaries overlap by up to 60 minutes for entries between `23:01` and `23:59 UTC`.
- All four folds cover November to December 2026 (Batch 2). They are retrospective chronological splits; Batch 3 (two-year history) was still downloading during this run and was excluded.

## Reproduction and outputs

From the repository root with Python 3.13, NumPy 2.5.5, and pandas 3.1.1 (read-only against `audit_store.db`, no network calls, no production changes):

```zsh
export PYTHONDONTWRITEBYTECODE=1
export PYTHONPATH=$(echo ~/.cache/uv/wheels-v6/pypi/{numpy/2.5.5-cp313*arm64,pandas/3.1.1-cp313*arm64,python-dateutil/2.9*any,six/1*any} | tr ' ' ':')
PY=~/.local/share/uv/python/cpython-3.13-macos-aarch64-none/bin/python3
"$PY" research/pullback/features.py
"$PY" research/pullback/evaluate.py
"$PY" research/pullback/check.py
```

Outputs: [Protocol](protocol.md) · [Taxonomy](../data/pullback/taxonomy.csv) · [Portfolio grid](../data/pullback/portfolio.csv) · [Inference](../data/pullback/inference.csv) · [Folds](../data/pullback/folds.csv) · [Fold diagnostics](../data/pullback/fold_diag.csv) · [Fold-4 ML trees](../data/pullback/ml_model_fold4.json) · [MAGMA trace](../data/pullback/magma_pullback.csv) · [Primary tickets](../data/pullback/primary_tickets.csv.gz)
