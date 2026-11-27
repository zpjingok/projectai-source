#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""
Run 238 (Explore · D-78 Gate 3 Exit Study): Post-Entry Early Drag + Micro 3-Wave Danger-K + MA20 Stall Exit
on Locked `cand_scurve_evo2_full_routed_v2` (`Design_2025_2026 ONLY` · `Val_Look=0, MT4_Look=0`).

Zero `MA100/175/300` (`big_ma_background`), zero calendar-time parameters (`D-75`), zero edits to frozen modules.

Usage:
    .venv/bin/python quant_lib/backtests/2026-11-26_238_drag_dangerk_ma20_stall_exit_ag_explore/run238_drag_dangerk_ma20_stall_exit.py --smoke
    .venv/bin/python quant_lib/backtests/2026-11-26_238_drag_dangerk_ma20_stall_exit_ag_explore/run238_drag_dangerk_ma20_stall_exit.py
"""
from __future__ import annotations

import argparse
import ast
import datetime as dt
import hashlib
import json
import math
import multiprocessing as mp
import os
import subprocess
import sys
import time
import warnings
from pathlib import Path
from typing import Any, Dict, List, Sequence, Tuple

import numpy as np

warnings.filterwarnings("ignore", category=RuntimeWarning)

RUN_ID = 238
RUN_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = RUN_DIR.parents[2]

R171_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-21_171_ma102035_duckhead_r4_ag_explore"
R172_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-21_172_duckhead_f3_f4_pnl_diag_ag_explore"
R189_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-23_189_scurve_3branch_ablation_ag_explore"
R227_DIR = PROJECT_ROOT / "quant_lib/backtests/2026-11-26_227_scurve_evo2_gate3_exit_pk_ag_explore"
R233_DIR = PROJECT_ROOT / "quant_lib/backtests/2026-11-26_233_evo2_f7b6_regime_gate_bt_ag_explore"

for _p in (PROJECT_ROOT, PROJECT_ROOT / "research-ui", PROJECT_ROOT / "live_monitor", R171_DIR, R172_DIR, R189_DIR, R227_DIR, R233_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import data_adapter  # noqa: E402
from e08_backtest.core_v1.report import build_core_manifest, verify_report_numbers_in_json  # noqa: E402
import run171_ma102035_duckhead_r4_explore as r171  # noqa: E402
import run172_duckhead_f3_f4_pnl_diag_explore as r172  # noqa: E402
import run189_scurve_3branch_ablation_explore as r189  # noqa: E402
import run227_scurve_evo2_gate3_exit_pk as r227  # noqa: E402
import run233_evo2_f7b6_regime_gate_bt as r233  # noqa: E402

from quant_lib.entries.s_curve import scurve_evolved_v2 as evo2  # noqa: E402
from quant_lib.exits.ma5_exhaust import v2_unified_fsm as uf_fsm  # noqa: E402
from quant_lib.exits.parabolic_danger_k import v1 as pdk  # noqa: E402
from quant_lib.exits.scurve_tier_routed_exit import v1 as stre  # noqa: E402
from quant_lib.regimes.kline_primitives import two_bar_k as tbk  # noqa: E402
from quant_lib.regimes.multi_ma_s_fsm import v5_ignition_refined as mma_v5  # noqa: E402
from quant_lib.strategies import scurve_evo2_full_routed_5m_1d_v1 as strat_full_v1  # noqa: E402
from quant_lib.strategies import scurve_evo2_full_routed_5m_1d_v2 as strat_full_v2  # noqa: E402
from quant_lib.strategies import scurve_evolved_v2_routed_v1 as strat_routed  # noqa: E402

DESIGN_START = r189.DESIGN_START
DESIGN_START_TS = r189.DESIGN_START_TS
DATA_CUTOFF = r189.DATA_CUTOFF
CUTOFF_TS = r189.CUTOFF_TS
SPLIT_2026_TS = r189.SPLIT_2026_TS
UNIVERSE_15: Tuple[str, ...] = tuple(r189.UNIVERSE_15)
U_GATE2_TICKS = float(r189.U_GATE2_TICKS)

TFS_8: Tuple[str, ...] = r233.TFS_8
PARENT_TFS: Tuple[str, ...] = r233.PARENT_TFS
ALL_LOAD_TFS: Tuple[str, ...] = r233.ALL_LOAD_TFS
TF_RANK: Dict[str, int] = dict(r233.TF_RANK)
BAND_WIDE_LO = float(strat_full_v2.BAND_WIDE_LO)
BAND_WIDE_HI = float(strat_full_v2.BAND_WIDE_HI)
PORTFOLIO_CAP_FREEBE = r233.PORTFOLIO_CAP_FREEBE

OVERLAY_MODES: Tuple[str, ...] = (
    "NONE",
    "X1c_Close",
    "X1r_Ratchet2B",
    "X2c_Close",
    "X2r_Ratchet2B",
    "X3c_Close",
    "X3r_Ratchet2B",
    "X4c_Close",
    "X4r_Ratchet2B",
    "X5c_Close",
)

# (model_id, gold_ek, tb_ek)
MODEL_SPECS: Tuple[Tuple[str, str, str], ...] = (
    ("X0_Base", "NONE", "NONE"),
    ("X1c_All", "X1c_Close", "X1c_Close"),
    ("X1r_All", "X1r_Ratchet2B", "X1r_Ratchet2B"),
    ("X1c_GoldOnly", "X1c_Close", "NONE"),
    ("X1r_GoldOnly", "X1r_Ratchet2B", "NONE"),
    ("X1c_TierBOnly", "NONE", "X1c_Close"),
    ("X1r_TierBOnly", "NONE", "X1r_Ratchet2B"),
    ("X2c_All", "X2c_Close", "X2c_Close"),
    ("X2r_All", "X2r_Ratchet2B", "X2r_Ratchet2B"),
    ("X3c_All", "X3c_Close", "X3c_Close"),
    ("X3r_All", "X3r_Ratchet2B", "X3r_Ratchet2B"),
    ("X4c_All", "X4c_Close", "X4c_Close"),
    ("X4r_All", "X4r_Ratchet2B", "X4r_Ratchet2B"),
    ("X5c_All", "X5c_Close", "X5c_Close"),
)

KEY_PORTFOLIO_MODELS: Tuple[str, ...] = (
    "X0_Base",
    "X1c_All",
    "X1r_All",
    "X1c_GoldOnly",
    "X1r_GoldOnly",
    "X2c_All",
    "X2r_All",
    "X3c_All",
    "X3r_All",
    "X4c_All",
    "X4r_All",
    "X5c_All",
)


def _sha12(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()[:12]


def _run_unittest(module_dotted: str) -> int:
    proc = subprocess.run(
        [sys.executable, "-m", "unittest", module_dotted],
        cwd=str(PROJECT_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    ran = 0
    for ln in (proc.stderr + "\n" + proc.stdout).splitlines():
        if ln.startswith("Ran ") and " test" in ln:
            try:
                ran = int(ln.split()[1])
            except Exception:
                pass
    assert proc.returncode == 0 and ran > 0, f"Tests failed for {module_dotted}:\n{proc.stderr}\n{proc.stdout}"
    return int(ran)


def _run_unittest_dir(test_dir: str) -> int:
    proc = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", test_dir, "-p", "test_*.py"],
        cwd=str(PROJECT_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    ran = 0
    for ln in (proc.stderr + "\n" + proc.stdout).splitlines():
        if ln.startswith("Ran ") and " test" in ln:
            try:
                ran = int(ln.split()[1])
            except Exception:
                pass
    assert proc.returncode == 0 and ran > 0, f"Tests failed for {test_dir}:\n{proc.stderr}\n{proc.stdout}"
    return int(ran)


def _is_gold_rec(rec: Dict[str, Any]) -> bool:
    return int(rec["evo_tier"]) in (evo2.EVO_TIER_A_V2_ALIGNED, evo2.EVO_TIER_C_IT_REFINED)


def _apply_2b_ratchet(
    sl_p: float,
    be_i: int | None,
    cur_i: int,
    l_arr: np.ndarray,
    lm: float,
    cm: float,
    be_net: float,
    entry_p: float,
    tick: float,
) -> Tuple[float, int | None, bool]:
    prev_l = float(l_arr[cur_i - 1])
    base_2b = min(prev_l, lm) - 2.0 * tick
    cand_r = max(be_net, base_2b) if be_net < cm else base_2b
    armed = False
    if cand_r > sl_p and cand_r < cm:
        sl_p = cand_r
        armed = True
        if be_i is None and sl_p >= entry_p:
            be_i = cur_i
    return sl_p, be_i, armed


def simulate_drag_dk_ma20_exit_causal(
    ectx: dict[str, Any],
    j_entry: int,
    max_idx: int,
    side: int,
    sl_price: float,
    risk_denom: float,
    cost_info: dict[str, float],
    times_c: np.ndarray,
    *,
    base_exit_mode: str,
    policy: str,
    scale_f: int,
    scale_m: int,
    overlay_mode: str = "NONE",
    pdk_mask: np.ndarray | None = None,
    uf_s4_mask: np.ndarray | None = None,
    opp_tb2_raw_mask: np.ndarray | None = None,
) -> dict[str, Any]:
    """Causal exit simulator identical to `stre.simulate_tier_routed_exit_causal` when `overlay_mode=='NONE'`."""
    if overlay_mode not in OVERLAY_MODES:
        raise ValueError(f"Unsupported overlay_mode={overlay_mode!r}")

    tick = float(cost_info["tick"])
    r_denom = max(float(risk_denom), tick)
    p0 = float(ectx["p0"])

    o_arr: np.ndarray = ectx["o0_m"]
    h_arr: np.ndarray = ectx["h0_m"]
    l_arr: np.ndarray = ectx["l0_m"]
    c_arr: np.ndarray = ectx["c0_m"]
    atr_eff: np.ndarray = ectx["atr_eff"]

    atr_j = float(atr_eff[j_entry]) if np.isfinite(atr_eff[j_entry]) and atr_eff[j_entry] > 0.0 else 1.0
    sl_p = (float(sl_price) - p0) if side == 1 else (p0 - float(sl_price))
    entry_p = float(c_arr[j_entry])
    be_net = entry_p + max(0.15 * r_denom, 2.0 * tick)
    pure_2t_price = float(cost_info["pure_2t_price"])
    use_stepbe = base_exit_mode == "StepBE_No48"

    is_sd = policy in ("SD1_StallDiv_Close", "SD2_StallDiv_Ratchet")
    is_tb_stall = policy in ("TB1_Bar10_StallClose", "TB1r_Bar10_StallRatchet")

    ma_10 = ectx["ma_by_p"][10]
    ut_10 = ectx["ut_by_p"][10]
    ut_20 = ectx["ut_by_p"][20]
    ma_f = ectx["ma_by_p"][int(scale_f)]
    ut_m = ectx["ut_by_p"][int(scale_m)]

    best_fav = 0.0
    final_p = entry_p
    final_i = j_entry
    be_i: int | None = None
    reason = "end_horizon"
    had_policy_armed = False

    pk_ut10 = float(ut_10[j_entry]) if np.isfinite(ut_10[j_entry]) else 0.0
    pk_ut20 = float(ut_20[j_entry]) if np.isfinite(ut_20[j_entry]) else 0.0
    stalled_ma10 = False
    fav_at_stall = 0.0

    # Pre-3R Drag + Wave-3 + Danger-K + MA20 decel FSM state (strictly causal)
    direct_clean = False
    early_drag = False
    min_lm_so_far = entry_p
    pk_ut20_post = float(ut_20[j_entry]) if np.isfinite(ut_20[j_entry]) else 0.0
    danger_i = -1
    w3_danger_i = -1
    nodrag_danger_i = -1
    opp_bars_post = 0
    w1_lo_idx = max(0, j_entry - 20)
    w1_ext = float(np.max(h_arr[w1_lo_idx : j_entry + 1])) if j_entry >= 0 else entry_p

    end_lim = min(j_entry + 9999, max_idx)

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
        if lm < min_lm_so_far:
            min_lm_so_far = lm
        if cm < om:
            opp_bars_post += 1
        final_p, final_i = cm, cur_i

        if use_stepbe:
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

        bars_held = cur_i - j_entry
        in_net_profit = (cm - entry_p) > pure_2t_price

        if policy != "Base":
            if is_sd:
                u10_cur = float(ut_10[cur_i]) if np.isfinite(ut_10[cur_i]) else 0.0
                u10_prev = float(ut_10[cur_i - 1]) if np.isfinite(ut_10[cur_i - 1]) else u10_cur
                u20_cur = float(ut_20[cur_i]) if np.isfinite(ut_20[cur_i]) else 0.0
                if u10_cur > pk_ut10:
                    pk_ut10 = u10_cur
                if u20_cur > pk_ut20:
                    pk_ut20 = u20_cur

                if stalled_ma10 and pk_ut10 > 0.0 and u10_cur >= 0.75 * pk_ut10:
                    stalled_ma10 = False

                if (not stalled_ma10) and bars_held >= 20 and best_fav >= 3.0 * r_denom and pk_ut10 >= 1.25:
                    if u10_cur <= 0.35 * pk_ut10:
                        stalled_ma10 = True
                        fav_at_stall = best_fav
                        had_policy_armed = True

                if stalled_ma10:
                    m10_cur = float(ma_10[cur_i])
                    dc10 = (cm - m10_cur) / at_cur if np.isfinite(m10_cur) else 0.0
                    div_hit = (
                        (best_fav > fav_at_stall)
                        and (dc10 >= 0.80)
                        and in_net_profit
                        and (u10_cur < 0.60 * pk_ut10)
                        and (u10_cur <= u10_prev)
                        and (u20_cur < pk_ut20)
                    )
                    if div_hit:
                        if policy == "SD1_StallDiv_Close":
                            final_p, final_i, reason = cm, cur_i, "ma10_stall_div_tp"
                            break
                        prev_l = float(l_arr[cur_i - 1])
                        cand_r = max(be_net, min(prev_l, lm) - 2.0 * tick)
                        if cand_r > sl_p and cand_r < cm:
                            sl_p = cand_r
                            if be_i is None and sl_p >= entry_p:
                                be_i = cur_i

            elif is_tb_stall and bars_held >= 10:
                um_cur = float(ut_m[cur_i]) if np.isfinite(ut_m[cur_i]) else 0.0
                if um_cur < 0.35:
                    had_policy_armed = True
                    mf_cur = float(ma_f[cur_i])
                    if policy == "TB1_Bar10_StallClose":
                        if in_net_profit and np.isfinite(mf_cur) and (cm < mf_cur):
                            final_p, final_i, reason = cm, cur_i, "tierb_bar10_stall_tp"
                            break
                        if best_fav >= 1.0 * r_denom and be_net > sl_p and be_net < cm:
                            sl_p = be_net
                            if be_i is None:
                                be_i = cur_i
                    elif policy == "TB1r_Bar10_StallRatchet":
                        if best_fav >= 1.0 * r_denom:
                            prev_l = float(l_arr[cur_i - 1])
                            cand_r = max(be_net, min(prev_l, lm) - 2.0 * tick)
                            if cand_r > sl_p and cand_r < cm:
                                sl_p = cand_r
                                if be_i is None and sl_p >= entry_p:
                                    be_i = cur_i

            elif policy == "TB3_Fixed10_Ctrl" and bars_held == 10:
                had_policy_armed = True
                final_p, final_i, reason = cm, cur_i, "tierb_fixed10_ctrl"
                break

        if overlay_mode != "NONE":
            u10_cur = float(ut_10[cur_i]) if np.isfinite(ut_10[cur_i]) else 0.0
            u20_cur = float(ut_20[cur_i]) if np.isfinite(ut_20[cur_i]) else 0.0
            u20_prev = float(ut_20[cur_i - 1]) if np.isfinite(ut_20[cur_i - 1]) else u20_cur
            if u20_cur > pk_ut20_post:
                pk_ut20_post = u20_cur

            danger_hit = bool(
                (pdk_mask is not None and bool(pdk_mask[cur_i]))
                or (uf_s4_mask is not None and bool(uf_s4_mask[cur_i]))
                or (opp_tb2_raw_mask is not None and bool(opp_tb2_raw_mask[cur_i]))
            )
            ma20_decel_opp = (cm < om) and (u20_cur < u20_prev) and (
                (u20_cur <= 0.55 * max(pk_ut20_post, 0.0)) or (u20_cur <= 0.45)
            )

            # S1_EARLY_DRAG
            if (not direct_clean) and (not early_drag):
                if bars_held <= 3 and best_fav >= 1.0 * r_denom and (entry_p - min_lm_so_far) < 0.35 * r_denom:
                    direct_clean = True
                elif 1 <= bars_held <= 8 and best_fav < 1.0 * r_denom:
                    if (entry_p - lm) >= 0.35 * r_denom or (
                        bars_held >= 4 and best_fav < 0.60 * r_denom and u10_cur <= 0.0
                    ):
                        early_drag = True

            pre3r_open = (best_fav < 3.0 * r_denom) and (sl_p < entry_p)
            if 0.35 * r_denom <= best_fav < 3.0 * r_denom and danger_hit:
                nodrag_danger_i = cur_i
                if early_drag:
                    danger_i = cur_i
                if opp_bars_post >= 2 or (
                    (entry_p + best_fav > w1_ext) and ((entry_p + best_fav - w1_ext) <= 1.50 * at_cur)
                ):
                    w3_danger_i = cur_i

            fire_close = False
            fire_ratchet = False
            fire_tag = ""

            if overlay_mode in ("X1c_Close", "X1r_Ratchet2B"):
                if early_drag and danger_i >= 0 and cur_i <= danger_i + 3 and pre3r_open and ma20_decel_opp:
                    fire_tag = overlay_mode
                    if overlay_mode == "X1c_Close":
                        fire_close = True
                    else:
                        fire_ratchet = True
            elif overlay_mode in ("X2c_Close", "X2r_Ratchet2B"):
                if w3_danger_i >= 0 and cur_i <= w3_danger_i + 3 and pre3r_open and ma20_decel_opp:
                    fire_tag = overlay_mode
                    if overlay_mode == "X2c_Close":
                        fire_close = True
                    else:
                        fire_ratchet = True
            elif overlay_mode in ("X3c_Close", "X3r_Ratchet2B"):
                if nodrag_danger_i >= 0 and cur_i <= nodrag_danger_i + 3 and pre3r_open and ma20_decel_opp:
                    fire_tag = overlay_mode
                    if overlay_mode == "X3c_Close":
                        fire_close = True
                    else:
                        fire_ratchet = True
            elif overlay_mode in ("X4c_Close", "X4r_Ratchet2B"):
                if early_drag and bars_held >= 8 and pre3r_open and ma20_decel_opp:
                    fire_tag = overlay_mode
                    if overlay_mode == "X4c_Close":
                        fire_close = True
                    else:
                        fire_ratchet = True
            elif overlay_mode == "X5c_Close":
                if nodrag_danger_i >= 0 and cur_i <= nodrag_danger_i + 3 and best_fav >= 0.35 * r_denom and ma20_decel_opp:
                    fire_tag = overlay_mode
                    fire_close = True

            if fire_close and cm > sl_p + 2.0 * tick:
                had_policy_armed = True
                final_p, final_i, reason = cm, cur_i, f"overlay_{fire_tag}"
                break
            if fire_ratchet:
                sl_p, be_i, armed = _apply_2b_ratchet(sl_p, be_i, cur_i, l_arr, lm, cm, be_net, entry_p, tick)
                if armed:
                    had_policy_armed = True

    gross_r = (final_p - entry_p) / r_denom
    c_1t_r = float(cost_info["pure_1t_price"]) / r_denom
    c_2t_r = pure_2t_price / r_denom
    d_e = dt.datetime.fromtimestamp(int(times_c[j_entry]), tz=dt.timezone.utc).date()
    d_x = dt.datetime.fromtimestamp(int(times_c[final_i]), tz=dt.timezone.utc).date()
    c_d57_r = float(cost_info["d57_price"] if d_e == d_x else cost_info["d57_on_price"]) / r_denom

    return {
        "exit_idx": int(final_i),
        "exit_close_ts": int(times_c[final_i]),
        "breakeven_idx": int(be_i) if be_i is not None else None,
        "breakeven_close_ts": int(times_c[be_i]) if be_i is not None else None,
        "bars_held": int(final_i - j_entry),
        "exit_reason": reason,
        "mfe_r": float(best_fav / r_denom),
        "gross_r": float(gross_r),
        "net_1t_r": float(gross_r - c_1t_r),
        "net_2t_r": float(gross_r - c_2t_r),
        "net_d57_r": float(gross_r - c_d57_r),
        "had_policy_armed": bool(had_policy_armed),
    }


def _compute_tf_sensors(
    bars: List[Dict[str, Any]],
    sym: str,
    tf: str,
    tick: float,
    *,
    need_trading_sensors: bool,
) -> Dict[str, Any]:
    """Compute continuous-OHLC causal sensors (`D-75`, zero `MA100/175/300`)."""
    times_open = np.array([int(b["time"]) for b in bars], dtype=np.int64)
    times_c = np.array([strat_full_v2._strict_close_ts_bar_ext(b, tf) for b in bars], dtype=np.int64)
    times_c_mono = np.maximum.accumulate(times_c)
    o, h, l, c = r171.bars_to_arrays(bars)
    n = len(c)

    tb_raw_mask = {1: np.zeros(n, dtype=bool), -1: np.zeros(n, dtype=bool)}
    tb_ma_mask = {1: np.zeros(n, dtype=bool), -1: np.zeros(n, dtype=bool)}
    for x in tbk.scan_two_bar_k(bars, sym, mode="TB2_SweepReclaim", require_ma_interact=False, apply_cooldown=False):
        tb_raw_mask[int(x["side"])][int(x["sig_idx"])] = True
    for x in tbk.scan_two_bar_k(bars, sym, mode="TB2_SweepReclaim", require_ma_interact=True, apply_cooldown=False):
        tb_ma_mask[int(x["side"])][int(x["sig_idx"])] = True

    out: Dict[str, Any] = {
        "bars": bars,
        "n": n,
        "times_open": times_open,
        "times_c": times_c,
        "times_c_mono": times_c_mono,
        "o": o,
        "h": h,
        "l": l,
        "c": c,
        "tb_raw_mask": tb_raw_mask,
        "tb_ma_mask": tb_ma_mask,
    }
    if not need_trading_sensors:
        return out

    uf_feat = uf_fsm.precompute_unified_features(o, h, l, c)
    uf_s4: Dict[int, np.ndarray] = {}
    pdk_m: Dict[int, np.ndarray] = {}
    for sd in (1, -1):
        ev_u, _ = uf_fsm.scan_unified_exhaust_fsm(o, h, l, c, side=sd, tick=tick, features=uf_feat)
        s4_arr = np.zeros(n, dtype=bool)
        for e in ev_u:
            s4_arr[int(e["sig_idx"])] = True
        uf_s4[sd] = s4_arr

        pk_arr = np.zeros(n, dtype=bool)
        for e in pdk.scan_parabolic_danger_k(o, h, l, c, side=sd, tick=tick):
            pk_arr[int(e["sig_idx"])] = True
        pdk_m[sd] = pk_arr

    out.update({"uf_s4": uf_s4, "pdk_m": pdk_m})
    return out


def _eval_v1_causal(tf_data: Dict[str, Dict[str, Any]], tf_c: str, jv: int, sdv: int, is_gold: bool) -> bool:
    """Exact `V1_Gold_HTF_OppTB2MA` matching `scurve_evo2_full_routed_5m_1d_v2.py`."""
    if not is_gold:
        return True
    cd = tf_data[tf_c]
    tc = int(cd["times_c"][jv])
    opp = -int(sdv)
    for tf_p in PARENT_TFS:
        if TF_RANK[tf_p] <= TF_RANK[tf_c]:
            continue
        pd = tf_data.get(tf_p)
        if pd is None or pd["n"] < 20:
            continue
        j_p = int(np.searchsorted(pd["times_c_mono"], tc, side="right")) - 1
        if j_p < 0:
            continue
        t_ov_start = max(int(cd["times_open"][0]), int(pd["times_open"][0]))
        c_lo = int(np.searchsorted(cd["times_open"], t_ov_start, side="left"))
        p_lo = int(np.searchsorted(pd["times_open"], t_ov_start, side="left"))
        n_c_causal = jv - c_lo + 1
        n_p_causal = j_p - p_lo + 1
        if n_p_causal < 10 or n_c_causal <= 0:
            continue
        k_bars_causal = float(n_c_causal) / float(n_p_causal)
        if BAND_WIDE_LO <= k_bars_causal <= BAND_WIDE_HI:
            if np.any(pd["tb_ma_mask"][opp][max(0, j_p - 2) : j_p + 1]):
                return False
    return True


def inspect_im15m_samples(cost_table: Dict[str, Dict[str, float]]) -> Dict[str, Any]:
    """Isolated diagnostic audit on ZPJ's IM 15m short sample (`1795689900`) & nearby V3_C8 (`1795691700`)."""
    sym = "KQ.i@CFFEX.IM"
    cost_info = r227._lookup_cost(cost_table, sym)
    tick = float(cost_info["tick"])
    raw = data_adapter.bars(PROJECT_ROOT, sym, "15m", limit=900, contract_id=f"tianqin:{sym}")["bars"]
    bars = [b for b in raw if b.get("close") is not None and b.get("is_complete") is not False]
    sd = _compute_tf_sensors(bars, sym, "15m", tick, need_trading_sensors=True)
    o, h, l, c = sd["o"], sd["h"], sd["l"], sd["c"]
    times_open, times_c = sd["times_open"], sd["times_c"]
    n = sd["n"]
    stre_ctx = stre.precompute_tier_exit_context(o, h, l, c, -1)

    j_sb1 = int(np.where(times_open == 1795689900)[0][0])
    entry_sb1 = 5420.6
    sl0_sb1 = 5526.78
    rk_sb1 = 106.18

    ref_none = stre.simulate_tier_routed_exit_causal(
        stre_ctx, j_sb1, n - 1, -1, sl0_sb1, rk_sb1, cost_info, times_c,
        base_exit_mode="StepBE_No48", policy="Base", scale_f=10, scale_m=20,
    )
    wrap_none = simulate_drag_dk_ma20_exit_causal(
        stre_ctx, j_sb1, n - 1, -1, sl0_sb1, rk_sb1, cost_info, times_c,
        base_exit_mode="StepBE_No48", policy="Base", scale_f=10, scale_m=20,
        overlay_mode="NONE", pdk_mask=sd["pdk_m"][-1], uf_s4_mask=sd["uf_s4"][-1], opp_tb2_raw_mask=sd["tb_raw_mask"][1],
    )

    modes_out: Dict[str, Any] = {}
    for om in OVERLAY_MODES:
        sim = simulate_drag_dk_ma20_exit_causal(
            stre_ctx, j_sb1, n - 1, -1, sl0_sb1, rk_sb1, cost_info, times_c,
            base_exit_mode="StepBE_No48", policy="Base", scale_f=10, scale_m=20,
            overlay_mode=om, pdk_mask=sd["pdk_m"][-1], uf_s4_mask=sd["uf_s4"][-1], opp_tb2_raw_mask=sd["tb_raw_mask"][1],
        )
        modes_out[om] = {
            "bh": int(sim["bars_held"]),
            "exit_ts": int(times_open[int(sim["exit_idx"])]),
            "net_2t_r": round(float(sim["net_2t_r"]), 4),
            "reason": str(sim["exit_reason"]),
        }

    # Affine mirror check P' = K - P (K=1_000_000_000.0) across key overlays
    k_mir = 1_000_000_000.0
    o_m, h_m, l_m, c_m = k_mir - o, k_mir - l, k_mir - h, k_mir - c
    bars_m = [
        {"time": b["time"], "open": float(o_m[i]), "high": float(h_m[i]), "low": float(l_m[i]), "close": float(c_m[i])}
        for i, b in enumerate(bars)
    ]
    sd_m = _compute_tf_sensors(bars_m, sym, "15m", tick, need_trading_sensors=True)
    stre_m = stre.precompute_tier_exit_context(o_m, h_m, l_m, c_m, 1)
    mirror_diffs: Dict[str, float] = {}
    for om in ("NONE", "X1c_Close", "X1r_Ratchet2B", "X2c_Close", "X2r_Ratchet2B", "X3c_Close", "X4c_Close", "X5c_Close"):
        sm = simulate_drag_dk_ma20_exit_causal(
            stre_m, j_sb1, n - 1, 1, k_mir - sl0_sb1, rk_sb1, cost_info, times_c,
            base_exit_mode="StepBE_No48", policy="Base", scale_f=10, scale_m=20,
            overlay_mode=om, pdk_mask=sd_m["pdk_m"][1], uf_s4_mask=sd_m["uf_s4"][1], opp_tb2_raw_mask=sd_m["tb_raw_mask"][-1],
        )
        assert int(sm["bars_held"]) == int(modes_out[om]["bh"]), f"Mirror bh diff on {om}: {sm['bars_held']} vs {modes_out[om]['bh']}"
        mirror_diffs[om] = round(abs(float(modes_out[om]["net_2t_r"]) - round(float(sm["net_2t_r"]), 4)), 6)

    # Secondary check on nearby V3_C8 15m short (1795691700)
    j_v3 = int(np.where(times_open == 1795691700)[0][0])
    v3_none = simulate_drag_dk_ma20_exit_causal(
        stre_ctx, j_v3, n - 1, -1, 5521.2, 130.0, cost_info, times_c,
        base_exit_mode="Wait3R_No48", policy="SD2_StallDiv_Ratchet", scale_f=10, scale_m=20, overlay_mode="NONE",
    )
    v3_x1c = simulate_drag_dk_ma20_exit_causal(
        stre_ctx, j_v3, n - 1, -1, 5521.2, 130.0, cost_info, times_c,
        base_exit_mode="Wait3R_No48", policy="SD2_StallDiv_Ratchet", scale_f=10, scale_m=20,
        overlay_mode="X1c_Close", pdk_mask=sd["pdk_m"][-1], uf_s4_mask=sd["uf_s4"][-1], opp_tb2_raw_mask=sd["tb_raw_mask"][1],
    )
    v3_x3c = simulate_drag_dk_ma20_exit_causal(
        stre_ctx, j_v3, n - 1, -1, 5521.2, 130.0, cost_info, times_c,
        base_exit_mode="Wait3R_No48", policy="SD2_StallDiv_Ratchet", scale_f=10, scale_m=20,
        overlay_mode="X3c_Close", pdk_mask=sd["pdk_m"][-1], uf_s4_mask=sd["uf_s4"][-1], opp_tb2_raw_mask=sd["tb_raw_mask"][1],
    )

    return {
        "signal_id": "live_KQ_i_CFFEX_IM_15m_1795689900_short",
        "symbol": sym,
        "tf": "15m",
        "entry_ts": 1795689900,
        "entry_px": entry_sb1,
        "sl0_px": sl0_sb1,
        "risk_pts": rk_sb1,
        "bh4_high": float(h[j_sb1 + 4]),
        "bh4_mae_r": round(float((h[j_sb1 + 4] - entry_sb1) / rk_sb1), 4),
        "bh8_low": float(l[j_sb1 + 8]),
        "bh8_mfe_r": round(float((entry_sb1 - l[j_sb1 + 8]) / rk_sb1), 4),
        "bh8_pdk": bool(sd["pdk_m"][-1][j_sb1 + 8]),
        "bh8_uf_s4": bool(sd["uf_s4"][-1][j_sb1 + 8]),
        "bh8_tb2_opp": bool(sd["tb_raw_mask"][1][j_sb1 + 8]),
        "bh7_ut20": round(float(stre_ctx["ut_by_p"][20][j_sb1 + 7]), 4),
        "bh8_ut20": round(float(stre_ctx["ut_by_p"][20][j_sb1 + 8]), 4),
        "bh9_ut20": round(float(stre_ctx["ut_by_p"][20][j_sb1 + 9]), 4),
        "bh9_close": float(c[j_sb1 + 9]),
        "none_identity_diff_2t": round(abs(float(ref_none["net_2t_r"]) - float(wrap_none["net_2t_r"])), 8),
        "mirror_diff_max": float(max(mirror_diffs.values())),
        "sb1_modes": modes_out,
        "v3_c8_1795691700": {
            "entry_ts": 1795691700,
            "none_2t_r": round(float(v3_none["net_2t_r"]), 4),
            "x1c_2t_r": round(float(v3_x1c["net_2t_r"]), 4),
            "x3c_2t_r": round(float(v3_x3c["net_2t_r"]), 4),
            "x1c_bh": int(v3_x1c["bars_held"]),
            "x3c_bh": int(v3_x3c["bars_held"]),
        },
    }


