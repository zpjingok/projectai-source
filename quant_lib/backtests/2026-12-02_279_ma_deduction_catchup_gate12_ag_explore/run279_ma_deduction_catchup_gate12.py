"""Run 279: `ma_deduction_catchup_v1` Gate 1 + Gate 2 Read-Only Bare-Price Diagnostics.

Strict `D-78` Gate 1+2 compliance:
  - ZERO trading backtest / ZERO exit simulation / ZERO portfolio Cap simulation.
  - `Design_2025_2026 ONLY` (`Val_Look=0, MT4_Look=0`), 15 standard contracts ex-SHFE.au/ag, 8 active TFs.
  - Pure OHLC + pure SMA, ZERO volume/OI, ZERO calendar-time filters (`D-75`).
  - Zero edits to any frozen `.py` module or `live_monitor/`.

Tests:
  - Gate 1: Recall & OppFP on `TRG-0032 ~ TRG-0034` (`lc 120m MA10`, `jm s60m MA20`, `jm s120m MA10`).
  - Gate 2A: Bar-level coverage & Jaccard orthogonality vs `WQP_v2`, `BoxCoil`, `F3(SAC2|TYV)`.
  - Gate 2B: Bare-price forward `+10b` and `+20b` ATR-normalized returns (net of 2t friction) on
    active entry signal pools (`ROUTED_v2`, `EVO3_v2_F3`, `Orbit2035`), split by `Danger_ON` vs
    `Danger_OFF`, `H1 / H2`, `Short_3m_30m / Big_60m_1d`, and `F2` sub-states (`S2_CATCHUP` vs `S3_CLIFF`).
"""
from __future__ import annotations

import concurrent.futures as cf
import json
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
from quant_lib.regimes.box_ma_compression_fsm.box_ma_comp_v1 import (  # noqa: E402
    precompute_box_ma_comp_context,
    scan_box_ma_comp,
)
from quant_lib.regimes.ma_deduction_catchup_fsm.ma_deduction_catchup_v1 import (  # noqa: E402
    F2_SHOCK_STALL_FSM,
    S2_CATCHUP,
    S3_CLIFF,
    precompute_ma_deduction_catchup_context,
    scan_ma_deduction_catchup_for_side,
)
from quant_lib.regimes.ma_primitives import precompute_ma_primitives_context  # noqa: E402
from quant_lib.regimes.seq_arc_cascade_fsm.seq_arc_cascade_v2 import (  # noqa: E402
    SAC2_F2_DUAL_DOME35_FAN,
    precompute_seq_arc_cascade_v2_context,
    scan_seq_arc_cascade_v2_for_side,
)
from quant_lib.regimes.trend_youth_vigor_fsm.trend_youth_vigor_v1 import (  # noqa: E402
    POOL_20_35_50,
    TYV_F2_YOUTHDIP1_VIGOR,
    precompute_trend_youth_vigor_context,
    scan_trend_youth_vigor_for_side,
)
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

FLAG_KEYS = (
    "F1_P10",
    "F1_P20",
    "F1_Any10_20",
    "F2_P10",
    "F2_P20",
    "F2_Any10_20",
    "F2_S2_Catchup_Any",
    "F2_S3_Cliff_Any",
    "F3_P10",
    "F3_P20",
    "F3_Any10_20",
)


