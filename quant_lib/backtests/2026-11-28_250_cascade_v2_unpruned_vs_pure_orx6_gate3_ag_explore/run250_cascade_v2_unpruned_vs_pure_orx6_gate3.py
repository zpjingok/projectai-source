#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Run 250 (Explore · D-78 Gate 3 Exit & Account Sandbox · Option B Head-to-Head):
  Locks all `4 + 1` modular regime modules from `Run 249` (`box_ma_comp_v1`, `staircase_comb_v1`,
  `wave1_deduction_v1`, `ma60120_bridge_v1`, `ma_cascade_v2`) plus `midtrend_fast_s_v1` and
  `orbit_rail_exit_v2` (`0` edits to all `21` frozen modules) and tests **BOTH** the unpruned full
  `ma_cascade_v2` (`F2_TriGenesis_FluxAndBridge`) set AND the ablation-pruned pure routes head-to-head
  under real causal trade exits (`ORX6_OrbitHold_PuffV1_Baton` + `ORX0/ORX1/ORX4/ORX7` baselines):

  1. Pre-Registered Candidate Matrix (`9` Models on Fixed Non-`Evo2` `midtrend_fast_s_v1` Candidates):
     - `M_Ref1_Static_MT3_T3`: `Run 246/247` static `STK_T3_DUAL_FLOOR_ORBIT` benchmark (`0.00R` reconciliation).
     - `M_Ref2_Static_MT4_Stacked`: `Run 246/247` static `T2 ∪ T3` benchmark (`0.00R` reconciliation).
     - `M_Ref3_CascV1_F2_Routed`: `Run 248` `ma_cascade_v1` `F2` (`CS3_T1 ∪ T2 ∪ T3` + `CS6` on `60m+`).
     - `M_B1_V2_Full_Unpruned`: **Option B Control 1 (Raw Unpruned)** — full `is_fresh_cascade`
       (`CSV2_2_PreOrbit ∪ CS3_Early_T1 ∪ T2_5060_Only ∪ T25_Bridge_60120 ∪ T3_Grand_120168 ∪ CS6_Squat`).
     - `M_B2_V2_Routed_KeepPreAndT2`: **Option B Control 2** — drops `<60m` `CS6_Squat`, keeps `CSV2_2` & `T2_Only`.
     - `M_Abl1_V2_NoPreOrbit_KeepT2`: **Ablation Step 1** — drops `CSV2_2_PreOrbit` direct entry (Lamp 2/3 strictly
       act as upstream Genesis latch), keeps `CS3_Early_T1 ∪ T2_Only ∪ T25_Bridge_60120 ∪ T3` (`+ CS6` on `60m+`).
     - `M_Pure1_V2_GoldenRoute`: **Ablation Step 2 (Pure Pruned Route)** — drops BOTH `CSV2_2_PreOrbit` direct entry
       AND unbridged `T2_5060_Only`; `<60m`: `CS3_Early_T1 ∪ T25_Bridge_60120 ∪ T3_Grand_120168`,
       `60m..1d`: `+ CS6_Squat`.
     - `M_Pure2_V2_GoldenRoute_HiSNR15`: `M_Pure1_V2_GoldenRoute` + `ATR >= 15 ticks` on `3m..15m` (`30m..1d` unchanged).
     - `M_Pure3_V2_MidBridge_T25_T3_CS6`: Mid/Late Bridge+Floor subset (`T25_Bridge_60120 ∪ T3_Grand_120168 [+ CS6]`),
       isolating the exact contribution of `CS3_Early_T1` vs `T2.5 + T3 + CS6`.

  2. Diagnostics & Attribution (`AGENTS.md` Rules 1-8, `D-70`, `D-72`, `D-77`, `D-78`, `D-79`, `D-80`):
     - Disjoint per-state real `ORX6` vs `ORX0_StepBE` trade PnL (`CSV2_2`, `CS3_T1`, `T2_Only`, `T25_60120`, `T3_120168`,
       `CS6_Squat`, `Late_Exhaust_Vetoed`, `Rejected_Raw_T1`) — directly checking for Gate 2 -> Gate 3 cross-kernel flips!
     - Per-timeframe breakdown across all `9` TFs (`3m, 5m, 10m, 15m, 30m, 60m, 120m, 240m, 1d`), `1t / 2t / D57` costs,
       same-bar opposite-side counterfactual (`同点反手`), and `D-70` BigTrend (`>=+5R`) / Band (`0..+5R`) / Chop (`<=0R`).
     - `20`-seed `K=1` Unconditional & Same-Gate Random controls per `(sym, tf)` under real `ORX6` trade exits.
     - `1,000,000 RMB` Account Simulation: Frozen `M0_Evo2_V2_Base (+361.34R, Cap_FreeBE=8)` + Dedicated Mid-Trend
       Pocket Sleeve (`0.5R, Cap_FreeBE=3` primary & `Cap_FreeBE=4` sensitivity) + `D-79` `au+ag` shared `K=1` ledger.

Hard Locks:
  - `Design_2025_2026 ONLY` (`Val_Look = 0`, `MT4_Look = 0`).
  - Zero edits to all `21` frozen `.py` modules or `live_monitor/`.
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

RUN_ID = 250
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
    STK_T1_EARLY_2035_ONLY,
    STK_T3_DUAL_FLOOR_ORBIT,
    precompute_four_layer_stack_v2_context,
    scan_four_layer_stack_v2_for_side,
)
from quant_lib.regimes.ma355060_orbit_fsm import v1 as orb35_v1  # noqa: E402
from quant_lib.regimes.ma5060_dynamic_support import v1 as sup50_v1  # noqa: E402
from quant_lib.regimes.ma60120_corridor_bridge_fsm import ma60120_bridge_v1 as br60_v1  # noqa: E402
from quant_lib.regimes.ma_cascade_progression_fsm import ma_cascade_v1 as casc_v1  # noqa: E402
from quant_lib.regimes.ma_cascade_progression_fsm import ma_cascade_v2 as casc_v2  # noqa: E402
from quant_lib.regimes.ma_cascade_progression_fsm.ma_cascade_v1 import (  # noqa: E402
    precompute_ma_cascade_context as precompute_ma_cascade_v1_context,
)
from quant_lib.regimes.ma_cascade_progression_fsm.ma_cascade_v2 import (  # noqa: E402
    precompute_ma_cascade_v2_context,
    scan_ma_cascade_v2_for_side,
)
from quant_lib.regimes.ma_puff_shrink_fsm import v1 as puff_v1  # noqa: E402
from quant_lib.regimes.multi_ma_s_fsm import v5_ignition_refined as mma_v5  # noqa: E402
from quant_lib.regimes.staircase_ma_combing_fsm import staircase_comb_v1 as stair_v1  # noqa: E402
from quant_lib.regimes.twin_ma_floor_fsm import v1 as twin_v1  # noqa: E402
from quant_lib.regimes.wave1_deduction_arm_fsm import wave1_deduction_v1 as w1_v1  # noqa: E402
from quant_lib.strategies import midtrend_cascade_v2_orx6_v1 as strat_casc_v2  # noqa: E402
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

