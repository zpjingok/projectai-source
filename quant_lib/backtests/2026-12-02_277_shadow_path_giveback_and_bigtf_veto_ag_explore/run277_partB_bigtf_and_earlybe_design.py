"""Run 277 Part B: Design_2025_2026 Blind Verification of:
  1. Big-TF (60m..1d) vs Short-TF (3m..30m) 4 Shadow-Distilled `-1R` Killers + WideRisk control:
     - `B1_WQP2_Veto` (window_queue_pinch_v2)
     - `B2_BoxCoil` (box_ma_comp_v1 active coil)
     - `B3_HighWickChop5_ge060` (5-bar mean wick fraction >= 60%)
     - `B4_LowER10_lt025` (10-bar Kaufman ER < 0.25)
     - `B5_WideRisk_gt22A` (initial SL > 2.2 ATR, control)
     - `B_Union_WQP2_Coil` (`B1 | B2`)
  2. Active-Architecture Holding-Path & Early-BE Audit on `ROUTED_v2`, `EVO3_v2_F3`, `Orbit2035`:
     - Exact MFE-tier breakdown of "Had Profit -> Ended at SL" on 2-year Design_2025_2026
     - Head-to-head causal exit comparison (`X0_STEPBE_BASE` [BE@2.0R] vs `DS5_PROFITLOCK_085_NETPOS`
       [BE@0.85R] vs `DS4_PROFITLOCK_065_NETPOS` [BE@0.65R]) on the exact same entries.

Strict compliance:
  - `Design_2025_2026 ONLY` (`Val_Look=0, MT4_Look=0`).
  - Pure OHLC + pure SMA, ZERO calendar-time filters (`D-75`).
  - Zero edits to any frozen `.py` module or `live_monitor/`.
"""
from __future__ import annotations

import concurrent.futures as cf
import json
import math
import sys
import time
from pathlib import Path
from typing import Any, Dict, List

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
    DS4_PROFITLOCK_065_NETPOS,
    DS5_PROFITLOCK_085_NETPOS,
    X0_STEPBE_BASE,
    precompute_dualspeed_exit_v3_context,
    simulate_dualspeed_exit_v3_causal,
)
from quant_lib.regimes.box_ma_compression_fsm.box_ma_comp_v1 import (  # noqa: E402
    precompute_box_ma_comp_context,
    scan_box_ma_comp,
)
from quant_lib.regimes.ma_primitives import precompute_ma_primitives_context  # noqa: E402
from quant_lib.regimes.seq_arc_cascade_fsm.seq_arc_cascade_v2 import precompute_seq_arc_cascade_v2_context  # noqa: E402
from quant_lib.regimes.trend_youth_vigor_fsm.trend_youth_vigor_v1 import precompute_trend_youth_vigor_context  # noqa: E402
from quant_lib.regimes.window_queue_pinch_fsm.window_queue_pinch_v1 import precompute_window_queue_pinch_context  # noqa: E402
from quant_lib.regimes.window_queue_pinch_fsm.window_queue_pinch_v2 import (  # noqa: E402
    WQP2_F2_CARRIER_VIRGIN0_EXEMPT,
    precompute_window_queue_pinch_v2_context,
    scan_wqp_veto_v2_for_side,
)
from quant_lib.strategies.highwr_evo3_icr_scs_dualspeed_v1 import (  # noqa: E402
    route_highwr_entries_for_tf,
    tf_shield_params,
)

sys.path.insert(0, str(ROOT / "quant_lib/backtests/2026-12-02_271_zero_magic_diag_ablation_exit_ag_explore"))
import run271_zero_magic_diag_ablation as r271  # noqa: E402

OUT_DIR = Path(__file__).resolve().parent
BIG_TFS = {"60m", "120m", "240m", "1d"}
H2_START_TS = 1767225600  # 2026-01-01T00:00:00Z

