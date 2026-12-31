# Breakaway | 29–30 December 2026 UTC

**No demonstrated repeatable trading alpha.** The strongest observation concerns loss severity on DOWN focus alerts. The apparent UP exit advantage is a bet on a few runners. The strongest-looking short hold is largely an unfinished book. Nothing here authorizes a scanner or routing change.

## What the sample can support

5,013 scored events across 498 symbols from 22:50 through 21:00, marked at 21:01. UP 2,973, DOWN 2,040. Focus 507, other 4,506. Ledger statuses in the cache are 655 sent, 4,347 printed, 10 recorded and one failed. Focus is the rule in the audit, not delivery status. No scored row removed. Seven BTC self-alerts remain in ledger comparisons and are excluded from alt maps. This is a scored-cache census, not a check for unscored raw events.

|Minutes required|UP|DOWN|Eligible|Too short|
|---:|---:|---:|---:|---:|
|60|2940|1952|4892|121|
|120|2887|1740|4627|386|
|240|2767|1183|3950|1063|

Observation spans 1–1,331 minutes. Zero minute gaps, zero mismatches between signal close and last closed bar. Each last daily candle was yesterday UTC. All have 20 days, 4,881 have 60, 132 lack 60. Prehistory spans 65–1,385 minutes. No 24h range can be measured. All have 60 one-minute returns, 3,891 have 48 five-minute returns over four hours. Post-60 estimates missing for 121. No backfill. Missing lag correlations from constant subwindows are omitted with counts in [lags](../data/breakaway22/lags.csv).

Only **256 distinct alert instants**, as many as 201 alerts together. Across 88 occupied UTC quarters the median count was 45.5 and maximum 267 at 05:15, with up to 236 distinct symbols per quarter. Inverse concentration of quarter weights is 59.9 equivalent equal-sized blocks, not an independent sample size. There are 24 occupied UTC hours including partial ends. Max 20 alerts per symbol. Overlapping trades, repeated symbols and correlated alt baskets make cumulative dollars unsuitable as a deployable portfolio return.

## Reconciliation and attribution

Dollars at $500 each. First column of dollars uses legacy rounding and fees. Replay charges 5.5 bp per side on actual entry and exit value. Legacy exit value adds signed profit to notional even for shorts. Reapplying legacy fees reproduced every cached result to half a cent across all ten exits. Open marks include assumed closing fees.

|Full cutoff slice|n|Legacy|Replay|Open count|Open marks|BTC component|Remainder|Hourly 95% CI per alert|
|---|---:|---:|---:|---:|---:|---:|---:|---|
|UP Tr15|2973|2278.36|2278.36|46|675.67|368.02|1910.34|−0.66 to 2.22|
|DOWN continuation ≤3%, hold|1367|1809.30|1812.25|835|4503.48|806.09|1006.16|−0.42 to 2.81|
|Non-focus +2%|4506|1596.66|1605.40|682|1160.27|933.97|671.43|−0.39 to 1.07|

The $1,809 figure is hold. Cached +3% was $1,804.87. The short hold's closed stops lost $2,691.24. A stop-only policy closes losers first by construction. Deleting open trades would bias the result just as surely as calling their marks banked gains. At common 120m the three means fall to $0.696, $0.795 and $0.126, with BTC components $0.131, $0.219 and $0.085. On the longer-history subset, replacing 60×1m with 48×5m beta changes respective BTC contributions per alert from $0.019 to −$0.029, $0.683 to $0.931 and $0.248 to $0.317. See [headlines](../data/breakaway22/headlines.csv).

BTC dollars = side × 500 × pre-alert OLS slope × BTC simple return from entry open through exit-minute close. Intraminute fills have up to one minute of benchmark mismatch. Residual includes fees, other common factors, selection and model error. It does not identify alpha. Raw directional unstopped gross / BTC / residual dollars follow, using all eligible rows at each horizon. [Split table](../data/breakaway22/split.csv) also includes stopped trades.

