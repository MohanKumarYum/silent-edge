"""Render Breakaway alert cards as crisp 2x Retina PNGs from exact HTML/CSS via local headless Chrome.

Zero extra Python dependencies. Falls back cleanly (returns None) if Chrome is unavailable or times out.
"""
from __future__ import annotations

from html import escape
import os
from pathlib import Path
import subprocess
import tempfile
import threading

from breakaway import analyze_card, compact_usd, depth_split, show, stamp_card

CHROME_CANDIDATES = (
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
    "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser",
    "google-chrome",
    "chromium",
    "chromium-browser",
)

_render_lock = threading.Lock()

ICONS = {
    "up": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"><path d="m5 12 7-7 7 7"/><path d="M12 19V5"/></svg>',
    "down": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"><path d="M12 5v14"/><path d="m19 12-7 7-7-7"/></svg>',
    "warn": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3"/><path d="M12 9v4"/><path d="M12 17h.01"/></svg>',
}

CARD_CSS = """
  :root {
    --bg: #0B0E11;
    --surface: #151A21;
    --surface-2: #1B212A;
    --border: #232A34;
    --text: #E6E8EB;
    --muted: #7D8590;
    --long: #10C48A;
    --short: #F0435A;
    --warn: #F5B841;
    --mono: "SF Mono", "JetBrains Mono", ui-monospace, Menlo, monospace;
    --sans: -apple-system, BlinkMacSystemFont, "SF Pro Text", system-ui, sans-serif;
  }
  * { box-sizing: border-box; margin: 0; padding: 0; }
  html, body { background: var(--bg); color: var(--text); font-family: var(--sans); }
  body { padding: 12px; -webkit-font-smoothing: antialiased; width: 420px; }
  .num { font-family: var(--mono); font-variant-numeric: tabular-nums; }
  .card {
    --side: var(--long);
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 12px;
    overflow: hidden;
    display: flex; flex-direction: column;
    padding-bottom: 14px;
  }
  .card.short { --side: var(--short); }
  .card::before { content: ""; height: 3px; background: var(--side); opacity: .95; }
  .head { display: flex; flex-direction: column; gap: 8px; padding: 14px 16px 12px; }
  .head-row { display: flex; align-items: center; justify-content: space-between; gap: 10px; }
  .id { display: flex; align-items: center; gap: 10px; min-width: 0; }
  .side {
    display: inline-flex; align-items: center; gap: 5px;
    font-family: var(--mono); font-size: 11px; font-weight: 700; letter-spacing: .08em;
    color: var(--side);
    background: color-mix(in srgb, var(--side) 14%, transparent);
    border: 1px solid color-mix(in srgb, var(--side) 35%, transparent);
    padding: 4px 8px; border-radius: 6px; flex: none;
  }
  .side svg { width: 12px; height: 12px; }
  .ticker { font-family: var(--mono); font-size: 18px; font-weight: 700; letter-spacing: -.01em; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .move { font-size: 18px; font-weight: 700; color: var(--side); white-space: nowrap; flex: none; }
  .meta { display: flex; align-items: center; flex-wrap: wrap; gap: 6px; font-size: 11.5px; color: var(--muted); }
  .chip { font-family: var(--mono); font-size: 10.5px; color: var(--text); background: var(--surface-2); border: 1px solid var(--border); padding: 2px 6px; border-radius: 4px; }
  .chip.status { color: var(--muted); }
  .meta .time { margin-left: auto; font-family: var(--mono); font-size: 10.5px; }
  .hero { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; padding: 0 16px; }
  .px {
    background: var(--bg); border: 1px solid var(--border); border-radius: 8px;
    padding: 10px 12px; display: flex; flex-direction: column; gap: 4px; min-width: 0;
  }
  .px.entry { border-color: color-mix(in srgb, var(--side) 40%, var(--border)); }
  .px-label { font-size: 10.5px; text-transform: uppercase; letter-spacing: .08em; color: var(--muted); }
  .px-val .num { font-size: 20px; font-weight: 600; letter-spacing: -.02em; display: block; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .px-sub { font-size: 11.5px; color: var(--muted); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .px-sub b { color: var(--text); font-weight: 500; }
  .risk { padding: 10px 16px 0; display: flex; flex-direction: column; gap: 5px; }
  .risk-track { height: 4px; background: var(--surface-2); border-radius: 2px; overflow: hidden; }
  .risk-fill { height: 100%; background: var(--short); border-radius: 2px; }
  .risk-legend { display: flex; justify-content: space-between; font-size: 11px; color: var(--muted); }
  .stats { margin: 12px 16px 0; border: 1px solid var(--border); border-radius: 8px; display: grid; grid-template-columns: repeat(3, 1fr); overflow: hidden; }
  .stat { padding: 9px 10px; display: flex; flex-direction: column; gap: 3px; border-right: 1px solid var(--border); border-bottom: 1px solid var(--border); min-width: 0; }
  .stat:nth-child(4) { border-right: 0; }
  .stat.wide { grid-column: 1 / -1; border-right: 0; }
  .stat.last { border-bottom: 0; }
  .stat-k { font-size: 10px; text-transform: uppercase; letter-spacing: .08em; color: var(--muted); }
  .stat-v { font-size: 13px; font-weight: 500; display: flex; align-items: center; gap: 4px; white-space: nowrap; }
  .stat-v.warn { color: var(--warn); }
  .stat-v svg { width: 12px; height: 12px; flex: none; }
  .lvl { display: flex; align-items: baseline; justify-content: space-between; gap: 8px; flex-wrap: wrap; }
  .lvl .dir { color: var(--side); font-weight: 600; }
  .lvl .lvls-txt { white-space: normal; word-break: break-word; }
  .lvl .touches { font-size: 11px; color: var(--muted); flex: none; }
  .depth { display: flex; flex-direction: column; gap: 5px; }
  .depth-bar { display: flex; height: 4px; border-radius: 2px; overflow: hidden; gap: 2px; }
  .depth-bar .b { background: var(--long); }
  .depth-bar .a { background: var(--short); }
  .depth-row { display: flex; justify-content: space-between; font-size: 12px; }
  .depth-row .bid { color: var(--long); }
  .depth-row .ask { color: var(--short); }
  .flags {
    margin: 12px 16px 0; display: flex; gap: 8px; align-items: flex-start;
    background: color-mix(in srgb, var(--warn) 10%, transparent);
    border: 1px solid color-mix(in srgb, var(--warn) 32%, transparent);
    color: var(--warn); border-radius: 8px; padding: 8px 10px; font-size: 12px; line-height: 1.4; font-weight: 500;
  }
  .flags.crit {
    background: color-mix(in srgb, var(--short) 12%, transparent);
    border-color: color-mix(in srgb, var(--short) 40%, transparent);
    color: var(--short);
  }
  .flags svg { width: 14px; height: 14px; flex: none; margin-top: 1px; }
"""


