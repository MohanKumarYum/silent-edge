"""Frozen cluster inference and descriptive maps for the HTF breakout replay."""
from pathlib import Path
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1] / "data" / "structural"
SEED = 31122026
NBOOT = 4000
NPERM = 20000
DAY0 = int(pd.Timestamp('2026-10-02', tz='UTC').timestamp() // 86400)
DAY1 = int(pd.Timestamp('2026-12-30', tz='UTC').timestamp() // 86400)

def mean_ci(g, col, key):
    """Event-weighted mean with whole-day and whole-symbol bootstrap intervals."""
    rng = np.random.default_rng(SEED + sum(map(ord, str(key))))
    def boot(cluster):
        x = g.groupby(cluster, observed=True)[col].agg(['sum', 'count'])
        x = x.reindex(range(DAY0, DAY1 + 1), fill_value=0) if cluster == 'day' else x
        su, co = x['sum'].to_numpy(), x['count'].to_numpy()
        draw = rng.integers(0, len(su), size=(NBOOT, len(su)))
        nums, dens = su[draw].sum(axis=1), co[draw].sum(axis=1)
        vals = nums / np.maximum(dens, 1)
        return np.quantile(vals, [.025, .975])
    # Map event dates to integer UTC days for all-day zero inclusion.
    z = g.copy()
    z['day'] = z.day.astype(int)
    dayci = boot('day')
    symci = boot('symbol')
    return dayci, symci

def bh(p):
    p = np.asarray(p, float)
    order = np.argsort(p)
    q = np.empty_like(p)
    vals = p[order] * len(p) / np.arange(1, len(p) + 1)
    vals = np.minimum.accumulate(vals[::-1])[::-1]
    q[order] = np.minimum(vals, 1.)
    return q

def one_sided_signflip(g, value):
    daily = g.groupby('day')[value].sum()
    obs = daily.sum()
    rng = np.random.default_rng(SEED + 7)
    signs = rng.choice(np.array([-1., 1.]), size=(NPERM, len(daily)))
    sims = signs @ daily.to_numpy()
    return (1 + np.count_nonzero(sims >= obs)) / (NPERM + 1)

def leave_min(g, group):
    totals = g.groupby(group)[['net', 'size']].agg({'net': 'sum', 'size': 'count'})
    allsum, n = g.net.sum(), len(g)
    vals = (allsum - totals.net) / (n - totals['size']).replace(0, np.nan)
    return float(vals.min()), float(vals.max())

def leave_hour(g):
    z = g.assign(hour=(g.t.astype(np.int64)//60))
    sums = z.groupby('hour').net.sum(); counts = z.groupby('hour').size()
    vals = (z.net.sum()-sums)/(len(z)-counts).replace(0,np.nan)
    return float(vals.min()), float(vals.max())

def main():
    e = pd.read_csv(ROOT / 'events.csv.gz')
    x = pd.read_csv(ROOT / 'outcomes.csv.gz')
    # Outcomes repeat the same ticket under several sizing / policy rows.
    primary = x[(x.policy == 'hold') & (x.sizing == 'fixed500')].copy()
    tests = []
    for n in (3, 7, 20):
        for h in (60, 240, 1440):
            g = primary[(primary.n == n) & (primary.hold == h)].copy()
            if g.empty: continue
            ci_day, ci_sym = mean_ci(g, 'net', f'{n}-{h}')
            p = one_sided_signflip(g, 'net')
            ld = leave_min(g, 'day'); ls = leave_min(g, 'symbol')
            lh = leave_hour(g)
            gross, fees = g.gross.mean(), g.fees.mean()
            symnet = g.groupby('symbol').net.sum()
            tests.append(dict(n_days=n, hold_min=h, events=len(g), symbols=g.symbol.nunique(),
                              days=g.day.nunique(), mean_gross=gross, mean_fees=fees,
                              mean_net=g.net.mean(), median_net=g.net.median(),
                              win_rate=(g.net > 0).mean(), day_ci_low=ci_day[0], day_ci_high=ci_day[1],
                              symbol_ci_low=ci_sym[0], symbol_ci_high=ci_sym[1],
                              p_day_signflip=p, ex_day_low=ld[0], ex_day_high=ld[1],
                              ex_symbol_low=ls[0], ex_symbol_high=ls[1],
                              ex_hour_low=lh[0], ex_hour_high=lh[1],
                              net_2xfee=g.net_2xfee.mean(), net_slip5=g.net_slip5.mean(),
                              top5_abs_symbol_share=symnet.abs().nlargest(5).sum()/symnet.abs().sum()))
    tab = pd.DataFrame(tests)
    tab['q_BH_18'] = bh(tab.p_day_signflip)
    tab.to_csv(ROOT / 'primary.csv', index=False)
    # $100, risk-normalized and capacity-limited alternatives; descriptive.
    sized = x[(x.policy == 'hold') & x.sizing.isin(['fixed100','risk500','capacity'])]
    ss = sized.groupby(['n','hold','sizing'], observed=True).agg(
        events=('net','size'), symbols=('symbol','nunique'), mean_size=('size','mean'),
        gross=('gross','mean'), fees=('fees','mean'), net=('net','mean'),
        net_2xfee=('net_2xfee','mean'), net_slip5=('net_slip5','mean'),
        win_rate=('net',lambda v:(v>0).mean())).reset_index()
    ss.to_csv(ROOT / 'sizing.csv', index=False)
    # Fixed-$500 target exits, descriptive only.
    tg = x[(x.policy.isin(['R1','R2'])) & (x.sizing == 'fixed500')]
    tg.groupby(['n','side','policy'], observed=True).agg(
        events=('net','size'), symbols=('symbol','nunique'), gross=('gross','mean'),
        fees=('fees','mean'), net=('net','mean'), net_2xfee=('net_2xfee','mean'),
        net_slip5=('net_slip5','mean'), target_rate=('touch',lambda v:(v=='target').mean()),
        stop_rate=('touch',lambda v:(v=='stop').mean()), median_touch_min=('touch_min','median'),
        mean_net_per_event=('net','mean')).reset_index().to_csv(ROOT / 'targets.csv', index=False)
    # Predefined state and crowd maps; all descriptive and no post-hoc model selection.
    s = primary.groupby(['n','hold','side','regime'], observed=True).agg(
        events=('net','size'), symbols=('symbol','nunique'), mean_net=('net','mean'),
        median_net=('net','median'), gross=('gross','mean'), fees=('fees','mean'),
        net_2xfee=('net_2xfee','mean'), net_slip5=('net_slip5','mean'),
        win_rate=('net',lambda v:(v>0).mean())).reset_index()
    s.to_csv(ROOT / 'btc_states.csv', index=False)
    c = primary.groupby(['n','hold','side','crowding'], observed=True).agg(
        events=('net','size'), symbols=('symbol','nunique'), mean_net=('net','mean'),
        median_net=('net','median'), gross=('gross','mean'), fees=('fees','mean'),
        net_2xfee=('net_2xfee','mean'), net_slip5=('net_slip5','mean'),
        win_rate=('net',lambda v:(v>0).mean())).reset_index()
    c.to_csv(ROOT / 'crowding.csv', index=False)
    # Directional risk sizing and predeclared state/crowding strata. These are
    # exploratory families and do not alter the frozen fixed-$500 primary set.
    inf = []
    for sizing, frame in [('fixed500', primary),
                          ('risk500', x[(x.policy == 'hold') & (x.sizing == 'risk500')])]:
        for n in (3, 7, 20):
            for h in (60, 240, 1440):
                for side in (-1, 1):
                    g = frame[(frame.n == n) & (frame.hold == h) & (frame.side == side)]
                    if len(g) < 40: continue
                    ci_day, ci_sym = mean_ci(g, 'net', f'dir-{sizing}-{n}-{h}-{side}')
                    inf.append(dict(family='directional_sizing', sizing=sizing, n=n, hold=h,
                                    side=side, regime='all', crowding='all', events=len(g),
                                    symbols=g.symbol.nunique(), days=g.day.nunique(),
                                    mean_net=g.net.mean(), mean_gross=g.gross.mean(),
                                    mean_fees=g.fees.mean(), net_2xfee=g.net_2xfee.mean(),
                                    net_slip5=g.net_slip5.mean(), day_ci_low=ci_day[0], day_ci_high=ci_day[1],
                                    symbol_ci_low=ci_sym[0], symbol_ci_high=ci_sym[1],
                                    p=one_sided_signflip(g, 'net'), ex_day_low=leave_min(g,'day')[0],
                                    ex_symbol_low=leave_min(g,'symbol')[0],
                                    ex_hour_low=leave_hour(g)[0]))
    for field, vals in [('regime', ['dump','rise','quiet','chop']),
                        ('crowding', ['isolated','small','crowded'])]:
        for n in (3,7,20):
            for h in (60,240,1440):
                for side in (-1,1):
                    for val in vals:
                        g = primary[(primary.n==n) & (primary.hold==h) & (primary.side==side) & (primary[field]==val)]
                        if len(g) < 40: continue
                        ci_day, ci_sym = mean_ci(g, 'net', f'{field}-{n}-{h}-{side}-{val}')
                        inf.append(dict(family=field, sizing='fixed500', n=n, hold=h, side=side,
                                        regime=val if field=='regime' else 'all',
                                        crowding=val if field=='crowding' else 'all', events=len(g),
                                        symbols=g.symbol.nunique(), days=g.day.nunique(), mean_net=g.net.mean(),
                                        mean_gross=g.gross.mean(), mean_fees=g.fees.mean(),
                                        net_2xfee=g.net_2xfee.mean(), net_slip5=g.net_slip5.mean(),
                                        day_ci_low=ci_day[0], day_ci_high=ci_day[1],
                                        symbol_ci_low=ci_sym[0], symbol_ci_high=ci_sym[1],
                                        p=one_sided_signflip(g, 'net'), ex_day_low=leave_min(g,'day')[0],
                                        ex_symbol_low=leave_min(g,'symbol')[0],
                                        ex_hour_low=leave_hour(g)[0]))
    inf = pd.DataFrame(inf)
    inf['q_BH_exploratory'] = bh(inf.p)
    inf.to_csv(ROOT / 'conditional_inference.csv', index=False)
    # Aggregate event collision diagnostics and data audit.
    cluster = e.groupby(['t','side']).symbol.nunique()
    audit = dict(events=len(e), symbols=e.symbol.nunique(), unique_symbol_side_times=e[['symbol','side','t']].drop_duplicates().shape[0],
                 distinct_event_times=e.t.nunique(), collision_clusters=int((cluster>1).sum()),
                 collision_symbols=int(cluster[cluster>1].sum()),
                 median_cluster=float(cluster.median()), p95_cluster=float(cluster.quantile(.95)),
                 largest_cluster=int(cluster.max()), up=int((e.side==1).sum()), down=int((e.side==-1).sum()),
                 signal_days=e.day.nunique(), avg_notional_capacity=e.capacity_size.mean(),
                 capacity_zero_share=float((e.capacity_size<=0).mean()),
                 cap_below_500=float((e.capacity_size<500).mean()))
    pd.Series(audit, name='value').to_csv(ROOT / 'audit.csv')
    print('AUDIT', audit)
    print('PRIMARY\n', tab.to_string(index=False))
    print('SIZING\n', ss.to_string(index=False))
    print('STATES\n', s[(s.n.isin([7,20])) & (s.hold==240)].to_string(index=False))
    print('CROWD\n', c[(c.n.isin([7,20])) & (c.hold==240)].to_string(index=False))

if __name__ == '__main__': main()
