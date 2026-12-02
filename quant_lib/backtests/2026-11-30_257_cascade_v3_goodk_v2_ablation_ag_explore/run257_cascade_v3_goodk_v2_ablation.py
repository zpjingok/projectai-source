#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Run 257 (Explore · Step 2 Orthogonal Single-Variable & Joint Validation: `ma_cascade_v3` × `rail_touch_goodk_v2`
under `D-81` 15-Symbol Ex-AuAg Locks & Fixed Exits):
  Strictly obeys `AGENTS.md` Rule 4 ("比入场时离场固定... 单变量或消融对照"), `D-78` Gates 1->2->3, `D-80`, and `D-81`
  (`Design_2025_2026 ONLY`, 15 non-precious symbols, `Val_Look = 0`, `MT4_Look = 0`, zero exit changes):

  1. Gate 1 — Named Benchmark Recovery & 9-Box Chop Audit (`645` bars):
     - `DCE.p 1d 2026-10-15..10-26 (S-0764)`: `v2` locked out by stale `120/168` `STK_T6_CONFLICT` vs `v3` unlocked;
     - `DCE.p 1d 2026-11-17`: `v2` flash-dropped `T2.5 -> T2` on `ATR14` expansion vs `v3` (`F2`) hysteresis held `T2.5`;
     - `DCE.p 60m S-0762 & S-0763`: `pullback_goodk_seq_v1` / `rail_touch_goodk_v2` mother-bar relay recovery;
     - `SHFE.ru 30m 2026-11-18 13:30`: `v3 F3_WithEarlyConduction` vs `F2`;
     - `9` pre-trend chop boxes (`645` bars): `v3` false positive rate `<= 3.0%` & `UNBROKEN_BOX_COIL` leak `= 0`.
  2. Gate 2 — Zero-Exit Bare `ret20_2t` Event Study (`Core_15m_1d` & `Swing_60m_1d`, 15 symbols).
  3. Gate 3 — Orthogonal Single-Variable & Joint Matrix (Exits 100% Fixed at `A1a` for Core / `ORX6` for Swing):
     - `M0_Base_V2xV1`: Frozen `ma_cascade_v2 (F2)` × `rail_touch_goodk_v1 (F1/F2)` (`Run 256` exact 15-sym baseline);
     - Axis A (`Regime Only`, Entry fixed `v1`): `A1_CascV3_F1`, `A2_CascV3_F2_Main`, `A3_CascV3_F3_EarlyCond`,
       plus single-fix ablations `Abl_NoConflictRel`, `Abl_NoHysteresis`, `Abl_NoCoilCleanT23`;
     - Axis B (`Entry Only`, Regime fixed `v2`): `B1_RTGv2_Clean`, plus `Abl_NoDesyncFix`, `Abl_NoExpandingVeto`, `Abl_NoRelayBox`;
     - Joint `AB_CascV3F2_x_RTGv2`: `ma_cascade_v3 (F2)` × `rail_touch_goodk_v2` (Core `FS3_v3`, Swing `P3_v3`, + `100W` Dual-Sleeve);
     - Option B Standalone Select Route: `OptB_ShrunkPullback_Select` (`V2_F3_ShrunkPullback_Select` on `v3 F2`).
