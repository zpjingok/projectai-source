"""中性纯 OHLC K 线几何公共算子与 MA 交互工具（`quant_lib/regimes/kline_primitives`）。

设计原则：
1. 严格因果：仅用截至当前已完成 K 线 `bars[:t+1]`；
2. 严格多空镜像对称：价格平移 `p0` + ATR14 归一化，多空 (`side = +1 / -1`) 完全对等；
3. 严禁任何自然时间/日历过滤参数（D-75），仅按连续 K 线棒序计算；
4. 形态本身中性：输出客观几何结构与方向极性 `side ∈ {+1, -1}`，由 `classify_kline_polarity` 结合趋势/持仓方向判定好 K（顺势入场）或不好 K（逆势离场/禁追）。
"""
from __future__ import annotations

import math
from typing import Any, Sequence

import numpy as np

from e08_backtest import core_v1 as core

MA_PERIODS: tuple[int, ...] = (3, 5, 10, 20, 35, 60)
INTERACT_MA_PERIODS: tuple[int, ...] = (3, 5, 10, 20, 35, 60)


def safe_tick_size(symbol: str) -> float:
    try:
        return float(core.get_symbol_tick(symbol))
    except KeyError:
        return 1.0


def _parse_bool_flag(val: Any, default: bool = False) -> bool:
    if val is None:
        return default
    if isinstance(val, bool):
        return val
    if isinstance(val, (int, float, np.number)):
        if isinstance(val, float) and math.isnan(val):
            return default
        return bool(val != 0)
    if isinstance(val, str):
        s = val.strip().lower()
        if s in ("true", "1", "yes", "t"):
            return True
        if s in ("false", "0", "no", "f", "", "none", "null", "nan"):
            return False
    return bool(val)


def compute_sma_gap_reset(
    arr: np.ndarray,
    period: int,
    gap_before: np.ndarray,
    is_complete: np.ndarray,
) -> np.ndarray:
    """严格实现 close_sma_completed_gap_reset_v1。"""
    n = len(arr)
    out = np.full(n, np.nan, dtype=np.float64)
    if period <= 0 or n == 0:
        return out
    buf: list[float] = []
    running_sum = 0.0
    for i in range(n):
        c = float(arr[i])
        if gap_before[i] or (not is_complete[i]) or (not math.isfinite(c)):
            buf.clear()
            running_sum = 0.0
            continue
        buf.append(c)
        running_sum += c
        if len(buf) > period:
            running_sum -= buf.pop(0)
        if len(buf) == period:
            out[i] = running_sum / period
    return out


def compute_atr14_gap_reset(
    high: np.ndarray,
    low: np.ndarray,
    close: np.ndarray,
    gap_before: np.ndarray,
    is_complete: np.ndarray,
    period: int = 14,
) -> np.ndarray:
    """带缺口重置保护的严格因果 ATR14。"""
    n = len(close)
    tr = np.full(n, np.nan, dtype=np.float64)
    for i in range(n):
        if (not is_complete[i]) or not (
            math.isfinite(high[i]) and math.isfinite(low[i]) and math.isfinite(close[i])
        ):
            continue
        hl = float(high[i] - low[i])
        if i == 0 or gap_before[i] or (not is_complete[i - 1]) or (not math.isfinite(close[i - 1])):
            tr[i] = hl
        else:
            tr[i] = max(hl, abs(float(high[i] - close[i - 1])), abs(float(low[i] - close[i - 1])))
    return compute_sma_gap_reset(tr, period=period, gap_before=gap_before, is_complete=is_complete)


def prepare_kline_arrays(bars: list[dict[str, Any]]) -> dict[str, Any]:
    """将已完成 K 线列表转换为向量化几何与缺口重置均线字典（平移 p0 保证多空镜像零浮点差）。"""
    n = len(bars)
    o = np.array([float(b["open"]) for b in bars], dtype=np.float64)
    h = np.array([float(b["high"]) for b in bars], dtype=np.float64)
    l = np.array([float(b["low"]) for b in bars], dtype=np.float64)
    c = np.array([float(b["close"]) for b in bars], dtype=np.float64)
    gb = np.array([_parse_bool_flag(b.get("gap_before"), False) for b in bars], dtype=bool)
    ic = np.array([_parse_bool_flag(b.get("is_complete"), True) for b in bars], dtype=bool)

    p0 = float(c[0]) if n > 0 else 0.0
    o0 = o - p0
    h0 = h - p0
    l0 = l - p0
    c0 = c - p0

    atr = compute_atr14_gap_reset(h0, l0, c0, gb, ic, period=14)
    mas0: dict[int, np.ndarray] = {}
    for p in MA_PERIODS:
        mas0[p] = compute_sma_gap_reset(c0, period=p, gap_before=gb, is_complete=ic)

    return {
        "n": n,
        "o": o,
        "h": h,
        "l": l,
        "c": c,
        "o0": o0,
        "h0": h0,
        "l0": l0,
        "c0": c0,
        "gb": gb,
        "ic": ic,
        "atr": atr,
        "mas0": mas0,
    }


