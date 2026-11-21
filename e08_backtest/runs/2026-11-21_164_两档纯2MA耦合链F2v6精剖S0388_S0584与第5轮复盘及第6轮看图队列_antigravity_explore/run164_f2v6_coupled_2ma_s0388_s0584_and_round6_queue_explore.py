#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Run 164 (explore · strictly D-59 zero-P&L visual pattern research):
Upgrades pure 2MA Wave-1 closure on active pairs (5-10 / 10-20, W1-only) via zero-magic-number F2_v6(f, m)
after deep kinematic anatomy of STR-V2-0012/S-0388 & STR-V2-0012/S-0584 and full 20/20 Round-5 autopsy:
  - ChainS1: separates non-orbit impulse arches (s1_len <= m) from long parallel creep and bans fast-curve
    mid-leg potholes (has_pothole_s1 + interior EMA_f stall on non-bell arches);
  - ChainS2: evaluates genuine coupled pullback + upstream MA3/MA5 vanguard alignment BEFORE setting fired=True
    (blocks airborne floats, high-box plateau chops, and 1-bar SMA window-exit phantoms from locking out real W1),
    and restores zero-axis deadband |x| >= ATR/m on valley flip counting.
Reconciles:
  1) Deep anatomy of S-0388, S-0584, and S-0626 (re-attributed to 5-10 / 5-10-20);
  2) 16 Gold samples (16/16 J==0 both pw/nopw) & 6 benchmarks (6/6 J==0 incl. DCE.p 10m 10:00 & SHFE.ni 5m 21:00);
  3) Full 20/20 Round-5 autopsy (F2_v6 + v4_engine cross-audit) & R1~R5 85 active blind cards ablation (100% purity);
  4) STR-V2-0012 full library cluster recall & miss attribution (F2_v4..v6 vs v4_engine);
  5) Full Design_2025_2026 scan (zero P&L) and 20 spoiler-free Round-6 cards with natural ~22% 真浅S proportions.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import random
import subprocess
import sys
import time
import warnings
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

import numpy as np

warnings.filterwarnings("ignore", category=RuntimeWarning)

RUN_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = RUN_DIR.parent.parent.parent
RESEARCH_UI_DIR = PROJECT_ROOT / "research-ui"
RUN159_DIR = (
    PROJECT_ROOT
    / "e08_backtest"
    / "runs"
    / "2026-11-21_159_纯2MA零魔数识别器与当下流畅度标杆对账及第1轮研究队列看图_antigravity_explore"
)
RUN160_DIR = (
    PROJECT_ROOT
    / "e08_backtest"
    / "runs"
    / "2026-11-21_160_三档纯2MA零魔数F2v2修复12金标精剖与第2轮研究队列看图_antigravity_explore"
)
RUN161_DIR = (
    PROJECT_ROOT
    / "e08_backtest"
    / "runs"
    / "2026-11-21_161_两档纯2MA_5_10与10_20一二阶段双流畅度F2v3修复与第3轮研究队列看图_antigravity_explore"
)
RUN162_DIR = (
    PROJECT_ROOT
    / "e08_backtest"
    / "runs"
    / "2026-11-21_162_两档纯2MA首波W1聚焦F2v4修复14金标与S0623_S0624对账及第4轮看图队列_antigravity_explore"
)
RUN163_DIR = (
    PROJECT_ROOT
    / "e08_backtest"
    / "runs"
    / "2026-11-21_163_两档纯2MA收官F2v5慢线动态主权重与僵尸锁段修复15金标及第5轮看图队列_antigravity_explore"
)

for p in (PROJECT_ROOT, RESEARCH_UI_DIR, RUN159_DIR, RUN160_DIR, RUN161_DIR, RUN162_DIR, RUN163_DIR):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import run159_pure_2ma_fluency_recognizer_explore as r159  # noqa: E402
import run160_f2v2_3pairs_gold12_and_round2_queue_explore as r160  # noqa: E402
import run161_f2v3_2pairs_dual_fluency_and_round3_queue_explore as r161  # noqa: E402
import run162_f2v4_2pairs_w1_gold14_and_round4_queue_explore as r162  # noqa: E402
import run163_f2v5_2pairs_slow_weight_gold15_and_round5_queue_explore as r163  # noqa: E402
import data_adapter as da  # noqa: E402
import model_review as mr  # noqa: E402
import snapshot_resolver as sr  # noqa: E402
import store as ui_store  # noqa: E402
from live_monitor.dynamic_blocks import v4_engine  # noqa: E402

r155 = r159.r155
r123 = r159.r123

DATA_CUTOFF = r159.DATA_CUTOFF
CUTOFF_TS = r159.CUTOFF_TS
DESIGN_START = r159.DESIGN_START
DESIGN_START_TS = r159.DESIGN_START_TS
TFS: Tuple[str, ...] = r159.TFS
ROOT_TO_NAME = r159.ROOT_TO_NAME

ACTIVE_PAIRS: Tuple[Tuple[int, int], ...] = ((5, 10), (10, 20))
ALL_DIAG_PAIRS: Tuple[Tuple[int, int], ...] = ((5, 10), (10, 20), (20, 35))
PAIR_LABELS: Dict[Tuple[int, int], str] = {p: f"{p[0]}-{p[1]}" for p in ALL_DIAG_PAIRS}
STRAT_TAGS_V6: Dict[Tuple[int, int], str] = {p: f"F2v6_{p[0]}_{p[1]}" for p in ALL_DIAG_PAIRS}

QUEUE_ID = "run164_f2v6_2pairs_w1_round6"
QUEUE_TITLE = "Run164 两档纯2MA耦合链W1_F2v6第6轮看图"
QUEUES_DIR = PROJECT_ROOT / "strategy-research-v2" / "MR-模型复盘" / "research_queues"
QUEUE_PATH = QUEUES_DIR / f"{QUEUE_ID}.json"

SHADOW_LEDGER_PATH = PROJECT_ROOT / "live_monitor" / "state" / "shadow_strategy_ledgers.json"
SIGNALS_INDEX_PATH = PROJECT_ROOT / "live_monitor" / "state" / "signals_index.json"
LEDGER_SAMPLES_PATH = PROJECT_ROOT / "strategy-research-v2" / "MR-模型复盘" / "sample_intake_ledger.json"

ROUND1_MANIFEST_PATH = r163.ROUND1_MANIFEST_PATH
ROUND1_JUDG_PATH = r163.ROUND1_JUDG_PATH
ROUND2_MANIFEST_PATH = r163.ROUND2_MANIFEST_PATH
ROUND2_JUDG_PATH = r163.ROUND2_JUDG_PATH
ROUND3_MANIFEST_PATH = r163.ROUND3_MANIFEST_PATH
ROUND3_JUDG_PATH = r163.ROUND3_JUDG_PATH
ROUND4_MANIFEST_PATH = r163.ROUND4_MANIFEST_PATH
ROUND4_JUDG_PATH = r163.ROUND4_JUDG_PATH
ROUND5_MANIFEST_PATH = RUN163_DIR / "queue_manifest_round5.json"
ROUND5_JUDG_PATH = QUEUES_DIR / "run163_f2v5_2pairs_w1_round5.judgments.jsonl"

GOLD_16_SPECS: List[Dict[str, Any]] = list(r162.GOLD_14_SPECS) + [
    {
        "sid": "S-0626",
        "pair": "5-10",
        "override_jt": None,
        "event_id": "EV-12",
        "note": "沪锡 30m 5-10多 (叠加MA20托底的5-10-20标杆；从10-20改归5-10以关闭7%伪浅S后门)",
    },
    {
        "sid": "S-0388",
        "pair": "10-20",
        "override_jt": None,
        "event_id": "EV-13",
        "note": "菜油 OI701 s60m 10-20空 (MA10平滑圆弧+MA20托底标准W1三阶段)",
    },
]
EXTRA_SAMPLE_SPECS: List[Dict[str, Any]] = list(r162.EXTRA_SAMPLE_SPECS)


def fmt_ui_dt(ts: int) -> str:
    return r161.fmt_ui_dt(ts)


def has_pothole_s1(arr: np.ndarray, f: int, m: int) -> bool:
    """
    Detect drawn fast-MA Stage-1 mid-leg potholes using only (f, m):
      1) running velocity collapses below f/(f+m) (=1/3) of running peak then ticks back up; or
      2) running velocity dips below (m-f)/m (=1/2) of running peak and re-spikes by > f/(f+m) of peak.
    """
    if len(arr) < 3:
        return False
    rmx = float(arr[0])
    rmn = float(arr[0])
    jerk_r = float(f) / float(f + m)
    half_r = float(m - f) / float(m)
    for val in arr[1:]:
        x = float(val)
        if x < rmn:
            rmn = x
        if rmn < jerk_r * rmx and x > rmn:
            return True
        if rmn < half_r * rmx and x > rmn and min(rmx - rmn, x - rmn) > jerk_r * rmx:
            return True
        if x > rmx:
            rmx = rmn = x
    return False