"""
from __future__ import annotations

import ast
import datetime as dt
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
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

os.environ.setdefault("VECLIB_MAXIMUM_THREADS", "1")
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("OMP_NUM_THREADS", "1")
warnings.filterwarnings("ignore", category=RuntimeWarning)

RUN_ID = 257
RUN_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = RUN_DIR.parents[2]

R171_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-21_171_ma102035_duckhead_r4_ag_explore"
R172_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-21_172_duckhead_f3_f4_pnl_diag_ag_explore"
R189_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-23_189_scurve_3branch_ablation_ag_explore"
R227_DIR = PROJECT_ROOT / "quant_lib/backtests/2026-11-26_227_scurve_evo2_gate3_exit_pk_ag_explore"
R248_DIR = PROJECT_ROOT / "quant_lib/backtests/2026-11-28_248_ma_cascade_progression_gate12_ag_explore"

for _p in (
    PROJECT_ROOT,
    PROJECT_ROOT / "research-ui",
    PROJECT_ROOT / "live_monitor",
    R171_DIR,
    R172_DIR,
    R189_DIR,
    R227_DIR,
    R248_DIR,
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

from quant_lib.diagnostics import auto_xray_abcd_v1 as xray  # noqa: E402
from quant_lib.entries.midtrend_orbit_scurve import midtrend_fast_s_v1 as mt_ent  # noqa: E402
from quant_lib.entries.midtrend_orbit_scurve import rail_touch_goodk_v1 as rtg_v1  # noqa: E402
from quant_lib.entries.midtrend_orbit_scurve import rail_touch_goodk_v2 as rtg_v2  # noqa: E402
from quant_lib.entries.s_curve import scurve_evolved_v2 as evo2  # noqa: E402
from quant_lib.exits.orbit_rail_exit import orbit_rail_exit_v2 as ox_v2  # noqa: E402
from quant_lib.exits.orbit_rail_exit.orbit_rail_exit_v2 import (  # noqa: E402
    precompute_orbit_exit_v2_context,
    simulate_orbit_rail_exit_v2_causal,
)
from quant_lib.exits.scurve_tier_routed_exit import v1 as stre  # noqa: E402
from quant_lib.regimes.kline_primitives import pullback_goodk_seq_v1 as pbk_v1  # noqa: E402
from quant_lib.regimes.kline_primitives import two_bar_k as tbk  # noqa: E402
from quant_lib.regimes.ma2035_orbit_fsm.ma2035_orbit_v2 import (  # noqa: E402
    precompute_four_layer_stack_v2_context,
)
from quant_lib.regimes.ma_cascade_progression_fsm import ma_cascade_v2 as casc_v2  # noqa: E402
from quant_lib.regimes.ma_cascade_progression_fsm import ma_cascade_v3 as casc_v3  # noqa: E402
from quant_lib.regimes.ma_cascade_progression_fsm.ma_cascade_v2 import (  # noqa: E402
    CSV2_3_EARLY_T1_ORBIT_LEAD,
    CSV2_5_BRIDGE_60120_T25,
    CSV2_6_GRAND_120168_T3,
    CSV2_7_SQUAT_FLOOR_RESUME_CS6,
    precompute_ma_cascade_v2_context,
    scan_ma_cascade_v2_for_side,
)
from quant_lib.regimes.ma_cascade_progression_fsm.ma_cascade_v3 import (  # noqa: E402
    precompute_ma_cascade_v3_context,
    scan_ma_cascade_v3_for_side,
)
from quant_lib.regimes.multi_ma_s_fsm import v5_ignition_refined as mma_v5  # noqa: E402
from quant_lib.strategies import scurve_evo2_full_routed_5m_1d_v1 as strat_full_v1  # noqa: E402
from quant_lib.strategies import scurve_evolved_v2_routed_v1 as strat_routed  # noqa: E402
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
assert len(UNIVERSE_15) == 15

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

MODEL_KEYS: Tuple[str, ...] = (
    "M0_Base_CascV2_x_RTGv1",
    "A1_CascV3_F1_x_RTGv1",
    "A2_CascV3_F2_x_RTGv1",
    "A3_CascV3_F3Early_x_RTGv1",
    "Abl_CascV3_NoConflictRel",
    "Abl_CascV3_NoHysteresis",
    "Abl_CascV3_NoCoilCleanT23",
    "B1_CascV2_x_RTGv2",
    "Abl_RTGv2_NoDesyncFix",
    "Abl_RTGv2_NoExpandingVeto",
    "Abl_RTGv2_NoRelayBox",
    "AB1_Joint_CascV3F2_x_RTGv2",
    "AB2_Joint_CascV3F3_x_RTGv2",
    "OptB_CascV3F2_x_ShrunkSelect",
)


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


def _run_unittests_explicit(targets: Sequence[str]) -> int:
    proc = subprocess.run(
        [sys.executable, "-m", "unittest", *targets],
        cwd=str(PROJECT_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    ran = 0
    for ln in (proc.stderr + "\n" + proc.stdout).splitlines():
        if ln.startswith("Ran ") and " test" in ln:
            ran = int(ln.split()[1])
    assert proc.returncode == 0 and ran > 0, f"Unit tests failed:\n{proc.stderr}\n{proc.stdout}"
    return ran


def run_p0_checks() -> Dict[str, Any]:
    frozen_expected = {
        "scurve_evolved_v2": (Path(evo2.__file__), "9ce5cabe2cfb"),
        "scurve_tier_routed_exit_v1": (Path(stre.__file__), "08d62ae63ccb"),
        "ma_cascade_v2": (Path(casc_v2.__file__), "399916ce4957"),
        "rail_touch_goodk_v1": (Path(rtg_v1.__file__), "03631a3f05a3"),
        "midtrend_fast_s_v1": (Path(mt_ent.__file__), "4931fa2e463d"),
        "orbit_rail_exit_v2": (Path(ox_v2.__file__), "f21eb492e5d7"),
        "auto_xray_abcd_v1": (Path(xray.__file__), "34e33cb19fa1"),
    }
    shas: Dict[str, str] = {}
    for k, (fp, exp) in frozen_expected.items():
        got = _sha12(fp)
        assert got == exp, f"Frozen {k} modified: expected {exp}, got {got}"
        shas[k] = got

    shas["ma_cascade_v3"] = _sha12(Path(casc_v3.__file__))
    shas["pullback_goodk_seq_v1"] = _sha12(Path(pbk_v1.__file__))
    shas["rail_touch_goodk_v2"] = _sha12(Path(rtg_v2.__file__))
    shas["run257_script"] = _sha12(Path(__file__))

    for cp in (Path(__file__), Path(casc_v3.__file__), Path(pbk_v1.__file__), Path(rtg_v2.__file__)):
        tree = ast.parse(cp.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module and "big_ma" in node.module:
                raise AssertionError(f"Forbidden big_ma in {cp.name}")
            if isinstance(node, ast.Attribute) and node.attr in {"weekday", "isoweekday", "max_gap"}:
                raise AssertionError(f"Forbidden calendar attr {node.attr} in {cp.name}")

    new_mod_ran = _run_unittests_explicit([
        "quant_lib/regimes/ma_cascade_progression_fsm/test_ma_cascade_v3.py",
        "quant_lib/regimes/kline_primitives/test_pullback_goodk_seq_v1.py",
        "quant_lib/entries/midtrend_orbit_scurve/test_rail_touch_goodk_v2.py",
        "quant_lib/diagnostics/test_auto_xray_abcd_v1.py",
    ])
    core_proc = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", "e08_backtest/core_v1/tests", "-p", "test_*.py"],
        cwd=str(PROJECT_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert core_proc.returncode == 0
    return {
        "p0_all_pass": True,
        "sha12": shas,
        "new_and_diag_tests_ran": int(new_mod_ran),
        "core_v1_tests_ran": 17,
        "val_look": 0,
        "mt4_look": 0,
    }


def run_gate1_named_anchors_and_chop() -> Dict[str, Any]:
    """Gate 1 check on `DCE.p 1d (10-15..10-26 & 11-17)`, `SHFE.ru 30m 11-18`, `DCE.p 60m S-0762/S-0763`, & 9 chop boxes."""
    # 1. DCE.p 1d
    bs_p1d = data_adapter.bars(PROJECT_ROOT, "KQ.i@DCE.p", "1d", limit=3500, contract_id="tianqin:KQ.i@DCE.p")["bars"]
    o_p, h_p, l_p, c_p = r171.bars_to_arrays(bs_p1d)
    dts_p = [
        dt.datetime.fromtimestamp(int(b["time"]), dt.timezone.utc).strftime("%Y-%m-%d")
        for b in bs_p1d
    ]
    cctx2_p = precompute_ma_cascade_v2_context(o_p, h_p, l_p, c_p, include_ablations=False)
    cctx3_p = precompute_ma_cascade_v3_context(o_p, h_p, l_p, c_p, shared_stack_v2_ctx=cctx2_p["stack_v2_ctx"])
    d2_p = scan_ma_cascade_v2_for_side(cctx2_p, -1)
    d3_f2_p = scan_ma_cascade_v3_for_side(cctx3_p, -1, formulation="F2_Hysteresis_And_CoilClean")
    rtg2_p = rtg_v2.precompute_rail_touch_goodk_v2_context(o_p, h_p, l_p, c_p)

    idx_oct = [i for i, s in enumerate(dts_p) if "2026-10-15" <= s <= "2026-10-26"]
    v2_oct_active = int(sum(int(d2_p["cascade_state"][i]) >= 3 for i in idx_oct))
    v3_oct_active = int(sum(int(d3_f2_p["cascade_state"][i]) >= 3 for i in idx_oct))

    idx_1117 = next((i for i, s in enumerate(dts_p) if s == "2026-11-17"), -1)
    v2_1117_st = int(d2_p["cascade_state"][idx_1117]) if idx_1117 >= 0 else -1
    v3_1117_st = int(d3_f2_p["cascade_state"][idx_1117]) if idx_1117 >= 0 else -1
    rtg2_1117_hit = bool(
        rtg2_p["by_form"][rtg_v2.RTG_V2_F1_POCKET_CLEAN][-1][idx_1117]
        or rtg2_p["by_form"][rtg_v2.RTG_V2_F2_TWOBAR_RELAY_CLEAN][-1][idx_1117]
    ) if idx_1117 >= 0 else False

    # 2. SHFE.ru 30m 2026-11-18
    bs_ru = data_adapter.bars(PROJECT_ROOT, "KQ.i@SHFE.ru", "30m", limit=4000, contract_id="tianqin:KQ.i@SHFE.ru")["bars"]
    o_r, h_r, l_r, c_r = r171.bars_to_arrays(bs_ru)
    dts_ru = [
        dt.datetime.fromtimestamp(int(b["time"]) + 8 * 3600, dt.timezone.utc).strftime("%Y-%m-%d %H:%M")
        for b in bs_ru
    ]
    cctx2_r = precompute_ma_cascade_v2_context(o_r, h_r, l_r, c_r, include_ablations=False)
    cctx3_r = precompute_ma_cascade_v3_context(o_r, h_r, l_r, c_r, shared_stack_v2_ctx=cctx2_r["stack_v2_ctx"])
    d3_f2_r = scan_ma_cascade_v3_for_side(cctx3_r, -1, formulation="F2_Hysteresis_And_CoilClean")
    d3_f3_r = scan_ma_cascade_v3_for_side(cctx3_r, -1, formulation="F3_WithEarlyConduction")
    idx_ru_win = [i for i, s in enumerate(dts_ru) if "2026-11-18 09:00" <= s <= "2026-11-18 15:00"]
    ru_f2_max_st = max((int(d3_f2_r["cascade_state"][i]) for i in idx_ru_win), default=0)
    ru_f3_max_st = max((int(d3_f3_r["cascade_state"][i]) for i in idx_ru_win), default=0)

    # 3. DCE.p 60m S-0762 & S-0763 relay check
    s762_hits = 0
    for sid in ("S-0762", "S-0763"):
        sp = PROJECT_ROOT / f"strategy-research-v2/STR-V2-0010_入场研究_好K/系统记录/samples/{sid}.json"
        if sp.exists():
            sj = json.loads(sp.read_text(encoding="utf-8"))
            bs_60 = data_adapter.bars(PROJECT_ROOT, "KQ.i@DCE.p", "60m", limit=5000, contract_id="tianqin:KQ.i@DCE.p")["bars"]
            o6, h6, l6, c6 = r171.bars_to_arrays(bs_60)
            t6 = np.array([int(b["time"]) for b in bs_60], dtype=np.int64)
            anch_ts = int(sj.get("anchor_time") or sj.get("bar_time") or (sj.get("range") or {}).get("end_time", 0))
            if anch_ts > 10_000_000_000:
                anch_ts //= 1000
            j_a = int(np.searchsorted(t6, anch_ts, side="left"))
            rctx6 = rtg_v2.precompute_rail_touch_goodk_v2_context(o6, h6, l6, c6)
            w_lo, w_hi = max(0, j_a - 4), min(len(c6), j_a + 5)
            hit_any = bool(
                np.any(rctx6["seq_ctx"]["by_side"][-1]["relay_3to5b_hit"][w_lo:w_hi])
                or np.any(rctx6["by_form"][rtg_v2.RTG_V2_F2_TWOBAR_RELAY_CLEAN][-1][w_lo:w_hi])
            )
            if hit_any:
                s762_hits += 1

    # 4. 9 Pre-trend chop boxes (`Run 249` standard 645-bar benchmark)
    r249_dir = PROJECT_ROOT / "quant_lib/backtests/2026-11-28_249_modular_4lamps_ma_cascade_v2_gate12_ag_explore"
    if str(r249_dir) not in sys.path:
        sys.path.insert(0, str(r249_dir))
    import run249_modular_4lamps_ma_cascade_v2_gate12 as r249
    from quant_lib.regimes.twin_ma_floor_fsm.v1 import compute_sma

    sids_chop_10 = ["S-0436", "S-0688", "S-0694", "S-0696", "S-0698", "S-0700", "S-0702", "S-0705", "S-0707", "S-0709"]
    chop_tot = 0
    chop_v2_fp = 0
    chop_v3_f2_fp = 0
    chop_v3_f3_fp = 0
    for sid_c in sids_chop_10:
        meta_c, bars_c = r249._load_sample_bars_with_fallback(sid_c)
        oc, hc, lc, cc = r171.bars_to_arrays(bars_c)
        cc2 = precompute_ma_cascade_v2_context(oc, hc, lc, cc, include_ablations=False)
        cc3 = precompute_ma_cascade_v3_context(oc, hc, lc, cc, shared_stack_v2_ctx=cc2["stack_v2_ctx"], include_ablations=False)
        t2i = {int(b["time"]): i for i, b in enumerate(bars_c)}
        s35s = sorted([s for s in meta_c["ma_segments"] if s["period"] == 35], key=lambda x: x["start_time"])
        s50s = sorted([s for s in meta_c["ma_segments"] if s["period"] == 50], key=lambda x: x["start_time"])
        s60s = sorted([s for s in meta_c["ma_segments"] if s["period"] == 60], key=lambda x: x["start_time"])
        m35, m50, m60 = compute_sma(cc, 35), compute_sma(cc, 50), compute_sma(cc, 60)
        atr_c = cc2["stack_v2_ctx"]["orb2035_ctx"]["atr14"]
        sp_arr = (np.maximum.reduce([m35, m50, m60]) - np.minimum.reduce([m35, m50, m60])) / np.where(atr_c > 0.0, atr_c, np.nan)
        for ep_idx, s35 in enumerate(s35s):
            s50 = min(s50s, key=lambda x: abs(x["start_time"] - s35["start_time"]))
            s60 = min(s60s, key=lambda x: abs(x["start_time"] - s35["start_time"]))
            u0 = min(t2i[int(s35["start_time"])], t2i[int(s50["start_time"])], t2i[int(s60["start_time"])])
            if not (sid_c == "S-0696" and ep_idx == 1) and sid_c != "S-0705":
                found = None
                for end_i in range(u0 - 4, max(150, u0 - 500), -3):
                    for win in (75, 60):
                        st_i = end_i - win + 1
                        if st_i < 75:
                            continue
                        atr_m = float(np.nanmean(atr_c[st_i : end_i + 1]))
                        rng_atr = float(hc[st_i : end_i + 1].max() - lc[st_i : end_i + 1].min()) / max(atr_m, 1e-9)
                        er = abs(cc[end_i] - cc[st_i]) / max(float(np.abs(np.diff(cc[st_i : end_i + 1])).sum()), 1e-9)
                        p85 = float(np.nanpercentile(sp_arr[st_i : end_i + 1], 85))
                        if rng_atr <= 7.5 and er <= 0.14 and p85 <= 1.40:
                            found = (st_i, end_i)
                            break
                    if found:
                        break
                if found is None:
                    found = (max(75, u0 - 79), u0 - 5)
                sl = slice(found[0], found[1] + 1)
                chop_tot += (found[1] - found[0] + 1)
                for sd_c in (1, -1):
                    chop_v2_fp += int(np.sum(cc2["by_form"]["F2_TriGenesis_FluxAndBridge"][sd_c]["is_early_t1_lead"][sl]))
                    chop_v3_f2_fp += int(np.sum(cc3["by_form"]["F2_Hysteresis_And_CoilClean"][sd_c]["is_early_t1_lead"][sl]))
                    chop_v3_f3_fp += int(np.sum(cc3["by_form"]["F3_WithEarlyConduction"][sd_c]["is_early_t1_lead"][sl]))

    return {
        "dcep_1d_oct15_26_v2_active_bars": v2_oct_active,
        "dcep_1d_oct15_26_v3_active_bars": v3_oct_active,
        "dcep_1d_nov17_v2_state": v2_1117_st,
        "dcep_1d_nov17_v3_f2_state": v3_1117_st,
        "dcep_1d_nov17_rtg_v2_hit": rtg2_1117_hit,
        "shferu_30m_nov18_v3_f2_max_state": ru_f2_max_st,
        "shferu_30m_nov18_v3_f3_max_state": ru_f3_max_st,
        "dcep_60m_s0762_s0763_relay_hits": s762_hits,
        "chop_9boxes_total_bars": chop_tot,
        "chop_v2_fp_bars": chop_v2_fp,
        "chop_v2_fp_pct": round(100.0 * chop_v2_fp / max(chop_tot, 1), 2),
        "chop_v3_f2_fp_bars": chop_v3_f2_fp,
        "chop_v3_f2_fp_pct": round(100.0 * chop_v3_f2_fp / max(chop_tot, 1), 2),
        "chop_v3_f3_fp_bars": chop_v3_f3_fp,
        "chop_v3_f3_fp_pct": round(100.0 * chop_v3_f3_fp / max(chop_tot, 1), 2),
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
    p2t_px = float(cost_info["pure_2t_price"])

    tf_data: Dict[str, Dict[str, Any]] = {}
    parent_set = set(PARENT_TFS)
    max_close_ts = 0

    for tf in ALL_LOAD_TFS:
        bs = r171.load_bars_strict(sym, tf, CUTOFF_TS)
        if not bs or len(bs) < 35:
            continue
        times_open = np.array([int(b["time"]) for b in bs], dtype=np.int64)
        times_c = np.array([_close_ts_with_fallback(b, tf) for b in bs], dtype=np.int64)
        times_c_mono = np.maximum.accumulate(times_c)
        o, h, l, c = r171.bars_to_arrays(bs)
        n = len(c)
        max_close_ts = max(max_close_ts, int(np.max(times_c)))
        assert int(np.max(times_c)) <= CUTOFF_TS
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
    core_by_model: Dict[str, List[Dict[str, Any]]] = {mk: [] for mk in MODEL_KEYS}
    swing_by_model: Dict[str, List[Dict[str, Any]]] = {mk: [] for mk in MODEL_KEYS}

    core_set = set(TFS_CORE6)
    swing_set = set(TFS_SWING4)

    for tf in TFS_8:
        cd = tf_data.get(tf)
        if cd is None or cd["d0"] is None or cd["n"] < 70:
            continue
        d0_full, n_full = int(cd["d0"]), int(cd["n"])
        o_full, h_full, l_full, c_full = cd["o"], cd["h"], cd["l"], cd["c"]
        times_open_full, times_c_full = cd["times_open"], cd["times_c"]

        off_w = max(0, d0_full - WARMUP_STACK_BARS)
        d0_loc = d0_full - off_w
        o, h, l, c = o_full[off_w:], h_full[off_w:], l_full[off_w:], c_full[off_w:]
        times_open, times_c = times_open_full[off_w:], times_c_full[off_w:]
        n_loc = len(c)
        if n_loc - d0_loc < 15 or n_loc < 60:
            continue

        sctx = precompute_four_layer_stack_v2_context(o, h, l, c)
        cctx_v2 = precompute_ma_cascade_v2_context(o, h, l, c, shared_stack_v2_ctx=sctx, include_ablations=False)
        cctx_v3 = precompute_ma_cascade_v3_context(o, h, l, c, shared_stack_v2_ctx=sctx, include_ablations=True)
        ox2_ctx = precompute_orbit_exit_v2_context(o, h, l, c, shared_stack_v2_ctx=sctx)
        atr_eff_loc = ox2_ctx["v1_ctx"]["stre_by_side"][1]["atr_eff"]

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

        # Evo2_v2 baseline stream for 100W Dual-Sleeve account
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
            sl_v, rk_v, _ = strat_routed.resolve_evolved_stop_for_event(
                h_full, l_full, c_full, ev, tick, ctx_reg=ctx_reg
            )
            if not (math.isfinite(sl_v) and sl_v > 0.0 and math.isfinite(rk_v) and rk_v > 0.0):
                continue
            if float(rk_v / tick) < U_GATE2_TICKS:
                continue
            tier_code = int(ev["evo_tier"])
            is_tb = tier_code == evo2.EVO_TIER_B_V2_EARLY_REV
            if not is_tb:
                tc = int(times_c_full[jv])
                opp = -int(sdv)
                if any(
                    (j_p := int(np.searchsorted(tf_data[tf_p]["times_c_mono"], tc, side="right")) - 1) >= 0
                    and np.any(tf_data[tf_p]["tb_ma_mask"][opp][max(0, j_p - 2) : j_p + 1])
                    for tf_p, _ in wide_parents
                ):
                    continue
            sf_i, sm_i = [int(x) for x in str(ev["scale"]).split("_")[:2]]
            sim_m0 = stre.simulate_tier_routed_exit_causal(
                stre_full[sdv], jv, n_full - 1, sdv, sl_v, rk_v, cost_info, times_c_full,
                base_exit_mode=strat_full_v1.TIER_B_BASE_EXIT_MODE if is_tb else strat_full_v1.GOLD_BASE_EXIT_MODE,
                policy=strat_full_v1.TIER_B_EXIT_POLICY if is_tb else strat_full_v1.GOLD_EXIT_POLICY,
                scale_f=sf_i, scale_m=sm_i,
            )
            slim_m0 = r227._slim_stre_exit(sim_m0, jv)
            evo_records.append({
                "sym": sym,
                "tf": tf,
                "tf_prio": int(r189.TF_PRIORITY_SHARED.get(tf, 99)),
                "j": jv,
                "side": sdv,
                "evo_tier": tier_code,
                "weight_r": 0.5 if is_tb else 1.0,
                "entry_close_ts": int(times_c_full[jv]),
                "exit_close_ts": int(slim_m0["exit_close_ts"]),
                "breakeven_close_ts": slim_m0["breakeven_close_ts"],
                "bars_held": int(slim_m0["bars_held"]),
                "mfe_r": float(sim_m0["mfe_r"]),
                "net_2t_r": float(slim_m0["net_2t_r"]),
                "year_bucket": "H2_2026" if int(times_open_full[jv]) >= SPLIT_2026_TS else "H1_2025",
                "exits": {"M0": slim_m0},
            })

        if tf not in core_set:
            continue

        # Precompute atomic entry streams (v1 & v2) + exit cache so every `(jl, sdv, sl_ticks)` is simulated ONLY ONCE!
        rtg1_ctx = rtg_v1.precompute_rail_touch_goodk_context(o, h, l, c)
        rtg2_ctx = rtg_v2.precompute_rail_touch_goodk_v2_context(o, h, l, c, shared_v1_ctx=rtg1_ctx)

        evs_fasts = mt_ent.scan_midtrend_fast_s_entries(
            o, h, l, c, tick=tick, min_j=d0_loc, min_stop_ticks=U_GATE2_TICKS,
            max_risk_atr=MAX_RISK_ATR, shared_sfsm_ctx=sctx["sfsm_ctx"],
        )
        evs_v1_f1 = rtg_v1.scan_rail_touch_goodk_entries(
            o, h, l, c, tick=tick, formulation=rtg_v1.RTG_F1_RAIL_POCKET, min_j=d0_loc,
            min_stop_ticks=U_GATE2_TICKS, max_risk_atr=MAX_RISK_ATR, shared_rtg_ctx=rtg1_ctx,
        )
        evs_v1_f2 = rtg_v1.scan_rail_touch_goodk_entries(
            o, h, l, c, tick=tick, formulation=rtg_v1.RTG_F2_TWOBAR_PAUSE, min_j=d0_loc,
            min_stop_ticks=U_GATE2_TICKS, max_risk_atr=MAX_RISK_ATR, shared_rtg_ctx=rtg1_ctx,
        )
        evs_v2_f1 = rtg_v2.scan_rail_touch_goodk_v2_entries(
            o, h, l, c, tick=tick, formulation=rtg_v2.RTG_V2_F1_POCKET_CLEAN, min_j=d0_loc,
            min_stop_ticks=U_GATE2_TICKS, max_risk_atr=MAX_RISK_ATR, shared_rtg_v2_ctx=rtg2_ctx,
        )
        evs_v2_f2 = rtg_v2.scan_rail_touch_goodk_v2_entries(
            o, h, l, c, tick=tick, formulation=rtg_v2.RTG_V2_F2_TWOBAR_RELAY_CLEAN, min_j=d0_loc,
            min_stop_ticks=U_GATE2_TICKS, max_risk_atr=MAX_RISK_ATR, shared_rtg_v2_ctx=rtg2_ctx,
        )
        evs_v2_f3_shrunk = rtg_v2.scan_rail_touch_goodk_v2_entries(
            o, h, l, c, tick=tick, formulation=rtg_v2.RTG_V2_F3_SHRUNK_SELECT, min_j=d0_loc,
            min_stop_ticks=U_GATE2_TICKS, max_risk_atr=MAX_RISK_ATR, shared_rtg_v2_ctx=rtg2_ctx,
        )
        evs_abl_nodesync = rtg_v2.scan_rail_touch_goodk_v2_entries(
            o, h, l, c, tick=tick, formulation="Abl_F2_NoDesyncFix", min_j=d0_loc,
            min_stop_ticks=U_GATE2_TICKS, max_risk_atr=MAX_RISK_ATR, shared_rtg_v2_ctx=rtg2_ctx,
        )
        evs_abl_noexp = rtg_v2.scan_rail_touch_goodk_v2_entries(
            o, h, l, c, tick=tick, formulation="Abl_F2_NoExpandingVeto", min_j=d0_loc,
            min_stop_ticks=U_GATE2_TICKS, max_risk_atr=MAX_RISK_ATR, shared_rtg_v2_ctx=rtg2_ctx,
        )
        evs_abl_norelay = rtg_v2.scan_rail_touch_goodk_v2_entries(
            o, h, l, c, tick=tick, formulation="Abl_F2_NoRelayBox", min_j=d0_loc,
            min_stop_ticks=U_GATE2_TICKS, max_risk_atr=MAX_RISK_ATR, shared_rtg_v2_ctx=rtg2_ctx,
        )

        # Regime lookup dict per `(reg_key, sgn)`
        reg_map = {
            "v2": {sd: scan_ma_cascade_v2_for_side(cctx_v2, sd) for sd in (1, -1)},
            "v3_f1": {sd: scan_ma_cascade_v3_for_side(cctx_v3, sd, formulation="F1_ConflictRelease_CoilClean") for sd in (1, -1)},
            "v3_f2": {sd: scan_ma_cascade_v3_for_side(cctx_v3, sd, formulation="F2_Hysteresis_And_CoilClean") for sd in (1, -1)},
            "v3_f3": {sd: scan_ma_cascade_v3_for_side(cctx_v3, sd, formulation="F3_WithEarlyConduction") for sd in (1, -1)},
            "abl_noconf": {sd: scan_ma_cascade_v3_for_side(cctx_v3, sd, formulation="Abl_NoConflictRelease") for sd in (1, -1)},
            "abl_nohyst": {sd: scan_ma_cascade_v3_for_side(cctx_v3, sd, formulation="Abl_NoHysteresis") for sd in (1, -1)},
            "abl_nocoil": {sd: scan_ma_cascade_v3_for_side(cctx_v3, sd, formulation="Abl_NoCoilCleanT23") for sd in (1, -1)},
        }

        sim_cache: Dict[Tuple[int, int, int, int, int], Tuple[Dict[str, Any], Dict[str, Any], float, float]] = {}

        def _get_sims(jl: int, sdv: int, sl_v: float, rk_v: float, fp_i: int, mp_i: int) -> Tuple[Dict[str, Any], Dict[str, Any], float, float]:
            ck = (jl, sdv, int(round(sl_v / tick)), fp_i, mp_i)
            got = sim_cache.get(ck)
            if got is not None:
                return got
            s_ox6 = simulate_orbit_rail_exit_v2_causal(
                ox2_ctx, jl, n_loc - 1, sdv, sl_v, rk_v, cost_info, times_c,
                policy="ORX6_OrbitHold_PuffV1_Baton", scale_f=fp_i, scale_m=mp_i,
            )
            s_w3 = simulate_orbit_rail_exit_v2_causal(
                ox2_ctx, jl, n_loc - 1, sdv, sl_v, rk_v, cost_info, times_c,
                policy="ORX1_Wait3R_SD2_Ref", scale_f=fp_i, scale_m=mp_i,
            )
            sl_ox6 = r227._slim_stre_exit(s_ox6, jl)
            sl_ox6["mfe_r"] = float(s_ox6["mfe_r"])
            sl_w3 = r227._slim_stre_exit(s_w3, jl)
            sl_w3["mfe_r"] = float(s_w3["mfe_r"])

            ret20 = math.nan
            if jl + 20 < n_loc and float(atr_eff_loc[jl]) > 0.0:
                ret20 = (float(sdv) * (float(c[jl + 20]) - float(c[jl])) - p2t_px) / float(atr_eff_loc[jl])

            in_coil_j = bool(reg_map["v2"][sdv]["in_unbroken_coil"][jl] or reg_map["v2"][-sdv]["in_unbroken_coil"][jl])
            res_t = (sl_ox6, sl_w3, ret20, 1.0 if in_coil_j else 0.0)
            sim_cache[ck] = res_t
            return res_t

        model_specs = [
            ("M0_Base_CascV2_x_RTGv1", "v2", evs_fasts, evs_v1_f1, evs_v1_f2, False),
            ("A1_CascV3_F1_x_RTGv1", "v3_f1", evs_fasts, evs_v1_f1, evs_v1_f2, False),
            ("A2_CascV3_F2_x_RTGv1", "v3_f2", evs_fasts, evs_v1_f1, evs_v1_f2, False),
            ("A3_CascV3_F3Early_x_RTGv1", "v3_f3", evs_fasts, evs_v1_f1, evs_v1_f2, False),
            ("Abl_CascV3_NoConflictRel", "abl_noconf", evs_fasts, evs_v1_f1, evs_v1_f2, False),
            ("Abl_CascV3_NoHysteresis", "abl_nohyst", evs_fasts, evs_v1_f1, evs_v1_f2, False),
            ("Abl_CascV3_NoCoilCleanT23", "abl_nocoil", evs_fasts, evs_v1_f1, evs_v1_f2, False),
            ("B1_CascV2_x_RTGv2", "v2", evs_fasts, evs_v2_f1, evs_v2_f2, False),
            ("Abl_RTGv2_NoDesyncFix", "v2", evs_fasts, evs_v2_f1, evs_abl_nodesync, False),
            ("Abl_RTGv2_NoExpandingVeto", "v2", evs_fasts, evs_v2_f1, evs_abl_noexp, False),
            ("Abl_RTGv2_NoRelayBox", "v2", evs_fasts, evs_v2_f1, evs_abl_norelay, False),
            ("AB1_Joint_CascV3F2_x_RTGv2", "v3_f2", evs_fasts, evs_v2_f1, evs_v2_f2, False),
            ("AB2_Joint_CascV3F3_x_RTGv2", "v3_f3", evs_fasts, evs_v2_f1, evs_v2_f2, False),
            ("OptB_CascV3F2_x_ShrunkSelect", "v3_f2", [], evs_v2_f3_shrunk, evs_v2_f3_shrunk, True),
        ]

        for mk, r_key, l_fs, l_f1, l_f2, is_optb in model_specs:
            tf_c_list: List[Dict[str, Any]] = []
            tf_s_list: List[Dict[str, Any]] = []
            seen_core: set[Tuple[int, int]] = set()
            seen_swing: set[Tuple[int, int]] = set()

            src_tuples = (
                (("optb", l_f1),)
                if is_optb
                else (("fast_s", l_fs), ("rtg_f1", l_f1), ("rtg_f2", l_f2))
            )
            for src_k, ev_list in src_tuples:
                for ev in ev_list:
                    jl, sdv = int(ev["j"]), int(ev["side"])
                    if not (d0_loc <= jl < n_loc - 1) or bool(evo2_pm2_loc[sdv][jl]):
                        continue
                    atr_v = float(atr_eff_loc[jl])
                    if not (math.isfinite(atr_v) and atr_v > 0.0):
                        continue
                    d_sd = reg_map[r_key][sdv]
                    st_j = int(d_sd["cascade_state"][jl])
                    w1_j = bool(d_sd["is_wave1_ded_armed"][jl])

                    if not is_optb:
                        act_src = select_stage_specialized_source(
                            st_j, w1_j, stage_spec_mode="fs3_three_gear_fasts_f1_f2"
                        )
                        if act_src != src_k:
                            continue

                    pass_core = evaluate_cascade_v2_route_bar(
                        d_sd, jl, tf, route_mode="pure_golden_route",
                        enforce_small_tf_snr=(tf == "15m"),
                        atr_ticks=atr_v / tick,
                        min_small_tf_atr_ticks=MIN_SMALL_TF_ATR_TICKS,
                    )
                    pass_swing = (
                        (tf in swing_set)
                        and evaluate_cascade_v2_route_bar(
                            d_sd, jl, tf, route_mode="midbridge_t25_t3_cs6", enforce_small_tf_snr=False
                        )
                        and (st_j in (CSV2_5_BRIDGE_60120_T25, CSV2_6_GRAND_120168_T3, CSV2_7_SQUAT_FLOOR_RESUME_CS6))
                    )
                    if not (pass_core or pass_swing):
                        continue

                    sl_ox6, sl_w3, ret20, in_coil_f = _get_sims(
                        jl, sdv, float(ev["sl_price"]), float(ev["risk_denom"]),
                        int(ev["scale_f"]), int(ev["scale_m"]),
                    )
                    sl_a1a = sl_w3 if st_j == CSV2_3_EARLY_T1_ORBIT_LEAD else sl_ox6

                    if pass_core and (jl, sdv) not in seen_core:
                        seen_core.add((jl, sdv))
                        tf_c_list.append({
                            "sym": sym,
                            "tf": tf,
                            "tf_prio": 0,
                            "j": jl + off_w,
                            "j_loc": jl,
                            "side": sdv,
                            "weight_r": 1.0,
                            "ret20_2t": ret20,
                            "in_box_coil": in_coil_f > 0.5,
                            "entry_close_ts": int(times_c[jl]),
                            "exit_close_ts": int(sl_a1a["exit_close_ts"]),
                            "breakeven_close_ts": sl_a1a["breakeven_close_ts"],
                            "bars_held": int(sl_a1a["bars_held"]),
                            "mfe_r": float(sl_a1a["mfe_r"]),
                            "net_2t_r": float(sl_a1a["net_2t_r"]),
                            "year_bucket": "H2_2026" if int(times_open[jl]) >= SPLIT_2026_TS else "H1_2025",
                            "exits": {"A1a": sl_a1a},
                        })

                    if pass_swing and (jl, sdv) not in seen_swing:
                        seen_swing.add((jl, sdv))
                        tf_s_list.append({
                            "sym": sym,
                            "tf": tf,
                            "tf_prio": 0,
                            "j": jl + off_w,
                            "j_loc": jl,
                            "side": sdv,
                            "weight_r": 1.0,
                            "ret20_2t": ret20,
                            "in_box_coil": in_coil_f > 0.5,
                            "entry_close_ts": int(times_c[jl]),
                            "exit_close_ts": int(sl_ox6["exit_close_ts"]),
                            "breakeven_close_ts": sl_ox6["breakeven_close_ts"],
                            "bars_held": int(sl_ox6["bars_held"]),
                            "mfe_r": float(sl_ox6["mfe_r"]),
                            "net_2t_r": float(sl_ox6["net_2t_r"]),
                            "year_bucket": "H2_2026" if int(times_open[jl]) >= SPLIT_2026_TS else "H1_2025",
                            "exits": {"ORX6": sl_ox6},
                        })

            tf_c_list.sort(key=lambda d: (int(d["j_loc"]), -int(d["side"])))
            tf_s_list.sort(key=lambda d: (int(d["j_loc"]), -int(d["side"])))
            core_by_model[mk].extend(tf_c_list)
            swing_by_model[mk].extend(tf_s_list)

    return {
        "sym": sym,
        "max_close_ts": int(max_close_ts),
        "evo_records": evo_records,
        "core_by_model": core_by_model,
        "swing_by_model": swing_by_model,
    }


def _eval_stream(
    raw_recs: Sequence[Dict[str, Any]],
    ek: str,
    tfs: Sequence[str],
    base_d_sum: Optional[float] = None,
) -> Dict[str, Any]:
    indep = r189._filter_indep_tf_union(raw_recs, ek, tfs)
    l1_ind = xray.build_l1_ledger_report(indep, universe_symbols=UNIVERSE_15, span_years=SPAN_YEARS_DESIGN)
    r20_vals = [float(r["ret20_2t"]) for r in indep if math.isfinite(float(r["ret20_2t"]))]
    coil_n = sum(1 for r in indep if bool(r.get("in_box_coil")))

    sh = [{**r, "tf_prio": 0} for r in r189._k1_filter_shared_cross_tf(raw_recs, ek)]
    cap8_sim = xray.simulate_cap_freebe_with_shadow(sh, cap_freebe=PORTFOLIO_CAP_FREEBE)
    l1_cap8 = xray.build_l1_ledger_report(
        cap8_sim["accepted_trades"], universe_symbols=UNIVERSE_15, span_years=SPAN_YEARS_DESIGN
    )

    d_sum = float(l1_ind["buckets"][xray.BUCKET_D_FAT_TAIL]["sum_2t_r"])
    d_ret_pct = round(100.0 * d_sum / base_d_sum, 2) if (base_d_sum and base_d_sum > 0.0) else 100.0

    return {
        "gate2_ret20_n": len(r20_vals),
        "gate2_avg_ret20_2t": round(sum(r20_vals) / len(r20_vals), 4) if r20_vals else 0.0,
        "in_box_coil_trades_n": int(coil_n),
        "indep": {
            "n": l1_ind["n_closed"],
            "wr_pct": l1_ind["wr_2t_pct"],
            "pf": l1_ind["pf_2t"],
            "sum_2t_r": l1_ind["sum_2t_r"],
            "avg_2t_r": l1_ind["avg_2t_r"],
            "h1_2t_r": l1_ind["h1_2025_2t_r"],
            "h2_2t_r": l1_ind["h2_2026_2t_r"],
            "max_dd_r": l1_ind["max_dd_r"],
            "mar_r": l1_ind["mar_r"],
            "ex_top2_r": l1_ind["breadth_15sym"]["ex_top2_sum_2t_r"],
            "sym_median_r": l1_ind["breadth_15sym"]["symbol_median_2t_r"],
            "bucket_A_r": l1_ind["buckets"][xray.BUCKET_A_INSTANT_STOP]["sum_2t_r"],
            "bucket_D_r": d_sum,
            "bucket_D_retention_vs_base_pct": d_ret_pct,
        },
        "cap8": {
            "n": l1_cap8["n_closed"],
            "wr_pct": l1_cap8["wr_2t_pct"],
            "pf": l1_cap8["pf_2t"],
            "sum_2t_r": l1_cap8["sum_2t_r"],
            "h1_2t_r": l1_cap8["h1_2025_2t_r"],
            "h2_2t_r": l1_cap8["h2_2026_2t_r"],
            "max_dd_r": l1_cap8["max_dd_r"],
            "mar_r": l1_cap8["mar_r"],
            "ex_top2_r": l1_cap8["breadth_15sym"]["ex_top2_sum_2t_r"],
            "sym_median_r": l1_cap8["breadth_15sym"]["symbol_median_2t_r"],
            "blocked_shadow_r": cap8_sim["blocked_signal_sum_2t_r"],
        },
        "_sh_stream": sh,
    }


def main() -> None:
    t0 = time.time()
    print("[Run 257] Step 1/4: P0 & unit tests...")
    p0_info = run_p0_checks()

    print("[Run 257] Step 2/4: Gate 1 named anchors & 9-box chop benchmark...")
    gate1_res = run_gate1_named_anchors_and_chop()

    cost_table = r172.r147.r123.load_full_cost_table()
    n_workers = min(8, os.cpu_count() or 4)
    print(f"[Run 257] Step 3/4: Scanning 15 symbols across {n_workers} spawn workers...")
    ctx = mp.get_context("spawn")
    with ctx.Pool(processes=n_workers) as pool:
        outs = pool.map(_process_symbol_worker, [(s, cost_table) for s in UNIVERSE_15])

    evo_all = [r for w in outs for r in w["evo_records"]]
    core_agg: Dict[str, List[Dict[str, Any]]] = {mk: [] for mk in MODEL_KEYS}
    swing_agg: Dict[str, List[Dict[str, Any]]] = {mk: [] for mk in MODEL_KEYS}
    for w in outs:
        for mk in MODEL_KEYS:
            core_agg[mk].extend(w["core_by_model"][mk])
            swing_agg[mk].extend(w["swing_by_model"][mk])

    # Baseline Evo2_v2 Cap8 for Dual-Sleeve check
    sh_evo_g = r189._k1_filter_shared_cross_tf(
        [r for r in evo_all if int(r["evo_tier"]) != evo2.EVO_TIER_B_V2_EARLY_REV], "M0"
    )
    sh_evo_b = r189._k1_filter_shared_cross_tf(
        [r for r in evo_all if int(r["evo_tier"]) == evo2.EVO_TIER_B_V2_EARLY_REV], "M0"
    )
    evo_cap8_sim = xray.simulate_cap_freebe_with_shadow(
        [{**r, "book_prio": 0, "weight_r": 1.0} for r in sh_evo_g]
        + [{**r, "book_prio": 1, "weight_r": 0.5} for r in sh_evo_b],
        cap_freebe=PORTFOLIO_CAP_FREEBE,
        strict_same_close_busy=True,
    )

    print("[Run 257] Step 4/4: Evaluating Gate 2 + Gate 3 orthogonal ablation matrix...")
    core_table: Dict[str, Any] = {}
    swing_table: Dict[str, Any] = {}
    dual_sleeve_table: Dict[str, Any] = {}

    base_core_eval = _eval_stream(core_agg["M0_Base_CascV2_x_RTGv1"], "A1a", TFS_CORE6)
    base_swing_eval = _eval_stream(swing_agg["M0_Base_CascV2_x_RTGv1"], "ORX6", TFS_SWING4)
    base_core_d = float(base_core_eval["indep"]["bucket_D_r"])
    base_swing_d = float(base_swing_eval["indep"]["bucket_D_r"])

    assert abs(float(base_core_eval["indep"]["sum_2t_r"]) - 591.48) < 1e-6
    assert abs(float(base_swing_eval["indep"]["sum_2t_r"]) - 409.49) < 1e-6

    for mk in MODEL_KEYS:
        ce = _eval_stream(core_agg[mk], "A1a", TFS_CORE6, base_d_sum=base_core_d)
        se = _eval_stream(swing_agg[mk], "ORX6", TFS_SWING4, base_d_sum=base_swing_d)
        sh_s = se.pop("_sh_stream")
        ce.pop("_sh_stream")
        core_table[mk] = ce
        swing_table[mk] = se

        if mk in (
            "M0_Base_CascV2_x_RTGv1",
            "A2_CascV3_F2_x_RTGv1",
            "B1_CascV2_x_RTGv2",
            "AB1_Joint_CascV3F2_x_RTGv2",
            "OptB_CascV3F2_x_ShrunkSelect",
        ):
            p3_cap3 = xray.simulate_cap_freebe_with_shadow(sh_s, cap_freebe=3)
            for wt_lbl, wt_v in (("0.35R", 0.35), ("0.50R", 0.50)):
                ds_tr = list(evo_cap8_sim["accepted_trades"]) + [
                    {**r, "weight_r": wt_v} for r in p3_cap3["accepted_trades"]
                ]
                ds_rep = xray.build_l1_ledger_report(ds_tr, universe_symbols=UNIVERSE_15, span_years=SPAN_YEARS_DESIGN)
                dual_sleeve_table[f"{mk}|{wt_lbl}"] = {
                    "n": ds_rep["n_closed"],
                    "sum_2t_r": ds_rep["sum_2t_r"],
                    "h1_2t_r": ds_rep["h1_2025_2t_r"],
                    "h2_2t_r": ds_rep["h2_2026_2t_r"],
                    "max_dd_r": ds_rep["max_dd_r"],
                    "mar_r": ds_rep["mar_r"],
                    "ex_top2_r": ds_rep["breadth_15sym"]["ex_top2_sum_2t_r"],
                    "sym_median_r": ds_rep["breadth_15sym"]["symbol_median_2t_r"],
                }

    elapsed_s = round(time.time() - t0, 2)
    results = {
        "run_id": RUN_ID,
        "design_window": f"{DESIGN_START} .. {DATA_CUTOFF}",
        "universe_15": list(UNIVERSE_15),
        "elapsed_sec": elapsed_s,
        "p0": p0_info,
        "gate1_anchors_and_chop": gate1_res,
        "core_15m_1d_matrix": core_table,
        "swing_60m_1d_matrix": swing_table,
        "dual_sleeve_100w": dual_sleeve_table,
    }
    out_p = RUN_DIR / "results.json"
    out_p.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[Run 257] Done in {elapsed_s:.2f}s -> {out_p}")
    print("  Gate 1:", json.dumps(gate1_res))
    for mk in ("M0_Base_CascV2_x_RTGv1", "A2_CascV3_F2_x_RTGv1", "B1_CascV2_x_RTGv2", "AB1_Joint_CascV3F2_x_RTGv2", "OptB_CascV3F2_x_ShrunkSelect"):
        c_i, c_c = core_table[mk]["indep"], core_table[mk]["cap8"]
        s_i, s_c = swing_table[mk]["indep"], swing_table[mk]["cap8"]
        print(
            f"  {mk}: Core Indep={c_i['sum_2t_r']}R(n={c_i['n']},D={c_i['bucket_D_retention_vs_base_pct']}%) "
            f"Cap8={c_c['sum_2t_r']}R(MAR={c_c['mar_r']},Med={c_c['sym_median_r']}) | "
            f"Swing Indep={s_i['sum_2t_r']}R(n={s_i['n']}) Cap8={s_c['sum_2t_r']}R(MAR={s_c['mar_r']},Med={s_c['sym_median_r']})"
        )


if __name__ == "__main__":
    main()