|Side|15m|60m|120m|
|---|---|---|---|
|UP|0.397 / 0.064 / 0.333|1.195 / 0.264 / 0.932|1.188 / 0.066 / 1.122|
|DOWN|−0.293 / −0.170 / −0.123|−0.066 / 0.052 / −0.119|0.132 / −0.106 / 0.238|

## Three findings worth challenging

Paired or group differences at 120m in dollars per alert. Positive favors the first term. Intervals are percentile bootstraps. Last two ranges delete each hour or symbol once. Focus contrast excludes BTC, exit contrasts retain the complete ledger.

|Contrast|Effect|BTC / remainder|30m CI|60m CI|Symbol CI|Delete hour|Delete symbol|BH q|
|---|---:|---|---|---|---|---|---|---:|
|DOWN focus − other, stopped hold|−6.99|+0.23 / −7.22|−10.32…−3.27|−9.60…−4.34|−11.53…−2.81|−7.44…−6.17|−7.54…−5.10|.003|
|DOWN +2% − Tr15|1.05|0.13 / 0.92|0.52…1.52|0.46…1.56|0.63…1.54|0.90…1.22|0.91…1.11|.087|
|UP Tr15 − +2%|0.67|0.07 / 0.60|0.05…1.33|0.03…1.38|−0.29…1.96|0.51…0.78|0.18…0.73|.245|

1. **Size of loss dominates frequency.** DOWN focus (163) stopped 36.8% versus 38.1% for 1,574 others, yet median stop width was 3.62% versus 0.79%. Only 6.1% reached 2R before SL versus 19.1%. Net means −$6.56 versus +$0.43 shrink to −$1.02 versus +$0.34 with capped sizing. In the overlapping 2–3% risk band means were −$1.24 versus −$0.73. Above 3% only 16 non-focus controls exist. Focus selects wide, extended moves and multi-level breaks. Its independent causal effect is unidentified. UP focus averaged +$3.51 versus +$0.39 but had a worse median (−$3.78 versus −$2.07). On the same mature UP focus rows, holding to session end averaged −$4.31. The pooled seven legacy losses conflate direction, stop size and time held.
2. **DOWN fixed exits mainly avoid a poor trail.** +2% made $0.23 versus −$0.82, +3% made $0.09. The +2% advantage was $5.57 on focus versus $0.59 elsewhere. A fixed target can monetize a brief impulse before the two complete candles required for a trail. The median paired difference was zero. At double costs +2% itself lost $0.32. Its absolute 60m-block CI was −$1.52 to $1.42. Relative preference is more plausible than profitability.
3. **UP trail buys a highly concentrated right tail.** Median paired difference zero. The best 28 differences contributed $3,431 against $1,941 total. REDUSDT contributed $1,417.69 and ACUUSDT $533.65. Removing both flips the sum to −$10.59. Tr15 also lagged plain stopped hold at 120m ($0.696 versus $0.720). A few long trends can reward delayed exits. OHLCV cannot establish order-flow causes.

## BTC map

Use 60 closed log returns in percentage points. Direction takes priority at ±0.30% simple 60m return. Inside that band, root sum of squared returns below 0.40% defines quiet, otherwise whip. These are exploratory fixed cutoffs. Quiet covers 322 minutes, up 243, dip 303, whip 463. [Minute timeline](../data/breakaway22/timeline.csv) includes the exact regime switches. Hourly plurality from 22 UTC on Dec 29 through 21 UTC on Dec 30 follows. Q quiet, W whip, U up, D dip.

    22 23 00 01 02 03 04 05 06 07 08 09 10 11 12 13 14 15 16 17 18 19 20 21
     Q  Q  Q  W  U  W  D  U  W  W  Q  W  Q  U  D  Q  U  W  D  D  D  W  Q  Q

Mature alt rows only. SL is cumulative stop incidence on hold. Last column is the in-sample maximum among ten exits, with no selection correction. It is a diagnostic.

