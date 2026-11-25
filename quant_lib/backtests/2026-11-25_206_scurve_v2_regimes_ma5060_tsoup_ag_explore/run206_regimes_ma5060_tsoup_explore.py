#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Run 206 (Explore · Decoupled Regime State Machines · D-61 / D-72 / D-75 / D-77):
  Diagnose two pure-OHLC, strictly causal, affine-mirror-invariant Regime State Machines:
    1) `quant_lib/regimes/ma5060_dynamic_support/v1.py`:
       Dynamic MA50/60 trailing-support evolution (`R1_TurnUp`, `R2_TrendSupport`,
       `R3_LateFade`, `R4_CounterCap`) x pullback spatial cushion (`NearFloor` vs `Suspended`).
    2) `quant_lib/regimes/turtle_soup_state/v1.py`:
       Causal 20-bar Turtle Soup liquidity-sweep state (`TS_Against`, `TS_With`,
       `TS_Both`, `TS_Neutral`) over a 12-bar hold window (invalidated on sweep break).

Evaluated on locked `Run 196 V2` (`ab137549843c`) across domestic `Design_2025_2026 ONLY`
(`15 x 9`, `Val_Look = 0`, `MT4_Look = 0`), fixed Base exits (`Wait3R_No48` / `StepBE_No48`).
"""
from __future__ import annotations

import ast
import concurrent.futures
import hashlib
import json
import math
import os
import subprocess
import sys
import time
import warnings
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

warnings.filterwarnings("ignore", category=RuntimeWarning)

RUN_ID = 206
RUN_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = RUN_DIR.parents[2]

R171_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-21_171_ma102035_duckhead_r4_ag_explore"
R172_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-21_172_duckhead_f3_f4_pnl_diag_ag_explore"
R189_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-23_189_scurve_3branch_ablation_ag_explore"
R195_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-24_195_d75_continuous_bar_no_maxgap_ablation_ag_explore"
R196_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-24_196_scurve_dual_track_engine_v2_ag_explore"

for _p in (
    PROJECT_ROOT,
    PROJECT_ROOT / "research-ui",
    PROJECT_ROOT / "live_monitor",
    R171_DIR,
    R172_DIR,
    R189_DIR,
    R195_DIR,
    R196_DIR,
):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from e08_backtest import core_v1 as core  # noqa: E402
from e08_backtest.core_v1.report import build_core_manifest, verify_report_numbers_in_json  # noqa: E402
from live_monitor.incubator.runner import _strict_close_ts  # noqa: E402
import run171_ma102035_duckhead_r4_explore as r171  # noqa: E402
import run172_duckhead_f3_f4_pnl_diag_explore as r172  # noqa: E402
import run189_scurve_3branch_ablation_explore as r189  # noqa: E402
import run195_d75_continuous_bar_ablation_explore as r195_exec  # noqa: E402

from quant_lib.entries.s_curve import v2_dual_track_engine as eng2  # noqa: E402
from quant_lib.exits.parabolic_danger_k import v1 as pdk  # noqa: E402
from quant_lib.exits.scurve_traj_river import v1 as stex  # noqa: E402
from quant_lib.regimes.ma5060_dynamic_support import v1 as r_ma5060  # noqa: E402
from quant_lib.regimes.turtle_soup_state import v1 as r_tsoup  # noqa: E402

DATA_CUTOFF = r189.DATA_CUTOFF
CUTOFF_TS = r189.CUTOFF_TS
DESIGN_START = r189.DESIGN_START
DESIGN_START_TS = r189.DESIGN_START_TS
SPLIT_2026 = r189.SPLIT_2026
SPLIT_2026_TS = r189.SPLIT_2026_TS
WARM_TS = r195_exec.WARM_TS

ALL_TFS: Tuple[str, ...] = r189.ALL_TFS
FOCUS_TFS: Tuple[str, ...] = r189.FOCUS_TFS
MACRO_TFS: Tuple[str, ...] = r189.MACRO_TFS
UNIVERSE_15: Tuple[str, ...] = r189.UNIVERSE_15
U_GATE2_TICKS = float(r189.U_GATE2_TICKS)
SCALES_ORDERED: Tuple[str, ...] = ("5_10_20", "10_20_35")
TRACKS_ORDERED: Tuple[str, ...] = ("Track1_B4", "Track2_b5")
BASE_MODES: Tuple[str, ...] = ("StepBE_No48", "Wait3R_No48")

MA5060_PATH = PROJECT_ROOT / "quant_lib/regimes/ma5060_dynamic_support/v1.py"
TSOUP_PATH = PROJECT_ROOT / "quant_lib/regimes/turtle_soup_state/v1.py"
MA5060_STATES: Tuple[str, ...] = ("R1_TurnUp", "R2_TrendSupport", "R3_LateFade", "R4_CounterCap")
SPATIAL_STATES: Tuple[str, ...] = ("NearFloor", "Suspended")
TSOUP_STATES: Tuple[str, ...] = ("TS_Against", "TS_With", "TS_Neutral", "TS_Both")


def _sha12(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()[:12]


# =====================================================================
# 1. P0 Audit (D-75, Truncation, Mirror, Core Tests)
# =====================================================================


def run_p0_checks() -> Dict[str, Any]:
    v2_sha12 = _sha12(Path(eng2.__file__))
    stex_sha12 = _sha12(Path(stex.__file__))
    assert v2_sha12 == "ab137549843c", f"Frozen V2 mismatch: {v2_sha12}"
    assert stex_sha12 == "76aefdd6065b", f"Frozen exits mismatch: {stex_sha12}"

    for p in (MA5060_PATH, TSOUP_PATH):
        src = p.read_text(encoding="utf-8")
        tree = ast.parse(src)
        names = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
        nums = {n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, (int, float))}
        assert "max_gap" not in names and 86400 not in nums, f"D-75 violation in {p}"

    # Truncation invariance on 2 series x 6 cuts = 12 cuts
    trunc_cuts = 0
    trunc_diffs = 0
    for sym, tf in (("KQ.i@DCE.p", "60m"), ("KQ.i@CZCE.SH", "15m")):
        bars = r171.load_bars_strict(sym, tf, CUTOFF_TS)
        o, h, l, c = r171.bars_to_arrays(bars)
        n = len(c)
        ctx_m_full = r_ma5060.precompute_ma5060_context(o, h, l, c)
        ctx_t_full = r_tsoup.precompute_turtle_soup_masks(o, h, l, c)
        for off in range(1, 7):
            k_end = n - off * 5
            trunc_cuts += 1
            os_, hs_, ls_, cs_ = o[:k_end], h[:k_end], l[:k_end], c[:k_end]
            ctx_m_sub = r_ma5060.precompute_ma5060_context(os_, hs_, ls_, cs_)
            ctx_t_sub = r_tsoup.precompute_turtle_soup_masks(os_, hs_, ls_, cs_)
            if not np.array_equal(ctx_t_full["bull_active"][:k_end], ctx_t_sub["bull_active"]):
                trunc_diffs += int(np.sum(ctx_t_full["bull_active"][:k_end] != ctx_t_sub["bull_active"]))
            if not np.array_equal(ctx_t_full["bear_active"][:k_end], ctx_t_sub["bear_active"]):
                trunc_diffs += int(np.sum(ctx_t_full["bear_active"][:k_end] != ctx_t_sub["bear_active"]))
            j_test = k_end - 1
            t0_test = max(60, j_test - 8)
            for sd in (1, -1):
                pb_raw = float(np.min(ls_[t0_test : j_test + 1])) if sd == 1 else float(np.max(hs_[t0_test : j_test + 1]))
                if r_ma5060.classify_ma5060_state(ctx_m_full, t0_test, j_test, sd, pb_raw) != r_ma5060.classify_ma5060_state(
                    ctx_m_sub, t0_test, j_test, sd, pb_raw
                ):
                    trunc_diffs += 1
    assert trunc_diffs == 0, f"Truncation diffs={trunc_diffs}"

    # Mirror invariance on 4 series
    mirror_pairs = [
        ("KQ.i@DCE.p", "60m"),
        ("KQ.i@SHFE.sn", "10m"),
        ("KQ.i@CZCE.SH", "15m"),
        ("KQ.i@GFEX.lc", "120m"),
    ]
    mirror_checks = 0
    mirror_diffs = 0
    for sym, tf in mirror_pairs:
        bars = r171.load_bars_strict(sym, tf, CUTOFF_TS)
        o, h, l, c = r171.bars_to_arrays(bars)
        tail_n = min(1500, len(c))
        o0, h0, l0, c0 = o[-tail_n:], h[-tail_n:], l[-tail_n:], c[-tail_n:]
        k_ref = 2.0 * float(np.median(c0))
        if k_ref <= float(np.max(h0)) + 50.0:
            k_ref = float(np.max(h0)) + 100.0
        om, hm, lm, cm = k_ref - o0, k_ref - l0, k_ref - h0, k_ref - c0

        tm_o = r_tsoup.precompute_turtle_soup_masks(o0, h0, l0, c0)
        tm_m = r_tsoup.precompute_turtle_soup_masks(om, hm, lm, cm)
        mirror_checks += 2
        if not np.array_equal(tm_o["bull_active"], tm_m["bear_active"]):
            mirror_diffs += int(np.sum(tm_o["bull_active"] != tm_m["bear_active"]))
        if not np.array_equal(tm_o["bear_active"], tm_m["bull_active"]):
            mirror_diffs += int(np.sum(tm_o["bear_active"] != tm_m["bull_active"]))

        mm_o = r_ma5060.precompute_ma5060_context(o0, h0, l0, c0)
        mm_m = r_ma5060.precompute_ma5060_context(om, hm, lm, cm)
        for j_test in range(max(70, tail_n - 80), tail_n, 4):
            t0_test = j_test - 7
            for sd in (1, -1):
                mirror_checks += 1
                pb_o = float(np.min(l0[t0_test : j_test + 1])) if sd == 1 else float(np.max(h0[t0_test : j_test + 1]))
                pb_m = k_ref - pb_o
                st_o = r_ma5060.classify_ma5060_state(mm_o, t0_test, j_test, sd, pb_o)
                st_m = r_ma5060.classify_ma5060_state(mm_m, t0_test, j_test, -sd, pb_m)
                if st_o["state"] != st_m["state"] or st_o["spatial"] != st_m["spatial"]:
                    mirror_diffs += 1
    assert mirror_diffs == 0, f"Mirror diffs={mirror_diffs}"

    t_ut = time.time()
    proc = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", "e08_backtest/core_v1/tests", "-p", "test_*.py"],
        cwd=str(PROJECT_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    ut_ran = 0
    for ln in (proc.stderr + "\n" + proc.stdout).splitlines():
        if ln.startswith("Ran ") and " test" in ln:
            try:
                ut_ran = int(ln.split()[1])
            except Exception:
                pass
    assert proc.returncode == 0 and ut_ran >= 17

    return {
        "p0_all_pass": True,
        "v2_sha12": v2_sha12,
        "stex_sha12": stex_sha12,
        "ma5060_sha12": _sha12(MA5060_PATH),
        "tsoup_sha12": _sha12(TSOUP_PATH),
        "truncation_cuts": int(trunc_cuts),
        "truncation_diffs": int(trunc_diffs),
        "mirror_checks": int(mirror_checks),
        "mirror_diffs": int(mirror_diffs),
        "core_v1_tests": {"ok": True, "tests_ran": int(ut_ran), "elapsed_sec": round(time.time() - t_ut, 2)},
    }


def inspect_out_of_window_zpj_cases(cost_table: Dict[str, Dict[str, float]]) -> List[Dict[str, Any]]:
    cases = [
        ("KQ.i@SHFE.sn", "10m", 1795444800, 1, "5_10_20", "SHFE.sn 10m 2026-11-23 14:40 long"),
        ("KQ.i@CZCE.SH", "15m", 1795443300, -1, "5_10_20", "CZCE.SH 15m 2026-11-23 14:15 short"),
    ]
    out: List[Dict[str, Any]] = []
    for sym, tf, ts_target, sd, sk, desc in cases:
        tick = float(cost_table[sym.split("@", 1)[1]]["tick"])
        bars = r171.load_bars_strict(sym, tf, 1900000000)
        j = next((idx for idx, b in enumerate(bars) if int(b["time"]) == ts_target), None)
        if j is None:
            out.append({"sym": sym, "tf": tf, "ts": ts_target, "found": False, "desc": desc})
            continue
        o, h, l, c = r171.bars_to_arrays(bars)
        t_arr = np.array([int(b["time"]) for b in bars], dtype=np.int64)
        ctx_v2 = eng2.precompute_engine_context(o, h, l, c, t_arr, shift_p0=True)
        sc = eng2.scan_series_dual_track(ctx_v2, scale_key=sk, min_j=max(0, j - 50))["track1_b4"]
        hit = next((e for e in sc if int(e["j"]) == j and int(e["side"]) == sd), None)
        t0_i = int(hit["t0"]) if hit else max(0, j - 8)
        t_pk = int(hit["t_pk"]) if hit else max(0, j - 5)
        pb_raw = float(np.min(l[t_pk : j + 1])) if sd == 1 else float(np.max(h[t_pk : j + 1]))
        mm_ctx = r_ma5060.precompute_ma5060_context(o, h, l, c)
        tm_ctx = r_tsoup.precompute_turtle_soup_masks(o, h, l, c)
        m_res = r_ma5060.classify_ma5060_state(mm_ctx, t0_i, j, sd, pb_raw)
        t_res = r_tsoup.classify_turtle_soup_for_side(tm_ctx, j, sd)
        out.append({
            "sym": sym,
            "tf": tf,
            "ts": int(ts_target),
            "found": True,
            "desc": desc,
            "ma5060_state": m_res["state"],
            "spatial_state": m_res["spatial"],
            "dist_pb_atr": m_res["dist_pb_atr"],
            "g_0_atr": m_res["g_0_atr"],
            "g_j_atr": m_res["g_j_atr"],
            "ts_state": t_res,
            "bull_sweep_last12": bool(np.any(tm_ctx["bull_sweep"][max(0, j - 12) : j + 1])),
            "bear_sweep_last12": bool(np.any(tm_ctx["bear_sweep"][max(0, j - 12) : j + 1])),
        })
    return out


# =====================================================================
# 2. Parallel Design_2025_2026 Worker
# =====================================================================


def _process_sym_tf_worker(args: Tuple[str, str, Dict[str, Dict[str, float]]]) -> Dict[str, Any]:
    sym, tf, cost_table = args
    root = sym.split("@", 1)[1]
    cost_info = cost_table[root]
    tick = float(cost_info["tick"])

    empty_out = {"sym": sym, "tf": tf, "design_bars": 0, "records": {sk: {tk: [] for tk in TRACKS_ORDERED} for sk in SCALES_ORDERED}}
    bars = r171.load_bars_strict(sym, tf, CUTOFF_TS)
    if len(bars) < 70:
        return empty_out

    times_open = np.array([int(b["time"]) for b in bars], dtype=np.int64)
    times_c = np.array([int(_strict_close_ts(b, tf)) for b in bars], dtype=np.int64)
    d0 = next((i for i, t in enumerate(times_open) if t >= DESIGN_START_TS), None)
    if d0 is None:
        return empty_out

    n = len(bars)
    o, h, l, c = r171.bars_to_arrays(bars)
    dummy_false = np.zeros(n, dtype=bool)
    mm_ctx = r_ma5060.precompute_ma5060_context(o, h, l, c)
    tm_ctx = r_tsoup.precompute_turtle_soup_masks(o, h, l, c)

    ectx_map = {
        (sk, sd): stex.precompute_exit_context(
            o, h, l, c, sd, tick=tick, f=eng2.SCALES[sk][0], m=eng2.SCALES[sk][1],
            cr_mask=dummy_false, dk_mask=dummy_false,
        )
        for sk in SCALES_ORDERED for sd in (1, -1)
    }

    ctx_v2 = eng2.precompute_engine_context(o, h, l, c, times_open, shift_p0=True)
    scan_start = max(0, int(d0) - 60)
    records_out: Dict[str, Dict[str, List[Dict[str, Any]]]] = {sk: {tk: [] for tk in TRACKS_ORDERED} for sk in SCALES_ORDERED}

    for sk in SCALES_ORDERED:
        f_p = eng2.SCALES[sk][0]
        sc = eng2.scan_series_dual_track(ctx_v2, scale_key=sk, min_j=scan_start)
        for tk_raw, tk_lbl in (("track1_b4", "Track1_B4"), ("track2_b5", "Track2_b5")):
            evs = [e for e in sc[tk_raw] if int(d0) <= int(e["j"]) and 0 <= int(e["t_pk"]) <= int(e["j"]) < n - 1]
            evs.sort(key=lambda x: (int(x["j"]), int(x["side"])))
            built: List[Dict[str, Any]] = []
            for e in evs:
                j = int(e["j"])
                sd = int(e["side"])
                t0_i = int(e["t0"])
                t_pk = int(e["t_pk"])
                sl_eff, risk = r172.compute_unified_stop(h, l, c, t_pk, j, sd, tick)
                if float(risk / tick) < U_GATE2_TICKS:
                    continue
                s1_pk = float(np.max(h[t0_i : t_pk + 1])) if sd == 1 else float(np.min(l[t0_i : t_pk + 1]))
                pb_raw = float(np.min(l[t_pk : j + 1])) if sd == 1 else float(np.max(h[t_pk : j + 1]))

                m_info = r_ma5060.classify_ma5060_state(mm_ctx, t0_i, j, sd, pb_raw)
                t_cls = r_tsoup.classify_turtle_soup_for_side(tm_ctx, j, sd)

                c_entry = float(c[j])
                k_end = min(n, j + 21)
                if j + 1 < k_end:
                    fut_mfe_r = (
                        float(np.max(h[j + 1 : k_end]) - c_entry) / risk
                        if sd == 1
                        else float(c_entry - np.min(l[j + 1 : k_end])) / risk
                    )
                else:
                    fut_mfe_r = 0.0

                exits_out: Dict[str, Dict[str, Any]] = {}
                ectx = ectx_map[(sk, sd)]
                for bm in BASE_MODES:
                    raw = stex.simulate_traj_river_exit_causal(
                        ectx, j, n - 1, sd, sl_eff, risk, s1_pk, cost_info, times_c,
                        tf=tf, scale_f=f_p, base_exit_mode=bm, policy="Base",
                    )
                    exits_out[bm] = {
                        "exit_close_ts": int(raw["exit_close_ts"]),
                        "exit_reason": str(raw["exit_reason"]),
                        "net_2t_r": float(raw["net_2t_r"]),
                    }

                built.append({
                    "sym": sym,
                    "tf": tf,
                    "j": j,
                    "side": sd,
                    "year_bucket": "H2_2026" if int(times_open[j]) >= SPLIT_2026_TS else "H1_2025",
                    "ma5060_state": m_info["state"],
                    "spatial_state": m_info["spatial"],
                    "ts_state": t_cls,
                    "fut_20b_ge3r": bool(fut_mfe_r >= 3.0),
                    "exits": exits_out,
                })
            records_out[sk][tk_lbl] = built

    return {"sym": sym, "tf": tf, "design_bars": int(n - d0), "records": records_out}


# =====================================================================
# 3. Bucket & Gate Summaries
# =====================================================================


def _bucket_stats(recs: Sequence[Dict[str, Any]], bm: str) -> Dict[str, Any]:
    n = len(recs)
    if n == 0:
        return {
            "n": 0, "wr_pct": 0.0, "sum_2t_r": 0.0, "avg_2t_r": 0.0,
            "h1_n": 0, "h1_2t_r": 0.0, "h2_n": 0, "h2_2t_r": 0.0,
            "sl_n": 0, "post_sl_3r_n": 0, "post_sl_3r_pct": 0.0,
        }
    vals = [float(r["exits"][bm]["net_2t_r"]) for r in recs]
    h1 = [float(r["exits"][bm]["net_2t_r"]) for r in recs if r["year_bucket"] == "H1_2025"]
    h2 = [float(r["exits"][bm]["net_2t_r"]) for r in recs if r["year_bucket"] == "H2_2026"]
    sl_recs = [r for r in recs if r["exits"][bm]["exit_reason"] in ("sl_normal", "sl_gap") and float(r["exits"][bm]["net_2t_r"]) < 0.0]
    sl_3r = sum(1 for r in sl_recs if r["fut_20b_ge3r"])
    wins = sum(1 for x in vals if x > 0.0)
    return {
        "n": int(n),
        "wr_pct": round(100.0 * wins / n, 1),
        "sum_2t_r": round(sum(vals), 2),
        "avg_2t_r": round(sum(vals) / n, 4),
        "h1_n": int(len(h1)),
        "h1_2t_r": round(sum(h1), 2),
        "h2_n": int(len(h2)),
        "h2_2t_r": round(sum(h2), 2),
        "sl_n": int(len(sl_recs)),
        "post_sl_3r_n": int(sl_3r),
        "post_sl_3r_pct": round(100.0 * sl_3r / len(sl_recs), 1) if sl_recs else 0.0,
    }


def _gate_screen(recs: Sequence[Dict[str, Any]], pred_fn, bm: str) -> Dict[str, Any]:
    all_vals = [float(r["exits"][bm]["net_2t_r"]) for r in recs]
    pos_sorted = sorted([v for v in all_vals if v > 0.0], reverse=True)
    top5_n = max(1, int(math.ceil(0.05 * len(all_vals)))) if all_vals else 0
    base_top5_sum = sum(pos_sorted[:top5_n]) if pos_sorted else 0.0

    blocked = [r for r in recs if pred_fn(r)]
    kept = [r for r in recs if not pred_fn(r)]
    b_vals = [float(r["exits"][bm]["net_2t_r"]) for r in blocked]
    k_pos = sorted([float(r["exits"][bm]["net_2t_r"]) for r in kept if float(r["exits"][bm]["net_2t_r"]) > 0.0], reverse=True)
    kept_top5_sum = sum(k_pos[:top5_n]) if k_pos else 0.0

    b_h1 = [float(r["exits"][bm]["net_2t_r"]) for r in blocked if r["year_bucket"] == "H1_2025"]
    b_h2 = [float(r["exits"][bm]["net_2t_r"]) for r in blocked if r["year_bucket"] == "H2_2026"]
    return {
        "n_total": int(len(recs)),
        "n_blocked": int(len(blocked)),
        "pct_blocked": round(100.0 * len(blocked) / max(len(recs), 1), 1),
        "blocked_sum_2t_r": round(sum(b_vals), 2),
        "blocked_avg_2t_r": round(sum(b_vals) / len(b_vals), 4) if b_vals else 0.0,
        "blocked_h1_2t_r": round(sum(b_h1), 2),
        "blocked_h2_2t_r": round(sum(b_h2), 2),
        "kept_sum_2t_r": round(sum(all_vals) - sum(b_vals), 2),
        "top5_kept_pct": round(100.0 * kept_top5_sum / base_top5_sum, 1) if base_top5_sum > 0.0 else 100.0,
    }


def _render_report(res: Dict[str, Any]) -> str:
    p0 = res["p0_checks"]
    lines = [
        f"# Run {RUN_ID}：双状态机诊断（`MA50/60` 动态拖底 × `Turtle Soup` 假突破收回）",
        "",
        f"- **数据口径**：国内 `Design_2025_2026 ONLY`（`{DESIGN_START}` .. `{DATA_CUTOFF}`，`Val_Look=0, MT4_Look=0`），底座 `Run 196 V2`（`{p0['v2_sha12']}`），`U_Gate2 >= {U_GATE2_TICKS:.0f}t`。",
        f"- **P0 硬校验**：`truncation_diffs={p0['truncation_diffs']}`（`{p0['truncation_cuts']}` 刀）、`mirror_diffs={p0['mirror_diffs']}`（`{p0['mirror_checks']}` 项）、`core_v1={p0['core_v1_tests']['tests_ran']}/{p0['core_v1_tests']['tests_ran']} OK`。",
        "",
        "## 1. ZPJ 样本外两例状态命中检验（不计入回测，仅核实认形对齐）",
        "",
        "| 病例 | MA50/60 状态 | 空间位置 | `dist_pb_atr` | `g_0 -> g_j` (ATR) | Turtle Soup 状态 |",
        "|---|---|---|---|---|---|",
    ]
    for c in res["zpj_cases"]:
        lines.append(
            f"| {c['desc']} | `{c['ma5060_state']}` | `{c['spatial_state']}` | {c['dist_pb_atr']} | "
            f"{c['g_0_atr']} -> {c['g_j_atr']} | `{c['ts_state']}` |"
        )

    lines.extend(["", "## 2. `Focus_5m_120m` 状态机分桶表（固定 `StepBE_No48` / `Wait3R_No48`）"])
    for sk in SCALES_ORDERED:
        for tk in TRACKS_ORDERED:
            bm = "StepBE_No48" if (sk == "5_10_20" and tk == "Track1_B4") else "Wait3R_No48"
            b_all = res["buckets"][sk][tk][bm]["base_all"]
            lines.extend([
                "",
                f"### {sk} · {tk}（基准 `{bm}`：`N={b_all['n']}`, `Sum2t={b_all['sum_2t_r']:+.2f}R`, `Avg={b_all['avg_2t_r']:+.4f}R`, `SL后20K冲3R率={b_all['post_sl_3r_pct']}%`）",
                "",
                "| 维度 / 桶 | 笔数 `N` | 胜率% | 净 `2t R` | 均 `2t R` | `H1 2t R` | `H2 2t R` | 止损后20K出`3R`率 |",
                "|---|---:|---:|---:|---:|---:|---:|---:|",
            ])
            for grp_name, keys in (
                ("ma5060", MA5060_STATES),
                ("spatial", SPATIAL_STATES),
                ("tsoup", TSOUP_STATES),
            ):
                for k in keys:
                    st = res["buckets"][sk][tk][bm][grp_name][k]
                    lines.append(
                        f"| `{grp_name}:{k}` | {st['n']} | {st['wr_pct']} | {st['sum_2t_r']:+.2f} | "
                        f"{st['avg_2t_r']:+.4f} | {st['h1_2t_r']:+.2f} | {st['h2_2t_r']:+.2f} | "
                        f"{st['post_sl_3r_pct']}% ({st['post_sl_3r_n']}/{st['sl_n']}) |"
                    )

    lines.extend([
        "",
        "## 3. 单一状态机 1 对 1 禁入筛查（`Focus_5m_120m`）",
        "",
        "| 尺度 / 轨 / 基准 | 拦截条件 | 拦截笔数 (%) | 被拦净 `2t R` | `H1 / H2` 被拦 | Top5% 肥尾保留 |",
        "|---|---|---:|---:|---:|---:|",
    ])
    for sk in SCALES_ORDERED:
        for tk in TRACKS_ORDERED:
            bm = "StepBE_No48" if (sk == "5_10_20" and tk == "Track1_B4") else "Wait3R_No48"
            for gname, gres in res["gate_screens"][sk][tk][bm].items():
                lines.append(
                    f"| `{sk} {tk} ({bm})` | `{gname}` | {gres['n_blocked']} ({gres['pct_blocked']}%) | "
                    f"{gres['blocked_sum_2t_r']:+.2f}R | {gres['blocked_h1_2t_r']:+.2f} / {gres['blocked_h2_2t_r']:+.2f}R | "
                    f"{gres['top5_kept_pct']}% |"
                )
    return "\n".join(lines) + "\n"


def main() -> None:
    t0 = time.time()
    p0 = run_p0_checks()
    cost_table = r172.r147.r123.load_full_cost_table()
    zpj_cases = inspect_out_of_window_zpj_cases(cost_table)

    tasks = [(sym, tf, cost_table) for sym in UNIVERSE_15 for tf in ALL_TFS]
    max_workers = min(8, os.cpu_count() or 4)
    all_records: Dict[str, Dict[str, List[Dict[str, Any]]]] = {sk: {tk: [] for tk in TRACKS_ORDERED} for sk in SCALES_ORDERED}
    with concurrent.futures.ProcessPoolExecutor(max_workers=max_workers) as ex:
        for res_w in ex.map(_process_sym_tf_worker, tasks):
            for sk in SCALES_ORDERED:
                for tk in TRACKS_ORDERED:
                    all_records[sk][tk].extend(res_w["records"][sk][tk])

    focus_set = set(FOCUS_TFS)
    gate_preds = {
        "Block_TS_Against": lambda r: r["ts_state"] == "TS_Against",
        "Block_R4_CounterCap": lambda r: r["ma5060_state"] == "R4_CounterCap",
        "Block_R3_LateFade": lambda r: r["ma5060_state"] == "R3_LateFade",
        "Block_Suspended": lambda r: r["spatial_state"] == "Suspended",
        "Block_R4_or_TS_Against": lambda r: (r["ma5060_state"] == "R4_CounterCap") or (r["ts_state"] == "TS_Against"),
    }

    buckets: Dict[str, Any] = {}
    gate_screens: Dict[str, Any] = {}
    for sk in SCALES_ORDERED:
        buckets[sk] = {}
        gate_screens[sk] = {}
        for tk in TRACKS_ORDERED:
            f_recs = [r for r in all_records[sk][tk] if r["tf"] in focus_set]
            buckets[sk][tk] = {}
            gate_screens[sk][tk] = {}
            for bm in BASE_MODES:
                buckets[sk][tk][bm] = {
                    "base_all": _bucket_stats(f_recs, bm),
                    "ma5060": {k: _bucket_stats([r for r in f_recs if r["ma5060_state"] == k], bm) for k in MA5060_STATES},
                    "spatial": {k: _bucket_stats([r for r in f_recs if r["spatial_state"] == k], bm) for k in SPATIAL_STATES},
                    "tsoup": {k: _bucket_stats([r for r in f_recs if r["ts_state"] == k], bm) for k in TSOUP_STATES},
                }
                gate_screens[sk][tk][bm] = {
                    gname: _gate_screen(f_recs, pred, bm) for gname, pred in gate_preds.items()
                }

    results: Dict[str, Any] = {
        "run_id": RUN_ID,
        "manifest": build_core_manifest(),
        "data_cutoff": DATA_CUTOFF,
        "design_start": DESIGN_START,
        "val_look_increment": 0,
        "mt4_look": 0,
        "elapsed_sec": round(time.time() - t0, 2),
        "p0_checks": p0,
        "zpj_cases": zpj_cases,
        "buckets": buckets,
        "gate_screens": gate_screens,
    }
    report_md = _render_report(results)
    ok_num, missing = verify_report_numbers_in_json(report_md, results)
    results["report_num_verify"] = bool(ok_num)
    assert ok_num, f"Report number verification failed, missing={missing}"

    RUN_DIR.mkdir(parents=True, exist_ok=True)
    (RUN_DIR / "results.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    (RUN_DIR / "report.md").write_text(report_md, encoding="utf-8")
    (RUN_DIR / "samples_manifest.json").write_text(json.dumps({
        "run_id": RUN_ID,
        "topic": "Decoupled MA50/60 Dynamic Support + Turtle Soup Regime Diagnostic",
        "val_look_increment": 0,
        "mt4_look": 0,
        "formula_entries": [
            "quant_lib/regimes/ma5060_dynamic_support/v1.py",
            "quant_lib/regimes/turtle_soup_state/v1.py",
        ],
        "positive_samples": [],
        "negative_samples": [c["sym"] + ":" + c["tf"] + ":" + str(c["ts"]) for c in zpj_cases],
    }, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"[Run {RUN_ID}] Done in {results['elapsed_sec']}s | report_num_verify={results['report_num_verify']}")
    for c in zpj_cases:
        print("CASE:", c["desc"], "->", c["ma5060_state"], c["spatial_state"], c["ts_state"])


if __name__ == "__main__":
    main()
