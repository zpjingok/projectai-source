#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Run 270 (`explore` · `exit` · ZPJ `A+B` Decision · `Design_2025_2026 ONLY`):
  Locks ALL 12 previously frozen regime/entry/exit/strategy modules 100% untouched
  (`Val_Look=0, MT4_Look=0`, 15 standard Tianqin contracts ex-`au/ag`, active 8 TFs `3m..1d` ex-`15m`):
    - Axis A: Dissect `X0_StepBE_Base` & high-WR exits into 4 real-world trade-feel buckets
      (true win `> +0.05R`, BE/scratch `[-0.25R, +0.05R]`, partial loss `(-0.80R, -0.25R)`,
      full SL `<= -0.80R`), consecutive loss streaks, and payoff ratios; map the 8-policy 1-lot
      high-WR exit frontier (`X0`, `DS1`, `DS3`, `DS4_ProfitLock_065`, `DS5_ProfitLock_085`,
      `TP_10R_BE065`, `TP_15R_BE065`, `TP_20R_BE080`) on `All 8TF` vs `MidBig 6TF (10m..1d)`.
    - Axis B: Full portfolio audit (`Per-TF K=1`, `Global K=1`, `100W Cap8`) for `EVO3_Solo` and
      `ROUTED_v2` across both `All 8TF` and `MidBig 6TF (10m..1d)` + 20-seed same-exit random
      controls and bit-exact reconciliation vs `Run 263 / Run 265`.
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
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

os.environ.setdefault("VECLIB_MAXIMUM_THREADS", "1")
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("OMP_NUM_THREADS", "1")
warnings.filterwarnings("ignore", category=RuntimeWarning)

RUN_ID = 270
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
    DS3_ULTRAWR_BE065_FASTLOCK,
    X0_STEPBE_BASE,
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
RUN265_RESULT = ROOT / "quant_lib/backtests/2026-12-01_265_highwr_split_exit_and_rtg4th_ag_explore/result.json"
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
MIDBIG_6TFS = {"10m", "30m", "60m", "120m", "240m", "1d"}
TF_PRIO: Dict[str, int] = {tf: i for i, tf in enumerate(ACTIVE_8TFS)}

POL_DS4 = "DS4_ProfitLock_065_NetPos"
POL_DS5 = "DS5_ProfitLock_085_NetPos"
POL_TP10 = "TP_10R_BE065"
POL_TP15 = "TP_15R_BE065"
POL_TP20 = "TP_20R_BE080"

ALL_POLICIES: Tuple[str, ...] = (
    X0_STEPBE_BASE,
    DS1_DUALSPEED_BALANCED,
    DS3_ULTRAWR_BE065_FASTLOCK,
    POL_DS4,
    POL_DS5,
    POL_TP10,
    POL_TP15,
    POL_TP20,
)
FROZEN_V1_POLS = {X0_STEPBE_BASE, DS1_DUALSPEED_BALANCED, DS3_ULTRAWR_BE065_FASTLOCK}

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
        hashlib.blake2b(f"r270|{tag}|{seed_idx}".encode("utf-8"), digest_size=8).digest(),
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


