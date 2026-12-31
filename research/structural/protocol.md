# Higher-timeframe breakout study · frozen 31 December 2026

## Question and status

Test whether intraday breaks of prior completed 3-, 7-, and 20-day extremes have enough continuation to overcome execution costs, and whether that outcome varies with a causal BTC regime or simultaneous altcoin crowding. This changes the level formation horizon and conditions; it does not retune the existing 5-hour level strategy. Batch 2 supplies 90 days of local history. Batch 3 is still running and is not a dependency for this first study. Results are retrospective: Nov-Dec was already examined in prior Breakaway work, so no interval here is claimed as untouched forward validation. No production code or settings change.

## Universe, time and causal signal

- Use only Batch 2 Bybit 1m and 1d candles from the shared store. Exclude BTCUSDT as a trade; require at least 20 prior complete UTC daily bars and complete 1m bars across signal and tested outcome windows. Report symbol-day coverage and every exclusion/missing count. Do not impute gaps.
- Evaluation window: 2026-10-02 00:00 through 2026-12-30 22:00 UTC. For UTC day D and lookback N in {3,7,20}, freeze the level from the N daily candles whose UTC open dates are D-N,...,D-1. These bars must be closed by D 00:00 UTC.
- Aggregate synchronized 1m OHLCV into UTC-aligned 5m candles. Signal on the first 5m close in day D that crosses above the frozen N-day high (UP) or below the frozen N-day low (DOWN), with the immediately preceding 5m close on the other side or equal. One signal per symbol, side and N-day lookback per UTC day. Enter at the next 1m open. No daily or minute bar after the decision close may enter a feature.
- Signal stop is the opposite extreme of the completed signal 5m candle. If stop width is non-positive, entry/open is missing, or any required path bar is missing, retain an explicit exclusion count and do not fill forward. This is a deliberately simple common stop for comparable risk accounting, not a claim of optimal placement.
- At signal time classify BTC using the latest closed minute: trailing 60m return < -0.3% = dump; > +0.3% = rise; otherwise quiet if trailing 60m realized volatility < 0.4%; else chop. Use minute log returns and the population sum-of-squares square root, in percent units. Mark unavailable if the full window is incomplete.
- Crowding is the number of distinct non-BTC symbols with a signal at the same UTC 5m close and side across all three N values; deduplicate symbols. `isolated`=1, `small`=2-3, `crowded`>=4. This is simultaneous-event crowding, not a future rotation feature.

## Outcomes and execution

- Common maximum holds: 60, 240 and 1,440 minutes. Exit at the close of the last complete minute in the horizon; no future extrema are called realized returns. Compare fixed $500 notional with risk sizing `min($500, $5 / stop_fraction)`. Primary outcome is net dollars per admitted event and net return on entry notional.
- Also evaluate first-touch +1R and +2R targets against the common signal stop, within 240 minutes. Stop wins same-minute ties. Stop-market fill is the worse of stop and minute open. Target fills at target. If neither level touches, exit at minute-240 close. Report touched counts and time-to-touch; do not call MFE realized.
- Taker fee 5.5 bp per side on actual entry and exit notional. Primary slippage is zero because OHLCV cannot identify spread/queue; mandatory stress adds 5 bp per side and a separate 2x-fee case (11 bp per side). Report $100, $500 fixed notionals and a capacity-capped case with size no greater than 1% of the mean turnover of the 30 fully pre-entry minutes (turnover is only an OHLCV liquidity proxy). Also report the share and notional rejected by this capacity cap. No funding is included in the primary; disclose it as a limitation and do not assert net profitability for holds crossing funding without a funding replay.
- Use only signal bars with a complete 240-minute future path for the common exit comparisons; report the censored count separately. The 1,440-minute outcome is consequently reduced near the sample end and must show its own eligible count. Keep all valid losers and zero/negative outcomes.

## Confirmatory comparisons and inference

- Primary family is 18 fixed-notional net means: lookbacks {3,7,20} x holds {60,240,1440} x directions pooled. Apply Benjamini-Hochberg at 5% to two-sided UTC-day sign-flip permutation p-values for net mean > 0 (20,000 draws; seed fixed in implementation). A positive claim requires positive fee-adjusted mean, BH q<0.05, 95% UTC-day block-bootstrap CI above zero, and no single-day or single-symbol deletion reversing the mean below zero. Show gross, fees, slippage stress, counts and day/symbol deletion ranges.
- Fixed $100, risk-normalized sizing, target policies, state/crowding cells and their interactions are secondary/descriptive. They cannot be promoted to confirmatory discoveries. Do not choose state thresholds, target multiple, hold horizon or capacity cutoff after seeing outcomes.
- Bootstrap whole UTC days (4,000 resamples, seed fixed) and separately whole symbols. Show both intervals. Include leave-one-day-out and leave-one-symbol-out extrema. Report top-symbol and top-day concentration. Simultaneous N-level signals remain dependent and are never counted as independent bootstrap units.
- For state/crowding maps show count, net mean, median, gross, fees and block intervals. Do not fit a flexible model on this 90-day set. No claim of BTC-adjusted alpha is allowed without a separately frozen causal beta model and sufficient untouched dates.

## Decision rule

This study can reject this specific HTF breakout implementation or nominate a hypothesis for a genuinely later frozen forward test. It cannot authorize a production change. Any future test must pre-register the symbol universe, thresholds, costs and portfolio capacity before seeing post-cutoff outcomes, and cover at least 60 distinct UTC days, 3 materially different BTC regimes, 100 distinct symbols, and 500 filled events before a production review.
