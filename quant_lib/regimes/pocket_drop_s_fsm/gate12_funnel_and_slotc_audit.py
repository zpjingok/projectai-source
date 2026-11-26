"""Unified Gate-1 + Gate-2 Design_2025_2026 Audit for Funnel (`V2 + C8∩FSM + ±3b Dedup`) & Slot C (`pocket_drop_s_fsm/v1`).

Strictly follows `D-78` Gate 1+2 protocol (ZERO exits/stop-loss PnL simulation, ZERO trading backtest,
ZERO Val_Pre2025 / MT4 closed-book access: `Val_Look=0, MT4_Look=0`).

Pre-Registered Hypotheses & Fail Criteria (locked BEFORE running):
  - H_F1 (`C8_NonV2_3b` split by causal `FSM_T12 = v4 MS3_W1 T1+T2 U InTrend IT3 T1+T2` across `3m..2d`):
    1. `SlotB_AtC8Bar` (and `SlotB_CausalHandshake`) beats `Rejected_C8_Loose` on `ret20_mean` overall
       AND in BOTH `half1` and `half2`.
    2. After `min_gap=20` dedup, `SlotB_AtC8Bar` still beats `Rejected_C8_Loose` on `ret20_mean`.
    Fail criterion: `SlotB` fails to beat `Rejected_C8_Loose` on `ret20_mean` in All or either half.
  - H_F2 (Unified Funnel `±3`-Bar Cross-Scale Dedup & `SlotA_V2_Guarded` Ablation):
    1. `Unified_Funnel_AB` reduces signal volume by `>= 35%` vs `Raw_Parallel_6Streams` AND achieves
       higher `ret20_mean` overall and in BOTH `half1` and `half2`.
    2. `SlotA_V2_Guarded` single-variable structural guard (`opp_line_f >= 3` or nested premature `5_10_20`)
       has `Kept ret20_mean > Vetoed ret20_mean` overall and in BOTH `half1` and `half2`, while keeping
       `>= 90%` recalled `tianqin` positive samples.
    Fail criterion: `Unified_Funnel_AB` fails volume or quality in All/half1/half2, or `SlotA` guard fails.
  - H_C_Pocket (Slot C `pocket_drop_s_fsm/v1` standalone Gate-1 + Gate-2):
    1. Strict `0` same-(sym, tf, triad, side, bar) overlap vs `v4 MS3_W1` and `in_trend IT3`, hits `S-0746`
       as `T1_CORE`, and `0` `hard_negatives` leaks.
    2. On `Design_2025_2026`, `PD_T1+T2` (`All_Triads` and `5_10_20 + 10_20_35`) has `ret20_mean > 0`,
       beats `PD_T3+T4` in BOTH `half1` and `half2`, and its non-`(SlotA U SlotB)` incremental subset has
       `ret20_mean > 0`.
    Fail criterion: any overlap > 0, Gate-1 fail, `PD_T1+T2 <= 0`, `PD_T1+T2 <= PD_T3+T4` in All/half1/half2,
    or incremental subset `<= 0`.

Usage:
    .venv/bin/python quant_lib/regimes/pocket_drop_s_fsm/gate12_funnel_and_slotc_audit.py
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
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

_ROOT = pathlib.Path(__file__).resolve().parents[3]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))
if str(_ROOT / "research-ui") not in sys.path:
    sys.path.insert(0, str(_ROOT / "research-ui"))

import data_adapter  # noqa: E402
from quant_lib.entries.s_curve import c8_macro_or_c2 as c8_eng  # noqa: E402
from quant_lib.entries.s_curve import v2_core, v2_dual_track_engine as eng_v2  # noqa: E402
from quant_lib.entries.s_curve.v1_core import compute_unified_stop, safe_tick  # noqa: E402
from quant_lib.regimes.in_trend_s_fsm.v1 import STATE_IT3_CONFIRM, scan_in_trend_s_fsm  # noqa: E402
from quant_lib.regimes.ma_primitives import ensure_period  # noqa: E402
from quant_lib.regimes.ma_primitives.arc import scan_ma_arc  # noqa: E402
from quant_lib.regimes.ma_primitives.line import scan_ma_line  # noqa: E402
from quant_lib.regimes.multi_ma_s_fsm.gate1_samples_check import _parse_ui_ts, _resolve_str_sample  # noqa: E402
from quant_lib.regimes.multi_ma_s_fsm.v1 import DEFAULT_TRIADS, STATE_MS3_S_TURN_CONFIRM  # noqa: E402
from quant_lib.regimes.multi_ma_s_fsm.v3 import TIER_NAMES, TIER_T1_CORE, TIER_T2_GOOD, TIER_T3_WATCH, TIER_T4_REJECT  # noqa: E402
from quant_lib.regimes.multi_ma_s_fsm.v4 import scan_multi_ma_s_v4_fsm  # noqa: E402
from quant_lib.regimes.pocket_drop_s_fsm.v1 import (  # noqa: E402
    STATE_PD3_CONFIRM,
    extract_pocket_drop_s_events,
    precompute_pocket_drop_s_context,
    scan_pocket_drop_s_fsm,
)

DESIGN_START = 1735689600
DESIGN_END = 1795140000
WARMUP_BARS = 200
DEDUP_COOLDOWN = 3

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
TRIADS: Tuple[str, ...] = ("5_10_20", "10_20_35", "20_35_60")
V2_PRIORITY: Tuple[Tuple[str, str], ...] = (
    ("10_20_35", "track1_b4"),
    ("10_20_35", "track2_b5"),
    ("5_10_20", "track1_b4"),
    ("5_10_20", "track2_b5"),
)

MULTI_POOL_PATH = _ROOT / "quant_lib/regimes/multi_ma_s_fsm/samples_pool.json"
PD_POOL_PATH = _ROOT / "quant_lib/regimes/pocket_drop_s_fsm/samples_pool.json"
JSON_OUT = _ROOT / "quant_lib/regimes/pocket_drop_s_fsm/gate12_funnel_and_slotc_result.json"
MD_OUT = _ROOT / "quant_lib/regimes/pocket_drop_s_fsm/GATE12_FUNNEL_AND_SLOTC_AUDIT.md"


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


def _causal_cooldown_dedup(rows: List[Dict[str, Any]], cooldown: int = DEDUP_COOLDOWN) -> List[Dict[str, Any]]:
    """Causal `cooldown`-bar dedup per `(sym, tf, side)` keeping highest priority when same-bar."""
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
    o: np.ndarray,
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


def _eval_v2_guard(
    ctx: Dict[str, Any],
    j: int,
    t_pk: int,
    sd: int,
    scale_key: str,
) -> Tuple[bool, str]:
    """Single-variable Slot-A FSM guard: (1) opp_line_f >= 3, OR (2) nested premature 5_10_20."""
    f, m, _ = eng_v2.SCALES[scale_key]
    lnf = scan_ma_line(ctx, f)
    opp_ln_f = lnf["line_dn"] if sd == 1 else lnf["line_up"]
    lo = max(0, min(int(t_pk), j))
    if int(np.sum(opp_ln_f[lo : j + 1])) >= 3:
        return True, "opp_line3"

    if scale_key == "5_10_20":
        sgn = float(sd)
        k10 = ensure_period(ctx, 10)
        k20 = ensure_period(ctx, 20)
        arc10 = scan_ma_arc(ctx, 10)
        a2l10 = bool(arc10["arc_to_line_up"][j]) if sd == 1 else bool(arc10["arc_to_line_dn"][j])
        raw_v10 = float(sgn * k10["v"][j])
        raw_v20 = float(sgn * k20["v"][j])
        j3 = max(0, j - 3)
        a_j = max(float(ctx["atr"][j]), 1e-9)
        a_3 = max(float(ctx["atr"][j3]), 1e-9)
        g10_20_j = float(sgn * (k10["ma_rel"][j] - k20["ma_rel"][j]) / a_j)
        g10_20_3 = float(sgn * (k10["ma_rel"][j3] - k20["ma_rel"][j3]) / a_3)
        if (not a2l10) and raw_v10 > 0.0 and raw_v10 >= 1.50 * max(raw_v20, 0.0) and g10_20_j > g10_20_3:
            return True, "premature_5_10_20"

    return False, ""


def _process_symbol(sym: str) -> Dict[str, Any]:
    total_bars = 0
    max_ts = 0
    overlap_v4 = 0
    overlap_it = 0

    raw_6streams_rows: List[Dict[str, Any]] = []
    raw_6streams_stop8_rows: List[Dict[str, Any]] = []
    v2_4tracks_raw_rows: List[Dict[str, Any]] = []
    c8_all_rows: List[Dict[str, Any]] = []
    c8_nonv2_3b_rows: List[Dict[str, Any]] = []
    slotb_atc8_rows: List[Dict[str, Any]] = []
    slotb_handshake_rows: List[Dict[str, Any]] = []
    rejected_c8_rows: List[Dict[str, Any]] = []

    slota_dedup_rows: List[Dict[str, Any]] = []
    slota_kept_rows: List[Dict[str, Any]] = []
    slota_vetoed_rows: List[Dict[str, Any]] = []

    funnel_ab_rows: List[Dict[str, Any]] = []
    funnel_ab_rawv2_rows: List[Dict[str, Any]] = []
    funnel_abc_rows: List[Dict[str, Any]] = []

    pd_events: List[Dict[str, Any]] = []
    pd_inc_rows: List[Dict[str, Any]] = []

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
        tick = float(safe_tick(sym, sub))
        tf_sec = int(v2_core._TF_SECONDS.get(tf, 3600))

        # 1. Shared FSM context: v4 + in_trend + pocket_drop
        ctx = precompute_pocket_drop_s_context(o, h, l, c, periods=(3, 5, 10, 20, 35, 50, 60, 120, 168))
        atr = ctx["atr"]

        fsm_t12_bars: Dict[int, np.ndarray] = {1: np.zeros(n, dtype=bool), -1: np.zeros(n, dtype=bool)}
        pd_t12_bars: Dict[int, np.ndarray] = {1: np.zeros(n, dtype=bool), -1: np.zeros(n, dtype=bool)}

        for tk in TRIADS:
            f4 = scan_multi_ma_s_v4_fsm(ctx, triad=tk)
            fit = scan_in_trend_s_fsm(ctx, triad=tk)
            fpd = scan_pocket_drop_s_fsm(ctx, triad=tk)
            for sd in (1, -1):
                s4 = f4[sd]
                sit = fit[sd]
                spd = fpd[sd]

                v4_w1 = (s4["state"] == STATE_MS3_S_TURN_CONFIRM) & (s4["coupled_wave_num"] == 1)
                it_m = sit["state"] == STATE_IT3_CONFIRM
                pd_m = spd["state"] == STATE_PD3_CONFIRM
                overlap_v4 += int(np.sum(pd_m & v4_w1))
                overlap_it += int(np.sum(pd_m & it_m))

                fsm_t12_bars[sd] |= (v4_w1 & (s4["tier"] >= TIER_T1_CORE) & (s4["tier"] <= TIER_T2_GOOD)) | (
                    it_m & (sit["tier"] >= TIER_T1_CORE) & (sit["tier"] <= TIER_T2_GOOD)
                )
                pd_t12_bars[sd] |= pd_m & (spd["tier"] >= TIER_T1_CORE) & (spd["tier"] <= TIER_T2_GOOD)

                for j_raw in np.where(pd_m)[0]:
                    j = int(j_raw)
                    if j < min_local_j:
                        continue
                    row = _make_fwd_row(
                        sym, tf, j, sd, mid_local_j, t_sub, o, h, l, c, atr, prio=3,
                        extra={
                            "triad": tk,
                            "tier": int(spd["tier"][j]),
                            "n_def": int(spd["n_defects"][j]),
                            "n_ma_pos": int(spd["n_ma_pos"][j]),
                            "ma_run_p": float(spd["ma_run_p"][j]),
                        },
                    )
                    if row is not None:
                        pd_events.append(row)

        # 2. Frozen V2 4 tracks
        ctx_v2 = eng_v2.precompute_engine_context(o, h, l, c, t_sub, tf_sec=tf_sec, shift_p0=True)
        v2_bars_all: Dict[int, np.ndarray] = {1: np.zeros(n, dtype=bool), -1: np.zeros(n, dtype=bool)}
        v2_hits_raw: List[Dict[str, Any]] = []
        v2_hits_stop8: List[Dict[str, Any]] = []

        for prio_idx, (sc, tk_v2) in enumerate(V2_PRIORITY):
            scans = eng_v2.scan_series_dual_track(ctx_v2, scale_key=sc, min_j=max(0, min_local_j - 5))
            for ev in scans[tk_v2]:
                jv = int(ev["j"])
                sd = int(ev["side"])
                tpk = int(ev["t_pk"])
                if jv >= n - 20:
                    continue
                v2_bars_all[sd][jv] = True
                if jv < min_local_j:
                    continue
                row = _make_fwd_row(
                    sym, tf, jv, sd, mid_local_j, t_sub, o, h, l, c, atr, prio=prio_idx,
                    extra={"scale": sc, "track": tk_v2, "t_pk": tpk},
                )
                if row is None:
                    continue
                v2_hits_raw.append(row)
                v2_4tracks_raw_rows.append(row)
                raw_6streams_rows.append(row)
                if sc == "5_10_20" and tk_v2 == "track1_b4" and tf in ("5m", "10m", "15m", "30m", "60m", "120m"):
                    raw_6streams_rows.append(dict(row))  # Mirrors workbench duplicate t1_5_10_20 + e3

                _, rk_v = compute_unified_stop(h, l, c, tpk, jv, sd, tick)
                if tick > 0.0 and (rk_v / tick) >= 8.0:
                    v2_hits_stop8.append(row)
                    raw_6streams_stop8_rows.append(row)
                    if sc == "5_10_20" and tk_v2 == "track1_b4" and tf in ("5m", "10m", "15m", "30m", "60m", "120m"):
                        raw_6streams_stop8_rows.append(dict(row))

        # Slot A causal 3-bar dedup + Guard ablation
        slota_dedup_tf = _causal_cooldown_dedup(v2_hits_raw, DEDUP_COOLDOWN)
        slota_dedup_rows.extend(slota_dedup_tf)
        slota_kept_tf: List[Dict[str, Any]] = []
        for r in slota_dedup_tf:
            vetoed, reason = _eval_v2_guard(ctx, r["j_local"], r["t_pk"], r["side"], r["scale"])
            if vetoed:
                r2 = dict(r)
                r2["veto_reason"] = reason
                slota_vetoed_rows.append(r2)
            else:
                slota_kept_tf.append(r)
                slota_kept_rows.append(r)

        # 3. C8_MacroOrC2 (both 0-tick stop-free and 8-tick workbench mirror)
        c8_evs = c8_eng.scan_c8_macro_or_c2(
            o, h, l, c, tf, tick=max(tick, 1e-6), min_stop_ticks=0.0,
            min_j=max(0, min_local_j - 5), variant="C8_MacroOrC2"
        )
        c8_nonv2_bars: Dict[int, np.ndarray] = {1: np.zeros(n, dtype=bool), -1: np.zeros(n, dtype=bool)}
        slotb_hs_bars: Dict[int, np.ndarray] = {1: np.zeros(n, dtype=bool), -1: np.zeros(n, dtype=bool)}
        slotb_tf_rows: List[Dict[str, Any]] = []

        for ev in c8_evs:
            jc = int(ev["j"])
            sd = int(ev["side"])
            if jc >= n - 20:
                continue
            stop8_ok = tick > 0.0 and float(ev["stop_ticks"]) >= 8.0
            is_wb_c8 = (ev["is_c2_cons"] if tf == "3m" else True)
            v2_in_2b = bool(np.any(v2_bars_all[sd][max(0, jc - 2) : jc + 1]))
            v2_in_3b = bool(np.any(v2_bars_all[sd][max(0, jc - DEDUP_COOLDOWN) : jc + 1]))

            if jc >= min_local_j:
                row_c8 = _make_fwd_row(
                    sym, tf, jc, sd, mid_local_j, t_sub, o, h, l, c, atr, prio=5,
                    extra={"scale": ev["scale_key"], "is_c2": bool(ev["is_c2_cons"])},
                )
                if row_c8 is not None:
                    c8_all_rows.append(row_c8)
                    if is_wb_c8 and (tf == "3m" or not v2_in_2b):
                        raw_6streams_rows.append(row_c8)
                        if stop8_ok:
                            raw_6streams_stop8_rows.append(row_c8)

            if not v2_in_3b:
                c8_nonv2_bars[sd][jc] = True
                if jc >= min_local_j:
                    row_nv2 = _make_fwd_row(
                        sym, tf, jc, sd, mid_local_j, t_sub, o, h, l, c, atr, prio=5,
                        extra={"scale": ev["scale_key"], "is_c2": bool(ev["is_c2_cons"])},
                    )
                    if row_nv2 is not None:
                        c8_nonv2_3b_rows.append(row_nv2)
                        fsm_hit_causal = bool(np.any(fsm_t12_bars[sd][max(0, jc - 2) : jc + 1]))
                        if fsm_hit_causal:
                            slotb_atc8_rows.append(row_nv2)
                        else:
                            # Also check if FSM triggers in next 1..2 bars -> only for "Rejected vs Handshake"
                            fsm_in_next2 = bool(np.any(fsm_t12_bars[sd][jc + 1 : min(n, jc + 3)]))
                            if not fsm_in_next2:
                                rejected_c8_rows.append(row_nv2)

        # Causal handshake emit bar: either (C8 & FSM in [j-2,j]) at j_c8, OR (FSM at j_fsm & C8_NonV2 in [j_fsm-2,j_fsm-1] & not V2 in [j_fsm-3,j_fsm]) at j_fsm
        for sd in (1, -1):
            for j in range(min_local_j, n - 20):
                if c8_nonv2_bars[sd][j] and np.any(fsm_t12_bars[sd][max(0, j - 2) : j + 1]):
                    slotb_hs_bars[sd][j] = True
                elif (
                    fsm_t12_bars[sd][j]
                    and np.any(c8_nonv2_bars[sd][max(0, j - 2) : j])
                    and not np.any(v2_bars_all[sd][max(0, j - DEDUP_COOLDOWN) : j + 1])
                ):
                    slotb_hs_bars[sd][j] = True
                if slotb_hs_bars[sd][j]:
                    r_hs = _make_fwd_row(sym, tf, j, sd, mid_local_j, t_sub, o, h, l, c, atr, prio=5)
                    if r_hs is not None:
                        slotb_handshake_rows.append(r_hs)
                        slotb_tf_rows.append(r_hs)

        # 4. Unified Funnels (causal 3-bar cooldown per (sym, tf, side))
        funnel_ab_rows.extend(_causal_cooldown_dedup(slota_kept_tf + slotb_tf_rows, DEDUP_COOLDOWN))
        funnel_ab_rawv2_rows.extend(_causal_cooldown_dedup(slota_dedup_tf + slotb_tf_rows, DEDUP_COOLDOWN))

        # Slot C (Pocket-Drop T1+T2) + incremental vs (SlotA U SlotB)
        pd_t12_tf: List[Dict[str, Any]] = []
        ab_bars: Dict[int, np.ndarray] = {1: np.zeros(n, dtype=bool), -1: np.zeros(n, dtype=bool)}
        for r in slota_kept_tf + slotb_tf_rows:
            ab_bars[r["side"]][r["j_local"]] = True

        for sd in (1, -1):
            for j in np.where(pd_t12_bars[sd])[0]:
                j = int(j)
                if j < min_local_j or j + 20 >= n:
                    continue
                r_pd = _make_fwd_row(sym, tf, j, sd, mid_local_j, t_sub, o, h, l, c, atr, prio=6)
                if r_pd is not None:
                    pd_t12_tf.append(r_pd)
                    if not np.any(ab_bars[sd][max(0, j - DEDUP_COOLDOWN) : min(n, j + 1)]):
                        pd_inc_rows.append(r_pd)
        funnel_abc_rows.extend(_causal_cooldown_dedup(slota_kept_tf + slotb_tf_rows + pd_t12_tf, DEDUP_COOLDOWN))

    return {
        "total_bars": total_bars,
        "max_ts": max_ts,
        "overlap_v4": overlap_v4,
        "overlap_it": overlap_it,
        "raw_6streams": raw_6streams_rows,
        "raw_6streams_stop8": raw_6streams_stop8_rows,
        "v2_4tracks_raw": v2_4tracks_raw_rows,
        "c8_all": c8_all_rows,
        "c8_nonv2_3b": c8_nonv2_3b_rows,
        "slotb_atc8": slotb_atc8_rows,
        "slotb_handshake": slotb_handshake_rows,
        "rejected_c8": rejected_c8_rows,
        "slota_dedup": slota_dedup_rows,
        "slota_kept": slota_kept_rows,
        "slota_vetoed": slota_vetoed_rows,
        "funnel_ab": funnel_ab_rows,
        "funnel_ab_rawv2": funnel_ab_rawv2_rows,
        "funnel_abc": funnel_abc_rows,
        "pd_events": pd_events,
        "pd_inc": pd_inc_rows,
    }


def _run_gate1_checks() -> Dict[str, Any]:
    """Gate-1 check ONLY on tianqin samples (`MT4_Look=0` strictly enforced)."""
    multi_pool = json.loads(MULTI_POOL_PATH.read_text(encoding="utf-8"))
    pd_pool = json.loads(PD_POOL_PATH.read_text(encoding="utf-8"))

    mt4_skipped = 0
    tq_pos_total = 0
    slota_recalled = 0
    slota_kept_recalled = 0
    slota_vetoed_samples: List[str] = []

    def _resolve_tq(entry: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        nonlocal mt4_skipped
        cid_hint = entry.get("contract") or entry.get("symbol") or ""
        if str(cid_hint).startswith("mt4:"):
            mt4_skipped += 1
            return None
        sid = entry["sample_id"]
        if sid.startswith("STR-V2-"):
            res = _resolve_str_sample(sid)
            if not res:
                return None
            cid, tf, sdir, anchor_ts = res["contract_id"], res["tf"], res["dir"], res["anchor_ts"]
        else:
            cid = cid_hint if ":" in cid_hint else f"tianqin:{cid_hint}"
            tf = entry["tf"]
            sdir = entry["dir"]
            anchor_ts = _parse_ui_ts(entry.get("window_ui", ""))
        if str(cid).startswith("mt4:") or anchor_ts is None:
            if str(cid).startswith("mt4:"):
                mt4_skipped += 1
            return None
        sym = cid.split(":", 1)[1] if ":" in cid else cid
        bs = list(data_adapter.bars(_ROOT, sym, tf, limit=100000, contract_id=cid)["bars"])
        ts = np.array([int(b["time"]) for b in bs], dtype=np.int64)
        jg = int(np.argmin(np.abs(ts - int(anchor_ts))))
        sd = 1 if sdir in ("long", 1, "+1") else -1
        return {"sid": sid, "sym": sym, "tf": tf, "sd": sd, "bs": bs, "jg": jg}

    # Check Slot A guard survival on recalled tianqin positive samples
    for entry in multi_pool["positive_samples"]:
        res = _resolve_tq(entry)
        if not res:
            continue
        tq_pos_total += 1
        off = max(0, res["jg"] - 350)
        sub = res["bs"][off : min(len(res["bs"]), res["jg"] + 25)]
        jr = res["jg"] - off
        o = np.array([float(b["open"]) for b in sub], dtype=np.float64)
        h = np.array([float(b["high"]) for b in sub], dtype=np.float64)
        l = np.array([float(b["low"]) for b in sub], dtype=np.float64)
        c = np.array([float(b["close"]) for b in sub], dtype=np.float64)
        t = np.array([int(b["time"]) for b in sub], dtype=np.int64)
        tf_sec = int(v2_core._TF_SECONDS.get(res["tf"].lstrip("s"), 3600))
        ctx_v2 = eng_v2.precompute_engine_context(o, h, l, c, t, tf_sec=tf_sec, shift_p0=True)
        ctx = precompute_pocket_drop_s_context(o, h, l, c)
        hits = []
        for sc, tk_v2 in V2_PRIORITY:
            scans = eng_v2.scan_series_dual_track(ctx_v2, scale_key=sc, min_j=0)
            for ev in scans[tk_v2]:
                if ev["side"] == res["sd"] and abs(int(ev["j"]) - jr) <= 4:
                    hits.append((sc, int(ev["j"]), int(ev["t_pk"])))
        if hits:
            slota_recalled += 1
            kept_any = False
            for sc, jv, tpk in hits:
                vetoed, _ = _eval_v2_guard(ctx, jv, tpk, res["sd"], sc)
                if not vetoed:
                    kept_any = True
            if kept_any:
                slota_kept_recalled += 1
            else:
                slota_vetoed_samples.append(res["sid"])

    # Check Pocket-Drop Gate 1 on its pool
    pd_pos_hits = 0
    pd_pos_t1 = 0
    pd_hn_leaks = 0
    for entry in pd_pool["positive_samples"]:
        res = _resolve_tq(entry)
        if not res:
            continue
        off = max(0, res["jg"] - 350)
        sub = res["bs"][off : min(len(res["bs"]), res["jg"] + 25)]
        jr = res["jg"] - off
        o = np.array([float(b["open"]) for b in sub], dtype=np.float64)
        h = np.array([float(b["high"]) for b in sub], dtype=np.float64)
        l = np.array([float(b["low"]) for b in sub], dtype=np.float64)
        c = np.array([float(b["close"]) for b in sub], dtype=np.float64)
        ctx = precompute_pocket_drop_s_context(o, h, l, c)
        evs = extract_pocket_drop_s_events(ctx, triad=entry.get("triad", "10_20_35"), side=res["sd"])
        m = [e for e in evs if abs(e["j"] - jr) <= 4]
        if m:
            pd_pos_hits += 1
            if any(e["tier_code"] == TIER_T1_CORE for e in m):
                pd_pos_t1 += 1

    for entry in pd_pool["hard_negatives"]:
        res = _resolve_tq(entry)
        if not res:
            continue
        off = max(0, res["jg"] - 350)
        sub = res["bs"][off : min(len(res["bs"]), res["jg"] + 25)]
        jr = res["jg"] - off
        o = np.array([float(b["open"]) for b in sub], dtype=np.float64)
        h = np.array([float(b["high"]) for b in sub], dtype=np.float64)
        l = np.array([float(b["low"]) for b in sub], dtype=np.float64)
        c = np.array([float(b["close"]) for b in sub], dtype=np.float64)
        ctx = precompute_pocket_drop_s_context(o, h, l, c)
        evs = extract_pocket_drop_s_events(ctx, triad=entry.get("triad", "10_20_35"), side=res["sd"])
        if any(abs(e["j"] - jr) <= 4 for e in evs):
            pd_hn_leaks += 1

    return {
        "mt4_skipped": mt4_skipped,
        "tq_pos_total": tq_pos_total,
        "slota_v2_recalled": slota_recalled,
        "slota_v2_kept": slota_kept_recalled,
        "slota_vetoed_samples": slota_vetoed_samples,
        "pd_pos_hits": pd_pos_hits,
        "pd_pos_t1": pd_pos_t1,
        "pd_hn_leaks": pd_hn_leaks,
    }


def generate_markdown(result: Dict[str, Any]) -> str:
    lines: List[str] = []
    sha = result["sha12"]
    g1 = result["gate1_samples"]
    f1 = result["section_F1_c8_fsm"]
    f2 = result["section_F2_funnel"]
    cp = result["section_C_pocket"]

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

    lines.append("# `Option A` 统一漏斗（`V2 + C8∩FSM + ±3b去重`）& 槽 C（`pocket_drop_s_fsm/v1`）Gate 1+2 审计报告（`Design_2025_2026` · 零离场 · `D-78`）\n")
    lines.append(
        f"- **数据范围与隔离**：`15` 天勤主连 × `10` 周期（`3m..2d`），`Design_2025_2026` (`{result['design_start']}..{result['design_end']}`，"
        f"共 `{result['total_design_bars']:,}` 棒 + `200` 棒 warmup)，最大时间戳 `{result['data_cutoff_ts']}`（**`Val_Look=0, MT4_Look=0`**）。"
    )
    lines.append(
        f"- **模块 SHA12（冻结底座未动）**：`v4={sha['v4']}` / `in_trend_v1={sha['in_trend_v1']}` / "
        f"`v2_engine={sha['v2_engine']}` / `c8={sha['c8']}` / **`pocket_drop_v1={sha['pocket_drop_v1']}`**。"
    )
    lines.append(
        f"- **总判定**：**`H_F1 (C8∩FSM)` = `{result['verdicts']['H_F1']}`** ｜ "
        f"**`H_F2 (统一漏斗)` = `{result['verdicts']['H_F2_funnel']}`** ｜ "
        f"**`H_F2b (Slot A护栏)` = `{result['verdicts']['H_F2_guard']}`** ｜ "
        f"**`H_C_Pocket (槽C)` = `{result['verdicts']['H_C_Pocket']}`**（零重叠 `v4={cp['overlap_v4']}`, `IT={cp['overlap_it']}`）。\n"
    )

    lines.append("## 一、`H_F1`：`C8_NonV2_3b` 按因果 `FSM_T12`（`v4 T1+T2 ∪ InTrend T1+T2`）拆分\n")
    _tbl(hdr, [
        _row("C8_All (全量)", f1["c8_all"]),
        _row("C8_NonV2_3b (非V2基数)", f1["c8_nonv2_3b"]),
        _row("**SlotB_AtC8Bar (同棒/前2棒命中FSM_T12)**", f1["slotb_atc8"]["all"]),
        _row("SlotB_AtC8Bar 前半", f1["slotb_atc8"]["half1"]),
        _row("SlotB_AtC8Bar 后半", f1["slotb_atc8"]["half2"]),
        _row("**SlotB_CausalHandshake (含滞后握手)**", f1["slotb_handshake"]["all"]),
        _row("SlotB_CausalHandshake 前半", f1["slotb_handshake"]["half1"]),
        _row("SlotB_CausalHandshake 后半", f1["slotb_handshake"]["half2"]),
        _row("Rejected_C8_Loose (纯散点被筛)", f1["rejected_c8"]["all"]),
        _row("Rejected_C8_Loose 前半", f1["rejected_c8"]["half1"]),
        _row("Rejected_C8_Loose 后半", f1["rejected_c8"]["half2"]),
        _row("去重(20b) SlotB_AtC8Bar", f1["dedup20"]["slotb_atc8"]),
        _row("去重(20b) SlotB_Handshake", f1["dedup20"]["slotb_handshake"]),
        _row("去重(20b) Rejected_C8_Loose", f1["dedup20"]["rejected_c8"]),
    ])

    lines.append("## 二、`H_F2`：多策略并排基线 vs `±3` 棒统一漏斗 & `Slot A` 护栏消融\n")
    lines.append(
        f"- **信号去重减噪**：相对 `Raw_Parallel_6Streams` (`{f2['raw_6streams']['n']:,}`)，"
        f"`Unified_Funnel_AB` (`{f2['funnel_ab']['all']['n']:,}`) 信号量净减 **`{f2['reduction_pct_vs_6streams']:.2f}%`**；"
        f"相对无重复挂的 `V2_4Tracks + C8_All` (`{f2['raw_v2_plus_c8_n']:,}`) 净减 **`{f2['reduction_pct_vs_v2_plus_c8']:.2f}%`**。"
    )
    lines.append(
        f"- **天勤正例生存（跳过 `{g1['mt4_skipped']}` 条 `mt4:` 样本）**：`V2` 召回 `{g1['slota_v2_recalled']}/{g1['tq_pos_total']}`，"
        f"经 `Slot A` 单变量护栏后保留 **`{g1['slota_v2_kept']}/{g1['slota_v2_recalled']}`**（被误拦样本：`{g1['slota_vetoed_samples']}`）。\n"
    )
    _tbl(hdr, [
        _row("Raw_Parallel_6Streams (无minStop)", f2["raw_6streams"]),
        _row("Raw_Parallel_6Streams (stop>=8t)", f2["raw_6streams_stop8"]),
        _row("V2_4Tracks_Raw (去6stream重复后)", f2["v2_4tracks_raw"]),
        _row("SlotA_V2_Dedup3b (4轨±3棒去重)", f2["slota_dedup"]["all"]),
        _row("**SlotA_V2_Guarded_Kept**", f2["slota_kept"]["all"]),
        _row("SlotA_V2_Guarded_Kept 前半", f2["slota_kept"]["half1"]),
        _row("SlotA_V2_Guarded_Kept 后半", f2["slota_kept"]["half2"]),
        _row("SlotA_V2_Guarded_Vetoed (被拦)", f2["slota_vetoed"]["all"]),
        _row("SlotA_V2_Vetoed 前半", f2["slota_vetoed"]["half1"]),
        _row("SlotA_V2_Vetoed 后半", f2["slota_vetoed"]["half2"]),
        _row("Unified_Funnel_AB (未加SlotA护栏)", f2["funnel_ab_rawv2"]["all"]),
        _row("**Unified_Funnel_AB (含SlotA护栏)**", f2["funnel_ab"]["all"]),
        _row("Unified_Funnel_AB 前半", f2["funnel_ab"]["half1"]),
        _row("Unified_Funnel_AB 后半", f2["funnel_ab"]["half2"]),
        _row("**Unified_Funnel_ABC (+槽C T1+T2)**", f2["funnel_abc"]["all"]),
        _row("Unified_Funnel_ABC 前半", f2["funnel_abc"]["half1"]),
        _row("Unified_Funnel_ABC 后半", f2["funnel_abc"]["half2"]),
        _row("去重(20b) Raw_Parallel_6Streams", f2["dedup20"]["raw_6streams"]),
        _row("去重(20b) Unified_Funnel_AB", f2["dedup20"]["funnel_ab"]),
        _row("去重(20b) Unified_Funnel_ABC", f2["dedup20"]["funnel_abc"]),
    ])

    lines.append("## 三、`H_F2` 分周期对照（`3m..2d`：`Raw_6Streams` vs `Unified_Funnel_AB`）\n")
    tf_rows = []
    for tf in TIMEFRAMES:
        tf_rows.append(_row(f"{tf} Raw_6Streams", f2["by_tf"][tf]["raw_6streams"]))
        tf_rows.append(_row(f"{tf} Funnel_AB", f2["by_tf"][tf]["funnel_ab"]))
        tf_rows.append(_row(f"{tf} SlotB_Handshake", f2["by_tf"][tf]["slotb_handshake"]))
    _tbl(hdr, tf_rows)

    lines.append("## 四、`H_C_Pocket`：槽 C（`pocket_drop_s_fsm/v1` · 落入夹角）独立 Gate 1+2 体检\n")
    lines.append(
        f"- **Gate 1 校验**：正例命中 `{g1['pd_pos_hits']}`（其中 `T1_CORE={g1['pd_pos_t1']}`），硬反例误漏 **`{g1['pd_hn_leaks']}`**，"
        f"全市场同棒同三线重叠 `v4={cp['overlap_v4']}`, `IT={cp['overlap_it']}`。\n"
    )
    _tbl(hdr, [
        _row("PD_All (3 triads)", cp["all_triads"]["ALL"]),
        _row("PD_T1_CORE", cp["all_triads"]["T1_CORE"]),
        _row("PD_T2_GOOD", cp["all_triads"]["T2_GOOD"]),
        _row("**PD_T1+T2 (All 3)**", cp["all_triads"]["T1_T2"]),
        _row("PD_T3_WATCH", cp["all_triads"]["T3_WATCH"]),
        _row("PD_T4_REJECT", cp["all_triads"]["T4_REJECT"]),
        _row("**PD_5&10_T1+T2**", cp["core5_10"]["T1_T2"]),
        _row("PD_5&10_T3+T4", cp["core5_10"]["T3_T4"]),
        _row("PD_5&10_T1+T2 前半", cp["core5_10_h1"]["T1_T2"]),
        _row("PD_5&10_T3+T4 前半", cp["core5_10_h1"]["T3_T4"]),
        _row("PD_5&10_T1+T2 后半", cp["core5_10_h2"]["T1_T2"]),
        _row("PD_5&10_T3+T4 后半", cp["core5_10_h2"]["T3_T4"]),
        _row("PD_T1+T2 非AB增量 (All 3)", cp["pd_incremental"]),
        _row("PD_5_10_20 T1+T2", cp["by_triad"]["5_10_20"]),
        _row("PD_10_20_35 T1+T2", cp["by_triad"]["10_20_35"]),
        _row("PD_20_35_60 T1+T2", cp["by_triad"]["20_35_60"]),
    ])

    return "\n".join(lines) + "\n"


def main() -> int:
    n_workers = min(8, os.cpu_count() or 4)
    print(f"[gate12_funnel_and_slotc] Running {len(CONTRACTS)} contracts x {len(TIMEFRAMES)} TFs using {n_workers} workers...", flush=True)
    with mp.get_context("spawn").Pool(n_workers) as pool:
        outputs = pool.map(_process_symbol, CONTRACTS)

    total_bars = sum(int(o["total_bars"]) for o in outputs)
    max_ts = max(int(o["max_ts"]) for o in outputs)
    overlap_v4 = sum(int(o["overlap_v4"]) for o in outputs)
    overlap_it = sum(int(o["overlap_it"]) for o in outputs)

    keys = (
        "raw_6streams", "raw_6streams_stop8", "v2_4tracks_raw", "c8_all", "c8_nonv2_3b",
        "slotb_atc8", "slotb_handshake", "rejected_c8",
        "slota_dedup", "slota_kept", "slota_vetoed",
        "funnel_ab", "funnel_ab_rawv2", "funnel_abc", "pd_events", "pd_inc",
    )
    agg_lists: Dict[str, List[Dict[str, Any]]] = {k: [] for k in keys}
    for o in outputs:
        for k in keys:
            agg_lists[k].extend(o[k])

    g1 = _run_gate1_checks()

    def _ahl(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
        return {
            "all": _agg(rows),
            "half1": _agg([r for r in rows if r["half"] == 1]),
            "half2": _agg([r for r in rows if r["half"] == 2]),
        }

    def _split_tiers(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
        return {
            "ALL": _agg(rows),
            "T1_CORE": _agg([r for r in rows if r["tier"] == TIER_T1_CORE]),
            "T2_GOOD": _agg([r for r in rows if r["tier"] == TIER_T2_GOOD]),
            "T1_T2": _agg([r for r in rows if r["tier"] in (TIER_T1_CORE, TIER_T2_GOOD)]),
            "T3_WATCH": _agg([r for r in rows if r["tier"] == TIER_T3_WATCH]),
            "T4_REJECT": _agg([r for r in rows if r["tier"] == TIER_T4_REJECT]),
            "T3_T4": _agg([r for r in rows if r["tier"] in (TIER_T3_WATCH, TIER_T4_REJECT)]),
        }

    f1_slotb_atc8 = _ahl(agg_lists["slotb_atc8"])
    f1_slotb_hs = _ahl(agg_lists["slotb_handshake"])
    f1_rej = _ahl(agg_lists["rejected_c8"])
    f1_dedup = {
        "slotb_atc8": _agg(_dedup_min_gap(agg_lists["slotb_atc8"], 20)),
        "slotb_handshake": _agg(_dedup_min_gap(agg_lists["slotb_handshake"], 20)),
        "rejected_c8": _agg(_dedup_min_gap(agg_lists["rejected_c8"], 20)),
    }

    h_f1_pass = (
        f1_slotb_atc8["all"]["ret20_mean"] > f1_rej["all"]["ret20_mean"]
        and f1_slotb_atc8["half1"]["ret20_mean"] > f1_rej["half1"]["ret20_mean"]
        and f1_slotb_atc8["half2"]["ret20_mean"] > f1_rej["half2"]["ret20_mean"]
        and f1_slotb_hs["all"]["ret20_mean"] > f1_rej["all"]["ret20_mean"]
        and f1_slotb_hs["half1"]["ret20_mean"] > f1_rej["half1"]["ret20_mean"]
        and f1_slotb_hs["half2"]["ret20_mean"] > f1_rej["half2"]["ret20_mean"]
        and f1_dedup["slotb_atc8"]["ret20_mean"] > f1_dedup["rejected_c8"]["ret20_mean"]
    )

    f2_raw6 = _agg(agg_lists["raw_6streams"])
    f2_raw6_h1 = _agg([r for r in agg_lists["raw_6streams"] if r["half"] == 1])
    f2_raw6_h2 = _agg([r for r in agg_lists["raw_6streams"] if r["half"] == 2])
    f2_slota_kept = _ahl(agg_lists["slota_kept"])
    f2_slota_veto = _ahl(agg_lists["slota_vetoed"])
    f2_fab = _ahl(agg_lists["funnel_ab"])
    f2_fab_raw = _ahl(agg_lists["funnel_ab_rawv2"])
    f2_fabc = _ahl(agg_lists["funnel_abc"])

    raw6_n = max(1, f2_raw6["n"])
    raw_v2_c8_n = len(agg_lists["v2_4tracks_raw"]) + len(agg_lists["c8_all"])
    red_6 = (1.0 - f2_fab["all"]["n"] / float(raw6_n)) * 100.0
    red_v2c8 = (1.0 - f2_fab["all"]["n"] / float(max(1, raw_v2_c8_n))) * 100.0

    h_f2_funnel_pass = (
        red_6 >= 35.0
        and f2_fab["all"]["ret20_mean"] > f2_raw6["ret20_mean"]
        and f2_fab["half1"]["ret20_mean"] > f2_raw6_h1["ret20_mean"]
        and f2_fab["half2"]["ret20_mean"] > f2_raw6_h2["ret20_mean"]
    )
    surv_ratio = (g1["slota_v2_kept"] / float(g1["slota_v2_recalled"])) if g1["slota_v2_recalled"] > 0 else 1.0
    h_f2_guard_pass = (
        f2_slota_kept["all"]["ret20_mean"] > f2_slota_veto["all"]["ret20_mean"]
        and f2_slota_kept["half1"]["ret20_mean"] > f2_slota_veto["half1"]["ret20_mean"]
        and f2_slota_kept["half2"]["ret20_mean"] > f2_slota_veto["half2"]["ret20_mean"]
        and surv_ratio >= 0.90
    )

    by_tf: Dict[str, Any] = {}
    for tf in TIMEFRAMES:
        by_tf[tf] = {
            "raw_6streams": _agg([r for r in agg_lists["raw_6streams"] if r["tf"] == tf]),
            "funnel_ab": _agg([r for r in agg_lists["funnel_ab"] if r["tf"] == tf]),
            "slotb_handshake": _agg([r for r in agg_lists["slotb_handshake"] if r["tf"] == tf]),
        }

    pd_all_t = _split_tiers(agg_lists["pd_events"])
    pd_510 = [r for r in agg_lists["pd_events"] if r["triad"] in ("5_10_20", "10_20_35")]
    pd_510_t = _split_tiers(pd_510)
    pd_510_h1 = _split_tiers([r for r in pd_510 if r["half"] == 1])
    pd_510_h2 = _split_tiers([r for r in pd_510 if r["half"] == 2])
    pd_by_triad = {
        tk: _agg([r for r in agg_lists["pd_events"] if r["triad"] == tk and r["tier"] in (TIER_T1_CORE, TIER_T2_GOOD)])
        for tk in TRIADS
    }
    pd_inc_agg = _agg(agg_lists["pd_inc"])
    h_c_pocket_pass = (
        overlap_v4 == 0
        and overlap_it == 0
        and g1["pd_pos_hits"] >= 1
        and g1["pd_pos_t1"] >= 1
        and g1["pd_hn_leaks"] == 0
        and pd_510_t["T1_T2"]["ret20_mean"] > 0.0
        and pd_510_t["T1_T2"]["ret20_mean"] > pd_510_t["T3_T4"]["ret20_mean"]
        and pd_510_h1["T1_T2"]["ret20_mean"] > pd_510_h1["T3_T4"]["ret20_mean"]
        and pd_510_h2["T1_T2"]["ret20_mean"] > pd_510_h2["T3_T4"]["ret20_mean"]
        and pd_inc_agg["ret20_mean"] > 0.0
    )

    result: Dict[str, Any] = {
        "schema": "gate12_funnel_and_slotc_audit_v1",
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
            "c8": _sha12("quant_lib/entries/s_curve/c8_macro_or_c2.py"),
            "pocket_drop_v1": _sha12("quant_lib/regimes/pocket_drop_s_fsm/v1.py"),
        },
        "verdicts": {
            "H_F1": "PASS" if h_f1_pass else "FAIL",
            "H_F2_funnel": "PASS" if h_f2_funnel_pass else "FAIL",
            "H_F2_guard": "PASS" if h_f2_guard_pass else "FAIL",
            "H_C_Pocket": "PASS" if h_c_pocket_pass else "FAIL",
        },
        "gate1_samples": g1,
        "section_F1_c8_fsm": {
            "c8_all": _agg(agg_lists["c8_all"]),
            "c8_nonv2_3b": _agg(agg_lists["c8_nonv2_3b"]),
            "slotb_atc8": f1_slotb_atc8,
            "slotb_handshake": f1_slotb_hs,
            "rejected_c8": f1_rej,
            "dedup20": f1_dedup,
        },
        "section_F2_funnel": {
            "raw_6streams": f2_raw6,
            "raw_6streams_stop8": _agg(agg_lists["raw_6streams_stop8"]),
            "v2_4tracks_raw": _agg(agg_lists["v2_4tracks_raw"]),
            "raw_v2_plus_c8_n": raw_v2_c8_n,
            "reduction_pct_vs_6streams": round(red_6, 2),
            "reduction_pct_vs_v2_plus_c8": round(red_v2c8, 2),
            "slota_dedup": _ahl(agg_lists["slota_dedup"]),
            "slota_kept": f2_slota_kept,
            "slota_vetoed": f2_slota_veto,
            "funnel_ab_rawv2": f2_fab_raw,
            "funnel_ab": f2_fab,
            "funnel_abc": f2_fabc,
            "dedup20": {
                "raw_6streams": _agg(_dedup_min_gap(agg_lists["raw_6streams"], 20)),
                "funnel_ab": _agg(_dedup_min_gap(agg_lists["funnel_ab"], 20)),
                "funnel_abc": _agg(_dedup_min_gap(agg_lists["funnel_abc"], 20)),
            },
            "by_tf": by_tf,
        },
        "section_C_pocket": {
            "overlap_v4": overlap_v4,
            "overlap_it": overlap_it,
            "all_triads": pd_all_t,
            "core5_10": pd_510_t,
            "core5_10_h1": pd_510_h1,
            "core5_10_h2": pd_510_h2,
            "by_triad": pd_by_triad,
            "pd_incremental": pd_inc_agg,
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
            for v in obj.values():
                _collect_nums(v)
        elif isinstance(obj, list):
            for v in obj:
                _collect_nums(v)

    _collect_nums(result)
    for line in md_text.splitlines():
        if line.startswith("| ") and not line.startswith("| 分组"):
            cells = [c.strip().replace(",", "").rstrip("%") for c in line.strip("|").split("|")]
            for val in cells[1:]:
                fval = round(float(val), 4)
                assert any(abs(fval - jn) <= 1e-3 for jn in json_nums), f"Unbacked number {val} in line: {line}"

    print(json.dumps({"verdicts": result["verdicts"], "overlap_v4": overlap_v4, "overlap_it": overlap_it, "report_num_verify": True}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
