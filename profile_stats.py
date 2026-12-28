"""Exploratory high-minus-low contrasts using the original Period 1 trades."""
import csv
import random
from collections import defaultdict
from statistics import mean
from data import DAY
from profiles import FEATURES


def gap(rows, feature, metric="net"):
    high = [r[metric] for r in rows if r[feature]=="high"]
    low = [r[metric] for r in rows if r[feature]=="low"]
    return mean(high)-mean(low) if high and low else None


def within(rows, feature, field):
    groups = defaultdict(list)
    for row in rows:
        groups[row[field]].append(row)
    pairs = [v for group in groups.values() if (v:=gap(group,feature)) is not None]
    return {field+"_pairs":len(pairs), field+"_positive":sum(x>0 for x in pairs),
            field+"_mean":mean(pairs) if pairs else None}


def resample_gap(weeks, feature, draws):
    stats = []
    for rows in weeks:
        high = [r["net"] for r in rows if r[feature]=="high"]
        low = [r["net"] for r in rows if r[feature]=="low"]
        stats.append((sum(high),len(high),sum(low),len(low)))
    samples = []
    for indices in draws:
        total_h,n_h,total_l,n_l = map(sum,zip(*(stats[i] for i in indices)))
        if n_h and n_l:
            samples.append(total_h/n_h-total_l/n_l)
    samples.sort()
    if not samples:
        return None,None
    # Two tails with a Bonferroni adjustment for the full feature list.
    tail = .025/len(FEATURES)
    return samples[int(tail*len(samples))], samples[int((1-tail)*len(samples))]


def contrasts(entries, start, end, matched_path):
    """Inputs are realised trades. Nothing here feeds back into the scanner."""
    rows = {(r["ts"],r["symbol"]):dict(r) for r in entries}
    if len(rows)!=len(entries):
        raise ValueError("Unexpected duplicate entry for a symbol-hour")
    with matched_path.open() as f:
        for r in csv.DictReader(f):
            entry = rows.get((int(r["ts"]),r["symbol"]))
            if entry is None or entry["net"]!=float(r["actual"]):
                raise ValueError("Regenerate matched controls from the same split")
            entry[r["control"]] = entry["net"]-float(r["peer_mean"])
    span = 7*DAY
    weeks = [[] for _ in range((end-start+span-1)//span)]
    for r in rows.values():
        weeks[(r["ts"]-start)//span].append(r)
    rng = random.Random(712)
    draws = [rng.choices(range(len(weeks)),k=len(weeks)) for _ in range(20000)]
    comparisons = []
    for k in FEATURES:
        lo,hi = resample_gap(weeks,k,draws)
        omitted = [gap([r for i,w in enumerate(weeks) if i!=j for r in w],k)
                   for j in range(len(weeks))]
        valid = [x for x in omitted if x is not None]
        result = dict(feature=k,mean_gap=gap(entries,k),lower=lo,upper=hi,
                      omit_week_min=min(valid,default=None),omit_week_max=max(valid,default=None),
                      **within(entries,k,"symbol"),**within(entries,k,"ts"))
        for control in ("same_hour_other_coin","same_coin_other_time","same_coin_same_regime"):
            matched = [r for r in rows.values() if control in r and r[k]!="unknown"]
            result[control+"_n"] = len(matched)
            result[control+"_gap"] = gap(matched,k,control)
        comparisons.append(result)
    return comparisons