|Side/state|n|SL 60 / 120 %|Hold 120|Tr15|+2%|Highest observed mean|
|---|---:|---|---:|---:|---:|---|
|UP quiet|520|30.4 / 45.4|1.01|0.53|0.24|hold 1.01|
|UP up|999|29.6 / 45.8|−0.47|−0.47|−0.67|Tr5 −0.02|
|UP dip|466|34.5 / 44.2|1.49|2.04|1.03|Tr15 2.04|
|UP whip|898|30.4 / 41.5|1.50|1.41|0.17|hold 1.50|
|DOWN quiet|182|41.8 / 56.6|−1.35|−1.56|−1.22|+3% −1.06|
|DOWN up|170|34.7 / 44.7|−1.06|−1.51|−0.34|+2% −0.34|
|DOWN dip|818|25.2 / 35.1|0.33|−0.37|0.43|+1% 0.43|
|DOWN whip|567|22.9 / 34.0|−0.41|−1.04|0.59|+2% 0.59|

**Asymmetry without persistence.** Separate intercept slopes on BTC-positive and negative minutes. Alt UP median pre up/down 0.481/0.225 and post 0.477/0.245. DOWN 0.389/0.480 and 0.401/0.489. Median spreads pre/post +0.231/+0.181 and −0.055/−0.104. Yet same-alert pre/post spread rank correlations were just .019 and .037. Four-hour five-minute medians including BTC were 0.631/0.491 and 0.628/0.581. Even the DOWN ordering changes. In the joint regression on 1, x, |x| and x² median absolute-term and quadratic coefficients were .119/.043 UP and −.039/.123 DOWN. Short windows and collinearity make point curvature unstable.

Spring criterion downside ≤0 and upside ≥1 produced 255 mature UPs, $0.06 versus $0.79 hold, difference −$0.73 [−2.72, 2.10] hourly. No payoff for the attractive shape. For UP with BTC 15m negative or 60m below −0.5%, correlation ≤.10 yielded 435 events versus 636 coupled. Difference +$1.12 [−2.53, 4.48], flips on single deletions. Within those 435, the 55 with **future** BTC 15m below −0.20% averaged −$5.58 vs +$3.38 otherwise. Stop incidence 54.5% vs 37.9%. This is a post-event stress diagnostic only.

At lags −1/0/+1, mean pre correlations were .007/.215/.070 UP and .025/.257/.099 DOWN. Positive means BTC leads. Both peak synchronously over ±10. Decoupled UP peaks at +1 with only .043, conditioned on weak lag zero. No actionable timing lead. At quantiles .25/.50/.75/.90, [60m raw dollar response](../data/breakaway22/quantiles.csv) per favorable BTC percentage point was 2.72/3.04/3.79/4.46 UP versus 4.29/3.62/3.04/2.28 DOWN. MFE slopes in R were .33/.53/.90/1.16 versus .35/.60/.70/.76. These regressions condition on realized BTC, never a predictor.

## Cycle, compression and signal geometry

Use the last closed minute price for all tags. Daily position is (price − N-day low)/(N-day high − low), unclipped. Swing highs exceed the prior day's high and equal or exceed the following day's high, reversed for lows. Only confirmed interior pivots count. Distances are percentages in the breakout direction. 999 in the sample denotes no pivot ahead, separated in the map. Only the 60-day complete subset enters clear-air comparisons. A missing pivot does not prove an empty order book.