BIGTF_CANDS = [
    "B1_WQP2_Veto",
    "B2_BoxCoil",
    "B3_HighWickChop5_ge060",
    "B4_LowER10_lt025",
    "B5_WideRisk_gt22A",
    "B_Union_WQP2_Coil",
]


def _sma(arr: np.ndarray, w: int) -> np.ndarray:
    out = np.full(len(arr), np.nan, dtype=np.float64)
    if len(arr) >= w:
        cs = np.cumsum(np.insert(arr.astype(np.float64), 0, 0.0))
        out[w - 1 :] = (cs[w:] - cs[:-w]) / float(w)
    return out


def _atr14(h: np.ndarray, l: np.ndarray, c: np.ndarray) -> np.ndarray:
    n = len(c)
    tr = np.empty(n, dtype=np.float64)
    tr[0] = h[0] - l[0]
    if n > 1:
        pc = c[:-1]
        tr[1:] = np.maximum(h[1:] - l[1:], np.maximum(np.abs(h[1:] - pc), np.abs(l[1:] - pc)))
    return _sma(tr, 14)


def _eval_symbol(sym: str) -> Dict[str, Any]:
    tick = float(safe_tick(sym))
    cost_info = r271._build_cost_info(sym, tick)

    out: Dict[str, List[Dict[str, Any]]] = {
        "ROUTED_X0": [],
        "ROUTED_DS5": [],
        "ROUTED_DS4": [],
        "EVO3_DS4": [],
        "EVO3_X0": [],
        "ORBIT2035_X0": [],
        "ORBIT2035_DS5": [],
        "ORBIT2035_DS4": [],
    }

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
        n = len(c)

        atr14 = _atr14(h, l, c)
        rng = np.maximum(h - l, 1e-12)
        wick_frac_5 = _sma((rng - np.abs(c - o)) / rng, 5)
        abs_dc = np.zeros(n, dtype=np.float64)
        abs_dc[1:] = np.abs(c[1:] - c[:-1])
        sum_dc10 = _sma(abs_dc, 10) * 10.0
        er10 = np.full(n, np.nan, dtype=np.float64)
        if n > 10:
            er10[10:] = np.abs(c[10:] - c[:-10]) / np.maximum(sum_dc10[10:], 1e-12)

        pctx = precompute_ma_primitives_context(o, h, l, c, periods=(3, 5, 10, 20, 35, 50, 60, 120, 168, 300))
        bctx = precompute_box_ma_comp_context(o, h, l, c, shared_prim_ctx=pctx)
        coil_mask = np.asarray(scan_box_ma_comp(bctx)["is_active_coil"], dtype=bool)
        sac2_ctx = precompute_seq_arc_cascade_v2_context(o, h, l, c, shared_prim_ctx=pctx, shared_box_ctx=bctx)
        tyv_ctx = precompute_trend_youth_vigor_context(o, h, l, c, shared_prim_ctx=pctx, shared_box_ctx=bctx)
        wqp1_ctx = precompute_window_queue_pinch_context(o, h, l, c, shared_prim_ctx=pctx)
        wqp2_ctx = precompute_window_queue_pinch_v2_context(
            o, h, l, c, shared_prim_ctx=pctx, shared_box_ctx=bctx, shared_tyv_ctx=tyv_ctx, shared_wqp_v1_ctx=wqp1_ctx
        )
        wqp2_veto = {
            1: np.asarray(scan_wqp_veto_v2_for_side(wqp2_ctx, 1, formulation=WQP2_F2_CARRIER_VIRGIN0_EXEMPT)["is_vetoed"], dtype=bool),
            -1: np.asarray(scan_wqp_veto_v2_for_side(wqp2_ctx, -1, formulation=WQP2_F2_CARRIER_VIRGIN0_EXEMPT)["is_vetoed"], dtype=bool),
        }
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

        evo_f3 = _in_win(evo_f3)
        routed_sigs = _in_win(route_highwr_entries_for_tf(tf, evo_f3, icr_f3, scs_f3))

        def _make_flags(j: int, sd: int, rk: float) -> Dict[str, bool]:
            atr = float(atr14[j]) if (np.isfinite(atr14[j]) and atr14[j] > 0) else 1e-9
            b1 = bool(wqp2_veto[sd][j])
            b2 = bool(coil_mask[j])
            b3 = bool(np.isfinite(wick_frac_5[j]) and wick_frac_5[j] >= 0.60)
            b4 = bool(np.isfinite(er10[j]) and er10[j] < 0.25)
            b5 = bool((rk / atr) > 2.2)
            return {
                "B1_WQP2_Veto": b1,
                "B2_BoxCoil": b2,
                "B3_HighWickChop5_ge060": b3,
                "B4_LowER10_lt025": b4,
                "B5_WideRisk_gt22A": b5,
                "B_Union_WQP2_Coil": bool(b1 or b2),
            }

        def _sim_rec(s: Dict[str, Any], pol: str, src: str, src_rank: int, with_flags: bool) -> Dict[str, Any]:
            j = int(s["j"])
            sd = int(s["side"])
            sl_p = float(s.get("sl_p", s.get("sl_price")))
            rk = float(s.get("risk", s.get("risk_denom")))
            sf = int(s.get("scale_f", 10))
            sm = int(s.get("scale_m", 20))
            sr = simulate_dualspeed_exit_v3_causal(
                ds_ctx, j, max_design_idx, sd, sl_p, rk, cost_info, times_c,
                policy=pol, scale_f=sf, scale_m=sm,
            )
            rec: Dict[str, Any] = {
                "sym": sym,
                "tf": tf,
                "is_big_tf": tf in BIG_TFS,
                "tf_prio": r271.TF_PRIO[tf],
                "j": j,
                "side": sd,
                "src": src,
                "src_rank": src_rank,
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
            }
            if with_flags:
                rec["flags"] = _make_flags(j, sd, rk)
            return rec

        for s in evo_f3:
            out["EVO3_DS4"].append(_sim_rec(s, DS4_PROFITLOCK_065_NETPOS, "EVO3", 0, with_flags=True))
            out["EVO3_X0"].append(_sim_rec(s, X0_STEPBE_BASE, "EVO3", 0, with_flags=False))
        for s in routed_sigs:
            src = str(s.get("source_entry", s.get("src", "EVO3")))
            rk_src = 0 if "EVO3" in src else (1 if "ICR" in src else 2)
            out["ROUTED_X0"].append(_sim_rec(s, X0_STEPBE_BASE, src, rk_src, with_flags=True))
            out["ROUTED_DS5"].append(_sim_rec(s, DS5_PROFITLOCK_085_NETPOS, src, rk_src, with_flags=False))
            out["ROUTED_DS4"].append(_sim_rec(s, DS4_PROFITLOCK_065_NETPOS, src, rk_src, with_flags=False))

        if tf in BIG_TFS:
            orb_ctx = precompute_orbit2035_lead_reentry_context(o, h, l, c)
            orb_sigs = _in_win(scan_orbit2035_lead_reentry_both_sides(orb_ctx, tick=tick))
            for s in orb_sigs:
                out["ORBIT2035_X0"].append(_sim_rec(s, X0_STEPBE_BASE, "ORBIT2035", 0, with_flags=True))
                out["ORBIT2035_DS5"].append(_sim_rec(s, DS5_PROFITLOCK_085_NETPOS, "ORBIT2035", 0, with_flags=False))
                out["ORBIT2035_DS4"].append(_sim_rec(s, DS4_PROFITLOCK_065_NETPOS, "ORBIT2035", 0, with_flags=False))

    return out


