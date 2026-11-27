"""Run 245: D-78 Gate 1 + Gate 2 Explore — `ma2035_orbit_fsm/ma2035_orbit_v1` Parallel Orbit FSM,
4-Layer Modular Trend Stack (`50/60` Narrow Floor + `120/168` Narrow Floor + `MA35` Orbit/S Mode +
`20-35` Parallel Orbit), Missed-Ignition Mid-Trend Fast S-Curve Re-Entry (`5-10-20` / `10-20-35`
`IT3_NonEvo2` & `S_MA5/S_MA10 + GoodK`), and Mid-Trend `O4_DECAY_EXIT_WARN` Stall Study.

Strictly `Design_2025_2026 ONLY` (`15` standard Tianqin index contracts x `8` TFs `5m..1d` + `2d` +
`au/ag` diagnostic, `Val_Look=0`, `MT4_Look=0`, ZERO stop-loss / ZERO exit / ZERO account backtests).

Usage:
    .venv/bin/python quant_lib/backtests/2026-11-27_245_ma2035_orbit_and_4layer_stack_gate12_ag_explore/run245_ma2035_orbit_and_4layer_stack_gate12.py
"""
from __future__ import annotations

import ast
import datetime as dt
import gzip
import hashlib
import json
import multiprocessing as mp
import os

os.environ.setdefault("VECLIB_MAXIMUM_THREADS", "1")
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("OMP_NUM_THREADS", "1")

import pathlib
import re
import subprocess
import sys
import time
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

_ROOT = pathlib.Path(__file__).resolve().parents[3]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))
if str(_ROOT / "research-ui") not in sys.path:
    sys.path.insert(0, str(_ROOT / "research-ui"))

import data_adapter  # noqa: E402
from e08_backtest.core_v1.data import get_symbol_tick  # noqa: E402
from live_monitor.incubator.runner import _strict_close_ts  # noqa: E402
from quant_lib.entries.s_curve.scurve_evolved_v2 import scan_scurve_evolved_v2  # noqa: E402
from quant_lib.regimes.in_trend_s_fsm.v1 import (  # noqa: E402
    STATE_IT3_CONFIRM,
    scan_in_trend_s_for_side,
)
from quant_lib.regimes.kline_primitives.two_bar_k import scan_two_bar_k  # noqa: E402
from quant_lib.regimes.ma2035_orbit_fsm.ma2035_orbit_v1 import (  # noqa: E402
    DECAY_CLIMAX_STALL,
    DECAY_RAIL_BREAK,
    ORBIT_FORMULATIONS,
    REL35_ORBIT_WITH_5060,
    REL35_SCURVE_ON_5060,
    STK_T0_NEUTRAL_CHOP,
    STK_T1_EARLY_2035_ONLY,
    STK_T2_SINGLE_FLOOR_ORBIT,
    STK_T3_DUAL_FLOOR_ORBIT,
    STK_T4_FLOOR_WITHOUT_2035,
    STK_T5_DECAY_EXIT_WARN,
    STK_T6_CONFLICT_COUNTER_FLOOR,
    precompute_four_layer_stack_context,
)
from quant_lib.regimes.multi_ma_s_fsm.v3 import TIER_T1_CORE, TIER_T2_GOOD  # noqa: E402
from quant_lib.regimes.multi_ma_s_fsm.v5_ignition_refined import (  # noqa: E402
    precompute_multi_s_v5_context,
)
from quant_lib.regimes.single_ma_s_fsm.v1 import (  # noqa: E402
    STATE_S4_TURN_CONFIRM,
    scan_single_ma_s_fsm,
)
from quant_lib.regimes.twin_ma_floor_fsm.v1 import compute_atr14, compute_sma  # noqa: E402

RUN_DIR = pathlib.Path(__file__).resolve().parent
JSON_OUT = RUN_DIR / "result.json"
MD_OUT = RUN_DIR / "report.md"
MANIFEST_OUT = RUN_DIR / "samples_manifest.json"

DESIGN_START = 1735689600
DESIGN_END = 1795140000
WARMUP_SC = 200
WARMUP_FLOOR = 340
N_RAND_SEEDS = 20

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
EXTRA_PRECIOUS_2: Tuple[str, ...] = (
    "KQ.i@SHFE.au",
    "KQ.i@SHFE.ag",
)

TFS_8: Tuple[str, ...] = ("5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d")
ALL_LOAD_TFS: Tuple[str, ...] = ("5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d", "2d", "4d", "8d")
PARENT_TFS: Tuple[str, ...] = ("15m", "30m", "60m", "120m", "240m", "1d", "2d", "4d", "8d")
TF_RANK: Dict[str, int] = {tf: i for i, tf in enumerate(ALL_LOAD_TFS)}

HTF_K_LO = 3.5
HTF_K_HI = 24.0

FM_SHORT: Tuple[Tuple[str, str], ...] = (
    ("F1", "F1_IsoRibbon_EchoFreeOrbit"),
    ("F2", "F2_LinearParallel_Channel"),
    ("F3", "F3_Coupled35_DualModeOrbit"),
)

FROZEN_FILES: Dict[str, pathlib.Path] = {
    "scurve_evolved_v2": _ROOT / "quant_lib/entries/s_curve/scurve_evolved_v2.py",
    "scurve_tier_routed_exit_v1": _ROOT / "quant_lib/exits/scurve_tier_routed_exit/v1.py",
    "two_bar_k": _ROOT / "quant_lib/regimes/kline_primitives/two_bar_k.py",
    "ma355060_orbit_fsm_v1": _ROOT / "quant_lib/regimes/ma355060_orbit_fsm/v1.py",
    "ma5060_dynamic_support_v1": _ROOT / "quant_lib/regimes/ma5060_dynamic_support/v1.py",
    "twin_ma_floor_fsm_v1": _ROOT / "quant_lib/regimes/twin_ma_floor_fsm/v1.py",
    "in_trend_s_fsm_v1": _ROOT / "quant_lib/regimes/in_trend_s_fsm/v1.py",
    "scurve_evo2_full_routed_5m_1d_v1": _ROOT / "quant_lib/strategies/scurve_evo2_full_routed_5m_1d_v1.py",
    "scurve_evo2_full_routed_5m_1d_v2": _ROOT / "quant_lib/strategies/scurve_evo2_full_routed_5m_1d_v2.py",
    "scurve_evo2_gold_ait_5m_2d_v1": _ROOT / "quant_lib/strategies/scurve_evo2_gold_ait_5m_2d_v1.py",
    "scurve_evo2_gold_ait_5m_2d_v2": _ROOT / "quant_lib/strategies/scurve_evo2_gold_ait_5m_2d_v2.py",
}
EXPECTED_SHA12: Dict[str, str] = {
    "scurve_evolved_v2": "9ce5cabe2cfb",
    "scurve_tier_routed_exit_v1": "08d62ae63ccb",
    "two_bar_k": "9b218bded52a",
    "ma355060_orbit_fsm_v1": "708f2861224b",
    "ma5060_dynamic_support_v1": "6a3363af0b38",
    "twin_ma_floor_fsm_v1": "e13ee9b030d4",
    "scurve_evo2_full_routed_5m_1d_v1": "8ee37272c799",
    "scurve_evo2_full_routed_5m_1d_v2": "d74e0f7b076a",
    "scurve_evo2_gold_ait_5m_2d_v1": "6a6def6a84a3",
    "scurve_evo2_gold_ait_5m_2d_v2": "75daa22b8fd9",
}


def _sha12(path: pathlib.Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:12]


def _fmt_chart_t(ts: int) -> str:
    return dt.datetime.fromtimestamp(int(ts), dt.timezone.utc).strftime("%Y-%m-%d %H:%M")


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
            "ret20_med_2t": 0.0,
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
        "ret20_med_2t": round(float(np.median(r20_2t)), 4),
        "mfe20": round(float(np.mean(mfe)), 4),
        "mae20": round(float(np.mean(mae)), 4),
        "wr20_2t": round(float(np.mean(r20_2t > 0.0) * 100.0), 2),
    }


