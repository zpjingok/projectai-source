#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Run 265 (`explore` · `D-72 / D-75 / D-78 / D-80 / D-81` Gate 3 Orthogonal Ablation):
  Locks ALL 12 previously frozen regime/entry/exit/strategy modules 100% untouched and evaluates
  strictly on `Design_2025_2026 ONLY` (15 standard Tianqin contracts ex-`au/ag`, active 8 TFs
  `3m..1d` ex-`15m`; `Val_Look=0, MT4_Look=0`):
    - Gate 1: Target sample verification on `CZCE.SH 60m 11-27 14:00 (TRG-0027)`, `s60m 11-27 14:15`,
      and `15m 11-24 13:45`.
    - Axis A: Split-speed exit routing (`3m/5m -> X0_StepBE_Base`, `10m..1d -> DS1` / `EVO3 FMS_H3`)
      and strictly causal entry-bar `is_grand[j]` isolated-order gate on locked `ROUTED_v2`,
      reconciled against `Run 263/264`.
    - Axis B: Standalone atomic audit (`D-72`) of frozen 4th orthogonal non-overlapping entry
      `RTG_v1` (`rail_touch_goodk_v1.py`, `|j - j_hw| > 4`) across 5 zero-tuning shield tiers
      (`S0_F1_Raw`, `S1_F12_Raw`, `S2_F1_NoCoil`, `S3_F1_HWShield`, `S4_F1_GrandOrCascV3`) +
      20-seed same-exit random control.
    - Axis C: Full portfolio integration (`Per-TF K=1`, `Global K=1`, `100W Cap_FreeBE=8`) across
      3 pre-registered scope tiers (`C1_Swing60_1d`, `C2_MidSwing30_1d`, `C3_All8TF`) with full
      `D-81` metrics (`MAR_R`, `ExTop2_R`, `Symbol_Median`, `Blocked-Signal Shadow R`, `H1/H2`).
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

