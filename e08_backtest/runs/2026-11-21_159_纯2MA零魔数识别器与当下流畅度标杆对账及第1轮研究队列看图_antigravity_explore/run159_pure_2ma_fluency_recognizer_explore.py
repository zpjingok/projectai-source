#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Run 159 Explore (`2026-11-21`):
  Step 1 of 5-step roadmap (Option A, strictly zero P&L simulation per D-59, zero Val/MT4 touch per D-61):
  - Pure 2MA zero-magic-number archetype-1 recognizer `F2(f, m)` + local window fluency check.
  - Same universal zero-constant function evaluated separately across 4 adjacent pairs:
      (5, 10), (10, 20), (20, 35), (35, 60)
  - Scope:
      * P0: 30-pt causal truncation (0 diff), all-9-TF price mirror symmetry (0 diff),
            2d unclosed bar leakage check (0), core_v1 unit tests (17/17 OK).
      * P1: Anchor reconciliation on 9 anchor events (8 STR-V2-0012 samples incl. S-0339 two legs +
            SHFE.ru 5m shallow S) & aging counterexample (SHFE.ru 10m 19519) + full STR-V2-0012
            valid sample snapshot recall breakdown across the 4 pairs.
      * P2: Design_2025_2026 (`>= 2025-01-01`, `CUTOFF = 2026-11-20T02:00:00+08:00`) all 15 symbols x
            all 9 native timeframes (`5m..2d`) per-pair table, multi-pair overlap matrix, and
            small-to-large first-fluent-TF routing statistics (ZERO P&L simulation!).
      * P3: Export 36 spoiler-free cards (`positions: []`) to
            `strategy-research-v2/MR-模型复盘/research_queues/run159_f2_pure_2ma_round1.json`
            and verify every card via `ModelReviewStore.research_queue_card`.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import random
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

for p in (PROJECT_ROOT, RESEARCH_UI_DIR, RUN154_DIR, RUN155_DIR):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import run154_sb1_repro_c1_drawers_tfpair_and_exit_explore as r154  # noqa: E402
import run155_zc510_river_orbit_ablation_explore as r155  # noqa: E402
import data_adapter as da  # noqa: E402
import model_review as mr  # noqa: E402
import snapshot_resolver as sr  # noqa: E402
import store as ui_store  # noqa: E402

r147 = r154.r147
r123 = r147.r123
r132 = r147.r132

DATA_CUTOFF = r155.DATA_CUTOFF
CUTOFF_TS = r155.CUTOFF_TS
DESIGN_START = r155.DESIGN_START
DESIGN_START_TS = r155.DESIGN_START_TS
TFS: Tuple[str, ...] = r155.TFS  # ('5m','10m','15m','30m','60m','120m','240m','1d','2d')
SMALL_TFS_SET = r155.SMALL_TFS_SET
ROOT_TO_NAME = r155.ROOT_TO_NAME
ROOT_TO_SECTOR = r155.ROOT_TO_SECTOR

PAIRS: Tuple[Tuple[int, int], ...] = ((5, 10), (10, 20), (20, 35), (35, 60))
PAIR_LABELS: Dict[Tuple[int, int], str] = {p: f"{p[0]}-{p[1]}" for p in PAIRS}
STRAT_TAGS: Dict[Tuple[int, int], str] = {p: f"F2_{p[0]}_{p[1]}" for p in PAIRS}

QUEUE_ID = "run159_f2_pure_2ma_round1"
QUEUE_TITLE = "Run159 纯2MA零魔数第1轮看图"
QUEUE_PATH = (
    PROJECT_ROOT
    / "strategy-research-v2"
    / "MR-模型复盘"
    / "research_queues"
    / f"{QUEUE_ID}.json"
)
TZ_SH = dt.timezone(dt.timedelta(hours=8))


# =====================================================================
# Universal Zero-Magic-Number Pure 2MA + Fluency Recognizer F2(f, m)
# =====================================================================
def compute_sma(c: np.ndarray, n: int) -> np.ndarray:
    out = np.full(len(c), np.nan, dtype=np.float64)
    if len(c) < n or n <= 0:
        return out
    cs = np.cumsum(c, dtype=np.float64)
    cs_prev = np.concatenate(([0.0], cs[:-n]))
    out[n - 1 :] = (cs[n - 1 :] - cs_prev) / float(n)
    return out


def compute_ema(c: np.ndarray, n: int) -> np.ndarray:
    """Window-drop-free EMA seeded by first n-bar SMA; zero magic constants."""
    out = np.full(len(c), np.nan, dtype=np.float64)
    if len(c) < n or n <= 0:
        return out
    out[n - 1] = float(np.mean(c[:n]))
    alpha = 2.0 / float(n + 1)
    one_m = 1.0 - alpha
    for i in range(n, len(c)):
        out[i] = alpha * float(c[i]) + one_m * out[i - 1]
    return out


def compute_atr14(
    h: np.ndarray, l: np.ndarray, c: np.ndarray, period: int = 14
) -> np.ndarray:
    n = len(c)
    out = np.full(n, np.nan, dtype=np.float64)
    if n < period + 1:
        return out
    tr = np.empty(n, dtype=np.float64)
    tr[0] = float(h[0] - l[0])
    for i in range(1, n):
        hi_lo = float(h[i] - l[i])
        hi_pc = abs(float(h[i]) - float(c[i - 1]))
        lo_pc = abs(float(l[i]) - float(c[i - 1]))
        tr[i] = max(hi_lo, hi_pc, lo_pc)
    out[period] = float(np.mean(tr[1 : period + 1]))
    alpha = 1.0 / float(period)
    for i in range(period + 1, n):
        out[i] = out[i - 1] * (1.0 - alpha) + tr[i] * alpha
    return out