def _subset_stats(
    rows: Sequence[Dict[str, Any]],
    rand_sums_2t: Optional[np.ndarray] = None,
    rand_cnt: int = 0,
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
    if rand_sums_2t is not None and rand_cnt > 0 and all_st["n"] > 0:
        seed_means = rand_sums_2t / float(rand_cnt)
        rm = float(np.mean(seed_means))
        beats = int(np.sum(all_st["ret20_2t"] > seed_means))
        out["rand20_2t"] = round(rm, 4)
        out["delta_rand_2t"] = round(float(all_st["ret20_2t"] - rm), 4)
        out["beat_seeds"] = beats
    else:
        out["rand20_2t"] = 0.0
        out["delta_rand_2t"] = 0.0
        out["beat_seeds"] = 0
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
        bs = list(data_adapter.bars(_ROOT, sym, tf, limit=100000, contract_id=f"tianqin:{sym}")["bars"])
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


def _extract_stack_tags_at_j(sctx: Dict[str, Any], j_fl: int, sd: int) -> Dict[str, Any]:
    tags: Dict[str, Any] = {}
    for short, full in FM_SHORT:
        d = sctx["stack_by_form"][full][sd]
        orb = sctx["orb2035_ctx"]["formulations"][full][sd]
        tags[f"tier_{short}"] = int(d["stack_tier"][j_fl])
        tags[f"stk_{short}"] = bool(d["is_stacked_trend"][j_fl])
        tags[f"rel35_{short}"] = int(d["rel35_mode"][j_fl])
        tags[f"a2035_{short}"] = bool(d["act_2035"][j_fl])
        tags[f"a5060_{short}"] = bool(d["act_5060"][j_fl])
        tags[f"a120_{short}"] = bool(d["act_120168"][j_fl])
        tags[f"opp_{short}"] = bool(d["opp_narrow_floor"][j_fl])
        tags[f"orb_st_{short}"] = int(orb["state"][j_fl])
    return tags


def _is_rainbow_good_k(
    o: np.ndarray, h: np.ndarray, l: np.ndarray, c: np.ndarray, atr: np.ndarray, j: int, sd: int
) -> bool:
    """ZPJ S-0506 / S-0405 directional good-K without long forward wick (`没有长上影 + 顺势实体 >= 0.30 ATR`)."""
    rng = float(h[j] - l[j])
    a = float(atr[j])
    if rng <= 0.0 or not np.isfinite(a) or a <= 0.0:
        return False
    sf = float(sd)
    body = sf * float(c[j] - o[j])
    fwd_wick = float(h[j] - max(o[j], c[j])) if sd == 1 else float(min(o[j], c[j]) - l[j])
    return (body >= 0.30 * a) and (fwd_wick <= 0.25 * rng)


def _process_symbol(sym: str) -> Dict[str, Any]:
    try:
        tick = float(get_symbol_tick(sym))
    except KeyError:
        tick = 1.0
    min_atr = 1.0 * tick

    tf_cache: Dict[str, Dict[str, Any]] = {}
    max_ts_by_tf: Dict[str, int] = {}

    for tf in ALL_LOAD_TFS:
        loaded = _load_sliced_design(sym, tf)
        max_ts_by_tf[tf] = int(loaded.get("max_ts", 0))
        if not loaded["ok"]:
            continue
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
        if tf in (*TFS_8, "2d") and n > min_j + 20:
            elig_mask[min_j : n - 20] = (
                (t_sub[min_j : n - 20] >= DESIGN_START)
                & (t_sub[min_j : n - 20] <= DESIGN_END)
                & np.isfinite(atr[min_j : n - 20])
                & (atr[min_j : n - 20] >= min_atr)
            )
        elig_idx = np.where(elig_mask)[0]

        tb2_mask = {1: np.zeros(n, dtype=bool), -1: np.zeros(n, dtype=bool)}
        if tf in PARENT_TFS and n >= 20:
            hits_tb2 = scan_two_bar_k(
                sub_sc, sym, mode="TB2_SweepReclaim", require_ma_interact=True, apply_cooldown=False
            )
            for hv in hits_tb2:
                idx_h = int(hv["sig_idx"])
                if 0 <= idx_h < n:
                    tb2_mask[int(hv["side"])][idx_h] = True

        if tf in (*TFS_8, "2d"):
            o_fl = np.array([float(b["open"]) for b in sub_fl], dtype=np.float64)
            h_fl = np.array([float(b["high"]) for b in sub_fl], dtype=np.float64)
            l_fl = np.array([float(b["low"]) for b in sub_fl], dtype=np.float64)
            c_fl = np.array([float(b["close"]) for b in sub_fl], dtype=np.float64)
            stack_ctx = precompute_four_layer_stack_context(o_fl, h_fl, l_fl, c_fl)
            sc_res = scan_scurve_evolved_v2(o, h, l, c, times=t_sub, mode="full_ab_it")
            v5_ctx = precompute_multi_s_v5_context(o, h, l, c)
        else:
            stack_ctx = None
            sc_res = None
            v5_ctx = None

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
            "stack_ctx": stack_ctx,
            "sc_res": sc_res,
            "v5_ctx": v5_ctx,
        }

    sc_rows: List[Dict[str, Any]] = []
    it_non_evo_rows: Dict[str, List[Dict[str, Any]]] = {"5_10_20": [], "10_20_35": []}
    single_fast_rows: Dict[int, List[Dict[str, Any]]] = {5: [], 10: []}
    exit_warn_rows: List[Dict[str, Any]] = []
    rand_sums: Dict[str, np.ndarray] = {}
    rand_cnts: Dict[str, int] = {}

    for tf in (*TFS_8, "2d"):
        cd = tf_cache.get(tf)
        if cd is None or len(cd["elig_idx"]) == 0 or cd["sc_res"] is None:
            continue
        t_sub = cd["ts_sub"]
        t_close = cd["ts_close"]
        mid_j = cd["mid_local_j"]
        delta_fl = cd["delta_fl"]
        o, h, l, c = cd["o"], cd["h"], cd["l"], cd["c"]
        h0, l0, c0, atr = cd["h0"], cd["l0"], cd["c0"], cd["atr"]
        elig_mask, elig_idx = cd["elig_mask"], cd["elig_idx"]
        stack_ctx = cd["stack_ctx"]
        v5_ctx = cd["v5_ctx"]

        ret20_pool: Dict[int, np.ndarray] = {
            1: ((c0[elig_idx + 20] - c0[elig_idx]) - 2.0 * tick) / atr[elig_idx],
            -1: ((c0[elig_idx] - c0[elig_idx + 20]) - 2.0 * tick) / atr[elig_idx],
        }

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

        # Track Evo2 event bars per side to isolate missed mid-trend signals (non-Evo2 [j-3..j+3])
        evo2_near_mask = {1: np.zeros(cd["n"], dtype=bool), -1: np.zeros(cd["n"], dtype=bool)}
        cnt_sc_8tf = {1: 0, -1: 0}
        for ev in cd["sc_res"]["events"]:
            ji = int(ev["j"])
            sd = int(ev["side"])
            if 0 <= ji < cd["n"]:
                evo2_near_mask[sd][max(0, ji - 3) : min(cd["n"], ji + 4)] = True
            if not (0 <= ji < cd["n"] and elig_mask[ji]):
                continue
            scale = str(ev["scale"])
            tname = str(ev.get("evo_tier_name", ""))
            is_gold = tname in ("TIER_A_V2_ALIGNED", "TIER_C_IT_REFINED")
            grp = "Gold_Core" if is_gold else "Tier_B"
            v1_veto = _is_v1_htf_tb2_vetoed(ji, sd, t_sub, t_close, parent_tb2_list) if is_gold else False

            tags = _extract_stack_tags_at_j(stack_ctx, ji + delta_fl, sd)
            extra = {
                "scale": scale,
                "track": str(ev.get("track", "")),
                "evo_tier_name": tname,
                "grp": grp,
                "v2_kept": not v1_veto,
                **tags,
            }
            r_ev = _make_row(sym, tf, ji, sd, mid_j, t_sub, h0, l0, c0, atr, tick, extra)
            if r_ev is not None:
                sc_rows.append(r_ev)
                if tf in TFS_8:
                    cnt_sc_8tf[sd] += 1

        # 2) Non-Evo2 Mid-Trend `in_trend_s_fsm` (`5_10_20` & `10_20_35` T1+T2 missed because M1 expired!)
        cnt_it_stk: Dict[str, Dict[int, int]] = {"5_10_20": {1: 0, -1: 0}, "10_20_35": {1: 0, -1: 0}}
        for triad in ("5_10_20", "10_20_35"):
            for sd in (1, -1):
                rit = scan_in_trend_s_for_side(v5_ctx, sd, triad=triad)
                m_it = (
                    (rit["state"] == STATE_IT3_CONFIRM)
                    & ((rit["tier"] == TIER_T1_CORE) | (rit["tier"] == TIER_T2_GOOD))
                    & (~evo2_near_mask[sd])
                    & elig_mask
                )
                for ji in np.where(m_it)[0]:
                    ji_int = int(ji)
                    tags = _extract_stack_tags_at_j(stack_ctx, ji_int + delta_fl, sd)
                    tags["triad"] = triad
                    tags["good_k"] = _is_rainbow_good_k(o, h, l, c, atr, ji_int, sd)
                    r_it = _make_row(sym, tf, ji_int, sd, mid_j, t_sub, h0, l0, c0, atr, tick, tags)
                    if r_it is not None:
                        it_non_evo_rows[triad].append(r_it)
                        if tf in TFS_8 and tags["stk_F2"]:
                            cnt_it_stk[triad][sd] += 1

        # 3) Non-Evo2 Fast Single-MA `S_MA5` & `S_MA10` (`S4_TURN_CONFIRM`) + GoodK check
        cnt_sf_stk: Dict[int, Dict[int, int]] = {5: {1: 0, -1: 0}, 10: {1: 0, -1: 0}}
        sfsm_ctx = stack_ctx["sfsm_ctx"]
        for p_fast in (5, 10):
            s_scan = scan_single_ma_s_fsm(sfsm_ctx, p_fast)
            for sd in (1, -1):
                st_arr = s_scan[sd]["state"][delta_fl : delta_fl + cd["n"]]
                prev_st = np.r_[0, st_arr[:-1]]
                s4_edge = (st_arr == STATE_S4_TURN_CONFIRM) & (prev_st != STATE_S4_TURN_CONFIRM) & (~evo2_near_mask[sd]) & elig_mask
                for ji in np.where(s4_edge)[0]:
                    ji_int = int(ji)
                    tags = _extract_stack_tags_at_j(stack_ctx, ji_int + delta_fl, sd)
                    tags["p_fast"] = p_fast
                    tags["good_k"] = _is_rainbow_good_k(o, h, l, c, atr, ji_int, sd)
                    r_sf = _make_row(sym, tf, ji_int, sd, mid_j, t_sub, h0, l0, c0, atr, tick, tags)
                    if r_sf is not None:
                        single_fast_rows[p_fast].append(r_sf)
                        if tf in TFS_8 and tags["stk_F2"]:
                            cnt_sf_stk[p_fast][sd] += 1

        # 4) Mid-Trend `O4_DECAY_EXIT_WARN` Onset Pulses (evaluated in the PRIOR trend's direction `sd`)
        for short, full in FM_SHORT:
            for sd in (1, -1):
                d_stk = stack_ctx["stack_by_form"][full][sd]
                orb_d = stack_ctx["orb2035_ctx"]["formulations"][full][sd]
                ew_pulse = d_stk["exit_warn_pulse"][delta_fl : delta_fl + cd["n"]] & elig_mask
                for ji in np.where(ew_pulse)[0]:
                    ji_int = int(ji)
                    j_fl = ji_int + delta_fl
                    dk = int(orb_d["decay_kind"][j_fl])
                    had_dual = bool(d_stk["act_120168"][j_fl])
                    r_ew = _make_row(
                        sym,
                        tf,
                        ji_int,
                        sd,
                        mid_j,
                        t_sub,
                        h0,
                        l0,
                        c0,
                        atr,
                        tick,
                        {"fm": short, "decay_kind": dk, "had_dual_floor": had_dual},
                    )
                    if r_ew is not None:
                        exit_warn_rows.append(r_ew)

        # Matched 20-seed random baselines on Design_2025_2026
        if tf in TFS_8 and len(elig_idx) > 0:
            def _acc_rand(tag_key: str, dir_cnts: Dict[int, int]) -> None:
                tot = dir_cnts[1] + dir_cnts[-1]
                if tot <= 0:
                    return
                arr = rand_sums.setdefault(tag_key, np.zeros(N_RAND_SEEDS, dtype=np.float64))
                rand_cnts[tag_key] = rand_cnts.get(tag_key, 0) + tot
                for s_i in range(N_RAND_SEEDS):
                    rng = np.random.default_rng(_det_seed(f"{sym}|{tf}|{tag_key}", s_i))
                    for sd_r, k_cnt in dir_cnts.items():
                        if k_cnt > 0:
                            picks = rng.choice(len(elig_idx), size=k_cnt, replace=(len(elig_idx) < k_cnt))
                            arr[s_i] += float(np.sum(ret20_pool[sd_r][picks]))

            _acc_rand("AllSC_8TF", cnt_sc_8tf)
            _acc_rand("IT_5_10_20_StkF2", cnt_it_stk["5_10_20"])
            _acc_rand("IT_10_20_35_StkF2", cnt_it_stk["10_20_35"])
            _acc_rand("S_MA5_StkF2", cnt_sf_stk[5])
            _acc_rand("S_MA10_StkF2", cnt_sf_stk[10])

    return {
        "sym": sym,
        "max_ts_by_tf": max_ts_by_tf,
        "sc_rows": sc_rows,
        "it_non_evo_rows": it_non_evo_rows,
        "single_fast_rows": single_fast_rows,
        "exit_warn_rows": exit_warn_rows,
        "rand_sums": {k: v.tolist() for k, v in rand_sums.items()},
        "rand_cnts": rand_cnts,
    }


