#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Run 249: D-78 Gate 1 + Gate 2 Explore & Single-Lamp Ablation Audit —
4 Decoupled Atomic Regime Lamps (`box_ma_comp_v1`, `staircase_comb_v1`, `wave1_deduction_v1`,
`ma60120_bridge_v1`) + Thin Lifecycle Orchestrator (`ma_cascade_v2.py`).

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

RUN_ID = 249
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
from quant_lib.regimes.box_ma_compression_fsm.box_ma_comp_v1 import (  # noqa: E402
    BC1_ACTIVE_COIL,
    BC2_BOX_BREAKOUT,
    scan_box_ma_comp,
)
from quant_lib.regimes.kline_primitives.two_bar_k import scan_two_bar_k  # noqa: E402
from quant_lib.regimes.ma2035_orbit_fsm.ma2035_orbit_v2 import (  # noqa: E402
    STK_T0_NEUTRAL_CHOP,
    STK_T1_EARLY_2035_ONLY,
    STK_T3_DUAL_FLOOR_ORBIT,
    STK_T6_CONFLICT_COUNTER_FLOOR,
)
from quant_lib.regimes.ma_cascade_progression_fsm.ma_cascade_v1 import (  # noqa: E402
    precompute_ma_cascade_context,
    scan_ma_cascade_for_side,
)
from quant_lib.regimes.ma_cascade_progression_fsm.ma_cascade_v2 import (  # noqa: E402
    CASCADE_V2_ABLATIONS,
    CSV2_2_PREORBIT_OR_STAIR_ARMED,
    CSV2_3_EARLY_T1_ORBIT_LEAD,
    CSV2_4_FLOOR_5060_T2,
    CSV2_5_BRIDGE_60120_T25,
    CSV2_6_GRAND_120168_T3,
    CSV2_7_SQUAT_FLOOR_RESUME_CS6,
    GEN_BIT_BOX_COMP,
    GEN_BIT_STAIRCASE,
    GEN_BIT_SWEEP_ARC,
    precompute_ma_cascade_v2_context,
    scan_ma_cascade_v2_for_side,
)
from quant_lib.regimes.staircase_ma_combing_fsm.staircase_comb_v1 import (  # noqa: E402
    scan_staircase_comb_for_side,
)
from quant_lib.regimes.twin_ma_floor_fsm.v1 import compute_atr14, compute_sma  # noqa: E402
from quant_lib.regimes.wave1_deduction_arm_fsm.wave1_deduction_v1 import (  # noqa: E402
    scan_wave1_deduction_for_side,
)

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

V2_FM_SHORT: Tuple[Tuple[str, str], ...] = (
    ("V2_F1", "F1_TriGenesis_Relay"),
    ("V2_F2", "F2_TriGenesis_FluxAndBridge"),
    ("V2_F3", "F3_StrictRope_TwoHL_DeepBridge"),
)

ABL_SHORT: Tuple[Tuple[str, str], ...] = (
    ("Abl_NoBoxComp", "Abl_NoBoxComp"),
    ("Abl_NoStaircase", "Abl_NoStaircase"),
    ("Abl_NoWave1Ded", "Abl_NoWave1Ded"),
    ("Abl_NoBridge60120", "Abl_NoBridge60120"),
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
    "ma_cascade_v1": ROOT / "quant_lib/regimes/ma_cascade_progression_fsm/ma_cascade_v1.py",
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
    "ma_cascade_v1": "bffe6d3a7372",
}

NEW_MODULAR_FILES: Dict[str, Path] = {
    "box_ma_comp_v1": ROOT / "quant_lib/regimes/box_ma_compression_fsm/box_ma_comp_v1.py",
    "staircase_comb_v1": ROOT / "quant_lib/regimes/staircase_ma_combing_fsm/staircase_comb_v1.py",
    "wave1_deduction_v1": ROOT / "quant_lib/regimes/wave1_deduction_arm_fsm/wave1_deduction_v1.py",
    "ma60120_bridge_v1": ROOT / "quant_lib/regimes/ma60120_corridor_bridge_fsm/ma60120_bridge_v1.py",
    "ma_cascade_v2": ROOT / "quant_lib/regimes/ma_cascade_progression_fsm/ma_cascade_v2.py",
}