def run_p0_checks(cost_table: Dict[str, Dict[str, float]]) -> Dict[str, Any]:
    frozen_expected = {
        "scurve_evolved_v2": (Path(evo2.__file__), "9ce5cabe2cfb"),
        "scurve_tier_routed_exit_v1": (Path(stre.__file__), "08d62ae63ccb"),
        "two_bar_k": (Path(tbk.__file__), "9b218bded52a"),
        "unified_exhaust_fsm": (Path(uf_fsm.__file__), "81e24bb96f70"),
        "parabolic_danger_k_v1": (Path(pdk.__file__), "4fa36b996e45"),
        "scurve_evo2_full_routed_5m_1d_v1": (Path(strat_full_v1.__file__), "8ee37272c799"),
        "scurve_evo2_full_routed_5m_1d_v2": (Path(strat_full_v2.__file__), "d74e0f7b076a"),
    }
    shas: Dict[str, str] = {}
    for name, (fpath, exp_sha) in frozen_expected.items():
        got = _sha12(fpath)
        assert got == exp_sha, f"Frozen {name} modified: expected {exp_sha}, got {got}"
        shas[name] = got
    shas["run238_script"] = _sha12(Path(__file__))

    src_text = Path(__file__).read_text(encoding="utf-8")
    tree = ast.parse(src_text)
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module and "big_ma" in node.module:
            raise AssertionError(f"Forbidden big_ma import: {node.module}")
        if isinstance(node, ast.Import):
            for alias in node.names:
                if "big_ma" in alias.name:
                    raise AssertionError(f"Forbidden big_ma import: {alias.name}")

    core_ran = _run_unittest_dir("e08_backtest/core_v1/tests")
    tbk_ran = _run_unittest("quant_lib.regimes.kline_primitives.test_two_bar_k")
    im_audit = inspect_im15m_samples(cost_table)
    assert im_audit["none_identity_diff_2t"] == 0.0, f"Unarmed wrapper mismatch: {im_audit}"
    assert im_audit["mirror_diff_max"] == 0.0, f"Mirror invariance failed: {im_audit}"

    # Causal truncation check on KQ.i@CFFEX.IM 15m + V1 parent TFs
    bars_15_full = r171.load_bars_strict("KQ.i@CFFEX.IM", "15m", CUTOFF_TS)
    cut_idx = len(bars_15_full) - 200
    tick_im = float(r227._lookup_cost(cost_table, "KQ.i@CFFEX.IM")["tick"])
    s_full = _compute_tf_sensors(bars_15_full, "KQ.i@CFFEX.IM", "15m", tick_im, need_trading_sensors=True)
    s_pref = _compute_tf_sensors(bars_15_full[:cut_idx], "KQ.i@CFFEX.IM", "15m", tick_im, need_trading_sensors=True)
    for key in ("uf_s4", "pdk_m", "tb_raw_mask", "tb_ma_mask"):
        for sd in (1, -1):
            assert np.array_equal(s_full[key][sd][:cut_idx], s_pref[key][sd]), f"Causal truncation diff in {key} side={sd}"

    return {
        "p0_all_pass": True,
        "sha12": shas,
        "core_v1_tests_ran": int(core_ran),
        "tbk_tests_ran": int(tbk_ran),
        "causal_truncation_diff": 0,
        "none_identity_diff_2t": float(im_audit["none_identity_diff_2t"]),
        "mirror_diff_max": float(im_audit["mirror_diff_max"]),
        "im_audit": im_audit,
    }


