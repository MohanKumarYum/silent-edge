# The cost of requiring a clean breakout

**Keep early detection separate from trade selection.** The strongest predictor of staying clear of resistance or support was the distance already traveled beyond it relative to stop width. That rewards late confirmation. It also penalizes a very small wick, even if price subsequently accelerates.

## What was tested

The [protocol](protocol.md) preceded the new outcomes. Batch 2 of the shared store contained 66,832,431 one-minute bars against 66,832,734 scheduled slots. This replay starts 2 October 2026 at 04:00 UTC with six hours of warm-up and stops 30 December at 22:00 UTC. There were 66,512,326 eligible symbol-minutes, 295 with insufficient history, 765,888 watches, 337 censored at the end, and 22 incomplete future paths. The 209,444 eligible first entries include development data and the separate MAGMA illustration. The 555,085 other complete watches did not produce eligible entries. All eligible baseline cash flows matched the previous fee convention before funding and gap adjustments. Independent scalar replay matched 3,852 exit paths and verified all 2,563 primary admissions.

Use the [prior watch](../pressure/protocol.md), the first one-minute close across its fixed five-hour level within 15 minutes, next minute open entry, and the same initial stop and deadline. One signal per symbol/side per hour. Decisions use signal-close information only. Outcomes require contiguous paths, so the tiny set with missing paths is omitted from historical ranks as well. BTC is a factor only. MAGMA is excluded from training, peer breadth and performance statistics. Simultaneous counts and ranks can include its observed signal. The exchange universe is a later snapshot with available closed listings and trading dates. This cannot establish that every historical contract was recovered.

Four expanding fits tested 1–15 November, 16–30 November, 1–15 December and 16 December through cutoff. Each trained only on watch paths finished by its start. There were 137,790 non-MAGMA test entries across 520 symbols and 60 calendar days. Earlier research used overlapping dates. These are retrospective time splits, not prospective confirmation. The ongoing two-year extension was excluded.

## Prediction and ranking

Fit 24 rounds of depth-two squared-error trees on training-only bins, step .17, minimum 250 per leaf and 100 pseudo-observations of regularization. Use the 95th percentile of training scores as a fixed screen per fold. Scores are ranks, not calibrated probabilities. The main target is **no strict intraminute cross back through the level for 15 minutes** beginning at entry. A separate label requires 1R before any retrace or stop within 15 minutes, excluding ties. The dollar model targets hold net. Current inputs include level clearance, price acceleration, turnover and price response, 60m beta, BTC-adjusted strength, breadth, simultaneous ranks, open interest change from observations at least 15 minutes old and latest settled funding. No missing OI or funding predictors among test entries. Bar turnover is not aggressor flow.

|Screen, 3 slots|Admitted|No retrace|1R before retrace|Net hold/fill|
|---|---:|---:|---:|---:|
|Continuation|2,563|61.1%|13.8%|−$0.602|
|Without positioning|2,563|61.1%|13.8%|−$0.602|
|15m volatility|3,068|22.3%|10.7%|−$0.514|
|Predicted net dollars|616|27.1%|10.9%|−$0.586|

Unfiltered no-retrace prevalence was 24.3%. The continuation advantage over volatility was 38.84 points [36.52, 41.13] by UTC day. Removing OI and funding changed zero continuation scores. In the final fit 16 of 24 root splits used level clearance divided by stop width. A descriptive rule using clearance divided by 15m volatility alone delivered 61.2% no-retrace and −$0.603 hold. A high score primarily describes geometry. It does not identify repeatable profits.

## Execution and exposure

At each minute, rank contemporaneous qualifying signals only. Reject duplicate symbols, reserve up to three slots (two per side) through the common deadline, and compare exits on identical admissions. Worst nominal exposure is $1,500. The reserved test does not reinvest early proceeds. Separate release tests reopen a slot the minute after exit. Dollars are uncompounded, with no exchange liquidation model or actual order book.

Sizes are the smaller of $500 and $5 divided by fractional stop distance at decision close. Charge 5.5 bp per side on actual entry/exit values, double for stress. Approximate funding with the previous close and recorded settlement rate on positions carried across a settlement boundary, excluding entry at that boundary. Short and long stops execute at the worse of open and stop. Initial stop wins intraminute ties. No other spread, latency or impact unless specified. BTC residual subtracts signed pre-watch beta times BTC return to exit-minute close. For the partial arm the factor uses final exit time for the whole position, an approximation. Drawdown is from cumulative results attributed to entry days, not intraday marked equity.