def _scan_f2_v6_core(
    o: np.ndarray,
    h: np.ndarray,
    l: np.ndarray,
    c: np.ndarray,
    tick: float,
    atr: np.ndarray,
    f: int,
    m: int,
    side: int,
    min_j: int = 0,
    precomputed: Optional[Dict[str, Any]] = None,
    allow_prewarm_backscan: bool = False,
    enabled_flags: Optional[Set[str]] = None,
) -> List[Dict[str, Any]]:
    """
    Universal zero-magic-number pure 2MA Wave-1 closure recognizer F2_v6(f, m).
    Only uses periods (3, 5, f, m), integers (0, 1, 2), and ATR.
    Structural modules over F2_v5 (enabled_flags={"fixZ","fixE","fixF","chainS1","chainS2"}):
      - ChainS1: Stage-1 impulse-arch bound (s1_len <= m), drawn-SMA pothole ban, non-bell EMA stall ban;
      - ChainS2: coupled MA3/MA5 vanguard & genuine Stage-2 valley BEFORE fired=True (no airborne floats,
        no high-box plateau chops, no 1-bar SMA window-exit phantoms) + ATR/m flat-hover flip deadband.
    """
    flags = {"fixZ", "fixE", "fixF", "chainS1", "chainS2"} if enabled_flags is None else enabled_flags
    use_chain_s1 = "chainS1" in flags
    use_chain_s2 = "chainS2" in flags

    n = len(c)
    if n <= max(m + 2, f + 3):
        return []

    if precomputed is not None:
        mf = precomputed["sma"][f]
        mm = precomputed["sma"][m]
        m3 = precomputed["sma"][3]
        m5 = precomputed["sma"][5]
        ef = precomputed["ema"].get(f)
        if ef is None:
            ef = r159.compute_ema(c, f)
        em = precomputed["ema"][m]
        e5 = precomputed["ema"][5]
    else:
        mf = r159.compute_sma(c, f)
        mm = r159.compute_sma(c, m)
        m3 = r159.compute_sma(c, 3)
        m5 = r159.compute_sma(c, 5)
        ef = r159.compute_ema(c, f)
        em = r159.compute_ema(c, m)
        e5 = r159.compute_ema(c, 5)

    out: List[Dict[str, Any]] = []
    in_reg = False
    t_cross = -1
    t_s1 = -1
    t_pk = -1
    t_val_start = -1
    neg_g_cnt = 0
    pk_g = -1e18
    pb_ext = 0.0
    saw_expand = False
    saw_shrink = False
    fired = False

    start_j = max(m + 2, f + 3)
    for j in range(start_j, n):
        if not (
            np.isfinite(mm[j])
            and np.isfinite(mm[j - 2])
            and np.isfinite(em[j])
            and np.isfinite(em[j - 2])
            and np.isfinite(mf[j])
            and np.isfinite(mf[j - 2])
            and np.isfinite(ef[j])
            and np.isfinite(ef[j - 2])
            and np.isfinite(m3[j])
            and np.isfinite(m3[j - 1])
            and np.isfinite(m5[j])
            and np.isfinite(m5[j - 1])
            and np.isfinite(e5[j])
            and np.isfinite(e5[j - 1])
        ):
            in_reg = False
            continue

        g_now = float(side) * (float(mf[j]) - float(mm[j]))
        g_prv = float(side) * (float(mf[j - 1]) - float(mm[j - 1]))
        vf_now = float(side) * (float(mf[j]) - float(mf[j - 1]))
        vf_prv = float(side) * (float(mf[j - 1]) - float(mf[j - 2]))
        vm_now = float(side) * (float(mm[j]) - float(mm[j - 1]))
        ext_j = float(l[j]) if side == 1 else float(h[j])

        unexpired_undercut = True
        if ("fixZ" in flags) and in_reg and (not fired):
            if ((j - t_val_start) > m) or (t_cross >= 0 and (j - t_cross) > (f + 2 * m)):
                unexpired_undercut = False

        if g_now <= 0.0:
            if (
                in_reg
                and (not fired)
                and unexpired_undercut
                and saw_expand
                and (vm_now >= 0.0)
                and (-g_now < pk_g)
                and ((neg_g_cnt + 1) <= f)
            ):
                neg_g_cnt += 1
                pb_ext = min(pb_ext, ext_j) if side == 1 else max(pb_ext, ext_j)
                if g_now < g_prv:
                    saw_shrink = True
            else:
                in_reg = False
                continue
        else:
            if not in_reg:
                in_reg = True
                if g_prv <= 0.0 and g_now > 0.0:
                    t_cross = j
                    saw_expand = True
                elif allow_prewarm_backscan:
                    tc = j
                    while tc > 0 and np.isfinite(mm[tc]) and float(side) * (float(mf[tc]) - float(mm[tc])) > 0.0:
                        tc -= 1
                    t_cross = tc + 1
                    saw_expand = bool(tc >= 0 and np.isfinite(mm[tc]))
                else:
                    t_cross = -1
                    saw_expand = False
                t_s1 = t_pk = t_val_start = j
                neg_g_cnt = 0
                pk_g = g_now
                pb_ext = ext_j
                saw_shrink = False
                fired = False
                continue

            if g_prv <= 0.0 and g_now > 0.0 and neg_g_cnt > 0 and (not fired):
                if g_now > pk_g:
                    t_cross = t_s1 = j
                    neg_g_cnt = 0

            if not fired:
                if g_now > pk_g:
                    if g_now > g_prv:
                        saw_expand = True
                    t_pk = t_val_start = j
                    pk_g = g_now
                    pb_ext = ext_j
                    saw_shrink = False
                else:
                    pb_ext = min(pb_ext, ext_j) if side == 1 else max(pb_ext, ext_j)
                    if g_now < g_prv:
                        saw_shrink = True
            else:
                continue

        if fired or (t_cross < 0) or ((j - t_cross) > (f + 2 * m)):
            continue
        if (not saw_expand) or (not saw_shrink) or (j <= t_val_start) or ((j - t_val_start) > m):
            continue

        aj = float(atr[j]) if (j < len(atr) and np.isfinite(atr[j]) and atr[j] > 0.0) else float(tick)
        tol_v = aj / float(f + m)
        flat_v = aj / float(m)
        jerk_r = float(f) / float(f + m)

        if pk_g <= (float(f) / float(m)) * aj:
            continue
        if g_now <= 0.0:
            if (g_prv > 0.0) or (vf_now < flat_v):
                continue

        vf_leg1 = float(side) * (mf[t_s1 : t_pk + 1] - mf[t_s1 - 1 : t_pk])
        vef_leg1 = float(side) * (ef[t_s1 : t_pk + 1] - ef[t_s1 - 1 : t_pk])
        vm_leg1 = float(side) * (mm[t_s1 : t_pk + 1] - mm[t_s1 - 1 : t_pk])
        s1_len = t_pk - t_s1 + 1
        if use_chain_s1 and s1_len > m:
            continue
        if len(vf_leg1) == 0 or float(np.min(vf_leg1)) <= 0.0:
            continue
        mm_gain = float(side) * (float(mm[t_pk]) - float(mm[t_s1 - 1]))
        ef_gain = float(side) * (float(ef[t_pk]) - float(ef[t_s1 - 1]))
        if (mm_gain <= 0.0) or (ef_gain <= mm_gain):
            continue
        if any((vm_leg1[u] < vm_leg1[u - 1] < vm_leg1[u - 2] < 0.0) for u in range(2, len(vm_leg1))):
            continue

        f_s1_val = r161._bell_eff(vf_leg1)
        if use_chain_s1:
            if (s1_len <= m) and r161._has_jerk(vf_leg1, jerk_r) and r161._has_jerk(vef_leg1, jerk_r):
                continue
            if has_pothole_s1(vf_leg1, f, m):
                continue
            if len(vef_leg1) >= 3 and float(np.min(vef_leg1[1:])) <= tol_v and f_s1_val <= (float(f) / float(m)):
                continue
        else:
            if (s1_len <= m) and r161._has_jerk(vf_leg1, jerk_r) and r161._has_jerk(vef_leg1, jerk_r):
                continue

        v_m_win = float(side) * (mm[t_val_start : j + 1] - mm[t_val_start - 1 : j])
        ve_m_win = float(side) * (em[t_val_start : j + 1] - em[t_val_start - 1 : j])
        if not np.all(np.isfinite(v_m_win)) or not np.all(np.isfinite(ve_m_win)):
            continue
        if float(v_m_win[-1]) <= 0.0 or float(ve_m_win[-1]) <= 0.0:
            continue
        if any((v_m_win[u] <= 0.0 and v_m_win[u + 1] <= 0.0) for u in range(len(v_m_win) - 1)):
            continue
        if not np.all(v_m_win[1:] >= 0.0):
            continue

        vm_prv = float(side) * (float(mm[j - 1]) - float(mm[j - 2]))
        vem_now = float(ve_m_win[-1])
        vem_prv = float(side) * (float(em[j - 1]) - float(em[j - 2]))
        vm_tpk = float(side) * (float(mm[t_pk]) - float(mm[t_pk - 1]))
        vem_tpk = float(side) * (float(em[t_pk]) - float(em[t_pk - 1]))

        speed_floor = (vm_now >= flat_v) and (vem_now >= flat_v or vm_now >= (2.0 / float(m)) * aj)
        not_slowed = (
            (vm_now >= vm_tpk)
            or (vem_now >= vem_tpk)
            or (vm_now >= (float(f) / float(m)) * aj and vem_now >= (float(f) / float(m)) * aj)
        )
        bar_turn_ok = (
            (vm_now >= vm_prv and vem_now >= vem_prv)
            or (vm_now >= vm_prv and (vm_now >= vm_tpk or vem_now >= vem_tpk))
            or (vem_now >= vem_prv and (vm_now >= vm_tpk or vem_now >= vm_tpk))
        )
        if not (speed_floor and not_slowed and bar_turn_ok):
            continue

        w0 = max(t_s1, j - f + 1)
        if w0 < 1:
            continue
        bad_flips = False
        flips = 0
        deadband = flat_v if use_chain_s2 else 0.0
        for seg_s in (w0, t_val_start + 1):
            v_seg = float(side) * (mf[seg_s : j + 1] - mf[seg_s - 1 : j])
            if use_chain_s2:
                s_seg = [1 if x > 0.0 else -1 for x in v_seg if abs(x) >= deadband]
            else:
                s_seg = [1 if x > 0.0 else -1 for x in v_seg if x != 0.0]
            fl = sum(1 for u in range(1, len(s_seg)) if s_seg[u] != s_seg[u - 1])
            if seg_s == w0:
                flips = fl
            if fl > 2:
                bad_flips = True
                break
        if bad_flips:
            continue

        vf_pb_pre = float(side) * (mf[t_val_start + 1 : j] - mf[t_val_start : j - 1])
        if len(vf_pb_pre) == 0:
            continue
        vf_min = float(np.min(vf_pb_pre))
        vf_s1_max = float(np.max(vf_leg1))
        vf_ceil = max(
            flat_v,
            min(jerk_r * vf_s1_max, (float(f) / float(m)) * float(np.min(v_m_win))),
        )
        if vf_min > vf_ceil or (vf_s1_max - vf_min) < tol_v:
            continue

        if use_chain_s2:
            exts_strict = l[t_val_start + 1 : j] if side == 1 else h[t_val_start + 1 : j]
            pen_strict = float(np.max(float(side) * (mf[t_val_start + 1 : j] - exts_strict)))
            if pen_strict < -flat_v:
                continue
            s1_max_c = float(np.max(float(side) * c[t_s1 : t_pk + 1]))
            s1_max_ext = float(np.max(float(side) * (h[t_s1 : t_pk + 1] if side == 1 else l[t_s1 : t_pk + 1])))
            n_higher_c = int(np.sum((float(side) * c[t_val_start + 1 : j]) > s1_max_c))
            n_higher_ext = int(
                np.sum((float(side) * (h[t_val_start + 1 : j] if side == 1 else l[t_val_start + 1 : j])) > s1_max_ext)
            )
            if (vf_min > 0.0 and n_higher_c >= 2) or (n_higher_ext >= 3):
                continue

            if vf_min > 0.0:
                g_min_strict = float(np.min(float(side) * (mf[t_val_start + 1 : j] - mm[t_val_start + 1 : j])))
                g_end_all = min(g_min_strict, g_now)
                v3_pb_seq = float(side) * (m3[t_val_start + 1 : j] - m3[t_val_start : j - 1])
                v3_min_pb = float(np.min(v3_pb_seq))
                c_drop_s1 = s1_max_c - float(np.min(float(side) * c[t_val_start + 1 : j]))
                real_gap_shrink = (pk_g - g_end_all) >= (float(f) / float(2 * m)) * pk_g
                real_vanguard_dip = (pen_strict >= 0.0) and (v3_min_pb < 0.0) and (c_drop_s1 >= (float(f) / float(m)) * aj)
                if not (real_gap_shrink or real_vanguard_dip):
                    continue
                if (pen_strict > aj) and ((pk_g - g_min_strict) < (float(m - f) / float(m)) * pk_g):
                    continue
        else:
            if vf_min >= 0.0:
                g_min_pb = float(np.min(float(side) * (mf[t_val_start : j] - mm[t_val_start : j])))
                exts_pb = l[t_val_start : j] if side == 1 else h[t_val_start : j]
                pen_mf = float(np.max(float(side) * (mf[t_val_start : j] - exts_pb)))
                if (pen_mf > aj) and ((pk_g - g_min_pb) < (float(m - f) / float(m)) * pk_g):
                    continue

        if vf_min > 0.0 and len(vf_pb_pre) >= 2:
            t_v = int(np.argmin(vf_pb_pre))
            mono_dn = all(vf_pb_pre[k] <= vf_pb_pre[k - 1] + tol_v for k in range(1, t_v + 1))
            mono_up = all(vf_pb_pre[k] + tol_v >= vf_pb_pre[k - 1] for k in range(t_v + 1, len(vf_pb_pre)))
            if not (mono_dn and mono_up):
                continue

        if (j - t_val_start) >= 3 and j >= 3:
            prior_rally = (
                (float(side) * (float(c[j - 2]) - float(mf[j - 2])) > 0.0)
                and (float(side) * (float(c[j - 1]) - float(mf[j - 1])) > 0.0)
                and (float(side) * (float(c[j - 2]) - float(c[j - 3])) > 0.0)
                and (float(side) * (float(c[j - 1]) - float(c[j - 2])) > 0.0)
            )
            ma_stalled = (vf_prv <= 0.0) and (float(side) * (float(mf[j - 2]) - float(mf[j - 3])) <= 0.0)
            if prior_rally and ma_stalled:
                continue

        v3_now = float(side) * (float(m3[j]) - float(m3[j - 1]))
        v5_now = float(side) * (float(m5[j]) - float(m5[j - 1]))
        ve5_now = float(side) * (float(e5[j]) - float(e5[j - 1]))
        vef_now = float(side) * (float(ef[j]) - float(ef[j - 1]))
        vef_prv = float(side) * (float(ef[j - 1]) - float(ef[j - 2]))
        k_ok = (
            (float(side) * (float(c[j]) - float(o[j])) > 0.0)
            and (float(side) * (float(c[j]) - float(mf[j])) > 0.0)
            and (float(side) * (float(c[j]) - float(mm[j])) > 0.0)
        )
        dvf = vf_now - vf_prv
        if use_chain_s2:
            v5_aligned = (f <= 5) or (v5_now > 0.0) or ((j - t_val_start) < 3 and ve5_now > 0.0)
            vanguard_ok = (v3_now > 0.0) and v5_aligned
        else:
            vanguard_ok = v3_now > 0.0

        if vf_min > 0.0:
            f_turn_raw = (vf_now >= tol_v) and (vf_now > vf_prv) and (vef_now > 0.0) and vanguard_ok
        else:
            std_bent_raw = (vf_now > 0.0) and (vf_now > vf_prv) and (vef_now > 0.0) and vanguard_ok
            quasi_flat_bent = (
                (g_now > 0.0)
                and (vf_prv < 0.0)
                and (vf_now >= -tol_v)
                and (dvf >= tol_v)
                and (vef_now > vef_prv)
                and (vef_now >= aj / float(f))
                and (v3_now >= aj / float(f))
                and vanguard_ok
            )
            f_turn_raw = std_bent_raw or quasi_flat_bent
        if not (k_ok and f_turn_raw):
            continue

        # Structural trigger reached -> lock out W2 from impersonating W1
        fired = True

        if ("fixE" in flags) and (vf_min > 0.0):
            if vm_now <= vm_prv:
                continue
            vem_pre_seq = float(side) * (em[t_s1 : j] - em[t_s1 - 1 : j - 1])
            consec_drop = 0
            bad_vem_decay = False
            for u in range(1, len(vem_pre_seq)):
                if vem_pre_seq[u] < vem_pre_seq[u - 1]:
                    consec_drop += 1
                    if consec_drop > 3:
                        bad_vem_decay = True
                        break
                else:
                    consec_drop = 0
            if bad_vem_decay:
                continue

        if "fixF" in flags:
            if (vf_min <= 0.0) or ((j - t_val_start) >= 3):
                if dvf < tol_v:
                    continue

        if j < min_j:
            continue

        shallow_pos_vf = bool((vf_min > 0.0) and (vf_now > 0.0))
        sl_price = float(pb_ext) - float(side) * float(tick)
        stop_dist = max(float(side) * (float(c[j]) - sl_price), float(tick))
        vf_pb_diag = float(side) * (mf[t_val_start : j + 1] - mf[t_val_start - 1 : j])
        out.append(
            {
                "j": int(j),
                "side": int(side),
                "f": int(f),
                "m": int(m),
                "wave_ord": 1,
                "reg_age": int(j - t_cross),
                "t_cross": int(t_cross),
                "t_s1": int(t_s1),
                "t_pk": int(t_pk),
                "t_val_start": int(t_val_start),
                "len_pb": int(j - t_val_start),
                "flips": int(flips),
                "shallow_pos_vf": shallow_pos_vf,
                "f_s1_bell": round(f_s1_val, 4),
                "f_s2_valley": round(r161._valley_eff(vf_pb_diag), 4),
                "pb_ext": float(pb_ext),
                "sl_price": float(sl_price),
                "stop_dist": float(stop_dist),
                "stop_ticks": float(stop_dist / float(tick)),
                "stop_atr": float(stop_dist / aj),
                "atr_ticks": float(aj / float(tick)),
            }
        )
    return out