prepare_goodk_arrays = prepare_kline_arrays


def calc_p_dir(close_p: float, box_low: float, box_high: float, d: int) -> float:
    """方向收盘锁定率 P_dir ∈ [0, 1]，1.0 代表收在箱体方向极值端。"""
    rng = box_high - box_low
    if rng <= 0.0 or not math.isfinite(rng):
        return float("nan")
    return (close_p - box_low) / rng if d == 1 else (box_high - close_p) / rng


def bar_geometry(o: float, h: float, l: float, c: float, d: int) -> dict[str, float]:
    """计算单根完成柱的方向归一化几何量。"""
    rng = h - l
    if rng <= 0.0:
        return {
            "range": 0.0,
            "body_dir": 0.0,
            "body_ratio": 0.0,
            "wick_rev": 0.0,
            "wick_fwd": 0.0,
            "wick_rev_ratio": 0.0,
            "wick_fwd_ratio": 0.0,
            "p_dir": float("nan"),
        }
    body_dir = d * (c - o)
    if d == 1:
        wick_rev = min(o, c) - l
        wick_fwd = h - max(o, c)
    else:
        wick_rev = h - max(o, c)
        wick_fwd = min(o, c) - l
    return {
        "range": rng,
        "body_dir": body_dir,
        "body_ratio": body_dir / rng,
        "wick_rev": wick_rev,
        "wick_fwd": wick_fwd,
        "wick_rev_ratio": wick_rev / rng,
        "wick_fwd_ratio": wick_fwd / rng,
        "p_dir": calc_p_dir(c, l, h, d),
    }


def check_ma_cross_and_turn(
    prep: dict[str, Any],
    t: int,
    start_idx: int,
    d: int,
    periods: Sequence[int] = INTERACT_MA_PERIODS,
) -> dict[str, Any]:
    """计算 K 线/K 组与均线的穿越（`穿越均线`）和零延迟精确拐头（`let_ma_拐头`）。"""
    o0 = prep["o0"]
    c0 = prep["c0"]
    h0 = prep["h0"]
    l0 = prep["l0"]
    gb = prep["gb"]
    mas0 = prep["mas0"]

    o_eff = float(o0[start_idx])
    c_t = float(c0[t])
    box_h = float(np.max(h0[start_idx : t + 1]))
    box_l = float(np.min(l0[start_idx : t + 1]))
    r_box = max(box_h - box_l, 1e-12)

    crossed: list[int] = []
    turned: list[int] = []
    max_pen = 0.0

    for p in periods:
        ma_arr = mas0.get(p)
        if ma_arr is None:
            continue
        ma_t = float(ma_arr[t])
        if math.isfinite(ma_t):
            if d * (o_eff - ma_t) <= 0.0 and d * (c_t - ma_t) > 0.0:
                crossed.append(p)
                pen = d * (c_t - ma_t) / r_box
                if pen > max_pen:
                    max_pen = pen
        if t >= p + 1 and not np.any(gb[t - p : t + 1]):
            c_prev = float(c0[t - 1])
            c_prev_n = float(c0[t - 1 - p])
            c_now_n = float(c0[t - p])
            if all(math.isfinite(x) for x in (c_prev, c_prev_n, c_now_n, c_t)):
                if d * (c_prev - c_prev_n) <= 0.0 and d * (c_t - c_now_n) > 0.0:
                    turned.append(p)

    return {
        "cross_count": len(crossed),
        "turn_count": len(turned),
        "crossed_mas": crossed,
        "turned_mas": turned,
        "max_penetration": max_pen,
    }