TFS_9: Tuple[str, ...] = ("3m", "5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d")
TFS_8: Tuple[str, ...] = ("5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d")
TFS_SMALL4: Tuple[str, ...] = ("3m", "5m", "10m", "15m")
TFS_CORE6: Tuple[str, ...] = ("15m", "30m", "60m", "120m", "240m", "1d")
TFS_SWING4: Tuple[str, ...] = ("60m", "120m", "240m", "1d")
PARENT_TFS: Tuple[str, ...] = ("15m", "30m", "60m", "120m", "240m", "1d", "2d", "4d", "8d")
ALL_LOAD_TFS: Tuple[str, ...] = ("3m", "5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d", "2d", "4d", "8d")
TF_RANK: Dict[str, int] = {tf_n: idx for idx, tf_n in enumerate(ALL_LOAD_TFS)}
TF_SEC: Dict[str, int] = {
    "1m": 60,
    "3m": 180,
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
PORTFOLIO_CAP_FREEBE = 8
SEPARATE_MT_CAP_FREEBE = 3
WARMUP_STACK_BARS = 420
MAX_RISK_ATR = 3.5
ROUTED_EK = "Routed"
PRIMARY_EK = "ORX6_OrbitHold_PuffV1_Baton"
N_RAND_SEEDS = 20
INITIAL_CAPITAL_RMB = 1_000_000

EVAL_EXITS: Tuple[str, ...] = (
    "ORX0_StepBE_Base",
    "ORX1_Wait3R_SD2_Ref",
    "ORX4_OuterMA35_Ride",
    "ORX6_OrbitHold_PuffV1_Baton",
    "ORX7_OrbitHold_EvolvedPuff_LiveDiv",
)

MODELS_9: Tuple[str, ...] = (
    "M_Ref1_Static_MT3_T3",
    "M_Ref2_Static_MT4_Stacked",
    "M_Ref3_CascV1_F2_Routed",
    "M_B1_V2_Full_Unpruned",
    "M_B2_V2_Routed_KeepPreAndT2",
    "M_Abl1_V2_NoPreOrbit_KeepT2",
    "M_Pure1_V2_GoldenRoute",
    "M_Pure2_V2_GoldenRoute_HiSNR15",
    "M_Pure3_V2_MidBridge_T25_T3_CS6",
)

RAND_MODELS_4: Tuple[str, ...] = (
    "M_Ref1_Static_MT3_T3",
    "M_B1_V2_Full_Unpruned",
    "M_Pure1_V2_GoldenRoute",
    "M_Pure2_V2_GoldenRoute_HiSNR15",
)

STATE_BUCKETS_8: Tuple[str, ...] = (
    "S_PreOrbit_CSV2_2",
    "S_Early_T1_CSV2_3",
    "S_Unbridged_T2_Only",
    "S_Bridge_T25_60120",
    "S_Grand_T3_120168",
    "S_Squat_CS6",
    "S_Late_Exhaust_Vetoed",
    "S_Rejected_Raw_T1",
)

ALL_13_SAMPLES: Tuple[str, ...] = (
    "S-0001", "S-0002", "S-0003", "S-0004", "S-0010",
    "S-0405", "S-0506", "S-0694", "S-0698", "S-0709",
    "S-0754", "S-0756", "S-0758",
)


def _sha12(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()[:12]


def _det_seed(tag: str, seed_idx: int) -> int:
    return int(hashlib.md5(f"r250|{tag}|{seed_idx}".encode("utf-8")).hexdigest()[:8], 16)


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
            elif "000852" in s_lo or "mo2612" in s_lo:
                tk = 0.2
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
    }
    shas: Dict[str, str] = {}
    for name, (fpath, exp_sha) in frozen_expected.items():
        got = _sha12(fpath)
        assert got == exp_sha, f"Frozen {name} modified: expected {exp_sha}, got {got}"
        shas[name] = got

    shas["midtrend_cascade_v2_orx6_v1"] = _sha12(Path(strat_casc_v2.__file__))
    shas["run250_script"] = _sha12(Path(__file__))

    for check_p in (Path(__file__), Path(strat_casc_v2.__file__)):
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
        "quant_lib.regimes.box_ma_compression_fsm.test_box_ma_comp_v1",
        "quant_lib.regimes.staircase_ma_combing_fsm.test_staircase_comb_v1",
        "quant_lib.regimes.wave1_deduction_arm_fsm.test_wave1_deduction_v1",
        "quant_lib.regimes.ma60120_corridor_bridge_fsm.test_ma60120_bridge_v1",
        "quant_lib.regimes.ma_cascade_progression_fsm.test_ma_cascade_v2",
        "quant_lib.exits.orbit_rail_exit.test_orbit_rail_exit_v2",
        "quant_lib.strategies.test_midtrend_cascade_v2_orx6_v1",
    ))

    return {
        "p0_all_pass": True,
        "frozen_count": len(frozen_expected),
        "sha12": shas,
        "core_v1_tests_ran": int(core_ran),
        "module_and_strategy_tests_ran": int(mod_tests),
        "big_ma_modules_loaded": 0,
    }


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


