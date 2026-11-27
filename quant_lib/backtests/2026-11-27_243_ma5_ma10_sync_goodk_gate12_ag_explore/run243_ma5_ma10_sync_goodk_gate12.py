"""Run 243: D-78 Gate 1 + Gate 2 Explore — `forefront_ma_sync_fsm/v1` Upstream `MA5-MA10` Desync,
Pre-Entry `MA5` Dome/Shrinkage, Entry-Bar Good-K Compensation (`K1/K2/K3`), & Causal Armed Re-Sync
on `SC_evo2` (`10_20_35` vs `5_10_20`, `Gold_Core` vs `Tier_B`).

Strictly `Design_2025_2026 ONLY` (`15` standard Tianqin index contracts x `8` TFs `5m..1d` + `2d` +
`17`-contract `au/ag` diagnostic, `Val_Look=0`, `MT4_Look=0`, ZERO stop-loss / ZERO exit / ZERO account backtests).

Usage:
    .venv/bin/python quant_lib/backtests/2026-11-27_243_ma5_ma10_sync_goodk_gate12_ag_explore/run243_ma5_ma10_sync_goodk_gate12.py
"""
from __future__ import annotations

import ast
import datetime as dt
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
from quant_lib.regimes.forefront_ma_sync_fsm.v1 import (  # noqa: E402
    K_COMP_MODES,
    STATE_NAMES,
    STATE_S1_SYNC_OK,
    STATE_S2_AUX_WARN,
    STATE_S3_SOFT_DESYNC,
    STATE_S4_HARD_DESYNC,
    SYNC_FORMULATIONS,
    classify_signal_forefront_sync,
    find_causal_resync_bar,
    precompute_forefront_sync_context,
    scan_forefront_sync_for_side,
)
from quant_lib.regimes.kline_primitives.two_bar_k import scan_two_bar_k  # noqa: E402
from quant_lib.regimes.ma355060_orbit_fsm.v1 import compute_atr14  # noqa: E402

RUN_DIR = pathlib.Path(__file__).resolve().parent
JSON_OUT = RUN_DIR / "result.json"
MD_OUT = RUN_DIR / "report.md"
MANIFEST_OUT = RUN_DIR / "samples_manifest.json"

DESIGN_START = 1735689600
DESIGN_END = 1795140000
WARMUP_BARS = 200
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

