#!/usr/bin/env python3
"""
Run 135 (Explore · H-30 Phase 2):
  1. Pool 1 v2 fix: wave_peak_c MA35-breach lock + B2A close-beyond-MA20 cross ->
     verifies 14/14 positive sample hits & S-0520 counterexample rejected on STR-V2-0012.
  2. Universal scale-invariant pool expansion across Pool 1 (35-50-60), Pool 2 (20-35-50),
     and Pool 3 (10-20-35), plus full STR-V2-0012 recall audit.
  3. Same-chart Multi-Pool Stacking (1 vs >=2 vs 3 pools holding) & Causal Cross-TF Relay
     (HTF Pool 1 / Pool 2 holding/youth) across 15 Tianqin symbols x 10 timeframes (3m..2d).
  4. D-65 standalone strategy distillates (StepBE & ContFail_D6).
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
SAMPLE_INTAKE_DIR = PROJECT_ROOT / "strategy-research-v2" / "MR-模型复盘"

for p in (
    PROJECT_ROOT, LIVE_DIR, UI_DIR, RUN123_DIR, RUN124_DIR,
    RUN125_DIR, RUN128_DIR, RUN131_DIR, RUN132_DIR, RUN134_DIR, SAMPLE_INTAKE_DIR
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
SAMPLES_POOL1 = r134.SAMPLES_POOL1

# Universal Pool configs: (pool_id, p_sub, p_in, p_anchor, p_spine, p_slow, p_outer)
POOL_SPECS: Tuple[Tuple[str, int, int, int, int, int, int], ...] = (
    ("P1", 5, 10, 20, 35, 50, 60),
    ("P2", 3, 5, 10, 20, 35, 50),
    ("P3", 3, 5, 5, 10, 20, 35),
)


def compute_pool_state_series(
    ch: Dict[str, Any],
    side: int,
    p_sub: int,
    p_anchor: int,
    p_spine: int,
    p_slow: int,
    p_outer: int,
) -> Tuple[np.ndarray, np.ndarray]:
    """Return `(hold_mask, youth_mask)` at each bar for same-TF stacking & causal HTF relay."""
    _, _, _, c, _, ma = r132._mirror_chart_arrays(ch, side)
    m_sub, m_anc, m_sp, m_sl, m_out = ma[p_sub], ma[p_anchor], ma[p_spine], ma[p_slow], ma[p_outer]
    n = len(c)
    hold_mask = np.zeros(n, dtype=bool)
    youth_mask = np.zeros(n, dtype=bool)
    start_idx = max(p_outer + 5, 40)
    dip_ord = 0
    in_dip = False
    for j in range(start_idx, n):
        mspj, mslj, moutj = float(m_sp[j]), float(m_sl[j]), float(m_out[j])
        if not (np.isfinite(moutj) and np.isfinite(m_out[j - 5])) or mspj <= mslj:
            dip_ord = 0
            in_dip = False
            continue
        if float(m_sub[j]) < float(m_anc[j]):
            if not in_dip:
                dip_ord += 1
                in_dip = True
        else:
            in_dip = False

        firm_now = (mspj > float(m_sp[j - 1])) and (mslj > float(m_sl[j - 1])) and (moutj > float(m_out[j - 1]))
        if firm_now:
            hold_mask[j] = True
            expand_5b = (mspj - moutj) > (float(m_sp[j - 5]) - float(m_out[j - 5]))
            accel_dsp = (mspj - float(m_sp[j - 1])) > (float(m_sp[j - 5]) - float(m_sp[j - 6]))
            if dip_ord <= 1 and (expand_5b or accel_dsp):
                youth_mask[j] = True
    return hold_mask, youth_mask


def scan_pool_v2(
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
) -> List[Dict[str, Any]]:
    """
    Strictly causal O(N) Zero-Constant Scale-Invariant Pool v2 Scanner:
      - Fix 1 (S-0520): Requires fast MAs established > m_spine; any m3/m_sub <= m_spine sets
        `deep_broke_spine = True`, which is only cleared after close > pre-breach wave_peak_c
        with restored MA alignment.
      - Fix 2 (S-0500): On B2A when m_sub crosses m_anchor, checks close on pro-trend side
        beyond m_anchor (`cj > mancj`) without over-blocking pause cross candles.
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
        pierce_list_anc = (m3j, msubj, minj, mancj) if has_sh_corridor else (m3j, msubj, mancj)
        pierced_anc = sum(1 for val in pierce_list_anc if lj <= val <= hj and cj > val)
        pierced_in = sum(1 for val in (m3j, msubj, minj) if lj <= val <= hj and cj > val)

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

        # Clear spine-break lock once price closes above pre-breach peak with clean alignment restored
        aligned_ok = (msubj > minj > mancj > mspj) if has_sh_corridor else (msubj > mancj > mspj)
        if deep_broke_spine and (not deep_active) and (cj > wave_peak_c) and aligned_ok and (dmin > 0.0) and (dmanc > 0.0):
            deep_broke_spine = False
        if not deep_active and m3j > mancj and msubj > mancj:
            wave_peak_c = max(wave_peak_c, cj)

        # --- Deep corridor (fast MA < m_anchor, must hold > m_spine) ---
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

        # --- Shallow corridor B3A (m_in ~ m_anchor, only when p_in < p_anchor) ---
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

        # --- Grand Rainbow B3B (micro-pause above m_in / m_anchor) ---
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
    """Verify causal truncation (0 diffs), mirror symmetry (0 diffs), 14/14 Pool1 + S-0520 reject, and STR-V2-0012 recall."""
    bars = core.load_bars("KQ.i@SHFE.ni", "3m", data_cutoff=CUTOFF_STR, limit=200000)
    off = r123.TF_CLOSE_OFFSET["3m"]
    bars = sorted([b for b in bars if int(b["time"]) + off <= CUTOFF_TS], key=lambda b: int(b["time"]))
    ch_full = r123.prepare_chart_arrays(bars)
    r134._ensure_ma50(ch_full)
    tick_ni = float(cost_table["SHFE.ni"]["tick"])

    rng = np.random.default_rng(135)
    ks = sorted(set(rng.integers(max(200, len(bars) - 2500), len(bars) - 5, size=50).tolist()))

    trunc_diffs = 0
    sym_diffs = 0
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
        sp_p = scan_pool_v2(ch_full, tick_ni, 1, p_sub=ps, p_in=pi, p_anchor=pa, p_spine=psp, p_slow=psl, p_outer=po, min_j=125)
        sp_m = scan_pool_v2(ch_full, tick_ni, -1, p_sub=ps, p_in=pi, p_anchor=pa, p_spine=psp, p_slow=psl, p_outer=po, min_j=125)
        mp_p = {(int(s["j"]), s["branch"]): (round(s["sl_p"], 6), s["dip_anc_ord"], s["youth_strict"]) for s in sp_p}
        mp_m = {(int(s["j"]), s["branch"]): (round(s["sl_p"], 6), s["dip_anc_ord"], s["youth_strict"]) for s in sp_m}
        for k in ks:
            sub_ch = r123.prepare_chart_arrays(bars[: k + 1])
            r134._ensure_ma50(sub_ch)
            tp = {(int(s["j"]), s["branch"]): (round(s["sl_p"], 6), s["dip_anc_ord"], s["youth_strict"])
                  for s in scan_pool_v2(sub_ch, tick_ni, 1, p_sub=ps, p_in=pi, p_anchor=pa, p_spine=psp, p_slow=psl, p_outer=po, min_j=125) if int(s["j"]) <= k}
            tm = {(int(s["j"]), s["branch"]): (round(s["sl_p"], 6), s["dip_anc_ord"], s["youth_strict"])
                  for s in scan_pool_v2(sub_ch, tick_ni, -1, p_sub=ps, p_in=pi, p_anchor=pa, p_spine=psp, p_slow=psl, p_outer=po, min_j=125) if int(s["j"]) <= k}
            if tp != {u: v for u, v in mp_p.items() if u[0] <= k} or tm != {u: v for u, v in mp_m.items() if u[0] <= k}:
                trunc_diffs += 1

        so = scan_pool_v2(ch_o, tick_ni, 1, p_sub=ps, p_in=pi, p_anchor=pa, p_spine=psp, p_slow=psl, p_outer=po, min_j=125)
        sm = scan_pool_v2(ch_m, tick_ni, -1, p_sub=ps, p_in=pi, p_anchor=pa, p_spine=psp, p_slow=psl, p_outer=po, min_j=125)
        if len(so) != len(sm):
            sym_diffs += abs(len(so) - len(sm))
        else:
            for a, b in zip(so, sm):
                if (int(a["j"]), a["branch"], a["dip_anc_ord"], a["youth_strict"]) != (int(b["j"]), b["branch"], b["dip_anc_ord"], b["youth_strict"]):
                    sym_diffs += 1
                if abs(a["sl_p"] + b["sl_p"]) > 1e-8:
                    sym_diffs += 1

    # Pool 1 16-sample audit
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
        r134._ensure_ma50(ch_s)
        sigs_s = scan_pool_v2(ch_s, tick_s, side, min_j=max(65, j_idx - 5))
        near = sorted([s for s in sigs_s if abs(int(s["j"]) - j_idx) <= 2], key=lambda s: abs(int(s["j"]) - j_idx))
        hit = bool(near)
        if grp not in ("B2_CE", "OPT_CE"):
            pos_total += 1
            if hit:
                pos_hits += 1
        if sid == "S-0520":
            s0520_rejected = not hit
        sample_results.append({
            "sid": sid, "group": grp, "cid": cid, "tf": tf, "side": side_str, "hit_j_pm2": hit,
            "matches": [
                {"offset": int(m["j"]) - j_idx, "branch": m["branch"], "dip_ord": int(m["dip_anc_ord"]), "youth": bool(m["youth_strict"]), "stop_atr": round(float(m["stop_atr"]), 2)}
                for m in near[:3]
            ],
        })

    # Full STR-V2-0012 entry-sample recall across P1, P2, P3, Union
    ledger = json.loads((SAMPLE_INTAKE_DIR / "sample_intake_ledger.json").read_text())
    s0012_entries = [
        v for v in (ledger.get("samples") or {}).values()
        if v.get("strategy_id") == "STR-V2-0012" and not v.get("deleted") and v.get("purpose", "entry") == "entry"
    ]
    recall = {"valid_n": 0, "P1": 0, "P2": 0, "P3": 0, "Union_P123": 0}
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
        recall["valid_n"] += 1
        any_h = False
        for pid, ps, pi, pa, psp, psl, po in POOL_SPECS:
            sigs = scan_pool_v2(ch_s, tick_s, side, p_sub=ps, p_in=pi, p_anchor=pa, p_spine=psp, p_slow=psl, p_outer=po, min_j=max(40, j_idx - 5))
            if any(abs(int(s["j"]) - j_idx) <= 2 for s in sigs):
                recall[pid] += 1
                any_h = True
        if any_h:
            recall["Union_P123"] += 1

    if trunc_diffs != 0 or sym_diffs != 0 or pos_hits != 14 or not s0520_rejected:
        raise AssertionError(
            f"Self-check FAILED: trunc={trunc_diffs}, sym={sym_diffs}, pos_hits={pos_hits}/14, s0520_rej={s0520_rejected}"
        )

    return {
        "truncation_points": len(ks) * len(POOL_SPECS),
        "truncation_diffs": trunc_diffs,
        "symmetry_diffs": sym_diffs,
        "pos_hits": pos_hits,
        "pos_total": pos_total,
        "s0520_rejected": s0520_rejected,
        "samples": sample_results,
        "s0012_recall": recall,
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
                pool_masks[(pid, tf, sd)] = compute_pool_state_series(ch, sd, ps, pa, psp, psl, po)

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

        for side in (1, -1):
            h1, y1 = pool_masks[("P1", tf, side)]
            h2, y2 = pool_masks[("P2", tf, side)]
            h3, y3 = pool_masks[("P3", tf, side)]
            htf_p1_h, htf_p1_y = pool_masks.get(("P1", htf, side), (None, None)) if htf else (None, None)
            htf_p2_h, htf_p2_y = pool_masks.get(("P2", htf, side), (None, None)) if htf else (None, None)

            for pid, ps, pi, pa, psp, psl, po in POOL_SPECS:
                sigs = scan_pool_v2(
                    ch, tick, side, p_sub=ps, p_in=pi, p_anchor=pa, p_spine=psp, p_slow=psl, p_outer=po, min_j=125
                )
                for sig in sigs:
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
                    stack_cnt = int(h1[j_e]) + int(h2[j_e]) + int(h3[j_e])

                    htf_p1_flag = False
                    htf_p12_flag = False
                    htf_p12_y_flag = False
                    if htf_tc is not None and htf_p1_h is not None and htf_p2_h is not None:
                        hi = int(np.searchsorted(htf_tc, tc[j_e], side="right")) - 1
                        if hi >= 0:
                            htf_p1_flag = bool(htf_p1_h[hi])
                            htf_p12_flag = bool(htf_p1_h[hi] or htf_p2_h[hi])
                            htf_p12_y_flag = bool(htf_p1_y[hi] or htf_p2_y[hi])

                    ex_step = r128.sim_xch3_stepbe_causal(ch, j_e, n - 1, side, sl_p, rk, cost_info, tc, step_be=True)
                    base = {
                        "sym": sym, "symbol": sym, "tf": tf, "micro_tf": tf, "pair": f"{pid}:{tf}",
                        "side": side, "j": j_e, "entry_close_ts": int(tc[j_e]), "tier": 1,
                        "pool": pid, "branch": br, "youth_strict": y_strict,
                        "stack_cnt": stack_cnt, "htf_p1": htf_p1_flag, "htf_p12": htf_p12_flag,
                    }
                    rec_step = {**base, **ex_step}

                    if pass_14t:
                        # Per-pool & branch breakdown
                        pools[f"{pid}|All_TFs|StepBE"].append(rec_step)
                        pools[f"{pid}|{grp}|StepBE"].append(rec_step)
                        if br in ("B1", "B2A"):
                            pools[f"{pid}_DeepB12|{grp}|StepBE"].append(rec_step)
                            pools[f"{pid}_DeepB12|All_TFs|StepBE"].append(rec_step)
                        if br in ("B3A", "B3B"):
                            pools[f"{pid}_RainbowB3|{grp}|StepBE"].append(rec_step)
                            pools[f"{pid}_RainbowB3|All_TFs|StepBE"].append(rec_step)
                        if br == "B1":
                            pools[f"{pid}_B1|{grp}|StepBE"].append(rec_step)
                        elif br == "B3B":
                            pools[f"{pid}_B3B|{grp}|StepBE"].append(rec_step)

                        # Same-chart Multi-Pool Stacking (1 vs >=2 vs 3)
                        if stack_cnt <= 1:
                            pools["Stack_1PoolOnly|All_TFs|StepBE"].append(rec_step)
                        else:
                            pools["Stack_2PlusPools|All_TFs|StepBE"].append(rec_step)
                            pools[f"Stack_2PlusPools|{grp}|StepBE"].append(rec_step)
                        if stack_cnt >= 3:
                            pools["Stack_3PoolsAll|All_TFs|StepBE"].append(rec_step)
                            pools[f"Stack_3PoolsAll|{grp}|StepBE"].append(rec_step)

                        # Causal Cross-TF Relay
                        if htf is not None:
                            if htf_p1_flag:
                                pools[f"{pid}|Relay_HTF_P1|StepBE"].append(rec_step)
                                pools["AllPools|Relay_HTF_P1|StepBE"].append(rec_step)
                            if htf_p12_flag:
                                pools["AllPools|Relay_HTF_P12|StepBE"].append(rec_step)
                                pools[f"AllPools|Relay_HTF_P12|{grp}|StepBE"].append(rec_step)
                            else:
                                pools["AllPools|Relay_Isolated|StepBE"].append(rec_step)
                                pools[f"AllPools|Relay_Isolated|{grp}|StepBE"].append(rec_step)
                            if htf_p12_y_flag:
                                pools["AllPools|Relay_HTF_P12_Youth|StepBE"].append(rec_step)

                        # Distilled Mid/Big candidates + ContFail_D6 exit pairing
                        is_midbig_clean = (grp in ("Big_120m_2d", "Mid_15m_60m")) and (br in ("B1", "B3A", "B3B"))
                        if pid == "P1" and is_midbig_clean:
                            pools["NR-P1v2_BigMid_B1B3|StepBE"].append(rec_step)
                            if htf_p12_flag:
                                pools["NR-P1v2_BigMid_HTF|StepBE"].append(rec_step)
                                ex_d6 = r132.sim_cont_fail_split_causal(ch, j_e, n - 1, side, sl_p, rk, cost_info, tc, allow_roll=True)
                                pools["NR-P1v2_BigMid_HTF|ContFail_D6"].append({**base, **ex_d6})
                        if is_midbig_clean and (stack_cnt >= 2 or htf_p12_flag):
                            pools["NR-P123_BigMid_StackOrHTF|StepBE"].append(rec_step)
                            ex_d6 = r132.sim_cont_fail_split_causal(ch, j_e, n - 1, side, sl_p, rk, cost_info, tc, allow_roll=True)
                            pools["NR-P123_BigMid_StackOrHTF|ContFail_D6"].append({**base, **ex_d6})

                    if pass_lc6:
                        pools[f"{pid}|LowCost6_Small|StepBE"].append(rec_step)
                        if br == "B3B":
                            pools[f"{pid}_B3B|LowCost6_Small|StepBE"].append(rec_step)
                            if y_strict:
                                pools[f"{pid}_B3B_Youth|LowCost6_Small|StepBE"].append(rec_step)
                        if y_strict:
                            pools[f"{pid}_Youth|LowCost6_Small|StepBE"].append(rec_step)
                        if stack_cnt >= 2:
                            pools["Stack_2PlusPools|LowCost6_Small|StepBE"].append(rec_step)
                        if br == "B3B" and y_strict and pid in ("P1", "P2"):
                            pools["NR-P12_B3B_LC6_Youth|StepBE"].append(rec_step)
                        if pid == "P1" and br == "B3B" and y_strict:
                            pools["NR-P1v2_B3B_LC6_Youth|StepBE"].append(rec_step)

    return {"root": root, "pools": dict(pools)}


def render_report_md(res: Dict[str, Any]) -> str:
    sc = res["self_checks"]
    ev = res["pool_evals"]
    rc = sc["s0012_recall"]
    n_v = max(1, rc["valid_n"])
    lines = [
        "# Run 135 探索报告：`Pool 1 v2` 修复（`14/14` + `S-0520` 拒绝）+ `Pool 1~3` 同构扩展 + 多池叠加与跨周期接力",
        "",
        f"- **数据截点 (`CUTOFF`)**：`{res['cutoff_str']}` · **脚本 SHA256**：`{res['script_sha256']}` · **耗时**：`{res['elapsed_sec']:.1f}s`",
        f"- **自检 (`PASS`)**：三池 `{sc['truncation_points']}` 点因果截断差=`{sc['truncation_diffs']}` / 镜像对称差=`{sc['symmetry_diffs']}` / `Pool 1` 正样本 **`{sc['pos_hits']}/{sc['pos_total']}`** / 破 `MA35` 反例 `S-0520` 拒绝=`{sc['s0520_rejected']}`",
        "",
        "## 1. 全 `STR-V2-0012` 样本库召回统计（`J ± 2`）& `Pool 1` 16 样本校验",
        f"- **全库有效入场样本（`N={rc['valid_n']}`）召回**：`Pool 1 v2 (35-60)` **`{rc['P1']} ({rc['P1']/n_v*100:.1f}%)`** · `Pool 2 (20-35)` **`{rc['P2']} ({rc['P2']/n_v*100:.1f}%)`** · `Pool 3 (10-20)` **`{rc['P3']} ({rc['P3']/n_v*100:.1f}%)`** · **`Union(P1∪P2∪P3)` = `{rc['Union_P123']}/{rc['valid_n']} ({rc['Union_P123']/n_v*100:.1f}%)`**",
        "",
        "| 样本编号 | 分支 | 命中 (`J±2`) | 匹配明细 |",
        "| :--- | :---: | :---: | :--- |",
    ]
    for s in sc["samples"]:
        lines.append(f"| `{s['sid']}` | `{s['group']}` | `{s['hit_j_pm2']}` | `{s['matches']}` |")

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

    _add_table("2. `Pool 1 v2` vs `Pool 2 (20-35)` vs `Pool 3 (10-20)` 三池分周期表现（`StepBE`）", [
        "P1|All_TFs|StepBE", "P2|All_TFs|StepBE", "P3|All_TFs|StepBE",
        "P1|Big_120m_2d|StepBE", "P2|Big_120m_2d|StepBE", "P3|Big_120m_2d|StepBE",
        "P1|Mid_15m_60m|StepBE", "P2|Mid_15m_60m|StepBE", "P3|Mid_15m_60m|StepBE",
        "P1|LowCost6_Small|StepBE", "P2|LowCost6_Small|StepBE", "P3|LowCost6_Small|StepBE",
        "P1_B1|Big_120m_2d|StepBE", "P2_B1|Big_120m_2d|StepBE", "P3_B1|Big_120m_2d|StepBE",
        "P1_B1|Mid_15m_60m|StepBE", "P2_B1|Mid_15m_60m|StepBE", "P3_B1|Mid_15m_60m|StepBE",
        "P1_B3B_Youth|LowCost6_Small|StepBE", "P2_B3B_Youth|LowCost6_Small|StepBE", "P3_B3B_Youth|LowCost6_Small|StepBE",
    ])
    _add_table("3. 同图多池叠加（`1` vs `>=2` vs `3` 池）& 因果跨周期接力（`HTF Relay`）", [
        "Stack_1PoolOnly|All_TFs|StepBE", "Stack_2PlusPools|All_TFs|StepBE", "Stack_3PoolsAll|All_TFs|StepBE",
        "Stack_2PlusPools|Big_120m_2d|StepBE", "Stack_3PoolsAll|Big_120m_2d|StepBE",
        "Stack_2PlusPools|Mid_15m_60m|StepBE", "Stack_3PoolsAll|Mid_15m_60m|StepBE",
        "Stack_2PlusPools|LowCost6_Small|StepBE",
        "AllPools|Relay_Isolated|StepBE", "AllPools|Relay_HTF_P12|StepBE", "AllPools|Relay_HTF_P1|StepBE", "AllPools|Relay_HTF_P12_Youth|StepBE",
        "AllPools|Relay_Isolated|Big_120m_2d|StepBE", "AllPools|Relay_HTF_P12|Big_120m_2d|StepBE",
        "AllPools|Relay_Isolated|Mid_15m_60m|StepBE", "AllPools|Relay_HTF_P12|Mid_15m_60m|StepBE",
    ])
    _add_table("4. 蒸馏组合候选 `D-65` 立档对比（`StepBE` vs `ContFail_D6`）", [
        "NR-P1v2_B3B_LC6_Youth|StepBE", "NR-P12_B3B_LC6_Youth|StepBE",
        "NR-P1v2_BigMid_B1B3|StepBE", "NR-P1v2_BigMid_HTF|StepBE", "NR-P1v2_BigMid_HTF|ContFail_D6",
        "NR-P123_BigMid_StackOrHTF|StepBE", "NR-P123_BigMid_StackOrHTF|ContFail_D6",
    ])
    return "\n".join(lines)


def main() -> None:
    t0 = time.time()
    script_sha = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()[:12]
    cost_table = r123.load_full_cost_table()

    sc = run_self_checks(cost_table)
    print(
        f"Self-check PASS: pos_hits={sc['pos_hits']}/{sc['pos_total']}, s0520_rejected={sc['s0520_rejected']}, "
        f"trunc={sc['truncation_diffs']}, sym={sc['symmetry_diffs']}, s0012_recall={sc['s0012_recall']}"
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
    standalone_strategies_d65: Dict[str, Any] = {}
    stand_keys = {
        "NR-P1v2_B3B_LC6_Youth|StepBE", "NR-P12_B3B_LC6_Youth|StepBE",
        "NR-P1v2_BigMid_B1B3|StepBE", "NR-P1v2_BigMid_HTF|StepBE", "NR-P1v2_BigMid_HTF|ContFail_D6",
        "NR-P123_BigMid_StackOrHTF|StepBE", "NR-P123_BigMid_StackOrHTF|ContFail_D6",
    }
    for k in sorted(all_pools.keys()):
        raw = all_pools[k]
        if not raw:
            continue
        t_a = min(int(t["entry_close_ts"]) for t in raw)
        fn, fwr, f2r = r131._forward_sum_2t(raw)
        pack = {
            "Full": r131._eval_split(raw, t_a, CUTOFF_TS),
            "Pre2025": r131._eval_split(raw, t_a, SPLIT_2025_TS - 1) if t_a < SPLIT_2025_TS else {"n_trades": 0},
            "Design_2025_2026": r131._eval_split(raw, max(t_a, SPLIT_2025_TS), CUTOFF_TS),
            "fwd_n": fn, "fwd_wr_pct": fwr, "fwd_sum_2t_r": f2r,
        }
        pool_evals[k] = pack
        if k in stand_keys:
            standalone_strategies_d65[k] = pack

    res = {
        "run": 135,
        "cutoff_str": CUTOFF_STR,
        "cutoff_ts": CUTOFF_TS,
        "forward_freeze_ts": FORWARD_FREEZE_TS,
        "script_sha256": script_sha,
        "elapsed_sec": round(time.time() - t0, 2),
        "self_checks": sc,
        "pool_evals": pool_evals,
        "standalone_strategies_d65": standalone_strategies_d65,
    }
    out_json = RUN_DIR / "results_run135.json"
    out_md = RUN_DIR / "report.md"
    out_json.write_text(json.dumps(res, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    out_md.write_text(render_report_md(res) + "\n", encoding="utf-8")
    print(f"[Run 135] Completed in {res['elapsed_sec']:.1f}s -> {out_json.name} & {out_md.name}")


if __name__ == "__main__":
    main()
