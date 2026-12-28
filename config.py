from dataclasses import dataclass

@dataclass
class Config:
    # Directions to trade. Longs lost in all four split-test runs (Dec 2026:
    # -0.22R/-0.08R per trade with the current rules) while shorts held up
    # (+0.13R/+0.06R). Longs stay off until the long side is fixed; set True to re-enable.
    trade_longs: bool = False
    trade_shorts: bool = True

    # Candles the live scanner requests per series (the newest is still forming, so one
    # fewer is closed). The backtest uses the same windows so indicators such as ATR and
    # EMA, which depend on where the window starts, match live exactly.
    live_1h_bars: int = 100
    live_4h_bars: int = 200
    live_1d_bars: int = 200

    min_turnover_24h_usd: float = 15_000_000
    weekend_turnover_mult: float = 1.5
    max_oi_to_turnover: float = 1.2
    max_deriv_to_spot: float = 10.0
    min_volume_expansion: float = 1.3
    min_listing_age_days: int = 30
    new_listing_turnover_override: float = 100_000_000
    new_listing_oi_override: float = 0.5
    universe_cap: int = 500

    btc_ema_period: int = 50
    btc_slope_bars: int = 6
    btc_3bar_dump_threshold: float = -0.03
    btc_3bar_soft_dump: float = -0.01
    rs_threshold: float = 0.02
    rw_threshold: float = 0.02
    rs_threshold_high_corr: float = 0.03
    high_corr_band: float = 0.003

    funding_block_8h: float = 0.0010
    funding_block_settlements: int = 3
    funding_z_penalty: float = 2.0
    oi_spike_pct: float = 0.05

    pullback_max_drawdown_atr: float = 2.5
    pullback_max_bar_body_atr: float = 1.5
    sweep_atr: float = 0.15
    reclaim_max_bars: int = 2
    # Reclaim candle must close in the top 70% of its range. Split test (Dec 2026):
    # top 70% beat top 30% in both periods (-0.05R/+0.01R vs -0.09R/-0.02R per trade).
    reclaim_close_top_pct: float = 0.70
    reclaim_vol_mult: float = 1.8
    extended_atr: float = 1.5
    late_impulse_atr: float = 3.0

    coil_min_bars: int = 12
    coil_max_bars: int = 20
    coil_max_range_atr: float = 2.0
    coil_bb_width_pctile: float = 0.25
    breakout_atr: float = 0.25
    breakout_vol_mult: float = 2.5
    breakout_max_body_atr: float = 1.2
    level_touches: int = 2
    wall_atr: float = 1.5

    stop_buffer_atr: float = 0.35
    stop_buffer_pct: float = 0.0015
    tp1_r: float = 1.2
    tp2_r: float = 2.5
    min_rr: float = 2.0
    min_blended_rr: float = 1.5
    max_stop_pct: float = 0.06
    aplus_rr: float = 3.0

    cooldown_hours: int = 6
    cooldown_price_delta_atr: float = 1.5
    post_loss_hours: int = 12
    corr_window_days: int = 30
    corr_threshold: float = 0.75
    corr_batch_minutes: int = 30
    corr_cap: int = 2

    news_candle_atr: float = 3.0
    mark_last_dislocation: float = 0.01

    digest_minutes: int = 15
    max_watch_lines: int = 8
