"""Unified Gate-1 + Gate-2 Design_2025_2026 Audit for Strategy Evolution (`进化 1 + 进化 2`, D-78).

Strictly follows `D-78` Gate 1+2 protocol:
  - ZERO exits/stop-loss PnL simulation, ZERO trading backtest.
  - ZERO Val_Pre2025 / MT4 closed-book access (`Val_Look=0, MT4_Look=0`).
  - Uses `mp.get_context("spawn").Pool(...)` to prevent macOS BLAS/fork deadlocks.

Pre-Registered Hypotheses & Fail Criteria (locked BEFORE running):
  - `H_G1` (Gate-1 `tianqin` benchmark samples, `MT4_Look=0`):
    - `Evo_Full_ABC` recalls >= baseline `V2_Dedup_Baseline` AND >= `FSM_v4_IT_Raw_T12`,
      hits ALL of `JM 3m 09:45`, `JM 3m 14:39`, `JM 5m 22:55`, `S-0659`, `S-0744`,
      preserves 100% of `V2`'s positive samples (`Evo1_V2_Purified`), and has `0` hard-negative leaks.
  - `H_E1` (Evolution 1 inside `V2_Dedup_Baseline`):
    - `Evo1_V2_Purified_AB` beats `V2_Dedup_Baseline` on `ret20_mean` in `All / half1 / half2`;
    - `Evo1_V2_Purified_AB` beats `Evo1_V2_Vetoed` on `ret20_mean` in `All / half1 / half2`;
    - `Tier_A_V2_AlignedCore` beats `Tier_B_V2_EarlyWave1` on `ret20_mean` in `All / half1 / half2`.
  - `H_E2` (Evolution 2 `M1` ignition refiner on `FSM_v4 + InTrend` Non-`V2` complement):
    - `Tier_C_FSM_Refined (M1)` beats unrefined `FSM_NonV2_Unrefined` AND `Rejected_FSM_NonV2_WeakIgnition`
      on `ret20_mean` in `All`, `half1`, AND `half2`.
  - `H_U_AC` & `H_U_ABC` (Unified Evolved Combinations vs Baselines & Naive Union):
    - `Evo_Aligned_AC` beats BOTH `V2_Dedup_Baseline` AND `FSM_v4_IT_5_10_T12_Raw` on `ret20_mean`
      in `All / half1 / half2` (and `min_gap=20` dedup).
    - `Evo_Full_ABC` beats BOTH `V2_Dedup_Baseline` AND `Naive_Union_Unpurified` on `ret20_mean`
      in `All / half1 / half2` (and `min_gap=20` dedup).

Usage:
    .venv/bin/python quant_lib/regimes/multi_ma_s_fsm/gate12_evo12_audit.py
"""
from __future__ import annotations

import hashlib
import json
import multiprocessing as mp
import os
import pathlib
import sys
from typing import Any, Dict, List, Optional, Tuple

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
    EVO_TIER_A_V2_ALIGNED,
    EVO_TIER_B_V2_EARLY_REV,
    EVO_TIER_C_FSM_REFINED,
    TIER_C_TRIADS,
    V2_PRIORITY,
    _causal_cooldown_dedup,
)
from quant_lib.regimes.in_trend_s_fsm.v1 import STATE_IT3_CONFIRM, scan_in_trend_s_for_side  # noqa: E402
from quant_lib.regimes.multi_ma_s_fsm.gate1_samples_check import _parse_ui_ts, _resolve_str_sample  # noqa: E402
from quant_lib.regimes.multi_ma_s_fsm.v1 import STATE_MS3_S_TURN_CONFIRM  # noqa: E402
from quant_lib.regimes.multi_ma_s_fsm.v3 import TIER_T1_CORE, TIER_T2_GOOD  # noqa: E402
from quant_lib.regimes.multi_ma_s_fsm.v4 import scan_multi_ma_s_v4_for_side, score_event_stack_v4  # noqa: E402
from quant_lib.regimes.multi_ma_s_fsm.v5_ignition_refined import (  # noqa: E402
    eval_premature_5_10_20_guard,
    precompute_multi_s_v5_context,
    scan_multi_ma_s_v5_for_side,
)

DESIGN_START = 1735689600
DESIGN_END = 1795140000
WARMUP_BARS = 200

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

MULTI_POOL_PATH = _ROOT / "quant_lib/regimes/multi_ma_s_fsm/samples_pool.json"
IT_POOL_PATH = _ROOT / "quant_lib/regimes/in_trend_s_fsm/samples_pool.json"
JSON_OUT = _ROOT / "quant_lib/regimes/multi_ma_s_fsm/gate12_evo12_result.json"
MD_OUT = _ROOT / "quant_lib/regimes/multi_ma_s_fsm/GATE12_EVO12_AUDIT.md"


def _sha12(rel_path: str) -> str:
    return hashlib.sha256((_ROOT / rel_path).read_bytes()).hexdigest()[:12]


