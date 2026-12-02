"""Run 280: Gate 2 Read-Only Bare-Price Diagnostic for "Profit -> Pullback <= 0R -> Reclaim Prior Peak" Delayed Entry.

Hypothesis (ZPJ 2026-12-02):
  In Run 277, hard BE at 0.8R/1.0R/1.2R saved 344~605 losing trades but shook out 33~67 fat tails.
  Could the initial entry `j0` be too early for those shaken-out trades, such that waiting for:
    `initial_signal -> floating profit >= M1 -> pullback <= 0R (without hitting original SL) -> reclaim prior peak`
  is a superior entry point (either as a standalone delayed-entry route or as a BE+Reclaim re-entry)?

Strict `D-78` Gate 2 compliance:
  - ZERO trading backtest / ZERO exit simulation / ZERO portfolio Cap simulation.
  - `Design_2025_2026 ONLY` (`Val_Look=0, MT4_Look=0`), 15 standard contracts ex-SHFE.au/ag, 8 active TFs.
  - Pure OHLC + pure SMA, ZERO volume/OI, ZERO calendar-time filters (`D-75`).
  - Strictly causal bar-close triggers (`k > j_pb`, zero intra-bar order ambiguity).
  - Zero edits to any frozen `.py` module or `live_monitor/`.
"""
from __future__ import annotations

import concurrent.futures as cf
import json
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / "research-ui") not in sys.path:
    sys.path.insert(0, str(ROOT / "research-ui"))

import data_adapter  # noqa: E402
from quant_lib.entries.inflight_curv_rainbow.inflight_curv_rainbow_v2 import (  # noqa: E402
    ICR_V2_F3_SHIELDED_HIGHWR,
    precompute_inflight_curv_rainbow_v2_context,
    scan_inflight_curv_rainbow_v2_entries,
)
from quant_lib.entries.midtrend_orbit_scurve.orbit2035_lead_reentry_v1 import (  # noqa: E402
    precompute_orbit2035_lead_reentry_context,
    scan_orbit2035_lead_reentry_both_sides,
)
from quant_lib.entries.s_curve.scurve_evo3_v2 import (  # noqa: E402
    EVO3_V2_F3_SHIELDED_HIGHWR,
    precompute_scurve_evo3_v2_context,
    scan_scurve_evo3_v2_entries,
)
from quant_lib.entries.s_curve.v1_core import safe_tick  # noqa: E402
from quant_lib.entries.steep_corridor_sync.steep_corridor_sync_v2 import (  # noqa: E402
    SCS_V2_F3_PRORAIL_HIGHWR,
    precompute_steep_corridor_sync_v2_context,
    scan_steep_corridor_sync_v2_entries,
)
from quant_lib.regimes.box_ma_compression_fsm.box_ma_comp_v1 import precompute_box_ma_comp_context  # noqa: E402
from quant_lib.regimes.ma_primitives import precompute_ma_primitives_context  # noqa: E402
from quant_lib.regimes.seq_arc_cascade_fsm.seq_arc_cascade_v2 import precompute_seq_arc_cascade_v2_context  # noqa: E402
from quant_lib.regimes.trend_youth_vigor_fsm.trend_youth_vigor_v1 import precompute_trend_youth_vigor_context  # noqa: E402
from quant_lib.regimes.window_queue_pinch_fsm.window_queue_pinch_v1 import precompute_window_queue_pinch_context  # noqa: E402
from quant_lib.regimes.window_queue_pinch_fsm.window_queue_pinch_v2 import precompute_window_queue_pinch_v2_context  # noqa: E402
from quant_lib.strategies.highwr_evo3_icr_scs_dualspeed_v1 import (  # noqa: E402
    route_highwr_entries_for_tf,
    tf_shield_params,
)

sys.path.insert(0, str(ROOT / "quant_lib/backtests/2026-12-02_271_zero_magic_diag_ablation_exit_ag_explore"))
import run271_zero_magic_diag_ablation as r271  # noqa: E402

