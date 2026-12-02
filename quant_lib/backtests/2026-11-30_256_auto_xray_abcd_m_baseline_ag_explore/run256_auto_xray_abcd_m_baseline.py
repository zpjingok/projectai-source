#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Run 256 (Explore · Step 1 Baseline `ABCD+M` X-Ray & Clean 15-Symbol Ex-AuAg Alignment):
  Executes the ZPJ-approved Step 1 plan strictly on `Design_2025_2026 ONLY` (`15` standard symbols,
  globally excluding `SHFE.au` & `SHFE.ag`; `Val_Look = 0`, `MT4_Look = 0`) + read-only audit of
  `live_monitor/state/incubator/` and `shadow_strategy_ledgers.json`:

  1. P0 Invariant & Frozen Integrity Suite:
     - Verifies 29 frozen `.py` modules SHA12 = 0 diff (including `smalltf_cascade_v2_w1_subledger_v1` & `orbit102035_ma3_pierce_v1`).
     - Runs `quant_lib/diagnostics` unit tests (`5/5 OK`: 5-bucket `0.00R` closure, causal truncation, `K=1e9` mirror/scale, `D-75` AST) + `core_v1` (`17/17 OK`).
  2. Clean 15-Symbol (`Ex-AuAg`) `Design_2025_2026` Baseline & Full `L1 + L2` X-Ray on Three Mainlines:
     - `Evo2_v2` (`scurve_evo2_full_routed_5m_1d_v2`, `5m..1d`): Independent `K=1` & `SplitBook_ShK1_Cap8` (`100W RMB`).
     - `FS3_Core` (`cascade_v2_fs3_core_15m_1d_v1`, `15m..1d`): Independent `K=1` & `SharedK1_Cap8` + `Blocked-Signal Shadow R`.
     - `P3_FS3_Swing` (`cascade_v2_p3_fs3_swing_60m_1d_v1`, `60m..1d`): Standalone & Dual-Sleeve (`Evo2_v2 Cap8 + P3 Cap3 @ 0.35R / 0.50R`).
  3. Special `2.0R <= MFE < 3.0R` Giveback & `orbit_rail_exit_v3` Data Verdict Lens:
     - Quantifies exact 15-symbol volume and giveback rate in `2.0R <= MFE < 3.0R` and `>= 2.5R` across `T_CLOSE25` vs `T_WICK25_REJ` (`T_CLOSE20` vs `T_WICK20_REJ`), plus L2 `puff_5_10` / `puff_10_20` / `slow_corridor` cross-tabs, and read-only 1-to-1 + `Cap8` action comparison (`2-Bar Ratchet` vs `Market Close` on `MFE>=2.0R & dC35>=3.4A & StallK` vs `Base ORX6`) to test whether `MFE 2.0R~3.0R` stall giveback is universal or isolated to 2 cases.
  4. Read-Only Forward & Rolling State Audit (`Incubator` Physical Split + `Shadow #1~#26`, 15-Symbol Filtered) + `Bucket_M` Static `samples_pool.json` Audit.
