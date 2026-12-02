"""Run 275 (D-78 Gate 3 Independent Sub-Ledger Sandbox):
Test strictly disjoint `EVO3_v2_F2` signals outside `F3 (SAC2|TYV)` under:
  1) `CAS3 (ma_cascade_v3)` (`All8` & `Short 3m..30m`, with `X0_StepBE` and `DS4_ProfitLock_065`)
  2) `MSA_F3 (macro_slow_arc_v1)` (`Swing 60m..1d`, with `X0_StepBE` and `DS4_ProfitLock_065`)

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
from typing import Any, Dict, List

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / "research-ui") not in sys.path:
    sys.path.insert(0, str(ROOT / "research-ui"))

import data_adapter  # noqa: E402
from quant_lib.entries.s_curve.scurve_evo3_v2 import (  # noqa: E402
    EVO3_V2_F2_C2_NOCOIL,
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
from quant_lib.regimes.macro_trend_bg_fsm.macro_trend_bg_v1 import (  # noqa: E402
    precompute_macro_trend_bg_v1_context,
    scan_macro_trend_bg_v1_for_side,
)
from quant_lib.regimes.seq_arc_cascade_fsm.seq_arc_cascade_v2 import (  # noqa: E402
    SAC2_F2_DUAL_DOME35_FAN,
    precompute_seq_arc_cascade_v2_context,
    scan_seq_arc_cascade_v2_for_side,
)
from quant_lib.regimes.trend_youth_vigor_fsm.trend_youth_vigor_v1 import (  # noqa: E402
    POOL_20_35_50,
    POOL_35_50_60,
    TYV_F2_YOUTHDIP1_VIGOR,
    precompute_trend_youth_vigor_context,
    scan_trend_youth_vigor_for_side,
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

sys.path.insert(0, str(ROOT / "quant_lib/backtests/2026-12-02_271_zero_magic_diag_ablation_exit_ag_explore"))
import run271_zero_magic_diag_ablation as r271  # noqa: E402

OUT_DIR = Path(__file__).resolve().parent
SHORT_TFS = {"3m", "5m", "10m", "30m"}
SWING_TFS = {"60m", "120m", "240m", "1d"}


def _eval_symbol(sym: str) -> Dict[str, List[Dict[str, Any]]]:
    tick = float(safe_tick(sym))
    cost_info = r271._build_cost_info(sym, tick)

    exps = [
        "CAS3_Excl_All8_X0",
        "CAS3_Excl_All8_DS4",
        "CAS3_Excl_Short_X0",
        "CAS3_Excl_Short_DS4",
        "CAS3_Excl_Swing_X0",
        "MSA_Excl_Swing_X0",
        "MSA_Excl_Swing_DS4",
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
        mbg_ctx = precompute_macro_trend_bg_v1_context(o, h, l, c, shared_prim_ctx=pctx)

        min_evo, _min_fast, enf_youth, apply_wqp = tf_shield_params(tf)

        def _sim_one(s: Dict[str, Any], pol: str, src_tag: str) -> Dict[str, Any]:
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
                "src": src_tag,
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

        for sd in (1, -1):
            evs_f2 = scan_scurve_evo3_v2_entries(
                evo3_ctx, sd, tick=tick, formulation=EVO3_V2_F2_C2_NOCOIL,
                min_stop_ticks=min_evo, enforce_youth_cap=enf_youth, apply_wqp_veto=apply_wqp,
            )
            # Exact F3 shield mask (SAC2 | TYV20 | TYV35)
            m_sac = np.asarray(
                scan_seq_arc_cascade_v2_for_side(sac2_ctx, sd, formulation=SAC2_F2_DUAL_DOME35_FAN)["is_wave12_cascade"],
                dtype=bool,
            )
            m_tyv = (
                np.asarray(scan_trend_youth_vigor_for_side(tyv_ctx, sd, scale=POOL_20_35_50, formulation=TYV_F2_YOUTHDIP1_VIGOR)["is_youth_vigor"], dtype=bool)
                | np.asarray(scan_trend_youth_vigor_for_side(tyv_ctx, sd, scale=POOL_35_50_60, formulation=TYV_F2_YOUTHDIP1_VIGOR)["is_youth_vigor"], dtype=bool)
            )
            f3_bg = m_sac | m_tyv

            cas3_act = np.asarray(scan_ma_cascade_v3_for_side(cas3_ctx, sd)["is_any_cascade_active"], dtype=bool)
            msa_f3 = np.asarray(scan_macro_trend_bg_v1_for_side(mbg_ctx, sd)["flag_msa_f3"], dtype=bool)

            for s in evs_f2:
                j = int(s["j"])
                if not (r271.WARMUP_BARS <= j < max_design_idx and r271.DESIGN_START_TS <= int(times_c[j]) <= r271.DESIGN_END_TS):
                    continue
                if f3_bg[j]:
                    continue  # Strictly disjoint from F3 (SAC2|TYV)

                if cas3_act[j]:
                    rx0 = _sim_one(s, X0_STEPBE_BASE, "CAS3_EX_F3")
                    rds4 = _sim_one(s, DS4_PROFITLOCK_065_NETPOS, "CAS3_EX_F3")
                    cands["CAS3_Excl_All8_X0"].append(rx0)
                    cands["CAS3_Excl_All8_DS4"].append(rds4)
                    if tf in SHORT_TFS:
                        cands["CAS3_Excl_Short_X0"].append(rx0)
                        cands["CAS3_Excl_Short_DS4"].append(rds4)
                    else:
                        cands["CAS3_Excl_Swing_X0"].append(rx0)

                if (tf in SWING_TFS) and msa_f3[j]:
                    cands["MSA_Excl_Swing_X0"].append(_sim_one(s, X0_STEPBE_BASE, "MSA_EX_F3"))
                    cands["MSA_Excl_Swing_DS4"].append(_sim_one(s, DS4_PROFITLOCK_065_NETPOS, "MSA_EX_F3"))

    return cands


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
        cap_lim = r271.SWING_CAP if "Swing" in k else r271.CAP_FREEBE
        suite = r271._eval_full_suite(cands, cap_limit=cap_lim)
        suite["cap_limit"] = cap_lim
        summary[k] = suite

    res = {
        "run_id": 275,
        "script_sha12": script_sha12,
        "elapsed_s": round(time.time() - t0, 2),
        "experiments": summary,
    }
    (OUT_DIR / "result.json").write_text(json.dumps(res, indent=2, ensure_ascii=False))

    brief = {
        "elapsed_s": res["elapsed_s"],
        "table": {
            k: {
                "cap_lim": v["cap_limit"],
                "unc_n": v["uncapped"]["n"],
                "unc_d57_avg": v["uncapped"]["avg_d57_r"],
                "cap_n": v["cap"]["n"],
                "wr_d57": v["cap"]["wr_d57_pct"],
                "wr_2t": v["cap"]["wr_2t_pct"],
                "sum_d57_r": v["cap"]["sum_d57_r"],
                "sum_2t_r": v["cap"]["sum_2t_r"],
                "dd_d57": v["cap"]["maxdd_d57_r"],
                "mar_d57": v["cap"]["mar_d57"],
                "h1_2t": v["cap"]["h1_2t_r"],
                "h2_2t": v["cap"]["h2_2t_r"],
                "pos_d57": v["cap"]["pos_syms_d57"],
                "med_d57": v["cap"]["sym_median_d57_r"],
                "extop2_d57": v["cap"]["ex_top2_d57_r"],
                "full_sl": v["cap"]["full_sl_pct"],
                "max_csl": v["cap"]["max_consec_full_sl"],
            }
            for k, v in summary.items()
        },
    }
    print(json.dumps(brief, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
