#!/usr/bin/env python3
"""
Run 134 (Explore · New Route H-30 / Idea #26):
  Pool 1 (MA35-50-60 Firm Trend Spine) Zero-Constant Three-Branch Pullback Router,
  Youth Window Ordinal ("dip20_ord=1") Ablation, Cross-Timeframe Relay, and Exit Pairing.

Strict rules:
  - D-68: Zero newly tuned magic numbers in entry/routing/youth filters (only sign/slope/order/structure).
  - Causal alignment: bar close ts = open_ts + TF_CLOSE_OFFSET[tf] <= CUTOFF_TS (2026-11-17 08:00:00).
  - Higher-TF relay lookup uses strictly closed HTF bars (`htf_tc <= tc[j]`).
  - Independent self-check: 50-point causal truncation (0 diffs), mirror symmetry (0 diffs),
    16 STR-V2-0012 sample verification & S-0520 MA35-breach counterexample rejection.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import importlib.util
import json
import os
import sys
import time
import warnings
from collections import defaultdict
from multiprocessing import Pool
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

warnings.filterwarnings("ignore", category=RuntimeWarning)

RUN_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = RUN_DIR.parent.parent.parent
LIVE_DIR = PROJECT_ROOT / "live_monitor"
UI_DIR = PROJECT_ROOT / "research-ui"
RUN123_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-17_123_S趋势三阶段多定义按配对周期分布与多均线展开确定性入场及独立账户年化验证_antigravity"
RUN124_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-17_124_MA20顺势直线与MA35圆弧加速及快线回调重穿3m至60m全品种回测_antigravity_explore"
RUN125_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-17_125_S趋势普适三线脊梁直线律与MA30至MA120一至四手分层验证_antigravity_explore"
RUN128_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-17_128_四槽位积木矩阵正交回测与周期对下钻S趋势阶梯保本立档_antigravity_explore"
RUN131_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-18_131_暴利大单与打脸单推进力对决及分仓滚动与超短分型回测_antigravity_explore"
RUN132_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-18_132_无参数回调谷状态机与几何位置比及延续失败离场对决_antigravity_explore"
RUN133_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-18_133_回调谷状态机次高谷底切分修复与零常数超短及Run48_D6立档_antigravity_explore"
SAMPLE_INTAKE_DIR = PROJECT_ROOT / "strategy-research-v2" / "MR-模型复盘"

for p in (PROJECT_ROOT, LIVE_DIR, UI_DIR, RUN123_DIR, RUN124_DIR, RUN125_DIR, RUN128_DIR, RUN131_DIR, RUN132_DIR, RUN133_DIR, SAMPLE_INTAKE_DIR):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import run123_strend_3stage_and_standalone_accounts as r123  # noqa: E402
import run124_ma20_straight_ma35_arc_small_tf_explore as r124  # noqa: E402
import run125_universal_spine_and_1to4_lots_explore as r125  # noqa: E402
import run128_lego_matrix_and_fractal_strend_explore as r128  # noqa: E402
import run131_fat_tail_push_split_roll_and_3m5m_sniper_explore as r131  # noqa: E402
import run132_zero_param_valley_geometry_and_cont_fail_explore as r132  # noqa: E402
import run133_subvalley_reset_and_shadow_d65_benchmark_explore as r133  # noqa: E402
import sample_intake as si  # noqa: E402

core = r123.core
CUTOFF_STR = r131.CUTOFF_STR
CUTOFF_TS = r131.CUTOFF_TS
SPLIT_2025_TS = r131.SPLIT_2025_TS
FORWARD_FREEZE_TS = r131.FORWARD_FREEZE_TS
SMALL_TFS_SET = r131.SMALL_TFS_SET
LOWCOST6_ROOTS = r131.LOWCOST6_ROOTS

LOAD_TFS: Tuple[str, ...] = ("3m", "5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d", "2d")
HTF_MAP: Dict[str, str] = {
    "3m": "15m", "5m": "30m", "10m": "60m", "15m": "60m",
    "30m": "120m", "60m": "240m", "120m": "1d", "240m": "1d", "1d": "2d",
}

SAMPLES_POOL1: Tuple[Tuple[str, str], ...] = (
    ("B1", "S-0499"), ("B1", "S-0521"), ("B1", "S-0522"),
    ("B2", "S-0500"), ("B2", "S-0498"), ("B2", "S-0175"), ("B2", "S-0523"), ("B2", "S-0374"),
    ("B2_CE", "S-0520"),
    ("B3A", "S-0011"), ("B3A", "S-0376"), ("B3A", "S-0325"),
    ("B3B", "S-0510"), ("B3B", "S-0005"), ("B3B", "S-0265"),
    ("OPT_CE", "S-0324"),
)


def _ensure_ma50(ch: Dict[str, Any]) -> None:
    c = ch["c"]
    for p in (3, 5, 10, 20, 35, 50, 60, 120, 168, 300):
        if p not in ch["ma"]:
            cs = np.cumsum(np.insert(c, 0, 0.0))
            arr = np.full(len(c), np.nan, dtype=float)
            if len(c) >= p:
                arr[p - 1:] = (cs[p:] - cs[:-p]) / float(p)
            ch["ma"][p] = arr


def compute_pool1_state_series(ch: Dict[str, Any], side: int) -> Tuple[np.ndarray, np.ndarray]:
    """Return `(pool1_hold_mask, pool1_youth_mask)` at each closed bar for causal HTF relay lookup."""
    _, _, _, c, atr, ma = r132._mirror_chart_arrays(ch, side)
    m5, m20, m35, m50, m60 = ma[5], ma[20], ma[35], ma[50], ma[60]
    n = len(c)
    hold_mask = np.zeros(n, dtype=bool)
    youth_mask = np.zeros(n, dtype=bool)
    age_35_50 = 0
    dip20_ord = 0
    in_dip20 = False
    for j in range(61, n):
        m35_j, m50_j, m60_j = float(m35[j]), float(m50[j]), float(m60[j])
        if not (np.isfinite(m60_j) and np.isfinite(m60[j - 5]) and m35_j > m50_j):
            age_35_50 = 0
            dip20_ord = 0
            in_dip20 = False
            continue
        age_35_50 += 1
        if float(m5[j]) < float(m20[j]):
            if not in_dip20:
                dip20_ord += 1
                in_dip20 = True
        else:
            in_dip20 = False

        firm_now = (m35_j > float(m35[j - 1])) and (m50_j > float(m50[j - 1])) and (m60_j > float(m60[j - 1]))
        if firm_now:
            hold_mask[j] = True
            expand_5b = (m35_j - m60_j) > (float(m35[j - 5]) - float(m60[j - 5]))
            accel_d35 = (m35_j - float(m35[j - 1])) > (float(m35[j - 5]) - float(m35[j - 6]))
            if dip20_ord <= 1 and (expand_5b or accel_d35):
                youth_mask[j] = True
    return hold_mask, youth_mask


def scan_pool1_ma35_60(
    ch: Dict[str, Any],
    tick: float,
    side: int,
    *,
    min_j: int = 125,
) -> List[Dict[str, Any]]:
    """
    Strictly causal O(N) Zero-Constant Pool 1 (MA35-50-60) Multi-Branch Scanner:
      Layer 1 (`Pool 1 Firm Spine`):
        - MA35 > MA50 (allows early onset before MA50 crosses MA60);
        - At trigger j: dMA35 > 0, dMA50 > 0, dMA60 > 0, C > MA35;
        - Inside pullback wave: dMA35 > 0 unbroken AND min(MA3, MA5) > MA35 (rejects S-0520 breach).
      Layer 2 (Zero-Constant Pullback Corridor Routing):
        - `B1_MA20Firm_Dip20_35`: MA20 slope > 0 unbroken, fast MA dipped < MA20 (stays > MA35), triggers
          when MA3 reclaims MA20 OR pro-trend candle closes > MA20 while piercing {3,5,10,20}; stop = dip valley.
        - `B2A_MA20Bent_Cross20`: MA20 slope turned <= 0 during dip (< MA20, > MA35), triggers on first
          pro-trend reclaim (MA5 crosses MA20 OR single candle closes > MA20 piercing {3,5,10,20}); stop = dip valley.
        - `B2B_MA20Bent_SubV`: After `MA5 > MA20` & `dMA20 > 0` recovery from B2 dip, first micro-dip below
          MA5 reclaimed via pro-trend pierce/cross (`MA3 > MA5`); stop = micro sub-valley `sub_C`.
        - `B3A_Dip10_20_Stack`: Pool 1 + Pool 2 (dMA20 > 0 unbroken, MA5 > MA20), fast MA dipped into
          MA10~MA20 (`< MA10`), triggers on `MA3 > MA10` or pro-trend candle piercing {3,5,10}; stop = shallow dip valley.
        - `B3B_Above10_Rainbow`: Pool 1 + Pool 2 + Pool 3 all holding (`m5 > m10 > m20 > m35 > m50`,
          `dMA10, dMA20, dMA35 > 0`), price micro-dips `<= MA5` (above MA10~MA20) & resumes piercing MA5 with
          pro-trend body > adverse wick and accelerating MA5/10 (`S-0510`, `S-0005`, `S-0265`); stop = `sub_C`.
    """
    o, h, l, c, atr, ma = r132._mirror_chart_arrays(ch, side)
    m3, m5, m10, m20, m35, m50, m60 = ma[3], ma[5], ma[10], ma[20], ma[35], ma[50], ma[60]
    n = len(c)
    out: List[Dict[str, Any]] = []
    if n <= max(70, min_j):
        return out

    # Trend age / dip ordinal state
    age_35_50 = 0
    dip20_ord = 0
    dip10_ord = 0
    in_dip20_ord = False
    in_dip10_ord = False

    # Active deep dip tracker (Branches B1 & B2)
    deep_active = False
    deep_broke_m35 = False
    deep_d35_bent = False
    deep_ma20_bent = False
    deep_low = float("inf")
    deep_fired_b1 = False
    deep_fired_b2a = False
    b2_reclaimed_waiting_b2b = False
    b2b_sub_low = float("inf")
    b2b_dipped_m5 = False

    # Active shallow dip tracker (Branch B3A: MA10~MA20 corridor)
    sh_active = False
    sh_low = float("inf")
    sh_d20_bent = False
    sh_d35_bent = False
    sh_fired = False

    # Grand Rainbow sub-valley tracker (Branch B3B: above MA10)
    rb_sub_active = False
    rb_sub_C = float("inf")
    rb_sub_bounce_hi = float("-inf")
    rb_had_below_m5 = False

    def _reset_all() -> None:
        nonlocal deep_active, deep_broke_m35, deep_d35_bent, deep_ma20_bent, deep_low
        nonlocal deep_fired_b1, deep_fired_b2a, b2_reclaimed_waiting_b2b, b2b_sub_low, b2b_dipped_m5
        nonlocal sh_active, sh_low, sh_d20_bent, sh_d35_bent, sh_fired
        nonlocal rb_sub_active, rb_sub_C, rb_sub_bounce_hi, rb_had_below_m5
        deep_active = False
        deep_broke_m35 = False
        deep_d35_bent = False
        deep_ma20_bent = False
        deep_low = float("inf")
        deep_fired_b1 = False
        deep_fired_b2a = False
        b2_reclaimed_waiting_b2b = False
        b2b_sub_low = float("inf")
        b2b_dipped_m5 = False
        sh_active = False
        sh_low = float("inf")
        sh_d20_bent = False
        sh_d35_bent = False
        sh_fired = False
        rb_sub_active = False
        rb_sub_C = float("inf")
        rb_sub_bounce_hi = float("-inf")
        rb_had_below_m5 = False

    for j in range(61, n):
        atr_j = float(atr[j])
        m3j, m5j, m10j, m20j, m35j, m50j, m60j = (
            float(m3[j]), float(m5[j]), float(m10[j]), float(m20[j]), float(m35[j]), float(m50[j]), float(m60[j])
        )
        if not (np.isfinite(atr_j) and atr_j > 0.0 and np.isfinite(m60j) and np.isfinite(m60[j - 5])):
            age_35_50 = 0
            dip20_ord = 0
            dip10_ord = 0
            in_dip20_ord = False
            in_dip10_ord = False
            _reset_all()
            continue

        if m35j <= m50j:
            age_35_50 = 0
            dip20_ord = 0
            dip10_ord = 0
            in_dip20_ord = False
            in_dip10_ord = False
            _reset_all()
            continue

        age_35_50 += 1
        if m5j < m20j:
            if not in_dip20_ord:
                dip20_ord += 1
                in_dip20_ord = True
        else:
            in_dip20_ord = False

        if m3j < m10j:
            if not in_dip10_ord:
                dip10_ord += 1
                in_dip10_ord = True
        else:
            in_dip10_ord = False

        oj, hj, lj, cj = float(o[j]), float(h[j]), float(l[j]), float(c[j])
        dm3 = m3j - float(m3[j - 1])
        dm5 = m5j - float(m5[j - 1])
        dm5_prev = float(m5[j - 1]) - float(m5[j - 2])
        dm10 = m10j - float(m10[j - 1])
        dm10_prev = float(m10[j - 1]) - float(m10[j - 2])
        dm20 = m20j - float(m20[j - 1])
        dm35 = m35j - float(m35[j - 1])
        dm50 = m50j - float(m50[j - 1])
        dm60 = m60j - float(m60[j - 1])

        pro_bar = cj > oj
        body = abs(cj - oj)
        lower_wick = max(0.0, min(oj, cj) - lj)
        pierced_20 = sum(1 for val in (m3j, m5j, m10j, m20j) if lj <= val <= hj and cj > val)
        pierced_10 = sum(1 for val in (m3j, m5j, m10j) if lj <= val <= hj and cj > val)

        pool1_firm_now = (dm35 > 0.0) and (dm50 > 0.0) and (dm60 > 0.0) and (cj > m35j)
        expand_5b = (m35j - m60j) > (float(m35[j - 5]) - float(m60[j - 5]))
        accel_d35 = dm35 > (float(m35[j - 5]) - float(m35[j - 6]))
        youth_spine = expand_5b or accel_d35

        def _emit(branch: str, sl_raw: float) -> None:
            if j < min_j:
                return
            sl_p = (sl_raw - tick) if side == 1 else -(sl_raw - tick)
            entry_p = cj if side == 1 else -cj
            risk = abs(entry_p - sl_p)
            if risk <= tick:
                return
            stop_atr = risk / atr_j
            if branch == "B3B":
                y_tag = "Youth_Ord1" if (dip20_ord <= 1 and dip10_ord <= 1 and youth_spine) else ("Youth_Early" if (dip20_ord <= 1 and dip10_ord <= 2 and youth_spine) else "Aged_Late")
            else:
                y_tag = "Youth_Ord1" if (dip20_ord <= 1 and youth_spine) else ("Youth_Early" if (dip20_ord <= 2 and youth_spine) else "Aged_Late")
            out.append({
                "j": j,
                "side": side,
                "branch": branch,
                "entry_p": entry_p,
                "sl_p": sl_p,
                "risk": risk,
                "stop_ticks": risk / tick,
                "stop_atr": stop_atr,
                "age_35_50": age_35_50,
                "dip20_ord": dip20_ord,
                "dip10_ord": dip10_ord,
                "youth_spine": youth_spine,
                "youth_strict": (dip20_ord <= 1 and (dip10_ord <= 2 if branch == "B3B" else True) and youth_spine),
                "youth_tag": y_tag,
                "rv": r123.compute_river_state_ch(ch, j, side),
            })

        # --- 1. Deep Pullback State (B1 & B2: fast MA enters < MA20, must hold > MA35) ---
        in_deep_zone = (m3j < m20j) or (m5j < m20j) or (float(m3[j - 1]) < float(m20[j - 1]))
        if not deep_active:
            if (m3j < m20j or m5j < m20j) and (m3j > m35j and m5j > m35j) and dm35 > 0.0:
                deep_active = True
                deep_broke_m35 = False
                deep_d35_bent = False
                deep_ma20_bent = (dm20 <= 0.0)
                deep_low = min(lj, float(l[j - 1]))
                deep_fired_b1 = False
                deep_fired_b2a = False
                b2_reclaimed_waiting_b2b = False
        else:
            deep_low = min(deep_low, lj)
            if m3j <= m35j or m5j <= m35j:
                deep_broke_m35 = True
            if dm35 <= 0.0:
                deep_d35_bent = True
            if dm20 <= 0.0:
                deep_ma20_bent = True

            if pool1_firm_now and (not deep_broke_m35) and (not deep_d35_bent):
                # Branch 1: MA20 never bent, fast dip into 20..35, reclaim MA20 via MA3xMA20 or 4-MA pierce
                if not deep_ma20_bent and (not deep_fired_b1) and pro_bar and cj > m20j:
                    reclaim_b1 = (m3j > m20j and float(m3[j - 1]) <= float(m20[j - 1])) or (pierced_20 >= 4)
                    if reclaim_b1:
                        _emit("B1", deep_low)
                        deep_fired_b1 = True
                # Branch 2A: MA20 bent during dip, direct reclaim cross (MA5xMA20 or 4-MA pierce closing > MA20)
                if deep_ma20_bent and (not deep_fired_b2a) and pro_bar and cj > m20j:
                    reclaim_b2a = (m5j > m20j and float(m5[j - 1]) <= float(m20[j - 1])) or (pierced_20 >= 4)
                    if reclaim_b2a:
                        _emit("B2A", deep_low)
                        deep_fired_b2a = True
                        b2_reclaimed_waiting_b2b = True
                        b2b_sub_low = lj
                        b2b_dipped_m5 = False

            # End deep pullback tracking once MA5 & MA3 cleanly reclaimed above MA20 (unless waiting for B2B)
            if (m3j > m20j and m5j > m20j and float(m5[j - 1]) > float(m20[j - 1])) or deep_broke_m35:
                if deep_broke_m35:
                    b2_reclaimed_waiting_b2b = False
                deep_active = False

        # Branch 2B: First micro-dip below MA5 after B2 reclaim while MA20 recovered positive slope
        if b2_reclaimed_waiting_b2b:
            if m5j <= m35j or m3j <= m35j:
                b2_reclaimed_waiting_b2b = False
            else:
                if lj < m5j or cj < m5j or m3j < m5j:
                    b2b_dipped_m5 = True
                    b2b_sub_low = min(b2b_sub_low, lj)
                elif b2b_dipped_m5 and dm20 > 0.0 and pool1_firm_now and pro_bar and cj > m5j and cj > m20j:
                    if (m3j > m5j) and (dm3 > 0.0 and dm5 > 0.0):
                        _emit("B2B", b2b_sub_low)
                        b2_reclaimed_waiting_b2b = False

        # --- 2. Shallow Pullback State (Branch B3A: dipped into MA10~MA20 without entering < MA20) ---
        both_above_20 = (m3j > m20j) and (m5j > m20j)
        if not both_above_20 or deep_active:
            sh_active = False
        else:
            if not sh_active:
                if (m3j < m10j or m5j < m10j) and dm20 > 0.0 and dm35 > 0.0:
                    sh_active = True
                    sh_low = min(lj, float(l[j - 1]))
                    sh_d20_bent = (dm20 <= 0.0)
                    sh_d35_bent = (dm35 <= 0.0)
                    sh_fired = False
            else:
                sh_low = min(sh_low, lj)
                if dm20 <= 0.0:
                    sh_d20_bent = True
                if dm35 <= 0.0:
                    sh_d35_bent = True
                if pool1_firm_now and (not sh_d20_bent) and (not sh_d35_bent) and (not sh_fired) and pro_bar and cj > m10j and cj > m5j:
                    reclaim_3a = (m3j > m10j and float(m3[j - 1]) <= float(m10[j - 1])) or (pierced_10 >= 3)
                    if reclaim_3a:
                        _emit("B3A", sh_low)
                        sh_fired = True
                if (m3j > m10j and m5j > m10j and float(m3[j - 1]) > float(m10[j - 1])):
                    sh_active = False

        # --- 3. Grand Rainbow 4-Pool Stack (Branch B3B: price/MA stays above MA10, micro pause near MA5) ---
        grand_rainbow = (
            pool1_firm_now and dm20 > 0.0 and dm10 > 0.0
            and (m5j > m10j) and (m10j > m20j) and (m20j > m35j) and (m35j > m50j)
            and (m3j >= m10j)
        )
        if not grand_rainbow:
            rb_sub_active = False
            rb_had_below_m5 = False
        else:
            if lj <= m5j or m3j < m5j:
                if not rb_sub_active:
                    rb_sub_active = True
                    rb_sub_C = lj
                    rb_sub_bounce_hi = float("-inf")
                    rb_had_below_m5 = (cj <= m5j or lj < m5j)
                else:
                    rb_sub_C = min(rb_sub_C, lj)
                    if cj <= m5j or lj < m5j:
                        rb_had_below_m5 = True
            elif rb_sub_active:
                rb_sub_bounce_hi = max(rb_sub_bounce_hi, hj)

            if rb_sub_active and rb_had_below_m5 and pro_bar and body > lower_wick and cj > m5j:
                pierce_m5 = (lj <= m5j < cj) or (m3j > m5j and float(m3[j - 1]) <= float(m5[j - 1]))
                if pierce_m5 and (dm5 > max(0.0, dm5_prev)) and (dm10 > max(0.0, dm10_prev)):
                    _emit("B3B", min(rb_sub_C, lj))
                    rb_sub_active = False
                    rb_had_below_m5 = False

    return out


def run_self_checks(cost_table: Dict[str, Dict[str, float]]) -> Dict[str, Any]:
    """Verify 50-point zero lookahead, mirror symmetry, and 16 STR-V2-0012 samples."""
    bars = core.load_bars("KQ.i@SHFE.ni", "3m", data_cutoff=CUTOFF_STR, limit=200000)
    off = r123.TF_CLOSE_OFFSET["3m"]
    bars = sorted([b for b in bars if int(b["time"]) + off <= CUTOFF_TS], key=lambda b: int(b["time"]))
    ch_full = r123.prepare_chart_arrays(bars)
    _ensure_ma50(ch_full)
    tick_ni = float(cost_table["SHFE.ni"]["tick"])

    # 1. Causal truncation check (50 random cut points)
    sigs_full_p = scan_pool1_ma35_60(ch_full, tick_ni, 1, min_j=125)
    sigs_full_m = scan_pool1_ma35_60(ch_full, tick_ni, -1, min_j=125)
    map_p = {(int(s["j"]), s["branch"]): (round(s["sl_p"], 6), s["dip20_ord"], s["youth_strict"]) for s in sigs_full_p}
    map_m = {(int(s["j"]), s["branch"]): (round(s["sl_p"], 6), s["dip20_ord"], s["youth_strict"]) for s in sigs_full_m}
    rng = np.random.default_rng(134)
    ks = sorted(set(rng.integers(max(200, len(bars) - 2500), len(bars) - 5, size=50).tolist()))
    trunc_diffs = 0
    for k in ks:
        sub_ch = r123.prepare_chart_arrays(bars[: k + 1])
        _ensure_ma50(sub_ch)
        sp = {(int(s["j"]), s["branch"]): (round(s["sl_p"], 6), s["dip20_ord"], s["youth_strict"])
              for s in scan_pool1_ma35_60(sub_ch, tick_ni, 1, min_j=125) if int(s["j"]) <= k}
        sm = {(int(s["j"]), s["branch"]): (round(s["sl_p"], 6), s["dip20_ord"], s["youth_strict"])
              for s in scan_pool1_ma35_60(sub_ch, tick_ni, -1, min_j=125) if int(s["j"]) <= k}
        exp_p = {key: val for key, val in map_p.items() if key[0] <= k}
        exp_m = {key: val for key, val in map_m.items() if key[0] <= k}
        if sp != exp_p or sm != exp_m:
            trunc_diffs += 1

    # 2. Mirror symmetry check
    bars_mir = [
        {"open": -float(b["open"]), "high": -float(b["low"]), "low": -float(b["high"]),
         "close": -float(b["close"]), "time": b["time"], "volume": b.get("volume", 0)}
        for b in bars[:3000]
    ]
    ch_o = r123.prepare_chart_arrays(bars[:3000])
    ch_m = r123.prepare_chart_arrays(bars_mir)
    _ensure_ma50(ch_o)
    _ensure_ma50(ch_m)
    so = scan_pool1_ma35_60(ch_o, tick_ni, 1, min_j=125)
    sm = scan_pool1_ma35_60(ch_m, tick_ni, -1, min_j=125)
    sym_diffs = 0 if len(so) == len(sm) else abs(len(so) - len(sm))
    if sym_diffs == 0:
        for a, b in zip(so, sm):
            if (int(a["j"]), a["branch"], a["dip20_ord"], a["youth_strict"]) != (int(b["j"]), b["branch"], b["dip20_ord"], b["youth_strict"]):
                sym_diffs += 1
            if abs(a["sl_p"] + b["sl_p"]) > 1e-8:
                sym_diffs += 1

    # 3. 16 STR-V2-0012 sample verification
    s0012_dir = next((PROJECT_ROOT / "strategy-research-v2").glob("STR-V2-0012*"))
    sample_results: List[Dict[str, Any]] = []
    pos_hits = 0
    pos_total = 0
    s0520_rejected = True
    for grp, sid in SAMPLES_POOL1:
        smp = json.loads((s0012_dir / "系统记录/samples" / f"{sid}.json").read_text())
        meta = smp.get("research_meta", {})
        cid = smp.get("contract_id") or meta.get("contract_id") or ""
        tf = smp.get("timeframe") or meta.get("timeframe") or ""
        side_str = smp.get("direction") or meta.get("direction") or meta.get("manual_direction") or "long"
        side = 1 if side_str == "long" else -1
        j_ts = int(smp.get("main_judgment_time") or meta.get("main_judgment_time"))
        s_bars = si.load_sample_bars(smp, s0012_dir)
        times = [int(b["time"]) for b in s_bars]
        j_idx = times.index(j_ts) if j_ts in times else int(np.argmin([abs(t - j_ts) for t in times]))
        root_s = cid.split("@", 1)[-1]
        tick_s = float((cost_table.get(root_s) or {}).get("tick") or (max(1e-4, float(s_bars[j_idx]["close"]) * 1e-4)))
        ch_s = r123.prepare_chart_arrays(s_bars)
        _ensure_ma50(ch_s)
        sigs_s = scan_pool1_ma35_60(ch_s, tick_s, side, min_j=max(65, j_idx - 5))
        near = [s for s in sigs_s if abs(int(s["j"]) - j_idx) <= 2]
        near.sort(key=lambda s: abs(int(s["j"]) - j_idx))
        hit = bool(near)
        if grp not in ("B2_CE", "OPT_CE"):
            pos_total += 1
            if hit:
                pos_hits += 1
        if sid == "S-0520":
            s0520_rejected = not hit
        sample_results.append({
            "sid": sid, "group": grp, "cid": cid, "tf": tf, "side": side_str,
            "hit_j_pm2": hit,
            "matches": [
                {
                    "offset": int(m["j"]) - j_idx,
                    "branch": m["branch"],
                    "dip20_ord": int(m["dip20_ord"]),
                    "youth": bool(m["youth_strict"]),
                    "stop_atr": round(float(m["stop_atr"]), 2),
                }
                for m in near[:3]
            ],
        })

    if trunc_diffs != 0 or sym_diffs != 0:
        raise AssertionError(f"Self-check FAILED: trunc={trunc_diffs}, sym={sym_diffs}")

    return {
        "truncation_points": len(ks),
        "truncation_diffs": trunc_diffs,
        "symmetry_diffs": sym_diffs,
        "pos_hits": pos_hits,
        "pos_total": pos_total,
        "s0520_rejected": s0520_rejected,
        "samples": sample_results,
        "passed": True,
    }


def _tf_group(tf: str) -> str:
    if tf in ("120m", "240m", "1d", "2d"):
        return "Big_120m_2d"
    if tf in ("15m", "30m", "60m"):
        return "Mid_15m_60m"
    return "Small_3m_10m"


def process_symbol_worker(args: Tuple[str, Dict[str, float]]) -> Dict[str, Any]:
    root, cost_info = args
    sym = f"KQ.i@{root}"
    tick = float(cost_info["tick"])
    is_lowcost6 = root in LOWCOST6_ROOTS

    tf_bars: Dict[str, List[Dict[str, Any]]] = {}
    tf_ch: Dict[str, Dict[str, Any]] = {}
    tf_tc: Dict[str, np.ndarray] = {}
    htf_states: Dict[Tuple[str, int], Tuple[np.ndarray, np.ndarray]] = {}

    for tf in LOAD_TFS:
        raw = core.load_bars(sym, tf, data_cutoff=CUTOFF_STR, limit=1000000)
        off = r123.TF_CLOSE_OFFSET[tf]
        bars = sorted([b for b in raw if int(b["time"]) + off <= CUTOFF_TS], key=lambda b: int(b["time"]))
        if len(bars) < 140:
            continue
        tf_bars[tf] = bars
        tf_tc[tf] = np.array([int(b["time"]) + off for b in bars], dtype=np.int64)
        ch = r123.prepare_chart_arrays(bars)
        r124.ensure_extra_mas(ch, periods=r125.EXTRA_SPINE_MAS)
        r131._ensure_ma3(ch)
        _ensure_ma50(ch)
        # Ensure 120/168/300 for river attribution
        prep = core.prepare_series(bars, include_long_mas=True)
        core.ensure_long_mas(prep, (50, 120, 168, 300, 600))
        for p_l in (120, 168, 300):
            ch["ma"][p_l] = np.array([float(v) if v is not None else np.nan for v in prep["M"][p_l]], dtype=float)
        tf_ch[tf] = ch
        for sd in (1, -1):
            htf_states[(tf, sd)] = compute_pool1_state_series(ch, sd)

    pools: Dict[str, List[Dict[str, Any]]] = defaultdict(list)

    for tf in LOAD_TFS:
        if tf not in tf_bars:
            continue
        ch = tf_ch[tf]
        tc = tf_tc[tf]
        n = len(tf_bars[tf])
        grp = _tf_group(tf)
        is_small = tf in SMALL_TFS_SET
        htf = HTF_MAP.get(tf)
        htf_tc = tf_tc.get(htf) if htf else None

        for side in (1, -1):
            raw_sigs = scan_pool1_ma35_60(ch, tick, side, min_j=125)
            h_hold, h_youth = htf_states.get((htf, side), (None, None)) if htf else (None, None)

            for sig in raw_sigs:
                j_e = int(sig["j"])
                if j_e >= n - 1:
                    continue
                rk = float(sig["risk"])
                st_t = float(sig["stop_ticks"])
                cr_d57 = float(cost_info["d57_price"]) / max(rk, 1e-9)

                pass_14t = (not is_small) or (st_t + 1e-9 >= 14.0)
                pass_lc6 = is_lowcost6 and (tf in ("3m", "5m", "10m")) and (st_t + 1e-9 >= 8.0) and (cr_d57 <= 0.18 + 1e-9)
                if not (pass_14t or pass_lc6):
                    continue

                sl_p = float(sig["sl_p"])
                br = str(sig["branch"])
                y_strict = bool(sig["youth_strict"])
                d20 = int(sig["dip20_ord"])
                d10 = int(sig["dip10_ord"])
                y_tag = str(sig["youth_tag"])

                # Causal HTF lookup
                htf_hold_flag = False
                htf_youth_flag = False
                if htf_tc is not None and h_hold is not None:
                    hi = int(np.searchsorted(htf_tc, tc[j_e], side="right")) - 1
                    if hi >= 0:
                        htf_hold_flag = bool(h_hold[hi])
                        htf_youth_flag = bool(h_youth[hi])

                # Simulate 3 exits on exact same entry: StepBE (main), Wait3R, ContFail_D6
                ex_step = r128.sim_xch3_stepbe_causal(ch, j_e, n - 1, side, sl_p, rk, cost_info, tc, step_be=True)
                ex_wait = r128.sim_xch3_stepbe_causal(ch, j_e, n - 1, side, sl_p, rk, cost_info, tc, step_be=False)
                ex_d6 = r132.sim_cont_fail_split_causal(ch, j_e, n - 1, side, sl_p, rk, cost_info, tc, allow_roll=True)

                base = {
                    "sym": sym, "symbol": sym, "tf": tf, "micro_tf": tf, "pair": f"Pool1:{tf}",
                    "side": side, "j": j_e, "entry_close_ts": int(tc[j_e]), "tier": 1, "branch": br,
                    "dip20_ord": d20, "dip10_ord": d10, "youth_strict": y_strict, "youth_tag": y_tag,
                    "htf_hold": htf_hold_flag, "htf_youth": htf_youth_flag,
                }
                rec_step = {**base, **ex_step}
                rec_wait = {**base, **ex_wait}
                rec_d6 = {**base, **ex_d6}

                # Populate Standard >=14t pools
                if pass_14t:
                    # 1. Per-branch across All_TFs & TF group
                    pools[f"Br_{br}|All_TFs|StepBE"].append(rec_step)
                    pools[f"Br_{br}|{grp}|StepBE"].append(rec_step)
                    if br in ("B1", "B2A", "B2B"):
                        pools[f"Br_Deep20_35|{grp}|StepBE"].append(rec_step)
                        pools["Br_Deep20_35|All_TFs|StepBE"].append(rec_step)
                    if br in ("B3A", "B3B"):
                        pools[f"Br_Shallow10_20|{grp}|StepBE"].append(rec_step)
                        pools["Br_Shallow10_20|All_TFs|StepBE"].append(rec_step)

                    # Combined Pool1
                    pools["Pool1_All|All_TFs|StepBE"].append(rec_step)
                    pools[f"Pool1_All|{grp}|StepBE"].append(rec_step)
                    pools["Pool1_All|All_TFs|Wait3R"].append(rec_wait)
                    pools["Pool1_All|All_TFs|ContFail_D6"].append(rec_d6)
                    if grp == "Big_120m_2d":
                        pools["Pool1_All|Big_120m_2d|Wait3R"].append(rec_wait)
                        pools["Pool1_All|Big_120m_2d|ContFail_D6"].append(rec_d6)
                    elif grp == "Mid_15m_60m":
                        pools["Pool1_All|Mid_15m_60m|Wait3R"].append(rec_wait)
                        pools["Pool1_All|Mid_15m_60m|ContFail_D6"].append(rec_d6)
                    if tf in ("30m", "60m", "120m", "240m", "1d", "2d"):
                        pools["Pool1_Core30m_2d|StepBE"].append(rec_step)
                        pools["Pool1_Core30m_2d|Wait3R"].append(rec_wait)
                        pools["Pool1_Core30m_2d|ContFail_D6"].append(rec_d6)
                        if y_strict:
                            pools["Pool1_Youth_Core30m_2d|StepBE"].append(rec_step)
                            pools["Pool1_Youth_Core30m_2d|Wait3R"].append(rec_wait)
                            pools["Pool1_Youth_Core30m_2d|ContFail_D6"].append(rec_d6)

                    # 2. Youth Window Ablation ("青少年旺盛期" vs 老化回调)
                    if y_strict:
                        pools["Youth_Strict|All_TFs|StepBE"].append(rec_step)
                        pools[f"Youth_Strict|{grp}|StepBE"].append(rec_step)
                        if br in ("B1", "B2A", "B2B"):
                            pools["Youth_Strict_Deep20_35|All_TFs|StepBE"].append(rec_step)
                    else:
                        pools["Aged_Or_NoExpand|All_TFs|StepBE"].append(rec_step)
                        pools[f"Aged_Or_NoExpand|{grp}|StepBE"].append(rec_step)
                    if d20 >= 3 or (br == "B3B" and d10 >= 4):
                        pools["Aged_Ord3Plus|All_TFs|StepBE"].append(rec_step)
                    if dip_is_first := (d20 <= 1 and d10 <= 2):
                        pools["Youth_OrdOnly|All_TFs|StepBE"].append(rec_step)

                    # 3. Cross-TF Youth Relay Ablation
                    if htf is not None:
                        if htf_youth_flag:
                            pools["Relay_HTF_Youth|All_TFs|StepBE"].append(rec_step)
                            if br in ("B3A", "B3B"):
                                pools["Relay_HTF_Youth|Rainbow_B3|StepBE"].append(rec_step)
                        elif htf_hold_flag:
                            pools["Relay_HTF_HoldOnly|All_TFs|StepBE"].append(rec_step)
                            if br in ("B3A", "B3B"):
                                pools["Relay_HTF_HoldOnly|Rainbow_B3|StepBE"].append(rec_step)
                        else:
                            pools["Relay_HTF_Isolated|All_TFs|StepBE"].append(rec_step)
                            if br in ("B3A", "B3B"):
                                pools["Relay_HTF_Isolated|Rainbow_B3|StepBE"].append(rec_step)

                if pass_lc6:
                    pools["Pool1_All|LowCost6_Small|StepBE"].append(rec_step)
                    pools[f"Br_{br}|LowCost6_Small|StepBE"].append(rec_step)
                    if y_strict:
                        pools["Youth_Strict|LowCost6_Small|StepBE"].append(rec_step)
                    else:
                        pools["Aged_Or_NoExpand|LowCost6_Small|StepBE"].append(rec_step)

    return {"root": root, "pools": dict(pools)}


def render_report_md(res: Dict[str, Any]) -> str:
    sc = res["self_checks"]
    ev = res["pool_evals"]
    lines = [
        "# Run 134 探索报告：`Pool 1 (MA35-50-60)` 三分支回调 +「青少年旺盛期」序数窗 + 跨周期接力回测",
        "",
        f"- **数据截点 (`CUTOFF`)**：`{res['cutoff_str']}` · **脚本 SHA256**：`{res['script_sha256']}` · **耗时**：`{res['elapsed_sec']:.1f}s`",
        f"- **自检 (`PASS`)**：`50` 点因果截断差异=`{sc['truncation_diffs']}` / 镜像对称差异=`{sc['symmetry_diffs']}` / `14` 非期权正效样本命中 **`{sc['pos_hits']}/{sc['pos_total']}`** / 破 `MA35` 失败反例 `S-0520` 正确拒绝=`{sc['s0520_rejected']}`",
        "",
        "## 1. 16 份 `STR-V2-0012` 样本识别与反例隔离核验（预测 `P1`）",
        "| 样本编号 | 所属分支 | 合约 / 周期 / 方向 | 命中 (`J±2`) | 匹配明细 (`offset`, `branch`, `dip20_ord`, `youth`, `stop_atr`) |",
        "| :--- | :---: | :--- | :---: | :--- |",
    ]
    for s in sc["samples"]:
        lines.append(f"| `{s['sid']}` | `{s['group']}` | `{s['cid']} {s['tf']} {s['side']}` | `{s['hit_j_pm2']}` | `{s['matches']}` |")

    def _add_table(title: str, keys: Sequence[str]) -> None:
        lines.extend([
            "", f"## {title}",
            "| 实验池 (`D-65 K=1`) | 笔数 | 跨度 | `D-57` 年化 (`均R`) | `2t` 年化 (`SumR`) | 最大回撤 | `等15%DD` | 胜率 / 盈亏比 | `PF` | `Pre25` / `Des25-26` | 前向 `11-09` (`N/2tR`) |",
            "| :--- | ---: | ---: | :---: | :---: | ---: | ---: | :---: | ---: | :---: | :---: |",
        ])
        for k in keys:
            d = ev.get(k)
            if not d or d["Full"].get("n_trades", 0) == 0:
                continue
            f = d["Full"]
            n57, n2t = f["net_d57"], f["net2t"]
            p25 = d["Pre2025"].get("net_d57", {}).get("ann_ret_pct")
            d25 = d["Design_2025_2026"].get("net_d57", {}).get("ann_ret_pct")
            p_s = f"{p25:+.1f}%" if p25 is not None else "—"
            d_s = f"{d25:+.1f}%" if d25 is not None else "—"
            lines.append(
                f"| `{k}` | `{f['n_trades']}` | `{f['span_years']:.2f}y` | "
                f"**`{n57['ann_ret_pct']:+.2f}%`** (`{n57['avg_r']:+.3f}`) | `{n2t['ann_ret_pct']:+.2f}%` (`{n2t['sum_r']:+.1f}R`) | "
                f"`{n57['max_dd_pct']:.1f}%` | **`{n57['eq15_ann_pct']:+.2f}%`** | "
                f"`{n57['win_rate_pct']:.1f}% / {n57['payoff_ratio']:.2f}` | `{n57['profit_factor']:.2f}` | "
                f"`{p_s}` / `{d_s}` | `{d['fwd_n']} / {d['fwd_sum_2t_r']:+.2f}R` |"
            )

    _add_table("2. 三类回调五分支分拆（`B1 / B2A / B2B / B3A / B3B` · 预测 `P3`）", [
        "Br_B1|All_TFs|StepBE", "Br_B2A|All_TFs|StepBE", "Br_B2B|All_TFs|StepBE",
        "Br_B3A|All_TFs|StepBE", "Br_B3B|All_TFs|StepBE",
        "Br_Deep20_35|All_TFs|StepBE", "Br_Shallow10_20|All_TFs|StepBE",
        "Pool1_All|All_TFs|StepBE", "Pool1_All|Big_120m_2d|StepBE", "Pool1_All|Mid_15m_60m|StepBE",
        "Pool1_All|Small_3m_10m|StepBE", "Pool1_All|LowCost6_Small|StepBE",
        "Br_B1|Big_120m_2d|StepBE", "Br_B2A|Big_120m_2d|StepBE", "Br_B3A|Big_120m_2d|StepBE", "Br_B3B|Big_120m_2d|StepBE",
        "Br_B1|Mid_15m_60m|StepBE", "Br_B2A|Mid_15m_60m|StepBE", "Br_B3A|Mid_15m_60m|StepBE", "Br_B3B|Mid_15m_60m|StepBE",
        "Br_B1|LowCost6_Small|StepBE", "Br_B2A|LowCost6_Small|StepBE", "Br_B3A|LowCost6_Small|StepBE", "Br_B3B|LowCost6_Small|StepBE",
    ])
    _add_table("3.「青少年旺盛期 (`dip20_ord<=1 & 扩张/加速`)」vs 老化回调消融（预测 `P2`）", [
        "Youth_Strict|All_TFs|StepBE", "Youth_OrdOnly|All_TFs|StepBE", "Aged_Or_NoExpand|All_TFs|StepBE", "Aged_Ord3Plus|All_TFs|StepBE",
        "Youth_Strict|Big_120m_2d|StepBE", "Aged_Or_NoExpand|Big_120m_2d|StepBE",
        "Youth_Strict|Mid_15m_60m|StepBE", "Aged_Or_NoExpand|Mid_15m_60m|StepBE",
        "Youth_Strict|LowCost6_Small|StepBE", "Aged_Or_NoExpand|LowCost6_Small|StepBE",
        "Youth_Strict_Deep20_35|All_TFs|StepBE",
    ])
    _add_table("4. 跨周期青少年接力加成 & `30m~2d` 离场配对（预测 `P4`）", [
        "Relay_HTF_Youth|All_TFs|StepBE", "Relay_HTF_HoldOnly|All_TFs|StepBE", "Relay_HTF_Isolated|All_TFs|StepBE",
        "Relay_HTF_Youth|Rainbow_B3|StepBE", "Relay_HTF_HoldOnly|Rainbow_B3|StepBE", "Relay_HTF_Isolated|Rainbow_B3|StepBE",
        "Pool1_Core30m_2d|StepBE", "Pool1_Core30m_2d|Wait3R", "Pool1_Core30m_2d|ContFail_D6",
        "Pool1_Youth_Core30m_2d|StepBE", "Pool1_Youth_Core30m_2d|Wait3R", "Pool1_Youth_Core30m_2d|ContFail_D6",
        "Pool1_All|All_TFs|Wait3R", "Pool1_All|All_TFs|ContFail_D6",
    ])
    return "\n".join(lines)


def main() -> None:
    t0 = time.time()
    script_sha = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()[:12]
    cost_table = r123.load_full_cost_table()

    sc = run_self_checks(cost_table)
    print(
        f"Self-check PASS: pos_hits={sc['pos_hits']}/{sc['pos_total']}, "
        f"s0520_rejected={sc['s0520_rejected']}, trunc={sc['truncation_diffs']}, sym={sc['symmetry_diffs']}"
    )

    tasks = [(root, cost_table[root]) for root in sorted(cost_table.keys())]
    n_procs = min(8, os.cpu_count() or 4, len(tasks))
    with Pool(processes=n_procs) as pool:
        worker_outs = pool.map(process_symbol_worker, tasks)

    all_pools: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for w in worker_outs:
        for k, lst in w["pools"].items():
            all_pools[k].extend(lst)

    pool_evals: Dict[str, Any] = {}
    for k in sorted(all_pools.keys()):
        raw = all_pools[k]
        if not raw:
            continue
        t_a = min(int(t["entry_close_ts"]) for t in raw)
        fn, fwr, f2r = r131._forward_sum_2t(raw)
        pool_evals[k] = {
            "Full": r131._eval_split(raw, t_a, CUTOFF_TS),
            "Pre2025": r131._eval_split(raw, t_a, SPLIT_2025_TS - 1) if t_a < SPLIT_2025_TS else {"n_trades": 0},
            "Design_2025_2026": r131._eval_split(raw, max(t_a, SPLIT_2025_TS), CUTOFF_TS),
            "fwd_n": fn, "fwd_wr_pct": fwr, "fwd_sum_2t_r": f2r,
        }

    res = {
        "run": 134,
        "cutoff_str": CUTOFF_STR,
        "cutoff_ts": CUTOFF_TS,
        "forward_freeze_ts": FORWARD_FREEZE_TS,
        "script_sha256": script_sha,
        "elapsed_sec": round(time.time() - t0, 2),
        "self_checks": sc,
        "pool_evals": pool_evals,
    }
    out_json = RUN_DIR / "results_run134.json"
    out_md = RUN_DIR / "report.md"
    out_json.write_text(json.dumps(res, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    out_md.write_text(render_report_md(res) + "\n", encoding="utf-8")
    print(f"[Run 134] Completed in {res['elapsed_sec']:.1f}s -> {out_json.name} & {out_md.name}")


if __name__ == "__main__":
    main()