"""
from __future__ import annotations

import ast
import glob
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
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import numpy as np

os.environ.setdefault("VECLIB_MAXIMUM_THREADS", "1")
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("OMP_NUM_THREADS", "1")
warnings.filterwarnings("ignore", category=RuntimeWarning)

RUN_ID = 256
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

from e08_backtest import core_v1 as core  # noqa: E402
from e08_backtest.core_v1.data import get_symbol_tick  # noqa: E402
from e08_backtest.core_v1.report import verify_report_numbers_in_json  # noqa: E402
from live_monitor.incubator.runner import _strict_close_ts  # noqa: E402
import run171_ma102035_duckhead_r4_explore as r171  # noqa: E402
import run172_duckhead_f3_f4_pnl_diag_explore as r172  # noqa: E402
import run189_scurve_3branch_ablation_explore as r189  # noqa: E402
import run227_scurve_evo2_gate3_exit_pk as r227  # noqa: E402

from quant_lib.diagnostics import auto_xray_abcd_v1 as xray  # noqa: E402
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
from quant_lib.regimes.orbit102035_ma3_pierce_fsm import orbit102035_ma3_pierce_v1 as omp_v1  # noqa: E402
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
from quant_lib.strategies import smalltf_cascade_v2_w1_subledger_v1 as strat_sm_v1  # noqa: E402
from quant_lib.strategies.midtrend_cascade_v2_orx6_v1 import (  # noqa: E402
    MIN_SMALL_TF_ATR_TICKS,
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
UNIVERSE_15: Tuple[str, ...] = tuple(s for s in r189.UNIVERSE_15 if not xray.is_excluded_precious_symbol(s))
assert len(UNIVERSE_15) == 15, f"Expected 15 non-precious symbols, got {len(UNIVERSE_15)}"

U_GATE2_TICKS = float(r189.U_GATE2_TICKS)
TFS_8: Tuple[str, ...] = ("5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d")
TFS_CORE6: Tuple[str, ...] = ("15m", "30m", "60m", "120m", "240m", "1d")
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
SPAN_YEARS_DESIGN = max(0.1, float(CUTOFF_TS - DESIGN_START_TS) / (365.25 * 86400.0))


def _sha12(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()[:12]


def _safe_lookup_cost(cost_table: Dict[str, Dict[str, float]], sym: str) -> Dict[str, float]:
    try:
        return r227._lookup_cost(cost_table, sym)
    except Exception:
        tk = float(get_symbol_tick(sym))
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
        "cascade_v2_fs3_core_15m_1d_v1": (Path(strat_inc_core.__file__), "4130ac73aae4"),
        "cascade_v2_p3_fs3_swing_60m_1d_v1": (Path(strat_inc_p3.__file__), "28dcb4ec213b"),
        "cand_cascade_v2_fs3_core_15m_1d": (
            PROJECT_ROOT / "live_monitor/incubator/strategies/cand_cascade_v2_fs3_core_15m_1d.py",
            "1d6f371c8e70",
        ),
        "cand_cascade_v2_p3_fs3_swing_60m_1d": (
            PROJECT_ROOT / "live_monitor/incubator/strategies/cand_cascade_v2_p3_fs3_swing_60m_1d.py",
            "07ebe23e7e27",
        ),
        "smalltf_cascade_v2_w1_subledger_v1": (Path(strat_sm_v1.__file__), "16f46d76f0ed"),
        "orbit102035_ma3_pierce_v1": (Path(omp_v1.__file__), "c991f17b7466"),
    }
    shas: Dict[str, str] = {}
    for name, (fpath, exp_sha) in frozen_expected.items():
        got = _sha12(fpath)
        assert got == exp_sha, f"Frozen {name} modified: expected {exp_sha}, got {got}"
        shas[name] = got

    shas["auto_xray_abcd_v1"] = _sha12(Path(xray.__file__))
    shas["test_auto_xray_abcd_v1"] = _sha12(PROJECT_ROOT / "quant_lib/diagnostics/test_auto_xray_abcd_v1.py")
    shas["run256_script"] = _sha12(Path(__file__))

    # AST zero big_ma & D-75 zero calendar-time filter audit
    forbidden_cal_attrs = {"weekday", "isoweekday", "hour", "minute", "max_gap"}
    for check_p in (Path(__file__), Path(xray.__file__)):
        tree = ast.parse(check_p.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module and "big_ma" in node.module:
                raise AssertionError(f"Forbidden big_ma import in {check_p.name}")
            if isinstance(node, ast.Import):
                for al in node.names:
                    if "big_ma" in al.name:
                        raise AssertionError(f"Forbidden big_ma import in {check_p.name}")
            if isinstance(node, ast.Attribute) and node.attr in forbidden_cal_attrs:
                raise AssertionError(f"Forbidden calendar attr {node.attr} in {check_p.name}")
    assert not [m for m in sys.modules if "big_ma" in m], "Forbidden big_ma loaded"

    diag_ran = _run_unittest_dir("quant_lib/diagnostics")
    core_ran = _run_unittest_dir("e08_backtest/core_v1/tests")
    return {
        "p0_all_pass": True,
        "frozen_verified_count": len(frozen_expected),
        "sha12": shas,
        "diagnostics_tests_ran": int(diag_ran),
        "core_v1_tests_ran": int(core_ran),
        "val_look": 0,
        "mt4_look": 0,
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


def _simulate_climax_stall_2r_variant(
    o: np.ndarray,
    h: np.ndarray,
    l: np.ndarray,
    c: np.ndarray,
    ma35: np.ndarray,
    atr_eff: np.ndarray,
    j_entry: int,
    base_exit_idx: int,
    side: int,
    sl_price: float,
    risk_denom: float,
    cost_info: Dict[str, float],
    times_c: np.ndarray,
    base_sim: Dict[str, Any],
    *,
    action_mode: str,
) -> Dict[str, Any]:
    """Read-only diagnostic simulation on already-locked entry to test `11-28 Blueprint` Step 3 hypothesis:
    When `MFE >= 2.0R`, `d(C, MA35) >= 3.4 ATR`, and bar shows climax stall (`close` fails to expand or
    adverse rejection body/wick `>= 0.45 * range`), compare:
      - `ratchet_2bar`: tighten SL to `2-Bar` extreme ± `2 tick` (never market-dumps), vs
      - `market_close`: close immediately at bar close.
    Only intervenes strictly BEFORE `base_exit_idx`; if never triggered before `base_exit_idx`, returns exact `base_sim`.
    """
    n = len(c)
    i_end = min(int(base_exit_idx), n - 1)
    if i_end <= j_entry + 1:
        return dict(base_sim)

    ep = float(c[j_entry])
    r0 = float(risk_denom)
    tk = float(cost_info["tick"])
    p2t = float(cost_info["pure_2t_price"])
    best_fav = 0.0
    ratchet_sl: Optional[float] = None
    be_ts = base_sim.get("breakeven_close_ts")

    for cur_i in range(j_entry + 1, i_end + 1):
        oi, hi, li, ci = float(o[cur_i]), float(h[cur_i]), float(l[cur_i]), float(c[cur_i])
        # Check if an already-armed ratchet stop is hit on cur_i BEFORE base_sim exited
        if ratchet_sl is not None:
            if side == 1:
                if oi <= ratchet_sl:
                    px, rsn = oi, "sl_gap_ratchet2r"
                    gross_r = (px - ep) / r0
                    return {
                        **base_sim,
                        "exit_idx": cur_i,
                        "exit_close_ts": int(times_c[cur_i]),
                        "breakeven_close_ts": be_ts,
                        "bars_held": cur_i - j_entry,
                        "exit_reason": rsn,
                        "gross_r": gross_r,
                        "net_2t_r": gross_r - p2t / r0,
                        "net_d57_r": gross_r - float(cost_info["d57_on_price"]) / r0,
                        "intervened": True,
                    }
                if li <= ratchet_sl:
                    px, rsn = ratchet_sl, "sl_ratchet2r"
                    gross_r = (px - ep) / r0
                    return {
                        **base_sim,
                        "exit_idx": cur_i,
                        "exit_close_ts": int(times_c[cur_i]),
                        "breakeven_close_ts": be_ts,
                        "bars_held": cur_i - j_entry,
                        "exit_reason": rsn,
                        "gross_r": gross_r,
                        "net_2t_r": gross_r - p2t / r0,
                        "net_d57_r": gross_r - float(cost_info["d57_on_price"]) / r0,
                        "intervened": True,
                    }
            else:
                if oi >= ratchet_sl:
                    px, rsn = oi, "sl_gap_ratchet2r"
                    gross_r = (ep - px) / r0
                    return {
                        **base_sim,
                        "exit_idx": cur_i,
                        "exit_close_ts": int(times_c[cur_i]),
                        "breakeven_close_ts": be_ts,
                        "bars_held": cur_i - j_entry,
                        "exit_reason": rsn,
                        "gross_r": gross_r,
                        "net_2t_r": gross_r - p2t / r0,
                        "net_d57_r": gross_r - float(cost_info["d57_on_price"]) / r0,
                        "intervened": True,
                    }
                if hi >= ratchet_sl:
                    px, rsn = ratchet_sl, "sl_ratchet2r"
                    gross_r = (ep - px) / r0
                    return {
                        **base_sim,
                        "exit_idx": cur_i,
                        "exit_close_ts": int(times_c[cur_i]),
                        "breakeven_close_ts": be_ts,
                        "bars_held": cur_i - j_entry,
                        "exit_reason": rsn,
                        "gross_r": gross_r,
                        "net_2t_r": gross_r - p2t / r0,
                        "net_d57_r": gross_r - float(cost_info["d57_on_price"]) / r0,
                        "intervened": True,
                    }

        if cur_i == i_end:
            break

        fav_bar = (hi - ep) if side == 1 else (ep - li)
        if fav_bar > best_fav:
            best_fav = fav_bar

        at_v = float(atr_eff[cur_i]) if np.isfinite(atr_eff[cur_i]) and atr_eff[cur_i] > 0.0 else r0
        m35_v = float(ma35[cur_i]) if np.isfinite(ma35[cur_i]) else ci
        dc35 = (side * (ci - m35_v)) / at_v
        rng = max(hi - li, tk)
        if side == 1:
            fwd_wick = hi - max(oi, ci)
            stall_k = (ci < oi) or (fwd_wick / rng >= 0.45)
            in_prof = (ci - ep) > p2t
        else:
            fwd_wick = min(oi, ci) - li
            stall_k = (ci > oi) or (fwd_wick / rng >= 0.45)
            in_prof = (ep - ci) > p2t

        if (best_fav >= 2.0 * r0) and (dc35 >= 3.4) and stall_k and in_prof:
            if action_mode == "market_close":
                gross_r = side * (ci - ep) / r0
                return {
                    **base_sim,
                    "exit_idx": cur_i,
                    "exit_close_ts": int(times_c[cur_i]),
                    "bars_held": cur_i - j_entry,
                    "exit_reason": "climax2r_mkt_close",
                    "gross_r": gross_r,
                    "net_2t_r": gross_r - p2t / r0,
                    "net_d57_r": gross_r - float(cost_info["d57_on_price"]) / r0,
                    "intervened": True,
                }
            # 2-bar extreme ratchet
            if side == 1:
                be_px = ep + p2t
                cand = max(be_px, min(float(l[cur_i - 1]), li) - 2.0 * tk)
                if cand < ci and (ratchet_sl is None or cand > ratchet_sl):
                    ratchet_sl = cand
                    if be_ts is None:
                        be_ts = int(times_c[cur_i])
            else:
                be_px = ep - p2t
                cand = min(be_px, max(float(h[cur_i - 1]), hi) + 2.0 * tk)
                if cand > ci and (ratchet_sl is None or cand < ratchet_sl):
                    ratchet_sl = cand
                    if be_ts is None:
                        be_ts = int(times_c[cur_i])

    out = dict(base_sim)
    out["intervened"] = False
    return out


def _enrich_record_with_xray(
    base_rec: Dict[str, Any],
    o: np.ndarray,
    h: np.ndarray,
    l: np.ndarray,
    c: np.ndarray,
    l2_ctx: Dict[str, Any],
    j_loc: int,
    exit_loc: int,
    entry_p: float,
    risk_denom: float,
    exit_reason: str,
) -> Dict[str, Any]:
    traj = xray.extract_causal_holding_trajectory(
        o, h, l, c, j_loc, exit_loc, int(base_rec["side"]), entry_p, risk_denom, exit_reason=exit_reason
    )
    l2_ent = xray.tag_bar_l2_frozen_regimes(l2_ctx, j_loc, int(base_rec["side"]))
    l2_m25 = (
        xray.tag_bar_l2_frozen_regimes(l2_ctx, int(traj["milestone_25_idx"]), int(base_rec["side"]))
        if traj["milestone_25_idx"] is not None
        else None
    )
    rec = dict(base_rec)
    rec.update(traj)
    rec["l2_entry_tags"] = l2_ent
    rec["l2_m25_tags"] = l2_m25
    return rec


def _process_symbol_worker(args: Tuple[str, Dict[str, Dict[str, float]]]) -> Dict[str, Any]:
    sym, cost_table = args
    assert not xray.is_excluded_precious_symbol(sym), f"Precious symbol leaked: {sym}"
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

    evo_records: List[Dict[str, Any]] = []
    fs3_core_records: List[Dict[str, Any]] = []
    p3_swing_records: List[Dict[str, Any]] = []
    core_set = set(TFS_CORE6)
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
        l2_ctx = xray.precompute_l2_frozen_regime_tags(
            o, h, l, c, tick=tick, shared_sctx=sctx, shared_cctx_v2=cctx_v2
        )
        v2_by_sd = {
            1: scan_ma_cascade_v2_for_side(cctx_v2, 1, formulation="F2_TriGenesis_FluxAndBridge"),
            -1: scan_ma_cascade_v2_for_side(cctx_v2, -1, formulation="F2_TriGenesis_FluxAndBridge"),
        }
        atr_eff_loc = ox2_ctx["v1_ctx"]["stre_by_side"][1]["atr_eff"]
        ma35_raw = twin_v1.compute_sma(c, 35)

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

        # 1) Mainline 1: Evo2_v2 (`5m..1d`)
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

            if is_gold:
                tc = int(times_c_full[jv])
                opp = -int(sdv)
                htf_opp_tb2 = False
                for tf_p, _ in wide_parents:
                    pd = tf_data[tf_p]
                    j_p = int(np.searchsorted(pd["times_c_mono"], tc, side="right")) - 1
                    if j_p >= 0 and np.any(pd["tb_ma_mask"][opp][max(0, j_p - 2) : j_p + 1]):
                        htf_opp_tb2 = True
                        break
                if htf_opp_tb2:
                    continue

            sf_i, sm_i = [int(x) for x in sk.split("_")[:2]]
            if is_tb:
                sim_m0 = stre.simulate_tier_routed_exit_causal(
                    stre_full[sdv], jv, n_full - 1, sdv, sl_v, rk_v, cost_info, times_c_full,
                    base_exit_mode=strat_full_v1.TIER_B_BASE_EXIT_MODE,
                    policy=strat_full_v1.TIER_B_EXIT_POLICY,
                    scale_f=sf_i, scale_m=sm_i,
                )
            else:
                sim_m0 = stre.simulate_tier_routed_exit_causal(
                    stre_full[sdv], jv, n_full - 1, sdv, sl_v, rk_v, cost_info, times_c_full,
                    base_exit_mode=strat_full_v1.GOLD_BASE_EXIT_MODE,
                    policy=strat_full_v1.GOLD_EXIT_POLICY,
                    scale_f=sf_i, scale_m=sm_i,
                )
            slim_m0 = r227._slim_stre_exit(sim_m0, jv)
            ex_loc = max(jl, min(int(slim_m0["exit_idx"]) - off_w, n_loc - 1))
            base_rec = {
                "sym": sym,
                "tf": tf,
                "tf_prio": int(r189.TF_PRIORITY_SHARED.get(tf, 99)),
                "j": jv,
                "j_loc": jl,
                "side": sdv,
                "evo_tier": tier_code,
                "weight_r": 0.5 if is_tb else 1.0,
                "entry_open_ts": int(times_open_full[jv]),
                "entry_close_ts": int(times_c_full[jv]),
                "exit_close_ts": int(slim_m0["exit_close_ts"]),
                "breakeven_close_ts": slim_m0["breakeven_close_ts"],
                "net_2t_r": float(slim_m0["net_2t_r"]),
                "net_d57_r": float(slim_m0["net_d57_r"]),
                "exit_reason": str(slim_m0["exit_reason"]),
                "year_bucket": "H2_2026" if int(times_open_full[jv]) >= SPLIT_2026_TS else "H1_2025",
                "exits": {"M0": slim_m0},
            }
            evo_records.append(
                _enrich_record_with_xray(
                    base_rec, o, h, l, c, l2_ctx, jl, ex_loc, float(c[jl]), rk_v, str(slim_m0["exit_reason"])
                )
            )

        # 2) Mainline 2 (`FS3_Core 15m..1d`) & Mainline 3 (`P3_FS3_Swing 60m..1d`)
        if tf in core_set:
            rtg_ctx = precompute_rail_touch_goodk_context(o, h, l, c)
            evs_fs = mt_ent.scan_midtrend_fast_s_entries(
                o, h, l, c, tick=tick, min_j=d0_loc, min_stop_ticks=U_GATE2_TICKS,
                max_risk_atr=MAX_RISK_ATR, shared_sfsm_ctx=sctx["sfsm_ctx"],
            )
            evs_f1 = scan_rail_touch_goodk_entries(
                o, h, l, c, tick=tick, formulation=RTG_F1_RAIL_POCKET, min_j=d0_loc,
                min_stop_ticks=U_GATE2_TICKS, max_risk_atr=MAX_RISK_ATR, shared_rtg_ctx=rtg_ctx,
            )
            evs_f2 = scan_rail_touch_goodk_entries(
                o, h, l, c, tick=tick, formulation=RTG_F2_TWOBAR_PAUSE, min_j=d0_loc,
                min_stop_ticks=U_GATE2_TICKS, max_risk_atr=MAX_RISK_ATR, shared_rtg_ctx=rtg_ctx,
            )

            tf_fs3: List[Dict[str, Any]] = []
            tf_p3: List[Dict[str, Any]] = []

            for src_k, raw_l in (("fast_s", evs_fs), ("rtg_f1", evs_f1), ("rtg_f2", evs_f2)):
                for ev in raw_l:
                    jl, sdv = int(ev["j"]), int(ev["side"])
                    if not (d0_loc <= jl < n_loc - 1) or bool(evo2_pm2_loc[sdv][jl]):
                        continue
                    atr_v = float(atr_eff_loc[jl])
                    if not (math.isfinite(atr_v) and atr_v > 0.0):
                        continue
                    d_sd = v2_by_sd[sdv]
                    st_j = int(d_sd["cascade_state"][jl])
                    w1_j = bool(d_sd["is_wave1_ded_armed"][jl])
                    act_src = select_stage_specialized_source(
                        st_j, w1_j, stage_spec_mode="fs3_three_gear_fasts_f1_f2"
                    )
                    if act_src != src_k:
                        continue

                    sl_v = float(ev["sl_price"])
                    rk_v = float(ev["risk_denom"])
                    fp_i, mp_i = int(ev["scale_f"]), int(ev["scale_m"])

                    # Check FS3_Core gate (`15m..1d`, `15m` SNR >= 15t)
                    pass_fs3 = evaluate_cascade_v2_route_bar(
                        d_sd, jl, tf, route_mode="pure_golden_route",
                        enforce_small_tf_snr=(tf == "15m"),
                        atr_ticks=atr_v / tick,
                        min_small_tf_atr_ticks=MIN_SMALL_TF_ATR_TICKS,
                    )
                    # Check P3_FS3_Swing gate (`60m..1d`, `midbridge_t25_t3_cs6`)
                    pass_p3 = (tf in swing_set) and evaluate_cascade_v2_route_bar(
                        d_sd, jl, tf, route_mode="midbridge_t25_t3_cs6", enforce_small_tf_snr=False
                    ) and (st_j in (CSV2_5_BRIDGE_60120_T25, CSV2_6_GRAND_120168_T3, CSV2_7_SQUAT_FLOOR_RESUME_CS6))

                    if not (pass_fs3 or pass_p3):
                        continue

                    sim_orx6_raw = simulate_orbit_rail_exit_v2_causal(
                        ox2_ctx, jl, n_loc - 1, sdv, sl_v, rk_v, cost_info, times_c,
                        policy="ORX6_OrbitHold_PuffV1_Baton", scale_f=fp_i, scale_m=mp_i,
                    )
                    slim_orx6 = r227._slim_stre_exit(sim_orx6_raw, jl)

                    if st_j == CSV2_3_EARLY_T1_ORBIT_LEAD:
                        sim_w3_raw = simulate_orbit_rail_exit_v2_causal(
                            ox2_ctx, jl, n_loc - 1, sdv, sl_v, rk_v, cost_info, times_c,
                            policy="ORX1_Wait3R_SD2_Ref", scale_f=fp_i, scale_m=mp_i,
                        )
                        slim_a1a = r227._slim_stre_exit(sim_w3_raw, jl)
                    else:
                        slim_a1a = slim_orx6

                    # Read-only counterfactuals for 2.0R..3.0R climax-stall verdict (Step 3A/3B)
                    cf_ratch = _simulate_climax_stall_2r_variant(
                        o, h, l, c, ma35_raw, atr_eff_loc, jl, int(slim_a1a["exit_idx"]),
                        sdv, sl_v, rk_v, cost_info, times_c, slim_a1a, action_mode="ratchet_2bar",
                    )
                    cf_mkt = _simulate_climax_stall_2r_variant(
                        o, h, l, c, ma35_raw, atr_eff_loc, jl, int(slim_a1a["exit_idx"]),
                        sdv, sl_v, rk_v, cost_info, times_c, slim_a1a, action_mode="market_close",
                    )

                    if pass_fs3:
                        b_fs3 = {
                            "sym": sym,
                            "tf": tf,
                            "tf_prio": int(r189.TF_PRIORITY_SHARED.get(tf, 99)),
                            "j": jl + off_w,
                            "j_loc": jl,
                            "side": sdv,
                            "casc_state": st_j,
                            "weight_r": 1.0,
                            "entry_open_ts": int(times_open[jl]),
                            "entry_close_ts": int(times_c[jl]),
                            "exit_close_ts": int(slim_a1a["exit_close_ts"]),
                            "breakeven_close_ts": slim_a1a["breakeven_close_ts"],
                            "net_2t_r": float(slim_a1a["net_2t_r"]),
                            "net_d57_r": float(slim_a1a["net_d57_r"]),
                            "exit_reason": str(slim_a1a["exit_reason"]),
                            "year_bucket": "H2_2026" if int(times_open[jl]) >= SPLIT_2026_TS else "H1_2025",
                            "exits": {
                                "X2_A1a": slim_a1a,
                                "CF_Ratchet2R": cf_ratch,
                                "CF_MktClose2R": cf_mkt,
                            },
                        }
                        tf_fs3.append(
                            _enrich_record_with_xray(
                                b_fs3, o, h, l, c, l2_ctx, jl, int(slim_a1a["exit_idx"]),
                                float(c[jl]), rk_v, str(slim_a1a["exit_reason"]),
                            )
                        )

                    if pass_p3:
                        cf_p3_ratch = _simulate_climax_stall_2r_variant(
                            o, h, l, c, ma35_raw, atr_eff_loc, jl, int(slim_orx6["exit_idx"]),
                            sdv, sl_v, rk_v, cost_info, times_c, slim_orx6, action_mode="ratchet_2bar",
                        )
                        cf_p3_mkt = _simulate_climax_stall_2r_variant(
                            o, h, l, c, ma35_raw, atr_eff_loc, jl, int(slim_orx6["exit_idx"]),
                            sdv, sl_v, rk_v, cost_info, times_c, slim_orx6, action_mode="market_close",
                        )
                        b_p3 = {
                            "sym": sym,
                            "tf": tf,
                            "tf_prio": int(r189.TF_PRIORITY_SHARED.get(tf, 99)),
                            "j": jl + off_w,
                            "j_loc": jl,
                            "side": sdv,
                            "casc_state": st_j,
                            "weight_r": 1.0,
                            "entry_open_ts": int(times_open[jl]),
                            "entry_close_ts": int(times_c[jl]),
                            "exit_close_ts": int(slim_orx6["exit_close_ts"]),
                            "breakeven_close_ts": slim_orx6["breakeven_close_ts"],
                            "net_2t_r": float(slim_orx6["net_2t_r"]),
                            "net_d57_r": float(slim_orx6["net_d57_r"]),
                            "exit_reason": str(slim_orx6["exit_reason"]),
                            "year_bucket": "H2_2026" if int(times_open[jl]) >= SPLIT_2026_TS else "H1_2025",
                            "exits": {
                                "ORX6": slim_orx6,
                                "CF_Ratchet2R": cf_p3_ratch,
                                "CF_MktClose2R": cf_p3_mkt,
                            },
                        }
                        tf_p3.append(
                            _enrich_record_with_xray(
                                b_p3, o, h, l, c, l2_ctx, jl, int(slim_orx6["exit_idx"]),
                                float(c[jl]), rk_v, str(slim_orx6["exit_reason"]),
                            )
                        )

            tf_fs3.sort(key=lambda d: (int(d["j_loc"]), -int(d["side"])))
            tf_p3.sort(key=lambda d: (int(d["j_loc"]), -int(d["side"])))
            fs3_core_records.extend(tf_fs3)
            p3_swing_records.extend(tf_p3)

    return {
        "sym": sym,
        "max_loaded_close_ts": int(max_loaded_close_ts),
        "evo_records": evo_records,
        "fs3_core_records": fs3_core_records,
        "p3_swing_records": p3_swing_records,
    }


def _slim_report_without_trades(rep: Dict[str, Any]) -> Dict[str, Any]:
    out = dict(rep)
    out.pop("classified_trades", None)
    return out


def _evaluate_climax_2r_action_comparison(
    indep_recs: Sequence[Dict[str, Any]],
    sh_recs: Sequence[Dict[str, Any]],
    base_ek: str,
) -> Dict[str, Any]:
    """Compare Base vs Mild `2-Bar Ratchet` vs Aggressive `Market Close` on `MFE>=2.0R & dC35>=3.4A & StallK`."""
    # Step 3A: 1v1 paired on Indep stream
    base_vals = [float(r["exits"][base_ek]["net_2t_r"]) for r in indep_recs]
    ratch_vals = [float(r["exits"]["CF_Ratchet2R"]["net_2t_r"]) for r in indep_recs]
    mkt_vals = [float(r["exits"]["CF_MktClose2R"]["net_2t_r"]) for r in indep_recs]

    # Bucket D / Top 5% retention
    k5 = max(1, int(math.ceil(0.05 * len(base_vals))))
    top5_idx = sorted(range(len(base_vals)), key=lambda i: base_vals[i], reverse=True)[:k5]
    top5_base_sum = sum(base_vals[i] for i in top5_idx)
    top5_ratch_ret = 100.0 * sum(ratch_vals[i] for i in top5_idx) / max(top5_base_sum, 1e-6)
    top5_mkt_ret = 100.0 * sum(mkt_vals[i] for i in top5_idx) / max(top5_base_sum, 1e-6)

    touched_idx = [
        i for i, r in enumerate(indep_recs)
        if bool(r["exits"]["CF_Ratchet2R"].get("intervened")) or bool(r["exits"]["CF_MktClose2R"].get("intervened"))
    ]

    def _run_cap8_for_ek(ek: str) -> Dict[str, Any]:
        re_sh = r189._k1_filter_shared_cross_tf(sh_recs, ek)
        cands = []
        for r in re_sh:
            ex = r["exits"][ek]
            cands.append({
                **r,
                "tf_prio": 0,
                "exit_close_ts": int(ex["exit_close_ts"]),
                "breakeven_close_ts": ex.get("breakeven_close_ts"),
                "bars_held": int(ex["bars_held"]),
                "net_2t_r": float(ex["net_2t_r"]),
                "weight_r": 1.0,
            })
        sim_c = xray.simulate_cap_freebe_with_shadow(cands, cap_freebe=PORTFOLIO_CAP_FREEBE)
        l1_c = xray.build_l1_ledger_report(
            sim_c["accepted_trades"], universe_symbols=UNIVERSE_15, span_years=SPAN_YEARS_DESIGN
        )
        return {
            "accepted_n": l1_c["n_closed"],
            "sum_2t_r": l1_c["sum_2t_r"],
            "h1_2t_r": l1_c["h1_2025_2t_r"],
            "h2_2t_r": l1_c["h2_2026_2t_r"],
            "max_dd_r": l1_c["max_dd_r"],
            "mar_r": l1_c["mar_r"],
            "ex_top2_sum_2t_r": l1_c["breadth_15sym"]["ex_top2_sum_2t_r"],
            "symbol_median_2t_r": l1_c["breadth_15sym"]["symbol_median_2t_r"],
        }

    cap8_base = _run_cap8_for_ek(base_ek)
    cap8_ratch = _run_cap8_for_ek("CF_Ratchet2R")
    cap8_mkt = _run_cap8_for_ek("CF_MktClose2R")

    return {
        "affected_trades_indep_n": len(touched_idx),
        "step3a_1v1_indep": {
            "base_sum_2t_r": round(sum(base_vals), 2),
            "ratchet_2bar_sum_2t_r": round(sum(ratch_vals), 2),
            "ratchet_2bar_delta_r": round(sum(ratch_vals) - sum(base_vals), 2),
            "ratchet_2bar_top5pct_retention_pct": round(top5_ratch_ret, 2),
            "mkt_close_sum_2t_r": round(sum(mkt_vals), 2),
            "mkt_close_delta_r": round(sum(mkt_vals) - sum(base_vals), 2),
            "mkt_close_top5pct_retention_pct": round(top5_mkt_ret, 2),
        },
        "step3b_cap8_account": {
            "base": cap8_base,
            "ratchet_2bar": cap8_ratch,
            "mkt_close": cap8_mkt,
        },
    }


def audit_live_monitor_forward_and_incubator() -> Dict[str, Any]:
    """Read-only `L1` audit of `live_monitor/state/incubator/*.json` & `shadow_strategy_ledgers.json` (15 symbols)."""
    bars_cache: Dict[Tuple[str, str], Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]] = {}

    def _get_bars(sym: str, tf: str) -> Optional[Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]]:
        key = (sym, tf)
        if key in bars_cache:
            return bars_cache[key]
        tf_clean = tf.split("->")[-1].strip()
        try:
            bs = r171.load_bars_strict(sym, tf_clean, CUTOFF_TS + 30 * 86400)
        except Exception:
            bs = []
        if not bs:
            bars_cache[key] = None  # type: ignore[assignment]
            return None
        t_open = np.array([int(b["time"]) for b in bs], dtype=np.int64)
        o, h, l, c = r171.bars_to_arrays(bs)
        bars_cache[key] = (t_open, o, h, l, c)
        return bars_cache[key]

    inc_dir = PROJECT_ROOT / "live_monitor/state/incubator"
    trading_tracks: List[Dict[str, Any]] = []
    probe_tracks: List[Dict[str, Any]] = []

    for jp in sorted(inc_dir.glob("*.json")):
        if jp.name == "signals_index.json":
            continue
        d = json.loads(jp.read_text(encoding="utf-8"))
        sid = str(d.get("strategy_id", jp.stem))
        sdate = str(d.get("start_date", "2026-11-28"))
        start_ts = int(core.epoch_shanghai_wall_clock(f"{sdate[:10]}T00:00:00+08:00"))
        is_probe = sid.startswith(("regime_", "exit_", "cand_goodk_", "cand_ma_spoon_"))

        sigs = d.get("signals") or []
        rolling_closed: List[Dict[str, Any]] = []
        fwd_closed: List[Dict[str, Any]] = []
        fwd_open_n = 0
        auag_filtered_n = 0

        for s in sigs:
            sym = str(s.get("symbol", ""))
            if xray.is_excluded_precious_symbol(sym):
                auag_filtered_n += 1
                continue
            ent = s.get("entry") or {}
            mod = s.get("model") or {}
            res = s.get("result") or {}
            ent_ts = int(ent.get("time", s.get("signal_time", 0)))
            is_true_fwd = bool(ent_ts >= start_ts)
            status = str(mod.get("status", res.get("status", ""))).lower()
            if status != "closed":
                if is_true_fwd:
                    fwd_open_n += 1
                continue

            r2t = mod.get("net_2t_r", res.get("net_2t_r"))
            if r2t is None:
                continue
            tf_m = str(s.get("micro_tf", "60m"))
            side = 1 if str(s.get("direction", "long")).lower() == "long" else -1
            ep = float(ent.get("price", 0.0))
            rk = float(ent.get("risk", 0.0))
            ex_ts = int(mod.get("exit_time", ent_ts))
            bh = int(mod.get("bars_held", 0))
            rsn = str(mod.get("reason", ""))

            mfe_v = max(0.0, float(r2t))
            m25_t = xray.MILESTONE_NONE
            b_arrs = _get_bars(sym, tf_m)
            if b_arrs is not None and ep > 0.0 and rk > 0.0:
                t_op, o_b, h_b, l_b, c_b = b_arrs
                j_idx = int(np.searchsorted(t_op, ent_ts, side="left"))
                if 0 <= j_idx < len(t_op) and int(t_op[j_idx]) == ent_ts:
                    ex_idx = min(len(t_op) - 1, j_idx + max(bh, 0))
                    trj = xray.extract_causal_holding_trajectory(
                        o_b, h_b, l_b, c_b, j_idx, ex_idx, side, ep, rk, exit_reason=rsn
                    )
                    mfe_v = float(trj["mfe_r"])
                    m25_t = str(trj["milestone_25_type"])

            rec_c = {
                "sym": sym,
                "tf": tf_m,
                "side": side,
                "entry_close_ts": ent_ts,
                "exit_close_ts": ex_ts,
                "bars_held": bh,
                "mfe_r": mfe_v,
                "net_2t_r": float(r2t),
                "exit_reason": rsn,
                "milestone_25_type": m25_t,
            }
            if is_true_fwd:
                fwd_closed.append(rec_c)
            else:
                rolling_closed.append(rec_c)

        roll_rep = xray.build_l1_ledger_report(rolling_closed)
        fwd_rep = xray.build_l1_ledger_report(fwd_closed)
        row_summary = {
            "strategy_id": sid,
            "track_class": "Atomic_Probe" if is_probe else "Trading_Strategy",
            "start_date": sdate,
            "auag_filtered_signals": auag_filtered_n,
            "rolling_u15_closed_n": roll_rep["n_closed"],
            "rolling_u15_sum_2t_r": roll_rep["sum_2t_r"],
            "rolling_u15_buckets_n": {k: roll_rep["buckets"][k]["n"] for k in xray.BUCKET_ORDER},
            "true_forward_u15_closed_n": fwd_rep["n_closed"],
            "true_forward_u15_open_n": fwd_open_n,
            "true_forward_u15_sum_2t_r": fwd_rep["sum_2t_r"],
            "true_forward_u15_buckets_n": {k: fwd_rep["buckets"][k]["n"] for k in xray.BUCKET_ORDER},
        }
        if is_probe:
            probe_tracks.append(row_summary)
        else:
            trading_tracks.append(row_summary)

    # Active Shadow #1~#26 (`forward_since_2026_11_09`)
    sh_path = PROJECT_ROOT / "live_monitor/state/shadow_strategy_ledgers.json"
    shadow_rows: List[Dict[str, Any]] = []
    if sh_path.exists():
        sh_json = json.loads(sh_path.read_text(encoding="utf-8"))
        fwd_dict = (sh_json.get("standalone_strategies") or {}).get("forward_since_2026_11_09") or {}
        for sid, sdata in fwd_dict.items():
            c_pos = sdata.get("closed_positions") or []
            o_pos = sdata.get("open_positions") or []
            u15_closed: List[Dict[str, Any]] = []
            auag_c = 0
            for p in c_pos:
                sym = str(p.get("symbol", p.get("sym", "")))
                if xray.is_excluded_precious_symbol(sym):
                    auag_c += 1
                    continue
                u15_closed.append({
                    "sym": sym,
                    "tf": str(p.get("micro_tf", p.get("pair", ""))),
                    "side": int(p.get("side", 1)),
                    "entry_close_ts": int(p.get("entry_close_ts", p.get("entry_ts", 0))),
                    "exit_close_ts": int(p.get("exit_close_ts", p.get("exit_time", 0))),
                    "bars_held": int(p.get("bars_held", 0)),
                    "mfe_r": float(p.get("best_fav_r", max(0.0, float(p.get("net_2t_r", 0.0))))),
                    "net_2t_r": float(p.get("net_2t_r", 0.0)),
                    "exit_reason": str(p.get("exit_reason", "")),
                })
            u15_open_n = sum(
                1 for p in o_pos if not xray.is_excluded_precious_symbol(str(p.get("symbol", p.get("sym", ""))))
            )
            rep_s = xray.build_l1_ledger_report(u15_closed)
            shadow_rows.append({
                "strategy_id": sid,
                "auag_closed_filtered": auag_c,
                "u15_closed_n": rep_s["n_closed"],
                "u15_open_n": int(u15_open_n),
                "u15_sum_2t_r": rep_s["sum_2t_r"],
                "u15_wr_pct": rep_s["wr_2t_pct"],
                "u15_buckets_n": {k: rep_s["buckets"][k]["n"] for k in xray.BUCKET_ORDER},
                "u15_buckets_r": {k: rep_s["buckets"][k]["sum_2t_r"] for k in xray.BUCKET_ORDER},
            })

    shadow_tot_closed = sum(r["u15_closed_n"] for r in shadow_rows)
    shadow_tot_r = round(sum(r["u15_sum_2t_r"] for r in shadow_rows), 2)
    return {
        "incubator_track_quota_audit": {
            "trading_strategy_tracks_count": len(trading_tracks),
            "atomic_probe_tracks_count": len(probe_tracks),
            "proposed_trading_cap": 8,
            "exceeds_trading_cap_by": max(0, len(trading_tracks) - 8),
        },
        "incubator_trading_tracks": trading_tracks,
        "incubator_probe_tracks": probe_tracks,
        "shadow_26_forward_u15": {
            "strategies_count": len(shadow_rows),
            "aggregate_u15_closed_n": shadow_tot_closed,
            "aggregate_u15_sum_2t_r": shadow_tot_r,
            "per_strategy": shadow_rows,
        },
    }


def main() -> None:
    t0 = time.time()
    print("[Run 256] Step 1/5: Running P0 checks & 31 frozen SHA12 audits...")
    p0_info = run_p0_checks()

    cost_table = r172.r147.r123.load_full_cost_table()
    n_workers = min(8, os.cpu_count() or 4)
    print(f"[Run 256] Step 2/5: Scanning 15 symbols (Ex-AuAg) across {n_workers} spawn workers...")
    ctx = mp.get_context("spawn")
    with ctx.Pool(processes=n_workers) as pool:
        worker_outs = pool.map(_process_symbol_worker, [(sym, cost_table) for sym in UNIVERSE_15])

    max_close_seen = max(int(w["max_loaded_close_ts"]) for w in worker_outs)
    assert max_close_seen <= CUTOFF_TS, f"Cutoff exceeded: {max_close_seen} > {CUTOFF_TS}"

    evo_all = [r for w in worker_outs for r in w["evo_records"]]
    fs3_all = [r for w in worker_outs for r in w["fs3_core_records"]]
    p3_all = [r for w in worker_outs for r in w["p3_swing_records"]]

    print("[Run 256] Step 3/5: Building 15-Symbol Indep & Cap_FreeBE=8 ABCD+L2 reports...")
    # --- 1) Evo2_v2 (`5m..1d`) ---
    evo_indep_raw = r189._filter_indep_tf_union(evo_all, "M0", TFS_8)
    # Indep report at unweighted 1R per trade AND weighted (Tier_B 0.5R)
    evo_indep_1r = [{**r, "weight_r": 1.0} for r in evo_indep_raw]
    evo_indep_l1 = xray.build_l1_ledger_report(evo_indep_1r, universe_symbols=UNIVERSE_15, span_years=SPAN_YEARS_DESIGN)
    evo_indep_l2 = xray.build_l2_regime_crosstab_report(evo_indep_l1["classified_trades"])

    sh_evo_g = r189._k1_filter_shared_cross_tf(
        [r for r in evo_all if int(r["evo_tier"]) != evo2.EVO_TIER_B_V2_EARLY_REV], "M0"
    )
    sh_evo_b = r189._k1_filter_shared_cross_tf(
        [r for r in evo_all if int(r["evo_tier"]) == evo2.EVO_TIER_B_V2_EARLY_REV], "M0"
    )
    evo_cap8_cands = [
        {**r, "book_prio": 0, "weight_r": 1.0} for r in sh_evo_g
    ] + [
        {**r, "book_prio": 1, "weight_r": 0.5} for r in sh_evo_b
    ]
    # Exact Run 252/253 tie-break check + shadow crowding attribution
    evo_cap8_sim = xray.simulate_cap_freebe_with_shadow(
        evo_cap8_cands, cap_freebe=PORTFOLIO_CAP_FREEBE, strict_same_close_busy=True
    )
    evo_cap8_l1 = xray.build_l1_ledger_report(
        evo_cap8_sim["accepted_trades"], universe_symbols=UNIVERSE_15, span_years=SPAN_YEARS_DESIGN
    )

    # --- 2) FS3_Core (`15m..1d`) ---
    fs3_indep_raw = r189._filter_indep_tf_union(fs3_all, "X2_A1a", TFS_CORE6)
    fs3_indep_l1 = xray.build_l1_ledger_report(fs3_indep_raw, universe_symbols=UNIVERSE_15, span_years=SPAN_YEARS_DESIGN)
    fs3_indep_l2 = xray.build_l2_regime_crosstab_report(fs3_indep_l1["classified_trades"])

    sh_fs3 = [{**r, "tf_prio": 0} for r in r189._k1_filter_shared_cross_tf(fs3_all, "X2_A1a")]
    fs3_cap8_sim = xray.simulate_cap_freebe_with_shadow(sh_fs3, cap_freebe=PORTFOLIO_CAP_FREEBE)
    fs3_cap8_l1 = xray.build_l1_ledger_report(
        fs3_cap8_sim["accepted_trades"], universe_symbols=UNIVERSE_15, span_years=SPAN_YEARS_DESIGN
    )

    # --- 3) P3_FS3_Swing (`60m..1d`) ---
    p3_indep_raw = r189._filter_indep_tf_union(p3_all, "ORX6", TFS_SWING4)
    p3_indep_l1 = xray.build_l1_ledger_report(p3_indep_raw, universe_symbols=UNIVERSE_15, span_years=SPAN_YEARS_DESIGN)
    p3_indep_l2 = xray.build_l2_regime_crosstab_report(p3_indep_l1["classified_trades"])

    sh_p3 = [{**r, "tf_prio": 0} for r in r189._k1_filter_shared_cross_tf(p3_all, "ORX6")]
    p3_cap8_sim = xray.simulate_cap_freebe_with_shadow(sh_p3, cap_freebe=PORTFOLIO_CAP_FREEBE)
    p3_cap8_l1 = xray.build_l1_ledger_report(
        p3_cap8_sim["accepted_trades"], universe_symbols=UNIVERSE_15, span_years=SPAN_YEARS_DESIGN
    )
    p3_cap3_sim = xray.simulate_cap_freebe_with_shadow(sh_p3, cap_freebe=3)

    # Dual-Sleeve 100W Account (`Evo2_v2 Cap8 + P3_FS3 Cap3 @ 0.35R / 0.50R`)
    dual_035_trades = list(evo_cap8_sim["accepted_trades"]) + [
        {**r, "weight_r": 0.35} for r in p3_cap3_sim["accepted_trades"]
    ]
    dual_050_trades = list(evo_cap8_sim["accepted_trades"]) + [
        {**r, "weight_r": 0.50} for r in p3_cap3_sim["accepted_trades"]
    ]
    dual_035_l1 = xray.build_l1_ledger_report(dual_035_trades, universe_symbols=UNIVERSE_15, span_years=SPAN_YEARS_DESIGN)
    dual_050_l1 = xray.build_l1_ledger_report(dual_050_trades, universe_symbols=UNIVERSE_15, span_years=SPAN_YEARS_DESIGN)

    # --- 4) Step 3 Verdict Lens: `MFE >= 2.0R & dC35 >= 3.4A & StallK` (`orbit_rail_exit_v3` pre-check) ---
    verdict_2r_fs3 = _evaluate_climax_2r_action_comparison(fs3_indep_raw, fs3_all, "X2_A1a")
    verdict_2r_p3 = _evaluate_climax_2r_action_comparison(p3_indep_raw, p3_all, "ORX6")

    print("[Run 256] Step 4/5: Auditing live_monitor (Incubator + Shadow #1~#26) & Bucket_M samples_pool...")
    live_audit = audit_live_monitor_forward_and_incubator()

    key_pools = [
        PROJECT_ROOT / p
        for p in sorted(glob.glob("quant_lib/**/samples_pool.json", recursive=True))
    ]
    bucket_m_audit = xray.audit_samples_pools_static(key_pools, universe_15=UNIVERSE_15)

    elapsed_s = round(time.time() - t0, 2)
    results: Dict[str, Any] = {
        "run_id": RUN_ID,
        "title": "Step 1 Baseline ABCD+M X-Ray & Clean 15-Symbol (Ex-AuAg) Alignment",
        "design_window": f"{DESIGN_START} .. {DATA_CUTOFF}",
        "universe_15": list(UNIVERSE_15),
        "excluded_precious": ["KQ.i@SHFE.au", "KQ.i@SHFE.ag"],
        "elapsed_sec": elapsed_s,
        "p0": p0_info,
        "baselines_15sym": {
            "Evo2_v2_5m_1d": {
                "indep_k1": _slim_report_without_trades(evo_indep_l1),
                "l2_crosstabs_indep": evo_indep_l2,
                "cap8_splitbook": {
                    **_slim_report_without_trades(evo_cap8_l1),
                    "rejected_by_cap_n": evo_cap8_sim["rejected_by_cap_n"],
                    "blocked_signal_sum_2t_r": evo_cap8_sim["blocked_signal_sum_2t_r"],
                    "blocked_signal_avg_2t_r": evo_cap8_sim["blocked_signal_avg_2t_r"],
                    "shadow_crowding_by_holder_bucket": evo_cap8_sim["shadow_crowding_by_holder_bucket"],
                },
            },
            "FS3_Core_15m_1d": {
                "indep_k1": _slim_report_without_trades(fs3_indep_l1),
                "l2_crosstabs_indep": fs3_indep_l2,
                "cap8_shared": {
                    **_slim_report_without_trades(fs3_cap8_l1),
                    "rejected_by_cap_n": fs3_cap8_sim["rejected_by_cap_n"],
                    "blocked_signal_sum_2t_r": fs3_cap8_sim["blocked_signal_sum_2t_r"],
                    "blocked_signal_avg_2t_r": fs3_cap8_sim["blocked_signal_avg_2t_r"],
                    "shadow_crowding_by_holder_bucket": fs3_cap8_sim["shadow_crowding_by_holder_bucket"],
                },
            },
            "P3_FS3_Swing_60m_1d": {
                "indep_k1": _slim_report_without_trades(p3_indep_l1),
                "l2_crosstabs_indep": p3_indep_l2,
                "cap8_shared": {
                    **_slim_report_without_trades(p3_cap8_l1),
                    "rejected_by_cap_n": p3_cap8_sim["rejected_by_cap_n"],
                    "blocked_signal_sum_2t_r": p3_cap8_sim["blocked_signal_sum_2t_r"],
                    "blocked_signal_avg_2t_r": p3_cap8_sim["blocked_signal_avg_2t_r"],
                    "shadow_crowding_by_holder_bucket": p3_cap8_sim["shadow_crowding_by_holder_bucket"],
                },
            },
            "Dual_Sleeve_100W_Account": {
                "Evo2_Cap8_Plus_P3_Cap3_035R": _slim_report_without_trades(dual_035_l1),
                "Evo2_Cap8_Plus_P3_Cap3_050R": _slim_report_without_trades(dual_050_l1),
            },
        },
        "orbit_rail_exit_v3_climax2r_verdict": {
            "FS3_Core_15m_1d": verdict_2r_fs3,
            "P3_FS3_Swing_60m_1d": verdict_2r_p3,
        },
        "live_monitor_u15_audit": live_audit,
        "bucket_m_static_audit": bucket_m_audit,
    }

    out_json = RUN_DIR / "results.json"
    out_json.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[Run 256] Step 5/5: Saved {out_json} in {elapsed_s:.2f}s")

    # Quick console summary for verification
    for name, node in results["baselines_15sym"].items():
        if "indep_k1" in node:
            i1 = node["indep_k1"]
            c8 = node.get("cap8_splitbook") or node.get("cap8_shared")
            print(
                f"  {name}: Indep n={i1['n_closed']} sum={i1['sum_2t_r']}R | "
                f"Cap8 n={c8['n_closed']} sum={c8['sum_2t_r']}R DD={c8['max_dd_r']}R MAR={c8['mar_r']} "
                f"ExTop2={c8['breadth_15sym']['ex_top2_sum_2t_r']}R Med={c8['breadth_15sym']['symbol_median_2t_r']}R "
                f"BlockedShadow={c8['blocked_signal_sum_2t_r']}R"
            )
    print("  Climax2R FS3_Core:", json.dumps(verdict_2r_fs3["step3a_1v1_indep"]))
    print("  Climax2R P3_Swing:", json.dumps(verdict_2r_p3["step3a_1v1_indep"]))


if __name__ == "__main__":
    main()
