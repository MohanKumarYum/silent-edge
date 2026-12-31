# Breakaway early warning and entry replay

**Use the score for research triage only.** It identified movement earlier. No tested execution rule reliably monetized it. No scanner, routing or threshold was changed.

## MAGMAUSDT, 30 Dec 2026 UTC (31 Dec Sydney)

The watch at 15:46 UTC (02:46 AEDT) saw 4.6614 against a frozen 4.6756 five-hour high, a distance of 0.305%. Its pressure score was .411 versus a .1455 training cutoff. These scores are rankings, not calibrated probabilities. Volatility alone also selected this case. The prior five-minute low had risen by 0.44% of price, five-minute BTC-adjusted log return was +1.01%, and the latest five-minute range had contracted about 23% against its predecessor. Three-minute average turnover was only 1.016 times the preceding 30-minute average. A large required volume spike would have missed this watch.

The 15:46 candle closed at 4.6780 at 15:47. **The following minute traded down to 4.6717**, below 4.6756. A resting buy at the old high could have filled in that minute. The next minute's low was 4.6800. A full minute of order delay missed the retest. The official 15:50 alert was later still. One-minute data cannot confirm an executable queue position.

All replays below share stop 4.565439, the watch low minus 10 bp of watch price, and a 16:46 UTC time exit (60m after watch). P&L differences from the earlier hand replay reflect this common stop, sizing and deadline. Budget is $5 estimated gross stop risk capped at $500 notional. These prices assume next-open execution with no latency unless specified.

|Mode|UTC|Entry|Notional|Net USD|
|---|---|---:|---:|---:|
|Watch|15:46|4.6614|242.88|94.39|
|First 1m close|15:47|4.6780|207.80|79.73|
|First plus 1m latency|15:48|4.6885|207.80|79.08|
|5m close|15:50|4.7317|142.30|52.36|
|15m close|16:00|6.1777|19.16|0.91|
|Retest with a minute to place|—|Missed|0|0|
|25/35/40 staged|Multiple|Multiple|109.42|38.62|

The immediate retest sensitivity scored +$81.57 under an optimistic assumption that a resting order was active within the 15:47 minute. A perfect fill in an outlier tells little about typical execution.

## Chronological evaluation

The [protocol](protocol.md) was recorded before reading the model comparisons. Data came from shared batch 2, covering 12 Oct to 30 Dec 2026, inclusive of the last partial day. Of 59,134,216 eligible symbol-minutes, 295 lacked required history. Of 676,398 watches, 337 were censored and 20 lacked complete future paths. The remaining 676,041 include development, boundary and illustration rows. The initial fit used 346,925 watches, chronological check 151,499, final refit 498,637 and test 168,034 from 515 symbols over 20 UTC days. BTC was the factor. MAGMA was entirely excluded from training, checking and testing. Earlier separate research used some of these dates. Universe coverage is limited by exchange metadata. This is retrospective evidence.

The pressure model combines proximity, directional returns and BTC residuals, rising lows or falling highs, range change, turnover, price impact proxy, realized volatility, touch count and stop distance. These are bar proxies. No signed trade flow, order book or direct absorption measurement. A squared-error boosting model uses fixed training quantile splits and minimum leaf of 500. The target was a favorable 2% excursion from watch close within 30 minutes before stop, with same-minute ties lost. It is neither an entry nor an exit.

|Test population|Watches|2% events|1m entry rate|1m net per watch|
|---|---:|---:|---:|---:|
|All|168,034|2.71%|25.57%|−$0.190|
|15m volatility|7,334|23.77%|52.88%|−$0.204|
|Pressure|6,949|25.97%|56.15%|−$0.222|

Pressure flagged 4.14% of watches and captured 1,805 of 4,547 events (39.7%). Lift over volatility was 2.21 percentage points, with 95% UTC-day interval 1.49–2.97 and symbol interval 1.55–2.86. The earlier check period gave 26.24% versus 24.82%. Most enrichment came from volatility. The fixed training cutoffs gave slightly different realized counts. On the test period 85 of the 1,805 events had no first entry and 302 hit 2% before that entry. Only 905 had a profitable first entry at the common deadline. Selection on excursions materially overstates tradable opportunities.

## What waiting costs

|Pressure arm|Fills|Stopped|Median delay, minutes|Net/watch|Net/fill|Double cost/watch|
|---|---:|---:|---:|---:|---:|---:|
|At watch|6949|3329|0|−.576|−.576|−.930|
|First close|3902|1444|2|−.222|−.395|−.365|
|One minute later|3887|1429|3|−.189|−.337|−.331|
|5m|3011|1001|5|−.130|−.300|−.231|
|15m|1861|560|9|−.011|−.043|−.069|
|Retest|3177|1325|5|−.277|−.606|−.411|
|Staged|3902|1444|2|−.105|−.188|−.200|

Of 3,902 first entries, the retest did not fill on 725. These included 459 winners and 266 losers. First entry averaged +$2.95 in this missed subset and −$1.16 when a retest did fill. This split is known only afterward and includes pre-order invalidations. It cannot be used for entry. Net improvement of first versus pullback over all watches was only $0.055 [−0.007, +0.117] by UTC day. The 5m alternative skipped 204 winners and 687 losers. First minus 5m was −$0.092 [−0.161, −0.021]. The staged advantage versus 5m was $0.024 [−0.001, +0.050]. The lower loss partly reflects smaller average notional. First-close net after subtracting estimated BTC exposure was −$0.190 per watch. Directly fitting net P&L still lost $0.098 per selected watch.

[Inference](../data/pressure/inference.csv) uses separate 4,000-draw UTC-day and symbol bootstraps, leave-one-cluster-out ranges and 19,999 day-level sign draws with BH over six contrasts. Consecutive days need not be independent. All unfilled orders score zero. Costs are 5.5 bp per side at actual entry and exit values. Positions can overlap. Exact stop fills, instantaneous next opens, no funding or impact and no margin constraints make this optimistic. No live portfolio results are implied.

[Exploratory sensitivities](../data/pressure/trigger.csv) were tested after seeing the primary comparison. Even assuming immediate retests, 3,261 fills averaged −$0.47 per fill. Requiring one, two or three complete post-break minutes entirely beyond the level yielded −$0.55, −$0.60 and −$0.48 per fill. A crossing order placed one minute after watch if still inside averaged −$0.22 per fill. No follow-up was independently validated.

[Paper routing](../data/pressure/routing.csv) takes only the first qualifying minute per UTC quarter-hour, breaking simultaneous ties by score then symbol. Pressure gave 30.17% events in 1,790 watches versus volatility's 27.87% in 1,794. This still averages 89.5 watches per day. [Watchlist](../data/pressure/paper_watchlist.csv) is a retrospective label-free export, not a notification service. [Lead profiles](../data/pressure/lead_profile.csv) are relative to watch time, not eventual peak or trigger. Matching uses watch volatility decile and side for diagnostics, never as historical inputs at earlier minutes.

## Reproduce

In this directory use Python 3.13 with pandas and numpy. Run build.py, verify.py, assess.py, route.py and trigger.py in order. Build reads only the local SQLite cache, one symbol at a time. The ignored panel pickle is a temporary analysis cache. verify.py independently reconstructs 3,006 paths including MAGMA. The two model JSON files store split trees and thresholds. route.py verifies their predictions against the MAGMA export. [All arms](../data/pressure/performance.csv), [daily paths](../data/pressure/daily.csv), [MAGMA watches](../data/pressure/magma_watches.csv) and compressed test events (local export) retain the supporting results.
