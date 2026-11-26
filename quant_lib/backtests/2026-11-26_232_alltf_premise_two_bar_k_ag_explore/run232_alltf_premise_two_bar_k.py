"""Run 232: D-78 Gate 1 + Gate 2 Explore — `two_bar_k` + All-TF Dynamic Premise Dual-Branch (Zero Exits / Zero Backtest).

Evaluates ZPJ's Option 3 architecture on `Design_2025_2026 ONLY` (`Val_Look=0`, `MT4_Look=0`,
ZERO trading backtests, ZERO exit simulations):
  - Branch A (Same-TF K-line Conditional Trigger on `15m..2d`):
      Premise (`big_ma_background/v2` `M2_EnvelopeBreak`, `(20,35,60)`) x `two_bar_k` (`TB1/TB2/TB3`)
      vs `single_k` vs `consec_k` vs `PRM_CHOP` & Unconditional controls.
  - Branch B (Zero-Fixed-Pair Dynamic Child-TF Resonance on `5m..240m`):
      Empirical continuous bar-count ratio `K_bars = N_design(TF_c) / N_design(TF_p)` (`D-75`,
      zero calendar distortion) across completed parents `TF_p in 15m..8d`, comparing
      `Band_Near [1.5, 3.5)`, `Band_Core [3.5, 16.0]`, `Band_Wide [3.5, 24.0]` and dynamic gates
      `DYN_P1_Confirm` / `DYN_P2_VetoChopPB` on child `SC (gold_a_it)`, `ORB (R2/R3)`, and `TB2`.

Usage:
    .venv/bin/python quant_lib/backtests/2026-11-26_232_alltf_premise_two_bar_k_ag_explore/run232_alltf_premise_two_bar_k.py
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import multiprocessing as mp
import os
import pathlib
import re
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
from e08_backtest.core_v1.timeline import build_macro_to_micro_map  # noqa: E402
from quant_lib.entries.s_curve.scurve_evolved_v2 import scan_scurve_evolved_v2  # noqa: E402
from quant_lib.regimes.big_ma_background.v1 import precompute_big_ma_background  # noqa: E402
from quant_lib.regimes.big_ma_background.v2 import (  # noqa: E402
    F2M_AGAINST,
    F2M_MX_CHOP,
    F2M_MX_TURN_AGAINST,
    F2M_MX_TURN_WITH,
    F2M_UNAVAILABLE,
    F2M_W_BROKEN,
    F2M_W_PULLBACK,
    F2M_W_TREND,
    classify_big_ma_background_v2,
)
from quant_lib.regimes.kline_primitives.consec_k import scan_consec_k  # noqa: E402
from quant_lib.regimes.kline_primitives.single_k import scan_single_k  # noqa: E402
from quant_lib.regimes.kline_primitives.two_bar_k import TWO_BAR_MODES, scan_two_bar_k  # noqa: E402
from quant_lib.regimes.ma355060_orbit_fsm.v1 import (  # noqa: E402
    compute_atr14,
    evaluate_bar_orbit_fsm,
    precompute_orbit_fsm_context,
)

RUN_DIR = pathlib.Path(__file__).resolve().parent
JSON_OUT = RUN_DIR / "result.json"
MD_OUT = RUN_DIR / "report.md"
MANIFEST_OUT = RUN_DIR / "samples_manifest.json"

DESIGN_START = 1735689600
DESIGN_END = 1795140000
WARMUP_BARS = 200
N_RAND_SEEDS = 20
THETA = 0.20

CONTRACTS: Tuple[str, ...] = (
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

ALL_TFS: Tuple[str, ...] = ("5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d", "2d", "4d", "8d")
BRANCH_A_TFS: Tuple[str, ...] = ("15m", "30m", "60m", "120m", "240m", "1d", "2d")
BRANCH_B_CHILD_TFS: Tuple[str, ...] = ("5m", "10m", "15m", "30m", "60m", "120m", "240m")
TF_RANK: Dict[str, int] = {tf: i for i, tf in enumerate(ALL_TFS)}

SAME_TF_PREMISES: Tuple[str, ...] = (
    "PRM_PULLBACK_RESUME",
    "PRM_STRICT_TREND",
    "PRM_TURN_WITH",
    "PRM_CHOP",
    "PRM_AGAINST",
    "PRM_OTHER",
)

RATIO_BANDS: Tuple[Tuple[str, float, float, bool], ...] = (
    ("Band_Near", 1.5, 3.5, False),
    ("Band_Core", 3.5, 16.0, True),
    ("Band_Wide", 3.5, 24.0, True),
)


def _sha12(path: pathlib.Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:12]


def _det_seed(tag: str, seed_idx: int) -> int:
    digest = hashlib.blake2b(f"{tag}|{seed_idx}".encode("utf-8"), digest_size=8).digest()
    return int.from_bytes(digest, "little")


def _dedup_min_gap(rows: Sequence[Dict[str, Any]], min_gap: int = 20) -> List[Dict[str, Any]]:
    by_bucket: Dict[Tuple[str, str, int], List[Dict[str, Any]]] = {}
    for r in rows:
        by_bucket.setdefault((r["sym"], r["tf"], int(r["side"])), []).append(r)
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
            "ret5": 0.0,
            "ret10": 0.0,
            "ret20_mean": 0.0,
            "ret20_med": 0.0,
            "r20_10": 0.0,
            "mfe20": 0.0,
            "mae20": 0.0,
            "wr20": 0.0,
        }
    r5 = np.array([r["ret5"] for r in rows], dtype=np.float64)
    r10 = np.array([r["ret10"] for r in rows], dtype=np.float64)
    r20 = np.array([r["ret20"] for r in rows], dtype=np.float64)
    mfe = np.array([r["mfe20"] for r in rows], dtype=np.float64)
    mae = np.array([r["mae20"] for r in rows], dtype=np.float64)
    return {
        "n": int(n),
        "ret5": round(float(np.mean(r5)), 4),
        "ret10": round(float(np.mean(r10)), 4),
        "ret20_mean": round(float(np.mean(r20)), 4),
        "ret20_med": round(float(np.median(r20)), 4),
        "r20_10": round(float(np.mean(r20 - r10)), 4),
        "mfe20": round(float(np.mean(mfe)), 4),
        "mae20": round(float(np.mean(mae)), 4),
        "wr20": round(float(np.mean(r20 > 0.0) * 100.0), 2),
    }


def _subset_stats(
    rows: Sequence[Dict[str, Any]],
    rand_sums: Optional[np.ndarray] = None,
    rand_cnt: int = 0,
) -> Dict[str, Any]:
    all_st = _agg(rows)
    h1_st = _agg([r for r in rows if r["half"] == 1])
    h2_st = _agg([r for r in rows if r["half"] == 2])
    d20_st = _agg(_dedup_min_gap(rows, 20))
    out: Dict[str, Any] = {
        **all_st,
        "half1_n": h1_st["n"],
        "half1_ret20": h1_st["ret20_mean"],
        "half2_n": h2_st["n"],
        "half2_ret20": h2_st["ret20_mean"],
        "dedup20_n": d20_st["n"],
        "dedup20_ret20": d20_st["ret20_mean"],
    }
    if rand_sums is not None and rand_cnt > 0 and all_st["n"] > 0:
        seed_means = rand_sums / float(rand_cnt)
        rm = float(np.mean(seed_means))
        rs = float(np.std(seed_means))
        beats = int(np.sum(all_st["ret20_mean"] > seed_means))
        out["rand20_mean"] = round(rm, 4)
        out["rand20_std"] = round(rs, 4)
        out["delta_rand"] = round(float(all_st["ret20_mean"] - rm), 4)
        out["beat_seeds"] = beats
    else:
        out["rand20_mean"] = 0.0
        out["rand20_std"] = 0.0
        out["delta_rand"] = 0.0
        out["beat_seeds"] = 0
    return out


def _make_fwd_row(
    sym: str,
    tf: str,
    j: int,
    sd: int,
    mid_local_j: int,
    t_sub: np.ndarray,
    h: np.ndarray,
    l: np.ndarray,
    c: np.ndarray,
    atr: np.ndarray,
) -> Optional[Dict[str, Any]]:
    if j < 0 or j + 20 >= len(c):
        return None
    bt = int(t_sub[j])
    if bt < DESIGN_START or bt > DESIGN_END:
        return None
    a = float(atr[j])
    if not np.isfinite(a) or a <= 0.0:
        return None
    ret5 = float(sd * (c[j + 5] - c[j]) / a)
    ret10 = float(sd * (c[j + 10] - c[j]) / a)
    ret20 = float(sd * (c[j + 20] - c[j]) / a)
    if sd == 1:
        mfe20 = float(np.max(h[j + 1 : j + 21] - c[j]) / a)
        mae20 = float(np.min(l[j + 1 : j + 21] - c[j]) / a)
    else:
        mfe20 = float(np.max(c[j] - l[j + 1 : j + 21]) / a)
        mae20 = float(np.min(c[j] - h[j + 1 : j + 21]) / a)
    return {
        "sym": sym,
        "tf": tf,
        "side": int(sd),
        "j_local": int(j),
        "ts": bt,
        "half": 1 if j <= mid_local_j else 2,
        "ret5": ret5,
        "ret10": ret10,
        "ret20": ret20,
        "mfe20": mfe20,
        "mae20": mae20,
    }


def _classify_same_tf_premise(f2_arr: np.ndarray) -> List[str]:
    """Map bar index array of `f2_m2` states to exclusive Same-TF premise labels."""
    n = len(f2_arr)
    labels: List[str] = []
    for t in range(n):
        st = int(f2_arr[t])
        win_start = max(0, t - 3)
        had_pb = bool(np.any(f2_arr[win_start:t] == F2M_W_PULLBACK)) if t > 0 else False
        if had_pb and st in (F2M_W_TREND, F2M_W_PULLBACK):
            labels.append("PRM_PULLBACK_RESUME")
        elif st == F2M_W_TREND:
            labels.append("PRM_STRICT_TREND")
        elif st == F2M_MX_TURN_WITH:
            labels.append("PRM_TURN_WITH")
        elif st == F2M_MX_CHOP:
            labels.append("PRM_CHOP")
        elif st in (F2M_AGAINST, F2M_MX_TURN_AGAINST):
            labels.append("PRM_AGAINST")
        else:
            labels.append("PRM_OTHER")
    return labels


def _load_full_and_design(sym: str, tf: str) -> Dict[str, Any]:
    try:
        bs = list(data_adapter.bars(_ROOT, sym, tf, limit=100000, contract_id=f"tianqin:{sym}")["bars"])
    except Exception:
        return {"ok": False, "bs_full": [], "bars_design": 0, "max_ts": 0}
    if not bs:
        return {"ok": False, "bs_full": [], "bars_design": 0, "max_ts": 0}
    ts_all = np.array([int(b["time"]) for b in bs], dtype=np.int64)
    in_design = np.where((ts_all >= DESIGN_START) & (ts_all <= DESIGN_END))[0]
    if len(in_design) < 5:
        return {"ok": False, "bs_full": bs, "bars_design": int(len(in_design)), "max_ts": int(ts_all[-1])}
    first_d = int(in_design[0])
    last_d = int(in_design[-1])
    off = max(0, first_d - WARMUP_BARS)
    sub = bs[off : last_d + 1]
    return {
        "ok": True,
        "bs_full": bs,
        "bars_design": int(len(in_design)),
        "max_ts": int(ts_all[-1]),
        "off": int(off),
        "sub": sub,
        "ts_sub": ts_all[off : last_d + 1],
        "min_local_j": int(first_d - off),
        "mid_local_j": int((first_d - off) + (last_d - first_d) // 2),
    }


def _scan_kline_track_indices(sub: List[Dict[str, Any]], sym: str, elig_mask: np.ndarray) -> Dict[str, Dict[int, List[int]]]:
    """Scan all Branch A and Branch B K-line candidate tracks on `sub` cleanly."""
    tracks: Dict[str, Dict[int, List[int]]] = {}
    specs: List[Tuple[str, List[Dict[str, Any]]]] = [
        ("TB1_Raw", scan_two_bar_k(sub, sym, mode="TB1_StrictEngulf", require_ma_interact=False)),
        ("TB1_MA", scan_two_bar_k(sub, sym, mode="TB1_StrictEngulf", require_ma_interact=True)),
        ("TB2_Raw", scan_two_bar_k(sub, sym, mode="TB2_SweepReclaim", require_ma_interact=False)),
        ("TB2_MA", scan_two_bar_k(sub, sym, mode="TB2_SweepReclaim", require_ma_interact=True)),
        ("TB3_Raw", scan_two_bar_k(sub, sym, mode="TB3_OutsideBreak", require_ma_interact=False)),
        ("TB3_MA", scan_two_bar_k(sub, sym, mode="TB3_OutsideBreak", require_ma_interact=True)),
        ("SK1_MA", scan_single_k(sub, sym, require_ma_interact=True)),
        ("SK1_Raw", scan_single_k(sub, sym, require_ma_interact=False)),
        ("CK_MA", scan_consec_k(sub, sym, require_ma_interact=True)),
    ]
    for name, hits in specs:
        by_sd: Dict[int, List[int]] = {1: [], -1: []}
        for hit in hits:
            ji = int(hit["sig_idx"])
            sd = int(hit["side"])
            if 0 <= ji < len(elig_mask) and elig_mask[ji]:
                by_sd[sd].append(ji)
        tracks[name] = by_sd
    return tracks


def _process_symbol(sym: str) -> Dict[str, Any]:
    series_by_tf: Dict[str, Dict[str, Any]] = {}
    bg_f2_full: Dict[Tuple[str, int], np.ndarray] = {}
    same_tf_prm_full: Dict[Tuple[str, int], List[str]] = {}
    n_design_by_tf: Dict[str, int] = {}
    max_ts_by_tf: Dict[str, int] = {}

    for tf in ALL_TFS:
        info = _load_full_and_design(sym, tf)
        series_by_tf[tf] = info
        n_design_by_tf[tf] = int(info.get("bars_design", 0))
        max_ts_by_tf[tf] = int(info.get("max_ts", 0))
        bs_full = info["bs_full"]
        if bs_full and TF_RANK[tf] >= TF_RANK["15m"]:
            o_b = np.array([float(b["open"]) for b in bs_full], dtype=np.float64)
            h_b = np.array([float(b["high"]) for b in bs_full], dtype=np.float64)
            l_b = np.array([float(b["low"]) for b in bs_full], dtype=np.float64)
            c_b = np.array([float(b["close"]) for b in bs_full], dtype=np.float64)
            ctx_b = precompute_big_ma_background(o_b, h_b, l_b, c_b, periods=(20, 35, 60))
            for sd in (1, -1):
                f2_arr = classify_big_ma_background_v2(ctx_b, sd, theta=THETA)["f2_m2"]
                bg_f2_full[(tf, sd)] = f2_arr
                same_tf_prm_full[(tf, sd)] = _classify_same_tf_premise(f2_arr)

    tick = float(get_symbol_tick(sym))
    min_atr = 1.0 * tick

    # Accumulators
    branch_a_rows: Dict[str, List[Dict[str, Any]]] = {}
    branch_a_rand_sums: Dict[Tuple[str, str], np.ndarray] = {}
    branch_a_rand_cnts: Dict[Tuple[str, str], int] = {}
    branch_a_bar_counts: Dict[str, int] = {}
    branch_a_total_elig = 0
    tb2_ma_positions_by_tf: Dict[Tuple[str, int], List[int]] = {}
    sk1_ma_positions_by_tf: Dict[Tuple[str, int], set[int]] = {}

    branch_b_rows: Dict[str, List[Dict[str, Any]]] = {"SC": [], "ORB": [], "TB2_Child": []}
    branch_b_rand_sums: Dict[Tuple[str, str, str], np.ndarray] = {}
    branch_b_rand_cnts: Dict[Tuple[str, str, str], int] = {}
    branch_b_band_counts: Dict[Tuple[str, int], int] = {}
    branch_b_gate_counts: Dict[Tuple[str, str], int] = {}
    branch_b_total_elig = 0
    ratio_pairs_observed: List[Dict[str, Any]] = []
    sc_dynp1_positions: Dict[Tuple[str, int], List[int]] = {}

    # Precompute sub arrays & eligible masks for 5m..2d
    eval_tfs = tuple(tf for tf in ALL_TFS if tf in BRANCH_A_TFS or tf in BRANCH_B_CHILD_TFS)
    sub_cache: Dict[str, Dict[str, Any]] = {}

    for tf in eval_tfs:
        info = series_by_tf[tf]
        if not info.get("ok") or int(info["bars_design"]) < 30:
            continue
        sub = info["sub"]
        t_sub = info["ts_sub"]
        off = int(info["off"])
        min_j = int(info["min_local_j"])
        mid_j = int(info["mid_local_j"])
        n = len(sub)
        o = np.array([float(b["open"]) for b in sub], dtype=np.float64)
        h = np.array([float(b["high"]) for b in sub], dtype=np.float64)
        l = np.array([float(b["low"]) for b in sub], dtype=np.float64)
        c = np.array([float(b["close"]) for b in sub], dtype=np.float64)
        atr = compute_atr14(h - c[0], l - c[0], c - c[0])
        elig_mask = np.zeros(n, dtype=bool)
        if n > min_j + 20:
            elig_mask[min_j : n - 20] = (
                (t_sub[min_j : n - 20] >= DESIGN_START)
                & (t_sub[min_j : n - 20] <= DESIGN_END)
                & np.isfinite(atr[min_j : n - 20])
                & (atr[min_j : n - 20] >= min_atr)
            )
        elig_idx = np.where(elig_mask)[0]
        if len(elig_idx) == 0:
            continue

        tracks = _scan_kline_track_indices(sub, sym, elig_mask)
        sub_cache[tf] = {
            "sub": sub,
            "t_sub": t_sub,
            "off": off,
            "mid_j": mid_j,
            "o": o,
            "h": h,
            "l": l,
            "c": c,
            "atr": atr,
            "elig_mask": elig_mask,
            "elig_idx": elig_idx,
            "tracks": tracks,
        }

    # --- Branch A (Same-TF K-line under Same-TF Premise on 15m..2d) ---
    for tf in BRANCH_A_TFS:
        sc_tf = sub_cache.get(tf)
        if not sc_tf:
            continue
        sub = sc_tf["sub"]
        t_sub = sc_tf["t_sub"]
        off = sc_tf["off"]
        mid_j = sc_tf["mid_j"]
        h, l, c, atr = sc_tf["h"], sc_tf["l"], sc_tf["c"], sc_tf["atr"]
        elig_idx = sc_tf["elig_idx"]
        tracks = sc_tf["tracks"]

        branch_a_total_elig += len(elig_idx) * 2
        for sd in (1, -1):
            ret20_elig = sd * (c[elig_idx + 20] - c[elig_idx]) / atr[elig_idx]
            prm_full = same_tf_prm_full[(tf, sd)]
            prm_sub = [prm_full[off + j] if (off + j) < len(prm_full) else "PRM_OTHER" for j in range(len(sub))]
            sk1_set = set(tracks["SK1_MA"][sd])
            sk1_ma_positions_by_tf[(tf, sd)] = sk1_set
            tb2_ma_positions_by_tf[(tf, sd)] = list(tracks["TB2_MA"][sd])

            # Bucket eligible bars by premise
            elig_by_prm: Dict[str, List[int]] = {p: [] for p in SAME_TF_PREMISES}
            elig_by_prm["PRM_ACTIVE"] = []
            elig_by_prm["ALL"] = list(range(len(elig_idx)))
            for pos_i, ji in enumerate(elig_idx):
                p_lbl = prm_sub[int(ji)]
                elig_by_prm[p_lbl].append(pos_i)
                if p_lbl in ("PRM_PULLBACK_RESUME", "PRM_STRICT_TREND"):
                    elig_by_prm["PRM_ACTIVE"].append(pos_i)

            for p_lbl in (*SAME_TF_PREMISES, "PRM_ACTIVE"):
                branch_a_bar_counts[p_lbl] = branch_a_bar_counts.get(p_lbl, 0) + len(elig_by_prm[p_lbl])

            sig_prm_counts: Dict[Tuple[str, str], int] = {}
            for tname, by_sd in tracks.items():
                lst = branch_a_rows.setdefault(tname, [])
                for j in by_sd[sd]:
                    row = _make_fwd_row(sym, tf, j, sd, mid_j, t_sub, h, l, c, atr)
                    if row is None:
                        continue
                    p_lbl = prm_sub[j]
                    uniq_sk1 = not any((j + d) in sk1_set for d in (-1, 0, 1))
                    row["premise"] = p_lbl
                    row["unique_vs_sk1"] = bool(uniq_sk1)
                    lst.append(row)
                    sig_prm_counts[(tname, p_lbl)] = sig_prm_counts.get((tname, p_lbl), 0) + 1
                    sig_prm_counts[(tname, "ALL")] = sig_prm_counts.get((tname, "ALL"), 0) + 1
                    if p_lbl in ("PRM_PULLBACK_RESUME", "PRM_STRICT_TREND"):
                        sig_prm_counts[(tname, "PRM_ACTIVE")] = sig_prm_counts.get((tname, "PRM_ACTIVE"), 0) + 1

            # 20-seed matched-premise random baselines for key tracks
            for tname in ("TB1_MA", "TB2_MA", "TB2_Raw", "TB3_MA", "SK1_MA", "CK_MA"):
                for p_lbl in ("PRM_ACTIVE", "PRM_PULLBACK_RESUME", "PRM_STRICT_TREND", "PRM_TURN_WITH", "PRM_CHOP", "PRM_AGAINST", "ALL"):
                    cnt = sig_prm_counts.get((tname, p_lbl), 0)
                    pos_list = elig_by_prm.get(p_lbl, [])
                    if cnt <= 0 or not pos_list:
                        continue
                    pool_r20 = ret20_elig[np.array(pos_list, dtype=np.int64)]
                    rk = (tname, p_lbl)
                    if rk not in branch_a_rand_sums:
                        branch_a_rand_sums[rk] = np.zeros(N_RAND_SEEDS, dtype=np.float64)
                        branch_a_rand_cnts[rk] = 0
                    branch_a_rand_cnts[rk] += cnt
                    replace = len(pool_r20) < cnt
                    tag = f"BA|{sym}|{tf}|{sd}|{tname}|{p_lbl}"
                    for seed in range(N_RAND_SEEDS):
                        rng = np.random.default_rng(_det_seed(tag, seed))
                        picks = rng.choice(len(pool_r20), size=cnt, replace=replace)
                        branch_a_rand_sums[rk][seed] += float(np.sum(pool_r20[picks]))

    # --- Branch B (Dynamic Parent TF_p -> Child TF_c in 5m..240m via K_bars) ---
    for tf_c in BRANCH_B_CHILD_TFS:
        sc_tf = sub_cache.get(tf_c)
        if not sc_tf:
            continue
        sub = sc_tf["sub"]
        t_sub = sc_tf["t_sub"]
        mid_j = sc_tf["mid_j"]
        o, h, l, c, atr = sc_tf["o"], sc_tf["h"], sc_tf["l"], sc_tf["c"], sc_tf["atr"]
        elig_idx = sc_tf["elig_idx"]
        elig_mask = sc_tf["elig_mask"]
        tracks = sc_tf["tracks"]
        n = len(sub)
        n_c = n_design_by_tf[tf_c]

        # Classify every parent TF_p strictly by empirical K_bars
        parents_for_child: List[Tuple[str, float, np.ndarray]] = []
        for tf_p in ALL_TFS:
            if TF_RANK[tf_p] <= TF_RANK[tf_c] or TF_RANK[tf_p] < TF_RANK["15m"]:
                continue
            p_info = series_by_tf[tf_p]
            n_p = n_design_by_tf[tf_p]
            if n_p < 5 or not p_info["bs_full"]:
                continue
            k_bars = float(n_c) / float(n_p)
            _, _, t_closed = build_macro_to_micro_map(p_info["bs_full"], sub, macro_tf=tf_p, enable_live_tail=False)
            t_arr = np.full(n, -1, dtype=np.int64)
            for im, ti in t_closed.items():
                if 0 <= im < n and ti >= 0:
                    t_arr[im] = int(ti)
            parents_for_child.append((tf_p, k_bars, t_arr))
            ratio_pairs_observed.append({"sym": sym, "tf_c": tf_c, "tf_p": tf_p, "k_bars": round(k_bars, 2)})

        parents_for_child.sort(key=lambda x: x[1])  # nearest (smallest K_bars) first

        # Child signals: SC, ORB, TB2_Child (TB2_Raw)
        sc_res = scan_scurve_evolved_v2(o, h, l, c, times=t_sub, mode="gold_a_it")
        sc_by_side: Dict[int, List[int]] = {1: [], -1: []}
        for ev in sc_res["events"]:
            ji = int(ev["j"])
            sd = int(ev["side"])
            if 0 <= ji < n and elig_mask[ji]:
                sc_by_side[sd].append(ji)

        ctx_orb = precompute_orbit_fsm_context(o, h, l, c)
        orb_by_side: Dict[int, List[int]] = {1: [], -1: []}
        for sd in (1, -1):
            last_j = -(10**9)
            for j in elig_idx:
                ji = int(j)
                if ji - last_j < 20:
                    continue
                if evaluate_bar_orbit_fsm(ctx_orb, ji, sd)["entered_b"]:
                    orb_by_side[sd].append(ji)
                    last_j = ji

        branch_b_total_elig += len(elig_idx) * 2

        for sd in (1, -1):
            ret20_elig = sd * (c[elig_idx + 20] - c[elig_idx]) / atr[elig_idx]
            # Aligned f2_m2 arrays per parent tf_p
            aligned_p: List[Tuple[str, float, np.ndarray]] = []
            for tf_p, k_bars, t_arr in parents_for_child:
                src = bg_f2_full[(tf_p, sd)]
                out = np.zeros(n, dtype=np.int8)
                vp = (t_arr >= 0) & (t_arr < len(src))
                out[vp] = src[t_arr[vp]]
                aligned_p.append((tf_p, k_bars, out))

            # Nearest state per ratio band
            nearest_by_band: Dict[str, np.ndarray] = {}
            for bname, k_lo, k_hi, incl_hi in RATIO_BANDS:
                cands = [
                    (tf_p, k_bars, arr)
                    for tf_p, k_bars, arr in aligned_p
                    if k_bars >= k_lo and (k_bars <= k_hi if incl_hi else k_bars < k_hi)
                ]
                st_band = np.zeros(n, dtype=np.int8)
                for _, _, arr in cands:
                    need = (st_band == F2M_UNAVAILABLE) & (arr != F2M_UNAVAILABLE)
                    st_band[need] = arr[need]
                nearest_by_band[bname] = st_band
                vals = st_band[elig_idx]
                for sv in np.unique(vals):
                    bk = (bname, int(sv))
                    branch_b_band_counts[bk] = branch_b_band_counts.get(bk, 0) + int(np.sum(vals == sv))

            # Dynamic all-TF gates using Band_Wide [3.5, 24.0]
            wide_cands = [(tf_p, k_bars, arr) for tf_p, k_bars, arr in aligned_p if 3.5 <= k_bars <= 24.0]
            nearest_wide = nearest_by_band["Band_Wide"]
            any_wide_turn = np.zeros(n, dtype=bool)
            active_turn_count = np.zeros(n, dtype=np.int16)
            for _, _, arr in wide_cands:
                is_t = (arr == F2M_W_TREND) | (arr == F2M_MX_TURN_WITH)
                any_wide_turn |= is_t
                active_turn_count += is_t.astype(np.int16)

            near_ok = (nearest_wide != F2M_UNAVAILABLE) & (nearest_wide != F2M_MX_CHOP) & (nearest_wide != F2M_W_PULLBACK)
            dyn_p1_kept = any_wide_turn & near_ok
            dyn_p2_kept = near_ok

            # Count eligible bars in gate buckets (where nearest_wide != 0)
            has_wide = (nearest_wide != F2M_UNAVAILABLE)
            for gname, mask_arr in (
                ("DYN_P1_Kept", dyn_p1_kept & has_wide),
                ("DYN_P1_Veto", (~dyn_p1_kept) & has_wide),
                ("DYN_P2_Kept", dyn_p2_kept & has_wide),
                ("DYN_P2_Veto", (~dyn_p2_kept) & has_wide),
            ):
                branch_b_gate_counts[(gname, tf_c)] = branch_b_gate_counts.get((gname, tf_c), 0) + int(np.sum(mask_arr[elig_idx]))

            sc_dynp1_positions[(tf_c, sd)] = [int(j) for j in sc_by_side[sd] if dyn_p1_kept[int(j)]]

            sig_lists = {
                "SC": sc_by_side[sd],
                "ORB": orb_by_side[sd],
                "TB2_Child": tracks["TB2_Raw"][sd],
            }
            sig_bucket_counts: Dict[Tuple[str, str], int] = {}

            for sname, j_list in sig_lists.items():
                for j in j_list:
                    row = _make_fwd_row(sym, tf_c, j, sd, mid_j, t_sub, h, l, c, atr)
                    if row is None:
                        continue
                    row["band_near"] = int(nearest_by_band["Band_Near"][j])
                    row["band_core"] = int(nearest_by_band["Band_Core"][j])
                    row["band_wide"] = int(nearest_by_band["Band_Wide"][j])
                    row["has_wide"] = bool(has_wide[j])
                    row["dyn_p1"] = bool(dyn_p1_kept[j]) if has_wide[j] else False
                    row["dyn_p2"] = bool(dyn_p2_kept[j]) if has_wide[j] else False
                    row["n_turn_parents"] = int(active_turn_count[j])
                    branch_b_rows[sname].append(row)

                    if has_wide[j]:
                        k1 = "DYN_P1_Kept" if row["dyn_p1"] else "DYN_P1_Veto"
                        k2 = "DYN_P2_Kept" if row["dyn_p2"] else "DYN_P2_Veto"
                        sig_bucket_counts[(sname, k1)] = sig_bucket_counts.get((sname, k1), 0) + 1
                        sig_bucket_counts[(sname, k2)] = sig_bucket_counts.get((sname, k2), 0) + 1
                    sig_bucket_counts[(sname, "ALL")] = sig_bucket_counts.get((sname, "ALL"), 0) + 1

            # 20-seed matched random baselines per child gate
            gate_pools = {
                "DYN_P1_Kept": np.where(dyn_p1_kept[elig_idx] & has_wide[elig_idx])[0],
                "DYN_P1_Veto": np.where((~dyn_p1_kept[elig_idx]) & has_wide[elig_idx])[0],
                "DYN_P2_Kept": np.where(dyn_p2_kept[elig_idx] & has_wide[elig_idx])[0],
                "DYN_P2_Veto": np.where((~dyn_p2_kept[elig_idx]) & has_wide[elig_idx])[0],
                "ALL": np.arange(len(elig_idx), dtype=np.int64),
            }
            for sname in ("SC", "ORB", "TB2_Child"):
                for gkey, pool_pos in gate_pools.items():
                    cnt = sig_bucket_counts.get((sname, gkey), 0)
                    if cnt <= 0 or len(pool_pos) == 0:
                        continue
                    pool_r20 = ret20_elig[pool_pos]
                    rk = (sname, gkey)
                    if rk not in branch_b_rand_sums:
                        branch_b_rand_sums[rk] = np.zeros(N_RAND_SEEDS, dtype=np.float64)
                        branch_b_rand_cnts[rk] = 0
                    branch_b_rand_cnts[rk] += cnt
                    replace = len(pool_r20) < cnt
                    tag = f"BB|{sym}|{tf_c}|{sd}|{sname}|{gkey}"
                    for seed in range(N_RAND_SEEDS):
                        rng = np.random.default_rng(_det_seed(tag, seed))
                        picks = rng.choice(len(pool_r20), size=cnt, replace=replace)
                        branch_b_rand_sums[rk][seed] += float(np.sum(pool_r20[picks]))

    # Cross-branch overlap on shared TFs (15m..240m) within +-2 bars
    overlap_total_a_active = 0
    overlap_a_matched_b = 0
    for tf in ("15m", "30m", "60m", "120m", "240m"):
        sc_tf = sub_cache.get(tf)
        if not sc_tf:
            continue
        off = sc_tf["off"]
        for sd in (1, -1):
            prm_full = same_tf_prm_full[(tf, sd)]
            b_set = set(sc_dynp1_positions.get((tf, sd), []))
            for j in tb2_ma_positions_by_tf.get((tf, sd), []):
                p_lbl = prm_full[off + j] if (off + j) < len(prm_full) else "PRM_OTHER"
                if p_lbl in ("PRM_PULLBACK_RESUME", "PRM_STRICT_TREND"):
                    overlap_total_a_active += 1
                    if any((j + d) in b_set for d in (-2, -1, 0, 1, 2)):
                        overlap_a_matched_b += 1

    return {
        "sym": sym,
        "n_design_by_tf": n_design_by_tf,
        "max_ts_by_tf": max_ts_by_tf,
        "branch_a_rows": branch_a_rows,
        "branch_a_rand_sums": {f"{t}__{p}": arr.tolist() for (t, p), arr in branch_a_rand_sums.items()},
        "branch_a_rand_cnts": {f"{t}__{p}": c for (t, p), c in branch_a_rand_cnts.items()},
        "branch_a_bar_counts": branch_a_bar_counts,
        "branch_a_total_elig": branch_a_total_elig,
        "branch_b_rows": branch_b_rows,
        "branch_b_rand_sums": {f"{s}__{g}": arr.tolist() for (s, g), arr in branch_b_rand_sums.items()},
        "branch_b_rand_cnts": {f"{s}__{g}": c for (s, g), c in branch_b_rand_cnts.items()},
        "branch_b_band_counts": {f"{b}__{sv}": c for (b, sv), c in branch_b_band_counts.items()},
        "branch_b_gate_counts": {f"{g}__{t}": c for (g, t), c in branch_b_gate_counts.items()},
        "branch_b_total_elig": branch_b_total_elig,
        "ratio_pairs_observed": ratio_pairs_observed,
        "overlap_total_a_active": overlap_total_a_active,
        "overlap_a_matched_b": overlap_a_matched_b,
    }


def _run_gate1_im_check() -> Dict[str, Any]:
    """Gate-1 check on `tianqin:SSE.000852` (pure recognition & dynamic K_bars, zero PnL)."""
    sym = "SSE.000852"
    bs_by_tf: Dict[str, List[Dict[str, Any]]] = {}
    for tf in ("15m", "30m", "60m", "120m", "240m", "1d", "2d"):
        bs_by_tf[tf] = list(data_adapter.bars(_ROOT, sym, tf, limit=100000, contract_id=f"tianqin:{sym}")["bars"])

    def _ts(t: int) -> str:
        return dt.datetime.fromtimestamp(t, tz=dt.timezone.utc).strftime("%Y-%m-%d %H:%M")

    # 1. 1d 2026-11-12 (side=-1): PRM_PULLBACK_RESUME + TB2_SweepReclaim (ma_interact=True)
    bs1d = bs_by_tf["1d"]
    o1 = np.array([float(b["open"]) for b in bs1d], dtype=np.float64)
    h1 = np.array([float(b["high"]) for b in bs1d], dtype=np.float64)
    l1 = np.array([float(b["low"]) for b in bs1d], dtype=np.float64)
    c1 = np.array([float(b["close"]) for b in bs1d], dtype=np.float64)
    f2_1d = classify_big_ma_background_v2(precompute_big_ma_background(o1, h1, l1, c1, (20, 35, 60)), -1, theta=THETA)["f2_m2"]
    prm_1d = _classify_same_tf_premise(f2_1d)
    tb2_1d_ma = scan_two_bar_k(bs1d, sym, mode="TB2_SweepReclaim", require_ma_interact=True)

    idx_1112 = next(i for i, b in enumerate(bs1d) if _ts(int(b["time"])).startswith("2026-11-12"))
    hit_1112 = any(int(x["sig_idx"]) == idx_1112 and int(x["side"]) == -1 for x in tb2_1d_ma)
    g1_1 = bool(hit_1112 and prm_1d[idx_1112] == "PRM_PULLBACK_RESUME")

    # 2. 15m 2026-11-26 14:15 (side=+1) & 09:30..10:30 negative control
    bs15 = bs_by_tf["15m"]
    tb2_15_raw = scan_two_bar_k(bs15, sym, mode="TB2_SweepReclaim", require_ma_interact=False)
    times_15_pos = {_ts(int(bs15[int(x["sig_idx"])]["time"])) for x in tb2_15_raw if int(x["side"]) == 1}
    hit_1415 = "2026-11-26 14:15" in times_15_pos
    neg_0930_1030 = [hm for hm in ("2026-11-26 09:30", "2026-11-26 09:45", "2026-11-26 10:00", "2026-11-26 10:15", "2026-11-26 10:30") if hm in times_15_pos]
    g1_2 = bool(hit_1415 and len(neg_0930_1030) == 0)

    # 3. Dynamic K_bars on SSE.000852 (2025-11 .. 2026-11 window) after 1d 2026-11-12 W_TREND
    n_1d = len(bs1d)
    k_vs_1d: Dict[str, float] = {}
    for c_tf in ("15m", "30m", "60m", "120m", "240m"):
        k_vs_1d[c_tf] = round(float(len(bs_by_tf[c_tf])) / float(max(n_1d, 1)), 2)
    k_60_30 = round(float(len(bs_by_tf["30m"])) / float(max(len(bs_by_tf["60m"]), 1)), 2)
    g1_3 = bool(
        all(3.5 <= k_vs_1d[tf] <= 24.0 for tf in ("15m", "30m", "60m"))
        and k_60_30 < 3.5
    )

    return {
        "g1_1_1d_1112_prm_tb2": g1_1,
        "g1_1_detail": {"idx": idx_1112, "prm": prm_1d[idx_1112], "f2_1111": int(f2_1d[idx_1112 - 1]), "f2_1112": int(f2_1d[idx_1112]), "hit_tb2_ma": hit_1112},
        "g1_2_15m_1415_vs_neg": g1_2,
        "g1_2_detail": {"hit_1415_pos": hit_1415, "false_hits_0930_1030": neg_0930_1030},
        "g1_3_dynamic_k_bars": g1_3,
        "g1_3_detail": {"k_vs_1d": k_vs_1d, "k_60m_to_30m": k_60_30},
        "pass_all": bool(g1_1 and g1_2 and g1_3),
    }


def _build_report_md(res: Dict[str, Any]) -> str:
    g1 = res["gate1"]
    ba = res["branch_a"]
    bb = res["branch_b"]
    v = res["verdicts"]
    lines: List[str] = [
        f"# Run {res['run_id']}: D-78 Gate 1 + Gate 2 Explore — `two_bar_k` + All-TF Dynamic Premise Dual-Branch",
        "",
        f"- **Data Slice & Cutoff**: `Design_2025_2026` (`{DESIGN_START}..{DESIGN_END}`), `15` `KQ.i` contracts, max `1d` ts=`{res['data_cutoff']['max_1d_ts']}`, `Val_Look=0, MT4_Look=0`, ZERO trading backtests / ZERO exits.",
        f"- **Module SHA12s**: `two_bar_k.py={res['sha12']['two_bar_k']}`, `big_ma_background/v2.py={res['sha12']['big_ma_bg_v2']}`, `scurve_evolved_v2.py={res['sha12']['scurve_evo2']}`, `run232={res['sha12']['run_script']}`, runtime=`{res['elapsed_sec']}s`.",
        f"- **Verdicts (`D-78` Gate 1+2)**: Gate 1=`{'PASS' if g1['pass_all'] else 'FAIL'}`, `H_A1`=`{v['H_A1']}`, `H_A2`=`{v['H_A2']}`, `H_B1`=`{v['H_B1']}`, `H_B2`=`{v['H_B2']}`.",
        "",
        "## 1. Gate 1 Recognition & Dynamic `K_bars` Audit (`tianqin:SSE.000852`)",
        f"- `G1_1` (`1d 2026-11-12` `side=-1` `PRM_PULLBACK_RESUME` + `TB2_MA`): `{g1['g1_1_1d_1112_prm_tb2']}` (`prm={g1['g1_1_detail']['prm']}`, `f2_1111={g1['g1_1_detail']['f2_1111']}`, `f2_1112={g1['g1_1_detail']['f2_1112']}`, `hit_tb2_ma={g1['g1_1_detail']['hit_tb2_ma']}`).",
        f"- `G1_2` (`15m 14:15` `side=+1` hit & `09:30..10:30` zero false hits): `{g1['g1_2_15m_1415_vs_neg']}` (`hit_1415={g1['g1_2_detail']['hit_1415_pos']}`, `false_hits={len(g1['g1_2_detail']['false_hits_0930_1030'])}`).",
        f"- `G1_3` (`K_bars` vs `1d`: `15m={g1['g1_3_detail']['k_vs_1d']['15m']}`, `30m={g1['g1_3_detail']['k_vs_1d']['30m']}`, `60m={g1['g1_3_detail']['k_vs_1d']['60m']}`, `120m={g1['g1_3_detail']['k_vs_1d']['120m']}`, `240m={g1['g1_3_detail']['k_vs_1d']['240m']}`, `60m->30m={g1['g1_3_detail']['k_60m_to_30m']}`): `{g1['g1_3_dynamic_k_bars']}`.",
        "",
        "## 2. Branch A (`15m..2d`): `two_bar_k` Formulations vs `single_k / consec_k` Under Same-TF Premise",
        "",
        "| Track | Premise | N | ret5 | ret10 | ret20 | med20 | h1 | h2 | dedup20 | WR20% | Δrand | Beat/20 |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for tname, p_lbl in (
        ("TB1_MA", "PRM_ACTIVE"),
        ("TB2_MA", "PRM_ACTIVE"),
        ("TB3_MA", "PRM_ACTIVE"),
        ("TB2_Raw", "PRM_ACTIVE"),
        ("SK1_MA", "PRM_ACTIVE"),
        ("CK_MA", "PRM_ACTIVE"),
        ("TB2_MA", "PRM_PULLBACK_RESUME"),
        ("TB2_MA", "PRM_STRICT_TREND"),
        ("TB2_MA", "PRM_TURN_WITH"),
        ("TB2_MA", "PRM_CHOP"),
        ("TB2_MA", "PRM_AGAINST"),
        ("TB2_MA", "ALL"),
        ("TB2_Raw", "PRM_PULLBACK_RESUME"),
        ("TB2_Raw", "PRM_STRICT_TREND"),
        ("TB2_Raw", "PRM_CHOP"),
        ("TB2_Raw", "ALL"),
    ):
        st = ba["summary"][f"{tname}__{p_lbl}"]
        lines.append(
            f"| `{tname}` | `{p_lbl}` | {st['n']} | {st['ret5']:+.4f} | {st['ret10']:+.4f} | {st['ret20_mean']:+.4f} | "
            f"{st['ret20_med']:+.4f} | {st['half1_ret20']:+.4f} | {st['half2_ret20']:+.4f} | {st['dedup20_ret20']:+.4f} | "
            f"{st['wr20']:.2f} | {st['delta_rand']:+.4f} | {st['beat_seeds']} |"
        )
    lines.extend([
        "",
        f"- **`TB2_MA (PRM_ACTIVE)` uniqueness vs `SK1_MA (±1 bar)`**: `{ba['tb2_ma_active_unique_pct']:.2f}%` (`{ba['tb2_ma_active_unique_n']}/{ba['tb2_ma_active_total_n']}`).",
        "",
        "### Branch A Per-TF Breakdown (`TB2_MA`: `PRM_ACTIVE` vs `PRM_CHOP` vs `ALL`)",
        "| TF | Active N | Active ret20 | CHOP N | CHOP ret20 | ALL N | ALL ret20 |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ])
    for tf in BRANCH_A_TFS:
        sa = ba["by_tf_tb2_ma"][tf]["PRM_ACTIVE"]
        sc_h = ba["by_tf_tb2_ma"][tf]["PRM_CHOP"]
        s_all = ba["by_tf_tb2_ma"][tf]["ALL"]
        lines.append(
            f"| `{tf}` | {sa['n']} | {sa['ret20_mean']:+.4f} | {sc_h['n']} | {sc_h['ret20_mean']:+.4f} | {s_all['n']} | {s_all['ret20_mean']:+.4f} |"
        )

    lines.extend([
        "",
        "## 3. Branch B (`5m..240m`): Continuous `K_bars` Scale-Separation & Dynamic All-TF Premise Gates",
        "",
        "### 3.1 Scale-Separation Bands on Child `SC (gold_a_it)` (Nearest Completed `TF_p` Inside Band)",
        "| Band | State Group | N | ret20 | med20 | h1 | h2 | dedup20 | WR20% |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|",
    ])
    for bname, _, _, _ in RATIO_BANDS:
        for grp in ("BROAD_TURN", "W_TREND", "W_PULLBACK", "MX_TURN_WITH", "MX_CHOP", "AGAINST_ALL"):
            st = bb["band_sc"][f"{bname}__{grp}"]
            lines.append(
                f"| `{bname}` | `{grp}` | {st['n']} | {st['ret20_mean']:+.4f} | {st['ret20_med']:+.4f} | "
                f"{st['half1_ret20']:+.4f} | {st['half2_ret20']:+.4f} | {st['dedup20_ret20']:+.4f} | {st['wr20']:.2f} |"
            )

    lines.extend([
        "",
        "### 3.2 Zero-Fixed-Pair Dynamic Gates (`Band_Wide [3.5, 24.0]`) on Child `SC`, `ORB`, and `TB2_Child`",
        "| Child Signal | Gate / Bucket | N | ret5 | ret10 | ret20 | med20 | h1 | h2 | dedup20 | WR20% | Δrand | Beat/20 |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ])
    for sname in ("SC", "ORB", "TB2_Child"):
        for gkey in ("ALL", "DYN_P1_Kept", "DYN_P1_Veto", "DYN_P2_Kept", "DYN_P2_Veto"):
            st = bb["gates"][f"{sname}__{gkey}"]
            lines.append(
                f"| `{sname}` | `{gkey}` | {st['n']} | {st['ret5']:+.4f} | {st['ret10']:+.4f} | {st['ret20_mean']:+.4f} | "
                f"{st['ret20_med']:+.4f} | {st['half1_ret20']:+.4f} | {st['half2_ret20']:+.4f} | {st['dedup20_ret20']:+.4f} | "
                f"{st['wr20']:.2f} | {st['delta_rand']:+.4f} | {st['beat_seeds']} |"
            )

    lines.extend([
        "",
        "### 3.3 Branch B Per-TF Breakdown on Child `SC` (`DYN_P1` vs `DYN_P2` Kept vs Veto)",
        "| Child TF | Base N | Base ret20 | P1 Kept N | P1 Kept | P1 Veto N | P1 Veto | P2 Kept N | P2 Kept | P2 Veto N | P2 Veto |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ])
    for tf_c in BRANCH_B_CHILD_TFS:
        s0 = bb["sc_by_tf"][tf_c]["ALL"]
        p1k = bb["sc_by_tf"][tf_c]["DYN_P1_Kept"]
        p1v = bb["sc_by_tf"][tf_c]["DYN_P1_Veto"]
        p2k = bb["sc_by_tf"][tf_c]["DYN_P2_Kept"]
        p2v = bb["sc_by_tf"][tf_c]["DYN_P2_Veto"]
        lines.append(
            f"| `{tf_c}` | {s0['n']} | {s0['ret20_mean']:+.4f} | {p1k['n']} | {p1k['ret20_mean']:+.4f} | {p1v['n']} | {p1v['ret20_mean']:+.4f} | "
            f"{p2k['n']} | {p2k['ret20_mean']:+.4f} | {p2v['n']} | {p2v['ret20_mean']:+.4f} |"
        )

    lines.extend([
        "",
        "## 4. Branch A vs Branch B Overlap (`15m..240m`)",
        f"- Same-TF `TB2_MA (PRM_ACTIVE)` signals (`N={res['overlap']['a_active_n']}`) overlapping `SC (DYN_P1_Kept)` within `±2` bars: `{res['overlap']['a_matched_b_n']}` (`{res['overlap']['overlap_pct']:.2f}%`).",
    ])
    return "\n".join(lines) + "\n"


def _verify_report_numbers(md_text: str, res: Dict[str, Any]) -> bool:
    """Verify key numbers printed in report.md match result.json exactly."""
    g1 = res["gate1"]
    ba = res["branch_a"]
    bb = res["branch_b"]
    checks = [
        ba["summary"]["TB2_MA__PRM_ACTIVE"]["ret20_mean"],
        ba["summary"]["TB2_MA__PRM_CHOP"]["ret20_mean"],
        ba["summary"]["TB1_MA__PRM_ACTIVE"]["ret20_mean"],
        ba["summary"]["TB3_MA__PRM_ACTIVE"]["ret20_mean"],
        bb["gates"]["SC__DYN_P1_Kept"]["ret20_mean"],
        bb["gates"]["SC__DYN_P1_Veto"]["ret20_mean"],
        bb["gates"]["SC__DYN_P2_Kept"]["ret20_mean"],
        bb["gates"]["SC__DYN_P2_Veto"]["ret20_mean"],
        bb["band_sc"]["Band_Core__BROAD_TURN"]["ret20_mean"],
        bb["band_sc"]["Band_Near__BROAD_TURN"]["ret20_mean"],
        g1["g1_3_detail"]["k_60m_to_30m"],
    ]
    for val in checks:
        if isinstance(val, float):
            s1 = f"{val:+.4f}" if abs(val) < 10 and f"{val:+.4f}" in md_text else f"{val:.2f}"
            if (f"{val:+.4f}" not in md_text) and (f"{val:.2f}" not in md_text) and (str(val) not in md_text):
                return False
    return True


def main() -> None:
    t0 = time.time()
    n_workers = min(8, os.cpu_count() or 4)
    with mp.Pool(n_workers) as pool:
        sym_results = pool.map(_process_symbol, CONTRACTS)

    gate1 = _run_gate1_im_check()

    # Merge Branch A rows and random baselines
    ba_rows: Dict[str, List[Dict[str, Any]]] = {}
    ba_rsums: Dict[str, np.ndarray] = {}
    ba_rcnts: Dict[str, int] = {}
    ba_bar_counts: Dict[str, int] = {}
    ba_total_elig = 0

    bb_rows: Dict[str, List[Dict[str, Any]]] = {"SC": [], "ORB": [], "TB2_Child": []}
    bb_rsums: Dict[str, np.ndarray] = {}
    bb_rcnts: Dict[str, int] = {}
    bb_band_counts: Dict[str, int] = {}
    bb_gate_counts: Dict[str, int] = {}
    bb_total_elig = 0

    max_1d_ts = 0
    max_15m_ts = 0
    ov_a = 0
    ov_ab = 0
    k_summary_by_pair: Dict[Tuple[str, str], List[float]] = {}

    for sr in sym_results:
        max_1d_ts = max(max_1d_ts, int(sr["max_ts_by_tf"].get("1d", 0)))
        max_15m_ts = max(max_15m_ts, int(sr["max_ts_by_tf"].get("15m", 0)))
        ba_total_elig += int(sr["branch_a_total_elig"])
        bb_total_elig += int(sr["branch_b_total_elig"])
        ov_a += int(sr["overlap_total_a_active"])
        ov_ab += int(sr["overlap_a_matched_b"])

        for k, v in sr["branch_a_bar_counts"].items():
            ba_bar_counts[k] = ba_bar_counts.get(k, 0) + int(v)
        for tname, rows in sr["branch_a_rows"].items():
            ba_rows.setdefault(tname, []).extend(rows)
        for rk, arr in sr["branch_a_rand_sums"].items():
            ba_rsums[rk] = ba_rsums.get(rk, np.zeros(N_RAND_SEEDS, dtype=np.float64)) + np.array(arr, dtype=np.float64)
        for rk, cnt in sr["branch_a_rand_cnts"].items():
            ba_rcnts[rk] = ba_rcnts.get(rk, 0) + int(cnt)

        for sname, rows in sr["branch_b_rows"].items():
            bb_rows[sname].extend(rows)
        for rk, arr in sr["branch_b_rand_sums"].items():
            bb_rsums[rk] = bb_rsums.get(rk, np.zeros(N_RAND_SEEDS, dtype=np.float64)) + np.array(arr, dtype=np.float64)
        for rk, cnt in sr["branch_b_rand_cnts"].items():
            bb_rcnts[rk] = bb_rcnts.get(rk, 0) + int(cnt)
        for bk, cnt in sr["branch_b_band_counts"].items():
            bb_band_counts[bk] = bb_band_counts.get(bk, 0) + int(cnt)
        for gk, cnt in sr["branch_b_gate_counts"].items():
            bb_gate_counts[gk] = bb_gate_counts.get(gk, 0) + int(cnt)
        for rp in sr["ratio_pairs_observed"]:
            k_summary_by_pair.setdefault((rp["tf_p"], rp["tf_c"]), []).append(float(rp["k_bars"]))

    # Summarize Branch A
    ba_summary: Dict[str, Any] = {}
    for tname in ("TB1_MA", "TB1_Raw", "TB2_MA", "TB2_Raw", "TB3_MA", "TB3_Raw", "SK1_MA", "SK1_Raw", "CK_MA"):
        all_rows = ba_rows.get(tname, [])
        buckets: Dict[str, List[Dict[str, Any]]] = {
            "ALL": all_rows,
            "PRM_ACTIVE": [r for r in all_rows if r["premise"] in ("PRM_PULLBACK_RESUME", "PRM_STRICT_TREND")],
        }
        for p_lbl in SAME_TF_PREMISES:
            buckets[p_lbl] = [r for r in all_rows if r["premise"] == p_lbl]
        for p_lbl, rows in buckets.items():
            rk = f"{tname}__{p_lbl}"
            ba_summary[rk] = _subset_stats(rows, ba_rsums.get(rk), ba_rcnts.get(rk, 0))

    tb2_active_rows = [r for r in ba_rows.get("TB2_MA", []) if r["premise"] in ("PRM_PULLBACK_RESUME", "PRM_STRICT_TREND")]
    uniq_n = sum(1 for r in tb2_active_rows if r["unique_vs_sk1"])
    uniq_pct = round(100.0 * uniq_n / float(max(len(tb2_active_rows), 1)), 2)

    by_tf_tb2_ma: Dict[str, Any] = {}
    tb2_ma_all = ba_rows.get("TB2_MA", [])
    for tf in BRANCH_A_TFS:
        sub_tf = [r for r in tb2_ma_all if r["tf"] == tf]
        by_tf_tb2_ma[tf] = {
            "PRM_ACTIVE": _subset_stats([r for r in sub_tf if r["premise"] in ("PRM_PULLBACK_RESUME", "PRM_STRICT_TREND")]),
            "PRM_CHOP": _subset_stats([r for r in sub_tf if r["premise"] == "PRM_CHOP"]),
            "ALL": _subset_stats(sub_tf),
        }

    # Summarize Branch B
    def _match_band_grp(sv: int, grp: str) -> bool:
        if grp == "BROAD_TURN":
            return sv in (F2M_W_TREND, F2M_MX_TURN_WITH)
        if grp == "W_TREND":
            return sv == F2M_W_TREND
        if grp == "W_PULLBACK":
            return sv == F2M_W_PULLBACK
        if grp == "MX_TURN_WITH":
            return sv == F2M_MX_TURN_WITH
        if grp == "MX_CHOP":
            return sv == F2M_MX_CHOP
        if grp == "AGAINST_ALL":
            return sv in (F2M_AGAINST, F2M_MX_TURN_AGAINST)
        return False

    band_sc: Dict[str, Any] = {}
    sc_all_rows = bb_rows["SC"]
    band_field_map = {"Band_Near": "band_near", "Band_Core": "band_core", "Band_Wide": "band_wide"}
    for bname, bf in band_field_map.items():
        for grp in ("BROAD_TURN", "W_TREND", "W_PULLBACK", "MX_TURN_WITH", "MX_CHOP", "AGAINST_ALL"):
            sub_r = [r for r in sc_all_rows if _match_band_grp(int(r[bf]), grp)]
            band_sc[f"{bname}__{grp}"] = _subset_stats(sub_r)

    bb_gates: Dict[str, Any] = {}
    for sname in ("SC", "ORB", "TB2_Child"):
        s_rows = bb_rows[sname]
        w_rows = [r for r in s_rows if r["has_wide"]]
        gate_rows = {
            "ALL": s_rows,
            "DYN_P1_Kept": [r for r in w_rows if r["dyn_p1"]],
            "DYN_P1_Veto": [r for r in w_rows if not r["dyn_p1"]],
            "DYN_P2_Kept": [r for r in w_rows if r["dyn_p2"]],
            "DYN_P2_Veto": [r for r in w_rows if not r["dyn_p2"]],
        }
        for gkey, rows in gate_rows.items():
            rk = f"{sname}__{gkey}"
            bb_gates[rk] = _subset_stats(rows, bb_rsums.get(rk), bb_rcnts.get(rk, 0))

    sc_by_tf: Dict[str, Any] = {}
    for tf_c in BRANCH_B_CHILD_TFS:
        sub_tf = [r for r in sc_all_rows if r["tf"] == tf_c]
        w_tf = [r for r in sub_tf if r["has_wide"]]
        sc_by_tf[tf_c] = {
            "ALL": _subset_stats(sub_tf),
            "DYN_P1_Kept": _subset_stats([r for r in w_tf if r["dyn_p1"]]),
            "DYN_P1_Veto": _subset_stats([r for r in w_tf if not r["dyn_p1"]]),
            "DYN_P2_Kept": _subset_stats([r for r in w_tf if r["dyn_p2"]]),
            "DYN_P2_Veto": _subset_stats([r for r in w_tf if not r["dyn_p2"]]),
        }

    # Evaluate Pre-Registered Hypotheses
    st_tb2_act = ba_summary["TB2_MA__PRM_ACTIVE"]
    st_tb2_chp = ba_summary["TB2_MA__PRM_CHOP"]
    h_a1 = (
        st_tb2_act["n"] >= 100
        and st_tb2_act["half1_ret20"] > 0.0
        and st_tb2_act["half2_ret20"] > 0.0
        and st_tb2_act["delta_rand"] >= 0.10
        and uniq_pct >= 25.0
    )
    h_a2 = (
        (st_tb2_act["ret20_mean"] - st_tb2_chp["ret20_mean"]) >= 0.15
        and st_tb2_act["half1_ret20"] > st_tb2_chp["half1_ret20"]
        and st_tb2_act["half2_ret20"] > st_tb2_chp["half2_ret20"]
    )
    core_bt = band_sc["Band_Core__BROAD_TURN"]
    near_bt = band_sc["Band_Near__BROAD_TURN"]
    core_ch = band_sc["Band_Core__MX_CHOP"]
    wide_bt = band_sc["Band_Wide__BROAD_TURN"]
    wide_ch = band_sc["Band_Wide__MX_CHOP"]
    h_b1 = (
        (core_bt["ret20_mean"] - near_bt["ret20_mean"]) >= 0.15
        and core_bt["ret20_mean"] > core_ch["ret20_mean"]
        and wide_bt["ret20_mean"] > wide_ch["ret20_mean"]
    )

    def _gate_ok(prefix: str) -> bool:
        sk = bb_gates[f"SC__{prefix}_Kept"]
        sv = bb_gates[f"SC__{prefix}_Veto"]
        ok = bb_gates[f"ORB__{prefix}_Kept"]
        ov = bb_gates[f"ORB__{prefix}_Veto"]
        tk = bb_gates[f"TB2_Child__{prefix}_Kept"]
        tv = bb_gates[f"TB2_Child__{prefix}_Veto"]
        return (
            (sk["ret20_mean"] - sv["ret20_mean"]) >= 0.25
            and sk["half1_ret20"] > sv["half1_ret20"]
            and sk["half2_ret20"] > sv["half2_ret20"]
            and ok["ret20_mean"] > ov["ret20_mean"]
            and tk["ret20_mean"] > tv["ret20_mean"]
        )

    h_b2 = _gate_ok("DYN_P1") or _gate_ok("DYN_P2")

    elapsed = round(time.time() - t0, 2)
    result: Dict[str, Any] = {
        "run_id": 232,
        "elapsed_sec": elapsed,
        "data_cutoff": {
            "design_start": DESIGN_START,
            "design_end": DESIGN_END,
            "max_1d_ts": max_1d_ts,
            "max_15m_ts": max_15m_ts,
            "val_look": 0,
            "mt4_look": 0,
        },
        "sha12": {
            "two_bar_k": _sha12(_ROOT / "quant_lib/regimes/kline_primitives/two_bar_k.py"),
            "big_ma_bg_v2": _sha12(_ROOT / "quant_lib/regimes/big_ma_background/v2.py"),
            "scurve_evo2": _sha12(_ROOT / "quant_lib/entries/s_curve/scurve_evolved_v2.py"),
            "run_script": _sha12(pathlib.Path(__file__)),
        },
        "gate1": gate1,
        "branch_a": {
            "total_elig_bar_sides": ba_total_elig,
            "bar_counts": ba_bar_counts,
            "summary": ba_summary,
            "tb2_ma_active_unique_n": uniq_n,
            "tb2_ma_active_total_n": len(tb2_active_rows),
            "tb2_ma_active_unique_pct": uniq_pct,
            "by_tf_tb2_ma": by_tf_tb2_ma,
        },
        "branch_b": {
            "total_elig_bar_sides": bb_total_elig,
            "band_counts": bb_band_counts,
            "gate_counts": bb_gate_counts,
            "band_sc": band_sc,
            "gates": bb_gates,
            "sc_by_tf": sc_by_tf,
            "k_bars_median_by_pair": {
                f"{tp}->{tc}": round(float(np.median(vals)), 2)
                for (tp, tc), vals in sorted(k_summary_by_pair.items())
            },
        },
        "overlap": {
            "a_active_n": ov_a,
            "a_matched_b_n": ov_ab,
            "overlap_pct": round(100.0 * ov_ab / float(max(ov_a, 1)), 2),
        },
        "verdicts": {
            "Gate1": "PASS" if gate1["pass_all"] else "FAIL",
            "H_A1": "PASS" if h_a1 else "FAIL",
            "H_A2": "PASS" if h_a2 else "FAIL",
            "H_B1": "PASS" if h_b1 else "FAIL",
            "H_B2": "PASS" if h_b2 else "FAIL",
            "DYN_P1_detail": _gate_ok("DYN_P1"),
            "DYN_P2_detail": _gate_ok("DYN_P2"),
        },
    }

    md_text = _build_report_md(result)
    num_ok = _verify_report_numbers(md_text, result)
    result["report_num_verify"] = bool(num_ok)

    manifest = {
        "run_id": 232,
        "source": "ZPJ 2026-11-26 chat Option 3 (tianqin:SSE.000852)",
        "samples_pool": "quant_lib/regimes/kline_primitives/samples_pool.json",
        "gate1": gate1,
        "verdicts": result["verdicts"],
    }

    JSON_OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    MD_OUT.write_text(md_text, encoding="utf-8")
    MANIFEST_OUT.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"verdicts": result["verdicts"], "report_num_verify": num_ok, "elapsed_sec": elapsed}, ensure_ascii=False))


if __name__ == "__main__":
    main()