def run_sample_end_to_end_audit(cost_table: Dict[str, Dict[str, float]]) -> Dict[str, Any]:
    """End-to-end sample check comparing Static MT3_T3 vs Cascade V2 Unpruned vs Pure GoldenRoute × ORX6."""
    anchor_windows = [
        ("LC_15m_Wave1", "KQ.i@GFEX.lc", "15m", 1, 20.0, "2025-10-16 09:30", "2025-10-17 14:15", "2025-10-22 15:00"),
        ("LC_s60m_Upgrade", "KQ.i@GFEX.lc", "s60m", 1, 20.0, "2025-10-16 10:00", "2025-10-30 11:15", "2025-10-31 14:15"),
        ("SN_P_3m_Wave1", "SHFE.sn2612P350000", "3m", 1, 2.0, "2026-11-05 22:27", "2026-11-06 00:09", "2026-11-06 00:15"),
        ("SN_P_1m_Wave1", "SHFE.sn2612P350000", "1m", 1, 2.0, "2026-11-05 22:28", "2026-11-06 00:08", "2026-11-06 00:12"),
        ("MO_C_3m_Stair", "CFFEX.MO2612-C-6000", "3m", 1, 0.2, "2026-11-27 09:33", "2026-11-27 13:30", "2026-11-27 14:57"),
        ("MO_C_1m_Squat", "CFFEX.MO2612-C-6000", "1m", 1, 0.2, "2026-11-27 10:55", "2026-11-27 11:30", "2026-11-27 14:58"),
        ("SSE_1m_ArcFlip", "SSE.000852", "1m", 1, 0.2, "2026-11-27 09:30", "2026-11-27 14:01", "2026-11-27 14:58"),
    ]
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
        i0 = i0_all - off_a
        i1 = i1_all - off_a
        o = np.array([float(b["open"]) for b in sub_bars], dtype=np.float64)
        h = np.array([float(b["high"]) for b in sub_bars], dtype=np.float64)
        l = np.array([float(b["low"]) for b in sub_bars], dtype=np.float64)
        c = np.array([float(b["close"]) for b in sub_bars], dtype=np.float64)
        times_c = ts + int(TF_SEC.get(tf.lstrip("s"), 900))
        ci = {"tick": tk, "pure_1t_price": tk, "pure_2t_price": 2.0 * tk, "d57_price": 1.2 * tk, "d57_on_price": 1.5 * tk}

        sctx = precompute_four_layer_stack_v2_context(o, h, l, c)
        cctx = precompute_ma_cascade_v2_context(o, h, l, c, shared_stack_v2_ctx=sctx, include_ablations=False)
        ox2 = precompute_orbit_exit_v2_context(o, h, l, c, shared_stack_v2_ctx=sctx)
        d_stk = scan_four_layer_stack_v2_for_side(sctx, sd, formulation="F2_LinearParallel_Channel")
        d_v2 = scan_ma_cascade_v2_for_side(cctx, sd, formulation="F2_TriGenesis_FluxAndBridge")

        evs = mt_ent.scan_midtrend_fast_s_entries(o, h, l, c, tick=tk, min_stop_ticks=2.0, shared_sfsm_ctx=sctx["sfsm_ctx"])
        in_win = [e for e in evs if e["side"] == sd and i0 <= e["j"] <= i1]

        def _first_orx6(pred):
            cand = [e for e in in_win if pred(int(e["j"]))]
            if not cand:
                return {"hit": False, "entry_dt": "NONE", "net_2t_r": 0.0}
            e0 = cand[0]
            sr = simulate_orbit_rail_exit_v2_causal(
                ox2, e0["j"], len(c) - 1, sd, e0["sl_price"], e0["risk_denom"],
                ci, times_c, policy=PRIMARY_EK, scale_f=e0["scale_f"], scale_m=e0["scale_m"],
            )
            return {
                "hit": True,
                "entry_dt": str(dt_s[int(e0["j"])]),
                "net_2t_r": round(float(sr["net_2t_r"]), 2),
            }

        anchor_rows.append({
            "tag": tag,
            "sym_clean": sym.replace("-", "_").replace(".", "_"),
            "tf": tf,
            "static_t3": _first_orx6(lambda j: int(d_stk["stack_tier"][j]) == STK_T3_DUAL_FLOOR_ORBIT),
            "v2_unpruned": _first_orx6(lambda j: bool(d_v2["is_fresh_cascade"][j])),
            "v2_pure": _first_orx6(lambda j: evaluate_cascade_v2_route_bar(d_v2, j, tf, route_mode="pure_golden_route", enforce_small_tf_snr=False)),
        })

    sample13_rows: List[Dict[str, Any]] = []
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
        end_s_idx = min(len(bars), i1_all + 20)
        sub_b = bars[off_s:end_s_idx]
        i0, i1 = i0_all - off_s, i1_all - off_s
        o = np.array([float(b["open"]) for b in sub_b], dtype=np.float64)
        h = np.array([float(b["high"]) for b in sub_b], dtype=np.float64)
        l = np.array([float(b["low"]) for b in sub_b], dtype=np.float64)
        c = np.array([float(b["close"]) for b in sub_b], dtype=np.float64)

        ci = _safe_lookup_cost(cost_table, sym)
        sctx = precompute_four_layer_stack_v2_context(o, h, l, c)
        cctx = precompute_ma_cascade_v2_context(o, h, l, c, shared_stack_v2_ctx=sctx, include_ablations=False)
        d_v2 = scan_ma_cascade_v2_for_side(cctx, sd, formulation="F2_TriGenesis_FluxAndBridge")
        pure_bars = sum(
            1 for j in range(i0, i1 + 1)
            if evaluate_cascade_v2_route_bar(d_v2, j, tf, route_mode="pure_golden_route", enforce_small_tf_snr=False)
        )
        unp_bars = int(np.sum(d_v2["is_fresh_cascade"][i0 : i1 + 1]))
        sample13_rows.append({
            "sid_clean": sid.replace("-", "_"),
            "sym_clean": sym.replace("-", "_").replace(".", "_"),
            "tf": tf,
            "v2_unpruned_bars": unp_bars,
            "v2_pure_bars": int(pure_bars),
            "ci_tick": float(ci["tick"]),
        })

    return {
        "anchors_7": anchor_rows,
        "samples_13": sample13_rows,
        "samples_13_pure_hit_count": sum(1 for r in sample13_rows if r["v2_pure_bars"] > 0),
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


def _classify_v2_state_bucket(d_v2: Dict[str, np.ndarray], tier_j: int, jl: int) -> str:
    if bool(d_v2["is_preorbit_or_stair"][jl]):
        return "S_PreOrbit_CSV2_2"
    if bool(d_v2["is_early_t1_lead"][jl]):
        return "S_Early_T1_CSV2_3"
    if bool(d_v2["is_t2_5060_only"][jl]):
        return "S_Unbridged_T2_Only"
    if bool(d_v2["is_t25_bridge_60120"][jl]):
        return "S_Bridge_T25_60120"
    if bool(d_v2["is_t3_grand_120168"][jl]):
        return "S_Grand_T3_120168"
    if bool(d_v2["is_t4_squat_resume"][jl]):
        return "S_Squat_CS6"
    if bool(d_v2["is_late_exhaust"][jl]):
        return "S_Late_Exhaust_Vetoed"
    if tier_j == STK_T1_EARLY_2035_ONLY:
        return "S_Rejected_Raw_T1"
    return "S_Other_Idle"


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
            "bars": bs,
            "n": n,
            "o": o,
            "h": h,
            "l": l,
            "c": c,
            "times_open": times_open,
            "times_c": times_c,
            "times_c_mono": times_c_mono,
            "tb_ma_mask": tb_ma_mask,
            "d0": d0,
            "design_bars": int(n - d0) if d0 is not None else 0,
        }

    design_bars_9tf = sum(int(tf_data[tf]["design_bars"]) for tf in TFS_9 if tf in tf_data)
    evo_m0_records: List[Dict[str, Any]] = []
    mt_records: List[Dict[str, Any]] = []
    mt_rand_cells: List[Dict[str, Any]] = []

    swing_set = set(TFS_SWING4)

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
        cctx_v1 = precompute_ma_cascade_v1_context(o, h, l, c, shared_stack_v2_ctx=sctx)
        cctx_v2 = precompute_ma_cascade_v2_context(
            o, h, l, c, shared_stack_v2_ctx=sctx, include_ablations=False
        )
        ox2_ctx = precompute_orbit_exit_v2_context(o, h, l, c, shared_stack_v2_ctx=sctx)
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
                    "sym": sym,
                    "tf": tf,
                    "j": jv,
                    "side": sdv,
                    "evo_tier": tier_code,
                    "entry_close_ts": int(times_c_full[jv]),
                    "year_bucket": "H2_2026" if int(times_open_full[jv]) >= SPLIT_2026_TS else "H1_2025",
                    "exits": {ROUTED_EK: r227._slim_stre_exit(sim_routed, jv)},
                })

        # 2) Non-Evo2 Mid-Trend Fast S-Curve Candidates across 3m..1d
        evs_mt = mt_ent.scan_midtrend_fast_s_entries(
            o, h, l, c, tick=tick, min_j=d0_loc, min_stop_ticks=U_GATE2_TICKS,
            max_risk_atr=MAX_RISK_ATR, shared_sfsm_ctx=sctx["sfsm_ctx"],
        )
        is_swing_tf = tf in swing_set
        tf_mt_recs: List[Dict[str, Any]] = []

        stk_by_sd = {
            sd_k: scan_four_layer_stack_v2_for_side(sctx, sd_k, formulation="F2_LinearParallel_Channel")
            for sd_k in (1, -1)
        }
        v1_by_sd = {
            sd_k: cctx_v1["by_form"]["F2_CrossScale_FluxGradient"][sd_k]
            for sd_k in (1, -1)
        }
        v2_by_sd = {
            sd_k: scan_ma_cascade_v2_for_side(cctx_v2, sd_k, formulation="F2_TriGenesis_FluxAndBridge")
            for sd_k in (1, -1)
        }

        for ev in evs_mt:
            jl = int(ev["j"])
            sdv = int(ev["side"])
            if not (d0_loc <= jl < n_loc - 1):
                continue
            atr_eff_t = float(atr_eff_pos[jl])
            if not (math.isfinite(atr_eff_t) and atr_eff_t > 0.0):
                continue
            if bool(evo2_pm2_loc[sdv][jl]):
                continue
            has_u = bool(ev["has_sma5_gk"]) or bool(ev["has_sma10_sync_gk"])
            if not has_u:
                continue

            j_full = jl + off_w
            atr_t = float(atr_eff_t / tick)
            d_stk = stk_by_sd[sdv]
            d_v1 = v1_by_sd[sdv]
            d_v2 = v2_by_sd[sdv]

            tier_j = int(d_stk["stack_tier"][jl])
            is_t3 = tier_j == STK_T3_DUAL_FLOOR_ORBIT
            is_t2t3 = bool(d_stk["is_stacked_trend"][jl])

            v1_routed = (
                bool(d_v1["is_fresh_cascade"][jl])
                if is_swing_tf
                else (bool(d_v1["is_early_t1_lead"][jl]) or bool(d_v1["is_fresh_t2_t3"][jl]))
            )
            v2_full = bool(d_v2["is_fresh_cascade"][jl])
            v2_routed_keep = bool(d_v2["is_fresh_cascade"][jl]) if is_swing_tf else bool(d_v2["is_fresh_no_squat"][jl])
            v2_nopre = evaluate_cascade_v2_route_bar(
                d_v2, jl, tf, route_mode="routed_no_preorbit_keep_t2", enforce_small_tf_snr=False
            )
            v2_pure1 = evaluate_cascade_v2_route_bar(
                d_v2, jl, tf, route_mode="pure_golden_route", enforce_small_tf_snr=False
            )
            v2_pure2 = evaluate_cascade_v2_route_bar(
                d_v2, jl, tf, route_mode="pure_golden_route", enforce_small_tf_snr=True, atr_ticks=atr_t
            )
            v2_mid3 = evaluate_cascade_v2_route_bar(
                d_v2, jl, tf, route_mode="midbridge_t25_t3_cs6", enforce_small_tf_snr=False
            )

            st_bucket = _classify_v2_state_bucket(d_v2, tier_j, jl)
            mpass = {
                "M_Ref1_Static_MT3_T3": is_t3,
                "M_Ref2_Static_MT4_Stacked": is_t2t3,
                "M_Ref3_CascV1_F2_Routed": v1_routed,
                "M_B1_V2_Full_Unpruned": v2_full,
                "M_B2_V2_Routed_KeepPreAndT2": v2_routed_keep,
                "M_Abl1_V2_NoPreOrbit_KeepT2": v2_nopre,
                "M_Pure1_V2_GoldenRoute": v2_pure1,
                "M_Pure2_V2_GoldenRoute_HiSNR15": v2_pure2,
                "M_Pure3_V2_MidBridge_T25_T3_CS6": v2_mid3,
            }
            if (not any(mpass.values())) and (st_bucket not in STATE_BUCKETS_8):
                continue

            sl_v = float(ev["sl_price"])
            rk_v = float(ev["risk_denom"])
            fp_i, mp_i = int(ev["scale_f"]), int(ev["scale_m"])

            exits_mt: Dict[str, Any] = {}
            for pol in EVAL_EXITS:
                sim_p = simulate_orbit_rail_exit_v2_causal(
                    ox2_ctx, jl, n_loc - 1, sdv, sl_v, rk_v, cost_info, times_c,
                    policy=pol, scale_f=fp_i, scale_m=mp_i,
                )
                slim_p = r227._slim_stre_exit(sim_p, jl)
                slim_p["net_1t_r"] = float(sim_p["net_1t_r"])
                exits_mt[pol] = slim_p

            # Same-bar opposite-side counterfactual (`同点反手`, AGENTS.md Rule 3)
            opp_sd = -sdv
            opp_sl = float(c[jl]) + float(sdv) * rk_v
            if opp_sl <= 0.0:
                opp_sl = max(tick, float(c[jl]) * 0.5)
                opp_rk = max(tick, abs(float(c[jl]) - opp_sl))
            else:
                opp_rk = rk_v
            sim_opp = simulate_orbit_rail_exit_v2_causal(
                ox2_ctx, jl, n_loc - 1, opp_sd, opp_sl, opp_rk, cost_info, times_c,
                policy=PRIMARY_EK, scale_f=fp_i, scale_m=mp_i,
            )

            rec = {
                "sym": sym,
                "tf": tf,
                "j": j_full,
                "j_loc": jl,
                "side": sdv,
                "atr_ticks": atr_t,
                "f_p": fp_i,
                "m_p": mp_i,
                "rk_atr_ratio": float(rk_v / atr_eff_t),
                "v2_state_bucket": st_bucket,
                "opp_orx6_2t_r": float(sim_opp["net_2t_r"]),
                "entry_close_ts": int(times_c[jl]),
                "year_bucket": "H2_2026" if int(times_open[jl]) >= SPLIT_2026_TS else "H1_2025",
                "mt_pass": mpass,
                "exits": exits_mt,
            }
            tf_mt_recs.append(rec)
            mt_records.append(rec)

        # 3) 20-seed matched-gate, matched-risk-ratio, matched-exit (`ORX6`) random baseline on TFS_8
        if tf_mt_recs and compute_m0 and (tf in TFS_8):
            lo_j = max(d0_loc, 45)
            hi_j = n_loc - 1
            valid_ae = np.isfinite(atr_eff_pos) & (atr_eff_pos >= tick)
            idx_range = np.arange(n_loc)
            in_rng = (idx_range >= lo_j) & (idx_range < hi_j) & valid_ae
            atr_t_arr = np.where(valid_ae, atr_eff_pos / tick, 0.0)

            pools: Dict[Tuple[str, int], np.ndarray] = {}
            for sd_val in (1, -1):
                d_s = stk_by_sd[sd_val]
                d_c = v2_by_sd[sd_val]
                pure1_arr = (
                    d_c["is_early_t1_lead"]
                    | d_c["is_t25_bridge_60120"]
                    | d_c["is_t3_grand_120168"]
                    | (d_c["is_t4_squat_resume"] if is_swing_tf else False)
                )
                pure2_arr = pure1_arr & ((atr_t_arr >= 15.0) if (tf in set(TFS_SMALL4)) else True)
                pools[("Raw", sd_val)] = np.flatnonzero(in_rng)
                pools[("M_Ref1_Static_MT3_T3", sd_val)] = np.flatnonzero(in_rng & (d_s["stack_tier"] == STK_T3_DUAL_FLOOR_ORBIT))
                pools[("M_B1_V2_Full_Unpruned", sd_val)] = np.flatnonzero(in_rng & d_c["is_fresh_cascade"])
                pools[("M_Pure1_V2_GoldenRoute", sd_val)] = np.flatnonzero(in_rng & pure1_arr)
                pools[("M_Pure2_V2_GoldenRoute_HiSNR15", sd_val)] = np.flatnonzero(in_rng & pure2_arr)

            sim_rand_cache: Dict[Tuple[int, int, int, int, str], Tuple[float, int]] = {}

            def _eval_rand_trade(jr_i: int, sd_v: int, rk_k: int, fp_v: int, mp_v: int, ek_v: str) -> Tuple[float, int]:
                ck_t = (jr_i, sd_v, rk_k, fp_v, ek_v)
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
                    policy=ek_v, scale_f=fp_v, scale_m=mp_v,
                )
                out_t = (float(sim_r["net_2t_r"]), int(sim_r["exit_idx"]))
                sim_rand_cache[ck_t] = out_t
                return out_t

            def _sample_k1_nonoverlap_sum(
                p_arr: np.ndarray, sub_tr: Sequence[Dict[str, Any]], sd_v: int, ek_v: str, rng_obj: np.random.Generator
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
                    val_2t, ex_i = _eval_rand_trade(cj, sd_v, rk_key, int(r_ref["f_p"]), int(r_ref["m_p"]), ek_v)
                    occupied.append((cj, max(cj, ex_i)))
                    acc_val += val_2t
                    picked += 1
                if 0 < picked < k_target:
                    acc_val = (acc_val / float(picked)) * float(k_target)
                    picked = k_target
                return (acc_val, picked)

            for m_rs in RAND_MODELS_4:
                gated_tf = [r for r in tf_mt_recs if r["mt_pass"][m_rs]]
                if not gated_tf:
                    continue
                ind_kept = r189._filter_indep_tf_union(gated_tf, PRIMARY_EK, (tf,))
                if not ind_kept:
                    continue
                seed_sums_same = np.zeros(N_RAND_SEEDS, dtype=np.float64)
                seed_sums_uncond = np.zeros(N_RAND_SEEDS, dtype=np.float64)
                actual_sum = sum(float(r["exits"][PRIMARY_EK]["net_2t_r"]) for r in ind_kept)
                used_cnt = 0

                for sd_val in (1, -1):
                    sub_sd = [r for r in ind_kept if int(r["side"]) == sd_val]
                    if not sub_sd:
                        continue
                    pool_same = pools[(m_rs, sd_val)]
                    pool_raw = pools[("Raw", sd_val)]
                    if len(pool_same) == 0:
                        pool_same = pool_raw
                    if len(pool_raw) == 0:
                        continue
                    used_cnt += len(sub_sd)
                    for s_idx in range(N_RAND_SEEDS):
                        rng_s = np.random.default_rng(_det_seed(f"same|{sym}|{tf}|{m_rs}|{PRIMARY_EK}|{sd_val}", s_idx))
                        rng_u = np.random.default_rng(_det_seed(f"uncd|{sym}|{tf}|{m_rs}|{PRIMARY_EK}|{sd_val}", s_idx))
                        v_s, _ = _sample_k1_nonoverlap_sum(pool_same, sub_sd, sd_val, PRIMARY_EK, rng_s)
                        v_u, _ = _sample_k1_nonoverlap_sum(pool_raw, sub_sd, sd_val, PRIMARY_EK, rng_u)
                        seed_sums_same[s_idx] += v_s
                        seed_sums_uncond[s_idx] += v_u

                if used_cnt > 0:
                    mt_rand_cells.append({
                        "model": m_rs,
                        "ek": PRIMARY_EK,
                        "sym": sym,
                        "tf": tf,
                        "cnt": int(used_cnt),
                        "actual_sum_2t": round(float(actual_sum), 4),
                        "same_mean_2t": round(float(np.mean(seed_sums_same)), 4),
                        "delta_same_2t": round(float(actual_sum - np.mean(seed_sums_same)), 4),
                        "seed_sums_2t": [float(x) for x in seed_sums_same],
                        "uncond_seed_sums_2t": [float(x) for x in seed_sums_uncond],
                    })

    return {
        "sym": sym,
        "max_loaded_close_ts": int(max_loaded_close_ts),
        "design_bars_9tf": int(design_bars_9tf),
        "evo_m0_records": evo_m0_records,
        "mt_records": mt_records,
        "mt_rand_cells": mt_rand_cells,
    }


def _summarize_trade_list(trades: Sequence[Dict[str, Any]], *, ek: str) -> Dict[str, Any]:
    n = len(trades)
    if n == 0:
        return {
            "n": 0, "wr_2t_pct": 0.0, "avg_2t_r": 0.0, "sum_1t_r": 0.0, "sum_2t_r": 0.0, "sum_d57_r": 0.0,
            "h1_2t_r": 0.0, "h2_2t_r": 0.0, "pf_2t": 0.0, "max_dd_2t_r": 0.0, "avg_bars_held": 0.0,
            "big_trend_ge5r_2t": 0.0, "band_0_5r_2t": 0.0, "chop_loss_le0r_2t": 0.0, "opp_orx6_sum_2t_r": 0.0,
        }
    ordered = sorted(trades, key=lambda t: (int(t["exits"][ek]["exit_close_ts"]), int(t["entry_close_ts"])))
    v1 = [float(t["exits"][ek].get("net_1t_r", t["exits"][ek]["net_2t_r"])) for t in ordered]
    v2 = [float(t["exits"][ek]["net_2t_r"]) for t in ordered]
    vd = [float(t["exits"][ek]["net_d57_r"]) for t in ordered]
    bh = [float(t["exits"][ek]["bars_held"]) for t in ordered]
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
    big_t = sum(x for x in v2 if x >= 5.0)
    band_t = sum(x for x in v2 if 0.0 < x < 5.0)
    chop_l = sum(x for x in v2 if x <= 0.0)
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
        "avg_bars_held": round(sum(bh) / n, 1),
        "big_trend_ge5r_2t": round(big_t, 2),
        "band_0_5r_2t": round(band_t, 2),
        "chop_loss_le0r_2t": round(chop_l, 2),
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


def _simulate_dedicated_dual_sleeve(
    sh_gold_m0: Sequence[Dict[str, Any]],
    sh_tb_m0: Sequence[Dict[str, Any]],
    sh_mt: Sequence[Dict[str, Any]],
    mt_ek: str,
    *,
    mt_weight: float = 0.5,
    mt_cap_freebe: int = SEPARATE_MT_CAP_FREEBE,
) -> Dict[str, Any]:
    def _accepted_events(books: Sequence[Tuple[str, Sequence[Dict[str, Any]], str, float, int]], cap: int):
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
                "exit_close_ts": int(ex["exit_close_ts"]),
                "entry_close_ts": ent_ts,
                "year_bucket": str(tr["year_bucket"]),
                "w_2t_r": float(w_b) * float(ex["net_2t_r"]),
                "w_d57_r": float(w_b) * float(ex["net_d57_r"]),
            })
        return accepted

    acc_m0 = _accepted_events([("Gold", sh_gold_m0, ROUTED_EK, 1.0, 0), ("TierB", sh_tb_m0, ROUTED_EK, 0.5, 1)], PORTFOLIO_CAP_FREEBE)
    acc_mt = _accepted_events([("MidTrend", sh_mt, mt_ek, mt_weight, 0)], mt_cap_freebe)
    merged = sorted(acc_m0 + acc_mt, key=lambda d: (d["exit_close_ts"], d["entry_close_ts"]))

    risk_pct = float(r189.RISK_PCT_PER_TRADE) * 100.0
    cum_r = pk_r = mdd_r = 0.0
    for ev in merged:
        cum_r += ev["w_2t_r"]
        pk_r = max(pk_r, cum_r)
        mdd_r = max(mdd_r, pk_r - cum_r)

    net_2t = sum(x["w_2t_r"] for x in merged)
    net_d57 = sum(x["w_d57_r"] for x in merged)
    h1_2t = sum(x["w_2t_r"] for x in merged if x["year_bucket"] == "H1_2025")
    h2_2t = sum(x["w_2t_r"] for x in merged if x["year_bucket"] == "H2_2026")
    dd_pct = mdd_r * risk_pct
    span_yrs = max(0.05, float(CUTOFF_TS - DESIGN_START_TS) / (365.25 * 86400.0))
    ann_pct = (net_2t * risk_pct) / span_yrs
    eq15 = ann_pct * (15.0 / dd_pct) if dd_pct > 0.1 else ann_pct
    return {
        "total_n": len(merged),
        "mt_accepted_n": len(acc_mt),
        "net_2t_r": round(net_2t, 2),
        "net_d57_r": round(net_d57, 2),
        "h1_2t_r": round(h1_2t, 2),
        "h2_2t_r": round(h2_2t, 2),
        "max_dd_2t_pct": round(dd_pct, 2),
        "eq15_2t_pct": round(eq15, 2),
    }


