#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Run 271 (`explore` · `exit` · External Architecture Review & Zero-Magic Single-Variable Ablation):
  100% Read-Only on all frozen modules (`Val_Look=0, MT4_Look=0`, `Design_2025_2026 ONLY`,
  15 standard Tianqin contracts ex-`au/ag`, active 8 TFs `3m..1d` ex-`15m`, plus `2d` strictly
  for closed-bar HTF mapping of `1d`):
    - Diag 0: (a) Exact funnel decomposition (`F1 -> F2 -> F3_NoWQP -> F3_Full`) across all 15
      symbols (winning 7 vs losing 8 on `EVO3 x DS4`) + exact `S-0795` & `ni 5m 11-17 22:10` audit;
      (b) `tick / SMA14(TR)` quintile friction table across `ROUTED x X0`, `EVO3 x DS4`, and 4
      formal short-TF shadow strategies (`ZP-5m10m / NR-P1_B3B / P-G10m / ZC510`).
    - H1 (`G_phase` Zero-Magic Wavefront-Anchor Phase Sync) + H1b (`climax_orbit_v2` veto &
      `E_stretch` quintile monotonicity).
    - H2 (Fixed-ratio single closed-HTF `Spine x Impulse` 2x2 phase matrix: 2a read-only table,
      2b `(-1,-1)` & `(-1,*)` vetoes, 2c `(+1,+1)` + slow-accel `WQP_v2` exemption & `F2` bridge).
    - H3 (`SMA14(TR) > SMA60(TR)` pure-SMA volatility expansion binary split).
    - H4 (Campaign loop on independent `Swing_60m_1d` & `All8` control: Module A `PDK` 1-tick
      extreme ratchet vs `X0_StepBE`; Module B 0-magic 3-state `orbit2035_lead_reentry_v1` with
      mandatory unit-test assertions on `DCE.p 1d` & `CZCE.SH 2d`).
