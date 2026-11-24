"""预备役离场警示插件：TS_MA5_Exhaust（极致斜率深回调二次冲极值 MA5 退窗失速）。

源自 Run 167（12 份 STR-V2-0013 Turtle-Soup 离场样本 12/12 命中，第 1 轮 24 卡盲审 23/24 good）：
1. 第一波连续大主推（>= 2.8 ATR）并将 MA3/MA5/MA10 拉成极致斜率与深扇面；
2. 从第一波极值回调且幅度不小（>= 1.15 ATR、占第一波 25%~65%，收盘侵入 MA3/MA5）；
3. 二次再冲测试第一波极值（[-0.50, +1.10] ATR）但因 SMA5 退窗锚点效应，MA5 斜率显著衰减且张口收缩；
4. 决策 K 收盘未大幅击穿 MA10（>= -0.25 ATR），且命中受阻回吐 T1_Reject 或走平失速 T2_MA5Flat；
5. 同波首次触发锁（one-shot per t1 wave + 3 根冷却），消除顶部走完后的滞后重报（如 Run 167 #13）。
"""
from __future__ import annotations

import math
from typing import Any

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

from e08_backtest import core_v1 as core

STRATEGY_ID = "exit_ts_ma5_exhaust_v1"
LABEL = "TS极陡MA5失速离场"
START_DATE = "2026-11-21"
TIMEFRAMES = ("5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d", "2d")
EXIT_SCHEME = "EXIT_ALERT"


def _safe_tick_size(symbol: str) -> float:
    try:
        return float(core.get_symbol_tick(symbol))
    except KeyError:
        return 1.0


def _compute_sma(arr: np.ndarray, p: int) -> np.ndarray:
    n = len(arr)
    out = np.full(n, np.nan, dtype=np.float64)
    if n >= p:
        out[p - 1 :] = sliding_window_view(arr.astype(np.float64), p).mean(axis=1)
    return out


def _compute_atr14(h: np.ndarray, l: np.ndarray, c: np.ndarray) -> np.ndarray:
    n = len(c)
    tr = np.zeros(n, dtype=np.float64)
    if n == 0:
        return tr
    tr[0] = float(h[0] - l[0])
    if n > 1:
        pc = c[:-1]
        tr[1:] = np.maximum(h[1:] - l[1:], np.maximum(np.abs(h[1:] - pc), np.abs(l[1:] - pc)))
    return _compute_sma(tr, 14)


