"""预备役观察轨策略：M1_Spoon_v1.1 急跌/急涨快线勺子减速离场与 5K 防追单算子（D-73）。

来源：Run 168 (H-32) 第 1 轮 24 卡复审定版（19/23 = 82.6% good），并在 v1.0 基础上
吸收 ZPJ 对 #10 / #15 / #20 的两条硬边界修正：
  1. 快线自交叉点起的累计顺势净位移 ΔM_f >= 3.0 * ATR(14)（剔除刚起步的中继假信号）；
  2. 连续 2 根 K 线双线剪刀差收拢 sp[j] < sp[j-1] < sp[j-2]（剔除单根折返伪勺）。

观察轨反向验真锚定约定（适配 runner.py 模拟持仓与 app.js 靛蓝标签渲染）：
  - 空头急跌勺底 (trend_side=-1) -> 发出 side=+1（靛蓝点落勺底 K 线下方），止损置于勺底前低外 1 tick：
      若事后真如预期止跌反抽则录得正 R（证明平空 / 5K 禁追空正确）；若破底续跌则录得 -1R（归入中继假衰竭桶复盘）。
  - 多头急涨勺顶 (trend_side=+1) -> 发出 side=-1（靛蓝点落勺顶 K 线上方），止损置于勺顶前高外 1 tick：
      若事后真如预期止涨回落则录得正 R（证明平多 / 5K 禁追多正确）；若突破续涨则录得 -1R。
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

_HERE = Path(__file__).resolve()
_PROJECT_ROOT = _HERE.parents[3]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from e08_backtest import core_v1 as core  # noqa: E402

STRATEGY_ID = "cand_ma_spoon_v1_1"
LABEL = "勺底离场/禁追v1.1"
START_DATE = "2026-11-21"
TIMEFRAMES = ("5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d", "2d")
EXIT_SCHEME = "X-CH3_StepBE"


def _compute_sma(arr: np.ndarray, p: int) -> np.ndarray:
    """Strictly causal SMA via sliding_window_view."""
    n = len(arr)
    out = np.full(n, np.nan, dtype=np.float64)
    if n >= p:
        out[p - 1 :] = sliding_window_view(arr.astype(np.float64), p).mean(axis=1)
    return out


def _compute_atr14(h: np.ndarray, l: np.ndarray, c: np.ndarray) -> np.ndarray:
    """Strictly causal ATR(14) = SMA(TR, 14)."""
    n = len(c)
    tr = np.zeros(n, dtype=np.float64)
    if n == 0:
        return tr
    tr[0] = float(h[0] - l[0])
    if n > 1:
        pc = c[:-1]
        tr[1:] = np.maximum(h[1:] - l[1:], np.maximum(np.abs(h[1:] - pc), np.abs(l[1:] - pc)))
    return _compute_sma(tr, 14)


def _scale_params(p_f: int) -> tuple[int, float, float, int]:
    """Scale-adaptive lookback, peak velocity thresholds, and travel window."""
    if p_f <= 5:
        return 12, 0.42, 0.25, 14
    if p_f <= 10:
        return 16, 0.35, 0.20, 20
    return 28, 0.24, 0.12, 32


def _safe_tick(symbol: str) -> float:
    try:
        return float(core.get_symbol_tick(symbol))
    except KeyError:
        return 1.0


def scan_ma_spoon_v1_1(
    o: np.ndarray,
    h: np.ndarray,
    l: np.ndarray,
    c: np.ndarray,
    tick: float,
    trend_side: int,
    p_f: int = 5,
    p_s: int = 10,
    min_j: int = 0,
    cooldown: int = 5,
    min_atr_ticks: float = 6.0,
) -> list[dict[str, Any]]:
    """Strictly causal & exact mirror-symmetric scanner for M1_Spoon_v1.1."""
    _ = o
    n = len(c)
    if n < max(35, p_s + 25):
        return []

    p0 = float(c[0])
    h0 = h.astype(np.float64) - p0
    l0 = l.astype(np.float64) - p0
    c0 = c.astype(np.float64) - p0

    atr = _compute_atr14(h0, l0, c0)
    mf = _compute_sma(c0, p_f)
    ms = _compute_sma(c0, p_s)

    s = float(trend_side)
    P_ext = h0 if trend_side == 1 else -l0
    P_opp = l0 if trend_side == 1 else -h0
    Mf = s * mf
    Ms = s * ms

    with np.errstate(divide="ignore", invalid="ignore"):
        vf = np.diff(Mf, prepend=np.nan) / atr
        vs = np.diff(Ms, prepend=np.nan) / atr
        sp = (Mf - Ms) / atr

    W, min_pk_vf, min_pk_vs, travel_w = _scale_params(p_f)
    start_j = max(p_s + 20, int(min_j))
    out: list[dict[str, Any]] = []
    last_j = -(10**9)

    for j in range(start_j, n):
        aj = float(atr[j])
        if not (np.isfinite(aj) and aj > 0.0 and np.isfinite(Ms[j]) and np.isfinite(vs[j])):
            continue
        if (aj / max(tick, 1e-12)) < min_atr_ticks:
            continue

        sp_j = float(sp[j])
        # Consecutive 2-bar spread contraction + aligned/just-closing critical zone
        if not (sp_j >= -0.05 and sp[j - 1] > 0.05 and sp_j < sp[j - 1] < sp[j - 2]):
            continue

        vf_j = float(vf[j])
        vs_j = float(vs[j])
        if not (vf_j <= 0.11 and vs_j >= 0.07 and (vs_j - vf_j) >= 0.08):
            continue
        if not (vf_j <= 0.03 or vf_j < float(vf[j - 2])):
            continue

        lo = max(p_s + 5, j - W)
        imp_lo = max(14, lo - 8)
        if not (np.isfinite(vf[lo]) and np.isfinite(sp[lo])):
            continue

        drop_amp_atr = float(np.max(P_ext[lo : j + 1]) - np.min(P_opp[imp_lo : j + 1])) / aj
        if drop_amp_atr < 4.0:
            continue

        pk_vf = float(np.nanmax(vf[lo:j]))
        pk_vs = float(np.nanmax(vs[lo : j + 1]))
        t_sp_max = lo + int(np.nanargmax(sp[lo:j]))
        pk_sp = float(sp[t_sp_max])
        if not (pk_vf >= min_pk_vf and pk_vs >= min_pk_vs and pk_sp >= 1.00 and t_sp_max < j):
            continue
        if not (vf_j <= 0.15 * pk_vf and sp_j <= 0.70 * pk_sp):
            continue

        # Fast-MA net travel since recent cross >= 3.0 ATR
        age = 0
        for k in range(j - 1, max(p_s, j - 40), -1):
            if sp[k] > 0.0:
                age += 1
            else:
                break
        t_cross = max(p_s, j - 1 - age)
        lo_t = max(t_cross, j - travel_w)
        ma_travel = float(np.max(Mf[lo_t : j + 1]) - Mf[lo_t]) / aj
        if ma_travel < 3.0:
            continue

        if j - last_j <= cooldown:
            continue
        last_j = j

        imp_ext_price = float(np.max(h[lo : j + 1]) if trend_side == 1 else np.min(l[lo : j + 1]))
        out.append({
            "j": int(j),
            "trend_side": int(trend_side),
            "ma_travel_atr": round(ma_travel, 2),
            "drop_amp_atr": round(drop_amp_atr, 2),
            "sp_retr_pct": round((1.0 - sp_j / pk_sp) * 100.0, 1),
            "vf_j": round(vf_j, 2),
            "vs_j": round(vs_j, 2),
            "imp_ext_price": imp_ext_price,
        })
    return out


def detect_signals(
    symbol: str,
    tf: str,
    bars: list[dict[str, Any]],
    bars_by_tf: dict[str, list[dict[str, Any]]],
) -> list[dict[str, Any]]:
    """Detect M1_Spoon_v1.1 signals across completed bars (reverse-anchored for D-73 forward tracking)."""
    _ = (tf, bars_by_tf)
    if len(bars) < 35:
        return []

    o = np.array([float(b["open"]) for b in bars], dtype=np.float64)
    h = np.array([float(b["high"]) for b in bars], dtype=np.float64)
    l = np.array([float(b["low"]) for b in bars], dtype=np.float64)
    c = np.array([float(b["close"]) for b in bars], dtype=np.float64)
    tick = _safe_tick(symbol)

    signals: list[dict[str, Any]] = []
    for trend_side in (-1, 1):
        evs = scan_ma_spoon_v1_1(o, h, l, c, tick, trend_side=trend_side, p_f=5, p_s=10, cooldown=5)
        emit_side = -trend_side
        for ev in evs:
            j = int(ev["j"])
            if trend_side == -1:
                sl_price = round(min(float(ev["imp_ext_price"]), float(l[j])) - tick, 6)
                note = (
                    f"空头急跌勺底→平空/5K禁追空(反抽验真) | MA5跌{ev['ma_travel_atr']:.2f}A | "
                    f"张口收{ev['sp_retr_pct']:.0f}% | 破底={sl_price}"
                )
            else:
                sl_price = round(max(float(ev["imp_ext_price"]), float(h[j])) + tick, 6)
                note = (
                    f"多头急涨勺顶→平多/5K禁追多(回落验真) | MA5涨{ev['ma_travel_atr']:.2f}A | "
                    f"张口收{ev['sp_retr_pct']:.0f}% | 破顶={sl_price}"
                )
            signals.append({
                "sig_idx": j,
                "side": emit_side,
                "sl_price": sl_price,
                "note": note,
            })

    signals.sort(key=lambda x: (int(x["sig_idx"]), int(x["side"])))
    return signals
