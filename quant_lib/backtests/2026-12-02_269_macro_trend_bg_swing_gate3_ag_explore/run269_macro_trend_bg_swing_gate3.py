#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Run 269 (`explore` · `D-78` Gate 3 Swing `60m..240m` Single-Variable Ablation):
Thin Macro-Trend Background Aggregator (`macro_trend_bg_v1`) mounted on:
  - Axis A: Entry `WQP_v2` selective exemption (`B0_Base` vs `E1_Exempt_MSA_F3` vs
    `E2_Exempt_MacroTier12` vs `E3_NoWQP_Ctrl`, exit locked to `X0_StepBE` and `X1_ORX6`).
  - Axis B: Exit dynamic routing (`X0_StepBE` / `X1_ORX6` / `DS1` vs `X3_MacroRoute_ORX6` /
    `X4_MacroRoute_DS1`, entry locked to `B0_Base`, Step 3A matched-pair + Step 3B + Cap8).

Hard Constitutional Locks:
  - Strictly `Design_2025_2026 ONLY` (`15` standard contracts excluding `SHFE.au` & `SHFE.ag`
    per `D-81`, Swing timeframes `60m / 120m / 240m`; `Val_Look=0, MT4_Look=0`).
  - Zero edits to frozen `.py` modules or `live_monitor/`.
