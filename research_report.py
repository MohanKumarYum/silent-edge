"""Evaluate cached single-change candidates without using held-out outcomes."""
from collections import Counter, defaultdict
from dataclasses import replace
from datetime import datetime, timezone
import csv
import json
import random
import backtest as bt
from data import DAY, HOUR
from models import Signal
from research import A_CHECKS, B_CHECKS, CFG, FLOORS, POST
from research_controls import benchmark


def write(path, rows):
    with path.open("w", newline="") as f:
        if rows:
            w = csv.DictWriter(f, fieldnames=rows[0])
            w.writeheader()
            w.writerows(rows)


def swing_stop(bars, j, stop, long):
    """Ratchet to a confirmed two-sided hourly pivot, never using bar j."""
    if j < 5:
        return stop
    five = bars[j-5:j]
    if long:
        pivot = five[2].low
        return max(stop, pivot) if pivot == min(b.low for b in five) else stop
    pivot = five[2].high
    return min(stop, pivot) if pivot == max(b.high for b in five) else stop


EXITS = {
    "hold_original_stop": dict(move_to_entry=False),
    "swing_trail": dict(move_to_entry=False, trail=swing_stop),
    "partial_25": dict(partial=.25),
    "partial_75": dict(partial=.75),
    "time_24h": dict(max_bars=24),
    "time_48h": dict(max_bars=48),
    "cost_double_fee": dict(fee=2*bt.FEE),
    "cost_double_slip": dict(slip=2*bt.SLIP),
    "cost_double_both": dict(slip=2*bt.SLIP, fee=2*bt.FEE),
}
COOLDOWNS = {"no_repeat_block": replace(CFG, cooldown_hours=0),
             "no_post_loss": replace(CFG, post_loss_hours=0)}


def scenarios(path):
    signals = defaultdict(dict)
    with path.open() as f:
        for line in f:
            name, i, raw = json.loads(line)
            if "remove" in raw:
                signals[name][tuple(raw["remove"])] = None
                continue
            sig = Signal(**raw)
            signals[name][sig.symbol, sig.ts] = (sig.symbol, i, sig)
    if not signals.get("base"):
        raise ValueError("No baseline signals in the research window")
    base = signals.pop("base")
    yield "base", list(base.values()), CFG, {}
    gates = {"no_regime", "no_rw", "rw_1pct", "B_prior_map", "B_min_6", *FLOORS, *POST}
    for setup, checks in [("A", A_CHECKS), ("B", B_CHECKS)]:
        gates.update(setup+"_without_"+check for check in checks)
    if signals.keys()-gates:
        raise ValueError("Unknown scenario")
    for name in sorted(gates):
        merged = base | signals[name]
        yield name, [merged[k] for k in sorted(merged) if merged[k] is not None], CFG, {}
    for name, cfg in COOLDOWNS.items():
        yield name, list(base.values()), cfg, {}
    for name, options in EXITS.items():
        yield name, list(base.values()), CFG, options


def key(tr):
    s = tr["signal"]
    return s.ts, s.symbol, s.setup


