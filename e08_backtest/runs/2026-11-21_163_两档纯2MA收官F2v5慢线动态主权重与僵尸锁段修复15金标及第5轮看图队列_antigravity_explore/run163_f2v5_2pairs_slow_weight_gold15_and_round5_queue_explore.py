#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Run 163 (explore · strictly D-59 zero-P&L visual pattern research · Option A closure):
Finalizes pure 2MA on active pairs (5-10 / 10-20, W1-only) via zero-magic-number F2_v5(f, m):
  - FixZ: resets expired un-triggered W1 regimes on g_now <= 0 (fixes GFEX.lc 240m 5-10 zombie lock);
  - FixE: elevates slow carrier MA dynamic trajectory as primary weight on shallow-S (dvm_j > 0 + EMA_m <= 3-bar decay guard);
  - FixF: requires minimum fast-MA inflection impulse dvf >= ATR/(f+m) on all bent-S and >= 3-bar shallow-S;
  - Critical ordering: fired = True BEFORE FixE/FixF and min_j check so W2 cannot impersonate W1.
Reconciles 15 Gold samples (14 prior + STR-V2-0012/S-0626), GFEX.lc 240m 5-10 fix, Round-4 20/20 review,
67-card four-round (R1~R4) ablation, STR-V2-0012 recall, Design_2025_2026 full scan (zero P&L), and
exports 20 spoiler-free Round-5 closure cards into `research_queues/`.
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
from collections import defaultdict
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

for p in (PROJECT_ROOT, RESEARCH_UI_DIR, RUN159_DIR, RUN160_DIR, RUN161_DIR, RUN162_DIR):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import run159_pure_2ma_fluency_recognizer_explore as r159  # noqa: E402
import run160_f2v2_3pairs_gold12_and_round2_queue_explore as r160  # noqa: E402
import run161_f2v3_2pairs_dual_fluency_and_round3_queue_explore as r161  # noqa: E402
import run162_f2v4_2pairs_w1_gold14_and_round4_queue_explore as r162  # noqa: E402
import data_adapter as da  # noqa: E402
import model_review as mr  # noqa: E402
import snapshot_resolver as sr  # noqa: E402
import store as ui_store  # noqa: E402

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
STRAT_TAGS_V5: Dict[Tuple[int, int], str] = {p: f"F2v5_{p[0]}_{p[1]}" for p in ALL_DIAG_PAIRS}

QUEUE_ID = "run163_f2v5_2pairs_w1_round5"
QUEUE_TITLE = "Run163 两档纯2MA收官W1_F2v5第5轮看图"
QUEUES_DIR = PROJECT_ROOT / "strategy-research-v2" / "MR-模型复盘" / "research_queues"
QUEUE_PATH = QUEUES_DIR / f"{QUEUE_ID}.json"

SHADOW_LEDGER_PATH = PROJECT_ROOT / "live_monitor" / "state" / "shadow_strategy_ledgers.json"
SIGNALS_INDEX_PATH = PROJECT_ROOT / "live_monitor" / "state" / "signals_index.json"

ROUND1_MANIFEST_PATH = RUN159_DIR / "queue_manifest.json"
ROUND1_JUDG_PATH = QUEUES_DIR / "run159_f2_pure_2ma_round1.judgments.jsonl"
ROUND2_MANIFEST_PATH = RUN160_DIR / "queue_manifest_round2.json"
ROUND2_JUDG_PATH = QUEUES_DIR / "run160_f2v2_3pairs_round2.judgments.jsonl"
ROUND3_MANIFEST_PATH = RUN161_DIR / "queue_manifest_round3.json"
ROUND3_JUDG_PATH = QUEUES_DIR / "run161_f2v3_2pairs_round3.judgments.jsonl"
ROUND4_MANIFEST_PATH = RUN162_DIR / "queue_manifest_round4.json"
ROUND4_JUDG_PATH = QUEUES_DIR / "run162_f2v4_2pairs_w1_round4.judgments.jsonl"

GOLD_15_SPECS: List[Dict[str, Any]] = list(r162.GOLD_14_SPECS) + [
    {
        "sid": "S-0626",
        "pair": "10-20",
        "override_jt": None,
        "event_id": "EV-12",
        "note": "沪锡 30m 10-20多 (慢线MA20动态平滑加速标杆)",
    },
]
EXTRA_SAMPLE_SPECS: List[Dict[str, Any]] = list(r162.EXTRA_SAMPLE_SPECS)


def fmt_ui_dt(ts: int) -> str:
    return r161.fmt_ui_dt(ts)


