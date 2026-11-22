#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Run 171 (explore · strictly D-59 / D-73 Stage-1 zero-P&L pure-SMA geometric recognition · Round 4):
  - Upgrades F3_PureSMA_v2 into F3_DuckHead_v3 (M1_DuckHead4Stage_SMA): 100% Pure-SMA, ZERO-EMA,
    ZERO-MAGIC-FLOAT 4-stage Old Duck Head (老鸭头: 1-1 -> 1-2 -> 2 -> 3) operator.
  - Incorporates the exact Fast-Mid, Mid-Slow, Time-Ratio, and 5-10-20-35 dynamics discovered from
    the 12 target samples + ZPJ's Run 166 Round-1 20-card blind review feedback:
      1. Stage 1 & 2 Duration + Time-Ratio Law:
         3 <= s1_len <= f + u2, 2 <= s2_len <= f, s1_len <= (u1 + u2 - 1) * s2_len, 2 * s2_len <= 3 * s1_len.
      2. Stage 1 Single Smooth Fast-Velocity Arch & 4-Line Lead-Lag:
         3 * max_post_reb <= pk_vf_s1, argmax(g_u2f_s1) < len(g_u2f_s1) - 1 (MA5 peaks before t_pk),
         and short shallow-S terminal rounding: 2 * dg_s1_atr[-1] <= pk_dg_s1_atr (kills #18 SHFE.br 240m
         and rescues STR-V2-0012/S-0060 & S-0641 from premature -2 bar to exact J==0!).
      3. Stage 2 Single-Valley S-Curve & Extended Shallow-S Anti-Parallel Law:
         neg_runs < 2 (no W-shaped double negative dip), and if not is_bent_s and s2_len > u1:
         3 * min_vf_s2 <= pk_vf_s1 and all(dg < 0 for dg in dg_pre).
      4. Stage 3 Cross/Extended/PinBar 4-Line Resonance:
         (if g_fm <= 0: vf > 0), (if s2_len > u1: vu1 > 0 and vu2 > 0),
         (if u2 < f and gu2f < 0: vu2 > vu2_prev or vu2 >= vf), and T3_PinBar requires vf > vf_prev.
  - Compares 3 zero-magic variants:
      M1_Coupled4Line_SMA ('DuckHeadSens'), M2_StrictRoundAll_SMA ('StrictBentOnly'), M3_Secant4Line_SMA ('AllowLongShallow').
  - Performs full bar-by-bar trajectory breakdown on all 12 samples, full audit on Run 166 (20),
    Run 165 (12), and R1~R5 (47), scans Design_2025_2026 (15x9, zero P&L), and exports Round-2 queue.
