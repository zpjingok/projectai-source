#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Run 252 (Explore · Forward Stage Specialization `FS1..FS4` × `A1` Exit Routing & `0.30R~0.35R` Pocket Sleeve Sizing):
  Executes ZPJ's `"A GO"` to validate the counter-intuitive stage-specialization discovery from `Run 251`
  and verify portfolio drawdown compression on the `100万` account (`Design_2025_2026 ONLY`, `Val_Look = 0`, `MT4_Look = 0`):

  1. Three Competing Mathematical Formulations + 1 Boundary Ablation (`midtrend_cascade_v2_stage_spec_v1.py`):
     - `FS1_T1FastS_MidRTGF2` (`fs1_t1_fasts_mid_rtgf2`):
       `CS3_Early_T1 -> FastS`, `T2.5 / T3 / CS6 -> RTG_F2` (direct polarity flip of `Run 251`'s `E4_Inv_T1F2_MidFastS`).
     - `FS2_T1W1Lock_MidRTGF2` (`fs2_t1_w1lock_or_mid_rtgf2`):
       `CS3_Early_T1 & ~Lamp3_Wave1Ded -> FastS`, `(CS3_Early_T1 & Lamp3_Wave1Ded) | T2.5 / T3 / CS6 -> RTG_F2`.
     - `FS3_ThreeGear_FS_F1_F2` (`fs3_three_gear_fasts_f1_f2`):
       `CS3_Early_T1 -> FastS`, `T2.5 (60-120 Bridge) -> RTG_F1_Pocket`, `T3 / CS6 -> RTG_F2_TwoBar`.
     - `FS4_PreT3FastS_T3RTGF2` (`fs4_pret3_fasts_t3_rtgf2`, boundary ablation):
       `CS3_Early_T1 + T2.5 -> FastS`, `T3 / CS6 -> RTG_F2_TwoBar`.
     Compared head-to-head against `E0_FastS_Base`, `E2_RTG_F2_TwoBar`, and inverted `E4_Inv_T1F2_MidFastS` across all
     4 exit schemes (`X0_Uniform_ORX6`, `X1_Uniform_Wait3R_SD2`, `X2_A1a_StateOnly_Routed`, `X3_A1b_StateSwing_Routed`).

  2. Dedicated Pocket Sleeve Risk-Budget Sizing Grid on `100万` Account (`M0 Cap_FreeBE=8` + Sleeve):
     - Pre-registered weight grid `w_mt in {0.25, 0.30, 0.35, 0.40, 0.50}` × `Cap_FreeBE in {2, 3, 4}` across
       `P3_E2_RTG_F2_MidBridge`, `P3_FS3_MidBridge_F1_F2`, `FS1..FS4`, `Ref_Static_MT3_T3`, and `Core_15m_1d` sleeves.
     - Explicit peak-to-trough drawdown episode decomposition (`M0` leg vs `Sleeve` leg) and constitutional caveat
       (`AGENTS.md`: historical equal-DD / weight scaling is for risk-budget comparison, not a guarantee of identical future DD).

Hard Locks:
  - `Design_2025_2026 ONLY` (`Val_Look = 0`, `MT4_Look = 0`).
  - Zero edits to all `24` frozen `.py` modules or `live_monitor/`.
  - Strictly ZERO `big_ma_background` (`MA100/175/300`) imports, ZERO fixed cross-TF pairs, and ZERO calendar parameters (`D-75`).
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

RUN_ID = 252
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
    STK_T3_DUAL_FLOOR_ORBIT,
    precompute_four_layer_stack_v2_context,
    scan_four_layer_stack_v2_for_side,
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
from quant_lib.strategies.midtrend_cascade_v2_stage_spec_v1 import (  # noqa: E402
    select_stage_specialized_source,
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
TFS_SMALL4: Tuple[str, ...] = ("3m", "5m", "10m", "15m")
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
WARMUP_STACK_BARS = 420
MAX_RISK_ATR = 3.5
ROUTED_EK = "Routed"
N_RAND_SEEDS = 20
INITIAL_CAPITAL_RMB = 1_000_000

SLEEVE_WEIGHTS_5: Tuple[float, ...] = (0.25, 0.30, 0.35, 0.40, 0.50)
SLEEVE_CAPS_3: Tuple[int, ...] = (2, 3, 4)

RAW_SIM_POLICIES: Tuple[str, ...] = (
    "ORX0_StepBE_Base",
    "ORX1_Wait3R_SD2_Ref",
    "ORX6_OrbitHold_PuffV1_Baton",
)

EXIT_SCHEMES_4: Tuple[str, ...] = (
    "X0_Uniform_ORX6",
    "X1_Uniform_Wait3R_SD2",
    "X2_A1a_StateOnly_Routed",
    "X3_A1b_StateSwing_Routed",
)

ENTRY_MODELS_7: Tuple[str, ...] = (
    "E0_FastS_Base",
    "E2_RTG_F2_TwoBar",
    "E4_Inv_T1F2_MidFastS",
    "FS1_T1FastS_MidRTGF2",
    "FS2_T1W1Lock_MidRTGF2",
    "FS3_ThreeGear_FS_F1_F2",
    "FS4_PreT3FastS_T3RTGF2",
)

SWING_MIDBRIDGE_MODELS: Tuple[str, ...] = (
    "Ref_Static_MT3_T3",
    "P3_E0_FastS_MidBridge",
    "P3_E2_RTG_F2_MidBridge",
    "P3_FS3_MidBridge_F1_F2",
)

FS_MODE_MAP: Dict[str, str] = {
    "FS1_T1FastS_MidRTGF2": "fs1_t1_fasts_mid_rtgf2",
    "FS2_T1W1Lock_MidRTGF2": "fs2_t1_w1lock_or_mid_rtgf2",
    "FS3_ThreeGear_FS_F1_F2": "fs3_three_gear_fasts_f1_f2",
    "FS4_PreT3FastS_T3RTGF2": "fs4_pret3_fasts_t3_rtgf2",
}

ALL_13_SAMPLES: Tuple[str, ...] = (
    "S-0001", "S-0002", "S-0003", "S-0004", "S-0010",
    "S-0405", "S-0506", "S-0694", "S-0698", "S-0709",
    "S-0754", "S-0756", "S-0758",
)


def _sha12(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()[:12]


def _det_seed(tag: str, seed_idx: int) -> int:
    return int(hashlib.md5(f"r252|{tag}|{seed_idx}".encode("utf-8")).hexdigest()[:8], 16)


def _safe_lookup_cost(cost_table: Dict[str, Dict[str, float]], sym: str) -> Dict[str, float]:
    try:
        return r227._lookup_cost(cost_table, sym)
    except Exception:
        try:
            tk = float(get_symbol_tick(sym))
        except Exception:
            s_lo = sym.lower()
            if "au" in s_lo:
                tk = 0.02
            elif "ag" in s_lo:
                tk = 1.0
            elif "lc" in s_lo:
                tk = 20.0
            elif "sn2612p" in s_lo:
                tk = 2.0
            elif "sn" in s_lo:
                tk = 10.0
            else:
                tk = 0.2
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
    return int(bar["time"]) + int(TF_SEC.get(tf.lstrip("s"), 3600))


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


def _run_unittests_batch(modules_dotted: Sequence[str]) -> int:
    proc = subprocess.run(
        [sys.executable, "-m", "unittest", *modules_dotted],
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
    assert proc.returncode == 0 and ran > 0, f"Tests failed for {modules_dotted}:\n{proc.stderr}\n{proc.stdout}"
    return int(ran)


def _load_sample_bars_with_fallback(sid: str) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    sdir = PROJECT_ROOT / "strategy-research-v2/STR-V2-0015_行情演变研究_NiceTrend/系统记录/samples"
    meta = json.loads((sdir / f"{sid}.json").read_text(encoding="utf-8"))
    segs = meta.get("ma_segments") or []
    t_min = min((int(s["start_time"]) for s in segs), default=0)
    t_max = max((int(s["end_time"]) for s in segs), default=0)
    snap_rel = meta.get("snapshot_path", "")
    if snap_rel:
        snap_p = PROJECT_ROOT / snap_rel
        if snap_p.exists():
            raw = json.loads(snap_p.read_text(encoding="utf-8"))
            if isinstance(raw, dict) and "sha256" in raw and "bars" not in raw:
                gz_p = PROJECT_ROOT / f"strategy-research-v2/_objects/datasets/v1/sha256/{raw['sha256']}.json.gz"
                with gzip.open(gz_p, "rt", encoding="utf-8") as fh:
                    raw = json.loads(fh.read())
            bars = raw.get("bars") or []
            if bars and (t_max == 0 or (int(bars[0]["time"]) <= t_min and int(bars[-1]["time"]) >= t_max)):
                return meta, bars
    cid = meta["contract_id"]
    sym = cid.split(":", 1)[1] if ":" in cid else cid
    bars = data_adapter.bars(PROJECT_ROOT, sym, meta["timeframe"], limit=12000, contract_id=cid)["bars"]
    return meta, bars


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
    }
    shas: Dict[str, str] = {}
    for name, (fpath, exp_sha) in frozen_expected.items():
        got = _sha12(fpath)
        assert got == exp_sha, f"Frozen {name} modified: expected {exp_sha}, got {got}"
        shas[name] = got

    shas["midtrend_cascade_v2_stage_spec_v1"] = _sha12(Path(strat_fs.__file__))
    shas["run252_script"] = _sha12(Path(__file__))

    for check_p in (Path(__file__), Path(strat_fs.__file__)):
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
    mod_tests = _run_unittests_batch((
        "quant_lib.strategies.test_midtrend_cascade_v2_stage_spec_v1",
        "quant_lib.entries.midtrend_orbit_scurve.test_rail_touch_goodk_v1",
        "quant_lib.strategies.test_midtrend_cascade_v2_routed_exit_rtg_v1",
        "quant_lib.regimes.ma_cascade_progression_fsm.test_ma_cascade_v2",
        "quant_lib.exits.orbit_rail_exit.test_orbit_rail_exit_v2",
    ))

    # Direct bit-exact parity check between `strat_fs.ENTRY_FN + REGIME_GATE_FN` and inline partition logic on S-0754
    meta_s, bars_s_all = _load_sample_bars_with_fallback("S-0754")
    bars_s = bars_s_all[:650]
    cid_s = meta_s["contract_id"]
    sym_s = cid_s.split(":", 1)[1] if ":" in cid_s else cid_s
    tf_s = str(meta_s["timeframe"])
    rctx_s = strat_fs.REGIME_FN(sym_s, tf_s, bars_s)
    d_by_sd_s = {
        1: scan_ma_cascade_v2_for_side(rctx_s["casc_v2_ctx"], 1),
        -1: scan_ma_cascade_v2_for_side(rctx_s["casc_v2_ctx"], -1),
    }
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
    for m_key, ssm in FS_MODE_MAP.items():
        via_strat = [
            (int(x["sig_idx"]), int(x["side"]), round(float(x["stop_price"]), 6))
            for x in strat_fs.ENTRY_FN(sym_s, tf_s, bars_s, regime_ctx=rctx_s, stage_spec_mode=ssm)
            if strat_fs.REGIME_GATE_FN(x, rctx_s)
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
                if not evaluate_cascade_v2_route_bar(d_by_sd_s[sd_i], j_i, tf_s, atr_ticks=atr_v / tk_s):
                    continue
                act_s = select_stage_specialized_source(
                    int(d_by_sd_s[sd_i]["cascade_state"][j_i]),
                    bool(d_by_sd_s[sd_i]["is_wave1_ded_armed"][j_i]),
                    stage_spec_mode=ssm,
                )
                if act_s == src_k:
                    via_inline.append((j_i, sd_i, round(float(e["sl_price"]), 6)))
        via_inline.sort(key=lambda t: (t[0], -t[1]))
        assert via_strat == via_inline, f"Strategy recipe vs worker parity mismatch for {m_key}"

    return {
        "p0_all_pass": True,
        "frozen_count": len(frozen_expected),
        "sha12": shas,
        "core_v1_tests_ran": int(core_ran),
        "module_and_strategy_tests_ran": int(mod_tests),
        "strategy_worker_parity_ok": True,
        "big_ma_modules_loaded": 0,
    }


def run_gate1_anchor_audit(cost_table: Dict[str, Dict[str, float]]) -> Dict[str, Any]:
    """Audit E0, E2, and FS1..FS4 across 6 Cascade/Genesis anchors + 13 STR-V2-0015 orbit samples."""
    anchor_windows = [
        ("LC_15m_Wave1", "KQ.i@GFEX.lc", "15m", 1, 20.0, "2025-10-16 14:00", "2025-10-17 14:15", "2025-10-22 15:00"),
        ("LC_s60m_Upgrade", "KQ.i@GFEX.lc", "s60m", 1, 20.0, "2025-10-21 10:00", "2025-10-30 11:15", "2025-10-31 14:15"),
        ("SN_P_3m_Wave1", "SHFE.sn2612P350000", "3m", 1, 2.0, "2026-11-05 22:45", "2026-11-06 00:09", "2026-11-06 00:15"),
        ("SN_P_1m_Wave1", "SHFE.sn2612P350000", "1m", 1, 2.0, "2026-11-05 22:30", "2026-11-06 00:08", "2026-11-06 00:12"),
        ("MO_C_3m_Stair", "CFFEX.MO2612-C-6000", "3m", 1, 0.2, "2026-11-27 10:24", "2026-11-27 13:30", "2026-11-27 14:57"),
        ("SSE_1m_ArcFlip", "SSE.000852", "1m", 1, 0.2, "2026-11-27 09:30", "2026-11-27 10:30", "2026-11-27 14:58"),
    ]
    is_swing_map = {"s60m": True, "60m": True}
    anchor_rows: List[Dict[str, Any]] = []
    for tag, sym, tf, sd, tk, w0_s, w1_s, end_s in anchor_windows:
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
        times_c = ts + int(TF_SEC.get(tf.lstrip("s"), 900))
        ci = {"tick": tk, "pure_1t_price": tk, "pure_2t_price": 2.0 * tk, "d57_price": 1.2 * tk, "d57_on_price": 1.5 * tk}

        sctx = precompute_four_layer_stack_v2_context(o, h, l, c)
        cctx = precompute_ma_cascade_v2_context(o, h, l, c, shared_stack_v2_ctx=sctx, include_ablations=False)
        ox2 = precompute_orbit_exit_v2_context(o, h, l, c, shared_stack_v2_ctx=sctx)
        rtg_ctx = precompute_rail_touch_goodk_context(o, h, l, c)
        d_v2 = scan_ma_cascade_v2_for_side(cctx, sd, formulation="F2_TriGenesis_FluxAndBridge")

        def _pure_ok(j: int) -> bool:
            return evaluate_cascade_v2_route_bar(d_v2, j, tf, route_mode="pure_golden_route", enforce_small_tf_snr=False)

        evs_e0 = [e for e in mt_ent.scan_midtrend_fast_s_entries(o, h, l, c, tick=tk, min_stop_ticks=2.0, shared_sfsm_ctx=sctx["sfsm_ctx"]) if e["side"] == sd and i0 <= e["j"] <= i1 and _pure_ok(int(e["j"]))]
        evs_f1 = [e for e in scan_rail_touch_goodk_entries(o, h, l, c, tick=tk, formulation=RTG_F1_RAIL_POCKET, min_stop_ticks=2.0, shared_rtg_ctx=rtg_ctx) if e["side"] == sd and i0 <= e["j"] <= i1 and _pure_ok(int(e["j"]))]
        evs_f2 = [e for e in scan_rail_touch_goodk_entries(o, h, l, c, tick=tk, formulation=RTG_F2_TWOBAR_PAUSE, min_stop_ticks=2.0, shared_rtg_ctx=rtg_ctx) if e["side"] == sd and i0 <= e["j"] <= i1 and _pure_ok(int(e["j"]))]

        def _filter_fs(ssm: str) -> List[Dict[str, Any]]:
            out_e: List[Dict[str, Any]] = []
            for src_k, cands in (("fast_s", evs_e0), ("rtg_f1", evs_f1), ("rtg_f2", evs_f2)):
                for e in cands:
                    j_e = int(e["j"])
                    if select_stage_specialized_source(int(d_v2["cascade_state"][j_e]), bool(d_v2["is_wave1_ded_armed"][j_e]), stage_spec_mode=ssm) == src_k:
                        out_e.append(e)
            out_e.sort(key=lambda d: int(d["j"]))
            return out_e

        def _sim_first(cand_list: List[Dict[str, Any]]) -> Dict[str, Any]:
            if not cand_list:
                return {"hit": False, "entry_dt": "NONE", "st": 0, "a1b_2t_r": 0.0}
            e0 = cand_list[0]
            j_e = int(e0["j"])
            st_j = int(d_v2["cascade_state"][j_e])
            pol_a1b = (
                "ORX1_Wait3R_SD2_Ref"
                if (st_j == CSV2_3_EARLY_T1_ORBIT_LEAD or (st_j == CSV2_5_BRIDGE_60120_T25 and not is_swing_map.get(tf, False)))
                else "ORX6_OrbitHold_PuffV1_Baton"
            )
            sra = simulate_orbit_rail_exit_v2_causal(
                ox2, j_e, len(c) - 1, sd, e0["sl_price"], e0["risk_denom"],
                ci, times_c, policy=pol_a1b, scale_f=e0["scale_f"], scale_m=e0["scale_m"],
            )
            return {
                "hit": True,
                "entry_dt": str(dt_s[j_e]),
                "st": st_j,
                "a1b_2t_r": round(float(sra["net_2t_r"]), 2),
            }

        anchor_rows.append({
            "tag": tag,
            "sym_clean": sym.replace("-", "_").replace(".", "_"),
            "tf": tf,
            "E0_FastS": _sim_first(evs_e0),
            "E2_RTG_F2": _sim_first(evs_f2),
            "FS1": _sim_first(_filter_fs("fs1_t1_fasts_mid_rtgf2")),
            "FS2": _sim_first(_filter_fs("fs2_t1_w1lock_or_mid_rtgf2")),
            "FS3": _sim_first(_filter_fs("fs3_three_gear_fasts_f1_f2")),
            "FS4": _sim_first(_filter_fs("fs4_pret3_fasts_t3_rtgf2")),
        })

    sample13_hits = {k: 0 for k in ("E0_FastS", "E2_RTG_F2", "FS1", "FS2", "FS3", "FS4")}
    for sid in ALL_13_SAMPLES:
        meta, bars = _load_sample_bars_with_fallback(sid)
        cid = meta["contract_id"]
        sym = cid.split(":", 1)[1] if ":" in cid else cid
        tf = meta["timeframe"]
        sd = 1 if str(meta["evolution_direction"]).lower() == "long" else -1
        ts_all = np.array([int(b["time"]) for b in bars], dtype=np.int64)
        s20 = [s for s in meta["ma_segments"] if s["period"] == 20]
        s35 = [s for s in meta["ma_segments"] if s["period"] == 35]
        t0 = min(min(int(s["start_time"]) for s in s20), min(int(s["start_time"]) for s in s35))
        t1 = max(max(int(s["end_time"]) for s in s20), max(int(s["end_time"]) for s in s35))
        idx = np.where((ts_all >= t0) & (ts_all <= t1))[0]
        i0_all, i1_all = int(idx[0]), int(idx[-1])
        off_s = max(0, i0_all - 520)
        sub_b = bars[off_s : min(len(bars), i1_all + 20)]
        i0, i1 = i0_all - off_s, i1_all - off_s
        o = np.array([float(b["open"]) for b in sub_b], dtype=np.float64)
        h = np.array([float(b["high"]) for b in sub_b], dtype=np.float64)
        l = np.array([float(b["low"]) for b in sub_b], dtype=np.float64)
        c = np.array([float(b["close"]) for b in sub_b], dtype=np.float64)
        tk = float(_safe_lookup_cost(cost_table, sym)["tick"])
        sctx = precompute_four_layer_stack_v2_context(o, h, l, c)
        cctx = precompute_ma_cascade_v2_context(o, h, l, c, shared_stack_v2_ctx=sctx, include_ablations=False)
        rtg_ctx = precompute_rail_touch_goodk_context(o, h, l, c)
        d_v2 = scan_ma_cascade_v2_for_side(cctx, sd, formulation="F2_TriGenesis_FluxAndBridge")
        p_ok = lambda j: evaluate_cascade_v2_route_bar(d_v2, j, tf, route_mode="pure_golden_route", enforce_small_tf_snr=False)

        c_e0 = [e for e in mt_ent.scan_midtrend_fast_s_entries(o, h, l, c, tick=tk, min_stop_ticks=2.0, shared_sfsm_ctx=sctx["sfsm_ctx"]) if e["side"] == sd and i0 <= e["j"] <= i1 and p_ok(int(e["j"]))]
        c_f1 = [e for e in scan_rail_touch_goodk_entries(o, h, l, c, tick=tk, formulation=RTG_F1_RAIL_POCKET, min_stop_ticks=2.0, shared_rtg_ctx=rtg_ctx) if e["side"] == sd and i0 <= e["j"] <= i1 and p_ok(int(e["j"]))]
        c_f2 = [e for e in scan_rail_touch_goodk_entries(o, h, l, c, tick=tk, formulation=RTG_F2_TWOBAR_PAUSE, min_stop_ticks=2.0, shared_rtg_ctx=rtg_ctx) if e["side"] == sd and i0 <= e["j"] <= i1 and p_ok(int(e["j"]))]
        if c_e0:
            sample13_hits["E0_FastS"] += 1
        if c_f2:
            sample13_hits["E2_RTG_F2"] += 1
        for k_short, ssm in (("FS1", "fs1_t1_fasts_mid_rtgf2"), ("FS2", "fs2_t1_w1lock_or_mid_rtgf2"), ("FS3", "fs3_three_gear_fasts_f1_f2"), ("FS4", "fs4_pret3_fasts_t3_rtgf2")):
            hit_any = False
            for src_k, cl in (("fast_s", c_e0), ("rtg_f1", c_f1), ("rtg_f2", c_f2)):
                if any(select_stage_specialized_source(int(d_v2["cascade_state"][int(e["j"])]), bool(d_v2["is_wave1_ded_armed"][int(e["j"])]), stage_spec_mode=ssm) == src_k for e in cl):
                    hit_any = True
                    break
            if hit_any:
                sample13_hits[k_short] += 1

    return {
        "anchors_6": anchor_rows,
        "samples_13_in_window_entry_hits": sample13_hits,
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


def _process_symbol_worker(args: Tuple[str, Dict[str, Dict[str, float]], bool]) -> Dict[str, Any]:
    sym, cost_table, compute_m0 = args
    cost_info = _safe_lookup_cost(cost_table, sym)
    tick = float(cost_info["tick"])
    pure_2t_px = float(cost_info["pure_2t_price"])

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
        }

    design_bars_9tf = sum(int(tf_data[tf]["design_bars"]) for tf in TFS_9 if tf in tf_data)
    evo_m0_records: List[Dict[str, Any]] = []
    all_model_keys = set(ENTRY_MODELS_7) | set(SWING_MIDBRIDGE_MODELS)
    model_records: Dict[str, List[Dict[str, Any]]] = {k: [] for k in all_model_keys}
    gate2_rows: List[Dict[str, Any]] = []
    rand_cells: List[Dict[str, Any]] = []

    swing_set = set(TFS_SWING4)
    small_set = set(TFS_SMALL4)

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

        # 1) Frozen M0_Evo2_V2_Base (on TFS_8 = 5m..1d)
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
                    base_exit_mode=base_mode, policy=pol, scale_f=scale_parts[0], scale_m=scale_parts[1],
                )
                evo_m0_records.append({
                    "sym": sym, "tf": tf, "j": jv, "side": sdv, "evo_tier": tier_code,
                    "entry_close_ts": int(times_c_full[jv]),
                    "year_bucket": "H2_2026" if int(times_open_full[jv]) >= SPLIT_2026_TS else "H1_2025",
                    "exits": {ROUTED_EK: r227._slim_stre_exit(sim_routed, jv)},
                })

        # 2) Atomic Entry Streams + Cached Exit Simulation
        is_swing_tf = tf in swing_set
        is_small_tf = tf in small_set
        stk_by_sd = {
            sd_k: scan_four_layer_stack_v2_for_side(sctx, sd_k, formulation="F2_LinearParallel_Channel")
            for sd_k in (1, -1)
        }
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
                "ORX0_StepBE_Base": raw_ex_map["ORX0_StepBE_Base"],
                "X0_Uniform_ORX6": raw_ex_map["ORX6_OrbitHold_PuffV1_Baton"],
                "X1_Uniform_Wait3R_SD2": raw_ex_map["ORX1_Wait3R_SD2_Ref"],
                "X2_A1a_StateOnly_Routed": raw_ex_map[pol_x2],
                "X3_A1b_StateSwing_Routed": raw_ex_map[pol_x3],
            }

            ret20_2t = math.nan
            if jl + 20 < n_loc:
                ret20_2t = (float(sdv) * (float(c[jl + 20]) - float(c[jl])) - pure_2t_px) / atr_eff_t

            return {
                "sym": sym,
                "tf": tf,
                "j": jl + off_w,
                "j_loc": jl,
                "side": sdv,
                "casc_state": st_j,
                "w1_ded": w1_j,
                "atr_ticks": atr_t,
                "f_p": fp_i,
                "m_p": mp_i,
                "rk_atr_ratio": float(rk_v / atr_eff_t),
                "ret20_2t": ret20_2t,
                "opp_orx6_2t_r": opp_r,
                "entry_close_ts": int(times_c[jl]),
                "year_bucket": "H2_2026" if int(times_open[jl]) >= SPLIT_2026_TS else "H1_2025",
                "exits": exits_full,
            }

        def _pure2_ok(jl: int, sdv: int, atr_t: float) -> bool:
            return evaluate_cascade_v2_route_bar(
                v2_by_sd[sdv], jl, tf, route_mode="pure_golden_route", enforce_small_tf_snr=True, atr_ticks=atr_t
            )

        def _pure3_ok(jl: int, sdv: int) -> bool:
            return evaluate_cascade_v2_route_bar(
                v2_by_sd[sdv], jl, tf, route_mode="midbridge_t25_t3_cs6", enforce_small_tf_snr=False
            )

        fs_p2_list: List[Dict[str, Any]] = []
        for ev in evs_fs_raw:
            jl, sdv = int(ev["j"]), int(ev["side"])
            if not (d0_loc <= jl < n_loc - 1) or bool(evo2_pm2_loc[sdv][jl]):
                continue
            atr_eff_t = float(atr_eff_pos[jl])
            if not (math.isfinite(atr_eff_t) and atr_eff_t > 0.0):
                continue
            atr_t = float(atr_eff_t / tick)
            is_st_mt3 = int(stk_by_sd[sdv]["stack_tier"][jl]) == STK_T3_DUAL_FLOOR_ORBIT
            is_p2 = _pure2_ok(jl, sdv, atr_t)
            is_p3 = _pure3_ok(jl, sdv)
            if not (is_st_mt3 or is_p2 or is_p3):
                continue
            rec = _build_record(ev)
            if rec is None:
                continue
            if is_st_mt3:
                model_records["Ref_Static_MT3_T3"].append(rec)
            if is_p2:
                model_records["E0_FastS_Base"].append(rec)
                fs_p2_list.append(rec)
            if is_p3:
                model_records["P3_E0_FastS_MidBridge"].append(rec)

        f1_p2_list: List[Dict[str, Any]] = []
        f1_p3_list: List[Dict[str, Any]] = []
        for ev in evs_f1_raw:
            jl, sdv = int(ev["j"]), int(ev["side"])
            if not (d0_loc <= jl < n_loc - 1) or bool(evo2_pm2_loc[sdv][jl]):
                continue
            atr_eff_t = float(atr_eff_pos[jl])
            if not (math.isfinite(atr_eff_t) and atr_eff_t > 0.0):
                continue
            atr_t = float(atr_eff_t / tick)
            is_p2 = _pure2_ok(jl, sdv, atr_t)
            is_p3 = _pure3_ok(jl, sdv)
            if not (is_p2 or is_p3):
                continue
            rec = _build_record(ev)
            if rec is None:
                continue
            if is_p2:
                f1_p2_list.append(rec)
            if is_p3:
                f1_p3_list.append(rec)

        f2_p2_list: List[Dict[str, Any]] = []
        f2_p3_list: List[Dict[str, Any]] = []
        for ev in evs_f2_raw:
            jl, sdv = int(ev["j"]), int(ev["side"])
            if not (d0_loc <= jl < n_loc - 1) or bool(evo2_pm2_loc[sdv][jl]):
                continue
            atr_eff_t = float(atr_eff_pos[jl])
            if not (math.isfinite(atr_eff_t) and atr_eff_t > 0.0):
                continue
            atr_t = float(atr_eff_t / tick)
            is_p2 = _pure2_ok(jl, sdv, atr_t)
            is_p3 = _pure3_ok(jl, sdv)
            if not (is_p2 or is_p3):
                continue
            rec = _build_record(ev)
            if rec is None:
                continue
            if is_p2:
                model_records["E2_RTG_F2_TwoBar"].append(rec)
                f2_p2_list.append(rec)
            if is_p3:
                model_records["P3_E2_RTG_F2_MidBridge"].append(rec)
                f2_p3_list.append(rec)

        # Inverted specialization E4 (`Run 251` reference: `T1 -> RTG_F2`, `Mid -> FastS`)
        e4_tf = sorted(
            [r for r in f2_p2_list if int(r["casc_state"]) == CSV2_3_EARLY_T1_ORBIT_LEAD]
            + [r for r in fs_p2_list if int(r["casc_state"]) != CSV2_3_EARLY_T1_ORBIT_LEAD],
            key=lambda d: (int(d["j_loc"]), -int(d["side"])),
        )
        model_records["E4_Inv_T1F2_MidFastS"].extend(e4_tf)

        # Forward specializations FS1..FS4 (via `select_stage_specialized_source`)
        fs_streams_tf: Dict[str, List[Dict[str, Any]]] = {}
        for m_name, ssm in FS_MODE_MAP.items():
            merged_fs: List[Dict[str, Any]] = []
            for src_k, src_list in (("fast_s", fs_p2_list), ("rtg_f1", f1_p2_list), ("rtg_f2", f2_p2_list)):
                for r in src_list:
                    if select_stage_specialized_source(int(r["casc_state"]), bool(r["w1_ded"]), stage_spec_mode=ssm) == src_k:
                        merged_fs.append(r)
            merged_fs.sort(key=lambda d: (int(d["j_loc"]), -int(d["side"])))
            model_records[m_name].extend(merged_fs)
            fs_streams_tf[m_name] = merged_fs

        # MidBridge 2-gear P3_FS3 (`T2.5 -> RTG_F1`, `T3/CS6 -> RTG_F2`)
        p3_fs3_tf = sorted(
            [r for r in f1_p3_list if int(r["casc_state"]) == CSV2_5_BRIDGE_60120_T25]
            + [r for r in f2_p3_list if int(r["casc_state"]) in (CSV2_6_GRAND_120168_T3, CSV2_7_SQUAT_FLOOR_RESUME_CS6)],
            key=lambda d: (int(d["j_loc"]), -int(d["side"])),
        )
        model_records["P3_FS3_MidBridge_F1_F2"].extend(p3_fs3_tf)

        if compute_m0 and (tf in TFS_8):
            tf_streams = {
                "E0_FastS_Base": fs_p2_list,
                "E2_RTG_F2_TwoBar": f2_p2_list,
                "E4_Inv_T1F2_MidFastS": e4_tf,
                **fs_streams_tf,
            }
            for em_k, s_list in tf_streams.items():
                for r in s_list:
                    if math.isfinite(float(r["ret20_2t"])):
                        gate2_rows.append({
                            "em": em_k,
                            "sym": sym,
                            "tf": tf,
                            "j_loc": int(r["j_loc"]),
                            "side": int(r["side"]),
                            "is_t1": int(r["casc_state"]) == CSV2_3_EARLY_T1_ORBIT_LEAD,
                            "year_bucket": r["year_bucket"],
                            "ret20_2t": float(r["ret20_2t"]),
                        })

            # 3) 20-Seed Matched-Gate, Matched-Risk, Matched-Exit (`X0` & `X3`) Random Controls on TFS_8
            lo_j = max(d0_loc, 45)
            hi_j = n_loc - 1
            valid_ae = np.isfinite(atr_eff_pos) & (atr_eff_pos >= tick)
            idx_range = np.arange(n_loc)
            in_rng = (idx_range >= lo_j) & (idx_range < hi_j) & valid_ae
            atr_t_arr = np.where(valid_ae, atr_eff_pos / tick, 0.0)

            pools: Dict[Tuple[str, int], np.ndarray] = {}
            for sd_val in (1, -1):
                d_c = v2_by_sd[sd_val]
                pure1_arr = (
                    d_c["is_early_t1_lead"]
                    | d_c["is_t25_bridge_60120"]
                    | d_c["is_t3_grand_120168"]
                    | (d_c["is_t4_squat_resume"] if is_swing_tf else np.zeros(n_loc, dtype=bool))
                )
                pure2_arr = pure1_arr & ((atr_t_arr >= 15.0) if is_small_tf else np.ones(n_loc, dtype=bool))
                pools[("Raw", sd_val)] = np.flatnonzero(in_rng)
                pools[("Pure2", sd_val)] = np.flatnonzero(in_rng & pure2_arr)

            sim_rand_cache: Dict[Tuple[int, int, int, int, str], Tuple[float, int]] = {}

            def _eval_rand_bar(jr_i: int, sd_v: int, rk_k: int, fp_v: int, mp_v: int, x_scheme: str) -> Tuple[float, int]:
                if x_scheme == "X0_Uniform_ORX6":
                    pol_r = "ORX6_OrbitHold_PuffV1_Baton"
                else:
                    st_r = int(v2_by_sd[sd_v]["cascade_state"][jr_i])
                    pol_r = (
                        "ORX1_Wait3R_SD2_Ref"
                        if (st_r == CSV2_3_EARLY_T1_ORBIT_LEAD or (st_r == CSV2_5_BRIDGE_60120_T25 and not is_swing_tf))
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

            for em_rs in ENTRY_MODELS_7:
                s_tf = tf_streams[em_rs]
                if not s_tf:
                    continue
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
                        pool_same = pools[("Pure2", sd_val)]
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
        "design_bars_9tf": int(design_bars_9tf),
        "evo_m0_records": evo_m0_records,
        "model_records": model_records,
        "gate2_rows": gate2_rows,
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


def _aggregate_gate2_rows(rows: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for scope_k, pred in (
        ("All_8TF_5m_1d", lambda r: True),
        ("Core_15m_1d", lambda r: r["tf"] in set(TFS_CORE6)),
        ("Swing_60m_1d", lambda r: r["tf"] in set(TFS_SWING4)),
        ("Early_T1_Only_8TF", lambda r: bool(r["is_t1"])),
        ("MidBridge_Only_8TF", lambda r: not bool(r["is_t1"])),
    ):
        out[scope_k] = {}
        sub_s = [r for r in rows if pred(r)]
        for em in ENTRY_MODELS_7:
            er = [r for r in sub_s if r["em"] == em]
            if not er:
                out[scope_k][em] = {"n": 0, "ret20_2t": 0.0, "h1": 0.0, "h2": 0.0, "dedup20": 0.0}
                continue
            vals = [float(r["ret20_2t"]) for r in er]
            h1_v = [float(r["ret20_2t"]) for r in er if r["year_bucket"] == "H1_2025"]
            h2_v = [float(r["ret20_2t"]) for r in er if r["year_bucket"] == "H2_2026"]
            by_b: Dict[Tuple[str, str, int], List[Dict[str, Any]]] = {}
            for r in er:
                by_b.setdefault((r["sym"], r["tf"], int(r["side"])), []).append(r)
            ded_v: List[float] = []
            for grp in by_b.values():
                grp.sort(key=lambda x: int(x["j_loc"]))
                last_j = -999999
                for r in grp:
                    if int(r["j_loc"]) - last_j >= 20:
                        ded_v.append(float(r["ret20_2t"]))
                        last_j = int(r["j_loc"])
            out[scope_k][em] = {
                "n": len(vals),
                "ret20_2t": round(sum(vals) / len(vals), 4),
                "h1": round(sum(h1_v) / max(len(h1_v), 1), 4),
                "h2": round(sum(h2_v) / max(len(h2_v), 1), 4),
                "dedup20": round(sum(ded_v) / max(len(ded_v), 1), 4),
            }
    return out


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


def _eval_merged_dual_sleeve(
    acc_m0: Sequence[Dict[str, Any]],
    acc_mt_unit: Sequence[Dict[str, Any]],
    mt_weight: float,
    mt_cap_freebe: int,
) -> Dict[str, Any]:
    """Evaluate `M0 (Cap=8)` + `Sleeve` with exact peak-to-trough drawdown leg attribution."""
    scaled_mt = [
        {
            "sleeve": "MT",
            "exit_close_ts": int(e["exit_close_ts"]),
            "entry_close_ts": int(e["entry_close_ts"]),
            "year_bucket": str(e["year_bucket"]),
            "w_2t_r": float(mt_weight) * float(e["raw_2t_r"]),
            "w_d57_r": float(mt_weight) * float(e["raw_d57_r"]),
        }
        for e in acc_mt_unit
    ]
    merged = sorted(list(acc_m0) + scaled_mt, key=lambda d: (d["exit_close_ts"], d["entry_close_ts"]))

    risk_pct = float(r189.RISK_PCT_PER_TRADE) * 100.0
    cum_r = pk_r = mdd_r = 0.0
    cum_m0 = cum_mt = 0.0
    pk_m0 = pk_mt = 0.0
    pk_ts = DESIGN_START_TS
    dd_m0_contrib_r = dd_mt_contrib_r = 0.0
    dd_pk_ts = DESIGN_START_TS
    dd_tr_ts = DESIGN_START_TS

    for ev in merged:
        w2 = float(ev["w_2t_r"])
        cum_r += w2
        if ev["sleeve"] == "M0":
            cum_m0 += w2
        else:
            cum_mt += w2
        if cum_r >= pk_r:
            pk_r = cum_r
            pk_m0 = cum_m0
            pk_mt = cum_mt
            pk_ts = int(ev["exit_close_ts"])
        dd_cur = pk_r - cum_r
        if dd_cur > mdd_r:
            mdd_r = dd_cur
            dd_m0_contrib_r = pk_m0 - cum_m0
            dd_mt_contrib_r = pk_mt - cum_mt
            dd_pk_ts = pk_ts
            dd_tr_ts = int(ev["exit_close_ts"])

    net_2t = sum(x["w_2t_r"] for x in merged)
    net_d57 = sum(x["w_d57_r"] for x in merged)
    h1_2t = sum(x["w_2t_r"] for x in merged if x["year_bucket"] == "H1_2025")
    h2_2t = sum(x["w_2t_r"] for x in merged if x["year_bucket"] == "H2_2026")
    dd_pct = mdd_r * risk_pct
    span_yrs = max(0.05, float(CUTOFF_TS - DESIGN_START_TS) / (365.25 * 86400.0))
    ann_pct = (net_2t * risk_pct) / span_yrs
    eq15 = ann_pct * (15.0 / dd_pct) if dd_pct > 0.1 else ann_pct

    tz8 = dt.timezone(dt.timedelta(hours=8))
    pk_date = dt.datetime.fromtimestamp(dd_pk_ts, tz8).strftime("%Y-%m-%d")
    tr_date = dt.datetime.fromtimestamp(dd_tr_ts, tz8).strftime("%Y-%m-%d")

    return {
        "mt_weight_r": round(float(mt_weight), 2),
        "mt_cap_freebe": int(mt_cap_freebe),
        "max_total_unfree_r": round(float(PORTFOLIO_CAP_FREEBE) + float(mt_cap_freebe) * float(mt_weight), 2),
        "total_n": len(merged),
        "mt_accepted_n": len(scaled_mt),
        "net_2t_r": round(net_2t, 2),
        "net_d57_r": round(net_d57, 2),
        "h1_2t_r": round(h1_2t, 2),
        "h2_2t_r": round(h2_2t, 2),
        "max_dd_2t_pct": round(dd_pct, 2),
        "dd_m0_leg_pct": round(dd_m0_contrib_r * risk_pct, 2),
        "dd_mt_leg_pct": round(dd_mt_contrib_r * risk_pct, 2),
        "dd_peak_date": pk_date,
        "dd_trough_date": tr_date,
        "eq15_2t_pct": round(eq15, 2),
    }


def _compute_gate3_tables(
    evo_m0_records: Sequence[Dict[str, Any]],
    std_models: Dict[str, List[Dict[str, Any]]],
    rand_cells: Sequence[Dict[str, Any]],
    prec_models: Dict[str, List[Dict[str, Any]]],
) -> Dict[str, Any]:
    sh_gold_m0 = r189._k1_filter_shared_cross_tf([r for r in evo_m0_records if _is_gold_rec(r)], ROUTED_EK)
    sh_tb_m0 = r189._k1_filter_shared_cross_tf([r for r in evo_m0_records if not _is_gold_rec(r)], ROUTED_EK)
    m0_splitbook_cap8 = r227._simulate_account_portfolio(
        [("Gold", sh_gold_m0, ROUTED_EK, 1.0, 0), ("TierB", sh_tb_m0, ROUTED_EK, 0.5, 1)],
        cap_freebe=PORTFOLIO_CAP_FREEBE,
    )
    m0_indep = _summarize_trade_list(
        r189._filter_indep_tf_union(evo_m0_records, ROUTED_EK, TFS_8), ek=ROUTED_EK
    )
    acc_m0 = _accepted_sleeve_events(
        [("Gold", sh_gold_m0, ROUTED_EK, 1.0, 0), ("TierB", sh_tb_m0, ROUTED_EK, 0.5, 1)],
        PORTFOLIO_CAP_FREEBE,
        "M0",
    )

    scopes: Dict[str, Tuple[str, ...]] = {
        "All_8TF_5m_1d": TFS_8,
        "Core_15m_1d": TFS_CORE6,
        "Swing_60m_1d": TFS_SWING4,
    }

    # 1) Full 7 x 4 Factorial Matrix (+ Swing MidBridge models)
    factorial: Dict[str, Any] = {}
    for sc_name, sc_tfs in scopes.items():
        tf_set = set(sc_tfs)
        eval_ems = list(ENTRY_MODELS_7) + (list(SWING_MIDBRIDGE_MODELS) if sc_name == "Swing_60m_1d" else [])
        factorial[sc_name] = {}
        for em in eval_ems:
            sub_em = [r for r in std_models[em] if r["tf"] in tf_set]
            factorial[sc_name][em] = {}
            for xs in EXIT_SCHEMES_4:
                ind_kept = r189._filter_indep_tf_union(sub_em, xs, sc_tfs)
                sh_kept = r189._k1_filter_shared_cross_tf(sub_em, xs)
                ind_s = _summarize_trade_list(ind_kept, ek=xs)
                cap_s = r227._simulate_account_portfolio(
                    [("MidTrend", sh_kept, xs, 1.0, 0)], cap_freebe=PORTFOLIO_CAP_FREEBE
                )
                factorial[sc_name][em][xs] = {"indep_tf": ind_s, "standalone_cap8": cap_s}

        b_e0x0_cap = float(factorial[sc_name]["E0_FastS_Base"]["X0_Uniform_ORX6"]["standalone_cap8"]["net_2t_r"])
        b_e4x3_cap = float(factorial[sc_name]["E4_Inv_T1F2_MidFastS"]["X3_A1b_StateSwing_Routed"]["standalone_cap8"]["net_2t_r"])
        for em in eval_ems:
            e_x0_cap = float(factorial[sc_name][em]["X0_Uniform_ORX6"]["standalone_cap8"]["net_2t_r"])
            e_x1_cap = float(factorial[sc_name][em]["X1_Uniform_Wait3R_SD2"]["standalone_cap8"]["net_2t_r"])
            for xs in EXIT_SCHEMES_4:
                cm = factorial[sc_name][em][xs]["standalone_cap8"]
                cm["delta_vs_e0x0_2t_r"] = round(float(cm["net_2t_r"]) - b_e0x0_cap, 2)
                cm["delta_vs_e4x3_2t_r"] = round(float(cm["net_2t_r"]) - b_e4x3_cap, 2)
                cm["delta_exit_vs_x0_2t_r"] = round(float(cm["net_2t_r"]) - e_x0_cap, 2)
                cm["delta_exit_vs_x1_2t_r"] = round(float(cm["net_2t_r"]) - e_x1_cap, 2)

    # 2) Per-Timeframe Breakdown (`3m..1d`) under `X3_A1b_StateSwing_Routed`
    per_tf_x3: Dict[str, Any] = {}
    for tf in TFS_9:
        per_tf_x3[tf] = {}
        for em in ENTRY_MODELS_7:
            sub_tf = [r for r in std_models[em] if r["tf"] == tf]
            ind_tf = r189._filter_indep_tf_union(sub_tf, "X3_A1b_StateSwing_Routed", (tf,))
            per_tf_x3[tf][em] = _summarize_trade_list(ind_tf, ek="X3_A1b_StateSwing_Routed")

    # 3) 20-Seed Random Controls
    rand_diag: Dict[str, Any] = {}
    for sc_name, sc_tfs in scopes.items():
        rand_diag[sc_name] = {}
        for em_rs in ENTRY_MODELS_7:
            rand_diag[sc_name][em_rs] = {
                "X0_Uniform_ORX6": _aggregate_random_baseline(rand_cells, em_rs, "X0_Uniform_ORX6", sc_tfs),
                "X3_A1b_StateSwing_Routed": _aggregate_random_baseline(rand_cells, em_rs, "X3_A1b_StateSwing_Routed", sc_tfs),
            }

    # 4) Pre-Registered Sleeve Weight (`0.25..0.50R`) × Cap (`2,3,4`) Grid on `100万` Account
    b_m0_net = float(m0_splitbook_cap8["net_2t_r"])
    b_m0_h1 = float(m0_splitbook_cap8["h1_2t_r"])
    b_m0_h2 = float(m0_splitbook_cap8["h2_2t_r"])

    sleeve_grid: Dict[str, Any] = {}
    sleeve_candidates: List[Tuple[str, str, str]] = [
        ("Swing_60m_1d", "Ref_Static_MT3_T3", "X0_Uniform_ORX6"),
        ("Swing_60m_1d", "P3_E0_FastS_MidBridge", "X0_Uniform_ORX6"),
        ("Swing_60m_1d", "P3_E2_RTG_F2_MidBridge", "X0_Uniform_ORX6"),
        ("Swing_60m_1d", "P3_FS3_MidBridge_F1_F2", "X0_Uniform_ORX6"),
        ("Swing_60m_1d", "FS1_T1FastS_MidRTGF2", "X3_A1b_StateSwing_Routed"),
        ("Swing_60m_1d", "FS2_T1W1Lock_MidRTGF2", "X3_A1b_StateSwing_Routed"),
        ("Swing_60m_1d", "FS3_ThreeGear_FS_F1_F2", "X3_A1b_StateSwing_Routed"),
        ("Swing_60m_1d", "FS4_PreT3FastS_T3RTGF2", "X3_A1b_StateSwing_Routed"),
        ("Core_15m_1d", "E0_FastS_Base", "X3_A1b_StateSwing_Routed"),
        ("Core_15m_1d", "FS1_T1FastS_MidRTGF2", "X3_A1b_StateSwing_Routed"),
        ("Core_15m_1d", "FS3_ThreeGear_FS_F1_F2", "X3_A1b_StateSwing_Routed"),
        ("Core_15m_1d", "FS4_PreT3FastS_T3RTGF2", "X3_A1b_StateSwing_Routed"),
        ("All_8TF_5m_1d", "FS1_T1FastS_MidRTGF2", "X3_A1b_StateSwing_Routed"),
        ("All_8TF_5m_1d", "FS3_ThreeGear_FS_F1_F2", "X3_A1b_StateSwing_Routed"),
    ]
    for sc_s, em_s, xs_s in sleeve_candidates:
        tf_set_s = set(scopes[sc_s])
        sub_s = [r for r in std_models[em_s] if r["tf"] in tf_set_s]
        sh_s = r189._k1_filter_shared_cross_tf(sub_s, xs_s)
        for cap_mt in SLEEVE_CAPS_3:
            acc_mt_unit = _accepted_sleeve_events([("MidTrend", sh_s, xs_s, 1.0, 0)], cap_mt, "MT")
            for w_mt in SLEEVE_WEIGHTS_5:
                # Keep full 5-weight × 3-cap grid for Swing key sleeves, and Cap=3 × {0.30, 0.35, 0.50} for Core/All8TF
                if sc_s != "Swing_60m_1d" and not (cap_mt == 3 and w_mt in (0.30, 0.35, 0.50)):
                    continue
                ded = _eval_merged_dual_sleeve(acc_m0, acc_mt_unit, w_mt, cap_mt)
                ded["delta_vs_m0_2t_r"] = round(float(ded["net_2t_r"]) - b_m0_net, 2)
                ded["delta_h1_vs_m0_2t_r"] = round(float(ded["h1_2t_r"]) - b_m0_h1, 2)
                ded["delta_h2_vs_m0_2t_r"] = round(float(ded["h2_2t_r"]) - b_m0_h2, 2)
                w_lbl = f"{w_mt:.2f}R"
                sleeve_grid[f"{sc_s}|{em_s}|{xs_s}|Cap{cap_mt}|{w_lbl}"] = ded

    r247_ref_net = float(sleeve_grid["Swing_60m_1d|Ref_Static_MT3_T3|X0_Uniform_ORX6|Cap3|0.50R"]["net_2t_r"])
    for ded in sleeve_grid.values():
        ded["delta_vs_r247_mt3_050r_2t_r"] = round(float(ded["net_2t_r"]) - r247_ref_net, 2)

    # 5) D-79 Separate `AU + AG` Shared `K=1`
    precious_diag: Dict[str, Any] = {}
    for sc_name in ("Core_15m_1d", "Swing_60m_1d"):
        tf_set = set(scopes[sc_name])
        for em_p in ENTRY_MODELS_7:
            sub_p = [dict(t, sym="AU_AG_SHARED_D79") for t in prec_models[em_p] if t["tf"] in tf_set]
            for xs in ("X0_Uniform_ORX6", "X3_A1b_StateSwing_Routed"):
                sh_au_ag = r189._k1_filter_shared_cross_tf(sub_p, xs)
                precious_diag[f"{sc_name}|{em_p}|{xs}"] = _summarize_trade_list(sh_au_ag, ek=xs)

    return {
        "m0_evo2_v2_ref": {"indep_tf": m0_indep, "splitbook_shk1_cap8": m0_splitbook_cap8},
        "factorial": factorial,
        "per_tf_x3": per_tf_x3,
        "random_20seed": rand_diag,
        "sleeve_sizing_grid": sleeve_grid,
        "precious_d79_shared_k1": precious_diag,
    }


def _evaluate_verdicts(g3: Dict[str, Any]) -> Dict[str, Any]:
    fac = g3["factorial"]
    rand_d = g3["random_20seed"]
    sgrid = g3["sleeve_sizing_grid"]
    m0_eq15 = float(g3["m0_evo2_v2_ref"]["splitbook_shk1_cap8"]["eq15_2t_pct"])
    r247_eq15 = float(sgrid["Swing_60m_1d|Ref_Static_MT3_T3|X0_Uniform_ORX6|Cap3|0.50R"]["eq15_2t_pct"])

    # H_FS1_Beats_Inverted_E4: FS1 × X3_A1b beats E4_Inv × X3_A1b on BOTH Cap8 Net 2t R and Eq15% in ALL 3 scopes, H1>0 & H2>0
    fs1_beat_scopes: List[str] = []
    for sc in ("All_8TF_5m_1d", "Core_15m_1d", "Swing_60m_1d"):
        c_e4 = fac[sc]["E4_Inv_T1F2_MidFastS"]["X3_A1b_StateSwing_Routed"]["standalone_cap8"]
        c_fs1 = fac[sc]["FS1_T1FastS_MidRTGF2"]["X3_A1b_StateSwing_Routed"]["standalone_cap8"]
        i_fs1 = fac[sc]["FS1_T1FastS_MidRTGF2"]["X3_A1b_StateSwing_Routed"]["indep_tf"]
        if (
            float(c_fs1["net_2t_r"]) > float(c_e4["net_2t_r"])
            and float(c_fs1["eq15_2t_pct"]) > float(c_e4["eq15_2t_pct"])
            and float(i_fs1["h1_2t_r"]) > 0.0
            and float(i_fs1["h2_2t_r"]) > 0.0
        ):
            fs1_beat_scopes.append(sc)

    # H_FS2_RiskAdjusted_Dominates_PureE2_On_Core: On Core_15m_1d, >=1 FS1..FS4 under X2 or X3 beats E0×X3 on Net R
    # AND beats E2×X3 on BOTH lower MaxDD% and higher Eq15%
    core_dom_cells: List[str] = []
    e0_core_net = float(fac["Core_15m_1d"]["E0_FastS_Base"]["X3_A1b_StateSwing_Routed"]["standalone_cap8"]["net_2t_r"])
    e2_core_dd = float(fac["Core_15m_1d"]["E2_RTG_F2_TwoBar"]["X3_A1b_StateSwing_Routed"]["standalone_cap8"]["max_dd_2t_pct"])
    e2_core_eq = float(fac["Core_15m_1d"]["E2_RTG_F2_TwoBar"]["X3_A1b_StateSwing_Routed"]["standalone_cap8"]["eq15_2t_pct"])
    for em in ("FS1_T1FastS_MidRTGF2", "FS2_T1W1Lock_MidRTGF2", "FS3_ThreeGear_FS_F1_F2", "FS4_PreT3FastS_T3RTGF2"):
        for xs in ("X2_A1a_StateOnly_Routed", "X3_A1b_StateSwing_Routed"):
            cm = fac["Core_15m_1d"][em][xs]["standalone_cap8"]
            if (
                float(cm["net_2t_r"]) > e0_core_net
                and float(cm["max_dd_2t_pct"]) < e2_core_dd
                and float(cm["eq15_2t_pct"]) > e2_core_eq
            ):
                core_dom_cells.append(f"{em}|{xs}")

    # H_FS_SameGate_Random_Audit: Narrows SameGate gap vs E4_Inv × X3 in all 3 scopes AND flips ΔSameGate > 0 in >=1 cell
    fs_narrow_count = 0
    fs_pos_rand_cells: List[str] = []
    for sc in ("All_8TF_5m_1d", "Core_15m_1d", "Swing_60m_1d"):
        d_e4 = float(rand_d[sc]["E4_Inv_T1F2_MidFastS"]["X3_A1b_StateSwing_Routed"]["delta_rand_avg_2t_r"])
        any_narrow_sc = False
        for em in ("FS1_T1FastS_MidRTGF2", "FS2_T1W1Lock_MidRTGF2", "FS3_ThreeGear_FS_F1_F2", "FS4_PreT3FastS_T3RTGF2"):
            dm = float(rand_d[sc][em]["X3_A1b_StateSwing_Routed"]["delta_rand_avg_2t_r"])
            if dm > d_e4:
                any_narrow_sc = True
            if dm > 0.0:
                fs_pos_rand_cells.append(f"{sc}|{em}|X3_A1b")
        if any_narrow_sc:
            fs_narrow_count += 1

    # H_Sleeve_100W_Passes_1850DD_And_Beats_Run247: Under pre-specified 0.30R or 0.35R at Cap=3,
    # MaxDD <= 18.50%, Net 2t > 415.00R, ΔH1>0, ΔH2>0, and Eq15% > max(M0, Run247)
    sleeve_pass_keys: List[str] = []
    eq_bar = max(m0_eq15, r247_eq15)
    for k_s, ded in sgrid.items():
        if "|Cap3|" not in k_s or "Ref_Static_MT3_T3" in k_s:
            continue
        if not (k_s.endswith("|0.30R") or k_s.endswith("|0.35R")):
            continue
        if (
            float(ded["max_dd_2t_pct"]) <= 18.50
            and float(ded["net_2t_r"]) > 415.00
            and float(ded["delta_h1_vs_m0_2t_r"]) > 0.0
            and float(ded["delta_h2_vs_m0_2t_r"]) > 0.0
            and float(ded["eq15_2t_pct"]) > eq_bar
        ):
            sleeve_pass_keys.append(k_s)

    return {
        "H_FS1_Beats_Inverted_E4": "PASS" if len(fs1_beat_scopes) == 3 else "FAIL",
        "H_FS1_beat_scopes": fs1_beat_scopes,
        "H_FS2_RiskAdjusted_Dominates_PureE2_On_Core": "PASS" if len(core_dom_cells) > 0 else "FAIL",
        "H_FS2_core_dom_cells": core_dom_cells,
        "H_FS_SameGate_Random_Audit": "PASS" if (fs_narrow_count == 3 and len(fs_pos_rand_cells) > 0) else "FAIL",
        "H_FS_narrowed_scopes_count": fs_narrow_count,
        "H_FS_pos_rand_cells": fs_pos_rand_cells,
        "H_Sleeve_100W_Passes_1850DD_And_Beats_Run247": "PASS" if len(sleeve_pass_keys) > 0 else "FAIL",
        "H_Sleeve_pass_keys": sleeve_pass_keys,
    }


def _render_report(res: Dict[str, Any]) -> str:
    p0 = res["p0_checks"]
    g1 = res["gate1_anchor_audit"]
    g2 = res["gate2_ret20"]
    g3 = res["gate3"]
    v = res["verdicts"]
    m0_ref = g3["m0_evo2_v2_ref"]["splitbook_shk1_cap8"]
    m0_ind = g3["m0_evo2_v2_ref"]["indep_tf"]

    lines: List[str] = []
    lines.append(f"# Run {res['run_id']} Report: Forward Stage Specialization (`FS1..FS4`) × `A1` Exit Routing & `0.30R~0.35R` Sleeve Sizing (`Design_2025_2026 ONLY`)")
    lines.append("")
    lines.append("## 1. Executive Verdicts, Constitutional Caveats & P0 Integrity")
    lines.append(
        f"- **Data Window**: `{res['design_start']} .. {res['data_cutoff']}` (`15` standard Tianqin index contracts + `2` precious `au/ag` `D_79` ledger, "
        f"`total_bars_9tf = {res['total_bars_9tf']}`, `Val_Look = {res['val_look']}`, `MT4_Look = {res['mt4_look']}`, runtime `{res['elapsed_sec']}s`)."
    )
    lines.append(
        f"- **Pre_Registered Verdicts**: **`H_FS1_Beats_Inverted_E4 = {v['H_FS1_Beats_Inverted_E4']}`** (`{len(v['H_FS1_beat_scopes'])}/3` scopes) · "
        f"**`H_FS2_RiskAdjusted_Dominates_PureE2_On_Core = {v['H_FS2_RiskAdjusted_Dominates_PureE2_On_Core']}`** (`{len(v['H_FS2_core_dom_cells'])}` cells) · "
        f"**`H_FS_SameGate_Random_Audit = {v['H_FS_SameGate_Random_Audit']}`** (`{v['H_FS_narrowed_scopes_count']}/3` narrowed, `{len(v['H_FS_pos_rand_cells'])}` pos) · "
        f"**`H_Sleeve_100W_Passes_1850DD_And_Beats_Run247 = {v['H_Sleeve_100W_Passes_1850DD_And_Beats_Run247']}`** (`{len(v['H_Sleeve_pass_keys'])}` configs)."
    )
    lines.append(
        "- **Constitutional Risk Disclosure (`AGENTS.md`)**: Historical sleeve weight scaling (`0.25R..0.50R`) is a risk-budget allocation comparison "
        "(capping maximum concurrent unfree sleeve risk at `Cap_MT × w_mt`); historical `MaxDD <= 18.50%` does not guarantee identical future drawdown."
    )
    lines.append(
        f"- **P0 & Frozen SHA12**: `p0_all_pass = {p0['p0_all_pass']}`, `frozen_count = {p0['frozen_count']}`, "
        f"`core_v1 = {p0['core_v1_tests_ran']}`, `module_and_strategy_tests = {p0['module_and_strategy_tests_ran']}`, "
        f"`strategy_worker_parity_ok = {p0['strategy_worker_parity_ok']}`, `big_ma_modules_loaded = {p0['big_ma_modules_loaded']}`."
    )
    for k_sha, v_sha in p0["sha12"].items():
        lines.append(f"  - `{k_sha}`: `{v_sha}`")
    lines.append(
        f"- **Exact `0.00R` Frozen Baseline Reconciliation**: `M0_Evo2_V2_Base` `SplitBook_ShK1_Cap8 = {m0_ref['net_2t_r']}R` "
        f"(`MaxDD = {m0_ref['max_dd_2t_pct']}%`, `Eq15 = {m0_ref['eq15_2t_pct']}%`, `IndepTF = {m0_ind['sum_2t_r']}R`, `{m0_ind['n']}t`); "
        f"`Run 251` `E2×X0 All8TF Cap8 = {g3['factorial']['All_8TF_5m_1d']['E2_RTG_F2_TwoBar']['X0_Uniform_ORX6']['standalone_cap8']['net_2t_r']}R`, "
        f"`Core E0×X2 Cap8 = {g3['factorial']['Core_15m_1d']['E0_FastS_Base']['X2_A1a_StateOnly_Routed']['standalone_cap8']['net_2t_r']}R`, "
        f"`Swing P3_E2×X0 Cap8 = {g3['factorial']['Swing_60m_1d']['P3_E2_RTG_F2_MidBridge']['X0_Uniform_ORX6']['standalone_cap8']['net_2t_r']}R`."
    )
    lines.append("")

    lines.append("## 2. Gate 1 Anchor Trade_Off (`6` Cascade/Genesis Windows + `13` `STR_V2_0015` Orbit Samples)")
    s13 = g1["samples_13_in_window_entry_hits"]
    lines.append(
        f"- **`13` `STR_V2_0015` In_Window Entry Hits**: `E0_FastS = {s13['E0_FastS']}/13`, `E2_RTG_F2 = {s13['E2_RTG_F2']}/13`, "
        f"`FS1 = {s13['FS1']}/13`, `FS2 = {s13['FS2']}/13`, `FS3 = {s13['FS3']}/13`, `FS4 = {s13['FS4']}/13`."
    )
    lines.append("")
    lines.append("| Anchor | Sym TF | `E0_FastS` (`A1b`) | `E2_RTG_F2` (`A1b`) | `FS1` (`A1b`) | `FS2_W1Lock` (`A1b`) | `FS3_3Gear` (`A1b`) | `FS4_PreT3FS` (`A1b`) |")
    lines.append("|---|---|---:|---:|---:|---:|---:|---:|")
    for a in g1["anchors_6"]:
        e0, e2, f1, f2, f3, f4 = a["E0_FastS"], a["E2_RTG_F2"], a["FS1"], a["FS2"], a["FS3"], a["FS4"]
        lines.append(
            f"| `{a['tag']}` | `{a['sym_clean']} {a['tf']}` | "
            f"`{e0['entry_dt']}` (`{e0['a1b_2t_r']}R`) | `{e2['entry_dt']}` (`{e2['a1b_2t_r']}R`) | "
            f"`{f1['entry_dt']}` (`{f1['a1b_2t_r']}R`) | **`{f2['entry_dt']}`** (**`{f2['a1b_2t_r']}R`**) | "
            f"`{f3['entry_dt']}` (`{f3['a1b_2t_r']}R`) | `{f4['entry_dt']}` (`{f4['a1b_2t_r']}R`) |"
        )
    lines.append("")

    lines.append("## 3. Gate 2 Raw `20`_Bar `ret20_2t` Distribution Check (`M_Pure2_HiSNR15`)")
    lines.append("| Scope | Entry Model | N | Mean `ret20_2t` | `H1_2025` | `H2_2026` | `Dedup20` Mean |")
    lines.append("|---|---|---:|---:|---:|---:|---:|")
    for sc_g2, g2_map in g2.items():
        for em in ENTRY_MODELS_7:
            r2 = g2_map[em]
            lines.append(
                f"| `{sc_g2}` | `{em}` | {r2['n']} | **`{r2['ret20_2t']}R`** | `{r2['h1']}R` | `{r2['h2']}R` | `{r2['dedup20']}R` |"
            )
    lines.append("")

    lines.append("## 4. Gate 3 Full `7 × 4` Factorial Matrix (`FS1..FS4` vs `E0 / E2 / E4_Inv`)")
    for sc_name in ("All_8TF_5m_1d", "Core_15m_1d", "Swing_60m_1d"):
        lines.append(f"### Factorial `{sc_name}`")
        lines.append("| Entry Model | Exit Scheme | `Indep` N (`WR%`) | `Indep` Sum `2t` (`H1 / H2`) | `Opp` `2t` | `Cap8` N | `Cap8` Net `2t` (`ΔE4X3`) | `ΔExit` vs `X0` / `X1` | `Cap8` `PF / MaxDD% / Eq15%` |")
        lines.append("|---|---|---:|---:|---:|---:|---:|---:|---:|")
        for em, em_map in g3["factorial"][sc_name].items():
            for xs in EXIT_SCHEMES_4:
                im = em_map[xs]["indep_tf"]
                cm = em_map[xs]["standalone_cap8"]
                lines.append(
                    f"| `{em}` | `{xs}` | {im['n']} (`{im['wr_2t_pct']}%`) | "
                    f"`{im['sum_2t_r']}R` (`{im['h1_2t_r']}R / {im['h2_2t_r']}R`) | `{im['opp_orx6_sum_2t_r']}R` | "
                    f"{cm['n']} | **`{cm['net_2t_r']}R`** (`{cm['delta_vs_e4x3_2t_r']}R`) | "
                    f"`{cm['delta_exit_vs_x0_2t_r']}R` / `{cm['delta_exit_vs_x1_2t_r']}R` | "
                    f"`{cm['pf_2t']} / {cm['max_dd_2t_pct']}% / {cm['eq15_2t_pct']}%` |"
                )
        lines.append("")

    lines.append("## 5. Per_Timeframe Breakdown (`3m..1d`) under `X3_A1b_StateSwing_Routed`")
    lines.append("| TF | `E0_FastS` | `E2_RTG_F2` | `E4_Inv` | `FS1_Bridge` | `FS2_W1Lock` | `FS3_3Gear` | `FS4_PreT3FS` |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|")
    for tf in TFS_9:
        rt = g3["per_tf_x3"][tf]
        cells_tf = [f"{rt[m]['n']} (`{rt[m]['sum_2t_r']}R`)" for m in ENTRY_MODELS_7]
        lines.append(f"| `{tf}` | " + " | ".join(cells_tf) + " |")
    lines.append("")

    lines.append("## 6. `20`_Seed `K=1` Unconditional & Same_Gate Random Controls (`X0_ORX6` vs `X3_A1b`)")
    lines.append("| Scope | Entry Model | Exit | N | `ΔUncond` Avg (`Beats/20`) | `SameGate` Avg (`Sum`) | **`ΔSameGate` Avg** (`ΔSum`) | `SameGate` `Beats/20` | Pos `Sym×TF` |")
    lines.append("|---|---|---|---:|---:|---:|---:|---:|---:|")
    for sc_name in ("All_8TF_5m_1d", "Core_15m_1d", "Swing_60m_1d"):
        for em_rs in ENTRY_MODELS_7:
            for xs in ("X0_Uniform_ORX6", "X3_A1b_StateSwing_Routed"):
                rd = g3["random_20seed"][sc_name][em_rs][xs]
                lines.append(
                    f"| `{sc_name}` | `{em_rs}` | `{xs}` | {rd['rand_n']} | "
                    f"`{rd['delta_uncond_avg_2t_r']}R` (`{rd['uncond_beat_seeds']}/20`) | "
                    f"`{rd['rand_avg_2t_r']}R` (`{rd['rand_sum_2t_r']}R`) | "
                    f"**`{rd['delta_rand_avg_2t_r']}R`** (`{rd['delta_rand_sum_2t_r']}R`) | "
                    f"`{rd['beat_seeds']}/20` | `{rd['pos_delta_sym_tf_cells']}/{rd['active_sym_tf_cells']}` |"
                )
    lines.append("")

    lines.append(f"## 7. `D_72` Account Portfolio Sleeve Sizing Grid (`{res['initial_capital_rmb']} RMB`: `M0 Cap=8` + Sleeve `w_mt × Cap_MT`) & Peak_to_Trough DD Attribution")
    lines.append("| Key (`Scope|Model|Exit|Cap|Weight`) | Max Unfree `R` | Total N (`MT_N`) | Net `2t` (`D57`) | `ΔM0` / `ΔRun247` | `ΔH1 / ΔH2` | `MaxDD%` (`M0`+`MT` Leg, Window) | `Eq15%` |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|")
    for k_s, ded in g3["sleeve_sizing_grid"].items():
        lines.append(
            f"| `{k_s}` | `{ded['max_total_unfree_r']}R` | {ded['total_n']} ({ded['mt_accepted_n']}) | "
            f"**`{ded['net_2t_r']}R`** (`{ded['net_d57_r']}R`) | `{ded['delta_vs_m0_2t_r']}R` / `{ded['delta_vs_r247_mt3_050r_2t_r']}R` | "
            f"`{ded['delta_h1_vs_m0_2t_r']}R / {ded['delta_h2_vs_m0_2t_r']}R` | "
            f"**`{ded['max_dd_2t_pct']}%`** (`{ded['dd_m0_leg_pct']}%`+`{ded['dd_mt_leg_pct']}%`, `{ded['dd_peak_date']} to {ded['dd_trough_date']}`) | "
            f"**`{ded['eq15_2t_pct']}%`** |"
        )
    lines.append("")

    lines.append("### `D_79` Separate `AU+AG` Shared `K=1`")
    lines.append("| Key | N | WR% | Avg `2t` | Sum `2t` (`D57`) | `H1 / H2` | `PF / MaxDD_R` |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|")
    for k_p, pm in g3["precious_d79_shared_k1"].items():
        lines.append(
            f"| `{k_p}` | {pm['n']} | `{pm['wr_2t_pct']}%` | `{pm['avg_2t_r']}R` | "
            f"`{pm['sum_2t_r']}R` (`{pm['sum_d57_r']}R`) | `{pm['h1_2t_r']}R / {pm['h2_2t_r']}R` | "
            f"`{pm['pf_2t']} / {pm['max_dd_2t_r']}R` |"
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
    gate1_res = run_gate1_anchor_audit(cost_table)

    syms_u15 = UNIVERSE_15[:2] if args.smoke else UNIVERSE_15
    syms_p2 = PRECIOUS_2[:1] if args.smoke else PRECIOUS_2
    tasks = [(s, cost_table, True) for s in syms_u15] + [(s, cost_table, False) for s in syms_p2]

    n_workers = min(8, max(1, (os.cpu_count() or 4)))
    ctx_mp = mp.get_context("spawn")
    with ctx_mp.Pool(processes=n_workers) as pool:
        worker_outs = pool.map(_process_symbol_worker, tasks)

    u15_set = set(syms_u15)
    all_keys = set(ENTRY_MODELS_7) | set(SWING_MIDBRIDGE_MODELS)
    evo_m0_all: List[Dict[str, Any]] = []
    std_models_all: Dict[str, List[Dict[str, Any]]] = {k: [] for k in all_keys}
    prec_models_all: Dict[str, List[Dict[str, Any]]] = {k: [] for k in all_keys}
    gate2_all: List[Dict[str, Any]] = []
    rand_cells_all: List[Dict[str, Any]] = []
    total_bars_9tf = 0
    max_close_ts = 0

    for out in worker_outs:
        max_close_ts = max(max_close_ts, int(out["max_loaded_close_ts"]))
        if out["sym"] in u15_set:
            total_bars_9tf += int(out["design_bars_9tf"])
            evo_m0_all.extend(out["evo_m0_records"])
            for k_m, recs_m in out["model_records"].items():
                std_models_all[k_m].extend(recs_m)
            gate2_all.extend(out["gate2_rows"])
            rand_cells_all.extend(out["rand_cells"])
        else:
            for k_m, recs_m in out["model_records"].items():
                prec_models_all[k_m].extend(recs_m)

    assert max_close_ts <= CUTOFF_TS, f"Cutoff violation: {max_close_ts} > {CUTOFF_TS}"

    gate2_res = _aggregate_gate2_rows(gate2_all)
    gate3_res = _compute_gate3_tables(evo_m0_all, std_models_all, rand_cells_all, prec_models_all)

    if not args.smoke:
        got_m0 = float(gate3_res["m0_evo2_v2_ref"]["splitbook_shk1_cap8"]["net_2t_r"])
        assert abs(got_m0 - 361.34) < 1e-6, f"M0 reconciliation failed: {got_m0}"
        got_r251_e2 = float(gate3_res["factorial"]["All_8TF_5m_1d"]["E2_RTG_F2_TwoBar"]["X0_Uniform_ORX6"]["standalone_cap8"]["net_2t_r"])
        assert abs(got_r251_e2 - 357.45) < 1e-6, f"Run 251 E2×X0 All8TF reconciliation failed: {got_r251_e2}"
        got_r251_a1 = float(gate3_res["factorial"]["Core_15m_1d"]["E0_FastS_Base"]["X2_A1a_StateOnly_Routed"]["standalone_cap8"]["net_2t_r"])
        assert abs(got_r251_a1 - 154.28) < 1e-6, f"Run 251 Core E0×X2 reconciliation failed: {got_r251_a1}"
        got_r251_p3 = float(gate3_res["sleeve_sizing_grid"]["Swing_60m_1d|P3_E2_RTG_F2_MidBridge|X0_Uniform_ORX6|Cap3|0.50R"]["net_2t_r"])
        assert abs(got_r251_p3 - 448.90) < 1e-6, f"Run 251 P3_E2 0.50R sleeve reconciliation failed: {got_r251_p3}"

    verdicts = _evaluate_verdicts(gate3_res)
    elapsed_sec = round(time.time() - t0_wall, 2)

    result_obj: Dict[str, Any] = {
        "run_id": RUN_ID,
        "smoke": bool(args.smoke),
        "design_start": DESIGN_START,
        "data_cutoff": DATA_CUTOFF,
        "val_look": 0,
        "mt4_look": 0,
        "initial_capital_rmb": INITIAL_CAPITAL_RMB,
        "meta_report_constants": [0, 0.0, 0.25, 0.30, 0.35, 0.40, 0.50, 1, 2, 3, 4, 5, 6, 7, 8, 9, 13, 15, 18.50, 20, 24],
        "total_bars_9tf": int(total_bars_9tf),
        "max_loaded_close_ts": int(max_close_ts),
        "elapsed_sec": elapsed_sec,
        "p0_checks": p0_res,
        "gate1_anchor_audit": gate1_res,
        "gate2_ret20": gate2_res,
        "gate3": gate3_res,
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
    manifest_path = RUN_DIR / "samples_manifest.json"

    result_obj["report_num_verify"] = bool(ok_verify)
    result_obj["report_missing_numbers"] = list(missing_nums)
    res_path.write_text(json.dumps(result_obj, indent=2, ensure_ascii=False), encoding="utf-8")
    rep_path.write_text(rep_md, encoding="utf-8")

    manifest_obj = {
        "run_id": RUN_ID,
        "created_at": "2026-11-28",
        "positive_samples": [f"STR-V2-0015/{s}" for s in ALL_13_SAMPLES],
        "evolution_and_genesis_anchors": [a["tag"] for a in gate1_res["anchors_6"]],
        "hard_negatives": [
            "SHFE.sn2612P350000:3m:2026-11-05 09:00~09:36 (WeakWave1_0900)",
            "9 pre-ignition sideways chop boxes (645 bars)",
        ],
        "judgments": "strategy-research-v2/MR-模型复盘/judgments.jsonl",
        "formula_entry": {
            "strategy_recipe": "quant_lib/strategies/midtrend_cascade_v2_stage_spec_v1.py",
            "atomic_entries": [
                "quant_lib/entries/midtrend_orbit_scurve/midtrend_fast_s_v1.py",
                "quant_lib/entries/midtrend_orbit_scurve/rail_touch_goodk_v1.py",
            ],
            "regime_orchestrator": "quant_lib/regimes/ma_cascade_progression_fsm/ma_cascade_v2.py",
            "exit_module": "quant_lib/exits/orbit_rail_exit/orbit_rail_exit_v2.py",
        },
        "review_queues": [],
    }
    manifest_path.write_text(json.dumps(manifest_obj, indent=2, ensure_ascii=False), encoding="utf-8")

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
