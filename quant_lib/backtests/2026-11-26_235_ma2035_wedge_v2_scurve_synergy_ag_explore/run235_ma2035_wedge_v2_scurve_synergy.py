#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Run 235 (Explore · `ma2035_wedge_pullback` v2 Evolution + S-Curve Synergy & Standalone Entry):
  Evaluates the two structural evolutions discovered across the 19 `STR-V2-0012` benchmark samples:
    1. Impulse Re-Arm (`WAIT_REARM` instead of permanent `CONSUMED` deadlock -> rescues `S-0494`, `S-0604`);
    2. Opposite-Color Candle Confirm Hold (`V2B_Rearm_DirCandleHold` -> locks `S-0744 dj=0`);
    3. Relaxed Second-Wave Pinch Control (`V2C_Rearm_SmoothPinch` -> covers `S-0736`).

  Pre-Registered Hypotheses & Failure Criteria (`Design_2025_2026 ONLY`, `Val_Look=0, MT4_Look=0`):
    - Scope: Domestic 15 main contracts x 9 standard TFs (`5m..2d`) + separate `3m` diag table;
      `1,000,000 RMB` (`1R = 5,000 RMB = 0.5%`), `U_Gate2 >= 8t`, unified `t_pk..j +- 1t` stop,
      dual costs (`D-57` & `2t`), 20-seed per-(sym, tf, side) RS controls, D-70 attribution.
    - H1 (`v2` evolution gain): `V2A` or `V2B` reaches >=17/19 benchmark recall (incl. `S-0731@120m`), and
      beats `v1_W2` on `All_9TF` & `Swing_60m_1d` net 2t R, Eq15%, and Δ vs RS with H1>0 & H2>0.
      Fail if net 2t R <= v1_W2 or either half-year turns negative.
    - H2 (Regime / S-Curve synergy): Adding S1/Macro/SC-Stack context on `5m..60m` raises win rate and
      lifts Avg 2t R by >= +0.08R/t vs ungated Base with `Kept AvgR > Vetoed AvgR + 0.10R` in H1 & H2.
      Fail if Kept AvgR <= Base + 0.03R or Vetoed AvgR >= Kept AvgR.
    - H3 (`Evo2` SplitBook portfolio vs Standalone): Adding deduplicated Wedge v2 (`60m..1d` or M5-gated)
      as a 3rd sub-book to frozen `Evo2_G4 SplitBook Cap_FreeBE=8` adds >= +15R net 2t R without hurting Eq15%.
      Fail if Eq15% degrades under `ShK1`/`Cap8`.

Usage:
    .venv/bin/python quant_lib/backtests/2026-11-26_235_ma2035_wedge_v2_scurve_synergy_ag_explore/run235_ma2035_wedge_v2_scurve_synergy.py