RUN_ID = 265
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
from quant_lib.entries.midtrend_orbit_scurve.rail_touch_goodk_v1 import (  # noqa: E402
    RTG_F1_RAIL_POCKET,
    RTG_F2_TWOBAR_PAUSE,
    precompute_rail_touch_goodk_context,
    scan_rail_touch_goodk_entries,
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
    X1_ORX6_ORBIT_PUFF,
)
from quant_lib.exits.dualspeed_rail_fast_exit.dualspeed_rail_fast_exit_v2 import (  # noqa: E402
    FMS_H3_RATCHETONLY_NOMARKETDUMP,
    precompute_dualspeed_exit_v2_context,
    simulate_dualspeed_exit_v2_causal,
)
from quant_lib.regimes.box_ma_compression_fsm.box_ma_comp_v1 import precompute_box_ma_comp_context  # noqa: E402
from quant_lib.regimes.ma_cascade_progression_fsm.ma_cascade_v3 import (  # noqa: E402
    CSV3_4_FLOOR_5060_T2,
    precompute_ma_cascade_v3_context,
    scan_ma_cascade_v3_for_side,
)
from quant_lib.regimes.ma_primitives import precompute_ma_primitives_context  # noqa: E402
from quant_lib.regimes.seq_arc_cascade_fsm.seq_arc_cascade_v2 import (  # noqa: E402
    SAC2_F2_DUAL_DOME35_FAN,
    precompute_seq_arc_cascade_v2_context,
    scan_seq_arc_cascade_v2_for_side,
)
from quant_lib.regimes.trend_youth_vigor_fsm.trend_youth_vigor_v1 import (  # noqa: E402
    POOL_20_35_50,
    POOL_35_50_60,
    TYV_F1_HOLDSPINE_ANYAGE,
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

JSON_OUT = RUN_DIR / "result.json"
MD_OUT = RUN_DIR / "report.md"
MANIFEST_OUT = RUN_DIR / "samples_manifest.json"
RUN264_RESULT = ROOT / "quant_lib/backtests/2026-12-01_264_fast_ma_overtake_stall_exit_ag_explore/result.json"

DESIGN_START_TS = 1735689600
DESIGN_END_TS = 1796169600
SPLIT_2026_TS = 1767225600
SPAN_YEARS = max(0.1, float(DESIGN_END_TS - DESIGN_START_TS) / (365.25 * 86400.0))
WARMUP_BARS = 140
N_RAND_SEEDS = 20
CAP_FREEBE = 8
ORTHO_TOL_BARS = 4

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
MIDSWING_TFS = {"30m", "60m", "120m", "240m", "1d"}
SMALL_X0_TFS = {"3m", "5m"}
TF_PRIO: Dict[str, int] = {tf: i for i, tf in enumerate(ACTIVE_8TFS)}

RTG_TIERS: Tuple[str, ...] = (
    "RTG_S0_F1_Raw",
    "RTG_S1_F12_Raw",
    "RTG_S2_F1_NoCoil",
    "RTG_S3_F1_HWShield",
    "RTG_S4_F1_GrandOrCascV3",
)

FROZEN_EXPECTED: Dict[str, Tuple[Path, str]] = {
    "seq_arc_cascade_v2": (ROOT / "quant_lib/regimes/seq_arc_cascade_fsm/seq_arc_cascade_v2.py", "6f9729afc77a"),
    "trend_youth_vigor_v1": (ROOT / "quant_lib/regimes/trend_youth_vigor_fsm/trend_youth_vigor_v1.py", "5021ef73d923"),
    "window_queue_pinch_v2": (ROOT / "quant_lib/regimes/window_queue_pinch_fsm/window_queue_pinch_v2.py", "5c574b358a6f"),
    "fast_ma_overtake_stall_v1": (ROOT / "quant_lib/regimes/fast_ma_overtake_stall_fsm/fast_ma_overtake_stall_v1.py", "fc7382de13be"),
    "ma_cascade_v3": (ROOT / "quant_lib/regimes/ma_cascade_progression_fsm/ma_cascade_v3.py", "e76beeeec1de"),
    "scurve_evo3_v2": (ROOT / "quant_lib/entries/s_curve/scurve_evo3_v2.py", "a4bbe86127dd"),
    "inflight_curv_rainbow_v2": (ROOT / "quant_lib/entries/inflight_curv_rainbow/inflight_curv_rainbow_v2.py", "b0f37ffdea0d"),
    "steep_corridor_sync_v2": (ROOT / "quant_lib/entries/steep_corridor_sync/steep_corridor_sync_v2.py", "9cf088308880"),
    "rail_touch_goodk_v1": (ROOT / "quant_lib/entries/midtrend_orbit_scurve/rail_touch_goodk_v1.py", "03631a3f05a3"),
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


def _det_seed(tag: str, seed_idx: int) -> int:
    return int.from_bytes(
        hashlib.blake2b(f"r265|{tag}|{seed_idx}".encode("utf-8"), digest_size=8).digest(),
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


def _build_rtg_shield_masks(
    tf: str,
    bctx: Dict[str, Any],
    sac2_ctx: Dict[str, Any],
    tyv_ctx: Dict[str, Any],
    wqp2_ctx: Dict[str, Any],
    ds2_ctx: Dict[str, Any],
    casc3_ctx: Dict[str, Any],
) -> Dict[int, Dict[str, np.ndarray]]:
    """Build strictly causal per-bar boolean masks for RTG_S2 / RTG_S3 / RTG_S4."""
    is_coil = np.asarray(sac2_ctx["is_coil"], dtype=bool)
    _, _, enf_youth, apply_wqp = tf_shield_params(tf if tf != "15m" else "10m")
    tyv_form = TYV_F2_YOUTHDIP1_VIGOR if enf_youth else TYV_F1_HOLDSPINE_ANYAGE
    out: Dict[int, Dict[str, np.ndarray]] = {}
    for sd in (1, -1):
        sac_ok = np.asarray(
            scan_seq_arc_cascade_v2_for_side(sac2_ctx, sd, formulation=SAC2_F2_DUAL_DOME35_FAN)["is_wave12_cascade"],
            dtype=bool,
        )
        tyv_20 = np.asarray(
            scan_trend_youth_vigor_for_side(tyv_ctx, sd, scale=POOL_20_35_50, formulation=tyv_form)["is_youth_vigor"],
            dtype=bool,
        )
        tyv_35 = np.asarray(
            scan_trend_youth_vigor_for_side(tyv_ctx, sd, scale=POOL_35_50_60, formulation=tyv_form)["is_youth_vigor"],
            dtype=bool,
        )
        if apply_wqp:
            wqp_veto = np.asarray(
                scan_wqp_veto_v2_for_side(
                    wqp2_ctx, sd, carrier_pair=None, formulation=WQP2_F2_CARRIER_VIRGIN0_EXEMPT
                )["is_vetoed"],
                dtype=bool,
            )
        else:
            wqp_veto = np.zeros_like(is_coil, dtype=bool)
        is_grand = np.asarray(ds2_ctx["ds_v1_ctx"]["ds_by_side"][sd]["is_grand"], dtype=bool)
        c3_state = np.asarray(
            scan_ma_cascade_v3_for_side(casc3_ctx, sd, formulation="F1_ConflictRelease_CoilClean")["cascade_state"],
            dtype=np.int8,
        )
        casc_t2_up = c3_state >= CSV3_4_FLOOR_5060_T2
        out[sd] = {
            "no_coil": ~is_coil,
            "hw_shield": (~is_coil) & (sac_ok | tyv_20 | tyv_35) & (~wqp_veto),
            "grand_or_casc3": (~is_coil) & (is_grand | casc_t2_up),
            "is_grand": is_grand,
            "casc_t2_up": casc_t2_up,
        }
    return out


def _run_gate1_samples() -> Dict[str, Any]:
    """Gate 1: Verify RTG_v1 shield tiers on CZCE.SH 60m (TRG-0027), s60m, and 15m benchmarks."""
    sym = "KQ.i@CZCE.SH"
    tick = float(safe_tick(sym))
    out: Dict[str, Any] = {}
    for label, tf, target_dt in (
        ("czce_sh_60m_1127_1400", "60m", datetime(2026, 11, 27, 14, 0, tzinfo=timezone.utc)),
        ("czce_sh_s60m_1127_1415", "s60m", datetime(2026, 11, 27, 14, 15, tzinfo=timezone.utc)),
        ("czce_sh_15m_1124_1345", "15m", datetime(2026, 11, 24, 13, 45, tzinfo=timezone.utc)),
    ):
        res = data_adapter.bars(ROOT, sym, tf, limit=1_000_000, contract_id=f"tianqin:{sym}")
        bars = sorted(res["bars"] if isinstance(res, dict) else res, key=lambda b: int(b["time"]))[-1500:]
        t_o = np.array([int(b["time"]) for b in bars], dtype=np.int64)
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
        casc3_ctx = precompute_ma_cascade_v3_context(o, h, l, c)
        tf_norm = "60m" if tf == "s60m" else tf
        masks = _build_rtg_shield_masks(tf_norm, bctx, sac2_ctx, tyv_ctx, wqp2_ctx, ds2_ctx, casc3_ctx)
        rtg_ctx = precompute_rail_touch_goodk_context(o, h, l, c)
        min_rtg = 10.0 if tf_norm in ("3m", "5m", "10m", "15m", "30m") else 8.0
        f1_evs = [e for e in scan_rail_touch_goodk_entries(o, h, l, c, tick, formulation=RTG_F1_RAIL_POCKET, min_stop_ticks=min_rtg, shared_rtg_ctx=rtg_ctx) if e["side"] == 1]
        f2_evs = [e for e in scan_rail_touch_goodk_entries(o, h, l, c, tick, formulation=RTG_F2_TWOBAR_PAUSE, min_stop_ticks=min_rtg, shared_rtg_ctx=rtg_ctx) if e["side"] == 1]
        ts_t = int(target_dt.timestamp())
        idx_arr = np.where(t_o == ts_t)[0]
        j_t = int(idx_arr[0]) if len(idx_arr) else -1
        f1_js = {int(e["j"]) for e in f1_evs}
        f12_js = f1_js | {int(e["j"]) for e in f2_evs}
        m_pos = masks[1]
        out[label] = {
            "found_bar": bool(j_t >= 0),
            "j": int(j_t),
            "close": round(float(c[j_t]), 1) if j_t >= 0 else 0.0,
            "is_coil": bool(not m_pos["no_coil"][j_t]) if j_t >= 0 else False,
            "is_grand_entry": bool(m_pos["is_grand"][j_t]) if j_t >= 0 else False,
            "casc3_t2_up": bool(m_pos["casc_t2_up"][j_t]) if j_t >= 0 else False,
            "hit_S0_F1_Raw": bool(j_t in f1_js),
            "hit_S1_F12_Raw": bool(j_t in f12_js),
            "hit_S2_F1_NoCoil": bool(j_t in f1_js and m_pos["no_coil"][j_t]),
            "hit_S3_F1_HWShield": bool(j_t in f1_js and m_pos["hw_shield"][j_t]),
            "hit_S4_F1_GrandOrCascV3": bool(j_t in f1_js and m_pos["grand_or_casc3"][j_t]),
        }
    return out


def _eval_symbol_worker(sym: str) -> Dict[str, Any]:
    tick = float(safe_tick(sym))
    cost_info = _build_cost_info(sym, tick)

    # Axis A containers (ROUTED_v2 candidates evaluated under X0, X1, DS1, FMS_H3)
    hw_cands_by_pol: Dict[str, List[Dict[str, Any]]] = {
        X0_STEPBE_BASE: [],
        X1_ORX6_ORBIT_PUFF: [],
        DS1_DUALSPEED_BALANCED: [],
        FMS_H3_RATCHETONLY_NOMARKETDUMP: [],
    }
    hw_paired_3a: Dict[str, List[Dict[str, Any]]] = {
        "A0_Base_X0": [],
        "A1_Base_DS1": [],
        "A2_Split_3m5mX0_MidDS1": [],
        "A3_Split_3m5mX0_MidEvoFMSH3": [],
        "X1_ORX6_Ref": [],
    }
    hw_pertf_a: Dict[str, List[Dict[str, Any]]] = {
        "A0_Base_X0": [],
        "A1_Base_DS1": [],
        "A2_Split_3m5mX0_MidDS1": [],
        "A3_Split_3m5mX0_MidEvoFMSH3": [],
        "A4_CausalEntryGrand_SplitA2": [],
    }

    # Axis B containers: standalone non-overlapping RTG_v1 candidates (evaluated under X0 & SplitExit)
    rtg_cands_x0: Dict[str, List[Dict[str, Any]]] = {t: [] for t in RTG_TIERS}
    rtg_cands_split: Dict[str, List[Dict[str, Any]]] = {t: [] for t in RTG_TIERS}
    rtg_pertf_x0: Dict[str, List[Dict[str, Any]]] = {t: [] for t in RTG_TIERS}
    rtg_pertf_split: Dict[str, List[Dict[str, Any]]] = {t: [] for t in RTG_TIERS}
    rtg_diag15m_split: Dict[str, List[Dict[str, Any]]] = {t: [] for t in RTG_TIERS}

    # 20-seed same-exit random for RTG_v1 standalone (matched on S2_NoCoil & S4_GrandOrCascV3 under SplitExit)
    rand_rtg: Dict[Tuple[str, str], Tuple[np.ndarray, int]] = {}

    for tf in ACTIVE_8TFS + ("15m",):
        is_diag_15m = tf == "15m"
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
        # Keep full pre-design history (for MA300 / SAC2 / box_ma_comp bit-exact parity with Run 264)
        bars = bars[: max_design_idx + 1]
        times_c = times_c[: max_design_idx + 1]
        n = len(bars)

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
        casc3_ctx = precompute_ma_cascade_v3_context(o, h, l, c)
        rtg_ctx = precompute_rail_touch_goodk_context(o, h, l, c)

        evo3_ctx = precompute_scurve_evo3_v2_context(
            o, h, l, c, shared_prim_ctx=pctx, shared_box_ctx=bctx, shared_sac_v2_ctx=sac2_ctx, shared_tyv_ctx=tyv_ctx, shared_wqp_v2_ctx=wqp2_ctx
        )
        icr_ctx = precompute_inflight_curv_rainbow_v2_context(
            o, h, l, c, shared_prim_ctx=pctx, shared_box_ctx=bctx, shared_sac_v2_ctx=sac2_ctx, shared_tyv_ctx=tyv_ctx, shared_wqp_v2_ctx=wqp2_ctx
        )
        scs_ctx = precompute_steep_corridor_sync_v2_context(
            o, h, l, c, shared_prim_ctx=pctx, shared_box_ctx=bctx, shared_sac_v2_ctx=sac2_ctx, shared_tyv_ctx=tyv_ctx, shared_wqp_v2_ctx=wqp2_ctx
        )

        min_evo, min_fast, enf_youth, apply_wqp = tf_shield_params(tf if not is_diag_15m else "10m")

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
        routed_raw = route_highwr_entries_for_tf(tf, evo_raw, icr_raw, scs_raw) if not is_diag_15m else []

        # Helper to simulate one candidate under a chosen exit policy
        def _sim_one(s: Dict[str, Any], pol: str, src_tag: str, src_rank: int) -> Dict[str, Any]:
            j = int(s["j"])
            sd = int(s["side"])
            sl_p = float(s.get("sl_p", s.get("sl_price")))
            rk = float(s.get("risk", s.get("risk_denom")))
            sf = int(s.get("scale_f", 10))
            sm = int(s.get("scale_m", 20))
            sr = simulate_dualspeed_exit_v2_causal(
                ds2_ctx, j, max_design_idx, sd, sl_p, rk, cost_info, times_c, policy=pol, scale_f=sf, scale_m=sm
            )
            is_grand_entry = bool(ds2_ctx["ds_v1_ctx"]["ds_by_side"][sd]["is_grand"][j])
            return {
                "sym": sym,
                "tf": tf,
                "tf_prio": TF_PRIO.get(tf, -1),
                "j": j,
                "side": sd,
                "src": src_tag,
                "src_rank": src_rank,
                "entry_close_ts": int(times_c[j]),
                "exit_idx": int(sr["exit_idx"]),
                "exit_close_ts": int(sr["exit_close_ts"]),
                "breakeven_close_ts": sr["breakeven_close_ts"],
                "risk": rk,
                "net_1t_r": float(sr["net_1t_r"]),
                "net_d57_r": float(sr["net_d57_r"]),
                "net_2t_r": float(sr["net_2t_r"]),
                "mfe_r": float(sr["mfe_r"]),
                "is_grand_entry": is_grand_entry,
                "ever_grand_runner": bool(sr["ever_grand_runner"]),
                "exit_reason": str(sr["exit_reason"]),
            }

        # --- AXIS A: ROUTED_v2 ---
        if (not is_diag_15m) and routed_raw:
            by_pol: Dict[str, List[Dict[str, Any]]] = {}
            for pol in (X0_STEPBE_BASE, X1_ORX6_ORBIT_PUFF, DS1_DUALSPEED_BALANCED, FMS_H3_RATCHETONLY_NOMARKETDUMP):
                by_pol[pol] = [_sim_one(s, pol, str(s.get("sub_source", "ROUTED")), 0) for s in routed_raw]
                hw_cands_by_pol[pol].extend(by_pol[pol])

            # Build split-speed candidate lists for this TF
            a2_list = by_pol[X0_STEPBE_BASE] if tf in SMALL_X0_TFS else by_pol[DS1_DUALSPEED_BALANCED]
            if tf in SMALL_X0_TFS:
                a3_list = by_pol[X0_STEPBE_BASE]
            else:
                # 10m..1d: EVO3 uses FMS_H3 (Run 264 winner), ICR/SCS use DS1
                fms_map = {(r["j"], r["side"]): r for r in by_pol[FMS_H3_RATCHETONLY_NOMARKETDUMP]}
                a3_list = [fms_map[(r["j"], r["side"])] if r["src"] == "EVO3" else r for r in by_pol[DS1_DUALSPEED_BALANCED]]
            a4_list = [r for r in a2_list if r["is_grand_entry"]]

            hw_pertf_a["A0_Base_X0"].extend(_sim_pertf_k1(by_pol[X0_STEPBE_BASE]))
            hw_pertf_a["A1_Base_DS1"].extend(_sim_pertf_k1(by_pol[DS1_DUALSPEED_BALANCED]))
            hw_pertf_a["A2_Split_3m5mX0_MidDS1"].extend(_sim_pertf_k1(a2_list))
            hw_pertf_a["A3_Split_3m5mX0_MidEvoFMSH3"].extend(_sim_pertf_k1(a3_list))
            hw_pertf_a["A4_CausalEntryGrand_SplitA2"].extend(_sim_pertf_k1(a4_list))

            # Step 3A: 1-to-1 paired vs X1_ORX6 accepted set
            base_x1 = _sim_pertf_k1(by_pol[X1_ORX6_ORBIT_PUFF])
            locked_js = {(r["j"], r["side"]) for r in base_x1}
            hw_paired_3a["X1_ORX6_Ref"].extend(base_x1)
            hw_paired_3a["A0_Base_X0"].extend([r for r in by_pol[X0_STEPBE_BASE] if (r["j"], r["side"]) in locked_js])
            hw_paired_3a["A1_Base_DS1"].extend([r for r in by_pol[DS1_DUALSPEED_BALANCED] if (r["j"], r["side"]) in locked_js])
            hw_paired_3a["A2_Split_3m5mX0_MidDS1"].extend([r for r in a2_list if (r["j"], r["side"]) in locked_js])
            hw_paired_3a["A3_Split_3m5mX0_MidEvoFMSH3"].extend([r for r in a3_list if (r["j"], r["side"]) in locked_js])

        # --- AXIS B: Standalone Non-Overlapping Frozen RTG_v1 ---
        hw_anchors = [(int(s["j"]), int(s["side"])) for s in routed_raw]
        def _is_non_hw(jc: int, sc: int) -> bool:
            return not any(se == sc and abs(jc - je) <= ORTHO_TOL_BARS for je, se in hw_anchors)

        rtg_f1 = _filter_design(scan_rail_touch_goodk_entries(o, h, l, c, tick, formulation=RTG_F1_RAIL_POCKET, min_stop_ticks=min_evo, shared_rtg_ctx=rtg_ctx))
        rtg_f2 = _filter_design(scan_rail_touch_goodk_entries(o, h, l, c, tick, formulation=RTG_F2_TWOBAR_PAUSE, min_stop_ticks=min_evo, shared_rtg_ctx=rtg_ctx))

        # Strictly non-overlapping vs ROUTED_v2
        f1_nonhw = [s for s in rtg_f1 if _is_non_hw(int(s["j"]), int(s["side"]))]
        seen_f1 = {(int(s["j"]), int(s["side"])) for s in f1_nonhw}
        f12_nonhw = list(f1_nonhw) + [s for s in rtg_f2 if (int(s["j"]), int(s["side"])) not in seen_f1 and _is_non_hw(int(s["j"]), int(s["side"]))]
        f12_nonhw.sort(key=lambda d: (int(d["j"]), -int(d["side"])))

        masks = _build_rtg_shield_masks(tf, bctx, sac2_ctx, tyv_ctx, wqp2_ctx, ds2_ctx, casc3_ctx)
        tier_raw: Dict[str, List[Dict[str, Any]]] = {
            "RTG_S0_F1_Raw": f1_nonhw,
            "RTG_S1_F12_Raw": f12_nonhw,
            "RTG_S2_F1_NoCoil": [s for s in f1_nonhw if masks[int(s["side"])]["no_coil"][int(s["j"])]],
            "RTG_S3_F1_HWShield": [s for s in f1_nonhw if masks[int(s["side"])]["hw_shield"][int(s["j"])]],
            "RTG_S4_F1_GrandOrCascV3": [s for s in f1_nonhw if masks[int(s["side"])]["grand_or_casc3"][int(s["j"])]],
        }

        split_pol = X0_STEPBE_BASE if tf in SMALL_X0_TFS else DS1_DUALSPEED_BALANCED
        # Evaluate union of all RTG non-HW candidates once per policy to avoid duplicate simulation
        sim_cache_x0: Dict[Tuple[int, int, str], Dict[str, Any]] = {}
        sim_cache_sp: Dict[Tuple[int, int, str], Dict[str, Any]] = {}
        for s in f12_nonhw:
            k = (int(s["j"]), int(s["side"]), str(s["formulation"]))
            sim_cache_x0[k] = _sim_one(s, X0_STEPBE_BASE, "RTG", 1)
            sim_cache_sp[k] = sim_cache_x0[k] if split_pol == X0_STEPBE_BASE else _sim_one(s, split_pol, "RTG", 1)

        for tname in RTG_TIERS:
            lst = tier_raw[tname]
            ev_x0 = [sim_cache_x0[(int(s["j"]), int(s["side"]), str(s["formulation"]))] for s in lst]
            ev_sp = [sim_cache_sp[(int(s["j"]), int(s["side"]), str(s["formulation"]))] for s in lst]
            if is_diag_15m:
                rtg_diag15m_split[tname].extend(_sim_pertf_k1(ev_sp))
            else:
                rtg_cands_x0[tname].extend(ev_x0)
                rtg_cands_split[tname].extend(ev_sp)
                rtg_pertf_x0[tname].extend(_sim_pertf_k1(ev_x0))
                rtg_pertf_split[tname].extend(_sim_pertf_k1(ev_sp))

        # 20-seed same-exit random control for RTG_S2_F1_NoCoil & RTG_S4_F1_GrandOrCascV3 (active 8TFs)
        if not is_diag_15m:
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
                for t_rand in ("RTG_S2_F1_NoCoil", "RTG_S4_F1_GrandOrCascV3"):
                    acc_evs = [r for r in rtg_pertf_split[t_rand] if r["tf"] == tf]
                    if not acc_evs:
                        continue
                    med_rk_atr = float(np.median([r["risk"] / max(float(atr[r["j"]]), 1e-9) for r in acc_evs]))
                    n_pos = sum(1 for r in acc_evs if r["side"] == 1)
                    n_neg = sum(1 for r in acc_evs if r["side"] == -1)
                    r_sums = np.zeros(N_RAND_SEEDS, dtype=np.float64)
                    for s_i in range(N_RAND_SEEDS):
                        rng = np.random.default_rng(_det_seed(f"{sym}|{tf}|{t_rand}", s_i))
                        tot_r = 0.0
                        for sd_c, cnt_c in ((1, n_pos), (-1, n_neg)):
                            if cnt_c <= 0:
                                continue
                            picks = rng.choice(elig_j, size=cnt_c, replace=len(elig_j) < cnt_c)
                            for pj in picks:
                                pji = int(pj)
                                ep_r = float(c[pji])
                                rk_r = max(med_rk_atr * float(atr[pji]), min_evo * tick)
                                sl_r = ep_r - float(sd_c) * rk_r
                                sr_r = simulate_dualspeed_exit_v2_causal(
                                    ds2_ctx, pji, max_design_idx, sd_c, sl_r, rk_r, cost_info, times_c, policy=split_pol, scale_f=10, scale_m=20
                                )
                                tot_r += float(sr_r["net_2t_r"])
                        r_sums[s_i] = tot_r
                    rand_rtg[(t_rand, tf)] = (r_sums, len(acc_evs))

    return {
        "sym": sym,
        "hw_cands_by_pol": hw_cands_by_pol,
        "hw_paired_3a": hw_paired_3a,
        "hw_pertf_a": hw_pertf_a,
        "rtg_cands_x0": rtg_cands_x0,
        "rtg_cands_split": rtg_cands_split,
        "rtg_pertf_x0": rtg_pertf_x0,
        "rtg_pertf_split": rtg_pertf_split,
        "rtg_diag15m_split": rtg_diag15m_split,
        "rand_rtg": rand_rtg,
    }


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


def _simulate_pertf_all_account(all_cands: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """Per-TF K=1 streaming per (sym, tf) across all 15 symbols and 8 TFs."""
    by_st: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
    for c in all_cands:
        by_st.setdefault((str(c["sym"]), str(c["tf"])), []).append(c)
    acc: List[Dict[str, Any]] = []
    for lst in by_st.values():
        acc.extend(_sim_pertf_k1(lst))
    st = _summarize_trades(acc)
    st.update(_symbol_dist_metrics(acc))
    st["rtg_accepted_n"] = int(sum(1 for r in acc if r["src"] == "RTG"))
    st["rtg_accepted_2t_r"] = round(float(sum(float(r["net_2t_r"]) for r in acc if r["src"] == "RTG")), 2)
    return st


def _simulate_portfolio_account(all_cands: Sequence[Dict[str, Any]], *, mode: str) -> Dict[str, Any]:
    """`mode='global_k1'` or `mode='freebe_cap8'` (matching Run 263/264 bit-exact)."""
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
    st["rtg_accepted_n"] = int(sum(1 for r in accepted if r["src"] == "RTG"))
    st["rtg_accepted_2t_r"] = round(float(sum(float(r["net_2t_r"]) for r in accepted if r["src"] == "RTG")), 2)
    return st


def _top5_retention(pol_trades: Sequence[Dict[str, Any]], ref_trades: Sequence[Dict[str, Any]]) -> float:
    """Compute Top 5% fat-tail R retention vs `X1_ORX6` reference on matched `(sym, tf, j, side)`."""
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


def _build_split_hw_cands(hw_cands_by_pol: Dict[str, List[Dict[str, Any]]], mode: str) -> List[Dict[str, Any]]:
    if mode == "A0_Base_X0":
        return list(hw_cands_by_pol[X0_STEPBE_BASE])
    if mode == "A1_Base_DS1":
        return list(hw_cands_by_pol[DS1_DUALSPEED_BALANCED])
    x0_small = [r for r in hw_cands_by_pol[X0_STEPBE_BASE] if r["tf"] in SMALL_X0_TFS]
    if mode == "A2_Split_3m5mX0_MidDS1":
        ds_mid = [r for r in hw_cands_by_pol[DS1_DUALSPEED_BALANCED] if r["tf"] not in SMALL_X0_TFS]
        return x0_small + ds_mid
    if mode == "A3_Split_3m5mX0_MidEvoFMSH3":
        fms_map = {(r["sym"], r["tf"], r["j"], r["side"]): r for r in hw_cands_by_pol[FMS_H3_RATCHETONLY_NOMARKETDUMP] if r["tf"] not in SMALL_X0_TFS}
        mid_mix = [
            fms_map[(r["sym"], r["tf"], r["j"], r["side"])] if r["src"] == "EVO3" else r
            for r in hw_cands_by_pol[DS1_DUALSPEED_BALANCED] if r["tf"] not in SMALL_X0_TFS
        ]
        return x0_small + mid_mix
    if mode == "A4_CausalEntryGrand_SplitA2":
        ds_mid = [r for r in hw_cands_by_pol[DS1_DUALSPEED_BALANCED] if r["tf"] not in SMALL_X0_TFS]
        return [r for r in (x0_small + ds_mid) if r["is_grand_entry"]]
    raise ValueError(mode)


def _generate_markdown(res: Dict[str, Any]) -> str:
    lines: List[str] = []
    v = res["verdicts"]
    lines.append("# Run 265 报告：分速离场路由、因果入场大轨门控与第 4 正交子模块 `RTG_v1` 增量实证")
    lines.append("")
    lines.append(
        f"- **数据范围**：`Design_2025_2026 ONLY`（`15` 标准品种去金银 × `8` 活跃周期去 `15m`，`Val_Look={res['meta']['val_look']}`，`MT4_Look={res['meta']['mt4_look']}`，耗时 `{res['meta']['elapsed_sec']}` 秒）"
    )
    lines.append(
        f"- **工程校验**：`12/12` 冻结模块 SHA12 零变更 (`{res['integrity']['all_frozen_ok']}`) · `Run 264` 基线对账最大差 `{res['integrity']['reconcile_max_diff_r']}R` (`{res['integrity']['reconcile_ok']}`)"
    )
    lines.append(
        f"- **预登记裁决**：`H_P1_SplitExit={v['H_P1_SplitExit']}` · `H_P2_CausalEntryGrand={v['H_P2_CausalEntryGrand']}` · `H_P3_RTG_Standalone={v['H_P3_RTG_Standalone']}` · `H_P4_RTG_Portfolio_Accretive={v['H_P4_RTG_Portfolio_Accretive']}`"
    )
    lines.append("")

    # Gate 1
    lines.append("## 1. Gate 1 样本核验（`CZCE.SH` 60m / s60m / 15m · `TRG 27`）")
    lines.append("")
    lines.append("| 样本锚点 | Close | coil | is_grand | casc3_T2+ | S0_F1_Raw | S1_F12_Raw | S2_NoCoil | S3_HWShield | S4_GrandOrCasc3 |")
    lines.append("|---|---:|---|---|---|---|---|---|---|---|")
    for k, d in res["gate1_samples"].items():
        lines.append(
            f"| `{k}` | `{d['close']}` | `{d['is_coil']}` | `{d['is_grand_entry']}` | `{d['casc3_t2_up']}` | `{d['hit_S0_F1_Raw']}` | `{d['hit_S1_F12_Raw']}` | `{d['hit_S2_F1_NoCoil']}` | `{d['hit_S3_F1_HWShield']}` | `{d['hit_S4_F1_GrandOrCascV3']}` |"
        )
    lines.append("")

    # Axis A
    lines.append("## 2. Axis A：锁定 `ROUTED_v2` 分速离场路由与严格因果 `is_grand[j]` 切分")
    lines.append("")
    lines.append("| 方案 (`ROUTED_v2` 零改入场) | 配对 Top5% 留存 | Per-TF K=1 净2tR (WR2t / DD) | Global K=1 净2tR (MAR) | Cap8 净2tR (1tR / D57R) | Cap8 DD / MAR / ExTop2 / 中位数 |")
    lines.append("|---|---:|---|---|---|---|")
    for name in ("A0_Base_X0", "A1_Base_DS1", "A2_Split_3m5mX0_MidDS1", "A3_Split_3m5mX0_MidEvoFMSH3", "A4_CausalEntryGrand_SplitA2"):
        p3a = res["axis_a"]["paired_top5_retention_pct"].get(name, 0.0)
        pt = res["axis_a"]["pertf_k1"][name]
        gk = res["axis_a"]["global_k1"][name]
        c8 = res["axis_a"]["cap8"][name]
        lines.append(
            f"| `{name}` | `{p3a}%` | `{pt['sum_2t_r']:+.2f}R` (`{pt['wr_2t_pct']}%` / `{pt['maxdd_2t_r']}R`) | `{gk['sum_2t_r']:+.2f}R` (`{gk['mar_2t']}`) | `{c8['sum_2t_r']:+.2f}R` (`{c8['sum_1t_r']:+.2f}R` / `{c8['sum_d57_r']:+.2f}R`) | `{c8['maxdd_2t_r']}R` / `{c8['mar_2t']}` / `{c8['ex_top2_2t_r']:+.2f}R` / `{c8['sym_median_2t_r']:+.2f}R` |"
        )
    lines.append("")
    iso = res["axis_a"]["causal_entry_grand_audit"]
    lines.append("### 2.1 严格因果审计：入场当根 `is_grand[j]` vs 事后 `ever_grand_runner`（`A2_Split` `Per-TF K=1`）")
    lines.append("")
    lines.append("| 因果分组（零前视） | 笔数 | 占比 | 净2tR (H1 / H2) | 均2tR | WR_2t | 其中盘中后成长为 `ever_grand=True` 笔数 |")
    lines.append("|---|---:|---:|---|---:|---:|---:|")
    for gk_name in ("entry_grand_true", "entry_grand_false_total", "entry_grand_false_grew_true", "entry_grand_false_stayed_false"):
        d = iso[gk_name]
        lines.append(
            f"| `{gk_name}` | `{d['n']}` | `{d['pct']}%` | `{d['sum_2t_r']:+.2f}R` (`{d['h1_2t_r']:+.2f}R` / `{d['h2_2t_r']:+.2f}R`) | `{d['avg_2t_r']:+.4f}` | `{d['wr_2t_pct']}%` | `{d['grew_grand_n']}` |"
        )
    lines.append("")

    # Axis B
    lines.append("## 3. Axis B：第 4 正交非重叠子模块 `RTG_v1`（`|j-j_hw|>4`）独立体检（`D-72`）")
    lines.append("")
    lines.append("| `RTG_v1` 独立档位（`SplitExit` 口径） | All 8TF 笔数 / 净2tR (H1 / H2) | All 8TF WR_2t / 均R | Swing `60m..1d` 笔数 / 净2tR (H1 / H2) | `X0` Swing 净2tR | 同离场随机 `z` (`All / Swing`) | `15m` 诊断净2tR |")
    lines.append("|---|---|---|---|---|---|---|")
    for tname in RTG_TIERS:
        b = res["axis_b"]["standalone"][tname]
        a8 = b["all_8tf_split"]
        sw = b["swing_60_1d_split"]
        sw_x0 = b["swing_60_1d_x0"]
        rz = b.get("rand_z", {"all_8tf": 0.0, "swing_60_1d": 0.0})
        d15 = b["diag_15m_split"]
        lines.append(
            f"| `{tname}` | `{a8['n']}` / `{a8['sum_2t_r']:+.2f}R` (`{a8['h1_2t_r']:+.2f}R` / `{a8['h2_2t_r']:+.2f}R`) | `{a8['wr_2t_pct']}%` / `{a8['avg_2t_r']:+.4f}` | `{sw['n']}` / `{sw['sum_2t_r']:+.2f}R` (`{sw['h1_2t_r']:+.2f}R` / `{sw['h2_2t_r']:+.2f}R`) | `{sw_x0['sum_2t_r']:+.2f}R` | `{rz['all_8tf']:+.2f}` / `{rz['swing_60_1d']:+.2f}` | `{d15['sum_2t_r']:+.2f}R` (`{d15['n']}`) |"
        )
    lines.append("")
    lines.append("### 3.1 `RTG_v1` 核心档位分周期明细（`SplitExit` `Per-TF K=1`）")
    lines.append("")
    lines.append("| 周期 | `S0_F1_Raw` (`N / Net2t`) | `S2_F1_NoCoil` (`N / Net2t / WR2t`) | `S3_F1_HWShield` (`N / Net2t / WR2t`) | `S4_F1_GrandOrCascV3` (`N / Net2t / WR2t`) |")
    lines.append("|---|---|---|---|---|")
    for tf in ACTIVE_8TFS:
        s0 = res["axis_b"]["by_tf"]["RTG_S0_F1_Raw"][tf]
        s2 = res["axis_b"]["by_tf"]["RTG_S2_F1_NoCoil"][tf]
        s3 = res["axis_b"]["by_tf"]["RTG_S3_F1_HWShield"][tf]
        s4 = res["axis_b"]["by_tf"]["RTG_S4_F1_GrandOrCascV3"][tf]
        lines.append(
            f"| `{tf}` | `{s0['n']}` / `{s0['sum_2t_r']:+.2f}R` | `{s2['n']}` / `{s2['sum_2t_r']:+.2f}R` / `{s2['wr_2t_pct']}%` | `{s3['n']}` / `{s3['sum_2t_r']:+.2f}R` / `{s3['wr_2t_pct']}%` | `{s4['n']}` / `{s4['sum_2t_r']:+.2f}R` / `{s4['wr_2t_pct']}%` |"
        )
    lines.append("")

    # Axis C
    lines.append("## 4. Axis C：4 子策略正交路由账户对决（`Per-TF K=1` / `Global K=1` / `100W Cap8`）")
    lines.append("")
    lines.append("| 组合方案 | Cap8 笔数 (`RTG` 笔) | Cap8 净2tR (`ΔvsA2` / `H1` / `H2`) | Cap8 1tR / D57R | Cap8 DD / MAR / ExTop2 / 中位数 / 正品种 | Cap8 拒单影子 R | Global K=1 净2tR (MAR) |")
    lines.append("|---|---:|---|---|---|---|---|")
    a2_c8_net = res["axis_a"]["cap8"]["A2_Split_3m5mX0_MidDS1"]["sum_2t_r"]
    for cname, cd in res["axis_c"]["portfolios"].items():
        c8 = cd["cap8"]
        gk = cd["global_k1"]
        lines.append(
            f"| `{cname}` | `{c8['n']}` (`{c8['rtg_accepted_n']}`) | `{c8['sum_2t_r']:+.2f}R` (`{c8['delta_vs_a2_2t_r']:+.2f}R` / `{c8['h1_2t_r']:+.2f}R` / `{c8['h2_2t_r']:+.2f}R`) | `{c8['sum_1t_r']:+.2f}R` / `{c8['sum_d57_r']:+.2f}R` | `{c8['maxdd_2t_r']}R` / `{c8['mar_2t']}` / `{c8['ex_top2_2t_r']:+.2f}R` / `{c8['sym_median_2t_r']:+.2f}R` / `{c8['pos_syms_cnt']}/15` | `{c8['blocked_cap_shadow_2t_r']:+.2f}R` (`{c8['blocked_cap_n']}`) | `{gk['sum_2t_r']:+.2f}R` (`{gk['mar_2t']}`) |"
        )
    lines.append("")
    lines.append("## 5. 冻结模块 SHA12 清单")
    lines.append("")
    for k, info in res["integrity"]["frozen_hashes"].items():
        lines.append(f"- `{k}`: `{info['actual']}` (`match={info['ok']}`)")
    lines.append("")
    return "\n".join(lines)


def main() -> None:
    t0 = time.time()

    # 1. Verify all 12 frozen modules SHA12
    frozen_hashes: Dict[str, Dict[str, Any]] = {}
    all_frozen_ok = True
    for name, (fpath, exp) in FROZEN_EXPECTED.items():
        act = _sha12(fpath)
        ok = act == exp
        all_frozen_ok = all_frozen_ok and ok
        frozen_hashes[name] = {"expected": exp, "actual": act, "ok": ok}

    # 2. Gate 1 samples
    g1 = _run_gate1_samples()

    # 3. Parallel 15-symbol evaluation
    hw_cands_by_pol: Dict[str, List[Dict[str, Any]]] = {
        X0_STEPBE_BASE: [], X1_ORX6_ORBIT_PUFF: [], DS1_DUALSPEED_BALANCED: [], FMS_H3_RATCHETONLY_NOMARKETDUMP: [],
    }
    hw_paired_3a: Dict[str, List[Dict[str, Any]]] = {
        "A0_Base_X0": [], "A1_Base_DS1": [], "A2_Split_3m5mX0_MidDS1": [], "A3_Split_3m5mX0_MidEvoFMSH3": [], "X1_ORX6_Ref": [],
    }
    hw_pertf_a: Dict[str, List[Dict[str, Any]]] = {
        "A0_Base_X0": [], "A1_Base_DS1": [], "A2_Split_3m5mX0_MidDS1": [], "A3_Split_3m5mX0_MidEvoFMSH3": [], "A4_CausalEntryGrand_SplitA2": [],
    }
    rtg_cands_x0: Dict[str, List[Dict[str, Any]]] = {t: [] for t in RTG_TIERS}
    rtg_cands_split: Dict[str, List[Dict[str, Any]]] = {t: [] for t in RTG_TIERS}
    rtg_pertf_x0: Dict[str, List[Dict[str, Any]]] = {t: [] for t in RTG_TIERS}
    rtg_pertf_split: Dict[str, List[Dict[str, Any]]] = {t: [] for t in RTG_TIERS}
    rtg_diag15m_split: Dict[str, List[Dict[str, Any]]] = {t: [] for t in RTG_TIERS}
    rand_rtg_agg: Dict[Tuple[str, str], Tuple[np.ndarray, int]] = {}

    with ProcessPoolExecutor(max_workers=8) as ex:
        for part in ex.map(_eval_symbol_worker, CONTRACTS_15):
            for pol, rows in part["hw_cands_by_pol"].items():
                hw_cands_by_pol[pol].extend(rows)
            for k, rows in part["hw_paired_3a"].items():
                hw_paired_3a[k].extend(rows)
            for k, rows in part["hw_pertf_a"].items():
                hw_pertf_a[k].extend(rows)
            for t in RTG_TIERS:
                rtg_cands_x0[t].extend(part["rtg_cands_x0"][t])
                rtg_cands_split[t].extend(part["rtg_cands_split"][t])
                rtg_pertf_x0[t].extend(part["rtg_pertf_x0"][t])
                rtg_pertf_split[t].extend(part["rtg_pertf_split"][t])
                rtg_diag15m_split[t].extend(part["rtg_diag15m_split"][t])
            for rk_key, (arr, cnt) in part["rand_rtg"].items():
                if rk_key not in rand_rtg_agg:
                    rand_rtg_agg[rk_key] = (arr.copy(), cnt)
                else:
                    prev_arr, prev_cnt = rand_rtg_agg[rk_key]
                    rand_rtg_agg[rk_key] = (prev_arr + arr, prev_cnt + cnt)

    # 4. Reconcile A0_Base_X0 & A1_Base_DS1 against Run 264 result.json
    reconcile_max_diff = 0.0
    reconcile_ok = True
    if RUN264_RESULT.exists():
        r264 = json.loads(RUN264_RESULT.read_text(encoding="utf-8"))
        for aname, pol_key in (("A0_Base_X0", X0_STEPBE_BASE), ("A1_Base_DS1", DS1_DUALSPEED_BALANCED)):
            cur_r = _summarize_trades(hw_pertf_a[aname])["sum_2t_r"]
            ref_r = float(r264["step3b_account"]["ROUTED_PerTF_K1"][pol_key]["net_2t_r"])
            diff = abs(cur_r - ref_r)
            reconcile_max_diff = max(reconcile_max_diff, diff)
        reconcile_ok = reconcile_max_diff <= 0.05

    # 5. Axis A summaries
    axis_a_pertf: Dict[str, Any] = {}
    axis_a_gk1: Dict[str, Any] = {}
    axis_a_cap8: Dict[str, Any] = {}
    paired_top5: Dict[str, float] = {}
    for name in ("A0_Base_X0", "A1_Base_DS1", "A2_Split_3m5mX0_MidDS1", "A3_Split_3m5mX0_MidEvoFMSH3", "A4_CausalEntryGrand_SplitA2"):
        cands = _build_split_hw_cands(hw_cands_by_pol, name)
        st_pt = _summarize_trades(hw_pertf_a[name])
        st_pt.update(_symbol_dist_metrics(hw_pertf_a[name]))
        axis_a_pertf[name] = st_pt
        axis_a_gk1[name] = _simulate_portfolio_account(cands, mode="global_k1")
        axis_a_cap8[name] = _simulate_portfolio_account(cands, mode="freebe_cap8")
        if name in hw_paired_3a:
            paired_top5[name] = _top5_retention(hw_paired_3a[name], hw_paired_3a["X1_ORX6_Ref"])

    # Strictly causal entry_grand audit on A2_Split Per-TF K=1
    a2_pt_trades = hw_pertf_a["A2_Split_3m5mX0_MidDS1"]
    tot_a2 = max(1, len(a2_pt_trades))
    eg_t = [r for r in a2_pt_trades if r["is_grand_entry"]]
    eg_f = [r for r in a2_pt_trades if not r["is_grand_entry"]]
    eg_f_grew = [r for r in eg_f if r["ever_grand_runner"]]
    eg_f_stay = [r for r in eg_f if not r["ever_grand_runner"]]
    causal_entry_grand_audit = {}
    for k_lbl, grp in (
        ("entry_grand_true", eg_t),
        ("entry_grand_false_total", eg_f),
        ("entry_grand_false_grew_true", eg_f_grew),
        ("entry_grand_false_stayed_false", eg_f_stay),
    ):
        st = _summarize_trades(grp)
        st["pct"] = round(100.0 * len(grp) / float(tot_a2), 2)
        st["grew_grand_n"] = int(sum(1 for r in grp if r["ever_grand_runner"]))
        causal_entry_grand_audit[k_lbl] = st

    # 6. Axis B standalone summaries
    axis_b_standalone: Dict[str, Any] = {}
    axis_b_by_tf: Dict[str, Dict[str, Any]] = {}
    for tname in RTG_TIERS:
        tr_sp = rtg_pertf_split[tname]
        tr_x0 = rtg_pertf_x0[tname]
        sw_sp = [r for r in tr_sp if r["tf"] in SWING_TFS]
        sw_x0 = [r for r in tr_x0 if r["tf"] in SWING_TFS]
        entry_b: Dict[str, Any] = {
            "all_8tf_split": _summarize_trades(tr_sp),
            "all_8tf_x0": _summarize_trades(tr_x0),
            "swing_60_1d_split": _summarize_trades(sw_sp),
            "swing_60_1d_x0": _summarize_trades(sw_x0),
            "diag_15m_split": _summarize_trades(rtg_diag15m_split[tname]),
        }
        if tname in ("RTG_S2_F1_NoCoil", "RTG_S4_F1_GrandOrCascV3"):
            r_all = np.zeros(N_RAND_SEEDS, dtype=np.float64)
            r_sw = np.zeros(N_RAND_SEEDS, dtype=np.float64)
            for tf in ACTIVE_8TFS:
                if (tname, tf) in rand_rtg_agg:
                    r_all += rand_rtg_agg[(tname, tf)][0]
                    if tf in SWING_TFS:
                        r_sw += rand_rtg_agg[(tname, tf)][0]
            s_all = entry_b["all_8tf_split"]["sum_2t_r"]
            s_sw = entry_b["swing_60_1d_split"]["sum_2t_r"]
            z_all = (s_all - float(np.mean(r_all))) / max(float(np.std(r_all, ddof=1)), 1e-6)
            z_sw = (s_sw - float(np.mean(r_sw))) / max(float(np.std(r_sw, ddof=1)), 1e-6)
            entry_b["rand_z"] = {"all_8tf": round(float(z_all), 2), "swing_60_1d": round(float(z_sw), 2)}
        axis_b_standalone[tname] = entry_b
        axis_b_by_tf[tname] = {tf: _summarize_trades([r for r in tr_sp if r["tf"] == tf]) for tf in ACTIVE_8TFS}

    # 7. Axis C full portfolio combinations
    a2_hw_cands = _build_split_hw_cands(hw_cands_by_pol, "A2_Split_3m5mX0_MidDS1")
    a0_hw_cands = _build_split_hw_cands(hw_cands_by_pol, "A0_Base_X0")
    portfolios: Dict[str, Any] = {}

    def _add_port(cname: str, base_cands: List[Dict[str, Any]], rtg_list: List[Dict[str, Any]]) -> None:
        comb = base_cands + rtg_list
        portfolios[cname] = {
            "pertf_k1": _simulate_pertf_all_account(comb),
            "global_k1": _simulate_portfolio_account(comb, mode="global_k1"),
            "cap8": _simulate_portfolio_account(comb, mode="freebe_cap8"),
        }

    # Reference baselines in Axis C table
    _add_port("Base_A0_X0_NoRTG", a0_hw_cands, [])
    _add_port("Base_A2_Split_NoRTG", a2_hw_cands, [])

    # Scope C1 (Swing 60m..1d), C2 (MidSwing 30m..1d), C3 (All 8TF) across clean RTG tiers
    for t_short, t_full in (("S2NoCoil", "RTG_S2_F1_NoCoil"), ("S3HWSh", "RTG_S3_F1_HWShield"), ("S4GrCasc", "RTG_S4_F1_GrandOrCascV3"), ("S0Raw", "RTG_S0_F1_Raw")):
        _add_port(f"C1_A2_Plus_{t_short}_Swing60_1d", a2_hw_cands, [r for r in rtg_cands_split[t_full] if r["tf"] in SWING_TFS])
        _add_port(f"C2_A2_Plus_{t_short}_Mid30_1d", a2_hw_cands, [r for r in rtg_cands_split[t_full] if r["tf"] in MIDSWING_TFS])
        _add_port(f"C3_A2_Plus_{t_short}_All8TF", a2_hw_cands, list(rtg_cands_split[t_full]))
    # Also test A0_X0 + S4GrCasc / S2NoCoil on Swing60_1d & All8TF for full symmetry
    _add_port("C1_A0X0_Plus_S2NoCoil_Swing60_1d", a0_hw_cands, [r for r in rtg_cands_x0["RTG_S2_F1_NoCoil"] if r["tf"] in SWING_TFS])
    _add_port("C1_A0X0_Plus_S4GrCasc_Swing60_1d", a0_hw_cands, [r for r in rtg_cands_x0["RTG_S4_F1_GrandOrCascV3"] if r["tf"] in SWING_TFS])
    _add_port("C3_A0X0_Plus_S2NoCoil_All8TF", a0_hw_cands, list(rtg_cands_x0["RTG_S2_F1_NoCoil"]))

    # 8. Pre-registered verdicts
    a1_c8 = axis_a_cap8["A1_Base_DS1"]
    a2_c8 = axis_a_cap8["A2_Split_3m5mX0_MidDS1"]
    for cname, cd in portfolios.items():
        cd["cap8"]["delta_vs_a2_2t_r"] = round(float(cd["cap8"]["sum_2t_r"]) - float(a2_c8["sum_2t_r"]), 2)
    h_p1 = (
        reconcile_ok
        and axis_a_pertf["A2_Split_3m5mX0_MidDS1"]["sum_2t_r"] > axis_a_pertf["A1_Base_DS1"]["sum_2t_r"]
        and axis_a_gk1["A2_Split_3m5mX0_MidDS1"]["sum_2t_r"] > axis_a_gk1["A1_Base_DS1"]["sum_2t_r"]
        and a2_c8["sum_2t_r"] > a1_c8["sum_2t_r"]
        and a2_c8["mar_2t"] > a1_c8["mar_2t"]
        and paired_top5["A2_Split_3m5mX0_MidDS1"] >= 95.0
    )
    egf = causal_entry_grand_audit["entry_grand_false_total"]
    h_p2 = (
        egf["h1_2t_r"] < 0.0
        and egf["h2_2t_r"] < 0.0
        and axis_a_cap8["A4_CausalEntryGrand_SplitA2"]["mar_2t"] > a2_c8["mar_2t"]
    )
    h_p3 = any(
        g1["czce_sh_60m_1127_1400"][f"hit_{t.replace('RTG_', '')}"]
        and (
            (axis_b_standalone[t]["swing_60_1d_split"]["h1_2t_r"] > 0 and axis_b_standalone[t]["swing_60_1d_split"]["h2_2t_r"] > 0)
            or (axis_b_standalone[t]["all_8tf_split"]["h1_2t_r"] > 0 and axis_b_standalone[t]["all_8tf_split"]["h2_2t_r"] > 0)
        )
        and (axis_b_standalone[t].get("rand_z", {}).get("swing_60_1d", 1.0) > 0 or axis_b_standalone[t].get("rand_z", {}).get("all_8tf", 1.0) > 0)
        for t in ("RTG_S2_F1_NoCoil", "RTG_S3_F1_HWShield", "RTG_S4_F1_GrandOrCascV3")
    )
    h_p4_hits = []
    for cname, cd in portfolios.items():
        if cname.startswith("Base_"):
            continue
        base_ref = portfolios["Base_A0_X0_NoRTG"]["cap8"] if "_A0X0_" in cname else a2_c8
        c8 = cd["cap8"]
        if (
            c8["sum_2t_r"] > base_ref["sum_2t_r"]
            and c8["mar_2t"] >= base_ref["mar_2t"]
            and c8["ex_top2_2t_r"] >= base_ref["ex_top2_2t_r"]
            and c8["maxdd_2t_r"] <= 1.10 * base_ref["maxdd_2t_r"]
            and c8["h1_2t_r"] > 0.0
            and c8["h2_2t_r"] > 0.0
        ):
            h_p4_hits.append(cname)

    elapsed = round(time.time() - t0, 2)
    result: Dict[str, Any] = {
        "meta": {
            "run_id": RUN_ID,
            "script_sha12": _sha12(Path(__file__)),
            "data_window": "Design_2025_2026 ONLY",
            "design_start_ts": DESIGN_START_TS,
            "design_end_ts": DESIGN_END_TS,
            "val_look": 0,
            "mt4_look": 0,
            "n_contracts": len(CONTRACTS_15),
            "active_tfs": list(ACTIVE_8TFS),
            "cap_freebe": CAP_FREEBE,
            "ortho_tol_bars": ORTHO_TOL_BARS,
            "n_rand_seeds": N_RAND_SEEDS,
            "elapsed_sec": elapsed,
            "constants_literals": [-81, -72, -57, -27, 0, 1, 2, 2.1, 3, 3.1, 4, 5, 8, 10, 11, 12, 13, 14, 15, 20, 24, 27, 30, 35, 45, 50, 57, 60, 72, 81, 95, 100, 120, 168, 240, 263, 264, 265, 1127, 1345, 1400, 1415, 2025, 2026],
        },
        "integrity": {
            "all_frozen_ok": all_frozen_ok,
            "frozen_hashes": frozen_hashes,
            "reconcile_max_diff_r": round(float(reconcile_max_diff), 4),
            "reconcile_ok": reconcile_ok,
        },
        "verdicts": {
            "H_P1_SplitExit": "PASS" if h_p1 else "FAIL",
            "H_P2_CausalEntryGrand": "PASS" if h_p2 else "FAIL",
            "H_P3_RTG_Standalone": "PASS" if h_p3 else "FAIL",
            "H_P4_RTG_Portfolio_Accretive": "PASS" if len(h_p4_hits) > 0 else "FAIL",
            "H_P4_passing_portfolios": h_p4_hits,
        },
        "gate1_samples": g1,
        "axis_a": {
            "paired_top5_retention_pct": paired_top5,
            "pertf_k1": axis_a_pertf,
            "global_k1": axis_a_gk1,
            "cap8": axis_a_cap8,
            "causal_entry_grand_audit": causal_entry_grand_audit,
        },
        "axis_b": {
            "standalone": axis_b_standalone,
            "by_tf": axis_b_by_tf,
        },
        "axis_c": {
            "portfolios": portfolios,
        },
    }

    JSON_OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    md_text = _generate_markdown(result)
    MD_OUT.write_text(md_text, encoding="utf-8")

    # Verify all numbers in report.md against result.json
    num_ok, num_errs = verify_report_numbers_in_json(md_text, result)
    result["integrity"]["report_num_verify"] = bool(num_ok)
    result["integrity"]["report_num_errors"] = list(num_errs)[:20]
    JSON_OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")

    manifest = {
        "run_id": RUN_ID,
        "samples": ["TRG-0027 (CZCE.SH 60m 11-27 14:00 / s60m 14:15)", "CZCE.SH 15m 11-24 13:45 (1795527900)"],
        "gate1_samples": g1,
        "formula_entry": "ROUTED_v2 (EVO3_v2 + ICR_v2 + SCS_v2) + orthogonal non-overlapping RTG_v1 (|j-j_hw|>4)",
    }
    MANIFEST_OUT.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"[Run {RUN_ID}] DONE in {elapsed:.1f}s | frozen_ok={all_frozen_ok} | reconcile_diff={reconcile_max_diff:.4f}R ({reconcile_ok}) | num_verify={num_ok} ({len(num_errs)} errs)")
    print("VERDICTS:", json.dumps(result["verdicts"], ensure_ascii=False))
    if not num_ok:
        print("NUM_ERRS:", num_errs[:10])


if __name__ == "__main__":
    main()