def scan_f2_v6_pair(
    o: np.ndarray,
    h: np.ndarray,
    l: np.ndarray,
    c: np.ndarray,
    tick: float,
    atr: np.ndarray,
    f: int,
    m: int,
    side: int,
    min_j: int = 0,
    precomputed: Optional[Dict[str, Any]] = None,
    allow_prewarm_backscan: bool = False,
) -> List[Dict[str, Any]]:
    return _scan_f2_v6_core(o, h, l, c, tick, atr, f, m, side, min_j, precomputed, allow_prewarm_backscan, enabled_flags=None)


def _sig_key(e: Dict[str, Any]) -> Tuple[Any, ...]:
    return r163._sig_key(e)


def run_p0_selfchecks(cost_table: Dict[str, Dict[str, float]]) -> Dict[str, Any]:
    series_5 = [
        ("KQ.i@DCE.jm", "5m"),
        ("KQ.i@GFEX.lc", "15m"),
        ("KQ.i@DCE.p", "30m"),
        ("KQ.i@SHFE.ru", "60m"),
        ("KQ.i@CZCE.SA", "120m"),
    ]
    rng = random.Random(164001)
    trunc_diffs = 0
    trunc_total_sigs = 0
    trunc_points_checked = 0

    for sym, tf in series_5:
        bars = r155.load_bars_strict(sym, tf, CUTOFF_TS)
        tick_s = r160._tick_for(cost_table, sym)
        o_f, h_f, l_f, c_f = r159._bars_to_arrays(bars)
        pack_f = r159.precompute_ma_pack(h_f, l_f, c_f)
        full_maps: Dict[Tuple[int, int, int], set] = {}
        for f, m in ALL_DIAG_PAIRS:
            for side in (1, -1):
                fe = scan_f2_v6_pair(o_f, h_f, l_f, c_f, tick_s, pack_f["atr"], f, m, side, 0, pack_f)
                full_maps[(f, m, side)] = {_sig_key(e) for e in fe}
        lo_cp = max(200, len(bars) - 1800)
        hi_cp = len(bars) - 20
        for cp in sorted(rng.sample(range(lo_cp, hi_cp), 6)):
            trunc_points_checked += 1
            sub = bars[: cp + 1]
            o_s, h_s, l_s, c_s = r159._bars_to_arrays(sub)
            pack_s = r159.precompute_ma_pack(h_s, l_s, c_s)
            for f, m in ALL_DIAG_PAIRS:
                for side in (1, -1):
                    se = scan_f2_v6_pair(o_s, h_s, l_s, c_s, tick_s, pack_s["atr"], f, m, side, 0, pack_s)
                    s_set = {_sig_key(e) for e in se}
                    e_set = {x for x in full_maps[(f, m, side)] if x[0] <= cp}
                    if s_set != e_set:
                        trunc_diffs += len(s_set ^ e_set)
                    trunc_total_sigs += len(s_set)

    mirror_diffs = 0
    mirror_checked = 0
    mirror_per_tf: Dict[str, int] = {}
    for tf in TFS:
        bars_tf = r155.load_bars_strict("KQ.i@DCE.p", tf, CUTOFF_TS)
        tick_p = r160._tick_for(cost_table, "KQ.i@DCE.p")
        mbars_tf = r155._mirror_bars_preserve(bars_tf)
        o1, h1, l1, c1 = r159._bars_to_arrays(bars_tf)
        o2, h2, l2, c2 = r159._bars_to_arrays(mbars_tf)
        p1 = r159.precompute_ma_pack(h1, l1, c1)
        p2 = r159.precompute_ma_pack(h2, l2, c2)
        tf_diff = 0
        for f, m in ALL_DIAG_PAIRS:
            for side in (1, -1):
                e_orig = scan_f2_v6_pair(o1, h1, l1, c1, tick_p, p1["atr"], f, m, side, 0, p1)
                e_mir = scan_f2_v6_pair(o2, h2, l2, c2, tick_p, p2["atr"], f, m, -side, 0, p2)
                s_orig = {(e["j"], e["wave_ord"], e["len_pb"], e["flips"], e["shallow_pos_vf"], round(e["stop_ticks"], 6)) for e in e_orig}
                s_mir = {(e["j"], e["wave_ord"], e["len_pb"], e["flips"], e["shallow_pos_vf"], round(e["stop_ticks"], 6)) for e in e_mir}
                if s_orig != s_mir:
                    tf_diff += len(s_orig ^ s_mir)
                mirror_checked += len(s_orig)
        mirror_diffs += tf_diff
        mirror_per_tf[tf] = tf_diff

    min_j_diffs = 0
    for tf in ("5m", "120m"):
        bars_mj = r155.load_bars_strict("KQ.i@SHFE.ru", tf, CUTOFF_TS)
        tick_ru = r160._tick_for(cost_table, "KQ.i@SHFE.ru")
        times_c = np.array([r155.bar_close_ts_strict(b, tf) for b in bars_mj], dtype=np.int64)
        mj = r155._first_design_idx_strict(times_c)
        o_m, h_m, l_m, c_m = r159._bars_to_arrays(bars_mj)
        p_m = r159.precompute_ma_pack(h_m, l_m, c_m)
        for f, m in ALL_DIAG_PAIRS:
            for side in (1, -1):
                e_a = [e for e in scan_f2_v6_pair(o_m, h_m, l_m, c_m, tick_ru, p_m["atr"], f, m, side, 0, p_m) if e["j"] >= mj]
                e_b = scan_f2_v6_pair(o_m, h_m, l_m, c_m, tick_ru, p_m["atr"], f, m, side, mj, p_m)
                sa = {_sig_key(e) for e in e_a}
                sb = {_sig_key(e) for e in e_b}
                min_j_diffs += len(sa ^ sb)

    leaked_2d = 0
    dropped_2d_total = 0
    for sym in sorted(ROOT_TO_NAME.keys()):
        raw_2d = da.bars(PROJECT_ROOT, f"KQ.i@{sym}", "2d", 0, f"tianqin:KQ.i@{sym}", copy_result=False).get("bars") or []
        strict_2d = r155.load_bars_strict(sym, "2d", CUTOFF_TS)
        dropped_2d_total += max(0, len([b for b in raw_2d if b.get("is_complete", True)]) - len(strict_2d))
        for b in strict_2d:
            if int(b["time"]) > CUTOFF_TS or r155.bar_close_ts_strict(b, "2d") > CUTOFF_TS:
                leaked_2d += 1

    proc = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", str(PROJECT_ROOT / "e08_backtest/core_v1/tests")],
        cwd=str(PROJECT_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    core_ok = proc.returncode == 0
    out_txt = (proc.stderr or "") + "\n" + (proc.stdout or "")
    ran_line = next((ln.strip() for ln in out_txt.splitlines() if ln.strip().startswith("Ran ") and " test" in ln), "")
    status_line = out_txt.strip().splitlines()[-1].strip() if out_txt.strip() else ""
    core_summary = f"{ran_line} ({status_line})" if ran_line else status_line

    p0_pass = (trunc_diffs == 0) and (mirror_diffs == 0) and (min_j_diffs == 0) and (leaked_2d == 0) and core_ok
    return {
        "p0_pass": bool(p0_pass),
        "trunc_30_points_checked": int(trunc_points_checked),
        "trunc_30_points_diffs": int(trunc_diffs),
        "trunc_30_points_signals_checked": int(trunc_total_sigs),
        "mirror_all9tf_diffs": int(mirror_diffs),
        "mirror_all9tf_signals_checked": int(mirror_checked),
        "mirror_per_tf": mirror_per_tf,
        "min_j_diffs": int(min_j_diffs),
        "dropped_2d_unclosed_or_post_cutoff": int(dropped_2d_total),
        "leaked_2d_count": int(leaked_2d),
        "core_v1_ok": bool(core_ok),
        "core_v1_summary": core_summary,
    }


def _extract_kinematic_metrics(
    o: np.ndarray, h: np.ndarray, l: np.ndarray, c: np.ndarray,
    pack: Dict[str, Any], f: int, m: int, side: int, sig: Dict[str, Any],
) -> Dict[str, Any]:
    j = int(sig["j"])
    ts1 = int(sig["t_s1"])
    tpk = int(sig["t_pk"])
    tvs = int(sig["t_val_start"])
    tc = int(sig["t_cross"])
    aj = max(float(pack["atr"][j]), 1e-9)
    mf, mm, ef, m3 = pack["sma"][f], pack["sma"][m], pack["ema"][f], pack["sma"][3]
    g = float(side) * (mf - mm)
    vf = np.zeros_like(c)
    vf[1:] = float(side) * (mf[1:] - mf[:-1])
    vef = np.zeros_like(c)
    vef[1:] = float(side) * (ef[1:] - ef[:-1])
    v3 = np.zeros_like(c)
    v3[1:] = float(side) * (m3[1:] - m3[:-1])

    pk_g = float(np.max(g[ts1 : tpk + 1]))
    g_min_pb = float(np.min(g[tvs + 1 : j])) if j > tvs + 1 else float(g[tvs])
    g_end = float(min(g_min_pb, g[j]))
    gap_shrink_pct = round(100.0 * (pk_g - g_end) / max(pk_g, 1e-9), 1)
    exts_strict = l[tvs + 1 : j] if side == 1 else h[tvs + 1 : j]
    pen_strict = float(np.max(float(side) * (mf[tvs + 1 : j] - exts_strict))) / aj if len(exts_strict) else 0.0
    vf_leg1 = vf[ts1 : tpk + 1]
    vef_leg1 = vef[ts1 : tpk + 1]
    v3_min_pb = float(np.min(v3[tvs + 1 : j])) / aj if j > tvs + 1 else 0.0
    s1_max_c = float(np.max(float(side) * c[ts1 : tpk + 1]))
    hi_c = int(np.sum((float(side) * c[tvs + 1 : j]) > s1_max_c)) if j > tvs + 1 else 0
    return {
        "s1_len": int(tpk - ts1 + 1),
        "len_pb": int(j - tvs),
        "reg_age": int(j - tc),
        "shallow_pos_vf": bool(sig["shallow_pos_vf"]),
        "pk_g_atr": round(pk_g / aj, 2),
        "gap_shrink_all_pct": gap_shrink_pct,
        "pen_strict_atr": round(pen_strict, 2),
        "hi_c": hi_c,
        "v3_min_pb_atr": round(v3_min_pb, 2),
        "f_s1_bell": round(float(sig["f_s1_bell"]), 3),
        "f_s2_valley": round(float(sig["f_s2_valley"]), 3),
        "pothole_s1": bool(has_pothole_s1(vf_leg1, f, m)),
        "min_vef1_atr": round(float(np.min(vef_leg1[1:])) / aj, 3) if len(vef_leg1) >= 3 else None,
        "stop_ticks": round(float(sig["stop_ticks"]), 1),
    }


def _explain_v6_rejection(
    o: np.ndarray, h: np.ndarray, l: np.ndarray, c: np.ndarray,
    tick: float, pack: Dict[str, Any], f: int, m: int, side: int, j_idx: int,
) -> str:
    evs5 = r163.scan_f2_v5_pair(o, h, l, c, tick, pack["atr"], f, m, side, 0, pack)
    ev5 = next((e for e in evs5 if int(e["j"]) == j_idx), None)
    if ev5 is None:
        return "F2_v5已拦截或由前导状态机让路"
    evs6 = scan_f2_v6_pair(o, h, l, c, tick, pack["atr"], f, m, side, 0, pack)
    if any(int(e["j"]) == j_idx for e in evs6):
        return "未拦截"

    ts1 = int(ev5["t_s1"])
    tpk = int(ev5["t_pk"])
    tvs = int(ev5["t_val_start"])
    s1_len = tpk - ts1 + 1
    aj = max(float(pack["atr"][j_idx]), 1e-9)
    tol_v = aj / float(f + m)
    flat_v = aj / float(m)
    mf, mm, ef, m3, m5, e5 = (
        pack["sma"][f], pack["sma"][m], pack["ema"][f], pack["sma"][3], pack["sma"][5], pack["ema"][5]
    )
    g = float(side) * (mf - mm)
    vf = np.zeros_like(c)
    vf[1:] = float(side) * (mf[1:] - mf[:-1])
    vef = np.zeros_like(c)
    vef[1:] = float(side) * (ef[1:] - ef[:-1])
    v3 = np.zeros_like(c)
    v3[1:] = float(side) * (m3[1:] - m3[:-1])
    vf_leg1 = vf[ts1 : tpk + 1]
    vef_leg1 = vef[ts1 : tpk + 1]
    vf_pb_pre = vf[tvs + 1 : j_idx]
    vf_min = float(np.min(vf_pb_pre)) if len(vf_pb_pre) else 0.0

    reasons: List[str] = []
    if s1_len > m:
        reasons.append(f"ChainS1:轨道漫步首波过长(s1_len={s1_len}>{m})")
    if has_pothole_s1(vf_leg1, f, m):
        reasons.append("ChainS1:快线第一阶段中段坑洼骤降后再翘(has_pothole_s1)")
    if len(vef_leg1) >= 3 and float(np.min(vef_leg1[1:])) <= tol_v and r161._bell_eff(vf_leg1) <= (float(f) / float(m)):
        reasons.append(f"ChainS1:非钟形+EMA快线内部卡顿/转负(min_vef={float(np.min(vef_leg1[1:]))/aj:.2f}ATR,F_S1={r161._bell_eff(vf_leg1):.2f})")

    exts_strict = l[tvs + 1 : j_idx] if side == 1 else h[tvs + 1 : j_idx]
    pen_strict = float(np.max(float(side) * (mf[tvs + 1 : j_idx] - exts_strict))) if len(exts_strict) else 0.0
    if pen_strict < -flat_v:
        reasons.append(f"ChainS2:K线全程悬空未回靠快线(pen={pen_strict/aj:.2f}ATR)")
    s1_max_c = float(np.max(float(side) * c[ts1 : tpk + 1]))
    s1_max_ext = float(np.max(float(side) * (h[ts1 : tpk + 1] if side == 1 else l[ts1 : tpk + 1])))
    n_higher_c = int(np.sum((float(side) * c[tvs + 1 : j_idx]) > s1_max_c)) if j_idx > tvs + 1 else 0
    n_higher_ext = int(
        np.sum((float(side) * (h[tvs + 1 : j_idx] if side == 1 else l[tvs + 1 : j_idx])) > s1_max_ext)
    ) if j_idx > tvs + 1 else 0
    if (vf_min > 0.0 and n_higher_c >= 2) or (n_higher_ext >= 3):
        reasons.append(f"ChainS2:高位横盘箱体(hi_c={n_higher_c},hi_ext={n_higher_ext})")
    if vf_min > 0.0 and len(exts_strict):
        pk_g = float(np.max(g[ts1 : tpk + 1]))
        g_min_strict = float(np.min(g[tvs + 1 : j_idx]))
        g_end_all = min(g_min_strict, float(g[j_idx]))
        v3_min_pb = float(np.min(v3[tvs + 1 : j_idx]))
        c_drop_s1 = s1_max_c - float(np.min(float(side) * c[tvs + 1 : j_idx]))
        real_gap_shrink = (pk_g - g_end_all) >= (float(f) / float(2 * m)) * pk_g
        real_vanguard_dip = (pen_strict >= 0.0) and (v3_min_pb < 0.0) and (c_drop_s1 >= (float(f) / float(m)) * aj)
        if not (real_gap_shrink or real_vanguard_dip):
            reasons.append(
                f"ChainS2:SMA退窗假浅S(缩口{100.0*(pk_g-g_end_all)/max(pk_g,1e-9):.1f}%<{100.0*f/(2*m):.0f}%且无MA3回踩)"
            )
    v5_now = float(side) * (float(m5[j_idx]) - float(m5[j_idx - 1]))
    ve5_now = float(side) * (float(e5[j_idx]) - float(e5[j_idx - 1]))
    if (f > 5) and (v5_now <= 0.0) and not ((j_idx - tvs) < 3 and ve5_now > 0.0):
        reasons.append("ChainS2:MA5前锋尚未同向仍处回调中")
    return "；".join(reasons) if reasons else "ChainS2重排序或前置过滤生效"


def _analyze_sample_anatomy(
    st: ui_store.Store, folder: Path, cost_table: Dict[str, Dict[str, float]],
    shadow_doc: Dict[str, Any], sig_list: List[Dict[str, Any]],
    sid: str, pair_str: str,
) -> Dict[str, Any]:
    smp = json.loads((folder / "系统记录" / "samples" / f"{sid}.json").read_text(encoding="utf-8"))
    _, snap = sr.load_verified_snapshot(PROJECT_ROOT, folder, smp)
    bars = [b for b in (snap.get("bars") or []) if b.get("is_complete", True)]
    times = [int(b["time"]) for b in bars]
    jt = int(smp["main_judgment_time"])
    idx = min(range(len(times)), key=lambda i: abs(times[i] - jt))
    side = 1 if smp["direction"] == "long" else -1
    f, m = (int(x) for x in pair_str.split("-"))
    tick = r160._tick_for(cost_table, str(smp.get("contract_id") or ""))
    o, h, l, c = r159._bars_to_arrays(bars)
    pack = r159.precompute_ma_pack(h, l, c)
    cid = str(smp.get("contract_id") or "")
    root = r160._norm_root(cid)
    tf = str(smp.get("timeframe") or "")

    evs_by_ver = {
        "v2": r160.scan_f2_v2_pair(o, h, l, c, tick, pack["atr"], f, m, side, 0, pack, True),
        "v3": r161.scan_f2_v3_pair(o, h, l, c, tick, pack["atr"], f, m, side, 0, pack, True),
        "v4": r162.scan_f2_v4_pair(o, h, l, c, tick, pack["atr"], f, m, side, 0, pack, True),
        "v5": r163.scan_f2_v5_pair(o, h, l, c, tick, pack["atr"], f, m, side, 0, pack, True),
        "v6": scan_f2_v6_pair(o, h, l, c, tick, pack["atr"], f, m, side, 0, pack, True),
    }
    offsets = {ver: [int(e["j"] - idx) for e in evs if abs(int(e["j"]) - idx) <= 2] for ver, evs in evs_by_ver.items()}
    v6_hit = next((e for e in evs_by_ver["v6"] if int(e["j"]) == idx), None)
    assert v6_hit is not None, f"Anatomy sample {sid} missed in F2_v6 {pair_str}"
    kin = _extract_kinematic_metrics(o, h, l, c, pack, f, m, side, v6_hit)

    ts1 = int(v6_hit["t_s1"])
    tpk = int(v6_hit["t_pk"])
    tvs = int(v6_hit["t_val_start"])
    s0 = max(0, idx - 180)
    v4_row = v4_engine.analyze_timeline_v4(bars[s0 : idx + 2])[idx - s0]

    # Build concise bar sequence across Stage1 peak -> Stage2 valley -> Stage3 trigger
    k_start = max(1, ts1 - 2)
    k_end = min(len(bars) - 1, idx + 2)
    bar_seq = []
    for k in range(k_start, k_end + 1):
        aj_k = max(float(pack["atr"][k]), 1e-9)
        mf_k, mm_k = pack["sma"][f][k], pack["sma"][m][k]
        m5_k = pack["sma"][5][k]
        vf_k = float(side) * (mf_k - pack["sma"][f][k - 1]) / aj_k
        vm_k = float(side) * (mm_k - pack["sma"][m][k - 1]) / aj_k
        v5_k = float(side) * (m5_k - pack["sma"][5][k - 1]) / aj_k
        g_k = float(side) * (mf_k - mm_k) / aj_k
        role_k = "pre"
        if k == idx:
            role_k = "S3_trigger"
        elif ts1 <= k <= tpk:
            role_k = "S1_arch"
        elif tvs < k < idx:
            role_k = "S2_pullback"
        elif k > idx:
            role_k = "post"
        bar_seq.append(
            {
                "rel_k": int(k - idx),
                "dt_wall": fmt_ui_dt(times[k]),
                "role": role_k,
                "c": round(float(c[k]), 2),
                "v5_atr": round(v5_k, 3),
                "vf_atr": round(vf_k, 3),
                "vm_atr": round(vm_k, 3),
                "g_atr": round(g_k, 3),
            }
        )

    ma_segs = [
        {"period": int(s["period"]), "semantic_role": str(s.get("semantic_role") or ""), "pts": len(s.get("display_points") or [])}
        for s in (smp.get("ma_segments") or [])
    ]

    return {
        "sample_id": f"STR-V2-0012/{sid}",
        "contract_id": cid,
        "root": root,
        "tf": tf,
        "direction": smp["direction"],
        "expected_pair": pair_str,
        "target_ts": times[idx],
        "target_dt_wall": fmt_ui_dt(times[idx]),
        "ma_segments_drawn": ma_segs,
        "offsets_pm2": offsets,
        "kinematics": kin,
        "v4_engine": {
            "side": v4_row["side"],
            "archetype": v4_row["archetype"],
            "active_triad": v4_row["active_triad"],
            "stage": v4_row["stage"],
            "cascade_state": v4_row["cascade_state"],
            "wave_decay_state": v4_row["wave_decay_state"],
            "stage3_triads": v4_row["stage3_triads"],
        },
        "shadow_ledger_hits": r162._match_all_ledger_hits(shadow_doc, sig_list, root, side, times[idx], tf, 86400),
        "dedup_cluster": r162._dedup_related_samples(st, root, times[idx], 86400 * 2),
        "bar_sequence": bar_seq,
    }


def _classify_sample_cluster(smp: Dict[str, Any], lg_row: Dict[str, Any], v4_row: Dict[str, Any]) -> str:
    grps = set((smp.get("research_meta") or {}).get("groups") or [])
    atts = {int(s["period"]) for s in (smp.get("ma_segments") or []) if s.get("period")}
    gear = ((lg_row.get("features") or {}).get("carrier_gear")) or ""
    if any(g in grps for g in ("MA5-10", "MA10", "MA10-20", "2-MAs")) or (bool(atts) and atts <= {3, 5, 10, 20}):
        return "ClusterA_Explicit_2MA_5_10_or_10_20"
    if any(g in grps for g in ("MA20-35", "MA35-50/60", "轨道", "彩虹顺势")) or gear == "G3_MA35_60":
        return "ClusterC_Slow_20_35_60_or_Orbit"
    if v4_row.get("archetype") == "Type2_ParallelOrbit":
        return "ClusterC_Slow_20_35_60_or_Orbit"
    return "ClusterB_3MA_or_Relay_Mixed"


def run_p1_reconciliation(cost_table: Dict[str, Dict[str, float]]) -> Dict[str, Any]:
    st = ui_store.Store(PROJECT_ROOT)
    folder = PROJECT_ROOT / "strategy-research-v2" / "STR-V2-0012_入场研究_S-Trend-Pullback-Resume"
    shadow_doc = json.loads(SHADOW_LEDGER_PATH.read_text(encoding="utf-8"))
    sig_raw = json.loads(SIGNALS_INDEX_PATH.read_text(encoding="utf-8"))
    sig_list = sig_raw if isinstance(sig_raw, list) else (sig_raw.get("signals") or list(sig_raw.values()))
    ledger_samples = json.loads(LEDGER_SAMPLES_PATH.read_text(encoding="utf-8")).get("samples") or {}

    # 1) Deep Anatomy: S-0388, S-0584, and S-0626
    deep_anatomies = {
        "S-0388": _analyze_sample_anatomy(st, folder, cost_table, shadow_doc, sig_list, "S-0388", "10-20"),
        "S-0584": _analyze_sample_anatomy(st, folder, cost_table, shadow_doc, sig_list, "S-0584", "10-20"),
        "S-0626": _analyze_sample_anatomy(st, folder, cost_table, shadow_doc, sig_list, "S-0626", "5-10"),
    }

    # 2) 16 Gold Samples + Extra S-0625
    gold_rows: List[Dict[str, Any]] = []
    v4_j0 = v5_j0 = v6_j0_no_pw = v6_j0_pw = v6_active_j0 = 0
    unique_events: Set[str] = set()
    gold_cache: Dict[str, Tuple[Any, ...]] = {}
    extra_s0625_row: Dict[str, Any] = {}

    for is_extra, spec in ([(False, s) for s in GOLD_16_SPECS] + [(True, s) for s in EXTRA_SAMPLE_SPECS]):
        sid = spec["sid"]
        exp_pl = spec["pair"]
        f, m = (int(x) for x in exp_pl.split("-"))
        smp = json.loads((folder / "系统记录" / "samples" / f"{sid}.json").read_text(encoding="utf-8"))
        _, snap = sr.load_verified_snapshot(PROJECT_ROOT, folder, smp)
        bars = [b for b in (snap.get("bars") or []) if b.get("is_complete", True)]
        times = [int(b["time"]) for b in bars]
        jt = int(spec["override_jt"] if spec["override_jt"] is not None else smp["main_judgment_time"])
        idx = min(range(len(times)), key=lambda i: abs(times[i] - jt))
        side = 1 if smp["direction"] == "long" else -1
        sym_cid = str(smp.get("contract_id") or "")
        tf = str(smp.get("timeframe") or "")
        tick = r160._tick_for(cost_table, sym_cid)
        o, h, l, c = r159._bars_to_arrays(bars)
        pack = r159.precompute_ma_pack(h, l, c)
        gold_cache[sid] = (o, h, l, c, tick, pack, f, m, side, idx)

        e4 = r162.scan_f2_v4_pair(o, h, l, c, tick, pack["atr"], f, m, side, 0, pack, allow_prewarm_backscan=True)
        e5 = r163.scan_f2_v5_pair(o, h, l, c, tick, pack["atr"], f, m, side, 0, pack, allow_prewarm_backscan=True)
        e6_nopw = scan_f2_v6_pair(o, h, l, c, tick, pack["atr"], f, m, side, 0, pack, allow_prewarm_backscan=False)
        e6_pw = scan_f2_v6_pair(o, h, l, c, tick, pack["atr"], f, m, side, 0, pack, allow_prewarm_backscan=True)

        n4 = [int(e["j"] - idx) for e in e4 if abs(int(e["j"]) - idx) <= 1]
        n5 = [int(e["j"] - idx) for e in e5 if abs(int(e["j"]) - idx) <= 1]
        n6_nopw = [int(e["j"] - idx) for e in e6_nopw if abs(int(e["j"]) - idx) <= 1]
        n6_pw = [int(e["j"] - idx) for e in e6_pw if abs(int(e["j"]) - idx) <= 1]
        best6 = min([e for e in e6_pw if abs(int(e["j"]) - idx) <= 1], key=lambda e: abs(int(e["j"]) - idx), default=None)

        row_obj = {
            "sample_id": f"STR-V2-0012/{sid}",
            "expected_pair": exp_pl,
            "active_scope": (f, m) in ACTIVE_PAIRS,
            "is_extra": is_extra,
            "root": r160._norm_root(sym_cid),
            "tf": tf,
            "direction": smp["direction"],
            "target_ts": int(times[idx]),
            "target_dt_wall": fmt_ui_dt(int(times[idx])),
            "event_id": spec["event_id"],
            "v4_pm1": n4,
            "v5_pm1": n5,
            "v6_nopw_pm1": n6_nopw,
            "v6_pw_pm1": n6_pw,
            "v6_j0_both": bool((0 in n6_nopw) and (0 in n6_pw)),
            "v6_details": (
                {
                    "wave_ord": int(best6["wave_ord"]),
                    "reg_age": int(best6["reg_age"]),
                    "shallow_pos_vf": bool(best6["shallow_pos_vf"]),
                    "len_pb": int(best6["len_pb"]),
                    "stop_ticks": round(float(best6["stop_ticks"]), 1),
                    "f_s1_bell": float(best6["f_s1_bell"]),
                    "f_s2_valley": float(best6["f_s2_valley"]),
                }
                if best6 is not None
                else {}
            ),
        }
        if not is_extra:
            unique_events.add(spec["event_id"])
            if 0 in n4:
                v4_j0 += 1
            if 0 in n5:
                v5_j0 += 1
            if 0 in n6_nopw:
                v6_j0_no_pw += 1
            if 0 in n6_pw:
                v6_j0_pw += 1
            if (f, m) in ACTIVE_PAIRS and (0 in n6_nopw) and (0 in n6_pw):
                v6_active_j0 += 1
            gold_rows.append(row_obj)
        else:
            extra_s0625_row = row_obj

    series_cache: Dict[Tuple[str, str], Tuple[List[Dict[str, Any]], List[int], np.ndarray, np.ndarray, np.ndarray, np.ndarray, Dict[str, Any], float]] = {}

    def _get_series(sym_raw: str, tf: str):
        sym = "KQ.i@" + sym_raw if not str(sym_raw).startswith("KQ.i@") else sym_raw
        if (sym, tf) not in series_cache:
            bars = r155.load_bars_strict(sym, tf, CUTOFF_TS)
            times = [int(b["time"]) for b in bars]
            o, h, l, c = r159._bars_to_arrays(bars)
            pack = r159.precompute_ma_pack(h, l, c)
            tick = r160._tick_for(cost_table, sym)
            series_cache[(sym, tf)] = (bars, times, o, h, l, c, pack, tick)
        return series_cache[(sym, tf)]

    # 3) 6 Benchmarks (prior 4 + DCE.p 10m 10:00 + SHFE.ni 5m 21:00 rescued in F2_v6)
    bench_targets = [
        ("KQ.i@DCE.jm", "15m", "5-10", 1, "2026-11-19 21:15", "d2b63868 焦煤 15m 多 (5-10)"),
        ("KQ.i@SHFE.sn", "240m", "5-10", -1, "2026-11-17 20:00", "d2b63868 沪锡 240m 空 (5-10)"),
        ("KQ.i@DCE.p", "15m", "10-20", -1, "2025-12-12 10:45", "R2#08 棕榈油 15m 空 (10-20 高一档)"),
        ("KQ.i@GFEX.lc", "240m", "5-10", 1, "2026-04-30 08:00", "碳酸锂 240m 多 (5-10 僵尸锁段修复)"),
        ("KQ.i@DCE.p", "10m", "10-20", 1, "2026-08-10 10:00", "R5#20 批注所指 棕榈油 10m 多 (拦09:00抢跑后释放10:00)"),
        ("KQ.i@SHFE.ni", "5m", "10-20", -1, "2026-07-28 21:00", "R5#04 批注所指 沪镍 5m 空 (13:30~14:55反弹后21:00)"),
    ]
    bench_rows: List[Dict[str, Any]] = []
    bench_j0 = 0
    for sym, tf, pl, side, dt_target, label in bench_targets:
        f, m = (int(x) for x in pl.split("-"))
        _, times, o, h, l, c, pack, tick = _get_series(sym, tf)
        idx = next(i for i, t in enumerate(times) if fmt_ui_dt(t) == dt_target)
        evs5 = r163.scan_f2_v5_pair(o, h, l, c, tick, pack["atr"], f, m, side, 0, pack)
        evs6 = scan_f2_v6_pair(o, h, l, c, tick, pack["atr"], f, m, side, 0, pack)
        hit5 = next((e for e in evs5 if int(e["j"]) == idx), None)
        hit6 = next((e for e in evs6 if int(e["j"]) == idx), None)
        if hit6 is not None:
            bench_j0 += 1
        bench_rows.append(
            {
                "symbol": sym,
                "tf": tf,
                "pair": pl,
                "direction": "long" if side == 1 else "short",
                "target_ts": int(times[idx]),
                "target_dt_wall": dt_target,
                "label": label,
                "v5_j0": hit5 is not None,
                "v6_j0": hit6 is not None,
                "details": (
                    {
                        "len_pb": int(hit6["len_pb"]),
                        "stop_ticks": round(float(hit6["stop_ticks"]), 1),
                        "f_s1_bell": float(hit6["f_s1_bell"]),
                        "f_s2_valley": float(hit6["f_s2_valley"]),
                    }
                    if hit6 is not None
                    else {}
                ),
            }
        )

    # 4) Round-5 20/20 Autopsy (read-only JSONL + #20 in-memory "这也不好看" -> not_good) + v4_engine cross-audit
    r5_manifest = json.loads(ROUND5_MANIFEST_PATH.read_text(encoding="utf-8"))
    r5_jmap_raw = r162._load_judg_map(ROUND5_JUDG_PATH)
    r5_jmap_settled = {k: dict(v) for k, v in r5_jmap_raw.items()}
    r5_c20_id = r5_manifest[19]["signal_id"]
    raw_c20_rat = (r5_jmap_raw.get(r5_c20_id) or {}).get("rating")
    r5_jmap_settled[r5_c20_id] = {
        "rating": "not_good",
        "note": str((r5_jmap_raw.get(r5_c20_id) or {}).get("note") or ""),
    }

    r5_scoreboard: Dict[str, Dict[str, Any]] = {}
    for grp in ("anchors", "5-10", "10-20", "bent", "shallow", "blind_all18"):
        r5_scoreboard[grp] = {
            "total": 0, "good": 0, "not_good": 0, "not_sure": 0,
            "v6_kept_good": 0, "v6_kept_bad": 0, "v6_kept_unsure": 0,
        }
    r5_card_rows: List[Dict[str, Any]] = []
    for mc in r5_manifest:
        cid = mc["signal_id"]
        jg = r5_jmap_settled[cid]
        rat = jg["rating"]
        note = jg["note"]
        pl = mc["pair"]
        f, m = (int(x) for x in pl.split("-"))
        side = 1 if mc["direction"] == "long" else -1
        bars, times, o, h, l, c, pack, tick = _get_series(mc["symbol"], mc["tf"])
        j = times.index(int(mc["signal_time"]))

        ev5 = next((e for e in r163.scan_f2_v5_pair(o, h, l, c, tick, pack["atr"], f, m, side, 0, pack) if int(e["j"]) == j), None)
        evs6 = scan_f2_v6_pair(o, h, l, c, tick, pack["atr"], f, m, side, 0, pack)
        kept6 = any(int(e["j"]) == j for e in evs6)
        kin5 = _extract_kinematic_metrics(o, h, l, c, pack, f, m, side, ev5) if ev5 else {}
        s0 = max(0, j - 180)
        v4_r = v4_engine.analyze_timeline_v4(bars[s0 : j + 2])[j - s0]

        shape_grp = "shallow" if mc["shallow_pos_vf"] else "bent"
        grps = ["anchors"] if mc["is_anchor"] else [pl, shape_grp, "blind_all18"]
        for gn in grps:
            r5_scoreboard[gn]["total"] += 1
            if rat in ("good", "not_good", "not_sure"):
                r5_scoreboard[gn][rat] += 1
            if kept6:
                if rat == "good":
                    r5_scoreboard[gn]["v6_kept_good"] += 1
                elif rat == "not_good":
                    r5_scoreboard[gn]["v6_kept_bad"] += 1
                elif rat == "not_sure":
                    r5_scoreboard[gn]["v6_kept_unsure"] += 1

        r5_card_rows.append(
            {
                "card_no": int(mc["card_no"]),
                "is_anchor": bool(mc["is_anchor"]),
                "signal_id": cid,
                "symbol": mc["symbol"],
                "tf": mc["tf"],
                "pair": pl,
                "direction": mc["direction"],
                "shape": "真浅S" if mc["shallow_pos_vf"] else "弯谷S",
                "dt_wall": fmt_ui_dt(int(mc["signal_time"])),
                "rating": rat,
                "note": note,
                "v6_kept_j0": bool(kept6),
                "rejection_reason": _explain_v6_rejection(o, h, l, c, tick, pack, f, m, side, j) if not kept6 else "保留放行",
                "kinematics": kin5,
                "v4_archetype": v4_r["archetype"],
                "v4_stage": v4_r["stage"],
                "v4_active": v4_r["active_triad"],
                "v4_s3": v4_r["stage3_triads"],
            }
        )

    r5_b18 = r5_scoreboard["blind_all18"]
    r5_b18["raw_good_pct"] = round(100.0 * r5_b18["good"] / max(1, r5_b18["total"]), 1)
    r5_kept_total = r5_b18["v6_kept_good"] + r5_b18["v6_kept_bad"] + r5_b18["v6_kept_unsure"]
    r5_b18["v6_purity_pct"] = round(100.0 * r5_b18["v6_kept_good"] / max(1, r5_kept_total), 1)
    r5_510 = r5_scoreboard["5-10"]
    r5_510["raw_good_pct"] = round(100.0 * r5_510["good"] / max(1, r5_510["total"]), 1)
    r5_1020 = r5_scoreboard["10-20"]
    r5_1020["raw_good_pct"] = round(100.0 * r5_1020["good"] / max(1, r5_1020["total"]), 1)

    # 5) All 85 active-2pair blind cards across R1~R5 + univariate ablation
    r1_m = json.loads(ROUND1_MANIFEST_PATH.read_text(encoding="utf-8"))
    r2_m = json.loads(ROUND2_MANIFEST_PATH.read_text(encoding="utf-8"))
    r3_m = json.loads(ROUND3_MANIFEST_PATH.read_text(encoding="utf-8"))
    r4_m = json.loads(ROUND4_MANIFEST_PATH.read_text(encoding="utf-8"))
    r1_j = r162._load_judg_map(ROUND1_JUDG_PATH)
    r2_j = r162._load_judg_map(ROUND2_JUDG_PATH)
    r3_j = r162._load_judg_map(ROUND3_JUDG_PATH)
    r4_j = r162._load_judg_map(ROUND4_JUDG_PATH)
    for mc in r4_m:
        if mc["card_no"] in (13, 18):
            r4_j[mc["signal_id"]] = {"rating": "not_good", "note": "chat override"}

    blind85: List[Dict[str, Any]] = []
    for rnd_name, mlist, jmp in (
        ("R1", r1_m, r1_j),
        ("R2", r2_m, r2_j),
        ("R3", r3_m, r3_j),
        ("R4", r4_m, r4_j),
        ("R5", r5_manifest, r5_jmap_settled),
    ):
        for mc in mlist:
            if mc.get("is_anchor") or mc.get("pair") not in ("5-10", "10-20"):
                continue
            rat = (jmp.get(mc["signal_id"]) or {}).get("rating")
            if rat not in ("good", "not_good", "not_sure"):
                continue
            pl = mc["pair"]
            f, m = (int(x) for x in pl.split("-"))
            side = 1 if mc["direction"] == "long" else -1
            _, times, o, h, l, c, pack, tick = _get_series(mc["symbol"], mc["tf"])
            blind85.append(
                {
                    "round": rnd_name,
                    "card_no": int(mc["card_no"]),
                    "pair": pl,
                    "f": f,
                    "m": m,
                    "side": side,
                    "j": times.index(int(mc["signal_time"])),
                    "rating": rat,
                    "series": (o, h, l, c, pack, tick),
                }
            )

    ablation_configs: List[Tuple[str, Set[str]]] = [
        ("F2_v5 (Run 163 Baseline)", {"fixZ", "fixE", "fixF"}),
        ("+ChainS1 (Stage-1 Arch & Pothole)", {"fixZ", "fixE", "fixF", "chainS1"}),
        ("+ChainS2 (Coupled MA3/5 & No-Phantom S2)", {"fixZ", "fixE", "fixF", "chainS2"}),
        ("F2_v6 (ChainS1 + ChainS2)", {"fixZ", "fixE", "fixF", "chainS1", "chainS2"}),
    ]
    ablation_rows: List[Dict[str, Any]] = []
    cumulative_v6_blind85: Dict[str, Dict[str, Any]] = {}
    ni_s = _get_series("KQ.i@SHFE.ni", "5m")
    dp_s = _get_series("KQ.i@DCE.p", "10m")
    ni_target_ts = next(b["target_ts"] for b in bench_rows if b["symbol"] == "KQ.i@SHFE.ni" and b["tf"] == "5m")
    dp_target_ts = next(b["target_ts"] for b in bench_rows if b["symbol"] == "KQ.i@DCE.p" and b["tf"] == "10m")

    for vname, flg in ablation_configs:
        g16_hits = 0
        for sp in GOLD_16_SPECS:
            o, h, l, c, tick, pack, f, m, side, idx = gold_cache[sp["sid"]]
            evs = _scan_f2_v6_core(o, h, l, c, tick, pack["atr"], f, m, side, 0, pack, True, enabled_flags=flg)
            if any(int(e["j"]) == idx for e in evs):
                g16_hits += 1

        by_rnd = {rn: {"good": 0, "not_good": 0, "not_sure": 0} for rn in ("R1", "R2", "R3", "R4", "R5")}
        for item in blind85:
            o, h, l, c, pack, tick = item["series"]
            evs = _scan_f2_v6_core(o, h, l, c, tick, pack["atr"], item["f"], item["m"], item["side"], 0, pack, enabled_flags=flg)
            if any(int(e["j"]) == item["j"] for e in evs):
                by_rnd[item["round"]][item["rating"]] += 1

        ni_evs = _scan_f2_v6_core(ni_s[2], ni_s[3], ni_s[4], ni_s[5], ni_s[7], ni_s[6]["atr"], 10, 20, -1, 0, ni_s[6], enabled_flags=flg)
        dp_evs = _scan_f2_v6_core(dp_s[2], dp_s[3], dp_s[4], dp_s[5], dp_s[7], dp_s[6]["atr"], 10, 20, 1, 0, dp_s[6], enabled_flags=flg)
        ni_ok = any(ni_s[1][int(e["j"])] == ni_target_ts for e in ni_evs)
        dp_ok = any(dp_s[1][int(e["j"])] == dp_target_ts for e in dp_evs)

        tot_g = sum(by_rnd[rn]["good"] for rn in ("R1", "R2", "R3", "R4", "R5"))
        tot_b = sum(by_rnd[rn]["not_good"] for rn in ("R1", "R2", "R3", "R4", "R5"))
        tot_u = sum(by_rnd[rn]["not_sure"] for rn in ("R1", "R2", "R3", "R4", "R5"))
        purity = round(100.0 * tot_g / max(1, tot_g + tot_b + tot_u), 1)
        row = {
            "variant": vname,
            "gold_16_j0": int(g16_hits),
            "rescued_dce_p_10m_1000": bool(dp_ok),
            "rescued_shfe_ni_5m_2100": bool(ni_ok),
            "all5_good": int(tot_g),
            "all5_bad": int(tot_b),
            "all5_unsure": int(tot_u),
            "all5_purity_pct": purity,
        }
        for rn in ("R1", "R2", "R3", "R4", "R5"):
            lk = rn.lower()
            row[f"{lk}_good"] = int(by_rnd[rn]["good"])
            row[f"{lk}_bad"] = int(by_rnd[rn]["not_good"])
            row[f"{lk}_unsure"] = int(by_rnd[rn]["not_sure"])
        ablation_rows.append(row)

        if vname.startswith("F2_v6"):
            for rn in ("R1", "R2", "R3", "R4", "R5"):
                cumulative_v6_blind85[rn] = dict(by_rnd[rn])
            cumulative_v6_blind85["ALL5"] = {"good": int(tot_g), "not_good": int(tot_b), "not_sure": int(tot_u), "purity_pct": purity}

    r1_c03 = next(c for c in r1_m if c["is_anchor"] and c["card_no"] == 3)
    _, t3, o3, h3, l3, c3, pk3, tk3 = _get_series(r1_c03["symbol"], r1_c03["tf"])
    j3 = t3.index(int(r1_c03["signal_time"]))
    f3, m3p = (int(x) for x in r1_c03["pair"].split("-"))
    r1_aging_anchor_kept = any(
        int(e["j"]) == j3 for e in scan_f2_v6_pair(o3, h3, l3, c3, tk3, pk3["atr"], f3, m3p, 1 if r1_c03["direction"] == "long" else -1, 0, pk3)
    )

    # 6) Full STR-V2-0012 sample library cluster recall & miss attribution (F2_v4, F2_v5, F2_v6, v4_engine)
    all_samples = st.samples("STR-V2-0012", include_deleted=False)
    snap_cache: Dict[str, Any] = {}
    valid_samples = 0
    lib_total_bars = 0
    lib_v4_pm1 = {PAIR_LABELS[p]: 0 for p in ALL_DIAG_PAIRS}
    lib_v5_pm1 = {PAIR_LABELS[p]: 0 for p in ALL_DIAG_PAIRS}
    lib_v6_pm1 = {PAIR_LABELS[p]: 0 for p in ALL_DIAG_PAIRS}
    lib_v6_j0 = {PAIR_LABELS[p]: 0 for p in ALL_DIAG_PAIRS}
    u4_act_cnt = u5_act_cnt = u6_act_j0 = u6_act_pm1 = u6_act_shl = v4eng_s3_pm1_cnt = 0

    cluster_stats: Dict[str, Dict[str, int]] = defaultdict(lambda: {
        "total": 0, "v5_act_pm1": 0, "v6_act_pm1": 0, "v6_any3_pm1": 0, "v4eng_s3_pm1": 0, "missed_by_v6_w2plus_after_w1": 0
    })
    miss_reasons = Counter()

    for smp in all_samples:
        direction = str(smp.get("direction") or "").lower()
        t0 = smp.get("main_judgment_time")
        sp = smp.get("snapshot_path")
        if direction not in ("long", "short") or t0 is None or not sp:
            continue
        sp_key = str(sp)
        if sp_key not in snap_cache:
            try:
                _, snap = sr.load_verified_snapshot(PROJECT_ROOT, folder, smp)
                bars_raw = [b for b in (snap.get("bars") or []) if b.get("is_complete", True)]
                times_raw = [int(b["time"]) for b in bars_raw]
                o_r, h_r, l_r, c_r = r159._bars_to_arrays(bars_raw)
                pack_r = r159.precompute_ma_pack(h_r, l_r, c_r) if len(bars_raw) >= 70 else None
                snap_cache[sp_key] = (bars_raw, times_raw, o_r, h_r, l_r, c_r, pack_r)
            except Exception:
                snap_cache[sp_key] = None
        snap_entry = snap_cache[sp_key]
        if snap_entry is None:
            continue
        bars, times, o, h, l, c, pack = snap_entry
        if len(bars) < 70 or pack is None:
            continue
        t0_i = int(t0)
        idx = times.index(t0_i) if t0_i in times else min(range(len(times)), key=lambda i: abs(times[i] - t0_i))
        if abs(times[idx] - t0_i) > 7200:
            continue

        valid_samples += 1
        lib_total_bars += len(bars)
        side = 1 if direction == "long" else -1
        tick = r160._tick_for(cost_table, str(smp.get("contract_id") or ""))

        s0 = max(0, idx - 180)
        tl = v4_engine.analyze_timeline_v4(bars[s0 : idx + 2])
        loc = idx - s0
        v4_cur = tl[loc]
        v4_s3_pm1 = any(
            0 <= loc + d < len(tl) and bool(tl[loc + d].get("has_stage3")) and int(tl[loc + d].get("side_int") or 0) == side
            for d in (-1, 0, 1)
        )
        if v4_s3_pm1:
            v4eng_s3_pm1_cnt += 1

        sid_full = f"STR-V2-0012/{smp['id']}"
        lg_row = ledger_samples.get(sid_full, {})
        cl_name = _classify_sample_cluster(smp, lg_row, v4_cur)
        cluster_stats[cl_name]["total"] += 1
        if v4_s3_pm1:
            cluster_stats[cl_name]["v4eng_s3_pm1"] += 1

        u4_a = u5_a = u6_j0 = u6_a = u6_any3 = u6_shl = False
        had_prior_w1_active = False
        for pair in ALL_DIAG_PAIRS:
            f, m = pair
            pl = PAIR_LABELS[pair]
            e4 = r162.scan_f2_v4_pair(o, h, l, c, tick, pack["atr"], f, m, side, 0, pack, True)
            e5 = r163.scan_f2_v5_pair(o, h, l, c, tick, pack["atr"], f, m, side, 0, pack, True)
            e6 = scan_f2_v6_pair(o, h, l, c, tick, pack["atr"], f, m, side, 0, pack, True)
            if any(abs(int(e["j"]) - idx) <= 1 for e in e4):
                lib_v4_pm1[pl] += 1
                if pair in ACTIVE_PAIRS:
                    u4_a = True
            if any(abs(int(e["j"]) - idx) <= 1 for e in e5):
                lib_v5_pm1[pl] += 1
                if pair in ACTIVE_PAIRS:
                    u5_a = True
            near6 = [e for e in e6 if abs(int(e["j"]) - idx) <= 1]
            if any(int(e["j"]) == idx for e in e6):
                lib_v6_j0[pl] += 1
                if pair in ACTIVE_PAIRS:
                    u6_j0 = True
            if near6:
                lib_v6_pm1[pl] += 1
                u6_any3 = True
                if pair in ACTIVE_PAIRS:
                    u6_a = True
                    if any(bool(e["shallow_pos_vf"]) for e in near6):
                        u6_shl = True
            if pair in ACTIVE_PAIRS and any((idx - 15) <= int(e["j"]) < (idx - 1) for e in e6):
                had_prior_w1_active = True

        if u4_a:
            u4_act_cnt += 1
        if u5_a:
            u5_act_cnt += 1
            cluster_stats[cl_name]["v5_act_pm1"] += 1
        if u6_j0:
            u6_act_j0 += 1
        if u6_a:
            u6_act_pm1 += 1
            cluster_stats[cl_name]["v6_act_pm1"] += 1
        if u6_any3:
            cluster_stats[cl_name]["v6_any3_pm1"] += 1
        if u6_shl:
            u6_act_shl += 1
        if not u6_a:
            if cl_name == "ClusterC_Slow_20_35_60_or_Orbit":
                miss_reasons["慢级别轨道/20-35/35-50/60样本(已主动剥离)"] += 1
            elif had_prior_w1_active:
                miss_reasons["同段W2+二次起爆续发(主动移交3MA层)"] += 1
                cluster_stats[cl_name]["missed_by_v6_w2plus_after_w1"] += 1
            elif v4_s3_pm1:
                miss_reasons["纯3MA耦合形态(v4三线S3命中而纯2MA未达)"] += 1
            else:
                miss_reasons["其它结构差异/K线或逆向均线未达标"] += 1

    cluster_rows = []
    for cname in ("ClusterA_Explicit_2MA_5_10_or_10_20", "ClusterB_3MA_or_Relay_Mixed", "ClusterC_Slow_20_35_60_or_Orbit"):
        cs = cluster_stats[cname]
        tot = max(1, cs["total"])
        cluster_rows.append(
            {
                "cluster": cname,
                "total": int(cs["total"]),
                "v5_act_pm1": int(cs["v5_act_pm1"]),
                "v5_act_pct": round(100.0 * cs["v5_act_pm1"] / tot, 1),
                "v6_act_pm1": int(cs["v6_act_pm1"]),
                "v6_act_pct": round(100.0 * cs["v6_act_pm1"] / tot, 1),
                "v6_any3_pm1": int(cs["v6_any3_pm1"]),
                "v6_any3_pct": round(100.0 * cs["v6_any3_pm1"] / tot, 1),
                "v4eng_s3_pm1": int(cs["v4eng_s3_pm1"]),
                "v4eng_s3_pct": round(100.0 * cs["v4eng_s3_pm1"] / tot, 1),
                "missed_w2plus_after_w1": int(cs["missed_by_v6_w2plus_after_w1"]),
            }
        )

    return {
        "deep_anatomies": deep_anatomies,
        "gold_total_samples": len(gold_rows),
        "gold_independent_events": len(unique_events),
        "gold_v4_expected_j0": int(v4_j0),
        "gold_v5_expected_j0": int(v5_j0),
        "gold_v6_expected_j0_no_prewarm": int(v6_j0_no_pw),
        "gold_v6_expected_j0_prewarm": int(v6_j0_pw),
        "gold_v6_active_15_j0": int(v6_active_j0),
        "gold_rows": gold_rows,
        "extra_s0625_row": extra_s0625_row,
        "benchmarks_total": len(bench_rows),
        "benchmarks_j0": int(bench_j0),
        "benchmark_rows": bench_rows,
        "round5_review_summary": {
            "total_cards": len(r5_manifest),
            "raw_ui_jsonl_unique_cards": len(r5_jmap_raw),
            "raw_ui_jsonl_c20_rating": raw_c20_rat,
            "c20_settled_from_note": "not_good (基于ZPJ原批注 '这也不好看')",
            "scoreboard": r5_scoreboard,
            "cards": r5_card_rows,
        },
        "blind85_total": len(blind85),
        "ablation_85_blind": ablation_rows,
        "cumulative_v6_blind85": cumulative_v6_blind85,
        "r1_aging_anchor_03_kept": bool(r1_aging_anchor_kept),
        "str_v2_0012_recall": {
            "valid_samples": int(valid_samples),
            "total_snapshot_bars_scanned": int(lib_total_bars),
            "v4_active_2pairs_pm1": int(u4_act_cnt),
            "v4_active_2pairs_pm1_pct": round(100.0 * u4_act_cnt / max(1, valid_samples), 2),
            "v5_active_2pairs_pm1": int(u5_act_cnt),
            "v5_active_2pairs_pm1_pct": round(100.0 * u5_act_cnt / max(1, valid_samples), 2),
            "v6_active_2pairs_j0": int(u6_act_j0),
            "v6_active_2pairs_j0_pct": round(100.0 * u6_act_j0 / max(1, valid_samples), 2),
            "v6_active_2pairs_pm1": int(u6_act_pm1),
            "v6_active_2pairs_pm1_pct": round(100.0 * u6_act_pm1 / max(1, valid_samples), 2),
            "v6_active_shallow_pm1": int(u6_act_shl),
            "v4_engine_s3_pm1": int(v4eng_s3_pm1_cnt),
            "v4_engine_s3_pm1_pct": round(100.0 * v4eng_s3_pm1_cnt / max(1, valid_samples), 2),
            "v5_by_pair_pm1": lib_v5_pm1,
            "v6_by_pair_j0": lib_v6_j0,
            "v6_by_pair_pm1": lib_v6_pm1,
            "v6_by_pair_pm1_pct": {k: round(100.0 * v / max(1, valid_samples), 2) for k, v in lib_v6_pm1.items()},
            "cluster_breakdown": cluster_rows,
            "miss_reasons": dict(miss_reasons.most_common()),
        },
    }


def scan_design_universe_v6(cost_table: Dict[str, Dict[str, float]]) -> Dict[str, Any]:
    total_design_bars = 0
    bars_by_tf: Dict[str, int] = {tf: 0 for tf in TFS}
    bars_by_sym: Dict[str, int] = {s: 0 for s in sorted(ROOT_TO_NAME.keys())}

    v1_counts = {PAIR_LABELS[p]: 0 for p in ALL_DIAG_PAIRS}
    v2_counts = {PAIR_LABELS[p]: 0 for p in ALL_DIAG_PAIRS}
    v3_counts = {PAIR_LABELS[p]: 0 for p in ALL_DIAG_PAIRS}
    v4_counts = {PAIR_LABELS[p]: 0 for p in ALL_DIAG_PAIRS}
    v5_counts = {PAIR_LABELS[p]: 0 for p in ALL_DIAG_PAIRS}
    v5_tf_counts = {tf: {PAIR_LABELS[p]: 0 for p in ALL_DIAG_PAIRS} for tf in TFS}
    all_v6_events: List[Dict[str, Any]] = []
    same_bar_active_pairs: Dict[Tuple[str, str, int, int], List[str]] = defaultdict(list)

    for sym in sorted(ROOT_TO_NAME.keys()):
        tick = r160._tick_for(cost_table, sym)
        name = ROOT_TO_NAME[sym]
        for tf in TFS:
            bars = r155.load_bars_strict(sym, tf, CUTOFF_TS)
            if len(bars) < 80:
                continue
            times_o = np.array([int(b["time"]) for b in bars], dtype=np.int64)
            times_c = np.array([r155.bar_close_ts_strict(b, tf) for b in bars], dtype=np.int64)
            min_j = r155._first_design_idx_strict(times_c)
            if min_j >= len(bars):
                continue

            design_cnt = len(bars) - min_j
            total_design_bars += design_cnt
            bars_by_tf[tf] += design_cnt
            bars_by_sym[sym] += design_cnt

            o, h, l, c = r159._bars_to_arrays(bars)
            pack = r159.precompute_ma_pack(h, l, c)
            river_arr = r159._compute_river_states(c)

            for pair in ALL_DIAG_PAIRS:
                f, m = pair
                pl = PAIR_LABELS[pair]
                for side in (1, -1):
                    v1_counts[pl] += len(r159.scan_f2_pair(o, h, l, c, tick, pack["atr"], f, m, side, min_j, pack))
                    v2_counts[pl] += len(r160.scan_f2_v2_pair(o, h, l, c, tick, pack["atr"], f, m, side, min_j, pack))
                    v3_counts[pl] += len(r161.scan_f2_v3_pair(o, h, l, c, tick, pack["atr"], f, m, side, min_j, pack))
                    v4_counts[pl] += len(r162.scan_f2_v4_pair(o, h, l, c, tick, pack["atr"], f, m, side, min_j, pack))
                    e5 = r163.scan_f2_v5_pair(o, h, l, c, tick, pack["atr"], f, m, side, min_j, pack)
                    v5_counts[pl] += len(e5)
                    v5_tf_counts[tf][pl] += len(e5)

                    for e in scan_f2_v6_pair(o, h, l, c, tick, pack["atr"], f, m, side, min_j, pack):
                        j = int(e["j"])
                        rv_raw = int(river_arr[j])
                        rv_label = "WithRiver" if rv_raw == side else ("CounterRiver" if rv_raw == -side else "InsideTangle")
                        readable = bool(e["atr_ticks"] >= 6.0 and e["stop_ticks"] >= 6.0)
                        if pair in ACTIVE_PAIRS:
                            same_bar_active_pairs[(sym, tf, j, side)].append(pl)
                        all_v6_events.append(
                            {
                                "sym": sym,
                                "name": name,
                                "tf": tf,
                                "j": j,
                                "side": side,
                                "direction": "long" if side == 1 else "short",
                                "open_ts": int(times_o[j]),
                                "close_ts": int(times_c[j]),
                                "pair": pl,
                                "active_scope": pair in ACTIVE_PAIRS,
                                "strategy_id": STRAT_TAGS_V6[pair],
                                "f": f,
                                "m": m,
                                "wave_ord": 1,
                                "reg_age": int(e["reg_age"]),
                                "len_pb": int(e["len_pb"]),
                                "flips": int(e["flips"]),
                                "shallow_pos_vf": bool(e["shallow_pos_vf"]),
                                "f_s1_bell": float(e["f_s1_bell"]),
                                "f_s2_valley": float(e["f_s2_valley"]),
                                "river_state": rv_label,
                                "readable": readable,
                                "entry_price": float(c[j]),
                                "sl_price": float(e["sl_price"]),
                                "risk_points": float(e["stop_dist"]),
                                "tick_size": tick,
                                "stop_ticks": float(e["stop_ticks"]),
                                "stop_atr": float(e["stop_atr"]),
                                "atr_ticks": float(e["atr_ticks"]),
                            }
                        )

    pair_summary: Dict[str, Dict[str, Any]] = {}
    tf_pair_matrix: Dict[str, Dict[str, Dict[str, Any]]] = {tf: {} for tf in TFS}
    for pair in ALL_DIAG_PAIRS:
        pl = PAIR_LABELS[pair]
        sub = [e for e in all_v6_events if e["pair"] == pl]
        cnt = len(sub)
        v5_c = v5_counts[pl]
        cnt_long = sum(1 for e in sub if e["side"] == 1)
        cnt_read = sum(1 for e in sub if e["readable"])
        cnt_shallow = sum(1 for e in sub if e["shallow_pos_vf"])
        cnt_wr = sum(1 for e in sub if e["river_state"] == "WithRiver")
        cnt_tg = sum(1 for e in sub if e["river_state"] == "InsideTangle")
        cnt_cr = sum(1 for e in sub if e["river_state"] == "CounterRiver")

        st_arr = np.array([e["stop_ticks"] for e in sub], dtype=np.float64) if sub else np.array([0.0])
        sa_arr = np.array([e["stop_atr"] for e in sub], dtype=np.float64) if sub else np.array([0.0])
        lp_arr = np.array([e["len_pb"] for e in sub], dtype=np.float64) if sub else np.array([0.0])
        fs1_arr = np.array([e["f_s1_bell"] for e in sub], dtype=np.float64) if sub else np.array([0.0])
        fs2_arr = np.array([e["f_s2_valley"] for e in sub], dtype=np.float64) if sub else np.array([0.0])

        pair_summary[pl] = {
            "active_scope": pair in ACTIVE_PAIRS,
            "v1_count": int(v1_counts[pl]),
            "v2_count": int(v2_counts[pl]),
            "v3_count": int(v3_counts[pl]),
            "v4_count": int(v4_counts[pl]),
            "v5_count": int(v5_c),
            "count": int(cnt),
            "reduction_vs_v5_pct": round(100.0 * (v5_c - cnt) / max(1, v5_c), 1),
            "long_count": int(cnt_long),
            "short_count": int(cnt - cnt_long),
            "per_side_rate_pct": round(100.0 * cnt / max(1, 2 * total_design_bars), 4),
            "readable_count": int(cnt_read),
            "readable_pct": round(100.0 * cnt_read / max(1, cnt), 1),
            "shallow_count": int(cnt_shallow),
            "shallow_pct": round(100.0 * cnt_shallow / max(1, cnt), 1),
            "with_river_pct": round(100.0 * cnt_wr / max(1, cnt), 1),
            "tangle_pct": round(100.0 * cnt_tg / max(1, cnt), 1),
            "counter_river_pct": round(100.0 * cnt_cr / max(1, cnt), 1),
            "med_stop_ticks": round(float(np.median(st_arr)), 1),
            "med_stop_atr": round(float(np.median(sa_arr)), 2),
            "med_len_pb": round(float(np.median(lp_arr)), 1),
            "med_f_s1_bell": round(float(np.median(fs1_arr)), 2),
            "med_f_s2_valley": round(float(np.median(fs2_arr)), 2),
        }
        for tf in TFS:
            stf = [e for e in sub if e["tf"] == tf]
            nb = max(1, bars_by_tf[tf])
            tf_pair_matrix[tf][pl] = {
                "v5_count": int(v5_tf_counts[tf][pl]),
                "count": len(stf),
                "rate_pct": round(100.0 * len(stf) / nb, 3),
                "readable": sum(1 for e in stf if e["readable"]),
                "shallow_pct": round(100.0 * sum(1 for e in stf if e["shallow_pos_vf"]) / max(1, len(stf)), 1),
            }

    combo_hist: Dict[str, int] = defaultdict(int)
    for pls in same_bar_active_pairs.values():
        key = " + ".join(sorted(set(pls), key=lambda x: int(x.split("-")[0])))
        combo_hist[key] += 1

    return {
        "total_design_bars": int(total_design_bars),
        "bars_by_tf": bars_by_tf,
        "bars_by_sym": bars_by_sym,
        "pair_summary": pair_summary,
        "tf_pair_matrix": tf_pair_matrix,
        "active_same_bar_unique_events": len(same_bar_active_pairs),
        "active_same_bar_combo_hist": dict(sorted(combo_hist.items(), key=lambda kv: (-kv[1], kv[0]))),
        "active_events": [e for e in all_v6_events if e["active_scope"]],
    }


def build_and_verify_round6_queue(events: List[Dict[str, Any]]) -> Dict[str, Any]:
    ev_index: Dict[Tuple[str, str, int, int, str], Dict[str, Any]] = {
        (e["sym"], e["tf"], int(e["open_ts"]), int(e["side"]), e["pair"]): e for e in events
    }

    # Resolve Round-6 anchors BEFORE building excluded_buckets (SHFE.ni 5m 21:00 is same-day neighbor of R5#04 5-10)
    anchor_targets = [
        ("DCE.p", "10m", 1786356000, 1, "10-20", "[修复锚点·10-20] 棕榈油 10m多 (2026-08-10 10:00 · 拦09:00抢跑后释放)"),
        ("SHFE.ni", "5m", 1785272400, -1, "10-20", "[修复锚点·10-20] 沪镍 5m空 (2026-07-28 21:00 · 谷底走平死区修复)"),
    ]
    anchor_cards: List[Tuple[Dict[str, Any], str]] = []
    for sym, tf, open_ts, side, pl, role_txt in anchor_targets:
        ev = ev_index.get((sym, tf, int(open_ts), int(side), pl))
        if ev is None:
            raise RuntimeError(f"Missing Round-6 anchor in native design scan: {(sym, tf, open_ts, side, pl)}")
        anchor_cards.append((ev, role_txt))

    prior_cards = (
        json.loads(ROUND1_MANIFEST_PATH.read_text(encoding="utf-8"))
        + json.loads(ROUND2_MANIFEST_PATH.read_text(encoding="utf-8"))
        + json.loads(ROUND3_MANIFEST_PATH.read_text(encoding="utf-8"))
        + json.loads(ROUND4_MANIFEST_PATH.read_text(encoding="utf-8"))
        + json.loads(ROUND5_MANIFEST_PATH.read_text(encoding="utf-8"))
    )
    prior_all = [(c["symbol"].replace("KQ.i@", ""), c["tf"], int(c["signal_time"])) for c in prior_cards]
    excluded_exact = set(prior_all) | {(e["sym"], e["tf"], int(e["open_ts"])) for e, _ in anchor_cards}
    excluded_buckets = {(s, tf, ts // 7200) for s, tf, ts in excluded_exact}
    prior_sig_ids = {c["signal_id"] for c in prior_cards}

    rng = random.Random(2026112106)
    # Population-proportional quotas (~22% 真浅S across active 18 blind cards)
    quotas: List[Tuple[str, bool, int]] = [
        ("5-10", False, 7),
        ("5-10", True, 2),
        ("10-20", False, 7),
        ("10-20", True, 2),
    ]

    sampled_cards: List[Tuple[Dict[str, Any], str]] = []
    used_sym_tf: Set[Tuple[str, str]] = set()
    used_tfs_by_pair: Dict[str, Set[str]] = defaultdict(set)
    strat_counts: Dict[str, Dict[str, Any]] = {}

    for pair in ACTIVE_PAIRS:
        pl = PAIR_LABELS[pair]
        pool_all = [
            e
            for e in events
            if e["pair"] == pl
            and e["readable"]
            and (e["sym"], e["tf"], int(e["open_ts"])) not in excluded_exact
            and (e["sym"], e["tf"], int(e["open_ts"]) // 7200) not in excluded_buckets
        ]
        chosen_pair: List[Dict[str, Any]] = []
        for q_pl, q_shl, q_n in quotas:
            if q_pl != pl:
                continue
            sub_p = [e for e in pool_all if e["shallow_pos_vf"] == q_shl]
            rng.shuffle(sub_p)
            picked: List[Dict[str, Any]] = []
            for pass_lvl in (1, 2, 3, 4):
                for cand in sub_p:
                    if len(picked) >= q_n:
                        break
                    wk = (cand["sym"], cand["tf"], int(cand["open_ts"]) // 7200)
                    if wk in excluded_buckets or cand in chosen_pair or cand in picked:
                        continue
                    want_side = 1 if (len(picked) + len(chosen_pair)) % 2 == 0 else -1
                    if pass_lvl <= 2 and cand["side"] != want_side:
                        continue
                    if pass_lvl == 1 and cand["tf"] in used_tfs_by_pair[pl]:
                        continue
                    if pass_lvl <= 2 and (cand["sym"], r161._tf_bucket(cand["tf"])) in used_sym_tf:
                        continue
                    if pass_lvl <= 3 and any(x["sym"] == cand["sym"] and x["tf"] == cand["tf"] for x in chosen_pair):
                        continue
                    picked.append(cand)
                    excluded_buckets.add(wk)
                    excluded_exact.add((cand["sym"], cand["tf"], int(cand["open_ts"])))
                    used_sym_tf.add((cand["sym"], r161._tf_bucket(cand["tf"])))
                    used_tfs_by_pair[pl].add(cand["tf"])
            if len(picked) != q_n:
                raise RuntimeError(f"Expected {q_n} cards for {(pl, q_shl)}, got {len(picked)}")
            chosen_pair.extend(picked)

        for e in chosen_pair:
            style_tag = "真浅S" if e["shallow_pos_vf"] else "弯谷S"
            sampled_cards.append((e, f"F2v6·{e['pair']}·{style_tag}·W1·{e['tf']}"))

        strat_counts[pl] = {
            "total": len(chosen_pair),
            "long": sum(1 for x in chosen_pair if x["side"] == 1),
            "short": sum(1 for x in chosen_pair if x["side"] == -1),
            "shallow": sum(1 for x in chosen_pair if x["shallow_pos_vf"]),
            "bent": sum(1 for x in chosen_pair if not x["shallow_pos_vf"]),
            "w1": len(chosen_pair),
            "tfs": sorted({x["tf"] for x in chosen_pair}, key=lambda x: TFS.index(x)),
            "symbols": sorted({x["sym"] for x in chosen_pair}),
        }

    all_selected = anchor_cards + sampled_cards
    signals: List[Dict[str, Any]] = []
    manifest_rows: List[Dict[str, Any]] = []
    prior_exact_r1to5 = set(prior_all)

    for idx, (ev, role) in enumerate(all_selected, 1):
        sym_slug = ev["sym"].replace("KQ.i@", "").replace(".", "_")
        sig_id = f"R164_{ev['strategy_id']}_{sym_slug}_{ev['tf']}_{int(ev['open_ts'])}_{ev['direction']}"
        assert sig_id not in prior_sig_ids, f"Duplicate signal_id vs R1~R5: {sig_id}"
        assert (ev["sym"], ev["tf"], int(ev["open_ts"])) not in prior_exact_r1to5, f"Overlap with R1~R5 on {sig_id}"
        q_sig = r159._to_queue_signal(ev, sig_id, role)
        q_sig["metrics"]["f_s1_bell"] = float(ev["f_s1_bell"])
        q_sig["metrics"]["f_s2_valley"] = float(ev["f_s2_valley"])
        signals.append(q_sig)
        manifest_rows.append(
            {
                "card_no": idx,
                "signal_id": sig_id,
                "is_anchor": idx <= len(anchor_cards),
                "symbol": ev["sym"],
                "name": ev["name"],
                "tf": ev["tf"],
                "direction": ev["direction"],
                "pair": ev["pair"],
                "signal_time": int(ev["open_ts"]),
                "dt_wall": fmt_ui_dt(int(ev["open_ts"])),
                "shallow_pos_vf": bool(ev["shallow_pos_vf"]),
                "wave_ord": 1,
                "f_s1_bell": float(ev["f_s1_bell"]),
                "f_s2_valley": float(ev["f_s2_valley"]),
                "river_state": ev["river_state"],
                "pair_role": role,
            }
        )

    payload = {
        "queue_id": QUEUE_ID,
        "title": QUEUE_TITLE,
        "generated_at": dt.datetime.now(r160.TZ_SH).isoformat(timespec="seconds"),
        "note": "Run 164 coupled-chain pure 2MA (5-10 / 10-20 W1-only) via F2_v6(f,m) (2 rescued anchors DCE.p 10m & SHFE.ni 5m + 18 natural-proportion blind cards, D-59 spoiler-free positions=[])",
        "signals": signals,
        "positions": [],
    }

    QUEUE_PATH.parent.mkdir(parents=True, exist_ok=True)
    QUEUE_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    (RUN_DIR / "workbench_queue_run164_f2v6_round6.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    (RUN_DIR / "queue_manifest_round6.json").write_text(json.dumps(manifest_rows, ensure_ascii=False, indent=2), encoding="utf-8")

    mr_store = mr.ModelReview(PROJECT_ROOT, PROJECT_ROOT / "strategy-research-v2")
    q_list = mr_store.list_research_queues()
    found_q = any(q.get("id") == QUEUE_ID and int(q.get("count", 0)) == len(signals) for q in (q_list.get("queues") or []))
    cards_listing = mr_store.research_queue_cards(QUEUE_ID)
    verified_count = 0
    for sig in signals:
        cid = sig["signal_id"]
        card = mr_store.research_queue_card(QUEUE_ID, cid)
        assert int(card["entry"]["time"]) == int(sig["signal_time"]), f"time mismatch on {cid}"
        assert card["model"]["R"] is None, f"unexpected P&L spoiler on {cid}"
        assert card["datasets"]["micro"]["bars"], f"empty bars on {cid}"
        verified_count += 1

    return {
        "queue_id": QUEUE_ID,
        "queue_title": QUEUE_TITLE,
        "queue_path": str(QUEUE_PATH.relative_to(PROJECT_ROOT)),
        "total_cards": len(signals),
        "anchor_cards": len(anchor_cards),
        "blind_cards": len(sampled_cards),
        "positions_count": 0,
        "prior_rounds_total_cards": len(prior_cards),
        "overlap_with_round1_to_round5": 0,
        "listed_in_store": bool(found_q),
        "listing_count": len(cards_listing.get("cards") or []),
        "verified_cards_loaded": int(verified_count),
        "stratified_breakdown": strat_counts,
        "manifest": manifest_rows,
    }


def main() -> None:
    t0 = time.time()
    cost_table = r123.load_full_cost_table()

    print("[P0] Running 30-pt (5x6) truncation, all-9-TF mirror, min_j parity, 2d closure & core_v1...", flush=True)
    p0_res = run_p0_selfchecks(cost_table)
    print(f"[P0] {json.dumps(p0_res, ensure_ascii=False)}", flush=True)
    if not p0_res["p0_pass"]:
        raise RuntimeError(f"P0 FAILED: {p0_res}")

    print("[P1] Running S-0388/S-0584/S-0626 anatomy, 16 Gold + 6 Benchmarks, R5 20/20 + R1~R5 85 ablation, and STR-V2-0012 cluster recall...", flush=True)
    p1_res = run_p1_reconciliation(cost_table)
    print(
        f"[P1] gold16_j0(no_pw/pw)={p1_res['gold_v6_expected_j0_no_prewarm']}/{p1_res['gold_v6_expected_j0_prewarm']}/16 | "
        f"bench={p1_res['benchmarks_j0']}/{p1_res['benchmarks_total']} | "
        f"all5_blind85_v6={p1_res['cumulative_v6_blind85']['ALL5']}",
        flush=True,
    )

    print("[P2] Scanning Design_2025_2026 across 15 symbols x 9 native TFs (F2_v1..v6, zero P&L)...", flush=True)
    p2_raw = scan_design_universe_v6(cost_table)
    events = p2_raw.pop("active_events")
    counts_str = ", ".join(
        f"{k}: v5={v['v5_count']}->v6={v['count']} ({-v['reduction_vs_v5_pct']:+.1f}%)"
        for k, v in p2_raw["pair_summary"].items()
    )
    print(f"[P2] design_bars={p2_raw['total_design_bars']} | {counts_str}", flush=True)

    print("[P3] Exporting & verifying 20 spoiler-free Round-6 cards into research_queues/...", flush=True)
    p3_res = build_and_verify_round6_queue(events)
    print(f"[P3] verified {p3_res['verified_cards_loaded']}/{p3_res['total_cards']} cards in {p3_res['queue_path']}", flush=True)

    elapsed = round(time.time() - t0, 2)
    sha12 = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()[:12]

    results = {
        "run_id": 164,
        "run_type": "explore",
        "d59_zero_pnl": True,
        "val_look_count_increment": 0,
        "mt4_look_count_increment": 0,
        "data_cutoff": DATA_CUTOFF,
        "design_start": DESIGN_START,
        "script_sha12": sha12,
        "elapsed_sec": elapsed,
        "p0": p0_res,
        "p1": p1_res,
        "p2": p2_raw,
        "p3": p3_res,
    }
    (RUN_DIR / "results.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"DONE Run 164 in {elapsed}s (sha12={sha12})", flush=True)


if __name__ == "__main__":
    main()