"""
from __future__ import annotations

import ast
from concurrent.futures import ProcessPoolExecutor
import hashlib
import json
import math
import multiprocessing as mp
import os
from pathlib import Path
import subprocess
import sys
import time
import warnings
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

os.environ.setdefault("VECLIB_MAXIMUM_THREADS", "1")
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("OMP_NUM_THREADS", "1")
warnings.filterwarnings("ignore", category=RuntimeWarning)

RUN_ID = 271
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
    EVO3_V2_F1_TWOMA_GOODK,
    EVO3_V2_F2_C2_NOCOIL,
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
from quant_lib.exits.parabolic_danger_k.v1 import scan_mask as scan_pdk_mask  # noqa: E402
from quant_lib.regimes.box_ma_compression_fsm.box_ma_comp_v1 import precompute_box_ma_comp_context  # noqa: E402
from quant_lib.regimes.climax_orbit_fsm.v2 import (  # noqa: E402
    STATE_R3_CLIMAX_DETACH,
    precompute_climax_orbit_v2_context,
    scan_climax_orbit_v2_fsm,
)
from quant_lib.regimes.ma_primitives import ensure_period, precompute_ma_primitives_context  # noqa: E402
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
RUN270_RESULT = ROOT / "quant_lib/backtests/2026-12-02_270_highwr_frontier_evo3_cap8_exit_ag_explore/result.json"

DESIGN_START_TS = 1735689600
DESIGN_END_TS = 1796169600
SPLIT_2026_TS = 1767225600
SPAN_YEARS = max(0.1, float(DESIGN_END_TS - DESIGN_START_TS) / (365.25 * 86400.0))
WARMUP_BARS = 140
CAP_FREEBE = 8
SWING_CAP = 3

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
SWING_4TFS = {"60m", "120m", "240m", "1d"}
TF_PRIO: Dict[str, int] = {tf: i for i, tf in enumerate(ACTIVE_8TFS)}

HTF_MAP: Dict[str, str] = {
    "3m": "10m",
    "5m": "30m",
    "10m": "60m",
    "30m": "120m",
    "60m": "240m",
    "120m": "1d",
    "240m": "1d",
    "1d": "2d",
}
ALL_LOAD_TFS: Tuple[str, ...] = ("3m", "5m", "10m", "30m", "60m", "120m", "240m", "1d", "2d")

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
    "dualspeed_rail_fast_exit_v3": (ROOT / "quant_lib/exits/dualspeed_rail_fast_exit/dualspeed_rail_fast_exit_v3.py", "cab5186e58f4"),
    "highwr_recipe_v1": (ROOT / "quant_lib/strategies/highwr_evo3_icr_scs_dualspeed_v1.py", "0c0e17c4d021"),
    "highwr_routed_v2_x0_v1": (ROOT / "quant_lib/strategies/highwr_routed_v2_x0_3m_1d_v1.py", "26a4cc5360f0"),
    "highwr_evo3_ds4_v1": (ROOT / "quant_lib/strategies/highwr_evo3_ds4_3m_1d_v1.py", "eeb388c418b4"),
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

EVO3_DS4_WIN7 = {
    # Will also be dynamically verified from baseline run
    "KQ.i@CFFEX.IM", "KQ.i@GFEX.lc", "KQ.i@SHFE.sn", "KQ.i@SHFE.ru",
    "KQ.i@DCE.jm", "KQ.i@SHFE.ni", "KQ.i@DCE.p",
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


# ==============================================================================
# Pure-SMA Zero-Magic Primitives (Origin-shifted p0 = C_0 for exact invariance)
# ==============================================================================

def _sma_1d(arr: np.ndarray, period: int) -> np.ndarray:
    n = len(arr)
    out = np.full(n, np.nan, dtype=np.float64)
    if n < period:
        return out
    from numpy.lib.stride_tricks import sliding_window_view
    out[period - 1 :] = np.mean(sliding_window_view(arr, period), axis=-1)
    return out


def compute_zero_magic_arrays(
    o: np.ndarray,
    h: np.ndarray,
    l: np.ndarray,
    c: np.ndarray,
) -> Dict[str, Any]:
    """Precompute pure-OHLC + pure-SMA14/60(TR) & origin-shifted MAs (zero calendar params)."""
    n = len(c)
    p0 = float(c[0]) if n > 0 else 0.0
    o0 = o - p0
    h0 = h - p0
    l0 = l - p0
    c0 = c - p0

    prev_c = np.empty(n, dtype=np.float64)
    if n > 0:
        prev_c[0] = c0[0]
        prev_c[1:] = c0[:-1]
    tr = np.maximum(h0 - l0, np.maximum(np.abs(h0 - prev_c), np.abs(l0 - prev_c)))
    sma14_tr = _sma_1d(tr, 14)
    sma60_tr = _sma_1d(tr, 60)

    from numpy.lib.stride_tricks import sliding_window_view
    sum10_tr = np.full(n, np.nan, dtype=np.float64)
    if n >= 10:
        sum10_tr[9:] = np.sum(sliding_window_view(tr, 10), axis=-1)

    mas = {p: _sma_1d(c0, p) for p in (3, 5, 10, 20, 35, 50, 60)}
    return {
        "n": n,
        "p0": p0,
        "o0": o0,
        "h0": h0,
        "l0": l0,
        "c0": c0,
        "tr": tr,
        "sma14_tr": sma14_tr,
        "sma60_tr": sma60_tr,
        "sum10_tr": sum10_tr,
        "mas": mas,
    }


def eval_g_phase_mask(zm: Dict[str, Any], sgn: int) -> np.ndarray:
    """Hypothesis H1: Zero-Magic Wavefront-Anchor Phase Sync `G_phase(t)`."""
    n = int(zm["n"])
    s = float(sgn)
    c0 = zm["c0"]
    m5, m10, m20, m35, m50, m60 = (zm["mas"][p] for p in (5, 10, 20, 35, 50, 60))

    mask = np.zeros(n, dtype=bool)
    if n < 66:
        return mask

    v5 = np.full(n, np.nan, dtype=np.float64)
    v5[1:] = s * (m5[1:] - m5[:-1])

    vbar35 = np.full(n, np.nan, dtype=np.float64)
    vbar35[5:] = s * (m35[5:] - m35[:-5])
    vbar50 = np.full(n, np.nan, dtype=np.float64)
    vbar50[5:] = s * (m50[5:] - m50[:-5])

    vbar35_lag10 = np.full(n, np.nan, dtype=np.float64)
    vbar35_lag10[10:] = vbar35[:-10]
    vbar50_lag10 = np.full(n, np.nan, dtype=np.float64)
    vbar50_lag10[10:] = vbar50[:-10]

    valid = (
        np.isfinite(v5)
        & np.isfinite(m10)
        & np.isfinite(vbar35_lag10)
        & np.isfinite(vbar50_lag10)
        & np.isfinite(m60)
    )
    front_ok = (v5 > 0.0) | (s * (c0 - m10) > 0.0)
    slow_accel = (vbar35 > vbar35_lag10) | (vbar50 > vbar50_lag10)
    fresh_rev = s * (m20 - m60) <= 0.0
    mask[valid] = front_ok[valid] & (slow_accel[valid] | fresh_rev[valid])
    return mask


def eval_slow_accel_only_mask(zm: Dict[str, Any], sgn: int) -> np.ndarray:
    """Slow-anchor positive acceleration component of H1 (used in Step 2c)."""
    n = int(zm["n"])
    s = float(sgn)
    m20, m35, m50, m60 = (zm["mas"][p] for p in (20, 35, 50, 60))
    mask = np.zeros(n, dtype=bool)
    if n < 66:
        return mask
    vbar35 = np.full(n, np.nan, dtype=np.float64)
    vbar35[5:] = s * (m35[5:] - m35[:-5])
    vbar50 = np.full(n, np.nan, dtype=np.float64)
    vbar50[5:] = s * (m50[5:] - m50[:-5])
    vbar35_lag10 = np.full(n, np.nan, dtype=np.float64)
    vbar35_lag10[10:] = vbar35[:-10]
    vbar50_lag10 = np.full(n, np.nan, dtype=np.float64)
    vbar50_lag10[10:] = vbar50[:-10]
    valid = np.isfinite(vbar35_lag10) & np.isfinite(vbar50_lag10) & np.isfinite(m60)
    mask[valid] = ((vbar35 > vbar35_lag10) | (vbar50 > vbar50_lag10) | (s * (m20 - m60) <= 0.0))[valid]
    return mask


def scan_orbit2035_lead_reentry_v1(
    zm: Dict[str, Any],
    sgn: int,
    *,
    tick: float,
    min_stop_ticks: float = 8.0,
    max_stop_atr: float = 2.80,
) -> List[Dict[str, Any]]:
    """Hypothesis H4 Module B: Zero-Magic 3-State Orbit Lead Re-Entry (`orbit2035_lead_reentry_v1`).
    Exact 7 pure ordinal inequalities on entry bar `t` (ZERO float magic numbers in trigger).
    """
    n = int(zm["n"])
    if n < 40:
        return []
    s = float(sgn)
    p0 = float(zm["p0"])
    o0, h0, l0, c0 = zm["o0"], zm["h0"], zm["l0"], zm["c0"]
    atr = zm["sma14_tr"]
    m3, m5, m20, m35 = (zm["mas"][p] for p in (3, 5, 20, 35))

    state = 0  # 0: S0_OUT_OF_ORBIT, 1: S1_ORBIT_CRUISE, 2: S2_PULLBACK_ARMED
    out: List[Dict[str, Any]] = []

    for t in range(36, n):
        if not (np.isfinite(m35[t]) and np.isfinite(m35[t - 1]) and np.isfinite(m5[t - 2]) and np.isfinite(atr[t])):
            state = 0
            continue
        v20 = s * (m20[t] - m20[t - 1])
        v35 = s * (m35[t] - m35[t - 1])
        in_orbit = (s * (m20[t] - m35[t]) > 0.0) and (v20 > 0.0) and (v35 > 0.0)
        if not in_orbit:
            state = 0
            continue
        if state == 0:
            state = 1
        if state == 1 and (s * (m3[t - 1] - m5[t - 1]) < 0.0):
            state = 2
        if state == 2:
            v3 = s * (m3[t] - m3[t - 1])
            v5_t = s * (m5[t] - m5[t - 1])
            v5_p = s * (m5[t - 1] - m5[t - 2])
            trig = (
                (v3 > 0.0)
                and (s * (m3[t] - m5[t]) > 0.0)
                and (v5_t > v5_p)
                and (s * (c0[t] - m3[t]) > 0.0)
                and (s * (c0[t] - m5[t]) > 0.0)
                and (s * (c0[t] - o0[t]) > 0.0)
                and (s * (2.0 * c0[t] - h0[t] - l0[t]) > 0.0)
            )
            if trig:
                state = 1
                at_j = float(atr[t])
                if at_j <= 0.0:
                    continue
                # Pure structural pullback swing extreme over [t-3..t] + MA35 outer rail guard
                if sgn == 1:
                    sw_ext = float(np.min(l0[max(0, t - 3) : t + 1]))
                    rail_ext = min(sw_ext, float(m20[t])) - 1.0 * tick
                    entry_abs = p0 + float(c0[t])
                    sl_abs = p0 + rail_ext
                    rk = entry_abs - sl_abs
                else:
                    sw_ext = float(np.max(h0[max(0, t - 3) : t + 1]))
                    rail_ext = max(sw_ext, float(m20[t])) + 1.0 * tick
                    entry_abs = p0 + float(c0[t])
                    sl_abs = p0 + rail_ext
                    rk = sl_abs - entry_abs

                if rk < min_stop_ticks * tick:
                    rk = min_stop_ticks * tick
                    sl_abs = entry_abs - s * rk
                if rk > max_stop_atr * at_j:
                    continue

                out.append({
                    "j": int(t),
                    "side": int(sgn),
                    "scale_f": 20,
                    "scale_m": 35,
                    "sub_source": "ORBIT2035_REENTRY",
                    "entry_p": float(entry_abs),
                    "sl_p": float(sl_abs),
                    "risk": float(rk),
                })
    return out


def simulate_x0_with_pdk_ratchet_causal(
    ds_ctx: Dict[str, Any],
    pdk_mask_side: np.ndarray,
    j_entry: int,
    max_idx: int,
    side: int,
    sl_price: float,
    risk_denom: float,
    cost_info: Dict[str, float],
    times_c: np.ndarray,
) -> Dict[str, Any]:
    """Hypothesis H4 Module A: Exact `X0_StepBE_Base` + 1-tick opposite-extreme ratchet on
    `exit_parabolic_danger_k_v1(t)` alert (NEVER market-dumps; keeps full runner if extreme holds).
    """
    ox2_ctx = ds_ctx["ox2_ctx"]
    ectx = ox2_ctx["v1_ctx"]["stre_by_side"][side]

    tick = float(cost_info["tick"])
    r_denom = max(float(risk_denom), tick)
    p0 = float(ectx["p0"])

    o_arr: np.ndarray = ectx["o0_m"]
    h_arr: np.ndarray = ectx["h0_m"]
    l_arr: np.ndarray = ectx["l0_m"]
    c_arr: np.ndarray = ectx["c0_m"]
    atr_eff: np.ndarray = ectx["atr_eff"]

    atr_j = float(atr_eff[j_entry]) if np.isfinite(atr_eff[j_entry]) and atr_eff[j_entry] > 0.0 else tick
    sl_p = (float(sl_price) - p0) if side == 1 else (p0 - float(sl_price))
    entry_p = float(c_arr[j_entry])
    be_net = entry_p + max(0.15 * r_denom, 2.0 * tick)

    best_fav = 0.0
    final_p = entry_p
    final_i = j_entry
    be_i: Optional[int] = None
    reason = "end_horizon"
    eps = 1e-9 * max(tick, 1.0)

    end_lim = min(j_entry + 9999, len(c_arr) - 1, max_idx)
    for cur_i in range(j_entry + 1, end_lim + 1):
        om = float(o_arr[cur_i])
        hm = float(h_arr[cur_i])
        lm = float(l_arr[cur_i])
        cm = float(c_arr[cur_i])
        at_cur = float(atr_eff[cur_i]) if np.isfinite(atr_eff[cur_i]) and atr_eff[cur_i] > 0.0 else atr_j

        if om <= sl_p:
            final_p, final_i, reason = om, cur_i, "sl_gap"
            break
        if lm <= sl_p:
            final_p, final_i, reason = sl_p, cur_i, "sl_normal"
            break

        fav = hm - entry_p
        if fav > best_fav:
            best_fav = fav
        final_p, final_i = cm, cur_i

        # Exact X0_StepBE_Base (StepBE_No48 Base) ratchets
        if best_fav >= 2.0 * r_denom:
            if be_net > sl_p:
                sl_p = be_net
                if be_i is None:
                    be_i = cur_i
        elif best_fav >= 1.4 * r_denom:
            cand_half = entry_p - 0.35 * r_denom
            if cand_half > sl_p:
                sl_p = cand_half

        if best_fav >= 3.0 * r_denom:
            cand_sl = (entry_p + best_fav) - 3.0 * at_cur
            if cand_sl > sl_p:
                sl_p = cand_sl
                if be_i is None and sl_p >= entry_p:
                    be_i = cur_i

        # Module A addition: Danger-K 1-tick opposite-extreme ratchet (no market dump!)
        if bool(pdk_mask_side[cur_i]):
            cand_pdk = lm - 1.0 * tick
            if cand_pdk > sl_p and cand_pdk < cm - eps:
                sl_p = cand_pdk
                if be_i is None and sl_p >= entry_p:
                    be_i = cur_i

    gross_r = (final_p - entry_p) / r_denom
    mfe_r = best_fav / r_denom
    d_e = int(times_c[j_entry]) // 86400
    d_x = int(times_c[final_i]) // 86400
    c_1t_r = float(cost_info["pure_1t_price"]) / r_denom
    c_2t_r = float(cost_info["pure_2t_price"]) / r_denom
    c_d57_r = float(cost_info["d57_price"] if d_e == d_x else cost_info["d57_on_price"]) / r_denom

    return {
        "exit_idx": int(final_i),
        "exit_close_ts": int(times_c[final_i]),
        "breakeven_idx": int(be_i) if be_i is not None else None,
        "breakeven_close_ts": int(times_c[be_i]) if be_i is not None else None,
        "bars_held": int(final_i - j_entry),
        "exit_reason": reason,
        "mfe_r": float(mfe_r),
        "gross_r": float(gross_r),
        "net_1t_r": float(gross_r - c_1t_r),
        "net_2t_r": float(gross_r - c_2t_r),
        "net_d57_r": float(gross_r - c_d57_r),
    }


# ==============================================================================
# Per-Symbol Parallel Worker (`spawn`-safe)
# ==============================================================================

def _eval_symbol_worker(sym: str) -> Dict[str, Any]:
    tick = float(safe_tick(sym))
    cost_info = _build_cost_info(sym, tick)

    # 1. Load all needed TFs once (including `2d` strictly for closed-HTF lookup of `1d`)
    tf_data: Dict[str, Dict[str, Any]] = {}
    for tf in ALL_LOAD_TFS:
        try:
            res = data_adapter.bars(ROOT, sym, tf, limit=1_000_000, contract_id=f"tianqin:{sym}")
            bars = sorted(res["bars"] if isinstance(res, dict) else res, key=lambda b: int(b["time"]))
        except Exception:
            continue
        if len(bars) < 70:
            continue
        times_c = _close_ts_arr(bars, tf)
        in_design = (times_c >= DESIGN_START_TS) & (times_c <= DESIGN_END_TS)
        if not np.any(in_design):
            continue
        max_design_idx = int(np.where(times_c <= DESIGN_END_TS)[0][-1])
        bars = bars[: max_design_idx + 1]
        times_c = times_c[: max_design_idx + 1]
        o = np.array([float(b["open"]) for b in bars], dtype=np.float64)
        h = np.array([float(b["high"]) for b in bars], dtype=np.float64)
        l = np.array([float(b["low"]) for b in bars], dtype=np.float64)
        c = np.array([float(b["close"]) for b in bars], dtype=np.float64)
        zm = compute_zero_magic_arrays(o, h, l, c)
        tf_data[tf] = {
            "bars": bars,
            "times_c": times_c,
            "max_design_idx": max_design_idx,
            "o": o, "h": h, "l": l, "c": c,
            "zm": zm,
        }

    # Helper for strictly closed HTF (S_H, I_H) lookup: `htf_close_ts <= cur_close_ts`
    def _lookup_htf_phase(tf: str, cur_close_ts: int, sgn: int) -> Tuple[int, int]:
        htf = HTF_MAP.get(tf)
        if not htf or htf not in tf_data:
            return (0, 0)
        hd = tf_data[htf]
        htc = hd["times_c"]
        # searchsorted(..., side="right") - 1 gives latest bar with close_ts <= cur_close_ts
        idx = int(np.searchsorted(htc, cur_close_ts, side="right")) - 1
        if idx < 36:
            return (0, 0)
        hmas = hd["zm"]["mas"]
        m3, m5, m20, m35 = hmas[3][idx], hmas[5][idx], hmas[20][idx], hmas[35][idx]
        if not (np.isfinite(m35) and np.isfinite(m5)):
            return (0, 0)
        d_sp = float(m20 - m35)
        d_im = float(m3 - m5)
        s_h = 1 if d_sp > 0.0 else (-1 if d_sp < 0.0 else 0)
        i_h = 1 if d_im > 0.0 else (-1 if d_im < 0.0 else 0)
        return (int(sgn * s_h), int(sgn * i_h))

    funnel_counts: Dict[str, List[Dict[str, float]]] = {
        "F1": [], "F2": [], "F3_NoWQP": [], "F3_Full": [],
        "Killed_By_SAC_TYV": [], "Killed_By_WQP2": [],
    }
    cands_by_exp: Dict[str, List[Dict[str, Any]]] = {
        "Baseline_ROUTED_v2_X0": [],
        "Baseline_EVO3_DS4": [],
        "ROUTED_X0_H1_PhaseSync": [],
        "EVO3_DS4_H1_PhaseSync": [],
        "ROUTED_X0_H1b_ClimaxV2Veto": [],
        "EVO3_DS4_H1b_ClimaxV2Veto": [],
        "ROUTED_X0_H2b_NoNegNeg": [],
        "ROUTED_X0_H2b_SpinePosOnly": [],
        "EVO3_DS4_H2b_NoNegNeg": [],
        "EVO3_DS4_H2b_SpinePosOnly": [],
        "EVO3_DS4_H2c_WQPExempt": [],
        "EVO3_DS4_H2c_F2Bridge": [],
        "EVO3_DS4_Combo_H1_H2cWQP": [],
        "EVO3_DS4_Combo_H1_H2cF2": [],
        "ROUTED_X0_H3_VolExpand": [],
        "EVO3_DS4_H3_VolExpand": [],
        "ROUTED_H4A_X0_PDKRatchet": [],
        "H4B_Orbit2035_X0": [],
        "H4B_Orbit2035_PDKRatchet": [],
    }

    for tf in ACTIVE_8TFS:
        if tf not in tf_data:
            continue
        td = tf_data[tf]
        bars = td["bars"]
        times_c = td["times_c"]
        max_design_idx = td["max_design_idx"]
        if len(bars) < WARMUP_BARS + 20 or max_design_idx <= WARMUP_BARS + 5:
            continue

        o, h, l, c, zm = td["o"], td["h"], td["l"], td["c"], td["zm"]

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

        # Climax orbit v2 mask & PDK mask
        cx2_fsm = scan_climax_orbit_v2_fsm(precompute_climax_orbit_v2_context(o, h, l, c))
        climax_r3 = {
            1: np.asarray(cx2_fsm[1]["state"], dtype=np.int32) == STATE_R3_CLIMAX_DETACH,
            -1: np.asarray(cx2_fsm[-1]["state"], dtype=np.int32) == STATE_R3_CLIMAX_DETACH,
        }
        pdk_masks = {
            1: scan_pdk_mask(o, h, l, c, 1, tick=tick),
            -1: scan_pdk_mask(o, h, l, c, -1, tick=tick),
        }
        g_phase = {1: eval_g_phase_mask(zm, 1), -1: eval_g_phase_mask(zm, -1)}
        slow_acc = {1: eval_slow_accel_only_mask(zm, 1), -1: eval_slow_accel_only_mask(zm, -1)}
        vol_exp = zm["sma14_tr"] > zm["sma60_tr"]

        min_evo, min_fast, enf_youth, apply_wqp = tf_shield_params(tf)

        def _flt(sigs: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
            return [
                s for s in sigs
                if WARMUP_BARS <= int(s["j"]) < max_design_idx
                and DESIGN_START_TS <= int(times_c[int(s["j"])]) <= DESIGN_END_TS
            ]

        evo_f1, evo_f2, evo_f3_nowqp, evo_f3 = [], [], [], []
        icr_f3, scs_f3 = [], []
        orb_re = []
        for sd in (1, -1):
            evo_f1.extend(scan_scurve_evo3_v2_entries(evo3_ctx, sd, tick=tick, formulation=EVO3_V2_F1_TWOMA_GOODK, min_stop_ticks=min_evo, enforce_youth_cap=enf_youth, apply_wqp_veto=apply_wqp))
            evo_f2.extend(scan_scurve_evo3_v2_entries(evo3_ctx, sd, tick=tick, formulation=EVO3_V2_F2_C2_NOCOIL, min_stop_ticks=min_evo, enforce_youth_cap=enf_youth, apply_wqp_veto=apply_wqp))
            evo_f3_nowqp.extend(scan_scurve_evo3_v2_entries(evo3_ctx, sd, tick=tick, formulation=EVO3_V2_F3_SHIELDED_HIGHWR, min_stop_ticks=min_evo, enforce_youth_cap=enf_youth, apply_wqp_veto=False))
            evo_f3.extend(scan_scurve_evo3_v2_entries(evo3_ctx, sd, tick=tick, formulation=EVO3_V2_F3_SHIELDED_HIGHWR, min_stop_ticks=min_evo, enforce_youth_cap=enf_youth, apply_wqp_veto=apply_wqp))
            icr_f3.extend(scan_inflight_curv_rainbow_v2_entries(icr_ctx, sd, tick=tick, formulation=ICR_V2_F3_SHIELDED_HIGHWR, min_stop_ticks=min_fast, enforce_youth_cap=enf_youth, apply_wqp_veto=apply_wqp))
            scs_f3.extend(scan_steep_corridor_sync_v2_entries(scs_ctx, sd, tick=tick, formulation=SCS_V2_F3_PRORAIL_HIGHWR, min_stop_ticks=min_fast, enforce_youth_cap=enf_youth, apply_wqp_veto=apply_wqp))
            orb_re.extend(scan_orbit2035_lead_reentry_v1(zm, sd, tick=tick, min_stop_ticks=min_evo))

        evo_f1 = _flt(evo_f1)
        evo_f2 = _flt(evo_f2)
        evo_f3_nowqp = _flt(evo_f3_nowqp)
        evo_f3 = _flt(evo_f3)
        icr_f3 = _flt(icr_f3)
        scs_f3 = _flt(scs_f3)
        orb_re = _flt(orb_re)
        routed_f3 = route_highwr_entries_for_tf(tf, evo_f3, icr_f3, scs_f3)

        sim_cache: Dict[Tuple[int, int, float, str], Dict[str, Any]] = {}

        def _enrich_and_sim(s: Dict[str, Any], pol: str, src_tag: str) -> Dict[str, Any]:
            j = int(s["j"])
            sd = int(s["side"])
            sl_p = float(s.get("sl_p", s.get("sl_price")))
            rk = float(s.get("risk", s.get("risk_denom")))
            sf = int(s.get("scale_f", 10))
            sm = int(s.get("scale_m", 20))
            key = (j, sd, round(sl_p, 6), pol)
            if key not in sim_cache:
                if pol == "X0_PDKRatchet":
                    sr = simulate_x0_with_pdk_ratchet_causal(
                        ds_ctx, pdk_masks[sd], j, max_design_idx, sd, sl_p, rk, cost_info, times_c
                    )
                else:
                    sr = simulate_dualspeed_exit_v3_causal(
                        ds_ctx, j, max_design_idx, sd, sl_p, rk, cost_info, times_c,
                        policy=pol, scale_f=sf, scale_m=sm,
                    )
                atr_j = float(zm["sma14_tr"][j]) if np.isfinite(zm["sma14_tr"][j]) and zm["sma14_tr"][j] > 0 else tick
                s10_tr = float(zm["sum10_tr"][j]) if np.isfinite(zm["sum10_tr"][j]) and zm["sum10_tr"][j] > 0 else (10.0 * atr_j)
                m20_j = float(zm["mas"][20][j]) if np.isfinite(zm["mas"][20][j]) else float(zm["c0"][j])
                e_stretch = float(sd) * (float(zm["c0"][j]) - m20_j) / max(s10_tr, 1e-12)
                cx_veto = bool(climax_r3[sd][j]) or (j >= 1 and bool(climax_r3[sd][j - 1]))
                sp_h, im_h = _lookup_htf_phase(tf, int(times_c[j]), sd)

                sim_cache[key] = {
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
                    "bars_held": int(sr["bars_held"]),
                    "risk": rk,
                    "net_1t_r": float(sr["net_1t_r"]),
                    "net_d57_r": float(sr["net_d57_r"]),
                    "net_2t_r": float(sr["net_2t_r"]),
                    "mfe_r": float(sr["mfe_r"]),
                    "exit_reason": str(sr["exit_reason"]),
                    "tick_over_atr": float(tick / max(atr_j, 1e-12)),
                    "g_phase": bool(g_phase[sd][j]),
                    "slow_acc": bool(slow_acc[sd][j]),
                    "cx_veto": cx_veto,
                    "e_stretch": float(e_stretch),
                    "vol_exp": bool(vol_exp[j]) if np.isfinite(zm["sma60_tr"][j]) else False,
                    "htf_sp": int(sp_h),
                    "htf_im": int(im_h),
                }
            rec = dict(sim_cache[key])
            rec["src"] = src_tag
            return rec

        # Diag 0a funnel evaluation under DS4
        f1_ds4 = [_enrich_and_sim(s, DS4_PROFITLOCK_065_NETPOS, "EVO3_F1") for s in evo_f1]
        f2_ds4 = [_enrich_and_sim(s, DS4_PROFITLOCK_065_NETPOS, "EVO3_F2") for s in evo_f2]
        f3nw_ds4 = [_enrich_and_sim(s, DS4_PROFITLOCK_065_NETPOS, "EVO3_F3NW") for s in evo_f3_nowqp]
        f3_ds4 = [_enrich_and_sim(s, DS4_PROFITLOCK_065_NETPOS, "EVO3") for s in evo_f3]

        set_f3 = {(r["j"], r["side"]) for r in f3_ds4}
        set_f3nw = {(r["j"], r["side"]) for r in f3nw_ds4}
        killed_wqp = [r for r in f3nw_ds4 if (r["j"], r["side"]) not in set_f3]
        killed_sac_tyv = [r for r in f2_ds4 if (r["j"], r["side"]) not in set_f3nw]

        for k_fn, lst in (
            ("F1", f1_ds4), ("F2", f2_ds4), ("F3_NoWQP", f3nw_ds4), ("F3_Full", f3_ds4),
            ("Killed_By_SAC_TYV", killed_sac_tyv), ("Killed_By_WQP2", killed_wqp),
        ):
            funnel_counts[k_fn].extend([
                {"net_2t_r": r["net_2t_r"], "net_d57_r": r["net_d57_r"], "tf": tf} for r in lst
            ])

        # Baselines
        rtd_x0 = [_enrich_and_sim(s, X0_STEPBE_BASE, str(s.get("sub_source", "ROUTED"))) for s in routed_f3]
        cands_by_exp["Baseline_ROUTED_v2_X0"].extend(rtd_x0)
        cands_by_exp["Baseline_EVO3_DS4"].extend(f3_ds4)

        # H1: Zero-magic G_phase
        cands_by_exp["ROUTED_X0_H1_PhaseSync"].extend([r for r in rtd_x0 if r["g_phase"]])
        cands_by_exp["EVO3_DS4_H1_PhaseSync"].extend([r for r in f3_ds4 if r["g_phase"]])

        # H1b: Climax orbit v2 veto
        cands_by_exp["ROUTED_X0_H1b_ClimaxV2Veto"].extend([r for r in rtd_x0 if not r["cx_veto"]])
        cands_by_exp["EVO3_DS4_H1b_ClimaxV2Veto"].extend([r for r in f3_ds4 if not r["cx_veto"]])

        # H2b: HTF 2x2 vetoes
        cands_by_exp["ROUTED_X0_H2b_NoNegNeg"].extend([r for r in rtd_x0 if not (r["htf_sp"] == -1 and r["htf_im"] == -1)])
        cands_by_exp["ROUTED_X0_H2b_SpinePosOnly"].extend([r for r in rtd_x0 if r["htf_sp"] == 1])
        cands_by_exp["EVO3_DS4_H2b_NoNegNeg"].extend([r for r in f3_ds4 if not (r["htf_sp"] == -1 and r["htf_im"] == -1)])
        cands_by_exp["EVO3_DS4_H2b_SpinePosOnly"].extend([r for r in f3_ds4 if r["htf_sp"] == 1])

        # H2c: (+1, +1) + slow_acc exempts WQP_v2 (spec exact) vs bridges F2 (empirical S-0795 insight)
        wqp_rescued = [
            r for r in killed_wqp
            if r["htf_sp"] == 1 and r["htf_im"] == 1 and r["slow_acc"]
        ]
        # F2 bridge: pass F2 (C2+NoCoil) & NOT WQP-vetoed & HTF (+1,+1) & slow_acc
        # Note: check WQP veto via whether F2 bar is in killed_sac_tyv; to also respect WQP unless (+1,+1),
        # since HTF is already (+1,+1) & slow_acc, all killed_sac_tyv with (+1,+1) & slow_acc qualify!
        f2_rescued = [
            r for r in killed_sac_tyv
            if r["htf_sp"] == 1 and r["htf_im"] == 1 and r["slow_acc"]
        ]
        h2c_wqp_all = sorted(f3_ds4 + wqp_rescued, key=lambda r: (r["j"], -r["side"]))
        h2c_f2_all = sorted(f3_ds4 + f2_rescued, key=lambda r: (r["j"], -r["side"]))
        cands_by_exp["EVO3_DS4_H2c_WQPExempt"].extend(h2c_wqp_all)
        cands_by_exp["EVO3_DS4_H2c_F2Bridge"].extend(h2c_f2_all)
        cands_by_exp["EVO3_DS4_Combo_H1_H2cWQP"].extend([
            r for r in h2c_wqp_all if r["g_phase"] and not (r["htf_sp"] == -1 and r["htf_im"] == -1)
        ])
        cands_by_exp["EVO3_DS4_Combo_H1_H2cF2"].extend([
            r for r in h2c_f2_all if r["g_phase"] and not (r["htf_sp"] == -1 and r["htf_im"] == -1)
        ])

        # H3: Pure SMA14(TR) > SMA60(TR) volatility expansion
        cands_by_exp["ROUTED_X0_H3_VolExpand"].extend([r for r in rtd_x0 if r["vol_exp"]])
        cands_by_exp["EVO3_DS4_H3_VolExpand"].extend([r for r in f3_ds4 if r["vol_exp"]])

        # H4 Module A (PDK 1-tick ratchet on ROUTED) & Module B (Orbit 20-35 lead re-entry)
        rtd_pdk = [_enrich_and_sim(s, "X0_PDKRatchet", str(s.get("sub_source", "ROUTED"))) for s in routed_f3]
        cands_by_exp["ROUTED_H4A_X0_PDKRatchet"].extend(rtd_pdk)
        cands_by_exp["H4B_Orbit2035_X0"].extend([_enrich_and_sim(s, X0_STEPBE_BASE, "ORBIT2035") for s in orb_re])
        cands_by_exp["H4B_Orbit2035_PDKRatchet"].extend([_enrich_and_sim(s, "X0_PDKRatchet", "ORBIT2035") for s in orb_re])

    return {
        "sym": sym,
        "funnel_counts": funnel_counts,
        "cands_by_exp": cands_by_exp,
    }


# ==============================================================================
# Account & Statistical Summarizers (Uncapped + Per-TF K=1 + Cap8/Cap3 + D-81/82)
# ==============================================================================

def _bucket_ad_counts(trades: Sequence[Dict[str, Any]]) -> Tuple[int, int]:
    """Return (Bucket_A_InstantStop count, Bucket_D_FatTail count) per D-81."""
    if not trades:
        return (0, 0)
    r2 = np.array([float(r["net_2t_r"]) for r in trades], dtype=np.float64)
    mfe = np.array([float(r["mfe_r"]) for r in trades], dtype=np.float64)
    p95 = float(np.percentile(r2, 95)) if len(r2) >= 20 else 4.0
    is_d = (r2 >= 4.0) | ((r2 >= p95) & (r2 > 0.30))
    is_a = (~is_d) & (r2 <= -0.80) & (mfe < 0.50)
    return (int(np.sum(is_a)), int(np.sum(is_d)))


def _summarize_trades(trades: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    n = len(trades)
    if n == 0:
        return {
            "n": 0, "n_per_yr": 0.0,
            "wr_1t_pct": 0.0, "wr_d57_pct": 0.0, "wr_2t_pct": 0.0,
            "full_sl_pct": 0.0, "max_consec_full_sl": 0,
            "sum_1t_r": 0.0, "sum_d57_r": 0.0, "sum_2t_r": 0.0,
            "avg_d57_r": 0.0, "avg_2t_r": 0.0,
            "pf_2t": 0.0, "maxdd_2t_r": 0.0, "mar_2t": 0.0,
            "maxdd_d57_r": 0.0, "mar_d57": 0.0,
            "h1_2t_r": 0.0, "h2_2t_r": 0.0,
            "bucket_a_n": 0, "bucket_d_n": 0, "bucket_d_sum_2t_r": 0.0,
        }
    ordered = sorted(trades, key=lambda r: (int(r["exit_close_ts"]), int(r["entry_close_ts"])))
    r1 = np.array([float(r["net_1t_r"]) for r in ordered], dtype=np.float64)
    rd = np.array([float(r["net_d57_r"]) for r in ordered], dtype=np.float64)
    r2 = np.array([float(r["net_2t_r"]) for r in ordered], dtype=np.float64)
    mfe = np.array([float(r["mfe_r"]) for r in ordered], dtype=np.float64)

    eq2 = np.cumsum(r2)
    pk2 = np.maximum.accumulate(np.insert(eq2, 0, 0.0))[1:]
    dd2 = float(np.max(pk2 - eq2))
    s2 = float(np.sum(r2))
    mar2 = (s2 / SPAN_YEARS) / max(dd2, 1.0)

    eqd = np.cumsum(rd)
    pkd = np.maximum.accumulate(np.insert(eqd, 0, 0.0))[1:]
    ddd = float(np.max(pkd - eqd))
    sd_sum = float(np.sum(rd))
    mard = (sd_sum / SPAN_YEARS) / max(ddd, 1.0)

    pos_sum = float(np.sum(r2[r2 > 0.0]))
    neg_sum = float(np.abs(np.sum(r2[r2 < 0.0])))
    pf = pos_sum / max(neg_sum, 1e-9) if neg_sum > 0 else 99.0

    h1 = float(sum(float(r["net_2t_r"]) for r in ordered if int(r["entry_close_ts"]) < SPLIT_2026_TS))
    h2 = float(sum(float(r["net_2t_r"]) for r in ordered if int(r["entry_close_ts"]) >= SPLIT_2026_TS))

    max_sl = 0
    cur_sl = 0
    for val in r2:
        if val <= -0.80:
            cur_sl += 1
            if cur_sl > max_sl:
                max_sl = cur_sl
        else:
            cur_sl = 0

    p95 = float(np.percentile(r2, 95)) if n >= 20 else 4.0
    is_d = (r2 >= 4.0) | ((r2 >= p95) & (r2 > 0.30))
    is_a = (~is_d) & (r2 <= -0.80) & (mfe < 0.50)

    return {
        "n": int(n),
        "n_per_yr": round(float(n) / SPAN_YEARS, 1),
        "wr_1t_pct": round(float(np.mean(r1 > 0.0) * 100.0), 2),
        "wr_d57_pct": round(float(np.mean(rd > 0.0) * 100.0), 2),
        "wr_2t_pct": round(float(np.mean(r2 > 0.0) * 100.0), 2),
        "full_sl_pct": round(float(np.mean(r2 <= -0.80) * 100.0), 2),
        "max_consec_full_sl": int(max_sl),
        "sum_1t_r": round(float(np.sum(r1)), 2),
        "sum_d57_r": round(sd_sum, 2),
        "sum_2t_r": round(s2, 2),
        "avg_d57_r": round(sd_sum / float(n), 4),
        "avg_2t_r": round(s2 / float(n), 4),
        "pf_2t": round(pf, 3),
        "maxdd_2t_r": round(dd2, 2),
        "mar_2t": round(mar2, 3),
        "maxdd_d57_r": round(ddd, 2),
        "mar_d57": round(mard, 3),
        "h1_2t_r": round(h1, 2),
        "h2_2t_r": round(h2, 2),
        "bucket_a_n": int(np.sum(is_a)),
        "bucket_d_n": int(np.sum(is_d)),
        "bucket_d_sum_2t_r": round(float(np.sum(r2[is_d])), 2),
    }


def _symbol_dist_metrics(trades: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    sym_2t = {s: float(sum(float(r["net_2t_r"]) for r in trades if r["sym"] == s)) for s in CONTRACTS_15}
    sym_d57 = {s: float(sum(float(r["net_d57_r"]) for r in trades if r["sym"] == s)) for s in CONTRACTS_15}
    vals2 = sorted(sym_2t.values(), reverse=True)
    valsd = sorted(sym_d57.values(), reverse=True)
    return {
        "ex_top2_2t_r": round(float(sum(vals2[2:])), 2),
        "sym_median_2t_r": round(float(np.median(vals2)), 2),
        "pos_syms_2t": int(sum(1 for v in vals2 if v > 0.0)),
        "ex_top2_d57_r": round(float(sum(valsd[2:])), 2),
        "sym_median_d57_r": round(float(np.median(valsd)), 2),
        "pos_syms_d57": int(sum(1 for v in valsd if v > 0.0)),
        "per_symbol_2t_r": {k: round(v, 2) for k, v in sym_2t.items()},
    }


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


def _eval_full_suite(all_cands: Sequence[Dict[str, Any]], *, cap_limit: int = CAP_FREEBE) -> Dict[str, Any]:
    """Return BOTH Uncapped (all raw candidates + Per-TF K=1 non-overlapping) and Cap-limited portfolio."""
    uncapped_st = _summarize_trades(all_cands)
    uncapped_st.update(_symbol_dist_metrics(all_cands))

    by_st: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
    for c in all_cands:
        by_st.setdefault((str(c["sym"]), str(c["tf"])), []).append(c)
    pertf_acc: List[Dict[str, Any]] = []
    for lst in by_st.values():
        pertf_acc.extend(_sim_pertf_k1(lst))
    pertf_st = _summarize_trades(pertf_acc)
    pertf_st.update(_symbol_dist_metrics(pertf_acc))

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
        if any(p["sym"] == sym and p["tf"] == tf for p in active_pos):
            continue
        if any(p["sym"] == sym and int(p["free_risk_ts"]) > ts_e for p in active_pos):
            continue
        open_risk_cnt = sum(1 for p in active_pos if int(p["free_risk_ts"]) > ts_e)
        if open_risk_cnt >= cap_limit:
            blocked_cap.append(cand)
            continue
        seen_sym_ts.add((sym, ts_e))
        be_ts = cand["breakeven_close_ts"]
        free_ts = int(be_ts) if (be_ts is not None and int(be_ts) < int(cand["exit_close_ts"])) else int(cand["exit_close_ts"])
        active_pos.append({"sym": sym, "tf": tf, "exit_close_ts": int(cand["exit_close_ts"]), "free_risk_ts": free_ts})
        accepted.append(cand)

    cap_st = _summarize_trades(accepted)
    cap_st.update(_symbol_dist_metrics(accepted))
    cap_st["blocked_cap_n"] = int(len(blocked_cap))
    cap_st["blocked_cap_shadow_2t_r"] = round(float(sum(float(r["net_2t_r"]) for r in blocked_cap)), 2)

    return {
        "uncapped": uncapped_st,
        "pertf_k1": pertf_st,
        "cap": cap_st,
    }


def _quintile_table(records: Sequence[Dict[str, Any]], feat_key: str) -> List[Dict[str, Any]]:
    if len(records) < 10:
        return []
    vals = np.array([float(r[feat_key]) for r in records], dtype=np.float64)
    qs = np.quantile(vals, [0.0, 0.2, 0.4, 0.6, 0.8, 1.0])
    rows: List[Dict[str, Any]] = []
    for qi in range(5):
        lo, hi = float(qs[qi]), float(qs[qi + 1])
        if qi < 4:
            sub = [r for r in records if lo <= float(r[feat_key]) < hi]
        else:
            sub = [r for r in records if lo <= float(r[feat_key]) <= hi]
        st = _summarize_trades(sub)
        rows.append({
            "quintile": f"Q{qi + 1}",
            "lo": round(lo, 5),
            "hi": round(hi, 5),
            "n": st["n"],
            "wr_2t_pct": st["wr_2t_pct"],
            "avg_d57_r": st["avg_d57_r"],
            "avg_2t_r": st["avg_2t_r"],
            "sum_2t_r": st["sum_2t_r"],
            "bucket_a_pct": round(100.0 * st["bucket_a_n"] / max(st["n"], 1), 2),
            "bucket_d_pct": round(100.0 * st["bucket_d_n"] / max(st["n"], 1), 2),
        })
    return rows


# ==============================================================================
# Formal Short-TF Shadow Read-Only Audit (`ZP-5m10m / NR-P1_B3B / P-G10m / ZC510`)
# ==============================================================================

def _audit_formal_short_shadow() -> Dict[str, Any]:
    led_path = ROOT / "live_monitor/state/shadow_strategy_ledgers.json"
    if not led_path.exists():
        return {}
    led = json.loads(led_path.read_text())
    fwd = led.get("standalone_strategies", {}).get("forward_since_2026_11_09", {})
    target_strats = [
        "ZP-5m10m_LC6",
        "NR-P1_B3B_LC6",
        "P-G10m",
        "ZC510_All_NonCR_Wait3R",
    ]

    bar_cache: Dict[Tuple[str, str], Tuple[np.ndarray, Dict[str, Any]]] = {}
    out_by_strat: Dict[str, Any] = {}
    pooled_records: List[Dict[str, Any]] = []

    for sk in target_strats:
        if sk not in fwd:
            continue
        closed = fwd[sk].get("closed_positions", [])
        enriched: List[Dict[str, Any]] = []
        for tr in closed:
            sym = str(tr.get("symbol") or tr.get("sym") or "")
            if sym not in CONTRACTS_15:
                continue
            tf = str(tr.get("micro_tf") or tr.get("timeframe") or "")
            st_ts = int(tr.get("signal_time", 0))
            if not tf or st_ts <= 0:
                continue
            if (sym, tf) not in bar_cache:
                res = data_adapter.bars(ROOT, sym, tf, limit=25000, contract_id=f"tianqin:{sym}")
                bs = sorted(res["bars"] if isinstance(res, dict) else res, key=lambda b: int(b["time"]))
                t_arr = np.array([int(b["time"]) for b in bs], dtype=np.int64)
                o = np.array([float(b["open"]) for b in bs], dtype=np.float64)
                h = np.array([float(b["high"]) for b in bs], dtype=np.float64)
                l = np.array([float(b["low"]) for b in bs], dtype=np.float64)
                c = np.array([float(b["close"]) for b in bs], dtype=np.float64)
                zm = compute_zero_magic_arrays(o, h, l, c)
                zm["gp_1"] = eval_g_phase_mask(zm, 1)
                zm["gp_m1"] = eval_g_phase_mask(zm, -1)
                bar_cache[(sym, tf)] = (t_arr, zm)

            t_arr, zm = bar_cache[(sym, tf)]
            idx = np.where(t_arr == st_ts)[0]
            if len(idx) == 0:
                continue
            j = int(idx[0])
            sd = int(tr.get("side", 1))
            tick = float(tr.get("tick_size") or safe_tick(sym))
            atr_j = float(zm["sma14_tr"][j]) if np.isfinite(zm["sma14_tr"][j]) and zm["sma14_tr"][j] > 0 else tick
            gp_ok = bool(zm["gp_1"][j] if sd == 1 else zm["gp_m1"][j])
            r1 = float(tr.get("net_1t_r", 0.0))
            r2 = float(tr.get("net_2t_r", 0.0))
            rec = {
                "sym": sym,
                "tf": tf,
                "side": sd,
                "entry_close_ts": int(tr.get("entry_close_ts", st_ts)),
                "exit_close_ts": int(tr.get("exit_close_ts", st_ts + 60)),
                "net_1t_r": r1,
                "net_d57_r": 0.7 * r1 + 0.3 * r2,
                "net_2t_r": r2,
                "mfe_r": float(tr.get("best_fav_r", 0.0)),
                "tick_over_atr": float(tick / max(atr_j, 1e-12)),
                "g_phase": gp_ok,
            }
            enriched.append(rec)
            pooled_records.append(rec)

        kept = [r for r in enriched if r["g_phase"]]
        vetoed = [r for r in enriched if not r["g_phase"]]
        st_all = _summarize_trades(enriched)
        st_kept = _summarize_trades(kept)
        st_veto = _summarize_trades(vetoed)
        out_by_strat[sk] = {
            "base_n": st_all["n"],
            "base_wr_2t": st_all["wr_2t_pct"],
            "base_sum_2t_r": st_all["sum_2t_r"],
            "base_sum_d57_r": st_all["sum_d57_r"],
            "kept_n": st_kept["n"],
            "kept_wr_2t": st_kept["wr_2t_pct"],
            "kept_sum_2t_r": st_kept["sum_2t_r"],
            "kept_sum_d57_r": st_kept["sum_d57_r"],
            "vetoed_n": st_veto["n"],
            "vetoed_avg_2t_r": st_veto["avg_2t_r"],
            "vetoed_sum_2t_r": st_veto["sum_2t_r"],
            "bucket_d_retention_pct": round(100.0 * st_kept["bucket_d_n"] / max(st_all["bucket_d_n"], 1), 2),
        }

    return {
        "by_strategy": out_by_strat,
        "pooled_tick_atr_quintiles": _quintile_table(pooled_records, "tick_over_atr"),
    }


# ==============================================================================
# Mandatory Unit-Test & P0 Invariance Suite
# ==============================================================================

def _run_p0_and_unit_assertions() -> Dict[str, Any]:
    # 1. Frozen SHA12 check
    sha_map = {}
    frozen_ok = True
    for k, (p, exp) in FROZEN_EXPECTED.items():
        got = _sha12(p)
        sha_map[k] = {"got": got, "expected": exp, "match": got == exp}
        if got != exp:
            frozen_ok = False

    # 2. H4 Module B unit-test assertions on DCE.p 1d & CZCE.SH 2d
    from datetime import datetime, timezone
    def _fires_dates(sym: str, tf: str, sgn: int) -> List[str]:
        bs = sorted(data_adapter.bars(ROOT, sym, tf, limit=3000, contract_id=f"tianqin:{sym}")["bars"], key=lambda b: int(b["time"]))
        o = np.array([float(b["open"]) for b in bs])
        h = np.array([float(b["high"]) for b in bs])
        l = np.array([float(b["low"]) for b in bs])
        c = np.array([float(b["close"]) for b in bs])
        zm = compute_zero_magic_arrays(o, h, l, c)
        sigs = scan_orbit2035_lead_reentry_v1(zm, sgn, tick=float(safe_tick(sym)), min_stop_ticks=8.0)
        return [datetime.fromtimestamp(int(bs[s["j"]]["time"]), tz=timezone.utc).strftime("%Y-%m-%d") for s in sigs]

    p_dates = set(_fires_dates("KQ.i@DCE.p", "1d", -1))
    sh_dates = set(_fires_dates("KQ.i@CZCE.SH", "2d", -1))
    req_p = {"2026-10-26", "2026-11-04", "2026-11-17"}
    req_sh = {"2025-11-20", "2026-01-09"}
    ban_sh = {"2026-01-05", "2026-02-04"}
    h4_unit_ok = req_p.issubset(p_dates) and req_sh.issubset(sh_dates) and len(ban_sh.intersection(sh_dates)) == 0

    # 3. Causality truncation + affine mirror (`P' = K - P`) + scale (`alpha * P`) invariance
    rng = np.random.default_rng(2712026)
    steps = rng.normal(0.0, 2.0, size=260)
    c_syn = 1000.0 + np.cumsum(steps)
    o_syn = np.roll(c_syn, 1)
    o_syn[0] = c_syn[0]
    h_syn = np.maximum(o_syn, c_syn) + np.abs(rng.normal(0.5, 0.4, size=260))
    l_syn = np.minimum(o_syn, c_syn) - np.abs(rng.normal(0.5, 0.4, size=260))

    zm_full = compute_zero_magic_arrays(o_syn, h_syn, l_syn, c_syn)
    gp_full = eval_g_phase_mask(zm_full, 1)
    orb_full = scan_orbit2035_lead_reentry_v1(zm_full, 1, tick=0.2)

    cut = 195
    zm_cut = compute_zero_magic_arrays(o_syn[:cut], h_syn[:cut], l_syn[:cut], c_syn[:cut])
    gp_cut = eval_g_phase_mask(zm_cut, 1)
    orb_cut = scan_orbit2035_lead_reentry_v1(zm_cut, 1, tick=0.2)
    causal_ok = bool(np.array_equal(gp_full[:cut], gp_cut)) and (
        [s["j"] for s in orb_full if s["j"] < cut] == [s["j"] for s in orb_cut]
    )

    # Mirror P' = 5000 - P (high <-> low swapped) & scale P'' = 3.5 * P
    K_const = 5000.0
    zm_mir = compute_zero_magic_arrays(K_const - o_syn, K_const - l_syn, K_const - h_syn, K_const - c_syn)
    gp_mir = eval_g_phase_mask(zm_mir, -1)
    orb_mir = scan_orbit2035_lead_reentry_v1(zm_mir, -1, tick=0.2)
    mirror_ok = bool(np.array_equal(gp_full, gp_mir)) and ([s["j"] for s in orb_full] == [s["j"] for s in orb_mir])

    alpha = 3.5
    zm_scl = compute_zero_magic_arrays(alpha * o_syn, alpha * h_syn, alpha * l_syn, alpha * c_syn)
    gp_scl = eval_g_phase_mask(zm_scl, 1)
    orb_scl = scan_orbit2035_lead_reentry_v1(zm_scl, 1, tick=0.2 * alpha)
    scale_ok = bool(np.array_equal(gp_full, gp_scl)) and ([s["j"] for s in orb_full] == [s["j"] for s in orb_scl])

    # 4. D-75 AST scan on this script (zero calendar / gap / fork violations)
    src_txt = Path(__file__).read_text(encoding="utf-8")
    tree = ast.parse(src_txt)
    banned_names = {"weekday", "isoweekday", "max_gap"}
    d75_ok = True
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and node.attr in banned_names:
            d75_ok = False

    # 5. Exact S-0795 & ni 5m 11-17 22:10 spot check
    def _spot_audit(sym: str, tf: str, target_ts: int, sgn: int) -> Dict[str, Any]:
        bs = sorted(data_adapter.bars(ROOT, sym, tf, limit=15000, contract_id=f"tianqin:{sym}")["bars"], key=lambda b: int(b["time"]))
        t_arr = np.array([int(b["time"]) for b in bs], dtype=np.int64)
        j0 = int(np.where(t_arr == target_ts)[0][0])
        sub = bs[max(0, j0 - 400) : j0 + 5]
        j_loc = len(sub) - 5
        o = np.array([float(b["open"]) for b in sub])
        h = np.array([float(b["high"]) for b in sub])
        l = np.array([float(b["low"]) for b in sub])
        c = np.array([float(b["close"]) for b in sub])
        pctx = precompute_ma_primitives_context(o, h, l, c, periods=(3, 5, 10, 20, 35, 50, 60, 120))
        bctx = precompute_box_ma_comp_context(o, h, l, c, shared_prim_ctx=pctx)
        sac2_ctx = precompute_seq_arc_cascade_v2_context(o, h, l, c, shared_prim_ctx=pctx, shared_box_ctx=bctx)
        tyv_ctx = precompute_trend_youth_vigor_context(o, h, l, c, shared_prim_ctx=pctx, shared_box_ctx=bctx)
        wqp1_ctx = precompute_window_queue_pinch_context(o, h, l, c, shared_prim_ctx=pctx)
        wqp2_ctx = precompute_window_queue_pinch_v2_context(o, h, l, c, shared_prim_ctx=pctx, shared_box_ctx=bctx, shared_tyv_ctx=tyv_ctx, shared_wqp_v1_ctx=wqp1_ctx)
        ectx = precompute_scurve_evo3_v2_context(o, h, l, c, shared_prim_ctx=pctx, shared_box_ctx=bctx, shared_sac_v2_ctx=sac2_ctx, shared_tyv_ctx=tyv_ctx, shared_wqp_v2_ctx=wqp2_ctx)
        ictx = precompute_inflight_curv_rainbow_v2_context(o, h, l, c, shared_prim_ctx=pctx, shared_box_ctx=bctx, shared_sac_v2_ctx=sac2_ctx, shared_tyv_ctx=tyv_ctx, shared_wqp_v2_ctx=wqp2_ctx)
        tk = float(safe_tick(sym))
        me, mf, ey, aw = tf_shield_params(tf)
        f1 = [s["j"] - j_loc for s in scan_scurve_evo3_v2_entries(ectx, sgn, tick=tk, formulation=EVO3_V2_F1_TWOMA_GOODK, min_stop_ticks=me) if abs(s["j"] - j_loc) <= 2]
        f2 = [s["j"] - j_loc for s in scan_scurve_evo3_v2_entries(ectx, sgn, tick=tk, formulation=EVO3_V2_F2_C2_NOCOIL, min_stop_ticks=me) if abs(s["j"] - j_loc) <= 2]
        f3nw = [s["j"] - j_loc for s in scan_scurve_evo3_v2_entries(ectx, sgn, tick=tk, formulation=EVO3_V2_F3_SHIELDED_HIGHWR, min_stop_ticks=me, enforce_youth_cap=ey, apply_wqp_veto=False) if abs(s["j"] - j_loc) <= 2]
        f3 = [s["j"] - j_loc for s in scan_scurve_evo3_v2_entries(ectx, sgn, tick=tk, formulation=EVO3_V2_F3_SHIELDED_HIGHWR, min_stop_ticks=me, enforce_youth_cap=ey, apply_wqp_veto=aw) if abs(s["j"] - j_loc) <= 2]
        icr3 = [s["j"] - j_loc for s in scan_inflight_curv_rainbow_v2_entries(ictx, sgn, tick=tk, formulation=ICR_V2_F3_SHIELDED_HIGHWR, min_stop_ticks=mf, enforce_youth_cap=ey, apply_wqp_veto=aw) if abs(s["j"] - j_loc) <= 2]
        return {"evo_f1": f1, "evo_f2": f2, "evo_f3_nowqp": f3nw, "evo_f3": f3, "icr_f3": icr3}

    s0795_spot = _spot_audit("KQ.i@CFFEX.IM", "5m", 1794481800, -1)
    ni2210_spot = _spot_audit("KQ.i@SHFE.ni", "5m", 1794953400, 1)

    # 6. core_v1 unit test suite
    cp = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", str(ROOT / "e08_backtest/core_v1/tests")],
        capture_output=True, text=True, check=False,
    )
    core_v1_ok = cp.returncode == 0

    return {
        "frozen_ok": frozen_ok,
        "frozen_sha12": sha_map,
        "h4_unit_ok": h4_unit_ok,
        "dce_p_1d_recent_fires": sorted(x for x in p_dates if x >= "2026-10-01"),
        "czce_sh_2d_recent_fires": sorted(x for x in sh_dates if "2025-11" <= x <= "2026-03"),
        "causal_ok": causal_ok,
        "mirror_ok": mirror_ok,
        "scale_ok": scale_ok,
        "d75_ast_ok": d75_ok,
        "core_v1_ok": core_v1_ok,
        "s0795_spot": s0795_spot,
        "ni2210_spot": ni2210_spot,
    }


# ==============================================================================
# Markdown Report Generator (Strict JSON-Backed Numbers)
# ==============================================================================

def _generate_markdown(res: Dict[str, Any]) -> str:
    lines: List[str] = []
    p0 = res["integrity"]
    v = res["verdicts"]

    lines.append("# Run 271 报告：外部架构审查纠偏、样本池语义标准化与零魔数单变量消融实证")
    lines.append("")
    lines.append(
        f"- **数据与边界**：`Design_2025_2026 ONLY`（`15` 标准品种无金银 × 活跃 `8` 周期去 `15m`，`1d->2d` 严格只读已收盘上级棒，`Val_Look=0, MT4_Look=0`，耗时 `{res['meta']['elapsed_sec']}` 秒）"
    )
    lines.append(
        f"- **P0 完整性校验**：`15/15` 冻结模块 SHA12 零变 (`{p0['frozen_ok']}`) · `Run 270` 基准对账差 `{p0['reconcile_diff_r']}R` (`{p0['reconcile_ok']}`) · "
        f"`H4` 战役样本断言 (`{p0['h4_unit_ok']}`) · 因果/镜像/缩放/D-75/core_v1 (`{p0['all_p0_pass']}`)"
    )
    lines.append(
        f"- **核心裁决总览**：`H1_PhaseSync={v['H1_PhaseSync']}` · `H1b_ClimaxV2Veto={v['H1b_ClimaxV2Veto']}` · "
        f"`H2_HTF_2x2_Veto={v['H2_HTF_2x2_Veto']}` · `H2c_WQPExempt={v['H2c_WQPExempt']}` · `H2c_F2Bridge={v['H2c_F2Bridge']}` · "
        f"`H3_VolExpand={v['H3_VolExpand']}` · `H4A_PDKRatchet={v['H4A_PDKRatchet']}` · `H4B_Orbit2035_Swing={v['H4B_Orbit2035_Swing']}`"
    )
    lines.append("")

    lines.append("## 1. 样本池（D-77）核查与两处外部假设的原表实证纠偏")
    lines.append("")
    lines.append(
        "1. **天勤时间戳基准统一性核实（排除跨时区误改风险）**：逐笔核对 `shadow_strategy_ledgers.json`、"
        "`incubator/*.json` 与 `data_adapter.bars` 证实，全仓库所有 K 线 `time` 与信号 `signal_time` 统一使用"
        "天勤北京时间直转秒数，且 `entry_price == bar[j].close`。第 `3` 批不存在时区错位；已在 `samples_pool.json` "
        "全部带时间戳记录中显式写入 `ts_semantics='signal_bar_open'`、`signal_bar_dt_bj` 与 `signal_bar_close`。"
    )
    lines.append(
        f"2. **`S-0795` 与 `SHFE.ni 5m 11-17 22:10` 精确逐层审计**：`S-0795` 在 `EVO3 F1/F2` 精确命中 `{p0['s0795_spot']['evo_f2']}`，"
        f"在 `F3_NoWQP` 为 `{p0['s0795_spot']['evo_f3_nowqp']}`（证实 100% 被 `SAC2|TYV` 慢脊柱顺势护盾阻断，而非 `WQP_v2` 阻断；当时 `15m~120m` 为多头、仅 `1d` 为空头）；"
        f"`ni 5m 22:10` 在 `ICR_F3` 命中 `{p0['ni2210_spot']['icr_f3']}`。"
    )
    lines.append("")

    lines.append("## 2. 主验收汇总表（Uncapped 双成本 + `100W Cap8` / 独立袖珍账本 · 对齐 `D-82`）")
    lines.append("")
    lines.append("| 实验组 | Uncapped N / 均D57R / 均2tR | Cap N | WR_1t / WR_2t | Cap 净D57R / 净2tR | Cap DD / MAR (2t) | ExTop2 (2t / D57) | 正品种(2t/D57) / 中位2tR | H1 / H2 (2t) | 桶D留存% |")
    lines.append("|---|---:|---:|---|---:|---|---|---|---:|---:|")
    for row in res["summary_table"]:
        lines.append(
            f"| `{row['exp']}` | `{row['unc_n']}` / `{row['unc_avg_d57']}R` / `{row['unc_avg_2t']}R` | "
            f"`{row['cap_n']}` | `{row['wr_1t']}%` / `{row['wr_2t']}%` | "
            f"`{row['cap_d57']}R` / `{row['cap_2t']}R` | `{row['cap_dd']}R` / `{row['cap_mar']}` | "
            f"`{row['extop2_2t']}R` / `{row['extop2_d57']}R` | `{row['pos_2t']}/15` (`{row['pos_d57']}/15`) / `{row['med_2t']}R` | "
            f"`{row['h1_2t']}R` / `{row['h2_2t']}R` | `{row['bucket_d_ret']}%` |"
        )
    lines.append("")

    lines.append("## 3. Diag 0：为什么 `EVO3 × DS4` 只有 `7/15` 品种正？（阻断漏斗 + `tick/ATR` 滑点摩擦五分位）")
    lines.append("")
    lines.append("### 3.1 `EVO3 × DS4` 盈利 7 品种 vs 亏损 8 品种逐层阻断漏斗（Uncapped）")
    lines.append("")
    lines.append("| 品种组 | 漏斗层 | 候选笔数 N | 均净 D57 R | 均净 2t R | 合计净 D57 R | 合计净 2t R |")
    lines.append("|---|---|---:|---:|---:|---:|---:|")
    for grp_lbl, grp_key in (("盈利 7 品种", "win7"), ("亏损 8 品种", "loss8"), ("全 15 品种", "all15")):
        for stg in ("F1", "F2", "F3_NoWQP", "F3_Full", "Killed_By_SAC_TYV", "Killed_By_WQP2"):
            m = res["diag0"]["funnel"][grp_key][stg]
            lines.append(
                f"| {grp_lbl} | `{stg}` | `{m['n']}` | `{m['avg_d57_r']}R` | `{m['avg_2t_r']}R` | `{m['sum_d57_r']}R` | `{m['sum_2t_r']}R` |"
            )
    lines.append("")

    lines.append("### 3.2 `tick / SMA14(TR)` 滑点摩擦五分位表（Uncapped）")
    lines.append("")
    lines.append("| 策略族 | 分位 (`tick/ATR` 区间) | N | WR_2t | 均 D57 R | 均 2t R | 合计 2t R | 桶A瞬死% | 桶D肥尾% |")
    lines.append("|---|---|---:|---:|---:|---:|---:|---:|---:|")
    for lbl, qrows in (
        ("ROUTED_v2 x X0", res["diag0"]["quintiles_routed_x0"]),
        ("EVO3_Solo x DS4", res["diag0"]["quintiles_evo3_ds4"]),
        ("Shadow Short-TF 4族", res["shadow_short_audit"]["pooled_tick_atr_quintiles"]),
    ):
        for q in qrows:
            lines.append(
                f"| `{lbl}` | `{q['quintile']}` (`{q['lo']}..{q['hi']}`) | `{q['n']}` | `{q['wr_2t_pct']}%` | "
                f"`{q['avg_d57_r']}R` | `{q['avg_2t_r']}R` | `{q['sum_2t_r']}R` | `{q['bucket_a_pct']}%` | `{q['bucket_d_pct']}%` |"
            )
    lines.append("")

    lines.append("## 4. H1 / H1b / H3：被拦截子集单笔期望拆解与正式影子短周期 4 族只读验证")
    lines.append("")
    lines.append("### 4.1 `Design_2025_2026` 被拦子集（Vetoed Subset）Uncapped 检验")
    lines.append("")
    lines.append("| 母策略 + 门控 | 保留笔数 / 均2tR | 被拦笔数 `N_veto` | 被拦均 D57 R | 被拦均 2t R | 被拦合计 2t R | 桶A拦截率% | 桶D留存率% |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|")
    for vr in res["veto_diagnostics"]:
        lines.append(
            f"| `{vr['label']}` | `{vr['kept_n']}` / `{vr['kept_avg_2t']}R` | `{vr['veto_n']}` | "
            f"`{vr['veto_avg_d57']}R` | `{vr['veto_avg_2t']}R` | `{vr['veto_sum_2t']}R` | "
            f"`{vr['bucket_a_cut_pct']}%` | `{vr['bucket_d_ret_pct']}%` |"
        )
    lines.append("")

    lines.append("### 4.2 H1b 路径归一化拉伸比 `E_stretch` 五分位只读单调性表")
    lines.append("")
    lines.append("| 策略 | 分位 (`E_stretch` 区间) | N | WR_2t | 均 D57 R | 均 2t R | 合计 2t R | 桶A% | 桶D% |")
    lines.append("|---|---|---:|---:|---:|---:|---:|---:|---:|")
    for lbl, qrows in (("ROUTED_v2 x X0", res["h1b_stretch_routed"]), ("EVO3_Solo x DS4", res["h1b_stretch_evo3"])):
        for q in qrows:
            lines.append(
                f"| `{lbl}` | `{q['quintile']}` (`{q['lo']}..{q['hi']}`) | `{q['n']}` | `{q['wr_2t_pct']}%` | "
                f"`{q['avg_d57_r']}R` | `{q['avg_2t_r']}R` | `{q['sum_2t_r']}R` | `{q['bucket_a_pct']}%` | `{q['bucket_d_pct']}%` |"
            )
    lines.append("")

    lines.append("### 4.3 正式影子短周期 4 族（`forward_since_2026_11_09`）只读挂载 `G_phase` 检验")
    lines.append("")
    lines.append("| 正式影子策略 | 原始 N / WR_2t / 净2tR (D57R) | 保留 N / WR_2t / 净2tR (D57R) | 被拦 N / 均2tR / 合计2tR | 桶D留存% |")
    lines.append("|---|---|---|---|---:|")
    for sk, sm in res["shadow_short_audit"]["by_strategy"].items():
        lines.append(
            f"| `{sk}` | `{sm['base_n']}` / `{sm['base_wr_2t']}%` / `{sm['base_sum_2t_r']}R` (`{sm['base_sum_d57_r']}R`) | "
            f"`{sm['kept_n']}` / `{sm['kept_wr_2t']}%` / `{sm['kept_sum_2t_r']}R` (`{sm['kept_sum_d57_r']}R`) | "
            f"`{sm['vetoed_n']}` / `{sm['vetoed_avg_2t_r']}R` / `{sm['vetoed_sum_2t_r']}R` | `{sm['bucket_d_retention_pct']}%` |"
        )
    lines.append("")

    lines.append("## 5. H2 Step 2a：固定跨度单一上级已收盘『慢脊柱 × 快冲量』`2×2` 正交表（Uncapped）")
    lines.append("")
    lines.append("| 策略 | 上级相位 `(s*S_H, s*I_H)` | 笔数 N | WR_2t | 均 D57 R | 均 2t R | 合计 D57 R | 合计 2t R | 桶A% | 桶D% |")
    lines.append("|---|---|---:|---:|---:|---:|---:|---:|---:|---:|")
    for lbl, tbl in (("ROUTED_v2 x X0", res["h2_2x2"]["routed_x0"]), ("EVO3_Solo x DS4", res["h2_2x2"]["evo3_ds4"])):
        for cell in tbl:
            lines.append(
                f"| `{lbl}` | `{cell['phase']}` | `{cell['n']}` | `{cell['wr_2t_pct']}%` | `{cell['avg_d57_r']}R` | "
                f"`{cell['avg_2t_r']}R` | `{cell['sum_d57_r']}R` | `{cell['sum_2t_r']}R` | `{cell['bucket_a_pct']}%` | `{cell['bucket_d_pct']}%` |"
            )
    lines.append("")

    lines.append("## 6. H4：战役级『危险 K 1-tick 棘轮 + 零魔数 3 态轨道先导重入』分域拆解")
    lines.append("")
    lines.append("| 方案与周期域 | Uncapped N / 均D57R / 均2tR | 独立账本 Cap | Cap N / WR_2t | Cap 净D57R / 净2tR | Cap DD / MAR (2t) | H1 / H2 (2t) | 正品种(2t/D57) / 中位2tR |")
    lines.append("|---|---:|---:|---|---:|---|---:|---|")
    for hr in res["h4_breakdown"]:
        lines.append(
            f"| `{hr['label']}` | `{hr['unc_n']}` / `{hr['unc_avg_d57']}R` / `{hr['unc_avg_2t']}R` | `{hr['cap_lim']}` | "
            f"`{hr['cap_n']}` / `{hr['wr_2t']}%` | `{hr['cap_d57']}R` / `{hr['cap_2t']}R` | `{hr['cap_dd']}R` / `{hr['cap_mar']}` | "
            f"`{hr['h1_2t']}R` / `{hr['h2_2t']}R` | `{hr['pos_2t']}/15` (`{hr['pos_d57']}/15`) / `{hr['med_2t']}R` |"
        )
    lines.append("")
    return "\n".join(lines) + "\n"


def main() -> None:
    t0 = time.time()
    print(f"[Run {RUN_ID}] Running P0 & unit-test assertions...", flush=True)
    p0_info = _run_p0_and_unit_assertions()
    assert p0_info["frozen_ok"], f"Frozen SHA12 mismatch: {p0_info['frozen_sha12']}"
    assert p0_info["h4_unit_ok"], f"H4 unit test failed: p={p0_info['dce_p_1d_recent_fires']}, sh={p0_info['czce_sh_2d_recent_fires']}"
    assert p0_info["causal_ok"] and p0_info["mirror_ok"] and p0_info["scale_ok"] and p0_info["d75_ast_ok"] and p0_info["core_v1_ok"], (
        f"P0 check failed: {p0_info}"
    )
    print(f"[Run {RUN_ID}] P0 & H4 unit assertions PASSED. Launching parallel 15-symbol scan (spawn)...", flush=True)

    max_w = min(8, os.cpu_count() or 4)
    ctx_mp = mp.get_context("spawn")
    sym_outputs: List[Dict[str, Any]] = []
    with ProcessPoolExecutor(max_workers=max_w, mp_context=ctx_mp) as ex:
        for i, res_s in enumerate(ex.map(_eval_symbol_worker, CONTRACTS_15), 1):
            sym_outputs.append(res_s)
            print(f"  [{i:2d}/15] finished {res_s['sym']}", flush=True)

    # Aggregate candidates across 15 symbols
    pooled_cands: Dict[str, List[Dict[str, Any]]] = {}
    for k in sym_outputs[0]["cands_by_exp"]:
        pooled_cands[k] = []
        for so in sym_outputs:
            pooled_cands[k].extend(so["cands_by_exp"][k])

    # Evaluate baselines first & verify 0.0000R reconciliation with Run 270
    suites: Dict[str, Dict[str, Any]] = {}
    for k, lst in pooled_cands.items():
        cap_lim = SWING_CAP if k.startswith("H4B_") else CAP_FREEBE
        suites[k] = _eval_full_suite(lst, cap_limit=cap_lim)

    # Also evaluate Swing_60m_1d subsets for H4A & H4B
    rtd_swing_base = _eval_full_suite([r for r in pooled_cands["Baseline_ROUTED_v2_X0"] if r["tf"] in SWING_4TFS], cap_limit=CAP_FREEBE)
    rtd_swing_pdk = _eval_full_suite([r for r in pooled_cands["ROUTED_H4A_X0_PDKRatchet"] if r["tf"] in SWING_4TFS], cap_limit=CAP_FREEBE)
    h4b_swing_x0_cap3 = _eval_full_suite([r for r in pooled_cands["H4B_Orbit2035_X0"] if r["tf"] in SWING_4TFS], cap_limit=SWING_CAP)
    h4b_swing_pdk_cap3 = _eval_full_suite([r for r in pooled_cands["H4B_Orbit2035_PDKRatchet"] if r["tf"] in SWING_4TFS], cap_limit=SWING_CAP)
    h4b_swing_x0_cap8 = _eval_full_suite([r for r in pooled_cands["H4B_Orbit2035_X0"] if r["tf"] in SWING_4TFS], cap_limit=CAP_FREEBE)
    h4b_all8_x0_cap8 = _eval_full_suite(pooled_cands["H4B_Orbit2035_X0"], cap_limit=CAP_FREEBE)

    r270 = json.loads(RUN270_RESULT.read_text())
    exp_rtd_270 = float(r270["accounts"]["ROUTED_All8"]["cap8"]["X0_StepBE_Base"]["sum_2t_r"])
    exp_evo_270 = float(r270["accounts"]["EVO3_All8"]["cap8"]["DS4_ProfitLock_065_NetPos"]["sum_2t_r"])
    got_rtd = float(suites["Baseline_ROUTED_v2_X0"]["cap"]["sum_2t_r"])
    got_evo = float(suites["Baseline_EVO3_DS4"]["cap"]["sum_2t_r"])
    rec_diff = round(max(abs(got_rtd - exp_rtd_270), abs(got_evo - exp_evo_270)), 4)
    p0_info["reconcile_diff_r"] = rec_diff
    p0_info["reconcile_ok"] = rec_diff == 0.0
    p0_info["all_p0_pass"] = bool(
        p0_info["frozen_ok"] and p0_info["h4_unit_ok"] and p0_info["causal_ok"]
        and p0_info["mirror_ok"] and p0_info["scale_ok"] and p0_info["d75_ast_ok"]
        and p0_info["core_v1_ok"] and p0_info["reconcile_ok"]
    )
    assert p0_info["reconcile_ok"], f"Reconcile mismatch vs Run 270: got ({got_rtd}, {got_evo}) vs ({exp_rtd_270}, {exp_evo_270})"

    # True winning 7 vs losing 8 symbols on Baseline_EVO3_DS4 Cap8
    per_sym_evo = suites["Baseline_EVO3_DS4"]["cap"]["per_symbol_2t_r"]
    win7_syms = {s for s, v in per_sym_evo.items() if v > 0.0}
    loss8_syms = {s for s, v in per_sym_evo.items() if v <= 0.0}

    # Diag 0a funnel aggregation
    funnel_res: Dict[str, Dict[str, Any]] = {"win7": {}, "loss8": {}, "all15": {}}
    for grp_k, sym_set in (("win7", win7_syms), ("loss8", loss8_syms), ("all15", set(CONTRACTS_15))):
        for stg in ("F1", "F2", "F3_NoWQP", "F3_Full", "Killed_By_SAC_TYV", "Killed_By_WQP2"):
            vals_2t = [x["net_2t_r"] for so in sym_outputs if so["sym"] in sym_set for x in so["funnel_counts"][stg]]
            vals_d57 = [x["net_d57_r"] for so in sym_outputs if so["sym"] in sym_set for x in so["funnel_counts"][stg]]
            n_f = len(vals_2t)
            s2 = round(float(np.sum(vals_2t)), 2) if n_f else 0.0
            sd = round(float(np.sum(vals_d57)), 2) if n_f else 0.0
            funnel_res[grp_k][stg] = {
                "n": n_f,
                "avg_d57_r": round(sd / n_f, 4) if n_f else 0.0,
                "avg_2t_r": round(s2 / n_f, 4) if n_f else 0.0,
                "sum_d57_r": sd,
                "sum_2t_r": s2,
            }

    # Diag 0b + Shadow short-TF audit
    print(f"[Run {RUN_ID}] Auditing formal short-TF shadow strategies...", flush=True)
    shadow_short = _audit_formal_short_shadow()

    # Vetoed subset diagnostics (Uncapped)
    def _veto_row(lbl: str, base_lst: Sequence[Dict[str, Any]], kept_lst: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
        kept_ids = {(r["sym"], r["tf"], r["j"], r["side"]) for r in kept_lst}
        veto_lst = [r for r in base_lst if (r["sym"], r["tf"], r["j"], r["side"]) not in kept_ids]
        sb = _summarize_trades(base_lst)
        sk = _summarize_trades(kept_lst)
        sv = _summarize_trades(veto_lst)
        return {
            "label": lbl,
            "kept_n": sk["n"],
            "kept_avg_2t": sk["avg_2t_r"],
            "veto_n": sv["n"],
            "veto_avg_d57": sv["avg_d57_r"],
            "veto_avg_2t": sv["avg_2t_r"],
            "veto_sum_2t": sv["sum_2t_r"],
            "bucket_a_cut_pct": round(100.0 * (sb["bucket_a_n"] - sk["bucket_a_n"]) / max(sb["bucket_a_n"], 1), 2),
            "bucket_d_ret_pct": round(100.0 * sk["bucket_d_n"] / max(sb["bucket_d_n"], 1), 2),
        }

    base_rtd = pooled_cands["Baseline_ROUTED_v2_X0"]
    base_evo = pooled_cands["Baseline_EVO3_DS4"]
    veto_diags = [
        _veto_row("ROUTED x X0 + H1_PhaseSync", base_rtd, pooled_cands["ROUTED_X0_H1_PhaseSync"]),
        _veto_row("EVO3 x DS4 + H1_PhaseSync", base_evo, pooled_cands["EVO3_DS4_H1_PhaseSync"]),
        _veto_row("ROUTED x X0 + H1b_ClimaxV2Veto", base_rtd, pooled_cands["ROUTED_X0_H1b_ClimaxV2Veto"]),
        _veto_row("EVO3 x DS4 + H1b_ClimaxV2Veto", base_evo, pooled_cands["EVO3_DS4_H1b_ClimaxV2Veto"]),
        _veto_row("ROUTED x X0 + H2b_No(-1,-1)", base_rtd, pooled_cands["ROUTED_X0_H2b_NoNegNeg"]),
        _veto_row("ROUTED x X0 + H2b_SpinePosOnly", base_rtd, pooled_cands["ROUTED_X0_H2b_SpinePosOnly"]),
        _veto_row("EVO3 x DS4 + H2b_No(-1,-1)", base_evo, pooled_cands["EVO3_DS4_H2b_NoNegNeg"]),
        _veto_row("EVO3 x DS4 + H2b_SpinePosOnly", base_evo, pooled_cands["EVO3_DS4_H2b_SpinePosOnly"]),
        _veto_row("ROUTED x X0 + H3_VolExpand", base_rtd, pooled_cands["ROUTED_X0_H3_VolExpand"]),
        _veto_row("EVO3 x DS4 + H3_VolExpand", base_evo, pooled_cands["EVO3_DS4_H3_VolExpand"]),
    ]

    # H2 2x2 read-only cross-table
    def _build_2x2(lst: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
        cells = []
        for sp, im, lbl in ((1, 1, "(+1, +1) 顺脊柱+顺冲量"), (1, -1, "(+1, -1) 顺脊柱+逆回调"), (-1, 1, "(-1, +1) 逆脊柱+顺冲量"), (-1, -1, "(-1, -1) 逆脊柱+逆冲量")):
            sub = [r for r in lst if r["htf_sp"] == sp and r["htf_im"] == im]
            st = _summarize_trades(sub)
            cells.append({
                "phase": lbl,
                "sp": sp, "im": im,
                "n": st["n"],
                "wr_2t_pct": st["wr_2t_pct"],
                "avg_d57_r": st["avg_d57_r"],
                "avg_2t_r": st["avg_2t_r"],
                "sum_d57_r": st["sum_d57_r"],
                "sum_2t_r": st["sum_2t_r"],
                "bucket_a_pct": round(100.0 * st["bucket_a_n"] / max(st["n"], 1), 2),
                "bucket_d_pct": round(100.0 * st["bucket_d_n"] / max(st["n"], 1), 2),
            })
        return cells

    h2_routed = _build_2x2(base_rtd)
    h2_evo = _build_2x2(base_evo)

    # Summary table rows (Section 5 of spec)
    base_d_rtd_unc = max(suites["Baseline_ROUTED_v2_X0"]["uncapped"]["bucket_d_n"], 1)
    base_d_evo_unc = max(suites["Baseline_EVO3_DS4"]["uncapped"]["bucket_d_n"], 1)

    def _sum_row(exp_key: str, st_obj: Dict[str, Any], ref_d: int) -> Dict[str, Any]:
        u = st_obj["uncapped"]
        c = st_obj["cap"]
        return {
            "exp": exp_key,
            "unc_n": u["n"],
            "unc_avg_d57": u["avg_d57_r"],
            "unc_avg_2t": u["avg_2t_r"],
            "cap_n": c["n"],
            "wr_1t": c["wr_1t_pct"],
            "wr_2t": c["wr_2t_pct"],
            "cap_d57": c["sum_d57_r"],
            "cap_2t": c["sum_2t_r"],
            "cap_dd": c["maxdd_2t_r"],
            "cap_mar": c["mar_2t"],
            "extop2_2t": c["ex_top2_2t_r"],
            "extop2_d57": c["ex_top2_d57_r"],
            "pos_2t": c["pos_syms_2t"],
            "pos_d57": c["pos_syms_d57"],
            "med_2t": c["sym_median_2t_r"],
            "h1_2t": c["h1_2t_r"],
            "h2_2t": c["h2_2t_r"],
            "bucket_d_ret": round(100.0 * u["bucket_d_n"] / ref_d, 1) if ref_d > 0 else 100.0,
        }

    summary_rows = [
        _sum_row("Baseline_ROUTED_v2_X0", suites["Baseline_ROUTED_v2_X0"], base_d_rtd_unc),
        _sum_row("ROUTED + H1_PhaseSync", suites["ROUTED_X0_H1_PhaseSync"], base_d_rtd_unc),
        _sum_row("ROUTED + H1b_ClimaxV2Veto", suites["ROUTED_X0_H1b_ClimaxV2Veto"], base_d_rtd_unc),
        _sum_row("ROUTED + H2b_No(-1,-1)", suites["ROUTED_X0_H2b_NoNegNeg"], base_d_rtd_unc),
        _sum_row("ROUTED + H2b_SpinePosOnly", suites["ROUTED_X0_H2b_SpinePosOnly"], base_d_rtd_unc),
        _sum_row("ROUTED + H3_VolExpand", suites["ROUTED_X0_H3_VolExpand"], base_d_rtd_unc),
        _sum_row("ROUTED + H4A_PDKRatchet", suites["ROUTED_H4A_X0_PDKRatchet"], base_d_rtd_unc),
        _sum_row("Baseline_EVO3_DS4", suites["Baseline_EVO3_DS4"], base_d_evo_unc),
        _sum_row("EVO3 + H1_PhaseSync", suites["EVO3_DS4_H1_PhaseSync"], base_d_evo_unc),
        _sum_row("EVO3 + H1b_ClimaxV2Veto", suites["EVO3_DS4_H1b_ClimaxV2Veto"], base_d_evo_unc),
        _sum_row("EVO3 + H2b_No(-1,-1)", suites["EVO3_DS4_H2b_NoNegNeg"], base_d_evo_unc),
        _sum_row("EVO3 + H2b_SpinePosOnly", suites["EVO3_DS4_H2b_SpinePosOnly"], base_d_evo_unc),
        _sum_row("EVO3 + H2c_WQPExempt", suites["EVO3_DS4_H2c_WQPExempt"], base_d_evo_unc),
        _sum_row("EVO3 + H2c_F2Bridge", suites["EVO3_DS4_H2c_F2Bridge"], base_d_evo_unc),
        _sum_row("EVO3 + Combo(H1+H2c_WQP)", suites["EVO3_DS4_Combo_H1_H2cWQP"], base_d_evo_unc),
        _sum_row("EVO3 + Combo(H1+H2c_F2)", suites["EVO3_DS4_Combo_H1_H2cF2"], base_d_evo_unc),
        _sum_row("EVO3 + H3_VolExpand", suites["EVO3_DS4_H3_VolExpand"], base_d_evo_unc),
        _sum_row("H4B_Orbit2035_Swing_X0(Cap3)", h4b_swing_x0_cap3, 0),
        _sum_row("H4B_Orbit2035_Swing_PDK(Cap3)", h4b_swing_pdk_cap3, 0),
    ]

    def _h4_row(lbl: str, st_obj: Dict[str, Any], cap_lim: int) -> Dict[str, Any]:
        u, c = st_obj["uncapped"], st_obj["cap"]
        return {
            "label": lbl, "cap_lim": cap_lim,
            "unc_n": u["n"], "unc_avg_d57": u["avg_d57_r"], "unc_avg_2t": u["avg_2t_r"],
            "cap_n": c["n"], "wr_2t": c["wr_2t_pct"],
            "cap_d57": c["sum_d57_r"], "cap_2t": c["sum_2t_r"],
            "cap_dd": c["maxdd_2t_r"], "cap_mar": c["mar_2t"],
            "h1_2t": c["h1_2t_r"], "h2_2t": c["h2_2t_r"],
            "pos_2t": c["pos_syms_2t"], "pos_d57": c["pos_syms_d57"], "med_2t": c["sym_median_2t_r"],
        }

    h4_rows = [
        _h4_row("ROUTED Swing(60m..1d) X0_StepBE", rtd_swing_base, CAP_FREEBE),
        _h4_row("ROUTED Swing(60m..1d) X0+PDK_Ratchet", rtd_swing_pdk, CAP_FREEBE),
        _h4_row("Orbit2035_LeadReentry Swing(60m..1d) X0 [Cap3]", h4b_swing_x0_cap3, SWING_CAP),
        _h4_row("Orbit2035_LeadReentry Swing(60m..1d) X0+PDK [Cap3]", h4b_swing_pdk_cap3, SWING_CAP),
        _h4_row("Orbit2035_LeadReentry Swing(60m..1d) X0 [Cap8]", h4b_swing_x0_cap8, CAP_FREEBE),
        _h4_row("Orbit2035_LeadReentry All8(3m..1d) X0 [Cap8]", h4b_all8_x0_cap8, CAP_FREEBE),
    ]

    # Automated falsification verdicts per Section 4 criteria
    veto_map = {r["label"]: r for r in veto_diags}
    h1_pass = (
        veto_map["ROUTED x X0 + H1_PhaseSync"]["veto_avg_2t"] < 0.0
        and suites["ROUTED_X0_H1_PhaseSync"]["cap"]["ex_top2_2t_r"] >= 0.95 * suites["Baseline_ROUTED_v2_X0"]["cap"]["ex_top2_2t_r"]
    )
    h1b_pass = (
        veto_map["ROUTED x X0 + H1b_ClimaxV2Veto"]["veto_avg_2t"] < 0.0
        and veto_map["ROUTED x X0 + H1b_ClimaxV2Veto"]["bucket_d_ret_pct"] >= 95.0
    )
    h2_2x2_rtd = {(c["sp"], c["im"]): c for c in h2_routed}
    h2_veto_pass = (
        h2_2x2_rtd[(1, 1)]["avg_2t_r"] > h2_2x2_rtd[(-1, -1)]["avg_2t_r"]
        and veto_map["ROUTED x X0 + H2b_No(-1,-1)"]["veto_avg_2t"] < 0.0
    )
    c_wqp = suites["EVO3_DS4_H2c_WQPExempt"]["cap"]
    h2c_wqp_pass = c_wqp["pos_syms_2t"] >= 10 and c_wqp["sym_median_2t_r"] > 0.0 and c_wqp["maxdd_2t_r"] <= 35.0
    c_f2 = suites["EVO3_DS4_H2c_F2Bridge"]["cap"]
    h2c_f2_pass = c_f2["pos_syms_2t"] >= 10 and c_f2["sym_median_2t_r"] > 0.0 and c_f2["maxdd_2t_r"] <= 35.0
    h3_pass = veto_map["EVO3 x DS4 + H3_VolExpand"]["veto_avg_2t"] < 0.0
    h4a_pass = rtd_swing_pdk["cap"]["sum_2t_r"] > rtd_swing_base["cap"]["sum_2t_r"]
    u_h4b = h4b_swing_x0_cap3["uncapped"]
    c_h4b = h4b_swing_x0_cap3["cap"]
    h4b_pass = u_h4b["avg_2t_r"] > 0.0 and c_h4b["h1_2t_r"] > 0.0 and c_h4b["h2_2t_r"] > 0.0

    verdicts = {
        "H1_PhaseSync": "PASS" if h1_pass else "FAIL",
        "H1b_ClimaxV2Veto": "PASS" if h1b_pass else "FAIL",
        "H2_HTF_2x2_Veto": "PASS" if h2_veto_pass else "FAIL",
        "H2c_WQPExempt": "PASS" if h2c_wqp_pass else "FAIL",
        "H2c_F2Bridge": "PASS" if h2c_f2_pass else "FAIL",
        "H3_VolExpand": "PASS" if h3_pass else "FAIL",
        "H4A_PDKRatchet": "PASS" if h4a_pass else "FAIL",
        "H4B_Orbit2035_Swing": "PASS" if h4b_pass else "FAIL",
    }

    elapsed = round(time.time() - t0, 2)
    result_obj = {
        "meta": {
            "run_id": RUN_ID,
            "window": "Design_2025_2026 ONLY",
            "val_look": 0,
            "mt4_look": 0,
            "contracts_15": list(CONTRACTS_15),
            "active_8tfs": list(ACTIVE_8TFS),
            "htf_map": HTF_MAP,
            "elapsed_sec": elapsed,
            "script_sha12": _sha12(Path(__file__)),
        },
        "integrity": p0_info,
        "verdicts": verdicts,
        "summary_table": summary_rows,
        "diag0": {
            "win7_syms": sorted(win7_syms),
            "loss8_syms": sorted(loss8_syms),
            "funnel": funnel_res,
            "quintiles_routed_x0": _quintile_table(base_rtd, "tick_over_atr"),
            "quintiles_evo3_ds4": _quintile_table(base_evo, "tick_over_atr"),
        },
        "veto_diagnostics": veto_diags,
        "h1b_stretch_routed": _quintile_table(base_rtd, "e_stretch"),
        "h1b_stretch_evo3": _quintile_table(base_evo, "e_stretch"),
        "shadow_short_audit": shadow_short,
        "h2_2x2": {
            "routed_x0": h2_routed,
            "evo3_ds4": h2_evo,
        },
        "h4_breakdown": h4_rows,
        "suites": suites,
    }

    JSON_OUT.write_text(json.dumps(result_obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    md_text = _generate_markdown(result_obj)
    MD_OUT.write_text(md_text, encoding="utf-8")

    ok_num, missing_nums = verify_report_numbers_in_json(md_text, result_obj)
    result_obj["integrity"]["report_num_verify"] = bool(ok_num)
    result_obj["integrity"]["report_missing_numbers"] = list(missing_nums)
    JSON_OUT.write_text(json.dumps(result_obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    assert result_obj["integrity"]["report_num_verify"], f"Report number verify failed: {missing_nums}"

    print(f"[Run {RUN_ID}] ALL DONE in {elapsed}s! Verdicts: {verdicts}", flush=True)


if __name__ == "__main__":
    main()