def _run_p0_checks() -> Dict[str, Any]:
    sha_map = {k: _sha12(p) for k, p in FROZEN_FILES.items()}
    frozen_ok = all(sha_map[k] == exp for k, exp in EXPECTED_SHA12.items())

    p_orb2035 = subprocess.run(
        [sys.executable, "-m", "unittest", "quant_lib/regimes/ma2035_orbit_fsm/test_ma2035_orbit_v1.py"],
        cwd=str(_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    m_o2035 = re.search(r"Ran (\d+) tests", p_orb2035.stderr)
    n_o2035 = int(m_o2035.group(1)) if m_o2035 and p_orb2035.returncode == 0 else 0

    p_twin = subprocess.run(
        [sys.executable, "-m", "unittest", "quant_lib/regimes/twin_ma_floor_fsm/test_v1.py"],
        cwd=str(_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    m_twin = re.search(r"Ran (\d+) tests", p_twin.stderr)
    n_twin = int(m_twin.group(1)) if m_twin and p_twin.returncode == 0 else 0

    p_core = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", "e08_backtest/core_v1/tests", "-p", "test*.py"],
        cwd=str(_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    m_core = re.search(r"Ran (\d+) tests", p_core.stderr)
    n_core = int(m_core.group(1)) if m_core and p_core.returncode == 0 else 0

    def _collect_imports(src_text: str) -> List[str]:
        mods: List[str] = []
        for nd in ast.walk(ast.parse(src_text)):
            if isinstance(nd, ast.Import):
                mods.extend(a.name for a in nd.names)
            elif isinstance(nd, ast.ImportFrom) and nd.module:
                mods.append(nd.module)
        return mods

    this_src = pathlib.Path(__file__).resolve().read_text(encoding="utf-8")
    m_src = (_ROOT / "quant_lib/regimes/ma2035_orbit_fsm/ma2035_orbit_v1.py").read_text(encoding="utf-8")
    all_imps = _collect_imports(this_src) + _collect_imports(m_src)
    zero_big_ma = not any("big_ma_background" in m for m in all_imps)
    zero_exit_sim = not any(("quant_lib.exits" in m) or ("scurve_tier_routed_exit" in m) for m in all_imps)

    return {
        "p0_all_pass": bool(
            frozen_ok and n_o2035 == 5 and n_twin == 5 and n_core == 17 and zero_big_ma and zero_exit_sim
        ),
        "frozen_sha12_ok": bool(frozen_ok),
        "frozen_sha12": sha_map,
        "ma2035_orbit_v1_sha12": _sha12(_ROOT / "quant_lib/regimes/ma2035_orbit_fsm/ma2035_orbit_v1.py"),
        "run245_script_sha12": _sha12(pathlib.Path(__file__).resolve()),
        "test_ma2035_orbit_v1_count": n_o2035,
        "test_twin_floor_v1_count": n_twin,
        "test_core_v1_count": n_core,
        "zero_big_ma_100_175_300": bool(zero_big_ma),
        "zero_exit_or_account_sim": bool(zero_exit_sim),
    }


def _load_sample_bars_with_fallback(sid: str) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    sdir = _ROOT / "strategy-research-v2/STR-V2-0015_行情演变研究_NiceTrend/系统记录/samples"
    meta = json.loads((sdir / f"{sid}.json").read_text(encoding="utf-8"))
    segs = meta.get("ma_segments") or []
    t_min = min((int(s["start_time"]) for s in segs), default=0)
    t_max = max((int(s["end_time"]) for s in segs), default=0)
    snap_rel = meta.get("snapshot_path", "")
    if snap_rel:
        snap_p = _ROOT / snap_rel
        if snap_p.exists():
            raw = json.loads(snap_p.read_text(encoding="utf-8"))
            if isinstance(raw, dict) and "sha256" in raw and "bars" not in raw:
                gz_p = _ROOT / f"strategy-research-v2/_objects/datasets/v1/sha256/{raw['sha256']}.json.gz"
                with gzip.open(gz_p, "rt", encoding="utf-8") as fh:
                    raw = json.loads(fh.read())
            bars = raw.get("bars") or []
            if bars and (t_max == 0 or (int(bars[0]["time"]) <= t_min and int(bars[-1]["time"]) >= t_max)):
                return meta, bars
    cid = meta["contract_id"]
    sym = cid.split(":", 1)[1] if ":" in cid else cid
    bars = data_adapter.bars(_ROOT, sym, meta["timeframe"], limit=12000, contract_id=cid)["bars"]
    return meta, bars


def _run_gate1_audit() -> Dict[str, Any]:
    sids_orbit = [
        "S-0001", "S-0002", "S-0003", "S-0004", "S-0010",
        "S-0405", "S-0506", "S-0694", "S-0698", "S-0709",
    ]
    sample_rows: List[Dict[str, Any]] = []
    hits_10 = {short: 0 for short, _ in FM_SHORT}
    opp_stk_tot = {short: 0 for short, _ in FM_SHORT}

    for sid in sids_orbit:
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
        nb = i1 - i0 + 1
        sl = slice(i0, i1 + 1)

        sctx = precompute_four_layer_stack_context(o, h, l, c)
        # Check fast S-turns inside [i0, i1]
        s5 = scan_single_ma_s_fsm(sctx["sfsm_ctx"], 5)[sd]["state"]
        s10 = scan_single_ma_s_fsm(sctx["sfsm_ctx"], 10)[sd]["state"]
        n_s5 = int(np.sum((s5[i0 : i1 + 1] == STATE_S4_TURN_CONFIRM) & (s5[i0 - 1 : i1] != STATE_S4_TURN_CONFIRM)))
        n_s10 = int(np.sum((s10[i0 : i1 + 1] == STATE_S4_TURN_CONFIRM) & (s10[i0 - 1 : i1] != STATE_S4_TURN_CONFIRM)))

        # Check O4 decay exit lead vs 20x35 death cross after i1
        g_pos = float(sd) * sctx["orb2035_ctx"]["g_raw_pos"]
        dead_after = [k for k in range(i1, len(c)) if np.isfinite(g_pos[k]) and g_pos[k] <= 0.0]
        dead_dt = (dead_after[0] - i1) if dead_after else None

        f1_orb = sctx["orb2035_ctx"]["formulations"]["F1_IsoRibbon_EchoFreeOrbit"][sd]
        dec_bars = [k for k in range(max(i0 + 5, i1 - 5), min(len(c), i1 + 25)) if f1_orb["is_decay_warn"][k]]
        dec_dt = (dec_bars[0] - i1) if dec_bars else None

        by_fm: Dict[str, Any] = {}
        for short, full in FM_SHORT:
            d = sctx["stack_by_form"][full][sd]
            do = sctx["stack_by_form"][full][-sd]
            n_2035 = int(np.sum(d["act_2035"][sl]))
            n_t2 = int(np.sum(d["stack_tier"][sl] == STK_T2_SINGLE_FLOOR_ORBIT))
            n_t3 = int(np.sum(d["stack_tier"][sl] == STK_T3_DUAL_FLOOR_ORBIT))
            n_stk = n_t2 + n_t3
            n_opp_stk = int(np.sum(do["is_stacked_trend"][sl]))
            if n_stk >= 10:
                hits_10[short] += 1
            opp_stk_tot[short] += n_opp_stk
            by_fm[short] = {
                "act_2035": n_2035,
                "t2_single_floor": n_t2,
                "t3_dual_floor": n_t3,
                "stacked_t2_t3": n_stk,
                "rel35_orbit": int(np.sum(d["rel35_mode"][sl] == REL35_ORBIT_WITH_5060)),
                "rel35_scurve": int(np.sum(d["rel35_mode"][sl] == REL35_SCURVE_ON_5060)),
                "opp_stacked": n_opp_stk,
            }

        sample_rows.append({
            "sid": sid,
            "sym": meta["contract_id"].split(":")[-1],
            "tf": meta["timeframe"],
            "dir": meta["evolution_direction"],
            "window": f"{_fmt_chart_t(int(ts[i0]))} ~ {_fmt_chart_t(int(ts[i1]))}",
            "n_bars": nb,
            "s_ma5_turns": n_s5,
            "s_ma10_turns": n_s10,
            "o4_decay_dt_vs_end": dec_dt,
            "dead20x35_dt_vs_end": dead_dt,
            "by_fm": by_fm,
        })

    # Exact 9 pre-trend sideways chop boxes (645 bars, identical to Run 244)
    sids_chop_10 = ["S-0436", "S-0688", "S-0694", "S-0696", "S-0698", "S-0700", "S-0702", "S-0705", "S-0707", "S-0709"]
    chop_summary: Dict[str, Any] = {}
    for short, full in FM_SHORT:
        tot_chop = 0
        fp_5060 = 0
        fp_2035 = 0
        fp_stk = 0
        fp_t3 = 0
        for sid in sids_chop_10:
            meta, bars = _load_sample_bars_with_fallback(sid)
            o = np.array([float(b["open"]) for b in bars], dtype=np.float64)
            h = np.array([float(b["high"]) for b in bars], dtype=np.float64)
            l = np.array([float(b["low"]) for b in bars], dtype=np.float64)
            c = np.array([float(b["close"]) for b in bars], dtype=np.float64)
            sctx = precompute_four_layer_stack_context(o, h, l, c)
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
                        d = sctx["stack_by_form"][full][sd]
                        fp_5060 += int(np.sum(d["act_5060"][sl_c]))
                        fp_2035 += int(np.sum(d["act_2035"][sl_c]))
                        fp_stk += int(np.sum(d["is_stacked_trend"][sl_c]))
                        fp_t3 += int(np.sum(d["stack_tier"][sl_c] == STK_T3_DUAL_FLOOR_ORBIT))
        chop_summary[short] = {
            "total_chop_bars": tot_chop,
            "fp_5060_only_bars": fp_5060,
            "fp_5060_only_pct": round(fp_5060 / max(tot_chop, 1) * 100.0, 2),
            "fp_2035_only_bars": fp_2035,
            "fp_2035_only_pct": round(fp_2035 / max(tot_chop, 1) * 100.0, 2),
            "fp_stacked_t2_t3_bars": fp_stk,
            "fp_stacked_t2_t3_pct": round(fp_stk / max(tot_chop, 1) * 100.0, 2),
            "fp_dual_floor_t3_bars": fp_t3,
            "fp_dual_floor_t3_pct": round(fp_t3 / max(tot_chop, 1) * 100.0, 2),
        }

    gate1_pass = bool(
        hits_10["F2"] == 10
        and opp_stk_tot["F2"] == 0
        and chop_summary["F2"]["fp_stacked_t2_t3_pct"] <= 5.0
    )
    return {
        "gate1_pass": gate1_pass,
        "hits_out_of_10": hits_10,
        "opp_stacked_fp_total": opp_stk_tot,
        "orbit_samples_10": sample_rows,
        "chop_9boxes_suppression": chop_summary,
    }


def _fmt_row_md(label: str, st: Dict[str, Any], show_rand: bool = False) -> str:
    base = (
        f"| `{label}` | {st['n']} | {st['ret3_2t']:+.4f} | {st['ret5_2t']:+.4f} | {st['ret10_2t']:+.4f} | "
        f"**{st['ret20_2t']:+.4f}** ({st['ret20_1t']:+.4f} / {st['ret20_gross']:+.4f}) | "
        f"{st['mfe20']:+.4f} / {st['mae20']:+.4f} | {st['wr20_2t']:.2f}% | "
        f"{st['half1_ret20_2t']:+.4f} / {st['half2_ret20_2t']:+.4f} | "
        f"{st['dedup20_ret20_2t']:+.4f} ({st['dedup20_n']}) |"
    )
    if show_rand:
        return base[:-1] + f" {st['delta_rand_2t']:+.4f} ({st['beat_seeds']}/20) |"
    return base


def main() -> None:
    t0_wall = time.time()
    p0 = _run_p0_checks()
    gate1 = _run_gate1_audit()

    all_syms = list(CONTRACTS_15) + list(EXTRA_PRECIOUS_2)
    n_workers = min(8, os.cpu_count() or 4)
    with mp.Pool(processes=n_workers) as pool:
        sym_results = pool.map(_process_symbol, all_syms)

    by_sym = {r["sym"]: r for r in sym_results}
    max_db_ts = max(max(r["max_ts_by_tf"].values() or [0]) for r in sym_results)

    # Aggregate 15 standard contracts vs precious au/ag
    sc_15 = [r for sym in CONTRACTS_15 for r in by_sym[sym]["sc_rows"]]
    sc_auag = [r for sym in EXTRA_PRECIOUS_2 for r in by_sym[sym]["sc_rows"] if r["tf"] in TFS_8]
    sc_8tf = [r for r in sc_15 if r["tf"] in TFS_8]
    sc_2d = [r for r in sc_15 if r["tf"] == "2d"]
    gold_8tf = [r for r in sc_8tf if r["grp"] == "Gold_Core"]
    tierb_8tf = [r for r in sc_8tf if r["grp"] == "Tier_B"]
    sc5_gold = [r for r in gold_8tf if r["scale"] == "5_10_20"]
    sc10_gold = [r for r in gold_8tf if r["scale"] == "10_20_35"]

    it5_8tf = [r for sym in CONTRACTS_15 for r in by_sym[sym]["it_non_evo_rows"]["5_10_20"] if r["tf"] in TFS_8]
    it10_8tf = [r for sym in CONTRACTS_15 for r in by_sym[sym]["it_non_evo_rows"]["10_20_35"] if r["tf"] in TFS_8]
    sf5_8tf = [r for sym in CONTRACTS_15 for r in by_sym[sym]["single_fast_rows"][5] if r["tf"] in TFS_8]
    sf10_8tf = [r for sym in CONTRACTS_15 for r in by_sym[sym]["single_fast_rows"][10] if r["tf"] in TFS_8]
    ew_8tf = [r for sym in CONTRACTS_15 for r in by_sym[sym]["exit_warn_rows"] if r["tf"] in TFS_8]

    # Combine 15-contract random baselines
    rand_sums_15: Dict[str, np.ndarray] = {}
    rand_cnts_15: Dict[str, int] = {}
    for sym in CONTRACTS_15:
        for k, v_list in by_sym[sym]["rand_sums"].items():
            arr = rand_sums_15.setdefault(k, np.zeros(N_RAND_SEEDS, dtype=np.float64))
            arr += np.array(v_list, dtype=np.float64)
            rand_cnts_15[k] = rand_cnts_15.get(k, 0) + int(by_sym[sym]["rand_cnts"][k])

    reconcile_ok = (len(sc_8tf) == 2913) and (len(gold_8tf) == 1515) and (len(tierb_8tf) == 1398)

    # Track I: Progressive 4-Layer Stack on SC_evo2 (`AllSC_8TF`, `Gold_Core_8TF`, `Tier_B_8TF`, `SC5_Gold`, `SC10_Gold`)
    track1: Dict[str, Dict[str, Any]] = {}
    for g_lbl, rows_g in (
        ("AllSC_8TF", sc_8tf),
        ("Gold_Core_8TF", gold_8tf),
        ("Tier_B_8TF", tierb_8tf),
        ("SC5_Gold_8TF", sc5_gold),
        ("SC10_Gold_8TF", sc10_gold),
    ):
        r_sum = rand_sums_15.get("AllSC_8TF") if g_lbl == "AllSC_8TF" else None
        r_cnt = rand_cnts_15.get("AllSC_8TF", 0) if g_lbl == "AllSC_8TF" else 0
        track1[f"{g_lbl}__Base_All"] = _subset_stats(rows_g, r_sum, r_cnt)
        for short in ("F1", "F2", "F3"):
            track1[f"{g_lbl}__{short}__Stacked_T2_T3"] = _subset_stats([r for r in rows_g if r[f"stk_{short}"]])
            track1[f"{g_lbl}__{short}__T3_DualFloor_Orbit"] = _subset_stats(
                [r for r in rows_g if r[f"tier_{short}"] == STK_T3_DUAL_FLOOR_ORBIT]
            )
            track1[f"{g_lbl}__{short}__T2_SingleFloor_Orbit"] = _subset_stats(
                [r for r in rows_g if r[f"tier_{short}"] == STK_T2_SINGLE_FLOOR_ORBIT]
            )
            if short in ("F1", "F2"):
                track1[f"{g_lbl}__{short}__T1_Early2035_Only"] = _subset_stats(
                    [r for r in rows_g if r[f"tier_{short}"] == STK_T1_EARLY_2035_ONLY]
                )
                track1[f"{g_lbl}__{short}__T4_Floor_No2035"] = _subset_stats(
                    [r for r in rows_g if r[f"tier_{short}"] == STK_T4_FLOOR_WITHOUT_2035]
                )
                track1[f"{g_lbl}__{short}__T5_Decay_Warn"] = _subset_stats(
                    [r for r in rows_g if r[f"tier_{short}"] == STK_T5_DECAY_EXIT_WARN]
                )
                track1[f"{g_lbl}__{short}__T6_Conflict_CounterFloor"] = _subset_stats(
                    [r for r in rows_g if r[f"tier_{short}"] == STK_T6_CONFLICT_COUNTER_FLOOR]
                )
                track1[f"{g_lbl}__{short}__T0_Neutral_Chop"] = _subset_stats(
                    [r for r in rows_g if r[f"tier_{short}"] == STK_T0_NEUTRAL_CHOP]
                )
                track1[f"{g_lbl}__{short}__Stk_Rel35_Orbit"] = _subset_stats(
                    [r for r in rows_g if r[f"stk_{short}"] and r[f"rel35_{short}"] == REL35_ORBIT_WITH_5060]
                )
                track1[f"{g_lbl}__{short}__Stk_Rel35_SCurve"] = _subset_stats(
                    [r for r in rows_g if r[f"stk_{short}"] and r[f"rel35_{short}"] == REL35_SCURVE_ON_5060]
                )

    # Track II: Missed-Ignition Mid-Trend Fast S-Curve Mounts (STRICTLY NON-EVO2!)
    track2: Dict[str, Dict[str, Any]] = {}
    mount_sources = [
        ("IT_5_10_20_NonEvo2", it5_8tf, "IT_5_10_20_StkF2"),
        ("IT_10_20_35_NonEvo2", it10_8tf, "IT_10_20_35_StkF2"),
        ("S_MA5_NonEvo2", sf5_8tf, "S_MA5_StkF2"),
        ("S_MA10_NonEvo2", sf10_8tf, "S_MA10_StkF2"),
    ]
    for src_lbl, rows_m, r_key in mount_sources:
        rs = rand_sums_15.get(r_key)
        rc = rand_cnts_15.get(r_key, 0)
        track2[f"{src_lbl}__Base_All"] = _subset_stats(rows_m)
        for short in ("F1", "F2"):
            use_r = rs if short == "F2" else None
            use_c = rc if short == "F2" else 0
            track2[f"{src_lbl}__{short}__T0_Neutral_Chop"] = _subset_stats(
                [r for r in rows_m if r[f"tier_{short}"] == STK_T0_NEUTRAL_CHOP]
            )
            track2[f"{src_lbl}__{short}__2035_Only_T1"] = _subset_stats(
                [r for r in rows_m if r[f"tier_{short}"] == STK_T1_EARLY_2035_ONLY]
            )
            track2[f"{src_lbl}__{short}__Floor_No2035_T4"] = _subset_stats(
                [r for r in rows_m if r[f"tier_{short}"] == STK_T4_FLOOR_WITHOUT_2035]
            )
            track2[f"{src_lbl}__{short}__Stacked_T2_T3"] = _subset_stats(
                [r for r in rows_m if r[f"stk_{short}"]], use_r, use_c
            )
            track2[f"{src_lbl}__{short}__Stacked_T2_T3_GoodK"] = _subset_stats(
                [r for r in rows_m if r[f"stk_{short}"] and r["good_k"]], use_r, use_c
            )
            track2[f"{src_lbl}__{short}__T2_SingleFloor"] = _subset_stats(
                [r for r in rows_m if r[f"tier_{short}"] == STK_T2_SINGLE_FLOOR_ORBIT]
            )
            track2[f"{src_lbl}__{short}__T3_DualFloor"] = _subset_stats(
                [r for r in rows_m if r[f"tier_{short}"] == STK_T3_DUAL_FLOOR_ORBIT], use_r, use_c
            )
            track2[f"{src_lbl}__{short}__T3_DualFloor_GoodK"] = _subset_stats(
                [r for r in rows_m if r[f"tier_{short}"] == STK_T3_DUAL_FLOOR_ORBIT and r["good_k"]], use_r, use_c
            )
            track2[f"{src_lbl}__{short}__Stk_Rel35_Orbit"] = _subset_stats(
                [r for r in rows_m if r[f"stk_{short}"] and r[f"rel35_{short}"] == REL35_ORBIT_WITH_5060]
            )
            track2[f"{src_lbl}__{short}__Stk_Rel35_SCurve"] = _subset_stats(
                [r for r in rows_m if r[f"stk_{short}"] and r[f"rel35_{short}"] == REL35_SCURVE_ON_5060]
            )
            track2[f"{src_lbl}__{short}__T6_Conflict_CounterFloor"] = _subset_stats(
                [r for r in rows_m if r[f"tier_{short}"] == STK_T6_CONFLICT_COUNTER_FLOOR]
            )

    # Track III: Mid-Trend `O4_DECAY_EXIT_WARN` Bare-Price Stall/Reversal Study
    track3: Dict[str, Dict[str, Any]] = {}
    for short in ("F1", "F2", "F3"):
        ew_s = [r for r in ew_8tf if r["fm"] == short]
        track3[f"ExitWarn_{short}__All_Onset"] = _subset_stats(ew_s)
        track3[f"ExitWarn_{short}__RailBreak_O4"] = _subset_stats([r for r in ew_s if r["decay_kind"] == DECAY_RAIL_BREAK])
        track3[f"ExitWarn_{short}__ClimaxStall_O4"] = _subset_stats(
            [r for r in ew_s if r["decay_kind"] == DECAY_CLIMAX_STALL]
        )
        track3[f"ExitWarn_{short}__From_DualFloor"] = _subset_stats([r for r in ew_s if r["had_dual_floor"]])

    # Per-TF breakdown (5m..1d + 2d + au/ag)
    by_tf_table: Dict[str, Dict[str, Any]] = {}
    for tf in (*TFS_8, "2d"):
        sc_t = [r for r in sc_15 if r["tf"] == tf]
        it_t = [
            r
            for sym in CONTRACTS_15
            for tr in ("5_10_20", "10_20_35")
            for r in by_sym[sym]["it_non_evo_rows"][tr]
            if r["tf"] == tf
        ]
        sf_t = [
            r
            for sym in CONTRACTS_15
            for p_f in (5, 10)
            for r in by_sym[sym]["single_fast_rows"][p_f]
            if r["tf"] == tf
        ]
        by_tf_table[tf] = {
            "sc_base": _agg(sc_t),
            "sc_stk_f2": _agg([r for r in sc_t if r["stk_F2"]]),
            "sc_conflict_f2": _agg([r for r in sc_t if r["tier_F2"] == STK_T6_CONFLICT_COUNTER_FLOOR]),
            "it_nonevo_base": _agg(it_t),
            "it_nonevo_stk_f2": _agg([r for r in it_t if r["stk_F2"]]),
            "sf_nonevo_stk_goodk_f2": _agg([r for r in sf_t if r["stk_F2"] and r["good_k"]]),
        }

    auag_diag = {
        "sc_base": _subset_stats(sc_auag),
        "sc_stk_f2": _subset_stats([r for r in sc_auag if r["stk_F2"]]),
        "sc_t3_f2": _subset_stats([r for r in sc_auag if r["tier_F2"] == STK_T3_DUAL_FLOOR_ORBIT]),
        "sc_conflict_f2": _subset_stats([r for r in sc_auag if r["tier_F2"] == STK_T6_CONFLICT_COUNTER_FLOOR]),
    }

    # Evaluate pre-registered verdicts
    base_all_r = track1["AllSC_8TF__Base_All"]["ret20_2t"]
    hst1_pass_fms: List[str] = []
    for short in ("F1", "F2", "F3"):
        st_s = track1[f"AllSC_8TF__{short}__Stacked_T2_T3"]
        st_c = track1.get(f"AllSC_8TF__{short}__T6_Conflict_CounterFloor") or _subset_stats(
            [r for r in sc_8tf if r[f"tier_{short}"] == STK_T6_CONFLICT_COUNTER_FLOOR]
        )
        st_0 = track1.get(f"AllSC_8TF__{short}__T0_Neutral_Chop") or _subset_stats(
            [r for r in sc_8tf if r[f"tier_{short}"] == STK_T0_NEUTRAL_CHOP]
        )
        if (
            st_s["n"] >= 400
            and st_s["ret20_2t"] >= base_all_r + 0.10
            and st_s["half1_ret20_2t"] > 0.0
            and st_s["half2_ret20_2t"] > 0.0
            and (st_s["ret20_2t"] - st_c["ret20_2t"]) >= 0.25
            and (st_s["ret20_2t"] - st_0["ret20_2t"]) >= 0.25
        ):
            hst1_pass_fms.append(short)

    hst2_winners: List[str] = []
    for k_name, st_v in track2.items():
        if ("Stacked_T2_T3" in k_name or "T3_DualFloor" in k_name) and st_v["n"] >= 80:
            if (
                st_v["ret20_2t"] >= 0.10
                and st_v["half1_ret20_2t"] > 0.0
                and st_v["half2_ret20_2t"] > 0.0
                and st_v["dedup20_ret20_2t"] >= 0.10
            ):
                hst2_winners.append(k_name)

    r35_orb = track1["AllSC_8TF__F2__Stk_Rel35_Orbit"]
    r35_sc = track1["AllSC_8TF__F2__Stk_Rel35_SCurve"]
    hst3_pass = bool(
        r35_orb["n"] >= 30
        and r35_sc["n"] >= 20
        and r35_orb["ret20_2t"] > 0.15
        and r35_sc["ret20_2t"] > 0.15
    )

    ew_f2 = track3["ExitWarn_F2__All_Onset"]
    stk_f2_r = track1["AllSC_8TF__F2__Stacked_T2_T3"]["ret20_2t"]
    hst4_pass = bool(ew_f2["n"] >= 200 and ew_f2["ret20_2t"] <= 0.02 and (stk_f2_r - ew_f2["ret20_2t"]) >= 0.25)

    verdicts = {
        "Gate_1_Shape_And_Chop_Suppression": "PASS" if gate1["gate1_pass"] else "FAIL",
        "H_ST1_FourLayer_Stack_On_SC_Evo2": f"PASS ({','.join(hst1_pass_fms)})" if hst1_pass_fms else "FAIL",
        "H_ST2_NonEvo2_MidTrend_FastSCurve_Mount": (
            f"PASS ({len(hst2_winners)} configs: {', '.join(hst2_winners[:4])})" if hst2_winners else "FAIL"
        ),
        "H_ST3_MA35_Orbit_vs_SCurve_DualMode": "PASS" if hst3_pass else "FAIL",
        "H_ST4_MidTrend_O4_Decay_ExitWarn_Stall": "PASS" if hst4_pass else "FAIL",
    }

    elapsed_s = round(time.time() - t0_wall, 2)

    # Build Markdown report solely from result dict numbers
    md_lines: List[str] = [
        "# Run 245 Report: `ma2035_orbit_v1` (`MA20-MA35` 轨道) + 四层趋势叠加状态机与中途快 S 弯出入场 `D-78` Gate 1+2 体检",
        "",
        f"- **数据分段与防泄漏硬锁**：`Design_2025_2026 ONLY` (`{DESIGN_START}..{DESIGN_END}`, 15 标准天勤指数 × `5m..1d` + `2d` 独立检视 + 沪金沪银 `au/ag` 附加诊断，数据库最新时间戳 `{max_db_ts}`) · **`Val_Pre2025_Look_Count = 0`** · **`MT4_Look_Count = 0`**（严格执行 `D-78` 硬刹车：**零止损仿真、零离场改动、零账户回测、零改现有冻结模块与 `live_monitor/`**）。",
        f"- **P0 校验与冻结哈希**：`p0_all_pass = {p0['p0_all_pass']}` · [`ma2035_orbit_v1.py`](../../regimes/ma2035_orbit_fsm/ma2035_orbit_v1.py) SHA12=`{p0['ma2035_orbit_v1_sha12']}` (`test_ma2035_orbit_v1 {p0['test_ma2035_orbit_v1_count']}/5 OK`) · [`twin_ma_floor_fsm/v1.py`](../../regimes/twin_ma_floor_fsm/v1.py) SHA12=`{p0['frozen_sha12']['twin_ma_floor_fsm_v1']}` (`test_v1 {p0['test_twin_floor_v1_count']}/5 OK`) · `core_v1 ({p0['test_core_v1_count']}/17 OK)` · 现役冻结模块 SHA12 全零变 (`{p0['frozen_sha12_ok']}`) · 零 `MA100/175/300` (`{p0['zero_big_ma_100_175_300']}`) · 耗时 `{elapsed_s}s`。",
        f"- **基准事件精确对账**：`All_SC_8TF = {len(sc_8tf)}` (`Gold_Core = {len(gold_8tf)} + Tier_B = {len(tierb_8tf)}`, 与 `Run 241/243/244` 完全一致 = `{reconcile_ok}`)；另 `2d` = `{len(sc_2d)}` 笔，`au+ag` = `{len(sc_auag)}` 笔。",
        "- **预登记假设裁决汇总**：",
        f"  - `Gate 1 (ZPJ 10段 20-35 轨道标杆 + 零反向叠加误报 + 9箱体横盘假阳性 <=5%)`：**`{verdicts['Gate_1_Shape_And_Chop_Suppression']}`**",
        f"  - `H_ST1 (四层叠加 50/60 + 120/168 + 35[成轨/成S] + 20-35 对 SC_evo2 的分化与逆底屏蔽)`：**`{verdicts['H_ST1_FourLayer_Stack_On_SC_Evo2']}`**",
        f"  - `H_ST2 (错过启动段后：在四层叠加趋势中途挂载非 Evo2 的 5-10-20 / 10-20-35 / S_MA5 / S_MA10)`：**`{verdicts['H_ST2_NonEvo2_MidTrend_FastSCurve_Mount']}`**",
        f"  - `H_ST3 (中层 MA35 双模态拆解：35与50/60成轨道 vs 35自身成S)`：**`{verdicts['H_ST3_MA35_Orbit_vs_SCurve_DualMode']}`**",
        f"  - `H_ST4 (趋势中途离场候选：O4_DECAY_EXIT_WARN 破 MA20 拐头 / 极端超伸急刹后的前向失速)`：**`{verdicts['H_ST4_MidTrend_O4_Decay_ExitWarn_Stall']}`**",
        "",
        "## 1. Gate 1 认形与横盘压缩核验（ZPJ 10 段 `MA20-MA35` 轨道标杆 + 9 段客观横盘箱体）",
        "",
        "| 样本号 | 品种与周期 (`方向`) | `20∩35` 窗口 (`N` 根) | `F2 20-35` 成轨 | `F2 T2` (`50/60`单垫底) | `F2 T3` (`+120/168`双垫底) | `F1` (`35成轨 / 35成S`) | 反向叠加误报 | 内层 `S_MA5 / S_MA10` 拐点 | `O4` 预警 vs `20×35` 死叉 (`dt` 根) |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for sr in gate1["orbit_samples_10"]:
        f2d = sr["by_fm"]["F2"]
        f1d = sr["by_fm"]["F1"]
        md_lines.append(
            f"| `{sr['sid']}` | `{sr['sym']} {sr['tf']}` ({sr['dir']}) | `{sr['window']}` ({sr['n_bars']}) | "
            f"**{f2d['act_2035']}** | **{f2d['t2_single_floor']}** | **{f2d['t3_dual_floor']}** | "
            f"{f1d['rel35_orbit']} / {f1d['rel35_scurve']} | {f2d['opp_stacked']} | "
            f"{sr['s_ma5_turns']} / {sr['s_ma10_turns']} | {sr['o4_decay_dt_vs_end']} vs {sr['dead20x35_dt_vs_end']} |"
        )

    md_lines.extend([
        "",
        "### 9 段启动前客观横盘箱体（`645` 根，与 `Run 244` 完全同源）多层叠加降噪对比",
        "",
        "| 刻画版本 | 总箱体 K 线 | 单看 `50/60` 假阳性 | 单看 `20-35` 假阳性 | **四层叠加 `T2+T3` 假阳性** | **双窄带共振 `T3` 假阳性** |",
        "|---|---:|---:|---:|---:|---:|",
    ])
    for short in ("F1", "F2", "F3"):
        cs = gate1["chop_9boxes_suppression"][short]
        md_lines.append(
            f"| `{short}` | {cs['total_chop_bars']} | {cs['fp_5060_only_bars']} ({cs['fp_5060_only_pct']:.2f}%) | "
            f"{cs['fp_2035_only_bars']} ({cs['fp_2035_only_pct']:.2f}%) | "
            f"**{cs['fp_stacked_t2_t3_bars']} ({cs['fp_stacked_t2_t3_pct']:.2f}%)** | "
            f"**{cs['fp_dual_floor_t3_bars']} ({cs['fp_dual_floor_t3_pct']:.2f}%)** |"
        )

    md_lines.extend([
        "",
        "## 2. Track I（`H_ST1 & H_ST3`）：四层状态机叠加对冻结 `SC_evo2` 的分化与 `MA35` 双模态归因",
        "",
        "| 子集 × 四层叠加档位 | N | ret3 (2t) | ret5 (2t) | ret10 (2t) | ret20 (2t / 1t / gross) | MFE20 / MAE20 | WR20% | half1 / half2 (2t) | dedup20 (N) |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ])
    for k, st in track1.items():
        md_lines.append(_fmt_row_md(k, st, show_rand=False))

    md_lines.extend([
        "",
        "## 3. Track II（`H_ST2`）：错过启动段后的趋势中途再入场——挂载**非 `Evo2`** 快 S 弯（`IT_5_10_20` · `IT_10_20_35` · `S_MA5` · `S_MA10` × 好 K）",
        "",
        "> 注：本表全部剔除已被现役 `SC_evo2` 覆盖的 `[j-3..j+3]` 事件，纯粹检验**原本因错过 `M1` 启动箱体或 `ARC_TO_LINE` 初弧而被漏掉的趋势中途顺势机会**。",
        "",
        "| 中途快 S 弯触发器 × 背景叠加层 | N | ret3 (2t) | ret5 (2t) | ret10 (2t) | ret20 (2t / 1t / gross) | MFE20 / MAE20 | WR20% | half1 / half2 (2t) | dedup20 (N) | ΔRand (Seeds) |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ])
    for k, st in track2.items():
        md_lines.append(_fmt_row_md(k, st, show_rand=True))

    md_lines.extend([
        "",
        "## 4. Track III（`H_ST4`）：趋势中途 `O4_DECAY_EXIT_WARN` 离场预警点裸价前向失速检验（沿原趋势方向度量）",
        "",
        "| 离场预警类型 | N | ret3 (2t) | ret5 (2t) | ret10 (2t) | ret20 (2t / 1t / gross) | MFE20 / MAE20 | WR20% | half1 / half2 (2t) | dedup20 (N) |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ])
    for k, st in track3.items():
        md_lines.append(_fmt_row_md(k, st, show_rand=False))

    md_lines.extend([
        "",
        "## 5. 逐周期拆表（`5m..1d` + `2d` 独立检视 + 沪金沪银附加诊断）",
        "",
        "| 周期 | `SC_evo2` Base | `SC` × `F2 Stacked(T2+T3)` | `SC` × `F2 T6_Conflict` | 非`Evo2` `IT(5/10)` Base | 非`Evo2` `IT` × `F2 Stacked` | 非`Evo2` `S_MA5/10+好K` × `F2 Stacked` |",
        "|---|---|---|---|---|---|---|",
    ])
    for tf in (*TFS_8, "2d"):
        row_tf = by_tf_table[tf]
        md_lines.append(
            f"| `{tf}` | {row_tf['sc_base']['n']} / {row_tf['sc_base']['ret20_2t']:+.4f} | "
            f"{row_tf['sc_stk_f2']['n']} / **{row_tf['sc_stk_f2']['ret20_2t']:+.4f}** | "
            f"{row_tf['sc_conflict_f2']['n']} / {row_tf['sc_conflict_f2']['ret20_2t']:+.4f} | "
            f"{row_tf['it_nonevo_base']['n']} / {row_tf['it_nonevo_base']['ret20_2t']:+.4f} | "
            f"{row_tf['it_nonevo_stk_f2']['n']} / **{row_tf['it_nonevo_stk_f2']['ret20_2t']:+.4f}** | "
            f"{row_tf['sf_nonevo_stk_goodk_f2']['n']} / **{row_tf['sf_nonevo_stk_goodk_f2']['ret20_2t']:+.4f}** |"
        )

    md_lines.extend([
        "",
        f"- **沪金+沪银 (`KQ.i@SHFE.au`, `KQ.i@SHFE.ag`) 附加诊断**：`SC_evo2` Base `{auag_diag['sc_base']['n']}` 笔 (`{auag_diag['sc_base']['ret20_2t']:+.4f}`) -> `F2 Stacked(T2+T3)` `{auag_diag['sc_stk_f2']['n']}` 笔 (`{auag_diag['sc_stk_f2']['ret20_2t']:+.4f}`) · `F2 T3_DualFloor` `{auag_diag['sc_t3_f2']['n']}` 笔 (`{auag_diag['sc_t3_f2']['ret20_2t']:+.4f}`) vs `T6_Conflict` `{auag_diag['sc_conflict_f2']['n']}` 笔 (`{auag_diag['sc_conflict_f2']['ret20_2t']:+.4f}`)。",
    ])

    md_text_body = "\n".join(md_lines)

    # Automatic report number consistency check
    report_num_verify = bool(
        f"{track1['AllSC_8TF__Base_All']['ret20_2t']:+.4f}" in md_text_body
        and f"{track1['AllSC_8TF__F2__Stacked_T2_T3']['ret20_2t']:+.4f}" in md_text_body
        and f"{gate1['chop_9boxes_suppression']['F2']['fp_stacked_t2_t3_pct']:.2f}%" in md_text_body
    )
    md_text = md_text_body + f"\n- **自动数字一致性核验**：`report_num_verify = {report_num_verify}`。\n"
    MD_OUT.write_text(md_text, encoding="utf-8")

    result_payload = {
        "run_id": 245,
        "slug": "2026-11-27_245_ma2035_orbit_and_4layer_stack_gate12_ag_explore",
        "design_window": [DESIGN_START, DESIGN_END],
        "max_db_ts": int(max_db_ts),
        "val_pre2025_look_count": 0,
        "mt4_look_count": 0,
        "elapsed_s": elapsed_s,
        "p0": p0,
        "reconcile_sc_evo2_2913": reconcile_ok,
        "verdicts": verdicts,
        "gate1": gate1,
        "track1_sc_evo2_stack": track1,
        "track2_midtrend_nonevo2_mounts": track2,
        "track3_exit_warn_stall": track3,
        "by_tf": by_tf_table,
        "au_ag_diagnostic": auag_diag,
        "report_num_verify": report_num_verify,
    }
    JSON_OUT.write_text(json.dumps(result_payload, ensure_ascii=False, indent=2), encoding="utf-8")

    manifest_payload = {
        "run_id": 245,
        "strategy_family": "regimes/ma2035_orbit_fsm",
        "formula_entry": "quant_lib/regimes/ma2035_orbit_fsm/ma2035_orbit_v1.py",
        "samples_pool": "quant_lib/regimes/ma2035_orbit_fsm/samples_pool.json",
        "positive_samples": [f"STR-V2-0015/{s}" for s in [
            "S-0001", "S-0002", "S-0003", "S-0004", "S-0010",
            "S-0405", "S-0506", "S-0694", "S-0698", "S-0709",
        ]],
        "negative_samples": ["STR-V2-0015/pre_trend_chop_9boxes"],
        "judgments_summary": gate1["hits_out_of_10"],
        "review_queues": [],
    }
    MANIFEST_OUT.write_text(json.dumps(manifest_payload, ensure_ascii=False, indent=2), encoding="utf-8")

    print(json.dumps({
        "p0_all_pass": p0["p0_all_pass"],
        "reconcile_2913": reconcile_ok,
        "report_num_verify": report_num_verify,
        "elapsed_s": elapsed_s,
        "verdicts": verdicts,
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
