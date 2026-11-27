"""Zero-dependency Telegram alert & vertical dual-timeframe chart renderer for /live_monitor/.

Renders mobile-friendly research-ui light-mode vertical dual-timeframe K-line + MA + price-ruler charts
as SVG and converts them to PNG via macOS native `/usr/bin/sips` (fallback: `qlmanage`),
then sends them via Telegram Bot API `sendPhoto` using Python standard library `urllib`.
"""
from __future__ import annotations

import argparse
import bisect
import html
import json
import math
import os
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
PROJECT_ROOT = HERE.parent
for _p in (HERE, PROJECT_ROOT, PROJECT_ROOT / "research-ui"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import data_adapter
from fractal_detector import TF_SECONDS, find_last_closed_macro_idx
from paper_ledger import _atomic_write_json
from signal_detector import normalize_completed_bars

BJ = timezone(timedelta(hours=8))
FONT_FAMILY = "PingFang SC, Heiti SC, Hiragino Sans GB, Arial Unicode MS, sans-serif"

# Align 100% with research-ui (data_adapter.py MA_PERIODS / MA_COLORS), drawn slow -> fast
MA_SPECS: list[tuple[int, str, float]] = [
    (168, "#5252EA", 2.0),
    (120, "#D2D2F4", 2.0),
    (60, "#2D871B", 2.0),
    (50, "#C9DDC5", 2.0),
    (35, "#FF5400", 2.0),
    (20, "#E52DB7", 2.0),
    (10, "#000000", 2.0),
    (5, "#3699B5", 2.0),
    (3, "#6D7C95", 2.0),
]

COLOR_BG = "#f6f7f9"
COLOR_PANEL = "#ffffff"
COLOR_HEADER = "#ffffff"
COLOR_GRID = "#eef1f5"
COLOR_BORDER = "#e3e6eb"
COLOR_TEXT = "#1d2430"
COLOR_MUTED = "#738196"
COLOR_UP_WICK = "#d64b4b"
COLOR_UP_FILL = "#ffffff"
COLOR_DOWN = "#171b22"
COLOR_ENTRY = "#1e88e5"
COLOR_STOP = "#d64b4b"
COLOR_TP = "#1b8a5a"
COLOR_EXIT = "#d97706"


def _now_bj_wall_ts() -> float:
    return datetime.now(BJ).replace(tzinfo=timezone.utc).timestamp()


def _fmt_price(val: float | None, tick_size: float | None = None) -> str:
    if val is None or not math.isfinite(val):
        return "-"
    if tick_size and tick_size > 0:
        if tick_size >= 1.0 and abs(val - round(val)) < 1e-6:
            return f"{int(round(val))}"
        s = f"{tick_size:.6f}".rstrip("0").rstrip(".")
        decimals = len(s.split(".")[1]) if "." in s else 0
        return f"{val:.{decimals}f}"
    if abs(val) >= 1000 and abs(val - round(val)) < 1e-6:
        return f"{int(round(val))}"
    return f"{val:.4f}".rstrip("0").rstrip(".")


def _fmt_wall_time(ts: int | float | None, fmt: str = "%m-%d %H:%M") -> str:
    if ts is None:
        return ""
    try:
        return datetime.fromtimestamp(float(ts), timezone.utc).strftime(fmt)
    except Exception:
        return ""


def _extract_chat_id_from_updates(updates: list[dict[str, Any]]) -> str:
    for item in reversed(updates):
        if not isinstance(item, dict):
            continue
        for key in ("message", "edited_message", "channel_post", "my_chat_member", "callback_query"):
            node = item.get(key)
            if isinstance(node, dict):
                chat = node.get("chat") or (node.get("message") or {}).get("chat")
                if isinstance(chat, dict) and chat.get("id") is not None:
                    return str(chat["id"])
    return ""


def resolve_telegram_credentials(state_dir: Path | None = None) -> tuple[str, str]:
    """Load Telegram bot_token and chat_id from env or telegram_secret.json.

    If bot_token exists and chat_id is empty, calls Telegram `getUpdates` to auto-discover
    and persist `chat_id` into `state_dir/telegram_secret.json`.
    """
    state_dir = Path(state_dir or (HERE / "state"))
    secret_path = state_dir / "telegram_secret.json"
    data: dict[str, Any] = {}
    if secret_path.is_file():
        try:
            loaded = json.loads(secret_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                data = loaded
        except Exception:
            data = {}

    env_token = os.environ.get("TG_BOT_TOKEN", "").strip()
    env_chat_id = os.environ.get("TG_CHAT_ID", "").strip()
    bot_token = env_token or str(data.get("bot_token") or "").strip()
    chat_id = env_chat_id or str(data.get("chat_id") or "").strip()

    if bot_token and not chat_id:
        url = f"https://api.telegram.org/bot{bot_token}/getUpdates"
        try:
            with urllib.request.urlopen(url, timeout=8) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
            if isinstance(payload, dict) and payload.get("ok"):
                discovered = _extract_chat_id_from_updates(payload.get("result") or [])
                if discovered:
                    chat_id = discovered
                    if not env_chat_id:
                        data["bot_token"] = bot_token
                        data["chat_id"] = chat_id
                        _atomic_write_json(secret_path, data)
        except Exception as exc:
            print(f"[TelegramNotifier] getUpdates 查询失败: {exc}", flush=True)

    return bot_token, chat_id


def _load_bars(
    symbol: str,
    timeframe: str,
    contract_id: str,
    bars_cache: dict[tuple[str, str], list[dict[str, Any]]] | None = None,
) -> list[dict[str, Any]]:
    if bars_cache and (symbol, timeframe) in bars_cache:
        return bars_cache[(symbol, timeframe)]
    ds = data_adapter.bars(
        PROJECT_ROOT,
        symbol,
        timeframe,
        limit=1000,
        contract_id=contract_id or None,
        copy_result=False,
    )
    return normalize_completed_bars(ds.get("bars", []), max_bars=1000)


def _compute_ma_series(
    bars: list[dict[str, Any]],
    periods: list[int],
) -> dict[int, list[float | None]]:
    out: dict[int, list[float | None]] = {p: [None] * len(bars) for p in periods}
    windows: dict[int, list[float]] = {p: [] for p in periods}
    sums: dict[int, float] = {p: 0.0 for p in periods}
    for idx, bar in enumerate(bars):
        if bar.get("gap_before"):
            for p in periods:
                windows[p].clear()
                sums[p] = 0.0
        c = float(bar["close"])
        for p in periods:
            w = windows[p]
            w.append(c)
            sums[p] += c
            if len(w) > p:
                sums[p] -= w.pop(0)
            if len(w) == p:
                out[p][idx] = sums[p] / p
    return out


def _find_bar_index_at_or_before(bars: list[dict[str, Any]], target_ts: int) -> int:
    if not bars:
        return -1
    times = [int(b["time"]) for b in bars]
    pos = bisect.bisect_right(times, target_ts) - 1
    return max(0, pos)


def _tf_seconds(tf: str, default: int = 3600) -> int:
    if tf in TF_SECONDS:
        return int(TF_SECONDS[tf])
    if tf == "2d":
        return 172800
    return default


def _resolve_macro_tf(raw_macro_tf: str, micro_tf: str, pair_display: str) -> str:
    if raw_macro_tf and raw_macro_tf != micro_tf:
        return raw_macro_tf
    is_drill = "Drill" in pair_display
    if micro_tf in ("5m", "10m", "15m"):
        return "60m"
    if micro_tf == "30m":
        return "1d" if is_drill else "120m"
    if micro_tf == "60m":
        return "1d" if is_drill else "240m"
    if micro_tf == "1d":
        return "2d"
    return "1d"


def _normalize_pos_fields(pos: dict[str, Any]) -> dict[str, Any]:
    """Normalize both Run 48 live positions and shadow strategy ledger entries."""
    symbol = str(pos.get("symbol") or pos.get("sym") or "")
    contract_id = str(pos.get("contract_id") or f"tianqin:{symbol}")
    name = str(pos.get("name") or symbol)
    micro_tf = str(pos.get("timeframe") or pos.get("micro_tf") or "15m")
    raw_macro_tf = str(pos.get("macro_tf") or micro_tf)
    pair_display = str(pos.get("pair") or f"{raw_macro_tf}→{micro_tf}").replace("->", "→")
    macro_tf = _resolve_macro_tf(raw_macro_tf, micro_tf, pair_display)

    direction = str(pos.get("direction") or ("long" if int(pos.get("side") or 1) > 0 else "short"))
    direction_cn = str(pos.get("direction_cn") or ("做多" if direction == "long" else "做空"))

    if pos.get("status"):
        status = str(pos["status"]).upper()
    elif pos.get("still_open") is True or pos.get("exit_reason") == "open_live_tail":
        status = "OPEN"
    else:
        status = "CLOSED" if pos.get("exit_time") else "OPEN"

    tick_size = float(pos.get("tick_size") or 0.0) or None
    entry_price = float(pos["entry_price"] if pos.get("entry_price") is not None else pos["entry_p"])
    sl_price = float(pos["sl_price"] if pos.get("sl_price") is not None else pos["sl_p"])
    risk_points = float(pos.get("risk_points") or pos.get("risk") or abs(entry_price - sl_price))
    stop_ticks = float(pos.get("stop_ticks") or (risk_points / tick_size if tick_size else 0.0))

    net_ret_r = 0.0
    for key in ("net_ret_r", "net_2t_r", "net_1t_r", "ret_r"):
        if pos.get(key) is not None:
            net_ret_r = float(pos[key])
            break

    cur_price = entry_price
    for key in ("current_price", "exit_price"):
        if pos.get(key) is not None:
            cur_price = float(pos[key])
            break

    return {
        "symbol": symbol,
        "contract_id": contract_id,
        "name": name,
        "micro_tf": micro_tf,
        "macro_tf": macro_tf,
        "pair_display": pair_display,
        "direction": direction,
        "direction_cn": direction_cn,
        "status": status,
        "tick_size": tick_size,
        "entry_price": entry_price,
        "sl_price": sl_price,
        "risk_points": risk_points,
        "stop_ticks": stop_ticks,
        "net_ret_r": net_ret_r,
        "cur_price": cur_price,
    }


def _slice_macro_window(
    macro_bars: list[dict[str, Any]],
    pos: dict[str, Any],
    is_closed: bool,
    *,
    macro_tf: str,
    micro_tf: str,
) -> tuple[int, int, int]:
    sig_time = int(pos.get("signal_time") or 0)
    entry_close_ts = int(pos.get("entry_close_ts") or (sig_time + _tf_seconds(micro_tf, 900)))
    macro_times = [int(b["time"]) for b in macro_bars]
    anchor_idx = find_last_closed_macro_idx(macro_times, entry_close_ts, macro_tf)
    if macro_tf == "2d" and anchor_idx == len(macro_times) - 1 and anchor_idx > 0 and macro_times[-1] + 172800 > entry_close_ts:
        anchor_idx -= 1
    if anchor_idx < 0:
        anchor_idx = _find_bar_index_at_or_before(macro_bars, sig_time)
    end_idx = min(len(macro_bars), anchor_idx + (11 if is_closed else 1))
    start_idx = max(0, anchor_idx - 74)
    return start_idx, end_idx, anchor_idx


def _slice_micro_window(
    micro_bars: list[dict[str, Any]],
    pos: dict[str, Any],
    is_closed: bool,
) -> tuple[int, int, int, int | None]:
    sig_time = int(pos.get("signal_time") or 0)
    s_idx = _find_bar_index_at_or_before(micro_bars, sig_time)
    e_idx: int | None = None
    if is_closed:
        exit_time = pos.get("exit_time")
        if exit_time is not None:
            e_idx = max(s_idx, _find_bar_index_at_or_before(micro_bars, int(exit_time)))
        else:
            e_idx = s_idx
        start_idx = max(0, s_idx - 45)
        end_idx = min(len(micro_bars), e_idx + 12)
    else:
        start_idx = max(0, s_idx - 55)
        end_idx = min(len(micro_bars), s_idx + 20)
    return start_idx, end_idx, s_idx, e_idx


def _render_kline_panel(
    *,
    panel_title: str,
    bars: list[dict[str, Any]],
    ma_dict: dict[int, list[float | None]],
    start_idx: int,
    end_idx: int,
    y_top: float,
    y_bottom: float,
    tick_size: float | None,
    vertical_markers: list[dict[str, Any]] | None = None,
    price_rulers: list[dict[str, Any]] | None = None,
    trade_connector: dict[str, Any] | None = None,
) -> list[str]:
    """Render one candlestick + MA + ruler panel into SVG elements."""
    elems: list[str] = []
    panel_x0, panel_x1 = 16.0, 1064.0
    plot_x0, plot_x1 = 26.0, 916.0
    plot_y0, plot_y1 = y_top + 46.0, y_bottom - 30.0
    plot_w = plot_x1 - plot_x0
    plot_h = plot_y1 - plot_y0

    # Panel container
    elems.append(
        f'<rect x="{panel_x0:.1f}" y="{y_top:.1f}" width="{panel_x1 - panel_x0:.1f}" '
        f'height="{y_bottom - y_top:.1f}" rx="10" fill="{COLOR_PANEL}" stroke="{COLOR_BORDER}" stroke-width="1.2"/>'
    )
    elems.append(
        f'<text x="{plot_x0 + 4:.1f}" y="{y_top + 28:.1f}" fill="{COLOR_TEXT}" '
        f'font-family="{FONT_FAMILY}" font-size="18" font-weight="600">{html.escape(panel_title)}</text>'
    )

    # Compact MA legend on top-right of panel header (MA3..MA168)
    lx = panel_x1 - 14.0
    for period, color, _w in MA_SPECS:
        label = f"MA{period}"
        lx -= len(label) * 7.2 + 19.0
        elems.append(f'<line x1="{lx:.1f}" y1="{y_top + 22:.1f}" x2="{lx + 11:.1f}" y2="{y_top + 22:.1f}" stroke="{color}" stroke-width="2.4"/>')
        elems.append(
            f'<text x="{lx + 14:.1f}" y="{y_top + 26.5:.1f}" fill="{COLOR_MUTED}" '
            f'font-family="{FONT_FAMILY}" font-size="12.5">{label}</text>'
        )

    sub_bars = bars[start_idx:end_idx]
    n_bars = len(sub_bars)
    if n_bars == 0:
        elems.append(
            f'<text x="{(plot_x0 + plot_x1) / 2:.1f}" y="{(plot_y0 + plot_y1) / 2:.1f}" '
            f'text-anchor="middle" fill="{COLOR_MUTED}" font-family="{FONT_FAMILY}" font-size="18">暂无可用 K 线数据</text>'
        )
        return elems

    # Determine price bounds
    lows = [float(b["low"]) for b in sub_bars]
    highs = [float(b["high"]) for b in sub_bars]
    bar_min = min(lows)
    bar_max = max(highs)
    bar_span = max(bar_max - bar_min, tick_size or 1.0, 1e-6)

    y_vals = [bar_min, bar_max]
    for period, _c, _w in MA_SPECS:
        series = ma_dict.get(period) or []
        for idx in range(start_idx, end_idx):
            v = series[idx]
            if v is not None and math.isfinite(v):
                y_vals.append(v)

    for ruler in (price_rulers or []):
        rv = ruler.get("price")
        if rv is None or not math.isfinite(rv):
            continue
        if ruler.get("must_fit", True):
            y_vals.append(float(rv))
        else:
            # Optional target lines (e.g. +2R) expand range only if not squashing candles
            if (bar_min - 1.3 * bar_span) <= float(rv) <= (bar_max + 1.3 * bar_span):
                y_vals.append(float(rv))

    raw_min = min(y_vals)
    raw_max = max(y_vals)
    span = max(raw_max - raw_min, bar_span * 0.5, 1e-6)
    y_min = raw_min - span * 0.08
    y_max = raw_max + span * 0.08
    y_span = max(y_max - y_min, 1e-6)

    def price_to_y(p: float) -> float:
        return plot_y1 - ((p - y_min) / y_span) * plot_h

    step_x = plot_w / max(n_bars, 1)

    def idx_to_x(global_idx: int) -> float:
        local_idx = global_idx - start_idx
        return plot_x0 + (local_idx + 0.5) * step_x

    # Horizontal grid lines (5 levels)
    for k in range(5):
        frac = k / 4.0
        p_lvl = y_min + frac * y_span
        py = price_to_y(p_lvl)
        elems.append(
            f'<line x1="{plot_x0:.1f}" y1="{py:.1f}" x2="{plot_x1:.1f}" y2="{py:.1f}" '
            f'stroke="{COLOR_GRID}" stroke-width="1" stroke-dasharray="3,4"/>'
        )
        elems.append(
            f'<text x="{plot_x1 + 8:.1f}" y="{py + 4:.1f}" fill="{COLOR_MUTED}" '
            f'font-family="{FONT_FAMILY}" font-size="13">{html.escape(_fmt_price(p_lvl, tick_size))}</text>'
        )

    # Time axis vertical grid & bottom labels
    time_ticks_count = min(6, max(2, n_bars // 12))
    tick_locals = sorted({int(round(i * (n_bars - 1) / max(time_ticks_count - 1, 1))) for i in range(time_ticks_count)})
    for loc in tick_locals:
        gx = plot_x0 + (loc + 0.5) * step_x
        elems.append(f'<line x1="{gx:.1f}" y1="{plot_y0:.1f}" x2="{gx:.1f}" y2="{plot_y1:.1f}" stroke="{COLOR_GRID}" stroke-width="1"/>')
        t_lbl = _fmt_wall_time(sub_bars[loc]["time"], "%m-%d %H:%M")
        anchor = "start" if loc == 0 else ("end" if loc == n_bars - 1 else "middle")
        elems.append(
            f'<text x="{gx:.1f}" y="{y_bottom - 9:.1f}" text-anchor="{anchor}" fill="{COLOR_MUTED}" '
            f'font-family="{FONT_FAMILY}" font-size="13">{html.escape(t_lbl)}</text>'
        )

    # Vertical markers (signal trigger / exit) behind bars
    for vm in (vertical_markers or []):
        g_idx = int(vm["idx"])
        if start_idx <= g_idx < end_idx:
            vx = idx_to_x(g_idx)
            vcol = vm.get("color", "#ffd54f")
            elems.append(
                f'<line x1="{vx:.1f}" y1="{plot_y0:.1f}" x2="{vx:.1f}" y2="{plot_y1:.1f}" '
                f'stroke="{vcol}" stroke-width="1.6" stroke-dasharray="5,4" opacity="0.85"/>'
            )

    # Candlesticks (research-ui style: hollow red up, solid black down)
    candle_w = max(2.0, min(11.0, step_x * 0.64))
    for offset, bar in enumerate(sub_bars):
        cx = plot_x0 + (offset + 0.5) * step_x
        o, h, l, c = float(bar["open"]), float(bar["high"]), float(bar["low"]), float(bar["close"])
        is_up = c >= o
        wick_col = COLOR_UP_WICK if is_up else COLOR_DOWN
        fill_col = COLOR_UP_FILL if is_up else COLOR_DOWN
        stroke_col = COLOR_UP_WICK if is_up else COLOR_DOWN
        stroke_w = "1.4" if is_up else "1.0"
        yh, yl = price_to_y(h), price_to_y(l)
        yo, yc = price_to_y(o), price_to_y(c)
        body_top = min(yo, yc)
        body_h = max(1.8, abs(yc - yo))
        elems.append(f'<line x1="{cx:.1f}" y1="{yh:.1f}" x2="{cx:.1f}" y2="{yl:.1f}" stroke="{wick_col}" stroke-width="1.3"/>')
        elems.append(
            f'<rect x="{cx - candle_w / 2:.1f}" y="{body_top:.1f}" width="{candle_w:.1f}" '
            f'height="{body_h:.1f}" fill="{fill_col}" stroke="{stroke_col}" stroke-width="{stroke_w}" rx="0.6"/>'
        )

    # Moving averages
    for period, color, width in MA_SPECS:
        series = ma_dict.get(period) or []
        segments: list[list[str]] = []
        cur: list[str] = []
        for idx in range(start_idx, end_idx):
            if bars[idx].get("gap_before") and cur:
                segments.append(cur)
                cur = []
            v = series[idx]
            if v is None or not math.isfinite(v):
                if cur:
                    segments.append(cur)
                    cur = []
                continue
            px = idx_to_x(idx)
            py = price_to_y(v)
            cur.append(f"{px:.1f},{py:.1f}")
        if cur:
            segments.append(cur)
        for seg in segments:
            if len(seg) >= 2:
                elems.append(
                    f'<polyline fill="none" stroke="{color}" stroke-width="{width:.1f}" '
                    f'stroke-linejoin="round" stroke-linecap="round" points="{" ".join(seg)}"/>'
                )

    # Trade connector line (entry -> exit)
    if trade_connector:
        ei = int(trade_connector["entry_idx"])
        xi = int(trade_connector["exit_idx"])
        if start_idx <= ei < end_idx and start_idx <= xi < end_idx:
            x1, y1 = idx_to_x(ei), price_to_y(float(trade_connector["entry_price"]))
            x2, y2 = idx_to_x(xi), price_to_y(float(trade_connector["exit_price"]))
            tcol = trade_connector.get("color", COLOR_EXIT)
            elems.append(
                f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" '
                f'stroke="{tcol}" stroke-width="2.4" stroke-dasharray="6,3"/>'
            )
            elems.append(f'<circle cx="{x1:.1f}" cy="{y1:.1f}" r="5.5" fill="{COLOR_ENTRY}" stroke="#ffffff" stroke-width="1.6"/>')
            elems.append(f'<circle cx="{x2:.1f}" cy="{y2:.1f}" r="6.0" fill="{tcol}" stroke="#ffffff" stroke-width="1.6"/>')

    # Vertical marker pill badges
    for vm in (vertical_markers or []):
        g_idx = int(vm["idx"])
        if start_idx <= g_idx < end_idx and vm.get("label"):
            vx = idx_to_x(g_idx)
            vcol = vm.get("color", "#ffd54f")
            lbl = str(vm["label"])
            bw = max(84.0, len(lbl) * 11.5 + 18.0)
            bx = max(plot_x0 + 4.0, min(plot_x1 - bw - 4.0, vx - bw / 2.0))
            by = plot_y0 + (6.0 if vm.get("top", True) else plot_h - 30.0)
            elems.append(f'<rect x="{bx:.1f}" y="{by:.1f}" width="{bw:.1f}" height="24" rx="5" fill="{vcol}" opacity="0.95"/>')
            elems.append(
                f'<text x="{bx + bw / 2:.1f}" y="{by + 16.5:.1f}" text-anchor="middle" fill="#ffffff" '
                f'font-family="{FONT_FAMILY}" font-size="13" font-weight="700">{html.escape(lbl)}</text>'
            )
            if vm.get("dot_price") is not None:
                dy = price_to_y(float(vm["dot_price"]))
                elems.append(f'<circle cx="{vx:.1f}" cy="{dy:.1f}" r="5.5" fill="{vcol}" stroke="#ffffff" stroke-width="1.6"/>')

    # Horizontal price ruler lines + collision-avoided right-side tag capsules
    visible_rulers: list[dict[str, Any]] = []
    for ruler in (price_rulers or []):
        rv = ruler.get("price")
        if rv is None or not math.isfinite(rv):
            continue
        if not (y_min <= float(rv) <= y_max):
            continue
        ry = price_to_y(float(rv))
        rcol = ruler.get("color", COLOR_ENTRY)
        dash = ruler.get("dash", "7,4")
        elems.append(
            f'<line x1="{plot_x0:.1f}" y1="{ry:.1f}" x2="{plot_x1:.1f}" y2="{ry:.1f}" '
            f'stroke="{rcol}" stroke-width="1.8" stroke-dasharray="{dash}" opacity="0.92"/>'
        )
        visible_rulers.append({"y": ry, "color": rcol, "label": str(ruler.get("label") or _fmt_price(rv, tick_size))})

    visible_rulers.sort(key=lambda r: r["y"])
    placed_ys: list[float] = []
    for r in visible_rulers:
        ty = max(plot_y0 + 12.0, min(plot_y1 - 12.0, r["y"]))
        for py in placed_ys:
            if abs(ty - py) < 23.0:
                ty = py + 23.0
        ty = min(plot_y1 - 12.0, ty)
        placed_ys.append(ty)
        tag_x = plot_x1 + 4.0
        tag_w = panel_x1 - tag_x - 6.0
        elems.append(
            f'<rect x="{tag_x:.1f}" y="{ty - 11:.1f}" width="{tag_w:.1f}" height="22" rx="4" fill="{r["color"]}"/>'
        )
        elems.append(
            f'<text x="{tag_x + 6:.1f}" y="{ty + 4:.1f}" fill="#ffffff" '
            f'font-family="{FONT_FAMILY}" font-size="12.5" font-weight="700">{html.escape(r["label"])}</text>'
        )

    return elems


def _svg_to_png(svg_content: str, png_path: Path) -> Path:
    png_path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp_dir_p = Path(tmp_dir)
        svg_file = tmp_dir_p / "chart.svg"
        tmp_png = tmp_dir_p / "chart.png"
        svg_file.write_text(svg_content, encoding="utf-8")

        sips_res = subprocess.run(
            ["/usr/bin/sips", "-s", "format", "png", str(svg_file), "--out", str(tmp_png)],
            capture_output=True,
            text=True,
        )
        if sips_res.returncode == 0 and tmp_png.is_file() and tmp_png.stat().st_size > 0:
            tmp_png.replace(png_path)
            return png_path

        ql_res = subprocess.run(
            ["/usr/bin/qlmanage", "-t", "-s", "1440", "-o", str(tmp_dir_p), str(svg_file)],
            capture_output=True,
            text=True,
        )
        ql_png = tmp_dir_p / "chart.svg.png"
        if ql_res.returncode == 0 and ql_png.is_file() and ql_png.stat().st_size > 0:
            ql_png.replace(png_path)
            return png_path

        raise RuntimeError(f"SVG->PNG failed (sips={sips_res.stderr}, qlmanage={ql_res.stderr})")


def _cleanup_old_images(img_dir: Path, max_age_days: float = 7.0) -> None:
    if not img_dir.is_dir():
        return
    cutoff = time.time() - max_age_days * 86400.0
    for f in img_dir.glob("*.png"):
        try:
            if f.stat().st_mtime < cutoff:
                f.unlink(missing_ok=True)
        except OSError:
            pass


def render_position_chart_png(
    pos: dict[str, Any],
    state_dir: Path | None = None,
    *,
    event_type: str | None = None,
    bars_cache: dict[tuple[str, str], list[dict[str, Any]]] | None = None,
    strategy_label: str = "实盘·Run48",
) -> Path:
    """Render a 1080x1440 mobile vertical dual-timeframe chart PNG for an open or closed position."""
    state_dir = Path(state_dir or (HERE / "state"))
    img_dir = state_dir / "alert_images"
    _cleanup_old_images(img_dir)

    norm = _normalize_pos_fields(pos)
    symbol = norm["symbol"]
    contract_id = norm["contract_id"]
    name = norm["name"]
    micro_tf = norm["micro_tf"]
    macro_tf = norm["macro_tf"]
    pair_display = norm["pair_display"]
    direction = norm["direction"]
    direction_cn = norm["direction_cn"]
    status = norm["status"]
    is_closed = (event_type == "closed") or (event_type is None and status == "CLOSED")
    ev_tag = "closed" if is_closed else "open"

    tick_size = norm["tick_size"]
    entry_price = norm["entry_price"]
    sl_price = norm["sl_price"]
    risk_points = norm["risk_points"]
    stop_ticks = norm["stop_ticks"]
    net_ret_r = norm["net_ret_r"]

    macro_bars = _load_bars(symbol, macro_tf, contract_id, bars_cache)
    micro_bars = _load_bars(symbol, micro_tf, contract_id, bars_cache)
    periods = [p for p, _c, _w in MA_SPECS]
    macro_mas = _compute_ma_series(macro_bars, periods)
    micro_mas = _compute_ma_series(micro_bars, periods)

    m_start, m_end, m_anchor = _slice_macro_window(
        macro_bars, pos, is_closed, macro_tf=macro_tf, micro_tf=micro_tf
    )
    s_start, s_end, s_idx, e_idx = _slice_micro_window(micro_bars, pos, is_closed)

    # Header styling & lines (long=red, short=green; open=deep, closed=light)
    is_long = direction == "long"
    accent_col = "#d64b4b" if is_long else "#1b8a5a"
    if is_closed:
        badge_bg = "#f8b4b4" if is_long else "#a7e3c5"
        badge_border = accent_col
        badge_fg = "#7f1d1d" if is_long else "#0f5132"
        badge_text = f"平仓离场·{direction_cn}"
    else:
        badge_bg = accent_col
        badge_border = accent_col
        badge_fg = "#ffffff"
        badge_text = f"开仓·{direction_cn}"

    sig_time_txt = str(pos.get("signal_source_time") or pos.get("entry_time") or _fmt_wall_time(pos.get("signal_time"), "%Y-%m-%d %H:%M"))[:16].replace("T", " ")
    raw_name = norm["name"]
    clean_name = raw_name.replace("加权指数", "").replace("股指指数", "").replace("指数", "").strip()
    clean_pair = (pair_display.split(":")[-1] if ":" in pair_display else pair_display).replace("->", "→")
    action_cn = "平仓" if is_closed else "开仓"
    header_title = f"{action_cn}·{direction_cn} #{clean_name} {clean_pair} [{strategy_label}]"
    title_font_size = 20 if len(header_title) > 36 else 22
    line1 = (
        f"触发: {sig_time_txt}  |  入场: {_fmt_price(entry_price, tick_size)}  |  "
        f"初始止损: {_fmt_price(sl_price, tick_size)} (-{stop_ticks:.1f}t, 1R={_fmt_price(risk_points, tick_size)})"
    )
    if is_closed:
        ex_time_txt = str(pos.get("exit_source_time") or _fmt_wall_time(pos.get("exit_time"), "%Y-%m-%d %H:%M"))[:16].replace("T", " ")
        ex_price = float(pos.get("exit_price") or norm["cur_price"])
        reason_cn = str(pos.get("exit_reason_cn") or pos.get("exit_reason") or "已平仓")
        line2 = f"离场: {ex_time_txt} @ {_fmt_price(ex_price, tick_size)}  |  净盈亏: {net_ret_r:+.2f}R  |  {reason_cn}"
    else:
        cur_price = norm["cur_price"]
        bars_held = int(pos.get("bars_held") or pos.get("hold_bars") or 0)
        line2 = f"策略: {strategy_label}  |  当前: {_fmt_price(cur_price, tick_size)}  |  持仓 {bars_held} 根 · 浮盈亏 {net_ret_r:+.2f}R"

    badge_w = len(badge_text) * 20 + 26
    svg_parts: list[str] = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="1080" height="1440" viewBox="0 0 1080 1440">',
        f'<rect width="1080" height="1440" fill="{COLOR_BG}"/>',
        f'<rect x="16" y="14" width="1048" height="122" rx="10" fill="{COLOR_HEADER}" stroke="{COLOR_BORDER}" stroke-width="1.2"/>',
        f'<rect x="16" y="14" width="8" height="122" rx="4" fill="{accent_col}"/>',
        f'<rect x="36" y="26" width="{badge_w}" height="34" rx="7" fill="{badge_bg}" stroke="{badge_border}" stroke-width="1.2"/>',
        f'<text x="{36 + badge_w / 2:.1f}" y="49" text-anchor="middle" fill="{badge_fg}" font-family="{FONT_FAMILY}" font-size="18" font-weight="700">{html.escape(badge_text)}</text>',
        f'<text x="{36 + badge_w + 14}" y="50" fill="{COLOR_TEXT}" font-family="{FONT_FAMILY}" font-size="{title_font_size}" font-weight="700">{html.escape(header_title)}</text>',
        f'<text x="36" y="88" fill="{COLOR_MUTED}" font-family="{FONT_FAMILY}" font-size="16">{html.escape(line1)}</text>',
        f'<text x="36" y="118" fill="{accent_col if is_closed else COLOR_TEXT}" font-family="{FONT_FAMILY}" font-size="16" font-weight="600">{html.escape(line2)}</text>',
    ]

    # Upper panel: Macro timeframe
    svg_parts.extend(
        _render_kline_panel(
            panel_title=f"大周期背景 · {macro_tf} (最近 {m_end - m_start} 根)",
            bars=macro_bars,
            ma_dict=macro_mas,
            start_idx=m_start,
            end_idx=m_end,
            y_top=150.0,
            y_bottom=735.0,
            tick_size=tick_size,
            vertical_markers=[{"idx": m_anchor, "color": COLOR_EXIT, "label": "信号时点", "top": True}],
            price_rulers=[{"price": entry_price, "color": COLOR_ENTRY, "label": f"入 {_fmt_price(entry_price, tick_size)}", "must_fit": False}],
        )
    )

    # Lower panel: Micro timeframe
    sign = 1.0 if direction == "long" else -1.0
    micro_rulers: list[dict[str, Any]] = [
        {"price": entry_price, "color": COLOR_ENTRY, "label": f"入场 {_fmt_price(entry_price, tick_size)}", "must_fit": True},
        {"price": sl_price, "color": COLOR_STOP, "label": f"止损 {_fmt_price(sl_price, tick_size)} (-{stop_ticks:.0f}t)", "must_fit": True},
    ]
    micro_markers: list[dict[str, Any]] = [
        {
            "idx": s_idx,
            "color": COLOR_ENTRY,
            "label": f"⚡ 入场 @ {_fmt_price(entry_price, tick_size)}",
            "top": True,
            "dot_price": entry_price,
        }
    ]
    connector = None

    if is_closed:
        ex_price = float(pos.get("exit_price") or entry_price)
        micro_rulers.append(
            {"price": ex_price, "color": COLOR_EXIT, "label": f"离场 {_fmt_price(ex_price, tick_size)} ({net_ret_r:+.2f}R)", "must_fit": True}
        )
        if e_idx is not None:
            micro_markers.append(
                {
                    "idx": e_idx,
                    "color": COLOR_EXIT,
                    "label": f"离场 {net_ret_r:+.2f}R",
                    "top": False,
                    "dot_price": ex_price,
                }
            )
            connector = {
                "entry_idx": s_idx,
                "exit_idx": e_idx,
                "entry_price": entry_price,
                "exit_price": ex_price,
                "color": COLOR_TP if net_ret_r >= 0 else COLOR_STOP,
            }
    else:
        tp1 = entry_price + sign * risk_points
        tp2 = entry_price + sign * 2.0 * risk_points
        micro_rulers.append({"price": tp1, "color": COLOR_TP, "label": f"+1R {_fmt_price(tp1, tick_size)}", "must_fit": True, "dash": "4,4"})
        micro_rulers.append({"price": tp2, "color": COLOR_TP, "label": f"+2R {_fmt_price(tp2, tick_size)}", "must_fit": False, "dash": "3,5"})

    svg_parts.extend(
        _render_kline_panel(
            panel_title=f"小周期信号 · {micro_tf} (入场与风控标尺)",
            bars=micro_bars,
            ma_dict=micro_mas,
            start_idx=s_start,
            end_idx=s_end,
            y_top=750.0,
            y_bottom=1424.0,
            tick_size=tick_size,
            vertical_markers=micro_markers,
            price_rulers=micro_rulers,
            trade_connector=connector,
        )
    )
    svg_parts.append("</svg>")

    safe_strat = "".join(ch if ch.isalnum() or ch in ("_", "-") else "_" for ch in strategy_label)
    safe_sig = "".join(ch if ch.isalnum() or ch in ("_", "-") else "_" for ch in str(pos.get("signal_id") or "signal"))
    out_png = img_dir / f"{safe_strat}_{safe_sig}_{ev_tag}.png"
    return _svg_to_png("\n".join(svg_parts), out_png)


def format_position_caption(pos: dict[str, Any], *, is_closed: bool, strategy_label: str = "实盘·Run48") -> str:
    """Build concise HTML-escaped Telegram caption for open or closed position."""
    norm = _normalize_pos_fields(pos)
    tick_size = norm["tick_size"]
    raw_name = norm["name"]
    clean_name = raw_name.replace("加权指数", "").replace("股指指数", "").replace("指数", "").strip()
    name_display = html.escape(f"#{clean_name}")
    sym = html.escape(norm["symbol"])
    pair_display = norm["pair_display"]
    clean_pair = html.escape(pair_display.split(":")[-1] if ":" in pair_display else pair_display).replace("-&gt;", "→").replace("->", "→")
    direction = norm["direction"]
    dir_cn = html.escape(norm["direction_cn"])
    entry_price = norm["entry_price"]
    sl_price = norm["sl_price"]
    risk_points = norm["risk_points"]
    stop_ticks = norm["stop_ticks"]
    sig_t = html.escape(str(pos.get("signal_source_time") or pos.get("entry_time") or _fmt_wall_time(pos.get("signal_time"), "%Y-%m-%d %H:%M"))[:16].replace("T", " "))
    strat = html.escape(strategy_label)

    # Emoji icon rule:
    # 多头 开仓: 🔴 (原图标)
    # 多头 平仓: ❌ (红叉图标) + 盈利 🎯 / 亏损 💥
    # 空头 开仓: 🈳 (Square 空)
    # 空头 平仓: ❎ (绿叉图标) + 盈利 🎯 / 亏损 💥
    if direction == "long":
        icon = "🔴" if not is_closed else "❌"
    else:
        icon = "🈳" if not is_closed else "❎"

    action_cn = "平仓" if is_closed else "开仓"

    if is_closed:
        net_r = norm["net_ret_r"]
        is_profit = net_r > 0 or (net_r == 0 and float(pos.get("pnl") or pos.get("ret_r") or 0.0) > 0)
        pnl_emoji = "🎯" if is_profit else "💥"
        title_line = f"{icon}  {pnl_emoji} <b>{action_cn}·{dir_cn} {name_display} {clean_pair} [{strat}]</b>"
        ex_price = float(pos.get("exit_price") or norm["cur_price"])
        ex_t = html.escape(str(pos.get("exit_source_time") or _fmt_wall_time(pos.get("exit_time"), "%Y-%m-%d %H:%M"))[:16].replace("T", " "))
        reason = html.escape(str(pos.get("exit_reason_cn") or pos.get("exit_reason") or "已平仓"))
        text = (
            f"{title_line}\n"
            f"标的: {sym} | 净盈亏: <b>{net_r:+.2f}R</b>\n"
            f"入场: {_fmt_price(entry_price, tick_size)} ({sig_t})\n"
            f"离场: <b>{_fmt_price(ex_price, tick_size)}</b> ({ex_t})\n"
            f"原因: {reason}"
        )
    else:
        title_line = f"{icon} <b>{action_cn}·{dir_cn} {name_display} {clean_pair} [{strat}]</b>"
        sign = 1.0 if direction == "long" else -1.0
        tp1 = entry_price + sign * risk_points
        diag_line = ""
        if bool(pos.get("is_terminal_char1_wobble")):
            bf10 = pos.get("bf_m10_atr")
            bf10_s = f"{float(bf10):+.2f}ATR" if bf10 is not None else "—"
            diag_line = f"\n⚠️ <b>末端诊断</b>: 快线退窗摇摆 (Char1 · B10={html.escape(bf10_s)}) · 防震荡/等慢线S"
        text = (
            f"{title_line}\n"
            f"标的: {sym} | 时间: {sig_t}\n"
            f"入场: <b>{_fmt_price(entry_price, tick_size)}</b>\n"
            f"止损: <b>{_fmt_price(sl_price, tick_size)}</b> (-{stop_ticks:.1f} ticks | 1R={_fmt_price(risk_points, tick_size)})\n"
            f"+1R目标: {_fmt_price(tp1, tick_size)}{diag_line}"
        )
    return text[:1020]


def send_telegram_photo(
    bot_token: str,
    chat_id: str,
    png_path: Path,
    caption: str,
    *,
    timeout: float = 30.0,
    max_attempts: int = 3,
) -> dict[str, Any]:
    """Send a local PNG image with caption via Telegram Bot API `sendPhoto` (stdlib urllib)."""
    if not bot_token or not chat_id:
        raise ValueError("bot_token 和 chat_id 均不能为空")

    boundary = f"----AntigravityTG{uuid.uuid4().hex}"
    fields = {
        "chat_id": str(chat_id),
        "caption": caption,
        "parse_mode": "HTML",
    }

    chunks: list[bytes] = []
    for k, v in fields.items():
        chunks.append(f"--{boundary}\r\n".encode("utf-8"))
        chunks.append(f'Content-Disposition: form-data; name="{k}"\r\n\r\n'.encode("utf-8"))
        chunks.append(f"{v}\r\n".encode("utf-8"))

    img_bytes = Path(png_path).read_bytes()
    filename = Path(png_path).name
    chunks.append(f"--{boundary}\r\n".encode("utf-8"))
    chunks.append(
        f'Content-Disposition: form-data; name="photo"; filename="{filename}"\r\n'
        f"Content-Type: image/png\r\n\r\n".encode("utf-8")
    )
    chunks.append(img_bytes)
    chunks.append(f"\r\n--{boundary}--\r\n".encode("utf-8"))
    body = b"".join(chunks)

    last_exc: Exception | None = None
    for attempt in range(1, max(1, max_attempts) + 1):
        req = urllib.request.Request(
            f"https://api.telegram.org/bot{bot_token}/sendPhoto",
            data=body,
            headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError:
            raise
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            last_exc = exc
            if attempt < max_attempts:
                time.sleep(1.5 * attempt)
    assert last_exc is not None
    raise last_exc


def _event_age_minutes(pos: dict[str, Any], *, is_closed: bool) -> float:
    now_wall = _now_bj_wall_ts()
    tf_name = str(pos.get("timeframe") or pos.get("micro_tf") or "15m")
    tf_sec = _tf_seconds(tf_name, 900)
    if is_closed:
        ev_ts = pos.get("exit_close_ts")
        if ev_ts is None and pos.get("exit_time") is not None:
            ev_ts = int(pos["exit_time"]) + tf_sec
    else:
        ev_ts = pos.get("entry_close_ts")
        if ev_ts is None and pos.get("signal_time") is not None:
            ev_ts = int(pos["signal_time"]) + tf_sec
    if ev_ts is None:
        return 1e9
    return (now_wall - float(ev_ts)) / 60.0


def notify_strategy_events(
    strategy_label: str,
    open_positions: list[dict[str, Any]],
    closed_positions: list[dict[str, Any]],
    state_dir: Path,
    *,
    max_age_minutes: float = 20.0,
    dry_run: bool = False,
    bars_cache: dict[tuple[str, str], list[dict[str, Any]]] | None = None,
) -> dict[str, Any]:
    """Send Telegram chart alerts for fresh, un-notified open/closed positions (idempotent)."""
    state_dir = Path(state_dir)
    state_path = state_dir / "notified_state.json"
    state = {"opened_ids": [], "closed_ids": []}
    if state_path.is_file():
        try:
            loaded = json.loads(state_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                state["opened_ids"] = list(loaded.get("opened_ids") or [])
                state["closed_ids"] = list(loaded.get("closed_ids") or [])
        except Exception:
            pass

    opened_set = set(state["opened_ids"])
    closed_set = set(state["closed_ids"])
    bot_token, chat_id = ("", "") if dry_run else resolve_telegram_credentials(state_dir)

    sent_open: list[str] = []
    sent_closed: list[str] = []
    errors: list[str] = []

    def _process(positions: list[dict[str, Any]], is_closed: bool, seen_set: set[str], sent_list: list[str]) -> None:
        for pos in positions:
            sig_id = str(pos.get("signal_id") or "")
            if not sig_id:
                continue
            dedup_key = f"{strategy_label}|{sig_id}"
            alt_keys = [
                dedup_key,
                sig_id,
                f"影子·P-G10m_StepBE_W25|{sig_id}",
                f"A2 ★ P-G10m_StepBE_W25|{sig_id}",
                f"P-G10m_StepBE_W25|{sig_id}",
            ]
            if any(k in seen_set for k in alt_keys):
                continue
            if _event_age_minutes(pos, is_closed=is_closed) > max_age_minutes:
                continue
            try:
                png_path = render_position_chart_png(
                    pos,
                    state_dir,
                    event_type="closed" if is_closed else "open",
                    bars_cache=bars_cache,
                    strategy_label=strategy_label,
                )
                caption = format_position_caption(pos, is_closed=is_closed, strategy_label=strategy_label)
                if not dry_run:
                    if not bot_token or not chat_id:
                        errors.append(f"{sig_id}: missing bot_token or chat_id")
                        continue
                    send_telegram_photo(bot_token, chat_id, png_path, caption)
                    seen_set.add(dedup_key)
                    if "P-G10m_StepBE_W25" in strategy_label:
                        seen_set.add(f"影子·P-G10m_StepBE_W25|{sig_id}")
                        seen_set.add(f"A2 ★ P-G10m_StepBE_W25|{sig_id}")
                    sent_list.append(sig_id)
            except Exception as exc:
                errors.append(f"{sig_id}: {exc}")

    _process(open_positions, False, opened_set, sent_open)
    _process(closed_positions, True, closed_set, sent_closed)

    if not dry_run and (sent_open or sent_closed or not state_path.is_file()):
        _atomic_write_json(
            state_path,
            {
                "updated_at": datetime.now(BJ).isoformat(timespec="seconds"),
                "opened_ids": sorted(opened_set),
                "closed_ids": sorted(closed_set),
            },
        )

    return {
        "strategy_label": strategy_label,
        "sent_open": sent_open,
        "sent_closed": sent_closed,
        "errors": errors,
        "has_chat_id": bool(chat_id),
    }


def run_test_latest(state_dir: Path) -> int:
    """Render latest open & closed positions from positions.json and send if chat_id is available."""
    pos_path = state_dir / "positions.json"
    if not pos_path.is_file():
        print(f"[Error] 未找到 {pos_path}", file=sys.stderr)
        return 1

    data = json.loads(pos_path.read_text(encoding="utf-8"))
    open_list = list(data.get("open_positions") or [])
    closed_list = list(data.get("closed_positions") or [])

    samples: list[tuple[dict[str, Any], bool]] = []
    if open_list:
        samples.append((open_list[0], False))
    if closed_list:
        samples.append((closed_list[0], True))

    if not samples:
        print("[Error] positions.json 中无任何持仓或平仓记录", file=sys.stderr)
        return 1

    rendered: list[tuple[Path, str, str]] = []
    for pos, is_closed in samples:
        ev = "closed" if is_closed else "open"
        png_path = render_position_chart_png(pos, state_dir, event_type=ev)
        caption = format_position_caption(pos, is_closed=is_closed)
        rendered.append((png_path, caption, f"{pos['signal_id']} ({ev})"))
        print(f"[ChartOK] {ev}: {png_path}", flush=True)

    bot_token, chat_id = resolve_telegram_credentials(state_dir)
    if not bot_token:
        print("[Pending] 未配置 bot_token，仅生成本地 PNG 截图。", flush=True)
        return 0
    if not chat_id:
        print(
            "[Pending] PNG 截图已生成，但 Telegram getUpdates 为空（尚未获取到 chat_id）。\n"
            "请你在手机 Telegram 打开 @S_Monitor123_bot 点 Start（或发任意一条消息），"
            "然后再执行一次: .venv/bin/python live_monitor/telegram_notifier.py --test-latest",
            flush=True,
        )
        return 0

    for png_path, caption, label in rendered:
        res = send_telegram_photo(bot_token, chat_id, png_path, caption)
        msg_id = (res.get("result") or {}).get("message_id")
        print(f"[SentOK] {label} -> chat_id={chat_id}, message_id={msg_id}", flush=True)
    return 0


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Telegram Chart Notifier for /live_monitor/")
    parser.add_argument("--state-dir", type=Path, default=HERE / "state", help="Path to live_monitor state dir")
    parser.add_argument("--test-latest", action="store_true", help="Render & send latest open + closed positions")
    args = parser.parse_args(argv)

    if args.test_latest:
        raise SystemExit(run_test_latest(args.state_dir))
    parser.print_help()


if __name__ == "__main__":
    main()
