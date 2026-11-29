#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Run 254 (Explore · `exit` · `3m~10m` High-SNR Wave-1 Empowered Ultra-Short Independent Sub-Ledger & Physical Pool Separation):
  Executes ZPJ's `"C GO"` on `Design_2025_2026 ONLY` (`Val_Look = 0`, `MT4_Look = 0`), strictly obeying `AGENTS.md`
  Rule 3, Rule 4, and `STRATEGY_ROSTER.md` (`All15` standard universe with ZERO `LowCost6` symbol cherry-picking):

  1. `2 × 2` Zero-Magic-Number Forward Stage-Specialization Formulations (`smalltf_cascade_v2_w1_subledger_v1.py`)
     compared head-to-head against frozen `E0_FastS_Base`, `E2_RTG_F2_TwoBar`, `FS1_T1FastS_MidRTGF2`, and
     `FS3_ThreeGear_FS_F1_F2` (`Core` winner) on `SmallTF_3m_10m` (`3m`, `5m`, `10m` reported both combined and
     individually):
     - `SF1_FS2_W1Arm_TwoBar` (`sf1_fs2_w1arm_twobar` — exact `Run 252 FS2` reference):
       `T1 & ~W1 -> FastS`, `(T1 & W1) | T2.5 / T3 -> RTG_F2`.
     - `SF2_W1ThreeGear_F1Bridge` (`sf2_w1_three_gear_f1bridge` — Wave-1 2-bar + `T2.5` 3-bar pocket):
       `T1 & ~W1 -> FastS`, `(T1 & W1) | T3 -> RTG_F2`, `T2.5 -> RTG_F1_Pocket`.
     - `SF3_PureW1Gate_F1Bridge` (`sf3_pure_w1gate_f1bridge` — drops lagging `FastS` on weak unarmed `T1` + `T2.5` pocket):
       `T1 & ~W1 -> None`, `(T1 & W1) | T3 -> RTG_F2`, `T2.5 -> RTG_F1_Pocket`.
     - `SF4_PureW1Gate_AllF2` (`sf4_pure_w1gate_all_f2` — drops lagging `FastS` on weak unarmed `T1` + `RTG_F2` on `T2.5/T3`).

  2. Single-Variable Ablations (`AGENTS.md` Rule 4):
     - Axis `G_SNR` (Friction & Stop-Tick SNR Gate on `3m~10m`, holding entry & `ORX6` exit fixed):
       `SNR0_NoGate_8t` (`ATR` unrestricted, `stop>=8t`) vs `SNR15_Stop8t` (`ATR>=15t`, `stop>=8t` standard) vs
       `SNR15_Stop12t` (`ATR>=15t`, `stop>=12t` `<=16.7%` 2t-cost ratio) vs `SNR15_PlusCS6` (enabling `CS6` squat on `3m~10m`).
     - Axis `EX` (Fixed-Entry 5-Exit Pairing on `3m~10m`):
       `X0_Uniform_ORX6` vs `X_StepBE` (`ORX0`) vs `X1_Uniform_Wait3R_SD2` vs `X2_A1a_StateOnly` vs `X3_A1b_StateSwing`.
     - `20`-Seed `K=1` Unconditional & `SameGate` Matched-Risk Matched-Exit Random Controls on `SmallTF_3m_10m` (`3m, 5m, 10m`).

  3. Physical Pool Separation Proof & `100万` Account Sub-Ledger Integration (`D-72`):
     - Proof of Pool Separation: Mixing `SmallTF_3m_10m` + `Core_15m_1d FS3×X2` into one shared `Cap_FreeBE=8` pool vs
       keeping `Core_15m_1d (Cap=8)` and `SmallTF_3m_10m (Cap=2/3)` physically separated!
     - `100万` Account Increment: Adding `SmallTF_3m_10m` (and `3m_Only` uncovered-TF sub-slice) at pre-specified micro
       risk budgets `w_sm in {0.20, 0.25, 0.30, 0.35} × Cap_Small in {2, 3}` onto:
       (a) `M0_Evo2_V2_Base (Cap=8)` (`+361.34R, MaxDD 18.02%`);
       (b) `M0 (Cap=8) + Swing P3_FS3 (Cap=3, 0.35R)` (`+417.45R, MaxDD 17.68%` — Full Three-Book Lifecycle Portfolio).

Hard Locks:
  - `Design_2025_2026 ONLY` (`Val_Look = 0`, `MT4_Look = 0`).
  - Zero edits to all `29` frozen `.py` modules/plugins or `live_monitor/`.
  - Strictly ZERO `big_ma_background` (`MA100/175/300`) imports, ZERO fixed cross-TF pairs, ZERO symbol whitelists, and ZERO calendar parameters (`D-75`).