def check_ma_environment_any(
    prep: dict[str, Any],
    t: int,
    d: int,
    fast_p: int = 5,
    mid_p: int = 10,
    slow_p: int = 20,
    lookback: int = 3,
    kink_window: int = 8,
) -> tuple[bool, str]:
    """采用 ATR14 归一化的严格镜像对称 MA 模式 1/2/3 判定。"""
    mas0 = prep["mas0"]
    atr = prep["atr"]
    ma_f = mas0[fast_p]
    ma_m = mas0[mid_p]
    ma_s = mas0[slow_p]

    if t < lookback:
        return False, ""
    aj = float(atr[t])
    if not (math.isfinite(aj) and aj > 0.0):
        return False, ""

    def _slope_atr(arr: np.ndarray, idx: int) -> float:
        if idx < lookback:
            return float("nan")
        a_i = float(atr[idx])
        v_now, v_prev = float(arr[idx]), float(arr[idx - lookback])
        if not (math.isfinite(v_now) and math.isfinite(v_prev) and math.isfinite(a_i) and a_i > 0.0):
            return float("nan")
        return d * (v_now - v_prev) / a_i

    def _spread_atr(arr_a: np.ndarray, arr_b: np.ndarray, idx: int) -> float:
        a_i = float(atr[idx])
        va, vb = float(arr_a[idx]), float(arr_b[idx])
        if not (math.isfinite(va) and math.isfinite(vb) and math.isfinite(a_i) and a_i > 0.0):
            return float("nan")
        return d * (va - vb) / a_i

    sf = _slope_atr(ma_f, t)
    sm = _slope_atr(ma_m, t)
    sp_now = _spread_atr(ma_f, ma_m, t)
    sp_prev = _spread_atr(ma_f, ma_m, t - lookback)
    is_m1 = (
        all(math.isfinite(x) for x in (sf, sm, sp_now, sp_prev))
        and sf > 0.0
        and sm > 0.0
        and sp_now > 0.05
        and sp_now > sp_prev
    )
    if is_m1:
        ss = _slope_atr(ma_s, t)
        sp2_now = _spread_atr(ma_m, ma_s, t)
        sp2_prev = _spread_atr(ma_m, ma_s, t - lookback)
        if (
            all(math.isfinite(x) for x in (ss, sp2_now, sp2_prev))
            and ss > 0.0
            and sp2_now > 0.05
            and sp2_now > sp2_prev
        ):
            return True, "mode2"
        return True, "mode1"

    # Mode 3: 趋势中回调恢复
    if t >= kink_window - 1 + lookback:
        ok_order = True
        for idx in range(t - kink_window + 1, t + 1):
            sp_ms = _spread_atr(ma_m, ma_s, idx)
            if (not math.isfinite(sp_ms)) or sp_ms <= 0.0:
                ok_order = False
                break
        if ok_order:
            had_flat = False
            for idx in range(t - kink_window + 1, t):
                sf_i = _slope_atr(ma_f, idx)
                if not math.isfinite(sf_i):
                    had_flat = False
                    break
                if sf_i <= 0.0:
                    had_flat = True
            if had_flat and math.isfinite(sf) and math.isfinite(sm) and sf > 0.0 and sm > 0.0:
                return True, "mode3"

    return False, ""


def _fmt_kma_tag(kma: dict[str, Any]) -> str:
    parts: list[str] = []
    if kma["crossed_mas"]:
        parts.append("穿MA" + "/".join(str(p) for p in kma["crossed_mas"]))
    if kma["turned_mas"]:
        parts.append("拐MA" + "/".join(str(p) for p in kma["turned_mas"]))
    return " ".join(parts)


def _apply_first_confirmation_dicts(signals: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """同方向相邻连续柱触发时仅保留首次确认（first_confirmation）。"""
    if not signals:
        return []
    ordered = sorted(signals, key=lambda s: (int(s["sig_idx"]), int(s["side"])))
    kept: list[dict[str, Any]] = []
    last_bar_by_side: dict[int, int] = {}
    for sig in ordered:
        side = int(sig["side"])
        idx = int(sig["sig_idx"])
        prev = last_bar_by_side.get(side)
        if prev is not None and idx == prev + 1:
            last_bar_by_side[side] = idx
            continue
        kept.append(sig)
        last_bar_by_side[side] = idx
    return kept


def classify_kline_polarity(pattern_side: int, trend_side: int) -> str:
    """结合背景/持仓方向判别中性 K 线形态的好坏极性。

    - 同向 (`pattern_side == trend_side`, 取值 `±1`) -> `"good_k"`（好 K：入场/加仓信号）
    - 反向 (`pattern_side == -trend_side`, 取值 `±1`) -> `"bad_k"`（不好 K / 危险 K：离场/禁追警示）
    - 任一方为 `0` 或无效值 -> `"neutral"`
    """
    if pattern_side in (1, -1) and trend_side in (1, -1):
        return "good_k" if pattern_side == trend_side else "bad_k"
    return "neutral"