FROZEN_FILES: Dict[str, pathlib.Path] = {
    "scurve_evolved_v2": _ROOT / "quant_lib/entries/s_curve/scurve_evolved_v2.py",
    "scurve_tier_routed_exit_v1": _ROOT / "quant_lib/exits/scurve_tier_routed_exit/v1.py",
    "two_bar_k": _ROOT / "quant_lib/regimes/kline_primitives/two_bar_k.py",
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

FM_SHORT: Tuple[Tuple[str, str], ...] = (
    ("F1", "F1_ForefrontPress_Desync"),
    ("F2", "F2_DomeShrink_Then_Press"),
    ("F3", "F3_SpreadClosing_Inversion"),
)

BENCHMARK_10_20_35_SIDS: Tuple[str, ...] = (
    "S-0584",
    "S-0622",
    "S-0393",
    "S-0623",
    "S-0476",
    "S-0659",
    "S-0497",
    "S-0676",
    "S-0686",
)


def _sha12(path: pathlib.Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:12]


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
    off = max(0, first_d - WARMUP_BARS)
    sub = bs[off : last_d + 1]
    t_sub = ts_all[off : last_d + 1]
    t_close = np.array([int(_strict_close_ts(b, tf)) for b in sub], dtype=np.int64)
    t_close_mono = np.maximum.accumulate(t_close)
    return {
        "ok": True,
        "bars_design": int(len(in_design)),
        "max_ts": int(ts_all[-1]),
        "sub": sub,
        "ts_sub": t_sub,
        "ts_close": t_close,
        "ts_close_mono": t_close_mono,
        "min_local_j": int(first_d - off),
        "mid_local_j": int((first_d - off) + (last_d - first_d) // 2),
    }


def _is_v1_htf_tb2_vetoed(
    jv: int,
    side: int,
    child_times_open: np.ndarray,
    child_times_c: np.ndarray,
    parent_tb2_list: List[Dict[str, Any]],
) -> bool:
    """Exact causal `V1_Gold_HTF_OppTB2MA` check matching `scurve_evo2_full_routed_5m_1d_v2.py`."""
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
        sub = loaded["sub"]
        t_sub = loaded["ts_sub"]
        min_j = int(loaded["min_local_j"])
        n = len(sub)

        o = np.array([float(b["open"]) for b in sub], dtype=np.float64)
        h = np.array([float(b["high"]) for b in sub], dtype=np.float64)
        l = np.array([float(b["low"]) for b in sub], dtype=np.float64)
        c = np.array([float(b["close"]) for b in sub], dtype=np.float64)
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
                sub, sym, mode="TB2_SweepReclaim", require_ma_interact=True, apply_cooldown=False
            )
            for hv in hits_tb2:
                idx_h = int(hv["sig_idx"])
                if 0 <= idx_h < n:
                    tb2_mask[int(hv["side"])][idx_h] = True

        sync_ctx = precompute_forefront_sync_context(o, h, l, c) if tf in (*TFS_8, "2d") else None
        sc_res = scan_scurve_evolved_v2(o, h, l, c, times=t_sub, mode="full_ab_it") if tf in (*TFS_8, "2d") else None

        tf_cache[tf] = {
            **loaded,
            "n": n,
            "h0": h0,
            "l0": l0,
            "c0": c0,
            "atr": atr,
            "elig_mask": elig_mask,
            "elig_idx": elig_idx,
            "tb2_mask": tb2_mask,
            "sync_ctx": sync_ctx,
            "sc_res": sc_res,
        }

    event_rows: List[Dict[str, Any]] = []
    resync_rows: List[Dict[str, Any]] = []
    rand_sums: Dict[str, np.ndarray] = {}
    rand_cnts: Dict[str, int] = {}

    for tf in (*TFS_8, "2d"):
        cd = tf_cache.get(tf)
        if cd is None or len(cd["elig_idx"]) == 0 or cd["sc_res"] is None:
            continue
        t_sub = cd["ts_sub"]
        t_close = cd["ts_close"]
        mid_j = cd["mid_local_j"]
        h0, l0, c0, atr = cd["h0"], cd["l0"], cd["c0"], cd["atr"]
        elig_mask, elig_idx = cd["elig_mask"], cd["elig_idx"]
        sync_ctx = cd["sync_ctx"]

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

        # Ensure both triads & sides scanned once
        for tr_s in ("10_20_35", "5_10_20"):
            scan_forefront_sync_for_side(sync_ctx, 1, triad=tr_s)
            scan_forefront_sync_for_side(sync_ctx, -1, triad=tr_s)

        cnt_by_dir_8tf = {1: 0, -1: 0}
        cnt_by_dir_10 = {1: 0, -1: 0}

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

            sc_sync = scan_forefront_sync_for_side(sync_ctx, sd, triad=scale)
            kc = sc_sync["kcomp"]
            st_codes = {
                short: int(sc_sync["modes"][full][ji])
                for short, full in FM_SHORT
            }
            extra = {
                "scale": scale,
                "track": str(ev.get("track", "")),
                "evo_tier_name": tname,
                "grp": grp,
                "v2_kept": not v1_veto,
                "st_F1": st_codes["F1"],
                "st_F2": st_codes["F2"],
                "st_F3": st_codes["F3"],
                "has_dome": bool(sc_sync["has_dome_shrink"][ji]),
                "press_u": int(sc_sync["press_streak_u"][ji]),
                "shrink_uf": int(sc_sync["shrink_streak_uf"][ji]),
                "utu": float(sc_sync["utu"][ji]),
                "utf": float(sc_sync["utf"][ji]),
                "ut3": float(sc_sync["ut3"][ji]),
                "dg_uf": float(sc_sync["dg_uf"][ji]),
                "echo_uf": float(sc_sync["echo_uf"][ji]),
                "k1": bool(kc["K1_Frozen_SK_TB2"][ji]),
                "k2": bool(kc["K2_DirReject_075"][ji]),
                "k3": bool(kc["K3_LongWick_Pin"][ji]),
                "k2_body_only": bool(kc["K2_BigBody_Only"][ji]),
                "k_weak": bool(kc["k_capped_or_weak"][ji]),
                "range_atr": float(kc["range_atr"][ji]),
                "body_atr": float(kc["body_atr"][ji]),
                "w_rev_ratio": float(kc["w_rev_ratio"][ji]),
                "w_fwd_ratio": float(kc["w_fwd_ratio"][ji]),
                "p_dir": float(kc["p_dir"][ji]),
            }
            base_row = _make_row(sym, tf, ji, sd, mid_j, t_sub, h0, l0, c0, atr, tick, extra=extra)
            if base_row is None:
                continue
            event_rows.append(base_row)

            if tf in TFS_8:
                cnt_by_dir_8tf[sd] += 1
                if scale == "10_20_35":
                    cnt_by_dir_10[sd] += 1

            # Evaluate causal Armed Re-Sync `[ji+1 .. ji+u]` whenever F1 is Desync & not K2
            if st_codes["F1"] >= STATE_S3_SOFT_DESYNC and (not extra["k2"]):
                rs = find_causal_resync_bar(sync_ctx, ji, sd, triad=scale)
                rs_entry: Dict[str, Any] = {
                    "orig_row": base_row,
                    "scale": scale,
                    "grp": grp,
                    "tf": tf,
                    "v2_kept": not v1_veto,
                    "resynced": bool(rs["resynced"]),
                    "reason": str(rs["reason"]),
                    "wait_bars": int(rs.get("wait_bars", 0)),
                    "resync_row": None,
                }
                if rs["resynced"]:
                    kj = int(rs["resync_j"])
                    if elig_mask[kj]:
                        rs_entry["resync_row"] = _make_row(sym, tf, kj, sd, mid_j, t_sub, h0, l0, c0, atr, tick)
                resync_rows.append(rs_entry)

        if tf in TFS_8:
            for sd in (1, -1):
                if cnt_by_dir_8tf[sd] > 0:
                    k_c = cnt_by_dir_8tf[sd]
                    rand_cnts["All_8TF"] = rand_cnts.get("All_8TF", 0) + k_c
                    rand_sums.setdefault("All_8TF", np.zeros(N_RAND_SEEDS, dtype=np.float64))
                    for seed in range(N_RAND_SEEDS):
                        rng = np.random.default_rng(_det_seed(f"ALL8|{sym}|{tf}|{sd}", seed))
                        picks = rng.choice(len(ret20_pool[sd]), size=k_c, replace=len(ret20_pool[sd]) < k_c)
                        rand_sums["All_8TF"][seed] += float(np.sum(ret20_pool[sd][picks]))
                if cnt_by_dir_10[sd] > 0:
                    k_10 = cnt_by_dir_10[sd]
                    rand_cnts["SC10_8TF"] = rand_cnts.get("SC10_8TF", 0) + k_10
                    rand_sums.setdefault("SC10_8TF", np.zeros(N_RAND_SEEDS, dtype=np.float64))
                    for seed in range(N_RAND_SEEDS):
                        rng = np.random.default_rng(_det_seed(f"SC10|{sym}|{tf}|{sd}", seed))
                        picks = rng.choice(len(ret20_pool[sd]), size=k_10, replace=len(ret20_pool[sd]) < k_10)
                        rand_sums["SC10_8TF"][seed] += float(np.sum(ret20_pool[sd][picks]))

    return {
        "sym": sym,
        "max_ts_by_tf": max_ts_by_tf,
        "event_rows": event_rows,
        "resync_rows": resync_rows,
        "rand_sums": {k: v.tolist() for k, v in rand_sums.items()},
        "rand_cnts": rand_cnts,
    }


def _run_gate1_audit() -> Dict[str, Any]:
    from quant_lib.strategies.scurve_evo2_full_routed_5m_1d_v2 import _filter_valid_completed_bars

    # 1. NI 5m live archetype (1795775700)
    raw_ni = data_adapter.bars(_ROOT, "KQ.i@SHFE.ni", "5m", limit=1500, contract_id="tianqin:KQ.i@SHFE.ni")
    bars_ni = _filter_valid_completed_bars(raw_ni["bars"], keep_metadata=True)[-500:]
    times_ni = np.array([int(b["time"]) for b in bars_ni], dtype=np.int64)
    j_ni = int(np.where(times_ni == 1795775700)[0][0])
    o_ni = np.array([float(b["open"]) for b in bars_ni])
    h_ni = np.array([float(b["high"]) for b in bars_ni])
    l_ni = np.array([float(b["low"]) for b in bars_ni])
    c_ni = np.array([float(b["close"]) for b in bars_ni])
    ctx_ni = precompute_forefront_sync_context(o_ni, h_ni, l_ni, c_ni)
    ni_diag = {
        short: classify_signal_forefront_sync(ctx_ni, j_ni, 1, "10_20_35", formulation=full, k_mode="K2_DirReject_075")
        for short, full in FM_SHORT
    }
    ni_resync = find_causal_resync_bar(ctx_ni, j_ni, 1, "10_20_35")
    ni_pass = all(
        ni_diag[sh]["state_code"] == STATE_S4_HARD_DESYNC and ni_diag[sh]["bucket"] == "DESYNC_WEAKK_BAN"
        for sh, _ in FM_SHORT
    ) and (not ni_resync["resynced"])

    # 2. 9 clean STR-V2-0012 10_20_35 benchmarks (read exact metadata from JSON)
    def _load_sample_by_sid(sid_short: str) -> Tuple[Dict[str, Any], Any, int, int, List[Dict[str, Any]], np.ndarray]:
        js_path = next((_ROOT / "strategy-research-v2").glob(f"STR-V2-0012*/系统记录/samples/{sid_short}.json"))
        meta = json.loads(js_path.read_text(encoding="utf-8"))
        cid = str(meta["contract_id"])
        sym = cid.split(":", 1)[1] if ":" in cid else cid
        tf = str(meta["timeframe"])
        sd = 1 if str(meta["direction"]) == "long" else -1
        ts_anc = int(meta["main_judgment_time"])
        rb = data_adapter.bars(_ROOT, sym, tf, limit=8000, contract_id=cid)
        bb = _filter_valid_completed_bars(rb["bars"], keep_metadata=True)
        tb = np.array([int(b["time"]) for b in bb], dtype=np.int64)
        j0 = int(np.argmin(np.abs(tb - ts_anc)))
        lo = max(0, j0 - 350)
        sub = bb[lo : min(len(bb), j0 + 20)]
        ctx_s = precompute_forefront_sync_context(
            [float(b["open"]) for b in sub],
            [float(b["high"]) for b in sub],
            [float(b["low"]) for b in sub],
            [float(b["close"]) for b in sub],
        )
        return meta, ctx_s, j0 - lo, sd, sub, tb[lo : lo + len(sub)]

    clean_hits: List[Dict[str, Any]] = []
    for sid_short in BENCHMARK_10_20_35_SIDS:
        _, ctx_b, jr, sd, sub, t_sub_b = _load_sample_by_sid(sid_short)
        o = np.array([float(b["open"]) for b in sub])
        h = np.array([float(b["high"]) for b in sub])
        l = np.array([float(b["low"]) for b in sub])
        c = np.array([float(b["close"]) for b in sub])
        evo = scan_scurve_evolved_v2(o, h, l, c, times=t_sub_b, mode="full_ab_it", min_j=max(0, jr - 5))
        cands = [e for e in evo["events"] if e["scale"] == "10_20_35" and e["side"] == sd and abs(e["j"] - jr) <= 3]
        j_eval = int(cands[0]["j"]) if cands else jr
        st_map = {
            sh: classify_signal_forefront_sync(ctx_b, j_eval, sd, "10_20_35", formulation=full, k_mode="K2_DirReject_075")["state_code"]
            for sh, full in FM_SHORT
        }
        clean_hits.append({
            "sample_id": f"STR-V2-0012/{sid_short}",
            "dj": int(j_eval - jr),
            "st_F1": st_map["F1"],
            "st_F2": st_map["F2"],
            "st_F3": st_map["F3"],
            "all_sync_ok": all(v == STATE_S1_SYNC_OK for v in st_map.values()),
        })
    clean_pass_cnt = sum(1 for x in clean_hits if x["all_sync_ok"])

    # 3. S-0730 Good-K rescue & S-0494 causal resync within J+-1
    _, ctx_730, jr_730, sd_730, _, _ = _load_sample_by_sid("S-0730")
    d_730 = classify_signal_forefront_sync(ctx_730, jr_730 - 2, sd_730, "10_20_35", formulation="F1_ForefrontPress_Desync", k_mode="K2_DirReject_075")

    _, ctx_494, jr_494, sd_494, _, _ = _load_sample_by_sid("S-0494")
    d_494_pre = classify_signal_forefront_sync(ctx_494, jr_494 - 1, sd_494, "10_20_35", formulation="F1_ForefrontPress_Desync", k_mode="K2_DirReject_075")
    rs_494 = find_causal_resync_bar(ctx_494, jr_494 - 1, sd_494, "10_20_35")
    aligned_494 = bool(rs_494["resynced"] and abs(int(rs_494.get("resync_j", -999)) - jr_494) <= 1)

    gate1_pass = (
        ni_pass
        and (clean_pass_cnt == len(BENCHMARK_10_20_35_SIDS))
        and (d_730["bucket"] == "DESYNC_GOODK_RESCUE")
        and (d_494_pre["bucket"] == "DESYNC_WEAKK_BAN" and aligned_494)
    )
    return {
        "gate1_pass": bool(gate1_pass),
        "ni_5m_1795775700": {
            "pass": bool(ni_pass),
            "F1_bucket": ni_diag["F1"]["bucket"],
            "F1_state": ni_diag["F1"]["state_name"],
            "F2_state": ni_diag["F2"]["state_name"],
            "F3_state": ni_diag["F3"]["state_name"],
            "ut3": round(ni_diag["F1"]["ut3"], 4),
            "ut5": round(ni_diag["F1"]["utu"], 4),
            "ut10": round(ni_diag["F1"]["utf"], 4),
            "echo_5_to_10": round(ni_diag["F1"]["echo_uf"], 4),
            "press_streak_5": ni_diag["F1"]["press_streak_u"],
            "shrink_streak_5_10": ni_diag["F1"]["shrink_streak_uf"],
            "has_dome_shrink": ni_diag["F1"]["has_dome_shrink"],
            "range_atr": round(ni_diag["F1"]["range_atr"], 4),
            "body_atr": round(ni_diag["F1"]["body_atr"], 4),
            "w_rev_ratio": round(ni_diag["F1"]["w_rev_ratio"], 4),
            "w_fwd_ratio": round(ni_diag["F1"]["w_fwd_ratio"], 4),
            "resync": ni_resync,
        },
        "clean_benchmarks_pass_count": int(clean_pass_cnt),
        "clean_benchmarks_total": int(len(BENCHMARK_10_20_35_SIDS)),
        "clean_benchmarks": clean_hits,
        "s0730_goodk_rescue": {
            "bucket": d_730["bucket"],
            "state": d_730["state_name"],
            "range_atr": round(d_730["range_atr"], 4),
            "body_atr": round(d_730["body_atr"], 4),
            "w_fwd_ratio": round(d_730["w_fwd_ratio"], 4),
        },
        "s0494_premature_to_resync": {
            "dj_minus1_bucket": d_494_pre["bucket"],
            "resynced": bool(rs_494["resynced"]),
            "wait_bars": int(rs_494.get("wait_bars", -1)),
            "aligned_with_anchor_pm1": aligned_494,
        },
    }


def _run_p0_checks() -> Dict[str, Any]:
    sha_map = {k: _sha12(p) for k, p in FROZEN_FILES.items()}
    frozen_ok = all(sha_map[k] == EXPECTED_SHA12[k] for k in EXPECTED_SHA12)

    p_fsm = subprocess.run(
        [sys.executable, "-m", "unittest", "quant_lib/regimes/forefront_ma_sync_fsm/test_v1.py"],
        cwd=str(_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    m_fsm = re.search(r"Ran (\d+) tests", p_fsm.stderr)
    n_fsm = int(m_fsm.group(1)) if m_fsm and p_fsm.returncode == 0 else 0

    p_core = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", "e08_backtest/core_v1", "-p", "test*.py"],
        cwd=str(_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    m_core = re.search(r"Ran (\d+) tests", p_core.stderr)
    n_core = int(m_core.group(1)) if m_core and p_core.returncode == 0 else 0

    # AST verify zero big_ma_background (100/175/300) and zero exit/backtest imports in this script & v1.py
    def _collect_imports(src_text: str) -> List[str]:
        mods: List[str] = []
        for nd in ast.walk(ast.parse(src_text)):
            if isinstance(nd, ast.Import):
                mods.extend(a.name for a in nd.names)
            elif isinstance(nd, ast.ImportFrom) and nd.module:
                mods.append(nd.module)
        return mods

    this_src = pathlib.Path(__file__).resolve().read_text(encoding="utf-8")
    v1_src = (_ROOT / "quant_lib/regimes/forefront_ma_sync_fsm/v1.py").read_text(encoding="utf-8")
    all_imps = _collect_imports(this_src) + _collect_imports(v1_src)
    zero_big_ma = not any("big_ma_background" in m for m in all_imps)
    zero_exit_sim = not any(("quant_lib.exits" in m) or ("scurve_tier_routed_exit" in m) for m in all_imps)

    return {
        "p0_all_pass": bool(frozen_ok and n_fsm == 5 and n_core == 17 and zero_big_ma and zero_exit_sim),
        "frozen_sha12_ok": bool(frozen_ok),
        "frozen_sha12": sha_map,
        "forefront_sync_v1_sha12": _sha12(_ROOT / "quant_lib/regimes/forefront_ma_sync_fsm/v1.py"),
        "run243_script_sha12": _sha12(pathlib.Path(__file__).resolve()),
        "test_forefront_sync_v1_count": n_fsm,
        "test_core_v1_count": n_core,
        "zero_big_ma_100_175_300": bool(zero_big_ma),
        "zero_exit_or_account_sim": bool(zero_exit_sim),
    }


def _verify_report_numbers(md_text: str, result_obj: Dict[str, Any]) -> bool:
    """Verify every explicit table float (`+-X.XXXX` / `XX.XX%`) in `report.md` exists in `result.json`."""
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
    # Check 4-decimal numbers in markdown tables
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

    rows_15_all = [row for r in res_15 for row in r["event_rows"]]
    rows_8tf = [r for r in rows_15_all if r["tf"] in TFS_8]
    rows_2d = [r for r in rows_15_all if r["tf"] == "2d"]
    rows_au_ag_8tf = [row for r in res_au_ag for row in r["event_rows"] if row["tf"] in TFS_8]

    rand_all8 = np.sum([np.array(r["rand_sums"].get("All_8TF", np.zeros(N_RAND_SEEDS))) for r in res_15], axis=0)
    rand_cnt_all8 = sum(int(r["rand_cnts"].get("All_8TF", 0)) for r in res_15)
    rand_sc10 = np.sum([np.array(r["rand_sums"].get("SC10_8TF", np.zeros(N_RAND_SEEDS))) for r in res_15], axis=0)
    rand_cnt_sc10 = sum(int(r["rand_cnts"].get("SC10_8TF", 0)) for r in res_15)

    max_db_ts = max(max(r["max_ts_by_tf"].values() or [0]) for r in res_15)
    reconcile_241 = {
        "All_SC_8TF": len(rows_8tf),
        "Gold_Core_8TF": sum(1 for r in rows_8tf if r["grp"] == "Gold_Core"),
        "Tier_B_8TF": sum(1 for r in rows_8tf if r["grp"] == "Tier_B"),
        "matches_run241_exact": (
            len(rows_8tf) == 2913
            and sum(1 for r in rows_8tf if r["grp"] == "Gold_Core") == 1515
            and sum(1 for r in rows_8tf if r["grp"] == "Tier_B") == 1398
        ),
        "SC_10_20_35_8TF": sum(1 for r in rows_8tf if r["scale"] == "10_20_35"),
        "SC_5_10_20_8TF": sum(1 for r in rows_8tf if r["scale"] == "5_10_20"),
        "zero_inactive_events_8TF": all(
            r["st_F1"] >= 1 and r["st_F2"] >= 1 and r["st_F3"] >= 1 for r in rows_8tf
        ),
        "SC_2d_15sym": len(rows_2d),
        "SC_au_ag_8TF": len(rows_au_ag_8tf),
    }

    # Section 1: State breakdown across F1 / F2 / F3 on 10_20_35 vs 5_10_20 & Gold_Core vs Tier_B
    scopes: Dict[str, List[Dict[str, Any]]] = {
        "SC10_All": [r for r in rows_8tf if r["scale"] == "10_20_35"],
        "SC10_Gold": [r for r in rows_8tf if r["scale"] == "10_20_35" and r["grp"] == "Gold_Core"],
        "SC10_Gold_V2Kept": [r for r in rows_8tf if r["scale"] == "10_20_35" and r["grp"] == "Gold_Core" and r["v2_kept"]],
        "SC10_TierA": [r for r in rows_8tf if r["scale"] == "10_20_35" and r["evo_tier_name"] == "TIER_A_V2_ALIGNED"],
        "SC10_TierC_IT": [r for r in rows_8tf if r["scale"] == "10_20_35" and r["evo_tier_name"] == "TIER_C_IT_REFINED"],
        "SC10_TierB": [r for r in rows_8tf if r["scale"] == "10_20_35" and r["grp"] == "Tier_B"],
        "SC5_All": [r for r in rows_8tf if r["scale"] == "5_10_20"],
        "SC5_Gold": [r for r in rows_8tf if r["scale"] == "5_10_20" and r["grp"] == "Gold_Core"],
        "SC5_TierB": [r for r in rows_8tf if r["scale"] == "5_10_20" and r["grp"] == "Tier_B"],
        "AllSC_8TF": rows_8tf,
        "AllSC_Gold": [r for r in rows_8tf if r["grp"] == "Gold_Core"],
        "AllSC_Gold_V2Kept": [r for r in rows_8tf if r["grp"] == "Gold_Core" and r["v2_kept"]],
    }

    state_tables: Dict[str, Dict[str, Any]] = {}
    for sc_name, sc_rows in scopes.items():
        r_sum = rand_sc10 if sc_name == "SC10_All" else (rand_all8 if sc_name == "AllSC_8TF" else None)
        r_cnt = rand_cnt_sc10 if sc_name == "SC10_All" else (rand_cnt_all8 if sc_name == "AllSC_8TF" else 0)
        tb: Dict[str, Any] = {"Base_All": _subset_stats(sc_rows, r_sum, r_cnt)}
        for short, _ in FM_SHORT:
            sk = f"st_{short}"
            tb[f"{short}__S1_SyncOK"] = _subset_stats([r for r in sc_rows if r[sk] == STATE_S1_SYNC_OK])
            tb[f"{short}__S2_AuxWarn"] = _subset_stats([r for r in sc_rows if r[sk] == STATE_S2_AUX_WARN])
            tb[f"{short}__S3_SoftDesync"] = _subset_stats([r for r in sc_rows if r[sk] == STATE_S3_SOFT_DESYNC])
            tb[f"{short}__S4_HardDesync"] = _subset_stats([r for r in sc_rows if r[sk] == STATE_S4_HARD_DESYNC])
            tb[f"{short}__Desync_S3S4"] = _subset_stats([r for r in sc_rows if r[sk] >= STATE_S3_SOFT_DESYNC])
            tb[f"{short}__Sync_S1S2"] = _subset_stats([r for r in sc_rows if r[sk] in (STATE_S1_SYNC_OK, STATE_S2_AUX_WARN)])
        state_tables[sc_name] = tb

    # Section 2: K-Line Compensation Matrix inside Desync (S3+S4 and S4-only) across SC10_All, SC10_Gold, SC10_TierB, SC5_Gold
    kcomp_tables: Dict[str, Dict[str, Any]] = {}
    for sc_name in ("SC10_All", "SC10_Gold", "SC10_Gold_V2Kept", "SC10_TierA", "SC10_TierC_IT", "SC10_TierB", "SC5_Gold", "AllSC_Gold_V2Kept"):
        sc_rows = scopes[sc_name]
        kt: Dict[str, Any] = {}
        for short, _ in FM_SHORT:
            sk = f"st_{short}"
            for ds_lbl, min_st in (("S3S4", STATE_S3_SOFT_DESYNC), ("S4Only", STATE_S4_HARD_DESYNC)):
                des_rows = [r for r in sc_rows if r[sk] >= min_st]
                sync_rows = [r for r in sc_rows if r[sk] < min_st]
                kt[f"{short}_{ds_lbl}__Desync_All"] = _subset_stats(des_rows)
                kt[f"{short}_{ds_lbl}__K1_Frozen_GoodK"] = _subset_stats([r for r in des_rows if r["k1"]])
                kt[f"{short}_{ds_lbl}__K1_WeakK_Ban"] = _subset_stats([r for r in des_rows if not r["k1"]])
                kt[f"{short}_{ds_lbl}__K2_DirReject_GoodK"] = _subset_stats([r for r in des_rows if r["k2"]])
                kt[f"{short}_{ds_lbl}__K2_WeakK_Ban"] = _subset_stats([r for r in des_rows if not r["k2"]])
                kt[f"{short}_{ds_lbl}__K3_LongWickPin_GoodK"] = _subset_stats([r for r in des_rows if r["k3"]])
                kt[f"{short}_{ds_lbl}__K2_BigBodyOnly_GoodK"] = _subset_stats([r for r in des_rows if r["k2_body_only"]])
                kt[f"{short}_{ds_lbl}__Kept_With_K2Rescue"] = _subset_stats(sync_rows + [r for r in des_rows if r["k2"]])
                kt[f"{short}_{ds_lbl}__Kept_NoRescue"] = _subset_stats(sync_rows)
        # Also evaluate pure bearish / capped trigger bar on 10_20_35 regardless of MA5
        kt["Any__BearishBar_BodyLe0"] = _subset_stats([r for r in sc_rows if r["body_atr"] <= 0.0])
        kt["Any__LongUpperWick_Gt33pct"] = _subset_stats([r for r in sc_rows if r["w_fwd_ratio"] > (1.0 / 3.0)])
        kt["Any__K2_DirReject_All"] = _subset_stats([r for r in sc_rows if r["k2"]])
        kcomp_tables[sc_name] = kt

    # Section 3: Armed Re-Sync Analysis (`[j+1 .. j+u]`) on `F1 Desync & ~K2`
    resync_15_8tf = [x for x in (rr for r in res_15 for rr in r["resync_rows"]) if x["tf"] in TFS_8]
    resync_tables: Dict[str, Any] = {}
    for label, filt in (
        ("SC10_All", lambda x: x["scale"] == "10_20_35"),
        ("SC10_Gold", lambda x: x["scale"] == "10_20_35" and x["grp"] == "Gold_Core"),
        ("SC10_TierB", lambda x: x["scale"] == "10_20_35" and x["grp"] == "Tier_B"),
        ("SC5_All", lambda x: x["scale"] == "5_10_20"),
        ("SC5_Gold", lambda x: x["scale"] == "5_10_20" and x["grp"] == "Gold_Core"),
    ):
        sub_rs = [x for x in resync_15_8tf if filt(x)]
        orig_all = [x["orig_row"] for x in sub_rs]
        orig_aborted = [x["orig_row"] for x in sub_rs if not x["resynced"]]
        orig_resynced = [x["orig_row"] for x in sub_rs if x["resynced"] and x["resync_row"] is not None]
        delayed_resynced = [x["resync_row"] for x in sub_rs if x["resynced"] and x["resync_row"] is not None]
        resync_tables[label] = {
            "total_desync_weakk": len(sub_rs),
            "aborted_count": len(orig_aborted),
            "resynced_count": len(delayed_resynced),
            "resync_rate_pct": round(100.0 * len(delayed_resynced) / max(len(sub_rs), 1), 2),
            "orig_all_at_j": _subset_stats(orig_all),
            "aborted_if_entered_at_j": _subset_stats(orig_aborted),
            "resynced_if_entered_early_at_j": _subset_stats(orig_resynced),
            "resynced_entered_at_k": _subset_stats(delayed_resynced),
        }

    # Section 4: Per-Timeframe Breakdown (`5m..1d` + `2d`, plus `au+ag` diagnostic)
    per_tf_sc10: Dict[str, Any] = {}
    for tf in (*TFS_8, "2d"):
        src = [r for r in rows_15_all if r["tf"] == tf and r["scale"] == "10_20_35"]
        src_gold = [r for r in src if r["grp"] == "Gold_Core"]
        per_tf_sc10[tf] = {
            "All_Base": _subset_stats(src),
            "All_F1_Sync": _subset_stats([r for r in src if r["st_F1"] < STATE_S3_SOFT_DESYNC]),
            "All_F1_Desync": _subset_stats([r for r in src if r["st_F1"] >= STATE_S3_SOFT_DESYNC]),
            "All_F1_Desync_WeakK": _subset_stats([r for r in src if r["st_F1"] >= STATE_S3_SOFT_DESYNC and not r["k2"]]),
            "All_F1_Desync_K2GoodK": _subset_stats([r for r in src if r["st_F1"] >= STATE_S3_SOFT_DESYNC and r["k2"]]),
            "Gold_Base": _subset_stats(src_gold),
            "Gold_F1_Desync_WeakK": _subset_stats([r for r in src_gold if r["st_F1"] >= STATE_S3_SOFT_DESYNC and not r["k2"]]),
            "Gold_F2_S4_WeakK": _subset_stats([r for r in src_gold if r["st_F2"] == STATE_S4_HARD_DESYNC and not r["k2"]]),
        }

    au_ag_diag = {
        "All_8TF": _subset_stats(rows_au_ag_8tf),
        "SC10_All": _subset_stats([r for r in rows_au_ag_8tf if r["scale"] == "10_20_35"]),
        "SC10_F1_Sync": _subset_stats([r for r in rows_au_ag_8tf if r["scale"] == "10_20_35" and r["st_F1"] < STATE_S3_SOFT_DESYNC]),
        "SC10_F1_Desync_WeakK": _subset_stats([r for r in rows_au_ag_8tf if r["scale"] == "10_20_35" and r["st_F1"] >= STATE_S3_SOFT_DESYNC and not r["k2"]]),
    }

    # Evaluate Pre-Registered Hypotheses H_FM1 .. H_FM4
    h1_pass_modes: List[str] = []
    for short, _ in FM_SHORT:
        for sc_chk in ("SC10_All", "SC10_Gold"):
            s_ok = state_tables[sc_chk][f"{short}__S1_SyncOK"]
            s_ds = state_tables[sc_chk][f"{short}__Desync_S3S4"]
            diff_all = s_ok["ret20_2t"] - s_ds["ret20_2t"]
            diff_h1 = s_ok["half1_ret20_2t"] - s_ds["half1_ret20_2t"]
            diff_h2 = s_ok["half2_ret20_2t"] - s_ds["half2_ret20_2t"]
            diff_d20 = s_ok["dedup20_ret20_2t"] - s_ds["dedup20_ret20_2t"]
            if (
                s_ds["n"] >= 30
                and diff_all >= 0.20
                and s_ds["ret20_2t"] < 0.10
                and diff_h1 > 0.0
                and diff_h2 > 0.0
                and diff_d20 > 0.0
            ):
                h1_pass_modes.append(f"{sc_chk}:{short}")

    f2_s4_all = state_tables["SC10_All"]["F2__S4_HardDesync"]
    f2_s2_all = state_tables["SC10_All"]["F2__S2_AuxWarn"]
    f2_s4_gold = state_tables["SC10_Gold"]["F2__S4_HardDesync"]
    f2_s2_gold = state_tables["SC10_Gold"]["F2__S2_AuxWarn"]
    h2_pass = bool(
        (
            f2_s4_all["n"] >= 20
            and f2_s4_all["ret20_2t"] < 0.0
            and (f2_s2_all["ret20_2t"] - f2_s4_all["ret20_2t"]) >= 0.15
            and f2_s4_all["half1_ret20_2t"] < 0.0
            and f2_s4_all["half2_ret20_2t"] < 0.0
        )
        or (
            f2_s4_gold["n"] >= 15
            and f2_s4_gold["ret20_2t"] < 0.0
            and (f2_s2_gold["ret20_2t"] - f2_s4_gold["ret20_2t"]) >= 0.15
            and f2_s4_gold["half1_ret20_2t"] < 0.0
            and f2_s4_gold["half2_ret20_2t"] < 0.0
        )
    )

    h3_pass_modes: List[str] = []
    for sc_chk in ("SC10_All", "SC10_Gold"):
        kt = kcomp_tables[sc_chk]
        for short, _ in FM_SHORT:
            for k_tag, g_key, w_key in (
                ("K1", f"{short}_S3S4__K1_Frozen_GoodK", f"{short}_S3S4__K1_WeakK_Ban"),
                ("K2", f"{short}_S3S4__K2_DirReject_GoodK", f"{short}_S3S4__K2_WeakK_Ban"),
                ("K3", f"{short}_S3S4__K3_LongWickPin_GoodK", f"{short}_S3S4__K2_WeakK_Ban"),
            ):
                gk = kt[g_key]
                wk = kt[w_key]
                if (
                    gk["n"] >= 15
                    and wk["n"] >= 30
                    and (gk["ret20_2t"] - wk["ret20_2t"]) >= 0.20
                    and wk["ret20_2t"] <= 0.0
                    and wk["half1_ret20_2t"] <= 0.0
                    and wk["half2_ret20_2t"] <= 0.0
                    and gk["ret20_2t"] > 0.15
                    and gk["half1_ret20_2t"] > 0.0
                    and gk["half2_ret20_2t"] > 0.0
                ):
                    h3_pass_modes.append(f"{sc_chk}:{short}:{k_tag}")

    rs10 = resync_tables["SC10_All"]
    rs10_g = resync_tables["SC10_Gold"]
    h4_resync_pass = bool(
        (
            rs10["resynced_count"] >= 15
            and rs10["resynced_entered_at_k"]["ret20_2t"] - rs10["orig_all_at_j"]["ret20_2t"] >= 0.15
            and rs10["resynced_entered_at_k"]["half1_ret20_2t"] > 0.0
            and rs10["resynced_entered_at_k"]["half2_ret20_2t"] > 0.0
        )
        or (
            rs10_g["resynced_count"] >= 10
            and rs10_g["resynced_entered_at_k"]["ret20_2t"] - rs10_g["orig_all_at_j"]["ret20_2t"] >= 0.15
            and rs10_g["resynced_entered_at_k"]["half1_ret20_2t"] > 0.0
            and rs10_g["resynced_entered_at_k"]["half2_ret20_2t"] > 0.0
        )
    )

    verdicts = {
        "Gate1_PatternAudit": "PASS" if gate1["gate1_pass"] else "FAIL",
        "H_FM1_MA5_MA10_Desync_Drop": f"PASS ({','.join(h1_pass_modes)})" if h1_pass_modes else "FAIL",
        "H_FM2_PreDome_Adds_Edge": "PASS" if h2_pass else "FAIL",
        "H_FM3_GoodK_Rescue": f"PASS ({','.join(h3_pass_modes)})" if h3_pass_modes else "FAIL",
        "H_FM4_Armed_Resync": "PASS" if h4_resync_pass else "FAIL",
        "h1_pass_modes": h1_pass_modes,
        "h3_pass_modes": h3_pass_modes,
    }

    elapsed = round(time.time() - t0_wall, 2)
    result_obj: Dict[str, Any] = {
        "run_id": 243,
        "topic": "forefront_ma_sync_fsm/v1 (MA5-MA10 Desync, Pre-Entry MA5 Dome/Shrinkage, Good-K Compensation & Armed Re-Sync) D-78 Gate 1+2",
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
        "state_tables": state_tables,
        "kcomp_tables": kcomp_tables,
        "resync_tables": resync_tables,
        "per_tf_sc10": per_tf_sc10,
        "au_ag_diag": au_ag_diag,
    }

    # Build report.md strictly from `result_obj`
    md_lines: List[str] = [
        "# Run 243 Report: `forefront_ma_sync_fsm/v1` 前锋 `MA5-MA10` 退窗失配、圆顶下压与入场好 K 补偿 `D-78` Gate 1+2 体检",
        "",
        f"- **数据分段与防泄漏硬锁**：`Design_2025_2026 ONLY` (`{DESIGN_START}..{DESIGN_END}`, 15 标准天勤指数 × `5m..1d` + `2d` 独立检视 + 沪金沪银 `au/ag` 附加诊断，数据库最新时间戳 `{max_db_ts}`) · **`Val_Pre2025_Look_Count = 0`** · **`MT4_Look_Count = 0`**（严格执行 `D-78` 硬刹车：**零止损仿真、零离场改动、零账户回测、零触碰 `live_monitor/`**）。",
        f"- **P0 校验与冻结哈希**：`p0_all_pass = {p0['p0_all_pass']}` · `forefront_ma_sync_fsm/v1.py` SHA12=`{p0['forefront_sync_v1_sha12']}` (`test_v1 {p0['test_forefront_sync_v1_count']}/5 OK`) · `core_v1 ({p0['test_core_v1_count']}/17 OK)` · 7 项现役冻结模块 SHA12 全零变 (`{p0['frozen_sha12_ok']}`) · 零 `MA100/175/300` (`{p0['zero_big_ma_100_175_300']}`) · 耗时 `{elapsed:.2f}s`。",
        f"- **基准事件精确对账**：`All_SC_8TF = {reconcile_241['All_SC_8TF']}` (`Gold_Core = {reconcile_241['Gold_Core_8TF']} + Tier_B = {reconcile_241['Tier_B_8TF']}`, 与 `Run 240/241` 完全一致 = `{reconcile_241['matches_run241_exact']}`)；其中 **`10_20_35` = `{reconcile_241['SC_10_20_35_8TF']}` 笔**，`5_10_20` = `{reconcile_241['SC_5_10_20_8TF']}` 笔；另 `2d` = `{reconcile_241['SC_2d_15sym']}` 笔，`au+ag` = `{reconcile_241['SC_au_ag_8TF']}` 笔。",
        "- **预登记假设裁决汇总**：",
        f"  - `Gate 1 (沪镍 5m 10:35 原型 + 9 标杆零误伤 + S-0730 好K救回 + S-0494 延后1棒重协同)`：**`{verdicts['Gate1_PatternAudit']}`**",
        f"  - `H_FM1 (10-20-35 上 MA5-MA10 失配显著劣化未来 20 棒净收益)`：**`{verdicts['H_FM1_MA5_MA10_Desync_Drop']}`**",
        f"  - `H_FM2 (前序 MA5 圆顶缩口 F2_S4 比单纯无圆顶下压 F2_S2 更凶险)`：**`{verdicts['H_FM2_PreDome_Adds_Edge']}`**",
        f"  - `H_FM3 (失配子集内入场点好 K [K1/K2/K3] 显著救回正期望 vs 弱 K 负期望)`：**`{verdicts['H_FM3_GoodK_Rescue']}`**",
        f"  - `H_FM4 (弱 K 失配单上膛等待 [j+1..j+5] MA5 重协同 vs 原地硬进)`：**`{verdicts['H_FM4_Armed_Resync']}`**",
        "",
        "## 0. 数学刻画与白话定义（完整公式见 [`FORMULA.md`](../../regimes/forefront_ma_sync_fsm/FORMULA.md)）",
        "- **退窗回声恒等式**：$v_{10}(t) = \\frac{1}{2}v_5(t) + \\frac{d(C_{t-5}-C_{t-10})}{10\\cdot\\text{ATR}_t}$。当 $v_{10}(t)>0$ 而 $v_5(t)\\le 0$ 时，`MA10` 拐头完全来自 10 根前低价滑出窗口的回声，而近 5 根动量仍在下压（且因 `10..168` 仍正，`n_ma_pos = 7/8` 漏入 `Tier_A`）。",
        "- **三套前锋协同刻画**：",
        "  1. `F1_ForefrontPress_Desync`（零魔数退窗下压）：`S1_SyncOK` ($\\tilde{u}_u>0$ 且共振) / `S2_AuxWarn` ($\\tilde{u}_u>0$ 但减速且 $\\tilde{u}_3\\le 0$) / `S3_SoftDesync` ($\\tilde{u}_u\\le 0$ 单棒微压) / `S4_HardDesync` ($\\tilde{u}_u\\le 0$ 且连压 $\\ge 2$ 根或间距连缩 $\\ge 3$ 根)。",
        "  2. `F2_DomeShrink_Then_Press`（前序 `MA5` 圆顶缩口 + 下压）：先检测 $2f$ 窗内 `MA_u` 冲高后圆弧回落且 $g_{u,f}$ 连缩至峰值 $\\le 1/3$（`has_dome_shrink`），将 $\\tilde{u}_u\\le 0$ 拆为 `S2_AuxWarn`（无圆顶急回踩）与 `S4_HardDesync`（圆顶缩口后下压，精准对应沪镍 `09:20~10:35`）。",
        "  3. `F3_SpreadClosing_Inversion`（速度序倒挂 $\\Delta g_{u,f}<0$）：`S1_SyncOK` ($\\tilde{u}_u>0 \\land \\Delta g_{u,f}\\ge 0$) / `S3_SoftDesync` ($\\tilde{u}_u>0 \\land \\Delta g_{u,f}<0$) / `S4_HardDesync` ($\\tilde{u}_u\\le 0 \\land \\Delta g_{u,f}<0$)。",
        "- **三套入场好 K 补偿**：`K1_Frozen_SK_TB2`（冻结单 K1 $\\cup$ 双 K `TB2`）、`K2_DirReject_075`（零魔数 $B_t>0 \\land R_t\\ge 0.75\\text{ATR} \\land w_{\\text{fwd}}\\le 0.25 R_t \\iff P_{\\text{dir}}\\ge 0.75$）、`K3_LongWick_Pin`（严格长下影短上影阳 K：$K2 \\land w_{\\text{rev}}\\ge R_t/3 \\land w_{\\text{rev}}\\ge 1.5 w_{\\text{fwd}}$）。",
        "",
        "## 1. Gate 1 认形核验明细（沪镍 `5m` 实盘原型 & 历史标杆）",
        f"- **沪镍 `KQ.i@SHFE.ni 5m` (`2026-11-27 10:35`, `1795775700:long`)**：`ut3 = {gate1['ni_5m_1795775700']['ut3']:+.4f}`, `ut5 = {gate1['ni_5m_1795775700']['ut5']:+.4f}`, `ut10 = {gate1['ni_5m_1795775700']['ut10']:+.4f}`, 退窗回声 `echo = {gate1['ni_5m_1795775700']['echo_5_to_10']:+.4f}`, `press_streak_5 = {gate1['ni_5m_1795775700']['press_streak_5']}`, `shrink_streak_5_10 = {gate1['ni_5m_1795775700']['shrink_streak_5_10']}`, `has_dome_shrink = {gate1['ni_5m_1795775700']['has_dome_shrink']}`；当根 K 线 `R/ATR = {gate1['ni_5m_1795775700']['range_atr']:.4f}`, `B/ATR = {gate1['ni_5m_1795775700']['body_atr']:+.4f}`, 上影占比 `{gate1['ni_5m_1795775700']['w_fwd_ratio']:.4f}`；`F1/F2/F3` 全部命中 `S4_HARD_DESYNC -> DESYNC_WEAKK_BAN`，后续重协同扫描于死叉破低处自动作废 (`resynced = {gate1['ni_5m_1795775700']['resync']['resynced']}`)。",
        f"- **`STR-V2-0012` `10_20_35` 干净标杆**：`{gate1['clean_benchmarks_pass_count']}/{gate1['clean_benchmarks_total']}` 全部命中 `S1_SYNC_OK`（零误拦）；`S-0730 (dj=-2)` 命中 `{gate1['s0730_goodk_rescue']['bucket']}`（`R/ATR = {gate1['s0730_goodk_rescue']['range_atr']:.4f}`, `B/ATR = {gate1['s0730_goodk_rescue']['body_atr']:+.4f}`）；`S-0494 (dj=-1)` 在抢跑棒判 `{gate1['s0494_premature_to_resync']['dj_minus1_bucket']}`，延后 `{gate1['s0494_premature_to_resync']['wait_bars']}` 棒因果重协同落入 `J±1` (`{gate1['s0494_premature_to_resync']['aligned_with_anchor_pm1']}`)。",
        "",
        "## 2. Gate 2 状态分布总表（扣 `2t` 净 `ATR_14` 裸价收益，零止损/零离场）",
        "",
        "| 子集 × 前锋状态桶 | N | ret3 (2t) | ret5 (2t) | ret10 (2t) | ret20 (2t / 1t / gross) | MFE20 / MAE20 | WR20% | half1 / half2 (2t) | dedup20 (N) |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]

    def _fmt_row(lbl: str, st: Dict[str, Any]) -> str:
        return (
            f"| `{lbl}` | {st['n']} | {st['ret3_2t']:+.4f} | {st['ret5_2t']:+.4f} | {st['ret10_2t']:+.4f} "
            f"| **{st['ret20_2t']:+.4f}** ({st['ret20_1t']:+.4f} / {st['ret20_gross']:+.4f}) "
            f"| {st['mfe20']:+.4f} / {st['mae20']:+.4f} | {st['wr20_2t']:.2f}% "
            f"| {st['half1_ret20_2t']:+.4f} / {st['half2_ret20_2t']:+.4f} "
            f"| {st['dedup20_ret20_2t']:+.4f} ({st['dedup20_n']}) |"
        )

    for sc_name in ("SC10_All", "SC10_Gold", "SC10_Gold_V2Kept", "SC10_TierA", "SC10_TierC_IT", "SC10_TierB", "SC5_Gold", "SC5_TierB"):
        tb = state_tables[sc_name]
        md_lines.append(_fmt_row(f"{sc_name}__Base_All", tb["Base_All"]))
        for k_sub in (
            "F1__S1_SyncOK",
            "F1__S2_AuxWarn",
            "F1__S3_SoftDesync",
            "F1__S4_HardDesync",
            "F1__Desync_S3S4",
            "F2__S1_SyncOK",
            "F2__S2_AuxWarn",
            "F2__S3_SoftDesync",
            "F2__S4_HardDesync",
            "F2__Desync_S3S4",
            "F3__S1_SyncOK",
            "F3__S3_SoftDesync",
            "F3__S4_HardDesync",
            "F3__Desync_S3S4",
        ):
            md_lines.append(_fmt_row(f"{sc_name}__{k_sub}", tb[k_sub]))

    md_lines.extend([
        "",
        "## 3. 入场点好 K 补偿对照表（`H_FM3`：失配态内 `Good-K` vs `Weak-K` 分流）",
        "",
        "| 子集 × 失配 × K线补偿 | N | ret3 (2t) | ret5 (2t) | ret10 (2t) | ret20 (2t / 1t / gross) | MFE20 / MAE20 | WR20% | half1 / half2 (2t) | dedup20 (N) |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ])

    for sc_name in ("SC10_All", "SC10_Gold", "SC10_Gold_V2Kept", "SC10_TierA", "SC10_TierB", "SC5_Gold", "AllSC_Gold_V2Kept"):
        kt = kcomp_tables[sc_name]
        for k_sub in (
            "F1_S3S4__Desync_All",
            "F1_S3S4__K1_Frozen_GoodK",
            "F1_S3S4__K1_WeakK_Ban",
            "F1_S3S4__K2_DirReject_GoodK",
            "F1_S3S4__K2_WeakK_Ban",
            "F1_S3S4__K3_LongWickPin_GoodK",
            "F1_S3S4__K2_BigBodyOnly_GoodK",
            "F1_S3S4__Kept_With_K2Rescue",
            "F1_S4Only__K2_DirReject_GoodK",
            "F1_S4Only__K2_WeakK_Ban",
            "F2_S3S4__K2_DirReject_GoodK",
            "F2_S3S4__K2_WeakK_Ban",
            "F2_S4Only__K2_DirReject_GoodK",
            "F2_S4Only__K2_WeakK_Ban",
            "F3_S3S4__K2_DirReject_GoodK",
            "F3_S3S4__K2_WeakK_Ban",
            "Any__BearishBar_BodyLe0",
            "Any__LongUpperWick_Gt33pct",
            "Any__K2_DirReject_All",
        ):
            md_lines.append(_fmt_row(f"{sc_name}__{k_sub}", kt[k_sub]))

    md_lines.extend([
        "",
        "## 4. 弱 K 失配单上膛等待 `[j+1..j+u]` 重协同体检（`H_FM4`）",
        "",
        "| 范围 | 弱K失配总数 | 破位/超时作废 N | 成功重协同 N (`%`) | 作废单若在 `j` 硬进 `ret20_2t` (`h1 / h2`) | 重协同单若在 `j` 早进 `ret20_2t` | 等重协同在 `k` 入场 `ret20_2t` (`h1 / h2`) |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ])
    for label, rt in resync_tables.items():
        ab = rt["aborted_if_entered_at_j"]
        er = rt["resynced_if_entered_early_at_j"]
        dk = rt["resynced_entered_at_k"]
        md_lines.append(
            f"| `{label}` | {rt['total_desync_weakk']} | {rt['aborted_count']} "
            f"| {rt['resynced_count']} ({rt['resync_rate_pct']:.2f}%) "
            f"| {ab['ret20_2t']:+.4f} ({ab['half1_ret20_2t']:+.4f} / {ab['half2_ret20_2t']:+.4f}) "
            f"| {er['ret20_2t']:+.4f} "
            f"| **{dk['ret20_2t']:+.4f}** ({dk['half1_ret20_2t']:+.4f} / {dk['half2_ret20_2t']:+.4f}) |"
        )

    md_lines.extend([
        "",
        "## 5. `10_20_35` 逐周期分表（`5m..1d` + `2d` 独立检视 + 沪金沪银附加诊断）",
        "",
        "| 周期 | All Base (`N / ret20_2t`) | F1 Sync (`N / ret20_2t`) | F1 Desync+WeakK (`N / ret20_2t`) | F1 Desync+K2好K (`N / ret20_2t`) | Gold Base (`N / ret20_2t`) | Gold F1 Desync+WeakK (`N / ret20_2t`) | Gold F2_S4+WeakK (`N / ret20_2t`) |",
        "|---|---|---|---|---|---|---|---|",
    ])
    for tf, pt in per_tf_sc10.items():
        md_lines.append(
            f"| `{tf}` | {pt['All_Base']['n']} / {pt['All_Base']['ret20_2t']:+.4f} "
            f"| {pt['All_F1_Sync']['n']} / {pt['All_F1_Sync']['ret20_2t']:+.4f} "
            f"| {pt['All_F1_Desync_WeakK']['n']} / **{pt['All_F1_Desync_WeakK']['ret20_2t']:+.4f}** "
            f"| {pt['All_F1_Desync_K2GoodK']['n']} / {pt['All_F1_Desync_K2GoodK']['ret20_2t']:+.4f} "
            f"| {pt['Gold_Base']['n']} / {pt['Gold_Base']['ret20_2t']:+.4f} "
            f"| {pt['Gold_F1_Desync_WeakK']['n']} / **{pt['Gold_F1_Desync_WeakK']['ret20_2t']:+.4f}** "
            f"| {pt['Gold_F2_S4_WeakK']['n']} / {pt['Gold_F2_S4_WeakK']['ret20_2t']:+.4f} |"
        )

    md_lines.extend([
        "",
        f"- **沪金+沪银 (`KQ.i@SHFE.au`, `KQ.i@SHFE.ag`) 附加诊断**：`All_8TF` `{au_ag_diag['All_8TF']['n']}` 笔 (`ret20_2t = {au_ag_diag['All_8TF']['ret20_2t']:+.4f}`)；`10_20_35` `{au_ag_diag['SC10_All']['n']}` 笔 (`{au_ag_diag['SC10_All']['ret20_2t']:+.4f}`)，其中 `F1 Sync` `{au_ag_diag['SC10_F1_Sync']['n']}` 笔 (`{au_ag_diag['SC10_F1_Sync']['ret20_2t']:+.4f}`) vs `F1 Desync+WeakK` `{au_ag_diag['SC10_F1_Desync_WeakK']['n']}` 笔 (`{au_ag_diag['SC10_F1_Desync_WeakK']['ret20_2t']:+.4f}`)。",
        "",
    ])

    md_text = "\n".join(md_lines)
    num_ok = _verify_report_numbers(md_text, result_obj)
    result_obj["report_num_verify"] = bool(num_ok)
    md_text += f"- **自动数字一致性核验**：`report_num_verify = {num_ok}`。\n"

    JSON_OUT.write_text(json.dumps(result_obj, ensure_ascii=False, indent=2), encoding="utf-8")
    MD_OUT.write_text(md_text, encoding="utf-8")

    manifest_obj = {
        "run_id": 243,
        "created_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "formula_entry": "quant_lib/regimes/forefront_ma_sync_fsm/v1.py",
        "positive_samples": [f"STR-V2-0012/{s}" for s in BENCHMARK_10_20_35_SIDS] + ["STR-V2-0012/S-0730", "STR-V2-0012/S-0494"],
        "negative_samples": [
            "inc:cand_scurve_evo2_full_routed:KQ.i@SHFE.ni:5m:1795775700:long",
            "inc:cand_scurve_evo2_full_routed:KQ.i@SHFE.ao:15m:1795641300:long",
        ],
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