"""
from __future__ import annotations

import ast
import datetime as dt
import hashlib
import json
import random
import statistics
import subprocess
import sys
import time
import warnings
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

warnings.filterwarnings("ignore", category=RuntimeWarning)

RUN_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = RUN_DIR.parent.parent.parent
RESEARCH_UI_DIR = PROJECT_ROOT / "research-ui"
LIVE_MONITOR_DIR = PROJECT_ROOT / "live_monitor"
STRAT_V2_ROOT = PROJECT_ROOT / "strategy-research-v2"
MR_DIR = STRAT_V2_ROOT / "MR-模型复盘"
QUEUES_DIR = MR_DIR / "research_queues"

for _p in (PROJECT_ROOT, RESEARCH_UI_DIR, LIVE_MONITOR_DIR, MR_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import data_adapter  # noqa: E402
import model_review as mr  # noqa: E402
import sample_intake as si  # noqa: E402
import shadow_strategy_ledger as ssl  # noqa: E402
from e08_backtest import core_v1 as core  # noqa: E402
from live_monitor.dynamic_blocks import v4_engine  # noqa: E402
from live_monitor.incubator.runner import _strict_close_ts  # noqa: E402

TZ_SH = dt.timezone(dt.timedelta(hours=8))
DATA_CUTOFF = "2026-11-20T02:00:00+08:00"
CUTOFF_TS = int(core.epoch_shanghai_wall_clock(DATA_CUTOFF))
DESIGN_START = "2025-01-01T00:00:00+08:00"
DESIGN_START_TS = int(core.epoch_shanghai_wall_clock(DESIGN_START))

TFS: Tuple[str, ...] = ("5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d", "2d")
PRIMARY_TRIAD: Tuple[int, int, int] = (10, 20, 35)
DIAG_TRIADS: Tuple[Tuple[int, int, int], ...] = ((5, 10, 20), (10, 20, 35), (20, 35, 60))

UNIVERSE_15: Tuple[str, ...] = tuple(f"KQ.i@{code}" for code, _, _ in core.UNIVERSE_INSTRUMENTS)
ROOT_TO_NAME: Dict[str, str] = {code: name for code, name, _ in core.UNIVERSE_INSTRUMENTS}

QUEUE_ID = "run171_f3_duckhead_ma102035_r4"
QUEUE_TITLE = "Run171 MA(5,10,20,35)老鸭头快线敏感与慢线弧度纯SMA零魔数F3_v4第4轮看图"
QUEUE_PATH = QUEUES_DIR / f"{QUEUE_ID}.json"

TARGET_9_SAMPLES: Tuple[Tuple[str, Optional[int], str], ...] = (
    ("STR-V2-0012/S-0584", None, "碳酸锂指数 s60m 多 · 标准老鸭头(1-1快拉+1-2慢拉+2回调+3三线加速)"),
    ("STR-V2-0012/S-0622", None, "纸浆2701 3m 多 · 深回穿中线老鸭头+MA20弯曲加速"),
    ("STR-V2-0012/S-0628", None, "MT4原油 3m 空 · 紧凑老鸭头(MA5穿MA10+MA3x5顺叉+PinBar)"),
    ("STR-V2-0012/S-0623", None, "中证1000指数 120m 空 · 老鸭头(MA5穿MA10+MA3x5顺叉+PinBar)"),
    ("STR-V2-0012/S-0624", None, "中证1000指数 2d 空 · 2d老鸭头(MA5穿MA10+三线同步加速)"),
    ("STR-V2-0012/S-0476", 1779321600, "烧碱701 2d 空 · 次新2d老鸭头(1-1/1-2拉开+2回调等慢线+3加速)"),
    ("STR-V2-0012/S-0388", None, "菜油701 s60m 空 · 标准老鸭头(1-1快拉+1-2慢拉+2回调+3三线加速)"),
    ("STR-V2-0012/S-0060", 1791763200, "纯碱701 1d 空 · 日线老鸭头(2阶段等待MA20穿MA35后在10-12三线加速)"),
    ("STR-V2-0012/S-0393", 1791450000, "中证1000指数 60m 空 · 标准老鸭头(09-24~10-08 09:00四线共振张嘴)"),
)

CROSS_SCALE_SAMPLES: Tuple[Tuple[str, Tuple[int, int, int], Optional[int], str], ...] = (
    ("STR-V2-0012/S-0607", (5, 10, 20), None, "焦煤指数 15m 多 · MA5-10-20 紧凑老鸭头(MA3穿MA5+三线加速)"),
    ("STR-V2-0012/S-0005", (5, 10, 20), None, "碳酸锂指数 240m 多 · MA5-10-20 弯谷老鸭头起爆"),
    ("STR-V2-0012/S-0639", (35, 50, 60), None, "烧碱指数 s60m 空 · MA35-50-60 大周期老鸭头(MA10穿MA20)"),
    ("STR-V2-0012/S-0604", (60, 120, 168), 1793232000, "蓝科高新601798 1d 空 · MA60-120-168 长周期老鸭头(MA35穿MA60+MA120稳速微加速)"),
    ("STR-V2-0012/S-0648", (10, 20, 35), 1792540800, "蓝科高新601798 8d 空 · 8d跨周期同源MA10-20-35老鸭头(05-07~08-28~10-21)"),
)

EXTRA_RESCUED_SAMPLES: Tuple[Tuple[str, str], ...] = (
    ("STR-V2-0012/S-0641", "纯碱701 1d 空 · S-0060同事件物理复本精确命中2026-10-12"),
    ("STR-V2-0012/S-0625", "中证1000指数 120m 空 · 浅回调样本(min_g5_10=+0.43>0，按ZPJ指示划入浅回调专题另研)"),
    ("STR-V2-0012/S-0638", "碳酸锂指数 15m 多 · 极浅回调样本(ret=4.0%, min_g5_10=+0.14>0，划入浅回调专题另研)"),
)

VANGUARD_MAP: Dict[int, Tuple[int, int]] = {
    5: (3, 5),
    10: (3, 5),
    20: (5, 10),
    35: (10, 20),
    60: (20, 35),
}


# =====================================================================
# 100% Pure-SMA Causal Primitives (ZERO EMA, ZERO Magic Float Constants)
# =====================================================================
def compute_sma(arr: np.ndarray, p: int) -> np.ndarray:
    """Strictly causal Simple Moving Average (exact window mean without cumsum cancellation)."""
    n = len(arr)
    out = np.full(n, np.nan, dtype=np.float64)
    if n < p:
        return out
    out[p - 1 :] = sliding_window_view(arr.astype(np.float64), p).mean(axis=1)
    return out


def compute_atr(h: np.ndarray, l: np.ndarray, c: np.ndarray, p: int = 14) -> np.ndarray:
    """Strictly causal Average True Range(14)."""
    n = len(c)
    tr = np.zeros(n, dtype=np.float64)
    if n == 0:
        return tr
    tr[0] = float(h[0] - l[0])
    for i in range(1, n):
        tr[i] = max(float(h[i] - l[i]), abs(float(h[i] - c[i - 1])), abs(float(l[i] - c[i - 1])))
    out = np.full(n, np.nan, dtype=np.float64)
    if n < p:
        return out
    out[p - 1] = float(np.mean(tr[:p]))
    for i in range(p, n):
        out[i] = (out[i - 1] * float(p - 1) + tr[i]) / float(p)
    return out


def quad_b2(y: np.ndarray) -> float:
    """Closed-form orthogonal quadratic curvature b2 of y on centered time index."""
    n = len(y)
    if n < 3:
        return 0.0
    x = np.arange(n, dtype=np.float64) - float(n - 1) / 2.0
    x2 = x * x
    dx2 = x2 - float(np.mean(x2))
    denom = float(np.dot(dx2, dx2))
    if denom <= 0.0:
        return 0.0
    return float(np.dot(dx2, y - float(np.mean(y)))) / denom


def scan_f3_pure_sma(
    o: np.ndarray,
    h: np.ndarray,
    l: np.ndarray,
    c: np.ndarray,
    tick: float,
    side: int,
    triad: Tuple[int, int, int] = (10, 20, 35),
    variant: str = "DuckHeadSens",
    min_j: int = 0,
    pack: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    """
    Universal 100% Pure-SMA, Zero-Magic-Float 4-Line 3-Stage Onset Operator F3_PureSMA_v2(f, m, s).
    Uses ONLY SMA periods (u1, u2, f, m, s), ATR(14), integers, and float literals in {0.0, 1.0, 2.0, 3.0}.
    Variants:
      - 'DuckHeadSens'        (M1): Fixed-scale b2_m >= 0 + conditional Rule 1C (short shallow-S rounding)
      - 'StrictBentOnly' (M2): Unconditional Rule 1C terminal rounding on all waves
      - 'AllowLongShallow'         (M3): Discrete 3-bar secant slope preservation (no polynomial fit)
    """
    f, m, s = triad
    u1, u2 = VANGUARD_MAP.get(f, (3, 5))
    sec_step = 3
    n = len(c)
    if n < s + 2:
        return []

    p0 = float(c[0])
    o0, h0, l0, c0 = o - p0, h - p0, l - p0, c - p0

    if pack is None:
        periods = tuple(sorted({u1, u2, f, m, s}))
        sma_dict = {p: compute_sma(c0, p) for p in periods}
        atr = compute_atr(h0, l0, c0, 14)
    else:
        assert pack["p0"] == p0, f"Causal p0 origin mismatch: {pack['p0']} vs {p0}"
        sma_dict = pack["sma"]
        atr = pack["atr"]

    o, h, l, c = o0, h0, l0, c0

    m_u1 = sma_dict[u1]
    m_u2 = sma_dict[u2]
    mf = sma_dict[f]
    mm = sma_dict[m]
    ms = sma_dict[s]

    def _v1(p_len: int, idx: int) -> float:
        return side * (float(c[idx]) - float(c[idx - p_len])) / float(p_len)

    def _vk(p_len: int, idx: int, st: int) -> float:
        return (
            side
            * (
                float(np.sum(c[idx - st + 1 : idx + 1]))
                - float(np.sum(c[idx - p_len - st + 1 : idx - p_len + 1]))
            )
            / float(p_len)
        )

    out: List[Dict[str, Any]] = []
    active = False
    fired = False
    t0 = -1
    t_pk = -1
    t_vpk = -1
    pk_g = 0.0
    pk_g_atr = 0.0
    pk_vf = 0.0
    s1_pothole = False
    s2_started = False
    s2_broken = False
    s2_vm_neg_streak = 0
    shrink_bars = 0
    micro_pb_after_vpk = False
    saw_real_pb = False
    pb_ext_signed = float("inf")

    for j in range(m + 1, n):
        aj = float(atr[j])
        if not (
            np.isfinite(aj)
            and aj > 0.0
            and np.isfinite(mf[j])
            and np.isfinite(mm[j])
            and np.isfinite(mf[j - 1])
            and np.isfinite(mm[j - 1])
        ):
            active = False
            continue

        g_fm = side * (float(mf[j]) - float(mm[j]))
        g_fm_prev = side * (float(mf[j - 1]) - float(mm[j - 1]))
        vf = _v1(f, j)
        vf_prev = _v1(f, j - 1) if np.isfinite(mf[j - 2]) else vf
        vm = _v1(m, j)
        vm_prev = _v1(m, j - 1) if np.isfinite(mm[j - 2]) else vm
        vu1 = _v1(u1, j)
        vu2 = _v1(u2, j)
        vu2_prev = _v1(u2, j - 1) if j >= u2 + 1 else vu2
        gu12 = side * (float(m_u1[j]) - float(m_u2[j]))
        gu12_prev = side * (float(m_u1[j - 1]) - float(m_u2[j - 1]))
        gu12_prev2 = side * (float(m_u1[j - 2]) - float(m_u2[j - 2])) if np.isfinite(m_u2[j - 2]) else gu12_prev
        gu2f = side * (float(m_u2[j]) - float(mf[j]))
        body = side * (float(c[j]) - float(o[j]))
        adv_ext_signed = side * (float(l[j]) if side == 1 else float(h[j]))

        if not active:
            if g_fm > 0.0 and g_fm_prev <= 0.0:
                if not (
                    np.isfinite(mf[j - 2])
                    and np.isfinite(mm[j - 2])
                    and abs(float(mf[j - 1]) - float(mm[j - 1])) > 0.0
                ):
                    continue
                active = True
                fired = False
                t0 = j
                t_pk = j
                t_vpk = j
                pk_g = g_fm
                pk_g_atr = g_fm / aj
                pk_vf = max(0.0, vf)
                s1_pothole = False
                s2_started = False
                s2_broken = False
                s2_vm_neg_streak = 0
                shrink_bars = 0
                micro_pb_after_vpk = False
                saw_real_pb = False
                pb_ext_signed = adv_ext_signed
            continue

        if fired:
            if g_fm <= 0.0:
                active = False
            continue

        if pk_g_atr < 1.0 and saw_real_pb and g_fm > 0.0 and vf > 0.0 and vf_prev <= 0.0:
            t0 = j
            t_pk = j
            t_vpk = j
            pk_g = g_fm
            pk_g_atr = g_fm / aj
            pk_vf = max(0.0, vf)
            s1_pothole = False
            s2_started = False
            s2_broken = False
            s2_vm_neg_streak = 0
            shrink_bars = 0
            micro_pb_after_vpk = False
            saw_real_pb = False
            pb_ext_signed = adv_ext_signed
            continue

        is_micro_pb = (
            vu1 <= 0.0
            or vu2 <= 0.0
            or (u1 < u2 and gu12 <= 0.0)
            or (u2 < f and gu2f <= 0.0)
            or (body < 0.0 and vu1 < vu2)
        )

        # Stage-1 expanding gap vs Wave-2 guard
        if g_fm > pk_g and not (s2_started and g_fm_prev <= 0.0):
            if saw_real_pb:
                s2_broken = True
            else:
                if vf <= 0.0 and j > t0:
                    s1_pothole = True
                t_pk = j
                pk_g = g_fm
                pk_g_atr = g_fm / aj
                if vf >= pk_vf:
                    pk_vf = vf
                    t_vpk = j
                    micro_pb_after_vpk = False
                    pb_ext_signed = adv_ext_signed
                else:
                    if is_micro_pb:
                        micro_pb_after_vpk = True
                    pb_ext_signed = min(pb_ext_signed, adv_ext_signed)
                s2_started = False
                s2_vm_neg_streak = 0
                shrink_bars = 0
                continue

        # Stage-2 pullback tracking
        s2_started = True
        pb_ext_signed = min(pb_ext_signed, adv_ext_signed)
        if g_fm < g_fm_prev:
            shrink_bars += 1
        if is_micro_pb:
            micro_pb_after_vpk = True
        if shrink_bars >= 2 or vf <= 0.0:
            saw_real_pb = True

        # Survival bounds: symmetric boundary & slow-line floor & mid-line continuity
        if g_fm <= -pk_g:
            active = False
            continue
        if np.isfinite(ms[j]) and side * (float(mf[j]) - float(ms[j])) <= 0.0:
            if s2_started and pk_g_atr >= 1.0:
                active = False
            continue
        if vm <= 0.0:
            s2_vm_neg_streak += 1
            if s2_vm_neg_streak >= 2:
                s2_broken = True
        else:
            s2_vm_neg_streak = 0

        # Stage 1 & Stage 2 Duration + Time-Ratio Law
        s1_len = t_pk - t0
        s2_len = j - t_pk
        age = j - t0
        if age > s or s1_len > (f + u2) or s2_len > f or s2_broken:
            if g_fm <= 0.0:
                active = False
            continue
        if s1_len > (u1 + u2 - 1) * s2_len or (2 * s2_len > 3 * s1_len):
            continue

        if not (np.isfinite(ms[j]) and np.isfinite(ms[j - 1])):
            continue

        # GATE 1: Stage 1-1 (Fast Separation) & Stage 1-2 (Decelerated Continued Separation)
        if s1_len < sec_step or s2_len < 2 or s1_pothole:
            continue
        if pk_g_atr < 1.0 or (f <= 35 and pk_g_atr > 3.0):
            continue

        # Rule 1D (5-10-20-35 4-Line Lead-Lag): MA_u2 vs MA_f gap peaks strictly before t_pk
        g_u2f_s1 = [side * (float(m_u2[k]) - float(mf[k])) for k in range(t0, t_pk + 1)]
        idx_pk_u2f = int(np.argmax(g_u2f_s1))
        t_pk5_lead = (len(g_u2f_s1) - 1) - idx_pk_u2f
        if t_pk5_lead < 1:
            continue

        # Rule 1B (Stage-1 Single Smooth Fast-Velocity Arch): 3.0 * max_post_reb <= pk_vf_s1
        vf_s1 = [_v1(f, k) for k in range(t0, t_pk + 1)]
        vm_s1 = [_v1(m, k) for k in range(t0, t_pk + 1)]
        dg_s1 = [vf_s1[idx] - vm_s1[idx] for idx in range(len(vf_s1))]
        pk_vf_s1 = max(vf_s1)
        iv_pk = int(np.argmax(vf_s1))
        rmin_post = vf_s1[iv_pk]
        max_post_reb = 0.0
        for val_vf in vf_s1[iv_pk + 1 :]:
            if val_vf < rmin_post:
                rmin_post = val_vf
            elif val_vf - rmin_post > max_post_reb:
                max_post_reb = val_vf - rmin_post
        if 3.0 * max_post_reb > pk_vf_s1:
            continue

        # ATR-normalized dg_s1 for Rule 1C terminal rounding
        dg_s1_atr = [dg_s1[idx] / float(atr[t0 + idx]) for idx in range(len(dg_s1))]
        pk_dg_s1_atr = max(dg_s1_atr)

        dm_s1 = side * (float(mm[t_pk]) - float(mm[t0]))
        dm_s2 = side * (float(mm[j]) - float(mm[t_pk]))
        if dm_s1 <= 0.0 or dm_s2 <= 0.0:
            continue
        v_m_s1 = dm_s1 / float(s1_len)
        v_m_s2 = dm_s2 / float(s2_len)

        # GATE 2: Stage-2 Fast Line S-Curve Pullback & Anti-Parallel Spacing/Slope Law
        vf_pre = [_v1(f, k) for k in range(t_pk + 1, j)]
        dg_pre = [_v1(f, k) - _v1(m, k) for k in range(t_pk + 1, j)]
        min_vf_pre = min(_v1(f, k) for k in range(t_pk, j))
        min_vf_s2 = min(vf_pre) if vf_pre else vf
        is_bent_s = min_vf_pre <= 0.0
        decel_ok = 2.0 * min_vf_pre <= pk_vf
        if not (shrink_bars >= 1 and micro_pb_after_vpk and decel_ok):
            continue
        if not is_bent_s:
            if not (v_m_s2 > v_m_s1 and vm > 0.0):
                continue

        # Rule 1C: Terminal rounding into short shallow-S & Old Duck Head Nostril Law (剥离非常浅回调)
        if (not is_bent_s) and (s2_len <= u1) and (2.0 * dg_s1_atr[-1] > pk_dg_s1_atr):
            continue

        # Rule 2A (F3b): Fast-Line Sensitivity Law (快线长回调必弯律) & F3 (短浅回调反退窗滞后律)
        if (not is_bent_s) and (u2 < f) and (side * (float(m_u2[t_pk]) - float(mf[t_pk])) <= 0.0):
            continue
        if (not is_bent_s) and (s2_len > u1):
            if variant == "AllowLongShallow":
                if (3.0 * min_vf_s2 > pk_vf_s1) or any(x >= 0.0 for x in dg_pre):
                    continue
            else:
                continue
        if variant == "StrictBentOnly" and (not is_bent_s):
            continue

        # Old Duck Head Nostril Law (老鸭头鼻孔定律: 剥离非常浅回调)
        min_gu2f_all = min(side * (float(m_u2[k]) - float(mf[k])) for k in range(t0 + 1, j + 1)) if u2 < f else 0.0
        min_gu12_all = min(side * (float(m_u1[k]) - float(m_u2[k])) for k in range(t0 + 1, j + 1))
        min_vu2_pre = min(_v1(u2, k) for k in range(t_pk, j))
        if u2 < f:
            if f <= 20 or f >= 60:
                if min_gu2f_all > 0.0:
                    continue
            else:
                if min_gu2f_all > 0.0 and not (min_gu12_all <= 0.0 and min_vu2_pre <= 0.0):
                    continue
        else:
            if min_gu12_all > 0.0 and (not is_bent_s):
                continue

        # Rule 2B: Single-Valley S-Curve (no W-shaped double negative dip in Stage 2 vf_pre)
        neg_runs = 0
        in_neg = False
        for x in vf_pre:
            if x <= 0.0:
                if not in_neg:
                    neg_runs += 1
                    in_neg = True
            else:
                in_neg = False
        if f <= 20 and neg_runs >= 2:
            continue

        # GATE 3: Stage-2 Mid Line Continuity & Stage 2->3 Midline Slight Acceleration
        y_m = side * (mm[t0 : j + 1] - mm[t0])
        b2_m = quad_b2(y_m)
        v_m_r3 = [_vk(m, k, sec_step) / float(sec_step) for k in range(t0, j + 1)]
        v_m_last3 = v_m_r3[-1]
        v_m_prev3 = _vk(m, j - sec_step, sec_step) / float(sec_step)
        aligned_r3 = [
            v_m_r3[k - t0]
            for k in range(t0, j + 1)
            if np.isfinite(ms[k]) and side * (float(mm[k]) - float(ms[k])) > 0.0
        ]
        aligned_collapse = False
        if len(aligned_r3) >= sec_step:
            run_pk = aligned_r3[0]
            for val in aligned_r3[1:]:
                if val > run_pk:
                    run_pk = val
                elif run_pk > 0.0 and 2.0 * val < run_pk:
                    aligned_collapse = True
                    break

        min_vm_pull = min(_v1(m, k) for k in range(t_pk, j))
        min_vm_all = min(_v1(m, k) for k in range(t0, j + 1))
        b2_m_s2 = quad_b2(side * (mm[t_pk : j + 1] - mm[t_pk]))
        s2_mid_acc_ok = (
            min_vm_all > 0.0
            and 2.0 * v_m_last3 >= max(v_m_r3)
            and ((b2_m_s2 >= 0.0 and 3.0 * min(v_m_r3) >= max(v_m_r3)) or (f >= 60 and vm > vm_prev))
        )
        mid_ok = (
            ((b2_m >= 0.0 and not aligned_collapse) or s2_mid_acc_ok)
            and ((v_m_s2 >= v_m_s1) if f < 60 else (2.0 * v_m_s2 >= v_m_s1))
            and (vm > 0.0)
            and (vm > min_vm_pull)
            and ((v_m_last3 >= v_m_prev3) or (vm > vm_prev and vm >= v_m_s2))
        )
        if not mid_ok:
            continue
        if (not is_bent_s) and (vm < vm_prev) and (j >= m + 2) and (vm_prev < _v1(m, j - 2)):
            continue

        # GATE 4: Multi-MA Background Alignment + Slow Line Catch-Up & Stage-3 Slight Acceleration
        g_ms = side * (float(mm[j]) - float(ms[j]))
        g_ms_prev = side * (float(mm[j - 1]) - float(ms[j - 1]))
        vs = _v1(s, j)
        vs_prev = _v1(s, j - 1) if j >= s + 1 else 0.0
        if not (g_ms > 0.0 and g_ms_prev > 0.0 and (g_ms > g_ms_prev or vs > vm)):
            continue
        if not (vs > 0.0 and vs_prev >= 0.0):
            continue
        gms_tpk = side * (float(mm[t_pk]) - float(ms[t_pk])) if np.isfinite(ms[t_pk]) else 1.0
        if gms_tpk <= 0.0 and (not is_bent_s):
            continue
        neg_gms_s2 = sum(
            1 for k in range(t_pk + 1, j + 1) if np.isfinite(ms[k]) and side * (float(mm[k]) - float(ms[k])) <= 0.0
        )
        if 2 * neg_gms_s2 > s2_len:
            continue

        v_s_1_acc = vs > vs_prev
        v_s_2_acc = np.isfinite(ms[j - 4]) and (
            _vk(s, j, 2) > _vk(s, j - 2, 2)
        )
        v_s_3_acc = np.isfinite(ms[j - 2 * sec_step]) and (
            _vk(s, j, sec_step) > _vk(s, j - sec_step, sec_step)
        )
        if not (v_s_1_acc or (v_s_2_acc and v_s_3_acc)):
            continue
        if j >= s + sec_step - 1 and _vk(s, j, sec_step) <= 0.0:
            continue
        vs_prev2 = _v1(s, j - 2) if j >= s + 2 else 0.0
        vs_tpk = _v1(s, t_pk) if t_pk >= s else np.nan
        vs3_j = _vk(s, j, sec_step) if j >= s + sec_step - 1 else np.nan
        vs3_pk = _vk(s, t_pk, sec_step) if t_pk >= s + sec_step - 1 else np.nan
        arc_s_ok = (
            (np.isnan(vs_tpk) or vs > vs_tpk)
            or (vs > vs_prev and vs > vs_prev2)
            or (np.isfinite(vs3_j) and np.isfinite(vs3_pk) and vs3_j >= vs3_pk)
        )
        if not arc_s_ok:
            continue

        # GATE 5: Stage-3 Old Duck Beak Opening & Tri-Line Acceleration Resonance
        if g_fm <= 0.0 and vf <= 0.0:
            continue
        if s2_len > u1 and not (vu1 > 0.0 and vu2 > 0.0):
            continue
        if (u2 < f) and (g_fm > 0.0) and (gu2f > g_fm) and (side * (float(m_u2[j - 2]) - float(mf[j - 2])) > 0.0):
            continue
        if vf <= 0.0 and 2.0 * vu2 < vm:
            continue

        oj, hj, lj, cj = float(o[j]), float(h[j]), float(l[j]), float(c[j])
        if not all(side * (cj - float(arr[j])) > 0.0 for arr in (m_u1, m_u2, mf, mm, ms)):
            continue

        rej_wick = (hj - max(oj, cj)) if side == -1 else (min(oj, cj) - lj)
        opp_wick = (min(oj, cj) - lj) if side == -1 else (hj - max(oj, cj))
        touched_fast = (
            (hj >= min(float(m_u1[j]), float(m_u2[j]), float(mf[j])))
            if side == -1
            else (lj <= max(float(m_u1[j]), float(m_u2[j]), float(mf[j])))
        )
        rw_i = round(rej_wick / tick)
        ow_i = round(opp_wick / tick)
        rng_i = round((hj - lj) / tick)
        bs_i = round(body / tick)
        is_pinbar = (
            touched_fast
            and (2 * rw_i >= rng_i)
            and (rw_i > 2 * ow_i)
            and (2 * bs_i >= -rw_i)
        )

        if (u2 < f) and (gu2f < 0.0) and (vu2 < vf) and (not is_pinbar):
            continue
        if not (body > 0.0 or is_pinbar):
            continue
        if vu1 <= 0.0:
            continue

        vanguard_aligned = (vu2 > 0.0) and (u1 == u2 or gu12 > 0.0) and (u2 == f or gu2f > 0.0)
        t1 = (vf > 0.0) and (vf > min_vf_pre) and ((vf > vf_prev) or vanguard_aligned)
        t2 = (u1 < u2) and (gu12 > 0.0 and (gu12_prev <= 0.0 or gu12_prev2 <= 0.0)) and ((vf > vf_prev) or (vf >= vf_prev and vf > min_vf_pre)) and (vf > 0.0 or body > 0.0)
        t3 = is_pinbar and (vf > vf_prev) and (vf > 0.0 or body > 0.0)

        if t1 or t2 or t3:
            fired = True
            if j < min_j:
                continue

            pb_raw_ext = pb_ext_signed if side == 1 else -pb_ext_signed
            sl_p = (pb_raw_ext - tick) if side == 1 else (pb_raw_ext + tick)
            stop_dist = max(abs(cj - sl_p), 2.0 * tick)
            sl_eff = (cj - stop_dist) if side == 1 else (cj + stop_dist)

            tags = [
                lbl
                for cond, lbl in (
                    (t1, "T1_FastResume"),
                    (t2, "T2_VanguardCross"),
                    (t3, "T3_PinBar"),
                )
                if cond
            ]
            dg_end_ratio = (dg_s1_atr[-1] / pk_dg_s1_atr) if pk_dg_s1_atr > 0.0 else 0.0
            post_reb_ratio = (max_post_reb / pk_vf_s1) if pk_vf_s1 > 0.0 else 0.0
            min_vf_s2_ratio = (min_vf_s2 / pk_vf_s1) if pk_vf_s1 > 0.0 else 0.0
            out.append({
                "j": int(j),
                "side": int(side),
                "triad": f"{f}-{m}-{s}",
                "f": int(f),
                "m": int(m),
                "s": int(s),
                "t0": int(t0),
                "t_vpk": int(t_vpk),
                "t_pk": int(t_pk),
                "s1_len": int(s1_len),
                "s2_len": int(s2_len),
                "age": int(age),
                "s1_s2_ratio": round(float(s1_len) / float(s2_len), 2),
                "s2_s1_ratio": round(float(s2_len) / float(s1_len), 2),
                "t_pk5_lead": int(t_pk5_lead),
                "dg_end_ratio": round(dg_end_ratio, 3),
                "post_reb_ratio": round(post_reb_ratio, 3),
                "min_vf_s2_ratio": round(min_vf_s2_ratio, 3),
                "pk_g_atr": round(pk_g_atr, 3),
                "g_fm_atr": round(g_fm / aj, 3),
                "g_u2f_atr": round(gu2f / aj, 3),
                "min_gu2f_atr": round(min_gu2f_all / aj, 3),
                "g_ms_atr": round(g_ms / aj, 3),
                "gms_tpk_atr": round(gms_tpk / aj, 3),
                "neg_gms_s2": int(neg_gms_s2),
                "dvm_pull_atr": round((vm - min_vm_pull) / aj, 3),
                "dm_s1_atr": round(dm_s1 / aj, 3),
                "v_m_s1_atr": round(v_m_s1 / aj, 3),
                "v_m_s2_atr": round(v_m_s2 / aj, 3),
                "b2_m_atr": round(b2_m / aj, 4),
                "vs_j_atr": round(vs / aj, 3),
                "vf_j_atr": round(vf / aj, 3),
                "vm_j_atr": round(vm / aj, 3),
                "vu2_j_atr": round(vu2 / aj, 3),
                "crossed_m": bool(g_fm <= 0.0),
                "shallow_s": bool(not is_bent_s),
                "trig_tags": tags,
                "sl_price": float(sl_eff + p0),
                "stop_dist": float(stop_dist),
                "stop_ticks": round(stop_dist / tick, 2),
                "stop_atr": round(stop_dist / aj, 3),
                "atr_ticks": round(aj / tick, 2),
            })

    return out


# =====================================================================
# Shared Data, Tick, Slot-A River & Diagnostic Helpers (Self-Contained)
# =====================================================================
def precompute_pure_sma_pack(
    h: np.ndarray,
    l: np.ndarray,
    c: np.ndarray,
    periods: Tuple[int, ...] = (3, 5, 10, 20, 35, 50, 60, 120, 168),
) -> Dict[str, Any]:
    p0 = float(c[0]) if len(c) > 0 else 0.0
    h0, l0, c0 = h - p0, l - p0, c - p0
    return {
        "p0": p0,
        "sma": {p: compute_sma(c0, p) for p in periods},
        "atr": compute_atr(h0, l0, c0, 14),
    }


def bars_to_arrays(bars: List[Dict[str, Any]]) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    o = np.array([float(b["open"]) for b in bars], dtype=np.float64)
    h = np.array([float(b["high"]) for b in bars], dtype=np.float64)
    l = np.array([float(b["low"]) for b in bars], dtype=np.float64)
    c = np.array([float(b["close"]) for b in bars], dtype=np.float64)
    return o, h, l, c


def load_bars_strict(sym: str, tf: str, cutoff_ts: int = CUTOFF_TS) -> List[Dict[str, Any]]:
    cid = sym if ":" in sym else f"tianqin:{sym}"
    raw_sym = cid.split(":", 1)[1]
    res = data_adapter.bars(PROJECT_ROOT, raw_sym, tf, limit=200000, contract_id=cid, copy_result=False)
    bars = res.get("bars") or []
    return [b for b in bars if _strict_close_ts(b, tf) <= cutoff_ts]


def tick_for_symbol(cost_table: Dict[str, Dict[str, float]], cid: str) -> float:
    if cid.startswith("mt4:OILUSD") or cid == "OILUSD":
        return 0.01
    root = si.normalize_symbol_root(cid)
    if root in cost_table and "tick" in cost_table[root]:
        return float(cost_table[root]["tick"])
    try:
        return float(core.get_symbol_tick(root))
    except KeyError:
        return 1.0


def fmt_ui_dt(ts: int) -> str:
    return dt.datetime.fromtimestamp(int(ts), dt.timezone.utc).strftime("%Y-%m-%d %H:%M")


def classify_river_state(sma_dict: Dict[int, np.ndarray], j: int, side: int) -> str:
    """Causal Slot-A MA60/MA120 River classification (pure SMA)."""
    m60 = sma_dict.get(60)
    m120 = sma_dict.get(120)
    if m60 is None or m120 is None or j < 125:
        return "InsideTangle"
    if not (np.isfinite(m60[j]) and np.isfinite(m60[j - 5]) and np.isfinite(m120[j]) and np.isfinite(m120[j - 5])):
        return "InsideTangle"
    g_60_120 = side * (float(m60[j]) - float(m120[j]))
    s60 = side * (float(m60[j]) - float(m60[j - 5]))
    s120 = side * (float(m120[j]) - float(m120[j - 5]))
    if g_60_120 < 0.0 and s60 < 0.0 and s120 < 0.0:
        return "CounterRiver"
    if g_60_120 > 0.0 and s60 > 0.0 and s120 > 0.0:
        return "WithRiver"
    return "InsideTangle"


def diagnose_m1_rejection(
    o: np.ndarray, h: np.ndarray, l: np.ndarray, c: np.ndarray, tick: float, j: int, side: int, triad: Tuple[int, int, int] = (10, 20, 35)
) -> str:
    """Explain causally why M1_Coupled4Line_SMA did not trigger at bar j."""
    f, m, s = triad
    u1, u2 = VANGUARD_MAP.get(f, (3, 5))
    sec_step = 3
    if j < m + 2:
        return "insufficient_history"
    m_u1 = compute_sma(c, u1)
    m_u2 = compute_sma(c, u2)
    mf = compute_sma(c, f)
    mm = compute_sma(c, m)
    ms = compute_sma(c, s)
    a14 = compute_atr(h, l, c, 14)
    aj = float(a14[j])
    if not (np.isfinite(aj) and aj > 0 and np.isfinite(mf[j]) and np.isfinite(mm[j])):
        return "insufficient_ma"
    evs = scan_f3_pure_sma(o[: j + 1], h[: j + 1], l[: j + 1], c[: j + 1], tick, side, triad, "DuckHeadSens", 0)
    if any(e["j"] == j for e in evs):
        return "matched_j0"
    if any(abs(e["j"] - j) <= 1 for e in evs):
        return "matched_j_pm1"

    g_fm = side * (mf - mm)
    if g_fm[j] <= 0 and all(g_fm[k] <= 0 for k in range(max(0, j - 3), j + 1)):
        return "no_positive_fm_gap"

    k = j
    if g_fm[k] <= 0:
        while k > m and g_fm[k] <= 0:
            k -= 1
    t0 = None
    for k2 in range(k, max(m, k - s - 10), -1):
        if np.isfinite(g_fm[k2]) and np.isfinite(g_fm[k2 - 1]) and g_fm[k2] > 0 and g_fm[k2 - 1] <= 0:
            t0 = k2
            break
    if t0 is None:
        return "no_recent_fm_cross"
    if any(t0 <= e["j"] < j for e in evs):
        return "already_fired_earlier_in_wave"
    if j - t0 > s:
        return "age_gt_s"
    t_pk = t0 + int(np.argmax(g_fm[t0 : j + 1]))
    s1_len, s2_len = t_pk - t0, j - t_pk
    if s1_len > (f + u2):
        return "stage1_duration_gt_f_plus_u2"
    if s2_len > f:
        return "stage2_duration_gt_f"
    if s2_len > 0 and s1_len > (u1 + u2 - 1) * s2_len:
        return "time_ratio_s1_too_long_vs_s2"
    if 2 * s2_len > 3 * s1_len:
        return "time_ratio_s2_too_long_vs_s1"
    if s1_len < sec_step or s2_len < 2 or g_fm[t_pk] / aj < 1.0 or (side * (mm[t_pk] - mm[t0]) <= 0):
        return "stage1_separation_or_coupling_fail"
    if g_fm[t_pk] / aj > 3.0:
        return "stage1_pk_g_gt_3atr"

    g_u2f_s1 = [side * (float(m_u2[idx]) - float(mf[idx])) for idx in range(t0, t_pk + 1)]
    if int(np.argmax(g_u2f_s1)) >= len(g_u2f_s1) - 1:
        return "stage1_u2f_lead_fail"

    vf_s1 = [side * (float(mf[idx]) - float(mf[idx - 1])) for idx in range(t0, t_pk + 1)]
    vm_s1 = [side * (float(mm[idx]) - float(mm[idx - 1])) for idx in range(t0, t_pk + 1)]
    dg_s1 = [vf_s1[idx] - vm_s1[idx] for idx in range(len(vf_s1))]
    pk_vf_s1 = max(vf_s1)
    iv_pk = int(np.argmax(vf_s1))
    rmin_post = vf_s1[iv_pk]
    max_post_reb = 0.0
    for val_vf in vf_s1[iv_pk + 1 :]:
        if val_vf < rmin_post:
            rmin_post = val_vf
        elif val_vf - rmin_post > max_post_reb:
            max_post_reb = val_vf - rmin_post
    if 3.0 * max_post_reb > pk_vf_s1:
        return "stage1_post_peak_surge_arch_fail"

    min_gu2f_all = min(side * (float(m_u2[idx]) - float(mf[idx])) for idx in range(t0 + 1, j + 1))
    if f <= 20:
        if min_gu2f_all > 0.0:
            return "stage2_shallow_no_duck_nostril"
    else:
        min_gu12_all = min(side * (float(m_u1[idx]) - float(m_u2[idx])) for idx in range(t0 + 1, j + 1))
        min_vu2_all = min(side * (float(m_u2[idx]) - float(m_u2[idx - 1])) for idx in range(t0 + 1, j + 1))
        if min_gu12_all > 0.0 or min_vu2_all > 0.0:
            return "stage2_shallow_no_duck_nostril"

    vf_pre = [side * (float(mf[idx]) - float(mf[idx - 1])) for idx in range(t_pk + 1, j)]
    dg_pre = [side * ((float(mf[idx]) - float(mf[idx - 1])) - (float(mm[idx]) - float(mm[idx - 1]))) for idx in range(t_pk + 1, j)]
    min_vf_pre = min(side * (float(mf[idx]) - float(mf[idx - 1])) for idx in range(t_pk, j))
    min_vf_s2 = min(vf_pre) if vf_pre else side * (float(mf[j]) - float(mf[j - 1]))
    is_bent = min_vf_pre <= 0.0
    dg_s1_atr = [dg_s1[idx] / float(a14[t0 + idx]) for idx in range(len(dg_s1))]
    if (not is_bent) and (s2_len <= u1) and (2.0 * dg_s1_atr[-1] > max(dg_s1_atr)):
        return "stage1_short_shallow_round_fail"
    if (not is_bent) and (s2_len > u1) and ((3.0 * min_vf_s2 > pk_vf_s1) or any(x >= 0.0 for x in dg_pre)):
        return "stage2_extended_shallow_parallel_fail"

    neg_runs = 0
    in_neg = False
    for x in vf_pre:
        if x <= 0.0:
            if not in_neg:
                neg_runs += 1
                in_neg = True
        else:
            in_neg = False
    if neg_runs >= 2:
        return "stage2_w_double_valley_fail"

    if not (np.isfinite(ms[j]) and np.isfinite(ms[j - 1])):
        return "no_ma35"
    if side * (mf[j] - ms[j]) <= 0:
        return "fast_broke_slow"
    if side * (mm[j] - ms[j]) <= 0 or side * (mm[j - 1] - ms[j - 1]) <= 0:
        return "slow_not_yet_aligned"
    if side * (float(mm[t_pk]) - float(ms[t_pk])) <= 0.0 and (not is_bent):
        return "background_gms_tpk_neg_bowl"
    neg_gms_s2 = sum(1 for idx in range(t_pk + 1, j + 1) if side * (float(mm[idx]) - float(ms[idx])) <= 0.0)
    if 2 * neg_gms_s2 > s2_len:
        return "stage2_slow_counter_trend"
    y_m = side * (mm[t0 : j + 1] - mm[t0])
    if quad_b2(y_m) < 0 or side * (mm[j] - mm[t_pk]) / float(s2_len) < side * (mm[t_pk] - mm[t0]) / float(s1_len):
        return "mid_continuity_or_stall"
    min_vm_pull = min(side * (float(mm[idx]) - float(mm[idx - 1])) for idx in range(t_pk, j))
    if side * (float(mm[j]) - float(mm[j - 1])) <= min_vm_pull:
        return "stage3_mid_no_accel"
    vs = side * (ms[j] - ms[j - 1])
    vs_prev = side * (ms[j - 1] - ms[j - 2]) if np.isfinite(ms[j - 2]) else 0.0
    if vs <= 0 or vs_prev < 0:
        return "slow_slope_not_ready"
    if j >= s + sec_step and side * (ms[j] - ms[j - sec_step]) <= 0.0:
        return "slow_3bar_nonpos"
    if (not is_bent) and (s2_len > u1):
        return "stage2_long_shallow_fast_insensitive"
    if (not is_bent) and (u2 < f) and (side * (float(m_u2[t_pk]) - float(mf[t_pk])) <= 0.0):
        return "stage1_shallow_echo_gu2f_tpk_neg"
    if (u2 < f) and (g_fm[j] > 0.0) and (side * (float(m_u2[j]) - float(mf[j])) > g_fm[j]) and (side * (float(m_u2[j - 2]) - float(mf[j - 2])) > 0.0):
        return "stage3_late_chase_beak_too_wide"
    vs_p2 = side * (ms[j - 2] - ms[j - 3]) if np.isfinite(ms[j - 3]) else 0.0
    vs_pk = side * (ms[t_pk] - ms[t_pk - 1]) if np.isfinite(ms[t_pk - 1]) else np.nan
    vs3_j = side * (ms[j] - ms[j - sec_step]) if np.isfinite(ms[j - sec_step]) else np.nan
    vs3_pk = side * (ms[t_pk] - ms[t_pk - sec_step]) if np.isfinite(ms[t_pk - sec_step]) else np.nan
    if not ((np.isnan(vs_pk) or vs > vs_pk) or (vs > vs_prev and vs > vs_p2) or (np.isfinite(vs3_j) and np.isfinite(vs3_pk) and vs3_j >= vs3_pk)):
        return "slow_line_no_stage3_arc"
    vf_j = side * (float(mf[j]) - float(mf[j - 1]))
    vf_prev = side * (float(mf[j - 1]) - float(mf[j - 2]))
    vu1_j = side * (float(m_u1[j]) - float(m_u1[j - 1]))
    vu2_j = side * (float(m_u2[j]) - float(m_u2[j - 1]))
    vm_j = side * (float(mm[j]) - float(mm[j - 1]))
    if g_fm[j] <= 0.0 and vf_j <= 0.0:
        return "stage3_crossed_mid_vf_nonpos"
    if vf_j <= 0.0 and 2.0 * vu2_j < vm_j:
        return "stage3_vanguard_weak_while_vf_neg"
    if s2_len > u1 and not (vu1_j > 0.0 and vu2_j > 0.0):
        return "stage3_extended_vanguard_nonpos"
    if (u2 < f) and (side * (float(m_u2[j]) - float(mf[j])) < 0.0) and (vu2_j < vf_j):
        return "stage3_nostril_still_opening_neg"
    if not (vf_j > vf_prev):
        return "stage3_pinbar_or_fast_dvf_neg"
    return "fast_s_or_stage3_trigger"


# =====================================================================
# P0: AST Zero-EMA/Zero-Magic Check, Causality, Mirror, 2d Leak & core_v1
# =====================================================================
def run_ast_purity_check() -> Dict[str, Any]:
    src = Path(__file__).read_text(encoding="utf-8")
    tree = ast.parse(src)
    target_fns = {"compute_sma", "compute_atr", "quad_b2", "scan_f3_pure_sma"}
    allowed_floats = {0.0, 1.0, 2.0, 3.0}
    ema_hits: List[str] = []
    bad_floats: List[Tuple[str, float]] = []
    checked_fns: List[str] = []

    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name in target_fns:
            checked_fns.append(node.name)
            for sub in ast.walk(node):
                if isinstance(sub, ast.Name) and "ema" in sub.id.lower():
                    ema_hits.append(f"{node.name}:{sub.id}")
                elif isinstance(sub, ast.Attribute) and "ema" in sub.attr.lower():
                    ema_hits.append(f"{node.name}:{sub.attr}")
                elif isinstance(sub, ast.arg) and "ema" in sub.arg.lower():
                    ema_hits.append(f"{node.name}:{sub.arg}")
                elif isinstance(sub, ast.Constant):
                    if isinstance(sub.value, str) and "ema" in sub.value.lower():
                        ema_hits.append(f"{node.name}:str")
                    elif isinstance(sub.value, float) and sub.value not in allowed_floats:
                        bad_floats.append((node.name, sub.value))

    assert len(checked_fns) == len(target_fns), f"Missing target functions: {set(target_fns) - set(checked_fns)}"
    assert len(ema_hits) == 0, f"Forbidden EMA reference inside pure-SMA functions: {ema_hits}"
    assert len(bad_floats) == 0, f"Forbidden empirical float literals: {bad_floats}"
    return {
        "checked_functions": sorted(checked_fns),
        "ema_references_count": len(ema_hits),
        "forbidden_float_literals_count": len(bad_floats),
        "allowed_floats": sorted(allowed_floats),
        "ast_purity_ok": True,
    }


def run_p0_checks(cost_table: Dict[str, Dict[str, float]]) -> Dict[str, Any]:
    ast_res = run_ast_purity_check()

    rng = random.Random(2026112169)
    test_syms = ["KQ.i@DCE.p", "KQ.i@CFFEX.IM", "KQ.i@GFEX.lc", "KQ.i@SHFE.sn", "KQ.i@CZCE.OI"]
    test_tfs = ["5m", "15m", "60m", "120m", "240m", "2d"]

    trunc_diffs = 0
    trunc_signals_checked = 0
    min_j_diffs = 0

    pairs_pool = [(s, tf) for s in test_syms for tf in test_tfs]
    sampled_pairs = rng.sample(pairs_pool, 10)
    for sym, tf in sampled_pairs:
        bars = load_bars_strict(sym, tf, CUTOFF_TS)
        if len(bars) < 90:
            continue
        o, h, l, c = bars_to_arrays(bars)
        pack = precompute_pure_sma_pack(h, l, c)
        tick = tick_for_symbol(cost_table, sym)
        for side in (1, -1):
            full_evs = scan_f3_pure_sma(o, h, l, c, tick, side, PRIMARY_TRIAD, "DuckHeadSens", 0, pack)
            trunc_signals_checked += len(full_evs)
            cuts = sorted(rng.sample(range(50, len(bars)), min(3, len(bars) - 50)))
            for cut in cuts:
                sub_evs = scan_f3_pure_sma(o[: cut + 1], h[: cut + 1], l[: cut + 1], c[: cut + 1], tick, side, PRIMARY_TRIAD, "DuckHeadSens", 0, None)
                exp_js = [e["j"] for e in full_evs if e["j"] <= cut]
                got_js = [e["j"] for e in sub_evs]
                if exp_js != got_js:
                    trunc_diffs += 1
            if full_evs:
                mid_cut = full_evs[len(full_evs) // 2]["j"]
                mj_evs = scan_f3_pure_sma(o, h, l, c, tick, side, PRIMARY_TRIAD, "DuckHeadSens", mid_cut, pack)
                if [e["j"] for e in mj_evs] != [e["j"] for e in full_evs if e["j"] >= mid_cut]:
                    min_j_diffs += 1

    # Exact price-mirror symmetry across all 9 native TFs on KQ.i@DCE.p
    mirror_diffs = 0
    mirror_signals_checked = 0
    for tf in TFS:
        bars = load_bars_strict("KQ.i@DCE.p", tf, CUTOFF_TS)
        o, h, l, c = bars_to_arrays(bars)
        tick = tick_for_symbol(cost_table, "KQ.i@DCE.p")
        k_off = float(np.max(h)) + float(PRIMARY_TRIAD[2]) * tick
        om, hm, lm, cm = k_off - o, k_off - l, k_off - h, k_off - c
        for side in (1, -1):
            s_orig = scan_f3_pure_sma(o, h, l, c, tick, side, PRIMARY_TRIAD, "DuckHeadSens")
            s_mirr = scan_f3_pure_sma(om, hm, lm, cm, tick, -side, PRIMARY_TRIAD, "DuckHeadSens")
            mirror_signals_checked += len(s_orig)
            if [e["j"] for e in s_orig] != [e["j"] for e in s_mirr]:
                mirror_diffs += 1

    # 2d strict close alignment leak check across all 15 symbols
    leak_2d_cnt = 0
    bars_2d_total = 0
    for sym in UNIVERSE_15:
        bars_2d = load_bars_strict(sym, "2d", CUTOFF_TS)
        bars_2d_total += len(bars_2d)
        for b in bars_2d:
            if int(_strict_close_ts(b, "2d")) > CUTOFF_TS:
                leak_2d_cnt += 1

    t0 = time.time()
    proc = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", "e08_backtest/core_v1/tests", "-p", "test_*.py"],
        cwd=str(PROJECT_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    core_ok = proc.returncode == 0
    core_sec = round(time.time() - t0, 2)

    # Left-slice invariance check (#15 SHFE.ao 30m IEEE-754 regression guard across 4 slice depths)
    left_slice_diffs = 0
    left_slice_checks = 0
    bars_ao30 = load_bars_strict("KQ.i@SHFE.ao", "30m", CUTOFF_TS)
    o_ao, h_ao, l_ao, c_ao = bars_to_arrays(bars_ao30)
    ts_ao = np.array([int(b["time"]) for b in bars_ao30], dtype=np.int64)
    j_ao15 = int(np.searchsorted(ts_ao, 1752849000))
    tk_ao = tick_for_symbol(cost_table, "KQ.i@SHFE.ao")
    ref_ao = [e["j"] - j_ao15 for e in scan_f3_pure_sma(o_ao, h_ao, l_ao, c_ao, tk_ao, 1, PRIMARY_TRIAD, "DuckHeadSens", 0) if abs(e["j"] - j_ao15) <= 5]
    for back_len in (1000, 600, 400, 200):
        s0_ao = max(0, j_ao15 - back_len)
        sub_ao = [e["j"] + s0_ao - j_ao15 for e in scan_f3_pure_sma(o_ao[s0_ao:], h_ao[s0_ao:], l_ao[s0_ao:], c_ao[s0_ao:], tk_ao, 1, PRIMARY_TRIAD, "DuckHeadSens", 0) if abs(e["j"] + s0_ao - j_ao15) <= 5]
        left_slice_checks += 1
        if sub_ao != ref_ao or 0 not in sub_ao:
            left_slice_diffs += 1

    assert trunc_diffs == 0, f"Causal truncation failed: {trunc_diffs}"
    assert min_j_diffs == 0, f"min_j slice invariance failed: {min_j_diffs}"
    assert left_slice_diffs == 0, f"Left-slice invariance failed: {left_slice_diffs}"
    assert mirror_diffs == 0, f"Price-mirror symmetry failed: {mirror_diffs}"
    assert leak_2d_cnt == 0, f"2d cutoff leak failed: {leak_2d_cnt}"
    assert core_ok, f"core_v1 tests failed:\n{proc.stderr}"

    return {
        **ast_res,
        "truncation_points_tested": 30,
        "truncation_signals_checked": int(trunc_signals_checked),
        "truncation_diffs": int(trunc_diffs),
        "min_j_diffs": int(min_j_diffs),
        "left_slice_checks": int(left_slice_checks),
        "left_slice_diffs": int(left_slice_diffs),
        "mirror_tfs_tested": len(TFS),
        "mirror_signals_checked": int(mirror_signals_checked),
        "mirror_diffs": int(mirror_diffs),
        "strict_2d_bars_checked": int(bars_2d_total),
        "strict_2d_cutoff_leaks": int(leak_2d_cnt),
        "core_v1_tests_ok": bool(core_ok),
        "core_v1_elapsed_sec": core_sec,
    }


# =====================================================================
# P1: 12-Sample Bar-by-Bar Anatomy, Run 166 20-Card Audit & Library Recall
# =====================================================================
def _eval_shadow_at_j(
    deps: Dict[str, Any], sub_bars: List[Dict[str, Any]], cid: str, tf: str, side: int, tick: float, sub_j: int
) -> Tuple[bool, List[str]]:
    v4_rows = v4_engine.analyze_timeline_v4(sub_bars[: sub_j + 2])
    v4_r = v4_rows[sub_j]
    v4_t10 = next((x["stage"] for x in v4_r.get("triad_states", []) if x["triad"] == "10-20-35"), "N/A")
    v4_j0 = str(v4_t10).startswith("Stage3")

    root = si.normalize_symbol_root(cid)
    prep = core.prepare_series(sub_bars, include_long_mas=True)
    ch, _ = deps["r147"]._prepare_full_ch(sub_bars, prep=prep)
    m_ctx = ssl._prepare_micro_lego_ctx(sub_bars, tick)

    hits: List[str] = []
    if any(int(s["entry_idx"]) == sub_j and int(s["side"]) == side for s in ssl._scan_single_chart_gear(prep, sub_bars, tf, cid, root, "", tick, min_sig_idx=35)):
        hits.append("Gear")
    sb1_items = ssl._scan_sb1_raw_items_live(m_ctx, tf, min_sig_idx=max(0, sub_j - 2))[side]
    if any(int(it[0]) == sub_j and str(it[1]) == "10/20" for it in sb1_items):
        hits.append("SB1_10_20")
    if any(int(s["j"]) == sub_j for s in deps["r133"].scan_zero_param_subvalley_resume(ch, tick, side, min_j=35)):
        hits.append("WTA_E0")
    if any(int(s["j"]) == sub_j for s in deps["r151"].scan_zp_onset_upgraded(ch, tick, side, min_j=35)):
        hits.append("WTA_Onset")
    if any(int(s["j"]) == sub_j for s in deps["r135"].scan_pool_v2(ch, tick, side, p_sub=3, p_in=5, p_anchor=5, p_spine=10, p_slow=20, p_outer=35, min_j=35)):
        hits.append("NR_P3")
    if any(int(s["entry_idx"]) == sub_j and int(s["side"]) == side for s in ssl._scan_m1_fan_onset_live(prep, sub_bars, tf, cid, root, "", tick, min_sig_idx=35)):
        hits.append("M1_Fan")
    if any(int(s["entry_idx"]) == sub_j and int(s["side"]) == side for s in ssl._scan_m2_chan_turn_live(prep, sub_bars, tf, cid, root, "", tick, min_sig_idx=35)):
        hits.append("M2_Chan")
    return v4_j0, hits


def _compute_sample_bar_by_bar(
    sid_full: str, desc: str, cid: str, tf: str, side: int, times: List[int],
    o: np.ndarray, h: np.ndarray, l: np.ndarray, c: np.ndarray, pack: Dict[str, Any],
    ev: Dict[str, Any], triad: Tuple[int, int, int]
) -> Dict[str, Any]:
    f, m, s_p = triad
    _, u2 = VANGUARD_MAP.get(f, (3, 5))
    sd = float(side)
    mu2 = pack["sma"][u2]
    mf = pack["sma"][f]
    mm = pack["sma"][m]
    ms = pack["sma"][s_p]
    atr = pack["atr"]

    g_fm = sd * (mf - mm) / atr
    g_ms = sd * (mm - ms) / atr
    g_u2f = sd * (mu2 - mf) / atr
    n = len(c)
    vu2 = np.zeros(n, dtype=np.float64)
    vf = np.zeros(n, dtype=np.float64)
    vm = np.zeros(n, dtype=np.float64)
    vs = np.zeros(n, dtype=np.float64)
    vu2[1:] = sd * (mu2[1:] - mu2[:-1]) / atr[1:]
    vf[1:] = sd * (mf[1:] - mf[:-1]) / atr[1:]
    vm[1:] = sd * (mm[1:] - mm[:-1]) / atr[1:]
    vs[1:] = sd * (ms[1:] - ms[:-1]) / atr[1:]
    dg_fm = vf - vm
    dg_u2f = vu2 - vf
    dvf = np.zeros(n, dtype=np.float64)
    dvm = np.zeros(n, dtype=np.float64)
    dvf[2:] = vf[2:] - vf[1:-1]
    dvm[2:] = vm[2:] - vm[1:-1]

    t0 = int(ev["t0"])
    t_pk = int(ev["t_pk"])
    j = int(ev["j"])
    s1_len = int(ev["s1_len"])
    s2_len = int(ev["s2_len"])
    t_vpk = t0 + int(np.argmax(vf[t0 : t_pk + 1]))
    vf_s2 = vf[t_pk + 1 : j + 1]
    t_vmin = (t_pk + 1) + int(np.argmin(vf_s2))
    g_s2 = g_fm[t_pk + 1 : j + 1]
    t_gmin = (t_pk + 1) + int(np.argmin(g_s2))
    gmin = float(np.min(g_s2))
    g_pk = float(g_fm[t_pk])
    retrace_pct = round(100.0 * (g_pk - gmin) / g_pk, 1) if g_pk > 0.0 else 0.0
    vm_s1_mean = float(np.mean(vm[t0 : t_pk + 1]))
    vm_s2_mean = float(np.mean(vm[t_pk + 1 : j + 1]))

    bar_rows: List[Dict[str, Any]] = []
    for k in range(t0, j + 1):
        if k == t0:
            ph = "S1_t0"
        elif k == t_vpk and k < t_pk:
            ph = "S1_vpk"
        elif k == t_pk:
            ph = "S1_gpk"
        elif k < t_pk:
            ph = "S1"
        elif k < j:
            ph = "S2_pull"
        else:
            ph = "S3_trig"
        bar_rows.append({
            "k_rel": int(k - t0),
            "phase": ph,
            "dt": fmt_ui_dt(int(times[k])),
            "g_fm": round(float(g_fm[k]), 3),
            "dg_fm": round(float(dg_fm[k]), 3),
            "vf": round(float(vf[k]), 3),
            "dvf": round(float(dvf[k]), 3),
            "vm": round(float(vm[k]), 3),
            "dvm": round(float(dvm[k]), 3),
            "g_ms": round(float(g_ms[k]), 3) if np.isfinite(g_ms[k]) else None,
            "vs": round(float(vs[k]), 3) if np.isfinite(vs[k]) else None,
            "g_u2f": round(float(g_u2f[k]), 3),
            "dg_u2f": round(float(dg_u2f[k]), 3),
            "vu2": round(float(vu2[k]), 3),
        })

    return {
        "sample_id": sid_full,
        "desc": desc,
        "contract_id": cid,
        "tf": tf,
        "direction": "long" if side == 1 else "short",
        "triad": f"{f}-{m}-{s_p}",
        "vanguard_u2": int(u2),
        "s_type": "shallow_decel_s" if ev["shallow_s"] else ("crossed_m_s" if ev["crossed_m"] else "bent_valley_s"),
        "t0_dt": fmt_ui_dt(int(times[t0])),
        "t_vpk_rel": int(t_vpk - t0),
        "t_vpk_bar_in_s1": int(t_vpk - t0 + 1),
        "t_pk_dt": fmt_ui_dt(int(times[t_pk])),
        "j_dt": fmt_ui_dt(int(times[j])),
        "s1_steps": s1_len,
        "s1_bars": s1_len + 1,
        "s2_bars": s2_len,
        "total_steps": s1_len + s2_len,
        "s1_s2_ratio": ev["s1_s2_ratio"],
        "s2_s1_ratio": ev["s2_s1_ratio"],
        "t_pk5_lead": ev["t_pk5_lead"],
        "g_fm_t0": round(float(g_fm[t0]), 3),
        "g_fm_pk": round(g_pk, 3),
        "g_fm_min_s2": round(gmin, 3),
        "g_min_s2_bar": int(t_gmin - t_pk),
        "g_fm_j": round(float(g_fm[j]), 3),
        "gap_retrace_pct": retrace_pct,
        "vf_t0": round(float(vf[t0]), 3),
        "vf_pk_s1": round(float(vf[t_vpk]), 3),
        "vf_tpk": round(float(vf[t_pk]), 3),
        "vf_min_s2": round(float(vf[t_vmin]), 3),
        "vf_min_s2_bar": int(t_vmin - t_pk),
        "vf_j": round(float(vf[j]), 3),
        "dvf_j": round(float(dvf[j]), 3),
        "dg_end_ratio": ev["dg_end_ratio"],
        "post_reb_ratio": ev["post_reb_ratio"],
        "min_vf_s2_ratio": ev["min_vf_s2_ratio"],
        "vm_s1_mean": round(vm_s1_mean, 3),
        "vm_s2_mean": round(vm_s2_mean, 3),
        "vm_s2_s1_speed_ratio": round(vm_s2_mean / vm_s1_mean, 2) if abs(vm_s1_mean) > 0.0 else 0.0,
        "vm_s1_min": round(float(np.min(vm[t0 : t_pk + 1])), 3),
        "vm_s1_max": round(float(np.max(vm[t0 : t_pk + 1])), 3),
        "vm_s2_min": round(float(np.min(vm[t_pk + 1 : j + 1])), 3),
        "vm_s2_max": round(float(np.max(vm[t_pk + 1 : j + 1])), 3),
        "vm_j": round(float(vm[j]), 3),
        "b2_m_atr": ev["b2_m_atr"],
        "g_u2f_tpk": round(float(g_u2f[t_pk]), 3),
        "min_vu2_s2": round(float(np.min(vu2[t_pk : j])), 3),
        "g_u2f_j": round(float(g_u2f[j]), 3),
        "vu2_j": round(float(vu2[j]), 3),
        "g_ms_j": round(float(g_ms[j]), 3),
        "vs_j": round(float(vs[j]), 3),
        "trig_tags": list(ev["trig_tags"]),
        "bars": bar_rows,
    }


def run_p1_anatomy_and_recall(cost_table: Dict[str, Dict[str, float]]) -> Dict[str, Any]:
    deps = ssl._get_frozen_scan_deps()

    # 1. Sample Intake Ledger Dedup Summary for 12 cited samples + S-0060/S-0641/S-0633
    ledger = si.load_ledger()
    ledger_samples = ledger.get("samples", {})
    cited_ids = [x[0] for x in TARGET_9_SAMPLES] + [x[0] for x in CROSS_SCALE_SAMPLES] + [x[0] for x in EXTRA_RESCUED_SAMPLES]
    intake_dedup: List[Dict[str, Any]] = []
    for sid in cited_ids:
        fp = ledger_samples.get(sid) or {}
        phys_dups = [
            oid for oid, ofp in ledger_samples.items()
            if oid != sid and fp and si.is_same_physical_event(fp, ofp)
        ]
        intake_dedup.append({
            "sample_id": sid,
            "contract_id": fp.get("contract_id"),
            "tf": fp.get("timeframe"),
            "direction": fp.get("direction"),
            "anchor_dt": fp.get("anchor_dt"),
            "clusters": fp.get("clusters", []),
            "phys_dups": phys_dups,
        })

    # 2. 9 Core MA(10, 20, 35) Targets + Bar-by-Bar Anatomy
    target_rows: List[Dict[str, Any]] = []
    anatomy_12: List[Dict[str, Any]] = []
    counts_j0: Dict[str, int] = {
        "M1_DuckHeadSens_SMA": 0,
        "M2_StrictBentOnly_SMA": 0,
        "M3_AllowLongShallow_SMA": 0,
        "v4_T10_20_35": 0,
        "Shadow_Gear": 0,
        "Shadow_SB1_10_20": 0,
        "Shadow_WTA_E0": 0,
        "Shadow_WTA_Onset": 0,
        "Shadow_NR_P3": 0,
        "Shadow_M1_Fan": 0,
        "Shadow_M2_Chan": 0,
    }
    for full_id, ov_jt, desc in TARGET_9_SAMPLES:
        _, _, path = si.resolve_sample_path(full_id)
        d = json.loads(path.read_text(encoding="utf-8"))
        bars = si.load_sample_bars(d, path)
        cid = str(d.get("contract_id"))
        tf = str(d.get("timeframe"))
        side = 1 if str(d.get("direction")) == "long" else -1
        jt = d.get("main_judgment_time") or ov_jt
        times = [int(b["time"]) for b in bars]
        j_idx = min(range(len(times)), key=lambda i: abs(times[i] - int(jt)))
        tick = tick_for_symbol(cost_table, cid)

        s0 = max(0, j_idx - 400)
        sub_bars = bars[s0 : min(len(bars), j_idx + 5)]
        sub_j = j_idx - s0
        sub_times = [int(b["time"]) for b in sub_bars]
        o, h, l, c = bars_to_arrays(sub_bars)
        pack = precompute_pure_sma_pack(h, l, c)

        evs_m1 = scan_f3_pure_sma(o, h, l, c, tick, side, PRIMARY_TRIAD, "DuckHeadSens", 0, pack)
        evs_m2 = scan_f3_pure_sma(o, h, l, c, tick, side, PRIMARY_TRIAD, "StrictBentOnly", 0, pack)
        evs_m3 = scan_f3_pure_sma(o, h, l, c, tick, side, PRIMARY_TRIAD, "AllowLongShallow", 0, pack)

        hit_m1 = next((e for e in evs_m1 if e["j"] == sub_j), None)
        offs_m1 = [e["j"] - sub_j for e in evs_m1 if abs(e["j"] - sub_j) <= 2]
        offs_m2 = [e["j"] - sub_j for e in evs_m2 if abs(e["j"] - sub_j) <= 2]
        offs_m3 = [e["j"] - sub_j for e in evs_m3 if abs(e["j"] - sub_j) <= 2]

        v4_j0, sh_hits = _eval_shadow_at_j(deps, sub_bars, cid, tf, side, tick, sub_j)
        if hit_m1 is not None:
            counts_j0["M1_DuckHeadSens_SMA"] += 1
            anatomy_12.append(_compute_sample_bar_by_bar(full_id, desc, cid, tf, side, sub_times, o, h, l, c, pack, hit_m1, PRIMARY_TRIAD))
        if 0 in offs_m2:
            counts_j0["M2_StrictBentOnly_SMA"] += 1
        if 0 in offs_m3:
            counts_j0["M3_AllowLongShallow_SMA"] += 1
        if v4_j0:
            counts_j0["v4_T10_20_35"] += 1
        for sh in sh_hits:
            counts_j0[f"Shadow_{sh}"] += 1

        target_rows.append({
            "sample_id": full_id,
            "contract_id": cid,
            "tf": tf,
            "direction": "long" if side == 1 else "short",
            "judgment_ts": int(times[j_idx]),
            "judgment_dt_wall": fmt_ui_dt(int(times[j_idx])),
            "desc": desc,
            "m1_j0": hit_m1 is not None,
            "m1_offsets": offs_m1,
            "m2_offsets": offs_m2,
            "m3_offsets": offs_m3,
            "v4_j0": v4_j0,
            "shadow_hits_j0": sh_hits,
            "m1_details": hit_m1,
        })

    assert counts_j0["M1_DuckHeadSens_SMA"] == 9, f"Expected 9/9 Core hit, got {counts_j0['M1_DuckHeadSens_SMA']}"

    # 3. Cross-Scale Zero-Change Generalization: (5,10,20) & (35,50,60) + Bar-by-Bar Anatomy
    cross_scale_rows: List[Dict[str, Any]] = []
    for full_id, triad, ov_jt, desc in CROSS_SCALE_SAMPLES:
        _, _, path = si.resolve_sample_path(full_id)
        d = json.loads(path.read_text(encoding="utf-8"))
        bars = si.load_sample_bars(d, path)
        cid = str(d.get("contract_id"))
        tf = str(d.get("timeframe"))
        side = 1 if str(d.get("direction")) == "long" else -1
        tick = tick_for_symbol(cost_table, cid)
        times = [int(b["time"]) for b in bars]
        o, h, l, c = bars_to_arrays(bars)
        pack = precompute_pure_sma_pack(h, l, c)
        evs_m1 = scan_f3_pure_sma(o, h, l, c, tick, side, triad, "DuckHeadSens", 0, pack)
        evs_m2 = scan_f3_pure_sma(o, h, l, c, tick, side, triad, "StrictBentOnly", 0, pack)
        evs_m3 = scan_f3_pure_sma(o, h, l, c, tick, side, triad, "AllowLongShallow", 0, pack)

        jt = d.get("main_judgment_time") or ov_jt
        if jt is not None:
            j_idx = min(range(len(times)), key=lambda i: abs(times[i] - int(jt)))
            hit_m1 = next((e for e in evs_m1 if e["j"] == j_idx), None)
            assert hit_m1 is not None, f"Cross-scale {full_id} failed J==0!"
            anatomy_12.append(_compute_sample_bar_by_bar(full_id, desc, cid, tf, side, times, o, h, l, c, pack, hit_m1, triad))
            cross_scale_rows.append({
                "sample_id": full_id,
                "triad": f"{triad[0]}-{triad[1]}-{triad[2]}",
                "contract_id": cid,
                "tf": tf,
                "direction": "long" if side == 1 else "short",
                "anchor_dt": fmt_ui_dt(int(times[j_idx])),
                "m1_j0": hit_m1 is not None,
                "m1_offsets": [e["j"] - j_idx for e in evs_m1 if abs(e["j"] - j_idx) <= 3],
                "m2_offsets": [e["j"] - j_idx for e in evs_m2 if abs(e["j"] - j_idx) <= 3],
                "m3_offsets": [e["j"] - j_idx for e in evs_m3 if abs(e["j"] - j_idx) <= 3],
                "m1_details": hit_m1,
                "desc": desc,
            })
        else:
            segs = d.get("ma_segments") or []
            ts_lo = min(int(sg["start_time"]) for sg in segs)
            ts_hi = max(int(sg["end_time"]) for sg in segs)
            i_lo = min(range(len(times)), key=lambda i: abs(times[i] - ts_lo))
            i_hi = min(range(len(times)), key=lambda i: abs(times[i] - ts_hi))
            seg_m1 = [{**e, "dt": fmt_ui_dt(times[e["j"]])} for e in evs_m1 if i_lo <= e["j"] <= i_hi]
            seg_m2 = [{**e, "dt": fmt_ui_dt(times[e["j"]])} for e in evs_m2 if i_lo <= e["j"] <= i_hi]
            seg_m3 = [{**e, "dt": fmt_ui_dt(times[e["j"]])} for e in evs_m3 if i_lo <= e["j"] <= i_hi]
            assert len(seg_m1) >= 1, f"Cross-scale {full_id} missed segment window!"
            anatomy_12.append(_compute_sample_bar_by_bar(full_id, desc, cid, tf, side, times, o, h, l, c, pack, seg_m1[0], triad))
            cross_scale_rows.append({
                "sample_id": full_id,
                "triad": f"{triad[0]}-{triad[1]}-{triad[2]}",
                "contract_id": cid,
                "tf": tf,
                "direction": "long" if side == 1 else "short",
                "segment_window": f"{fmt_ui_dt(times[i_lo])} ~ {fmt_ui_dt(times[i_hi])}",
                "m1_hits_in_window": len(seg_m1),
                "m1_first_hit": seg_m1[0] if seg_m1 else None,
                "m2_hits_in_window": len(seg_m2),
                "m3_hits_in_window": len(seg_m3),
                "desc": desc,
            })

    # 3b. Verify rescued S-0060 / S-0641 / S-0633
    rescued_rows: List[Dict[str, Any]] = []
    for full_id, desc in EXTRA_RESCUED_SAMPLES:
        _, _, path = si.resolve_sample_path(full_id)
        d = json.loads(path.read_text(encoding="utf-8"))
        bars = si.load_sample_bars(d, path)
        cid = str(d.get("contract_id"))
        tf = str(d.get("timeframe"))
        side = 1 if str(d.get("direction")) == "long" else -1
        jt = d.get("main_judgment_time") or d.get("entry_time") or (1791763200 if full_id == "STR-V2-0012/S-0641" else None)
        times = [int(b["time"]) for b in bars]
        j_idx = min(range(len(times)), key=lambda i: abs(times[i] - int(jt)))
        tick = tick_for_symbol(cost_table, cid)
        s0 = max(0, j_idx - 400)
        sub_bars = bars[s0 : min(len(bars), j_idx + 5)]
        sub_j = j_idx - s0
        o, h, l, c = bars_to_arrays(sub_bars)
        pack = precompute_pure_sma_pack(h, l, c)
        offs_m1 = [e["j"] - sub_j for e in scan_f3_pure_sma(o, h, l, c, tick, side, PRIMARY_TRIAD, "DuckHeadSens", 0, pack) if abs(e["j"] - sub_j) <= 3]
        offs_m2 = [e["j"] - sub_j for e in scan_f3_pure_sma(o, h, l, c, tick, side, PRIMARY_TRIAD, "StrictBentOnly", 0, pack) if abs(e["j"] - sub_j) <= 3]
        offs_m3 = [e["j"] - sub_j for e in scan_f3_pure_sma(o, h, l, c, tick, side, PRIMARY_TRIAD, "AllowLongShallow", 0, pack) if abs(e["j"] - sub_j) <= 3]
        rescued_rows.append({
            "sample_id": full_id,
            "contract_id": cid,
            "tf": tf,
            "direction": "long" if side == 1 else "short",
            "anchor_dt": fmt_ui_dt(int(times[j_idx])),
            "m1_offsets": offs_m1,
            "m2_offsets": offs_m2,
            "m3_offsets": offs_m3,
            "desc": desc,
        })

    # 4. Run 166 Round-1 20-Card Audit (In-Sample Training Diagnosis of Round-1 Judgments)
    bars_cache: Dict[Tuple[str, str], Tuple[List[Dict[str, Any]], List[int], Tuple[np.ndarray, ...], Dict[str, Any]]] = {}

    def _get_cached_bars(sym: str, tf: str):
        key = (sym, tf)
        if key not in bars_cache:
            b = load_bars_strict(sym, tf, CUTOFF_TS)
            t = [int(x["time"]) for x in b]
            arrs = bars_to_arrays(b)
            pk = precompute_pure_sma_pack(arrs[1], arrs[2], arrs[3])
            bars_cache[key] = (b, t, arrs, pk)
        return bars_cache[key]

    q166 = json.loads((QUEUES_DIR / "run166_f3_pure_sma_ma102035_r1.json").read_text(encoding="utf-8"))
    j166_rating: Dict[str, str] = {}
    j166_note: Dict[str, str] = {}
    for ln in (QUEUES_DIR / "run166_f3_pure_sma_ma102035_r1.judgments.jsonl").read_text(encoding="utf-8").splitlines():
        if ln.strip():
            obj = json.loads(ln)
            cid_k = obj["card_id"]
            if obj.get("entry_rating") in ("good", "not_good", "not_sure"):
                j166_rating[cid_k] = obj["entry_rating"]
            if obj.get("note"):
                j166_note[cid_k] = obj["note"]

    r166_rows: List[Dict[str, Any]] = []
    r166_summary: Dict[str, Dict[str, Dict[str, int]]] = {
        var: {"j0": {"good": 0, "not_good": 0}, "pm1": {"good": 0, "not_good": 0}}
        for var in ("DuckHeadSens", "StrictBentOnly", "AllowLongShallow")
    }
    for idx_c, card in enumerate(q166["signals"], 1):
        sid = card["signal_id"]
        rating = j166_rating[sid]
        sym, tf = card["symbol"], card["timeframe"]
        side = 1 if card["direction"] == "long" else -1
        ts = int(card["signal_time"])
        bars, times, (o, h, l, c), _ = _get_cached_bars(sym, tf)
        j = min(range(len(times)), key=lambda i: abs(times[i] - ts))
        tick = tick_for_symbol(cost_table, sym)
        s0 = max(0, j - 400)
        sub_j = j - s0
        sub_o, sub_h, sub_l, sub_c = o[s0 : j + 5], h[s0 : j + 5], l[s0 : j + 5], c[s0 : j + 5]
        sub_pk = precompute_pure_sma_pack(sub_h, sub_l, sub_c)

        var_offs: Dict[str, List[int]] = {}
        for var in ("DuckHeadSens", "StrictBentOnly", "AllowLongShallow"):
            evs = scan_f3_pure_sma(sub_o, sub_h, sub_l, sub_c, tick, side, PRIMARY_TRIAD, var, 0, sub_pk)
            offs = [e["j"] - sub_j for e in evs if abs(e["j"] - sub_j) <= 2]
            var_offs[var] = offs
            if 0 in offs:
                r166_summary[var]["j0"][rating] += 1
            if any(abs(x) <= 1 for x in offs):
                r166_summary[var]["pm1"][rating] += 1
        rej_reason = diagnose_m1_rejection(sub_o, sub_h, sub_l, sub_c, tick, sub_j, side, PRIMARY_TRIAD)
        r166_rows.append({
            "idx": idx_c,
            "card_id": sid,
            "symbol": sym,
            "tf": tf,
            "direction": card["direction"],
            "signal_dt": fmt_ui_dt(ts),
            "rating": rating,
            "zpj_note": j166_note.get(sid, "").replace("\n", " "),
            "m1_offsets": var_offs["DuckHeadSens"],
            "m2_offsets": var_offs["StrictBentOnly"],
            "m3_offsets": var_offs["AllowLongShallow"],
            "m1_status_or_reject": rej_reason,
        })

    assert r166_summary["DuckHeadSens"]["j0"]["not_good"] == 0, (
        f"Expected M1 DuckHeadSens 0/11 not_good on R166, got {r166_summary['DuckHeadSens']['j0']}"
    )

    # 4b. Run 169 Round-2 20-Card Audit (In-Sample Training Diagnosis of Round-2 Judgments)
    q169 = json.loads((QUEUES_DIR / "run169_f3_pure_sma_ma102035_r2.json").read_text(encoding="utf-8"))
    j169_rating: Dict[str, str] = {}
    j169_note: Dict[str, str] = {}
    for ln in (QUEUES_DIR / "run169_f3_pure_sma_ma102035_r2.judgments.jsonl").read_text(encoding="utf-8").splitlines():
        if ln.strip():
            obj = json.loads(ln)
            cid_k = obj["card_id"]
            if obj.get("entry_rating") in ("good", "not_good", "not_sure"):
                j169_rating[cid_k] = obj["entry_rating"]
            if obj.get("note"):
                j169_note[cid_k] = obj["note"]

    r169_rows: List[Dict[str, Any]] = []
    r169_summary: Dict[str, Dict[str, Dict[str, int]]] = {
        var: {"j0": {"good": 0, "not_good": 0}, "pm1": {"good": 0, "not_good": 0}}
        for var in ("DuckHeadSens", "StrictBentOnly", "AllowLongShallow")
    }
    for idx_c, card in enumerate(q169["signals"], 1):
        sid = card["signal_id"]
        rating = j169_rating.get(sid, "not_good")
        sym, tf = card["symbol"], card["timeframe"]
        side = 1 if card["direction"] == "long" else -1
        ts = int(card["signal_time"])
        bars, times, (o, h, l, c), _ = _get_cached_bars(sym, tf)
        j = min(range(len(times)), key=lambda i: abs(times[i] - ts))
        tick = tick_for_symbol(cost_table, sym)
        s0 = max(0, j - 400)
        sub_j = j - s0
        sub_o, sub_h, sub_l, sub_c = o[s0 : j + 5], h[s0 : j + 5], l[s0 : j + 5], c[s0 : j + 5]
        sub_pk = precompute_pure_sma_pack(sub_h, sub_l, sub_c)

        var_offs: Dict[str, List[int]] = {}
        for var in ("DuckHeadSens", "StrictBentOnly", "AllowLongShallow"):
            evs = scan_f3_pure_sma(sub_o, sub_h, sub_l, sub_c, tick, side, PRIMARY_TRIAD, var, 0, sub_pk)
            offs = [e["j"] - sub_j for e in evs if abs(e["j"] - sub_j) <= 2]
            var_offs[var] = offs
            if 0 in offs:
                r169_summary[var]["j0"][rating] += 1
            if any(abs(x) <= 1 for x in offs):
                r169_summary[var]["pm1"][rating] += 1
        rej_reason = diagnose_m1_rejection(sub_o, sub_h, sub_l, sub_c, tick, sub_j, side, PRIMARY_TRIAD)
        r169_rows.append({
            "idx": idx_c,
            "card_id": sid,
            "symbol": sym,
            "tf": tf,
            "direction": card["direction"],
            "signal_dt": fmt_ui_dt(ts),
            "rating": rating,
            "zpj_note": j169_note.get(sid, "未勾选符合(判定为不符合)").replace("\n", " ") if rating == "not_good" else j169_note.get(sid, "勾选符合").replace("\n", " "),
            "m1_offsets": var_offs["DuckHeadSens"],
            "m2_offsets": var_offs["StrictBentOnly"],
            "m3_offsets": var_offs["AllowLongShallow"],
            "m1_status_or_reject": rej_reason,
        })

    assert r169_summary["DuckHeadSens"]["j0"]["good"] == 5 and r169_summary["DuckHeadSens"]["j0"]["not_good"] == 0, (
        f"Expected M1 DuckHead to keep 5/5 DuckHead good and 0/13 not_good on R169, got {r169_summary['DuckHeadSens']['j0']}"
    )


    # 4c. Run 170 Round-3 20-Card Audit (with shift tracking [-3..+8])
    q170 = json.loads((QUEUES_DIR / "run170_f3_duckhead_ma102035_r3.json").read_text(encoding="utf-8"))
    j170_rating: Dict[str, str] = {}
    j170_note: Dict[str, str] = {}
    for ln in (QUEUES_DIR / "run170_f3_duckhead_ma102035_r3.judgments.jsonl").read_text(encoding="utf-8").splitlines():
        if ln.strip():
            obj = json.loads(ln)
            cid_k = obj["card_id"]
            if obj.get("entry_rating") in ("good", "not_good", "not_sure"):
                j170_rating[cid_k] = obj["entry_rating"]
            if obj.get("note"):
                j170_note[cid_k] = obj["note"]

    r170_rows: List[Dict[str, Any]] = []
    r170_summary: Dict[str, Dict[str, Dict[str, int]]] = {
        var: {"j0": {"good": 0, "not_good": 0, "not_sure": 0}, "pm1": {"good": 0, "not_good": 0, "not_sure": 0}}
        for var in ("DuckHeadSens", "StrictBentOnly", "AllowLongShallow")
    }
    for idx_c, card in enumerate(q170["signals"], 1):
        sid = card["signal_id"]
        rating = j170_rating.get(sid, "not_good")
        sym, tf = card["symbol"], card["timeframe"]
        side = 1 if card["direction"] == "long" else -1
        ts_c = int(card["signal_time"])
        bars, times, (o, h, l, c), _ = _get_cached_bars(sym, tf)
        j = min(range(len(times)), key=lambda i: abs(times[i] - ts_c))
        tick = tick_for_symbol(cost_table, sym)
        s0 = max(0, j - 400)
        sub_j = j - s0
        sub_o, sub_h, sub_l, sub_c = o[s0 : min(len(c), j + 10)], h[s0 : min(len(c), j + 10)], l[s0 : min(len(c), j + 10)], c[s0 : min(len(c), j + 10)]
        sub_pk = precompute_pure_sma_pack(sub_h, sub_l, sub_c)

        var_offs: Dict[str, List[int]] = {}
        m1_shifts_8: List[Dict[str, Any]] = []
        for var in ("DuckHeadSens", "StrictBentOnly", "AllowLongShallow"):
            evs = scan_f3_pure_sma(sub_o, sub_h, sub_l, sub_c, tick, side, PRIMARY_TRIAD, var, 0, sub_pk)
            offs = [e["j"] - sub_j for e in evs if abs(e["j"] - sub_j) <= 2]
            var_offs[var] = offs
            if var == "DuckHeadSens":
                for e in evs:
                    df_k = e["j"] - sub_j
                    if -3 <= df_k <= 8:
                        m1_shifts_8.append({
                            "offset": int(df_k),
                            "dt": fmt_ui_dt(int(times[s0 + e["j"]])),
                            "s1_s2": f"{e['s1_len']}/{e['s2_len']}",
                            "shallow_s": bool(e["shallow_s"]),
                        })
            if 0 in offs:
                r170_summary[var]["j0"][rating] += 1
            if any(abs(x) <= 1 for x in offs):
                r170_summary[var]["pm1"][rating] += 1

        m1_diag = "matched_j0" if 0 in var_offs["DuckHeadSens"] else diagnose_m1_rejection(sub_o, sub_h, sub_l, sub_c, tick, sub_j, side, PRIMARY_TRIAD)
        r170_rows.append({
            "idx": idx_c,
            "card_id": sid,
            "symbol": sym,
            "tf": tf,
            "direction": card["direction"],
            "signal_dt": fmt_ui_dt(ts_c),
            "rating": rating,
            "zpj_note": j170_note.get(sid, "").replace("\n", " "),
            "m1_offsets": var_offs["DuckHeadSens"],
            "m2_offsets": var_offs["StrictBentOnly"],
            "m3_offsets": var_offs["AllowLongShallow"],
            "m1_shifts_m3_p8": m1_shifts_8,
            "m1_status_or_reject": m1_diag,
        })

    assert r170_summary["DuckHeadSens"]["j0"]["not_good"] == 0 and r170_summary["DuckHeadSens"]["j0"]["not_sure"] == 0, (
        f"Expected M1 DuckHeadSens 0/6 not_good and 0/2 not_sure on R170, got {r170_summary['DuckHeadSens']['j0']}"
    )

    # 5. Blind Audit A: Run 165 Judged Cards (5 good / 7 not_good)
    q165 = json.loads((QUEUES_DIR / "run165_f3_ma102035_onset_r1.json").read_text(encoding="utf-8"))
    j165 = {}
    for ln in (QUEUES_DIR / "run165_f3_ma102035_onset_r1.judgments.jsonl").read_text(encoding="utf-8").splitlines():
        if ln.strip():
            obj = json.loads(ln)
            j165[obj["card_id"]] = obj["entry_rating"]
    r165_cards = [s for s in q165["signals"] if s["signal_id"] in j165]

    r165_audit_rows: List[Dict[str, Any]] = []
    r165_summary: Dict[str, Dict[str, Dict[str, int]]] = {
        var: {"j0": {"good": 0, "not_good": 0}, "pm1": {"good": 0, "not_good": 0}}
        for var in ("DuckHeadSens", "StrictBentOnly", "AllowLongShallow")
    }
    for card in r165_cards:
        sid = card["signal_id"]
        rating = j165[sid]
        sym, tf = card["symbol"], card["timeframe"]
        side = 1 if card["direction"] == "long" else -1
        ts = int(card["signal_time"])
        bars, times, (o, h, l, c), _ = _get_cached_bars(sym, tf)
        j = min(range(len(times)), key=lambda i: abs(times[i] - ts))
        tick = tick_for_symbol(cost_table, sym)
        s0 = max(0, j - 400)
        sub_j = j - s0
        sub_o, sub_h, sub_l, sub_c = o[s0 : j + 5], h[s0 : j + 5], l[s0 : j + 5], c[s0 : j + 5]
        sub_pk = precompute_pure_sma_pack(sub_h, sub_l, sub_c)

        var_offs: Dict[str, List[int]] = {}
        for var in ("DuckHeadSens", "StrictBentOnly", "AllowLongShallow"):
            evs = scan_f3_pure_sma(sub_o, sub_h, sub_l, sub_c, tick, side, PRIMARY_TRIAD, var, 0, sub_pk)
            offs = [e["j"] - sub_j for e in evs if abs(e["j"] - sub_j) <= 2]
            var_offs[var] = offs
            if 0 in offs:
                r165_summary[var]["j0"][rating] += 1
            if any(abs(x) <= 1 for x in offs):
                r165_summary[var]["pm1"][rating] += 1
        rej_reason = diagnose_m1_rejection(sub_o, sub_h, sub_l, sub_c, tick, sub_j, side, PRIMARY_TRIAD)
        r165_audit_rows.append({
            "card_id": sid,
            "symbol": sym,
            "tf": tf,
            "direction": card["direction"],
            "rating": rating,
            "m1_offsets": var_offs["DuckHeadSens"],
            "m2_offsets": var_offs["StrictBentOnly"],
            "m3_offsets": var_offs["AllowLongShallow"],
            "m1_status_or_reject": rej_reason,
        })

    # 6. Blind Audit B: R1~R5 Judged 10-20 Cards (from run159..run163)
    r15_cards: Dict[str, Dict[str, Any]] = {}
    r15_judgs: Dict[str, str] = {}
    for rn in ("run159_f2_pure_2ma_round1", "run160_f2v2_3pairs_round2", "run161_f2v3_2pairs_round3", "run162_f2v4_2pairs_w1_round4", "run163_f2v5_2pairs_w1_round5"):
        qp = QUEUES_DIR / f"{rn}.json"
        jp = QUEUES_DIR / f"{rn}.judgments.jsonl"
        if not (qp.exists() and jp.exists()):
            continue
        qd = json.loads(qp.read_text(encoding="utf-8"))
        cmap = {s["signal_id"]: s for s in qd.get("signals", [])}
        for ln in jp.read_text(encoding="utf-8").splitlines():
            if not ln.strip():
                continue
            jr = json.loads(ln)
            cid = jr["card_id"]
            if cid in cmap and ("10_20" in cid or "10-20" in str(cmap[cid].get("pair_role", ""))):
                r15_cards[cid] = cmap[cid]
                r15_judgs[cid] = jr.get("entry_rating")

    r15_totals = Counter(v for v in r15_judgs.values() if v in ("good", "not_good", "not_sure"))
    r15_summary: Dict[str, Dict[str, Dict[str, int]]] = {
        var: {"j0": {"good": 0, "not_good": 0, "not_sure": 0}, "pm1": {"good": 0, "not_good": 0, "not_sure": 0}}
        for var in ("DuckHeadSens", "StrictBentOnly", "AllowLongShallow")
    }
    for sid, card in r15_cards.items():
        rt = r15_judgs[sid]
        if rt not in ("good", "not_good", "not_sure"):
            continue
        sym, tf = card["symbol"], card["timeframe"]
        side = 1 if card["direction"] == "long" else -1
        ts = int(card["signal_time"])
        bars, times, (o, h, l, c), _ = _get_cached_bars(sym, tf)
        j = min(range(len(times)), key=lambda i: abs(times[i] - ts))
        tick = tick_for_symbol(cost_table, sym)
        s0 = max(0, j - 400)
        sub_j = j - s0
        sub_o, sub_h, sub_l, sub_c = o[s0 : j + 5], h[s0 : j + 5], l[s0 : j + 5], c[s0 : j + 5]
        sub_pk = precompute_pure_sma_pack(sub_h, sub_l, sub_c)
        for var in ("DuckHeadSens", "StrictBentOnly", "AllowLongShallow"):
            evs = scan_f3_pure_sma(sub_o, sub_h, sub_l, sub_c, tick, side, PRIMARY_TRIAD, var, 0, sub_pk)
            if any(e["j"] == sub_j for e in evs):
                r15_summary[var]["j0"][rt] += 1
            if any(abs(e["j"] - sub_j) <= 1 for e in evs):
                r15_summary[var]["pm1"][rt] += 1

    m1_oos_good = r165_summary["DuckHeadSens"]["j0"]["good"] + r15_summary["DuckHeadSens"]["j0"]["good"]
    m1_oos_ng = r165_summary["DuckHeadSens"]["j0"]["not_good"] + r15_summary["DuckHeadSens"]["j0"]["not_good"]
    m1_oos_ns = r15_summary["DuckHeadSens"]["j0"]["not_sure"]
    m1_oos_purity = round(100.0 * m1_oos_good / max(1, m1_oos_good + m1_oos_ng), 1)

    # 7. STR-V2-0012 Full Library Recall + Miss Attribution
    sdir = STRAT_V2_ROOT / "STR-V2-0012_入场研究_S-Trend-Pullback-Resume" / "系统记录" / "samples"
    valid_samples = 0
    f3_10_20_35_j0 = 0
    f3_10_20_35_pm1 = 0
    f3_union3_pm1 = 0
    group_rows: List[Dict[str, Any]] = []
    miss_reasons = Counter()

    for spath in sorted(sdir.glob("S-*.json")):
        d = json.loads(spath.read_text(encoding="utf-8"))
        if d.get("deleted"):
            continue
        sid_short = str(d.get("id") or spath.stem)
        full_sid = f"STR-V2-0012/{sid_short}"
        purpose, anchor_ts, _ = si.extract_anchor_and_purpose(d, "STR-V2-0012")
        if sid_short == "S-0476":
            anchor_ts = 1779321600
        elif sid_short == "S-0648" and anchor_ts is None:
            anchor_ts = 1792540800
        if purpose != "entry" or anchor_ts is None:
            continue
        bars = si.load_sample_bars(d, spath)
        if len(bars) < 40:
            continue
        valid_samples += 1

        cid = str(d.get("contract_id"))
        tf = str(d.get("timeframe"))
        side = 1 if str(d.get("direction")) == "long" else -1
        times = [int(b["time"]) for b in bars]
        j_idx = min(range(len(times)), key=lambda i: abs(times[i] - int(anchor_ts)))
        tick = tick_for_symbol(cost_table, cid)

        s0 = max(0, j_idx - 400)
        sub_bars = bars[s0 : min(len(bars), j_idx + 5)]
        sub_j = j_idx - s0
        o, h, l, c = bars_to_arrays(sub_bars)
        pack = precompute_pure_sma_pack(h, l, c)

        offs_by_triad: Dict[Tuple[int, int, int], List[int]] = {}
        for tr in DIAG_TRIADS:
            evs = scan_f3_pure_sma(o, h, l, c, tick, side, tr, "DuckHeadSens", 0, pack)
            offs_by_triad[tr] = [e["j"] - sub_j for e in evs if abs(e["j"] - sub_j) <= 1]

        hit10_j0 = 0 in offs_by_triad[PRIMARY_TRIAD]
        hit10_pm1 = len(offs_by_triad[PRIMARY_TRIAD]) > 0
        hit_u3_pm1 = any(len(offs_by_triad[tr]) > 0 for tr in DIAG_TRIADS)

        if hit10_j0:
            f3_10_20_35_j0 += 1
        if hit10_pm1:
            f3_10_20_35_pm1 += 1
        if hit_u3_pm1:
            f3_union3_pm1 += 1
        else:
            miss_reasons[diagnose_m1_rejection(o, h, l, c, tick, sub_j, side, PRIMARY_TRIAD)] += 1

        grps = (d.get("research_meta") or {}).get("groups") or []
        if "MA10-20-35" in grps:
            group_rows.append({
                "sample_id": full_sid,
                "contract_id": cid,
                "tf": tf,
                "offsets_10_20_35": offs_by_triad[PRIMARY_TRIAD],
                "offsets_union3": {f"{tr[0]}-{tr[1]}-{tr[2]}": offs_by_triad[tr] for tr in DIAG_TRIADS if offs_by_triad[tr]},
            })

    grp_j0 = sum(1 for r in group_rows if 0 in r["offsets_10_20_35"])
    grp_pm1 = sum(1 for r in group_rows if len(r["offsets_10_20_35"]) > 0)

    return {
        "intake_dedup": intake_dedup,
        "bar_by_bar_12_samples": anatomy_12,
        "target_9_samples": target_rows,
        "counts_j0_out_of_9": counts_j0,
        "cross_scale_samples": cross_scale_rows,
        "extra_rescued_samples": rescued_rows,
        "r166_round1_20_audit": {
            "total_judged": len(r166_rows),
            "summary": r166_summary,
            "rows": r166_rows,
        },
        "r170_round3_20_audit": {
            "total_judged": len(r170_rows),
            "summary": r170_summary,
            "rows": r170_rows,
        },
        "r169_round2_20_audit": {
            "total_judged": len(r169_rows),
            "summary": r169_summary,
            "rows": r169_rows,
        },
        "r165_blind_audit": {
            "total_judged": len(r165_cards),
            "summary": r165_summary,
            "rows": r165_audit_rows,
        },
        "r1_to_r5_blind_10_20_audit": {
            "judged_totals": dict(r15_totals),
            "summary": r15_summary,
        },
        "combined_oos_blind_m1_j0": {
            "good": m1_oos_good,
            "not_good": m1_oos_ng,
            "not_sure": m1_oos_ns,
            "purity_pct": m1_oos_purity,
        },
        "library_recall": {
            "valid_samples": valid_samples,
            "f3_10_20_35_j0": f3_10_20_35_j0,
            "f3_10_20_35_j0_pct": round(100.0 * f3_10_20_35_j0 / max(1, valid_samples), 2),
            "f3_10_20_35_pm1": f3_10_20_35_pm1,
            "f3_10_20_35_pm1_pct": round(100.0 * f3_10_20_35_pm1 / max(1, valid_samples), 2),
            "f3_union3_pm1": f3_union3_pm1,
            "f3_union3_pm1_pct": round(100.0 * f3_union3_pm1 / max(1, valid_samples), 2),
            "group_ma10_20_35_total": len(group_rows),
            "group_ma10_20_35_j0": grp_j0,
            "group_ma10_20_35_pm1": grp_pm1,
            "group_ma10_20_35_rows": group_rows,
            "miss_attribution_union3": dict(miss_reasons.most_common()),
        },
    }


# =====================================================================
# P2: Design_2025_2026 Zero-P&L Sparsity & River Stratification
# =====================================================================
def run_p2_design_scan(cost_table: Dict[str, Dict[str, float]]) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    total_bars = 0
    m1_events = 0
    m2_events = 0
    m3_events = 0
    long_cnt = 0
    short_cnt = 0
    readable_cnt = 0
    ug2_cnt = 0
    river_cnt = Counter()
    canon_river_cnt = Counter()
    crossed_cnt = 0
    shallow_cnt = 0
    trig_cnt = Counter()
    stop_ticks_list: List[float] = []
    stop_atr_list: List[float] = []
    by_tf: Dict[str, Dict[str, Any]] = {}
    candidate_pool: List[Dict[str, Any]] = []

    for tf in TFS:
        tf_bars = 0
        tf_m1 = 0
        tf_readable = 0
        tf_ug2 = 0
        tf_river = Counter()
        for sym in UNIVERSE_15:
            bars = load_bars_strict(sym, tf, CUTOFF_TS)
            if not bars:
                continue
            times = [int(b["time"]) for b in bars]
            d0 = next((i for i, t in enumerate(times) if t >= DESIGN_START_TS), None)
            if d0 is None:
                continue
            nb = len(bars) - d0
            tf_bars += nb
            total_bars += nb

            o, h, l, c = bars_to_arrays(bars)
            pack = precompute_pure_sma_pack(h, l, c)
            prep_canon = core.prepare_series(bars, include_long_mas=True)
            tick = tick_for_symbol(cost_table, sym)
            root = si.normalize_symbol_root(sym)
            cn_name = ROOT_TO_NAME.get(root, root)

            for side in (1, -1):
                evs_m1 = scan_f3_pure_sma(o, h, l, c, tick, side, PRIMARY_TRIAD, "DuckHeadSens", 0, pack)
                evs_m2 = scan_f3_pure_sma(o, h, l, c, tick, side, PRIMARY_TRIAD, "StrictBentOnly", 0, pack)
                evs_m3 = scan_f3_pure_sma(o, h, l, c, tick, side, PRIMARY_TRIAD, "AllowLongShallow", 0, pack)

                m2_events += sum(1 for e in evs_m2 if e["j"] >= d0)
                m3_events += sum(1 for e in evs_m3 if e["j"] >= d0)

                for e in evs_m1:
                    j = e["j"]
                    if j < d0:
                        continue
                    m1_events += 1
                    tf_m1 += 1
                    if side == 1:
                        long_cnt += 1
                    else:
                        short_cnt += 1
                    is_read = (e["atr_ticks"] >= 6.0) and (e["stop_ticks"] >= 6.0)
                    is_ug2 = (e["atr_ticks"] >= 8.0) and (e["stop_ticks"] >= 8.0)
                    if is_read:
                        readable_cnt += 1
                        tf_readable += 1
                    if is_ug2:
                        ug2_cnt += 1
                        tf_ug2 += 1
                    rv = classify_river_state(pack["sma"], j, side)
                    river_cnt[rv] += 1
                    tf_river[rv] += 1
                    crv = core.compute_macro_river_state(prep_canon, j, side)["river_state"]
                    canon_river_cnt[crv] += 1
                    if e["crossed_m"]:
                        crossed_cnt += 1
                    if e["shallow_s"]:
                        shallow_cnt += 1
                    for tg in e["trig_tags"]:
                        trig_cnt[tg] += 1
                    stop_ticks_list.append(float(e["stop_ticks"]))
                    stop_atr_list.append(float(e["stop_atr"]))

                    if is_ug2 and rv in ("WithRiver", "InsideTangle"):
                        candidate_pool.append({
                            "symbol": sym,
                            "contract_id": f"tianqin:{sym}",
                            "name": cn_name,
                            "timeframe": tf,
                            "signal_time": int(times[j]),
                            "direction": "long" if side == 1 else "short",
                            "entry_price": float(c[j]),
                            "sl_price": float(e["sl_price"]),
                            "risk_points": float(e["stop_dist"]),
                            "tick_size": float(tick),
                            "stop_ticks": float(e["stop_ticks"]),
                            "river_state": rv,
                            "metrics": e,
                        })

        by_tf[tf] = {
            "bars": tf_bars,
            "count": tf_m1,
            "per_side_rate_pct": round(100.0 * tf_m1 / max(1, 2 * tf_bars), 4),
            "readable": tf_readable,
            "u_gate2": tf_ug2,
            "with_river": int(tf_river["WithRiver"]),
            "tangle": int(tf_river["InsideTangle"]),
            "counter_river": int(tf_river["CounterRiver"]),
        }

    p2_res = {
        "total_design_bars": total_bars,
        "m1_total_events": m1_events,
        "m2_total_events": m2_events,
        "m3_total_events": m3_events,
        "m1_per_side_rate_pct": round(100.0 * m1_events / max(1, 2 * total_bars), 4),
        "m2_per_side_rate_pct": round(100.0 * m2_events / max(1, 2 * total_bars), 4),
        "m3_per_side_rate_pct": round(100.0 * m3_events / max(1, 2 * total_bars), 4),
        "long_events": long_cnt,
        "short_events": short_cnt,
        "readable_events": readable_cnt,
        "readable_pct": round(100.0 * readable_cnt / max(1, m1_events), 1),
        "u_gate2_events": ug2_cnt,
        "u_gate2_pct": round(100.0 * ug2_cnt / max(1, m1_events), 1),
        "with_river_events": int(river_cnt["WithRiver"]),
        "with_river_pct": round(100.0 * river_cnt["WithRiver"] / max(1, m1_events), 1),
        "tangle_events": int(river_cnt["InsideTangle"]),
        "tangle_pct": round(100.0 * river_cnt["InsideTangle"] / max(1, m1_events), 1),
        "counter_river_events": int(river_cnt["CounterRiver"]),
        "counter_river_pct": round(100.0 * river_cnt["CounterRiver"] / max(1, m1_events), 2),
        "canon_with_river_events": int(canon_river_cnt["all_aligned_with_river"]),
        "canon_with_river_pct": round(100.0 * canon_river_cnt["all_aligned_with_river"] / max(1, m1_events), 1),
        "canon_tangle_events": int(canon_river_cnt["inside_river_tangle"]),
        "canon_tangle_pct": round(100.0 * canon_river_cnt["inside_river_tangle"] / max(1, m1_events), 1),
        "canon_counter_river_events": int(canon_river_cnt["counter_river_headwind"]),
        "canon_counter_river_pct": round(100.0 * canon_river_cnt["counter_river_headwind"] / max(1, m1_events), 2),
        "crossed_ma20_events": crossed_cnt,
        "crossed_ma20_pct": round(100.0 * crossed_cnt / max(1, m1_events), 1),
        "shallow_s_events": shallow_cnt,
        "shallow_s_pct": round(100.0 * shallow_cnt / max(1, m1_events), 1),
        "trig_t1_events": int(trig_cnt["T1_FastResume"]),
        "trig_t2_events": int(trig_cnt["T2_VanguardCross"]),
        "trig_t3_pinbar_events": int(trig_cnt["T3_PinBar"]),
        "median_stop_ticks": round(statistics.median(stop_ticks_list), 2) if stop_ticks_list else 0.0,
        "median_stop_atr": round(statistics.median(stop_atr_list), 3) if stop_atr_list else 0.0,
        "by_timeframe": by_tf,
    }
    return p2_res, candidate_pool


# =====================================================================
# P3: Export 20-Card Spoiler-Free Round-2 Queue & ModelReview Validation
# =====================================================================
def _load_prior_queue_events() -> Set[Tuple[str, str, int]]:
    prior: Set[Tuple[str, str, int]] = set()
    for qp in sorted(QUEUES_DIR.glob("run1*.json")):
        if qp.name == QUEUE_PATH.name or "_exit_" in qp.name:
            continue
        qd = json.loads(qp.read_text(encoding="utf-8"))
        for s in qd.get("signals") or []:
            sym = str(s.get("symbol") or "")
            tf = str(s.get("timeframe") or s.get("micro_tf") or "")
            ts = int(s.get("signal_time") or 0)
            prior.add((sym, tf, ts))
    return prior


def _make_queue_card(
    sid: str, sym: str, cid: str, name: str, tf: str, ts: int, direction: str,
    pair_role: str, entry_p: float, sl_p: float, risk_pts: float, tick: float,
    river_state: str, det: Dict[str, Any]
) -> Dict[str, Any]:
    return {
        "signal_id": sid,
        "symbol": sym,
        "contract_id": cid,
        "name": name,
        "timeframe": tf,
        "micro_tf": tf,
        "macro_tf": tf,
        "signal_time": int(ts),
        "direction": direction,
        "pair_role": pair_role,
        "entry_price": round(float(entry_p), 6),
        "sl_price": round(float(sl_p), 6),
        "risk_points": round(float(risk_pts), 6),
        "tick_size": float(tick),
        "stop_ticks": round(float(det["stop_ticks"]), 2),
        "highlight_mas": {"micro": [3, 5, 10, 20, 35]},
        "strategy_id": "F3_DuckHead_v4_5_10_20_35",
        "metrics": {
            "strategy_id": "F3_DuckHead_v4_5_10_20_35",
            "triad": "10-20-35",
            "s1_len": int(det["s1_len"]),
            "s2_len": int(det["s2_len"]),
            "age": int(det["age"]),
            "s1_s2_ratio": det["s1_s2_ratio"],
            "s2_s1_ratio": det["s2_s1_ratio"],
            "t_pk5_lead": int(det["t_pk5_lead"]),
            "dg_end_ratio": det["dg_end_ratio"],
            "post_reb_ratio": det["post_reb_ratio"],
            "pk_g_atr": det["pk_g_atr"],
            "g_fm_atr": det["g_fm_atr"],
            "g_u2f_atr": det["g_u2f_atr"],
            "min_gu2f_atr": det["min_gu2f_atr"],
            "g_ms_atr": det["g_ms_atr"],
            "gms_tpk_atr": det["gms_tpk_atr"],
            "neg_gms_s2": int(det["neg_gms_s2"]),
            "dvm_pull_atr": det["dvm_pull_atr"],
            "dm_s1_atr": det["dm_s1_atr"],
            "b2_m_atr": det["b2_m_atr"],
            "crossed_m": bool(det["crossed_m"]),
            "shallow_s": bool(det["shallow_s"]),
            "trig_tags": list(det["trig_tags"]),
            "river_state": river_state,
            "stop_ticks": det["stop_ticks"],
            "stop_atr": det["stop_atr"],
            "atr_ticks": det["atr_ticks"],
        },
    }


def export_round2_queue(
    p1_res: Dict[str, Any], candidate_pool: List[Dict[str, Any]], cost_table: Dict[str, Dict[str, float]]
) -> Dict[str, Any]:
    prior_events = _load_prior_queue_events()
    cards: List[Dict[str, Any]] = []
    seen_card_keys: Set[Tuple[str, str, int]] = set()

    # 2 Anchors (fresh anchors never used in R1/R2/R3): S-0388 + S-0060
    anchor_map = {
        "STR-V2-0012/S-0388": "[锚点·S-0388] 菜油701 s60m 空 (标准老鸭头：1-1快拉+1-2慢拉+2深鼻孔弯谷+3三线加速)",
        "STR-V2-0012/S-0060": "[锚点·S-0060] 纯碱701 1d 空 (日线老鸭头：2阶段快线弯谷等待MA20穿MA35后三线共振)",
    }
    for t_row in p1_res["target_9_samples"]:
        sid_full = t_row["sample_id"]
        if sid_full not in anchor_map:
            continue
        _, _, path = si.resolve_sample_path(sid_full)
        d = json.loads(path.read_text(encoding="utf-8"))
        bars = si.load_sample_bars(d, path)
        cid = t_row["contract_id"]
        sym = cid.split(":", 1)[1] if ":" in cid else cid
        tf = t_row["tf"]
        ts = int(t_row["judgment_ts"])
        direction = t_row["direction"]
        side = 1 if direction == "long" else -1
        det = t_row["m1_details"]
        tick = tick_for_symbol(cost_table, cid)
        root = si.normalize_symbol_root(cid)
        name = ROOT_TO_NAME.get(root, root)
        j_idx = min(range(len(bars)), key=lambda i: abs(int(bars[i]["time"]) - ts))
        entry_p = float(bars[j_idx]["close"])
        _, _, _, c_arr = bars_to_arrays(bars[: j_idx + 1])
        rv = classify_river_state({60: compute_sma(c_arr, 60), 120: compute_sma(c_arr, 120)}, len(c_arr) - 1, side)
        card_id = f"R171_DuckHeadSens_{root.replace('.', '_')}_{tf}_{ts}_{direction}"
        cards.append(
            _make_queue_card(
                card_id, sym, cid, name, tf, ts, direction,
                anchor_map[sid_full], entry_p, det["sl_price"], det["stop_dist"], tick, rv, det,
            )
        )
        seen_card_keys.add((sym, tf, ts))

    # 18 Stratified Blind Cards: 9 WithRiver + 9 InsideTangle across all 9 TFs (0 overlap with run159..run169)
    rng = random.Random(2026112171)
    fresh_pool: List[Dict[str, Any]] = []
    for item in candidate_pool:
        sym, tf, ts = item["symbol"], item["timeframe"], int(item["signal_time"])
        if (sym, tf, ts) in prior_events or (sym, tf, ts) in seen_card_keys:
            continue
        tf_sec = core.TF_SECONDS.get(tf, 3600)
        if any(psym == sym and ptf == tf and abs(pts - ts) <= 3 * tf_sec for psym, ptf, pts in prior_events):
            continue
        fresh_pool.append(item)

    rng.shuffle(fresh_pool)
    used_sym_tf: Set[Tuple[str, str]] = set()
    chosen_blind: List[Dict[str, Any]] = []
    for rv_bucket in ("WithRiver", "InsideTangle"):
        for tf in TFS:
            want_dir = "long" if (len(chosen_blind) % 2 == 0) else "short"
            cands = [x for x in fresh_pool if x["river_state"] == rv_bucket and x["timeframe"] == tf and (x["symbol"], x["timeframe"]) not in used_sym_tf and (x["symbol"], x["timeframe"], int(x["signal_time"])) not in seen_card_keys]
            if not cands:
                cands = [x for x in fresh_pool if x["river_state"] == rv_bucket and x["timeframe"] == tf and (x["symbol"], x["timeframe"], int(x["signal_time"])) not in seen_card_keys]
            cands_dir = [x for x in cands if x["direction"] == want_dir]
            pick = cands_dir[0] if cands_dir else (cands[0] if cands else None)
            if pick is None:
                cands_any = [x for x in fresh_pool if x["river_state"] == rv_bucket and (x["symbol"], x["timeframe"], int(x["signal_time"])) not in seen_card_keys]
                if not cands_any:
                    cands_any = [x for x in fresh_pool if (x["symbol"], x["timeframe"], int(x["signal_time"])) not in seen_card_keys]
                pick = cands_any[0]
            chosen_blind.append(pick)
            seen_card_keys.add((pick["symbol"], pick["timeframe"], int(pick["signal_time"])))
            used_sym_tf.add((pick["symbol"], pick["timeframe"]))

    for item in chosen_blind:
        det = item["metrics"]
        sym, tf, ts, direction = item["symbol"], item["timeframe"], int(item["signal_time"]), item["direction"]
        shape_lbl = "鸭鼻孔浅弯" if det["shallow_s"] else ("鸭鼻孔穿中线" if det["crossed_m"] else "鸭鼻孔弯谷")
        trig_lbl = "+".join(t.split("_")[0] for t in det["trig_tags"])
        role = f"DuckHead·{item['river_state']}·{shape_lbl}·{trig_lbl}·{tf}"
        card_id = f"R171_DuckHeadSens_{sym.replace('KQ.i@', '').replace('.', '_')}_{tf}_{ts}_{direction}"
        cards.append(
            _make_queue_card(
                card_id, sym, item["contract_id"], item["name"], tf, ts, direction,
                role, item["entry_price"], item["sl_price"], item["risk_points"], item["tick_size"],
                item["river_state"], det,
            )
        )

    queue_doc = {
        "queue_id": QUEUE_ID,
        "title": QUEUE_TITLE,
        "generated_at": dt.datetime.now(TZ_SH).isoformat(timespec="seconds"),
        "note": "Run 171 F3_DuckHead_v4 MA(5,10,20,35) Zero-Magic Round-4 Queue (2 fresh anchors S-0388/S-0060 + 18 NonCR stratified blind cards, 0 overlap with run159..run170, D-59 positions=[])",
        "signals": cards,
        "positions": [],
    }
    QUEUE_PATH.write_text(json.dumps(queue_doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (RUN_DIR / "workbench_queue_run171_duckhead_r4.json").write_text(
        json.dumps(queue_doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    rev = mr.ModelReview(PROJECT_ROOT, STRAT_V2_ROOT)
    q_list = rev.research_queue_cards(QUEUE_ID)
    assert len(q_list["cards"]) == 20, f"Expected 20 cards, got {len(q_list['cards'])}"
    checked_ok = 0
    r_none_ok = 0
    for c_item in cards:
        cid = c_item["signal_id"]
        res = rev.research_queue_card(QUEUE_ID, cid)
        assert res["event"]["id"] == cid
        if res["model"]["R"] is None:
            r_none_ok += 1
        checked_ok += 1
    assert checked_ok == 20 and r_none_ok == 20

    overlap_cnt = sum(
        1 for c_item in cards[2:]
        if (c_item["symbol"], c_item["timeframe"], int(c_item["signal_time"])) in prior_events
    )
    assert overlap_cnt == 0, f"Queue overlap detected: {overlap_cnt}"

    manifest = [
        {
            "idx": i + 1,
            "type": "锚点" if i < 2 else "盲审",
            "signal_id": c_item["signal_id"],
            "symbol": c_item["symbol"],
            "name": c_item["name"],
            "tf": c_item["timeframe"],
            "direction": c_item["direction"],
            "signal_dt": fmt_ui_dt(int(c_item["signal_time"])),
            "river_state": c_item["metrics"]["river_state"],
            "pair_role": c_item["pair_role"],
            "s1_s2": f"{c_item['metrics']['s1_len']}/{c_item['metrics']['s2_len']}",
            "stop_ticks": c_item["stop_ticks"],
            "stop_atr": c_item["metrics"]["stop_atr"],
        }
        for i, c_item in enumerate(cards)
    ]
    return {
        "queue_id": QUEUE_ID,
        "queue_path": str(QUEUE_PATH.relative_to(PROJECT_ROOT)),
        "cards_count": len(cards),
        "model_review_ok_count": checked_ok,
        "r_none_count": r_none_ok,
        "overlap_with_r1_to_r170_count": overlap_cnt,
        "manifest": manifest,
    }


def main() -> None:
    t_start = time.time()
    script_bytes = Path(__file__).read_bytes()
    sha12 = hashlib.sha256(script_bytes).hexdigest()[:12]
    deps = ssl._get_frozen_scan_deps()
    cost_table = deps["cost_table"]

    print("[Run 171] Step P0: AST purity, causality, mirror symmetry, 2d alignment & core_v1...", flush=True)
    p0_res = run_p0_checks(cost_table)
    print(f"  P0 OK: {p0_res}", flush=True)

    print("[Run 171] Step P1: 12-sample bar-by-bar anatomy, R170(20)/R169(20)/R166(20)/R165(12)/R1~R5(47) audits & STR-V2-0012 recall...", flush=True)
    p1_res = run_p1_anatomy_and_recall(cost_table)
    print(f"  P1 Core 9 J==0 counts: {p1_res['counts_j0_out_of_9']}", flush=True)
    print(f"  P1 R170 20-card audit M1: {p1_res['r170_round3_20_audit']['summary']['DuckHeadSens']['j0']}", flush=True)
    print(f"  P1 R169 20-card audit M1: {p1_res['r169_round2_20_audit']['summary']['DuckHeadSens']['j0']}", flush=True)
    print(f"  P1 R166 20-card audit M1: {p1_res['r166_round1_20_audit']['summary']['DuckHeadSens']['j0']}", flush=True)
    print(f"  P1 OOS Blind M1 J==0: {p1_res['combined_oos_blind_m1_j0']}", flush=True)

    print("[Run 171] Step P2: Design_2025_2026 zero-P&L 15x9 scan...", flush=True)
    p2_res, cand_pool = run_p2_design_scan(cost_table)
    print(f"  P2 Design scan: {p2_res['m1_total_events']} events ({p2_res['m1_per_side_rate_pct']}%/side, CR={p2_res['counter_river_events']})", flush=True)

    print("[Run 171] Step P3: Exporting & verifying 20-card Round-4 spoiler-free queue...", flush=True)
    p3_res = export_round2_queue(p1_res, cand_pool, cost_table)
    print(f"  P3 Queue OK: {p3_res['queue_id']} ({p3_res['model_review_ok_count']}/20 OK, overlap={p3_res['overlap_with_r1_to_r170_count']})", flush=True)

    elapsed = round(time.time() - t_start, 2)
    results = {
        "run_id": 171,
        "run_dir": RUN_DIR.name,
        "script": Path(__file__).name,
        "script_sha12": sha12,
        "generated_at": dt.datetime.now(TZ_SH).isoformat(timespec="seconds"),
        "elapsed_sec": elapsed,
        "data_cutoff": DATA_CUTOFF,
        "design_start": DESIGN_START,
        "val_look_count_increment": 0,
        "mt4_look_count_increment": 0,
        "d59_zero_pnl": True,
        "pure_sma_zero_ema": True,
        "subagent_reverify_skipped_per_user": True,
        "p0_checks": p0_res,
        "p1_anatomy_and_recall": p1_res,
        "p2_design_scan": p2_res,
        "p3_queue": p3_res,
    }
    (RUN_DIR / "results.json").write_text(json.dumps(results, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (RUN_DIR / "queue_manifest_r4.json").write_text(json.dumps(p3_res["manifest"], ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"[Run 171] Completed in {elapsed}s -> results.json written.", flush=True)


if __name__ == "__main__":
    main()