def scan_f2_pair(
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
) -> List[Dict[str, Any]]:
    """
    Universal zero-magic-number pure 2MA Archetype-1 recognizer F2(f, m).
    Inside this function: NO (5,10)/(10,20)/(20,35)/(35,60) branching and NO floating thresholds.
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
        mf = compute_sma(c, f)
        mm = compute_sma(c, m)
        m3 = compute_sma(c, 3)
        em = compute_ema(c, m)

    out: List[Dict[str, Any]] = []
    in_reg = False
    t_s1 = -1
    t_pk = -1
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
        ext_j = float(l[j]) if side == 1 else float(h[j])

        if g_now <= 0.0:
            in_reg = False
            continue

        if not in_reg:
            in_reg = True
            t_s1 = j
            t_pk = j
            pk_g = g_now
            pb_ext = ext_j
            saw_expand = bool(g_prv <= 0.0 and g_now > 0.0)
            saw_shrink = False
            fired = False
            wave_ord = 0
            continue

        if not fired:
            if g_now > pk_g:
                if g_now > g_prv:
                    saw_expand = True
                t_pk = j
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
                pk_g = g_now
                pb_ext = ext_j
                saw_expand = True
                saw_shrink = False
                fired = False
            elif (g_now < g_prv) and (vf_now < vf_prv) and (vf_prv > 0.0):
                t_s1 = j - 1
                t_pk = j - 1
                pk_g = g_prv
                ext_prv = float(l[j - 1]) if side == 1 else float(h[j - 1])
                pb_ext = min(ext_prv, ext_j) if side == 1 else max(ext_prv, ext_j)
                saw_expand = True
                saw_shrink = True
                fired = False

        if j < min_j:
            continue
        if fired or (not saw_expand) or (not saw_shrink) or (j <= t_pk):
            continue

        w0 = max(t_s1, j - f + 1)
        if w0 < 1:
            continue

        # Fluency 1: Carrier m keeps strictly positive window-drop-free EMA slope across [t_pk..j],
        # positive SMA slope at trigger j, and zero 2-consecutive non-positive SMA slopes across [t_pk..j].
        ve_m_win = float(side) * (em[t_pk : j + 1] - em[t_pk - 1 : j])
        v_m_win = float(side) * (mm[t_pk : j + 1] - mm[t_pk - 1 : j])
        if not np.all(np.isfinite(ve_m_win)) or not np.all(np.isfinite(v_m_win)):
            continue
        if not np.all(ve_m_win > 0.0):
            continue
        if v_m_win[-1] <= 0.0:
            continue
        if any((v_m_win[u] <= 0.0 and v_m_win[u + 1] <= 0.0) for u in range(len(v_m_win) - 1)):
            continue

        # Fluency 2: Fast MA f anti-sawtooth across [w0..j] (sign flips of non-zero v_f <= 2).
        v_f_win = float(side) * (mf[w0 : j + 1] - mf[w0 - 1 : j])
        sgn = [1 if x > 0.0 else -1 for x in v_f_win if x != 0.0]
        flips = sum(1 for u in range(1, len(sgn)) if sgn[u] != sgn[u - 1])
        if flips > 2:
            continue

        # Stage 3 Trigger: fast curvature positive, micro MA3 positive, carrier arc/steady, directional K.
        vm_now = float(v_m_win[-1])
        vm_prv = float(side) * (float(mm[j - 1]) - float(mm[j - 2]))
        vem_now = float(ve_m_win[-1])
        vem_prv = float(side) * (float(em[j - 1]) - float(em[j - 2]))
        v3_now = float(side) * (float(m3[j]) - float(m3[j - 1]))

        k_ok = (float(side) * (float(c[j]) - float(o[j])) > 0.0) and (
            float(side) * (float(c[j]) - float(mf[j])) > 0.0
        )
        f_inflect = (vf_now > 0.0) and (vf_now > vf_prv) and (v3_now > 0.0)
        m_arc = (vm_now > 0.0) and (vem_now > 0.0) and ((vm_now >= vm_prv) or (vem_now >= vem_prv))

        if not (k_ok and f_inflect and m_arc):
            continue

        fired = True
        wave_ord += 1

        # Shallow horizontal S tag: v_f remained > 0 on every bar of pullback (t_pk .. j]
        v_f_pb = float(side) * (mf[t_pk + 1 : j + 1] - mf[t_pk:j])
        shallow_pos_vf = bool(len(v_f_pb) > 0 and np.all(v_f_pb > 0.0))

        sl_price = float(pb_ext) - float(side) * float(tick)
        stop_dist = max(float(side) * (float(c[j]) - sl_price), float(tick))
        aj = float(atr[j]) if (j < len(atr) and np.isfinite(atr[j]) and atr[j] > 0.0) else float(tick)
        out.append(
            {
                "j": int(j),
                "side": int(side),
                "f": int(f),
                "m": int(m),
                "wave_ord": int(wave_ord),
                "t_s1": int(t_s1),
                "t_pk": int(t_pk),
                "w0": int(w0),
                "len_pb": int(j - t_pk),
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


def precompute_ma_pack(
    h: np.ndarray, l: np.ndarray, c: np.ndarray
) -> Dict[str, Any]:
    periods = sorted({3} | {p for pair in PAIRS for p in pair})
    return {
        "sma": {p: compute_sma(c, p) for p in periods},
        "ema": {p: compute_ema(c, p) for p in periods},
        "atr": compute_atr14(h, l, c, 14),
    }


def _bars_to_arrays(bars: Sequence[Dict[str, Any]]) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    o = np.array([float(b["open"]) for b in bars], dtype=np.float64)
    h = np.array([float(b["high"]) for b in bars], dtype=np.float64)
    l = np.array([float(b["low"]) for b in bars], dtype=np.float64)
    c = np.array([float(b["close"]) for b in bars], dtype=np.float64)
    return o, h, l, c


def _sig_key(ev: Dict[str, Any]) -> Tuple[int, int, int, int, int, float, int]:
    return (
        int(ev["j"]),
        int(ev["side"]),
        int(ev["f"]),
        int(ev["m"]),
        int(ev["wave_ord"]),
        round(float(ev["stop_ticks"]), 6),
        int(ev["shallow_pos_vf"]),
    )


# =====================================================================
# P0: Causal Truncation, Price Mirror Symmetry, 2d Closure, core_v1
# =====================================================================
def _tick_for(cost_table: Dict[str, Dict[str, float]], sym: str) -> float:
    code = sym.replace("KQ.i@", "").replace("tianqin:", "")
    if code in cost_table:
        return float(cost_table[code]["tick"])
    if sym in cost_table:
        return float(cost_table[sym]["tick"])
    for k, v in cost_table.items():
        if code.startswith(k) or k.startswith(code.split(".")[0]):
            if code.rstrip("0123456789").upper() == k.upper():
                return float(v["tick"])
    return 1.0


def run_p0_selfchecks(cost_table: Dict[str, Dict[str, float]]) -> Dict[str, Any]:
    # 1) 30-point causal truncation check across 4 pairs (both long & short)
    trunc_bars = r155.load_bars_strict("KQ.i@DCE.jm", "15m", CUTOFF_TS)
    tick_jm = _tick_for(cost_table, "KQ.i@DCE.jm")
    o_full, h_full, l_full, c_full = _bars_to_arrays(trunc_bars)
    pack_full = precompute_ma_pack(h_full, l_full, c_full)

    n_full = len(trunc_bars)
    rng = random.Random(159001)
    cut_points = sorted(rng.sample(range(max(200, n_full - 1800), n_full - 20), 30))
    trunc_diffs = 0
    trunc_total_sigs = 0

    full_maps: Dict[Tuple[int, int, int], set] = {}
    for f, m in PAIRS:
        for side in (1, -1):
            full_evs = scan_f2_pair(o_full, h_full, l_full, c_full, tick_jm, pack_full["atr"], f, m, side, 0, pack_full)
            full_maps[(f, m, side)] = {(e["j"], e["side"], e["wave_ord"], e["shallow_pos_vf"], round(e["stop_ticks"], 6)) for e in full_evs}

    for cp in cut_points:
        sub = trunc_bars[: cp + 1]
        o_s, h_s, l_s, c_s = _bars_to_arrays(sub)
        pack_s = precompute_ma_pack(h_s, l_s, c_s)
        for f, m in PAIRS:
            for side in (1, -1):
                sub_evs = scan_f2_pair(o_s, h_s, l_s, c_s, tick_jm, pack_s["atr"], f, m, side, 0, pack_s)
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
        o1, h1, l1, c1 = _bars_to_arrays(bars_tf)
        o2, h2, l2, c2 = _bars_to_arrays(mbars_tf)
        p1 = precompute_ma_pack(h1, l1, c1)
        p2 = precompute_ma_pack(h2, l2, c2)
        tf_diff = 0
        for f, m in PAIRS:
            for side in (1, -1):
                e_orig = scan_f2_pair(o1, h1, l1, c1, tick_p, p1["atr"], f, m, side, 0, p1)
                e_mir = scan_f2_pair(o2, h2, l2, c2, tick_p, p2["atr"], f, m, -side, 0, p2)
                s_orig = {(e["j"], e["wave_ord"], e["len_pb"], e["flips"], e["shallow_pos_vf"], round(e["stop_ticks"], 6)) for e in e_orig}
                s_mir = {(e["j"], e["wave_ord"], e["len_pb"], e["flips"], e["shallow_pos_vf"], round(e["stop_ticks"], 6)) for e in e_mir}
                if s_orig != s_mir:
                    tf_diff += len(s_orig ^ s_mir)
                mirror_checked += len(s_orig)
        mirror_diffs += tf_diff
        mirror_per_tf[tf] = tf_diff

    # 3) 2d unclosed bar leakage check across all 15 symbols
    leaked_2d = 0
    dropped_2d_total = 0
    for sym in sorted(ROOT_TO_NAME.keys()):
        raw_2d = da.bars(PROJECT_ROOT, f"KQ.i@{sym}", "2d", 0, f"tianqin:KQ.i@{sym}", copy_result=False).get("bars") or []
        strict_2d = r155.load_bars_strict(sym, "2d", CUTOFF_TS)
        dropped_2d_total += max(0, len([b for b in raw_2d if b.get("is_complete", True)]) - len(strict_2d))
        for b in strict_2d:
            if int(b["time"]) > CUTOFF_TS or r155.bar_close_ts_strict(b, "2d") > CUTOFF_TS:
                leaked_2d += 1

    # 4) core_v1 unit tests (17/17)
    proc = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", str(PROJECT_ROOT / "e08_backtest/core_v1/tests")],
        cwd=str(PROJECT_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    core_ok = (proc.returncode == 0)
    out_txt = (proc.stderr or "") + "\n" + (proc.stdout or "")
    ran_line = next((ln.strip() for ln in out_txt.splitlines() if ln.strip().startswith("Ran ") and " test" in ln), "")
    status_line = out_txt.strip().splitlines()[-1].strip() if out_txt.strip() else ""
    core_summary = f"{ran_line} ({status_line})" if ran_line else status_line

    p0_pass = (trunc_diffs == 0) and (mirror_diffs == 0) and (leaked_2d == 0) and core_ok
    return {
        "p0_pass": bool(p0_pass),
        "trunc_30_points_diffs": int(trunc_diffs),
        "trunc_30_points_signals_checked": int(trunc_total_sigs),
        "mirror_all9tf_diffs": int(mirror_diffs),
        "mirror_all9tf_signals_checked": int(mirror_checked),
        "mirror_per_tf": mirror_per_tf,
        "dropped_2d_unclosed_or_post_cutoff": int(dropped_2d_total),
        "leaked_2d_count": int(leaked_2d),
        "core_v1_ok": bool(core_ok),
        "core_v1_summary": core_summary,
    }


# =====================================================================
# P1: Anchor Reconciliation & Full STR-V2-0012 Sample Recall
# =====================================================================
def _check_anchors_and_sample_library(cost_table: Dict[str, Dict[str, float]]) -> Dict[str, Any]:
    st = ui_store.Store(PROJECT_ROOT)
    item = st._item("STR-V2-0012")
    folder = st._folder_path(item)

    # 1) 9 anchor events (8 STR-V2-0012 samples + S-0339 leg 2 + RU 5m shallow S) + RU 10m aging counterexample
    anchor_specs = [
        {"label": "S-0086 (SA701 120m 多·纯2MA标杆)", "kind": "sample", "sid": "S-0086", "offset_bars": 0, "expected_pair": "20-35", "polarity": "positive"},
        {"label": "S-0609 (SH701 15m 空·未接力反抽)", "kind": "sample", "sid": "S-0609", "offset_bars": 0, "expected_pair": "5-10", "polarity": "positive"},
        {"label": "S-0339 首段 (SH701 4d 空·05-24)", "kind": "sample", "sid": "S-0339", "offset_bars": 0, "expected_pair": "10-20", "polarity": "positive"},
        {"label": "S-0339 二段 (SH701 4d 空·09-21升档)", "kind": "sample", "sid": "S-0339", "offset_bars": 30, "expected_pair": "20-35", "polarity": "positive"},
        {"label": "S-0607 (jm 15m 多·河内成弧起爆)", "kind": "sample", "sid": "S-0607", "offset_bars": 0, "expected_pair": "5-10", "polarity": "positive"},
        {"label": "S-0585 (lc s120m 多·图2尺度1)", "kind": "sample", "sid": "S-0585", "offset_bars": 0, "expected_pair": "5-10", "polarity": "positive"},
        {"label": "S-0584 (lc s60m 多·图2尺度2)", "kind": "sample", "sid": "S-0584", "offset_bars": 0, "expected_pair": "10-20", "polarity": "positive"},
        {"label": "S-0599 (lc s30m 多·图2尺度3)", "kind": "sample", "sid": "S-0599", "offset_bars": 0, "expected_pair": "20-35", "polarity": "positive"},
        {"label": "S-0323 (sn期权 1m 多·流畅突变)", "kind": "sample", "sid": "S-0323", "offset_bars": 0, "expected_pair": "5-10", "polarity": "positive"},
        {"label": "SHFE.ru 5m 多 (11-11 18:10 UTC+8 · 横走浅S)", "kind": "native", "sym": "KQ.i@SHFE.ru", "tf": "5m", "side": 1, "target_ts": 1794391800, "expected_pair": "5-10", "polarity": "positive"},
        {"label": "SHFE.ru 10m 多 (11-12 05:30 UTC+8 · 高位走老反例)", "kind": "native", "sym": "KQ.i@SHFE.ru", "tf": "10m", "side": 1, "target_ts": 1794432600, "expected_pair": "10-20", "polarity": "aging_counterexample"},
    ]

    anchor_rows: List[Dict[str, Any]] = []
    pos_expected_hits_j0 = 0
    pos_expected_hits_pm1 = 0
    pos_any_hits_pm1 = 0
    pos_total = 0

    for spec in anchor_specs:
        if spec["kind"] == "sample":
            smp = st.sample("STR-V2-0012", spec["sid"])
            _, snap = sr.load_verified_snapshot(PROJECT_ROOT, folder, smp)
            bars = [b for b in (snap.get("bars") or []) if b.get("is_complete", True)]
            times = [int(b["time"]) for b in bars]
            t0 = int(smp["main_judgment_time"])
            idx = times.index(t0) + int(spec["offset_bars"])
            side = 1 if smp["direction"] == "long" else -1
            sym = str(smp["contract_id"]).replace("tianqin:", "")
            tf = str(smp["timeframe"])
            tick = _tick_for(cost_table, sym)
        else:
            sym = spec["sym"]
            tf = spec["tf"]
            bars = r155.load_bars_strict(sym, tf, CUTOFF_TS)
            times = [int(b["time"]) for b in bars]
            idx = times.index(int(spec["target_ts"]))
            side = int(spec["side"])
            tick = _tick_for(cost_table, sym)

        o, h, l, c = _bars_to_arrays(bars)
        pack = precompute_ma_pack(h, l, c)
        hits_by_pair: Dict[str, List[int]] = {}
        hit_details: Dict[str, Any] = {}
        for pair in PAIRS:
            f, m = pair
            evs = scan_f2_pair(o, h, l, c, tick, pack["atr"], f, m, side, 0, pack)
            near = [int(e["j"] - idx) for e in evs if abs(int(e["j"]) - idx) <= 1]
            if near:
                pl = PAIR_LABELS[pair]
                hits_by_pair[pl] = near
                best = min(
                    [e for e in evs if abs(int(e["j"]) - idx) <= 1],
                    key=lambda e: abs(int(e["j"]) - idx),
                )
                hit_details[pl] = {
                    "offset": int(best["j"] - idx),
                    "shallow_pos_vf": bool(best["shallow_pos_vf"]),
                    "len_pb": int(best["len_pb"]),
                    "flips": int(best["flips"]),
                    "stop_ticks": round(float(best["stop_ticks"]), 2),
                }

        exp_pl = spec["expected_pair"]
        exp_offsets = hits_by_pair.get(exp_pl, [])
        exp_j0 = 0 in exp_offsets
        exp_pm1 = len(exp_offsets) > 0
        any_pm1 = len(hits_by_pair) > 0
        if spec["polarity"] == "positive":
            pos_total += 1
            if exp_j0:
                pos_expected_hits_j0 += 1
            if exp_pm1:
                pos_expected_hits_pm1 += 1
            if any_pm1:
                pos_any_hits_pm1 += 1

        anchor_rows.append(
            {
                "label": spec["label"],
                "symbol": sym,
                "tf": tf,
                "side": "long" if side == 1 else "short",
                "target_time": int(times[idx]),
                "target_dt": dt.datetime.fromtimestamp(int(times[idx]), TZ_SH).strftime("%Y-%m-%d %H:%M"),
                "expected_pair": exp_pl,
                "polarity": spec["polarity"],
                "hits_pm1": hits_by_pair,
                "hit_details": hit_details,
                "expected_hit_j0": bool(exp_j0),
                "expected_hit_pm1": bool(exp_pm1),
                "any_hit_pm1": bool(any_pm1),
            }
        )

    # 2) Full STR-V2-0012 valid sample library snapshot recall scan
    all_samples = st.samples("STR-V2-0012", include_deleted=False)
    valid_samples = 0
    skipped_samples = 0
    lib_pair_j0 = {PAIR_LABELS[p]: 0 for p in PAIRS}
    lib_pair_pm1 = {PAIR_LABELS[p]: 0 for p in PAIRS}
    lib_union_j0 = 0
    lib_union_pm1 = 0
    lib_shallow_pm1 = 0
    lib_total_bars_scanned = 0
    lib_pair_total_events = {PAIR_LABELS[p]: 0 for p in PAIRS}
    per_tag_group: Dict[str, Dict[str, int]] = defaultdict(lambda: {"n": 0, "union_pm1": 0, "p5_10": 0, "p10_20": 0, "p20_35": 0, "p35_60": 0})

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
                o_r, h_r, l_r, c_r = _bars_to_arrays(bars_raw)
                pack_r = precompute_ma_pack(h_r, l_r, c_r) if len(bars_raw) >= 70 else None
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
        if t0_i in times:
            idx = times.index(t0_i)
        else:
            idx = min(range(len(times)), key=lambda i: abs(times[i] - t0_i))
            if abs(times[idx] - t0_i) > 7200:
                skipped_samples += 1
                continue

        valid_samples += 1
        lib_total_bars_scanned += len(bars)
        side = 1 if direction == "long" else -1
        sym = str(smp.get("contract_id") or "").replace("tianqin:", "")
        tick = _tick_for(cost_table, sym)

        any_j0 = False
        any_pm1 = False
        any_shallow = False
        groups = [str(g) for g in ((smp.get("research_meta") or {}).get("groups") or [])]
        matched_pairs_this: List[str] = []

        for pair in PAIRS:
            f, m = pair
            pl = PAIR_LABELS[pair]
            evs = scan_f2_pair(o, h, l, c, tick, pack["atr"], f, m, side, 0, pack)
            lib_pair_total_events[pl] += len(evs)
            hit_j0 = any(int(e["j"]) == idx for e in evs)
            near = [e for e in evs if abs(int(e["j"]) - idx) <= 1]
            if hit_j0:
                lib_pair_j0[pl] += 1
                any_j0 = True
            if near:
                lib_pair_pm1[pl] += 1
                any_pm1 = True
                matched_pairs_this.append(pl)
                if any(bool(e["shallow_pos_vf"]) for e in near):
                    any_shallow = True

        if any_j0:
            lib_union_j0 += 1
        if any_pm1:
            lib_union_pm1 += 1
        if any_shallow:
            lib_shallow_pm1 += 1

        for grp in (groups or ["(无标签)"]):
            grec = per_tag_group[grp]
            grec["n"] += 1
            if any_pm1:
                grec["union_pm1"] += 1
            for pl in matched_pairs_this:
                grec["p" + pl.replace("-", "_")] += 1

    # Top label groups with n >= 5 sorted by n desc
    top_tag_rows = [
        {"group": g, **v, "recall_pct": round(100.0 * v["union_pm1"] / max(1, v["n"]), 1)}
        for g, v in sorted(per_tag_group.items(), key=lambda kv: (-kv[1]["n"], kv[0]))
        if v["n"] >= 5
    ][:15]

    return {
        "anchor_positive_total": int(pos_total),
        "anchor_expected_hits_j0": int(pos_expected_hits_j0),
        "anchor_expected_hits_pm1": int(pos_expected_hits_pm1),
        "anchor_any_hits_pm1": int(pos_any_hits_pm1),
        "anchors": anchor_rows,
        "str_v2_0012_recall": {
            "total_samples": len(all_samples),
            "valid_samples": int(valid_samples),
            "skipped_samples": int(skipped_samples),
            "total_snapshot_bars_scanned": int(lib_total_bars_scanned),
            "union_j0": int(lib_union_j0),
            "union_j0_pct": round(100.0 * lib_union_j0 / max(1, valid_samples), 2),
            "union_pm1": int(lib_union_pm1),
            "union_pm1_pct": round(100.0 * lib_union_pm1 / max(1, valid_samples), 2),
            "shallow_among_union_pm1": int(lib_shallow_pm1),
            "by_pair_j0": lib_pair_j0,
            "by_pair_pm1": lib_pair_pm1,
            "by_pair_pm1_pct": {
                k: round(100.0 * v / max(1, valid_samples), 2) for k, v in lib_pair_pm1.items()
            },
            "snapshot_background_events": lib_pair_total_events,
            "top_tag_groups": top_tag_rows,
        },
    }


# =====================================================================
# P2: Full 15 x 9 Design_2025_2026 Scan & Multi-Scale Diagnostics
# =====================================================================
def _compute_river_states(c: np.ndarray) -> np.ndarray:
    """
    Static macro river alignment from Run 48 (`MA20/35` vs `MA120/168/300`):
    0 = inside_river_tangle, +1 = all_aligned_bull, -1 = all_aligned_bear.
    """
    n = len(c)
    out = np.zeros(n, dtype=np.int8)
    m20 = compute_sma(c, 20)
    m35 = compute_sma(c, 35)
    m120 = compute_sma(c, 120)
    m168 = compute_sma(c, 168)
    m300 = compute_sma(c, 300)
    for j in range(300, n):
        if not (
            np.isfinite(m20[j])
            and np.isfinite(m35[j])
            and np.isfinite(m120[j])
            and np.isfinite(m168[j])
            and np.isfinite(m300[j])
        ):
            continue
        a20, a35, a120, a168, a300 = m20[j], m35[j], m120[j], m168[j], m300[j]
        if a20 > a35 and min(a20, a35) > max(a120, a168, a300) and (a120 > a168 > a300):
            out[j] = 1
        elif a20 < a35 and max(a20, a35) < min(a120, a168, a300) and (a120 < a168 < a300):
            out[j] = -1
    return out


def scan_design_universe(cost_table: Dict[str, Dict[str, float]]) -> Dict[str, Any]:
    total_design_bars = 0
    bars_by_tf: Dict[str, int] = {tf: 0 for tf in TFS}
    bars_by_sym: Dict[str, int] = {s: 0 for s in sorted(ROOT_TO_NAME.keys())}

    all_events: List[Dict[str, Any]] = []
    # For small-to-large first-fluent-TF analysis: map (sym, close_ts) -> set of fluent TFs
    close_ts_raw_tfs: Dict[Tuple[str, int], set] = defaultdict(set)
    close_ts_readable_tfs: Dict[Tuple[str, int], set] = defaultdict(set)
    # Multi-pair co-occurrence on same (sym, tf, j, side)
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

            o, h, l, c = _bars_to_arrays(bars)
            pack = precompute_ma_pack(h, l, c)
            river_arr = _compute_river_states(c)

            for pair in PAIRS:
                f, m = pair
                pl = PAIR_LABELS[pair]
                for side in (1, -1):
                    evs = scan_f2_pair(o, h, l, c, tick, pack["atr"], f, m, side, min_j, pack)
                    for e in evs:
                        j = int(e["j"])
                        close_ts = int(times_c[j])
                        open_ts = int(times_o[j])
                        rv_raw = int(river_arr[j])
                        if rv_raw == side:
                            rv_label = "WithRiver"
                        elif rv_raw == -side:
                            rv_label = "CounterRiver"
                        else:
                            rv_label = "InsideTangle"

                        readable = bool(e["atr_ticks"] >= 6.0 and e["stop_ticks"] >= 6.0)
                        close_ts_raw_tfs[(sym, close_ts)].add(tf)
                        if readable:
                            close_ts_readable_tfs[(sym, close_ts)].add(tf)
                        same_bar_pairs[(sym, tf, j, side)].append(pl)

                        direction = "long" if side == 1 else "short"
                        entry_p = float(c[j])
                        sl_p = float(e["sl_price"])
                        risk_pts = float(e["stop_dist"])
                        all_events.append(
                            {
                                "sym": sym,
                                "name": name,
                                "tf": tf,
                                "j": j,
                                "side": side,
                                "direction": direction,
                                "open_ts": open_ts,
                                "close_ts": close_ts,
                                "pair": pl,
                                "strategy_id": STRAT_TAGS[pair],
                                "f": f,
                                "m": m,
                                "wave_ord": int(e["wave_ord"]),
                                "len_pb": int(e["len_pb"]),
                                "flips": int(e["flips"]),
                                "shallow_pos_vf": bool(e["shallow_pos_vf"]),
                                "river_state": rv_label,
                                "readable": readable,
                                "entry_price": entry_p,
                                "sl_price": sl_p,
                                "risk_points": risk_pts,
                                "tick_size": tick,
                                "stop_ticks": float(e["stop_ticks"]),
                                "stop_atr": float(e["stop_atr"]),
                                "atr_ticks": float(e["atr_ticks"]),
                            }
                        )

    # Summarize per-pair statistics
    pair_summary: Dict[str, Dict[str, Any]] = {}
    tf_pair_matrix: Dict[str, Dict[str, Dict[str, Any]]] = {tf: {} for tf in TFS}
    sym_pair_matrix: Dict[str, Dict[str, Dict[str, Any]]] = {sym: {} for sym in sorted(ROOT_TO_NAME.keys())}

    for pair in PAIRS:
        pl = PAIR_LABELS[pair]
        sub = [e for e in all_events if e["pair"] == pl]
        cnt = len(sub)
        cnt_long = sum(1 for e in sub if e["side"] == 1)
        cnt_short = cnt - cnt_long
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
            "count": int(cnt),
            "long_count": int(cnt_long),
            "short_count": int(cnt_short),
            "bar_rate_pct": round(100.0 * cnt / max(1, total_design_bars), 4),
            "per_side_rate_pct": round(100.0 * cnt / max(1, 2 * total_design_bars), 4),
            "readable_count": int(cnt_read),
            "readable_pct": round(100.0 * cnt_read / max(1, cnt), 1),
            "shallow_count": int(cnt_shallow),
            "shallow_pct": round(100.0 * cnt_shallow / max(1, cnt), 1),
            "w1_count": int(cnt_w1),
            "w1_pct": round(100.0 * cnt_w1 / max(1, cnt), 1),
            "with_river_count": int(cnt_wr),
            "with_river_pct": round(100.0 * cnt_wr / max(1, cnt), 1),
            "tangle_count": int(cnt_tg),
            "tangle_pct": round(100.0 * cnt_tg / max(1, cnt), 1),
            "counter_river_count": int(cnt_cr),
            "counter_river_pct": round(100.0 * cnt_cr / max(1, cnt), 1),
            "med_stop_ticks": round(float(np.median(st_arr)), 1),
            "med_stop_atr": round(float(np.median(sa_arr)), 2),
            "med_len_pb": round(float(np.median(lp_arr)), 1),
        }

        for tf in TFS:
            stf = [e for e in sub if e["tf"] == tf]
            nb = max(1, bars_by_tf[tf])
            tf_pair_matrix[tf][pl] = {
                "count": len(stf),
                "rate_pct": round(100.0 * len(stf) / nb, 3),
                "readable": sum(1 for e in stf if e["readable"]),
                "shallow_pct": round(100.0 * sum(1 for e in stf if e["shallow_pos_vf"]) / max(1, len(stf)), 1),
            }

        for sym in sorted(ROOT_TO_NAME.keys()):
            ssym = [e for e in sub if e["sym"] == sym]
            sym_pair_matrix[sym][pl] = {
                "count": len(ssym),
                "readable": sum(1 for e in ssym if e["readable"]),
            }

    # Same-bar multi-pair overlap diagnostics
    n_unique_bar_side = len(same_bar_pairs)
    combo_hist: Dict[str, int] = defaultdict(int)
    for pls in same_bar_pairs.values():
        key = " + ".join(sorted(set(pls), key=lambda x: int(x.split("-")[0])))
        combo_hist[key] += 1

    # Small-to-large first-fluent-TF distribution
    first_raw_tf: Dict[str, int] = {tf: 0 for tf in TFS}
    first_readable_tf: Dict[str, int] = {tf: 0 for tf in TFS}
    sym_first_readable: Dict[str, Dict[str, int]] = {
        sym: {tf: 0 for tf in TFS} for sym in sorted(ROOT_TO_NAME.keys())
    }
    for (sym, _cts), tfset in close_ts_raw_tfs.items():
        for tf in TFS:
            if tf in tfset:
                first_raw_tf[tf] += 1
                break
    for (sym, _cts), tfset in close_ts_readable_tfs.items():
        for tf in TFS:
            if tf in tfset:
                first_readable_tf[tf] += 1
                sym_first_readable[sym][tf] += 1
                break

    return {
        "total_design_bars": int(total_design_bars),
        "bars_by_tf": bars_by_tf,
        "bars_by_sym": bars_by_sym,
        "pair_summary": pair_summary,
        "tf_pair_matrix": tf_pair_matrix,
        "sym_pair_matrix": sym_pair_matrix,
        "same_bar_unique_events": int(n_unique_bar_side),
        "same_bar_combo_hist": dict(sorted(combo_hist.items(), key=lambda kv: (-kv[1], kv[0]))),
        "first_fluent_raw_tf": first_raw_tf,
        "first_fluent_readable_tf": first_readable_tf,
        "sym_first_readable_tf": sym_first_readable,
        "events": all_events,
    }


# =====================================================================
# P3: Build & Verify Research Queue JSON (36 Spoiler-Free Cards)
# =====================================================================
def _to_queue_signal(
    ev: Dict[str, Any], sig_id: str, pair_role: str
) -> Dict[str, Any]:
    f = int(ev["f"])
    m = int(ev["m"])
    hm = sorted({3, f, m})
    kq_sym = ev["sym"] if str(ev["sym"]).startswith("KQ.i@") else f"KQ.i@{ev['sym']}"
    return {
        "signal_id": sig_id,
        "symbol": kq_sym,
        "contract_id": f"tianqin:{kq_sym}",
        "name": ev["name"],
        "timeframe": ev["tf"],
        "micro_tf": ev["tf"],
        "macro_tf": ev["tf"],
        "signal_time": int(ev["open_ts"]),
        "direction": ev["direction"],
        "pair_role": pair_role,
        "entry_price": round(float(ev["entry_price"]), 4),
        "sl_price": round(float(ev["sl_price"]), 4),
        "risk_points": round(float(ev["risk_points"]), 4),
        "tick_size": float(ev["tick_size"]),
        "stop_ticks": round(float(ev["stop_ticks"]), 2),
        "highlight_mas": {"micro": hm},
        "strategy_id": ev["strategy_id"],
        "metrics": {
            "strategy_id": ev["strategy_id"],
            "pair": ev["pair"],
            "wave_ord": int(ev["wave_ord"]),
            "shallow_pos_vf": bool(ev["shallow_pos_vf"]),
            "len_pb": int(ev["len_pb"]),
            "flips": int(ev["flips"]),
            "river_state": ev["river_state"],
            "stop_ticks": round(float(ev["stop_ticks"]), 2),
            "stop_atr": round(float(ev["stop_atr"]), 2),
            "atr_ticks": round(float(ev["atr_ticks"]), 2),
        },
    }


def build_and_verify_research_queue(
    events: List[Dict[str, Any]],
    anchors_res: Dict[str, Any],
    cost_table: Dict[str, Dict[str, float]],
) -> Dict[str, Any]:
    # 1) 4 representative anchor cards from native tianqin:KQ.i@* bars so ModelReviewStore loads cleanly
    anchor_cards: List[Tuple[Dict[str, Any], str]] = []
    anchor_targets = [
        ("DCE.jm", "15m", 1795122900, 1, "5-10", "[锚点·图1河内起弧] S-0607 焦煤15m多"),
        ("SHFE.ru", "5m", 1794391800, 1, "5-10", "[锚点·横走浅S正例] 橡胶5m多 19235"),
        ("SHFE.ru", "10m", 1794432600, 1, "10-20", "[走老反例诊断] 橡胶10m多 19519 (局部2MA成立·待第2步3MA防走老)"),
        ("GFEX.lc", "60m", 1761123600, 1, "10-20", "[锚点·图2慢档尺度] 碳酸锂60m多 S-0584"),
    ]
    ev_index: Dict[Tuple[str, str, int, int, str], Dict[str, Any]] = {
        (e["sym"], e["tf"], int(e["open_ts"]), int(e["side"]), e["pair"]): e
        for e in events
    }

    for sym, tf, open_ts, side, pl, role_txt in anchor_targets:
        ev = ev_index.get((sym, tf, int(open_ts), int(side), pl))
        if ev is None:
            raise RuntimeError(f"Missing anchor event in native design scan: {(sym, tf, open_ts, side, pl)}")
        anchor_cards.append((ev, role_txt))

    used_wave_keys = {(e["sym"], e["tf"], int(e["open_ts"]) // 7200) for e, _ in anchor_cards}

    # 2) 32 stratified blind-review cards: 4 pairs x 8 cards (4 long + 4 short; >= 3 shallow_pos_vf per pair; readable)
    rng = random.Random(20261121)
    sampled_cards: List[Tuple[Dict[str, Any], str]] = []
    strat_counts: Dict[str, Dict[str, int]] = {}

    for pair in PAIRS:
        pl = PAIR_LABELS[pair]
        pool = [
            e
            for e in events
            if e["pair"] == pl
            and e["readable"]
            and (e["sym"], e["tf"], int(e["open_ts"]) // 7200) not in used_wave_keys
        ]
        chosen_pair: List[Dict[str, Any]] = []
        chosen_tf_buckets = set()
        for side in (1, -1):
            side_pool = [e for e in pool if e["side"] == side]
            shallow_pool = [e for e in side_pool if e["shallow_pos_vf"]]
            bend_pool = [e for e in side_pool if not e["shallow_pos_vf"]]
            rng.shuffle(shallow_pool)
            rng.shuffle(bend_pool)

            # Pick 2 shallow + 2 bent per side (so each pair gets 4 long + 4 short, 4 shallow + 4 bent), preferring TF diversity
            side_picked: List[Dict[str, Any]] = []
            for sub_p, need in ((shallow_pool, 2), (bend_pool, 2)):
                # First pass prefer unseen TF
                for cand in sub_p:
                    if len([x for x in side_picked if x["shallow_pos_vf"] == cand["shallow_pos_vf"]]) >= need:
                        break
                    wk = (cand["sym"], cand["tf"], int(cand["open_ts"]) // 7200)
                    if wk in used_wave_keys:
                        continue
                    if cand["tf"] not in chosen_tf_buckets:
                        side_picked.append(cand)
                        used_wave_keys.add(wk)
                        chosen_tf_buckets.add(cand["tf"])
                # Fill remainder if needed
                for cand in sub_p:
                    if sum(1 for x in side_picked if x["shallow_pos_vf"] == (sub_p is shallow_pool)) >= need:
                        break
                    wk = (cand["sym"], cand["tf"], int(cand["open_ts"]) // 7200)
                    if wk in used_wave_keys or cand in side_picked:
                        continue
                    side_picked.append(cand)
                    used_wave_keys.add(wk)
                    chosen_tf_buckets.add(cand["tf"])
            chosen_pair.extend(side_picked)

        if len(chosen_pair) != 8:
            raise RuntimeError(f"Expected 8 stratified cards for {pl}, got {len(chosen_pair)}")

        for e in chosen_pair:
            style_tag = "横走浅S" if e["shallow_pos_vf"] else "弯谷S"
            role = f"{e['pair']}·{style_tag}·W{e['wave_ord']}·{e['tf']}"
            sampled_cards.append((e, role))

        strat_counts[pl] = {
            "total": len(chosen_pair),
            "long": sum(1 for x in chosen_pair if x["side"] == 1),
            "short": sum(1 for x in chosen_pair if x["side"] == -1),
            "shallow": sum(1 for x in chosen_pair if x["shallow_pos_vf"]),
            "bent": sum(1 for x in chosen_pair if not x["shallow_pos_vf"]),
            "tfs": sorted({x["tf"] for x in chosen_pair}, key=lambda x: TFS.index(x)),
        }

    all_selected = anchor_cards + sampled_cards
    signals: List[Dict[str, Any]] = []
    manifest_rows: List[Dict[str, Any]] = []
    for idx, (ev, role) in enumerate(all_selected, 1):
        sym_slug = ev["sym"].replace("KQ.i@", "").replace(".", "_")
        sig_id = f"R159_{ev['strategy_id']}_{sym_slug}_{ev['tf']}_{int(ev['open_ts'])}_{ev['direction']}"
        signals.append(_to_queue_signal(ev, sig_id, role))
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
        "note": "Run 159 Step-1 pure 2MA F2(f,m) zero-magic-number round-1 visual review (4 anchors + 32 stratified cards, D-59 spoiler-free positions=[])",
        "signals": signals,
        "positions": [],  # Strictly empty per D-59
    }

    QUEUE_PATH.parent.mkdir(parents=True, exist_ok=True)
    QUEUE_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    (RUN_DIR / "workbench_queue_run159_f2_round1.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (RUN_DIR / "queue_manifest.json").write_text(
        json.dumps(manifest_rows, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    # Verify via ModelReview.research_queue_card (all 36 cards load cleanly with R is None)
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
        "listed_in_store": bool(found_q),
        "listing_count": len(cards_listing.get("cards") or []),
        "verified_cards_loaded": int(verified_count),
        "stratified_breakdown": strat_counts,
        "manifest": manifest_rows,
    }


def main() -> None:
    t0 = time.time()
    cost_table = r123.load_full_cost_table()

    print("[P0] Running causal truncation, all-9-TF mirror symmetry, 2d alignment & core_v1...", flush=True)
    p0_res = run_p0_selfchecks(cost_table)
    print(f"[P0] result: {json.dumps(p0_res, ensure_ascii=False)}", flush=True)
    if not p0_res["p0_pass"]:
        raise RuntimeError(f"P0 FAILED: {p0_res}")

    print("[P1] Running 9 anchors + aging counterexample + full STR-V2-0012 snapshot recall...", flush=True)
    p1_res = _check_anchors_and_sample_library(cost_table)
    print(
        f"[P1] anchors expected_pm1={p1_res['anchor_expected_hits_pm1']}/{p1_res['anchor_positive_total']} "
        f"| library union_pm1={p1_res['str_v2_0012_recall']['union_pm1']}/{p1_res['str_v2_0012_recall']['valid_samples']} "
        f"({p1_res['str_v2_0012_recall']['union_pm1_pct']}%)",
        flush=True,
    )

    print("[P2] Scanning Design_2025_2026 across all 15 symbols x 9 native TFs (zero P&L)...", flush=True)
    p2_raw = scan_design_universe(cost_table)
    events = p2_raw.pop("events")
    counts_str = ", ".join(f"{k}: {v['count']}" for k, v in p2_raw["pair_summary"].items())
    print(
        f"[P2] design_bars={p2_raw['total_design_bars']} | counts={{ {counts_str} }}",
        flush=True,
    )

    print("[P3] Exporting & verifying 36 spoiler-free cards into research_queues/...", flush=True)
    p3_res = build_and_verify_research_queue(events, p1_res, cost_table)
    print(
        f"[P3] verified {p3_res['verified_cards_loaded']}/{p3_res['total_cards']} cards in {p3_res['queue_path']}",
        flush=True,
    )

    elapsed = round(time.time() - t0, 2)
    sha12 = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()[:12]

    results = {
        "run_id": 159,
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
    (RUN_DIR / "results.json").write_text(
        json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"DONE Run 159 in {elapsed}s (sha12={sha12})", flush=True)


if __name__ == "__main__":
    main()