def _process_symbol_worker(args: Tuple[str, Dict[str, Dict[str, float]]]) -> Dict[str, Any]:
    sym, cost_table = args
    cost_info = r227._lookup_cost(cost_table, sym)
    tick = float(cost_info["tick"])

    tf_data: Dict[str, Dict[str, Any]] = {}
    trading_set = set(TFS_8)
    for tf in ALL_LOAD_TFS:
        bs = r171.load_bars_strict(sym, tf, CUTOFF_TS)
        if not bs or len(bs) < 30:
            continue
        sd = _compute_tf_sensors(bs, sym, tf, tick, need_trading_sensors=(tf in trading_set))
        d0 = next((i for i, t in enumerate(sd["times_open"]) if t >= DESIGN_START_TS), None)
        sd["d0"] = d0
        sd["design_bars"] = int(len(bs) - d0) if d0 is not None else 0
        tf_data[tf] = sd

    design_bars_8tf = sum(tf_data[tf]["design_bars"] for tf in TFS_8 if tf in tf_data)
    records: List[Dict[str, Any]] = []

    for tf in TFS_8:
        cd = tf_data.get(tf)
        if cd is None or cd["d0"] is None or cd["n"] < 70:
            continue
        d0 = int(cd["d0"])
        n = int(cd["n"])
        o, h, l, c = cd["o"], cd["h"], cd["l"], cd["c"]
        times_open, times_c = cd["times_open"], cd["times_c"]

        stre_by_side = {
            1: stre.precompute_tier_exit_context(o, h, l, c, 1),
            -1: stre.precompute_tier_exit_context(o, h, l, c, -1),
        }
        ctx_reg = mma_v5.precompute_multi_s_v5_context(o, h, l, c)
        min_j_v2 = max(0, d0 - 90)
        evo_res = evo2.scan_scurve_evolved_v2(o, h, l, c, times=times_open, mode="full_ab_it", min_j=min_j_v2)

        for ev in evo_res["events"]:
            jv, sdv = int(ev["j"]), int(ev["side"])
            if not (d0 <= jv < n - 1):
                continue
            tier_code = int(ev["evo_tier"])
            is_tb = tier_code == evo2.EVO_TIER_B_V2_EARLY_REV
            if not _eval_v1_causal(tf_data, tf, jv, sdv, is_gold=(not is_tb)):
                continue

            sk = str(ev["scale"])
            sl_v, rk_v, _ = strat_routed.resolve_evolved_stop_for_event(h, l, c, ev, tick, ctx_reg=ctx_reg)
            if not (math.isfinite(sl_v) and sl_v > 0.0 and math.isfinite(rk_v) and rk_v > 0.0):
                continue
            if float(rk_v / tick) < U_GATE2_TICKS:
                continue

            if is_tb:
                base_mode, pol = strat_full_v1.TIER_B_BASE_EXIT_MODE, strat_full_v1.TIER_B_EXIT_POLICY
            else:
                base_mode, pol = strat_full_v1.GOLD_BASE_EXIT_MODE, strat_full_v1.GOLD_EXIT_POLICY
            scale_parts = [int(x) for x in sk.split("_")]
            f_p, m_p = scale_parts[0], scale_parts[1]
            opp = -sdv

            exits_map: Dict[str, Dict[str, Any]] = {}
            for om in OVERLAY_MODES:
                sim = simulate_drag_dk_ma20_exit_causal(
                    stre_by_side[sdv], jv, n - 1, sdv, sl_v, rk_v, cost_info, times_c,
                    base_exit_mode=base_mode, policy=pol, scale_f=f_p, scale_m=m_p,
                    overlay_mode=om, pdk_mask=cd["pdk_m"][sdv],
                    uf_s4_mask=cd["uf_s4"][sdv], opp_tb2_raw_mask=cd["tb_raw_mask"][opp],
                )
                exits_map[om] = r227._slim_stre_exit(sim, jv)

            records.append({
                "sym": sym,
                "tf": tf,
                "j": jv,
                "side": sdv,
                "scale": sk,
                "evo_tier": tier_code,
                "entry_close_ts": int(times_c[jv]),
                "year_bucket": "H2_2026" if int(times_open[jv]) >= SPLIT_2026_TS else "H1_2025",
                "exits": exits_map,
            })

    return {"sym": sym, "design_bars_8tf": int(design_bars_8tf), "records": records}


