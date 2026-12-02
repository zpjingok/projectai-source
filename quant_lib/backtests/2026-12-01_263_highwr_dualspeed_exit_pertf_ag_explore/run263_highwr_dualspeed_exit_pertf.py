#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Run 263 (`explore` · `exit` · `D-78` Gate 3 Dual-Speed 1-Lot Exit & Per-TF Routing Sandbox):
  Locks `Run 262` `v2` regime & entry modules (`seq_arc_cascade_v2`, `window_queue_pinch_v2`,
  `scurve_evo3_v2`, `inflight_curv_rainbow_v2`, `steep_corridor_sync_v2`) 100% untouched and executes
  two-step Gate 3 evaluation (`D-72 / D-78 / D-81`) across `Design_2025_2026 ONLY` (15 standard
  Tianqin contracts ex-`au/ag`, active 8 TFs `3m..1d` skipping `15m`; `Val_Look=0, MT4_Look=0`):
    - Step 3A: Exact 1-to-1 same-trade paired comparison across 5 1-lot All-In/All-Out policies
      (`X0_StepBE_Base`, `X1_ORX6_OrbitPuff`, `DS1_DualSpeed_RunnerHold_BurstHarvest`,
      `DS2_HighWR_BE080_NonDumpRatchet`, `DS3_UltraWR_BE065_FastLock`), decomposed into
      `ever_grand_runner=True` (`Top 5%` fat-tail retention) vs `ever_grand_runner=False` (local burst).
    - Step 3B: Streaming `Per-TF K=1` per timeframe + `Global K=1` single-slot per symbol +
      `Cap_FreeBE=8` (`100W RMB`, `1R=0.5%`) portfolio simulation with full `D-81` metrics
      (`MAR_R`, `ExTop2_R`, 15-symbol median, `Blocked-Signal Shadow R`) and 20-seed same-exit random.
"""
from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor
import hashlib
import json
import math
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

RUN_ID = 263
RUN_DIR = Path(__file__).resolve().parent
ROOT = Path("/Users/zpjing/Downloads/ProjectAI/S_Research")

for _p in (ROOT, ROOT / "research-ui", ROOT / "live_monitor"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import data_adapter  # noqa: E402
from e08_backtest.core_v1.report import verify_report_numbers_in_json  # noqa: E402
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
    DS2_HIGHWR_BE080_RATCHET,
    DS3_ULTRAWR_BE065_FASTLOCK,
    DUALSPEED_EXIT_POLICIES,
    X0_STEPBE_BASE,
    X1_ORX6_ORBIT_PUFF,
    precompute_dualspeed_exit_context,
    simulate_dualspeed_exit_causal,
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

JSON_OUT = RUN_DIR / "result.json"
MD_OUT = RUN_DIR / "report.md"
MANIFEST_OUT = RUN_DIR / "samples_manifest.json"

DESIGN_START_TS = 1735689600
DESIGN_END_TS = 1796169600
SPLIT_2026_TS = 1767225600
SPAN_YEARS = max(0.1, float(DESIGN_END_TS - DESIGN_START_TS) / (365.25 * 86400.0))
WARMUP_BARS = 140
N_RAND_SEEDS = 20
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
TF_SEC: Dict[str, int] = {
    "3m": 180,
    "5m": 300,
    "10m": 600,
    "30m": 1800,
    "60m": 3600,
    "120m": 7200,
    "240m": 14400,
    "1d": 86400,
}
# Higher TF rank wins same-timestamp cross-TF tie-break in Global K=1 / Portfolio
TF_PRIO: Dict[str, int] = {tf: i for i, tf in enumerate(ACTIVE_8TFS)}

FROZEN_V1_EXPECTED: Dict[str, Tuple[Path, str]] = {
    "ma_primitives_arc": (ROOT / "quant_lib/regimes/ma_primitives/arc.py", "1f2417721a06"),
    "box_ma_comp_v1": (ROOT / "quant_lib/regimes/box_ma_compression_fsm/box_ma_comp_v1.py", "e384237d99e4"),
    "orbit_rail_exit_v2": (ROOT / "quant_lib/exits/orbit_rail_exit/orbit_rail_exit_v2.py", "f21eb492e5d7"),
    "seq_arc_cascade_v1": (ROOT / "quant_lib/regimes/seq_arc_cascade_fsm/seq_arc_cascade_v1.py", "ae339db64be6"),
    "trend_youth_vigor_v1": (ROOT / "quant_lib/regimes/trend_youth_vigor_fsm/trend_youth_vigor_v1.py", "5021ef73d923"),
    "window_queue_pinch_v1": (ROOT / "quant_lib/regimes/window_queue_pinch_fsm/window_queue_pinch_v1.py", "363ef1e1ef0a"),
    "inflight_curv_rainbow_v1": (ROOT / "quant_lib/entries/inflight_curv_rainbow/inflight_curv_rainbow_v1.py", "43b4c1fa1e69"),
    "steep_corridor_sync_v1": (ROOT / "quant_lib/entries/steep_corridor_sync/steep_corridor_sync_v1.py", "fb6cc12c54e7"),
    "scurve_evo3_v1": (ROOT / "quant_lib/entries/s_curve/scurve_evo3_v1.py", "698a1ef267d0"),
}

# Realistic D-57 round-trip cost in ticks (intraday / overnight) per symbol, matching Run 77 / core_v1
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


def _det_seed(tag: str, seed_idx: int) -> int:
    return int.from_bytes(
        hashlib.blake2b(f"r263|{tag}|{seed_idx}".encode("utf-8"), digest_size=8).digest(),
        "little",
    )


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


def _sim_pertf_k1(trades_all_cands: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Causal `Per-TF K=1` streaming selector (1-lot All-In / All-Out: new trade allowed only after prior `exit_idx`)."""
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


