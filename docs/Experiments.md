# Experiment index and decisions

Research checkpoint through 30 December 2026. Start with the
[handoff](../HANDOFF.md). Detailed protocols and historical changes
are in [AUDIT](../AUDIT.md). All numbers below are historical simulations
or descriptive counts. One R denotes the model's initial risk. Percent
returns, possible intrabar moves and R are different quantities.

| Question | Finding and decision | Evidence |
|---|---|---|
| Did the design match the code? | The original spec predates implementation. Preserve the later owner decisions. | [Comparison and bug history](../AUDIT.md#original-design-spec-vs-the-code) |
| Where do candidates drop out? | 368,303 short coin-hours reached setup tests. 276 passed, 195 survived gates, 177 survived cooldown. Instrumentation did not change signals. | [Funnel](results/2026-12-30/funnel.csv), [near misses](results/2026-12-30/near_summary.csv) |
| Why disable core longs? | 186 P1 longs lost 40.77R. 69 stopped in four hours. Removing chop still lost 15.78R. Extra hourly confirmation left 19 trades losing 4.51R. | [Long losses](../AUDIT.md#long-losses) |
| Loosen short pullback or late impulse? | Pullback 3.0 vs 2.5 gained 7.06R in P1 but lost 3.90R incrementally in P2. Impulse 3.6 vs 3.0 failed excluding one day in P1. Retain defaults. | [Experiments](../AUDIT.md#short-setup-a-pullback-depth-experiment-28-dec-2026) |
| Lower turnover, relax gates or alter exits? | 10M floor passed P1 then failed P2. Other changes failed or remain unconfirmed. | [Short research](Short_Research.md), [scenarios](results/2026-12-30/research/scenarios.csv), [confirmation](results/2026-12-30/research/confirmation.csv) |
| Custom rules per coin? | Three conditional adaptations failed. Across 13 characteristics, high wick share averaged +0.345R versus −0.111R. Exploratory only. Track forward without suppressing alerts. | [Behaviour](Behaviour_Study.md), [explorer](results/2026-12-30/research/behaviour/explorer.html) |
| Does an hourly breakout continue? | Price often trades higher but rarely retains all of the move. See the full comparison below. | [Interactive comparison](results/2026-12-30/breakout_study/report.html) |
| Is more confirmation useful? | Immediate daily failed-break short +0.585%, after 4h +0.193%, after 1h further −0.579%. All four long comparisons negative. Structural stop limit excluded 1,066 of 1,567. | [Breakouts](Breakout_Study.md), [paired analysis](results/2026-12-30/breakout_study/paired.csv) |
| Can we delay after an alert? | Fixed quantity fell from +0.120R immediate to +0.013R after 4h. Resizing inflated the 2h result via STRK. Separate 5m archive too small to infer a safe delay. | [Timing](Entry_Timing.md) |
| Can we anticipate signals? | Waiving volume added 531 fills but only 29 led to a same-symbol alert within 4h. Five trades on one date supplied 81% of 15m-early net R. Shadow only. | [Pre-alert](Pre_Alert.md) |
| Does the market backdrop matter? | Five or more liquid daily failures averaged +0.220R over 427 observations, +0.141R by date. Six variants all had 99% lower bounds below zero. | [Daily context](Reversal_Context.md), [six tests](results/2026-12-30/context/summary.csv) |
| Can we discover explosive price breaks? | Standalone Breakaway found the MAGMA examples. Detection and delivery logic tested. No independent trading performance estimate. | [Cards and settings](Breakaway.md), [replay](results/2026-12-30/breakaway/MAGMAUSDT-breaks.csv) |
| How did live Breakaway alerts perform on 30 Dec? | Across 432 live alerts (3.5h, $100 at 5x), unfiltered alerts lost $602.78 MTM, led by wide-stop `focus` chases (-$412.18) and `5h`-only breaks (-$571.53). Tight UP multi-day (`SL <= 2.5%`, n=26) made +$108.05 MTM / +$223.19 on 5m trail; UP continuations (`SL <= 3%`, n=96) made +$52.24 MTM / +$69.68 on 5m trail. Causal 5m retest-and-hold (n=146) underperformed immediate entry. Exploratory only; re-audit on the 22h overnight ledger before changing routing. | [Session audit](../AUDIT.md#breakaway-live-ledger-session-audit--30-december-2026), [Breakaway](Breakaway.md#live-ledger-audit--30-december-2026) |

## Full-cache breakout comparison

For three consecutive complete candles A, B, C, require B.close > A.high.
Higher high compares C.high to B.high. Peak gain compares C.high to B.close.
Closing return compares C.close to B.close. Aggregate from consecutive
hourly bars in UTC. Count all events without scanner gates. These overlapping
events use both periods and varying listing histories. Of 499 symbols,
498 had data. CARVUSDT had no usable hourly history.

| Interval | Events | Higher high | Mean extension when higher | Mean peak gain | Higher close | Mean close return | Higher close in other bars |
|---|---:|---:|---:|---:|---:|---:|---:|
| 1h | 1,577,952 | 64.13% | 0.98% | 0.96% | 45.07% | −0.017% | 48.64% |
| 4h | 375,296 | 65.06% | 2.07% | 2.09% | 45.08% | −0.034% | 48.28% |
| Daily | 57,073 | 62.19% | 5.81% | 5.72% | 43.76% | −0.161% | 46.99% |

In P1 alone, the daily next candle reached +1% in 76.80% of cases.
Using hourly order of touches, +1% came first in 37.27%, −1% first
in 49.62%, both inside one hour in 12.14% and neither in 0.97%.
The latter two outcomes are unresolved or unhit. Never present peak
movement as executable profit. [Targets](results/2026-12-30/breakout_study/touches.csv)
and [subgroups](results/2026-12-30/breakout_study/period1.csv).

## MAGMA case study and discovery policy

The 26 December UTC day turned over roughly $439K, then 27 December
turned over $136.8M. At the 27 December 14:00 Sydney breakout close,
rolling 24h turnover was still only $1.66M. At 16:45 it first cleared
$15M on a 15m boundary. By 18:00 it cleared $20M. Turnover between full
hours was bounded using volume times candle lows/highs for partial hours.
Relative volume already surged at the first breakout. This case primarily
shows the effect of a hard turnover floor. See the [timeline](results/2026-12-30/breakaway/magma.csv).

| Sydney close | Price | Buffered stop | Gap | Meaning |
|---|---:|---:|---:|---|
| 27 Dec 13:35 | 0.1972 | 0.2000 | 1.42% | Downward heads-up that reversed |
| 27 Dec 13:55 | 0.2174 | 0.1992 | 8.37% | Initial upward heads-up |
| 27 Dec 14:00 | 0.2463 | 0.1979 | 19.65% | 15m crossing multiple levels |
| 29 Dec 21:30 | 1.2012 | 1.1106 | 7.54% | Continuation over 1.1826 |

The 29 December chart labels the bar by its 21:15 open. The stored close
was 1.2012. The subsequent low 1.1868 was below that close but above the
broken 1.1826 level. The eventual $5 high is hindsight. The first local
prototype used a 2× volume condition, $15M floor and strong close. Its
[matches](results/2026-12-30/breakaway/matches.csv) are a historical
comparison only. The current standalone detector uses price crossings.