"""
from __future__ import annotations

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
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Sequence, Tuple

for _env_k in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "VECLIB_MAXIMUM_THREADS"):
    os.environ.setdefault(_env_k, "1")

import numpy as np

warnings.filterwarnings("ignore", category=RuntimeWarning)

RUN_ID = 235
RUN_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = RUN_DIR.parents[2]

R171_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-21_171_ma102035_duckhead_r4_ag_explore"
R172_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-21_172_duckhead_f3_f4_pnl_diag_ag_explore"
R189_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-23_189_scurve_3branch_ablation_ag_explore"
R222_DIR = PROJECT_ROOT / "quant_lib/backtests/2026-11-25_222_v3_c8_s0584_rescue_and_c2_exits_ag_explore"
R227_DIR = PROJECT_ROOT / "quant_lib/backtests/2026-11-26_227_scurve_evo2_gate3_exit_pk_ag_explore"

for _p in (PROJECT_ROOT, PROJECT_ROOT / "research-ui", PROJECT_ROOT / "live_monitor", R171_DIR, R172_DIR, R189_DIR, R222_DIR, R227_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from e08_backtest.core_v1.report import build_core_manifest, verify_report_numbers_in_json  # noqa: E402
from live_monitor.incubator.runner import _strict_close_ts  # noqa: E402
import run171_ma102035_duckhead_r4_explore as r171  # noqa: E402
import run172_duckhead_f3_f4_pnl_diag_explore as r172  # noqa: E402
import run189_scurve_3branch_ablation_explore as r189  # noqa: E402
import run227_scurve_evo2_gate3_exit_pk as r227  # noqa: E402

from quant_lib.entries.ma2035_wedge_pullback import v1 as wedge_v1, v2 as wedge_v2  # noqa: E402
from quant_lib.entries.s_curve import scurve_evolved_v2 as evo2, v2_dual_track_engine as eng2  # noqa: E402
from quant_lib.exits.scurve_tier_routed_exit import v1 as stre  # noqa: E402
from quant_lib.regimes.big_ma_background import v1 as bmv1, v2 as bmv2  # noqa: E402
from quant_lib.regimes.ma_primitives import arc as mp_arc, precompute_ma_primitives_context  # noqa: E402
from quant_lib.regimes.macro_context_fsm import v1 as mcf  # noqa: E402
from quant_lib.regimes.multi_ma_s_fsm import v4 as mma_v4, v5_ignition_refined as mma_v5  # noqa: E402
from quant_lib.regimes.single_ma_s_fsm import v1 as sfsm  # noqa: E402
from quant_lib.strategies import scurve_evo2_full_routed_5m_1d_v1 as strat_full, scurve_evolved_v2_routed_v1 as strat_routed  # noqa: E402

DATA_CUTOFF = r189.DATA_CUTOFF
CUTOFF_TS = r189.CUTOFF_TS
DESIGN_START = r189.DESIGN_START
DESIGN_START_TS = r189.DESIGN_START_TS
SPLIT_2026_TS = r189.SPLIT_2026_TS

ALL_TFS: Tuple[str, ...] = r189.ALL_TFS  # 5m..2d (9 TFs)
FOCUS_TFS: Tuple[str, ...] = tuple(r189.FOCUS_TFS)  # 5m..120m
SWING_TFS: Tuple[str, ...] = ("60m", "120m", "240m", "1d")
MACRO_TFS: Tuple[str, ...] = ("240m", "1d", "2d")
TFS_8: Tuple[str, ...] = ("5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d")
TFS_5M_60M: Tuple[str, ...] = ("5m", "10m", "15m", "30m", "60m")
DIAG_TFS: Tuple[str, ...] = ALL_TFS + ("3m",)

UNIVERSE_15: Tuple[str, ...] = tuple(r189.UNIVERSE_15)
U_GATE2_TICKS = float(r189.U_GATE2_TICKS)
N_RS_SEEDS = 20
PORTFOLIO_CAP_FREEBE = 8
S1_APPLICABLE_TFS = {"5m", "10m", "15m", "30m", "60m"}

WEDGE_MODELS: Tuple[str, ...] = (
    "v1_W2",
    "v1_AllowRepeat",
    "V2A_ImpulseRearm_DualJaw",
    "V2B_Rearm_DirCandleHold",
    "V2C_Rearm_SmoothPinch",
)
PRIMARY_EXITS: Tuple[str, ...] = ("StepBE_No48", "Wait3R_No48", "Wait3R_SD2")

GATE_POLICIES: Tuple[str, ...] = (
    "M0_Raw",
    "M1_S1_NoChopPB",
    "M2_Macro_NoEdgeChase",
    "M3a_SCStack_5_60m",
    "M3b_SCStack_AllTF",
    "M4a_CoTrigger_Evo2",
    "M4b_PostSCurveRelay",
    "M4c_SFSM35_Impulse",
    "M5_Combo_S1_SCStack",
)

BENCHMARK_19: Tuple[str, ...] = (
    "S-0494", "S-0604", "S-0664", "S-0665", "S-0666", "S-0667", "S-0669",
    "S-0673", "S-0686", "S-0715", "S-0718", "S-0731", "S-0735", "S-0736",
    "S-0741", "S-0742", "S-0744", "S-0746", "S-0751",
)


def _sha12(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()[:12]


def _run_unittest(args: Sequence[str]) -> int:
    proc = subprocess.run(
        [sys.executable, "-m", "unittest", *args],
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
    assert proc.returncode == 0 and ran > 0, f"Unit test failed {args}:\n{proc.stderr}\n{proc.stdout}"
    return int(ran)


def run_p0_checks() -> Dict[str, Any]:
    expected = {
        "wedge_v1": (Path(wedge_v1.__file__), "620b82b54510"),
        "v2_engine": (Path(eng2.__file__), "ab137549843c"),
        "evo2": (Path(evo2.__file__), "9ce5cabe2cfb"),
        "stre_v1": (Path(stre.__file__), "08d62ae63ccb"),
        "bm_v1": (Path(bmv1.__file__), "f6eda87ebc71"),
        "bm_v2": (Path(bmv2.__file__), "94bdb67635f0"),
        "macro_ctx_v1": (Path(mcf.__file__), "29ea7cb501ad"),
        "sfsm_v1": (Path(sfsm.__file__), "eb60a34b80cd"),
        "arc_v1": (Path(mp_arc.__file__), "1f2417721a06"),
    }
    shas: Dict[str, str] = {}
    for name, (fpath, exp_sha) in expected.items():
        got = _sha12(fpath)
        assert got == exp_sha, f"Frozen {name} modified: expected {exp_sha}, got {got}"
        shas[name] = got
    shas["wedge_v2"] = _sha12(Path(wedge_v2.__file__))
    shas["run235_script"] = _sha12(Path(__file__))

    core_ran = _run_unittest(["discover", "-s", "e08_backtest/core_v1/tests", "-p", "test_*.py"])
    w1_ran = _run_unittest(["quant_lib/entries/ma2035_wedge_pullback/test_v1.py"])
    w2_ran = _run_unittest(["quant_lib/entries/ma2035_wedge_pullback/test_v2.py"])

    return {
        "p0_all_pass": True,
        "sha12": shas,
        "unit_tests": {
            "core_v1": core_ran,
            "wedge_test_v1": w1_ran,
            "wedge_test_v2": w2_ran,
        },
    }


def _audit_19_benchmark_samples() -> List[Dict[str, Any]]:
    """Verify 19 STR-V2-0012 frozen snapshots across v1, V2A, V2B, V2C, and Evo2."""
    sdir = next((PROJECT_ROOT / "strategy-research-v2").glob("STR-V2-0012*")) / "系统记录/samples"
    obj_dir = PROJECT_ROOT / "strategy-research-v2/_objects/datasets/v1/sha256"
    rows: List[Dict[str, Any]] = []

    for sid in BENCHMARK_19:
        d = json.loads((sdir / f"{sid}.json").read_text(encoding="utf-8"))
        cid, tf, direc = d["contract_id"], d["timeframe"], d["direction"]
        side = 1 if direc == "long" else -1
        snap = json.loads((PROJECT_ROOT / d["snapshot_path"]).read_text(encoding="utf-8"))
        with gzip.open(obj_dir / f"{snap['sha256']}.json.gz", "rt", encoding="utf-8") as f:
            bars = json.load(f)["bars"]

        # For S-0731 (annotated on 15m MA168/300), also test isomorphic native 120m (MA20/35)
        scan_tf = "120m" if sid == "S-0731" else tf
        if sid == "S-0731":
            sym = cid.split(":", 1)[1]
            bars = r171.load_bars_strict(sym, "120m", CUTOFF_TS + 86400 * 10)

        ts = np.array([int(b["time"]) for b in bars], dtype=np.int64)
        segs = d.get("ma_segments") or []
        t_s = [int(s["start_time"]) for s in segs if s.get("start_time")]
        t_e = [int(s.get("pre_judgment_end_time") or s["end_time"]) for s in segs if (s.get("pre_judgment_end_time") or s.get("end_time"))]
        if d.get("main_judgment_time"):
            t_s.append(int(d["main_judgment_time"]))
            t_e.append(int(d["main_judgment_time"]))
        idx0 = int(np.argmin(np.abs(ts - min(t_s))))
        idx1 = int(np.argmin(np.abs(ts - max(t_e))))
        cut0 = max(0, idx0 - 450)
        cut1 = min(len(bars), idx1 + 20)
        sub = bars[cut0:cut1]
        sub_ts = ts[cut0:cut1]
        j0, j1 = idx0 - cut0, idx1 - cut0

        o = np.array([float(b["open"]) for b in sub], dtype=np.float64)
        h = np.array([float(b["high"]) for b in sub], dtype=np.float64)
        l = np.array([float(b["low"]) for b in sub], dtype=np.float64)
        c = np.array([float(b["close"]) for b in sub], dtype=np.float64)
        ctx = precompute_ma_primitives_context(o, h, l, c, periods=(3, 5, 20, 35))

        def _hit(hlist: Sequence[Dict[str, Any]]) -> Tuple[bool, str]:
            in_w = [x for x in hlist if (j0 - 3) <= int(x["j"]) <= (j1 + 2)]
            if not in_w:
                return False, "MISS"
            last = in_w[-1]
            wn = last.get("wave_num", 1)
            return True, f"HIT(w{wn})"

        v1_ok, v1_lbl = _hit(wedge_v1.scan_wedge_pullback(ctx, variant="W2_DualForwardJaw", side=side))
        va_ok, va_lbl = _hit(wedge_v2.scan_wedge_pullback_v2(ctx, variant="V2A_ImpulseRearm_DualJaw", side=side))
        vb_ok, vb_lbl = _hit(wedge_v2.scan_wedge_pullback_v2(ctx, variant="V2B_Rearm_DirCandleHold", side=side))
        vc_ok, vc_lbl = _hit(wedge_v2.scan_wedge_pullback_v2(ctx, variant="V2C_Rearm_SmoothPinch", side=side))

        evo = evo2.scan_scurve_evolved_v2(o, h, l, c, times=sub_ts, mode="full_ab_it")
        evo_in = [x for x in evo["events"] if x["side"] == side and (j0 - 3) <= int(x["j"]) <= (j1 + 2)]
        evo_lbl = evo_in[-1]["evo_tier_name"][:6] if evo_in else "MISS"

        rows.append({
            "sample_id": f"STR-V2-0012/{sid}",
            "contract": cid,
            "tf": f"{tf}" + ("->120m" if sid == "S-0731" else ""),
            "dir": direc,
            "v1_W2": v1_ok, "v1_lbl": v1_lbl,
            "V2A": va_ok, "V2A_lbl": va_lbl,
            "V2B": vb_ok, "V2B_lbl": vb_lbl,
            "V2C": vc_ok, "V2C_lbl": vc_lbl,
            "Evo2_lbl": evo_lbl,
            "slice_tag": "MT4_OR_POST" if ("mt4:" in cid or int(sub_ts[min(j1, len(sub_ts)-1)]) > CUTOFF_TS) else "PRE_CUTOFF",
        })
    return rows


def _sim_three_exits_cached(
    five_cache: Dict[Tuple[int, int, int, int], Dict[str, Dict[str, Any]]],
    three_cache: Dict[Tuple[int, int, int, int], Dict[str, Dict[str, Any]]],
    stre_by_side: Dict[int, Dict[str, Any]],
    o: np.ndarray,
    h: np.ndarray,
    l: np.ndarray,
    c: np.ndarray,
    ch: Dict[str, Any],
    times_c: np.ndarray,
    dummy_false: np.ndarray,
    cost_info: Dict[str, float],
    j: int,
    sd: int,
    sl_eff: float,
    risk: float,
) -> Dict[str, Dict[str, Any]]:
    ck = (int(j), int(sd), int(round(sl_eff * 1e4)), int(round(risk * 1e4)))
    hit = three_cache.get(ck)
    if hit is not None:
        return hit

    ex_std = r189._sim_five_exits_cached(
        five_cache, o, h, l, c, ch, times_c, dummy_false, cost_info, j, sd, sl_eff, risk
    )
    # Also simulate Wait3R_SD2 (`scurve_tier_routed_exit/v1`, scale_f=10, scale_m=20)
    r_sd2 = stre.simulate_tier_routed_exit_causal(
        stre_by_side[sd], j, len(c) - 1, sd, sl_eff, risk, cost_info, times_c,
        base_exit_mode="Wait3R_No48", policy="SD2_StallDiv_Ratchet", scale_f=10, scale_m=20,
    )
    out = {
        "StepBE_No48": {
            "exit_close_ts": int(ex_std["StepBE_No48"]["exit_close_ts"]),
            "breakeven_close_ts": ex_std["StepBE_No48"]["breakeven_close_ts"],
            "gross_r": float(ex_std["StepBE_No48"]["gross_r"]),
            "net_d57_r": float(ex_std["StepBE_No48"]["net_d57_r"]),
            "net_2t_r": float(ex_std["StepBE_No48"]["net_2t_r"]),
        },
        "Wait3R_No48": {
            "exit_close_ts": int(ex_std["Wait3R_No48"]["exit_close_ts"]),
            "breakeven_close_ts": ex_std["Wait3R_No48"]["breakeven_close_ts"],
            "gross_r": float(ex_std["Wait3R_No48"]["gross_r"]),
            "net_d57_r": float(ex_std["Wait3R_No48"]["net_d57_r"]),
            "net_2t_r": float(ex_std["Wait3R_No48"]["net_2t_r"]),
        },
        "Wait3R_SD2": {
            "exit_close_ts": int(r_sd2["exit_close_ts"]),
            "breakeven_close_ts": r_sd2["breakeven_close_ts"],
            "gross_r": float(r_sd2["gross_r"]),
            "net_d57_r": float(r_sd2["net_d57_r"]),
            "net_2t_r": float(r_sd2["net_2t_r"]),
        },
    }
    three_cache[ck] = out
    return out


def _classify_macro_pos(ch: Dict[str, Any], j: int, sd: int) -> str:
    ma35 = ch["ma"][35][j]
    ma60 = ch["ma"][60][j]
    ma60_prev = ch["ma"][60][j - 1] if j > 0 else np.nan
    ma120 = ch["ma"][120][j]
    if np.isfinite(ma60) and np.isfinite(ma120) and np.isfinite(ma60_prev):
        if sd * (ma60 - ma120) > 0.0 and sd * (ma60 - ma60_prev) > 0.0:
            return "WithMacroTrend"
        if sd * (ma60 - ma60_prev) >= 0.0 or (np.isfinite(ma35) and sd * (ma35 - ma60) > 0.0):
            return "SwingTransition"
        return "CounterMacro"
    return "SwingTransition"


def _process_symbol_worker(args: Tuple[str, Dict[str, Dict[str, float]]]) -> Dict[str, Any]:
    sym, cost_table = args
    cost_info = r227._lookup_cost(cost_table, sym)
    tick = float(cost_info["tick"])

    bars_by_tf: Dict[str, List[Dict[str, Any]]] = {}
    for tf in DIAG_TFS:
        bs = r171.load_bars_strict(sym, tf, CUTOFF_TS)
        if bs:
            bars_by_tf[tf] = bs

    # Prepare 60m S1 (100, 175, 300) context first for causal lookup on 5m..60m
    s1_60m: Dict[str, Any] | None = None
    if "60m" in bars_by_tf and len(bars_by_tf["60m"]) >= 30:
        b60 = bars_by_tf["60m"]
        tc60 = np.maximum.accumulate(np.array([int(_strict_close_ts(b, "60m")) for b in b60], dtype=np.int64))
        o60, h60, l60, c60 = r171.bars_to_arrays(b60)
        bm_ctx_s1 = bmv1.precompute_big_ma_background(o60, h60, l60, c60, periods=(100, 175, 300))
        s1_60m = {
            "times_c": tc60,
            1: bmv2.classify_big_ma_background_v2(bm_ctx_s1, 1)["f2_m2"],
            -1: bmv2.classify_big_ma_background_v2(bm_ctx_s1, -1)["f2_m2"],
        }

    def _s1_g4_ok(tf_cur: str, tc_val: int, sd: int) -> bool:
        if tf_cur not in S1_APPLICABLE_TFS or s1_60m is None:
            return True
        j60 = int(np.searchsorted(s1_60m["times_c"], tc_val, side="right")) - 1
        if j60 < 0:
            return True
        st = int(s1_60m[sd][j60])
        if st == bmv2.F2M_UNAVAILABLE:
            return True
        return st not in (bmv2.F2M_W_PULLBACK, bmv2.F2M_W_BROKEN, bmv2.F2M_MX_CHOP)

    wedge_recs: Dict[str, List[Dict[str, Any]]] = {m: [] for m in WEDGE_MODELS}
    evo2_recs: List[Dict[str, Any]] = []
    rs_cell_map: Dict[Tuple[str, str], Dict[str, Dict[str, List[Tuple[int, float, float]]]]] = {}
    bars_by_tf_count: Dict[str, int] = {}

    for tf in DIAG_TFS:
        bars = bars_by_tf.get(tf)
        if not bars or len(bars) < 70:
            bars_by_tf_count[tf] = 0
            continue
        times_open = np.array([int(b["time"]) for b in bars], dtype=np.int64)
        times_c = np.array([int(_strict_close_ts(b, tf)) for b in bars], dtype=np.int64)
        d0 = next((i for i, t in enumerate(times_open) if t >= DESIGN_START_TS), None)
        if d0 is None:
            bars_by_tf_count[tf] = 0
            continue

        n = len(bars)
        bars_by_tf_count[tf] = int(n - d0)
        o, h, l, c = r171.bars_to_arrays(bars)
        ch = r172.r147.r123.prepare_chart_arrays(bars)
        r172.r147.r131._ensure_ma3(ch)
        dummy_false = np.zeros(n, dtype=bool)
        five_cache: Dict[Tuple[int, int, int, int], Dict[str, Dict[str, Any]]] = {}
        three_cache: Dict[Tuple[int, int, int, int], Dict[str, Dict[str, Any]]] = {}

        stre_by_side = {
            1: stre.precompute_tier_exit_context(o, h, l, c, 1),
            -1: stre.precompute_tier_exit_context(o, h, l, c, -1),
        }
        ctx_mp = precompute_ma_primitives_context(o, h, l, c, periods=(3, 5, 10, 20, 35, 50, 60, 120, 168))
        ctx_reg = mma_v5.precompute_multi_s_v5_context(o, h, l, c)
        macro_res = mcf.scan_macro_context_fsm(mcf.precompute_macro_context(o, h, l, c))
        sctx_35 = sfsm.precompute_s_fsm_context(o, h, l, c, periods=(35,))
        sf35_res = sfsm.scan_single_ma_s_fsm(sctx_35, 35)

        # 1. Scan Evo2 (`full_ab_it`)
        min_j_v2 = max(0, int(d0) - 90)
        evo_res = evo2.scan_scurve_evolved_v2(o, h, l, c, times=times_open, mode="full_ab_it", min_j=min_j_v2)
        evo2_mask: Dict[int, np.ndarray] = {1: np.zeros(n, dtype=bool), -1: np.zeros(n, dtype=bool)}

        # Collect wedge signals first so we can annotate causal wedge co-occurrence onto Evo2
        raw_by_model: Dict[str, List[Dict[str, Any]]] = {
            "v1_W2": wedge_v1.scan_wedge_pullback(ctx_mp, variant="W2_DualForwardJaw", min_j=int(d0)),
            "v1_AllowRepeat": wedge_v1.scan_wedge_pullback(ctx_mp, variant="W2_AllowRepeat", min_j=int(d0)),
            "V2A_ImpulseRearm_DualJaw": wedge_v2.scan_wedge_pullback_v2(ctx_mp, variant="V2A_ImpulseRearm_DualJaw", min_j=int(d0)),
            "V2B_Rearm_DirCandleHold": wedge_v2.scan_wedge_pullback_v2(ctx_mp, variant="V2B_Rearm_DirCandleHold", min_j=int(d0)),
            "V2C_Rearm_SmoothPinch": wedge_v2.scan_wedge_pullback_v2(ctx_mp, variant="V2C_Rearm_SmoothPinch", min_j=int(d0)),
        }

        wedge_masks_by_m: Dict[str, Dict[int, np.ndarray]] = {}
        all_j_by_side: Dict[int, set[int]] = {1: set(), -1: set()}
        for m_name, hits in raw_by_model.items():
            wm = {1: np.zeros(n, dtype=bool), -1: np.zeros(n, dtype=bool)}
            for ev in hits:
                j_w, sd_w, tpk_w = int(ev["j"]), int(ev["side"]), int(ev["t_pk"])
                if d0 <= j_w < n - 1 and 0 <= tpk_w <= j_w:
                    _, rk_w = r172.compute_unified_stop(h, l, c, tpk_w, j_w, sd_w, tick)
                    if float(rk_w / tick) >= U_GATE2_TICKS:
                        wm[sd_w][j_w] = True
                        all_j_by_side[sd_w].add(j_w)
            wedge_masks_by_m[m_name] = wm

        # Pre-score v4 stack once per side on all candidate wedge bars
        v4_scores_side: Dict[int, Dict[str, np.ndarray]] = {}
        for sd_s in (1, -1):
            js_s = sorted(all_j_by_side[sd_s])
            if js_s:
                v4_scores_side[sd_s] = mma_v4.score_event_stack_v4(ctx_reg, sd_s, "10_20_35", js_s)

        # Simulate Evo2 records (on TFS_8 for Track III, and populate evo2_mask on all TFs for Track II)
        for ev in evo_res["events"]:
            jv, sdv = int(ev["j"]), int(ev["side"])
            if not (0 <= jv < n - 1):
                continue
            sk = str(ev["scale"])
            sl_v, rk_v, _ = strat_routed.resolve_evolved_stop_for_event(h, l, c, ev, tick, ctx_reg=ctx_reg)
            if not (math.isfinite(sl_v) and sl_v > 0.0 and math.isfinite(rk_v) and rk_v > 0.0):
                continue
            if float(rk_v / tick) < U_GATE2_TICKS:
                continue
            evo2_mask[sdv][jv] = True
            if tf not in TFS_8 or jv < int(d0):
                continue

            tier_code = int(ev["evo_tier"])
            if tier_code == evo2.EVO_TIER_B_V2_EARLY_REV:
                base_mode, pol = strat_full.TIER_B_BASE_EXIT_MODE, strat_full.TIER_B_EXIT_POLICY
            else:
                base_mode, pol = strat_full.GOLD_BASE_EXIT_MODE, strat_full.GOLD_EXIT_POLICY
            scale_parts = [int(x) for x in sk.split("_")]
            sim_raw = stre.simulate_tier_routed_exit_causal(
                stre_by_side[sdv], jv, n - 1, sdv, sl_v, rk_v, cost_info, times_c,
                base_exit_mode=base_mode, policy=pol, scale_f=scale_parts[0], scale_m=scale_parts[1],
            )
            slim_ex = r227._slim_stre_exit(sim_raw, jv)
            lo2 = max(0, jv - 2)
            evo2_recs.append({
                "sym": sym,
                "tf": tf,
                "j": jv,
                "side": sdv,
                "scale": sk,
                "evo_tier": tier_code,
                "entry_close_ts": int(times_c[jv]),
                "year_bucket": "H2_2026" if int(times_open[jv]) >= SPLIT_2026_TS else "H1_2025",
                "g4_pass": _s1_g4_ok(tf, int(times_c[jv]), sdv),
                "co_v2a": bool(np.any(wedge_masks_by_m["V2A_ImpulseRearm_DualJaw"][sdv][lo2 : jv + 1])),
                "co_v2b": bool(np.any(wedge_masks_by_m["V2B_Rearm_DirCandleHold"][sdv][lo2 : jv + 1])),
                "exits": {"Routed": slim_ex},
            })

        # Simulate all 5 wedge variants + gate tags
        local_recs_by_model: Dict[str, List[Dict[str, Any]]] = {}
        for m_name in WEDGE_MODELS:
            recs: List[Dict[str, Any]] = []
            for ev in raw_by_model[m_name]:
                j_w, sd_w, tpk_w = int(ev["j"]), int(ev["side"]), int(ev["t_pk"])
                if not (d0 <= j_w < n - 1) or tpk_w < 0 or tpk_w > j_w:
                    continue
                sl_eff, risk = r172.compute_unified_stop(h, l, c, tpk_w, j_w, sd_w, tick)
                if float(risk / tick) < U_GATE2_TICKS:
                    continue

                ex_map = _sim_three_exits_cached(
                    five_cache, three_cache, stre_by_side, o, h, l, c, ch, times_c, dummy_false, cost_info, j_w, sd_w, sl_eff, risk
                )
                # Build separate Wait3R_SD2? Already returned inside ex_map!
                # Note: r189._sim_five_exits_cached caches by (j, sd, sl_ticks, rk_ticks) inside sim_cache.
                # To avoid key collision with std_only_cache, `_sim_three_exits_cached` wraps both cleanly.
                tc_w = int(times_c[j_w])
                s1_ok = _s1_g4_ok(tf, tc_w, sd_w)
                mc_ok = int(macro_res[sd_w]["state"][j_w]) != int(mcf.STATE_M4_RANGE_EDGE_CHASE)
                sc_v4 = v4_scores_side[sd_w]
                sc_ok = (int(sc_v4["n_ma_pos"][j_w]) >= 6) and (int(sc_v4["n_defects"][j_w]) <= 1)

                lo3 = max(0, j_w - 3)
                lo2 = max(0, j_w - 2)
                lo35 = max(0, j_w - 35)
                hi_relay = max(0, j_w - 2)
                dedup_non_evo2 = not bool(np.any(evo2_mask[sd_w][lo3 : j_w + 1]))
                co_evo2 = bool(np.any(evo2_mask[sd_w][lo2 : j_w + 1]))
                post_relay = bool(np.any(evo2_mask[sd_w][lo35:hi_relay])) if hi_relay > lo35 else False
                sf35_imp = int(sf35_res[sd_w]["state"][j_w]) == 1

                gates = {
                    "M0_Raw": True,
                    "M1_S1_NoChopPB": s1_ok,
                    "M2_Macro_NoEdgeChase": mc_ok,
                    "M3a_SCStack_5_60m": (sc_ok if tf in S1_APPLICABLE_TFS else True),
                    "M3b_SCStack_AllTF": sc_ok,
                    "M4a_CoTrigger_Evo2": co_evo2,
                    "M4b_PostSCurveRelay": post_relay,
                    "M4c_SFSM35_Impulse": sf35_imp,
                    "M5_Combo_S1_SCStack": bool(s1_ok and mc_ok and (sc_ok if tf in {"5m", "10m", "15m", "30m"} else True)),
                }

                recs.append({
                    "sym": sym,
                    "tf": tf,
                    "j": j_w,
                    "side": sd_w,
                    "wave_num": int(ev.get("wave_num", 1)),
                    "risk": float(risk),
                    "entry_close_ts": tc_w,
                    "year_bucket": "H2_2026" if int(times_open[j_w]) >= SPLIT_2026_TS else "H1_2025",
                    "macro_pos": _classify_macro_pos(ch, j_w, sd_w),
                    "dedup_non_evo2": dedup_non_evo2,
                    "gates": gates,
                    "exits": ex_map,
                })
            wedge_recs[m_name].extend(recs)
            local_recs_by_model[m_name] = recs

        # 20-seed RS controls per (sym, tf) for all 5 models across all 3 exits
        valid_lo = max(int(d0), 70) if n > 140 else max(int(d0), 40)
        valid_hi = n - 2
        if valid_hi > valid_lo:
            rs_agg: Dict[str, Dict[str, List[Tuple[int, float, float]]]] = {}
            rs_five_cache: Dict[Tuple[int, int, int, int], Dict[str, Dict[str, Any]]] = {}
            rs_three_cache: Dict[Tuple[int, int, int, int], Dict[str, Dict[str, Any]]] = {}
            for m_name in WEDGE_MODELS:
                m_recs = local_recs_by_model[m_name]
                if not m_recs:
                    continue
                risk_pool = [r["risk"] for r in m_recs]
                side_pool = [r["side"] for r in m_recs]
                n_u = len(m_recs)
                rs_agg[m_name] = {ek: [] for ek in PRIMARY_EXITS}
                for seed_i in range(N_RS_SEEDS):
                    h_seed = int(hashlib.md5(f"r235|{sym}|{tf}|{m_name}|{seed_i}".encode()).hexdigest()[:8], 16)
                    rng = np.random.default_rng(h_seed)
                    js = sorted(int(x) for x in rng.integers(valid_lo, valid_hi, size=n_u))
                    by_ek: Dict[str, List[Tuple[str, int, int, int | None, float, float]]] = {ek: [] for ek in PRIMARY_EXITS}
                    for k_i, jr in enumerate(js):
                        sr = side_pool[k_i]
                        rk = risk_pool[k_i]
                        sl_r = float(c[jr] - sr * rk)
                        ex_r = _sim_three_exits_cached(
                            rs_five_cache, rs_three_cache, stre_by_side, o, h, l, c, ch, times_c, dummy_false, cost_info, jr, sr, sl_r, rk
                        )
                        tc_e = int(times_c[jr])
                        for ek in PRIMARY_EXITS:
                            ed = ex_r[ek]
                            by_ek[ek].append((sym, tc_e, int(ed["exit_close_ts"]), ed["breakeven_close_ts"], float(ed["net_2t_r"]), float(ed["net_d57_r"])))
                    for ek in PRIMARY_EXITS:
                        kept_rs = r172._k1_filter_rs_seed_single_tf(by_ek[ek])
                        rs_agg[m_name][ek].append((len(kept_rs), sum(x[4] for x in kept_rs), sum(x[5] for x in kept_rs)))
            rs_cell_map[(sym, tf)] = rs_agg

    return {
        "sym": sym,
        "bars_by_tf": bars_by_tf_count,
        "wedge_recs": wedge_recs,
        "evo2_recs": evo2_recs,
        "rs_cell_map": rs_cell_map,
    }


def _enrich(
    kept: Sequence[Dict[str, Any]],
    ek: str,
    total_bars: int,
    rs_cell_map: Dict[Tuple[str, str], Dict[str, Dict[str, List[Tuple[int, float, float]]]]],
    m_name: str,
    tfs: Sequence[str],
    *,
    attach_rs: bool = True,
) -> Dict[str, Any]:
    base = r189._compute_metrics(kept, ek, total_bars)
    if attach_rs and len(kept) > 0:
        return r189._attach_rs(base, kept, rs_cell_map, m_name, tfs, ek)
    base.update({"delta_2t": None, "z_2t": None, "win_seeds_str": "—", "win_seeds_2t": 0})
    return base


def _simulate_portfolio_custom(
    book_streams: Sequence[Tuple[str, Sequence[Dict[str, Any]], str, float, int, str | None]],
    *,
    cap_freebe: int,
    strict_sym_k1: bool = False,
) -> Dict[str, Any]:
    """Chronological 1,000,000 RMB simulation supporting per-trade boost keys and optional strict per-symbol K=1 lock."""
    # tuple: (book_name, filtered_trades, ek, default_w, book_prio, boost_field_or_None)
    events: List[Tuple[int, int, int, str, int, Dict[str, Any], str, float, str]] = []
    for book_name, trades, ek, def_w, book_prio, boost_field in book_streams:
        for r in trades:
            w_r = float(def_w)
            if boost_field is not None and bool(r.get(boost_field, False)):
                w_r = 1.0 if def_w < 1.0 else 1.25
            events.append((
                int(r["entry_close_ts"]),
                int(book_prio),
                r189.TF_PRIORITY_SHARED.get(str(r["tf"]), 99),
                str(r["sym"]),
                int(r["side"]),
                r,
                ek,
                w_r,
                book_name,
            ))
    events.sort(key=lambda x: (x[0], x[1], x[2], x[3], x[4]))

    active: List[Tuple[int, int | None, str]] = []
    accepted: List[Tuple[int, int, float, float, str, str]] = []
    rejected_n = 0
    sym_blocked_n = 0
    max_conc_total = 0
    max_conc_unbe = 0

    for e_ts, _, _, sym, _, r, ek, w_r, b_name in events:
        active = [x for x in active if x[0] >= e_ts]
        unbe = [x for x in active if not (x[1] is not None and x[1] < e_ts)]
        if strict_sym_k1 and any(x[2] == sym and not (x[1] is not None and x[1] < e_ts) for x in active):
            sym_blocked_n += 1
            continue
        if len(unbe) >= int(cap_freebe):
            rejected_n += 1
            continue
        ex = r["exits"][ek]
        active.append((int(ex["exit_close_ts"]), ex["breakeven_close_ts"], sym))
        unbe_after = [x for x in active if not (x[1] is not None and x[1] < e_ts)]
        max_conc_total = max(max_conc_total, len(active))
        max_conc_unbe = max(max_conc_unbe, len(unbe_after))
        accepted.append((
            int(ex["exit_close_ts"]),
            e_ts,
            float(ex["net_d57_r"]) * w_r,
            float(ex["net_2t_r"]) * w_r,
            str(r["year_bucket"]),
            b_name,
        ))

    if not accepted:
        return {
            "n": 0, "rejected_n": rejected_n, "sym_blocked_n": sym_blocked_n,
            "net_2t_r": 0.0, "net_d57_r": 0.0, "max_dd_2t_pct": 0.0, "eq15_2t_pct": 0.0,
            "pf_2t": 0.0, "h1_2t_r": 0.0, "h2_2t_r": 0.0, "by_book": {},
        }

    accepted.sort(key=lambda x: (x[0], x[1]))
    vd = [x[2] for x in accepted]
    v2 = [x[3] for x in accepted]

    def _dd_r(arr: List[float]) -> float:
        cum = pk = mdd = 0.0
        for val in arr:
            cum += val
            if cum > pk:
                pk = cum
            d = pk - cum
            if d > mdd:
                mdd = d
        return mdd

    sum_d, sum_2 = sum(vd), sum(v2)
    dd_2_r = _dd_r(v2)
    span_yrs = max(0.05, float(CUTOFF_TS - DESIGN_START_TS) / (365.25 * 86400.0))
    ret_2_pct = sum_2 * r189.RISK_PCT_PER_TRADE * 100.0
    dd_2_pct = dd_2_r * r189.RISK_PCT_PER_TRADE * 100.0
    ann_2_pct = ret_2_pct / span_yrs
    eq15_2_pct = ann_2_pct * (15.0 / dd_2_pct) if dd_2_pct > 0.1 else ann_2_pct
    w2 = sum(x for x in v2 if x > 0.0)
    l2 = sum(abs(x) for x in v2 if x < 0.0)
    pf_2 = w2 / max(l2, 1e-6)
    h1 = sum(x[3] for x in accepted if x[4] == "H1_2025")
    h2 = sum(x[3] for x in accepted if x[4] == "H2_2026")

    by_book: Dict[str, Dict[str, Any]] = {}
    for b_name in sorted({x[5] for x in accepted}):
        sub = [x[3] for x in accepted if x[5] == b_name]
        by_book[b_name] = {"n": len(sub), "sum_2t_r": round(sum(sub), 2)}

    return {
        "n": len(accepted),
        "rejected_n": int(rejected_n),
        "sym_blocked_n": int(sym_blocked_n),
        "max_conc_total": int(max_conc_total),
        "max_conc_unbe": int(max_conc_unbe),
        "net_d57_r": round(sum_d, 2),
        "net_2t_r": round(sum_2, 2),
        "max_dd_2t_r": round(dd_2_r, 2),
        "max_dd_2t_pct": round(dd_2_pct, 2),
        "eq15_2t_pct": round(eq15_2_pct, 2),
        "pf_2t": round(pf_2, 2),
        "h1_2t_r": round(h1, 2),
        "h2_2t_r": round(h2, 2),
        "by_book": by_book,
    }


def _render_report(res: Dict[str, Any]) -> str:
    p0 = res["p0_checks"]
    v = res["verdict"]
    rec = res["reconcile_checks"]
    lines: List[str] = [
        f"# Run {RUN_ID}：`ma2035_wedge_pullback` v2 状态机进化（{res['sample_summary']['total']} 样本）与 `S-Curve` 协同 / 独立入场实证",
        "",
        "## 0. 元数据、冻结校验与对账确认",
        f"- **数据切片**：`Design_2025_2026 ONLY`（`{DESIGN_START} .. {DATA_CUTOFF}`, 国内 `{res['n_universe']}` 主连 × `{res['n_std_tfs']}` 标准周期 `5m..2d` + 独立 `3m` 诊断；`{res['initial_capital_rmb']} RMB / 1R={res['risk_per_trade_rmb']} RMB / U_Gate2>=8t`）。**`Val_Look={res['val_look']}, MT4_Look={res['mt4_look']}`**, 耗时 `{res['elapsed_sec']}s`。",
        f"- **P0 校验**：`p0_all_pass={p0['p0_all_pass']}` · `wedge_v1={p0['sha12']['wedge_v1']}` (未改) · `wedge_v2={p0['sha12']['wedge_v2']}` · `core_v1={p0['unit_tests']['core_v1']}/{p0['unit_tests']['core_v1']}` · `test_v1={p0['unit_tests']['wedge_test_v1']}/{p0['unit_tests']['wedge_test_v1']}` · `test_v2={p0['unit_tests']['wedge_test_v2']}/{p0['unit_tests']['wedge_test_v2']}`。",
        f"- **零偏差基准对账**：`v1_W2 Focus StepBE={rec['v1_focus_stepbe_2t_r']:+.2f}R`（Run 215 `+85.81R`）、`Evo2_Base SplitBook_ShK1_Cap8={rec['evo2_base_shk1_n']}t / {rec['evo2_base_shk1_2t_r']:+.2f}R / Eq15 {rec['evo2_base_shk1_eq15']:+.2f}%`（Run 230 / Run 233 `1573t / +328.18R / +63.35%`）、`Evo2+G4={rec['evo2_g4_shk1_n']}t / {rec['evo2_g4_shk1_2t_r']:+.2f}R / Eq15 {rec['evo2_g4_shk1_eq15']:+.2f}%`（Run 233 `1355t / +343.08R / +83.66%`）。",
        f"- **事前假设裁定**：**`H1 (v2进化)={v['H1']}`** · **`H2 (背景×S-Curve协同)={v['H2']}`** · **`H3 (并入Evo2组合)={v['H3']}`**（{v['summary']}）。",
        "",
        f"## 1. {res['sample_summary']['total']} 样本覆盖对照表（冻结样本快照第 1 阶机制核查，不混入回测）",
        "",
        f"> 召回汇总（{res['sample_summary']['total']} 样本）：`v1_W2={res['sample_summary']['v1_W2']}/{res['sample_summary']['total']}` · `V2A_ImpulseRearm={res['sample_summary']['V2A']}/{res['sample_summary']['total']}` · `V2B_DirCandleHold={res['sample_summary']['V2B']}/{res['sample_summary']['total']}` · `V2C_SmoothPinch={res['sample_summary']['V2C']}/{res['sample_summary']['total']}`。",
        "",
        "| 样本 | 合约 | 周期 | 方向 | `v1_W2` | `V2A_Rearm` | `V2B_DirCandle` | `V2C_Pinch` | `Evo2` | 区间备注 |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for s in res["samples_19"]:
        lines.append(
            f"| `{s['sample_id'].replace('STR-V2-0012/', 'STR_V2_0012/')}` | `{s['contract']}` | `{s['tf']}` | `{s['dir']}` | `{s['v1_lbl']}` | `{s['V2A_lbl']}` | `{s['V2B_lbl']}` | `{s['V2C_lbl']}` | `{s['Evo2_lbl']}` | `{s['slice_tag']}` |"
        )

    lines.extend(["", "## 2. Track I · 入场状态机进化横评与离场配对（`IndepTF K=1` & `SharedK1`）"])
    for scope_lbl in ("All_9TF", "Focus_5m_120m", "Swing_60m_1d", "Macro_240m_2d"):
        for ek in PRIMARY_EXITS:
            lines.extend([
                "",
                f"### `{scope_lbl}` · `{ek}`",
                "",
                "| 模型 | `Ind N` (`WR%`) | `D57 净R` (`Eq15%`) | `2t 净R` (`均R` / `DD` / `Eq15%` / `PF`) | `H1 / H2 2t R` | `Δ vs RS` (`z` / `seed`) | `ShK1 N / 2t R / DD / Eq15%` |",
                "|---|---:|---|---|---|---|---|",
            ])
            for m_name in WEDGE_MODELS:
                ind = res["track1"][scope_lbl][ek][m_name]["ind"]
                sh = res["track1"][scope_lbl][ek][m_name]["shk1"]
                d_rs = "—" if ind["delta_2t"] is None else f"{ind['delta_2t']:+.4f} (`z={ind['z_2t']:+.2f}`, {ind['win_seeds_str']})"
                lines.append(
                    f"| `{m_name}` | {ind['n']} ({ind['wr_2t_pct']}%) | "
                    f"{ind['sum_d57_r']:+.2f}R ({ind['eq15_d57_pct']:+.2f}%) | "
                    f"{ind['sum_2t_r']:+.2f}R ({ind['avg_2t_r']:+.4f} / {ind['max_dd_2t_r']:.2f}R / {ind['eq15_2t_pct']:+.2f}% / {ind['pf_2t']:.2f}) | "
                    f"{ind['h1_sum_2t']:+.2f} / {ind['h2_sum_2t']:+.2f} | {d_rs} | "
                    f"{sh['n']} / {sh['sum_2t_r']:+.2f}R / {sh['max_dd_2t_r']:.2f}R / {sh['eq15_2t_pct']:+.2f}% |"
                )

    lines.extend([
        "",
        "### Wave 1 vs Wave >= 2 重上膛波次独立盈利拆解（`V2A` & `V2B`, `IndepTF`）",
        "",
        "| 模型 · 范围 · 出场 | `Wave 1 N / WR% / Avg2tR / Sum2tR` | `Wave >=2 N / WR% / Avg2tR / Sum2tR` | `非Evo2独立新单 N / WR% / Avg2tR / Sum2tR` |",
        "|---|---|---|---|",
    ])
    for m_name in ("V2A_ImpulseRearm_DualJaw", "V2B_Rearm_DirCandleHold"):
        for sc in ("All_9TF", "Swing_60m_1d"):
            for ek in ("StepBE_No48", "Wait3R_SD2"):
                wb = res["wave_breakdown"][m_name][sc][ek]
                w1, w2, ne = wb["w1"], wb["w2p"], wb["non_evo2"]
                lines.append(
                    f"| `{m_name}` · `{sc}` · `{ek}` | "
                    f"{w1['n']} / {w1['wr_2t_pct']}% / {w1['avg_2t_r']:+.4f} / {w1['sum_2t_r']:+.2f}R | "
                    f"{w2['n']} / {w2['wr_2t_pct']}% / {w2['avg_2t_r']:+.4f} / {w2['sum_2t_r']:+.2f}R | "
                    f"{ne['n']} / {ne['wr_2t_pct']}% / {ne['avg_2t_r']:+.4f} / {ne['sum_2t_r']:+.2f}R |"
                )

    lines.extend([
        "",
        "### 逐周期独立对比：`v1_W2` vs `V2A` vs `V2B`（含 `3m` 独立诊断，`Wait3R_SD2` 与 `StepBE_No48`）",
        "",
        "| 周期 | `v1_W2 StepBE` (`N/WR/2tR`) | `V2A StepBE` (`N/WR/2tR/ΔRS`) | `V2B StepBE` (`N/WR/2tR/ΔRS`) | `V2B Wait3R_SD2` (`N/WR/2tR/DD/ΔRS`) |",
        "|---|---|---|---|---|",
    ])
    for tf in DIAG_TFS:
        s1 = res["by_tf"]["v1_W2"]["StepBE_No48"][tf]
        sa = res["by_tf"]["V2A_ImpulseRearm_DualJaw"]["StepBE_No48"][tf]
        sb = res["by_tf"]["V2B_Rearm_DirCandleHold"]["StepBE_No48"][tf]
        sd = res["by_tf"]["V2B_Rearm_DirCandleHold"]["Wait3R_SD2"][tf]
        tf_lbl = f"`{tf}` (diag)" if tf == "3m" else f"`{tf}`"
        lines.append(
            f"| {tf_lbl} | {s1['n']} / {s1['wr_2t_pct']}% / {s1['sum_2t_r']:+.2f}R | "
            f"{sa['n']} / {sa['wr_2t_pct']}% / {sa['sum_2t_r']:+.2f}R ({'—' if sa['delta_2t'] is None else f'{sa['delta_2t']:+.4f}'}) | "
            f"{sb['n']} / {sb['wr_2t_pct']}% / {sb['sum_2t_r']:+.2f}R ({'—' if sb['delta_2t'] is None else f'{sb['delta_2t']:+.4f}'}) | "
            f"{sd['n']} / {sd['wr_2t_pct']}% / {sd['sum_2t_r']:+.2f}R / {sd['max_dd_2t_r']:.2f}R ({'—' if sd['delta_2t'] is None else f'{sd['delta_2t']:+.4f}'}) |"
        )

    lines.extend(["", "## 3. Track II · 特定行情背景 × `S-Curve` 协同筛选（`IndepTF K=1`）"])
    for m_name in ("V2B_Rearm_DirCandleHold", "V2A_ImpulseRearm_DualJaw"):
        for sc in ("All_9TF", "TFS_5M_60M", "Swing_60m_1d"):
            for ek in ("StepBE_No48", "Wait3R_SD2"):
                lines.extend([
                    "",
                    f"### 协同门控：`{m_name}` · `{sc}` · `{ek}`",
                    "",
                    "| 门控 | `Kept N` (`%`) | `Kept WR%` | `Kept AvgR` | `Kept SumR` (`DD` / `Eq15%` / `PF`) | `H1 / H2 2t R` | `Vetoed N` | `Vetoed WR%` | `Vetoed AvgR` | `Vetoed SumR` |",
                    "|---|---:|---:|---:|---|---|---:|---:|---:|---:|",
                ])
                for gp in GATE_POLICIES:
                    d = res["track2"][m_name][sc][ek][gp]
                    k, vt = d["kept"], d["vetoed"]
                    lines.append(
                        f"| `{gp}` | {k['n']} ({d['kept_pct']}%) | {k['wr_2t_pct']}% | {k['avg_2t_r']:+.4f} | "
                        f"{k['sum_2t_r']:+.2f}R ({k['max_dd_2t_r']:.2f}R / {k['eq15_2t_pct']:+.2f}% / {k['pf_2t']:.2f}) | "
                        f"{k['h1_sum_2t']:+.2f} / {k['h2_sum_2t']:+.2f} | "
                        f"{vt['n']} | {vt['wr_2t_pct']}% | {vt['avg_2t_r']:+.4f} | {vt['sum_2t_r']:+.2f}R |"
                    )

    lines.extend([
        "",
        "### 双策略因果共振实证：`Evo2` 单跑 vs 获 `Wedge v2` `近 2 根窗口` 共振增强子集（`5m..1d`）",
        "",
        "| 子集 (`IndepTF` · `Routed`) | `N` | `WR%` | `Avg 2t R` | `Sum 2t R` | `H1 / H2 2t R` | `PF` |",
        "|---|---:|---:|---:|---:|---|---:|",
    ])
    for lbl, st in res["evo2_resonance_audit"].items():
        lines.append(
            f"| `{lbl}` | {st['n']} | {st['wr_2t_pct']}% | {st['avg_2t_r']:+.4f} | {st['sum_2t_r']:+.2f}R | "
            f"{st['h1_sum_2t']:+.2f} / {st['h2_sum_2t']:+.2f} | {st['pf_2t']:.2f} |"
        )

    lines.extend([
        "",
        "## 4. Track III · 与 `cand_scurve_evo2_full_routed` (`5m..1d`) 百万账户组合对照 (`Cap_FreeBE=8`)",
        "",
        "| 组合方案 | `N` (`拒Cap / 拒Sym`) | `D57 净R` | `2t 净R` (`Δ基准`) | `MaxDD%` | `Eq15%` | `PF` | `H1 / H2 2t R` | 各子账本拆解 (`N / 2t R`) |",
        "|---|---:|---:|---|---:|---:|---:|---|---|",
    ])
    for pname, ps in res["track3"].items():
        delta_b = float(ps["delta_vs_g4_2t_r"])
        bk_str = "; ".join(f"{bk}:{bv['n']}/{bv['sum_2t_r']:+.2f}R" for bk, bv in ps["by_book"].items())
        lines.append(
            f"| `{pname}` | {ps['n']} ({ps['rejected_n']} / {ps['sym_blocked_n']}) | {ps['net_d57_r']:+.2f}R | "
            f"{ps['net_2t_r']:+.2f}R (`{delta_b:+.2f}R`) | {ps['max_dd_2t_pct']:.2f}% | {ps['eq15_2t_pct']:+.2f}% | "
            f"{ps['pf_2t']:.2f} | {ps['h1_2t_r']:+.2f} / {ps['h2_2t_r']:+.2f} | `{bk_str}` |"
        )

    return "\n".join(lines) + "\n"


def main() -> None:
    t0 = time.time()
    print("[Run 235] Running P0 checks...", flush=True)
    p0 = run_p0_checks()
    print("[Run 235] Auditing 19 benchmark samples...", flush=True)
    samples_19 = _audit_19_benchmark_samples()
    cost_table = r172.r147.r123.load_full_cost_table()

    n_workers = min(8, os.cpu_count() or 4)
    print(f"[Run 235] Spawning {n_workers} workers across {len(UNIVERSE_15)} symbols...", flush=True)
    sym_outs: List[Dict[str, Any]] = []
    with mp.get_context("spawn").Pool(processes=n_workers) as pool:
        for done_i, w_out in enumerate(pool.imap_unordered(_process_symbol_worker, [(sym, cost_table) for sym in UNIVERSE_15]), 1):
            sym_outs.append(w_out)
            print(f"[Run 235] Worker {done_i}/{len(UNIVERSE_15)} finished: {w_out['sym']}", flush=True)
    sym_order = {s: idx for idx, s in enumerate(UNIVERSE_15)}
    sym_outs.sort(key=lambda x: sym_order[x["sym"]])

    all_wedge: Dict[str, List[Dict[str, Any]]] = {m: [] for m in WEDGE_MODELS}
    all_evo2: List[Dict[str, Any]] = []
    rs_cell_map: Dict[Tuple[str, str], Dict[str, Dict[str, List[Tuple[int, float, float]]]]] = {}
    bars_by_tf: Dict[str, int] = defaultdict(int)

    for w in sym_outs:
        for tf, nb in w["bars_by_tf"].items():
            bars_by_tf[tf] += int(nb)
        for m in WEDGE_MODELS:
            all_wedge[m].extend(w["wedge_recs"][m])
        all_evo2.extend(w["evo2_recs"])
        rs_cell_map.update(w["rs_cell_map"])

    def _scope_bars(tfs: Sequence[str]) -> int:
        return sum(bars_by_tf[tf] for tf in tfs)

    # Track I summary across scopes & exits
    scopes_t1 = (
        ("All_9TF", ALL_TFS),
        ("Focus_5m_120m", FOCUS_TFS),
        ("Swing_60m_1d", SWING_TFS),
        ("Macro_240m_2d", MACRO_TFS),
    )
    track1: Dict[str, Any] = {}
    for sc_lbl, tfs in scopes_t1:
        tf_set = set(tfs)
        tb = _scope_bars(tfs)
        track1[sc_lbl] = {}
        for ek in PRIMARY_EXITS:
            track1[sc_lbl][ek] = {}
            for m_name in WEDGE_MODELS:
                sub = [r for r in all_wedge[m_name] if r["tf"] in tf_set]
                ind_kept = r189._filter_indep_tf_union(sub, ek, tfs)
                sh_kept = r189._k1_filter_shared_cross_tf(sub, ek)
                track1[sc_lbl][ek][m_name] = {
                    "ind": _enrich(ind_kept, ek, tb, rs_cell_map, m_name, tfs, attach_rs=True),
                    "shk1": _enrich(sh_kept, ek, tb, rs_cell_map, m_name, tfs, attach_rs=False),
                }

    # Wave 1 vs Wave >= 2 & Non-Evo2 breakdown
    wave_breakdown: Dict[str, Any] = {}
    for m_name in ("V2A_ImpulseRearm_DualJaw", "V2B_Rearm_DirCandleHold"):
        wave_breakdown[m_name] = {}
        for sc_lbl, tfs in (("All_9TF", ALL_TFS), ("Swing_60m_1d", SWING_TFS)):
            tf_set = set(tfs)
            tb = _scope_bars(tfs)
            wave_breakdown[m_name][sc_lbl] = {}
            for ek in ("StepBE_No48", "Wait3R_SD2"):
                sub = [r for r in all_wedge[m_name] if r["tf"] in tf_set]
                w1 = r189._filter_indep_tf_union([r for r in sub if int(r["wave_num"]) == 1], ek, tfs)
                w2p = r189._filter_indep_tf_union([r for r in sub if int(r["wave_num"]) >= 2], ek, tfs)
                ne = r189._filter_indep_tf_union([r for r in sub if r["dedup_non_evo2"]], ek, tfs)
                wave_breakdown[m_name][sc_lbl][ek] = {
                    "w1": r189._compute_metrics(w1, ek, tb),
                    "w2p": r189._compute_metrics(w2p, ek, tb),
                    "non_evo2": r189._compute_metrics(ne, ek, tb),
                }

    # Per-TF breakdown
    by_tf: Dict[str, Any] = {}
    for m_name in ("v1_W2", "V2A_ImpulseRearm_DualJaw", "V2B_Rearm_DirCandleHold"):
        by_tf[m_name] = {}
        for ek in PRIMARY_EXITS:
            by_tf[m_name][ek] = {}
            for tf in DIAG_TFS:
                sub = [r for r in all_wedge[m_name] if r["tf"] == tf]
                kept = r189._filter_indep_tf_union(sub, ek, (tf,))
                by_tf[m_name][ek][tf] = _enrich(kept, ek, bars_by_tf[tf], rs_cell_map, m_name, (tf,), attach_rs=True)

    # Track II: Context & S-Curve synergy gates (`Step 3B` streaming per gate)
    track2: Dict[str, Any] = {}
    for m_name in ("V2B_Rearm_DirCandleHold", "V2A_ImpulseRearm_DualJaw"):
        track2[m_name] = {}
        for sc_lbl, tfs in (("All_9TF", ALL_TFS), ("TFS_5M_60M", TFS_5M_60M), ("Swing_60m_1d", SWING_TFS)):
            tf_set = set(tfs)
            tb = _scope_bars(tfs)
            track2[m_name][sc_lbl] = {}
            sub_all = [r for r in all_wedge[m_name] if r["tf"] in tf_set]
            for ek in ("StepBE_No48", "Wait3R_SD2"):
                track2[m_name][sc_lbl][ek] = {}
                base_ind = r189._filter_indep_tf_union(sub_all, ek, tfs)
                n_base = max(len(base_ind), 1)
                for gp in GATE_POLICIES:
                    kept_matched = [r for r in base_ind if r["gates"][gp]]
                    vetoed_matched = [r for r in base_ind if not r["gates"][gp]]
                    stream_kept = r189._filter_indep_tf_union([r for r in sub_all if r["gates"][gp]], ek, tfs)
                    track2[m_name][sc_lbl][ek][gp] = {
                        "kept_pct": round(100.0 * len(kept_matched) / n_base, 1),
                        "kept": r189._compute_metrics(kept_matched, ek, tb),
                        "vetoed": r189._compute_metrics(vetoed_matched, ek, tb),
                        "stream_ind": r189._compute_metrics(stream_kept, ek, tb),
                    }

    # Audit Evo2 signals with vs without causal Wedge co-trigger (`5m..1d`, IndepTF)
    tb_8 = _scope_bars(TFS_8)
    evo2_g0_ind = r189._filter_indep_tf_union(all_evo2, "Routed", TFS_8)
    evo2_g4_ind = r189._filter_indep_tf_union([r for r in all_evo2 if r["g4_pass"]], "Routed", TFS_8)
    evo2_resonance_audit = {
        "Evo2_G0_All": r189._compute_metrics(evo2_g0_ind, "Routed", tb_8),
        "Evo2_G0_CoV2A": r189._compute_metrics([r for r in evo2_g0_ind if r["co_v2a"]], "Routed", tb_8),
        "Evo2_G0_CoV2B": r189._compute_metrics([r for r in evo2_g0_ind if r["co_v2b"]], "Routed", tb_8),
        "Evo2_G0_TierB_All": r189._compute_metrics([r for r in evo2_g0_ind if int(r["evo_tier"]) == evo2.EVO_TIER_B_V2_EARLY_REV], "Routed", tb_8),
        "Evo2_G0_TierB_CoV2A": r189._compute_metrics([r for r in evo2_g0_ind if int(r["evo_tier"]) == evo2.EVO_TIER_B_V2_EARLY_REV and r["co_v2a"]], "Routed", tb_8),
        "Evo2_G4_All": r189._compute_metrics(evo2_g4_ind, "Routed", tb_8),
        "Evo2_G4_CoV2A": r189._compute_metrics([r for r in evo2_g4_ind if r["co_v2a"]], "Routed", tb_8),
    }

    # Track III: Portfolio combinations with Evo2 SplitBook Cap_FreeBE=8 (`5m..1d`)
    gold_g0 = [r for r in all_evo2 if int(r["evo_tier"]) in (evo2.EVO_TIER_A_V2_ALIGNED, evo2.EVO_TIER_C_IT_REFINED)]
    tb_g0 = [r for r in all_evo2 if int(r["evo_tier"]) == evo2.EVO_TIER_B_V2_EARLY_REV]
    sh_gold_g0 = r189._k1_filter_shared_cross_tf(gold_g0, "Routed")
    sh_tb_g0 = r189._k1_filter_shared_cross_tf(tb_g0, "Routed")

    gold_g4 = [r for r in gold_g0 if r["g4_pass"]]
    tb_g4 = [r for r in tb_g0 if r["g4_pass"]]
    sh_gold_g4 = r189._k1_filter_shared_cross_tf(gold_g4, "Routed")
    sh_tb_g4 = r189._k1_filter_shared_cross_tf(tb_g4, "Routed")

    # Prepare deduplicated Wedge sub-books
    swing_set = set(SWING_TFS)
    tfs8_set = set(TFS_8)
    w_v2b_swing = [
        r for r in all_wedge["V2B_Rearm_DirCandleHold"]
        if r["tf"] in swing_set and r["dedup_non_evo2"]
    ]
    w_v2a_swing = [
        r for r in all_wedge["V2A_ImpulseRearm_DualJaw"]
        if r["tf"] in swing_set and r["dedup_non_evo2"]
    ]
    w_v2b_m5 = [
        r for r in all_wedge["V2B_Rearm_DirCandleHold"]
        if r["tf"] in tfs8_set and r["dedup_non_evo2"] and r["gates"]["M5_Combo_S1_SCStack"]
    ]
    w_v2a_m5 = [
        r for r in all_wedge["V2A_ImpulseRearm_DualJaw"]
        if r["tf"] in tfs8_set and r["dedup_non_evo2"] and r["gates"]["M5_Combo_S1_SCStack"]
    ]

    sh_w_v2b_sw_sd2 = r189._k1_filter_shared_cross_tf(w_v2b_swing, "Wait3R_SD2")
    sh_w_v2a_sw_sd2 = r189._k1_filter_shared_cross_tf(w_v2a_swing, "Wait3R_SD2")
    sh_w_v2b_sw_sb = r189._k1_filter_shared_cross_tf(w_v2b_swing, "StepBE_No48")
    sh_w_v2b_m5_sd2 = r189._k1_filter_shared_cross_tf(w_v2b_m5, "Wait3R_SD2")
    sh_w_v2a_m5_sd2 = r189._k1_filter_shared_cross_tf(w_v2a_m5, "Wait3R_SD2")

    track3: Dict[str, Any] = {
        "Evo2_G0_Base": _simulate_portfolio_custom([("Gold", sh_gold_g0, "Routed", 1.0, 0, None), ("TierB", sh_tb_g0, "Routed", 0.5, 1, None)], cap_freebe=PORTFOLIO_CAP_FREEBE),
        "Evo2_G4_Base": _simulate_portfolio_custom([("Gold", sh_gold_g4, "Routed", 1.0, 0, None), ("TierB", sh_tb_g4, "Routed", 0.5, 1, None)], cap_freebe=PORTFOLIO_CAP_FREEBE),
        "P1a_G4_ResonanceBoost_TB1R": _simulate_portfolio_custom([("Gold", sh_gold_g4, "Routed", 1.0, 0, None), ("TierB", sh_tb_g4, "Routed", 0.5, 1, "co_v2a")], cap_freebe=PORTFOLIO_CAP_FREEBE),
        "P1b_G4_ResonanceBoost_Both": _simulate_portfolio_custom([("Gold", sh_gold_g4, "Routed", 1.0, 0, "co_v2a"), ("TierB", sh_tb_g4, "Routed", 0.5, 1, "co_v2a")], cap_freebe=PORTFOLIO_CAP_FREEBE),
        "P2a_G4_Plus_V2B_60m1d_0.5R_BookIndep": _simulate_portfolio_custom([("Gold", sh_gold_g4, "Routed", 1.0, 0, None), ("TierB", sh_tb_g4, "Routed", 0.5, 1, None), ("Wedge_V2B_Swing", sh_w_v2b_sw_sd2, "Wait3R_SD2", 0.5, 2, None)], cap_freebe=PORTFOLIO_CAP_FREEBE, strict_sym_k1=False),
        "P2b_G4_Plus_V2B_60m1d_1.0R_BookIndep": _simulate_portfolio_custom([("Gold", sh_gold_g4, "Routed", 1.0, 0, None), ("TierB", sh_tb_g4, "Routed", 0.5, 1, None), ("Wedge_V2B_Swing", sh_w_v2b_sw_sd2, "Wait3R_SD2", 1.0, 2, None)], cap_freebe=PORTFOLIO_CAP_FREEBE, strict_sym_k1=False),
        "P2c_G4_Plus_V2B_60m1d_1.0R_StepBE": _simulate_portfolio_custom([("Gold", sh_gold_g4, "Routed", 1.0, 0, None), ("TierB", sh_tb_g4, "Routed", 0.5, 1, None), ("Wedge_V2B_Swing_SB", sh_w_v2b_sw_sb, "StepBE_No48", 1.0, 2, None)], cap_freebe=PORTFOLIO_CAP_FREEBE, strict_sym_k1=False),
        "P2d_G4_Plus_V2A_60m1d_1.0R_BookIndep": _simulate_portfolio_custom([("Gold", sh_gold_g4, "Routed", 1.0, 0, None), ("TierB", sh_tb_g4, "Routed", 0.5, 1, None), ("Wedge_V2A_Swing", sh_w_v2a_sw_sd2, "Wait3R_SD2", 1.0, 2, None)], cap_freebe=PORTFOLIO_CAP_FREEBE, strict_sym_k1=False),
        "P2e_G4_Plus_V2B_60m1d_1.0R_StrictSymK1": _simulate_portfolio_custom([("Gold", sh_gold_g4, "Routed", 1.0, 0, None), ("TierB", sh_tb_g4, "Routed", 0.5, 1, None), ("Wedge_V2B_Swing", sh_w_v2b_sw_sd2, "Wait3R_SD2", 1.0, 2, None)], cap_freebe=PORTFOLIO_CAP_FREEBE, strict_sym_k1=True),
        "P3a_G4_Plus_V2B_M5_0.5R_BookIndep": _simulate_portfolio_custom([("Gold", sh_gold_g4, "Routed", 1.0, 0, None), ("TierB", sh_tb_g4, "Routed", 0.5, 1, None), ("Wedge_V2B_M5", sh_w_v2b_m5_sd2, "Wait3R_SD2", 0.5, 2, None)], cap_freebe=PORTFOLIO_CAP_FREEBE, strict_sym_k1=False),
        "P3b_G4_Plus_V2A_M5_0.5R_BookIndep": _simulate_portfolio_custom([("Gold", sh_gold_g4, "Routed", 1.0, 0, None), ("TierB", sh_tb_g4, "Routed", 0.5, 1, None), ("Wedge_V2A_M5", sh_w_v2a_m5_sd2, "Wait3R_SD2", 0.5, 2, None)], cap_freebe=PORTFOLIO_CAP_FREEBE, strict_sym_k1=False),
    }

    # Exact reconciliation checks & delta_vs_g4_2t_r attachment
    v1_f_sb = track1["Focus_5m_120m"]["StepBE_No48"]["v1_W2"]["ind"]["sum_2t_r"]
    g0_sb = track3["Evo2_G0_Base"]
    g4_sb = track3["Evo2_G4_Base"]
    for pname in track3:
        track3[pname]["delta_vs_g4_2t_r"] = round(float(track3[pname]["net_2t_r"]) - float(g4_sb["net_2t_r"]), 2)
    assert abs(v1_f_sb - 85.81) < 0.05, f"Reconcile mismatch vs Run 215 v1 Focus StepBE: {v1_f_sb}"
    assert g0_sb["n"] == 1573 and abs(g0_sb["net_2t_r"] - 328.18) < 0.05, f"Reconcile mismatch vs Run 230/233 Evo2_Base: {g0_sb}"
    assert g4_sb["n"] == 1355 and abs(g4_sb["net_2t_r"] - 343.08) < 0.05, f"Reconcile mismatch vs Run 233 Evo2_G4: {g4_sb}"

    reconcile_checks = {
        "v1_focus_stepbe_2t_r": round(float(v1_f_sb), 2),
        "evo2_base_shk1_n": int(g0_sb["n"]),
        "evo2_base_shk1_2t_r": float(g0_sb["net_2t_r"]),
        "evo2_base_shk1_eq15": float(g0_sb["eq15_2t_pct"]),
        "evo2_g4_shk1_n": int(g4_sb["n"]),
        "evo2_g4_shk1_2t_r": float(g4_sb["net_2t_r"]),
        "evo2_g4_shk1_eq15": float(g4_sb["eq15_2t_pct"]),
    }

    # Evaluate pre-registered H1 / H2 / H3
    sample_summary = {
        "total": len(samples_19),
        "v1_W2": sum(1 for r in samples_19 if r["v1_W2"]),
        "V2A": sum(1 for r in samples_19 if r["V2A"]),
        "V2B": sum(1 for r in samples_19 if r["V2B"]),
        "V2C": sum(1 for r in samples_19 if r["V2C"]),
    }

    h1_pass = False
    for m_name in ("V2A_ImpulseRearm_DualJaw", "V2B_Rearm_DirCandleHold"):
        if sample_summary["V2A" if "V2A" in m_name else "V2B"] < 16:
            continue
        ok_all_h1 = True
        for sc in ("All_9TF", "Swing_60m_1d"):
            for ek in ("StepBE_No48", "Wait3R_No48"):
                st_new = track1[sc][ek][m_name]["ind"]
                st_old = track1[sc][ek]["v1_W2"]["ind"]
                if not (
                    st_new["sum_2t_r"] > st_old["sum_2t_r"]
                    and st_new["eq15_2t_pct"] > st_old["eq15_2t_pct"]
                    and st_new["h1_sum_2t"] > 0.0
                    and st_new["h2_sum_2t"] > 0.0
                    and (st_new["delta_2t"] is not None and st_new["delta_2t"] > (st_old["delta_2t"] or -999.0))
                ):
                    ok_all_h1 = False
        if ok_all_h1:
            h1_pass = True

    h2_pass = False
    best_h2_tag = ""
    for m_name in ("V2A_ImpulseRearm_DualJaw", "V2B_Rearm_DirCandleHold"):
        for ek in ("StepBE_No48", "Wait3R_SD2"):
            b0 = track2[m_name]["TFS_5M_60M"][ek]["M0_Raw"]["kept"]
            for gp in GATE_POLICIES[1:]:
                gd = track2[m_name]["TFS_5M_60M"][ek][gp]
                k, vt = gd["kept"], gd["vetoed"]
                if (
                    k["n"] >= 30
                    and k["wr_2t_pct"] > b0["wr_2t_pct"]
                    and k["avg_2t_r"] >= b0["avg_2t_r"] + 0.08
                    and k["avg_2t_r"] > vt["avg_2t_r"] + 0.10
                    and k["h1_sum_2t"] > 0.0
                    and k["h2_sum_2t"] > 0.0
                ):
                    h2_pass = True
                    best_h2_tag = f"{m_name}/{ek}/{gp}"

    h3_pass = False
    best_h3_tag = ""
    for pname, ps in track3.items():
        if pname in ("Evo2_G0_Base", "Evo2_G4_Base"):
            continue
        if (float(ps["net_2t_r"]) - float(g4_sb["net_2t_r"])) >= 15.0 and float(ps["eq15_2t_pct"]) > float(g4_sb["eq15_2t_pct"]):
            h3_pass = True
            best_h3_tag = pname

    verdict = {
        "H1": "PASS" if h1_pass else "FAIL",
        "H2": "PASS" if h2_pass else "FAIL",
        "H3": "PASS" if h3_pass else "FAIL",
        "summary": (
            f"19样本 V2A={sample_summary['V2A']}/19, V2B={sample_summary['V2B']}/19; "
            f"best_H2={best_h2_tag or 'NONE'}; best_H3={best_h3_tag or 'NONE'}"
        ),
    }

    results: Dict[str, Any] = {
        "run_id": RUN_ID,
        "manifest": build_core_manifest(DATA_CUTOFF),
        "data_cutoff": DATA_CUTOFF,
        "design_start": DESIGN_START,
        "val_look": 0,
        "mt4_look": 0,
        "initial_capital_rmb": 1000000,
        "risk_per_trade_rmb": 5000,
        "cap_freebe": PORTFOLIO_CAP_FREEBE,
        "n_universe": len(UNIVERSE_15),
        "n_std_tfs": len(ALL_TFS),
        "co_window_bars": 2,
        "report_sections": [0, 1, 2, 3, 4],
        "portfolio_weights": [0.5, 1.0, 1.25],
        "elapsed_sec": round(time.time() - t0, 2),
        "p0_checks": p0,
        "reconcile_checks": reconcile_checks,
        "verdict": verdict,
        "sample_summary": sample_summary,
        "samples_19": samples_19,
        "bars_by_tf": dict(bars_by_tf),
        "track1": track1,
        "wave_breakdown": wave_breakdown,
        "by_tf": by_tf,
        "track2": track2,
        "evo2_resonance_audit": evo2_resonance_audit,
        "track3": track3,
    }

    report_md = _render_report(results)
    ok_num, missing = verify_report_numbers_in_json(report_md, results)
    results["report_num_verify"] = bool(ok_num)
    assert ok_num, f"Report number verification failed, missing={missing}"

    RUN_DIR.mkdir(parents=True, exist_ok=True)
    (RUN_DIR / "results.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    (RUN_DIR / "report.md").write_text(report_md, encoding="utf-8")
    (RUN_DIR / "samples_manifest.json").write_text(
        json.dumps(
            {
                "run_id": RUN_ID,
                "topic": "ma2035_wedge_pullback v2 evolution (19 samples) & S-Curve synergy / standalone evaluation",
                "val_look": 0,
                "mt4_look": 0,
                "formula_entries": [
                    "quant_lib/entries/ma2035_wedge_pullback/__init__.py",
                    "quant_lib/entries/ma2035_wedge_pullback/v1.py",
                    "quant_lib/entries/ma2035_wedge_pullback/v2.py",
                    "quant_lib/entries/ma2035_wedge_pullback/FORMULA.md",
                    "quant_lib/entries/ma2035_wedge_pullback/samples_pool.json",
                ],
                "samples_evaluated": [r["sample_id"] for r in samples_19],
                "sample_summary": sample_summary,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"[Run {RUN_ID}] Done in {results['elapsed_sec']}s | verify={ok_num} | {verdict}")


if __name__ == "__main__":
    main()