def _build_tagged_records(all_records: Sequence[Dict[str, Any]], gold_ek: str, tb_ek: str) -> List[Dict[str, Any]]:
    tagged: List[Dict[str, Any]] = []
    for r in all_records:
        rc = dict(r)
        ex = dict(r["exits"])
        ex["_SEL"] = r["exits"][gold_ek if _is_gold_rec(r) else tb_ek]
        rc["exits"] = ex
        tagged.append(rc)
    return tagged


def _compute_reentry_and_unlock_stats(
    all_records: Sequence[Dict[str, Any]],
    base_sh_all: Sequence[Dict[str, Any]],
    base_gold_sh: Sequence[Dict[str, Any]],
    base_tb_sh: Sequence[Dict[str, Any]],
    gold_ek: str,
    tb_ek: str,
) -> Dict[str, Any]:
    """Measure (1) Shared-K1 unlocked re-entries after earlier exit, and (2) same-dir 20-bar Evo2 catch-back."""
    tagged = _build_tagged_records(all_records, gold_ek, tb_ek)
    gold_pool = [r for r in tagged if _is_gold_rec(r)]
    tb_pool = [r for r in tagged if not _is_gold_rec(r)]

    new_gold_sh = r189._k1_filter_shared_cross_tf(gold_pool, "_SEL")
    new_tb_sh = r189._k1_filter_shared_cross_tf(tb_pool, "_SEL")
    new_sh_all = new_gold_sh + new_tb_sh

    key_fn = lambda r: (r["sym"], r["tf"], int(r["j"]), int(r["side"]), _is_gold_rec(r))
    base_keys = {key_fn(r) for r in base_sh_all}
    unlocked = [r for r in new_sh_all if key_fn(r) not in base_keys]
    unlocked_sum = r233._summarize_trade_list(unlocked, ek="_SEL")

    # Same-(sym, tf, side) re-entry within 20 bars after trades where overlay cut bars_held shorter
    by_sts: Dict[Tuple[str, str, int], List[Dict[str, Any]]] = {}
    for r in tagged:
        by_sts.setdefault((r["sym"], r["tf"], int(r["side"])), []).append(r)
    for lst in by_sts.values():
        lst.sort(key=lambda x: int(x["j"]))

    early_exit_n = 0
    same_dir_reentry_w20_n = 0
    reentry_sum = 0.0
    for r in base_sh_all:
        ex0 = r["exits"]["NONE"]
        ex1 = r["exits"][gold_ek if _is_gold_rec(r) else tb_ek]
        if int(ex1["bars_held"]) < int(ex0["bars_held"]):
            early_exit_n += 1
            exit_j = int(r["j"]) + int(ex1["bars_held"])
            cands = by_sts.get((r["sym"], r["tf"], int(r["side"])), [])
            nxt = next((c for c in cands if exit_j <= int(c["j"]) <= exit_j + 20 and int(c["j"]) > int(r["j"])), None)
            if nxt is not None:
                same_dir_reentry_w20_n += 1
                reentry_sum += float(nxt["exits"]["_SEL"]["net_2t_r"])

    return {
        "unlocked_sh_k1": unlocked_sum,
        "early_exit_sh_n": early_exit_n,
        "same_dir_reentry_w20_n": same_dir_reentry_w20_n,
        "same_dir_reentry_w20_pct": round(100.0 * same_dir_reentry_w20_n / max(early_exit_n, 1), 2),
        "same_dir_reentry_w20_net_2t_r": round(reentry_sum, 2),
    }