def scan_ts_ma5_exhaust_causal(
    o: np.ndarray,
    h: np.ndarray,
    l: np.ndarray,
    c: np.ndarray,
    tick: float,
    side: int,
    *,
    min_atr_ticks: float = 6.0,
) -> list[dict[str, Any]]:
    """Strictly causal single-side scanner with one-shot-per-t1-wave lock."""
    n = len(c)
    if n < 35:
        return []

    p0 = float(c[0])
    o0 = o - p0
    h0 = h - p0
    l0 = l - p0
    c0 = c - p0

    atr_arr = _compute_atr14(h0, l0, c0)
    m3_arr = _compute_sma(c0, 3)
    m5_arr = _compute_sma(c0, 5)
    m10_arr = _compute_sma(c0, 10)
    m20_arr = _compute_sma(c0, 20)

    s = float(side)
    p_ext = (h0 if side == 1 else -l0).tolist()
    p_opp = (l0 if side == 1 else -h0).tolist()
    p_c = (s * c0).tolist()
    p_o = (s * o0).tolist()
    m3 = (s * m3_arr).tolist()
    m5 = (s * m5_arr).tolist()
    m10 = (s * m10_arr).tolist()
    m20 = (s * m20_arr).tolist()

    safe_atr = np.where(atr_arr > 0.0, atr_arr, np.nan)
    with np.errstate(divide="ignore", invalid="ignore"):
        v3 = (np.diff(s * m3_arr, prepend=np.nan) / safe_atr).tolist()
        v5 = (np.diff(s * m5_arr, prepend=np.nan) / safe_atr).tolist()
        v10 = (np.diff(s * m10_arr, prepend=np.nan) / safe_atr).tolist()
        sp5_10 = ((s * (m5_arr - m10_arr)) / safe_atr).tolist()
        sp5_20 = ((s * (m5_arr - m20_arr)) / safe_atr).tolist()

    atr = atr_arr.tolist()
    h_raw = h.tolist()
    l_raw = l.tolist()
    h0_l = h0.tolist()
    l0_l = l0.tolist()
    c0_l = c0.tolist()

    out: list[dict[str, Any]] = []
    seen_t1: set[int] = set()
    last_fired_j = -10**9

    for j in range(30, n):
        if j - last_fired_j <= 3:
            continue
        aj = atr[j]
        if not (math.isfinite(aj) and aj > 0.0):
            continue
        if tick > 0.0 and (aj / tick) < min_atr_ticks:
            continue
        m10_j = m10[j]
        m20_j = m20[j]
        if not (math.isfinite(m20_j) and math.isfinite(v10[j]) and m10_j > m20_j):
            continue
        # Guard against post-collapse lagging triggers well behind MA10 (fixes Run 167 #13)
        if (p_c[j] - m10_j) / aj < -0.25:
            continue

        matched: dict[str, Any] | None = None
        for t1 in range(j - 9, j - 1):
            if t1 in seen_t1:
                continue
            w1_lo = 20 if t1 - 8 < 20 else t1 - 8
            w1_hi = t1 + 1
            if w1_lo > w1_hi:
                continue
            if not (math.isfinite(v10[w1_lo]) and math.isfinite(sp5_20[w1_lo])):
                continue

            # Peak extreme guard at t1
            ext_t1 = p_ext[t1]
            pk_lo = 14 if t1 - 3 < 14 else t1 - 3
            if ext_t1 < max(p_ext[pk_lo : t1 + 1]):
                continue

            pk_v3_w1 = max(v3[w1_lo : w1_hi + 1])
            if pk_v3_w1 < 0.60:
                continue
            pk_v5_w1 = max(v5[w1_lo : w1_hi + 1])
            if pk_v5_w1 < 0.45:
                continue
            pk_v10_w1 = max(v10[w1_lo : w1_hi + 1])
            if pk_v10_w1 < 0.33:
                continue
            pk_sp5_20 = max(sp5_20[w1_lo:j])
            if pk_sp5_20 < 1.85:
                continue

            w1_s_lo = 14 if t1 - 10 < 14 else t1 - 10
            w1_amp = ext_t1 - min(p_opp[w1_s_lo : t1 + 1])
            w1_amp_atr = w1_amp / aj
            if w1_amp_atr < 2.8:
                continue

            pk_sp5_10 = max(sp5_10[w1_lo : t1 + 3])
            sp5_10_j = sp5_10[j]
            if sp5_10_j >= pk_sp5_10:
                continue

            for t_pb in range(t1 + 1, j):
                pb_ext_diff = ext_t1 - p_opp[t_pb]
                pb_amp_ext = pb_ext_diff / aj
                if pb_amp_ext < 1.15:
                    continue
                pb_amp_c = (ext_t1 - p_c[t_pb]) / aj
                if pb_amp_c < 1.0:
                    continue
                pb_ratio = pb_ext_diff / (w1_amp if w1_amp > 1e-12 else 1e-12)
                if not (0.25 <= pb_ratio <= 0.65):
                    continue

                c_behind_ma5 = (m5[t_pb] - p_c[t_pb]) / aj
                opp_body = (p_o[t_pb] - p_c[t_pb]) / aj
                if not (c_behind_ma5 >= -0.05 or (opp_body >= 1.0 and (m3[t_pb] - p_c[t_pb]) / aj >= -0.35)):
                    continue

                t2_lo = t_pb + 1 if t_pb + 1 > j - 2 else j - 2
                best_ext = p_ext[t2_lo]
                t2 = t2_lo
                for k in range(t2_lo + 1, j + 1):
                    if p_ext[k] > best_ext:
                        best_ext = p_ext[k]
                        t2 = k

                w2_push_atr = (best_ext - p_c[t_pb]) / aj
                if w2_push_atr < 1.0:
                    continue

                dp_ext_atr = (best_ext - ext_t1) / aj
                if not (-0.50 <= dp_ext_atr <= 1.10):
                    continue

                v5_w2 = max(v5[t2_lo : j + 1])
                rv5 = v5_w2 / (pk_v5_w1 if pk_v5_w1 > 1e-12 else 1e-12)
                if rv5 > 0.78:
                    continue

                rej_atr = (best_ext - p_c[j]) / aj
                rng_j = h0_l[j] - l0_l[j]
                if rng_j < 1e-12:
                    rng_j = 1e-12
                c_pos_j = (c0_l[j] - l0_l[j]) / rng_j if side == 1 else (h0_l[j] - c0_l[j]) / rng_j

                trig1 = rej_atr >= 0.40 and c_pos_j <= 0.55
                trig2 = (
                    rv5 <= 0.20
                    and sp5_10_j <= 0.20
                    and dp_ext_atr <= 0.05
                    and (p_c[j] - p_c[j - 1]) / aj > 0.0
                )
                if not (trig1 or trig2):
                    continue

                trig = "T1_Reject" if trig1 else "T2_MA5Flat"
                ref_price = float(h_raw[t2] if side == 1 else l_raw[t2])
                matched = {
                    "sig_idx": j,
                    "side": side,
                    "ref_price": ref_price,
                    "sl_price": ref_price,
                    "trig": trig,
                    "t1": t1,
                    "note": f"{trig} · W1={w1_amp_atr:.1f}A PB={pb_ratio*100:.0f}% rv5={rv5:.2f}",
                }
                break

            if matched is not None:
                seen_t1.add(t1)
                last_fired_j = j
                out.append(matched)
                break

    return out


def detect_signals(
    symbol: str,
    tf: str,
    bars: list[dict[str, Any]],
    bars_by_tf: dict[str, list[dict[str, Any]]],
) -> list[dict[str, Any]]:
    _ = (tf, bars_by_tf)
    if len(bars) < 35:
        return []
    tick = _safe_tick_size(symbol)
    o = np.array([float(b["open"]) for b in bars], dtype=np.float64)
    h = np.array([float(b["high"]) for b in bars], dtype=np.float64)
    l = np.array([float(b["low"]) for b in bars], dtype=np.float64)
    c = np.array([float(b["close"]) for b in bars], dtype=np.float64)

    hits: list[dict[str, Any]] = []
    for side in (1, -1):
        hits.extend(scan_ts_ma5_exhaust_causal(o, h, l, c, tick, side))
    hits.sort(key=lambda x: (int(x["sig_idx"]), -int(x["side"])))
    return hits