def find_chrome() -> str | None:
    env = os.environ.get("BREAKAWAY_CHROME")
    if env and Path(env).exists():
        return env
    for cand in CHROME_CANDIDATES:
        if "/" in cand and Path(cand).exists():
            return cand
    return None


def build_card_html(sym: str, x: dict, book: dict | None) -> tuple[str, int]:
    """Return (standalone_html, target_viewport_height_px) for a Breakaway alert."""
    up = x["side"] == "up"
    side_cls = "long" if up else "short"
    side_lbl = "LONG" if up else "SHORT"
    side_icon = ICONS["up"] if up else ICONS["down"]
    stage = "HEADS-UP" if x["minutes"] == 5 else "BREAKOUT CLOSE"
    kind = x.get("kind", "initial").upper()
    when = stamp_card(x["t"])
    move_val = float(x["move"])
    move_s = f"+{move_val:.2f}%" if move_val >= 0 else f"−{abs(move_val):.2f}%"

    info = analyze_card(x, book)
    entry_s = show(info["entry"])
    stop_s = show(info["stop"]) if info["stop"] is not None else "n/a"
    quote_s = show(info["quote"]) if info["quote"] is not None else None
    entry_sub = (
        f'{info["qside"]} <b class="num">{escape(quote_s)}</b>'
        if quote_s
        else "Quote unavailable"
    )
    if info["stop"] is not None:
        stop_sub = f'<b class="num">{info["risk_pct"]:.2f}%</b> close'
        if info["live_risk"] is not None:
            stop_sub += f' · <b class="num">{info["live_risk"]:.2f}%</b> @{info["qside"].lower()}'
    else:
        stop_sub = "Stop loss unavailable"

    risk_html = ""
    extra_h = 0
    if info["risk_pct"] is not None:
        fill_pct = min(info["risk_pct"] / 5.0 * 100.0, 100.0)
        risk_html = (
            f'<div class="risk">'
            f'<div class="risk-track"><div class="risk-fill" style="width:{fill_pct:.1f}%"></div></div>'
            f'<div class="risk-legend num"><span>Risk to stop {info["risk_pct"]:.2f}%</span><span>5%</span></div>'
            f'</div>'
        )
        extra_h += 32

    lvl_dir = "Above" if up else "Below"
    lvl_str = " · ".join(f"{k} {v:.10g}" for k, v in x["levels"].items())
    touches_html = f'<span class="touches num">{x["near"]}× near 5h</span>' if "5h" in x["levels"] else ""
    if len(lvl_str) > 34:
        extra_h += 18

    vol_val = f"{x['multiple']:.2f}×" if x["multiple"] is not None else "n/a"
    turn_val = compact_usd(x["turnover"]) if x["turnover"] is not None else "n/a"
    thin_warn = x["turnover"] is not None and x["turnover"] < 15e6
    spr_val = f"{info['spread']:.3f}%" if info["spread"] is not None else "n/a"
    spr_warn = info["spread"] is not None and info["spread"] > 0.2

    depth_html = ""
    stats_last = " last"
    if info["bid_depth"] is not None:
        stats_last = ""
        total_d = info["bid_depth"] + info["ask_depth"]
        bid_pct = (info["bid_depth"] / total_d * 100.0) if total_d > 0 else 50.0
        depth_html = (
            f'<div class="stat wide last"><div class="depth">'
            f'<div class="depth-row"><span class="stat-k">Book depth ±0.5%</span>'
            f'<span class="num"><span class="bid">{escape(compact_usd(info["bid_depth"]))}</span> '
            f'<span style="color:var(--muted)">/</span> '
            f'<span class="ask">{escape(compact_usd(info["ask_depth"]))}</span></span></div>'
            f'<div class="depth-bar"><span class="b" style="width:{bid_pct:.1f}%"></span>'
            f'<span class="a" style="flex:1"></span></div>'
            f'</div></div>'
        )
        extra_h += 50

    flags_html = ""
    if info["flags"]:
        has_crit = any(sev == "crit" for sev, _ in info["flags"])
        flag_text = " · ".join(msg for _, msg in info["flags"])
        cls = "flags crit" if has_crit else "flags"
        flags_html = f'<div class="{cls}">{ICONS["warn"]}<span>{escape(flag_text)}</span></div>'
        extra_h += 48 + (16 if len(flag_text) > 48 else 0)

    height = 312 + extra_h
    html_doc = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><style>{CARD_CSS}</style></head>