def _worker_symbol(sym: str) -> Dict[str, Any]:
    tick = float(safe_tick(sym))
    cost_info = _build_cost_info(sym, tick)

    # Store pre-simulated trade outcomes for every candidate across 5 policies!
    # Because exit simulation for a candidate `(j, side)` depends ONLY on `(j .. max_idx)` of its own `(sym, tf)` series,
    # pre-simulating all 5 policies once per raw candidate lets us run Step 3A paired, Step 3B Per-TF K=1,
    # Global K=1, and Cap_FreeBE=8 portfolio EXACTLY!
    paired_3a: Dict[str, Dict[str, List[Dict[str, Any]]]] = {
        src: {pol: [] for pol in DUALSPEED_EXIT_POLICIES} for src in ("EVO3", "ICR", "SCS", "ROUTED")
    }
    stream_3b_pertf: Dict[str, Dict[str, List[Dict[str, Any]]]] = {
        src: {pol: [] for pol in DUALSPEED_EXIT_POLICIES} for src in ("EVO3", "ICR", "SCS", "ROUTED")
    }
    routed_all_cands_by_pol: Dict[str, List[Dict[str, Any]]] = {pol: [] for pol in DUALSPEED_EXIT_POLICIES}
    rand_same_exit: Dict[Tuple[str, str], Tuple[np.ndarray, int]] = {}

    for tf in ACTIVE_8TFS:
        res = data_adapter.bars(ROOT, sym, tf, limit=1_000_000, contract_id=f"tianqin:{sym}")
        bars = sorted(res["bars"] if isinstance(res, dict) else res, key=lambda b: int(b["time"]))
        n = len(bars)
        if n < WARMUP_BARS + 20:
            continue

        o = np.array([float(b["open"]) for b in bars], dtype=np.float64)
        h = np.array([float(b["high"]) for b in bars], dtype=np.float64)
        l = np.array([float(b["low"]) for b in bars], dtype=np.float64)
        c = np.array([float(b["close"]) for b in bars], dtype=np.float64)
        times_c = _close_ts_arr(bars, tf)

        # Restrict evaluation horizon to DESIGN_END_TS (zero post-cutoff leakage)
        in_design_mask = (times_c >= DESIGN_START_TS) & (times_c <= DESIGN_END_TS)
        if not np.any(in_design_mask):
            continue
        max_design_idx = int(np.where(times_c <= DESIGN_END_TS)[0][-1])
        if max_design_idx <= WARMUP_BARS + 5:
            continue

        pctx = precompute_ma_primitives_context(o, h, l, c, periods=(3, 5, 10, 20, 35, 50, 60, 120, 168, 300))
        bctx = precompute_box_ma_comp_context(o, h, l, c, shared_prim_ctx=pctx)
        sac2_ctx = precompute_seq_arc_cascade_v2_context(o, h, l, c, shared_prim_ctx=pctx, shared_box_ctx=bctx)
        tyv_ctx = precompute_trend_youth_vigor_context(o, h, l, c, shared_prim_ctx=pctx, shared_box_ctx=bctx)
        wqp1_ctx = precompute_window_queue_pinch_context(o, h, l, c, shared_prim_ctx=pctx)
        wqp2_ctx = precompute_window_queue_pinch_v2_context(
            o, h, l, c, shared_prim_ctx=pctx, shared_box_ctx=bctx, shared_tyv_ctx=tyv_ctx, shared_wqp_v1_ctx=wqp1_ctx
        )

        evo_ctx = precompute_scurve_evo3_v2_context(
            o, h, l, c, shared_prim_ctx=pctx, shared_box_ctx=bctx, shared_sac_v2_ctx=sac2_ctx, shared_tyv_ctx=tyv_ctx, shared_wqp_v2_ctx=wqp2_ctx
        )
        icr_ctx = precompute_inflight_curv_rainbow_v2_context(
            o, h, l, c, shared_prim_ctx=pctx, shared_box_ctx=bctx, shared_sac_v2_ctx=sac2_ctx, shared_tyv_ctx=tyv_ctx, shared_wqp_v2_ctx=wqp2_ctx
        )
        scs_ctx = precompute_steep_corridor_sync_v2_context(
            o, h, l, c, shared_prim_ctx=pctx, shared_box_ctx=bctx, shared_sac_v2_ctx=sac2_ctx, shared_tyv_ctx=tyv_ctx, shared_wqp_v2_ctx=wqp2_ctx
        )
        ds_ctx = precompute_dualspeed_exit_context(
            o, h, l, c, shared_prim_ctx=pctx, shared_box_ctx=bctx, shared_sac_v2_ctx=sac2_ctx, shared_wqp_v1_ctx=wqp1_ctx
        )

        min_evo, min_fast, enf_y, app_w = tf_shield_params(tf)
        evo_raw = [
            s
            for sd in (1, -1)
            for s in scan_scurve_evo3_v2_entries(
                evo_ctx, sd, tick=tick, formulation=EVO3_V2_F3_SHIELDED_HIGHWR, min_stop_ticks=min_evo, enforce_youth_cap=enf_y, apply_wqp_veto=app_w
            )
            if WARMUP_BARS <= int(s["j"]) < max_design_idx and DESIGN_START_TS <= int(times_c[int(s["j"])]) <= DESIGN_END_TS
        ]
        icr_raw = [
            s
            for sd in (1, -1)
            for s in scan_inflight_curv_rainbow_v2_entries(
                icr_ctx, sd, tick=tick, formulation=ICR_V2_F3_SHIELDED_HIGHWR, min_stop_ticks=min_fast, enforce_youth_cap=enf_y, apply_wqp_veto=app_w
            )
            if WARMUP_BARS <= int(s["j"]) < max_design_idx and DESIGN_START_TS <= int(times_c[int(s["j"])]) <= DESIGN_END_TS
        ]
        scs_raw = [
            s
            for sd in (1, -1)
            for s in scan_steep_corridor_sync_v2_entries(
                scs_ctx, sd, tick=tick, formulation=SCS_V2_F3_PRORAIL_HIGHWR, min_stop_ticks=min_fast, enforce_youth_cap=enf_y, apply_wqp_veto=app_w
            )
            if WARMUP_BARS <= int(s["j"]) < max_design_idx and DESIGN_START_TS <= int(times_c[int(s["j"])]) <= DESIGN_END_TS
        ]
        routed_raw = route_highwr_entries_for_tf(tf, evo_raw, icr_raw, scs_raw)

        # Cache exit simulations by `(j, side, sl_p, risk, scale_f, scale_m, policy)`
        sim_memo: Dict[Tuple[int, int, float, float, int, int, str], Dict[str, Any]] = {}

        def _eval_cand(s: Dict[str, Any], pol: str, sub_src: str) -> Dict[str, Any]:
            j = int(s["j"])
            sd = int(s["side"])
            sl = float(s["sl_p"])
            rk = float(s["risk"])
            sf = int(s.get("scale_f", 5))
            sm = int(s.get("scale_m", 10))
            mkey = (j, sd, round(sl, 6), round(rk, 6), sf, sm, pol)
            sr = sim_memo.get(mkey)
            if sr is None:
                sr = simulate_dualspeed_exit_causal(
                    ds_ctx, j, max_design_idx, sd, sl, rk, cost_info, times_c, policy=pol, scale_f=sf, scale_m=sm
                )
                sim_memo[mkey] = sr
            return {
                "sym": sym,
                "tf": tf,
                "tf_prio": TF_PRIO[tf],
                "sub_source": sub_src,
                "j": j,
                "side": sd,
                "entry_close_ts": int(times_c[j]),
                "exit_idx": int(sr["exit_idx"]),
                "exit_close_ts": int(sr["exit_close_ts"]),
                "breakeven_close_ts": sr["breakeven_close_ts"],
                "bars_held": int(sr["bars_held"]),
                "exit_reason": str(sr["exit_reason"]),
                "ever_grand_runner": bool(sr["ever_grand_runner"]),
                "mfe_r": float(sr["mfe_r"]),
                "net_1t_r": float(sr["net_1t_r"]),
                "net_2t_r": float(sr["net_2t_r"]),
                "net_d57_r": float(sr["net_d57_r"]),
                "risk": rk,
            }

        for src_name, raw_list in (
            ("EVO3", evo_raw),
            ("ICR", icr_raw),
            ("SCS", scs_raw),
            ("ROUTED", routed_raw),
        ):
            if not raw_list:
                continue
            by_pol_cands: Dict[str, List[Dict[str, Any]]] = {}
            for pol in DUALSPEED_EXIT_POLICIES:
                by_pol_cands[pol] = [
                    _eval_cand(s, pol, str(s.get("sub_source", src_name))) for s in raw_list
                ]
                stream_3b_pertf[src_name][pol].extend(_sim_pertf_k1(by_pol_cands[pol]))
                if src_name == "ROUTED":
                    routed_all_cands_by_pol[pol].extend(by_pol_cands[pol])

            # Step 3A: Lock exact `X1_ORX6_OrbitPuff` Per-TF K=1 accepted `(j, side)` indices and evaluate all 5 exits 1-to-1!
            base_x1_accepted = _sim_pertf_k1(by_pol_cands[X1_ORX6_ORBIT_PUFF])
            locked_js = {(int(r["j"]), int(r["side"])) for r in base_x1_accepted}
            for pol in DUALSPEED_EXIT_POLICIES:
                paired_3a[src_name][pol].extend([r for r in by_pol_cands[pol] if (int(r["j"]), int(r["side"])) in locked_js])

        # 20-seed matched same-exit random baseline for `ROUTED × DS1` & `ROUTED × X1_ORX6`
        atr = pctx["atr"]
        elig_j = np.where(
            (np.arange(n) >= WARMUP_BARS)
            & (np.arange(n) < max_design_idx - 2)
            & (times_c >= DESIGN_START_TS)
            & (times_c <= DESIGN_END_TS)
            & np.isfinite(atr)
            & (atr > 1e-9)
        )[0]
        if len(elig_j) > 0:
            for pol_r in (X1_ORX6_ORBIT_PUFF, DS1_DUALSPEED_BALANCED, DS2_HIGHWR_BE080_RATCHET):
                acc_evs = [r for r in stream_3b_pertf["ROUTED"][pol_r] if r["tf"] == tf]
                if not acc_evs:
                    continue
                med_rk_atr = float(np.median([r["risk"] / max(float(atr[r["j"]]), 1e-9) for r in acc_evs]))
                n_pos = sum(1 for r in acc_evs if r["side"] == 1)
                n_neg = sum(1 for r in acc_evs if r["side"] == -1)
                r_sums = np.zeros(N_RAND_SEEDS, dtype=np.float64)
                for s_i in range(N_RAND_SEEDS):
                    rng = np.random.default_rng(_det_seed(f"{sym}|{tf}|{pol_r}", s_i))
                    tot_r = 0.0
                    for sd_c, cnt_c in ((1, n_pos), (-1, n_neg)):
                        if cnt_c <= 0:
                            continue
                        picks = rng.choice(elig_j, size=cnt_c, replace=len(elig_j) < cnt_c)
                        for pj in picks:
                            pji = int(pj)
                            ep_r = float(c[pji])
                            rk_r = max(med_rk_atr * float(atr[pji]), 8.0 * tick)
                            sl_r = ep_r - float(sd_c) * rk_r
                            sr_r = simulate_dualspeed_exit_causal(
                                ds_ctx, pji, max_design_idx, sd_c, sl_r, rk_r, cost_info, times_c, policy=pol_r
                            )
                            tot_r += float(sr_r["net_2t_r"])
                    r_sums[s_i] = tot_r
                rand_same_exit[(pol_r, tf)] = (r_sums, len(acc_evs))

    return {
        "sym": sym,
        "paired_3a": paired_3a,
        "stream_3b_pertf": stream_3b_pertf,
        "routed_all_cands_by_pol": routed_all_cands_by_pol,
        "rand_same_exit": rand_same_exit,
    }