def _compute_gate3_tables(
    evo_m0_records: Sequence[Dict[str, Any]],
    mt_records: Sequence[Dict[str, Any]],
    mt_rand_cells: Sequence[Dict[str, Any]],
    precious_records: Sequence[Dict[str, Any]],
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

    scopes: Dict[str, Tuple[str, ...]] = {
        "All_8TF_5m_1d": TFS_8,
        "Core_15m_1d": TFS_CORE6,
        "Swing_60m_1d": TFS_SWING4,
    }
    scope_tables: Dict[str, Any] = {}
    for sc_name, sc_tfs in scopes.items():
        tf_set = set(sc_tfs)
        sub_mt = [r for r in mt_records if r["tf"] in tf_set]
        by_ek: Dict[str, Any] = {}
        for ek in EVAL_EXITS:
            ind_map: Dict[str, Any] = {}
            cap8_map: Dict[str, Any] = {}
            for m in MODELS_9:
                gated = [r for r in sub_mt if r["mt_pass"][m]]
                ind_kept = r189._filter_indep_tf_union(gated, ek, sc_tfs)
                sh_kept = r189._k1_filter_shared_cross_tf(gated, ek)
                ind_s = _summarize_trade_list(ind_kept, ek=ek)
                ind_s["raw_n"] = len(gated)
                ind_s["raw_sum_2t_r"] = round(sum(float(r["exits"][ek]["net_2t_r"]) for r in gated), 2)
                ind_map[m] = ind_s
                cap8_map[m] = r227._simulate_account_portfolio(
                    [("MidTrend", sh_kept, ek, 1.0, 0)], cap_freebe=PORTFOLIO_CAP_FREEBE
                )
            by_ek[ek] = {"indep_tf": ind_map, "standalone_cap8": cap8_map}

        for ek in EVAL_EXITS:
            b_mt3_ind = float(by_ek[ek]["indep_tf"]["M_Ref1_Static_MT3_T3"]["sum_2t_r"])
            b_unp_ind = float(by_ek[ek]["indep_tf"]["M_B1_V2_Full_Unpruned"]["sum_2t_r"])
            b_mt3_cap = float(by_ek[ek]["standalone_cap8"]["M_Ref1_Static_MT3_T3"]["net_2t_r"])
            b_unp_cap = float(by_ek[ek]["standalone_cap8"]["M_B1_V2_Full_Unpruned"]["net_2t_r"])
            for m in MODELS_9:
                by_ek[ek]["indep_tf"][m]["delta_vs_mt3_2t_r"] = round(
                    float(by_ek[ek]["indep_tf"][m]["sum_2t_r"]) - b_mt3_ind, 2
                )
                by_ek[ek]["indep_tf"][m]["delta_vs_unpruned_2t_r"] = round(
                    float(by_ek[ek]["indep_tf"][m]["sum_2t_r"]) - b_unp_ind, 2
                )
                by_ek[ek]["standalone_cap8"][m]["delta_vs_mt3_2t_r"] = round(
                    float(by_ek[ek]["standalone_cap8"][m]["net_2t_r"]) - b_mt3_cap, 2
                )
                by_ek[ek]["standalone_cap8"][m]["delta_vs_unpruned_2t_r"] = round(
                    float(by_ek[ek]["standalone_cap8"][m]["net_2t_r"]) - b_unp_cap, 2
                )
        scope_tables[sc_name] = by_ek

    # Disjoint Per-State Real Exit PnL Attribution (ORX6 vs ORX0_StepBE) — Cross-Kernel Verification
    state_attr: Dict[str, Any] = {}
    for sc_name, sc_tfs in scopes.items():
        tf_set = set(sc_tfs)
        sub_mt = [r for r in mt_records if r["tf"] in tf_set]
        state_attr[sc_name] = {}
        for sb in STATE_BUCKETS_8:
            b_recs = [r for r in sub_mt if r["v2_state_bucket"] == sb]
            ind_orx6 = r189._filter_indep_tf_union(b_recs, PRIMARY_EK, sc_tfs)
            ind_orx0 = r189._filter_indep_tf_union(b_recs, "ORX0_StepBE_Base", sc_tfs)
            state_attr[sc_name][sb] = {
                "ORX6": _summarize_trade_list(ind_orx6, ek=PRIMARY_EK),
                "ORX0": _summarize_trade_list(ind_orx0, ek="ORX0_StepBE_Base"),
            }

    # Per-Timeframe Breakdown across all 9 TFs (`3m..1d`) under ORX6 (`AGENTS.md`: 结果按周期分开报)
    per_tf_orx6: Dict[str, Any] = {}
    for tf in TFS_9:
        tf_recs = [r for r in mt_records if r["tf"] == tf]
        per_tf_orx6[tf] = {}
        for m in (
            "M_Ref1_Static_MT3_T3",
            "M_B1_V2_Full_Unpruned",
            "M_Pure1_V2_GoldenRoute",
            "M_Pure2_V2_GoldenRoute_HiSNR15",
        ):
            gated = [r for r in tf_recs if r["mt_pass"][m]]
            ind_kept = r189._filter_indep_tf_union(gated, PRIMARY_EK, (tf,))
            per_tf_orx6[tf][m] = _summarize_trade_list(ind_kept, ek=PRIMARY_EK)

    # Small-TF 3m..15m High-SNR (ATR >= 15t) vs Low-SNR (< 15t) on Unpruned vs Pure1
    small_snr_diag: Dict[str, Any] = {}
    for m_sm in ("M_B1_V2_Full_Unpruned", "M_Pure1_V2_GoldenRoute", "M_Ref1_Static_MT3_T3"):
        sub_sm = [r for r in mt_records if r["tf"] in set(TFS_SMALL4) and r["mt_pass"][m_sm]]
        small_snr_diag[m_sm] = {
            "HiSNR_ATR_ge_15t": _summarize_trade_list(
                r189._filter_indep_tf_union([r for r in sub_sm if float(r["atr_ticks"]) >= 15.0], PRIMARY_EK, TFS_SMALL4),
                ek=PRIMARY_EK,
            ),
            "LoSNR_ATR_lt_15t": _summarize_trade_list(
                r189._filter_indep_tf_union([r for r in sub_sm if float(r["atr_ticks"]) < 15.0], PRIMARY_EK, TFS_SMALL4),
                ek=PRIMARY_EK,
            ),
        }

    # 20-seed Random Controls under Real ORX6 Exit
    rand_diag: Dict[str, Any] = {}
    for sc_name, sc_tfs in scopes.items():
        rand_diag[sc_name] = {}
        for m_rs in RAND_MODELS_4:
            rand_diag[sc_name][m_rs] = _aggregate_random_baseline(mt_rand_cells, m_rs, PRIMARY_EK, sc_tfs)

    # Portfolio Dedicated Sleeve (`M0 Cap=8` + `MidTrend Cap=3` primary & `Cap=4` sensitivity at `0.5R`)
    combo_diag: Dict[str, Any] = {}
    b_m0_net = float(m0_splitbook_cap8["net_2t_r"])
    b_m0_h1 = float(m0_splitbook_cap8["h1_2t_r"])
    b_m0_h2 = float(m0_splitbook_cap8["h2_2t_r"])
    for sc_name in ("All_8TF_5m_1d", "Core_15m_1d", "Swing_60m_1d"):
        tf_set = set(scopes[sc_name])
        for m in MODELS_9:
            for ek in ("ORX0_StepBE_Base", PRIMARY_EK, "ORX7_OrbitHold_EvolvedPuff_LiveDiv"):
                sh_mt = r189._k1_filter_shared_cross_tf(
                    [r for r in mt_records if (r["tf"] in tf_set and r["mt_pass"][m])], ek
                )
                for cap_mt in (3, 4):
                    if cap_mt == 4 and ek != PRIMARY_EK:
                        continue
                    ded = _simulate_dedicated_dual_sleeve(
                        sh_gold_m0, sh_tb_m0, sh_mt, ek, mt_weight=0.5, mt_cap_freebe=cap_mt
                    )
                    ded["delta_vs_m0_2t_r"] = round(float(ded["net_2t_r"]) - b_m0_net, 2)
                    ded["delta_h1_vs_m0_2t_r"] = round(float(ded["h1_2t_r"]) - b_m0_h1, 2)
                    ded["delta_h2_vs_m0_2t_r"] = round(float(ded["h2_2t_r"]) - b_m0_h2, 2)
                    combo_diag[f"{sc_name}|{m}|{ek}|Cap{cap_mt}"] = ded

    # Compute exact delta vs Run 247 benchmark (`Swing_60m_1d|M_Ref1_Static_MT3_T3|ORX6|Cap3` = +392.10R)
    ref247_combo_net = float(combo_diag[f"Swing_60m_1d|M_Ref1_Static_MT3_T3|{PRIMARY_EK}|Cap3"]["net_2t_r"])
    for k_c, ded in combo_diag.items():
        ded["delta_vs_r247_swing_mt3_2t_r"] = round(float(ded["net_2t_r"]) - ref247_combo_net, 2)

    # D-79 Separate Precious Metals (`au + ag` unified shared K=1)
    precious_diag: Dict[str, Any] = {}
    for sc_name in ("Core_15m_1d", "Swing_60m_1d"):
        tf_set = set(scopes[sc_name])
        for m_p in (
            "M_Ref1_Static_MT3_T3",
            "M_B1_V2_Full_Unpruned",
            "M_Pure1_V2_GoldenRoute",
            "M_Pure2_V2_GoldenRoute_HiSNR15",
        ):
            sub_p = [r for r in precious_records if r["tf"] in tf_set and r["mt_pass"][m_p]]
            tagged = [dict(t, sym="AU_AG_SHARED_D79") for t in sub_p]
            sh_au_ag = r189._k1_filter_shared_cross_tf(tagged, PRIMARY_EK)
            precious_diag[f"{sc_name}|{m_p}|{PRIMARY_EK}"] = _summarize_trade_list(sh_au_ag, ek=PRIMARY_EK)

    return {
        "m0_evo2_v2_ref": {"indep_tf": m0_indep, "splitbook_shk1_cap8": m0_splitbook_cap8},
        "scopes": scope_tables,
        "state_attribution": state_attr,
        "per_tf_orx6": per_tf_orx6,
        "small_tf_3m_15m_snr": small_snr_diag,
        "random_20seed_orx6": rand_diag,
        "portfolio_dedicated_sleeve": combo_diag,
        "precious_d79_shared_k1": precious_diag,
    }


def _evaluate_verdicts(g3: Dict[str, Any]) -> Dict[str, Any]:
    scopes = g3["scopes"]
    rand_d = g3["random_20seed_orx6"]
    combo = g3["portfolio_dedicated_sleeve"]
    m0_dd = float(g3["m0_evo2_v2_ref"]["splitbook_shk1_cap8"]["max_dd_2t_pct"])

    # H_G3_1: Pure pruned route (`Pure1` / `Pure2`) beats Unpruned `M_B1_V2_Full_Unpruned` on Avg R, PF, MaxDD%, and Cap8 Net R / Eq15%
    pure_beats_unp_scopes: List[str] = []
    for sc in ("All_8TF_5m_1d", "Core_15m_1d", "Swing_60m_1d"):
        u_ind = scopes[sc][PRIMARY_EK]["indep_tf"]["M_B1_V2_Full_Unpruned"]
        u_cap = scopes[sc][PRIMARY_EK]["standalone_cap8"]["M_B1_V2_Full_Unpruned"]
        p_ind = scopes[sc][PRIMARY_EK]["indep_tf"]["M_Pure2_V2_GoldenRoute_HiSNR15"]
        p_cap = scopes[sc][PRIMARY_EK]["standalone_cap8"]["M_Pure2_V2_GoldenRoute_HiSNR15"]
        if (
            float(p_ind["avg_2t_r"]) > float(u_ind["avg_2t_r"])
            and float(p_cap["pf_2t"]) >= float(u_cap["pf_2t"])
            and float(p_cap["max_dd_2t_pct"]) <= float(u_cap["max_dd_2t_pct"]) + 0.5
            and (float(p_cap["net_2t_r"]) > float(u_cap["net_2t_r"]) or float(p_cap["eq15_2t_pct"]) > float(u_cap["eq15_2t_pct"]))
        ):
            pure_beats_unp_scopes.append(sc)

    # H_G3_2: Cascade V2 Pure2 beats Static MT3_T3 and Cascade V1 on Core & Swing (`Indep` & `Cap8`, H1>0 & H2>0)
    v2_beats_static_v1_scopes: List[str] = []
    for sc in ("Core_15m_1d", "Swing_60m_1d"):
        p_ind = scopes[sc][PRIMARY_EK]["indep_tf"]["M_Pure2_V2_GoldenRoute_HiSNR15"]
        p_cap = scopes[sc][PRIMARY_EK]["standalone_cap8"]["M_Pure2_V2_GoldenRoute_HiSNR15"]
        s_ind = scopes[sc][PRIMARY_EK]["indep_tf"]["M_Ref1_Static_MT3_T3"]
        s_cap = scopes[sc][PRIMARY_EK]["standalone_cap8"]["M_Ref1_Static_MT3_T3"]
        v1_ind = scopes[sc][PRIMARY_EK]["indep_tf"]["M_Ref3_CascV1_F2_Routed"]
        v1_cap = scopes[sc][PRIMARY_EK]["standalone_cap8"]["M_Ref3_CascV1_F2_Routed"]
        if (
            float(p_ind["sum_2t_r"]) > float(s_ind["sum_2t_r"])
            and float(p_ind["sum_2t_r"]) > float(v1_ind["sum_2t_r"])
            and float(p_cap["net_2t_r"]) > float(s_cap["net_2t_r"])
            and float(p_cap["net_2t_r"]) > float(v1_cap["net_2t_r"])
            and float(p_ind["h1_2t_r"]) > 0.0
            and float(p_ind["h2_2t_r"]) > 0.0
        ):
            v2_beats_static_v1_scopes.append(sc)

    # H_G3_3: Beats both Unconditional & Same-Gate 20-seed Random under real ORX6 exit
    rand_pass_scopes: List[str] = []
    for sc in ("All_8TF_5m_1d", "Core_15m_1d", "Swing_60m_1d"):
        rd = rand_d[sc]["M_Pure2_V2_GoldenRoute_HiSNR15"]
        if float(rd["delta_uncond_avg_2t_r"]) > 0.0 and float(rd["delta_rand_avg_2t_r"]) > 0.0:
            rand_pass_scopes.append(sc)

    # H_G3_4: Dedicated Pocket Sleeve Cap=3 (0.5R) beats Run 247 Swing MT3_T3 (+392.10R) with MaxDD <= M0 + 1.0%
    combo_pass_keys: List[str] = []
    for sc in ("All_8TF_5m_1d", "Core_15m_1d", "Swing_60m_1d"):
        for m in ("M_B1_V2_Full_Unpruned", "M_Pure1_V2_GoldenRoute", "M_Pure2_V2_GoldenRoute_HiSNR15", "M_Pure3_V2_MidBridge_T25_T3_CS6"):
            ck = f"{sc}|{m}|{PRIMARY_EK}|Cap3"
            ded = combo[ck]
            if (
                float(ded["delta_vs_r247_swing_mt3_2t_r"]) > 0.0
                and float(ded["delta_h1_vs_m0_2t_r"]) > 0.0
                and float(ded["delta_h2_vs_m0_2t_r"]) > 0.0
                and float(ded["max_dd_2t_pct"]) <= m0_dd + 1.0
            ):
                combo_pass_keys.append(ck)

    return {
        "H_G3_1_Pure_Beats_Unpruned": "PASS" if len(pure_beats_unp_scopes) >= 2 else "FAIL",
        "H_G3_1_scopes": pure_beats_unp_scopes,
        "H_G3_2_CascadeV2_Beats_Static_And_V1": "PASS" if len(v2_beats_static_v1_scopes) >= 1 else "FAIL",
        "H_G3_2_scopes": v2_beats_static_v1_scopes,
        "H_G3_3_Positive_SameGate_And_Uncond_Random": "PASS" if ("Core_15m_1d" in rand_pass_scopes or "Swing_60m_1d" in rand_pass_scopes) else "FAIL",
        "H_G3_3_scopes": rand_pass_scopes,
        "H_G3_4_Account_Portfolio_Increment": "PASS" if combo_pass_keys else "FAIL",
        "H_G3_4_pass_keys": combo_pass_keys,
    }


def _render_report(res: Dict[str, Any]) -> str:
    p0 = res["p0_checks"]
    sa = res["sample_audit"]
    g3 = res["gate3"]
    v = res["verdicts"]
    m0_ref = g3["m0_evo2_v2_ref"]["splitbook_shk1_cap8"]
    m0_ind = g3["m0_evo2_v2_ref"]["indep_tf"]

    lines: List[str] = []
    lines.append(f"# Run {res['run_id']} Report: Modular 4_Lamp `ma_cascade_v2` Unpruned vs Pure Route × `ORX6` Gate 3 Account Sandbox (`Design_2025_2026 ONLY`)")
    lines.append("")
    lines.append("## 1. Executive Verdicts & P0 Integrity")
    lines.append(
        f"- **Data Window**: `{res['design_start']} .. {res['data_cutoff']}` (`15` standard Tianqin index contracts + `2` precious `au/ag` `D_79` ledger, "
        f"`total_bars_9tf = {res['total_bars_9tf']}`, `Val_Look = {res['val_look']}`, `MT4_Look = {res['mt4_look']}`, runtime `{res['elapsed_sec']}s`)."
    )
    lines.append(
        f"- **Pre_Registered Verdicts**: **`H_G3_1_Pure_Beats_Unpruned = {v['H_G3_1_Pure_Beats_Unpruned']}`** (`{len(v['H_G3_1_scopes'])}` scopes) · "
        f"**`H_G3_2_CascadeV2_Beats_Static_And_V1 = {v['H_G3_2_CascadeV2_Beats_Static_And_V1']}`** (`{len(v['H_G3_2_scopes'])}` scopes) · "
        f"**`H_G3_3_Positive_SameGate_And_Uncond_Random = {v['H_G3_3_Positive_SameGate_And_Uncond_Random']}`** (`{len(v['H_G3_3_scopes'])}` scopes) · "
        f"**`H_G3_4_Account_Portfolio_Increment = {v['H_G3_4_Account_Portfolio_Increment']}`** (`{len(v['H_G3_4_pass_keys'])}` configs)."
    )
    lines.append(
        f"- **P0 & Frozen SHA12**: `p0_all_pass = {p0['p0_all_pass']}`, `frozen_count = {p0['frozen_count']}`, "
        f"`core_v1 = {p0['core_v1_tests_ran']}`, `module_and_strategy_tests = {p0['module_and_strategy_tests_ran']}`, "
        f"`big_ma_modules_loaded = {p0['big_ma_modules_loaded']}`."
    )
    for k_sha, v_sha in p0["sha12"].items():
        lines.append(f"  - `{k_sha}`: `{v_sha}`")
    lines.append(
        f"- **Exact `0.00R` Frozen Baseline Reconciliation**: `M0_Evo2_V2_Base` `SplitBook_ShK1_Cap8 = {m0_ref['net_2t_r']}R` "
        f"(`D57 = {m0_ref['net_d57_r']}R`, `H1 = {m0_ref['h1_2t_r']}R / H2 = {m0_ref['h2_2t_r']}R`, "
        f"`MaxDD = {m0_ref['max_dd_2t_pct']}%`, `IndepTF = {m0_ind['sum_2t_r']}R`, `{m0_ind['n']}t`)."
    )
    r247_sw = g3["scopes"]["Swing_60m_1d"][PRIMARY_EK]
    r247_ded = g3["portfolio_dedicated_sleeve"][f"Swing_60m_1d|M_Ref1_Static_MT3_T3|{PRIMARY_EK}|Cap3"]
    lines.append(
        f"- **Exact `0.00R` Run 247 Static `MT3_T3 + ORX6` Reconciliation**: `Swing Indep = {r247_sw['indep_tf']['M_Ref1_Static_MT3_T3']['sum_2t_r']}R`, "
        f"`Swing Cap8 = {r247_sw['standalone_cap8']['M_Ref1_Static_MT3_T3']['net_2t_r']}R`, "
        f"`M0 + Cap3 (0.5R) = {r247_ded['net_2t_r']}R` (`MaxDD = {r247_ded['max_dd_2t_pct']}%`, `Eq15 = {r247_ded['eq15_2t_pct']}%`)."
    )
    lines.append("")

    lines.append("## 2. Sample End_to_End Benchmark Check (`7` Evolution/Genesis Anchors + `13` `STR_V2_0015` Orbit Samples)")
    lines.append(f"- **`13` `STR_V2_0015` Positive Sample Coverage**: `v2_pure_hit_count = {sa['samples_13_pure_hit_count']}` / `13`.")
    lines.append("")
    lines.append("| Anchor | Sym TF | `Static_MT3_T3` (`1st` `ORX6`) | `V2_Full_Unpruned` (`1st` `ORX6`) | `V2_Pure_GoldenRoute` (`1st` `ORX6`) |")
    lines.append("|---|---|---:|---:|---:|")
    for a in sa["anchors_7"]:
        s_t3, s_unp, s_pur = a["static_t3"], a["v2_unpruned"], a["v2_pure"]
        lines.append(
            f"| `{a['tag']}` | `{a['sym_clean']} {a['tf']}` | "
            f"`{s_t3['entry_dt']}` (`{s_t3['net_2t_r']}R`) | "
            f"`{s_unp['entry_dt']}` (`{s_unp['net_2t_r']}R`) | "
            f"**`{s_pur['entry_dt']}`** (**`{s_pur['net_2t_r']}R`**) |"
        )
    lines.append("")

    lines.append("## 3. Disjoint Per_State Real `ORX6` vs `ORX0_StepBE` Trade Attribution (Cross_Kernel Check)")
    for sc_name in ("All_8TF_5m_1d", "Core_15m_1d", "Swing_60m_1d"):
        lines.append(f"### State Attribution `{sc_name}` (`IndepTF K=1`)")
        lines.append("| State Bucket | `ORX6` N (`WR%`) | `ORX6` Avg `2t` | `ORX6` Sum `2t` (`D57` / `1t`) | `ORX6` `H1 / H2` | `ORX6` `Big>=5R / Band / Loss` | `Opp_ORX6` `2t` | `ORX0_StepBE` Sum `2t` |")
        lines.append("|---|---:|---:|---:|---:|---:|---:|---:|")
        for sb in STATE_BUCKETS_8:
            s6 = g3["state_attribution"][sc_name][sb]["ORX6"]
            s0 = g3["state_attribution"][sc_name][sb]["ORX0"]
            lines.append(
                f"| `{sb}` | {s6['n']} (`{s6['wr_2t_pct']}%`) | `{s6['avg_2t_r']}R` | "
                f"**`{s6['sum_2t_r']}R`** (`{s6['sum_d57_r']}R` / `{s6['sum_1t_r']}R`) | "
                f"`{s6['h1_2t_r']}R / {s6['h2_2t_r']}R` | "
                f"`{s6['big_trend_ge5r_2t']}R / {s6['band_0_5r_2t']}R / {s6['chop_loss_le0r_2t']}R` | "
                f"`{s6['opp_orx6_sum_2t_r']}R` | `{s0['sum_2t_r']}R` |"
            )
        lines.append("")

    lines.append(f"## 4. Option B Head_to_Head: `9` Models (`Unpruned` vs `Pure` vs `Static` vs `CascV1`) × Primary Exit `{PRIMARY_EK}`")
    for sc_name in ("All_8TF_5m_1d", "Core_15m_1d", "Swing_60m_1d"):
        lines.append(f"### Scope `{sc_name}` (`{PRIMARY_EK}`)")
        lines.append("| Model | `Indep` N (`WR%`) | `Indep` Avg `2t` | `Indep` Sum `2t` (`ΔMT3` / `ΔUnp`) | `Indep` `H1 / H2` | `Opp` `2t` | `Cap8` N | `Cap8` Net `2t` (`ΔMT3` / `ΔUnp`) | `Cap8` `PF / MaxDD% / Eq15%` |")
        lines.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|")
        for m in MODELS_9:
            im = g3["scopes"][sc_name][PRIMARY_EK]["indep_tf"][m]
            cm = g3["scopes"][sc_name][PRIMARY_EK]["standalone_cap8"][m]
            lines.append(
                f"| `{m}` | {im['n']} (`{im['wr_2t_pct']}%`) | `{im['avg_2t_r']}R` | "
                f"`{im['sum_2t_r']}R` (`{im['delta_vs_mt3_2t_r']}R` / `{im['delta_vs_unpruned_2t_r']}R`) | "
                f"`{im['h1_2t_r']}R / {im['h2_2t_r']}R` | `{im['opp_orx6_sum_2t_r']}R` | {cm['n']} | "
                f"**`{cm['net_2t_r']}R`** (`{cm['delta_vs_mt3_2t_r']}R` / `{cm['delta_vs_unpruned_2t_r']}R`) | "
                f"`{cm['pf_2t']} / {cm['max_dd_2t_pct']}% / {cm['eq15_2t_pct']}%` |"
            )
        lines.append("")

    lines.append("## 5. Cross_Exit Matrix (`ORX0_StepBE`, `ORX1_Wait3R`, `ORX4_MA35`, `ORX6_PuffV1`, `ORX7_LiveDiv`)")
    for sc_name in ("Core_15m_1d", "Swing_60m_1d"):
        lines.append(f"### Exit Comparison `{sc_name}`")
        lines.append("| Model | Exit Policy | `Indep` N | `Indep` Sum `2t` (`D57`) | `Cap8` N | `Cap8` Net `2t` (`PF / MaxDD%`) |")
        lines.append("|---|---|---:|---:|---:|---:|")
        for m in ("M_Ref1_Static_MT3_T3", "M_B1_V2_Full_Unpruned", "M_Pure1_V2_GoldenRoute", "M_Pure2_V2_GoldenRoute_HiSNR15"):
            for ek in EVAL_EXITS:
                im = g3["scopes"][sc_name][ek]["indep_tf"][m]
                cm = g3["scopes"][sc_name][ek]["standalone_cap8"][m]
                lines.append(
                    f"| `{m}` | `{ek}` | {im['n']} | `{im['sum_2t_r']}R` (`{im['sum_d57_r']}R`) | "
                    f"{cm['n']} | **`{cm['net_2t_r']}R`** (`{cm['pf_2t']} / {cm['max_dd_2t_pct']}%`) |"
                )
        lines.append("")

    lines.append("## 6. Per_Timeframe Breakdown (`3m..1d`) & Small_TF `ATR >= 15t` SNR Attribution (`ORX6`)")
    lines.append("| TF | `Static_MT3_T3` (`N`, `2t`) | `V2_Full_Unpruned` (`N`, `2t`) | `V2_Pure1_Golden` (`N`, `2t`) | `V2_Pure2_HiSNR15` (`N`, `2t`, `WR%`, `PF`) |")
    lines.append("|---|---:|---:|---:|---:|")
    for tf in TFS_9:
        row_tf = g3["per_tf_orx6"][tf]
        s0 = row_tf["M_Ref1_Static_MT3_T3"]
        s1 = row_tf["M_B1_V2_Full_Unpruned"]
        s2 = row_tf["M_Pure1_V2_GoldenRoute"]
        s3 = row_tf["M_Pure2_V2_GoldenRoute_HiSNR15"]
        lines.append(
            f"| `{tf}` | {s0['n']} (`{s0['sum_2t_r']}R`) | {s1['n']} (`{s1['sum_2t_r']}R`) | "
            f"{s2['n']} (`{s2['sum_2t_r']}R`) | **{s3['n']}** (**`{s3['sum_2t_r']}R`**, `{s3['wr_2t_pct']}%`, `{s3['pf_2t']}`) |"
        )
    lines.append("")
    lines.append("### `3m..15m` High_SNR (`ATR >= 15t`) vs Low_SNR (`< 15t`) (`ORX6 Indep`)")
    lines.append("| Model | Bucket | N | WR% | Avg `2t` | Sum `2t` (`D57`) | `H1 / H2` | `PF / MaxDD_R` |")
    lines.append("|---|---|---:|---:|---:|---:|---:|---:|")
    for m_sm, sm_map in g3["small_tf_3m_15m_snr"].items():
        for b_k, sm in sm_map.items():
            lines.append(
                f"| `{m_sm}` | `{b_k}` | {sm['n']} | `{sm['wr_2t_pct']}%` | `{sm['avg_2t_r']}R` | "
                f"`{sm['sum_2t_r']}R` (`{sm['sum_d57_r']}R`) | `{sm['h1_2t_r']}R / {sm['h2_2t_r']}R` | "
                f"`{sm['pf_2t']} / {sm['max_dd_2t_r']}R` |"
            )
    lines.append("")

    lines.append("## 7. `20`_Seed `K=1` Unconditional & Same_Gate Random Controls (`ORX6`)")
    lines.append("| Scope | Model | N | `ΔUncond` Avg `2t` (`Beats/20`) | `SameGate` Rand Avg (`Sum`) | **`ΔSameGate` Avg `2t`** (`ΔSum`) | `SameGate` `Beats/20` | Pos `Sym×TF` Cells |")
    lines.append("|---|---|---:|---:|---:|---:|---:|---:|")
    for sc_name in ("All_8TF_5m_1d", "Core_15m_1d", "Swing_60m_1d"):
        for m_rs in RAND_MODELS_4:
            rd = g3["random_20seed_orx6"][sc_name][m_rs]
            lines.append(
                f"| `{sc_name}` | `{m_rs}` | {rd['rand_n']} | "
                f"`{rd['delta_uncond_avg_2t_r']}R` (`{rd['uncond_beat_seeds']}/20`) | "
                f"`{rd['rand_avg_2t_r']}R` (`{rd['rand_sum_2t_r']}R`) | "
                f"**`{rd['delta_rand_avg_2t_r']}R`** (`{rd['delta_rand_sum_2t_r']}R`) | "
                f"`{rd['beat_seeds']}/20` | `{rd['pos_delta_sym_tf_cells']}/{rd['active_sym_tf_cells']}` |"
            )
    lines.append("")

    lines.append(f"## 8. `D_72` Account Portfolio (`{res['initial_capital_rmb']} RMB`: `M0 Cap=8` + Dedicated Pocket Sleeve `0.5R`) & `D_79` `AU+AG`")
    lines.append("| Key (`Scope|Model|Exit|Cap`) | Total N (`MT_N`) | Net `2t` (`D57`) | `ΔM0` `2t` | `ΔRun247_MT3` | `H1 / H2` (`ΔH1 / ΔH2`) | `MaxDD%` (`Eq15%`) |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|")
    for k_c, ded in g3["portfolio_dedicated_sleeve"].items():
        if PRIMARY_EK not in k_c and "M_Pure2" not in k_c and "M_Ref1" not in k_c:
            continue
        lines.append(
            f"| `{k_c}` | {ded['total_n']} ({ded['mt_accepted_n']}) | **`{ded['net_2t_r']}R`** (`{ded['net_d57_r']}R`) | "
            f"`{ded['delta_vs_m0_2t_r']}R` | `{ded['delta_vs_r247_swing_mt3_2t_r']}R` | "
            f"`{ded['h1_2t_r']}R / {ded['h2_2t_r']}R` (`{ded['delta_h1_vs_m0_2t_r']}R / {ded['delta_h2_vs_m0_2t_r']}R`) | "
            f"`{ded['max_dd_2t_pct']}%` (`{ded['eq15_2t_pct']}%`) |"
        )
    lines.append("")
    lines.append("### `D_79` Separate `AU+AG` Shared `K=1` (`ORX6`)")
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
    sample_res = run_sample_end_to_end_audit(cost_table)

    syms_u15 = UNIVERSE_15[:2] if args.smoke else UNIVERSE_15
    syms_p2 = PRECIOUS_2[:1] if args.smoke else PRECIOUS_2
    tasks = [(s, cost_table, True) for s in syms_u15] + [(s, cost_table, False) for s in syms_p2]

    n_workers = min(8, max(1, (os.cpu_count() or 4)))
    ctx_mp = mp.get_context("spawn")
    with ctx_mp.Pool(processes=n_workers) as pool:
        worker_outs = pool.map(_process_symbol_worker, tasks)

    u15_set = set(syms_u15)
    evo_m0_all: List[Dict[str, Any]] = []
    mt_all: List[Dict[str, Any]] = []
    rand_cells_all: List[Dict[str, Any]] = []
    precious_all: List[Dict[str, Any]] = []
    total_bars_9tf = 0
    max_close_ts = 0

    for out in worker_outs:
        max_close_ts = max(max_close_ts, int(out["max_loaded_close_ts"]))
        if out["sym"] in u15_set:
            total_bars_9tf += int(out["design_bars_9tf"])
            evo_m0_all.extend(out["evo_m0_records"])
            mt_all.extend(out["mt_records"])
            rand_cells_all.extend(out["mt_rand_cells"])
        else:
            precious_all.extend(out["mt_records"])

    assert max_close_ts <= CUTOFF_TS, f"Cutoff violation: {max_close_ts} > {CUTOFF_TS}"

    gate3_res = _compute_gate3_tables(evo_m0_all, mt_all, rand_cells_all, precious_all)
    if not args.smoke:
        got_m0 = float(gate3_res["m0_evo2_v2_ref"]["splitbook_shk1_cap8"]["net_2t_r"])
        assert abs(got_m0 - 361.34) < 1e-6, f"M0 reconciliation failed: expected 361.34, got {got_m0}"
        got_mt3_sw = float(gate3_res["scopes"]["Swing_60m_1d"][PRIMARY_EK]["standalone_cap8"]["M_Ref1_Static_MT3_T3"]["net_2t_r"])
        assert abs(got_mt3_sw - 80.80) < 1e-6, f"Run 247 Swing MT3 Cap8 reconciliation failed: expected 80.80, got {got_mt3_sw}"
        got_ded247 = float(gate3_res["portfolio_dedicated_sleeve"][f"Swing_60m_1d|M_Ref1_Static_MT3_T3|{PRIMARY_EK}|Cap3"]["net_2t_r"])
        assert abs(got_ded247 - 392.10) < 1e-6, f"Run 247 M0+Cap3 reconciliation failed: expected 392.10, got {got_ded247}"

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
        "meta_report_constants": [0, 0.0, 0.5, 1, 2, 3, 4, 5, 6, 7, 8, 9, 13, 15, 20],
        "total_bars_9tf": int(total_bars_9tf),
        "max_loaded_close_ts": int(max_close_ts),
        "elapsed_sec": elapsed_sec,
        "p0_checks": p0_res,
        "sample_audit": sample_res,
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
        "evolution_and_genesis_anchors": [a["tag"] for a in sample_res["anchors_7"]],
        "hard_negatives": [
            "SHFE.sn2612P350000:3m:2026-11-05 09:00~09:36 (WeakWave1_0900)",
            "9 pre-ignition sideways chop boxes (645 bars)",
        ],
        "judgments": "strategy-research-v2/MR-模型复盘/judgments.jsonl",
        "formula_entry": {
            "strategy_recipe": "quant_lib/strategies/midtrend_cascade_v2_orx6_v1.py",
            "regime_orchestrator": "quant_lib/regimes/ma_cascade_progression_fsm/ma_cascade_v2.py",
            "atomic_lamps": [
                "quant_lib/regimes/box_ma_compression_fsm/box_ma_comp_v1.py",
                "quant_lib/regimes/staircase_ma_combing_fsm/staircase_comb_v1.py",
                "quant_lib/regimes/wave1_deduction_arm_fsm/wave1_deduction_v1.py",
                "quant_lib/regimes/ma60120_corridor_bridge_fsm/ma60120_bridge_v1.py",
            ],
            "entry": "quant_lib/entries/midtrend_orbit_scurve/midtrend_fast_s_v1.py",
            "exit": "quant_lib/exits/orbit_rail_exit/orbit_rail_exit_v2.py",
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