<body>
  <article class="card {side_cls}">
    <header class="head">
      <div class="head-row">
        <div class="id">
          <span class="side">{side_icon}{side_lbl}</span>
          <h2 class="ticker">{escape(sym)}</h2>
        </div>
        <span class="move num">{escape(move_s)}</span>
      </div>
      <div class="meta">
        <span class="chip">{x["minutes"]}m {stage}</span>
        <span class="chip status">{escape(kind)}</span>
        <time class="time">{escape(when)}</time>
      </div>
    </header>
    <section class="hero">
      <div class="px entry">
        <span class="px-label">Entry</span>
        <div class="px-val"><span class="num">{escape(entry_s)}</span></div>
        <span class="px-sub">{entry_sub}</span>
      </div>
      <div class="px stop">
        <span class="px-label">Stop</span>
        <div class="px-val"><span class="num">{escape(stop_s)}</span></div>
        <span class="px-sub">{stop_sub}</span>
      </div>
    </section>
    {risk_html}
    <section class="stats">
      <div class="stat wide">
        <span class="stat-k">Breaks</span>
        <div class="lvl">
          <span class="stat-v num lvls-txt"><span class="dir">{lvl_dir}</span> {escape(lvl_str)}</span>
          {touches_html}
        </div>
      </div>
      <div class="stat{stats_last}">
        <span class="stat-k">Vol</span>
        <span class="stat-v num">{escape(vol_val)}</span>
      </div>
      <div class="stat{stats_last}">
        <span class="stat-k">24h</span>
        <span class="stat-v num{' warn' if thin_warn else ''}">{escape(turn_val)}{ICONS['warn'] if thin_warn else ''}</span>
      </div>
      <div class="stat{stats_last}">
        <span class="stat-k">Spread</span>
        <span class="stat-v num{' warn' if spr_warn else ''}">{escape(spr_val)}{ICONS['warn'] if spr_warn else ''}</span>
      </div>
      {depth_html}
    </section>
    {flags_html}
  </article>
