#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Run 162 (explore · strictly D-59 zero-P&L visual pattern research · Option B):
Pure 2MA on active pairs (5-10 / 10-20) focuses strictly on Wave-1 (W1-only;
retiring W2 to the upcoming Step-2 3MA layer), upgrades zero-magic-number
recognizer F2_v4(f, m) to fix Round-3 state-machine & kinematic bugs
(FixA dead-cross bar, FixB Stage-1 true dual-MA expansion & anti-collision,
FixC dynamic relative deceleration ceiling & flat-bottom escape, FixD quasi-flat
SMA tail-lag turn), reconciles 14 Gold Samples (12 prior + STR-V2-0012/S-0623 +
S-0624, plus extra S-0625) + 26 shadow strategies + 3 benchmarks + 50 blind R1~R3
cards + STR-V2-0012 recall, scans Design_2025_2026 (zero P&L), and exports
20 spoiler-free Round-4 cards into `research_queues/`.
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
RUN161_DIR = (
    PROJECT_ROOT
    / "e08_backtest"
    / "runs"
    / "2026-11-21_161_两档纯2MA_5_10与10_20一二阶段双流畅度F2v3修复与第3轮研究队列看图_antigravity_explore"
)

for p in (PROJECT_ROOT, RESEARCH_UI_DIR, RUN159_DIR, RUN160_DIR, RUN161_DIR):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import run159_pure_2ma_fluency_recognizer_explore as r159  # noqa: E402
import run160_f2v2_3pairs_gold12_and_round2_queue_explore as r160  # noqa: E402
import run161_f2v3_2pairs_dual_fluency_and_round3_queue_explore as r161  # noqa: E402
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
STRAT_TAGS_V4: Dict[Tuple[int, int], str] = {p: f"F2v4_{p[0]}_{p[1]}" for p in ALL_DIAG_PAIRS}

QUEUE_ID = "run162_f2v4_2pairs_w1_round4"
QUEUE_TITLE = "Run162 两档纯2MA首波W1_F2v4第4轮看图"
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

GOLD_14_SPECS: List[Dict[str, Any]] = list(r160.GOLD_12_SPECS) + [
    {
        "sid": "S-0623",
        "pair": "10-20",
        "override_jt": None,
        "event_id": "EV-10",
        "note": "中证1000指数 120m 10-20空 (节后首根放量止跌反转 + SMA10尾滞准走平)",
    },
    {
        "sid": "S-0624",
        "pair": "10-20",
        "override_jt": None,
        "event_id": "EV-11",
        "note": "中证1000指数 2d 10-20空 (快线斜率减速84%仍>ATR/20的浅S)",
    },
]
EXTRA_SAMPLE_SPECS: List[Dict[str, Any]] = [
    {
        "sid": "S-0625",
        "pair": "10-20",
        "override_jt": None,
        "event_id": "EV-12",
        "note": "中证1000指数 120m 10-20空 (同库同期新存样本诊断对比)",
    },
]


def fmt_ui_dt(ts: int) -> str:
    return r161.fmt_ui_dt(ts)


