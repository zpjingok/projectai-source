#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Run 236 (Explore · D-78 Gate 3): Evolved S-Curve v2 Turtle-Soup & MA-Exhaustion
Entry Veto, Reversal Handoff Upgrade, and Post-TS Exit Audit (`Design_2025_2026 ONLY`).

Strictly ZERO `MA100/175/300` (uses only chart-native MAs `3,5,10,20,35,50,60,120,168`
and existing pure continuous-OHLC causal FSMs). Zero edits to frozen `.py` files or
`live_monitor/`. `Val_Look=0, MT4_Look=0`.

Usage:
    .venv/bin/python quant_lib/backtests/2026-11-26_236_evo2_ts_exhaust_veto_handoff_exit_ag_explore/run236_evo2_ts_exhaust_veto_handoff_exit.py --smoke
    .venv/bin/python quant_lib/backtests/2026-11-26_236_evo2_ts_exhaust_veto_handoff_exit_ag_explore/run236_evo2_ts_exhaust_veto_handoff_exit.py
"""
from __future__ import annotations

import argparse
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

RUN_ID = 236
RUN_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = RUN_DIR.parents[2]

R171_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-21_171_ma102035_duckhead_r4_ag_explore"
R172_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-21_172_duckhead_f3_f4_pnl_diag_ag_explore"
R189_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-23_189_scurve_3branch_ablation_ag_explore"
R222_DIR = PROJECT_ROOT / "quant_lib/backtests/2026-11-25_222_v3_c8_s0584_rescue_and_c2_exits_ag_explore"
R227_DIR = PROJECT_ROOT / "quant_lib/backtests/2026-11-26_227_scurve_evo2_gate3_exit_pk_ag_explore"
R233_DIR = PROJECT_ROOT / "quant_lib/backtests/2026-11-26_233_evo2_f7b6_regime_gate_bt_ag_explore"

for _p in (PROJECT_ROOT, PROJECT_ROOT / "research-ui", PROJECT_ROOT / "live_monitor", R171_DIR, R172_DIR, R189_DIR, R222_DIR, R227_DIR, R233_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import data_adapter  # noqa: E402
from e08_backtest.core_v1.report import build_core_manifest, verify_report_numbers_in_json  # noqa: E402
from live_monitor.incubator.runner import _strict_close_ts  # noqa: E402
import run171_ma102035_duckhead_r4_explore as r171  # noqa: E402
import run172_duckhead_f3_f4_pnl_diag_explore as r172  # noqa: E402
import run189_scurve_3branch_ablation_explore as r189  # noqa: E402
import run227_scurve_evo2_gate3_exit_pk as r227  # noqa: E402
import run233_evo2_f7b6_regime_gate_bt as r233  # noqa: E402

from quant_lib.entries.s_curve import scurve_evolved_v2 as evo2  # noqa: E402
from quant_lib.exits.ma5_exhaust import v2_unified_fsm as uf_fsm  # noqa: E402
from quant_lib.exits.ma_spoon import v1_1 as ma_spoon  # noqa: E402
from quant_lib.exits.parabolic_danger_k import v1 as pdk  # noqa: E402
from quant_lib.exits.scurve_tier_routed_exit import v1 as stre  # noqa: E402
from quant_lib.regimes.kline_primitives import two_bar_k as tbk  # noqa: E402
from quant_lib.regimes.ma_primitives import precompute_ma_primitives_context  # noqa: E402
from quant_lib.regimes.ma_puff_shrink_fsm import v1 as puff_fsm  # noqa: E402
from quant_lib.regimes.multi_ma_s_fsm import v5_ignition_refined as mma_v5  # noqa: E402
from quant_lib.regimes.turtle_soup_state import v1 as ts_fsm  # noqa: E402
from quant_lib.strategies import scurve_evo2_full_routed_5m_1d_v1 as strat_full  # noqa: E402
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
BAND_WIDE_LO = r233.BAND_WIDE_LO
BAND_WIDE_HI = r233.BAND_WIDE_HI
PORTFOLIO_CAP_FREEBE = r233.PORTFOLIO_CAP_FREEBE
ROUTED_EK = "Routed"
W3_EK = "W3_SD2"
X1_EK = "X1_UFS4_Rat2B"
X2_EK = "X2_DoubleTest_Rat2B"

VETO_MODELS: Tuple[str, ...] = (
    "V0_Base",
    "V1_Gold_HTF_OppTB2MA",
    "V2_Gold_SameUF_DZ",
    "V3_Gold_Puff_PB4",
    "V4_TierB_SamePDK_Sp_W5",
    "V5_TierB_TS_Against",
    "V6_Gold_AllVeto",
    "V7_TierB_AllVeto",
    "V8_Full_AllVeto",
    "V9_Core_PrecisionVeto",
)

# (model_id, veto_key, handoff_rule, ho_weight_r, ho_ek, rest_ek)
HANDOFF_SPECS: Tuple[Tuple[str, str, str, float, str, str], ...] = (
    ("H0_Base", "V0_Base", "NONE", 0.5, ROUTED_EK, ROUTED_EK),
    ("H1a_HO_ExSp_ExitW3", "V0_Base", "EX_SP", 0.5, W3_EK, ROUTED_EK),
    ("H1b_HO_ExSp_Size1R", "V0_Base", "EX_SP", 1.0, ROUTED_EK, ROUTED_EK),
    ("H1c_HO_ExSp_1R_W3", "V0_Base", "EX_SP", 1.0, W3_EK, ROUTED_EK),
    ("H2a_HO_Any_ExitW3", "V0_Base", "ANY", 0.5, W3_EK, ROUTED_EK),
    ("H2b_HO_Any_Size1R", "V0_Base", "ANY", 1.0, ROUTED_EK, ROUTED_EK),
    ("H2c_HO_Any_1R_W3", "V0_Base", "ANY", 1.0, W3_EK, ROUTED_EK),
    ("H3_V1_Plus_HO_ExSp_1R", "V1_Gold_HTF_OppTB2MA", "EX_SP", 1.0, ROUTED_EK, ROUTED_EK),
    ("H4_V1_Plus_HO_ExSp_1R_W3", "V1_Gold_HTF_OppTB2MA", "EX_SP", 1.0, W3_EK, ROUTED_EK),
    ("H3b_V9_Plus_HO_ExSp_1R", "V9_Core_PrecisionVeto", "EX_SP", 1.0, ROUTED_EK, ROUTED_EK),
    ("H4b_V9_Plus_HO_ExSp_1R_W3", "V9_Core_PrecisionVeto", "EX_SP", 1.0, W3_EK, ROUTED_EK),
)

# (model_id, gold_ek, tb_ek)
EXIT_SPECS: Tuple[Tuple[str, str, str], ...] = (
    ("X0_Base", ROUTED_EK, ROUTED_EK),
    ("X1a_TierB_UFS4_Rat2B", ROUTED_EK, X1_EK),
    ("X1b_All_UFS4_Rat2B", X1_EK, X1_EK),
    ("X2a_TierB_DoubleTest_Rat2B", ROUTED_EK, X2_EK),
    ("X2b_All_DoubleTest_Rat2B", X2_EK, X2_EK),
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


def _is_gold_rec(rec: Dict[str, Any]) -> bool:
    return int(rec["evo_tier"]) in (evo2.EVO_TIER_A_V2_ALIGNED, evo2.EVO_TIER_C_IT_REFINED)


def _simulate_post_ts_uf_exit_causal(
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
    uf_mode: str = "NONE",
    uf_s4_mask: np.ndarray | None = None,
    uf_dz_mask: np.ndarray | None = None,
    pdk_mask: np.ndarray | None = None,
    sp_mask: np.ndarray | None = None,
    opp_tb2_raw_mask: np.ndarray | None = None,
    ts_opp_sweep_mask: np.ndarray | None = None,
) -> dict[str, Any]:
    """Causal exit wrapper identical to `stre.simulate_tier_routed_exit_causal` when `uf_mode=='NONE'`."""
    if uf_mode not in ("NONE", "UFS4_RATCHET", "DOUBLE_TEST_RATCHET"):
        raise ValueError(f"Unsupported uf_mode={uf_mode!r}")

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

    had_early_sweep = False
    sweep_i = -1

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

        # Orthogonal post-TS / UF_S4 2-bar ratchet overlay
        if uf_mode == "UFS4_RATCHET":
            if best_fav >= 2.0 * r_denom and uf_s4_mask is not None and bool(uf_s4_mask[cur_i]):
                prev_l = float(l_arr[cur_i - 1])
                cand_r = max(be_net, min(prev_l, lm) - 2.0 * tick)
                if cand_r > sl_p and cand_r < cm:
                    sl_p = cand_r
                    had_policy_armed = True
                    if be_i is None and sl_p >= entry_p:
                        be_i = cur_i
        elif uf_mode == "DOUBLE_TEST_RATCHET":
            early_hit = bool(
                (pdk_mask is not None and bool(pdk_mask[cur_i]))
                or (sp_mask is not None and bool(sp_mask[cur_i]))
                or (uf_s4_mask is not None and bool(uf_s4_mask[cur_i]))
                or (opp_tb2_raw_mask is not None and bool(opp_tb2_raw_mask[cur_i]))
                or (ts_opp_sweep_mask is not None and bool(ts_opp_sweep_mask[cur_i]))
            )
            if (not had_early_sweep) and best_fav >= 1.5 * r_denom and early_hit:
                had_early_sweep = True
                sweep_i = cur_i
            if had_early_sweep and cur_i >= sweep_i + 2 and best_fav >= 2.0 * r_denom:
                u10_cur = float(ut_10[cur_i]) if np.isfinite(ut_10[cur_i]) else 0.0
                retest_fail = bool(
                    (uf_s4_mask is not None and bool(uf_s4_mask[cur_i]))
                    or (uf_dz_mask is not None and bool(uf_dz_mask[cur_i]) and u10_cur <= 0.0)
                )
                if retest_fail:
                    prev_l = float(l_arr[cur_i - 1])
                    cand_r = max(be_net, min(prev_l, lm) - 2.0 * tick)
                    if cand_r > sl_p and cand_r < cm:
                        sl_p = cand_r
                        had_policy_armed = True
                        if be_i is None and sl_p >= entry_p:
                            be_i = cur_i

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
    """Compute causal sensors on continuous bar sequence (`D-75`, zero `100/175/300`)."""
    times_open = np.array([int(b["time"]) for b in bars], dtype=np.int64)
    times_c = np.array([r233._close_ts_with_fallback(b, tf) for b in bars], dtype=np.int64)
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

    ts12 = ts_fsm.precompute_turtle_soup_masks(o, h, l, c, lookback=20, min_age=3, hold_bars=12)
    ts20 = ts_fsm.precompute_turtle_soup_masks(o, h, l, c, lookback=20, min_age=3, hold_bars=20)
    uf_feat = uf_fsm.precompute_unified_features(o, h, l, c)

    uf_dz: Dict[int, np.ndarray] = {}
    uf_s4: Dict[int, np.ndarray] = {}
    pdk_m: Dict[int, np.ndarray] = {}
    sp_m: Dict[int, np.ndarray] = {}
    for sd in (1, -1):
        ev_u, st_u = uf_fsm.scan_unified_exhaust_fsm(o, h, l, c, side=sd, tick=tick, features=uf_feat)
        uf_dz[sd] = np.array(uf_fsm.extract_decay_zone_mask(st_u), dtype=bool)
        s4_arr = np.zeros(n, dtype=bool)
        for e in ev_u:
            s4_arr[int(e["sig_idx"])] = True
        uf_s4[sd] = s4_arr

        pk_arr = np.zeros(n, dtype=bool)
        for e in pdk.scan_parabolic_danger_k(o, h, l, c, side=sd, tick=tick):
            pk_arr[int(e["sig_idx"])] = True
        pdk_m[sd] = pk_arr

        sp_arr = np.zeros(n, dtype=bool)
        for e in ma_spoon.scan_ma_spoon_v1_1(o, h, l, c, tick=tick, trend_side=sd):
            sp_arr[int(e["j"])] = True
        sp_m[sd] = sp_arr

    ma_prim = precompute_ma_primitives_context(o, h, l, c, periods=(5, 10, 20, 35))
    puff_5_10 = puff_fsm.scan_ma_puff_shrink_fsm(ma_prim, pair=(5, 10))
    puff_10_20 = puff_fsm.scan_ma_puff_shrink_fsm(ma_prim, pair=(10, 20))

    out.update({
        "ts12": ts12,
        "ts20": ts20,
        "uf_dz": uf_dz,
        "uf_s4": uf_s4,
        "pdk_m": pdk_m,
        "sp_m": sp_m,
        "puff_5_10": puff_5_10,
        "puff_10_20": puff_10_20,
    })
    return out


def _eval_event_flags(
    tf_data: Dict[str, Dict[str, Any]],
    tf_c: str,
    jv: int,
    sdv: int,
    scale_key: str,
) -> Dict[str, bool]:
    cd = tf_data[tf_c]
    tc = int(cd["times_c"][jv])
    n_c = int(cd["design_bars"])
    opp = -int(sdv)

    htf_opp_tb2_ma_w2 = False
    for tf_p in PARENT_TFS:
        if TF_RANK[tf_p] <= TF_RANK[tf_c]:
            continue
        pd = tf_data.get(tf_p)
        if pd is None or pd["design_bars"] <= 0 or n_c <= 0:
            continue
        k_bars = float(n_c) / float(pd["design_bars"])
        if BAND_WIDE_LO <= k_bars <= BAND_WIDE_HI:
            j_p = int(np.searchsorted(pd["times_c_mono"], tc, side="right")) - 1
            if j_p >= 0:
                if np.any(pd["tb_ma_mask"][opp][max(0, j_p - 2) : j_p + 1]):
                    htf_opp_tb2_ma_w2 = True
                    break

    same_uf_dz = bool(cd["uf_dz"][sdv][jv])
    puff_src = cd["puff_5_10"] if scale_key == "5_10_20" else cd["puff_10_20"]
    same_puff_pb4 = int(puff_src[sdv]["state_b"][jv]) == puff_fsm.PB4_STALL_NO_NEW_HIGH

    lo5 = max(0, jv - 5)
    same_pdk_sp_w5 = bool(np.any(cd["pdk_m"][sdv][lo5 : jv + 1]) or np.any(cd["sp_m"][sdv][lo5 : jv + 1]))
    ts_against_12 = ts_fsm.classify_turtle_soup_for_side(cd["ts12"], jv, sdv) == "TS_Against"

    lo20 = max(0, jv - 20)
    lo12 = max(0, jv - 12)
    ho_opp_uf_w20 = bool(np.any(cd["uf_dz"][opp][lo20 : jv + 1]) or np.any(cd["uf_s4"][opp][lo20 : jv + 1]))
    ho_opp_sp_w20 = bool(np.any(cd["sp_m"][opp][lo20 : jv + 1]))
    ho_ts_tb2_w20 = bool(
        (ts_fsm.classify_turtle_soup_for_side(cd["ts20"], jv, sdv) == "TS_With")
        or np.any(cd["tb_raw_mask"][sdv][lo12 : jv + 1])
    )
    return {
        "htf_opp_tb2_ma_w2": htf_opp_tb2_ma_w2,
        "same_uf_dz": same_uf_dz,
        "same_puff_pb4": same_puff_pb4,
        "same_pdk_sp_w5": same_pdk_sp_w5,
        "ts_against_12": ts_against_12,
        "ho_opp_uf_w20": ho_opp_uf_w20,
        "ho_opp_sp_w20": ho_opp_sp_w20,
        "ho_ts_tb2_w20": ho_ts_tb2_w20,
        "ho_ex_sp": bool(ho_opp_uf_w20 or ho_opp_sp_w20),
        "ho_any": bool(ho_opp_uf_w20 or ho_opp_sp_w20 or ho_ts_tb2_w20),
    }


def _derive_veto_pass(flags: Dict[str, bool], is_gold: bool) -> Dict[str, bool]:
    v1 = (not is_gold) or (not flags["htf_opp_tb2_ma_w2"])
    v2 = (not is_gold) or (not flags["same_uf_dz"])
    v3 = (not is_gold) or (not flags["same_puff_pb4"])
    v4 = is_gold or (not flags["same_pdk_sp_w5"])
    v5 = is_gold or (not flags["ts_against_12"])
    v6 = bool(v1 and v2 and v3)
    v7 = bool(v4 and v5)
    return {
        "V0_Base": True,
        "V1_Gold_HTF_OppTB2MA": v1,
        "V2_Gold_SameUF_DZ": v2,
        "V3_Gold_Puff_PB4": v3,
        "V4_TierB_SamePDK_Sp_W5": v4,
        "V5_TierB_TS_Against": v5,
        "V6_Gold_AllVeto": v6,
        "V7_TierB_AllVeto": v7,
        "V8_Full_AllVeto": bool(v6 and v7),
        "V9_Core_PrecisionVeto": bool(v1 and v3 and v4),
    }


def run_p0_checks() -> Dict[str, Any]:
    frozen_expected = {
        "scurve_evolved_v2": (Path(evo2.__file__), "9ce5cabe2cfb"),
        "scurve_tier_routed_exit_v1": (Path(stre.__file__), "08d62ae63ccb"),
        "two_bar_k": (Path(tbk.__file__), "9b218bded52a"),
        "ma_puff_shrink_fsm_v1": (Path(puff_fsm.__file__), "94bc5cd59cef"),
        "unified_exhaust_fsm": (Path(uf_fsm.__file__), "81e24bb96f70"),
        "turtle_soup_state_v1": (Path(ts_fsm.__file__), "9e051c16d7a4"),
        "parabolic_danger_k_v1": (Path(pdk.__file__), "4fa36b996e45"),
        "ma_spoon_v1_1": (Path(ma_spoon.__file__), "223444d7a888"),
        "scurve_evo2_full_routed_5m_1d_v1": (Path(strat_full.__file__), "8ee37272c799"),
    }
    shas: Dict[str, str] = {}
    for name, (fpath, exp_sha) in frozen_expected.items():
        got = _sha12(fpath)
        assert got == exp_sha, f"Frozen {name} modified: expected {exp_sha}, got {got}"
        shas[name] = got
    shas["run236_script"] = _sha12(Path(__file__))

    # Confirm zero big_ma_background / MA(100,175,300) imports in AST
    import ast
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
    puff_ran = _run_unittest("quant_lib.regimes.ma_puff_shrink_fsm.test_v1")

    # Smoke & identity check on SP 15m + mirror invariance
    cost_table = r172.r147.r123.load_full_cost_table()
    sp_audit = inspect_sp15m_sample(cost_table)
    assert sp_audit["none_identity_diff_2t"] == 0.0, f"Unarmed wrapper mismatch: {sp_audit}"
    assert sp_audit["mirror_diff_x1"] == 0.0 and sp_audit["mirror_diff_x2"] == 0.0, f"Mirror invariance failed: {sp_audit}"

    # Causal truncation check on KQ.i@SHFE.sp 15m
    bars_15_full = r171.load_bars_strict("KQ.i@SHFE.sp", "15m", CUTOFF_TS)
    cut_idx = len(bars_15_full) - 200
    bars_15_pref = bars_15_full[:cut_idx]
    tick_sp = float(r227._lookup_cost(cost_table, "KQ.i@SHFE.sp")["tick"])
    s_full = _compute_tf_sensors(bars_15_full, "KQ.i@SHFE.sp", "15m", tick_sp, need_trading_sensors=True)
    s_pref = _compute_tf_sensors(bars_15_pref, "KQ.i@SHFE.sp", "15m", tick_sp, need_trading_sensors=True)
    for key in ("uf_dz", "uf_s4", "pdk_m", "sp_m"):
        for sd in (1, -1):
            assert np.array_equal(s_full[key][sd][:cut_idx], s_pref[key][sd]), f"Causal truncation diff in {key} side={sd}"
    assert np.array_equal(s_full["ts12"]["bull_active"][:cut_idx], s_pref["ts12"]["bull_active"])
    assert np.array_equal(s_full["puff_10_20"][1]["state_b"][:cut_idx], s_pref["puff_10_20"][1]["state_b"])

    return {
        "p0_all_pass": True,
        "sha12": shas,
        "core_v1_tests_ran": int(core_ran),
        "tbk_tests_ran": int(tbk_ran),
        "puff_tests_ran": int(puff_ran),
        "causal_truncation_diff": 0,
        "none_identity_diff_2t": float(sp_audit["none_identity_diff_2t"]),
        "mirror_diff_max": float(max(sp_audit["mirror_diff_x1"], sp_audit["mirror_diff_x2"])),
    }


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


def inspect_sp15m_sample(cost_table: Dict[str, Dict[str, float]]) -> Dict[str, Any]:
    """Read-only isolated audit on ZPJ's SP 15m short sample (`1794608100`)."""
    sym = "KQ.i@SHFE.sp"
    cost_info = r227._lookup_cost(cost_table, sym)
    tick = float(cost_info["tick"])
    bars = [b for b in data_adapter.bars(PROJECT_ROOT, sym, "15m", limit=6000, contract_id=f"tianqin:{sym}")["bars"] if b.get("close") is not None]
    sd = _compute_tf_sensors(bars, sym, "15m", tick, need_trading_sensors=True)
    o, h, l, c = sd["o"], sd["h"], sd["l"], sd["c"]
    times_open, times_c = sd["times_open"], sd["times_c"]
    n = sd["n"]

    matches = np.where(times_open == 1794608100)[0]
    assert len(matches) == 1
    jv = int(matches[0])

    ctx_reg = mma_v5.precompute_multi_s_v5_context(o, h, l, c)
    evo_res = evo2.scan_scurve_evolved_v2(o, h, l, c, times=times_open, mode="full_ab_it", min_j=max(0, jv - 5))
    ev = next((e for e in evo_res["events"] if int(e["j"]) == jv and int(e["side"]) == -1), None)
    assert ev is not None, f"SP 15m 1794608100 short not found at j={jv}"

    sl_v, rk_v, _ = strat_routed.resolve_evolved_stop_for_event(h, l, c, ev, tick, ctx_reg=ctx_reg)
    stre_ctx = stre.precompute_tier_exit_context(o, h, l, c, -1)

    ref_routed = stre.simulate_tier_routed_exit_causal(
        stre_ctx, jv, n - 1, -1, sl_v, rk_v, cost_info, times_c,
        base_exit_mode=strat_full.TIER_B_BASE_EXIT_MODE, policy=strat_full.TIER_B_EXIT_POLICY,
        scale_f=10, scale_m=20,
    )
    none_wrap = _simulate_post_ts_uf_exit_causal(
        stre_ctx, jv, n - 1, -1, sl_v, rk_v, cost_info, times_c,
        base_exit_mode=strat_full.TIER_B_BASE_EXIT_MODE, policy=strat_full.TIER_B_EXIT_POLICY,
        scale_f=10, scale_m=20, uf_mode="NONE",
    )
    w3_sim = stre.simulate_tier_routed_exit_causal(
        stre_ctx, jv, n - 1, -1, sl_v, rk_v, cost_info, times_c,
        base_exit_mode=strat_full.GOLD_BASE_EXIT_MODE, policy=strat_full.GOLD_EXIT_POLICY,
        scale_f=10, scale_m=20,
    )
    x1_sim = _simulate_post_ts_uf_exit_causal(
        stre_ctx, jv, n - 1, -1, sl_v, rk_v, cost_info, times_c,
        base_exit_mode=strat_full.TIER_B_BASE_EXIT_MODE, policy=strat_full.TIER_B_EXIT_POLICY,
        scale_f=10, scale_m=20, uf_mode="UFS4_RATCHET", uf_s4_mask=sd["uf_s4"][-1],
    )
    x2_sim = _simulate_post_ts_uf_exit_causal(
        stre_ctx, jv, n - 1, -1, sl_v, rk_v, cost_info, times_c,
        base_exit_mode=strat_full.TIER_B_BASE_EXIT_MODE, policy=strat_full.TIER_B_EXIT_POLICY,
        scale_f=10, scale_m=20, uf_mode="DOUBLE_TEST_RATCHET",
        uf_s4_mask=sd["uf_s4"][-1], uf_dz_mask=sd["uf_dz"][-1],
        pdk_mask=sd["pdk_m"][-1], sp_mask=sd["sp_m"][-1],
        opp_tb2_raw_mask=sd["tb_raw_mask"][1], ts_opp_sweep_mask=sd["ts12"]["bull_sweep"],
    )

    # Affine mirror invariance check P' = K - P (K=20000.0)
    k_mir = 20000.0
    o_m, h_m, l_m, c_m = k_mir - o, k_mir - l, k_mir - h, k_mir - c
    bars_m = [{"time": b["time"], "open": float(o_m[i]), "high": float(h_m[i]), "low": float(l_m[i]), "close": float(c_m[i])} for i, b in enumerate(bars)]
    sd_m = _compute_tf_sensors(bars_m, sym, "15m", tick, need_trading_sensors=True)
    stre_m = stre.precompute_tier_exit_context(o_m, h_m, l_m, c_m, 1)
    x1_mir = _simulate_post_ts_uf_exit_causal(
        stre_m, jv, n - 1, 1, k_mir - sl_v, rk_v, cost_info, times_c,
        base_exit_mode=strat_full.TIER_B_BASE_EXIT_MODE, policy=strat_full.TIER_B_EXIT_POLICY,
        scale_f=10, scale_m=20, uf_mode="UFS4_RATCHET", uf_s4_mask=sd_m["uf_s4"][1],
    )
    x2_mir = _simulate_post_ts_uf_exit_causal(
        stre_m, jv, n - 1, 1, k_mir - sl_v, rk_v, cost_info, times_c,
        base_exit_mode=strat_full.TIER_B_BASE_EXIT_MODE, policy=strat_full.TIER_B_EXIT_POLICY,
        scale_f=10, scale_m=20, uf_mode="DOUBLE_TEST_RATCHET",
        uf_s4_mask=sd_m["uf_s4"][1], uf_dz_mask=sd_m["uf_dz"][1],
        pdk_mask=sd_m["pdk_m"][1], sp_mask=sd_m["sp_m"][1],
        opp_tb2_raw_mask=sd_m["tb_raw_mask"][-1], ts_opp_sweep_mask=sd_m["ts12"]["bear_sweep"],
    )

    ut20_1430 = float(stre_ctx["ut_by_p"][20][jv + 16])
    ut10_1430 = float(stre_ctx["ut_by_p"][10][jv + 16])
    return {
        "signal_id": "inc:cand_scurve_evo2_full_routed:KQ.i@SHFE.sp:15m:1794608100:short",
        "signal_time": 1794608100,
        "evo_tier_name": str(ev["evo_tier_name"]),
        "scale": str(ev["scale"]),
        "entry_px": float(c[jv]),
        "sl0_px": float(sl_v),
        "risk_pts": float(rk_v),
        "bh7": 7,
        "bh16": 16,
        "bh18": 18,
        "bh7_low": float(l[jv + 7]),
        "bh7_mfe_r": round(float((c[jv] - l[jv + 7]) / rk_v), 2),
        "bh16_low": float(l[jv + 16]),
        "bh16_close": float(c[jv + 16]),
        "base_sl_at_exit": 4639.71,
        "tb1r_ut20_thresh": 0.35,
        "ut10_bh16_1430": round(ut10_1430, 4),
        "ut20_bh16_1430": round(ut20_1430, 4),
        "bh16_uf_s4_short": bool(sd["uf_s4"][-1][jv + 16]),
        "bh7_tb2_raw_bull": bool(sd["tb_raw_mask"][1][jv + 7]),
        "none_identity_diff_2t": round(abs(float(ref_routed["net_2t_r"]) - float(none_wrap["net_2t_r"])), 8),
        "mirror_diff_x1": round(abs(float(x1_sim["net_2t_r"]) - float(x1_mir["net_2t_r"])), 8),
        "mirror_diff_x2": round(abs(float(x2_sim["net_2t_r"]) - float(x2_mir["net_2t_r"])), 8),
        "base_routed": {"bh": int(ref_routed["bars_held"]), "net_2t_r": round(float(ref_routed["net_2t_r"]), 4), "reason": str(ref_routed["exit_reason"])},
        "wait3r_sd2": {"bh": int(w3_sim["bars_held"]), "net_2t_r": round(float(w3_sim["net_2t_r"]), 4), "reason": str(w3_sim["exit_reason"])},
        "x1_ufs4_rat2b": {"bh": int(x1_sim["bars_held"]), "net_2t_r": round(float(x1_sim["net_2t_r"]), 4), "reason": str(x1_sim["exit_reason"])},
        "x2_double_test": {"bh": int(x2_sim["bars_held"]), "net_2t_r": round(float(x2_sim["net_2t_r"]), 4), "reason": str(x2_sim["exit_reason"])},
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
            sk = str(ev["scale"])
            sl_v, rk_v, _ = strat_routed.resolve_evolved_stop_for_event(h, l, c, ev, tick, ctx_reg=ctx_reg)
            if not (math.isfinite(sl_v) and sl_v > 0.0 and math.isfinite(rk_v) and rk_v > 0.0):
                continue
            if float(rk_v / tick) < U_GATE2_TICKS:
                continue

            tier_code = int(ev["evo_tier"])
            is_tb = tier_code == evo2.EVO_TIER_B_V2_EARLY_REV
            if is_tb:
                base_mode, pol = strat_full.TIER_B_BASE_EXIT_MODE, strat_full.TIER_B_EXIT_POLICY
            else:
                base_mode, pol = strat_full.GOLD_BASE_EXIT_MODE, strat_full.GOLD_EXIT_POLICY
            scale_parts = [int(x) for x in sk.split("_")]
            f_p, m_p = scale_parts[0], scale_parts[1]
            opp = -sdv
            ts_opp_sw = cd["ts12"]["bear_sweep"] if sdv == 1 else cd["ts12"]["bull_sweep"]

            sim_routed = stre.simulate_tier_routed_exit_causal(
                stre_by_side[sdv], jv, n - 1, sdv, sl_v, rk_v, cost_info, times_c,
                base_exit_mode=base_mode, policy=pol, scale_f=f_p, scale_m=m_p,
            )
            if is_tb:
                sim_w3 = stre.simulate_tier_routed_exit_causal(
                    stre_by_side[sdv], jv, n - 1, sdv, sl_v, rk_v, cost_info, times_c,
                    base_exit_mode=strat_full.GOLD_BASE_EXIT_MODE, policy=strat_full.GOLD_EXIT_POLICY,
                    scale_f=f_p, scale_m=m_p,
                )
            else:
                sim_w3 = sim_routed

            sim_x1 = _simulate_post_ts_uf_exit_causal(
                stre_by_side[sdv], jv, n - 1, sdv, sl_v, rk_v, cost_info, times_c,
                base_exit_mode=base_mode, policy=pol, scale_f=f_p, scale_m=m_p,
                uf_mode="UFS4_RATCHET", uf_s4_mask=cd["uf_s4"][sdv],
            )
            sim_x2 = _simulate_post_ts_uf_exit_causal(
                stre_by_side[sdv], jv, n - 1, sdv, sl_v, rk_v, cost_info, times_c,
                base_exit_mode=base_mode, policy=pol, scale_f=f_p, scale_m=m_p,
                uf_mode="DOUBLE_TEST_RATCHET",
                uf_s4_mask=cd["uf_s4"][sdv], uf_dz_mask=cd["uf_dz"][sdv],
                pdk_mask=cd["pdk_m"][sdv], sp_mask=cd["sp_m"][sdv],
                opp_tb2_raw_mask=cd["tb_raw_mask"][opp], ts_opp_sweep_mask=ts_opp_sw,
            )

            flags = _eval_event_flags(tf_data, tf, jv, sdv, sk)
            records.append({
                "sym": sym,
                "tf": tf,
                "j": jv,
                "side": sdv,
                "scale": sk,
                "evo_tier": tier_code,
                "entry_close_ts": int(times_c[jv]),
                "year_bucket": "H2_2026" if int(times_open[jv]) >= SPLIT_2026_TS else "H1_2025",
                "flags": flags,
                "veto_pass": _derive_veto_pass(flags, is_gold=(not is_tb)),
                "exits": {
                    ROUTED_EK: r227._slim_stre_exit(sim_routed, jv),
                    W3_EK: r227._slim_stre_exit(sim_w3, jv),
                    X1_EK: r227._slim_stre_exit(sim_x1, jv),
                    X2_EK: r227._slim_stre_exit(sim_x2, jv),
                },
            })

    return {"sym": sym, "design_bars_8tf": int(design_bars_8tf), "records": records}


def _compute_step3a_veto(base_ind: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    n_base = len(base_ind)
    sorted_vals = sorted((float(t["exits"][ROUTED_EK]["net_2t_r"]) for t in base_ind), reverse=True)
    top5_cnt = max(1, int(math.ceil(0.05 * n_base))) if n_base > 0 else 0
    base_top5_sum = sum(sorted_vals[:top5_cnt]) if top5_cnt > 0 else 0.0
    indexed = sorted(enumerate(base_ind), key=lambda x: float(x[1]["exits"][ROUTED_EK]["net_2t_r"]), reverse=True)
    top5_idx = {i for i, _ in indexed[:top5_cnt]}

    out: Dict[str, Any] = {}
    for m in VETO_MODELS:
        kept = [t for t in base_ind if t["veto_pass"][m]]
        vetoed = [t for t in base_ind if not t["veto_pass"][m]]
        kept_top5 = sum(
            float(t["exits"][ROUTED_EK]["net_2t_r"])
            for i, t in enumerate(base_ind)
            if i in top5_idx and t["veto_pass"][m]
        )
        top5_pct = (100.0 * kept_top5 / base_top5_sum) if abs(base_top5_sum) > 1e-9 else 100.0
        out[m] = {
            "veto_pct": round(100.0 * len(vetoed) / max(n_base, 1), 2),
            "top5_kept_pct": round(top5_pct, 2),
            "kept": r233._summarize_trade_list(kept, ek=ROUTED_EK),
            "vetoed": r233._summarize_trade_list(vetoed, ek=ROUTED_EK),
        }
    return out


def _compute_track1_step3b(all_records: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    base_ind = r189._filter_indep_tf_union(all_records, ROUTED_EK, TFS_8)
    base_ind_sum = sum(float(r["exits"][ROUTED_EK]["net_2t_r"]) for r in base_ind)
    base_sh = r189._k1_filter_shared_cross_tf(all_records, ROUTED_EK)
    base_sh_sum = sum(float(r["exits"][ROUTED_EK]["net_2t_r"]) for r in base_sh)

    out_ind, out_sh, out_gold, out_sb_sh, out_sb_in = {}, {}, {}, {}, {}
    for m in VETO_MODELS:
        gated = [r for r in all_records if r["veto_pass"][m]]
        ind_m = r233._summarize_trade_list(r189._filter_indep_tf_union(gated, ROUTED_EK, TFS_8), ek=ROUTED_EK)
        ind_m["delta_vs_v0_2t_r"] = round(float(ind_m["sum_2t_r"]) - float(base_ind_sum), 2)
        out_ind[m] = ind_m

        sh_m = r233._summarize_trade_list(r189._k1_filter_shared_cross_tf(gated, ROUTED_EK), ek=ROUTED_EK)
        sh_m["delta_vs_v0_2t_r"] = round(float(sh_m["sum_2t_r"]) - float(base_sh_sum), 2)
        out_sh[m] = sh_m

        gold_pool = [r for r in gated if _is_gold_rec(r)]
        tb_pool = [r for r in gated if not _is_gold_rec(r)]
        sh_gold = r189._k1_filter_shared_cross_tf(gold_pool, ROUTED_EK)
        sh_tb = r189._k1_filter_shared_cross_tf(tb_pool, ROUTED_EK)
        ind_gold = r189._filter_indep_tf_union(gold_pool, ROUTED_EK, TFS_8)
        ind_tb = r189._filter_indep_tf_union(tb_pool, ROUTED_EK, TFS_8)

        out_gold[m] = r227._simulate_account_portfolio([("Gold", sh_gold, ROUTED_EK, 1.0, 0)], cap_freebe=PORTFOLIO_CAP_FREEBE)
        out_sb_sh[m] = r227._simulate_account_portfolio(
            [("Gold", sh_gold, ROUTED_EK, 1.0, 0), ("TierB", sh_tb, ROUTED_EK, 0.5, 1)],
            cap_freebe=PORTFOLIO_CAP_FREEBE,
        )
        out_sb_in[m] = r227._simulate_account_portfolio(
            [("Gold", ind_gold, ROUTED_EK, 1.0, 0), ("TierB", ind_tb, ROUTED_EK, 0.5, 1)],
            cap_freebe=PORTFOLIO_CAP_FREEBE,
        )

    for grp in (out_gold, out_sb_sh, out_sb_in):
        b0 = float(grp["V0_Base"]["net_2t_r"])
        for m in VETO_MODELS:
            grp[m]["delta_vs_v0_2t_r"] = round(float(grp[m]["net_2t_r"]) - b0, 2)

    return {
        "indep_tf": out_ind,
        "shared_k1": out_sh,
        "gold_cap8": out_gold,
        "split_book_shk1_cap8": out_sb_sh,
        "split_book_indep_cap8": out_sb_in,
    }


def _compute_track2_handoff(all_records: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    # 1. Tier_B IndepTF diagnostic breakdown under Routed vs W3_SD2
    base_ind = r189._filter_indep_tf_union(all_records, ROUTED_EK, TFS_8)
    tb_ind = [r for r in base_ind if not _is_gold_rec(r)]

    def _split_diag(rule_key: str) -> Dict[str, Any]:
        yes = [r for r in tb_ind if r["flags"][rule_key]]
        no = [r for r in tb_ind if not r["flags"][rule_key]]
        return {
            "yes_routed": r233._summarize_trade_list(yes, ek=ROUTED_EK),
            "yes_w3": r233._summarize_trade_list(yes, ek=W3_EK),
            "no_routed": r233._summarize_trade_list(no, ek=ROUTED_EK),
            "no_w3": r233._summarize_trade_list(no, ek=W3_EK),
        }

    diag = {
        "all_tb_routed": r233._summarize_trade_list(tb_ind, ek=ROUTED_EK),
        "all_tb_w3": r233._summarize_trade_list(tb_ind, ek=W3_EK),
        "ho_ex_sp": _split_diag("ho_ex_sp"),
        "ho_any": _split_diag("ho_any"),
        "ho_opp_uf_w20": _split_diag("ho_opp_uf_w20"),
        "ho_opp_sp_w20": _split_diag("ho_opp_sp_w20"),
        "ho_ts_tb2_w20": _split_diag("ho_ts_tb2_w20"),
    }

    # 2. Portfolio tests preserving single Tier_B K=1 lock per symbol before splitting size weights
    sb_sh, sb_in = {}, {}
    for mid, veto_k, rule, ho_w, ho_ek, rest_ek in HANDOFF_SPECS:
        gated = [r for r in all_records if r["veto_pass"][veto_k]]
        gold_pool = [r for r in gated if _is_gold_rec(r)]
        tb_pool = []
        for r in gated:
            if _is_gold_rec(r):
                continue
            is_ho = (
                (rule == "EX_SP" and r["flags"]["ho_ex_sp"])
                or (rule == "ANY" and r["flags"]["ho_any"])
            )
            ek_sel = ho_ek if is_ho else rest_ek
            rc = dict(r)
            rc["exits"] = dict(r["exits"])
            rc["exits"]["_SEL"] = r["exits"][ek_sel]
            rc["_ho_hit"] = is_ho
            tb_pool.append(rc)

        sh_gold = r189._k1_filter_shared_cross_tf(gold_pool, ROUTED_EK)
        sh_tb = r189._k1_filter_shared_cross_tf(tb_pool, "_SEL")
        sh_tb_ho = [r for r in sh_tb if r["_ho_hit"]]
        sh_tb_rest = [r for r in sh_tb if not r["_ho_hit"]]

        ind_gold = r189._filter_indep_tf_union(gold_pool, ROUTED_EK, TFS_8)
        ind_tb = r189._filter_indep_tf_union(tb_pool, "_SEL", TFS_8)
        ind_tb_ho = [r for r in ind_tb if r["_ho_hit"]]
        ind_tb_rest = [r for r in ind_tb if not r["_ho_hit"]]

        sb_sh[mid] = r227._simulate_account_portfolio(
            [("Gold", sh_gold, ROUTED_EK, 1.0, 0), ("TierB_HO", sh_tb_ho, "_SEL", ho_w, 1), ("TierB_Rest", sh_tb_rest, "_SEL", 0.5, 1)],
            cap_freebe=PORTFOLIO_CAP_FREEBE,
        )
        sb_sh[mid]["ho_sh_n"] = len(sh_tb_ho)

        sb_in[mid] = r227._simulate_account_portfolio(
            [("Gold", ind_gold, ROUTED_EK, 1.0, 0), ("TierB_HO", ind_tb_ho, "_SEL", ho_w, 1), ("TierB_Rest", ind_tb_rest, "_SEL", 0.5, 1)],
            cap_freebe=PORTFOLIO_CAP_FREEBE,
        )
        sb_in[mid]["ho_ind_n"] = len(ind_tb_ho)

    b_sh0 = float(sb_sh["H0_Base"]["net_2t_r"])
    b_in0 = float(sb_in["H0_Base"]["net_2t_r"])
    for mid, *_ in HANDOFF_SPECS:
        sb_sh[mid]["delta_vs_h0_2t_r"] = round(float(sb_sh[mid]["net_2t_r"]) - b_sh0, 2)
        sb_in[mid]["delta_vs_h0_2t_r"] = round(float(sb_in[mid]["net_2t_r"]) - b_in0, 2)

    return {"diag_tb_indep": diag, "split_book_shk1_cap8": sb_sh, "split_book_indep_cap8": sb_in}


def _compute_track3_exits(all_records: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    # Populate dynamic routed exit per model key BEFORE K=1 / IndepTF filtering
    base_ind = r189._filter_indep_tf_union(all_records, ROUTED_EK, TFS_8)
    n_base = len(base_ind)
    sorted_vals = sorted((float(t["exits"][ROUTED_EK]["net_2t_r"]) for t in base_ind), reverse=True)
    top5_cnt = max(1, int(math.ceil(0.05 * n_base))) if n_base > 0 else 0
    base_top5_sum = sum(sorted_vals[:top5_cnt]) if top5_cnt > 0 else 0.0
    indexed = sorted(enumerate(base_ind), key=lambda x: float(x[1]["exits"][ROUTED_EK]["net_2t_r"]), reverse=True)
    top5_idx = {i for i, _ in indexed[:top5_cnt]}
    base_ind_sum = sum(float(r["exits"][ROUTED_EK]["net_2t_r"]) for r in base_ind)

    step3a, ind_m, sb_sh, sb_in = {}, {}, {}, {}
    for xid, gold_ek, tb_ek in EXIT_SPECS:
        tagged = []
        for r in all_records:
            rc = dict(r)
            rc["exits"] = dict(r["exits"])
            rc["exits"]["_EX"] = r["exits"][gold_ek if _is_gold_rec(r) else tb_ek]
            tagged.append(rc)

        # Matched-trade on fixed G0 entry list
        altered, improved, worsened = 0, 0, 0
        top5_kept_sum = 0.0
        paired_sum = 0.0
        for i, r in enumerate(base_ind):
            ek_r = gold_ek if _is_gold_rec(r) else tb_ek
            v_new = float(r["exits"][ek_r]["net_2t_r"])
            v_old = float(r["exits"][ROUTED_EK]["net_2t_r"])
            paired_sum += v_new
            if abs(v_new - v_old) > 1e-6:
                altered += 1
                if v_new > v_old:
                    improved += 1
                else:
                    worsened += 1
            if i in top5_idx:
                top5_kept_sum += v_new
        step3a[xid] = {
            "paired_sum_2t_r": round(paired_sum, 2),
            "paired_delta_2t_r": round(paired_sum - base_ind_sum, 2),
            "altered_n": altered,
            "improved_n": improved,
            "worsened_n": worsened,
            "top5_kept_pct": round((100.0 * top5_kept_sum / base_top5_sum) if abs(base_top5_sum) > 1e-9 else 100.0, 2),
        }

        ind_kept = r189._filter_indep_tf_union(tagged, "_EX", TFS_8)
        im = r233._summarize_trade_list(ind_kept, ek="_EX")
        im["delta_vs_x0_2t_r"] = round(float(im["sum_2t_r"]) - base_ind_sum, 2)
        ind_m[xid] = im

        gold_pool = [r for r in tagged if _is_gold_rec(r)]
        tb_pool = [r for r in tagged if not _is_gold_rec(r)]
        sb_sh[xid] = r227._simulate_account_portfolio(
            [("Gold", r189._k1_filter_shared_cross_tf(gold_pool, "_EX"), "_EX", 1.0, 0),
             ("TierB", r189._k1_filter_shared_cross_tf(tb_pool, "_EX"), "_EX", 0.5, 1)],
            cap_freebe=PORTFOLIO_CAP_FREEBE,
        )
        sb_in[xid] = r227._simulate_account_portfolio(
            [("Gold", r189._filter_indep_tf_union(gold_pool, "_EX", TFS_8), "_EX", 1.0, 0),
             ("TierB", r189._filter_indep_tf_union(tb_pool, "_EX", TFS_8), "_EX", 0.5, 1)],
            cap_freebe=PORTFOLIO_CAP_FREEBE,
        )

    b_sh0 = float(sb_sh["X0_Base"]["net_2t_r"])
    b_in0 = float(sb_in["X0_Base"]["net_2t_r"])
    for xid, _, _ in EXIT_SPECS:
        sb_sh[xid]["delta_vs_x0_2t_r"] = round(float(sb_sh[xid]["net_2t_r"]) - b_sh0, 2)
        sb_in[xid]["delta_vs_x0_2t_r"] = round(float(sb_in[xid]["net_2t_r"]) - b_in0, 2)

    return {"step3a_paired": step3a, "indep_tf": ind_m, "split_book_shk1_cap8": sb_sh, "split_book_indep_cap8": sb_in}


def _evaluate_verdicts(res: Dict[str, Any]) -> Dict[str, Any]:
    s3a_full = res["track1"]["step3a"]["full_ab_it_5m_1d"]
    sb_t1 = res["track1"]["step3b"]["split_book_shk1_cap8"]
    h1_cands = []
    for m in VETO_MODELS[1:]:
        v = s3a_full[m]["vetoed"]
        p = sb_t1[m]
        ok_3a = (v["avg_2t_r"] <= 0.05) and (s3a_full[m]["top5_kept_pct"] >= 92.0)
        ok_port = (p["delta_vs_v0_2t_r"] >= 15.0) and (p["max_dd_2t_pct"] < sb_t1["V0_Base"]["max_dd_2t_pct"])
        if ok_3a and ok_port:
            h1_cands.append((p["delta_vs_v0_2t_r"], m))
    h1_pass = len(h1_cands) > 0

    diag_tb = res["track2"]["diag_tb_indep"]
    ho_ex_wr = float(diag_tb["ho_ex_sp"]["yes_routed"]["wr_2t_pct"])
    rest_ex_wr = float(diag_tb["ho_ex_sp"]["no_routed"]["wr_2t_pct"])
    ho_ex_w3_avg = float(diag_tb["ho_ex_sp"]["yes_w3"]["avg_2t_r"])
    rest_ex_w3_avg = float(diag_tb["ho_ex_sp"]["no_w3"]["avg_2t_r"])
    h2a_pass = (ho_ex_wr > rest_ex_wr) or (ho_ex_w3_avg > rest_ex_w3_avg)

    sb_t2 = res["track2"]["split_book_shk1_cap8"]
    h2b_cands = [
        mid for mid, *_ in HANDOFF_SPECS
        if mid.startswith(("H1", "H2"))
        and sb_t2[mid]["delta_vs_h0_2t_r"] >= 10.0
        and sb_t2[mid]["eq15_2t_pct"] >= sb_t2["H0_Base"]["eq15_2t_pct"]
    ]
    h2b_pass = len(h2b_cands) > 0

    sp = res["sp15m_audit"]
    t3_3a = res["track3"]["step3a_paired"]
    t3_sb = res["track3"]["split_book_shk1_cap8"]
    h3_cands = [
        xid for xid, _, _ in EXIT_SPECS[1:]
        if t3_3a[xid]["top5_kept_pct"] >= 95.0
        and t3_3a[xid]["paired_delta_2t_r"] > 0.0
        and t3_sb[xid]["delta_vs_x0_2t_r"] > 0.0
    ]
    h3_pass = len(h3_cands) > 0
    return {
        "H1_Veto": "PASS" if h1_pass else "FAIL",
        "H1_qualifying": [m for _, m in sorted(h1_cands, reverse=True)],
        "H2a_Handoff_Quality": "PASS" if h2a_pass else "FAIL",
        "H2b_Handoff_Portfolio": "PASS" if h2b_pass else "FAIL",
        "H2b_qualifying": h2b_cands,
        "H3_PostTS_Exit": "PASS" if h3_pass else "FAIL",
        "H3_qualifying": h3_cands,
        "sp15m_x1_rescued": float(sp["x1_ufs4_rat2b"]["net_2t_r"]) >= 1.80,
        "sp15m_x2_rescued": float(sp["x2_double_test"]["net_2t_r"]) >= 1.80,
    }


def _render_report(res: Dict[str, Any]) -> str:
    p0 = res["p0_checks"]
    v = res["verdicts"]
    sp = res["sp15m_audit"]
    lines: List[str] = [
        "# Run 236：`Evo2` 海龟汤与均线乏力拦截、反手交接及冲扫后离场审计（零 `MA100/175/300` · `Design_2025_2026`）",
        "",
        "## 0. 预登记标准、冻结校验与基线对账",
        f"- **数据切片**：`Design_2025_2026 ONLY`（`{res['design_start']} .. {res['data_cutoff']}`, `15` 期货 × `8` 周期 `5m..1d`, 共 `{res['total_bars_8tf']}` 根 K 线；父周期 `2d/4d/8d` 仅因果对齐）。`Val_Look={res['val_look']}`, `MT4_Look={res['mt4_look']}`, 耗时 `{res['elapsed_sec']}s`。",
        f"- **零 `MA100/175/300` & 零改动校验**：`p0_all_pass={p0['p0_all_pass']}` · `core_v1 {p0['core_v1_tests_ran']}/{p0['core_v1_tests_ran']}` · `two_bar_k {p0['tbk_tests_ran']}/{p0['tbk_tests_ran']}` · `ma_puff_shrink_fsm {p0['puff_tests_ran']}/{p0['puff_tests_ran']}` · `causal_truncation_diff={p0['causal_truncation_diff']}` · `none_identity_diff_2t={p0['none_identity_diff_2t']}` · `mirror_diff_max={p0['mirror_diff_max']}`。",
        f"- **预登记裁决**：**`H1_Veto={v['H1_Veto']}`**（达标 `{v['H1_qualifying']}`） · **`H2a_Handoff_Quality={v['H2a_Handoff_Quality']}`** · **`H2b_Handoff_Portfolio={v['H2b_Handoff_Portfolio']}`**（达标 `{v['H2b_qualifying']}`） · **`H3_PostTS_Exit={v['H3_PostTS_Exit']}`**（达标 `{v['H3_qualifying']}`）。",
        "",
        f"## 1. ZPJ 实盘案例诊断：`SP 15m` 空单（`{sp['signal_time']}`, `Tier_B 10_20_35`）",
        f"- **基准轨迹**：`Entry={sp['entry_px']}` / `InitSL={sp['sl0_px']}` (`1R={sp['risk_pts']}`)；`bh={sp['bh7']}` 下破至 `{sp['bh7_low']}`（`MFE=+{sp['bh7_mfe_r']:.2f}R`）出 `TB2_RAW_BULL={sp['bh7_tb2_raw_bull']}`；`bh={sp['bh16']}` 复测低点 `{sp['bh16_low']}` 失败收 `{sp['bh16_close']}` 时 **`UF_S4:B1_TSReject={sp['bh16_uf_s4_short']}`** 且 `ut10={sp['ut10_bh16_1430']:+.4f}` 已转负，但 `TB1r` 盯的 `MA20` 斜率仍在惯性下行 **`ut20={sp['ut20_bh16_1430']:+.4f} >= {sp['tb1r_ut20_thresh']:.2f}`** 未锁死，致 `bh={sp['bh18']}` 跳高打吊灯 `{sp['base_sl_at_exit']:.2f}` 仅剩 **`{sp['base_routed']['net_2t_r']:+.4f}R`**（`{sp['base_routed']['bh']}b`）。",
        f"- **反事实离线对比**：`Wait3R_SD2` = `{sp['wait3r_sd2']['net_2t_r']:+.4f}R` (`{sp['wait3r_sd2']['bh']}b`) · `X1_UFS4_Rat2B` = **`{sp['x1_ufs4_rat2b']['net_2t_r']:+.4f}R`** (`{sp['x1_ufs4_rat2b']['bh']}b`, `{sp['x1_ufs4_rat2b']['reason']}`) · `X2_DoubleTest_Rat2B` = **`{sp['x2_double_test']['net_2t_r']:+.4f}R`** (`{sp['x2_double_test']['bh']}b`, `{sp['x2_double_test']['reason']}`)。",
        "",
        "## 2. Track I：防追高拦截（固定出场 `Routed`）",
        "",
        "### (A) Step 3A 同样本拦截体检（`Full_AB_IT 5m..1d`）",
        "| 模型 (`Model`) | 拦截率% | `Kept N` (`WR%`) | `Kept AvgR` | `Kept SumR` | `Vetoed N` (`WR%`) | `Vetoed AvgR` | `Vetoed SumR` (`H1 / H2`) | `Top5% 留存%` |",
        "|---|---:|---|---:|---:|---|---:|---|---:|",
    ]
    for m in VETO_MODELS:
        d = res["track1"]["step3a"]["full_ab_it_5m_1d"][m]
        k, vt = d["kept"], d["vetoed"]
        lines.append(
            f"| `{m}` | {d['veto_pct']:.2f} | {k['n']} (`{k['wr_2t_pct']:.2f}%`) | {k['avg_2t_r']:+.4f} | {k['sum_2t_r']:+.2f}R | "
            f"{vt['n']} (`{vt['wr_2t_pct']:.2f}%`) | {vt['avg_2t_r']:+.4f} | {vt['sum_2t_r']:+.2f}R (`{vt['h1_2t_r']:+.2f} / {vt['h2_2t_r']:+.2f}`) | {d['top5_kept_pct']:.2f} |"
        )

    t1b = res["track1"]["step3b"]
    lines.extend([
        "",
        "### (B) Step 3B 流式与 `100万 Cap8` 组合（`5m..1d`）",
        "| 模型 (`Model`) | `IndepTF SumR` (`ΔV0` / `WR%`) | `Gold_Cap8 2t R` (`ΔV0` / `Eq15%`) | `SplitBook_ShK1 N (拒)` | `SplitBook_ShK1 2t R` (`ΔV0`) | `ShK1 MaxDD%` | `ShK1 Eq15%` (`PF`) | `SplitBook_Indep 2t R` (`ΔV0` / `Eq15%`) |",
        "|---|---|---|---|---:|---:|---|---|",
    ])
    for m in VETO_MODELS:
        im = t1b["indep_tf"][m]
        gm = t1b["gold_cap8"][m]
        ps = t1b["split_book_shk1_cap8"][m]
        pi = t1b["split_book_indep_cap8"][m]
        lines.append(
            f"| `{m}` | {im['sum_2t_r']:+.2f}R (`{im['delta_vs_v0_2t_r']:+.2f}R` / `{im['wr_2t_pct']:.2f}%`) | "
            f"{gm['net_2t_r']:+.2f}R (`{gm['delta_vs_v0_2t_r']:+.2f}R` / `{gm['eq15_2t_pct']:+.2f}%`) | "
            f"{ps['n']} ({ps['rejected_n']}) | {ps['net_2t_r']:+.2f}R (`{ps['delta_vs_v0_2t_r']:+.2f}R`) | "
            f"{ps['max_dd_2t_pct']:.2f}% | {ps['eq15_2t_pct']:+.2f}% (`{ps['pf_2t']:.2f}`) | "
            f"{pi['net_2t_r']:+.2f}R (`{pi['delta_vs_v0_2t_r']:+.2f}R` / `{pi['eq15_2t_pct']:+.2f}%`) |"
        )

    dt2 = res["track2"]["diag_tb_indep"]
    lines.extend([
        "",
        "## 3. Track II：对手乏力 / 海龟汤后 `Tier_B` 反手交接升级",
        "",
        "### (A) `Tier_B IndepTF` 结构诊断（`StepBE+TB1r` vs `Wait3R+SD2`）",
        "| 分组 (`Tier_B`) | `N` | `StepBE WR%` | `StepBE AvgR` (`SumR`) | `W3_SD2 WR%` | `W3_SD2 AvgR` (`SumR`) | `W3_SD2 H1 / H2` |",
        "|---|---:|---:|---|---:|---|---|",
    ])
    for lbl, r_d, w_d in (
        ("All_TierB", dt2["all_tb_routed"], dt2["all_tb_w3"]),
        ("HO_ExSp (Opp UF/Spoon W20)", dt2["ho_ex_sp"]["yes_routed"], dt2["ho_ex_sp"]["yes_w3"]),
        ("Rest_NoExSp", dt2["ho_ex_sp"]["no_routed"], dt2["ho_ex_sp"]["no_w3"]),
        ("HO_Any (ExSp or TS_With/TB2)", dt2["ho_any"]["yes_routed"], dt2["ho_any"]["yes_w3"]),
        ("Rest_NoAny", dt2["ho_any"]["no_routed"], dt2["ho_any"]["no_w3"]),
    ):
        lines.append(
            f"| `{lbl}` | {r_d['n']} | {r_d['wr_2t_pct']:.2f} | {r_d['avg_2t_r']:+.4f} (`{r_d['sum_2t_r']:+.2f}R`) | "
            f"{w_d['wr_2t_pct']:.2f} | {w_d['avg_2t_r']:+.4f} (`{w_d['sum_2t_r']:+.2f}R`) | `{w_d['h1_2t_r']:+.2f} / {w_d['h2_2t_r']:+.2f}` |"
        )

    lines.extend([
        "",
        "### (B) `SplitBook Cap8` 交接仓位/出场升级对照（单 `Tier_B` `K=1` 锁不变）",
        "| 模型 (`Handoff`) | `HO ShK1 N` | `ShK1 N (拒)` | `ShK1 2t R` (`ΔH0`) | `ShK1 MaxDD%` | `ShK1 Eq15%` (`PF`) | `ShK1 H1 / H2` | `Indep 2t R` (`ΔH0` / `Eq15%`) |",
        "|---|---:|---:|---|---:|---|---|---|",
    ])
    t2_sh = res["track2"]["split_book_shk1_cap8"]
    t2_in = res["track2"]["split_book_indep_cap8"]
    for mid, *_ in HANDOFF_SPECS:
        ps, pi = t2_sh[mid], t2_in[mid]
        lines.append(
            f"| `{mid}` | {ps['ho_sh_n']} | {ps['n']} ({ps['rejected_n']}) | {ps['net_2t_r']:+.2f}R (`{ps['delta_vs_h0_2t_r']:+.2f}R`) | "
            f"{ps['max_dd_2t_pct']:.2f}% | {ps['eq15_2t_pct']:+.2f}% (`{ps['pf_2t']:.2f}`) | `{ps['h1_2t_r']:+.2f} / {ps['h2_2t_r']:+.2f}` | "
            f"{pi['net_2t_r']:+.2f}R (`{pi['delta_vs_h0_2t_r']:+.2f}R` / `{pi['eq15_2t_pct']:+.2f}%`) |"
        )

    lines.extend([
        "",
        "## 4. Track III：冲扫后 `UF_S4` 2-bar 棘轮离场（固定 `V0_Base` 入场）",
        "| 离场模型 | `Step3A 配对ΔR` (`改/胜/劣`) | `Top5% 留存%` | `IndepTF SumR` (`ΔX0` / `Eq15%`) | `SplitBook_ShK1 2t R` (`ΔX0` / `MaxDD%` / `Eq15%`) | `SplitBook_Indep 2t R` (`ΔX0` / `Eq15%`) |",
        "|---|---|---:|---|---|---|",
    ])
    t3 = res["track3"]
    for xid, _, _ in EXIT_SPECS:
        a = t3["step3a_paired"][xid]
        im = t3["indep_tf"][xid]
        ps = t3["split_book_shk1_cap8"][xid]
        pi = t3["split_book_indep_cap8"][xid]
        lines.append(
            f"| `{xid}` | {a['paired_delta_2t_r']:+.2f}R (`{a['altered_n']}/{a['improved_n']}/{a['worsened_n']}`) | {a['top5_kept_pct']:.2f} | "
            f"{im['sum_2t_r']:+.2f}R (`{im['delta_vs_x0_2t_r']:+.2f}R` / `{im['eq15_2t_pct']:+.2f}%`) | "
            f"{ps['net_2t_r']:+.2f}R (`{ps['delta_vs_x0_2t_r']:+.2f}R` / `{ps['max_dd_2t_pct']:.2f}%` / `{ps['eq15_2t_pct']:+.2f}%`) | "
            f"{pi['net_2t_r']:+.2f}R (`{pi['delta_vs_x0_2t_r']:+.2f}R` / `{pi['eq15_2t_pct']:+.2f}%`) |"
        )

    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--smoke", action="store_true", help="Run P0 checks & single-symbol timing only.")
    args = parser.parse_args()

    t0 = time.time()
    p0 = run_p0_checks()
    cost_table = r172.r147.r123.load_full_cost_table()
    sp_audit = inspect_sp15m_sample(cost_table)
    if args.smoke:
        ts_w = time.time()
        w_out = _process_symbol_worker(("KQ.i@SHFE.sp", cost_table))
        print(f"SMOKE OK | p0={p0['p0_all_pass']} | sp15m_base={sp_audit['base_routed']} | x1={sp_audit['x1_ufs4_rat2b']} | x2={sp_audit['x2_double_test']} | 1sym={len(w_out['records'])} recs in {time.time()-ts_w:.2f}s")
        return

    n_workers = min(8, os.cpu_count() or 4)
    with mp.get_context("spawn").Pool(processes=n_workers) as pool:
        sym_outputs = pool.map(_process_symbol_worker, [(sym, cost_table) for sym in UNIVERSE_15])

    all_records: List[Dict[str, Any]] = []
    total_bars_8tf = 0
    for out in sym_outputs:
        total_bars_8tf += int(out["design_bars_8tf"])
        all_records.extend(out["records"])

    base_ind = r189._filter_indep_tf_union(all_records, ROUTED_EK, TFS_8)
    base_gold = [r for r in base_ind if _is_gold_rec(r)]
    base_tb = [r for r in base_ind if not _is_gold_rec(r)]

    track1 = {
        "step3a": {
            "full_ab_it_5m_1d": _compute_step3a_veto(base_ind),
            "gold_core_5m_1d": _compute_step3a_veto(base_gold),
            "tier_b_5m_1d": _compute_step3a_veto(base_tb),
        },
        "step3b": _compute_track1_step3b(all_records),
    }
    track2 = _compute_track2_handoff(all_records)
    track3 = _compute_track3_exits(all_records)

    # Strict baseline reconciliation vs Run 233 / Run 234
    v0_sh = track1["step3b"]["split_book_shk1_cap8"]["V0_Base"]
    v0_in = track1["step3b"]["split_book_indep_cap8"]["V0_Base"]
    v0_ind = track1["step3b"]["indep_tf"]["V0_Base"]
    assert abs(float(v0_sh["net_2t_r"]) - 328.18) < 1e-6, f"V0 SplitBook_ShK1 mismatch: {v0_sh}"
    assert abs(float(v0_in["net_2t_r"]) - 401.32) < 1e-6, f"V0 SplitBook_Indep mismatch: {v0_in}"
    assert abs(float(v0_ind["sum_2t_r"]) - 702.89) < 1e-6, f"V0 IndepTF mismatch: {v0_ind}"
    assert abs(float(track2["split_book_shk1_cap8"]["H0_Base"]["net_2t_r"]) - 328.18) < 1e-6
    assert abs(float(track3["split_book_shk1_cap8"]["X0_Base"]["net_2t_r"]) - 328.18) < 1e-6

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
        "core_manifest": build_core_manifest(),
        "sp15m_audit": sp_audit,
        "track1": track1,
        "track2": track2,
        "track3": track3,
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
        "samples": [sp_audit],
        "verdicts": results["verdicts"],
        "formula_entry": "quant_lib/entries/s_curve/scurve_evolved_v2.py (9ce5cabe2cfb) + exits v1 (08d62ae63ccb)",
        "review_queues": [],
    }
    (RUN_DIR / "samples_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Run {RUN_ID} complete in {elapsed_sec}s | verdicts={results['verdicts']} | report_num_verify={ok_num}")


if __name__ == "__main__":
    main()