OUT_DIR = Path(__file__).resolve().parent
BIG_TFS = {"60m", "120m", "240m", "1d"}
H2_START_TS = 1767225600  # 2026-01-01T00:00:00Z
WATCH_MAX_BARS = 40

CONFIGS = (
    ("M08_Close100", 0.8, 1.00),  # MFE >= 0.8R -> PB <= 0R -> Close >= 100% of prior peak
    ("M10_Close100", 1.0, 1.00),  # MFE >= 1.0R -> PB <= 0R -> Close >= 100% of prior peak
    ("M10_Close90",  1.0, 0.90),  # MFE >= 1.0R -> PB <= 0R -> Close >= 90% of prior peak ("附近")
    ("M08_Close90",  0.8, 0.90),  # MFE >= 0.8R -> PB <= 0R -> Close >= 90% of prior peak ("附近")
)


def _trace_signal_reclaim(
    h: np.ndarray,
    l: np.ndarray,
    c: np.ndarray,
    atr14: np.ndarray,
    times_c: np.ndarray,
    j0: int,
    side: int,
    sl_p: float,
    risk: float,
    tick: float,
    pure_2t_px: float,
    m1_r: float,
    reclaim_frac: float,
    max_design_idx: int,
) -> Dict[str, Any]:
    """Strictly causal state trace: Initial -> MFE >= m1_r -> PB <= 0R (alive) -> Reclaim."""
    entry_p = float(c[j0])
    n_lim = min(j0 + WATCH_MAX_BARS, max_design_idx - 20)
    if risk <= 0.0 or n_lim <= j0 + 2:
        return {"outcome": "invalid"}

    state = 0  # 0=init, 1=reached_m1, 2=pulled_back_to_0R
    peak_px = entry_p
    target_peak = entry_p
    pb_extreme = entry_p
    j_m1 = -1
    j_pb = -1

    for k in range(j0 + 1, n_lim + 1):
        hk = float(h[k])
        lk = float(l[k])
        ck = float(c[k])
        fav_px = hk if side == 1 else lk
        adv_px = lk if side == 1 else hk

        hit_orig_sl = (adv_px <= sl_p) if side == 1 else (adv_px >= sl_p)
        hit_be_0r = (adv_px <= entry_p) if side == 1 else (adv_px >= entry_p)

        if state == 0:
            # Conservative intra-bar priority: if SL hit on this bar, signal dies before M1
            if hit_orig_sl:
                return {"outcome": "dead_before_m1", "j_end": k}
            if (fav_px > peak_px) if side == 1 else (fav_px < peak_px):
                peak_px = fav_px
            if side * (peak_px - entry_p) / risk >= m1_r:
                state = 1
                j_m1 = k
                # Note: do NOT transition to state 2 on the same bar (avoid intra-bar order ambiguity)
            continue

        if state == 1:
            if hit_orig_sl:
                return {"outcome": "dead_after_m1_straight_sl", "j_end": k, "j_m1": j_m1}
            if hit_be_0r:
                # Reached M1 previously, now pulled back to <= 0R without hitting SL
                state = 2
                j_pb = k
                target_peak = peak_px
                pb_extreme = adv_px
                continue
            if (fav_px > peak_px) if side == 1 else (fav_px < peak_px):
                peak_px = fav_px
            continue

        if state == 2:
            if hit_orig_sl:
                return {"outcome": "pb_dead_no_reclaim", "j_end": k, "j_m1": j_m1, "j_pb": j_pb}
            if (adv_px < pb_extreme) if side == 1 else (adv_px > pb_extreme):
                pb_extreme = adv_px
            # Reclaim check at bar CLOSE (strictly causal, k > j_pb)
            target_level = entry_p + reclaim_frac * (target_peak - entry_p)
            reclaimed = (ck >= target_level) if side == 1 else (ck <= target_level)
            if reclaimed:
                atr_rec = float(atr14[k])
                if not np.isfinite(atr_rec) or atr_rec <= 0.0:
                    return {"outcome": "invalid"}
                if k + 20 > max_design_idx:
                    return {"outcome": "oob_reclaim"}
                entry_rec = ck
                sl_pb = (pb_extreme - tick) if side == 1 else (pb_extreme + tick)
                risk_pb = max(side * (entry_rec - sl_pb), tick)
                risk_orig_now = max(side * (entry_rec - sl_p), tick)

                fwd_h20 = h[k + 1 : k + 21]
                fwd_l20 = l[k + 1 : k + 21]
                ret10_px = side * (float(c[k + 10]) - entry_rec) - pure_2t_px
                ret20_px = side * (float(c[k + 20]) - entry_rec) - pure_2t_px
                if side == 1:
                    mfe20_px = float(np.max(fwd_h20)) - entry_rec
                    mae20_px = entry_rec - float(np.min(fwd_l20))
                    pb_sl_hit = bool(np.min(fwd_l20) <= sl_pb)
                    orig_sl_hit = bool(np.min(fwd_l20) <= sl_p)
                else:
                    mfe20_px = entry_rec - float(np.min(fwd_l20))
                    mae20_px = float(np.max(fwd_h20)) - entry_rec
                    pb_sl_hit = bool(np.max(fwd_h20) >= sl_pb)
                    orig_sl_hit = bool(np.max(fwd_h20) >= sl_p)

                return {
                    "outcome": "reclaimed",
                    "j_rec": k,
                    "ts_rec": int(times_c[k]),
                    "bars_wait": k - j0,
                    "bars_pb_to_rec": k - j_pb,
                    "peak_r_before_pb": float(side * (target_peak - entry_p) / risk),
                    "risk_pb_ratio": float(risk_pb / risk),
                    "risk_orig_ratio": float(risk_orig_now / risk),
                    "ret10_atr_2t": float(ret10_px / atr_rec),
                    "ret20_atr_2t": float(ret20_px / atr_rec),
                    "ret20_r_pb_2t": float(ret20_px / risk_pb),
                    "ret20_r_orig_2t": float(ret20_px / risk_orig_now),
                    "mfe20_atr": float(mfe20_px / atr_rec),
                    "mae20_atr": float(mae20_px / atr_rec),
                    "mfe20_r_pb": float(mfe20_px / risk_pb),
                    "pb_sl_hit_20b": pb_sl_hit,
                    "orig_sl_hit_20b": orig_sl_hit,
                    "big_run_3r_pb": bool((mfe20_px / risk_pb) >= 3.0),
                }

    if state == 1:
        return {"outcome": "direct_no_pb_alive", "j_m1": j_m1}
    if state == 2:
        return {"outcome": "pb_timeout_no_reclaim", "j_m1": j_m1, "j_pb": j_pb}
    return {"outcome": "timeout_before_m1"}


