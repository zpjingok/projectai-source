"""Run 278: Single-Variable Exit Ablation on `X0_StepBE` (`ROUTED_v2` & `Orbit2035`).

Tests the path-microscope hypothesis distilled in Run 277 Part A:
  - In formal shadow forward, "closing below MA5 within 3 bars of hitting +1.0R" separated
    Giveback-to-SL trades from FatTail (>=4R) trades by 2.5x..6.3x (70.5% vs 11.1% in StepBE).
  - Can a conditional `MFE >= 1.0R + Close < MA5` tightening rule (operating ONLY in the
    `1.0R <= MFE < 2.0R` gap before X0's native 2.0R BE) cut `-1R` givebacks while preserving
    `>= 95%` of Bucket_D fat tails and beating both `B0_X0_Base` and unconditional `Ctrl_HardBE_10R`?

Variants (strictly causal, pure OHLC + pure SMA, ZERO calendar-time filters `D-75`):
  - `B0_X0_Base`: Exact mirror of frozen `X0_STEPBE_BASE` (P0 asserted 0.0000R parity).
  - `E1_M1R_MA5_ToBE`: If `best_fav >= 1.0R` (and `< 2.0R`) & close breaks MA5 -> move SL to `entry_p`
    (if close <= entry_p already, exit at close; else hold with BE stop).
  - `E2_M1R_MA5_CloseNow`: If `best_fav >= 1.0R` (and `< 2.0R`) & close breaks MA5 -> exit at close.
  - `E3_M1R_MA5_BarLowSL`: If `best_fav >= 1.0R` (and `< 2.0R`) & close breaks MA5 -> ratchet SL to
    `max(sl_p, lm - tick)` (keep breathing room for reversal bar).
  - `E4_M1R_MA5_Tight025R`: If `best_fav >= 1.0R` (and `< 2.0R`) & close breaks MA5 -> tighten SL to
    `max(sl_p, entry_p - 0.25 * risk)` (cut max loss by 75% while allowing shallow entry-zone retest).
  - `E5_M1R_MA5_Within3B_ToBE`: Same as E1, but ONLY if close breaks MA5 within `<= 3` bars after
    first touching `1.0R` (immediate stall after spike).
  - `Ctrl_HardBE_10R`: Unconditional hard BE (`sl_p = max(sl_p, entry_p)`) as soon as `best_fav >= 1.0R`.

Scope: `Design_2025_2026 ONLY` (`Val_Look=0, MT4_Look=0`), 15 standard contracts ex-au/ag, `D-57` primary metric.
Zero edits to any frozen `.py` module or `live_monitor/`.
"""
from __future__ import annotations

