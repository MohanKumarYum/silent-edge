"""Offline, first-period diagnostics for short opportunities. No live imports."""
from collections import Counter, defaultdict
from dataclasses import replace
from pathlib import Path
import csv
import json
import random

import backtest as bt
from data import Cache, DAY, HOUR
from engine import detect_setup_a
from profile_stats import contrasts
from profiles import FEATURES, cutoff, daily_profiles, group, thresholds
from research import CFG, OUT
from research_report import scenarios, write, summarise, key

ROOT = OUT / "behaviour"
PLAN = {"volatile_pullback": ("vol30", "high"),
        "trend_stop": ("efficiency", "high"),
        "independent_rw": ("btc_corr_abs", "low")}


def load_period():
    cache = Cache(offline=True)
    first = cache.index["BTCUSDT_60"]["from"]+(bt.WARMUP_DAYS+1)*DAY
    end = first+(cache.index["BTCUSDT_60"]["to"]+HOUR-first)//2
    data = bt.prepare(offline=True,start_ms=first)
    for sym in data[0]:
        for i,span in ((1,HOUR),(2,4*HOUR),(3,0),(4,0)):
            rows = data[i][sym]
            if i==4:
                rows = cache.series(sym,"oi",first-32*DAY)
            data[i][sym] = [r for r in rows if (r.ts+span if span else r[0])<=end]
    return data,first,end


def save_profiles(rows,limits):
    ROOT.mkdir(parents=True,exist_ok=True)
    with (ROOT/"daily.csv").open("w",newline="") as f:
        writer = csv.DictWriter(f,fieldnames=["day","symbol","prior_turnover","btc_corr","break_count",*FEATURES])
        writer.writeheader()
        for d in sorted(rows):
            for sym,p in rows[d].items():
                writer.writerow(dict(day=d,symbol=sym,**p))
    with (ROOT/"thresholds.csv").open("w",newline="") as f:
        w=csv.DictWriter(f,fieldnames=["day",*FEATURES])
        w.writeheader()
        for d in sorted(limits):
            w.writerow(dict(day=d,**limits[d]))


def bucket(profiles, limits, symbol, t, feature):
    d = cutoff(t)
    return group(profiles.get(d,{}).get(symbol,{}),limits.get(d,{}),feature)


def classify(trades, profiles, limits):
    rows = []
    for tr in trades:
        t,sym,setup = key(tr)
        fields = {k:bucket(profiles,limits,sym,t,k) for k in FEATURES}
        rows.append(dict(ts=t,symbol=sym,setup=setup,asof=cutoff(t),net=tr["r"],
                         exit=tr["exit_reason"],tp1=tr["tp1_hit"],**fields))
    return rows