def _assign_buckets(trades: List[Dict[str, Any]]) -> None:
    n = len(trades)
    if n == 0:
        return
    top_k = max(1, math.ceil(0.05 * n))
    order = sorted(range(n), key=lambda i: trades[i]["net_d57_r"], reverse=True)
    top_set = set(order[:top_k])
    for i, tr in enumerate(trades):
        r = tr["net_d57_r"]
        m = tr["mfe_r"]
        h = tr["bars_held"]
        if (r >= 4.0) or (i in top_set and r > 0.30):
            tr["bucket"] = "D_FatTail"
        elif r <= -0.80 and m < 0.50:
            tr["bucket"] = "A_InstantStop"
        elif m >= 2.50 and r <= 0.30:
            tr["bucket"] = "B_Giveback"
        elif h >= 20 and m < 1.00 and r <= 0.20:
            tr["bucket"] = "C_SlotZombie"
        else:
            tr["bucket"] = "N_Normal"


def _sniper_metrics(trades: List[Dict[str, Any]], cap_limit: int) -> Dict[str, Any]:
    suite = r271._eval_full_suite(trades, cap_limit=cap_limit)
    cap = suite["cap"]
    n = len(trades)
    h1 = sum(t["net_d57_r"] for t in trades if t["entry_close_ts"] < H2_START_TS)
    h2 = sum(t["net_d57_r"] for t in trades if t["entry_close_ts"] >= H2_START_TS)
    full_sl_n = sum(1 for t in trades if t["net_d57_r"] <= -0.80)
    giveback_sl_n = sum(1 for t in trades if t["mfe_r"] >= 0.50 and t["net_d57_r"] <= -0.50)
    giveback_sl_r = sum(t["net_d57_r"] for t in trades if t["mfe_r"] >= 0.50 and t["net_d57_r"] <= -0.50)
    ft_r = sum(t["net_d57_r"] for t in trades if t.get("bucket") == "D_FatTail")
    return {
        "n_raw": n,
        "raw_d57_r": round(sum(t["net_d57_r"] for t in trades), 2),
        "raw_2t_r": round(sum(t["net_2t_r"] for t in trades), 2),
        "raw_h1_d57": round(h1, 2),
        "raw_h2_d57": round(h2, 2),
        "full_sl_pct_raw": round(100.0 * full_sl_n / max(n, 1), 2),
        "giveback_ge05r_sl_n": giveback_sl_n,
        "giveback_ge05r_sl_r": round(giveback_sl_r, 2),
        "cap_n": cap["n"],
        "cap_d57_r": round(cap["sum_d57_r"], 2),
        "cap_2t_r": round(cap["sum_2t_r"], 2),
        "cap_dd_d57_r": round(cap["maxdd_d57_r"], 2),
        "cap_mar_d57": round(cap["mar_d57"], 3),
        "cap_pos_syms": cap["pos_syms_d57"],
        "ft_d57_r": round(ft_r, 2),
    }


