"""Run 244: D-78 Gate 1 + Gate 2 Explore — `twin_ma_floor_fsm/v1` Scale-Isomorphic Twin-MA Slender
Trend Floor (`50/60`, `60/120`, `120/168`), Pluggable Single-MA Carrier Mount (`MA35`/`MA60`),
Head-to-Head vs `ma355060_orbit_fsm/v1`, & 3-Scale Cascade Conditioning on `single_ma_s_fsm` and `SC_evo2`.

Strictly `Design_2025_2026 ONLY` (`15` standard Tianqin index contracts x `8` TFs `5m..1d` + `2d` +
`au/ag` diagnostic, `Val_Look=0`, `MT4_Look=0`, ZERO stop-loss / ZERO exit / ZERO account backtests).

Usage:
    .venv/bin/python quant_lib/backtests/2026-11-27_244_twin_ma_floor_isomorphic_fsm_gate12_ag_explore/run244_twin_ma_floor_isomorphic_fsm_gate12.py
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
from quant_lib.regimes.kline_primitives.two_bar_k import scan_two_bar_k  # noqa: E402
from quant_lib.regimes.ma355060_orbit_fsm.v1 import (  # noqa: E402
    STATE_A_IGNITION,
    STATE_B_CRUISE,
    precompute_orbit_fsm_context,
)
from quant_lib.regimes.single_ma_s_fsm.v1 import (  # noqa: E402
    STATE_S4_TURN_CONFIRM,
    precompute_s_fsm_context,
    scan_single_ma_s_fsm,
)
from quant_lib.regimes.twin_ma_floor_fsm.v1 import (  # noqa: E402
    CARRIER_C1_LINE_OR_ARC,
    CARRIER_C2_CUSHION_HOLD,
    DEFAULT_CARRIER_FOR_PAIR,
    FLOOR_FORMULATIONS,
    ISOMORPHIC_PAIRS,
    STATE_S0_IDLE,
    STATE_S1_TURN_FLOOR,
    STATE_S2_CRUISE_FLOOR,
    STATE_S4_LATE_FADE,
    compute_atr14,
    compute_sma,
    evaluate_isomorphic_cascade,
    mount_single_ma_carrier,
    precompute_isomorphic_cascade_context,
)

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
    ("F1", "F1_IsoLever_EchoFreeFloor"),
    ("F2", "F2_SlenderTube_ZeroBraid"),
    ("F3", "F3_EquilibriumDamping_Floor"),
)

FROZEN_FILES: Dict[str, pathlib.Path] = {
    "scurve_evolved_v2": _ROOT / "quant_lib/entries/s_curve/scurve_evolved_v2.py",
    "scurve_tier_routed_exit_v1": _ROOT / "quant_lib/exits/scurve_tier_routed_exit/v1.py",
    "two_bar_k": _ROOT / "quant_lib/regimes/kline_primitives/two_bar_k.py",
    "ma355060_orbit_fsm_v1": _ROOT / "quant_lib/regimes/ma355060_orbit_fsm/v1.py",
    "ma5060_dynamic_support_v1": _ROOT / "quant_lib/regimes/ma5060_dynamic_support/v1.py",
    "scurve_evo2_full_routed_5m_1d_v1": _ROOT / "quant_lib/strategies/scurve_evo2_full_routed_5m_1d_v1.py",
    "scurve_evo2_full_routed_5m_1d_v2": _ROOT / "quant_lib/strategies/scurve_evo2_full_routed_5m_1d_v2.py",
    "scurve_evo2_gold_ait_5m_2d_v1": _ROOT / "quant_lib/strategies/scurve_evo2_gold_ait_5m_2d_v1.py",
    "scurve_evo2_gold_ait_5m_2d_v2": _ROOT / "quant_lib/strategies/scurve_evo2_gold_ait_5m_2d_v2.py",
}
EXPECTED_SHA12: Dict[str, str] = {
    "scurve_evolved_v2": "9ce5cabe2cfb",
    "scurve_tier_routed_exit_v1": "08d62ae63ccb",
    "two_bar_k": "9b218bded52a",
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

    # Slice with WARMUP_SC=200 for exact Run 241/243 SC_evo2 reconciliation,
    # and WARMUP_FLOOR=340 for full MA168 warmup without losing early-2025 bars.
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


def _extract_pair_tags_at_j(
    cas_ctx: Dict[str, Any],
    orbit_ctx: Dict[str, Any],
    j_fl: int,
    sd: int,
) -> Dict[str, Any]:
    tags: Dict[str, Any] = {}
    st_orb = int(orbit_ctx["state_long"][j_fl] if sd == 1 else orbit_ctx["state_short"][j_fl])
    opp_orb = int(orbit_ctx["state_short"][j_fl] if sd == 1 else orbit_ctx["state_long"][j_fl])
    tags["orb_st"] = st_orb
    tags["orb_opp"] = opp_orb

    for pr in ISOMORPHIC_PAIRS:
        sid = f"{pr[0]}_{pr[1]}"
        p_ctx = cas_ctx["pair_ctxs"][pr]
        v_ok = bool(p_ctx["valid_bar"][j_fl])
        tags[f"valid_{sid}"] = v_ok
        for short, full in FM_SHORT:
            if not v_ok:
                tags[f"st_{sid}_{short}"] = -1
                tags[f"opp_{sid}_{short}"] = False
                tags[f"ctouch_{sid}_{short}"] = False
                tags[f"mnt_{sid}_{short}"] = False
                tags[f"strict_{sid}_{short}"] = False
                tags[f"cst_{sid}_{short}"] = 0
            else:
                fs = p_ctx["formulations"][full][sd]
                fo = p_ctx["formulations"][full][-sd]
                mnt = mount_single_ma_carrier(p_ctx, formulation=full)[sd]
                tags[f"st_{sid}_{short}"] = int(fs["state"][j_fl])
                tags[f"opp_{sid}_{short}"] = bool(fo["active"][j_fl])
                tags[f"ctouch_{sid}_{short}"] = bool(fs["cushion_touch"][j_fl])
                tags[f"mnt_{sid}_{short}"] = bool(mnt["mounted_hold_or_line"][j_fl])
                tags[f"strict_{sid}_{short}"] = bool(mnt["mounted_strict_line_arc"][j_fl])
                tags[f"cst_{sid}_{short}"] = int(mnt["carrier_state"][j_fl])

    for short, full in FM_SHORT:
        cas_res = evaluate_isomorphic_cascade(cas_ctx, j_fl, sd, formulation=full)
        tags[f"cas_{short}"] = str(cas_res["cascade_tier"])
        tags[f"cas_nact_{short}"] = int(cas_res["n_active"])
        tags[f"cas_nopp_{short}"] = int(cas_res["n_opp_active"])
    return tags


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
            cas_ctx = precompute_isomorphic_cascade_context(o_fl, h_fl, l_fl, c_fl)
            orbit_ctx = precompute_orbit_fsm_context(o_fl, h_fl, l_fl, c_fl, periods=(35, 50, 60))
            sfsm_ctx = precompute_s_fsm_context(o_fl, h_fl, l_fl, c_fl, periods=(10, 20, 35, 50, 60))
            sc_res = scan_scurve_evolved_v2(o, h, l, c, times=t_sub, mode="full_ab_it")
        else:
            cas_ctx = None
            orbit_ctx = None
            sfsm_ctx = None
            sc_res = None

        tf_cache[tf] = {
            **loaded,
            "n": n,
            "delta_fl": delta_fl,
            "h0": h0,
            "l0": l0,
            "c0": c0,
            "atr": atr,
            "elig_mask": elig_mask,
            "elig_idx": elig_idx,
            "tb2_mask": tb2_mask,
            "cas_ctx": cas_ctx,
            "orbit_ctx": orbit_ctx,
            "sfsm_ctx": sfsm_ctx,
            "sc_res": sc_res,
        }

    sc_rows: List[Dict[str, Any]] = []
    single_s_rows: Dict[int, List[Dict[str, Any]]] = {20: [], 35: [], 60: []}
    onset_rows: Dict[str, List[Dict[str, Any]]] = {"50_60": [], "60_120": [], "120_168": []}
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
        h0, l0, c0, atr = cd["h0"], cd["l0"], cd["c0"], cd["atr"]
        elig_mask, elig_idx = cd["elig_mask"], cd["elig_idx"]
        cas_ctx = cd["cas_ctx"]
        orbit_ctx = cd["orbit_ctx"]
        sfsm_ctx = cd["sfsm_ctx"]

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

        # 1) SC_evo2 events (exact Run 241/243 reconciliation)
        cnt_sc_8tf = {1: 0, -1: 0}
        for ev in cd["sc_res"]["events"]:
            ji = int(ev["j"])
            sd = int(ev["side"])
            if not (0 <= ji < cd["n"] and elig_mask[ji]):
                continue
            scale = str(ev["scale"])
            tname = str(ev.get("evo_tier_name", ""))
            is_gold = tname in ("TIER_A_V2_ALIGNED", "TIER_C_IT_REFINED")
            grp = "Gold_Core" if is_gold else "Tier_B"
            v1_veto = _is_v1_htf_tb2_vetoed(ji, sd, t_sub, t_close, parent_tb2_list) if is_gold else False

            tags = _extract_pair_tags_at_j(cas_ctx, orbit_ctx, ji + delta_fl, sd)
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

        # 2) Pure Single-MA S-curve S4_TURN_CONFIRM events on MA20, MA35, MA60 (for H_TF1, H_TF2, H_TF3)
        cnt_s_by_p: Dict[int, Dict[int, int]] = {20: {1: 0, -1: 0}, 35: {1: 0, -1: 0}, 60: {1: 0, -1: 0}}
        for p_s in (20, 35, 60):
            s_scan = scan_single_ma_s_fsm(sfsm_ctx, p_s)
            for sd in (1, -1):
                st_arr = s_scan[sd]["state"]
                # Map indices inelig_idx to j_fl = j + delta_fl
                s4_hits = np.where(st_arr[delta_fl : delta_fl + cd["n"]] == STATE_S4_TURN_CONFIRM)[0]
                for ji in s4_hits:
                    ji_int = int(ji)
                    if not elig_mask[ji_int]:
                        continue
                    tags = _extract_pair_tags_at_j(cas_ctx, orbit_ctx, ji_int + delta_fl, sd)
                    tags["s_period"] = p_s
                    tags["wave_num"] = int(s_scan[sd]["wave_num"][ji_int + delta_fl])
                    r_s = _make_row(sym, tf, ji_int, sd, mid_j, t_sub, h0, l0, c0, atr, tick, tags)
                    if r_s is not None:
                        single_s_rows[p_s].append(r_s)
                        if tf in TFS_8:
                            cnt_s_by_p[p_s][sd] += 1

        # 3) Pure Twin-Floor Regime Onset & Cushion Retest Onset events across (50,60), (60,120), (120,168)
        cnt_on_by_pair: Dict[str, Dict[int, int]] = {
            "50_60": {1: 0, -1: 0},
            "60_120": {1: 0, -1: 0},
            "120_168": {1: 0, -1: 0},
        }
        for pr in ISOMORPHIC_PAIRS:
            sid = f"{pr[0]}_{pr[1]}"
            p_ctx = cas_ctx["pair_ctxs"][pr]
            f1_map = p_ctx["formulations"]["F1_IsoLever_EchoFreeFloor"]
            mnt_map = mount_single_ma_carrier(p_ctx, formulation="F1_IsoLever_EchoFreeFloor")
            for sd in (1, -1):
                st_fl = f1_map[sd]["state"][delta_fl : delta_fl + cd["n"]]
                act_fl = f1_map[sd]["active"][delta_fl : delta_fl + cd["n"]]
                ct_fl = f1_map[sd]["cushion_touch"][delta_fl : delta_fl + cd["n"]]
                mnt_fl = mnt_map[sd]["mounted_hold_or_line"][delta_fl : delta_fl + cd["n"]]
                cst_fl = mnt_map[sd]["carrier_state"][delta_fl : delta_fl + cd["n"]]

                prev_act = np.r_[False, act_fl[:-1]]
                prev_mnt = np.r_[False, mnt_fl[:-1]]
                prev_ct = np.r_[False, ct_fl[:-1]]
                prev_c2 = np.r_[False, (cst_fl == CARRIER_C2_CUSHION_HOLD)[:-1]]

                ent_floor = act_fl & (~prev_act)
                ent_mnt = mnt_fl & (~prev_mnt)
                ent_ct = ct_fl & (~prev_ct)
                ent_c2 = (cst_fl == CARRIER_C2_CUSHION_HOLD) & (~prev_c2)
                any_onset = np.where((ent_floor | ent_mnt | ent_ct | ent_c2) & elig_mask)[0]

                for ji in any_onset:
                    ji_int = int(ji)
                    j_fl = ji_int + delta_fl
                    extra_on = {
                        "scale_id": sid,
                        "is_ent_floor": bool(ent_floor[ji_int]),
                        "is_ent_mnt": bool(ent_mnt[ji_int]),
                        "is_ent_ctouch": bool(ent_ct[ji_int]),
                        "is_ent_c2hold": bool(ent_c2[ji_int]),
                        "st_code": int(st_fl[ji_int]),
                        "opp_act": bool(f1_map[-sd]["active"][j_fl]),
                    }
                    r_on = _make_row(sym, tf, ji_int, sd, mid_j, t_sub, h0, l0, c0, atr, tick, extra_on)
                    if r_on is not None:
                        onset_rows[sid].append(r_on)
                        if tf in TFS_8 and extra_on["is_ent_mnt"]:
                            cnt_on_by_pair[sid][sd] += 1

        # Matched 20-seed random draws on Design_2025_2026 eligible bars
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
            for p_s in (20, 35, 60):
                _acc_rand(f"S_MA{p_s}_8TF", cnt_s_by_p[p_s])
            for sid in ("50_60", "60_120", "120_168"):
                _acc_rand(f"Onset_{sid}_8TF", cnt_on_by_pair[sid])

    return {
        "sym": sym,
        "max_ts_by_tf": max_ts_by_tf,
        "sc_rows": sc_rows,
        "single_s_rows": single_s_rows,
        "onset_rows": onset_rows,
        "rand_sums": {k: v.tolist() for k, v in rand_sums.items()},
        "rand_cnts": rand_cnts,
    }


def _run_p0_checks() -> Dict[str, Any]:
    sha_map = {k: _sha12(p) for k, p in FROZEN_FILES.items()}
    frozen_ok = all(sha_map[k] == exp for k, exp in EXPECTED_SHA12.items())

    p_fsm = subprocess.run(
        [sys.executable, "-m", "unittest", "quant_lib/regimes/twin_ma_floor_fsm/test_v1.py"],
        cwd=str(_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    m_fsm = re.search(r"Ran (\d+) tests", p_fsm.stderr)
    n_fsm = int(m_fsm.group(1)) if m_fsm and p_fsm.returncode == 0 else 0

    p_orb = subprocess.run(
        [sys.executable, "-m", "unittest", "quant_lib/regimes/ma355060_orbit_fsm/test_v1.py"],
        cwd=str(_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    m_orb = re.search(r"Ran (\d+) tests", p_orb.stderr)
    n_orb = int(m_orb.group(1)) if m_orb and p_orb.returncode == 0 else 0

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
    v1_src = (_ROOT / "quant_lib/regimes/twin_ma_floor_fsm/v1.py").read_text(encoding="utf-8")
    all_imps = _collect_imports(this_src) + _collect_imports(v1_src)
    zero_big_ma = not any("big_ma_background" in m for m in all_imps)
    zero_exit_sim = not any(("quant_lib.exits" in m) or ("scurve_tier_routed_exit" in m) for m in all_imps)

    return {
        "p0_all_pass": bool(frozen_ok and n_fsm == 5 and n_orb == 4 and n_core == 17 and zero_big_ma and zero_exit_sim),
        "frozen_sha12_ok": bool(frozen_ok),
        "frozen_sha12": sha_map,
        "twin_floor_v1_sha12": _sha12(_ROOT / "quant_lib/regimes/twin_ma_floor_fsm/v1.py"),
        "run244_script_sha12": _sha12(pathlib.Path(__file__).resolve()),
        "test_twin_floor_v1_count": n_fsm,
        "test_orbit_fsm_v1_count": n_orb,
        "test_core_v1_count": n_core,
        "zero_big_ma_100_175_300": bool(zero_big_ma),
        "zero_exit_or_account_sim": bool(zero_exit_sim),
    }


def _run_gate1_audit() -> Dict[str, Any]:
    # 1. ZPJ 4 target windows (covering both native clock & session-glued bars)
    win_specs = [
        ("W1_SH_s30m", "KQ.i@CZCE.SH", "s30m", "2026-03-03 10:45", "2026-03-05 09:00"),
        ("W1b_SH_30m", "KQ.i@CZCE.SH", "30m", "2026-03-03 10:45", "2026-03-05 09:00"),
        ("W2_snOpt_1m", "SHFE.sn2612P350000", "1m", "2026-11-05 22:33", "2026-11-05 23:21"),
        ("W3_MOOpt_1m", "CFFEX.MO2612-C-6000", "1m", "2026-11-27 10:09", "2026-11-27 13:25"),
        ("W4_lc_60m", "KQ.i@GFEX.lc", "60m", "2025-10-16 10:00", "2025-10-23 11:15"),
        ("W4b_lc_s60m", "KQ.i@GFEX.lc", "s60m", "2025-10-16 10:00", "2025-10-23 11:15"),
    ]
    win_rows: List[Dict[str, Any]] = []
    for label, sym, tf, t0_s, t1_s in win_specs:
        b_list = data_adapter.bars(_ROOT, sym, tf, limit=30000, contract_id=f"tianqin:{sym}", copy_result=False)["bars"]
        ws = [_fmt_chart_t(int(b["time"])) for b in b_list]
        idx = [i for i, s in enumerate(ws) if t0_s <= s <= t1_s]
        i0, i1 = idx[0], idx[-1]
        nb = i1 - i0 + 1
        o = np.array([float(b["open"]) for b in b_list], dtype=np.float64)
        h = np.array([float(b["high"]) for b in b_list], dtype=np.float64)
        l = np.array([float(b["low"]) for b in b_list], dtype=np.float64)
        c = np.array([float(b["close"]) for b in b_list], dtype=np.float64)

        cas = precompute_isomorphic_cascade_context(o, h, l, c)
        orb = precompute_orbit_fsm_context(o, h, l, c, periods=(35, 50, 60))
        orb_ab = int(np.sum(orb["state_long"][i0 : i1 + 1] >= STATE_A_IGNITION))
        orb_b = int(np.sum(orb["state_long"][i0 : i1 + 1] == STATE_B_CRUISE))

        pair_cov: Dict[str, Any] = {}
        opp_after_pivot = 0
        for pr in ISOMORPHIC_PAIRS:
            sid = f"{pr[0]}_{pr[1]}"
            p_ctx = cas["pair_ctxs"][pr]
            f1_l = p_ctx["formulations"]["F1_IsoLever_EchoFreeFloor"][1]
            f1_s = p_ctx["formulations"]["F1_IsoLever_EchoFreeFloor"][-1]
            mnt_l = mount_single_ma_carrier(p_ctx, formulation="F1_IsoLever_EchoFreeFloor")[1]
            opp_after_pivot += int(np.sum(f1_s["active"][i0 + 1 : i1 + 1]))
            pair_cov[sid] = {
                "f1_floor_bars": int(np.sum(f1_l["active"][i0 : i1 + 1])),
                "f1_turn_bars": int(np.sum(f1_l["state"][i0 : i1 + 1] == STATE_S1_TURN_FLOOR)),
                "f1_cruise_bars": int(np.sum(f1_l["state"][i0 : i1 + 1] == STATE_S2_CRUISE_FLOOR)),
                "f1_mounted_bars": int(np.sum(mnt_l["mounted_hold_or_line"][i0 : i1 + 1])),
                "f1_cushion_touch_bars": int(np.sum(f1_l["cushion_touch"][i0 : i1 + 1])),
                "f2_floor_bars": int(np.sum(p_ctx["formulations"]["F2_SlenderTube_ZeroBraid"][1]["active"][i0 : i1 + 1])),
                "f3_floor_bars": int(np.sum(p_ctx["formulations"]["F3_EquilibriumDamping_Floor"][1]["active"][i0 : i1 + 1])),
            }
        win_rows.append({
            "label": label,
            "sym": sym,
            "tf": tf,
            "window": f"{ws[i0]} ~ {ws[i1]}",
            "n_bars": nb,
            "old_orbit355060_ab": orb_ab,
            "old_orbit355060_b": orb_b,
            "opp_short_after_pivot": opp_after_pivot,
            "pairs": pair_cov,
        })

    # 2. STR-V2-0015 10 snapshots (11 episodes + 9 objective pre-trend chop boxes) + S-0454 (120/168 short)
    sdir = _ROOT / "strategy-research-v2/STR-V2-0015_行情演变研究_NiceTrend/系统记录/samples"
    sids_10 = ["S-0436", "S-0688", "S-0694", "S-0696", "S-0698", "S-0700", "S-0702", "S-0705", "S-0707", "S-0709"]

    def _load_snap(sid: str) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
        meta = json.loads((sdir / f"{sid}.json").read_text(encoding="utf-8"))
        snap_p = _ROOT / meta["snapshot_path"]
        raw = json.loads(snap_p.read_text(encoding="utf-8"))
        if isinstance(raw, dict) and "sha256" in raw and "bars" not in raw:
            gz_p = _ROOT / f"strategy-research-v2/_objects/datasets/v1/sha256/{raw['sha256']}.json.gz"
            with gzip.open(gz_p, "rt", encoding="utf-8") as fh:
                raw = json.loads(fh.read())
        return meta, raw["bars"]

    bench_summary: Dict[str, Any] = {}
    for short, full in FM_SHORT:
        hits_any = 0
        hits_mnt = 0
        fp_floor = 0
        fp_mnt = 0
        tot_chop = 0
        for sid in sids_10:
            meta, bars = _load_snap(sid)
            o = np.array([float(b["open"]) for b in bars], dtype=np.float64)
            h = np.array([float(b["high"]) for b in bars], dtype=np.float64)
            l = np.array([float(b["low"]) for b in bars], dtype=np.float64)
            c = np.array([float(b["close"]) for b in bars], dtype=np.float64)
            cas = precompute_isomorphic_cascade_context(o, h, l, c, pairs=((50, 60),))
            p_ctx = cas["pair_ctxs"][(50, 60)]
            mnt_map = mount_single_ma_carrier(p_ctx, formulation=full)
            sgn = 1 if meta["evolution_direction"] == "long" else -1
            act = p_ctx["formulations"][full][sgn]["active"]
            mnt = mnt_map[sgn]["mounted_hold_or_line"]

            t2i = {int(b["time"]): i for i, b in enumerate(bars)}
            s35s = sorted([s for s in meta["ma_segments"] if s["period"] == 35], key=lambda x: x["start_time"])
            s50s = sorted([s for s in meta["ma_segments"] if s["period"] == 50], key=lambda x: x["start_time"])
            s60s = sorted([s for s in meta["ma_segments"] if s["period"] == 60], key=lambda x: x["start_time"])

            m35, m50, m60 = compute_sma(c, 35), compute_sma(c, 50), compute_sma(c, 60)
            atr = p_ctx["atr14"]
            sp_arr = (np.maximum.reduce([m35, m50, m60]) - np.minimum.reduce([m35, m50, m60])) / np.where(
                atr > 0.0, atr, np.nan
            )

            for ep_idx, s35 in enumerate(s35s):
                s50 = min(s50s, key=lambda x: abs(x["start_time"] - s35["start_time"]))
                s60 = min(s60s, key=lambda x: abs(x["start_time"] - s35["start_time"]))
                u0 = min(t2i[int(s35["start_time"])], t2i[int(s50["start_time"])], t2i[int(s60["start_time"])])
                ov1 = min(t2i[int(s35["end_time"])], t2i[int(s50["end_time"])], t2i[int(s60["end_time"])])
                off = max(0, u0 - 3)
                if bool(np.any(act[off : ov1 + 1])):
                    hits_any += 1
                if bool(np.any(mnt[off : ov1 + 1])):
                    hits_mnt += 1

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
                    tot_chop += c1_i - c0_i + 1
                    fp_floor += int(
                        np.sum(p_ctx["formulations"][full][1]["active"][c0_i : c1_i + 1])
                        + np.sum(p_ctx["formulations"][full][-1]["active"][c0_i : c1_i + 1])
                    )
                    fp_mnt += int(
                        np.sum(mnt_map[1]["mounted_hold_or_line"][c0_i : c1_i + 1])
                        + np.sum(mnt_map[-1]["mounted_hold_or_line"][c0_i : c1_i + 1])
                    )

        bench_summary[short] = {
            "pos_floor_hits": hits_any,
            "pos_mounted_hits": hits_mnt,
            "pos_total": 11,
            "chop_total_bars": tot_chop,
            "chop_floor_fp_bars": fp_floor,
            "chop_floor_fp_pct": round(100.0 * fp_floor / max(tot_chop, 1), 2),
            "chop_mounted_fp_bars": fp_mnt,
            "chop_mounted_fp_pct": round(100.0 * fp_mnt / max(tot_chop, 1), 2),
        }

    # Check S-0454 pure 120/168 short benchmark
    meta454, bars454 = _load_snap("S-0454")
    cas454 = precompute_isomorphic_cascade_context(
        [float(b["open"]) for b in bars454],
        [float(b["high"]) for b in bars454],
        [float(b["low"]) for b in bars454],
        [float(b["close"]) for b in bars454],
        pairs=((120, 168),),
    )
    t2i_454 = {int(b["time"]): i for i, b in enumerate(bars454)}
    s120_454 = [s for s in meta454["ma_segments"] if s["period"] == 120][0]
    u0_454, u1_454 = t2i_454[int(s120_454["start_time"])], t2i_454[int(s120_454["end_time"])]
    s454_short_bars = int(
        np.sum(cas454["pair_ctxs"][(120, 168)]["formulations"]["F1_IsoLever_EchoFreeFloor"][-1]["active"][u0_454 : u1_454 + 1])
    )

    all_4win_ok = all(
        w["opp_short_after_pivot"] == 0
        and max(w["pairs"][sid]["f1_mounted_bars"] for sid in ("50_60", "60_120", "120_168")) >= 8
        for w in win_rows
    )
    gate1_pass = bool(
        all_4win_ok
        and bench_summary["F1"]["pos_floor_hits"] == 11
        and bench_summary["F2"]["pos_floor_hits"] == 11
        and bench_summary["F2"]["chop_mounted_fp_pct"] <= 8.0
        and s454_short_bars >= 30
    )

    return {
        "gate1_pass": gate1_pass,
        "zpj_windows": win_rows,
        "str_v2_0015_benchmark": bench_summary,
        "s0454_120_168_short": {
            "total_seg_bars": int(u1_454 - u0_454 + 1),
            "f1_short_active_bars": s454_short_bars,
        },
    }


def _verify_report_numbers(md_text: str, result_obj: Dict[str, Any]) -> bool:
    flat_nums: set[str] = set()

    def _walk(x: Any) -> None:
        if isinstance(x, dict):
            for v in x.values():
                _walk(v)
        elif isinstance(x, list):
            for v in x:
                _walk(v)
        elif isinstance(x, float):
            flat_nums.add(f"{x:.4f}")
            flat_nums.add(f"{x:+.4f}")
            flat_nums.add(f"{x:.2f}")
            flat_nums.add(f"{x:+.2f}")
        elif isinstance(x, int) and not isinstance(x, bool):
            flat_nums.add(str(x))

    _walk(result_obj)
    for line in md_text.splitlines():
        if not line.startswith("|") or "---" in line:
            continue
        for tok in re.findall(r"[+-]\d+\.\d{4}", line):
            if tok not in flat_nums and tok.lstrip("+") not in flat_nums:
                return False
    return True


def main() -> None:
    t0_wall = time.time()
    all_syms = CONTRACTS_15 + EXTRA_PRECIOUS_2
    n_workers = min(8, os.cpu_count() or 4)
    with mp.get_context("fork").Pool(n_workers) as pool:
        sym_results = pool.map(_process_symbol, all_syms)

    p0 = _run_p0_checks()
    gate1 = _run_gate1_audit()

    res_15 = [r for r in sym_results if r["sym"] in CONTRACTS_15]
    res_au_ag = [r for r in sym_results if r["sym"] in EXTRA_PRECIOUS_2]
    max_db_ts = max(max(r["max_ts_by_tf"].values() or [0]) for r in res_15)

    def _sum_rand(key: str) -> Tuple[np.ndarray, int]:
        s = np.sum([np.array(r["rand_sums"].get(key, np.zeros(N_RAND_SEEDS))) for r in res_15], axis=0)
        c = sum(int(r["rand_cnts"].get(key, 0)) for r in res_15)
        return s, c

    # Reconcile SC_evo2 with Run 241/243
    sc_15_all = [row for r in res_15 for row in r["sc_rows"]]
    sc_8tf = [r for r in sc_15_all if r["tf"] in TFS_8]
    sc_2d = [r for r in sc_15_all if r["tf"] == "2d"]
    sc_au_ag_8tf = [row for r in res_au_ag for row in r["sc_rows"] if row["tf"] in TFS_8]

    reconcile_241 = {
        "All_SC_8TF": len(sc_8tf),
        "Gold_Core_8TF": sum(1 for r in sc_8tf if r["grp"] == "Gold_Core"),
        "Tier_B_8TF": sum(1 for r in sc_8tf if r["grp"] == "Tier_B"),
        "matches_run241_exact": (
            len(sc_8tf) == 2913
            and sum(1 for r in sc_8tf if r["grp"] == "Gold_Core") == 1515
            and sum(1 for r in sc_8tf if r["grp"] == "Tier_B") == 1398
        ),
        "SC_2d_15sym": len(sc_2d),
        "SC_au_ag_8TF": len(sc_au_ag_8tf),
    }

    # --- Track I: Single-MA S4_TURN_CONFIRM (`MA35`, `MA20`) conditioned on (50, 60) Floor + Carrier vs Old Orbit ---
    track1_tables: Dict[str, Dict[str, Any]] = {}
    for p_s in (35, 20):
        s_rows = [row for r in res_15 for row in r["single_s_rows"][p_s] if row["tf"] in TFS_8 and row["valid_50_60"]]
        r_sum, r_cnt = _sum_rand(f"S_MA{p_s}_8TF")
        tb: Dict[str, Any] = {
            "Base_All": _subset_stats(s_rows, r_sum, r_cnt),
            "Old_Orbit355060_B_Cruise": _subset_stats([r for r in s_rows if r["orb_st"] == STATE_B_CRUISE and r["orb_opp"] == 0]),
            "Old_Orbit355060_AB": _subset_stats([r for r in s_rows if r["orb_st"] >= STATE_A_IGNITION and r["orb_opp"] == 0]),
            "Old_Orbit355060_Idle": _subset_stats([r for r in s_rows if r["orb_st"] == 0]),
        }
        for short, _ in FM_SHORT:
            st_k = f"st_50_60_{short}"
            opp_k = f"opp_50_60_{short}"
            mnt_k = f"mnt_50_60_{short}"
            str_k = f"strict_50_60_{short}"
            ct_k = f"ctouch_50_60_{short}"

            tb[f"{short}__S0_Idle_NoOpp"] = _subset_stats([r for r in s_rows if r[st_k] == STATE_S0_IDLE and not r[opp_k]])
            tb[f"{short}__Opposite_Floor"] = _subset_stats([r for r in s_rows if r[opp_k]])
            tb[f"{short}__S1_TurnFloor"] = _subset_stats([r for r in s_rows if r[st_k] == STATE_S1_TURN_FLOOR and not r[opp_k]])
            tb[f"{short}__S2_CruiseFloor"] = _subset_stats([r for r in s_rows if r[st_k] == STATE_S2_CRUISE_FLOOR and not r[opp_k]])
            tb[f"{short}__S4_LateFade"] = _subset_stats([r for r in s_rows if r[st_k] == STATE_S4_LATE_FADE and not r[opp_k]])
            tb[f"{short}__Floor_Active_M0"] = _subset_stats([r for r in s_rows if r[st_k] in (STATE_S1_TURN_FLOOR, STATE_S2_CRUISE_FLOOR) and not r[opp_k]])
            tb[f"{short}__Mounted_M1_HoldOrLine"] = _subset_stats([r for r in s_rows if r[mnt_k] and not r[opp_k]])
            tb[f"{short}__Mounted_M2_StrictLineArc"] = _subset_stats([r for r in s_rows if r[str_k] and not r[opp_k]])
            tb[f"{short}__Mounted_CushionTouch"] = _subset_stats([r for r in s_rows if r[mnt_k] and r[ct_k] and not r[opp_k]])
            tb[f"{short}__Rescue_NewM1_Minus_OldOrbitB"] = _subset_stats([
                r for r in s_rows
                if r[mnt_k] and (not r[opp_k]) and not (r["orb_st"] == STATE_B_CRUISE and r["orb_opp"] == 0)
            ])
            tb[f"{short}__Drop_OldOrbitB_Minus_NewM1"] = _subset_stats([
                r for r in s_rows
                if (r["orb_st"] == STATE_B_CRUISE and r["orb_opp"] == 0) and not (r[mnt_k] and not r[opp_k])
            ])
        track1_tables[f"S_MA{p_s}_8TF"] = tb

    # --- Track II: Cross-Scale Isomorphism `(50, 60)` vs `(60, 120)` vs `(120, 168)` ---
    # II-A: Pure Regime State Onsets (`Enter_Mounted`, `Enter_Turn_S1`, `Enter_Cruise_S2`, `Enter_Cushion_Touch`)
    onset_tables: Dict[str, Dict[str, Any]] = {}
    for sid in ("50_60", "60_120", "120_168"):
        o_rows = [row for r in res_15 for row in r["onset_rows"][sid] if row["tf"] in TFS_8 and not row["opp_act"]]
        r_sum, r_cnt = _sum_rand(f"Onset_{sid}_8TF")
        onset_tables[sid] = {
            "Enter_Floor_Any": _subset_stats([r for r in o_rows if r["is_ent_floor"]]),
            "Enter_Turn_S1": _subset_stats([r for r in o_rows if r["is_ent_floor"] and r["st_code"] == STATE_S1_TURN_FLOOR]),
            "Enter_Cruise_S2": _subset_stats([r for r in o_rows if r["is_ent_floor"] and r["st_code"] == STATE_S2_CRUISE_FLOOR]),
            "Enter_Mounted_M1": _subset_stats([r for r in o_rows if r["is_ent_mnt"]], r_sum, r_cnt),
            "Enter_CushionTouch": _subset_stats([r for r in o_rows if r["is_ent_ctouch"]]),
            "Enter_CarrierC2_Hold": _subset_stats([r for r in o_rows if r["is_ent_c2hold"]]),
        }

    # II-B: Scale-Matched Single-MA S-Curve Triggers on `(50,60)<-MA35`, `(60,120)<-MA35`, `(120,168)<-MA60`
    iso_pair_s_tables: Dict[str, Dict[str, Any]] = {}
    for sid, s_p in (("50_60", 35), ("60_120", 35), ("120_168", 60)):
        s_rows = [row for r in res_15 for row in r["single_s_rows"][s_p] if row["tf"] in TFS_8 and row[f"valid_{sid}"]]
        r_sum, r_cnt = _sum_rand(f"S_MA{s_p}_8TF")
        itb: Dict[str, Any] = {"Base_All": _subset_stats(s_rows, r_sum, r_cnt)}
        for short, _ in FM_SHORT:
            st_k = f"st_{sid}_{short}"
            opp_k = f"opp_{sid}_{short}"
            mnt_k = f"mnt_{sid}_{short}"
            itb[f"{short}__Mounted_M1"] = _subset_stats([r for r in s_rows if r[mnt_k] and not r[opp_k]])
            itb[f"{short}__Floor_Active"] = _subset_stats([r for r in s_rows if r[st_k] in (STATE_S1_TURN_FLOOR, STATE_S2_CRUISE_FLOOR) and not r[opp_k]])
            itb[f"{short}__S0_Idle_NoOpp"] = _subset_stats([r for r in s_rows if r[st_k] == STATE_S0_IDLE and not r[opp_k]])
            itb[f"{short}__S4_LateFade"] = _subset_stats([r for r in s_rows if r[st_k] == STATE_S4_LATE_FADE and not r[opp_k]])
            itb[f"{short}__Opposite_Floor"] = _subset_stats([r for r in s_rows if r[opp_k]])
        iso_pair_s_tables[f"{sid}__S_MA{s_p}"] = itb

    # --- Track III: 3-Scale Isomorphic Cascade (`50/60 + 60/120 + 120/168`) on Frozen `SC_evo2` ---
    r_allsc, c_allsc = _sum_rand("AllSC_8TF")
    sc_scopes = {
        "AllSC_8TF": sc_8tf,
        "Gold_Core_8TF": [r for r in sc_8tf if r["grp"] == "Gold_Core"],
        "Gold_V2Kept_8TF": [r for r in sc_8tf if r["grp"] == "Gold_Core" and r["v2_kept"]],
        "Tier_B_8TF": [r for r in sc_8tf if r["grp"] == "Tier_B"],
        "SC10_Gold_8TF": [r for r in sc_8tf if r["scale"] == "10_20_35" and r["grp"] == "Gold_Core"],
        "SC5_Gold_8TF": [r for r in sc_8tf if r["scale"] == "5_10_20" and r["grp"] == "Gold_Core"],
    }
    cascade_tables: Dict[str, Dict[str, Any]] = {}
    for sc_name, rows_sub in sc_scopes.items():
        ctb: Dict[str, Any] = {
            "Base_All": _subset_stats(rows_sub, r_allsc if sc_name == "AllSC_8TF" else None, c_allsc if sc_name == "AllSC_8TF" else 0),
        }
        for short, _ in FM_SHORT:
            ck = f"cas_{short}"
            for tier_lbl in (
                "Cascade_2Plus_Resonant",
                "Cascade_Single_NoOpp",
                "Cascade_LocalFloor_CounterMacro",
                "Cascade_StrongCounterFloor",
                "Cascade_LateFade",
                "Cascade_Neutral",
            ):
                ctb[f"{short}__{tier_lbl}"] = _subset_stats([r for r in rows_sub if r[ck] == tier_lbl])
            # Also individual pair mounted vs opposite on SC_evo2
            for sid in ("50_60", "60_120", "120_168"):
                ctb[f"{short}__Pair_{sid}_Mounted"] = _subset_stats([r for r in rows_sub if r[f"mnt_{sid}_{short}"] and not r[f"opp_{sid}_{short}"]])
                ctb[f"{short}__Pair_{sid}_OppFloor"] = _subset_stats([r for r in rows_sub if r[f"opp_{sid}_{short}"]])
        cascade_tables[sc_name] = ctb

    # Per-TF Breakdown (`5m..1d` + `2d`) & `au/ag` diagnostic
    per_tf_table: Dict[str, Any] = {}
    for tf in (*TFS_8, "2d"):
        s35_tf = [row for r in res_15 for row in r["single_s_rows"][35] if row["tf"] == tf and row["valid_50_60"]]
        sc_tf = [r for r in sc_15_all if r["tf"] == tf]
        per_tf_table[tf] = {
            "S35_Base": _subset_stats(s35_tf),
            "S35_F1_5060_Mounted": _subset_stats([r for r in s35_tf if r["mnt_50_60_F1"] and not r["opp_50_60_F1"]]),
            "S35_F1_5060_IdleOrOpp": _subset_stats([r for r in s35_tf if not (r["mnt_50_60_F1"] and not r["opp_50_60_F1"])]),
            "SC_Base": _subset_stats(sc_tf),
            "SC_CasF1_2Plus": _subset_stats([r for r in sc_tf if r["cas_F1"] == "Cascade_2Plus_Resonant"]),
            "SC_CasF1_StrongCounter": _subset_stats([r for r in sc_tf if r["cas_F1"] == "Cascade_StrongCounterFloor"]),
        }

    s35_au_ag = [row for r in res_au_ag for row in r["single_s_rows"][35] if row["tf"] in TFS_8 and row["valid_50_60"]]
    au_ag_diag = {
        "S35_Base": _subset_stats(s35_au_ag),
        "S35_F1_Mounted": _subset_stats([r for r in s35_au_ag if r["mnt_50_60_F1"] and not r["opp_50_60_F1"]]),
        "SC_Base": _subset_stats(sc_au_ag_8tf),
        "SC_CasF1_2Plus": _subset_stats([r for r in sc_au_ag_8tf if r["cas_F1"] == "Cascade_2Plus_Resonant"]),
    }

    # --- Pre-Registered Verdicts H_TF1 .. H_TF4 ---
    t1_35 = track1_tables["S_MA35_8TF"]
    h1_pass_modes: List[str] = []
    for short, _ in FM_SHORT:
        m1 = t1_35[f"{short}__Mounted_M1_HoldOrLine"]
        idle = t1_35[f"{short}__S0_Idle_NoOpp"]
        resc = t1_35[f"{short}__Rescue_NewM1_Minus_OldOrbitB"]
        if (
            m1["n"] >= 100
            and (m1["ret20_2t"] - idle["ret20_2t"]) >= 0.12
            and m1["half1_ret20_2t"] > 0.0
            and m1["half2_ret20_2t"] > 0.0
            and resc["n"] >= 50
            and resc["ret20_2t"] > 0.05
            and resc["half1_ret20_2t"] > 0.0
            and resc["half2_ret20_2t"] > 0.0
        ):
            h1_pass_modes.append(short)

    # H_TF2: Mounting single-MA S-curve trigger (`S_MA35` or `S_MA20` under F1 Mounted) beats bare floor onset (`Enter_Floor_Any`)
    bare_5060 = onset_tables["50_60"]["Enter_Floor_Any"]
    s35_m1 = track1_tables["S_MA35_8TF"]["F1__Mounted_M1_HoldOrLine"]
    s20_m1 = track1_tables["S_MA20_8TF"]["F1__Mounted_M1_HoldOrLine"]
    h2_pass_carriers: List[str] = []
    for lbl, st_c in (("MA35_S4", s35_m1), ("MA20_S4", s20_m1)):
        if (
            st_c["n"] >= 100
            and (st_c["ret20_2t"] - bare_5060["ret20_2t"]) >= 0.10
            and st_c["half1_ret20_2t"] > 0.0
            and st_c["half2_ret20_2t"] > 0.0
        ):
            h2_pass_carriers.append(lbl)

    # H_TF3: Cross-scale zero-retune isomorphism on `(60,120)<-MA35` and `(120,168)<-MA60`
    h3_scale_verdicts: Dict[str, str] = {}
    for key in ("50_60__S_MA35", "60_120__S_MA35", "120_168__S_MA60"):
        itb = iso_pair_s_tables[key]
        passed_fms = []
        for short, _ in FM_SHORT:
            m1 = itb[f"{short}__Mounted_M1"]
            opp = itb[f"{short}__Opposite_Floor"]
            idle = itb[f"{short}__S0_Idle_NoOpp"]
            ref_neg = opp if opp["n"] >= 20 else idle
            if (
                m1["n"] >= 80
                and m1["ret20_2t"] > 0.10
                and m1["half1_ret20_2t"] > 0.0
                and m1["half2_ret20_2t"] > 0.0
                and (m1["ret20_2t"] - ref_neg["ret20_2t"]) >= 0.12
            ):
                passed_fms.append(short)
        h3_scale_verdicts[key] = f"PASS ({','.join(passed_fms)})" if passed_fms else "FAIL"
    h3_all_pass = all(v.startswith("PASS") for v in h3_scale_verdicts.values())

    # H_TF4: 3-Scale Cascade differentiation on frozen `SC_evo2`
    h4_pass_scopes: List[str] = []
    for sc_chk in ("AllSC_8TF", "Gold_Core_8TF", "Tier_B_8TF"):
        ctb = cascade_tables[sc_chk]
        for short, _ in FM_SHORT:
            res2 = ctb[f"{short}__Cascade_2Plus_Resonant"]
            cnt2 = ctb[f"{short}__Cascade_StrongCounterFloor"]
            if (
                res2["n"] >= 50
                and cnt2["n"] >= 30
                and (res2["ret20_2t"] - cnt2["ret20_2t"]) >= 0.20
                and (res2["half1_ret20_2t"] > cnt2["half1_ret20_2t"])
                and (res2["half2_ret20_2t"] > cnt2["half2_ret20_2t"])
            ):
                h4_pass_scopes.append(f"{sc_chk}:{short}")

    verdicts = {
        "Gate1_PatternAndChopAudit": "PASS" if gate1["gate1_pass"] else "FAIL",
        "H_TF1_5060_Floor_And_OrbitRescue": f"PASS ({','.join(h1_pass_modes)})" if h1_pass_modes else "FAIL",
        "H_TF2_SingleMACarrier_MountGain": f"PASS ({','.join(h2_pass_carriers)})" if h2_pass_carriers else "FAIL",
        "H_TF3_Isomorphic_60_120_And_120_168": "PASS" if h3_all_pass else f"PARTIAL ({h3_scale_verdicts})",
        "H_TF3_ByScale": h3_scale_verdicts,
        "H_TF4_Cascade_On_SC_Evo2": f"PASS ({','.join(h4_pass_scopes)})" if h4_pass_scopes else "FAIL",
    }

    elapsed = round(time.time() - t0_wall, 2)
    result_obj: Dict[str, Any] = {
        "run_id": 244,
        "topic": "twin_ma_floor_fsm/v1 (Isomorphic 50/60, 60/120, 120/168 Slender Floor + Pluggable MA35/MA60 Carrier Mount) D-78 Gate 1+2",
        "data_window": {
            "segment": "Design_2025_2026 ONLY",
            "design_start": DESIGN_START,
            "design_end": DESIGN_END,
            "max_db_ts": int(max_db_ts),
            "val_pre2025_look_increment": 0,
            "mt4_look_increment": 0,
        },
        "runtime_sec": elapsed,
        "p0": p0,
        "reconcile_241": reconcile_241,
        "verdicts": verdicts,
        "gate1": gate1,
        "track1_single_s_5060": track1_tables,
        "track2_onset_isomorphic": onset_tables,
        "track2_pair_single_s_isomorphic": iso_pair_s_tables,
        "track3_cascade_sc_evo2": cascade_tables,
        "per_tf_table": per_tf_table,
        "au_ag_diag": au_ag_diag,
    }

    def _fmt_row(lbl: str, st: Dict[str, Any]) -> str:
        return (
            f"| `{lbl}` | {st['n']} | {st['ret3_2t']:+.4f} | {st['ret5_2t']:+.4f} | {st['ret10_2t']:+.4f} "
            f"| **{st['ret20_2t']:+.4f}** ({st['ret20_1t']:+.4f} / {st['ret20_gross']:+.4f}) "
            f"| {st['mfe20']:+.4f} / {st['mae20']:+.4f} | {st['wr20_2t']:.2f}% "
            f"| {st['half1_ret20_2t']:+.4f} / {st['half2_ret20_2t']:+.4f} "
            f"| {st['dedup20_ret20_2t']:+.4f} ({st['dedup20_n']}) |"
        )

    md_lines: List[str] = [
        "# Run 244 Report: `twin_ma_floor_fsm/v1` 双均线细长趋势托底同构状态机（`50/60` · `60/120` · `120/168`）与单线载体（`MA35`/`MA60`）挂载 `D-78` Gate 1+2 体检",
        "",
        f"- **数据分段与防泄漏硬锁**：`Design_2025_2026 ONLY` (`{DESIGN_START}..{DESIGN_END}`, 15 标准天勤指数 × `5m..1d` + `2d` 独立检视 + 沪金沪银 `au/ag` 附加诊断，数据库最新时间戳 `{max_db_ts}`) · **`Val_Pre2025_Look_Count = 0`** · **`MT4_Look_Count = 0`**（严格执行 `D-78` 硬刹车：**零止损仿真、零离场改动、零账户回测、零改现有冻结模块与 `live_monitor/`**）。",
        f"- **P0 校验与冻结哈希**：`p0_all_pass = {p0['p0_all_pass']}` · [`twin_ma_floor_fsm/v1.py`](../../regimes/twin_ma_floor_fsm/v1.py) SHA12=`{p0['twin_floor_v1_sha12']}` (`test_v1 {p0['test_twin_floor_v1_count']}/5 OK`) · `orbit_fsm ({p0['test_orbit_fsm_v1_count']}/4 OK)` · `core_v1 ({p0['test_core_v1_count']}/17 OK)` · 现役冻结模块 SHA12 全零变 (`{p0['frozen_sha12_ok']}`) · 零 `MA100/175/300` (`{p0['zero_big_ma_100_175_300']}`) · 耗时 `{elapsed:.2f}s`。",
        f"- **基准事件精确对账**：`All_SC_8TF = {reconcile_241['All_SC_8TF']}` (`Gold_Core = {reconcile_241['Gold_Core_8TF']} + Tier_B = {reconcile_241['Tier_B_8TF']}`, 与 `Run 241/243` 完全一致 = `{reconcile_241['matches_run241_exact']}`)；另 `2d` = `{reconcile_241['SC_2d_15sym']}` 笔，`au+ag` = `{reconcile_241['SC_au_ag_8TF']}` 笔。",
        "- **预登记假设裁决汇总**：",
        f"  - `Gate 1 (ZPJ 4段标杆救回 + STR-V2-0015 11段正样本 + 9箱体抗退窗假阳性 + S-0454 120/168)`：**`{verdicts['Gate1_PatternAndChopAudit']}`**",
        f"  - `H_TF1 (拆分 50/60 细长托底 + MA35 挂载 vs 无托底及旧 orbit_fsm 漏检差集救回)`：**`{verdicts['H_TF1_5060_Floor_And_OrbitRescue']}`**",
        f"  - `H_TF2 (50/60 托底激活后挂载 MA35/MA20 单线 S 弯触发 vs 裸状态进场增量)`：**`{verdicts['H_TF2_SingleMACarrier_MountGain']}`**",
        f"  - `H_TF3 (零调参同构平移 50/60 -> 60/120 -> 120/168 三刻度成立性)`：**`{verdicts['H_TF3_Isomorphic_60_120_And_120_168']}`**",
        f"  - `H_TF4 (三级慢线同构级联 Cascade 对冻结 SC_evo2 的分化能力)`：**`{verdicts['H_TF4_Cascade_On_SC_Evo2']}`**",
        "",
        "## 0. 核心同构几何定理与三套预设计数学刻画（完整公式见 [`FORMULA.md`](../../regimes/twin_ma_floor_fsm/FORMULA.md)）",
        "- **固有几何力臂同构恒等式**：在线性趋势漂移 $C_t = C_0 + \\sigma v t$ 下，定义 $\\kappa_{ab} = \\frac{p_b - p_a}{2(p_a p_b)^{1/4}}$（`50/60: 0.6756`、`60/120: 3.2568`、`120/168: 2.0141`，原始开口相差 **$4.82\\times$**），同构归一化间距 $\\widetilde{G}_{ab}^{(\\sigma)}(t) = G_{ab}^{(\\sigma)}(t) / \\kappa_{ab}$ 精确满足稳态恒等式 $\\widetilde{G}_{ab}^* \\equiv \\sqrt{u_a^* u_b^*}$，令三组慢线对共享完全相同的无量纲阈值。",
        "- **三套双线托底刻画**：① `F1_IsoLever_EchoFreeFloor`（同构力臂 $\\widetilde{G}_{ab}$ + 无退窗 `EMA/SMA` 双斜率 + 单侧托底驻留率 $\\eta_{\\text{sup}}, \\eta_{\\text{ign}}$）；② `F2_SlenderTube_ZeroBraid`（纯 `SMA` 管道直线度 $E_a, E_b$ + 零麻花交叉 `cross<=1` + 平价扣抵 $\\widehat{Z}$）；③ `F3_EquilibriumDamping_Floor`（二阶平衡阻尼比 $\\widetilde{G}_{ab}$ vs $u_{ea}$ 剥离空心虚胖顶部）。",
        "- **可插拔单线挂载**：Layer 2 独立挂载 `MA35`（配 `50/60` 或 `60/120`）与 `MA60`（配 `120/168`），保留回踩承接态 `C2_CUSHION_HOLD`（不强求 $G_{35,50} > G_{50,60}$），消除旧版三线死锁在回踩买点处的断轨漏检。",
        "",
        "## 1. Gate 1 认形核验（ZPJ 四段点名标杆 + `STR-V2-0015` 正负样本集）",
        "",
        "| 窗口标杆 | 合约与周期 | 时间范围 (`N` 根) | 旧 `orbit_fsm(35,50,60)` `AB / B` | 新 `F1 (50,60)+MA35` (`托底 / 挂载 / 贴底`) | 新 `F1 (60,120)+MA35` (`托底 / 挂载`) | 新 `F1 (120,168)+MA60` (`托底 / 挂载`) | 拐点后反向误报 |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for w in gate1["zpj_windows"]:
        p50, p60, p120 = w["pairs"]["50_60"], w["pairs"]["60_120"], w["pairs"]["120_168"]
        md_lines.append(
            f"| `{w['label']}` | `{w['sym']} {w['tf']}` | `{w['window']}` ({w['n_bars']}) "
            f"| {w['old_orbit355060_ab']} / {w['old_orbit355060_b']} "
            f"| **{p50['f1_floor_bars']} / {p50['f1_mounted_bars']} / {p50['f1_cushion_touch_bars']}** "
            f"| **{p60['f1_floor_bars']} / {p60['f1_mounted_bars']}** "
            f"| **{p120['f1_floor_bars']} / {p120['f1_mounted_bars']}** "
            f"| {w['opp_short_after_pivot']} |"
        )

    b_f1 = gate1["str_v2_0015_benchmark"]["F1"]
    b_f2 = gate1["str_v2_0015_benchmark"]["F2"]
    b_f3 = gate1["str_v2_0015_benchmark"]["F3"]
    md_lines.extend([
        "",
        f"- **`STR-V2-0015` 10 快照（11 段正样本 + 9 段启动前客观横盘箱体 `{b_f1['chop_total_bars']}` 根）与 `S-0454` (`120/168` 空)**：",
        f"  - `F1`：正样本命中 `{b_f1['pos_floor_hits']}/{b_f1['pos_total']}`（挂载 `{b_f1['pos_mounted_hits']}/11`），9 箱体托底假阳性 `{b_f1['chop_floor_fp_bars']}` 根 (`{b_f1['chop_floor_fp_pct']:.2f}%`)、挂载 `{b_f1['chop_mounted_fp_bars']}` 根 (`{b_f1['chop_mounted_fp_pct']:.2f}%`)；",
        f"  - `F2`（零麻花纯管道）：正样本命中 `{b_f2['pos_floor_hits']}/{b_f2['pos_total']}`，9 箱体托底假阳性 `{b_f2['chop_floor_fp_bars']}` 根 (`{b_f2['chop_floor_fp_pct']:.2f}%`)、挂载仅 **`{b_f2['chop_mounted_fp_bars']}` 根 (`{b_f2['chop_mounted_fp_pct']:.2f}%`)**；",
        f"  - `F3`（二阶平衡阻尼）：正样本命中 `{b_f3['pos_floor_hits']}/{b_f3['pos_total']}`，9 箱体托底假阳性 `{b_f3['chop_floor_fp_bars']}` 根 (`{b_f3['chop_floor_fp_pct']:.2f}%`)；",
        f"  - `S-0454`（烧碱 `s30m` `120/168` 空头趋势 `{gate1['s0454_120_168_short']['total_seg_bars']}` 根）：`F1 (120,168)` 空头激活 `{gate1['s0454_120_168_short']['f1_short_active_bars']}` 根。",
        "",
        "## 2. Track I（`H_TF1 & H_TF2`）：`50/60` 细长托底拆分 + `MA35/MA20` 单线 S 弯挂载 vs 旧版 `ma355060_orbit_fsm/v1`",
        "",
        "| 单线事件 × 状态门控 | N | ret3 (2t) | ret5 (2t) | ret10 (2t) | ret20 (2t / 1t / gross) | MFE20 / MAE20 | WR20% | half1 / half2 (2t) | dedup20 (N) |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ])
    for s_key in ("S_MA35_8TF", "S_MA20_8TF"):
        tb = track1_tables[s_key]
        for sub_k in (
            "Base_All",
            "Old_Orbit355060_B_Cruise",
            "Old_Orbit355060_AB",
            "Old_Orbit355060_Idle",
            "F1__S0_Idle_NoOpp",
            "F1__Opposite_Floor",
            "F1__S1_TurnFloor",
            "F1__S2_CruiseFloor",
            "F1__S4_LateFade",
            "F1__Floor_Active_M0",
            "F1__Mounted_M1_HoldOrLine",
            "F1__Mounted_M2_StrictLineArc",
            "F1__Mounted_CushionTouch",
            "F1__Rescue_NewM1_Minus_OldOrbitB",
            "F1__Drop_OldOrbitB_Minus_NewM1",
            "F2__Mounted_M1_HoldOrLine",
            "F2__Rescue_NewM1_Minus_OldOrbitB",
            "F3__Mounted_M1_HoldOrLine",
            "F3__S4_LateFade",
        ):
            md_lines.append(_fmt_row(f"{s_key}__{sub_k}", tb[sub_k]))

    md_lines.extend([
        "",
        "## 3. Track II（`H_TF2 & H_TF3`）：`50/60` · `60/120` · `120/168` 跨刻度零调参同构检验",
        "",
        "### 3A. 纯状态机切入点裸价分布（`F1` 首次入底 / 首次挂载 / 回踩贴底 vs 单线触发）",
        "",
        "| 慢线对 × 状态切入事件 | N | ret3 (2t) | ret5 (2t) | ret10 (2t) | ret20 (2t / 1t / gross) | MFE20 / MAE20 | WR20% | half1 / half2 (2t) | dedup20 (N) |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ])
    for sid in ("50_60", "60_120", "120_168"):
        ot = onset_tables[sid]
        for sub_k in (
            "Enter_Floor_Any",
            "Enter_Turn_S1",
            "Enter_Cruise_S2",
            "Enter_Mounted_M1",
            "Enter_CushionTouch",
            "Enter_CarrierC2_Hold",
        ):
            md_lines.append(_fmt_row(f"{sid}__{sub_k}", ot[sub_k]))

    md_lines.extend([
        "",
        "### 3B. 三组同构慢线对挂载各自对应载体单线 `S4_TURN_CONFIRM`（`(50,60)<-MA35` · `(60,120)<-MA35` · `(120,168)<-MA60`）",
        "",
        "| 同构配对 × 状态桶 | N | ret3 (2t) | ret5 (2t) | ret10 (2t) | ret20 (2t / 1t / gross) | MFE20 / MAE20 | WR20% | half1 / half2 (2t) | dedup20 (N) |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ])
    for key in ("50_60__S_MA35", "60_120__S_MA35", "120_168__S_MA60"):
        itb = iso_pair_s_tables[key]
        for sub_k in (
            "Base_All",
            "F1__Mounted_M1",
            "F1__Floor_Active",
            "F1__S0_Idle_NoOpp",
            "F1__S4_LateFade",
            "F1__Opposite_Floor",
            "F2__Mounted_M1",
            "F2__Opposite_Floor",
            "F3__Mounted_M1",
            "F3__S4_LateFade",
        ):
            md_lines.append(_fmt_row(f"{key}__{sub_k}", itb[sub_k]))

    md_lines.extend([
        "",
        "## 4. Track III（`H_TF4`）：三级慢线同构级联（`50/60 + 60/120 + 120/168`）对现役冻结 `SC_evo2` 的正交分化",
        "",
        "| `SC_evo2` 子集 × 三级同构级联桶 | N | ret3 (2t) | ret5 (2t) | ret10 (2t) | ret20 (2t / 1t / gross) | MFE20 / MAE20 | WR20% | half1 / half2 (2t) | dedup20 (N) |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ])
    for sc_name in ("AllSC_8TF", "Gold_Core_8TF", "Gold_V2Kept_8TF", "Tier_B_8TF", "SC10_Gold_8TF", "SC5_Gold_8TF"):
        ctb = cascade_tables[sc_name]
        md_lines.append(_fmt_row(f"{sc_name}__Base_All", ctb["Base_All"]))
        for sub_k in (
            "F1__Cascade_2Plus_Resonant",
            "F1__Cascade_Single_NoOpp",
            "F1__Cascade_LocalFloor_CounterMacro",
            "F1__Cascade_StrongCounterFloor",
            "F1__Cascade_LateFade",
            "F1__Cascade_Neutral",
            "F1__Pair_50_60_Mounted",
            "F1__Pair_50_60_OppFloor",
            "F1__Pair_60_120_Mounted",
            "F1__Pair_60_120_OppFloor",
            "F1__Pair_120_168_Mounted",
            "F1__Pair_120_168_OppFloor",
            "F2__Cascade_2Plus_Resonant",
            "F2__Cascade_StrongCounterFloor",
            "F3__Cascade_2Plus_Resonant",
            "F3__Cascade_LateFade",
        ):
            md_lines.append(_fmt_row(f"{sc_name}__{sub_k}", ctb[sub_k]))

    md_lines.extend([
        "",
        "## 5. 逐周期拆表（`5m..1d` + `2d` 独立检视 + 沪金沪银附加诊断）",
        "",
        "| 周期 | `S_MA35` Base (`N / ret20_2t`) | `S_MA35` × `F1(50/60)+MA35` (`N / ret20_2t`) | `S_MA35` × 非托底 (`N / ret20_2t`) | `SC_evo2` Base (`N / ret20_2t`) | `SC` × `Cascade>=2` 共振 (`N / ret20_2t`) | `SC` × `StrongCounter` 逆底 (`N / ret20_2t`) |",
        "|---|---|---|---|---|---|---|",
    ])
    for tf, pt in per_tf_table.items():
        md_lines.append(
            f"| `{tf}` | {pt['S35_Base']['n']} / {pt['S35_Base']['ret20_2t']:+.4f} "
            f"| {pt['S35_F1_5060_Mounted']['n']} / **{pt['S35_F1_5060_Mounted']['ret20_2t']:+.4f}** "
            f"| {pt['S35_F1_5060_IdleOrOpp']['n']} / {pt['S35_F1_5060_IdleOrOpp']['ret20_2t']:+.4f} "
            f"| {pt['SC_Base']['n']} / {pt['SC_Base']['ret20_2t']:+.4f} "
            f"| {pt['SC_CasF1_2Plus']['n']} / **{pt['SC_CasF1_2Plus']['ret20_2t']:+.4f}** "
            f"| {pt['SC_CasF1_StrongCounter']['n']} / {pt['SC_CasF1_StrongCounter']['ret20_2t']:+.4f} |"
        )

    md_lines.extend([
        "",
        f"- **沪金+沪银 (`KQ.i@SHFE.au`, `KQ.i@SHFE.ag`) 附加诊断**：`S_MA35` Base `{au_ag_diag['S35_Base']['n']}` 笔 (`{au_ag_diag['S35_Base']['ret20_2t']:+.4f}`) -> `F1(50/60)+MA35` `{au_ag_diag['S35_F1_Mounted']['n']}` 笔 (`{au_ag_diag['S35_F1_Mounted']['ret20_2t']:+.4f}`)；`SC_evo2` Base `{au_ag_diag['SC_Base']['n']}` 笔 (`{au_ag_diag['SC_Base']['ret20_2t']:+.4f}`) -> `Cascade>=2` `{au_ag_diag['SC_CasF1_2Plus']['n']}` 笔 (`{au_ag_diag['SC_CasF1_2Plus']['ret20_2t']:+.4f}`)。",
        "",
    ])

    md_text = "\n".join(md_lines)
    num_ok = _verify_report_numbers(md_text, result_obj)
    result_obj["report_num_verify"] = bool(num_ok)
    md_text += f"- **自动数字一致性核验**：`report_num_verify = {num_ok}`。\n"

    JSON_OUT.write_text(json.dumps(result_obj, ensure_ascii=False, indent=2), encoding="utf-8")
    MD_OUT.write_text(md_text, encoding="utf-8")

    manifest_obj = {
        "run_id": 244,
        "created_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "formula_entry": "quant_lib/regimes/twin_ma_floor_fsm/v1.py",
        "positive_samples": [
            "WIN:KQ.i@CZCE.SH:30m_s30m:2026-03-03_1045__2026-03-05_0900:long",
            "STR-V2-0015/S-0004#2026-11-05_2233__2321",
            "WIN:CFFEX.MO2612-C-6000:1m:2026-11-27_1009__1325:long",
            "WIN:KQ.i@GFEX.lc:60m_s60m:2025-10-16_1000__2025-10-23_1115:long",
            "STR-V2-0015/S-0454",
            "STR-V2-0015/S-0436",
            "STR-V2-0015/S-0688",
            "STR-V2-0015/S-0694",
            "STR-V2-0015/S-0696",
            "STR-V2-0015/S-0698",
            "STR-V2-0015/S-0700",
            "STR-V2-0015/S-0702",
            "STR-V2-0015/S-0705",
            "STR-V2-0015/S-0707",
            "STR-V2-0015/S-0709",
        ],
        "negative_samples": ["STR-V2-0015/pre_trend_chop_9boxes"],
        "judgments_jsonl": [],
        "review_queues": [],
        "gate1_summary": gate1,
    }
    MANIFEST_OUT.write_text(json.dumps(manifest_obj, ensure_ascii=False, indent=2), encoding="utf-8")

    print(json.dumps({
        "runtime_sec": elapsed,
        "p0_all_pass": p0["p0_all_pass"],
        "report_num_verify": num_ok,
        "reconcile_241": reconcile_241,
        "verdicts": verdicts,
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
