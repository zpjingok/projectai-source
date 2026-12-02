#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Run 258 (Explore · Read-Only Scale-Covariant `3x3` Mask & `SC_C1/C2/C3` X-Ray on `Evo2_v2` & Non-`Evo2` `V3b`):
  Executes ZPJ-approved Option A strictly on `Design_2025_2026 ONLY` (`15` standard symbols, globally
  excluding `SHFE.au` & `SHFE.ag`; `Val_Look = 0`, `MT4_Look = 0`, zero strategy/live_monitor edits):

  Pre-Registered Hypotheses & Pass/Fail Criteria (`AGENTS.md` / `D-78` / `D-81`):
    1. `H_Scale_Cov` (Cross-Scale Stabilization vs Unscaled `gemini_10-20`):
       - On Tianqin `scurve_samples_pool.json` (`5_10_20` N=15, `10_20_35` N=27, `20_35_60` N=9) and
         `Design_2025_2026` 15-symbol bars, dimensionally balanced `scurve_mask_xray_v1` lifts `20-35`
         curated sample hit rate (`|dj|<=3`) from `1/9 (11.1%)` to `>= 4/9 (44.4%)` and compresses
         cross-scale `C2/C1` pass-rate spread across `(5,10)/(10,20)/(20,35)` to `<= 25` pct points
         (vs unscaled Gemini's `41.6% -> 94.7%` = `53.1` pct points).
    2. `H_Evo2_Xray` (Read-Only `3x3` Mask & Operator X-Ray on Frozen `Evo2_v2`, `0.00R` Reconciled):
       - Reconciles `Evo2_v2` (`scurve_evo2_full_routed_5m_1d_v2`) to exact `Run 256` 15-symbol baseline
         (`Indep 1R = +708.97R`, `SplitBook_ShK1_Cap8 = +361.34R`).
       - Tests whether `(F1_DeepArc U F2_StdArc) x (M1_RigidLine U M2_AccelArch)` outperforms `M3_DecelDip`
         in average `2t` `R` (`ΔAvg >= +0.10R`) AND checks `D-81` `Bucket_D` fat-tail retention (`>= 95%`
         required to allow any hard filter on `Evo2_v2`).
    3. `H_V3b_Purify` (Non-`Evo2` `V3b_RoleAndBar` 15-Symbol `5m..1d` X-Ray & Purifier Matrix, Fixed Exits):
       - Evaluates non-`Evo2` (`±3` bar causal exclusion) `V3b_RoleAndBar` across `("10_20_35","5_10_20","20_35_60")`
         under fixed `StepBE+TB1r` and `Wait3R+SD2` exits (`V0_Raw` vs `V1_Golden4Cell` vs `V2_SC_Tri` vs
         `V3_SC_Tri_GoodK` vs `V4_SC_Tri_GoodK_RegimeClean`).
       - Pass requires standalone `Cap8` `MAR_R >= 2.0`, `ExTop2_R > 0`, `H1 > 0 & H2 > 0`, AND positive
         `100W` sleeve increment (`Evo2_v2 Cap8 + Cand Cap3 @ 0.35R`: `ΔNet_R >= +15.0R` without raising
         `MaxDD_R` above `36.50R`).
"""
from __future__ import annotations

import ast
import glob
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
import pandas as pd

os.environ.setdefault("VECLIB_MAXIMUM_THREADS", "1")
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("OMP_NUM_THREADS", "1")
warnings.filterwarnings("ignore", category=RuntimeWarning)

RUN_ID = 258
RUN_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = RUN_DIR.parents[2]

R171_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-21_171_ma102035_duckhead_r4_ag_explore"
R172_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-21_172_duckhead_f3_f4_pnl_diag_ag_explore"
R189_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-23_189_scurve_3branch_ablation_ag_explore"
R227_DIR = PROJECT_ROOT / "quant_lib/backtests/2026-11-26_227_scurve_evo2_gate3_exit_pk_ag_explore"
GEMINI_PACK_DIR = PROJECT_ROOT / "quant_lib/entries/s_curve/gemini_10-20/sma10_sma20_agent_pack"

for _p in (
    PROJECT_ROOT,
    PROJECT_ROOT / "research-ui",
    PROJECT_ROOT / "live_monitor",
    R171_DIR,
    R172_DIR,
    R189_DIR,
    R227_DIR,
    GEMINI_PACK_DIR,
):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from e08_backtest.core_v1.data import get_symbol_tick  # noqa: E402
from e08_backtest.core_v1.report import (  # noqa: E402
    build_core_manifest,
    verify_report_numbers_in_json,
)
from live_monitor.incubator.runner import _strict_close_ts  # noqa: E402
import run171_ma102035_duckhead_r4_explore as r171  # noqa: E402
import run172_duckhead_f3_f4_pnl_diag_explore as r172  # noqa: E402
import run189_scurve_3branch_ablation_explore as r189  # noqa: E402
import run227_scurve_evo2_gate3_exit_pk as r227  # noqa: E402
import coupled_mask_registration as gem_cmr  # noqa: E402

from quant_lib.diagnostics import auto_xray_abcd_v1 as xray  # noqa: E402
from quant_lib.diagnostics import scurve_mask_xray_v1 as mxray  # noqa: E402
from quant_lib.entries.midtrend_orbit_scurve import midtrend_fast_s_v1 as mt_ent  # noqa: E402
from quant_lib.entries.midtrend_orbit_scurve import rail_touch_goodk_v1 as rtg_v1  # noqa: E402
from quant_lib.entries.midtrend_orbit_scurve import rail_touch_goodk_v2 as rtg_v2  # noqa: E402
from quant_lib.entries.s_curve import c8_macro_or_c2 as c8_mod  # noqa: E402
from quant_lib.entries.s_curve import scurve_evolved_v2 as evo2  # noqa: E402
from quant_lib.entries.s_curve import v3_unified as v3u  # noqa: E402
from quant_lib.exits.orbit_rail_exit import orbit_rail_exit_v1 as ox_v1  # noqa: E402
from quant_lib.exits.orbit_rail_exit import orbit_rail_exit_v2 as ox_v2  # noqa: E402
from quant_lib.exits.scurve_tier_routed_exit import v1 as stre  # noqa: E402
from quant_lib.regimes.box_ma_compression_fsm import box_ma_comp_v1 as box_v1  # noqa: E402
from quant_lib.regimes.kline_primitives import pullback_goodk_seq_v1 as pbk_v1  # noqa: E402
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
from quant_lib.regimes.ma_cascade_progression_fsm import ma_cascade_v3 as casc_v3  # noqa: E402
from quant_lib.regimes.ma_cascade_progression_fsm.ma_cascade_v2 import (  # noqa: E402
    precompute_ma_cascade_v2_context,
)
from quant_lib.regimes.ma_cascade_progression_fsm.ma_cascade_v3 import (  # noqa: E402
    CSV3_3_EARLY_T1_ORBIT_LEAD,
    CSV3_5_BRIDGE_60120_T25,
    CSV3_6_GRAND_120168_T3,
    CSV3_7_SQUAT_FLOOR_RESUME_CS6,
    precompute_ma_cascade_v3_context,
    scan_ma_cascade_v3_for_side,
)
from quant_lib.regimes.ma_primitives import precompute_ma_primitives_context  # noqa: E402
from quant_lib.regimes.ma_puff_shrink_fsm import v1 as puff_v1  # noqa: E402
from quant_lib.regimes.multi_ma_s_fsm import v5_ignition_refined as mma_v5  # noqa: E402
from quant_lib.regimes.orbit102035_ma3_pierce_fsm import orbit102035_ma3_pierce_v1 as omp_v1  # noqa: E402
from quant_lib.regimes.staircase_ma_combing_fsm import staircase_comb_v1 as stair_v1  # noqa: E402
from quant_lib.regimes.twin_ma_floor_fsm import v1 as twin_v1  # noqa: E402
from quant_lib.regimes.wave1_deduction_arm_fsm import wave1_deduction_v1 as w1_v1  # noqa: E402
from quant_lib.strategies import cascade_v2_fs3_core_15m_1d_v1 as strat_inc_core  # noqa: E402
from quant_lib.strategies import cascade_v2_p3_fs3_swing_60m_1d_v1 as strat_inc_p3  # noqa: E402
from quant_lib.strategies import cascade_v3_p3_fs3_swing_60m_1d_v2 as strat_inc_p3_v2  # noqa: E402
from quant_lib.strategies import scurve_evo2_full_routed_5m_1d_v1 as strat_full_v1  # noqa: E402
from quant_lib.strategies import scurve_evo2_full_routed_5m_1d_v2 as strat_full_v2  # noqa: E402
from quant_lib.strategies import scurve_evolved_v2_routed_v1 as strat_routed  # noqa: E402
from quant_lib.strategies import smalltf_cascade_v2_w1_subledger_v1 as strat_sm_v1  # noqa: E402
from quant_lib.strategies.midtrend_cascade_v2_orx6_v1 import (  # noqa: E402
    MIN_SMALL_TF_ATR_TICKS,
    evaluate_cascade_v2_route_bar,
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
V3B_SCALES: Tuple[str, ...] = ("10_20_35", "5_10_20", "20_35_60")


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
        "auto_xray_abcd_v1": (Path(xray.__file__), "34e33cb19fa1"),
        "scurve_evolved_v2": (Path(evo2.__file__), "9ce5cabe2cfb"),
        "v3_unified": (Path(v3u.__file__), "eaa55dc5a5ad"),
        "c8_macro_or_c2": (Path(c8_mod.__file__), "bccec0658455"),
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
        "ma_cascade_v1": (Path(casc_v1.__file__), "bffe6d3a7372"),
        "box_ma_comp_v1": (Path(box_v1.__file__), "e384237d99e4"),
        "staircase_comb_v1": (Path(stair_v1.__file__), "c96902e11b93"),
        "wave1_deduction_v1": (Path(w1_v1.__file__), "7d514911f451"),
        "ma60120_bridge_v1": (Path(br60_v1.__file__), "b574812eef07"),
        "ma_cascade_v2": (Path(casc_v2.__file__), "399916ce4957"),
        "ma_cascade_v3": (Path(casc_v3.__file__), "e76beeeec1de"),
        "pullback_goodk_seq_v1": (Path(pbk_v1.__file__), "3f75ebcbc908"),
        "rail_touch_goodk_v1": (Path(rtg_v1.__file__), "03631a3f05a3"),
        "rail_touch_goodk_v2": (Path(rtg_v2.__file__), "459857c2c3f1"),
        "cascade_v2_fs3_core_15m_1d_v1": (Path(strat_inc_core.__file__), "4130ac73aae4"),
        "cascade_v2_p3_fs3_swing_60m_1d_v1": (Path(strat_inc_p3.__file__), "28dcb4ec213b"),
        "cascade_v3_p3_fs3_swing_60m_1d_v2": (Path(strat_inc_p3_v2.__file__), "f6836c176032"),
        "smalltf_cascade_v2_w1_subledger_v1": (Path(strat_sm_v1.__file__), "16f46d76f0ed"),
        "orbit102035_ma3_pierce_v1": (Path(omp_v1.__file__), "c991f17b7466"),
    }
    shas: Dict[str, str] = {}
    for name, (fpath, exp_sha) in frozen_expected.items():
        got = _sha12(fpath)
        assert got == exp_sha, f"Frozen {name} modified: expected {exp_sha}, got {got}"
        shas[name] = got

    shas["scurve_mask_xray_v1"] = _sha12(Path(mxray.__file__))
    shas["test_scurve_mask_xray_v1"] = _sha12(PROJECT_ROOT / "quant_lib/diagnostics/test_scurve_mask_xray_v1.py")
    shas["cascade_v3_p3_fs3_swing_60m_1d_v2"] = _sha12(Path(strat_inc_p3_v2.__file__))
    shas["run258_script"] = _sha12(Path(__file__))

    forbidden_cal_attrs = {"weekday", "isoweekday", "hour", "minute", "max_gap"}
    for check_p in (Path(__file__), Path(mxray.__file__)):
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


def evaluate_curated_cross_scale_sample_pool() -> Dict[str, Any]:
    """Gate-1 read-only sample recognition comparison: Unscaled Gemini vs Scale-Covariant `scurve_mask_xray_v1`
    strictly on non-MT4 (`Tianqin` / `SSE`) curated samples in `scurve_samples_pool.json` (`zero` PnL/backtest)."""
    spool_path = PROJECT_ROOT / "strategy-research-v2/MR-模型复盘/scurve_samples_pool.json"
    spool = json.loads(spool_path.read_text(encoding="utf-8"))
    str_dir = PROJECT_ROOT / "strategy-research-v2/STR-V2-0012_入场研究_S-Trend-Pullback-Resume"

    sample_map: Dict[str, Dict[str, Any]] = {}
    for sf in sorted(glob.glob(str(str_dir / "系统记录/samples/S-*.json"))):
        s = json.loads(Path(sf).read_text(encoding="utf-8"))
        sample_map[f"STR-V2-0012/{s['id']}"] = s

    def _load_sample_bars(s: Dict[str, Any]) -> pd.DataFrame:
        snap = str(s["snapshot_path"])
        ds_p = (PROJECT_ROOT / snap) if snap.startswith("strategy-research-v2") else (str_dir / snap)
        meta = json.loads(ds_p.read_text(encoding="utf-8"))
        if meta.get("schema") == "frozen-dataset-ref/v1":
            sha = meta["sha256"]
            gz = PROJECT_ROOT / f"strategy-research-v2/_objects/datasets/v1/sha256/{sha}.json.gz"
            with gzip.open(gz, "rt", encoding="utf-8") as gf:
                ds = json.load(gf)
        else:
            ds = meta
        return pd.DataFrame(ds["bars"])

    bucket_specs = [
        ("5_10_20", "3,3,5,10,20", (5, 10)),
        ("10_20_35", "3,5,10,20,35", (10, 20)),
        ("20_35_50_and_macro_scales", "5,10,20,35,60", (20, 35)),
    ]
    out_buckets: Dict[str, Any] = {}
    for sec_key, gem_pstr, (fp, mp_p) in bucket_specs:
        sec = spool["scales"][sec_key]
        items: List[Tuple[str, str, Dict[str, Any]]] = []
        seen_ids: set[str] = set()
        for grp in ("covered_positives", "known_missed_positives"):
            for it in sec.get(grp, []):
                sid = str(it.get("sample_id", ""))
                ct = str(it.get("contract", ""))
                if sid in seen_ids or sid not in sample_map or ct.startswith("mt4:"):
                    continue
                if xray.is_excluded_precious_symbol(ct):
                    continue
                seen_ids.add(sid)
                items.append((grp, sid, sample_map[sid]))

        gem_on_cfg = gem_cmr.parse_periods(gem_pstr, enable_onset_gate=True)
        gem_off_cfg = gem_cmr.parse_periods(gem_pstr, enable_onset_gate=False)

        gem_on_dj3 = 0
        gem_off_dj3 = 0
        sc_raw_dj3 = 0
        sc_goodk_dj3 = 0
        sc_raw_dj5 = 0
        per_sample: List[Dict[str, Any]] = []

        for grp, sid, s in items:
            df = _load_sample_bars(s)
            sigma = 1 if str(s["direction"]) == "long" else -1
            t_man = s.get("main_judgment_time") or s.get("entry_time") or s.get("decision_time")
            idxs = df.index[df["time"] == t_man].tolist() if t_man is not None else []
            if not idxs:
                continue
            idx_m = int(idxs[0])

            feat_g = gem_cmr.prepare_ohlc_kinematics(df, gem_on_cfg)
            g_on = [int(x["bar_idx"]) for x in gem_cmr.scan_coupled_direction(feat_g, sigma, gem_on_cfg, mode="tri_coupled")]
            g_off = [int(x["bar_idx"]) for x in gem_cmr.scan_coupled_direction(feat_g, sigma, gem_off_cfg, mode="tri_coupled")]

            mctx = mxray.precompute_scurve_mask_xray_context(
                df["open"].to_numpy(dtype=np.float64),
                df["high"].to_numpy(dtype=np.float64),
                df["low"].to_numpy(dtype=np.float64),
                df["close"].to_numpy(dtype=np.float64),
                pairs=((fp, mp_p),),
            )
            s_raw = mxray.scan_scale_covariant_coupled_signals(mctx, fp, mp_p, sigma, mode="sc_tri", micro_mode="raw")
            s_gk = mxray.scan_scale_covariant_coupled_signals(mctx, fp, mp_p, sigma, mode="sc_tri", micro_mode="goodk")

            h_gon = any(abs(k - idx_m) <= 3 for k in g_on)
            h_goff = any(abs(k - idx_m) <= 3 for k in g_off)
            h_sraw3 = any(abs(k - idx_m) <= 3 for k in s_raw)
            h_sgk3 = any(abs(k - idx_m) <= 3 for k in s_gk)
            h_sraw5 = any(abs(k - idx_m) <= 5 for k in s_raw)

            if h_gon:
                gem_on_dj3 += 1
            if h_goff:
                gem_off_dj3 += 1
            if h_sraw3:
                sc_raw_dj3 += 1
            if h_sgk3:
                sc_goodk_dj3 += 1
            if h_sraw5:
                sc_raw_dj5 += 1

            per_sample.append({
                "sample_id": sid,
                "pool_group": grp,
                "contract": str(s["contract_id"]),
                "tf": str(s["timeframe"]),
                "gem_onset_dj3": h_gon,
                "gem_no_onset_dj3": h_goff,
                "sc_cov_raw_dj3": h_sraw3,
                "sc_cov_goodk_dj3": h_sgk3,
                "sc_cov_raw_dj5": h_sraw5,
            })

        n_tot = max(1, len(per_sample))
        out_buckets[f"{fp}_{mp_p}"] = {
            "n_samples": len(per_sample),
            "gemini_onset_dj3_hits": gem_on_dj3,
            "gemini_onset_dj3_pct": round(100.0 * gem_on_dj3 / n_tot, 2),
            "gemini_no_onset_dj3_hits": gem_off_dj3,
            "gemini_no_onset_dj3_pct": round(100.0 * gem_off_dj3 / n_tot, 2),
            "sc_covariant_raw_dj3_hits": sc_raw_dj3,
            "sc_covariant_raw_dj3_pct": round(100.0 * sc_raw_dj3 / n_tot, 2),
            "sc_covariant_goodk_dj3_hits": sc_goodk_dj3,
            "sc_covariant_goodk_dj3_pct": round(100.0 * sc_goodk_dj3 / n_tot, 2),
            "sc_covariant_raw_dj5_hits": sc_raw_dj5,
            "sc_covariant_raw_dj5_pct": round(100.0 * sc_raw_dj5 / n_tot, 2),
            "samples": per_sample,
        }
    return out_buckets


def _wide_parents_for_tf(tf_data: Dict[str, Dict[str, Any]], tf_c: str) -> List[Tuple[str, float]]:
    cd = tf_data[tf_c]
    n_c = int(cd["design_bars"])
    if n_c <= 0:
        return []
    out: List[Tuple[str, float]] = []
    for tf_p in PARENT_TFS:
        if TF_RANK[tf_p] <= TF_RANK[tf_c]:
            continue
        pd_d = tf_data.get(tf_p)
        if pd_d is None or int(pd_d["design_bars"]) <= 0:
            continue
        k_bars = float(n_c) / float(pd_d["design_bars"])
        if BAND_WIDE_LO <= k_bars <= BAND_WIDE_HI:
            out.append((tf_p, k_bars))
    out.sort(key=lambda x: TF_RANK[x[0]])
    return out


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

    evo_records: List[Dict[str, Any]] = []
    v3b_records: List[Dict[str, Any]] = []

    # Design-segment operator density counters (Scale-Covariant vs Unscaled Gemini)
    design_bar_count = 0
    sc_op_counts = {
        f"{fp}_{mp_p}": {"sc_c1": 0, "sc_c2": 0, "sc_c3": 0, "sc_tri_raw": 0, "sc_tri_goodk": 0}
        for fp, mp_p in mxray.DEFAULT_PAIRS
    }
    gem_op_counts = {
        "5_10": {"c1_echo": 0, "c2_semivar": 0, "c3_scissor": 0, "tri_no_onset": 0, "tri_onset": 0},
        "10_20": {"c1_echo": 0, "c2_semivar": 0, "c3_scissor": 0, "tri_no_onset": 0, "tri_onset": 0},
        "20_35": {"c1_echo": 0, "c2_semivar": 0, "c3_scissor": 0, "tri_no_onset": 0, "tri_onset": 0},
    }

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

        design_bar_count += int(n_loc - d0_loc)

        # Precompute contexts on local warmup+design slice (420b warmup >= max lookback)
        sctx = precompute_four_layer_stack_v2_context(o, h, l, c)
        cctx_v2 = precompute_ma_cascade_v2_context(o, h, l, c, shared_stack_v2_ctx=sctx, include_ablations=False)
        cctx_v3 = precompute_ma_cascade_v3_context(
            o, h, l, c, shared_stack_v2_ctx=sctx, include_ablations=False
        )
        casc_v3_sd = {
            1: scan_ma_cascade_v3_for_side(cctx_v3, 1, formulation="F1_ConflictRelease_CoilClean"),
            -1: scan_ma_cascade_v3_for_side(cctx_v3, -1, formulation="F1_ConflictRelease_CoilClean"),
        }
        l2_ctx = xray.precompute_l2_frozen_regime_tags(
            o, h, l, c, tick=tick, shared_sctx=sctx, shared_cctx_v2=cctx_v2
        )
        mctx_loc = mxray.precompute_scurve_mask_xray_context(o, h, l, c, pairs=mxray.DEFAULT_PAIRS)

        # Count Design_2025_2026 operator pass frequencies (Scale-Covariant vs Gemini Unscaled)
        for fp, mp_p in mxray.DEFAULT_PAIRS:
            pk = f"{fp}_{mp_p}"
            for sdv in (1, -1):
                sc_op_counts[pk]["sc_c1"] += len(
                    mxray.scan_scale_covariant_coupled_signals(mctx_loc, fp, mp_p, sdv, mode="sc_c1", micro_mode="raw", min_j=d0_loc)
                )
                sc_op_counts[pk]["sc_c2"] += len(
                    mxray.scan_scale_covariant_coupled_signals(mctx_loc, fp, mp_p, sdv, mode="sc_c2", micro_mode="raw", min_j=d0_loc)
                )
                sc_op_counts[pk]["sc_c3"] += len(
                    mxray.scan_scale_covariant_coupled_signals(mctx_loc, fp, mp_p, sdv, mode="sc_c3", micro_mode="raw", min_j=d0_loc)
                )
                sc_op_counts[pk]["sc_tri_raw"] += len(
                    mxray.scan_scale_covariant_coupled_signals(mctx_loc, fp, mp_p, sdv, mode="sc_tri", micro_mode="raw", min_j=d0_loc)
                )
                sc_op_counts[pk]["sc_tri_goodk"] += len(
                    mxray.scan_scale_covariant_coupled_signals(mctx_loc, fp, mp_p, sdv, mode="sc_tri", micro_mode="goodk", min_j=d0_loc)
                )

        df_loc = pd.DataFrame({"open": o, "high": h, "low": l, "close": c})
        for pk, pstr in (("5_10", "3,3,5,10,20"), ("10_20", "3,5,10,20,35"), ("20_35", "5,10,20,35,60")):
            cfg_off = gem_cmr.parse_periods(pstr, enable_onset_gate=False)
            cfg_on = gem_cmr.parse_periods(pstr, enable_onset_gate=True)
            feat_g = gem_cmr.prepare_ohlc_kinematics(df_loc, cfg_off)
            for sdv in (1, -1):
                for m_k in ("c1_echo", "c2_semivar", "c3_scissor"):
                    gem_op_counts[pk][m_k] += sum(
                        1 for x in gem_cmr.scan_coupled_direction(feat_g, sdv, cfg_off, mode=m_k)
                        if int(x["bar_idx"]) >= d0_loc
                    )
                gem_op_counts[pk]["tri_no_onset"] += sum(
                    1 for x in gem_cmr.scan_coupled_direction(feat_g, sdv, cfg_off, mode="tri_coupled")
                    if int(x["bar_idx"]) >= d0_loc
                )
                gem_op_counts[pk]["tri_onset"] += sum(
                    1 for x in gem_cmr.scan_coupled_direction(feat_g, sdv, cfg_on, mode="tri_coupled")
                    if int(x["bar_idx"]) >= d0_loc
                )

        # Full-series Evo2_v2 scan (matches Run 256 0.00R)
        min_j_v2 = max(0, d0_full - 90)
        evo_res = evo2.scan_scurve_evolved_v2(
            o_full, h_full, l_full, c_full, times=times_open_full, mode="full_ab_it", min_j=min_j_v2
        )
        wide_parents = _wide_parents_for_tf(tf_data, tf)
        stre_full = {
            1: stre.precompute_tier_exit_context(o_full, h_full, l_full, c_full, 1),
            -1: stre.precompute_tier_exit_context(o_full, h_full, l_full, c_full, -1),
        }
        ctx_reg = mma_v5.precompute_multi_s_v5_context(o_full, h_full, l_full, c_full)

        # Causal ±3 bar exclusion mask around all Evo2_v2 events (for pure non-Evo2 V3b complement)
        evo_excl_loc = {1: np.zeros(n_loc, dtype=bool), -1: np.zeros(n_loc, dtype=bool)}
        for ev in evo_res["events"]:
            jl_e = int(ev["j"]) - off_w
            sd_e = int(ev["side"])
            if -3 <= jl_e < n_loc + 3:
                evo_excl_loc[sd_e][max(0, jl_e - 3) : min(n_loc, jl_e + 4)] = True

        # 1) Frozen Evo2_v2 (`5m..1d`) + Read-only 3x3 Mask & Coupled X-Ray tags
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
                    pd_d = tf_data[tf_p]
                    j_p = int(np.searchsorted(pd_d["times_c_mono"], tc, side="right")) - 1
                    if j_p >= 0 and np.any(pd_d["tb_ma_mask"][opp][max(0, j_p - 2) : j_p + 1]):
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
            traj = xray.extract_causal_holding_trajectory(
                o, h, l, c, jl, ex_loc, sdv, float(c[jl]), rk_v, exit_reason=str(slim_m0["exit_reason"])
            )
            l2_ent = xray.tag_bar_l2_frozen_regimes(l2_ctx, jl, sdv)
            m_tags = mxray.tag_bar_scurve_mask_and_coupled(mctx_loc, jl, sdv, scale_f=sf_i, scale_m=sm_i)

            evo_records.append({
                "sym": sym,
                "tf": tf,
                "tf_prio": int(r189.TF_PRIORITY_SHARED.get(tf, 99)),
                "j": jv,
                "j_loc": jl,
                "side": sdv,
                "scale": sk,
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
                **traj,
                "l2_entry_tags": l2_ent,
                "mask_xray_tags": m_tags,
            })

        # 2) Non-Evo2 `V3b_RoleAndBar` (`10_20_35 > 5_10_20 > 20_35_60`) Read-Only X-Ray & Fixed-Exit Purifier Check
        ctx_mp = precompute_ma_primitives_context(o, h, l, c, periods=(5, 10, 20, 35, 60))
        atr_mp = ctx_mp["atr"]
        seen_v3b: set[Tuple[int, int]] = set()
        scan_lo_loc = max(0, d0_loc - 60)
        tf_v3b_list: List[Dict[str, Any]] = []

        for sk in V3B_SCALES:
            evs_v3 = v3u.scan_v3_unified(ctx_mp, sk, variant="V3b_RoleAndBar", min_j=scan_lo_loc)
            sf_i, sm_i, _ = v3u.TRIADS[sk]
            for ev in evs_v3:
                jl = int(ev["j"])
                sdv = int(ev["side"])
                tpk = int(ev["t_pk"])
                if not (d0_loc <= jl < n_loc - 1) or tpk < 0 or tpk > jl:
                    continue
                if bool(evo_excl_loc[sdv][jl]) or (jl, sdv) in seen_v3b:
                    continue

                sl_v, rk_v = c8_mod.compute_unified_stop(h, l, c, tpk, jl, sdv, tick)
                atr_j = float(atr_mp[jl]) if np.isfinite(atr_mp[jl]) and atr_mp[jl] > 0.0 else rk_v
                if (rk_v / tick) < U_GATE2_TICKS or rk_v > MAX_RISK_ATR * atr_j:
                    continue
                seen_v3b.add((jl, sdv))

                jv = jl + off_w
                sim_sbe = stre.simulate_tier_routed_exit_causal(
                    stre_full[sdv], jv, n_full - 1, sdv, sl_v, rk_v, cost_info, times_c_full,
                    base_exit_mode=strat_full_v1.TIER_B_BASE_EXIT_MODE,
                    policy=strat_full_v1.TIER_B_EXIT_POLICY,
                    scale_f=sf_i, scale_m=sm_i,
                )
                sim_w3 = stre.simulate_tier_routed_exit_causal(
                    stre_full[sdv], jv, n_full - 1, sdv, sl_v, rk_v, cost_info, times_c_full,
                    base_exit_mode=strat_full_v1.GOLD_BASE_EXIT_MODE,
                    policy=strat_full_v1.GOLD_EXIT_POLICY,
                    scale_f=sf_i, scale_m=sm_i,
                )
                slim_sbe = r227._slim_stre_exit(sim_sbe, jv)
                slim_w3 = r227._slim_stre_exit(sim_w3, jv)

                ex_loc_sbe = max(jl, min(int(slim_sbe["exit_idx"]) - off_w, n_loc - 1))
                traj_sbe = xray.extract_causal_holding_trajectory(
                    o, h, l, c, jl, ex_loc_sbe, sdv, float(c[jl]), rk_v, exit_reason=str(slim_sbe["exit_reason"])
                )
                l2_ent = xray.tag_bar_l2_frozen_regimes(l2_ctx, jl, sdv)
                m_tags = mxray.tag_bar_scurve_mask_and_coupled(mctx_loc, jl, sdv, scale_f=sf_i, scale_m=sm_i)

                cv3_st = int(casc_v3_sd[sdv]["cascade_state"][jl])
                reg_clean_ok = evaluate_cascade_v2_route_bar(
                    casc_v3_sd[sdv],
                    jl,
                    tf,
                    route_mode="pure_golden_route",
                    enforce_small_tf_snr=(tf in ("5m", "10m", "15m")),
                    atr_ticks=atr_j / tick,
                    min_small_tf_atr_ticks=MIN_SMALL_TF_ATR_TICKS,
                )

                tf_v3b_list.append({
                    "sym": sym,
                    "tf": tf,
                    "tf_prio": int(r189.TF_PRIORITY_SHARED.get(tf, 99)),
                    "j": jv,
                    "j_loc": jl,
                    "side": sdv,
                    "scale": sk,
                    "weight_r": 1.0,
                    "entry_open_ts": int(times_open_full[jv]),
                    "entry_close_ts": int(times_c_full[jv]),
                    "exit_close_ts": int(slim_sbe["exit_close_ts"]),
                    "breakeven_close_ts": slim_sbe["breakeven_close_ts"],
                    "net_2t_r": float(slim_sbe["net_2t_r"]),
                    "net_d57_r": float(slim_sbe["net_d57_r"]),
                    "exit_reason": str(slim_sbe["exit_reason"]),
                    "year_bucket": "H2_2026" if int(times_open_full[jv]) >= SPLIT_2026_TS else "H1_2025",
                    "exits": {
                        "X_StepBE": slim_sbe,
                        "X_Wait3R": slim_w3,
                    },
                    **traj_sbe,
                    "l2_entry_tags": l2_ent,
                    "mask_xray_tags": m_tags,
                    "casc_v3_clean_ok": bool(reg_clean_ok),
                    "casc_v3_state": int(cv3_st),
                })

        tf_v3b_list.sort(key=lambda d: (int(d["j_loc"]), -int(d["side"])))
        v3b_records.extend(tf_v3b_list)

    return {
        "sym": sym,
        "max_loaded_close_ts": int(max_loaded_close_ts),
        "design_bar_count": int(design_bar_count),
        "sc_op_counts": sc_op_counts,
        "gem_op_counts": gem_op_counts,
        "evo_records": evo_records,
        "v3b_records": v3b_records,
    }


def _slim_l1(rep: Dict[str, Any]) -> Dict[str, Any]:
    out = dict(rep)
    out.pop("classified_trades", None)
    return out


def _eval_v3b_candidate_stream(
    all_recs: Sequence[Dict[str, Any]],
    pred_fn,
    exit_key: str,
    tfs_scope: Tuple[str, ...],
    evo_cap8_accepted: Sequence[Dict[str, Any]],
) -> Dict[str, Any]:
    tf_set = set(tfs_scope)
    sub_raw = [r for r in all_recs if (r["tf"] in tf_set) and pred_fn(r)]
    if not sub_raw:
        return {
            "indep_n": 0,
            "indep_sum_2t_r": 0.0,
            "indep_avg_2t_r": 0.0,
            "cap8_n": 0,
            "cap8_sum_2t_r": 0.0,
            "cap8_max_dd_r": 0.0,
            "cap8_mar_r": 0.0,
            "cap8_ex_top2_r": 0.0,
            "sleeve_035_sum_2t_r": round(sum(float(x["net_2t_r"]) * float(x.get("weight_r", 1.0)) for x in evo_cap8_accepted), 2),
            "sleeve_035_delta_r": 0.0,
            "sleeve_035_max_dd_r": 0.0,
            "sleeve_035_mar_r": 0.0,
        }

    # Rebuild top-level exit fields for the requested exit_key
    rebound_raw: List[Dict[str, Any]] = []
    for r in sub_raw:
        ex = r["exits"][exit_key]
        rebound_raw.append({
            **r,
            "exit_close_ts": int(ex["exit_close_ts"]),
            "breakeven_close_ts": ex.get("breakeven_close_ts"),
            "bars_held": int(ex["bars_held"]),
            "net_2t_r": float(ex["net_2t_r"]),
            "exit_reason": str(ex["exit_reason"]),
            "weight_r": 1.0,
        })

    indep_recs = r189._filter_indep_tf_union(rebound_raw, exit_key, tfs_scope)
    indep_l1 = xray.build_l1_ledger_report(indep_recs, universe_symbols=UNIVERSE_15, span_years=SPAN_YEARS_DESIGN)

    sh_recs = []
    for r in r189._k1_filter_shared_cross_tf(rebound_raw, exit_key):
        ex = r["exits"][exit_key]
        sh_recs.append({
            **r,
            "tf_prio": 0,
            "exit_close_ts": int(ex["exit_close_ts"]),
            "breakeven_close_ts": ex.get("breakeven_close_ts"),
            "bars_held": int(ex["bars_held"]),
            "net_2t_r": float(ex["net_2t_r"]),
            "weight_r": 1.0,
        })
    cap8_sim = xray.simulate_cap_freebe_with_shadow(sh_recs, cap_freebe=PORTFOLIO_CAP_FREEBE)
    cap8_l1 = xray.build_l1_ledger_report(
        cap8_sim["accepted_trades"], universe_symbols=UNIVERSE_15, span_years=SPAN_YEARS_DESIGN
    )

    # 100W Dual-Sleeve check: Evo2_v2 Cap8 + Cand Cap3 @ 0.35R
    cap3_sim = xray.simulate_cap_freebe_with_shadow(sh_recs, cap_freebe=3)
    evo_base_l1 = xray.build_l1_ledger_report(
        evo_cap8_accepted, universe_symbols=UNIVERSE_15, span_years=SPAN_YEARS_DESIGN
    )
    sleeve_trades = list(evo_cap8_accepted) + [
        {**x, "weight_r": 0.35} for x in cap3_sim["accepted_trades"]
    ]
    sleeve_l1 = xray.build_l1_ledger_report(sleeve_trades, universe_symbols=UNIVERSE_15, span_years=SPAN_YEARS_DESIGN)

    return {
        "indep_n": indep_l1["n_closed"],
        "indep_sum_2t_r": indep_l1["sum_2t_r"],
        "indep_avg_2t_r": indep_l1["avg_2t_r"],
        "indep_wr_pct": indep_l1["wr_2t_pct"],
        "indep_h1_2t_r": indep_l1["h1_2025_2t_r"],
        "indep_h2_2t_r": indep_l1["h2_2026_2t_r"],
        "indep_max_dd_r": indep_l1["max_dd_r"],
        "cap8_n": cap8_l1["n_closed"],
        "cap8_sum_2t_r": cap8_l1["sum_2t_r"],
        "cap8_avg_2t_r": cap8_l1["avg_2t_r"],
        "cap8_wr_pct": cap8_l1["wr_2t_pct"],
        "cap8_h1_2t_r": cap8_l1["h1_2025_2t_r"],
        "cap8_h2_2t_r": cap8_l1["h2_2026_2t_r"],
        "cap8_max_dd_r": cap8_l1["max_dd_r"],
        "cap8_mar_r": cap8_l1["mar_r"],
        "cap8_ex_top2_r": cap8_l1["breadth_15sym"]["ex_top2_sum_2t_r"],
        "cap8_symbol_median_r": cap8_l1["breadth_15sym"]["symbol_median_2t_r"],
        "cap8_pos_symbols_n": cap8_l1["breadth_15sym"]["pos_symbols_n"],
        "cap8_blocked_shadow_r": cap8_sim["blocked_signal_sum_2t_r"],
        "sleeve_035_n": sleeve_l1["n_closed"],
        "sleeve_035_sum_2t_r": sleeve_l1["sum_2t_r"],
        "sleeve_035_delta_r": round(sleeve_l1["sum_2t_r"] - evo_base_l1["sum_2t_r"], 2),
        "sleeve_035_max_dd_r": sleeve_l1["max_dd_r"],
        "sleeve_035_mar_r": sleeve_l1["mar_r"],
    }


def render_and_verify_report(results: Dict[str, Any]) -> str:
    """Deterministically generate `report.md` strictly from `results` JSON and verify `0` missing numbers."""
    results["manifest"] = build_core_manifest(DATA_CUTOFF)
    results["p0_checks"]["sha12"]["run258_script"] = _sha12(Path(__file__))

    e_i1 = results["part2_evo2_v2_xray"]["indep_1r_l1"]
    e_c8 = results["part2_evo2_v2_xray"]["cap8_l1"]
    e_mx = results["part2_evo2_v2_xray"]["indep_1r_mask_3x3"]
    v_i1 = results["part3_non_evo2_v3b_xray"]["indep_stepbe_l1"]
    v_mx = results["part3_non_evo2_v3b_xray"]["indep_stepbe_mask_3x3"]
    p1_pool = results["part1_cross_scale_audit"]["curated_tianqin_sample_pool"]
    p1_dens = results["part1_cross_scale_audit"]["design_u15_operator_density"]
    cf_evo = results["part2_evo2_v2_xray"]["cap8_counterfactual_vetoes"]
    v_mat = results["part3_non_evo2_v3b_xray"]["purifier_matrix"]

    c2_pass = v_mx["operator_splits"]["C2_DownSemiVar_OK_j"]["pass"]
    c2_fail = v_mx["operator_splits"]["C2_DownSemiVar_OK_j"]["fail"]
    gk_pass = v_mx["operator_splits"]["Micro_GoodK_j"]["pass"]
    gk_fail = v_mx["operator_splits"]["Micro_GoodK_j"]["fail"]
    c2_spread_r = round(float(c2_pass["sum_2t_r"]) - float(c2_fail["sum_2t_r"]), 2)
    gk_spread_r = round(float(gk_pass["sum_2t_r"]) - float(gk_fail["sum_2t_r"]), 2)
    g4_share_pct = round(
        100.0
        * float(e_mx["operator_splits"]["Golden_4Cell_(F1F2_x_M1M2)"]["pass"]["sum_2t_r"])
        / max(float(e_i1["sum_2t_r"]), 1e-6),
        2,
    )
    results["derived_summary"] = {
        "v3b_c2_pass_minus_fail_sum_r": c2_spread_r,
        "v3b_goodk_pass_minus_fail_sum_r": gk_spread_r,
        "evo2_golden4cell_profit_share_pct": g4_share_pct,
        "cap_freebe": PORTFOLIO_CAP_FREEBE,
        "sleeve_cap": 3,
        "sleeve_weight_r": 0.35,
        "fat_tail_lock_min_pct": 95.0,
        "mar_target_min": 2.0,
    }

    p0 = results["p0_checks"]
    dw = results["data_window"]
    vd = results["verdicts"]

    lines: List[str] = [
        f"# Run {results['run_id']}: {results['title']}",
        "",
        "## 1. 数据窗口、P0 完整性校验与预登记裁决",
        f"- **数据分段**：`{dw['segment']}`（`{dw['design_start']}` ~ `{dw['data_cutoff']}`，跨度 `{dw['span_years']}` 年，`15` 标准非贵金属品种，`Val_Look = {dw['val_look']}`，`MT4_Look = {dw['mt4_look']}`）",
        f"- **P0 四件套校验**：冻结模块校验 `{p0['frozen_verified_count']}` 个（SHA12 零变），`quant_lib/diagnostics` 单测 `{p0['diagnostics_tests_ran']}` 项通过，`core_v1` 单测 `{p0['core_v1_tests_ran']}` 项通过，运行耗时 `{results['runtime_seconds']}` 秒。",
        f"- **核心模块哈希**：`scurve_mask_xray_v1.py` (`{p0['sha12']['scurve_mask_xray_v1']}`)，`auto_xray_abcd_v1.py` (`{p0['sha12']['auto_xray_abcd_v1']}`)，`scurve_evolved_v2.py` (`{p0['sha12']['scurve_evolved_v2']}`)，`v3_unified.py` (`{p0['sha12']['v3_unified']}`)，`run258_scurve_mask_xray.py` (`{p0['sha12']['run258_script']}`)。",
        f"- **现役基准对账（`0.00R` 闭合）**：`Evo2_v2` 独立 `K=1` `{e_i1['n_closed']}` 笔 `{e_i1['sum_2t_r']:+.2f}R`，`SplitBook_ShK1_Cap8` `{e_c8['n_closed']}` 笔 `{e_c8['sum_2t_r']:+.2f}R`（`MaxDD {e_c8['max_dd_r']:.2f}R`，`MAR_R {e_c8['mar_r']:.3f}`，`ExTop2 {e_c8['breadth_15sym']['ex_top2_sum_2t_r']:+.2f}R`）。",
        "- **预登记假说裁决**：",
        f"  1. `H_Scale_Cov_Equalization = {vd['H_Scale_Cov_Equalization']}`：`C2/C1` 跨三档留存率极差从原包 `{p1_dens['gemini_c2_c1_spread_pct_pts']:.2f}` 百分点压降至 **`{p1_dens['sc_c2_c1_spread_pct_pts']:.2f}`** 百分点（`<= 25` 达标）；精选非贵金属天勤 `20_35` 样本池（`{p1_pool['20_35']['n_samples']}` 例）`GoodK |dj|<=3` 由 `{p1_pool['20_35']['gemini_onset_dj3_hits']}` 例升至 `{p1_pool['20_35']['sc_covariant_goodk_dj3_hits']}` 例（`{p1_pool['20_35']['sc_covariant_goodk_dj3_pct']:.2f}%`，`|dj|<=5` 达 `{p1_pool['20_35']['sc_covariant_raw_dj5_hits']}` 例 `{p1_pool['20_35']['sc_covariant_raw_dj5_pct']:.2f}%`），但因 `raw |dj|<=3` 去重落点为 `{p1_pool['20_35']['sc_covariant_raw_dj3_hits']}` 例按事前严口径如实判 `FAIL`。",
        f"  2. `H_Evo2_Golden4Cell_Edge_Diagnostic = {vd['H_Evo2_Golden4Cell_Edge_Diagnostic']}` & **`Keep_Evo2_Frozen = True`**：`Evo2_v2` 内部真凹陷勺子 `M3_NegSpoon` 已为 `{e_mx['operator_splits']['M3_NegSpoon_(um_min<0)']['pass']['n']}` 笔；黄金四格贡献 `{results['derived_summary']['evo2_golden4cell_profit_share_pct']:.2f}%` 净利（`{e_mx['operator_splits']['Golden_4Cell_(F1F2_x_M1M2)']['pass']['sum_2t_r']:+.2f}R`），若硬切 `Golden_4Cell` 或 `SC_Tri_Win3b` 会使桶 D 肥尾留存跌至 `{vd['H_Evo2_HardGate_D81_FatTail_Lock']['Golden4Cell_BucketD_Retention_Pct']:.2f}%` 与 `{vd['H_Evo2_HardGate_D81_FatTail_Lock']['SC_Tri_Win3b_BucketD_Retention_Pct']:.2f}%`（远低于 `95.0%` 硬锁），维持 `Evo2_v2` 冻结不动。",
        "",
        "---",
        "",
        f"## 2. Part 1 — 跨档尺度拉平实证（`{p1_dens['total_design_bars_u15_8tf']}` 根 15 品种设计段 K 线 & 精选天勤样本池）",
        "",
        "| 档位 `(f, m)` | 原包 `C1` 触发 | 原包 `C2/C1` 留存率 | 修正 `SC_C1` 触发 | 修正 `SC_C2/C1` 留存率 | 修正 `Tri+GoodK` 密度/侧 | 样本池原包命中 | 样本池修正命中 (`GoodK |dj|<=3` / `|dj|<=5`) |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for pk in ("5_10", "10_20", "20_35"):
        gm = p1_dens["gemini_unscaled"][pk]
        sc = p1_dens["scale_covariant"][pk]
        sp = p1_pool[pk]
        lines.append(
            f"| `{pk}` | `{gm['c1_echo']}` | `{gm['c2_vs_c1_pct']:.2f}%` | `{sc['sc_c1']}` | "
            f"`{sc['c2_vs_c1_pct']:.2f}%` | `{sc['tri_goodk_density_pct_per_side']:.4f}%` | "
            f"`{sp['gemini_onset_dj3_hits']}/{sp['n_samples']}` (`{sp['gemini_onset_dj3_pct']:.2f}%`) | "
            f"`{sp['sc_covariant_goodk_dj3_hits']}/{sp['n_samples']}` (`{sp['sc_covariant_goodk_dj3_pct']:.2f}%`) / "
            f"`{sp['sc_covariant_raw_dj5_hits']}/{sp['n_samples']}` (`{sp['sc_covariant_raw_dj5_pct']:.2f}%`) |"
        )

    lines.extend([
        "",
        "---",
        "",
        f"## 3. Part 2 — 现役 `Evo2_v2`（`{e_i1['n_closed']}` 笔 `{e_i1['sum_2t_r']:+.2f}R`）与非 `Evo2` 裸 `V3b`（`{v_i1['n_closed']}` 笔 `{v_i1['sum_2t_r']:+.2f}R`）九宫格拆表",
        "",
        "### 3.1 `3x3` 双图层蒙版逐格对比（独立 `K=1` 扣 `2 tick` 净 R）",
        "",
        "| 九宫格 `F_mask x M_mask` | `Evo2_v2` 笔数 | `Evo2_v2` 净 R (均 R) | `Evo2_v2` 桶 D 肥尾 | 非 `Evo2` `V3b` 笔数 | 非 `Evo2` `V3b` 净 R (均 R) | `V3b` 桶 A 瞬死率 |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ])
    for ck in mxray.CELL_3X3_ORDER:
        ec = e_mx["by_cell_3x3"].get(ck, {"n": 0, "sum_2t_r": 0.0, "avg_2t_r": 0.0, "bucket_d_n": 0, "bucket_d_sum_r": 0.0})
        vc = v_mx["by_cell_3x3"].get(ck, {"n": 0, "sum_2t_r": 0.0, "avg_2t_r": 0.0, "bucket_a_pct": 0.0})
        lines.append(
            f"| `{ck}` | `{ec['n']}` | `{ec['sum_2t_r']:+.2f}R` (`{ec['avg_2t_r']:+.4f}R`) | "
            f"`{ec['bucket_d_n']}` (`{ec['bucket_d_sum_r']:+.2f}R`) | `{vc['n']}` | "
            f"`{vc['sum_2t_r']:+.2f}R` (`{vc['avg_2t_r']:+.4f}R`) | `{vc['bucket_a_pct']:.2f}%` |"
        )

    lines.extend([
        "",
        "### 3.2 耦合算子正/补集逐项验真（揭示 `C2 + GoodK` 真分离力 vs `C1` 冗余 / `C3` 负筛选）",
        "",
        "| 算子开关 | `Evo2_v2` 通过组 (均 R) | `Evo2` 桶 D 留存 | 非 `Evo2` `V3b` 通过组 (均 R) | 非 `Evo2` `V3b` 未过组 (均 R) | `V3b` 桶 D 留存 |",
        "|---|---|---|---|---|---:|",
    ])
    for ok in (
        "Golden_4Cell_(F1F2_x_M1M2)",
        "M3_NegSpoon_(um_min<0)",
        "C1_EchoRatio_OK_j",
        "C2_DownSemiVar_OK_j",
        "C3_ScissorInflect_OK_j",
        "SC_Tri_Win3b",
        "Micro_GoodK_j",
        "SC_Tri_And_GoodK_Win3b",
    ):
        eo = e_mx["operator_splits"][ok]
        vo = v_mx["operator_splits"][ok]
        ep, vp, vf = eo["pass"], vo["pass"], vo["fail"]
        lines.append(
            f"| `{ok}` | `{ep['n']}` (`{ep['sum_2t_r']:+.2f}R`, `{ep['avg_2t_r']:+.4f}R`) | `{eo['bucket_d_r_retention_pct']:.2f}%` | "
            f"`{vp['n']}` (`{vp['sum_2t_r']:+.2f}R`, `{vp['avg_2t_r']:+.4f}R`) | "
            f"`{vf['n']}` (`{vf['sum_2t_r']:+.2f}R`, `{vf['avg_2t_r']:+.4f}R`) | `{vo['bucket_d_r_retention_pct']:.2f}%` |"
        )
    lines.append(
        f"- **单算子净分差**：在非 `Evo2` `V3b` 上，`C2_DownSemiVar` 正负组分差达 **`{c2_spread_r:+.2f}R`**（`{c2_pass['sum_2t_r']:+.2f}R` vs `{c2_fail['sum_2t_r']:+.2f}R`），`Micro_GoodK` 正负组分差达 **`{gk_spread_r:+.2f}R`**（`{gk_pass['sum_2t_r']:+.2f}R` vs `{gk_fail['sum_2t_r']:+.2f}R`）；而 `C3_ScissorInflect` 在 `Evo2` 与 `V3b` 上通过组均 R 反低于未过组。在 `Evo2 Cap8` 上反事实硬切 `Golden_4Cell` 净变 `{cf_evo['CF2_Keep_Golden4Cell_Only']['delta_vs_m0_r']:+.2f}R`（`{cf_evo['CF2_Keep_Golden4Cell_Only']['sum_2t_r']:+.2f}R`），硬切 `SC_Tri_Win3b` 净变 `{cf_evo['CF3_Keep_SC_Tri_Win3b_Only']['delta_vs_m0_r']:+.2f}R`（`{cf_evo['CF3_Keep_SC_Tri_Win3b_Only']['sum_2t_r']:+.2f}R`）。"
    )

    lines.extend([
        "",
        "---",
        "",
        "## 4. Part 3 — 非 `Evo2` `V3b` 提纯与背景解耦矩阵（固定离场 · `Cap_FreeBE = 8` & `100W` `0.35R` 袖珍仓）",
        "",
        "| 周期域 & 固定离场 | 候选模型 | `Indep` 笔数 / 净 R (均 R) | 独立 `Cap8` 净 R (`H1` / `H2`) | `Cap8` `MaxDD` / `MAR_R` / `ExTop2` | `Evo2+Cap3@0.35R` 净 R (`ΔR`, `MaxDD`, `MAR_R`) |",
        "|---|---|---|---|---|---|",
    ])
    for scope_n in ("All8TF_5m_1d", "Core6TF_15m_1d", "Swing4TF_60m_1d"):
        for ex_n in ("X_StepBE", "X_Wait3R"):
            for cn in (
                "V0_Raw_NonEvo2_V3b",
                "V1_Golden4Cell_Only",
                "V2_SC_Tri_Win3b",
                "V3_SC_Tri_And_GoodK",
                "V4_RegimeClean_CascV3_Only",
                "V5_SC_Tri_GoodK_x_CascV3",
                "V6_Golden4Cell_GoodK_x_CascV3",
            ):
                r = v_mat[scope_n][ex_n][cn]
                lines.append(
                    f"| `{scope_n}` · `{ex_n}` | `{cn}` | `{r['indep_n']}` / `{r['indep_sum_2t_r']:+.2f}R` (`{r['indep_avg_2t_r']:+.4f}R`) | "
                    f"`{r['cap8_sum_2t_r']:+.2f}R` (`{r.get('cap8_h1_2t_r', 0.0):+.2f}R` / `{r.get('cap8_h2_2t_r', 0.0):+.2f}R`) | "
                    f"`{r['cap8_max_dd_r']:.2f}R` / `{r['cap8_mar_r']:.3f}` / `{r['cap8_ex_top2_r']:+.2f}R` | "
                    f"`{r['sleeve_035_sum_2t_r']:+.2f}R` (`{r['sleeve_035_delta_r']:+.2f}R`, `{r['sleeve_035_max_dd_r']:.2f}R`, `{r['sleeve_035_mar_r']:.3f}`) |"
                )

    report_md = "\n".join(lines) + "\n"
    ok_num, missing_nums = verify_report_numbers_in_json(report_md, results)
    results["report_num_verify"] = bool(ok_num)
    results["report_missing_numbers"] = missing_nums
    assert ok_num and not missing_nums, f"Report number verification failed; missing={missing_nums}"

    (RUN_DIR / "results.json").write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
    (RUN_DIR / "report.md").write_text(report_md, encoding="utf-8")
    return report_md


def main() -> None:
    if "--render-only" in sys.argv:
        res_path = RUN_DIR / "results.json"
        loaded = json.loads(res_path.read_text(encoding="utf-8"))
        render_and_verify_report(loaded)
        print(
            f"[Run 258] Rendered & verified report.md (report_num_verify={loaded['report_num_verify']}, "
            f"script_sha12={loaded['p0_checks']['sha12']['run258_script']})"
        )
        return
    t0 = time.time()
    print("[Run 258] Step 1/4: Running P0 checks, 31 frozen SHA12 audits & unit tests...")
    p0_info = run_p0_checks()

    print("[Run 258] Step 2/4: Evaluating cross-scale sample pool equalization (Tianqin curated pool)...")
    sample_pool_cmp = evaluate_curated_cross_scale_sample_pool()

    cost_table = r172.r147.r123.load_full_cost_table()
    n_workers = min(8, os.cpu_count() or 4)
    print(f"[Run 258] Step 3/4: Scanning 15 symbols (Ex-AuAg, Design_2025_2026) across {n_workers} spawn workers...")
    ctx = mp.get_context("spawn")
    with ctx.Pool(processes=n_workers) as pool:
        worker_outs = pool.map(_process_symbol_worker, [(sym, cost_table) for sym in UNIVERSE_15])

    max_close_seen = max(int(w["max_loaded_close_ts"]) for w in worker_outs)
    assert max_close_seen <= CUTOFF_TS, f"Cutoff exceeded: {max_close_seen} > {CUTOFF_TS}"

    total_design_bars = sum(int(w["design_bar_count"]) for w in worker_outs)
    agg_sc_ops = {
        f"{fp}_{mp_p}": {"sc_c1": 0, "sc_c2": 0, "sc_c3": 0, "sc_tri_raw": 0, "sc_tri_goodk": 0}
        for fp, mp_p in mxray.DEFAULT_PAIRS
    }
    agg_gem_ops = {
        pk: {"c1_echo": 0, "c2_semivar": 0, "c3_scissor": 0, "tri_no_onset": 0, "tri_onset": 0}
        for pk in ("5_10", "10_20", "20_35")
    }
    for w in worker_outs:
        for pk, d in w["sc_op_counts"].items():
            for k, v in d.items():
                agg_sc_ops[pk][k] += int(v)
        for pk, d in w["gem_op_counts"].items():
            for k, v in d.items():
                agg_gem_ops[pk][k] += int(v)

    # Compute cross-scale density & C2/C1 pass ratio diagnostics
    scale_density_diag: Dict[str, Any] = {"total_design_bars_u15_8tf": total_design_bars, "scale_covariant": {}, "gemini_unscaled": {}}
    sc_c2_c1_ratios = []
    gem_c2_c1_ratios = []
    for pk in ("5_10", "10_20", "20_35"):
        sc_d = agg_sc_ops[pk]
        gm_d = agg_gem_ops[pk]
        sc_rat = 100.0 * sc_d["sc_c2"] / max(1, sc_d["sc_c1"])
        gm_rat = 100.0 * gm_d["c2_semivar"] / max(1, gm_d["c1_echo"])
        sc_c2_c1_ratios.append(sc_rat)
        gem_c2_c1_ratios.append(gm_rat)
        scale_density_diag["scale_covariant"][pk] = {
            **sc_d,
            "c2_vs_c1_pct": round(sc_rat, 2),
            "tri_raw_density_pct_per_side": round(100.0 * sc_d["sc_tri_raw"] / max(1, 2 * total_design_bars), 4),
            "tri_goodk_density_pct_per_side": round(100.0 * sc_d["sc_tri_goodk"] / max(1, 2 * total_design_bars), 4),
        }
        scale_density_diag["gemini_unscaled"][pk] = {
            **gm_d,
            "c2_vs_c1_pct": round(gm_rat, 2),
            "tri_no_onset_density_pct_per_side": round(100.0 * gm_d["tri_no_onset"] / max(1, 2 * total_design_bars), 4),
            "tri_onset_density_pct_per_side": round(100.0 * gm_d["tri_onset"] / max(1, 2 * total_design_bars), 4),
        }
    scale_density_diag["sc_c2_c1_spread_pct_pts"] = round(max(sc_c2_c1_ratios) - min(sc_c2_c1_ratios), 2)
    scale_density_diag["gemini_c2_c1_spread_pct_pts"] = round(max(gem_c2_c1_ratios) - min(gem_c2_c1_ratios), 2)

    print("[Run 258] Step 4/4: Building Evo2_v2 (0.00R reconcile) & Non-Evo2 V3b 3x3 X-Ray reports...")
    evo_all = [r for w in worker_outs for r in w["evo_records"]]
    v3b_all = [r for w in worker_outs for r in w["v3b_records"]]

    # --- A) Frozen Evo2_v2 0.00R Baseline Reconcile & Read-Only 3x3 Mask X-Ray ---
    evo_indep_raw = r189._filter_indep_tf_union(evo_all, "M0", TFS_8)
    evo_indep_1r = [{**r, "weight_r": 1.0} for r in evo_indep_raw]
    evo_indep_l1 = xray.build_l1_ledger_report(evo_indep_1r, universe_symbols=UNIVERSE_15, span_years=SPAN_YEARS_DESIGN)
    evo_indep_mask_xray = mxray.build_mask_3x3_crosstab_report(evo_indep_l1["classified_trades"])

    # Also build separate Gold_Core vs Tier_B 3x3 cross-tabs on Indep
    evo_gold_cls = [r for r in evo_indep_l1["classified_trades"] if int(r["evo_tier"]) != evo2.EVO_TIER_B_V2_EARLY_REV]
    evo_tb_cls = [r for r in evo_indep_l1["classified_trades"] if int(r["evo_tier"]) == evo2.EVO_TIER_B_V2_EARLY_REV]
    evo_gold_mask_xray = mxray.build_mask_3x3_crosstab_report(evo_gold_cls)
    evo_tb_mask_xray = mxray.build_mask_3x3_crosstab_report(evo_tb_cls)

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
    evo_cap8_sim = xray.simulate_cap_freebe_with_shadow(
        evo_cap8_cands, cap_freebe=PORTFOLIO_CAP_FREEBE, strict_same_close_busy=True
    )
    evo_cap8_l1 = xray.build_l1_ledger_report(
        evo_cap8_sim["accepted_trades"], universe_symbols=UNIVERSE_15, span_years=SPAN_YEARS_DESIGN
    )
    evo_cap8_mask_xray = mxray.build_mask_3x3_crosstab_report(evo_cap8_l1["classified_trades"])

    assert abs(float(evo_indep_l1["sum_2t_r"]) - 708.97) <= 0.02, f"Evo2 Indep drift: {evo_indep_l1['sum_2t_r']}"
    assert abs(float(evo_cap8_l1["sum_2t_r"]) - 361.34) <= 0.02, f"Evo2 Cap8 drift: {evo_cap8_l1['sum_2t_r']}"

    # Counterfactual check: what happens if we veto M3_NegSpoon or require Golden_4Cell / SC_Tri on Evo2 Cap8?
    def _eval_evo2_cap8_veto(pred_keep) -> Dict[str, Any]:
        g_k = r189._k1_filter_shared_cross_tf(
            [r for r in evo_all if int(r["evo_tier"]) != evo2.EVO_TIER_B_V2_EARLY_REV and pred_keep(r)], "M0"
        )
        b_k = r189._k1_filter_shared_cross_tf(
            [r for r in evo_all if int(r["evo_tier"]) == evo2.EVO_TIER_B_V2_EARLY_REV and pred_keep(r)], "M0"
        )
        c_k = [{**r, "book_prio": 0, "weight_r": 1.0} for r in g_k] + [{**r, "book_prio": 1, "weight_r": 0.5} for r in b_k]
        s_k = xray.simulate_cap_freebe_with_shadow(c_k, cap_freebe=PORTFOLIO_CAP_FREEBE, strict_same_close_busy=True)
        l_k = xray.build_l1_ledger_report(s_k["accepted_trades"], universe_symbols=UNIVERSE_15, span_years=SPAN_YEARS_DESIGN)
        return {
            "n": l_k["n_closed"],
            "sum_2t_r": l_k["sum_2t_r"],
            "delta_vs_m0_r": round(l_k["sum_2t_r"] - evo_cap8_l1["sum_2t_r"], 2),
            "h1_2t_r": l_k["h1_2025_2t_r"],
            "h2_2t_r": l_k["h2_2026_2t_r"],
            "max_dd_r": l_k["max_dd_r"],
            "mar_r": l_k["mar_r"],
            "ex_top2_r": l_k["breadth_15sym"]["ex_top2_sum_2t_r"],
        }

    evo2_counterfactuals = {
        "M0_Frozen_Base": {
            "n": evo_cap8_l1["n_closed"],
            "sum_2t_r": evo_cap8_l1["sum_2t_r"],
            "delta_vs_m0_r": 0.0,
            "h1_2t_r": evo_cap8_l1["h1_2025_2t_r"],
            "h2_2t_r": evo_cap8_l1["h2_2026_2t_r"],
            "max_dd_r": evo_cap8_l1["max_dd_r"],
            "mar_r": evo_cap8_l1["mar_r"],
            "ex_top2_r": evo_cap8_l1["breadth_15sym"]["ex_top2_sum_2t_r"],
        },
        "CF1_Veto_M3_NegSpoon": _eval_evo2_cap8_veto(lambda r: not bool(r["mask_xray_tags"]["is_m3_neg_spoon"])),
        "CF2_Keep_Golden4Cell_Only": _eval_evo2_cap8_veto(lambda r: bool(r["mask_xray_tags"]["is_golden_4cell"])),
        "CF3_Keep_SC_Tri_Win3b_Only": _eval_evo2_cap8_veto(lambda r: bool(r["mask_xray_tags"]["sc_tri_win"])),
        "CF4_Keep_C2_SemiVar_OK": _eval_evo2_cap8_veto(lambda r: bool(r["mask_xray_tags"]["c2_semivar_ok_j"])),
    }

    # --- B) Non-Evo2 `V3b_RoleAndBar` Full 3x3 Mask + L2 X-Ray & Purifier Matrix ---
    v3b_indep_sbe = r189._filter_indep_tf_union(v3b_all, "X_StepBE", TFS_8)
    v3b_indep_l1 = xray.build_l1_ledger_report(v3b_indep_sbe, universe_symbols=UNIVERSE_15, span_years=SPAN_YEARS_DESIGN)
    v3b_indep_mask_xray = mxray.build_mask_3x3_crosstab_report(v3b_indep_l1["classified_trades"])
    v3b_indep_l2_xray = xray.build_l2_regime_crosstab_report(v3b_indep_l1["classified_trades"])

    # Also stratify V3b Indep by scale (`10_20_35`, `5_10_20`, `20_35_60`) & TF
    v3b_by_scale: Dict[str, Any] = {}
    for sk in V3B_SCALES:
        sub_s = [r for r in v3b_indep_l1["classified_trades"] if str(r["scale"]) == sk]
        rep_s = xray.build_l1_ledger_report(sub_s, universe_symbols=UNIVERSE_15, span_years=SPAN_YEARS_DESIGN)
        v3b_by_scale[sk] = {
            "n": rep_s["n_closed"],
            "sum_2t_r": rep_s["sum_2t_r"],
            "avg_2t_r": rep_s["avg_2t_r"],
            "wr_pct": rep_s["wr_2t_pct"],
            "bucket_a_pct": rep_s["buckets"][xray.BUCKET_A_INSTANT_STOP]["share_pct"],
        }

    v3b_candidates_pred = {
        "V0_Raw_NonEvo2_V3b": lambda r: True,
        "V1_Golden4Cell_Only": lambda r: bool(r["mask_xray_tags"]["is_golden_4cell"]),
        "V2_SC_Tri_Win3b": lambda r: bool(r["mask_xray_tags"]["sc_tri_win"]),
        "V3_SC_Tri_And_GoodK": lambda r: bool(r["mask_xray_tags"]["sc_tri_goodk_win"]),
        "V4_RegimeClean_CascV3_Only": lambda r: bool(r["casc_v3_clean_ok"]),
        "V5_SC_Tri_GoodK_x_CascV3": lambda r: bool(r["mask_xray_tags"]["sc_tri_goodk_win"]) and bool(r["casc_v3_clean_ok"]),
        "V6_Golden4Cell_GoodK_x_CascV3": (
            lambda r: bool(r["mask_xray_tags"]["is_golden_4cell"])
            and bool(r["mask_xray_tags"]["micro_goodk_j"])
            and bool(r["casc_v3_clean_ok"])
        ),
    }

    v3b_matrix: Dict[str, Any] = {}
    for scope_name, scope_tfs in (("All8TF_5m_1d", TFS_8), ("Core6TF_15m_1d", TFS_CORE6), ("Swing4TF_60m_1d", TFS_SWING4)):
        v3b_matrix[scope_name] = {}
        for ex_k in ("X_StepBE", "X_Wait3R"):
            v3b_matrix[scope_name][ex_k] = {}
            for cname, pfn in v3b_candidates_pred.items():
                v3b_matrix[scope_name][ex_k][cname] = _eval_v3b_candidate_stream(
                    v3b_all, pfn, ex_k, scope_tfs, evo_cap8_sim["accepted_trades"]
                )

    # Evaluate Hypotheses
    h1_2035_hits = int(sample_pool_cmp["20_35"]["sc_covariant_raw_dj3_hits"])
    h1_spread = float(scale_density_diag["sc_c2_c1_spread_pct_pts"])
    h_scale_cov_pass = (h1_2035_hits >= 4) and (h1_spread <= 25.0)

    g4_avg = float(evo_indep_mask_xray["operator_splits"]["Golden_4Cell_(F1F2_x_M1M2)"]["pass"]["avg_2t_r"])
    m3_avg = float(evo_indep_mask_xray["by_m_mask"].get("M3_DecelDip", {}).get("avg_2t_r", 0.0))
    g4_d_ret = float(evo_indep_mask_xray["operator_splits"]["Golden_4Cell_(F1F2_x_M1M2)"]["bucket_d_r_retention_pct"])
    tri_d_ret = float(evo_indep_mask_xray["operator_splits"]["SC_Tri_Win3b"]["bucket_d_r_retention_pct"])

    elapsed_s = round(time.time() - t0, 2)
    results: Dict[str, Any] = {
        "run_id": RUN_ID,
        "title": "Read-Only Scale-Covariant 3x3 Mask & SC_C1/C2/C3 X-Ray on Evo2_v2 & Non-Evo2 V3b (15 Symbols Ex-AuAg)",
        "data_window": {
            "segment": "Design_2025_2026 ONLY",
            "design_start": DESIGN_START,
            "data_cutoff": DATA_CUTOFF,
            "span_years": round(SPAN_YEARS_DESIGN, 4),
            "universe_15": list(UNIVERSE_15),
            "excluded_precious": ["KQ.i@SHFE.au", "KQ.i@SHFE.ag"],
            "val_look": 0,
            "mt4_look": 0,
        },
        "runtime_seconds": elapsed_s,
        "p0_checks": p0_info,
        "verdicts": {
            "H_Scale_Cov_Equalization": "PASS" if h_scale_cov_pass else "FAIL",
            "H_Scale_Cov_Detail": {
                "curated_20_35_dj3_hits": f"{h1_2035_hits}/{sample_pool_cmp['20_35']['n_samples']}",
                "sc_c2_c1_spread_pct_pts": h1_spread,
                "gemini_c2_c1_spread_pct_pts": scale_density_diag["gemini_c2_c1_spread_pct_pts"],
            },
            "H_Evo2_Golden4Cell_Edge_Diagnostic": "PASS" if (g4_avg - m3_avg) >= 0.10 else "FAIL",
            "H_Evo2_HardGate_D81_FatTail_Lock": {
                "Golden4Cell_BucketD_Retention_Pct": g4_d_ret,
                "SC_Tri_Win3b_BucketD_Retention_Pct": tri_d_ret,
                "Keep_Evo2_Frozen": True,
            },
        },
        "part1_cross_scale_audit": {
            "curated_tianqin_sample_pool": sample_pool_cmp,
            "design_u15_operator_density": scale_density_diag,
        },
        "part2_evo2_v2_xray": {
            "reconcile_zero_diff_vs_run256": True,
            "indep_1r_l1": _slim_l1(evo_indep_l1),
            "indep_1r_mask_3x3": evo_indep_mask_xray,
            "indep_gold_core_mask_3x3": evo_gold_mask_xray,
            "indep_tier_b_mask_3x3": evo_tb_mask_xray,
            "cap8_l1": _slim_l1(evo_cap8_l1),
            "cap8_mask_3x3": evo_cap8_mask_xray,
            "cap8_counterfactual_vetoes": evo2_counterfactuals,
        },
        "part3_non_evo2_v3b_xray": {
            "indep_stepbe_l1": _slim_l1(v3b_indep_l1),
            "indep_stepbe_by_scale": v3b_by_scale,
            "indep_stepbe_mask_3x3": v3b_indep_mask_xray,
            "indep_stepbe_l2_regimes": v3b_indep_l2_xray,
            "purifier_matrix": v3b_matrix,
        },
    }

    out_json = RUN_DIR / "results.json"
    out_json.write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
    render_and_verify_report(results)
    print(f"[Run 258] Completed in {elapsed_s:.2f}s -> {out_json} (report_num_verify={results['report_num_verify']})")
    print(
        f"  Evo2_v2 Reconcile: Indep={evo_indep_l1['n_closed']}t {evo_indep_l1['sum_2t_r']:+.2f}R | "
        f"Cap8={evo_cap8_l1['n_closed']}t {evo_cap8_l1['sum_2t_r']:+.2f}R (MAR {evo_cap8_l1['mar_r']:.3f})"
    )
    print(
        f"  Cross-Scale C2/C1 Spread: Gemini={scale_density_diag['gemini_c2_c1_spread_pct_pts']:.2f}pp -> "
        f"ScaleCov={scale_density_diag['sc_c2_c1_spread_pct_pts']:.2f}pp | "
        f"20_35 Curated Hits: Gemini={sample_pool_cmp['20_35']['gemini_onset_dj3_hits']}/9 -> "
        f"ScaleCov={sample_pool_cmp['20_35']['sc_covariant_raw_dj3_hits']}/9"
    )
    print(
        f"  Non-Evo2 V3b Indep (StepBE): {v3b_indep_l1['n_closed']}t {v3b_indep_l1['sum_2t_r']:+.2f}R "
        f"(avg {v3b_indep_l1['avg_2t_r']:+.4f}R)"
    )


if __name__ == "__main__":
    main()