def _eval_symbol(sym: str) -> Dict[str, Any]:
    tick = float(safe_tick(sym))
    cost_info = r271._build_cost_info(sym, tick)
    pure_2t_px = float(cost_info["pure_2t_price"])

    # Bar-level orthogonality counters (on Design_2025_2026 bars, both sides stacked)
    ortho_counts = defaultdict(int)
    signals: Dict[str, List[Dict[str, Any]]] = {
        "ROUTED_v2": [],
        "EVO3_v2_F3": [],
        "ORBIT2035": [],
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
        n = len(c)

        pctx = precompute_ma_primitives_context(o, h, l, c, periods=(3, 5, 10, 20, 35, 50, 60, 120, 168, 300))
        atr14 = pctx["atr"]
        bctx = precompute_box_ma_comp_context(o, h, l, c, shared_prim_ctx=pctx)
        coil_mask = np.asarray(scan_box_ma_comp(bctx)["is_active_coil"], dtype=bool)
        sac2_ctx = precompute_seq_arc_cascade_v2_context(o, h, l, c, shared_prim_ctx=pctx, shared_box_ctx=bctx)
        tyv_ctx = precompute_trend_youth_vigor_context(o, h, l, c, shared_prim_ctx=pctx, shared_box_ctx=bctx)
        wqp1_ctx = precompute_window_queue_pinch_context(o, h, l, c, shared_prim_ctx=pctx)
        wqp2_ctx = precompute_window_queue_pinch_v2_context(
            o, h, l, c, shared_prim_ctx=pctx, shared_box_ctx=bctx, shared_tyv_ctx=tyv_ctx, shared_wqp_v1_ctx=wqp1_ctx
        )
        ded_ctx = precompute_ma_deduction_catchup_context(o, h, l, c, periods=(10, 20), shared_prim_ctx=pctx)

        valid_win = np.zeros(n, dtype=bool)
        valid_win[r271.WARMUP_BARS : max_design_idx - 20] = True
        valid_win &= (times_c >= r271.DESIGN_START_TS) & (times_c <= r271.DESIGN_END_TS)

        ded_by_side: Dict[int, Dict[str, np.ndarray]] = {}
        wqp2_by_side: Dict[int, np.ndarray] = {}
        for sd in (1, -1):
            r10 = scan_ma_deduction_catchup_for_side(ded_ctx, sd, period=10, formulation=F2_SHOCK_STALL_FSM)
            r20 = scan_ma_deduction_catchup_for_side(ded_ctx, sd, period=20, formulation=F2_SHOCK_STALL_FSM)
            w2 = np.asarray(scan_wqp_veto_v2_for_side(wqp2_ctx, sd, formulation=WQP2_F2_CARRIER_VIRGIN0_EXEMPT)["is_vetoed"], dtype=bool)
            sac = np.asarray(scan_seq_arc_cascade_v2_for_side(sac2_ctx, sd, formulation=SAC2_F2_DUAL_DOME35_FAN)["is_wave12_cascade"], dtype=bool)
            tyv = np.asarray(scan_trend_youth_vigor_for_side(tyv_ctx, sd, scale=POOL_20_35_50, formulation=TYV_F2_YOUTHDIP1_VIGOR)["is_youth_vigor"], dtype=bool)
            f3_sh = sac | tyv

            dmap = {
                "F1_P10": r10["f1_deduction_dom"],
                "F1_P20": r20["f1_deduction_dom"],
                "F1_Any10_20": r10["f1_deduction_dom"] | r20["f1_deduction_dom"],
                "F2_P10": r10["f2_fsm_danger"],
                "F2_P20": r20["f2_fsm_danger"],
                "F2_Any10_20": r10["f2_fsm_danger"] | r20["f2_fsm_danger"],
                "F2_S2_Catchup_Any": (r10["f2_state"] == S2_CATCHUP) | (r20["f2_state"] == S2_CATCHUP),
                "F2_S3_Cliff_Any": (r10["f2_state"] == S3_CLIFF) | (r20["f2_state"] == S3_CLIFF),
                "F3_P10": r10["f3_hollow_slope"],
                "F3_P20": r20["f3_hollow_slope"],
                "F3_Any10_20": r10["f3_hollow_slope"] | r20["f3_hollow_slope"],
            }
            ded_by_side[sd] = dmap
            wqp2_by_side[sd] = w2

            # Accumulate bar-level orthogonality on valid_win
            ortho_counts["total_side_bars"] += int(np.sum(valid_win))
            ortho_counts["wqp2"] += int(np.sum(w2 & valid_win))
            ortho_counts["coil"] += int(np.sum(coil_mask & valid_win))
            ortho_counts["f3_shield"] += int(np.sum(f3_sh & valid_win))
            for fk in ("F1_Any10_20", "F2_Any10_20", "F3_Any10_20"):
                m = dmap[fk] & valid_win
                ortho_counts[fk] += int(np.sum(m))
                ortho_counts[f"{fk}_and_wqp2"] += int(np.sum(m & w2))
                ortho_counts[f"{fk}_and_coil"] += int(np.sum(m & coil_mask))
                ortho_counts[f"{fk}_and_f3"] += int(np.sum(m & f3_sh))

        # Scan active entry pools (ZERO exit simulation)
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

        evo_f3 = _in_win(evo_f3)
        routed_sigs = _in_win(route_highwr_entries_for_tf(tf, evo_f3, icr_f3, scs_f3))

        def _record(sig_list: List[Dict[str, Any]], pool_name: str) -> None:
            for s in sig_list:
                j = int(s["j"])
                sd = int(s["side"])
                at = float(atr14[j])
                if not np.isfinite(at) or at <= 1e-12:
                    continue
                ret10 = (float(sd) * (c[j + 10] - c[j]) - pure_2t_px) / at
                ret20 = (float(sd) * (c[j + 20] - c[j]) - pure_2t_px) / at
                flags = {fk: bool(ded_by_side[sd][fk][j]) for fk in FLAG_KEYS}
                signals[pool_name].append({
                    "sym": sym,
                    "tf": tf,
                    "is_big_tf": tf in BIG_TFS,
                    "j": j,
                    "side": sd,
                    "entry_ts": int(times_c[j]),
                    "ret10_a": float(ret10),
                    "ret20_a": float(ret20),
                    "flags": flags,
                })

        _record(routed_sigs, "ROUTED_v2")
        _record(evo_f3, "EVO3_v2_F3")

        if tf in BIG_TFS:
            orb_ctx = precompute_orbit2035_lead_reentry_context(o, h, l, c)
            orb_sigs = _in_win(scan_orbit2035_lead_reentry_both_sides(orb_ctx, tick=tick))
            _record(orb_sigs, "ORBIT2035")

    return {"ortho": dict(ortho_counts), "signals": signals}


def _summarize_pool(sigs: List[Dict[str, Any]]) -> Dict[str, Any]:
    n = len(sigs)
    if n == 0:
        return {"n": 0}
    base20 = float(np.mean([s["ret20_a"] for s in sigs]))
    base10 = float(np.mean([s["ret10_a"] for s in sigs]))

    def _mean(sub: List[Dict[str, Any]], k: str = "ret20_a") -> float:
        return round(float(np.mean([x[k] for x in sub])), 4) if sub else 0.0

    rows: Dict[str, Any] = {}
    for fk in FLAG_KEYS:
        on = [s for s in sigs if s["flags"][fk]]
        off = [s for s in sigs if not s["flags"][fk]]
        on_h1 = [s for s in on if s["entry_ts"] < H2_START_TS]
        on_h2 = [s for s in on if s["entry_ts"] >= H2_START_TS]
        on_sh = [s for s in on if not s["is_big_tf"]]
        on_bg = [s for s in on if s["is_big_tf"]]

        m20_on = _mean(on, "ret20_a")
        m20_off = _mean(off, "ret20_a")
        m10_on = _mean(on, "ret10_a")
        m20_h1 = _mean(on_h1, "ret20_a")
        m20_h2 = _mean(on_h2, "ret20_a")
        spread = round(m20_on - m20_off, 4)

        pass_g2 = (
            len(on) >= 50
            and (m20_on < 0.0 or spread <= -0.20)
            and (m20_h1 < 0.0 and m20_h2 < 0.0)
        )
        rows[fk] = {
            "n_on": len(on),
            "hit_pct": round(100.0 * len(on) / n, 2),
            "on_ret10_a": m10_on,
            "on_ret20_a": m20_on,
            "off_ret20_a": m20_off,
            "spread_on_minus_off": spread,
            "on_h1_ret20_a": m20_h1,
            "on_h2_ret20_a": m20_h2,
            "on_short_n": len(on_sh),
            "on_short_ret20_a": _mean(on_sh, "ret20_a"),
            "on_big_n": len(on_bg),
            "on_big_ret20_a": _mean(on_bg, "ret20_a"),
            "verdict_g2": "PASS_G2" if pass_g2 else "FAIL",
        }
    return {"n": n, "base_ret10_a": round(base10, 4), "base_ret20_a": round(base20, 4), "flags": rows}


def main() -> None:
    t0 = time.time()
    ortho_tot = defaultdict(int)
    merged_sigs: Dict[str, List[Dict[str, Any]]] = {"ROUTED_v2": [], "EVO3_v2_F3": [], "ORBIT2035": []}

    with cf.ProcessPoolExecutor(max_workers=8) as ex:
        for res in ex.map(_eval_symbol, r271.CONTRACTS_15):
            for k, v in res["ortho"].items():
                ortho_tot[k] += v
            for pn in merged_sigs:
                merged_sigs[pn].extend(res["signals"][pn])

    tot_b = max(ortho_tot["total_side_bars"], 1)
    ortho_summary: Dict[str, Any] = {
        "total_side_bars": tot_b,
        "wqp2_cov_pct": round(100.0 * ortho_tot["wqp2"] / tot_b, 2),
        "coil_cov_pct": round(100.0 * ortho_tot["coil"] / tot_b, 2),
        "f3_shield_cov_pct": round(100.0 * ortho_tot["f3_shield"] / tot_b, 2),
    }
    for fk in ("F1_Any10_20", "F2_Any10_20", "F3_Any10_20"):
        a = ortho_tot[fk]
        def _jacc(b_key: str, ab_key: str) -> float:
            b = ortho_tot[b_key]
            ab = ortho_tot[ab_key]
            u = a + b - ab
            return round(ab / u, 4) if u > 0 else 0.0
        ortho_summary[fk] = {
            "cov_pct": round(100.0 * a / tot_b, 2),
            "jacc_wqp2": _jacc("wqp2", f"{fk}_and_wqp2"),
            "jacc_coil": _jacc("coil", f"{fk}_and_coil"),
            "jacc_f3_shield": _jacc("f3_shield", f"{fk}_and_f3"),
        }

    out = {
        "updated_at": time.strftime("%Y-%m-%dT%H:%M:%S+08:00"),
        "elapsed_s": round(time.time() - t0, 2),
        "gate2A_orthogonality": ortho_summary,
        "gate2B_bare_price": {pn: _summarize_pool(merged_sigs[pn]) for pn in merged_sigs},
    }

    out_path = OUT_DIR / "run279_gate2_deduction_catchup.json"
    out_path.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"DONE Run 279 Gate 2 in {out['elapsed_s']}s | side_bars={tot_b}")
    print("=== Gate 2A Orthogonality ===")
    for fk in ("F1_Any10_20", "F2_Any10_20", "F3_Any10_20"):
        x = ortho_summary[fk]
        print(f"  {fk:12s} cov={x['cov_pct']:5.2f}% | Jacc(WQP2)={x['jacc_wqp2']:.4f} Jacc(Coil)={x['jacc_coil']:.4f} Jacc(F3)={x['jacc_f3_shield']:.4f}")
    for pn in ("ROUTED_v2", "EVO3_v2_F3", "ORBIT2035"):
        ps = out["gate2B_bare_price"][pn]
        print(f"\n=== Gate 2B {pn} (n={ps['n']}, base ret10={ps['base_ret10_a']:+.4f}A ret20={ps['base_ret20_a']:+.4f}A) ===")
        print(f"  {'Flag':20s} | {'HitN':>5s} {'Hit%':>5s} | {'ON_10A':>7s} {'ON_20A':>7s} {'OFF_20A':>7s} {'Spread':>7s} | {'H1_20A':>7s} {'H2_20A':>7s} | {'Sh_20A':>7s} {'Bg_20A':>7s} | Verdict")
        for fk in FLAG_KEYS:
            r = ps["flags"][fk]
            print(
                f"  {fk:20s} | {r['n_on']:5d} {r['hit_pct']:5.1f} | "
                f"{r['on_ret10_a']:+7.4f} {r['on_ret20_a']:+7.4f} {r['off_ret20_a']:+7.4f} {r['spread_on_minus_off']:+7.4f} | "
                f"{r['on_h1_ret20_a']:+7.4f} {r['on_h2_ret20_a']:+7.4f} | "
                f"{r['on_short_ret20_a']:+7.4f} {r['on_big_ret20_a']:+7.4f} | {r['verdict_g2']}"
            )


if __name__ == "__main__":
    main()
