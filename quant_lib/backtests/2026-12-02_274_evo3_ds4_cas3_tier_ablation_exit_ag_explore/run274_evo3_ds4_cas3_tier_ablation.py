"""Run 274 (Gate 3 Single-Variable Ablation): `CAS3` tiering inside `EVO3_v2_F3 × DS4` to test 15-symbol breadth lift.

Design_2025_2026 ONLY (`15` standard contracts ex-au/ag × `8` active TFs ex-15m).
Val_Look=0, MT4_Look=0. Zero edits to frozen modules or `live_monitor/`.
"""
from __future__ import annotations

import concurrent.futures as cf
import hashlib
import json
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Sequence

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / "research-ui") not in sys.path:
    sys.path.insert(0, str(ROOT / "research-ui"))

import data_adapter  # noqa: E402
from quant_lib.backtests import __name__ as _qbt  # noqa: F401,E402
from quant_lib.entries.s_curve.scurve_evo3_v2 import (  # noqa: E402
    EVO3_V2_F3_SHIELDED_HIGHWR,
    precompute_scurve_evo3_v2_context,
    scan_scurve_evo3_v2_entries,
)
from quant_lib.entries.s_curve.v1_core import safe_tick  # noqa: E402
from quant_lib.exits.dualspeed_rail_fast_exit.dualspeed_rail_fast_exit_v3 import (  # noqa: E402
    DS4_PROFITLOCK_065_NETPOS,
    X0_STEPBE_BASE,
    precompute_dualspeed_exit_v3_context,
    simulate_dualspeed_exit_v3_causal,
)
from quant_lib.regimes.box_ma_compression_fsm.box_ma_comp_v1 import (  # noqa: E402
    precompute_box_ma_comp_context,
)
from quant_lib.regimes.ma_cascade_progression_fsm.ma_cascade_v3 import (  # noqa: E402
    precompute_ma_cascade_v3_context,
    scan_ma_cascade_v3_for_side,
)
from quant_lib.regimes.ma_primitives import precompute_ma_primitives_context  # noqa: E402
from quant_lib.regimes.seq_arc_cascade_fsm.seq_arc_cascade_v2 import (  # noqa: E402
    precompute_seq_arc_cascade_v2_context,
)
from quant_lib.regimes.trend_youth_vigor_fsm.trend_youth_vigor_v1 import (  # noqa: E402
    precompute_trend_youth_vigor_context,
)
from quant_lib.regimes.window_queue_pinch_fsm.window_queue_pinch_v1 import (  # noqa: E402
    precompute_window_queue_pinch_context,
)
from quant_lib.regimes.window_queue_pinch_fsm.window_queue_pinch_v2 import (  # noqa: E402
    precompute_window_queue_pinch_v2_context,
)
from quant_lib.strategies.highwr_evo3_icr_scs_dualspeed_v1 import (  # noqa: E402
    tf_shield_params,
)

# Import exact Run 271 portfolio simulator & cost constants for 0.0000R reconciliation
sys.path.insert(0, str(ROOT / "quant_lib/backtests/2026-12-02_271_zero_magic_diag_ablation_exit_ag_explore"))
import run271_zero_magic_diag_ablation as r271  # noqa: E402

OUT_DIR = Path(__file__).resolve().parent


def _eval_symbol(sym: str) -> Dict[str, Any]:
    tick = float(safe_tick(sym))
    cost_info = r271._build_cost_info(sym, tick)

    exps = [
        "B0_Base_EVO3_DS4",
        "T1_CAS3_Active",
        "T2_CAS3_Fresh",
        "T3_CAS3_NoLateExhaust",
        "T4_TierExit_CAS3_X0_Else_DS4",
        "T5_Ref_EVO3_X0_CAS3_Active",
        "Vetoed_NonCAS3_DS4",
        "Vetoed_LateExhaust_DS4",
    ]
    cands: Dict[str, List[Dict[str, Any]]] = {k: [] for k in exps}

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
        cas3_ctx = precompute_ma_cascade_v3_context(o, h, l, c)
        cas3_by_sd = {
            1: scan_ma_cascade_v3_for_side(cas3_ctx, 1),
            -1: scan_ma_cascade_v3_for_side(cas3_ctx, -1),
        }

        min_evo, _min_fast, enf_youth, apply_wqp = tf_shield_params(tf)
        evo_f3: List[Dict[str, Any]] = []
        for sd in (1, -1):
            evo_f3.extend(
                scan_scurve_evo3_v2_entries(
                    evo3_ctx,
                    sd,
                    tick=tick,
                    formulation=EVO3_V2_F3_SHIELDED_HIGHWR,
                    min_stop_ticks=min_evo,
                    enforce_youth_cap=enf_youth,
                    apply_wqp_veto=apply_wqp,
                )
            )
        evo_f3 = [
            s for s in evo_f3
            if r271.WARMUP_BARS <= int(s["j"]) < max_design_idx
            and r271.DESIGN_START_TS <= int(times_c[int(s["j"])]) <= r271.DESIGN_END_TS
        ]

        def _sim_one(s: Dict[str, Any], pol: str) -> Dict[str, Any]:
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
            return {
                "sym": sym,
                "tf": tf,
                "tf_prio": r271.TF_PRIO[tf],
                "j": j,
                "side": sd,
                "src": "EVO3",
                "src_rank": 0,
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
                "exit_reason": str(sr["exit_reason"]),
            }

        for s in evo_f3:
            j = int(s["j"])
            sd = int(s["side"])
            cas_act = bool(cas3_by_sd[sd]["is_any_cascade_active"][j])
            cas_fresh = bool(cas3_by_sd[sd]["is_fresh_cascade"][j])
            cas_late = bool(cas3_by_sd[sd]["is_late_exhaust"][j])

            rec_ds4 = _sim_one(s, DS4_PROFITLOCK_065_NETPOS)
            cands["B0_Base_EVO3_DS4"].append(rec_ds4)

            if cas_act:
                cands["T1_CAS3_Active"].append(rec_ds4)
                rec_x0 = _sim_one(s, X0_STEPBE_BASE)
                cands["T4_TierExit_CAS3_X0_Else_DS4"].append(rec_x0)
                cands["T5_Ref_EVO3_X0_CAS3_Active"].append(rec_x0)
            else:
                cands["Vetoed_NonCAS3_DS4"].append(rec_ds4)
                cands["T4_TierExit_CAS3_X0_Else_DS4"].append(rec_ds4)

            if cas_fresh:
                cands["T2_CAS3_Fresh"].append(rec_ds4)

            if not cas_late:
                cands["T3_CAS3_NoLateExhaust"].append(rec_ds4)
            else:
                cands["Vetoed_LateExhaust_DS4"].append(rec_ds4)

    return cands


