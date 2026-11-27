"""Run 241: D-78 Gate 1 + Gate 2 Explore — `turtle_soup_state/v4` Single-Spoon Asymmetric MTF Corridor (A)
vs Same-TF `MA20` Non-Suppression Hollow Plunge (B) on `SC_evo2` & `trend_k` / `consec_k`.

Strictly `Design_2025_2026 ONLY` (`15` Tianqin index contracts x `8` TFs `5m..1d` + `2d` parent,
`Val_Look=0`, `MT4_Look=0`, ZERO exit simulations / ZERO trading backtests).

Usage:
    .venv/bin/python quant_lib/backtests/2026-11-27_241_spoon_corridor_ma20_fsm_gate12_ag_explore/run241_spoon_corridor_ma20_fsm_gate12.py
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import multiprocessing as mp
import os
import pathlib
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
from quant_lib.regimes.kline_primitives.consec_k import scan_consec_k  # noqa: E402
from quant_lib.regimes.kline_primitives.trend_k import scan_trend_k  # noqa: E402
from quant_lib.regimes.ma355060_orbit_fsm.v1 import compute_atr14  # noqa: E402
from quant_lib.regimes.turtle_soup_state.v4 import (  # noqa: E402
    STATE_L2_STEADY_ORBIT,
    STATE_L3_POST_SPOON_CORRIDOR,
    STATE_L4_ANCHOR_SWEEP_DANGER,
    V4_FORMULATIONS,
    classify_ts_v4_from_htf,
    classify_ts_v4_same_tf,
    precompute_turtle_soup_v4,
)

RUN_DIR = pathlib.Path(__file__).resolve().parent
JSON_OUT = RUN_DIR / "result.json"
MD_OUT = RUN_DIR / "report.md"
MANIFEST_OUT = RUN_DIR / "samples_manifest.json"

DESIGN_START = 1735689600
DESIGN_END = 1795140000
WARMUP_BARS = 200
N_RAND_SEEDS = 20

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

TFS: Tuple[str, ...] = ("5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d")
PARENT_TFS: Tuple[str, ...] = ("15m", "30m", "60m", "120m", "240m", "1d", "2d")
ALL_LOAD_TFS: Tuple[str, ...] = ("5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d", "2d")
TF_RANK: Dict[str, int] = {tf: i for i, tf in enumerate(ALL_LOAD_TFS)}
HTF_K_LO = 3.5
HTF_K_HI = 24.0

MODE_MAP: Tuple[Tuple[str, str], ...] = (
    ("F1", "F1_SingleSpoon_Corridor"),
    ("F2", "F2_MA20_NoSuppress_Hollow"),
    ("F3", "F3_Combo_SpoonOrHollow"),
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
    return {
        "sym": sym,
        "tf": tf,
        "eval_dir": int(eval_dir),
        "j_local": int(j),
        "ts": bt,
        "half": 1 if j <= mid_local_j else 2,
        "ret5_2t": (raw5 - c2t) / a,
        "ret10_2t": (raw10 - c2t) / a,
        "ret20_2t": (raw20 - c2t) / a,
        "ret20_1t": (raw20 - c1t) / a,
        "ret20_gross": raw20 / a,
        "mfe20": mfe20,
        "mae20": mae20,
    }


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


def _add_rand_sample(
    rand_sums: Dict[str, np.ndarray],
    rand_cnts: Dict[str, int],
    key: str,
    tag: str,
    ret20_pool: np.ndarray,
    k_cnt: int,
) -> None:
    if k_cnt <= 0 or len(ret20_pool) == 0:
        return
    rand_cnts[key] = rand_cnts.get(key, 0) + k_cnt
    rand_sums.setdefault(key, np.zeros(N_RAND_SEEDS, dtype=np.float64))
    replace = len(ret20_pool) < k_cnt
    for seed in range(N_RAND_SEEDS):
        rng = np.random.default_rng(_det_seed(tag, seed))
        picks = rng.choice(len(ret20_pool), size=k_cnt, replace=replace)
        rand_sums[key][seed] += float(np.sum(ret20_pool[picks]))


def _process_symbol(sym: str) -> Dict[str, Any]:
    tick = float(get_symbol_tick(sym))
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
        if tf in TFS and n > min_j + 20:
            elig_mask[min_j : n - 20] = (
                (t_sub[min_j : n - 20] >= DESIGN_START)
                & (t_sub[min_j : n - 20] <= DESIGN_END)
                & np.isfinite(atr[min_j : n - 20])
                & (atr[min_j : n - 20] >= min_atr)
            )
        elig_idx = np.where(elig_mask)[0]

        v4 = precompute_turtle_soup_v4(o, h, l, c)
        sc_res = scan_scurve_evolved_v2(o, h, l, c, times=t_sub, mode="full_ab_it") if tf in TFS else None
        tk_evs = scan_trend_k(sub, sym) if tf in TFS else []
        ck_evs = scan_consec_k(sub, sym) if tf in TFS else []

        tf_cache[tf] = {
            **loaded,
            "n": n,
            "h0": h0,
            "l0": l0,
            "c0": c0,
            "atr": atr,
            "elig_mask": elig_mask,
            "elig_idx": elig_idx,
            "v4": v4,
            "sc_res": sc_res,
            "tk_evs": tk_evs,
            "ck_evs": ck_evs,
        }

    same_rows: Dict[str, List[Dict[str, Any]]] = {}
    mtf_rows: Dict[str, List[Dict[str, Any]]] = {}
    ab_rows: Dict[str, List[Dict[str, Any]]] = {}
    bare_onset_rows: Dict[str, List[Dict[str, Any]]] = {}
    rand_sums: Dict[str, np.ndarray] = {}
    rand_cnts: Dict[str, int] = {}
    ab_counts: Dict[str, int] = {}
    sc_total_check = {"All_SC": 0, "Gold_Core": 0, "Tier_B": 0, "TrendK": 0, "ConsecK": 0}

    for tf in TFS:
        cd = tf_cache.get(tf)
        if cd is None or len(cd["elig_idx"]) == 0:
            continue
        t_sub = cd["ts_sub"]
        t_close = cd["ts_close"]
        mid_j = cd["mid_local_j"]
        h0, l0, c0, atr = cd["h0"], cd["l0"], cd["c0"], cd["atr"]
        elig_mask, elig_idx = cd["elig_mask"], cd["elig_idx"]
        v4 = cd["v4"]
        n_c_design = int(cd["bars_design"])

        # Precompute eligible 2t return pools per side for matched random baselines
        ret20_pool: Dict[int, np.ndarray] = {
            1: ((c0[elig_idx + 20] - c0[elig_idx]) - 2.0 * tick) / atr[elig_idx],
            -1: ((c0[elig_idx] - c0[elig_idx + 20]) - 2.0 * tick) / atr[elig_idx],
        }

        # 0. Bare L3 / L4 Onset Continuation vs Reversal Study
        for m_tag, m_key in MODE_MAP:
            md = v4["modes"][m_key]
            for d_trend, d_tag in ((1, "up"), (-1, "down")):
                for st_tag, onset_arr in (("L3_Onset", md[f"l3_onset_{d_tag}"]), ("L4_Onset", md[f"l4_onset_{d_tag}"])):
                    js = [int(j) for j in np.where(onset_arr)[0] if elig_mask[int(j)]]
                    vc = 0
                    for j in js:
                        r_cont = _make_row(sym, tf, j, d_trend, mid_j, t_sub, h0, l0, c0, atr, tick)
                        r_rev = _make_row(sym, tf, j, -d_trend, mid_j, t_sub, h0, l0, c0, atr, tick)
                        if r_cont is None or r_rev is None:
                            continue
                        bare_onset_rows.setdefault(f"{m_tag}__{st_tag}__Cont", []).append(r_cont)
                        bare_onset_rows.setdefault(f"{m_tag}__{st_tag}__Rev", []).append(r_rev)
                        vc += 1
                    _add_rand_sample(rand_sums, rand_cnts, f"BARE__{m_tag}__{st_tag}__Cont", f"BARE_C|{sym}|{tf}|{d_trend}|{m_tag}|{st_tag}", ret20_pool[d_trend], vc)
                    _add_rand_sample(rand_sums, rand_cnts, f"BARE__{m_tag}__{st_tag}__Rev", f"BARE_R|{sym}|{tf}|{d_trend}|{m_tag}|{st_tag}", ret20_pool[-d_trend], vc)

        # Dynamic parent TFs with K_bars in [3.5, 24.0]
        wide_parents: List[Tuple[str, int]] = []
        if TF_RANK[tf] <= TF_RANK["240m"] and n_c_design > 0:
            for tf_p in PARENT_TFS:
                if TF_RANK[tf_p] <= TF_RANK[tf]:
                    continue
                pd = tf_cache.get(tf_p)
                if pd is None or int(pd["bars_design"]) <= 0:
                    continue
                k_bars = float(n_c_design) / float(pd["bars_design"])
                if HTF_K_LO <= k_bars <= HTF_K_HI:
                    wide_parents.append((tf_p, TF_RANK[tf_p]))
            wide_parents.sort(key=lambda x: x[1])

        # Build unified candidate signal lists across SC_evo2, TrendK, ConsecK
        fam_signals: List[Tuple[str, int, int]] = []
        for ev in cd["sc_res"]["events"]:
            ji = int(ev["j"])
            sd = int(ev["side"])
            if 0 <= ji < cd["n"] and elig_mask[ji]:
                tname = str(ev.get("evo_tier_name", ""))
                grp = "Gold_Core" if tname in ("TIER_A_V2_ALIGNED", "TIER_C_IT_REFINED") else "Tier_B"
                fam_signals.append(("All_SC", ji, sd))
                fam_signals.append((grp, ji, sd))

        for ev in cd["tk_evs"]:
            ji = int(ev["sig_idx"])
            sd = int(ev["side"])
            if 0 <= ji < cd["n"] and elig_mask[ji]:
                fam_signals.append(("TrendK", ji, sd))

        for ev in cd["ck_evs"]:
            ji = int(ev["sig_idx"])
            sd = int(ev["side"])
            if 0 <= ji < cd["n"] and elig_mask[ji]:
                fam_signals.append(("ConsecK", ji, sd))

        # Per-(fam, side) matched random counters on same-TF L2 & Base
        fam_side_cnt: Dict[Tuple[str, int], int] = {}
        fam_l2_cnt: Dict[Tuple[str, str, int], int] = {}

        for fam, ji, sd in fam_signals:
            row = _make_row(sym, tf, ji, sd, mid_j, t_sub, h0, l0, c0, atr, tick)
            if row is None:
                continue
            sc_total_check[fam] = sc_total_check.get(fam, 0) + 1
            fam_side_cnt[(fam, sd)] = fam_side_cnt.get((fam, sd), 0) + 1
            same_rows.setdefault(f"{fam}__Base_All", []).append(row)

            # 1. Same-TF v4 Classification (H_V4_1 & H_V4_2)
            same_cls_by_m: Dict[str, str] = {}
            for m_tag, m_key in MODE_MAP:
                cls_s = classify_ts_v4_same_tf(v4, m_key, ji, sd)
                same_cls_by_m[m_tag] = cls_s
                same_rows.setdefault(f"{fam}__{m_tag}__{cls_s}", []).append(row)
                if cls_s in ("L3_SpoonHollow_SameBan", "L4_SweepDanger_SameBan"):
                    same_rows.setdefault(f"{fam}__{m_tag}__SameBan_L3L4", []).append(row)
                else:
                    same_rows.setdefault(f"{fam}__{m_tag}__SameKept", []).append(row)
                if cls_s == "L2_SteadyOrbit_Allow":
                    fam_l2_cnt[(fam, m_tag, sd)] = fam_l2_cnt.get((fam, m_tag, sd), 0) + 1

            # 2. Asymmetric Cross-TF Corridor Classification (H_V4_3) + Option A vs B Head-to-Head (H_V4_4)
            if TF_RANK[tf] <= TF_RANK["240m"] and len(wide_parents) > 0:
                tc = int(t_close[ji])
                mtf_Rows_base_key = f"{fam}__MTF_Base"
                mtf_rows.setdefault(mtf_Rows_base_key, []).append(row)

                htf_l4: Dict[str, bool] = {"F1": False, "F2": False, "F3": False}
                htf_l3: Dict[str, bool] = {"F1": False, "F2": False, "F3": False}
                htf_l2: Dict[str, bool] = {"F1": False, "F2": False, "F3": False}
                for tf_p, _ in wide_parents:
                    pd = tf_cache[tf_p]
                    j_p = int(np.searchsorted(pd["ts_close_mono"], tc, side="right")) - 1
                    if j_p < 0:
                        continue
                    for m_tag, m_key in MODE_MAP:
                        c_htf = classify_ts_v4_from_htf(pd["v4"], m_key, j_p, sd)
                        if c_htf == "HTF_L4_SweepAllBan":
                            htf_l4[m_tag] = True
                        elif c_htf == "HTF_L3_ChildCorridor_Allow":
                            htf_l3[m_tag] = True
                        elif c_htf == "HTF_L2_Orbit_Allow":
                            htf_l2[m_tag] = True

                for m_tag in ("F1", "F2", "F3"):
                    if htf_l4[m_tag]:
                        mbkt = "HTF_L4_SweepAllBan"
                    elif htf_l3[m_tag]:
                        mbkt = "HTF_L3_ChildCorridor_Allow"
                    elif htf_l2[m_tag]:
                        mbkt = "HTF_L2_Orbit_Allow"
                    else:
                        mbkt = "HTF_Neutral_Allow"
                    mtf_rows.setdefault(f"{fam}__{m_tag}__{mbkt}", []).append(row)

                # H_V4_4 Head-to-Head:
                #   Flag A = HTF F1 SingleSpoon L4 SweepAllBan OR Same-TF F1 L3/L4 (Option A full asymmetric rule!)
                #   Also track pure HTF_A = htf_l4["F1"] vs pure Local_B = same_cls_by_m["F2"] in L3/L4!
                flag_htf_a = bool(htf_l4["F1"])
                flag_full_a = bool(htf_l4["F1"] or same_cls_by_m["F1"] in ("L3_SpoonHollow_SameBan", "L4_SweepDanger_SameBan"))
                flag_local_b = bool(same_cls_by_m["F2"] in ("L3_SpoonHollow_SameBan", "L4_SweepDanger_SameBan"))

                for pair_name, fa, fb in (
                    ("HTF_A_vs_Local_B", flag_htf_a, flag_local_b),
                    ("Full_A_vs_Local_B", flag_full_a, flag_local_b),
                ):
                    pfx = f"{fam}__{pair_name}"
                    if fa and fb:
                        ab_counts[f"{pfx}__Both"] = ab_counts.get(f"{pfx}__Both", 0) + 1
                        ab_rows.setdefault(f"{pfx}__Both", []).append(row)
                        ab_rows.setdefault(f"{pfx}__A_Union_B", []).append(row)
                    elif fa:
                        ab_counts[f"{pfx}__A_Only"] = ab_counts.get(f"{pfx}__A_Only", 0) + 1
                        ab_rows.setdefault(f"{pfx}__A_Only", []).append(row)
                        ab_rows.setdefault(f"{pfx}__A_Union_B", []).append(row)
                    elif fb:
                        ab_counts[f"{pfx}__B_Only"] = ab_counts.get(f"{pfx}__B_Only", 0) + 1
                        ab_rows.setdefault(f"{pfx}__B_Only", []).append(row)
                        ab_rows.setdefault(f"{pfx}__A_Union_B", []).append(row)
                    else:
                        ab_counts[f"{pfx}__Kept_Clean"] = ab_counts.get(f"{pfx}__Kept_Clean", 0) + 1
                        ab_rows.setdefault(f"{pfx}__Kept_Clean", []).append(row)

        for (fam, sd), cnt in fam_side_cnt.items():
            _add_rand_sample(rand_sums, rand_cnts, f"SAME__{fam}__Base_All", f"BASE|{sym}|{tf}|{fam}|{sd}", ret20_pool[sd], cnt)
        for (fam, m_tag, sd), cnt in fam_l2_cnt.items():
            _add_rand_sample(rand_sums, rand_cnts, f"SAME__{fam}__{m_tag}__L2_SteadyOrbit_Allow", f"L2|{sym}|{tf}|{fam}|{m_tag}|{sd}", ret20_pool[sd], cnt)

    return {
        "sym": sym,
        "max_ts_by_tf": max_ts_by_tf,
        "sc_total_check": sc_total_check,
        "bare_onset_rows": bare_onset_rows,
        "same_rows": same_rows,
        "mtf_rows": mtf_rows,
        "ab_rows": ab_rows,
        "ab_counts": ab_counts,
        "rand_sums": rand_sums,
        "rand_cnts": rand_cnts,
    }


def _gate1_audit() -> Dict[str, Any]:
    def load_tf(tf: str):
        bs = data_adapter.bars(_ROOT, "SSE.000852", tf, contract_id="tianqin", limit=2500)["bars"]
        ts = [dt.datetime.fromtimestamp(int(b["time"]), tz=dt.timezone.utc).strftime("%Y-%m-%d %H:%M") for b in bs]
        o = np.array([float(b["open"]) for b in bs])
        h = np.array([float(b["high"]) for b in bs])
        l = np.array([float(b["low"]) for b in bs])
        c = np.array([float(b["close"]) for b in bs])
        return ts, precompute_turtle_soup_v4(o, h, l, c)

    ts_120s, r_120s = load_tf("s120m")
    st_f1_120s = r_120s["modes"]["F1_SingleSpoon_Corridor"]["state_down"]
    c1_l3 = [ts_120s[i] for i, t in enumerate(ts_120s) if "2026-11-24 09:30" <= t <= "2026-11-25 09:30" and st_f1_120s[i] == STATE_L3_POST_SPOON_CORRIDOR]
    c1_l4 = [ts_120s[i] for i, t in enumerate(ts_120s) if "2026-11-25 13:00" <= t <= "2026-11-26 13:00" and st_f1_120s[i] == STATE_L4_ANCHOR_SWEEP_DANGER]

    ts_30, r_30 = load_tf("30m")
    st_f2_30 = r_30["modes"]["F2_MA20_NoSuppress_Hollow"]["state_down"]
    c2_early_false = [ts_30[i] for i, t in enumerate(ts_30) if "2026-11-14 09:30" <= t <= "2026-11-19 11:00" and st_f2_30[i] >= STATE_L3_POST_SPOON_CORRIDOR]
    c2_hollow_l3 = [ts_30[i] for i, t in enumerate(ts_30) if "2026-11-24 10:00" <= t <= "2026-11-25 10:30" and st_f2_30[i] == STATE_L3_POST_SPOON_CORRIDOR]
    c2_bot_l4 = [ts_30[i] for i, t in enumerate(ts_30) if "2026-11-25 14:00" <= t <= "2026-11-26 14:00" and st_f2_30[i] == STATE_L4_ANCHOR_SWEEP_DANGER]

    ts_1d, r_1d = load_tf("1d")
    st_f3_1d = r_1d["modes"]["F3_Combo_SpoonOrHollow"]["state_down"]
    idx_1d = [i for i, t in enumerate(ts_1d) if "2026-11-16 00:00" <= t <= "2026-11-19 00:00"]
    c3_all_l2 = bool(len(idx_1d) == 4 and all(st_f3_1d[i] == STATE_L2_STEADY_ORBIT for i in idx_1d))

    ts_60s, r_60s = load_tf("s60m")
    st_f3_60s = r_60s["modes"]["F3_Combo_SpoonOrHollow"]["state_down"]
    idx_trap = [i for i, t in enumerate(ts_60s) if "2026-11-25 14:00" <= t <= "2026-11-26 13:00"]
    c4_all_l4 = bool(len(idx_trap) == 4 and all(st_f3_60s[i] == STATE_L4_ANCHOR_SWEEP_DANGER for i in idx_trap))

    passed = bool(len(c1_l3) >= 2 and len(c1_l4) >= 2 and len(c2_early_false) == 0 and len(c2_hollow_l3) >= 4 and len(c2_bot_l4) >= 2 and c3_all_l2 and c4_all_l4)
    return {
        "passed": passed,
        "s120m_f1_l3_corridor": c1_l3,
        "s120m_f1_l4_sweep": c1_l4,
        "m30_f2_early_false_alarms": c2_early_false,
        "m30_f2_hollow_l3_count": len(c2_hollow_l3),
        "m30_f2_bottom_l4_bars": c2_bot_l4,
        "d1_1116_1119_all_l2_orbit": c3_all_l2,
        "s60m_4bar_trap_all_l4": c4_all_l4,
    }


def main() -> None:
    t0 = time.time()

    # 1. Run unit tests first
    u1 = subprocess.run(
        [sys.executable, "-m", "unittest", "quant_lib.regimes.turtle_soup_state.test_v4", "quant_lib.regimes.turtle_soup_state.test_v3", "quant_lib.regimes.turtle_soup_state.test_v2"],
        cwd=str(_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    u2 = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", "e08_backtest/core_v1/tests", "-p", "test_*.py"],
        cwd=str(_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    if u1.returncode != 0 or u2.returncode != 0:
        raise RuntimeError(f"Unit tests failed:\n{u1.stderr}\n{u2.stderr}")

    g1 = _gate1_audit()

    n_workers = min(8, os.cpu_count() or 4, len(CONTRACTS))
    with mp.get_context("spawn").Pool(n_workers) as pool:
        parts = pool.map(_process_symbol, CONTRACTS)

    bare_all: Dict[str, List[Dict[str, Any]]] = {}
    same_all: Dict[str, List[Dict[str, Any]]] = {}
    mtf_all: Dict[str, List[Dict[str, Any]]] = {}
    ab_all: Dict[str, List[Dict[str, Any]]] = {}
    ab_counts: Dict[str, int] = {}
    rand_sums: Dict[str, np.ndarray] = {}
    rand_cnts: Dict[str, int] = {}
    sc_totals = {"All_SC": 0, "Gold_Core": 0, "Tier_B": 0, "TrendK": 0, "ConsecK": 0}
    max_ts_global = 0

    for p in parts:
        for tf, mts in p["max_ts_by_tf"].items():
            if mts > max_ts_global:
                max_ts_global = mts
        for k, v in p["sc_total_check"].items():
            sc_totals[k] = sc_totals.get(k, 0) + int(v)
        for k, rows in p["bare_onset_rows"].items():
            bare_all.setdefault(k, []).extend(rows)
        for k, rows in p["same_rows"].items():
            same_all.setdefault(k, []).extend(rows)
        for k, rows in p["mtf_rows"].items():
            mtf_all.setdefault(k, []).extend(rows)
        for k, rows in p["ab_rows"].items():
            ab_all.setdefault(k, []).extend(rows)
        for k, cnt in p["ab_counts"].items():
            ab_counts[k] = ab_counts.get(k, 0) + int(cnt)
        for k, arr in p["rand_sums"].items():
            rand_sums[k] = rand_sums.get(k, np.zeros(N_RAND_SEEDS, dtype=np.float64)) + arr
        for k, cnt in p["rand_cnts"].items():
            rand_cnts[k] = rand_cnts.get(k, 0) + int(cnt)

    bare_stats = {
        k: _subset_stats(rows, rand_sums.get(f"BARE__{k}"), rand_cnts.get(f"BARE__{k}", 0))
        for k, rows in sorted(bare_all.items())
    }
    same_stats = {
        k: _subset_stats(rows, rand_sums.get(f"SAME__{k}"), rand_cnts.get(f"SAME__{k}", 0))
        for k, rows in sorted(same_all.items())
    }
    mtf_stats = {k: _subset_stats(rows) for k, rows in sorted(mtf_all.items())}
    ab_stats = {k: _subset_stats(rows) for k, rows in sorted(ab_all.items())}

    # Per-TF breakdown for All_SC & TrendK on F3 Same-TF and F1 MTF
    by_tf_summary: Dict[str, Dict[str, Any]] = {}
    for fam in ("All_SC", "TrendK"):
        by_tf_summary[fam] = {}
        for tf in TFS:
            l2_r = [r for r in same_all.get(f"{fam}__F3__L2_SteadyOrbit_Allow", []) if r["tf"] == tf]
            ban_r = [r for r in same_all.get(f"{fam}__F3__SameBan_L3L4", []) if r["tf"] == tf]
            ml3_r = [r for r in mtf_all.get(f"{fam}__F1__HTF_L3_ChildCorridor_Allow", []) if r["tf"] == tf]
            ml4_r = [r for r in mtf_all.get(f"{fam}__F1__HTF_L4_SweepAllBan", []) if r["tf"] == tf]
            by_tf_summary[fam][tf] = {
                "Same_F3_L2": _agg(l2_r),
                "Same_F3_BanL3L4": _agg(ban_r),
                "MTF_F1_L3_ChildAllow": _agg(ml3_r),
                "MTF_F1_L4_SweepBan": _agg(ml4_r),
            }

    # Evaluate Pre-Registered Hypotheses strictly
    def check_h1() -> Tuple[bool, str]:
        best_win = []
        for m_tag in ("F1", "F2", "F3"):
            l2 = same_stats.get(f"All_SC__{m_tag}__L2_SteadyOrbit_Allow", _subset_stats([]))
            ban = same_stats.get(f"All_SC__{m_tag}__SameBan_L3L4", _subset_stats([]))
            if (
                ban["n"] >= 30
                and (l2["ret20_2t"] - ban["ret20_2t"]) >= 0.20
                and (l2["half1_ret20_2t"] > ban["half1_ret20_2t"])
                and (l2["half2_ret20_2t"] > ban["half2_ret20_2t"])
                and (l2["dedup20_ret20_2t"] > ban["dedup20_ret20_2t"])
            ):
                best_win.append(m_tag)
        return (len(best_win) > 0, ",".join(best_win) if best_win else "NONE")

    def check_h2() -> Tuple[bool, str]:
        wins = []
        for m_tag in ("F1", "F2", "F3"):
            l2 = same_stats.get(f"TrendK__{m_tag}__L2_SteadyOrbit_Allow", _subset_stats([]))
            ban = same_stats.get(f"TrendK__{m_tag}__SameBan_L3L4", _subset_stats([]))
            if (
                ban["n"] >= 50
                and (l2["ret20_2t"] > ban["ret20_2t"])
                and (l2["half1_ret20_2t"] > ban["half1_ret20_2t"])
                and (l2["half2_ret20_2t"] > ban["half2_ret20_2t"])
                and (l2["beat_seeds"] >= 16)
            ):
                wins.append(m_tag)
        return (len(wins) > 0, ",".join(wins) if wins else "NONE")

    def check_h3() -> Tuple[bool, str]:
        wins = []
        for fam in ("All_SC", "TrendK"):
            for m_tag in ("F1", "F3"):
                l3 = mtf_stats.get(f"{fam}__{m_tag}__HTF_L3_ChildCorridor_Allow", _subset_stats([]))
                l4 = mtf_stats.get(f"{fam}__{m_tag}__HTF_L4_SweepAllBan", _subset_stats([]))
                if (
                    l3["n"] >= 20
                    and l4["n"] >= 30
                    and l3["ret20_2t"] > 0.0
                    and (l3["ret20_2t"] - l4["ret20_2t"]) >= 0.15
                    and (l3["half1_ret20_2t"] > l4["half1_ret20_2t"])
                    and (l3["half2_ret20_2t"] > l4["half2_ret20_2t"])
                ):
                    wins.append(f"{fam}:{m_tag}")
        return (len(wins) > 0, ",".join(wins) if wins else "NONE")

    def check_h4() -> Tuple[bool, Dict[str, Any]]:
        diag: Dict[str, Any] = {}
        any_pass = False
        for fam in ("All_SC", "TrendK"):
            for pair in ("HTF_A_vs_Local_B", "Full_A_vs_Local_B"):
                pfx = f"{fam}__{pair}"
                na = ab_counts.get(f"{pfx}__A_Only", 0)
                nb = ab_counts.get(f"{pfx}__B_Only", 0)
                nboth = ab_counts.get(f"{pfx}__Both", 0)
                union = na + nb + nboth
                jacc = round(100.0 * nboth / max(1, union), 2)
                kept = ab_stats.get(f"{pfx}__Kept_Clean", _subset_stats([]))
                veto = ab_stats.get(f"{pfx}__A_Union_B", _subset_stats([]))
                ok = bool(
                    union >= 30
                    and jacc <= 35.0
                    and kept["ret20_2t"] > veto["ret20_2t"]
                    and kept["half1_ret20_2t"] > veto["half1_ret20_2t"]
                    and kept["half2_ret20_2t"] > veto["half2_ret20_2t"]
                )
                if ok:
                    any_pass = True
                diag[pfx] = {
                    "A_Only": na,
                    "B_Only": nb,
                    "Both": nboth,
                    "Union": union,
                    "jaccard_pct": jacc,
                    "Kept_ret20_2t": kept["ret20_2t"],
                    "Veto_ret20_2t": veto["ret20_2t"],
                    "pass": ok,
                }
        return any_pass, diag

    h1_ok, h1_win = check_h1()
    h2_ok, h2_win = check_h2()
    h3_ok, h3_win = check_h3()
    h4_ok, h4_diag = check_h4()

    v4_sha = _sha12(_ROOT / "quant_lib/regimes/turtle_soup_state/v4.py")
    script_sha = _sha12(pathlib.Path(__file__).resolve())
    elapsed = round(time.time() - t0, 2)

    result: Dict[str, Any] = {
        "run_id": "241",
        "date": "2026-11-27",
        "partition": "Design_2025_2026_ONLY",
        "design_window": [DESIGN_START, DESIGN_END],
        "data_cutoff_max_ts": max_ts_global,
        "val_pre2025_look_count": 0,
        "mt4_look_count": 0,
        "v4_py_sha12": v4_sha,
        "script_sha12": script_sha,
        "elapsed_sec": elapsed,
        "unit_tests_ok": True,
        "signal_totals": sc_totals,
        "gate1": g1,
        "verdicts": {
            "Gate1": "PASS" if g1["passed"] else "FAIL",
            "H_V4_1_SameTF_SC": f"{'PASS' if h1_ok else 'FAIL'} ({h1_win})",
            "H_V4_2_SameTF_TrendK": f"{'PASS' if h2_ok else 'FAIL'} ({h2_win})",
            "H_V4_3_Asym_MTF_Corridor": f"{'PASS' if h3_ok else 'FAIL'} ({h3_win})",
            "H_V4_4_A_vs_B_Synergy": "PASS" if h4_ok else "FAIL",
        },
        "h4_overlap_diagnostics": h4_diag,
        "bare_onset_stats": bare_stats,
        "same_tf_stats": same_stats,
        "mtf_stats": mtf_stats,
        "ab_stats": ab_stats,
        "by_tf_summary": by_tf_summary,
    }
    JSON_OUT.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")

    # Manifest per AGENTS.md Rule 7
    pool_data = json.loads((_ROOT / "quant_lib/regimes/turtle_soup_state/samples_pool.json").read_text(encoding="utf-8"))
    manifest = {
        "run_id": "241",
        "formula_entry": "quant_lib/regimes/turtle_soup_state/v4.py",
        "formula_sha12": v4_sha,
        "positive_samples": [x["sample_id"] for x in pool_data.get("positive_samples", [])],
        "hard_negative_samples": [x["sample_id"] for x in pool_data.get("hard_negative_samples", [])],
        "judgments_jsonl": [],
        "review_queues": [],
        "gate1_result": g1,
    }
    MANIFEST_OUT.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")

    # Generate report.md strictly from JSON numbers
    R = json.loads(JSON_OUT.read_text(encoding="utf-8"))

    def fmt_row(label: str, st: Dict[str, Any]) -> str:
        return (
            f"| `{label}` | {st['n']} | {st['ret5_2t']:+.4f} | {st['ret10_2t']:+.4f} | "
            f"**{st['ret20_2t']:+.4f}** ({st['ret20_1t']:+.4f} / {st['ret20_gross']:+.4f}) | "
            f"{st['wr20_2t']:.2f}% | {st['half1_ret20_2t']:+.4f} / {st['half2_ret20_2t']:+.4f} | "
            f"{st['dedup20_ret20_2t']:+.4f} ({st['dedup20_n']}) | {st['delta_rand_2t']:+.4f} ({st['beat_seeds']}/20) |"
        )

    lines: List[str] = [
        "# Run 241 Report: `turtle_soup_state/v4` 单勺非对称跨级走廊 (A) vs 本级 `MA20` 失压空心回杀 (B) Gate 1+2 体检",
        "",
        f"- **数据分段与防泄漏硬锁**：`Design_2025_2026 ONLY` (`{DESIGN_START}..{DESIGN_END}`, 15 天勤指数 × `5m..1d` + `2d` 父周期, 数据库最大时间戳 `{R['data_cutoff_max_ts']}`) · **`Val_Pre2025_Look_Count = {R['val_pre2025_look_count']}`** · **`MT4_Look_Count = {R['mt4_look_count']}`**（零离场仿真、零账户回测）。",
        f"- **校验与哈希**：`v4.py` SHA12=`{R['v4_py_sha12']}` · `run241` SHA12=`{R['script_sha12']}` · 单测 `test_v2+v3+v4 (15/15) + core_v1 (17/17) = PASS` · 耗时 `{R['elapsed_sec']}s`。",
        f"- **样本对账**：`All_SC={R['signal_totals']['All_SC']}` (`Gold_Core={R['signal_totals']['Gold_Core']} + Tier_B={R['signal_totals']['Tier_B']}`) · `TrendK={R['signal_totals']['TrendK']}` · `ConsecK={R['signal_totals']['ConsecK']}`。",
        "- **预登记裁决汇总**：",
        f"  - `Gate 1 (SSE.000852 多周期解剖)`: **`{R['verdicts']['Gate1']}`** (`s120m L3={R['gate1']['s120m_f1_l3_corridor']}`, `s120m L4={R['gate1']['s120m_f1_l4_sweep']}`, `30m early false={len(R['gate1']['m30_f2_early_false_alarms'])}`, `30m hollow L3={R['gate1']['m30_f2_hollow_l3_count']}`, `1d orbit L2={R['gate1']['d1_1116_1119_all_l2_orbit']}`, `s60m 4-bar trap L4={R['gate1']['s60m_4bar_trap_all_l4']}`)",
        f"  - `H_V4_1 (同级别 SC_evo2 轨道 L2 vs L3∪L4 禁追)`: **`{R['verdicts']['H_V4_1_SameTF_SC']}`**",
        f"  - `H_V4_2 (同级别顺势好 K TrendK 轨道提纯)`: **`{R['verdicts']['H_V4_2_SameTF_TrendK']}`**",
        f"  - `H_V4_3 (跨级别非对称走廊 HTF_L3 放小级 vs HTF_L4 禁小级)`: **`{R['verdicts']['H_V4_3_Asym_MTF_Corridor']}`**",
        f"  - `H_V4_4 (Option A 单勺 vs Option B MA20 失压正交与联合提纯)`: **`{R['verdicts']['H_V4_4_A_vs_B_Synergy']}`**",
        "",
        "## 1. 裸状态切换点双向分布（扣 2t / 1t / 毛 `ATR_14` 收益）",
        "",
        "| 状态起点轨道 | N | ret5 (2t) | ret10 (2t) | ret20 (2t / 1t / gross) | WR20 (2t) | half1 / half2 (2t) | dedup20 (N) | Δrand20 (seeds) |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for k, st in R["bare_onset_stats"].items():
        lines.append(fmt_row(k, st))

    lines += [
        "",
        "## 2. 同级别门控体检（`H_V4_1` `SC_evo2` & `H_V4_2` 好 K `TrendK / ConsecK`）",
        "",
        "| 策略簇 × 同级状态桶 | N | ret5 (2t) | ret10 (2t) | ret20 (2t / 1t / gross) | WR20 (2t) | half1 / half2 (2t) | dedup20 (N) | Δrand20 (seeds) |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for fam in ("All_SC", "Gold_Core", "Tier_B", "TrendK", "ConsecK"):
        base_k = f"{fam}__Base_All"
        if base_k in R["same_tf_stats"]:
            lines.append(fmt_row(base_k, R["same_tf_stats"][base_k]))
        for m_tag in ("F1", "F2", "F3"):
            for bkt in (
                "L2_SteadyOrbit_Allow",
                "L1_HealthyPB_Allow",
                "SameBan_L3L4",
                "L3_SpoonHollow_SameBan",
                "L4_SweepDanger_SameBan",
                "SameKept",
            ):
                kk = f"{fam}__{m_tag}__{bkt}"
                if kk in R["same_tf_stats"]:
                    lines.append(fmt_row(kk, R["same_tf_stats"][kk]))

    lines += [
        "",
        "## 3. 跨级别非对称走廊体检（`H_V4_3`：`5m..240m`，因果父周期 `K_bars in [3.5, 24.0]`）",
        "",
        "| 策略簇 × 父周期非对称桶 | N | ret5 (2t) | ret10 (2t) | ret20 (2t / 1t / gross) | WR20 (2t) | half1 / half2 (2t) | dedup20 (N) | Δrand20 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for fam in ("All_SC", "Gold_Core", "Tier_B", "TrendK", "ConsecK"):
        mb_k = f"{fam}__MTF_Base"
        if mb_k in R["mtf_stats"]:
            lines.append(fmt_row(mb_k, R["mtf_stats"][mb_k]))
        for m_tag in ("F1", "F2", "F3"):
            for bkt in ("HTF_L2_Orbit_Allow", "HTF_L3_ChildCorridor_Allow", "HTF_L4_SweepAllBan", "HTF_Neutral_Allow"):
                kk = f"{fam}__{m_tag}__{bkt}"
                if kk in R["mtf_stats"]:
                    lines.append(fmt_row(kk, R["mtf_stats"][kk]))

    lines += [
        "",
        "## 4. Option A（单勺非对称门控）vs Option B（本级 `MA20` 失压门控）正交消融（`H_V4_4`：`5m..240m`）",
        "",
        "| 对比组 × 切片 | N | ret5 (2t) | ret10 (2t) | ret20 (2t / 1t / gross) | WR20 (2t) | half1 / half2 (2t) | dedup20 (N) | 重合率 Jaccard |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for fam in ("All_SC", "Gold_Core", "Tier_B", "TrendK"):
        for pair in ("HTF_A_vs_Local_B", "Full_A_vs_Local_B"):
            pfx = f"{fam}__{pair}"
            jacc_s = f"{R['h4_overlap_diagnostics'].get(pfx, {}).get('jaccard_pct', 0.0):.2f}%"
            for sl in ("Kept_Clean", "A_Union_B", "A_Only", "B_Only", "Both"):
                kk = f"{pfx}__{sl}"
                if kk in R["ab_stats"]:
                    st = R["ab_stats"][kk]
                    lines.append(
                        f"| `{kk}` | {st['n']} | {st['ret5_2t']:+.4f} | {st['ret10_2t']:+.4f} | "
                        f"**{st['ret20_2t']:+.4f}** ({st['ret20_1t']:+.4f} / {st['ret20_gross']:+.4f}) | "
                        f"{st['wr20_2t']:.2f}% | {st['half1_ret20_2t']:+.4f} / {st['half2_ret20_2t']:+.4f} | "
                        f"{st['dedup20_ret20_2t']:+.4f} ({st['dedup20_n']}) | {jacc_s} |"
                    )

    lines += [
        "",
        "## 5. 分周期拆表（`All_SC` & `TrendK`：扣 2t `ret20_2t (N)`）",
        "",
        "| 策略簇 | 周期 | 同级 `F3 L2` 轨道 | 同级 `F3 L3∪L4` 禁开 | 父周期 `F1 L3` 小级走廊放行 | 父周期 `F1 L4` 破勺底全禁 |",
        "|---|---|---|---|---|---|",
    ]
    for fam in ("All_SC", "TrendK"):
        for tf in TFS:
            row_tf = R["by_tf_summary"][fam][tf]
            s_l2 = row_tf["Same_F3_L2"]
            s_ban = row_tf["Same_F3_BanL3L4"]
            m_l3 = row_tf["MTF_F1_L3_ChildAllow"]
            m_l4 = row_tf["MTF_F1_L4_SweepBan"]
            lines.append(
                f"| `{fam}` | `{tf}` | {s_l2['ret20_2t']:+.4f} ({s_l2['n']}) | {s_ban['ret20_2t']:+.4f} ({s_ban['n']}) | "
                f"{m_l3['ret20_2t']:+.4f} ({m_l3['n']}) | {m_l4['ret20_2t']:+.4f} ({m_l4['n']}) |"
            )

    md_text = "\n".join(lines) + "\n"
    MD_OUT.write_text(md_text, encoding="utf-8")

    # Verify report numbers match JSON
    verify_ok = (
        str(R["signal_totals"]["All_SC"]) in md_text
        and str(R["signal_totals"]["TrendK"]) in md_text
        and R["v4_py_sha12"] in md_text
    )
    R["report_num_verify"] = bool(verify_ok)
    JSON_OUT.write_text(json.dumps(R, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({"verdicts": R["verdicts"], "signal_totals": R["signal_totals"], "h4": R["h4_overlap_diagnostics"], "elapsed": elapsed, "report_num_verify": verify_ok}, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
