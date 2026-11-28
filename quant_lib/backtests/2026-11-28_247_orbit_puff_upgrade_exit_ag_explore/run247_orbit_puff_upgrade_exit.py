#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Run 247 (Explore · `exit` · D-78 Gate 3 Single-Variable Orbit-Upgrade & Puff-Shrinkage Exit Sandbox):
  Pure single-variable `exit` research & Gate 3 paired comparison (`Option A`, holding entries & initial
  stops 100% fixed; `Option B` cascade entry FSM deferred per ZPJ; `Option C` fixed TF-pairs abandoned):

  1. Gate 1 Benchmark Exit Audit (5 ZPJ Evolution/Exhaustion Anchors + 13 `STR-V2-0015` Orbit Samples):
     - Evaluates `ORX0..ORX8` (`orbit_rail_exit_v2.py`, integrating frozen `b47ba8a7` `ma_puff_shrink_fsm/v1.py`
       `94bc5cd59cef` + Same-TF Orbit-Upgrade Chandelier Exemption + Live Peak-Pinch-NewHigh Divergence)
       on `SN_P_1m (22:32)`, `SN_P_3m (23:00)`, `MO_1m (11:09)`, `LC_15m (10-16 14:30)`, `LC_s60m (10-21 14:15)`,
       and all 13 `STR-V2-0015` benchmarks.

  2. Gate 3 Full-Market Factorial Exit Ablation (`Design_2025_2026 ONLY`, `Val_Look=0`, `MT4_Look=0`):
     - Track I (Fixed Mid-Trend Orbit Entries from `Run 246` across `3m..1d` = `9` TFs):
       * Compares `ORX0_StepBE_Base`, `ORX1_Wait3R_SD2_Ref`, `ORX3_Post15R_RailBreak_Ratchet` (`v1`),
         `ORX4_OuterMA35_Ride` (`v1`), `ORX5_OrbitUpgrade_Hold` (pure chandelier exemption),
         `ORX6_OrbitHold_PuffV1_Baton` (`ORX5` + `b47ba8a7` `ma_puff_shrink_fsm/v1` `(5,10)->(10,20)` baton),
         `ORX7_OrbitHold_EvolvedPuff_LiveDiv` (`ORX6` + trade-local live new-high divergence),
         and `ORX8_StepBE_EvolvedPuff_NoExemp` (reverse factorial control without chandelier exemption).
       * Includes `3m..15m` High-SNR (`ATR >= 15 ticks` vs `< 15 ticks`) small-TF exit attribution.
     - Track II (Fixed Early-Trend `Evo2 Gold_Core` Entries Upgrading into `20-35` Orbit — Paired Exit Diagnostic):
       * Zero edit to frozen `M0_Evo2_V2_Base` (`+361.34R` exact reconciliation); evaluates paired exit delta
         when early `Gold_Core_A_IT` trades upgrade into active `20-35` orbits (`ORX1` vs `ORX5 / ORX6 / ORX7`),
         plus `D-72` dedicated `Cap=8+3` sleeve combination and `D-79` `au+ag` unified `K=1` separate ledger.

Hard Locks:
  - `Design_2025_2026 ONLY` (`Val_Look = 0`, `MT4_Look = 0`).
  - Zero edits to frozen `.py` modules (`orbit_rail_exit_v1.py`, `ma_puff_shrink_fsm/v1.py`, `ma2035_orbit_v2.py`,
    `midtrend_fast_s_v1.py`, `scurve_evolved_v2.py`, `scurve_tier_routed_exit/v1.py`) or `live_monitor/`.
  - Strictly ZERO `big_ma_background` (`MA100/175/300`) imports, ZERO fixed cross-TF exit pairs, and ZERO calendar parameters (`D-75`).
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

RUN_ID = 247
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
    ORBIT_EXIT_V2_POLICIES,
    precompute_orbit_exit_v2_context,
    simulate_orbit_rail_exit_v2_causal,
)
from quant_lib.exits.scurve_tier_routed_exit import v1 as stre  # noqa: E402
from quant_lib.regimes.kline_primitives import two_bar_k as tbk  # noqa: E402
from quant_lib.regimes.ma2035_orbit_fsm import ma2035_orbit_v1 as orb_v1  # noqa: E402
from quant_lib.regimes.ma2035_orbit_fsm import ma2035_orbit_v2 as orb_v2  # noqa: E402
from quant_lib.regimes.ma2035_orbit_fsm.ma2035_orbit_v2 import (  # noqa: E402
    STK_T3_DUAL_FLOOR_ORBIT,
    precompute_four_layer_stack_v2_context,
    scan_four_layer_stack_v2_for_side,
)
from quant_lib.regimes.ma_puff_shrink_fsm import v1 as puff_v1  # noqa: E402
from quant_lib.regimes.multi_ma_s_fsm import v5_ignition_refined as mma_v5  # noqa: E402
from quant_lib.regimes.twin_ma_floor_fsm import v1 as twin_v1  # noqa: E402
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

ALL_13_SAMPLES: Tuple[str, ...] = (
    "S-0001", "S-0002", "S-0003", "S-0004", "S-0010",
    "S-0405", "S-0506", "S-0694", "S-0698", "S-0709",
    "S-0754", "S-0756", "S-0758",
)

MODELS_MT: Tuple[str, ...] = (
    "MT3_T3_Union_FastS_GK",
    "MT4_Stacked_T2T3_Union_FastS_GK",
)

GOLD_DIAG_EXITS: Tuple[str, ...] = (
    "ORX1_Wait3R_SD2_Ref",
    "ORX4_OuterMA35_Ride",
    "ORX5_OrbitUpgrade_Hold",
    "ORX6_OrbitHold_PuffV1_Baton",
    "ORX7_OrbitHold_EvolvedPuff_LiveDiv",
)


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
            elif "mo2612" in s_lo:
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


