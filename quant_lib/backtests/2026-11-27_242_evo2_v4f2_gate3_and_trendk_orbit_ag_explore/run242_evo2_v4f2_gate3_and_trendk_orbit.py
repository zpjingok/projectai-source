#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Run 242 (Explore · D-78 Gate 3):
  - Track A: Frozen `Evo2 v2` (`cand_scurve_evo2_full_routed_v2`) × `turtle_soup_state/v4`
    `F2_MA20_NoSuppress_Hollow` (Same-TF `L3∪L4` ban + Asymmetric HTF `L3/L4` corridor gate)
    & `turtle_soup_state/v3` `F1 S4_DANGER` single-variable and synergy Gate 3 sandbox (`5m..1d`).
  - Track B: Good-K `TrendK` (`scan_trend_k`, `15m..1d` & `Swing 60m..1d`) Orbit-Purified
    Independent Atomic Sub-Strategy (`D-72` separate ledger, never mixed into `Evo2` `K=1` pool),
    evaluated under `StepBE_No48` and `Wait3R_SD2` with `20`-seed matched-gate, matched-risk,
    matched-exit random entry baselines (`ΔRS_2t`).

Hard Locks:
  - `Design_2025_2026 ONLY` (`r189.DESIGN_START .. r189.DATA_CUTOFF`, `15` Tianqin index contracts,
    `Val_Look = 0`, `MT4_Look = 0`).
  - Zero edits to frozen `.py` modules or `live_monitor/`.
  - Strictly ZERO `MA100/175/300` (`big_ma_background` AST- and runtime-banned) and ZERO calendar
    time-gap filters (`D-75` pure continuous OHLC bar sequence).

Usage:
    .venv/bin/python quant_lib/backtests/2026-11-27_242_evo2_v4f2_gate3_and_trendk_orbit_ag_explore/run242_evo2_v4f2_gate3_and_trendk_orbit.py --smoke
    .venv/bin/python quant_lib/backtests/2026-11-27_242_evo2_v4f2_gate3_and_trendk_orbit_ag_explore/run242_evo2_v4f2_gate3_and_trendk_orbit.py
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
from typing import Any, Dict, List, Sequence, Tuple

import numpy as np

warnings.filterwarnings("ignore", category=RuntimeWarning)

RUN_ID = 242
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

from e08_backtest.core_v1.report import build_core_manifest, verify_report_numbers_in_json  # noqa: E402
from live_monitor.incubator.runner import _strict_close_ts  # noqa: E402
import run171_ma102035_duckhead_r4_explore as r171  # noqa: E402
import run172_duckhead_f3_f4_pnl_diag_explore as r172  # noqa: E402
import run189_scurve_3branch_ablation_explore as r189  # noqa: E402
import run227_scurve_evo2_gate3_exit_pk as r227  # noqa: E402

from quant_lib.entries.s_curve import scurve_evolved_v2 as evo2  # noqa: E402
from quant_lib.exits.scurve_tier_routed_exit import v1 as stre  # noqa: E402
from quant_lib.regimes.kline_primitives import trend_k as tk_mod  # noqa: E402
from quant_lib.regimes.kline_primitives import two_bar_k as tbk  # noqa: E402
from quant_lib.regimes.multi_ma_s_fsm import v5_ignition_refined as mma_v5  # noqa: E402
from quant_lib.regimes.turtle_soup_state import v3 as tsv3  # noqa: E402
from quant_lib.regimes.turtle_soup_state import v4 as tsv4  # noqa: E402
from quant_lib.strategies import scurve_evo2_full_routed_5m_1d_v1 as strat_full_v1  # noqa: E402
from quant_lib.strategies import scurve_evo2_full_routed_5m_1d_v2 as strat_full_v2  # noqa: E402
from quant_lib.strategies import scurve_evolved_v2_routed_v1 as strat_routed  # noqa: E402

DESIGN_START = r189.DESIGN_START
DESIGN_START_TS = int(r189.DESIGN_START_TS)
DATA_CUTOFF = r189.DATA_CUTOFF
CUTOFF_TS = int(r189.CUTOFF_TS)
SPLIT_2026_TS = int(r189.SPLIT_2026_TS)
UNIVERSE_15: Tuple[str, ...] = tuple(r189.UNIVERSE_15)
U_GATE2_TICKS = float(r189.U_GATE2_TICKS)

TFS_8: Tuple[str, ...] = ("5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d")
TFS_TRENDK: Tuple[str, ...] = ("15m", "30m", "60m", "120m", "240m", "1d")
TFS_SWING: Tuple[str, ...] = ("60m", "120m", "240m", "1d")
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
TRENDK_MAX_RISK_ATR = 3.5
N_RAND_SEEDS = 20

ROUTED_EK = "Routed"
SB_EK = "StepBE_No48"
W3_EK = "Wait3R_SD2"
TK_EXITS: Tuple[str, ...] = (SB_EK, W3_EK)

TRACK_A_MODELS: Tuple[str, ...] = (
    "V0_Evo2_V1_Ref",
    "M0_Evo2_V2_Base",
    "M1_V2_SameF2",
    "M2_V2_AsymHTF_F2",
    "M3_V2_Full_V4F2",
    "M4_V2_Run240_V3S4",
    "M5_V2_Synergy_F2_V3S4",
    "M6_Ctrl_PureF1_L4Ban",
)

TRACK_B_MODELS: Tuple[str, ...] = (
    "TK0_Raw",
    "TK1_NoF2",
    "TK2_SameL2_NoF2",
    "TK3_DualOrbit_NoF2",
    "TK4_DualOrbit_CleanAll",
)

TRACK_B_RS_MODELS: Tuple[str, ...] = (
    "TK0_Raw",
    "TK2_SameL2_NoF2",
    "TK3_DualOrbit_NoF2",
    "TK4_DualOrbit_CleanAll",
)


def _sha12(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()[:12]


def _det_seed(tag: str, seed_idx: int) -> int:
    return int(hashlib.md5(f"r242|{tag}|{seed_idx}".encode("utf-8")).hexdigest()[:8], 16)


def _close_ts_with_fallback(bar: Dict[str, Any], tf: str) -> int:
    if tf in ("5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d", "2d"):
        return int(_strict_close_ts(bar, tf))
    return int(bar["time"]) + int(TF_SEC[tf])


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


def _summarize_trade_list(
    trades: Sequence[Dict[str, Any]],
    *,
    ek: str = ROUTED_EK,
) -> Dict[str, Any]:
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
        "avg_d57_r": round(sum_d / n, 4),
        "sum_2t_r": round(sum_2, 2),
        "sum_d57_r": round(sum_d, 2),
        "h1_2t_r": round(h1, 2),
        "h2_2t_r": round(h2, 2),
        "pf_2t": round(pf_2, 2),
        "max_dd_2t_r": round(mdd, 2),
        "eq15_2t_pct": round(eq15_2_pct, 2),
    }


