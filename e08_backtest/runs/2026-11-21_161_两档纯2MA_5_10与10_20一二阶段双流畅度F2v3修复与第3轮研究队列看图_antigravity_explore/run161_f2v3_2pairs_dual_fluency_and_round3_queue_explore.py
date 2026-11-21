#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Run 161 (explore · strictly D-59 zero-P&L visual pattern research):
Narrow active pure-2MA triggers to 2 pairs (5-10 / 10-20), retire 20-35 to
carrier/parallel-orbit layer (while retaining 20-35 as a diagnostic check for universal
zero-magic-number F2_v3), upgrade operator to F2_v3(f, m) with Stage-1 & Stage-2
dual fluency + 4 Round-2 fixes, verify P0 checks, reconcile 12 gold + d2b63868
benchmarks + Round-2 27 cards & single-factor ablation + Round-1 36 cards +
STR-V2-0012 recall, scan Design_2025_2026 (zero P&L), and export 20 spoiler-free
Round-3 cards into `research_queues/`.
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
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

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

for p in (PROJECT_ROOT, RESEARCH_UI_DIR, RUN159_DIR, RUN160_DIR):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import run159_pure_2ma_fluency_recognizer_explore as r159  # noqa: E402
import run160_f2v2_3pairs_gold12_and_round2_queue_explore as r160  # noqa: E402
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
STRAT_TAGS_V3: Dict[Tuple[int, int], str] = {p: f"F2v3_{p[0]}_{p[1]}" for p in ALL_DIAG_PAIRS}

QUEUE_ID = "run161_f2v3_2pairs_round3"
QUEUE_TITLE = "Run161 两档纯2MA_F2v3第3轮看图"
QUEUE_PATH = (
    PROJECT_ROOT
    / "strategy-research-v2"
    / "MR-模型复盘"
    / "research_queues"
    / f"{QUEUE_ID}.json"
)
QUEUES_DIR = PROJECT_ROOT / "strategy-research-v2" / "MR-模型复盘" / "research_queues"
ROUND1_MANIFEST_PATH = RUN159_DIR / "queue_manifest.json"
ROUND1_JUDG_PATH = QUEUES_DIR / "run159_f2_pure_2ma_round1.judgments.jsonl"
ROUND2_MANIFEST_PATH = RUN160_DIR / "queue_manifest_round2.json"
ROUND2_JUDG_PATH = QUEUES_DIR / "run160_f2v2_3pairs_round2.judgments.jsonl"

# data_adapter timestamps are already shifted +8h (Beijing wall-clock stored as epoch);
# formatting via dt.timezone.utc displays the exact Beijing wall-clock shown on research-ui charts.
def fmt_ui_dt(ts: int) -> str:
    return dt.datetime.fromtimestamp(int(ts), dt.timezone.utc).strftime("%Y-%m-%d %H:%M")


def _has_jerk(arr: np.ndarray, ratio: float) -> bool:
    """Detect whether velocity array dips by > ratio * running_peak and re-spikes inside a leg."""
    if len(arr) < 3:
        return False
    rmx = float(arr[0])
    rmn = float(arr[0])
    for val in arr[1:]:
        x = float(val)
        if x < rmn:
            rmn = x
        if x > rmn and rmx > rmn and min(rmx - rmn, x - rmn) > ratio * rmx:
            return True
        if x > rmx:
            rmx = rmn = x
    return False


def _bell_eff(v: np.ndarray) -> float:
    if len(v) <= 2:
        return 1.0
    tv = float(np.sum(np.abs(np.diff(v))))
    if tv <= 1e-12:
        return 1.0
    vmx = float(np.max(v))
    return ((vmx - float(v[0])) + (vmx - float(v[-1]))) / tv


def _valley_eff(v: np.ndarray) -> float:
    if len(v) <= 2:
        return 1.0
    tv = float(np.sum(np.abs(np.diff(v))))
    if tv <= 1e-12:
        return 1.0
    vmn = float(np.min(v))
    return ((float(v[0]) - vmn) + (float(v[-1]) - vmn)) / tv