def summarise(name, trades, reference, start, end):
    prior = {key(t):t["r"] for t in reference}
    current = {key(t):t["r"] for t in trades}
    diffs = {k:current.get(k,0)-prior.get(k,0) for k in prior.keys() | current.keys()}
    days, coins = Counter(), Counter()
    blocks = [0.]*4
    changed = 0
    for (t,sym,_), delta in sorted(diffs.items()):
        if abs(delta)<1e-10:
            continue
        changed += 1
        days[t//DAY] += delta
        coins[sym] += delta
        blocks[min(3, (t-start)*4//(end-start))] += delta
    total, baseline = sum(current.values()), sum(prior.values())
    mean = total/len(current) if current else 0
    dd = bt.risk_stats(trades)["max_drawdown_r"]
    best = max(days.values(), default=0.)
    change = total-baseline
    passed = (name != "base" and not name.startswith("cost_")
              and changed>=30 and len(days)>=20 and change>0 and change-best>0
              and mean>baseline/len(prior) and dd<=bt.risk_stats(reference)["max_drawdown_r"]
              and sum(x>1e-9 for x in blocks)>=3)
    return dict(scenario=name, n=len(current), added=len(current.keys()-prior.keys()),
                removed=len(prior.keys()-current.keys()), changed=changed, days=len(days),
                net=total, mean=mean, drawdown=dd, delta=change, ex_best_day=change-best,
                ex_best_coin=change-max(coins.values(),default=0),
                **{f"delta_q{i+1}":r for i,r in enumerate(blocks)}, passed=passed)


def excursions(trades, data):
    """OHLC ranges including the exit bar bound excursions from above."""
    rows=[]
    for tr in trades:
        s = tr["signal"]
        bars = data[1][s.symbol]
        i = bt.bisect_right(bars, tr["entry_ts"], key=lambda c:c.ts)-1
        j = bt.bisect_right(bars, tr["exit_ts"]-HOUR, key=lambda c:c.ts)
        entry = bars[i].open*(1-bt.SLIP)
        risk = s.stop-entry
        held = bars[i:j]
        def moves(cs):
            return (max([0]+[(entry-c.low)/risk for c in cs]),
                    max([0]+[(c.high-entry)/risk for c in cs]))
        mfe, mae = moves(held)
        pre_mfe, pre_mae = moves(held[:-1])
        rows.append(dict(symbol=s.symbol, ts=s.ts, setup=s.setup, net=tr["r"],
                         exit=tr["exit_reason"], tp1=tr["tp1_hit"], bars=len(held),
                         mfe_including_exit=mfe, mae_including_exit=mae,
                         mfe_complete_bars=pre_mfe, mae_complete_bars=pre_mae))
    return rows


def robustness(trades, start, end):
    """Resample UTC weeks including weeks without trades, preserving clusters."""
    blocks = [[] for _ in range((end-start+7*DAY-1)//(7*DAY))]
    by_day, by_coin = Counter(), Counter()
    for t in trades:
        ts, sym, _ = key(t)
        blocks[(ts-start)//(7*DAY)].append(t["r"])
        by_day[ts//DAY]+=t["r"]
        by_coin[sym]+=t["r"]
    rng = random.Random(17)
    means = []
    for _ in range(5000):
        sample = [r for block in rng.choices(blocks, k=len(blocks)) for r in block]
        if sample:
            means.append(sum(sample)/len(sample))
    means.sort()
    total = sum(by_day.values())
    return dict(weekly_p025=means[int(.025*len(means))], weekly_p975=means[int(.975*len(means))],
                share_nonpositive=sum(m<=0 for m in means)/len(means),
                without_best_day=total-max(by_day.values()), without_best_coin=total-max(by_coin.values()),
                without_best_week=total-max(map(sum,blocks)))


def analyse(data, start, end, path):
    root = path.parent
    stats, individual = [], []
    for name, gated, cfg, options in scenarios(path):
        replay = bt.apply_cooldown_and_simulate(gated,data[1],data[3],cfg,simulation=options)
        trades = [t for t in replay if t["exit_ts"]<=end]
        if name=="base":
            if not trades:
                raise ValueError("No baseline exits within the research window")
            reference=trades
            print("Baseline", len(replay), "trades,",len(reference),"closed by split",flush=True)
        stats.append(summarise(name,trades,reference,start,end))
        for t in trades:
            ts,sym,setup=key(t)
            individual.append(dict(scenario=name,ts=ts,symbol=sym,setup=setup,
                                   tp1=t["tp1_hit"],exit=t["exit_reason"],net=t["r"]))
    write(root/"scenarios.csv",stats)
    write(root/"trades.csv",individual)
    write(root/"excursions.csv",excursions(reference,data))
    write(root/"robustness.csv",[robustness(reference,start,end)])
    windows=[]
    for quarter in range(4):
        a=start+quarter*(end-start)//4
        b=start+(quarter+1)*(end-start)//4
        sub=[t for t in reference if a<=key(t)[0]<b]
        windows.append(dict(quarter=quarter+1, start_utc=datetime.fromtimestamp(a/1000, timezone.utc),
                            n=len(sub),net=sum(t["r"] for t in sub)))
    write(root/"blocks.csv",windows)
    rolling = []
    for begin in range(start, end-60*DAY+1, 30*DAY):
        stop = begin+60*DAY
        sample = [t for t in reference if key(t)[0]>=begin and t["exit_ts"]<=stop]
        rolling.append(dict(start_utc=datetime.fromtimestamp(begin/1000, timezone.utc),
                            n=len(sample), net=sum(t["r"] for t in sample),
                            dd=bt.risk_stats(sample)["max_drawdown_r"]))
    write(root/"rolling.csv",rolling)
    peers,details=benchmark(reference,data,end)
    write(root/"benchmark.csv",peers)
    write(root/"matched.csv",details)
    print(f"Reports in {root}. Candidates passing screen:", [r["scenario"] for r in stats if r["passed"]])
    return stats
