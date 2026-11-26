"""Option A Gate-1 + Gate-2 Dissection Audit (`Design_2025_2026`, Zero Exits, D-78).

Tests two concrete hypotheses from `F-170`:
  1. Dropping `Tier_C_v4` cleanly yields:
     - `Gold_Core_A_IT` (`Tier_A + Tier_C_IT`)
     - `Full_NoV4_AB_IT` (`Tier_A + Tier_C_IT + Tier_B`)
  2. 7-way atomic factor X-ray inside `FSM_v4_NonV2` (`M1`, `F1..F5`, `Subtype`, `Tier`) and
     3 pre-registered Gentle-Uncoil (`温和缓起 · 非急刺`) rules (`G1 / G2 / G3`) via
     `gentle_v4_probe.py` & `scurve_evolved_v2.py`.

Strictly follows `D-78` Gate 1+2 protocol (`Val_Look=0, MT4_Look=0`, ZERO trading backtests,
`mp.get_context("spawn").Pool(...)` on macOS).

Usage:
    .venv/bin/python quant_lib/regimes/multi_ma_s_fsm/gate12_evo_step_a_audit.py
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
    TIER_C_TRIADS,
    V2_PRIORITY,
)
from quant_lib.regimes.in_trend_s_fsm.v1 import STATE_IT3_CONFIRM, scan_in_trend_s_for_side  # noqa: E402
from quant_lib.regimes.multi_ma_s_fsm.gate1_samples_check import _parse_ui_ts, _resolve_str_sample  # noqa: E402
from quant_lib.regimes.multi_ma_s_fsm.gentle_v4_probe import scan_gentle_v4_for_side  # noqa: E402
from quant_lib.regimes.multi_ma_s_fsm.v1 import STATE_MS3_S_TURN_CONFIRM, SUBTYPE_SHALLOW_S  # noqa: E402
from quant_lib.regimes.multi_ma_s_fsm.v3 import TIER_T1_CORE, TIER_T2_GOOD  # noqa: E402
from quant_lib.regimes.multi_ma_s_fsm.v4 import scan_multi_ma_s_v4_for_side, score_event_stack_v4  # noqa: E402
from quant_lib.regimes.multi_ma_s_fsm.v5_ignition_refined import (  # noqa: E402
    ROUTE_IN_TREND_IT3,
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
JSON_OUT = _ROOT / "quant_lib/regimes/multi_ma_s_fsm/gate12_evo_step_a_result.json"
MD_OUT = _ROOT / "quant_lib/regimes/multi_ma_s_fsm/GATE12_EVO_STEP_A_AUDIT.md"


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
        "fsm_v4_it_raw": [],
        "evo_aligned_ac_v1": [],
        "evo_full_abc_v1": [],
        "tier_a": [],
        "tier_b": [],
        "tier_c_it": [],
        "gold_core_a_it": [],
        "full_nov4_ab_it": [],
        "v4_nonv2_all": [],
        "aligned_a_it_g1": [],
        "aligned_a_it_g2": [],
        "aligned_a_it_g3": [],
        "full_ab_it_g1": [],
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

        # 1. V2 raw 4-track scan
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

        # 2. Evo-1 scoring inside V2_Dedup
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
            if not is_prem and eff_def < 2:
                if ma_pos >= 7:
                    tier_a_tf.append(r)
                    buckets["tier_a"].append(r)
                else:
                    rb = dict(r)
                    rb["prio"] = int(r["prio"]) + 8
                    tier_b_tf.append(rb)
                    buckets["tier_b"].append(rb)

        # 3. FSM v4, InTrend, v5, gentle_v4_probe
        v4_it_raw_rows: List[Dict[str, Any]] = []
        tier_c_v1_cand: List[Dict[str, Any]] = []
        tier_c_it_cand: List[Dict[str, Any]] = []
        v4_nonv2_cand: List[Dict[str, Any]] = []
        tier_c_it_bars: Dict[int, np.ndarray] = {1: np.zeros(n, dtype=bool), -1: np.zeros(n, dtype=bool)}

        for sd in (1, -1):
            for tr_s, prio in TIER_C_TRIADS:
                r4 = scan_multi_ma_s_v4_for_side(ctx_reg, sd, triad=tr_s)
                rit = scan_in_trend_s_for_side(ctx_reg, sd, triad=tr_s)
                v5 = scan_multi_ma_s_v5_for_side(ctx_reg, sd, triad=tr_s)
                gp = scan_gentle_v4_for_side(ctx_reg, sd, triad=tr_s)

                m4_t12 = (
                    (r4["state"] == STATE_MS3_S_TURN_CONFIRM)
                    & (r4["coupled_wave_num"] == 1)
                    & ((r4["tier"] == TIER_T1_CORE) | (r4["tier"] == TIER_T2_GOOD))
                )
                mit_t12 = (
                    (rit["state"] == STATE_IT3_CONFIRM)
                    & ((rit["tier"] == TIER_T1_CORE) | (rit["tier"] == TIER_T2_GOOD))
                )
                for jf in np.where(m4_t12 | mit_t12)[0]:
                    jf = int(jf)
                    src_rt = int(v5["source_route"][jf])
                    passed_m1 = bool(int(v5["passed_m1"][jf]) == 1)
                    if src_rt == ROUTE_IN_TREND_IT3 and passed_m1:
                        tier_c_it_bars[sd][jf] = True
                    if jf < min_local_j or jf >= n - 20:
                        continue
                    base_r = _make_fwd_row(
                        sym, tf, jf, sd, mid_local_j, t_sub, h, l, c, atr, prio=prio,
                        extra={
                            "scale": tr_s,
                            "src_rt": src_rt,
                            "tier": int(gp["tier"][jf]) if m4_t12[jf] else int(rit["tier"][jf]),
                            "is_shallow": int(gp["subtype"][jf]) == SUBTYPE_SHALLOW_S if m4_t12[jf] else False,
                            "passed_m1": int(v5["passed_m1"][jf]),
                            "f1": int(gp["f1_dum3_ok"][jf]),
                            "f2": int(gp["f2_rdrop_ok"][jf]),
                            "f3": int(gp["f3_duf_ok"][jf]),
                            "f4": int(gp["f4_dufr_ok"][jf]),
                            "f5": int(gp["f5_u3_ok"][jf]),
                            "passed_g1": int(gp["passed_g1"][jf]),
                            "passed_g2": int(gp["passed_g2"][jf]),
                            "passed_g3": int(gp["passed_g3"][jf]),
                        },
                    )
                    if base_r is None:
                        continue
                    v4_it_raw_rows.append(base_r)

                    if not np.any(v2_raw_bars[sd][max(0, jf - DEDUP_COOLDOWN) : jf + 1]):
                        if passed_m1:
                            tier_c_v1_cand.append(base_r)
                            if src_rt == ROUTE_IN_TREND_IT3:
                                tier_c_it_cand.append(base_r)
                        if m4_t12[jf]:
                            rv4 = dict(base_r)
                            rv4["prio"] = prio + 2
                            v4_nonv2_cand.append(rv4)

        buckets["fsm_v4_it_raw"].extend(_dedup_rows_causal(v4_it_raw_rows, DEDUP_COOLDOWN))
        tier_c_v1_tf = _dedup_rows_causal(tier_c_v1_cand, DEDUP_COOLDOWN)
        tier_c_it_tf = _dedup_rows_causal(tier_c_it_cand, DEDUP_COOLDOWN)
        v4_nonv2_tf = _dedup_rows_causal(v4_nonv2_cand, DEDUP_COOLDOWN)

        buckets["tier_c_it"].extend(tier_c_it_tf)
        buckets["v4_nonv2_all"].extend(v4_nonv2_tf)
        buckets["evo_aligned_ac_v1"].extend(_dedup_rows_causal(tier_a_tf + tier_c_v1_tf, DEDUP_COOLDOWN))
        buckets["evo_full_abc_v1"].extend(_dedup_rows_causal(tier_a_tf + tier_c_v1_tf + tier_b_tf, DEDUP_COOLDOWN))

        buckets["gold_core_a_it"].extend(_dedup_rows_causal(tier_a_tf + tier_c_it_tf, DEDUP_COOLDOWN))
        buckets["full_nov4_ab_it"].extend(_dedup_rows_causal(tier_a_tf + tier_c_it_tf + tier_b_tf, DEDUP_COOLDOWN))

        # Tier_D_v4_G1/G2/G3 (strictly non-V2 and non-Tier_C_IT within +-3b)
        d_g1 = [
            r for r in v4_nonv2_tf
            if r["passed_g1"] == 1 and not np.any(tier_c_it_bars[r["side"]][max(0, r["j_local"] - DEDUP_COOLDOWN) : r["j_local"] + 1])
        ]
        d_g2 = [
            r for r in v4_nonv2_tf
            if r["passed_g2"] == 1 and not np.any(tier_c_it_bars[r["side"]][max(0, r["j_local"] - DEDUP_COOLDOWN) : r["j_local"] + 1])
        ]
        d_g3 = [
            r for r in v4_nonv2_tf
            if r["passed_g3"] == 1 and not np.any(tier_c_it_bars[r["side"]][max(0, r["j_local"] - DEDUP_COOLDOWN) : r["j_local"] + 1])
        ]
        buckets["aligned_a_it_g1"].extend(_dedup_rows_causal(tier_a_tf + tier_c_it_tf + d_g1, DEDUP_COOLDOWN))
        buckets["aligned_a_it_g2"].extend(_dedup_rows_causal(tier_a_tf + tier_c_it_tf + d_g2, DEDUP_COOLDOWN))
        buckets["aligned_a_it_g3"].extend(_dedup_rows_causal(tier_a_tf + tier_c_it_tf + d_g3, DEDUP_COOLDOWN))
        buckets["full_ab_it_g1"].extend(_dedup_rows_causal(tier_a_tf + tier_c_it_tf + d_g1 + tier_b_tf, DEDUP_COOLDOWN))

    return {"total_bars": total_bars, "max_ts": max_ts, "buckets": buckets}


def _run_gate1_checks() -> Dict[str, Any]:
    """Gate-1 check strictly on tianqin samples (`MT4_Look=0` enforced)."""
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
            tf, sdir = entry["tf"], entry["dir"]
            w = entry.get("window_ui", "").split("~")[-1].strip()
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

    seen_pos: set[str] = set()
    pos_entries = []
    for e in multi_pool["positive_samples"] + it_pool.get("positive_samples", []):
        if e["sample_id"] not in seen_pos:
            seen_pos.add(e["sample_id"])
            pos_entries.append(e)

    seen_neg: set[str] = set()
    neg_entries = []
    for e in multi_pool["hard_negatives"] + it_pool.get("hard_negatives", []):
        if e["sample_id"] not in seen_neg:
            seen_neg.add(e["sample_id"])
            neg_entries.append(e)

    tq_pos_total = 0
    recalls = {"gold_a_it": 0, "full_ab_it": 0, "aligned_a_it_g1": 0, "full_ab_it_g1": 0}
    leaks = {"gold_a_it": 0, "full_ab_it": 0, "aligned_a_it_g1": 0, "full_ab_it_g1": 0}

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
        sd = res["sd"]

        ctx_reg = precompute_multi_s_v5_context(o, h, l, c)
        ctx_v2 = eng_v2.precompute_engine_context(o, h, l, c, t_sub, tf_sec=60, shift_p0=True)

        v2_a = False
        v2_b = False
        for sc, tk, _ in V2_PRIORITY:
            for ev in eng_v2.scan_series_dual_track(ctx_v2, scale_key=sc, min_j=0)[tk]:
                if int(ev["side"]) == sd and abs(int(ev["j"]) - jr) <= 4:
                    jv = int(ev["j"])
                    st = score_event_stack_v4(ctx_reg, sd, sc, [jv])
                    dm = int(st["defect_mask"][jv])
                    nd = int(st["n_defects"][jv])
                    mp_cnt = int(st["n_ma_pos"][jv])
                    eff = nd - (1 if (tk == "track2_b5" and (dm & 8) and (dm & 256)) else 0)
                    prem = (sc == "5_10_20") and eval_premature_5_10_20_guard(ctx_reg, sd, jv)
                    if not prem and eff < 2:
                        if mp_cnt >= 7:
                            v2_a = True
                        else:
                            v2_b = True

        it_m1 = False
        v4_g1 = False
        for tr_s in ("10_20_35", "5_10_20"):
            v5 = scan_multi_ma_s_v5_for_side(ctx_reg, sd, triad=tr_s)
            gp = scan_gentle_v4_for_side(ctx_reg, sd, triad=tr_s)
            m_it = (v5["state"] > 0) & (v5["source_route"] == ROUTE_IN_TREND_IT3) & ((v5["tier"] == TIER_T1_CORE) | (v5["tier"] == TIER_T2_GOOD))
            m_g1 = (gp["w1_mask"] == 1) & ((gp["tier"] == TIER_T1_CORE) | (gp["tier"] == TIER_T2_GOOD)) & (gp["passed_g1"] == 1)
            for dj in range(-4, 5):
                kk = jr + dj
                if 0 <= kk < len(sub):
                    if bool(m_it[kk]):
                        it_m1 = True
                    if bool(m_g1[kk]):
                        v4_g1 = True

        recalls["gold_a_it"] += int(v2_a or it_m1)
        recalls["full_ab_it"] += int(v2_a or v2_b or it_m1)
        recalls["aligned_a_it_g1"] += int(v2_a or it_m1 or v4_g1)
        recalls["full_ab_it_g1"] += int(v2_a or v2_b or it_m1 or v4_g1)

    tq_neg_total = 0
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
        sd = res["sd"]
        tfoc = res["triad"] if res["triad"] in ("5_10_20", "10_20_35") else None
        triads_check = (tfoc,) if tfoc else ("10_20_35", "5_10_20")

        ctx_reg = precompute_multi_s_v5_context(o, h, l, c)
        ctx_v2 = eng_v2.precompute_engine_context(o, h, l, c, t_sub, tf_sec=60, shift_p0=True)

        v2_a_l = False
        v2_b_l = False
        for sc in triads_check:
            for tk in ("track1_b4", "track2_b5"):
                for ev in eng_v2.scan_series_dual_track(ctx_v2, scale_key=sc, min_j=0)[tk]:
                    if int(ev["side"]) == sd and abs(int(ev["j"]) - jr) <= 2:
                        jv = int(ev["j"])
                        st = score_event_stack_v4(ctx_reg, sd, sc, [jv])
                        dm = int(st["defect_mask"][jv])
                        nd = int(st["n_defects"][jv])
                        mp_cnt = int(st["n_ma_pos"][jv])
                        eff = nd - (1 if (tk == "track2_b5" and (dm & 8) and (dm & 256)) else 0)
                        prem = (sc == "5_10_20") and eval_premature_5_10_20_guard(ctx_reg, sd, jv)
                        if not prem and eff < 2:
                            if mp_cnt >= 7:
                                v2_a_l = True
                            else:
                                v2_b_l = True

        it_l = False
        g1_l = False
        for tr_s in triads_check:
            v5 = scan_multi_ma_s_v5_for_side(ctx_reg, sd, triad=tr_s)
            gp = scan_gentle_v4_for_side(ctx_reg, sd, triad=tr_s)
            m_it = (v5["state"] > 0) & (v5["source_route"] == ROUTE_IN_TREND_IT3) & ((v5["tier"] == TIER_T1_CORE) | (v5["tier"] == TIER_T2_GOOD))
            m_g1 = (gp["w1_mask"] == 1) & ((gp["tier"] == TIER_T1_CORE) | (gp["tier"] == TIER_T2_GOOD)) & (gp["passed_g1"] == 1)
            for dj in range(-2, 3):
                kk = jr + dj
                if 0 <= kk < len(sub):
                    if bool(m_it[kk]):
                        it_l = True
                    if bool(m_g1[kk]):
                        g1_l = True

        leaks["gold_a_it"] += int(v2_a_l or it_l)
        leaks["full_ab_it"] += int(v2_a_l or v2_b_l or it_l)
        leaks["aligned_a_it_g1"] += int(v2_a_l or it_l or g1_l)
        leaks["full_ab_it_g1"] += int(v2_a_l or v2_b_l or it_l or g1_l)

    return {
        "mt4_skipped": mt4_skipped,
        "tq_pos_total": tq_pos_total,
        "tq_neg_total": tq_neg_total,
        "recalls": recalls,
        "leaks": leaks,
    }


def generate_markdown(result: Dict[str, Any]) -> str:
    lines: List[str] = []
    sha = result["sha12"]
    g1 = result["gate1_samples"]
    s1 = result["section_1_drop_v4"]
    s2 = result["section_2_atomic_xray"]
    s3 = result["section_3_gentle_rules"]
    v = result["verdicts"]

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

    lines.append("# 选项 A：`Gold_Core_A_IT`（丢 `Tier_C_v4`）与 `FSM_v4_NonV2` 7 因子解剖 + `G1/G2/G3` 温和缓起 Gate 1+2 审计（`Design_2025_2026` · `D-78`）\n")
    lines.append(
        f"- **数据范围与隔离**：`15` 天勤主连 × `10` 周期（`3m..2d`），`Design_2025_2026` (`{result['design_start']}..{result['design_end']}`，"
        f"共 `{result['total_design_bars']:,}` 棒 + `200` 棒 warmup)，最大时间戳 `{result['data_cutoff_ts']}`（**`Val_Look=0, MT4_Look=0`**）。"
    )
    lines.append(
        f"- **模块 SHA12**：`v5_ignition={sha['v5_ignition']}`（未动） / `scurve_evolved_v1={sha['scurve_evolved_v1']}`（未动） / "
        f"**`gentle_v4_probe={sha['gentle_v4_probe']}`** / **`scurve_evolved_v2={sha['scurve_evolved_v2']}`**。"
    )
    lines.append(
        f"- **预登记裁判（零事后改参）**：**`H_A1a (Gold_Core_A_IT)`=`{v['H_A1a']}`** ｜ "
        f"**`H_A1b (Full_NoV4_AB_IT)`=`{v['H_A1b']}`** ｜ **`H_A2 (G1温和缓起)`=`{v['H_A2']}`**。\n"
    )
    lines.append(
        f"- **Gate 1 样本召回/防漏（跳过 `{g1['mt4_skipped']}` 条外盘，天勤正 `{g1['tq_pos_total']}` / 硬反 `{g1['tq_neg_total']}`）**："
        f"`recalls={g1['recalls']}`，`leaks={g1['leaks']}`。\n"
    )

    lines.append("## 一、丢弃 `Tier_C_v4` 后纯真金组对照（`Gold_Core_A_IT` & `Full_NoV4_AB_IT`）\n")
    _tbl(hdr, [
        _row("V2_Dedup_Baseline", s1["v2_dedup"]["all"]),
        _row("FSM_v4_IT_5_10_T12_Raw", s1["fsm_v4_it_raw"]["all"]),
        _row("Evo_Aligned_AC_v1 (含Tier_C_v4)", s1["evo_aligned_ac_v1"]["all"]),
        _row("Evo_Full_ABC_v1 (含Tier_C_v4)", s1["evo_full_abc_v1"]["all"]),
        _row("**Tier_A_AlignedCore (单档)**", s1["tier_a"]["all"]),
        _row("**Tier_C_IT (InTrend∩M1 单档)**", s1["tier_c_it"]["all"]),
        _row("Tier_B_EarlyWave1 (单档)", s1["tier_b"]["all"]),
        _row("**Gold_Core_A_IT (A + C_IT)**", s1["gold_core_a_it"]["all"]),
        _row("Gold_Core_A_IT 前半", s1["gold_core_a_it"]["half1"]),
        _row("Gold_Core_A_IT 后半", s1["gold_core_a_it"]["half2"]),
        _row("**Full_NoV4_AB_IT (A + B + C_IT)**", s1["full_nov4_ab_it"]["all"]),
        _row("Full_NoV4_AB_IT 前半", s1["full_nov4_ab_it"]["half1"]),
        _row("Full_NoV4_AB_IT 后半", s1["full_nov4_ab_it"]["half2"]),
        _row("去重(20b) V2_Dedup_Baseline", s1["dedup20"]["v2_dedup"]),
        _row("去重(20b) Evo_Aligned_AC_v1", s1["dedup20"]["evo_aligned_ac_v1"]),
        _row("去重(20b) Gold_Core_A_IT", s1["dedup20"]["gold_core_a_it"]),
        _row("去重(20b) Evo_Full_ABC_v1", s1["dedup20"]["evo_full_abc_v1"]),
        _row("去重(20b) Full_NoV4_AB_IT", s1["dedup20"]["full_nov4_ab_it"]),
    ])

    lines.append("## 二、`FSM_v4_NonV2`（`N={:,}`）7 因子原子解剖（均按同一基线池二分）\n".format(s2["v4_nonv2_all"]["all"]["n"]))
    _tbl(hdr, [
        _row("FSM_v4_NonV2_All (全集)", s2["v4_nonv2_all"]["all"]),
        _row("M1 Pass (passed_m1=1)", s2["factors"]["m1"]["pass"]["all"]),
        _row("M1 Fail (passed_m1=0)", s2["factors"]["m1"]["fail"]["all"]),
        _row("F1 CarrierHold Pass (dum3>=-0.02)", s2["factors"]["f1"]["pass"]["all"]),
        _row("F1 CarrierHold Fail (dum3<-0.02)", s2["factors"]["f1"]["fail"]["all"]),
        _row("F2 RoleLock Pass (rdrop<=0.55)", s2["factors"]["f2"]["pass"]["all"]),
        _row("F2 RoleLock Fail (rdrop>0.55)", s2["factors"]["f2"]["fail"]["all"]),
        _row("F3 DufTurn Pass (duf>=0.25)", s2["factors"]["f3"]["pass"]["all"]),
        _row("F3 DufTurn Fail (duf<0.25)", s2["factors"]["f3"]["fail"]["all"]),
        _row("F4 DufRatio Pass (r>=0.16)", s2["factors"]["f4"]["pass"]["all"]),
        _row("F4 DufRatio Fail (r<0.16)", s2["factors"]["f4"]["fail"]["all"]),
        _row("F5 MA3Lead Pass (u3>=0.15)", s2["factors"]["f5"]["pass"]["all"]),
        _row("F5 MA3Lead Fail (u3<0.15)", s2["factors"]["f5"]["fail"]["all"]),
        _row("Subtype SHALLOW_S", s2["factors"]["subtype"]["pass"]["all"]),
        _row("Subtype DEEP_S", s2["factors"]["subtype"]["fail"]["all"]),
        _row("Tier T1_CORE", s2["factors"]["tier"]["pass"]["all"]),
        _row("Tier T2_GOOD", s2["factors"]["tier"]["fail"]["all"]),
    ])

    lines.append("## 三、`G1 / G2 / G3` 温和缓起筛选（独立对照 + 与 `Gold_Core_A_IT` 拼装）\n")
    _tbl(hdr, [
        _row("**G1_Kept (守载体+非刺穿)**", s3["g1"]["pass"]["all"]),
        _row("G1_Kept 前半", s3["g1"]["pass"]["half1"]),
        _row("G1_Kept 后半", s3["g1"]["pass"]["half2"]),
        _row("G1_Rejected_Spikes", s3["g1"]["fail"]["all"]),
        _row("G1_Rejected 前半", s3["g1"]["fail"]["half1"]),
        _row("G1_Rejected 后半", s3["g1"]["fail"]["half2"]),
        _row("去重(20b) G1_Kept", s3["dedup20_gentle"]["g1_pass"]),
        _row("去重(20b) G1_Rejected", s3["dedup20_gentle"]["g1_fail"]),
        _row("G2_Kept (纯温和窄带)", s3["g2"]["pass"]["all"]),
        _row("G2_Rejected", s3["g2"]["fail"]["all"]),
        _row("G3_Kept (M1守载体补集)", s3["g3"]["pass"]["all"]),
        _row("G3_Rejected", s3["g3"]["fail"]["all"]),
        _row("Aligned_A_IT_G1 (A+C_IT+G1)", s3["combos"]["aligned_a_it_g1"]["all"]),
        _row("Aligned_A_IT_G1 前半", s3["combos"]["aligned_a_it_g1"]["half1"]),
        _row("Aligned_A_IT_G1 后半", s3["combos"]["aligned_a_it_g1"]["half2"]),
        _row("Aligned_A_IT_G2 (A+C_IT+G2)", s3["combos"]["aligned_a_it_g2"]["all"]),
        _row("Aligned_A_IT_G3 (A+C_IT+G3)", s3["combos"]["aligned_a_it_g3"]["all"]),
        _row("Full_AB_IT_G1 (A+B+C_IT+G1)", s3["combos"]["full_ab_it_g1"]["all"]),
        _row("去重(20b) Aligned_A_IT_G1", s3["dedup20_combos"]["aligned_a_it_g1"]),
        _row("去重(20b) Full_AB_IT_G1", s3["dedup20_combos"]["full_ab_it_g1"]),
    ])

    lines.append("## 四、分周期（`3m..2d`）对照：`V2_Baseline` vs `Gold_Core_A_IT` vs `Full_NoV4_AB_IT` vs `Aligned_A_IT_G1`\n")
    tf_rows: List[List[str]] = []
    for tf in TIMEFRAMES:
        btf = result["by_tf"][tf]
        tf_rows.append(_row(f"{tf} V2_Baseline", btf["v2_dedup"]))
        tf_rows.append(_row(f"{tf} Gold_Core_A_IT", btf["gold_core_a_it"]))
        tf_rows.append(_row(f"{tf} Full_NoV4_AB_IT", btf["full_nov4_ab_it"]))
        tf_rows.append(_row(f"{tf} Aligned_A_IT_G1", btf["aligned_a_it_g1"]))
    _tbl(hdr, tf_rows)

    return "\n".join(lines) + "\n"


def main() -> int:
    n_workers = min(8, os.cpu_count() or 4)
    print(f"[gate12_evo_step_a] Running {len(CONTRACTS)} contracts x {len(TIMEFRAMES)} TFs using {n_workers} spawn workers...", flush=True)
    with mp.get_context("spawn").Pool(n_workers) as pool:
        outputs = pool.map(_process_symbol, CONTRACTS)

    total_bars = sum(int(o["total_bars"]) for o in outputs)
    max_ts = max(int(o["max_ts"]) for o in outputs)

    all_buckets: Dict[str, List[Dict[str, Any]]] = {}
    for o in outputs:
        for k, rows in o["buckets"].items():
            all_buckets.setdefault(k, []).extend(rows)

    def _ahl_rows(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
        return {
            "all": _agg(rows),
            "half1": _agg([r for r in rows if r["half"] == 1]),
            "half2": _agg([r for r in rows if r["half"] == 2]),
        }

    def _split_pred(rows: List[Dict[str, Any]], pred) -> Dict[str, Any]:
        p_rows = [r for r in rows if pred(r)]
        f_rows = [r for r in rows if not pred(r)]
        return {"pass": _ahl_rows(p_rows), "fail": _ahl_rows(f_rows)}

    g1 = _run_gate1_checks()

    s1 = {
        k: _ahl_rows(all_buckets.get(k, []))
        for k in ("v2_dedup", "fsm_v4_it_raw", "evo_aligned_ac_v1", "evo_full_abc_v1", "tier_a", "tier_b", "tier_c_it", "gold_core_a_it", "full_nov4_ab_it")
    }
    s1["dedup20"] = {
        k: _agg(_dedup_min_gap(all_buckets.get(k, []), 20))
        for k in ("v2_dedup", "evo_aligned_ac_v1", "gold_core_a_it", "evo_full_abc_v1", "full_nov4_ab_it")
    }

    v4_nv2 = all_buckets.get("v4_nonv2_all", [])
    s2 = {
        "v4_nonv2_all": _ahl_rows(v4_nv2),
        "factors": {
            "m1": _split_pred(v4_nv2, lambda r: r["passed_m1"] == 1),
            "f1": _split_pred(v4_nv2, lambda r: r["f1"] == 1),
            "f2": _split_pred(v4_nv2, lambda r: r["f2"] == 1),
            "f3": _split_pred(v4_nv2, lambda r: r["f3"] == 1),
            "f4": _split_pred(v4_nv2, lambda r: r["f4"] == 1),
            "f5": _split_pred(v4_nv2, lambda r: r["f5"] == 1),
            "subtype": _split_pred(v4_nv2, lambda r: bool(r["is_shallow"])),
            "tier": _split_pred(v4_nv2, lambda r: r["tier"] == TIER_T1_CORE),
        },
    }

    g1_sp = _split_pred(v4_nv2, lambda r: r["passed_g1"] == 1)
    g2_sp = _split_pred(v4_nv2, lambda r: r["passed_g2"] == 1)
    g3_sp = _split_pred(v4_nv2, lambda r: r["passed_g3"] == 1)
    g1_pass_rows = [r for r in v4_nv2 if r["passed_g1"] == 1]
    g1_fail_rows = [r for r in v4_nv2 if r["passed_g1"] == 0]

    s3 = {
        "g1": g1_sp,
        "g2": g2_sp,
        "g3": g3_sp,
        "dedup20_gentle": {
            "g1_pass": _agg(_dedup_min_gap(g1_pass_rows, 20)),
            "g1_fail": _agg(_dedup_min_gap(g1_fail_rows, 20)),
        },
        "combos": {
            k: _ahl_rows(all_buckets.get(k, []))
            for k in ("aligned_a_it_g1", "aligned_a_it_g2", "aligned_a_it_g3", "full_ab_it_g1")
        },
        "dedup20_combos": {
            k: _agg(_dedup_min_gap(all_buckets.get(k, []), 20))
            for k in ("aligned_a_it_g1", "full_ab_it_g1")
        },
    }

    by_tf: Dict[str, Any] = {}
    for tf in TIMEFRAMES:
        by_tf[tf] = {
            k: _agg([r for r in all_buckets.get(k, []) if r["tf"] == tf])
            for k in ("v2_dedup", "gold_core_a_it", "full_nov4_ab_it", "aligned_a_it_g1")
        }

    # Pre-registered verdicts
    gc = s1["gold_core_a_it"]
    fnv = s1["full_nov4_ab_it"]
    h_a1a = (
        gc["all"]["ret20_mean"] > s1["v2_dedup"]["all"]["ret20_mean"]
        and gc["all"]["ret20_mean"] > s1["fsm_v4_it_raw"]["all"]["ret20_mean"]
        and gc["all"]["ret20_mean"] > s1["evo_aligned_ac_v1"]["all"]["ret20_mean"]
        and gc["half1"]["ret20_mean"] > s1["v2_dedup"]["half1"]["ret20_mean"]
        and gc["half1"]["ret20_mean"] > s1["evo_aligned_ac_v1"]["half1"]["ret20_mean"]
        and gc["half2"]["ret20_mean"] > s1["v2_dedup"]["half2"]["ret20_mean"]
        and gc["half2"]["ret20_mean"] > s1["evo_aligned_ac_v1"]["half2"]["ret20_mean"]
        and s1["dedup20"]["gold_core_a_it"]["ret20_mean"] > s1["dedup20"]["v2_dedup"]["ret20_mean"]
        and s1["dedup20"]["gold_core_a_it"]["ret20_mean"] > s1["dedup20"]["evo_aligned_ac_v1"]["ret20_mean"]
    )
    h_a1b = (
        fnv["all"]["ret20_mean"] > s1["v2_dedup"]["all"]["ret20_mean"]
        and fnv["all"]["ret20_mean"] > s1["evo_full_abc_v1"]["all"]["ret20_mean"]
        and fnv["half1"]["ret20_mean"] > s1["v2_dedup"]["half1"]["ret20_mean"]
        and fnv["half2"]["ret20_mean"] > s1["v2_dedup"]["half2"]["ret20_mean"]
        and s1["dedup20"]["full_nov4_ab_it"]["ret20_mean"] > s1["dedup20"]["v2_dedup"]["ret20_mean"]
        and s1["dedup20"]["full_nov4_ab_it"]["ret20_mean"] > s1["dedup20"]["evo_full_abc_v1"]["ret20_mean"]
    )
    h_a2 = (
        g1_sp["pass"]["all"]["ret20_mean"] > s2["v4_nonv2_all"]["all"]["ret20_mean"]
        and g1_sp["pass"]["all"]["ret20_mean"] > g1_sp["fail"]["all"]["ret20_mean"]
        and g1_sp["pass"]["half1"]["ret20_mean"] > g1_sp["fail"]["half1"]["ret20_mean"]
        and g1_sp["pass"]["half2"]["ret20_mean"] > g1_sp["fail"]["half2"]["ret20_mean"]
        and s3["dedup20_gentle"]["g1_pass"]["ret20_mean"] > s3["dedup20_gentle"]["g1_fail"]["ret20_mean"]
    )

    result: Dict[str, Any] = {
        "schema": "gate12_evo_step_a_audit_v1",
        "design_start": DESIGN_START,
        "design_end": DESIGN_END,
        "total_design_bars": total_bars,
        "data_cutoff_ts": max_ts,
        "val_look": 0,
        "mt4_look": 0,
        "sha12": {
            "v5_ignition": _sha12("quant_lib/regimes/multi_ma_s_fsm/v5_ignition_refined.py"),
            "scurve_evolved_v1": _sha12("quant_lib/entries/s_curve/scurve_evolved_v1.py"),
            "gentle_v4_probe": _sha12("quant_lib/regimes/multi_ma_s_fsm/gentle_v4_probe.py"),
            "scurve_evolved_v2": _sha12("quant_lib/entries/s_curve/scurve_evolved_v2.py"),
        },
        "verdicts": {
            "H_A1a": "PASS" if h_a1a else "FAIL",
            "H_A1b": "PASS" if h_a1b else "FAIL",
            "H_A2": "PASS" if h_a2 else "FAIL",
        },
        "gate1_samples": g1,
        "section_1_drop_v4": s1,
        "section_2_atomic_xray": s2,
        "section_3_gentle_rules": s3,
        "by_tf": by_tf,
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
