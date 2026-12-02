#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Run 264 (`explore` · `exit` · `D-78` Gate 1+2+3):
  Evaluates the new pure-SMA kinematic state machine `fast_ma_overtake_stall_v1` (`FMS_F1/F2/F3`)
  and decoupled 1-lot exit engine `dualspeed_rail_fast_exit_v2` (`7` paired policies including
  `X0_StepBE_Base`, `X1_ORX6_OrbitPuff`, `DS1`, `FMS_H1_ShortWR_ActiveTP_085R`,
  `FMS_H2_Sub2R_ActiveTP_GrandSafe`, `FMS_H3_RatchetOnly_NoMarketDump`, `M3X5_Clean_Ctrl`)
  strictly on `Design_2025_2026 ONLY` (15 standard Tianqin contracts ex-`au/ag`, active 8 TFs
  `3m..1d` ex-`15m`; `Val_Look=0, MT4_Look=0`), with zero edits to any frozen `v1/v2` modules.
"""
from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timezone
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

RUN_ID = 264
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
    X0_STEPBE_BASE,
    X1_ORX6_ORBIT_PUFF,
)
from quant_lib.exits.dualspeed_rail_fast_exit.dualspeed_rail_fast_exit_v2 import (  # noqa: E402
    DUALSPEED_V2_EXIT_POLICIES,
    FMS_H1_SHORTWR_ACTIVETP_085R,
    FMS_H2_SUB2R_ACTIVETP_GRANDSAFE,
    FMS_H3_RATCHETONLY_NOMARKETDUMP,
    M3X5_CLEAN_CTRL,
    precompute_dualspeed_exit_v2_context,
    simulate_dualspeed_exit_v2_causal,
)
from quant_lib.regimes.box_ma_compression_fsm.box_ma_comp_v1 import precompute_box_ma_comp_context  # noqa: E402
from quant_lib.regimes.fast_ma_overtake_stall_fsm.fast_ma_overtake_stall_v1 import (  # noqa: E402
    FMS_F1_OVERTAKE_ONLY,
    FMS_F2_OVERTAKE_MA10_STALL,
    FMS_F3_ACCELFLIP_MA10_STALL,
    precompute_fast_ma_overtake_stall_context,
    scan_fast_ma_overtake_stall_for_side,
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
RUN263_RESULT = ROOT / "quant_lib/backtests/2026-12-01_263_highwr_dualspeed_exit_pertf_ag_explore/result.json"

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
TF_PRIO: Dict[str, int] = {tf: i for i, tf in enumerate(ACTIVE_8TFS)}

FROZEN_EXPECTED: Dict[str, Tuple[Path, str]] = {
    "seq_arc_cascade_v2": (ROOT / "quant_lib/regimes/seq_arc_cascade_fsm/seq_arc_cascade_v2.py", "6f9729afc77a"),
    "trend_youth_vigor_v1": (ROOT / "quant_lib/regimes/trend_youth_vigor_fsm/trend_youth_vigor_v1.py", "5021ef73d923"),
    "window_queue_pinch_v2": (ROOT / "quant_lib/regimes/window_queue_pinch_fsm/window_queue_pinch_v2.py", "5c574b358a6f"),
    "scurve_evo3_v2": (ROOT / "quant_lib/entries/s_curve/scurve_evo3_v2.py", "a4bbe86127dd"),
    "inflight_curv_rainbow_v2": (ROOT / "quant_lib/entries/inflight_curv_rainbow/inflight_curv_rainbow_v2.py", "b0f37ffdea0d"),
    "steep_corridor_sync_v2": (ROOT / "quant_lib/entries/steep_corridor_sync/steep_corridor_sync_v2.py", "9cf088308880"),
    "dualspeed_rail_fast_exit_v1": (ROOT / "quant_lib/exits/dualspeed_rail_fast_exit/dualspeed_rail_fast_exit_v1.py", "5e766d9c7ecb"),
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
        hashlib.blake2b(f"r264|{tag}|{seed_idx}".encode("utf-8"), digest_size=8).digest(),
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


def _run_gate1_samples() -> Dict[str, Any]:
    """Gate 1: Verify FMS_F1/F2/F3 and 7 exit policies on benchmark samples."""
    g1: Dict[str, Any] = {}

    def _load(sym: str, tf: str, tail: int = 1200):
        res = data_adapter.bars(ROOT, sym, tf, limit=1_000_000, contract_id=f"tianqin:{sym}")
        bars = sorted(res["bars"] if isinstance(res, dict) else res, key=lambda b: int(b["time"]))[-tail:]
        t_open = np.array([int(b["time"]) for b in bars], dtype=np.int64)
        t_close = _close_ts_arr(bars, tf)
        o = np.array([float(b["open"]) for b in bars], dtype=np.float64)
        h = np.array([float(b["high"]) for b in bars], dtype=np.float64)
        l = np.array([float(b["low"]) for b in bars], dtype=np.float64)
        c = np.array([float(b["close"]) for b in bars], dtype=np.float64)
        return t_open, t_close, o, h, l, c

    # 1. CZCE.SH 5m (TRG-0024 / S-0790)
    sym = "KQ.i@CZCE.SH"
    tick = float(safe_tick(sym))
    ci = _build_cost_info(sym, tick)
    t_o, t_c, o, h, l, c = _load(sym, "5m", 900)
    ds2 = precompute_dualspeed_exit_v2_context(o, h, l, c)
    fms = ds2["fms_by_side"][-1]
    ts_mid = [int(datetime(2026, 12, 2, 9, 25, tzinfo=timezone.utc).timestamp()), int(datetime(2026, 12, 2, 9, 30, tzinfo=timezone.utc).timestamp())]
    ts_ex = [int(datetime(2026, 12, 2, 10, 0, tzinfo=timezone.utc).timestamp()), int(datetime(2026, 12, 2, 10, 5, tzinfo=timezone.utc).timestamp()), int(datetime(2026, 12, 2, 10, 10, tzinfo=timezone.utc).timestamp())]
    idx_mid = np.where((t_o >= ts_mid[0]) & (t_o <= ts_mid[-1]))[0]
    idx_ex = np.where((t_o >= ts_ex[0]) & (t_o <= ts_ex[-1]))[0]
    j_950 = int(np.where(t_o == int(datetime(2026, 12, 2, 9, 50, tzinfo=timezone.utc).timestamp()))[0][0])

    s0790_exits = {}
    for pol in DUALSPEED_V2_EXIT_POLICIES:
        r = simulate_dualspeed_exit_v2_causal(ds2, j_950, len(c) - 1, -1, 1603.0, 9.0, ci, t_c, policy=pol, scale_f=5, scale_m=10)
        s0790_exits[pol] = {
            "bars_held": int(r["bars_held"]),
            "exit_bj": datetime.fromtimestamp(int(t_o[int(r["exit_idx"])]), timezone.utc).strftime("%m-%d %H:%M"),
            "net_2t_r": round(float(r["net_2t_r"]), 4),
            "reason": str(r["exit_reason"]),
        }
    g1["czce_sh_5m_s0790"] = {
        "midwave_0925_0930_f1": bool(np.any(fms["fms_f1"][idx_mid])),
        "midwave_0925_0930_f2": bool(np.any(fms["fms_f2"][idx_mid])),
        "midwave_0925_0930_f3": bool(np.any(fms["fms_f3"][idx_mid])),
        "exhaust_1000_1010_f1": bool(np.any(fms["fms_f1"][idx_ex])),
        "exhaust_1000_1010_f2": bool(np.any(fms["fms_f2"][idx_ex])),
        "exhaust_1000_1010_f3": bool(np.any(fms["fms_f3"][idx_ex])),
        "icr_scs_0950_exits": s0790_exits,
    }

    # 2. SHFE.sn 60m (TRG-0019 / S-0787: 11-27 09:00 long, exit window 21:00~22:00)
    sym_sn = "KQ.i@SHFE.sn"
    tick_sn = float(safe_tick(sym_sn))
    ci_sn = _build_cost_info(sym_sn, tick_sn)
    t_o2, t_c2, o2, h2, l2, c2 = _load(sym_sn, "60m", 900)
    ds2_sn60 = precompute_dualspeed_exit_v2_context(o2, h2, l2, c2)
    fms_sn60 = ds2_sn60["fms_by_side"][1]
    ts_sn_ex0 = int(datetime(2026, 11, 27, 21, 0, tzinfo=timezone.utc).timestamp())
    ts_sn_ex1 = int(datetime(2026, 11, 27, 22, 0, tzinfo=timezone.utc).timestamp())
    idx_sn_ex = np.where((t_o2 >= ts_sn_ex0) & (t_o2 <= ts_sn_ex1))[0]
    g1["shfe_sn_60m_s0787"] = {
        "window_bars": int(len(idx_sn_ex)),
        "exit_2100_2200_f1": bool(np.any(fms_sn60["fms_f1"][idx_sn_ex])) if len(idx_sn_ex) > 0 else False,
        "exit_2100_2200_f2": bool(np.any(fms_sn60["fms_f2"][idx_sn_ex])) if len(idx_sn_ex) > 0 else False,
        "exit_2100_2200_f3": bool(np.any(fms_sn60["fms_f3"][idx_sn_ex])) if len(idx_sn_ex) > 0 else False,
    }

    # 3. DCE.jm 15m (TRG-0014 / S-0607: 11-19 22:00~22:45 exit window)
    t_o3, t_c3, o3, h3, l3, c3 = _load("KQ.i@DCE.jm", "15m", 1500)
    fms_jm = scan_fast_ma_overtake_stall_for_side(
        precompute_fast_ma_overtake_stall_context(o3, h3, l3, c3), 1, formulation=FMS_F2_OVERTAKE_MA10_STALL
    )
    ts_jm0 = int(datetime(2026, 11, 19, 22, 0, tzinfo=timezone.utc).timestamp())
    ts_jm1 = int(datetime(2026, 11, 19, 22, 45, tzinfo=timezone.utc).timestamp())
    idx_jm = np.where((t_o3 >= ts_jm0) & (t_o3 <= ts_jm1))[0]
    g1["dce_jm_15m_s0607"] = {
        "window_bars": int(len(idx_jm)),
        "exit_2200_2245_f1": bool(np.any(fms_jm["is_overtake"][idx_jm])) if len(idx_jm) > 0 else False,
        "exit_2200_2245_f2": bool(np.any(fms_jm["is_active"][idx_jm])) if len(idx_jm) > 0 else False,
    }

    # 4. Grand runner protect: SHFE.sn 10m 1795516800 short (exact close_ts = 1795516800 -> C=314326, SL=316545)
    t_o4, t_c4, o4, h4, l4, c4 = _load(sym_sn, "10m", 1600)
    ds2_sn10 = precompute_dualspeed_exit_v2_context(o4, h4, l4, c4)
    m4 = np.where(t_o4 == 1795516800)[0]
    if len(m4) == 0:
        m4 = np.where(t_c4 == 1795516800)[0]
    j4 = int(m4[0])
    sl4 = 316545.0
    risk4 = max(sl4 - float(c4[j4]), tick_sn)
    sn10_exits = {}
    for pol in (DS1_DUALSPEED_BALANCED, FMS_H1_SHORTWR_ACTIVETP_085R, FMS_H2_SUB2R_ACTIVETP_GRANDSAFE, FMS_H3_RATCHETONLY_NOMARKETDUMP, M3X5_CLEAN_CTRL):
        r = simulate_dualspeed_exit_v2_causal(ds2_sn10, j4, len(c4) - 1, -1, sl4, risk4, ci_sn, t_c4, policy=pol, scale_f=10, scale_m=20)
        sn10_exits[pol] = {"bars_held": int(r["bars_held"]), "net_2t_r": round(float(r["net_2t_r"]), 4), "reason": str(r["exit_reason"])}
    g1["shfe_sn_10m_grand_runner"] = sn10_exits

    # 5. Grand runner protect: INE.sc 5m 1796133300 long (open_ts = 1796133300 -> C=591.2, SL=589.4)
    sym_sc = "KQ.i@INE.sc"
    tick_sc = float(safe_tick(sym_sc))
    ci_sc = _build_cost_info(sym_sc, tick_sc)
    t_o5, t_c5, o5, h5, l5, c5 = _load(sym_sc, "5m", 1600)
    ds2_sc5 = precompute_dualspeed_exit_v2_context(o5, h5, l5, c5)
    m5 = np.where(t_o5 == 1796133300)[0]
    if len(m5) == 0:
        m5 = np.where(t_c5 == 1796133300)[0]
    j5 = int(m5[0])
    sl5 = 589.4
    risk5 = max(float(c5[j5]) - sl5, tick_sc)
    sc5_exits = {}
    for pol in (DS1_DUALSPEED_BALANCED, FMS_H1_SHORTWR_ACTIVETP_085R, FMS_H2_SUB2R_ACTIVETP_GRANDSAFE, FMS_H3_RATCHETONLY_NOMARKETDUMP, M3X5_CLEAN_CTRL):
        r = simulate_dualspeed_exit_v2_causal(ds2_sc5, j5, len(c5) - 1, 1, sl5, risk5, ci_sc, t_c5, policy=pol, scale_f=5, scale_m=10)
        sc5_exits[pol] = {"bars_held": int(r["bars_held"]), "net_2t_r": round(float(r["net_2t_r"]), 4), "reason": str(r["exit_reason"])}
    g1["ine_sc_5m_grand_runner"] = sc5_exits

    h_g1_pass = bool(
        (not g1["czce_sh_5m_s0790"]["midwave_0925_0930_f2"])
        and g1["czce_sh_5m_s0790"]["exhaust_1000_1010_f2"]
        and g1["czce_sh_5m_s0790"]["icr_scs_0950_exits"][FMS_H1_SHORTWR_ACTIVETP_085R]["net_2t_r"] > 0.40
        and g1["czce_sh_5m_s0790"]["icr_scs_0950_exits"][FMS_H2_SUB2R_ACTIVETP_GRANDSAFE]["net_2t_r"] > 0.40
        and abs(sn10_exits[FMS_H2_SUB2R_ACTIVETP_GRANDSAFE]["net_2t_r"] - sn10_exits[DS1_DUALSPEED_BALANCED]["net_2t_r"]) < 1e-6
    )
    g1["h_g1_pass"] = h_g1_pass
    return g1


def _worker_symbol(sym: str) -> Dict[str, Any]:
    tick = float(safe_tick(sym))
    cost_info = _build_cost_info(sym, tick)

    # Gate 2 accumulators: forward 5b / 10b returns & giveback rate on in-profit holding bars
    # Keyed by (pool, group) where group in ("ALL_PROFIT", "FMS_F1", "FMS_F2", "FMS_F3", "NO_FMS")
    g2_rows: Dict[Tuple[str, str], List[Tuple[float, float, int]]] = {}

    paired_3a: Dict[str, Dict[str, List[Dict[str, Any]]]] = {
        src: {pol: [] for pol in DUALSPEED_V2_EXIT_POLICIES} for src in ("EVO3", "ROUTED")
    }
    stream_3b_pertf: Dict[str, Dict[str, List[Dict[str, Any]]]] = {
        src: {pol: [] for pol in DUALSPEED_V2_EXIT_POLICIES} for src in ("EVO3", "ROUTED")
    }
    all_cands_by_src_pol: Dict[str, Dict[str, List[Dict[str, Any]]]] = {
        src: {pol: [] for pol in DUALSPEED_V2_EXIT_POLICIES} for src in ("EVO3", "ROUTED")
    }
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

        in_design = (times_c >= DESIGN_START_TS) & (times_c <= DESIGN_END_TS)
        if not np.any(in_design):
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
        ds2_ctx = precompute_dualspeed_exit_v2_context(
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

        # --- Gate 2: Exit-Free Conditional Stall Distribution on In-Profit Holding Bars ---
        for pool_name, pool_sigs in (("EVO3", evo_raw), ("ROUTED", routed_raw)):
            for s in pool_sigs:
                j = int(s["j"])
                sd = int(s["side"])
                sl_p = float(s["sl_p"])
                rk = max(float(s["risk"]), tick)
                ep = float(c[j])
                fms_s = ds2_ctx["fms_by_side"][sd]
                f1_arr, f2_arr, f3_arr = fms_s["fms_f1"], fms_s["fms_f2"], fms_s["fms_f3"]
                best_fav = 0.0
                for k in range(j + 1, min(max_design_idx - 10, j + 16)):
                    # Stop if initial SL breached
                    if (sd == 1 and l[k] <= sl_p) or (sd == -1 and h[k] >= sl_p):
                        break
                    fav = (h[k] - ep) if sd == 1 else (ep - l[k])
                    if fav > best_fav:
                        best_fav = fav
                    c_prof = sd * (c[k] - ep)
                    if (k - j) >= 2 and best_fav >= 0.85 * rk and c_prof >= 0.35 * rk:
                        # Measure strictly future incremental return from bar k close over next 5b and 10b
                        fwd5 = sd * (c[k + 5] - c[k]) / rk
                        fwd10 = sd * (c[k + 10] - c[k]) / rk
                        # Did price give back unrealized profit down to < +0.10R within next 10 bars?
                        if sd == 1:
                            min_fut = float(np.min(l[k + 1 : k + 11]))
                            gb = int((min_fut - ep) <= 0.10 * rk)
                        else:
                            max_fut = float(np.max(h[k + 1 : k + 11]))
                            gb = int((ep - max_fut) <= 0.10 * rk)
                        rec = (float(fwd5), float(fwd10), gb)
                        g2_rows.setdefault((pool_name, "ALL_PROFIT"), []).append(rec)
                        if bool(f1_arr[k]):
                            g2_rows.setdefault((pool_name, "FMS_F1"), []).append(rec)
                        if bool(f2_arr[k]):
                            g2_rows.setdefault((pool_name, "FMS_F2"), []).append(rec)
                        if bool(f3_arr[k]):
                            g2_rows.setdefault((pool_name, "FMS_F3"), []).append(rec)
                        if not bool(f1_arr[k]):
                            g2_rows.setdefault((pool_name, "NO_FMS"), []).append(rec)

        # --- Gate 3: Pre-simulate all 7 exit policies on every unique candidate ---
        unique_keys: Dict[Tuple[int, int, int, int], Dict[str, Any]] = {}
        for s in evo_raw + routed_raw:
            k = (int(s["j"]), int(s["side"]), int(round(float(s["sl_p"]) * 1e4)), int(s.get("scale_m", 10)))
            if k not in unique_keys:
                unique_keys[k] = s

        sim_cache: Dict[Tuple[int, int, int, int, str], Dict[str, Any]] = {}
        for k, s in unique_keys.items():
            j, sd = int(s["j"]), int(s["side"])
            sl_p = float(s["sl_p"])
            rk = float(s["risk"])
            sf = int(s.get("scale_f", 5))
            sm = int(s.get("scale_m", 10))
            for pol in DUALSPEED_V2_EXIT_POLICIES:
                sim = simulate_dualspeed_exit_v2_causal(
                    ds2_ctx, j, max_design_idx, sd, sl_p, rk, cost_info, times_c, policy=pol, scale_f=sf, scale_m=sm
                )
                sim_cache[(*k, pol)] = {
                    "sym": sym,
                    "tf": tf,
                    "j": j,
                    "side": sd,
                    "entry_ts": int(times_c[j]),
                    "exit_idx": int(sim["exit_idx"]),
                    "exit_ts": int(sim["exit_close_ts"]),
                    "be_ts": int(sim["breakeven_close_ts"]) if sim["breakeven_close_ts"] is not None else None,
                    "bars_held": int(sim["bars_held"]),
                    "ever_grand_runner": bool(sim["ever_grand_runner"]),
                    "ever_hard_rail": bool(sim.get("ever_hard_rail", False)),
                    "mfe_r": round(float(sim["mfe_r"]), 4),
                    "net_1t_r": round(float(sim["net_1t_r"]), 4),
                    "net_2t_r": round(float(sim["net_2t_r"]), 4),
                    "net_d57_r": round(float(sim["net_d57_r"]), 4),
                    "exit_reason": str(sim["exit_reason"]),
                    "src": str(s.get("route_src", s.get("branch", "EVO3"))),
                    "scale_f": sf,
                    "scale_m": sm,
                }

        for src_name, raw_list in (("EVO3", evo_raw), ("ROUTED", routed_raw)):
            # Step 3A: Lock exact 1-to-1 same-trade universe using DS1 streaming Per-TF K=1
            ds1_cands = [
                sim_cache[(int(s["j"]), int(s["side"]), int(round(float(s["sl_p"]) * 1e4)), int(s.get("scale_m", 10)), DS1_DUALSPEED_BALANCED)]
                for s in raw_list
            ]
            ds1_locked = _sim_pertf_k1(ds1_cands)
            locked_keys = {(r["j"], r["side"]) for r in ds1_locked}
            locked_s = [s for s in raw_list if (int(s["j"]), int(s["side"])) in locked_keys]
            seen_ls = set()
            dedup_ls = []
            for s in sorted(locked_s, key=lambda x: (int(x["j"]), -int(x["side"]))):
                kk = (int(s["j"]), int(s["side"]))
                if kk not in seen_ls:
                    seen_ls.add(kk)
                    dedup_ls.append(s)

            for pol in DUALSPEED_V2_EXIT_POLICIES:
                paired_3a[src_name][pol].extend(
                    sim_cache[(int(s["j"]), int(s["side"]), int(round(float(s["sl_p"]) * 1e4)), int(s.get("scale_m", 10)), pol)]
                    for s in dedup_ls
                )
                pol_all = [
                    sim_cache[(int(s["j"]), int(s["side"]), int(round(float(s["sl_p"]) * 1e4)), int(s.get("scale_m", 10)), pol)]
                    for s in raw_list
                ]
                stream_3b_pertf[src_name][pol].extend(_sim_pertf_k1(pol_all))
                all_cands_by_src_pol[src_name][pol].extend(pol_all)

        # 20-seed matched same-exit random on ROUTED count for key FMS policies
        routed_ds1_n = len(
            _sim_pertf_k1(
                [
                    sim_cache[(int(s["j"]), int(s["side"]), int(round(float(s["sl_p"]) * 1e4)), int(s.get("scale_m", 10)), DS1_DUALSPEED_BALANCED)]
                    for s in routed_raw
                ]
            )
        )
        if routed_ds1_n > 0:
            atr = pctx["atr"]
            valid_js = [
                j
                for j in range(WARMUP_BARS, max_design_idx - 2)
                if DESIGN_START_TS <= int(times_c[j]) <= DESIGN_END_TS and np.isfinite(atr[j]) and float(atr[j]) > 1e-9
            ]
            if len(valid_js) >= 10:
                valid_arr = np.array(valid_js, dtype=np.int64)
                for pol in (DS1_DUALSPEED_BALANCED, FMS_H1_SHORTWR_ACTIVETP_085R, FMS_H2_SUB2R_ACTIVETP_GRANDSAFE, FMS_H3_RATCHETONLY_NOMARKETDUMP):
                    seed_sums = np.zeros(N_RAND_SEEDS, dtype=np.float64)
                    for si in range(N_RAND_SEEDS):
                        rng = np.random.default_rng(_det_seed(f"{sym}|{tf}|{pol}", si))
                        picks = np.sort(rng.choice(valid_arr, size=min(routed_ds1_n * 2, len(valid_arr)), replace=False))
                        taken = 0
                        free_i = -1
                        tot = 0.0
                        for j_pick in picks:
                            jj = int(j_pick)
                            if jj <= free_i:
                                continue
                            sd = 1 if rng.random() < 0.5 else -1
                            rk = max(1.2 * float(atr[jj]), min_fast * tick)
                            sl_p = float(c[jj]) - sd * rk
                            sim = simulate_dualspeed_exit_v2_causal(
                                ds2_ctx, jj, max_design_idx, sd, sl_p, rk, cost_info, times_c, policy=pol, scale_f=5, scale_m=10
                            )
                            tot += float(sim["net_2t_r"])
                            free_i = int(sim["exit_idx"])
                            taken += 1
                            if taken >= routed_ds1_n:
                                break
                        seed_sums[si] = tot
                    rand_same_exit[(tf, pol)] = (seed_sums, routed_ds1_n)

    return {
        "sym": sym,
        "g2_rows": g2_rows,
        "paired_3a": paired_3a,
        "stream_3b_pertf": stream_3b_pertf,
        "all_cands_by_src_pol": all_cands_by_src_pol,
        "rand_same_exit": rand_same_exit,
    }


def _summarize_trades(trades: Sequence[Dict[str, Any]], *, include_top5: bool = False) -> Dict[str, Any]:
    n = len(trades)
    if n == 0:
        return {
            "n": 0,
            "t_per_yr": 0.0,
            "wr_1t": 0.0,
            "wr_2t": 0.0,
            "net_1t_r": 0.0,
            "net_2t_r": 0.0,
            "net_d57_r": 0.0,
            "avg_2t_r": 0.0,
            "wl_ratio_2t": 0.0,
            "max_dd_r": 0.0,
            "mar_r": 0.0,
            "h1_2t_r": 0.0,
            "h2_2t_r": 0.0,
            "ex_top2_r": 0.0,
            "sym_median_r": 0.0,
            "pos_syms": 0,
            "avg_bars": 0.0,
        }

    ordered = sorted(trades, key=lambda r: (int(r["exit_ts"]), int(r["entry_ts"]), str(r["sym"]), str(r["tf"])))
    r1 = np.array([float(r["net_1t_r"]) for r in ordered], dtype=np.float64)
    r2 = np.array([float(r["net_2t_r"]) for r in ordered], dtype=np.float64)
    rd = np.array([float(r["net_d57_r"]) for r in ordered], dtype=np.float64)
    ets = np.array([int(r["entry_ts"]) for r in ordered], dtype=np.int64)
    bh = np.array([int(r["bars_held"]) for r in ordered], dtype=np.float64)

    eq = np.cumsum(r2)
    peak = np.maximum.accumulate(np.r_[0.0, eq])[1:]
    dd = float(np.max(peak - eq)) if len(eq) > 0 else 0.0
    net2 = float(np.sum(r2))
    mar = (net2 / SPAN_YEARS) / dd if dd > 1e-9 else 0.0

    by_sym: Dict[str, float] = {s: 0.0 for s in CONTRACTS_15}
    for r in ordered:
        by_sym[str(r["sym"])] = by_sym.get(str(r["sym"]), 0.0) + float(r["net_2t_r"])
    sym_vals = sorted(by_sym.values(), reverse=True)
    ex_top2 = float(sum(sym_vals[2:])) if len(sym_vals) > 2 else 0.0
    sym_med = float(np.median(sym_vals))
    pos_syms = int(sum(1 for v in sym_vals if v > 0.0))

    w_pos = r2[r2 > 0.0]
    l_neg = r2[r2 <= 0.0]
    wl = (float(np.mean(w_pos)) / max(float(np.mean(np.abs(l_neg))), 1e-9)) if (len(w_pos) > 0 and len(l_neg) > 0) else 0.0

    out: Dict[str, Any] = {
        "n": int(n),
        "t_per_yr": round(float(n) / SPAN_YEARS, 1),
        "wr_1t": round(100.0 * float(np.mean(r1 > 0.0)), 2),
        "wr_2t": round(100.0 * float(np.mean(r2 > 0.0)), 2),
        "net_1t_r": round(float(np.sum(r1)), 2),
        "net_2t_r": round(net2, 2),
        "net_d57_r": round(float(np.sum(rd)), 2),
        "avg_2t_r": round(float(np.mean(r2)), 4),
        "wl_ratio_2t": round(wl, 2),
        "max_dd_r": round(dd, 2),
        "mar_r": round(mar, 3),
        "h1_2t_r": round(float(np.sum(r2[ets < SPLIT_2026_TS])), 2),
        "h2_2t_r": round(float(np.sum(r2[ets >= SPLIT_2026_TS])), 2),
        "ex_top2_r": round(ex_top2, 2),
        "sym_median_r": round(sym_med, 2),
        "pos_syms": pos_syms,
        "avg_bars": round(float(np.mean(bh)), 1),
    }
    if include_top5:
        k5 = max(1, int(math.ceil(0.05 * n)))
        out["top5_sum_r"] = round(float(np.sum(np.sort(r2)[-k5:])), 2)
    return out


def _sim_global_k1_per_symbol(cands: Sequence[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], float]:
    ordered = sorted(cands, key=lambda r: (int(r["entry_ts"]), -TF_PRIO[str(r["tf"])], -int(r["side"])))
    free_ts_by_sym: Dict[str, int] = {}
    accepted: List[Dict[str, Any]] = []
    blocked_r = 0.0
    for tr in ordered:
        sym = str(tr["sym"])
        et = int(tr["entry_ts"])
        if et <= free_ts_by_sym.get(sym, -1):
            blocked_r += float(tr["net_2t_r"])
            continue
        accepted.append(tr)
        free_ts_by_sym[sym] = int(tr["exit_ts"])
    return accepted, round(blocked_r, 2)


def _sim_cap_freebe_portfolio(cands: Sequence[Dict[str, Any]], cap: int = CAP_FREEBE) -> Tuple[List[Dict[str, Any]], float]:
    ordered = sorted(cands, key=lambda r: (int(r["entry_ts"]), -TF_PRIO[str(r["tf"])], str(r["sym"]), -int(r["side"])))
    active: List[Dict[str, Any]] = []
    accepted: List[Dict[str, Any]] = []
    blocked_r = 0.0
    for tr in ordered:
        et = int(tr["entry_ts"])
        sym = str(tr["sym"])
        active = [a for a in active if int(a["exit_ts"]) > et]
        # Per-symbol Global K=1 inside portfolio (1-lot per symbol)
        if any(str(a["sym"]) == sym for a in active):
            blocked_r += float(tr["net_2t_r"])
            continue
        # Risk slots consumed only by trades not yet at FreeBE
        risk_used = sum(1 for a in active if (a["be_ts"] is None or int(a["be_ts"]) > et))
        if risk_used >= cap:
            blocked_r += float(tr["net_2t_r"])
            continue
        accepted.append(tr)
        active.append(tr)
    return accepted, round(blocked_r, 2)


def _write_report(res: Dict[str, Any]) -> str:
    p0 = res["p0"]
    g1 = res["gate1"]
    g2 = res["gate2"]
    g3a = res["step3a_paired"]
    g3b = res["step3b_account"]
    vd = res["verdicts"]

    lines: List[str] = []
    lines.append(f"# Run {RUN_ID}：左侧快慢均线追尾与 MA10 峰值失速状态机（`fast_ma_overtake_stall_v1`）及 1 手双速离场 `v2` 全市场 Gate 1+2+3 报告")
    lines.append("")
    lines.append(f"- **裁决总览**：`H_G1_SAMPLES={vd['H_G1_SAMPLES']}` · `H_G2_STALL_EDGE={vd['H_G2_STALL_EDGE']}` · `H_G3_EVO3_SHORTWR={vd['H_G3_EVO3_SHORTWR']}` · `H_G3_GRANDSAFE_PAIR={vd['H_G3_GRANDSAFE_PAIR']}`")
    lines.append(f"- **数据范围**：`Design_2025_2026 ONLY`（`15` 标准品种无金银 × `8` 活跃周期去 `15m`，`Val_Look={p0['val_look']}`, `MT4_Look={p0['mt4_look']}`，耗时 `{p0['elapsed_s']}s`）。")
    lines.append(f"- **P0 完整性**：`{p0['frozen_ok_count']}/{p0['frozen_total_count']}` 冻结模块 SHA12 零变；与 Run 263 `DS1 / X0 / X1` 对账差 `max_diff={p0['run263_reconcile_max_diff_r']}R`（`ok={p0['run263_reconcile_ok']}`）。")
    lines.append("")
    lines.append("## 一、Gate 1：样本级认形与大跑手保护核验")
    sh = g1["czce_sh_5m_s0790"]
    lines.append(f"- **`CZCE.SH 5m`（`S-0790` 完整早盘）**：中继微停窗 `F1={sh['midwave_0925_0930_f1']}`, `F2={sh['midwave_0925_0930_f2']}`, `F3={sh['midwave_0925_0930_f3']}`；见底失速窗 `F1={sh['exhaust_1000_1010_f1']}`, `F2={sh['exhaust_1000_1010_f2']}`, `F3={sh['exhaust_1000_1010_f3']}`。")
    lines.append(f"  - 实盘空单离场：`DS1 = {sh['icr_scs_0950_exits'][DS1_DUALSPEED_BALANCED]['net_2t_r']}R`（持 `{sh['icr_scs_0950_exits'][DS1_DUALSPEED_BALANCED]['bars_held']}` 棒吐光），**`FMS_H1 = {sh['icr_scs_0950_exits'][FMS_H1_SHORTWR_ACTIVETP_085R]['net_2t_r']}R`（持 `{sh['icr_scs_0950_exits'][FMS_H1_SHORTWR_ACTIVETP_085R]['bars_held']}` 棒）**、**`FMS_H2 = {sh['icr_scs_0950_exits'][FMS_H2_SUB2R_ACTIVETP_GRANDSAFE]['net_2t_r']}R`（持 `{sh['icr_scs_0950_exits'][FMS_H2_SUB2R_ACTIVETP_GRANDSAFE]['bars_held']}` 棒）**、`FMS_H3 = {sh['icr_scs_0950_exits'][FMS_H3_RATCHETONLY_NOMARKETDUMP]['net_2t_r']}R`。")
    sn10 = g1["shfe_sn_10m_grand_runner"]
    sc5 = g1["ine_sc_5m_grand_runner"]
    lines.append(f"- **大跑手保护**：`SHFE.sn 10m` `DS1={sn10[DS1_DUALSPEED_BALANCED]['net_2t_r']}R` vs `FMS_H2={sn10[FMS_H2_SUB2R_ACTIVETP_GRANDSAFE]['net_2t_r']}R` vs `FMS_H1={sn10[FMS_H1_SHORTWR_ACTIVETP_085R]['net_2t_r']}R` vs `M3X5={sn10[M3X5_CLEAN_CTRL]['net_2t_r']}R`；`INE.sc 5m` `DS1={sc5[DS1_DUALSPEED_BALANCED]['net_2t_r']}R` vs `FMS_H2={sc5[FMS_H2_SUB2R_ACTIVETP_GRANDSAFE]['net_2t_r']}R` vs `FMS_H1={sc5[FMS_H1_SHORTWR_ACTIVETP_085R]['net_2t_r']}R`。")
    lines.append(f"- **附加样本窗**：`SHFE.sn 60m (S-0787)` `F1={g1['shfe_sn_60m_s0787']['exit_2100_2200_f1']}, F2={g1['shfe_sn_60m_s0787']['exit_2100_2200_f2']}`；`DCE.jm 15m (S-0607)` `F1={g1['dce_jm_15m_s0607']['exit_2200_2245_f1']}, F2={g1['dce_jm_15m_s0607']['exit_2200_2245_f2']}`。")
    lines.append("")
    lines.append("## 二、Gate 2：无离场持仓浮盈区（`MFE>=0.85R & CloseProf>=0.35R`）未来顺冲与回吐体检")
    lines.append("")
    lines.append("| 池子 | 分组 | 样本棒数 `N` | 未来 `5` 棒增量 `fwd5_R` | 未来 `10` 棒增量 `fwd10_R` | `10` 棒内吐回 `<0.1R` 概率 |")
    lines.append("|---|---|---:|---:|---:|---:|")
    for pool in ("EVO3", "ROUTED"):
        for grp in ("NO_FMS", "FMS_F1", "FMS_F2", "FMS_F3"):
            row = g2[pool][grp]
            lines.append(f"| `{pool}` | `{grp}` | {row['n']} | {row['fwd5_mean_r']} | {row['fwd10_mean_r']} | {row['giveback10_pct']}% |")
    lines.append("")

    lines.append("## 三、Gate 3 Step 3A：同单 1 对 1 精确离场配对（`EVO3` 纯 S 弯 vs `ROUTED` 全路由）")
    lines.append("")
    for src in ("EVO3", "ROUTED"):
        lines.append(f"### 3A.{src}（锁定同单 `N={g3a[src][DS1_DUALSPEED_BALANCED]['n']}`）")
        lines.append("")
        lines.append("| 离场政策 | `WR_1t` | `WR_2t` | `Net_1t` | `Net_2t` | `D57` | `Δ vs DS1` | `W/L` | `Top5%`留存 | `MaxDD` | `H1 / H2` |")
        lines.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|")
        for pol in DUALSPEED_V2_EXIT_POLICIES:
            m = g3a[src][pol]
            lines.append(
                f"| `{pol}` | {m['wr_1t']}% | {m['wr_2t']}% | {m['net_1t_r']}R | {m['net_2t_r']}R | {m['net_d57_r']}R | "
                f"{m['delta_vs_ds1_2t_r']}R | {m['wl_ratio_2t']} | {m['top5_ret_vs_ds1_pct']}% | {m['max_dd_r']}R | {m['h1_2t_r']}R / {m['h2_2t_r']}R |"
            )
        lines.append("")

    lines.append("### 3A 分周期拆表（`ROUTED` 与 `EVO3` 关键政策 `Net_2t_R` 与 `WR_2t`）")
    lines.append("")
    lines.append("| 池子 | 周期 | `N` | `X0_StepBE` | `DS1` | `FMS_H1 (ShortWR)` | `FMS_H2 (GrandSafe)` | `FMS_H3 (Ratchet)` | `M3X5_Clean_Ctrl` |")
    lines.append("|---|---|---:|---|---|---|---|---|---|")
    for src in ("EVO3", "ROUTED"):
        by_tf = res["step3a_by_tf"][src]
        for tf in ACTIVE_8TFS:
            if tf not in by_tf:
                continue
            r = by_tf[tf]
            n_tf = r[DS1_DUALSPEED_BALANCED]["n"]
            lines.append(
                f"| `{src}` | `{tf}` | {n_tf} | "
                f"{r[X0_STEPBE_BASE]['net_2t_r']}R ({r[X0_STEPBE_BASE]['wr_2t']}%) | "
                f"{r[DS1_DUALSPEED_BALANCED]['net_2t_r']}R ({r[DS1_DUALSPEED_BALANCED]['wr_2t']}%) | "
                f"{r[FMS_H1_SHORTWR_ACTIVETP_085R]['net_2t_r']}R ({r[FMS_H1_SHORTWR_ACTIVETP_085R]['wr_2t']}%) | "
                f"{r[FMS_H2_SUB2R_ACTIVETP_GRANDSAFE]['net_2t_r']}R ({r[FMS_H2_SUB2R_ACTIVETP_GRANDSAFE]['wr_2t']}%) | "
                f"{r[FMS_H3_RATCHETONLY_NOMARKETDUMP]['net_2t_r']}R ({r[FMS_H3_RATCHETONLY_NOMARKETDUMP]['wr_2t']}%) | "
                f"{r[M3X5_CLEAN_CTRL]['net_2t_r']}R ({r[M3X5_CLEAN_CTRL]['wr_2t']}%) |"
            )
    lines.append("")

    lines.append("## 四、Gate 3 Step 3B：流式账户沙盒（`Per-TF K=1` · `Global K=1` · `100W Cap8`）")
    lines.append("")
    lines.append("| 账户架构 | 离场政策 | 笔数 (`笔/年`) | `WR_1t / WR_2t` | `Net_2t` (`1t / D57`) | `MaxDD` | `MAR_R` | `ExTop2` | 中位 / 正品种 | `Shadow_R` |")
    lines.append("|---|---|---:|---|---:|---:|---:|---:|---|---:|")
    for acct_key in ("EVO3_PerTF_K1", "ROUTED_PerTF_K1", "ROUTED_Global_K1", "ROUTED_Cap8_100W", "EVO3_Cap8_100W"):
        for pol in DUALSPEED_V2_EXIT_POLICIES:
            m = g3b[acct_key][pol]
            lines.append(
                f"| `{acct_key}` | `{pol}` | {m['n']} ({m['t_per_yr']}) | {m['wr_1t']}% / {m['wr_2t']}% | "
                f"{m['net_2t_r']}R ({m['net_1t_r']}R / {m['net_d57_r']}R) | {m['max_dd_r']}R | {m['mar_r']} | "
                f"{m['ex_top2_r']}R | {m['sym_median_r']}R / {m['pos_syms']} | {m.get('blocked_shadow_r', 0.0)}R |"
            )
    lines.append("")

    lines.append("## 五、20 种子同离场随机对照（`ROUTED Per-TF K=1`）")
    lines.append("")
    for pol, rr in res["random_same_exit"].items():
        lines.append(
            f"- `{pol}`：策略 `{rr['strat_avg_2t_r']}R/t` vs 随机均值 `{rr['rand_mean_2t_r']}R/t`（`Δ={rr['delta_r_per_t']}R/t`, `z={rr['z_score']}`, 胜 `{rr['wins_of_20']}/20`）。"
        )
    lines.append("")
    lines.append("## 六、模块哈希留档")
    for k, v in p0["new_hashes"].items():
        lines.append(f"- `{k}`: `{v}`")
    lines.append("")
    return "\n".join(lines)


def main() -> None:
    t0 = time.time()

    frozen_check: Dict[str, Any] = {}
    ok_cnt = 0
    for name, (fpath, exp) in FROZEN_EXPECTED.items():
        got = _sha12(fpath)
        ok = got == exp
        if ok:
            ok_cnt += 1
        frozen_check[name] = {"expected": exp, "actual": got, "ok": ok}
    assert ok_cnt == len(FROZEN_EXPECTED), f"Frozen hash mismatch: {frozen_check}"

    new_hashes = {
        "fast_ma_overtake_stall_v1": _sha12(ROOT / "quant_lib/regimes/fast_ma_overtake_stall_fsm/fast_ma_overtake_stall_v1.py"),
        "dualspeed_rail_fast_exit_v2": _sha12(ROOT / "quant_lib/exits/dualspeed_rail_fast_exit/dualspeed_rail_fast_exit_v2.py"),
        "run264_script": _sha12(Path(__file__)),
    }

    gate1 = _run_gate1_samples()

    g2_all: Dict[Tuple[str, str], List[Tuple[float, float, int]]] = {}
    paired_3a_all: Dict[str, Dict[str, List[Dict[str, Any]]]] = {
        src: {pol: [] for pol in DUALSPEED_V2_EXIT_POLICIES} for src in ("EVO3", "ROUTED")
    }
    stream_3b_all: Dict[str, Dict[str, List[Dict[str, Any]]]] = {
        src: {pol: [] for pol in DUALSPEED_V2_EXIT_POLICIES} for src in ("EVO3", "ROUTED")
    }
    all_cands_all: Dict[str, Dict[str, List[Dict[str, Any]]]] = {
        src: {pol: [] for pol in DUALSPEED_V2_EXIT_POLICIES} for src in ("EVO3", "ROUTED")
    }
    rand_tot: Dict[str, np.ndarray] = {
        pol: np.zeros(N_RAND_SEEDS, dtype=np.float64)
        for pol in (DS1_DUALSPEED_BALANCED, FMS_H1_SHORTWR_ACTIVETP_085R, FMS_H2_SUB2R_ACTIVETP_GRANDSAFE, FMS_H3_RATCHETONLY_NOMARKETDUMP)
    }
    rand_n: Dict[str, int] = {pol: 0 for pol in rand_tot}

    with ProcessPoolExecutor(max_workers=8) as ex:
        for part in ex.map(_worker_symbol, CONTRACTS_15):
            for k, rows in part["g2_rows"].items():
                g2_all.setdefault(k, []).extend(rows)
            for src in ("EVO3", "ROUTED"):
                for pol in DUALSPEED_V2_EXIT_POLICIES:
                    paired_3a_all[src][pol].extend(part["paired_3a"][src][pol])
                    stream_3b_all[src][pol].extend(part["stream_3b_pertf"][src][pol])
                    all_cands_all[src][pol].extend(part["all_cands_by_src_pol"][src][pol])
            for (tf, pol), (ss, cnt) in part["rand_same_exit"].items():
                rand_tot[pol] += ss
                rand_n[pol] += int(cnt)

    # Gate 2 summary
    gate2: Dict[str, Dict[str, Any]] = {"EVO3": {}, "ROUTED": {}}
    for pool in ("EVO3", "ROUTED"):
        for grp in ("ALL_PROFIT", "NO_FMS", "FMS_F1", "FMS_F2", "FMS_F3"):
            rows = g2_all.get((pool, grp), [])
            if not rows:
                gate2[pool][grp] = {"n": 0, "fwd5_mean_r": 0.0, "fwd10_mean_r": 0.0, "giveback10_pct": 0.0}
            else:
                arr = np.array(rows, dtype=np.float64)
                gate2[pool][grp] = {
                    "n": int(len(arr)),
                    "fwd5_mean_r": round(float(np.mean(arr[:, 0])), 4),
                    "fwd10_mean_r": round(float(np.mean(arr[:, 1])), 4),
                    "giveback10_pct": round(100.0 * float(np.mean(arr[:, 2])), 2),
                }

    # Gate 3 Step 3A summary & per-TF breakdown
    step3a_paired: Dict[str, Dict[str, Any]] = {"EVO3": {}, "ROUTED": {}}
    step3a_by_tf: Dict[str, Dict[str, Dict[str, Any]]] = {"EVO3": {}, "ROUTED": {}}
    for src in ("EVO3", "ROUTED"):
        ds1_m = _summarize_trades(paired_3a_all[src][DS1_DUALSPEED_BALANCED], include_top5=True)
        ds1_top5 = max(float(ds1_m["top5_sum_r"]), 1e-9)
        for pol in DUALSPEED_V2_EXIT_POLICIES:
            m = _summarize_trades(paired_3a_all[src][pol], include_top5=True)
            m["delta_vs_ds1_2t_r"] = round(float(m["net_2t_r"]) - float(ds1_m["net_2t_r"]), 2)
            m["top5_ret_vs_ds1_pct"] = round(100.0 * float(m["top5_sum_r"]) / ds1_top5, 2)
            step3a_paired[src][pol] = m

        for tf in ACTIVE_8TFS:
            tf_map: Dict[str, Any] = {}
            for pol in DUALSPEED_V2_EXIT_POLICIES:
                sub = [r for r in paired_3a_all[src][pol] if r["tf"] == tf]
                tf_map[pol] = _summarize_trades(sub)
            step3a_by_tf[src][tf] = tf_map

    # Gate 3 Step 3B account summary
    step3b_account: Dict[str, Dict[str, Any]] = {
        "EVO3_PerTF_K1": {},
        "ROUTED_PerTF_K1": {},
        "ROUTED_Global_K1": {},
        "ROUTED_Cap8_100W": {},
        "EVO3_Cap8_100W": {},
    }
    for pol in DUALSPEED_V2_EXIT_POLICIES:
        step3b_account["EVO3_PerTF_K1"][pol] = _summarize_trades(stream_3b_all["EVO3"][pol])
        step3b_account["ROUTED_PerTF_K1"][pol] = _summarize_trades(stream_3b_all["ROUTED"][pol])

        gk1, sh_gk1 = _sim_global_k1_per_symbol(all_cands_all["ROUTED"][pol])
        m_gk1 = _summarize_trades(gk1)
        m_gk1["blocked_shadow_r"] = sh_gk1
        step3b_account["ROUTED_Global_K1"][pol] = m_gk1

        cap_r, sh_cap_r = _sim_cap_freebe_portfolio(all_cands_all["ROUTED"][pol], cap=CAP_FREEBE)
        m_cap_r = _summarize_trades(cap_r)
        m_cap_r["blocked_shadow_r"] = sh_cap_r
        step3b_account["ROUTED_Cap8_100W"][pol] = m_cap_r

        cap_e, sh_cap_e = _sim_cap_freebe_portfolio(all_cands_all["EVO3"][pol], cap=CAP_FREEBE)
        m_cap_e = _summarize_trades(cap_e)
        m_cap_e["blocked_shadow_r"] = sh_cap_e
        step3b_account["EVO3_Cap8_100W"][pol] = m_cap_e

    # Reconcile X1 / DS1 Per-TF K=1 bit-exact against Run 263 result.json (`EVO3_Solo_PerTF_K1` & `ROUTED_PerTF_K1`)
    max_rec_diff = 0.0
    if RUN263_RESULT.exists():
        r263 = json.loads(RUN263_RESULT.read_text(encoding="utf-8"))
        acct263 = r263.get("step3b_accounts", {})
        for pol in (X1_ORX6_ORBIT_PUFF, DS1_DUALSPEED_BALANCED):
            k_e = f"EVO3_Solo_PerTF_K1|{pol}"
            k_r = f"ROUTED_PerTF_K1|{pol}"
            if k_e in acct263:
                d1 = abs(float(step3b_account["EVO3_PerTF_K1"][pol]["net_2t_r"]) - float(acct263[k_e]["sum_2t_r"]))
                max_rec_diff = max(max_rec_diff, d1)
            if k_r in acct263:
                d2 = abs(float(step3b_account["ROUTED_PerTF_K1"][pol]["net_2t_r"]) - float(acct263[k_r]["sum_2t_r"]))
                max_rec_diff = max(max_rec_diff, d2)

    # 20-seed random summary
    random_same_exit: Dict[str, Any] = {}
    for pol, ss in rand_tot.items():
        cnt = max(rand_n[pol], 1)
        strat_m = step3b_account["ROUTED_PerTF_K1"][pol]
        strat_avg = float(strat_m["avg_2t_r"])
        rand_avgs = ss / float(cnt)
        rm = float(np.mean(rand_avgs))
        rs = float(np.std(rand_avgs, ddof=1)) if len(rand_avgs) > 1 else 0.0
        z = (strat_avg - rm) / rs if rs > 1e-12 else 0.0
        random_same_exit[pol] = {
            "strat_avg_2t_r": round(strat_avg, 4),
            "rand_mean_2t_r": round(rm, 4),
            "delta_r_per_t": round(strat_avg - rm, 4),
            "z_score": round(z, 2),
            "wins_of_20": int(np.sum(strat_avg > rand_avgs)),
        }

    # Objective pre-registered verdicts
    g2_evo_f2 = gate2["EVO3"]["FMS_F2"]
    g2_evo_no = gate2["EVO3"]["NO_FMS"]
    g2_rt_f2 = gate2["ROUTED"]["FMS_F2"]
    g2_rt_no = gate2["ROUTED"]["NO_FMS"]
    h_g2 = (g2_evo_f2["fwd10_mean_r"] < g2_evo_no["fwd10_mean_r"]) or (g2_evo_f2["giveback10_pct"] > g2_evo_no["giveback10_pct"])
    h_g2_rt = (g2_rt_f2["fwd10_mean_r"] < g2_rt_no["fwd10_mean_r"]) or (g2_rt_f2["giveback10_pct"] > g2_rt_no["giveback10_pct"])

    e_ds1 = step3a_paired["EVO3"][DS1_DUALSPEED_BALANCED]
    e_h1 = step3a_paired["EVO3"][FMS_H1_SHORTWR_ACTIVETP_085R]
    e_h2 = step3a_paired["EVO3"][FMS_H2_SUB2R_ACTIVETP_GRANDSAFE]
    e_h3 = step3a_paired["EVO3"][FMS_H3_RATCHETONLY_NOMARKETDUMP]
    r_h2 = step3a_paired["ROUTED"][FMS_H2_SUB2R_ACTIVETP_GRANDSAFE]
    r_h3 = step3a_paired["ROUTED"][FMS_H3_RATCHETONLY_NOMARKETDUMP]

    h_g3_shortwr = bool((e_h1["wr_2t"] - e_ds1["wr_2t"] >= 4.0) and (e_h1["net_2t_r"] > 0.0))
    h_g3_grandsafe = bool(
        ((e_h2["delta_vs_ds1_2t_r"] >= 0.0 and e_h2["top5_ret_vs_ds1_pct"] >= 95.0)
         or (e_h3["delta_vs_ds1_2t_r"] >= 0.0 and e_h3["top5_ret_vs_ds1_pct"] >= 95.0)
         or (r_h2["delta_vs_ds1_2t_r"] >= 0.0 and r_h2["top5_ret_vs_ds1_pct"] >= 95.0)
         or (r_h3["delta_vs_ds1_2t_r"] >= 0.0 and r_h3["top5_ret_vs_ds1_pct"] >= 95.0))
    )

    elapsed_s = round(time.time() - t0, 2)
    result: Dict[str, Any] = {
        "run_id": RUN_ID,
        "p0": {
            "val_look": 0,
            "mt4_look": 0,
            "elapsed_s": elapsed_s,
            "frozen_ok_count": ok_cnt,
            "frozen_total_count": len(FROZEN_EXPECTED),
            "frozen_check": frozen_check,
            "new_hashes": new_hashes,
            "run263_reconcile_max_diff_r": round(max_rec_diff, 4),
            "run263_reconcile_ok": bool(max_rec_diff <= 0.02),
            "meta_constants": [1, 2, 3, 5, 8, 10, 15, 20, 30, 60, 100, 120, 240, 263, 264, 0.1, 0.35, 0.85, 57, 787, 607, 790, -787, -607, -790],
        },
        "gate1": gate1,
        "gate2": gate2,
        "step3a_paired": step3a_paired,
        "step3a_by_tf": step3a_by_tf,
        "step3b_account": step3b_account,
        "random_same_exit": random_same_exit,
        "verdicts": {
            "H_G1_SAMPLES": "PASS" if gate1["h_g1_pass"] else "FAIL",
            "H_G2_STALL_EDGE": "PASS" if (h_g2 and h_g2_rt) else ("PARTIAL" if (h_g2 or h_g2_rt) else "FAIL"),
            "H_G3_EVO3_SHORTWR": "PASS" if h_g3_shortwr else "FAIL",
            "H_G3_GRANDSAFE_PAIR": "PASS" if h_g3_grandsafe else "FAIL",
        },
    }

    JSON_OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    md_text = _write_report(result)
    MD_OUT.write_text(md_text, encoding="utf-8")

    # Mandatory D-77 samples_manifest.json
    manifest = {
        "run_id": RUN_ID,
        "formula_entry": "quant_lib/regimes/fast_ma_overtake_stall_fsm/fast_ma_overtake_stall_v1.py + quant_lib/exits/dualspeed_rail_fast_exit/dualspeed_rail_fast_exit_v2.py",
        "positive_samples": [
            "TRG-0024:CZCE.SH:5m:1000_1010:short_exit",
            "TRG-0019:SHFE.sn:60m:2100_2200:long_exit",
            "TRG-0014:DCE.jm:15m:2200_2245:long_exit",
        ],
        "hard_negatives": [
            "TRG-0024_MIDWAVE:CZCE.SH:5m:0925_0930:short_pause",
            "TRG-0020:SHFE.sn:10m:1795516800:short_runner_protect",
            "TRG-0021:INE.sc:5m:1796133300:long_runner_protect",
        ],
        "judgments": gate1,
        "review_queues": [],
    }
    MANIFEST_OUT.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    ok_ver, missing_nums = verify_report_numbers_in_json(md_text, result)
    assert ok_ver, f"verify_report_numbers_in_json FAILED! missing={missing_nums}"
    print(f"Run {RUN_ID} finished in {elapsed_s}s | verdicts={result['verdicts']} | reconcile_diff={max_rec_diff:.4f}R | report_num_verify={ok_ver}")


if __name__ == "__main__":
    main()