|Paired policy|Net/fill|Double cost|Delta vs hold, day 95% CI|
|---|---:|---:|---|
|Stop or watch +60m|−$0.602|−$1.047|Reference|
|+1R|−$0.603|−$1.048|Descriptive|
|+2%|−$0.611|−$1.056|Descriptive|
|Half at 1R, scratch remainder|−$0.591|−$1.036|+$0.011 [−0.078, 0.088]|
|Two ATR trail|−$0.442|−$0.887|+$0.160 [−0.037, 0.343]|
|Failed third close|−$0.634|−$1.079|−$0.032 [−0.072, 0.004]|
|15m timeout|−$0.738|−$1.184|Descriptive|
|UP trail, DOWN +2%|−$0.504|−$0.950|+$0.097 [−0.073, 0.251]|

The trail ratchets from prior completed closes using twice the frozen 15-bar average true range, floored at 10 bp. Scratch becomes active after the 1R bar with a 12 bp buffer capped at 0.9R. A third close inside the level exits next open. Delayed entry skips invalidations and retains the original size. No subsequent re-entry. The trail made $9.68 gross versus $1,141.41 fees. Releasing slots early increased trade count from 2,563 to 4,539 and loss from $1,132 to $2,073. Reserved trail means at 1/3/5/10 slots were −$0.461/−$0.442/−$0.456/−$0.447. No capacity fixed the economics.

[Inference](../data/continuation/inference.csv) uses 4,000 bootstrap draws separately by UTC date and symbol, single-cluster deletions, 19,999 day-level sign draws and BH across eight protocol tests. No exit advantage survived. Independence of adjacent dates is imperfect. The additional liquidity, geometry and target screens below are exploratory and excluded from this family.

## Why the MAGMA move was missed

At 15:47 UTC on 30 December MAGMA entered at 4.6780 over 4.6756. Its clearance was 0.051% and stop width 2.406%. The immediate low of 4.6717 invalidated the no-retrace label. Its continuation score was .060 versus a .483 cutoff. It passed both volatility and the fresh +2% model. Hold net was $79.64, half $42.20, trail $19.65 and +2% $3.93 including estimated funding. These are illustrative next-open simulations from a case already known before research.

## Liquidity and revised target, exploratory

Median turnover averaged over the 30 pre-watch minutes was $107/minute on the primary admissions versus mean size $405. The follow-up required the entire simulated position to fit within 1% of that pre-watch average **before** ranking. This is a participation proxy only. The runner model targets +2% from the actual entry before the stop within 30 minutes, with stop priority, ignoring any later retrace.

|Screen after capacity and participation constraints|Fills|Reached +2% in 30m|Hold|+1R|+2% exit|ATR|
|---|---:|---:|---:|---:|---:|---:|
|Continuation|170|40.0%|−.202|+.079|−.091|−.157|
|Volatility|1,498|54.1%|−.275|−.030|−.144|−.051|
|Runner|1,558|53.4%|−.347|−.039|−.126|−.070|

Of the runner model's 832 target successes, 619 recrossed the level within 15m. For 462 that happened in an earlier minute than target, 21 were same-minute ambiguous, and the remaining 136 occurred later. A target event and its preceding path are outcome diagnostics. One cannot select these winners in advance.

The +2% execution arm could hit until the original deadline or close positive without a target. It made money on 61.36% of fills yet earned $2.53 per winner against $4.35 per loser. Its $55.90 gross failed to cover $252.26 fees, with $0.45 estimated funding received. **No positive double-cost mean** appeared across the 162 descriptive combinations. The largest nominal mean, $0.284 on 90 trades above $50k/minute with continuation and 1R, had day interval [−0.627, 1.209] and went negative after deleting the two largest symbol contributors. It is a selection artifact candidate.

## Reproduction and outputs

From this folder with Python 3.13, numpy and pandas, run dataset.py, exits.py, model.py, portfolio.py, check.py, liquid.py and retest.py in order. The shared store is read-only for those scripts. The ignored local pickle and compressed array caches are regenerable. Optional archive.py records the aggregate tables and protocol under experiment_runs and experiment_results, with content-based duplicate prevention. No network or production logic is used.

[Fold checks](../data/continuation/folds.csv) · [Portfolio grid](../data/continuation/portfolio.csv) · [Direction](../data/continuation/direction.csv) · [Liquidity grid](../data/continuation/liquidity.csv) · [Liquid tickets](../data/continuation/liquid_tickets.csv.gz) · [Retrace timing](../data/continuation/retest_audit.csv) · [MAGMA example](../data/continuation/magma_screen.csv)
