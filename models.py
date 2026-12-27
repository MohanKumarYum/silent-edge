from dataclasses import dataclass, field

@dataclass
class Candle:
    ts: int
    open: float
    high: float
    low: float
    close: float
    volume: float
    turnover: float

@dataclass
class Snapshot:
    symbol: str
    last: float
    mark: float
    turnover24h: float
    funding_rate_raw: float
    funding_interval_min: int
    open_interest: float
    open_interest_value: float
    launch_time: int
    spot_turnover24h: float = 0.0
    funding_8h: float = 0.0

@dataclass
class Signal:
    symbol: str
    direction: str
    setup: str
    grade: str
    entry_lo: float
    entry_hi: float
    entry_ref: float
    stop: float
    tp1: float
    tp2: float
    rr: float
    liquidity_tier: str
    crowd_state: str
    btc_regime: str
    rs_flag: str
    why: str
    ts: int
    atr4: float = 0.0
    atr1: float = 0.0
    gates: dict = field(default_factory=dict)