"""
from __future__ import annotations

import argparse
import ast
import datetime as dt
import gzip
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

os.environ.setdefault("VECLIB_MAXIMUM_THREADS", "1")
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("OMP_NUM_THREADS", "1")
warnings.filterwarnings("ignore", category=RuntimeWarning)

RUN_ID = 254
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

import data_adapter  # noqa: E402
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
    CSV2_3_EARLY_T1_ORBIT_LEAD,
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
from quant_lib.strategies import smalltf_cascade_v2_w1_subledger_v1 as strat_sm  # noqa: E402
from quant_lib.strategies.midtrend_cascade_v2_orx6_v1 import (  # noqa: E402
    evaluate_cascade_v2_route_bar,
)
from quant_lib.strategies.midtrend_cascade_v2_stage_spec_v1 import (  # noqa: E402
    select_stage_specialized_source,
)
from quant_lib.strategies.smalltf_cascade_v2_w1_subledger_v1 import (  # noqa: E402
    evaluate_smalltf_cascade_gate_bar,
    select_smalltf_stage_source,
)

DESIGN_START = r189.DESIGN_START
DESIGN_START_TS = int(r189.DESIGN_START_TS)
DATA_CUTOFF = r189.DATA_CUTOFF
CUTOFF_TS = int(r189.CUTOFF_TS)
SPLIT_2026_TS = int(r189.SPLIT_2026_TS)
UNIVERSE_15: Tuple[str, ...] = tuple(r189.UNIVERSE_15)
PRECIOUS_2: Tuple[str, ...] = ("KQ.i@SHFE.au", "KQ.i@SHFE.ag")
U_GATE2_TICKS = float(r189.U_GATE2_TICKS)

TFS_9: Tuple[str, ...] = ("3m", "5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d")
TFS_8: Tuple[str, ...] = ("5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d")
TFS_SMALL3: Tuple[str, ...] = ("3m", "5m", "10m")
TFS_SMALL4_SNR: Tuple[str, ...] = ("3m", "5m", "10m", "15m")
TFS_CORE6: Tuple[str, ...] = ("15m", "30m", "60m", "120m", "240m", "1d")
TFS_SWING4: Tuple[str, ...] = ("60m", "120m", "240m", "1d")
PARENT_TFS: Tuple[str, ...] = ("15m", "30m", "60m", "120m", "240m", "1d", "2d", "4d", "8d")
ALL_LOAD_TFS: Tuple[str, ...] = ("3m", "5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d", "2d", "4d", "8d")
TF_RANK: Dict[str, int] = {tf_n: idx for idx, tf_n in enumerate(ALL_LOAD_TFS)}
TF_SEC: Dict[str, int] = {
    "1m": 60, "3m": 180, "5m": 300, "10m": 600, "15m": 900, "30m": 1800,
    "60m": 3600, "120m": 7200, "240m": 14400, "1d": 86400, "2d": 172800, "4d": 345600, "8d": 691200,
}

BAND_WIDE_LO = 3.5
BAND_WIDE_HI = 24.0
PORTFOLIO_CAP_FREEBE = 8
SMALLTF_STANDALONE_CAP = 6
WARMUP_STACK_BARS = 420
MAX_RISK_ATR = 3.5
ROUTED_EK = "Routed"
N_RAND_SEEDS = 20
INITIAL_CAPITAL_RMB = 1_000_000

SMALL_WEIGHTS_4: Tuple[float, ...] = (0.20, 0.25, 0.30, 0.35)
SMALL_CAPS_2: Tuple[int, ...] = (2, 3)

RAW_SIM_POLICIES: Tuple[str, ...] = (
    "ORX0_StepBE_Base",
    "ORX1_Wait3R_SD2_Ref",
    "ORX6_OrbitHold_PuffV1_Baton",
)

EXIT_SCHEMES_5: Tuple[str, ...] = (
    "X0_Uniform_ORX6",
    "X_StepBE",
    "X1_Uniform_Wait3R_SD2",
    "X2_A1a_StateOnly_Routed",
    "X3_A1b_StateSwing_Routed",
)

SMALLTF_MODELS_8: Tuple[str, ...] = (
    "E0_FastS_Base",
    "E2_RTG_F2_TwoBar",
    "FS1_T1FastS_MidRTGF2",
    "FS3_ThreeGear_CoreRef",
    "SF1_FS2_W1Arm_TwoBar",
    "SF2_W1ThreeGear_F1Bridge",
    "SF3_PureW1Gate_F1Bridge",
    "SF4_PureW1Gate_AllF2",
)

SF_MODE_MAP: Dict[str, str] = {
    "SF1_FS2_W1Arm_TwoBar": "sf1_fs2_w1arm_twobar",
    "SF2_W1ThreeGear_F1Bridge": "sf2_w1_three_gear_f1bridge",
    "SF3_PureW1Gate_F1Bridge": "sf3_pure_w1gate_f1bridge",
    "SF4_PureW1Gate_AllF2": "sf4_pure_w1gate_all_f2",
}


def _sha12(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()[:12]


def _det_seed(tag: str, seed_idx: int) -> int:
    return int(hashlib.md5(f"r254|{tag}|{seed_idx}".encode("utf-8")).hexdigest()[:8], 16)


def _safe_lookup_cost(cost_table: Dict[str, Dict[str, float]], sym: str) -> Dict[str, float]:
    try:
        return r227._lookup_cost(cost_table, sym)
    except Exception:
        try:
            tk = float(get_symbol_tick(sym))
        except Exception:
            s_lo = sym.lower()
            tk = 0.02 if "au" in s_lo else (1.0 if "ag" in s_lo else 0.2)
        return {
            "tick": tk,
            "pure_1t_price": tk,
            "pure_2t_price": 2.0 * tk,
            "d57_price": 1.2 * tk,
            "d57_on_price": 1.5 * tk,
        }


def _close_ts_with_fallback(bar: Dict[str, Any], tf: str) -> int:
    if tf in ("3m", "5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d", "2d"):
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


def run_p0_integrity_checks(cost_table: Dict[str, Dict[str, float]]) -> Dict[str, Any]:
    """Verify all 29 frozen SHA12s, AST zero `big_ma` / calendar parameters, unit tests, and worker parity."""
    inc_dir = PROJECT_ROOT / "live_monitor/incubator/strategies"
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
        "cascade_v2_fs3_core_15m_1d_v1": (Path(strat_inc_core.__file__), "4130ac73aae4"),
        "cascade_v2_p3_fs3_swing_60m_1d_v1": (Path(strat_inc_p3.__file__), "28dcb4ec213b"),
        "cand_cascade_v2_fs3_core_15m_1d": (inc_dir / "cand_cascade_v2_fs3_core_15m_1d.py", "1d6f371c8e70"),
        "cand_cascade_v2_p3_fs3_swing_60m_1d": (inc_dir / "cand_cascade_v2_p3_fs3_swing_60m_1d.py", "07ebe23e7e27"),
    }
    shas: Dict[str, str] = {}
    for k, (fp, exp_sha) in frozen_expected.items():
        actual = _sha12(fp)
        assert actual == exp_sha, f"Frozen SHA12 mismatch for {k}: {actual} != {exp_sha}"
        shas[k] = actual
    shas["smalltf_cascade_v2_w1_subledger_v1"] = _sha12(Path(strat_sm.__file__))
    shas["run254_script"] = _sha12(Path(__file__).resolve())

    for check_p in (Path(__file__).resolve(), Path(strat_sm.__file__)):
        tree = ast.parse(check_p.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                assert "big_ma" not in node.module, f"Forbidden big_ma import in {check_p}"
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert "big_ma" not in alias.name, f"Forbidden big_ma import in {check_p}"
    loaded_big_ma = [m for m in sys.modules if "big_ma_background" in m]
    assert not loaded_big_ma, f"Runtime loaded big_ma_background: {loaded_big_ma}"

    core_ran = _run_unittest_dir("e08_backtest/core_v1/tests")
    strat_ran = _run_unittest_dir("quant_lib/strategies")

    # Worker vs thin-recipe parity check on S-0506 (`SHFE.ni 3m`) / `KQ.i@SHFE.ni 5m`
    sym_s, tf_s = "KQ.i@SHFE.ni", "5m"
    bars_s = r171.load_bars_strict(sym_s, tf_s, CUTOFF_TS)[-720:]
    rctx_s = strat_sm.REGIME_FN(sym_s, tf_s, bars_s)
    assert rctx_s.get("ready") is True
    o_s, h_s, l_s, c_s = rctx_s["o"], rctx_s["h"], rctx_s["l"], rctx_s["c"]
    tk_s = float(rctx_s["tick"])
    evs_fs_s = mt_ent.scan_midtrend_fast_s_entries(
        o_s, h_s, l_s, c_s, tick=tk_s, min_stop_ticks=U_GATE2_TICKS, max_risk_atr=MAX_RISK_ATR, shared_sfsm_ctx=rctx_s["stack_ctx"]["sfsm_ctx"]
    )
    evs_f1_s = scan_rail_touch_goodk_entries(
        o_s, h_s, l_s, c_s, tick=tk_s, formulation=RTG_F1_RAIL_POCKET, min_stop_ticks=U_GATE2_TICKS, max_risk_atr=MAX_RISK_ATR, shared_rtg_ctx=rctx_s["rtg_ctx"]
    )
    evs_f2_s = scan_rail_touch_goodk_entries(
        o_s, h_s, l_s, c_s, tick=tk_s, formulation=RTG_F2_TWOBAR_PAUSE, min_stop_ticks=U_GATE2_TICKS, max_risk_atr=MAX_RISK_ATR, shared_rtg_ctx=rctx_s["rtg_ctx"]
    )
    d_by_sd_s = rctx_s["d_by_sd"]
    for m_key, ssm in SF_MODE_MAP.items():
        via_strat = [
            (int(x["sig_idx"]), int(x["side"]), round(float(x["stop_price"]), 6))
            for x in strat_sm.ENTRY_FN(sym_s, tf_s, bars_s, regime_ctx=rctx_s, smalltf_stage_mode=ssm)
            if strat_sm.REGIME_GATE_FN(x, rctx_s)
        ]
        via_inline = []
        for src_k, raw_l in (("fast_s", evs_fs_s), ("rtg_f1", evs_f1_s), ("rtg_f2", evs_f2_s)):
            for e in raw_l:
                j_i, sd_i = int(e["j"]), int(e["side"])
                if bool(rctx_s["evo_pm2_mask"][sd_i][j_i]):
                    continue
                atr_v = float(rctx_s["atr_eff"][j_i])
                if not (math.isfinite(atr_v) and atr_v > 0.0):
                    continue
                if not evaluate_smalltf_cascade_gate_bar(d_by_sd_s[sd_i], j_i, atr_ticks=atr_v / tk_s):
                    continue
                if select_smalltf_stage_source(int(d_by_sd_s[sd_i]["cascade_state"][j_i]), bool(d_by_sd_s[sd_i]["is_wave1_ded_armed"][j_i]), smalltf_stage_mode=ssm) == src_k:
                    via_inline.append((j_i, sd_i, round(float(e["sl_price"]), 6)))
        via_inline.sort(key=lambda t: (t[0], -t[1]))
        assert via_strat == via_inline, f"Recipe vs worker parity mismatch for {m_key}"

    return {
        "p0_all_pass": True,
        "frozen_count": len(frozen_expected),
        "sha12": shas,
        "core_v1_tests_ran": int(core_ran),
        "strategy_tests_ran": int(strat_ran),
        "strategy_worker_parity_ok": True,
        "big_ma_modules_loaded": 0,
    }


def run_smalltf_anchor_audit(cost_table: Dict[str, Dict[str, float]]) -> List[Dict[str, Any]]:
    """Audit `FS3_CoreRef` vs `SF1..SF4` (under `ORX6`) across 4 small-TF genesis/wave-1 anchors."""
    anchors = [
        ("SN_P_3m_Wave1", "SHFE.sn2612P350000", "3m", 1, 2.0, "2026-11-05 22:45", "2026-11-06 00:09", "2026-11-06 00:15"),
        ("SN_P_1m_Wave1", "SHFE.sn2612P350000", "1m", 1, 2.0, "2026-11-05 22:30", "2026-11-06 00:08", "2026-11-06 00:12"),
        ("MO_C_3m_Stair", "CFFEX.MO2612-C-6000", "3m", 1, 0.2, "2026-11-27 10:24", "2026-11-27 13:30", "2026-11-27 14:57"),
        ("SN_P_3m_WeakChop", "SHFE.sn2612P350000", "3m", 1, 2.0, "2026-11-05 09:00", "2026-11-05 09:36", "2026-11-05 11:30"),
    ]
    rows: List[Dict[str, Any]] = []
    for tag, sym, tf, sd, tk, w0_s, w1_s, end_s in anchors:
        bars = data_adapter.bars(PROJECT_ROOT, sym, tf, limit=20000, contract_id=f"tianqin:{sym}")["bars"]
        ts_all = np.array([int(b["time"]) for b in bars], dtype=np.int64)
        dt_all = np.array([dt.datetime.fromtimestamp(int(t), dt.timezone.utc).strftime("%Y-%m-%d %H:%M") for t in ts_all])
        i_end_all = int(np.where(dt_all <= end_s)[0][-1])
        i0_all = int(np.where(dt_all >= w0_s)[0][0])
        i1_all = int(np.where(dt_all <= w1_s)[0][-1])
        off_a = max(0, i0_all - 520)
        sub_bars = bars[off_a : i_end_all + 1]
        ts = ts_all[off_a : i_end_all + 1]
        dt_s = dt_all[off_a : i_end_all + 1]
        i0, i1 = i0_all - off_a, i1_all - off_a
        o = np.array([float(b["open"]) for b in sub_bars], dtype=np.float64)
        h = np.array([float(b["high"]) for b in sub_bars], dtype=np.float64)
        l = np.array([float(b["low"]) for b in sub_bars], dtype=np.float64)
        c = np.array([float(b["close"]) for b in sub_bars], dtype=np.float64)
        times_c = ts + int(TF_SEC.get(tf, 180))
        ci = {"tick": tk, "pure_1t_price": tk, "pure_2t_price": 2.0 * tk, "d57_price": 1.2 * tk, "d57_on_price": 1.5 * tk}

        sctx = precompute_four_layer_stack_v2_context(o, h, l, c)
        cctx = precompute_ma_cascade_v2_context(o, h, l, c, shared_stack_v2_ctx=sctx, include_ablations=False)
        ox2 = precompute_orbit_exit_v2_context(o, h, l, c, shared_stack_v2_ctx=sctx)
        rtg_ctx = precompute_rail_touch_goodk_context(o, h, l, c)
        d_v2 = scan_ma_cascade_v2_for_side(cctx, sd, formulation="F2_TriGenesis_FluxAndBridge")
        atr_eff = ox2["v1_ctx"]["stre_by_side"][1]["atr_eff"]

        def _gate(j: int) -> bool:
            av = float(atr_eff[j])
            return bool(math.isfinite(av) and av > 0.0 and evaluate_smalltf_cascade_gate_bar(d_v2, j, atr_ticks=av / tk, min_atr_ticks=15.0))

        evs_fs = [e for e in mt_ent.scan_midtrend_fast_s_entries(o, h, l, c, tick=tk, min_stop_ticks=8.0, shared_sfsm_ctx=sctx["sfsm_ctx"]) if e["side"] == sd and i0 <= e["j"] <= i1 and _gate(int(e["j"]))]
        evs_f1 = [e for e in scan_rail_touch_goodk_entries(o, h, l, c, tick=tk, formulation=RTG_F1_RAIL_POCKET, min_stop_ticks=8.0, shared_rtg_ctx=rtg_ctx) if e["side"] == sd and i0 <= e["j"] <= i1 and _gate(int(e["j"]))]
        evs_f2 = [e for e in scan_rail_touch_goodk_entries(o, h, l, c, tick=tk, formulation=RTG_F2_TWOBAR_PAUSE, min_stop_ticks=8.0, shared_rtg_ctx=rtg_ctx) if e["side"] == sd and i0 <= e["j"] <= i1 and _gate(int(e["j"]))]

        def _sim_orx6(cands: List[Dict[str, Any]]) -> Dict[str, Any]:
            if not cands:
                return {"entry_dt": "NONE", "orx6_2t_r": 0.0}
            e0 = cands[0]
            j_e = int(e0["j"])
            sr = simulate_orbit_rail_exit_v2_causal(
                ox2, j_e, len(c) - 1, sd, e0["sl_price"], e0["risk_denom"],
                ci, times_c, policy="ORX6_OrbitHold_PuffV1_Baton", scale_f=e0["scale_f"], scale_m=e0["scale_m"],
            )
            return {"entry_dt": str(dt_s[j_e]), "orx6_2t_r": round(float(sr["net_2t_r"]), 2)}

        def _pick_sf(ssm: str) -> List[Dict[str, Any]]:
            out_e = []
            for sk, cl in (("fast_s", evs_fs), ("rtg_f1", evs_f1), ("rtg_f2", evs_f2)):
                for e in cl:
                    je = int(e["j"])
                    if select_smalltf_stage_source(int(d_v2["cascade_state"][je]), bool(d_v2["is_wave1_ded_armed"][je]), smalltf_stage_mode=ssm) == sk:
                        out_e.append(e)
            out_e.sort(key=lambda d: int(d["j"]))
            return out_e

        fs3_cands = []
        for sk, cl in (("fast_s", evs_fs), ("rtg_f1", evs_f1), ("rtg_f2", evs_f2)):
            for e in cl:
                je = int(e["j"])
                if select_stage_specialized_source(int(d_v2["cascade_state"][je]), bool(d_v2["is_wave1_ded_armed"][je]), stage_spec_mode="fs3_three_gear_fasts_f1_f2") == sk:
                    fs3_cands.append(e)
        fs3_cands.sort(key=lambda d: int(d["j"]))

        rows.append({
            "tag": tag,
            "sym_clean": sym.replace("-", "_").replace(".", "_"),
            "tf": tf,
            "FS3_CoreRef": _sim_orx6(fs3_cands),
            "SF1_FS2": _sim_orx6(_pick_sf("sf1_fs2_w1arm_twobar")),
            "SF2_W1_3Gear": _sim_orx6(_pick_sf("sf2_w1_three_gear_f1bridge")),
            "SF3_PureW1_F1Br": _sim_orx6(_pick_sf("sf3_pure_w1gate_f1bridge")),
            "SF4_PureW1_AllF2": _sim_orx6(_pick_sf("sf4_pure_w1gate_all_f2")),
        })
    return rows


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


def _process_symbol_worker(args: Tuple[str, Dict[str, Dict[str, float]], bool]) -> Dict[str, Any]:
    sym, cost_table, compute_m0 = args
    cost_info = _safe_lookup_cost(cost_table, sym)
    tick = float(cost_info["tick"])

    tf_data: Dict[str, Dict[str, Any]] = {}
    parent_set = set(PARENT_TFS)
    max_loaded_close_ts = 0

    load_tfs = ALL_LOAD_TFS if compute_m0 else TFS_9
    for tf in load_tfs:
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
        if compute_m0 and (tf in parent_set):
            for x in tbk.scan_two_bar_k(bs, sym, mode="TB2_SweepReclaim", require_ma_interact=True, apply_cooldown=False):
                tb_ma_mask[int(x["side"])][int(x["sig_idx"])] = True

        tf_data[tf] = {
            "bars": bs, "n": n, "o": o, "h": h, "l": l, "c": c,
            "times_open": times_open, "times_c": times_c, "times_c_mono": times_c_mono,
            "tb_ma_mask": tb_ma_mask, "d0": d0,
            "design_bars": int(n - d0) if d0 is not None else 0,
            "first_design_open_ts": int(times_open[d0]) if d0 is not None else 0,
        }

    design_bars_small3 = sum(int(tf_data[tf]["design_bars"]) for tf in TFS_SMALL3 if tf in tf_data)
    design_bars_9tf = sum(int(tf_data[tf]["design_bars"]) for tf in TFS_9 if tf in tf_data)
    tf_min_open_ts = {
        tf: int(tf_data[tf]["first_design_open_ts"])
        for tf in TFS_SMALL3
        if tf in tf_data and tf_data[tf]["d0"] is not None
    }

    evo_m0_records: List[Dict[str, Any]] = []
    small_models: Dict[str, List[Dict[str, Any]]] = {k: [] for k in SMALLTF_MODELS_8}
    snr_ablation_records: Dict[str, List[Dict[str, Any]]] = {}
    for g_tag in ("SNR0_NoGate_8t", "SNR15_Stop8t", "SNR15_Stop12t", "SNR15_PlusCS6"):
        for sf_k in ("SF1_FS2_W1Arm_TwoBar", "SF2_W1ThreeGear_F1Bridge", "SF3_PureW1Gate_F1Bridge", "SF4_PureW1Gate_AllF2"):
            snr_ablation_records[f"{sf_k}|{g_tag}"] = []

    core_fs3_records: List[Dict[str, Any]] = []
    swing_p3_fs3_records: List[Dict[str, Any]] = []
    rand_cells: List[Dict[str, Any]] = []

    swing_set = set(TFS_SWING4)
    small3_set = set(TFS_SMALL3)
    small4_snr_set = set(TFS_SMALL4_SNR)

    for tf in TFS_9:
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
        rtg_ctx = precompute_rail_touch_goodk_context(o, h, l, c)
        atr_eff_pos = ox2_ctx["v1_ctx"]["stre_by_side"][1]["atr_eff"]

        evo2_pm2_loc = {1: np.zeros(n_loc, dtype=bool), -1: np.zeros(n_loc, dtype=bool)}
        if compute_m0 and (tf in TFS_8):
            min_j_v2 = max(0, d0_full - 90)
            evo_res = evo2.scan_scurve_evolved_v2(
                o_full, h_full, l_full, c_full, times=times_open_full, mode="full_ab_it", min_j=min_j_v2
            )
            for ev in evo_res["events"]:
                j_l = int(ev["j"]) - off_w
                sdv = int(ev["side"])
                if 0 <= j_l < n_loc:
                    evo2_pm2_loc[sdv][max(0, j_l - 2) : min(n_loc, j_l + 3)] = True
        else:
            evo_res_loc = evo2.scan_scurve_evolved_v2(
                o, h, l, c, times=times_open, mode="full_ab_it", min_j=max(0, d0_loc - 90)
            )
            for ev in evo_res_loc["events"]:
                j_l = int(ev["j"])
                sdv = int(ev["side"])
                if 0 <= j_l < n_loc:
                    evo2_pm2_loc[sdv][max(0, j_l - 2) : min(n_loc, j_l + 3)] = True
            evo_res = {"events": []}

        # 1) Frozen M0_Evo2_V2_Base on TFS_8 (`5m..1d`)
        if compute_m0 and (tf in TFS_8):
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

                if is_tb:
                    base_mode, pol = strat_full_v1.TIER_B_BASE_EXIT_MODE, strat_full_v1.TIER_B_EXIT_POLICY
                else:
                    base_mode, pol = strat_full_v1.GOLD_BASE_EXIT_MODE, strat_full_v1.GOLD_EXIT_POLICY
                scale_parts = [int(x) for x in sk.split("_")]
                sim_routed = stre.simulate_tier_routed_exit_causal(
                    stre_full[sdv], jv, n_full - 1, sdv, sl_v, rk_v, cost_info, times_c_full,
                    base_mode=base_mode if False else base_mode,  # keep explicit kwarg below
                    base_exit_mode=base_mode, policy=pol, scale_f=scale_parts[0], scale_m=scale_parts[1],
                ) if False else stre.simulate_tier_routed_exit_causal(
                    stre_full[sdv], jv, n_full - 1, sdv, sl_v, rk_v, cost_info, times_c_full,
                    base_exit_mode=base_mode, policy=pol, scale_f=scale_parts[0], scale_m=scale_parts[1],
                )
                evo_m0_records.append({
                    "sym": sym, "tf": tf, "j": jv, "side": sdv, "evo_tier": tier_code,
                    "entry_close_ts": int(times_c_full[jv]),
                    "year_bucket": "H2_2026" if int(times_open_full[jv]) >= SPLIT_2026_TS else "H1_2025",
                    "exits": {ROUTED_EK: r227._slim_stre_exit(sim_routed, jv)},
                })

        is_swing_tf = tf in swing_set
        is_small3 = tf in small3_set
        v2_by_sd = {
            sd_k: scan_ma_cascade_v2_for_side(cctx_v2, sd_k, formulation="F2_TriGenesis_FluxAndBridge")
            for sd_k in (1, -1)
        }

        evs_fs_raw = mt_ent.scan_midtrend_fast_s_entries(
            o, h, l, c, tick=tick, min_j=d0_loc, min_stop_ticks=U_GATE2_TICKS,
            max_risk_atr=MAX_RISK_ATR, shared_sfsm_ctx=sctx["sfsm_ctx"],
        )
        evs_f1_raw = scan_rail_touch_goodk_entries(
            o, h, l, c, tick=tick, formulation=RTG_F1_RAIL_POCKET, min_j=d0_loc,
            min_stop_ticks=U_GATE2_TICKS, max_risk_atr=MAX_RISK_ATR, shared_rtg_ctx=rtg_ctx,
        )
        evs_f2_raw = scan_rail_touch_goodk_entries(
            o, h, l, c, tick=tick, formulation=RTG_F2_TWOBAR_PAUSE, min_j=d0_loc,
            min_stop_ticks=U_GATE2_TICKS, max_risk_atr=MAX_RISK_ATR, shared_rtg_ctx=rtg_ctx,
        )

        exit_event_cache: Dict[Tuple[int, int, int, int, int], Tuple[Dict[str, Any], float]] = {}

        def _build_record(ev: Dict[str, Any]) -> Dict[str, Any] | None:
            jl = int(ev["j"])
            sdv = int(ev["side"])
            if not (d0_loc <= jl < n_loc - 1) or bool(evo2_pm2_loc[sdv][jl]):
                return None
            atr_eff_t = float(atr_eff_pos[jl])
            if not (math.isfinite(atr_eff_t) and atr_eff_t > 0.0):
                return None
            atr_t = float(atr_eff_t / tick)
            sl_v = float(ev["sl_price"])
            rk_v = float(ev["risk_denom"])
            stop_t = float(rk_v / tick)
            fp_i, mp_i = int(ev["scale_f"]), int(ev["scale_m"])
            sl_ticks_key = int(round(sl_v / tick))
            ck_ev = (jl, sdv, sl_ticks_key, fp_i, mp_i)

            d_v2 = v2_by_sd[sdv]
            st_j = int(d_v2["cascade_state"][jl])
            w1_j = bool(d_v2["is_wave1_ded_armed"][jl])

            cached_ex = exit_event_cache.get(ck_ev)
            if cached_ex is None:
                raw_ex: Dict[str, Any] = {}
                for pol in RAW_SIM_POLICIES:
                    sim_p = simulate_orbit_rail_exit_v2_causal(
                        ox2_ctx, jl, n_loc - 1, sdv, sl_v, rk_v, cost_info, times_c,
                        policy=pol, scale_f=fp_i, scale_m=mp_i,
                    )
                    slim_p = r227._slim_stre_exit(sim_p, jl)
                    slim_p["net_1t_r"] = float(sim_p["net_1t_r"])
                    raw_ex[pol] = slim_p

                opp_sd = -sdv
                opp_sl = float(c[jl]) + float(sdv) * rk_v
                if opp_sl <= 0.0:
                    opp_sl = max(tick, float(c[jl]) * 0.5)
                    opp_rk = max(tick, abs(float(c[jl]) - opp_sl))
                else:
                    opp_rk = rk_v
                sim_opp = simulate_orbit_rail_exit_v2_causal(
                    ox2_ctx, jl, n_loc - 1, opp_sd, opp_sl, opp_rk, cost_info, times_c,
                    policy="ORX6_OrbitHold_PuffV1_Baton", scale_f=fp_i, scale_m=mp_i,
                )
                cached_ex = (raw_ex, float(sim_opp["net_2t_r"]))
                exit_event_cache[ck_ev] = cached_ex

            raw_ex_map, opp_r = cached_ex
            pol_x2 = "ORX1_Wait3R_SD2_Ref" if st_j == CSV2_3_EARLY_T1_ORBIT_LEAD else "ORX6_OrbitHold_PuffV1_Baton"
            pol_x3 = (
                "ORX1_Wait3R_SD2_Ref"
                if (st_j == CSV2_3_EARLY_T1_ORBIT_LEAD or (st_j == CSV2_5_BRIDGE_60120_T25 and not is_swing_tf))
                else "ORX6_OrbitHold_PuffV1_Baton"
            )
            exits_full = {
                "X0_Uniform_ORX6": raw_ex_map["ORX6_OrbitHold_PuffV1_Baton"],
                "X_StepBE": raw_ex_map["ORX0_StepBE_Base"],
                "X1_Uniform_Wait3R_SD2": raw_ex_map["ORX1_Wait3R_SD2_Ref"],
                "X2_A1a_StateOnly_Routed": raw_ex_map[pol_x2],
                "X3_A1b_StateSwing_Routed": raw_ex_map[pol_x3],
            }
            return {
                "sym": sym,
                "tf": tf,
                "j": jl + off_w,
                "j_loc": jl,
                "side": sdv,
                "casc_state": st_j,
                "w1_ded": w1_j,
                "atr_ticks": atr_t,
                "stop_ticks": stop_t,
                "f_p": fp_i,
                "m_p": mp_i,
                "rk_atr_ratio": float(rk_v / atr_eff_t),
                "opp_orx6_2t_r": opp_r,
                "entry_close_ts": int(times_c[jl]),
                "year_bucket": "H2_2026" if int(times_open[jl]) >= SPLIT_2026_TS else "H1_2025",
                "exits": exits_full,
            }

        # Core `15m..1d` FS3 & Swing `60m..1d` P3_FS3 reference streams (for pool separation & 3-book portfolio)
        if compute_m0 and (tf in TFS_CORE6):
            for src_k, raw_l in (("fast_s", evs_fs_raw), ("rtg_f1", evs_f1_raw), ("rtg_f2", evs_f2_raw)):
                for ev in raw_l:
                    jl, sdv = int(ev["j"]), int(ev["side"])
                    if not (d0_loc <= jl < n_loc - 1) or bool(evo2_pm2_loc[sdv][jl]):
                        continue
                    atr_eff_t = float(atr_eff_pos[jl])
                    if not (math.isfinite(atr_eff_t) and atr_eff_t > 0.0):
                        continue
                    atr_t = float(atr_eff_t / tick)
                    d_sd = v2_by_sd[sdv]
                    st_j = int(d_sd["cascade_state"][jl])
                    w1_j = bool(d_sd["is_wave1_ded_armed"][jl])
                    is_core_p2 = evaluate_cascade_v2_route_bar(
                        d_sd, jl, tf, route_mode="pure_golden_route", enforce_small_tf_snr=True, atr_ticks=atr_t
                    )
                    is_sw_p3 = is_swing_tf and evaluate_cascade_v2_route_bar(
                        d_sd, jl, tf, route_mode="midbridge_t25_t3_cs6", enforce_small_tf_snr=False
                    )
                    if not (is_core_p2 or is_sw_p3):
                        continue
                    act_fs3 = select_stage_specialized_source(st_j, w1_j, stage_spec_mode="fs3_three_gear_fasts_f1_f2")
                    if act_fs3 != src_k:
                        continue
                    rec_c = _build_record(ev)
                    if rec_c is None:
                        continue
                    if is_core_p2:
                        core_fs3_records.append(rec_c)
                    if is_sw_p3 and st_j in (CSV2_5_BRIDGE_60120_T25, CSV2_6_GRAND_120168_T3, CSV2_7_SQUAT_FLOOR_RESUME_CS6):
                        swing_p3_fs3_records.append(rec_c)
            core_fs3_records.sort(key=lambda d: (int(d["entry_close_ts"]), -int(d["side"])))
            swing_p3_fs3_records.sort(key=lambda d: (int(d["entry_close_ts"]), -int(d["side"])))

        # SmallTF `3m, 5m, 10m` full evaluation
        if is_small3:
            fs_any: List[Dict[str, Any]] = []
            f1_any: List[Dict[str, Any]] = []
            f2_any: List[Dict[str, Any]] = []
            for dst_l, raw_l in ((fs_any, evs_fs_raw), (f1_any, evs_f1_raw), (f2_any, evs_f2_raw)):
                for ev in raw_l:
                    jl, sdv = int(ev["j"]), int(ev["side"])
                    if not (d0_loc <= jl < n_loc - 1) or bool(evo2_pm2_loc[sdv][jl]):
                        continue
                    d_sd = v2_by_sd[sdv]
                    # Union of states needed across `SNR0` and `PlusCS6`
                    if not evaluate_smalltf_cascade_gate_bar(d_sd, jl, atr_ticks=999.0, min_atr_ticks=0.0, allow_cs6=True):
                        continue
                    rec_s = _build_record(ev)
                    if rec_s is not None:
                        dst_l.append(rec_s)

            # Standard `SNR15_Stop8t` (`ATR>=15t`, `CS6=False`) streams for all 8 SmallTF models
            def _std_gate(r: Dict[str, Any]) -> bool:
                return float(r["atr_ticks"]) >= 15.0 and int(r["casc_state"]) in (
                    CSV2_3_EARLY_T1_ORBIT_LEAD, CSV2_5_BRIDGE_60120_T25, CSV2_6_GRAND_120168_T3
                )

            fs_std = [r for r in fs_any if _std_gate(r)]
            f1_std = [r for r in f1_any if _std_gate(r)]
            f2_std = [r for r in f2_any if _std_gate(r)]

            small_models["E0_FastS_Base"].extend(fs_std)
            small_models["E2_RTG_F2_TwoBar"].extend(f2_std)

            fs1_std = sorted(
                [r for r in fs_std if int(r["casc_state"]) == CSV2_3_EARLY_T1_ORBIT_LEAD]
                + [r for r in f2_std if int(r["casc_state"]) != CSV2_3_EARLY_T1_ORBIT_LEAD],
                key=lambda d: (int(d["j_loc"]), -int(d["side"])),
            )
            small_models["FS1_T1FastS_MidRTGF2"].extend(fs1_std)

            fs3_std = sorted(
                [r for r in fs_std if int(r["casc_state"]) == CSV2_3_EARLY_T1_ORBIT_LEAD]
                + [r for r in f1_std if int(r["casc_state"]) == CSV2_5_BRIDGE_60120_T25]
                + [r for r in f2_std if int(r["casc_state"]) == CSV2_6_GRAND_120168_T3],
                key=lambda d: (int(d["j_loc"]), -int(d["side"])),
            )
            small_models["FS3_ThreeGear_CoreRef"].extend(fs3_std)

            tf_streams_std: Dict[str, List[Dict[str, Any]]] = {
                "E0_FastS_Base": fs_std,
                "E2_RTG_F2_TwoBar": f2_std,
                "FS1_T1FastS_MidRTGF2": fs1_std,
                "FS3_ThreeGear_CoreRef": fs3_std,
            }
            for m_key, ssm in SF_MODE_MAP.items():
                m_list: List[Dict[str, Any]] = []
                for src_k, src_l in (("fast_s", fs_std), ("rtg_f1", f1_std), ("rtg_f2", f2_std)):
                    for r in src_l:
                        if select_smalltf_stage_source(int(r["casc_state"]), bool(r["w1_ded"]), smalltf_stage_mode=ssm) == src_k:
                            m_list.append(r)
                m_list.sort(key=lambda d: (int(d["j_loc"]), -int(d["side"])))
                small_models[m_key].extend(m_list)
                tf_streams_std[m_key] = m_list

            # Single-variable SNR / StopTicks / CS6 ablations on `SF1..SF4`
            gate_preds = {
                "SNR0_NoGate_8t": lambda r: int(r["casc_state"]) in (CSV2_3_EARLY_T1_ORBIT_LEAD, CSV2_5_BRIDGE_60120_T25, CSV2_6_GRAND_120168_T3),
                "SNR15_Stop8t": _std_gate,
                "SNR15_Stop12t": lambda r: _std_gate(r) and float(r["stop_ticks"]) >= 12.0,
                "SNR15_PlusCS6": lambda r: float(r["atr_ticks"]) >= 15.0 and int(r["casc_state"]) in (
                    CSV2_3_EARLY_T1_ORBIT_LEAD, CSV2_5_BRIDGE_60120_T25, CSV2_6_GRAND_120168_T3, CSV2_7_SQUAT_FLOOR_RESUME_CS6
                ),
            }
            for g_tag, g_fn in gate_preds.items():
                fs_g = [r for r in fs_any if g_fn(r)]
                f1_g = [r for r in f1_any if g_fn(r)]
                f2_g = [r for r in f2_any if g_fn(r)]
                for m_key, ssm in SF_MODE_MAP.items():
                    ml_g: List[Dict[str, Any]] = []
                    for src_k, src_l in (("fast_s", fs_g), ("rtg_f1", f1_g), ("rtg_f2", f2_g)):
                        for r in src_l:
                            if select_smalltf_stage_source(int(r["casc_state"]), bool(r["w1_ded"]), smalltf_stage_mode=ssm) == src_k:
                                ml_g.append(r)
                    ml_g.sort(key=lambda d: (int(d["j_loc"]), -int(d["side"])))
                    snr_ablation_records[f"{m_key}|{g_tag}"].extend(ml_g)

            # 20-Seed `K=1` Unconditional & `SameGate` Random Controls on `3m, 5m, 10m` (`compute_m0` = standard 15 universe)
            if compute_m0:
                lo_j = max(d0_loc, 45)
                hi_j = n_loc - 1
                valid_ae = np.isfinite(atr_eff_pos) & (atr_eff_pos >= tick)
                idx_range = np.arange(n_loc)
                in_rng = (idx_range >= lo_j) & (idx_range < hi_j) & valid_ae
                atr_t_arr = np.where(valid_ae, atr_eff_pos / tick, 0.0)

                pools: Dict[Tuple[str, int], np.ndarray] = {}
                for sd_val in (1, -1):
                    d_c = v2_by_sd[sd_val]
                    pure2_arr = (
                        d_c["is_early_t1_lead"]
                        | d_c["is_t25_bridge_60120"]
                        | d_c["is_t3_grand_120168"]
                    ) & (atr_t_arr >= 15.0)
                    pure_w1_arr = (
                        (d_c["is_early_t1_lead"] & d_c["is_wave1_ded_armed"])
                        | d_c["is_t25_bridge_60120"]
                        | d_c["is_t3_grand_120168"]
                    ) & (atr_t_arr >= 15.0)
                    pools[("Raw", sd_val)] = np.flatnonzero(in_rng)
                    pools[("Pure2", sd_val)] = np.flatnonzero(in_rng & pure2_arr)
                    pools[("PureW1", sd_val)] = np.flatnonzero(in_rng & pure_w1_arr)

                sim_rand_cache: Dict[Tuple[int, int, int, int, str], Tuple[float, int]] = {}

                def _eval_rand_bar(jr_i: int, sd_v: int, rk_k: int, fp_v: int, mp_v: int, x_scheme: str) -> Tuple[float, int]:
                    if x_scheme == "X0_Uniform_ORX6":
                        pol_r = "ORX6_OrbitHold_PuffV1_Baton"
                    else:
                        st_r = int(v2_by_sd[sd_v]["cascade_state"][jr_i])
                        pol_r = (
                            "ORX1_Wait3R_SD2_Ref"
                            if st_r in (CSV2_3_EARLY_T1_ORBIT_LEAD, CSV2_5_BRIDGE_60120_T25)
                            else "ORX6_OrbitHold_PuffV1_Baton"
                        )
                    ck_t = (jr_i, sd_v, rk_k, fp_v, pol_r)
                    cached = sim_rand_cache.get(ck_t)
                    if cached is not None:
                        return cached
                    rk_q = float(rk_k) * tick
                    sl_r = (float(c[jr_i]) - rk_q) if sd_v == 1 else (float(c[jr_i]) + rk_q)
                    if sl_r <= 0.0:
                        sl_r = max(tick, float(c[jr_i]) * 0.5)
                        rk_q = max(tick, abs(float(c[jr_i]) - sl_r))
                    sim_r = simulate_orbit_rail_exit_v2_causal(
                        ox2_ctx, jr_i, n_loc - 1, sd_v, sl_r, rk_q, cost_info, times_c,
                        policy=pol_r, scale_f=fp_v, scale_m=mp_v,
                    )
                    out_t = (float(sim_r["net_2t_r"]), int(sim_r["exit_idx"]))
                    sim_rand_cache[ck_t] = out_t
                    return out_t

                def _sample_k1_nonoverlap_sum(
                    p_arr: np.ndarray, sub_tr: Sequence[Dict[str, Any]], sd_v: int, x_scheme: str, rng_obj: np.random.Generator
                ) -> Tuple[float, int]:
                    if len(p_arr) == 0 or len(sub_tr) == 0:
                        return (0.0, 0)
                    perm = rng_obj.permutation(p_arr)
                    occupied: List[Tuple[int, int]] = []
                    acc_val = 0.0
                    picked = 0
                    k_target = len(sub_tr)
                    for cand_j_raw in perm:
                        if picked >= k_target:
                            break
                        cj = int(cand_j_raw)
                        if any(a <= cj <= b for (a, b) in occupied):
                            continue
                        r_ref = sub_tr[picked]
                        rk_r = max(U_GATE2_TICKS * tick, float(r_ref["rk_atr_ratio"]) * float(atr_eff_pos[cj]))
                        rk_key = int(round(rk_r / tick))
                        val_2t, ex_i = _eval_rand_bar(cj, sd_v, rk_key, int(r_ref["f_p"]), int(r_ref["m_p"]), x_scheme)
                        occupied.append((cj, max(cj, ex_i)))
                        acc_val += val_2t
                        picked += 1
                    if 0 < picked < k_target:
                        acc_val = (acc_val / float(picked)) * float(k_target)
                        picked = k_target
                    return (acc_val, picked)

                for em_rs in SMALLTF_MODELS_8:
                    s_tf = tf_streams_std[em_rs]
                    if not s_tf:
                        continue
                    # Match exact state gate for SF3/SF4 (`PureW1`) vs full `Pure2`
                    gate_pool_key = "PureW1" if em_rs in ("SF3_PureW1Gate_F1Bridge", "SF4_PureW1Gate_AllF2") else "Pure2"
                    for x_sc in ("X0_Uniform_ORX6", "X3_A1b_StateSwing_Routed"):
                        ind_kept = r189._filter_indep_tf_union(s_tf, x_sc, (tf,))
                        if not ind_kept:
                            continue
                        seed_sums_same = np.zeros(N_RAND_SEEDS, dtype=np.float64)
                        seed_sums_uncond = np.zeros(N_RAND_SEEDS, dtype=np.float64)
                        actual_sum = sum(float(r["exits"][x_sc]["net_2t_r"]) for r in ind_kept)
                        used_cnt = 0

                        for sd_val in (1, -1):
                            sub_sd = [r for r in ind_kept if int(r["side"]) == sd_val]
                            if not sub_sd:
                                continue
                            pool_same = pools[(gate_pool_key, sd_val)]
                            pool_raw = pools[("Raw", sd_val)]
                            if len(pool_same) == 0:
                                pool_same = pool_raw
                            if len(pool_raw) == 0:
                                continue
                            used_cnt += len(sub_sd)
                            for s_idx in range(N_RAND_SEEDS):
                                rng_s = np.random.default_rng(_det_seed(f"same|{sym}|{tf}|{em_rs}|{x_sc}|{sd_val}", s_idx))
                                rng_u = np.random.default_rng(_det_seed(f"uncd|{sym}|{tf}|{em_rs}|{x_sc}|{sd_val}", s_idx))
                                v_s, _ = _sample_k1_nonoverlap_sum(pool_same, sub_sd, sd_val, x_sc, rng_s)
                                v_u, _ = _sample_k1_nonoverlap_sum(pool_raw, sub_sd, sd_val, x_sc, rng_u)
                                seed_sums_same[s_idx] += v_s
                                seed_sums_uncond[s_idx] += v_u

                        if used_cnt > 0:
                            rand_cells.append({
                                "model": em_rs,
                                "ek": x_sc,
                                "sym": sym,
                                "tf": tf,
                                "cnt": int(used_cnt),
                                "actual_sum_2t": round(float(actual_sum), 4),
                                "seed_sums_2t": [float(x) for x in seed_sums_same],
                                "uncond_seed_sums_2t": [float(x) for x in seed_sums_uncond],
                            })

    return {
        "sym": sym,
        "max_loaded_close_ts": int(max_loaded_close_ts),
        "design_bars_small3": int(design_bars_small3),
        "design_bars_9tf": int(design_bars_9tf),
        "tf_min_open_ts": tf_min_open_ts,
        "evo_m0_records": evo_m0_records,
        "small_models": small_models,
        "snr_ablation_records": snr_ablation_records,
        "core_fs3_records": core_fs3_records,
        "swing_p3_fs3_records": swing_p3_fs3_records,
        "rand_cells": rand_cells,
    }


def _summarize_trade_list(trades: Sequence[Dict[str, Any]], *, ek: str) -> Dict[str, Any]:
    n = len(trades)
    if n == 0:
        return {
            "n": 0, "wr_2t_pct": 0.0, "avg_2t_r": 0.0, "sum_1t_r": 0.0, "sum_2t_r": 0.0, "sum_d57_r": 0.0,
            "h1_2t_r": 0.0, "h2_2t_r": 0.0, "pf_2t": 0.0, "max_dd_2t_r": 0.0,
            "big_trend_ge5r_2t": 0.0, "band_0_5r_2t": 0.0, "chop_loss_le0r_2t": 0.0, "opp_orx6_sum_2t_r": 0.0,
        }
    ordered = sorted(trades, key=lambda t: (int(t["exits"][ek]["exit_close_ts"]), int(t["entry_close_ts"])))
    v1 = [float(t["exits"][ek].get("net_1t_r", t["exits"][ek]["net_2t_r"])) for t in ordered]
    v2 = [float(t["exits"][ek]["net_2t_r"]) for t in ordered]
    vd = [float(t["exits"][ek]["net_d57_r"]) for t in ordered]
    opp = [float(t.get("opp_orx6_2t_r", 0.0)) for t in ordered]
    cum = pk = mdd = 0.0
    for x in v2:
        cum += x
        pk = max(pk, cum)
        mdd = max(mdd, pk - cum)
    sum_2 = sum(v2)
    w2 = sum(x for x in v2 if x > 0.0)
    l2 = sum(abs(x) for x in v2 if x < 0.0)
    h1 = sum(float(t["exits"][ek]["net_2t_r"]) for t in ordered if t["year_bucket"] == "H1_2025")
    h2 = sum(float(t["exits"][ek]["net_2t_r"]) for t in ordered if t["year_bucket"] == "H2_2026")
    return {
        "n": int(n),
        "wr_2t_pct": round(100.0 * sum(1 for x in v2 if x > 0.0) / n, 2),
        "avg_2t_r": round(sum_2 / n, 4),
        "sum_1t_r": round(sum(v1), 2),
        "sum_2t_r": round(sum_2, 2),
        "sum_d57_r": round(sum(vd), 2),
        "h1_2t_r": round(h1, 2),
        "h2_2t_r": round(h2, 2),
        "pf_2t": round(w2 / max(l2, 1e-6), 2),
        "max_dd_2t_r": round(mdd, 2),
        "big_trend_ge5r_2t": round(sum(x for x in v2 if x >= 5.0), 2),
        "band_0_5r_2t": round(sum(x for x in v2 if 0.0 < x < 5.0), 2),
        "chop_loss_le0r_2t": round(sum(x for x in v2 if x <= 0.0), 2),
        "opp_orx6_sum_2t_r": round(sum(opp), 2),
    }


def _aggregate_random_baseline(
    all_rand_cells: Sequence[Dict[str, Any]],
    m_rs: str,
    ek: str,
    tfs: Sequence[str],
) -> Dict[str, Any]:
    tf_set = set(tfs)
    cells = [c for c in all_rand_cells if c["model"] == m_rs and c["ek"] == ek and c["tf"] in tf_set]
    if not cells:
        return {
            "rand_n": 0, "rand_avg_2t_r": 0.0, "rand_sum_2t_r": 0.0,
            "delta_rand_avg_2t_r": 0.0, "delta_rand_sum_2t_r": 0.0, "beat_seeds": 0,
            "uncond_rand_avg_2t_r": 0.0, "delta_uncond_avg_2t_r": 0.0, "uncond_beat_seeds": 0,
            "active_sym_tf_cells": 0, "pos_delta_sym_tf_cells": 0,
        }
    tot_cnt = sum(int(c["cnt"]) for c in cells)
    tot_act = sum(float(c["actual_sum_2t"]) for c in cells)
    seed_sums = np.zeros(N_RAND_SEEDS, dtype=np.float64)
    uncond_sums = np.zeros(N_RAND_SEEDS, dtype=np.float64)
    pos_cells = 0
    for c in cells:
        arr = np.array(c["seed_sums_2t"], dtype=np.float64)
        u_arr = np.array(c["uncond_seed_sums_2t"], dtype=np.float64)
        seed_sums += arr
        uncond_sums += u_arr
        if float(c["actual_sum_2t"]) > float(np.mean(arr)):
            pos_cells += 1
    mean_sum = float(np.mean(seed_sums))
    u_mean_sum = float(np.mean(uncond_sums))
    act_avg = tot_act / max(tot_cnt, 1)
    rand_avg = mean_sum / max(tot_cnt, 1)
    u_rand_avg = u_mean_sum / max(tot_cnt, 1)
    return {
        "rand_n": int(tot_cnt),
        "rand_avg_2t_r": round(rand_avg, 4),
        "rand_sum_2t_r": round(mean_sum, 2),
        "delta_rand_avg_2t_r": round(act_avg - rand_avg, 4),
        "delta_rand_sum_2t_r": round(tot_act - mean_sum, 2),
        "beat_seeds": int(np.sum(tot_act > seed_sums)),
        "uncond_rand_avg_2t_r": round(u_rand_avg, 4),
        "delta_uncond_avg_2t_r": round(act_avg - u_rand_avg, 4),
        "uncond_beat_seeds": int(np.sum(tot_act > uncond_sums)),
        "active_sym_tf_cells": int(len(cells)),
        "pos_delta_sym_tf_cells": int(pos_cells),
    }


def _accepted_sleeve_events(
    books: Sequence[Tuple[str, Sequence[Dict[str, Any]], str, float, int]],
    cap: int,
    sleeve_tag: str,
) -> List[Dict[str, Any]]:
    cand_all = []
    for bname, trs, ek_b, w_b, prio in books:
        for tr in trs:
            ex = tr["exits"][ek_b]
            cand_all.append((int(tr["entry_close_ts"]), prio, str(tr["sym"]), str(tr["tf"]), tr, ek_b, float(w_b), bname, ex))
    cand_all.sort(key=lambda x: (x[0], x[1], x[2], x[3]))
    active: List[Tuple[int, int | None]] = []
    accepted = []
    for ent_ts, _, _, _, tr, ek_b, w_b, bname, ex in cand_all:
        active = [(x_ts, be_ts) for (x_ts, be_ts) in active if x_ts > ent_ts]
        unfree = sum(1 for (x_ts, be_ts) in active if (be_ts is None or be_ts > ent_ts))
        if unfree >= cap:
            continue
        be_ts = int(ex["breakeven_close_ts"]) if ex.get("breakeven_close_ts") is not None else None
        active.append((int(ex["exit_close_ts"]), be_ts))
        accepted.append({
            "sleeve": sleeve_tag,
            "exit_close_ts": int(ex["exit_close_ts"]),
            "entry_close_ts": ent_ts,
            "year_bucket": str(tr["year_bucket"]),
            "raw_2t_r": float(ex["net_2t_r"]),
            "raw_d57_r": float(ex["net_d57_r"]),
            "w_2t_r": float(w_b) * float(ex["net_2t_r"]),
            "w_d57_r": float(w_b) * float(ex["net_d57_r"]),
        })
    return accepted


def _eval_merged_multi_sleeves(
    sleeves: Sequence[Tuple[str, Sequence[Dict[str, Any]], float]],
    max_unfree_r: float,
) -> Dict[str, Any]:
    """Evaluate merged multi-sleeve account (`100万`, `0.5%/R`) with exact per-sleeve DD attribution."""
    merged: List[Dict[str, Any]] = []
    for s_tag, evs, w_mul in sleeves:
        for e in evs:
            merged.append({
                "sleeve": s_tag,
                "exit_close_ts": int(e["exit_close_ts"]),
                "entry_close_ts": int(e["entry_close_ts"]),
                "year_bucket": str(e["year_bucket"]),
                "w_2t_r": float(w_mul) * float(e["raw_2t_r"]),
                "w_d57_r": float(w_mul) * float(e["raw_d57_r"]),
            })
    merged.sort(key=lambda d: (d["exit_close_ts"], d["entry_close_ts"]))

    risk_pct = float(r189.RISK_PCT_PER_TRADE) * 100.0
    cum_r = pk_r = mdd_r = 0.0
    cum_by: Dict[str, float] = {s_tag: 0.0 for s_tag, _, _ in sleeves}
    pk_by: Dict[str, float] = {s_tag: 0.0 for s_tag, _, _ in sleeves}
    dd_contrib_by: Dict[str, float] = {s_tag: 0.0 for s_tag, _, _ in sleeves}
    w_sum = l_sum = 0.0

    for ev in merged:
        w2 = float(ev["w_2t_r"])
        cum_r += w2
        cum_by[ev["sleeve"]] = cum_by.get(ev["sleeve"], 0.0) + w2
        if w2 > 0.0:
            w_sum += w2
        elif w2 < 0.0:
            l_sum += abs(w2)
        if cum_r >= pk_r:
            pk_r = cum_r
            for k_s in cum_by:
                pk_by[k_s] = cum_by[k_s]
        dd_cur = pk_r - cum_r
        if dd_cur > mdd_r:
            mdd_r = dd_cur
            for k_s in cum_by:
                dd_contrib_by[k_s] = pk_by[k_s] - cum_by[k_s]

    net_2t = sum(x["w_2t_r"] for x in merged)
    net_d57 = sum(x["w_d57_r"] for x in merged)
    h1_2t = sum(x["w_2t_r"] for x in merged if x["year_bucket"] == "H1_2025")
    h2_2t = sum(x["w_2t_r"] for x in merged if x["year_bucket"] == "H2_2026")
    dd_pct = mdd_r * risk_pct
    span_yrs = max(0.05, float(CUTOFF_TS - DESIGN_START_TS) / (365.25 * 86400.0))
    ann_pct = (net_2t * risk_pct) / span_yrs
    eq15 = ann_pct * (15.0 / dd_pct) if dd_pct > 0.1 else ann_pct

    return {
        "max_total_unfree_r": round(float(max_unfree_r), 2),
        "total_n": len(merged),
        "net_2t_r": round(net_2t, 2),
        "net_d57_r": round(net_d57, 2),
        "h1_2t_r": round(h1_2t, 2),
        "h2_2t_r": round(h2_2t, 2),
        "pf_2t": round(w_sum / max(l_sum, 1e-6), 2),
        "max_dd_2t_pct": round(dd_pct, 2),
        "dd_leg_pct": {k: round(v * risk_pct, 2) for k, v in dd_contrib_by.items()},
        "eq15_2t_pct": round(eq15, 2),
    }


def _compute_all_tables(
    evo_m0_records: Sequence[Dict[str, Any]],
    small_models: Dict[str, List[Dict[str, Any]]],
    snr_ablation_records: Dict[str, List[Dict[str, Any]]],
    core_fs3_records: Sequence[Dict[str, Any]],
    swing_p3_fs3_records: Sequence[Dict[str, Any]],
    rand_cells: Sequence[Dict[str, Any]],
    prec_small_models: Dict[str, List[Dict[str, Any]]],
) -> Dict[str, Any]:
    # 0) Exact Frozen Benchmarks (`M0`, `Core FS3×X2`, `Swing P3_FS3×X0`, `M0 + P3_FS3 0.35R`)
    sh_gold_m0 = r189._k1_filter_shared_cross_tf([r for r in evo_m0_records if _is_gold_rec(r)], ROUTED_EK)
    sh_tb_m0 = r189._k1_filter_shared_cross_tf([r for r in evo_m0_records if not _is_gold_rec(r)], ROUTED_EK)
    m0_cap8 = r227._simulate_account_portfolio(
        [("Gold", sh_gold_m0, ROUTED_EK, 1.0, 0), ("TierB", sh_tb_m0, ROUTED_EK, 0.5, 1)],
        cap_freebe=PORTFOLIO_CAP_FREEBE,
    )
    m0_indep = _summarize_trade_list(
        r189._filter_indep_tf_union(evo_m0_records, ROUTED_EK, TFS_8), ek=ROUTED_EK
    )
    assert abs(float(m0_indep["sum_2t_r"]) - 708.97) < 1e-6 and int(m0_indep["n"]) == 2234
    assert abs(float(m0_cap8["net_2t_r"]) - 361.34) < 1e-6

    sh_core_fs3 = r189._k1_filter_shared_cross_tf(core_fs3_records, "X2_A1a_StateOnly_Routed")
    core_fs3_cap8 = r227._simulate_account_portfolio(
        [("CoreFS3", sh_core_fs3, "X2_A1a_StateOnly_Routed", 1.0, 0)], cap_freebe=PORTFOLIO_CAP_FREEBE
    )
    assert abs(float(core_fs3_cap8["net_2t_r"]) - 288.53) < 1e-6

    sh_sw_p3 = r189._k1_filter_shared_cross_tf(swing_p3_fs3_records, "X0_Uniform_ORX6")
    sw_p3_cap8 = r227._simulate_account_portfolio(
        [("SwingP3", sh_sw_p3, "X0_Uniform_ORX6", 1.0, 0)], cap_freebe=PORTFOLIO_CAP_FREEBE
    )
    assert abs(float(sw_p3_cap8["net_2t_r"]) - 257.71) < 1e-6

    # Note: `acc_m0` raw_2t_r already incorporates `1.0` for Gold and `0.5` for TierB via `w_2t_r`!
    acc_m0_raw = _accepted_sleeve_events(
        [("Gold", sh_gold_m0, ROUTED_EK, 1.0, 0), ("TierB", sh_tb_m0, ROUTED_EK, 0.5, 1)],
        PORTFOLIO_CAP_FREEBE,
        "M0",
    )
    acc_m0_unit = [
        dict(e, raw_2t_r=float(e["w_2t_r"]), raw_d57_r=float(e["w_d57_r"]))
        for e in acc_m0_raw
    ]
    acc_p3_cap3 = _accepted_sleeve_events([("SwingP3", sh_sw_p3, "X0_Uniform_ORX6", 1.0, 0)], 3, "P3")
    m0_plus_p3_035 = _eval_merged_multi_sleeves(
        [("M0", acc_m0_unit, 1.0), ("P3", acc_p3_cap3, 0.35)], max_unfree_r=8.0 + 3 * 0.35
    )
    assert abs(float(m0_plus_p3_035["net_2t_r"]) - 417.45) < 1e-6

    # 1) Full `8 Models × 5 Exits` Matrix on `SmallTF_3m_10m` (`Cap=6` & `Cap=8` & `IndepTF`)
    factorial_small3: Dict[str, Any] = {}
    for em in SMALLTF_MODELS_8:
        sub_em = small_models[em]
        factorial_small3[em] = {}
        for xs in EXIT_SCHEMES_5:
            ind_kept = r189._filter_indep_tf_union(sub_em, xs, TFS_SMALL3)
            sh_kept = r189._k1_filter_shared_cross_tf(sub_em, xs)
            ind_s = _summarize_trade_list(ind_kept, ek=xs)
            cap6_s = r227._simulate_account_portfolio(
                [("SmallTF", sh_kept, xs, 1.0, 0)], cap_freebe=SMALLTF_STANDALONE_CAP
            )
            cap8_s = r227._simulate_account_portfolio(
                [("SmallTF", sh_kept, xs, 1.0, 0)], cap_freebe=PORTFOLIO_CAP_FREEBE
            )
            factorial_small3[em][xs] = {
                "indep_tf": ind_s,
                "standalone_cap6": cap6_s,
                "standalone_cap8": cap8_s,
            }

    fs3_x0_cap6 = float(factorial_small3["FS3_ThreeGear_CoreRef"]["X0_Uniform_ORX6"]["standalone_cap6"]["net_2t_r"])
    e0_x0_cap6 = float(factorial_small3["E0_FastS_Base"]["X0_Uniform_ORX6"]["standalone_cap6"]["net_2t_r"])
    for em in SMALLTF_MODELS_8:
        x1_cap6 = float(factorial_small3[em]["X1_Uniform_Wait3R_SD2"]["standalone_cap6"]["net_2t_r"])
        x3_cap6 = float(factorial_small3[em]["X3_A1b_StateSwing_Routed"]["standalone_cap6"]["net_2t_r"])
        for xs in EXIT_SCHEMES_5:
            c6 = factorial_small3[em][xs]["standalone_cap6"]
            c6["delta_vs_fs3_x0_2t_r"] = round(float(c6["net_2t_r"]) - fs3_x0_cap6, 2)
            c6["delta_vs_e0_x0_2t_r"] = round(float(c6["net_2t_r"]) - e0_x0_cap6, 2)
            c6["delta_exit_vs_x1_2t_r"] = round(float(c6["net_2t_r"]) - x1_cap6, 2)
            c6["delta_exit_vs_x3_2t_r"] = round(float(c6["net_2t_r"]) - x3_cap6, 2)

    # 2) Per-Timeframe (`3m`, `5m`, `10m`) Separate Breakdown under `X0_Uniform_ORX6` AND `X3_A1b`
    per_tf_small: Dict[str, Any] = {"X0_Uniform_ORX6": {}, "X3_A1b_StateSwing_Routed": {}}
    for xs_tf in ("X0_Uniform_ORX6", "X3_A1b_StateSwing_Routed"):
        for tf in TFS_SMALL3:
            per_tf_small[xs_tf][tf] = {}
            for em in SMALLTF_MODELS_8:
                sub_tf = [r for r in small_models[em] if r["tf"] == tf]
                ind_tf = r189._filter_indep_tf_union(sub_tf, xs_tf, (tf,))
                per_tf_small[xs_tf][tf][em] = _summarize_trade_list(ind_tf, ek=xs_tf)

    # 3) Axis `G_SNR` Single-Variable Friction / StopTicks / CS6 Ablations (`SF1..SF4` under `X0_Uniform_ORX6`)
    snr_table: Dict[str, Any] = {}
    for k_ab, recs_ab in snr_ablation_records.items():
        ind_ab = _summarize_trade_list(r189._filter_indep_tf_union(recs_ab, "X0_Uniform_ORX6", TFS_SMALL3), ek="X0_Uniform_ORX6")
        sh_ab = r189._k1_filter_shared_cross_tf(recs_ab, "X0_Uniform_ORX6")
        cap6_ab = r227._simulate_account_portfolio([("SmallTF", sh_ab, "X0_Uniform_ORX6", 1.0, 0)], cap_freebe=SMALLTF_STANDALONE_CAP)
        tf_split = {}
        for tf in TFS_SMALL3:
            ind_t = r189._filter_indep_tf_union([r for r in recs_ab if r["tf"] == tf], "X0_Uniform_ORX6", (tf,))
            tf_split[tf] = round(float(_summarize_trade_list(ind_t, ek="X0_Uniform_ORX6")["sum_2t_r"]), 2)
        snr_table[k_ab] = {"indep": ind_ab, "cap6": cap6_ab, "per_tf_2t": tf_split}

    # 4) `20`-Seed `K=1` Unconditional & `SameGate` Random Controls (`SmallTF_3m_10m` + individual `3m, 5m, 10m`)
    rand_small: Dict[str, Any] = {"SmallTF_3m_10m": {}, "3m": {}, "5m": {}, "10m": {}}
    for em_rs in SMALLTF_MODELS_8:
        rand_small["SmallTF_3m_10m"][em_rs] = {
            "X0_Uniform_ORX6": _aggregate_random_baseline(rand_cells, em_rs, "X0_Uniform_ORX6", TFS_SMALL3),
            "X3_A1b_StateSwing_Routed": _aggregate_random_baseline(rand_cells, em_rs, "X3_A1b_StateSwing_Routed", TFS_SMALL3),
        }
        for tf_i in TFS_SMALL3:
            rand_small[tf_i][em_rs] = _aggregate_random_baseline(rand_cells, em_rs, "X0_Uniform_ORX6", (tf_i,))

    # 5) Physical Pool Separation Proof (`Core_15m_1d FS3×X2` vs Shared Pool vs Separated Sub-Ledger)
    pool_sep_table: Dict[str, Any] = {
        "Core_FS3_Alone_Cap8": {
            "total_n": int(core_fs3_cap8["n"]),
            "net_2t_r": float(core_fs3_cap8["net_2t_r"]),
            "max_dd_2t_pct": float(core_fs3_cap8["max_dd_2t_pct"]),
            "eq15_2t_pct": float(core_fs3_cap8["eq15_2t_pct"]),
        }
    }
    acc_core_fs3 = _accepted_sleeve_events([("CoreFS3", sh_core_fs3, "X2_A1a_StateOnly_Routed", 1.0, 0)], PORTFOLIO_CAP_FREEBE, "Core")
    for sf_k in ("SF1_FS2_W1Arm_TwoBar", "SF2_W1ThreeGear_F1Bridge", "SF3_PureW1Gate_F1Bridge", "SF4_PureW1Gate_AllF2"):
        # Shared K=1 & Shared Cap=8 mixing Core (X2) + SmallTF (X0)
        mixed_recs = []
        for r in core_fs3_records:
            mixed_recs.append(dict(r, exits={"MixedRouted": r["exits"]["X2_A1a_StateOnly_Routed"]}))
        for r in small_models[sf_k]:
            mixed_recs.append(dict(r, exits={"MixedRouted": r["exits"]["X0_Uniform_ORX6"]}))
        sh_mixed = r189._k1_filter_shared_cross_tf(mixed_recs, "MixedRouted")
        cap8_mixed = r227._simulate_account_portfolio([("Mixed", sh_mixed, "MixedRouted", 1.0, 0)], cap_freebe=PORTFOLIO_CAP_FREEBE)
        pool_sep_table[f"SharedCap8_Mixed|{sf_k}"] = {
            "total_n": int(cap8_mixed["n"]),
            "net_2t_r": float(cap8_mixed["net_2t_r"]),
            "max_dd_2t_pct": float(cap8_mixed["max_dd_2t_pct"]),
            "eq15_2t_pct": float(cap8_mixed["eq15_2t_pct"]),
        }
        sh_sm = r189._k1_filter_shared_cross_tf(small_models[sf_k], "X0_Uniform_ORX6")
        acc_sm_c3 = _accepted_sleeve_events([("Small", sh_sm, "X0_Uniform_ORX6", 1.0, 0)], 3, "Small")
        sep_050 = _eval_merged_multi_sleeves([("Core", acc_core_fs3, 1.0), ("Small", acc_sm_c3, 0.50)], max_unfree_r=9.5)
        pool_sep_table[f"PhysicalSep_Cap8_Plus_Cap3_050R|{sf_k}"] = sep_050

    # 6) `100万` Account Sub-Ledger Grid (`M0 Cap8` + `SmallTF`, and `M0 Cap8 + Swing P3_FS3 Cap3@0.35R + SmallTF`)
    b_m0_net = float(m0_cap8["net_2t_r"])
    b_m0_h1 = float(m0_cap8["h1_2t_r"])
    b_m0_h2 = float(m0_cap8["h2_2t_r"])
    b_mp3_net = float(m0_plus_p3_035["net_2t_r"])
    b_mp3_h1 = float(m0_plus_p3_035["h1_2t_r"])
    b_mp3_h2 = float(m0_plus_p3_035["h2_2t_r"])

    account_subledger_grid: Dict[str, Any] = {}
    cand_sub_specs: List[Tuple[str, List[Dict[str, Any]]]] = []
    for sf_k in ("SF1_FS2_W1Arm_TwoBar", "SF2_W1ThreeGear_F1Bridge", "SF3_PureW1Gate_F1Bridge", "SF4_PureW1Gate_AllF2", "E2_RTG_F2_TwoBar"):
        cand_sub_specs.append((f"3m_10m|{sf_k}", small_models[sf_k]))
    # Also evaluate `3m_Only` uncovered-TF sub-ledger (`M0` & `Core` have zero `3m` exposure)
    for sf_k in ("SF1_FS2_W1Arm_TwoBar", "SF2_W1ThreeGear_F1Bridge", "SF3_PureW1Gate_F1Bridge"):
        cand_sub_specs.append((f"3m_Only|{sf_k}", [r for r in small_models[sf_k] if r["tf"] == "3m"]))
        cand_sub_specs.append((f"3m_10m_Stop12t|{sf_k}", snr_ablation_records[f"{sf_k}|SNR15_Stop12t"]))

    for sub_lbl, recs_sub in cand_sub_specs:
        sh_sub = r189._k1_filter_shared_cross_tf(recs_sub, "X0_Uniform_ORX6")
        for cap_sm in SMALL_CAPS_2:
            acc_sm = _accepted_sleeve_events([("Small", sh_sub, "X0_Uniform_ORX6", 1.0, 0)], cap_sm, "SM")
            for w_sm in SMALL_WEIGHTS_4:
                w_s = f"{w_sm:.2f}R"
                # (a) M0 + SmallTF
                d2 = _eval_merged_multi_sleeves(
                    [("M0", acc_m0_unit, 1.0), ("SM", acc_sm, w_sm)],
                    max_unfree_r=8.0 + cap_sm * w_sm,
                )
                d2["sm_accepted_n"] = len(acc_sm)
                d2["delta_vs_base_2t_r"] = round(float(d2["net_2t_r"]) - b_m0_net, 2)
                d2["delta_h1_vs_base_2t_r"] = round(float(d2["h1_2t_r"]) - b_m0_h1, 2)
                d2["delta_h2_vs_base_2t_r"] = round(float(d2["h2_2t_r"]) - b_m0_h2, 2)
                account_subledger_grid[f"M0_Plus_SM|{sub_lbl}|Cap{cap_sm}|{w_s}"] = d2

                # (b) Three-Book (`M0 Cap8` + `Swing P3_FS3 Cap3@0.35R` + `SmallTF`)
                if w_sm in (0.20, 0.25, 0.30):
                    d3 = _eval_merged_multi_sleeves(
                        [("M0", acc_m0_unit, 1.0), ("P3", acc_p3_cap3, 0.35), ("SM", acc_sm, w_sm)],
                        max_unfree_r=8.0 + 3 * 0.35 + cap_sm * w_sm,
                    )
                    d3["sm_accepted_n"] = len(acc_sm)
                    d3["delta_vs_base_2t_r"] = round(float(d3["net_2t_r"]) - b_mp3_net, 2)
                    d3["delta_h1_vs_base_2t_r"] = round(float(d3["h1_2t_r"]) - b_mp3_h1, 2)
                    d3["delta_h2_vs_base_2t_r"] = round(float(d3["h2_2t_r"]) - b_mp3_h2, 2)
                    account_subledger_grid[f"ThreeBook_M0_P3_SM|{sub_lbl}|Cap{cap_sm}|{w_s}"] = d3

    # 7) Separate `D-79` `AU+AG` Shared `K=1` on `SmallTF_3m_10m`
    precious_small: Dict[str, Any] = {}
    for em_p in SMALLTF_MODELS_8:
        sub_p = [dict(t, sym="AU_AG_SHARED_D79") for t in prec_small_models[em_p]]
        for xs_p in ("X0_Uniform_ORX6", "X3_A1b_StateSwing_Routed"):
            sh_p = r189._k1_filter_shared_cross_tf(sub_p, xs_p)
            precious_small[f"{em_p}|{xs_p}"] = _summarize_trade_list(sh_p, ek=xs_p)

    return {
        "benchmarks": {
            "m0_indep": m0_indep,
            "m0_cap8": m0_cap8,
            "core_fs3_cap8": core_fs3_cap8,
            "swing_p3_fs3_cap8": sw_p3_cap8,
            "m0_plus_p3_035": m0_plus_p3_035,
        },
        "factorial_small3": factorial_small3,
        "per_tf_small": per_tf_small,
        "snr_ablation": snr_table,
        "random_20seed_small": rand_small,
        "pool_separation": pool_sep_table,
        "account_subledger_grid": account_subledger_grid,
        "precious_d79_small": precious_small,
    }


def _evaluate_verdicts(tables: Dict[str, Any]) -> Dict[str, Any]:
    fac = tables["factorial_small3"]
    ptf = tables["per_tf_small"]["X0_Uniform_ORX6"]
    sep = tables["pool_separation"]
    agrid = tables["account_subledger_grid"]
    m0_eq15 = float(tables["benchmarks"]["m0_cap8"]["eq15_2t_pct"])
    mp3_eq15 = float(tables["benchmarks"]["m0_plus_p3_035"]["eq15_2t_pct"])
    core_alone_eq15 = float(sep["Core_FS3_Alone_Cap8"]["eq15_2t_pct"])

    fs3_c6 = fac["FS3_ThreeGear_CoreRef"]["X0_Uniform_ORX6"]["standalone_cap6"]
    e0_c6 = fac["E0_FastS_Base"]["X0_Uniform_ORX6"]["standalone_cap6"]

    # H_SM1: >=1 SF1..SF4 under X0 beats FS3_CoreRef & E0_FastS on Cap6 Net R & Eq15%, N>=300, H1>0, H2>0, and 3m>0 & 5m>0 & 10m>0
    sm1_winners: List[str] = []
    for sf_k in ("SF1_FS2_W1Arm_TwoBar", "SF2_W1ThreeGear_F1Bridge", "SF3_PureW1Gate_F1Bridge", "SF4_PureW1Gate_AllF2"):
        c6 = fac[sf_k]["X0_Uniform_ORX6"]["standalone_cap6"]
        ind = fac[sf_k]["X0_Uniform_ORX6"]["indep_tf"]
        all_3_pos = all(float(ptf[tf_i][sf_k]["sum_2t_r"]) > 0.0 for tf_i in TFS_SMALL3)
        if (
            all_3_pos
            and int(ind["n"]) >= 300
            and float(ind["h1_2t_r"]) > 0.0
            and float(ind["h2_2t_r"]) > 0.0
            and float(c6["net_2t_r"]) > max(float(fs3_c6["net_2t_r"]), float(e0_c6["net_2t_r"]))
            and float(c6["eq15_2t_pct"]) > max(float(fs3_c6["eq15_2t_pct"]), float(e0_c6["eq15_2t_pct"]))
        ):
            sm1_winners.append(sf_k)

    # H_SM2: Across ALL 4 SF1..SF4 models on SmallTF_3m_10m, X0_Uniform_ORX6 beats BOTH X1_Wait3R and X3_A1b on Cap6 Net R and lower MaxDD%
    sm2_pass_models: List[str] = []
    for sf_k in ("SF1_FS2_W1Arm_TwoBar", "SF2_W1ThreeGear_F1Bridge", "SF3_PureW1Gate_F1Bridge", "SF4_PureW1Gate_AllF2"):
        cx0 = fac[sf_k]["X0_Uniform_ORX6"]["standalone_cap6"]
        cx1 = fac[sf_k]["X1_Uniform_Wait3R_SD2"]["standalone_cap6"]
        cx3 = fac[sf_k]["X3_A1b_StateSwing_Routed"]["standalone_cap6"]
        if (
            float(cx0["net_2t_r"]) > max(float(cx1["net_2t_r"]), float(cx3["net_2t_r"]))
            and float(cx0["max_dd_2t_pct"]) < min(float(cx1["max_dd_2t_pct"]), float(cx3["max_dd_2t_pct"]))
        ):
            sm2_pass_models.append(sf_k)

    # H_SM3: Physical pool separation beats shared Cap8 mixing on Eq15% AND shared Cap8 mixing degrades Core FS3 Eq15%
    sm3_pass_count = 0
    for sf_k in ("SF1_FS2_W1Arm_TwoBar", "SF2_W1ThreeGear_F1Bridge", "SF3_PureW1Gate_F1Bridge", "SF4_PureW1Gate_AllF2"):
        mix_eq = float(sep[f"SharedCap8_Mixed|{sf_k}"]["eq15_2t_pct"])
        sep_eq = float(sep[f"PhysicalSep_Cap8_Plus_Cap3_050R|{sf_k}"]["eq15_2t_pct"])
        if mix_eq < core_alone_eq15 and sep_eq > mix_eq:
            sm3_pass_count += 1

    # H_SM4: Account sub-ledger (`w_sm in {0.20, 0.25, 0.30}`) adds >= +20.0R, ΔH1>0, ΔH2>0, MaxDD<=18.50%, and Eq15% > base
    sm4_m0_pass: List[str] = []
    sm4_3book_pass: List[str] = []
    for k_g, d_g in agrid.items():
        if k_g.endswith("|0.35R"):
            continue
        if (
            float(d_g["delta_vs_base_2t_r"]) >= 20.0
            and float(d_g["delta_h1_vs_base_2t_r"]) > 0.0
            and float(d_g["delta_h2_vs_base_2t_r"]) > 0.0
            and float(d_g["max_dd_2t_pct"]) <= 18.50
        ):
            if k_g.startswith("M0_Plus_SM|") and float(d_g["eq15_2t_pct"]) > m0_eq15:
                sm4_m0_pass.append(k_g)
            elif k_g.startswith("ThreeBook_M0_P3_SM|") and float(d_g["eq15_2t_pct"]) > mp3_eq15:
                sm4_3book_pass.append(k_g)

    return {
        "H_SM1_W1Empower_And_All3TF_Positive": "PASS" if len(sm1_winners) > 0 else "FAIL",
        "H_SM1_winners": sm1_winners,
        "H_SM2_Exit_ORX6_Dominates_Wait3R_On_SmallTF": "PASS" if len(sm2_pass_models) == 4 else "FAIL",
        "H_SM2_pass_models": sm2_pass_models,
        "H_SM3_PoolSeparation_Beats_SharedCoreCap8": "PASS" if sm3_pass_count == 4 else "FAIL",
        "H_SM3_pass_count": sm3_pass_count,
        "H_SM4_Account_SubLedger_Increment_1850DD": "PASS" if (len(sm4_m0_pass) > 0 and len(sm4_3book_pass) > 0) else "FAIL",
        "H_SM4_m0_pass_keys": sm4_m0_pass,
        "H_SM4_3book_pass_keys": sm4_3book_pass,
    }


def _render_report(res: Dict[str, Any]) -> str:
    p0 = res["p0_checks"]
    tb = res["tables"]
    bm = tb["benchmarks"]
    v = res["verdicts"]

    lines: List[str] = []
    lines.append(
        f"# Run {res['run_id']} Report: `3m~10m` High_SNR Wave_1 Empowered Independent Sub_Ledger & Pool Separation (`Design_2025_2026 ONLY`)"
    )
    lines.append("")
    lines.append("## 1. Executive Verdicts, Caveats & P0 Integrity")
    lines.append(
        f"- **Data Window**: `{res['design_start']} .. {res['data_cutoff']}` (`15` standard Tianqin index contracts with ZERO `LowCost6` whitelist + `2` precious `au/ag` `D_79` ledger; "
        f"`design_bars_small3 = {res['design_bars_small3']}`, `design_bars_9tf = {res['design_bars_9tf']}`, `Val_Look = {res['val_look']}`, `MT4_Look = {res['mt4_look']}`, runtime `{res['elapsed_sec']}s`)."
    )
    lines.append(
        f"- **Data Span Note**: Within `Design_2025_2026`, `3m / 5m` curated history begins mid_window (`earliest_3m_open_ts = {res['earliest_open_ts']['3m']}`, `earliest_5m_open_ts = {res['earliest_open_ts']['5m']}`, `earliest_10m_open_ts = {res['earliest_open_ts']['10m']}`); "
        "results are reported per timeframe (`3m`, `5m`, `10m`) and never extrapolated across horizons (`STRATEGY_ROSTER.md` Caveat)."
    )
    lines.append(
        f"- **Pre_Registered Verdicts**: **`H_SM1_W1Empower_And_All3TF_Positive = {v['H_SM1_W1Empower_And_All3TF_Positive']}`** (`{len(v['H_SM1_winners'])}` models) · "
        f"**`H_SM2_Exit_ORX6_Dominates_Wait3R_On_SmallTF = {v['H_SM2_Exit_ORX6_Dominates_Wait3R_On_SmallTF']}`** (`{len(v['H_SM2_pass_models'])}/4` models) · "
        f"**`H_SM3_PoolSeparation_Beats_SharedCoreCap8 = {v['H_SM3_PoolSeparation_Beats_SharedCoreCap8']}`** (`{v['H_SM3_pass_count']}/4` models) · "
        f"**`H_SM4_Account_SubLedger_Increment_1850DD = {v['H_SM4_Account_SubLedger_Increment_1850DD']}`** (`M0+SM`: `{len(v['H_SM4_m0_pass_keys'])}`, `3Book`: `{len(v['H_SM4_3book_pass_keys'])}`)."
    )
    lines.append(
        f"- **P0 & Frozen SHA12**: `p0_all_pass = {p0['p0_all_pass']}`, `frozen_count = {p0['frozen_count']}`, `core_v1 = {p0['core_v1_tests_ran']}`, "
        f"`strategy_tests = {p0['strategy_tests_ran']}`, `worker_parity = {p0['strategy_worker_parity_ok']}`, `big_ma = {p0['big_ma_modules_loaded']}`."
    )
    for k_s, v_s in p0["sha12"].items():
        lines.append(f"  - `{k_s}`: `{v_s}`")
    lines.append(
        f"- **Exact `0.00R` Frozen Reconciliation**: `M0_Evo2_V2_Base Cap8 = {bm['m0_cap8']['net_2t_r']}R` (`MaxDD = {bm['m0_cap8']['max_dd_2t_pct']}%`, `Eq15 = {bm['m0_cap8']['eq15_2t_pct']}%`, `Indep = {bm['m0_indep']['sum_2t_r']}R` [`{bm['m0_indep']['n']}t`]); "
        f"`Core_15m_1d FS3×X2 Cap8 = {bm['core_fs3_cap8']['net_2t_r']}R` (`Eq15 = {bm['core_fs3_cap8']['eq15_2t_pct']}%`); "
        f"`Swing P3_FS3 Cap8 = {bm['swing_p3_fs3_cap8']['net_2t_r']}R`; `M0 + P3_FS3 (Cap3, 0.35R) = {bm['m0_plus_p3_035']['net_2t_r']}R` (`MaxDD = {bm['m0_plus_p3_035']['max_dd_2t_pct']}%`, `Eq15 = {bm['m0_plus_p3_035']['eq15_2t_pct']}%`)."
    )
    lines.append("")

    lines.append("## 2. Gate 1 Ultra_Short Wave_1 & Weak_Chop Anchor Audit (`ORX6`)")
    lines.append("| Anchor | Sym TF | `FS3_CoreRef` | `SF1_FS2` | `SF2_W1_3Gear` | `SF3_PureW1_F1Br` | `SF4_PureW1_AllF2` |")
    lines.append("|---|---|---:|---:|---:|---:|---:|")
    for ar in res["anchors_smalltf"]:
        lines.append(
            f"| `{ar['tag']}` | `{ar['sym_clean']} {ar['tf']}` | "
            f"`{ar['FS3_CoreRef']['entry_dt']}` (`{ar['FS3_CoreRef']['orx6_2t_r']}R`) | "
            f"`{ar['SF1_FS2']['entry_dt']}` (`{ar['SF1_FS2']['orx6_2t_r']}R`) | "
            f"`{ar['SF2_W1_3Gear']['entry_dt']}` (`{ar['SF2_W1_3Gear']['orx6_2t_r']}R`) | "
            f"`{ar['SF3_PureW1_F1Br']['entry_dt']}` (`{ar['SF3_PureW1_F1Br']['orx6_2t_r']}R`) | "
            f"`{ar['SF4_PureW1_AllF2']['entry_dt']}` (`{ar['SF4_PureW1_AllF2']['orx6_2t_r']}R`) |"
        )
    lines.append("")

    lines.append("## 3. `SmallTF_3m_10m` (`All 15` Contracts, `ATR >= 15t`) `8 × 5` Entry × Exit Matrix")
    lines.append("| Entry Model | Exit Scheme | `Indep` N (`WR%`) | `Indep` `1t` / `2t` (`H1 / H2`) | `Big>=5R / Band / Chop<=0R` | `Opp` `2t` | `Cap6` Net `2t` (`ΔFS3_X0`) | `Cap6` `PF / MaxDD% / Eq15%` |")
    lines.append("|---|---|---:|---:|---:|---:|---:|---:|")
    for em in SMALLTF_MODELS_8:
        for xs in EXIT_SCHEMES_5:
            cell = tb["factorial_small3"][em][xs]
            ind = cell["indep_tf"]
            c6 = cell["standalone_cap6"]
            lines.append(
                f"| `{em}` | `{xs}` | {ind['n']} (`{ind['wr_2t_pct']}%`) | "
                f"`{ind['sum_1t_r']}R` / **`{ind['sum_2t_r']}R`** (`{ind['h1_2t_r']}R / {ind['h2_2t_r']}R`) | "
                f"`{ind['big_trend_ge5r_2t']}R / {ind['band_0_5r_2t']}R / {ind['chop_loss_le0r_2t']}R` | "
                f"`{ind['opp_orx6_sum_2t_r']}R` | **`{c6['net_2t_r']}R`** (`{c6['delta_vs_fs3_x0_2t_r']}R`) | "
                f"`{c6['pf_2t']} / {c6['max_dd_2t_pct']}% / {c6['eq15_2t_pct']}%` |"
            )
    lines.append("")

    lines.append("## 4. Per_Timeframe Separate Breakdown (`3m`, `5m`, `10m` under `X0_Uniform_ORX6` vs `X3_A1b`)")
    lines.append("| Exit | TF | `E0_FastS` | `E2_RTG_F2` | `FS1_Bridge` | `FS3_CoreRef` | `SF1_FS2` | `SF2_W1_3Gear` | `SF3_PureW1_F1Br` | `SF4_PureW1_AllF2` |")
    lines.append("|---|---|---:|---:|---:|---:|---:|---:|---:|---:|")
    for xs_k in ("X0_Uniform_ORX6", "X3_A1b_StateSwing_Routed"):
        for tf_i in TFS_SMALL3:
            row_cells = []
            for em in SMALLTF_MODELS_8:
                st = tb["per_tf_small"][xs_k][tf_i][em]
                row_cells.append(f"{st['n']} (`{st['sum_2t_r']}R`)")
            lines.append(f"| `{xs_k}` | `{tf_i}` | " + " | ".join(row_cells) + " |")
    lines.append("")

    lines.append("## 5. Single_Variable `SNR / StopTicks / CS6` Ablations on `SmallTF_3m_10m` (`X0_Uniform_ORX6`)")
    lines.append("| Key (`Model|Gate`) | `Indep` N (`WR%`) | `Indep` `2t` (`H1 / H2`) | `3m / 5m / 10m` `2t` | `Cap6` N | `Cap6` Net `2t` | `Cap6` `PF / MaxDD% / Eq15%` |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|")
    for k_ab, v_ab in tb["snr_ablation"].items():
        ind = v_ab["indep"]
        c6 = v_ab["cap6"]
        pt = v_ab["per_tf_2t"]
        lines.append(
            f"| `{k_ab}` | {ind['n']} (`{ind['wr_2t_pct']}%`) | **`{ind['sum_2t_r']}R`** (`{ind['h1_2t_r']}R / {ind['h2_2t_r']}R`) | "
            f"`{pt['3m']}R / {pt['5m']}R / {pt['10m']}R` | {c6['n']} | **`{c6['net_2t_r']}R`** | "
            f"`{c6['pf_2t']} / {c6['max_dd_2t_pct']}% / {c6['eq15_2t_pct']}%` |"
        )
    lines.append("")

    lines.append("## 6. `20`_Seed `K=1` Unconditional & `SameGate` Random Controls (`SmallTF_3m_10m`)")
    lines.append("| Scope | Model | Exit | N | `ΔUncond` Avg (`Beats/20`) | `SameGate` Avg (`Sum`) | **`ΔSameGate` Avg** (`ΔSum`) | `SameGate` `Beats/20` | Pos `Sym×TF` |")
    lines.append("|---|---|---|---:|---:|---:|---:|---:|---:|")
    for em_r in SMALLTF_MODELS_8:
        for xs_r in ("X0_Uniform_ORX6", "X3_A1b_StateSwing_Routed"):
            rd = tb["random_20seed_small"]["SmallTF_3m_10m"][em_r][xs_r]
            lines.append(
                f"| `SmallTF_3m_10m` | `{em_r}` | `{xs_r}` | {rd['rand_n']} | "
                f"`{rd['delta_uncond_avg_2t_r']}R` (`{rd['uncond_beat_seeds']}/20`) | "
                f"`{rd['rand_avg_2t_r']}R` (`{rd['rand_sum_2t_r']}R`) | "
                f"**`{rd['delta_rand_avg_2t_r']}R`** (`{rd['delta_rand_sum_2t_r']}R`) | "
                f"`{rd['beat_seeds']}/20` | `{rd['pos_delta_sym_tf_cells']}/{rd['active_sym_tf_cells']}` |"
            )
    for tf_i in TFS_SMALL3:
        for em_r in ("FS3_ThreeGear_CoreRef", "SF1_FS2_W1Arm_TwoBar", "SF2_W1ThreeGear_F1Bridge", "SF3_PureW1Gate_F1Bridge", "SF4_PureW1Gate_AllF2"):
            rd = tb["random_20seed_small"][tf_i][em_r]
            lines.append(
                f"| `{tf_i}` | `{em_r}` | `X0_Uniform_ORX6` | {rd['rand_n']} | "
                f"`{rd['delta_uncond_avg_2t_r']}R` (`{rd['uncond_beat_seeds']}/20`) | "
                f"`{rd['rand_avg_2t_r']}R` (`{rd['rand_sum_2t_r']}R`) | "
                f"**`{rd['delta_rand_avg_2t_r']}R`** (`{rd['delta_rand_sum_2t_r']}R`) | "
                f"`{rd['beat_seeds']}/20` | `{rd['pos_delta_sym_tf_cells']}/{rd['active_sym_tf_cells']}` |"
            )
    lines.append("")

    lines.append("## 7. Physical Pool Separation Proof (`Core_15m_1d FS3×X2` Alone vs Shared `Cap=8` vs Separated Sub_Ledger)")
    lines.append("| Configuration | Total N | Net `2t` | `MaxDD%` | `Eq15%` |")
    lines.append("|---|---:|---:|---:|---:|")
    for k_p, v_p in tb["pool_separation"].items():
        lines.append(f"| `{k_p}` | {v_p['total_n']} | **`{v_p['net_2t_r']}R`** | `{v_p['max_dd_2t_pct']}%` | **`{v_p['eq15_2t_pct']}%`** |")
    lines.append("")

    lines.append("## 8. `1000000 RMB` Account Sub_Ledger Grid (`M0 Cap=8` + `SmallTF` & Full Three_Book `M0 + Swing P3_FS3 + SmallTF`)")
    lines.append("| Key | Max Unfree `R` | Total N (`SM_N`) | Net `2t` (`D57`) | `ΔBase` (`ΔH1 / ΔH2`) | `PF / MaxDD% / Eq15%` | DD Legs |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|")
    for k_a, d_a in tb["account_subledger_grid"].items():
        legs_s = ", ".join(f"{lk}:{lv}%" for lk, lv in d_a["dd_leg_pct"].items())
        lines.append(
            f"| `{k_a}` | `{d_a['max_total_unfree_r']}R` | {d_a['total_n']} ({d_a['sm_accepted_n']}) | "
            f"**`{d_a['net_2t_r']}R`** (`{d_a['net_d57_r']}R`) | "
            f"`{d_a['delta_vs_base_2t_r']}R` (`{d_a['delta_h1_vs_base_2t_r']}R / {d_a['delta_h2_vs_base_2t_r']}R`) | "
            f"`{d_a['pf_2t']} / {d_a['max_dd_2t_pct']}% / {d_a['eq15_2t_pct']}%` | `{legs_s}` |"
        )
    lines.append("")

    lines.append("## 9. `D_79` Separate `AU+AG` Shared `K=1` on `SmallTF_3m_10m`")
    lines.append("| Key | N | WR% | Net `2t` (`D57`) | `H1 / H2` | `PF / MaxDD_R` |")
    lines.append("|---|---:|---:|---:|---:|---:|")
    for k_au, st_au in tb["precious_d79_small"].items():
        lines.append(
            f"| `{k_au}` | {st_au['n']} | `{st_au['wr_2t_pct']}%` | **`{st_au['sum_2t_r']}R`** (`{st_au['sum_d57_r']}R`) | "
            f"`{st_au['h1_2t_r']}R / {st_au['h2_2t_r']}R` | `{st_au['pf_2t']} / {st_au['max_dd_2t_r']}R` |"
        )
    lines.append("")
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=min(8, os.cpu_count() or 4))
    args = ap.parse_args()

    t0 = time.time()
    cost_table = r172.r147.r123.load_full_cost_table()
    p0_checks = run_p0_integrity_checks(cost_table)
    anchors_smalltf = run_smalltf_anchor_audit(cost_table)

    u15_set = set(UNIVERSE_15)
    all_tasks = [(sym, cost_table, True) for sym in UNIVERSE_15] + [(sym, cost_table, False) for sym in PRECIOUS_2]

    ctx_mp = mp.get_context("spawn")
    with ctx_mp.Pool(processes=args.workers) as pool:
        all_outs = pool.map(_process_symbol_worker, all_tasks)

    std_outs = [o for o in all_outs if o["sym"] in u15_set]
    prec_outs = [o for o in all_outs if o["sym"] not in u15_set]

    max_ts = max(int(o["max_loaded_close_ts"]) for o in std_outs + prec_outs)
    assert max_ts <= CUTOFF_TS, f"Cutoff violation: {max_ts} > {CUTOFF_TS}"

    total_bars_small3 = sum(int(o["design_bars_small3"]) for o in std_outs)
    total_bars_9tf = sum(int(o["design_bars_9tf"]) for o in std_outs)
    earliest_open_ts = {
        tf: min(int(o["tf_min_open_ts"][tf]) for o in std_outs if tf in o["tf_min_open_ts"] and o["tf_min_open_ts"][tf] > 0)
        for tf in TFS_SMALL3
    }

    evo_m0_all: List[Dict[str, Any]] = []
    small_all: Dict[str, List[Dict[str, Any]]] = {k: [] for k in SMALLTF_MODELS_8}
    snr_all: Dict[str, List[Dict[str, Any]]] = {k: [] for k in std_outs[0]["snr_ablation_records"].keys()}
    core_fs3_all: List[Dict[str, Any]] = []
    swing_p3_all: List[Dict[str, Any]] = []
    rand_all: List[Dict[str, Any]] = []

    for o in std_outs:
        evo_m0_all.extend(o["evo_m0_records"])
        for k in SMALLTF_MODELS_8:
            small_all[k].extend(o["small_models"][k])
        for k in snr_all:
            snr_all[k].extend(o["snr_ablation_records"][k])
        core_fs3_all.extend(o["core_fs3_records"])
        swing_p3_all.extend(o["swing_p3_fs3_records"])
        rand_all.extend(o["rand_cells"])

    prec_small_all: Dict[str, List[Dict[str, Any]]] = {k: [] for k in SMALLTF_MODELS_8}
    for o in prec_outs:
        for k in SMALLTF_MODELS_8:
            prec_small_all[k].extend(o["small_models"][k])

    tables = _compute_all_tables(
        evo_m0_all, small_all, snr_all, core_fs3_all, swing_p3_all, rand_all, prec_small_all
    )
    verdicts = _evaluate_verdicts(tables)
    elapsed = round(time.time() - t0, 2)

    result_obj = {
        "run_id": RUN_ID,
        "design_start": DESIGN_START,
        "data_cutoff": DATA_CUTOFF,
        "val_look": 0,
        "mt4_look": 0,
        "initial_capital_rmb": INITIAL_CAPITAL_RMB,
        "meta_constants": [0, 0.0, 0.20, 0.25, 0.30, 0.35, 0.50, 1, 2, 3, 4, 5, 6, 7, 8, 9, 12, 15, 18.50, 20, 79, 2025, 2026, 1000000],
        "elapsed_sec": elapsed,
        "design_bars_small3": total_bars_small3,
        "design_bars_9tf": total_bars_9tf,
        "earliest_open_ts": earliest_open_ts,
        "p0_checks": p0_checks,
        "anchors_smalltf": anchors_smalltf,
        "tables": tables,
        "verdicts": verdicts,
    }

    res_path = RUN_DIR / "result.json"
    rep_path = RUN_DIR / "report.md"
    manifest_path = RUN_DIR / "samples_manifest.json"
    rep_md = _render_report(result_obj)
    ok_v, missing_v = verify_report_numbers_in_json(rep_md, json.loads(json.dumps(result_obj)))
    assert ok_v, f"Report number verification failed: {missing_v}"
    result_obj["report_num_verify"] = True
    res_path.write_text(json.dumps(result_obj, indent=2, ensure_ascii=False), encoding="utf-8")
    rep_path.write_text(rep_md, encoding="utf-8")
    manifest_path.write_text(
        json.dumps(
            {
                "run_id": RUN_ID,
                "created_at": "2026-11-28",
                "positive_samples": [
                    "SHFE.sn2612P350000:3m:2026-11-05 22:45~00:09",
                    "SHFE.sn2612P350000:1m:2026-11-05 22:30~00:08",
                    "CFFEX.MO2612-C-6000:3m:2026-11-27 10:24~13:30",
                ],
                "hard_negatives": [
                    "SHFE.sn2612P350000:3m:2026-11-05 09:00~09:36 (WeakWave1_0900)",
                ],
                "judgments": "strategy-research-v2/MR-模型复盘/judgments.jsonl",
                "formula_entry": {
                    "strategy_recipe": "quant_lib/strategies/smalltf_cascade_v2_w1_subledger_v1.py",
                    "atomic_entries": [
                        "quant_lib/entries/midtrend_orbit_scurve/midtrend_fast_s_v1.py",
                        "quant_lib/entries/midtrend_orbit_scurve/rail_touch_goodk_v1.py",
                    ],
                    "regime_orchestrator": "quant_lib/regimes/ma_cascade_progression_fsm/ma_cascade_v2.py",
                    "wave1_lamp": "quant_lib/regimes/wave1_deduction_arm_fsm/wave1_deduction_v1.py",
                    "exit_module": "quant_lib/exits/orbit_rail_exit/orbit_rail_exit_v2.py",
                },
                "review_queues": [],
            },
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    print(
        json.dumps(
            {
                "run_id": RUN_ID,
                "elapsed_sec": elapsed,
                "p0_all_pass": p0_checks["p0_all_pass"],
                "report_num_verify": True,
                "verdicts": verdicts,
            },
            indent=2,
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
