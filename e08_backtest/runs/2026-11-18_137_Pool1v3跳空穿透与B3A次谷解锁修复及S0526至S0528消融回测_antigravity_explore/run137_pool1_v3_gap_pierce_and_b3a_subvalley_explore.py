#!/usr/bin/env python3
"""
Run 137 (Explore · H-30 Phase 3):
  1. Pool 1 v3 zero-constant fixes derived from STR-V2-0012/S-0526, S-0527, S-0528:
     - Fix A (S-0526): Gap-inclusive sweep range `min(lj, c[j-1])` in `pierced_anc` / `pierced_in`.
     - Fix B (S-0527): B3A shallow-corridor sub-valley reset (`if sh_fired and lj < sh_low: sh_fired = False`).
  2. Strict causal truncation (150 pts = 0 diff), mirror symmetry (0 diff), 17/17 positive + S-0520 reject,
     and full STR-V2-0012 entry sample recall (V0 vs V1 vs V2 vs V3).
  3. Single-variable ablation across 15 Tianqin symbols x 10 timeframes (3m..2d), plus NR-P1 LowCost6
     branch/timeframe expansion shootout (`B3B` vs `B3A+B3B` vs `AllYouth` ± `W25`, `3m~10m` vs `3m~15m`).
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
import time
import warnings
from collections import defaultdict
from multiprocessing import Pool
from pathlib import Path
from typing import Any, Dict, List, Sequence, Tuple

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
RUN134_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-18_134_MA35至60趋势池三分支回调与青少年旺盛期序数窗及跨周期接力回测_antigravity_explore"
RUN135_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-18_135_Pool1状态机修复与Pool1至3三池同构扩展及跨池叠加接力回测_antigravity_explore"
SAMPLE_INTAKE_DIR = PROJECT_ROOT / "strategy-research-v2" / "MR-模型复盘"

for p in (
    PROJECT_ROOT, LIVE_DIR, UI_DIR, RUN123_DIR, RUN124_DIR,
    RUN125_DIR, RUN128_DIR, RUN131_DIR, RUN132_DIR, RUN134_DIR, RUN135_DIR, SAMPLE_INTAKE_DIR
):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import run123_strend_3stage_and_standalone_accounts as r123  # noqa: E402
import run124_ma20_straight_ma35_arc_small_tf_explore as r124  # noqa: E402
import run125_universal_spine_and_1to4_lots_explore as r125  # noqa: E402
import run128_lego_matrix_and_fractal_strend_explore as r128  # noqa: E402
import run131_fat_tail_push_split_roll_and_3m5m_sniper_explore as r131  # noqa: E402
import run132_zero_param_valley_geometry_and_cont_fail_explore as r132  # noqa: E402
import run134_ma35_60_pool1_three_branches_and_youth_window_explore as r134  # noqa: E402
import run135_pool1_v2_and_pool123_stack_relay_explore as r135  # noqa: E402
import sample_intake as si  # noqa: E402

core = r123.core
CUTOFF_STR = r131.CUTOFF_STR
CUTOFF_TS = r131.CUTOFF_TS
SPLIT_2025_TS = r131.SPLIT_2025_TS
FORWARD_FREEZE_TS = r131.FORWARD_FREEZE_TS
SMALL_TFS_SET = r131.SMALL_TFS_SET
LOWCOST6_ROOTS = r131.LOWCOST6_ROOTS

LOAD_TFS = r134.LOAD_TFS
HTF_MAP = r134.HTF_MAP
POOL_SPECS = r135.POOL_SPECS

SAMPLES_POOL1_V3: Tuple[Tuple[str, str], ...] = tuple(r135.SAMPLES_POOL1) + (
    ("NEW_B2", "S-0526"),
    ("NEW_B3A", "S-0527"),
    ("NEW_B2", "S-0528"),
)

ABLATION_VARIANTS: Tuple[Tuple[str, bool, bool], ...] = (
    ("V0", False, False),
    ("V1", True, False),
    ("V2", False, True),
    ("V3", True, True),
)


def scan_pool_v3(
    ch: Dict[str, Any],
    tick: float,
    side: int,
    *,
    p_sub: int = 5,
    p_in: int = 10,
    p_anchor: int = 20,
    p_spine: int = 35,
    p_slow: int = 50,
    p_outer: int = 60,
    min_j: int = 65,
    fix_gap_pierce: bool = True,
    fix_b3a_subvalley: bool = True,
) -> List[Dict[str, Any]]:
    """
    Strictly causal O(N) Zero-Constant Scale-Invariant Pool v3 Scanner.
      - V0 (`fix_gap_pierce=False, fix_b3a_subvalley=False`): bit-identical to Run 135 `scan_pool_v2`.
      - Fix A (`fix_gap_pierce=True`): includes prior-close gap `[min(lj, c[j-1]), hj]` in `pierced_anc` / `pierced_in`.
      - Fix B (`fix_b3a_subvalley=True`): resets `sh_fired = False` inside active B3A corridor when `lj < sh_low`.
    """
    o, h, l, c, atr, ma = r132._mirror_chart_arrays(ch, side)
    m3 = ma[3]
    m_sub, m_in, m_anc, m_sp, m_sl, m_out = ma[p_sub], ma[p_in], ma[p_anchor], ma[p_spine], ma[p_slow], ma[p_outer]
    n = len(c)
    out: List[Dict[str, Any]] = []
    start_idx = max(p_outer + 5, 40)
    if n <= max(start_idx, min_j):
        return out

    age_sp = 0
    dip_anc_ord = 0
    dip_in_ord = 0
    in_dip_anc_ord = False
    in_dip_in_ord = False
    ever_established_above_sp = False
    wave_peak_c = float("-inf")

    deep_active = False
    deep_broke_spine = False
    deep_dsp_bent = False
    deep_anc_bent = False
    deep_low = float("inf")
    deep_fired_b1 = False
    deep_fired_b2a = False
    b2_reclaimed_waiting_b2b = False
    b2b_sub_low = float("inf")
    b2b_dipped_sub = False

    sh_active = False
    sh_low = float("inf")
    sh_danc_bent = False
    sh_dsp_bent = False
    sh_fired = False

    rb_sub_active = False
    rb_sub_C = float("inf")
    rb_had_below_sub = False

    def _reset_all() -> None:
        nonlocal ever_established_above_sp, wave_peak_c, deep_active, deep_broke_spine
        nonlocal deep_dsp_bent, deep_anc_bent, deep_low, deep_fired_b1, deep_fired_b2a
        nonlocal b2_reclaimed_waiting_b2b, b2b_sub_low, b2b_dipped_sub
        nonlocal sh_active, sh_low, sh_danc_bent, sh_dsp_bent, sh_fired
        nonlocal rb_sub_active, rb_sub_C, rb_had_below_sub
        ever_established_above_sp = False
        wave_peak_c = float("-inf")
        deep_active = False
        deep_broke_spine = False
        deep_dsp_bent = False
        deep_anc_bent = False
        deep_low = float("inf")
        deep_fired_b1 = False
        deep_fired_b2a = False
        b2_reclaimed_waiting_b2b = False
        b2b_sub_low = float("inf")
        b2b_dipped_sub = False
        sh_active = False
        sh_low = float("inf")
        sh_danc_bent = False
        sh_dsp_bent = False
        sh_fired = False
        rb_sub_active = False
        rb_sub_C = float("inf")
        rb_had_below_sub = False

    has_sh_corridor = (p_in < p_anchor)
    has_sub_distinct = (p_sub > 3)

    for j in range(start_idx, n):
        atr_j = float(atr[j])
        m3j, msubj, minj, mancj, mspj, mslj, moutj = (
            float(m3[j]), float(m_sub[j]), float(m_in[j]), float(m_anc[j]), float(m_sp[j]), float(m_sl[j]), float(m_out[j])
        )
        if not (np.isfinite(atr_j) and atr_j > 0.0 and np.isfinite(moutj) and np.isfinite(m_out[j - 5])) or mspj <= mslj:
            age_sp = 0
            dip_anc_ord = 0
            dip_in_ord = 0
            in_dip_anc_ord = False
            in_dip_in_ord = False
            _reset_all()
            continue

        age_sp += 1
        oj, hj, lj, cj = float(o[j]), float(h[j]), float(l[j]), float(c[j])
        if m3j > mspj and msubj > mspj:
            ever_established_above_sp = True
        if not ever_established_above_sp:
            continue

        if msubj < mancj or (not has_sub_distinct and m3j < mancj):
            if not in_dip_anc_ord:
                dip_anc_ord += 1
                in_dip_anc_ord = True
        else:
            in_dip_anc_ord = False

        if m3j < minj:
            if not in_dip_in_ord:
                dip_in_ord += 1
                in_dip_in_ord = True
        else:
            in_dip_in_ord = False

        dm3 = m3j - float(m3[j - 1])
        dmsub = msubj - float(m_sub[j - 1])
        dmsub_prev = float(m_sub[j - 1]) - float(m_sub[j - 2])
        dmin = minj - float(m_in[j - 1])
        dmin_prev = float(m_in[j - 1]) - float(m_in[j - 2])
        dmanc = mancj - float(m_anc[j - 1])
        dmsp = mspj - float(m_sp[j - 1])
        dmsl = mslj - float(m_sl[j - 1])
        dmout = moutj - float(m_out[j - 1])

        pro_bar = cj > oj
        body = abs(cj - oj)
        lower_wick = max(0.0, min(oj, cj) - lj)
        sweep_low = min(lj, float(c[j - 1])) if fix_gap_pierce else lj
        pierce_list_anc = (m3j, msubj, minj, mancj) if has_sh_corridor else (m3j, msubj, mancj)
        pierced_anc = sum(1 for val in pierce_list_anc if sweep_low <= val <= hj and cj > val)
        pierced_in = sum(1 for val in (m3j, msubj, minj) if sweep_low <= val <= hj and cj > val)

        pool_firm_now = (dmsp > 0.0) and (dmsl > 0.0) and (dmout > 0.0) and (cj > mspj)
        expand_5b = (mspj - moutj) > (float(m_sp[j - 5]) - float(m_out[j - 5]))
        accel_dsp = dmsp > (float(m_sp[j - 5]) - float(m_sp[j - 6]))
        youth_spine = expand_5b or accel_dsp

        def _emit(branch: str, sl_raw: float) -> None:
            if j < min_j:
                return
            sl_p = (sl_raw - tick) if side == 1 else -(sl_raw - tick)
            entry_p = cj if side == 1 else -cj
            risk = abs(entry_p - sl_p)
            if risk <= tick:
                return
            y_strict = (dip_anc_ord <= 1 and (dip_in_ord <= 2 if branch == "B3B" else True) and youth_spine)
            out.append({
                "j": j,
                "side": side,
                "branch": branch,
                "entry_p": entry_p,
                "sl_p": sl_p,
                "risk": risk,
                "stop_ticks": risk / tick,
                "stop_atr": risk / atr_j,
                "age_sp": age_sp,
                "dip_anc_ord": dip_anc_ord,
                "dip_in_ord": dip_in_ord,
                "youth_spine": youth_spine,
                "youth_strict": y_strict,
                "rv": r123.compute_river_state_ch(ch, j, side),
            })

        aligned_ok = (msubj > minj > mancj > mspj) if has_sh_corridor else (msubj > mancj > mspj)
        if deep_broke_spine and (not deep_active) and (cj > wave_peak_c) and aligned_ok and (dmin > 0.0) and (dmanc > 0.0):
            deep_broke_spine = False
        if not deep_active and m3j > mancj and msubj > mancj:
            wave_peak_c = max(wave_peak_c, cj)

        if not deep_active:
            if (m3j < mancj or msubj < mancj) and dmsp > 0.0:
                deep_active = True
                if m3j <= mspj or msubj <= mspj:
                    deep_broke_spine = True
                deep_dsp_bent = False
                deep_anc_bent = (dmanc <= 0.0)
                deep_low = min(lj, float(l[j - 1]))
                deep_fired_b1 = False
                deep_fired_b2a = False
                b2_reclaimed_waiting_b2b = False
        else:
            deep_low = min(deep_low, lj)
            if m3j <= mspj or msubj <= mspj:
                deep_broke_spine = True
            if dmsp <= 0.0:
                deep_dsp_bent = True
            if dmanc <= 0.0:
                deep_anc_bent = True

            if pool_firm_now and (not deep_broke_spine) and (not deep_dsp_bent):
                if not deep_anc_bent and (not deep_fired_b1) and pro_bar and cj > mancj:
                    need_pierce = 4 if has_sh_corridor else 3
                    reclaim_b1 = (m3j > mancj and float(m3[j - 1]) <= float(m_anc[j - 1])) or (pierced_anc >= need_pierce)
                    if reclaim_b1:
                        _emit("B1", deep_low)
                        deep_fired_b1 = True
                if deep_anc_bent and (not deep_fired_b2a) and cj > mancj:
                    need_pierce = 4 if has_sh_corridor else 3
                    cross_sub_anc = (msubj > mancj and float(m_sub[j - 1]) <= float(m_anc[j - 1]))
                    pierce_reclaim = pro_bar and (pierced_anc >= need_pierce)
                    if cross_sub_anc or pierce_reclaim:
                        _emit("B2A", deep_low)
                        deep_fired_b2a = True
                        b2_reclaimed_waiting_b2b = True
                        b2b_sub_low = lj
                        b2b_dipped_sub = False

            if m3j > mancj and msubj > mancj and float(m3[j - 1]) > float(m_anc[j - 1]) and float(m_sub[j - 1]) > float(m_anc[j - 1]):
                if deep_broke_spine:
                    b2_reclaimed_waiting_b2b = False
                deep_active = False

        if b2_reclaimed_waiting_b2b:
            if msubj <= mspj or m3j <= mspj or deep_broke_spine:
                b2_reclaimed_waiting_b2b = False
            else:
                if lj < msubj or cj < msubj or m3j < msubj:
                    b2b_dipped_sub = True
                    b2b_sub_low = min(b2b_sub_low, lj)
                elif b2b_dipped_sub and dmanc > 0.0 and pool_firm_now and pro_bar and cj > msubj and cj > mancj:
                    if (m3j > msubj) and (dm3 > 0.0 and dmsub > 0.0):
                        _emit("B2B", b2b_sub_low)
                        b2_reclaimed_waiting_b2b = False

        if has_sh_corridor:
            both_above_anc = (m3j > mancj) and (msubj > mancj) and (not deep_broke_spine)
            if not both_above_anc or deep_active:
                sh_active = False
            else:
                if not sh_active:
                    if (m3j < minj or msubj < minj) and dmanc > 0.0 and dmsp > 0.0:
                        sh_active = True
                        sh_low = min(lj, float(l[j - 1]))
                        sh_danc_bent = (dmanc <= 0.0)
                        sh_dsp_bent = (dmsp <= 0.0)
                        sh_fired = False
                else:
                    if fix_b3a_subvalley and sh_fired and lj < sh_low:
                        sh_fired = False
                    sh_low = min(sh_low, lj)
                    if dmanc <= 0.0:
                        sh_danc_bent = True
                    if dmsp <= 0.0:
                        sh_dsp_bent = True
                    if pool_firm_now and (not sh_danc_bent) and (not sh_dsp_bent) and (not sh_fired) and pro_bar and cj > minj and cj > msubj:
                        reclaim_3a = (m3j > minj and float(m3[j - 1]) <= float(m_in[j - 1])) or (pierced_in >= 3)
                        if reclaim_3a:
                            _emit("B3A", sh_low)
                            sh_fired = True
                    if m3j > minj and msubj > minj and float(m3[j - 1]) > float(m_in[j - 1]):
                        sh_active = False

        chain_rb = (
            (msubj > minj) and (minj > mancj) and (mancj > mspj) and (mspj > mslj)
            if has_sh_corridor
            else (msubj > mancj) and (mancj > mspj) and (mspj > mslj)
        )
        grand_rainbow = (
            pool_firm_now and (not deep_broke_spine) and dmanc > 0.0 and dmin > 0.0 and chain_rb and (m3j >= minj)
        )
        if not grand_rainbow:
            rb_sub_active = False
            rb_had_below_sub = False
        else:
            if lj <= msubj or m3j < msubj:
                if not rb_sub_active:
                    rb_sub_active = True
                    rb_sub_C = lj
                    rb_had_below_sub = (cj <= msubj or lj < msubj)
                else:
                    rb_sub_C = min(rb_sub_C, lj)
                    if cj <= msubj or lj < msubj:
                        rb_had_below_sub = True
            if rb_sub_active and rb_had_below_sub and pro_bar and body > lower_wick and cj > msubj:
                pierce_sub = (lj <= msubj < cj) or (m3j > msubj and float(m3[j - 1]) <= float(m_sub[j - 1]))
                if pierce_sub and (dmsub > max(0.0, dmsub_prev)) and (dmin > max(0.0, dmin_prev)):
                    _emit("B3B", min(rb_sub_C, lj))
                    rb_sub_active = False
                    rb_had_below_sub = False

    return out


def run_self_checks(cost_table: Dict[str, Dict[str, float]]) -> Dict[str, Any]:
    """Verify V0==scan_pool_v2, V3 causal truncation (0 diffs), mirror symmetry (0 diffs), 17/17 + S-0520 reject, and STR-V2-0012 recall."""
    bars = core.load_bars("KQ.i@SHFE.ni", "3m", data_cutoff=CUTOFF_STR, limit=200000)
    off = r123.TF_CLOSE_OFFSET["3m"]
    bars = sorted([b for b in bars if int(b["time"]) + off <= CUTOFF_TS], key=lambda b: int(b["time"]))
    ch_full = r123.prepare_chart_arrays(bars)
    r134._ensure_ma50(ch_full)
    tick_ni = float(cost_table["SHFE.ni"]["tick"])

    rng = np.random.default_rng(137)
    ks = sorted(set(rng.integers(max(200, len(bars) - 2500), len(bars) - 5, size=50).tolist()))

    trunc_diffs = 0
    sym_diffs = 0
    v0_equiv_diffs = 0

    bars_mir = [
        {"open": -float(b["open"]), "high": -float(b["low"]), "low": -float(b["high"]),
         "close": -float(b["close"]), "time": b["time"], "volume": b.get("volume", 0)}
        for b in bars[:3000]
    ]
    ch_o = r123.prepare_chart_arrays(bars[:3000])
    ch_m = r123.prepare_chart_arrays(bars_mir)
    r134._ensure_ma50(ch_o)
    r134._ensure_ma50(ch_m)

    for pid, ps, pi, pa, psp, psl, po in POOL_SPECS:
        # 1. V0 equivalence with Run 135 scan_pool_v2
        for sd in (1, -1):
            a_v2 = r135.scan_pool_v2(ch_o, tick_ni, sd, p_sub=ps, p_in=pi, p_anchor=pa, p_spine=psp, p_slow=psl, p_outer=po, min_j=125)
            b_v0 = scan_pool_v3(ch_o, tick_ni, sd, p_sub=ps, p_in=pi, p_anchor=pa, p_spine=psp, p_slow=psl, p_outer=po, min_j=125, fix_gap_pierce=False, fix_b3a_subvalley=False)
            if [(int(x["j"]), x["branch"], round(x["sl_p"], 8)) for x in a_v2] != [(int(x["j"]), x["branch"], round(x["sl_p"], 8)) for x in b_v0]:
                v0_equiv_diffs += 1

        # 2. V3 causal truncation (50 points x 3 pools = 150)
        sp_p = scan_pool_v3(ch_full, tick_ni, 1, p_sub=ps, p_in=pi, p_anchor=pa, p_spine=psp, p_slow=psl, p_outer=po, min_j=125)
        sp_m = scan_pool_v3(ch_full, tick_ni, -1, p_sub=ps, p_in=pi, p_anchor=pa, p_spine=psp, p_slow=psl, p_outer=po, min_j=125)
        mp_p = {(int(s["j"]), s["branch"]): (round(s["sl_p"], 6), s["dip_anc_ord"], s["youth_strict"]) for s in sp_p}
        mp_m = {(int(s["j"]), s["branch"]): (round(s["sl_p"], 6), s["dip_anc_ord"], s["youth_strict"]) for s in sp_m}
        for k in ks:
            sub_ch = r123.prepare_chart_arrays(bars[: k + 1])
            r134._ensure_ma50(sub_ch)
            tp = {(int(s["j"]), s["branch"]): (round(s["sl_p"], 6), s["dip_anc_ord"], s["youth_strict"])
                  for s in scan_pool_v3(sub_ch, tick_ni, 1, p_sub=ps, p_in=pi, p_anchor=pa, p_spine=psp, p_slow=psl, p_outer=po, min_j=125) if int(s["j"]) <= k}
            tm = {(int(s["j"]), s["branch"]): (round(s["sl_p"], 6), s["dip_anc_ord"], s["youth_strict"])
                  for s in scan_pool_v3(sub_ch, tick_ni, -1, p_sub=ps, p_in=pi, p_anchor=pa, p_spine=psp, p_slow=psl, p_outer=po, min_j=125) if int(s["j"]) <= k}
            if tp != {u: v for u, v in mp_p.items() if u[0] <= k} or tm != {u: v for u, v in mp_m.items() if u[0] <= k}:
                trunc_diffs += 1

        # 3. V3 mirror symmetry
        so = scan_pool_v3(ch_o, tick_ni, 1, p_sub=ps, p_in=pi, p_anchor=pa, p_spine=psp, p_slow=psl, p_outer=po, min_j=125)
        sm = scan_pool_v3(ch_m, tick_ni, -1, p_sub=ps, p_in=pi, p_anchor=pa, p_spine=psp, p_slow=psl, p_outer=po, min_j=125)
        if len(so) != len(sm):
            sym_diffs += abs(len(so) - len(sm))
        else:
            for a, b in zip(so, sm):
                if (int(a["j"]), a["branch"], a["dip_anc_ord"], a["youth_strict"]) != (int(b["j"]), b["branch"], b["dip_anc_ord"], b["youth_strict"]):
                    sym_diffs += 1
                if abs(a["sl_p"] + b["sl_p"]) > 1e-8:
                    sym_diffs += 1

    # 4. Pool 1 19-sample audit (V0 vs V3)
    s0012_dir = next((PROJECT_ROOT / "strategy-research-v2").glob("STR-V2-0012*"))
    sample_results: List[Dict[str, Any]] = []
    pos_hits_v0 = 0
    pos_hits_v3 = 0
    pos_total = 0
    s0520_rejected = True
    new3_j0_hits = 0

    for grp, sid in SAMPLES_POOL1_V3:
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
        r134._ensure_ma50(ch_s)

        sigs_v0 = scan_pool_v3(ch_s, tick_s, side, min_j=max(65, j_idx - 5), fix_gap_pierce=False, fix_b3a_subvalley=False)
        sigs_v3 = scan_pool_v3(ch_s, tick_s, side, min_j=max(65, j_idx - 5), fix_gap_pierce=True, fix_b3a_subvalley=True)
        near_v0 = sorted([s for s in sigs_v0 if abs(int(s["j"]) - j_idx) <= 2], key=lambda s: abs(int(s["j"]) - j_idx))
        near_v3 = sorted([s for s in sigs_v3 if abs(int(s["j"]) - j_idx) <= 2], key=lambda s: abs(int(s["j"]) - j_idx))

        hit_v0 = bool(near_v0)
        hit_v3 = bool(near_v3)
        if grp not in ("B2_CE", "OPT_CE"):
            pos_total += 1
            if hit_v0:
                pos_hits_v0 += 1
            if hit_v3:
                pos_hits_v3 += 1
        if sid == "S-0520":
            s0520_rejected = not hit_v3
        if sid in ("S-0526", "S-0527", "S-0528") and any(int(m["j"]) == j_idx for m in near_v3):
            new3_j0_hits += 1

        sample_results.append({
            "sid": sid, "group": grp, "cid": cid, "tf": tf, "side": side_str,
            "hit_v0": hit_v0, "hit_v3": hit_v3,
            "v0_matches": [{"offset": int(m["j"]) - j_idx, "branch": m["branch"], "stop_t": round(float(m["stop_ticks"]), 1), "stop_atr": round(float(m["stop_atr"]), 2)} for m in near_v0[:3]],
            "v3_matches": [{"offset": int(m["j"]) - j_idx, "branch": m["branch"], "dip_ord": int(m["dip_anc_ord"]), "youth": bool(m["youth_strict"]), "stop_t": round(float(m["stop_ticks"]), 1), "stop_atr": round(float(m["stop_atr"]), 2)} for m in near_v3[:3]],
        })

    # 5. Full STR-V2-0012 entry-sample recall across V0 and V3
    ledger = json.loads((SAMPLE_INTAKE_DIR / "sample_intake_ledger.json").read_text())
    s0012_entries = [
        v for v in (ledger.get("samples") or {}).values()
        if v.get("strategy_id") == "STR-V2-0012" and not v.get("deleted") and v.get("purpose", "entry") == "entry"
    ]
    recall_v0 = {"valid_n": 0, "P1": 0, "P2": 0, "P3": 0, "Union_P123": 0}
    recall_v3 = {"valid_n": 0, "P1": 0, "P2": 0, "P3": 0, "Union_P123": 0}
    for v in s0012_entries:
        sid_raw = str(v["sample_id"]).split("/", 1)[-1]
        sp = s0012_dir / "系统记录/samples" / f"{sid_raw}.json"
        if not sp.is_file():
            continue
        smp = json.loads(sp.read_text())
        meta = smp.get("research_meta", {})
        cid = smp.get("contract_id") or meta.get("contract_id") or ""
        side_str = smp.get("direction") or meta.get("direction") or meta.get("manual_direction") or "long"
        if side_str not in ("long", "short"):
            continue
        side = 1 if side_str == "long" else -1
        j_ts = smp.get("main_judgment_time") or meta.get("main_judgment_time")
        if not j_ts:
            continue
        j_ts = int(j_ts)
        try:
            s_bars = si.load_sample_bars(smp, s0012_dir)
        except Exception:
            continue
        if len(s_bars) < 68:
            continue
        times = [int(b["time"]) for b in s_bars]
        j_idx = times.index(j_ts) if j_ts in times else int(np.argmin([abs(t - j_ts) for t in times]))
        if j_idx < 65:
            continue
        root_s = cid.split("@", 1)[-1]
        tick_s = float((cost_table.get(root_s) or {}).get("tick") or (max(1e-4, float(s_bars[j_idx]["close"]) * 1e-4)))
        ch_s = r123.prepare_chart_arrays(s_bars)
        r134._ensure_ma50(ch_s)

        for r_dict, fg, fb in ((recall_v0, False, False), (recall_v3, True, True)):
            r_dict["valid_n"] += 1
            any_h = False
            for pid, ps, pi, pa, psp, psl, po in POOL_SPECS:
                sigs = scan_pool_v3(
                    ch_s, tick_s, side, p_sub=ps, p_in=pi, p_anchor=pa, p_spine=psp, p_slow=psl, p_outer=po,
                    min_j=max(40, j_idx - 5), fix_gap_pierce=fg, fix_b3a_subvalley=fb,
                )
                if any(abs(int(s["j"]) - j_idx) <= 2 for s in sigs):
                    r_dict[pid] += 1
                    any_h = True
            if any_h:
                r_dict["Union_P123"] += 1

    if v0_equiv_diffs != 0 or trunc_diffs != 0 or sym_diffs != 0 or pos_hits_v3 != pos_total or not s0520_rejected or new3_j0_hits != 3:
        raise AssertionError(
            f"Self-check FAILED: v0_equiv={v0_equiv_diffs}, trunc={trunc_diffs}, sym={sym_diffs}, "
            f"pos_hits_v3={pos_hits_v3}/{pos_total}, s0520_rej={s0520_rejected}, new3_j0={new3_j0_hits}/3"
        )

    return {
        "v0_equiv_diffs": v0_equiv_diffs,
        "truncation_points": len(ks) * len(POOL_SPECS),
        "truncation_diffs": trunc_diffs,
        "symmetry_diffs": sym_diffs,
        "pos_hits_v0": pos_hits_v0,
        "pos_hits_v3": pos_hits_v3,
        "pos_total": pos_total,
        "s0520_rejected": s0520_rejected,
        "new3_j0_hits": new3_j0_hits,
        "samples": sample_results,
        "s0012_recall_v0": recall_v0,
        "s0012_recall_v3": recall_v3,
        "passed": True,
    }


def process_symbol_worker(args: Tuple[str, Dict[str, float]]) -> Dict[str, Any]:
    root, cost_info = args
    sym = f"KQ.i@{root}"
    tick = float(cost_info["tick"])
    is_lowcost6 = root in LOWCOST6_ROOTS

    tf_bars: Dict[str, List[Dict[str, Any]]] = {}
    tf_ch: Dict[str, Dict[str, Any]] = {}
    tf_tc: Dict[str, np.ndarray] = {}
    pool_masks: Dict[Tuple[str, str, int], Tuple[np.ndarray, np.ndarray]] = {}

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
        r134._ensure_ma50(ch)
        prep = core.prepare_series(bars, include_long_mas=True)
        core.ensure_long_mas(prep, (50, 120, 168, 300, 600))
        for p_l in (120, 168, 300):
            ch["ma"][p_l] = np.array([float(v) if v is not None else np.nan for v in prep["M"][p_l]], dtype=float)
        tf_ch[tf] = ch
        for sd in (1, -1):
            for pid, ps, _, pa, psp, psl, po in POOL_SPECS:
                pool_masks[(pid, tf, sd)] = r135.compute_pool_state_series(ch, sd, ps, pa, psp, psl, po)

    pools: Dict[str, List[Dict[str, Any]]] = defaultdict(list)

    for tf in LOAD_TFS:
        if tf not in tf_bars:
            continue
        ch = tf_ch[tf]
        tc = tf_tc[tf]
        n = len(tf_bars[tf])
        grp = r134._tf_group(tf)
        is_small = tf in SMALL_TFS_SET
        htf = HTF_MAP.get(tf)
        htf_tc = tf_tc.get(htf) if htf else None
        sim_cache: Dict[Tuple[int, int, float], Dict[str, Any]] = {}

        def _get_stepbe(side: int, j_e: int, sl_p: float, rk: float) -> Dict[str, Any]:
            key = (side, j_e, round(sl_p, 8))
            ex = sim_cache.get(key)
            if ex is None:
                ex = r128.sim_xch3_stepbe_causal(ch, j_e, n - 1, side, sl_p, rk, cost_info, tc, step_be=True)
                sim_cache[key] = ex
            return ex

        for side in (1, -1):
            h1, _ = pool_masks[("P1", tf, side)]
            h2, _ = pool_masks[("P2", tf, side)]
            h3, _ = pool_masks[("P3", tf, side)]
            htf_p1_h, _ = pool_masks.get(("P1", htf, side), (None, None)) if htf else (None, None)
            htf_p2_h, _ = pool_masks.get(("P2", htf, side), (None, None)) if htf else (None, None)

            for pid, ps, pi, pa, psp, psl, po in POOL_SPECS:
                variants_for_pid = ABLATION_VARIANTS if pid == "P1" else (("V0", False, False), ("V3", True, True))
                for v_lbl, fg, fb in variants_for_pid:
                    sigs = scan_pool_v3(
                        ch, tick, side, p_sub=ps, p_in=pi, p_anchor=pa, p_spine=psp, p_slow=psl, p_outer=po,
                        min_j=125, fix_gap_pierce=fg, fix_b3a_subvalley=fb,
                    )
                    for sig in sigs:
                        j_e = int(sig["j"])
                        if j_e >= n - 1:
                            continue
                        rk = float(sig["risk"])
                        st_t = float(sig["stop_ticks"])
                        st_atr = float(sig["stop_atr"])
                        cr_d57 = float(cost_info["d57_price"]) / max(rk, 1e-9)

                        pass_14t = (not is_small) or (st_t + 1e-9 >= 14.0)
                        pass_lc6_3_10 = is_lowcost6 and (tf in ("3m", "5m", "10m")) and (st_t + 1e-9 >= 8.0) and (cr_d57 <= 0.18 + 1e-9)
                        pass_lc6_15m = is_lowcost6 and (tf == "15m") and (st_t + 1e-9 >= 14.0) and (cr_d57 <= 0.18 + 1e-9)
                        if not (pass_14t or pass_lc6_3_10 or pass_lc6_15m):
                            continue

                        sl_p = float(sig["sl_p"])
                        br = str(sig["branch"])
                        y_strict = bool(sig["youth_strict"])
                        stack_cnt = int(h1[j_e]) + int(h2[j_e]) + int(h3[j_e])

                        htf_p12_flag = False
                        if htf_tc is not None and htf_p1_h is not None and htf_p2_h is not None:
                            hi = int(np.searchsorted(htf_tc, tc[j_e], side="right")) - 1
                            if hi >= 0:
                                htf_p12_flag = bool(htf_p1_h[hi] or htf_p2_h[hi])

                        ex_step = _get_stepbe(side, j_e, sl_p, rk)
                        rec_step = {
                            "sym": sym, "symbol": sym, "tf": tf, "micro_tf": tf, "pair": f"{pid}:{tf}",
                            "side": side, "j": j_e, "entry_close_ts": int(tc[j_e]), "tier": 1,
                            "pool": pid, "branch": br, "youth_strict": y_strict,
                            "stack_cnt": stack_cnt, "htf_p12": htf_p12_flag,
                            **ex_step,
                        }

                        if pass_14t:
                            # 1. Ablation & Pool-wide comparison
                            pools[f"{pid}|{v_lbl}|All_TFs|StepBE"].append(rec_step)
                            pools[f"{pid}|{v_lbl}|{grp}|StepBE"].append(rec_step)
                            if pid == "P1":
                                if br == "B2A":
                                    pools[f"P1_B2A|{v_lbl}|All_TFs|StepBE"].append(rec_step)
                                    pools[f"P1_B2A|{v_lbl}|{grp}|StepBE"].append(rec_step)
                                elif br == "B3A":
                                    pools[f"P1_B3A|{v_lbl}|All_TFs|StepBE"].append(rec_step)
                                    pools[f"P1_B3A|{v_lbl}|{grp}|StepBE"].append(rec_step)
                                    if y_strict:
                                        pools[f"P1_B3A_Youth|{v_lbl}|{grp}|StepBE"].append(rec_step)
                            is_midbig_clean = (grp in ("Big_120m_2d", "Mid_15m_60m")) and (br in ("B1", "B3A", "B3B"))
                            if v_lbl in ("V0", "V3") and is_midbig_clean and (stack_cnt >= 2 or htf_p12_flag):
                                pools[f"NR-P123_BigMid_StackOrHTF|{v_lbl}|StepBE"].append(rec_step)

                            if v_lbl == "V3" and pid == "P1" and grp == "Mid_15m_60m":
                                if br in ("B1", "B3A", "B3B"):
                                    pools["NR-P1v3_Mid15m60m_All15_B1B3|StepBE"].append(rec_step)
                                if br in ("B1", "B2A", "B2B", "B3A", "B3B") and st_atr <= 2.50:
                                    pools["NR-P1v3_Mid15m60m_All15_W25|StepBE"].append(rec_step)

                        if pass_lc6_3_10:
                            pools[f"{pid}|{v_lbl}|LowCost6_Small|StepBE"].append(rec_step)
                            if pid == "P1":
                                if br == "B2A":
                                    pools[f"P1_B2A|{v_lbl}|LowCost6_Small|StepBE"].append(rec_step)
                                elif br == "B3A":
                                    pools[f"P1_B3A|{v_lbl}|LowCost6_Small|StepBE"].append(rec_step)
                                if br == "B3B" and y_strict:
                                    pools[f"NR-P1_{v_lbl}_B3B_LC6_3_10m"].append(rec_step)
                                    if v_lbl == "V3":
                                        pools["NR-P1v3_B3B_LC6_3_15m"].append(rec_step)
                                        pools["NR-P1v3_B3AB_LC6_3_15m"].append(rec_step)
                                        pools["NR-P1v3_AllYouth_LC6_3_15m"].append(rec_step)
                                        if st_atr <= 2.50:
                                            pools["NR-P1v3_AllYouth_W25_LC6_3_15m"].append(rec_step)
                                if v_lbl == "V3" and y_strict:
                                    if br in ("B3A", "B3B"):
                                        pools["NR-P1v3_B3AB_LC6_3_10m"].append(rec_step)
                                        if st_atr <= 2.50:
                                            pools["NR-P1v3_B3AB_W25_LC6_3_10m"].append(rec_step)
                                    if br in ("B2A", "B2B", "B3A", "B3B"):
                                        pools["NR-P1v3_B23_LC6_3_10m"].append(rec_step)
                                        if st_atr <= 2.50:
                                            pools["NR-P1v3_B23_W25_LC6_3_10m"].append(rec_step)
                                    pools["NR-P1v3_AllYouth_LC6_3_10m"].append(rec_step)
                                    if st_atr <= 2.50:
                                        pools["NR-P1v3_AllYouth_W25_LC6_3_10m"].append(rec_step)

                        if pass_lc6_15m and pid == "P1" and v_lbl == "V3" and y_strict:
                            if br == "B3B":
                                pools["NR-P1v3_B3B_LC6_3_15m"].append(rec_step)
                            if br in ("B3A", "B3B"):
                                pools["NR-P1v3_B3AB_LC6_3_15m"].append(rec_step)
                            pools["NR-P1v3_AllYouth_LC6_3_15m"].append(rec_step)
                            if st_atr <= 2.50:
                                pools["NR-P1v3_AllYouth_W25_LC6_3_15m"].append(rec_step)

    return {"root": root, "pools": dict(pools)}


def render_report_md(res: Dict[str, Any]) -> str:
    sc = res["self_checks"]
    ev = res["pool_evals"]
    rv0 = sc["s0012_recall_v0"]
    rv3 = sc["s0012_recall_v3"]
    n_v = max(1, rv3["valid_n"])
    lines = [
        "# Run 137 探索报告：`Pool 1 v3` 跳空穿透与 `B3A` 次高谷解锁修复及 `S-0526~S-0528` 消融回测",
        "",
        f"- **数据截点 (`CUTOFF`)**：`{res['cutoff_str']}` · **脚本 SHA256**：`{res['script_sha256']}` · **耗时**：`{res['elapsed_sec']:.1f}s`",
        f"- **自检 (`PASS`)**：`V0==v2` 差异=`{sc['v0_equiv_diffs']}` / 三池 `{sc['truncation_points']}` 点因果截断差=`{sc['truncation_diffs']}` / 镜像对称差=`{sc['symmetry_diffs']}` / `Pool 1` 正样本 **`{sc['pos_hits_v3']}/{sc['pos_total']}`**（`V0` `{sc['pos_hits_v0']}/{sc['pos_total']}`） / 新增 3 样本 `J=0` 零偏移命中 **`{sc['new3_j0_hits']}/3`** / 反例 `S-0520` 拒绝=`{sc['s0520_rejected']}`",
        "",
        "## 1. `Pool 1` 19 样本校验（含 `S-0526, S-0527, S-0528`）& 全 `STR-V2-0012` 召回对比",
        f"- **全库有效入场样本（`N={rv3['valid_n']}`）召回**：`V0 (v2)` -> `P1 {rv0['P1']} ({rv0['P1']/n_v*100:.1f}%), P2 {rv0['P2']} ({rv0['P2']/n_v*100:.1f}%), P3 {rv0['P3']} ({rv0['P3']/n_v*100:.1f}%), Union {rv0['Union_P123']} ({rv0['Union_P123']/n_v*100:.1f}%)` ｜ **`V3 (v3)` -> `P1 {rv3['P1']} ({rv3['P1']/n_v*100:.1f}%), P2 {rv3['P2']} ({rv3['P2']/n_v*100:.1f}%), P3 {rv3['P3']} ({rv3['P3']/n_v*100:.1f}%), Union {rv3['Union_P123']} ({rv3['Union_P123']/n_v*100:.1f}%)`**",
        "",
        "| 样本编号 | 分支 | `V0` 命中 | `V3` 命中 | `V0` 匹配明细 | `V3` 匹配明细 |",
        "| :--- | :---: | :---: | :---: | :--- | :--- |",
    ]
    for s in sc["samples"]:
        lines.append(f"| `{s['sid']}` | `{s['group']}` | `{s['hit_v0']}` | `{s['hit_v3']}` | `{s['v0_matches']}` | `{s['v3_matches']}` |")

    def _add_table(title: str, keys: Sequence[str]) -> None:
        lines.extend([
            "", f"## {title}",
            "| 实验组 (`D-65 K=1`) | 笔数 | 跨度 | `D-57` 年化 (`均R`) | `2t` 年化 (`SumR`) | 最大回撤 | `等15%DD` | 胜率 / 盈亏比 | `PF` | `Pre25` / `Des25-26` | 前向 `11-09` (`N/2tR`) |",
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

    _add_table("2. `Pool 1` 单变量消融（`V0_v2` vs `V1_Gap` vs `V2_SubV` vs `V3_AB` · `StepBE`）", [
        "P1|V0|All_TFs|StepBE", "P1|V1|All_TFs|StepBE", "P1|V2|All_TFs|StepBE", "P1|V3|All_TFs|StepBE",
        "P1|V0|Big_120m_2d|StepBE", "P1|V1|Big_120m_2d|StepBE", "P1|V2|Big_120m_2d|StepBE", "P1|V3|Big_120m_2d|StepBE",
        "P1|V0|Mid_15m_60m|StepBE", "P1|V1|Mid_15m_60m|StepBE", "P1|V2|Mid_15m_60m|StepBE", "P1|V3|Mid_15m_60m|StepBE",
        "P1|V0|LowCost6_Small|StepBE", "P1|V1|LowCost6_Small|StepBE", "P1|V2|LowCost6_Small|StepBE", "P1|V3|LowCost6_Small|StepBE",
        "P1_B2A|V0|All_TFs|StepBE", "P1_B2A|V1|All_TFs|StepBE", "P1_B2A|V3|All_TFs|StepBE",
        "P1_B3A|V0|All_TFs|StepBE", "P1_B3A|V2|All_TFs|StepBE", "P1_B3A|V3|All_TFs|StepBE",
        "P1_B3A|V0|LowCost6_Small|StepBE", "P1_B3A|V2|LowCost6_Small|StepBE", "P1_B3A|V3|LowCost6_Small|StepBE",
    ])
    _add_table("3. `Pool 1~3` 全体系 `V0 (v2)` vs `V3 (v3)` 对照", [
        "P2|V0|All_TFs|StepBE", "P2|V3|All_TFs|StepBE",
        "P3|V0|All_TFs|StepBE", "P3|V3|All_TFs|StepBE",
        "P3|V0|Big_120m_2d|StepBE", "P3|V3|Big_120m_2d|StepBE",
        "P3|V0|Mid_15m_60m|StepBE", "P3|V3|Mid_15m_60m|StepBE",
        "NR-P123_BigMid_StackOrHTF|V0|StepBE", "NR-P123_BigMid_StackOrHTF|V3|StepBE",
    ])
    _add_table("4. 针对 `S-0526~S-0528` 缺口的 `NR-P1` 分支与周期扩展对决（`LowCost6` / `Mid15m60m`）", [
        "NR-P1_V0_B3B_LC6_3_10m",
        "NR-P1_V3_B3B_LC6_3_10m",
        "NR-P1v3_B3AB_LC6_3_10m",
        "NR-P1v3_B3AB_W25_LC6_3_10m",
        "NR-P1v3_B23_LC6_3_10m",
        "NR-P1v3_B23_W25_LC6_3_10m",
        "NR-P1v3_AllYouth_LC6_3_10m",
        "NR-P1v3_AllYouth_W25_LC6_3_10m",
        "NR-P1v3_B3B_LC6_3_15m",
        "NR-P1v3_B3AB_LC6_3_15m",
        "NR-P1v3_AllYouth_LC6_3_15m",
        "NR-P1v3_AllYouth_W25_LC6_3_15m",
        "NR-P1v3_Mid15m60m_All15_B1B3|StepBE",
        "NR-P1v3_Mid15m60m_All15_W25|StepBE",
    ])
    return "\n".join(lines)


def main() -> None:
    t0 = time.time()
    script_sha = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()[:12]
    cost_table = r123.load_full_cost_table()

    sc = run_self_checks(cost_table)
    print(
        f"Self-check PASS: v0_equiv={sc['v0_equiv_diffs']}, pos_v0={sc['pos_hits_v0']}/{sc['pos_total']}, "
        f"pos_v3={sc['pos_hits_v3']}/{sc['pos_total']}, new3_j0={sc['new3_j0_hits']}/3, "
        f"s0520_rej={sc['s0520_rejected']}, trunc={sc['truncation_diffs']}, sym={sc['symmetry_diffs']}"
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
        "run": 137,
        "cutoff_str": CUTOFF_STR,
        "cutoff_ts": CUTOFF_TS,
        "forward_freeze_ts": FORWARD_FREEZE_TS,
        "script_sha256": script_sha,
        "elapsed_sec": round(time.time() - t0, 2),
        "self_checks": sc,
        "pool_evals": pool_evals,
    }
    out_json = RUN_DIR / "results_run137.json"
    out_md = RUN_DIR / "report.md"
    out_json.write_text(json.dumps(res, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    out_md.write_text(render_report_md(res) + "\n", encoding="utf-8")
    json_sha = hashlib.sha256(out_json.read_bytes()).hexdigest()[:12]
    print(f"[Run 137] Completed in {res['elapsed_sec']:.1f}s -> {out_json.name} (SHA {json_sha}) & {out_md.name}")


if __name__ == "__main__":
    main()