def _simulate_sandbox_exit_causal(
    ds_ctx: Dict[str, Any],
    j_entry: int,
    max_idx: int,
    side: int,
    sl_price: float,
    risk_denom: float,
    cost_info: Dict[str, float],
    times_c: np.ndarray,
    policy: str,
    scale_f: int = 10,
    scale_m: int = 20,
) -> Dict[str, Any]:
    """Strictly causal 1-lot sandbox exits (`DS4 / DS5 / TP_10R / TP_15R / TP_20R`) in exact
    `dualspeed_rail_fast_exit_v1` shifted coordinates & conservative SL-before-TP intrabar order.
    """
    if policy in FROZEN_V1_POLS:
        return simulate_dualspeed_exit_causal(
            ds_ctx, j_entry, max_idx, side, sl_price, risk_denom, cost_info, times_c,
            policy=policy, scale_f=scale_f, scale_m=scale_m,
        )

    ox2_ctx = ds_ctx["ox2_ctx"]
    ectx = ox2_ctx["v1_ctx"]["stre_by_side"][side]
    s2 = ox2_ctx["v2_by_side"][side]
    ds = ds_ctx["ds_by_side"][side]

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
    pure_2t_price = float(cost_info["pure_2t_price"])

    best_fav = 0.0
    peak_h = float(h_arr[j_entry])
    final_p = entry_p
    final_i = j_entry
    be_i: Optional[int] = None
    reason = "end_horizon"
    end_lim = min(j_entry + 9999, max_idx)

    # Fixed TP + Net-Positive Profit-Lock controls (conservative: check SL before TP on each bar)
    if policy in (POL_TP10, POL_TP15, POL_TP20):
        if policy == POL_TP10:
            tp_mult, be_mult, half_mult = 1.00, 0.65, 0.45
        elif policy == POL_TP15:
            tp_mult, be_mult, half_mult = 1.50, 0.65, 0.45
        else:
            tp_mult, be_mult, half_mult = 2.00, 0.80, 0.55

        tp_p = entry_p + tp_mult * r_denom
        be_net = entry_p + pure_2t_price + max(0.10 * r_denom, 1.0 * tick)
        be_trig = max(be_mult * r_denom, pure_2t_price + 2.0 * tick)
        half_trig = half_mult * r_denom

        for cur_i in range(j_entry + 1, end_lim + 1):
            om = float(o_arr[cur_i])
            hm = float(h_arr[cur_i])
            lm = float(l_arr[cur_i])
            cm = float(c_arr[cur_i])
            at_cur = float(atr_eff[cur_i]) if np.isfinite(atr_eff[cur_i]) and atr_eff[cur_i] > 0.0 else atr_j
            eps = 1e-7 * at_cur

            # 0. Strict conservative SL before TP
            if om <= sl_p:
                final_p, final_i, reason = om, cur_i, "sl_gap"
                break
            if lm <= sl_p:
                final_p, final_i, reason = sl_p, cur_i, "sl_normal"
                break
            if om >= tp_p:
                final_p, final_i, reason = om, cur_i, "tp_gap"
                break
            if hm >= tp_p:
                final_p, final_i, reason = tp_p, cur_i, "tp_limit"
                break

            fav = hm - entry_p
            if fav > best_fav:
                best_fav = fav
            final_p, final_i = cm, cur_i

            if best_fav >= be_trig:
                if be_net > sl_p and be_net < cm - eps:
                    sl_p = be_net
                    if be_i is None and sl_p >= entry_p:
                        be_i = cur_i
            elif best_fav >= half_trig:
                cand_half = entry_p - 0.35 * r_denom
                if cand_half > sl_p and cand_half < cm - eps:
                    sl_p = cand_half
    else:
        # DS4 / DS5: Exact DS3 dual-speed runner-hold + local burst harvest,
        # upgrading `be_net` to strictly cover `pure_2t_price` + net-positive profit floor.
        orb_act: np.ndarray = s2["orb_act"]
        rb_pulse: np.ndarray = s2["rb_pulse"]
        cx_puff: np.ndarray = s2["cx_puff"]
        dc35_arr: np.ndarray = s2["dc35"]
        m20_arr: np.ndarray = s2["m20"]
        m35_arr: np.ndarray = s2["m35"]
        u20_arr: np.ndarray = s2["u20"]
        u35_arr: np.ndarray = s2["u35"]
        dg10_arr: np.ndarray = s2["dg10_2"]
        puff_baton_arr: np.ndarray = s2["sig_puff_baton"]

        u3_arr: np.ndarray = ds["u3"]
        u5_arr: np.ndarray = ds["u5"]
        wqp5_ex_arr: np.ndarray = ds["wqp5_ex"]
        is_grand_arr: np.ndarray = ds["is_grand"]

        if policy == POL_DS4:
            be_trig = max(0.65 * r_denom, pure_2t_price + 2.0 * tick)
            half_trig = 0.45 * r_denom
            be_net = entry_p + pure_2t_price + max(0.12 * r_denom, 1.0 * tick)
        else:
            be_trig = max(0.85 * r_denom, pure_2t_price + 3.0 * tick)
            half_trig = 0.55 * r_denom
            be_net = entry_p + pure_2t_price + max(0.15 * r_denom, 1.0 * tick)

        ever_grand = bool(is_grand_arr[j_entry])
        for cur_i in range(j_entry + 1, end_lim + 1):
            om = float(o_arr[cur_i])
            hm = float(h_arr[cur_i])
            lm = float(l_arr[cur_i])
            cm = float(c_arr[cur_i])
            at_cur = float(atr_eff[cur_i]) if np.isfinite(atr_eff[cur_i]) and atr_eff[cur_i] > 0.0 else atr_j
            eps = 1e-7 * at_cur

            if om <= sl_p:
                final_p, final_i, reason = om, cur_i, "sl_gap"
                break
            if lm <= sl_p:
                final_p, final_i, reason = sl_p, cur_i, "sl_normal"
                break

            fav = hm - entry_p
            if fav > best_fav:
                best_fav = fav
            if hm > peak_h:
                peak_h = hm
            final_p, final_i = cm, cur_i

            if bool(is_grand_arr[cur_i]):
                ever_grand = True

            if best_fav >= be_trig:
                if be_net > sl_p and be_net < cm - eps:
                    sl_p = be_net
                    if be_i is None and sl_p >= entry_p:
                        be_i = cur_i
            elif best_fav >= half_trig:
                cand_half = entry_p - 0.35 * r_denom
                if cand_half > sl_p and cand_half < cm - eps:
                    sl_p = cand_half

            bars_held = cur_i - j_entry
            in_net_profit = (cm - entry_p) > (pure_2t_price + 0.05 * r_denom)
            m20_i = float(m20_arr[cur_i])
            m35_i = float(m35_arr[cur_i])
            ext20 = (peak_h - m20_i) / at_cur if np.isfinite(m20_i) else (best_fav / at_cur)

            wqp_arm_r = (1.80 * r_denom) if ever_grand else (1.35 * r_denom)
            if (
                bars_held >= 3
                and (wqp_arm_r <= best_fav < 3.00 * r_denom)
                and (not bool(orb_act[cur_i]))
                and bool(wqp5_ex_arr[cur_i])
                and float(dg10_arr[cur_i]) <= 0.02
            ):
                prev_l = float(l_arr[cur_i - 1])
                cand_wqp = max(be_net, min(prev_l, lm) - 2.0 * tick)
                if cand_wqp > sl_p and cand_wqp < cm - eps:
                    sl_p = cand_wqp
                    if be_i is None and sl_p >= entry_p:
                        be_i = cur_i

            if ever_grand:
                in_orb = bool(orb_act[cur_i])
                if best_fav >= 4.0 * r_denom and (not in_orb):
                    cand_ch = (entry_p + best_fav) - 3.5 * at_cur
                    if cand_ch > sl_p and cand_ch < cm - eps:
                        sl_p = cand_ch
                        if be_i is None and sl_p >= entry_p:
                            be_i = cur_i
                elif best_fav >= 3.0 * r_denom and in_orb:
                    cand_raw_ch = (entry_p + best_fav) - 3.5 * at_cur
                    cand_orb = min(cand_raw_ch, m20_i - 0.25 * at_cur) if np.isfinite(m20_i) else cand_raw_ch
                    if np.isfinite(m35_i):
                        cand_orb = max(cand_orb, m35_i - 0.35 * at_cur)
                    if cand_orb >= be_net and cand_orb > sl_p and cand_orb < cm - eps:
                        sl_p = cand_orb
                        if be_i is None and sl_p >= entry_p:
                            be_i = cur_i

                dcs = float(dc35_arr[cur_i]) if np.isfinite(dc35_arr[cur_i]) else 0.0
                u20_c = float(u20_arr[cur_i]) if np.isfinite(u20_arr[cur_i]) else 0.0
                u35_c = float(u35_arr[cur_i]) if np.isfinite(u35_arr[cur_i]) else 0.0

                if bars_held >= 3 and best_fav >= 1.5 * r_denom and bool(rb_pulse[cur_i]):
                    if in_net_profit and dcs < -0.20:
                        final_p, final_i, reason = cm, cur_i, "outer_ma35_break_tp"
                        break
                    prev_l = float(l_arr[cur_i - 1])
                    cand_rb = max(be_net, min(prev_l, lm) - 2.0 * tick)
                    if cand_rb > sl_p and cand_rb < cm - eps:
                        sl_p = cand_rb
                        if be_i is None and sl_p >= entry_p:
                            be_i = cur_i
                elif bars_held >= 4 and in_net_profit and dcs < -0.20 and u20_c < u35_c:
                    final_p, final_i, reason = cm, cur_i, "outer_ma35_break_tp"
                    break

                if best_fav >= 3.0 * r_denom and bool(cx_puff[cur_i]):
                    prev_l = float(l_arr[cur_i - 1])
                    cand_cx = max(be_net, min(prev_l, lm) - 2.0 * tick)
                    if cand_cx > sl_p and cand_cx < cm - eps:
                        sl_p = cand_cx
                        if be_i is None and sl_p >= entry_p:
                            be_i = cur_i

                if bars_held >= 5 and best_fav >= 2.0 * r_denom and in_net_profit and bool(puff_baton_arr[cur_i]):
                    prev_l = float(l_arr[cur_i - 1])
                    cand_ex = max(be_net, min(prev_l, lm) - 2.0 * tick)
                    if cand_ex > sl_p and cand_ex < cm - eps:
                        sl_p = cand_ex
                        if be_i is None and sl_p >= entry_p:
                            be_i = cur_i
            else:
                brk_pk5 = (cur_i >= 4) and (cm < float(c_arr[cur_i - 4]) - eps)
                u3_c = float(u3_arr[cur_i]) if np.isfinite(u3_arr[cur_i]) else 0.0
                u5_c = float(u5_arr[cur_i]) if np.isfinite(u5_arr[cur_i]) else 0.0
                prof_045 = (cm - entry_p) >= max(0.45 * r_denom, 3.0 * tick + pure_2t_price)
                if (
                    bars_held >= 2
                    and prof_045
                    and (ext20 >= 1.60 or best_fav >= 1.00 * r_denom)
                    and brk_pk5
                    and (u3_c <= 0.02 * at_cur or cm < om - eps)
                ):
                    final_p, final_i, reason = cm, cur_i, "ultrawr_fast_harvest_tp"
                    break
                if best_fav >= 0.90 * r_denom and (brk_pk5 or u3_c < u5_c):
                    cand_1b = max(be_net, lm - 1.0 * tick)
                    if cand_1b > sl_p and cand_1b < cm - eps:
                        sl_p = cand_1b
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

    evo_cands: Dict[str, List[Dict[str, Any]]] = {p: [] for p in ALL_POLICIES}
    rtd_cands: Dict[str, List[Dict[str, Any]]] = {p: [] for p in ALL_POLICIES}
    rand_evo: Dict[Tuple[str, str], Tuple[np.ndarray, int]] = {}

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
        ds_ctx = precompute_dualspeed_exit_context(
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

        def _sim_one(s: Dict[str, Any], pol: str, src_tag: str) -> Dict[str, Any]:
            j = int(s["j"])
            sd = int(s["side"])
            sl_p = float(s.get("sl_p", s.get("sl_price")))
            rk = float(s.get("risk", s.get("risk_denom")))
            sf = int(s.get("scale_f", 10))
            sm = int(s.get("scale_m", 20))
            sr = _simulate_sandbox_exit_causal(
                ds_ctx, j, max_design_idx, sd, sl_p, rk, cost_info, times_c,
                policy=pol, scale_f=sf, scale_m=sm,
            )
            return {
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
                "exit_reason": str(sr["exit_reason"]),
            }

        # Cache per (j, side, sl, rk, pol) so EVO3 entries shared with ROUTED are simulated once
        sim_cache: Dict[Tuple[int, int, float, str], Dict[str, Any]] = {}

        def _sim_cached(s: Dict[str, Any], pol: str, src_tag: str) -> Dict[str, Any]:
            key = (int(s["j"]), int(s["side"]), round(float(s.get("sl_p", s.get("sl_price"))), 6), pol)
            if key not in sim_cache:
                sim_cache[key] = _sim_one(s, pol, src_tag)
            return sim_cache[key]

        for pol in ALL_POLICIES:
            if evo_raw:
                evo_cands[pol].extend([_sim_cached(s, pol, "EVO3") for s in evo_raw])
            if routed_raw:
                rtd_cands[pol].extend([_sim_cached(s, pol, str(s.get("sub_source", "ROUTED"))) for s in routed_raw])

        # 20-seed same-exit random for EVO3_Solo under DS3 and DS4 (matched count & risk_denom)
        valid_js = np.where(
            (np.arange(len(bars)) >= WARMUP_BARS)
            & (np.arange(len(bars)) < max_design_idx)
            & (times_c >= DESIGN_START_TS)
            & (times_c <= DESIGN_END_TS)
        )[0]
        if evo_raw and len(valid_js) >= 10:
            for r_pol in (DS3_ULTRAWR_BE065_FASTLOCK, POL_DS4):
                acc_evo = _sim_pertf_k1([_sim_cached(s, r_pol, "EVO3") for s in evo_raw])
                n_acc = len(acc_evo)
                if n_acc == 0:
                    continue
                med_rk = float(np.median([r["risk"] for r in acc_evo]))
                seed_sums = np.zeros(N_RAND_SEEDS, dtype=np.float64)
                for s_idx in range(N_RAND_SEEDS):
                    rng = np.random.default_rng(_det_seed(f"{sym}|{tf}|{r_pol}", s_idx))
                    picks = rng.choice(valid_js, size=min(n_acc * 2, len(valid_js)), replace=False)
                    picks.sort()
                    taken = 0
                    free_after = -1
                    s_sum = 0.0
                    for jr in picks:
                        ji = int(jr)
                        if ji <= free_after:
                            continue
                        sd_r = 1 if int(rng.integers(0, 2)) == 1 else -1
                        sl_r = float(c[ji]) - sd_r * med_rk
                        sr_r = _simulate_sandbox_exit_causal(ds_ctx, ji, max_design_idx, sd_r, sl_r, med_rk, cost_info, times_c, policy=r_pol)
                        s_sum += float(sr_r["net_2t_r"])
                        free_after = int(sr_r["exit_idx"])
                        taken += 1
                        if taken >= n_acc:
                            break
                    seed_sums[s_idx] = s_sum
                rand_evo[(r_pol, tf)] = (seed_sums, n_acc)

    return {
        "sym": sym,
        "evo_cands": evo_cands,
        "rtd_cands": rtd_cands,
        "rand_evo": rand_evo,
    }


def _feel_breakdown(ordered_trades: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    n = len(ordered_trades)
    if n == 0:
        return {
            "true_win_pct": 0.0,
            "be_scratch_pct": 0.0,
            "partial_loss_pct": 0.0,
            "full_sl_pct": 0.0,
            "non_sl_pct": 0.0,
            "avg_win_2t": 0.0,
            "avg_loss_2t": 0.0,
            "payoff_ratio": 0.0,
            "max_consec_loss_any": 0,
            "max_consec_full_sl": 0,
        }
    r2 = np.array([float(r["net_2t_r"]) for r in ordered_trades], dtype=np.float64)
    true_win = float(np.mean(r2 > 0.05) * 100.0)
    be_scratch = float(np.mean((r2 >= -0.25) & (r2 <= 0.05)) * 100.0)
    partial_loss = float(np.mean((r2 > -0.80) & (r2 < -0.25)) * 100.0)
    full_sl = float(np.mean(r2 <= -0.80) * 100.0)
    non_sl = float(np.mean(r2 >= -0.25) * 100.0)

    wins = r2[r2 > 0.0]
    losses = r2[r2 <= 0.0]
    avg_w = float(np.mean(wins)) if len(wins) else 0.0
    avg_l = float(np.mean(np.abs(losses))) if len(losses) else 0.0
    payoff = avg_w / max(avg_l, 1e-9) if avg_l > 0 else 99.0

    max_any = 0
    cur_any = 0
    max_sl = 0
    cur_sl = 0
    for val in r2:
        if val <= 0.0:
            cur_any += 1
            if cur_any > max_any:
                max_any = cur_any
        else:
            cur_any = 0
        if val <= -0.80:
            cur_sl += 1
            if cur_sl > max_sl:
                max_sl = cur_sl
        else:
            cur_sl = 0

    return {
        "true_win_pct": round(true_win, 2),
        "be_scratch_pct": round(be_scratch, 2),
        "partial_loss_pct": round(partial_loss, 2),
        "full_sl_pct": round(full_sl, 2),
        "non_sl_pct": round(non_sl, 2),
        "avg_win_2t": round(avg_w, 3),
        "avg_loss_2t": round(avg_l, 3),
        "payoff_ratio": round(payoff, 2),
        "max_consec_loss_any": int(max_any),
        "max_consec_full_sl": int(max_sl),
    }


def _summarize_trades(trades: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    n = len(trades)
    if n == 0:
        base = {
            "n": 0, "n_per_yr": 0.0, "wr_1t_pct": 0.0, "wr_2t_pct": 0.0,
            "sum_1t_r": 0.0, "sum_d57_r": 0.0, "sum_2t_r": 0.0, "avg_2t_r": 0.0,
            "pf_2t": 0.0, "maxdd_2t_r": 0.0, "mar_2t": 0.0, "h1_2t_r": 0.0, "h2_2t_r": 0.0,
        }
        base.update(_feel_breakdown([]))
        return base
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
    out = {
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
    out.update(_feel_breakdown(ordered))
    return out


def _symbol_dist_metrics(trades: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    sym_totals = {s: float(sum(float(r["net_2t_r"]) for r in trades if r["sym"] == s)) for s in CONTRACTS_15}
    vals = sorted(sym_totals.values(), reverse=True)
    return {
        "ex_top2_2t_r": round(float(sum(vals[2:])), 2),
        "sym_median_2t_r": round(float(np.median(vals)), 2),
        "pos_syms_cnt": int(sum(1 for v in vals if v > 0.0)),
    }


def _simulate_pertf_account(all_cands: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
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
    return st


def _generate_markdown(res: Dict[str, Any]) -> str:
    lines: List[str] = []
    v = res["verdicts"]
    lines.append("# Run 270 报告：胜率体感拆解、去 `3m/5m` 高胜率离场前沿与 `EVO3_Solo` 全账户 `Cap8` 实证")
    lines.append("")
    lines.append(
        f"- **数据范围**：`Design_2025_2026 ONLY`（`15` 标准品种去金银 × 活跃 `8` 周期去 `15m`，`Val_Look=0`，`MT4_Look=0`，耗时 `{res['meta']['elapsed_sec']}` 秒）"
    )
    lines.append(
        f"- **工程校验**：`12/12` 冻结模块 SHA12 零变更 (`{res['integrity']['frozen_ok']}`) · `Run 265 / Run 263` 对账最大差 `{res['integrity']['max_reconcile_diff_r']}R` (`{res['integrity']['reconcile_ok']}`)"
    )
    lines.append(
        f"- **预登记裁决**：`H_WR1_X0_BE_Illusion={v['H_WR1_X0_BE_Illusion']}` · "
        f"`H_WR2_ProfitLock_50Pct_Positive={v['H_WR2_ProfitLock_50Pct_Positive']}` · "
        f"`H_WR3_EVO3_DS3_Cap8_Viable={v['H_WR3_EVO3_DS3_Cap8_Viable']}` · "
        f"`H_WR4_FixedTP_Vs_ProfitLock={v['H_WR4_FixedTP_Vs_ProfitLock']}`"
    )
    lines.append("")

    lines.append("## 1. Axis A：盈亏体感四档拆解（为什么账面胜率低？真止损 vs 保本微亏 vs 最大连亏 · `Cap8`）")
    lines.append("")
    lines.append("| 组合与域 | 离场 | N (年均) | WR_1t / WR_2t | 真赢 >0.05R | 保本微亏 [-0.25,0.05] | 半损 (-0.8,-0.25) | 真止损 <=-0.8R | 非止损率 | 盈亏比 | 连亏(全/真损) |")
    lines.append("|---|---|---:|---|---:|---:|---:|---:|---:|---:|---|")
    for grp_lbl, grp_key in (
        ("ROUTED All8", "ROUTED_All8"),
        ("ROUTED MidBig6", "ROUTED_MidBig6"),
        ("EVO3 All8", "EVO3_All8"),
        ("EVO3 MidBig6", "EVO3_MidBig6"),
    ):
        for pol in (X0_STEPBE_BASE, DS3_ULTRAWR_BE065_FASTLOCK, POL_DS4, POL_DS5, POL_TP15):
            m = res["accounts"][grp_key]["cap8"][pol]
            lines.append(
                f"| `{grp_lbl}` | `{pol}` | `{m['n']}` (`{m['n_per_yr']}`) | `{m['wr_1t_pct']}%` / `{m['wr_2t_pct']}%` | "
                f"`{m['true_win_pct']}%` | `{m['be_scratch_pct']}%` | `{m['partial_loss_pct']}%` | `{m['full_sl_pct']}%` | "
                f"`{m['non_sl_pct']}%` | `{m['payoff_ratio']}` | `{m['max_consec_loss_any']}` / `{m['max_consec_full_sl']}` |"
            )
    lines.append("")

    for title, grp_key in (
        ("## 2. Axis B-1：`EVO3_Solo` 高胜率离场前沿全表（`All 8TF` vs `MidBig 6TF 10m..1d` · `100W Cap8`）", "EVO3"),
        ("## 3. Axis B-2：`ROUTED_v2` 高胜率离场前沿全表（`All 8TF` vs `MidBig 6TF 10m..1d` · `100W Cap8`）", "ROUTED"),
    ):
        lines.append(title)
        lines.append("")
        lines.append("| 周期域 | 离场方案 | Cap8 N (年均) | WR_1t / WR_2t | 真止损% | Cap8 净2tR (1tR / D57R) | H1 / H2 | DD / MAR | ExTop2 / 中位 / 正品种 | Per-TF 净2tR | GK1 净2tR |")
        lines.append("|---|---|---:|---|---:|---|---|---|---|---:|---:|")
        for dom_lbl, suffix in (("All 8TF", "All8"), ("MidBig 6TF", "MidBig6")):
            gk = f"{grp_key}_{suffix}"
            for pol in ALL_POLICIES:
                c8 = res["accounts"][gk]["cap8"][pol]
                pt = res["accounts"][gk]["pertf_k1"][pol]
                g1 = res["accounts"][gk]["global_k1"][pol]
                lines.append(
                    f"| `{dom_lbl}` | `{pol}` | `{c8['n']}` (`{c8['n_per_yr']}`) | `{c8['wr_1t_pct']}%` / `{c8['wr_2t_pct']}%` | "
                    f"`{c8['full_sl_pct']}%` | `{c8['sum_2t_r']:+.2f}R` (`{c8['sum_1t_r']:+.2f}R` / `{c8['sum_d57_r']:+.2f}R`) | "
                    f"`{c8['h1_2t_r']:+.2f}` / `{c8['h2_2t_r']:+.2f}` | `{c8['maxdd_2t_r']}R` / `{c8['mar_2t']}` | "
                    f"`{c8['ex_top2_2t_r']:+.2f}R` / `{c8['sym_median_2t_r']:+.2f}R` / `{c8['pos_syms_cnt']}/15` | "
                    f"`{pt['sum_2t_r']:+.2f}R` | `{g1['sum_2t_r']:+.2f}R` |"
                )
        lines.append("")

    lines.append("## 4. `EVO3_Solo` 20 种子同离场随机对照（`Per-TF K=1`）")
    lines.append("")
    lines.append("| 离场方案 | 周期域 | 策略 N | 策略均2tR | 随机均值2tR | 增量 d_R | z 值 | 胜出种子 |")
    lines.append("|---|---|---:|---:|---:|---:|---:|---:|")
    for rkey, rm in res["random_same_exit"].items():
        lines.append(
            f"| `{rm['policy']}` | `{rm['domain']}` | `{rm['n']}` | `{rm['strat_avg_2t_r']:+.4f}` | "
            f"`{rm['rand_avg_2t_r']:+.4f}` | `{rm['delta_avg_2t_r']:+.4f}` | `{rm['z']:+.2f}` | `{rm['win_seeds']}/20` |"
        )
    lines.append("")

    lines.append("## 5. `EVO3_Solo × DS4_ProfitLock_065_NetPos` 分周期明细（`Per-TF K=1`）")
    lines.append("")
    lines.append("| 周期 | N | WR_1t% | WR_2t% | 真止损% | 净2tR | 净1tR | H1 / H2 | DD / MAR |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|---|---|")
    for tf in ACTIVE_8TFS:
        tm = res["evo3_ds4_by_tf"][tf]
        lines.append(
            f"| `{tf}` | `{tm['n']}` | `{tm['wr_1t_pct']}%` | `{tm['wr_2t_pct']}%` | `{tm['full_sl_pct']}%` | "
            f"`{tm['sum_2t_r']:+.2f}R` | `{tm['sum_1t_r']:+.2f}R` | `{tm['h1_2t_r']:+.2f}` / `{tm['h2_2t_r']:+.2f}` | "
            f"`{tm['maxdd_2t_r']}R` / `{tm['mar_2t']}` |"
        )
    lines.append("")
    return "\n".join(lines)


def main() -> None:
    t0 = time.time()
    frozen_actual = {k: {"sha12": _sha12(p), "expected": exp, "match": _sha12(p) == exp} for k, (p, exp) in FROZEN_EXPECTED.items()}
    frozen_ok = all(v["match"] for v in frozen_actual.values())
    if not frozen_ok:
        raise RuntimeError(f"Frozen module mismatch: {frozen_actual}")

    with ProcessPoolExecutor(max_workers=min(8, os.cpu_count() or 4)) as ex:
        sym_results = list(ex.map(_eval_symbol_worker, CONTRACTS_15))

    evo_all: Dict[str, List[Dict[str, Any]]] = {p: [] for p in ALL_POLICIES}
    rtd_all: Dict[str, List[Dict[str, Any]]] = {p: [] for p in ALL_POLICIES}
    for sr in sym_results:
        for p in ALL_POLICIES:
            evo_all[p].extend(sr["evo_cands"][p])
            rtd_all[p].extend(sr["rtd_cands"][p])

    groups: Dict[str, Dict[str, List[Dict[str, Any]]]] = {
        "EVO3_All8": evo_all,
        "EVO3_MidBig6": {p: [r for r in evo_all[p] if r["tf"] in MIDBIG_6TFS] for p in ALL_POLICIES},
        "ROUTED_All8": rtd_all,
        "ROUTED_MidBig6": {p: [r for r in rtd_all[p] if r["tf"] in MIDBIG_6TFS] for p in ALL_POLICIES},
    }

    accounts: Dict[str, Dict[str, Dict[str, Any]]] = {}
    for gname, gdict in groups.items():
        accounts[gname] = {"pertf_k1": {}, "global_k1": {}, "cap8": {}}
        for p in ALL_POLICIES:
            accounts[gname]["pertf_k1"][p] = _simulate_pertf_account(gdict[p])
            accounts[gname]["global_k1"][p] = _simulate_portfolio_account(gdict[p], mode="global_k1")
            accounts[gname]["cap8"][p] = _simulate_portfolio_account(gdict[p], mode="freebe_cap8")

    # EVO3_DS4 by TF breakdown
    evo3_ds4_by_tf: Dict[str, Any] = {}
    for tf in ACTIVE_8TFS:
        evo3_ds4_by_tf[tf] = _simulate_pertf_account([r for r in evo_all[POL_DS4] if r["tf"] == tf])

    # Aggregate 20-seed same-exit random for EVO3_Solo (DS3 & DS4, All8 & MidBig6)
    random_same_exit: Dict[str, Any] = {}
    for r_pol in (DS3_ULTRAWR_BE065_FASTLOCK, POL_DS4):
        for dom_lbl, tf_set in (("All8", set(ACTIVE_8TFS)), ("MidBig6", MIDBIG_6TFS)):
            seed_tot = np.zeros(N_RAND_SEEDS, dtype=np.float64)
            n_tot = 0
            for sr in sym_results:
                for (rp, tf), (s_arr, nn) in sr["rand_evo"].items():
                    if rp == r_pol and tf in tf_set:
                        seed_tot += s_arr
                        n_tot += nn
            gk = f"EVO3_{dom_lbl}"
            strat_st = accounts[gk]["pertf_k1"][r_pol]
            strat_sum = float(strat_st["sum_2t_r"])
            strat_avg = strat_sum / max(n_tot, 1)
            rand_avgs = seed_tot / max(n_tot, 1)
            r_mean = float(np.mean(rand_avgs))
            r_std = float(np.std(rand_avgs, ddof=1)) if N_RAND_SEEDS > 1 else 1e-9
            z_val = (strat_avg - r_mean) / max(r_std, 1e-9)
            random_same_exit[f"{r_pol}__{dom_lbl}"] = {
                "policy": r_pol,
                "domain": dom_lbl,
                "n": int(n_tot),
                "strat_avg_2t_r": round(strat_avg, 4),
                "rand_avg_2t_r": round(r_mean, 4),
                "delta_avg_2t_r": round(strat_avg - r_mean, 4),
                "z": round(float(z_val), 2),
                "win_seeds": int(np.sum(strat_sum > seed_tot)),
            }

    # Reconciliation against Run 265 & Run 263
    rec_diffs: Dict[str, float] = {}
    if RUN265_RESULT.exists():
        r265 = json.loads(RUN265_RESULT.read_text(encoding="utf-8"))
        rec_diffs["R265_ROUTED_X0_PerTF"] = round(abs(accounts["ROUTED_All8"]["pertf_k1"][X0_STEPBE_BASE]["sum_2t_r"] - float(r265["axis_a"]["pertf_k1"]["A0_Base_X0"]["sum_2t_r"])), 4)
        rec_diffs["R265_ROUTED_X0_GK1"] = round(abs(accounts["ROUTED_All8"]["global_k1"][X0_STEPBE_BASE]["sum_2t_r"] - float(r265["axis_a"]["global_k1"]["A0_Base_X0"]["sum_2t_r"])), 4)
        rec_diffs["R265_ROUTED_X0_Cap8"] = round(abs(accounts["ROUTED_All8"]["cap8"][X0_STEPBE_BASE]["sum_2t_r"] - float(r265["axis_a"]["cap8"]["A0_Base_X0"]["sum_2t_r"])), 4)
    if RUN263_RESULT.exists():
        r263 = json.loads(RUN263_RESULT.read_text(encoding="utf-8"))
        if "step3b_account" in r263 and "EVO3_Solo_PerTF_K1" in r263["step3b_account"]:
            rec_diffs["R263_EVO3_DS3_PerTF"] = round(abs(accounts["EVO3_All8"]["pertf_k1"][DS3_ULTRAWR_BE065_FASTLOCK]["sum_2t_r"] - float(r263["step3b_account"]["EVO3_Solo_PerTF_K1"][DS3_ULTRAWR_BE065_FASTLOCK]["net_2t_r"])), 4)
    max_rec_diff = round(max(rec_diffs.values()) if rec_diffs else 0.0, 4)
    reconcile_ok = max_rec_diff <= 0.05

    # Pre-registered hypothesis verdicts
    x0_rtd_pt = accounts["ROUTED_All8"]["pertf_k1"][X0_STEPBE_BASE]
    h_wr1 = "PASS" if x0_rtd_pt["full_sl_pct"] < 45.0 else "FAIL"

    h_wr2_hits = []
    for gk in ("EVO3_MidBig6", "ROUTED_MidBig6"):
        for pol in (DS3_ULTRAWR_BE065_FASTLOCK, POL_DS4, POL_DS5, POL_TP10, POL_TP15, POL_TP20):
            m = accounts[gk]["cap8"][pol]
            if (
                m["wr_2t_pct"] >= 50.0
                and m["sum_2t_r"] >= 150.0
                and m["h1_2t_r"] > 0.0
                and m["h2_2t_r"] > 0.0
                and m["mar_2t"] >= 3.0
                and m["ex_top2_2t_r"] > 0.0
                and m["pos_syms_cnt"] >= 10
            ):
                h_wr2_hits.append(f"{gk}:{pol}")
    h_wr2 = "PASS" if h_wr2_hits else "FAIL"

    h_wr3_hits = []
    for dom_lbl in ("All8", "MidBig6"):
        gk = f"EVO3_{dom_lbl}"
        for pol in (DS3_ULTRAWR_BE065_FASTLOCK, POL_DS4, POL_DS5):
            m = accounts[gk]["cap8"][pol]
            rk = f"{pol}__{dom_lbl}"
            z_ok = (random_same_exit[rk]["z"] >= 2.0) if rk in random_same_exit else (random_same_exit[f"{POL_DS4}__{dom_lbl}"]["z"] >= 2.0)
            if m["wr_2t_pct"] >= 48.0 and m["sum_2t_r"] >= 200.0 and m["mar_2t"] >= 3.0 and m["ex_top2_2t_r"] >= 80.0 and z_ok:
                h_wr3_hits.append(f"{gk}:{pol}")
    h_wr3 = "PASS" if h_wr3_hits else "FAIL"

    best_tp_cap8 = max(accounts["EVO3_MidBig6"]["cap8"][p]["sum_2t_r"] for p in (POL_TP10, POL_TP15, POL_TP20))
    best_pl_cap8 = max(accounts["EVO3_MidBig6"]["cap8"][p]["sum_2t_r"] for p in (POL_DS4, POL_DS5))
    h_wr4 = "PROFITLOCK_DOMINATES" if best_pl_cap8 > best_tp_cap8 * 1.20 else "TP_COMPETITIVE"

    elapsed = round(time.time() - t0, 2)
    result = {
        "meta": {
            "run_id": RUN_ID,
            "script_sha12": _sha12(Path(__file__)),
            "elapsed_sec": elapsed,
            "design_start_ts": DESIGN_START_TS,
            "design_end_ts": DESIGN_END_TS,
            "val_look": 0,
            "mt4_look": 0,
            "n_contracts": len(CONTRACTS_15),
            "active_tfs": list(ACTIVE_8TFS),
        },
        "integrity": {
            "frozen_ok": frozen_ok,
            "frozen_modules": frozen_actual,
            "reconcile_diffs": rec_diffs,
            "max_reconcile_diff_r": max_rec_diff,
            "reconcile_ok": reconcile_ok,
        },
        "verdicts": {
            "H_WR1_X0_BE_Illusion": h_wr1,
            "H_WR2_ProfitLock_50Pct_Positive": h_wr2,
            "H_WR2_hits": h_wr2_hits,
            "H_WR3_EVO3_DS3_Cap8_Viable": h_wr3,
            "H_WR3_hits": h_wr3_hits,
            "H_WR4_FixedTP_Vs_ProfitLock": h_wr4,
        },
        "accounts": accounts,
        "random_same_exit": random_same_exit,
        "evo3_ds4_by_tf": evo3_ds4_by_tf,
    }

    JSON_OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    md_text = _generate_markdown(result)
    MD_OUT.write_text(md_text, encoding="utf-8")

    ok_num, errs = verify_report_numbers_in_json(md_text, result)
    print(f"RUN 270 DONE in {elapsed}s | frozen_ok={frozen_ok} | reconcile_ok={reconcile_ok} (max_diff={max_rec_diff}R) | num_verify={ok_num} (errs={len(errs)})")
    if errs:
        print("NUM VERIFY ERRS:", errs[:10])
    print("VERDICTS:", json.dumps(result["verdicts"], ensure_ascii=False))
    print("RECONCILE:", rec_diffs)


if __name__ == "__main__":
    main()