* UP 20d bottom (0–.2], middle (.2–.8], upper (.8–1] and discovery >1 averaged −$0.11, $0.45, $4.17 and $1.41 respectively (414/2051/246/167). Discovery stopped 56.3%, and scaling reversed its mean to −$0.19. Above 60d highs only 39 averaged −$4.18, shrunk to $0.73. Below 60d lows only 21 DOWN averaged −$5.72. Sparse tails cannot establish discovery edge.
* More than 3% to the next pivot or none versus ≤3% changed 2R-before-stop probability by +1.5 pp UP [−1.7, 5.5] and −2.0 pp DOWN [−7.2, 2.5]. DOWN hold changed −$1.24 [−2.53, −0.33], q=.089. The 128 with a pivot beyond 10% averaged −$4.20. No general vacuum premium.
* Last-hour range divided by mean true range of 14 closed days ≤.15 yielded UP −$0.24 versus $0.59 in (.15,.30]. Above .60, UP $5.62 and DOWN −$8.63. Directional pre-run divided by signal stop width and absolute candle move divided by that width are in [map](../data/breakaway22/map.csv) as extension and body. Signed Supertrend distance = side × 100 × (close / cached daily ST(10,3) − 1). DOWN below −20%, +5 to +20% and above +20% averaged −$2.61, $0.58, −$1.31. Both extremes deteriorated. Near-line DOWN bins had only 20 and 25 events. No validated U-shaped rule.
* [Dependence](../data/breakaway22/dependence.csv) uses midrank Spearman, partial rank correlation removing ranked fill-risk and BTC 60m return, and plug-in mutual information in nats across five rank bins with ties intact. Fill-risk is a diagnostic control only. UP signed pre-run versus 120m stopped residual moved from −.105 to +.007 after controls (MI .091). DOWN moved from −.155 to −.134 (MI .077). Risk mechanically changes the stop payoff. MI cannot establish direction or portability.
* [Expanding validation](../data/breakaway22/cv.csv) predicts 120m stopped residual. Depth two, 100 minimum leaf, 100 pseudo-observations at parent mean, training-only quintile cuts and median imputation. Five consecutive three-hour test blocks starting 06 UTC, final block truncated by maturity. Training labels closed by each block start. 3,164 test rows. Direction split first every time. Weighted MSE **0.22% worse** than expanding mean. No out-of-sample lift.

## Timing and execution

[Minute hazards](../data/breakaway22/hazard.csv) use those still observed and event-free at minute start. Multiply survival by one minus combined hazard, add previous survival times each cause-specific hazard to its cumulative incidence. Stop-only KM failure at 5/15/30/60/120/240 minutes was 2.3/9.7/18.5/29.4/41.9/52.5%. Highest conditional hazard through 120m was 1.16% at minute 10, with local spikes at 6, 11 and 17. The 6–30m window adds 16.2 points of failures. No clean universal time barrier. At 120m cumulative SL / target / unresolved percentages were 34.6/43.4/22.0 for 1R, 39.3/19.1/41.6 for +2%, 40.4/11.2/48.4 for +3%. Administrative censoring varies with regime. KM assumes independent censoring and cannot restore missing late-session outcomes.

[Edge ratios](../data/breakaway22/edge.csv) use **unstopped** path extrema floored at zero, each divided by actual entry risk, then ratio of means. Common 3,950-row panel below, grouped by highest level. No excursion is booked. Peaks at the right boundary cannot locate subsequent decay.

|Group|5|15|30|60|120|240|
|---|---:|---:|---:|---:|---:|---:|
|UP|1.345|1.328|1.363|1.486|1.492|1.619|
|DOWN|.982|.898|.852|.833|.782|.880|
|focus|1.148|1.229|1.256|1.269|1.330|1.325|
|other|1.245|1.193|1.194|1.268|1.220|1.353|
|4h|1.082|.981|1.021|1.048|1.059|1.252|
|5h|1.312|1.202|1.210|1.255|1.202|1.327|
|1d|1.229|1.294|1.235|1.329|1.281|1.383|
|3d|1.199|1.144|1.257|1.355|1.398|1.499|
|7d|1.192|1.174|1.207|1.456|1.241|1.416|
|20d|1.076|1.374|1.280|1.248|1.314|1.227|

[Exit grid](../data/breakaway22/exits.csv) uses h=0 for variable cutoff. At fixed h require full observation even for early stops. Open counts are unresolved before marking. Time exits 5–240 are also in edge.csv. Next minute open entry, SL wins ties, exact trigger fills. Trails close through previous completed aligned candle extreme, using complete post-entry candles only. BE arms next minute after 1R with 12 bp buffer and Tr15. Stress doubles fees to 11 bp/side as an extra friction proxy. Gap-through, latency, spread, funding, liquidation and correlated capital constraints are unmodeled. Scaled notional = $500 × min(1,1/signal risk in percentage points), targeting $5 gross stop loss before entry slippage. Assumed $100 margin at 5x is not a simulated margin account. Extreme moves may exceed available margin.