def _sha12(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:12]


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
            "ret5_2t": 0.0,
            "ret10_2t": 0.0,
            "ret20_2t": 0.0,
            "ret20_1t": 0.0,
            "ret20_gross": 0.0,
            "mfe20": 0.0,
            "mae20": 0.0,
            "wr20_2t": 0.0,
        }
    r5 = np.array([r["ret5_2t"] for r in rows], dtype=np.float64)
    r10 = np.array([r["ret10_2t"] for r in rows], dtype=np.float64)
    r20_2t = np.array([r["ret20_2t"] for r in rows], dtype=np.float64)
    r20_1t = np.array([r["ret20_1t"] for r in rows], dtype=np.float64)
    r20_g = np.array([r["ret20_gross"] for r in rows], dtype=np.float64)
    mfe = np.array([r["mfe20"] for r in rows], dtype=np.float64)
    mae = np.array([r["mae20"] for r in rows], dtype=np.float64)
    return {
        "n": int(n),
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


def _extract_tags_at_j(c1_ctx: Dict[str, Any], c2_ctx: Dict[str, Any], j_fl: int, sd: int, tf: str) -> Dict[str, Any]:
    s_d = c2_ctx["stack_v2_ctx"]["stack_by_form"]["F2_LinearParallel_Channel"][sd]
    d_v1 = c1_ctx["by_form"]["F2_CrossScale_FluxGradient"][sd]
    tags: Dict[str, Any] = {
        "raw_tier": int(s_d["stack_tier"][j_fl]),
        "raw_stk_t23": bool(s_d["is_stacked_trend"][j_fl]),
        "v1_fresh": bool(d_v1["is_fresh_cascade"][j_fl]),
        "v1_et1": bool(d_v1["is_early_t1_lead"][j_fl]),
    }
    for short, full in V2_FM_SHORT:
        cd = c2_ctx["by_form"][full][sd]
        tags[f"st_{short}"] = int(cd["cascade_state"][j_fl])
        tags[f"gm_{short}"] = int(cd["genesis_mask"][j_fl])
        tags[f"pre_{short}"] = bool(cd["is_preorbit_or_stair"][j_fl])
        tags[f"et1_{short}"] = bool(cd["is_early_t1_lead"][j_fl])
        tags[f"t20_{short}"] = bool(cd["is_t2_5060_only"][j_fl])
        tags[f"t25_{short}"] = bool(cd["is_t25_bridge_60120"][j_fl])
        tags[f"t30_{short}"] = bool(cd["is_t3_grand_120168"][j_fl])
        tags[f"sq4_{short}"] = bool(cd["is_t4_squat_resume"][j_fl])
        tags[f"fnosq_{short}"] = bool(cd["is_fresh_no_squat"][j_fl])
        tags[f"fresh_{short}"] = bool(cd["is_fresh_cascade"][j_fl])
        tags[f"routed_{short}"] = bool(cd["is_fresh_cascade"][j_fl]) if tf in SWING_TFS else bool(cd["is_fresh_no_squat"][j_fl])
        tags[f"late_{short}"] = bool(cd["is_late_exhaust"][j_fl])

    cd_f2 = c2_ctx["by_form"]["F2_TriGenesis_FluxAndBridge"][sd]
    tags["w1_arm_F2"] = bool(cd_f2["is_wave1_ded_armed"][j_fl])
    tags["stair_pb_F2"] = bool(cd_f2["is_stair_hl_pullback"][j_fl])

    for ashort, afull in ABL_SHORT:
        ad = c2_ctx["by_form"][afull][sd]
        tags[f"fresh_{ashort}"] = bool(ad["is_fresh_cascade"][j_fl])
        tags[f"routed_{ashort}"] = bool(ad["is_fresh_cascade"][j_fl]) if tf in SWING_TFS else bool(ad["is_fresh_no_squat"][j_fl])
        tags[f"et1_{ashort}"] = bool(ad["is_early_t1_lead"][j_fl])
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
            c2_ctx = precompute_ma_cascade_v2_context(o_fl, h_fl, l_fl, c_fl, include_ablations=True)
            c1_ctx = precompute_ma_cascade_context(
                o_fl, h_fl, l_fl, c_fl, shared_stack_v2_ctx=c2_ctx["stack_v2_ctx"]
            )
            mt_ctx = precompute_midtrend_fast_s_context(o, h, l, c)
            sc_res = scan_scurve_evolved_v2(o, h, l, c, times=t_sub, mode="full_ab_it") if tf in (*TFS_8, "2d") else None
        else:
            c2_ctx = None
            c1_ctx = None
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
            "c1_ctx": c1_ctx,
            "c2_ctx": c2_ctx,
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
        eff_tot = 0
        for sd_r, k_cnt in dir_cnts.items():
            if k_cnt > 0 and len(pool_idx_by_sd[sd_r]) > 0:
                eff_tot += k_cnt
        if eff_tot <= 0:
            return
        rand_cnts[tag_key] = rand_cnts.get(tag_key, 0) + eff_tot
        for s_i in range(N_RAND_SEEDS):
            rng = np.random.default_rng(_det_seed(f"{sym}|{tf_tag}|{tag_key}", s_i))
            for sd_r, k_cnt in dir_cnts.items():
                p_vals = pool_idx_by_sd[sd_r]
                if k_cnt > 0 and len(p_vals) > 0:
                    picks = rng.choice(len(p_vals), size=k_cnt, replace=(len(p_vals) < k_cnt))
                    arr[s_i] += float(np.sum(p_vals[picks]))

    for tf in (*TFS_9, "2d"):
        cd = tf_cache.get(tf)
        if cd is None or len(cd["elig_idx"]) == 0 or cd["c2_ctx"] is None:
            continue
        t_sub = cd["ts_sub"]
        t_close = cd["ts_close"]
        mid_j = cd["mid_local_j"]
        delta_fl = cd["delta_fl"]
        h0, l0, c0, atr = cd["h0"], cd["l0"], cd["c0"], cd["atr"]
        elig_mask, elig_idx = cd["elig_mask"], cd["elig_idx"]
        c1_ctx, c2_ctx, mt_ctx = cd["c1_ctx"], cd["c2_ctx"], cd["mt_ctx"]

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
                tags = _extract_tags_at_j(c1_ctx, c2_ctx, ji + delta_fl, sd, tf)
                tags.update({"scale": str(ev["scale"]), "grp": grp, "v2_kept": not v1_veto})
                r_sc = _make_row(sym, tf, ji, sd, mid_j, t_sub, h0, l0, c0, atr, tick, tags)
                if r_sc is not None:
                    sc_rows.append(r_sc)

        cnt_v2_fresh = {1: 0, -1: 0}
        cnt_v2_routed = {1: 0, -1: 0}
        cnt_v1_fresh = {1: 0, -1: 0}
        cnt_t25 = {1: 0, -1: 0}
        v2_fresh_pool: Dict[int, np.ndarray] = {}
        v2_routed_pool: Dict[int, np.ndarray] = {}
        v1_fresh_pool: Dict[int, np.ndarray] = {}
        t25_pool: Dict[int, np.ndarray] = {}

        for sd in (1, -1):
            d_v2 = c2_ctx["by_form"]["F2_TriGenesis_FluxAndBridge"][sd]
            d_v1 = c1_ctx["by_form"]["F2_CrossScale_FluxGradient"][sd]

            v2_fr_loc = d_v2["is_fresh_cascade"][delta_fl : delta_fl + cd["n"]] & (~evo2_near_mask[sd]) & elig_mask
            routed_arr = d_v2["is_fresh_cascade"] if tf in SWING_TFS else d_v2["is_fresh_no_squat"]
            v2_rt_loc = routed_arr[delta_fl : delta_fl + cd["n"]] & (~evo2_near_mask[sd]) & elig_mask
            v1_fr_loc = d_v1["is_fresh_cascade"][delta_fl : delta_fl + cd["n"]] & (~evo2_near_mask[sd]) & elig_mask
            t25_loc = d_v2["is_t25_bridge_60120"][delta_fl : delta_fl + cd["n"]] & (~evo2_near_mask[sd]) & elig_mask

            v2_fresh_pool[sd] = _ret20_at_indices(np.where(v2_fr_loc)[0], sd)
            v2_routed_pool[sd] = _ret20_at_indices(np.where(v2_rt_loc)[0], sd)
            v1_fresh_pool[sd] = _ret20_at_indices(np.where(v1_fr_loc)[0], sd)
            t25_pool[sd] = _ret20_at_indices(np.where(t25_loc)[0], sd)

            m5 = mt_ctx["by_side"][sd]["sma5_gk"]
            m10 = mt_ctx["by_side"][sd]["sma10_sync_gk"]
            m_union = (m5 | m10) & (~evo2_near_mask[sd]) & elig_mask
            for ji in np.where(m_union)[0]:
                ji_int = int(ji)
                tags = _extract_tags_at_j(c1_ctx, c2_ctx, ji_int + delta_fl, sd, tf)
                r_fs = _make_row(sym, tf, ji_int, sd, mid_j, t_sub, h0, l0, c0, atr, tick, tags)
                if r_fs is not None:
                    fast_s_rows.append(r_fs)
                    if tags["fresh_V2_F2"]:
                        cnt_v2_fresh[sd] += 1
                    if tags["routed_V2_F2"]:
                        cnt_v2_routed[sd] += 1
                    if tags["v1_fresh"]:
                        cnt_v1_fresh[sd] += 1
                    if tags["t25_V2_F2"]:
                        cnt_t25[sd] += 1

        if tf in TFS_8:
            _acc_pool_rand("All8TF_Uncond_V2Fresh", uncond_pool, cnt_v2_fresh, tf)
            _acc_pool_rand("All8TF_SameGate_V2Fresh", v2_fresh_pool, cnt_v2_fresh, tf)
            _acc_pool_rand("All8TF_Uncond_V2Routed", uncond_pool, cnt_v2_routed, tf)
            _acc_pool_rand("All8TF_SameGate_V2Routed", v2_routed_pool, cnt_v2_routed, tf)
            _acc_pool_rand("All8TF_Uncond_V1Fresh", uncond_pool, cnt_v1_fresh, tf)
            _acc_pool_rand("All8TF_SameGate_V1Fresh", v1_fresh_pool, cnt_v1_fresh, tf)
            _acc_pool_rand("All8TF_Uncond_T25", uncond_pool, cnt_t25, tf)
            _acc_pool_rand("All8TF_SameGate_T25", t25_pool, cnt_t25, tf)
        if tf in SWING_TFS:
            _acc_pool_rand("Swing_Uncond_V2Fresh", uncond_pool, cnt_v2_fresh, tf)
            _acc_pool_rand("Swing_SameGate_V2Fresh", v2_fresh_pool, cnt_v2_fresh, tf)
            _acc_pool_rand("Swing_Uncond_V1Fresh", uncond_pool, cnt_v1_fresh, tf)
            _acc_pool_rand("Swing_SameGate_V1Fresh", v1_fresh_pool, cnt_v1_fresh, tf)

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
    hits_13 = {short: 0 for short, _ in V2_FM_SHORT}
    opp_fp_13 = {short: 0 for short, _ in V2_FM_SHORT}
    t25_samples_rescued = 0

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
        sl = slice(int(idx[0]), int(idx[-1]) + 1)

        c2_ctx = precompute_ma_cascade_v2_context(o, h, l, c, include_ablations=False)
        by_fm: Dict[str, Any] = {}
        for short, full in V2_FM_SHORT:
            d_s = scan_ma_cascade_v2_for_side(c2_ctx, sd, formulation=full)
            d_o = scan_ma_cascade_v2_for_side(c2_ctx, -sd, formulation=full)
            act = int(np.sum(d_s["is_any_cascade_active"][sl]))
            opp = int(np.sum(d_o["is_ordered_cascade"][sl] & (d_o["cascade_state"][sl] >= CSV2_4_FLOOR_5060_T2)))
            if act >= 12:
                hits_13[short] += 1
            opp_fp_13[short] += opp
            st_sl = d_s["cascade_state"][sl]
            gm_or = int(np.bitwise_or.reduce(d_s["genesis_mask"][sl])) if len(st_sl) > 0 else 0
            n_t25 = int(np.sum(st_sl == CSV2_5_BRIDGE_60120_T25))
            n_t3 = int(np.sum(st_sl == CSV2_6_GRAND_120168_T3))
            if short == "V2_F2" and n_t25 > 0:
                t25_samples_rescued += 1
            by_fm[short] = {
                "active_bars": act,
                "pre_or_stair": int(np.sum(st_sl == CSV2_2_PREORBIT_OR_STAIR_ARMED)),
                "cs3_t1": int(np.sum(st_sl == CSV2_3_EARLY_T1_ORBIT_LEAD)),
                "t2_5060": int(np.sum(st_sl == CSV2_4_FLOOR_5060_T2)),
                "t25_60120": n_t25,
                "t3_120168": n_t3,
                "cs6_squat": int(np.sum(st_sl == CSV2_7_SQUAT_FLOOR_RESUME_CS6)),
                "has_box_a": bool((gm_or & GEN_BIT_BOX_COMP) != 0),
                "has_arc_b": bool((gm_or & GEN_BIT_SWEEP_ARC) != 0),
                "has_stair_c": bool((gm_or & GEN_BIT_STAIRCASE) != 0),
                "opp_fp": opp,
            }
        sample_rows.append({
            "sid_clean": sid.replace("-", "_"),
            "sym": meta["contract_id"].split(":")[-1].replace("-", "_"),
            "tf": meta["timeframe"],
            "n_bars": int(idx[-1] - idx[0] + 1),
            "by_fm": by_fm,
        })

    # 8 Positive Evolution & Staircase Windows
    evo_specs = (
        ("SSE_000852_1m", "SSE.000852", "1m", "2026-11-26 13:26", "2026-11-27 14:01", 1),
        ("LC_15m_Wave1", "KQ.i@GFEX.lc", "15m", "2025-10-16 09:30", "2025-10-17 14:00", 1),
        ("LC_s60m_Relay", "KQ.i@GFEX.lc", "s60m", "2025-10-16 10:00", "2025-10-31 10:00", 1),
        ("SN_P_1m_Full", "SHFE.sn2612P350000", "1m", "2026-11-05 22:28", "2026-11-06 00:08", 1),
        ("SN_P_3m_Early", "SHFE.sn2612P350000", "3m", "2026-11-05 22:33", "2026-11-06 00:12", 1),
        ("MO_C_1m_Squat", "CFFEX.MO2612-C-6000", "1m", "2026-11-26 14:49", "2026-11-27 14:58", 1),
        ("MO_C_3m_Staircase", "CFFEX.MO2612-C-6000", "3m", "2026-11-27 09:33", "2026-11-27 11:03", 1),
        ("MO_C_3m_Full", "CFFEX.MO2612-C-6000", "3m", "2026-11-27 10:18", "2026-11-27 14:57", 1),
    )
    evo_rows: List[Dict[str, Any]] = []
    hits_8 = {short: 0 for short, _ in V2_FM_SHORT}
    for tag, sym, tf, s0, s1, sd in evo_specs:
        bs = list(data_adapter.bars(ROOT, sym, tf, limit=25000, contract_id=f"tianqin:{sym}")["bars"])
        ts = np.array([int(b["time"]) for b in bs], dtype=np.int64)
        idx = np.where((ts >= _utc_ts(s0)) & (ts <= _utc_ts(s1)))[0]
        i0, i1 = int(idx[0]), int(idx[-1])
        lo = max(0, i0 - 420)
        sub = bs[lo : i1 + 5]
        sl = slice(i0 - lo, i1 - lo + 1)
        c2_ctx = precompute_ma_cascade_v2_context(
            [b["open"] for b in sub], [b["high"] for b in sub], [b["low"] for b in sub], [b["close"] for b in sub],
            include_ablations=False,
        )
        by_fm_e: Dict[str, Any] = {}
        for short, full in V2_FM_SHORT:
            d_s = scan_ma_cascade_v2_for_side(c2_ctx, sd, formulation=full)
            act = int(np.sum(d_s["is_any_cascade_active"][sl]))
            if act >= 8:
                hits_8[short] += 1
            st_sl = d_s["cascade_state"][sl]
            gm_or = int(np.bitwise_or.reduce(d_s["genesis_mask"][sl])) if len(st_sl) > 0 else 0
            by_fm_e[short] = {
                "active_bars": act,
                "pre_or_stair": int(np.sum(st_sl == CSV2_2_PREORBIT_OR_STAIR_ARMED)),
                "cs3_t1": int(np.sum(st_sl == CSV2_3_EARLY_T1_ORBIT_LEAD)),
                "t2_5060": int(np.sum(st_sl == CSV2_4_FLOOR_5060_T2)),
                "t25_60120": int(np.sum(st_sl == CSV2_5_BRIDGE_60120_T25)),
                "t3_120168": int(np.sum(st_sl == CSV2_6_GRAND_120168_T3)),
                "cs6_squat": int(np.sum(st_sl == CSV2_7_SQUAT_FLOOR_RESUME_CS6)),
                "has_box_a": bool((gm_or & GEN_BIT_BOX_COMP) != 0),
                "has_arc_b": bool((gm_or & GEN_BIT_SWEEP_ARC) != 0),
                "has_stair_c": bool((gm_or & GEN_BIT_STAIRCASE) != 0),
            }
        evo_rows.append({
            "tag": tag,
            "sym_clean": sym.replace("-", "_"),
            "tf": tf,
            "n_bars": int(i1 - i0 + 1),
            "by_fm": by_fm_e,
        })

    # Explicit ZPJ Contrast Check: SN 3m WeakWave1_0900 vs TrueWave1_2227 & MO 3m 10:18~10:27 zero dropout
    sn_bs = list(data_adapter.bars(ROOT, "SHFE.sn2612P350000", "3m", limit=5000, contract_id="tianqin:SHFE.sn2612P350000")["bars"])
    ts_sn = np.array([int(b["time"]) for b in sn_bs], dtype=np.int64)
    c2_sn = precompute_ma_cascade_v2_context(
        [b["open"] for b in sn_bs], [b["high"] for b in sn_bs], [b["low"] for b in sn_bs], [b["close"] for b in sn_bs],
        include_ablations=False,
    )
    box_sn = scan_box_ma_comp(c2_sn["box_ctx"])
    w1_sn = scan_wave1_deduction_for_side(c2_sn["wave1_ctx"], 1)
    idx_b1 = np.where((ts_sn >= _utc_ts("2026-11-04 22:33")) & (ts_sn <= _utc_ts("2026-11-05 09:03")))[0]
    idx_wk = np.where((ts_sn >= _utc_ts("2026-11-05 09:00")) & (ts_sn <= _utc_ts("2026-11-05 09:36")))[0]
    idx_tr = np.where((ts_sn >= _utc_ts("2026-11-05 22:27")) & (ts_sn <= _utc_ts("2026-11-05 22:45")))[0]

    mo_bs = list(data_adapter.bars(ROOT, "CFFEX.MO2612-C-6000", "3m", limit=5000, contract_id="tianqin:CFFEX.MO2612-C-6000")["bars"])
    ts_mo = np.array([int(b["time"]) for b in mo_bs], dtype=np.int64)
    c2_mo = precompute_ma_cascade_v2_context(
        [b["open"] for b in mo_bs], [b["high"] for b in mo_bs], [b["low"] for b in mo_bs], [b["close"] for b in mo_bs],
        include_ablations=False,
    )
    cas_mo = scan_ma_cascade_v2_for_side(c2_mo, 1)
    idx_1018 = np.where((ts_mo >= _utc_ts("2026-11-27 10:18")) & (ts_mo <= _utc_ts("2026-11-27 10:27")))[0]

    contrast_checks = {
        "sn_box1_bc1_bars": int(np.sum(box_sn["state"][idx_b1] == BC1_ACTIVE_COIL)),
        "sn_weak0900_w1_armed_bars": int(np.sum(w1_sn["is_preorbit_armed"][idx_wk])),
        "sn_true2227_w1_armed_bars": int(np.sum(w1_sn["is_preorbit_armed"][idx_tr])),
        "mo_1018_1027_active_bars": int(np.sum(cas_mo["is_any_cascade_active"][idx_1018])),
        "mo_1018_1027_total_bars": int(len(idx_1018)),
    }

    # 9 Pre-trend Sideways Chop Boxes (`645` bars) across V1_F2, V2_F1/F2/F3, and 4 Single-Lamp Ablations
    sids_chop_10 = ["S-0436", "S-0688", "S-0694", "S-0696", "S-0698", "S-0700", "S-0702", "S-0705", "S-0707", "S-0709"]
    eval_chop_keys = [("V1_F2", "V1_F2"), *V2_FM_SHORT, *ABL_SHORT]
    chop_acc = {k: {"tot": 0, "raw_t1": 0, "cs3_t1": 0, "cs6_sq": 0, "fresh_all": 0} for k, _ in eval_chop_keys}

    for sid in sids_chop_10:
        meta, bars = _load_sample_bars_with_fallback(sid)
        o = np.array([float(b["open"]) for b in bars], dtype=np.float64)
        h = np.array([float(b["high"]) for b in bars], dtype=np.float64)
        l = np.array([float(b["low"]) for b in bars], dtype=np.float64)
        c = np.array([float(b["close"]) for b in bars], dtype=np.float64)
        c2_ctx = precompute_ma_cascade_v2_context(o, h, l, c, include_ablations=True)
        c1_ctx = precompute_ma_cascade_context(o, h, l, c, shared_stack_v2_ctx=c2_ctx["stack_v2_ctx"])
        sctx = c2_ctx["stack_v2_ctx"]
        t2i = {int(b["time"]): i for i, b in enumerate(bars)}
        s35s = sorted([s for s in meta["ma_segments"] if s["period"] == 35], key=lambda x: x["start_time"])
        s50s = sorted([s for s in meta["ma_segments"] if s["period"] == 50], key=lambda x: x["start_time"])
        s60s = sorted([s for s in meta["ma_segments"] if s["period"] == 60], key=lambda x: x["start_time"])
        m35, m50, m60 = compute_sma(c, 35), compute_sma(c, 50), compute_sma(c, 60)
        atr = sctx["orb2035_ctx"]["atr14"]
        sp_arr = (np.maximum.reduce([m35, m50, m60]) - np.minimum.reduce([m35, m50, m60])) / np.where(atr > 0.0, atr, np.nan)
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
                sl_c = slice(found[0], found[1] + 1)
                nb = found[1] - found[0] + 1
                for k_short, k_full in eval_chop_keys:
                    acc = chop_acc[k_short]
                    acc["tot"] += nb
                    for sd in (1, -1):
                        stk_d = sctx["stack_by_form"]["F2_LinearParallel_Channel"][sd]
                        acc["raw_t1"] += int(np.sum(stk_d["stack_tier"][sl_c] == STK_T1_EARLY_2035_ONLY))
                        if k_short == "V1_F2":
                            cd = scan_ma_cascade_for_side(c1_ctx, sd)
                        else:
                            cd = scan_ma_cascade_v2_for_side(c2_ctx, sd, formulation=k_full)
                        acc["cs3_t1"] += int(np.sum(cd["is_early_t1_lead"][sl_c]))
                        acc["cs6_sq"] += int(np.sum(cd["is_t4_squat_resume"][sl_c]))
                        acc["fresh_all"] += int(np.sum(cd["is_fresh_cascade"][sl_c]))

    chop_summary: Dict[str, Any] = {}
    for k_short, _ in eval_chop_keys:
        a = chop_acc[k_short]
        tot = max(a["tot"], 1)
        chop_summary[k_short] = {
            "total_chop_bars": a["tot"],
            "fp_raw_t1_bars": a["raw_t1"],
            "fp_raw_t1_pct": round(a["raw_t1"] / tot * 100.0, 2),
            "fp_cs3_t1_bars": a["cs3_t1"],
            "fp_cs3_t1_pct": round(a["cs3_t1"] / tot * 100.0, 2),
            "fp_cs6_t4_bars": a["cs6_sq"],
            "fp_cs6_t4_pct": round(a["cs6_sq"] / tot * 100.0, 2),
            "fp_fresh_cascade_bars": a["fresh_all"],
            "fp_fresh_cascade_pct": round(a["fresh_all"] / tot * 100.0, 2),
        }

    gate1_pass = bool(
        hits_13["V2_F2"] == 13
        and hits_8["V2_F2"] == 8
        and opp_fp_13["V2_F2"] == 0
        and contrast_checks["sn_weak0900_w1_armed_bars"] == 0
        and contrast_checks["sn_true2227_w1_armed_bars"] >= 2
        and contrast_checks["mo_1018_1027_active_bars"] == contrast_checks["mo_1018_1027_total_bars"]
        and chop_summary["V2_F2"]["fp_cs3_t1_pct"] <= 6.0
    )
    return {
        "gate1_pass": gate1_pass,
        "hits_13": hits_13,
        "hits_8_evo": hits_8,
        "opp_fp_13": opp_fp_13,
        "t25_samples_rescued": t25_samples_rescued,
        "contrast_checks": contrast_checks,
        "samples_13": sample_rows,
        "evo_windows_8": evo_rows,
        "chop_9boxes": chop_summary,
    }


def _run_p0_checks() -> Dict[str, Any]:
    sha_map = {k: _sha12(p) for k, p in FROZEN_FILES.items()}
    frozen_ok = all(sha_map[k] == exp for k, exp in EXPECTED_SHA12.items())
    new_sha_map = {k: _sha12(p) for k, p in NEW_MODULAR_FILES.items()}

    def _run_ut(cmd: List[str]) -> int:
        p = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True, check=False)
        m = re.search(r"Ran (\d+) tests", p.stderr)
        return int(m.group(1)) if m and p.returncode == 0 else 0

    n_atomic_and_v2 = _run_ut([
        sys.executable, "-m", "unittest",
        "quant_lib/regimes/box_ma_compression_fsm/test_box_ma_comp_v1.py",
        "quant_lib/regimes/staircase_ma_combing_fsm/test_staircase_comb_v1.py",
        "quant_lib/regimes/wave1_deduction_arm_fsm/test_wave1_deduction_v1.py",
        "quant_lib/regimes/ma60120_corridor_bridge_fsm/test_ma60120_bridge_v1.py",
        "quant_lib/regimes/ma_cascade_progression_fsm/test_ma_cascade_v1.py",
        "quant_lib/regimes/ma_cascade_progression_fsm/test_ma_cascade_v2.py",
    ])
    n_core = _run_ut([sys.executable, "-m", "unittest", "discover", "-s", "e08_backtest/core_v1/tests", "-p", "test*.py"])

    def _collect_imports(src_text: str) -> List[str]:
        mods: List[str] = []
        for nd in ast.walk(ast.parse(src_text)):
            if isinstance(nd, ast.Import):
                mods.extend(a.name for a in nd.names)
            elif isinstance(nd, ast.ImportFrom) and nd.module:
                mods.append(nd.module)
        return mods

    all_imps = _collect_imports(Path(__file__).resolve().read_text(encoding="utf-8"))
    for p in NEW_MODULAR_FILES.values():
        all_imps.extend(_collect_imports(p.read_text(encoding="utf-8")))
    zero_big_ma = not any("big_ma_background" in m for m in all_imps)
    zero_exit_sim = not any(("quant_lib.exits" in m) or ("scurve_tier_routed_exit" in m) or ("orbit_rail_exit" in m) for m in all_imps)

    return {
        "p0_all_pass": bool(frozen_ok and n_atomic_and_v2 == 12 and n_core == 17 and zero_big_ma and zero_exit_sim),
        "frozen_sha12_ok": bool(frozen_ok),
        "frozen_count": len(FROZEN_FILES),
        "frozen_sha12": sha_map,
        "new_modular_sha12": new_sha_map,
        "run249_script_sha12": _sha12(Path(__file__).resolve()),
        "test_regime_6suites_count": n_atomic_and_v2,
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
    cc = g1["contrast_checks"]
    vd = res["verdicts"]
    ns = p0["new_modular_sha12"]
    lines: List[str] = [
        f"# Run {res['run_id']} Report: Modular 4_Lamps + `ma_cascade_v2` Gate_1 & Gate_2 Ablation Audit",
        "",
        "## Section_A: Executive Verdicts & P0 Integrity",
        f"- **Data Window**: `{res['design_window'][0]}..{res['design_window'][1]}` (`{res['n_standard_contracts']}` standard contracts + `{res['n_precious_contracts']}` precious `au/ag`, `total_bars = {res['total_bars_9tf']}`, `max_db_ts = {res['max_db_ts']}`, `val_look = {res['val_look']}`, `mt4_look = {res['mt4_look']}`, runtime `{res['elapsed_s']}s`).",
        f"- **Pre_Registered Verdicts**: **`Gate_1 = {vd['Gate_1_Modular_Shape_And_6Pct_Chop']}`** · **`H_M1_EarlyT1_And_PreOrbit = {vd['H_M1_EarlyT1_And_PreOrbit']}`** · **`H_M2_Bridge_60120_T25 = {vd['H_M2_Bridge_60120_T25_Positive']}`** · **`H_M3_V2_Beats_V1_And_SameGate_Rand = {vd['H_M3_V2_Beats_V1_And_SameGate_Rand']}`** · **`H_M4_TriGenesis_All_Positive = {vd['H_M4_TriGenesis_All_Positive']}`**.",
        f"- **P0 & Module Hashes**: `p0_all_pass = {p0['p0_all_pass']}`, `frozen_sha12_ok = {p0['frozen_sha12_ok']}` (`{p0['frozen_count']}` frozen modules intact), `regime_tests = {p0['test_regime_6suites_count']}`, `core_v1 = {p0['test_core_v1_count']}`, `zero_big_ma = {p0['zero_big_ma']}`, `zero_exit_or_account_sim = {p0['zero_exit_or_account_sim']}`.",
        f"  - `box_ma_comp_v1 = {ns['box_ma_comp_v1']}` · `staircase_comb_v1 = {ns['staircase_comb_v1']}` · `wave1_deduction_v1 = {ns['wave1_deduction_v1']}` · `ma60120_bridge_v1 = {ns['ma60120_bridge_v1']}` · `ma_cascade_v2 = {ns['ma_cascade_v2']}` · `run249_script = {p0['run249_script_sha12']}`.",
        f"- **Exact `SC_evo2` Reconciliation**: `sc_8tf_n = {res['sc_counts']['all_8tf']}` (`gold_8tf = {res['sc_counts']['gold_8tf']}`, `tierb_8tf = {res['sc_counts']['tierb_8tf']}`, `reconcile_ok = {res['reconcile_sc_evo2']}`).",
        f"- **Calibration Contrasts**: `sn_box1_bc1 = {cc['sn_box1_bc1_bars']}`, `sn_weak0900_armed = {cc['sn_weak0900_w1_armed_bars']}`, `sn_true2227_armed = {cc['sn_true2227_w1_armed_bars']}`, `mo_1018_1027_active = {cc['mo_1018_1027_active_bars']} / {cc['mo_1018_1027_total_bars']}`, `t25_rescued_str_v2_samples = {g1['t25_samples_rescued']}`.",
        "",
        "## Section_B: Gate_1 Shape, `T2.5` Bridge Coverage, & `<=6%` Chop Suppression",
        "### Gate_1A: ZPJ Evolution & Staircase Windows (`V2_F2`)",
        "| Anchor | Sym TF (`Bars`) | `Active` | `Pre/Stair` | `CS3_T1` | `T2_5060` | **`T25_60120`** | `T3_120168` | `CS6_Sq` | `BoxA / ArcB / StairC` |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---|",
    ]
    for er in g1["evo_windows_8"]:
        f2 = er["by_fm"]["V2_F2"]
        lines.append(
            f"| `{er['tag']}` | `{er['sym_clean']} {er['tf']}` ({er['n_bars']}) | "
            f"**{f2['active_bars']}** | {f2['pre_or_stair']} | {f2['cs3_t1']} | {f2['t2_5060']} | "
            f"**{f2['t25_60120']}** | {f2['t3_120168']} | {f2['cs6_squat']} | "
            f"`{f2['has_box_a']} / {f2['has_arc_b']} / {f2['has_stair_c']}` |"
        )

    lines.extend([
        "",
        "### Gate_1B: `STR_V2` 13 Orbit Samples (`V2_F2`)",
        "| Sample | Sym TF (`Bars`) | `Active` | `Pre/Stair` | `CS3_T1` | `T2_5060` | **`T25_60120`** | `T3_120168` | `CS6_Sq` | `BoxA / ArcB / StairC` | `Opp_FP` |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---|---:|",
    ])
    for sr in g1["samples_13"]:
        f2 = sr["by_fm"]["V2_F2"]
        lines.append(
            f"| `{sr['sid_clean']}` | `{sr['sym']} {sr['tf']}` ({sr['n_bars']}) | "
            f"**{f2['active_bars']}** | {f2['pre_or_stair']} | {f2['cs3_t1']} | {f2['t2_5060']} | "
            f"**{f2['t25_60120']}** | {f2['t3_120168']} | {f2['cs6_squat']} | "
            f"`{f2['has_box_a']} / {f2['has_arc_b']} / {f2['has_stair_c']}` | {f2['opp_fp']} |"
        )

    lines.extend([
        "",
        "### Gate_1C: Pre_Trend Sideways Chop Boxes (`645` Bars) — `V1` vs `V2` & Single_Lamp Ablations",
        "| Variant | Chop Bars | Raw `T1_2035_Only` FP | **`CS3_Early_T1` FP** | `CS6_Squat` FP | `Fresh_Cascade` Total FP |",
        "|---|---:|---:|---:|---:|---:|",
    ])
    for k_short, cs in g1["chop_9boxes"].items():
        lines.append(
            f"| `{k_short}` | {cs['total_chop_bars']} | {cs['fp_raw_t1_bars']} ({cs['fp_raw_t1_pct']:.2f}%) | "
            f"**{cs['fp_cs3_t1_bars']} ({cs['fp_cs3_t1_pct']:.2f}%)** | "
            f"{cs['fp_cs6_t4_bars']} ({cs['fp_cs6_t4_pct']:.2f}%) | "
            f"{cs['fp_fresh_cascade_bars']} ({cs['fp_fresh_cascade_pct']:.2f}%) |"
        )

    lines.extend([
        "",
        "## Section_C: Gate_2 Track_I — Lifecycle Stages & `V1` vs `V2` (`All_8TF` & `Swing_60m_1d`)",
        "| Scope & Regime Bucket | N | ret5 (`2t`) | ret10 (`2t`) | **ret20 (`2t` / gross)** | MFE20 / MAE20 | WR20% | H1 / H2 (`2t`) | dedup20 (`N`) | ΔUncond (`Seeds`) | ΔSameGate (`Seeds`) |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ])
    for k, st in res["gate2_lifecycle"].items():
        lines.append(_fmt_row_md(k, st, show_rand=True))

    lines.extend([
        "",
        "## Section_D: Gate_2 Track_II — Single_Lamp Ablation Matrix (`AGENTS.md` Rule_4)",
        "| Ablation Variant | N | ret5 (`2t`) | ret10 (`2t`) | **ret20 (`2t` / gross)** | MFE20 / MAE20 | WR20% | H1 / H2 (`2t`) | dedup20 (`N`) |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ])
    for k, st in res["gate2_ablation"].items():
        lines.append(_fmt_row_md(k, st, show_rand=False))

    lines.extend([
        "",
        "## Section_E: Gate_2 Track_III — Tri_Genesis (`BoxA / ArcB / StairC`), Small_TF `SNR`, & `SC_evo2`",
        "| Bucket | N | ret5 (`2t`) | ret10 (`2t`) | **ret20 (`2t` / gross)** | MFE20 / MAE20 | WR20% | H1 / H2 (`2t`) | dedup20 (`N`) |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ])
    for k, st in res["gate2_trigenesis_and_snr"].items():
        lines.append(_fmt_row_md(k, st, show_rand=False))

    lines.extend([
        "",
        "## Section_F: Per_Timeframe Breakdown (`3m..1d` + `2d` + `au/ag` Diagnostic)",
        "| TF | Base `FastS` | `V1_F2 Fresh` | **`V2_F2 Pre/T1`** | **`V2_F2 T25_60120`** | **`V2_F2 Routed`** | `V2_F2 Late` |",
        "|---|---|---|---|---|---|---|",
    ])
    for tf, rtf in res["by_tf"].items():
        lines.append(
            f"| `{tf}` | {rtf['base']['n']} / {rtf['base']['ret20_2t']:+.4f} | "
            f"{rtf['v1_fresh']['n']} / {rtf['v1_fresh']['ret20_2t']:+.4f} | "
            f"{rtf['v2_pre_t1']['n']} / **{rtf['v2_pre_t1']['ret20_2t']:+.4f}** | "
            f"{rtf['v2_t25']['n']} / **{rtf['v2_t25']['ret20_2t']:+.4f}** | "
            f"{rtf['v2_routed']['n']} / **{rtf['v2_routed']['ret20_2t']:+.4f}** | "
            f"{rtf['v2_late']['n']} / {rtf['v2_late']['ret20_2t']:+.4f} |"
        )

    au = res["au_ag_diag"]
    lines.extend([
        "",
        f"- **Precious `au/ag` Diagnostic (`5m..1d`)**: Non_`Evo2` `FastS` Base `{au['fast_base']['n']}` (`{au['fast_base']['ret20_2t']:+.4f}`) -> `V2_F2 Routed` `{au['fast_v2_routed']['n']}` (`{au['fast_v2_routed']['ret20_2t']:+.4f}`) / `T25_Bridge_60120` `{au['fast_t25']['n']}` (`{au['fast_t25']['ret20_2t']:+.4f}`) vs `T6_Conflict` `{au['fast_conflict']['n']}` (`{au['fast_conflict']['ret20_2t']:+.4f}`).",
        "",
    ])
    return "\n".join(lines)


def main() -> None:
    t0_wall = time.time()
    print("[Run 249] Starting P0 checks...", flush=True)
    p0 = _run_p0_checks()
    print(f"[Run 249] P0 done in {time.time() - t0_wall:.1f}s (p0_all_pass={p0['p0_all_pass']})", flush=True)

    all_syms = list(CONTRACTS_15) + list(EXTRA_PRECIOUS_2)
    n_workers = min(8, os.cpu_count() or 4)
    ctx_mp = mp.get_context("spawn")
    sym_results: List[Dict[str, Any]] = []
    with ctx_mp.Pool(processes=n_workers) as pool:
        for idx_s, res_s in enumerate(pool.imap(_process_symbol, all_syms), 1):
            sym_results.append(res_s)
            print(f"[Run 249] Symbol {idx_s}/{len(all_syms)} {res_s['sym']} done ({time.time() - t0_wall:.1f}s)", flush=True)

    print("[Run 249] Running Gate 1 audit...", flush=True)
    gate1 = _run_gate1_audit()
    print(f"[Run 249] Gate 1 done ({time.time() - t0_wall:.1f}s, gate1_pass={gate1['gate1_pass']})", flush=True)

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

    # Track I: Lifecycle & V1 vs V2
    g2_life: Dict[str, Dict[str, Any]] = {
        "All8TF__Base_Unfiltered": _subset_stats(fs_8tf),
        "All8TF__Raw_T1_Rejected_By_V2F2": _subset_stats(
            [r for r in fs_8tf if r["raw_tier"] == STK_T1_EARLY_2035_ONLY and not r["et1_V2_F2"]]
        ),
        "All8TF__V1_F2__Fresh_Cascade_Baseline": _subset_stats(
            [r for r in fs_8tf if r["v1_fresh"]],
            rand_sums_15.get("All8TF_Uncond_V1Fresh"),
            rand_cnts_15.get("All8TF_Uncond_V1Fresh", 0),
            rand_sums_15.get("All8TF_SameGate_V1Fresh"),
            rand_cnts_15.get("All8TF_SameGate_V1Fresh", 0),
        ),
        "All8TF__V2_F2__CSV2_2_PreOrbit_Or_Stair": _subset_stats([r for r in fs_8tf if r["pre_V2_F2"]]),
        "All8TF__V2_F2__Wave1_Deduction_Armed": _subset_stats([r for r in fs_8tf if r["w1_arm_F2"]]),
        "All8TF__V2_F2__Staircase_HL_Pullback": _subset_stats([r for r in fs_8tf if r["stair_pb_F2"]]),
        "All8TF__V2_F2__CSV2_3_Early_T1_Lead": _subset_stats([r for r in fs_8tf if r["et1_V2_F2"]]),
        "All8TF__V2_F2__CSV2_4_Floor_5060_T2": _subset_stats([r for r in fs_8tf if r["t20_V2_F2"]]),
        "All8TF__V2_F2__CSV2_5_Bridge_60120_T25": _subset_stats(
            [r for r in fs_8tf if r["t25_V2_F2"]],
            rand_sums_15.get("All8TF_Uncond_T25"),
            rand_cnts_15.get("All8TF_Uncond_T25", 0),
            rand_sums_15.get("All8TF_SameGate_T25"),
            rand_cnts_15.get("All8TF_SameGate_T25", 0),
        ),
        "All8TF__V2_F2__CSV2_6_Grand_120168_T3": _subset_stats([r for r in fs_8tf if r["t30_V2_F2"]]),
        "All8TF__V2_F2__CSV2_7_Squat_CS6": _subset_stats([r for r in fs_8tf if r["sq4_V2_F2"]]),
        "All8TF__V2_F2__Fresh_Cascade_All": _subset_stats(
            [r for r in fs_8tf if r["fresh_V2_F2"]],
            rand_sums_15.get("All8TF_Uncond_V2Fresh"),
            rand_cnts_15.get("All8TF_Uncond_V2Fresh", 0),
            rand_sums_15.get("All8TF_SameGate_V2Fresh"),
            rand_cnts_15.get("All8TF_SameGate_V2Fresh", 0),
        ),
        "All8TF__V2_F2__Routed_NoSub60mSquat": _subset_stats(
            [r for r in fs_8tf if r["routed_V2_F2"]],
            rand_sums_15.get("All8TF_Uncond_V2Routed"),
            rand_cnts_15.get("All8TF_Uncond_V2Routed", 0),
            rand_sums_15.get("All8TF_SameGate_V2Routed"),
            rand_cnts_15.get("All8TF_SameGate_V2Routed", 0),
        ),
        "All8TF__V2_F1__Routed_NoSub60mSquat": _subset_stats([r for r in fs_8tf if r["routed_V2_F1"]]),
        "All8TF__V2_F3__Routed_NoSub60mSquat": _subset_stats([r for r in fs_8tf if r["routed_V2_F3"]]),
        "All8TF__V2_F2__Late_Exhaust": _subset_stats([r for r in fs_8tf if r["late_V2_F2"]]),
        "Core15m1d__V1_F2_Fresh": _subset_stats([r for r in fs_core if r["v1_fresh"]]),
        "Core15m1d__V2_F2_Routed": _subset_stats([r for r in fs_core if r["routed_V2_F2"]]),
        "Core15m1d__V2_F2_Bridge_60120_T25": _subset_stats([r for r in fs_core if r["t25_V2_F2"]]),
        "Swing60m1d__V1_F2_Fresh_Baseline": _subset_stats(
            [r for r in fs_swing if r["v1_fresh"]],
            rand_sums_15.get("Swing_Uncond_V1Fresh"),
            rand_cnts_15.get("Swing_Uncond_V1Fresh", 0),
            rand_sums_15.get("Swing_SameGate_V1Fresh"),
            rand_cnts_15.get("Swing_SameGate_V1Fresh", 0),
        ),
        "Swing60m1d__V2_F2__PreOrbit_Union_T1": _subset_stats(
            [r for r in fs_swing if r["pre_V2_F2"] or r["et1_V2_F2"]]
        ),
        "Swing60m1d__V2_F2__T2_5060_Only": _subset_stats([r for r in fs_swing if r["t20_V2_F2"]]),
        "Swing60m1d__V2_F2__T25_Bridge_60120": _subset_stats([r for r in fs_swing if r["t25_V2_F2"]]),
        "Swing60m1d__V2_F2__T3_Grand_120168": _subset_stats([r for r in fs_swing if r["t30_V2_F2"]]),
        "Swing60m1d__V2_F2__Fresh_Cascade_All": _subset_stats(
            [r for r in fs_swing if r["fresh_V2_F2"]],
            rand_sums_15.get("Swing_Uncond_V2Fresh"),
            rand_cnts_15.get("Swing_Uncond_V2Fresh", 0),
            rand_sums_15.get("Swing_SameGate_V2Fresh"),
            rand_cnts_15.get("Swing_SameGate_V2Fresh", 0),
        ),
        "Swing60m1d__V2_F1__Fresh_Cascade_All": _subset_stats([r for r in fs_swing if r["fresh_V2_F1"]]),
        "Swing60m1d__V2_F3__Fresh_Cascade_All": _subset_stats([r for r in fs_swing if r["fresh_V2_F3"]]),
        "Swing60m1d__V2_F2__Late_Exhaust": _subset_stats([r for r in fs_swing if r["late_V2_F2"]]),
    }

    # Track II: Single-Lamp Ablation Matrix (`All8TF Routed` & `Swing60m1d`)
    g2_abl: Dict[str, Dict[str, Any]] = {
        "All8TF_Routed__V2_F2_Full_4Lamps": _subset_stats([r for r in fs_8tf if r["routed_V2_F2"]]),
        "All8TF_Routed__Abl_NoBoxComp": _subset_stats([r for r in fs_8tf if r["routed_Abl_NoBoxComp"]]),
        "All8TF_Routed__Abl_NoStaircase": _subset_stats([r for r in fs_8tf if r["routed_Abl_NoStaircase"]]),
        "All8TF_Routed__Abl_NoWave1Ded": _subset_stats([r for r in fs_8tf if r["routed_Abl_NoWave1Ded"]]),
        "All8TF_Routed__Abl_NoBridge60120": _subset_stats([r for r in fs_8tf if r["routed_Abl_NoBridge60120"]]),
        "All8TF_Fresh__V1_F2_OldBase": _subset_stats([r for r in fs_8tf if r["v1_fresh"]]),
        "Swing60m1d__V2_F2_Full_4Lamps": _subset_stats([r for r in fs_swing if r["fresh_V2_F2"]]),
        "Swing60m1d__Abl_NoBoxComp": _subset_stats([r for r in fs_swing if r["fresh_Abl_NoBoxComp"]]),
        "Swing60m1d__Abl_NoStaircase": _subset_stats([r for r in fs_swing if r["fresh_Abl_NoStaircase"]]),
        "Swing60m1d__Abl_NoWave1Ded": _subset_stats([r for r in fs_swing if r["fresh_Abl_NoWave1Ded"]]),
        "Swing60m1d__Abl_NoBridge60120": _subset_stats([r for r in fs_swing if r["fresh_Abl_NoBridge60120"]]),
        "Swing60m1d__V1_F2_OldBase": _subset_stats([r for r in fs_swing if r["v1_fresh"]]),
    }

    # Track III: Tri-Genesis (`BoxA / ArcB / StairC`), Small-TF SNR, & SC_evo2
    v2_rt_8 = [r for r in fs_8tf if r["routed_V2_F2"]]
    v2_fr_sw = [r for r in fs_swing if r["fresh_V2_F2"]]
    g2_tri: Dict[str, Dict[str, Any]] = {
        "All8TF_V2Routed__Has_BoxComp_A": _subset_stats([r for r in v2_rt_8 if (r["gm_V2_F2"] & GEN_BIT_BOX_COMP) != 0]),
        "All8TF_V2Routed__Has_SweepArc_B": _subset_stats([r for r in v2_rt_8 if (r["gm_V2_F2"] & GEN_BIT_SWEEP_ARC) != 0]),
        "All8TF_V2Routed__Has_Staircase_C": _subset_stats([r for r in v2_rt_8 if (r["gm_V2_F2"] & GEN_BIT_STAIRCASE) != 0]),
        "Swing_V2Fresh__Has_BoxComp_A": _subset_stats([r for r in v2_fr_sw if (r["gm_V2_F2"] & GEN_BIT_BOX_COMP) != 0]),
        "Swing_V2Fresh__Has_SweepArc_B": _subset_stats([r for r in v2_fr_sw if (r["gm_V2_F2"] & GEN_BIT_SWEEP_ARC) != 0]),
        "Swing_V2Fresh__Has_Staircase_C": _subset_stats([r for r in v2_fr_sw if (r["gm_V2_F2"] & GEN_BIT_STAIRCASE) != 0]),
        "Swing_V2Fresh__Pure_Staircase_NoBox": _subset_stats(
            [r for r in v2_fr_sw if (r["gm_V2_F2"] & GEN_BIT_STAIRCASE) != 0 and (r["gm_V2_F2"] & GEN_BIT_BOX_COMP) == 0]
        ),
        "Small3m15m_HiSNR_ge15t__V2_F2_Routed": _subset_stats([r for r in fs_small if r["hi_snr"] and r["routed_V2_F2"]]),
        "Small3m15m_HiSNR_ge15t__V2_F2_T25_Bridge": _subset_stats([r for r in fs_small if r["hi_snr"] and r["t25_V2_F2"]]),
        "Small3m15m_LoSNR_lt15t__V2_F2_Routed": _subset_stats([r for r in fs_small if (not r["hi_snr"]) and r["routed_V2_F2"]]),
        "SC_Gold_Core_8TF__Base_All": _subset_stats(gold_8tf),
        "SC_Gold_Core_8TF__V2_F2_Fresh_All": _subset_stats([r for r in gold_8tf if r["fresh_V2_F2"]]),
        "SC_Gold_Core_8TF__V2_F2_PreOrbit_Or_T1": _subset_stats([r for r in gold_8tf if r["pre_V2_F2"] or r["et1_V2_F2"]]),
        "SC_Gold_Core_8TF__V2_F2_T25_Bridge_60120": _subset_stats([r for r in gold_8tf if r["t25_V2_F2"]]),
        "SC_Gold_Core_8TF__V2_F2_CS6_Squat": _subset_stats([r for r in gold_8tf if r["sq4_V2_F2"]]),
        "SC_Tier_B_8TF__V2_F2_Fresh_All": _subset_stats([r for r in tierb_8tf if r["fresh_V2_F2"]]),
    }

    by_tf_table: Dict[str, Dict[str, Any]] = {}
    for tf in (*TFS_9, "2d"):
        rows_t = [r for r in fs_15 if r["tf"] == tf]
        by_tf_table[tf] = {
            "base": _agg(rows_t),
            "v1_fresh": _agg([r for r in rows_t if r["v1_fresh"]]),
            "v2_pre_t1": _agg([r for r in rows_t if r["pre_V2_F2"] or r["et1_V2_F2"]]),
            "v2_t25": _agg([r for r in rows_t if r["t25_V2_F2"]]),
            "v2_routed": _agg([r for r in rows_t if r["routed_V2_F2"]]),
            "v2_late": _agg([r for r in rows_t if r["late_V2_F2"]]),
        }

    fs_auag = [r for s in EXTRA_PRECIOUS_2 for r in by_sym[s]["fast_s_rows"] if r["tf"] in TFS_8]
    au_ag_diag = {
        "fast_base": _subset_stats(fs_auag),
        "fast_v2_routed": _subset_stats([r for r in fs_auag if r["routed_V2_F2"]]),
        "fast_t25": _subset_stats([r for r in fs_auag if r["t25_V2_F2"]]),
        "fast_conflict": _subset_stats([r for r in fs_auag if r["raw_tier"] == STK_T6_CONFLICT_COUNTER_FLOOR]),
    }

    # Pre-registered Verdicts
    t1_8 = g2_life["All8TF__V2_F2__CSV2_3_Early_T1_Lead"]
    t1_rej = g2_life["All8TF__Raw_T1_Rejected_By_V2F2"]
    w1_8 = g2_life["All8TF__V2_F2__Wave1_Deduction_Armed"]
    h_m1 = bool(
        t1_8["n"] >= 30
        and t1_8["ret20_2t"] > 0.0
        and t1_8["half1_ret20_2t"] > 0.0
        and t1_8["half2_ret20_2t"] > 0.0
        and (t1_8["ret20_2t"] - t1_rej["ret20_2t"]) >= 0.12
    )

    t25_8 = g2_life["All8TF__V2_F2__CSV2_5_Bridge_60120_T25"]
    t25_sw = g2_life["Swing60m1d__V2_F2__T25_Bridge_60120"]
    h_m2 = bool(
        (t25_8["n"] >= 30 and t25_8["ret20_2t"] > 0.0 and t25_8["half1_ret20_2t"] > 0.0 and t25_8["half2_ret20_2t"] > 0.0)
        or (t25_sw["n"] >= 30 and t25_sw["ret20_2t"] >= 0.15 and t25_sw["half1_ret20_2t"] > 0.0 and t25_sw["half2_ret20_2t"] > 0.0)
    )

    v2_rt8 = g2_life["All8TF__V2_F2__Routed_NoSub60mSquat"]
    v1_fr8 = g2_life["All8TF__V1_F2__Fresh_Cascade_Baseline"]
    v2_sw = g2_life["Swing60m1d__V2_F2__Fresh_Cascade_All"]
    h_m3 = bool(
        v2_rt8["ret20_2t"] > v1_fr8["ret20_2t"]
        and v2_rt8["delta_uncond_rand_2t"] > 0.0
        and v2_rt8["delta_samegate_rand_2t"] > 0.0
        and v2_sw["ret20_2t"] >= 0.20
        and v2_sw["half1_ret20_2t"] > 0.0
        and v2_sw["half2_ret20_2t"] > 0.0
        and v2_sw["delta_samegate_rand_2t"] > 0.0
    )

    ga_sw = g2_tri["Swing_V2Fresh__Has_BoxComp_A"]
    gb_sw = g2_tri["Swing_V2Fresh__Has_SweepArc_B"]
    gc_sw = g2_tri["Swing_V2Fresh__Has_Staircase_C"]
    h_m4 = bool(
        ga_sw["n"] >= 20 and ga_sw["ret20_2t"] > 0.0
        and gb_sw["n"] >= 20 and gb_sw["ret20_2t"] > 0.0
        and gc_sw["n"] >= 20 and gc_sw["ret20_2t"] > 0.0
    )

    verdicts = {
        "Gate_1_Modular_Shape_And_6Pct_Chop": "PASS" if gate1["gate1_pass"] else "FAIL",
        "H_M1_EarlyT1_And_PreOrbit": "PASS" if h_m1 else "FAIL",
        "H_M2_Bridge_60120_T25_Positive": "PASS" if h_m2 else "FAIL",
        "H_M3_V2_Beats_V1_And_SameGate_Rand": "PASS" if h_m3 else "FAIL",
        "H_M4_TriGenesis_All_Positive": "PASS" if h_m4 else "FAIL",
    }

    elapsed_s = round(time.time() - t0_wall, 2)
    result_payload: Dict[str, Any] = {
        "run_id": RUN_ID,
        "slug": "2026-11-28_249_modular_4lamps_ma_cascade_v2_gate12_ag_explore",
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
        "gate2_lifecycle": g2_life,
        "gate2_ablation": g2_abl,
        "gate2_trigenesis_and_snr": g2_tri,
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
        "formula_entry": "quant_lib/regimes/ma_cascade_progression_fsm/ma_cascade_v2.py",
        "atomic_modules": [str(p.relative_to(ROOT)) for p in NEW_MODULAR_FILES.values()],
        "samples_pool": "quant_lib/regimes/ma_cascade_progression_fsm/samples_pool.json",
        "positive_samples": [x["sample_id"] for x in pool_json["positive_samples"]],
        "missed_or_blocked_samples": [x["sample_id"] for x in pool_json["missed_or_blocked_samples"]],
        "negative_samples": [x["sample_id"] for x in pool_json["hard_negative_samples"]],
        "judgments_summary": {
            "hits_13": gate1["hits_13"],
            "hits_8_evo": gate1["hits_8_evo"],
            "opp_fp_13": gate1["opp_fp_13"],
            "chop_v2_f2_pct": gate1["chop_9boxes"]["V2_F2"]["fp_cs3_t1_pct"],
        },
        "review_queues": [],
    }
    MANIFEST_OUT.write_text(json.dumps(manifest_payload, ensure_ascii=False, indent=2), encoding="utf-8")

    print(json.dumps({
        "run_249_done": True,
        "p0_all_pass": p0["p0_all_pass"],
        "reconcile_2913": reconcile_ok,
        "report_num_verify": ok_num,
        "elapsed_s": elapsed_s,
        "verdicts": verdicts,
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