def _summarize_trades(trades: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    n = len(trades)
    if n == 0:
        return {
            "n": 0,
            "n_per_yr": 0.0,
            "wr_1t_pct": 0.0,
            "wr_2t_pct": 0.0,
            "sum_1t_r": 0.0,
            "sum_d57_r": 0.0,
            "sum_2t_r": 0.0,
            "avg_2t_r": 0.0,
            "pf_2t": 0.0,
            "maxdd_2t_r": 0.0,
            "mar_2t": 0.0,
            "h1_2t_r": 0.0,
            "h2_2t_r": 0.0,
        }

    ordered = sorted(trades, key=lambda r: (int(r["exit_close_ts"]), int(r["entry_close_ts"])))
    r1 = np.array([float(r["net_1t_r"]) for r in ordered], dtype=np.float64)
    rd = np.array([float(r["net_d57_r"]) for r in ordered], dtype=np.float64)
    r2 = np.array([float(r["net_2t_r"]) for r in ordered], dtype=np.float64)

    eq = np.cumsum(r2)
    pk = np.maximum.accumulate(np.insert(eq, 0, 0.0))[1:]
    dd = float(np.max(pk - eq)) if len(eq) else 0.0

    s2 = float(np.sum(r2))
    ann_r = s2 / SPAN_YEARS
    mar = ann_r / max(dd, 1.0)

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


def _simulate_portfolio_account(
    all_cands: Sequence[Dict[str, Any]],
    *,
    mode: str,
) -> Dict[str, Any]:
    """Simulate 15-symbol account under:
      - `mode='global_k1'`: Strict 1-lot single-slot per symbol across all 8 TFs (`exit_close_ts` release) + same-timestamp dedup.
      - `mode='freebe_cap8'`: `D-72 / D-81` cross-TF `FreeBE` stacking per symbol + global un-breakeven `Cap_FreeBE=8` + `Blocked-Signal Shadow R`.
    """
    # Sort by entry_close_ts, preferring higher TF (`-tf_prio`) on exact timestamp ties (`D-72` Lock 1)
    ordered = sorted(
        all_cands,
        key=lambda r: (int(r["entry_close_ts"]), -int(r["tf_prio"]), str(r["sym"]), -int(r["side"])),
    )

    accepted: List[Dict[str, Any]] = []
    blocked_cap: List[Dict[str, Any]] = []

    # Active positions list: dicts with `sym`, `tf`, `exit_close_ts`, `free_risk_ts`
    active_pos: List[Dict[str, Any]] = []
    seen_sym_ts: set[Tuple[str, int]] = set()

    for cand in ordered:
        ts_e = int(cand["entry_close_ts"])
        sym = str(cand["sym"])
        tf = str(cand["tf"])

        # Same physical timestamp cross-TF dedup (`D-72` Lock 1)
        if (sym, ts_e) in seen_sym_ts:
            continue

        # Purge closed positions
        active_pos = [p for p in active_pos if int(p["exit_close_ts"]) > ts_e]

        if mode == "global_k1":
            if any(p["sym"] == sym for p in active_pos):
                continue
        else:
            # Same-(sym, tf) always K=1 until exit
            if any(p["sym"] == sym and p["tf"] == tf for p in active_pos):
                continue
            # Same-sym cross-TF requires prior position on that symbol to have reached breakeven (`free_risk_ts <= ts_e`)
            if any(p["sym"] == sym and int(p["free_risk_ts"]) > ts_e for p in active_pos):
                continue
            # Global un-breakeven concurrent risk cap `Cap_FreeBE = 8`
            open_risk_cnt = sum(1 for p in active_pos if int(p["free_risk_ts"]) > ts_e)
            if open_risk_cnt >= CAP_FREEBE:
                blocked_cap.append(cand)
                continue

        seen_sym_ts.add((sym, ts_e))
        be_ts = cand["breakeven_close_ts"]
        free_ts = int(be_ts) if (be_ts is not None and int(be_ts) < int(cand["exit_close_ts"])) else int(cand["exit_close_ts"])
        active_pos.append({"sym": sym, "tf": tf, "exit_close_ts": int(cand["exit_close_ts"]), "free_risk_ts": free_ts})
        accepted.append(cand)

    base_st = _summarize_trades(accepted)
    sym_totals = {
        s: float(sum(float(r["net_2t_r"]) for r in accepted if r["sym"] == s))
        for s in CONTRACTS_15
    }
    sorted_vals = sorted(sym_totals.values(), reverse=True)
    ex_top2 = float(sum(sorted_vals[2:])) if len(sorted_vals) >= 2 else 0.0
    med_sym = float(np.median(sorted_vals)) if sorted_vals else 0.0
    pos_syms = int(sum(1 for v in sorted_vals if v > 0.0))
    blocked_r = round(float(sum(float(r["net_2t_r"]) for r in blocked_cap)), 2)

    return {
        **base_st,
        "ex_top2_2t_r": round(ex_top2, 2),
        "median_sym_2t_r": round(med_sym, 2),
        "pos_syms_15": pos_syms,
        "blocked_cap_n": len(blocked_cap),
        "blocked_shadow_2t_r": blocked_r,
    }


def _compute_paired_3a_summary(paired_by_pol: Dict[str, List[Dict[str, Any]]]) -> Dict[str, Any]:
    base_list = sorted(paired_by_pol[X1_ORX6_ORBIT_PUFF], key=lambda r: (r["sym"], r["tf"], r["j"], r["side"]))
    n_tot = len(base_list)
    if n_tot == 0:
        return {}

    # Lock `runner` vs `burst` trade subsets on `X1_ORX6` so all 5 policies compare identical trade partitions
    base_runner_keys = {
        (r["sym"], r["tf"], int(r["j"]), int(r["side"]))
        for r in base_list
        if r["ever_grand_runner"]
    }

    # Identify Top 5% fat-tail indices on `X1_ORX6`
    top_k = max(1, int(math.ceil(0.05 * n_tot)))
    ranked_idx = sorted(range(n_tot), key=lambda idx: float(base_list[idx]["net_2t_r"]), reverse=True)
    top5_keys = {
        (base_list[i]["sym"], base_list[i]["tf"], int(base_list[i]["j"]), int(base_list[i]["side"]))
        for i in ranked_idx[:top_k]
        if float(base_list[i]["net_2t_r"]) > 0.30
    }
    base_top5_sum = max(
        1e-9,
        sum(
            float(r["net_2t_r"])
            for r in base_list
            if (r["sym"], r["tf"], int(r["j"]), int(r["side"])) in top5_keys
        ),
    )

    out: Dict[str, Any] = {}
    for pol in DUALSPEED_EXIT_POLICIES:
        plist = sorted(paired_by_pol[pol], key=lambda r: (r["sym"], r["tf"], r["j"], r["side"]))
        st_all = _summarize_trades(plist)
        runners = [
            r for r in plist if (r["sym"], r["tf"], int(r["j"]), int(r["side"])) in base_runner_keys
        ]
        bursts = [
            r for r in plist if (r["sym"], r["tf"], int(r["j"]), int(r["side"])) not in base_runner_keys
        ]
        top5_sum_pol = sum(
            float(r["net_2t_r"])
            for r in plist
            if (r["sym"], r["tf"], int(r["j"]), int(r["side"])) in top5_keys
        )
        out[pol] = {
            **st_all,
            "runner_n": len(runners),
            "runner_2t_r": round(float(sum(float(r["net_2t_r"]) for r in runners)), 2),
            "burst_n": len(bursts),
            "burst_2t_r": round(float(sum(float(r["net_2t_r"]) for r in bursts)), 2),
            "burst_wr_2t_pct": round(
                float(np.mean([float(r["net_2t_r"]) > 0.0 for r in bursts]) * 100.0), 2
            )
            if bursts
            else 0.0,
            "top5_fattail_ret_pct": round(100.0 * top5_sum_pol / base_top5_sum, 2),
        }
    return out


def _render_report(res: Dict[str, Any]) -> str:
    p0 = res["p0"]
    s3a = res["step3a_routed"]
    s3b_acc = res["step3b_accounts"]
    s3b_tf = res["step3b_routed_by_tf"]
    rnd = res["random_same_exit"]
    verdicts = res["verdicts"]

    lines: List[str] = [
        f"# Run {res['run_id']} (`explore` · `exit` · `D-78` Gate 3): 1手全进全出双速离场 × 分周期正交路由沙盒 (`Per-TF K=1` / `Global K=1` / `Cap8`)",
        "",
        f"> 宪法锁：`Design_2025_2026 ONLY`（标准品种 `{p0['contracts_count']}`，去金银 `{p0['au_ag_excluded']}`；活跃 `{p0['active_tfs_count']}` 周期 `3m..1d` 去 `15m`；`Val_Look={p0['val_look']}`，`MT4_Look={p0['mt4_look']}`，冻结 `{p0['frozen_v1_count']}` 个模块校验 `{p0['frozen_all_ok']}`，耗时 `{res['elapsed_sec']}s`）。",
        f"- 新模块 SHA12：`dualspeed_rail_fast_exit_v1={p0['ds_exit_sha12']}`，`highwr_evo3_icr_scs_dualspeed_v1={p0['strat_sha12']}`，脚本 `{p0['script_sha12']}`。",
        "",
        "## 1. Step 3A：同单 1 对 1 配对（锁死 `ROUTED_v2_F3 × X1_ORX6` 同一批入场单，1 手全进全出）",
        "",
        "| 离场方案 | N | WR_1t% | WR_2t% | Net_1t_R | Net_D57_R | Net_2t_R | 慢轨主升桶R (N) | 无外轨局部波桶R (WR_2t%) | Top5%肥尾留存% |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for pol, d in s3a.items():
        lines.append(
            f"| `{pol}` | {d['n']} | {d['wr_1t_pct']} | {d['wr_2t_pct']} | {d['sum_1t_r']} | {d['sum_d57_r']} | {d['sum_2t_r']} | {d['runner_2t_r']} ({d['runner_n']}) | {d['burst_2t_r']} ({d['burst_wr_2t_pct']}%) | {d['top5_fattail_ret_pct']} |"
        )

    lines.extend(
        [
            "",
            "## 2. Step 3B：全账户流式仿真（`Per-TF K=1` 汇总 vs 单品种单槽 `Global K=1` vs `100W Cap8` · 含 `D-81` 指标）",
            "",
            "| 组合与仓位锁 | 离场方案 | N (年均) | WR_1t% | WR_2t% | Net_1t_R | Net_D57_R | Net_2t_R | MaxDD_R | MAR_R | ExTop2_R | 品种中位R | 正品种/15 | 满槽拒单R |",
            "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for k_acc, d in s3b_acc.items():
        grp, pol = k_acc.split("|")
        lines.append(
            f"| `{grp}` | `{pol}` | {d['n']} ({d['n_per_yr']}) | {d['wr_1t_pct']} | {d['wr_2t_pct']} | {d['sum_1t_r']} | {d['sum_d57_r']} | {d['sum_2t_r']} | {d['maxdd_2t_r']} | {d['mar_2t']} | {d['ex_top2_2t_r']} | {d['median_sym_2t_r']} | {d['pos_syms_15']} | {d['blocked_shadow_2t_r']} |"
        )

    lines.extend(
        [
            "",
            "## 3. 分周期 `Per-TF K=1` 明细拆表（`ROUTED_v2_F3` 下 `X1_ORX6` vs `DS1_DualSpeed` vs `DS2_BE080` vs `DS3_BE065`）",
            "",
            "| 周期 | 离场方案 | N (年均) | WR_1t% | WR_2t% | Net_1t_R | Net_D57_R | Net_2t_R | Avg_2t_R | MaxDD_R | H1_2025 | H2_2026 |",
            "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for k_tf, d in s3b_tf.items():
        tf, pol = k_tf.split("|")
        lines.append(
            f"| `{tf}` | `{pol}` | {d['n']} ({d['n_per_yr']}) | {d['wr_1t_pct']} | {d['wr_2t_pct']} | {d['sum_1t_r']} | {d['sum_d57_r']} | {d['sum_2t_r']} | {d['avg_2t_r']} | {d['maxdd_2t_r']} | {d['h1_2t_r']} | {d['h2_2t_r']} |"
        )

    lines.extend(
        [
            "",
            "## 4. 20 种子同离场随机对照（`ROUTED_v2_F3 Per-TF K=1`）与假说裁决",
        ]
    )
    for pol_r, rd in rnd.items():
        lines.append(
            f"- `{pol_r}`：策略均 R `{rd['strat_avg_2t_r']}` vs 同离场随机 `{rd['rand_avg_2t_r']}`，净增量 `{rd['delta_avg_2t_r']}` (`z={rd['z_rand']}`，胜出种子 `{rd['seeds_beaten']}/{rd['n_seeds']}`)。"
        )
    lines.extend(
        [
            f"- `H_G3_PAIR`: `{verdicts['H_G3_PAIR']}`",
            f"- `H_G3_WR_FRONTIER`: `{verdicts['H_G3_WR_FRONTIER']}`",
            f"- `H_G3_ROUTED_FREQ`: `{verdicts['H_G3_ROUTED_FREQ']}`",
            "",
        ]
    )
    return "\n".join(lines)


def main() -> None:
    t0 = time.time()
    frozen_ok = True
    frozen_sha: Dict[str, Any] = {}
    for k, (p, exp) in FROZEN_V1_EXPECTED.items():
        act = _sha12(p)
        ok = act == exp
        if not ok:
            frozen_ok = False
        frozen_sha[k] = {"expected": exp, "actual": act, "ok": ok}
    if not frozen_ok:
        raise AssertionError(f"Frozen SHA12 mismatch: {frozen_sha}")

    p0 = {
        "contracts_count": len(CONTRACTS_15),
        "active_tfs_count": len(ACTIVE_8TFS),
        "muted_tf_min": 15,
        "lot_size": 1,
        "gate_stage": 3,
        "report_sections": [1, 2, 3, 4],
        "cap_freebe": CAP_FREEBE,
        "account_rmb_w": 100,
        "rand_seeds": N_RAND_SEEDS,
        "top_pct_thr": 5,
        "au_ag_excluded": ("KQ.i@SHFE.au" not in CONTRACTS_15) and ("KQ.i@SHFE.ag" not in CONTRACTS_15),
        "val_look": 0,
        "mt4_look": 0,
        "frozen_v1_count": len(FROZEN_V1_EXPECTED),
        "frozen_all_ok": frozen_ok,
        "frozen_sha12": frozen_sha,
        "ds_exit_sha12": _sha12(ROOT / "quant_lib/exits/dualspeed_rail_fast_exit/dualspeed_rail_fast_exit_v1.py"),
        "strat_sha12": _sha12(ROOT / "quant_lib/strategies/highwr_evo3_icr_scs_dualspeed_v1.py"),
        "script_sha12": _sha12(Path(__file__)),
    }

    paired_3a_all: Dict[str, Dict[str, List[Dict[str, Any]]]] = {
        src: {pol: [] for pol in DUALSPEED_EXIT_POLICIES} for src in ("EVO3", "ICR", "SCS", "ROUTED")
    }
    stream_3b_all: Dict[str, Dict[str, List[Dict[str, Any]]]] = {
        src: {pol: [] for pol in DUALSPEED_EXIT_POLICIES} for src in ("EVO3", "ICR", "SCS", "ROUTED")
    }
    routed_cands_all: Dict[str, List[Dict[str, Any]]] = {pol: [] for pol in DUALSPEED_EXIT_POLICIES}
    rand_map: Dict[str, Tuple[np.ndarray, int]] = {}

    max_w = min(8, os.cpu_count() or 4)
    with ProcessPoolExecutor(max_workers=max_w) as ex:
        for w in ex.map(_worker_symbol, CONTRACTS_15):
            for src in ("EVO3", "ICR", "SCS", "ROUTED"):
                for pol in DUALSPEED_EXIT_POLICIES:
                    paired_3a_all[src][pol].extend(w["paired_3a"][src][pol])
                    stream_3b_all[src][pol].extend(w["stream_3b_pertf"][src][pol])
            for pol in DUALSPEED_EXIT_POLICIES:
                routed_cands_all[pol].extend(w["routed_all_cands_by_pol"][pol])
            for (pol_r, _tf), (s_arr, cnt) in w["rand_same_exit"].items():
                prev = rand_map.get(pol_r)
                rand_map[pol_r] = (s_arr.copy(), cnt) if prev is None else (prev[0] + s_arr, prev[1] + cnt)

    step3a_routed = _compute_paired_3a_summary(paired_3a_all["ROUTED"])
    step3a_by_src = {src: _compute_paired_3a_summary(paired_3a_all[src]) for src in ("EVO3", "ICR", "SCS")}

    # Step 3B account table: Per-TF K=1 sum (EVO3 solo vs ROUTED), Global K=1, and FreeBE Cap=8
    step3b_accounts: Dict[str, Any] = {}
    for src_lbl, src_k in (("EVO3_Solo_PerTF_K1", "EVO3"), ("ROUTED_PerTF_K1", "ROUTED")):
        for pol in (X1_ORX6_ORBIT_PUFF, DS1_DUALSPEED_BALANCED, DS2_HIGHWR_BE080_RATCHET, DS3_ULTRAWR_BE065_FASTLOCK):
            t_list = stream_3b_all[src_k][pol]
            st = _summarize_trades(t_list)
            sym_t = {s: float(sum(float(r["net_2t_r"]) for r in t_list if r["sym"] == s)) for s in CONTRACTS_15}
            sv = sorted(sym_t.values(), reverse=True)
            step3b_accounts[f"{src_lbl}|{pol}"] = {
                **st,
                "ex_top2_2t_r": round(float(sum(sv[2:])), 2),
                "median_sym_2t_r": round(float(np.median(sv)), 2),
                "pos_syms_15": int(sum(1 for v in sv if v > 0.0)),
                "blocked_cap_n": 0,
                "blocked_shadow_2t_r": 0.0,
            }

    for pol in DUALSPEED_EXIT_POLICIES:
        step3b_accounts[f"ROUTED_Global_K1|{pol}"] = _simulate_portfolio_account(
            routed_cands_all[pol], mode="global_k1"
        )
        step3b_accounts[f"ROUTED_Cap8_100W|{pol}"] = _simulate_portfolio_account(
            routed_cands_all[pol], mode="freebe_cap8"
        )

    step3b_routed_by_tf: Dict[str, Any] = {}
    for tf in ACTIVE_8TFS:
        for pol in (X1_ORX6_ORBIT_PUFF, DS1_DUALSPEED_BALANCED, DS2_HIGHWR_BE080_RATCHET, DS3_ULTRAWR_BE065_FASTLOCK):
            sub_tf = [r for r in stream_3b_all["ROUTED"][pol] if r["tf"] == tf]
            step3b_routed_by_tf[f"{tf}|{pol}"] = _summarize_trades(sub_tf)

    random_same_exit: Dict[str, Any] = {}
    for pol_r in (X1_ORX6_ORBIT_PUFF, DS1_DUALSPEED_BALANCED, DS2_HIGHWR_BE080_RATCHET):
        st_p = _summarize_trades(stream_3b_all["ROUTED"][pol_r])
        s_arr, cnt = rand_map.get(pol_r, (np.zeros(N_RAND_SEEDS), 0))
        if cnt > 0:
            r_means = s_arr / float(cnt)
            r_mu = float(np.mean(r_means))
            r_sd = float(np.std(r_means, ddof=1))
            d_mu = st_p["avg_2t_r"] - r_mu
            z_r = d_mu / r_sd if r_sd > 1e-9 else 0.0
            beaten = int(np.sum(st_p["sum_2t_r"] > s_arr))
        else:
            r_mu, d_mu, z_r, beaten = 0.0, 0.0, 0.0, 0
        random_same_exit[pol_r] = {
            "strat_avg_2t_r": round(float(st_p["avg_2t_r"]), 4),
            "rand_avg_2t_r": round(r_mu, 4),
            "delta_avg_2t_r": round(d_mu, 4),
            "z_rand": round(z_r, 2),
            "seeds_beaten": beaten,
            "n_seeds": N_RAND_SEEDS,
        }

    # Verdicts
    b_x1 = step3a_routed[X1_ORX6_ORBIT_PUFF]
    b_ds1 = step3a_routed[DS1_DUALSPEED_BALANCED]
    b_ds2 = step3a_routed[DS2_HIGHWR_BE080_RATCHET]

    pair_ok = (
        (b_ds1["burst_2t_r"] > b_x1["burst_2t_r"] and b_ds1["top5_fattail_ret_pct"] >= 95.0)
        or (b_ds2["burst_2t_r"] > b_x1["burst_2t_r"] and b_ds2["top5_fattail_ret_pct"] >= 95.0)
    )
    g_ds1 = step3b_accounts[f"ROUTED_Global_K1|{DS1_DUALSPEED_BALANCED}"]
    c_ds1 = step3b_accounts[f"ROUTED_Cap8_100W|{DS1_DUALSPEED_BALANCED}"]
    wr_front_ok = (
        g_ds1["sum_2t_r"] > 0.0
        and g_ds1["h1_2t_r"] > 0.0
        and g_ds1["h2_2t_r"] > 0.0
        and g_ds1["ex_top2_2t_r"] > 0.0
        and g_ds1["median_sym_2t_r"] > 0.0
        and c_ds1["sum_2t_r"] > 0.0
    )
    evo_solo = step3b_accounts[f"EVO3_Solo_PerTF_K1|{DS1_DUALSPEED_BALANCED}"]
    rtd_pertf = step3b_accounts[f"ROUTED_PerTF_K1|{DS1_DUALSPEED_BALANCED}"]
    freq_ok = (
        rtd_pertf["n"] >= 2.0 * max(1, evo_solo["n"])
        and random_same_exit[DS1_DUALSPEED_BALANCED]["delta_avg_2t_r"] > 0.0
    )

    elapsed = round(time.time() - t0, 2)
    result_obj: Dict[str, Any] = {
        "run_id": RUN_ID,
        "elapsed_sec": elapsed,
        "p0": p0,
        "step3a_routed": step3a_routed,
        "step3a_by_src": step3a_by_src,
        "step3b_accounts": step3b_accounts,
        "step3b_routed_by_tf": step3b_routed_by_tf,
        "random_same_exit": random_same_exit,
        "verdicts": {
            "H_G3_PAIR": "PASS" if pair_ok else "FAIL",
            "H_G3_WR_FRONTIER": "PASS" if wr_front_ok else "PARTIAL_OR_FAIL",
            "H_G3_ROUTED_FREQ": "PASS" if freq_ok else "PARTIAL_OR_FAIL",
        },
    }

    JSON_OUT.write_text(json.dumps(result_obj, ensure_ascii=False, indent=2), encoding="utf-8")
    md_txt = _render_report(result_obj)
    MD_OUT.write_text(md_txt, encoding="utf-8")
    verify_ok, missing = verify_report_numbers_in_json(md_txt, result_obj)
    if not verify_ok:
        raise AssertionError(f"Report number verification failed! Missing: {missing}")

    manifest = {
        "run_id": RUN_ID,
        "positive_samples": [
            "STR-V2-0012/S-0790",
            "live_KQ_i_SHFE_sn_10m_1795516800_short",
            "live_KQ_i_INE_sc_5m_1796133300_long",
            "STR-V2-0012/S-0787",
            "STR-V2-0012/S-0607",
        ],
        "hard_negatives": ["SHFE.br_10m_2026-11-03_1050_short"],
        "judgments": [],
        "formula_entry": "quant_lib/strategies/highwr_evo3_icr_scs_dualspeed_v1.py + quant_lib/exits/dualspeed_rail_fast_exit/dualspeed_rail_fast_exit_v1.py",
        "review_queues": [],
    }
    MANIFEST_OUT.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        json.dumps(
            {
                "run_id": RUN_ID,
                "elapsed_sec": elapsed,
                "report_num_verify": verify_ok,
                "verdicts": result_obj["verdicts"],
                "routed_global_k1_ds1": g_ds1,
                "routed_cap8_ds1": c_ds1,
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