def _scan_f2_v5_core(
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
    enabled_v5: Optional[Set[str]] = None,
) -> List[Dict[str, Any]]:
    """
    Universal zero-magic-number pure 2MA Wave-1 closure recognizer F2_v5(f, m).
    Strictly W1-only, zero pair-specific branches, and zero empirical floating constants
    (only periods f, m, 3, integers 0/1/2, ATR).
    Upgrades over F2_v4:
      - FixZ: resets expired un-triggered regimes on g_now <= 0 (fixes zombie-lock bug);
      - FixE: slow-MA dynamic trajectory primary weight on shallow-S (dvm_j > 0 & EMA_m <= 3-bar decay);
      - FixF: fast-MA inflection impulse efficiency (dvf >= ATR/(f+m) on bent-S and pb >= 3 shallow-S).
    """
    v5_flags = {"fixZ", "fixE", "fixF"} if enabled_v5 is None else enabled_v5
    n = len(c)
    if n <= max(m + 2, f + 3):
        return []

    if precomputed is not None:
        mf = precomputed["sma"][f]
        mm = precomputed["sma"][m]
        m3 = precomputed["sma"][3]
        ef = precomputed["ema"].get(f)
        if ef is None:
            ef = r159.compute_ema(c, f)
        em = precomputed["ema"][m]
    else:
        mf = r159.compute_sma(c, f)
        mm = r159.compute_sma(c, m)
        m3 = r159.compute_sma(c, 3)
        ef = r159.compute_ema(c, f)
        em = r159.compute_ema(c, m)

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
        ):
            in_reg = False
            continue

        g_now = float(side) * (float(mf[j]) - float(mm[j]))
        g_prv = float(side) * (float(mf[j - 1]) - float(mm[j - 1]))
        vf_now = float(side) * (float(mf[j]) - float(mf[j - 1]))
        vf_prv = float(side) * (float(mf[j - 1]) - float(mf[j - 2]))
        vm_now = float(side) * (float(mm[j]) - float(mm[j - 1]))
        ext_j = float(l[j]) if side == 1 else float(h[j])

        # FixZ: expired un-triggered W1 regimes must release on g_now <= 0
        unexpired_undercut = True
        if ("fixZ" in v5_flags) and in_reg and (not fired):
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
        if pk_g <= (float(f) / float(m)) * aj:
            continue

        if g_now <= 0.0:
            if (g_prv > 0.0) or (vf_now < aj / float(m)):
                continue

        vf_leg1 = float(side) * (mf[t_s1 : t_pk + 1] - mf[t_s1 - 1 : t_pk])
        vef_leg1 = float(side) * (ef[t_s1 : t_pk + 1] - ef[t_s1 - 1 : t_pk])
        vm_leg1 = float(side) * (mm[t_s1 : t_pk + 1] - mm[t_s1 - 1 : t_pk])
        jerk_r = float(f) / float(f + m)
        s1_len = t_pk - t_s1 + 1
        if len(vf_leg1) == 0 or float(np.min(vf_leg1)) <= 0.0:
            continue
        mm_gain = float(side) * (float(mm[t_pk]) - float(mm[t_s1 - 1]))
        ef_gain = float(side) * (float(ef[t_pk]) - float(ef[t_s1 - 1]))
        if (mm_gain <= 0.0) or (ef_gain <= mm_gain):
            continue
        if any((vm_leg1[u] < vm_leg1[u - 1] < vm_leg1[u - 2] < 0.0) for u in range(2, len(vm_leg1))):
            continue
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

        speed_floor = (vm_now >= aj / float(m)) and (vem_now >= aj / float(m) or vm_now >= (2.0 / float(m)) * aj)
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
        for seg_s in (w0, t_val_start + 1):
            v_seg = float(side) * (mf[seg_s : j + 1] - mf[seg_s - 1 : j])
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
            aj / float(m),
            min((float(f) / float(f + m)) * vf_s1_max, (float(f) / float(m)) * float(np.min(v_m_win))),
        )
        tol_v = aj / float(f + m)

        if vf_min > vf_ceil or (vf_s1_max - vf_min) < tol_v:
            continue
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
        vef_now = float(side) * (float(ef[j]) - float(ef[j - 1]))
        vef_prv = float(side) * (float(ef[j - 1]) - float(ef[j - 2]))
        k_ok = (
            (float(side) * (float(c[j]) - float(o[j])) > 0.0)
            and (float(side) * (float(c[j]) - float(mf[j])) > 0.0)
            and (float(side) * (float(c[j]) - float(mm[j])) > 0.0)
        )
        dvf = vf_now - vf_prv
        if vf_min > 0.0:
            f_turn_raw = (vf_now >= tol_v) and (vf_now > vf_prv) and (vef_now > 0.0) and (v3_now > 0.0)
        else:
            std_bent_raw = (vf_now > 0.0) and (vf_now > vf_prv) and (vef_now > 0.0) and (v3_now > 0.0)
            quasi_flat_bent = (
                (g_now > 0.0)
                and (vf_prv < 0.0)
                and (vf_now >= -tol_v)
                and (dvf >= tol_v)
                and (vef_now > vef_prv)
                and (vef_now >= aj / float(f))
                and (v3_now >= aj / float(f))
            )
            f_turn_raw = std_bent_raw or quasi_flat_bent
        if not (k_ok and f_turn_raw):
            continue

        # CRITICAL: mark fired = True BEFORE FixE, FixF, and min_j check
        fired = True

        # FixE: slow-MA dynamic trajectory primary weight on shallow-S (vf_min > 0)
        if ("fixE" in v5_flags) and (vf_min > 0.0):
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

        # FixF: fast-MA inflection impulse efficiency on all bent-S and multi-bar (pb >= 3) shallow-S
        if "fixF" in v5_flags:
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
                "f_s1_bell": round(r161._bell_eff(vf_leg1), 4),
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