def _mfe_giveback_summary(trades: List[Dict[str, Any]]) -> Dict[str, Any]:
    n = len(trades)
    tiers = [
        ("MFE_lt_05R", lambda m: m < 0.5),
        ("MFE_05_to_10R", lambda m: 0.5 <= m < 1.0),
        ("MFE_10_to_15R", lambda m: 1.0 <= m < 1.5),
        ("MFE_15_to_20R", lambda m: 1.5 <= m < 2.0),
        ("MFE_ge_20R", lambda m: m >= 2.0),
    ]
    out: Dict[str, Any] = {}
    for tname, fn in tiers:
        sub = [t for t in trades if fn(t["mfe_r"])]
        loss = [t for t in sub if t["net_d57_r"] <= -0.5]
        ft = [t for t in sub if t["net_d57_r"] >= 4.0]
        out[tname] = {
            "n_all": len(sub),
            "pct_all": round(100.0 * len(sub) / max(n, 1), 2),
            "n_loss_le_m05": len(loss),
            "loss_d57_r": round(sum(t["net_d57_r"] for t in loss), 2),
            "loss_rate_pct": round(100.0 * len(loss) / max(len(sub), 1), 2),
            "n_ft_ge4r": len(ft),
            "ft_d57_r": round(sum(t["net_d57_r"] for t in ft), 2),
        }
    return out