</body></html>"""
    return html_doc, height


def card_caption(sym: str, x: dict) -> str:
    """Compact 1-line HTML caption for Telegram lock-screen notifications."""
    up = x["side"] == "up"
    icon = "🟢" if up else "🔴"
    arrow = "▲" if up else "▼"
    side_lbl = "LONG" if up else "SHORT"
    entry_s = show(x["price"])
    parts = [f"{icon} <b>{arrow} {side_lbl} · {escape(sym)}</b> {x['move']:+.2f}%",
             f"Entry <code>{entry_s}</code>"]
    if x.get("stop") is not None:
        parts.append(f"SL <code>{show(x['stop'])}</code> ({x['risk_pct']:.2f}%)")
    return " · ".join(parts)


def render_card_png(sym: str, x: dict, book: dict | None, timeout: float = 8.0) -> bytes | None:
    """Render card HTML to a 2x Retina PNG using local headless Chrome. Returns None on failure."""
    chrome = find_chrome()
    if not chrome:
        return None
    html_doc, height = build_card_html(sym, x, book)
    with _render_lock:
        with tempfile.TemporaryDirectory(prefix="bw_card_") as tmp:
            html_path = Path(tmp) / "card.html"
            png_path = Path(tmp) / "card.png"
            prof_dir = Path(tmp) / "profile"
            html_path.write_text(html_doc, encoding="utf-8")
            cmd = [
                chrome,
                "--headless=new",
                "--disable-gpu",
                "--no-first-run",
                "--no-default-browser-check",
                "--disable-extensions",
                "--hide-scrollbars",
                f"--user-data-dir={prof_dir}",
                f"--window-size=420,{height}",
                "--force-device-scale-factor=2",
                f"--screenshot={png_path}",
                html_path.as_uri(),
            ]
            try:
                res = subprocess.run(
                    cmd,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=timeout,
                    check=False,
                )
            except (OSError, subprocess.TimeoutExpired):
                return None
            if res.returncode != 0 or not png_path.exists():
                return None
            data = png_path.read_bytes()
            return data if data.startswith(b"\x89PNG\r\n\x1a\n") else None