def scan_f2_v5_pair(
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
    return _scan_f2_v5_core(
        o, h, l, c, tick, atr, f, m, side, min_j, precomputed, allow_prewarm_backscan, enabled_v5=None
    )


def _sig_key(e: Dict[str, Any]) -> Tuple[Any, ...]:
    return (e["j"], e["side"], e["wave_ord"], e["len_pb"], e["flips"], e["shallow_pos_vf"], round(e["stop_ticks"], 6))


def run_p0_selfchecks(cost_table: Dict[str, Dict[str, float]]) -> Dict[str, Any]:
    series_5 = [
        ("KQ.i@DCE.jm", "5m"),
        ("KQ.i@GFEX.lc", "15m"),
        ("KQ.i@DCE.p", "30m"),
        ("KQ.i@SHFE.ru", "60m"),
        ("KQ.i@CZCE.SA", "120m"),
    ]
    rng = random.Random(163001)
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
                fe = scan_f2_v5_pair(o_f, h_f, l_f, c_f, tick_s, pack_f["atr"], f, m, side, 0, pack_f)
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
                    se = scan_f2_v5_pair(o_s, h_s, l_s, c_s, tick_s, pack_s["atr"], f, m, side, 0, pack_s)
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
                e_orig = scan_f2_v5_pair(o1, h1, l1, c1, tick_p, p1["atr"], f, m, side, 0, p1)
                e_mir = scan_f2_v5_pair(o2, h2, l2, c2, tick_p, p2["atr"], f, m, -side, 0, p2)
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
                e_a = [e for e in scan_f2_v5_pair(o_m, h_m, l_m, c_m, tick_ru, p_m["atr"], f, m, side, 0, p_m) if e["j"] >= mj]
                e_b = scan_f2_v5_pair(o_m, h_m, l_m, c_m, tick_ru, p_m["atr"], f, m, side, mj, p_m)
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


def _explain_v5_rejection(
    o: np.ndarray, h: np.ndarray, l: np.ndarray, c: np.ndarray,
    tick: float, pack: Dict[str, Any], f: int, m: int, side: int, j_idx: int,
) -> str:
    evs4 = r162.scan_f2_v4_pair(o, h, l, c, tick, pack["atr"], f, m, side, 0, pack)
    ev4 = next((e for e in evs4 if int(e["j"]) == j_idx), None)
    if ev4 is None:
        return "F2_v4未放行"
    mm, mf, em = pack["sma"][m], pack["sma"][f], pack["ema"][m]
    aj = float(pack["atr"][j_idx])
    aj_safe = aj if (np.isfinite(aj) and aj > 0.0) else float(tick)
    vm_now = float(side) * (float(mm[j_idx]) - float(mm[j_idx - 1]))
    vm_prv = float(side) * (float(mm[j_idx - 1]) - float(mm[j_idx - 2]))
    vf_now = float(side) * (float(mf[j_idx]) - float(mf[j_idx - 1]))
    vf_prv = float(side) * (float(mf[j_idx - 1]) - float(mf[j_idx - 2]))
    dvm_atr = round((vm_now - vm_prv) / aj_safe, 4)
    dvf_atr = round((vf_now - vf_prv) / aj_safe, 4)
    tol_atr = round(1.0 / float(f + m), 4)
    ts1 = int(ev4["t_s1"])
    vem_seq = float(side) * (em[ts1 : j_idx] - em[ts1 - 1 : j_idx - 1])
    max_cdrp = 0
    cur = 0
    for u in range(1, len(vem_seq)):
        if vem_seq[u] < vem_seq[u - 1]:
            cur += 1
            max_cdrp = max(max_cdrp, cur)
        else:
            cur = 0
    reasons: List[str] = []
    if ev4["shallow_pos_vf"] and (vm_now <= vm_prv):
        reasons.append(f"FixE:慢线减速(dvm={dvm_atr:+.4f}ATR<=0)")
    if ev4["shallow_pos_vf"] and max_cdrp > 3:
        reasons.append(f"FixE:EMA_m连续降速{max_cdrp}根(>3,靠SMA尾值凑斜率)")
    if ((not ev4["shallow_pos_vf"]) or int(ev4["len_pb"]) >= 3) and (vf_now - vf_prv) < (aj_safe / float(f + m)):
        reasons.append(f"FixF:快线拐头冲量不足(dvf={dvf_atr:+.4f}<{tol_atr}ATR)")
    return "；".join(reasons) if reasons else "未拦截"


def run_p1_reconciliation(cost_table: Dict[str, Dict[str, float]]) -> Dict[str, Any]:
    st = ui_store.Store(PROJECT_ROOT)
    folder = PROJECT_ROOT / "strategy-research-v2" / "STR-V2-0012_入场研究_S-Trend-Pullback-Resume"
    shadow_doc = json.loads(SHADOW_LEDGER_PATH.read_text(encoding="utf-8"))
    sig_raw = json.loads(SIGNALS_INDEX_PATH.read_text(encoding="utf-8"))
    sig_list = sig_raw if isinstance(sig_raw, list) else (sig_raw.get("signals") or list(sig_raw.values()))

    # 1) 15 Gold Samples (14 prior + S-0626) + Extra S-0625
    gold_rows: List[Dict[str, Any]] = []
    v3_j0 = v4_j0 = v5_j0_no_pw = v5_j0_pw = 0
    v5_active_j0 = 0
    unique_events: Set[str] = set()
    gold_cache: Dict[str, Tuple[Any, ...]] = {}
    s0626_cache: Optional[Tuple[Any, ...]] = None

    for is_extra, spec in ([(False, s) for s in GOLD_15_SPECS] + [(True, s) for s in EXTRA_SAMPLE_SPECS]):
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
        if sid == "S-0626":
            s0626_cache = (o, h, l, c, tick, pack, side, idx, tf, int(times[idx]))

        e3 = r161.scan_f2_v3_pair(o, h, l, c, tick, pack["atr"], f, m, side, 0, pack, allow_prewarm_backscan=True)
        e4 = r162.scan_f2_v4_pair(o, h, l, c, tick, pack["atr"], f, m, side, 0, pack, allow_prewarm_backscan=True)
        e5_nopw = scan_f2_v5_pair(o, h, l, c, tick, pack["atr"], f, m, side, 0, pack, allow_prewarm_backscan=False)
        e5_pw = scan_f2_v5_pair(o, h, l, c, tick, pack["atr"], f, m, side, 0, pack, allow_prewarm_backscan=True)

        n3 = [int(e["j"] - idx) for e in e3 if abs(int(e["j"]) - idx) <= 1]
        n4 = [int(e["j"] - idx) for e in e4 if abs(int(e["j"]) - idx) <= 1]
        n5_nopw = [int(e["j"] - idx) for e in e5_nopw if abs(int(e["j"]) - idx) <= 1]
        n5_pw = [int(e["j"] - idx) for e in e5_pw if abs(int(e["j"]) - idx) <= 1]

        best5 = min([e for e in e5_pw if abs(int(e["j"]) - idx) <= 1], key=lambda e: abs(int(e["j"]) - idx), default=None)
        root = r160._norm_root(sym_cid)
        row_obj = {
            "sample_id": f"STR-V2-0012/{sid}",
            "expected_pair": exp_pl,
            "active_scope": (f, m) in ACTIVE_PAIRS,
            "is_extra": is_extra,
            "root": root,
            "tf": tf,
            "direction": smp["direction"],
            "target_ts": int(times[idx]),
            "target_dt_wall": fmt_ui_dt(int(times[idx])),
            "event_id": spec["event_id"],
            "v3_pm1": n3,
            "v4_pm1": n4,
            "v5_nopw_pm1": n5_nopw,
            "v5_pw_pm1": n5_pw,
            "v5_j0_both": bool((0 in n5_nopw) and (0 in n5_pw)),
            "v5_details": (
                {
                    "wave_ord": int(best5["wave_ord"]),
                    "reg_age": int(best5["reg_age"]),
                    "shallow_pos_vf": bool(best5["shallow_pos_vf"]),
                    "len_pb": int(best5["len_pb"]),
                    "stop_ticks": round(float(best5["stop_ticks"]), 1),
                    "f_s1_bell": float(best5["f_s1_bell"]),
                    "f_s2_valley": float(best5["f_s2_valley"]),
                }
                if best5 is not None
                else {}
            ),
        }
        if not is_extra:
            unique_events.add(spec["event_id"])
            if 0 in n3:
                v3_j0 += 1
            if 0 in n4:
                v4_j0 += 1
            if 0 in n5_nopw:
                v5_j0_no_pw += 1
            if 0 in n5_pw:
                v5_j0_pw += 1
            if (f, m) in ACTIVE_PAIRS and (0 in n5_nopw) and (0 in n5_pw):
                v5_active_j0 += 1
            gold_rows.append(row_obj)
        else:
            extra_s0625_row = row_obj

    # 1b) Dedicated audit: STR-V2-0012/S-0626 + GFEX.lc 240m 5-10 zombie-reset fix
    assert s0626_cache is not None
    o6, h6, l6, c6, tk6, pk6, sd6, idx6, tf6, ts6 = s0626_cache
    s0626_audit = {
        "sample_id": "STR-V2-0012/S-0626",
        "symbol": "KQ.i@SHFE.sn",
        "tf": tf6,
        "direction": "long",
        "dt_wall": fmt_ui_dt(ts6),
        "target_ts": ts6,
        "f2_10_20_offsets_pm3": {
            "v1": [int(e["j"] - idx6) for e in r159.scan_f2_pair(o6, h6, l6, c6, tk6, pk6["atr"], 10, 20, sd6, 0, pk6) if abs(int(e["j"]) - idx6) <= 3],
            "v2": [int(e["j"] - idx6) for e in r160.scan_f2_v2_pair(o6, h6, l6, c6, tk6, pk6["atr"], 10, 20, sd6, 0, pk6, True) if abs(int(e["j"]) - idx6) <= 3],
            "v3": [int(e["j"] - idx6) for e in r161.scan_f2_v3_pair(o6, h6, l6, c6, tk6, pk6["atr"], 10, 20, sd6, 0, pk6, True) if abs(int(e["j"]) - idx6) <= 3],
            "v4": [int(e["j"] - idx6) for e in r162.scan_f2_v4_pair(o6, h6, l6, c6, tk6, pk6["atr"], 10, 20, sd6, 0, pk6, False) if abs(int(e["j"]) - idx6) <= 3],
            "v5": [int(e["j"] - idx6) for e in scan_f2_v5_pair(o6, h6, l6, c6, tk6, pk6["atr"], 10, 20, sd6, 0, pk6, False) if abs(int(e["j"]) - idx6) <= 3],
        },
        "f2_5_10_offsets_pm3": {
            "v4": [int(e["j"] - idx6) for e in r162.scan_f2_v4_pair(o6, h6, l6, c6, tk6, pk6["atr"], 5, 10, sd6, 0, pk6, False) if abs(int(e["j"]) - idx6) <= 3],
            "v5": [int(e["j"] - idx6) for e in scan_f2_v5_pair(o6, h6, l6, c6, tk6, pk6["atr"], 5, 10, sd6, 0, pk6, False) if abs(int(e["j"]) - idx6) <= 3],
        },
        "shadow_ledger_hits": r162._match_all_ledger_hits(shadow_doc, sig_list, "SHFE.sn", sd6, ts6, tf6, 86400),
        "dedup_cluster": r162._dedup_related_samples(st, "SHFE.sn", ts6, 86400 * 2),
    }

    bars_lc = r155.load_bars_strict("KQ.i@GFEX.lc", "240m", CUTOFF_TS)
    tk_lc = r160._tick_for(cost_table, "KQ.i@GFEX.lc")
    o_lc, h_lc, l_lc, c_lc = r159._bars_to_arrays(bars_lc)
    pk_lc = r159.precompute_ma_pack(h_lc, l_lc, c_lc)
    ts_lc = [int(b["time"]) for b in bars_lc]

    def _lc_hits(fn) -> List[Dict[str, Any]]:
        res = []
        for e in fn(o_lc, h_lc, l_lc, c_lc, tk_lc, pk_lc["atr"], 5, 10, 1, 0, pk_lc):
            wt = fmt_ui_dt(ts_lc[int(e["j"])])
            if "2026-04-20" <= wt <= "2026-05-08":
                res.append({"j": int(e["j"]), "open_ts": int(ts_lc[int(e["j"])]), "dt_wall": wt})
        return res

    v5_lc_510 = _lc_hits(scan_f2_v5_pair)
    gfex_lc_audit = {
        "symbol": "KQ.i@GFEX.lc",
        "tf": "240m",
        "direction": "long",
        "window": "2026-04-23 12:00 ~ 2026-04-30 08:00",
        "v1_510_hits": _lc_hits(r159.scan_f2_pair),
        "v2_510_hits": _lc_hits(r160.scan_f2_v2_pair),
        "v3_510_hits": _lc_hits(r161.scan_f2_v3_pair),
        "v4_510_hits": _lc_hits(r162.scan_f2_v4_pair),
        "v5_510_hits": v5_lc_510,
        "v5_1020_hits": [
            {"j": int(e["j"]), "open_ts": int(ts_lc[int(e["j"])]), "dt_wall": fmt_ui_dt(ts_lc[int(e["j"])])}
            for e in scan_f2_v5_pair(o_lc, h_lc, l_lc, c_lc, tk_lc, pk_lc["atr"], 10, 20, 1, 0, pk_lc)
            if "2026-04-20" <= fmt_ui_dt(ts_lc[int(e["j"])]) <= "2026-05-08"
        ],
        "zombie_bug_root_cause": "旧状态机在 04-14 段过期后未重置，04-22~24 连死叉 4 根仍锁死旧 pk_g=4862.7 导致 04-24 12:00 新金叉被拒",
    }

    # 2) d2b63868 benchmarks + R2#08 10-20 anchor
    bench_specs = [
        ("KQ.i@DCE.jm", "15m", "5-10", 1, 1795122900, "d2b63868 焦煤 15m 多 (5-10，对应 5m 10-20)"),
        ("KQ.i@SHFE.sn", "240m", "5-10", -1, 1794945600, "d2b63868 沪锡 240m 空 (5-10，对应 120m 10-20)"),
        ("KQ.i@DCE.p", "15m", "10-20", -1, 1765536300, "R2#08 批注所指 棕榈油 15m 空 (10-20，对应同波高一档)"),
    ]
    bench_rows: List[Dict[str, Any]] = []
    bench_j0 = 0
    for sym, tf, pl, side, open_ts, label in bench_specs:
        f, m = (int(x) for x in pl.split("-"))
        bars = r155.load_bars_strict(sym, tf, CUTOFF_TS)
        times = [int(b["time"]) for b in bars]
        idx = times.index(int(open_ts))
        o, h, l, c = r159._bars_to_arrays(bars)
        pack = r159.precompute_ma_pack(h, l, c)
        tick = r160._tick_for(cost_table, sym)
        evs5 = scan_f2_v5_pair(o, h, l, c, tick, pack["atr"], f, m, side, 0, pack)
        hit = next((e for e in evs5 if int(e["j"]) == idx), None)
        if hit is not None:
            bench_j0 += 1
        bench_rows.append(
            {
                "symbol": sym,
                "tf": tf,
                "pair": pl,
                "direction": "long" if side == 1 else "short",
                "target_ts": int(open_ts),
                "target_dt_wall": fmt_ui_dt(open_ts),
                "label": label,
                "v5_j0": hit is not None,
                "details": (
                    {
                        "len_pb": int(hit["len_pb"]),
                        "stop_ticks": round(float(hit["stop_ticks"]), 1),
                        "f_s1_bell": float(hit["f_s1_bell"]),
                        "f_s2_valley": float(hit["f_s2_valley"]),
                    }
                    if hit is not None
                    else {}
                ),
            }
        )

    # 3) Load ALL 67 rated blind cards from R1, R2, R3, R4 (read-only R4 JSONL + in-memory ZPJ chat overrides)
    r1_manifest = json.loads(ROUND1_MANIFEST_PATH.read_text(encoding="utf-8"))
    r2_manifest = json.loads(ROUND2_MANIFEST_PATH.read_text(encoding="utf-8"))
    r3_manifest = json.loads(ROUND3_MANIFEST_PATH.read_text(encoding="utf-8"))
    r4_manifest = json.loads(ROUND4_MANIFEST_PATH.read_text(encoding="utf-8"))
    r1_jmap = r162._load_judg_map(ROUND1_JUDG_PATH)
    r2_jmap = r162._load_judg_map(ROUND2_JUDG_PATH)
    r3_jmap = r162._load_judg_map(ROUND3_JUDG_PATH)
    r4_jmap_raw = r162._load_judg_map(ROUND4_JUDG_PATH)

    raw_jsonl_unique = len(r4_jmap_raw)
    raw_jsonl_rated = sum(1 for v in r4_jmap_raw.values() if v.get("rating") in ("good", "not_good", "not_sure"))
    r4_jmap_settled = {k: dict(v) for k, v in r4_jmap_raw.items()}
    chat_overrides = []
    for mc in r4_manifest:
        if mc["card_no"] == 13:
            r4_jmap_settled[mc["signal_id"]] = {"rating": "not_good", "note": "ma20 ok ma10 第一阶段 不好看 [ZPJ对话补齐]"}
            chat_overrides.append({"card_no": 13, "signal_id": mc["signal_id"], "raw_jsonl": None, "settled": "not_good"})
        elif mc["card_no"] == 18:
            raw_r = (r4_jmap_raw.get(mc["signal_id"]) or {}).get("rating")
            r4_jmap_settled[mc["signal_id"]] = {"rating": "not_good", "note": "not good 第二阶段的 ma10 不好看 [ZPJ对话改判]"}
            chat_overrides.append({"card_no": 18, "signal_id": mc["signal_id"], "raw_jsonl": raw_r, "settled": "not_good"})

    series_cache: Dict[Tuple[str, str], Tuple[List[int], np.ndarray, np.ndarray, np.ndarray, np.ndarray, Dict[str, Any], float]] = {}

    def _get_series(sym_raw: str, tf: str):
        sym = "KQ.i@" + sym_raw if not str(sym_raw).startswith("KQ.i@") else sym_raw
        if (sym, tf) not in series_cache:
            bars = r155.load_bars_strict(sym, tf, CUTOFF_TS)
            times = [int(b["time"]) for b in bars]
            o, h, l, c = r159._bars_to_arrays(bars)
            pack = r159.precompute_ma_pack(h, l, c)
            tick = r160._tick_for(cost_table, sym)
            series_cache[(sym, tf)] = (times, o, h, l, c, pack, tick)
        return series_cache[(sym, tf)]

    r4_scoreboard: Dict[str, Dict[str, Any]] = {}
    for grp in ("anchors", "5-10", "10-20", "bent", "shallow", "blind_all18"):
        r4_scoreboard[grp] = {"total": 0, "good": 0, "not_good": 0, "not_sure": 0, "v5_kept_good": 0, "v5_kept_bad": 0, "v5_kept_unsure": 0}
    r4_not_good_cards: List[Dict[str, Any]] = []

    for mc in r4_manifest:
        cid = mc["signal_id"]
        jg = r4_jmap_settled[cid]
        rat = jg["rating"]
        note = jg["note"]
        pl = mc["pair"]
        tf = mc["tf"]
        f, m = (int(x) for x in pl.split("-"))
        side = 1 if mc["direction"] == "long" else -1
        times, o, h, l, c, pack, tick = _get_series(mc["symbol"], tf)
        j = times.index(int(mc["signal_time"]))

        evs5 = scan_f2_v5_pair(o, h, l, c, tick, pack["atr"], f, m, side, 0, pack)
        kept_j0 = any(int(e["j"]) == j for e in evs5)
        offsets5 = [int(e["j"] - j) for e in evs5 if abs(int(e["j"]) - j) <= 1]

        shape_grp = "shallow" if mc["shallow_pos_vf"] else "bent"
        grps = ["anchors"] if mc["is_anchor"] else [pl, shape_grp, "blind_all18"]
        for gn in grps:
            r4_scoreboard[gn]["total"] += 1
            if rat in ("good", "not_good", "not_sure"):
                r4_scoreboard[gn][rat] += 1
            if kept_j0:
                if rat == "good":
                    r4_scoreboard[gn]["v5_kept_good"] += 1
                elif rat == "not_good":
                    r4_scoreboard[gn]["v5_kept_bad"] += 1
                elif rat == "not_sure":
                    r4_scoreboard[gn]["v5_kept_unsure"] += 1

        if (not mc["is_anchor"]) and (rat != "good" or note):
            r4_not_good_cards.append(
                {
                    "card_no": int(mc["card_no"]),
                    "signal_id": cid,
                    "symbol": mc["symbol"],
                    "tf": tf,
                    "pair": pl,
                    "direction": mc["direction"],
                    "shape": "真浅S" if mc["shallow_pos_vf"] else "弯谷S",
                    "dt_wall": fmt_ui_dt(int(mc["signal_time"])),
                    "rating": rat,
                    "note": note,
                    "v5_offsets_pm1": offsets5,
                    "v5_kept_j0": bool(kept_j0),
                    "rejection_reason": _explain_v5_rejection(o, h, l, c, tick, pack, f, m, side, j),
                }
            )

    r4_b18 = r4_scoreboard["blind_all18"]
    r4_b18["raw_good_pct"] = round(100.0 * r4_b18["good"] / max(1, r4_b18["total"]), 1)
    r4_b18["v5_purity_pct"] = round(
        100.0 * r4_b18["v5_kept_good"] / max(1, r4_b18["v5_kept_good"] + r4_b18["v5_kept_bad"] + r4_b18["v5_kept_unsure"]), 1
    )

    blind67: List[Dict[str, Any]] = []
    for rnd_name, mlist, jmp in (
        ("R1", r1_manifest, r1_jmap),
        ("R2", r2_manifest, r2_jmap),
        ("R3", r3_manifest, r3_jmap),
        ("R4", r4_manifest, r4_jmap_settled),
    ):
        for mc in mlist:
            if mc.get("is_anchor") or mc.get("pair") not in ("5-10", "10-20"):
                continue
            cid = mc["signal_id"]
            rat = (jmp.get(cid) or {}).get("rating")
            if rat not in ("good", "not_good", "not_sure"):
                continue
            pl = mc["pair"]
            f, m = (int(x) for x in pl.split("-"))
            side = 1 if mc["direction"] == "long" else -1
            times, o, h, l, c, pack, tick = _get_series(mc["symbol"], mc["tf"])
            j = times.index(int(mc["signal_time"]))
            blind67.append(
                {
                    "round": rnd_name,
                    "card_no": int(mc["card_no"]),
                    "pair": pl,
                    "f": f,
                    "m": m,
                    "side": side,
                    "j": j,
                    "rating": rat,
                    "series": (o, h, l, c, pack, tick),
                }
            )

    ablation_configs: List[Tuple[str, str, Set[str]]] = [
        ("F2_v4_Ref (Run 162)", "v4", set()),
        ("+FixZ_ZombieReset", "v5", {"fixZ"}),
        ("+FixE_SlowDynamic", "v5", {"fixE"}),
        ("+FixF_TurnImpulse", "v5", {"fixF"}),
        ("F2_v5_Combined", "v5", {"fixZ", "fixE", "fixF"}),
    ]
    ablation_rows: List[Dict[str, Any]] = []
    per_round_summary_v5: Dict[str, Dict[str, Any]] = {}

    for vname, eng, flg in ablation_configs:
        gold15_hits = 0
        for sp in GOLD_15_SPECS:
            o, h, l, c, tick, pack, f, m, side, idx = gold_cache[sp["sid"]]
            evs = (
                r162.scan_f2_v4_pair(o, h, l, c, tick, pack["atr"], f, m, side, 0, pack)
                if eng == "v4"
                else _scan_f2_v5_core(o, h, l, c, tick, pack["atr"], f, m, side, 0, pack, enabled_v5=flg)
            )
            if any(int(e["j"]) == idx for e in evs):
                gold15_hits += 1

        by_rnd = {rn: {"good": 0, "not_good": 0, "not_sure": 0} for rn in ("R1", "R2", "R3", "R4")}
        for item in blind67:
            o, h, l, c, pack, tick = item["series"]
            evs = (
                r162.scan_f2_v4_pair(o, h, l, c, tick, pack["atr"], item["f"], item["m"], item["side"], 0, pack)
                if eng == "v4"
                else _scan_f2_v5_core(o, h, l, c, tick, pack["atr"], item["f"], item["m"], item["side"], 0, pack, enabled_v5=flg)
            )
            if any(int(e["j"]) == item["j"] for e in evs):
                by_rnd[item["round"]][item["rating"]] += 1

        lc_evs = (
            r162.scan_f2_v4_pair(o_lc, h_lc, l_lc, c_lc, tk_lc, pk_lc["atr"], 5, 10, 1, 0, pk_lc)
            if eng == "v4"
            else _scan_f2_v5_core(o_lc, h_lc, l_lc, c_lc, tk_lc, pk_lc["atr"], 5, 10, 1, 0, pk_lc, enabled_v5=flg)
        )
        lc_fixed = any(ts_lc[int(e["j"])] == 1777536000 for e in lc_evs)

        tot_g = sum(by_rnd[rn]["good"] for rn in ("R1", "R2", "R3", "R4"))
        tot_b = sum(by_rnd[rn]["not_good"] for rn in ("R1", "R2", "R3", "R4"))
        tot_u = sum(by_rnd[rn]["not_sure"] for rn in ("R1", "R2", "R3", "R4"))
        purity = round(100.0 * tot_g / max(1, tot_g + tot_b + tot_u), 1)
        ablation_rows.append(
            {
                "variant": vname,
                "gold_15_j0": int(gold15_hits),
                "gfex_lc_240m_510_fixed": bool(lc_fixed),
                "r1_good": int(by_rnd["R1"]["good"]),
                "r1_bad": int(by_rnd["R1"]["not_good"]),
                "r1_unsure": int(by_rnd["R1"]["not_sure"]),
                "r2_good": int(by_rnd["R2"]["good"]),
                "r2_bad": int(by_rnd["R2"]["not_good"]),
                "r2_unsure": int(by_rnd["R2"]["not_sure"]),
                "r3_good": int(by_rnd["R3"]["good"]),
                "r3_bad": int(by_rnd["R3"]["not_good"]),
                "r3_unsure": int(by_rnd["R3"]["not_sure"]),
                "r4_good": int(by_rnd["R4"]["good"]),
                "r4_bad": int(by_rnd["R4"]["not_good"]),
                "r4_unsure": int(by_rnd["R4"]["not_sure"]),
                "all4_good": int(tot_g),
                "all4_bad": int(tot_b),
                "all4_unsure": int(tot_u),
                "all4_purity_pct": purity,
            }
        )
        if vname == "F2_v5_Combined":
            for rn in ("R1", "R2", "R3", "R4"):
                per_round_summary_v5[rn] = dict(by_rnd[rn])
            per_round_summary_v5["ALL4"] = {"good": int(tot_g), "not_good": int(tot_b), "not_sure": int(tot_u), "purity_pct": purity}

    r1_c03 = next(c for c in r1_manifest if c["is_anchor"] and c["card_no"] == 3)
    t3, o3, h3, l3, c3, pk3, tk3 = _get_series(r1_c03["symbol"], r1_c03["tf"])
    j3 = t3.index(int(r1_c03["signal_time"]))
    f3, m3p = (int(x) for x in r1_c03["pair"].split("-"))
    r1_aging_anchor_kept = any(
        int(e["j"]) == j3 for e in scan_f2_v5_pair(o3, h3, l3, c3, tk3, pk3["atr"], f3, m3p, 1 if r1_c03["direction"] == "long" else -1, 0, pk3)
    )

    # 4) Full STR-V2-0012 valid sample library snapshot recall across F2_v3 -> F2_v4 -> F2_v5
    all_samples = st.samples("STR-V2-0012", include_deleted=False)
    valid_samples = 0
    lib_total_bars = 0
    lib_v4_pm1 = {PAIR_LABELS[p]: 0 for p in ALL_DIAG_PAIRS}
    lib_v5_pm1 = {PAIR_LABELS[p]: 0 for p in ALL_DIAG_PAIRS}
    lib_v5_j0 = {PAIR_LABELS[p]: 0 for p in ALL_DIAG_PAIRS}
    lib_v3_active_pm1 = lib_v4_active_pm1 = lib_v5_active_j0 = lib_v5_active_pm1 = lib_v5_active_shallow_pm1 = 0

    snap_cache: Dict[str, Any] = {}
    for smp in all_samples:
        direction = str(smp.get("direction") or "").lower()
        t0 = smp.get("main_judgment_time")
        sp = smp.get("snapshot_path")
        if direction not in ("long", "short") or t0 is None or not sp:
            continue
        sp_key = str(sp)
        if sp_key in snap_cache:
            snap_entry = snap_cache[sp_key]
        else:
            try:
                _, snap = sr.load_verified_snapshot(PROJECT_ROOT, folder, smp)
                bars_raw = [b for b in (snap.get("bars") or []) if b.get("is_complete", True)]
                times_raw = [int(b["time"]) for b in bars_raw]
                o_r, h_r, l_r, c_r = r159._bars_to_arrays(bars_raw)
                pack_r = r159.precompute_ma_pack(h_r, l_r, c_r) if len(bars_raw) >= 70 else None
                snap_entry = (bars_raw, times_raw, o_r, h_r, l_r, c_r, pack_r)
            except Exception:
                snap_entry = None
            snap_cache[sp_key] = snap_entry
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

        u3_act = u4_act = u5_act_j0 = u5_act_pm1 = u5_act_shl = False
        for pair in ALL_DIAG_PAIRS:
            f, m = pair
            pl = PAIR_LABELS[pair]
            e3 = r161.scan_f2_v3_pair(o, h, l, c, tick, pack["atr"], f, m, side, 0, pack, allow_prewarm_backscan=True)
            e4 = r162.scan_f2_v4_pair(o, h, l, c, tick, pack["atr"], f, m, side, 0, pack, allow_prewarm_backscan=True)
            e5 = scan_f2_v5_pair(o, h, l, c, tick, pack["atr"], f, m, side, 0, pack, allow_prewarm_backscan=True)
            if (pair in ACTIVE_PAIRS) and any(abs(int(e["j"]) - idx) <= 1 for e in e3):
                u3_act = True
            if any(abs(int(e["j"]) - idx) <= 1 for e in e4):
                lib_v4_pm1[pl] += 1
                if pair in ACTIVE_PAIRS:
                    u4_act = True
            near5 = [e for e in e5 if abs(int(e["j"]) - idx) <= 1]
            if any(int(e["j"]) == idx for e in e5):
                lib_v5_j0[pl] += 1
                if pair in ACTIVE_PAIRS:
                    u5_act_j0 = True
            if near5:
                lib_v5_pm1[pl] += 1
                if pair in ACTIVE_PAIRS:
                    u5_act_pm1 = True
                    if any(bool(e["shallow_pos_vf"]) for e in near5):
                        u5_act_shl = True

        if u3_act:
            lib_v3_active_pm1 += 1
        if u4_act:
            lib_v4_active_pm1 += 1
        if u5_act_j0:
            lib_v5_active_j0 += 1
        if u5_act_pm1:
            lib_v5_active_pm1 += 1
        if u5_act_shl:
            lib_v5_active_shallow_pm1 += 1

    return {
        "gold_total_samples": len(gold_rows),
        "gold_independent_events": len(unique_events),
        "gold_v3_expected_j0": int(v3_j0),
        "gold_v4_expected_j0": int(v4_j0),
        "gold_v5_expected_j0_no_prewarm": int(v5_j0_no_pw),
        "gold_v5_expected_j0_prewarm": int(v5_j0_pw),
        "gold_v5_active_14_j0": int(v5_active_j0),
        "gold_rows": gold_rows,
        "extra_s0625_row": extra_s0625_row,
        "s0626_audit": s0626_audit,
        "gfex_lc_240m_510_audit": gfex_lc_audit,
        "benchmarks_d2b63868_total": len(bench_rows),
        "benchmarks_d2b63868_j0": int(bench_j0),
        "benchmark_rows": bench_rows,
        "round4_review_summary": {
            "total_cards": len(r4_manifest),
            "raw_ui_jsonl_unique_cards": int(raw_jsonl_unique),
            "raw_ui_jsonl_rated_cards": int(raw_jsonl_rated),
            "chat_overrides_applied": chat_overrides,
            "scoreboard": r4_scoreboard,
            "not_good_cards": r4_not_good_cards,
        },
        "blind67_total": len(blind67),
        "ablation_67_blind": ablation_rows,
        "cumulative_v5_blind67": per_round_summary_v5,
        "r1_aging_anchor_03_kept": bool(r1_aging_anchor_kept),
        "str_v2_0012_recall": {
            "valid_samples": int(valid_samples),
            "total_snapshot_bars_scanned": int(lib_total_bars),
            "v3_active_2pairs_pm1": int(lib_v3_active_pm1),
            "v4_active_2pairs_pm1": int(lib_v4_active_pm1),
            "v4_active_2pairs_pm1_pct": round(100.0 * lib_v4_active_pm1 / max(1, valid_samples), 2),
            "v5_active_2pairs_j0": int(lib_v5_active_j0),
            "v5_active_2pairs_j0_pct": round(100.0 * lib_v5_active_j0 / max(1, valid_samples), 2),
            "v5_active_2pairs_pm1": int(lib_v5_active_pm1),
            "v5_active_2pairs_pm1_pct": round(100.0 * lib_v5_active_pm1 / max(1, valid_samples), 2),
            "v5_active_shallow_pm1": int(lib_v5_active_shallow_pm1),
            "v4_by_pair_pm1": lib_v4_pm1,
            "v5_by_pair_j0": lib_v5_j0,
            "v5_by_pair_pm1": lib_v5_pm1,
            "v5_by_pair_pm1_pct": {k: round(100.0 * v / max(1, valid_samples), 2) for k, v in lib_v5_pm1.items()},
        },
    }


def scan_design_universe_v5(cost_table: Dict[str, Dict[str, float]]) -> Dict[str, Any]:
    total_design_bars = 0
    bars_by_tf: Dict[str, int] = {tf: 0 for tf in TFS}
    bars_by_sym: Dict[str, int] = {s: 0 for s in sorted(ROOT_TO_NAME.keys())}

    v1_counts: Dict[str, int] = {PAIR_LABELS[p]: 0 for p in ALL_DIAG_PAIRS}
    v2_counts: Dict[str, int] = {PAIR_LABELS[p]: 0 for p in ALL_DIAG_PAIRS}
    v3_counts: Dict[str, int] = {PAIR_LABELS[p]: 0 for p in ALL_DIAG_PAIRS}
    v4_counts: Dict[str, int] = {PAIR_LABELS[p]: 0 for p in ALL_DIAG_PAIRS}
    v4_tf_counts: Dict[str, Dict[str, int]] = {tf: {PAIR_LABELS[p]: 0 for p in ALL_DIAG_PAIRS} for tf in TFS}
    all_v5_events: List[Dict[str, Any]] = []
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
                    e4 = r162.scan_f2_v4_pair(o, h, l, c, tick, pack["atr"], f, m, side, min_j, pack)
                    v4_counts[pl] += len(e4)
                    v4_tf_counts[tf][pl] += len(e4)

                    for e in scan_f2_v5_pair(o, h, l, c, tick, pack["atr"], f, m, side, min_j, pack):
                        j = int(e["j"])
                        rv_raw = int(river_arr[j])
                        rv_label = "WithRiver" if rv_raw == side else ("CounterRiver" if rv_raw == -side else "InsideTangle")
                        readable = bool(e["atr_ticks"] >= 6.0 and e["stop_ticks"] >= 6.0)
                        if pair in ACTIVE_PAIRS:
                            same_bar_active_pairs[(sym, tf, j, side)].append(pl)
                        all_v5_events.append(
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
                                "strategy_id": STRAT_TAGS_V5[pair],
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
        sub = [e for e in all_v5_events if e["pair"] == pl]
        cnt = len(sub)
        v4_c = v4_counts[pl]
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
            "v4_count": int(v4_c),
            "count": int(cnt),
            "reduction_vs_v4_pct": round(100.0 * (v4_c - cnt) / max(1, v4_c), 1),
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
                "v4_count": int(v4_tf_counts[tf][pl]),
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
        "active_events": [e for e in all_v5_events if e["active_scope"]],
    }


def build_and_verify_round5_queue(events: List[Dict[str, Any]]) -> Dict[str, Any]:
    ev_index: Dict[Tuple[str, str, int, int, str], Dict[str, Any]] = {
        (e["sym"], e["tf"], int(e["open_ts"]), int(e["side"]), e["pair"]): e for e in events
    }

    anchor_targets = [
        ("SHFE.sn", "30m", 1749033000, 1, "10-20", "[新金标锚点·10-20] STR-V2-0012/S-0626 沪锡 30m多 (2025-06-04 10:30)"),
        ("GFEX.lc", "240m", 1777536000, 1, "5-10", "[修复锚点·5-10] 碳酸锂 240m多 (2026-04-30 08:00 · 僵尸锁段修复)"),
    ]
    anchor_cards: List[Tuple[Dict[str, Any], str]] = []
    for sym, tf, open_ts, side, pl, role_txt in anchor_targets:
        ev = ev_index.get((sym, tf, int(open_ts), int(side), pl))
        if ev is None:
            raise RuntimeError(f"Missing Round-5 anchor in native design scan: {(sym, tf, open_ts, side, pl)}")
        anchor_cards.append((ev, role_txt))

    prior_cards = (
        json.loads(ROUND1_MANIFEST_PATH.read_text(encoding="utf-8"))
        + json.loads(ROUND2_MANIFEST_PATH.read_text(encoding="utf-8"))
        + json.loads(ROUND3_MANIFEST_PATH.read_text(encoding="utf-8"))
        + json.loads(ROUND4_MANIFEST_PATH.read_text(encoding="utf-8"))
    )
    prior_all = [(c["symbol"].replace("KQ.i@", ""), c["tf"], int(c["signal_time"])) for c in prior_cards]
    excluded_exact = set(prior_all) | {(e["sym"], e["tf"], int(e["open_ts"])) for e, _ in anchor_cards}
    excluded_buckets = {(s, tf, ts // 7200) for s, tf, ts in excluded_exact}
    prior_sig_ids = {c["signal_id"] for c in prior_cards}

    rng = random.Random(2026112105)
    quotas: List[Tuple[str, bool, int]] = [
        ("5-10", False, 4),
        ("5-10", True, 5),
        ("10-20", False, 4),
        ("10-20", True, 5),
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
            sampled_cards.append((e, f"F2v5·{e['pair']}·{style_tag}·W1·{e['tf']}"))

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
    prior_exact_r1234 = {(c["symbol"].replace("KQ.i@", ""), c["tf"], int(c["signal_time"])) for c in prior_cards}

    for idx, (ev, role) in enumerate(all_selected, 1):
        sym_slug = ev["sym"].replace("KQ.i@", "").replace(".", "_")
        sig_id = f"R163_{ev['strategy_id']}_{sym_slug}_{ev['tf']}_{int(ev['open_ts'])}_{ev['direction']}"
        assert sig_id not in prior_sig_ids, f"Duplicate signal_id vs R1~R4: {sig_id}"
        if idx > len(anchor_cards):
            assert (ev["sym"], ev["tf"], int(ev["open_ts"])) not in prior_exact_r1234, f"Overlap with R1~R4 on {sig_id}"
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
        "note": "Run 163 Option-A pure 2MA (5-10 / 10-20 W1-only) closure queue via F2_v5(f,m) (2 anchors S-0626 & GFEX.lc 240m 5-10 + 18 new W1 blind cards, D-59 spoiler-free positions=[])",
        "signals": signals,
        "positions": [],
    }

    QUEUE_PATH.parent.mkdir(parents=True, exist_ok=True)
    QUEUE_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    (RUN_DIR / "workbench_queue_run163_f2v5_round5.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    (RUN_DIR / "queue_manifest_round5.json").write_text(json.dumps(manifest_rows, ensure_ascii=False, indent=2), encoding="utf-8")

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
        "overlap_with_round1_to_round4_blind": 0,
        "listed_in_store": bool(found_q),
        "listing_count": len(cards_listing.get("cards") or []),
        "verified_cards_loaded": int(verified_count),
        "stratified_breakdown": strat_counts,
        "manifest": manifest_rows,
    }


def main() -> None:
    t0 = time.time()
    cost_table = r123.load_full_cost_table()

    print("[P0] Running 30-pt (5x5) truncation, all-9-TF mirror, min_j parity, 2d closure & core_v1...", flush=True)
    p0_res = run_p0_selfchecks(cost_table)
    print(f"[P0] {json.dumps(p0_res, ensure_ascii=False)}", flush=True)
    if not p0_res["p0_pass"]:
        raise RuntimeError(f"P0 FAILED: {p0_res}")

    print("[P1] Reconciling 15 Gold (+S-0626 + GFEX.lc 240m 5-10 fix), Round-4 20/20 review, 67 blind R1~R4 ablation & library recall...", flush=True)
    p1_res = run_p1_reconciliation(cost_table)
    print(
        f"[P1] gold15_j0(no_pw/pw)={p1_res['gold_v5_expected_j0_no_prewarm']}/{p1_res['gold_v5_expected_j0_prewarm']}/15 | "
        f"d2b63868={p1_res['benchmarks_d2b63868_j0']}/{p1_res['benchmarks_d2b63868_total']} | "
        f"all4_blind67_v5={p1_res['cumulative_v5_blind67']['ALL4']}",
        flush=True,
    )

    print("[P2] Scanning Design_2025_2026 across 15 symbols x 9 native TFs (F2_v1 -> v2 -> v3 -> v4 -> v5, zero P&L)...", flush=True)
    p2_raw = scan_design_universe_v5(cost_table)
    events = p2_raw.pop("active_events")
    counts_str = ", ".join(
        f"{k}: v4={v['v4_count']}->v5={v['count']} ({-v['reduction_vs_v4_pct']:+.1f}%)"
        for k, v in p2_raw["pair_summary"].items()
    )
    print(f"[P2] design_bars={p2_raw['total_design_bars']} | {counts_str}", flush=True)

    print("[P3] Exporting & verifying 20 spoiler-free Round-5 closure cards into research_queues/...", flush=True)
    p3_res = build_and_verify_round5_queue(events)
    print(f"[P3] verified {p3_res['verified_cards_loaded']}/{p3_res['total_cards']} cards in {p3_res['queue_path']}", flush=True)

    elapsed = round(time.time() - t0, 2)
    sha12 = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()[:12]

    results = {
        "run_id": 163,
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
    print(f"DONE Run 163 in {elapsed}s (sha12={sha12})", flush=True)


if __name__ == "__main__":
    main()
