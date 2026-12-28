"""Offline observations only. Future bars are read only for outcome labels."""
import csv
from collections import defaultdict
from contextlib import ExitStack
from pathlib import Path

from data import HOUR
from engine import returns, detect_setup_a, detect_setup_b
from indicators import atr


def distance(event):
    name, value, op, limit = event
    gap = abs(value - limit)
    return (*event, gap, gap / abs(limit) if limit else "")


def movement(bars, i, end, scale, direction):
    """First 3 ATR excursion and max favourable excursion, censored at split."""
    if not scale:
        return ("", "", "", "", "")
    t = bars[i].ts
    price = bars[i].close
    ahead = [c for c in bars[i+1:i+73] if c.ts + HOUR <= end and c.ts <= t + 72*HOUR]
    reached, peak, out = "", 0, []
    for c in ahead:
        hours = (c.ts - t) // HOUR
        move = (c.high - price if direction == "long" else price - c.low) / scale
        peak = max(peak, move)
        if move >= 3 and not reached:
            reached = hours
        if hours in (24, 48, 72):
            out.append((hours, peak))
    values = dict(out)
    return (reached, len(ahead), *(values.get(n, "") for n in (24, 48, 72)))


class Replay(list):
    """A fresh detector call may ignore exactly one numeric rejection."""
    def __init__(self, name):
        super().__init__()
        self.waive = name


def result(tr):
    if not tr:
        return ("", "", "", "", "", "")
    reason = ("breakeven" if tr["tp1_hit"] else "stop") if tr["stopped"] else tr["exit_reason"]
    return tr["r"], tr["tp1_hit"], reason, tr["exit_ts"], tr["fees_r"], tr["funding_r"]


class Funnel(ExitStack):
    def __init__(self, period, data, cfg, end, root="bt_trace"):
        super().__init__()
        self.data, self.cfg, self.end = data, cfg, end
        self.period = period
        self.pending = {}
        self.replays = defaultdict(list)
        self.near_rows = {}
        self.root = Path(root)
        self.root.mkdir(exist_ok=True)
        self.prefix = f"period{period}"
        self.floor_row = self.writer("_floor", "symbol ts turnover floor gap gap_fraction")
        meta = "symbol ts turnover return24 return7d atr_pct direction regime btc4 btc1d btc_return12 rs_diff"
        fail = "check value op threshold gap gap_fraction"
        failures = " ".join(p + k for p in ("a_", "b_") for k in fail.split())
        outcome = "net_r tp1 exit exit_ts fees_r funding_r"
        self.row = self.writer("", f"{meta} {failures} setup stage {fail} hours_since move_atr {outcome} hit3_hours observed mfe24 mfe48 mfe72")
        self.near = self.writer("_near", f"{meta} setup {fail} status {outcome}")

    def writer(self, suffix, header):
        f = self.enter_context((self.root / (self.prefix + suffix + ".csv")).open("w", newline=""))
        write = csv.writer(f).writerow
        write(header.split())
        return write

    def below(self, sym, t, turnover, floor):
        self.floor_row((sym, t, turnover, floor, floor-turnover, 1-turnover/floor))

    def start(self, sym, i, t, turnover):
        bars = self.data[1][sym]
        self.sym, self.i, self.t = sym, i, t
        cs = bars[i-self.cfg.live_1h_bars+2:i+1]
        self.scale = atr([c.high for c in cs], [c.low for c in cs], [c.close for c in cs])[-1]
        def change(n):
            if i >= n and bars[i-n].ts == bars[i].ts - n * HOUR:
                return bars[i].close / bars[i-n].close - 1
            return ""
        self.base = (sym, t, turnover, change(24), change(168), 100*self.scale/bars[i].close)

    def missing(self, check, value, limit):
        for d in ("long", "short"):
            self.ctx = (*self.base, d, *[""]*5)
            self.reject("data", (check, value, ">=", limit))

    def direction(self, d, reg, four, btc):
        self.ctx = (*self.base, d, reg.state, reg.trend_4h, reg.trend_1d,
                    reg.ret_3bar, returns(four, 6) - returns(btc, 6))

    def relative(self):
        long = self.ctx[6] == "long"
        limit = self.cfg.rs_threshold
        self.reject("relative", ("coin_minus_btc", self.ctx[-1], ">=" if long else "<=", limit if long else -limit))

    def reject(self, stage, event):
        self.emit(self.context(), stage, event)

    def context(self, a=(), b=(), setup=""):
        return self.ctx, self.i, self.scale, a, b, setup

    def emit(self, context, stage, event=(), hours="", moved="", tr=None):
        ctx, i, scale, a, b, setup = context
        def fields(events):
            return distance(events[0]) if events else ("",)*6
        move = movement(self.data[1][ctx[0]], i, self.end, scale, ctx[6])
        outcome = result(tr)
        if tr and tr["exit_ts"] > self.end:
            outcome = ("", "", "censored", "", "", "")
        self.row((*ctx, *fields(a), *fields(b), setup, stage,
                  *(distance(event) if event else ("",)*6), hours, moved, *outcome, *move))

    def setups(self, a, b, sig, one, four, rs):
        if sig:
            self.pending[id(sig)] = self.context(a, b, sig.setup)
            return
        self.emit(self.context(a, b), "setups", (b or a or [("data", 0, ">=", 1)])[0])
        if self.period == 1:
            for kind, events, detector in (("A", a, detect_setup_a), ("B", b, detect_setup_b)):
                if not events:
                    continue
                event = distance(events[0])
                if event[-1] == "" or event[-1] > .20 or event[0] in ("trend", "slope", "reclaim", "target_order"):
                    continue
                replay = Replay(event[0])
                alt = detector(self.sym, one, four, self.cfg, self.ctx[6], trace=replay)
                if alt:
                    self.qualify(alt, event, one, rs)

    def qualify(self, sig, event, one, rs):
        from backtest import qualify_signal
        sig.ts = self.t
        if qualify_signal(sig, one, rs, self.ctx[7], self.data, self.cfg):
            self.replays[sig.setup, event[0]].append((self.sym, self.i, sig))
            self.near_rows[id(sig)] = (*self.ctx, sig.setup, *event)

    def drop(self, sig, stage, event):
        self.emit(self.pending.pop(id(sig)), stage, event)

    def repeat(self, sig, state):
        hours = (sig.ts - state["fire_ts"]) / HOUR
        delta = abs(sig.entry_ref - state["price"]) / sig.atr4
        self.emit(self.pending.pop(id(sig)), "cooldown",
                  ("move_atr", delta, ">=", self.cfg.cooldown_price_delta_atr), hours, delta)

    def outcome(self, sig, tr):
        self.emit(self.pending.pop(id(sig)), "trade" if tr else "unfilled", tr=tr)

    def finish(self, gated, simulate_all):
        args = self.data[1], self.data[3], self.cfg
        simulate_all(gated, *args, trace=self)
        assert not self.pending
        for extras in self.replays.values():
            trades = simulate_all(gated + extras, *args)
            by_id = {id(tr["signal"]): tr for tr in trades}
            for _, _, sig in extras:
                tr = by_id.get(id(sig))
                status = "filled" if tr else "cooldown_or_unfilled"
                if tr and tr["exit_ts"] > self.end:
                    tr, status = None, "censored"
                self.near((*self.near_rows[id(sig)], status, *result(tr)))
