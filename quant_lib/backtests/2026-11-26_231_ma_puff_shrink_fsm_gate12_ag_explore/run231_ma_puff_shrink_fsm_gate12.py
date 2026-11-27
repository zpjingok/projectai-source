"""Run 231: D-78 Gate 1 + Gate 2 Explore — `ma_puff_shrink_fsm/v1` (Zero Exits, Zero Backtest).

Evaluates Formulation A (`PS0..PS4`), Formulation B (`PB0..PB4`), and Formulation C
(`wave_num`, `ma_run_p` minimal subtraction controls) across `Gold_Core_A_IT`, `Tier_A`,
and `Tier_C_IT` on `Design_2025_2026 ONLY` (`15` KQ.i contracts × `10` TFs `3m..2d`,
`Val_Look=0, MT4_Look=0`), comparing `fixed_5_10` vs `scale_matched` (`(5,10)` vs `(10,20)`).

Usage:
    .venv/bin/python quant_lib/backtests/2026-11-26_231_ma_puff_shrink_fsm_gate12_ag_explore/run231_ma_puff_shrink_fsm_gate12.py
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
from quant_lib.entries.s_curve import v2_dual_track_engine as eng_v2  # noqa: E402
from quant_lib.entries.s_curve.scurve_evolved_v1 import (  # noqa: E402
    DEDUP_COOLDOWN,
    TIER_C_TRIADS,
    V2_PRIORITY,
)
from quant_lib.regimes.in_trend_s_fsm.v1 import STATE_IT3_CONFIRM, scan_in_trend_s_for_side  # noqa: E402
from quant_lib.regimes.ma_puff_shrink_fsm.v1 import (  # noqa: E402
    PB0_FRESH,
    PB1_HEALTHY_EXPAND,
    PB2_CLEAN_PULLBACK_SHRINK,
    PB3_WEDGE_CHOP_EXHAUST,
    PB4_STALL_NO_NEW_HIGH,
    PB_NAMES,
    PS0_FRESH,
    PS1_EXPANDING,
    PS2_SOFT_SHRINK,
    PS3_DEEP_SHRINK,
    PS4_MULTI_SHRINK,
    PS_NAMES,
    evaluate_bar_ma_puff_shrink,
    precompute_ma_puff_shrink_context,
    scan_ma_puff_shrink_for_side,
)
from quant_lib.regimes.multi_ma_s_fsm.v3 import TIER_T1_CORE, TIER_T2_GOOD  # noqa: E402
from quant_lib.regimes.multi_ma_s_fsm.v4 import score_event_stack_v4  # noqa: E402
from quant_lib.regimes.multi_ma_s_fsm.v5_ignition_refined import (  # noqa: E402
    ROUTE_IN_TREND_IT3,
    eval_premature_5_10_20_guard,
    precompute_multi_s_v5_context,
    scan_multi_ma_s_v5_for_side,
)
from quant_lib.regimes.single_ma_s_fsm.v1 import scan_single_ma_s_fsm  # noqa: E402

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
TIMEFRAMES: Tuple[str, ...] = ("3m", "5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d", "2d")
TIMEFRAMES_9: Tuple[str, ...] = ("5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d", "2d")

EXPECTED_RECONCILE = {
    "gold_core_a_it": {"n": 1797, "ret20_mean": 0.5227},
    "tier_a": {"n": 1513, "ret20_mean": 0.5127},
    "tier_c_it": {"n": 284, "ret20_mean": 0.5755},
}

PERSPECTIVES: Tuple[str, ...] = ("fixed_5_10", "scale_matched")

POLICY_NAMES: Tuple[str, ...] = (
    "PA1_VetoPS4",
    "PA2_VetoPS34",
    "PA3_VetoAllShrink234",
    "PB1_VetoPB34",
    "PB2_VetoPB3",
    "PB3_VetoPB4",
    "PC1_VetoWave2",
    "PC2_VetoRun25",
    "PC3_VetoWave2OrRun25",
)


def _sha12(rel_path: str) -> str:
    return hashlib.sha256((_ROOT / rel_path).read_bytes()).hexdigest()[:12]


def _dedup_rows_causal(rows: List[Dict[str, Any]], cooldown: int = DEDUP_COOLDOWN) -> List[Dict[str, Any]]:
    by_bucket: Dict[Tuple[str, str, int], List[Dict[str, Any]]] = {}
    for r in rows:
        by_bucket.setdefault((r["sym"], r["tf"], r["side"]), []).append(r)
    kept: List[Dict[str, Any]] = []
    for grp in by_bucket.values():
        grp.sort(key=lambda x: (x["j_local"], x.get("prio", 9)))
        last_j = -(10**9)
        for r in grp:
            if (r["j_local"] - last_j) > cooldown:
                kept.append(r)
                last_j = r["j_local"]
    return kept


def _dedup_min_gap(rows: Sequence[Dict[str, Any]], min_gap: int = 20) -> List[Dict[str, Any]]:
    by_bucket: Dict[Tuple[str, str, int], List[Dict[str, Any]]] = {}
    for r in rows:
        by_bucket.setdefault((r["sym"], r["tf"], r["side"]), []).append(r)
    kept: List[Dict[str, Any]] = []
    for grp in by_bucket.values():
        grp.sort(key=lambda x: (x["j_local"], x.get("prio", 9)))
        last_j = -(10**9)
        for r in grp:
            if r["j_local"] - last_j >= min_gap:
                kept.append(r)
                last_j = r["j_local"]
    return kept


def _agg(rows: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    n = len(rows)
    if n == 0:
        return {
            "n": 0,
            "ret3": 0.0,
            "ret5": 0.0,
            "ret10": 0.0,
            "ret20_mean": 0.0,
            "ret20_med": 0.0,
            "r20_10": 0.0,
            "mfe20": 0.0,
            "mae20": 0.0,
            "wr20": 0.0,
        }
    r3 = np.array([r["ret3"] for r in rows], dtype=np.float64)
    r5 = np.array([r["ret5"] for r in rows], dtype=np.float64)
    r10 = np.array([r["ret10"] for r in rows], dtype=np.float64)
    r20 = np.array([r["ret20"] for r in rows], dtype=np.float64)
    mfe = np.array([r["mfe20"] for r in rows], dtype=np.float64)
    mae = np.array([r["mae20"] for r in rows], dtype=np.float64)
    return {
        "n": int(n),
        "ret3": round(float(np.mean(r3)), 4),
        "ret5": round(float(np.mean(r5)), 4),
        "ret10": round(float(np.mean(r10)), 4),
        "ret20_mean": round(float(np.mean(r20)), 4),
        "ret20_med": round(float(np.median(r20)), 4),
        "r20_10": round(float(np.mean(r20 - r10)), 4),
        "mfe20": round(float(np.mean(mfe)), 4),
        "mae20": round(float(np.mean(mae)), 4),
        "wr20": round(float(np.mean(r20 > 0.0) * 100.0), 2),
    }


def _subset_stats(rows: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    all_st = _agg(rows)
    h1_st = _agg([r for r in rows if r["half"] == 1])
    h2_st = _agg([r for r in rows if r["half"] == 2])
    d20_st = _agg(_dedup_min_gap(rows, 20))
    return {
        **all_st,
        "half1_n": h1_st["n"],
        "half1_ret20": h1_st["ret20_mean"],
        "half2_n": h2_st["n"],
        "half2_ret20": h2_st["ret20_mean"],
        "dedup20_n": d20_st["n"],
        "dedup20_ret20": d20_st["ret20_mean"],
    }


def _subset_stats_with_rand(
    rows: Sequence[Dict[str, Any]],
    rand_pool: Dict[Tuple[str, str, int, str, int], np.ndarray],
    persp: str,
    form_key: str,
) -> Dict[str, Any]:
    base = _subset_stats(rows)
    n = len(rows)
    if n == 0:
        return {**base, "rand_ret20": 0.0, "delta_rand": 0.0, "beat_rand": 0}
    rand_vec = np.zeros(N_RAND_SEEDS, dtype=np.float64)
    counts: Dict[Tuple[str, str, int, str, int], int] = {}
    for r in rows:
        st_val = int(r[persp][form_key])
        pair_tag = "ps_510" if (persp == "fixed_5_10" or r["scale"] == "5_10_20") else "ps_1020"
        k = (r["sym"], r["tf"], int(r["side"]), pair_tag, st_val)
        counts[k] = counts.get(k, 0) + 1
    rng_seed_off = 17 if persp == "fixed_5_10" else 53
    form_off = 101 if form_key == "state_a" else 202
    any_missing = False
    for k, cnt in counts.items():
        pool_arr = rand_pool.get((k[0], k[1], k[2], f"{k[3]}:{form_key}", k[4]))
        if pool_arr is None or len(pool_arr) == 0:
            any_missing = True
            continue
        replace = len(pool_arr) < cnt
        pair_off = 0 if k[3] == "ps_510" else 307
        sym_h = sum(ord(ch) for ch in k[0]) * 131 + sum(ord(ch) for ch in k[1]) * 31 + (7 if k[2] == 1 else 13) + pair_off
        for seed in range(N_RAND_SEEDS):
            rng = np.random.default_rng(seed * 100003 + sym_h + rng_seed_off + form_off + k[4])
            picks = rng.choice(len(pool_arr), size=cnt, replace=replace)
            rand_vec[seed] += float(np.sum(pool_arr[picks]))
    if any_missing and float(np.sum(np.abs(rand_vec))) == 0.0:
        return {**base, "rand_ret20": 0.0, "delta_rand": 0.0, "beat_rand": 0}
    rand_means = rand_vec / float(n)
    sig_sum = sum(float(r["ret20"]) for r in rows)
    sig_mean = sig_sum / float(n)
    beat = int(np.sum(sig_mean > rand_means))
    rand_mean_val = float(np.mean(rand_means))
    return {
        **base,
        "rand_ret20": round(rand_mean_val, 4),
        "delta_rand": round(sig_mean - rand_mean_val, 4),
        "beat_rand": beat,
    }


def _load_sliced_design(sym: str, tf: str) -> Dict[str, Any]:
    try:
        bs = list(data_adapter.bars(_ROOT, sym, tf, limit=100000, contract_id=f"tianqin:{sym}")["bars"])
    except Exception:
        return {"ok": False, "bars_design": 0, "max_ts": 0}
    if not bs:
        return {"ok": False, "bars_design": 0, "max_ts": 0}
    ts_all = np.array([int(b["time"]) for b in bs], dtype=np.int64)
    in_design = np.where((ts_all >= DESIGN_START) & (ts_all <= DESIGN_END))[0]
    if len(in_design) < 30:
        return {"ok": False, "bars_design": len(in_design), "max_ts": int(ts_all[-1])}
    first_d = int(in_design[0])
    last_d = int(in_design[-1])
    off = max(0, first_d - WARMUP_BARS)
    sub = bs[off : last_d + 1]
    return {
        "ok": True,
        "bars_design": int(len(in_design)),
        "max_ts": int(ts_all[-1]),
        "sub": sub,
        "ts_sub": ts_all[off : last_d + 1],
        "min_local_j": int(first_d - off),
        "mid_local_j": int((first_d - off) + (last_d - first_d) // 2),
    }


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
    prio: int = 0,
    extra: Optional[Dict[str, Any]] = None,
) -> Optional[Dict[str, Any]]:
    if j < 0 or j + 20 >= len(c):
        return None
    bt = int(t_sub[j])
    if bt < DESIGN_START or bt > DESIGN_END:
        return None
    a = max(float(atr[j]), 1e-9)
    ret3 = float(sd * (c[j + 3] - c[j]) / a)
    ret5 = float(sd * (c[j + 5] - c[j]) / a)
    ret10 = float(sd * (c[j + 10] - c[j]) / a)
    ret20 = float(sd * (c[j + 20] - c[j]) / a)
    if sd == 1:
        mfe20 = float(np.max(h[j + 1 : j + 21] - c[j]) / a)
        mae20 = float(np.min(l[j + 1 : j + 21] - c[j]) / a)
    else:
        mfe20 = float(np.max(c[j] - l[j + 1 : j + 21]) / a)
        mae20 = float(np.min(c[j] - h[j + 1 : j + 21]) / a)
    row: Dict[str, Any] = {
        "sym": sym,
        "tf": tf,
        "side": int(sd),
        "j_local": int(j),
        "ts": bt,
        "half": 1 if j <= mid_local_j else 2,
        "prio": int(prio),
        "ret3": ret3,
        "ret5": ret5,
        "ret10": ret10,
        "ret20": ret20,
        "mfe20": mfe20,
        "mae20": mae20,
    }
    if extra:
        row.update(extra)
    return row


def _process_symbol(sym: str) -> Dict[str, Any]:
    total_bars = 0
    max_ts = 0
    tier_a_rows: List[Dict[str, Any]] = []
    tier_c_it_rows: List[Dict[str, Any]] = []
    gold_rows: List[Dict[str, Any]] = []
    rand_pool: Dict[Tuple[str, str, int, str, int], np.ndarray] = {}

    for tf in TIMEFRAMES:
        sdata = _load_sliced_design(sym, tf)
        total_bars += int(sdata["bars_design"])
        max_ts = max(max_ts, int(sdata["max_ts"]))
        if not sdata["ok"]:
            continue

        sub = sdata["sub"]
        t_sub = sdata["ts_sub"]
        min_local_j = int(sdata["min_local_j"])
        mid_local_j = int(sdata["mid_local_j"])

        o = np.array([float(b["open"]) for b in sub], dtype=np.float64)
        h = np.array([float(b["high"]) for b in sub], dtype=np.float64)
        l = np.array([float(b["low"]) for b in sub], dtype=np.float64)
        c = np.array([float(b["close"]) for b in sub], dtype=np.float64)
        n = len(c)

        ctx_reg = precompute_multi_s_v5_context(o, h, l, c)
        atr = ctx_reg["atr"]
        ctx_v2 = eng_v2.precompute_engine_context(o, h, l, c, t_sub, tf_sec=60, shift_p0=True)
        ctx_ps = precompute_ma_puff_shrink_context(o, h, l, c)

        # Precompute puff-shrink scans for (5,10) and (10,20) on both sides
        ps_510 = {sd: scan_ma_puff_shrink_for_side(ctx_ps, sd, pair=(5, 10)) for sd in (1, -1)}
        ps_1020 = {sd: scan_ma_puff_shrink_for_side(ctx_ps, sd, pair=(10, 20)) for sd in (1, -1)}

        # Single-MA wave_num for Tier_A Formulation C comparison
        sf_5 = {sd: scan_single_ma_s_fsm(ctx_reg, 5)[sd] for sd in (1, -1)}
        sf_10 = {sd: scan_single_ma_s_fsm(ctx_reg, 10)[sd] for sd in (1, -1)}

        # Build eligible random pool on Design window bars (excluding last 20 bars)
        elig_idx = np.where((t_sub >= DESIGN_START) & (t_sub <= DESIGN_END))[0]
        elig_idx = elig_idx[elig_idx + 20 < n]
        if len(elig_idx) > 0:
            atr_e = np.maximum(atr[elig_idx], 1e-9)
            for sd in (1, -1):
                r20_e = sd * (c[elig_idx + 20] - c[elig_idx]) / atr_e
                for pair_tag, p_src in (("ps_510", ps_510[sd]), ("ps_1020", ps_1020[sd])):
                    for fkey in ("state_a", "state_b"):
                        st_e = p_src[fkey][elig_idx]
                        for st_code in range(5):
                            m = st_e == st_code
                            if np.any(m):
                                rand_pool[(sym, tf, sd, f"{pair_tag}:{fkey}", st_code)] = r20_e[m]

        def _attach_features(row: Dict[str, Any], jv: int, sd: int, sc_key: str, wave_num: int, ma_run_p: float) -> None:
            p5 = ps_510[sd]
            p10 = ps_1020[sd]
            pm = p5 if sc_key == "5_10_20" else p10
            row["scale"] = sc_key
            row["wave_num"] = int(wave_num)
            row["ma_run_p"] = float(ma_run_p)
            row["fixed_5_10"] = {
                "state_a": int(p5["state_a"][jv]),
                "state_b": int(p5["state_b"][jv]),
                "n_confirmed": int(p5["n_confirmed"][jv]),
                "shrink_streak": int(p5["shrink_streak"][jv]),
                "new_high_on_last": int(p5["new_high_on_last"][jv]),
                "k0_recent3": int(p5["k0_recent3"][jv]),
            }
            row["scale_matched"] = {
                "state_a": int(pm["state_a"][jv]),
                "state_b": int(pm["state_b"][jv]),
                "n_confirmed": int(pm["n_confirmed"][jv]),
                "shrink_streak": int(pm["shrink_streak"][jv]),
                "new_high_on_last": int(pm["new_high_on_last"][jv]),
                "k0_recent3": int(pm["k0_recent3"][jv]),
            }

        # 1. V2 scan -> Tier_A
        v2_raw_bars: Dict[int, np.ndarray] = {1: np.zeros(n, dtype=bool), -1: np.zeros(n, dtype=bool)}
        v2_hits_raw: List[Dict[str, Any]] = []
        scan_lo = max(0, min_local_j - DEDUP_COOLDOWN - 2)
        for scale_key, track_key, prio in V2_PRIORITY:
            scans = eng_v2.scan_series_dual_track(ctx_v2, scale_key=scale_key, min_j=scan_lo)
            for ev in scans[track_key]:
                jv = int(ev["j"])
                sd = int(ev["side"])
                if jv >= n - 20:
                    continue
                v2_raw_bars[sd][jv] = True
                if jv < min_local_j:
                    continue
                row = _make_fwd_row(
                    sym, tf, jv, sd, mid_local_j, t_sub, h, l, c, atr, prio=prio,
                    extra={"scale": scale_key, "track": track_key},
                )
                if row is not None:
                    v2_hits_raw.append(row)

        v2_dedup_tf = _dedup_rows_causal(v2_hits_raw, DEDUP_COOLDOWN)
        v2_scores: Dict[Tuple[int, str], Dict[str, np.ndarray]] = {}
        for sd in (1, -1):
            for sc_key in ("10_20_35", "5_10_20"):
                idxs = [r["j_local"] for r in v2_dedup_tf if r["side"] == sd and r["scale"] == sc_key]
                if idxs:
                    v2_scores[(sd, sc_key)] = score_event_stack_v4(ctx_reg, sd, sc_key, idxs)

        tier_a_tf: List[Dict[str, Any]] = []
        for r in v2_dedup_tf:
            jv = int(r["j_local"])
            sd = int(r["side"])
            sc_key = str(r["scale"])
            tk = str(r["track"])
            sc_arr = v2_scores[(sd, sc_key)]
            d_mask = int(sc_arr["defect_mask"][jv])
            nd = int(sc_arr["n_defects"][jv])
            ma_pos = int(sc_arr["n_ma_pos"][jv])
            d4_d9_t2 = (tk == "track2_b5") and ((d_mask & (1 << 3)) != 0) and ((d_mask & (1 << 8)) != 0)
            eff_def = nd - (1 if d4_d9_t2 else 0)
            is_prem = (sc_key == "5_10_20") and eval_premature_5_10_20_guard(ctx_reg, sd, jv)
            if not is_prem and eff_def < 2 and ma_pos >= 7:
                r["source_tier"] = "Tier_A"
                sf_arr = sf_5[sd] if sc_key == "5_10_20" else sf_10[sd]
                wv = int(sf_arr["wave_num"][jv])
                mrp = float(sc_arr["ma_run_p"][jv])
                _attach_features(r, jv, sd, sc_key, wv, mrp)
                tier_a_tf.append(r)
                tier_a_rows.append(r)

        # 2. Tier_C_IT (IT3 T1+T2 & M1 non-V2 +-3b)
        tier_c_it_cand: List[Dict[str, Any]] = []
        for sd in (1, -1):
            for tr_s, prio in TIER_C_TRIADS:
                rit = scan_in_trend_s_for_side(ctx_reg, sd, triad=tr_s)
                v5 = scan_multi_ma_s_v5_for_side(ctx_reg, sd, triad=tr_s)
                mask = (
                    (v5["state"] > 0)
                    & (v5["source_route"] == ROUTE_IN_TREND_IT3)
                    & ((v5["tier"] == TIER_T1_CORE) | (v5["tier"] == TIER_T2_GOOD))
                )
                for jf_raw in np.where(mask)[0]:
                    jf = int(jf_raw)
                    if jf < min_local_j or jf >= n - 20:
                        continue
                    if np.any(v2_raw_bars[sd][max(0, jf - DEDUP_COOLDOWN) : jf + 1]):
                        continue
                    row = _make_fwd_row(
                        sym, tf, jf, sd, mid_local_j, t_sub, h, l, c, atr, prio=prio,
                        extra={"source_tier": "Tier_C_IT", "track": "v5_it3"},
                    )
                    if row is None:
                        continue
                    wv = int(rit["coupled_wave_num"][jf])
                    mrp = float(rit["ma_run_p"][jf])
                    _attach_features(row, jf, sd, tr_s, wv, mrp)
                    tier_c_it_cand.append(row)

        tier_c_it_tf = _dedup_rows_causal(tier_c_it_cand, DEDUP_COOLDOWN)
        tier_c_it_rows.extend(tier_c_it_tf)
        gold_tf = _dedup_rows_causal(tier_a_tf + tier_c_it_tf, DEDUP_COOLDOWN)
        gold_rows.extend(gold_tf)

    return {
        "sym": sym,
        "total_bars": total_bars,
        "max_ts": max_ts,
        "tier_a": tier_a_rows,
        "tier_c_it": tier_c_it_rows,
        "gold_core_a_it": gold_rows,
        "rand_pool": rand_pool,
    }


def _policy_veto_fn(policy: str, persp: str):
    def _is_vetoed(r: Dict[str, Any]) -> bool:
        st_a = int(r[persp]["state_a"])
        st_b = int(r[persp]["state_b"])
        wv = int(r["wave_num"])
        mrp = float(r["ma_run_p"])
        if policy == "PA1_VetoPS4":
            return st_a == PS4_MULTI_SHRINK
        if policy == "PA2_VetoPS34":
            return st_a in (PS3_DEEP_SHRINK, PS4_MULTI_SHRINK)
        if policy == "PA3_VetoAllShrink234":
            return st_a in (PS2_SOFT_SHRINK, PS3_DEEP_SHRINK, PS4_MULTI_SHRINK)
        if policy == "PB1_VetoPB34":
            return st_b in (PB3_WEDGE_CHOP_EXHAUST, PB4_STALL_NO_NEW_HIGH)
        if policy == "PB2_VetoPB3":
            return st_b == PB3_WEDGE_CHOP_EXHAUST
        if policy == "PB3_VetoPB4":
            return st_b == PB4_STALL_NO_NEW_HIGH
        if policy == "PC1_VetoWave2":
            return wv >= 2
        if policy == "PC2_VetoRun25":
            return np.isfinite(mrp) and mrp >= 2.5
        if policy == "PC3_VetoWave2OrRun25":
            return wv >= 2 or (np.isfinite(mrp) and mrp >= 2.5)
        raise ValueError(f"Unknown policy {policy!r}")
    return _is_vetoed


def _run_gate1_anchors() -> Dict[str, Any]:
    anchors = [
        ("SH_10m_1400_exhaust", "KQ.i@CZCE.SH", "10m", "2026-11-25 14:00", 1, (5, 10), "expect_PS4_PB3"),
        ("SH_15m_1115_exhaust", "KQ.i@CZCE.SH", "15m", "2026-11-25 11:15", 1, (5, 10), "expect_PS3plus"),
        ("JM_5m_2255_pos", "KQ.i@DCE.jm", "5m", "2026-11-24 22:55", 1, (5, 10), "expect_PS1_PB1"),
        ("SH_120m_1400_pos", "KQ.i@CZCE.SH", "120m", "2026-10-08 14:00", -1, (5, 10), "expect_PS1_PB1"),
        ("OI_5m_1030_audit", "KQ.i@CZCE.OI", "5m", "2026-11-11 10:30", 1, (5, 10), "audit_only"),
    ]
    rows: List[Dict[str, Any]] = []
    checks: Dict[str, bool] = {}
    for sid, sym, tf, utc_str, side, pair, rule in anchors:
        bs = list(data_adapter.bars(_ROOT, sym, tf, limit=100000, contract_id=f"tianqin:{sym}")["bars"])
        ts = np.array([int(b["time"]) for b in bs], dtype=np.int64)
        target = int(dt.datetime.strptime(utc_str, "%Y-%m-%d %H:%M").replace(tzinfo=dt.timezone.utc).timestamp())
        jg = int(np.argmin(np.abs(ts - target)))
        off = max(0, jg - 800)
        sub = bs[off : jg + 1]
        o = np.array([float(b["open"]) for b in sub], dtype=np.float64)
        h = np.array([float(b["high"]) for b in sub], dtype=np.float64)
        l = np.array([float(b["low"]) for b in sub], dtype=np.float64)
        c = np.array([float(b["close"]) for b in sub], dtype=np.float64)
        ctx = precompute_ma_puff_shrink_context(o, h, l, c)
        snap = evaluate_bar_ma_puff_shrink(ctx, jg - off, side=side, pair=pair)
        ok = True
        if rule == "expect_PS4_PB3":
            ok = (snap["state_a_code"] == PS4_MULTI_SHRINK) and (snap["state_b_code"] == PB3_WEDGE_CHOP_EXHAUST)
        elif rule == "expect_PS3plus":
            ok = snap["state_a_code"] >= PS3_DEEP_SHRINK
        elif rule == "expect_PS1_PB1":
            ok = (snap["state_a_code"] == PS1_EXPANDING) and (snap["state_b_code"] == PB1_HEALTHY_EXPAND)
        checks[sid] = bool(ok)
        rows.append({
            "sample_id": sid,
            "symbol": sym,
            "tf": tf,
            "utc": utc_str,
            "side": side,
            "rule": rule,
            "pass": bool(ok),
            "state_a": snap["state_a_name"],
            "state_b": snap["state_b_name"],
            "n_confirmed": snap["n_confirmed"],
            "shrink_streak": snap["shrink_streak"],
            "new_high_on_last": snap["new_high_on_last"],
            "k0_recent3": snap["k0_recent3"],
            "pk_last": round(snap["pk_last"], 3) if np.isfinite(snap["pk_last"]) else None,
            "pk_prev": round(snap["pk_prev"], 3) if np.isfinite(snap["pk_prev"]) else None,
            "pk_ratio": round(snap["pk_ratio"], 3) if np.isfinite(snap["pk_ratio"]) else None,
            "area_ratio": round(snap["area_ratio"], 3) if np.isfinite(snap["area_ratio"]) else None,
        })
    pass_all = all(checks.values())
    return {"pass_all": pass_all, "checks": checks, "anchors": rows}


def _evaluate_subset_tables(
    rows: List[Dict[str, Any]],
    rand_pool: Dict[Tuple[str, str, int, str, int], np.ndarray],
) -> Dict[str, Any]:
    base_stats = _subset_stats(rows)
    states_dist: Dict[str, Any] = {}
    policies_out: Dict[str, Any] = {}

    for persp in PERSPECTIVES:
        states_dist[persp] = {"state_a": {}, "state_b": {}}
        for code, name in PS_NAMES.items():
            sub = [r for r in rows if int(r[persp]["state_a"]) == code]
            states_dist[persp]["state_a"][name] = _subset_stats_with_rand(sub, rand_pool, persp, "state_a")
        for code, name in PB_NAMES.items():
            sub = [r for r in rows if int(r[persp]["state_b"]) == code]
            states_dist[persp]["state_b"][name] = _subset_stats_with_rand(sub, rand_pool, persp, "state_b")

        # Extra aggregate comparison PB3+PB4 vs PS2+PS3+PS4
        pb34 = [r for r in rows if int(r[persp]["state_b"]) in (PB3_WEDGE_CHOP_EXHAUST, PB4_STALL_NO_NEW_HIGH)]
        ps234 = [r for r in rows if int(r[persp]["state_a"]) in (PS2_SOFT_SHRINK, PS3_DEEP_SHRINK, PS4_MULTI_SHRINK)]
        states_dist[persp]["agg_PB34"] = _subset_stats(pb34)
        states_dist[persp]["agg_PS234"] = _subset_stats(ps234)

        policies_out[persp] = {}
        for pol in POLICY_NAMES:
            fn = _policy_veto_fn(pol, persp)
            kept = [r for r in rows if not fn(r)]
            vetoed = [r for r in rows if fn(r)]
            k_st = _subset_stats(kept)
            v_st = _subset_stats(vetoed)
            policies_out[persp][pol] = {
                "kept": k_st,
                "vetoed": v_st,
                "kept_minus_vetoed_ret20": round(k_st["ret20_mean"] - v_st["ret20_mean"], 4),
                "kept_minus_base_ret20": round(k_st["ret20_mean"] - base_stats["ret20_mean"], 4),
                "retention_pct": round(100.0 * k_st["n"] / max(base_stats["n"], 1), 2),
            }

    return {"base": base_stats, "states": states_dist, "policies": policies_out}


def _evaluate_hypotheses(res: Dict[str, Any]) -> Dict[str, Any]:
    gold10 = res["subsets"]["gold_10tf"]
    tier_a = res["subsets"]["tier_a_10tf"]
    tier_c = res["subsets"]["tier_c_it_10tf"]
    div_102035 = res["subsets"]["scale_10_20_35_10tf"]

    # H_PS1
    hps1_hits: List[str] = []
    base_g = gold10["base"]
    for persp in PERSPECTIVES:
        for pol in ("PA2_VetoPS34", "PB1_VetoPB34"):
            pobj = gold10["policies"][persp][pol]
            k, v = pobj["kept"], pobj["vetoed"]
            cond = (
                v["n"] >= 100
                and v["ret20_mean"] < k["ret20_mean"]
                and v["half1_ret20"] < k["half1_ret20"]
                and v["half2_ret20"] < k["half2_ret20"]
                and v["dedup20_ret20"] < k["dedup20_ret20"]
                and k["half1_ret20"] > base_g["half1_ret20"]
                and k["half2_ret20"] > base_g["half2_ret20"]
            )
            if cond:
                hps1_hits.append(f"{persp}:{pol}")

    # H_PS2
    st_f = gold10["states"]["fixed_5_10"]
    pb34 = st_f["agg_PB34"]
    ps234 = st_f["agg_PS234"]
    pb2 = st_f["state_b"]["PB2_CLEAN_PULLBACK_SHRINK"]
    hps2_pass = bool(
        pb34["ret20_mean"] < ps234["ret20_mean"]
        and pb2["half1_ret20"] > 0.0
        and pb2["half2_ret20"] > 0.0
    )

    # H_PS3
    hps3_details: Dict[str, List[str]] = {"tier_c_it": [], "tier_a": []}
    for tname, sub_obj in (("tier_c_it", tier_c), ("tier_a", tier_a)):
        for persp in PERSPECTIVES:
            for pol in ("PA2_VetoPS34", "PB1_VetoPB34"):
                pobj = sub_obj["policies"][persp][pol]
                k, v = pobj["kept"], pobj["vetoed"]
                if (
                    v["n"] >= 15
                    and k["ret20_mean"] > v["ret20_mean"]
                    and k["half1_ret20"] > v["half1_ret20"]
                    and k["half2_ret20"] > v["half2_ret20"]
                ):
                    hps3_details[tname].append(f"{persp}:{pol}")
    if hps3_details["tier_c_it"] and hps3_details["tier_a"]:
        hps3_scope = "GLOBAL_BOTH_TIERS"
    elif hps3_details["tier_c_it"]:
        hps3_scope = "TIER_C_IT_ONLY"
    elif hps3_details["tier_a"]:
        hps3_scope = "TIER_A_ONLY"
    else:
        hps3_scope = "NEITHER_TIER_ROBUST"
    hps3_pass = bool(hps3_details["tier_c_it"] or hps3_details["tier_a"])

    # H_PS4
    hps4_wins: List[str] = []
    ab_pols = ("PA1_VetoPS4", "PA2_VetoPS34", "PA3_VetoAllShrink234", "PB1_VetoPB34", "PB2_VetoPB3", "PB3_VetoPB4")
    c_pols = ("PC1_VetoWave2", "PC2_VetoRun25", "PC3_VetoWave2OrRun25")
    for sname, sub_obj in (("tier_c_it", tier_c), ("gold_10tf", gold10)):
        n_tot = max(sub_obj["base"]["n"], 1)
        for persp in PERSPECTIVES:
            # Find best C kept ret20 at comparable retention or check pairwise
            for pol_ab in ab_pols:
                ab = sub_obj["policies"][persp][pol_ab]
                # Compare against best C policy with comparable or higher retention
                beats_all_c = True
                for pol_c in c_pols:
                    cc = sub_obj["policies"][persp][pol_c]
                    comp_ret = abs(ab["kept"]["n"] - cc["kept"]["n"]) <= 0.10 * n_tot or ab["kept"]["n"] >= cc["kept"]["n"]
                    cond_kept = comp_ret and (ab["kept"]["ret20_mean"] > cc["kept"]["ret20_mean"])
                    cond_veto = (
                        ab["vetoed"]["n"] >= 15
                        and ab["vetoed"]["half1_ret20"] < cc["vetoed"]["half1_ret20"]
                        and ab["vetoed"]["half2_ret20"] < cc["vetoed"]["half2_ret20"]
                    )
                    if not (cond_kept or cond_veto):
                        beats_all_c = False
                        break
                if beats_all_c:
                    hps4_wins.append(f"{sname}:{persp}:{pol_ab}")

    # H_PS5: fixed_5_10 vs scale_matched on 10_20_35 subset
    h5_cmp: Dict[str, Any] = {}
    for pol in ("PA2_VetoPS34", "PB1_VetoPB34"):
        f_p = div_102035["policies"]["fixed_5_10"][pol]
        s_p = div_102035["policies"]["scale_matched"][pol]
        f_diff = round(f_p["kept"]["ret20_mean"] - f_p["vetoed"]["ret20_mean"], 4)
        s_diff = round(s_p["kept"]["ret20_mean"] - s_p["vetoed"]["ret20_mean"], 4)
        f_h1 = round(f_p["kept"]["half1_ret20"] - f_p["vetoed"]["half1_ret20"], 4)
        f_h2 = round(f_p["kept"]["half2_ret20"] - f_p["vetoed"]["half2_ret20"], 4)
        s_h1 = round(s_p["kept"]["half1_ret20"] - s_p["vetoed"]["half1_ret20"], 4)
        s_h2 = round(s_p["kept"]["half2_ret20"] - s_p["vetoed"]["half2_ret20"], 4)
        h5_cmp[pol] = {
            "fixed_5_10_diff": f_diff,
            "fixed_5_10_h1": f_h1,
            "fixed_5_10_h2": f_h2,
            "scale_matched_diff": s_diff,
            "scale_matched_h1": s_h1,
            "scale_matched_h2": s_h2,
            "winner": "fixed_5_10" if f_diff > s_diff else "scale_matched",
        }

    return {
        "H_PS1": {"verdict": "PASS" if hps1_hits else "FAIL", "hits": hps1_hits},
        "H_PS2": {
            "verdict": "PASS" if hps2_pass else "FAIL",
            "pb34_ret20": pb34["ret20_mean"],
            "ps234_ret20": ps234["ret20_mean"],
            "pb2_h1": pb2["half1_ret20"],
            "pb2_h2": pb2["half2_ret20"],
        },
        "H_PS3": {"verdict": "PASS" if hps3_pass else "FAIL", "scope": hps3_scope, "details": hps3_details},
        "H_PS4": {"verdict": "PASS" if hps4_wins else "FAIL", "wins": hps4_wins},
        "H_PS5": {"verdict": "COMPARED", "comparison": h5_cmp},
    }


def _generate_markdown(res: Dict[str, Any]) -> str:
    lines: List[str] = []
    meta = res["meta"]
    g1 = res["gate1"]
    rec = res["reconcile"]
    verd = res["verdicts"]

    def _tbl(headers: List[str], rows_data: List[List[str]]) -> None:
        lines.append("| " + " | ".join(headers) + " |")
        lines.append("|" + "|".join(["---:" if i > 0 else "---" for i in range(len(headers))]) + "|")
        for rd in rows_data:
            lines.append("| " + " | ".join(rd) + " |")
        lines.append("")

    lines.append("# Run 231：`ma_puff_shrink_fsm/v1` 均线呼吸囊缩口状态机 `D-78` Gate 1+2 零回测体检")
    lines.append("")
    lines.append(
        f"- **范围与合规**：`Design_2025_2026 ONLY`（`{meta['design_start']}..{meta['design_end']}`，`15` 品种 × `10` 周期 `{meta['total_bars']:,}` 棒 + `{meta['warmup_bars']}` 棒 warmup，最大行情戳 `{meta['max_ts']}`），**零交易回测、零离场、`Val_Look={meta['val_look']}, MT4_Look={meta['mt4_look']}`**，耗时 `{meta['elapsed_sec']:.2f}s`。"
    )
    lines.append(
        f"- **模块 SHA12**：`ma_puff_shrink_fsm/v1={meta['sha12']['ma_puff_shrink_fsm_v1']}` | `scurve_evolved_v2={meta['sha12']['scurve_evolved_v2']}`（未动） | `in_trend_s_fsm/v1={meta['sha12']['in_trend_s_fsm_v1']}`（未动） | `flow_fluency/v1={meta['sha12']['flow_fluency_v1']}`（未动）。"
    )
    lines.append(
        f"- **基准对账（`reconcile_ok={rec['ok']}`）**："
        f"`Gold_Core_A_IT` `N={rec['actual']['gold_core_a_it']['n']:,}` (`ret20={rec['actual']['gold_core_a_it']['ret20_mean']:+.4f}`, 差 `{rec['diff']['gold_core_a_it']:.4f}`)、"
        f"`Tier_A` `N={rec['actual']['tier_a']['n']:,}` (`ret20={rec['actual']['tier_a']['ret20_mean']:+.4f}`, 差 `{rec['diff']['tier_a']:.4f}`)、"
        f"`Tier_C_IT` `N={rec['actual']['tier_c_it']['n']:,}` (`ret20={rec['actual']['tier_c_it']['ret20_mean']:+.4f}`, 差 `{rec['diff']['tier_c_it']:.4f}`)。"
    )
    lines.append(
        f"- **5 项预登记裁决**：**`H_PS1={verd['H_PS1']['verdict']}`** | **`H_PS2={verd['H_PS2']['verdict']}`** | **`H_PS3={verd['H_PS3']['verdict']} ({verd['H_PS3']['scope']})`** | **`H_PS4={verd['H_PS4']['verdict']}`** | **`H_PS5={verd['H_PS5']['verdict']}`**。"
    )
    lines.append("")

    # Gate 1
    lines.append(f"## 一、Gate 1 纯认形锚点体检（`pass_all={g1['pass_all']}`）")
    lines.append("")
    g1_rows: List[List[str]] = []
    for a in g1["anchors"]:
        g1_rows.append([
            a["sample_id"],
            f"{a['symbol']} {a['tf']} ({a['side']:+d})",
            a["utc"],
            a["state_a"],
            a["state_b"],
            str(a["n_confirmed"]),
            str(a["shrink_streak"]),
            str(a["new_high_on_last"]),
            str(a["k0_recent3"]),
            f"{a['pk_ratio']:.3f}" if a["pk_ratio"] is not None else "N/A",
            "PASS" if a["pass"] else "FAIL",
        ])
    _tbl(
        ["锚点", "品种/周期", "时间(UTC)", "刻画A", "刻画B", "囊数", "连缩", "新高", "K0近3", "pk_ratio", "判定"],
        g1_rows,
    )

    # Section 2: Full State Distributions on Gold_Core_A_IT (10TF, fixed_5_10 & scale_matched)
    lines.append("## 二、`Gold_Core_A_IT`（`All_10TF`）全状态分布体检（含 `20-seed` 同状态随机对照）")
    lines.append("")
    for persp in PERSPECTIVES:
        lines.append(f"### 视角：`{persp}`")
        lines.append("")
        st_rows: List[List[str]] = []
        for grp_label, st_dict in (
            ("A", res["subsets"]["gold_10tf"]["states"][persp]["state_a"]),
            ("B", res["subsets"]["gold_10tf"]["states"][persp]["state_b"]),
        ):
            for sname, st in st_dict.items():
                st_rows.append([
                    f"{grp_label}:{sname}",
                    f"{st['n']:,}",
                    f"{st['ret3']:+.4f}",
                    f"{st['ret5']:+.4f}",
                    f"{st['ret10']:+.4f}",
                    f"{st['ret20_mean']:+.4f}",
                    f"{st['ret20_med']:+.4f}",
                    f"{st['r20_10']:+.4f}",
                    f"{st['wr20']:.2f}%",
                    f"{st['half1_ret20']:+.4f}",
                    f"{st['half2_ret20']:+.4f}",
                    f"{st['dedup20_ret20']:+.4f}",
                    f"{st['delta_rand']:+.4f} ({st['beat_rand']}/20)",
                ])
        _tbl(
            ["状态", "N", "ret3", "ret5", "ret10", "ret20均", "ret20中", "r20-10", "WR20", "前半", "后半", "去重20b", "Δrand"],
            st_rows,
        )

    # Section 3: Policies on Gold_10TF, Gold_9TF, Tier_A, Tier_C_IT
    lines.append("## 三、门控策略对照（`PA1..PA3` 刻画 A vs `PB1..PB3` 刻画 B vs `PC1..PC3` 减法对照 C）")
    lines.append("")
    for s_key, s_title in (
        ("gold_10tf", "Gold_Core_A_IT (`All_10TF`)"),
        ("gold_9tf", "Gold_Core_A_IT (`All_9TF 5m..2d`)"),
        ("tier_a_10tf", "Tier_A (`V2 Aligned`, `All_10TF`)"),
        ("tier_c_it_10tf", "Tier_C_IT (`InTrend∩M1`, `All_10TF`)"),
    ):
        sub_obj = res["subsets"][s_key]
        lines.append(f"### {s_title}（`Base_All: N={sub_obj['base']['n']:,}, ret20={sub_obj['base']['ret20_mean']:+.4f}, h1={sub_obj['base']['half1_ret20']:+.4f}, h2={sub_obj['base']['half2_ret20']:+.4f}, d20={sub_obj['base']['dedup20_ret20']:+.4f}`）")
        lines.append("")
        p_rows: List[List[str]] = []
        for persp in PERSPECTIVES:
            for pol in POLICY_NAMES:
                if pol.startswith("PC") and persp == "scale_matched":
                    continue
                pobj = sub_obj["policies"][persp][pol]
                k, v = pobj["kept"], pobj["vetoed"]
                tag = pol if pol.startswith("PC") else f"{persp}:{pol}"
                p_rows.append([
                    tag,
                    f"{k['n']:,} ({pobj['retention_pct']:.2f}%)",
                    f"{k['ret20_mean']:+.4f}",
                    f"{k['half1_ret20']:+.4f}",
                    f"{k['half2_ret20']:+.4f}",
                    f"{k['dedup20_ret20']:+.4f}",
                    f"{v['n']:,}",
                    f"{v['ret20_mean']:+.4f}",
                    f"{v['half1_ret20']:+.4f}",
                    f"{v['half2_ret20']:+.4f}",
                    f"{v['dedup20_ret20']:+.4f}",
                    f"{pobj['kept_minus_vetoed_ret20']:+.4f}",
                ])
        _tbl(
            ["视角:策略", "留存N(%)", "Kept均", "Kept前半", "Kept后半", "Kept去重", "拦N", "Veto均", "Veto前半", "Veto后半", "Veto去重", "K-V差"],
            p_rows,
        )

    # Section 4: 10_20_35 fixed_5_10 vs scale_matched
    lines.append("## 四、`MA5-MA10` 固定内层 vs `MA_f-MA_m` 本级间距正面对比（`10_20_35` 分叉子集）")
    lines.append("")
    d_obj = res["subsets"]["scale_10_20_35_10tf"]
    d_rows: List[List[str]] = []
    for persp in PERSPECTIVES:
        for pol in ("PA1_VetoPS4", "PA2_VetoPS34", "PB1_VetoPB34", "PB2_VetoPB3", "PB3_VetoPB4"):
            pobj = d_obj["policies"][persp][pol]
            k, v = pobj["kept"], pobj["vetoed"]
            d_rows.append([
                f"{persp}:{pol}",
                f"{k['n']:,}",
                f"{k['ret20_mean']:+.4f}",
                f"{v['n']:,}",
                f"{v['ret20_mean']:+.4f}",
                f"{v['half1_ret20']:+.4f}",
                f"{v['half2_ret20']:+.4f}",
                f"{pobj['kept_minus_vetoed_ret20']:+.4f}",
            ])
    _tbl(["视角:策略", "Kept N", "Kept均", "Veto N", "Veto均", "Veto前半", "Veto后半", "K-V差"], d_rows)

    # Section 5: By Timeframe for PB1_VetoPB34 & PA2_VetoPS34 (fixed_5_10)
    lines.append("## 五、按周期（`3m..2d`）明细：`Gold_Core_A_IT` (`fixed_5_10`)")
    lines.append("")
    tf_rows: List[List[str]] = []
    for tf in TIMEFRAMES:
        t_obj = res["by_tf"][tf]
        b = t_obj["base"]
        p_pb = t_obj["policies"]["fixed_5_10"]["PB1_VetoPB34"]
        p_pa = t_obj["policies"]["fixed_5_10"]["PA2_VetoPS34"]
        tf_rows.append([
            tf,
            f"{b['n']:,}",
            f"{b['ret20_mean']:+.4f}",
            f"{p_pb['kept']['n']:,}",
            f"{p_pb['kept']['ret20_mean']:+.4f}",
            f"{p_pb['vetoed']['n']:,}",
            f"{p_pb['vetoed']['ret20_mean']:+.4f}",
            f"{p_pa['kept']['n']:,}",
            f"{p_pa['kept']['ret20_mean']:+.4f}",
            f"{p_pa['vetoed']['n']:,}",
            f"{p_pa['vetoed']['ret20_mean']:+.4f}",
        ])
    _tbl(
        ["周期", "Base N", "Base均", "PB1 Kept N", "PB1 Kept均", "PB1 Veto N", "PB1 Veto均", "PA2 Kept N", "PA2 Kept均", "PA2 Veto N", "PA2 Veto均"],
        tf_rows,
    )

    lines.append("## 六、预登记裁决明细")
    lines.append("")
    for hk in ("H_PS1", "H_PS2", "H_PS3", "H_PS4", "H_PS5"):
        lines.append(f"- **`{hk}`**：`{json.dumps(verd[hk], ensure_ascii=False)}`")
    lines.append("")
    return "\n".join(lines)


def _verify_report_numbers(res: Dict[str, Any], md_text: str) -> bool:
    """Programmatically verify key table numbers in `report.md` match `result.json`."""
    # Check reconciliation numbers and main totals appear faithfully
    for k in ("gold_core_a_it", "tier_a", "tier_c_it"):
        n_str = f"{res['reconcile']['actual'][k]['n']:,}"
        r_str = f"{res['reconcile']['actual'][k]['ret20_mean']:+.4f}"
        if n_str not in md_text or r_str not in md_text:
            return False
    # Verify all policy kept/vetoed ret20 values in gold_10tf appear in md_text
    for persp in PERSPECTIVES:
        for pol in POLICY_NAMES:
            if pol.startswith("PC") and persp == "scale_matched":
                continue
            pobj = res["subsets"]["gold_10tf"]["policies"][persp][pol]
            for s in (
                f"{pobj['kept']['ret20_mean']:+.4f}",
                f"{pobj['vetoed']['ret20_mean']:+.4f}",
                f"{pobj['kept_minus_vetoed_ret20']:+.4f}",
            ):
                if s not in md_text:
                    return False
    return True


def main() -> None:
    t0 = time.perf_counter()
    g1 = _run_gate1_anchors()
    if not g1["pass_all"]:
        print("GATE 1 FAILED:", json.dumps(g1, ensure_ascii=False, indent=2))
        sys.exit(2)

    n_workers = min(8, max(1, (os.cpu_count() or 4) - 1))
    mp_ctx = mp.get_context("spawn")
    with mp_ctx.Pool(processes=n_workers) as pool:
        sym_results = pool.map(_process_symbol, CONTRACTS)

    total_bars = sum(int(r["total_bars"]) for r in sym_results)
    max_ts = max(int(r["max_ts"]) for r in sym_results)

    tier_a_all: List[Dict[str, Any]] = []
    tier_c_it_all: List[Dict[str, Any]] = []
    gold_all: List[Dict[str, Any]] = []
    rand_pool: Dict[Tuple[str, str, int, str, int], np.ndarray] = {}
    for r in sym_results:
        tier_a_all.extend(r["tier_a"])
        tier_c_it_all.extend(r["tier_c_it"])
        gold_all.extend(r["gold_core_a_it"])
        rand_pool.update(r["rand_pool"])

    # Reconcile against GATE12_EVO_STEP_A_AUDIT.md
    actual_rec = {
        "gold_core_a_it": {"n": len(gold_all), "ret20_mean": _agg(gold_all)["ret20_mean"]},
        "tier_a": {"n": len(tier_a_all), "ret20_mean": _agg(tier_a_all)["ret20_mean"]},
        "tier_c_it": {"n": len(tier_c_it_all), "ret20_mean": _agg(tier_c_it_all)["ret20_mean"]},
    }
    diff_rec = {
        k: round(abs(actual_rec[k]["ret20_mean"] - EXPECTED_RECONCILE[k]["ret20_mean"]), 6)
        for k in EXPECTED_RECONCILE
    }
    rec_ok = all(
        actual_rec[k]["n"] == EXPECTED_RECONCILE[k]["n"] and diff_rec[k] <= 1e-4
        for k in EXPECTED_RECONCILE
    )
    if not rec_ok:
        print("RECONCILIATION FAILED:", json.dumps({"expected": EXPECTED_RECONCILE, "actual": actual_rec, "diff": diff_rec}, indent=2))
        sys.exit(3)

    gold_9tf = [r for r in gold_all if r["tf"] in TIMEFRAMES_9]
    scale_10_20_35 = [r for r in gold_all if r["scale"] == "10_20_35"]

    subsets = {
        "gold_10tf": _evaluate_subset_tables(gold_all, rand_pool),
        "gold_9tf": _evaluate_subset_tables(gold_9tf, rand_pool),
        "tier_a_10tf": _evaluate_subset_tables(tier_a_all, rand_pool),
        "tier_c_it_10tf": _evaluate_subset_tables(tier_c_it_all, rand_pool),
        "scale_10_20_35_10tf": _evaluate_subset_tables(scale_10_20_35, rand_pool),
    }

    by_tf: Dict[str, Any] = {}
    for tf in TIMEFRAMES:
        by_tf[tf] = _evaluate_subset_tables([r for r in gold_all if r["tf"] == tf], rand_pool)

    elapsed = time.perf_counter() - t0
    result: Dict[str, Any] = {
        "meta": {
            "run_id": 231,
            "design_start": DESIGN_START,
            "design_end": DESIGN_END,
            "warmup_bars": WARMUP_BARS,
            "total_bars": total_bars,
            "max_ts": max_ts,
            "val_look": 0,
            "mt4_look": 0,
            "elapsed_sec": round(elapsed, 2),
            "sha12": {
                "ma_puff_shrink_fsm_v1": _sha12("quant_lib/regimes/ma_puff_shrink_fsm/v1.py"),
                "scurve_evolved_v2": _sha12("quant_lib/entries/s_curve/scurve_evolved_v2.py"),
                "in_trend_s_fsm_v1": _sha12("quant_lib/regimes/in_trend_s_fsm/v1.py"),
                "flow_fluency_v1": _sha12("quant_lib/regimes/flow_fluency/v1.py"),
            },
        },
        "gate1": g1,
        "reconcile": {"ok": rec_ok, "expected": EXPECTED_RECONCILE, "actual": actual_rec, "diff": diff_rec},
        "subsets": subsets,
        "by_tf": by_tf,
    }
    result["verdicts"] = _evaluate_hypotheses(result)

    md_text = _generate_markdown(result)
    num_ok = _verify_report_numbers(result, md_text)
    result["meta"]["report_num_verify"] = bool(num_ok)
    if not num_ok:
        raise RuntimeError("report_num_verify failed!")

    MD_OUT.write_text(md_text + f"\n- `report_num_verify={num_ok}`\n", encoding="utf-8")
    JSON_OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    MANIFEST_OUT.write_text(
        json.dumps(
            {
                "run_id": 231,
                "samples_pool": "quant_lib/regimes/ma_puff_shrink_fsm/samples_pool.json",
                "gate1": g1,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"RUN 231 COMPLETE in {elapsed:.2f}s | reconcile_ok={rec_ok} | report_num_verify={num_ok}")
    print("VERDICTS:", json.dumps(result["verdicts"], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
