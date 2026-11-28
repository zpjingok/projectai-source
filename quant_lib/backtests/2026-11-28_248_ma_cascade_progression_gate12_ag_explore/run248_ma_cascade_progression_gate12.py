#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Run 248: D-78 Gate 1 + Gate 2 Explore — Scale-Invariant Multi-Genesis Sequential MA Cascade
Progression State Machine (`ma_cascade_progression_fsm/ma_cascade_v1.py`).

Tests ZPJ's `Option B` architecture (zero hardcoded cross-TF pairs, `D-68 / D-72 / D-75 / D-77 / D-78 / D-80`):
  `[盘整破箱 G0a ∪ 海龟汤圆弧翻转 G0b] -> 快线拉起 CS2 -> 20-35 初成轨 CS3(T1) -> 50/60 窄底 CS4(T2) -> 120/168 窄底 CS5(T3)`
  plus `CS6(T4)` Floor-Held Deep Squat Resumption and `is_late_exhaust` Late-Orbit Flux Inversion.

Strictly `Design_2025_2026 ONLY` (`15` standard Tianqin index contracts x `9` TFs `3m..1d` + `2d` +
`au/ag` diagnostic, `Val_Look = 0`, `MT4_Look = 0`, ZERO stop-loss / ZERO exit / ZERO account backtests).
"""
from __future__ import annotations

import ast
import datetime as dt
import gzip
import hashlib
import json
import multiprocessing as mp
import os
from pathlib import Path
import re
import subprocess
import sys
import time
import warnings
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

os.environ.setdefault("VECLIB_MAXIMUM_THREADS", "1")
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("OMP_NUM_THREADS", "1")
warnings.filterwarnings("ignore", category=RuntimeWarning)

RUN_ID = 248
RUN_DIR = Path(__file__).resolve().parent
ROOT = Path("/Users/zpjing/Downloads/ProjectAI/S_Research")

for _p in (ROOT, ROOT / "research-ui", ROOT / "live_monitor"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import data_adapter  # noqa: E402
from e08_backtest.core_v1.data import get_symbol_tick  # noqa: E402
from e08_backtest.core_v1.report import verify_report_numbers_in_json  # noqa: E402
from live_monitor.incubator.runner import _strict_close_ts  # noqa: E402
from quant_lib.entries.midtrend_orbit_scurve.midtrend_fast_s_v1 import (  # noqa: E402
    precompute_midtrend_fast_s_context,
)
from quant_lib.entries.s_curve.scurve_evolved_v2 import scan_scurve_evolved_v2  # noqa: E402
from quant_lib.regimes.kline_primitives.two_bar_k import scan_two_bar_k  # noqa: E402
from quant_lib.regimes.ma2035_orbit_fsm.ma2035_orbit_v2 import (  # noqa: E402
    STK_T0_NEUTRAL_CHOP,
    STK_T1_EARLY_2035_ONLY,
    STK_T2_SINGLE_FLOOR_ORBIT,
    STK_T3_DUAL_FLOOR_ORBIT,
    STK_T4_FLOOR_WITHOUT_2035,
    STK_T6_CONFLICT_COUNTER_FLOOR,
    precompute_four_layer_stack_v2_context,
)
from quant_lib.regimes.ma_cascade_progression_fsm.ma_cascade_v1 import (  # noqa: E402
    CASCADE_FORMULATIONS,
    CS3_EARLY_T1_ORBIT_LEAD,
    CS4_SINGLE_FLOOR_T2_UPGRADE,
    CS5_DUAL_FLOOR_T3_GRAND,
    CS6_T4_SQUAT_FLOOR_RESUME,
    GEN_BOTH,
    GEN_CONS_BREAKOUT,
    GEN_SWEEP_OR_ARC,
    precompute_ma_cascade_context,
    scan_ma_cascade_for_side,
)
from quant_lib.regimes.twin_ma_floor_fsm.v1 import compute_atr14, compute_sma  # noqa: E402

JSON_OUT = RUN_DIR / "result.json"
MD_OUT = RUN_DIR / "report.md"
MANIFEST_OUT = RUN_DIR / "samples_manifest.json"

DESIGN_START = 1735689600
DESIGN_END = 1795140000
WARMUP_SC = 200
WARMUP_FLOOR = 360
N_RAND_SEEDS = 20
HI_SNR_TICKS = 15

CONTRACTS_15: Tuple[str, ...] = (
    "KQ.i@CFFEX.IM",
    "KQ.i@CZCE.OI",
    "KQ.i@CZCE.SA",
    "KQ.i@CZCE.SH",
    "KQ.i@DCE.jm",
    "KQ.i@DCE.lh",
    "KQ.i@DCE.p",
    "KQ.i@GFEX.lc",
    "KQ.i@INE.sc",
    "KQ.i@SHFE.ao",
    "KQ.i@SHFE.br",
    "KQ.i@SHFE.ni",
    "KQ.i@SHFE.ru",
    "KQ.i@SHFE.sn",
    "KQ.i@SHFE.sp",
)
EXTRA_PRECIOUS_2: Tuple[str, ...] = ("KQ.i@SHFE.au", "KQ.i@SHFE.ag")

TFS_8: Tuple[str, ...] = ("5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d")
TFS_9: Tuple[str, ...] = ("3m", "5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d")
CORE_TFS: Tuple[str, ...] = ("15m", "30m", "60m", "120m", "240m", "1d")
SWING_TFS: Tuple[str, ...] = ("60m", "120m", "240m", "1d")
SMALL_TFS: Tuple[str, ...] = ("3m", "5m", "10m", "15m")
ALL_LOAD_TFS: Tuple[str, ...] = ("3m", "5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d", "2d", "4d", "8d")
PARENT_TFS: Tuple[str, ...] = ("15m", "30m", "60m", "120m", "240m", "1d", "2d", "4d", "8d")
TF_RANK: Dict[str, int] = {tf: i for i, tf in enumerate(ALL_LOAD_TFS)}

HTF_K_LO = 3.5
HTF_K_HI = 24.0

FM_SHORT: Tuple[Tuple[str, str], ...] = (
    ("F1", "F1_MilestoneRelay_Latch"),
    ("F2", "F2_CrossScale_FluxGradient"),
    ("F3", "F3_StrictSweepOrBox_Fresh"),
)

FROZEN_FILES: Dict[str, Path] = {
    "scurve_evolved_v2": ROOT / "quant_lib/entries/s_curve/scurve_evolved_v2.py",
    "scurve_tier_routed_exit_v1": ROOT / "quant_lib/exits/scurve_tier_routed_exit/v1.py",
    "two_bar_k": ROOT / "quant_lib/regimes/kline_primitives/two_bar_k.py",
    "ma355060_orbit_fsm_v1": ROOT / "quant_lib/regimes/ma355060_orbit_fsm/v1.py",
    "ma5060_dynamic_support_v1": ROOT / "quant_lib/regimes/ma5060_dynamic_support/v1.py",
    "twin_ma_floor_fsm_v1": ROOT / "quant_lib/regimes/twin_ma_floor_fsm/v1.py",
    "ma2035_orbit_v1": ROOT / "quant_lib/regimes/ma2035_orbit_fsm/ma2035_orbit_v1.py",
    "ma2035_orbit_v2": ROOT / "quant_lib/regimes/ma2035_orbit_fsm/ma2035_orbit_v2.py",
    "midtrend_fast_s_v1": ROOT / "quant_lib/entries/midtrend_orbit_scurve/midtrend_fast_s_v1.py",
    "orbit_rail_exit_v1": ROOT / "quant_lib/exits/orbit_rail_exit/orbit_rail_exit_v1.py",
    "orbit_rail_exit_v2": ROOT / "quant_lib/exits/orbit_rail_exit/orbit_rail_exit_v2.py",
    "ma_puff_shrink_fsm_v1": ROOT / "quant_lib/regimes/ma_puff_shrink_fsm/v1.py",
    "scurve_evo2_full_routed_5m_1d_v1": ROOT / "quant_lib/strategies/scurve_evo2_full_routed_5m_1d_v1.py",
    "scurve_evo2_full_routed_5m_1d_v2": ROOT / "quant_lib/strategies/scurve_evo2_full_routed_5m_1d_v2.py",
}
EXPECTED_SHA12: Dict[str, str] = {
    "scurve_evolved_v2": "9ce5cabe2cfb",
    "scurve_tier_routed_exit_v1": "08d62ae63ccb",
    "two_bar_k": "9b218bded52a",
    "ma355060_orbit_fsm_v1": "708f2861224b",
    "ma5060_dynamic_support_v1": "6a3363af0b38",
    "twin_ma_floor_fsm_v1": "e13ee9b030d4",
    "ma2035_orbit_v1": "5c18a08749e4",
    "ma2035_orbit_v2": "05f141327a60",
    "midtrend_fast_s_v1": "4931fa2e463d",
    "orbit_rail_exit_v1": "46bd8a8ca167",
    "orbit_rail_exit_v2": "f21eb492e5d7",
    "ma_puff_shrink_fsm_v1": "94bc5cd59cef",
    "scurve_evo2_full_routed_5m_1d_v1": "8ee37272c799",
    "scurve_evo2_full_routed_5m_1d_v2": "d74e0f7b076a",
}


def _sha12(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:12]


def _fmt_chart_t(ts: int) -> str:
    return dt.datetime.fromtimestamp(int(ts), dt.timezone.utc).strftime("%Y-%m-%d %H:%M")


def _utc_ts(s: str) -> int:
    return int(dt.datetime.strptime(s.strip(), "%Y-%m-%d %H:%M").replace(tzinfo=dt.timezone.utc).timestamp())


def _det_seed(tag: str, seed_idx: int) -> int:
    return int.from_bytes(hashlib.blake2b(f"{tag}|{seed_idx}".encode("utf-8"), digest_size=8).digest(), "little")


def _dedup_min_gap(rows: Sequence[Dict[str, Any]], min_gap: int = 20) -> List[Dict[str, Any]]:
    by_bucket: Dict[Tuple[str, str, int], List[Dict[str, Any]]] = {}
    for r in rows:
        by_bucket.setdefault((r["sym"], r["tf"], int(r["eval_dir"])), []).append(r)
    kept: List[Dict[str, Any]] = []
    for grp in by_bucket.values():
        grp.sort(key=lambda x: int(x["j_local"]))
        last_j = -(10**9)
        for r in grp:
            j = int(r["j_local"])
            if j - last_j >= min_gap:
                kept.append(r)
                last_j = j
    return kept


def _agg(rows: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    n = len(rows)
    if n == 0:
        return {
            "n": 0,
            "ret3_2t": 0.0,
            "ret5_2t": 0.0,
            "ret10_2t": 0.0,
            "ret20_2t": 0.0,
            "ret20_1t": 0.0,
            "ret20_gross": 0.0,
            "mfe20": 0.0,
            "mae20": 0.0,
            "wr20_2t": 0.0,
        }
    r3 = np.array([r["ret3_2t"] for r in rows], dtype=np.float64)
    r5 = np.array([r["ret5_2t"] for r in rows], dtype=np.float64)
    r10 = np.array([r["ret10_2t"] for r in rows], dtype=np.float64)
    r20_2t = np.array([r["ret20_2t"] for r in rows], dtype=np.float64)
    r20_1t = np.array([r["ret20_1t"] for r in rows], dtype=np.float64)
    r20_g = np.array([r["ret20_gross"] for r in rows], dtype=np.float64)
    mfe = np.array([r["mfe20"] for r in rows], dtype=np.float64)
    mae = np.array([r["mae20"] for r in rows], dtype=np.float64)
    return {
        "n": int(n),
        "ret3_2t": round(float(np.mean(r3)), 4),
        "ret5_2t": round(float(np.mean(r5)), 4),
        "ret10_2t": round(float(np.mean(r10)), 4),
        "ret20_2t": round(float(np.mean(r20_2t)), 4),
        "ret20_1t": round(float(np.mean(r20_1t)), 4),
        "ret20_gross": round(float(np.mean(r20_g)), 4),
        "mfe20": round(float(np.mean(mfe)), 4),
        "mae20": round(float(np.mean(mae)), 4),
        "wr20_2t": round(float(np.mean(r20_2t > 0.0) * 100.0), 2),
    }


def _subset_stats(
    rows: Sequence[Dict[str, Any]],
    uncond_sums: Optional[np.ndarray] = None,
    uncond_cnt: int = 0,
    samegate_sums: Optional[np.ndarray] = None,
    samegate_cnt: int = 0,
) -> Dict[str, Any]:
    all_st = _agg(rows)
    h1_st = _agg([r for r in rows if r["half"] == 1])
    h2_st = _agg([r for r in rows if r["half"] == 2])
    d20_st = _agg(_dedup_min_gap(rows, 20))
    out: Dict[str, Any] = {
        **all_st,
        "half1_n": h1_st["n"],
        "half1_ret20_2t": h1_st["ret20_2t"],
        "half2_n": h2_st["n"],
        "half2_ret20_2t": h2_st["ret20_2t"],
        "dedup20_n": d20_st["n"],
        "dedup20_ret20_2t": d20_st["ret20_2t"],
    }
    if uncond_sums is not None and uncond_cnt > 0 and all_st["n"] > 0:
        sm = uncond_sums / float(uncond_cnt)
        rm = float(np.mean(sm))
        out["uncond_rand_2t"] = round(rm, 4)
        out["delta_uncond_rand_2t"] = round(float(all_st["ret20_2t"] - rm), 4)
        out["beat_uncond_seeds"] = int(np.sum(all_st["ret20_2t"] > sm))
    else:
        out["uncond_rand_2t"] = 0.0
        out["delta_uncond_rand_2t"] = 0.0
        out["beat_uncond_seeds"] = 0

    if samegate_sums is not None and samegate_cnt > 0 and all_st["n"] > 0:
        sg = samegate_sums / float(samegate_cnt)
        rg = float(np.mean(sg))
        out["samegate_rand_2t"] = round(rg, 4)
        out["delta_samegate_rand_2t"] = round(float(all_st["ret20_2t"] - rg), 4)
        out["beat_samegate_seeds"] = int(np.sum(all_st["ret20_2t"] > sg))
    else:
        out["samegate_rand_2t"] = 0.0
        out["delta_samegate_rand_2t"] = 0.0
        out["beat_samegate_seeds"] = 0
    return out


def _make_row(
    sym: str,
    tf: str,
    j: int,
    eval_dir: int,
    mid_local_j: int,
    t_sub: np.ndarray,
    h0: np.ndarray,
    l0: np.ndarray,
    c0: np.ndarray,
    atr: np.ndarray,
    tick: float,
    extra: Optional[Dict[str, Any]] = None,
) -> Optional[Dict[str, Any]]:
    if j < 0 or j + 20 >= len(c0):
        return None
    bt = int(t_sub[j])
    if bt < DESIGN_START or bt > DESIGN_END:
        return None
    a = float(atr[j])
    if not np.isfinite(a) or a <= 0.0:
        return None
    c1t = 1.0 * tick
    c2t = 2.0 * tick
    raw3 = float(eval_dir * (c0[j + 3] - c0[j]))
    raw5 = float(eval_dir * (c0[j + 5] - c0[j]))
    raw10 = float(eval_dir * (c0[j + 10] - c0[j]))
    raw20 = float(eval_dir * (c0[j + 20] - c0[j]))
    if eval_dir == 1:
        mfe20 = float((np.max(h0[j + 1 : j + 21] - c0[j]) - c2t) / a)
        mae20 = float((np.min(l0[j + 1 : j + 21] - c0[j]) - c2t) / a)
    else:
        mfe20 = float((np.max(c0[j] - l0[j + 1 : j + 21]) - c2t) / a)
        mae20 = float((np.min(c0[j] - h0[j + 1 : j + 21]) - c2t) / a)
    row: Dict[str, Any] = {
        "sym": sym,
        "tf": tf,
        "eval_dir": int(eval_dir),
        "j_local": int(j),
        "ts": bt,
        "half": 1 if j <= mid_local_j else 2,
        "atr_ticks": float(a / max(tick, 1e-12)),
        "hi_snr": bool((a / max(tick, 1e-12)) >= float(HI_SNR_TICKS)),
        "ret3_2t": (raw3 - c2t) / a,
        "ret5_2t": (raw5 - c2t) / a,
        "ret10_2t": (raw10 - c2t) / a,
        "ret20_2t": (raw20 - c2t) / a,
        "ret20_1t": (raw20 - c1t) / a,
        "ret20_gross": raw20 / a,
        "mfe20": mfe20,
        "mae20": mae20,
    }
    if extra:
        row.update(extra)
    return row


def _load_sliced_design(sym: str, tf: str) -> Dict[str, Any]:
    try:
        bs = list(data_adapter.bars(ROOT, sym, tf, limit=100000, contract_id=f"tianqin:{sym}")["bars"])
    except Exception:
        return {"ok": False, "bars_design": 0, "max_ts": 0}
    if not bs:
        return {"ok": False, "bars_design": 0, "max_ts": 0}
    for b in bs:
        b["is_complete"] = True
        b["gap_before"] = False
    ts_all = np.array([int(b["time"]) for b in bs], dtype=np.int64)
    in_design = np.where((ts_all >= DESIGN_START) & (ts_all <= DESIGN_END))[0]
    if len(in_design) < 30:
        return {"ok": False, "bars_design": int(len(in_design)), "max_ts": int(ts_all[-1])}
    first_d = int(in_design[0])
    last_d = int(in_design[-1])

    off_sc = max(0, first_d - WARMUP_SC)
    off_fl = max(0, first_d - WARMUP_FLOOR)
    delta_fl = off_sc - off_fl

    sub_sc = bs[off_sc : last_d + 1]
    sub_fl = bs[off_fl : last_d + 1]
    t_sub = ts_all[off_sc : last_d + 1]
    t_close = np.array([int(_strict_close_ts(b, tf)) for b in sub_sc], dtype=np.int64)
    t_close_mono = np.maximum.accumulate(t_close)
    return {
        "ok": True,
        "bars_design": int(len(in_design)),
        "max_ts": int(ts_all[-1]),
        "sub_sc": sub_sc,
        "sub_fl": sub_fl,
        "delta_fl": int(delta_fl),
        "ts_sub": t_sub,
        "ts_close": t_close,
        "ts_close_mono": t_close_mono,
        "min_local_j": int(first_d - off_sc),
        "mid_local_j": int((first_d - off_sc) + (last_d - first_d) // 2),
    }


def _is_v1_htf_tb2_vetoed(
    jv: int,
    side: int,
    child_times_open: np.ndarray,
    child_times_c: np.ndarray,
    parent_tb2_list: List[Dict[str, Any]],
) -> bool:
    tc = int(child_times_c[jv])
    opp = -int(side)
    for pctx in parent_tb2_list:
        j_p = int(np.searchsorted(pctx["times_c_mono"], tc, side="right")) - 1
        if j_p < 0:
            continue
        t_ov = max(int(child_times_open[0]), int(pctx["times_open"][0]))
        c_lo = int(np.searchsorted(child_times_open, t_ov, side="left"))
        p_lo = int(np.searchsorted(pctx["times_open"], t_ov, side="left"))
        n_c = jv - c_lo + 1
        n_p = j_p - p_lo + 1
        if n_p < 10 or n_c <= 0:
            continue
        k_ratio = float(n_c) / float(n_p)
        if HTF_K_LO <= k_ratio <= HTF_K_HI:
            lo_p = max(0, j_p - 2)
            if bool(np.any(pctx["tb2_mask"][opp][lo_p : j_p + 1])):
                return True
    return False


def _extract_cascade_tags_at_j(cctx: Dict[str, Any], j_fl: int, sd: int) -> Dict[str, Any]:
    s_d = cctx["stack_v2_ctx"]["stack_by_form"]["F2_LinearParallel_Channel"][sd]
    tags: Dict[str, Any] = {
        "raw_tier": int(s_d["stack_tier"][j_fl]),
        "raw_stk_t23": bool(s_d["is_stacked_trend"][j_fl]),
    }
    for short, full in FM_SHORT:
        cd = cctx["by_form"][full][sd]
        tags[f"cs_{short}"] = int(cd["cascade_state"][j_fl])
        tags[f"gen_{short}"] = int(cd["genesis_kind"][j_fl])
        tags[f"fresh_{short}"] = bool(cd["is_fresh_cascade"][j_fl])
        tags[f"ft23_{short}"] = bool(cd["is_fresh_t2_t3"][j_fl])
        tags[f"et1_{short}"] = bool(cd["is_early_t1_lead"][j_fl])
        tags[f"sq4_{short}"] = bool(cd["is_t4_squat_resume"][j_fl])
        tags[f"late_{short}"] = bool(cd["is_late_exhaust"][j_fl])
    return tags


def _process_symbol(sym: str) -> Dict[str, Any]:
    try:
        tick = float(get_symbol_tick(sym))
    except KeyError:
        tick = 1.0
    min_atr = 1.0 * tick

    tf_cache: Dict[str, Dict[str, Any]] = {}
    max_ts_by_tf: Dict[str, int] = {}
    bars_design_9tf = 0

    for tf in ALL_LOAD_TFS:
        loaded = _load_sliced_design(sym, tf)
        max_ts_by_tf[tf] = int(loaded.get("max_ts", 0))
        if not loaded["ok"]:
            continue
        if tf in TFS_9:
            bars_design_9tf += int(loaded["bars_design"])
        sub_sc = loaded["sub_sc"]
        sub_fl = loaded["sub_fl"]
        delta_fl = loaded["delta_fl"]
        t_sub = loaded["ts_sub"]
        min_j = int(loaded["min_local_j"])
        n = len(sub_sc)

        o = np.array([float(b["open"]) for b in sub_sc], dtype=np.float64)
        h = np.array([float(b["high"]) for b in sub_sc], dtype=np.float64)
        l = np.array([float(b["low"]) for b in sub_sc], dtype=np.float64)
        c = np.array([float(b["close"]) for b in sub_sc], dtype=np.float64)
        p0 = float(c[0])
        h0, l0, c0 = h - p0, l - p0, c - p0
        atr = compute_atr14(h0, l0, c0)

        elig_mask = np.zeros(n, dtype=bool)
        if tf in (*TFS_9, "2d") and n > min_j + 20:
            elig_mask[min_j : n - 20] = (
                (t_sub[min_j : n - 20] >= DESIGN_START)
                & (t_sub[min_j : n - 20] <= DESIGN_END)
                & np.isfinite(atr[min_j : n - 20])
                & (atr[min_j : n - 20] >= min_atr)
            )
        elig_idx = np.where(elig_mask)[0]

        tb2_mask = {1: np.zeros(n, dtype=bool), -1: np.zeros(n, dtype=bool)}
        if tf in PARENT_TFS and n >= 25:
            hits_tb2 = scan_two_bar_k(
                sub_sc, sym, mode="TB2_SweepReclaim", require_ma_interact=True, apply_cooldown=False
            )
            for hv in hits_tb2:
                idx_h = int(hv["sig_idx"])
                if 0 <= idx_h < n:
                    tb2_mask[int(hv["side"])][idx_h] = True

        if tf in (*TFS_9, "2d"):
            o_fl = np.array([float(b["open"]) for b in sub_fl], dtype=np.float64)
            h_fl = np.array([float(b["high"]) for b in sub_fl], dtype=np.float64)
            l_fl = np.array([float(b["low"]) for b in sub_fl], dtype=np.float64)
            c_fl = np.array([float(b["close"]) for b in sub_fl], dtype=np.float64)
            casc_ctx = precompute_ma_cascade_context(o_fl, h_fl, l_fl, c_fl)
            mt_ctx = precompute_midtrend_fast_s_context(o, h, l, c)
            sc_res = scan_scurve_evolved_v2(o, h, l, c, times=t_sub, mode="full_ab_it") if tf in (*TFS_8, "2d") else None
        else:
            casc_ctx = None
            mt_ctx = None
            sc_res = None

        tf_cache[tf] = {
            **loaded,
            "n": n,
            "o": o,
            "h": h,
            "l": l,
            "c": c,
            "delta_fl": delta_fl,
            "h0": h0,
            "l0": l0,
            "c0": c0,
            "atr": atr,
            "elig_mask": elig_mask,
            "elig_idx": elig_idx,
            "tb2_mask": tb2_mask,
            "casc_ctx": casc_ctx,
            "mt_ctx": mt_ctx,
            "sc_res": sc_res,
        }

    sc_rows: List[Dict[str, Any]] = []
    fast_s_rows: List[Dict[str, Any]] = []
    rand_sums: Dict[str, np.ndarray] = {}
    rand_cnts: Dict[str, int] = {}

    def _acc_pool_rand(tag_key: str, pool_idx_by_sd: Dict[int, np.ndarray], dir_cnts: Dict[int, int], tf_tag: str) -> None:
        tot = dir_cnts[1] + dir_cnts[-1]
        if tot <= 0:
            return
        arr = rand_sums.setdefault(tag_key, np.zeros(N_RAND_SEEDS, dtype=np.float64))
        effective_tot = 0
        for sd_r, k_cnt in dir_cnts.items():
            p_idx = pool_idx_by_sd[sd_r]
            if k_cnt > 0 and len(p_idx) > 0:
                effective_tot += k_cnt
        if effective_tot <= 0:
            return
        rand_cnts[tag_key] = rand_cnts.get(tag_key, 0) + effective_tot
        for s_i in range(N_RAND_SEEDS):
            rng = np.random.default_rng(_det_seed(f"{sym}|{tf_tag}|{tag_key}", s_i))
            for sd_r, k_cnt in dir_cnts.items():
                p_vals = pool_idx_by_sd[sd_r]
                if k_cnt > 0 and len(p_vals) > 0:
                    picks = rng.choice(len(p_vals), size=k_cnt, replace=(len(p_vals) < k_cnt))
                    arr[s_i] += float(np.sum(p_vals[picks]))

    for tf in (*TFS_9, "2d"):
        cd = tf_cache.get(tf)
        if cd is None or len(cd["elig_idx"]) == 0 or cd["casc_ctx"] is None:
            continue
        t_sub = cd["ts_sub"]
        t_close = cd["ts_close"]
        mid_j = cd["mid_local_j"]
        delta_fl = cd["delta_fl"]
        h0, l0, c0, atr = cd["h0"], cd["l0"], cd["c0"], cd["atr"]
        elig_mask, elig_idx = cd["elig_mask"], cd["elig_idx"]
        casc_ctx = cd["casc_ctx"]
        mt_ctx = cd["mt_ctx"]

        def _ret20_at_indices(idx_arr: np.ndarray, sd_val: int) -> np.ndarray:
            if len(idx_arr) == 0:
                return np.empty(0, dtype=np.float64)
            if sd_val == 1:
                return ((c0[idx_arr + 20] - c0[idx_arr]) - 2.0 * tick) / atr[idx_arr]
            return ((c0[idx_arr] - c0[idx_arr + 20]) - 2.0 * tick) / atr[idx_arr]

        uncond_pool = {1: _ret20_at_indices(elig_idx, 1), -1: _ret20_at_indices(elig_idx, -1)}

        parent_tb2_list: List[Dict[str, Any]] = []
        c_rank = TF_RANK[tf]
        for tf_p in PARENT_TFS:
            if TF_RANK[tf_p] <= c_rank:
                continue
            pd = tf_cache.get(tf_p)
            if pd is not None and pd["n"] >= 20:
                parent_tb2_list.append({
                    "tf_p": tf_p,
                    "times_open": pd["ts_sub"],
                    "times_c_mono": pd["ts_close_mono"],
                    "tb2_mask": pd["tb2_mask"],
                })

        evo2_near_mask = {1: np.zeros(cd["n"], dtype=bool), -1: np.zeros(cd["n"], dtype=bool)}
        if cd["sc_res"] is not None:
            for ev in cd["sc_res"]["events"]:
                ji = int(ev["j"])
                sd = int(ev["side"])
                if 0 <= ji < cd["n"]:
                    evo2_near_mask[sd][max(0, ji - 3) : min(cd["n"], ji + 4)] = True
                if not (0 <= ji < cd["n"] and elig_mask[ji]):
                    continue
                tname = str(ev.get("evo_tier_name", ""))
                grp = "Gold_Core" if tname in ("TIER_A_V2_ALIGNED", "TIER_C_IT_REFINED") else "Tier_B"
                v1_veto = _is_v1_htf_tb2_vetoed(ji, sd, t_sub, t_close, parent_tb2_list) if grp == "Gold_Core" else False
                tags = _extract_cascade_tags_at_j(casc_ctx, ji + delta_fl, sd)
                tags.update({"scale": str(ev["scale"]), "grp": grp, "v2_kept": not v1_veto})
                r_sc = _make_row(sym, tf, ji, sd, mid_j, t_sub, h0, l0, c0, atr, tick, tags)
                if r_sc is not None:
                    sc_rows.append(r_sc)

        # Non-Evo2 `FastS_GK` (`SMA5_GK ∪ SMA10_SYNC_GK` from `midtrend_fast_s_v1`, zero SL called)
        cnt_f2_fresh = {1: 0, -1: 0}
        cnt_raw_t3 = {1: 0, -1: 0}
        cnt_f2_et1_sq4 = {1: 0, -1: 0}
        f2_fresh_pool: Dict[int, np.ndarray] = {}
        raw_t3_pool: Dict[int, np.ndarray] = {}
        f2_et1_sq4_pool: Dict[int, np.ndarray] = {}

        for sd in (1, -1):
            d_f2_sub = casc_ctx["by_form"]["F2_CrossScale_FluxGradient"][sd]
            stk_sub = casc_ctx["stack_v2_ctx"]["stack_by_form"]["F2_LinearParallel_Channel"][sd]

            fresh_local = d_f2_sub["is_fresh_cascade"][delta_fl : delta_fl + cd["n"]] & (~evo2_near_mask[sd]) & elig_mask
            t3_local = (stk_sub["stack_tier"][delta_fl : delta_fl + cd["n"]] == STK_T3_DUAL_FLOOR_ORBIT) & (~evo2_near_mask[sd]) & elig_mask
            et1_sq4_local = (
                (d_f2_sub["is_early_t1_lead"] | d_f2_sub["is_t4_squat_resume"])[delta_fl : delta_fl + cd["n"]]
                & (~evo2_near_mask[sd])
                & elig_mask
            )
            f2_fresh_pool[sd] = _ret20_at_indices(np.where(fresh_local)[0], sd)
            raw_t3_pool[sd] = _ret20_at_indices(np.where(t3_local)[0], sd)
            f2_et1_sq4_pool[sd] = _ret20_at_indices(np.where(et1_sq4_local)[0], sd)

            m5 = mt_ctx["by_side"][sd]["sma5_gk"]
            m10 = mt_ctx["by_side"][sd]["sma10_sync_gk"]
            m_union = (m5 | m10) & (~evo2_near_mask[sd]) & elig_mask
            for ji in np.where(m_union)[0]:
                ji_int = int(ji)
                tags = _extract_cascade_tags_at_j(casc_ctx, ji_int + delta_fl, sd)
                tags["has_sma5"] = bool(m5[ji_int])
                tags["has_sma10"] = bool(m10[ji_int])
                r_fs = _make_row(sym, tf, ji_int, sd, mid_j, t_sub, h0, l0, c0, atr, tick, tags)
                if r_fs is not None:
                    fast_s_rows.append(r_fs)
                    if tags["fresh_F2"]:
                        cnt_f2_fresh[sd] += 1
                    if tags["raw_tier"] == STK_T3_DUAL_FLOOR_ORBIT:
                        cnt_raw_t3[sd] += 1
                    if tags["et1_F2"] or tags["sq4_F2"]:
                        cnt_f2_et1_sq4[sd] += 1

        if tf in TFS_8:
            _acc_pool_rand("All8TF_Uncond_FreshF2", uncond_pool, cnt_f2_fresh, tf)
            _acc_pool_rand("All8TF_SameGate_FreshF2", f2_fresh_pool, cnt_f2_fresh, tf)
            _acc_pool_rand("All8TF_Uncond_RawT3", uncond_pool, cnt_raw_t3, tf)
            _acc_pool_rand("All8TF_SameGate_RawT3", raw_t3_pool, cnt_raw_t3, tf)
            _acc_pool_rand("All8TF_Uncond_ET1SQ4", uncond_pool, cnt_f2_et1_sq4, tf)
            _acc_pool_rand("All8TF_SameGate_ET1SQ4", f2_et1_sq4_pool, cnt_f2_et1_sq4, tf)
        if tf in SWING_TFS:
            _acc_pool_rand("Swing_Uncond_FreshF2", uncond_pool, cnt_f2_fresh, tf)
            _acc_pool_rand("Swing_SameGate_FreshF2", f2_fresh_pool, cnt_f2_fresh, tf)
            _acc_pool_rand("Swing_Uncond_RawT3", uncond_pool, cnt_raw_t3, tf)
            _acc_pool_rand("Swing_SameGate_RawT3", raw_t3_pool, cnt_raw_t3, tf)

    return {
        "sym": sym,
        "bars_design_9tf": bars_design_9tf,
        "max_ts_by_tf": max_ts_by_tf,
        "sc_rows": sc_rows,
        "fast_s_rows": fast_s_rows,
        "rand_sums": {k: v.tolist() for k, v in rand_sums.items()},
        "rand_cnts": rand_cnts,
    }


def _load_sample_bars_with_fallback(sid: str) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    sdir = ROOT / "strategy-research-v2/STR-V2-0015_行情演变研究_NiceTrend/系统记录/samples"
    meta = json.loads((sdir / f"{sid}.json").read_text(encoding="utf-8"))
    segs = meta.get("ma_segments") or []
    t_min = min((int(s["start_time"]) for s in segs), default=0)
    t_max = max((int(s["end_time"]) for s in segs), default=0)
    snap_rel = meta.get("snapshot_path", "")
    if snap_rel:
        snap_p = ROOT / snap_rel
        if snap_p.exists():
            raw = json.loads(snap_p.read_text(encoding="utf-8"))
            if isinstance(raw, dict) and "sha256" in raw and "bars" not in raw:
                gz_p = ROOT / f"strategy-research-v2/_objects/datasets/v1/sha256/{raw['sha256']}.json.gz"
                with gzip.open(gz_p, "rt", encoding="utf-8") as fh:
                    raw = json.loads(fh.read())
            bars = raw.get("bars") or []
            if bars and (t_max == 0 or (int(bars[0]["time"]) <= t_min and int(bars[-1]["time"]) >= t_max)):
                return meta, bars
    cid = meta["contract_id"]
    sym = cid.split(":", 1)[1] if ":" in cid else cid
    bars = data_adapter.bars(ROOT, sym, meta["timeframe"], limit=12000, contract_id=cid)["bars"]
    return meta, bars


def _run_gate1_audit() -> Dict[str, Any]:
    sids_13 = (
        "S-0001", "S-0002", "S-0003", "S-0004", "S-0010",
        "S-0405", "S-0506", "S-0694", "S-0698", "S-0709",
        "S-0754", "S-0756", "S-0758",
    )
    sample_rows: List[Dict[str, Any]] = []
    hits_13 = {short: 0 for short, _ in FM_SHORT}
    opp_fp_13 = {short: 0 for short, _ in FM_SHORT}

    for sid in sids_13:
        meta, bars = _load_sample_bars_with_fallback(sid)
        ts = np.array([int(b["time"]) for b in bars], dtype=np.int64)
        o = np.array([float(b["open"]) for b in bars], dtype=np.float64)
        h = np.array([float(b["high"]) for b in bars], dtype=np.float64)
        l = np.array([float(b["low"]) for b in bars], dtype=np.float64)
        c = np.array([float(b["close"]) for b in bars], dtype=np.float64)
        sd = 1 if meta["evolution_direction"] == "long" else -1
        s20 = [s for s in meta["ma_segments"] if s["period"] == 20]
        s35 = [s for s in meta["ma_segments"] if s["period"] == 35]
        t0 = max(min(int(s["start_time"]) for s in s20), min(int(s["start_time"]) for s in s35))
        t1 = min(max(int(s["end_time"]) for s in s20), max(int(s["end_time"]) for s in s35))
        idx = np.where((ts >= t0) & (ts <= t1))[0]
        i0, i1 = int(idx[0]), int(idx[-1])
        sl = slice(i0, i1 + 1)

        cctx = precompute_ma_cascade_context(o, h, l, c)
        by_fm: Dict[str, Any] = {}
        for short, full in FM_SHORT:
            d_s = scan_ma_cascade_for_side(cctx, sd, formulation=full)
            d_o = scan_ma_cascade_for_side(cctx, -sd, formulation=full)
            act = int(np.sum(d_s["is_any_cascade_active"][sl]))
            opp = int(np.sum(d_o["is_ordered_cascade"][sl] & (d_o["cascade_state"][sl] >= 4)))
            if act >= 12:
                hits_13[short] += 1
            opp_fp_13[short] += opp
            gk_vals = set(int(x) for x in d_s["genesis_kind"][sl] if int(x) > 0)
            by_fm[short] = {
                "active_bars": act,
                "cs3_t1": int(np.sum(d_s["cascade_state"][sl] == CS3_EARLY_T1_ORBIT_LEAD)),
                "cs4_t2": int(np.sum(d_s["cascade_state"][sl] == CS4_SINGLE_FLOOR_T2_UPGRADE)),
                "cs5_t3": int(np.sum(d_s["cascade_state"][sl] == CS5_DUAL_FLOOR_T3_GRAND)),
                "cs6_t4": int(np.sum(d_s["cascade_state"][sl] == CS6_T4_SQUAT_FLOOR_RESUME)),
                "late_exhaust": int(np.sum(d_s["is_late_exhaust"][sl])),
                "has_cons_g0a": bool((GEN_CONS_BREAKOUT in gk_vals) or (GEN_BOTH in gk_vals)),
                "has_arc_g0b": bool((GEN_SWEEP_OR_ARC in gk_vals) or (GEN_BOTH in gk_vals)),
                "opp_fp": opp,
            }
        sample_rows.append({
            "sid_clean": sid.replace("-", "_"),
            "sym": meta["contract_id"].split(":")[-1].replace("-", "_"),
            "tf": meta["timeframe"],
            "n_bars": int(i1 - i0 + 1),
            "by_fm": by_fm,
        })

    # 7 ZPJ Evolution / Multi-Genesis Windows
    evo_specs = (
        ("SSE_000852_1m", "SSE.000852", "1m", "2026-11-26 13:26", "2026-11-27 14:01", 1),
        ("LC_15m_Wave1", "KQ.i@GFEX.lc", "15m", "2025-10-16 09:30", "2025-10-17 14:00", 1),
        ("LC_s60m_Relay", "KQ.i@GFEX.lc", "s60m", "2025-10-16 10:00", "2025-10-31 10:00", 1),
        ("SN_P_1m_Full", "SHFE.sn2612P350000", "1m", "2026-11-05 22:28", "2026-11-06 00:08", 1),
        ("SN_P_3m_Early", "SHFE.sn2612P350000", "3m", "2026-11-05 22:33", "2026-11-06 00:12", 1),
        ("MO_C_1m_Squat", "CFFEX.MO2612-C-6000", "1m", "2026-11-26 14:49", "2026-11-27 14:58", 1),
        ("MO_C_3m_Full", "CFFEX.MO2612-C-6000", "3m", "2026-11-27 10:18", "2026-11-27 14:57", 1),
    )
    evo_rows: List[Dict[str, Any]] = []
    hits_7 = {short: 0 for short, _ in FM_SHORT}
    for tag, sym, tf, s0, s1, sd in evo_specs:
        bs = list(data_adapter.bars(ROOT, sym, tf, limit=25000, contract_id=f"tianqin:{sym}")["bars"])
        ts = np.array([int(b["time"]) for b in bs], dtype=np.int64)
        idx = np.where((ts >= _utc_ts(s0)) & (ts <= _utc_ts(s1)))[0]
        i0, i1 = int(idx[0]), int(idx[-1])
        lo = max(0, i0 - 420)
        sub = bs[lo : i1 + 5]
        sl = slice(i0 - lo, i1 - lo + 1)
        cctx = precompute_ma_cascade_context(
            [b["open"] for b in sub], [b["high"] for b in sub], [b["low"] for b in sub], [b["close"] for b in sub]
        )
        by_fm_e: Dict[str, Any] = {}
        for short, full in FM_SHORT:
            d_s = scan_ma_cascade_for_side(cctx, sd, formulation=full)
            act = int(np.sum(d_s["is_any_cascade_active"][sl]))
            if act >= 8:
                hits_7[short] += 1
            gk_vals = set(int(x) for x in d_s["genesis_kind"][sl] if int(x) > 0)
            by_fm_e[short] = {
                "active_bars": act,
                "cs3_t1": int(np.sum(d_s["cascade_state"][sl] == CS3_EARLY_T1_ORBIT_LEAD)),
                "cs4_t2": int(np.sum(d_s["cascade_state"][sl] == CS4_SINGLE_FLOOR_T2_UPGRADE)),
                "cs5_t3": int(np.sum(d_s["cascade_state"][sl] == CS5_DUAL_FLOOR_T3_GRAND)),
                "cs6_t4": int(np.sum(d_s["cascade_state"][sl] == CS6_T4_SQUAT_FLOOR_RESUME)),
                "has_cons_g0a": bool((GEN_CONS_BREAKOUT in gk_vals) or (GEN_BOTH in gk_vals)),
                "has_arc_g0b": bool((GEN_SWEEP_OR_ARC in gk_vals) or (GEN_BOTH in gk_vals)),
            }
        evo_rows.append({
            "tag": tag,
            "sym_clean": sym.replace("-", "_"),
            "tf": tf,
            "n_bars": int(i1 - i0 + 1),
            "by_fm": by_fm_e,
        })

    # Exact 9 pre-trend sideways chop boxes (`645` bars)
    sids_chop_10 = ["S-0436", "S-0688", "S-0694", "S-0696", "S-0698", "S-0700", "S-0702", "S-0705", "S-0707", "S-0709"]
    chop_summary: Dict[str, Any] = {}
    for short, full in FM_SHORT:
        tot_chop = 0
        fp_raw_t1 = 0
        fp_cs3_t1 = 0
        fp_cs6_t4 = 0
        fp_fresh_all = 0
        for sid in sids_chop_10:
            meta, bars = _load_sample_bars_with_fallback(sid)
            o = np.array([float(b["open"]) for b in bars], dtype=np.float64)
            h = np.array([float(b["high"]) for b in bars], dtype=np.float64)
            l = np.array([float(b["low"]) for b in bars], dtype=np.float64)
            c = np.array([float(b["close"]) for b in bars], dtype=np.float64)
            cctx = precompute_ma_cascade_context(o, h, l, c)
            sctx = cctx["stack_v2_ctx"]
            t2i = {int(b["time"]): i for i, b in enumerate(bars)}
            s35s = sorted([s for s in meta["ma_segments"] if s["period"] == 35], key=lambda x: x["start_time"])
            s50s = sorted([s for s in meta["ma_segments"] if s["period"] == 50], key=lambda x: x["start_time"])
            s60s = sorted([s for s in meta["ma_segments"] if s["period"] == 60], key=lambda x: x["start_time"])
            m35, m50, m60 = compute_sma(c, 35), compute_sma(c, 50), compute_sma(c, 60)
            atr = sctx["orb2035_ctx"]["atr14"]
            sp_arr = (np.maximum.reduce([m35, m50, m60]) - np.minimum.reduce([m35, m50, m60])) / np.where(
                atr > 0.0, atr, np.nan
            )
            for ep_idx, s35 in enumerate(s35s):
                s50 = min(s50s, key=lambda x: abs(x["start_time"] - s35["start_time"]))
                s60 = min(s60s, key=lambda x: abs(x["start_time"] - s35["start_time"]))
                u0 = min(t2i[int(s35["start_time"])], t2i[int(s50["start_time"])], t2i[int(s60["start_time"])])
                if not (sid == "S-0696" and ep_idx == 1) and sid != "S-0705":
                    found = None
                    for end_i in range(u0 - 4, max(150, u0 - 500), -3):
                        for win in (75, 60):
                            st_i = end_i - win + 1
                            if st_i < 75:
                                continue
                            atr_m = float(np.nanmean(atr[st_i : end_i + 1]))
                            rng_atr = float(h[st_i : end_i + 1].max() - l[st_i : end_i + 1].min()) / max(atr_m, 1e-9)
                            er = abs(c[end_i] - c[st_i]) / max(float(np.abs(np.diff(c[st_i : end_i + 1])).sum()), 1e-9)
                            p85 = float(np.nanpercentile(sp_arr[st_i : end_i + 1], 85))
                            if rng_atr <= 7.5 and er <= 0.14 and p85 <= 1.40:
                                found = (st_i, end_i)
                                break
                        if found:
                            break
                    if found is None:
                        found = (max(75, u0 - 79), u0 - 5)
                    c0_i, c1_i = found
                    sl_c = slice(c0_i, c1_i + 1)
                    tot_chop += c1_i - c0_i + 1
                    for sd in (1, -1):
                        stk_d = sctx["stack_by_form"]["F2_LinearParallel_Channel"][sd]
                        cas_d = scan_ma_cascade_for_side(cctx, sd, formulation=full)
                        fp_raw_t1 += int(np.sum(stk_d["stack_tier"][sl_c] == STK_T1_EARLY_2035_ONLY))
                        fp_cs3_t1 += int(np.sum(cas_d["is_early_t1_lead"][sl_c]))
                        fp_cs6_t4 += int(np.sum(cas_d["is_t4_squat_resume"][sl_c]))
                        fp_fresh_all += int(np.sum(cas_d["is_fresh_cascade"][sl_c]))

        chop_summary[short] = {
            "total_chop_bars": tot_chop,
            "fp_raw_t1_bars": fp_raw_t1,
            "fp_raw_t1_pct": round(fp_raw_t1 / max(tot_chop, 1) * 100.0, 2),
            "fp_cs3_t1_bars": fp_cs3_t1,
            "fp_cs3_t1_pct": round(fp_cs3_t1 / max(tot_chop, 1) * 100.0, 2),
            "fp_cs6_t4_bars": fp_cs6_t4,
            "fp_cs6_t4_pct": round(fp_cs6_t4 / max(tot_chop, 1) * 100.0, 2),
            "fp_fresh_cascade_bars": fp_fresh_all,
            "fp_fresh_cascade_pct": round(fp_fresh_all / max(tot_chop, 1) * 100.0, 2),
        }

    gate1_pass = bool(
        hits_13["F2"] == 13
        and hits_7["F2"] == 7
        and opp_fp_13["F2"] == 0
        and chop_summary["F2"]["fp_cs3_t1_pct"] <= 6.0
    )
    return {
        "gate1_pass": gate1_pass,
        "hits_13": hits_13,
        "hits_7_evo": hits_7,
        "opp_fp_13": opp_fp_13,
        "samples_13": sample_rows,
        "evo_windows_7": evo_rows,
        "chop_9boxes": chop_summary,
    }


def _run_p0_checks() -> Dict[str, Any]:
    sha_map = {k: _sha12(p) for k, p in FROZEN_FILES.items()}
    frozen_ok = all(sha_map[k] == exp for k, exp in EXPECTED_SHA12.items())

    def _run_ut(cmd: List[str]) -> int:
        p = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True, check=False)
        m = re.search(r"Ran (\d+) tests", p.stderr)
        return int(m.group(1)) if m and p.returncode == 0 else 0

    n_casc = _run_ut([sys.executable, "-m", "unittest", "quant_lib/regimes/ma_cascade_progression_fsm/test_ma_cascade_v1.py"])
    n_o2035 = _run_ut([sys.executable, "-m", "unittest", "quant_lib/regimes/ma2035_orbit_fsm/test_ma2035_orbit_v2.py"])
    n_core = _run_ut([sys.executable, "-m", "unittest", "discover", "-s", "e08_backtest/core_v1/tests", "-p", "test*.py"])

    def _collect_imports(src_text: str) -> List[str]:
        mods: List[str] = []
        for nd in ast.walk(ast.parse(src_text)):
            if isinstance(nd, ast.Import):
                mods.extend(a.name for a in nd.names)
            elif isinstance(nd, ast.ImportFrom) and nd.module:
                mods.append(nd.module)
        return mods

    this_src = Path(__file__).resolve().read_text(encoding="utf-8")
    casc_src = (ROOT / "quant_lib/regimes/ma_cascade_progression_fsm/ma_cascade_v1.py").read_text(encoding="utf-8")
    all_imps = _collect_imports(this_src) + _collect_imports(casc_src)
    zero_big_ma = not any("big_ma_background" in m for m in all_imps)
    zero_exit_sim = not any(("quant_lib.exits" in m) or ("scurve_tier_routed_exit" in m) or ("orbit_rail_exit" in m) for m in all_imps)

    return {
        "p0_all_pass": bool(frozen_ok and n_casc == 4 and n_o2035 == 5 and n_core == 17 and zero_big_ma and zero_exit_sim),
        "frozen_sha12_ok": bool(frozen_ok),
        "frozen_sha12": sha_map,
        "ma_cascade_v1_sha12": _sha12(ROOT / "quant_lib/regimes/ma_cascade_progression_fsm/ma_cascade_v1.py"),
        "run248_script_sha12": _sha12(Path(__file__).resolve()),
        "test_ma_cascade_v1_count": n_casc,
        "test_ma2035_orbit_v2_count": n_o2035,
        "test_core_v1_count": n_core,
        "zero_big_ma": bool(zero_big_ma),
        "zero_exit_or_account_sim": bool(zero_exit_sim),
    }


def _fmt_row_md(label: str, st: Dict[str, Any], show_rand: bool = False) -> str:
    base = (
        f"| `{label}` | {st['n']} | {st['ret5_2t']:+.4f} | {st['ret10_2t']:+.4f} | "
        f"**{st['ret20_2t']:+.4f}** ({st['ret20_gross']:+.4f}) | "
        f"{st['mfe20']:+.4f} / {st['mae20']:+.4f} | {st['wr20_2t']:.2f}% | "
        f"{st['half1_ret20_2t']:+.4f} / {st['half2_ret20_2t']:+.4f} | "
        f"{st['dedup20_ret20_2t']:+.4f} ({st['dedup20_n']}) |"
    )
    if show_rand:
        return (
            base
            + f" {st['delta_uncond_rand_2t']:+.4f} ({st['beat_uncond_seeds']}/{N_RAND_SEEDS}) | "
            f"{st['delta_samegate_rand_2t']:+.4f} ({st['beat_samegate_seeds']}/{N_RAND_SEEDS}) |"
        )
    return base


def _render_report(res: Dict[str, Any]) -> str:
    p0 = res["p0"]
    g1 = res["gate1"]
    vd = res["verdicts"]
    lines: List[str] = [
        f"# Run {res['run_id']} Report: Multi_Genesis Sequential MA Cascade (`ma_cascade_v1`) Gate_1 & Gate_2 Audit",
        "",
        "## Section_A: Executive Verdicts & P0 Integrity",
        f"- **Data Window**: `{res['design_window'][0]}..{res['design_window'][1]}` (`{res['n_standard_contracts']}` standard Tianqin contracts + `{res['n_precious_contracts']}` precious `au/ag` diagnostic, `total_bars = {res['total_bars_9tf']}`, `max_db_ts = {res['max_db_ts']}`, `val_look = {res['val_look']}`, `mt4_look = {res['mt4_look']}`, runtime `{res['elapsed_s']}s`).",
        f"- **Pre_Registered Verdicts**: **`Gate_1 = {vd['Gate_1_Shape_And_Chop_Suppression']}`** · **`H_CS1_Early_T1 = {vd['H_CS1_Early_T1_Cascade_Purification']}`** · **`H_CS2_T4_Squat = {vd['H_CS2_T4_Squat_Resume_Separation']}`** · **`H_CS3_Fresh_Cascade = {vd['H_CS3_Fresh_Cascade_Beats_Late_And_SameGate_Rand']}`** · **`H_CS4_Dual_Genesis = {vd['H_CS4_Dual_Genesis_Both_Positive']}`**.",
        f"- **P0 & Frozen SHA12**: `p0_all_pass = {p0['p0_all_pass']}`, `frozen_sha12_ok = {p0['frozen_sha12_ok']}`, `ma_cascade_v1 = {p0['ma_cascade_v1_sha12']}` (`tests = {p0['test_ma_cascade_v1_count']}`), `ma2035_orbit_v2 = {p0['frozen_sha12']['ma2035_orbit_v2']}` (`tests = {p0['test_ma2035_orbit_v2_count']}`), `core_v1 = {p0['test_core_v1_count']}`, `run248_script = {p0['run248_script_sha12']}`, `zero_big_ma = {p0['zero_big_ma']}`, `zero_exit_or_account_sim = {p0['zero_exit_or_account_sim']}`.",
        f"- **Exact `SC_evo2` Reconciliation**: `sc_8tf_n = {res['sc_counts']['all_8tf']}` (`gold_8tf = {res['sc_counts']['gold_8tf']}`, `tierb_8tf = {res['sc_counts']['tierb_8tf']}`, `reconcile_ok = {res['reconcile_sc_evo2']}`).",
        "",
        "## Section_B: Gate_1 Shape & Chop Suppression (`STR_V2` Orbit Samples + Evolution Windows + Chop Boxes)",
        "### Gate_1A: ZPJ Evolution & Multi_Genesis Anchors (`F2_CrossScale_FluxGradient`)",
        "| Anchor | Sym TF (`Bars`) | `Active` | `CS3_T1` | `CS4_T2` | `CS5_T3` | `CS6_T4_Squat` | `G0a_Cons` | `G0b_SweepArc` |",
        "|---|---|---:|---:|---:|---:|---:|---|---|",
    ]
    for er in g1["evo_windows_7"]:
        f2 = er["by_fm"]["F2"]
        lines.append(
            f"| `{er['tag']}` | `{er['sym_clean']} {er['tf']}` ({er['n_bars']}) | "
            f"**{f2['active_bars']}** | {f2['cs3_t1']} | {f2['cs4_t2']} | {f2['cs5_t3']} | {f2['cs6_t4']} | "
            f"`{f2['has_cons_g0a']}` | `{f2['has_arc_g0b']}` |"
        )

    lines.extend([
        "",
        "### Gate_1B: `STR_V2` Benchmark Samples (`F2_CrossScale_FluxGradient`)",
        "| Sample | Sym TF (`Bars`) | `Active` | `CS3_T1` | `CS4_T2` | `CS5_T3` | `CS6_T4` | `G0a_Cons` | `G0b_SweepArc` | `Opp_FP` |",
        "|---|---|---:|---:|---:|---:|---:|---|---|---:|",
    ])
    for sr in g1["samples_13"]:
        f2 = sr["by_fm"]["F2"]
        lines.append(
            f"| `{sr['sid_clean']}` | `{sr['sym']} {sr['tf']}` ({sr['n_bars']}) | "
            f"**{f2['active_bars']}** | {f2['cs3_t1']} | {f2['cs4_t2']} | {f2['cs5_t3']} | {f2['cs6_t4']} | "
            f"`{f2['has_cons_g0a']}` | `{f2['has_arc_g0b']}` | {f2['opp_fp']} |"
        )

    lines.extend([
        "",
        "### Gate_1C: Pre_Trend Sideways Chop Boxes Suppression",
        "| Formulation | Chop Bars | Raw `T1_2035_Only` FP | **`CS3_Early_T1` FP** | `CS6_T4_Squat` FP | `Fresh_Cascade` Total FP |",
        "|---|---:|---:|---:|---:|---:|",
    ])
    for short, _ in FM_SHORT:
        cs = g1["chop_9boxes"][short]
        lines.append(
            f"| `{short}` | {cs['total_chop_bars']} | {cs['fp_raw_t1_bars']} ({cs['fp_raw_t1_pct']:.2f}%) | "
            f"**{cs['fp_cs3_t1_bars']} ({cs['fp_cs3_t1_pct']:.2f}%)** | "
            f"{cs['fp_cs6_t4_bars']} ({cs['fp_cs6_t4_pct']:.2f}%) | "
            f"{cs['fp_fresh_cascade_bars']} ({cs['fp_fresh_cascade_pct']:.2f}%) |"
        )

    lines.extend([
        "",
        "## Section_C: Gate_2 Track_I — Non_`Evo2` `FastS_GK` Across Cascade States (`All_8TF` & `Swing_60m_1d`)",
        "| Scope & Cascade Regime | N | ret5 (`2t`) | ret10 (`2t`) | **ret20 (`2t` / gross)** | MFE20 / MAE20 | WR20% | H1 / H2 (`2t`) | dedup20 (`N`) | ΔUncond (`Seeds`) | ΔSameGate (`Seeds`) |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ])
    for k, st in res["gate2_fast_s"].items():
        lines.append(_fmt_row_md(k, st, show_rand=True))

    lines.extend([
        "",
        "## Section_D: Gate_2 Track_II — Dual Genesis (`G0a_ConsBreakout` vs `G0b_SweepOrArc`), Small_TF `SNR`, & `SC_evo2`",
        "| Bucket | N | ret5 (`2t`) | ret10 (`2t`) | **ret20 (`2t` / gross)** | MFE20 / MAE20 | WR20% | H1 / H2 (`2t`) | dedup20 (`N`) |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ])
    for k, st in res["gate2_genesis_and_snr"].items():
        lines.append(_fmt_row_md(k, st, show_rand=False))

    lines.extend([
        "",
        "## Section_E: Per_Timeframe Breakdown (`3m..1d` + `2d` + `au/ag` Diagnostic)",
        "| TF | Non_`Evo2` `FastS` Base | Raw `T1` | **`F2 CS3_Early_T1`** | **`F2 CS6_T4_Squat`** | **`F2 Fresh_Cascade`** | `F2 Late_Exhaust` |",
        "|---|---|---|---|---|---|---|",
    ])
    for tf, rtf in res["by_tf"].items():
        lines.append(
            f"| `{tf}` | {rtf['base']['n']} / {rtf['base']['ret20_2t']:+.4f} | "
            f"{rtf['raw_t1']['n']} / {rtf['raw_t1']['ret20_2t']:+.4f} | "
            f"{rtf['f2_cs3_t1']['n']} / **{rtf['f2_cs3_t1']['ret20_2t']:+.4f}** | "
            f"{rtf['f2_cs6_t4']['n']} / **{rtf['f2_cs6_t4']['ret20_2t']:+.4f}** | "
            f"{rtf['f2_fresh']['n']} / **{rtf['f2_fresh']['ret20_2t']:+.4f}** | "
            f"{rtf['f2_late']['n']} / {rtf['f2_late']['ret20_2t']:+.4f} |"
        )

    au = res["au_ag_diag"]
    lines.extend([
        "",
        f"- **Precious `au/ag` Diagnostic (`5m..1d`)**: Non_`Evo2` `FastS` Base `{au['fast_base']['n']}` (`{au['fast_base']['ret20_2t']:+.4f}`) -> `F2 Fresh_Cascade` `{au['fast_f2_fresh']['n']}` (`{au['fast_f2_fresh']['ret20_2t']:+.4f}`) vs `T6_Conflict` `{au['fast_conflict']['n']}` (`{au['fast_conflict']['ret20_2t']:+.4f}`); `SC_evo2` `F2 Fresh_Cascade` `{au['sc_f2_fresh']['n']}` (`{au['sc_f2_fresh']['ret20_2t']:+.4f}`).",
        "",
    ])
    return "\n".join(lines)


def main() -> None:
    t0_wall = time.time()
    print("[Run 248] Starting P0 checks...", flush=True)
    p0 = _run_p0_checks()
    print(f"[Run 248] P0 done in {time.time() - t0_wall:.1f}s (p0_all_pass={p0['p0_all_pass']})", flush=True)

    all_syms = list(CONTRACTS_15) + list(EXTRA_PRECIOUS_2)
    n_workers = min(8, os.cpu_count() or 4)
    ctx_mp = mp.get_context("spawn")
    sym_results: List[Dict[str, Any]] = []
    with ctx_mp.Pool(processes=n_workers) as pool:
        for idx_s, res_s in enumerate(pool.imap(_process_symbol, all_syms), 1):
            sym_results.append(res_s)
            print(f"[Run 248] Symbol {idx_s}/{len(all_syms)} {res_s['sym']} done ({time.time() - t0_wall:.1f}s)", flush=True)

    print("[Run 248] Running Gate 1 audit...", flush=True)
    gate1 = _run_gate1_audit()
    print(f"[Run 248] Gate 1 done ({time.time() - t0_wall:.1f}s)", flush=True)

    by_sym = {r["sym"]: r for r in sym_results}
    max_db_ts = max(max(r["max_ts_by_tf"].values() or [0]) for r in sym_results)
    total_bars_9tf = sum(int(by_sym[s]["bars_design_9tf"]) for s in CONTRACTS_15)

    sc_15 = [r for s in CONTRACTS_15 for r in by_sym[s]["sc_rows"]]
    sc_8tf = [r for r in sc_15 if r["tf"] in TFS_8]
    gold_8tf = [r for r in sc_8tf if r["grp"] == "Gold_Core"]
    tierb_8tf = [r for r in sc_8tf if r["grp"] == "Tier_B"]
    reconcile_ok = (len(sc_8tf) == 2913) and (len(gold_8tf) == 1515) and (len(tierb_8tf) == 1398)

    fs_15 = [r for s in CONTRACTS_15 for r in by_sym[s]["fast_s_rows"]]
    fs_8tf = [r for r in fs_15 if r["tf"] in TFS_8]
    fs_core = [r for r in fs_15 if r["tf"] in CORE_TFS]
    fs_swing = [r for r in fs_15 if r["tf"] in SWING_TFS]
    fs_small = [r for r in fs_15 if r["tf"] in SMALL_TFS]

    rand_sums_15: Dict[str, np.ndarray] = {}
    rand_cnts_15: Dict[str, int] = {}
    for s in CONTRACTS_15:
        for k, v_list in by_sym[s]["rand_sums"].items():
            arr = rand_sums_15.setdefault(k, np.zeros(N_RAND_SEEDS, dtype=np.float64))
            arr += np.array(v_list, dtype=np.float64)
            rand_cnts_15[k] = rand_cnts_15.get(k, 0) + int(by_sym[s]["rand_cnts"][k])

    # Track I: Non-Evo2 FastS_GK across Cascade States
    g2_fast: Dict[str, Dict[str, Any]] = {
        "All8TF__Base_Unfiltered": _subset_stats(fs_8tf),
        "All8TF__Raw_T0_Chop": _subset_stats([r for r in fs_8tf if r["raw_tier"] == STK_T0_NEUTRAL_CHOP]),
        "All8TF__Raw_T6_Conflict": _subset_stats([r for r in fs_8tf if r["raw_tier"] == STK_T6_CONFLICT_COUNTER_FLOOR]),
        "All8TF__Raw_T1_All": _subset_stats([r for r in fs_8tf if r["raw_tier"] == STK_T1_EARLY_2035_ONLY]),
        "All8TF__Raw_T1_Rejected_By_F2": _subset_stats(
            [r for r in fs_8tf if r["raw_tier"] == STK_T1_EARLY_2035_ONLY and not r["et1_F2"]]
        ),
        "All8TF__Raw_T4_All": _subset_stats([r for r in fs_8tf if r["raw_tier"] == STK_T4_FLOOR_WITHOUT_2035]),
        "All8TF__Raw_T4_Rejected_By_F2": _subset_stats(
            [r for r in fs_8tf if r["raw_tier"] == STK_T4_FLOOR_WITHOUT_2035 and not r["sq4_F2"]]
        ),
        "All8TF__Static_T3_DualFloor": _subset_stats(
            [r for r in fs_8tf if r["raw_tier"] == STK_T3_DUAL_FLOOR_ORBIT],
            rand_sums_15.get("All8TF_Uncond_RawT3"),
            rand_cnts_15.get("All8TF_Uncond_RawT3", 0),
            rand_sums_15.get("All8TF_SameGate_RawT3"),
            rand_cnts_15.get("All8TF_SameGate_RawT3", 0),
        ),
    }

    for short, _ in FM_SHORT:
        u_et1 = rand_sums_15.get("All8TF_Uncond_ET1SQ4") if short == "F2" else None
        c_et1 = rand_cnts_15.get("All8TF_Uncond_ET1SQ4", 0) if short == "F2" else 0
        s_et1 = rand_sums_15.get("All8TF_SameGate_ET1SQ4") if short == "F2" else None
        sc_et1 = rand_cnts_15.get("All8TF_SameGate_ET1SQ4", 0) if short == "F2" else 0

        u_fr = rand_sums_15.get("All8TF_Uncond_FreshF2") if short == "F2" else None
        c_fr = rand_cnts_15.get("All8TF_Uncond_FreshF2", 0) if short == "F2" else 0
        s_fr = rand_sums_15.get("All8TF_SameGate_FreshF2") if short == "F2" else None
        sc_fr = rand_cnts_15.get("All8TF_SameGate_FreshF2", 0) if short == "F2" else 0

        g2_fast[f"All8TF__{short}__CS3_Early_T1_Lead"] = _subset_stats([r for r in fs_8tf if r[f"et1_{short}"]])
        g2_fast[f"All8TF__{short}__CS6_T4_Squat_Resume"] = _subset_stats([r for r in fs_8tf if r[f"sq4_{short}"]])
        g2_fast[f"All8TF__{short}__EarlyCapture_CS3_Union_CS6"] = _subset_stats(
            [r for r in fs_8tf if r[f"et1_{short}"] or r[f"sq4_{short}"]], u_et1, c_et1, s_et1, sc_et1
        )
        g2_fast[f"All8TF__{short}__Fresh_T2_T3"] = _subset_stats([r for r in fs_8tf if r[f"ft23_{short}"]])
        g2_fast[f"All8TF__{short}__Fresh_Cascade_All"] = _subset_stats(
            [r for r in fs_8tf if r[f"fresh_{short}"]], u_fr, c_fr, s_fr, sc_fr
        )
        g2_fast[f"All8TF__{short}__Late_Exhaust_T2_T3"] = _subset_stats([r for r in fs_8tf if r[f"late_{short}"]])

    # Swing_60m_1d & Core_15m_1d comparisons
    g2_fast["Core15m1d__Static_Stacked_T23"] = _subset_stats([r for r in fs_core if r["raw_stk_t23"]])
    g2_fast["Core15m1d__F2_Fresh_Cascade"] = _subset_stats([r for r in fs_core if r["fresh_F2"]])
    g2_fast["Core15m1d__F2_Late_Exhaust"] = _subset_stats([r for r in fs_core if r["late_F2"]])

    g2_fast["Swing60m1d__Static_T3_DualFloor"] = _subset_stats(
        [r for r in fs_swing if r["raw_tier"] == STK_T3_DUAL_FLOOR_ORBIT],
        rand_sums_15.get("Swing_Uncond_RawT3"),
        rand_cnts_15.get("Swing_Uncond_RawT3", 0),
        rand_sums_15.get("Swing_SameGate_RawT3"),
        rand_cnts_15.get("Swing_SameGate_RawT3", 0),
    )
    for short, _ in FM_SHORT:
        u_sw = rand_sums_15.get("Swing_Uncond_FreshF2") if short == "F2" else None
        c_sw = rand_cnts_15.get("Swing_Uncond_FreshF2", 0) if short == "F2" else 0
        s_sw = rand_sums_15.get("Swing_SameGate_FreshF2") if short == "F2" else None
        sc_sw = rand_cnts_15.get("Swing_SameGate_FreshF2", 0) if short == "F2" else 0
        g2_fast[f"Swing60m1d__{short}__CS3_Early_T1"] = _subset_stats([r for r in fs_swing if r[f"et1_{short}"]])
        g2_fast[f"Swing60m1d__{short}__CS6_T4_Squat"] = _subset_stats([r for r in fs_swing if r[f"sq4_{short}"]])
        g2_fast[f"Swing60m1d__{short}__Fresh_Cascade_All"] = _subset_stats(
            [r for r in fs_swing if r[f"fresh_{short}"]], u_sw, c_sw, s_sw, sc_sw
        )
        g2_fast[f"Swing60m1d__{short}__Late_Exhaust"] = _subset_stats([r for r in fs_swing if r[f"late_{short}"]])

    # Track II: Dual Genesis (`G0a_ConsBreakout` vs `G0b_SweepOrArc`), Small-TF SNR, & SC_evo2
    f2_fresh_8 = [r for r in fs_8tf if r["fresh_F2"]]
    f2_fresh_sw = [r for r in fs_swing if r["fresh_F2"]]
    g2_gen: Dict[str, Dict[str, Any]] = {
        "All8TF_F2_Fresh__G0a_ConsBreakout_Only": _subset_stats([r for r in f2_fresh_8 if r["gen_F2"] == GEN_CONS_BREAKOUT]),
        "All8TF_F2_Fresh__G0b_SweepOrArc_Only": _subset_stats([r for r in f2_fresh_8 if r["gen_F2"] == GEN_SWEEP_OR_ARC]),
        "All8TF_F2_Fresh__G0ab_Both_Resonant": _subset_stats([r for r in f2_fresh_8 if r["gen_F2"] == GEN_BOTH]),
        "Swing_F2_Fresh__G0a_ConsBreakout_Only": _subset_stats([r for r in f2_fresh_sw if r["gen_F2"] == GEN_CONS_BREAKOUT]),
        "Swing_F2_Fresh__G0b_SweepOrArc_Only": _subset_stats([r for r in f2_fresh_sw if r["gen_F2"] == GEN_SWEEP_OR_ARC]),
        "Swing_F2_Fresh__G0ab_Both_Resonant": _subset_stats([r for r in f2_fresh_sw if r["gen_F2"] == GEN_BOTH]),
        "Small3m15m_HiSNR_ge15t__F2_Fresh_Cascade": _subset_stats([r for r in fs_small if r["hi_snr"] and r["fresh_F2"]]),
        "Small3m15m_HiSNR_ge15t__F2_EarlyCapture_CS3_CS6": _subset_stats(
            [r for r in fs_small if r["hi_snr"] and (r["et1_F2"] or r["sq4_F2"])]
        ),
        "Small3m15m_HiSNR_ge15t__F2_Late_Exhaust": _subset_stats([r for r in fs_small if r["hi_snr"] and r["late_F2"]]),
        "Small3m15m_LoSNR_lt15t__F2_Fresh_Cascade": _subset_stats([r for r in fs_small if (not r["hi_snr"]) and r["fresh_F2"]]),
        "SC_Gold_Core_8TF__Base_All": _subset_stats(gold_8tf),
        "SC_Gold_Core_8TF__F2_Fresh_Cascade": _subset_stats([r for r in gold_8tf if r["fresh_F2"]]),
        "SC_Gold_Core_8TF__F2_CS3_Early_T1": _subset_stats([r for r in gold_8tf if r["et1_F2"]]),
        "SC_Gold_Core_8TF__F2_CS6_T4_Squat": _subset_stats([r for r in gold_8tf if r["sq4_F2"]]),
        "SC_Gold_Core_8TF__F2_Late_Exhaust": _subset_stats([r for r in gold_8tf if r["late_F2"]]),
        "SC_Tier_B_8TF__F2_Fresh_Cascade": _subset_stats([r for r in tierb_8tf if r["fresh_F2"]]),
    }

    # Per-TF table (`3m..1d` + `2d`)
    by_tf_table: Dict[str, Dict[str, Any]] = {}
    for tf in (*TFS_9, "2d"):
        rows_t = [r for r in fs_15 if r["tf"] == tf]
        by_tf_table[tf] = {
            "base": _agg(rows_t),
            "raw_t1": _agg([r for r in rows_t if r["raw_tier"] == STK_T1_EARLY_2035_ONLY]),
            "f2_cs3_t1": _agg([r for r in rows_t if r["et1_F2"]]),
            "f2_cs6_t4": _agg([r for r in rows_t if r["sq4_F2"]]),
            "f2_fresh": _agg([r for r in rows_t if r["fresh_F2"]]),
            "f2_late": _agg([r for r in rows_t if r["late_F2"]]),
        }

    fs_auag = [r for s in EXTRA_PRECIOUS_2 for r in by_sym[s]["fast_s_rows"] if r["tf"] in TFS_8]
    sc_auag = [r for s in EXTRA_PRECIOUS_2 for r in by_sym[s]["sc_rows"] if r["tf"] in TFS_8]
    au_ag_diag = {
        "fast_base": _subset_stats(fs_auag),
        "fast_f2_fresh": _subset_stats([r for r in fs_auag if r["fresh_F2"]]),
        "fast_conflict": _subset_stats([r for r in fs_auag if r["raw_tier"] == STK_T6_CONFLICT_COUNTER_FLOOR]),
        "sc_f2_fresh": _subset_stats([r for r in sc_auag if r["fresh_F2"]]),
    }

    # Pre-registered Verdicts
    h_cs1_pass: List[str] = []
    raw_t1_rej = g2_fast["All8TF__Raw_T1_Rejected_By_F2"]["ret20_2t"]
    for short, _ in FM_SHORT:
        st_8 = g2_fast[f"All8TF__{short}__CS3_Early_T1_Lead"]
        st_sw = g2_fast[f"Swing60m1d__{short}__CS3_Early_T1"]
        if (
            (st_8["n"] >= 30 and st_8["ret20_2t"] > 0.0 and st_8["half1_ret20_2t"] > 0.0 and st_8["half2_ret20_2t"] > 0.0 and (st_8["ret20_2t"] - raw_t1_rej) >= 0.12)
            or (st_sw["n"] >= 15 and st_sw["ret20_2t"] >= 0.12 and st_sw["half1_ret20_2t"] > 0.0 and st_sw["half2_ret20_2t"] > 0.0)
        ):
            h_cs1_pass.append(short)

    h_cs2_pass: List[str] = []
    raw_t4_rej = g2_fast["All8TF__Raw_T4_Rejected_By_F2"]["ret20_2t"]
    for short, _ in FM_SHORT:
        st_sq = g2_fast[f"All8TF__{short}__CS6_T4_Squat_Resume"]
        if (
            st_sq["n"] >= 30
            and st_sq["ret20_2t"] > 0.0
            and st_sq["half1_ret20_2t"] > 0.0
            and st_sq["half2_ret20_2t"] > 0.0
            and (st_sq["ret20_2t"] - raw_t4_rej) >= 0.15
        ):
            h_cs2_pass.append(short)

    f2_fr_8 = g2_fast["All8TF__F2__Fresh_Cascade_All"]
    f2_lt_8 = g2_fast["All8TF__F2__Late_Exhaust_T2_T3"]
    f2_fr_sw = g2_fast["Swing60m1d__F2__Fresh_Cascade_All"]
    f2_lt_sw = g2_fast["Swing60m1d__F2__Late_Exhaust"]
    h_cs3_pass = bool(
        (
            f2_fr_8["ret20_2t"] >= 0.12
            and f2_fr_8["half1_ret20_2t"] > 0.0
            and f2_fr_8["half2_ret20_2t"] > 0.0
            and f2_fr_8["dedup20_ret20_2t"] >= 0.10
            and f2_fr_8["ret20_2t"] > f2_lt_8["ret20_2t"]
            and f2_fr_8["delta_uncond_rand_2t"] > 0.0
            and f2_fr_8["delta_samegate_rand_2t"] > 0.0
        )
        or (
            f2_fr_sw["ret20_2t"] >= 0.15
            and f2_fr_sw["half1_ret20_2t"] > 0.0
            and f2_fr_sw["half2_ret20_2t"] > 0.0
            and f2_fr_sw["dedup20_ret20_2t"] >= 0.12
            and f2_fr_sw["ret20_2t"] > f2_lt_sw["ret20_2t"]
            and f2_fr_sw["delta_uncond_rand_2t"] > 0.0
            and f2_fr_sw["delta_samegate_rand_2t"] > 0.0
        )
    )

    g0a_8 = g2_gen["All8TF_F2_Fresh__G0a_ConsBreakout_Only"]
    g0b_8 = g2_gen["All8TF_F2_Fresh__G0b_SweepOrArc_Only"]
    g0a_sw = g2_gen["Swing_F2_Fresh__G0a_ConsBreakout_Only"]
    g0b_sw = g2_gen["Swing_F2_Fresh__G0b_SweepOrArc_Only"]
    h_cs4_pass = bool(
        (g0a_8["ret20_2t"] > 0.0 and g0b_8["ret20_2t"] > 0.0)
        or (g0a_sw["ret20_2t"] > 0.0 and g0b_sw["ret20_2t"] > 0.0)
    )

    verdicts = {
        "Gate_1_Shape_And_Chop_Suppression": "PASS" if gate1["gate1_pass"] else "FAIL",
        "H_CS1_Early_T1_Cascade_Purification": f"PASS ({','.join(h_cs1_pass)})" if h_cs1_pass else "FAIL",
        "H_CS2_T4_Squat_Resume_Separation": f"PASS ({','.join(h_cs2_pass)})" if h_cs2_pass else "FAIL",
        "H_CS3_Fresh_Cascade_Beats_Late_And_SameGate_Rand": "PASS" if h_cs3_pass else "FAIL",
        "H_CS4_Dual_Genesis_Both_Positive": "PASS" if h_cs4_pass else "FAIL",
    }

    elapsed_s = round(time.time() - t0_wall, 2)
    result_payload: Dict[str, Any] = {
        "run_id": RUN_ID,
        "slug": "2026-11-28_248_ma_cascade_progression_gate12_ag_explore",
        "design_window": [DESIGN_START, DESIGN_END],
        "n_standard_contracts": len(CONTRACTS_15),
        "n_precious_contracts": len(EXTRA_PRECIOUS_2),
        "n_rand_seeds": N_RAND_SEEDS,
        "hi_snr_ticks": HI_SNR_TICKS,
        "total_bars_9tf": int(total_bars_9tf),
        "max_db_ts": int(max_db_ts),
        "val_look": 0,
        "mt4_look": 0,
        "elapsed_s": elapsed_s,
        "p0": p0,
        "reconcile_sc_evo2": reconcile_ok,
        "sc_counts": {
            "all_8tf": len(sc_8tf),
            "gold_8tf": len(gold_8tf),
            "tierb_8tf": len(tierb_8tf),
        },
        "verdicts": verdicts,
        "gate1": gate1,
        "gate2_fast_s": g2_fast,
        "gate2_genesis_and_snr": g2_gen,
        "by_tf": by_tf_table,
        "au_ag_diag": au_ag_diag,
    }

    md_text = _render_report(result_payload)
    ok_num, missing_nums = verify_report_numbers_in_json(md_text, result_payload)
    result_payload["report_num_verify"] = bool(ok_num)
    result_payload["report_missing_numbers"] = list(missing_nums)
    JSON_OUT.write_text(json.dumps(result_payload, ensure_ascii=False, indent=2), encoding="utf-8")
    MD_OUT.write_text(md_text, encoding="utf-8")
    assert ok_num, f"verify_report_numbers_in_json failed: {missing_nums}"

    pool_json = json.loads((ROOT / "quant_lib/regimes/ma_cascade_progression_fsm/samples_pool.json").read_text(encoding="utf-8"))
    manifest_payload = {
        "run_id": RUN_ID,
        "strategy_family": "regimes/ma_cascade_progression_fsm",
        "formula_entry": "quant_lib/regimes/ma_cascade_progression_fsm/ma_cascade_v1.py",
        "samples_pool": "quant_lib/regimes/ma_cascade_progression_fsm/samples_pool.json",
        "positive_samples": [x["sample_id"] for x in pool_json["positive_samples"]],
        "negative_samples": [x["sample_id"] for x in pool_json["hard_negative_samples"]],
        "judgments_summary": {
            "hits_13": gate1["hits_13"],
            "hits_7_evo": gate1["hits_7_evo"],
            "opp_fp_13": gate1["opp_fp_13"],
        },
        "review_queues": [],
    }
    MANIFEST_OUT.write_text(json.dumps(manifest_payload, ensure_ascii=False, indent=2), encoding="utf-8")

    print(json.dumps({
        "run_248_done": True,
        "p0_all_pass": p0["p0_all_pass"],
        "reconcile_2913": reconcile_ok,
        "report_num_verify": ok_num,
        "elapsed_s": elapsed_s,
        "verdicts": verdicts,
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
