#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Run 253 (Explore · `A2`: Mounting Four-Lamp `ma_cascade_v2` & `orbit_rail_exit_v2` onto Frozen `M0_Evo2_V2_Base`):
  Executes Part `B` (`A2`) of ZPJ's `"a+b"` command on `Design_2025_2026 ONLY` (`Val_Look = 0`, `MT4_Look = 0`),
  strictly obeying `AGENTS.md` Rule 4 (single-variable ablations on Gates, Exits, and Risk Weights before joint
  combinations, paired trade-by-trade comparisons on affected trades, and full `1000000 RMB` account impact):

  1. Complete Anatomical Partition of Frozen `M0_Evo2_V2_Base` (`2,234` Indep trades: `Gold_Core` + `Tier_B`)
     by causal `ma_cascade_v2` state (`CSV2_0..CSV2_7`) and structural flags (`in_unbroken_coil`, `is_late_exhaust`,
     `is_wave1_ded_armed`, `opp_t3_grand`, `opp_midbridge`).
  2. Axis `G` — Causal Structural Danger Vetoes on `M0` (holding exits & weights 100% fixed):
     - `G1a_Gold_NoBoxCoil` / `G1b_All_NoBoxCoil`: Lamp 1 unbroken `BC1_ACTIVE_COIL` compressed box interior veto;
     - `G2a_Gold_NoLateExhaust` / `G2b_TierC_NoLateExhaust`: `orbit_age > 30` + flux/puff deep-shrink exhaustion veto;
     - `G3a_TierB_NoOppGrandT3` / `G3b_TierB_NoOppBridgeOrT3`: `Tier_B` stepping in front of active opposite-side
       `120-168` (`T3`) or `60-120` (`T2.5`) cascade without self genesis;
     - `G4_HardRequirePureRoute_Ctrl`: Negative sanity control verifying `Run 211` law (hard-requiring parallel orbit
       on `Evo2` slaughters early turns).
  3. Axis `EX` — Cascade-Conditioned Exit Pairing on `M0` (Step 3A 1-to-1 paired + Step 3B `SplitBook_ShK1_Cap8`):
     - `EX1a_GoldSwingMid_ORX6` / `EX1b_GoldAllMid_ORX6`: Route `Gold_Core` in mature bridged `T2.5/T3/CS6` to `ORX6`;
     - `EX2a_TierB_PureCasc_W3SD2` / `EX2b_TierB_PureCasc_ORX6` / `EX2c_TierB_PreOrbCasc_W3SD2`: Promote cascade-backed
       `Tier_B` reversals from fast `StepBE_TB1r` to trend-holding `Wait3R_SD2` or `ORX6`.
  4. Axis `W` & Joint + Dual-Sleeve Account Synergy (`M0_Candidate + Swing P3_FS3_MidBridge Cap=3 at 0.35R / 0.50R`).

Hard Locks:
  - `Design_2025_2026 ONLY` (`Val_Look = 0`, `MT4_Look = 0`).
  - Zero edits to all `25` frozen `.py` modules or formal shadow ledgers.
  - Strictly ZERO `big_ma_background` (`MA100/175/300`) imports, ZERO fixed cross-TF pairs, and ZERO calendar parameters (`D-75`).
