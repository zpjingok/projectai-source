#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Run 233 (Explore · D-78 Gate 3 Mounting Backtest):
Mount `f7b66f31` anti-entry regime gates (`big_ma_background/v2` + `two_bar_k`)
onto frozen `cand_scurve_evo2_full_routed` (`Tier_A + Tier_C_IT` [Wait3R+SD2] || `Tier_B` [StepBE+TB1r], `5m..1d`)
on `Design_2025_2026 ONLY` (`Val_Look=0, MT4_Look=0`), with ZERO edits to any existing source `.py` files.

Usage:
    .venv/bin/python quant_lib/backtests/2026-11-26_233_evo2_f7b6_regime_gate_bt_ag_explore/run233_evo2_f7b6_regime_gate_bt.py
"""
from __future__ import annotations

import hashlib
import json
import math
import multiprocessing as mp
import os
import subprocess
import sys
import time
import warnings
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Sequence, Tuple

import numpy as np

warnings.filterwarnings("ignore", category=RuntimeWarning)

RUN_ID = 233
RUN_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = RUN_DIR.parents[2]

R171_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-21_171_ma102035_duckhead_r4_ag_explore"
R172_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-21_172_duckhead_f3_f4_pnl_diag_ag_explore"
R189_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-23_189_scurve_3branch_ablation_ag_explore"
R222_DIR = PROJECT_ROOT / "quant_lib/backtests/2026-11-25_222_v3_c8_s0584_rescue_and_c2_exits_ag_explore"
R227_DIR = PROJECT_ROOT / "quant_lib/backtests/2026-11-26_227_scurve_evo2_gate3_exit_pk_ag_explore"

for _p in (PROJECT_ROOT, PROJECT_ROOT / "research-ui", PROJECT_ROOT / "live_monitor", R171_DIR, R172_DIR, R189_DIR, R222_DIR, R227_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import data_adapter  # noqa: E402
from e08_backtest.core_v1.report import build_core_manifest, verify_report_numbers_in_json  # noqa: E402
from live_monitor.incubator.runner import _strict_close_ts  # noqa: E402
import run171_ma102035_duckhead_r4_explore as r171  # noqa: E402
import run172_duckhead_f3_f4_pnl_diag_explore as r172  # noqa: E402
import run189_scurve_3branch_ablation_explore as r189  # noqa: E402
import run227_scurve_evo2_gate3_exit_pk as r227  # noqa: E402

from quant_lib.entries.s_curve import scurve_evolved_v2 as evo2  # noqa: E402
from quant_lib.exits.scurve_tier_routed_exit import v1 as stre  # noqa: E402
from quant_lib.regimes.big_ma_background import v1 as bmv1, v2 as bmv2  # noqa: E402
from quant_lib.regimes.kline_primitives import two_bar_k as tbk  # noqa: E402
from quant_lib.regimes.multi_ma_s_fsm import v5_ignition_refined as mma_v5  # noqa: E402
from quant_lib.strategies import scurve_evo2_full_routed_5m_1d_v1 as strat_full  # noqa: E402
from quant_lib.strategies import scurve_evolved_v2_routed_v1 as strat_routed  # noqa: E402

DESIGN_START = r189.DESIGN_START
DESIGN_START_TS = r189.DESIGN_START_TS
DATA_CUTOFF = r189.DATA_CUTOFF
CUTOFF_TS = r189.CUTOFF_TS
SPLIT_2026_TS = r189.SPLIT_2026_TS
UNIVERSE_15: Tuple[str, ...] = tuple(r189.UNIVERSE_15)
U_GATE2_TICKS = float(r189.U_GATE2_TICKS)

TFS_8: Tuple[str, ...] = ("5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d")
TFS_5M_30M: Tuple[str, ...] = ("5m", "10m", "15m", "30m")
PARENT_TFS: Tuple[str, ...] = ("15m", "30m", "60m", "120m", "240m", "1d", "2d", "4d", "8d")
ALL_LOAD_TFS: Tuple[str, ...] = ("5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d", "2d", "4d", "8d")
TF_RANK: Dict[str, int] = {tf: i for i, tf in enumerate(ALL_LOAD_TFS)}

TF_SEC: Dict[str, int] = {
    "5m": 300,
    "10m": 600,
    "15m": 900,
    "30m": 1800,
    "60m": 3600,
    "120m": 7200,
    "240m": 14400,
    "1d": 86400,
    "2d": 172800,
    "4d": 345600,
    "8d": 691200,
}

BAND_WIDE_LO = 3.5
BAND_WIDE_HI = 24.0
S1_APPLICABLE_TFS = {"5m", "10m", "15m", "30m", "60m"}

GATES_ORDER: Tuple[str, ...] = (
    "G0_Base_NoGate",
    "G1_Dyn_P2_VetoChopPB",
    "G2_Dyn_P1_Confirm",
    "G3_Dyn_NoAgainst_NoChopPB",
    "G4_S1_P2_VetoChopPB",
    "G5_S1_NoAgainst",
    "G6_OppTB2_SameTF_W3",
    "G7_OppTB2_HTF_W2",
    "G8_OppTB2_HTF_MA_W2",
    "G9_OppTB2_HTF_W5",
    "G10_Combo_DynP2_OppTB2HTF",
    "G11_Combo_S1NoAgainst_OppTB2HTF",
)

KEY_TFS_GATES: Tuple[str, ...] = (
    "G0_Base_NoGate",
    "G1_Dyn_P2_VetoChopPB",
    "G4_S1_P2_VetoChopPB",
    "G5_S1_NoAgainst",
    "G7_OppTB2_HTF_W2",
    "G10_Combo_DynP2_OppTB2HTF",
    "G11_Combo_S1NoAgainst_OppTB2HTF",
)

PORTFOLIO_CAP_FREEBE = 8
ROUTED_EK = "Routed"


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


def run_p0_checks() -> Dict[str, Any]:
    frozen_expected = {
        "scurve_evolved_v2": (Path(evo2.__file__), "9ce5cabe2cfb"),
        "scurve_tier_routed_exit_v1": (Path(stre.__file__), "08d62ae63ccb"),
        "big_ma_background_v1": (Path(bmv1.__file__), "f6eda87ebc71"),
        "big_ma_background_v2": (Path(bmv2.__file__), "94bdb67635f0"),
        "two_bar_k": (Path(tbk.__file__), "9b218bded52a"),
        "scurve_evo2_full_routed_5m_1d_v1": (Path(strat_full.__file__), "8ee37272c799"),
    }
    shas: Dict[str, str] = {}
    for name, (fpath, exp_sha) in frozen_expected.items():
        got = _sha12(fpath)
        assert got == exp_sha, f"Frozen {name} modified: expected {exp_sha}, got {got}"
        shas[name] = got
    shas["run233_script"] = _sha12(Path(__file__))

    proc = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", "e08_backtest/core_v1/tests", "-p", "test_*.py"],
        cwd=str(PROJECT_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    core_ran = 0
    for ln in (proc.stderr + "\n" + proc.stdout).splitlines():
        if ln.startswith("Ran ") and " test" in ln:
            try:
                core_ran = int(ln.split()[1])
            except Exception:
                pass
    assert proc.returncode == 0 and core_ran > 0, f"core_v1 failed:\n{proc.stderr}\n{proc.stdout}"

    bm_v2_ran = _run_unittest("quant_lib.regimes.big_ma_background.test_v2")
    tbk_ran = _run_unittest("quant_lib.regimes.kline_primitives.test_two_bar_k")

    # Causal truncation spot check on KQ.i@CZCE.SH 15m + 60m + 1d
    bars_15_full = r171.load_bars_strict("KQ.i@CZCE.SH", "15m", CUTOFF_TS)
    bars_60_full = r171.load_bars_strict("KQ.i@CZCE.SH", "60m", CUTOFF_TS)
    cut_idx = len(bars_15_full) - 200
    cut_ts_15 = int(_strict_close_ts(bars_15_full[cut_idx - 1], "15m"))
    bars_15_pref = bars_15_full[:cut_idx]
    bars_60_pref = [b for b in bars_60_full if int(_strict_close_ts(b, "60m")) <= cut_ts_15]

    o15_f, h15_f, l15_f, c15_f = r171.bars_to_arrays(bars_15_full)
    o15_p, h15_p, l15_p, c15_p = r171.bars_to_arrays(bars_15_pref)
    to15_f = np.array([int(b["time"]) for b in bars_15_full], dtype=np.int64)
    to15_p = np.array([int(b["time"]) for b in bars_15_pref], dtype=np.int64)
    ev_f = {(int(e["j"]), int(e["side"])) for e in evo2.scan_scurve_evolved_v2(o15_f, h15_f, l15_f, c15_f, times=to15_f, mode="full_ab_it")["events"] if int(e["j"]) < cut_idx}
    ev_p = {(int(e["j"]), int(e["side"])) for e in evo2.scan_scurve_evolved_v2(o15_p, h15_p, l15_p, c15_p, times=to15_p, mode="full_ab_it")["events"]}
    assert ev_f == ev_p, f"evo2 causal truncation mismatch: diff={ev_f ^ ev_p}"

    o60_f, h60_f, l60_f, c60_f = r171.bars_to_arrays(bars_60_full)
    o60_p, h60_p, l60_p, c60_p = r171.bars_to_arrays(bars_60_pref)
    r60_f = bmv2.classify_big_ma_background_v2(bmv1.precompute_big_ma_background(o60_f, h60_f, l60_f, c60_f, periods=(20, 35, 60)), 1)["f2_m2"][: len(bars_60_pref)]
    r60_p = bmv2.classify_big_ma_background_v2(bmv1.precompute_big_ma_background(o60_p, h60_p, l60_p, c60_p, periods=(20, 35, 60)), 1)["f2_m2"]
    assert np.array_equal(r60_f, r60_p), "big_ma_background/v2 causal truncation mismatch"

    tb_f = {(int(x["sig_idx"]), int(x["side"])) for x in tbk.scan_two_bar_k(bars_15_full, "KQ.i@CZCE.SH", mode="TB2_SweepReclaim", apply_cooldown=False) if int(x["sig_idx"]) < cut_idx}
    tb_p = {(int(x["sig_idx"]), int(x["side"])) for x in tbk.scan_two_bar_k(bars_15_pref, "KQ.i@CZCE.SH", mode="TB2_SweepReclaim", apply_cooldown=False)}
    assert tb_f == tb_p, "two_bar_k causal truncation mismatch"

    return {
        "p0_all_pass": True,
        "sha12": shas,
        "core_v1_tests_ran": int(core_ran),
        "bm_v2_tests_ran": int(bm_v2_ran),
        "tbk_tests_ran": int(tbk_ran),
        "causal_truncation_diff": 0,
    }


def _close_ts_with_fallback(bar: Dict[str, Any], tf: str) -> int:
    if tf in ("5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d", "2d"):
        return int(_strict_close_ts(bar, tf))
    return int(bar["time"]) + int(TF_SEC[tf])


def _prepare_tf_context_for_symbol(
    sym: str,
    bars_by_tf: Dict[str, List[Dict[str, Any]]],
    *,
    design_start_ts: int | None,
) -> Dict[str, Any]:
    """Precompute arrays, big_ma_background/v2 states, and two_bar_k indices per TF for one symbol."""
    tf_data: Dict[str, Dict[str, Any]] = {}
    for tf, bars in bars_by_tf.items():
        if len(bars) < 30:
            continue
        times_open = np.array([int(b["time"]) for b in bars], dtype=np.int64)
        times_c = np.array([_close_ts_with_fallback(b, tf) for b in bars], dtype=np.int64)
        # Ensure strict monotonic close ts for binary search (guard rare metadata edge)
        times_c_mono = np.maximum.accumulate(times_c)
        if design_start_ts is not None:
            d0 = next((i for i, t in enumerate(times_open) if t >= design_start_ts), None)
            design_bars = int(len(bars) - d0) if d0 is not None else 0
        else:
            d0 = 0
            design_bars = int(len(bars))

        o, h, l, c = r171.bars_to_arrays(bars)

        # big_ma_background/v2 (20, 35, 60)
        bm_ctx_20 = bmv1.precompute_big_ma_background(o, h, l, c, periods=(20, 35, 60))
        f2_m2_20 = {
            1: bmv2.classify_big_ma_background_v2(bm_ctx_20, 1)["f2_m2"],
            -1: bmv2.classify_big_ma_background_v2(bm_ctx_20, -1)["f2_m2"],
        }

        # S1 (60m 100, 175, 300)
        f2_m2_s1: Dict[int, np.ndarray] | None = None
        if tf == "60m":
            bm_ctx_s1 = bmv1.precompute_big_ma_background(o, h, l, c, periods=(100, 175, 300))
            f2_m2_s1 = {
                1: bmv2.classify_big_ma_background_v2(bm_ctx_s1, 1)["f2_m2"],
                -1: bmv2.classify_big_ma_background_v2(bm_ctx_s1, -1)["f2_m2"],
            }

        # two_bar_k (Raw & MA_Interact), apply_cooldown=False so every 2-bar sweep-reclaim triggers
        tb_raw_mask = {1: np.zeros(len(bars), dtype=bool), -1: np.zeros(len(bars), dtype=bool)}
        for x in tbk.scan_two_bar_k(bars, sym, mode="TB2_SweepReclaim", require_ma_interact=False, apply_cooldown=False):
            tb_raw_mask[int(x["side"])][int(x["sig_idx"])] = True

        tb_ma_mask = {1: np.zeros(len(bars), dtype=bool), -1: np.zeros(len(bars), dtype=bool)}
        for x in tbk.scan_two_bar_k(bars, sym, mode="TB2_SweepReclaim", require_ma_interact=True, apply_cooldown=False):
            tb_ma_mask[int(x["side"])][int(x["sig_idx"])] = True

        tf_data[tf] = {
            "bars": bars,
            "n": len(bars),
            "d0": d0,
            "design_bars": design_bars,
            "times_open": times_open,
            "times_c": times_c,
            "times_c_mono": times_c_mono,
            "o": o,
            "h": h,
            "l": l,
            "c": c,
            "f2_m2_20": f2_m2_20,
            "f2_m2_s1": f2_m2_s1,
            "tb_raw_mask": tb_raw_mask,
            "tb_ma_mask": tb_ma_mask,
        }
    return tf_data


def _evaluate_gates_for_signal(
    tf_data: Dict[str, Dict[str, Any]],
    tf_c: str,
    j: int,
    side: int,
) -> Tuple[Dict[str, bool], Dict[str, Any]]:
    """Evaluate G0..G11 strictly causally at `(tf_c, j, side)`."""
    cd = tf_data[tf_c]
    tc = int(cd["times_c"][j])
    n_c = int(cd["design_bars"])
    opp = -int(side)

    # Empirical K_bars for parent TFs > tf_c
    wide_parents: List[Tuple[str, float, int]] = []
    for tf_p in PARENT_TFS:
        if TF_RANK[tf_p] <= TF_RANK[tf_c]:
            continue
        pd = tf_data.get(tf_p)
        if pd is None or pd["design_bars"] <= 0 or n_c <= 0:
            continue
        k_bars = float(n_c) / float(pd["design_bars"])
        if BAND_WIDE_LO <= k_bars <= BAND_WIDE_HI:
            j_p = int(np.searchsorted(pd["times_c_mono"], tc, side="right")) - 1
            wide_parents.append((tf_p, k_bars, j_p))
    wide_parents.sort(key=lambda x: x[1])  # smallest K_bars (nearest) first

    nearest_wide_state = bmv2.F2M_UNAVAILABLE
    nearest_wide_tf: str | None = None
    any_wide_turn = False
    opp_tb2_htf_w2: List[str] = []
    opp_tb2_htf_ma_w2: List[str] = []
    opp_tb2_htf_w5: List[str] = []

    for tf_p, _, j_p in wide_parents:
        if j_p < 0:
            continue
        pd = tf_data[tf_p]
        st = int(pd["f2_m2_20"][side][j_p])
        if nearest_wide_state == bmv2.F2M_UNAVAILABLE and st != bmv2.F2M_UNAVAILABLE:
            nearest_wide_state = st
            nearest_wide_tf = tf_p
        if st in (bmv2.F2M_W_TREND, bmv2.F2M_MX_TURN_WITH):
            any_wide_turn = True

        lo2 = max(0, j_p - 2)
        lo5 = max(0, j_p - 5)
        if np.any(pd["tb_raw_mask"][opp][lo2 : j_p + 1]):
            opp_tb2_htf_w2.append(tf_p)
        if np.any(pd["tb_ma_mask"][opp][lo2 : j_p + 1]):
            opp_tb2_htf_ma_w2.append(tf_p)
        if np.any(pd["tb_raw_mask"][opp][lo5 : j_p + 1]):
            opp_tb2_htf_w5.append(tf_p)

    # G1, G2, G3
    if nearest_wide_state == bmv2.F2M_UNAVAILABLE:
        g1 = True
        g2 = False
        g3 = True
    else:
        g1 = nearest_wide_state not in (bmv2.F2M_MX_CHOP, bmv2.F2M_W_PULLBACK)
        g2 = bool(any_wide_turn and g1)
        g3 = nearest_wide_state in (bmv2.F2M_W_TREND, bmv2.F2M_MX_TURN_WITH)

    # S1 (60m 100/175/300) for tf_c in 5m..60m
    s1_state = bmv2.F2M_UNAVAILABLE
    if tf_c in S1_APPLICABLE_TFS and "60m" in tf_data and tf_data["60m"]["f2_m2_s1"] is not None:
        d60 = tf_data["60m"]
        j60 = int(np.searchsorted(d60["times_c_mono"], tc, side="right")) - 1
        if j60 >= 0:
            s1_state = int(d60["f2_m2_s1"][side][j60])

    if tf_c not in S1_APPLICABLE_TFS or s1_state == bmv2.F2M_UNAVAILABLE:
        g4 = True
        g5 = True
    else:
        g4 = s1_state not in (bmv2.F2M_W_PULLBACK, bmv2.F2M_W_BROKEN, bmv2.F2M_MX_CHOP)
        g5 = s1_state not in (bmv2.F2M_AGAINST, bmv2.F2M_MX_TURN_AGAINST, bmv2.F2M_W_BROKEN)

    # G6: Same-TF Opp TB2 within [j-3, j]
    lo_same = max(0, j - 3)
    same_opp_tb2 = bool(np.any(cd["tb_raw_mask"][opp][lo_same : j + 1]))
    g6 = not same_opp_tb2
    g7 = len(opp_tb2_htf_w2) == 0
    g8 = len(opp_tb2_htf_ma_w2) == 0
    g9 = len(opp_tb2_htf_w5) == 0
    g10 = bool(g1 and g7)
    g11 = bool(g5 and g7)

    gates = {
        "G0_Base_NoGate": True,
        "G1_Dyn_P2_VetoChopPB": g1,
        "G2_Dyn_P1_Confirm": g2,
        "G3_Dyn_NoAgainst_NoChopPB": g3,
        "G4_S1_P2_VetoChopPB": g4,
        "G5_S1_NoAgainst": g5,
        "G6_OppTB2_SameTF_W3": g6,
        "G7_OppTB2_HTF_W2": g7,
        "G8_OppTB2_HTF_MA_W2": g8,
        "G9_OppTB2_HTF_W5": g9,
        "G10_Combo_DynP2_OppTB2HTF": g10,
        "G11_Combo_S1NoAgainst_OppTB2HTF": g11,
    }
    diag = {
        "nearest_wide_tf": nearest_wide_tf,
        "nearest_wide_state": bmv2.F2M_NAMES.get(nearest_wide_state, "UNAVAILABLE"),
        "any_wide_turn": bool(any_wide_turn),
        "s1_state": bmv2.F2M_NAMES.get(s1_state, "UNAVAILABLE"),
        "same_opp_tb2_w3": same_opp_tb2,
        "opp_tb2_htf_w2": opp_tb2_htf_w2,
        "opp_tb2_htf_ma_w2": opp_tb2_htf_ma_w2,
        "opp_tb2_htf_w5": opp_tb2_htf_w5,
    }
    return gates, diag


def _process_symbol_worker(args: Tuple[str, Dict[str, Dict[str, float]]]) -> Dict[str, Any]:
    sym, cost_table = args
    cost_info = r227._lookup_cost(cost_table, sym)
    tick = float(cost_info["tick"])

    bars_by_tf: Dict[str, List[Dict[str, Any]]] = {}
    for tf in ALL_LOAD_TFS:
        bs = r171.load_bars_strict(sym, tf, CUTOFF_TS)
        if bs:
            bars_by_tf[tf] = bs

    tf_data = _prepare_tf_context_for_symbol(sym, bars_by_tf, design_start_ts=DESIGN_START_TS)

    design_bars_8tf = sum(tf_data[tf]["design_bars"] for tf in TFS_8 if tf in tf_data)
    design_bars_by_tf = {tf: int(tf_data[tf]["design_bars"]) if tf in tf_data else 0 for tf in TFS_8}

    records: List[Dict[str, Any]] = []
    for tf in TFS_8:
        cd = tf_data.get(tf)
        if cd is None or cd["d0"] is None or cd["n"] < 70:
            continue
        d0 = int(cd["d0"])
        n = int(cd["n"])
        o, h, l, c = cd["o"], cd["h"], cd["l"], cd["c"]
        times_open = cd["times_open"]
        times_c = cd["times_c"]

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
            if tier_code == evo2.EVO_TIER_B_V2_EARLY_REV:
                base_mode, pol = strat_full.TIER_B_BASE_EXIT_MODE, strat_full.TIER_B_EXIT_POLICY
            else:
                base_mode, pol = strat_full.GOLD_BASE_EXIT_MODE, strat_full.GOLD_EXIT_POLICY

            scale_parts = [int(x) for x in sk.split("_")]
            f_p, m_p = scale_parts[0], scale_parts[1]
            sim_raw = stre.simulate_tier_routed_exit_causal(
                stre_by_side[sdv], jv, n - 1, sdv, sl_v, rk_v, cost_info, times_c,
                base_exit_mode=base_mode, policy=pol, scale_f=f_p, scale_m=m_p,
            )
            slim_ex = r227._slim_stre_exit(sim_raw, jv)
            gate_pass, _ = _evaluate_gates_for_signal(tf_data, tf, jv, sdv)

            records.append({
                "sym": sym,
                "tf": tf,
                "j": jv,
                "side": sdv,
                "scale": sk,
                "evo_tier": tier_code,
                "entry_close_ts": int(times_c[jv]),
                "year_bucket": "H2_2026" if int(times_open[jv]) >= SPLIT_2026_TS else "H1_2025",
                "gate_pass": gate_pass,
                "exits": {ROUTED_EK: slim_ex},
            })

    return {
        "sym": sym,
        "design_bars_8tf": int(design_bars_8tf),
        "design_bars_by_tf": design_bars_by_tf,
        "records": records,
    }


def inspect_two_sh_samples(cost_table: Dict[str, Dict[str, float]]) -> List[Dict[str, Any]]:
    """Read-only isolated case audit on the two post-cutoff SH 15m examples (excluded from Design metrics)."""
    sym = "KQ.i@CZCE.SH"
    cost_info = r227._lookup_cost(cost_table, sym)
    tick = float(cost_info["tick"])

    bars_by_tf: Dict[str, List[Dict[str, Any]]] = {}
    for tf in ALL_LOAD_TFS:
        res = data_adapter.bars(PROJECT_ROOT, sym, tf, limit=100000, contract_id=f"tianqin:{sym}")
        bars_by_tf[tf] = list(res["bars"])

    tf_data = _prepare_tf_context_for_symbol(sym, bars_by_tf, design_start_ts=None)
    d15 = tf_data["15m"]
    o, h, l, c = d15["o"], d15["h"], d15["l"], d15["c"]
    times_open = d15["times_open"]
    times_c = d15["times_c"]
    n = int(d15["n"])

    ctx_reg = mma_v5.precompute_multi_s_v5_context(o, h, l, c)
    evo_res = evo2.scan_scurve_evolved_v2(o, h, l, c, times=times_open, mode="full_ab_it", min_j=0)
    ev_by_key = {(int(e["j"]), int(e["side"])): e for e in evo_res["events"]}

    targets = [
        ("inc:cand_scurve_evo2_full_routed:KQ.i@CZCE.SH:15m:1795605300:long", 1795605300, 1),
        ("inc:cand_scurve_evo2_full_routed:KQ.i@CZCE.SH:15m:1795443300:short", 1795443300, -1),
    ]

    out: List[Dict[str, Any]] = []
    for sig_id, ts_target, side in targets:
        matches = np.where(times_open == int(ts_target))[0]
        assert len(matches) == 1, f"Target bar {ts_target} not found uniquely in {sym} 15m"
        j = int(matches[0])
        ev = ev_by_key.get((j, side))
        assert ev is not None, f"Event {(j, side)} not found in evo2 scan on full {sym} 15m"

        sl_v, rk_v, _ = strat_routed.resolve_evolved_stop_for_event(h, l, c, ev, tick, ctx_reg=ctx_reg)
        tier_code = int(ev["evo_tier"])
        if tier_code == evo2.EVO_TIER_B_V2_EARLY_REV:
            base_mode, pol = strat_full.TIER_B_BASE_EXIT_MODE, strat_full.TIER_B_EXIT_POLICY
        else:
            base_mode, pol = strat_full.GOLD_BASE_EXIT_MODE, strat_full.GOLD_EXIT_POLICY
        scale_parts = [int(x) for x in str(ev["scale"]).split("_")]
        stre_ctx = stre.precompute_tier_exit_context(o, h, l, c, side)
        sim_raw = stre.simulate_tier_routed_exit_causal(
            stre_ctx, j, n - 1, side, sl_v, rk_v, cost_info, times_c,
            base_exit_mode=base_mode, policy=pol, scale_f=scale_parts[0], scale_m=scale_parts[1],
        )

        gates, diag = _evaluate_gates_for_signal(tf_data, "15m", j, side)
        out.append({
            "signal_id": sig_id,
            "sym": sym,
            "tf": "15m",
            "j": j,
            "time_open": int(ts_target),
            "side": side,
            "evo_tier_name": str(ev["evo_tier_name"]),
            "scale": str(ev["scale"]),
            "entry_price": round(float(c[j]), 2),
            "stop_ticks": int(round(rk_v / tick)),
            "model_net_2t_r": round(float(sim_raw["net_2t_r"]), 4),
            "exit_reason": str(sim_raw["exit_reason"]),
            "bars_held": int(sim_raw["exit_idx"]) - j,
            "diag": diag,
            "gate_verdict": {g: ("PASS" if gates[g] else "VETO") for g in GATES_ORDER},
        })
    return out


def _summarize_trade_list(
    trades: Sequence[Dict[str, Any]],
    *,
    ek: str = ROUTED_EK,
) -> Dict[str, Any]:
    n = len(trades)
    if n == 0:
        return {
            "n": 0, "wr_2t_pct": 0.0, "avg_2t_r": 0.0, "sum_2t_r": 0.0,
            "sum_d57_r": 0.0, "h1_2t_r": 0.0, "h2_2t_r": 0.0,
            "pf_2t": 0.0, "max_dd_2t_r": 0.0, "eq15_2t_pct": 0.0,
        }
    ordered = sorted(trades, key=lambda t: (int(t["exits"][ek]["exit_close_ts"]), int(t["entry_close_ts"])))
    v2 = [float(t["exits"][ek]["net_2t_r"]) for t in ordered]
    vd = [float(t["exits"][ek]["net_d57_r"]) for t in ordered]

    cum = pk = mdd = 0.0
    for x in v2:
        cum += x
        if cum > pk:
            pk = cum
        d = pk - cum
        if d > mdd:
            mdd = d

    sum_2 = sum(v2)
    sum_d = sum(vd)
    w2 = sum(x for x in v2 if x > 0.0)
    l2 = sum(abs(x) for x in v2 if x < 0.0)
    pf_2 = w2 / max(l2, 1e-6)
    wr_2 = 100.0 * sum(1 for x in v2 if x > 0.0) / n

    span_yrs = max(0.05, float(CUTOFF_TS - DESIGN_START_TS) / (365.25 * 86400.0))
    ret_2_pct = sum_2 * r189.RISK_PCT_PER_TRADE * 100.0
    dd_2_pct = mdd * r189.RISK_PCT_PER_TRADE * 100.0
    ann_2_pct = ret_2_pct / span_yrs
    eq15_2_pct = ann_2_pct * (15.0 / dd_2_pct) if dd_2_pct > 0.1 else ann_2_pct

    h1 = sum(float(t["exits"][ek]["net_2t_r"]) for t in ordered if t["year_bucket"] == "H1_2025")
    h2 = sum(float(t["exits"][ek]["net_2t_r"]) for t in ordered if t["year_bucket"] == "H2_2026")
    return {
        "n": int(n),
        "wr_2t_pct": round(wr_2, 2),
        "avg_2t_r": round(sum_2 / n, 4),
        "sum_2t_r": round(sum_2, 2),
        "sum_d57_r": round(sum_d, 2),
        "h1_2t_r": round(h1, 2),
        "h2_2t_r": round(h2, 2),
        "pf_2t": round(pf_2, 2),
        "max_dd_2t_r": round(mdd, 2),
        "eq15_2t_pct": round(eq15_2_pct, 2),
    }


def _compute_step3a_veto_audit(
    base_ind_trades: Sequence[Dict[str, Any]],
) -> Dict[str, Dict[str, Any]]:
    """Matched-trade veto audit on G0_Base IndepTF trades (fixed entry & exit)."""
    n_base = len(base_ind_trades)
    all_v2_sorted = sorted((float(t["exits"][ROUTED_EK]["net_2t_r"]) for t in base_ind_trades), reverse=True)
    top5_cnt = max(1, int(math.ceil(0.05 * n_base))) if n_base > 0 else 0
    base_top5_sum = sum(all_v2_sorted[:top5_cnt]) if top5_cnt > 0 else 0.0

    # Identify exact top-5% trade keys from G0
    indexed = sorted(
        enumerate(base_ind_trades),
        key=lambda x: float(x[1]["exits"][ROUTED_EK]["net_2t_r"]),
        reverse=True,
    )
    top5_indices = {idx for idx, _ in indexed[:top5_cnt]}

    out: Dict[str, Any] = {}
    for g in GATES_ORDER:
        kept = [t for t in base_ind_trades if t["gate_pass"][g]]
        vetoed = [t for t in base_ind_trades if not t["gate_pass"][g]]
        km = _summarize_trade_list(kept)
        vm = _summarize_trade_list(vetoed)
        kept_top5_sum = sum(
            float(t["exits"][ROUTED_EK]["net_2t_r"])
            for idx, t in enumerate(base_ind_trades)
            if idx in top5_indices and t["gate_pass"][g]
        )
        top5_kept_pct = (100.0 * kept_top5_sum / base_top5_sum) if abs(base_top5_sum) > 1e-9 else 100.0
        veto_pct = 100.0 * len(vetoed) / max(n_base, 1)
        out[g] = {
            "veto_pct": round(veto_pct, 2),
            "top5_kept_pct": round(top5_kept_pct, 2),
            "kept": km,
            "vetoed": vm,
        }
    return out


def _compute_step3b_streaming(
    all_records: Sequence[Dict[str, Any]],
    tfs: Sequence[str],
) -> Dict[str, Any]:
    """Streaming IndepTF, SharedK1, and SplitBook (Cap_FreeBE=8) across G0..G11."""
    tf_set = set(tfs)
    sub_all = [r for r in all_records if r["tf"] in tf_set]
    base_ind = r189._filter_indep_tf_union(sub_all, ROUTED_EK, tfs)
    base_ind_keys = {(str(r["sym"]), str(r["tf"]), int(r["j"]), int(r["side"])) for r in base_ind}
    base_ind_sum = sum(float(r["exits"][ROUTED_EK]["net_2t_r"]) for r in base_ind)

    base_sh = r189._k1_filter_shared_cross_tf(sub_all, ROUTED_EK)
    base_sh_sum = sum(float(r["exits"][ROUTED_EK]["net_2t_r"]) for r in base_sh)

    out_ind: Dict[str, Any] = {}
    out_shk1: Dict[str, Any] = {}
    out_split_shk1: Dict[str, Any] = {}
    out_split_ind: Dict[str, Any] = {}

    for g in GATES_ORDER:
        gated = [r for r in sub_all if r["gate_pass"][g]]

        # 1. Streaming IndepTF
        ind_kept = r189._filter_indep_tf_union(gated, ROUTED_EK, tfs)
        ind_m = _summarize_trade_list(ind_kept)
        reentries = [
            r for r in ind_kept
            if (str(r["sym"]), str(r["tf"]), int(r["j"]), int(r["side"])) not in base_ind_keys
        ]
        ind_m["delta_vs_g0_2t_r"] = round(float(ind_m["sum_2t_r"]) - float(base_ind_sum), 2)
        ind_m["re_n"] = int(len(reentries))
        ind_m["re_sum_2t_r"] = round(sum(float(r["exits"][ROUTED_EK]["net_2t_r"]) for r in reentries), 2)
        out_ind[g] = ind_m

        # 2. Streaming SharedK1 (SingleBook 1R)
        sh_kept = r189._k1_filter_shared_cross_tf(gated, ROUTED_EK)
        sh_m = _summarize_trade_list(sh_kept)
        sh_m["delta_vs_g0_2t_r"] = round(float(sh_m["sum_2t_r"]) - float(base_sh_sum), 2)
        out_shk1[g] = sh_m

        # 3. SplitBook Cap_FreeBE=8 (`Gold_Core_A_IT 1R || Tier_B 0.5R`)
        gold_pool = [r for r in gated if int(r["evo_tier"]) in (evo2.EVO_TIER_A_V2_ALIGNED, evo2.EVO_TIER_C_IT_REFINED)]
        tb_pool = [r for r in gated if int(r["evo_tier"]) == evo2.EVO_TIER_B_V2_EARLY_REV]

        sh_gold = r189._k1_filter_shared_cross_tf(gold_pool, ROUTED_EK)
        sh_tb = r189._k1_filter_shared_cross_tf(tb_pool, ROUTED_EK)
        sb_shk1 = r227._simulate_account_portfolio(
            [("Gold", sh_gold, ROUTED_EK, 1.0, 0), ("TierB", sh_tb, ROUTED_EK, 0.5, 1)],
            cap_freebe=PORTFOLIO_CAP_FREEBE,
        )
        out_split_shk1[g] = sb_shk1

        ind_gold = r189._filter_indep_tf_union(gold_pool, ROUTED_EK, tfs)
        ind_tb = r189._filter_indep_tf_union(tb_pool, ROUTED_EK, tfs)
        sb_ind = r227._simulate_account_portfolio(
            [("Gold", ind_gold, ROUTED_EK, 1.0, 0), ("TierB", ind_tb, ROUTED_EK, 0.5, 1)],
            cap_freebe=PORTFOLIO_CAP_FREEBE,
        )
        out_split_ind[g] = sb_ind

    g0_sb_sh_sum = float(out_split_shk1["G0_Base_NoGate"]["net_2t_r"])
    g0_sb_ind_sum = float(out_split_ind["G0_Base_NoGate"]["net_2t_r"])
    for g in GATES_ORDER:
        out_split_shk1[g]["delta_vs_g0_2t_r"] = round(float(out_split_shk1[g]["net_2t_r"]) - g0_sb_sh_sum, 2)
        out_split_ind[g]["delta_vs_g0_2t_r"] = round(float(out_split_ind[g]["net_2t_r"]) - g0_sb_ind_sum, 2)

    return {
        "indep_tf": out_ind,
        "shared_k1": out_shk1,
        "split_book_shk1_cap8": out_split_shk1,
        "split_book_indep_cap8": out_split_ind,
    }


def _compute_per_tf_breakdown(
    all_records: Sequence[Dict[str, Any]],
) -> Dict[str, Dict[str, Any]]:
    out: Dict[str, Dict[str, Any]] = {}
    for tf in TFS_8:
        sub_tf = [r for r in all_records if r["tf"] == tf]
        base_tf_ind = r189._filter_indep_tf_union(sub_tf, ROUTED_EK, (tf,))
        base_sum = sum(float(r["exits"][ROUTED_EK]["net_2t_r"]) for r in base_tf_ind)
        tf_res: Dict[str, Any] = {}
        for g in KEY_TFS_GATES:
            gated = [r for r in sub_tf if r["gate_pass"][g]]
            kept = r189._filter_indep_tf_union(gated, ROUTED_EK, (tf,))
            m = _summarize_trade_list(kept)
            m["delta_vs_g0_2t_r"] = round(float(m["sum_2t_r"]) - float(base_sum), 2)
            tf_res[g] = m
        out[tf] = tf_res
    return out


def _render_report(res: Dict[str, Any]) -> str:
    p0 = res["p0_checks"]
    lines: List[str] = [
        "# Run 233：挂载 `f7b66f31` 防入场状态机回测（`cand_scurve_evo2_full_routed` · `Design_2025_2026`）",
        "",
        "## 0. 元数据、冻结校验与口径说明",
        f"- **数据切片**：`Design_2025_2026 ONLY`（`{res['design_start']} .. {res['data_cutoff']}`, `15` 期货 × `8` 周期 `5m..1d`, 共 `{res['total_bars_8tf']}` 根 K 线；父周期 `2d/4d/8d` 仅作因果背景对齐）。`Val_Look={res['val_look']}`, `MT4_Look={res['mt4_look']}`, 耗时 `{res['elapsed_sec']}s`。",
        f"- **零改动校验**：`p0_all_pass={p0['p0_all_pass']}` · `core_v1 {p0['core_v1_tests_ran']}/{p0['core_v1_tests_ran']}` · `big_ma_background/test_v2 {p0['bm_v2_tests_ran']}/{p0['bm_v2_tests_ran']}` · `two_bar_k {p0['tbk_tests_ran']}/{p0['tbk_tests_ran']}` · `causal_truncation_diff={p0['causal_truncation_diff']}`。",
        "- **基准配置**：冻结 `cand_scurve_evo2_full_routed`（`Tier_A + Tier_C_IT -> Wait3R_No48 + SD2_StallDiv_Ratchet`, `Tier_B -> StepBE_No48 + TB1r_Bar10_StallRatchet`, `U_Gate2 >= 8t`）。",
        "",
        "## 1. ZPJ 两笔 `KQ.i@CZCE.SH 15m` 实盘示例诊断（独立样本核查，不计入 `Design_2025_2026`）",
        "",
        "| Signal ID | 档位 (尺度) | 模型 2t R (`原因`) | 最近 `Band_Wide` 状态 | `60m S1` 状态 | `Opp TB2` 触发 (`同级 / 跨级 W2`) | 放行 (`PASS`) 门控 | 拦截 (`VETO`) 门控 |",
        "|---|---|---:|---|---|---|---|---|",
    ]
    for s in res["samples_sh_15m"]:
        dg = s["diag"]
        passed = [g for g in GATES_ORDER if g != "G0_Base_NoGate" and s["gate_verdict"][g] == "PASS"]
        vetoed = [g for g in GATES_ORDER if g != "G0_Base_NoGate" and s["gate_verdict"][g] == "VETO"]
        opp_str = f"same={dg['same_opp_tb2_w3']} / htf_w2={dg['opp_tb2_htf_w2']}"
        lines.append(
            f"| `{s['signal_id']}` | `{s['evo_tier_name']}` (`{s['scale']}`) | {s['model_net_2t_r']:+.4f}R (`{s['exit_reason']}`, {s['bars_held']}b) | "
            f"`{dg['nearest_wide_tf']}`=`{dg['nearest_wide_state']}` | `{dg['s1_state']}` | `{opp_str}` | "
            f"`{', '.join(passed) if passed else 'NONE'}` | `{', '.join(vetoed) if vetoed else 'NONE'}` |"
        )

    lines.extend([
        "",
        "## 2. Step 3A：固定入场与离场同样本拦截体检（`G0_Base IndepTF` 底座）",
        "",
        "### (A) `Full_AB_IT (5m..1d)`",
        "| 门控 (`Gate`) | 拦截率% | `Kept N` | `Kept WR%` | `Kept AvgR` | `Kept SumR` | `Vetoed N` | `Vetoed WR%` | `Vetoed AvgR` | `Vetoed SumR` | `Top5% 留存%` |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ])
    for g in GATES_ORDER:
        d = res["step3a"]["full_ab_it_5m_1d"][g]
        k, v = d["kept"], d["vetoed"]
        lines.append(
            f"| `{g}` | {d['veto_pct']:.2f} | {k['n']} | {k['wr_2t_pct']:.2f} | {k['avg_2t_r']:+.4f} | {k['sum_2t_r']:+.2f}R | "
            f"{v['n']} | {v['wr_2t_pct']:.2f} | {v['avg_2t_r']:+.4f} | {v['sum_2t_r']:+.2f}R | {d['top5_kept_pct']:.2f} |"
        )

    for scope_key, title in (
        ("gold_core_5m_1d", "### (B) `Gold_Core_A_IT (5m..1d)`"),
        ("tier_b_5m_1d", "### (C) `Tier_B (5m..1d)`"),
        ("full_ab_it_5m_30m", "### (D) `Full_AB_IT (5m..30m)`（`S1` 适用子集对照）"),
    ):
        lines.extend([
            "",
            title,
            "| 门控 (`Gate`) | 拦截率% | `Kept N` | `Kept WR%` | `Kept AvgR` | `Kept SumR` | `Vetoed N` | `Vetoed WR%` | `Vetoed AvgR` | `Vetoed SumR` | `Top5% 留存%` |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
        ])
        for g in GATES_ORDER:
            d = res["step3a"][scope_key][g]
            k, v = d["kept"], d["vetoed"]
            lines.append(
                f"| `{g}` | {d['veto_pct']:.2f} | {k['n']} | {k['wr_2t_pct']:.2f} | {k['avg_2t_r']:+.4f} | {k['sum_2t_r']:+.2f}R | "
                f"{v['n']} | {v['wr_2t_pct']:.2f} | {v['avg_2t_r']:+.4f} | {v['sum_2t_r']:+.2f}R | {d['top5_kept_pct']:.2f} |"
            )

    s3b = res["step3b_5m_1d"]
    lines.extend([
        "",
        "## 3. Step 3B：流式回测与 `1000000 RMB Cap_FreeBE=8` 组合对比（`5m..1d`）",
        "",
        "### (A) `IndepTF`（单品种×单周期 `K=1`）与 `SharedK1`（单品种跨周期 `K=1`）",
        "| 门控 (`Gate`) | `Ind N` | `Ind WR%` | `Ind AvgR` | `Ind SumR` (`ΔG0` / `MaxDD` / `Eq15%`) | `释放再入 N / SumR` | `ShK1 N` | `ShK1 WR%` | `ShK1 SumR` (`ΔG0` / `MaxDD` / `Eq15%`) |",
        "|---|---:|---:|---:|---|---|---:|---:|---|",
    ])
    for g in GATES_ORDER:
        im = s3b["indep_tf"][g]
        sm = s3b["shared_k1"][g]
        lines.append(
            f"| `{g}` | {im['n']} | {im['wr_2t_pct']:.2f} | {im['avg_2t_r']:+.4f} | "
            f"{im['sum_2t_r']:+.2f}R (`{im['delta_vs_g0_2t_r']:+.2f}R` / {im['max_dd_2t_r']:.2f}R / {im['eq15_2t_pct']:+.2f}%) | "
            f"{im['re_n']} / {im['re_sum_2t_r']:+.2f}R | "
            f"{sm['n']} | {sm['wr_2t_pct']:.2f} | "
            f"{sm['sum_2t_r']:+.2f}R (`{sm['delta_vs_g0_2t_r']:+.2f}R` / {sm['max_dd_2t_r']:.2f}R / {sm['eq15_2t_pct']:+.2f}%) |"
        )

    lines.extend([
        "",
        "### (B) `SplitBook 5m..1d` (`Gold 1R || Tier_B 0.5R`, `1000000 RMB Cap_FreeBE=8`)",
        "| 门控 (`Gate`) | `ShK1 N (拒)` | `ShK1 2t R` (`ΔG0`) | `ShK1 MaxDD%` | `ShK1 Eq15%` | `ShK1 PF` | `ShK1 H1 / H2` | `Indep N (拒)` | `Indep 2t R` (`ΔG0`) | `Indep MaxDD%` | `Indep Eq15%` |",
        "|---|---:|---|---:|---:|---:|---|---:|---|---:|---:|",
    ])
    for g in GATES_ORDER:
        ps = s3b["split_book_shk1_cap8"][g]
        pi = s3b["split_book_indep_cap8"][g]
        lines.append(
            f"| `{g}` | {ps['n']} ({ps['rejected_n']}) | {ps['net_2t_r']:+.2f}R (`{ps['delta_vs_g0_2t_r']:+.2f}R`) | "
            f"{ps['max_dd_2t_pct']:.2f}% | {ps['eq15_2t_pct']:+.2f}% | {ps['pf_2t']:.2f} | {ps['h1_2t_r']:+.2f} / {ps['h2_2t_r']:+.2f} | "
            f"{pi['n']} ({pi['rejected_n']}) | {pi['net_2t_r']:+.2f}R (`{pi['delta_vs_g0_2t_r']:+.2f}R`) | "
            f"{pi['max_dd_2t_pct']:.2f}% | {pi['eq15_2t_pct']:.2f}% |"
        )

    s3b_30 = res["step3b_5m_30m"]
    lines.extend([
        "",
        "### (C) `5m..30m` 子区间流式对照（`S1` 主作用区）",
        "| 门控 (`Gate`) | `Ind N` | `Ind WR%` | `Ind SumR` (`ΔG0` / `Eq15%`) | `ShK1 N` | `ShK1 WR%` | `ShK1 SumR` (`ΔG0` / `Eq15%`) |",
        "|---|---:|---:|---|---:|---:|---|",
    ])
    for g in GATES_ORDER:
        im = s3b_30["indep_tf"][g]
        sm = s3b_30["shared_k1"][g]
        lines.append(
            f"| `{g}` | {im['n']} | {im['wr_2t_pct']:.2f} | {im['sum_2t_r']:+.2f}R (`{im['delta_vs_g0_2t_r']:+.2f}R` / {im['eq15_2t_pct']:+.2f}%) | "
            f"{sm['n']} | {sm['wr_2t_pct']:.2f} | {sm['sum_2t_r']:+.2f}R (`{sm['delta_vs_g0_2t_r']:+.2f}R` / {sm['eq15_2t_pct']:+.2f}%) |"
        )

    lines.extend([
        "",
        "## 4. 分周期明细（`IndepTF 2t R`：`G0` vs 核心门控）",
        "",
        "| 周期 | `G0 N / WR% / SumR` | `G1_Dyn_P2` | `G4_S1_P2` | `G5_S1_NoAgainst` | `G7_OppTB2_HTF` | `G10_Combo_DynP2_TB2` | `G11_Combo_S1_TB2` |",
        "|---|---|---|---|---|---|---|---|",
    ])
    for tf in TFS_8:
        row_d = res["by_tf_indep"][tf]
        g0 = row_d["G0_Base_NoGate"]
        cells = [f"{g0['n']} / {g0['wr_2t_pct']:.1f}% / {g0['sum_2t_r']:+.2f}R"]
        for g in KEY_TFS_GATES[1:]:
            gm = row_d[g]
            cells.append(f"{gm['n']} / {gm['wr_2t_pct']:.1f}% / {gm['sum_2t_r']:+.2f}R (`{gm['delta_vs_g0_2t_r']:+.2f}R`)")
        lines.append(f"| `{tf}` | " + " | ".join(cells) + " |")

    return "\n".join(lines) + "\n"


def main() -> None:
    t0 = time.time()
    p0 = run_p0_checks()
    cost_table = r172.r147.r123.load_full_cost_table()

    samples_sh_15m = inspect_two_sh_samples(cost_table)

    n_workers = min(8, os.cpu_count() or 4)
    worker_args = [(sym, cost_table) for sym in UNIVERSE_15]
    with mp.get_context("spawn").Pool(processes=n_workers) as pool:
        sym_outputs = pool.map(_process_symbol_worker, worker_args)

    all_records: List[Dict[str, Any]] = []
    total_bars_8tf = 0
    for out in sym_outputs:
        total_bars_8tf += int(out["design_bars_8tf"])
        all_records.extend(out["records"])

    # Step 3A: Matched-Trade Veto Audit on G0 IndepTF
    base_ind_5m_1d = r189._filter_indep_tf_union(all_records, ROUTED_EK, TFS_8)
    base_gold_5m_1d = [r for r in base_ind_5m_1d if int(r["evo_tier"]) in (evo2.EVO_TIER_A_V2_ALIGNED, evo2.EVO_TIER_C_IT_REFINED)]
    base_tb_5m_1d = [r for r in base_ind_5m_1d if int(r["evo_tier"]) == evo2.EVO_TIER_B_V2_EARLY_REV]
    base_ind_5m_30m = [r for r in base_ind_5m_1d if r["tf"] in set(TFS_5M_30M)]

    step3a = {
        "full_ab_it_5m_1d": _compute_step3a_veto_audit(base_ind_5m_1d),
        "gold_core_5m_1d": _compute_step3a_veto_audit(base_gold_5m_1d),
        "tier_b_5m_1d": _compute_step3a_veto_audit(base_tb_5m_1d),
        "full_ab_it_5m_30m": _compute_step3a_veto_audit(base_ind_5m_30m),
    }

    # Step 3B: Streaming IndepTF, SharedK1, and SplitBook Cap8
    step3b_5m_1d = _compute_step3b_streaming(all_records, TFS_8)
    step3b_5m_30m = _compute_step3b_streaming(all_records, TFS_5M_30M)
    by_tf_indep = _compute_per_tf_breakdown(all_records)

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
        "band_wide": [BAND_WIDE_LO, BAND_WIDE_HI],
        "total_bars_8tf": int(total_bars_8tf),
        "total_raw_records": int(len(all_records)),
        "p0_checks": p0,
        "core_manifest": build_core_manifest(),
        "samples_sh_15m": samples_sh_15m,
        "step3a": step3a,
        "step3b_5m_1d": step3b_5m_1d,
        "step3b_5m_30m": step3b_5m_30m,
        "by_tf_indep": by_tf_indep,
    }

    report_md = _render_report(results)
    ok_num, missing = verify_report_numbers_in_json(report_md, results)
    results["report_num_verify"] = bool(ok_num)
    assert ok_num, f"Report number verification failed, missing={missing}"

    res_path = RUN_DIR / "results.json"
    rep_path = RUN_DIR / "report.md"
    res_path.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    rep_path.write_text(report_md, encoding="utf-8")

    print(f"Run {RUN_ID} complete in {elapsed_sec}s | total_raw_records={len(all_records)} | report_num_verify={ok_num}")
    for s in samples_sh_15m:
        print(f"Sample {s['signal_id']}: {s['model_net_2t_r']:+.4f}R | diag={s['diag']}")
    g0_sb = step3b_5m_1d["split_book_shk1_cap8"]["G0_Base_NoGate"]
    print(f"G0 SplitBook_ShK1_Cap8: n={g0_sb['n']} ({g0_sb['rejected_n']} rej), net_2t_r={g0_sb['net_2t_r']:+.2f}R, eq15={g0_sb['eq15_2t_pct']:+.2f}%")


if __name__ == "__main__":
    main()
