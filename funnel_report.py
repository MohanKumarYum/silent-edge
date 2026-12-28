"""Period 1 only. Read traces after split completes, never feed labels back to signals."""
import csv
from collections import Counter, defaultdict
from pathlib import Path

STAGES = ("floor", "data", "regime", "relative", "setups", "liquidity",
          "crowding", "grade", "cooldown", "unfilled", "trade")


def quantiles(values):
    if not values:
        return ("",) * 3
    values.sort()
    return tuple(values[round((len(values)-1) * q)] for q in (.1, .5, .9))


def report(root="bt_trace"):
    root = Path(root)
    counts = Counter()
    moves = Counter()
    distribution = defaultdict(lambda: ([], []))
    groups = defaultdict(Counter)

    def write(name, columns, rows):
        with (root / (name + ".csv")).open("w", newline="") as f:
            w = csv.writer(f)
            w.writerow(columns.split())
            w.writerows(rows)

    def group(key, r):
        g = groups[key]
        g["hours"] += 1
        if r["observed"] == "72":
            g["full"] += 1
            g["moves"] += bool(r["hit3_hours"])
        if r["net_r"]:
            g["n"] += 1
            g["r"] += float(r["net_r"])
            g["tp1"] += r["tp1"] == "True"
            g["cost"] += float(r["fees_r"]) - float(r["funding_r"])
            g["wins"] += float(r["net_r"]) > 0

    with (root / "period1_floor.csv").open() as f:
        below = sum(1 for _ in f) - 1
    for d in ("long", "short"):
        counts[d, "floor"] = below

    with (root / "period1.csv").open() as f, (root / "missed_moves.csv").open("w", newline="") as m:
        reader = csv.DictReader(f)
        out = csv.DictWriter(m, fieldnames=reader.fieldnames)
        out.writeheader()
        for r in reader:
            d, stage = r["direction"], r["stage"]
            counts[d, stage] += 1
            if r["hit3_hours"] and stage != "trade":
                out.writerow(r)
                moves[d, stage] += 1
            for prefix in (("a_", "b_") if stage == "setups" else ("a_", "")):
                check = r[prefix+"check"]
                if not check:
                    continue
                key = (d, prefix[0].upper() if prefix else stage, check)
                values, gaps = distribution[key]
                values.append(float(r[prefix+"value"]))
                if r[prefix+"gap_fraction"]:
                    gaps.append(float(r[prefix+"gap_fraction"]))
            status = "taken" if stage == "trade" else "rejected"
            group((d, "regime", r["regime"] or "missing", status), r)
            if r["btc_return12"] and abs(float(r["btc_return12"])) < .01 and r["symbol"] != "BTCUSDT":
                group((d, "btc_flat", "abs_12h_under_1pct", status), r)
            if stage == "trade":
                for label, value in (("setup", r["setup"]), ("exit", r["exit"]), ("total", "all"),
                                     ("strength", "aligned" if float(r["rs_diff"]) *
                                      (1 if d == "long" else -1) >= .02 else "other")):
                    group((d, label, value, status), r)

    def stages():
        for d in ("long", "short"):
            left = sum(counts[d, stage] for stage in STAGES)
            for stage in STAGES:
                n = counts[d, stage]
                rejected = n if stage != "trade" else 0
                yield d, stage, left, rejected, left-rejected, moves[d, stage]
                left -= rejected
    write("funnel", "direction stage entered rejected survived missed_starts", stages())
    write("reasons", "direction stage check count p10 median p90 gap_frac_p10 gap_frac_median gap_frac_p90",
          ((*k, len(v), *quantiles(v), *quantiles(g)) for k, (v, g) in
           sorted(distribution.items(), key=lambda item: -len(item[1][0]))))
    write("groups", "direction by bucket status hours full72 hits3atr trades wins tp1 net_r mean_r costs_r",
          ((*k, g["hours"], g["full"], g["moves"], g["n"], g["wins"], g["tp1"], g["r"],
            g["r"]/g["n"] if g["n"] else "", g["cost"]) for k, g in sorted(groups.items())))
    near = defaultdict(list)
    with (root / "period1_near.csv").open() as f:
        for r in csv.DictReader(f):
            if r["net_r"]:
                near[r["direction"], r["setup"], r["check"]].append(float(r["net_r"]))
    write("near_summary", "direction setup check trades net_r mean_r",
          ((*k, len(v), sum(v), sum(v)/len(v)) for k, v in sorted(near.items())))


if __name__ == "__main__":
    report()
