"""Run 276 Part II: Blind Double-Hardline Verification on `Design_2025_2026 ONLY`.

Tests the exact 5 distilled pure-junk candidates from Part I (formal shadow forward microscope)
plus `Union_Top3` (`C1 | C2 | C3`) with ZERO threshold tuning against our 3 active modular tracks:
  1. `ROUTED_v2 × X0_StepBE` (`3m..1d` ex-`15m`, `Cap8`)
  2. `EVO3_v2_F3 × DS4_065` (`3m..1d` ex-`15m`, `Cap8`)
  3. `Orbit2035 × X0_StepBE` (`60m..1d`, `Cap3`)

D-82 Double Hardline (`Design_2025_2026 ONLY`, `Val_Look=0, MT4_Look=0`):
  - Primary profitability metric: `D-57` (fees + 1t slippage); `2t` as stress reference.
  - Hardline 1: Hit (vetoed) trades must be net-negative (`D-57 < 0`) and cut `Bucket_A` InstantStops.
  - Hardline 2: `Bucket_D` Fat-Tail R retention must be `>= 95.0%` AND `H1 / H2` both non-harmful.
"""
from __future__ import annotations

import concurrent.futures as cf
import json
import math
import sys
import time
from collections import defaultdict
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
SWING_TFS = {"60m", "120m", "240m", "1d"}
H2_START_TS = 1767225600  # 2026-01-01T00:00:00Z

