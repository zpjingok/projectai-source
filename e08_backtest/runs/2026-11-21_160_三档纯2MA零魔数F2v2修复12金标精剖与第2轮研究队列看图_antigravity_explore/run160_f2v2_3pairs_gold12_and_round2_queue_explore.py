#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Run 160 (explore · strictly D-59 zero-P&L visual pattern research):
Narrow scope to 3 pure-2MA pairs (5-10 / 10-20 / 20-35), upgrade zero-magic-number
operator to F2_v2(f, m), verify P0 causal/mirror/min_j/2d/core_v1 invariance,
reconcile 12 ZPJ gold samples + Round-1 36-card judgments + 26 existing shadow strategies
+ library extra 20-35 samples + STR-V2-0012 3-pair recall, scan Design_2025_2026 (zero P&L),
and export 27 spoiler-free Round-2 cards into `research_queues/`.
"""
from __future__ import annotations

import datetime as dt
import glob
import hashlib
import json
import random
import re
import subprocess
import sys
import time
import warnings
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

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
RUN154_DIR = (
    PROJECT_ROOT
    / "e08_backtest"
    / "runs"
    / "2026-11-19_154_焦煤15m_SB1精剖复刻与首回10_20走廊分背景跨周期及离场单变量回测_antigravity_explore"
)
RUN155_DIR = (
    PROJECT_ROOT
    / "e08_backtest"
    / "runs"
    / "2026-11-19_155_ZC510叠加大河与v4平行轨道跨周期过滤单变量交互消融回测_antigravity_explore"
)

for p in (PROJECT_ROOT, RESEARCH_UI_DIR, RUN159_DIR, RUN154_DIR, RUN155_DIR):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import run159_pure_2ma_fluency_recognizer_explore as r159  # noqa: E402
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
ROOT_TO_SECTOR = r159.ROOT_TO_SECTOR

PAIRS_3: Tuple[Tuple[int, int], ...] = ((5, 10), (10, 20), (20, 35))
PAIR_LABELS_3: Dict[Tuple[int, int], str] = {p: f"{p[0]}-{p[1]}" for p in PAIRS_3}
STRAT_TAGS_V2: Dict[Tuple[int, int], str] = {p: f"F2v2_{p[0]}_{p[1]}" for p in PAIRS_3}

QUEUE_ID = "run160_f2v2_3pairs_round2"
QUEUE_TITLE = "Run160 三档纯2MA_F2v2第2轮看图"
QUEUE_PATH = (
    PROJECT_ROOT
    / "strategy-research-v2"
    / "MR-模型复盘"
    / "research_queues"
    / f"{QUEUE_ID}.json"
)
ROUND1_JUDG_PATH = (
    PROJECT_ROOT
    / "strategy-research-v2"
    / "MR-模型复盘"
    / "research_queues"
    / "run159_f2_pure_2ma_round1.judgments.jsonl"
)
ROUND1_MANIFEST_PATH = RUN159_DIR / "queue_manifest.json"
SHADOW_LEDGER_PATH = PROJECT_ROOT / "live_monitor" / "state" / "shadow_strategy_ledgers.json"
TZ_SH = dt.timezone(dt.timedelta(hours=8))

GOLD_12_SPECS: Tuple[Dict[str, Any], ...] = (
    {"sid": "S-0607", "pair": "5-10", "event_id": "EV-1_DCE_jm_15m_long", "override_jt": None, "note": "焦煤15m多·河内成弧"},
    {"sid": "S-0585", "pair": "5-10", "event_id": "EV-2_GFEX_lc_20251022_long", "override_jt": None, "note": "碳酸锂s120m多·同波映射1"},
    {"sid": "S-0613", "pair": "5-10", "event_id": "EV-3_OILUSD_5m_short", "override_jt": None, "note": "MT4原油5m空·弯谷"},
    {"sid": "S-0606", "pair": "5-10", "event_id": "EV-4_SHFE_sn_s120m_short", "override_jt": 1794949200, "note": "沪锡s120m空·JSON无J字段·11-18 05:00 CST"},
    {"sid": "S-0609", "pair": "5-10", "event_id": "EV-5_CZCE_SH_15m_short", "override_jt": None, "note": "烧碱15m空·浅S"},
    {"sid": "S-0600", "pair": "5-10", "event_id": "EV-6_SHFE_sp_20261119_long", "override_jt": None, "note": "纸浆5m多·贴线微穿"},
    {"sid": "S-0584", "pair": "10-20", "event_id": "EV-2_GFEX_lc_20251022_long", "override_jt": None, "note": "碳酸锂s60m多·同波映射2"},
    {"sid": "S-0622", "pair": "10-20", "event_id": "EV-6_SHFE_sp_20261119_long", "override_jt": None, "note": "纸浆3m多·微穿20+双0跳"},
    {"sid": "S-0476", "pair": "10-20", "event_id": "EV-7_CZCE_SH_20260521_short", "override_jt": 1779321600, "note": "烧碱701 2d空·同波映射A"},
    {"sid": "S-0475", "pair": "10-20", "event_id": "EV-7_CZCE_SH_20260521_short", "override_jt": None, "note": "烧碱指数2d空·次微谷同波映射B"},
    {"sid": "S-0479", "pair": "10-20", "event_id": "EV-8_OILUSD_240m_short", "override_jt": None, "note": "MT4原油240m空·浅S"},
    {"sid": "S-0086", "pair": "20-35", "event_id": "EV-9_CZCE_SA_120m_long", "override_jt": None, "note": "纯碱SA701 120m多·纯20-35标杆"},
)

EXTRA_20_35_SPECS: Tuple[Dict[str, Any], ...] = (
    {"sid": "S-0599", "override_jt": None, "note": "碳酸锂s30m多·与S-0585/0584同波三周期映射"},
    {"sid": "S-0603", "override_jt": None, "note": "烧碱SH701 1d空·MA20-35明确组别"},
    {"sid": "S-0068", "override_jt": None, "note": "纯碱SA701 1d空·MA20-35"},
    {"sid": "S-0144", "override_jt": None, "note": "菜油OI701 1d多·MA20-35"},
    {"sid": "S-0245", "override_jt": None, "note": "沪锡指数1d多·MA20-35"},
    {"sid": "S-0274", "override_jt": None, "note": "纯碱指数60m空·MA20-35"},
    {"sid": "S-0374", "override_jt": None, "note": "碳酸锂指数30m多·MA20-35"},
)


def _tick_for(cost_table: Dict[str, Dict[str, float]], sym: str) -> float:
    raw = str(sym or "").replace("tianqin:", "").replace("mt4:", "").replace("KQ.i@", "").strip()
    m_del = re.match(r"^([A-Z]+\.[A-Za-z]+)\d+$", raw)
    if m_del:
        root_code = m_del.group(1)
        if root_code in cost_table:
            return float(cost_table[root_code]["tick"])
    if raw == "OILUSD":
        return 0.01
    return r159._tick_for(cost_table, sym)


def _norm_root(contract_id: str) -> str:
    raw = str(contract_id or "").replace("tianqin:", "").replace("mt4:", "").replace("KQ.i@", "").strip()
    m_del = re.match(r"^([A-Z]+\.[A-Za-z]+)\d+$", raw)
    return m_del.group(1) if m_del else raw


def scan_f2_v2_pair(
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
    """
    Universal zero-magic-number pure 2MA Archetype-1 recognizer F2_v2(f, m).
    Strictly zero pair-specific branches and zero empirical floating constants.
    """
    n = len(c)
    if n <= max(m + 2, f + 3):
        return []

    if precomputed is not None:
        mf = precomputed["sma"][f]
        mm = precomputed["sma"][m]
        m3 = precomputed["sma"][3]
        em = precomputed["ema"][m]
    else:
        mf = r159.compute_sma(c, f)
        mm = r159.compute_sma(c, m)
        m3 = r159.compute_sma(c, 3)
        em = r159.compute_ema(c, m)

    out: List[Dict[str, Any]] = []
    in_reg = False
    t_cross = -1
    t_s1 = -1
    t_pk = -1
    t_val_start = -1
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

        if g_now <= 0.0:
            if in_reg and (not fired) and saw_expand and (vm_now >= 0.0) and (-g_now < pk_g):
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
                t_val_start = j
                pk_g = g_now
                pb_ext = ext_j
                saw_shrink = False
                fired = False
                wave_ord = 0
                continue

            if not fired:
                if g_now > pk_g:
                    if g_now > g_prv:
                        saw_expand = True
                    t_pk = j
                    t_val_start = j
                    pk_g = g_now
                    pb_ext = ext_j
                    saw_shrink = False
                else:
                    pb_ext = min(pb_ext, ext_j) if side == 1 else max(pb_ext, ext_j)
                    if g_now < g_prv:
                        saw_shrink = True
            else:
                if g_now > g_prv:
                    t_s1 = j - 1
                    t_pk = j
                    t_val_start = j
                    pk_g = max(pk_g, g_now)
                    pb_ext = ext_j
                    saw_expand = True
                    saw_shrink = False
                    fired = False
                elif (g_now < g_prv) and (vf_now < vf_prv) and (vf_prv > 0.0):
                    # Sub-valley continuation inside the same Stage-1 expansion: keep pk_g/t_pk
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

        aj = float(atr[j]) if (j < len(atr) and np.isfinite(atr[j]) and atr[j] > 0.0) else float(tick)

        # Stage-1 genuine separation above natural pair period ratio (f / m) * ATR
        if pk_g <= (float(f) / float(m)) * aj:
            continue

        # Carrier m fluency & non-flattening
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
            # W2 / mid-age zone requires carrier non-slowing on both slopes or strong slope
            w2_strict = (vm_now >= vm_tpk and vem_now >= vem_tpk) or (
                vm_now >= (float(f) / float(m)) * aj and vem_now >= (float(f) / (2.0 * float(m))) * aj
            )
            if not w2_strict:
                continue
        bar_turn_ok = (
            (vm_now >= vm_prv and vem_now >= vem_prv)
            or (vm_now >= vm_prv and (vm_now >= vm_tpk or vem_now >= vem_tpk))
            or (vem_now >= vem_prv and (vm_now >= vm_tpk or vem_now >= vem_tpk))
        )
        if not (speed_floor and not_slowed and bar_turn_ok):
            continue

        # Stage-2 anti-sawtooth, true S-waist slowdown, and unimodal shallow valley
        w0 = max(t_s1, j - f + 1)
        if w0 < 1:
            continue
        v_f_win = float(side) * (mf[w0 : j + 1] - mf[w0 - 1 : j])
        sgn = [1 if x > 0.0 else -1 for x in v_f_win if x != 0.0]
        flips = sum(1 for u in range(1, len(sgn)) if sgn[u] != sgn[u - 1])
        if flips > 2:
            continue

        vf_pb_pre = float(side) * (mf[t_val_start + 1 : j] - mf[t_val_start : j - 1])
        if len(vf_pb_pre) == 0:
            continue
        vf_min = float(np.min(vf_pb_pre))
        if vf_min > aj / float(m):
            continue
        if vf_min > 0.0 and len(vf_pb_pre) >= 2:
            t_v = int(np.argmin(vf_pb_pre))
            mono_dn = all(vf_pb_pre[k] <= vf_pb_pre[k - 1] for k in range(1, t_v + 1))
            mono_up = all(vf_pb_pre[k] >= vf_pb_pre[k - 1] for k in range(t_v + 1, len(vf_pb_pre)))
            if not (mono_dn and mono_up):
                continue

        # Stage-3 trigger bar confirmation: directional K closing beyond both lines + fast MA inflection
        v3_now = float(side) * (float(m3[j]) - float(m3[j - 1]))
        k_ok = (
            (float(side) * (float(c[j]) - float(o[j])) > 0.0)
            and (float(side) * (float(c[j]) - float(mf[j])) > 0.0)
            and (float(side) * (float(c[j]) - float(mm[j])) > 0.0)
        )
        f_inflect = (vf_now > 0.0) and (vf_now > vf_prv) and (v3_now > 0.0)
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
                "pb_ext": float(pb_ext),
                "sl_price": float(sl_price),
                "stop_dist": float(stop_dist),
                "stop_ticks": float(stop_dist / float(tick)),
                "stop_atr": float(stop_dist / aj),
                "atr_ticks": float(aj / float(tick)),
            }
        )
    return out


def run_p0_selfchecks(cost_table: Dict[str, Dict[str, float]]) -> Dict[str, Any]:
    # 1) 30-point causal truncation check on KQ.i@DCE.jm 15m across 3 pairs x long/short
    trunc_bars = r155.load_bars_strict("KQ.i@DCE.jm", "15m", CUTOFF_TS)
    tick_jm = _tick_for(cost_table, "KQ.i@DCE.jm")
    o_full, h_full, l_full, c_full = r159._bars_to_arrays(trunc_bars)
    pack_full = r159.precompute_ma_pack(h_full, l_full, c_full)

    n_full = len(trunc_bars)
    rng = random.Random(160001)
    cut_points = sorted(rng.sample(range(max(200, n_full - 1800), n_full - 20), 30))
    trunc_diffs = 0
    trunc_total_sigs = 0

    full_maps: Dict[Tuple[int, int, int], set] = {}
    for f, m in PAIRS_3:
        for side in (1, -1):
            full_evs = scan_f2_v2_pair(o_full, h_full, l_full, c_full, tick_jm, pack_full["atr"], f, m, side, 0, pack_full)
            full_maps[(f, m, side)] = {(e["j"], e["side"], e["wave_ord"], e["shallow_pos_vf"], round(e["stop_ticks"], 6)) for e in full_evs}

    for cp in cut_points:
        sub = trunc_bars[: cp + 1]
        o_s, h_s, l_s, c_s = r159._bars_to_arrays(sub)
        pack_s = r159.precompute_ma_pack(h_s, l_s, c_s)
        for f, m in PAIRS_3:
            for side in (1, -1):
                sub_evs = scan_f2_v2_pair(o_s, h_s, l_s, c_s, tick_jm, pack_s["atr"], f, m, side, 0, pack_s)
                sub_set = {(e["j"], e["side"], e["wave_ord"], e["shallow_pos_vf"], round(e["stop_ticks"], 6)) for e in sub_evs}
                exp_set = {x for x in full_maps[(f, m, side)] if x[0] <= cp}
                if sub_set != exp_set:
                    trunc_diffs += abs(len(sub_set ^ exp_set))
                trunc_total_sigs += len(sub_set)

    # 2) All 9 timeframes price-mirror symmetry check (-bars flips long <-> short identically)
    mirror_diffs = 0
    mirror_checked = 0
    mirror_per_tf: Dict[str, int] = {}
    for tf in TFS:
        bars_tf = r155.load_bars_strict("KQ.i@DCE.p", tf, CUTOFF_TS)
        tick_p = _tick_for(cost_table, "KQ.i@DCE.p")
        mbars_tf = r155._mirror_bars_preserve(bars_tf)
        o1, h1, l1, c1 = r159._bars_to_arrays(bars_tf)
        o2, h2, l2, c2 = r159._bars_to_arrays(mbars_tf)
        p1 = r159.precompute_ma_pack(h1, l1, c1)
        p2 = r159.precompute_ma_pack(h2, l2, c2)
        tf_diff = 0
        for f, m in PAIRS_3:
            for side in (1, -1):
                e_orig = scan_f2_v2_pair(o1, h1, l1, c1, tick_p, p1["atr"], f, m, side, 0, p1)
                e_mir = scan_f2_v2_pair(o2, h2, l2, c2, tick_p, p2["atr"], f, m, -side, 0, p2)
                s_orig = {(e["j"], e["wave_ord"], e["len_pb"], e["flips"], e["shallow_pos_vf"], round(e["stop_ticks"], 6)) for e in e_orig}
                s_mir = {(e["j"], e["wave_ord"], e["len_pb"], e["flips"], e["shallow_pos_vf"], round(e["stop_ticks"], 6)) for e in e_mir}
                if s_orig != s_mir:
                    tf_diff += len(s_orig ^ s_mir)
                mirror_checked += len(s_orig)
        mirror_diffs += tf_diff
        mirror_per_tf[tf] = tf_diff

    # 3) min_j slicing parity on KQ.i@SHFE.ru 5m & 120m across all 3 pairs
    min_j_diffs = 0
    for tf in ("5m", "120m"):
        bars_mj = r155.load_bars_strict("KQ.i@SHFE.ru", tf, CUTOFF_TS)
        tick_ru = _tick_for(cost_table, "KQ.i@SHFE.ru")
        times_c = np.array([r155.bar_close_ts_strict(b, tf) for b in bars_mj], dtype=np.int64)
        mj = r155._first_design_idx_strict(times_c)
        o_m, h_m, l_m, c_m = r159._bars_to_arrays(bars_mj)
        p_m = r159.precompute_ma_pack(h_m, l_m, c_m)
        for f, m in PAIRS_3:
            for side in (1, -1):
                e_a = [e for e in scan_f2_v2_pair(o_m, h_m, l_m, c_m, tick_ru, p_m["atr"], f, m, side, 0, p_m) if e["j"] >= mj]
                e_b = scan_f2_v2_pair(o_m, h_m, l_m, c_m, tick_ru, p_m["atr"], f, m, side, mj, p_m)
                sa = {(e["j"], e["wave_ord"], e["shallow_pos_vf"], round(e["stop_ticks"], 6)) for e in e_a}
                sb = {(e["j"], e["wave_ord"], e["shallow_pos_vf"], round(e["stop_ticks"], 6)) for e in e_b}
                min_j_diffs += len(sa ^ sb)

    # 4) 2d unclosed bar leakage check across all 15 symbols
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


def _match_shadow_strategies_at(shadow_doc: Dict[str, Any], root: str, tf_raw: str, side: int, jt: int) -> List[str]:
    tf_norm = tf_raw.lstrip("s")
    direc = "long" if side == 1 else "short"
    hits: set[str] = set()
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
                    tts = tr.get("signal_time") or tr.get("entry_ts") or 0
                    if root in tsym and tdir == direc and tts and abs(int(tts) - int(jt)) <= 14400:
                        tr_tf = str(tr.get("timeframe") or tr.get("micro_tf") or tr.get("pair") or "")
                        hits.add(f"{lid}({tr_tf}, dt={int(tts)-int(jt):+d}s)" if tr_tf else lid)
    return sorted(hits)


def run_p1_reconciliation(cost_table: Dict[str, Dict[str, float]]) -> Dict[str, Any]:
    st = ui_store.Store(PROJECT_ROOT)
    folder = PROJECT_ROOT / "strategy-research-v2" / "STR-V2-0012_入场研究_S-Trend-Pullback-Resume"
    shadow_doc = json.loads(SHADOW_LEDGER_PATH.read_text(encoding="utf-8"))

    # 1) 12 ZPJ Gold Samples (exact anatomy, F2_v1 vs F2_v2, D-55 dedup, shadow coverage)
    gold_rows: List[Dict[str, Any]] = []
    v1_j0 = v1_pm1 = v2_j0 = v2_pm1 = 0
    unique_events = set()
    for spec in GOLD_12_SPECS:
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
        tick = _tick_for(cost_table, sym_cid)
        o, h, l, c = r159._bars_to_arrays(bars)
        pack = r159.precompute_ma_pack(h, l, c)

        v1_hits: Dict[str, List[int]] = {}
        v2_hits: Dict[str, List[int]] = {}
        v2_best_det: Dict[str, Any] = {}
        for p in PAIRS_3:
            pf, pm = p
            pl = PAIR_LABELS_3[p]
            e1 = r159.scan_f2_pair(o, h, l, c, tick, pack["atr"], pf, pm, side, 0, pack)
            n1 = [int(e["j"] - idx) for e in e1 if abs(int(e["j"]) - idx) <= 1]
            if n1:
                v1_hits[pl] = n1
            e2 = scan_f2_v2_pair(o, h, l, c, tick, pack["atr"], pf, pm, side, 0, pack, allow_prewarm_backscan=True)
            n2 = [int(e["j"] - idx) for e in e2 if abs(int(e["j"]) - idx) <= 1]
            if n2:
                v2_hits[pl] = n2
                best = min([e for e in e2 if abs(int(e["j"]) - idx) <= 1], key=lambda e: abs(int(e["j"]) - idx))
                v2_best_det[pl] = {
                    "offset": int(best["j"] - idx),
                    "wave_ord": int(best["wave_ord"]),
                    "reg_age": int(best["reg_age"]),
                    "shallow_pos_vf": bool(best["shallow_pos_vf"]),
                    "len_pb": int(best["len_pb"]),
                    "stop_ticks": round(float(best["stop_ticks"]), 2),
                }

        if 0 in v1_hits.get(exp_pl, []):
            v1_j0 += 1
        if v1_hits.get(exp_pl):
            v1_pm1 += 1
        if 0 in v2_hits.get(exp_pl, []):
            v2_j0 += 1
        if v2_hits.get(exp_pl):
            v2_pm1 += 1

        root = _norm_root(sym_cid)
        unique_events.add(spec["event_id"])
        shadow_hits = _match_shadow_strategies_at(shadow_doc, root, tf, side, int(times[idx]))
        gold_rows.append(
            {
                "sample_id": f"STR-V2-0012/{sid}",
                "expected_pair": exp_pl,
                "contract_id": sym_cid,
                "root": root,
                "tf": tf,
                "direction": smp["direction"],
                "target_ts": int(times[idx]),
                "target_dt": dt.datetime.fromtimestamp(int(times[idx]), TZ_SH).strftime("%Y-%m-%d %H:%M"),
                "event_id": spec["event_id"],
                "note": spec["note"],
                "v1_hits_pm1": v1_hits,
                "v2_hits_pm1": v2_hits,
                "v2_details": v2_best_det,
                "v1_expected_j0": 0 in v1_hits.get(exp_pl, []),
                "v2_expected_j0": 0 in v2_hits.get(exp_pl, []),
                "v2_expected_pm1": len(v2_hits.get(exp_pl, [])) > 0,
                "rescued_from_v1": (len(v1_hits.get(exp_pl, [])) == 0) and (len(v2_hits.get(exp_pl, [])) > 0),
                "shadow_hits": shadow_hits,
            }
        )

    # 2) Library Extra Pure 20-35 Samples Check
    extra_20_35_rows: List[Dict[str, Any]] = []
    extra_hits_20_35 = 0
    for spec in EXTRA_20_35_SPECS:
        sid = spec["sid"]
        smp = json.loads((folder / "系统记录" / "samples" / f"{sid}.json").read_text(encoding="utf-8"))
        _, snap = sr.load_verified_snapshot(PROJECT_ROOT, folder, smp)
        bars = [b for b in (snap.get("bars") or []) if b.get("is_complete", True)]
        times = [int(b["time"]) for b in bars]
        jt = smp.get("main_judgment_time") or smp.get("decision_time")
        if jt is None:
            pb_ends = [s.get("end_time") for s in (smp.get("ma_segments") or []) if s.get("end_time")]
            jt = pb_ends[0]
        idx = min(range(len(times)), key=lambda i: abs(times[i] - int(jt)))
        side = 1 if smp["direction"] == "long" else -1
        tick = _tick_for(cost_table, str(smp.get("contract_id") or ""))
        o, h, l, c = r159._bars_to_arrays(bars)
        pack = r159.precompute_ma_pack(h, l, c)
        evs = scan_f2_v2_pair(o, h, l, c, tick, pack["atr"], 20, 35, side, 0, pack, allow_prewarm_backscan=True)
        near = [int(e["j"] - idx) for e in evs if abs(int(e["j"]) - idx) <= 1]
        if near:
            extra_hits_20_35 += 1
        extra_20_35_rows.append(
            {
                "sample_id": f"STR-V2-0012/{sid}",
                "contract_id": smp.get("contract_id"),
                "tf": smp.get("timeframe"),
                "direction": smp.get("direction"),
                "target_dt": dt.datetime.fromtimestamp(int(times[idx]), TZ_SH).strftime("%Y-%m-%d %H:%M"),
                "note": spec["note"],
                "v2_20_35_hits_pm1": near,
            }
        )

    # 3) Round-1 36-Card Judgment Audit & F2_v2 Ablation Comparison
    r1_manifest = json.loads(ROUND1_MANIFEST_PATH.read_text(encoding="utf-8"))
    judg_map: Dict[str, Dict[str, Any]] = {}
    for line in ROUND1_JUDG_PATH.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        cid = row["card_id"]
        if cid not in judg_map:
            judg_map[cid] = {"rating": row.get("entry_rating"), "note": str(row.get("note") or "")}
        else:
            if row.get("entry_rating") is not None:
                judg_map[cid]["rating"] = row.get("entry_rating")
            if row.get("note"):
                judg_map[cid]["note"] = str(row.get("note"))

    r1_pair_stats: Dict[str, Dict[str, int]] = defaultdict(
        lambda: {"total": 0, "good": 0, "not_good": 0, "not_sure": 0, "v2_kept_good": 0, "v2_kept_bad": 0, "v2_kept_unsure": 0}
    )
    r1_card_rows: List[Dict[str, Any]] = []
    for card in r1_manifest:
        pl = card["pair"]
        jg = judg_map.get(card["signal_id"], {"rating": None, "note": ""})
        rat_raw = jg["rating"]
        note = jg["note"]
        # Effective polarity: note_only "ma10 不好看" (#06) treated as not_good in ablation summary
        eff_rat = rat_raw if rat_raw in ("good", "not_good", "not_sure") else ("not_good" if note else "unrated")

        grp_key = "anchors" if card["is_anchor"] else pl
        r1_pair_stats[grp_key]["total"] += 1
        if eff_rat in ("good", "not_good", "not_sure"):
            r1_pair_stats[grp_key][eff_rat] += 1

        v2_kept = False
        if pl in ("5-10", "10-20", "20-35"):
            f, m = (int(x) for x in pl.split("-"))
            sym = "KQ.i@" + card["symbol"] if not str(card["symbol"]).startswith("KQ.i@") else card["symbol"]
            bars = r155.load_bars_strict(sym, card["tf"], CUTOFF_TS)
            times = [int(b["time"]) for b in bars]
            j = times.index(int(card["signal_time"]))
            o, h, l, c = r159._bars_to_arrays(bars)
            tick = _tick_for(cost_table, sym)
            side = 1 if card["direction"] == "long" else -1
            evs = scan_f2_v2_pair(o, h, l, c, tick, r159.compute_atr14(h, l, c, 14), f, m, side, 0)
            v2_kept = any(int(e["j"]) == j for e in evs)
            if v2_kept:
                if eff_rat == "good":
                    r1_pair_stats[grp_key]["v2_kept_good"] += 1
                elif eff_rat == "not_good":
                    r1_pair_stats[grp_key]["v2_kept_bad"] += 1
                elif eff_rat == "not_sure":
                    r1_pair_stats[grp_key]["v2_kept_unsure"] += 1

        r1_card_rows.append(
            {
                "card_no": int(card["card_no"]),
                "signal_id": card["signal_id"],
                "is_anchor": bool(card["is_anchor"]),
                "pair": pl,
                "symbol": card["symbol"],
                "tf": card["tf"],
                "direction": card["direction"],
                "wave_ord": int(card["wave_ord"]),
                "shallow_pos_vf": bool(card["shallow_pos_vf"]),
                "rating": rat_raw,
                "effective_rating": eff_rat,
                "note": note,
                "v2_kept": bool(v2_kept),
            }
        )

    # Summary counts across first 3 blind tiers (24 cards)
    blind3_good = sum(r1_pair_stats[p]["good"] for p in ("5-10", "10-20", "20-35"))
    blind3_bad = sum(r1_pair_stats[p]["not_good"] for p in ("5-10", "10-20", "20-35"))
    blind3_unsure = sum(r1_pair_stats[p]["not_sure"] for p in ("5-10", "10-20", "20-35"))
    blind3_kept_good = sum(r1_pair_stats[p]["v2_kept_good"] for p in ("5-10", "10-20", "20-35"))
    blind3_kept_bad = sum(r1_pair_stats[p]["v2_kept_bad"] for p in ("5-10", "10-20", "20-35"))
    blind3_kept_unsure = sum(r1_pair_stats[p]["v2_kept_unsure"] for p in ("5-10", "10-20", "20-35"))

    # 4) Full STR-V2-0012 valid sample library snapshot recall across 3 pairs (F2_v1 vs F2_v2)
    all_samples = st.samples("STR-V2-0012", include_deleted=False)
    valid_samples = 0
    skipped_samples = 0
    lib_total_bars = 0
    lib_v1_pm1 = {PAIR_LABELS_3[p]: 0 for p in PAIRS_3}
    lib_v2_pm1 = {PAIR_LABELS_3[p]: 0 for p in PAIRS_3}
    lib_v2_j0 = {PAIR_LABELS_3[p]: 0 for p in PAIRS_3}
    lib_v1_union_pm1 = 0
    lib_v2_union_j0 = 0
    lib_v2_union_pm1 = 0
    lib_v2_shallow_pm1 = 0

    snap_cache: Dict[str, Any] = {}
    for smp in all_samples:
        direction = str(smp.get("direction") or "").lower()
        t0 = smp.get("main_judgment_time")
        sp = smp.get("snapshot_path")
        if direction not in ("long", "short") or t0 is None or not sp:
            skipped_samples += 1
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
            skipped_samples += 1
            continue
        bars, times, o, h, l, c, pack = snap_entry
        if len(bars) < 70 or pack is None:
            skipped_samples += 1
            continue
        t0_i = int(t0)
        idx = times.index(t0_i) if t0_i in times else min(range(len(times)), key=lambda i: abs(times[i] - t0_i))
        if abs(times[idx] - t0_i) > 7200:
            skipped_samples += 1
            continue

        valid_samples += 1
        lib_total_bars += len(bars)
        side = 1 if direction == "long" else -1
        tick = _tick_for(cost_table, str(smp.get("contract_id") or ""))

        u1_pm1 = u2_j0 = u2_pm1 = u2_shl = False
        for pair in PAIRS_3:
            f, m = pair
            pl = PAIR_LABELS_3[pair]
            e1 = r159.scan_f2_pair(o, h, l, c, tick, pack["atr"], f, m, side, 0, pack)
            e2 = scan_f2_v2_pair(o, h, l, c, tick, pack["atr"], f, m, side, 0, pack, allow_prewarm_backscan=True)
            if any(abs(int(e["j"]) - idx) <= 1 for e in e1):
                lib_v1_pm1[pl] += 1
                u1_pm1 = True
            near2 = [e for e in e2 if abs(int(e["j"]) - idx) <= 1]
            if any(int(e["j"]) == idx for e in e2):
                lib_v2_j0[pl] += 1
                u2_j0 = True
            if near2:
                lib_v2_pm1[pl] += 1
                u2_pm1 = True
                if any(bool(e["shallow_pos_vf"]) for e in near2):
                    u2_shl = True

        if u1_pm1:
            lib_v1_union_pm1 += 1
        if u2_j0:
            lib_v2_union_j0 += 1
        if u2_pm1:
            lib_v2_union_pm1 += 1
        if u2_shl:
            lib_v2_shallow_pm1 += 1

    return {
        "gold_total_samples": len(gold_rows),
        "gold_independent_events": len(unique_events),
        "gold_v1_expected_j0": int(v1_j0),
        "gold_v1_expected_pm1": int(v1_pm1),
        "gold_v2_expected_j0": int(v2_j0),
        "gold_v2_expected_pm1": int(v2_pm1),
        "gold_rows": gold_rows,
        "extra_20_35_total": len(extra_20_35_rows),
        "extra_20_35_hits_pm1": int(extra_hits_20_35),
        "extra_20_35_rows": extra_20_35_rows,
        "round1_review_summary": {
            "total_cards": len(r1_card_rows),
            "by_group": dict(r1_pair_stats),
            "blind_3pairs_summary": {
                "total": 24,
                "good": int(blind3_good),
                "not_good": int(blind3_bad),
                "not_sure": int(blind3_unsure),
                "v2_kept_good": int(blind3_kept_good),
                "v2_kept_bad": int(blind3_kept_bad),
                "v2_kept_unsure": int(blind3_kept_unsure),
                "v2_kept_good_pct": round(100.0 * blind3_kept_good / max(1, blind3_kept_good + blind3_kept_bad + blind3_kept_unsure), 1),
            },
            "cards": r1_card_rows,
        },
        "str_v2_0012_3pairs_recall": {
            "total_samples": len(all_samples),
            "valid_samples": int(valid_samples),
            "skipped_samples": int(skipped_samples),
            "total_snapshot_bars_scanned": int(lib_total_bars),
            "v1_union_pm1": int(lib_v1_union_pm1),
            "v1_union_pm1_pct": round(100.0 * lib_v1_union_pm1 / max(1, valid_samples), 2),
            "v1_by_pair_pm1": lib_v1_pm1,
            "v2_union_j0": int(lib_v2_union_j0),
            "v2_union_j0_pct": round(100.0 * lib_v2_union_j0 / max(1, valid_samples), 2),
            "v2_union_pm1": int(lib_v2_union_pm1),
            "v2_union_pm1_pct": round(100.0 * lib_v2_union_pm1 / max(1, valid_samples), 2),
            "v2_shallow_among_union_pm1": int(lib_v2_shallow_pm1),
            "v2_by_pair_j0": lib_v2_j0,
            "v2_by_pair_pm1": lib_v2_pm1,
            "v2_by_pair_pm1_pct": {k: round(100.0 * v / max(1, valid_samples), 2) for k, v in lib_v2_pm1.items()},
        },
    }


def scan_design_universe_v2(cost_table: Dict[str, Dict[str, float]]) -> Dict[str, Any]:
    total_design_bars = 0
    bars_by_tf: Dict[str, int] = {tf: 0 for tf in TFS}
    bars_by_sym: Dict[str, int] = {s: 0 for s in sorted(ROOT_TO_NAME.keys())}

    v1_counts: Dict[str, int] = {PAIR_LABELS_3[p]: 0 for p in PAIRS_3}
    v1_tf_counts: Dict[str, Dict[str, int]] = {tf: {PAIR_LABELS_3[p]: 0 for p in PAIRS_3} for tf in TFS}
    all_v2_events: List[Dict[str, Any]] = []
    same_bar_pairs: Dict[Tuple[str, str, int, int], List[str]] = defaultdict(list)

    for sym in sorted(ROOT_TO_NAME.keys()):
        tick = _tick_for(cost_table, sym)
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

            for pair in PAIRS_3:
                f, m = pair
                pl = PAIR_LABELS_3[pair]
                for side in (1, -1):
                    e1 = r159.scan_f2_pair(o, h, l, c, tick, pack["atr"], f, m, side, min_j, pack)
                    v1_counts[pl] += len(e1)
                    v1_tf_counts[tf][pl] += len(e1)

                    e2 = scan_f2_v2_pair(o, h, l, c, tick, pack["atr"], f, m, side, min_j, pack)
                    for e in e2:
                        j = int(e["j"])
                        rv_raw = int(river_arr[j])
                        rv_label = "WithRiver" if rv_raw == side else ("CounterRiver" if rv_raw == -side else "InsideTangle")
                        readable = bool(e["atr_ticks"] >= 6.0 and e["stop_ticks"] >= 6.0)
                        same_bar_pairs[(sym, tf, j, side)].append(pl)
                        all_v2_events.append(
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
                                "strategy_id": STRAT_TAGS_V2[pair],
                                "f": f,
                                "m": m,
                                "wave_ord": int(e["wave_ord"]),
                                "reg_age": int(e["reg_age"]),
                                "len_pb": int(e["len_pb"]),
                                "flips": int(e["flips"]),
                                "shallow_pos_vf": bool(e["shallow_pos_vf"]),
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
    for pair in PAIRS_3:
        pl = PAIR_LABELS_3[pair]
        sub = [e for e in all_v2_events if e["pair"] == pl]
        cnt = len(sub)
        v1_c = v1_counts[pl]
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

        pair_summary[pl] = {
            "v1_count": int(v1_c),
            "count": int(cnt),
            "reduction_pct": round(100.0 * (v1_c - cnt) / max(1, v1_c), 1),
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
        }
        for tf in TFS:
            stf = [e for e in sub if e["tf"] == tf]
            nb = max(1, bars_by_tf[tf])
            v1_tc = v1_tf_counts[tf][pl]
            tf_pair_matrix[tf][pl] = {
                "v1_count": int(v1_tc),
                "count": len(stf),
                "rate_pct": round(100.0 * len(stf) / nb, 3),
                "readable": sum(1 for e in stf if e["readable"]),
                "shallow_pct": round(100.0 * sum(1 for e in stf if e["shallow_pos_vf"]) / max(1, len(stf)), 1),
            }

    combo_hist: Dict[str, int] = defaultdict(int)
    for pls in same_bar_pairs.values():
        key = " + ".join(sorted(set(pls), key=lambda x: int(x.split("-")[0])))
        combo_hist[key] += 1

    return {
        "total_design_bars": int(total_design_bars),
        "bars_by_tf": bars_by_tf,
        "bars_by_sym": bars_by_sym,
        "pair_summary": pair_summary,
        "tf_pair_matrix": tf_pair_matrix,
        "same_bar_unique_events": len(same_bar_pairs),
        "same_bar_combo_hist": dict(sorted(combo_hist.items(), key=lambda kv: (-kv[1], kv[0]))),
        "events": all_v2_events,
    }


def _tf_bucket(tf: str) -> str:
    if tf in ("5m", "10m", "15m"):
        return "small"
    if tf in ("30m", "60m"):
        return "mid"
    return "big"


def build_and_verify_round2_queue(
    events: List[Dict[str, Any]],
    cost_table: Dict[str, Dict[str, float]],
) -> Dict[str, Any]:
    ev_index: Dict[Tuple[str, str, int, int, str], Dict[str, Any]] = {
        (e["sym"], e["tf"], int(e["open_ts"]), int(e["side"]), e["pair"]): e for e in events
    }

    # Map S-0086 (CZCE.SA701 120m 1788508800 long) onto native KQ.i@CZCE.SA 120m event (±1 bar across session gap)
    sa_evs = [
        e
        for e in events
        if e["sym"] == "CZCE.SA"
        and e["tf"] == "120m"
        and e["side"] == 1
        and e["pair"] == "20-35"
        and abs(int(e["open_ts"]) - 1788508800) <= 43200
    ]
    if not sa_evs:
        raise RuntimeError("Missing CZCE.SA 120m anchor matching STR-V2-0012/S-0086")
    sa_anchor = min(sa_evs, key=lambda e: abs(int(e["open_ts"]) - 1788508800))

    anchor_targets = [
        ("DCE.jm", "15m", 1795122900, 1, "5-10", "[金标锚点·5-10] STR-V2-0012/S-0607 焦煤15m多"),
        ("GFEX.lc", "60m", 1761123600, 1, "10-20", "[金标锚点·10-20] STR-V2-0012/S-0584 碳酸锂60m多"),
        (
            sa_anchor["sym"],
            sa_anchor["tf"],
            int(sa_anchor["open_ts"]),
            1,
            "20-35",
            "[金标锚点·20-35] STR-V2-0012/S-0086 纯碱120m多 (指数对位)",
        ),
    ]

    anchor_cards: List[Tuple[Dict[str, Any], str]] = []
    for sym, tf, open_ts, side, pl, role_txt in anchor_targets:
        ev = ev_index.get((sym, tf, int(open_ts), int(side), pl))
        if ev is None:
            raise RuntimeError(f"Missing Round-2 anchor in native design scan: {(sym, tf, open_ts, side, pl)}")
        anchor_cards.append((ev, role_txt))

    # Exclude ALL Round-1 36 cards + Round-2 anchors (7200s bucket)
    r1_manifest = json.loads(ROUND1_MANIFEST_PATH.read_text(encoding="utf-8"))
    excluded_keys = {
        (c["symbol"].replace("KQ.i@", ""), c["tf"], int(c["signal_time"]) // 7200) for c in r1_manifest
    } | {(e["sym"], e["tf"], int(e["open_ts"]) // 7200) for e, _ in anchor_cards}
    excluded_exact = {(c["symbol"].replace("KQ.i@", ""), c["tf"], int(c["signal_time"])) for c in r1_manifest}

    rng = random.Random(2026112102)
    sampled_cards: List[Tuple[Dict[str, Any], str]] = []
    strat_counts: Dict[str, Dict[str, Any]] = {}

    for pair in PAIRS_3:
        pl = PAIR_LABELS_3[pair]
        pool = [
            e
            for e in events
            if e["pair"] == pl
            and e["readable"]
            and (e["sym"], e["tf"], int(e["open_ts"]) // 7200) not in excluded_keys
            and (e["sym"], e["tf"], int(e["open_ts"])) not in excluded_exact
        ]
        chosen_pair: List[Dict[str, Any]] = []
        used_sym_tf = set()

        for side in (1, -1):
            side_pool = [e for e in pool if e["side"] == side]
            # 2 bent + 2 shallow per side = 4 long + 4 short = 8 cards per tier
            for is_shl in (False, True):
                sub_p = [e for e in side_pool if e["shallow_pos_vf"] == is_shl]
                rng.shuffle(sub_p)
                picked_sub: List[Dict[str, Any]] = []
                # Prefer mixing TF buckets (small/mid/big) & W1/W2 & distinct symbols
                for prefer_fresh_sym_tf in (True, False):
                    for cand in sub_p:
                        if len(picked_sub) >= 2:
                            break
                        wk = (cand["sym"], cand["tf"], int(cand["open_ts"]) // 7200)
                        if wk in excluded_keys or cand in chosen_pair or cand in picked_sub:
                            continue
                        if prefer_fresh_sym_tf and (cand["sym"], _tf_bucket(cand["tf"])) in used_sym_tf:
                            continue
                        # Avoid duplicating TF bucket inside the same 2-card sub-quota when possible
                        if prefer_fresh_sym_tf and any(_tf_bucket(x["tf"]) == _tf_bucket(cand["tf"]) for x in picked_sub):
                            continue
                        picked_sub.append(cand)
                        excluded_keys.add(wk)
                        used_sym_tf.add((cand["sym"], _tf_bucket(cand["tf"])))
                if len(picked_sub) < 2:
                    for cand in sub_p:
                        if len(picked_sub) >= 2:
                            break
                        wk = (cand["sym"], cand["tf"], int(cand["open_ts"]) // 7200)
                        if wk in excluded_keys or cand in chosen_pair or cand in picked_sub:
                            continue
                        picked_sub.append(cand)
                        excluded_keys.add(wk)
                chosen_pair.extend(picked_sub)

        if len(chosen_pair) != 8:
            raise RuntimeError(f"Expected 8 stratified Round-2 cards for {pl}, got {len(chosen_pair)}")

        for e in chosen_pair:
            style_tag = "真浅S" if e["shallow_pos_vf"] else "弯谷S"
            role = f"F2v2·{e['pair']}·{style_tag}·W{e['wave_ord']}·{e['tf']}"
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
        }

    all_selected = anchor_cards + sampled_cards
    signals: List[Dict[str, Any]] = []
    manifest_rows: List[Dict[str, Any]] = []
    r1_sig_ids = {c["signal_id"] for c in r1_manifest}

    for idx, (ev, role) in enumerate(all_selected, 1):
        sym_slug = ev["sym"].replace("KQ.i@", "").replace(".", "_")
        sig_id = f"R160_{ev['strategy_id']}_{sym_slug}_{ev['tf']}_{int(ev['open_ts'])}_{ev['direction']}"
        assert sig_id not in r1_sig_ids, f"Duplicate signal_id vs Round 1: {sig_id}"
        assert (ev["sym"], ev["tf"], int(ev["open_ts"])) not in excluded_exact or idx <= len(anchor_cards)
        signals.append(r159._to_queue_signal(ev, sig_id, role))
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
                "dt": dt.datetime.fromtimestamp(int(ev["open_ts"]), TZ_SH).strftime("%Y-%m-%d %H:%M"),
                "shallow_pos_vf": bool(ev["shallow_pos_vf"]),
                "wave_ord": int(ev["wave_ord"]),
                "river_state": ev["river_state"],
                "pair_role": role,
            }
        )

    payload = {
        "queue_id": QUEUE_ID,
        "title": QUEUE_TITLE,
        "generated_at": dt.datetime.now(TZ_SH).isoformat(timespec="seconds"),
        "note": "Run 160 Step-1 pure 2MA F2_v2(f,m) on 3 pairs (5-10 / 10-20 / 20-35) round-2 visual review (3 anchors + 24 new blind cards, D-59 spoiler-free positions=[])",
        "signals": signals,
        "positions": [],  # Strictly empty per D-59
    }

    QUEUE_PATH.parent.mkdir(parents=True, exist_ok=True)
    QUEUE_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    (RUN_DIR / "workbench_queue_run160_f2v2_round2.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (RUN_DIR / "queue_manifest_round2.json").write_text(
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
        "overlap_with_round1_blind": 0,
        "listed_in_store": bool(found_q),
        "listing_count": len(cards_listing.get("cards") or []),
        "verified_cards_loaded": int(verified_count),
        "stratified_breakdown": strat_counts,
        "manifest": manifest_rows,
    }


def main() -> None:
    t0 = time.time()
    cost_table = r123.load_full_cost_table()

    print("[P0] Running causal truncation, all-9-TF mirror symmetry, min_j parity, 2d alignment & core_v1...", flush=True)
    p0_res = run_p0_selfchecks(cost_table)
    print(f"[P0] {json.dumps(p0_res, ensure_ascii=False)}", flush=True)
    if not p0_res["p0_pass"]:
        raise RuntimeError(f"P0 FAILED: {p0_res}")

    print("[P1] Auditing 12 gold samples, extra 20-35 samples, Round-1 36-card ablation & STR-V2-0012 3-pair recall...", flush=True)
    p1_res = run_p1_reconciliation(cost_table)
    print(
        f"[P1] gold_j0={p1_res['gold_v2_expected_j0']}/{p1_res['gold_total_samples']} "
        f"(v1={p1_res['gold_v1_expected_j0']}/{p1_res['gold_total_samples']}) | "
        f"round1_blind3_kept={p1_res['round1_review_summary']['blind_3pairs_summary']}",
        flush=True,
    )

    print("[P2] Scanning Design_2025_2026 across 15 symbols x 9 native TFs (F2_v1 vs F2_v2, zero P&L)...", flush=True)
    p2_raw = scan_design_universe_v2(cost_table)
    events = p2_raw.pop("events")
    counts_str = ", ".join(f"{k}: {v['v1_count']}->{v['count']} (-{v['reduction_pct']}%)" for k, v in p2_raw["pair_summary"].items())
    print(f"[P2] design_bars={p2_raw['total_design_bars']} | {counts_str}", flush=True)

    print("[P3] Exporting & verifying 27 spoiler-free Round-2 cards into research_queues/...", flush=True)
    p3_res = build_and_verify_round2_queue(events, cost_table)
    print(f"[P3] verified {p3_res['verified_cards_loaded']}/{p3_res['total_cards']} cards in {p3_res['queue_path']}", flush=True)

    elapsed = round(time.time() - t0, 2)
    sha12 = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()[:12]

    results = {
        "run_id": 160,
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
    print(f"DONE Run 160 in {elapsed}s (sha12={sha12})", flush=True)


if __name__ == "__main__":
    main()