"""
from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor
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

RUN_ID = 269
RUN_DIR = Path(__file__).resolve().parent
ROOT = Path("/Users/zpjing/Downloads/ProjectAI/S_Research")

for _p in (ROOT, ROOT / "research-ui"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import data_adapter  # noqa: E402
from e08_backtest.core_v1.report import build_core_manifest, verify_report_numbers_in_json  # noqa: E402
from e08_backtest.core_v1.timeline import bar_close_ts as _strict_close_ts  # noqa: E402
from quant_lib.entries.s_curve.scurve_evo3_v2 import (  # noqa: E402
    EVO3_V2_F3_SHIELDED_HIGHWR,
    precompute_scurve_evo3_v2_context,
    scan_scurve_evo3_v2_entries,
)
from quant_lib.entries.s_curve.v1_core import safe_tick  # noqa: E402
from quant_lib.exits.dualspeed_rail_fast_exit.dualspeed_rail_fast_exit_v2 import (  # noqa: E402
    DS1_DUALSPEED_BALANCED,
    X0_STEPBE_BASE,
    X1_ORX6_ORBIT_PUFF,
    precompute_dualspeed_exit_v2_context,
    simulate_dualspeed_exit_v2_causal,
)
from quant_lib.regimes.ma_primitives import precompute_ma_primitives_context  # noqa: E402
from quant_lib.regimes.macro_trend_bg_fsm import (  # noqa: E402
    precompute_macro_trend_bg_v1_context,
    scan_macro_trend_bg_v1_for_side,
)

JSON_OUT = RUN_DIR / "result.json"
MD_OUT = RUN_DIR / "report.md"
MTB_MOD_PATH = ROOT / "quant_lib/regimes/macro_trend_bg_fsm/macro_trend_bg_v1.py"
MSA_MOD_PATH = ROOT / "quant_lib/regimes/macro_slow_arc_fsm/macro_slow_arc_v1.py"

DESIGN_START = 1735689600   # 2025-01-01 00:00 UTC
DESIGN_END = 1796169600     # 2026-12-01 00:00 UTC
SPLIT_2026_TS = 1767225600  # 2026-01-01 00:00 UTC
DESIGN_YEARS = (DESIGN_END - DESIGN_START) / (365.25 * 86400.0)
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
SWING_TFS: Tuple[str, ...] = ("60m", "120m", "240m")
TF_PRIO: Dict[str, int] = {"60m": 5, "120m": 6, "240m": 7}
TF_SEC: Dict[str, int] = {"60m": 3600, "120m": 7200, "240m": 14400}

D57_TICKS_MAP: Dict[str, Tuple[float, float]] = {
    "KQ.i@CFFEX.IM": (1.20, 1.35),
    "KQ.i@CZCE.OI": (1.25, 1.40),
    "KQ.i@CZCE.SA": (1.25, 1.40),
    "KQ.i@CZCE.SH": (1.25, 1.40),
    "KQ.i@DCE.jm": (1.25, 1.40),
    "KQ.i@DCE.lh": (1.25, 1.40),
    "KQ.i@DCE.p": (1.25, 1.40),
    "KQ.i@GFEX.lc": (1.25, 1.40),
    "KQ.i@INE.sc": (1.25, 1.40),
    "KQ.i@SHFE.ao": (1.25, 1.40),
    "KQ.i@SHFE.br": (1.25, 1.40),
    "KQ.i@SHFE.ni": (1.25, 1.40),
    "KQ.i@SHFE.ru": (1.25, 1.40),
    "KQ.i@SHFE.sn": (1.25, 1.40),
    "KQ.i@SHFE.sp": (1.25, 1.40),
}

FROZEN_EXPECTED_SHA12: Dict[str, Tuple[Path, str]] = {
    "ma_primitives_arc": (ROOT / "quant_lib/regimes/ma_primitives/arc.py", "1f2417721a06"),
    "box_ma_comp_v1": (ROOT / "quant_lib/regimes/box_ma_compression_fsm/box_ma_comp_v1.py", "e384237d99e4"),
    "seq_arc_cascade_v2": (ROOT / "quant_lib/regimes/seq_arc_cascade_fsm/seq_arc_cascade_v2.py", "6f9729afc77a"),
    "window_queue_pinch_v2": (ROOT / "quant_lib/regimes/window_queue_pinch_fsm/window_queue_pinch_v2.py", "5c574b358a6f"),
    "dualspeed_exit_v2": (ROOT / "quant_lib/exits/dualspeed_rail_fast_exit/dualspeed_rail_fast_exit_v2.py", "cc8cf7823538"),
    "macro_slow_arc_v1": (MSA_MOD_PATH, "08f6a99e5b51"),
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


def _sim_pertf_k1(trades_all_cands: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    ordered = sorted(trades_all_cands, key=lambda r: (int(r["j"]), -int(r["side"])))
    accepted: List[Dict[str, Any]] = []
    free_after_idx = -1
    for tr in ordered:
        j = int(tr["j"])
        if j <= free_after_idx:
            continue
        accepted.append(tr)
        free_after_idx = int(tr["exit_idx"])
    return accepted


def _summarize_trades(trades: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    n = len(trades)
    if n == 0:
        return {
            "n": 0, "sum_2t_r": 0.0, "sum_1t_r": 0.0, "sum_d57_r": 0.0,
            "avg_2t_r": 0.0, "wr_2t_pct": 0.0, "wr_1t_pct": 0.0,
            "dd_2t_r": 0.0, "mar_r": 0.0, "h1_2t_r": 0.0, "h2_2t_r": 0.0,
        }
    ordered = sorted(trades, key=lambda r: (int(r["exit_close_ts"]), int(r["entry_close_ts"])))
    r2 = np.array([float(r["net_2t_r"]) for r in ordered], dtype=np.float64)
    r1 = np.array([float(r["net_1t_r"]) for r in ordered], dtype=np.float64)
    rd = np.array([float(r["net_d57_r"]) for r in ordered], dtype=np.float64)
    ts_e = np.array([int(r["entry_close_ts"]) for r in ordered], dtype=np.int64)

    eq = np.cumsum(r2)
    peak = np.maximum.accumulate(np.insert(eq, 0, 0.0))[1:]
    dd = float(np.max(peak - eq)) if len(eq) > 0 else 0.0
    s2 = float(np.sum(r2))
    ann = s2 / max(DESIGN_YEARS, 1e-6)
    mar = ann / dd if dd > 1e-9 else 0.0
    h1 = float(np.sum(r2[ts_e < SPLIT_2026_TS]))
    h2 = float(np.sum(r2[ts_e >= SPLIT_2026_TS]))
    return {
        "n": n,
        "sum_2t_r": round(s2, 2),
        "sum_1t_r": round(float(np.sum(r1)), 2),
        "sum_d57_r": round(float(np.sum(rd)), 2),
        "avg_2t_r": round(s2 / n, 4),
        "wr_2t_pct": round(100.0 * float(np.mean(r2 > 0.0)), 2),
        "wr_1t_pct": round(100.0 * float(np.mean(r1 > 0.0)), 2),
        "dd_2t_r": round(dd, 2),
        "mar_r": round(mar, 3),
        "h1_2t_r": round(h1, 2),
        "h2_2t_r": round(h2, 2),
    }


def _symbol_dist_metrics(trades: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    by_sym: Dict[str, float] = {sym: 0.0 for sym in CONTRACTS_15}
    for r in trades:
        by_sym[str(r["sym"])] = by_sym.get(str(r["sym"]), 0.0) + float(r["net_2t_r"])
    vals = sorted(by_sym.values(), reverse=True)
    extop2 = sum(vals[2:]) if len(vals) > 2 else 0.0
    med = float(np.median(vals)) if vals else 0.0
    return {
        "extop2_2t_r": round(extop2, 2),
        "sym_median_2t_r": round(med, 2),
        "pos_syms_cnt": int(sum(1 for v in vals if v > 0.0)),
    }


def _simulate_pertf_all_account(all_cands: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    by_st: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
    for c in all_cands:
        by_st.setdefault((str(c["sym"]), str(c["tf"])), []).append(c)
    acc: List[Dict[str, Any]] = []
    for lst in by_st.values():
        acc.extend(_sim_pertf_k1(lst))
    st = _summarize_trades(acc)
    st.update(_symbol_dist_metrics(acc))
    return st


def _simulate_portfolio_account(all_cands: Sequence[Dict[str, Any]], *, mode: str) -> Dict[str, Any]:
    ordered = sorted(
        all_cands,
        key=lambda r: (int(r["entry_close_ts"]), -int(r["tf_prio"]), str(r["sym"]), -int(r["side"])),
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
    return st


def _top5_retention(pol_trades: Sequence[Dict[str, Any]], ref_trades: Sequence[Dict[str, Any]]) -> float:
    if not ref_trades:
        return 100.0
    ref_map = {(r["sym"], r["tf"], r["j"], r["side"]): float(r["net_2t_r"]) for r in ref_trades}
    pol_map = {(r["sym"], r["tf"], r["j"], r["side"]): float(r["net_2t_r"]) for r in pol_trades}
    keys = sorted(ref_map.keys(), key=lambda k: ref_map[k], reverse=True)
    k5 = max(1, int(round(0.05 * len(keys))))
    top_keys = keys[:k5]
    ref_top = sum(ref_map[k] for k in top_keys)
    pol_top = sum(pol_map.get(k, 0.0) for k in top_keys)
    return round(100.0 * pol_top / max(ref_top, 1e-9), 2)


def _eval_symbol(sym: str) -> Dict[str, Any]:
    tick = float(safe_tick(sym))
    cost_info = _build_cost_info(sym, tick)

    # Containers for Axis A (under X0 and X1) and Axis B (under B0_Base)
    axis_a: Dict[str, List[Dict[str, Any]]] = {
        f"{en}_{ex}": []
        for en in ("B0_Base", "E1_Exempt_MSA_F3", "E2_Exempt_MacroTier12", "E3_NoWQP_Ctrl")
        for ex in ("X0", "X1")
    }
    axis_b_cands: Dict[str, List[Dict[str, Any]]] = {
        k: [] for k in ("X0_StepBE", "X1_ORX6", "X2_DS1", "X3_MacroRoute_ORX6", "X4_MacroRoute_DS1")
    }
    axis_b_paired: Dict[str, List[Dict[str, Any]]] = {k: [] for k in axis_b_cands}

    for tf in SWING_TFS:
        res = data_adapter.bars(ROOT, sym, tf, limit=120000, contract_id=f"tianqin:{sym}")
        bars = res["bars"]
        if not bars:
            continue
        ts_open = np.array([int(b["time"]) for b in bars], dtype=np.int64)
        times_c = np.array([int(_strict_close_ts(int(b["time"]), TF_SEC[tf])) for b in bars], dtype=np.int64)

        end_idx = int(np.searchsorted(times_c, DESIGN_END, side="left"))
        start_idx = int(np.searchsorted(times_c, DESIGN_START, side="left"))
        if end_idx - start_idx < 80:
            continue
        lo = max(0, start_idx - 350)
        bars_sl = bars[lo:end_idx]
        times_c = times_c[lo:end_idx]
        o = np.array([float(b["open"]) for b in bars_sl], dtype=np.float64)
        h = np.array([float(b["high"]) for b in bars_sl], dtype=np.float64)
        l = np.array([float(b["low"]) for b in bars_sl], dtype=np.float64)
        c = np.array([float(b["close"]) for b in bars_sl], dtype=np.float64)
        max_design_idx = len(c) - 1

        pctx = precompute_ma_primitives_context(o, h, l, c, periods=(3, 5, 10, 20, 35, 50, 60, 120, 168))
        evo_ctx = precompute_scurve_evo3_v2_context(o, h, l, c, shared_prim_ctx=pctx)
        mtb_ctx = precompute_macro_trend_bg_v1_context(o, h, l, c, shared_prim_ctx=pctx)
        ds2_ctx = precompute_dualspeed_exit_v2_context(
            o, h, l, c,
            shared_prim_ctx=pctx,
            shared_box_ctx=evo_ctx["box_ctx"],
            shared_sac_v2_ctx=evo_ctx["sac_v2_ctx"],
        )

        enf_youth = (tf == "60m")
        mtb_by_side = {
            1: scan_macro_trend_bg_v1_for_side(mtb_ctx, 1),
            -1: scan_macro_trend_bg_v1_for_side(mtb_ctx, -1),
        }

        # Scan B0 (WQP on) and E3 (WQP off)
        b0_map: Dict[Tuple[int, int], Dict[str, Any]] = {}
        e3_map: Dict[Tuple[int, int], Dict[str, Any]] = {}
        for sd in (1, -1):
            for e in scan_scurve_evo3_v2_entries(
                evo_ctx, sd, tick=tick, formulation=EVO3_V2_F3_SHIELDED_HIGHWR,
                min_stop_ticks=8.0, enforce_youth_cap=enf_youth, apply_wqp_veto=True,
            ):
                j = int(e["j"])
                if DESIGN_START <= int(times_c[j]) < DESIGN_END:
                    b0_map[(j, sd)] = e
            for e in scan_scurve_evo3_v2_entries(
                evo_ctx, sd, tick=tick, formulation=EVO3_V2_F3_SHIELDED_HIGHWR,
                min_stop_ticks=8.0, enforce_youth_cap=enf_youth, apply_wqp_veto=False,
            ):
                j = int(e["j"])
                if DESIGN_START <= int(times_c[j]) < DESIGN_END:
                    e3_map[(j, sd)] = e

        # Pre-simulate all E3 union events under X0, X1, DS1
        sim_cache: Dict[Tuple[int, int, str], Dict[str, Any]] = {}

        def _get_sim(key: Tuple[int, int], pol: str) -> Dict[str, Any]:
            ck = (key[0], key[1], pol)
            if ck in sim_cache:
                return sim_cache[ck]
            e = b0_map.get(key) or e3_map[key]
            j, sd = key
            sl_p = float(e.get("sl_p", e.get("sl_price")))
            rk = float(e.get("risk", e.get("risk_denom")))
            sf = int(e.get("scale_f", 10))
            sm = int(e.get("scale_m", 20))
            sr = simulate_dualspeed_exit_v2_causal(
                ds2_ctx, j, max_design_idx, sd, sl_p, rk, cost_info, times_c,
                policy=pol, scale_f=sf, scale_m=sm,
            )
            mtb_sd = mtb_by_side[sd]
            rec = {
                "sym": sym,
                "tf": tf,
                "tf_prio": TF_PRIO[tf],
                "j": j,
                "side": sd,
                "entry_close_ts": int(times_c[j]),
                "exit_idx": int(sr["exit_idx"]),
                "exit_close_ts": int(sr["exit_close_ts"]),
                "breakeven_close_ts": sr["breakeven_close_ts"],
                "net_1t_r": float(sr["net_1t_r"]),
                "net_d57_r": float(sr["net_d57_r"]),
                "net_2t_r": float(sr["net_2t_r"]),
                "mfe_r": float(sr["mfe_r"]),
                "macro_tier": int(mtb_sd["tier"][j]),
                "flag_msa_f3": bool(mtb_sd["flag_msa_f3"][j]),
            }
            sim_cache[ck] = rec
            return rec

        # Build Axis A candidate lists (union preserving b0_map keys)
        e1_keys = list(b0_map.keys()) + [k for k in e3_map if (k not in b0_map) and bool(mtb_by_side[k[1]]["flag_msa_f3"][k[0]])]
        e2_keys = list(b0_map.keys()) + [k for k in e3_map if (k not in b0_map) and (int(mtb_by_side[k[1]]["tier"][k[0]]) >= 1)]
        entry_sets = {
            "B0_Base": list(b0_map.keys()),
            "E1_Exempt_MSA_F3": e1_keys,
            "E2_Exempt_MacroTier12": e2_keys,
            "E3_NoWQP_Ctrl": list(e3_map.keys()),
        }
        for en_name, keys in entry_sets.items():
            for k in keys:
                axis_a[f"{en_name}_X0"].append(_get_sim(k, X0_STEPBE_BASE))
                axis_a[f"{en_name}_X1"].append(_get_sim(k, X1_ORX6_ORBIT_PUFF))

        # Build Axis B (entry locked to B0_Base)
        b0_keys = list(b0_map.keys())
        b0_x0 = [_get_sim(k, X0_STEPBE_BASE) for k in b0_keys]
        b0_x1 = [_get_sim(k, X1_ORX6_ORBIT_PUFF) for k in b0_keys]
        b0_x2 = [_get_sim(k, DS1_DUALSPEED_BALANCED) for k in b0_keys]
        b0_x3 = [
            _get_sim(k, X1_ORX6_ORBIT_PUFF if int(mtb_by_side[k[1]]["tier"][k[0]]) >= 1 else X0_STEPBE_BASE)
            for k in b0_keys
        ]
        b0_x4 = [
            _get_sim(k, DS1_DUALSPEED_BALANCED if int(mtb_by_side[k[1]]["tier"][k[0]]) >= 1 else X0_STEPBE_BASE)
            for k in b0_keys
        ]
        axis_b_cands["X0_StepBE"].extend(b0_x0)
        axis_b_cands["X1_ORX6"].extend(b0_x1)
        axis_b_cands["X2_DS1"].extend(b0_x2)
        axis_b_cands["X3_MacroRoute_ORX6"].extend(b0_x3)
        axis_b_cands["X4_MacroRoute_DS1"].extend(b0_x4)

        # Step 3A matched-pair: lock exact trade entries to B0_Base Per-TF K=1 under X0_StepBE
        locked_keys = {(r["j"], r["side"]) for r in _sim_pertf_k1(b0_x0)}
        for name, lst in (
            ("X0_StepBE", b0_x0),
            ("X1_ORX6", b0_x1),
            ("X2_DS1", b0_x2),
            ("X3_MacroRoute_ORX6", b0_x3),
            ("X4_MacroRoute_DS1", b0_x4),
        ):
            axis_b_paired[name].extend([r for r in lst if (r["j"], r["side"]) in locked_keys])

    return {"sym": sym, "axis_a": axis_a, "axis_b_cands": axis_b_cands, "axis_b_paired": axis_b_paired}


def main() -> None:
    t0 = time.time()
    print(f"[Run {RUN_ID}] Starting Swing (60m..240m) Gate 3 single-variable ablation for macro_trend_bg_v1...")

    frozen_check: Dict[str, Any] = {}
    for name, (p, exp) in FROZEN_EXPECTED_SHA12.items():
        actual = _sha12(p)
        if actual != exp:
            raise RuntimeError(f"Frozen SHA12 mismatch for {name}: {actual} != {exp}")
        frozen_check[name] = {"path": str(p.relative_to(ROOT)), "sha12": actual, "ok": True}
    mtb_sha12 = _sha12(MTB_MOD_PATH)

    all_axis_a: Dict[str, List[Dict[str, Any]]] = {
        f"{en}_{ex}": []
        for en in ("B0_Base", "E1_Exempt_MSA_F3", "E2_Exempt_MacroTier12", "E3_NoWQP_Ctrl")
        for ex in ("X0", "X1")
    }
    all_axis_b_cands: Dict[str, List[Dict[str, Any]]] = {
        k: [] for k in ("X0_StepBE", "X1_ORX6", "X2_DS1", "X3_MacroRoute_ORX6", "X4_MacroRoute_DS1")
    }
    all_axis_b_paired: Dict[str, List[Dict[str, Any]]] = {k: [] for k in all_axis_b_cands}

    with ProcessPoolExecutor(max_workers=min(8, os.cpu_count() or 4)) as ex:
        for r in ex.map(_eval_symbol, CONTRACTS_15):
            for k, v in r["axis_a"].items():
                all_axis_a[k].extend(v)
            for k, v in r["axis_b_cands"].items():
                all_axis_b_cands[k].extend(v)
            for k, v in r["axis_b_paired"].items():
                all_axis_b_paired[k].extend(v)

    # Summarize Axis A
    axis_a_summary: Dict[str, Any] = {}
    for k, cands in all_axis_a.items():
        axis_a_summary[k] = {
            "pertf_k1": _simulate_pertf_all_account(cands),
            "global_k1": _simulate_portfolio_account(cands, mode="global_k1"),
            "cap8": _simulate_portfolio_account(cands, mode="freebe_cap8"),
        }

    # Newly added trades (E1 \ B0 and E2 \ B0) raw & Per-TF stats under X0 and X1
    added_summary: Dict[str, Any] = {}
    for ex_tag in ("X0", "X1"):
        b0_set = {(r["sym"], r["tf"], r["j"], r["side"]) for r in all_axis_a[f"B0_Base_{ex_tag}"]}
        for en_name in ("E1_Exempt_MSA_F3", "E2_Exempt_MacroTier12", "E3_NoWQP_Ctrl"):
            added = [r for r in all_axis_a[f"{en_name}_{ex_tag}"] if (r["sym"], r["tf"], r["j"], r["side"]) not in b0_set]
            added_summary[f"{en_name}_added_{ex_tag}"] = _summarize_trades(added)

    # Summarize Axis B
    axis_b_summary: Dict[str, Any] = {}
    ref_paired_x1 = all_axis_b_paired["X1_ORX6"]
    for k, cands in all_axis_b_cands.items():
        p_st = _summarize_trades(all_axis_b_paired[k])
        p_st["top5_ret_vs_x1_pct"] = _top5_retention(all_axis_b_paired[k], ref_paired_x1)
        axis_b_summary[k] = {
            "step3a_paired": p_st,
            "pertf_k1": _simulate_pertf_all_account(cands),
            "global_k1": _simulate_portfolio_account(cands, mode="global_k1"),
            "cap8": _simulate_portfolio_account(cands, mode="freebe_cap8"),
        }

    # Pre-registered hypotheses evaluation (under X0 primary)
    b0_x0 = axis_a_summary["B0_Base_X0"]
    e1_x0 = axis_a_summary["E1_Exempt_MSA_F3_X0"]
    e2_x0 = axis_a_summary["E2_Exempt_MacroTier12_X0"]
    e3_x0 = axis_a_summary["E3_NoWQP_Ctrl_X0"]
    e1_add = added_summary["E1_Exempt_MSA_F3_added_X0"]

    h_exempt_msa = (
        e1_x0["cap8"]["sum_2t_r"] > b0_x0["cap8"]["sum_2t_r"]
        and e1_x0["pertf_k1"]["sum_2t_r"] > b0_x0["pertf_k1"]["sum_2t_r"]
        and e1_add["h1_2t_r"] > 0.0
        and e1_add["h2_2t_r"] > 0.0
        and e1_x0["cap8"]["extop2_2t_r"] >= b0_x0["cap8"]["extop2_2t_r"]
        and e1_x0["cap8"]["mar_r"] >= b0_x0["cap8"]["mar_r"]
    )
    h_exempt_vs_nowqp = (
        (e1_x0["cap8"]["sum_2t_r"] > e3_x0["cap8"]["sum_2t_r"] or e1_x0["cap8"]["mar_r"] > e3_x0["cap8"]["mar_r"])
        or (e2_x0["cap8"]["sum_2t_r"] > e3_x0["cap8"]["sum_2t_r"] or e2_x0["cap8"]["mar_r"] > e3_x0["cap8"]["mar_r"])
    )

    x0_b = axis_b_summary["X0_StepBE"]
    x1_b = axis_b_summary["X1_ORX6"]
    h_exit_route = any(
        axis_b_summary[k]["step3a_paired"]["sum_2t_r"] > max(x0_b["step3a_paired"]["sum_2t_r"], x1_b["step3a_paired"]["sum_2t_r"])
        and axis_b_summary[k]["cap8"]["sum_2t_r"] > max(x0_b["cap8"]["sum_2t_r"], x1_b["cap8"]["sum_2t_r"])
        and axis_b_summary[k]["step3a_paired"]["top5_ret_vs_x1_pct"] >= 95.0
        for k in ("X3_MacroRoute_ORX6", "X4_MacroRoute_DS1")
    )

    elapsed = round(time.time() - t0, 2)
    payload: Dict[str, Any] = {
        "run_id": RUN_ID,
        "module": "quant_lib/regimes/macro_trend_bg_fsm/macro_trend_bg_v1.py",
        "module_sha12": mtb_sha12,
        "data_window": "Design_2025_2026 ONLY (2025-01-01 ~ 2026-12-01)",
        "val_look": 0,
        "mt4_look": 0,
        "elapsed_sec": elapsed,
        "frozen_check": frozen_check,
        "axis_a": axis_a_summary,
        "axis_a_added": added_summary,
        "axis_b": axis_b_summary,
        "hypotheses": {
            "H_G3_EXEMPT_MSA": "PASS" if h_exempt_msa else "FAIL",
            "H_G3_EXEMPT_VS_NOWQP": "PASS" if h_exempt_vs_nowqp else "FAIL",
            "H_G3_EXIT_ROUTE": "PASS" if h_exit_route else "FAIL",
        },
        "meta_constants": {
            "n_contracts": 15, "cap_freebe": 8, "swing_tfs": [60, 120, 240],
            "top5_thresh": 95.0, "tier_vals": [0, 1, 2],
        },
        "core_manifest": build_core_manifest("2026-12-01T00:00:00+08:00"),
    }

    lines: List[str] = [
        f"# Run {RUN_ID}：`macro_trend_bg_v1` 波段（`60m..240m`）Gate 3 单变量消融报告",
        "",
        f"- **模块**：`quant_lib/regimes/macro_trend_bg_fsm/macro_trend_bg_v1.py`（`SHA12={mtb_sha12}`）",
        f"- **口径**：`Design_2025_2026 ONLY`（15 品种无金银 × `60m/120m/240m`，`Val_Look=0, MT4_Look=0`，`Cap=8`，耗时 `{elapsed}s`）",
        f"- **预登记裁决**：`H_G3_EXEMPT_MSA={payload['hypotheses']['H_G3_EXEMPT_MSA']}` · `H_G3_EXEMPT_VS_NOWQP={payload['hypotheses']['H_G3_EXEMPT_VS_NOWQP']}` · `H_G3_EXIT_ROUTE={payload['hypotheses']['H_G3_EXIT_ROUTE']}`",
        "",
        "## 1. 轴 A：入场 `WQP_v2` 选择性豁免单变量消融（`100W Cap8` & `Per-TF K=1`）",
        "",
        "| 方案 | 口径 | 笔数 | `2t 净R` | `1t 净R` | `D57 净R` | `WR_2t%` | `DD_2t` | `MAR_R` | `ExTop2` | `中位R` | `H1/H2` | `拒单影子R` |",
        "| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: | ---: |",
    ]
    for ex_tag in ("X0", "X1"):
        for en_name in ("B0_Base", "E1_Exempt_MSA_F3", "E2_Exempt_MacroTier12", "E3_NoWQP_Ctrl"):
            k = f"{en_name}_{ex_tag}"
            for acc_k in ("cap8", "pertf_k1", "global_k1"):
                s = axis_a_summary[k][acc_k]
                sh = s.get("blocked_cap_shadow_2t_r", 0.0)
                lines.append(
                    f"| {k} | {acc_k} | {s['n']} | {s['sum_2t_r']} | {s['sum_1t_r']} | {s['sum_d57_r']} | {s['wr_2t_pct']} | {s['dd_2t_r']} | {s['mar_r']} | {s['extop2_2t_r']} | {s['sym_median_2t_r']} | {s['h1_2t_r']}/{s['h2_2t_r']} | {sh} |"
                )

    lines.extend([
        "",
        "新增单明细（相对 `B0_Base` 新放行交易）：",
        "",
        "| 新增桶 | 笔数 | `2t 净R` | `均2t R` | `WR_2t%` | `H1_2t` | `H2_2t` |",
        "| :--- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ])
    for ak, s in added_summary.items():
        lines.append(
            f"| {ak} | {s['n']} | {s['sum_2t_r']} | {s['avg_2t_r']} | {s['wr_2t_pct']} | {s['h1_2t_r']} | {s['h2_2t_r']} |"
        )

    lines.extend([
        "",
        "## 2. 轴 B：波段大背景动态离场路由（入场锁定 `B0_Base` · `Step 3A` 同单配对 + `Cap8`）",
        "",
        "| 离场方案 | `Step3A 笔数` | `Step3A 2t R` | `Top5%留存` | `Cap8 笔数` | `Cap8 2t R` | `Cap8 1t R` | `DD_2t` | `MAR_R` | `ExTop2` | `H1/H2` |",
        "| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: |",
    ])
    for k in ("X0_StepBE", "X1_ORX6", "X2_DS1", "X3_MacroRoute_ORX6", "X4_MacroRoute_DS1"):
        p = axis_b_summary[k]["step3a_paired"]
        c8 = axis_b_summary[k]["cap8"]
        lines.append(
            f"| {k} | {p['n']} | {p['sum_2t_r']} | {p['top5_ret_vs_x1_pct']} | {c8['n']} | {c8['sum_2t_r']} | {c8['sum_1t_r']} | {c8['dd_2t_r']} | {c8['mar_r']} | {c8['extop2_2t_r']} | {c8['h1_2t_r']}/{c8['h2_2t_r']} |"
        )

    md_text = "\n".join(lines) + "\n"
    MD_OUT.write_text(md_text, encoding="utf-8")
    ver_ok, ver_missing = verify_report_numbers_in_json(md_text, payload)
    payload["report_num_verify"] = {"ok": ver_ok, "missing": ver_missing}
    JSON_OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[Run {RUN_ID}] DONE in {elapsed}s. Hypotheses={payload['hypotheses']}, report_num_verify={ver_ok} (missing={ver_missing[:5]})")


if __name__ == "__main__":
    main()