def _scan_f2_v4_core(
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
    Universal zero-magic-number pure 2MA Wave-1 recognizer F2_v4(f, m).
    Strictly W1-only (W2 retired to Step-2 3MA layer), zero pair-specific branches,
    and zero empirical floating constants (only periods f, m, 3, integers 0/1/2, ATR).
    """
    fixes = {"fixA", "fixB", "fixC", "fixD"} if enabled_fixes is None else enabled_fixes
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

        # Pure W1-only state machine: bounded micro-undercut <= f, no subpeak overwrite, no W2 re-arm
        if g_now <= 0.0:
            if in_reg and (not fired) and saw_expand and (vm_now >= 0.0) and (-g_now < pk_g) and ((neg_g_cnt + 1) <= f):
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

        # FixA: forbid fresh dead-cross ON trigger bar; require genuine fast-MA recovery when g_now <= 0
        if ("fixA" in fixes) and (g_now <= 0.0):
            if (g_prv > 0.0) or (vf_now < aj / float(m)):
                continue

        # FixB: Stage-1 true dual-MA expansion, anti-collision, and full s1_len <= m fluency check
        vf_leg1 = float(side) * (mf[t_s1 : t_pk + 1] - mf[t_s1 - 1 : t_pk])
        vef_leg1 = float(side) * (ef[t_s1 : t_pk + 1] - ef[t_s1 - 1 : t_pk])
        vm_leg1 = float(side) * (mm[t_s1 : t_pk + 1] - mm[t_s1 - 1 : t_pk])
        jerk_r = float(f) / float(f + m)
        s1_len = t_pk - t_s1 + 1
        if "fixB" in fixes:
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
        else:
            if (s1_len <= f) and r161._has_jerk(vf_leg1, jerk_r) and r161._has_jerk(vef_leg1, jerk_r):
                continue

        # Carrier m fluency & non-flattening in Stage 2..3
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
            or (vm_now >= vm_prv and (vm_now >= vm_tpk or vem_now >= vm_tpk))
            or (vem_now >= vem_prv and (vm_now >= vm_tpk or vem_now >= vm_tpk))
        )
        if not (speed_floor and not_slowed and bar_turn_ok):
            continue

        # Stage-2 anti-sawtooth on both recent window w0 and pullback window t_val_start+1..j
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

        # FixC: Dynamic relative deceleration ceiling, shallow-S valley tolerance & flat-zone escape
        vf_pb_pre = float(side) * (mf[t_val_start + 1 : j] - mf[t_val_start : j - 1])
        if len(vf_pb_pre) == 0:
            continue
        vf_min = float(np.min(vf_pb_pre))
        vf_s1_max = (
            float(np.max(vf_leg1))
            if len(vf_leg1) > 0
            else float(side) * (float(mf[t_pk]) - float(mf[t_pk - 1]))
        )
        if "fixC" in fixes:
            vf_ceil = max(
                aj / float(m),
                min((float(f) / float(f + m)) * vf_s1_max, (float(f) / float(m)) * float(np.min(v_m_win))),
            )
            tol_v = aj / float(f + m)
        else:
            vf_ceil = aj / float(m)
            tol_v = 0.0

        if vf_min > vf_ceil:
            continue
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
            mono_dn = all(vf_pb_pre[k] <= vf_pb_pre[k - 1] + tol_v for k in range(1, t_v + 1))
            mono_up = all(vf_pb_pre[k] + tol_v >= vf_pb_pre[k - 1] for k in range(t_v + 1, len(vf_pb_pre)))
            if not (mono_dn and mono_up):
                continue

        # Stage-3 choked-MA guard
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

        # Stage-3 K-bar breakout & FixD quasi-flat SMA tail-lag inflection
        v3_now = float(side) * (float(m3[j]) - float(m3[j - 1]))
        vef_now = float(side) * (float(ef[j]) - float(ef[j - 1]))
        vef_prv = float(side) * (float(ef[j - 1]) - float(ef[j - 2]))
        k_ok = (
            (float(side) * (float(c[j]) - float(o[j])) > 0.0)
            and (float(side) * (float(c[j]) - float(mf[j])) > 0.0)
            and (float(side) * (float(c[j]) - float(mm[j])) > 0.0)
        )
        dvf = vf_now - vf_prv
        if ("fixC" in fixes) and (vf_min > 0.0):
            f_turn = (vf_now >= aj / float(f + m)) and (vf_now > vf_prv) and (vef_now > 0.0) and (v3_now > 0.0)
        else:
            std_bent = (vf_now > 0.0) and (vf_now > vf_prv) and (vef_now > 0.0) and (v3_now > 0.0)
            quasi_flat_bent = (
                ("fixD" in fixes)
                and (g_now > 0.0)
                and (vf_prv < 0.0)
                and (vf_now >= -(aj / float(f + m)))
                and (dvf >= aj / float(f + m))
                and (vef_now > vef_prv)
                and (vef_now >= aj / float(f))
                and (v3_now >= aj / float(f))
            )
            f_turn = std_bent or quasi_flat_bent
        if not (k_ok and f_turn):
            continue

        # CRITICAL: mark fired = True BEFORE checking min_j so W1-only slice parity holds cleanly
        fired = True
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


def scan_f2_v4_pair(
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
    return _scan_f2_v4_core(
        o, h, l, c, tick, atr, f, m, side, min_j, precomputed, allow_prewarm_backscan, enabled_fixes=None
    )


def _match_all_ledger_hits(
    shadow_doc: Dict[str, Any],
    sig_index_list: List[Dict[str, Any]],
    root: str,
    side: int,
    jt: int,
    native_tf: str,
    window_sec: int,
) -> Dict[str, Any]:
    direc = "long" if side == 1 else "short"
    same_bar_hits: Set[str] = set()
    scale_equiv_hits: Set[str] = set()
    cross_tf_window_hits: Set[str] = set()

    scale_tf = "240m" if native_tf == "120m" else ("4d" if native_tf == "2d" else "")
    for scope_dict in (shadow_doc.get("standalone_strategies") or {}).values():
        if not isinstance(scope_dict, dict):
            continue
        for lid, ldata in scope_dict.items():
            if not isinstance(ldata, dict):
                continue
            for bucket in ("open_positions", "closed_positions", "xch3_open_positions", "xch3_closed_positions"):
                for tr in (ldata.get(bucket) or []):
                    if not isinstance(tr, dict):
                        continue
                    tsym = str(tr.get("symbol") or tr.get("sym") or "")
                    tdir = str(tr.get("direction") or "")
                    tts = int(tr.get("signal_time") or tr.get("entry_ts") or 0)
                    if root in tsym and tdir == direc and tts:
                        tr_tf = str(tr.get("timeframe") or tr.get("micro_tf") or tr.get("pair") or "")
                        dt_s = tts - int(jt)
                        if dt_s == 0 and tr_tf.endswith(native_tf):
                            same_bar_hits.add(f"{lid}[{tr_tf}]")
                        elif dt_s == 0 and scale_tf and scale_tf in tr_tf:
                            scale_equiv_hits.add(f"{lid}[{tr_tf}]")
                        if abs(dt_s) <= window_sec:
                            cross_tf_window_hits.add(f"{lid}[{tr_tf} @ {fmt_ui_dt(tts)}]")

    run48_window: Set[str] = set()
    for sg in sig_index_list:
        if not isinstance(sg, dict):
            continue
        tsym = str(sg.get("symbol") or "")
        if root in tsym and str(sg.get("direction") or "") == direc:
            tts = int(sg.get("signal_time") or 0)
            if tts and abs(tts - int(jt)) <= window_sec:
                run48_window.add(f"{sg.get('macro_tf')}/{sg.get('micro_tf')} @ {fmt_ui_dt(tts)}")

    return {
        "same_tf_exact_hits": sorted(same_bar_hits),
        "scale_equiv_exact_hits": sorted(scale_equiv_hits),
        "cross_tf_window_hits": sorted(cross_tf_window_hits),
        "run48_window_hits": sorted(run48_window),
    }


def _dedup_related_samples(st: ui_store.Store, root: str, target_ts: int, window_sec: int = 86400) -> List[str]:
    out: List[str] = []
    for st_id in ("STR-V2-0010", "STR-V2-0012", "STR-V2-0013"):
        try:
            smps = st.samples(st_id, include_deleted=False)
        except Exception:
            continue
        for smp in smps:
            cid = str(smp.get("contract_id") or "")
            jt = smp.get("main_judgment_time") or smp.get("entry_time")
            if root in cid and jt is not None and abs(int(jt) - int(target_ts)) <= window_sec:
                out.append(f"{st_id}/{smp['id']}({smp.get('timeframe')} {fmt_ui_dt(int(jt))})")
    return sorted(out)


def run_p0_selfchecks(cost_table: Dict[str, Dict[str, float]]) -> Dict[str, Any]:
    series_5 = [
        ("KQ.i@DCE.jm", "5m"),
        ("KQ.i@GFEX.lc", "15m"),
        ("KQ.i@DCE.p", "30m"),
        ("KQ.i@SHFE.ru", "60m"),
        ("KQ.i@CZCE.SA", "120m"),
    ]
    rng = random.Random(162001)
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
                fe = scan_f2_v4_pair(o_f, h_f, l_f, c_f, tick_s, pack_f["atr"], f, m, side, 0, pack_f)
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
                    se = scan_f2_v4_pair(o_s, h_s, l_s, c_s, tick_s, pack_s["atr"], f, m, side, 0, pack_s)
                    s_set = {
                        (e["j"], e["side"], e["wave_ord"], e["shallow_pos_vf"], round(e["stop_ticks"], 6))
                        for e in se
                    }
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
                e_orig = scan_f2_v4_pair(o1, h1, l1, c1, tick_p, p1["atr"], f, m, side, 0, p1)
                e_mir = scan_f2_v4_pair(o2, h2, l2, c2, tick_p, p2["atr"], f, m, -side, 0, p2)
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
                    for e in scan_f2_v4_pair(o_m, h_m, l_m, c_m, tick_ru, p_m["atr"], f, m, side, 0, p_m)
                    if e["j"] >= mj
                ]
                e_b = scan_f2_v4_pair(o_m, h_m, l_m, c_m, tick_ru, p_m["atr"], f, m, side, mj, p_m)
                sa = {(e["j"], e["wave_ord"], e["shallow_pos_vf"], round(e["stop_ticks"], 6)) for e in e_a}
                sb = {(e["j"], e["wave_ord"], e["shallow_pos_vf"], round(e["stop_ticks"], 6)) for e in e_b}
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


def _load_judg_map(path: Path) -> Dict[str, Dict[str, Any]]:
    mp: Dict[str, Dict[str, Any]] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        rec = json.loads(line)
        cid = rec["card_id"]
        if cid not in mp:
            mp[cid] = {"rating": rec.get("entry_rating"), "note": str(rec.get("note") or "")}
        else:
            if rec.get("entry_rating") is not None:
                mp[cid]["rating"] = rec.get("entry_rating")
            if rec.get("note"):
                mp[cid]["note"] = str(rec.get("note"))
    return mp


def run_p1_reconciliation(cost_table: Dict[str, Dict[str, float]]) -> Dict[str, Any]:
    st = ui_store.Store(PROJECT_ROOT)
    folder = PROJECT_ROOT / "strategy-research-v2" / "STR-V2-0012_入场研究_S-Trend-Pullback-Resume"
    shadow_doc = json.loads(SHADOW_LEDGER_PATH.read_text(encoding="utf-8"))
    sig_raw = json.loads(SIGNALS_INDEX_PATH.read_text(encoding="utf-8"))
    sig_list = sig_raw if isinstance(sig_raw, list) else (sig_raw.get("signals") or list(sig_raw.values()))

    # 1) 14 Gold Samples (12 prior + S-0623 + S-0624) + Extra S-0625 + Shadow Strategy Matches
    gold_rows: List[Dict[str, Any]] = []
    v1_j0 = v2_j0 = v3_j0 = v4_j0_no_pw = v4_j0_pw = 0
    v4_active_j0 = 0
    unique_events = set()
    gold_cache: Dict[str, Tuple[Any, ...]] = {}

    for is_extra, spec in ([(False, s) for s in GOLD_14_SPECS] + [(True, s) for s in EXTRA_SAMPLE_SPECS]):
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

        e1 = r159.scan_f2_pair(o, h, l, c, tick, pack["atr"], f, m, side, 0, pack)
        e2 = r160.scan_f2_v2_pair(o, h, l, c, tick, pack["atr"], f, m, side, 0, pack, allow_prewarm_backscan=True)
        e3 = r161.scan_f2_v3_pair(o, h, l, c, tick, pack["atr"], f, m, side, 0, pack, allow_prewarm_backscan=True)
        e4_nopw = scan_f2_v4_pair(o, h, l, c, tick, pack["atr"], f, m, side, 0, pack, allow_prewarm_backscan=False)
        e4_pw = scan_f2_v4_pair(o, h, l, c, tick, pack["atr"], f, m, side, 0, pack, allow_prewarm_backscan=True)

        n1 = [int(e["j"] - idx) for e in e1 if abs(int(e["j"]) - idx) <= 1]
        n2 = [int(e["j"] - idx) for e in e2 if abs(int(e["j"]) - idx) <= 1]
        n3 = [int(e["j"] - idx) for e in e3 if abs(int(e["j"]) - idx) <= 1]
        n4_nopw = [int(e["j"] - idx) for e in e4_nopw if abs(int(e["j"]) - idx) <= 1]
        n4_pw = [int(e["j"] - idx) for e in e4_pw if abs(int(e["j"]) - idx) <= 1]

        best4 = min([e for e in e4_pw if abs(int(e["j"]) - idx) <= 1], key=lambda e: abs(int(e["j"]) - idx), default=None)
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
            "v1_pm1": n1,
            "v2_pm1": n2,
            "v3_pm1": n3,
            "v4_nopw_pm1": n4_nopw,
            "v4_pw_pm1": n4_pw,
            "v4_j0_both": bool((0 in n4_nopw) and (0 in n4_pw)),
            "v4_details": (
                {
                    "wave_ord": int(best4["wave_ord"]),
                    "reg_age": int(best4["reg_age"]),
                    "shallow_pos_vf": bool(best4["shallow_pos_vf"]),
                    "len_pb": int(best4["len_pb"]),
                    "stop_ticks": round(float(best4["stop_ticks"]), 1),
                    "f_s1_bell": float(best4["f_s1_bell"]),
                    "f_s2_valley": float(best4["f_s2_valley"]),
                }
                if best4 is not None
                else {}
            ),
        }
        if not is_extra:
            unique_events.add(spec["event_id"])
            if 0 in n1:
                v1_j0 += 1
            if 0 in n2:
                v2_j0 += 1
            if 0 in n3:
                v3_j0 += 1
            if 0 in n4_nopw:
                v4_j0_no_pw += 1
            if 0 in n4_pw:
                v4_j0_pw += 1
            if (f, m) in ACTIVE_PAIRS and (0 in n4_nopw) and (0 in n4_pw):
                v4_active_j0 += 1
            gold_rows.append(row_obj)
        else:
            extra_s0625_row = row_obj

    # Dedicated S-0623 & S-0624 cross-strategy (26 shadow + Run 48 + F2 evolution + sample dedup) report block
    s0623_s0624_audit: List[Dict[str, Any]] = []
    for sid, win_s in (("S-0623", 57600), ("S-0624", 259200)):
        grow = next(r for r in gold_rows if r["sample_id"].endswith(sid))
        o, h, l, c, tick, pack, f, m, side, idx = gold_cache[sid]
        e1_wide = [int(e["j"] - idx) for e in r159.scan_f2_pair(o, h, l, c, tick, pack["atr"], f, m, side, 0, pack) if abs(int(e["j"]) - idx) <= 3]
        e2_wide = [int(e["j"] - idx) for e in r160.scan_f2_v2_pair(o, h, l, c, tick, pack["atr"], f, m, side, 0, pack, True) if abs(int(e["j"]) - idx) <= 3]
        e3_wide = [int(e["j"] - idx) for e in r161.scan_f2_v3_pair(o, h, l, c, tick, pack["atr"], f, m, side, 0, pack, True) if abs(int(e["j"]) - idx) <= 3]
        e4_wide = [int(e["j"] - idx) for e in scan_f2_v4_pair(o, h, l, c, tick, pack["atr"], f, m, side, 0, pack, False) if abs(int(e["j"]) - idx) <= 3]
        ledger_hits = _match_all_ledger_hits(shadow_doc, sig_list, grow["root"], side, grow["target_ts"], grow["tf"], win_s)
        dedup_cluster = _dedup_related_samples(st, grow["root"], grow["target_ts"], 86400 if sid == "S-0623" else 259200)
        s0623_s0624_audit.append(
            {
                "sample_id": grow["sample_id"],
                "symbol": f"KQ.i@{grow['root']}",
                "tf": grow["tf"],
                "direction": grow["direction"],
                "dt_wall": grow["target_dt_wall"],
                "target_ts": grow["target_ts"],
                "f2_offsets_pm3": {"v1": e1_wide, "v2": e2_wide, "v3": e3_wide, "v4": e4_wide},
                "shadow_ledger_hits": ledger_hits,
                "dedup_cluster": dedup_cluster,
            }
        )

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
        evs4 = scan_f2_v4_pair(o, h, l, c, tick, pack["atr"], f, m, side, 0, pack)
        hit = next((e for e in evs4 if int(e["j"]) == idx), None)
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
                "v4_j0": hit is not None,
                "details": (
                    {
                        "wave_ord": int(hit["wave_ord"]),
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

    # 3) Load ALL 50 blind (5-10 / 10-20) cards from Rounds 1, 2, 3 + R3 20-card full scoreboard
    r1_manifest = json.loads(ROUND1_MANIFEST_PATH.read_text(encoding="utf-8"))
    r2_manifest = json.loads(ROUND2_MANIFEST_PATH.read_text(encoding="utf-8"))
    r3_manifest = json.loads(ROUND3_MANIFEST_PATH.read_text(encoding="utf-8"))
    r1_jmap = _load_judg_map(ROUND1_JUDG_PATH)
    r2_jmap = _load_judg_map(ROUND2_JUDG_PATH)
    r3_jmap = _load_judg_map(ROUND3_JUDG_PATH)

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

    r3_scoreboard: Dict[str, Dict[str, int]] = {}
    for grp in ("anchors", "5-10", "10-20", "W1", "W2", "blind_all18"):
        r3_scoreboard[grp] = {"total": 0, "good": 0, "not_good": 0, "not_sure": 0, "v4_kept_good": 0, "v4_kept_bad": 0, "v4_kept_unsure": 0}
    r3_flagged_or_noted: List[Dict[str, Any]] = []

    for mc in r3_manifest:
        cid = mc["signal_id"]
        jg = r3_jmap[cid]
        rat = jg["rating"]
        note = jg["note"]
        pl = mc["pair"]
        tf = mc["tf"]
        f, m = (int(x) for x in pl.split("-"))
        side = 1 if mc["direction"] == "long" else -1
        times, o, h, l, c, pack, tick = _get_series(mc["symbol"], tf)
        j = times.index(int(mc["signal_time"]))

        evs4 = scan_f2_v4_pair(o, h, l, c, tick, pack["atr"], f, m, side, 0, pack)
        kept_j0 = any(int(e["j"]) == j for e in evs4)
        offset_list = [int(e["j"] - j) for e in evs4 if abs(int(e["j"]) - j) <= 1]

        grps = ["anchors"] if mc["is_anchor"] else [pl, f"W{mc['wave_ord']}", "blind_all18"]
        for gn in grps:
            r3_scoreboard[gn]["total"] += 1
            if rat in ("good", "not_good", "not_sure"):
                r3_scoreboard[gn][rat] += 1
            if kept_j0:
                if rat == "good":
                    r3_scoreboard[gn]["v4_kept_good"] += 1
                elif rat == "not_good":
                    r3_scoreboard[gn]["v4_kept_bad"] += 1
                elif rat == "not_sure":
                    r3_scoreboard[gn]["v4_kept_unsure"] += 1

        if (not mc["is_anchor"]) and (rat != "good" or note):
            r3_flagged_or_noted.append(
                {
                    "card_no": int(mc["card_no"]),
                    "signal_id": cid,
                    "symbol": mc["symbol"],
                    "tf": tf,
                    "pair": pl,
                    "direction": mc["direction"],
                    "wave_ord": int(mc["wave_ord"]),
                    "dt_wall": fmt_ui_dt(int(mc["signal_time"])),
                    "rating": rat,
                    "note": note,
                    "v4_offsets_pm1": offset_list,
                    "v4_kept_j0": bool(kept_j0),
                }
            )

    r3_b18 = r3_scoreboard["blind_all18"]
    r3_b18["raw_good_pct"] = round(100.0 * r3_b18["good"] / max(1, r3_b18["total"]), 1)
    r3_b18["v4_purity_pct"] = round(
        100.0 * r3_b18["v4_kept_good"] / max(1, r3_b18["v4_kept_good"] + r3_b18["v4_kept_bad"] + r3_b18["v4_kept_unsure"]), 1
    )

    # Pre-cache all 50 active-pair blind cards across R1 + R2 + R3 (for per-round + cumulative ablation)
    blind50: List[Dict[str, Any]] = []
    for rnd_name, mlist, jmp in (("R1", r1_manifest, r1_jmap), ("R2", r2_manifest, r2_jmap), ("R3", r3_manifest, r3_jmap)):
        for mc in mlist:
            if mc.get("is_anchor") or mc.get("pair") not in ("5-10", "10-20"):
                continue
            cid = mc["signal_id"]
            jg = jmp.get(cid, {"rating": None, "note": ""})
            rat = jg["rating"]
            if rat not in ("good", "not_good", "not_sure"):
                continue
            pl = mc["pair"]
            f, m = (int(x) for x in pl.split("-"))
            side = 1 if mc["direction"] == "long" else -1
            times, o, h, l, c, pack, tick = _get_series(mc["symbol"], mc["tf"])
            j = times.index(int(mc["signal_time"]))
            blind50.append(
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
        ("F2_v3_Ref (Run 161)", "v3", set()),
        ("Base_W1Only", "v4", set()),
        ("+FixA_DeadCrossGuard", "v4", {"fixA"}),
        ("+FixB_Stage1DualExp", "v4", {"fixB"}),
        ("+FixC_DynamicDecel", "v4", {"fixC"}),
        ("+FixD_QuasiFlatLag", "v4", {"fixD"}),
        ("F2_v4_Combined", "v4", {"fixA", "fixB", "fixC", "fixD"}),
    ]
    ablation_rows: List[Dict[str, Any]] = []
    per_round_summary_v4: Dict[str, Dict[str, Any]] = {}

    for vname, eng, flg in ablation_configs:
        gold14_hits = 0
        for sp in GOLD_14_SPECS:
            o, h, l, c, tick, pack, f, m, side, idx = gold_cache[sp["sid"]]
            evs = (
                r161.scan_f2_v3_pair(o, h, l, c, tick, pack["atr"], f, m, side, 0, pack)
                if eng == "v3"
                else _scan_f2_v4_core(o, h, l, c, tick, pack["atr"], f, m, side, 0, pack, enabled_fixes=flg)
            )
            if any(int(e["j"]) == idx for e in evs):
                gold14_hits += 1

        by_rnd = {rn: {"good": 0, "not_good": 0, "not_sure": 0} for rn in ("R1", "R2", "R3")}
        for item in blind50:
            o, h, l, c, pack, tick = item["series"]
            evs = (
                r161.scan_f2_v3_pair(o, h, l, c, tick, pack["atr"], item["f"], item["m"], item["side"], 0, pack)
                if eng == "v3"
                else _scan_f2_v4_core(o, h, l, c, tick, pack["atr"], item["f"], item["m"], item["side"], 0, pack, enabled_fixes=flg)
            )
            if any(int(e["j"]) == item["j"] for e in evs):
                by_rnd[item["round"]][item["rating"]] += 1

        tot_g = sum(by_rnd[rn]["good"] for rn in ("R1", "R2", "R3"))
        tot_b = sum(by_rnd[rn]["not_good"] for rn in ("R1", "R2", "R3"))
        tot_u = sum(by_rnd[rn]["not_sure"] for rn in ("R1", "R2", "R3"))
        purity = round(100.0 * tot_g / max(1, tot_g + tot_b + tot_u), 1)
        ablation_rows.append(
            {
                "variant": vname,
                "gold_14_j0": int(gold14_hits),
                "r1_good": int(by_rnd["R1"]["good"]),
                "r1_bad": int(by_rnd["R1"]["not_good"]),
                "r1_unsure": int(by_rnd["R1"]["not_sure"]),
                "r2_good": int(by_rnd["R2"]["good"]),
                "r2_bad": int(by_rnd["R2"]["not_good"]),
                "r2_unsure": int(by_rnd["R2"]["not_sure"]),
                "r3_good": int(by_rnd["R3"]["good"]),
                "r3_bad": int(by_rnd["R3"]["not_good"]),
                "r3_unsure": int(by_rnd["R3"]["not_sure"]),
                "all3_good": int(tot_g),
                "all3_bad": int(tot_b),
                "all3_unsure": int(tot_u),
                "all3_purity_pct": purity,
            }
        )
        if vname == "F2_v4_Combined":
            for rn in ("R1", "R2", "R3"):
                per_round_summary_v4[rn] = dict(by_rnd[rn])
            per_round_summary_v4["ALL3"] = {"good": int(tot_g), "not_good": int(tot_b), "not_sure": int(tot_u), "purity_pct": purity}

    # Check aging anchor #03 on R1
    r1_c03 = next(c for c in r1_manifest if c["is_anchor"] and c["card_no"] == 3)
    t3, o3, h3, l3, c3, pk3, tk3 = _get_series(r1_c03["symbol"], r1_c03["tf"])
    j3 = t3.index(int(r1_c03["signal_time"]))
    f3, m3p = (int(x) for x in r1_c03["pair"].split("-"))
    r1_aging_anchor_kept = any(
        int(e["j"]) == j3 for e in scan_f2_v4_pair(o3, h3, l3, c3, tk3, pk3["atr"], f3, m3p, 1 if r1_c03["direction"] == "long" else -1, 0, pk3)
    )

    # 4) Full STR-V2-0012 valid sample library snapshot recall across F2_v2 -> F2_v3 -> F2_v4
    all_samples = st.samples("STR-V2-0012", include_deleted=False)
    valid_samples = 0
    lib_total_bars = 0
    lib_v3_pm1 = {PAIR_LABELS[p]: 0 for p in ALL_DIAG_PAIRS}
    lib_v4_pm1 = {PAIR_LABELS[p]: 0 for p in ALL_DIAG_PAIRS}
    lib_v4_j0 = {PAIR_LABELS[p]: 0 for p in ALL_DIAG_PAIRS}
    lib_v3_active_pm1 = 0
    lib_v4_active_j0 = 0
    lib_v4_active_pm1 = 0
    lib_v4_active_shallow_pm1 = 0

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

        u3_act = u4_act_j0 = u4_act_pm1 = u4_act_shl = False
        for pair in ALL_DIAG_PAIRS:
            f, m = pair
            pl = PAIR_LABELS[pair]
            e3 = r161.scan_f2_v3_pair(o, h, l, c, tick, pack["atr"], f, m, side, 0, pack, allow_prewarm_backscan=True)
            e4 = scan_f2_v4_pair(o, h, l, c, tick, pack["atr"], f, m, side, 0, pack, allow_prewarm_backscan=True)
            if any(abs(int(e["j"]) - idx) <= 1 for e in e3):
                lib_v3_pm1[pl] += 1
                if pair in ACTIVE_PAIRS:
                    u3_act = True
            near4 = [e for e in e4 if abs(int(e["j"]) - idx) <= 1]
            if any(int(e["j"]) == idx for e in e4):
                lib_v4_j0[pl] += 1
                if pair in ACTIVE_PAIRS:
                    u4_act_j0 = True
            if near4:
                lib_v4_pm1[pl] += 1
                if pair in ACTIVE_PAIRS:
                    u4_act_pm1 = True
                    if any(bool(e["shallow_pos_vf"]) for e in near4):
                        u4_act_shl = True

        if u3_act:
            lib_v3_active_pm1 += 1
        if u4_act_j0:
            lib_v4_active_j0 += 1
        if u4_act_pm1:
            lib_v4_active_pm1 += 1
        if u4_act_shl:
            lib_v4_active_shallow_pm1 += 1

    return {
        "gold_total_samples": len(gold_rows),
        "gold_independent_events": len(unique_events),
        "gold_v1_expected_j0": int(v1_j0),
        "gold_v2_expected_j0": int(v2_j0),
        "gold_v3_expected_j0": int(v3_j0),
        "gold_v4_expected_j0_no_prewarm": int(v4_j0_no_pw),
        "gold_v4_expected_j0_prewarm": int(v4_j0_pw),
        "gold_v4_active_13_j0": int(v4_active_j0),
        "gold_rows": gold_rows,
        "extra_s0625_row": extra_s0625_row,
        "s0623_s0624_audit": s0623_s0624_audit,
        "benchmarks_d2b63868_total": len(bench_rows),
        "benchmarks_d2b63868_j0": int(bench_j0),
        "benchmark_rows": bench_rows,
        "round3_review_summary": {
            "total_cards": len(r3_manifest),
            "scoreboard": r3_scoreboard,
            "flagged_or_noted_cards": r3_flagged_or_noted,
        },
        "blind50_total": len(blind50),
        "ablation_50_blind": ablation_rows,
        "cumulative_v4_blind50": per_round_summary_v4,
        "r1_aging_anchor_03_kept": bool(r1_aging_anchor_kept),
        "str_v2_0012_recall": {
            "valid_samples": int(valid_samples),
            "total_snapshot_bars_scanned": int(lib_total_bars),
            "v3_active_2pairs_pm1": int(lib_v3_active_pm1),
            "v3_active_2pairs_pm1_pct": round(100.0 * lib_v3_active_pm1 / max(1, valid_samples), 2),
            "v4_active_2pairs_j0": int(lib_v4_active_j0),
            "v4_active_2pairs_j0_pct": round(100.0 * lib_v4_active_j0 / max(1, valid_samples), 2),
            "v4_active_2pairs_pm1": int(lib_v4_active_pm1),
            "v4_active_2pairs_pm1_pct": round(100.0 * lib_v4_active_pm1 / max(1, valid_samples), 2),
            "v4_active_shallow_pm1": int(lib_v4_active_shallow_pm1),
            "v3_by_pair_pm1": lib_v3_pm1,
            "v4_by_pair_j0": lib_v4_j0,
            "v4_by_pair_pm1": lib_v4_pm1,
            "v4_by_pair_pm1_pct": {k: round(100.0 * v / max(1, valid_samples), 2) for k, v in lib_v4_pm1.items()},
        },
    }


def scan_design_universe_v4(cost_table: Dict[str, Dict[str, float]]) -> Dict[str, Any]:
    total_design_bars = 0
    bars_by_tf: Dict[str, int] = {tf: 0 for tf in TFS}
    bars_by_sym: Dict[str, int] = {s: 0 for s in sorted(ROOT_TO_NAME.keys())}

    v1_counts: Dict[str, int] = {PAIR_LABELS[p]: 0 for p in ALL_DIAG_PAIRS}
    v2_counts: Dict[str, int] = {PAIR_LABELS[p]: 0 for p in ALL_DIAG_PAIRS}
    v3_counts: Dict[str, int] = {PAIR_LABELS[p]: 0 for p in ALL_DIAG_PAIRS}
    v3_tf_counts: Dict[str, Dict[str, int]] = {tf: {PAIR_LABELS[p]: 0 for p in ALL_DIAG_PAIRS} for tf in TFS}
    all_v4_events: List[Dict[str, Any]] = []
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
                    e3 = r161.scan_f2_v3_pair(o, h, l, c, tick, pack["atr"], f, m, side, min_j, pack)
                    v1_counts[pl] += len(e1)
                    v2_counts[pl] += len(e2)
                    v3_counts[pl] += len(e3)
                    v3_tf_counts[tf][pl] += len(e3)

                    e4 = scan_f2_v4_pair(o, h, l, c, tick, pack["atr"], f, m, side, min_j, pack)
                    for e in e4:
                        j = int(e["j"])
                        rv_raw = int(river_arr[j])
                        rv_label = "WithRiver" if rv_raw == side else ("CounterRiver" if rv_raw == -side else "InsideTangle")
                        readable = bool(e["atr_ticks"] >= 6.0 and e["stop_ticks"] >= 6.0)
                        if pair in ACTIVE_PAIRS:
                            same_bar_active_pairs[(sym, tf, j, side)].append(pl)
                        all_v4_events.append(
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
                                "strategy_id": STRAT_TAGS_V4[pair],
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
        sub = [e for e in all_v4_events if e["pair"] == pl]
        cnt = len(sub)
        v1_c = v1_counts[pl]
        v2_c = v2_counts[pl]
        v3_c = v3_counts[pl]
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
            "v1_count": int(v1_c),
            "v2_count": int(v2_c),
            "v3_count": int(v3_c),
            "count": int(cnt),
            "reduction_vs_v3_pct": round(100.0 * (v3_c - cnt) / max(1, v3_c), 1),
            "reduction_vs_v1_pct": round(100.0 * (v1_c - cnt) / max(1, v1_c), 1),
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
            v3_tc = v3_tf_counts[tf][pl]
            tf_pair_matrix[tf][pl] = {
                "v3_count": int(v3_tc),
                "count": len(stf),
                "rate_pct": round(100.0 * len(stf) / nb, 3),
                "readable": sum(1 for e in stf if e["readable"]),
                "shallow_pct": round(100.0 * sum(1 for e in stf if e["shallow_pos_vf"]) / max(1, len(stf)), 1),
            }

    combo_hist: Dict[str, int] = defaultdict(int)
    for pls in same_bar_active_pairs.values():
        key = " + ".join(sorted(set(pls), key=lambda x: int(x.split("-")[0])))
        combo_hist[key] += 1

    active_events = [e for e in all_v4_events if e["active_scope"]]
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
    return r161._tf_bucket(tf)


def build_and_verify_round4_queue(events: List[Dict[str, Any]]) -> Dict[str, Any]:
    ev_index: Dict[Tuple[str, str, int, int, str], Dict[str, Any]] = {
        (e["sym"], e["tf"], int(e["open_ts"]), int(e["side"]), e["pair"]): e for e in events
    }

    anchor_targets = [
        ("CFFEX.IM", "120m", 1791446400, -1, "10-20", "[新金标锚点·10-20] STR-V2-0012/S-0623 中证1000指数 120m空 (2026-10-08 08:00)"),
        ("CFFEX.IM", "2d", 1794441600, -1, "10-20", "[新金标锚点·10-20] STR-V2-0012/S-0624 中证1000指数 2d空 (2026-11-12 00:00)"),
    ]
    anchor_cards: List[Tuple[Dict[str, Any], str]] = []
    for sym, tf, open_ts, side, pl, role_txt in anchor_targets:
        ev = ev_index.get((sym, tf, int(open_ts), int(side), pl))
        if ev is None:
            raise RuntimeError(f"Missing Round-4 anchor in native design scan: {(sym, tf, open_ts, side, pl)}")
        anchor_cards.append((ev, role_txt))

    r1_manifest = json.loads(ROUND1_MANIFEST_PATH.read_text(encoding="utf-8"))
    r2_manifest = json.loads(ROUND2_MANIFEST_PATH.read_text(encoding="utf-8"))
    r3_manifest = json.loads(ROUND3_MANIFEST_PATH.read_text(encoding="utf-8"))
    prior_cards = r1_manifest + r2_manifest + r3_manifest

    prior_all = [
        (c["symbol"].replace("KQ.i@", ""), c["tf"], int(c["signal_time"])) for c in prior_cards
    ]
    excluded_exact = set(prior_all) | {(e["sym"], e["tf"], int(e["open_ts"])) for e, _ in anchor_cards}
    excluded_buckets = {(s, tf, ts // 7200) for s, tf, ts in excluded_exact}
    prior_sig_ids = {c["signal_id"] for c in prior_cards}

    rng = random.Random(2026112104)
    # 18 fresh stratified W1 blind cards across 2 pairs:
    # 5-10 (9 blind): 5 bent + 4 shallow; 10-20 (9 blind): 4 bent + 5 shallow
    quotas: List[Tuple[str, bool, int]] = [
        ("5-10", False, 5),
        ("5-10", True, 4),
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
                raise RuntimeError(f"Expected {q_n} cards for {(pl, q_shl)}, got {len(picked)}")
            chosen_pair.extend(picked)

        for e in chosen_pair:
            style_tag = "真浅S" if e["shallow_pos_vf"] else "弯谷S"
            role = f"F2v4·{e['pair']}·{style_tag}·W1·{e['tf']}"
            sampled_cards.append((e, role))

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
    prior_exact_r123 = {
        (c["symbol"].replace("KQ.i@", ""), c["tf"], int(c["signal_time"])) for c in prior_cards
    }

    for idx, (ev, role) in enumerate(all_selected, 1):
        sym_slug = ev["sym"].replace("KQ.i@", "").replace(".", "_")
        sig_id = f"R162_{ev['strategy_id']}_{sym_slug}_{ev['tf']}_{int(ev['open_ts'])}_{ev['direction']}"
        assert sig_id not in prior_sig_ids, f"Duplicate signal_id vs R1/R2/R3: {sig_id}"
        if idx > len(anchor_cards):
            assert (ev["sym"], ev["tf"], int(ev["open_ts"])) not in prior_exact_r123, f"Overlap with R1~R3 on {sig_id}"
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
        "note": "Run 162 Option-B Wave-1-only pure 2MA F2_v4(f,m) on 2 active pairs (5-10 / 10-20) round-4 visual review (2 anchors S-0623 & S-0624 + 18 new W1 blind cards, D-59 spoiler-free positions=[])",
        "signals": signals,
        "positions": [],
    }

    QUEUE_PATH.parent.mkdir(parents=True, exist_ok=True)
    QUEUE_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    (RUN_DIR / "workbench_queue_run162_f2v4_round4.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (RUN_DIR / "queue_manifest_round4.json").write_text(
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
        "prior_rounds_total_cards": len(prior_cards),
        "overlap_with_round1_to_round3_blind": 0,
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

    print("[P1] Reconciling 14 Gold (+S-0623/S-0624/S-0625 + 26 shadow ledger), Round-3 review, 50 blind R1~R3 ablation & library recall...", flush=True)
    p1_res = run_p1_reconciliation(cost_table)
    print(
        f"[P1] gold14_j0(no_pw/pw)={p1_res['gold_v4_expected_j0_no_prewarm']}/{p1_res['gold_v4_expected_j0_prewarm']}/14 | "
        f"d2b63868={p1_res['benchmarks_d2b63868_j0']}/{p1_res['benchmarks_d2b63868_total']} | "
        f"all3_blind50_v4={p1_res['cumulative_v4_blind50']['ALL3']}",
        flush=True,
    )

    print("[P2] Scanning Design_2025_2026 across 15 symbols x 9 native TFs (F2_v1 -> F2_v2 -> F2_v3 -> F2_v4, zero P&L)...", flush=True)
    p2_raw = scan_design_universe_v4(cost_table)
    events = p2_raw.pop("active_events")
    counts_str = ", ".join(
        f"{k}: v3={v['v3_count']}->v4={v['count']} ({-v['reduction_vs_v3_pct']:+.1f}%)"
        for k, v in p2_raw["pair_summary"].items()
    )
    print(f"[P2] design_bars={p2_raw['total_design_bars']} | {counts_str}", flush=True)

    print("[P3] Exporting & verifying 20 spoiler-free Round-4 cards (5-10 & 10-20 W1-only) into research_queues/...", flush=True)
    p3_res = build_and_verify_round4_queue(events)
    print(f"[P3] verified {p3_res['verified_cards_loaded']}/{p3_res['total_cards']} cards in {p3_res['queue_path']}", flush=True)

    elapsed = round(time.time() - t0, 2)
    sha12 = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()[:12]

    results = {
        "run_id": 162,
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
    print(f"DONE Run 162 in {elapsed}s (sha12={sha12})", flush=True)


if __name__ == "__main__":
    main()