def _scan_f2_v3_core(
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
    enabled_fixes: Optional[Set[str]] = None,
) -> List[Dict[str, Any]]:
    """
    Universal zero-magic-number pure 2MA Archetype-1 recognizer F2_v3(f, m).
    Strictly zero pair-specific branches and zero empirical floating constants.
    `enabled_fixes` defaults to all four fixes {"fix1", "fix2", "fix3", "fix4"} for production;
    ablation subsets isolate each fix cleanly on the same engine.
    """
    fixes = {"fix1", "fix2", "fix3", "fix4"} if enabled_fixes is None else enabled_fixes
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
    t_w1_pk = -1
    t_recross = -1
    neg_g_cnt = 0
    pk_g = -1e18
    pb_ext = 0.0
    saw_expand = False
    saw_shrink = False
    fired = False
    wave_ord = 0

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

        # Fix 1 (part A): bounded micro-undercut (neg_g_cnt <= f) & recross tracking
        if g_now <= 0.0:
            cap_ok = ((neg_g_cnt + 1) <= f) if ("fix1" in fixes) else True
            if in_reg and (not fired) and saw_expand and (vm_now >= 0.0) and (-g_now < pk_g) and cap_ok:
                neg_g_cnt += 1
                t_recross = -1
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
                t_s1 = j
                t_pk = j
                t_w1_pk = j
                t_val_start = j
                t_recross = -1
                neg_g_cnt = 0
                pk_g = g_now
                pb_ext = ext_j
                saw_shrink = False
                fired = False
                wave_ord = 0
                continue

            if g_prv <= 0.0 and g_now > 0.0 and neg_g_cnt > 0:
                t_recross = j

            if not fired:
                if g_now > pk_g:
                    if ("fix1" in fixes) and (t_recross > 0):
                        t_cross = t_recross
                        t_s1 = t_recross
                        t_recross = -1
                        neg_g_cnt = 0
                        wave_ord = 0
                    if g_now > g_prv:
                        saw_expand = True
                    t_pk = j
                    t_val_start = j
                    if wave_ord == 0:
                        t_w1_pk = j
                    pk_g = g_now
                    pb_ext = ext_j
                    saw_shrink = False
                else:
                    g_prv2 = float(side) * (float(mf[j - 2]) - float(mm[j - 2]))
                    if (
                        ("fix1" in fixes)
                        and saw_shrink
                        and ((j - 1) > t_val_start)
                        and (g_prv > g_prv2)
                        and (g_now < g_prv)
                        and (vf_prv > 0.0)
                    ):
                        t_s1 = t_val_start
                        t_pk = j - 1
                        t_val_start = j - 1
                        ext_prv = float(l[j - 1]) if side == 1 else float(h[j - 1])
                        pb_ext = min(ext_prv, ext_j) if side == 1 else max(ext_prv, ext_j)
                        saw_shrink = True
                    else:
                        pb_ext = min(pb_ext, ext_j) if side == 1 else max(pb_ext, ext_j)
                        if g_now < g_prv:
                            saw_shrink = True
            else:
                if g_now > g_prv:
                    t_s1 = j - 1
                    t_pk = j
                    t_val_start = j
                    t_recross = -1
                    neg_g_cnt = 0
                    pk_g = max(pk_g, g_now)
                    pb_ext = ext_j
                    saw_expand = True
                    saw_shrink = False
                    fired = False
                elif (g_now < g_prv) and (vf_now < vf_prv) and (vf_prv > 0.0):
                    t_val_start = j - 1
                    ext_prv = float(l[j - 1]) if side == 1 else float(h[j - 1])
                    pb_ext = min(ext_prv, ext_j) if side == 1 else max(ext_prv, ext_j)
                    saw_expand = True
                    saw_shrink = True
                    fired = False

        if j < min_j:
            continue
        if (t_cross < 0) or ((j - t_cross) > (f + 2 * m)):
            continue
        if fired or (not saw_expand) or (not saw_shrink) or (j <= t_val_start):
            continue
        if ("fix1" in fixes) and ((j - t_val_start) > m):
            continue

        aj = float(atr[j]) if (j < len(atr) and np.isfinite(atr[j]) and atr[j] > 0.0) else float(tick)
        if pk_g <= (float(f) / float(m)) * aj:
            continue

        # Carrier m fluency & non-flattening (from F2_v2)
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
        if (j - t_cross) > (f + m):
            w2_strict = (vm_now >= vm_tpk and vem_now >= vem_tpk) or (
                vm_now >= (float(f) / float(m)) * aj and vem_now >= (float(f) / (2.0 * float(m))) * aj
            )
            if not w2_strict:
                continue
        bar_turn_ok = (
            (vm_now >= vm_prv and vem_now >= vem_prv)
            or (vm_now >= vm_prv and (vm_now >= vm_tpk or vem_now >= vm_tpk))
            or (vem_now >= vem_prv and (vm_now >= vm_tpk or vem_now >= vm_tpk))
        )
        if not (speed_floor and not_slowed and bar_turn_ok):
            continue

        vf_leg1 = float(side) * (mf[t_s1 : t_pk + 1] - mf[t_s1 - 1 : t_pk])
        vef_leg1 = float(side) * (ef[t_s1 : t_pk + 1] - ef[t_s1 - 1 : t_pk])

        # Fix 2: Stage-1 expansion fluency
        if "fix2" in fixes:
            jerk_r = float(f) / float(f + m)
            s1_len = t_pk - t_s1 + 1
            if (wave_ord == 0) and (s1_len <= f) and _has_jerk(vf_leg1, jerk_r) and _has_jerk(vef_leg1, jerk_r):
                continue
            if wave_ord >= 1 and t_w1_pk >= t_cross:
                vf_w1 = float(side) * (mf[t_cross : t_w1_pk + 1] - mf[t_cross - 1 : t_w1_pk])
                gaps_w1 = np.abs(o[t_cross : t_w1_pk + 1] - c[t_cross - 1 : t_w1_pk])
                if len(gaps_w1) > 0 and (float(np.max(gaps_w1)) > aj) and _has_jerk(vf_w1, jerk_r):
                    continue

        # Fix 3: Stage-2 anti-sawtooth on both windows, visible deceleration & anti-straight-carrier
        w0 = max(t_s1, j - f + 1)
        if w0 < 1:
            continue
        seg_starts = (w0, t_val_start + 1) if ("fix3" in fixes) else (w0,)
        bad_flips = False
        flips = 0
        for seg_s in seg_starts:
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
        if vf_min > aj / float(m):
            continue

        if "fix3" in fixes:
            vf_s1_max = (
                float(np.max(vf_leg1))
                if len(vf_leg1) > 0
                else float(side) * (float(mf[t_pk]) - float(mf[t_pk - 1]))
            )
            if (vf_s1_max - vf_min) < aj / float(f + m):
                continue
            if vf_min >= 0.0:
                g_min_pb = float(np.min(float(side) * (mf[t_val_start : j] - mm[t_val_start : j])))
                exts_pb = l[t_val_start : j] if side == 1 else h[t_val_start : j]
                pen_mf = float(np.max(float(side) * (mf[t_val_start : j] - exts_pb)))
                if (pen_mf > aj) and ((pk_g - g_min_pb) < (float(m - f) / float(m)) * pk_g):
                    continue

        if vf_min > 0.0 and len(vf_pb_pre) >= 2:
            t_v = int(np.argmin(vf_pb_pre))
            mono_dn = all(vf_pb_pre[k] <= vf_pb_pre[k - 1] for k in range(1, t_v + 1))
            mono_up = all(vf_pb_pre[k] >= vf_pb_pre[k - 1] for k in range(t_v + 1, len(vf_pb_pre)))
            if not (mono_dn and mono_up):
                continue

        # Fix 4: Stage-3 choked-MA guard & de-windowed EMA_f alignment
        if "fix4" in fixes:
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
        k_ok = (
            (float(side) * (float(c[j]) - float(o[j])) > 0.0)
            and (float(side) * (float(c[j]) - float(mf[j])) > 0.0)
            and (float(side) * (float(c[j]) - float(mm[j])) > 0.0)
        )
        f_inflect = (vf_now > 0.0) and (vf_now > vf_prv) and (v3_now > 0.0)
        if "fix4" in fixes:
            f_inflect = f_inflect and (vef_now > 0.0)
        if not (k_ok and f_inflect):
            continue

        fired = True
        wave_ord += 1
        if wave_ord > 2:
            continue

        v_f_pb = float(side) * (mf[t_val_start + 1 : j + 1] - mf[t_val_start:j])
        shallow_pos_vf = bool(len(v_f_pb) > 0 and np.all(v_f_pb > 0.0))
        sl_price = float(pb_ext) - float(side) * float(tick)
        stop_dist = max(float(side) * (float(c[j]) - sl_price), float(tick))
        vf_pb_diag = float(side) * (mf[t_val_start : j + 1] - mf[t_val_start - 1 : j])
        out.append(
            {
                "j": int(j),
                "side": int(side),
                "f": int(f),
                "m": int(m),
                "wave_ord": int(wave_ord),
                "reg_age": int(j - t_cross),
                "t_cross": int(t_cross),
                "t_s1": int(t_s1),
                "t_pk": int(t_pk),
                "t_val_start": int(t_val_start),
                "len_pb": int(j - t_val_start),
                "flips": int(flips),
                "shallow_pos_vf": shallow_pos_vf,
                "f_s1_bell": round(_bell_eff(vf_leg1), 4),
                "f_s2_valley": round(_valley_eff(vf_pb_diag), 4),
                "pb_ext": float(pb_ext),
                "sl_price": float(sl_price),
                "stop_dist": float(stop_dist),
                "stop_ticks": float(stop_dist / float(tick)),
                "stop_atr": float(stop_dist / aj),
                "atr_ticks": float(aj / float(tick)),
            }
        )
    return out