def _compute_tf_sensors(
    bars: List[Dict[str, Any]],
    sym: str,
    tf: str,
    *,
    need_tb2_ma: bool,
) -> Dict[str, Any]:
    """Compute strictly causal v4, v3, and TwoBarK sensors on continuous OHLC bars (`D-75`)."""
    times_open = np.array([int(b["time"]) for b in bars], dtype=np.int64)
    times_c = np.array([_close_ts_with_fallback(b, tf) for b in bars], dtype=np.int64)
    times_c_mono = np.maximum.accumulate(times_c)
    o, h, l, c = r171.bars_to_arrays(bars)
    n = len(c)

    tb_ma_mask = {1: np.zeros(n, dtype=bool), -1: np.zeros(n, dtype=bool)}
    if need_tb2_ma:
        for x in tbk.scan_two_bar_k(bars, sym, mode="TB2_SweepReclaim", require_ma_interact=True, apply_cooldown=False):
            tb_ma_mask[int(x["side"])][int(x["sig_idx"])] = True

    v4_ctx = tsv4.precompute_turtle_soup_v4(o, h, l, c)
    v3_ctx = tsv3.precompute_turtle_soup_v3(o, h, l, c)

    return {
        "bars": bars,
        "n": n,
        "times_open": times_open,
        "times_c": times_c,
        "times_c_mono": times_c_mono,
        "o": o,
        "h": h,
        "l": l,
        "c": c,
        "tb_ma_mask": tb_ma_mask,
        "v4": v4_ctx,
        "v3": v3_ctx,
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


def _eval_regime_flags_at_bar(
    tf_data: Dict[str, Dict[str, Any]],
    tf_c: str,
    wide_parents: Sequence[Tuple[str, float]],
    jv: int,
    sdv: int,
) -> Dict[str, Any]:
    """Strictly causal evaluation of V1, v4 (F2 & F1), and v3 (F1 S4) at `(tf_c, jv, sdv)`."""
    cd = tf_data[tf_c]
    tc = int(cd["times_c"][jv])
    opp = -int(sdv)

    same_f2_cls = tsv4.classify_ts_v4_same_tf(cd["v4"], "F2_MA20_NoSuppress_Hollow", jv, sdv)
    same_f1_cls = tsv4.classify_ts_v4_same_tf(cd["v4"], "F1_SingleSpoon_Corridor", jv, sdv)
    same_v3_cls = tsv3.classify_ts_v3_for_entry(cd["v3"], "F1_RibbonNoS_BoxBreak_TipK", jv, sdv)

    same_f2_ban = same_f2_cls in ("L3_SpoonHollow_SameBan", "L4_SweepDanger_SameBan")
    same_f2_l2 = same_f2_cls == "L2_SteadyOrbit_Allow"
    same_f1_ban = same_f1_cls in ("L3_SpoonHollow_SameBan", "L4_SweepDanger_SameBan")
    same_v3_s4_dz = same_v3_cls in ("DZ_LateChase", "DZ_Both")

    htf_opp_tb2_ma_w2 = False
    htf_f2_l4 = False
    htf_f2_l3 = False
    htf_f2_l2 = False
    htf_f2_cnt_l4 = False
    htf_f1_l4 = False
    htf_f1_l3 = False
    htf_v3_s4_dz = False

    for tf_p, _ in wide_parents:
        pd = tf_data[tf_p]
        j_p = int(np.searchsorted(pd["times_c_mono"], tc, side="right")) - 1
        if j_p < 0:
            continue
        if (not htf_opp_tb2_ma_w2) and np.any(pd["tb_ma_mask"][opp][max(0, j_p - 2) : j_p + 1]):
            htf_opp_tb2_ma_w2 = True

        c_f2 = tsv4.classify_ts_v4_from_htf(pd["v4"], "F2_MA20_NoSuppress_Hollow", j_p, sdv)
        if c_f2 == "HTF_L4_SweepAllBan":
            htf_f2_l4 = True
        elif c_f2 == "HTF_L3_ChildCorridor_Allow":
            htf_f2_l3 = True
        elif c_f2 == "HTF_L2_Orbit_Allow":
            htf_f2_l2 = True
        elif c_f2 == "HTF_Counter_Into_L4_Ban":
            htf_f2_cnt_l4 = True

        c_f1 = tsv4.classify_ts_v4_from_htf(pd["v4"], "F1_SingleSpoon_Corridor", j_p, sdv)
        if c_f1 == "HTF_L4_SweepAllBan":
            htf_f1_l4 = True
        elif c_f1 == "HTF_L3_ChildCorridor_Allow":
            htf_f1_l3 = True

        c_v3 = tsv3.classify_ts_v3_for_entry(pd["v3"], "F1_RibbonNoS_BoxBreak_TipK", j_p, sdv)
        if c_v3 in ("DZ_LateChase", "DZ_Both"):
            htf_v3_s4_dz = True

    if htf_f2_l4:
        htf_f2_bkt = "HTF_L4_SweepAllBan"
    elif htf_f2_l3:
        htf_f2_bkt = "HTF_L3_ChildCorridor_Allow"
    elif htf_f2_cnt_l4:
        htf_f2_bkt = "HTF_Counter_Into_L4_Ban"
    elif htf_f2_l2:
        htf_f2_bkt = "HTF_L2_Orbit_Allow"
    else:
        htf_f2_bkt = "HTF_Neutral_Allow"

    htf_f2_orbit_ok = (htf_f2_bkt == "HTF_L2_Orbit_Allow") if len(wide_parents) > 0 else True

    return {
        "htf_opp_tb2_ma_w2": htf_opp_tb2_ma_w2,
        "same_f2_cls": same_f2_cls,
        "same_f2_ban": same_f2_ban,
        "same_f2_l2": same_f2_l2,
        "htf_f2_l4": htf_f2_l4,
        "htf_f2_l3": htf_f2_l3,
        "htf_f2_bkt": htf_f2_bkt,
        "htf_f2_orbit_ok": htf_f2_orbit_ok,
        "same_f1_ban": same_f1_ban,
        "htf_f1_l4": htf_f1_l4,
        "htf_f1_l3": htf_f1_l3,
        "same_v3_s4_dz": same_v3_s4_dz,
        "htf_v3_s4_dz": htf_v3_s4_dz,
    }


def _derive_track_a_pass(flags: Dict[str, Any], *, is_gold: bool) -> Dict[str, bool]:
    m0 = (not is_gold) or (not bool(flags["htf_opp_tb2_ma_w2"]))
    same_f2_ok = not bool(flags["same_f2_ban"])
    htf_f2_ok = (not bool(flags["htf_f2_l4"])) if is_gold else (not (bool(flags["htf_f2_l4"]) or bool(flags["htf_f2_l3"])))

    same_f1_ok = not bool(flags["same_f1_ban"])
    htf_f1_ok = (not bool(flags["htf_f1_l4"])) if is_gold else (not (bool(flags["htf_f1_l4"]) or bool(flags["htf_f1_l3"])))

    v3_s4_ok = (not bool(flags["same_v3_s4_dz"])) and (is_gold or (not bool(flags["htf_v3_s4_dz"])))

    m1 = bool(m0 and same_f2_ok)
    m2 = bool(m0 and htf_f2_ok)
    m3 = bool(m0 and same_f2_ok and htf_f2_ok)
    m4 = bool(m0 and v3_s4_ok)
    m5 = bool(m3 and v3_s4_ok)
    m6 = bool(m0 and same_f1_ok and htf_f1_ok)
    return {
        "V0_Evo2_V1_Ref": True,
        "M0_Evo2_V2_Base": bool(m0),
        "M1_V2_SameF2": m1,
        "M2_V2_AsymHTF_F2": m2,
        "M3_V2_Full_V4F2": m3,
        "M4_V2_Run240_V3S4": m4,
        "M5_V2_Synergy_F2_V3S4": m5,
        "M6_Ctrl_PureF1_L4Ban": m6,
    }


def _derive_track_b_pass(flags: Dict[str, Any]) -> Dict[str, bool]:
    no_f2 = (not bool(flags["same_f2_ban"])) and (not (bool(flags["htf_f2_l4"]) or bool(flags["htf_f2_l3"])))
    tk2 = bool(flags["same_f2_l2"]) and no_f2
    tk3 = bool(flags["same_f2_l2"]) and bool(flags["htf_f2_orbit_ok"])
    tk4 = (
        tk3
        and (not bool(flags["same_v3_s4_dz"]))
        and (not bool(flags["htf_v3_s4_dz"]))
        and (not bool(flags["htf_opp_tb2_ma_w2"]))
    )
    return {
        "TK0_Raw": True,
        "TK1_NoF2": bool(no_f2),
        "TK2_SameL2_NoF2": tk2,
        "TK3_DualOrbit_NoF2": tk3,
        "TK4_DualOrbit_CleanAll": tk4,
    }


def run_p0_checks() -> Dict[str, Any]:
    frozen_expected = {
        "scurve_evolved_v2": (Path(evo2.__file__), "9ce5cabe2cfb"),
        "scurve_tier_routed_exit_v1": (Path(stre.__file__), "08d62ae63ccb"),
        "two_bar_k": (Path(tbk.__file__), "9b218bded52a"),
        "turtle_soup_state_v3": (Path(tsv3.__file__), "437b5c863449"),
        "turtle_soup_state_v4": (Path(tsv4.__file__), "86caa662e286"),
        "scurve_evo2_full_routed_5m_1d_v1": (Path(strat_full_v1.__file__), "8ee37272c799"),
    }
    shas: Dict[str, str] = {}
    for name, (fpath, exp_sha) in frozen_expected.items():
        got = _sha12(fpath)
        assert got == exp_sha, f"Frozen {name} modified: expected {exp_sha}, got {got}"
        shas[name] = got

    shas["trend_k"] = _sha12(Path(tk_mod.__file__))
    shas["scurve_evo2_full_routed_5m_1d_v2"] = _sha12(Path(strat_full_v2.__file__))
    shas["run242_script"] = _sha12(Path(__file__))

    # Confirm zero big_ma_background / MA(100,175,300) imports in AST & sys.modules
    src_text = Path(__file__).read_text(encoding="utf-8")
    tree = ast.parse(src_text)
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module and "big_ma" in node.module:
            raise AssertionError(f"Forbidden big_ma import: {node.module}")
        if isinstance(node, ast.Import):
            for alias in node.names:
                if "big_ma" in alias.name:
                    raise AssertionError(f"Forbidden big_ma import: {alias.name}")
    loaded_big_ma = [m for m in sys.modules if "big_ma" in m]
    assert not loaded_big_ma, f"Forbidden big_ma module loaded: {loaded_big_ma}"

    core_ran = _run_unittest_dir("e08_backtest/core_v1/tests")
    tbk_ran = _run_unittest("quant_lib.regimes.kline_primitives.test_two_bar_k")
    v2_ran = _run_unittest("quant_lib.regimes.turtle_soup_state.test_v2")
    v3_ran = _run_unittest("quant_lib.regimes.turtle_soup_state.test_v3")
    v4_ran = _run_unittest("quant_lib.regimes.turtle_soup_state.test_v4")

    # Causal truncation check on KQ.i@CFFEX.IM 15m + 60m
    bars_15_full = r171.load_bars_strict("KQ.i@CFFEX.IM", "15m", CUTOFF_TS)
    bars_60_full = r171.load_bars_strict("KQ.i@CFFEX.IM", "60m", CUTOFF_TS)
    cut_idx = len(bars_15_full) - 200
    cut_ts_15 = int(_close_ts_with_fallback(bars_15_full[cut_idx - 1], "15m"))
    bars_15_pref = bars_15_full[:cut_idx]
    bars_60_pref = [b for b in bars_60_full if int(_close_ts_with_fallback(b, "60m")) <= cut_ts_15]

    s15_f = _compute_tf_sensors(bars_15_full, "KQ.i@CFFEX.IM", "15m", need_tb2_ma=True)
    s15_p = _compute_tf_sensors(bars_15_pref, "KQ.i@CFFEX.IM", "15m", need_tb2_ma=True)
    for m_key in ("F1_SingleSpoon_Corridor", "F2_MA20_NoSuppress_Hollow"):
        for d_k in ("state_up", "state_down"):
            assert np.array_equal(
                s15_f["v4"]["modes"][m_key][d_k][:cut_idx],
                s15_p["v4"]["modes"][m_key][d_k],
            ), f"v4 causal truncation diff: {m_key}/{d_k}"
    for d_k in ("state_up", "state_down", "danger_active_up", "danger_active_down"):
        assert np.array_equal(
            s15_f["v3"]["modes"]["F1_RibbonNoS_BoxBreak_TipK"][d_k][:cut_idx],
            s15_p["v3"]["modes"]["F1_RibbonNoS_BoxBreak_TipK"][d_k],
        ), f"v3 causal truncation diff: {d_k}"
    for sd in (1, -1):
        assert np.array_equal(s15_f["tb_ma_mask"][sd][:cut_idx], s15_p["tb_ma_mask"][sd])

    tk_f = {(int(e["sig_idx"]), int(e["side"])) for e in tk_mod.scan_trend_k(bars_15_full, "KQ.i@CFFEX.IM") if int(e["sig_idx"]) < cut_idx}
    tk_p = {(int(e["sig_idx"]), int(e["side"])) for e in tk_mod.scan_trend_k(bars_15_pref, "KQ.i@CFFEX.IM")}
    assert tk_f == tk_p, f"scan_trend_k causal truncation mismatch: {tk_f ^ tk_p}"

    s60_f = _compute_tf_sensors(bars_60_full, "KQ.i@CFFEX.IM", "60m", need_tb2_ma=True)
    s60_p = _compute_tf_sensors(bars_60_pref, "KQ.i@CFFEX.IM", "60m", need_tb2_ma=True)
    n60_p = len(bars_60_pref)
    assert np.array_equal(
        s60_f["v4"]["modes"]["F2_MA20_NoSuppress_Hollow"]["state_down"][:n60_p],
        s60_p["v4"]["modes"]["F2_MA20_NoSuppress_Hollow"]["state_down"],
    )

    return {
        "p0_all_pass": True,
        "sha12": shas,
        "core_v1_tests_ran": int(core_ran),
        "tbk_tests_ran": int(tbk_ran),
        "ts_v2_v3_v4_tests_ran": int(v2_ran + v3_ran + v4_ran),
        "causal_truncation_diff": 0,
        "big_ma_modules_loaded": 0,
    }


def _build_tk_regime_pools(
    tf_data: Dict[str, Dict[str, Any]],
    tf_c: str,
    wide_parents: Sequence[Tuple[str, float]],
    d0: int,
    n: int,
    atr_eff: np.ndarray,
    min_atr: float,
) -> Dict[Tuple[str, int], np.ndarray]:
    """Build exact eligible bar pools `[max(d0, 45) .. n-2]` per `(tk_model, side)` for matched random entries."""
    lo_j = max(int(d0), 45)
    hi_j = int(n) - 1  # exclusive upper bound -> up to n - 2
    pools: Dict[Tuple[str, int], List[int]] = {
        (m, sd): [] for m in TRACK_B_RS_MODELS for sd in (1, -1)
    }
    if hi_j <= lo_j:
        return {k: np.array([], dtype=np.int32) for k in pools}

    for j in range(lo_j, hi_j):
        ae = float(atr_eff[j])
        if not (math.isfinite(ae) and ae >= min_atr):
            continue
        for sd in (1, -1):
            flags = _eval_regime_flags_at_bar(tf_data, tf_c, wide_parents, j, sd)
            mpass = _derive_track_b_pass(flags)
            for m in TRACK_B_RS_MODELS:
                if mpass[m]:
                    pools[(m, sd)].append(j)

    return {k: np.array(v, dtype=np.int32) for k, v in pools.items()}


def _process_symbol_worker(args: Tuple[str, Dict[str, Dict[str, float]]]) -> Dict[str, Any]:
    sym, cost_table = args
    cost_info = r227._lookup_cost(cost_table, sym)
    tick = float(cost_info["tick"])

    tf_data: Dict[str, Dict[str, Any]] = {}
    parent_set = set(PARENT_TFS)
    max_loaded_close_ts = 0

    for tf in ALL_LOAD_TFS:
        bs = r171.load_bars_strict(sym, tf, CUTOFF_TS)
        if not bs or len(bs) < 35:
            continue
        sd = _compute_tf_sensors(bs, sym, tf, need_tb2_ma=(tf in parent_set))
        max_loaded_close_ts = max(max_loaded_close_ts, int(np.max(sd["times_c"])))
        assert int(np.max(sd["times_c"])) <= CUTOFF_TS, f"Cutoff leak in {sym} {tf}"
        d0 = next((i for i, t in enumerate(sd["times_open"]) if int(t) >= DESIGN_START_TS), None)
        sd["d0"] = d0
        sd["design_bars"] = int(len(bs) - d0) if d0 is not None else 0
        tf_data[tf] = sd

    design_bars_8tf = sum(int(tf_data[tf]["design_bars"]) for tf in TFS_8 if tf in tf_data)
    evo_records: List[Dict[str, Any]] = []
    tk_records: List[Dict[str, Any]] = []
    # Random baseline accumulators keyed by (tk_model, ek, tf) -> {"cnt": int, "seed_sums_2t": list[float]}
    tk_rand_cells: Dict[Tuple[str, str, str], Dict[str, Any]] = {}

    for tf in TFS_8:
        cd = tf_data.get(tf)
        if cd is None or cd["d0"] is None or cd["n"] < 70:
            continue
        d0 = int(cd["d0"])
        n = int(cd["n"])
        o, h, l, c = cd["o"], cd["h"], cd["l"], cd["c"]
        times_open, times_c = cd["times_open"], cd["times_c"]
        wide_parents = _wide_parents_for_tf(tf_data, tf)

        stre_by_side = {
            1: stre.precompute_tier_exit_context(o, h, l, c, 1),
            -1: stre.precompute_tier_exit_context(o, h, l, c, -1),
        }
        ctx_reg = mma_v5.precompute_multi_s_v5_context(o, h, l, c)
        min_j_v2 = max(0, d0 - 90)
        evo_res = evo2.scan_scurve_evolved_v2(o, h, l, c, times=times_open, mode="full_ab_it", min_j=min_j_v2)

        m0_j_by_side: Dict[int, List[int]] = {1: [], -1: []}

        # --- Track A: Evo2 v2 candidates on 5m..1d ---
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
                base_mode, pol = strat_full_v1.TIER_B_BASE_EXIT_MODE, strat_full_v1.TIER_B_EXIT_POLICY
            else:
                base_mode, pol = strat_full_v1.GOLD_BASE_EXIT_MODE, strat_full_v1.GOLD_EXIT_POLICY
            scale_parts = [int(x) for x in sk.split("_")]
            f_p, m_p = scale_parts[0], scale_parts[1]

            sim_routed = stre.simulate_tier_routed_exit_causal(
                stre_by_side[sdv], jv, n - 1, sdv, sl_v, rk_v, cost_info, times_c,
                base_exit_mode=base_mode, policy=pol, scale_f=f_p, scale_m=m_p,
            )
            flags = _eval_regime_flags_at_bar(tf_data, tf, wide_parents, jv, sdv)
            vpass = _derive_track_a_pass(flags, is_gold=(not is_tb))
            if vpass["M0_Evo2_V2_Base"]:
                m0_j_by_side[sdv].append(jv)

            evo_records.append({
                "sym": sym,
                "tf": tf,
                "j": jv,
                "side": sdv,
                "scale": sk,
                "evo_tier": tier_code,
                "entry_close_ts": int(times_c[jv]),
                "year_bucket": "H2_2026" if int(times_open[jv]) >= SPLIT_2026_TS else "H1_2025",
                "flags": flags,
                "veto_pass": vpass,
                "exits": {
                    ROUTED_EK: r227._slim_stre_exit(sim_routed, jv),
                },
            })

        # --- Track B: TrendK independent atomic candidates on 15m..1d ---
        if tf in TFS_TRENDK:
            atr14_arr = cd["v4"]["atr14"]
            atr_eff_pos = stre_by_side[1]["atr_eff"]
            tk_evs = tk_mod.scan_trend_k(cd["bars"], sym)
            tf_tk_recs: List[Dict[str, Any]] = []
            m0_arr_side = {
                1: np.array(sorted(m0_j_by_side[1]), dtype=np.int32),
                -1: np.array(sorted(m0_j_by_side[-1]), dtype=np.int32),
            }

            for ev in tk_evs:
                jv, sdv = int(ev["sig_idx"]), int(ev["side"])
                if not (d0 <= jv < n - 1):
                    continue
                atr14_t = float(atr14_arr[jv])
                atr_eff_t = float(atr_eff_pos[jv])
                if not (math.isfinite(atr14_t) and atr14_t > 0.0 and math.isfinite(atr_eff_t) and atr_eff_t > 0.0):
                    continue

                sl_v = (float(ev["box_low"]) - tick) if sdv == 1 else (float(ev["box_high"]) + tick)
                rk_v = abs(float(c[jv]) - sl_v)
                if not (math.isfinite(sl_v) and sl_v > 0.0 and math.isfinite(rk_v) and rk_v > 0.0):
                    continue
                if float(rk_v / tick) < U_GATE2_TICKS:
                    continue
                if rk_v > TRENDK_MAX_RISK_ATR * atr14_t:
                    continue

                trig_str = str(ev.get("trig", ""))
                f_p, m_p = (10, 20) if "(10/20/35)" in trig_str else (5, 10)
                sk_tk = "10_20_35" if f_p == 10 else "5_10_20"

                sim_sb = stre.simulate_tier_routed_exit_causal(
                    stre_by_side[sdv], jv, n - 1, sdv, sl_v, rk_v, cost_info, times_c,
                    base_exit_mode="StepBE_No48", policy="Base", scale_f=f_p, scale_m=m_p,
                )
                sim_w3 = stre.simulate_tier_routed_exit_causal(
                    stre_by_side[sdv], jv, n - 1, sdv, sl_v, rk_v, cost_info, times_c,
                    base_exit_mode="Wait3R_No48", policy="SD2_StallDiv_Ratchet", scale_f=f_p, scale_m=m_p,
                )

                flags = _eval_regime_flags_at_bar(tf_data, tf, wide_parents, jv, sdv)
                tk_pass = _derive_track_b_pass(flags)

                # Check +-2 bar overlap with M0_Evo2_V2_Base on same (sym, tf, side)
                arr_m0 = m0_arr_side[sdv]
                ov_pm2 = False
                if len(arr_m0) > 0:
                    pos = int(np.searchsorted(arr_m0, jv - 2, side="left"))
                    if pos < len(arr_m0) and int(arr_m0[pos]) <= jv + 2:
                        ov_pm2 = True

                rec_tk = {
                    "sym": sym,
                    "tf": tf,
                    "j": jv,
                    "side": sdv,
                    "scale": sk_tk,
                    "f_p": f_p,
                    "m_p": m_p,
                    "rk_atr_ratio": float(rk_v / atr_eff_t),
                    "entry_close_ts": int(times_c[jv]),
                    "year_bucket": "H2_2026" if int(times_open[jv]) >= SPLIT_2026_TS else "H1_2025",
                    "overlap_evo2_pm2": ov_pm2,
                    "tk_pass": tk_pass,
                    "exits": {
                        SB_EK: r227._slim_stre_exit(sim_sb, jv),
                        W3_EK: r227._slim_stre_exit(sim_w3, jv),
                    },
                }
                tf_tk_recs.append(rec_tk)
                tk_records.append(rec_tk)

            # 20-seed matched-gate, matched-risk-ratio, matched-exit random baseline per (sym, tf)
            if tf_tk_recs:
                pools = _build_tk_regime_pools(tf_data, tf, wide_parents, d0, n, atr_eff_pos, tick)
                sim_rand_cache: Dict[Tuple[int, int, int, int, str], float] = {}

                for m_rs in TRACK_B_RS_MODELS:
                    gated_tf = [r for r in tf_tk_recs if r["tk_pass"][m_rs]]
                    if not gated_tf:
                        continue
                    for ek in TK_EXITS:
                        ind_tf_kept = r189._filter_indep_tf_union(gated_tf, ek, (tf,))
                        if not ind_tf_kept:
                            continue
                        seed_sums = np.zeros(N_RAND_SEEDS, dtype=np.float64)
                        actual_sum = sum(float(r["exits"][ek]["net_2t_r"]) for r in ind_tf_kept)
                        used_cnt = 0

                        for sd_val in (1, -1):
                            sub_sd = [r for r in ind_tf_kept if int(r["side"]) == sd_val]
                            if not sub_sd:
                                continue
                            pool_arr = pools[(m_rs, sd_val)]
                            if len(pool_arr) == 0:
                                pool_arr = pools[("TK0_Raw", sd_val)]
                            if len(pool_arr) == 0:
                                continue
                            k_sd = len(sub_sd)
                            used_cnt += k_sd
                            rep = len(pool_arr) < k_sd
                            for s_idx in range(N_RAND_SEEDS):
                                rng = np.random.default_rng(_det_seed(f"{sym}|{tf}|{m_rs}|{ek}|{sd_val}", s_idx))
                                picks = rng.choice(pool_arr, size=k_sd, replace=rep)
                                s_acc = 0.0
                                for r_item, jr_raw in zip(sub_sd, picks):
                                    jr = int(jr_raw)
                                    rk_r = max(U_GATE2_TICKS * tick, float(r_item["rk_atr_ratio"]) * float(atr_eff_pos[jr]))
                                    rk_key = int(round(rk_r / tick))
                                    fp_i, mp_i = int(r_item["f_p"]), int(r_item["m_p"])
                                    ck = (jr, sd_val, rk_key, fp_i, ek)
                                    val_2t = sim_rand_cache.get(ck)
                                    if val_2t is None:
                                        rk_quant = float(rk_key) * tick
                                        sl_r = (float(c[jr]) - rk_quant) if sd_val == 1 else (float(c[jr]) + rk_quant)
                                        if sl_r <= 0.0:
                                            sl_r = max(tick, float(c[jr]) * 0.5)
                                            rk_quant = abs(float(c[jr]) - sl_r)
                                        bm = "StepBE_No48" if ek == SB_EK else "Wait3R_No48"
                                        pol_r = "Base" if ek == SB_EK else "SD2_StallDiv_Ratchet"
                                        sim_r = stre.simulate_tier_routed_exit_causal(
                                            stre_by_side[sd_val], jr, n - 1, sd_val, sl_r, rk_quant, cost_info, times_c,
                                            base_exit_mode=bm, policy=pol_r, scale_f=fp_i, scale_m=mp_i,
                                        )
                                        val_2t = float(sim_r["net_2t_r"])
                                        sim_rand_cache[ck] = val_2t
                                    s_acc += val_2t
                                seed_sums[s_idx] += s_acc

                        if used_cnt > 0:
                            tk_rand_cells[(m_rs, ek, tf)] = {
                                "sym": sym,
                                "tf": tf,
                                "cnt": int(used_cnt),
                                "actual_sum_2t": float(actual_sum),
                                "seed_sums_2t": [float(x) for x in seed_sums],
                            }

    return {
        "sym": sym,
        "max_loaded_close_ts": int(max_loaded_close_ts),
        "design_bars_8tf": int(design_bars_8tf),
        "evo_records": evo_records,
        "tk_records": tk_records,
        "tk_rand_cells": tk_rand_cells,
    }


def _compute_paired_veto_table(
    ref_trades: Sequence[Dict[str, Any]],
    models: Sequence[str],
) -> Dict[str, Any]:
    n_ref = len(ref_trades)
    sorted_vals = sorted((float(t["exits"][ROUTED_EK]["net_2t_r"]) for t in ref_trades), reverse=True)
    top5_cnt = max(1, int(math.ceil(0.05 * n_ref))) if n_ref > 0 else 0
    ref_top5_sum = sum(sorted_vals[:top5_cnt]) if top5_cnt > 0 else 0.0
    indexed = sorted(enumerate(ref_trades), key=lambda x: float(x[1]["exits"][ROUTED_EK]["net_2t_r"]), reverse=True)
    top5_idx = {i for i, _ in indexed[:top5_cnt]}

    out: Dict[str, Any] = {}
    for m in models:
        kept = [t for t in ref_trades if t["veto_pass"][m]]
        vetoed = [t for t in ref_trades if not t["veto_pass"][m]]
        kept_top5 = sum(
            float(t["exits"][ROUTED_EK]["net_2t_r"])
            for i, t in enumerate(ref_trades)
            if i in top5_idx and t["veto_pass"][m]
        )
        top5_pct = (100.0 * kept_top5 / ref_top5_sum) if abs(ref_top5_sum) > 1e-9 else 100.0
        out[m] = {
            "veto_pct": round(100.0 * len(vetoed) / max(n_ref, 1), 2),
            "top5_kept_pct": round(top5_pct, 2),
            "kept": _summarize_trade_list(kept, ek=ROUTED_EK),
            "vetoed": _summarize_trade_list(vetoed, ek=ROUTED_EK),
        }
    return out


def _compute_track_a(evo_records: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    v0_ind = r189._filter_indep_tf_union(evo_records, ROUTED_EK, TFS_8)
    m0_pool = [r for r in evo_records if r["veto_pass"]["M0_Evo2_V2_Base"]]
    m0_ind = r189._filter_indep_tf_union(m0_pool, ROUTED_EK, TFS_8)
    m0_gold = [r for r in m0_ind if _is_gold_rec(r)]
    m0_tb = [r for r in m0_ind if not _is_gold_rec(r)]

    step3a = {
        "v0_to_m0_ref": _compute_paired_veto_table(v0_ind, ("V0_Evo2_V1_Ref", "M0_Evo2_V2_Base")),
        "marginal_vs_m0_all": _compute_paired_veto_table(m0_ind, TRACK_A_MODELS[1:]),
        "marginal_vs_m0_gold": _compute_paired_veto_table(m0_gold, TRACK_A_MODELS[1:]),
        "marginal_vs_m0_tier_b": _compute_paired_veto_table(m0_tb, TRACK_A_MODELS[1:]),
    }

    out_ind: Dict[str, Any] = {}
    out_sh: Dict[str, Any] = {}
    out_gold: Dict[str, Any] = {}
    out_sb_sh: Dict[str, Any] = {}
    out_sb_in: Dict[str, Any] = {}
    per_tf_ind: Dict[str, Dict[str, Any]] = {m: {} for m in TRACK_A_MODELS}

    for m in TRACK_A_MODELS:
        gated = [r for r in evo_records if r["veto_pass"][m]]
        ind_list = r189._filter_indep_tf_union(gated, ROUTED_EK, TFS_8)
        out_ind[m] = _summarize_trade_list(ind_list, ek=ROUTED_EK)
        out_sh[m] = _summarize_trade_list(r189._k1_filter_shared_cross_tf(gated, ROUTED_EK), ek=ROUTED_EK)

        for tf in TFS_8:
            tf_sub = [r for r in ind_list if r["tf"] == tf]
            per_tf_ind[m][tf] = _summarize_trade_list(tf_sub, ek=ROUTED_EK)

        gold_pool = [r for r in gated if _is_gold_rec(r)]
        tb_pool = [r for r in gated if not _is_gold_rec(r)]
        sh_gold = r189._k1_filter_shared_cross_tf(gold_pool, ROUTED_EK)
        sh_tb = r189._k1_filter_shared_cross_tf(tb_pool, ROUTED_EK)
        ind_gold = r189._filter_indep_tf_union(gold_pool, ROUTED_EK, TFS_8)
        ind_tb = r189._filter_indep_tf_union(tb_pool, ROUTED_EK, TFS_8)

        out_gold[m] = r227._simulate_account_portfolio(
            [("Gold", sh_gold, ROUTED_EK, 1.0, 0)],
            cap_freebe=PORTFOLIO_CAP_FREEBE,
        )
        out_sb_sh[m] = r227._simulate_account_portfolio(
            [("Gold", sh_gold, ROUTED_EK, 1.0, 0), ("TierB", sh_tb, ROUTED_EK, 0.5, 1)],
            cap_freebe=PORTFOLIO_CAP_FREEBE,
        )
        out_sb_in[m] = r227._simulate_account_portfolio(
            [("Gold", ind_gold, ROUTED_EK, 1.0, 0), ("TierB", ind_tb, ROUTED_EK, 0.5, 1)],
            cap_freebe=PORTFOLIO_CAP_FREEBE,
        )

    v0_ind_s = float(out_ind["V0_Evo2_V1_Ref"]["sum_2t_r"])
    m0_ind_s = float(out_ind["M0_Evo2_V2_Base"]["sum_2t_r"])
    v0_sh_s = float(out_sh["V0_Evo2_V1_Ref"]["sum_2t_r"])
    m0_sh_s = float(out_sh["M0_Evo2_V2_Base"]["sum_2t_r"])
    for m in TRACK_A_MODELS:
        out_ind[m]["delta_vs_v0_2t_r"] = round(float(out_ind[m]["sum_2t_r"]) - v0_ind_s, 2)
        out_ind[m]["delta_vs_m0_2t_r"] = round(float(out_ind[m]["sum_2t_r"]) - m0_ind_s, 2)
        out_sh[m]["delta_vs_v0_2t_r"] = round(float(out_sh[m]["sum_2t_r"]) - v0_sh_s, 2)
        out_sh[m]["delta_vs_m0_2t_r"] = round(float(out_sh[m]["sum_2t_r"]) - m0_sh_s, 2)

    for grp in (out_gold, out_sb_sh, out_sb_in):
        b_v0 = float(grp["V0_Evo2_V1_Ref"]["net_2t_r"])
        b_m0 = float(grp["M0_Evo2_V2_Base"]["net_2t_r"])
        b_m0_h1 = float(grp["M0_Evo2_V2_Base"]["h1_2t_r"])
        b_m0_h2 = float(grp["M0_Evo2_V2_Base"]["h2_2t_r"])
        for m in TRACK_A_MODELS:
            grp[m]["delta_vs_v0_2t_r"] = round(float(grp[m]["net_2t_r"]) - b_v0, 2)
            grp[m]["delta_vs_m0_2t_r"] = round(float(grp[m]["net_2t_r"]) - b_m0, 2)
            grp[m]["delta_h1_vs_m0_2t_r"] = round(float(grp[m]["h1_2t_r"]) - b_m0_h1, 2)
            grp[m]["delta_h2_vs_m0_2t_r"] = round(float(grp[m]["h2_2t_r"]) - b_m0_h2, 2)

    return {
        "step3a": step3a,
        "step3b": {
            "indep_tf": out_ind,
            "shared_k1": out_sh,
            "gold_cap8": out_gold,
            "split_book_shk1_cap8": out_sb_sh,
            "split_book_indep_cap8": out_sb_in,
            "per_tf_indep": per_tf_ind,
        },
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
    pos_cells = 0
    for c in cells:
        arr = np.array(c["seed_sums_2t"], dtype=np.float64)
        seed_sums += arr
        if float(c["actual_sum_2t"]) > float(np.mean(arr)):
            pos_cells += 1

    mean_sum = float(np.mean(seed_sums))
    act_avg = tot_act / max(tot_cnt, 1)
    rand_avg = mean_sum / max(tot_cnt, 1)
    beats = int(np.sum(tot_act > seed_sums))
    return {
        "rand_n": int(tot_cnt),
        "rand_avg_2t_r": round(rand_avg, 4),
        "rand_sum_2t_r": round(mean_sum, 2),
        "delta_rand_avg_2t_r": round(act_avg - rand_avg, 4),
        "delta_rand_sum_2t_r": round(tot_act - mean_sum, 2),
        "beat_seeds": int(beats),
        "active_sym_tf_cells": int(len(cells)),
        "pos_delta_sym_tf_cells": int(pos_cells),
    }


def _compute_track_b(
    tk_records: Sequence[Dict[str, Any]],
    all_rand_cells: Sequence[Dict[str, Any]],
    evo_records: Sequence[Dict[str, Any]],
) -> Dict[str, Any]:
    scopes: Dict[str, Tuple[str, ...]] = {
        "All_15m_1d": TFS_TRENDK,
        "Swing_60m_1d": TFS_SWING,
    }
    out_scopes: Dict[str, Any] = {}

    for sc_name, sc_tfs in scopes.items():
        tf_set = set(sc_tfs)
        sub_tk = [r for r in tk_records if r["tf"] in tf_set]
        by_ek: Dict[str, Any] = {}
        for ek in TK_EXITS:
            ind_map: Dict[str, Any] = {}
            sh_map: Dict[str, Any] = {}
            cap8_map: Dict[str, Any] = {}
            overlap_map: Dict[str, Any] = {}
            rs_map: Dict[str, Any] = {}

            for m in TRACK_B_MODELS:
                gated = [r for r in sub_tk if r["tk_pass"][m]]
                ind_kept = r189._filter_indep_tf_union(gated, ek, sc_tfs)
                sh_kept = r189._k1_filter_shared_cross_tf(gated, ek)

                ind_map[m] = _summarize_trade_list(ind_kept, ek=ek)
                sh_map[m] = _summarize_trade_list(sh_kept, ek=ek)
                cap8_map[m] = r227._simulate_account_portfolio(
                    [("TrendK", sh_kept, ek, 1.0, 0)],
                    cap_freebe=PORTFOLIO_CAP_FREEBE,
                )

                non_ov = [r for r in ind_kept if not bool(r["overlap_evo2_pm2"])]
                ov_cnt = len(ind_kept) - len(non_ov)
                non_ov_m = _summarize_trade_list(non_ov, ek=ek)
                overlap_map[m] = {
                    "overlap_pm2_n": int(ov_cnt),
                    "overlap_pm2_pct": round(100.0 * ov_cnt / max(len(ind_kept), 1), 2),
                    "non_evo2_n": int(non_ov_m["n"]),
                    "non_evo2_avg_2t_r": float(non_ov_m["avg_2t_r"]),
                    "non_evo2_sum_2t_r": float(non_ov_m["sum_2t_r"]),
                }
                if m in TRACK_B_RS_MODELS:
                    rs_map[m] = _aggregate_random_baseline(all_rand_cells, m, ek, sc_tfs)

            by_ek[ek] = {
                "indep_tf": ind_map,
                "shared_k1": sh_map,
                "standalone_cap8": cap8_map,
                "overlap_vs_evo2": overlap_map,
                "random_20seed": rs_map,
            }
        out_scopes[sc_name] = by_ek

    # Per-TF breakdown across 15m..1d for StepBE_No48 and Wait3R_SD2
    per_tf: Dict[str, Dict[str, Dict[str, Any]]] = {ek: {m: {} for m in TRACK_B_MODELS} for ek in TK_EXITS}
    per_tf_rs: Dict[str, Dict[str, Dict[str, Any]]] = {ek: {m: {} for m in TRACK_B_RS_MODELS} for ek in TK_EXITS}
    for ek in TK_EXITS:
        for m in TRACK_B_MODELS:
            gated = [r for r in tk_records if r["tk_pass"][m]]
            ind_all = r189._filter_indep_tf_union(gated, ek, TFS_TRENDK)
            for tf in TFS_TRENDK:
                sub_tf = [r for r in ind_all if r["tf"] == tf]
                per_tf[ek][m][tf] = _summarize_trade_list(sub_tf, ek=ek)
                if m in TRACK_B_RS_MODELS:
                    per_tf_rs[ek][m][tf] = _aggregate_random_baseline(all_rand_cells, m, ek, (tf,))

    # D-72 Account-level independent sub-book diagnostic (M0_Evo2_V2_Base + 0.5R TrendK separate K=1 book)
    m0_gated = [r for r in evo_records if r["veto_pass"]["M0_Evo2_V2_Base"]]
    sh_gold_m0 = r189._k1_filter_shared_cross_tf([r for r in m0_gated if _is_gold_rec(r)], ROUTED_EK)
    sh_tb_m0 = r189._k1_filter_shared_cross_tf([r for r in m0_gated if not _is_gold_rec(r)], ROUTED_EK)
    m0_base_cap8 = r227._simulate_account_portfolio(
        [("Gold", sh_gold_m0, ROUTED_EK, 1.0, 0), ("TierB", sh_tb_m0, ROUTED_EK, 0.5, 1)],
        cap_freebe=PORTFOLIO_CAP_FREEBE,
    )
    combo_diag: Dict[str, Any] = {}
    for sc_name, sc_tfs in scopes.items():
        tf_set = set(sc_tfs)
        for ek in TK_EXITS:
            for m in ("TK2_SameL2_NoF2", "TK3_DualOrbit_NoF2", "TK4_DualOrbit_CleanAll"):
                sh_tk = r189._k1_filter_shared_cross_tf(
                    [r for r in tk_records if (r["tf"] in tf_set and r["tk_pass"][m])],
                    ek,
                )
                c_port = r227._simulate_account_portfolio(
                    [
                        ("Gold", sh_gold_m0, ROUTED_EK, 1.0, 0),
                        ("TierB", sh_tb_m0, ROUTED_EK, 0.5, 1),
                        ("TrendK_SubBook", sh_tk, ek, 0.5, 2),
                    ],
                    cap_freebe=PORTFOLIO_CAP_FREEBE,
                )
                c_port["delta_vs_m0_2t_r"] = round(float(c_port["net_2t_r"]) - float(m0_base_cap8["net_2t_r"]), 2)
                combo_diag[f"{sc_name}__{ek}__{m}"] = c_port

    return {
        "scopes": out_scopes,
        "per_tf_indep": per_tf,
        "per_tf_random": per_tf_rs,
        "d72_separate_subbook_combo_cap8": combo_diag,
    }


def _evaluate_verdicts(results: Dict[str, Any]) -> Dict[str, Any]:
    ta_s3a = results["track_a"]["step3a"]["marginal_vs_m0_all"]
    ta_sb = results["track_a"]["step3b"]["split_book_shk1_cap8"]
    m0_dd = float(ta_sb["M0_Evo2_V2_Base"]["max_dd_2t_pct"])

    ha_pass_models: List[str] = []
    ha_details: Dict[str, Any] = {}
    for m in TRACK_A_MODELS[2:]:
        veto_m = ta_s3a[m]["vetoed"]
        top5_pct = float(ta_s3a[m]["top5_kept_pct"])
        sb_m = ta_sb[m]
        c_3a = (int(veto_m["n"]) > 0) and (float(veto_m["avg_2t_r"]) <= 0.0) and (top5_pct >= 95.0)
        c_3b = (
            (float(sb_m["delta_vs_m0_2t_r"]) >= 10.0)
            and (float(sb_m["max_dd_2t_pct"]) <= m0_dd + 1e-9)
            and (float(sb_m["delta_h1_vs_m0_2t_r"]) >= 0.0)
            and (float(sb_m["delta_h2_vs_m0_2t_r"]) >= 0.0)
        )
        ok_m = bool(c_3a and c_3b)
        if ok_m:
            ha_pass_models.append(m)
        ha_details[m] = {
            "step3a_pass": bool(c_3a),
            "step3b_pass": bool(c_3b),
            "overall_pass": ok_m,
        }

    tb_scopes = results["track_b"]["scopes"]
    hb_pass_configs: List[str] = []
    hb_details: Dict[str, Any] = {}
    for sc_name in ("All_15m_1d", "Swing_60m_1d"):
        for ek in TK_EXITS:
            blk = tb_scopes[sc_name][ek]
            for m in ("TK2_SameL2_NoF2", "TK3_DualOrbit_NoF2", "TK4_DualOrbit_CleanAll"):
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
                c_rand = (
                    float(rs_m["delta_rand_avg_2t_r"]) >= 0.05
                    and int(rs_m["beat_seeds"]) >= 16
                )
                ok_b = bool(c_prof and c_rand)
                key_b = f"{sc_name}|{ek}|{m}"
                if ok_b:
                    hb_pass_configs.append(key_b)
                hb_details[key_b] = {
                    "profit_stability_pass": bool(c_prof),
                    "random_20seed_pass": bool(c_rand),
                    "overall_pass": ok_b,
                }

    return {
        "H_A_Evo2_Gate3": "PASS" if ha_pass_models else "FAIL",
        "H_A_pass_models": ha_pass_models,
        "H_A_details": ha_details,
        "H_B_TrendK_SubStrategy": "PASS" if hb_pass_configs else "FAIL",
        "H_B_pass_configs": hb_pass_configs,
        "H_B_details": hb_details,
    }


def _render_report(res: Dict[str, Any]) -> str:
    p0 = res["p0_checks"]
    v = res["verdicts"]
    ta = res["track_a"]
    tb = res["track_b"]
    s3a_all = ta["step3a"]["marginal_vs_m0_all"]
    s3a_g = ta["step3a"]["marginal_vs_m0_gold"]
    s3a_b = ta["step3a"]["marginal_vs_m0_tier_b"]
    v0_m0 = ta["step3a"]["v0_to_m0_ref"]["M0_Evo2_V2_Base"]
    sb_sh = ta["step3b"]["split_book_shk1_cap8"]
    sb_in = ta["step3b"]["split_book_indep_cap8"]
    g_cap = ta["step3b"]["gold_cap8"]
    ind_a = ta["step3b"]["indep_tf"]
    sh_a = ta["step3b"]["shared_k1"]
    ptf_a = ta["step3b"]["per_tf_indep"]

    lines: List[str] = []
    lines.append(f"# Run {res['run_id']} Report: Frozen `Evo2 v2` × `v4 F2` Gate 3 Sandbox & `15m..1d` `TrendK` Orbit Sub-Strategy (`Design_2025_2026 ONLY`)")
    lines.append("")
    lines.append("## 1. ExecutiveVerdicts & P0 Integrity")
    lines.append(f"- **Data Window**: `{res['design_start']} .. {res['data_cutoff']}` (`15` Tianqin index contracts, `total_bars_8tf = {res['total_bars_8tf']}`, `Val_Look = {res['val_look']}`, `MT4_Look = {res['mt4_look']}`, runtime `{res['elapsed_sec']}s`).")
    lines.append(f"- **Pre-Registered Verdicts**: **`H_A_Evo2_Gate3 = {v['H_A_Evo2_Gate3']}`** (`pass_models = {v['H_A_pass_models']}`) · **`H_B_TrendK_SubStrategy = {v['H_B_TrendK_SubStrategy']}`** (`pass_configs = {v['H_B_pass_configs']}`).")
    lines.append(f"- **P0 & Frozen SHA12**: `p0_all_pass = {p0['p0_all_pass']}`, `core_v1 = {p0['core_v1_tests_ran']}`, `two_bar_k = {p0['tbk_tests_ran']}`, `ts_v2_v3_v4 = {p0['ts_v2_v3_v4_tests_ran']}`, `causal_truncation_diff = {p0['causal_truncation_diff']}`, `big_ma_modules_loaded = {p0['big_ma_modules_loaded']}`.")
    for k_sha, v_sha in p0["sha12"].items():
        lines.append(f"  - `{k_sha}`: `{v_sha}`")
    lines.append(f"- **Exact `0.00R` Baseline Reconciliation**: `V0_Evo2_V1_Ref` `SplitBook_ShK1_Cap8 = {sb_sh['V0_Evo2_V1_Ref']['net_2t_r']}R` (`SplitBook_Indep_Cap8 = {sb_in['V0_Evo2_V1_Ref']['net_2t_r']}R`, `Gold_Cap8 = {g_cap['V0_Evo2_V1_Ref']['net_2t_r']}R`, `IndepTF = {ind_a['V0_Evo2_V1_Ref']['sum_2t_r']}R`); `M0_Evo2_V2_Base` `SplitBook_ShK1_Cap8 = {sb_sh['M0_Evo2_V2_Base']['net_2t_r']}R` (`Gold_Cap8 = {g_cap['M0_Evo2_V2_Base']['net_2t_r']}R`, `IndepTF = {ind_a['M0_Evo2_V2_Base']['sum_2t_r']}R`, `V0->M0` vetoed `{v0_m0['vetoed']['n']}t`, `{v0_m0['vetoed']['sum_2t_r']}R`, WR `{v0_m0['vetoed']['wr_2t_pct']}%`).")
    lines.append("")

    lines.append("## 2. Track A — `Evo2 v2` × `v4 F2_MA20_NoSuppress_Hollow` & `v3 S4` (`5m..1d`, `D-78` Gate 3)")
    lines.append(f"### 2.1 Step 3A: Marginal Trade Veto Audit on `M0_Evo2_V2_Base` `IndepTF` (`{s3a_all['M0_Evo2_V2_Base']['kept']['n']}t` Fixed Entry & Exit)")
    lines.append("| Model | Kept N | Veto N (`%`) | Top5% Kept | Veto WR% | Veto Avg `2t` | Veto Sum `2t` (`D57`) | Veto `H1 / H2` (`2t`) | Gold Veto (`N / Avg2t / Sum2t`) | Tier_B Veto (`N / Avg2t / Sum2t`) |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
    for m in TRACK_A_MODELS[1:]:
        row = s3a_all[m]
        km, vm = row["kept"], row["vetoed"]
        vg = s3a_g[m]["vetoed"]
        vb = s3a_b[m]["vetoed"]
        lines.append(
            f"| `{m}` | {km['n']} | {vm['n']} (`{row['veto_pct']}%`) | `{row['top5_kept_pct']}%` | "
            f"`{vm['wr_2t_pct']}%` | `{vm['avg_2t_r']}R` | `{vm['sum_2t_r']}R` (`{vm['sum_d57_r']}R`) | "
            f"`{vm['h1_2t_r']}R / {vm['h2_2t_r']}R` | "
            f"`{vg['n']} / {vg['avg_2t_r']}R / {vg['sum_2t_r']}R` | "
            f"`{vb['n']} / {vb['avg_2t_r']}R / {vb['sum_2t_r']}R` |"
        )
    lines.append("")

    lines.append(f"### 2.2 Step 3B: Streaming `IndepTF`, `SharedK1`, & `{res['initial_capital_rmb']} RMB` `SplitBook_ShK1_Cap8` (`1R = {res['one_r_rmb']} RMB`)")
    lines.append("| Model | `IndepTF` `2t` (`ΔM0`) | `SharedK1` `2t` (`ΔM0`) | `Gold_Cap8` `2t` | `SplitBook_ShK1_Cap8` N | `SplitBook_ShK1` `2t` (`D57`) | `ΔM0` `2t` | `H1 / H2` (`2t`) | `MaxDD_2t%` (`Eq15%`) | `SplitBook_Indep_Cap8` `2t` |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
    for m in TRACK_A_MODELS:
        im = ind_a[m]
        sm = sh_a[m]
        gm = g_cap[m]
        sbm = sb_sh[m]
        sbi = sb_in[m]
        lines.append(
            f"| `{m}` | `{im['sum_2t_r']}R` (`{im['delta_vs_m0_2t_r']}R`) | `{sm['sum_2t_r']}R` (`{sm['delta_vs_m0_2t_r']}R`) | "
            f"`{gm['net_2t_r']}R` | {sbm['n']} | **`{sbm['net_2t_r']}R`** (`{sbm['net_d57_r']}R`) | "
            f"`{sbm['delta_vs_m0_2t_r']}R` | `{sbm['h1_2t_r']}R / {sbm['h2_2t_r']}R` | "
            f"`{sbm['max_dd_2t_pct']}%` (`{sbm['eq15_2t_pct']}%`) | `{sbi['net_2t_r']}R` |"
        )
    lines.append("")

    lines.append("### 2.3 Track A Per-Timeframe `IndepTF` Breakdown (`2t` Sum R / N)")
    lines.append("| TF | `M0_Evo2_V2_Base` | `M3_V2_Full_V4F2` | `M4_V2_Run240_V3S4` | `M5_V2_Synergy_F2_V3S4` | `M6_Ctrl_PureF1_L4Ban` |")
    lines.append("|---|---:|---:|---:|---:|---:|")
    for tf in TFS_8:
        c0 = ptf_a["M0_Evo2_V2_Base"][tf]
        c3 = ptf_a["M3_V2_Full_V4F2"][tf]
        c4 = ptf_a["M4_V2_Run240_V3S4"][tf]
        c5 = ptf_a["M5_V2_Synergy_F2_V3S4"][tf]
        c6 = ptf_a["M6_Ctrl_PureF1_L4Ban"][tf]
        lines.append(
            f"| `{tf}` | `{c0['sum_2t_r']}R` ({c0['n']}) | `{c3['sum_2t_r']}R` ({c3['n']}) | "
            f"`{c4['sum_2t_r']}R` ({c4['n']}) | `{c5['sum_2t_r']}R` ({c5['n']}) | `{c6['sum_2t_r']}R` ({c6['n']}) |"
        )
    lines.append("")

    lines.append("## 3. Track B — `15m..1d` `TrendK` Orbit-Purified Independent Sub-Strategy (`D-72` Separate Ledger)")
    for sc_name in ("All_15m_1d", "Swing_60m_1d"):
        for ek in TK_EXITS:
            blk = tb["scopes"][sc_name][ek]
            lines.append(f"### 3.{1 if sc_name == 'All_15m_1d' else 2} Scope `{sc_name}` · Exit `{ek}`")
            lines.append("| Model | `IndepTF` N (`WR%`) | `Indep` Avg `2t` | `Indep` Sum `2t` (`D57`) | `Indep` `H1 / H2` | `Cap8` N | `Cap8` Net `2t` (`D57`) | `Cap8` `PF / MaxDD%` | Non-Evo2 `±2b` (`N / Sum2t`) | `ΔRS_2t` (`Beat/20`, `PosCells`) |")
            lines.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
            for m in TRACK_B_MODELS:
                im = blk["indep_tf"][m]
                cm = blk["standalone_cap8"][m]
                ov = blk["overlap_vs_evo2"][m]
                if m in blk["random_20seed"]:
                    rm = blk["random_20seed"][m]
                    rs_cell = f"`{rm['delta_rand_avg_2t_r']}R` (`{rm['beat_seeds']}/20`, `{rm['pos_delta_sym_tf_cells']}/{rm['active_sym_tf_cells']}`)"
                else:
                    rs_cell = "—"
                lines.append(
                    f"| `{m}` | {im['n']} (`{im['wr_2t_pct']}%`) | `{im['avg_2t_r']}R` | `{im['sum_2t_r']}R` (`{im['sum_d57_r']}R`) | "
                    f"`{im['h1_2t_r']}R / {im['h2_2t_r']}R` | {cm['n']} | **`{cm['net_2t_r']}R`** (`{cm['net_d57_r']}R`) | "
                    f"`{cm['pf_2t']} / {cm['max_dd_2t_pct']}%` | `{ov['non_evo2_n']} / {ov['non_evo2_sum_2t_r']}R` (`{ov['overlap_pm2_pct']}%` ov) | {rs_cell} |"
                )
            lines.append("")

    lines.append("### 3.3 Track B Per-Timeframe `IndepTF` & Matched-Random `ΔRS_2t` Breakdown (`15m..1d`)")
    lines.append("| Exit | TF | `TK0_Raw` (`N / Avg2t / Sum2t`) | `TK2_SameL2_NoF2` (`N / Avg2t / Sum2t / ΔRS`) | `TK3_DualOrbit_NoF2` (`N / Avg2t / Sum2t / ΔRS`) | `TK4_DualOrbit_CleanAll` (`N / Avg2t / Sum2t / ΔRS`) |")
    lines.append("|---|---|---|---|---|---|")
    for ek in TK_EXITS:
        for tf in TFS_TRENDK:
            t0 = tb["per_tf_indep"][ek]["TK0_Raw"][tf]
            t2 = tb["per_tf_indep"][ek]["TK2_SameL2_NoF2"][tf]
            r2 = tb["per_tf_random"][ek]["TK2_SameL2_NoF2"][tf]
            t3 = tb["per_tf_indep"][ek]["TK3_DualOrbit_NoF2"][tf]
            r3 = tb["per_tf_random"][ek]["TK3_DualOrbit_NoF2"][tf]
            t4 = tb["per_tf_indep"][ek]["TK4_DualOrbit_CleanAll"][tf]
            r4 = tb["per_tf_random"][ek]["TK4_DualOrbit_CleanAll"][tf]
            lines.append(
                f"| `{ek}` | `{tf}` | `{t0['n']} / {t0['avg_2t_r']}R / {t0['sum_2t_r']}R` | "
                f"`{t2['n']} / {t2['avg_2t_r']}R / {t2['sum_2t_r']}R / {r2['delta_rand_avg_2t_r']}R` | "
                f"`{t3['n']} / {t3['avg_2t_r']}R / {t3['sum_2t_r']}R / {r3['delta_rand_avg_2t_r']}R` | "
                f"`{t4['n']} / {t4['avg_2t_r']}R / {t4['sum_2t_r']}R / {r4['delta_rand_avg_2t_r']}R` |"
            )
    lines.append("")

    lines.append("### 3.4 `D-72` Account-Level Separate Sub-Book Diagnostic (`M0_Evo2_V2_Base` + `0.5R` `TrendK` Separate `K=1` Book, `Cap_FreeBE=8`)")
    lines.append("| Combo Key | Total Accepted N | Rejected N | Net `2t` (`D57`) | `ΔM0` `2t` | `H1 / H2` (`2t`) | `MaxDD_2t%` | `Eq15_2t%` |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|")
    for k_c, cm in tb["d72_separate_subbook_combo_cap8"].items():
        lines.append(
            f"| `{k_c}` | {cm['n']} | {cm['rejected_n']} | `{cm['net_2t_r']}R` (`{cm['net_d57_r']}R`) | "
            f"`{cm['delta_vs_m0_2t_r']}R` | `{cm['h1_2t_r']}R / {cm['h2_2t_r']}R` | `{cm['max_dd_2t_pct']}%` | `{cm['eq15_2t_pct']}%` |"
        )
    lines.append("")
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--smoke", action="store_true", help="Run P0 checks & single-symbol smoke test only.")
    args = parser.parse_args()

    t0 = time.time()
    p0 = run_p0_checks()
    cost_table = r172.r147.r123.load_full_cost_table()

    if args.smoke:
        ts_w = time.time()
        w_out = _process_symbol_worker(("KQ.i@CFFEX.IM", cost_table))
        print(
            f"SMOKE OK | p0={p0['p0_all_pass']} | evo_recs={len(w_out['evo_records'])} | "
            f"tk_recs={len(w_out['tk_records'])} | tk_rand_cells={len(w_out['tk_rand_cells'])} | "
            f"max_ts={w_out['max_loaded_close_ts']} <= {CUTOFF_TS} in {time.time() - ts_w:.2f}s"
        )
        return

    n_workers = min(8, os.cpu_count() or 4)
    with mp.get_context("spawn").Pool(processes=n_workers) as pool:
        sym_outputs = pool.map(_process_symbol_worker, [(sym, cost_table) for sym in UNIVERSE_15])

    evo_records: List[Dict[str, Any]] = []
    tk_records: List[Dict[str, Any]] = []
    all_rand_cells: List[Dict[str, Any]] = []
    total_bars_8tf = 0
    max_loaded_ts = 0

    for out in sym_outputs:
        total_bars_8tf += int(out["design_bars_8tf"])
        max_loaded_ts = max(max_loaded_ts, int(out["max_loaded_close_ts"]))
        evo_records.extend(out["evo_records"])
        tk_records.extend(out["tk_records"])
        for (m_rs, ek, tf), cell in out["tk_rand_cells"].items():
            c_item = dict(cell)
            c_item["model"] = m_rs
            c_item["ek"] = ek
            all_rand_cells.append(c_item)

    assert max_loaded_ts <= CUTOFF_TS, f"Cutoff violation: {max_loaded_ts} > {CUTOFF_TS}"

    track_a = _compute_track_a(evo_records)
    track_b = _compute_track_b(tk_records, all_rand_cells, evo_records)

    # Exact 0.00R baseline reconciliation assertions vs Run 236 / Run 237
    sb_sh = track_a["step3b"]["split_book_shk1_cap8"]
    sb_in = track_a["step3b"]["split_book_indep_cap8"]
    g_cap = track_a["step3b"]["gold_cap8"]
    ind_a = track_a["step3b"]["indep_tf"]

    assert abs(float(sb_sh["V0_Evo2_V1_Ref"]["net_2t_r"]) - 328.18) < 1e-6, f"V0 SplitBook_ShK1 mismatch: {sb_sh['V0_Evo2_V1_Ref']}"
    assert abs(float(sb_in["V0_Evo2_V1_Ref"]["net_2t_r"]) - 401.32) < 1e-6, f"V0 SplitBook_Indep mismatch: {sb_in['V0_Evo2_V1_Ref']}"
    assert abs(float(g_cap["V0_Evo2_V1_Ref"]["net_2t_r"]) - 263.53) < 1e-6, f"V0 Gold_Cap8 mismatch: {g_cap['V0_Evo2_V1_Ref']}"
    assert abs(float(ind_a["V0_Evo2_V1_Ref"]["sum_2t_r"]) - 702.89) < 1e-6, f"V0 IndepTF mismatch: {ind_a['V0_Evo2_V1_Ref']}"

    assert abs(float(sb_sh["M0_Evo2_V2_Base"]["net_2t_r"]) - 361.34) < 1e-6, f"M0 SplitBook_ShK1 mismatch: {sb_sh['M0_Evo2_V2_Base']}"
    assert abs(float(g_cap["M0_Evo2_V2_Base"]["net_2t_r"]) - 280.37) < 1e-6, f"M0 Gold_Cap8 mismatch: {g_cap['M0_Evo2_V2_Base']}"
    assert abs(float(ind_a["M0_Evo2_V2_Base"]["sum_2t_r"]) - 708.97) < 1e-6, f"M0 IndepTF mismatch: {ind_a['M0_Evo2_V2_Base']}"

    elapsed_sec = round(time.time() - t0, 2)
    results: Dict[str, Any] = {
        "run_id": RUN_ID,
        "design_start": DESIGN_START,
        "data_cutoff": DATA_CUTOFF,
        "val_look": 0,
        "mt4_look": 0,
        "max_loaded_close_ts": int(max_loaded_ts),
        "elapsed_sec": elapsed_sec,
        "initial_capital_rmb": 1000000,
        "one_r_rmb": 5000,
        "n_rand_seeds": N_RAND_SEEDS,
        "cap_freebe": PORTFOLIO_CAP_FREEBE,
        "total_bars_8tf": int(total_bars_8tf),
        "total_evo_records": int(len(evo_records)),
        "total_tk_records": int(len(tk_records)),
        "p0_checks": p0,
        "core_manifest": build_core_manifest(),
        "track_a": track_a,
        "track_b": track_b,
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
        "samples": [
            "SSE.000852_60m_2026-11-18_0930_2026-11-26_1400 (post-cutoff motivational reference dissected in Run 241 Gate 1; zero post-cutoff bars loaded in Run 242)",
            "SSE.000852_30m_2026-11-23_1000_2026-11-25_1430 (MA20 non-suppression hollow drop -> v4 F2)",
            "SSE.000852_120m_2026-11-16_0930_2026-11-25_0930 (MA5 single-spoon -> v4 F1 falsification control M6)",
        ],
        "judgments": [],
        "verdicts": results["verdicts"],
        "formula_entry": (
            "Track A: scurve_evolved_v2 (9ce5cabe2cfb) + scurve_tier_routed_exit/v1 (08d62ae63ccb) "
            "+ two_bar_k (9b218bded52a) + turtle_soup_state/v4 (86caa662e286) + turtle_soup_state/v3 (437b5c863449); "
            "Track B: kline_primitives/trend_k + turtle_soup_state/v4"
        ),
        "review_queues": [],
    }
    (RUN_DIR / "samples_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Run {RUN_ID} complete in {elapsed_sec}s | verdicts={results['verdicts']} | report_num_verify={ok_num}")


if __name__ == "__main__":
    main()
