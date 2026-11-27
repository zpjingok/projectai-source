#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Run 246 (Explore · D-78 Gate 3 · Exit & Mid-Trend Re-Entry Sandbox):
  1. Gate 1 Refinement Audit on All 13 ZPJ `STR-V2-0015` Orbit Benchmarks
     (`S-0001..S-0709` + newly added `S-0754`, `S-0756`, `S-0758`) & 9 Pre-Trend Sideways Chop Boxes (`645` bars),
     verifying `ma2035_orbit_v2.py` vs `ma2035_orbit_v1.py` (`climax_stall_flag` orthogonalization,
     `S-0758` `11-26 00:00` violent V-smash `rail_break_pulse`, `S-0756` `50/60` linear micro-kiss + `120/168` floor).
  2. Gate 3 Decoupled Mid-Trend Entry × 4-Layer Stack × 5 Orbit Exits Sandbox (`Design_2025_2026 ONLY`):
     - Regime Stack (`quant_lib/regimes/ma2035_orbit_fsm/ma2035_orbit_v2.py`, `F2_LinearParallel_Channel`):
       `T3_DUAL_FLOOR`, `Stacked_T2_T3`, `AnyOrbit_T1_T2_T3` vs `Raw` control.
     - Entry (`quant_lib/entries/midtrend_orbit_scurve/midtrend_fast_s_v1.py`):
       `SMA5_GK`, `SMA10_SYNC_GK`, and `Union_FastS_GK` (both non-`Evo2` `[j-2..j+2]` incremental & full atomic `D-72`).
     - Paired Exits (`quant_lib/exits/orbit_rail_exit/orbit_rail_exit_v1.py`, fixed entry & initial stop):
       `ORX0_StepBE_Base`, `ORX1_Wait3R_SD2_Ref`, `ORX2_RailBreak_ClimaxBE`,
       `ORX3_Post15R_RailBreak_Ratchet`, `ORX4_OuterMA35_Ride`.
     - Matched `20`-seed random baselines (`ΔRS_2t`), `1,000,000 RMB` (`1R = 3,000 RMB`) `Cap_FreeBE=8` standalone
       accounts, separate `D-79` `au+ag` shared-`K=1` ledger, and `D-72` portfolio combination diagnostics
       alongside frozen `M0_Evo2_V2_Base` (`+361.34R` exact reconciliation).

Hard Locks:
  - `Design_2025_2026 ONLY` (`Val_Look = 0`, `MT4_Look = 0`).
  - Zero edits to frozen `.py` modules or `live_monitor/`.
  - Strictly ZERO `big_ma_background` (`MA100/175/300`) imports and ZERO calendar time-gap parameters (`D-75`).

Usage:
    .venv/bin/python quant_lib/backtests/2026-11-27_246_midtrend_orbit_stack_gate3_exit_ag_explore/run246_midtrend_orbit_stack_gate3_exit.py --smoke
    .venv/bin/python quant_lib/backtests/2026-11-27_246_midtrend_orbit_stack_gate3_exit_ag_explore/run246_midtrend_orbit_stack_gate3_exit.py