def _eval_symbol(sym: str) -> Dict[str, Any]:
    tick = float(safe_tick(sym))
    cost_info = r271._build_cost_info(sym, tick)
    pure_2t_px = float(cost_info["pure_2t_price"])

    base_rows: Dict[str, List[Dict[str, Any]]] = {"ROUTED_v2": [], "ORBIT2035": []}
    trace_rows: Dict[str, Dict[str, List[Dict[str, Any]]]] = {
        pool: {cfg[0]: [] for cfg in CONFIGS} for pool in ("ROUTED_v2", "ORBIT2035")
    }

    for tf in r271.ACTIVE_8TFS:
        try:
            res = data_adapter.bars(ROOT, sym, tf, limit=1_000_000, contract_id=f"tianqin:{sym}")
            bars = sorted(res["bars"] if isinstance(res, dict) else res, key=lambda b: int(b["time"]))
        except Exception:
            continue
        if len(bars) < r271.WARMUP_BARS + 30:
            continue
        times_c = r271._close_ts_arr(bars, tf)
        in_design = (times_c >= r271.DESIGN_START_TS) & (times_c <= r271.DESIGN_END_TS)
        if not np.any(in_design):
            continue
        max_design_idx = int(np.where(times_c <= r271.DESIGN_END_TS)[0][-1])
        if max_design_idx <= r271.WARMUP_BARS + 25:
            continue

        bars = bars[: max_design_idx + 1]
        times_c = times_c[: max_design_idx + 1]
        o = np.array([float(b["open"]) for b in bars], dtype=np.float64)
        h = np.array([float(b["high"]) for b in bars], dtype=np.float64)
        l = np.array([float(b["low"]) for b in bars], dtype=np.float64)
        c = np.array([float(b["close"]) for b in bars], dtype=np.float64)

        pctx = precompute_ma_primitives_context(o, h, l, c, periods=(3, 5, 10, 20, 35, 50, 60, 120, 168, 300))
        atr14 = pctx["atr"]
        bctx = precompute_box_ma_comp_context(o, h, l, c, shared_prim_ctx=pctx)
        sac2_ctx = precompute_seq_arc_cascade_v2_context(o, h, l, c, shared_prim_ctx=pctx, shared_box_ctx=bctx)
        tyv_ctx = precompute_trend_youth_vigor_context(o, h, l, c, shared_prim_ctx=pctx, shared_box_ctx=bctx)
        wqp1_ctx = precompute_window_queue_pinch_context(o, h, l, c, shared_prim_ctx=pctx)
        wqp2_ctx = precompute_window_queue_pinch_v2_context(
            o, h, l, c, shared_prim_ctx=pctx, shared_box_ctx=bctx, shared_tyv_ctx=tyv_ctx, shared_wqp_v1_ctx=wqp1_ctx
        )

        evo3_ctx = precompute_scurve_evo3_v2_context(
            o, h, l, c, shared_prim_ctx=pctx, shared_box_ctx=bctx, shared_sac_v2_ctx=sac2_ctx, shared_tyv_ctx=tyv_ctx, shared_wqp_v2_ctx=wqp2_ctx
        )
        icr_ctx = precompute_inflight_curv_rainbow_v2_context(
            o, h, l, c, shared_prim_ctx=pctx, shared_box_ctx=bctx, shared_sac_v2_ctx=sac2_ctx, shared_tyv_ctx=tyv_ctx, shared_wqp_v2_ctx=wqp2_ctx
        )
        scs_ctx = precompute_steep_corridor_sync_v2_context(
            o, h, l, c, shared_prim_ctx=pctx, shared_box_ctx=bctx, shared_sac_v2_ctx=sac2_ctx, shared_tyv_ctx=tyv_ctx, shared_wqp_v2_ctx=wqp2_ctx
        )
        min_evo, min_fast, enf_youth, apply_wqp = tf_shield_params(tf)
        evo_f3, icr_f3, scs_f3 = [], [], []
        for sd in (1, -1):
            evo_f3.extend(scan_scurve_evo3_v2_entries(
                evo3_ctx, sd, tick=tick, formulation=EVO3_V2_F3_SHIELDED_HIGHWR,
                min_stop_ticks=min_evo, enforce_youth_cap=enf_youth, apply_wqp_veto=apply_wqp,
            ))
            icr_f3.extend(scan_inflight_curv_rainbow_v2_entries(
                icr_ctx, sd, tick=tick, formulation=ICR_V2_F3_SHIELDED_HIGHWR,
                min_stop_ticks=min_fast, enforce_youth_cap=enf_youth, apply_wqp_veto=apply_wqp,
            ))
            scs_f3.extend(scan_steep_corridor_sync_v2_entries(
                scs_ctx, sd, tick=tick, formulation=SCS_V2_F3_PRORAIL_HIGHWR,
                min_stop_ticks=min_fast, enforce_youth_cap=enf_youth, apply_wqp_veto=apply_wqp,
            ))

        def _in_win(sig_list: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
            return [
                s for s in sig_list
                if r271.WARMUP_BARS <= int(s["j"]) < max_design_idx - 20
                and r271.DESIGN_START_TS <= int(times_c[int(s["j"])]) <= r271.DESIGN_END_TS
            ]

        routed_sigs = _in_win(route_highwr_entries_for_tf(tf, _in_win(evo_f3), icr_f3, scs_f3))

        pools_here = [("ROUTED_v2", routed_sigs)]
        if tf in BIG_TFS:
            orb_ctx = precompute_orbit2035_lead_reentry_context(o, h, l, c)
            orb_sigs = _in_win(scan_orbit2035_lead_reentry_both_sides(orb_ctx, tick=tick))
            pools_here.append(("ORBIT2035", orb_sigs))

        for pool_name, sig_list in pools_here:
            for s in sig_list:
                j0 = int(s["j"])
                sd = int(s["side"])
                sl_p = float(s.get("sl_p", s.get("sl_price")))
                risk = float(s.get("risk", s.get("risk_denom")))
                atr0 = float(atr14[j0])
                if not np.isfinite(atr0) or atr0 <= 0.0 or risk <= 0.0:
                    continue
                entry_p = float(c[j0])
                ret10_px = sd * (float(c[j0 + 10]) - entry_p) - pure_2t_px
                ret20_px = sd * (float(c[j0 + 20]) - entry_p) - pure_2t_px
                fwd_h20 = h[j0 + 1 : j0 + 21]
                fwd_l20 = l[j0 + 1 : j0 + 21]
                if sd == 1:
                    mfe20_px = float(np.max(fwd_h20)) - entry_p
                    mae20_px = entry_p - float(np.min(fwd_l20))
                    orig_sl_hit_20b = bool(np.min(fwd_l20) <= sl_p)
                else:
                    mfe20_px = entry_p - float(np.min(fwd_l20))
                    mae20_px = float(np.max(fwd_h20)) - entry_p
                    orig_sl_hit_20b = bool(np.max(fwd_h20) >= sl_p)

                base_rows[pool_name].append({
                    "sym": sym,
                    "tf": tf,
                    "is_big": tf in BIG_TFS,
                    "side": sd,
                    "j0": j0,
                    "ts": int(times_c[j0]),
                    "ret10_atr_2t": float(ret10_px / atr0),
                    "ret20_atr_2t": float(ret20_px / atr0),
                    "ret20_r_2t": float(ret20_px / risk),
                    "mfe20_atr": float(mfe20_px / atr0),
                    "mae20_atr": float(mae20_px / atr0),
                    "orig_sl_hit_20b": orig_sl_hit_20b,
                    "big_run_3r": bool((mfe20_px / risk) >= 3.0),
                })

                for cfg_name, m1_r, rec_frac in CONFIGS:
                    tr = _trace_signal_reclaim(
                        h, l, c, atr14, times_c, j0, sd, sl_p, risk, tick, pure_2t_px,
                        m1_r=m1_r, reclaim_frac=rec_frac, max_design_idx=max_design_idx,
                    )
                    tr["sym"] = sym
                    tr["tf"] = tf
                    tr["is_big"] = tf in BIG_TFS
                    tr["side"] = sd
                    tr["j0"] = j0
                    tr["ts0"] = int(times_c[j0])
                    trace_rows[pool_name][cfg_name].append(tr)

    return {"sym": sym, "base": base_rows, "traces": trace_rows}


def _dedup20(rows: List[Dict[str, Any]], j_key: str) -> List[Dict[str, Any]]:
    by_key: Dict[Any, List[Dict[str, Any]]] = {}
    for r in rows:
        by_key.setdefault((r["sym"], r["tf"], r["side"]), []).append(r)
    out = []
    for lst in by_key.values():
        lst.sort(key=lambda x: int(x[j_key]))
        last_j = -10**9
        for r in lst:
            j = int(r[j_key])
            if j - last_j >= 20:
                out.append(r)
                last_j = j
    return out


def _summ_base(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    if not rows:
        return {"n": 0}
    r10 = np.array([x["ret10_atr_2t"] for x in rows])
    r20 = np.array([x["ret20_atr_2t"] for x in rows])
    r20_r = np.array([x["ret20_r_2t"] for x in rows])
    h1 = [x["ret20_atr_2t"] for x in rows if x["ts"] < H2_START_TS]
    h2 = [x["ret20_atr_2t"] for x in rows if x["ts"] >= H2_START_TS]
    dd = _dedup20(rows, "j0")
    return {
        "n": len(rows),
        "ret10_atr": round(float(np.mean(r10)), 4),
        "ret20_atr": round(float(np.mean(r20)), 4),
        "ret20_r": round(float(np.mean(r20_r)), 4),
        "wr20_pct": round(float(np.mean(r20 > 0) * 100.0), 2),
        "h1_atr": round(float(np.mean(h1)), 4) if h1 else None,
        "h2_atr": round(float(np.mean(h2)), 4) if h2 else None,
        "dedup20_n": len(dd),
        "dedup20_atr": round(float(np.mean([x["ret20_atr_2t"] for x in dd])), 4) if dd else None,
        "sl_hit_20b_pct": round(float(np.mean([x["orig_sl_hit_20b"] for x in rows]) * 100.0), 2),
        "big_run_3r_pct": round(float(np.mean([x["big_run_3r"] for x in rows]) * 100.0), 2),
    }


def _summ_reclaim(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    counts: Dict[str, int] = {}
    for x in rows:
        oc = x["outcome"]
        counts[oc] = counts.get(oc, 0) + 1
    recs = [x for x in rows if x["outcome"] == "reclaimed"]
    if not recs:
        return {"total_init": len(rows), "funnel": counts, "n_reclaim": 0}
    r10 = np.array([x["ret10_atr_2t"] for x in recs])
    r20 = np.array([x["ret20_atr_2t"] for x in recs])
    r20_pb = np.array([x["ret20_r_pb_2t"] for x in recs])
    r20_orig = np.array([x["ret20_r_orig_2t"] for x in recs])
    h1_a = [x["ret20_atr_2t"] for x in recs if x["ts_rec"] < H2_START_TS]
    h2_a = [x["ret20_atr_2t"] for x in recs if x["ts_rec"] >= H2_START_TS]
    h1_r = [x["ret20_r_pb_2t"] for x in recs if x["ts_rec"] < H2_START_TS]
    h2_r = [x["ret20_r_pb_2t"] for x in recs if x["ts_rec"] >= H2_START_TS]
    dd = _dedup20(recs, "j_rec")
    return {
        "total_init": len(rows),
        "funnel": counts,
        "n_reclaim": len(recs),
        "reclaim_rate_of_init_pct": round(len(recs) / max(len(rows), 1) * 100.0, 2),
        "pb_total": counts.get("reclaimed", 0) + counts.get("pb_dead_no_reclaim", 0) + counts.get("pb_timeout_no_reclaim", 0),
        "ret10_atr": round(float(np.mean(r10)), 4),
        "ret20_atr": round(float(np.mean(r20)), 4),
        "ret20_r_pb": round(float(np.mean(r20_pb)), 4),
        "ret20_r_orig": round(float(np.mean(r20_orig)), 4),
        "wr20_pct": round(float(np.mean(r20 > 0) * 100.0), 2),
        "h1_atr": round(float(np.mean(h1_a)), 4) if h1_a else None,
        "h2_atr": round(float(np.mean(h2_a)), 4) if h2_a else None,
        "h1_r_pb": round(float(np.mean(h1_r)), 4) if h1_r else None,
        "h2_r_pb": round(float(np.mean(h2_r)), 4) if h2_r else None,
        "dedup20_n": len(dd),
        "dedup20_atr": round(float(np.mean([x["ret20_atr_2t"] for x in dd])), 4) if dd else None,
        "dedup20_r_pb": round(float(np.mean([x["ret20_r_pb_2t"] for x in dd])), 4) if dd else None,
        "pb_sl_hit_20b_pct": round(float(np.mean([x["pb_sl_hit_20b"] for x in recs]) * 100.0), 2),
        "orig_sl_hit_20b_pct": round(float(np.mean([x["orig_sl_hit_20b"] for x in recs]) * 100.0), 2),
        "big_run_3r_pb_pct": round(float(np.mean([x["big_run_3r_pb"] for x in recs]) * 100.0), 2),
        "med_risk_pb_ratio": round(float(np.median([x["risk_pb_ratio"] for x in recs])), 3),
        "med_risk_orig_ratio": round(float(np.median([x["risk_orig_ratio"] for x in recs])), 3),
        "med_bars_wait": round(float(np.median([x["bars_wait"] for x in recs])), 1),
    }


def main() -> None:
    t0 = time.time()
    all_base: Dict[str, List[Dict[str, Any]]] = {"ROUTED_v2": [], "ORBIT2035": []}
    all_traces: Dict[str, Dict[str, List[Dict[str, Any]]]] = {
        pool: {cfg[0]: [] for cfg in CONFIGS} for pool in ("ROUTED_v2", "ORBIT2035")
    }

    with cf.ProcessPoolExecutor(max_workers=8) as ex:
        for res in ex.map(_eval_symbol, r271.CONTRACTS_15):
            for pool in ("ROUTED_v2", "ORBIT2035"):
                all_base[pool].extend(res["base"][pool])
                for cfg_name, _, _ in CONFIGS:
                    all_traces[pool][cfg_name].extend(res["traces"][pool][cfg_name])

    summary: Dict[str, Any] = {"meta": {"elapsed_s": round(time.time() - t0, 2), "watch_max_bars": WATCH_MAX_BARS}}
    for pool in ("ROUTED_v2", "ORBIT2035"):
        b_all = all_base[pool]
        b_short = [x for x in b_all if not x["is_big"]]
        b_big = [x for x in b_all if x["is_big"]]
        pool_out: Dict[str, Any] = {
            "base": {
                "All": _summ_base(b_all),
                "Short_3m_30m": _summ_base(b_short),
                "Big_60m_1d": _summ_base(b_big),
            },
            "configs": {},
        }
        for cfg_name, _, _ in CONFIGS:
            t_all = all_traces[pool][cfg_name]
            t_short = [x for x in t_all if not x["is_big"]]
            t_big = [x for x in t_all if x["is_big"]]
            pool_out["configs"][cfg_name] = {
                "All": _summ_reclaim(t_all),
                "Short_3m_30m": _summ_reclaim(t_short),
                "Big_60m_1d": _summ_reclaim(t_big),
            }
        summary[pool] = pool_out

    out_path = OUT_DIR / "run280_reclaim_peak_gate2.json"
    out_path.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"DONE in {summary['meta']['elapsed_s']}s -> {out_path}")
    for pool in ("ROUTED_v2", "ORBIT2035"):
        b = summary[pool]["base"]["All"]
        print(f"\n=== {pool} BASE All (n={b['n']}) ===")
        print(f"  ret20_atr={b['ret20_atr']:+.4f} (H1={b['h1_atr']} / H2={b['h2_atr']}) ret20_r={b['ret20_r']:+.4f} WR20={b['wr20_pct']}% SL20={b['sl_hit_20b_pct']}% 3R={b['big_run_3r_pct']}%")
        for cfg_name, _, _ in CONFIGS:
            for scope in ("All", "Short_3m_30m", "Big_60m_1d"):
                d = summary[pool]["configs"][cfg_name][scope]
                if d.get("n_reclaim", 0) == 0:
                    continue
                print(
                    f"  {cfg_name:14s} [{scope:12s}] n={d['n_reclaim']:4d} ({d['reclaim_rate_of_init_pct']:4.1f}%) "
                    f"ret20_atr={d['ret20_atr']:+.4f} (H1={d['h1_atr']} / H2={d['h2_atr']}) "
                    f"ret20_r_pb={d['ret20_r_pb']:+.4f} (H1={d['h1_r_pb']} / H2={d['h2_r_pb']}) "
                    f"dd20_atr={d['dedup20_atr']} pbSL={d['pb_sl_hit_20b_pct']}% 3R={d['big_run_3r_pb_pct']}% R_pb/R0={d['med_risk_pb_ratio']}"
                )


if __name__ == "__main__":
    main()
