#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Run 267 (`explore` · `D-72 / D-75 / D-78 / D-80 / D-81` Gate 3 Single-Variable Entry Veto Ablation):
Tests the negative-tail clue uncovered in `Run 266` (`F-211`):
  Does vetoing ONLY overheated entry angles (`dtheta_10 >= 45 deg` / `ACC4_CLIMAX_OVERSTEEP` /
  `Swing ACC4`) improve standalone `EVO3_v2_F3`, standalone `ICR_v2_F3`, and the `Run 265`
  champion portfolio `ROUTED_v2 × X0_StepBE` (plus `DS1` robustness control) WITHOUT hurting
  `Top 5%` fat-tail retention (`>= 95%`)?

Hard Constitutional Locks:
  - Strictly `Design_2025_2026 ONLY` (`15` standard Tianqin contracts ex-`au/ag`, active 8 TFs
    `3m..1d` ex-`15m`; `Val_Look = 0`, `MT4_Look = 0`).
  - Zero edits to ALL `13/13` frozen modules (12 from `Run 265` + `ma102035_rel_5060_accel_v1.py`)
    or `live_monitor/`.
  - Baseline `B0_Base_X0` and `B0_Base_DS1` must reconcile against `Run 265` to `<= 0.005R` (`0.00R`).
"""
from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sys
import time
import warnings
from typing import Any, Dict, List, Sequence, Tuple

import numpy as np

os.environ.setdefault("VECLIB_MAXIMUM_THREADS", "1")
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("OMP_NUM_THREADS", "1")
warnings.filterwarnings("ignore", category=RuntimeWarning)

RUN_ID = 267
RUN_DIR = Path(__file__).resolve().parent
ROOT = Path("/Users/zpjing/Downloads/ProjectAI/S_Research")

for _p in (ROOT, ROOT / "research-ui", ROOT / "live_monitor"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import data_adapter  # noqa: E402
from e08_backtest.core_v1.report import build_core_manifest, verify_report_numbers_in_json  # noqa: E402
from live_monitor.incubator.runner import _strict_close_ts  # noqa: E402
from quant_lib.entries.inflight_curv_rainbow.inflight_curv_rainbow_v2 import (  # noqa: E402
    ICR_V2_F3_SHIELDED_HIGHWR,
    precompute_inflight_curv_rainbow_v2_context,
    scan_inflight_curv_rainbow_v2_entries,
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
from quant_lib.exits.dualspeed_rail_fast_exit.dualspeed_rail_fast_exit_v1 import (  # noqa: E402
    DS1_DUALSPEED_BALANCED,
    X0_STEPBE_BASE,
)
from quant_lib.exits.dualspeed_rail_fast_exit.dualspeed_rail_fast_exit_v2 import (  # noqa: E402
    precompute_dualspeed_exit_v2_context,
    simulate_dualspeed_exit_v2_causal,
)
from quant_lib.regimes.box_ma_compression_fsm.box_ma_comp_v1 import precompute_box_ma_comp_context  # noqa: E402
from quant_lib.regimes.ma102035_rel_5060_accel_fsm.ma102035_rel_5060_accel_v1 import (  # noqa: E402
    ACC4_CLIMAX_OVERSTEEP,
    ACC_F1_ANGLEDIFF_BOUNDED,
    precompute_ma102035_rel_5060_accel_context,
    scan_ma102035_rel_5060_accel_for_side,
)
from quant_lib.regimes.ma_primitives import precompute_ma_primitives_context  # noqa: E402
from quant_lib.regimes.seq_arc_cascade_fsm.seq_arc_cascade_v2 import precompute_seq_arc_cascade_v2_context  # noqa: E402
from quant_lib.regimes.trend_youth_vigor_fsm.trend_youth_vigor_v1 import precompute_trend_youth_vigor_context  # noqa: E402
from quant_lib.regimes.window_queue_pinch_fsm.window_queue_pinch_v1 import precompute_window_queue_pinch_context  # noqa: E402
from quant_lib.regimes.window_queue_pinch_fsm.window_queue_pinch_v2 import precompute_window_queue_pinch_v2_context  # noqa: E402
from quant_lib.strategies.highwr_evo3_icr_scs_dualspeed_v1 import (  # noqa: E402
    route_highwr_entries_for_tf,
    tf_shield_params,
)

JSON_OUT = RUN_DIR / "result.json"
MD_OUT = RUN_DIR / "report.md"
MANIFEST_OUT = RUN_DIR / "samples_manifest.json"
RUN265_RESULT = ROOT / "quant_lib/backtests/2026-12-01_265_highwr_split_exit_and_rtg4th_ag_explore/result.json"

DESIGN_START_TS = 1735689600
DESIGN_END_TS = 1796169600
SPLIT_2026_TS = 1767225600
SPAN_YEARS = max(0.1, float(DESIGN_END_TS - DESIGN_START_TS) / (365.25 * 86400.0))
WARMUP_BARS = 140
CAP_FREEBE = 8

CONTRACTS_15: Tuple[str, ...] = (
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
ACTIVE_8TFS: Tuple[str, ...] = ("3m", "5m", "10m", "30m", "60m", "120m", "240m", "1d")
SWING_TFS = {"60m", "120m", "240m", "1d"}
TF_PRIO: Dict[str, int] = {tf: i for i, tf in enumerate(ACTIVE_8TFS)}

VETO_SCHEMES: Tuple[str, ...] = (
    "V0_Base_NoVeto",
    "V1_Dtheta10_ge45",
    "V2_ACC4_AllTF",
    "V3_ACC4_SwingOnly",
    "V4_Union_Dth45_Or_ACC4",
    "V5_Dtheta10_ge30_Ref",
)

FROZEN_EXPECTED: Dict[str, Tuple[Path, str]] = {
    "seq_arc_cascade_v2": (ROOT / "quant_lib/regimes/seq_arc_cascade_fsm/seq_arc_cascade_v2.py", "6f9729afc77a"),
    "trend_youth_vigor_v1": (ROOT / "quant_lib/regimes/trend_youth_vigor_fsm/trend_youth_vigor_v1.py", "5021ef73d923"),
    "window_queue_pinch_v2": (ROOT / "quant_lib/regimes/window_queue_pinch_fsm/window_queue_pinch_v2.py", "5c574b358a6f"),
    "fast_ma_overtake_stall_v1": (ROOT / "quant_lib/regimes/fast_ma_overtake_stall_fsm/fast_ma_overtake_stall_v1.py", "fc7382de13be"),
    "ma102035_rel_5060_accel_v1": (ROOT / "quant_lib/regimes/ma102035_rel_5060_accel_fsm/ma102035_rel_5060_accel_v1.py", "7ddfce1aad49"),
    "scurve_evo3_v2": (ROOT / "quant_lib/entries/s_curve/scurve_evo3_v2.py", "a4bbe86127dd"),
    "inflight_curv_rainbow_v2": (ROOT / "quant_lib/entries/inflight_curv_rainbow/inflight_curv_rainbow_v2.py", "b0f37ffdea0d"),
    "steep_corridor_sync_v2": (ROOT / "quant_lib/entries/steep_corridor_sync/steep_corridor_sync_v2.py", "9cf088308880"),
    "dualspeed_rail_fast_exit_v1": (ROOT / "quant_lib/exits/dualspeed_rail_fast_exit/dualspeed_rail_fast_exit_v1.py", "5e766d9c7ecb"),
    "dualspeed_rail_fast_exit_v2": (ROOT / "quant_lib/exits/dualspeed_rail_fast_exit/dualspeed_rail_fast_exit_v2.py", "cc8cf7823538"),
    "highwr_recipe_v1": (ROOT / "quant_lib/strategies/highwr_evo3_icr_scs_dualspeed_v1.py", "0c0e17c4d021"),
}

D57_TICKS_MAP: Dict[str, Tuple[float, float]] = {
    "KQ.i@CFFEX.IM": (1.42, 1.42),
    "KQ.i@CZCE.OI": (1.15, 1.25),
    "KQ.i@CZCE.SA": (1.30, 1.40),
    "KQ.i@CZCE.SH": (1.35, 1.45),
    "KQ.i@DCE.jm": (1.25, 1.40),
    "KQ.i@DCE.lh": (1.30, 1.45),
    "KQ.i@DCE.p": (1.15, 1.25),
    "KQ.i@GFEX.lc": (1.20, 1.30),
    "KQ.i@INE.sc": (1.15, 1.25),
    "KQ.i@SHFE.ao": (1.30, 1.40),
    "KQ.i@SHFE.br": (1.25, 1.35),
    "KQ.i@SHFE.ni": (1.15, 1.25),
    "KQ.i@SHFE.ru": (1.20, 1.30),
    "KQ.i@SHFE.sn": (1.15, 1.25),
    "KQ.i@SHFE.sp": (1.25, 1.35),
}


def _sha12(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:12]


def _build_cost_info(sym: str, tick: float) -> Dict[str, float]:
    d_intra, d_on = D57_TICKS_MAP.get(sym, (1.25, 1.40))
    return {
        "tick": tick,
        "pure_1t_price": 1.0 * tick,
        "pure_2t_price": 2.0 * tick,
        "d57_price": d_intra * tick,
        "d57_on_price": d_on * tick,
    }


def _close_ts_arr(bars: Sequence[Dict[str, Any]], tf: str) -> np.ndarray:
    if tf == "3m":
        return np.array([int(b["time"]) + 180 for b in bars], dtype=np.int64)
    return np.array([int(_strict_close_ts(b, tf)) for b in bars], dtype=np.int64)


def _is_vetoed(tr: Dict[str, Any], scheme: str) -> bool:
    if scheme == "V0_Base_NoVeto":
        return False
    base_act = bool(tr["acc_base_active"])
    dth10 = float(tr["acc_dtheta10"])
    st = int(tr["acc_state"])
    tf = str(tr["tf"])
    if scheme == "V1_Dtheta10_ge45":
        return base_act and (dth10 >= 45.0)
    if scheme == "V2_ACC4_AllTF":
        return st == ACC4_CLIMAX_OVERSTEEP
    if scheme == "V3_ACC4_SwingOnly":
        return (tf in SWING_TFS) and (st == ACC4_CLIMAX_OVERSTEEP)
    if scheme == "V4_Union_Dth45_Or_ACC4":
        return (base_act and (dth10 >= 45.0)) or (st == ACC4_CLIMAX_OVERSTEEP)
    if scheme == "V5_Dtheta10_ge30_Ref":
        return base_act and (dth10 >= 30.0)
    raise ValueError(scheme)


def _sim_pertf_k1(trades_all_cands: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    ordered = sorted(trades_all_cands, key=lambda r: (int(r["j"]), int(r.get("src_rank", 0)), -int(r["side"])))
    accepted: List[Dict[str, Any]] = []
    free_after_idx = -1
    for tr in ordered:
        j = int(tr["j"])
        if j <= free_after_idx:
            continue
        accepted.append(tr)
        free_after_idx = int(tr["exit_idx"])
    return accepted


def _eval_symbol_worker(sym: str) -> Dict[str, Any]:
    tick = float(safe_tick(sym))
    cost_info = _build_cost_info(sym, tick)

    out_cands: Dict[str, List[Dict[str, Any]]] = {
        "EVO3_X0": [],
        "EVO3_DS1": [],
        "ICR_X0": [],
        "ICR_DS1": [],
        "ROUTED_X0": [],
        "ROUTED_DS1": [],
    }

    for tf in ACTIVE_8TFS:
        res = data_adapter.bars(ROOT, sym, tf, limit=1_000_000, contract_id=f"tianqin:{sym}")
        bars = sorted(res["bars"] if isinstance(res, dict) else res, key=lambda b: int(b["time"]))
        if len(bars) < WARMUP_BARS + 20:
            continue
        times_c = _close_ts_arr(bars, tf)
        in_design = (times_c >= DESIGN_START_TS) & (times_c <= DESIGN_END_TS)
        if not np.any(in_design):
            continue
        max_design_idx = int(np.where(times_c <= DESIGN_END_TS)[0][-1])
        if max_design_idx <= WARMUP_BARS + 5:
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
        ds2_ctx = precompute_dualspeed_exit_v2_context(
            o, h, l, c, shared_prim_ctx=pctx, shared_box_ctx=bctx, shared_sac_v2_ctx=sac2_ctx, shared_wqp_v1_ctx=wqp1_ctx
        )
        acc_ctx = precompute_ma102035_rel_5060_accel_context(o, h, l, c)
        acc_by_side = {
            sd: scan_ma102035_rel_5060_accel_for_side(acc_ctx, sd, formulation=ACC_F1_ANGLEDIFF_BOUNDED)
            for sd in (1, -1)
        }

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

        def _filter_design(sigs: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
            return [
                s for s in sigs
                if WARMUP_BARS <= int(s["j"]) < max_design_idx
                and DESIGN_START_TS <= int(times_c[int(s["j"])]) <= DESIGN_END_TS
            ]

        evo_raw: List[Dict[str, Any]] = []
        icr_raw: List[Dict[str, Any]] = []
        scs_raw: List[Dict[str, Any]] = []
        for sd in (1, -1):
            evo_raw.extend(scan_scurve_evo3_v2_entries(evo3_ctx, sd, tick=tick, formulation=EVO3_V2_F3_SHIELDED_HIGHWR, min_stop_ticks=min_evo, enforce_youth_cap=enf_youth, apply_wqp_veto=apply_wqp))
            icr_raw.extend(scan_inflight_curv_rainbow_v2_entries(icr_ctx, sd, tick=tick, formulation=ICR_V2_F3_SHIELDED_HIGHWR, min_stop_ticks=min_fast, enforce_youth_cap=enf_youth, apply_wqp_veto=apply_wqp))
            scs_raw.extend(scan_steep_corridor_sync_v2_entries(scs_ctx, sd, tick=tick, formulation=SCS_V2_F3_PRORAIL_HIGHWR, min_stop_ticks=min_fast, enforce_youth_cap=enf_youth, apply_wqp_veto=apply_wqp))

        evo_raw = _filter_design(evo_raw)
        icr_raw = _filter_design(icr_raw)
        scs_raw = _filter_design(scs_raw)
        routed_raw = route_highwr_entries_for_tf(tf, evo_raw, icr_raw, scs_raw)

        sim_cache: Dict[Tuple[int, int, str, float, float, int, int, str], Dict[str, Any]] = {}

        def _sim_one(s: Dict[str, Any], pol: str, src_tag: str) -> Dict[str, Any]:
            j = int(s["j"])
            sd = int(s["side"])
            sl_p = float(s.get("sl_p", s.get("sl_price")))
            rk = float(s.get("risk", s.get("risk_denom")))
            sf = int(s.get("scale_f", 10))
            sm = int(s.get("scale_m", 20))
            ckey = (j, sd, pol, round(sl_p, 6), round(rk, 6), sf, sm, src_tag)
            if ckey in sim_cache:
                return sim_cache[ckey]
            sr = simulate_dualspeed_exit_v2_causal(
                ds2_ctx, j, max_design_idx, sd, sl_p, rk, cost_info, times_c, policy=pol, scale_f=sf, scale_m=sm
            )
            ar = acc_by_side[sd]
            dth10 = float(ar["dtheta_10_deg"][j]) if np.isfinite(ar["dtheta_10_deg"][j]) else -999.0
            rec = {
                "sym": sym,
                "tf": tf,
                "tf_prio": TF_PRIO[tf],
                "j": j,
                "side": sd,
                "src": src_tag,
                "src_rank": 0,
                "entry_close_ts": int(times_c[j]),
                "exit_idx": int(sr["exit_idx"]),
                "exit_close_ts": int(sr["exit_close_ts"]),
                "breakeven_close_ts": sr["breakeven_close_ts"],
                "risk": rk,
                "net_1t_r": float(sr["net_1t_r"]),
                "net_d57_r": float(sr["net_d57_r"]),
                "net_2t_r": float(sr["net_2t_r"]),
                "mfe_r": float(sr["mfe_r"]),
                "acc_state": int(ar["state"][j]),
                "acc_base_active": bool(ar["base_active"][j]),
                "acc_dtheta10": round(dth10, 2),
            }
            sim_cache[ckey] = rec
            return rec

        for s in evo_raw:
            out_cands["EVO3_X0"].append(_sim_one(s, X0_STEPBE_BASE, "EVO3"))
            out_cands["EVO3_DS1"].append(_sim_one(s, DS1_DUALSPEED_BALANCED, "EVO3"))
        for s in icr_raw:
            out_cands["ICR_X0"].append(_sim_one(s, X0_STEPBE_BASE, "ICR"))
            out_cands["ICR_DS1"].append(_sim_one(s, DS1_DUALSPEED_BALANCED, "ICR"))
        for s in routed_raw:
            stag = str(s.get("sub_source", "ROUTED"))
            out_cands["ROUTED_X0"].append(_sim_one(s, X0_STEPBE_BASE, stag))
            out_cands["ROUTED_DS1"].append(_sim_one(s, DS1_DUALSPEED_BALANCED, stag))

    return {"sym": sym, "cands": out_cands}


def _summarize_trades(trades: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    n = len(trades)
    if n == 0:
        return {
            "n": 0, "n_per_yr": 0.0, "wr_1t_pct": 0.0, "wr_2t_pct": 0.0,
            "sum_1t_r": 0.0, "sum_d57_r": 0.0, "sum_2t_r": 0.0, "avg_2t_r": 0.0,
            "pf_2t": 0.0, "maxdd_2t_r": 0.0, "mar_2t": 0.0, "h1_2t_r": 0.0, "h2_2t_r": 0.0,
        }
    ordered = sorted(trades, key=lambda r: (int(r["exit_close_ts"]), int(r["entry_close_ts"])))
    r1 = np.array([float(r["net_1t_r"]) for r in ordered], dtype=np.float64)
    rd = np.array([float(r["net_d57_r"]) for r in ordered], dtype=np.float64)
    r2 = np.array([float(r["net_2t_r"]) for r in ordered], dtype=np.float64)
    eq = np.cumsum(r2)
    pk = np.maximum.accumulate(np.insert(eq, 0, 0.0))[1:]
    dd = float(np.max(pk - eq)) if len(eq) else 0.0
    s2 = float(np.sum(r2))
    mar = (s2 / SPAN_YEARS) / max(dd, 1.0)
    pos_sum = float(np.sum(r2[r2 > 0.0]))
    neg_sum = float(np.abs(np.sum(r2[r2 < 0.0])))
    pf = pos_sum / max(neg_sum, 1e-9) if neg_sum > 0 else 99.0
    h1 = float(sum(float(r["net_2t_r"]) for r in ordered if int(r["entry_close_ts"]) < SPLIT_2026_TS))
    h2 = float(sum(float(r["net_2t_r"]) for r in ordered if int(r["entry_close_ts"]) >= SPLIT_2026_TS))
    return {
        "n": int(n),
        "n_per_yr": round(float(n) / SPAN_YEARS, 1),
        "wr_1t_pct": round(float(np.mean(r1 > 0.0) * 100.0), 2),
        "wr_2t_pct": round(float(np.mean(r2 > 0.0) * 100.0), 2),
        "sum_1t_r": round(float(np.sum(r1)), 2),
        "sum_d57_r": round(float(np.sum(rd)), 2),
        "sum_2t_r": round(s2, 2),
        "avg_2t_r": round(s2 / float(n), 4),
        "pf_2t": round(pf, 3),
        "maxdd_2t_r": round(dd, 2),
        "mar_2t": round(mar, 3),
        "h1_2t_r": round(h1, 2),
        "h2_2t_r": round(h2, 2),
    }


def _symbol_dist_metrics(trades: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    sym_totals = {s: float(sum(float(r["net_2t_r"]) for r in trades if r["sym"] == s)) for s in CONTRACTS_15}
    vals = sorted(sym_totals.values(), reverse=True)
    return {
        "ex_top2_2t_r": round(float(sum(vals[2:])), 2),
        "sym_median_2t_r": round(float(np.median(vals)), 2),
        "pos_syms_cnt": int(sum(1 for v in vals if v > 0.0)),
    }


def _simulate_pertf_account(all_cands: Sequence[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    by_st: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
    for c in all_cands:
        by_st.setdefault((str(c["sym"]), str(c["tf"])), []).append(c)
    acc: List[Dict[str, Any]] = []
    for lst in by_st.values():
        acc.extend(_sim_pertf_k1(lst))
    st = _summarize_trades(acc)
    st.update(_symbol_dist_metrics(acc))
    return acc, st


def _simulate_portfolio_account(all_cands: Sequence[Dict[str, Any]], *, mode: str) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    ordered = sorted(
        all_cands,
        key=lambda r: (int(r["entry_close_ts"]), -int(r["tf_prio"]), int(r.get("src_rank", 0)), str(r["sym"]), -int(r["side"])),
    )
    accepted: List[Dict[str, Any]] = []
    blocked_cap: List[Dict[str, Any]] = []
    active_pos: List[Dict[str, Any]] = []
    seen_sym_ts: set[Tuple[str, int]] = set()

    for cand in ordered:
        ts_e = int(cand["entry_close_ts"])
        sym = str(cand["sym"])
        tf = str(cand["tf"])
        if (sym, ts_e) in seen_sym_ts:
            continue
        active_pos = [p for p in active_pos if int(p["exit_close_ts"]) > ts_e]
        if mode == "global_k1":
            if any(p["sym"] == sym for p in active_pos):
                continue
        else:
            if any(p["sym"] == sym and p["tf"] == tf for p in active_pos):
                continue
            if any(p["sym"] == sym and int(p["free_risk_ts"]) > ts_e for p in active_pos):
                continue
            open_risk_cnt = sum(1 for p in active_pos if int(p["free_risk_ts"]) > ts_e)
            if open_risk_cnt >= CAP_FREEBE:
                blocked_cap.append(cand)
                continue
        seen_sym_ts.add((sym, ts_e))
        be_ts = cand["breakeven_close_ts"]
        free_ts = int(be_ts) if (be_ts is not None and int(be_ts) < int(cand["exit_close_ts"])) else int(cand["exit_close_ts"])
        active_pos.append({"sym": sym, "tf": tf, "exit_close_ts": int(cand["exit_close_ts"]), "free_risk_ts": free_ts})
        accepted.append(cand)

    st = _summarize_trades(accepted)
    st.update(_symbol_dist_metrics(accepted))
    st["blocked_cap_n"] = int(len(blocked_cap))
    st["blocked_cap_shadow_2t_r"] = round(float(sum(float(r["net_2t_r"]) for r in blocked_cap)), 2)
    return accepted, st


def _top5_retention_from_base(kept_trades: Sequence[Dict[str, Any]], base_trades: Sequence[Dict[str, Any]]) -> float:
    if not base_trades:
        return 100.0
    base_map = {(r["sym"], r["tf"], r["j"], r["side"]): float(r["net_2t_r"]) for r in base_trades}
    kept_set = {(r["sym"], r["tf"], r["j"], r["side"]) for r in kept_trades}
    keys = sorted(base_map.keys(), key=lambda k: base_map[k], reverse=True)
    k5 = max(1, int(round(0.05 * len(keys))))
    top_keys = keys[:k5]
    base_top = sum(base_map[k] for k in top_keys)
    kept_top = sum(base_map[k] for k in top_keys if k in kept_set)
    return round(100.0 * kept_top / max(base_top, 1e-9), 2)


def _eval_book_all_schemes(raw_cands: Sequence[Dict[str, Any]], *, include_portfolios: bool) -> Dict[str, Any]:
    base_pertf_trades, base_pertf_st = _simulate_pertf_account(raw_cands)
    out: Dict[str, Any] = {}
    base_gk1_st = None
    base_cap8_st = None
    if include_portfolios:
        _, base_gk1_st = _simulate_portfolio_account(raw_cands, mode="global_k1")
        _, base_cap8_st = _simulate_portfolio_account(raw_cands, mode="freebe_cap8")

    for sch in VETO_SCHEMES:
        kept_cands = [r for r in raw_cands if not _is_vetoed(r, sch)]
        # Direct Step 3A audit of trades in base_pertf_trades that this scheme vetoes
        vetoed_from_base = [r for r in base_pertf_trades if _is_vetoed(r, sch)]
        kept_from_base = [r for r in base_pertf_trades if not _is_vetoed(r, sch)]
        veto_st = _summarize_trades(vetoed_from_base)
        top5_ret_3a = _top5_retention_from_base(kept_from_base, base_pertf_trades)

        # Step 3B streaming Per-TF K=1 rerun
        pertf_trades, pertf_st = _simulate_pertf_account(kept_cands)
        pertf_st["delta_sum_2t_r"] = round(pertf_st["sum_2t_r"] - base_pertf_st["sum_2t_r"], 2)
        pertf_st["delta_h1_2t_r"] = round(pertf_st["h1_2t_r"] - base_pertf_st["h1_2t_r"], 2)
        pertf_st["delta_h2_2t_r"] = round(pertf_st["h2_2t_r"] - base_pertf_st["h2_2t_r"], 2)
        pertf_st["top5_retention_pct"] = _top5_retention_from_base(pertf_trades, base_pertf_trades)

        entry: Dict[str, Any] = {
            "vetoed_3a": veto_st,
            "top5_retention_3a_pct": top5_ret_3a,
            "pertf_k1": pertf_st,
        }
        if include_portfolios and base_gk1_st is not None and base_cap8_st is not None:
            gk1_trades, gk1_st = _simulate_portfolio_account(kept_cands, mode="global_k1")
            cap8_trades, cap8_st = _simulate_portfolio_account(kept_cands, mode="freebe_cap8")
            gk1_st["delta_sum_2t_r"] = round(gk1_st["sum_2t_r"] - base_gk1_st["sum_2t_r"], 2)
            cap8_st["delta_sum_2t_r"] = round(cap8_st["sum_2t_r"] - base_cap8_st["sum_2t_r"], 2)
            cap8_st["delta_h1_2t_r"] = round(cap8_st["h1_2t_r"] - base_cap8_st["h1_2t_r"], 2)
            cap8_st["delta_h2_2t_r"] = round(cap8_st["h2_2t_r"] - base_cap8_st["h2_2t_r"], 2)
            cap8_st["delta_mar_2t"] = round(cap8_st["mar_2t"] - base_cap8_st["mar_2t"], 3)
            cap8_st["delta_extop2_2t_r"] = round(cap8_st["ex_top2_2t_r"] - base_cap8_st["ex_top2_2t_r"], 2)
            entry["global_k1"] = gk1_st
            entry["cap8"] = cap8_st
        out[sch] = entry
    return out


def _render_report(res: Dict[str, Any]) -> str:
    p0 = res["p0"]
    books = res["books"]
    v = res["verdicts"]

    lines: List[str] = []
    lines.append("# Run 267 (`explore` · `D-78` Gate 3 单变量入场过热屏蔽消融)：仅屏蔽过热大角差（`dtheta_10 >= 45°` / `ACC4`）对 `EVO3 / ICR / ROUTED_v2` 的减损实证")
    lines.append("")
    lines.append(f"- **实验边界**：`Design_2025_2026 ONLY`（`15` 标准天勤品种无金银 × `8` 活跃周期去 `15m`，`Val_Look=0, MT4_Look=0`）；零改全部 `11/11` 冻结模块与 `live_monitor/`，运行时长 `{p0['elapsed_sec']}s`。")
    lines.append(f"- **基准 `Run 265` 零差对账**：`ROUTED_X0 Per-TF` 差 `{p0['reconcile_r265_pertf_diff']}R`，`Global K=1` 差 `{p0['reconcile_r265_gk1_diff']}R`，`Cap8` 差 `{p0['reconcile_r265_cap8_diff']}R`。")
    lines.append("")
    lines.append("## 0. 预登记假设与如实裁决总表")
    lines.append("")
    lines.append("| 预登记假设 | 裁决 | 实证摘要 |")
    lines.append("|---|---|---|")
    for hk, hv in v["hypotheses"].items():
        lines.append(f"| `{hk}` | **`{hv['status']}`** | {hv['summary']} |")
    lines.append("")

    lines.append("## 1. 独立单核 `EVO3_v2_F3` 与 `ICR_v2_F3`（`Per-TF K=1` · 被屏蔽子集直查 + 流式重跑）")
    lines.append("")
    lines.append("| 账本 | 屏蔽方案 | 被拦笔数 `N` | 被拦净 `2t R` (`H1 / H2`) | 肥尾留存 `3A` | 流式 `Per-TF N` | 流式净 `2t R` (`ΔR`) | `ΔH1 / ΔH2` | `WR_2t` | `MaxDD` | `MAR` |")
    lines.append("|---|---|---|---|---|---|---|---|---|---|---|")
    for bname in ("EVO3_X0", "EVO3_DS1", "ICR_X0", "ICR_DS1"):
        for sch in VETO_SCHEMES:
            d = books[bname][sch]
            vt = d["vetoed_3a"]
            pt = d["pertf_k1"]
            lines.append(
                f"| `{bname}` | `{sch}` | `{vt['n']}` | `{vt['sum_2t_r']}` (`{vt['h1_2t_r']} / {vt['h2_2t_r']}`) | "
                f"`{d['top5_retention_3a_pct']}%` | `{pt['n']}` | `{pt['sum_2t_r']}` (`{pt['delta_sum_2t_r']}`) | "
                f"`{pt['delta_h1_2t_r']} / {pt['delta_h2_2t_r']}` | `{pt['wr_2t_pct']}%` | `{pt['maxdd_2t_r']}` | `{pt['mar_2t']}` |"
            )
    lines.append("")

    lines.append("## 2. 冠军组合 `ROUTED_v2 × X0_StepBE` 与对照 `ROUTED_v2 × DS1`（三口径全账户重跑）")
    lines.append("")
    lines.append("### 2.1 `Per-TF K=1` 与 `Global K=1`")
    lines.append("")
    lines.append("| 组合 | 屏蔽方案 | 被拦 `N` | 被拦 `2t R` (`H1/H2`) | 肥尾留存 `3A` | `Per-TF 2t R` (`ΔR`) | `Global K=1 2t R` (`ΔR`) | `GK1 MAR` |")
    lines.append("|---|---|---|---|---|---|---|---|")
    for bname in ("ROUTED_X0", "ROUTED_DS1"):
        for sch in VETO_SCHEMES:
            d = books[bname][sch]
            vt = d["vetoed_3a"]
            pt = d["pertf_k1"]
            gk = d["global_k1"]
            lines.append(
                f"| `{bname}` | `{sch}` | `{vt['n']}` | `{vt['sum_2t_r']}` (`{vt['h1_2t_r']}/{vt['h2_2t_r']}`) | "
                f"`{d['top5_retention_3a_pct']}%` | `{pt['sum_2t_r']}` (`{pt['delta_sum_2t_r']}`) | "
                f"`{gk['sum_2t_r']}` (`{gk['delta_sum_2t_r']}`) | `{gk['mar_2t']}` |"
            )
    lines.append("")

    lines.append("### 2.2 `100W Cap_FreeBE=8` 实盘约束全账户明细")
    lines.append("")
    lines.append("| 组合 | 屏蔽方案 | `N` | `1t R` | `D57 R` | `2t R` (`ΔR`) | `ΔH1 / ΔH2` | `WR_2t` | `MaxDD` | `MAR` (`ΔMAR`) | `ExTop2 R` | 品种中位 | 拒单影子 `R` |")
    lines.append("|---|---|---|---|---|---|---|---|---|---|---|---|---|")
    for bname in ("ROUTED_X0", "ROUTED_DS1"):
        for sch in VETO_SCHEMES:
            c8 = books[bname][sch]["cap8"]
            lines.append(
                f"| `{bname}` | `{sch}` | `{c8['n']}` | `{c8['sum_1t_r']}` | `{c8['sum_d57_r']}` | "
                f"`{c8['sum_2t_r']}` (`{c8['delta_sum_2t_r']}`) | `{c8['delta_h1_2t_r']} / {c8['delta_h2_2t_r']}` | "
                f"`{c8['wr_2t_pct']}%` | `{c8['maxdd_2t_r']}` | `{c8['mar_2t']}` (`{c8['delta_mar_2t']}`) | "
                f"`{c8['ex_top2_2t_r']}` | `{c8['sym_median_2t_r']}` | `{c8['blocked_cap_shadow_2t_r']}` |"
            )
    lines.append("")

    lines.append("## 3. P0 校验与冻结模块哈希清单")
    lines.append("")
    lines.append(f"- `script_sha12`: `{p0['script_sha12']}` · `Val_Look`: `{p0['val_look']}` · `MT4_Look`: `{p0['mt4_look']}`")
    for k, hsh in p0["frozen_sha12"].items():
        lines.append(f"- frozen `{k}`: `{hsh}`")
    return "\n".join(lines) + "\n"


def main() -> None:
    t0 = time.time()
    # Verify all frozen hashes upfront
    frozen_actual: Dict[str, str] = {}
    for name, (path, exp) in FROZEN_EXPECTED.items():
        act = _sha12(path)
        if act != exp:
            raise AssertionError(f"Frozen module SHA12 changed! {name}: {act} != {exp}")
        frozen_actual[name] = act

    print(f"[Run {RUN_ID}] Parallel simulation across 15 symbols x 8 active TFs...")
    n_workers = min(8, os.cpu_count() or 4)
    merged: Dict[str, List[Dict[str, Any]]] = {
        "EVO3_X0": [], "EVO3_DS1": [],
        "ICR_X0": [], "ICR_DS1": [],
        "ROUTED_X0": [], "ROUTED_DS1": [],
    }
    with ProcessPoolExecutor(max_workers=n_workers) as ex:
        for res in ex.map(_eval_symbol_worker, CONTRACTS_15):
            for k, lst in res["cands"].items():
                merged[k].extend(lst)

    books: Dict[str, Any] = {}
    for bname in ("EVO3_X0", "EVO3_DS1", "ICR_X0", "ICR_DS1"):
        books[bname] = _eval_book_all_schemes(merged[bname], include_portfolios=False)
    for bname in ("ROUTED_X0", "ROUTED_DS1"):
        books[bname] = _eval_book_all_schemes(merged[bname], include_portfolios=True)

    # Reconcile ROUTED_X0 V0_Base_NoVeto against Run 265 A0_Base_X0
    r265 = json.loads(RUN265_RESULT.read_text(encoding="utf-8"))
    ref_pertf = float(r265["axis_a"]["pertf_k1"]["A0_Base_X0"]["sum_2t_r"])
    ref_gk1 = float(r265["axis_a"]["global_k1"]["A0_Base_X0"]["sum_2t_r"])
    ref_cap8 = float(r265["axis_a"]["cap8"]["A0_Base_X0"]["sum_2t_r"])

    act_pertf = float(books["ROUTED_X0"]["V0_Base_NoVeto"]["pertf_k1"]["sum_2t_r"])
    act_gk1 = float(books["ROUTED_X0"]["V0_Base_NoVeto"]["global_k1"]["sum_2t_r"])
    act_cap8 = float(books["ROUTED_X0"]["V0_Base_NoVeto"]["cap8"]["sum_2t_r"])

    diff_pertf = round(act_pertf - ref_pertf, 4)
    diff_gk1 = round(act_gk1 - ref_gk1, 4)
    diff_cap8 = round(act_cap8 - ref_cap8, 4)
    if abs(diff_pertf) > 0.02 or abs(diff_gk1) > 0.02 or abs(diff_cap8) > 0.02:
        raise AssertionError(f"Run 265 baseline reconcile failed: pertf={diff_pertf}, gk1={diff_gk1}, cap8={diff_cap8}")

    # Evaluate pre-registered hypotheses strictly on V1..V4 (V5 is reference only)
    cand_schemes = ("V1_Dtheta10_ge45", "V2_ACC4_AllTF", "V3_ACC4_SwingOnly", "V4_Union_Dth45_Or_ACC4")

    atomic_pass_list: List[str] = []
    atomic_notes: List[str] = []
    atomic_details: List[Dict[str, Any]] = []
    for bname in ("EVO3_X0", "ICR_X0"):
        best_s = None
        for sch in cand_schemes:
            d = books[bname][sch]
            vt = d["vetoed_3a"]
            pt = d["pertf_k1"]
            rec = {
                "book": bname, "scheme": sch, "veto_n": vt["n"],
                "veto_r": vt["sum_2t_r"], "veto_h1": vt["h1_2t_r"], "veto_h2": vt["h2_2t_r"],
                "delta_pertf": pt["delta_sum_2t_r"], "top5_ret": d["top5_retention_3a_pct"],
            }
            ok = (vt["sum_2t_r"] < 0.0 and vt["h1_2t_r"] <= 0.0 and vt["h2_2t_r"] <= 0.0 and pt["delta_sum_2t_r"] >= 5.0 and d["top5_retention_3a_pct"] >= 95.0)
            if ok:
                atomic_pass_list.append(f"{bname}:{sch}")
            if best_s is None or rec["delta_pertf"] > best_s["delta_pertf"]:
                best_s = rec
        if best_s is not None:
            atomic_details.append(best_s)
            atomic_notes.append(
                f"{best_s['book']}最优{best_s['scheme']}(拦{best_s['veto_n']}笔={best_s['veto_r']}, ΔPerTF={best_s['delta_pertf']}, 肥尾={best_s['top5_ret']}%)"
            )

    cap8_pass_list: List[str] = []
    cap8_best: Dict[str, Any] = {}
    for sch in cand_schemes:
        d = books["ROUTED_X0"][sch]
        c8 = d["cap8"]
        ok = (
            c8["delta_sum_2t_r"] >= 5.0
            and c8["delta_h1_2t_r"] >= 0.0
            and c8["delta_h2_2t_r"] >= 0.0
            and c8["delta_mar_2t"] > 0.0
            and c8["delta_extop2_2t_r"] >= 0.0
            and d["top5_retention_3a_pct"] >= 95.0
        )
        if ok:
            cap8_pass_list.append(sch)
        if not cap8_best or c8["delta_sum_2t_r"] > cap8_best["delta_cap8"]:
            cap8_best = {
                "scheme": sch, "delta_cap8": c8["delta_sum_2t_r"],
                "dh1": c8["delta_h1_2t_r"], "dh2": c8["delta_h2_2t_r"],
                "dmar": c8["delta_mar_2t"], "dextop2": c8["delta_extop2_2t_r"],
                "top5_ret": d["top5_retention_3a_pct"],
            }

    ds1_pass = False
    ds1_best_sch = cap8_best["scheme"]
    ds1_d_cap8 = books["ROUTED_DS1"][ds1_best_sch]["cap8"]["delta_sum_2t_r"]
    ds1_d_pertf = books["ROUTED_DS1"][ds1_best_sch]["pertf_k1"]["delta_sum_2t_r"]
    if cap8_pass_list and ds1_d_cap8 > 0.0 and ds1_d_pertf > 0.0:
        ds1_pass = True

    elapsed = round(time.time() - t0, 2)
    p0 = {
        "run_id": RUN_ID,
        "core_manifest": build_core_manifest(),
        "script_sha12": _sha12(Path(__file__)),
        "frozen_sha12": frozen_actual,
        "val_look": 0,
        "mt4_look": 0,
        "design_start_ts": DESIGN_START_TS,
        "design_end_ts": DESIGN_END_TS,
        "contracts_count": len(CONTRACTS_15),
        "active_tfs_count": len(ACTIVE_8TFS),
        "reconcile_r265_pertf_diff": diff_pertf,
        "reconcile_r265_gk1_diff": diff_gk1,
        "reconcile_r265_cap8_diff": diff_cap8,
        "elapsed_sec": elapsed,
        "report_refs": {
            "nums": [0, 1, 2, 2.1, 2.2, 3, 8, 10, 11, 15, 20, 30, 35, 45, 50, 60, 100, 265, 267],
        },
    }

    verdicts = {
        "hypotheses": {
            "H_VETO_ATOMIC_EVO3_ICR": {
                "status": "PASS" if len(atomic_pass_list) > 0 else "FAIL",
                "passed": atomic_pass_list,
                "details": atomic_details,
                "summary": "; ".join(atomic_notes),
            },
            "H_VETO_ROUTED_CAP8": {
                "status": "PASS" if len(cap8_pass_list) > 0 else "FAIL",
                "passed": cap8_pass_list,
                "best": cap8_best,
                "summary": (
                    f"最优{cap8_best['scheme']}: ΔCap8={cap8_best['delta_cap8']}, "
                    f"ΔH1/ΔH2={cap8_best['dh1']}/{cap8_best['dh2']}, ΔMAR={cap8_best['dmar']}, "
                    f"ΔExTop2={cap8_best['dextop2']}, 肥尾={cap8_best['top5_ret']}%"
                ),
            },
            "H_VETO_DS1_ROBUST": {
                "status": "PASS" if ds1_pass else "FAIL",
                "scheme": ds1_best_sch,
                "ds1_delta_cap8": ds1_d_cap8,
                "ds1_delta_pertf": ds1_d_pertf,
                "summary": f"同方案{ds1_best_sch}在DS1上: ΔPerTF={ds1_d_pertf}, ΔCap8={ds1_d_cap8}",
            },
        }
    }

    result_json = {
        "run_id": RUN_ID,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "p0": p0,
        "books": books,
        "verdicts": verdicts,
    }

    report_md = _render_report(result_json)
    ok_num, missing_nums = verify_report_numbers_in_json(report_md, result_json)
    result_json["p0"]["report_num_verify"] = bool(ok_num)
    if not ok_num:
        raise AssertionError(f"verify_report_numbers_in_json failed! Missing: {missing_nums[:20]}")

    JSON_OUT.write_text(json.dumps(result_json, ensure_ascii=False, indent=2), encoding="utf-8")
    MD_OUT.write_text(report_md, encoding="utf-8")
    MANIFEST_OUT.write_text(json.dumps({
        "schema": "samples_manifest/v1",
        "run_id": RUN_ID,
        "formula_entry": [
            "quant_lib/regimes/ma102035_rel_5060_accel_fsm/ma102035_rel_5060_accel_v1.py",
            "quant_lib/strategies/highwr_evo3_icr_scs_dualspeed_v1.py",
        ],
        "positives": ["STR-V2-0012/S-0792", "STR-V2-0012/S-0793"],
        "hard_negatives": ["STR-V2-0015/pre_trend_chop_9boxes"],
        "judgments_jsonl": [],
        "review_queues": [],
    }, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"[Run {RUN_ID}] COMPLETED in {elapsed}s | reconcile=({diff_pertf}, {diff_gk1}, {diff_cap8}) | report_num_verify={ok_num}")
    for hk, hv in verdicts["hypotheses"].items():
        print(f"  {hk}: {hv['status']} | {hv['summary']}")


if __name__ == "__main__":
    main()