CAND_NAMES = [
    "C1_OldRun_MA20_ge40",
    "C2_SlowDecel_20_35",
    "C3_ClimaxBar_ge25A",
    "C4_OppMA20_Slope",
    "C5_WideRisk_gt22A",
    "C_Union_Top3",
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


def _compute_distilled_flags(
    h: np.ndarray, l: np.ndarray, c: np.ndarray, j: int, side: int, risk: float,
    ma20: np.ndarray, ma35: np.ndarray, atr14: np.ndarray,
) -> Dict[str, bool]:
    s = float(side)
    atr = float(atr14[j]) if (np.isfinite(atr14[j]) and atr14[j] > 0) else 1e-9

    # C1: price on trade side of MA20 for >= 40 consecutive bars
    c1 = False
    if j >= 40 and np.isfinite(ma20[j - 39]):
        c1 = bool(np.all(s * (c[j - 39 : j + 1] - ma20[j - 39 : j + 1]) > 0.0))

    # C2: both MA20 and MA35 decelerating in trade direction
    c2 = False
    if j >= 2 and np.isfinite(ma20[j - 2]) and np.isfinite(ma35[j - 2]):
        v20 = s * (ma20[j] - ma20[j - 1])
        v20p = s * (ma20[j - 1] - ma20[j - 2])
        v35 = s * (ma35[j] - ma35[j - 1])
        v35p = s * (ma35[j - 1] - ma35[j - 2])
        c2 = bool((v20 < v20p) and (v35 < v35p))

    # C3: entry bar range >= 2.5 ATR
    c3 = bool((float(h[j] - l[j]) / atr) >= 2.5)

    # C4: MA20 sloping against trade
    c4 = bool(j >= 1 and np.isfinite(ma20[j - 1]) and (s * (ma20[j] - ma20[j - 1]) < 0.0))

    # C5: initial risk > 2.2 ATR
    c5 = bool((risk / atr) > 2.2)

    return {
        "C1_OldRun_MA20_ge40": c1,
        "C2_SlowDecel_20_35": c2,
        "C3_ClimaxBar_ge25A": c3,
        "C4_OppMA20_Slope": c4,
        "C5_WideRisk_gt22A": c5,
        "C_Union_Top3": bool(c1 or c2 or c3),
    }


def _eval_symbol(sym: str) -> Dict[str, List[Dict[str, Any]]]:
    tick = float(safe_tick(sym))
    cost_info = r271._build_cost_info(sym, tick)
    out = {
        "ROUTED_X0": [],
        "EVO3_DS4": [],
        "ORBIT2035_X0": [],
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

        ma20 = _sma(c, 20)
        ma35 = _sma(c, 35)
        atr14 = _atr14(h, l, c)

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

        def _sim_rec(s: Dict[str, Any], pol: str, src: str, src_rank: int) -> Dict[str, Any]:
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
            flags = _compute_distilled_flags(h, l, c, j, sd, rk, ma20, ma35, atr14)
            return {
                "sym": sym,
                "tf": tf,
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
                "flags": flags,
            }

        for s in evo_f3:
            out["EVO3_DS4"].append(_sim_rec(s, DS4_PROFITLOCK_065_NETPOS, "EVO3", 0))
        for s in routed_sigs:
            src = str(s.get("source_entry", s.get("src", "EVO3")))
            rk_src = 0 if "EVO3" in src else (1 if "ICR" in src else 2)
            out["ROUTED_X0"].append(_sim_rec(s, X0_STEPBE_BASE, src, rk_src))

        if tf in SWING_TFS:
            orb_ctx = precompute_orbit2035_lead_reentry_context(o, h, l, c)
            orb_sigs = _in_win(scan_orbit2035_lead_reentry_both_sides(orb_ctx, tick=tick))
            for s in orb_sigs:
                out["ORBIT2035_X0"].append(_sim_rec(s, X0_STEPBE_BASE, "ORBIT2035", 0))

    return out


def _eval_hardline(trades: List[Dict[str, Any]], cap_n: int, track_name: str) -> Dict[str, Any]:
    # Assign ABCD buckets on Uncapped trades using D-57 primary metric (D-82)
    n = len(trades)
    top_k = max(1, math.ceil(0.05 * n))
    order = sorted(range(n), key=lambda i: trades[i]["net_d57_r"], reverse=True)
    top_set = set(order[:top_k])
    buckets = []
    for i, t in enumerate(trades):
        r = t["net_d57_r"]
        m = t["mfe_r"]
        if (r >= 4.0) or (i in top_set and r > 0.30):
            buckets.append("D")
        elif r <= -0.80 and m < 0.50:
            buckets.append("A")
        else:
            buckets.append("O")

    tot_a = sum(1 for b in buckets if b == "A")
    tot_d_r = sum(trades[i]["net_d57_r"] for i, b in enumerate(buckets) if b == "D")
    base_d57 = sum(t["net_d57_r"] for t in trades)
    base_2t = sum(t["net_2t_r"] for t in trades)

    # Cap baseline
    b0_cap = r271._eval_full_suite(trades, cap_limit=cap_n)["cap"]

    rows = []
    for cname in CAND_NAMES:
        hit_idx = [i for i, t in enumerate(trades) if t["flags"][cname]]
        keep_trades = [t for t in trades if not t["flags"][cname]]
        n_hit = len(hit_idx)
        hit_d57 = sum(trades[i]["net_d57_r"] for i in hit_idx)
        hit_2t = sum(trades[i]["net_2t_r"] for i in hit_idx)
        hit_h1 = sum(trades[i]["net_d57_r"] for i in hit_idx if trades[i]["entry_close_ts"] < H2_START_TS)
        hit_h2 = sum(trades[i]["net_d57_r"] for i in hit_idx if trades[i]["entry_close_ts"] >= H2_START_TS)
        hit_a = sum(1 for i in hit_idx if buckets[i] == "A")
        hit_d_r = sum(trades[i]["net_d57_r"] for i in hit_idx if buckets[i] == "D")

        a_cut_pct = 100.0 * hit_a / tot_a if tot_a else 0.0
        d_ret_r_pct = 100.0 * (tot_d_r - hit_d_r) / tot_d_r if tot_d_r > 0 else 100.0

        cap_s = r271._eval_full_suite(keep_trades, cap_limit=cap_n)["cap"]
        d_cap_d57 = cap_s["sum_d57_r"] - b0_cap["sum_d57_r"]
        d_cap_2t = cap_s["sum_2t_r"] - b0_cap["sum_2t_r"]

        passed = (hit_d57 < 0.0) and (d_ret_r_pct >= 95.0) and (hit_h1 <= 0.0) and (hit_h2 <= 0.0) and (d_cap_d57 > 0.0)
        partial = (hit_d57 < 0.0) and (d_ret_r_pct >= 95.0) and not passed
        verdict = "PASS_DOUBLE_HARDLINE" if passed else ("PARTIAL_UNC_ONLY" if partial else "FAIL")

        rows.append({
            "cand": cname,
            "n_hit": n_hit,
            "hit_pct": round(100.0 * n_hit / n, 2) if n else 0.0,
            "hit_d57_r": round(hit_d57, 2),
            "hit_2t_r": round(hit_2t, 2),
            "hit_h1_d57": round(hit_h1, 2),
            "hit_h2_d57": round(hit_h2, 2),
            "a_cut_pct": round(a_cut_pct, 2),
            "d_ret_r_pct": round(d_ret_r_pct, 2),
            "cap_n": cap_s["n"],
            "cap_d57_r": round(cap_s["sum_d57_r"], 2),
            "cap_2t_r": round(cap_s["sum_2t_r"], 2),
            "d_cap_d57": round(d_cap_d57, 2),
            "d_cap_2t": round(d_cap_2t, 2),
            "cap_dd_d57": round(cap_s["maxdd_d57_r"], 2),
            "cap_mar_d57": round(cap_s["mar_d57"], 3),
            "cap_pos_syms": cap_s["pos_syms_d57"],
            "verdict": verdict,
        })

    return {
        "track": track_name,
        "unc_n": n,
        "unc_d57_r": round(base_d57, 2),
        "unc_2t_r": round(base_2t, 2),
        "cap_limit": cap_n,
        "b0_cap": {
            "n": b0_cap["n"],
            "d57_r": round(b0_cap["sum_d57_r"], 2),
            "2t_r": round(b0_cap["sum_2t_r"], 2),
            "dd_d57": round(b0_cap["maxdd_d57_r"], 2),
            "mar_d57": round(b0_cap["mar_d57"], 3),
            "pos_syms": b0_cap["pos_syms_d57"],
        },
        "candidates": rows,
    }


def main() -> None:
    t0 = time.time()
    all_tracks: Dict[str, List[Dict[str, Any]]] = {"ROUTED_X0": [], "EVO3_DS4": [], "ORBIT2035_X0": []}
    with cf.ProcessPoolExecutor(max_workers=8) as ex:
        for res in ex.map(_eval_symbol, r271.CONTRACTS_15):
            for k in all_tracks:
                all_tracks[k].extend(res[k])

    summary = {
        "elapsed_s": round(time.time() - t0, 2),
        "tracks": {
            "ROUTED_X0": _eval_hardline(all_tracks["ROUTED_X0"], 8, "ROUTED_v2 × X0_StepBE (3m..1d Cap8)"),
            "EVO3_DS4": _eval_hardline(all_tracks["EVO3_DS4"], 8, "EVO3_v2_F3 × DS4_065 (3m..1d Cap8)"),
            "ORBIT2035_X0": _eval_hardline(all_tracks["ORBIT2035_X0"], 3, "Orbit2035 × X0_StepBE (60m..1d Cap3)"),
        },
    }
    out_path = OUT_DIR / "part2_design_hardline.json"
    out_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2))

    print(f"=== Run 276 Part II Design_2025_2026 Double-Hardline Verification ({summary['elapsed_s']}s) ===")
    for tk, tv in summary["tracks"].items():
        b0 = tv["b0_cap"]
        print(f"\n--- {tv['track']} | Unc N={tv['unc_n']} D57={tv['unc_d57_r']:+.2f}R | B0 Cap{tv['cap_limit']}: N={b0['n']} D57={b0['d57_r']:+.2f}R (2t {b0['2t_r']:+.2f}R) DD={b0['dd_d57']:.2f}R MAR={b0['mar_d57']:.3f} Pos={b0['pos_syms']}/15 ---")
        print(f"  {'Candidate':21s} | {'HitN':>5s} {'Hit%':>5s} | {'HitD57':>8s} {'H1/H2':>13s} | {'A_cut%':>6s} {'D_ret%':>6s} | {'CapD57':>8s} {'ΔCapD57':>8s} {'DD':>6s} {'MAR':>5s} {'Pos':>3s} | Verdict")
        for r in tv["candidates"]:
            h12 = f"{r['hit_h1_d57']:+.1f}/{r['hit_h2_d57']:+.1f}"
            print(
                f"  {r['cand']:21s} | {r['n_hit']:5d} {r['hit_pct']:5.1f} | "
                f"{r['hit_d57_r']:+8.2f} {h12:>13s} | "
                f"{r['a_cut_pct']:6.2f} {r['d_ret_r_pct']:6.2f} | "
                f"{r['cap_d57_r']:+8.2f} {r['d_cap_d57']:+8.2f} {r['cap_dd_d57']:6.2f} {r['cap_mar_d57']:5.2f} {r['cap_pos_syms']:3d} | {r['verdict']}"
            )


if __name__ == "__main__":
    main()