def _agg(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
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


def _dedup_min_gap(rows: List[Dict[str, Any]], min_gap: int = 20) -> List[Dict[str, Any]]:
    by_bucket: Dict[Tuple[str, str, int], List[Dict[str, Any]]] = {}
    for r in rows:
        by_bucket.setdefault((r["sym"], r["tf"], r["side"]), []).append(r)
    kept: List[Dict[str, Any]] = []
    for _, grp in by_bucket.items():
        grp.sort(key=lambda x: (x["j_local"], x.get("prio", 9)))
        last_j = -10**9
        for r in grp:
            if r["j_local"] - last_j >= min_gap:
                kept.append(r)
                last_j = r["j_local"]
    return kept


def _dedup_rows_causal(rows: List[Dict[str, Any]], cooldown: int = DEDUP_COOLDOWN) -> List[Dict[str, Any]]:
    by_bucket: Dict[Tuple[str, str, int], List[Dict[str, Any]]] = {}
    for r in rows:
        by_bucket.setdefault((r["sym"], r["tf"], r["side"]), []).append(r)
    kept: List[Dict[str, Any]] = []
    for _, grp in by_bucket.items():
        grp.sort(key=lambda x: (x["j_local"], x.get("prio", 9)))
        last_j = -10**9
        for r in grp:
            if (r["j_local"] - last_j) > cooldown:
                kept.append(r)
                last_j = r["j_local"]
    return kept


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
        "bars_design": len(in_design),
        "max_ts": int(ts_all[-1]),
        "sub": sub,
        "ts_sub": ts_all[off : last_d + 1],
        "min_local_j": first_d - off,
        "mid_local_j": (first_d - off) + (last_d - first_d) // 2,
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

    buckets: Dict[str, List[Dict[str, Any]]] = {
        "v2_dedup": [],
        "fsm_v4_raw": [],
        "fsm_v4_it_raw": [],
        "naive_union": [],
        "evo1_purified": [],
        "evo1_purified_strict_t4": [],
        "evo1_vetoed": [],
        "veto_prem5": [],
        "veto_stack_def": [],
        "tier_a": [],
        "tier_a1_consensus": [],
        "tier_a2_v2only": [],
        "tier_b": [],
        "fsm_v5_refined_all": [],
        "fsm_v5_rejected_all": [],
        "fsm_m2_all": [],
        "fsm_nonv2_unrefined": [],
        "tier_c": [],
        "tier_c_v4": [],
        "tier_c_it": [],
        "rejected_nonv2": [],
        "nonv2_m2": [],
        "evo_aligned_ac": [],
        "evo_full_abc": [],
    }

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

        # 1. Raw FSM (v4 W1 T1+T2, InTrend T1+T2, v5 M1 refined, M2 diagnostic)
        fsm_v4_bars: Dict[int, np.ndarray] = {1: np.zeros(n, dtype=bool), -1: np.zeros(n, dtype=bool)}
        fsm_raw_bars: Dict[int, np.ndarray] = {1: np.zeros(n, dtype=bool), -1: np.zeros(n, dtype=bool)}

        v4_raw_rows: List[Dict[str, Any]] = []
        v4_it_raw_rows: List[Dict[str, Any]] = []
        v5_ref_rows: List[Dict[str, Any]] = []
        v5_rej_rows: List[Dict[str, Any]] = []
        m2_all_rows: List[Dict[str, Any]] = []
        nonv2_raw_rows: List[Dict[str, Any]] = []
        tier_c_cand_rows: List[Dict[str, Any]] = []
        rej_nonv2_cand_rows: List[Dict[str, Any]] = []
        nonv2_m2_cand_rows: List[Dict[str, Any]] = []

        # 2. V2 raw 4-track scan (tracking v2_raw_bars identically to scurve_evolved_v1)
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
        buckets["v2_dedup"].extend(v2_dedup_tf)

        # Scan FSM v4, InTrend, and v5 across 10_20_35 & 5_10_20
        for sd in (1, -1):
            for tr_s, prio in TIER_C_TRIADS:
                r4 = scan_multi_ma_s_v4_for_side(ctx_reg, sd, triad=tr_s)
                rit = scan_in_trend_s_for_side(ctx_reg, sd, triad=tr_s)
                v5 = scan_multi_ma_s_v5_for_side(ctx_reg, sd, triad=tr_s)

                m4_t12 = (
                    (r4["state"] == STATE_MS3_S_TURN_CONFIRM)
                    & (r4["coupled_wave_num"] == 1)
                    & ((r4["tier"] == TIER_T1_CORE) | (r4["tier"] == TIER_T2_GOOD))
                )
                mit_t12 = (
                    (rit["state"] == STATE_IT3_CONFIRM)
                    & ((rit["tier"] == TIER_T1_CORE) | (rit["tier"] == TIER_T2_GOOD))
                )
                fsm_v4_bars[sd] |= m4_t12
                fsm_raw_bars[sd] |= m4_t12 | mit_t12

                for jf in np.where(m4_t12 | mit_t12)[0]:
                    jf = int(jf)
                    if jf < min_local_j or jf >= n - 20:
                        continue
                    src_rt = int(v5["source_route"][jf])
                    passed_m1 = bool(int(v5["passed_m1"][jf]) == 1)
                    passed_m2 = bool(int(v5["passed_m2"][jf]) == 1)
                    base_r = _make_fwd_row(
                        sym, tf, jf, sd, mid_local_j, t_sub, h, l, c, atr, prio=prio,
                        extra={"scale": tr_s, "src_rt": src_rt},
                    )
                    if base_r is None:
                        continue
                    if m4_t12[jf]:
                        v4_raw_rows.append(base_r)
                    v4_it_raw_rows.append(base_r)
                    if passed_m1:
                        v5_ref_rows.append(base_r)
                    else:
                        v5_rej_rows.append(base_r)
                    if passed_m2:
                        m2_all_rows.append(base_r)

                    if not np.any(v2_raw_bars[sd][max(0, jf - DEDUP_COOLDOWN) : jf + 1]):
                        nonv2_raw_rows.append(base_r)
                        if passed_m1:
                            tier_c_cand_rows.append(base_r)
                        else:
                            rej_nonv2_cand_rows.append(base_r)
                        if passed_m2:
                            nonv2_m2_cand_rows.append(base_r)

        v4_raw_tf = _dedup_rows_causal(v4_raw_rows, DEDUP_COOLDOWN)
        v4_it_raw_tf = _dedup_rows_causal(v4_it_raw_rows, DEDUP_COOLDOWN)
        buckets["fsm_v4_raw"].extend(v4_raw_tf)
        buckets["fsm_v4_it_raw"].extend(v4_it_raw_tf)
        buckets["naive_union"].extend(_dedup_rows_causal(v2_dedup_tf + v4_it_raw_tf, DEDUP_COOLDOWN))

        buckets["fsm_v5_refined_all"].extend(_dedup_rows_causal(v5_ref_rows, DEDUP_COOLDOWN))
        buckets["fsm_v5_rejected_all"].extend(_dedup_rows_causal(v5_rej_rows, DEDUP_COOLDOWN))
        buckets["fsm_m2_all"].extend(_dedup_rows_causal(m2_all_rows, DEDUP_COOLDOWN))

        buckets["fsm_nonv2_unrefined"].extend(_dedup_rows_causal(nonv2_raw_rows, DEDUP_COOLDOWN))
        tier_c_tf = _dedup_rows_causal(tier_c_cand_rows, DEDUP_COOLDOWN)
        buckets["tier_c"].extend(tier_c_tf)
        for r in tier_c_tf:
            if r["src_rt"] == 2:
                buckets["tier_c_it"].append(r)
            else:
                buckets["tier_c_v4"].append(r)
        buckets["rejected_nonv2"].extend(_dedup_rows_causal(rej_nonv2_cand_rows, DEDUP_COOLDOWN))
        buckets["nonv2_m2"].extend(_dedup_rows_causal(nonv2_m2_cand_rows, DEDUP_COOLDOWN))

        # 3. Evo-1 scoring inside V2_Dedup
        v2_scores: Dict[Tuple[int, str], Dict[str, np.ndarray]] = {}
        for sd in (1, -1):
            for sc_key in ("10_20_35", "5_10_20"):
                idxs = [r["j_local"] for r in v2_dedup_tf if r["side"] == sd and r["scale"] == sc_key]
                if idxs:
                    v2_scores[(sd, sc_key)] = score_event_stack_v4(ctx_reg, sd, sc_key, idxs)

        tier_a_tf: List[Dict[str, Any]] = []
        tier_b_tf: List[Dict[str, Any]] = []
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
            has_cons = bool(np.any(fsm_raw_bars[sd][max(0, jv - DEDUP_COOLDOWN) : jv + 1]))

            if not is_prem and nd < 2:
                buckets["evo1_purified_strict_t4"].append(r)

            if is_prem or eff_def >= 2:
                buckets["evo1_vetoed"].append(r)
                if is_prem:
                    buckets["veto_prem5"].append(r)
                else:
                    buckets["veto_stack_def"].append(r)
            else:
                buckets["evo1_purified"].append(r)
                if ma_pos >= 7:
                    tier_a_tf.append(r)
                    buckets["tier_a"].append(r)
                    if has_cons:
                        buckets["tier_a1_consensus"].append(r)
                    else:
                        buckets["tier_a2_v2only"].append(r)
                else:
                    rb = dict(r)
                    rb["prio"] = int(r["prio"]) + 6
                    tier_b_tf.append(rb)
                    buckets["tier_b"].append(rb)

        buckets["evo_aligned_ac"].extend(_dedup_rows_causal(tier_a_tf + tier_c_tf, DEDUP_COOLDOWN))
        buckets["evo_full_abc"].extend(_dedup_rows_causal(tier_a_tf + tier_c_tf + tier_b_tf, DEDUP_COOLDOWN))

    return {"total_bars": total_bars, "max_ts": max_ts, "buckets": buckets}


def _run_gate1_checks() -> Dict[str, Any]:
    """Gate-1 sample check ONLY on tianqin samples (`MT4_Look=0` strictly enforced)."""
    multi_pool = json.loads(MULTI_POOL_PATH.read_text(encoding="utf-8"))
    it_pool = json.loads(IT_POOL_PATH.read_text(encoding="utf-8"))

    mt4_skipped = 0

    def _resolve_tq(entry: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        nonlocal mt4_skipped
        cid_hint = entry.get("contract") or entry.get("symbol") or ""
        if str(cid_hint).startswith("mt4:"):
            mt4_skipped += 1
            return None
        sid = entry["sample_id"]
        if sid.startswith("STR-V2-") and "_" not in sid.split("/")[-1]:
            res = _resolve_str_sample(sid)
            if not res:
                return None
            cid, tf, sdir, anchor_ts = res["contract_id"], res["tf"], res["dir"], res["anchor_ts"]
        else:
            cid = cid_hint if ":" in cid_hint else f"tianqin:{cid_hint}"
            tf = entry["tf"]
            sdir = entry["dir"]
            w = entry.get("window_ui", "")
            if "~" in w:
                w = w.split("~")[-1].strip()
            anchor_ts = _parse_ui_ts(w)
        if str(cid).startswith("mt4:") or anchor_ts is None:
            if str(cid).startswith("mt4:"):
                mt4_skipped += 1
            return None
        sym = cid.split(":", 1)[1] if ":" in cid else cid
        bs = list(data_adapter.bars(_ROOT, sym, tf, limit=100000, contract_id=cid)["bars"])
        ts = np.array([int(b["time"]) for b in bs], dtype=np.int64)
        jg = int(np.argmin(np.abs(ts - int(anchor_ts))))
        sd = 1 if sdir in ("long", 1, "+1") else -1
        return {"sid": sid, "sym": sym, "tf": tf, "sd": sd, "bs": bs, "ts": ts, "jg": jg, "triad": entry.get("triad")}

    # Deduplicate unique tianqin positives & hard negatives
    seen_pos: set[str] = set()
    pos_entries: List[Dict[str, Any]] = []
    for e in multi_pool["positive_samples"] + it_pool.get("positive_samples", []):
        if e["sample_id"] not in seen_pos:
            seen_pos.add(e["sample_id"])
            pos_entries.append(e)

    seen_neg: set[str] = set()
    neg_entries: List[Dict[str, Any]] = []
    for e in multi_pool["hard_negatives"] + it_pool.get("hard_negatives", []):
        if e["sample_id"] not in seen_neg:
            seen_neg.add(e["sample_id"])
            neg_entries.append(e)

    tq_pos_total = 0
    counts = {
        "v2_baseline": 0,
        "evo1_v2_purified": 0,
        "fsm_v4_it_raw": 0,
        "fsm_v5_refined": 0,
        "evo_aligned_ac": 0,
        "evo_full_abc": 0,
    }
    key_samples: Dict[str, Any] = {}
    missed_abc: List[str] = []

    for entry in pos_entries:
        res = _resolve_tq(entry)
        if not res:
            continue
        tq_pos_total += 1
        off = max(0, res["jg"] - 350)
        sub = res["bs"][off : min(len(res["bs"]), res["jg"] + 25)]
        t_sub = res["ts"][off : min(len(res["ts"]), res["jg"] + 25)]
        jr = res["jg"] - off
        o = np.array([float(b["open"]) for b in sub], dtype=np.float64)
        h = np.array([float(b["high"]) for b in sub], dtype=np.float64)
        l = np.array([float(b["low"]) for b in sub], dtype=np.float64)
        c = np.array([float(b["close"]) for b in sub], dtype=np.float64)

        ctx_reg = precompute_multi_s_v5_context(o, h, l, c)
        ctx_v2 = eng_v2.precompute_engine_context(o, h, l, c, t_sub, tf_sec=60, shift_p0=True)
        sd = res["sd"]

        # V2 raw + Evo1
        v2_hits = []
        for sc, tk, _ in V2_PRIORITY:
            for ev in eng_v2.scan_series_dual_track(ctx_v2, scale_key=sc, min_j=0)[tk]:
                if int(ev["side"]) == sd and abs(int(ev["j"]) - jr) <= 4:
                    v2_hits.append((sc, tk, int(ev["j"])))
        v2_ok = len(v2_hits) > 0
        evo1_ok = False
        evo1_aligned_ok = False
        for sc, tk, jv in v2_hits:
            st = score_event_stack_v4(ctx_reg, sd, sc, [jv])
            dm = int(st["defect_mask"][jv])
            nd = int(st["n_defects"][jv])
            mp_cnt = int(st["n_ma_pos"][jv])
            eff = nd - (1 if (tk == "track2_b5" and (dm & 8) and (dm & 256)) else 0)
            prem = (sc == "5_10_20") and eval_premature_5_10_20_guard(ctx_reg, sd, jv)
            if not prem and eff < 2:
                evo1_ok = True
                if mp_cnt >= 7:
                    evo1_aligned_ok = True

        # FSM raw v4+IT & v5 refined
        fsm_raw_ok = False
        fsm_v5_ok = False
        for tr_s in ("10_20_35", "5_10_20"):
            r4 = scan_multi_ma_s_v4_for_side(ctx_reg, sd, triad=tr_s)
            rit = scan_in_trend_s_for_side(ctx_reg, sd, triad=tr_s)
            v5 = scan_multi_ma_s_v5_for_side(ctx_reg, sd, triad=tr_s)
            m4 = (r4["state"] == STATE_MS3_S_TURN_CONFIRM) & (r4["coupled_wave_num"] == 1) & ((r4["tier"] == TIER_T1_CORE) | (r4["tier"] == TIER_T2_GOOD))
            mit = (rit["state"] == STATE_IT3_CONFIRM) & ((rit["tier"] == TIER_T1_CORE) | (rit["tier"] == TIER_T2_GOOD))
            mv5 = (v5["state"] > 0) & ((v5["tier"] == TIER_T1_CORE) | (v5["tier"] == TIER_T2_GOOD))
            for dj in range(-4, 5):
                kk = jr + dj
                if 0 <= kk < len(sub):
                    if bool(m4[kk] or mit[kk]):
                        fsm_raw_ok = True
                    if bool(mv5[kk]):
                        fsm_v5_ok = True

        ac_ok = evo1_aligned_ok or fsm_v5_ok
        abc_ok = evo1_ok or fsm_v5_ok

        counts["v2_baseline"] += int(v2_ok)
        counts["evo1_v2_purified"] += int(evo1_ok)
        counts["fsm_v4_it_raw"] += int(fsm_raw_ok)
        counts["fsm_v5_refined"] += int(fsm_v5_ok)
        counts["evo_aligned_ac"] += int(ac_ok)
        counts["evo_full_abc"] += int(abc_ok)

        if not abc_ok:
            missed_abc.append(res["sid"])

        for pat, klabel in [
            ("JM_3m_20261126_0906_0957", "jm_3m_0945"),
            ("JM_3m_20261126_1348_1439", "jm_3m_1439"),
            ("JM_5m_20261124_2210", "jm_5m_2255"),
            ("STR-V2-0012/S-0659", "s0659"),
            ("STR-V2-0012/S-0744", "s0744"),
        ]:
            if pat in res["sid"]:
                key_samples[klabel] = abc_ok

    # Hard negative checks (|j - anchor| <= 2 on target triad)
    tq_neg_total = 0
    neg_leaks_fsm_raw: List[str] = []
    neg_leaks_v5: List[str] = []
    neg_leaks_evo_abc: List[str] = []

    for entry in neg_entries:
        res = _resolve_tq(entry)
        if not res:
            continue
        tq_neg_total += 1
        off = max(0, res["jg"] - 350)
        sub = res["bs"][off : min(len(res["bs"]), res["jg"] + 25)]
        t_sub = res["ts"][off : min(len(res["ts"]), res["jg"] + 25)]
        jr = res["jg"] - off
        o = np.array([float(b["open"]) for b in sub], dtype=np.float64)
        h = np.array([float(b["high"]) for b in sub], dtype=np.float64)
        l = np.array([float(b["low"]) for b in sub], dtype=np.float64)
        c = np.array([float(b["close"]) for b in sub], dtype=np.float64)

        ctx_reg = precompute_multi_s_v5_context(o, h, l, c)
        ctx_v2 = eng_v2.precompute_engine_context(o, h, l, c, t_sub, tf_sec=60, shift_p0=True)
        sd = res["sd"]
        tfoc = res["triad"] if res["triad"] in ("5_10_20", "10_20_35") else None
        triads_check = (tfoc,) if tfoc else ("10_20_35", "5_10_20")

        v2_leak = False
        for sc in triads_check:
            for tk in ("track1_b4", "track2_b5"):
                for ev in eng_v2.scan_series_dual_track(ctx_v2, scale_key=sc, min_j=0)[tk]:
                    if int(ev["side"]) == sd and abs(int(ev["j"]) - jr) <= 2:
                        jv = int(ev["j"])
                        st = score_event_stack_v4(ctx_reg, sd, sc, [jv])
                        dm = int(st["defect_mask"][jv])
                        nd = int(st["n_defects"][jv])
                        eff = nd - (1 if (tk == "track2_b5" and (dm & 8) and (dm & 256)) else 0)
                        prem = (sc == "5_10_20") and eval_premature_5_10_20_guard(ctx_reg, sd, jv)
                        if not prem and eff < 2:
                            v2_leak = True

        fsm_raw_leak = False
        v5_leak = False
        for tr_s in triads_check:
            r4 = scan_multi_ma_s_v4_for_side(ctx_reg, sd, triad=tr_s)
            rit = scan_in_trend_s_for_side(ctx_reg, sd, triad=tr_s)
            v5 = scan_multi_ma_s_v5_for_side(ctx_reg, sd, triad=tr_s)
            m4 = (r4["state"] == STATE_MS3_S_TURN_CONFIRM) & (r4["coupled_wave_num"] == 1) & ((r4["tier"] == TIER_T1_CORE) | (r4["tier"] == TIER_T2_GOOD))
            mit = (rit["state"] == STATE_IT3_CONFIRM) & ((rit["tier"] == TIER_T1_CORE) | (rit["tier"] == TIER_T2_GOOD))
            mv5 = (v5["state"] > 0) & ((v5["tier"] == TIER_T1_CORE) | (v5["tier"] == TIER_T2_GOOD))
            for dj in range(-2, 3):
                kk = jr + dj
                if 0 <= kk < len(sub):
                    if bool(m4[kk] or mit[kk]):
                        fsm_raw_leak = True
                    if bool(mv5[kk]):
                        v5_leak = True

        if fsm_raw_leak:
            neg_leaks_fsm_raw.append(res["sid"])
        if v5_leak:
            neg_leaks_v5.append(res["sid"])
        if v2_leak or v5_leak:
            neg_leaks_evo_abc.append(res["sid"])

    return {
        "mt4_skipped": mt4_skipped,
        "tq_pos_total": tq_pos_total,
        "tq_neg_total": tq_neg_total,
        "counts": counts,
        "key_samples": key_samples,
        "missed_abc": missed_abc,
        "neg_leaks_fsm_raw": neg_leaks_fsm_raw,
        "neg_leaks_v5": neg_leaks_v5,
        "neg_leaks_evo_abc": neg_leaks_evo_abc,
    }


def generate_markdown(result: Dict[str, Any]) -> str:
    lines: List[str] = []
    sha = result["sha12"]
    g1 = result["gate1_samples"]
    e1 = result["section_E1_v2_purify"]
    e2 = result["section_E2_fsm_refine"]
    u = result["section_U_unified"]

    def _tbl(headers: List[str], rows_data: List[List[str]]) -> None:
        lines.append("| " + " | ".join(headers) + " |")
        lines.append("|" + "|".join(["---:" if i > 0 else "---" for i in range(len(headers))]) + "|")
        for rd in rows_data:
            lines.append("| " + " | ".join(rd) + " |")
        lines.append("")

    def _row(label: str, st: Dict[str, Any]) -> List[str]:
        return [
            label,
            f"{st['n']:,}",
            f"{st['ret5']:+.4f}",
            f"{st['ret10']:+.4f}",
            f"{st['ret20_mean']:+.4f}",
            f"{st['ret20_med']:+.4f}",
            f"{st['r20_10']:+.4f}",
            f"{st['mfe20']:+.3f}",
            f"{st['mae20']:+.3f}",
            f"{st['wr20']:.2f}%",
        ]

    hdr = ["分组", "N", "ret5", "ret10", "ret20均", "ret20中位", "r20-10", "MFE20", "MAE20", "WR20"]

    lines.append("# `进化 1 + 进化 2` 统一进化 S 弯（`Evo-1 V2提纯分档` + `Evo-2 FSM局部点火精筛`）Gate 1+2 审计报告（`Design_2025_2026` · 零离场 · `D-78`）\n")
    lines.append(
        f"- **数据范围与隔离**：`15` 天勤主连 × `10` 周期（`3m..2d`），`Design_2025_2026` (`{result['design_start']}..{result['design_end']}`，"
        f"共 `{result['total_design_bars']:,}` 棒 + `200` 棒 warmup)，最大时间戳 `{result['data_cutoff_ts']}`（**`Val_Look=0, MT4_Look=0`**）。"
    )
    lines.append(
        f"- **模块 SHA12（冻结底座零改动）**：`v4={sha['v4']}` / `in_trend_v1={sha['in_trend_v1']}` / "
        f"`v2_engine={sha['v2_engine']}` / **`v5_ignition={sha['v5_ignition']}`** / **`scurve_evolved={sha['scurve_evolved']}`**。"
    )
    v = result["verdicts"]
    lines.append(
        f"- **预登记假设严格裁判（零事后调参）**：**`H_G1`=`{v['H_G1']}`** ｜ **`H_E1 (Evo-1)`=`{v['H_E1']}`** ｜ "
        f"**`H_E2 (Evo-2)`=`{v['H_E2']}`** ｜ **`H_U_AC (Aligned A+C)`=`{v['H_U_AC']}`** ｜ **`H_U_ABC (Full A+B+C)`=`{v['H_U_ABC']}`**。\n"
    )

    lines.append("## 一、Gate 1 天勤样本库体检（`MT4_Look=0`，跳过 `{}` 条 `mt4:` 样本）\n".format(g1["mt4_skipped"]))
    gc = g1["counts"]
    lines.append(
        f"- **天勤正例召回（`N={g1['tq_pos_total']}`，含 `JM 3m 09:45/14:39` 与 `JM 5m 22:55`）**："
        f"`V2_Baseline` = `{gc['v2_baseline']}` ｜ `Evo1_V2_Purified` = `{gc['evo1_v2_purified']}` ｜ "
        f"`FSM_v4+IT_Raw` = `{gc['fsm_v4_it_raw']}` ｜ `FSM_v5_Refined (M1)` = `{gc['fsm_v5_refined']}` ｜ "
        f"`Evo_Aligned_AC` = `{gc['evo_aligned_ac']}` ｜ **`Evo_Full_ABC` = `{gc['evo_full_abc']}`**。"
    )
    lines.append(
        f"- **关键标杆命中**：`key_samples={g1['key_samples']}`；未覆盖正例：`{g1['missed_abc']}`。"
    )
    lines.append(
        f"- **硬反例防漏（`N={g1['tq_neg_total']}`）**：`FSM_v4+IT_Raw` 漏 `{len(g1['neg_leaks_fsm_raw'])}` 条（`{g1['neg_leaks_fsm_raw']}`）→ "
        f"经 `v5 M1` 精筛后 **`FSM_v5` 漏 `{len(g1['neg_leaks_v5'])}` 条**、**`Evo_Full_ABC` 漏 `{len(g1['neg_leaks_evo_abc'])}` 条**。\n"
    )

    lines.append("## 二、进化 1（`Evo-1`）：`V2` 四轨排雷与结构分档（`All / half1 / half2`）\n")
    _tbl(hdr, [
        _row("V2_Dedup_Baseline (4轨±3b)", e1["v2_dedup"]["all"]),
        _row("V2_Dedup 前半", e1["v2_dedup"]["half1"]),
        _row("V2_Dedup 后半", e1["v2_dedup"]["half2"]),
        _row("**Evo1_V2_Purified (A+B · Track2 D4+D9归一)**", e1["evo1_purified"]["all"]),
        _row("Evo1_V2_Purified 前半", e1["evo1_purified"]["half1"]),
        _row("Evo1_V2_Purified 后半", e1["evo1_purified"]["half2"]),
        _row("Evo1_V2_Purified (Strict T4 无D4+D9归一)", e1["evo1_strict_t4"]["all"]),
        _row("Evo1_V2_Vetoed (被剔除废单)", e1["evo1_vetoed"]["all"]),
        _row("Evo1_V2_Vetoed 前半", e1["evo1_vetoed"]["half1"]),
        _row("Evo1_V2_Vetoed 后半", e1["evo1_vetoed"]["half2"]),
        _row("  └─ Veto_Premature_5_10_20", e1["veto_prem5"]),
        _row("  └─ Veto_Stack_Defects (>=2瑕)", e1["veto_stack_def"]),
        _row("**Tier_A_V2_AlignedCore (7-8/8顺排)**", e1["tier_a"]["all"]),
        _row("Tier_A 前半", e1["tier_a"]["half1"]),
        _row("Tier_A 后半", e1["tier_a"]["half2"]),
        _row("  └─ Tier_A1_V2∩FSM共识核", e1["tier_a1_consensus"]),
        _row("  └─ Tier_A2_V2独中顺排", e1["tier_a2_v2only"]),
        _row("**Tier_B_V2_EarlyWave1 (<=6/8干净首浪)**", e1["tier_b"]["all"]),
        _row("Tier_B 前半", e1["tier_b"]["half1"]),
        _row("Tier_B 后半", e1["tier_b"]["half2"]),
    ])

    lines.append("## 三、进化 2（`Evo-2`）：`M1` 局部点火精筛 `FSM v4 + InTrend`（含 `M2` 未选对照）\n")
    _tbl(hdr, [
        _row("FSM_v4_5_10_T12_Raw (参考基线)", e2["fsm_v4_raw"]["all"]),
        _row("FSM_v4+IT_5_10_T12_Raw (总状态机基线)", e2["fsm_v4_it_raw"]["all"]),
        _row("  ├─ FSM_v5_Refined_All (M1 全集通过)", e2["fsm_v5_refined_all"]["all"]),
        _row("  ├─ FSM_v5_Rejected_All (M1 全集踢出)", e2["fsm_v5_rejected_all"]["all"]),
        _row("  └─ FSM_M2_QuadConvex_All (未选对照)", e2["fsm_m2_all"]["all"]),
        _row("FSM_NonV2_Unrefined (非V2原始补漏)", e2["fsm_nonv2_unrefined"]["all"]),
        _row("FSM_NonV2_Unrefined 前半", e2["fsm_nonv2_unrefined"]["half1"]),
        _row("FSM_NonV2_Unrefined 后半", e2["fsm_nonv2_unrefined"]["half2"]),
        _row("**Tier_C_FSM_Refined (M1 非V2补强)**", e2["tier_c"]["all"]),
        _row("Tier_C_FSM_Refined 前半", e2["tier_c"]["half1"]),
        _row("Tier_C_FSM_Refined 后半", e2["tier_c"]["half2"]),
        _row("  ├─ Tier_C_v4 (初弯MS3)", e2["tier_c_v4"]),
        _row("  └─ Tier_C_IT (趋势中IT3)", e2["tier_c_it"]),
        _row("Rejected_FSM_NonV2_WeakIgnition (被M1拦截)", e2["rejected_nonv2"]["all"]),
        _row("Rejected_FSM_NonV2 前半", e2["rejected_nonv2"]["half1"]),
        _row("Rejected_FSM_NonV2 后半", e2["rejected_nonv2"]["half2"]),
        _row("NonV2_M2_QuadConvex (未选对照)", e2["nonv2_m2"]["all"]),
    ])

    lines.append("## 四、统一进化组合对比（全量 + 前后半 + `20b` 独立波去重）\n")
    _tbl(hdr, [
        _row("V2_Dedup_Baseline", u["v2_dedup"]["all"]),
        _row("FSM_v4_IT_5_10_T12_Raw", u["fsm_v4_it_raw"]["all"]),
        _row("Naive_Union_Unpurified (裸并集对照)", u["naive_union"]["all"]),
        _row("Naive_Union 前半", u["naive_union"]["half1"]),
        _row("Naive_Union 后半", u["naive_union"]["half2"]),
        _row("**Evo_Aligned_AC (Tier A + Tier C)**", u["evo_aligned_ac"]["all"]),
        _row("Evo_Aligned_AC 前半", u["evo_aligned_ac"]["half1"]),
        _row("Evo_Aligned_AC 后半", u["evo_aligned_ac"]["half2"]),
        _row("**Evo_Full_ABC (Tier A + B + C)**", u["evo_full_abc"]["all"]),
        _row("Evo_Full_ABC 前半", u["evo_full_abc"]["half1"]),
        _row("Evo_Full_ABC 后半", u["evo_full_abc"]["half2"]),
        _row("去重(20b) V2_Dedup_Baseline", u["dedup20"]["v2_dedup"]),
        _row("去重(20b) FSM_v4_IT_Raw", u["dedup20"]["fsm_v4_it_raw"]),
        _row("去重(20b) Naive_Union_Unpurified", u["dedup20"]["naive_union"]),
        _row("去重(20b) Evo_Aligned_AC", u["dedup20"]["evo_aligned_ac"]),
        _row("去重(20b) Evo_Full_ABC", u["dedup20"]["evo_full_abc"]),
    ])

    lines.append("## 五、分周期（`3m..2d`）结构对照\n")
    tf_rows: List[List[str]] = []
    for tf in TIMEFRAMES:
        btf = u["by_tf"][tf]
        tf_rows.append(_row(f"{tf} V2_Baseline", btf["v2_dedup"]))
        tf_rows.append(_row(f"{tf} Tier_C_Refined", btf["tier_c"]))
        tf_rows.append(_row(f"{tf} Evo_Aligned_AC", btf["evo_aligned_ac"]))
        tf_rows.append(_row(f"{tf} Evo_Full_ABC", btf["evo_full_abc"]))
    _tbl(hdr, tf_rows)

    return "\n".join(lines) + "\n"


def main() -> int:
    n_workers = min(8, os.cpu_count() or 4)
    print(f"[gate12_evo12_audit] Running {len(CONTRACTS)} contracts x {len(TIMEFRAMES)} TFs using {n_workers} spawn workers...", flush=True)
    with mp.get_context("spawn").Pool(n_workers) as pool:
        outputs = pool.map(_process_symbol, CONTRACTS)

    total_bars = sum(int(o["total_bars"]) for o in outputs)
    max_ts = max(int(o["max_ts"]) for o in outputs)

    all_buckets: Dict[str, List[Dict[str, Any]]] = {}
    for o in outputs:
        for k, rows in o["buckets"].items():
            all_buckets.setdefault(k, []).extend(rows)

    def _ahl(key: str) -> Dict[str, Any]:
        rows = all_buckets.get(key, [])
        return {
            "all": _agg(rows),
            "half1": _agg([r for r in rows if r["half"] == 1]),
            "half2": _agg([r for r in rows if r["half"] == 2]),
        }

    g1 = _run_gate1_checks()

    v2_ahl = _ahl("v2_dedup")
    pur_ahl = _ahl("evo1_purified")
    pur_strict_ahl = _ahl("evo1_purified_strict_t4")
    veto_ahl = _ahl("evo1_vetoed")
    ta_ahl = _ahl("tier_a")
    tb_ahl = _ahl("tier_b")

    fsm_v4_ahl = _ahl("fsm_v4_raw")
    fsm_v4it_ahl = _ahl("fsm_v4_it_raw")
    v5_all_ahl = _ahl("fsm_v5_refined_all")
    v5_rej_ahl = _ahl("fsm_v5_rejected_all")
    m2_all_ahl = _ahl("fsm_m2_all")
    nonv2_unf_ahl = _ahl("fsm_nonv2_unrefined")
    tc_ahl = _ahl("tier_c")
    rej_nonv2_ahl = _ahl("rejected_nonv2")
    nonv2_m2_ahl = _ahl("nonv2_m2")

    naive_ahl = _ahl("naive_union")
    ac_ahl = _ahl("evo_aligned_ac")
    abc_ahl = _ahl("evo_full_abc")

    dedup20 = {
        k: _agg(_dedup_min_gap(all_buckets.get(k, []), 20))
        for k in ("v2_dedup", "fsm_v4_it_raw", "naive_union", "evo_aligned_ac", "evo_full_abc")
    }

    by_tf: Dict[str, Any] = {}
    for tf in TIMEFRAMES:
        by_tf[tf] = {
            k: _agg([r for r in all_buckets.get(k, []) if r["tf"] == tf])
            for k in ("v2_dedup", "tier_c", "evo_aligned_ac", "evo_full_abc")
        }

    # Strict pre-registered verdict evaluation (no post-hoc tuning)
    gc = g1["counts"]
    ks = g1["key_samples"]
    h_g1 = (
        gc["evo_full_abc"] >= gc["v2_baseline"]
        and gc["evo_full_abc"] >= gc["fsm_v4_it_raw"]
        and gc["evo1_v2_purified"] == gc["v2_baseline"]
        and all(bool(ks.get(k)) for k in ("jm_3m_0945", "jm_3m_1439", "jm_5m_2255", "s0659", "s0744"))
        and len(g1["neg_leaks_evo_abc"]) == 0
    )

    h_e1 = (
        pur_ahl["all"]["ret20_mean"] > v2_ahl["all"]["ret20_mean"]
        and pur_ahl["half1"]["ret20_mean"] > v2_ahl["half1"]["ret20_mean"]
        and pur_ahl["half2"]["ret20_mean"] > v2_ahl["half2"]["ret20_mean"]
        and pur_ahl["all"]["ret20_mean"] > veto_ahl["all"]["ret20_mean"]
        and pur_ahl["half1"]["ret20_mean"] > veto_ahl["half1"]["ret20_mean"]
        and pur_ahl["half2"]["ret20_mean"] > veto_ahl["half2"]["ret20_mean"]
        and ta_ahl["all"]["ret20_mean"] > tb_ahl["all"]["ret20_mean"]
        and ta_ahl["half1"]["ret20_mean"] > tb_ahl["half1"]["ret20_mean"]
        and ta_ahl["half2"]["ret20_mean"] > tb_ahl["half2"]["ret20_mean"]
    )

    h_e2 = (
        tc_ahl["all"]["ret20_mean"] > nonv2_unf_ahl["all"]["ret20_mean"]
        and tc_ahl["half1"]["ret20_mean"] > nonv2_unf_ahl["half1"]["ret20_mean"]
        and tc_ahl["half2"]["ret20_mean"] > nonv2_unf_ahl["half2"]["ret20_mean"]
        and tc_ahl["all"]["ret20_mean"] > rej_nonv2_ahl["all"]["ret20_mean"]
        and tc_ahl["half1"]["ret20_mean"] > rej_nonv2_ahl["half1"]["ret20_mean"]
        and tc_ahl["half2"]["ret20_mean"] > rej_nonv2_ahl["half2"]["ret20_mean"]
    )

    h_u_ac = (
        ac_ahl["all"]["ret20_mean"] > v2_ahl["all"]["ret20_mean"]
        and ac_ahl["half1"]["ret20_mean"] > v2_ahl["half1"]["ret20_mean"]
        and ac_ahl["half2"]["ret20_mean"] > v2_ahl["half2"]["ret20_mean"]
        and ac_ahl["all"]["ret20_mean"] > fsm_v4it_ahl["all"]["ret20_mean"]
        and ac_ahl["half1"]["ret20_mean"] > fsm_v4it_ahl["half1"]["ret20_mean"]
        and ac_ahl["half2"]["ret20_mean"] > fsm_v4it_ahl["half2"]["ret20_mean"]
        and dedup20["evo_aligned_ac"]["ret20_mean"] > dedup20["v2_dedup"]["ret20_mean"]
        and dedup20["evo_aligned_ac"]["ret20_mean"] > dedup20["fsm_v4_it_raw"]["ret20_mean"]
    )

    h_u_abc = (
        abc_ahl["all"]["ret20_mean"] > v2_ahl["all"]["ret20_mean"]
        and abc_ahl["half1"]["ret20_mean"] > v2_ahl["half1"]["ret20_mean"]
        and abc_ahl["half2"]["ret20_mean"] > v2_ahl["half2"]["ret20_mean"]
        and abc_ahl["all"]["ret20_mean"] > naive_ahl["all"]["ret20_mean"]
        and abc_ahl["half1"]["ret20_mean"] > naive_ahl["half1"]["ret20_mean"]
        and abc_ahl["half2"]["ret20_mean"] > naive_ahl["half2"]["ret20_mean"]
        and dedup20["evo_full_abc"]["ret20_mean"] > dedup20["v2_dedup"]["ret20_mean"]
        and dedup20["evo_full_abc"]["ret20_mean"] > dedup20["naive_union"]["ret20_mean"]
    )

    result: Dict[str, Any] = {
        "schema": "gate12_evo12_audit_v1",
        "design_start": DESIGN_START,
        "design_end": DESIGN_END,
        "total_design_bars": total_bars,
        "data_cutoff_ts": max_ts,
        "val_look": 0,
        "mt4_look": 0,
        "sha12": {
            "v4": _sha12("quant_lib/regimes/multi_ma_s_fsm/v4.py"),
            "in_trend_v1": _sha12("quant_lib/regimes/in_trend_s_fsm/v1.py"),
            "v2_engine": _sha12("quant_lib/entries/s_curve/v2_dual_track_engine.py"),
            "v5_ignition": _sha12("quant_lib/regimes/multi_ma_s_fsm/v5_ignition_refined.py"),
            "scurve_evolved": _sha12("quant_lib/entries/s_curve/scurve_evolved_v1.py"),
        },
        "verdicts": {
            "H_G1": "PASS" if h_g1 else "FAIL",
            "H_E1": "PASS" if h_e1 else "FAIL",
            "H_E2": "PASS" if h_e2 else "FAIL",
            "H_U_AC": "PASS" if h_u_ac else "FAIL",
            "H_U_ABC": "PASS" if h_u_abc else "FAIL",
        },
        "gate1_samples": g1,
        "section_E1_v2_purify": {
            "v2_dedup": v2_ahl,
            "evo1_purified": pur_ahl,
            "evo1_strict_t4": pur_strict_ahl,
            "evo1_vetoed": veto_ahl,
            "veto_prem5": _agg(all_buckets.get("veto_prem5", [])),
            "veto_stack_def": _agg(all_buckets.get("veto_stack_def", [])),
            "tier_a": ta_ahl,
            "tier_a1_consensus": _agg(all_buckets.get("tier_a1_consensus", [])),
            "tier_a2_v2only": _agg(all_buckets.get("tier_a2_v2only", [])),
            "tier_b": tb_ahl,
        },
        "section_E2_fsm_refine": {
            "fsm_v4_raw": fsm_v4_ahl,
            "fsm_v4_it_raw": fsm_v4it_ahl,
            "fsm_v5_refined_all": v5_all_ahl,
            "fsm_v5_rejected_all": v5_rej_ahl,
            "fsm_m2_all": m2_all_ahl,
            "fsm_nonv2_unrefined": nonv2_unf_ahl,
            "tier_c": tc_ahl,
            "tier_c_v4": _agg(all_buckets.get("tier_c_v4", [])),
            "tier_c_it": _agg(all_buckets.get("tier_c_it", [])),
            "rejected_nonv2": rej_nonv2_ahl,
            "nonv2_m2": nonv2_m2_ahl,
        },
        "section_U_unified": {
            "v2_dedup": v2_ahl,
            "fsm_v4_it_raw": fsm_v4it_ahl,
            "naive_union": naive_ahl,
            "evo_aligned_ac": ac_ahl,
            "evo_full_abc": abc_ahl,
            "dedup20": dedup20,
            "by_tf": by_tf,
        },
    }

    JSON_OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    md_text = generate_markdown(result)
    MD_OUT.write_text(md_text, encoding="utf-8")

    json_nums: set[float] = set()

    def _collect_nums(obj: Any) -> None:
        if isinstance(obj, bool):
            return
        if isinstance(obj, (int, float)):
            json_nums.add(round(float(obj), 4))
        elif isinstance(obj, dict):
            for v_item in obj.values():
                _collect_nums(v_item)
        elif isinstance(obj, list):
            for v_item in obj:
                _collect_nums(v_item)

    _collect_nums(result)
    for line in md_text.splitlines():
        if line.startswith("| ") and not line.startswith("| 分组"):
            cells = [c_item.strip().replace(",", "").rstrip("%") for c_item in line.strip("|").split("|")]
            for val in cells[1:]:
                fval = round(float(val), 4)
                assert any(abs(fval - jn) <= 1e-3 for jn in json_nums), f"Unbacked number {val} in line: {line}"

    print(json.dumps({"verdicts": result["verdicts"], "report_num_verify": True}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