def describe(rows, start, end):
    result = []
    for feature in FEATURES:
        for side in ("low","high","unknown"):
            sub = [r for r in rows if r[feature]==side]
            coins, days = Counter(), Counter()
            for r in sub:
                coins[r["symbol"]] += r["net"]
                days[r["ts"]//DAY] += r["net"]
            n = len(sub)
            total = sum(days.values())
            early = sum(r["net"] for r in sub if r["ts"]<(start+end)//2)
            result.append(dict(feature=feature,group=side,n=n,days=len(days),coins=len(coins),
                               net=total,mean=total/n if n else "",tp1=sum(r["tp1"] for r in sub),
                               wins=sum(r["net"]>0 for r in sub),first_half=early,
                               second_half=total-early,ex_best_coin=total-max(coins.values(),default=0),
                               ex_best_day=total-max(days.values(),default=0)))
    return result


def weekly_interval(deltas, start, end):
    """Same calendar blocks for baseline and alternate, including zero weeks."""
    blocks = [0.]*((end-start+7*DAY-1)//(7*DAY))
    for (t,_,_),change in deltas.items():
        blocks[(t-start)//(7*DAY)] += change
    rng = random.Random(281226)
    totals = sorted(sum(rng.choices(blocks,k=len(blocks))) for _ in range(10000))
    return totals[49],totals[9949]


def completed(trades, end):
    # The research slice ends at the cutoff. A truncated time exit is unresolved.
    return [t for t in trades if t["exit_ts"]<=end and
            (t["exit_reason"]!="time" or t["exit_ts"]-t["entry_ts"]>=72*HOUR)]


def replay(gated, data, end, policy=None):
    trades = bt.apply_cooldown_and_simulate(gated,data[1],data[3],CFG,simulation=policy)
    return completed(trades,end)


def inputs(data):
    """Reuse the P1 gate replay, before cooldown, not the old trade outcomes."""
    by_name = {}
    needed = {"base","A_without_pullback","no_rw"}
    for name,gated,_,_ in scenarios(OUT/"p1_candidates.jsonl"):
        if name not in needed:
            continue
        by_name[name] = {(sym,sig.ts):(sym,i,sig) for sym,i,sig in gated}
        for sym,i,sig in gated:
            c = data[1][sym][i]
            if c.ts+HOUR!=sig.ts or c.close!=sig.entry_ref:
                raise ValueError("Cached candidate and bar disagree. Rebuild split --research.")
    base = by_name["base"]
    additions = {}
    for name,scenario in (("volatile_pullback","A_without_pullback"),("independent_rw","no_rw")):
        extra = {}
        for k,item in by_name[scenario].items():
            sym,i,sig = item
            if k in base and base[k][2].setup==sig.setup:
                continue
            if name=="volatile_pullback":
                four = data[2][sym]
                j = bt._slice_4h(four,sig.ts)
                candidate = detect_setup_a(sym,data[1][sym][i-98:i+1],four[max(0,j-198):j+1],
                                           replace(CFG,pullback_max_drawdown_atr=3.),"short")
                if candidate is None:
                    continue
                if (candidate.stop,candidate.tp1,candidate.tp2)!=(sig.stop,sig.tp1,sig.tp2):
                    raise ValueError("Pullback replay differs from the stored signal")
            extra[k] = item
        additions[name] = extra
    return base,additions


def compare(name, side, trades, base, profiles, limits, start, end):
    before = {key(t):t["r"] for t in base}
    after = {key(t):t["r"] for t in trades}
    diff = {k:after.get(k,0.)-before.get(k,0.) for k in sorted(before.keys()|after.keys())}
    row = summarise(name,trades,base,start,end)
    lo,hi = weekly_interval(diff,start,end)
    early = sum(v for k,v in diff.items() if k[0]<(start+end)//2)
    late = row["delta"]-early
    passed = (row["passed"] and min(lo,early,late,row["ex_best_coin"])>0)
    row.update(group=side,first_half=early,second_half=late,lower99=lo,upper99=hi,
               evidence=passed,primary=side==PLAN[name][1])
    changes = []
    for (t,sym,setup),delta in diff.items():
        if abs(delta)<1e-10:
            continue
        k = t,sym,setup
        changes.append(dict(scenario=name,group=side,ts=t,symbol=sym,setup=setup,
                            feature_group=bucket(profiles,limits,sym,t,PLAN[name][0]),
                            before=before.get(k,""),after=after.get(k,""),delta=delta))
    return row,changes


def missed(profiles,limits,start,end):
    """Count overlapping 3 ATR starts, separately from executable replays."""
    counts = defaultdict(Counter)
    with (OUT.parent/"period1.csv").open() as f:
        for r in csv.DictReader(f):
            if r["direction"]!="short" or r["stage"]=="trade" or r["observed"]!="72":
                continue
            t = int(r["ts"])
            if not start<=t<=end:
                raise ValueError("Trace dates disagree with cache. Rebuild split --trace.")
            d = cutoff(t)
            p = profiles.get(d,{}).get(r["symbol"],{})
            for k in FEATURES:
                side = group(p,limits.get(d,{}),k)
                c = counts[k,side,r["stage"]]
                c["starts"] += 1
                if r["hit3_hours"]:
                    c["moves"] += 1
                    if int(r["hit3_hours"])<=24:
                        c["first_day"] += 1
    return [dict(feature=k,group=side,stage=stage,starts=v["starts"],moves=v["moves"],
                 first_day=v["first_day"],share=v["moves"]/v["starts"])
            for (k,side,stage),v in sorted(counts.items())]


def analyse(data,start,end,rows,limits):
    base,extras = inputs(data)
    reference = replay(list(base.values()),data,end)
    with (OUT/"trades.csv").open() as f:
        expected = {(int(t["ts"]),t["symbol"],t["setup"]):float(t["net"])
                    for t in csv.DictReader(f) if t["scenario"]=="base"}
    if expected!={key(t):t["r"] for t in reference}:
        raise ValueError("Period 1 exits differ. Check cache and split --research.")
    print("Baseline exits verified:",len(reference),flush=True)
    classified = classify(reference,rows,limits)
    write(ROOT/"entries.csv",classified)
    write(ROOT/"groups.csv",describe(classified,start,end))
    write(ROOT/"comparisons.csv",contrasts(classified,start,end,OUT/"matched.csv"))
    summaries, ledger = [],[]
    for name,(feature,target) in PLAN.items():
        for side in (target,"low" if target=="high" else "high"):
            def selected(sym,t):
                return bucket(rows,limits,sym,t,feature)==side
            candidates = base.copy()
            policy = None
            if name=="trend_stop":
                def policy(sig):
                    return {"move_to_entry":not selected(sig.symbol,sig.ts)}
            else:
                for k,v in extras[name].items():
                    if selected(*k):
                        candidates[k] = v
            candidates = sorted(candidates.values(),key=lambda item:(item[0],item[1]))
            trades = replay(candidates,data,end,policy)
            summary, changes = compare(name,side,trades,reference,rows,limits,start,end)
            summaries.append(summary)
            ledger.extend(changes)
            print(name,side,"delta",round(summary["delta"],3),"evidence",summary["evidence"],flush=True)
    write(ROOT/"tests.csv",summaries)
    write(ROOT/"changes.csv",ledger)
    write(ROOT/"missed.csv",missed(rows,limits,start,end))


def main():
    for f in (OUT/"p1_candidates.jsonl", OUT/"trades.csv", OUT/"matched.csv", OUT.parent/"period1.csv"):
        if not f.is_file():
            raise SystemExit("Requires completed split --research and split --trace runs on the same cache.")
    data,start,end = load_period()
    rows = daily_profiles(data,start,end)
    limits = thresholds(rows)
    save_profiles(rows,limits)
    print("Daily profiles saved",flush=True)
    analyse(data,start,end,rows,limits)


if __name__=="__main__":
    main()