"""
from __future__ import annotations

import argparse
import ast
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

RUN_ID = 246
RUN_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = RUN_DIR.parents[2]

R171_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-21_171_ma102035_duckhead_r4_ag_explore"
R172_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-21_172_duckhead_f3_f4_pnl_diag_ag_explore"
R189_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-23_189_scurve_3branch_ablation_ag_explore"
R222_DIR = PROJECT_ROOT / "quant_lib/backtests/2026-11-25_222_v3_c8_s0584_rescue_and_c2_exits_ag_explore"
R227_DIR = PROJECT_ROOT / "quant_lib/backtests/2026-11-26_227_scurve_evo2_gate3_exit_pk_ag_explore"

for _p in (
    PROJECT_ROOT,
    PROJECT_ROOT / "research-ui",
    PROJECT_ROOT / "live_monitor",
    R171_DIR,
    R172_DIR,
    R189_DIR,
    R222_DIR,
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
from quant_lib.exits.orbit_rail_exit import orbit_rail_exit_v1 as ox_mod  # noqa: E402
from quant_lib.exits.orbit_rail_exit.orbit_rail_exit_v1 import (  # noqa: E402
    ORBIT_EXIT_POLICIES,
    precompute_orbit_exit_context,
    simulate_orbit_rail_exit_causal,
)
from quant_lib.exits.scurve_tier_routed_exit import v1 as stre  # noqa: E402
from quant_lib.regimes.kline_primitives import two_bar_k as tbk  # noqa: E402
from quant_lib.regimes.ma2035_orbit_fsm import ma2035_orbit_v1 as orb_v1  # noqa: E402
from quant_lib.regimes.ma2035_orbit_fsm import ma2035_orbit_v2 as orb_v2  # noqa: E402
from quant_lib.regimes.ma2035_orbit_fsm.ma2035_orbit_v2 import (  # noqa: E402
    STK_T1_EARLY_2035_ONLY,
    STK_T2_SINGLE_FLOOR_ORBIT,
    STK_T3_DUAL_FLOOR_ORBIT,
    STK_T5_DECAY_EXIT_WARN,
    precompute_four_layer_stack_v2_context,
    scan_four_layer_stack_v2_for_side,
    scan_ma2035_orbit_v2_for_side,
)
from quant_lib.regimes.multi_ma_s_fsm import v5_ignition_refined as mma_v5  # noqa: E402
from quant_lib.regimes.twin_ma_floor_fsm import v1 as twin_v1  # noqa: E402
from quant_lib.strategies import midtrend_orbit_stack_s_v1 as strat_mt_v1  # noqa: E402
from quant_lib.strategies import scurve_evo2_full_routed_5m_1d_v1 as strat_full_v1  # noqa: E402
from quant_lib.strategies import scurve_evo2_full_routed_5m_1d_v2 as strat_full_v2  # noqa: E402
from quant_lib.strategies import scurve_evolved_v2_routed_v1 as strat_routed  # noqa: E402

DESIGN_START = r189.DESIGN_START
DESIGN_START_TS = int(r189.DESIGN_START_TS)
DATA_CUTOFF = r189.DATA_CUTOFF
CUTOFF_TS = int(r189.CUTOFF_TS)
SPLIT_2026_TS = int(r189.SPLIT_2026_TS)
UNIVERSE_15: Tuple[str, ...] = tuple(r189.UNIVERSE_15)
PRECIOUS_2: Tuple[str, ...] = ("KQ.i@SHFE.au", "KQ.i@SHFE.ag")
U_GATE2_TICKS = float(r189.U_GATE2_TICKS)

TFS_8: Tuple[str, ...] = ("5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d")
TFS_CORE6: Tuple[str, ...] = ("15m", "30m", "60m", "120m", "240m", "1d")
TFS_SWING4: Tuple[str, ...] = ("60m", "120m", "240m", "1d")
PARENT_TFS: Tuple[str, ...] = ("15m", "30m", "60m", "120m", "240m", "1d", "2d", "4d", "8d")
ALL_LOAD_TFS: Tuple[str, ...] = ("5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d", "2d", "4d", "8d")
TF_RANK: Dict[str, int] = {tf_n: idx for idx, tf_n in enumerate(ALL_LOAD_TFS)}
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
PORTFOLIO_CAP_FREEBE = 8
SEPARATE_MT_CAP_FREEBE = 3
WARMUP_STACK_BARS = 420
MAX_RISK_ATR = 3.5
N_RAND_SEEDS = 20
ROUTED_EK = "Routed"

ALL_13_SAMPLES: Tuple[str, ...] = (
    "S-0001",
    "S-0002",
    "S-0003",
    "S-0004",
    "S-0010",
    "S-0405",
    "S-0506",
    "S-0694",
    "S-0698",
    "S-0709",
    "S-0754",
    "S-0756",
    "S-0758",
)

MODELS_MT: Tuple[str, ...] = (
    "MT0_Raw_Union_NonEvo2",
    "MT1_T3_SMA5_GK",
    "MT2_T3_SMA10_Sync_GK",
    "MT3_T3_Union_FastS_GK",
    "MT4_Stacked_T2T3_Union_FastS_GK",
    "MT5_AnyOrbit_T1T2T3_Union_FastS_GK",
    "MT4_FullAtomic_WithEvo2",
)

RS_MODELS: Tuple[str, ...] = (
    "MT1_T3_SMA5_GK",
    "MT3_T3_Union_FastS_GK",
    "MT4_Stacked_T2T3_Union_FastS_GK",
    "MT5_AnyOrbit_T1T2T3_Union_FastS_GK",
)

MODEL_TO_POOL: Dict[str, str] = {
    "MT0_Raw_Union_NonEvo2": "Raw",
    "MT1_T3_SMA5_GK": "T3",
    "MT2_T3_SMA10_Sync_GK": "T3",
    "MT3_T3_Union_FastS_GK": "T3",
    "MT4_Stacked_T2T3_Union_FastS_GK": "T2T3",
    "MT5_AnyOrbit_T1T2T3_Union_FastS_GK": "T1T2T3",
    "MT4_FullAtomic_WithEvo2": "T2T3",
}


def _sha12(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()[:12]


def _det_seed(tag: str, seed_idx: int) -> int:
    return int(hashlib.md5(f"r246|{tag}|{seed_idx}".encode("utf-8")).hexdigest()[:8], 16)


def _safe_lookup_cost(cost_table: Dict[str, Dict[str, float]], sym: str) -> Dict[str, float]:
    try:
        return r227._lookup_cost(cost_table, sym)
    except Exception:
        try:
            tk = float(get_symbol_tick(sym))
        except Exception:
            if "au" in sym.lower():
                tk = 0.02
            elif "ag" in sym.lower():
                tk = 1.0
            elif "sn" in sym.lower():
                tk = 2.0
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
    if tf in ("5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d", "2d"):
        return int(_strict_close_ts(bar, tf))
    return int(bar["time"]) + int(TF_SEC.get(tf, 3600))


def _is_gold_rec(r: Dict[str, Any]) -> bool:
    return int(r["evo_tier"]) in (evo2.EVO_TIER_A_V2_ALIGNED, evo2.EVO_TIER_C_IT_REFINED)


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


def _summarize_trade_list(trades: Sequence[Dict[str, Any]], *, ek: str) -> Dict[str, Any]:
    n = len(trades)
    if n == 0:
        return {
            "n": 0,
            "wr_2t_pct": 0.0,
            "avg_2t_r": 0.0,
            "avg_d57_r": 0.0,
            "sum_2t_r": 0.0,
            "sum_d57_r": 0.0,
            "h1_2t_r": 0.0,
            "h2_2t_r": 0.0,
            "pf_2t": 0.0,
            "max_dd_2t_r": 0.0,
            "eq15_2t_pct": 0.0,
            "avg_bars_held": 0.0,
        }
    ordered = sorted(trades, key=lambda t: (int(t["exits"][ek]["exit_close_ts"]), int(t["entry_close_ts"])))
    v2 = [float(t["exits"][ek]["net_2t_r"]) for t in ordered]
    vd = [float(t["exits"][ek]["net_d57_r"]) for t in ordered]
    bh = [float(t["exits"][ek]["bars_held"]) for t in ordered]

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
        "avg_d57_r": round(sum_d / n, 4),
        "sum_2t_r": round(sum_2, 2),
        "sum_d57_r": round(sum_d, 2),
        "h1_2t_r": round(h1, 2),
        "h2_2t_r": round(h2, 2),
        "pf_2t": round(pf_2, 2),
        "max_dd_2t_r": round(mdd, 2),
        "eq15_2t_pct": round(eq15_2_pct, 2),
        "avg_bars_held": round(sum(bh) / n, 1),
    }


def run_p0_checks() -> Dict[str, Any]:
    frozen_expected = {
        "scurve_evolved_v2": (Path(evo2.__file__), "9ce5cabe2cfb"),
        "scurve_tier_routed_exit_v1": (Path(stre.__file__), "08d62ae63ccb"),
        "two_bar_k": (Path(tbk.__file__), "9b218bded52a"),
        "twin_ma_floor_fsm_v1": (Path(twin_v1.__file__), "e13ee9b030d4"),
        "ma2035_orbit_v1": (Path(orb_v1.__file__), "5c18a08749e4"),
        "scurve_evo2_full_routed_5m_1d_v1": (Path(strat_full_v1.__file__), "8ee37272c799"),
        "scurve_evo2_full_routed_5m_1d_v2": (Path(strat_full_v2.__file__), "d74e0f7b076a"),
    }
    shas: Dict[str, str] = {}
    for name, (fpath, exp_sha) in frozen_expected.items():
        got = _sha12(fpath)
        assert got == exp_sha, f"Frozen {name} modified: expected {exp_sha}, got {got}"
        shas[name] = got

    shas["ma2035_orbit_v2"] = _sha12(Path(orb_v2.__file__))
    shas["midtrend_fast_s_v1"] = _sha12(Path(mt_ent.__file__))
    shas["orbit_rail_exit_v1"] = _sha12(Path(ox_mod.__file__))
    shas["midtrend_orbit_stack_s_v1"] = _sha12(Path(strat_mt_v1.__file__))
    shas["run246_script"] = _sha12(Path(__file__))

    # Confirm zero big_ma_background / MA(100,175,300) imports in AST & sys.modules
    for check_p in (
        Path(__file__),
        Path(orb_v2.__file__),
        Path(mt_ent.__file__),
        Path(ox_mod.__file__),
        Path(strat_mt_v1.__file__),
    ):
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
    ov1_ran = _run_unittest("quant_lib.regimes.ma2035_orbit_fsm.test_ma2035_orbit_v1")
    ov2_ran = _run_unittest("quant_lib.regimes.ma2035_orbit_fsm.test_ma2035_orbit_v2")
    ent_ran = _run_unittest("quant_lib.entries.midtrend_orbit_scurve.test_midtrend_fast_s_v1")
    ext_ran = _run_unittest("quant_lib.exits.orbit_rail_exit.test_orbit_rail_exit_v1")
    twn_ran = _run_unittest("quant_lib.regimes.twin_ma_floor_fsm.test_v1")

    # Live causal truncation check on KQ.i@CFFEX.IM 15m
    bars_15 = r171.load_bars_strict("KQ.i@CFFEX.IM", "15m", CUTOFF_TS)[-900:]
    o, h, l, c = r171.bars_to_arrays(bars_15)
    cut = len(c) - 180
    s_full = precompute_four_layer_stack_v2_context(o, h, l, c)
    s_pref = precompute_four_layer_stack_v2_context(o[:cut], h[:cut], l[:cut], c[:cut])
    for sd in (1, -1):
        df = scan_four_layer_stack_v2_for_side(s_full, sd)
        dp = scan_four_layer_stack_v2_for_side(s_pref, sd)
        assert np.array_equal(df["stack_tier"][:cut], dp["stack_tier"])
        assert np.array_equal(df["rail_break_pulse"][:cut], dp["rail_break_pulse"])

    ev_f = [(e["j"], e["side"], round(e["risk_denom"], 6)) for e in mt_ent.scan_midtrend_fast_s_entries(o, h, l, c, 0.2) if e["j"] < cut]
    ev_p = [(e["j"], e["side"], round(e["risk_denom"], 6)) for e in mt_ent.scan_midtrend_fast_s_entries(o[:cut], h[:cut], l[:cut], c[:cut], 0.2)]
    assert ev_f == ev_p, "Causal truncation diff in scan_midtrend_fast_s_entries"

    return {
        "p0_all_pass": True,
        "sha12": shas,
        "core_v1_tests_ran": int(core_ran),
        "orbit_v1_v2_tests_ran": int(ov1_ran + ov2_ran),
        "entry_exit_twin_tests_ran": int(ent_ran + ext_ran + twn_ran),
        "causal_truncation_diff": 0,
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


def run_gate1_v2_audit(cost_table: Dict[str, Dict[str, float]]) -> Dict[str, Any]:
    sample_rows: List[Dict[str, Any]] = []
    v1_hits_10 = 0
    v2_hits_10 = 0
    opp_fp_v2 = 0
    new3_entry_hits = 0

    for sid in ALL_13_SAMPLES:
        meta, bars = _load_sample_bars_with_fallback(sid)
        cid = meta["contract_id"]
        sym = cid.split(":", 1)[1] if ":" in cid else cid
        tf = meta["timeframe"]
        sd = 1 if str(meta["evolution_direction"]).lower() == "long" else -1

        ts = np.array([int(b["time"]) for b in bars], dtype=np.int64)
        times_c = ts + int(TF_SEC.get(tf.lstrip("s"), 900))
        o = np.array([float(b["open"]) for b in bars], dtype=np.float64)
        h = np.array([float(b["high"]) for b in bars], dtype=np.float64)
        l = np.array([float(b["low"]) for b in bars], dtype=np.float64)
        c = np.array([float(b["close"]) for b in bars], dtype=np.float64)

        s20 = [s for s in meta["ma_segments"] if s["period"] == 20]
        s35 = [s for s in meta["ma_segments"] if s["period"] == 35]
        t0 = max(min(int(s["start_time"]) for s in s20), min(int(s["start_time"]) for s in s35))
        t1 = min(max(int(s["end_time"]) for s in s20), max(int(s["end_time"]) for s in s35))
        idx = np.where((ts >= t0) & (ts <= t1))[0]
        i0, i1 = int(idx[0]), int(idx[-1])
        nb = i1 - i0 + 1
        sl = slice(i0, i1 + 1)

        c_v1 = orb_v1.precompute_four_layer_stack_context(o, h, l, c)
        c_v2 = precompute_four_layer_stack_v2_context(o, h, l, c)

        d1 = c_v1["stack_by_form"]["F2_LinearParallel_Channel"][sd]
        d2 = c_v2["stack_by_form"]["F2_LinearParallel_Channel"][sd]
        d2_opp = c_v2["stack_by_form"]["F2_LinearParallel_Channel"][-sd]
        orb2 = c_v2["orb2035_ctx"]["formulations"]["F2_LinearParallel_Channel"][sd]

        v1_stk = int(np.sum(d1["is_stacked_trend"][sl]))
        v1_t5 = int(np.sum(d1["stack_tier"][sl] == STK_T5_DECAY_EXIT_WARN))
        v2_t1 = int(np.sum(d2["stack_tier"][sl] == STK_T1_EARLY_2035_ONLY))
        v2_t2 = int(np.sum(d2["stack_tier"][sl] == STK_T2_SINGLE_FLOOR_ORBIT))
        v2_t3 = int(np.sum(d2["stack_tier"][sl] == STK_T3_DUAL_FLOOR_ORBIT))
        v2_stk = v2_t2 + v2_t3
        v2_t5 = int(np.sum(d2["stack_tier"][sl] == STK_T5_DECAY_EXIT_WARN))
        opp_stk = int(np.sum(d2_opp["is_stacked_trend"][sl]))

        if v1_stk >= 8:
            v1_hits_10 += 1
        if v2_stk >= 8:
            v2_hits_10 += 1
        opp_fp_v2 += opp_stk

        cost_info = _safe_lookup_cost(cost_table, sym)
        tick = float(cost_info["tick"])
        evs = mt_ent.scan_midtrend_fast_s_entries(
            o, h, l, c, tick=tick, min_stop_ticks=2.0, shared_sfsm_ctx=c_v2["sfsm_ctx"]
        )
        in_win_evs = [
            e for e in evs
            if e["side"] == sd and i0 <= e["j"] <= i1 and bool(d2["is_any_orbit_trend"][e["j"]])
        ]
        n_sma5 = sum(1 for e in in_win_evs if e["has_sma5_gk"])
        n_sma10 = sum(1 for e in in_win_evs if e["has_sma10_sync_gk"])
        if sid in ("S-0754", "S-0756", "S-0758") and len(in_win_evs) >= 1:
            new3_entry_hits += 1

        # Simulate first mid-trend entry across ORX0..ORX4 for sample-level attribution
        ox_ctx = precompute_orbit_exit_context(o, h, l, c, shared_orb_v2_ctx=c_v2["orb2035_ctx"])
        first_ev_exits: Dict[str, float] = {}
        if in_win_evs:
            e0 = in_win_evs[0]
            for pol in ORBIT_EXIT_POLICIES:
                sim_e = simulate_orbit_rail_exit_causal(
                    ox_ctx, e0["j"], len(c) - 1, sd, e0["sl_price"], e0["risk_denom"],
                    cost_info, times_c, policy=pol, scale_f=e0["scale_f"], scale_m=e0["scale_m"],
                )
                first_ev_exits[pol] = round(float(sim_e["net_2t_r"]), 2)

        rb_after = [k for k in range(max(i0 + 4, i1 - 3), min(len(c), i1 + 20)) if bool(orb2["rail_break_pulse"][k])]
        rb_dt = (rb_after[0] - i1) if rb_after else None
        g_pos = float(sd) * c_v2["orb2035_ctx"]["g_raw_pos"]
        dead_after = [k for k in range(i1, len(c)) if np.isfinite(g_pos[k]) and g_pos[k] <= 0.0]
        dead_dt = (dead_after[0] - i1) if dead_after else None

        sample_rows.append({
            "sid": sid,
            "sym": sym,
            "tf": tf,
            "dir": meta["evolution_direction"],
            "n_bars": nb,
            "v1_stacked": v1_stk,
            "v1_t5_false_decay": v1_t5,
            "v2_t1": v2_t1,
            "v2_t2": v2_t2,
            "v2_t3": v2_t3,
            "v2_stacked": v2_stk,
            "v2_t5_in_win": v2_t5,
            "opp_stacked": opp_stk,
            "sma5_gk_hits": n_sma5,
            "sma10_sync_gk_hits": n_sma10,
            "rail_break_dt_vs_end": rb_dt,
            "dead20x35_dt_vs_end": dead_dt,
            "first_entry_exits_2t_r": first_ev_exits,
        })

    # 9-box pre-trend chop benchmark (645 bars, identical to Run 244 & Run 245)
    sids_chop_10 = ["S-0436", "S-0688", "S-0694", "S-0696", "S-0698", "S-0700", "S-0702", "S-0705", "S-0707", "S-0709"]
    tot_chop = fp_2035 = fp_stk = fp_t3 = 0
    for sid in sids_chop_10:
        meta, bars = _load_sample_bars_with_fallback(sid)
        o = np.array([float(b["open"]) for b in bars], dtype=np.float64)
        h = np.array([float(b["high"]) for b in bars], dtype=np.float64)
        l = np.array([float(b["low"]) for b in bars], dtype=np.float64)
        c = np.array([float(b["close"]) for b in bars], dtype=np.float64)
        sctx = precompute_four_layer_stack_v2_context(o, h, l, c)
        t2i = {int(b["time"]): i for i, b in enumerate(bars)}
        s35s = sorted([s for s in meta["ma_segments"] if s["period"] == 35], key=lambda x: x["start_time"])
        s50s = sorted([s for s in meta["ma_segments"] if s["period"] == 50], key=lambda x: x["start_time"])
        s60s = sorted([s for s in meta["ma_segments"] if s["period"] == 60], key=lambda x: x["start_time"])
        m35, m50, m60 = twin_v1.compute_sma(c, 35), twin_v1.compute_sma(c, 50), twin_v1.compute_sma(c, 60)
        atr = sctx["orb2035_ctx"]["atr14"]
        sp_arr = (np.maximum.reduce([m35, m50, m60]) - np.minimum.reduce([m35, m50, m60])) / np.where(
            atr > 0.0, atr, np.nan
        )
        for ep_idx, s35 in enumerate(s35s):
            s50 = min(s50s, key=lambda x: abs(x["start_time"] - s35["start_time"]))
            s60 = min(s60s, key=lambda x: abs(x["start_time"] - s35["start_time"]))
            u0 = min(t2i[int(s35["start_time"])], t2i[int(s50["start_time"])], t2i[int(s60["start_time"])])
            if not (sid == "S-0696" and ep_idx == 1) and sid != "S-0705":
                found = None
                for end_i in range(u0 - 4, max(150, u0 - 500), -3):
                    for win in (75, 60):
                        st_i = end_i - win + 1
                        if st_i < 75:
                            continue
                        atr_m = float(np.nanmean(atr[st_i : end_i + 1]))
                        rng_atr = float(h[st_i : end_i + 1].max() - l[st_i : end_i + 1].min()) / max(atr_m, 1e-9)
                        er = abs(c[end_i] - c[st_i]) / max(float(np.abs(np.diff(c[st_i : end_i + 1])).sum()), 1e-9)
                        p85 = float(np.nanpercentile(sp_arr[st_i : end_i + 1], 85))
                        if rng_atr <= 7.5 and er <= 0.14 and p85 <= 1.40:
                            found = (st_i, end_i)
                            break
                    if found:
                        break
                if found is None:
                    found = (max(75, u0 - 79), u0 - 5)
                b0, b1 = found
                tot_chop += b1 - b0 + 1
                for sd_c in (1, -1):
                    dc = sctx["stack_by_form"]["F2_LinearParallel_Channel"][sd_c]
                    fp_2035 += int(np.sum(dc["act_2035"][b0 : b1 + 1]))
                    fp_stk += int(np.sum(dc["is_stacked_trend"][b0 : b1 + 1]))
                    fp_t3 += int(np.sum(dc["stack_tier"][b0 : b1 + 1] == STK_T3_DUAL_FLOOR_ORBIT))

    chop_stk_pct = round(100.0 * fp_stk / max(tot_chop, 1), 2)
    chop_t3_pct = round(100.0 * fp_t3 / max(tot_chop, 1), 2)
    chop_2035_pct = round(100.0 * fp_2035 / max(tot_chop, 1), 2)

    s758_row = next(r for r in sample_rows if r["sid"] == "S-0758")
    g1_pass = (
        v2_hits_10 == 13
        and opp_fp_v2 == 0
        and chop_stk_pct <= 5.0
        and s758_row["v2_t5_in_win"] == 0
        and (s758_row["rail_break_dt_vs_end"] is not None and s758_row["rail_break_dt_vs_end"] <= 5)
        and new3_entry_hits == 3
    )

    return {
        "gate1_v2_pass": bool(g1_pass),
        "v1_hits_13": int(v1_hits_10),
        "v2_hits_13": int(v2_hits_10),
        "opp_stacked_fp_total": int(opp_fp_v2),
        "new3_entry_coverage": int(new3_entry_hits),
        "chop_9boxes": {
            "total_bars": int(tot_chop),
            "fp_2035_only_pct": chop_2035_pct,
            "fp_stacked_t2_t3_pct": chop_stk_pct,
            "fp_dual_floor_t3_pct": chop_t3_pct,
        },
        "samples_13": sample_rows,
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

    tf_data: Dict[str, Dict[str, Any]] = {}
    parent_set = set(PARENT_TFS)
    max_loaded_close_ts = 0

    load_tfs = ALL_LOAD_TFS if compute_m0 else TFS_8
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

    design_bars_8tf = sum(int(tf_data[tf]["design_bars"]) for tf in TFS_8 if tf in tf_data)
    evo_m0_records: List[Dict[str, Any]] = []
    mt_records: List[Dict[str, Any]] = []
    mt_rand_cells: List[Dict[str, Any]] = []

    for tf in TFS_8:
        cd = tf_data.get(tf)
        if cd is None or cd["d0"] is None or cd["n"] < 70:
            continue
        d0_full = int(cd["d0"])
        n_full = int(cd["n"])
        o_full, h_full, l_full, c_full = cd["o"], cd["h"], cd["l"], cd["c"]
        times_open_full, times_c_full = cd["times_open"], cd["times_c"]

        # 1) Frozen M0_Evo2_V2_Base exact reconciliation & Evo2 overlap mask
        evo2_pm2_full = {1: np.zeros(n_full, dtype=bool), -1: np.zeros(n_full, dtype=bool)}
        min_j_v2 = max(0, d0_full - 90)
        evo_res = evo2.scan_scurve_evolved_v2(
            o_full, h_full, l_full, c_full, times=times_open_full, mode="full_ab_it", min_j=min_j_v2
        )
        for ev in evo_res["events"]:
            jv, sdv = int(ev["j"]), int(ev["side"])
            if 0 <= jv < n_full:
                evo2_pm2_full[sdv][max(0, jv - 2) : min(n_full, jv + 3)] = True

        if compute_m0:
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

        # 2) Mid-Trend 4-Layer Orbit Stack + Fast S-Curve + 5 Orbit Exits on Design slice (+420b warmup)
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
        ox_ctx = precompute_orbit_exit_context(o, h, l, c, shared_orb_v2_ctx=sctx["orb2035_ctx"])
        atr_eff_pos = ox_ctx["stre_by_side"][1]["atr_eff"]

        evs_mt = mt_ent.scan_midtrend_fast_s_entries(
            o, h, l, c, tick=tick, min_j=d0_loc, min_stop_ticks=U_GATE2_TICKS,
            max_risk_atr=MAX_RISK_ATR, shared_sfsm_ctx=sctx["sfsm_ctx"],
        )

        tf_mt_recs: List[Dict[str, Any]] = []
        for ev in evs_mt:
            jl = int(ev["j"])
            sdv = int(ev["side"])
            if not (d0_loc <= jl < n_loc - 1):
                continue
            atr_eff_t = float(atr_eff_pos[jl])
            if not (math.isfinite(atr_eff_t) and atr_eff_t > 0.0):
                continue

            j_full = jl + off_w
            ov_evo2 = bool(evo2_pm2_full[sdv][j_full])
            d_stk = scan_four_layer_stack_v2_for_side(sctx, sdv, formulation="F2_LinearParallel_Channel")
            tier_j = int(d_stk["stack_tier"][jl])
            is_t3 = tier_j == STK_T3_DUAL_FLOOR_ORBIT
            is_t2t3 = bool(d_stk["is_stacked_trend"][jl])
            is_any_orb = bool(d_stk["is_any_orbit_trend"][jl])

            has5 = bool(ev["has_sma5_gk"])
            has10 = bool(ev["has_sma10_sync_gk"])
            non_evo = not ov_evo2

            mpass = {
                "MT0_Raw_Union_NonEvo2": non_evo,
                "MT1_T3_SMA5_GK": non_evo and is_t3 and has5,
                "MT2_T3_SMA10_Sync_GK": non_evo and is_t3 and has10,
                "MT3_T3_Union_FastS_GK": non_evo and is_t3 and (has5 or has10),
                "MT4_Stacked_T2T3_Union_FastS_GK": non_evo and is_t2t3 and (has5 or has10),
                "MT5_AnyOrbit_T1T2T3_Union_FastS_GK": non_evo and is_any_orb and (has5 or has10),
                "MT4_FullAtomic_WithEvo2": is_t2t3 and (has5 or has10),
            }
            if not any(mpass.values()):
                continue

            sl_v = float(ev["sl_price"])
            rk_v = float(ev["risk_denom"])
            fp_i, mp_i = int(ev["scale_f"]), int(ev["scale_m"])

            exits_dict: Dict[str, Any] = {}
            for pol in ORBIT_EXIT_POLICIES:
                sim_p = simulate_orbit_rail_exit_causal(
                    ox_ctx, jl, n_loc - 1, sdv, sl_v, rk_v, cost_info, times_c,
                    policy=pol, scale_f=fp_i, scale_m=mp_i,
                )
                exits_dict[pol] = r227._slim_stre_exit(sim_p, jl)

            rec = {
                "sym": sym,
                "tf": tf,
                "j": j_full,
                "j_loc": jl,
                "side": sdv,
                "stack_tier": tier_j,
                "has_sma5_gk": has5,
                "has_sma10_sync_gk": has10,
                "overlap_evo2_pm2": ov_evo2,
                "f_p": fp_i,
                "m_p": mp_i,
                "rk_atr_ratio": float(rk_v / atr_eff_t),
                "entry_close_ts": int(times_c[jl]),
                "year_bucket": "H2_2026" if int(times_open[jl]) >= SPLIT_2026_TS else "H1_2025",
                "mt_pass": mpass,
                "exits": exits_dict,
            }
            tf_mt_recs.append(rec)
            mt_records.append(rec)

        # 3) 20-seed matched-gate, matched-risk-ratio, matched-exit random baseline per (sym, tf)
        if tf_mt_recs and compute_m0:
            pools: Dict[Tuple[str, int], np.ndarray] = {}
            lo_j = max(d0_loc, 45)
            hi_j = n_loc - 1
            valid_ae = np.isfinite(atr_eff_pos) & (atr_eff_pos >= tick)
            idx_range = np.arange(n_loc)
            in_rng = (idx_range >= lo_j) & (idx_range < hi_j) & valid_ae
            for sd_val in (1, -1):
                d_s = scan_four_layer_stack_v2_for_side(sctx, sd_val, formulation="F2_LinearParallel_Channel")
                pools[("Raw", sd_val)] = np.flatnonzero(in_rng)
                pools[("T3", sd_val)] = np.flatnonzero(in_rng & (d_s["stack_tier"] == STK_T3_DUAL_FLOOR_ORBIT))
                pools[("T2T3", sd_val)] = np.flatnonzero(in_rng & d_s["is_stacked_trend"])
                pools[("T1T2T3", sd_val)] = np.flatnonzero(in_rng & d_s["is_any_orbit_trend"])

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
                    rk_q = abs(float(c[jr_i]) - sl_r)
                sim_r = simulate_orbit_rail_exit_causal(
                    ox_ctx, jr_i, n_loc - 1, sd_v, sl_r, rk_q, cost_info, times_c,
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
                # If pool has fewer non-overlapping episodes than k_target, scale unbiased mean to k_target
                if 0 < picked < k_target:
                    acc_val = (acc_val / float(picked)) * float(k_target)
                    picked = k_target
                return (acc_val, picked)

            for m_rs in RS_MODELS:
                gated_tf = [r for r in tf_mt_recs if r["mt_pass"][m_rs]]
                if not gated_tf:
                    continue
                pk_name = MODEL_TO_POOL[m_rs]
                for ek in ORBIT_EXIT_POLICIES:
                    ind_kept = r189._filter_indep_tf_union(gated_tf, ek, (tf,))
                    if not ind_kept:
                        continue
                    seed_sums_same = np.zeros(N_RAND_SEEDS, dtype=np.float64)
                    seed_sums_uncond = np.zeros(N_RAND_SEEDS, dtype=np.float64)
                    actual_sum = sum(float(r["exits"][ek]["net_2t_r"]) for r in ind_kept)
                    used_cnt = 0

                    for sd_val in (1, -1):
                        sub_sd = [r for r in ind_kept if int(r["side"]) == sd_val]
                        if not sub_sd:
                            continue
                        pool_same = pools[(pk_name, sd_val)]
                        pool_raw = pools[("Raw", sd_val)]
                        if len(pool_same) == 0:
                            pool_same = pool_raw
                        if len(pool_raw) == 0:
                            continue
                        used_cnt += len(sub_sd)
                        for s_idx in range(N_RAND_SEEDS):
                            rng_s = np.random.default_rng(_det_seed(f"same|{sym}|{tf}|{m_rs}|{ek}|{sd_val}", s_idx))
                            rng_u = np.random.default_rng(_det_seed(f"uncd|{sym}|{tf}|{m_rs}|{ek}|{sd_val}", s_idx))
                            v_s, _ = _sample_k1_nonoverlap_sum(pool_same, sub_sd, sd_val, ek, rng_s)
                            v_u, _ = _sample_k1_nonoverlap_sum(pool_raw, sub_sd, sd_val, ek, rng_u)
                            seed_sums_same[s_idx] += v_s
                            seed_sums_uncond[s_idx] += v_u

                    if used_cnt > 0:
                        mt_rand_cells.append({
                            "model": m_rs,
                            "ek": ek,
                            "sym": sym,
                            "tf": tf,
                            "cnt": int(used_cnt),
                            "actual_sum_2t": float(actual_sum),
                            "seed_sums_2t": [float(x) for x in seed_sums_same],
                            "uncond_seed_sums_2t": [float(x) for x in seed_sums_uncond],
                        })

    return {
        "sym": sym,
        "max_loaded_close_ts": int(max_loaded_close_ts),
        "design_bars_8tf": int(design_bars_8tf),
        "evo_m0_records": evo_m0_records,
        "mt_records": mt_records,
        "mt_rand_cells": mt_rand_cells,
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
            "rand_n": 0,
            "rand_avg_2t_r": 0.0,
            "rand_sum_2t_r": 0.0,
            "delta_rand_avg_2t_r": 0.0,
            "delta_rand_sum_2t_r": 0.0,
            "beat_seeds": 0,
            "active_sym_tf_cells": 0,
            "pos_delta_sym_tf_cells": 0,
        }
    tot_cnt = sum(int(c["cnt"]) for c in cells)
    tot_act = sum(float(c["actual_sum_2t"]) for c in cells)
    seed_sums = np.zeros(N_RAND_SEEDS, dtype=np.float64)
    uncond_sums = np.zeros(N_RAND_SEEDS, dtype=np.float64)
    pos_cells = 0
    for c in cells:
        arr = np.array(c["seed_sums_2t"], dtype=np.float64)
        u_arr = np.array(c.get("uncond_seed_sums_2t", c["seed_sums_2t"]), dtype=np.float64)
        seed_sums += arr
        uncond_sums += u_arr
        if float(c["actual_sum_2t"]) > float(np.mean(arr)):
            pos_cells += 1

    mean_sum = float(np.mean(seed_sums))
    u_mean_sum = float(np.mean(uncond_sums))
    act_avg = tot_act / max(tot_cnt, 1)
    rand_avg = mean_sum / max(tot_cnt, 1)
    u_rand_avg = u_mean_sum / max(tot_cnt, 1)
    beats = int(np.sum(tot_act > seed_sums))
    u_beats = int(np.sum(tot_act > uncond_sums))
    return {
        "rand_n": int(tot_cnt),
        "rand_avg_2t_r": round(rand_avg, 4),
        "rand_sum_2t_r": round(mean_sum, 2),
        "delta_rand_avg_2t_r": round(act_avg - rand_avg, 4),
        "delta_rand_sum_2t_r": round(tot_act - mean_sum, 2),
        "beat_seeds": int(beats),
        "uncond_rand_avg_2t_r": round(u_rand_avg, 4),
        "delta_uncond_avg_2t_r": round(act_avg - u_rand_avg, 4),
        "uncond_beat_seeds": int(u_beats),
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
    """Simulate two independent Cap_FreeBE sleeves (`M0 Cap=8` + `MidTrend Cap=3` at `0.5R`)
    and compute exact chronological combined equity curve (`net_2t_r`, `max_dd_2t_pct`, `eq15_2t_pct`).
    """
    # Filter accepted trades in each independent sleeve via _simulate_account_portfolio's exact FreeBE rule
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
                "book": bname,
            })
        return accepted

    acc_m0 = _accepted_events([("Gold", sh_gold_m0, ROUTED_EK, 1.0, 0), ("TierB", sh_tb_m0, ROUTED_EK, 0.5, 1)], PORTFOLIO_CAP_FREEBE)
    acc_mt = _accepted_events([("MidTrend", sh_mt, mt_ek, mt_weight, 0)], mt_cap_freebe)
    merged = sorted(acc_m0 + acc_mt, key=lambda d: (d["exit_close_ts"], d["entry_close_ts"]))

    # Fixed 1R = 0.3% of initial 1,000,000 RMB (matching r227._simulate_account_portfolio)
    risk_pct = float(r189.RISK_PCT_PER_TRADE) * 100.0
    cum_r = pk_r = mdd_r = 0.0
    for ev in merged:
        cum_r += ev["w_2t_r"]
        if cum_r > pk_r:
            pk_r = cum_r
        if (pk_r - cum_r) > mdd_r:
            mdd_r = pk_r - cum_r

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


def _k1_filter_shared_group(trades: Sequence[Dict[str, Any]], ek: str, group_key: str) -> List[Dict[str, Any]]:
    """Shared K=1 filter across an entire asset group (e.g. `D-79` `au+ag` unified K=1)."""
    tagged = []
    for t in trades:
        c = dict(t)
        c["sym"] = group_key
        tagged.append(c)
    kept = r189._k1_filter_shared_cross_tf(tagged, ek)
    return kept


def _compute_gate3_tables(
    evo_m0_records: Sequence[Dict[str, Any]],
    mt_records: Sequence[Dict[str, Any]],
    all_rand_cells: Sequence[Dict[str, Any]],
    precious_records: Sequence[Dict[str, Any]],
) -> Dict[str, Any]:
    # 1) Exact M0_Evo2_V2_Base baseline reconciliation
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
        for ek in ORBIT_EXIT_POLICIES:
            ind_map: Dict[str, Any] = {}
            sh_map: Dict[str, Any] = {}
            cap8_map: Dict[str, Any] = {}
            rs_map: Dict[str, Any] = {}

            for m in MODELS_MT:
                gated = [r for r in sub_mt if r["mt_pass"][m]]
                ind_kept = r189._filter_indep_tf_union(gated, ek, sc_tfs)
                sh_kept = r189._k1_filter_shared_cross_tf(gated, ek)
                ind_map[m] = _summarize_trade_list(ind_kept, ek=ek)
                sh_map[m] = _summarize_trade_list(sh_kept, ek=ek)
                cap8_map[m] = r227._simulate_account_portfolio(
                    [("MidTrend", sh_kept, ek, 1.0, 0)],
                    cap_freebe=PORTFOLIO_CAP_FREEBE,
                )
                if m in RS_MODELS:
                    rs_map[m] = _aggregate_random_baseline(all_rand_cells, m, ek, sc_tfs)

            by_ek[ek] = {
                "indep_tf": ind_map,
                "shared_k1": sh_map,
                "standalone_cap8": cap8_map,
                "random_20seed": rs_map,
            }

        # Add delta vs ORX0_StepBE_Base for paired exit comparison
        base_ek = "ORX0_StepBE_Base"
        for ek in ORBIT_EXIT_POLICIES:
            for m in MODELS_MT:
                b_ind = float(by_ek[base_ek]["indep_tf"][m]["sum_2t_r"])
                b_cap = float(by_ek[base_ek]["standalone_cap8"][m]["net_2t_r"])
                by_ek[ek]["indep_tf"][m]["delta_vs_stepbe_2t_r"] = round(
                    float(by_ek[ek]["indep_tf"][m]["sum_2t_r"]) - b_ind, 2
                )
                by_ek[ek]["standalone_cap8"][m]["delta_vs_stepbe_2t_r"] = round(
                    float(by_ek[ek]["standalone_cap8"][m]["net_2t_r"]) - b_cap, 2
                )

        scope_tables[sc_name] = by_ek

    # Per-TF breakdown across 5m..1d for key models & exits
    per_tf: Dict[str, Dict[str, Dict[str, Any]]] = {
        ek: {m: {} for m in ("MT1_T3_SMA5_GK", "MT3_T3_Union_FastS_GK", "MT4_Stacked_T2T3_Union_FastS_GK")}
        for ek in ("ORX0_StepBE_Base", "ORX2_RailBreak_ClimaxBE", "ORX3_Post15R_RailBreak_Ratchet", "ORX4_OuterMA35_Ride")
    }
    for ek in per_tf:
        for m in per_tf[ek]:
            gated = [r for r in mt_records if r["mt_pass"][m]]
            ind_all = r189._filter_indep_tf_union(gated, ek, TFS_8)
            for tf in TFS_8:
                per_tf[ek][m][tf] = _summarize_trade_list([r for r in ind_all if r["tf"] == tf], ek=ek)

    # Portfolio combination diagnostics alongside M0_Evo2_V2_Base (Shared Cap=8 vs Dedicated Cap=8+3)
    combo_diag: Dict[str, Any] = {}
    b_m0_net = float(m0_splitbook_cap8["net_2t_r"])
    b_m0_h1 = float(m0_splitbook_cap8["h1_2t_r"])
    b_m0_h2 = float(m0_splitbook_cap8["h2_2t_r"])
    for sc_name in ("Core_15m_1d", "Swing_60m_1d"):
        tf_set = set(scopes[sc_name])
        for m in ("MT3_T3_Union_FastS_GK", "MT4_Stacked_T2T3_Union_FastS_GK"):
            for ek in ORBIT_EXIT_POLICIES:
                sh_mt = r189._k1_filter_shared_cross_tf(
                    [r for r in mt_records if (r["tf"] in tf_set and r["mt_pass"][m])], ek
                )
                shared_c8 = r227._simulate_account_portfolio(
                    [
                        ("Gold", sh_gold_m0, ROUTED_EK, 1.0, 0),
                        ("TierB", sh_tb_m0, ROUTED_EK, 0.5, 1),
                        ("MidTrend", sh_mt, ek, 0.5, 2),
                    ],
                    cap_freebe=PORTFOLIO_CAP_FREEBE,
                )
                shared_c8["delta_vs_m0_2t_r"] = round(float(shared_c8["net_2t_r"]) - b_m0_net, 2)

                ded_c8_3 = _simulate_dedicated_dual_sleeve(sh_gold_m0, sh_tb_m0, sh_mt, ek, mt_weight=0.5)
                ded_c8_3["delta_vs_m0_2t_r"] = round(float(ded_c8_3["net_2t_r"]) - b_m0_net, 2)
                ded_c8_3["delta_h1_vs_m0_2t_r"] = round(float(ded_c8_3["h1_2t_r"]) - b_m0_h1, 2)
                ded_c8_3["delta_h2_vs_m0_2t_r"] = round(float(ded_c8_3["h2_2t_r"]) - b_m0_h2, 2)

                combo_diag[f"{sc_name}|{m}|{ek}"] = {
                    "shared_cap8": shared_c8,
                    "dedicated_cap8_plus_3": ded_c8_3,
                }

    # D-79 Separate Precious Metals (au + ag unified K=1) ledger
    precious_diag: Dict[str, Any] = {}
    for sc_name in ("Core_15m_1d", "Swing_60m_1d"):
        tf_set = set(scopes[sc_name])
        for m in ("MT3_T3_Union_FastS_GK", "MT4_Stacked_T2T3_Union_FastS_GK"):
            for ek in ("ORX0_StepBE_Base", "ORX2_RailBreak_ClimaxBE", "ORX3_Post15R_RailBreak_Ratchet", "ORX4_OuterMA35_Ride"):
                sub_p = [r for r in precious_records if r["tf"] in tf_set and r["mt_pass"][m]]
                sh_au_ag = _k1_filter_shared_group(sub_p, ek, "AU_AG_SHARED_D79")
                precious_diag[f"{sc_name}|{m}|{ek}"] = _summarize_trade_list(sh_au_ag, ek=ek)

    return {
        "m0_evo2_v2_ref": {
            "indep_tf": m0_indep,
            "splitbook_shk1_cap8": m0_splitbook_cap8,
        },
        "scopes": scope_tables,
        "per_tf_indep": per_tf,
        "portfolio_combo": combo_diag,
        "precious_d79_shared_k1": precious_diag,
    }


def _evaluate_verdicts(gate1: Dict[str, Any], g3: Dict[str, Any]) -> Dict[str, Any]:
    scopes = g3["scopes"]
    m0_dd = float(g3["m0_evo2_v2_ref"]["splitbook_shk1_cap8"]["max_dd_2t_pct"])

    entry_pass_cfgs: List[str] = []
    for sc_name in ("Core_15m_1d", "Swing_60m_1d"):
        for ek in ORBIT_EXIT_POLICIES:
            blk = scopes[sc_name][ek]
            for m in ("MT1_T3_SMA5_GK", "MT3_T3_Union_FastS_GK", "MT4_Stacked_T2T3_Union_FastS_GK"):
                ind_m = blk["indep_tf"][m]
                cap_m = blk["standalone_cap8"][m]
                rs_m = blk["random_20seed"][m]
                c_prof = (
                    int(ind_m["n"]) >= 60
                    and float(ind_m["h1_2t_r"]) > 0.0
                    and float(ind_m["h2_2t_r"]) > 0.0
                    and float(cap_m["net_2t_r"]) >= 30.0
                    and float(cap_m["pf_2t"]) >= 1.15
                    and float(cap_m["max_dd_2t_pct"]) <= 20.0
                )
                c_rand = float(rs_m["delta_rand_avg_2t_r"]) >= 0.05 and int(rs_m["beat_seeds"]) >= 16
                if c_prof and c_rand:
                    entry_pass_cfgs.append(f"{sc_name}|{m}|{ek}")

    exit_win_cfgs: List[str] = []
    for sc_name in ("Core_15m_1d", "Swing_60m_1d"):
        base_blk = scopes[sc_name]["ORX0_StepBE_Base"]
        for m in ("MT3_T3_Union_FastS_GK", "MT4_Stacked_T2T3_Union_FastS_GK"):
            b_dd = float(base_blk["standalone_cap8"][m]["max_dd_2t_pct"])
            for ek in ("ORX2_RailBreak_ClimaxBE", "ORX3_Post15R_RailBreak_Ratchet", "ORX4_OuterMA35_Ride"):
                ind_m = scopes[sc_name][ek]["indep_tf"][m]
                cap_m = scopes[sc_name][ek]["standalone_cap8"][m]
                if (
                    float(ind_m["delta_vs_stepbe_2t_r"]) >= 10.0
                    and float(cap_m["delta_vs_stepbe_2t_r"]) > 0.0
                    and float(cap_m["max_dd_2t_pct"]) <= b_dd + 1.5
                ):
                    exit_win_cfgs.append(f"{sc_name}|{m}|{ek}")

    combo_win_cfgs: List[str] = []
    for k_c, pair in g3["portfolio_combo"].items():
        ded = pair["dedicated_cap8_plus_3"]
        if (
            float(ded["delta_vs_m0_2t_r"]) >= 15.0
            and float(ded["delta_h1_vs_m0_2t_r"]) >= 0.0
            and float(ded["delta_h2_vs_m0_2t_r"]) >= 0.0
            and float(ded["max_dd_2t_pct"]) <= m0_dd + 1.5
        ):
            combo_win_cfgs.append(k_c)

    return {
        "H_G1_V2_13Samples": "PASS" if gate1["gate1_v2_pass"] else "FAIL",
        "H_G3_Entry_Standalone": "PASS" if entry_pass_cfgs else "FAIL",
        "H_G3_Entry_pass_configs": entry_pass_cfgs,
        "H_G3_OrbitExit_Beats_StepBE": "PASS" if exit_win_cfgs else "FAIL",
        "H_G3_OrbitExit_pass_configs": exit_win_cfgs,
        "H_G3_Combo_Increment": "PASS" if combo_win_cfgs else "FAIL",
        "H_G3_Combo_pass_configs": combo_win_cfgs,
    }


def _render_report(res: Dict[str, Any]) -> str:
    p0 = res["p0_checks"]
    g1 = res["gate1_v2_audit"]
    g3 = res["gate3"]
    v = res["verdicts"]
    m0_ref = g3["m0_evo2_v2_ref"]["splitbook_shk1_cap8"]
    m0_ind = g3["m0_evo2_v2_ref"]["indep_tf"]

    lines: List[str] = []
    lines.append(f"# Run {res['run_id']} Report: 4-Layer Orbit Stack (`ma2035_orbit_v2`) × Mid-Trend Fast S-Curve + Good-K × Orbit Rail Exit Gate 3 Sandbox (`Design_2025_2026 ONLY`)")
    lines.append("")
    lines.append("## 1. Executive Verdicts & P0 Integrity")
    lines.append(f"- **Data Window**: `{res['design_start']} .. {res['data_cutoff']}` (`15` standard Tianqin index contracts + separate `2` precious `au/ag` `D-79` ledger, `total_bars_8tf = {res['total_bars_8tf']}`, `Val_Look = {res['val_look']}`, `MT4_Look = {res['mt4_look']}`, runtime `{res['elapsed_sec']}s`).")
    lines.append(
        f"- **Pre-Registered Verdicts**: **`H_G1_V2_13Samples = {v['H_G1_V2_13Samples']}`** · "
        f"**`H_G3_Entry_Standalone = {v['H_G3_Entry_Standalone']}`** (`{len(v['H_G3_Entry_pass_configs'])}` configs) · "
        f"**`H_G3_OrbitExit_Beats_StepBE = {v['H_G3_OrbitExit_Beats_StepBE']}`** (`{len(v['H_G3_OrbitExit_pass_configs'])}` configs) · "
        f"**`H_G3_Combo_Increment = {v['H_G3_Combo_Increment']}`** (`{len(v['H_G3_Combo_pass_configs'])}` configs)."
    )
    lines.append(
        f"- **P0 & Frozen SHA12**: `p0_all_pass = {p0['p0_all_pass']}`, `core_v1 = {p0['core_v1_tests_ran']}`, "
        f"`orbit_v1_v2 = {p0['orbit_v1_v2_tests_ran']}`, `entry_exit_twin = {p0['entry_exit_twin_tests_ran']}`, "
        f"`causal_truncation_diff = {p0['causal_truncation_diff']}`, `big_ma_modules_loaded = {p0['big_ma_modules_loaded']}`."
    )
    for k_sha, v_sha in p0["sha12"].items():
        lines.append(f"  - `{k_sha}`: `{v_sha}`")
    lines.append(
        f"- **Exact `0.00R` Frozen Baseline Reconciliation**: `M0_Evo2_V2_Base` `SplitBook_ShK1_Cap8 = {m0_ref['net_2t_r']}R` "
        f"(`D57 = {m0_ref['net_d57_r']}R`, `H1 = {m0_ref['h1_2t_r']}R / H2 = {m0_ref['h2_2t_r']}R`, "
        f"`MaxDD = {m0_ref['max_dd_2t_pct']}%`, `IndepTF = {m0_ind['sum_2t_r']}R`, `{m0_ind['n']}t`)."
    )
    lines.append("")

    lines.append(f"## 2. Gate 1 Refinement Audit: All `{len(g1['samples_13'])}` ZPJ `STR_V2` Orbit Samples (`v1` vs `v2`) & `9`-Box Chop")
    ch = g1["chop_9boxes"]
    lines.append(
        f"- **Summary**: `v2_hits_13 = {g1['v2_hits_13']}/13` (vs `v1 = {g1['v1_hits_13']}/13`), "
        f"`opp_stacked_fp = {g1['opp_stacked_fp_total']}`, `new3_entry_coverage = {g1['new3_entry_coverage']}/3`; "
        f"9-Box Chop (`{ch['total_bars']}b`): `20_35 Only = {ch['fp_2035_only_pct']}%` -> "
        f"**`Stacked T2+T3 = {ch['fp_stacked_t2_t3_pct']}%`** / **`DualFloor T3 = {ch['fp_dual_floor_t3_pct']}%`**."
    )
    lines.append("| Sample | Sym TF (`Dir`) | Bars | `v1` Stk (`T5`) | `v2` `T1/T2/T3` (`Stk`, `T5`) | `SMA5_GK` / `SMA10_Sync` | `RailBrk` vs `20x35` | 1st Entry `ORX0 / ORX2 / ORX3 / ORX4` (`2t`) |")
    lines.append("|---|---|---:|---:|---:|---:|---:|---:|")
    for r in g1["samples_13"]:
        fe = r["first_entry_exits_2t_r"]
        fe_str = (
            f"`{fe['ORX0_StepBE_Base']}R / {fe['ORX2_RailBreak_ClimaxBE']}R / "
            f"{fe['ORX3_Post15R_RailBreak_Ratchet']}R / {fe['ORX4_OuterMA35_Ride']}R`"
            if fe else "—"
        )
        sid_clean = str(r["sid"]).replace("-", "_")
        sym_clean = str(r["sym"]).replace("-", "_")
        lines.append(
            f"| `{sid_clean}` | `{sym_clean} {r['tf']}` (`{r['dir']}`) | {r['n_bars']} | "
            f"{r['v1_stacked']} ({r['v1_t5_false_decay']}) | "
            f"{r['v2_t1']}/{r['v2_t2']}/{r['v2_t3']} (**{r['v2_stacked']}**, {r['v2_t5_in_win']}) | "
            f"{r['sma5_gk_hits']} / {r['sma10_sync_gk_hits']} | "
            f"`{r['rail_break_dt_vs_end']}` vs `{r['dead20x35_dt_vs_end']}` | {fe_str} |"
        )
    lines.append("")

    lines.append(f"## 3. Gate 3 Paired Entry × Stack × Exit Matrix (`{res['initial_capital_rmb']} RMB` `Cap_FreeBE=8`, `1R = {res['one_r_rmb']} RMB`)")
    for sc_name in ("All_8TF_5m_1d", "Core_15m_1d", "Swing_60m_1d"):
        lines.append(f"### 3.{1 if 'All' in sc_name else (2 if 'Core' in sc_name else 3)} Scope `{sc_name}`")
        lines.append("| Model | Exit Policy | `Indep` N (`WR%`) | `Indep` Avg `2t` | `Indep` Sum `2t` (`ΔStepBE`) | `Indep` `H1 / H2` | `Cap8` N | `Cap8` Net `2t` (`D57`) | `Cap8` `PF / MaxDD%` | `ΔRS_2t` (`Beat/20`, `Cells`) |")
        lines.append("|---|---|---:|---:|---:|---:|---:|---:|---:|---:|")
        for m in MODELS_MT:
            for ek in ORBIT_EXIT_POLICIES:
                blk = g3["scopes"][sc_name][ek]
                im = blk["indep_tf"][m]
                cm = blk["standalone_cap8"][m]
                if m in blk["random_20seed"]:
                    rm = blk["random_20seed"][m]
                    rs_str = (
                        f"Same `{rm['delta_rand_avg_2t_r']}R` (`{rm['beat_seeds']}/20`) · "
                        f"Unc `{rm['delta_uncond_avg_2t_r']}R` (`{rm['uncond_beat_seeds']}/20`)"
                    )
                else:
                    rs_str = "—"
                lines.append(
                    f"| `{m}` | `{ek}` | {im['n']} (`{im['wr_2t_pct']}%`) | `{im['avg_2t_r']}R` | "
                    f"`{im['sum_2t_r']}R` (`{im['delta_vs_stepbe_2t_r']}R`) | `{im['h1_2t_r']}R / {im['h2_2t_r']}R` | "
                    f"{cm['n']} | **`{cm['net_2t_r']}R`** (`{cm['net_d57_r']}R`) | "
                    f"`{cm['pf_2t']} / {cm['max_dd_2t_pct']}%` | {rs_str} |"
                )
        lines.append("")

    lines.append("## 4. Per-Timeframe `IndepTF` Attribution (`5m..1d`, `2t` Sum R / N)")
    lines.append("| TF | `MT1_T3_SMA5` (`ORX0`) | `MT3_T3_Union` (`ORX0`) | `MT3_T3_Union` (`ORX3`) | `MT4_Stacked` (`ORX0`) | `MT4_Stacked` (`ORX2`) | `MT4_Stacked` (`ORX3`) | `MT4_Stacked` (`ORX4`) |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|")
    ptf = g3["per_tf_indep"]
    for tf in TFS_8:
        c_m1_0 = ptf["ORX0_StepBE_Base"]["MT1_T3_SMA5_GK"][tf]
        c_m3_0 = ptf["ORX0_StepBE_Base"]["MT3_T3_Union_FastS_GK"][tf]
        c_m3_3 = ptf["ORX3_Post15R_RailBreak_Ratchet"]["MT3_T3_Union_FastS_GK"][tf]
        c_m4_0 = ptf["ORX0_StepBE_Base"]["MT4_Stacked_T2T3_Union_FastS_GK"][tf]
        c_m4_2 = ptf["ORX2_RailBreak_ClimaxBE"]["MT4_Stacked_T2T3_Union_FastS_GK"][tf]
        c_m4_3 = ptf["ORX3_Post15R_RailBreak_Ratchet"]["MT4_Stacked_T2T3_Union_FastS_GK"][tf]
        c_m4_4 = ptf["ORX4_OuterMA35_Ride"]["MT4_Stacked_T2T3_Union_FastS_GK"][tf]
        lines.append(
            f"| `{tf}` | `{c_m1_0['sum_2t_r']}R` ({c_m1_0['n']}) | `{c_m3_0['sum_2t_r']}R` ({c_m3_0['n']}) | "
            f"`{c_m3_3['sum_2t_r']}R` ({c_m3_3['n']}) | `{c_m4_0['sum_2t_r']}R` ({c_m4_0['n']}) | "
            f"`{c_m4_2['sum_2t_r']}R` ({c_m4_2['n']}) | `{c_m4_3['sum_2t_r']}R` ({c_m4_3['n']}) | "
            f"`{c_m4_4['sum_2t_r']}R` ({c_m4_4['n']}) |"
        )
    lines.append("")

    lines.append("## 5. `D-72` Portfolio Combination vs Frozen `M0_Evo2_V2_Base` (`Shared Cap=8` vs `Dedicated Cap=8+3` at `0.5R`)")
    lines.append("| Scope · Model · Exit | Shared `Cap8` Net `2t` (`ΔM0`, `MaxDD%`) | Dedicated `Cap8+3` N (`MT_N`) | Dedicated Net `2t` (`D57`) | Dedicated `ΔM0` `2t` | Dedicated `H1 / H2` (`ΔH1 / ΔH2`) | Dedicated `MaxDD%` (`Eq15%`) |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|")
    for k_c, pair in g3["portfolio_combo"].items():
        shc = pair["shared_cap8"]
        ded = pair["dedicated_cap8_plus_3"]
        lines.append(
            f"| `{k_c}` | `{shc['net_2t_r']}R` (`{shc['delta_vs_m0_2t_r']}R`, `{shc['max_dd_2t_pct']}%`) | "
            f"{ded['total_n']} ({ded['mt_accepted_n']}) | **`{ded['net_2t_r']}R`** (`{ded['net_d57_r']}R`) | "
            f"`{ded['delta_vs_m0_2t_r']}R` | `{ded['h1_2t_r']}R / {ded['h2_2t_r']}R` (`{ded['delta_h1_vs_m0_2t_r']}R / {ded['delta_h2_vs_m0_2t_r']}R`) | "
            f"`{ded['max_dd_2t_pct']}%` (`{ded['eq15_2t_pct']}%`) |"
        )
    lines.append("")

    lines.append("## 6. `D-79` Separate Precious-Metals (`au+ag` Unified `K=1`) Diagnostic")
    lines.append("| Key (`Scope|Model|Exit`) | `AU+AG` Shared `K=1` N | WR% | Avg `2t` | Sum `2t` (`D57`) | `H1 / H2` (`2t`) | `PF / MaxDD_R` |")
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
    ap.add_argument("--smoke", action="store_true", help="Fast smoke test on 2 contracts")
    args = ap.parse_args()

    t0_wall = time.time()
    p0_res = run_p0_checks()
    cost_table = r172.r147.r123.load_full_cost_table()
    gate1_res = run_gate1_v2_audit(cost_table)

    syms_std = UNIVERSE_15[:2] if args.smoke else UNIVERSE_15
    syms_prec = PRECIOUS_2[:1] if args.smoke else PRECIOUS_2

    tasks = [(s, cost_table, True) for s in syms_std] + [(s, cost_table, False) for s in syms_prec]
    n_workers = min(len(tasks), max(1, (os.cpu_count() or 4) - 1), 8)
    with mp.get_context("spawn").Pool(processes=n_workers) as pool:
        worker_outs = pool.map(_process_symbol_worker, tasks)

    std_set = set(syms_std)
    evo_m0_all: List[Dict[str, Any]] = []
    mt_std_all: List[Dict[str, Any]] = []
    rand_std_all: List[Dict[str, Any]] = []
    mt_prec_all: List[Dict[str, Any]] = []
    total_bars_8tf = 0
    max_close_ts = 0

    for out in worker_outs:
        max_close_ts = max(max_close_ts, int(out["max_loaded_close_ts"]))
        if out["sym"] in std_set:
            total_bars_8tf += int(out["design_bars_8tf"])
            evo_m0_all.extend(out["evo_m0_records"])
            mt_std_all.extend(out["mt_records"])
            rand_std_all.extend(out["mt_rand_cells"])
        else:
            mt_prec_all.extend(out["mt_records"])

    assert max_close_ts <= CUTOFF_TS, f"Data cutoff exceeded: {max_close_ts} > {CUTOFF_TS}"

    gate3_res = _compute_gate3_tables(evo_m0_all, mt_std_all, rand_std_all, mt_prec_all)
    if not args.smoke:
        assert abs(float(gate3_res["m0_evo2_v2_ref"]["splitbook_shk1_cap8"]["net_2t_r"]) - 361.34) < 1e-6, (
            f"M0_Evo2_V2_Base reconciliation mismatch: {gate3_res['m0_evo2_v2_ref']['splitbook_shk1_cap8']['net_2t_r']}"
        )

    verdicts = _evaluate_verdicts(gate1_res, gate3_res)
    elapsed = round(time.time() - t0_wall, 2)

    result_payload: Dict[str, Any] = {
        "run_id": RUN_ID,
        "smoke": bool(args.smoke),
        "design_start": DESIGN_START,
        "data_cutoff": DATA_CUTOFF,
        "val_look": 0,
        "mt4_look": 0,
        "initial_capital_rmb": 1000000,
        "one_r_rmb": int(round(1000000 * float(r189.RISK_PCT_PER_TRADE))),
        "total_bars_8tf": int(total_bars_8tf),
        "elapsed_sec": elapsed,
        "p0_checks": p0_res,
        "gate1_v2_audit": gate1_res,
        "gate3": gate3_res,
        "verdicts": verdicts,
    }

    if args.smoke:
        print(json.dumps({"smoke_ok": True, "elapsed_sec": elapsed, "verdicts": verdicts}, indent=2))
        return

    json_path = RUN_DIR / "result.json"
    md_path = RUN_DIR / "report.md"
    manifest_path = RUN_DIR / "samples_manifest.json"

    json_path.write_text(json.dumps(result_payload, indent=2, ensure_ascii=False), encoding="utf-8")
    md_text = _render_report(result_payload)
    md_path.write_text(md_text, encoding="utf-8")

    ok_verify, missing_nums = verify_report_numbers_in_json(md_text, json.loads(json_path.read_text(encoding="utf-8")))
    result_payload["report_num_verify"] = bool(ok_verify)
    result_payload["report_missing_numbers"] = list(missing_nums)
    json_path.write_text(json.dumps(result_payload, indent=2, ensure_ascii=False), encoding="utf-8")
    assert ok_verify, f"verify_report_numbers_in_json failed: {missing_nums}"

    manifest_payload = {
        "run_id": RUN_ID,
        "positive_samples": [f"STR-V2-0015/{s}" for s in ALL_13_SAMPLES],
        "negative_samples": ["STR-V2-0015/pre_trend_chop_9boxes"],
        "judgments_jsonl": None,
        "formula_entry": [
            "quant_lib/regimes/ma2035_orbit_fsm/ma2035_orbit_v2.py",
            "quant_lib/entries/midtrend_orbit_scurve/midtrend_fast_s_v1.py",
            "quant_lib/exits/orbit_rail_exit/orbit_rail_exit_v1.py",
            "quant_lib/strategies/midtrend_orbit_stack_s_v1.py",
        ],
        "review_queues": [],
    }
    manifest_path.write_text(json.dumps(manifest_payload, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({"run_246_done": True, "elapsed_sec": elapsed, "verdicts": verdicts, "report_num_verify": ok_verify}, indent=2))


if __name__ == "__main__":
    main()