def _eval_tf_split_vetoes(trades: List[Dict[str, Any]], cap_limit: int) -> Dict[str, Any]:
    _assign_buckets(trades)
    base_all = _sniper_metrics(trades, cap_limit)
    big_tr = [t for t in trades if t["is_big_tf"]]
    short_tr = [t for t in trades if not t["is_big_tf"]]
    base_big = _sniper_metrics(big_tr, cap_limit) if big_tr else {}
    tot_a_big = sum(1 for t in big_tr if t["bucket"] == "A_InstantStop")
    tot_d_big_r = sum(t["net_d57_r"] for t in big_tr if t["bucket"] == "D_FatTail")

    cands_out: Dict[str, Any] = {}
    for cname in BIGTF_CANDS:
        sh_hit = [t for t in short_tr if t["flags"][cname]]
        bg_hit = [t for t in big_tr if t["flags"][cname]]
        bg_keep = [t for t in big_tr if not t["flags"][cname]]
        full_keep_big_only = [t for t in trades if not (t["is_big_tf"] and t["flags"][cname])]

        bg_hit_d57 = sum(t["net_d57_r"] for t in bg_hit)
        bg_hit_h1 = sum(t["net_d57_r"] for t in bg_hit if t["entry_close_ts"] < H2_START_TS)
        bg_hit_h2 = sum(t["net_d57_r"] for t in bg_hit if t["entry_close_ts"] >= H2_START_TS)
        bg_a_cut = sum(1 for t in bg_hit if t["bucket"] == "A_InstantStop")
        bg_d_hit_r = sum(t["net_d57_r"] for t in bg_hit if t["bucket"] == "D_FatTail")
        bg_d_ret = 100.0 * (tot_d_big_r - bg_d_hit_r) / tot_d_big_r if tot_d_big_r > 0 else 100.0

        m_big_after = _sniper_metrics(bg_keep, cap_limit) if bg_keep else {}
        m_full_after = _sniper_metrics(full_keep_big_only, cap_limit)

        pass_dh = (
            len(bg_hit) >= 5
            and bg_hit_d57 < 0.0
            and bg_hit_h1 <= 0.0
            and bg_hit_h2 <= 0.0
            and bg_d_ret >= 95.0
            and m_full_after["cap_d57_r"] >= base_all["cap_d57_r"]
        )

        cands_out[cname] = {
            "short_hit_n": len(sh_hit),
            "short_hit_d57_r": round(sum(t["net_d57_r"] for t in sh_hit), 2),
            "big_hit_n": len(bg_hit),
            "big_hit_pct": round(100.0 * len(bg_hit) / max(len(big_tr), 1), 2),
            "big_hit_d57_r": round(bg_hit_d57, 2),
            "big_hit_h1_d57": round(bg_hit_h1, 2),
            "big_hit_h2_d57": round(bg_hit_h2, 2),
            "big_a_cut_pct": round(100.0 * bg_a_cut / max(tot_a_big, 1), 2),
            "big_d_ret_r_pct": round(bg_d_ret, 2),
            "big_cap_d57_after": m_big_after.get("cap_d57_r", 0.0),
            "big_cap_d57_delta": round(m_big_after.get("cap_d57_r", 0.0) - base_big.get("cap_d57_r", 0.0), 2),
            "full_cap_d57_after": m_full_after["cap_d57_r"],
            "full_cap_d57_delta": round(m_full_after["cap_d57_r"] - base_all["cap_d57_r"], 2),
            "full_cap_dd_after": m_full_after["cap_dd_d57_r"],
            "full_cap_mar_after": m_full_after["cap_mar_d57"],
            "verdict_bigtf": "PASS_BIGTF_HARDLINE" if pass_dh else "FAIL",
        }

    return {
        "base_all": base_all,
        "base_big": base_big,
        "mfe_giveback_all": _mfe_giveback_summary(trades),
        "mfe_giveback_big": _mfe_giveback_summary(big_tr) if big_tr else {},
        "bigtf_vetoes": cands_out,
    }