def scan_f2_v3_pair(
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
    return _scan_f2_v3_core(
        o, h, l, c, tick, atr, f, m, side, min_j, precomputed, allow_prewarm_backscan, enabled_fixes=None
    )


def run_p0_selfchecks(cost_table: Dict[str, Dict[str, float]]) -> Dict[str, Any]:
    # 1) 30-point causal truncation across 5 symbols x 5 TFs x 3 pairs x long/short
    series_5 = [
        ("KQ.i@DCE.jm", "5m"),
        ("KQ.i@GFEX.lc", "15m"),
        ("KQ.i@DCE.p", "30m"),
        ("KQ.i@SHFE.ru", "60m"),
        ("KQ.i@CZCE.SA", "120m"),
    ]
    rng = random.Random(161001)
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
                fe = scan_f2_v3_pair(o_f, h_f, l_f, c_f, tick_s, pack_f["atr"], f, m, side, 0, pack_f)
                full_maps[(f, m, side)] = {
                    (e["j"], e["side"], e["wave_ord"], e["shallow_pos_vf"], round(e["stop_ticks"], 6))
                    for e in fe
                }
        lo_cp = max(200, len(bars) - 1800)
        hi_cp = len(bars) - 20
        cps = sorted(rng.sample(range(lo_cp, hi_cp), 6))
        for cp in cps:
            trunc_points_checked += 1
            sub = bars[: cp + 1]
            o_s, h_s, l_s, c_s = r159._bars_to_arrays(sub)
            pack_s = r159.precompute_ma_pack(h_s, l_s, c_s)
            for f, m in ALL_DIAG_PAIRS:
                for side in (1, -1):
                    se = scan_f2_v3_pair(o_s, h_s, l_s, c_s, tick_s, pack_s["atr"], f, m, side, 0, pack_s)
                    s_set = {
                        (e["j"], e["side"], e["wave_ord"], e["shallow_pos_vf"], round(e["stop_ticks"], 6))
                        for e in se
                    }
                    e_set = {x for x in full_maps[(f, m, side)] if x[0] <= cp}
                    if s_set != e_set:
                        trunc_diffs += len(s_set ^ e_set)
                    trunc_total_sigs += len(s_set)

    # 2) All 9 TFs price-inversion mirror symmetry on KQ.i@DCE.p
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
                e_orig = scan_f2_v3_pair(o1, h1, l1, c1, tick_p, p1["atr"], f, m, side, 0, p1)
                e_mir = scan_f2_v3_pair(o2, h2, l2, c2, tick_p, p2["atr"], f, m, -side, 0, p2)
                s_orig = {
                    (e["j"], e["wave_ord"], e["len_pb"], e["flips"], e["shallow_pos_vf"], round(e["stop_ticks"], 6))
                    for e in e_orig
                }
                s_mir = {
                    (e["j"], e["wave_ord"], e["len_pb"], e["flips"], e["shallow_pos_vf"], round(e["stop_ticks"], 6))
                    for e in e_mir
                }
                if s_orig != s_mir:
                    tf_diff += len(s_orig ^ s_mir)
                mirror_checked += len(s_orig)
        mirror_diffs += tf_diff
        mirror_per_tf[tf] = tf_diff

    # 3) min_j slice parity on KQ.i@SHFE.ru 5m & 120m across all 3 pairs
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
                e_a = [
                    e
                    for e in scan_f2_v3_pair(o_m, h_m, l_m, c_m, tick_ru, p_m["atr"], f, m, side, 0, p_m)
                    if e["j"] >= mj
                ]
                e_b = scan_f2_v3_pair(o_m, h_m, l_m, c_m, tick_ru, p_m["atr"], f, m, side, mj, p_m)
                sa = {(e["j"], e["wave_ord"], e["shallow_pos_vf"], round(e["stop_ticks"], 6)) for e in e_a}
                sb = {(e["j"], e["wave_ord"], e["shallow_pos_vf"], round(e["stop_ticks"], 6)) for e in e_b}
                min_j_diffs += len(sa ^ sb)

    # 4) 2d unclosed bar leakage across all 15 symbols
    leaked_2d = 0
    dropped_2d_total = 0
    for sym in sorted(ROOT_TO_NAME.keys()):
        raw_2d = da.bars(PROJECT_ROOT, f"KQ.i@{sym}", "2d", 0, f"tianqin:KQ.i@{sym}", copy_result=False).get("bars") or []
        strict_2d = r155.load_bars_strict(sym, "2d", CUTOFF_TS)
        dropped_2d_total += max(0, len([b for b in raw_2d if b.get("is_complete", True)]) - len(strict_2d))
        for b in strict_2d:
            if int(b["time"]) > CUTOFF_TS or r155.bar_close_ts_strict(b, "2d") > CUTOFF_TS:
                leaked_2d += 1

    # 5) core_v1 unit tests (17/17)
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


def run_p1_reconciliation(cost_table: Dict[str, Dict[str, float]]) -> Dict[str, Any]:
    st = ui_store.Store(PROJECT_ROOT)
    folder = PROJECT_ROOT / "strategy-research-v2" / "STR-V2-0012_入场研究_S-Trend-Pullback-Resume"

    # 1) 12 Gold Samples (test BOTH allow_prewarm_backscan=False and True)
    gold_rows: List[Dict[str, Any]] = []
    v1_j0 = v2_j0 = v3_j0_no_pw = v3_j0_pw = 0
    v3_active_j0 = 0
    unique_events = set()
    for spec in r160.GOLD_12_SPECS:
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

        e1 = r159.scan_f2_pair(o, h, l, c, tick, pack["atr"], f, m, side, 0, pack)
        e2 = r160.scan_f2_v2_pair(o, h, l, c, tick, pack["atr"], f, m, side, 0, pack, allow_prewarm_backscan=True)
        e3_no_pw = scan_f2_v3_pair(o, h, l, c, tick, pack["atr"], f, m, side, 0, pack, allow_prewarm_backscan=False)
        e3_pw = scan_f2_v3_pair(o, h, l, c, tick, pack["atr"], f, m, side, 0, pack, allow_prewarm_backscan=True)

        n1 = [int(e["j"] - idx) for e in e1 if abs(int(e["j"]) - idx) <= 1]
        n2 = [int(e["j"] - idx) for e in e2 if abs(int(e["j"]) - idx) <= 1]
        n3_nopw = [int(e["j"] - idx) for e in e3_no_pw if abs(int(e["j"]) - idx) <= 1]
        n3_pw = [int(e["j"] - idx) for e in e3_pw if abs(int(e["j"]) - idx) <= 1]

        hit3_j0_nopw = 0 in n3_nopw
        hit3_j0_pw = 0 in n3_pw
        if 0 in n1:
            v1_j0 += 1
        if 0 in n2:
            v2_j0 += 1
        if hit3_j0_nopw:
            v3_j0_no_pw += 1
        if hit3_j0_pw:
            v3_j0_pw += 1
        if (f, m) in ACTIVE_PAIRS and hit3_j0_nopw and hit3_j0_pw:
            v3_active_j0 += 1

        best3 = min([e for e in e3_pw if abs(int(e["j"]) - idx) <= 1], key=lambda e: abs(int(e["j"]) - idx), default=None)
        unique_events.add(spec["event_id"])
        gold_rows.append(
            {
                "sample_id": f"STR-V2-0012/{sid}",
                "expected_pair": exp_pl,
                "active_scope": (f, m) in ACTIVE_PAIRS,
                "root": r160._norm_root(sym_cid),
                "tf": tf,
                "direction": smp["direction"],
                "target_ts": int(times[idx]),
                "target_dt_wall": fmt_ui_dt(int(times[idx])),
                "event_id": spec["event_id"],
                "v1_pm1": n1,
                "v2_pm1": n2,
                "v3_nopw_pm1": n3_nopw,
                "v3_pw_pm1": n3_pw,
                "v3_j0_both": bool(hit3_j0_nopw and hit3_j0_pw),
                "v3_details": (
                    {
                        "wave_ord": int(best3["wave_ord"]),
                        "reg_age": int(best3["reg_age"]),
                        "shallow_pos_vf": bool(best3["shallow_pos_vf"]),
                        "len_pb": int(best3["len_pb"]),
                        "stop_ticks": round(float(best3["stop_ticks"]), 1),
                        "f_s1_bell": float(best3["f_s1_bell"]),
                        "f_s2_valley": float(best3["f_s2_valley"]),
                    }
                    if best3 is not None
                    else {}
                ),
            }
        )

    # 2) d2b63868 cross-scale benchmarks + Round-2 #08 cross-scale 10-20 anchor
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
        evs3 = scan_f2_v3_pair(o, h, l, c, tick, pack["atr"], f, m, side, 0, pack)
        hit = next((e for e in evs3 if int(e["j"]) == idx), None)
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
                "v3_j0": hit is not None,
                "details": (
                    {
                        "wave_ord": int(hit["wave_ord"]),
                        "shallow_pos_vf": bool(hit["shallow_pos_vf"]),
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

    # 3) Round-2 27-Card Scoreboard, Per-Card Inspection & Single-Factor Ablation (F2_v2 -> F2_v3)
    r2_manifest = json.loads(ROUND2_MANIFEST_PATH.read_text(encoding="utf-8"))
    r2_judg_map: Dict[str, Dict[str, Any]] = {}
    for line in ROUND2_JUDG_PATH.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        rec = json.loads(line)
        cid = rec["card_id"]
        if cid not in r2_judg_map:
            r2_judg_map[cid] = {"rating": rec.get("entry_rating"), "note": str(rec.get("note") or "")}
        else:
            if rec.get("entry_rating") is not None:
                r2_judg_map[cid]["rating"] = rec.get("entry_rating")
            if rec.get("note"):
                r2_judg_map[cid]["note"] = str(rec.get("note"))

    r2_series_cache: Dict[Tuple[str, str], Tuple[List[int], np.ndarray, np.ndarray, np.ndarray, np.ndarray, Dict[str, Any], float]] = {}
    for mc in r2_manifest:
        sym = "KQ.i@" + mc["symbol"] if not str(mc["symbol"]).startswith("KQ.i@") else mc["symbol"]
        tf = mc["tf"]
        if (sym, tf) not in r2_series_cache:
            bars = r155.load_bars_strict(sym, tf, CUTOFF_TS)
            times = [int(b["time"]) for b in bars]
            o, h, l, c = r159._bars_to_arrays(bars)
            pack = r159.precompute_ma_pack(h, l, c)
            tick = r160._tick_for(cost_table, sym)
            r2_series_cache[(sym, tf)] = (times, o, h, l, c, pack, tick)

    r2_scoreboard: Dict[str, Dict[str, int]] = {}
    for grp in ("anchors", "5-10", "10-20", "20-35", "blind_all24", "blind_active2pairs"):
        r2_scoreboard[grp] = {"total": 0, "good": 0, "not_good": 0, "not_sure": 0, "v3_kept_good": 0, "v3_kept_bad": 0, "v3_kept_unsure": 0}

    r2_flagged_cards: List[Dict[str, Any]] = []
    ablation_configs: List[Tuple[str, Set[str]]] = [
        ("Base_F2v2", set()),
        ("+Fix1_MicroCapRecross", {"fix1"}),
        ("+Fix2_Stage1Fluency", {"fix2"}),
        ("+Fix3_Stage2FluencyAndCarrier", {"fix3"}),
        ("+Fix4_Stage3PullEff", {"fix4"}),
        ("F2_v3_Combined", {"fix1", "fix2", "fix3", "fix4"}),
    ]
    ablation_rows: List[Dict[str, Any]] = []

    for mc in r2_manifest:
        cid = mc["signal_id"]
        jg = r2_judg_map[cid]
        rat = jg["rating"]
        note = jg["note"]
        pl = mc["pair"]
        sym = "KQ.i@" + mc["symbol"] if not str(mc["symbol"]).startswith("KQ.i@") else mc["symbol"]
        tf = mc["tf"]
        f, m = (int(x) for x in pl.split("-"))
        side = 1 if mc["direction"] == "long" else -1
        times, o, h, l, c, pack, tick = r2_series_cache[(sym, tf)]
        j = times.index(int(mc["signal_time"]))

        evs3 = scan_f2_v3_pair(o, h, l, c, tick, pack["atr"], f, m, side, 0, pack)
        kept3 = any(int(e["j"]) == j for e in evs3)

        grps = ["anchors"] if mc["is_anchor"] else [pl, "blind_all24"]
        if (not mc["is_anchor"]) and pl in ("5-10", "10-20"):
            grps.append("blind_active2pairs")
        for gname in grps:
            r2_scoreboard[gname]["total"] += 1
            if rat in ("good", "not_good", "not_sure"):
                r2_scoreboard[gname][rat] += 1
            if kept3:
                if rat == "good":
                    r2_scoreboard[gname]["v3_kept_good"] += 1
                elif rat == "not_good":
                    r2_scoreboard[gname]["v3_kept_bad"] += 1
                elif rat == "not_sure":
                    r2_scoreboard[gname]["v3_kept_unsure"] += 1

        if rat != "good":
            r2_flagged_cards.append(
                {
                    "card_no": int(mc["card_no"]),
                    "signal_id": cid,
                    "symbol": mc["symbol"],
                    "tf": tf,
                    "pair": pl,
                    "direction": mc["direction"],
                    "dt_wall": fmt_ui_dt(int(mc["signal_time"])),
                    "rating": rat,
                    "note": note,
                    "v3_kept": bool(kept3),
                }
            )

    r2_b24 = r2_scoreboard["blind_all24"]
    r2_b24["raw_good_pct"] = round(100.0 * r2_b24["good"] / max(1, r2_b24["total"]), 1)
    r2_act = r2_scoreboard["blind_active2pairs"]
    r2_act["raw_good_pct"] = round(100.0 * r2_act["good"] / max(1, r2_act["total"]), 1)
    r2_act["v3_purity_pct"] = round(
        100.0 * r2_act["v3_kept_good"] / max(1, r2_act["v3_kept_good"] + r2_act["v3_kept_bad"] + r2_act["v3_kept_unsure"]), 1
    )

    # Single-factor ablation table on 12 Gold + Round-2 blind 24 cards
    for vname, flg in ablation_configs:
        gold_hits = 0
        for spec in r160.GOLD_12_SPECS:
            sid, exp_pl = spec["sid"], spec["pair"]
            f, m = (int(x) for x in exp_pl.split("-"))
            smp = json.loads((folder / "系统记录" / "samples" / f"{sid}.json").read_text(encoding="utf-8"))
            _, snap = sr.load_verified_snapshot(PROJECT_ROOT, folder, smp)
            bars = [b for b in (snap.get("bars") or []) if b.get("is_complete", True)]
            times = [int(b["time"]) for b in bars]
            jt = int(spec["override_jt"] if spec["override_jt"] is not None else smp["main_judgment_time"])
            idx = min(range(len(times)), key=lambda i: abs(times[i] - jt))
            side = 1 if smp["direction"] == "long" else -1
            tick_g = r160._tick_for(cost_table, str(smp.get("contract_id") or ""))
            o, h, l, c = r159._bars_to_arrays(bars)
            pack_g = r159.precompute_ma_pack(h, l, c)
            evs = _scan_f2_v3_core(o, h, l, c, tick_g, pack_g["atr"], f, m, side, 0, pack_g, enabled_fixes=flg)
            if any(int(e["j"]) == idx for e in evs):
                gold_hits += 1

        k_510 = k_1020 = k_ns = k_2035_g = k_ng = 0
        for mc in r2_manifest:
            if mc["is_anchor"]:
                continue
            rat = r2_judg_map[mc["signal_id"]]["rating"]
            pl = mc["pair"]
            sym = "KQ.i@" + mc["symbol"] if not str(mc["symbol"]).startswith("KQ.i@") else mc["symbol"]
            tf = mc["tf"]
            f, m = (int(x) for x in pl.split("-"))
            side = 1 if mc["direction"] == "long" else -1
            times, o, h, l, c, pack, tick = r2_series_cache[(sym, tf)]
            j = times.index(int(mc["signal_time"]))
            evs = _scan_f2_v3_core(o, h, l, c, tick, pack["atr"], f, m, side, 0, pack, enabled_fixes=flg)
            kept = any(int(e["j"]) == j for e in evs)
            if kept:
                if pl == "5-10" and rat == "good":
                    k_510 += 1
                elif pl == "10-20" and rat == "good":
                    k_1020 += 1
                elif rat == "not_sure":
                    k_ns += 1
                elif pl == "20-35" and rat == "good":
                    k_2035_g += 1
                elif rat == "not_good":
                    k_ng += 1

        ablation_rows.append(
            {
                "variant": vname,
                "gold_12_j0": int(gold_hits),
                "r2_5_10_good": int(k_510),
                "r2_10_20_good": int(k_1020),
                "r2_active_good_sum": int(k_510 + k_1020),
                "r2_not_sure_kept": int(k_ns),
                "r2_20_35_good": int(k_2035_g),
                "r2_not_good_kept": int(k_ng),
            }
        )

    # 4) Round-1 36-Card Regression Audit (5-10 & 10-20 + aging #03 counterexample)
    r1_manifest = json.loads(ROUND1_MANIFEST_PATH.read_text(encoding="utf-8"))
    r1_judg_map: Dict[str, Dict[str, Any]] = {}
    for line in ROUND1_JUDG_PATH.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        cid = row["card_id"]
        if cid not in r1_judg_map:
            r1_judg_map[cid] = {"rating": row.get("entry_rating"), "note": str(row.get("note") or "")}
        else:
            if row.get("entry_rating") is not None:
                r1_judg_map[cid]["rating"] = row.get("entry_rating")
            if row.get("note"):
                r1_judg_map[cid]["note"] = str(row.get("note"))

    r1_stats = {p: {"total": 0, "good": 0, "not_good": 0, "not_sure": 0, "v3_kept_good": 0, "v3_kept_bad": 0, "v3_kept_unsure": 0} for p in ("5-10", "10-20", "20-35")}
    r1_aging_anchor_kept = False
    for card in r1_manifest:
        pl = card["pair"]
        jg = r1_judg_map.get(card["signal_id"], {"rating": None, "note": ""})
        eff_rat = jg["rating"] if jg["rating"] in ("good", "not_good", "not_sure") else ("not_good" if jg["note"] else "unrated")
        if pl not in r1_stats:
            continue
        sym = "KQ.i@" + card["symbol"] if not str(card["symbol"]).startswith("KQ.i@") else card["symbol"]
        bars = r155.load_bars_strict(sym, card["tf"], CUTOFF_TS)
        times = [int(b["time"]) for b in bars]
        j = times.index(int(card["signal_time"]))
        o, h, l, c = r159._bars_to_arrays(bars)
        pack = r159.precompute_ma_pack(h, l, c)
        tick = r160._tick_for(cost_table, sym)
        f, m = (int(x) for x in pl.split("-"))
        side = 1 if card["direction"] == "long" else -1
        kept = any(int(e["j"]) == j for e in scan_f2_v3_pair(o, h, l, c, tick, pack["atr"], f, m, side, 0, pack))
        if card["is_anchor"]:
            if card["card_no"] == 3:
                r1_aging_anchor_kept = bool(kept)
            continue
        r1_stats[pl]["total"] += 1
        if eff_rat in ("good", "not_good", "not_sure"):
            r1_stats[pl][eff_rat] += 1
        if kept:
            if eff_rat == "good":
                r1_stats[pl]["v3_kept_good"] += 1
            elif eff_rat == "not_good":
                r1_stats[pl]["v3_kept_bad"] += 1
            elif eff_rat == "not_sure":
                r1_stats[pl]["v3_kept_unsure"] += 1

    r1_active_kept_good = r1_stats["5-10"]["v3_kept_good"] + r1_stats["10-20"]["v3_kept_good"]
    r1_active_kept_bad = r1_stats["5-10"]["v3_kept_bad"] + r1_stats["10-20"]["v3_kept_bad"]
    r1_active_kept_unsure = r1_stats["5-10"]["v3_kept_unsure"] + r1_stats["10-20"]["v3_kept_unsure"]

    # 5) Full STR-V2-0012 valid sample library snapshot recall across F2_v1 -> F2_v2 -> F2_v3
    all_samples = st.samples("STR-V2-0012", include_deleted=False)
    valid_samples = 0
    lib_total_bars = 0
    lib_v2_pm1 = {PAIR_LABELS[p]: 0 for p in ALL_DIAG_PAIRS}
    lib_v3_pm1 = {PAIR_LABELS[p]: 0 for p in ALL_DIAG_PAIRS}
    lib_v3_j0 = {PAIR_LABELS[p]: 0 for p in ALL_DIAG_PAIRS}
    lib_v2_active_pm1 = 0
    lib_v3_active_j0 = 0
    lib_v3_active_pm1 = 0
    lib_v3_active_shallow_pm1 = 0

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

        u2_act = u3_act_j0 = u3_act_pm1 = u3_act_shl = False
        for pair in ALL_DIAG_PAIRS:
            f, m = pair
            pl = PAIR_LABELS[pair]
            e2 = r160.scan_f2_v2_pair(o, h, l, c, tick, pack["atr"], f, m, side, 0, pack, allow_prewarm_backscan=True)
            e3 = scan_f2_v3_pair(o, h, l, c, tick, pack["atr"], f, m, side, 0, pack, allow_prewarm_backscan=True)
            if any(abs(int(e["j"]) - idx) <= 1 for e in e2):
                lib_v2_pm1[pl] += 1
                if pair in ACTIVE_PAIRS:
                    u2_act = True
            near3 = [e for e in e3 if abs(int(e["j"]) - idx) <= 1]
            if any(int(e["j"]) == idx for e in e3):
                lib_v3_j0[pl] += 1
                if pair in ACTIVE_PAIRS:
                    u3_act_j0 = True
            if near3:
                lib_v3_pm1[pl] += 1
                if pair in ACTIVE_PAIRS:
                    u3_act_pm1 = True
                    if any(bool(e["shallow_pos_vf"]) for e in near3):
                        u3_act_shl = True

        if u2_act:
            lib_v2_active_pm1 += 1
        if u3_act_j0:
            lib_v3_active_j0 += 1
        if u3_act_pm1:
            lib_v3_active_pm1 += 1
        if u3_act_shl:
            lib_v3_active_shallow_pm1 += 1

    return {
        "gold_total_samples": len(gold_rows),
        "gold_independent_events": len(unique_events),
        "gold_v1_expected_j0": int(v1_j0),
        "gold_v2_expected_j0": int(v2_j0),
        "gold_v3_expected_j0_no_prewarm": int(v3_j0_no_pw),
        "gold_v3_expected_j0_prewarm": int(v3_j0_pw),
        "gold_v3_active_11_j0": int(v3_active_j0),
        "gold_rows": gold_rows,
        "benchmarks_d2b63868_total": len(bench_rows),
        "benchmarks_d2b63868_j0": int(bench_j0),
        "benchmark_rows": bench_rows,
        "round2_review_summary": {
            "total_cards": len(r2_manifest),
            "scoreboard": r2_scoreboard,
            "flagged_cards": r2_flagged_cards,
            "ablation": ablation_rows,
        },
        "round1_regression": {
            "by_pair": r1_stats,
            "active_kept_good": int(r1_active_kept_good),
            "active_kept_bad": int(r1_active_kept_bad),
            "active_kept_unsure": int(r1_active_kept_unsure),
            "aging_anchor_03_kept": bool(r1_aging_anchor_kept),
        },
        "str_v2_0012_recall": {
            "valid_samples": int(valid_samples),
            "total_snapshot_bars_scanned": int(lib_total_bars),
            "v2_active_2pairs_pm1": int(lib_v2_active_pm1),
            "v2_active_2pairs_pm1_pct": round(100.0 * lib_v2_active_pm1 / max(1, valid_samples), 2),
            "v3_active_2pairs_j0": int(lib_v3_active_j0),
            "v3_active_2pairs_j0_pct": round(100.0 * lib_v3_active_j0 / max(1, valid_samples), 2),
            "v3_active_2pairs_pm1": int(lib_v3_active_pm1),
            "v3_active_2pairs_pm1_pct": round(100.0 * lib_v3_active_pm1 / max(1, valid_samples), 2),
            "v3_active_shallow_pm1": int(lib_v3_active_shallow_pm1),
            "v2_by_pair_pm1": lib_v2_pm1,
            "v3_by_pair_j0": lib_v3_j0,
            "v3_by_pair_pm1": lib_v3_pm1,
            "v3_by_pair_pm1_pct": {k: round(100.0 * v / max(1, valid_samples), 2) for k, v in lib_v3_pm1.items()},
        },
    }


def scan_design_universe_v3(cost_table: Dict[str, Dict[str, float]]) -> Dict[str, Any]:
    total_design_bars = 0
    bars_by_tf: Dict[str, int] = {tf: 0 for tf in TFS}
    bars_by_sym: Dict[str, int] = {s: 0 for s in sorted(ROOT_TO_NAME.keys())}

    v1_counts: Dict[str, int] = {PAIR_LABELS[p]: 0 for p in ALL_DIAG_PAIRS}
    v2_counts: Dict[str, int] = {PAIR_LABELS[p]: 0 for p in ALL_DIAG_PAIRS}
    v2_tf_counts: Dict[str, Dict[str, int]] = {tf: {PAIR_LABELS[p]: 0 for p in ALL_DIAG_PAIRS} for tf in TFS}
    all_v3_events: List[Dict[str, Any]] = []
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
                    e1 = r159.scan_f2_pair(o, h, l, c, tick, pack["atr"], f, m, side, min_j, pack)
                    e2 = r160.scan_f2_v2_pair(o, h, l, c, tick, pack["atr"], f, m, side, min_j, pack)
                    v1_counts[pl] += len(e1)
                    v2_counts[pl] += len(e2)
                    v2_tf_counts[tf][pl] += len(e2)

                    e3 = scan_f2_v3_pair(o, h, l, c, tick, pack["atr"], f, m, side, min_j, pack)
                    for e in e3:
                        j = int(e["j"])
                        rv_raw = int(river_arr[j])
                        rv_label = "WithRiver" if rv_raw == side else ("CounterRiver" if rv_raw == -side else "InsideTangle")
                        readable = bool(e["atr_ticks"] >= 6.0 and e["stop_ticks"] >= 6.0)
                        if pair in ACTIVE_PAIRS:
                            same_bar_active_pairs[(sym, tf, j, side)].append(pl)
                        all_v3_events.append(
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
                                "strategy_id": STRAT_TAGS_V3[pair],
                                "f": f,
                                "m": m,
                                "wave_ord": int(e["wave_ord"]),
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
        sub = [e for e in all_v3_events if e["pair"] == pl]
        cnt = len(sub)
        v1_c = v1_counts[pl]
        v2_c = v2_counts[pl]
        cnt_long = sum(1 for e in sub if e["side"] == 1)
        cnt_read = sum(1 for e in sub if e["readable"])
        cnt_shallow = sum(1 for e in sub if e["shallow_pos_vf"])
        cnt_w1 = sum(1 for e in sub if e["wave_ord"] == 1)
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
            "v1_count": int(v1_c),
            "v2_count": int(v2_c),
            "count": int(cnt),
            "reduction_vs_v2_pct": round(100.0 * (v2_c - cnt) / max(1, v2_c), 1),
            "reduction_vs_v1_pct": round(100.0 * (v1_c - cnt) / max(1, v1_c), 1),
            "long_count": int(cnt_long),
            "short_count": int(cnt - cnt_long),
            "per_side_rate_pct": round(100.0 * cnt / max(1, 2 * total_design_bars), 4),
            "readable_count": int(cnt_read),
            "readable_pct": round(100.0 * cnt_read / max(1, cnt), 1),
            "shallow_count": int(cnt_shallow),
            "shallow_pct": round(100.0 * cnt_shallow / max(1, cnt), 1),
            "w1_count": int(cnt_w1),
            "w1_pct": round(100.0 * cnt_w1 / max(1, cnt), 1),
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
            v2_tc = v2_tf_counts[tf][pl]
            tf_pair_matrix[tf][pl] = {
                "v2_count": int(v2_tc),
                "count": len(stf),
                "delta_vs_v2_pct": round(100.0 * (len(stf) - v2_tc) / max(1, v2_tc), 1),
                "rate_pct": round(100.0 * len(stf) / nb, 3),
                "readable": sum(1 for e in stf if e["readable"]),
                "shallow_pct": round(100.0 * sum(1 for e in stf if e["shallow_pos_vf"]) / max(1, len(stf)), 1),
            }

    combo_hist: Dict[str, int] = defaultdict(int)
    for pls in same_bar_active_pairs.values():
        key = " + ".join(sorted(set(pls), key=lambda x: int(x.split("-")[0])))
        combo_hist[key] += 1

    active_events = [e for e in all_v3_events if e["active_scope"]]
    return {
        "total_design_bars": int(total_design_bars),
        "bars_by_tf": bars_by_tf,
        "bars_by_sym": bars_by_sym,
        "pair_summary": pair_summary,
        "tf_pair_matrix": tf_pair_matrix,
        "active_same_bar_unique_events": len(same_bar_active_pairs),
        "active_same_bar_combo_hist": dict(sorted(combo_hist.items(), key=lambda kv: (-kv[1], kv[0]))),
        "active_events": active_events,
    }


def _tf_bucket(tf: str) -> str:
    if tf in ("5m", "10m", "15m"):
        return "small"
    if tf in ("30m", "60m"):
        return "mid"
    return "big"


def build_and_verify_round3_queue(
    events: List[Dict[str, Any]],
) -> Dict[str, Any]:
    ev_index: Dict[Tuple[str, str, int, int, str], Dict[str, Any]] = {
        (e["sym"], e["tf"], int(e["open_ts"]), int(e["side"]), e["pair"]): e for e in events
    }

    anchor_targets = [
        ("DCE.jm", "15m", 1795122900, 1, "5-10", "[标尺锚点·5-10] STR-V2-0012/S-0607 焦煤15m多 (d2b63868)"),
        ("DCE.p", "15m", 1765536300, -1, "10-20", "[复议对位·10-20] R2#08所指 棕榈油15m空 2025-12-12 10:45"),
    ]
    anchor_cards: List[Tuple[Dict[str, Any], str]] = []
    for sym, tf, open_ts, side, pl, role_txt in anchor_targets:
        ev = ev_index.get((sym, tf, int(open_ts), int(side), pl))
        if ev is None:
            raise RuntimeError(f"Missing Round-3 anchor in native design scan: {(sym, tf, open_ts, side, pl)}")
        anchor_cards.append((ev, role_txt))

    r1_manifest = json.loads(ROUND1_MANIFEST_PATH.read_text(encoding="utf-8"))
    r2_manifest = json.loads(ROUND2_MANIFEST_PATH.read_text(encoding="utf-8"))

    prior_all = [
        (c["symbol"].replace("KQ.i@", ""), c["tf"], int(c["signal_time"]))
        for c in (r1_manifest + r2_manifest)
    ]
    excluded_exact = set(prior_all) | {(e["sym"], e["tf"], int(e["open_ts"])) for e, _ in anchor_cards}
    excluded_buckets = {(s, tf, ts // 7200) for s, tf, ts in excluded_exact}
    r12_sig_ids = {c["signal_id"] for c in (r1_manifest + r2_manifest)}

    rng = random.Random(2026112103)
    # Quotas per plan:
    # 5-10 (10 blind): 3 弯谷W1, 3 真浅W1, 2 弯谷W2, 2 真浅W2
    # 10-20 (8 blind): 3 弯谷W1, 3 真浅W1, 1 弯谷W2, 1 真浅W2
    quotas: List[Tuple[str, bool, int, int]] = [
        ("5-10", False, 1, 3),
        ("5-10", True, 1, 3),
        ("5-10", False, 2, 2),
        ("5-10", True, 2, 2),
        ("10-20", False, 1, 3),
        ("10-20", True, 1, 3),
        ("10-20", False, 2, 1),
        ("10-20", True, 2, 1),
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

        for q_pl, q_shl, q_wo, q_n in quotas:
            if q_pl != pl:
                continue
            sub_p = [e for e in pool_all if (e["shallow_pos_vf"] == q_shl) and (e["wave_ord"] == q_wo)]
            rng.shuffle(sub_p)
            picked: List[Dict[str, Any]] = []

            # Pass 1: diversify both side, fresh TF per pair, fresh (sym, bucket), avoiding duplicate TF in cell
            # Pass 2: relax unused TF per pair, keep fresh (sym, bucket) & balanced side
            # Pass 3: relax side / (sym, bucket)
            # Pass 4: any remaining valid card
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
                    if pass_lvl <= 2 and (cand["sym"], _tf_bucket(cand["tf"])) in used_sym_tf:
                        continue
                    if pass_lvl <= 3 and any(x["sym"] == cand["sym"] and x["tf"] == cand["tf"] for x in chosen_pair):
                        continue
                    picked.append(cand)
                    excluded_buckets.add(wk)
                    excluded_exact.add((cand["sym"], cand["tf"], int(cand["open_ts"])))
                    used_sym_tf.add((cand["sym"], _tf_bucket(cand["tf"])))
                    used_tfs_by_pair[pl].add(cand["tf"])
            if len(picked) != q_n:
                raise RuntimeError(f"Expected {q_n} cards for {(pl, q_shl, q_wo)}, got {len(picked)}")
            chosen_pair.extend(picked)

        for e in chosen_pair:
            style_tag = "真浅S" if e["shallow_pos_vf"] else "弯谷S"
            role = f"F2v3·{e['pair']}·{style_tag}·W{e['wave_ord']}·{e['tf']}"
            sampled_cards.append((e, role))

        strat_counts[pl] = {
            "total": len(chosen_pair),
            "long": sum(1 for x in chosen_pair if x["side"] == 1),
            "short": sum(1 for x in chosen_pair if x["side"] == -1),
            "shallow": sum(1 for x in chosen_pair if x["shallow_pos_vf"]),
            "bent": sum(1 for x in chosen_pair if not x["shallow_pos_vf"]),
            "w1": sum(1 for x in chosen_pair if x["wave_ord"] == 1),
            "w2": sum(1 for x in chosen_pair if x["wave_ord"] == 2),
            "tfs": sorted({x["tf"] for x in chosen_pair}, key=lambda x: TFS.index(x)),
            "symbols": sorted({x["sym"] for x in chosen_pair}),
        }

    all_selected = anchor_cards + sampled_cards
    signals: List[Dict[str, Any]] = []
    manifest_rows: List[Dict[str, Any]] = []
    prior_exact_r12 = {(c["symbol"].replace("KQ.i@", ""), c["tf"], int(c["signal_time"])) for c in (r1_manifest + r2_manifest)}

    for idx, (ev, role) in enumerate(all_selected, 1):
        sym_slug = ev["sym"].replace("KQ.i@", "").replace(".", "_")
        sig_id = f"R161_{ev['strategy_id']}_{sym_slug}_{ev['tf']}_{int(ev['open_ts'])}_{ev['direction']}"
        assert sig_id not in r12_sig_ids, f"Duplicate signal_id vs R1/R2: {sig_id}"
        if idx > len(anchor_cards):
            assert (ev["sym"], ev["tf"], int(ev["open_ts"])) not in prior_exact_r12, f"Overlap with R1/R2 on {sig_id}"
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
                "wave_ord": int(ev["wave_ord"]),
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
        "note": "Run 161 Step-1 pure 2MA F2_v3(f,m) on 2 active pairs (5-10 / 10-20) round-3 visual review (2 anchors + 18 new blind cards, D-59 spoiler-free positions=[])",
        "signals": signals,
        "positions": [],
    }

    QUEUE_PATH.parent.mkdir(parents=True, exist_ok=True)
    QUEUE_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    (RUN_DIR / "workbench_queue_run161_f2v3_round3.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (RUN_DIR / "queue_manifest_round3.json").write_text(
        json.dumps(manifest_rows, ensure_ascii=False, indent=2), encoding="utf-8"
    )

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
        "overlap_with_round1_or_round2_blind": 0,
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

    print("[P1] Reconciling 12 gold, d2b63868 benchmarks, Round-2 ablation, Round-1 regression & STR-V2-0012 recall...", flush=True)
    p1_res = run_p1_reconciliation(cost_table)
    print(
        f"[P1] gold_j0(no_pw/pw)={p1_res['gold_v3_expected_j0_no_prewarm']}/{p1_res['gold_v3_expected_j0_prewarm']}/12 | "
        f"d2b63868={p1_res['benchmarks_d2b63868_j0']}/{p1_res['benchmarks_d2b63868_total']} | "
        f"r2_active_kept={p1_res['round2_review_summary']['scoreboard']['blind_active2pairs']}",
        flush=True,
    )

    print("[P2] Scanning Design_2025_2026 across 15 symbols x 9 native TFs (F2_v1 -> F2_v2 -> F2_v3, zero P&L)...", flush=True)
    p2_raw = scan_design_universe_v3(cost_table)
    events = p2_raw.pop("active_events")
    counts_str = ", ".join(f"{k}: v2={v['v2_count']}->v3={v['count']} ({v['reduction_vs_v2_pct']:+.1f}%)" for k, v in p2_raw["pair_summary"].items())
    print(f"[P2] design_bars={p2_raw['total_design_bars']} | {counts_str}", flush=True)

    print("[P3] Exporting & verifying 20 spoiler-free Round-3 cards (5-10 & 10-20) into research_queues/...", flush=True)
    p3_res = build_and_verify_round3_queue(events)
    print(f"[P3] verified {p3_res['verified_cards_loaded']}/{p3_res['total_cards']} cards in {p3_res['queue_path']}", flush=True)

    elapsed = round(time.time() - t0, 2)
    sha12 = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()[:12]

    results = {
        "run_id": 161,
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
    print(f"DONE Run 161 in {elapsed}s (sha12={sha12})", flush=True)


if __name__ == "__main__":
    main()
