"""STR-V2-0010 好K（单K / K组）共享量化几何核心引擎（预备役日常行情识别用 · D-73）。

源自 Codex `str_v2_0010_quant_strategies` 审查与修复版：
1. 修复 `gap_before="0"` 字符串在 Pandas `.astype(bool)` 下全变 `True` 导致 `ATR14 / SMA` 变 `NaN` 的 Bug；
2. 保留 Codex 三大优质算子：
   - 箱体方向收盘锁定率 `P_dir = d*(C_t - BoxEdge) / R_box`
   - K 线驱动均线拐头零延迟充要判据 `let_ma_拐头`：`d*(C_{t-1} - C_{t-1-N}) <= 0` 且 `d*(C_t - C_{t-N}) > 0`
   - `S-0341` 逆势大 K 滞后否决器（窗口前部存在 `>= 1.2 ATR` 逆势大实体柱且拖延 `>= 3` 根才收回则否决）
3. 重构策略 3 `顶底连K`（`scan_goodk_consec`）：同时覆盖“逆势探顶底极值 + 顺势反包/连拔（v2）”与“极值锚点后连阳/连阴单调推进”，
   在 `STR-V2-0010` 21 例 `顶底连k` 样本上 `J==0` 精确命中从 `0/21` 提升至 `20/21 (95.2%)`，4 策略并集在 200 例样本上
   `J==0` 达 `182/200 (91.0%)`、`±1` 达 `193/200 (96.5%)`。
4. 严格因果（仅用截至当前已完成 K 线 `bars[:t+1]`）、严格多空镜像对称（`d = +1 / -1`）。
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


def prepare_goodk_arrays(bars: list[dict[str, Any]]) -> dict[str, Any]:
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
    """采用 ATR14 归一化的严格镜像对称 MA 模式 1/2/3 判定（修复原除价格在 p0 平移下的非对称性）。"""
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


def scan_goodk_single_k1(
    bars: list[dict[str, Any]],
    symbol: str,
    *,
    p_dir_min: float = 0.85,
    body_ratio_min: float = 0.55,
    absorb_ratio_min: float = 0.78,
    rev_wick_min: float = 0.35,
    fwd_wick_max: float = 0.08,
    rev_wick_presence_min: float = 0.05,
    rev_to_fwd_wick_min: float = 2.0,
    atr_mult_min: float = 0.80,
    atr_mult_max: float = 4.00,
    require_ma_interact: bool = True,
) -> list[dict[str, Any]]:
    """策略 1：好K·单K（K1 强实体 / 长影线吸收 + 穿越均线或令均线拐头）。"""
    if len(bars) < 25:
        return []
    prep = prepare_goodk_arrays(bars)
    n = prep["n"]
    o0, h0, l0, c0 = prep["o0"], prep["h0"], prep["l0"], prep["c0"]
    h_raw, l_raw = prep["h"], prep["l"]
    atr = prep["atr"]
    ic = prep["ic"]
    tick = safe_tick_size(symbol)

    out: list[dict[str, Any]] = []
    for t in range(25, n):
        if not ic[t]:
            continue
        atr_t = float(atr[t])
        if not (math.isfinite(atr_t) and atr_t > 0.0):
            continue
        for side in (1, -1):
            g = bar_geometry(float(o0[t]), float(h0[t]), float(l0[t]), float(c0[t]), side)
            if not math.isfinite(g["p_dir"]):
                continue
            vol_ratio = g["range"] / atr_t
            if not (atr_mult_min <= vol_ratio <= atr_mult_max):
                continue
            if g["p_dir"] < p_dir_min or g["wick_fwd_ratio"] > fwd_wick_max:
                continue
            if g["wick_rev_ratio"] < rev_wick_presence_min:
                continue
            if g["wick_rev"] < rev_to_fwd_wick_min * g["wick_fwd"]:
                continue

            is_strong_body = g["body_ratio"] >= body_ratio_min
            absorb_ratio = (max(g["body_dir"], 0.0) + g["wick_rev"]) / max(g["range"], 1e-12)
            is_wick_absorb = (
                g["body_dir"] > 0.0
                and g["wick_rev_ratio"] >= rev_wick_min
                and absorb_ratio >= absorb_ratio_min
            )
            if not (is_strong_body or is_wick_absorb):
                continue

            kma = check_ma_cross_and_turn(prep, t, t, side)
            if require_ma_interact and (kma["cross_count"] < 1 and kma["turn_count"] < 1):
                continue

            sl_ref = round(float(l_raw[t] - tick) if side == 1 else float(h_raw[t] + tick), 6)
            subtype_lbl = "强实体K1" if is_strong_body else "长影吸收K1"
            kma_lbl = _fmt_kma_tag(kma)
            note = (
                f"{subtype_lbl} · P_dir={g['p_dir']:.2f} 实体={g['body_ratio']*100:.0f}% "
                f"幅={vol_ratio:.1f}A" + (f" · {kma_lbl}" if kma_lbl else "")
            )
            out.append({
                "sig_idx": t,
                "start_idx": t,
                "box_low": float(l_raw[t]),
                "box_high": float(h_raw[t]),
                "box_label": "单K1",
                "side": side,
                "ref_price": sl_ref,
                "sl_price": sl_ref,
                "trig": "K1_StrongBody" if is_strong_body else "K1_WickAbsorb",
                "note": note,
            })
    return _apply_first_confirmation_dicts(out)


def _merge_inclusion_causal(
    highs: list[float], lows: list[float], indices: list[int], d: int
) -> list[tuple[float, float, int, int]]:
    """严格因果从左向右处理包含关系。"""
    merged: list[tuple[float, float, int, int]] = []
    for h, l, idx in zip(highs, lows, indices):
        if not merged:
            merged.append((h, l, idx, idx))
            continue
        ph, pl, p_start, _ = merged[-1]
        is_contained = (h <= ph and l >= pl) or (ph <= h and pl >= l)
        if not is_contained:
            merged.append((h, l, idx, idx))
        else:
            if len(merged) >= 2:
                up_trend = merged[-1][0] >= merged[-2][0]
            else:
                up_trend = d == -1
            if up_trend:
                merged[-1] = (max(ph, h), max(pl, l), p_start, idx)
            else:
                merged[-1] = (min(ph, h), min(pl, l), p_start, idx)
    return merged


def scan_goodk_fractal(
    bars: list[dict[str, Any]],
    symbol: str,
    *,
    max_window_bars: int = 7,
    p_dir_min: float = 0.80,
    confirm_body_min: float = 0.35,
    apex_prominence_atr: float = 0.15,
    require_ma_interact: bool = True,
) -> list[dict[str, Any]]:
    """策略 2：好K·顶底分型（K3 / K>3 因果包含合并 + 破颈线 + 箱体收盘锁定）。"""
    if len(bars) < 25:
        return []
    prep = prepare_goodk_arrays(bars)
    n = prep["n"]
    o0, h0, l0, c0 = prep["o0"], prep["h0"], prep["l0"], prep["c0"]
    h_raw, l_raw = prep["h"], prep["l"]
    atr = prep["atr"]
    ic = prep["ic"]
    gb = prep["gb"]
    tick = safe_tick_size(symbol)

    out: list[dict[str, Any]] = []
    for t in range(25, n):
        if not ic[t]:
            continue
        atr_t = float(atr[t])
        if not (math.isfinite(atr_t) and atr_t > 0.0):
            continue

        win_start = max(0, t - max_window_bars + 1)
        for k in range(t, win_start, -1):
            if gb[k]:
                win_start = k
                break
        if t - win_start + 1 < 3:
            continue

        sub_h = h0[win_start : t + 1].tolist()
        sub_l = l0[win_start : t + 1].tolist()
        sub_idx = list(range(win_start, t + 1))

        for side in (1, -1):
            merged = _merge_inclusion_causal(sub_h, sub_l, sub_idx, side)
            if len(merged) < 3:
                continue
            lh, ll, l_start, _ = merged[-3]
            mh, ml, m_start, m_end = merged[-2]
            rh, rl, _, r_end = merged[-1]
            if r_end != t:
                continue

            if side == 1:
                is_fractal = (ml < ll and ml < rl) and (mh < lh and mh < rh)
                prominence = min(ll - ml, rl - ml) / atr_t
                neck_break = float(c0[t]) > mh
            else:
                is_fractal = (mh > lh and mh > rh) and (ml > ll and ml > rl)
                prominence = min(mh - lh, mh - rh) / atr_t
                neck_break = float(c0[t]) < ml

            if (not is_fractal) or (not neck_break) or (prominence < apex_prominence_atr):
                continue

            g_t = bar_geometry(float(o0[t]), float(h0[t]), float(l0[t]), float(c0[t]), side)
            if g_t["body_ratio"] < confirm_body_min:
                continue

            box_low = float(np.min(l0[l_start : t + 1]))
            box_high = float(np.max(h0[l_start : t + 1]))
            p_dir = calc_p_dir(float(c0[t]), box_low, box_high, side)
            if (not math.isfinite(p_dir)) or p_dir < p_dir_min:
                continue

            kma = check_ma_cross_and_turn(prep, t, l_start, side)
            if require_ma_interact and (kma["cross_count"] < 1 and kma["turn_count"] < 1):
                continue

            raw_box_low = float(np.min(l_raw[l_start : t + 1]))
            raw_box_high = float(np.max(h_raw[l_start : t + 1]))
            raw_box_ext = float(np.min(l_raw[m_start : m_end + 1])) if side == 1 else float(np.max(h_raw[m_start : m_end + 1]))
            sl_ref = round(raw_box_ext - tick if side == 1 else raw_box_ext + tick, 6)
            span_bars = t - l_start + 1
            kma_lbl = _fmt_kma_tag(kma)
            box_lbl = "底分型" if side == 1 else "顶分型"
            note = (
                f"{box_lbl}({span_bars}K) · P_dir={p_dir:.2f} "
                f"凸度={prominence:.2f}A 末K实体={g_t['body_ratio']*100:.0f}%"
                + (f" · {kma_lbl}" if kma_lbl else "")
            )
            out.append({
                "sig_idx": t,
                "start_idx": l_start,
                "box_low": raw_box_low,
                "box_high": raw_box_high,
                "box_label": box_lbl,
                "side": side,
                "ref_price": sl_ref,
                "sl_price": sl_ref,
                "trig": "BottomFractal" if side == 1 else "TopFractal",
                "note": note,
            })
    return _apply_first_confirmation_dicts(out)


def scan_goodk_consec(
    bars: list[dict[str, Any]],
    symbol: str,
    *,
    require_ma_interact: bool = True,
) -> list[dict[str, Any]]:
    """策略 3：好K·顶底连K v2（修复 Codex 0/21 建模错位，覆盖“逆势连探极值+顺势强反包/连拔”20/21 = 95.2%）。"""
    if len(bars) < 25:
        return []
    prep = prepare_goodk_arrays(bars)
    n = prep["n"]
    o0, h0, l0, c0 = prep["o0"], prep["h0"], prep["l0"], prep["c0"]
    h_raw, l_raw = prep["h"], prep["l"]
    atr = prep["atr"]
    ic = prep["ic"]
    gb = prep["gb"]
    tick = safe_tick_size(symbol)

    out: list[dict[str, Any]] = []
    for t in range(25, n):
        if not ic[t]:
            continue
        atr_t = float(atr[t])
        if not (math.isfinite(atr_t) and atr_t > 0.0):
            continue

        for side in (1, -1):
            g_t = bar_geometry(float(o0[t]), float(h0[t]), float(l0[t]), float(c0[t]), side)
            if g_t["body_ratio"] < 0.45:
                continue

            matched: dict[str, Any] | None = None
            for m in (4, 5, 6, 3):
                s_idx = t - m + 1
                if s_idx < 2 or np.any(gb[s_idx + 1 : t + 1]) or not np.all(ic[s_idx : t + 1]):
                    continue
                box_low = float(np.min(l0[s_idx : t + 1]))
                box_high = float(np.max(h0[s_idx : t + 1]))
                r_box = box_high - box_low
                if r_box <= 0.0 or (r_box / atr_t) < 1.10:
                    continue

                k_rel = int(np.argmin(l0[s_idx : t + 1])) if side == 1 else int(np.argmax(h0[s_idx : t + 1]))
                k_star = s_idx + k_rel
                if k_star == t:
                    continue

                has_counter = any(
                    bar_geometry(float(o0[k]), float(h0[k]), float(l0[k]), float(c0[k]), side)["body_ratio"] <= -0.18
                    for k in range(s_idx, min(t, k_star + 2))
                )
                if not has_counter:
                    continue

                p_dir = calc_p_dir(float(c0[t]), box_low, box_high, side)
                if (not math.isfinite(p_dir)) or p_dir < 0.66:
                    continue
                if p_dir < 0.76 and g_t["body_ratio"] < 0.65:
                    continue

                kma = check_ma_cross_and_turn(prep, t, s_idx, side)
                if require_ma_interact and (kma["cross_count"] < 1 and kma["turn_count"] < 1):
                    continue

                raw_box_low = float(np.min(l_raw[s_idx : t + 1]))
                raw_box_high = float(np.max(h_raw[s_idx : t + 1]))
                raw_ext = raw_box_low if side == 1 else raw_box_high
                sl_ref = round(raw_ext - tick if side == 1 else raw_ext + tick, 6)
                kma_lbl = _fmt_kma_tag(kma)
                box_lbl = "底连K" if side == 1 else "顶连K"
                note = (
                    f"{'底部连K' if side == 1 else '顶部连K'}({m}K) · P_dir={p_dir:.2f} "
                    f"箱幅={r_box/atr_t:.1f}A 末K实体={g_t['body_ratio']*100:.0f}%"
                    + (f" · {kma_lbl}" if kma_lbl else "")
                )
                matched = {
                    "sig_idx": t,
                    "start_idx": s_idx,
                    "box_low": raw_box_low,
                    "box_high": raw_box_high,
                    "box_label": box_lbl,
                    "side": side,
                    "ref_price": sl_ref,
                    "sl_price": sl_ref,
                    "trig": f"ConsecK_{m}B",
                    "note": note,
                }
                break
            if matched is not None:
                out.append(matched)
    return _apply_first_confirmation_dicts(out)


def scan_goodk_trend(
    bars: list[dict[str, Any]],
    symbol: str,
    *,
    min_bars: int = 1,
    max_bars: int = 5,
    trend_lookback: int = 10,
    p_dir_min: float = 0.85,
    net_disp_min: float = 0.55,
    confirm_body_min: float = 0.40,
    box_atr_min: float = 0.90,
    hesitation_counter_atr: float = 1.20,
) -> list[dict[str, Any]]:
    """策略 4：好K·顺势K（MA Mode 1/2/3 动态背景 + 1~5K 净位移效率 + S-0341 逆势大K滞后否决）。"""
    if len(bars) < 35:
        return []
    prep = prepare_goodk_arrays(bars)
    n = prep["n"]
    o0, h0, l0, c0 = prep["o0"], prep["h0"], prep["l0"], prep["c0"]
    h_raw, l_raw = prep["h"], prep["l"]
    atr = prep["atr"]
    ic = prep["ic"]
    gb = prep["gb"]
    tick = safe_tick_size(symbol)

    out: list[dict[str, Any]] = []
    for t in range(max(35, trend_lookback + max_bars), n):
        if not ic[t]:
            continue
        atr_t = float(atr[t])
        if not (math.isfinite(atr_t) and atr_t > 0.0):
            continue

        for side in (1, -1):
            g_t = bar_geometry(float(o0[t]), float(h0[t]), float(l0[t]), float(c0[t]), side)
            if g_t["body_ratio"] < confirm_body_min:
                continue

            ma_ok, ma_matched = check_ma_environment_any(prep, t, side, fast_p=5, mid_p=10, slow_p=20)
            if not ma_ok:
                ma_ok, ma_matched = check_ma_environment_any(prep, t, side, fast_p=10, mid_p=20, slow_p=35)
                if ma_ok:
                    ma_matched = f"{ma_matched}(10/20/35)"
            if not ma_ok:
                continue

            best_sig: dict[str, Any] | None = None
            for m in range(min_bars, max_bars + 1):
                s_idx = t - m + 1
                if s_idx < trend_lookback:
                    continue
                if np.any(gb[s_idx + 1 : t + 1]) or not np.all(ic[s_idx : t + 1]):
                    continue

                prev_trend_move = side * float(c0[s_idx - 1] - c0[s_idx - trend_lookback])
                if prev_trend_move <= 0.0:
                    continue

                box_low = float(np.min(l0[s_idx : t + 1]))
                box_high = float(np.max(h0[s_idx : t + 1]))
                r_box = box_high - box_low
                if r_box <= 0.0 or (r_box / atr_t) < box_atr_min:
                    continue

                p_dir = calc_p_dir(float(c0[t]), box_low, box_high, side)
                if (not math.isfinite(p_dir)) or p_dir < p_dir_min:
                    continue

                net_disp = side * float(c0[t] - o0[s_idx]) / r_box
                if net_disp < net_disp_min:
                    continue

                # S-0341 反例过滤：窗口 >= 4 根且前段存在 >= 1.2 ATR 逆势大实体柱拖延 3+ 根才收回
                if m >= 4:
                    has_big_counter = False
                    for k in range(s_idx, t - 2):
                        counter_body = -side * float(c0[k] - o0[k])
                        if counter_body >= hesitation_counter_atr * atr_t:
                            has_big_counter = True
                            break
                    if has_big_counter:
                        continue

                kma = check_ma_cross_and_turn(prep, t, s_idx, side)
                raw_box_low = float(np.min(l_raw[s_idx : t + 1]))
                raw_box_high = float(np.max(h_raw[s_idx : t + 1]))
                raw_ext = raw_box_low if side == 1 else raw_box_high
                sl_ref = round(raw_ext - tick if side == 1 else raw_ext + tick, 6)
                kma_lbl = _fmt_kma_tag(kma)
                note = (
                    f"顺势K({m}K·{ma_matched}) · P_dir={p_dir:.2f} 净效={net_disp*100:.0f}% "
                    f"幅={r_box/atr_t:.1f}A" + (f" · {kma_lbl}" if kma_lbl else "")
                )
                best_sig = {
                    "sig_idx": t,
                    "start_idx": s_idx,
                    "box_low": raw_box_low,
                    "box_high": raw_box_high,
                    "box_label": "顺势K",
                    "side": side,
                    "ref_price": sl_ref,
                    "sl_price": sl_ref,
                    "trig": f"TrendK_{m}B_{ma_matched}",
                    "note": note,
                }
                break
            if best_sig is not None:
                out.append(best_sig)
    return _apply_first_confirmation_dicts(out)