def main() -> None:
    t0 = time.time()
    all_tr: Dict[str, List[Dict[str, Any]]] = {
        "ROUTED_X0": [], "ROUTED_DS5": [], "ROUTED_DS4": [],
        "EVO3_DS4": [], "EVO3_X0": [],
        "ORBIT2035_X0": [], "ORBIT2035_DS5": [], "ORBIT2035_DS4": [],
    }

    with cf.ProcessPoolExecutor(max_workers=8) as ex:
        futs = {ex.submit(_eval_symbol, sym): sym for sym in r271.CONTRACTS_15}
        for f in cf.as_completed(futs):
            res = f.result()
            for k in all_tr:
                all_tr[k].extend(res[k])

    out: Dict[str, Any] = {
        "updated_at": time.strftime("%Y-%m-%dT%H:%M:%S+08:00"),
        "elapsed_s": round(time.time() - t0, 2),
        "tracks": {
            "ROUTED_X0": _eval_tf_split_vetoes(all_tr["ROUTED_X0"], cap_limit=8),
            "EVO3_DS4": _eval_tf_split_vetoes(all_tr["EVO3_DS4"], cap_limit=8),
            "ORBIT2035_X0": _eval_tf_split_vetoes(all_tr["ORBIT2035_X0"], cap_limit=3),
        },
        "exit_be_architecture_compare": {},
    }

    for grp, keys, cap_lim in (
        ("ROUTED_Entries", ("ROUTED_X0", "ROUTED_DS5", "ROUTED_DS4"), 8),
        ("EVO3_Entries", ("EVO3_X0", "EVO3_DS4"), 8),
        ("ORBIT2035_Entries", ("ORBIT2035_X0", "ORBIT2035_DS5", "ORBIT2035_DS4"), 3),
    ):
        out["exit_be_architecture_compare"][grp] = {}
        for k in keys:
            _assign_buckets(all_tr[k])
            out["exit_be_architecture_compare"][grp][k] = _sniper_metrics(all_tr[k], cap_limit=cap_lim)

    out_path = OUT_DIR / "partB_bigtf_and_earlybe_design.json"
    out_path.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"DONE Part B in {out['elapsed_s']}s")
    for tk in ("ROUTED_X0", "EVO3_DS4", "ORBIT2035_X0"):
        td = out["tracks"][tk]
        print(f"=== {tk} | Base Cap={td['base_all']['cap_d57_r']}R (BigTF Base Cap={td['base_big'].get('cap_d57_r', 0)}R) ===")
        for cn, cd in td["bigtf_vetoes"].items():
            print(f"  {cn:24s} ShHit={cd['short_hit_d57_r']:+7.1f}R | BgHit={cd['big_hit_n']:3d} ({cd['big_hit_d57_r']:+7.1f}R H1={cd['big_hit_h1_d57']:+6.1f}/H2={cd['big_hit_h2_d57']:+6.1f}) D_ret={cd['big_d_ret_r_pct']:5.1f}% | ΔFullCap={cd['full_cap_d57_delta']:+6.1f}R | {cd['verdict_bigtf']}")
    print("=== Exit BE Architecture Compare (Same Entries, Causal) ===")
    for grp, gmap in out["exit_be_architecture_compare"].items():
        print(f"  -- {grp} --")
        for k, m in gmap.items():
            print(f"    {k:15s} CapD57={m['cap_d57_r']:+7.1f}R (2t={m['cap_2t_r']:+6.1f}R) DD={m['cap_dd_d57_r']:5.1f}R MAR={m['cap_mar_d57']:.3f} | FullSL={m['full_sl_pct_raw']:4.1f}% | Giveback>=0.5R->SL: {m['giveback_ge05r_sl_n']:4d} ({m['giveback_ge05r_sl_r']:+7.1f}R)")


if __name__ == "__main__":
    main()