def run_p0_checks() -> Dict[str, Any]:
    frozen_expected = {
        "scurve_evolved_v2": (Path(evo2.__file__), "9ce5cabe2cfb"),
        "scurve_tier_routed_exit_v1": (Path(stre.__file__), "08d62ae63ccb"),
        "two_bar_k": (Path(tbk.__file__), "9b218bded52a"),
        "twin_ma_floor_fsm_v1": (Path(twin_v1.__file__), "e13ee9b030d4"),
        "ma2035_orbit_v1": (Path(orb_v1.__file__), "5c18a08749e4"),
        "ma2035_orbit_v2": (Path(orb_v2.__file__), "05f141327a60"),
        "midtrend_fast_s_v1": (Path(mt_ent.__file__), "4931fa2e463d"),
        "orbit_rail_exit_v1": (Path(ox_v1.__file__), "46bd8a8ca167"),
        "ma_puff_shrink_fsm_v1": (Path(puff_v1.__file__), "94bc5cd59cef"),
        "scurve_evo2_full_routed_5m_1d_v1": (Path(strat_full_v1.__file__), "8ee37272c799"),
        "scurve_evo2_full_routed_5m_1d_v2": (Path(strat_full_v2.__file__), "d74e0f7b076a"),
    }
    shas: Dict[str, str] = {}
    for name, (fpath, exp_sha) in frozen_expected.items():
        got = _sha12(fpath)
        assert got == exp_sha, f"Frozen {name} modified: expected {exp_sha}, got {got}"
        shas[name] = got

    shas["orbit_rail_exit_v2"] = _sha12(Path(ox_v2.__file__))
    shas["run247_script"] = _sha12(Path(__file__))

    for check_p in (Path(__file__), Path(ox_v2.__file__)):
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
    ox1_ran = _run_unittest("quant_lib.exits.orbit_rail_exit.test_orbit_rail_exit_v1")
    ox2_ran = _run_unittest("quant_lib.exits.orbit_rail_exit.test_orbit_rail_exit_v2")
    puff_ran = _run_unittest("quant_lib.regimes.ma_puff_shrink_fsm.test_v1")

    return {
        "p0_all_pass": True,
        "sha12": shas,
        "core_v1_tests_ran": int(core_ran),
        "exit_v1_v2_tests_ran": int(ox1_ran + ox2_ran),
        "puff_fsm_tests_ran": int(puff_ran),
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


def run_gate1_exit_benchmark_audit(cost_table: Dict[str, Dict[str, float]]) -> Dict[str, Any]:
    """Audit ORX0..ORX8 on ZPJ's 5 evolution/exhaustion anchors + 13 STR-V2-0015 samples."""
    import datetime as dt

    anchor_specs = [
        ("SN_P_1m_2232", "SHFE.sn2612P350000", "1m", 1, 2.0, "2026-11-05 22:32", "2026-11-06 00:12"),
        ("SN_P_3m_2300", "SHFE.sn2612P350000", "3m", 1, 2.0, "2026-11-05 23:00", "2026-11-06 00:15"),
        ("MO_C_1m_1109", "CFFEX.MO2612-C-6000", "1m", 1, 0.2, "2026-11-27 11:09", "2026-11-27 14:58"),
        ("LC_15m_1016", "KQ.i@GFEX.lc", "15m", 1, 20.0, "2025-10-16 14:30", "2025-10-22 15:00"),
        ("LC_s60m_1021", "KQ.i@GFEX.lc", "s60m", 1, 20.0, "2025-10-21 14:15", "2025-10-31 14:15"),
    ]
    anchor_rows: List[Dict[str, Any]] = []
    for tag, sym, tf, sd, tk, ent_dt, end_dt in anchor_specs:
        bars = data_adapter.bars(PROJECT_ROOT, sym, tf, limit=20000, contract_id=f"tianqin:{sym}")["bars"]
        ts = np.array([int(b["time"]) for b in bars], dtype=np.int64)
        dt_s = np.array([dt.datetime.fromtimestamp(int(t), dt.timezone.utc).strftime("%Y-%m-%d %H:%M") for t in ts])
        i_end = int(np.where(dt_s <= end_dt)[0][-1])
        ts, dt_s = ts[: i_end + 1], dt_s[: i_end + 1]
        o = np.array([float(b["open"]) for b in bars[: i_end + 1]], dtype=np.float64)
        h = np.array([float(b["high"]) for b in bars[: i_end + 1]], dtype=np.float64)
        l = np.array([float(b["low"]) for b in bars[: i_end + 1]], dtype=np.float64)
        c = np.array([float(b["close"]) for b in bars[: i_end + 1]], dtype=np.float64)
        times_c = ts + int(TF_SEC.get(tf.lstrip("s"), 900))
        j = int(np.where(dt_s == ent_dt)[0][0])
        sl_px = float(np.min(l[max(0, j - 4) : j + 1]) - tk) if sd == 1 else float(np.max(h[max(0, j - 4) : j + 1]) + tk)
        rk = max(abs(float(c[j]) - sl_px), tk)
        ci = {
            "tick": tk,
            "pure_1t_price": tk,
            "pure_2t_price": 2.0 * tk,
            "d57_price": 1.2 * tk,
            "d57_on_price": 1.5 * tk,
        }
        ox2 = precompute_orbit_exit_v2_context(o, h, l, c)
        pol_res: Dict[str, Any] = {}
        for pol in ORBIT_EXIT_V2_POLICIES:
            sr = simulate_orbit_rail_exit_v2_causal(ox2, j, len(c) - 1, sd, sl_px, rk, ci, times_c, policy=pol)
            pol_res[pol] = {
                "net_2t_r": round(float(sr["net_2t_r"]), 2),
                "bars_held": int(sr["bars_held"]),
                "exit_dt": str(dt_s[int(sr["exit_idx"])]),
                "reason": str(sr["exit_reason"]),
            }
        anchor_rows.append({
            "tag": tag,
            "sym_clean": sym.replace("-", "_"),
            "tf": tf,
            "entry_dt": ent_dt,
            "policies": pol_res,
        })

    sample13_rows: List[Dict[str, Any]] = []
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

        sctx = precompute_four_layer_stack_v2_context(o, h, l, c)
        d2 = sctx["stack_by_form"]["F2_LinearParallel_Channel"][sd]
        ci = _safe_lookup_cost(cost_table, sym)
        evs = mt_ent.scan_midtrend_fast_s_entries(
            o, h, l, c, tick=float(ci["tick"]), min_stop_ticks=2.0, shared_sfsm_ctx=sctx["sfsm_ctx"]
        )
        in_win = [e for e in evs if e["side"] == sd and i0 <= e["j"] <= i1 and bool(d2["is_any_orbit_trend"][e["j"]])]
        ex_map: Dict[str, float] = {}
        if in_win:
            e0 = in_win[0]
            ox2 = precompute_orbit_exit_v2_context(o, h, l, c, shared_stack_v2_ctx=sctx)
            for pol in ORBIT_EXIT_V2_POLICIES:
                sr = simulate_orbit_rail_exit_v2_causal(
                    ox2, e0["j"], len(c) - 1, sd, e0["sl_price"], e0["risk_denom"],
                    ci, times_c, policy=pol, scale_f=e0["scale_f"], scale_m=e0["scale_m"],
                )
                ex_map[pol] = round(float(sr["net_2t_r"]), 2)
        sample13_rows.append({
            "sid_clean": sid.replace("-", "_"),
            "sym_clean": sym.replace("-", "_"),
            "tf": tf,
            "has_entry": bool(in_win),
            "exits_2t_r": ex_map,
        })

    sn1_p = next(a["policies"] for a in anchor_rows if a["tag"] == "SN_P_1m_2232")
    lc60_p = next(a["policies"] for a in anchor_rows if a["tag"] == "LC_s60m_1021")
    sn3_p = next(a["policies"] for a in anchor_rows if a["tag"] == "SN_P_3m_2300")
    s758_e = next(s["exits_2t_r"] for s in sample13_rows if s["sid_clean"] == "S_0758")

    g1_pass = (
        (sn1_p["ORX6_OrbitHold_PuffV1_Baton"]["net_2t_r"] - sn1_p["ORX4_OuterMA35_Ride"]["net_2t_r"]) >= 35.0
        and lc60_p["ORX6_OrbitHold_PuffV1_Baton"]["net_2t_r"] > lc60_p["ORX4_OuterMA35_Ride"]["net_2t_r"]
        and sn3_p["ORX6_OrbitHold_PuffV1_Baton"]["net_2t_r"] >= sn3_p["ORX4_OuterMA35_Ride"]["net_2t_r"]
        and s758_e.get("ORX6_OrbitHold_PuffV1_Baton", 0.0) >= s758_e.get("ORX4_OuterMA35_Ride", 0.0) - 0.5
    )
    return {
        "gate1_exit_pass": bool(g1_pass),
        "anchors_5": anchor_rows,
        "samples_13": sample13_rows,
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

    for tf in TFS_9:
        cd = tf_data.get(tf)
        if cd is None or cd["d0"] is None or cd["n"] < 70:
            continue
        d0_full = int(cd["d0"])
        n_full = int(cd["n"])
        o_full, h_full, l_full, c_full = cd["o"], cd["h"], cd["l"], cd["c"]
        times_open_full, times_c_full = cd["times_open"], cd["times_c"]

        # Slice Design + 420b warmup for shared stack/exit v2 context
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
            # Slice-only scan on 3m or precious metals (`off_w` already includes 420b warmup!)
            evo_res_loc = evo2.scan_scurve_evolved_v2(
                o, h, l, c, times=times_open, mode="full_ab_it", min_j=max(0, d0_loc - 90)
            )
            for ev in evo_res_loc["events"]:
                j_l = int(ev["j"])
                sdv = int(ev["side"])
                if 0 <= j_l < n_loc:
                    evo2_pm2_loc[sdv][max(0, j_l - 2) : min(n_loc, j_l + 3)] = True
            evo_res = {"events": []}

        # 1) Frozen M0_Evo2_V2_Base (on TFS_8 = 5m..1d) + Track II Gold Orbit-Upgrade Exit Diagnostic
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
                ex_dict: Dict[str, Any] = {ROUTED_EK: r227._slim_stre_exit(sim_routed, jv)}

                jl_g = jv - off_w
                touches_orbit = False
                if is_gold and (0 <= jl_g < n_loc - 1):
                    orb_act_sd = ox2_ctx["v2_by_side"][sdv]["orb_act"]
                    for g_pol in GOLD_DIAG_EXITS:
                        sim_g = simulate_orbit_rail_exit_v2_causal(
                            ox2_ctx, jl_g, n_loc - 1, sdv, sl_v, rk_v, cost_info, times_c,
                            policy=g_pol, scale_f=scale_parts[0], scale_m=scale_parts[1],
                        )
                        ex_dict[g_pol] = r227._slim_stre_exit(sim_g, jl_g)
                    ex_end = int(ex_dict["ORX1_Wait3R_SD2_Ref"]["bars_held"]) + jl_g
                    touches_orbit = bool(np.any(orb_act_sd[jl_g : min(n_loc, ex_end + 1)]))

                evo_m0_records.append({
                    "sym": sym,
                    "tf": tf,
                    "j": jv,
                    "side": sdv,
                    "evo_tier": tier_code,
                    "touches_orbit": touches_orbit,
                    "entry_close_ts": int(times_c_full[jv]),
                    "year_bucket": "H2_2026" if int(times_open_full[jv]) >= SPLIT_2026_TS else "H1_2025",
                    "exits": ex_dict,
                })

        # 2) Track I Fixed Mid-Trend Orbit Entries across 3m..1d
        evs_mt = mt_ent.scan_midtrend_fast_s_entries(
            o, h, l, c, tick=tick, min_j=d0_loc, min_stop_ticks=U_GATE2_TICKS,
            max_risk_atr=MAX_RISK_ATR, shared_sfsm_ctx=sctx["sfsm_ctx"],
        )
        for ev in evs_mt:
            jl = int(ev["j"])
            sdv = int(ev["side"])
            if not (d0_loc <= jl < n_loc - 1):
                continue
            atr_eff_t = float(atr_eff_pos[jl])
            if not (math.isfinite(atr_eff_t) and atr_eff_t > 0.0):
                continue

            j_full = jl + off_w
            ov_evo2 = bool(evo2_pm2_loc[sdv][jl])
            if ov_evo2:
                continue

            d_stk = scan_four_layer_stack_v2_for_side(sctx, sdv, formulation="F2_LinearParallel_Channel")
            tier_j = int(d_stk["stack_tier"][jl])
            is_t3 = tier_j == STK_T3_DUAL_FLOOR_ORBIT
            is_t2t3 = bool(d_stk["is_stacked_trend"][jl])
            has_u = bool(ev["has_sma5_gk"]) or bool(ev["has_sma10_sync_gk"])

            mpass = {
                "MT3_T3_Union_FastS_GK": is_t3 and has_u,
                "MT4_Stacked_T2T3_Union_FastS_GK": is_t2t3 and has_u,
            }
            if not any(mpass.values()):
                continue

            sl_v = float(ev["sl_price"])
            rk_v = float(ev["risk_denom"])
            fp_i, mp_i = int(ev["scale_f"]), int(ev["scale_m"])

            exits_mt: Dict[str, Any] = {}
            for pol in ORBIT_EXIT_V2_POLICIES:
                sim_p = simulate_orbit_rail_exit_v2_causal(
                    ox2_ctx, jl, n_loc - 1, sdv, sl_v, rk_v, cost_info, times_c,
                    policy=pol, scale_f=fp_i, scale_m=mp_i,
                )
                exits_mt[pol] = r227._slim_stre_exit(sim_p, jl)

            mt_records.append({
                "sym": sym,
                "tf": tf,
                "j": j_full,
                "side": sdv,
                "atr_ticks": float(atr_eff_t / tick),
                "entry_close_ts": int(times_c[jl]),
                "year_bucket": "H2_2026" if int(times_open[jl]) >= SPLIT_2026_TS else "H1_2025",
                "mt_pass": mpass,
                "exits": exits_mt,
            })

    return {
        "sym": sym,
        "max_loaded_close_ts": int(max_loaded_close_ts),
        "design_bars_9tf": int(design_bars_9tf),
        "evo_m0_records": evo_m0_records,
        "mt_records": mt_records,
    }


def _summarize_trade_list(trades: Sequence[Dict[str, Any]], *, ek: str) -> Dict[str, Any]:
    n = len(trades)
    if n == 0:
        return {
            "n": 0, "wr_2t_pct": 0.0, "avg_2t_r": 0.0, "sum_2t_r": 0.0, "sum_d57_r": 0.0,
            "h1_2t_r": 0.0, "h2_2t_r": 0.0, "pf_2t": 0.0, "max_dd_2t_r": 0.0, "avg_bars_held": 0.0,
        }
    ordered = sorted(trades, key=lambda t: (int(t["exits"][ek]["exit_close_ts"]), int(t["entry_close_ts"])))
    v2 = [float(t["exits"][ek]["net_2t_r"]) for t in ordered]
    vd = [float(t["exits"][ek]["net_d57_r"]) for t in ordered]
    bh = [float(t["exits"][ek]["bars_held"]) for t in ordered]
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
        "sum_2t_r": round(sum_2, 2),
        "sum_d57_r": round(sum(vd), 2),
        "h1_2t_r": round(h1, 2),
        "h2_2t_r": round(h2, 2),
        "pf_2t": round(w2 / max(l2, 1e-6), 2),
        "max_dd_2t_r": round(mdd, 2),
        "avg_bars_held": round(sum(bh) / n, 1),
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
        for ek in ORBIT_EXIT_V2_POLICIES:
            ind_map: Dict[str, Any] = {}
            cap8_map: Dict[str, Any] = {}
            for m in MODELS_MT:
                gated = [r for r in sub_mt if r["mt_pass"][m]]
                # Paired identical-signal sum (zero K=1 reshuffling) + IndepTF K=1 + Cap8
                paired_sum = round(sum(float(r["exits"][ek]["net_2t_r"]) for r in gated), 2)
                ind_kept = r189._filter_indep_tf_union(gated, ek, sc_tfs)
                sh_kept = r189._k1_filter_shared_cross_tf(gated, ek)
                ind_s = _summarize_trade_list(ind_kept, ek=ek)
                ind_s["paired_raw_n"] = len(gated)
                ind_s["paired_raw_sum_2t_r"] = paired_sum
                ind_map[m] = ind_s
                cap8_map[m] = r227._simulate_account_portfolio(
                    [("MidTrend", sh_kept, ek, 1.0, 0)], cap_freebe=PORTFOLIO_CAP_FREEBE
                )
            by_ek[ek] = {"indep_tf": ind_map, "standalone_cap8": cap8_map}

        for ek in ORBIT_EXIT_V2_POLICIES:
            for m in MODELS_MT:
                b0_ind = float(by_ek["ORX0_StepBE_Base"]["indep_tf"][m]["sum_2t_r"])
                b4_ind = float(by_ek["ORX4_OuterMA35_Ride"]["indep_tf"][m]["sum_2t_r"])
                b0_cap = float(by_ek["ORX0_StepBE_Base"]["standalone_cap8"][m]["net_2t_r"])
                b4_cap = float(by_ek["ORX4_OuterMA35_Ride"]["standalone_cap8"][m]["net_2t_r"])
                by_ek[ek]["indep_tf"][m]["delta_vs_stepbe_2t_r"] = round(float(by_ek[ek]["indep_tf"][m]["sum_2t_r"]) - b0_ind, 2)
                by_ek[ek]["indep_tf"][m]["delta_vs_orx4_2t_r"] = round(float(by_ek[ek]["indep_tf"][m]["sum_2t_r"]) - b4_ind, 2)
                by_ek[ek]["standalone_cap8"][m]["delta_vs_stepbe_2t_r"] = round(float(by_ek[ek]["standalone_cap8"][m]["net_2t_r"]) - b0_cap, 2)
                by_ek[ek]["standalone_cap8"][m]["delta_vs_orx4_2t_r"] = round(float(by_ek[ek]["standalone_cap8"][m]["net_2t_r"]) - b4_cap, 2)
        scope_tables[sc_name] = by_ek

    # Small-TF High-SNR (ATR >= 15 ticks vs < 15 ticks) across 3m..15m on MT4_Stacked
    small_snr_diag: Dict[str, Any] = {}
    small_mt4 = [r for r in mt_records if r["tf"] in set(TFS_SMALL4) and r["mt_pass"]["MT4_Stacked_T2T3_Union_FastS_GK"]]
    for bucket_name, pred in (
        ("HiSNR_ATR_ge_15t", lambda r: float(r["atr_ticks"]) >= 15.0),
        ("LoSNR_ATR_lt_15t", lambda r: float(r["atr_ticks"]) < 15.0),
    ):
        sub_b = [r for r in small_mt4 if pred(r)]
        small_snr_diag[bucket_name] = {}
        for ek in ORBIT_EXIT_V2_POLICIES:
            ind_b = r189._filter_indep_tf_union(sub_b, ek, TFS_SMALL4)
            small_snr_diag[bucket_name][ek] = _summarize_trade_list(ind_b, ek=ek)

    # Track II: Early-Trend Evo2 Gold_Core Paired Exit Diagnostic (All Gold vs Orbit-Touching Gold)
    gold_recs = [r for r in evo_m0_records if _is_gold_rec(r) and "ORX1_Wait3R_SD2_Ref" in r["exits"]]
    gold_orb_recs = [r for r in gold_recs if bool(r["touches_orbit"])]
    gold_exit_diag: Dict[str, Any] = {"All_Gold_5m_1d": {}, "OrbitUpgraded_Gold_5m_1d": {}}
    for g_pol in GOLD_DIAG_EXITS:
        gold_exit_diag["All_Gold_5m_1d"][g_pol] = {
            "paired_n": len(gold_recs),
            "paired_sum_2t_r": round(sum(float(r["exits"][g_pol]["net_2t_r"]) for r in gold_recs), 2),
            "indep_tf": _summarize_trade_list(r189._filter_indep_tf_union(gold_recs, g_pol, TFS_8), ek=g_pol),
        }
        gold_exit_diag["OrbitUpgraded_Gold_5m_1d"][g_pol] = {
            "paired_n": len(gold_orb_recs),
            "paired_sum_2t_r": round(sum(float(r["exits"][g_pol]["net_2t_r"]) for r in gold_orb_recs), 2),
            "indep_tf": _summarize_trade_list(r189._filter_indep_tf_union(gold_orb_recs, g_pol, TFS_8), ek=g_pol),
        }

    # Portfolio Dedicated Sleeve Cap=8+3 alongside frozen M0_Evo2_V2_Base
    combo_diag: Dict[str, Any] = {}
    b_m0_net = float(m0_splitbook_cap8["net_2t_r"])
    b_m0_h1 = float(m0_splitbook_cap8["h1_2t_r"])
    b_m0_h2 = float(m0_splitbook_cap8["h2_2t_r"])
    for sc_name in ("Core_15m_1d", "Swing_60m_1d"):
        tf_set = set(scopes[sc_name])
        for m in MODELS_MT:
            for ek in ORBIT_EXIT_V2_POLICIES:
                sh_mt = r189._k1_filter_shared_cross_tf(
                    [r for r in mt_records if (r["tf"] in tf_set and r["mt_pass"][m])], ek
                )
                ded = _simulate_dedicated_dual_sleeve(sh_gold_m0, sh_tb_m0, sh_mt, ek, mt_weight=0.5)
                ded["delta_vs_m0_2t_r"] = round(float(ded["net_2t_r"]) - b_m0_net, 2)
                ded["delta_h1_vs_m0_2t_r"] = round(float(ded["h1_2t_r"]) - b_m0_h1, 2)
                ded["delta_h2_vs_m0_2t_r"] = round(float(ded["h2_2t_r"]) - b_m0_h2, 2)
                combo_diag[f"{sc_name}|{m}|{ek}"] = ded

    # D-79 Separate Precious Metals (au + ag unified K=1)
    precious_diag: Dict[str, Any] = {}
    for sc_name in ("Core_15m_1d", "Swing_60m_1d"):
        tf_set = set(scopes[sc_name])
        for ek in ("ORX0_StepBE_Base", "ORX4_OuterMA35_Ride", "ORX5_OrbitUpgrade_Hold", "ORX6_OrbitHold_PuffV1_Baton", "ORX7_OrbitHold_EvolvedPuff_LiveDiv"):
            sub_p = [r for r in precious_records if r["tf"] in tf_set and r["mt_pass"]["MT4_Stacked_T2T3_Union_FastS_GK"]]
            tagged = [dict(t, sym="AU_AG_SHARED_D79") for t in sub_p]
            sh_au_ag = r189._k1_filter_shared_cross_tf(tagged, ek)
            precious_diag[f"{sc_name}|MT4|{ek}"] = _summarize_trade_list(sh_au_ag, ek=ek)

    return {
        "m0_evo2_v2_ref": {"indep_tf": m0_indep, "splitbook_shk1_cap8": m0_splitbook_cap8},
        "scopes": scope_tables,
        "small_tf_3m_15m_snr": small_snr_diag,
        "gold_orbit_upgrade_diag": gold_exit_diag,
        "portfolio_dedicated_cap8_plus_3": combo_diag,
        "precious_d79_shared_k1": precious_diag,
    }


def _evaluate_verdicts(g1: Dict[str, Any], g3: Dict[str, Any]) -> Dict[str, Any]:
    scopes = g3["scopes"]
    v2_beats_v1_cfgs: List[str] = []
    for sc_name in ("Core_15m_1d", "Swing_60m_1d"):
        for m in MODELS_MT:
            b4_dd = float(scopes[sc_name]["ORX4_OuterMA35_Ride"]["standalone_cap8"][m]["max_dd_2t_pct"])
            for ek in ("ORX5_OrbitUpgrade_Hold", "ORX6_OrbitHold_PuffV1_Baton", "ORX7_OrbitHold_EvolvedPuff_LiveDiv"):
                im = scopes[sc_name][ek]["indep_tf"][m]
                cm = scopes[sc_name][ek]["standalone_cap8"][m]
                if (
                    float(im["delta_vs_stepbe_2t_r"]) >= 10.0
                    and float(cm["delta_vs_stepbe_2t_r"]) > 0.0
                    and float(cm["delta_vs_orx4_2t_r"]) > 0.0
                    and float(cm["max_dd_2t_pct"]) <= b4_dd + 1.5
                ):
                    v2_beats_v1_cfgs.append(f"{sc_name}|{m}|{ek}")

    hi_snr = g3["small_tf_3m_15m_snr"]["HiSNR_ATR_ge_15t"]
    hi_pass = (
        float(hi_snr["ORX7_OrbitHold_EvolvedPuff_LiveDiv"]["sum_2t_r"])
        > float(hi_snr["ORX0_StepBE_Base"]["sum_2t_r"])
        and float(hi_snr["ORX7_OrbitHold_EvolvedPuff_LiveDiv"]["sum_2t_r"]) > 0.0
    )

    g_orb = g3["gold_orbit_upgrade_diag"]["OrbitUpgraded_Gold_5m_1d"]
    gold_up_pass = (
        float(g_orb["ORX7_OrbitHold_EvolvedPuff_LiveDiv"]["paired_sum_2t_r"])
        > float(g_orb["ORX1_Wait3R_SD2_Ref"]["paired_sum_2t_r"])
    )

    return {
        "H_EX1_Anchor_AntiShakeout": "PASS" if g1["gate1_exit_pass"] else "FAIL",
        "H_EX2_V2_Beats_StepBE_And_ORX4": "PASS" if v2_beats_v1_cfgs else "FAIL",
        "H_EX2_pass_configs": v2_beats_v1_cfgs,
        "H_EX3_SmallTF_HiSNR_Positive": "PASS" if hi_pass else "FAIL",
        "H_EX4_Gold_OrbitUpgraded_Beats_Wait3R": "PASS" if gold_up_pass else "FAIL",
    }


def _render_report(res: Dict[str, Any]) -> str:
    p0 = res["p0_checks"]
    g1 = res["gate1_exit_audit"]
    g3 = res["gate3"]
    v = res["verdicts"]
    m0_ref = g3["m0_evo2_v2_ref"]["splitbook_shk1_cap8"]
    m0_ind = g3["m0_evo2_v2_ref"]["indep_tf"]

    lines: List[str] = []
    lines.append(f"# Run {res['run_id']} Report (`exit`): Same_TF Orbit_Upgrade Hold + Evolved `ma_puff_shrink_fsm` Baton Exit Gate 3 Sandbox (`Design_2025_2026 ONLY`)")
    lines.append("")
    lines.append("## 1. Executive Verdicts & P0 Integrity")
    lines.append(
        f"- **Data Window**: `{res['design_start']} .. {res['data_cutoff']}` (`15` standard Tianqin index contracts + `2` precious `au/ag` `D_79` ledger, "
        f"`total_bars_9tf = {res['total_bars_9tf']}`, `Val_Look = {res['val_look']}`, `MT4_Look = {res['mt4_look']}`, runtime `{res['elapsed_sec']}s`)."
    )
    lines.append(
        f"- **Pre_Registered Verdicts**: **`H_EX1_Anchor_AntiShakeout = {v['H_EX1_Anchor_AntiShakeout']}`** · "
        f"**`H_EX2_V2_Beats_StepBE_And_ORX4 = {v['H_EX2_V2_Beats_StepBE_And_ORX4']}`** (`{len(v['H_EX2_pass_configs'])}` configs) · "
        f"**`H_EX3_SmallTF_HiSNR_Positive = {v['H_EX3_SmallTF_HiSNR_Positive']}`** · "
        f"**`H_EX4_Gold_OrbitUpgraded_Beats_Wait3R = {v['H_EX4_Gold_OrbitUpgraded_Beats_Wait3R']}`**."
    )
    lines.append(
        f"- **P0 & Frozen SHA12**: `p0_all_pass = {p0['p0_all_pass']}`, `core_v1 = {p0['core_v1_tests_ran']}`, "
        f"`exit_v1_v2 = {p0['exit_v1_v2_tests_ran']}`, `puff_fsm = {p0['puff_fsm_tests_ran']}`, "
        f"`big_ma_modules_loaded = {p0['big_ma_modules_loaded']}`."
    )
    for k_sha, v_sha in p0["sha12"].items():
        lines.append(f"  - `{k_sha}`: `{v_sha}`")
    lines.append(
        f"- **Exact `0.00R` Frozen Baseline Reconciliation**: `M0_Evo2_V2_Base` `SplitBook_ShK1_Cap8 = {m0_ref['net_2t_r']}R` "
        f"(`D57 = {m0_ref['net_d57_r']}R`, `H1 = {m0_ref['h1_2t_r']}R / H2 = {m0_ref['h2_2t_r']}R`, "
        f"`MaxDD = {m0_ref['max_dd_2t_pct']}%`, `IndepTF = {m0_ind['sum_2t_r']}R`, `{m0_ind['n']}t`)."
    )
    lines.append("")

    lines.append("## 2. Gate 1 Benchmark Exit Dissection (`5` ZPJ Evolution/Exhaustion Anchors + `13` `STR_V2` Samples)")
    lines.append("| Anchor | Sym TF | `ORX0_StepBE` | `ORX4_V1_MA35` | `ORX5_OrbitHold` | `ORX6_PuffV1_Baton` | `ORX7_EvolvedPuff` | `ORX8_NoExemp` |")
    lines.append("|---|---|---:|---:|---:|---:|---:|---:|")
    for a in g1["anchors_5"]:
        p = a["policies"]
        lines.append(
            f"| `{a['tag']}` | `{a['sym_clean']} {a['tf']}` | "
            f"`{p['ORX0_StepBE_Base']['net_2t_r']}R` ({p['ORX0_StepBE_Base']['bars_held']}b) | "
            f"`{p['ORX4_OuterMA35_Ride']['net_2t_r']}R` ({p['ORX4_OuterMA35_Ride']['bars_held']}b) | "
            f"`{p['ORX5_OrbitUpgrade_Hold']['net_2t_r']}R` ({p['ORX5_OrbitUpgrade_Hold']['bars_held']}b) | "
            f"**`{p['ORX6_OrbitHold_PuffV1_Baton']['net_2t_r']}R`** ({p['ORX6_OrbitHold_PuffV1_Baton']['bars_held']}b) | "
            f"**`{p['ORX7_OrbitHold_EvolvedPuff_LiveDiv']['net_2t_r']}R`** ({p['ORX7_OrbitHold_EvolvedPuff_LiveDiv']['bars_held']}b) | "
            f"`{p['ORX8_StepBE_EvolvedPuff_NoExemp']['net_2t_r']}R` ({p['ORX8_StepBE_EvolvedPuff_NoExemp']['bars_held']}b) |"
        )
    lines.append("")
    lines.append("### `STR_V2` Mid_Trend Sample Paired Exits (`1st` In_Window Entry)")
    lines.append("| Sample | Sym TF | `ORX0_StepBE` | `ORX4_V1_MA35` | `ORX5_OrbitHold` | `ORX6_PuffV1_Baton` | `ORX7_EvolvedPuff` | `ORX8_NoExemp` |")
    lines.append("|---|---|---:|---:|---:|---:|---:|---:|")
    for s in g1["samples_13"]:
        if not s["has_entry"]:
            continue
        ex = s["exits_2t_r"]
        lines.append(
            f"| `{s['sid_clean']}` | `{s['sym_clean']} {s['tf']}` | "
            f"`{ex['ORX0_StepBE_Base']}R` | `{ex['ORX4_OuterMA35_Ride']}R` | "
            f"`{ex['ORX5_OrbitUpgrade_Hold']}R` | **`{ex['ORX6_OrbitHold_PuffV1_Baton']}R`** | "
            f"**`{ex['ORX7_OrbitHold_EvolvedPuff_LiveDiv']}R`** | `{ex['ORX8_StepBE_EvolvedPuff_NoExemp']}R` |"
        )
    lines.append("")

    lines.append(f"## 3. Track I: Fixed Mid_Trend Entry × `8` Factorial Exit Policies (`{res['initial_capital_rmb']} RMB` `Cap_FreeBE=8`)")
    for sc_name in ("All_8TF_5m_1d", "Core_15m_1d", "Swing_60m_1d"):
        lines.append(f"### Scope `{sc_name}`")
        lines.append("| Model | Exit Policy | Paired Raw `2t` (`N`) | `Indep` N (`WR%`) | `Indep` Sum `2t` (`ΔORX0` / `ΔORX4`) | `Indep` `H1 / H2` | `Cap8` N | `Cap8` Net `2t` (`ΔORX0` / `ΔORX4`) | `Cap8` `PF / MaxDD%` |")
        lines.append("|---|---|---:|---:|---:|---:|---:|---:|---:|")
        for m in MODELS_MT:
            for ek in ORBIT_EXIT_V2_POLICIES:
                im = g3["scopes"][sc_name][ek]["indep_tf"][m]
                cm = g3["scopes"][sc_name][ek]["standalone_cap8"][m]
                lines.append(
                    f"| `{m}` | `{ek}` | `{im['paired_raw_sum_2t_r']}R` ({im['paired_raw_n']}) | "
                    f"{im['n']} (`{im['wr_2t_pct']}%`) | "
                    f"`{im['sum_2t_r']}R` (`{im['delta_vs_stepbe_2t_r']}R` / `{im['delta_vs_orx4_2t_r']}R`) | "
                    f"`{im['h1_2t_r']}R / {im['h2_2t_r']}R` | {cm['n']} | "
                    f"**`{cm['net_2t_r']}R`** (`{cm['delta_vs_stepbe_2t_r']}R` / `{cm['delta_vs_orx4_2t_r']}R`) | "
                    f"`{cm['pf_2t']} / {cm['max_dd_2t_pct']}%` |"
                )
        lines.append("")

    lines.append("## 4. Small_TF (`3m..15m`) High_SNR (`ATR >= 15t`) vs Low_SNR (`< 15t`) Exit Attribution (`MT4_Stacked`)")
    lines.append("| Bucket | Exit Policy | `Indep` N | WR% | Avg `2t` | Sum `2t` (`D57`) | `H1 / H2` | `PF / MaxDD_R` |")
    lines.append("|---|---|---:|---:|---:|---:|---:|---:|")
    for b_name, b_map in g3["small_tf_3m_15m_snr"].items():
        for ek in ORBIT_EXIT_V2_POLICIES:
            sm = b_map[ek]
            lines.append(
                f"| `{b_name}` | `{ek}` | {sm['n']} | `{sm['wr_2t_pct']}%` | `{sm['avg_2t_r']}R` | "
                f"`{sm['sum_2t_r']}R` (`{sm['sum_d57_r']}R`) | `{sm['h1_2t_r']}R / {sm['h2_2t_r']}R` | "
                f"`{sm['pf_2t']} / {sm['max_dd_2t_r']}R` |"
            )
    lines.append("")

    lines.append("## 5. Track II: Early_Trend `Evo2 Gold_Core` Upgrading into `20_35` Orbit — Paired Exit Diagnostic")
    lines.append("| Subset | Exit Policy | Paired N | Paired Sum `2t` | `Indep` N (`WR%`) | `Indep` Sum `2t` | `Indep` `H1 / H2` | `PF / MaxDD_R` |")
    lines.append("|---|---|---:|---:|---:|---:|---:|---:|")
    for sub_k, sub_m in g3["gold_orbit_upgrade_diag"].items():
        for g_pol in GOLD_DIAG_EXITS:
            row = sub_m[g_pol]
            im = row["indep_tf"]
            lines.append(
                f"| `{sub_k}` | `{g_pol}` | {row['paired_n']} | **`{row['paired_sum_2t_r']}R`** | "
                f"{im['n']} (`{im['wr_2t_pct']}%`) | `{im['sum_2t_r']}R` | `{im['h1_2t_r']}R / {im['h2_2t_r']}R` | "
                f"`{im['pf_2t']} / {im['max_dd_2t_r']}R` |"
            )
    lines.append("")

    lines.append("## 6. `D_72` Dedicated Sleeve (`M0 Cap=8` + `MidTrend Cap=3` at `0.5R`) & `D_79` `AU+AG` Shared `K=1`")
    lines.append("| Key (`Scope|Model|Exit`) | Total N (`MT_N`) | Net `2t` (`D57`) | `ΔM0` `2t` | `H1 / H2` (`ΔH1 / ΔH2`) | `MaxDD%` (`Eq15%`) |")
    lines.append("|---|---:|---:|---:|---:|---:|")
    for k_c, ded in g3["portfolio_dedicated_cap8_plus_3"].items():
        lines.append(
            f"| `{k_c}` | {ded['total_n']} ({ded['mt_accepted_n']}) | **`{ded['net_2t_r']}R`** (`{ded['net_d57_r']}R`) | "
            f"`{ded['delta_vs_m0_2t_r']}R` | `{ded['h1_2t_r']}R / {ded['h2_2t_r']}R` (`{ded['delta_h1_vs_m0_2t_r']}R / {ded['delta_h2_vs_m0_2t_r']}R`) | "
            f"`{ded['max_dd_2t_pct']}%` (`{ded['eq15_2t_pct']}%`) |"
        )
    lines.append("")
    lines.append("### `D_79` Separate `AU+AG` Shared `K=1` (`MT4_Stacked`)")
    lines.append("| Key | N | WR% | Avg `2t` | Sum `2t` (`D57`) | `PF / MaxDD_R` |")
    lines.append("|---|---:|---:|---:|---:|---:|")
    for k_p, pm in g3["precious_d79_shared_k1"].items():
        lines.append(
            f"| `{k_p}` | {pm['n']} | `{pm['wr_2t_pct']}%` | `{pm['avg_2t_r']}R` | "
            f"`{pm['sum_2t_r']}R` (`{pm['sum_d57_r']}R`) | `{pm['pf_2t']} / {pm['max_dd_2t_r']}R` |"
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
    gate1_res = run_gate1_exit_benchmark_audit(cost_table)

    syms_std = UNIVERSE_15[:2] if args.smoke else UNIVERSE_15
    syms_prec = PRECIOUS_2[:1] if args.smoke else PRECIOUS_2
    tasks = [(s, cost_table, True) for s in syms_std] + [(s, cost_table, False) for s in syms_prec]
    n_workers = min(len(tasks), max(1, (os.cpu_count() or 4) - 1), 8)
    with mp.get_context("spawn").Pool(processes=n_workers) as pool:
        worker_outs = pool.map(_process_symbol_worker, tasks)

    std_set = set(syms_std)
    evo_m0_all: List[Dict[str, Any]] = []
    mt_std_all: List[Dict[str, Any]] = []
    mt_prec_all: List[Dict[str, Any]] = []
    total_bars_9tf = 0
    max_close_ts = 0

    for out in worker_outs:
        max_close_ts = max(max_close_ts, int(out["max_loaded_close_ts"]))
        if out["sym"] in std_set:
            total_bars_9tf += int(out["design_bars_9tf"])
            evo_m0_all.extend(out["evo_m0_records"])
            mt_std_all.extend(out["mt_records"])
        else:
            mt_prec_all.extend(out["mt_records"])

    assert max_close_ts <= CUTOFF_TS, f"Data cutoff exceeded: {max_close_ts} > {CUTOFF_TS}"
    gate3_res = _compute_gate3_tables(evo_m0_all, mt_std_all, mt_prec_all)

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
        "total_bars_9tf": int(total_bars_9tf),
        "elapsed_sec": elapsed,
        "p0_checks": p0_res,
        "gate1_exit_audit": gate1_res,
        "gate3": gate3_res,
        "verdicts": verdicts,
    }

    if args.smoke:
        print(json.dumps({"smoke_ok": True, "elapsed_sec": elapsed, "gate1_pass": gate1_res["gate1_exit_pass"], "verdicts": verdicts}, indent=2))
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
        "positive_samples": [f"STR-V2-0015/{s}" for s in ALL_13_SAMPLES] + [
            "WIN:SHFE.sn2612P350000:1m:2026-11-05_2228__2026-11-06_0010:long",
            "WIN:SHFE.sn2612P350000:3m:2026-11-05_2233__2026-11-06_0012:long",
            "WIN:CFFEX.MO2612-C-6000:1m:2026-11-26_1449__2026-11-27_1458:long",
            "WIN:KQ.i@GFEX.lc:15m:2025-10-16_1400__2025-10-17_1415:long",
            "WIN:KQ.i@GFEX.lc:60m_s60m:2025-10-21_1415__2025-10-31_1000:long",
        ],
        "negative_samples": [],
        "judgments_jsonl": None,
        "formula_entry": [
            "quant_lib/exits/orbit_rail_exit/orbit_rail_exit_v2.py",
            "quant_lib/regimes/ma_puff_shrink_fsm/v1.py",
        ],
        "review_queues": [],
    }
    manifest_path.write_text(json.dumps(manifest_payload, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({"run_247_done": True, "elapsed_sec": elapsed, "verdicts": verdicts, "report_num_verify": ok_verify}, indent=2))


if __name__ == "__main__":
    main()