import concurrent.futures as cf
import datetime as dt
import json
import math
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
from quant_lib.exits.dualspeed_rail_fast_exit.dualspeed_rail_fast_exit_v3 import (  # noqa: E402
    X0_STEPBE_BASE,
    precompute_dualspeed_exit_v3_context,
    simulate_dualspeed_exit_v3_causal,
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

VARIANTS = (
    "B0_X0_Base",
    "E1_M1R_MA5_ToBE",
    "E2_M1R_MA5_CloseNow",
    "E3_M1R_MA5_BarLowSL",
    "E4_M1R_MA5_Tight025R",
    "E5_M1R_MA5_Within3B_ToBE",
    "Ctrl_HardBE_10R",
)


def _sma(arr: np.ndarray, w: int) -> np.ndarray:
    out = np.full(len(arr), np.nan, dtype=np.float64)
    if len(arr) >= w:
        cs = np.cumsum(np.insert(arr.astype(np.float64), 0, 0.0))
        out[w - 1 :] = (cs[w:] - cs[:-w]) / float(w)
    return out


def simulate_x0_ma5_variant(
    ectx: Dict[str, Any],
    ma5_m: np.ndarray,
    j_entry: int,
    max_idx: int,
    side: int,
    sl_price: float,
    risk_denom: float,
    cost_info: Dict[str, float],
    times_c: np.ndarray,
    variant: str,
) -> Dict[str, Any]:
    """Exact mirror of `scurve_tier_routed_exit/v1.py` `StepBE_No48` + single-variable MA5 hook."""
    tick = float(cost_info["tick"])
    r_denom = max(float(risk_denom), tick)
    p0 = float(ectx["p0"])

    o_arr: np.ndarray = ectx["o0_m"]
    h_arr: np.ndarray = ectx["h0_m"]
    l_arr: np.ndarray = ectx["l0_m"]
    c_arr: np.ndarray = ectx["c0_m"]
    atr_eff: np.ndarray = ectx["atr_eff"]

    atr_j = float(atr_eff[j_entry]) if np.isfinite(atr_eff[j_entry]) and atr_eff[j_entry] > 0.0 else tick
    sl_p = (float(sl_price) - p0) if side == 1 else (p0 - float(sl_price))
    entry_p = float(c_arr[j_entry])
    be_net = entry_p + max(0.15 * r_denom, 2.0 * tick)

    best_fav = 0.0
    final_p = entry_p
    final_i = j_entry
    be_i: Optional[int] = None
    reason = "end_horizon"
    first_1r_i: Optional[int] = None
    end_lim = min(j_entry + 9999, max_idx)

    for cur_i in range(j_entry + 1, end_lim + 1):
        om = float(o_arr[cur_i])
        hm = float(h_arr[cur_i])
        lm = float(l_arr[cur_i])
        cm = float(c_arr[cur_i])
        at_cur = float(atr_eff[cur_i]) if np.isfinite(atr_eff[cur_i]) and atr_eff[cur_i] > 0.0 else atr_j

        if om <= sl_p:
            final_p, final_i, reason = om, cur_i, "sl_gap"
            break
        if lm <= sl_p:
            final_p, final_i, reason = sl_p, cur_i, "sl_normal"
            break

        fav = hm - entry_p
        if fav > best_fav:
            best_fav = fav
        if first_1r_i is None and best_fav >= 1.0 * r_denom:
            first_1r_i = cur_i
        final_p, final_i = cm, cur_i

        # Native X0 StepBE rules (exact parity with scurve_tier_routed_exit/v1.py)
        if best_fav >= 2.0 * r_denom:
            if be_net > sl_p:
                sl_p = be_net
                if be_i is None:
                    be_i = cur_i
        elif best_fav >= 1.4 * r_denom:
            cand_half = entry_p - 0.35 * r_denom
            if cand_half > sl_p:
                sl_p = cand_half

        if best_fav >= 3.0 * r_denom:
            cand_sl = (entry_p + best_fav) - 3.0 * at_cur
            if cand_sl > sl_p:
                sl_p = cand_sl
                if be_i is None and sl_p >= entry_p:
                    be_i = cur_i

        # Single-variable hook ONLY in `1.0R <= best_fav < 2.0R` gap
        if variant != "B0_X0_Base" and (1.0 * r_denom <= best_fav < 2.0 * r_denom):
            if variant == "Ctrl_HardBE_10R":
                if entry_p > sl_p:
                    sl_p = entry_p
                    if be_i is None:
                        be_i = cur_i
            else:
                m5_cur = float(ma5_m[cur_i])
                ma5_broken = np.isfinite(m5_cur) and (cm < m5_cur)
                if variant == "E5_M1R_MA5_Within3B_ToBE":
                    ma5_broken = ma5_broken and (first_1r_i is not None) and ((cur_i - first_1r_i) <= 3)

                if ma5_broken:
                    if variant == "E2_M1R_MA5_CloseNow":
                        final_p, final_i, reason = cm, cur_i, "m1r_ma5_close"
                        break
                    elif variant in ("E1_M1R_MA5_ToBE", "E5_M1R_MA5_Within3B_ToBE"):
                        if cm <= entry_p:
                            final_p, final_i, reason = cm, cur_i, "m1r_ma5_be_close"
                            break
                        if entry_p > sl_p:
                            sl_p = entry_p
                            if be_i is None:
                                be_i = cur_i
                    elif variant == "E3_M1R_MA5_BarLowSL":
                        cand_low = lm - tick
                        if cand_low > sl_p:
                            sl_p = cand_low
                            if be_i is None and sl_p >= entry_p:
                                be_i = cur_i
                    elif variant == "E4_M1R_MA5_Tight025R":
                        cand_t = entry_p - 0.25 * r_denom
                        if cand_t > sl_p:
                            sl_p = cand_t

    gross_r = (final_p - entry_p) / r_denom
    c_1t_r = float(cost_info["pure_1t_price"]) / r_denom
    c_2t_r = float(cost_info["pure_2t_price"]) / r_denom
    d_e = dt.datetime.fromtimestamp(int(times_c[j_entry]), tz=dt.timezone.utc).date()
    d_x = dt.datetime.fromtimestamp(int(times_c[final_i]), tz=dt.timezone.utc).date()
    c_d57_r = float(cost_info["d57_price"] if d_e == d_x else cost_info["d57_on_price"]) / r_denom
    net_1t_r = gross_r - c_1t_r
    net_2t_r = gross_r - c_2t_r
    net_d57_r = gross_r - c_d57_r

    return {
        "exit_idx": int(final_i),
        "exit_close_ts": int(times_c[final_i]),
        "breakeven_close_ts": int(times_c[be_i]) if be_i is not None else None,
        "bars_held": int(final_i - j_entry),
        "mfe_r": float(best_fav / r_denom),
        "net_1t_r": float(net_1t_r),
        "net_d57_r": float(net_d57_r),
        "net_2t_r": float(net_2t_r),
        "exit_reason": reason,
    }


def _eval_symbol(sym: str) -> Dict[str, Any]:
    tick = float(safe_tick(sym))
    cost_info = r271._build_cost_info(sym, tick)
    out: Dict[str, Dict[str, List[Dict[str, Any]]]] = {
        "ROUTED": {v: [] for v in VARIANTS},
        "ORBIT2035": {v: [] for v in VARIANTS},
    }
    max_parity_diff = 0.0
    parity_checked = 0

    for tf in r271.ACTIVE_8TFS:
        try:
            res = data_adapter.bars(ROOT, sym, tf, limit=1_000_000, contract_id=f"tianqin:{sym}")
            bars = sorted(res["bars"] if isinstance(res, dict) else res, key=lambda b: int(b["time"]))
        except Exception:
            continue
        if len(bars) < r271.WARMUP_BARS + 20:
            continue
        times_c = r271._close_ts_arr(bars, tf)
        in_design = (times_c >= r271.DESIGN_START_TS) & (times_c <= r271.DESIGN_END_TS)
        if not np.any(in_design):
            continue
        max_design_idx = int(np.where(times_c <= r271.DESIGN_END_TS)[0][-1])
        if max_design_idx <= r271.WARMUP_BARS + 5:
            continue

        bars = bars[: max_design_idx + 1]
        times_c = times_c[: max_design_idx + 1]
        o = np.array([float(b["open"]) for b in bars], dtype=np.float64)
        h = np.array([float(b["high"]) for b in bars], dtype=np.float64)
        l = np.array([float(b["low"]) for b in bars], dtype=np.float64)
        c = np.array([float(b["close"]) for b in bars], dtype=np.float64)

        pctx = precompute_ma_primitives_context(o, h, l, c, periods=(3, 5, 10, 20, 35, 50, 60, 120, 168, 300))
        bctx = precompute_box_ma_comp_context(o, h, l, c, shared_prim_ctx=pctx)
        sac2_ctx = precompute_seq_arc_cascade_v2_context(o, h, l, c, shared_prim_ctx=pctx, shared_box_ctx=bctx)
        tyv_ctx = precompute_trend_youth_vigor_context(o, h, l, c, shared_prim_ctx=pctx, shared_box_ctx=bctx)
        wqp1_ctx = precompute_window_queue_pinch_context(o, h, l, c, shared_prim_ctx=pctx)
        wqp2_ctx = precompute_window_queue_pinch_v2_context(
            o, h, l, c, shared_prim_ctx=pctx, shared_box_ctx=bctx, shared_tyv_ctx=tyv_ctx, shared_wqp_v1_ctx=wqp1_ctx
        )
        ds_ctx = precompute_dualspeed_exit_v3_context(
            o, h, l, c, shared_prim_ctx=pctx, shared_box_ctx=bctx, shared_sac_v2_ctx=sac2_ctx, shared_wqp_v1_ctx=wqp1_ctx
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

        # Precompute mirrored MA5 on ectx["c0_m"] for each side (exact drift-free p0 space)
        stre_by_side = ds_ctx["ox2_ctx"]["v1_ctx"]["stre_by_side"]
        ma5_by_side = {
            1: _sma(stre_by_side[1]["c0_m"], 5),
            -1: _sma(stre_by_side[-1]["c0_m"], 5),
        }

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
                if r271.WARMUP_BARS <= int(s["j"]) < max_design_idx
                and r271.DESIGN_START_TS <= int(times_c[int(s["j"])]) <= r271.DESIGN_END_TS
            ]

        routed_sigs = _in_win(route_highwr_entries_for_tf(tf, _in_win(evo_f3), icr_f3, scs_f3))

        def _run_sigs(sigs: List[Dict[str, Any]], track_key: str, default_src: str) -> None:
            nonlocal max_parity_diff, parity_checked
            for s in sigs:
                j = int(s["j"])
                sd = int(s["side"])
                sl_p = float(s.get("sl_p", s.get("sl_price")))
                rk = float(s.get("risk", s.get("risk_denom")))
                sf = int(s.get("scale_f", 10))
                sm = int(s.get("scale_m", 20))
                src = str(s.get("source_entry", s.get("src", default_src)))
                rk_src = 0 if "EVO3" in src else (1 if "ICR" in src else (2 if "SCS" in src else 0))

                # Spot-check exact parity against frozen X0_STEPBE_BASE on first 20 trades per series
                if parity_checked < 200:
                    ref = simulate_dualspeed_exit_v3_causal(
                        ds_ctx, j, max_design_idx, sd, sl_p, rk, cost_info, times_c,
                        policy=X0_STEPBE_BASE, scale_f=sf, scale_m=sm,
                    )
                    b0 = simulate_x0_ma5_variant(
                        stre_by_side[sd], ma5_by_side[sd], j, max_design_idx, sd, sl_p, rk, cost_info, times_c, "B0_X0_Base"
                    )
                    diff = max(abs(ref["net_d57_r"] - b0["net_d57_r"]), abs(ref["net_2t_r"] - b0["net_2t_r"]))
                    if diff > max_parity_diff:
                        max_parity_diff = diff
                    parity_checked += 1

                for vn in VARIANTS:
                    sr = simulate_x0_ma5_variant(
                        stre_by_side[sd], ma5_by_side[sd], j, max_design_idx, sd, sl_p, rk, cost_info, times_c, vn
                    )
                    out[track_key][vn].append({
                        "sym": sym,
                        "tf": tf,
                        "tf_prio": r271.TF_PRIO[tf],
                        "j": j,
                        "side": sd,
                        "src": src,
                        "src_rank": rk_src,
                        "entry_close_ts": int(times_c[j]),
                        "exit_idx": int(sr["exit_idx"]),
                        "exit_close_ts": int(sr["exit_close_ts"]),
                        "breakeven_close_ts": sr["breakeven_close_ts"],
                        "bars_held": int(sr["bars_held"]),
                        "risk": rk,
                        "net_1t_r": float(sr["net_1t_r"]),
                        "net_d57_r": float(sr["net_d57_r"]),
                        "net_2t_r": float(sr["net_2t_r"]),
                        "mfe_r": float(sr["mfe_r"]),
                        "exit_reason": sr["exit_reason"],
                    })

        _run_sigs(routed_sigs, "ROUTED", "EVO3")
        if tf in BIG_TFS:
            orb_ctx = precompute_orbit2035_lead_reentry_context(o, h, l, c)
            orb_sigs = _in_win(scan_orbit2035_lead_reentry_both_sides(orb_ctx, tick=tick))
            _run_sigs(orb_sigs, "ORBIT2035", "ORBIT2035")

    return {"out": out, "max_parity_diff": max_parity_diff, "parity_checked": parity_checked}


def _eval_track(vmap: Dict[str, List[Dict[str, Any]]], cap_limit: int) -> Dict[str, Any]:
    b0_tr = vmap["B0_X0_Base"]
    n = len(b0_tr)
    # Identify B0 Bucket_D fat-tail indices (by trade index, exact paired comparison!)
    top_k = max(1, math.ceil(0.05 * n))
    order = sorted(range(n), key=lambda i: b0_tr[i]["net_d57_r"], reverse=True)
    top_set = set(order[:top_k])
    b0_ft_idx = [i for i in range(n) if (b0_tr[i]["net_d57_r"] >= 4.0) or (i in top_set and b0_tr[i]["net_d57_r"] > 0.30)]
    b0_ft_r = sum(b0_tr[i]["net_d57_r"] for i in b0_ft_idx)

    b0_cap = r271._eval_full_suite(b0_tr, cap_limit=cap_limit)["cap"]
    b0_raw_d57 = sum(t["net_d57_r"] for t in b0_tr)
    b0_raw_h1 = sum(t["net_d57_r"] for t in b0_tr if t["entry_close_ts"] < H2_START_TS)
    b0_raw_h2 = sum(t["net_d57_r"] for t in b0_tr if t["entry_close_ts"] >= H2_START_TS)

    rows: Dict[str, Any] = {}
    for vn in VARIANTS:
        trs = vmap[vn]
        cap = r271._eval_full_suite(trs, cap_limit=cap_limit)["cap"]
        raw_d57 = sum(t["net_d57_r"] for t in trs)
        raw_2t = sum(t["net_2t_r"] for t in trs)
        raw_h1 = sum(t["net_d57_r"] for t in trs if t["entry_close_ts"] < H2_START_TS)
        raw_h2 = sum(t["net_d57_r"] for t in trs if t["entry_close_ts"] >= H2_START_TS)

        # Paired fat-tail retention (how much of B0's fat-tail trades' R is preserved under this exit)
        ft_r_now = sum(trs[i]["net_d57_r"] for i in b0_ft_idx)
        d_ret_pct = 100.0 * ft_r_now / b0_ft_r if b0_ft_r > 0 else 100.0

        # Giveback >= 0.5R -> SL (<= -0.5R) & Full SL (<= -0.8R)
        full_sl_n = sum(1 for t in trs if t["net_d57_r"] <= -0.80)
        gb_sl_n = sum(1 for t in trs if t["mfe_r"] >= 0.50 and t["net_d57_r"] <= -0.50)
        gb_sl_r = sum(t["net_d57_r"] for t in trs if t["mfe_r"] >= 0.50 and t["net_d57_r"] <= -0.50)
        gb1r_sl_n = sum(1 for t in trs if t["mfe_r"] >= 1.00 and t["net_d57_r"] <= -0.50)
        gb1r_sl_r = sum(t["net_d57_r"] for t in trs if t["mfe_r"] >= 1.00 and t["net_d57_r"] <= -0.50)

        # Paired win/loss count vs B0
        better = sum(1 for i in range(n) if trs[i]["net_d57_r"] > b0_tr[i]["net_d57_r"] + 1e-6)
        worse = sum(1 for i in range(n) if trs[i]["net_d57_r"] < b0_tr[i]["net_d57_r"] - 1e-6)

        d_cap = cap["sum_d57_r"] - b0_cap["sum_d57_r"]
        d_raw = raw_d57 - b0_raw_d57
        d_h1 = raw_h1 - b0_raw_h1
        d_h2 = raw_h2 - b0_raw_h2

        passed = (
            vn != "B0_X0_Base"
            and d_ret_pct >= 95.0
            and d_cap > 0.0
            and d_raw > 0.0
            and d_h1 >= 0.0
            and d_h2 >= 0.0
        )

        rows[vn] = {
            "n_raw": n,
            "raw_d57_r": round(raw_d57, 2),
            "raw_d57_delta": round(d_raw, 2),
            "raw_2t_r": round(raw_2t, 2),
            "raw_h1_delta": round(d_h1, 2),
            "raw_h2_delta": round(d_h2, 2),
            "paired_better": better,
            "paired_worse": worse,
            "d_ret_pct": round(d_ret_pct, 2),
            "full_sl_pct": round(100.0 * full_sl_n / max(n, 1), 2),
            "gb_ge05r_sl_n": gb_sl_n,
            "gb_ge05r_sl_r": round(gb_sl_r, 2),
            "gb_ge10r_sl_n": gb1r_sl_n,
            "gb_ge10r_sl_r": round(gb1r_sl_r, 2),
            "cap_n": cap["n"],
            "cap_d57_r": round(cap["sum_d57_r"], 2),
            "cap_d57_delta": round(d_cap, 2),
            "cap_2t_r": round(cap["sum_2t_r"], 2),
            "cap_dd_d57": round(cap["maxdd_d57_r"], 2),
            "cap_mar_d57": round(cap["mar_d57"], 3),
            "cap_pos_syms": cap["pos_syms_d57"],
            "verdict": "BASE" if vn == "B0_X0_Base" else ("PASS" if passed else "FAIL"),
        }
    return rows


def main() -> None:
    t0 = time.time()
    merged: Dict[str, Dict[str, List[Dict[str, Any]]]] = {
        "ROUTED": {v: [] for v in VARIANTS},
        "ORBIT2035": {v: [] for v in VARIANTS},
    }
    max_pdiff = 0.0
    pchecked = 0

    with cf.ProcessPoolExecutor(max_workers=8) as ex:
        for res in ex.map(_eval_symbol, r271.CONTRACTS_15):
            if res["max_parity_diff"] > max_pdiff:
                max_pdiff = res["max_parity_diff"]
            pchecked += res["parity_checked"]
            for tk in merged:
                for vn in VARIANTS:
                    merged[tk][vn].extend(res["out"][tk][vn])

    assert max_pdiff < 1e-6, f"P0 Parity FAILED! max_diff={max_pdiff}"

    out = {
        "updated_at": time.strftime("%Y-%m-%dT%H:%M:%S+08:00"),
        "elapsed_s": round(time.time() - t0, 2),
        "p0_parity_max_diff": round(max_pdiff, 8),
        "p0_parity_checked": pchecked,
        "ROUTED_Cap8": _eval_track(merged["ROUTED"], cap_limit=8),
        "ORBIT2035_Cap3": _eval_track(merged["ORBIT2035"], cap_limit=3),
    }

    out_path = OUT_DIR / "run278_ma5_exit_ablation.json"
    out_path.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"DONE Run 278 in {out['elapsed_s']}s | P0 parity max_diff={out['p0_parity_max_diff']} ({pchecked} trades)")
    for tk in ("ROUTED_Cap8", "ORBIT2035_Cap3"):
        print(f"\n=== {tk} ===")
        print(f"  {'Variant':25s} | {'RawΔD57':>8s} {'H1Δ/H2Δ':>13s} | {'D_ret%':>6s} {'FullSL%':>7s} {'GB1R_n':>6s} | {'CapD57':>8s} {'CapΔ':>7s} {'DD':>6s} {'MAR':>5s} {'Pos':>3s} | Verdict")
        for vn in VARIANTS:
            r = out[tk][vn]
            h12 = f"{r['raw_h1_delta']:+.1f}/{r['raw_h2_delta']:+.1f}"
            print(
                f"  {vn:25s} | {r['raw_d57_delta']:+8.1f} {h12:>13s} | "
                f"{r['d_ret_pct']:6.2f} {r['full_sl_pct']:7.2f} {r['gb_ge10r_sl_n']:6d} | "
                f"{r['cap_d57_r']:+8.2f} {r['cap_d57_delta']:+7.2f} {r['cap_dd_d57']:6.2f} {r['cap_mar_d57']:5.2f} {r['cap_pos_syms']:3d} | {r['verdict']}"
            )


if __name__ == "__main__":
    main()