|120m mean $|UP|DOWN|UP scaled|DOWN scaled|UP double|DOWN double|
|---|---:|---:|---:|---:|---:|---:|
|Hold|.720|−.228|.270|.209|.169|−.778|
|1R|−.034|−.184|−.233|.138|−.584|−.734|
|1.5R|.137|−.166|−.146|.215|−.413|−.716|
|2R|.281|−.131|−.065|.254|−.270|−.681|
|1%|−.146|.127|−.189|.253|−.697|−.423|
|2%|.024|.230|−.058|.323|−.526|−.319|
|3%|.123|.093|.019|.294|−.427|−.457|
|Tr5|.081|−1.133|−.186|−.783|−.469|−1.683|
|Tr15|.696|−.824|.200|−.298|.146|−1.374|
|BE+Tr15|.471|−.830|.126|−.301|−.079|−1.380|

## Inference and reproducibility

[Inference](../data/breakaway22/inference.csv) covers 33 exploratory contrasts, 3,000 independent cluster resamples per axis retaining row weights, and 19,999 two-sided hourly random sign draws on block contributions with BH across those 33. The file reports trail minus target even where the text reverses the sign. Hour sign symmetry and block independence are questionable. Hourly blocks overlap outcome windows. Separate symbol and time intervals do not jointly solve dependence. The q-values do not cover every bin, threshold choice or prior session search. [Additional bands](../data/breakaway22/bands.csv) give 1,500 cluster draws and deletion ranges including two-hour blocks for descriptive cells and exits. Missing bands indicate insufficient clusters. The map's EB column shrinks stopped hold means toward the relevant side/subsample mean using nonnegative between-bin variance after removing pooled sampling variance. This ignores clustering and is descriptive only. No subgroup selected from the grid merits deployment.

Run from this directory with Python 3.13, NumPy 2.5.5 and pandas 3.1.1. Run `python audit.py` then `python study.py`. The first reads only the audit cache in a read-only transaction. The second uses the locally generated ignored pickle. [Event extract](../data/breakaway22/sample.csv) includes all rows. Times are UTC in 2026. Post columns, hit times, SL and outcomes are labels. SL and hit times equal obs_mins + 1 when not reached. Codes R/R15/R2 denote risk multiples, P1/P2/P3 percentages, T5/T15 trails. Suffixes 0/60/120/240 specify cap. No live process, order path or production parameter is involved.

## Two frozen paper hypotheses

Use a fresh uninterrupted **720 UTC hours**, at least **100 occupied hours per BTC state** across all four states, **300 distinct non-BTC symbols**, and **2,000 mature DOWN alerts**. Require 200 focus and 200 other DOWN across at least 75 symbols each, and 250 DOWN per regime. If coverage fails, mark inconclusive. No interim optimization. Preserve open rows and wait for 120m maturity. Use whole-day cluster resampling and separate symbol resampling, two-sided 97.5% intervals for these two tests. Require the predicted sign under every single-day and single-symbol deletion. These are proposed evidence floors, not power guarantees.

1. DOWN focus has lower capped-risk 120m stopped expectancy than other DOWN. Require a gap of at least $0.50 per alert and both upper bounds below zero. Compare the 2–3% risk overlap separately. With no overlap or opposite sign there, retain a risk warning interpretation only.
2. DOWN +2% beats Tr15 by at least $0.50 per alert on paired $500 entries capped at 120m. Require both lower bounds above zero and positive absolute +2% expectancy after doubled costs and BTC subtraction, including after removing the two largest contributing symbols. Failure rejects the proposed exit convention.

Keep all routing and execution settings unchanged pending separate review.