def _evaluate_all_models(all_records: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    base_ind = r189._filter_indep_tf_union(all_records, "NONE", TFS_8)
    n_base = len(base_ind)
    sorted_vals = sorted((float(t["exits"]["NONE"]["net_2t_r"]) for t in base_ind), reverse=True)
    top5_cnt = max(1, int(math.ceil(0.05 * n_base))) if n_base > 0 else 0
    base_top5_sum = sum(sorted_vals[:top5_cnt]) if top5_cnt > 0 else 0.0
    indexed = sorted(enumerate(base_ind), key=lambda x: float(x[1]["exits"]["NONE"]["net_2t_r"]), reverse=True)
    top5_idx = {i for i, _ in indexed[:top5_cnt]}
    base_ind_sum = sum(float(r["exits"]["NONE"]["net_2t_r"]) for r in base_ind)

    base_gold_sh = r189._k1_filter_shared_cross_tf([r for r in all_records if _is_gold_rec(r)], "NONE")
    base_tb_sh = r189._k1_filter_shared_cross_tf([r for r in all_records if not _is_gold_rec(r)], "NONE")
    base_sh_all = base_gold_sh + base_tb_sh

    step3a: Dict[str, Any] = {}
    ind_m: Dict[str, Any] = {}
    gold_cap8: Dict[str, Any] = {}
    sb_sh: Dict[str, Any] = {}
    sb_in: Dict[str, Any] = {}
    unlock_diag: Dict[str, Any] = {}

    for mid, gold_ek, tb_ek in MODEL_SPECS:
        tagged = _build_tagged_records(all_records, gold_ek, tb_ek)

        # Step 3A paired on fixed X0 IndepTF entry list
        altered, improved, worsened = 0, 0, 0
        top5_kept_sum = 0.0
        paired_sum = 0.0
        paired_h1 = 0.0
        paired_h2 = 0.0
        alt_pre_sum, alt_new_sum = 0.0, 0.0
        for i, r in enumerate(base_ind):
            ek_r = gold_ek if _is_gold_rec(r) else tb_ek
            v_new = float(r["exits"][ek_r]["net_2t_r"])
            v_old = float(r["exits"]["NONE"]["net_2t_r"])
            paired_sum += v_new
            if r["year_bucket"] == "H1_2025":
                paired_h1 += v_new - v_old
            else:
                paired_h2 += v_new - v_old
            if abs(v_new - v_old) > 1e-6:
                altered += 1
                alt_pre_sum += v_old
                alt_new_sum += v_new
                if v_new > v_old:
                    improved += 1
                else:
                    worsened += 1
            if i in top5_idx:
                top5_kept_sum += v_new

        step3a[mid] = {
            "paired_sum_2t_r": round(paired_sum, 2),
            "paired_delta_2t_r": round(paired_sum - base_ind_sum, 2),
            "paired_h1_delta_r": round(paired_h1, 2),
            "paired_h2_delta_r": round(paired_h2, 2),
            "altered_n": altered,
            "improved_n": improved,
            "worsened_n": worsened,
            "altered_old_sum_r": round(alt_pre_sum, 2),
            "altered_new_sum_r": round(alt_new_sum, 2),
            "top5_kept_pct": round((100.0 * top5_kept_sum / base_top5_sum) if abs(base_top5_sum) > 1e-9 else 100.0, 2),
        }

        if mid in KEY_PORTFOLIO_MODELS:
            ind_kept = r189._filter_indep_tf_union(tagged, "_SEL", TFS_8)
            im = r233._summarize_trade_list(ind_kept, ek="_SEL")
            im["delta_vs_x0_2t_r"] = round(float(im["sum_2t_r"]) - base_ind_sum, 2)
            ind_m[mid] = im

            gold_pool = [r for r in tagged if _is_gold_rec(r)]
            tb_pool = [r for r in tagged if not _is_gold_rec(r)]
            sh_gold = r189._k1_filter_shared_cross_tf(gold_pool, "_SEL")
            sh_tb = r189._k1_filter_shared_cross_tf(tb_pool, "_SEL")
            ind_gold = r189._filter_indep_tf_union(gold_pool, "_SEL", TFS_8)
            ind_tb = r189._filter_indep_tf_union(tb_pool, "_SEL", TFS_8)

            gold_cap8[mid] = r227._simulate_account_portfolio([("Gold", sh_gold, "_SEL", 1.0, 0)], cap_freebe=PORTFOLIO_CAP_FREEBE)
            sb_sh[mid] = r227._simulate_account_portfolio(
                [("Gold", sh_gold, "_SEL", 1.0, 0), ("TierB", sh_tb, "_SEL", 0.5, 1)],
                cap_freebe=PORTFOLIO_CAP_FREEBE,
            )
            sb_in[mid] = r227._simulate_account_portfolio(
                [("Gold", ind_gold, "_SEL", 1.0, 0), ("TierB", ind_tb, "_SEL", 0.5, 1)],
                cap_freebe=PORTFOLIO_CAP_FREEBE,
            )
            unlock_diag[mid] = _compute_reentry_and_unlock_stats(
                all_records, base_sh_all, base_gold_sh, base_tb_sh, gold_ek, tb_ek,
            )

    for grp in (gold_cap8, sb_sh, sb_in):
        b0 = float(grp["X0_Base"]["net_2t_r"])
        for mid in KEY_PORTFOLIO_MODELS:
            grp[mid]["delta_vs_x0_2t_r"] = round(float(grp[mid]["net_2t_r"]) - b0, 2)

    return {
        "base_ind_n": n_base,
        "step3a_paired": step3a,
        "indep_tf": ind_m,
        "gold_cap8": gold_cap8,
        "split_book_shk1_cap8": sb_sh,
        "split_book_indep_cap8": sb_in,
        "unlock_diag": unlock_diag,
    }


def _evaluate_verdicts(res: Dict[str, Any]) -> Dict[str, Any]:
    s3a = res["step3a_paired"]
    sb = res["split_book_shk1_cap8"]
    b_sb = sb["X0_Base"]
    qualifying = [
        mid for mid in KEY_PORTFOLIO_MODELS[1:]
        if s3a[mid]["paired_delta_2t_r"] > 0.0
        and s3a[mid]["top5_kept_pct"] >= 95.0
        and sb[mid]["delta_vs_x0_2t_r"] >= 5.0
        and sb[mid]["eq15_2t_pct"] >= b_sb["eq15_2t_pct"]
    ]
    best_by_sb = max(KEY_PORTFOLIO_MODELS[1:], key=lambda m: float(sb[m]["delta_vs_x0_2t_r"]))
    best_by_3a = max((m for m, _, _ in MODEL_SPECS[1:]), key=lambda m: float(s3a[m]["paired_delta_2t_r"]))
    return {
        "Verdict_ExitFSM": "PASS" if qualifying else "FAIL",
        "qualifying_models": qualifying,
        "best_by_splitbook": best_by_sb,
        "best_by_paired_3a": best_by_3a,
        "im15m_sb1_rescued_x1c": float(res["im_audit"]["sb1_modes"]["X1c_Close"]["net_2t_r"]) > 0.40,
    }


def _render_report(res: Dict[str, Any]) -> str:
    p0 = res["p0_checks"]
    im = res["im_audit"]
    v = res["verdicts"]
    lines: List[str] = [
        "# Run 238：`IM 15m` 入场拖沓 + 细3浪危险K + `MA20` 失速离场状态机体检（零 `MA100_175_300` · `Design_2025_2026`）",
        "",
        "## 0. 冻结基准与 P0 校验",
        f"- **基准底座**：冻结 `cand_scurve_evo2_full_routed_v2`（`{res['design_start']} .. {res['data_cutoff']}`，`15` 品种 × `8` 周期 `5m..1d`，共 `{res['total_bars_8tf']}` 根 K 线，因果对齐 `V1` 父周期 `2d/4d/8d`）。`Val_Look={res['val_look']}`, `MT4_Look={res['mt4_look']}`, 耗时 `{res['elapsed_sec']}s`。",
        f"- **零改动 & 因果对称校验**：`p0_all_pass={p0['p0_all_pass']}` · `core_v1 {p0['core_v1_tests_ran']}/{p0['core_v1_tests_ran']}` · `two_bar_k {p0['tbk_tests_ran']}/{p0['tbk_tests_ran']}` · `causal_truncation_diff={p0['causal_truncation_diff']}` · `none_identity_diff_2t={p0['none_identity_diff_2t']}` · `mirror_diff_max={p0['mirror_diff_max']}`。",
        f"- **综合裁决**：**`Verdict_ExitFSM={v['Verdict_ExitFSM']}`**（达标 `{v['qualifying_models']}` · 最优配对 `best_by_paired_3a={v['best_by_paired_3a']}` · 最优账户 `best_by_splitbook={v['best_by_splitbook']}`）。",
        "",
        f"## 1. ZPJ `IM 15m` 实盘样本解剖（`{im['signal_id']}`）",
        f"- **轨迹断点**：`Entry={im['entry_px']}` / `InitSL={im['sl0_px']}`（`1R={im['risk_pts']}`）；前 `4` 根反抽 `H={im['bh4_high']}`（`MAE={im['bh4_mae_r']:.4f}R`），第 `8` 根下破至 `L={im['bh8_low']}`（`MFE=+{im['bh8_mfe_r']:.4f}R` 未触保本），同步触发 `PDK(-1)={im['bh8_pdk']}`, `UF_S4(-1)={im['bh8_uf_s4']}`, `TB2_Opp={im['bh8_tb2_opp']}`；第 `9` 根阳线收 `C={im['bh9_close']}` 时 `ut20` 由 `bh7={im['bh7_ut20']:+.4f}` → `bh8={im['bh8_ut20']:+.4f}` → `bh9={im['bh9_ut20']:+.4f}` 急挫。",
        f"- **样本单笔对比**：`NONE={im['sb1_modes']['NONE']['net_2t_r']:+.4f}R` (`bh={im['sb1_modes']['NONE']['bh']}`, `{im['sb1_modes']['NONE']['reason']}`) · `X1c_Close={im['sb1_modes']['X1c_Close']['net_2t_r']:+.4f}R` (`bh={im['sb1_modes']['X1c_Close']['bh']}`) · `X1r_Ratchet2B={im['sb1_modes']['X1r_Ratchet2B']['net_2t_r']:+.4f}R` (`bh={im['sb1_modes']['X1r_Ratchet2B']['bh']}`) · `X2c_Close={im['sb1_modes']['X2c_Close']['net_2t_r']:+.4f}R` · `X3c_Close={im['sb1_modes']['X3c_Close']['net_2t_r']:+.4f}R` · `X4c_Close={im['sb1_modes']['X4c_Close']['net_2t_r']:+.4f}R`。",
        f"- **邻近 `V3_C8` (`{im['v3_c8_1795691700']['entry_ts']}`) 对比**：`NONE={im['v3_c8_1795691700']['none_2t_r']:+.4f}R` → `X1c_Close={im['v3_c8_1795691700']['x1c_2t_r']:+.4f}R` (`bh={im['v3_c8_1795691700']['x1c_bh']}`) / `X3c_Close={im['v3_c8_1795691700']['x3c_2t_r']:+.4f}R` (`bh={im['v3_c8_1795691700']['x3c_bh']}`)。",
        "",
        "## 2. Step 3A：固定 `X0_Base` 入场配对增量拆表",
        "| 离场模型 (`Model`) | 配对净 `2t R` (`ΔX0`) | `H1 ΔR` / `H2 ΔR` | 改单数 (`胜/劣`) | 改前→改后 R | `Top5% 留存%` |",
        "|---|---:|---|---|---|---:|",
    ]
    s3a = res["step3a_paired"]
    for mid, _, _ in MODEL_SPECS:
        a = s3a[mid]
        lines.append(
            f"| `{mid}` | {a['paired_sum_2t_r']:+.2f}R (`{a['paired_delta_2t_r']:+.2f}R`) | "
            f"`{a['paired_h1_delta_r']:+.2f} / {a['paired_h2_delta_r']:+.2f}` | "
            f"{a['altered_n']} (`{a['improved_n']}/{a['worsened_n']}`) | "
            f"`{a['altered_old_sum_r']:+.2f} -> {a['altered_new_sum_r']:+.2f}` | {a['top5_kept_pct']:.2f} |"
        )

    lines.extend([
        "",
        "## 3. Step 3B：流式全账户与早退释放再入场 (`Cap8`) 归因",
        "| 模型 (`Model`) | `IndepTF SumR` (`ΔX0`) | `Gold_Cap8` (`ΔX0`) | `SplitBook_ShK1` (`ΔX0` / `MaxDD%` / `Eq15%`) | `SplitBook_Indep` (`ΔX0`) | 释放解锁再入场 (`N / 净R`) | 20K 同向重接 (`N / % / 净R`) |",
        "|---|---:|---:|---|---:|---|---|",
    ])
    for mid in KEY_PORTFOLIO_MODELS:
        im_m = res["indep_tf"][mid]
        gc = res["gold_cap8"][mid]
        ps = res["split_book_shk1_cap8"][mid]
        pi = res["split_book_indep_cap8"][mid]
        ud = res["unlock_diag"][mid]
        ul = ud["unlocked_sh_k1"]
        lines.append(
            f"| `{mid}` | {im_m['sum_2t_r']:+.2f}R (`{im_m['delta_vs_x0_2t_r']:+.2f}R`) | "
            f"{gc['net_2t_r']:+.2f}R (`{gc['delta_vs_x0_2t_r']:+.2f}R`) | "
            f"{ps['net_2t_r']:+.2f}R (`{ps['delta_vs_x0_2t_r']:+.2f}R` / `{ps['max_dd_2t_pct']:.2f}%` / `{ps['eq15_2t_pct']:+.2f}%`) | "
            f"{pi['net_2t_r']:+.2f}R (`{pi['delta_vs_x0_2t_r']:+.2f}R`) | "
            f"`{ul['n']} / {ul['sum_2t_r']:+.2f}R` | "
            f"`{ud['same_dir_reentry_w20_n']}/{ud['early_exit_sh_n']} ({ud['same_dir_reentry_w20_pct']:.1f}%) / {ud['same_dir_reentry_w20_net_2t_r']:+.2f}R` |"
        )
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--smoke", action="store_true", help="Run P0 checks & single-symbol timing only.")
    args = parser.parse_args()

    t0 = time.time()
    cost_table = r172.r147.r123.load_full_cost_table()
    p0 = run_p0_checks(cost_table)
    if args.smoke:
        ts_w = time.time()
        w_out = _process_symbol_worker(("KQ.i@CFFEX.IM", cost_table))
        im_a = p0["im_audit"]
        print(
            f"SMOKE OK | p0={p0['p0_all_pass']} | im_none={im_a['sb1_modes']['NONE']} | "
            f"x1c={im_a['sb1_modes']['X1c_Close']} | x1r={im_a['sb1_modes']['X1r_Ratchet2B']} | "
            f"mirror_diff={im_a['mirror_diff_max']} | im_recs={len(w_out['records'])} in {time.time()-ts_w:.2f}s"
        )
        return

    n_workers = min(8, os.cpu_count() or 4)
    with mp.get_context("spawn").Pool(processes=n_workers) as pool:
        sym_outputs = pool.map(_process_symbol_worker, [(sym, cost_table) for sym in UNIVERSE_15])

    all_records: List[Dict[str, Any]] = []
    total_bars_8tf = 0
    for out in sym_outputs:
        total_bars_8tf += int(out["design_bars_8tf"])
        all_records.extend(out["records"])

    eval_out = _evaluate_all_models(all_records)
    elapsed_sec = round(time.time() - t0, 2)
    results: Dict[str, Any] = {
        "run_id": RUN_ID,
        "design_start": DESIGN_START,
        "data_cutoff": DATA_CUTOFF,
        "val_look": 0,
        "mt4_look": 0,
        "elapsed_sec": elapsed_sec,
        "initial_capital_rmb": 1000000,
        "cap_freebe": PORTFOLIO_CAP_FREEBE,
        "total_bars_8tf": int(total_bars_8tf),
        "total_raw_records": int(len(all_records)),
        "p0_checks": p0,
        "im_audit": p0["im_audit"],
        "core_manifest": build_core_manifest(),
        **eval_out,
    }
    results["verdicts"] = _evaluate_verdicts(results)

    report_md = _render_report(results)
    ok_num, missing = verify_report_numbers_in_json(report_md, results)
    results["report_num_verify"] = bool(ok_num)
    assert ok_num, f"Report number verification failed, missing={missing}"

    (RUN_DIR / "results.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    (RUN_DIR / "report.md").write_text(report_md, encoding="utf-8")

    manifest = {
        "run_id": RUN_ID,
        "samples": [p0["im_audit"]],
        "verdicts": results["verdicts"],
        "formula_entry": "quant_lib/strategies/scurve_evo2_full_routed_5m_1d_v2.py (d74e0f7b076a)",
        "review_queues": [],
    }
    (RUN_DIR / "samples_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Run {RUN_ID} complete in {elapsed_sec}s | verdicts={results['verdicts']} | report_num_verify={ok_num}")


if __name__ == "__main__":
    main()