"""
from __future__ import annotations

import argparse
import ast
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
from typing import Any, Callable, Dict, List, Sequence, Tuple

import numpy as np

os.environ.setdefault("VECLIB_MAXIMUM_THREADS", "1")
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("OMP_NUM_THREADS", "1")
warnings.filterwarnings("ignore", category=RuntimeWarning)

RUN_ID = 253
RUN_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = RUN_DIR.parents[2]

R171_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-21_171_ma102035_duckhead_r4_ag_explore"
R172_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-21_172_duckhead_f3_f4_pnl_diag_ag_explore"
R189_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-23_189_scurve_3branch_ablation_ag_explore"
R227_DIR = PROJECT_ROOT / "quant_lib/backtests/2026-11-26_227_scurve_evo2_gate3_exit_pk_ag_explore"

for _p in (
    PROJECT_ROOT,
    PROJECT_ROOT / "research-ui",
    PROJECT_ROOT / "live_monitor",
    R171_DIR,
    R172_DIR,
    R189_DIR,
    R227_DIR,
):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from e08_backtest.core_v1.data import get_symbol_tick  # noqa: E402
from e08_backtest.core_v1.report import verify_report_numbers_in_json  # noqa: E402
from live_monitor.incubator.runner import _strict_close_ts  # noqa: E402
import run171_ma102035_duckhead_r4_explore as r171  # noqa: E402
import run172_duckhead_f3_f4_pnl_diag_explore as r172  # noqa: E402
import run189_scurve_3branch_ablation_explore as r189  # noqa: E402
import run227_scurve_evo2_gate3_exit_pk as r227  # noqa: E402

from quant_lib.entries.midtrend_orbit_scurve import midtrend_fast_s_v1 as mt_ent  # noqa: E402
from quant_lib.entries.midtrend_orbit_scurve import rail_touch_goodk_v1 as rtg_ent  # noqa: E402
from quant_lib.entries.midtrend_orbit_scurve.rail_touch_goodk_v1 import (  # noqa: E402
    RTG_F1_RAIL_POCKET,
    RTG_F2_TWOBAR_PAUSE,
    precompute_rail_touch_goodk_context,
    scan_rail_touch_goodk_entries,
)
from quant_lib.entries.s_curve import scurve_evolved_v2 as evo2  # noqa: E402
from quant_lib.exits.orbit_rail_exit import orbit_rail_exit_v1 as ox_v1  # noqa: E402
from quant_lib.exits.orbit_rail_exit import orbit_rail_exit_v2 as ox_v2  # noqa: E402
from quant_lib.exits.orbit_rail_exit.orbit_rail_exit_v2 import (  # noqa: E402
    precompute_orbit_exit_v2_context,
    simulate_orbit_rail_exit_v2_causal,
)
from quant_lib.exits.scurve_tier_routed_exit import v1 as stre  # noqa: E402
from quant_lib.regimes.box_ma_compression_fsm import box_ma_comp_v1 as box_v1  # noqa: E402
from quant_lib.regimes.kline_primitives import two_bar_k as tbk  # noqa: E402
from quant_lib.regimes.ma2035_orbit_fsm import ma2035_orbit_v1 as orb_v1  # noqa: E402
from quant_lib.regimes.ma2035_orbit_fsm import ma2035_orbit_v2 as orb_v2  # noqa: E402
from quant_lib.regimes.ma2035_orbit_fsm.ma2035_orbit_v2 import (  # noqa: E402
    precompute_four_layer_stack_v2_context,
)
from quant_lib.regimes.ma355060_orbit_fsm import v1 as orb35_v1  # noqa: E402
from quant_lib.regimes.ma5060_dynamic_support import v1 as sup50_v1  # noqa: E402
from quant_lib.regimes.ma60120_corridor_bridge_fsm import ma60120_bridge_v1 as br60_v1  # noqa: E402
from quant_lib.regimes.ma_cascade_progression_fsm import ma_cascade_v1 as casc_v1  # noqa: E402
from quant_lib.regimes.ma_cascade_progression_fsm import ma_cascade_v2 as casc_v2  # noqa: E402
from quant_lib.regimes.ma_cascade_progression_fsm.ma_cascade_v2 import (  # noqa: E402
    CASC_V2_STATE_NAMES,
    CSV2_0_IDLE_OR_CHOP,
    CSV2_1_GENESIS_BUILD,
    CSV2_2_PREORBIT_OR_STAIR_ARMED,
    CSV2_3_EARLY_T1_ORBIT_LEAD,
    CSV2_4_FLOOR_5060_T2,
    CSV2_5_BRIDGE_60120_T25,
    CSV2_6_GRAND_120168_T3,
    CSV2_7_SQUAT_FLOOR_RESUME_CS6,
    precompute_ma_cascade_v2_context,
    scan_ma_cascade_v2_for_side,
)
from quant_lib.regimes.ma_puff_shrink_fsm import v1 as puff_v1  # noqa: E402
from quant_lib.regimes.multi_ma_s_fsm import v5_ignition_refined as mma_v5  # noqa: E402
from quant_lib.regimes.staircase_ma_combing_fsm import staircase_comb_v1 as stair_v1  # noqa: E402
from quant_lib.regimes.twin_ma_floor_fsm import v1 as twin_v1  # noqa: E402
from quant_lib.regimes.wave1_deduction_arm_fsm import wave1_deduction_v1 as w1_v1  # noqa: E402
from quant_lib.strategies import cascade_v2_fs3_core_15m_1d_v1 as strat_inc_core  # noqa: E402
from quant_lib.strategies import cascade_v2_p3_fs3_swing_60m_1d_v1 as strat_inc_p3  # noqa: E402
from quant_lib.strategies import midtrend_cascade_v2_orx6_v1 as strat_casc_v2_orx6  # noqa: E402
from quant_lib.strategies import midtrend_cascade_v2_routed_exit_rtg_v1 as strat_ab  # noqa: E402
from quant_lib.strategies import midtrend_cascade_v2_stage_spec_v1 as strat_fs  # noqa: E402
from quant_lib.strategies import midtrend_orbit_stack_s_v1 as strat_mt_v1  # noqa: E402
from quant_lib.strategies import scurve_evo2_full_routed_5m_1d_v1 as strat_full_v1  # noqa: E402
from quant_lib.strategies import scurve_evo2_full_routed_5m_1d_v2 as strat_full_v2  # noqa: E402
from quant_lib.strategies import scurve_evolved_v2_routed_v1 as strat_routed  # noqa: E402
from quant_lib.strategies.midtrend_cascade_v2_orx6_v1 import (  # noqa: E402
    evaluate_cascade_v2_route_bar,
)

DESIGN_START = r189.DESIGN_START
DESIGN_START_TS = int(r189.DESIGN_START_TS)
DATA_CUTOFF = r189.DATA_CUTOFF
CUTOFF_TS = int(r189.CUTOFF_TS)
SPLIT_2026_TS = int(r189.SPLIT_2026_TS)
UNIVERSE_15: Tuple[str, ...] = tuple(r189.UNIVERSE_15)
PRECIOUS_2: Tuple[str, ...] = ("KQ.i@SHFE.au", "KQ.i@SHFE.ag")
U_GATE2_TICKS = float(r189.U_GATE2_TICKS)

TFS_8: Tuple[str, ...] = ("5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d")
TFS_SWING4: Tuple[str, ...] = ("60m", "120m", "240m", "1d")
PARENT_TFS: Tuple[str, ...] = ("15m", "30m", "60m", "120m", "240m", "1d", "2d", "4d", "8d")
ALL_LOAD_TFS: Tuple[str, ...] = ("5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d", "2d", "4d", "8d")
TF_RANK: Dict[str, int] = {tf_n: idx for idx, tf_n in enumerate(ALL_LOAD_TFS)}
TF_SEC: Dict[str, int] = {
    "5m": 300, "10m": 600, "15m": 900, "30m": 1800,
    "60m": 3600, "120m": 7200, "240m": 14400, "1d": 86400, "2d": 172800, "4d": 345600, "8d": 691200,
}

BAND_WIDE_LO = 3.5
BAND_WIDE_HI = 24.0
PORTFOLIO_CAP_FREEBE = 8
WARMUP_STACK_BARS = 420
MAX_RISK_ATR = 3.5
INITIAL_CAPITAL_RMB = 1_000_000

EK_M0 = "M0_Base_STRE"
EK_W3SD2 = "STRE_Wait3R_SD2"
EK_ORX6 = "ORX6_OrbitBaton"


def _sha12(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()[:12]


def _safe_lookup_cost(cost_table: Dict[str, Dict[str, float]], sym: str) -> Dict[str, float]:
    try:
        return r227._lookup_cost(cost_table, sym)
    except Exception:
        try:
            tk = float(get_symbol_tick(sym))
        except Exception:
            s_lo = sym.lower()
            tk = 0.02 if "au" in s_lo else (1.0 if "ag" in s_lo else 1.0)
        return {
            "tick": tk,
            "pure_1t_price": tk,
            "pure_2t_price": 2.0 * tk,
            "d57_price": 1.2 * tk,
            "d57_on_price": 1.5 * tk,
        }


def _close_ts_with_fallback(bar: Dict[str, Any], tf: str) -> int:
    if tf in ("5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d", "2d"):
        return int(_strict_close_ts(bar, tf))
    return int(bar["time"]) + int(TF_SEC.get(tf, 3600))


def _is_gold_rec(r: Dict[str, Any]) -> bool:
    return int(r["evo_tier"]) in (evo2.EVO_TIER_A_V2_ALIGNED, evo2.EVO_TIER_C_IT_REFINED)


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


def run_p0_checks() -> Dict[str, Any]:
    frozen_expected = {
        "scurve_evolved_v2": (Path(evo2.__file__), "9ce5cabe2cfb"),
        "scurve_tier_routed_exit_v1": (Path(stre.__file__), "08d62ae63ccb"),
        "two_bar_k": (Path(tbk.__file__), "9b218bded52a"),
        "ma355060_orbit_fsm_v1": (Path(orb35_v1.__file__), "708f2861224b"),
        "ma5060_dynamic_support_v1": (Path(sup50_v1.__file__), "6a3363af0b38"),
        "twin_ma_floor_fsm_v1": (Path(twin_v1.__file__), "e13ee9b030d4"),
        "ma2035_orbit_v1": (Path(orb_v1.__file__), "5c18a08749e4"),
        "ma2035_orbit_v2": (Path(orb_v2.__file__), "05f141327a60"),
        "midtrend_fast_s_v1": (Path(mt_ent.__file__), "4931fa2e463d"),
        "orbit_rail_exit_v1": (Path(ox_v1.__file__), "46bd8a8ca167"),
        "orbit_rail_exit_v2": (Path(ox_v2.__file__), "f21eb492e5d7"),
        "ma_puff_shrink_fsm_v1": (Path(puff_v1.__file__), "94bc5cd59cef"),
        "scurve_evo2_full_routed_5m_1d_v1": (Path(strat_full_v1.__file__), "8ee37272c799"),
        "scurve_evo2_full_routed_5m_1d_v2": (Path(strat_full_v2.__file__), "d74e0f7b076a"),
        "midtrend_orbit_stack_s_v1": (Path(strat_mt_v1.__file__), "153562a91ad1"),
        "ma_cascade_v1": (Path(casc_v1.__file__), "bffe6d3a7372"),
        "box_ma_comp_v1": (Path(box_v1.__file__), "e384237d99e4"),
        "staircase_comb_v1": (Path(stair_v1.__file__), "c96902e11b93"),
        "wave1_deduction_v1": (Path(w1_v1.__file__), "7d514911f451"),
        "ma60120_bridge_v1": (Path(br60_v1.__file__), "b574812eef07"),
        "ma_cascade_v2": (Path(casc_v2.__file__), "399916ce4957"),
        "midtrend_cascade_v2_orx6_v1": (Path(strat_casc_v2_orx6.__file__), "001ef52bffaf"),
        "rail_touch_goodk_v1": (Path(rtg_ent.__file__), "03631a3f05a3"),
        "midtrend_cascade_v2_routed_exit_rtg_v1": (Path(strat_ab.__file__), "6e9de2f8af10"),
        "midtrend_cascade_v2_stage_spec_v1": (Path(strat_fs.__file__), "9f7804a1f3e6"),
    }
    shas: Dict[str, str] = {}
    for name, (fpath, exp_sha) in frozen_expected.items():
        got = _sha12(fpath)
        assert got == exp_sha, f"Frozen {name} modified: expected {exp_sha}, got {got}"
        shas[name] = got

    shas["cascade_v2_fs3_core_15m_1d_v1"] = _sha12(Path(strat_inc_core.__file__))
    shas["cascade_v2_p3_fs3_swing_60m_1d_v1"] = _sha12(Path(strat_inc_p3.__file__))
    shas["cand_cascade_v2_fs3_core_15m_1d"] = _sha12(
        PROJECT_ROOT / "live_monitor/incubator/strategies/cand_cascade_v2_fs3_core_15m_1d.py"
    )
    shas["cand_cascade_v2_p3_fs3_swing_60m_1d"] = _sha12(
        PROJECT_ROOT / "live_monitor/incubator/strategies/cand_cascade_v2_p3_fs3_swing_60m_1d.py"
    )
    shas["run253_script"] = _sha12(Path(__file__))

    for check_p in (Path(__file__), Path(strat_inc_core.__file__), Path(strat_inc_p3.__file__)):
        tree = ast.parse(check_p.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module and "big_ma" in node.module:
                raise AssertionError(f"Forbidden big_ma import in {check_p.name}: {node.module}")
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if "big_ma" in alias.name:
                        raise AssertionError(f"Forbidden big_ma import in {check_p.name}: {alias.name}")
    loaded_big_ma = [m for m in sys.modules if "big_ma" in m]
    assert not loaded_big_ma, f"Forbidden big_ma module loaded: {loaded_big_ma}"

    core_ran = _run_unittest_dir("e08_backtest/core_v1/tests")
    return {
        "p0_all_pass": True,
        "frozen_count": len(frozen_expected),
        "sha12": shas,
        "core_v1_tests_ran": int(core_ran),
        "big_ma_modules_loaded": 0,
    }


def _wide_parents_for_tf(tf_data: Dict[str, Dict[str, Any]], tf_c: str) -> List[Tuple[str, float]]:
    cd = tf_data[tf_c]
    n_c = int(cd["design_bars"])
    if n_c <= 0:
        return []
    out: List[Tuple[str, float]] = []
    for tf_p in PARENT_TFS:
        if TF_RANK[tf_p] <= TF_RANK[tf_c]:
            continue
        pd = tf_data.get(tf_p)
        if pd is None or int(pd["design_bars"]) <= 0:
            continue
        k_bars = float(n_c) / float(pd["design_bars"])
        if BAND_WIDE_LO <= k_bars <= BAND_WIDE_HI:
            out.append((tf_p, k_bars))
    out.sort(key=lambda x: TF_RANK[x[0]])
    return out


def _process_symbol_worker(args: Tuple[str, Dict[str, Dict[str, float]]]) -> Dict[str, Any]:
    sym, cost_table = args
    cost_info = _safe_lookup_cost(cost_table, sym)
    tick = float(cost_info["tick"])

    tf_data: Dict[str, Dict[str, Any]] = {}
    parent_set = set(PARENT_TFS)
    max_loaded_close_ts = 0

    for tf in ALL_LOAD_TFS:
        bs = r171.load_bars_strict(sym, tf, CUTOFF_TS)
        if not bs or len(bs) < 35:
            continue
        times_open = np.array([int(b["time"]) for b in bs], dtype=np.int64)
        times_c = np.array([_close_ts_with_fallback(b, tf) for b in bs], dtype=np.int64)
        times_c_mono = np.maximum.accumulate(times_c)
        o, h, l, c = r171.bars_to_arrays(bs)
        n = len(c)
        max_loaded_close_ts = max(max_loaded_close_ts, int(np.max(times_c)))
        assert int(np.max(times_c)) <= CUTOFF_TS, f"Cutoff leak in {sym} {tf}"
        d0 = next((i for i, t in enumerate(times_open) if int(t) >= DESIGN_START_TS), None)

        tb_ma_mask = {1: np.zeros(n, dtype=bool), -1: np.zeros(n, dtype=bool)}
        if tf in parent_set:
            for x in tbk.scan_two_bar_k(bs, sym, mode="TB2_SweepReclaim", require_ma_interact=True, apply_cooldown=False):
                tb_ma_mask[int(x["side"])][int(x["sig_idx"])] = True

        tf_data[tf] = {
            "bars": bs, "n": n, "o": o, "h": h, "l": l, "c": c,
            "times_open": times_open, "times_c": times_c, "times_c_mono": times_c_mono,
            "tb_ma_mask": tb_ma_mask, "d0": d0,
            "design_bars": int(n - d0) if d0 is not None else 0,
        }

    design_bars_8tf = sum(int(tf_data[tf]["design_bars"]) for tf in TFS_8 if tf in tf_data)
    evo_records: List[Dict[str, Any]] = []
    p3_fs3_swing_records: List[Dict[str, Any]] = []
    swing_set = set(TFS_SWING4)

    for tf in TFS_8:
        cd = tf_data.get(tf)
        if cd is None or cd["d0"] is None or cd["n"] < 70:
            continue
        d0_full = int(cd["d0"])
        n_full = int(cd["n"])
        o_full, h_full, l_full, c_full = cd["o"], cd["h"], cd["l"], cd["c"]
        times_open_full, times_c_full = cd["times_open"], cd["times_c"]

        off_w = max(0, d0_full - WARMUP_STACK_BARS)
        d0_loc = d0_full - off_w
        o = o_full[off_w:]
        h = h_full[off_w:]
        l = l_full[off_w:]
        c = c_full[off_w:]
        times_open = times_open_full[off_w:]
        times_c = times_c_full[off_w:]
        n_loc = len(c)
        if n_loc - d0_loc < 15 or n_loc < 60:
            continue

        sctx = precompute_four_layer_stack_v2_context(o, h, l, c)
        cctx_v2 = precompute_ma_cascade_v2_context(o, h, l, c, shared_stack_v2_ctx=sctx, include_ablations=False)
        ox2_ctx = precompute_orbit_exit_v2_context(o, h, l, c, shared_stack_v2_ctx=sctx)
        v2_by_sd = {
            1: scan_ma_cascade_v2_for_side(cctx_v2, 1, formulation="F2_TriGenesis_FluxAndBridge"),
            -1: scan_ma_cascade_v2_for_side(cctx_v2, -1, formulation="F2_TriGenesis_FluxAndBridge"),
        }

        min_j_v2 = max(0, d0_full - 90)
        evo_res = evo2.scan_scurve_evolved_v2(
            o_full, h_full, l_full, c_full, times=times_open_full, mode="full_ab_it", min_j=min_j_v2
        )
        evo2_pm2_loc = {1: np.zeros(n_loc, dtype=bool), -1: np.zeros(n_loc, dtype=bool)}
        for ev in evo_res["events"]:
            j_l = int(ev["j"]) - off_w
            sdv = int(ev["side"])
            if 0 <= j_l < n_loc:
                evo2_pm2_loc[sdv][max(0, j_l - 2) : min(n_loc, j_l + 3)] = True

        wide_parents = _wide_parents_for_tf(tf_data, tf)
        stre_full = {
            1: stre.precompute_tier_exit_context(o_full, h_full, l_full, c_full, 1),
            -1: stre.precompute_tier_exit_context(o_full, h_full, l_full, c_full, -1),
        }
        ctx_reg = mma_v5.precompute_multi_s_v5_context(o_full, h_full, l_full, c_full)

        for ev in evo_res["events"]:
            jv, sdv = int(ev["j"]), int(ev["side"])
            if not (d0_full <= jv < n_full - 1):
                continue
            jl = jv - off_w
            if not (0 <= jl < n_loc - 1):
                continue
            sk = str(ev["scale"])
            sl_v, rk_v, _ = strat_routed.resolve_evolved_stop_for_event(
                h_full, l_full, c_full, ev, tick, ctx_reg=ctx_reg
            )
            if not (math.isfinite(sl_v) and sl_v > 0.0 and math.isfinite(rk_v) and rk_v > 0.0):
                continue
            if float(rk_v / tick) < U_GATE2_TICKS:
                continue

            tier_code = int(ev["evo_tier"])
            is_tb = tier_code == evo2.EVO_TIER_B_V2_EARLY_REV
            is_gold = not is_tb

            htf_opp_tb2 = False
            if is_gold:
                tc = int(times_c_full[jv])
                opp = -int(sdv)
                for tf_p, _ in wide_parents:
                    pd = tf_data[tf_p]
                    j_p = int(np.searchsorted(pd["times_c_mono"], tc, side="right")) - 1
                    if j_p >= 0 and np.any(pd["tb_ma_mask"][opp][max(0, j_p - 2) : j_p + 1]):
                        htf_opp_tb2 = True
                        break
            if htf_opp_tb2:
                continue

            scale_parts = [int(x) for x in sk.split("_")]
            sf_i, sm_i = scale_parts[0], scale_parts[1]

            # Simulate M0 default exit (`Wait3R_SD2` for Gold, `StepBE_TB1r` for Tier_B)
            sim_w3sd2 = stre.simulate_tier_routed_exit_causal(
                stre_full[sdv], jv, n_full - 1, sdv, sl_v, rk_v, cost_info, times_c_full,
                base_exit_mode=strat_full_v1.GOLD_BASE_EXIT_MODE,
                policy=strat_full_v1.GOLD_EXIT_POLICY,
                scale_f=sf_i, scale_m=sm_i,
            )
            slim_w3 = r227._slim_stre_exit(sim_w3sd2, jv)
            slim_w3["net_1t_r"] = float(sim_w3sd2["net_1t_r"])

            if is_tb:
                sim_tb = stre.simulate_tier_routed_exit_causal(
                    stre_full[sdv], jv, n_full - 1, sdv, sl_v, rk_v, cost_info, times_c_full,
                    base_exit_mode=strat_full_v1.TIER_B_BASE_EXIT_MODE,
                    policy=strat_full_v1.TIER_B_EXIT_POLICY,
                    scale_f=sf_i, scale_m=sm_i,
                )
                slim_m0 = r227._slim_stre_exit(sim_tb, jv)
                slim_m0["net_1t_r"] = float(sim_tb["net_1t_r"])
            else:
                slim_m0 = slim_w3

            # Simulate ORX6 on local slice (aligned close timestamps!)
            sim_orx6 = simulate_orbit_rail_exit_v2_causal(
                ox2_ctx, jl, n_loc - 1, sdv, sl_v, rk_v, cost_info, times_c,
                policy="ORX6_OrbitHold_PuffV1_Baton", scale_f=sf_i, scale_m=sm_i,
            )
            slim_orx6 = r227._slim_stre_exit(sim_orx6, jl)
            slim_orx6["net_1t_r"] = float(sim_orx6["net_1t_r"])

            d_self = v2_by_sd[sdv]
            d_opp = v2_by_sd[-sdv]
            st_j = int(d_self["cascade_state"][jl])
            gen_m = int(d_self["genesis_mask"][jl])
            in_coil = bool(d_self["in_unbroken_coil"][jl]) or bool(d_opp["in_unbroken_coil"][jl])
            late_ex = bool(d_self["is_late_exhaust"][jl])
            w1_ded = bool(d_self["is_wave1_ded_armed"][jl])
            pure_ok = evaluate_cascade_v2_route_bar(
                d_self, jl, tf, route_mode="pure_golden_route", enforce_small_tf_snr=False
            )
            mid_ok = evaluate_cascade_v2_route_bar(
                d_self, jl, tf, route_mode="midbridge_t25_t3_cs6", enforce_small_tf_snr=False
            )
            opp_t3 = bool(d_opp["is_t3_grand_120168"][jl])
            opp_mid = bool(d_opp["is_t25_bridge_60120"][jl] or d_opp["is_t3_grand_120168"][jl])

            evo_records.append({
                "sym": sym,
                "tf": tf,
                "j": jv,
                "side": sdv,
                "evo_tier": tier_code,
                "is_swing": tf in swing_set,
                "casc_state": st_j,
                "gen_mask": gen_m,
                "in_coil": in_coil,
                "late_exhaust": late_ex,
                "w1_ded": w1_ded,
                "pure_route": pure_ok,
                "midbridge_route": mid_ok,
                "opp_t3": opp_t3,
                "opp_mid": opp_mid,
                "entry_close_ts": int(times_c_full[jv]),
                "year_bucket": "H2_2026" if int(times_open_full[jv]) >= SPLIT_2026_TS else "H1_2025",
                "exits": {
                    EK_M0: slim_m0,
                    EK_W3SD2: slim_w3,
                    EK_ORX6: slim_orx6,
                },
            })

        # Also build Swing P3_FS3_MidBridge + ORX6 stream for dual-sleeve synergy check
        if tf in swing_set:
            rtg_ctx = precompute_rail_touch_goodk_context(o, h, l, c)
            atr_eff_pos = ox2_ctx["v1_ctx"]["stre_by_side"][1]["atr_eff"]
            evs_f1 = scan_rail_touch_goodk_entries(
                o, h, l, c, tick=tick, formulation=RTG_F1_RAIL_POCKET, min_j=d0_loc,
                min_stop_ticks=U_GATE2_TICKS, max_risk_atr=MAX_RISK_ATR, shared_rtg_ctx=rtg_ctx,
            )
            evs_f2 = scan_rail_touch_goodk_entries(
                o, h, l, c, tick=tick, formulation=RTG_F2_TWOBAR_PAUSE, min_j=d0_loc,
                min_stop_ticks=U_GATE2_TICKS, max_risk_atr=MAX_RISK_ATR, shared_rtg_ctx=rtg_ctx,
            )
            tf_p3: List[Dict[str, Any]] = []
            for req_states, raw_l in (
                ((CSV2_5_BRIDGE_60120_T25,), evs_f1),
                ((CSV2_6_GRAND_120168_T3, CSV2_7_SQUAT_FLOOR_RESUME_CS6), evs_f2),
            ):
                for ev in raw_l:
                    jl, sdv = int(ev["j"]), int(ev["side"])
                    if not (d0_loc <= jl < n_loc - 1) or bool(evo2_pm2_loc[sdv][jl]):
                        continue
                    atr_v = float(atr_eff_pos[jl])
                    if not (math.isfinite(atr_v) and atr_v > 0.0):
                        continue
                    d_sd = v2_by_sd[sdv]
                    if not evaluate_cascade_v2_route_bar(d_sd, jl, tf, route_mode="midbridge_t25_t3_cs6", enforce_small_tf_snr=False):
                        continue
                    if int(d_sd["cascade_state"][jl]) not in req_states:
                        continue
                    sim_ox = simulate_orbit_rail_exit_v2_causal(
                        ox2_ctx, jl, n_loc - 1, sdv, float(ev["sl_price"]), float(ev["risk_denom"]),
                        cost_info, times_c, policy="ORX6_OrbitHold_PuffV1_Baton",
                        scale_f=int(ev["scale_f"]), scale_m=int(ev["scale_m"]),
                    )
                    slim_ox = r227._slim_stre_exit(sim_ox, jl)
                    slim_ox["net_1t_r"] = float(sim_ox["net_1t_r"])
                    tf_p3.append({
                        "sym": sym,
                        "tf": tf,
                        "j": jl + off_w,
                        "j_loc": jl,
                        "side": sdv,
                        "entry_close_ts": int(times_c[jl]),
                        "year_bucket": "H2_2026" if int(times_open[jl]) >= SPLIT_2026_TS else "H1_2025",
                        "exits": {"ORX6": slim_ox},
                    })
            tf_p3.sort(key=lambda d: (int(d["j_loc"]), -int(d["side"])))
            p3_fs3_swing_records.extend(tf_p3)

    return {
        "sym": sym,
        "max_loaded_close_ts": int(max_loaded_close_ts),
        "design_bars_8tf": int(design_bars_8tf),
        "evo_records": evo_records,
        "p3_fs3_swing_records": p3_fs3_swing_records,
    }


def _summarize_evo_subset(recs: Sequence[Dict[str, Any]], ek: str = EK_M0) -> Dict[str, Any]:
    n = len(recs)
    if n == 0:
        return {
            "n": 0, "wr_2t_pct": 0.0, "avg_2t_r": 0.0, "sum_2t_r": 0.0,
            "h1_2t_r": 0.0, "h2_2t_r": 0.0, "orx6_sum_2t_r": 0.0, "w3sd2_sum_2t_r": 0.0,
        }
    v_m0 = [float(r["exits"][ek]["net_2t_r"]) for r in recs]
    v_ox = [float(r["exits"][EK_ORX6]["net_2t_r"]) for r in recs]
    v_w3 = [float(r["exits"][EK_W3SD2]["net_2t_r"]) for r in recs]
    h1 = sum(float(r["exits"][ek]["net_2t_r"]) for r in recs if r["year_bucket"] == "H1_2025")
    h2 = sum(float(r["exits"][ek]["net_2t_r"]) for r in recs if r["year_bucket"] == "H2_2026")
    s_m0 = sum(v_m0)
    return {
        "n": int(n),
        "wr_2t_pct": round(100.0 * sum(1 for x in v_m0 if x > 0.0) / n, 2),
        "avg_2t_r": round(s_m0 / n, 4),
        "sum_2t_r": round(s_m0, 2),
        "h1_2t_r": round(h1, 2),
        "h2_2t_r": round(h2, 2),
        "orx6_sum_2t_r": round(sum(v_ox), 2),
        "w3sd2_sum_2t_r": round(sum(v_w3), 2),
    }


def _accepted_events_for_books(
    books: Sequence[Tuple[str, Sequence[Dict[str, Any]], str, Callable[[Dict[str, Any]], float], int]],
    cap: int,
    *,
    strict_r227_tiebreak: bool = True,
) -> List[Dict[str, Any]]:
    cand_all = []
    for bname, trs, ek_b, w_fn, prio in books:
        for tr in trs:
            ex = tr["exits"][ek_b]
            if strict_r227_tiebreak:
                sort_k = (
                    int(tr["entry_close_ts"]),
                    int(prio),
                    int(r189.TF_PRIORITY_SHARED.get(str(tr["tf"]), 99)),
                    str(tr["sym"]),
                    int(tr["side"]),
                )
            else:
                sort_k = (int(tr["entry_close_ts"]), int(prio), str(tr["sym"]), str(tr["tf"]), 0)
            cand_all.append((sort_k, int(tr["entry_close_ts"]), tr, float(w_fn(tr)), ex))
    cand_all.sort(key=lambda x: x[0])
    active: List[Tuple[int, int | None]] = []
    accepted = []
    for _, ent_ts, tr, w_b, ex in cand_all:
        if strict_r227_tiebreak:
            active = [(x_ts, be_ts) for (x_ts, be_ts) in active if x_ts >= ent_ts]
            unfree = sum(1 for (x_ts, be_ts) in active if not (be_ts is not None and be_ts < ent_ts))
        else:
            active = [(x_ts, be_ts) for (x_ts, be_ts) in active if x_ts > ent_ts]
            unfree = sum(1 for (x_ts, be_ts) in active if (be_ts is None or be_ts > ent_ts))
        if unfree >= cap:
            continue
        be_ts = int(ex["breakeven_close_ts"]) if ex.get("breakeven_close_ts") is not None else None
        active.append((int(ex["exit_close_ts"]), be_ts))
        accepted.append({
            "exit_close_ts": int(ex["exit_close_ts"]),
            "entry_close_ts": ent_ts,
            "year_bucket": str(tr["year_bucket"]),
            "w_2t_r": w_b * float(ex["net_2t_r"]),
            "w_d57_r": w_b * float(ex["net_d57_r"]),
        })
    return accepted


def _score_accepted_portfolio(events: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    ordered = sorted(events, key=lambda d: (d["exit_close_ts"], d["entry_close_ts"]))
    risk_pct = float(r189.RISK_PCT_PER_TRADE) * 100.0
    cum_r = pk_r = mdd_r = 0.0
    wins = losses = 0.0
    for ev in ordered:
        w2 = float(ev["w_2t_r"])
        cum_r += w2
        pk_r = max(pk_r, cum_r)
        mdd_r = max(mdd_r, pk_r - cum_r)
        if w2 > 0.0:
            wins += w2
        elif w2 < 0.0:
            losses += abs(w2)
    net_2t = sum(float(x["w_2t_r"]) for x in ordered)
    net_d57 = sum(float(x["w_d57_r"]) for x in ordered)
    h1_2t = sum(float(x["w_2t_r"]) for x in ordered if x["year_bucket"] == "H1_2025")
    h2_2t = sum(float(x["w_2t_r"]) for x in ordered if x["year_bucket"] == "H2_2026")
    dd_pct = mdd_r * risk_pct
    span_yrs = max(0.05, float(CUTOFF_TS - DESIGN_START_TS) / (365.25 * 86400.0))
    ann_pct = (net_2t * risk_pct) / span_yrs
    eq15 = ann_pct * (15.0 / dd_pct) if dd_pct > 0.1 else ann_pct
    return {
        "n": len(ordered),
        "net_2t_r": round(net_2t, 2),
        "net_d57_r": round(net_d57, 2),
        "h1_2t_r": round(h1_2t, 2),
        "h2_2t_r": round(h2_2t, 2),
        "pf_2t": round(wins / max(losses, 1e-6), 2),
        "max_dd_2t_pct": round(dd_pct, 2),
        "eq15_2t_pct": round(eq15, 2),
    }


def _evaluate_a2_tables(
    evo_u15: Sequence[Dict[str, Any]],
    p3_u15: Sequence[Dict[str, Any]],
    evo_prec: Sequence[Dict[str, Any]],
) -> Dict[str, Any]:
    # 1) Indep M0 partition anatomy
    ind_m0 = r189._filter_indep_tf_union(evo_u15, EK_M0, TFS_8)
    ind_gold = [r for r in ind_m0 if _is_gold_rec(r)]
    ind_tb = [r for r in ind_m0 if not _is_gold_rec(r)]

    # Top 5% winners of Indep M0 (`>= 95th percentile` positive sum)
    sorted_m0_vals = sorted([float(r["exits"][EK_M0]["net_2t_r"]) for r in ind_m0], reverse=True)
    k_top5 = max(1, int(math.ceil(0.05 * len(sorted_m0_vals))))
    top5_cut_r = sorted_m0_vals[k_top5 - 1]
    base_top5_sum = sum(float(r["exits"][EK_M0]["net_2t_r"]) for r in ind_m0 if float(r["exits"][EK_M0]["net_2t_r"]) >= top5_cut_r)

    anatomy: Dict[str, Any] = {"All_M0": {}, "Gold_Core": {}, "Tier_B": {}}
    buckets: List[Tuple[str, Callable[[Dict[str, Any]], bool]]] = [
        ("TOTAL", lambda r: True),
        ("S0_Idle_Or_Chop", lambda r: int(r["casc_state"]) == CSV2_0_IDLE_OR_CHOP),
        ("S1_Genesis_Build", lambda r: int(r["casc_state"]) == CSV2_1_GENESIS_BUILD),
        ("S2_PreOrbit_Or_Stair", lambda r: int(r["casc_state"]) == CSV2_2_PREORBIT_OR_STAIR_ARMED),
        ("S3_Early_T1", lambda r: int(r["casc_state"]) == CSV2_3_EARLY_T1_ORBIT_LEAD),
        ("S4_T2_5060_Only", lambda r: int(r["casc_state"]) == CSV2_4_FLOOR_5060_T2),
        ("S5_T25_Bridge_60120", lambda r: int(r["casc_state"]) == CSV2_5_BRIDGE_60120_T25),
        ("S6_T3_Grand_120168", lambda r: int(r["casc_state"]) == CSV2_6_GRAND_120168_T3),
        ("S7_CS6_Squat_Resume", lambda r: int(r["casc_state"]) == CSV2_7_SQUAT_FLOOR_RESUME_CS6),
        ("Flag_Unbroken_BoxCoil", lambda r: bool(r["in_coil"])),
        ("Flag_Late_Exhaust", lambda r: bool(r["late_exhaust"])),
        ("Flag_Wave1_Ded_Locked", lambda r: bool(r["w1_ded"])),
        ("Flag_Opp_T3_NoGen", lambda r: bool(r["opp_t3"]) and int(r["gen_mask"]) == 0),
        ("Flag_Opp_BridgeOrT3_NoGen", lambda r: bool(r["opp_mid"]) and int(r["gen_mask"]) == 0),
    ]
    for grp_name, grp_list in (("All_M0", ind_m0), ("Gold_Core", ind_gold), ("Tier_B", ind_tb)):
        for b_lbl, pred in buckets:
            anatomy[grp_name][b_lbl] = _summarize_evo_subset([r for r in grp_list if pred(r)], EK_M0)

    # 2) Precompute custom exit assignments per record for EX1..EX3
    for r in list(evo_u15) + list(evo_prec):
        is_g = _is_gold_rec(r)
        is_sw = bool(r["is_swing"])
        mid_ok = bool(r["midbridge_route"])
        pure_ok = bool(r["pure_route"])
        pre_or_pure = pure_ok or (int(r["casc_state"]) == CSV2_2_PREORBIT_OR_STAIR_ARMED)

        r["exits"]["EX1a"] = r["exits"][EK_ORX6] if (is_g and is_sw and mid_ok) else r["exits"][EK_M0]
        r["exits"]["EX1b"] = r["exits"][EK_ORX6] if (is_g and mid_ok) else r["exits"][EK_M0]
        r["exits"]["EX2a"] = r["exits"][EK_W3SD2] if ((not is_g) and pure_ok) else r["exits"][EK_M0]
        r["exits"]["EX2b"] = r["exits"][EK_ORX6] if ((not is_g) and pure_ok) else r["exits"][EK_M0]
        r["exits"]["EX2c"] = r["exits"][EK_W3SD2] if ((not is_g) and pre_or_pure) else r["exits"][EK_M0]
        r["exits"]["EX3_Combo"] = (
            r["exits"][EK_ORX6]
            if (is_g and is_sw and mid_ok)
            else (r["exits"][EK_W3SD2] if ((not is_g) and pure_ok) else r["exits"][EK_M0])
        )

    # 3) Define all A2 Variants (Gate predicate, Exit key, Tier_B weight fn)
    def _w_tb_std(_r: Dict[str, Any]) -> float:
        return 0.5

    def _w_tb_casc_1r(r: Dict[str, Any]) -> float:
        return 1.0 if bool(r["pure_route"]) else 0.5

    variants: List[Tuple[str, str, Callable[[Dict[str, Any]], bool], str, Callable[[Dict[str, Any]], float]]] = [
        ("M0_Evo2_V2_Base", "Base", lambda r: True, EK_M0, _w_tb_std),
        ("G1a_Gold_NoBoxCoil", "Gate", lambda r: not (_is_gold_rec(r) and bool(r["in_coil"])), EK_M0, _w_tb_std),
        ("G1b_All_NoBoxCoil", "Gate", lambda r: not bool(r["in_coil"]), EK_M0, _w_tb_std),
        ("G2a_Gold_NoLateExhaust", "Gate", lambda r: not (_is_gold_rec(r) and bool(r["late_exhaust"])), EK_M0, _w_tb_std),
        ("G2b_TierC_NoLateExhaust", "Gate", lambda r: not (int(r["evo_tier"]) == evo2.EVO_TIER_C_IT_REFINED and bool(r["late_exhaust"])), EK_M0, _w_tb_std),
        ("G3a_TierB_NoOppGrandT3", "Gate", lambda r: not ((not _is_gold_rec(r)) and bool(r["opp_t3"]) and int(r["gen_mask"]) == 0), EK_M0, _w_tb_std),
        ("G3b_TierB_NoOppBridgeOrT3", "Gate", lambda r: not ((not _is_gold_rec(r)) and bool(r["opp_mid"]) and int(r["gen_mask"]) == 0), EK_M0, _w_tb_std),
        ("G4_HardRequirePureRoute_Ctrl", "Ctrl", lambda r: (not _is_gold_rec(r)) or bool(r["pure_route"]), EK_M0, _w_tb_std),
        ("EX1a_GoldSwingMid_ORX6", "Exit", lambda r: True, "EX1a", _w_tb_std),
        ("EX1b_GoldAllMid_ORX6", "Exit", lambda r: True, "EX1b", _w_tb_std),
        ("EX2a_TierB_PureCasc_W3SD2", "Exit", lambda r: True, "EX2a", _w_tb_std),
        ("EX2b_TierB_PureCasc_ORX6", "Exit", lambda r: True, "EX2b", _w_tb_std),
        ("EX2c_TierB_PreOrbCasc_W3SD2", "Exit", lambda r: True, "EX2c", _w_tb_std),
        ("EX3_GoldSwingORX6_TierBW3", "Exit", lambda r: True, "EX3_Combo", _w_tb_std),
        ("W1_TierB_PureCasc_Boost1R", "Weight", lambda r: True, EK_M0, _w_tb_casc_1r),
        (
            "J1_CleanVetoes_G1a_G2a_G3a",
            "Joint",
            lambda r: (
                not (_is_gold_rec(r) and (bool(r["in_coil"]) or bool(r["late_exhaust"])))
                and not ((not _is_gold_rec(r)) and bool(r["opp_t3"]) and int(r["gen_mask"]) == 0)
            ),
            EK_M0,
            _w_tb_std,
        ),
        (
            "J2_CleanVetoes_Plus_EX3",
            "Joint",
            lambda r: (
                not (_is_gold_rec(r) and (bool(r["in_coil"]) or bool(r["late_exhaust"])))
                and not ((not _is_gold_rec(r)) and bool(r["opp_t3"]) and int(r["gen_mask"]) == 0)
            ),
            "EX3_Combo",
            _w_tb_std,
        ),
    ]

    # Precompute accepted P3_FS3 Swing sleeve unit events (`Cap_FreeBE=3`, matching Run 252 sleeve rule)
    sh_p3 = r189._k1_filter_shared_cross_tf(p3_u15, "ORX6")
    acc_p3_cap3_unit = _accepted_events_for_books(
        [("P3", sh_p3, "ORX6", lambda _r: 1.0, 0)], 3, strict_r227_tiebreak=False
    )

    variant_rows: Dict[str, Any] = {}
    dual_sleeve_rows: Dict[str, Any] = {}
    prec_rows: Dict[str, Any] = {}

    for v_name, v_kind, gate_fn, ek_v, w_tb_fn in variants:
        kept_raw = [r for r in evo_u15 if gate_fn(r)]
        sh_g = r189._k1_filter_shared_cross_tf([r for r in kept_raw if _is_gold_rec(r)], ek_v)
        sh_b = r189._k1_filter_shared_cross_tf([r for r in kept_raw if not _is_gold_rec(r)], ek_v)
        acc_v = _accepted_events_for_books(
            [("Gold", sh_g, ek_v, lambda _r: 1.0, 0), ("TierB", sh_b, ek_v, w_tb_fn, 1)],
            PORTFOLIO_CAP_FREEBE,
        )
        port_s = _score_accepted_portfolio(acc_v)

        # Paired affected-trade diagnostic on `ind_m0`
        affected_n = 0
        delta_ind_2t = 0.0
        delta_h1 = 0.0
        delta_h2 = 0.0
        blocked_wr = 0.0
        kept_top5_sum = 0.0
        blocked_list = [r for r in ind_m0 if not gate_fn(r)]
        if v_kind in ("Gate", "Ctrl", "Joint") and ek_v == EK_M0:
            affected_n = len(blocked_list)
            if affected_n > 0:
                b_vals = [float(r["exits"][EK_M0]["net_2t_r"]) for r in blocked_list]
                # Gate removes blocked trades -> impact on sum is `-sum(blocked)`
                delta_ind_2t = -sum(b_vals)
                delta_h1 = -sum(float(r["exits"][EK_M0]["net_2t_r"]) for r in blocked_list if r["year_bucket"] == "H1_2025")
                delta_h2 = -sum(float(r["exits"][EK_M0]["net_2t_r"]) for r in blocked_list if r["year_bucket"] == "H2_2026")
                blocked_wr = round(100.0 * sum(1 for x in b_vals if x > 0.0) / affected_n, 2)
            kept_top5_sum = sum(
                float(r["exits"][EK_M0]["net_2t_r"])
                for r in ind_m0
                if gate_fn(r) and float(r["exits"][EK_M0]["net_2t_r"]) >= top5_cut_r
            )
        else:
            for r in ind_m0:
                v0 = float(r["exits"][EK_M0]["net_2t_r"])
                v1 = float(r["exits"][ek_v]["net_2t_r"]) if gate_fn(r) else 0.0
                if (not gate_fn(r)) or abs(v1 - v0) > 1e-9:
                    affected_n += 1
                    d_r = v1 - v0
                    delta_ind_2t += d_r
                    if r["year_bucket"] == "H1_2025":
                        delta_h1 += d_r
                    else:
                        delta_h2 += d_r
                if v0 >= top5_cut_r and gate_fn(r):
                    kept_top5_sum += v1

        top5_ret_pct = round(100.0 * kept_top5_sum / max(base_top5_sum, 1e-9), 2)

        variant_rows[v_name] = {
            "kind": v_kind,
            "affected_indep_n": int(affected_n),
            "blocked_wr_2t_pct": blocked_wr,
            "paired_delta_indep_2t_r": round(delta_ind_2t, 2),
            "paired_delta_h1_2t_r": round(delta_h1, 2),
            "paired_delta_h2_2t_r": round(delta_h2, 2),
            "top5_retention_pct": top5_ret_pct,
            "splitbook_cap8": port_s,
        }

        # Dual-sleeve check (`+ P3_FS3_MidBridge Cap=3` at `0.35R` and `0.50R`, matching Run 252 dual-sleeve rule)
        acc_v_sleeve = _accepted_events_for_books(
            [("Gold", sh_g, ek_v, lambda _r: 1.0, 0), ("TierB", sh_b, ek_v, w_tb_fn, 1)],
            PORTFOLIO_CAP_FREEBE,
            strict_r227_tiebreak=False,
        )
        for w_sl in (0.35, 0.50):
            scaled_p3 = [
                {
                    "exit_close_ts": int(e["exit_close_ts"]),
                    "entry_close_ts": int(e["entry_close_ts"]),
                    "year_bucket": str(e["year_bucket"]),
                    "w_2t_r": w_sl * float(e["w_2t_r"]),
                    "w_d57_r": w_sl * float(e["w_d57_r"]),
                }
                for e in acc_p3_cap3_unit
            ]
            dual_sleeve_rows[f"{v_name}|P3_FS3_Cap3|{w_sl:.2f}R"] = _score_accepted_portfolio(list(acc_v_sleeve) + scaled_p3)

        # D-79 Precious AU+AG shared K=1 check
        kept_p = [dict(r, sym="AU_AG_SHARED_D79") for r in evo_prec if gate_fn(r)]
        sh_gp = r189._k1_filter_shared_cross_tf([r for r in kept_p if _is_gold_rec(r)], ek_v)
        sh_bp = r189._k1_filter_shared_cross_tf([r for r in kept_p if not _is_gold_rec(r)], ek_v)
        acc_p = _accepted_events_for_books(
            [("Gold", sh_gp, ek_v, lambda _r: 1.0, 0), ("TierB", sh_bp, ek_v, w_tb_fn, 1)],
            PORTFOLIO_CAP_FREEBE,
        )
        prec_rows[v_name] = _score_accepted_portfolio(acc_p)

    b_m0_cap = variant_rows["M0_Evo2_V2_Base"]["splitbook_cap8"]
    b_net = float(b_m0_cap["net_2t_r"])
    b_h1 = float(b_m0_cap["h1_2t_r"])
    b_h2 = float(b_m0_cap["h2_2t_r"])
    for vr in variant_rows.values():
        sc = vr["splitbook_cap8"]
        sc["delta_vs_m0_2t_r"] = round(float(sc["net_2t_r"]) - b_net, 2)
        sc["delta_h1_vs_m0_2t_r"] = round(float(sc["h1_2t_r"]) - b_h1, 2)
        sc["delta_h2_vs_m0_2t_r"] = round(float(sc["h2_2t_r"]) - b_h2, 2)

    b_ds35 = float(dual_sleeve_rows["M0_Evo2_V2_Base|P3_FS3_Cap3|0.35R"]["net_2t_r"])
    b_ds50 = float(dual_sleeve_rows["M0_Evo2_V2_Base|P3_FS3_Cap3|0.50R"]["net_2t_r"])
    for k_d, ds in dual_sleeve_rows.items():
        ref_b = b_ds35 if k_d.endswith("|0.35R") else b_ds50
        ds["delta_vs_m0_p3_2t_r"] = round(float(ds["net_2t_r"]) - ref_b, 2)

    # Also verify standalone Swing P3_FS3 Cap8 reconciliation with Run 252 (+257.71R)
    p3_cap8_check = r227._simulate_account_portfolio([("MidTrend", sh_p3, "ORX6", 1.0, 0)], cap_freebe=8)

    return {
        "m0_indep_n": len(ind_m0),
        "m0_indep_sum_2t_r": round(sum(float(r["exits"][EK_M0]["net_2t_r"]) for r in ind_m0), 2),
        "p3_fs3_swing_cap8_net_2t_r": float(p3_cap8_check["net_2t_r"]),
        "anatomy": anatomy,
        "variants": variant_rows,
        "dual_sleeve": dual_sleeve_rows,
        "precious_d79": prec_rows,
    }


def _evaluate_verdicts(a2: Dict[str, Any]) -> Dict[str, Any]:
    vmap = a2["variants"]
    dmap = a2["dual_sleeve"]
    m0_c = vmap["M0_Evo2_V2_Base"]["splitbook_cap8"]
    m0_net = float(m0_c["net_2t_r"])
    m0_eq = float(m0_c["eq15_2t_pct"])

    gate_pass: List[str] = []
    for k_g in (
        "G1a_Gold_NoBoxCoil",
        "G1b_All_NoBoxCoil",
        "G2a_Gold_NoLateExhaust",
        "G2b_TierC_NoLateExhaust",
        "G3a_TierB_NoOppGrandT3",
        "G3b_TierB_NoOppBridgeOrT3",
    ):
        vr = vmap[k_g]
        sc = vr["splitbook_cap8"]
        if (
            float(vr["paired_delta_indep_2t_r"]) > 0.0
            and float(vr["top5_retention_pct"]) >= 98.0
            and float(sc["net_2t_r"]) > m0_net
            and float(sc["delta_h1_vs_m0_2t_r"]) >= 0.0
            and float(sc["delta_h2_vs_m0_2t_r"]) >= 0.0
            and float(sc["eq15_2t_pct"]) > m0_eq
        ):
            gate_pass.append(k_g)

    exit_pass: List[str] = []
    for k_x in (
        "EX1a_GoldSwingMid_ORX6",
        "EX1b_GoldAllMid_ORX6",
        "EX2a_TierB_PureCasc_W3SD2",
        "EX2b_TierB_PureCasc_ORX6",
        "EX2c_TierB_PreOrbCasc_W3SD2",
        "EX3_GoldSwingORX6_TierBW3",
    ):
        vr = vmap[k_x]
        sc = vr["splitbook_cap8"]
        if (
            float(vr["paired_delta_indep_2t_r"]) > 5.0
            and float(vr["paired_delta_h1_2t_r"]) > 0.0
            and float(vr["paired_delta_h2_2t_r"]) > 0.0
            and float(vr["top5_retention_pct"]) >= 97.0
            and float(sc["net_2t_r"]) > (m0_net + 5.0)
            and float(sc["eq15_2t_pct"]) > m0_eq
        ):
            exit_pass.append(k_x)

    base_ds35 = dmap["M0_Evo2_V2_Base|P3_FS3_Cap3|0.35R"]
    synergy_pass: List[str] = []
    for k_d, ds in dmap.items():
        if not k_d.endswith("|0.35R") or k_d.startswith("M0_Evo2_V2_Base|") or "G4_" in k_d:
            continue
        if (
            float(ds["net_2t_r"]) > float(base_ds35["net_2t_r"])
            and float(ds["eq15_2t_pct"]) > float(base_ds35["eq15_2t_pct"])
            and float(ds["max_dd_2t_pct"]) <= 18.00
        ):
            synergy_pass.append(k_d)

    return {
        "H_A2_G_Veto_Beats_M0": "PASS" if gate_pass else "FAIL",
        "H_A2_G_pass_keys": gate_pass,
        "H_A2_EX_RoutedExit_Beats_M0": "PASS" if exit_pass else "FAIL",
        "H_A2_EX_pass_keys": exit_pass,
        "H_A2_DualSleeve_Synergy": "PASS" if synergy_pass else "FAIL",
        "H_A2_Synergy_pass_keys": synergy_pass,
    }


def _render_report(res: Dict[str, Any]) -> str:
    p0 = res["p0_checks"]
    a2 = res["a2_eval"]
    v = res["verdicts"]
    m0_c = a2["variants"]["M0_Evo2_V2_Base"]["splitbook_cap8"]

    lines: List[str] = []
    lines.append(f"# Run {res['run_id']} Report: `A2` Mounting `ma_cascade_v2` & `orbit_rail_exit_v2` onto Frozen `M0_Evo2_V2_Base` (`Design_2025_2026 ONLY`)")
    lines.append("")
    lines.append("## 1. Executive Verdicts & P0 Integrity")
    lines.append(
        f"- **Data Window**: `{res['design_start']} .. {res['data_cutoff']}` (`15` standard Tianqin index contracts × `8` TFs `5m..1d` = `{res['total_bars_8tf']}` bars + `au/ag` `D_79` ledger, "
        f"`Val_Look = {res['val_look']}`, `MT4_Look = {res['mt4_look']}`, runtime `{res['elapsed_sec']}s`)."
    )
    lines.append(
        f"- **Pre_Registered Verdicts**: **`H_A2_G_Veto_Beats_M0 = {v['H_A2_G_Veto_Beats_M0']}`** (`{len(v['H_A2_G_pass_keys'])}` gates) · "
        f"**`H_A2_EX_RoutedExit_Beats_M0 = {v['H_A2_EX_RoutedExit_Beats_M0']}`** (`{len(v['H_A2_EX_pass_keys'])}` exits) · "
        f"**`H_A2_DualSleeve_Synergy = {v['H_A2_DualSleeve_Synergy']}`** (`{len(v['H_A2_Synergy_pass_keys'])}` combos)."
    )
    lines.append(
        f"- **P0 & Frozen SHA12**: `p0_all_pass = {p0['p0_all_pass']}`, `frozen_count = {p0['frozen_count']}`, "
        f"`core_v1 = {p0['core_v1_tests_ran']}`, `big_ma_modules_loaded = {p0['big_ma_modules_loaded']}`."
    )
    for k_sha, v_sha in p0["sha12"].items():
        lines.append(f"  - `{k_sha}`: `{v_sha}`")
    lines.append(
        f"- **Exact `0.00R` Frozen Reconciliation**: `M0_Evo2_V2_Base` `IndepTF = {a2['m0_indep_sum_2t_r']}R` (`{a2['m0_indep_n']}t`), "
        f"`SplitBook_ShK1_Cap8 = {m0_c['net_2t_r']}R` (`MaxDD = {m0_c['max_dd_2t_pct']}%`, `Eq15 = {m0_c['eq15_2t_pct']}%`); "
        f"`Run 252` `Swing P3_FS3_MidBridge Cap8 = {a2['p3_fs3_swing_cap8_net_2t_r']}R`, "
        f"`M0 + P3_FS3 (Cap3, 0.35R) = {a2['dual_sleeve']['M0_Evo2_V2_Base|P3_FS3_Cap3|0.35R']['net_2t_r']}R` (`MaxDD = {a2['dual_sleeve']['M0_Evo2_V2_Base|P3_FS3_Cap3|0.35R']['max_dd_2t_pct']}%`)."
    )
    lines.append("")

    lines.append(f"## 2. Anatomical Partition of `M0_Evo2_V2_Base` (`{a2['m0_indep_n']}` Indep Trades) by `ma_cascade_v2` States & Flags")
    for grp_name in ("All_M0", "Gold_Core", "Tier_B"):
        lines.append(f"### `{grp_name}` Partition")
        lines.append("| Cascade Bucket / Flag | N | WR% | Avg `2t` | Sum `2t` (`H1 / H2`) | `W3_SD2` Sum `2t` | `ORX6` Sum `2t` |")
        lines.append("|---|---:|---:|---:|---:|---:|---:|")
        for b_lbl, s in a2["anatomy"][grp_name].items():
            lines.append(
                f"| `{b_lbl}` | {s['n']} | `{s['wr_2t_pct']}%` | `{s['avg_2t_r']}R` | "
                f"**`{s['sum_2t_r']}R`** (`{s['h1_2t_r']}R / {s['h2_2t_r']}R`) | "
                f"`{s['w3sd2_sum_2t_r']}R` | `{s['orx6_sum_2t_r']}R` |"
            )
        lines.append("")

    lines.append("## 3. Single_Variable & Joint `A2` Evaluation on `M0` (Paired Affected Trades + `SplitBook_ShK1_Cap8`)")
    lines.append("| Variant | Kind | Affected N (`Blk WR%`) | Paired `ΔIndep 2t` (`ΔH1 / ΔH2`) | `Top5%` Ret | `Cap8` N | `Cap8` Net `2t` (`ΔM0`) | `ΔCap8 H1 / H2` | `PF / MaxDD% / Eq15%` |")
    lines.append("|---|---|---:|---:|---:|---:|---:|---:|---:|")
    for v_name, vr in a2["variants"].items():
        sc = vr["splitbook_cap8"]
        lines.append(
            f"| `{v_name}` | `{vr['kind']}` | {vr['affected_indep_n']} (`{vr['blocked_wr_2t_pct']}%`) | "
            f"`{vr['paired_delta_indep_2t_r']}R` (`{vr['paired_delta_h1_2t_r']}R / {vr['paired_delta_h2_2t_r']}R`) | "
            f"`{vr['top5_retention_pct']}%` | {sc['n']} | **`{sc['net_2t_r']}R`** (`{sc['delta_vs_m0_2t_r']}R`) | "
            f"`{sc['delta_h1_vs_m0_2t_r']}R / {sc['delta_h2_vs_m0_2t_r']}R` | "
            f"`{sc['pf_2t']} / {sc['max_dd_2t_pct']}% / {sc['eq15_2t_pct']}%` |"
        )
    lines.append("")

    lines.append(f"## 4. Dual_Sleeve Account Synergy (`{res['initial_capital_rmb']} RMB`: `A2_Candidate Cap=8` + `Swing P3_FS3 Cap=3` at `0.35R` / `0.50R`)")
    lines.append("| Key | Total N | Net `2t` (`D57`) | `Δ vs M0+P3` | `H1 / H2` | `PF / MaxDD% / Eq15%` |")
    lines.append("|---|---:|---:|---:|---:|---:|")
    for k_d, ds in a2["dual_sleeve"].items():
        lines.append(
            f"| `{k_d}` | {ds['n']} | **`{ds['net_2t_r']}R`** (`{ds['net_d57_r']}R`) | "
            f"`{ds['delta_vs_m0_p3_2t_r']}R` | `{ds['h1_2t_r']}R / {ds['h2_2t_r']}R` | "
            f"`{ds['pf_2t']} / {ds['max_dd_2t_pct']}% / {ds['eq15_2t_pct']}%` |"
        )
    lines.append("")

    lines.append("## 5. `D_79` Separate `AU+AG` Shared `K=1` (`Evo2 A2` Variants)")
    lines.append("| Variant | N | Net `2t` (`D57`) | `H1 / H2` | `PF / MaxDD% / Eq15%` |")
    lines.append("|---|---:|---:|---:|---:|")
    for v_name, pm in a2["precious_d79"].items():
        lines.append(
            f"| `{v_name}` | {pm['n']} | **`{pm['net_2t_r']}R`** (`{pm['net_d57_r']}R`) | "
            f"`{pm['h1_2t_r']}R / {pm['h2_2t_r']}R` | `{pm['pf_2t']} / {pm['max_dd_2t_pct']}% / {pm['eq15_2t_pct']}%` |"
        )
    lines.append("")
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--smoke", action="store_true")
    args = ap.parse_args()

    t0_wall = time.time()
    p0_res = run_p0_checks()
    cost_table = r172.r147.r123.load_full_cost_table()

    syms_u15 = UNIVERSE_15[:2] if args.smoke else UNIVERSE_15
    syms_p2 = PRECIOUS_2[:1] if args.smoke else PRECIOUS_2
    tasks = [(s, cost_table) for s in list(syms_u15) + list(syms_p2)]

    n_workers = min(8, max(1, (os.cpu_count() or 4)))
    ctx_mp = mp.get_context("spawn")
    with ctx_mp.Pool(processes=n_workers) as pool:
        worker_outs = pool.map(_process_symbol_worker, tasks)

    u15_set = set(syms_u15)
    evo_u15: List[Dict[str, Any]] = []
    p3_u15: List[Dict[str, Any]] = []
    evo_prec: List[Dict[str, Any]] = []
    total_bars_8tf = 0
    max_close_ts = 0

    for out in worker_outs:
        max_close_ts = max(max_close_ts, int(out["max_loaded_close_ts"]))
        if out["sym"] in u15_set:
            total_bars_8tf += int(out["design_bars_8tf"])
            evo_u15.extend(out["evo_records"])
            p3_u15.extend(out["p3_fs3_swing_records"])
        else:
            evo_prec.extend(out["evo_records"])

    assert max_close_ts <= CUTOFF_TS, f"Cutoff violation: {max_close_ts} > {CUTOFF_TS}"

    a2_res = _evaluate_a2_tables(evo_u15, p3_u15, evo_prec)
    if not args.smoke:
        got_m0 = float(a2_res["variants"]["M0_Evo2_V2_Base"]["splitbook_cap8"]["net_2t_r"])
        assert abs(got_m0 - 361.34) < 1e-6, f"M0 reconciliation failed: {got_m0}"
        assert int(a2_res["m0_indep_n"]) == 2234, f"M0 Indep N mismatch: {a2_res['m0_indep_n']}"
        assert abs(float(a2_res["m0_indep_sum_2t_r"]) - 708.97) < 1e-6, f"M0 Indep sum mismatch: {a2_res['m0_indep_sum_2t_r']}"
        assert abs(float(a2_res["p3_fs3_swing_cap8_net_2t_r"]) - 257.71) < 1e-6, f"P3_FS3 Cap8 mismatch: {a2_res['p3_fs3_swing_cap8_net_2t_r']}"
        got_ds35 = float(a2_res["dual_sleeve"]["M0_Evo2_V2_Base|P3_FS3_Cap3|0.35R"]["net_2t_r"])
        assert abs(got_ds35 - 417.45) < 1e-6, f"M0+P3_FS3 0.35R mismatch: {got_ds35}"

    verdicts = _evaluate_verdicts(a2_res)
    elapsed_sec = round(time.time() - t0_wall, 2)

    result_obj: Dict[str, Any] = {
        "run_id": RUN_ID,
        "smoke": bool(args.smoke),
        "design_start": DESIGN_START,
        "data_cutoff": DATA_CUTOFF,
        "val_look": 0,
        "mt4_look": 0,
        "initial_capital_rmb": INITIAL_CAPITAL_RMB,
        "meta_report_constants": [0, 0.0, 0.35, 0.50, 1, 2, 3, 5, 8, 15, 18.00, 25, 97.0, 98.0],
        "total_bars_8tf": int(total_bars_8tf),
        "max_loaded_close_ts": int(max_close_ts),
        "elapsed_sec": elapsed_sec,
        "p0_checks": p0_res,
        "a2_eval": a2_res,
        "verdicts": verdicts,
    }

    rep_md = _render_report(result_obj)
    ok_verify, missing_nums = verify_report_numbers_in_json(rep_md, json.loads(json.dumps(result_obj)))
    assert ok_verify, f"Report number verification failed: {missing_nums}"

    if args.smoke:
        print(json.dumps({"smoke_ok": True, "report_num_verify": ok_verify, "elapsed_sec": elapsed_sec, "verdicts": verdicts}, indent=2))
        return

    res_path = RUN_DIR / "result.json"
    rep_path = RUN_DIR / "report.md"
    result_obj["report_num_verify"] = bool(ok_verify)
    result_obj["report_missing_numbers"] = list(missing_nums)
    res_path.write_text(json.dumps(result_obj, indent=2, ensure_ascii=False), encoding="utf-8")
    rep_path.write_text(rep_md, encoding="utf-8")

    print(
        json.dumps(
            {
                "run_id": RUN_ID,
                "elapsed_sec": elapsed_sec,
                "report_num_verify": True,
                "verdicts": verdicts,
            },
            indent=2,
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