def _extra_sniper_metrics(trades: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    if not trades:
        return {"full_sl_pct": 0.0, "max_consec_sl": 0, "pos_syms_d57": 0, "med_sym_d57": 0.0, "extop2_d57": 0.0}
    ts = sorted(trades, key=lambda x: (int(x["entry_close_ts"]), x["sym"], x["tf"]))
    full_sl = [1 if str(t["exit_reason"]) == "stop_loss" else 0 for t in ts]
    max_cs, cur = 0, 0
    for f in full_sl:
        if f:
            cur += 1
            if cur > max_cs:
                max_cs = cur
        else:
            cur = 0
    by_sym_d57: Dict[str, float] = {s: 0.0 for s in r271.SYMBOLS_15}
    for t in ts:
        by_sym_d57[t["sym"]] = by_sym_d57.get(t["sym"], 0.0) + float(t["net_d57_r"])
    vals = sorted(by_sym_d57.values())
    pos_d57 = sum(1 for v in vals if v > 0.0)
    med_d57 = float(np.median(vals))
    extop2_d57 = float(sum(vals[:-2])) if len(vals) > 2 else float(sum(vals))
    return {
        "full_sl_pct": round(sum(full_sl) / len(full_sl) * 100.0, 2),
        "max_consec_sl": int(max_cs),
        "pos_syms_d57": int(pos_d57),
        "med_sym_d57": round(med_d57, 2),
        "extop2_d57": round(extop2_d57, 2),
        "by_sym_d57": {k.split("@")[-1]: round(v, 2) for k, v in sorted(by_sym_d57.items())},
    }


def main() -> None:
    t0 = time.time()
    script_sha12 = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()[:12]

    all_cands: Dict[str, List[Dict[str, Any]]] = {}
    with cf.ProcessPoolExecutor(max_workers=8) as ex:
        futs = [ex.submit(_eval_symbol, sym) for sym in r271.CONTRACTS_15]
        for f in cf.as_completed(futs):
            part = f.result()
            for k, v in part.items():
                all_cands.setdefault(k, []).extend(v)

    summary = {}
    for k, cands in all_cands.items():
        if k.startswith("Vetoed_"):
            unc = r271._summarize_trades(cands)
            summary[k] = {"uncapped": unc}
        else:
            suite = r271._eval_full_suite(cands, cap_limit=r271.CAP_FREEBE)
            summary[k] = suite

    b0_cap = summary["B0_Base_EVO3_DS4"]["cap"]
    recon_diff_2t = round(abs(b0_cap["sum_2t_r"] - 219.33), 4)
    recon_diff_d57 = round(abs(b0_cap["sum_d57_r"] - 269.54), 4)

    res = {
        "run_id": 274,
        "script_sha12": script_sha12,
        "elapsed_s": round(time.time() - t0, 2),
        "baseline_recon_diff_2t": recon_diff_2t,
        "baseline_recon_diff_d57": recon_diff_d57,
        "experiments": summary,
    }
    (OUT_DIR / "result.json").write_text(json.dumps(res, indent=2, ensure_ascii=False))

    brief = {
        "elapsed_s": res["elapsed_s"],
        "recon_diff": {"2t": recon_diff_2t, "d57": recon_diff_d57},
        "cap8_table": {
            k: v["cap"]
            for k, v in summary.items() if not k.startswith("Vetoed_")
        },
        "vetoed_uncapped": {
            k: v["uncapped"]
            for k, v in summary.items() if k.startswith("Vetoed_")
        },
    }
    print(json.dumps(brief, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
